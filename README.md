# Album Studio

A local photo-album design application. Import a folder of photos, turn PSD
album designs into reusable templates, lay photos into the template slots, then
export lab-ready print files (300 DPI PDF + per-spread JPEGs) and view a digital
album with realistic page-turn animation.

Runs as a small web app on your own machine (open it in a browser at
`http://127.0.0.1:8000`). It is built so the same server can later run on the
company NAS and be opened from multiple systems — see *NAS deployment* below.

---

## Stack

| Layer      | Choice                                   |
|------------|------------------------------------------|
| Backend    | Python 3.10+ / FastAPI / Uvicorn         |
| PSD parsing| psd-tools                                |
| Imaging    | Pillow (composite, crop, thumbnails)     |
| Print/PDF  | reportlab (true physical page size)      |
| Database   | SQLite (stdlib, WAL mode)                |
| Frontend   | Vanilla JS + StPageFlip (page-turn)      |

No build step and no internet needed at runtime — the page-flip library is
vendored locally and fonts use the system stack.

---

## Requirements

- Python 3.10 or newer
- ~200 MB free disk for the virtual environment and dependencies
- Works on macOS, Windows, and Linux

## Run it

The launcher creates a virtual environment and installs dependencies on first
run, then starts the server.

**macOS / Linux**
```bash
./run.sh
```

**Windows**
```bat
run.bat
```

Then open **http://127.0.0.1:8000** in any browser.

To stop the server, press `Ctrl+C` in the terminal window.

If the scripts don't suit your setup, the manual equivalent is:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m app.main
```

---

## How to use

1. **Library** (`/`) — Import photos (pick a folder, select files, or drag and
   drop). Upload one or more `.psd` / `.psb` album designs; each is parsed into a
   template. Create an album.
2. **Editor** (`/editor?album=ID`) — Add spreads by picking a template. Drag a
   photo from the tray onto a slot, or click a slot then pick a photo. Use
   **Auto-fill** to flow your photos into the empty slots in order. Adjust which
   template a spread uses, reorder, or delete spreads.
3. **Export** — From the editor, **Export Print** produces a ZIP containing a
   multi-page PDF sized to the album's true physical dimensions plus one
   full-resolution JPEG per spread. Hand these to a print lab.
4. **Digital album** (`/viewer?album=ID`) — Flip through the finished album with
   a natural page-lift animation. Arrow keys navigate; there's a fullscreen
   button.

---

## PSD templates — what to expect

The parser renders the PSD's full design as the page background, then detects
**photo slots** using a tiered strategy:

1. Smart-object layers (most reliable).
2. Layers whose names contain a slot keyword (`photo`, `image`, `placeholder`,
   `frame`, `slot`, `mask`, etc. — see `config.py`).
3. If nothing matches, a single full-page slot as a fallback.

Because PSDs from the web are inconsistent, detection is a **best effort, not a
guarantee**. Designs with named or smart-object photo layers detect well; a
flattened JPEG-in-a-PSD will only get the fallback slot. Either way the editor
lets you **add, move, resize, and delete slots manually**, so any PSD is usable.

The whole design is re-composited from the layer data (not the embedded
preview) and any empty regions are filled white, so backgrounds print
faithfully rather than coming out black.

---

## Where your data lives

Everything runtime-related sits under `data/` next to the code:

| Folder              | Contents                                    |
|---------------------|---------------------------------------------|
| `data/uploads`      | original imported photos                    |
| `data/thumbnails`   | UI thumbnails                               |
| `data/templates`    | parsed PSD backgrounds + slot definitions   |
| `data/exports`      | rendered print PDFs and spread JPEGs        |
| `data/album_studio.db` | the SQLite database                      |

Back up the `data/` folder to keep your albums and templates.

---

## NAS deployment (multiple systems)

The app is designed to move to a shared server with two environment variables:

| Variable          | Purpose                          | Example                              |
|-------------------|----------------------------------|--------------------------------------|
| `ALBUM_DATA_DIR`  | put all data on the NAS share    | `/Volumes/StudioNAS/album-studio`    |
| `ALBUM_HOST`      | listen on the network, not just localhost | `0.0.0.0`                  |
| `ALBUM_PORT`      | server port (optional)           | `8000`                               |

Run the server once on a machine that mounts the NAS share:
```bash
export ALBUM_DATA_DIR=/Volumes/StudioNAS/album-studio
export ALBUM_HOST=0.0.0.0
./run.sh
```
Other systems on the same network then open `http://<server-ip>:8000`.

**Important limitation:** SQLite (in WAL mode) is fine for a handful of people
where one person edits an album at a time. For many people writing
concurrently, migrate the database layer to PostgreSQL. The database code is
isolated in `app/database.py` specifically so this is a contained change — the
rest of the app talks to that module, not to SQLite directly.

---

## Project layout

```
album-studio/
  app/
    main.py           FastAPI app + page routes
    database.py       SQLite access (swap here for Postgres)
    psd_parser.py     PSD -> background + detected slots
    compositor.py     render a spread (cover-crop, pan, zoom)
    exporter.py       full-res spreads + physical-size PDF
    routers/          photos, templates, albums, export APIs
  static/             CSS, JS, vendored page-flip library
  templates/          index / editor / viewer HTML
  config.py           paths, DPI, slot keywords, host/port
  requirements.txt
  run.sh / run.bat
```

---

## Notes

- Print output is 300 DPI by default (`DEFAULT_DPI` in `config.py`). The PDF
  page size is computed from each template's pixel size and DPI, so a
  3600×1200 px @ 300 DPI template prints at exactly 12in × 4in.
- Photos are placed with object-fit "cover" (fills the slot, center-cropped);
  per-photo zoom and offset are supported in the data model for fine framing.
- EXIF orientation is applied on import so rotated phone photos sit correctly.
