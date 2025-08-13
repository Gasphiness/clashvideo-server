from flask import Flask, request, jsonify, send_file, abort
from yt_dlp import YoutubeDL
import os

app = Flask(__name__)

DOWNLOAD_PATH = "downloaded_video.mp4"

def download_video(video_link, output_path=DOWNLOAD_PATH):
    ydl_opts = {
        'format': 'best[ext=mp4]/best',
        'outtmpl': output_path,
        'quiet': True,
        'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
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

@app.route("/api/download", methods=["POST"])
def download_and_send():
    data = request.get_json()
    video_link = data.get("url")
    if not video_link:
        return jsonify({"error": "Lien manquant"}), 400

    if os.path.exists(DOWNLOAD_PATH):
        os.remove(DOWNLOAD_PATH)

    try:
        download_video(video_link, DOWNLOAD_PATH)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    if os.path.exists(DOWNLOAD_PATH):
        return send_file(DOWNLOAD_PATH, mimetype="video/mp4", as_attachment=True, download_name="video.mp4")
    else:
        return abort(500, description="Erreur lors du téléchargement")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
