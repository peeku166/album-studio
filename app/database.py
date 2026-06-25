"""
Album Studio - database layer (SQLite via stdlib).

Kept deliberately thin and dependency-free. SQLite is perfect for a single PC
and fine for light shared use over a NAS. For true heavy multi-writer access
from many systems at once, migrate this one module to PostgreSQL - the rest of
the app talks only to the functions here, so nothing else has to change.
"""
import sqlite3
import json
from contextlib import contextmanager
from datetime import datetime
import config


SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT NOT NULL,
    path        TEXT NOT NULL,
    thumb_path  TEXT,
    width       INTEGER,
    height      INTEGER,
    imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS templates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    source      TEXT,                 -- original psd filename
    width_px    INTEGER NOT NULL,
    height_px   INTEGER NOT NULL,
    dpi         INTEGER NOT NULL,
    bg_path     TEXT,                 -- rendered design background (png)
    preview_path TEXT,                -- web-size preview (png)
    slots       TEXT NOT NULL,        -- json: [{id,x,y,w,h,rotation,name}]
    detected    INTEGER DEFAULT 0,    -- how many slots auto-detected
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS albums (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    dpi         INTEGER NOT NULL DEFAULT 300,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS spreads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    album_id    INTEGER NOT NULL,
    idx         INTEGER NOT NULL,     -- order in the album
    template_id INTEGER,
    -- placements: { slot_id: {photo_id, zoom, offset_x, offset_y} }
    placements  TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (album_id) REFERENCES albums(id) ON DELETE CASCADE
);
"""


@contextmanager
def get_db():
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")  # better for shared/NAS access
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(SCHEMA)


def now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")


def row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    for key in ("slots", "placements"):
        if key in d and isinstance(d[key], str):
            try:
                d[key] = json.loads(d[key])
            except (json.JSONDecodeError, TypeError):
                d[key] = [] if key == "slots" else {}
    return d
