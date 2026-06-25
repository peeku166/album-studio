"""
Turns a PSD album template into something the editor can use.

Reads the canvas size + DPI, flattens everything into a background image, and
tries to find the photo "slots" - smart objects first, then layers named
photo/image/frame/etc., then a CV fallback for plain rectangular layers. It
also pulls each slot's real shape (layer alpha + mask) so photos can be clipped
to waves/arches instead of plain rectangles.

Detection isn't perfect on messy PSDs, but the editor lets you move/add/delete
slots by hand, so anything it misses is still fixable.
"""
from pathlib import Path
from psd_tools import PSDImage
from psd_tools.constants import Resource
from PIL import Image, ImageChops, ImageDraw, ImageFilter
import config


def _read_dpi(psd: PSDImage) -> int:
    """Pull horizontal print resolution from the PSD resource block."""
    try:
        res = psd.image_resources.get_data(Resource.RESOLUTION_INFO)
        if res and getattr(res, "horizontal", None):
            dpi = int(round(float(res.horizontal)))
            if 50 <= dpi <= 1200:
                return dpi
    except Exception:
        pass
    return config.DEFAULT_DPI


def _layer_is_slot(layer) -> tuple[bool, str]:
    """Return (is_slot, reason) using name + kind heuristics."""
    name = (layer.name or "").lower()
    # Tier A: smart objects are nearly always photo placeholders.
    kind = getattr(layer, "kind", "")
    if kind == "smartobject":
        return True, "smartobject"
    # Tier B: keyword in the layer name.
    for kw in config.SLOT_KEYWORDS:
        if kw in name:
            return True, f"name:{kw}"
    return False, ""


def _walk(layers):
    """Yield all layers flattened, descending into groups."""
    for layer in layers:
        yield layer
        if layer.is_group():
            yield from _walk(layer)


def _compute_shape(layer, bbox) -> Image.Image:
    """Return a placeholder's TRUE silhouette as an 'L' image the size of its
    bounding box.

    The shape is the layer's own pixel alpha intersected with its raster mask
    (album PSDs cut organic photo windows - waves, arches, torn edges - with a
    layer mask). This is the exact frame/border shape the user's photo must be
    clipped to. Works for any PSD without pulling in scikit-image (which
    psd_tools' own layer.composite() needs whenever a layer carries effects).
    """
    left, top, right, bottom = (int(v) for v in bbox)
    bw, bh = max(1, right - left), max(1, bottom - top)
    try:
        sub = layer.topil()                      # raw layer pixels (no effects)
    except Exception:
        sub = None
    if sub is None:
        return Image.new("L", (bw, bh), 255)     # unreadable -> full rectangle

    shape = (sub.getchannel("A") if sub.mode in ("RGBA", "LA")
             else Image.new("L", sub.size, 255))

    mask = getattr(layer, "mask", None)
    if mask is not None:
        try:
            mpil = mask.topil()
            if mpil is not None:
                if mpil.mode != "L":
                    mpil = mpil.convert("L")
                # The mask has its own bbox and a fill colour for everywhere
                # outside it; reconstruct it in the layer's coordinate frame.
                bg = int(getattr(mask, "background_color", 0) or 0)
                mcanvas = Image.new("L", sub.size, bg)
                mb = mask.bbox
                mcanvas.paste(mpil, (int(mb[0]) - left, int(mb[1]) - top))
                shape = ImageChops.multiply(shape, mcanvas)
        except Exception:
            pass

    if shape.size != (bw, bh):                   # be defensive about offsets
        fitted = Image.new("L", (bw, bh), 0)
        fitted.paste(shape, (0, 0))
        shape = fitted
    return shape


