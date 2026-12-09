"""Replay analysis: hit errors, unstable rate, aim vs tap misses, cursor heatmap, replay comparison.

osu!standard is the main target. osu!mania and osu!taiko get best-effort hit errors (timing only).
osu!catch is not analysed for timing (heatmap only).

Model (std, stable rules, simplified):
- Hit windows from OD (after HR/EZ): 300 = 80-6*OD, 100 = 140-8*OD, 50 = 200-10*OD ms, in map time.
- Circle radius = 54.4 - 4.48*CS osu!pixels. HR flips objects vertically.
- A key press (M1/K1 or M2/K2 going down) hits the earliest unjudged circle or slider head when it lands
  inside the 50 window and the cursor is inside the circle. Each press is used once.
- A miss is "aim" when a press landed in time but the cursor was outside the circle, or the cursor never
  came near it. It is "tap" when the cursor was on the circle but no press landed in the window
  (a mistimed press nearby is reported with its offset).
- Not modelled: stack offsets, slider ticks/ends (slider breaks), spinners, notelock edge cases.
UR = 10 x standard deviation of hit errors, divided by the clock rate (as osu! shows it).
"""
from __future__ import annotations

import html
import math
from bisect import bisect_left, bisect_right
from statistics import mean, median, pstdev

from .difficulty import mod_clock
from .osufile import Beatmap
from .replay import Replay

MANIA_WINDOWS = ("MAX", "300", "200", "100", "50")


def std_windows(od: float) -> dict:
    return {"300": 80 - 6 * od, "100": 140 - 8 * od, "50": 200 - 10 * od}


def _mod_diff(bm: Beatmap, mods: int) -> tuple[float, float]:
    od, cs = bm.od, bm.cs
    if mods & 16:
        od, cs = min(10, od * 1.4), min(10, cs * 1.3)
    elif mods & 2:
        od, cs = od * 0.5, cs * 0.5
    return od, cs


def _presses(rp: Replay, mode: int, mania_keys: int = 0) -> list[dict]:
    out, prev = [], 0
    for f in rp.frames:
        if mode == 3:
            cur = int(f.x)
            new = cur & ~prev
            for col in range(mania_keys or 18):
                if new & (1 << col):
                    out.append({"t": f.t, "key": col, "x": f.x, "y": f.y})
            prev = cur
        else:
            cur = f.keys & 3  # K1 sets M1 and K2 sets M2, so bits 1 and 2 cover all four inputs
            new = cur & ~prev
            for k in (1, 2):
                if new & k:
                    out.append({"t": f.t, "key": k, "x": f.x, "y": f.y})
            prev = cur
    return out


def _summary(errors: list[float], rate: float) -> dict:
    if not errors:
        return {"hits": 0, "mean_error": None, "unstable_rate": None, "early": 0, "late": 0}
    return {"hits": len(errors), "mean_error": round(mean(errors), 2),
            "median_error": round(median(errors), 2),
            "unstable_rate": round(pstdev(errors) * 10 / rate, 2) if len(errors) > 1 else 0.0,
            "early": sum(1 for e in errors if e < 0), "late": sum(1 for e in errors if e > 0),
            "min_error": round(min(errors), 1), "max_error": round(max(errors), 1)}


def histogram(errors: list[float], limit: float, step: float = 5.0) -> list[dict]:
    n = int(math.ceil(limit / step))
    bins = {i: 0 for i in range(-n, n)}
    for e in errors:
        i = max(-n, min(n - 1, int(math.floor(e / step))))
        bins[i] += 1
    return [{"from": i * step, "to": (i + 1) * step, "count": c} for i, c in sorted(bins.items())]


