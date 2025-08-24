from flask import Flask, request, jsonify, send_file, abort
from yt_dlp import YoutubeDL
import os, tempfile, json, re
from datetime import datetime
from urllib.parse import urlparse

app = Flask(__name__)

# Dossier pour stocker les téléchargements
DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# Chemin absolu vers ffmpeg (Windows)
FFMPEG_PATH = os.path.abspath("./bin")

def is_valid_url(url):
    """Vérifie que l'URL est correcte"""
    try:
        result = urlparse(url)
        return all([result.scheme, result.netloc])
    except:
        return False

def sanitize_filename(filename):
    """Supprime les caractères invalides du nom de fichier"""
    return re.sub(r'[<>:"/\\|?*]', '_', filename)

def create_netscape_cookies(cookies_dict):
    """Crée un fichier cookies au format Netscape pour yt-dlp"""
    if not cookies_dict:
        return None
    lines = ["# Netscape HTTP Cookie File", "# Generated automatically"]
    for name, value in cookies_dict.items():
        lines.append(f".tiktok.com\tTRUE\t/\tFALSE\t0\t{name}\t{value}")
    tmp_file = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".txt")
    tmp_file.write("\n".join(lines))
    tmp_file.close()
    return tmp_file.name

def download_with_ytdlp(url, cookies_dict, output_path, audio_only=False):
    """Télécharge une vidéo ou un audio TikTok avec yt-dlp"""
    cookies_file = create_netscape_cookies(cookies_dict) if cookies_dict else None

    ydl_opts = {
        'outtmpl': output_path,
        'quiet': True,
        'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
<<<<<<< HEAD
        'noplaylist': True,  # Empêche de télécharger une playlist entière
        'cookiesfrombrowser': None,  # Pas de cookies => vidéos publiques uniquement
        'ignoreerrors': False,  # Stoppe si vidéo inaccessible
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(video_link, download=False)
        if info.get('is_live') or info.get('was_live'):
            raise Exception("Vidéo en direct non supportée.")
        if info.get('requested_formats') is None and info.get('formats') is None:
            raise Exception("Vidéo non accessible publiquement.")
        ydl.download([video_link])
=======
        'ffmpeg_location': FFMPEG_PATH,
        'noplaylist': True,
    }
>>>>>>> 503cd22 (Initial commit API Flask yt-dlp)

    if audio_only:
        ydl_opts.update({
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }]
        })
    else:
        ydl_opts.update({'format': 'best[ext=mp4]/best'})

<<<<<<< HEAD
    if os.path.exists(DOWNLOAD_PATH):
        os.remove(DOWNLOAD_PATH)
=======
    if cookies_file:
        ydl_opts['cookiefile'] = cookies_file
>>>>>>> 503cd22 (Initial commit API Flask yt-dlp)

    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            ydl.download([url])
            actual_filename = ydl.prepare_filename(info)
            if audio_only:
                actual_filename = os.path.splitext(actual_filename)[0] + '.mp3'
            return actual_filename
    finally:
        if cookies_file and os.path.exists(cookies_file):
            os.unlink(cookies_file)

def send_download(file_path, filename, mimetype):
    abs_path = os.path.abspath(file_path)
    if os.path.exists(abs_path):
        return send_file(
            abs_path,
            mimetype=mimetype,
            as_attachment=True,
            download_name=filename,
            conditional=False
        )
    else:
        return abort(500, description="Fichier introuvable")

@app.route("/api/download", methods=["POST"])
def download_video():
    data = request.get_json()
    if not data:
        return jsonify({"error": "Données JSON manquantes"}), 400

    url = data.get("url")
    cookies = data.get("cookies", {})
    if isinstance(cookies, str):
        try:
            cookies = json.loads(cookies)
        except json.JSONDecodeError:
            return jsonify({"error": "Format de cookies invalide"}), 400

    if not url or not is_valid_url(url):
        return jsonify({"error": "URL manquante ou invalide"}), 400

    output_path = os.path.join(DOWNLOAD_DIR, f"video")

    try:
        actual_filepath = download_with_ytdlp(url, cookies, output_path, audio_only=False)
        filename = sanitize_filename(os.path.basename(actual_filepath))
        return send_download(actual_filepath, filename, "video/mp4")
    except Exception as e:
        print("❌ Erreur vidéo:", e)
        return jsonify({"error": f"Échec du téléchargement: {str(e)}"}), 500

@app.route("/api/audio", methods=["POST"])
def download_audio():
    data = request.get_json()
    if not data:
        return jsonify({"error": "Données JSON manquantes"}), 400

    url = data.get("url")
    cookies = data.get("cookies", {})
    if isinstance(cookies, str):
        try:
            cookies = json.loads(cookies)
        except json.JSONDecodeError:
            return jsonify({"error": "Format de cookies invalide"}), 400

    if not url or not is_valid_url(url):
        return jsonify({"error": "URL manquante ou invalide"}), 400

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = os.path.join(DOWNLOAD_DIR, f"audio")

    try:
        actual_filepath = download_with_ytdlp(url, cookies, output_path, audio_only=True)
        filename = sanitize_filename(os.path.basename(actual_filepath))
        return send_download(actual_filepath, filename, "audio/mpeg")
    except Exception as e:
        print("❌ Erreur audio:", e)
        return jsonify({"error": f"Échec du téléchargement: {str(e)}"}), 500

@app.errorhandler(404)
def not_found(error):
    return jsonify({"error": "Endpoint non trouvé"}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({"error": "Erreur interne du serveur"}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
