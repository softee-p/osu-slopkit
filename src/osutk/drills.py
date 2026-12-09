"""Pattern detection (streams, jumps) and weakest-pattern drills.

Heuristics, osu!standard only:
- gap = time from one object's start (or a slider's end) to the next object's start.
- stream: at least 5 objects in a row, each gap at most ~1/4 of a beat at the local BPM
  (≤ 1.15 × beat/4) and spacing under 2.2 circle radii. Its BPM is 15000 / median gap.
- jump: at least 3 consecutive gaps of about 1/2 beat or slower (≥ 0.85 × beat/2, ≤ 1.1 beat)
  with spacing of at least 2.5 circle radii. Its BPM is 30000 / median gap.
- weakness: from analysed replays, each miss is placed in the pattern it happened in.
  Miss rate = misses in that kind of pattern / objects of that kind, per 20-BPM band.
  Aim misses count towards jumps, tap misses towards streams when a miss sits outside both.
"""
from __future__ import annotations

import math
from pathlib import Path
from statistics import median

from . import analysis
from .osufile import parse_osu
from .replay import parse_osr


def _beat_at(bm, t: float) -> float:
    beat = 500.0
    for tp in bm.timing_points:
        if tp.time > t:
            break
        if tp.uninherited and tp.beat_length > 0:
            beat = tp.beat_length
    return beat


def find_patterns(bm) -> list[dict]:
    if bm.mode != 0:
        return []
    objs = [h for h in bm.hit_objects if h.kind in ("circle", "slider")]
    radius = 54.4 - 4.48 * bm.cs
    out = []
    i = 0
    n = len(objs)
    gaps = []
    for k in range(1, n):
        a, b = objs[k - 1], objs[k]
        gap = b.time - max(a.time, a.end_time if a.kind == "slider" else a.time)
        dist = math.hypot(b.x - a.x, b.y - a.y)
        gaps.append((gap, dist, _beat_at(bm, b.time), b.time - a.time))

    def runs(pred):
        res, start = [], None
        for k, g in enumerate(gaps):
            if pred(g):
                start = k if start is None else start
            else:
                if start is not None:
                    res.append((start, k))
                start = None
        if start is not None:
            res.append((start, len(gaps)))
        return res

    for s, e in runs(lambda g: 0 < g[3] <= 1.15 * g[2] / 4 and g[1] < 2.2 * radius):
        count = e - s + 1
        if count >= 5:
            seg = gaps[s:e]
            out.append({"kind": "stream", "first": s, "last": e, "count": count,
                        "start": objs[s].time, "end": objs[e].time,
                        "bpm": round(15000 / median(g[3] for g in seg)), "spacing": round(median(g[1] for g in seg), 1)})
    for s, e in runs(lambda g: 0.85 * g[2] / 2 <= g[3] <= 1.1 * g[2] and g[1] >= 2.5 * radius):
        if e - s >= 3:
            seg = gaps[s:e]
            out.append({"kind": "jump", "first": s, "last": e, "count": e - s + 1,
                        "start": objs[s].time, "end": objs[e].time,
                        "bpm": round(30000 / median(g[3] for g in seg)), "spacing": round(median(g[1] for g in seg), 1)})
    # map back from the circle/slider list to indices in bm.hit_objects
    index = [bm.hit_objects.index(o) for o in objs]
    for p in out:
        p["first"], p["last"] = index[p["first"]], index[p["last"]]
    return sorted(out, key=lambda p: p["start"])


def pattern_at(patterns: list[dict], idx: int) -> dict | None:
    for p in patterns:
        if p["first"] <= idx <= p["last"]:
            return p
    return None


