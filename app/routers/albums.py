"""Albums: build an album from spreads, auto-fill photos into slots, render previews."""
import io
import json
from pathlib import Path
from fastapi import APIRouter, HTTPException, Body
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import config
from app.database import get_db, row_to_dict, now
from app.compositor import render_spread
from app.render_cache import render_jpeg
from app.auto_templates import generate_smart_template

router = APIRouter(prefix="/api/albums", tags=["albums"])


def _photo_lookup() -> dict:
    with get_db() as conn:
        rows = conn.execute("SELECT id, path FROM photos").fetchall()
    return {r["id"]: r["path"] for r in rows}


def _template_map() -> dict:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM templates").fetchall()
    return {r["id"]: row_to_dict(r) for r in rows}


@router.post("")
def create_album(name: str = Body(...), dpi: int = Body(config.DEFAULT_DPI)):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO albums (name, dpi, created_at, updated_at) VALUES (?,?,?,?)",
            (name, dpi, now(), now()),
        )
    return {"id": cur.lastrowid, "name": name, "dpi": dpi}


class SmartAlbumReq(BaseModel):
    name: str
    dpi: int = 300
    size_id: str
    photos_per_page: int
    photo_ids: list[int]
    palette_id: str = "cloud-white"

@router.post("/smart")
def create_smart_album(req: SmartAlbumReq):
    with get_db() as conn:
        # Get dimensions for all requested photos
        placeholders = ",".join("?" * len(req.photo_ids))
        rows = conn.execute(f"SELECT id, width, height FROM photos WHERE id IN ({placeholders})", tuple(req.photo_ids)).fetchall()
        
    photo_dims = {r["id"]: (r["width"], r["height"]) for r in rows}
    
    # Create the album
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO albums (name, dpi, created_at, updated_at) VALUES (?,?,?,?)",
            (req.name, req.dpi, now(), now()),
        )
        album_id = cur.lastrowid
        
    # Group photos into pages
    queue = req.photo_ids
    chunk_size = max(1, req.photos_per_page)
    pages = [queue[i:i+chunk_size] for i in range(0, len(queue), chunk_size)]
    
    for page_idx, page_photos in enumerate(pages):
        # compute aspect ratios
        aspects = []
        for pid in page_photos:
            w, h = photo_dims.get(pid, (100, 100))
            aspects.append(w / h if h else 1.0)
            
        tpl_name = f"Smart Page {page_idx+1}"
        out_dir = config.TEMPLATE_DIR / f"smart_{album_id}_{page_idx}"
        
        # 1. Generate smart template
        parsed = generate_smart_template(
            photo_aspects=aspects,
            palette_id=req.palette_id,
            name=tpl_name,
            size_id=req.size_id,
            dpi=req.dpi,
            out_dir=out_dir
        )
        
        with get_db() as conn:
            # 2. Insert Template into DB
            cur = conn.execute(
                "INSERT INTO templates (name, source, width_px, height_px, dpi, bg_path, preview_path, slots, detected, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (tpl_name, "smart-auto", parsed["width_px"], parsed["height_px"], parsed["dpi"], 
                 parsed["bg_path"], parsed["preview_path"], json.dumps(parsed["slots"]), parsed["detected"], now())
            )
            tid = cur.lastrowid
            
            # 3. Create Spread
            placements = {}
            for i, slot in enumerate(parsed["slots"]):
                if i < len(page_photos):
                    placements[slot["id"]] = {
                        "photo_id": page_photos[i], "zoom": 1.0, "offset_x": 0.0, "offset_y": 0.0
                    }
                    
            conn.execute(
                "INSERT INTO spreads (album_id, idx, template_id, placements) VALUES (?,?,?,?)",
                (album_id, page_idx, tid, json.dumps(placements))
            )
            
    return {"id": album_id, "name": req.name}


@router.get("")
def list_albums():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM albums ORDER BY updated_at DESC").fetchall()
        out = []
        for a in rows:
            n = conn.execute("SELECT COUNT(*) c FROM spreads WHERE album_id=?", (a["id"],)).fetchone()["c"]
            d = row_to_dict(a)
            d["spread_count"] = n
            out.append(d)
    return out


@router.get("/{album_id}")
def get_album(album_id: int):
    with get_db() as conn:
        a = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not a:
            raise HTTPException(404, "album not found")
        spreads = conn.execute(
            "SELECT * FROM spreads WHERE album_id=? ORDER BY idx", (album_id,)
        ).fetchall()
    album = row_to_dict(a)
    album["spreads"] = [row_to_dict(s) for s in spreads]
    return album


