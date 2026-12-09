"""Local mode: read an osu! stable install (Songs/*.osu, osu!.db, scores.db, collection.db).

Every file is keyed by size + mtime, so re-scans only parse what changed."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import legacydb
from .binio import ticks_to_datetime
from .osufile import parse_osu
from . import difficulty
from .replay import parse_osr
from .store import MAP_COLS, get_meta, set_meta

OSUDB_STATUS = {4: 1, 5: 2, 6: 3, 7: 4, 2: 0}  # osu!.db ranked status -> dump "approved" scheme


def find_files(osu_dir: Path) -> dict:
    osu_dir = Path(osu_dir)
    found = {}
    for kind, names in (("osudb", ["osu!.db"]), ("scores", ["scores.db"]),
                        ("collections", ["collection.db", "collections.db"])):
        for n in names:
            if (osu_dir / n).is_file():
                found[kind] = osu_dir / n
                break
    return found


def _unchanged(conn, path: Path, kind: str) -> bool:
    st = path.stat()
    r = conn.execute("SELECT size, mtime_ns FROM local_files WHERE path=?", (str(path),)).fetchone()
    return bool(r and r["size"] == st.st_size and r["mtime_ns"] == st.st_mtime_ns)


def _mark(conn, path: Path, kind: str):
    st = path.stat()
    conn.execute("INSERT OR REPLACE INTO local_files VALUES(?,?,?,?,?)",
                 (str(path), kind, st.st_size, st.st_mtime_ns, datetime.now(timezone.utc).isoformat(timespec="seconds")))


def _iso(ticks: int):
    dt = ticks_to_datetime(ticks)
    return dt.isoformat(timespec="seconds") if dt else None


def load_scores(conn, path: Path, force=False) -> int | None:
    if not force and _unchanged(conn, path, "scores"):
        return None
    _, scores = legacydb.read_scores(path.read_bytes())
    conn.execute("DELETE FROM local_scores")
    rows = []
    for s in scores:
        acc = legacydb.accuracy(s.mode, s.n300, s.n100, s.n50, s.geki, s.katu, s.miss)
        g = legacydb.grade(s.mode, s.n300, s.n100, s.n50, s.geki, s.katu, s.miss, s.mods)
        rows.append((s.beatmap_md5, s.replay_md5, s.player, s.mode, s.n300, s.n100, s.n50, s.geki, s.katu, s.miss,
                     s.score, s.max_combo, int(s.perfect), s.mods, _iso(s.timestamp), s.timestamp, s.online_id,
                     round(acc, 6), g))
    conn.executemany("INSERT INTO local_scores VALUES(" + ",".join("?" * 19) + ")", rows)
    _mark(conn, path, "scores")
    return len(rows)


def load_collections(conn, path: Path, force=False) -> int | None:
    if not force and _unchanged(conn, path, "collections"):
        return None
    _, cols = legacydb.read_collections(path.read_bytes())
    conn.execute("DELETE FROM collections")
    conn.executemany("INSERT INTO collections VALUES(?,?,?)",
                     [(c.name, m, i) for c in cols for i, m in enumerate(c.md5s)])
    _mark(conn, path, "collections")
    return len(cols)


def load_osudb(conn, path: Path, force=False) -> int | None:
    if not force and _unchanged(conn, path, "osudb"):
        return None
    db = legacydb.read_osudb(path.read_bytes())
    conn.execute("DELETE FROM osudb_maps")
    rows = []
    for m in db.beatmaps:
        stars = m["stars"].get(legacydb.MODES.get(m["mode"], "osu"), {}).get(0) if m["stars"] else None
        if m["mode"] == 2:
            stars = m["stars"].get("catch", {}).get(0)
        bpm = None
        unin = [tp for tp in m["timing_points"] if tp[2] and tp[0] > 0]
        if unin:
            bpm = round(60000.0 / unin[0][0], 3)
        rows.append((m["md5"], m["artist"], m["title"], m["creator"], m["version"], m["audio_file"], m["osu_file"],
                     m["folder"], OSUDB_STATUS.get(m["status"]), m["circles"], m["sliders"], m["spinners"],
                     m["ar"], m["cs"], m["hp"], m["od"], stars, m["drain_s"], round(m["total_ms"] / 1000),
                     m["difficulty_id"] or None, m["beatmapset_id"] or None, m["mode"], bpm, _iso(m["last_played"])))
    conn.executemany("INSERT OR REPLACE INTO osudb_maps VALUES(" + ",".join("?" * 24) + ")", rows)
    _mark(conn, path, "osudb")
    set_meta(conn, "osudb_player", db.player or "")
    return len(rows)


def scan_songs(conn, songs: Path) -> dict:
    files = []
    for root, _dirs, fns in os.walk(songs):
        files += [Path(root) / fn for fn in fns if fn.lower().endswith(".osu")]
    return index_osu_files(conn, files, scope=songs)


def _under(path: str, scope) -> bool:
    if scope is None:
        return True
    s = str(scope).rstrip("/\\")
    return path == s or path.startswith(s + os.sep) or path.startswith(s + "/")


def index_osu_files(conn, files, scope=None, audio_known: bool = True) -> dict:
    """Index .osu files into local_beatmaps. Only entries under `scope` can be removed as gone.
    audio_known=False is for lazer's hash store, where the audio file's name is not recoverable."""
    seen, parsed, skipped, errors = set(), 0, 0, []
    # A file scanned before rosu-pp was available has no star rating yet: read it again once rosu-pp is there.
    known = {r["file"]: (r["size"], r["mtime_ns"]) if (r["stars"] is not None or not difficulty.HAVE_ROSU) else None
             for r in conn.execute("SELECT file, size, mtime_ns, stars FROM local_beatmaps") if _under(r["file"], scope)}
    for p in files:
        p = Path(p)
        key = str(p)
        seen.add(key)
        st = p.stat()
        if known.get(key) == (st.st_size, st.st_mtime_ns):
            skipped += 1
            continue
        try:
            bm = parse_osu(p.read_bytes())
        except Exception as e:  # keep scanning; report the bad file
            errors.append(f"{p}: {e}")
            continue
        s = bm.summary()
        stars = None
        if difficulty.HAVE_ROSU:
            try:
                calc = difficulty.calculate(str(p))
                stars, s["max_combo"] = calc["stars"], calc["max_combo"]
            except Exception as e:
                errors.append(f"{p}: star rating failed: {e}")
        audio = str(p.parent / s["audio"]) if (s["audio"] and audio_known) else None
        conn.execute("INSERT OR REPLACE INTO local_beatmaps (file, size, mtime_ns, beatmap_id, beatmapset_id, artist, "
                     "title, creator, version, mode, status, stars, bpm, length, drain, ar, od, cs, hp, circles, sliders, "
                     "spinners, max_combo, playcount, md5, audio_path, path, bpm_min, bpm_max, format_version) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (key, st.st_size, st.st_mtime_ns, s["beatmap_id"], s["beatmapset_id"], s["artist"], s["title"],
                      s["creator"], s["version"], s["mode"], None, stars, s["bpm"], s["length_s"], s["drain_s"],
                      s["ar"], s["od"], s["cs"], s["hp"], s["circles"], s["sliders"] + s["holds"], s["spinners"],
                      s["max_combo"], None, s["md5"], audio, key, s["bpm_min"], s["bpm_max"], s["format_version"]))
        parsed += 1
    gone = set(known) - seen
    conn.executemany("DELETE FROM local_beatmaps WHERE file=?", [(g,) for g in gone])
    return {"parsed": parsed, "unchanged": skipped, "removed": len(gone), "errors": errors}


def rebuild_local_maps(conn):
    """local_maps = parsed .osu files enriched with osu!.db (stars, status, play counts), plus osu!.db-only entries."""
    conn.execute("DELETE FROM local_maps")
    cols = ",".join(MAP_COLS)
    conn.execute(f"""INSERT OR IGNORE INTO local_maps ({cols})
        SELECT l.beatmap_id, l.beatmapset_id, l.artist, l.title, l.creator, l.version, l.mode,
               o.status, COALESCE(l.stars, o.stars), l.bpm, l.length, l.drain, l.ar, l.od, l.cs, l.hp, l.circles, l.sliders, l.spinners,
               l.max_combo, (SELECT COUNT(*) FROM local_scores s WHERE s.beatmap_md5 = l.md5), l.md5, l.audio_path, l.path
        FROM local_beatmaps l LEFT JOIN osudb_maps o ON o.md5 = l.md5""")
    songs = get_meta(conn, "songs_dir")
    conn.execute(f"""INSERT OR IGNORE INTO local_maps ({cols})
        SELECT o.beatmap_id, o.beatmapset_id, o.artist, o.title, o.creator, o.version, o.mode, o.status, o.stars, o.bpm,
               o.length, o.drain, o.ar, o.od, o.cs, o.hp, o.circles, o.sliders, o.spinners,
               o.circles + 2*o.sliders + o.spinners,
               (SELECT COUNT(*) FROM local_scores s WHERE s.beatmap_md5 = o.md5), o.md5,
               CASE WHEN ? IS NOT NULL AND o.folder IS NOT NULL AND o.audio IS NOT NULL
                    THEN ? || '/' || o.folder || '/' || o.audio END, NULL
        FROM osudb_maps o""", (songs, songs))


def scan(conn, osu_dir, songs_dir=None, force=False) -> dict:
    osu_dir = Path(osu_dir).expanduser().resolve()
    if not osu_dir.is_dir():
        raise FileNotFoundError(f"osu! folder not found: {osu_dir}")
    songs = Path(songs_dir).expanduser().resolve() if songs_dir else osu_dir / "Songs"
    set_meta(conn, "osu_dir", str(osu_dir))
    set_meta(conn, "songs_dir", str(songs) if songs.is_dir() else None)
    files = find_files(osu_dir)
    out = {"osu_dir": str(osu_dir), "found": {k: str(v) for k, v in files.items()}}
    out["osudb_maps"] = load_osudb(conn, files["osudb"], force) if "osudb" in files else "missing"
    out["scores"] = load_scores(conn, files["scores"], force) if "scores" in files else "missing"
    out["collections"] = load_collections(conn, files["collections"], force) if "collections" in files else "missing"
    out["songs"] = scan_songs(conn, songs) if songs.is_dir() else "missing"
    out["replays"] = scan_replays(conn, [osu_dir / "Replays", osu_dir / "Data" / "r"])
    rebuild_local_maps(conn)
    conn.commit()
    for k in ("osudb_maps", "scores", "collections"):
        if out[k] is None:
            out[k] = "unchanged"
    out["local_maps"] = conn.execute("SELECT COUNT(*) FROM local_maps").fetchone()[0]
    return out


def refresh_scores(conn) -> bool:
    """Cheap re-read of scores.db if it changed (used by the overlay)."""
    d = get_meta(conn, "osu_dir")
    if not d:
        return False
    f = find_files(Path(d)).get("scores")
    if f and load_scores(conn, f) is not None:
        rebuild_local_maps(conn)
        conn.commit()
        return True
    return False


# ------------------------------------------------------------------ queries
_HIST_SQL = """SELECT s.*, m.artist, m.title, m.version, m.creator, m.stars, m.od, m.ar, m.circles, m.sliders, m.spinners,
  m.max_combo AS map_max_combo, m.beatmap_id, m.creator, m.path FROM local_scores s LEFT JOIN local_maps m ON m.md5 = s.beatmap_md5"""


def _enrich(r) -> dict:
    d = dict(r)
    d["mods_str"] = legacydb.mods_to_str(d.get("mods") or 0)
    est = None
    if d.get("path") or d.get("stars"):
        row = {"path": d.get("path"), "stars": d.get("stars"), "mode": d.get("mode"), "od": d.get("od"), "ar": d.get("ar"),
               "circles": d.get("circles"), "sliders": d.get("sliders"), "spinners": d.get("spinners"),
               "max_combo": d.get("map_max_combo")}
        mods = (d.get("mods") or 0) & ~(1 << 23)  # Target Practice is not a pp mod
        try:
            est = difficulty.for_map(row, mods=mods, combo=d["max_combo"], misses=d["miss"], n300=d["n300"],
                                     n100=d["n100"], n50=d["n50"], n_geki=d["geki"], n_katu=d["katu"],
                                     mode=d.get("mode")) if d.get("path") else \
                difficulty.for_map(row, mods=mods, acc=d["accuracy"], misses=d["miss"], combo=d["max_combo"])
        except Exception:
            est = None
    d["pp_estimate"] = est["pp"] if est else None
    d["pp_engine"] = est["engine"] if est else None
    for k in ("pp_aim", "pp_speed", "pp_accuracy"):
        d[k] = est.get(k) if est and not est.get("approximate") else None
    d["stars_mod"] = est["stars"] if est and not est.get("approximate") else d.get("stars")
    return d


def history(conn, player=None, limit=50) -> list[dict]:
    sql, args = _HIST_SQL, []
    if player:
        sql += " WHERE s.player = ?"
        args.append(player)
    sql += " ORDER BY s.ticks DESC LIMIT ?"
    return [_enrich(r) for r in conn.execute(sql, args + [int(limit)])]


def _week(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    monday = (d - timedelta(days=d.weekday())).date()
    return monday.isoformat()


def local_stats(conn, player=None) -> dict:
    where, args = ("WHERE player = ?", [player]) if player else ("", [])
    row = conn.execute(f"SELECT COUNT(*), COUNT(DISTINCT beatmap_md5), AVG(accuracy), SUM(score), MIN(played_at), "
                       f"MAX(played_at) FROM local_scores {where}", args).fetchone()
    grades = {r[0]: r[1] for r in conn.execute(f"SELECT grade, COUNT(*) FROM local_scores {where} GROUP BY grade", args)}
    players = [r[0] for r in conn.execute("SELECT player FROM local_scores GROUP BY player ORDER BY COUNT(*) DESC")]
    weekly: dict[str, list[float]] = {}
    for (pa, acc) in conn.execute(f"SELECT played_at, accuracy FROM local_scores {where} ORDER BY ticks", args):
        if pa:
            weekly.setdefault(_week(pa), []).append(acc)
    trend = [{"week": w, "plays": len(v), "accuracy": round(sum(v) / len(v), 4)} for w, v in sorted(weekly.items())]
    top = sorted((h for h in history(conn, player, 100000) if h["pp_estimate"]), key=lambda h: -h["pp_estimate"])
    best_per_map, seen = [], set()
    for h in top:
        if h["beatmap_md5"] not in seen:
            seen.add(h["beatmap_md5"])
            best_per_map.append(h)
    return {
        "plays": row[0], "unique_maps": row[1], "avg_accuracy": round(row[2], 4) if row[2] is not None else None,
        "total_score": row[3] or 0, "first_play": row[4], "last_play": row[5], "grades": grades,
        "players": players, "accuracy_trend": trend, "top_plays": best_per_map[:10],
        "collections": [{"name": r[0], "maps": r[1]} for r in conn.execute(
            "SELECT name, COUNT(*) FROM collections GROUP BY name ORDER BY MIN(rowid)")],
        "local_maps": conn.execute("SELECT COUNT(*) FROM local_maps").fetchone()[0],
        "player_name": get_meta(conn, "osudb_player") or (players[0] if players else None),
    }


def practice(conn, player=None, min_plays: int = 2, limit: int = 10) -> dict:
    where, args = ("WHERE s.player = ?", [player]) if player else ("", [])
    per_map = conn.execute(f"""SELECT s.beatmap_md5, COUNT(*) plays, MAX(s.accuracy) best_acc, AVG(s.accuracy) avg_acc,
        MIN(s.miss) best_miss, MAX(s.max_combo) best_combo, MAX(s.perfect) fc, m.artist, m.title, m.version, m.stars,
        m.max_combo map_max_combo, MAX(s.played_at) last_played
        FROM local_scores s LEFT JOIN local_maps m ON m.md5 = s.beatmap_md5 {where}
        GROUP BY s.beatmap_md5""", args).fetchall()
    per_map = [dict(r) for r in per_map]
    weakest = sorted((r for r in per_map if r["plays"] >= min_plays), key=lambda r: (r["best_acc"], -r["plays"]))[:limit]
    for r in weakest:
        r["why"] = f"best {r['best_acc'] * 100:.2f}% over {r['plays']} plays"
    retry = []
    for r in per_map:
        if r["fc"] or (r["map_max_combo"] and r["best_miss"] == 0 and r["best_combo"] >= r["map_max_combo"]):
            continue
        near_combo = r["map_max_combo"] and r["best_combo"] >= 0.85 * r["map_max_combo"]
        if 1 <= (r["best_miss"] or 0) <= 3 or near_combo:
            reason = (f"{r['best_miss']} miss{'es' if r['best_miss'] != 1 else ''} away from a full combo"
                      if r["best_miss"] else f"combo {r['best_combo']}/{r['map_max_combo']}")
            retry.append({**r, "why": reason})
    retry.sort(key=lambda r: (r["best_miss"] or 0, -(r["stars"] or 0)))
    trend = local_stats(conn, player)["accuracy_trend"]
    change = None
    if len(trend) >= 2:
        change = round((trend[-1]["accuracy"] - trend[-2]["accuracy"]) * 100, 2)
    return {"weakest": weakest, "retry": retry[:limit], "accuracy_trend": trend,
            "accuracy_change_vs_previous_week": change}


def overlay(conn, session_hours: float = 4.0) -> dict:
    refresh_scores(conn)
    latest = history(conn, None, 1)
    if not latest:
        return {"latest": None, "session": None, "note": "No local scores yet. Run osutk scan <osu folder>."}
    last = latest[0]
    since = (datetime.fromisoformat(last["played_at"]) - timedelta(hours=session_hours)).isoformat(timespec="seconds")
    row = conn.execute("SELECT COUNT(*), AVG(accuracy), SUM(miss) FROM local_scores WHERE played_at >= ?", (since,)).fetchone()
    return {"latest": last, "session": {"plays": row[0], "avg_accuracy": round(row[1], 4) if row[1] else None,
                                        "misses": row[2], "since": since},
            "note": "Fed from your local scores.db only. osu! stable writes scores when a play is saved."}


def scan_replays(conn, dirs, files=None, scope=None) -> dict:
    """Index .osr files (osu!/Replays and osu!/Data/r, or an explicit file list). Unchanged files are skipped.
    Only entries under the scanned folders (or `scope`) can be removed as gone."""
    dirs = [Path(d) for d in dirs]
    paths = list(files or [])
    for d in dirs:
        if d.is_dir():
            paths += sorted(d.rglob("*.osr"))
    scopes = [scope] if scope is not None else dirs
    known = {r["path"]: (r["size"], r["mtime_ns"]) for r in conn.execute("SELECT path, size, mtime_ns FROM replays")
             if any(_under(r["path"], sc) for sc in scopes)}
    seen, parsed, errors = set(), 0, []
    for p in paths:
        p = Path(p)
        key = str(p)
        seen.add(key)
        st = p.stat()
        if known.get(key) == (st.st_size, st.st_mtime_ns):
            continue
        try:
            rp = parse_osr(p.read_bytes())
        except Exception as e:
            errors.append(f"{p}: {e}")
            continue
        conn.execute("INSERT OR REPLACE INTO replays VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (key, st.st_size, st.st_mtime_ns, rp.beatmap_md5, rp.replay_md5, rp.player, rp.mode, rp.mods,
                      rp.score, rp.n300, rp.n100, rp.n50, rp.geki, rp.katu, rp.miss, rp.max_combo,
                      _iso(rp.timestamp), len(rp.frames)))
        parsed += 1
    gone = set(known) - seen
    conn.executemany("DELETE FROM replays WHERE path=?", [(g,) for g in gone])
    return {"parsed": parsed, "unchanged": len(seen) - parsed - len(errors), "removed": len(gone), "errors": errors}


def list_replays(conn) -> list[dict]:
    rows = conn.execute("""SELECT r.rowid AS id, r.*, m.artist, m.title, m.version, m.stars, m.path AS map_path
        FROM replays r LEFT JOIN local_maps m ON m.md5 = r.beatmap_md5 ORDER BY r.played_at DESC""").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["mods_str"] = legacydb.mods_to_str(d["mods"] or 0)
        d["accuracy"] = round(legacydb.accuracy(d["mode"], d["n300"], d["n100"], d["n50"], d["geki"], d["katu"], d["miss"]), 6)
        out.append(d)
    return out


def get_replay(conn, replay_id: int) -> dict:
    r = next((x for x in list_replays(conn) if x["id"] == int(replay_id)), None)
    if not r:
        raise LookupError(f"replay {replay_id} not found; run osutk scan first")
    return r