def analyze(rp: Replay, bm: Beatmap) -> dict:
    mode = rp.mode
    rate = mod_clock(rp.mods)
    base = {"mode": mode, "player": rp.player, "mods": rp.mods, "clock_rate": rate, "beatmap_md5": rp.beatmap_md5,
            "header": {"n300": rp.n300, "n100": rp.n100, "n50": rp.n50, "geki": rp.geki, "katu": rp.katu,
                       "miss": rp.miss, "max_combo": rp.max_combo, "score": rp.score},
            "duration_ms": rp.frames[-1].t if rp.frames else 0, "frames": len(rp.frames)}
    if mode == 0:
        res = _analyze_std(rp, bm, rate)
    elif mode == 3:
        res = _analyze_mania(rp, bm, rate)
    elif mode == 1:
        res = _analyze_taiko(rp, bm, rate)
    else:
        res = {"supported": False, "note": "osu!catch timing is not analysed; only the cursor heatmap is available",
               "hits": [], "misses": [], "summary": _summary([], rate), "windows": {}}
    base.update(res)
    errs = [h["error"] for h in base["hits"]]
    w = base.get("windows") or {}
    base["histogram"] = histogram(errs, max(w.values()) if w else 100.0) if errs else []
    return base


def _analyze_std(rp: Replay, bm: Beatmap, rate: float) -> dict:
    od, cs = _mod_diff(bm, rp.mods)
    win = std_windows(od)
    radius = 54.4 - 4.48 * cs
    flip = bool(rp.mods & 16)
    presses = _presses(rp, 0)
    ptimes = [p["t"] for p in presses]
    used = [False] * len(presses)
    last_used = -1
    hits, misses, counts = [], [], {"300": 0, "100": 0, "50": 0, "miss": 0}
    for idx, ho in enumerate(bm.hit_objects):
        if ho.kind == "spinner":
            continue
        t, ox, oy = ho.time, ho.x, (384 - ho.y if flip else ho.y)
        lo, hi = bisect_left(ptimes, t - win["50"]), bisect_right(ptimes, t + win["50"])
        cands = [i for i in range(max(lo, last_used + 1), hi) if not used[i]]
        hit = None
        for i in cands:
            p = presses[i]
            if math.hypot(p["x"] - ox, p["y"] - oy) <= radius:
                hit = i
                break
        if hit is not None:
            p = presses[hit]
            used[hit] = True
            last_used = hit
            err = p["t"] - t
            j = "300" if abs(err) <= win["300"] else "100" if abs(err) <= win["100"] else "50"
            counts[j] += 1
            hits.append({"index": idx, "time": t, "error": err, "judgement": j, "x": ox, "y": oy,
                         "cursor": [round(p["x"], 1), round(p["y"], 1)], "kind": ho.kind})
            continue
        counts["miss"] += 1
        miss = {"index": idx, "time": t, "x": ox, "y": oy, "kind": ho.kind}
        if cands:  # pressed in time, cursor off the circle
            i = cands[0]
            used[i] = True
            last_used = i
            p = presses[i]
            d = math.hypot(p["x"] - ox, p["y"] - oy)
            miss.update(type="aim", detail=f"pressed {p['t'] - t:+.0f} ms, cursor {d - radius:.0f} px outside the circle",
                        offset=p["t"] - t, distance=round(d - radius, 1))
        else:
            near = [i for i in range(max(bisect_left(ptimes, t - 400), last_used + 1), bisect_right(ptimes, t + 2 * win["50"]))
                    if not used[i] and math.hypot(presses[i]["x"] - ox, presses[i]["y"] - oy) <= radius]
            on_circle = any(math.hypot(*(a - b for a, b in zip(rp.cursor_at(s), (ox, oy)))) <= radius
                            for s in range(int(t - win["50"]), int(t + win["50"]) + 1, 8))
            if near:
                i = min(near, key=lambda i: abs(presses[i]["t"] - t))
                used[i] = True
                last_used = max(last_used, i)
                off = presses[i]["t"] - t
                miss.update(type="tap", detail=f"press {'early' if off < 0 else 'late'} by {abs(off):.0f} ms (cursor was on the circle)",
                            offset=off)
            elif on_circle:
                miss.update(type="tap", detail="cursor on the circle but no press", offset=None)
            else:
                cx, cy = rp.cursor_at(t)
                miss.update(type="aim", detail=f"no press, cursor {math.hypot(cx - ox, cy - oy) - radius:.0f} px away",
                            offset=None, distance=round(math.hypot(cx - ox, cy - oy) - radius, 1))
        misses.append(miss)
    errs = [h["error"] for h in hits]
    return {"supported": True, "windows": {k: round(v, 2) for k, v in win.items()}, "radius": round(radius, 2),
            "od": round(od, 2), "cs": round(cs, 2), "counts": counts, "hits": hits, "misses": misses,
            "aim_misses": sum(1 for m in misses if m["type"] == "aim"),
            "tap_misses": sum(1 for m in misses if m["type"] == "tap"),
            "summary": _summary(errs, rate), "note": "osu!standard: circles and slider heads; slider breaks and spinners are not checked"}


