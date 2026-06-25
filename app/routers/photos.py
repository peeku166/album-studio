"""Photos: bulk import a folder of N photos, generate thumbnails, list/serve."""
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
Image.MAX_IMAGE_PIXELS = None
import shutil
import config
from app.database import get_db, row_to_dict, now

try:
    import pyvips
    _HAS_VIPS = True
except Exception:
    _HAS_VIPS = False

router = APIRouter(prefix="/api/photos", tags=["photos"])


def _make_thumb(src: Path, photo_id: int) -> tuple[Path, int, int]:
    """Generate a UI thumbnail and return (thumb_path, orig_w, orig_h).

    Uses libvips shrink-on-load so a 150 MP camera file never fully decodes into
    RAM; falls back to Pillow if libvips is unavailable.
    """
    thumb_path = config.THUMB_DIR / f"{photo_id}.jpg"
    if _HAS_VIPS:
        try:
            oriented = pyvips.Image.new_from_file(str(src), access="sequential").autorot()
            w, h = oriented.width, oriented.height          # orientation-corrected dims
            tn = pyvips.Image.thumbnail(str(src), config.THUMB_MAX,
                                        height=config.THUMB_MAX,
                                        size=pyvips.enums.Size.DOWN)
            tn = tn.colourspace("srgb")
            if tn.hasalpha():
                tn = tn.flatten(background=[255, 255, 255])
            tn.write_to_file(str(thumb_path), Q=85, strip=True)
            return thumb_path, w, h
        except Exception:
            pass                                            # fall back to Pillow
    img = Image.open(src)
    img = ImageOps.exif_transpose(img)          # respect camera orientation
    w, h = img.size
    thumb = img.convert("RGB")
    thumb.thumbnail((config.THUMB_MAX, config.THUMB_MAX), Image.LANCZOS)
    thumb.save(thumb_path, "JPEG", quality=85)
    return thumb_path, w, h


@router.post("/import")
async def import_photos(files: list[UploadFile] = File(...)):
    """Import many photos at once (select a whole folder in the browser)."""
    imported, skipped = [], []
    for f in files:
        ext = Path(f.filename).suffix.lower()
        if ext not in config.ALLOWED_PHOTO_EXT:
            skipped.append(f.filename)
            continue
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO photos (filename, path, imported_at) VALUES (?,?,?)",
                (Path(f.filename).name, "", now()),
            )
            photo_id = cur.lastrowid
        dest = config.UPLOAD_DIR / f"{photo_id}{ext}"
        with dest.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        try:
            thumb_path, w, h = _make_thumb(dest, photo_id)
        except Exception:
            with get_db() as conn:
                conn.execute("DELETE FROM photos WHERE id=?", (photo_id,))
            skipped.append(f.filename)
            continue
        with get_db() as conn:
            conn.execute(
                "UPDATE photos SET path=?, thumb_path=?, width=?, height=? WHERE id=?",
                (str(dest), str(thumb_path), w, h, photo_id),
            )
        imported.append({"id": photo_id, "filename": Path(f.filename).name, "width": w, "height": h})
    return {"imported": imported, "imported_count": len(imported), "skipped": skipped}


@router.get("")
def list_photos():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM photos ORDER BY id DESC").fetchall()
    return [row_to_dict(r) for r in rows]


@router.get("/{photo_id}/thumb")
def photo_thumb(photo_id: int):
    p = config.THUMB_DIR / f"{photo_id}.jpg"
    if not p.exists():
        raise HTTPException(404, "thumbnail not found")
    return FileResponse(p)


@router.get("/{photo_id}/full")
def photo_full(photo_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT path FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not row or not Path(row["path"]).exists():
        raise HTTPException(404, "photo not found")
    return FileResponse(row["path"])


@router.delete("/{photo_id}")
def delete_photo(photo_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT path, thumb_path FROM photos WHERE id=?", (photo_id,)).fetchone()
        if not row:
            raise HTTPException(404, "photo not found")
        conn.execute("DELETE FROM photos WHERE id=?", (photo_id,))
    for key in ("path", "thumb_path"):
        try:
            if row[key]:
                Path(row[key]).unlink(missing_ok=True)
        except Exception:
            pass
    return {"deleted": photo_id}