def parse_psd(psd_path: Path, name: str, out_dir: Path) -> dict:
    """
    Parse a PSD into a template payload. Writes bg + preview PNGs into out_dir.
    Returns a dict ready to be stored in the templates table.
    """
    psd = PSDImage.open(psd_path)
    W, H = psd.width, psd.height
    dpi = _read_dpi(psd)

    # 1. Detect slots and hide them so the background flattens with natural transparency.
    slots = []
    used_boxes = []

    # Accumulates the union of every placeholder window (used as the overlay
    # model signal + a backdrop guide). The per-slot silhouettes captured below
    # are what actually clip each photo to its true shape at render time.
    openings = Image.new("L", (W, H), 0)

    def add_slot(bbox, reason, layer_name):
        left, top, right, bottom = bbox
        w, h = right - left, bottom - top
        if w < 20 or h < 20:           # ignore tiny artifacts
            return False
        # de-duplicate near-identical boxes (overlapping smartobject + mask)
        for (l2, t2, r2, b2) in used_boxes:
            if abs(l2 - left) < 8 and abs(t2 - top) < 8 and abs(r2 - right) < 8 and abs(b2 - bottom) < 8:
                return False
        used_boxes.append(bbox)
        slots.append({
            "id": f"slot{len(slots) + 1}",
            "x": int(left), "y": int(top), "w": int(w), "h": int(h),
            "rotation": 0,
            "name": layer_name or f"Photo {len(slots) + 1}",
            "source": reason,
        })
        return True

    for layer in (psd.descendants() if hasattr(psd, "descendants") else _walk(psd)):
        try:
            is_slot, reason = _layer_is_slot(layer)
            if not is_slot:
                continue
            bbox = layer.bbox  # (left, top, right, bottom)
            if bbox == (0, 0, 0, 0):
                continue
            if add_slot(bbox, reason, layer.name):
                # Capture this placeholder's exact silhouette and stash it on the
                # slot so we can export a per-slot clip mask after the final sort.
                shape = _compute_shape(layer, bbox)
                slots[-1]["_shape"] = shape
                positioned = Image.new("L", openings.size, 0)
                positioned.paste(shape, (int(bbox[0]), int(bbox[1])))
                openings = ImageChops.lighter(openings, positioned)
                layer.visible = False
        except Exception:
            continue

    detected_count = len(slots)

    # 2. Flatten the whole design as the background artwork.
    # force=True re-composites from the actual layer data instead of trusting
    # a possibly stale/low-quality embedded preview (common in web PSDs), and
    # color=1.0 fills any pixel-less regions with white rather than black.
    try:
        composite = psd.composite(force=True)
    except Exception:
        composite = psd.composite()
    if composite is None:
        composite = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    composite = composite.convert("RGBA")

    out_dir.mkdir(parents=True, exist_ok=True)
    bg_path = out_dir / "background.png"
    preview_path = out_dir / "preview.png"
    openings_path = out_dir / "openings.png"

    # 2.5 Photo windows.
    if slots:
        # Keep the design fully opaque and export the photo windows as a
        # separate feathered mask. The compositor lays photos on top, clipped to
        # those windows, so the artwork still fills the gaps. (Punching holes
        # through the design didn't work - the placeholders overlap and cover
        # most of the spread, so the gaps just went blank.)
        flat = Image.new("RGB", (W, H), (255, 255, 255))
        flat.paste(composite, (0, 0), composite)        # opaque design backdrop
        feather = max(8, round(min(W, H) * 0.03))
        openings.filter(ImageFilter.GaussianBlur(feather)).save(openings_path, "PNG")
    else:
        # Preserve transparency so the CV/punch fallback can knock holes through.
        flat = Image.new("RGBA", (W, H), (255, 255, 255, 0))
        flat.paste(composite, (0, 0), composite)
        # No named/smart-object placeholders: fall back to CV detection of
        # rectangular windows, then punch those contours.
        try:
            from app import cv_utils
            cv_slots = cv_utils.find_slots_fallback_cv(flat)
            for i, s in enumerate(cv_slots):
                bbox = s["bbox"]
                slots.append({
                    "id": f"slot{len(slots)+1}",
                    "x": bbox[0], "y": bbox[1], "w": bbox[2], "h": bbox[3],
                    "rotation": 0, "name": f"CV Photo {i+1}", "source": "cv_fallback",
                    "contour": s["contour"],  # temporary for punching
                })
            if slots:
                flat = cv_utils.smart_punch_holes(flat, slots)
                for s in slots:
                    s.pop("contour", None)  # not JSON serializable
        except ImportError:
            pass


    # 3. Last Resort Fallback: if STILL nothing detected, offer one full-bleed slot
    if not slots:
        margin = int(min(W, H) * 0.06)
        slots.append({
            "id": "slot1",
            "x": margin, "y": margin,
            "w": W - 2 * margin, "h": H - 2 * margin,
            "rotation": 0, "name": "Photo 1", "source": "fallback",
        })

    # Save the final punched images
    flat.save(bg_path, "PNG")
    preview = flat.copy()
    preview.thumbnail((config.WEB_PREVIEW_MAX, config.WEB_PREVIEW_MAX), Image.LANCZOS)
    preview.save(preview_path, "PNG")

    # Sort slots left-to-right, top-to-bottom for predictable auto-fill order.
    slots.sort(key=lambda s: (round(s["y"] / 50), s["x"]))
    for i, s in enumerate(slots, 1):
        s["id"] = f"slot{i}"
        if s["name"].startswith("Photo ") or s["source"] == "fallback" or s["source"] == "cv_fallback":
            s["name"] = f"Photo {i}"

    # Write out each slot's clip mask (its real frame shape). The compositor
    # multiplies the photo's alpha by this, so a photo takes the actual PSD
    # shape instead of a rectangle. Slots with no captured shape (CV / fallback)
    # get a plain white rectangle, which clips to nothing.
    # Only a tiny blur here - the PSD mask already has the softness baked in, and
    # a heavy feather washed the edges out and let the backdrop bleed through.
    shape_feather = max(1, round(min(W, H) * 0.0015))
    for s in slots:
        sw, sh = max(1, int(s["w"])), max(1, int(s["h"]))
        shp = s.pop("_shape", None)
        if shp is None:
            shp = Image.new("L", (sw, sh), 255)
        elif shp.size != (sw, sh):
            fit = Image.new("L", (sw, sh), 0)
            fit.paste(shp, (0, 0))
            shp = fit
        shp = shp.filter(ImageFilter.GaussianBlur(shape_feather))
        mask_name = f"{s['id']}_mask.png"
        shp.save(out_dir / mask_name, "PNG")
        s["mask"] = mask_name

    return {
        "name": name,
        "source": psd_path.name,
        "width_px": W,
        "height_px": H,
        "dpi": dpi,
        "bg_path": str(bg_path),
        "preview_path": str(preview_path),
        "slots": slots,
        "detected": detected_count,
    }