def _analyze_mania(rp: Replay, bm: Beatmap, rate: float) -> dict:
    od = bm.od
    keys = max(1, int(round(bm.cs)))
    win = {"MAX": 16.0, "300": 64 - 3 * od, "200": 97 - 3 * od, "100": 127 - 3 * od, "50": 151 - 3 * od}
    miss_w = 188 - 3 * od
    if rp.mods & 16:
        win = {k: v / 1.4 for k, v in win.items()}
        miss_w /= 1.4
    elif rp.mods & 2:
        win = {k: v * 1.4 for k, v in win.items()}
        miss_w *= 1.4
    presses = _presses(rp, 3, keys)
    by_col: dict[int, list[dict]] = {}
    for p in presses:
        by_col.setdefault(p["key"], []).append(p)
    ptr = {c: 0 for c in by_col}
    hits, misses = [], []
    counts = {k: 0 for k in MANIA_WINDOWS} | {"miss": 0}
    for idx, ho in enumerate(bm.hit_objects):
        col = min(keys - 1, int(ho.x * keys / 512))
        lst = by_col.get(col, [])
        i = ptr.get(col, 0)
        while i < len(lst) and lst[i]["t"] < ho.time - miss_w:
            i += 1
        if i < len(lst) and lst[i]["t"] <= ho.time + win["50"]:
            err = lst[i]["t"] - ho.time
            ptr[col] = i + 1
            if err < -win["50"]:
                counts["miss"] += 1
                misses.append({"index": idx, "time": ho.time, "column": col, "type": "tap",
                               "detail": f"press early by {-err:.0f} ms", "offset": err})
                continue
            j = next(k for k in MANIA_WINDOWS if abs(err) <= win[k])
            counts[j] += 1
            hits.append({"index": idx, "time": ho.time, "error": err, "judgement": j, "column": col, "kind": ho.kind})
        else:
            ptr[col] = i
            counts["miss"] += 1
            misses.append({"index": idx, "time": ho.time, "column": col, "type": "tap", "detail": "no press", "offset": None})
    errs = [h["error"] for h in hits]
    return {"supported": True, "best_effort": True, "windows": {k: round(v, 2) for k, v in win.items()},
            "keys": keys, "counts": counts, "hits": hits, "misses": misses, "aim_misses": 0,
            "tap_misses": len(misses), "summary": _summary(errs, rate),
            "note": "osu!mania (best effort): note heads only, hold releases not checked"}


def _analyze_taiko(rp: Replay, bm: Beatmap, rate: float) -> dict:
    od = bm.od
    great = 50 - 3 * od
    good = 120 - 8 * od if od <= 5 else 110 - 6 * od
    presses = []
    prev = 0
    for f in rp.frames:
        cur = f.keys & 15
        if cur & ~prev:
            presses.append(f.t)
        prev = cur
    hits, misses, j = [], [], 0
    counts = {"300": 0, "100": 0, "miss": 0}
    for idx, ho in enumerate(bm.hit_objects):
        if ho.kind != "circle":
            continue
        while j < len(presses) and presses[j] < ho.time - good:
            j += 1
        if j < len(presses) and presses[j] <= ho.time + good:
            err = presses[j] - ho.time
            j += 1
            k = "300" if abs(err) <= great else "100"
            counts[k] += 1
            hits.append({"index": idx, "time": ho.time, "error": err, "judgement": k, "kind": "circle"})
        else:
            counts["miss"] += 1
            misses.append({"index": idx, "time": ho.time, "type": "tap", "detail": "no press in the window", "offset": None})
    errs = [h["error"] for h in hits]
    return {"supported": True, "best_effort": True, "windows": {"300": round(great, 2), "100": round(good, 2)},
            "counts": counts, "hits": hits, "misses": misses, "aim_misses": 0, "tap_misses": len(misses),
            "summary": _summary(errs, rate),
            "note": "osu!taiko (best effort): drum colour (don/kat) is not checked, drumrolls and swells skipped"}


