import json
import os
import platform
import re
import shutil
import tempfile
import uuid
from urllib.parse import urlparse

from flask import Flask, abort, jsonify, request, send_file
from yt_dlp import YoutubeDL


# ============================================================
# INITIALISATION
# ============================================================

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BIN_DIR = os.path.join(BASE_DIR, "bin")

# Sur Vercel, le système de fichiers du projet est en lecture seule.
# /tmp est l'espace temporaire prévu pour les fichiers générés.
if os.environ.get("VERCEL"):
    DOWNLOAD_DIR = os.path.join(tempfile.gettempdir(), "clashvideo")
else:
    DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")

os.makedirs(DOWNLOAD_DIR, exist_ok=True)

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    FFMPEG_BIN = os.path.join(BIN_DIR, "ffmpeg.exe")
    FFPROBE_BIN = os.path.join(BIN_DIR, "ffprobe.exe")
else:
    FFMPEG_BIN = os.path.join(BIN_DIR, "ffmpeg")
    FFPROBE_BIN = os.path.join(BIN_DIR, "ffprobe")

# yt-dlp accepte le dossier qui contient ffmpeg et ffprobe.
FFMPEG_PATH = BIN_DIR


# ============================================================
# PLATEFORMES AUTORISÉES
# ============================================================

ALLOWED_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "tiktok.com",
    "facebook.com",
    "fb.watch",
)


# ============================================================
# VALIDATION DES URL
# ============================================================

def is_valid_url(url):
    """Vérifie que l'URL appartient à une plateforme autorisée."""
    if not isinstance(url, str):
        return False

    try:
        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https"):
            return False

        host = (parsed.hostname or "").lower()

        if not host or parsed.username or parsed.password:
            return False

        return any(
            host == domain or host.endswith("." + domain)
            for domain in ALLOWED_DOMAINS
        )

    except (TypeError, ValueError):
        return False


# ============================================================
# IDENTIFICATION DE LA PLATEFORME
# ============================================================

def get_platform(url):
    host = (urlparse(url).hostname or "").lower()

    if host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com"):
        return "youtube"

    if host == "tiktok.com" or host.endswith(".tiktok.com"):
        return "tiktok"

    if (
        host == "facebook.com"
        or host.endswith(".facebook.com")
        or host == "fb.watch"
        or host.endswith(".fb.watch")
    ):
        return "facebook"

    return "unknown"


# ============================================================
# VÉRIFICATION DE FFMPEG
# ============================================================

def check_ffmpeg():
    """
    Vérifie la présence des exécutables adaptés au système.
    Les permissions doivent idéalement être enregistrées dans Git
    pour les fichiers Linux (mode executable).
    """
    missing = [
        path for path in (FFMPEG_BIN, FFPROBE_BIN)
        if not os.path.isfile(path)
    ]

    if missing:
        raise RuntimeError(
            "FFmpeg ou FFprobe est absent. Fichiers attendus : "
            + ", ".join(missing)
        )

    if not IS_WINDOWS:
        for path in (FFMPEG_BIN, FFPROBE_BIN):
            try:
                os.chmod(path, 0o755)
            except OSError:
                # Le système de fichiers peut être en lecture seule.
                # Dans ce cas, le bit exécutable doit être défini dans Git.
                pass


# ============================================================
# NETTOYAGE DES NOMS DE FICHIERS
# ============================================================

def sanitize_filename(filename):
    filename = os.path.basename(filename or "")
    filename = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", filename)
    filename = filename.strip(" .")
    return filename or ("audio.mp3")


# ============================================================
# CRÉATION DU FICHIER COOKIES NETSCAPE
# ============================================================

def create_netscape_cookies(cookies_dict, platform_name):
    if not cookies_dict:
        return None

    domains = {
        "youtube": ".youtube.com",
        "tiktok": ".tiktok.com",
        "facebook": ".facebook.com",
    }

    domain = domains.get(platform_name)
    if not domain:
        return None

    lines = [
        "# Netscape HTTP Cookie File",
        "# Generated automatically",
    ]

    for name, value in cookies_dict.items():
        if not isinstance(name, str) or not name:
            continue

        if not isinstance(value, str):
            value = str(value)

        if any(char in name + value for char in ("\n", "\r", "\t")):
            continue

        lines.append(
            f"{domain}\tTRUE\t/\tFALSE\t0\t{name}\t{value}"
        )

    if len(lines) == 2:
        return None

    cookie_file = tempfile.NamedTemporaryFile(
        mode="w",
        delete=False,
        suffix=".txt",
        prefix="clashvideo_cookies_",
        encoding="utf-8",
    )

    try:
        with cookie_file:
            cookie_file.write("\n".join(lines) + "\n")
        return cookie_file.name
    except Exception:
        try:
            os.unlink(cookie_file.name)
        except OSError:
            pass
        raise


