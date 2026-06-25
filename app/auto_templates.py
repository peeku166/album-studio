"""
Builds simple, clean album templates without a PSD - just colour palettes and
layout presets, drawn with Pillow. Output plugs into the same template/editor
pipeline as the parsed PSDs.
"""
import json
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
Image.MAX_IMAGE_PIXELS = None
import config

# ---------------------------------------------------------------------------
# Palettes
# ---------------------------------------------------------------------------

PALETTES = [
    {
        "id": "ivory-charcoal",
        "name": "Ivory & Charcoal",
        "bg": "#F5F0EB",
        "accent": "#3A3A3A",
        "text": "#2E2E2E",
        "vibe": "Classic wedding",
    },
    {
        "id": "soft-sage",
        "name": "Soft Sage",
        "bg": "#E8EDE5",
        "accent": "#6B7F6B",
        "text": "#3E4A3E",
        "vibe": "Earthy, organic",
    },
    {
        "id": "warm-blush",
        "name": "Warm Blush",
        "bg": "#F7EDED",
        "accent": "#C4A08A",
        "text": "#5E4638",
        "vibe": "Romantic, warm",
    },
    {
        "id": "slate-stone",
        "name": "Slate & Stone",
        "bg": "#2C2F33",
        "accent": "#8A8D91",
        "text": "#D0D0D0",
        "vibe": "Modern dark",
    },
    {
        "id": "ocean-mist",
        "name": "Ocean Mist",
        "bg": "#EDF2F4",
        "accent": "#5B8FA8",
        "text": "#2B4A5A",
        "vibe": "Cool, coastal",
    },
    {
        "id": "mocha",
        "name": "Mocha",
        "bg": "#3B2F2F",
        "accent": "#C9A87C",
        "text": "#E8DDD0",
        "vibe": "Rich, dark warm",
    },
    {
        "id": "cloud-white",
        "name": "Cloud White",
        "bg": "#FFFFFF",
        "accent": "#D4D4D4",
        "text": "#4A4A4A",
        "vibe": "Ultra-clean",
    },
    {
        "id": "midnight",
        "name": "Midnight",
        "bg": "#1A1A2E",
        "accent": "#E0C097",
        "text": "#E8E0D4",
        "vibe": "Dramatic, premium",
    },
    {
        "id": "minimalist-beige",
        "name": "Minimalist Beige",
        "bg": "#F9F6F0",
        "accent": "#E2DCD0",
        "text": "#4A4640",
        "vibe": "Soft, minimal, neutral",
    },
    {
        "id": "pure-black",
        "name": "Pure Black",
        "bg": "#000000",
        "accent": "#333333",
        "text": "#FFFFFF",
        "vibe": "Ultra-minimalist, gallery style",
    },
]

# ---------------------------------------------------------------------------
# Page-size presets  (width × height in inches, converted at chosen DPI)
# ---------------------------------------------------------------------------

SIZE_PRESETS = [
    # Landscape
    {"id": "18x12",  "name": "18 × 12 in",  "w_in": 18,   "h_in": 12,    "desc": "Large landscape"},
    {"id": "14x11",  "name": "14 × 11 in",  "w_in": 14,   "h_in": 11,    "desc": "Wide landscape"},
    {"id": "10x8",   "name": "10 × 8 in",   "w_in": 10,   "h_in": 8,     "desc": "Small landscape"},
    # Portrait
    {"id": "12x18",  "name": "12 × 18 in",  "w_in": 12,   "h_in": 18,    "desc": "Large portrait"},
    {"id": "11x14",  "name": "11 × 14 in",  "w_in": 11,   "h_in": 14,    "desc": "Wide portrait"},
    {"id": "8x10",   "name": "8 × 10 in",   "w_in": 8,    "h_in": 10,    "desc": "Small portrait"},
]

# ---------------------------------------------------------------------------
# Layouts  (slot positions are expressed as fractions of the page)
# ---------------------------------------------------------------------------

def _px(frac, total):
    """Convert a fraction to an integer pixel value."""
    return int(round(frac * total))


def _slots_single(w, h, pad):
    """One full-bleed photo with padding."""
    return [
        {"id": "s1", "name": "Photo",
         "x": pad, "y": pad, "w": w - 2 * pad, "h": h - 2 * pad, "rotation": 0},
    ]