# ------------------------------------------------------------------ cursor
def cursor_track(rp: Replay, step: int = 16) -> list[list[float]]:
    """Cursor sampled every `step` ms: [[t, x, y], ...] (for the timeline scrubber)."""
    if not rp.frames or rp.mode == 3:
        return []
    out = []
    end = rp.frames[-1].t
    t = max(0, rp.frames[0].t)
    while t <= end:
        x, y = rp.cursor_at(t)
        out.append([t, round(x, 1), round(y, 1)])
        t += step
    return out


def heatmap_grid(rp: Replay, cols: int = 64, rows: int = 48) -> list[list[int]]:
    grid = [[0] * cols for _ in range(rows)]
    if rp.mode == 3:
        return grid
    for f in rp.frames:
        if f.t < 0:
            continue
        cx = int(f.x / 512 * cols)
        cy = int(f.y / 384 * rows)
        if 0 <= cx < cols and 0 <= cy < rows:
            grid[cy][cx] += 1
    return grid


def heatmap_svg(rp: Replay, bm: Beatmap | None = None, cols: int = 64, rows: int = 48, title: str | None = None) -> str:
    grid = heatmap_grid(rp, cols, rows)
    peak = max((max(r) for r in grid), default=0) or 1
    cw, ch = 512 / cols, 384 / rows
    pad = 32
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad} {-pad} {512 + 2 * pad} {384 + 2 * pad}" '
           f'class="heatmap" role="img" aria-label="Cursor heatmap">',
           f'<rect x="{-pad}" y="{-pad}" width="{512 + 2 * pad}" height="{384 + 2 * pad}" fill="#0f0f10"/>',
           '<rect x="0" y="0" width="512" height="384" fill="none" stroke="rgba(237,237,237,.14)" stroke-dasharray="4 4"/>']
    if title:
        out.append(f'<text x="0" y="-12" fill="#a1a1a6" font-family="ui-monospace,Menlo,monospace" font-size="12">{html.escape(title)}</text>')
    if bm is not None and rp.mode in (0, 2):
        _od, cs = _mod_diff(bm, rp.mods)
        r = 54.4 - 4.48 * cs
        flip = bool(rp.mods & 16)
        for ho in bm.hit_objects:
            if ho.kind in ("circle", "slider"):
                y = 384 - ho.y if flip else ho.y
                out.append(f'<circle cx="{ho.x}" cy="{y}" r="{r:.1f}" fill="none" stroke="rgba(237,237,237,.10)"/>')
    for y, row in enumerate(grid):
        for x, n in enumerate(row):
            if n:
                a = math.log1p(n) / math.log1p(peak)
                out.append(f'<rect x="{x * cw:.1f}" y="{y * ch:.1f}" width="{cw:.1f}" height="{ch:.1f}" '
                           f'fill="#ff66aa" fill-opacity="{0.08 + 0.92 * a:.2f}"/>')
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------------ comparison
def compare(a: Replay, b: Replay, bm: Beatmap) -> dict:
    ra, rb = analyze(a, bm), analyze(b, bm)
    out = {"a": _brief(ra), "b": _brief(rb), "same_map": a.beatmap_md5 == b.beatmap_md5}
    lim = max((ra.get("windows") or {"50": 100}).values())
    ea, eb = [h["error"] for h in ra["hits"]], [h["error"] for h in rb["hits"]]
    out["histogram"] = [{"from": x["from"], "to": x["to"], "a": x["count"], "b": y["count"]}
                        for x, y in zip(histogram(ea, lim), histogram(eb, lim))]
    if a.mode in (0, 2) and b.mode == a.mode and a.frames and b.frames:
        start = max(a.frames[0].t, b.frames[0].t, 0)
        end = min(a.frames[-1].t, b.frames[-1].t)
        series = []
        t = start
        while t <= end:
            (xa, ya), (xb, yb) = a.cursor_at(t), b.cursor_at(t)
            series.append([t, round(math.hypot(xa - xb, ya - yb), 1)])
            t += 50
        dists = [d for _, d in series]
        per_obj = []
        for ho in bm.hit_objects:
            if ho.kind == "spinner":
                continue
            (xa, ya), (xb, yb) = a.cursor_at(ho.time), b.cursor_at(ho.time)
            per_obj.append({"time": ho.time, "distance": round(math.hypot(xa - xb, ya - yb), 1)})
        out["cursor_diff"] = {"series": series, "per_object": per_obj,
                              "mean": round(mean(dists), 1) if dists else None,
                              "median": round(median(dists), 1) if dists else None,
                              "max": max(dists) if dists else None}
    ma, mb = {m["index"] for m in ra["misses"]}, {m["index"] for m in rb["misses"]}
    out["misses_only_a"] = sorted(ma - mb)
    out["misses_only_b"] = sorted(mb - ma)
    out["misses_both"] = sorted(ma & mb)
    return out