# ============================================================
# DÉTERMINATION DU FICHIER FINAL
# ============================================================

def find_downloaded_file(info, ydl, audio_only, output_path):
    """
    Cherche uniquement les fichiers associés à cette tâche.
    Ne parcourt pas tout le dossier partagé : cela évite de renvoyer
    le fichier d'une autre requête simultanée.
    """
    candidates = []

    filepath = info.get("filepath")
    if filepath:
        candidates.append(filepath)

    for item in info.get("requested_downloads") or []:
        if isinstance(item, dict) and item.get("filepath"):
            candidates.append(item["filepath"])

    try:
        candidates.append(ydl.prepare_filename(info))
    except Exception:
        pass

    # Le nom de base est unique à chaque requête.
    base_dir = os.path.dirname(output_path)
    base_name = os.path.basename(output_path)

    if audio_only:
        candidates.extend([
            output_path + ".mp3",
            os.path.join(base_dir, base_name + ".mp3"),
        ])
    else:
        candidates.extend([
            output_path + ".mp4",
            output_path + ".mkv",
            output_path + ".webm",
        ])

    # yt-dlp peut fournir un chemin avant ou après post-traitement.
    expanded = []
    for candidate in candidates:
        if not candidate:
            continue

        expanded.append(candidate)

        root, _ = os.path.splitext(candidate)
        if audio_only:
            expanded.append(root + ".mp3")
        else:
            expanded.extend((root + ".mp4", root + ".mkv", root + ".webm"))

    seen = set()
    for candidate in expanded:
        candidate = os.path.abspath(candidate)

        if candidate in seen:
            continue
        seen.add(candidate)

        if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
            return candidate

    raise FileNotFoundError(
        "Le téléchargement a terminé, mais le fichier final est introuvable."
    )


# ============================================================
# TÉLÉCHARGEMENT AVEC YT-DLP
# ============================================================

def download_with_ytdlp(url, cookies_dict, output_path, audio_only=False):
    platform_name = get_platform(url)

    if platform_name == "unknown":
        raise ValueError("Plateforme non prise en charge.")

    check_ffmpeg()

    cookies_file = None

    try:
        if cookies_dict:
            cookies_file = create_netscape_cookies(
                cookies_dict,
                platform_name,
            )

        ydl_opts = {
            "outtmpl": output_path + ".%(ext)s",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "ffmpeg_location": FFMPEG_PATH,
            "windowsfilenames": IS_WINDOWS,
            "restrictfilenames": True,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
            "overwrites": True,
        }

        if not audio_only:
            ydl_opts.update({
                "format": (
                    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                    "best[ext=mp4]/best"
                ),
                "merge_output_format": "mp4",
            })
        else:
            ydl_opts.update({
                "format": "bestaudio/best",
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }
                ],
            })

        if cookies_file:
            ydl_opts["cookiefile"] = cookies_file

        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

            if not isinstance(info, dict):
                raise RuntimeError("yt-dlp n'a retourné aucune information vidéo.")

            return find_downloaded_file(
                info,
                ydl,
                audio_only,
                output_path,
            )

    finally:
        if cookies_file and os.path.exists(cookies_file):
            try:
                os.unlink(cookies_file)
            except OSError:
                app.logger.warning(
                    "Impossible de supprimer le fichier cookies temporaire."
                )


# ============================================================
# RÉCUPÉRATION DES DONNÉES JSON
# ============================================================

def get_request_data():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return None, None, "Données JSON manquantes ou invalides"

    url = data.get("url")
    cookies = data.get("cookies", {})

    if not isinstance(url, str) or not is_valid_url(url):
        return None, None, "URL manquante, invalide ou non prise en charge"

    if isinstance(cookies, str):
        try:
            cookies = json.loads(cookies)
        except json.JSONDecodeError:
            return None, None, "Format de cookies invalide"

    if not isinstance(cookies, dict):
        return None, None, "Les cookies doivent être un objet JSON"

    return url.strip(), cookies, None