def band(bpm: float) -> int:
    return int(bpm // 20 * 20)


def weakness_from(replays: list[tuple]) -> dict:
    """replays: [(analysis_result, beatmap)]. Returns per kind/band objects and misses, and the weakest."""
    stats: dict[tuple, dict] = {}
    kinds = {"jump": [0, 0], "stream": [0, 0], "other": [0, 0]}
    for res, bm in replays:
        if res.get("mode") != 0 or not res.get("supported"):
            continue
        pats = find_patterns(bm)
        in_pat = {}
        for p in pats:
            for i in range(p["first"], p["last"] + 1):
                in_pat[i] = p
        for i, h in enumerate(bm.hit_objects):
            if h.kind == "spinner":
                continue
            p = in_pat.get(i)
            kind = p["kind"] if p else "other"
            kinds[kind][0] += 1
            if p:
                st = stats.setdefault((p["kind"], band(p["bpm"])), {"kind": p["kind"], "band": band(p["bpm"]),
                                                                  "objects": 0, "misses": 0, "aim": 0, "tap": 0})
                st["objects"] += 1
        for m in res.get("misses", []):
            p = in_pat.get(m["index"])
            if p:
                st = stats[(p["kind"], band(p["bpm"]))]
                st["misses"] += 1
                st["aim" if m["type"] == "aim" else "tap"] += 1
                kinds[p["kind"]][1] += 1
            else:
                kinds["other"][1] += 1
    rows = []
    for st in stats.values():
        st["miss_rate"] = round(st["misses"] / st["objects"], 4) if st["objects"] else 0.0
        rows.append(st)
    rows.sort(key=lambda r: (-r["miss_rate"], -r["misses"]))
    weakest = next((r for r in rows if r["objects"] >= 8 and r["misses"]), None)
    totals = {k: {"objects": v[0], "misses": v[1], "miss_rate": round(v[1] / v[0], 4) if v[0] else 0.0}
              for k, v in kinds.items()}
    return {"by_band": rows, "totals": totals, "weakest": weakest}


def gather_weakness(conn) -> dict:
    """Analyse the indexed replays whose map is available."""
    from . import local
    pairs = []
    for r in local.list_replays(conn):
        if r["mode"] != 0 or not r.get("map_path") or not Path(r["map_path"]).is_file():
            continue
        try:
            rp = parse_osr(Path(r["path"]).read_bytes())
            bm = parse_osu(Path(r["map_path"]).read_bytes())
            pairs.append((analysis.analyze(rp, bm), bm))
        except Exception:
            continue
    out = weakness_from(pairs)
    out["replays"] = len(pairs)
    return out


def drill_plan(conn, kind: str, bpm_band: int | None = None, limit: int = 8) -> list[dict]:
    """Sections in your local osu!standard maps that train `kind`, closest to the BPM band first,
    slightly slower ones before faster ones (build up, then push)."""
    rows = conn.execute("SELECT md5, artist, title, version, stars, path FROM local_maps WHERE mode = 0 AND path IS NOT NULL "
                        "AND path NOT IN (SELECT path FROM generated)").fetchall()
    out = []
    for r in rows:
        p = Path(r["path"])
        if not p.is_file():
            continue
        try:
            bm = parse_osu(p.read_bytes())
        except Exception:
            continue
        for pat in find_patterns(bm):
            if pat["kind"] != kind:
                continue
            target = (bpm_band + 10) if bpm_band is not None else pat["bpm"]
            diff = pat["bpm"] - target
            out.append({**pat, "md5": r["md5"], "artist": r["artist"], "title": r["title"], "version": r["version"],
                        "stars": r["stars"], "path": r["path"],
                        "score": abs(diff) + (5 if diff > 0 else 0) - min(pat["count"], 32) * 0.5})
    out.sort(key=lambda d: d["score"])
    seen, best = set(), []
    for d in out:  # one section per map difficulty
        if d["md5"] in seen:
            continue
        seen.add(d["md5"])
        best.append(d)
    return best[:limit]


def section_window(pat: dict, before: int = 1500, after: int = 1000) -> tuple[int, int]:
    return max(0, int(pat["start"]) - before), int(pat["end"]) + after
