"""Apply the ML models to your own data (local scores and maps) or to a player in an imported dump."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from . import ml

MAP_SELECT = ("beatmap_id, beatmapset_id, artist, title, creator, version, mode, status, stars, bpm, length, drain, "
              "ar, od, cs, hp, circles, sliders, spinners, playcount, md5")


def _ts(iso) -> float | None:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


def local_plays(conn) -> list[dict]:
    """Your local plays (osu!standard) with pp estimates and map attributes, oldest first."""
    from . import progress
    attrs = {r["md5"]: dict(r) for r in conn.execute(f"SELECT {MAP_SELECT} FROM local_maps WHERE md5 IS NOT NULL")}
    out = []
    for p in progress.gather(conn):
        m = attrs.get(p.get("beatmap_md5")) or {}
        if (m.get("mode") or 0) != 0:
            continue
        t = _ts(p.get("played_at"))
        out.append({**{k: m.get(k) for k in ("bpm", "length", "drain", "ar", "od", "cs", "hp", "circles", "sliders",
                                                "spinners", "title", "version", "artist", "md5", "beatmap_id")},
                    "stars": p.get("stars") or m.get("stars"), "pp": p.get("pp_estimate"), "accuracy": p.get("accuracy"),
                    "mods": p.get("mods") or 0, "t": t, "played_at": p.get("played_at")})
    return [p for p in out if p["t"]]


def dump_plays(conn, user_id: int, mode: int) -> list[dict]:
    from .ml_train import load_plays
    plays = load_plays(conn, mode, user_id=int(user_id))
    if not plays:
        raise LookupError(f"no {ml.MODE_NAMES[mode]} scores with pp for user {user_id} in the imported dump")
    return next(iter(plays.values()))


def _who(conn, user_id, mode):
    if user_id is None:
        return local_plays(conn), "you (local scores)", 0
    row = conn.execute("SELECT username FROM user_stats WHERE user_id = ? AND mode = ?", (int(user_id), mode)).fetchone()
    return dump_plays(conn, user_id, mode), (row[0] if row and row[0] else f"player {user_id}"), mode


def profile(conn, user_id=None, mode=0, models=None) -> dict:
    plays, who, mode = _who(conn, user_id, mode)
    res = ml.skill_profile(plays, mode, models)
    return {**res, "player": who, "plays": len(plays)}


def next_pb(conn, user_id=None, mode=0, models=None) -> dict:
    plays, who, mode = _who(conn, user_id, mode)
    hist = [(p["t"], p["pp"]) for p in plays if p.get("pp")]
    res = ml.predict_next_pb(hist, mode, models)
    return {**res, "player": who, "plays": len(hist)}


def _map_row(conn, key, mode=None):
    k = str(key).strip()
    for table in ("local_maps", "beatmaps"):
        r = conn.execute(f"SELECT {MAP_SELECT} FROM {table} WHERE md5 = ? OR (beatmap_id = ? AND beatmap_id > 0)",
                         (k.lower(), int(k) if k.isdigit() else -1)).fetchone()
        if r:
            return dict(r), table
    if k.lower().endswith(".osu") and Path(k).is_file():
        from .tools import resolve_map
        r = resolve_map(conn, k)
        if r.get("md5"):
            return _map_row(conn, r["md5"])
    raise LookupError(f"no map {k!r} in your local maps or the imported dump")


@lru_cache(maxsize=512)
def _patterns_for(path: str, mtime: float) -> dict | None:
    from .drills import find_patterns
    from .osufile import parse_osu
    try:
        bm = parse_osu(Path(path).read_bytes())
    except Exception:
        return None
    pats = find_patterns(bm)
    n = max(1, len(bm.hit_objects))
    streams = sum(p["count"] for p in pats if p["kind"] == "stream")
    jumps = [p for p in pats if p["kind"] == "jump"]
    return {"stream_frac": streams / n, "jump_frac": sum(p["count"] for p in jumps) / n,
            "spacing": (sum(p["spacing"] * p["count"] for p in jumps) / max(1, sum(p["count"] for p in jumps))) if jumps else 0.0}


def patterns_for_md5(conn, md5) -> dict | None:
    r = conn.execute("SELECT path FROM local_maps WHERE md5 = ?", (md5,)).fetchone()
    if not r or not r[0] or not Path(r[0]).is_file():
        return None
    return _patterns_for(r[0], Path(r[0]).stat().st_mtime)


def _candidates(conn, source, mode, lo, hi, exclude_md5=(), limit=20000):
    table = "beatmaps" if source == "dump" else "local_maps"
    rows = conn.execute(f"SELECT {MAP_SELECT} FROM {table} WHERE mode = ? AND stars BETWEEN ? AND ? AND bpm > 0 "
                        f"ORDER BY playcount DESC LIMIT ?", (mode, lo, hi, limit)).fetchall()
    ex = set(exclude_md5)
    return [dict(r) for r in rows if r["md5"] not in ex]


def similar(conn, key, k=10, source="dump", models=None) -> dict:
    target, where = _map_row(conn, key)
    mode = int(target.get("mode") or 0)
    model = ml.require(f"embed-m{mode}", models)
    s = float(target.get("stars") or 0)
    cands = [c for c in _candidates(conn, source, mode, s - 0.75, s + 0.75) if c["md5"] != target.get("md5")]
    tp = patterns_for_md5(conn, target.get("md5")) if target.get("md5") else None
    pats = {c["md5"]: patterns_for_md5(conn, c["md5"]) for c in cands[:400]} if source == "local" and tp else None
    ranked = ml.rank_similar(target, cands, model, k, pop_weight=0.0 if source == "local" else None,
                             target_patterns=tp, patterns={m: p for m, p in (pats or {}).items() if p})
    return {"target": target, "source": source, "patterns_used": bool(tp and pats), "model_source": model.get("source"),
            "maps": ranked}


def recommend(conn, k=15, source="dump", models=None, top=30) -> dict:
    """Maps like your best local plays, a little above their average star rating, that you haven't played."""
    plays = [p for p in local_plays(conn) if p.get("pp") and p.get("md5")]
    if len(plays) < 5:
        raise LookupError("need at least 5 local plays with pp; run osutk scan first")
    model = ml.require("embed-m0", models)
    best = {}
    for p in sorted(plays, key=lambda p: -p["pp"]):
        best.setdefault(p["md5"], p)
    tops = list(best.values())[:top]
    vecs = [ml.embed({**p, "stars": p["stars"]}, model) for p in tops if p.get("stars")]
    c = ml.centroid(vecs)
    ms = sum(p["stars"] for p in tops if p.get("stars")) / max(1, len(vecs))
    played = {p["md5"] for p in plays}
    lo, hi = round(ms - 0.3, 2), round(ms + 0.5, 2)
    cands = _candidates(conn, source, 0, lo, hi, played)
    ranked = ml.rank_similar(c, cands, model, k)
    return {"based_on": len(tops), "mean_stars": round(ms, 2), "band": [lo, hi],
            "source": source, "model_source": model.get("source"), "pop_weight": model.get("pop_weight", 0.0), "maps": ranked}


def star_check(conn, key, mods=0, models=None) -> dict:
    """The star predictor next to the exact rosu-pp number (when the .osu file is here)."""
    from .difficulty import calculate, parse_mods
    mods = parse_mods(mods)
    row, where = _map_row(conn, key)
    mode = int(row.get("mode") or 0)
    out = {"map": row, "mods": mods, "predicted": round(ml.predict_stars(row, mods, mode, models), 3),
           "listed": row.get("stars"), "model_source": ml.require(f"stars-m{mode}", models).get("source")}
    out["listed_with_mods_estimate"] = round(ml.stars_with_mods(row, mods, mode, models) or 0, 3) if row.get("stars") else None
    p = conn.execute("SELECT path FROM local_maps WHERE md5 = ?", (row.get("md5"),)).fetchone()
    if p and p[0] and Path(p[0]).is_file():
        try:
            out["exact"] = round(calculate(p[0], mods=mods)["stars"], 3)
        except Exception:
            out["exact"] = None
    return out


def models_info(models=None) -> dict:
    card = ml.load("card", models)
    return {"models": ml.list_models(models), "card": card}
