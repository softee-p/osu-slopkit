"""Tournament helpers from an imported dump: a mappool by slots and star range, pool stats, player seeding.

HR and DT star ratings for osu!standard maps aren't in the public dumps, so they are estimated with the star
model (nomod stars x the model's mod effect). They're marked as estimates; with the .osu files, use rosu-pp.
"""
from __future__ import annotations

import csv
import io
import json
import math
import random
import re
from pathlib import Path

from . import ml

SLOT_MODS = {"NM": 0, "HD": ml.HD, "HR": ml.HR, "DT": ml.DT, "FM": 0, "TB": 0}
ORDER = ["NM", "HD", "HR", "DT", "FM", "TB"]
DEFAULT_SLOTS = "NM5 HD3 HR3 DT4 FM2 TB1"


MODEL_CANDIDATES = 1500  # per HR/DT slot; keeps a pool build on a full dump to a few seconds


def parse_slots(text: str = DEFAULT_SLOTS) -> list[tuple[str, int]]:
    out = {}
    for name, n in re.findall(r"([A-Za-z]{2})\s*(\d+)", text or ""):
        name = name.upper()
        if name not in SLOT_MODS:
            raise ValueError(f"unknown slot {name!r}; use NM, HD, HR, DT, FM, TB")
        out[name] = out.get(name, 0) + int(n)
    if not out:
        raise ValueError("slots look like 'NM5 HD3 HR3 DT4 FM2 TB1'")
    if sum(out.values()) > 40:
        raise ValueError("at most 40 maps in a pool")
    return [(k, out[k]) for k in ORDER if k in out]


def parse_range(text) -> tuple[float, float]:
    if isinstance(text, (list, tuple)):
        lo, hi = float(text[0]), float(text[1])
    else:
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*", str(text))
        if not m:
            raise ValueError("star range looks like 5.0-5.8")
        lo, hi = float(m.group(1)), float(m.group(2))
    if not 0 < lo < hi <= 15:
        raise ValueError("star range must be low-high, between 0 and 15")
    return lo, hi


def targets(slot: str, n: int, lo: float, hi: float) -> list[float]:
    """Star targets inside a slot: spread across the range, a little higher for the mod slots' later maps."""
    if slot == "TB":
        return [hi + 0.15] * n
    if slot == "FM":
        lo = (lo + hi) / 2
    return [lo + (hi - lo) * (i + 0.5) / n for i in range(n)]


def _candidates(conn, mode, lo, hi, min_len, max_len, statuses):
    q = f"""SELECT beatmap_id, beatmapset_id, artist, title, creator, version, mode, status, stars, bpm, length, drain,
        ar, od, cs, hp, circles, sliders, spinners, playcount, md5 FROM beatmaps WHERE mode = ? AND stars BETWEEN ? AND ?
        AND drain BETWEEN ? AND ? AND status IN ({','.join('?' * len(statuses))}) AND bpm > 0"""
    return [dict(r) for r in conn.execute(q, (mode, lo, hi, min_len, max_len, *statuses))]


