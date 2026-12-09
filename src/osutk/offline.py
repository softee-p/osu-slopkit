"""Offline mode: import data.ppy.sh dumps into SQLite, then search, estimate pp,
recommend and summarise. Never touches the network."""
from __future__ import annotations

import glob
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from . import difficulty
from . import pp as ppmod
from .store import get_meta
from .sqldump import iter_dump, sqlite_affinity
from .store import MAP_COLS, columns, q, table_exists

DUMP_EXT = (".sql", ".sql.gz", ".sql.bz2", ".sql.xz")
SCORE_TABLES = {"osu_scores_high": 0, "osu_scores_taiko_high": 1, "osu_scores_fruits_high": 2, "osu_scores_mania_high": 3}
STATS_TABLES = {"osu_user_stats": 0, "osu_user_stats_taiko": 1, "osu_user_stats_fruits": 2, "osu_user_stats_mania": 3}
MODE_NAMES = {"osu": 0, "std": 0, "taiko": 1, "catch": 2, "fruits": 2, "ctb": 2, "mania": 3}
STATUS_NAMES = {"graveyard": -2, "wip": -1, "pending": 0, "ranked": 1, "approved": 2, "qualified": 3, "loved": 4}
STATUS_LABEL = {v: k for k, v in STATUS_NAMES.items()}
BATCH = 2000


# ------------------------------------------------------------------ import
def _expand(paths) -> list[Path]:
    out = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            for ext in DUMP_EXT:
                out += sorted(Path(x) for x in glob.glob(str(p / f"**/*{ext}"), recursive=True))
        else:
            out.append(p)
    seen, uniq = set(), []
    for p in out:
        r = p.resolve()
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    return uniq


def fingerprint(path: Path) -> tuple[int, int, str]:
    st = path.stat()
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(65536))
        if st.st_size > 131072:
            f.seek(-65536, os.SEEK_END)
            h.update(f.read(65536))
    h.update(str(st.st_size).encode())
    return st.st_size, st.st_mtime_ns, h.hexdigest()


def import_dumps(conn, paths, force: bool = False, progress=None) -> dict:
    files = _expand(paths)
    report = {"files": [], "skipped": [], "rows": 0}
    changed = False
    for path in files:
        size, mtime, fp = fingerprint(path)
        prev = conn.execute("SELECT fingerprint, tables FROM dump_files WHERE path=?", (str(path),)).fetchone()
        if prev and prev["fingerprint"] == fp and not force:
            report["skipped"].append(str(path))
            continue
        if prev:
            for t in json.loads(prev["tables"] or "[]"):
                conn.execute(f"DROP TABLE IF EXISTS {q('raw_' + t)}")
        tables, rows = _import_one(conn, path, progress)
        conn.execute("INSERT OR REPLACE INTO dump_files VALUES(?,?,?,?,?,?,?)",
                     (str(path), size, mtime, fp, json.dumps(sorted(tables)), rows,
                      datetime.now(timezone.utc).isoformat(timespec="seconds")))
        conn.commit()
        report["files"].append({"path": str(path), "tables": sorted(tables), "rows": rows})
        report["rows"] += rows
        changed = True
    if changed or force or not conn.execute("SELECT 1 FROM beatmaps LIMIT 1").fetchone():
        report["normalized"] = normalize(conn)
    return report


