"""
Renders a finished spread from a template + placements. Same code path for the
on-screen preview (scaled down) and the full-res print master, so the preview
matches the print.

Prefers libvips (pyvips) when it's installed - it streams big photos with
shrink-on-load instead of decoding 100+ MP into RAM, and composites with
premultiplied alpha so the feathered PSD openings don't pick up colour halos
the way straight-alpha Pillow resampling does. Falls back to a plain Pillow
implementation if pyvips isn't around.
"""
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw
Image.MAX_IMAGE_PIXELS = None
import config
from app import adjustments

try:
    import pyvips
    _HAS_VIPS = True
except Exception:                       # pragma: no cover - depends on system libvips
    _HAS_VIPS = False


# --------------------------------------------------------------------------- #
#  libvips fast path
# --------------------------------------------------------------------------- #
def _vips_to_pil(img: "pyvips.Image") -> Image.Image:
    """Materialise a vips image to a PIL image (final canvas only, not sources)."""
    img = img.cast("uchar")
    buf = img.write_to_memory()
    arr = np.frombuffer(buf, dtype=np.uint8).reshape(img.height, img.width, img.bands)
    mode = {1: "L", 3: "RGB", 4: "RGBA"}.get(img.bands, "RGB")
    return Image.fromarray(arr, mode)


def _vips_fill(path: str, box_w: int, box_h: int,
               zoom: float, off_x: float, off_y: float,
               adj=None) -> "pyvips.Image":
    """
    Scale `path` to COVER box_w x box_h (object-fit: cover) using shrink-on-load,
    then crop with zoom/pan. Returns an RGB vips image exactly box_w x box_h
    (clamped if the source is smaller).

    `adj` is the optional non-destructive edit dict on the placement. Geometry
    (flip/90-rotate) is applied to the source before the crop so the photo still
    fills the slot; the colour/light/grade pipeline is applied to the final tile.
    """
    zoom = max(float(zoom), 1.0)
    rot = 0
    if adj:
        try:
            rot = adjustments.normalize(adj)["rotate"]
        except Exception:
            rot = 0
    hdr = pyvips.Image.new_from_file(path)           # header only, no full decode
    pw, ph = hdr.width, hdr.height
    # A 90/270 rotation swaps width/height, so the SOURCE must cover the swapped
    # box for the rotated tile to still fill the slot.
    cover_w, cover_h = (box_h, box_w) if rot in (90, 270) else (box_w, box_h)
    scale = max(cover_w / pw, cover_h / ph) * zoom
    target_w = max(1, math.ceil(pw * scale))

    # thumbnail() does the heavy lifting: shrink-on-load + high-quality reduce,
    # premultiplied if there's alpha, and applies EXIF orientation.
    img = pyvips.Image.thumbnail(path, target_w, height=2 ** 24,
                                 size=pyvips.enums.Size.BOTH)
    img = img.colourspace("srgb")
    if img.hasalpha():
        img = img.flatten(background=[255, 255, 255])
    if img.bands == 1:
        img = img.bandjoin([img, img])              # grayscale -> 3 band

    if adj and adjustments.has_geometry(adj):
        # rot()/flip need random access; the shrink-on-load thumbnail is a
        # sequential JPEG source, so fully decode it first (bounded: it's already
        # shrunk to ~slot size) to avoid libvips "out of order read".
        img = img.copy_memory()
        img = adjustments.apply_geometry_vips(img, adj)

    cw, ch = img.width, img.height
    slack_x, slack_y = cw - box_w, ch - box_h
    left = round(slack_x / 2 + off_x * slack_x / 2)
    top = round(slack_y / 2 + off_y * slack_y / 2)
    left = min(max(0, left), max(0, slack_x))
    top = min(max(0, top), max(0, slack_y))
    tile = img.crop(left, top, min(box_w, cw), min(box_h, ch))

    if adj and not adjustments.is_identity(adj):
        tile = adjustments.apply_vips(tile, adj)
    return tile