def _slots_duo(w, h, pad):
    """Two photos side by side."""
    gap = pad
    slot_w = (w - 2 * pad - gap) // 2
    slot_h = h - 2 * pad
    return [
        {"id": "s1", "name": "Left",
         "x": pad, "y": pad, "w": slot_w, "h": slot_h, "rotation": 0},
        {"id": "s2", "name": "Right",
         "x": pad + slot_w + gap, "y": pad, "w": slot_w, "h": slot_h, "rotation": 0},
    ]


def _slots_trio(w, h, pad):
    """1 large on top + 2 small on the bottom."""
    gap = pad
    top_h = int((h - 2 * pad - gap) * 0.6)
    bot_h = h - 2 * pad - gap - top_h
    bot_w = (w - 2 * pad - gap) // 2
    return [
        {"id": "s1", "name": "Feature",
         "x": pad, "y": pad, "w": w - 2 * pad, "h": top_h, "rotation": 0},
        {"id": "s2", "name": "Bottom Left",
         "x": pad, "y": pad + top_h + gap, "w": bot_w, "h": bot_h, "rotation": 0},
        {"id": "s3", "name": "Bottom Right",
         "x": pad + bot_w + gap, "y": pad + top_h + gap, "w": bot_w, "h": bot_h, "rotation": 0},
    ]


def _slots_grid4(w, h, pad):
    """2×2 grid."""
    gap = pad
    slot_w = (w - 2 * pad - gap) // 2
    slot_h = (h - 2 * pad - gap) // 2
    return [
        {"id": "s1", "name": "Top Left",
         "x": pad, "y": pad, "w": slot_w, "h": slot_h, "rotation": 0},
        {"id": "s2", "name": "Top Right",
         "x": pad + slot_w + gap, "y": pad, "w": slot_w, "h": slot_h, "rotation": 0},
        {"id": "s3", "name": "Bottom Left",
         "x": pad, "y": pad + slot_h + gap, "w": slot_w, "h": slot_h, "rotation": 0},
        {"id": "s4", "name": "Bottom Right",
         "x": pad + slot_w + gap, "y": pad + slot_h + gap, "w": slot_w, "h": slot_h, "rotation": 0},
    ]


def _slots_mosaic(w, h, pad):
    """1 large left + 2 stacked right."""
    gap = pad
    left_w = int((w - 2 * pad - gap) * 0.6)
    right_w = w - 2 * pad - gap - left_w
    right_h = (h - 2 * pad - gap) // 2
    return [
        {"id": "s1", "name": "Feature",
         "x": pad, "y": pad, "w": left_w, "h": h - 2 * pad, "rotation": 0},
        {"id": "s2", "name": "Top Right",
         "x": pad + left_w + gap, "y": pad, "w": right_w, "h": right_h, "rotation": 0},
        {"id": "s3", "name": "Bottom Right",
         "x": pad + left_w + gap, "y": pad + right_h + gap, "w": right_w, "h": right_h, "rotation": 0},
    ]


def _slots_mosaic5(w, h, pad):
    """1 large top + 4 small bottom."""
    gap = pad
    top_h = int((h - 2 * pad - gap) * 0.5)
    bot_h = h - 2 * pad - gap - top_h
    bot_w = (w - 2 * pad - 3 * gap) // 4
    slots = [{"id": "s1", "name": "Feature", "x": pad, "y": pad, "w": w - 2 * pad, "h": top_h, "rotation": 0}]
    for i in range(4):
        slots.append({"id": f"s{i+2}", "name": f"Bottom {i+1}",
                      "x": pad + i * (bot_w + gap), "y": pad + top_h + gap, "w": bot_w, "h": bot_h, "rotation": 0})
    return slots

def _slots_grid6(w, h, pad):
    """2×3 grid."""
    gap = pad
    slot_w = (w - 2 * pad - 2 * gap) // 3
    slot_h = (h - 2 * pad - gap) // 2
    slots = []
    for r in range(2):
        for c in range(3):
            slots.append({"id": f"s{r*3+c+1}", "name": f"R{r+1} C{c+1}",
                          "x": pad + c * (slot_w + gap), "y": pad + r * (slot_h + gap), "w": slot_w, "h": slot_h, "rotation": 0})
    return slots