def build_pool(conn, slots=DEFAULT_SLOTS, stars="5.0-5.8", mode=0, seed=0, min_length=75, max_length=300,
               tb_length=(180, 420), loved=False, mapper_limit=2, models=None) -> dict:
    lo, hi = parse_range(stars)
    plan = parse_slots(slots) if isinstance(slots, str) else slots
    rng = random.Random(seed)
    statuses = (1, 2, 4) if loved else (1, 2)
    used_sets, mappers, pool = set(), {}, []
    est_cache = {}
    for slot, n in plan:
        mod = SLOT_MODS[slot]
        ln = tb_length if slot == "TB" else (min_length, max_length)
        if mod & ml.DT:
            band = (lo / 1.55 - 0.3, (hi + 0.3) / 1.3 + 0.3)
        elif mod & ml.HR:
            band = (lo / 1.2 - 0.2, hi + 0.3)
        else:
            band = (lo - 0.4, hi + 0.5)
        cands = _candidates(conn, mode, band[0], band[1], ln[0], ln[1], statuses)
        if not cands:
            raise LookupError(f"no {slot} candidates between {band[0]:.2f} and {band[1]:.2f} stars; import a dump with beatmaps")
        if mod & (ml.HR | ml.DT):  # cheap prefilter before the model: rough fixed factor, generous margin, most played first
            f = ml.STAR_MOD_FACTOR[ml.DT if mod & ml.DT else ml.HR]
            cands = [c for c in cands if lo - 0.7 <= c["stars"] * f <= hi + 0.7]
            cands = sorted(cands, key=lambda c: -(c["playcount"] or 0))[:MODEL_CANDIDATES]
        for c in cands:
            key = (c["beatmap_id"], mod)
            if key not in est_cache:
                est_cache[key] = (ml.stars_with_mods(c, mod, mode, models) if mod & (ml.HR | ml.DT) else c["stars"])
            c["slot_stars"] = est_cache[key]
            c["jitter"] = rng.random() * 0.02
        for i, t in enumerate(targets(slot, n, lo, hi)):
            best, best_s = None, None
            for c in cands:
                if c["beatmapset_id"] in used_sets or mappers.get(c["creator"], 0) >= mapper_limit:
                    continue
                s = abs(c["slot_stars"] - t)
                if slot == "HR" and (c["cs"] or 0) > 4.6:
                    s += 0.25  # HR makes circles 30% smaller
                if slot == "DT" and (c["bpm"] or 0) * 1.5 > 300:
                    s += 0.25
                if slot == "TB":
                    s -= 0.0005 * min(400, c["drain"] or 0)
                s -= 0.015 * math.log1p(c["playcount"] or 0)
                s += c["jitter"]
                if best_s is None or s < best_s:
                    best, best_s = c, s
            if best is None:
                raise LookupError(f"ran out of {slot} maps ({len(cands)} candidates, unique sets, at most {mapper_limit} per mapper); "
                                  "widen the star range, use fewer slots, raise --mapper-limit or import a bigger dump")
            used_sets.add(best["beatmapset_id"])
            mappers[best["creator"]] = mappers.get(best["creator"], 0) + 1
            rate = ml.rate_of(mod)
            a = ml.apply_mods(best, mod)
            pool.append({"slot": f"{slot}{i + 1}", "mods": slot, "beatmap_id": best["beatmap_id"],
                         "beatmapset_id": best["beatmapset_id"], "md5": best["md5"], "artist": best["artist"],
                         "title": best["title"], "version": best["version"], "creator": best["creator"],
                         "stars": round(best["slot_stars"], 2), "stars_nomod": best["stars"],
                         "stars_estimated": bool(mod & (ml.HR | ml.DT)), "bpm": round((best["bpm"] or 0) * rate, 1),
                         "length": int((best["drain"] or 0) / rate), "ar": round(a["ar"], 1), "od": round(a["od"], 1),
                         "cs": round(a["cs"], 1), "playcount": best["playcount"]})
    return {"slots": [f"{s}{n}" for s, n in plan], "stars": [lo, hi], "mode": mode, "seed": seed, "maps": pool,
            "stats": pool_stats(pool), "note": "HR/DT stars are estimates from the star model (nomod stars x its mod effect)"}


def pool_stats(pool: list[dict]) -> dict:
    by = {}
    for m in pool:
        by.setdefault(m["mods"], []).append(m)
    slots = {}
    for k, ms in by.items():
        st = [m["stars"] for m in ms]
        slots[k] = {"maps": len(ms), "stars_min": min(st), "stars_mean": round(sum(st) / len(st), 2), "stars_max": max(st),
                    "length_mean": round(sum(m["length"] for m in ms) / len(ms)), "bpm_mean": round(sum(m["bpm"] for m in ms) / len(ms)),
                    "ar_mean": round(sum(m["ar"] for m in ms) / len(ms), 1), "od_mean": round(sum(m["od"] for m in ms) / len(ms), 1)}
    rising = all(all(a["stars"] <= b["stars"] + 1e-9 for a, b in zip(ms, ms[1:])) for k, ms in by.items() if k not in ("TB",))
    allst = [m["stars"] for m in pool]
    return {"maps": len(pool), "total_minutes": round(sum(m["length"] for m in pool) / 60, 1),
            "stars_min": min(allst), "stars_max": max(allst), "stars_mean": round(sum(allst) / len(allst), 2),
            "mappers": len({m["creator"] for m in pool}), "sets": len({m["beatmapset_id"] for m in pool}),
            "rising_within_slots": rising, "slots": slots}


