"""
On-disk cache for spread renders.

A render only depends on the template, the placements and the output scale, so
we hash those and store the JPEG under config.RENDER_CACHE. Editing a placement
changes the hash (old entry just gets orphaned) and the template's background
mtime is part of the key too, so we never hand back a stale image. Saves
re-compositing huge photos every time you flip back to a spread.
"""
import hashlib
import io
import json
from pathlib import Path

import config
from app.compositor import render_spread


def _key(tpl: dict, placements: dict, scale: float, extra: str) -> str:
    bg = tpl.get("bg_path") or ""
    try:
        mtime = Path(bg).stat().st_mtime_ns
    except OSError:
        mtime = 0
    payload = json.dumps(
        {
            "t": tpl.get("id"),
            "w": tpl.get("width_px"),
            "h": tpl.get("height_px"),
            "slots": tpl.get("slots"),
            "bg": bg,
            "mtime": mtime,
            "p": placements,
            "s": round(float(scale), 6),
            "x": extra,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def render_jpeg(tpl: dict, placements: dict, photo_lookup: dict,
                scale: float, show_empty: bool, quality: int = 90) -> bytes:
    """Return JPEG bytes for a spread render, from cache when possible."""
    key = _key(tpl, placements, scale, extra=f"se{int(show_empty)}q{quality}")
    fp = config.RENDER_CACHE / f"{key}.jpg"
    if fp.exists():
        try:
            return fp.read_bytes()
        except OSError:
            pass

    img = render_spread(tpl, placements, photo_lookup, scale=scale, show_empty=show_empty)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    data = buf.getvalue()
    try:
        fp.write_bytes(data)
    except OSError:
        pass
    return data