def _import_one(conn, path: Path, progress=None) -> tuple[set, int]:
    created: set[str] = set()
    pending: dict[str, tuple[str, list]] = {}
    tcols: dict[str, list[str]] = {}
    total = 0

    def flush(table):
        sql, batch = pending.pop(table, (None, []))
        if batch:
            conn.executemany(sql, batch)

    for ev in iter_dump(path):
        if ev[0] == "create":
            _, table, cols = ev
            flush(table)
            raw = "raw_" + table
            conn.execute(f"DROP TABLE IF EXISTS {q(raw)}")
            conn.execute(f"CREATE TABLE {q(raw)} (" + ", ".join(f"{q(c)} {sqlite_affinity(t)}" for c, t in cols) + ")")
            created.add(table)
            tcols[table] = [c for c, _ in cols]
            continue
        _, table, cols, row = ev
        raw = "raw_" + table
        if table not in tcols:
            if table_exists(conn, raw) and table not in created:
                # a table not declared in this file but existing from an earlier import: replace it
                conn.execute(f"DROP TABLE {q(raw)}")
            names = cols or [f"c{i + 1}" for i in range(len(row))]
            conn.execute(f"CREATE TABLE {q(raw)} (" + ", ".join(q(c) for c in names) + ")")
            created.add(table)
            tcols[table] = list(names)
        target = cols or tcols[table][:len(row)]
        if cols:
            missing = [c for c in cols if c not in tcols[table]]
            for c in missing:
                conn.execute(f"ALTER TABLE {q(raw)} ADD COLUMN {q(c)}")
                tcols[table].append(c)
        if len(row) != len(target):
            row = (row + [None] * len(target))[:len(target)]
        key = (table, tuple(target))
        ent = pending.get(table)
        sql = f"INSERT INTO {q(raw)} (" + ",".join(q(c) for c in target) + ") VALUES (" + ",".join("?" * len(target)) + ")"
        if ent and ent[0] != sql:
            flush(table)
            ent = None
        if not ent:
            ent = pending[table] = (sql, [])
        ent[1].append(row)
        total += 1
        if len(ent[1]) >= BATCH:
            flush(table)
            if progress:
                progress(path, total)
    for t in list(pending):
        flush(t)
    return created, total


def _pick(cols: set, alias: str, *names, default="NULL"):
    for n in names:
        if n in cols:
            return f"{alias}.{q(n)}"
    return default