def _slots_mosaic7(w, h, pad):
    """3 top + 4 bottom."""
    gap = pad
    top_h = (h - 2 * pad - gap) // 2
    bot_h = h - 2 * pad - gap - top_h
    top_w = (w - 2 * pad - 2 * gap) // 3
    bot_w = (w - 2 * pad - 3 * gap) // 4
    slots = []
    for c in range(3):
        slots.append({"id": f"s{c+1}", "name": f"Top {c+1}",
                      "x": pad + c * (top_w + gap), "y": pad, "w": top_w, "h": top_h, "rotation": 0})
    for c in range(4):
        slots.append({"id": f"s{c+4}", "name": f"Bottom {c+1}",
                      "x": pad + c * (bot_w + gap), "y": pad + top_h + gap, "w": bot_w, "h": bot_h, "rotation": 0})
    return slots

def _slots_grid8(w, h, pad):
    """2x4 grid."""
    gap = pad
    slot_w = (w - 2 * pad - 3 * gap) // 4
    slot_h = (h - 2 * pad - gap) // 2
    slots = []
    for r in range(2):
        for c in range(4):
            slots.append({"id": f"s{r*4+c+1}", "name": f"R{r+1} C{c+1}",
                          "x": pad + c * (slot_w + gap), "y": pad + r * (slot_h + gap), "w": slot_w, "h": slot_h, "rotation": 0})
    return slots

LAYOUTS = {
    "single": {"name": "Single",  "desc": "1 full-bleed photo",      "fn": _slots_single},
    "duo":    {"name": "Duo",     "desc": "2 side by side",           "fn": _slots_duo},
    "trio":   {"name": "Trio",    "desc": "1 large + 2 small",        "fn": _slots_trio},
    "grid-4": {"name": "Grid",    "desc": "2×2 grid",                 "fn": _slots_grid4},
    "mosaic": {"name": "Mosaic",  "desc": "1 large + 2 stacked",      "fn": _slots_mosaic},
    "mosaic-5": {"name": "Mosaic 5", "desc": "1 top + 4 bottom",      "fn": _slots_mosaic5},
    "grid-6": {"name": "Grid 6",  "desc": "2×3 grid",                 "fn": _slots_grid6},
    "mosaic-7": {"name": "Mosaic 7", "desc": "3 top + 4 bottom",      "fn": _slots_mosaic7},
    "grid-8": {"name": "Grid 8",  "desc": "2×4 grid",                 "fn": _slots_grid8},
}


def _hex_to_rgb(hex_str: str):
    """Convert '#RRGGBB' to an (R, G, B) tuple."""
    h = hex_str.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------

import itertools
import math as _math


def _best_num_rows(photo_aspects: list, width_px: int, height_px: int,
                   pad: int, gap: int) -> int:
    """
    Try every row count from 1..n and return the one that minimises total
    cropping (ratio of slot aspect to photo aspect, summed across all slots).
    Uses sorted photo order as a cheap proxy - the permutation search that
    follows refines placement within the chosen row count.
    """
    n = len(photo_aspects)
    inner_w = width_px - 2 * pad
    inner_h = height_px - 2 * pad
    sorted_a = sorted(photo_aspects)

    best_r, best_cost = 1, float('inf')
    for r in range(1, n + 1):
        chunk = _math.ceil(n / r)
        rows = [sorted_a[i:i + chunk] for i in range(0, n, chunk)]
        actual_r = len(rows)

        unscaled_h = []
        for row in rows:
            S = sum(row)
            k = len(row)
            avail_w = inner_w - (k - 1) * gap
            unscaled_h.append(avail_w / S if S > 0 else inner_h)

        total_u = sum(unscaled_h)
        avail_h = inner_h - (actual_r - 1) * gap
        if total_u <= 0:
            continue
        scaled_h = [u / total_u * avail_h for u in unscaled_h]

        cost = 0.0
        for ri, row in enumerate(rows):
            S = sum(row)
            k = len(row)
            rh = scaled_h[ri]
            avail_w = inner_w - (k - 1) * gap
            for a in row:
                sw = (a / S) * avail_w if S > 0 else avail_w
                sa = sw / rh if rh > 0 else 1.0
                cost += max(sa / a, a / sa) if a > 0 else 1.0

        if cost < best_cost:
            best_cost, best_r = cost, r

    return best_r


