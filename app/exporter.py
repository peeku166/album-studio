"""
Album Studio - print export.

Produces lab-ready output from an album:
  * a multi-page PDF sized to the real physical dimensions at the template DPI
  * individual full-resolution JPEGs per spread (many labs prefer these)

Pages are rendered at full template resolution (scale=1.0) with empty-slot
guides turned off, so the file contains only your artwork and photos.
"""
from pathlib import Path
from PIL import Image
from reportlab.pdfgen import canvas as pdf_canvas
import config
from app.compositor import render_spread


def _px_to_pt(px: int, dpi: int) -> float:
    """Convert pixels at a given DPI to PDF points (1pt = 1/72 inch)."""
    return px / dpi * 72.0


def export_album(album: dict, spreads: list, templates: dict,
                 photo_lookup: dict, out_base: Path) -> dict:
    """
    album        : album row dict
    spreads      : ordered list of spread row dicts
    templates    : { template_id: template row dict }
    photo_lookup : { photo_id: original photo path }
    out_base     : directory to write outputs into
    Returns paths of the generated files.
    """
    out_base.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in album["name"] if c.isalnum() or c in " -_").strip() or "album"
    pdf_path = out_base / f"{safe}_print.pdf"
    images_dir = out_base / f"{safe}_spreads"
    images_dir.mkdir(exist_ok=True)

    c = None
    spread_files = []

    for i, spread in enumerate(spreads, 1):
        tpl = templates.get(spread.get("template_id"))
        if not tpl:
            continue
        dpi = tpl["dpi"]
        img = render_spread(tpl, spread.get("placements", {}), photo_lookup,
                            scale=1.0, show_empty=False)

        # full-res spread JPEG
        jpg = images_dir / f"spread_{i:03d}.jpg"
        img.save(jpg, "JPEG", quality=config.JPEG_QUALITY, dpi=(dpi, dpi))
        spread_files.append(str(jpg))

        # add to PDF at true physical size
        page_w = _px_to_pt(img.width, dpi)
        page_h = _px_to_pt(img.height, dpi)
        if c is None:
            c = pdf_canvas.Canvas(str(pdf_path), pagesize=(page_w, page_h))
        else:
            c.setPageSize((page_w, page_h))
        c.drawImage(str(jpg), 0, 0, width=page_w, height=page_h)
        c.showPage()

    if c is not None:
        c.save()

    return {
        "pdf": str(pdf_path) if c is not None else None,
        "spreads_dir": str(images_dir),
        "spread_files": spread_files,
        "count": len(spread_files),
    }