def normalize(conn) -> dict:
    out = {"beatmaps": 0, "scores": 0, "user_stats": 0}
    conn.execute("DELETE FROM beatmaps")
    if table_exists(conn, "raw_osu_beatmaps"):
        b = set(columns(conn, "raw_osu_beatmaps"))
        has_sets = table_exists(conn, "raw_osu_beatmapsets")
        s = set(columns(conn, "raw_osu_beatmapsets")) if has_sets else set()
        combo_sql = "NULL"
        if table_exists(conn, "raw_osu_beatmap_difficulty_attribs"):
            combo_sql = ("(SELECT CAST(a.value AS INTEGER) FROM raw_osu_beatmap_difficulty_attribs a "
                         "WHERE a.beatmap_id=b.beatmap_id AND a.mods=0 AND a.attrib_id=9 LIMIT 1)")
        circles = _pick(b, "b", "countNormal", default="0")
        sliders = _pick(b, "b", "countSlider", default="0")
        spinners = _pick(b, "b", "countSpinner", default="0")
        sel = {
            "beatmap_id": _pick(b, "b", "beatmap_id"),
            "beatmapset_id": _pick(b, "b", "beatmapset_id"),
            "artist": _pick(s, "s", "artist"),
            "title": _pick(s, "s", "title"),
            "creator": _pick(s, "s", "creator"),
            "version": _pick(b, "b", "version"),
            "mode": _pick(b, "b", "playmode", "mode", default="0"),
            "status": _pick(b, "b", "approved", default=_pick(s, "s", "approved")),
            "stars": _pick(b, "b", "difficultyrating", "difficulty_rating"),
            "bpm": f"COALESCE({_pick(b, 'b', 'bpm')}, {_pick(s, 's', 'bpm')})",
            "length": _pick(b, "b", "total_length"),
            "drain": _pick(b, "b", "hit_length"),
            "ar": _pick(b, "b", "diff_approach"),
            "od": _pick(b, "b", "diff_overall"),
            "cs": _pick(b, "b", "diff_size"),
            "hp": _pick(b, "b", "diff_drain"),
            "circles": circles, "sliders": sliders, "spinners": spinners,
            "max_combo": f"COALESCE({combo_sql}, {circles} + 2*{sliders} + {spinners})",
            "playcount": _pick(b, "b", "playcount", default=_pick(s, "s", "play_count")),
            "md5": _pick(b, "b", "checksum"),
            "audio_path": "NULL", "path": "NULL",
        }
        join = "LEFT JOIN raw_osu_beatmapsets s ON s.beatmapset_id = b.beatmapset_id" if has_sets else ""
        where = "WHERE b.deleted_at IS NULL" if "deleted_at" in b else ""
        conn.execute(f"INSERT INTO beatmaps ({','.join(MAP_COLS)}) SELECT "
                     + ", ".join(sel[c] for c in MAP_COLS) + f" FROM raw_osu_beatmaps b {join} {where}")
        out["beatmaps"] = conn.execute("SELECT COUNT(*) FROM beatmaps").fetchone()[0]

    conn.execute("DELETE FROM scores")
    for t, mode in SCORE_TABLES.items():
        raw = "raw_" + t
        if not table_exists(conn, raw):
            continue
        c = set(columns(conn, raw))
        sel = [_pick(c, "x", "score_id", "id"), _pick(c, "x", "beatmap_id"), _pick(c, "x", "user_id"), str(mode),
               _pick(c, "x", "score"), _pick(c, "x", "maxcombo", "max_combo"), _pick(c, "x", "rank"),
               _pick(c, "x", "count300"), _pick(c, "x", "count100"), _pick(c, "x", "count50"),
               _pick(c, "x", "countmiss"), _pick(c, "x", "countgeki"), _pick(c, "x", "countkatu"),
               _pick(c, "x", "enabled_mods", default="0"), _pick(c, "x", "date"), _pick(c, "x", "pp")]
        conn.execute(f"INSERT INTO scores SELECT {', '.join(sel)} FROM {q(raw)} x")
    out["scores"] = conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0]

    conn.execute("DELETE FROM user_stats")
    names = table_exists(conn, "raw_sample_users") and {"user_id", "username"} <= set(columns(conn, "raw_sample_users"))
    for t, mode in STATS_TABLES.items():
        raw = "raw_" + t
        if not table_exists(conn, raw):
            continue
        c = set(columns(conn, raw))
        uname = "(SELECT u.username FROM raw_sample_users u WHERE u.user_id = x.user_id LIMIT 1)" if names else "NULL"
        sel = [_pick(c, "x", "user_id"), str(mode), uname, _pick(c, "x", "rank_score", "pp"),
               _pick(c, "x", "accuracy_new", "accuracy"), _pick(c, "x", "playcount"),
               _pick(c, "x", "rank_score_index", "rank"), _pick(c, "x", "country_acronym", "country"),
               _pick(c, "x", "level")]
        conn.execute(f"INSERT INTO user_stats SELECT {', '.join(sel)} FROM {q(raw)} x")
    out["user_stats"] = conn.execute("SELECT COUNT(*) FROM user_stats").fetchone()[0]
    conn.commit()
    return out


# ------------------------------------------------------------------ search
SORTS = {"stars": "stars", "bpm": "bpm", "length": "length", "playcount": "playcount", "title": "title COLLATE NOCASE",
         "artist": "artist COLLATE NOCASE", "ar": "ar", "od": "od", "cs": "cs"}
RANGES = ["stars", "bpm", "length", "ar", "od", "cs", "hp"]


def parse_mode(v):
    if v is None or v == "":
        return None
    if isinstance(v, int):
        return v
    v = str(v).strip().lower()
    return MODE_NAMES[v] if v in MODE_NAMES else int(v)


def parse_status(v):
    if v is None or v == "":
        return None
    v = str(v).strip().lower()
    return STATUS_NAMES[v] if v in STATUS_NAMES else int(v)


def map_table(source: str) -> str:
    if source not in ("dump", "local"):
        raise ValueError("source must be 'dump' or 'local'")
    return "beatmaps" if source == "dump" else "local_maps"