@router.post("/{album_id}/spreads")
def add_spread(album_id: int, template_id: int = Body(...)):
    with get_db() as conn:
        a = conn.execute("SELECT id FROM albums WHERE id=?", (album_id,)).fetchone()
        if not a:
            raise HTTPException(404, "album not found")
        idx = conn.execute(
            "SELECT COALESCE(MAX(idx),-1)+1 n FROM spreads WHERE album_id=?", (album_id,)
        ).fetchone()["n"]
        cur = conn.execute(
            "INSERT INTO spreads (album_id, idx, template_id, placements) VALUES (?,?,?,?)",
            (album_id, idx, template_id, "{}"),
        )
        conn.execute("UPDATE albums SET updated_at=? WHERE id=?", (now(), album_id))
    return {"id": cur.lastrowid, "idx": idx, "template_id": template_id}


@router.put("/spreads/{spread_id}/placements")
def update_placements(spread_id: int, placements: dict = Body(..., embed=True)):
    with get_db() as conn:
        row = conn.execute("SELECT album_id FROM spreads WHERE id=?", (spread_id,)).fetchone()
        if not row:
            raise HTTPException(404, "spread not found")
        conn.execute("UPDATE spreads SET placements=? WHERE id=?", (json.dumps(placements), spread_id))
        conn.execute("UPDATE albums SET updated_at=? WHERE id=?", (now(), row["album_id"]))
    return {"updated": spread_id, "placements": placements}


@router.put("/spreads/{spread_id}/template")
def set_template(spread_id: int, template_id: int = Body(..., embed=True)):
    with get_db() as conn:
        conn.execute("UPDATE spreads SET template_id=?, placements='{}' WHERE id=?", (template_id, spread_id))
    return {"updated": spread_id, "template_id": template_id}


@router.delete("/spreads/{spread_id}")
def delete_spread(spread_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM spreads WHERE id=?", (spread_id,))
    return {"deleted": spread_id}


@router.post("/{album_id}/autofill")
def autofill(album_id: int, photo_ids: list = Body(..., embed=True)):
    """
    Flow the given photos, in order, into every empty slot across all spreads.
    This is the one-click 'design my album' action.
    """
    templates = _template_map()
    with get_db() as conn:
        spreads = conn.execute(
            "SELECT * FROM spreads WHERE album_id=? ORDER BY idx", (album_id,)
        ).fetchall()
        
        # Collect all currently used photo IDs
        used_photo_ids = set()
        for s in spreads:
            placements = json.loads(s["placements"] or "{}")
            for p in placements.values():
                if p.get("photo_id") is not None:
                    used_photo_ids.add(p["photo_id"])
                    
        # Filter queue to only contain unique, unused photos
        queue = [pid for pid in photo_ids if pid not in used_photo_ids]
        qi = 0
        
        for s in spreads:
            tpl = templates.get(s["template_id"])
            if not tpl:
                continue
            placements = json.loads(s["placements"] or "{}")
            for slot in tpl["slots"]:
                if qi >= len(queue):
                    break
                if slot["id"] not in placements:
                    placements[slot["id"]] = {
                        "photo_id": queue[qi], "zoom": 1.0, "offset_x": 0.0, "offset_y": 0.0
                    }
                    qi += 1
            conn.execute("UPDATE spreads SET placements=? WHERE id=?", (json.dumps(placements), s["id"]))
        conn.execute("UPDATE albums SET updated_at=? WHERE id=?", (now(), album_id))
    return {"placed": qi, "remaining": max(0, len(queue) - qi)}


@router.get("/spreads/{spread_id}/render")
def render_spread_preview(spread_id: int, full: bool = False):
    """Live preview of a spread. full=true renders at print resolution."""
    templates = _template_map()
    with get_db() as conn:
        s = conn.execute("SELECT * FROM spreads WHERE id=?", (spread_id,)).fetchone()
    if not s:
        raise HTTPException(404, "spread not found")
    spread = row_to_dict(s)
    tpl = templates.get(spread["template_id"])
    if not tpl:
        raise HTTPException(400, "spread has no template")

    max_dim = max(tpl["width_px"], tpl["height_px"]) or 1
    scale = 1.0 if full else min(1.0, config.WEB_PREVIEW_MAX / max_dim)
    data = render_jpeg(tpl, spread["placements"], _photo_lookup(),
                       scale=scale, show_empty=not full, quality=90)
    return StreamingResponse(io.BytesIO(data), media_type="image/jpeg")


@router.delete("/{album_id}")
def delete_album(album_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM albums WHERE id=?", (album_id,))
    return {"deleted": album_id}