def _brief(r: dict) -> dict:
    return {"player": r["player"], "mods": r["mods"], "summary": r["summary"], "counts": r.get("counts"),
            "aim_misses": r.get("aim_misses"), "tap_misses": r.get("tap_misses"), "windows": r.get("windows")}


def compare_svg(cmp: dict, width: int = 720) -> str:
    """Mirrored error histogram (A up, B down) plus cursor distance over time."""
    hist = cmp["histogram"]
    h1, h2 = 220, 160
    peak = max([max(b["a"], b["b"]) for b in hist] + [1])
    bw = (width - 48) / max(1, len(hist))
    mid = 16 + (h1 - 32) / 2
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {h1 + h2 + 24}" font-family="ui-monospace,Menlo,monospace" font-size="11">',
         f'<rect width="{width}" height="{h1 + h2 + 24}" fill="#141415"/>',
         f'<line x1="40" x2="{width - 8}" y1="{mid}" y2="{mid}" stroke="rgba(237,237,237,.14)"/>']
    for i, b in enumerate(hist):
        x = 40 + i * bw
        ha = (h1 - 32) / 2 * b["a"] / peak
        hb = (h1 - 32) / 2 * b["b"] / peak
        s.append(f'<rect x="{x + 1:.1f}" y="{mid - ha:.1f}" width="{bw - 2:.1f}" height="{ha:.1f}" fill="#ff66aa"/>')
        s.append(f'<rect x="{x + 1:.1f}" y="{mid:.1f}" width="{bw - 2:.1f}" height="{hb:.1f}" fill="#85858b"/>')
    s.append(f'<text x="40" y="12" fill="#a1a1a6">A {html.escape(str(cmp["a"].get("label") or cmp["a"]["player"]))} · UR {cmp["a"]["summary"]["unstable_rate"]}</text>')
    s.append(f'<text x="40" y="{h1 - 4}" fill="#a1a1a6">B {html.escape(str(cmp["b"].get("label") or cmp["b"]["player"]))} · UR {cmp["b"]["summary"]["unstable_rate"]}</text>')
    s.append(f'<text x="{width - 8}" y="{mid - 4}" fill="#85858b" text-anchor="end">hit error, ms (early left, late right)</text>')
    cd = cmp.get("cursor_diff")
    if cd and cd["series"]:
        top = h1 + 16
        mx = max(d for _, d in cd["series"]) or 1
        t0, t1 = cd["series"][0][0], cd["series"][-1][0] or 1
        pts = " ".join(f"{40 + (width - 48) * (t - t0) / max(1, t1 - t0):.1f},{top + h2 - 16 - (h2 - 24) * d / mx:.1f}"
                       for t, d in cd["series"])
        s.append(f'<line x1="40" x2="{width - 8}" y1="{top + h2 - 16}" y2="{top + h2 - 16}" stroke="rgba(237,237,237,.08)"/>')
        s.append(f'<polyline points="{pts}" fill="none" stroke="#ededed" stroke-width="1.5"/>')
        s.append(f'<text x="40" y="{top}" fill="#a1a1a6">cursor distance A to B, px · mean {cd["mean"]} · max {cd["max"]:.0f}</text>')
    s.append("</svg>")
    return "".join(s)