def search(conn, source: str = "dump", q_text=None, artist=None, title=None, mapper=None, mode=None,
           status=None, sort="stars", desc=False, limit=50, offset=0, md5s=None, **ranges) -> list[dict]:
    where, args = [], []
    if q_text:
        for word in str(q_text).split():
            where.append("(fold(title) LIKE ? OR fold(artist) LIKE ? OR fold(creator) LIKE ? OR fold(version) LIKE ?)")
            args += [f"%{word.casefold()}%"] * 4
    for col, val in (("artist", artist), ("title", title), ("creator", mapper)):
        if val:
            where.append(f"fold({col}) LIKE ?")
            args.append(f"%{str(val).casefold()}%")
    m = parse_mode(mode)
    if m is not None:
        where.append("mode = ?")
        args.append(m)
    st = parse_status(status)
    if st is not None:
        where.append("status = ?")
        args.append(st)
    for col in RANGES:
        lo, hi = ranges.get(f"{col}_min"), ranges.get(f"{col}_max")
        if lo not in (None, ""):
            where.append(f"{col} >= ?")
            args.append(float(lo))
        if hi not in (None, ""):
            where.append(f"{col} <= ?")
            args.append(float(hi))
    if md5s is not None:
        md5s = list(md5s)
        where.append(f"md5 IN ({','.join('?' * len(md5s))})" if md5s else "0")
        args += md5s
    order = SORTS.get(sort, "stars")
    limit = max(1, min(int(limit or 50), 1000))
    sql = (f"SELECT * FROM {map_table(source)} " + (("WHERE " + " AND ".join(where)) if where else "")
           + f" ORDER BY {order} {'DESC' if desc else 'ASC'}, beatmap_id LIMIT ? OFFSET ?")
    rows = [dict(r) for r in conn.execute(sql, args + [limit, max(0, int(offset or 0))])]
    for r in rows:
        r["status_label"] = STATUS_LABEL.get(r.get("status"), "unknown") if r.get("status") is not None else "local"
    return rows


def get_map(conn, source: str, key) -> dict | None:
    t = map_table(source)
    r = conn.execute(f"SELECT * FROM {t} WHERE beatmap_id = ? OR md5 = ? LIMIT 1", (key, str(key))).fetchone()
    return dict(r) if r else None


# ------------------------------------------------------------------ recommend
_FEATURES = [("stars", 0.35), ("bpm", 15.0), ("length", 45.0), ("ar", 0.5), ("od", 0.7), ("cs", 0.5)]


def similar(conn, source: str, key, limit: int = 20) -> list[dict]:
    target = get_map(conn, source, key)
    if not target:
        raise LookupError(f"beatmap {key} not found in {source} data")
    s = target.get("stars") or 0
    cands = conn.execute(f"SELECT * FROM {map_table(source)} WHERE mode = ? AND stars BETWEEN ? AND ?",
                         (target.get("mode") or 0, s - 1.0, s + 1.0)).fetchall()
    out = []
    for r in cands:
        r = dict(r)
        if (r.get("md5") and r.get("md5") == target.get("md5")) or (r.get("beatmap_id") and r.get("beatmap_id") == target.get("beatmap_id")):
            continue
        d = 0.0
        for f, scale in _FEATURES:
            a, b = r.get(f), target.get(f)
            if a is None or b is None:
                d += 1.0
            else:
                d += ((a - b) / scale) ** 2
        r["distance"] = round(math.sqrt(d), 3)
        out.append(r)
    out.sort(key=lambda r: (r["distance"], -(r.get("playcount") or 0)))
    return out[:limit]


def near_stars(conn, source: str, stars: float, band: float = 0.3, mode=0, limit: int = 20, exclude_ids=(), exclude_md5=()) -> list[dict]:
    rows = conn.execute(f"SELECT * FROM {map_table(source)} WHERE mode = ? AND stars BETWEEN ? AND ? "
                        "ORDER BY COALESCE(playcount,0) DESC, ABS(stars - ?) LIMIT ?",
                        (parse_mode(mode) or 0, stars - band, stars + band, stars, limit * 5 + len(exclude_ids) + len(exclude_md5))).fetchall()
    ex_i, ex_m = set(exclude_ids), set(exclude_md5)
    out = [dict(r) for r in rows if r["beatmap_id"] not in ex_i and r["md5"] not in ex_m]
    return out[:limit]