def generate_smart_template(
    photo_aspects: list[float],
    palette_id: str,
    name: str,
    size_id: str,
    dpi: int = 300,
    out_dir: Path | None = None,
) -> dict:
    """
    Dynamically generates a template tailored to the specific aspect ratios of a group of photos.
    """
    palette = next((p for p in PALETTES if p["id"] == palette_id), None)
    if palette is None:
        raise ValueError(f"Unknown palette: {palette_id}")
        
    preset = next((s for s in SIZE_PRESETS if s["id"] == size_id), None)
    if preset is None:
        raise ValueError(f"Unknown size preset: {size_id}")
        
    width_px = int(round(preset["w_in"] * dpi))
    height_px = int(round(preset["h_in"] * dpi))
    
    bg_rgb = _hex_to_rgb(palette["bg"])
    accent_rgb = _hex_to_rgb(palette["accent"])
    pad = max(1, int(min(width_px, height_px) * 0.03))
    
    # --- Compute dynamic slots ---
    inner_w = width_px - 2 * pad
    inner_h = height_px - 2 * pad
    gap = pad
    n = len(photo_aspects)
    slots = []
    
    if n > 0:
        if n == 1:
            slots = [{"id": "s1", "name": "Photo 1", "x": pad, "y": pad, "w": inner_w, "h": inner_h, "rotation": 0}]
        else:
            import math
            num_rows = _best_num_rows(photo_aspects, width_px, height_px, pad, gap)
            chunk_size = (n + num_rows - 1) // num_rows

            best_cost = float('inf')
            best_slots = []

            # Cap permutations to avoid factorial blow-up for many photos
            perms_iter = (itertools.permutations(photo_aspects)
                          if math.factorial(n) <= 720 else [tuple(photo_aspects)])

            for perm in perms_iter:
                rows = []
                for i in range(0, n, chunk_size):
                    rows.append(perm[i:i+chunk_size])
                    
                unscaled_h = []
                for r in rows:
                    S = sum(r)
                    k = len(r)
                    available_w = inner_w - (k - 1) * gap
                    unscaled_h.append(available_w / S)
                    
                total_unscaled = sum(unscaled_h)
                available_h = inner_h - (len(rows) - 1) * gap
                scaled_h = [uh / total_unscaled * available_h for uh in unscaled_h]
                
                cost = 0
                temp_slots = []
                current_y = pad
                idx = 1
                
                for r_idx, r in enumerate(rows):
                    k = len(r)
                    row_h = scaled_h[r_idx]
                    int_row_h = int(round(row_h))
                    S = sum(r)
                    available_w = inner_w - (k - 1) * gap
                    current_x = pad
                    
                    for c_idx, a in enumerate(r):
                        slot_w_float = (a / S) * available_w
                        slot_w = int(round(slot_w_float))
                        if c_idx == k - 1:
                            slot_w = width_px - pad - current_x
                            
                        # Calculate cropping cost
                        s_aspect = slot_w / int_row_h if int_row_h > 0 else 1.0
                        crop = max(s_aspect / a, a / s_aspect)
                        cost += crop ** 2
                        
                        temp_slots.append({
                            "id": f"s{idx}", "name": f"Photo {idx}",
                            "x": current_x, "y": current_y,
                            "w": slot_w, "h": int_row_h, "rotation": 0,
                            "aspect": a # keep track of original aspect to map back later
                        })
                        current_x += slot_w + gap
                        idx += 1
                    current_y += int_row_h + gap
                    
                if cost < best_cost:
                    best_cost = cost
                    # Fix height rounding on last row
                    last_h = temp_slots[-1]["y"] + temp_slots[-1]["h"]
                    diff = (height_px - pad) - last_h
                    if diff != 0:
                        for s in temp_slots:
                            if s["y"] == temp_slots[-1]["y"]:
                                s["h"] += diff
                    best_slots = temp_slots
            
            # Since we permuted, the slot sequence in best_slots doesn't match the original photo_aspects sequence.
            # We must assign slot IDs s1, s2... based on the original photo_aspects order so the photos map correctly.
            # The easiest way: iterate original photo_aspects, find a slot in best_slots that matches the aspect,
            # assign it ID s_i, and remove it from best_slots.
            slots = []
            remaining_slots = list(best_slots)
            for i, a in enumerate(photo_aspects):
                # Find matching slot by stored aspect value
                match_idx = next(
                    (j for j, s in enumerate(remaining_slots) if abs(s["aspect"] - a) < 1e-5),
                    None
                )
                if match_idx is None:
                    # Fallback: pick remaining slot in order (handles floating-point edge cases)
                    match_idx = 0
                matched_slot = remaining_slots.pop(match_idx)
                matched_slot["id"] = f"s{i+1}"
                matched_slot["name"] = f"Photo {i+1}"
                matched_slot.pop("aspect", None)  # remove internal-only key before persisting
                slots.append(matched_slot)

    # --- Render ---
    if out_dir is None:
        out_dir = config.TEMPLATE_DIR / "_auto"
    out_dir.mkdir(parents=True, exist_ok=True)
    
    img = Image.new("RGBA", (width_px, height_px), bg_rgb + (255,))
    draw = ImageDraw.Draw(img)
    mask = Image.new("L", (width_px, height_px), 255)
    mask_draw = ImageDraw.Draw(mask)
    border_w = max(1, int(min(width_px, height_px) * 0.002))
    
    for slot in slots:
        x, y, w, h = slot["x"], slot["y"], slot["w"], slot["h"]
        mask_draw.rectangle([x, y, x + w, y + h], fill=0)
        draw.rectangle([x, y, x + w, y + h], outline=accent_rgb + (255,), width=border_w)
        
    img.putalpha(mask)
    
    # Web-size optimization: Instead of a 1.2GB massive background, save a scaled down bg.png.
    # The compositor scales it back up at export time.
    prev_scale = min(1.0, config.WEB_PREVIEW_MAX / max(width_px, height_px))
    pw = int(width_px * prev_scale)
    ph = int(height_px * prev_scale)
    
    bg_small = img.resize((pw, ph), Image.BILINEAR)
    bg_path = out_dir / f"{name}_bg.png"
    bg_small.save(str(bg_path), "PNG")
    
    # Render preview grey boxes for the thumbnail picker
    preview = bg_small.copy()
    pdraw = ImageDraw.Draw(preview)
    for slot in slots:
        sx, sy = int(slot["x"] * prev_scale), int(slot["y"] * prev_scale)
        sw, sh = int(slot["w"] * prev_scale), int(slot["h"] * prev_scale)
        pdraw.rectangle([sx, sy, sx + sw, sy + sh], fill=(220, 220, 220, 255))
        pdraw.rectangle([sx, sy, sx + sw, sy + sh], outline=(150, 150, 150, 255), width=max(1, int(border_w * prev_scale)))
        
    preview_path = out_dir / f"{name}_preview.png"
    preview.save(str(preview_path), "PNG")

    return {
        "width_px": width_px, "height_px": height_px, "dpi": dpi,
        "bg_path": str(bg_path), "preview_path": str(preview_path),
        "slots": slots, "detected": len(slots)
    }

