"""Progress tracking: sessions, streaks, tilt, personal bests, a skill radar and goals.

All models are pure functions over a list of plays (dicts with at least played_at, beatmap_md5,
accuracy 0-1, miss, max_combo, map_max_combo, pp_estimate, pp_aim, pp_speed, length_s and
optionally ur). `gather(conn)` builds that list from your local scores.db plus your replays.
The heuristics are written out in README.md ("Progress: how the numbers are made").
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from statistics import mean, pstdev

SESSION_GAP_MIN = 30
TILT_WINDOW = 5
TILT_ACC_DROP = 2.5      # accuracy points (percent) below the session's opening plays
RETRY_COUNT = 4          # same map this many times ...
RETRY_MINUTES = 15       # ... within this many minutes ...
UR_RISE = 0.15           # replay UR this much above the session's first replays
RADAR_PP_REF = 400.0     # "100" on the aim/speed axes = a 400 pp aim (or speed) component
GOAL_KINDS = {
    "plays": "plays in the period",
    "avg_acc": "average accuracy (%) in the period",
    "fc": "full combos in the period",
    "pp_play": "a play worth at least this many pp in the period",
    "ur_below": "a replay with unstable rate at or below this in the period",
    "streak_days": "days in a row with at least one play",
}
PERIODS = ("session", "day", "week", "all")


def _dt(p) -> datetime:
    d = datetime.fromisoformat(p["played_at"])
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def local_tz():
    return datetime.now().astimezone().tzinfo


def tz_label(tz=None) -> str:
    now = datetime.now(tz or local_tz())
    off = now.strftime("%z")
    return f"{now.tzname()} (UTC{off[:3]}:{off[3:]})"


# ---------------------------------------------------------------- data
@lru_cache(maxsize=512)
def _replay_ur(path: str, mtime_ns: int, map_path: str, map_mtime: int):
    from . import analysis
    from .osufile import parse_osu
    from .replay import parse_osr
    try:
        res = analysis.analyze(parse_osr(Path(path).read_bytes()), parse_osu(Path(map_path).read_bytes()))
    except Exception:
        return None, None
    return res["summary"].get("unstable_rate"), res.get("aim_misses")


def gather(conn, player=None) -> list[dict]:
    """Every local play, oldest first. Scores from scores.db get pp from rosu-pp; replays add UR.
    Replays with no matching score (for example lazer exports) are added as plays too."""
    from . import legacydb, local
    plays = sorted(local.history(conn, player, 1_000_000), key=lambda h: h["played_at"] or "")
    lengths = {r[0]: r[1] for r in conn.execute("SELECT md5, length FROM local_maps")}
    by_rmd5 = {p["replay_md5"]: p for p in plays if p.get("replay_md5")}
    added = set()
    for r in local.list_replays(conn):
        if player and r["player"] != player:
            continue
        if r["replay_md5"] in added:  # the same replay can be in two folders (lazer files/ and exports/)
            continue
        ur = None
        mp = r.get("map_path")
        if mp and Path(mp).is_file() and Path(r["path"]).is_file():
            ur, _ = _replay_ur(r["path"], Path(r["path"]).stat().st_mtime_ns, mp, Path(mp).stat().st_mtime_ns)
        p = by_rmd5.get(r["replay_md5"])
        if p is not None:
            p["ur"] = ur
            p["replay_id"] = r["id"]
            continue
        added.add(r["replay_md5"])
        plays.append({"played_at": r["played_at"], "beatmap_md5": r["beatmap_md5"], "accuracy": r["accuracy"],
                      "miss": r["miss"], "max_combo": r["max_combo"], "map_max_combo": None, "mode": r["mode"],
                      "mods": r["mods"], "mods_str": r["mods_str"], "pp_estimate": None, "pp_aim": None, "pp_speed": None,
                      "artist": r.get("artist"), "title": r.get("title"), "version": r.get("version"),
                      "stars": r.get("stars"), "player": r["player"], "ur": ur, "replay_id": r["id"],
                      "source": "replay", "grade": None})
    for p in plays:
        p.setdefault("ur", None)
        p.setdefault("source", "scores.db")
        p["length_s"] = lengths.get(p.get("beatmap_md5"))
    plays = [p for p in plays if p.get("played_at")]
    plays.sort(key=lambda p: p["played_at"])
    return plays


# ---------------------------------------------------------------- sessions and streaks
def sessions(plays: list[dict], gap_min: int = SESSION_GAP_MIN) -> list[dict]:
    """A new session starts after a gap of more than `gap_min` minutes without a play."""
    out, cur = [], []
    for p in sorted(plays, key=_dt):
        if cur and (_dt(p) - _dt(cur[-1])) > timedelta(minutes=gap_min):
            out.append(cur)
            cur = []
        cur.append(p)
    if cur:
        out.append(cur)
    res = []
    for i, s in enumerate(out):
        accs = [p["accuracy"] for p in s if p.get("accuracy") is not None]
        urs = [p["ur"] for p in s if p.get("ur") is not None]
        res.append({"index": i, "start": s[0]["played_at"], "end": s[-1]["played_at"], "plays": len(s),
                    "minutes": round((_dt(s[-1]) - _dt(s[0])).total_seconds() / 60, 1),
                    "avg_accuracy": round(mean(accs), 4) if accs else None,
                    "fcs": sum(1 for p in s if _is_fc(p)), "misses": sum(p.get("miss") or 0 for p in s),
                    "best_pp": max((p["pp_estimate"] for p in s if p.get("pp_estimate")), default=None),
                    "avg_ur": round(mean(urs), 1) if urs else None, "tilt": tilt(s), "items": s})
    return res


def _is_fc(p) -> bool:
    if p.get("perfect"):
        return True
    mc = p.get("map_max_combo")
    return (p.get("miss") or 0) == 0 and bool(mc) and (p.get("max_combo") or 0) >= mc - 1


def streaks(plays: list[dict], today=None, tz=None) -> dict:
    """Days in a row with at least one play, counted in your local time zone."""
    tz = tz or local_tz()
    days = sorted({_dt(p).astimezone(tz).date() for p in plays})
    if not days:
        return {"current": 0, "longest": 0, "days_played": 0, "last_day": None, "longest_range": None}
    best, best_rng, run, run_start = 1, (days[0], days[0]), 1, days[0]
    for a, b in zip(days, days[1:]):
        if (b - a).days == 1:
            run += 1
        else:
            run, run_start = 1, b
        if run > best:
            best, best_rng = run, (run_start, b)
    today = today or datetime.now(tz).date()
    current = 0
    if (today - days[-1]).days <= 1:  # today or yesterday keeps the streak alive
        current, d = 1, days[-1]
        for prev in reversed(days[:-1]):
            if (d - prev).days == 1:
                current += 1
                d = prev
            else:
                break
    return {"current": current, "longest": best, "days_played": len(days), "last_day": days[-1].isoformat(),
            "longest_range": [best_rng[0].isoformat(), best_rng[1].isoformat()],
            "alive": (today - days[-1]).days <= 1}


# ---------------------------------------------------------------- tilt
def tilt(session: list[dict]) -> list[dict]:
    """Warning signs inside one session, each with a plain-words explanation."""
    s = sorted(session, key=_dt)
    out = []
    accs = [p["accuracy"] * 100 for p in s if p.get("accuracy") is not None]
    if len(accs) >= TILT_WINDOW + 3:
        base = mean(accs[:TILT_WINDOW])
        worst_i, worst = None, 0.0
        for i in range(TILT_WINDOW, len(accs) - TILT_WINDOW + 1):
            drop = base - mean(accs[i:i + TILT_WINDOW])
            if drop > worst:
                worst_i, worst = i, drop
        if worst >= TILT_ACC_DROP:
            at = [p for p in s if p.get("accuracy") is not None][worst_i]
            out.append({"kind": "acc_drop", "at": at["played_at"], "value": round(worst, 2),
                        "text": f"Your accuracy over {TILT_WINDOW} plays fell {worst:.1f} points below how you started "
                                f"this session ({base:.1f}%). That usually means tiredness or frustration; a short break helps."})
    by_map: dict[str, list[dict]] = {}
    for p in s:
        by_map.setdefault(p.get("beatmap_md5"), []).append(p)
    for md5, ps in by_map.items():
        for i in range(len(ps) - RETRY_COUNT + 1):
            win = ps[i:i + RETRY_COUNT]
            if (_dt(win[-1]) - _dt(win[0])) <= timedelta(minutes=RETRY_MINUTES):
                first = win[0].get("accuracy") or 0
                if all((q.get("accuracy") or 0) <= first + 0.002 for q in win[1:]):
                    j = i + RETRY_COUNT  # keep counting tries that follow quickly and still do not beat the first
                    while j < len(ps) and (ps[j].get("accuracy") or 0) <= first + 0.002 and \
                            _dt(ps[j]) - _dt(ps[j - 1]) <= timedelta(minutes=RETRY_MINUTES / 3):
                        j += 1
                    win = ps[i:j]
                    name = win[0].get("title") or md5[:8]
                    out.append({"kind": "retry_spike", "at": win[-1]["played_at"], "value": len(win), "beatmap_md5": md5,
                                "text": f"You retried {name} [{win[0].get('version') or '?'}] {len(win)} times in "
                                        f"{(_dt(win[-1]) - _dt(win[0])).total_seconds() / 60:.0f} minutes without beating "
                                        f"the first try. Switching to another map for a while often breaks the loop."})
                break
    urs = [(p, p["ur"]) for p in s if p.get("ur") is not None]
    if len(urs) >= 4:
        base = mean(u for _, u in urs[:2])
        late = mean(u for _, u in urs[-2:])
        if base and late >= base * (1 + UR_RISE):
            out.append({"kind": "ur_rise", "at": urs[-1][0]["played_at"], "value": round(late / base - 1, 3),
                        "text": f"Your hit timing got looser: unstable rate rose from about {base:.0f} to {late:.0f} "
                                f"({(late / base - 1) * 100:.0f}% higher). Your rhythm is slipping, not just your aim."})
    return out


# ---------------------------------------------------------------- personal bests
def pbs(plays: list[dict], since: str | None = None) -> dict:
    """New bests per map (by pp when known, else accuracy) and new overall top-pp plays, in time order.
    `since` (ISO time) limits the alerts to recent ones; the first play on a map is not an alert."""
    best_map: dict[str, dict] = {}
    best_pp = 0.0
    alerts = []
    for p in sorted(plays, key=_dt):
        md5 = p.get("beatmap_md5")
        val = p.get("pp_estimate")
        metric = "pp" if val is not None else "accuracy"
        val = val if val is not None else (p.get("accuracy") or 0) * 100
        prev = best_map.get(md5)
        recent = since is None or p["played_at"] >= since
        overall = bool(p.get("pp_estimate")) and best_pp and p["pp_estimate"] > best_pp and recent
        if prev is not None and prev["metric"] == metric and val > prev["value"] + 1e-9 and recent and not overall:
            alerts.append({"kind": "map_pb", "at": p["played_at"], "metric": metric, "value": round(val, 2),
                           "previous": round(prev["value"], 2), "title": p.get("title"), "version": p.get("version"),
                           "beatmap_md5": md5,
                           "text": f"New best on {p.get('title')} [{p.get('version')}]: {val:.2f} {'pp' if metric == 'pp' else '%'} "
                                   f"(was {prev['value']:.2f})."})
        if prev is None or val > prev["value"]:
            best_map[md5] = {"metric": metric, "value": val, "play": p}
        if p.get("pp_estimate"):
            if best_pp and p["pp_estimate"] > best_pp and recent:
                alerts.append({"kind": "pp_pb", "at": p["played_at"], "metric": "pp", "value": round(p["pp_estimate"], 2),
                               "previous": round(best_pp, 2), "title": p.get("title"), "version": p.get("version"),
                               "beatmap_md5": md5,
                               "text": f"Your highest pp play ever: {p['pp_estimate']:.2f} pp on {p.get('title')} "
                                       f"[{p.get('version')}] (old best {best_pp:.2f})."})
            best_pp = max(best_pp, p["pp_estimate"])
    alerts.reverse()
    per_map = sorted(({"beatmap_md5": k, "metric": v["metric"], "value": round(v["value"], 2),
                       "title": v["play"].get("title"), "version": v["play"].get("version"),
                       "played_at": v["play"]["played_at"]} for k, v in best_map.items()),
                     key=lambda r: (r["metric"] != "pp", -r["value"]))
    return {"alerts": alerts, "per_map": per_map, "best_pp": round(best_pp, 2) if best_pp else None}


# ---------------------------------------------------------------- radar
def _clamp(x):
    return max(0.0, min(100.0, x))


def _weighted_top(vals, n=20):
    vals = sorted((v for v in vals if v), reverse=True)[:n]
    if not vals:
        return None
    w = [0.95 ** i for i in range(len(vals))]
    return sum(v * k for v, k in zip(vals, w)) / sum(w)


def _log_axis(v):
    return None if v is None else _clamp(100 * math.log1p(v) / math.log1p(RADAR_PP_REF))


def radar(plays: list[dict]) -> dict:
    """Five 0-100 axes. Each axis lists what it was built from; axes without data are None."""
    std = [p for p in plays if (p.get("mode") or 0) == 0]
    axes, notes = {}, {}
    aim = _weighted_top(p.get("pp_aim") for p in std)
    speed = _weighted_top(p.get("pp_speed") for p in std)
    axes["aim"], axes["speed"] = _log_axis(aim), _log_axis(speed)
    notes["aim"] = f"weighted top-20 aim pp {aim:.1f} on a log scale (400 = 100)" if aim else "needs plays on maps with .osu files"
    notes["speed"] = f"weighted top-20 speed pp {speed:.1f} on a log scale (400 = 100)" if speed else "needs plays on maps with .osu files"
    accs = [p["accuracy"] * 100 for p in plays if p.get("accuracy") is not None]
    urs = [p["ur"] for p in plays if p.get("ur") is not None]
    acc_part = _clamp((mean(accs) - 80) * 5) if accs else None
    ur_part = _clamp((250 - mean(urs)) / 180 * 100) if urs else None
    parts = [x for x in (acc_part, ur_part) if x is not None]
    axes["accuracy"] = mean(parts) if parts else None
    notes["accuracy"] = (f"average accuracy {mean(accs):.2f}% (80% = 0, 100% = 100)" if accs else "no plays") + \
                        (f", averaged with replay unstable rate {mean(urs):.0f} (250 = 0, 70 = 100)" if urs else "")
    if len(plays) >= 5:
        clean = sum(1 for p in plays if (p.get("miss") or 0) <= 1) / len(plays)
        spread = pstdev(accs) if len(accs) > 1 else 0
        axes["consistency"] = _clamp(0.6 * clean * 100 + 0.4 * _clamp(100 - spread * 10))
        notes["consistency"] = f"{clean * 100:.0f}% of plays with 0-1 misses, accuracy spread ±{spread:.2f} points"
    else:
        axes["consistency"], notes["consistency"] = None, "needs at least 5 plays"
    timed = [p for p in std if p.get("length_s")]
    if timed:
        good = [p["length_s"] for p in timed if (p.get("accuracy") or 0) >= 0.94 and (p.get("miss") or 0) <= 2]
        longest = max(good, default=0)
        long_ = [p["accuracy"] for p in timed if p["length_s"] >= 120]
        short = [p["accuracy"] for p in timed if p["length_s"] < 120]
        ratio = (mean(long_) / mean(short)) if long_ and short else None
        part1 = _clamp(longest / 300 * 100)
        part2 = _clamp((ratio - 0.9) * 1000) if ratio else None
        axes["stamina"] = mean([x for x in (part1, part2) if x is not None])
        notes["stamina"] = f"longest clean map {longest:.0f}s (94%+, ≤2 misses; 300s = 100)" + \
                           (f", accuracy on 2min+ maps is {ratio * 100:.1f}% of short maps" if ratio else "")
    else:
        axes["stamina"], notes["stamina"] = None, "needs plays on maps with known length"
    return {"axes": {k: (round(v, 1) if v is not None else None) for k, v in axes.items()}, "notes": notes,
            "plays": len(plays), "replays_with_ur": len(urs)}


# ---------------------------------------------------------------- goals
def add_goal(conn, kind: str, target: float, period: str = "week", label: str | None = None) -> int:
    if kind not in GOAL_KINDS:
        raise ValueError(f"unknown goal kind {kind!r}; pick one of {', '.join(GOAL_KINDS)}")
    if period not in PERIODS:
        raise ValueError(f"unknown period {period!r}; pick one of {', '.join(PERIODS)}")
    target = float(target)
    if not math.isfinite(target) or target <= 0:
        raise ValueError("target must be a positive number")
    if kind == "avg_acc" and target > 100:
        raise ValueError("accuracy goal is a percentage, at most 100")
    cur = conn.execute("INSERT INTO goals(kind, target, period, label, created_at) VALUES(?,?,?,?,?)",
                       (kind, target, period, (label or "")[:120] or None,
                        datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()
    return cur.lastrowid


def remove_goal(conn, goal_id: int) -> bool:
    n = conn.execute("DELETE FROM goals WHERE id = ?", (int(goal_id),)).rowcount
    conn.commit()
    return n > 0


def list_goals(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM goals ORDER BY id")]


def _period_plays(plays, period, now, tz):
    if period == "all" or not plays:
        return plays
    if period == "session":
        ss = sessions(plays)
        last = ss[-1]
        # a session counts as current only if its last play is under the gap ago
        if now - _dt(last["items"][-1]) > timedelta(minutes=SESSION_GAP_MIN):
            return []
        return last["items"]
    local_now = now.astimezone(tz)
    start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        start -= timedelta(days=start.weekday())
    return [p for p in plays if _dt(p) >= start]


def goal_progress(goal: dict, plays: list[dict], now=None, tz=None) -> dict:
    tz = tz or local_tz()
    now = now or datetime.now(timezone.utc)
    ps = _period_plays(plays, goal["period"], now, tz)
    kind, target = goal["kind"], goal["target"]
    if kind == "plays":
        value = len(ps)
    elif kind == "avg_acc":
        a = [p["accuracy"] * 100 for p in ps if p.get("accuracy") is not None]
        value = round(mean(a), 2) if a else 0.0
    elif kind == "fc":
        value = sum(1 for p in ps if _is_fc(p))
    elif kind == "pp_play":
        value = round(max((p["pp_estimate"] for p in ps if p.get("pp_estimate")), default=0.0), 2)
    elif kind == "ur_below":
        u = [p["ur"] for p in ps if p.get("ur") is not None]
        value = round(min(u), 1) if u else None
    elif kind == "streak_days":
        value = streaks(plays, today=now.astimezone(tz).date(), tz=tz)["current"]
    else:
        raise ValueError(kind)
    if kind == "ur_below":
        done = value is not None and value <= target
        frac = 0.0 if value is None else min(1.0, target / value)
    else:
        done = value >= target
        frac = min(1.0, value / target) if target else 1.0
    return {**goal, "value": value, "done": done, "fraction": round(frac, 3), "plays_in_period": len(ps),
            "describe": GOAL_KINDS[kind]}


def dashboard(conn, player=None, now=None, tz=None, recent_days: int = 7) -> dict:
    tz = tz or local_tz()
    now = now or datetime.now(timezone.utc)
    plays = gather(conn, player)
    ss = sessions(plays)
    since = (now - timedelta(days=recent_days)).isoformat(timespec="seconds")
    pb = pbs(plays, since=since)
    slim = lambda p: {k: p.get(k) for k in ("played_at", "title", "version", "accuracy", "miss", "pp_estimate", "ur",
                                             "mods_str", "beatmap_md5", "source", "replay_id")}
    return {"plays": len(plays), "radar": radar(plays), "streaks": streaks(plays, today=now.astimezone(tz).date(), tz=tz),
            "sessions": [{**{k: v for k, v in s.items() if k != "items"}, "items": [slim(p) for p in s["items"]]}
                         for s in reversed(ss)],
            "pbs": {**pb, "alerts": pb["alerts"][:30]}, "goals": [goal_progress(g, plays, now, tz) for g in list_goals(conn)],
            "goal_kinds": GOAL_KINDS, "periods": list(PERIODS), "timezone": tz_label(tz),
            "thresholds": {"session_gap_min": SESSION_GAP_MIN, "tilt_window": TILT_WINDOW, "tilt_acc_drop": TILT_ACC_DROP,
                           "retry_count": RETRY_COUNT, "retry_minutes": RETRY_MINUTES, "ur_rise": UR_RISE}}