def _render_overlay_vips(template: dict, placements: dict, photo_lookup: dict,
                         scale: float, W: int, H: int,
                         bg_path: str, openings_path: Path) -> Image.Image:
    """
    For PSD templates: the design is an opaque backdrop and each photo sits on
    top, clipped to its own placeholder shape, in z-order. The shape comes from
    the PSD (layer alpha intersected with its mask), so a photo takes the real
    frame shape - wave, arch, rounded rect - and the design fills the gaps.
    composite2 premultiplies so soft mask edges don't fringe.
    """
    FORCE = pyvips.enums.Size.FORCE
    base_dir = Path(bg_path).parent

    design = pyvips.Image.thumbnail(bg_path, W, height=H,
                                    size=FORCE).colourspace("srgb")
    if design.hasalpha():
        design = design.flatten(background=[255, 255, 255])

    # photos get stacked onto this; tag it sRGB or composite2 won't colour-match
    photolayer = pyvips.Image.black(W, H, bands=4).copy(interpretation="srgb")
    for slot in template["slots"]:
        placement = placements.get(slot["id"])
        if not (placement and placement.get("photo_id") is not None):
            continue
        photo_path = photo_lookup.get(int(placement["photo_id"]))
        if not photo_path or not Path(photo_path).exists():
            continue
        sx, sy = round(slot["x"] * scale), round(slot["y"] * scale)
        sw = max(1, round(slot["w"] * scale))
        sh = max(1, round(slot["h"] * scale))
        try:
            tile = _vips_fill(photo_path, sw, sh,
                              placement.get("zoom", 1.0),
                              placement.get("offset_x", 0.0),
                              placement.get("offset_y", 0.0),
                              adj=placement.get("adj"))

            # Clip the photo to this slot's exact shape. _vips_fill may clamp the
            # tile smaller than sw x sh when the source is small, so size the mask
            # to the tile we actually have.
            mask_name = slot.get("mask")
            mask_path = base_dir / mask_name if mask_name else None
            if mask_path and mask_path.exists():
                # decode the mask fully up front, else composite2's random
                # access trips libvips' "out of order read" on the PNG source
                shape = pyvips.Image.thumbnail(str(mask_path), tile.width,
                                               height=tile.height,
                                               size=FORCE).copy_memory()
                if shape.bands > 1:
                    shape = shape.extract_band(0)
                tile = tile.bandjoin(shape)            # RGBA, shaped alpha
            else:
                tile = tile.bandjoin(255)              # no mask -> rectangle

            rot = slot.get("rotation", 0) or 0
            if rot:
                # Rotate the shaped tile premultiplied so the soft alpha edge
                # doesn't pick up colour fringes.
                tile = tile.premultiply().rotate(-rot).unpremultiply()
                ox = max(0, (tile.width - sw) // 2)
                oy = max(0, (tile.height - sh) // 2)
                tile = tile.crop(ox, oy, min(sw, tile.width), min(sh, tile.height))

            photolayer = photolayer.composite2(tile, pyvips.enums.BlendMode.OVER,
                                               x=sx, y=sy)
        except Exception:
            continue

    out = design.bandjoin(255).composite2(photolayer, pyvips.enums.BlendMode.OVER)
    if out.hasalpha():
        out = out.flatten(background=[255, 255, 255])
    return _vips_to_pil(out)


def _render_spread_vips(template: dict, placements: dict, photo_lookup: dict,
                        scale: float, show_empty: bool) -> Image.Image:
    W = max(1, round(template["width_px"] * scale))
    H = max(1, round(template["height_px"] * scale))

    # PSD templates ship a feathered openings sidecar -> use the overlay model.
    bg_path = template.get("bg_path")
    if bg_path:
        openings_path = Path(bg_path).with_name("openings.png")
        if openings_path.exists():
            return _render_overlay_vips(template, placements, photo_lookup,
                                        scale, W, H, bg_path, openings_path)

    # Opaque base layer for the photos (RGBA so compositing stays premultiplied).
    base = (pyvips.Image.black(W, H)
            .new_from_image([245, 245, 245]).cast("uchar")
            .copy(interpretation="srgb"))
    base = base.bandjoin(255)

    for slot in template["slots"]:
        sx, sy = round(slot["x"] * scale), round(slot["y"] * scale)
        sw = max(1, round(slot["w"] * scale))
        sh = max(1, round(slot["h"] * scale))

        placement = placements.get(slot["id"])
        if not (placement and placement.get("photo_id") is not None):
            continue
        photo_path = photo_lookup.get(int(placement["photo_id"]))
        if not photo_path or not Path(photo_path).exists():
            continue

        try:
            tile = _vips_fill(photo_path, sw, sh,
                              placement.get("zoom", 1.0),
                              placement.get("offset_x", 0.0),
                              placement.get("offset_y", 0.0),
                              adj=placement.get("adj"))
            rot = slot.get("rotation", 0) or 0
            if rot:
                tile = tile.rotate(-rot)
                # keep the slot footprint: centre-crop back to sw x sh
                ox = max(0, (tile.width - sw) // 2)
                oy = max(0, (tile.height - sh) // 2)
                tile = tile.crop(ox, oy, min(sw, tile.width), min(sh, tile.height))
            if not tile.hasalpha():
                tile = tile.bandjoin(255)
            base = base.composite2(tile, pyvips.enums.BlendMode.OVER, x=sx, y=sy)
        except Exception:
            continue

    # Design layer over the photos. thumbnail() resizes with premultiplied alpha,
    # so the feathered openings blend without coloured fringes.
    bg_path = template.get("bg_path")
    if bg_path and Path(bg_path).exists():
        design = pyvips.Image.thumbnail(bg_path, W, height=H,
                                        size=pyvips.enums.Size.FORCE)
        design = design.colourspace("srgb")
        if not design.hasalpha():
            design = design.bandjoin(255)
        base = base.composite2(design, pyvips.enums.BlendMode.OVER)

    out = base.flatten(background=[245, 245, 245]) if base.hasalpha() else base
    return _vips_to_pil(out)


# --------------------------------------------------------------------------- #
#  Pillow fallback (used only when libvips is unavailable)
# --------------------------------------------------------------------------- #
def _cover_crop(photo: Image.Image, box_w: int, box_h: int,
                zoom: float = 1.0, off_x: float = 0.0, off_y: float = 0.0) -> Image.Image:
    pw, ph = photo.size
    scale = max(box_w / pw, box_h / ph) * max(zoom, 1.0)
    new_w, new_h = max(1, int(pw * scale)), max(1, int(ph * scale))
    resized = photo.resize((new_w, new_h), Image.LANCZOS)
    slack_x, slack_y = new_w - box_w, new_h - box_h
    left = int(slack_x / 2 + (off_x * slack_x / 2))
    top = int(slack_y / 2 + (off_y * slack_y / 2))
    left = max(0, min(left, slack_x))
    top = max(0, min(top, slack_y))
    return resized.crop((left, top, left + box_w, top + box_h))


def _render_spread_pil(template: dict, placements: dict, photo_lookup: dict,
                       scale: float, show_empty: bool) -> Image.Image:
    W = max(1, int(template["width_px"] * scale))
    H = max(1, int(template["height_px"] * scale))
    base = Image.new("RGB", (W, H), (245, 245, 245))
    draw = ImageDraw.Draw(base)

    for slot in template["slots"]:
        sx, sy = int(slot["x"] * scale), int(slot["y"] * scale)
        sw, sh = max(1, int(slot["w"] * scale)), max(1, int(slot["h"] * scale))
        placement = placements.get(slot["id"])
        if placement and placement.get("photo_id") is not None:
            photo_path = photo_lookup.get(int(placement["photo_id"]))
            if not photo_path or not Path(photo_path).exists():
                continue
            if scale < 1.0:
                thumb_path = config.THUMB_DIR / f"{placement['photo_id']}.jpg"
                if thumb_path.exists():
                    photo_path = str(thumb_path)
            try:
                photo = Image.open(photo_path).convert("RGBA")
                adj = placement.get("adj")
                if adj:
                    photo = adjustments.apply_geometry_pil(photo, adj)
                filled = _cover_crop(photo, sw, sh,
                                     zoom=float(placement.get("zoom", 1.0)),
                                     off_x=float(placement.get("offset_x", 0.0)),
                                     off_y=float(placement.get("offset_y", 0.0)))
                if adj:
                    filled = adjustments.apply_pil(filled, adj)
                rot = slot.get("rotation", 0)
                if rot:
                    filled = filled.rotate(-rot, expand=False)
                if filled.mode == "RGBA":
                    base.paste(filled, (sx, sy), filled.split()[3])
                else:
                    base.paste(filled, (sx, sy))
            except Exception:
                pass
        elif show_empty:
            draw.rectangle([sx, sy, sx + sw, sy + sh],
                           outline=(120, 120, 130), width=max(1, int(2 * scale)))

    bg_path = template.get("bg_path")
    if bg_path and Path(bg_path).exists():
        template_layer = Image.open(bg_path).convert("RGBA").resize((W, H), Image.LANCZOS)
        base.paste(template_layer, (0, 0), template_layer)
    return base


# --------------------------------------------------------------------------- #
#  Public entry point
# --------------------------------------------------------------------------- #
def render_spread(template: dict, placements: dict, photo_lookup: dict,
                  scale: float = 1.0, show_empty: bool = True) -> Image.Image:
    """
    template      : template row dict (with 'slots', 'bg_path', width/height)
    placements    : { slot_id: {photo_id, zoom, offset_x, offset_y} }
    photo_lookup  : { photo_id: filesystem path to the original photo }
    scale         : 1.0 = full print resolution; <1 for fast previews.
    show_empty    : draw a guide box for slots with no photo yet (Pillow path).

    Returns a PIL.Image so all existing callers (.size/.crop/.save) keep working.
    """
    if _HAS_VIPS:
        try:
            return _render_spread_vips(template, placements, photo_lookup, scale, show_empty)
        except Exception:
            pass                         # fall back rather than fail a render
    return _render_spread_pil(template, placements, photo_lookup, scale, show_empty)
