"""
Per-photo edits - exposure, colour, grading, geometry, etc.

Edits live in an `adj` dict on the placement and get applied at render time, so
the original file is never modified. Order is roughly: geometry, then white
balance + exposure (in linear light), tone curve, saturation/vibrance, b&w,
split-tone, clarity/sharpen, vignette.

Each step is wrapped in try/except - if one fails we skip it instead of killing
the whole render. Every slider defaults to 0, which is a no-op.
"""
from __future__ import annotations
import colorsys

try:
    import pyvips
    _HAS_VIPS = True
except Exception:                       # pragma: no cover
    _HAS_VIPS = False

try:
    from PIL import Image, ImageEnhance, ImageOps
    _HAS_PIL = True
except Exception:                       # pragma: no cover
    _HAS_PIL = False


# slider key -> default. 0 / False everywhere means "no edit" (identity).
DEFAULTS = {
    # light
    "exposure": 0.0, "contrast": 0.0, "brightness": 0.0,
    "highlights": 0.0, "shadows": 0.0, "whites": 0.0, "blacks": 0.0,
    # colour
    "temp": 0.0, "tint": 0.0, "saturation": 0.0, "vibrance": 0.0,
    "bw": False,
    # effects
    "clarity": 0.0, "sharpen": 0.0, "vignette": 0.0,
    # split-tone colour grading
    "gradeShadowHue": 215.0, "gradeShadowSat": 0.0,
    "gradeHighlightHue": 45.0, "gradeHighlightSat": 0.0,
    # geometry
    "rotate": 0, "flipH": False, "flipV": False,
}

# One-click looks = bundles of slider values (the same model most apps use for
# "presets"). Only the keys that differ from DEFAULTS need to be listed.
PRESETS = {
    "none": {},
    "vivid":      {"contrast": 18, "saturation": 22, "clarity": 18, "vibrance": 14},
    "soft":       {"contrast": -14, "highlights": -18, "shadows": 20, "clarity": -10},
    "warmfilm":   {"temp": 26, "contrast": 10, "blacks": 14,
                   "gradeShadowHue": 35, "gradeShadowSat": 16,
                   "gradeHighlightHue": 50, "gradeHighlightSat": 12, "saturation": -6},
    "cool":       {"temp": -28, "tint": -6, "contrast": 8, "saturation": 6},
    "mono":       {"bw": True, "contrast": 16, "clarity": 12},
    "matte":      {"blacks": 26, "contrast": -10, "highlights": -10,
                   "gradeShadowHue": 60, "gradeShadowSat": 10},
    "punch":      {"exposure": 6, "contrast": 24, "vibrance": 26, "clarity": 22, "sharpen": 30},
}