def near_pp(conn, source: str, target_pp: float, acc: float = 0.98, band: float = 0.1, limit: int = 20,
            exclude_ids=(), exclude_md5=()) -> list[dict]:
    centre = ppmod.stars_for_pp(target_pp, acc)
    rows = conn.execute(f"SELECT * FROM {map_table(source)} WHERE mode = 0 AND stars BETWEEN ? AND ?",
                        (centre * 0.5 - 1.0, centre * 1.6 + 2.5)).fetchall()  # wide: rosu pp can differ a lot from the rough formula
    files = get_meta(conn, "osu_files_dir")
    ex_i, ex_m = set(exclude_ids), set(exclude_md5)
    out = []
    for r in rows:
        r = dict(r)
        if r["beatmap_id"] in ex_i or r["md5"] in ex_m:
            continue
        est = difficulty.for_map(r, files, acc=acc)
        if est and abs(est["pp"] - target_pp) <= target_pp * band:
            r["pp_estimate"] = est["pp"]
            r["pp_engine"] = est["engine"]
            out.append(r)
    out.sort(key=lambda r: (-(r.get("playcount") or 0), abs(r["pp_estimate"] - target_pp)))
    return out[:limit]


def recommend_for_user(conn, user_id: int, acc: float = 0.98, limit: int = 20) -> dict:
    top = conn.execute("SELECT beatmap_id, pp FROM scores WHERE user_id = ? AND mode = 0 AND pp IS NOT NULL "
                       "ORDER BY pp DESC LIMIT 20", (user_id,)).fetchall()
    if not top:
        raise LookupError(f"no osu!standard scores with pp for user {user_id} in the imported dump")
    played = {r[0] for r in conn.execute("SELECT beatmap_id FROM scores WHERE user_id = ?", (user_id,))}
    target = round(sum(r["pp"] for r in top) / len(top) * 1.05, 1)
    return {"target_pp": target, "basis": f"average of top {len(top)} scores +5%",
            "maps": near_pp(conn, "dump", target, acc, 0.12, limit, exclude_ids=played)}


# ------------------------------------------------------------------ stats
def stats(conn, source: str = "dump") -> dict:
    t = map_table(source)
    total = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    res = {"source": source, "maps": total}
    res["by_mode"] = {str(r[0]): r[1] for r in conn.execute(f"SELECT mode, COUNT(*) FROM {t} GROUP BY mode")}
    res["by_status"] = {STATUS_LABEL.get(r[0], str(r[0])): r[1] for r in conn.execute(f"SELECT status, COUNT(*) FROM {t} GROUP BY status")}
    hist = {}
    for (s,) in conn.execute(f"SELECT stars FROM {t} WHERE stars IS NOT NULL"):
        b = min(int(s * 2) / 2, 10.0)
        hist[b] = hist.get(b, 0) + 1
    res["star_histogram"] = [{"stars": k, "count": hist[k]} for k in sorted(hist)]
    agg = conn.execute(f"SELECT AVG(stars), AVG(bpm), AVG(length), MIN(bpm), MAX(bpm) FROM {t}").fetchone()
    res["avg_stars"], res["avg_bpm"], res["avg_length"] = [round(x, 2) if x is not None else None for x in agg[:3]]
    res["bpm_range"] = [agg[3], agg[4]]
    res["top_mappers"] = [{"creator": r[0], "maps": r[1]} for r in conn.execute(
        f"SELECT creator, COUNT(*) c FROM {t} WHERE creator IS NOT NULL GROUP BY creator ORDER BY c DESC, creator LIMIT 10")]
    if source == "dump":
        res["scores"] = conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0]
        res["users"] = conn.execute("SELECT COUNT(*) FROM user_stats").fetchone()[0]
        res["top_users"] = [dict(r) for r in conn.execute(
            "SELECT user_id, username, pp, accuracy, playcount, country FROM user_stats WHERE mode = 0 ORDER BY pp DESC LIMIT 10")]
        res["most_played_maps"] = [dict(r) for r in conn.execute(
            "SELECT b.beatmap_id, b.artist, b.title, b.version, b.stars, COUNT(*) AS scores FROM scores s "
            "JOIN beatmaps b ON b.beatmap_id = s.beatmap_id GROUP BY s.beatmap_id ORDER BY scores DESC LIMIT 10")]
    return res
