"""
Album Studio - configuration.

Everything that might change between a local PC install and a shared NAS
deployment lives here. To move to the company NAS later, you only edit the
ALBUM_DATA_DIR environment variable (or this file) to point at a mounted share,
e.g. /Volumes/StudioNAS/album-studio  or  Z:\\album-studio on Windows.
"""
import os
from pathlib import Path

# --- Where all runtime data lives (photos, templates, the database, exports) ---
# Override with:  export ALBUM_DATA_DIR=/path/to/nas/share
DATA_DIR = Path(os.environ.get("ALBUM_DATA_DIR", Path(__file__).parent / "data")).resolve()

UPLOAD_DIR = DATA_DIR / "uploads"        # original imported photos
THUMB_DIR = DATA_DIR / "thumbnails"      # generated thumbnails for the UI
TEMPLATE_DIR = DATA_DIR / "templates"    # parsed PSD templates (bg image + slots.json)
EXPORT_DIR = DATA_DIR / "exports"        # rendered print PDFs / spread images
RENDER_CACHE = DATA_DIR / "render_cache" # cached page renders for the flipbook

DB_PATH = DATA_DIR / "album_studio.db"

# --- Image / print settings ---
DEFAULT_DPI = 300                 # lab print standard
THUMB_MAX = 600                   # longest edge of UI thumbnails (px)
WEB_PREVIEW_MAX = 1600            # longest edge for editor/flipbook previews (px)
JPEG_QUALITY = 92                 # export JPEG quality
ALLOWED_PHOTO_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}

# --- Slot auto-detection (PSD parsing) ---
# Layer names containing any of these (case-insensitive) are treated as photo slots.
SLOT_KEYWORDS = [
    "photo", "image", "img", "picture", "pic", "placeholder",
    "frame", "slot", "fpo", "insert", "mask", "smart",
]

# Server
HOST = os.environ.get("ALBUM_HOST", "127.0.0.1")
PORT = int(os.environ.get("ALBUM_PORT", "8000"))


def ensure_dirs() -> None:
    for d in (DATA_DIR, UPLOAD_DIR, THUMB_DIR, TEMPLATE_DIR, EXPORT_DIR, RENDER_CACHE):
        d.mkdir(parents=True, exist_ok=True)
