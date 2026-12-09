"""SQLite storage. One local file holds dump data, local osu! data and caches."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

MAP_COLS = ["beatmap_id", "beatmapset_id", "artist", "title", "creator", "version", "mode", "status",
            "stars", "bpm", "length", "drain", "ar", "od", "cs", "hp", "circles", "sliders", "spinners",
            "max_combo", "playcount", "md5", "audio_path", "path"]

_MAP_DDL = """beatmap_id INTEGER, beatmapset_id INTEGER, artist TEXT, title TEXT, creator TEXT, version TEXT,
 mode INTEGER, status INTEGER, stars REAL, bpm REAL, length INTEGER, drain INTEGER, ar REAL, od REAL,
 cs REAL, hp REAL, circles INTEGER, sliders INTEGER, spinners INTEGER, max_combo INTEGER, playcount INTEGER,
 md5 TEXT, audio_path TEXT, path TEXT"""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS dump_files(path TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER, fingerprint TEXT,
  tables TEXT, rows INTEGER, imported_at TEXT);
CREATE TABLE IF NOT EXISTS beatmaps({_MAP_DDL});
CREATE INDEX IF NOT EXISTS ix_beatmaps_id ON beatmaps(beatmap_id);
CREATE INDEX IF NOT EXISTS ix_beatmaps_stars ON beatmaps(mode, stars);
CREATE TABLE IF NOT EXISTS scores(score_id INTEGER, beatmap_id INTEGER, user_id INTEGER, mode INTEGER,
  score INTEGER, max_combo INTEGER, rank TEXT, n300 INTEGER, n100 INTEGER, n50 INTEGER, miss INTEGER,
  geki INTEGER, katu INTEGER, mods INTEGER, date TEXT, pp REAL);
CREATE INDEX IF NOT EXISTS ix_scores_user ON scores(user_id, pp);
CREATE INDEX IF NOT EXISTS ix_scores_map ON scores(beatmap_id);
CREATE TABLE IF NOT EXISTS user_stats(user_id INTEGER, mode INTEGER, username TEXT, pp REAL, accuracy REAL,
  playcount INTEGER, rank INTEGER, country TEXT, level REAL);
CREATE TABLE IF NOT EXISTS local_files(path TEXT PRIMARY KEY, kind TEXT, size INTEGER, mtime_ns INTEGER, scanned_at TEXT);
CREATE TABLE IF NOT EXISTS local_beatmaps(file TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER, {_MAP_DDL},
  bpm_min REAL, bpm_max REAL, format_version INTEGER);
CREATE TABLE IF NOT EXISTS osudb_maps(md5 TEXT PRIMARY KEY, artist TEXT, title TEXT, creator TEXT, version TEXT,
  audio TEXT, osu_file TEXT, folder TEXT, status INTEGER, circles INTEGER, sliders INTEGER, spinners INTEGER,
  ar REAL, cs REAL, hp REAL, od REAL, stars REAL, drain INTEGER, length INTEGER, beatmap_id INTEGER,
  beatmapset_id INTEGER, mode INTEGER, bpm REAL, last_played TEXT);
CREATE TABLE IF NOT EXISTS local_maps({_MAP_DDL});
CREATE UNIQUE INDEX IF NOT EXISTS ix_local_maps_md5 ON local_maps(md5);
CREATE TABLE IF NOT EXISTS local_scores(beatmap_md5 TEXT, replay_md5 TEXT, player TEXT, mode INTEGER,
  n300 INTEGER, n100 INTEGER, n50 INTEGER, geki INTEGER, katu INTEGER, miss INTEGER, score INTEGER,
  max_combo INTEGER, perfect INTEGER, mods INTEGER, played_at TEXT, ticks INTEGER, online_id INTEGER,
  accuracy REAL, grade TEXT);
CREATE INDEX IF NOT EXISTS ix_local_scores_time ON local_scores(played_at);
CREATE TABLE IF NOT EXISTS collections(name TEXT, md5 TEXT, position INTEGER);
CREATE TABLE IF NOT EXISTS replays(path TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER, beatmap_md5 TEXT,
  replay_md5 TEXT, player TEXT, mode INTEGER, mods INTEGER, score INTEGER, n300 INTEGER, n100 INTEGER, n50 INTEGER,
  geki INTEGER, katu INTEGER, miss INTEGER, max_combo INTEGER, played_at TEXT, frames INTEGER);
CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, target REAL, period TEXT,
  label TEXT, created_at TEXT, beatmap_md5 TEXT);
CREATE TABLE IF NOT EXISTS generated(path TEXT PRIMARY KEY, source_md5 TEXT, md5 TEXT, version TEXT, params TEXT,
  created_at TEXT);
CREATE TABLE IF NOT EXISTS api_scores(score_id INTEGER PRIMARY KEY, kind TEXT, beatmap_id INTEGER, title TEXT,
  version TEXT, stars REAL, accuracy REAL, pp REAL, rank TEXT, max_combo INTEGER, mods TEXT, created_at TEXT,
  fetched_at TEXT);
"""


def default_db_path() -> Path:
    env = os.environ.get("OSUTK_DB")
    if env:
        return Path(env)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"])
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "osutk" / "osutk.sqlite"


def connect(path=None) -> sqlite3.Connection:
    p = Path(path) if path else default_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.create_function("fold", 1, lambda v: v.casefold() if isinstance(v, str) else v, deterministic=True)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn


def table_exists(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name=?", (name,)).fetchone() is not None


def columns(conn, name: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')]


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def get_meta(conn, key, default=None):
    r = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_meta(conn, key, value):
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