def generate_template(
    palette_id: str,
    layout_id: str,
    name: str,
    size_id: str | None = None,
    width_px: int | None = None,
    height_px: int | None = None,
    dpi: int = 300,
    out_dir: Path | None = None,
    effect: str | None = None,
) -> dict:
    """
    Create a minimalistic album template.

    Returns a dict with the same keys the PSD parser produces so it slots
    straight into the existing templates table:
        width_px, height_px, dpi, bg_path, preview_path, slots, detected
    """
    # Resolve palette & layout ------------------------------------------------
    palette = next((p for p in PALETTES if p["id"] == palette_id), None)
    if palette is None:
        raise ValueError(f"Unknown palette: {palette_id}")
    layout = LAYOUTS.get(layout_id)
    if layout is None:
        raise ValueError(f"Unknown layout: {layout_id}")

    # Resolve page size from preset or explicit px ----------------------------
    if size_id:
        preset = next((s for s in SIZE_PRESETS if s["id"] == size_id), None)
        if preset is None:
            raise ValueError(f"Unknown size preset: {size_id}")
        width_px = int(round(preset["w_in"] * dpi))
        height_px = int(round(preset["h_in"] * dpi))
    else:
        width_px = width_px or 3600
        height_px = height_px or 5400

    bg_rgb = _hex_to_rgb(palette["bg"])
    accent_rgb = _hex_to_rgb(palette["accent"])

    # Padding = 3 % of the shortest side (clean margin) ----------------------
    pad = max(1, int(min(width_px, height_px) * 0.03))
    slots = layout["fn"](width_px, height_px, pad)

    # Ensure output directory exists ------------------------------------------
    if out_dir is None:
        out_dir = config.TEMPLATE_DIR / "_auto"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Draw background ---------------------------------------------------------
    # Make background RGBA for transparent cutouts
    img = Image.new("RGBA", (width_px, height_px), bg_rgb + (255,))
    draw = ImageDraw.Draw(img)

    # Cut out transparent holes using an alpha mask
    mask = Image.new("L", (width_px, height_px), 255)
    mask_draw = ImageDraw.Draw(mask)

    border_w = max(1, int(min(width_px, height_px) * 0.002))
    for slot in slots:
        x, y, w, h = slot["x"], slot["y"], slot["w"], slot["h"]
        
        if effect == "fade":
            # Draw on a temporary mask to apply heavy blur
            temp = Image.new("L", (width_px, height_px), 255)
            temp_draw = ImageDraw.Draw(temp)
            temp_draw.rectangle([x, y, x + w, y + h], fill=0)
            blur_radius = min(w, h) * 0.15
            temp = temp.filter(ImageFilter.GaussianBlur(blur_radius))
            # Composite the blurred hole into the main mask
            mask.paste(temp, (0, 0), Image.eval(temp, lambda p: 255 - p))
        elif effect == "tear":
            # Generate a jagged edge on the right side
            pts = [(x, y), (x, y + h)]
            # Draw right edge with random horizontal jitter
            steps = 40
            step_y = h / steps
            jitter = min(w, h) * 0.04
            
            # Start from bottom right and go up
            for i in range(steps, -1, -1):
                cy = y + i * step_y
                cx = x + w + random.uniform(-jitter, jitter)
                pts.append((cx, cy))
                
            mask_draw.polygon(pts, fill=0)
        else:
            # Standard sharp rectangle
            mask_draw.rectangle([x, y, x + w, y + h], fill=0)
        
    img.putalpha(mask)

    # Draw borders on top of the RGBA image (skip for fade/tear to preserve the edge)
    for slot in slots:
        if effect in ("fade", "tear"):
            continue
        x, y, w, h = slot["x"], slot["y"], slot["w"], slot["h"]
        draw.rectangle(
            [x, y, x + w, y + h],
            outline=accent_rgb + (255,),
            width=border_w,
        )

    # Web-size optimization: Instead of a 1.2GB massive background, save a scaled down bg.png.
    # The compositor scales it back up at export time.
    prev_scale = min(1.0, config.WEB_PREVIEW_MAX / max(width_px, height_px))
    pw = int(width_px * prev_scale)
    ph = int(height_px * prev_scale)
    
    bg_small = img.resize((pw, ph), Image.BILINEAR)
    bg_path = out_dir / "bg.png"
    bg_small.save(str(bg_path), "PNG")
    
    # Render preview grey boxes for the thumbnail picker
    preview = bg_small.copy()
    pdraw = ImageDraw.Draw(preview)
    for slot in slots:
        sx, sy = int(slot["x"] * prev_scale), int(slot["y"] * prev_scale)
        sw, sh = int(slot["w"] * prev_scale), int(slot["h"] * prev_scale)
        pdraw.rectangle([sx, sy, sx + sw, sy + sh], fill=(220, 220, 220, 255))
        pdraw.rectangle([sx, sy, sx + sw, sy + sh], outline=(150, 150, 150, 255), width=max(1, int(border_w * prev_scale)))
        
    preview_path = out_dir / "preview.png"
    preview.save(str(preview_path), "PNG")

    return {
        "name": name,
        "width_px": width_px,
        "height_px": height_px,
        "dpi": dpi,
        "bg_path": str(bg_path),
        "preview_path": str(preview_path),
        "slots": slots,
        "detected": len(slots),
    }
