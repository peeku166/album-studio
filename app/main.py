"""
Album Studio - application entry point.

Run locally:   python -m app.main      (or ./run.sh / run.bat)
Then open:     http://127.0.0.1:8000

To share from the NAS later: set ALBUM_HOST=0.0.0.0 and ALBUM_DATA_DIR to the
NAS share, run it on the NAS, and every system opens http://<nas-ip>:8000.
"""
import sys
from pathlib import Path

# allow `python app/main.py` as well as `python -m app.main`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import uvicorn

import config
from app.database import init_db
from app.routers import photos, templates as templates_router, albums, export

BASE = Path(__file__).resolve().parent.parent

app = FastAPI(title="Album Studio", version="1.0")
config.ensure_dirs()
init_db()

app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
view = Jinja2Templates(directory=str(BASE / "templates"))

@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

app.include_router(photos.router)
app.include_router(templates_router.router)
app.include_router(albums.router)
app.include_router(export.router)


@app.get("/")
def home(request: Request):
    return view.TemplateResponse(request=request, name="index.html")

@app.get("/health")
def health():
    return {"status": "ok", "data_dir": str(config.DATA_DIR)}


def main():
    print(f"\n  Album Studio running at  http://{config.HOST}:{config.PORT}")
    print(f"  Data directory:          {config.DATA_DIR}\n")
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, reload=False)


if __name__ == "__main__":
    main()
