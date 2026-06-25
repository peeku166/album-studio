"""Templates: upload a PSD album design, convert to a reusable template, edit slots."""
import json
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Body
from fastapi.responses import FileResponse
import shutil
import config
from app.database import get_db, row_to_dict, now
from app.psd_parser import parse_psd
from app.auto_templates import generate_template
from pydantic import BaseModel

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.post("/upload")
async def upload_template(file: UploadFile = File(...), name: str = Form(None)):
    """Upload one .psd; it is parsed into a template with detected photo slots."""
    if not file.filename.lower().endswith((".psd", ".psb")):
        raise HTTPException(400, "Please upload a .psd or .psb file")
    tmp = config.TEMPLATE_DIR / f"_upload_{file.filename}"
    with tmp.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    tpl_name = name or Path(file.filename).stem
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO templates (name, source, width_px, height_px, dpi, slots, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (tpl_name, file.filename, 0, 0, config.DEFAULT_DPI, "[]", now()),
        )
        tid = cur.lastrowid

    out_dir = config.TEMPLATE_DIR / str(tid)
    try:
        parsed = parse_psd(tmp, tpl_name, out_dir)
    except Exception as e:
        with get_db() as conn:
            conn.execute("DELETE FROM templates WHERE id=?", (tid,))
        tmp.unlink(missing_ok=True)
        raise HTTPException(500, f"Could not parse PSD: {e}")
    finally:
        tmp.unlink(missing_ok=True)

    with get_db() as conn:
        conn.execute(
            "UPDATE templates SET width_px=?, height_px=?, dpi=?, bg_path=?, preview_path=?, "
            "slots=?, detected=? WHERE id=?",
            (parsed["width_px"], parsed["height_px"], parsed["dpi"], parsed["bg_path"],
             parsed["preview_path"], json.dumps(parsed["slots"]), parsed["detected"], tid),
        )
    return {"id": tid, **parsed, "detected_slots": parsed["detected"], "total_slots": len(parsed["slots"])}


class AutoTemplateReq(BaseModel):
    palette_id: str
    layout_id: str
    name: str
    size_id: str = None
    effect: str | None = None
    dpi: int = 300

@router.post("/auto")
def create_auto_template(req: AutoTemplateReq):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO templates (name, source, width_px, height_px, dpi, slots, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (req.name, "auto", 0, 0, req.dpi, "[]", now()),
        )
        tid = cur.lastrowid

    out_dir = config.TEMPLATE_DIR / str(tid)
    try:
        parsed = generate_template(
            palette_id=req.palette_id,
            layout_id=req.layout_id,
            name=req.name,
            size_id=req.size_id,
            dpi=req.dpi,
            out_dir=out_dir,
            effect=req.effect,
        )
    except Exception as e:
        with get_db() as conn:
            conn.execute("DELETE FROM templates WHERE id=?", (tid,))
        raise HTTPException(400, str(e))

    with get_db() as conn:
        conn.execute(
            "UPDATE templates SET width_px=?, height_px=?, dpi=?, bg_path=?, preview_path=?, "
            "slots=?, detected=? WHERE id=?",
            (parsed["width_px"], parsed["height_px"], parsed["dpi"], parsed["bg_path"],
             parsed["preview_path"], json.dumps(parsed["slots"]), parsed["detected"], tid),
        )
    return {"id": tid, **parsed, "detected_slots": parsed["detected"], "total_slots": len(parsed["slots"])}


@router.get("")
def list_templates():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM templates ORDER BY id DESC").fetchall()
    return [row_to_dict(r) for r in rows]


@router.get("/{tid}")
def get_template(tid: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM templates WHERE id=?", (tid,)).fetchone()
    if not row:
        raise HTTPException(404, "template not found")
    return row_to_dict(row)


@router.put("/{tid}/slots")
def update_slots(tid: int, slots: list = Body(..., embed=True)):
    """Save edited slot geometry (add / move / resize / delete in the editor)."""
    with get_db() as conn:
        row = conn.execute("SELECT id FROM templates WHERE id=?", (tid,)).fetchone()
        if not row:
            raise HTTPException(404, "template not found")
        conn.execute("UPDATE templates SET slots=? WHERE id=?", (json.dumps(slots), tid))
    return {"updated": tid, "slots": slots}


@router.get("/{tid}/preview")
def template_preview(tid: int):
    with get_db() as conn:
        row = conn.execute("SELECT preview_path FROM templates WHERE id=?", (tid,)).fetchone()
    if not row or not row["preview_path"] or not Path(row["preview_path"]).exists():
        raise HTTPException(404, "preview not found")
    return FileResponse(row["preview_path"])


@router.delete("/{tid}")
def delete_template(tid: int):
    with get_db() as conn:
        row = conn.execute("SELECT id FROM templates WHERE id=?", (tid,)).fetchone()
        if not row:
            raise HTTPException(404, "template not found")
        conn.execute("DELETE FROM templates WHERE id=?", (tid,))
    folder = config.TEMPLATE_DIR / str(tid)
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    return {"deleted": tid}
