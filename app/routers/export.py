"""Export: lab-ready print PDF + spread images (zipped), and flipbook page renders."""
import io
import zipfile
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse, FileResponse
from PIL import Image
import config
from app.database import get_db, row_to_dict
from app.compositor import render_spread
from app.render_cache import render_jpeg
from app.exporter import export_album

router = APIRouter(prefix="/api/export", tags=["export"])


def _gather(album_id: int):
    with get_db() as conn:
        a = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not a:
            raise HTTPException(404, "album not found")
        spreads = conn.execute(
            "SELECT * FROM spreads WHERE album_id=? ORDER BY idx", (album_id,)
        ).fetchall()
        tpls = conn.execute("SELECT * FROM templates").fetchall()
        photos = conn.execute("SELECT id, path FROM photos").fetchall()
    album = row_to_dict(a)
    spreads = [row_to_dict(s) for s in spreads]
    templates = {t["id"]: row_to_dict(t) for t in tpls}
    photo_lookup = {p["id"]: p["path"] for p in photos}
    return album, spreads, templates, photo_lookup


@router.get("/{album_id}/print")
def export_print(album_id: int):
    """Render the album and return a ZIP containing the print PDF + spread JPEGs."""
    album, spreads, templates, photo_lookup = _gather(album_id)
    if not spreads:
        raise HTTPException(400, "album has no spreads")
    out_base = config.EXPORT_DIR / f"album_{album_id}"
    result = export_album(album, spreads, templates, photo_lookup, out_base)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if result["pdf"] and Path(result["pdf"]).exists():
            z.write(result["pdf"], Path(result["pdf"]).name)
        for f in result["spread_files"]:
            z.write(f, f"spreads/{Path(f).name}")
    buf.seek(0)
    safe = "".join(c for c in album["name"] if c.isalnum() or c in " -_").strip() or "album"
    return StreamingResponse(
        buf, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe}_print.zip"'},
    )


@router.get("/{album_id}/flipbook")
def flipbook_pages(album_id: int):
    """
    Return the ordered list of page-image URLs for the digital album.
    Each spread is split into a left and right page so the page-flip viewer
    pairs them with a centre fold, exactly like a real album.
    """
    album, spreads, templates, _ = _gather(album_id)
    pages = []
    page_aspect = 0.72
    for s in spreads:
        tpl = templates.get(s["template_id"])
        if not tpl:
            continue
        pages.append(f"/api/export/{album_id}/page/{s['id']}/L")
        pages.append(f"/api/export/{album_id}/page/{s['id']}/R")
        if page_aspect == 0.72 and tpl["width_px"] and tpl["height_px"]:
            page_aspect = (tpl["width_px"] / 2) / tpl["height_px"]
    return {"album": album["name"], "pages": pages, "page_aspect": page_aspect}


@router.get("/{album_id}/page/{spread_id}/{side}")
def flipbook_page_image(album_id: int, spread_id: int, side: str):
    """Render one half (L or R) of a spread for the flipbook."""
    _, _, templates, photo_lookup = _gather(album_id)
    with get_db() as conn:
        s = conn.execute("SELECT * FROM spreads WHERE id=?", (spread_id,)).fetchone()
    if not s:
        raise HTTPException(404, "spread not found")
    spread = row_to_dict(s)
    tpl = templates.get(spread["template_id"])
    if not tpl:
        raise HTTPException(400, "spread has no template")

    max_dim = max(tpl["width_px"], tpl["height_px"]) or 1
    scale = min(1.0, config.WEB_PREVIEW_MAX / max_dim)
    # Cache the full spread render once; both halves (L/R) reuse it.
    data = render_jpeg(tpl, spread["placements"], photo_lookup,
                       scale=scale, show_empty=False, quality=88)
    img = Image.open(io.BytesIO(data))
    w, h = img.size
    half = img.crop((0, 0, w // 2, h)) if side.upper() == "L" else img.crop((w // 2, 0, w, h))
    buf = io.BytesIO()
    half.save(buf, "JPEG", quality=88)
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/jpeg")