def export_pool(pool: dict, out, fmt=None, force=False) -> Path:
    out = Path(out)
    if out.exists() and not force:
        raise FileExistsError(f"{out} exists; pass --force to replace it")
    fmt = fmt or out.suffix.lstrip(".").lower()
    if fmt == "json":
        out.write_text(json.dumps(pool, indent=1), encoding="utf-8")
    elif fmt == "csv":
        buf = io.StringIO()
        cols = ["slot", "beatmap_id", "artist", "title", "version", "creator", "stars", "stars_estimated", "bpm", "length", "ar", "od", "cs", "md5"]
        w = csv.writer(buf)
        w.writerow(cols)
        for m in pool["maps"]:
            w.writerow([m.get(c) for c in cols])
        out.write_text(buf.getvalue(), encoding="utf-8")
    elif fmt == "md":
        lines = [f"| Slot | Map | Stars | BPM | Length | AR | OD |", "|---|---|---:|---:|---:|---:|---:|"]
        for m in pool["maps"]:
            lines.append(f"| {m['slot']} | {m['artist']} - {m['title']} [{m['version']}] ({m['creator']}) | "
                         f"{m['stars']:.2f}{'*' if m['stars_estimated'] else ''} | {m['bpm']:.0f} | {m['length'] // 60}:{m['length'] % 60:02d} | {m['ar']} | {m['od']} |")
        lines.append("\n\\* estimated with the star model")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif fmt == "db":
        from . import legacydb
        cols = []
        for slot in dict.fromkeys(m["mods"] for m in pool["maps"]):
            cols.append(legacydb.Collection(f"Pool {slot}", [m["md5"] for m in pool["maps"] if m["mods"] == slot and m["md5"]]))
        out.write_bytes(legacydb.write_collections(20240820, cols))
    else:
        raise ValueError("format must be json, csv, md or db")
    return out


def load_pool(path) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if "maps" not in d:
        raise ValueError("not a pool file (no 'maps')")
    return d


def bracket_order(n: int) -> list[int]:
    """Standard seeding order for a bracket of n (a power of two): 1 vs n, then the halves mirror."""
    order = [1]
    while len(order) < n:
        m = len(order) * 2
        order = [x for s in order for x in (s, m + 1 - s)]
    return order


def seed_players(conn, players=None, top=None, country=None, mode=0, method="skill", groups=0) -> dict:
    """Seed by dump player stats. method: 'pp' (total pp) or 'skill' (total pp blended with top-10 play pp)."""
    rows = []
    if players:
        for p in players:
            p = str(p).strip()
            r = conn.execute("SELECT * FROM user_stats WHERE mode = ? AND (user_id = ? OR lower(username) = lower(?))",
                             (mode, int(p) if p.isdigit() else -1, p)).fetchone()
            if not r:
                raise LookupError(f"no {ml.MODE_NAMES[mode]} player {p!r} in the imported dump")
            rows.append(dict(r))
    else:
        q = "SELECT * FROM user_stats WHERE mode = ?" + (" AND country = ?" if country else "") + " ORDER BY pp DESC LIMIT ?"
        rows = [dict(r) for r in conn.execute(q, (mode, *( [country.upper()] if country else []), int(top or 16)))]
    if len(rows) < 2:
        raise LookupError("need at least two players to seed")
    for r in rows:
        tops = [x[0] for x in conn.execute("SELECT pp FROM scores WHERE user_id = ? AND mode = ? AND pp > 0 ORDER BY pp DESC LIMIT 10",
                                          (r["user_id"], mode))]
        r["top10_pp"] = round(sum(tops) / len(tops), 1) if tops else None
    maxpp = max(r["pp"] or 0 for r in rows) or 1
    maxtop = max((r["top10_pp"] or 0) for r in rows) or 1
    for r in rows:
        r["skill"] = round(100 * (0.6 * (r["pp"] or 0) / maxpp + 0.4 * ((r["top10_pp"] or 0) / maxtop if r["top10_pp"] else (r["pp"] or 0) / maxpp)), 2)
    key = (lambda r: -(r["pp"] or 0)) if method == "pp" else (lambda r: -r["skill"])
    rows.sort(key=key)
    seeds = [{"seed": i + 1, "user_id": r["user_id"], "username": r["username"], "country": r["country"],
              "pp": r["pp"], "rank": r["rank"], "accuracy": r["accuracy"], "top10_pp": r["top10_pp"], "skill": r["skill"]}
             for i, r in enumerate(rows)]
    size = 1 << (len(seeds) - 1).bit_length()
    order = bracket_order(size)
    by_seed = {s["seed"]: s for s in seeds}
    matches = []
    for a, b in zip(order[::2], order[1::2]):
        matches.append({"high": by_seed.get(a, {"seed": a, "username": "bye"}), "low": by_seed.get(b, {"seed": b, "username": "bye"})})
    out = {"method": method, "mode": mode, "players": len(seeds), "bracket_size": size, "seeds": seeds, "first_round": matches}
    if groups and groups > 1:
        g = [[] for _ in range(groups)]
        for i, s in enumerate(seeds):
            row = i // groups
            g[i % groups if row % 2 == 0 else groups - 1 - i % groups].append(s["seed"])
        out["groups"] = [{"group": chr(65 + i), "seeds": x} for i, x in enumerate(g)]
    return out