# ============================================================
# ENVOI ET SUPPRESSION DU FICHIER TEMPORAIRE
# ============================================================

def send_download(file_path, mimetype):
    abs_path = os.path.abspath(file_path)

    if not os.path.isfile(abs_path):
        abort(500, description="Fichier téléchargé introuvable.")

    filename = sanitize_filename(os.path.basename(abs_path))

    response = send_file(
        abs_path,
        mimetype=mimetype,
        as_attachment=True,
        download_name=filename,
        conditional=False,
    )

    # Supprime le fichier après fermeture de la réponse.
    # Le transfert doit être terminé avant la suppression.
    response.call_on_close(
        lambda: _safe_remove_file(abs_path)
    )

    return response


def _safe_remove_file(path):
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        app.logger.warning("Impossible de supprimer le fichier temporaire : %s", path)


# ============================================================
# ROUTE : TÉLÉCHARGEMENT VIDÉO
# ============================================================

@app.route("/api/download", methods=["POST"])
def download_video():
    url, cookies, error = get_request_data()

    if error:
        return jsonify({"error": error}), 400

    output_path = os.path.join(
        DOWNLOAD_DIR,
        "video_" + uuid.uuid4().hex,
    )

    try:
        platform_name = get_platform(url)
        app.logger.info("Début téléchargement vidéo : %s", platform_name)

        actual_filepath = download_with_ytdlp(
            url,
            cookies,
            output_path,
            audio_only=False,
        )

        mimetype = (
            "video/mp4"
            if actual_filepath.lower().endswith(".mp4")
            else "application/octet-stream"
        )

        return send_download(actual_filepath, mimetype)

    except Exception as exc:
        app.logger.exception("Erreur téléchargement vidéo")
        return jsonify({
            "error": "Échec du téléchargement vidéo",
            "details": str(exc),
        }), 500


# ============================================================
# ROUTE : EXTRACTION AUDIO MP3
# ============================================================

@app.route("/api/audio", methods=["POST"])
def download_audio():
    url, cookies, error = get_request_data()

    if error:
        return jsonify({"error": error}), 400

    output_path = os.path.join(
        DOWNLOAD_DIR,
        "audio_" + uuid.uuid4().hex,
    )

    try:
        platform_name = get_platform(url)
        app.logger.info("Début extraction audio : %s", platform_name)

        actual_filepath = download_with_ytdlp(
            url,
            cookies,
            output_path,
            audio_only=True,
        )

        return send_download(actual_filepath, "audio/mpeg")

    except Exception as exc:
        app.logger.exception("Erreur extraction audio")
        return jsonify({
            "error": "Échec de l'extraction audio",
            "details": str(exc),
        }), 500


# ============================================================
# ROUTE : ÉTAT DU SERVEUR
# ============================================================

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "status": "online",
        "message": "Serveur ClashVideo opérationnel",
        "platforms": ["YouTube", "TikTok", "Facebook"],
        "endpoints": {
            "video": "/api/download",
            "audio": "/api/audio",
        },
        "ffmpeg": {
            "configured": (
                os.path.isfile(FFMPEG_BIN)
                and os.path.isfile(FFPROBE_BIN)
            ),
            "platform": platform.system(),
        },
    })


# ============================================================
# GESTION DES ERREURS
# ============================================================

@app.errorhandler(404)
def not_found(_error):
    return jsonify({"error": "Endpoint non trouvé"}), 404


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify({"error": "La requête est trop volumineuse."}), 413


@app.errorhandler(500)
def internal_server_error(error):
    description = getattr(error, "description", "Erreur interne du serveur")
    return jsonify({"error": description}), 500


# ============================================================
# DÉMARRAGE LOCAL
# ============================================================

if __name__ == "__main__":
    print("======================================")
    print("          SERVEUR CLASHVIDEO")
    print("======================================")
    print("Plateformes : YouTube, TikTok, Facebook")
    print("Serveur : http://0.0.0.0:5000")
    print("FFmpeg :", FFMPEG_BIN)
    print("======================================")

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        threaded=True,
    )