_NUMERIC = [k for k, v in DEFAULTS.items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
_BOOL = [k for k, v in DEFAULTS.items() if isinstance(v, bool)]


def normalize(adj) -> dict:
    """Merge a (possibly partial / preset-named) adj onto DEFAULTS and clamp."""
    out = dict(DEFAULTS)
    if not adj:
        return out
    if isinstance(adj, str):                      # a bare preset name
        adj = {"preset": adj}
    if isinstance(adj, dict):
        preset = adj.get("preset")
        if preset and preset in PRESETS:
            out.update(PRESETS[preset])
        for k in _NUMERIC:
            if k in adj and adj[k] is not None:
                try:
                    out[k] = float(adj[k])
                except (TypeError, ValueError):
                    pass
        for k in _BOOL:
            if k in adj and adj[k] is not None:
                out[k] = bool(adj[k])
        try:
            out["rotate"] = int(adj.get("rotate", out["rotate"])) % 360
        except (TypeError, ValueError):
            out["rotate"] = 0
    # clamp the -100..100 sliders
    for k in ("exposure", "contrast", "brightness", "highlights", "shadows",
              "whites", "blacks", "temp", "tint", "saturation", "vibrance",
              "clarity", "sharpen", "vignette"):
        out[k] = max(-100.0, min(100.0, out[k]))
    return out


def is_identity(adj) -> bool:
    """True when nothing would change, so the compositor can skip all work."""
    a = normalize(adj)
    for k in _NUMERIC:
        if k in ("gradeShadowHue", "gradeShadowSat", "gradeHighlightHue", "gradeHighlightSat"):
            continue
        if abs(a[k] - DEFAULTS[k]) > 1e-6:
            return False
    if a["gradeShadowSat"] > 0.5 or a["gradeHighlightSat"] > 0.5:
        return False
    if a["bw"] or a["flipH"] or a["flipV"] or a["rotate"]:
        return False
    return True


def has_geometry(adj) -> bool:
    a = normalize(adj)
    return bool(a["flipH"] or a["flipV"] or a["rotate"])


# --------------------------------------------------------------------------- #
#  geometry (applied to the source BEFORE the slot crop)
# --------------------------------------------------------------------------- #
def apply_geometry_vips(img: "pyvips.Image", adj: dict) -> "pyvips.Image":
    a = normalize(adj)
    try:
        if a["flipH"]:
            img = img.fliphor()
        if a["flipV"]:
            img = img.flipver()
        rot = a["rotate"]
        if rot == 90:
            img = img.rot(pyvips.enums.Angle.D90)
        elif rot == 180:
            img = img.rot(pyvips.enums.Angle.D180)
        elif rot == 270:
            img = img.rot(pyvips.enums.Angle.D270)
    except Exception:
        pass
    return img


# --------------------------------------------------------------------------- #
#  tone curve LUT (blacks/whites/shadows/highlights/brightness/contrast)
# --------------------------------------------------------------------------- #
def _tone_lut(a: dict) -> "pyvips.Image | None":
    if not any(abs(a[k]) > 1e-6 for k in
               ("blacks", "whites", "shadows", "highlights", "brightness", "contrast")):
        return None
    bl, wh = a["blacks"] / 100.0, a["whites"] / 100.0
    sh, hi = a["shadows"] / 100.0, a["highlights"] / 100.0
    br, co = a["brightness"] / 100.0, a["contrast"] / 100.0
    vals = []
    for i in range(256):
        x = i / 255.0
        # region weights (smooth, clamped)
        black_w = max(0.0, 1.0 - x / 0.25)
        white_w = max(0.0, (x - 0.75) / 0.25)
        shadow_w = max(0.0, 1.0 - x / 0.5)
        highlight_w = max(0.0, (x - 0.5) / 0.5)
        x += bl * 0.30 * black_w
        x += wh * 0.30 * white_w
        x += sh * 0.50 * shadow_w
        x += hi * 0.50 * highlight_w
        x += br * 0.30 * (x * (1.0 - x) * 4.0)       # midtone brightness
        x = (x - 0.5) * (1.0 + co) + 0.5             # contrast pivot at mid
        vals.append(max(0, min(255, round(x * 255.0))))
    lut = pyvips.Image.new_from_array([vals]).cast("uchar")
    return lut


# --------------------------------------------------------------------------- #
#  main pixel pipeline
# --------------------------------------------------------------------------- #
def apply_vips(img: "pyvips.Image", adj) -> "pyvips.Image":
    """Apply colour/light/grading/effects to an sRGB vips image. Geometry is
    handled separately (apply_geometry_vips) before the crop."""
    if not _HAS_VIPS:
        return img
    a = normalize(adj)
    if is_identity(a):
        return img

    try:
        img = img.colourspace("srgb")
        if img.hasalpha():
            img = img.flatten(background=[255, 255, 255])
        if img.bands == 1:
            img = img.bandjoin([img, img])
        img = img[:3] if img.bands > 3 else img
    except Exception:
        return img

    # ---- white balance + exposure, in linear light ----
    try:
        if abs(a["temp"]) > 1e-6 or abs(a["tint"]) > 1e-6 or abs(a["exposure"]) > 1e-6:
            f = (img.cast("float") / 255.0)
            lin = f.pow(2.2)
            if abs(a["exposure"]) > 1e-6:
                lin = lin * (2.0 ** (a["exposure"] / 50.0))     # +-2 EV at +-100
            if abs(a["temp"]) > 1e-6:
                t = a["temp"] / 100.0                            # warm -> +R, -B
                lin = lin * [1.0 + 0.45 * t, 1.0, 1.0 - 0.45 * t]
            if abs(a["tint"]) > 1e-6:
                ti = a["tint"] / 100.0                           # + magenta, - green
                lin = lin * [1.0, 1.0 - 0.35 * ti, 1.0]
            img = (lin.pow(1.0 / 2.2) * 255.0).cast("uchar")
    except Exception:
        pass

    # ---- tone curve ----
    try:
        lut = _tone_lut(a)
        if lut is not None:
            img = img.maplut(lut)
    except Exception:
        pass

    # ---- saturation / vibrance / B&W (in LCh) ----
    try:
        if a["bw"] or abs(a["saturation"]) > 1e-6 or abs(a["vibrance"]) > 1e-6:
            lch = img.colourspace("lch")
            L = lch.extract_band(0)
            C = lch.extract_band(1)
            h = lch.extract_band(2)
            if a["bw"]:
                C = C * 0.0
            else:
                if abs(a["saturation"]) > 1e-6:
                    C = C * (1.0 + a["saturation"] / 100.0)
                if abs(a["vibrance"]) > 1e-6:
                    Cn = (C / 100.0)
                    Cn = (Cn > 1.0).ifthenelse(1.0, Cn)
                    C = C * (1.0 + (a["vibrance"] / 100.0) * (1.0 - Cn))
                C = (C < 0).ifthenelse(0, C)
            img = L.bandjoin([C, h]).copy(interpretation="lch").colourspace("srgb")
    except Exception:
        pass

    # ---- split-tone colour grading ----
    try:
        ss, hs = a["gradeShadowSat"] / 100.0, a["gradeHighlightSat"] / 100.0
        if ss > 0.005 or hs > 0.005:
            f = img.cast("float") / 255.0
            r, g, b = f.extract_band(0), f.extract_band(1), f.extract_band(2)
            Y = r * 0.2126 + g * 0.7152 + b * 0.0722
            if ss > 0.005:
                sr, sg, sb = colorsys.hsv_to_rgb(a["gradeShadowHue"] / 360.0, 1.0, 1.0)
                w = (1.0 - Y) * (ss * 0.5)
                r = r + w * (sr - r); g = g + w * (sg - g); b = b + w * (sb - b)
            if hs > 0.005:
                hr, hg, hb = colorsys.hsv_to_rgb(a["gradeHighlightHue"] / 360.0, 1.0, 1.0)
                w = Y * (hs * 0.5)
                r = r + w * (hr - r); g = g + w * (hg - g); b = b + w * (hb - b)
            img = (r.bandjoin([g, b]) * 255.0).cast("uchar")
    except Exception:
        pass

    # ---- clarity (large-radius local contrast) ----
    try:
        if abs(a["clarity"]) > 1e-6:
            sigma = max(2.0, 0.012 * min(img.width, img.height))
            blur = img.gaussblur(sigma)
            amt = a["clarity"] / 100.0
            img = (img.cast("float") + amt * 0.8 * (img.cast("float") - blur.cast("float"))).cast("uchar")
    except Exception:
        pass

    # ---- sharpen ----
    try:
        if a["sharpen"] > 1e-6:
            img = img.sharpen(sigma=1.0, m1=0.0, m2=1.0 + 2.5 * a["sharpen"] / 100.0)
    except Exception:
        pass

    # ---- vignette ----
    try:
        if abs(a["vignette"]) > 1e-6:
            w, h = img.width, img.height
            xy = pyvips.Image.xyz(w, h)
            dx = (xy.extract_band(0) - w / 2.0) / (w / 2.0)
            dy = (xy.extract_band(1) - h / 2.0) / (h / 2.0)
            r2 = (dx * dx + dy * dy)                          # ~0 centre, ~2 corners
            v = a["vignette"] / 100.0                          # neg darkens edges
            factor = (1.0 + v * 0.9 * r2)
            factor = (factor < 0).ifthenelse(0, factor)
            img = (img.cast("float") * factor).cast("uchar")
    except Exception:
        pass

    return img


# --------------------------------------------------------------------------- #
#  Pillow fallback (subset; used only when the vips render path is unavailable)
# --------------------------------------------------------------------------- #
def apply_geometry_pil(img, adj):
    if not _HAS_PIL:
        return img
    a = normalize(adj)
    try:
        if a["flipH"]:
            img = ImageOps.mirror(img)
        if a["flipV"]:
            img = ImageOps.flip(img)
        if a["rotate"]:
            img = img.rotate(-a["rotate"], expand=True)
    except Exception:
        pass
    return img


def apply_pil(img, adj):
    """Best-effort subset (exposure/brightness, contrast, saturation, B&W) for
    the Pillow fallback. The libvips path is the full, authoritative pipeline."""
    if not _HAS_PIL:
        return img
    a = normalize(adj)
    if is_identity(a):
        return img
    try:
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        if a["bw"]:
            img = ImageOps.grayscale(img).convert(img.mode)
        bright = 1.0 + (a["brightness"] + a["exposure"]) / 150.0
        if abs(bright - 1.0) > 1e-3:
            img = ImageEnhance.Brightness(img).enhance(max(0.0, bright))
        if abs(a["contrast"]) > 1e-6:
            img = ImageEnhance.Contrast(img).enhance(max(0.0, 1.0 + a["contrast"] / 100.0))
        if not a["bw"] and abs(a["saturation"]) > 1e-6:
            img = ImageEnhance.Color(img).enhance(max(0.0, 1.0 + a["saturation"] / 100.0))
        if a["sharpen"] > 1e-6:
            img = ImageEnhance.Sharpness(img).enhance(1.0 + a["sharpen"] / 100.0)
    except Exception:
        pass
    return img
