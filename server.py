import shutil

# Vercel autorise les écritures temporaires dans /tmp
DOWNLOAD_DIR = "/tmp/clashvideo_downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# FFmpeg Linux fourni dans le projet
FFMPEG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "bin"
)