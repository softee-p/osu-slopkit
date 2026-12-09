"""Small local models trained on the public data.ppy.sh dumps (never the osu! API).

Inference here is pure Python so the toolkit works without numpy; training lives in ml_train.py (numpy).
Models are JSON files in osutk/models/ (shipped) or in a folder you train into (`osutk ml train`).
Every model records where its data came from (`source`), so a model trained on generated fixtures says so.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

MODEL_DIR = Path(__file__).parent / "models"
MODE_NAMES = {0: "osu!", 1: "osu!taiko", 2: "osu!catch", 3: "osu!mania"}

HD, HR, DT, HT, EZ, FL, NC = 8, 16, 64, 256, 2, 1024, 512
DIFF_MODS = EZ | HR | DT | HT  # mods that change star rating (NC implies DT)


# ---------------------------------------------------------------- model files
def model_dirs(extra=None) -> list[Path]:
    import os
    dirs = []
    for d in (extra, os.environ.get("OSUTK_MODELS")):
        if d:
            dirs.append(Path(d))
    return dirs + [MODEL_DIR]


@lru_cache(maxsize=64)
def _load(path: str, mtime: float) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load(name: str, extra_dir=None) -> dict | None:
    """Load a model by file stem, e.g. 'stars-m0'. User-trained models (OSUTK_MODELS or extra_dir) win."""
    for d in model_dirs(extra_dir):
        p = d / f"{name}.json"
        if p.is_file():
            m = _load(str(p), p.stat().st_mtime)
            return {**m, "_path": str(p)}
    return None


def require(name: str, extra_dir=None) -> dict:
    m = load(name, extra_dir)
    if m is None:
        raise LookupError(f"no model {name!r}; train one with `osutk ml train --db <dump db>`")
    return m


def save(model: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {k: v for k, v in model.items() if not k.startswith("_")}
    path.write_text(json.dumps(clean, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    return path


def list_models(extra_dir=None) -> list[dict]:
    seen, out = set(), []
    for d in model_dirs(extra_dir):
        for p in sorted(d.glob("*.json")) if d.is_dir() else []:
            if p.stem in seen or p.stem == "card":
                continue
            seen.add(p.stem)
            m = _load(str(p), p.stat().st_mtime)
            out.append({"name": p.stem, "kind": m.get("kind"), "mode": m.get("mode"), "source": m.get("source"),
                        "trained_at": m.get("trained_at"), "metrics": m.get("metrics", {}), "size": p.stat().st_size,
                        "path": str(p)})
    return out


# ---------------------------------------------------------------- maths (pure Python)
def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _matvec(W, x):  # W: rows = outputs
    return [_dot(row, x) for row in W]


def standardize(x, mean, std):
    return [(v - m) / s if s else 0.0 for v, m, s in zip(x, mean, std)]


def mlp_forward(net: dict, x: list[float]) -> float:
    h = standardize(x, net["mean"], net["std"])
    layers = net["layers"]
    for i, (W, b) in enumerate(layers):
        h = [v + bb for v, bb in zip(_matvec(W, h), b)]
        if i < len(layers) - 1:
            h = [math.tanh(v) for v in h]
    y = h[0] * net.get("y_std", 1.0) + net.get("y_mean", 0.0)
    return y


def linear_forward(lin: dict, x: list[float]) -> float:
    return _dot(lin["w"], standardize(x, lin["mean"], lin["std"])) + lin["b"]


def sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-max(-60.0, min(60.0, z))))


def percentile_of(v: float, q: list[float]) -> float:
    """q = values at 0,5,...,100 percent. Returns 0..100 by linear interpolation."""
    if v <= q[0]:
        return 0.0
    if v >= q[-1]:
        return 100.0
    step = 100 / (len(q) - 1)
    for i in range(1, len(q)):
        if v <= q[i]:
            lo, hi = q[i - 1], q[i]
            return (i - 1) * step + (step * (v - lo) / (hi - lo) if hi > lo else 0)
    return 100.0


# ---------------------------------------------------------------- features
def rate_of(mods: int) -> float:
    mods = int(mods or 0)
    return 1.5 if mods & (DT | NC) else 0.75 if mods & HT else 1.0


def _ar_ms(ar):
    return 1800 - 120 * ar if ar < 5 else 1200 - 150 * (ar - 5)


def _ms_ar(ms):
    return (1800 - ms) / 120 if ms > 1200 else 5 + (1200 - ms) / 150


def apply_mods(m: dict, mods: int = 0) -> dict:
    """Map attributes as the game sees them with mods: HR/EZ scale CS/AR/OD/HP, DT/HT change speed."""
    mods = int(mods or 0)
    cs, ar, od, hp = (float(m.get(k) or 0) for k in ("cs", "ar", "od", "hp"))
    body = int(m.get("mode") or 0) in (0, 2)  # HR/EZ change CS and AR only in osu! and osu!catch
    if mods & HR:
        od, hp = min(10, od * 1.4), min(10, hp * 1.4)
        if body:
            cs, ar = min(10, cs * 1.3), min(10, ar * 1.4)
    elif mods & EZ:
        od, hp = od * 0.5, hp * 0.5
        if body:
            cs, ar = cs * 0.5, ar * 0.5
    r = rate_of(mods)
    if r != 1.0:
        ar = _ms_ar(_ar_ms(ar) / r)
        od = (80 - (80 - 6 * od) / r) / 6
    length = float(m.get("length") or 0) / r
    drain = float(m.get("drain") or m.get("length") or 0) / r
    return {**m, "cs": cs, "ar": ar, "od": od, "hp": hp, "bpm": float(m.get("bpm") or 0) * r, "length": length,
            "drain": drain}


STAR_FEATURES = ["cs", "ar", "od", "hp", "log_bpm", "log_drain", "log_objects", "log_density", "slider_ratio",
                 "spinner_ratio", "bpm_x_density", "log_length"]


def map_features(m: dict, mods: int = 0) -> list[float]:
    a = apply_mods(m, mods)
    c, s, sp = (float(m.get(k) or 0) for k in ("circles", "sliders", "spinners"))
    objects = max(1.0, c + s + sp)
    drain = max(1.0, a["drain"])
    density = objects / drain
    bpm = max(1.0, a["bpm"])
    return [a["cs"], a["ar"], a["od"], a["hp"], math.log(bpm), math.log(drain), math.log(objects), math.log(density),
            s / objects, sp / objects, bpm * density / 100, math.log1p(max(0.0, a["length"]))]


EMBED_FEATURES = ["stars", "cs", "ar", "od", "hp", "log_bpm", "log_drain", "log_density", "slider_ratio", "log_objects"]


def embed_input(m: dict) -> list[float]:
    f = map_features(m)
    return [float(m.get("stars") or 0), f[0], f[1], f[2], f[3], f[4], f[5], f[7], f[8], f[6]]


# ---------------------------------------------------------------- star predictor
def predict_stars(m: dict, mods: int = 0, mode: int | None = None, extra_dir=None) -> float:
    mode = int(m.get("mode") or 0) if mode is None else mode
    net = require(f"stars-m{mode}", extra_dir)
    return max(0.0, mlp_forward(net, map_features(m, mods)))


def stars_with_mods(m: dict, mods: int, mode: int | None = None, extra_dir=None) -> float | None:
    """Known nomod stars scaled by the model's mod effect (keeps the model's error out of the nomod part)."""
    if not m.get("stars"):
        return None
    if not int(mods or 0) & (DIFF_MODS | NC):
        return float(m["stars"])
    base = predict_stars(m, 0, mode, extra_dir)
    with_mods = predict_stars(m, mods, mode, extra_dir)
    return float(m["stars"]) * (with_mods / base) if base > 0.05 else with_mods


# ---------------------------------------------------------------- pp predictor
PP_FEATURES = ["stars", "log_stars", "acc", "acc_pow", "miss_frac", "log_misses", "log_objects", "hd", "fl", "rate"]


def pp_features(stars: float, acc: float, misses: int, objects: int, mods: int) -> list[float]:
    objects = max(1, int(objects or 1))
    mods = int(mods or 0)
    return [stars, math.log(max(0.05, stars)), acc, acc ** 8, misses / objects, math.log1p(misses), math.log(objects),
            float(bool(mods & HD)), float(bool(mods & FL)), rate_of(mods)]


def predict_pp(stars, acc, misses, objects, mods=0, mode=1, extra_dir=None) -> float:
    net = require(f"pp-m{mode}", extra_dir)
    return max(0.0, math.expm1(mlp_forward(net, pp_features(stars, acc, misses, objects, mods))))


# ---------------------------------------------------------------- embeddings and recommendations
def embed(m: dict, model: dict) -> list[float]:
    z = standardize(embed_input(m), model["mean"], model["std"])
    return _matvec(model["components"], z)


def cosine(a, b) -> float:
    na, nb = math.sqrt(_dot(a, a)), math.sqrt(_dot(b, b))
    return _dot(a, b) / (na * nb) if na and nb else 0.0


def pattern_vector(p: dict | None) -> list[float] | None:
    """Optional pattern block for local maps that have a .osu file (from drills.find_patterns)."""
    if not p:
        return None
    return [p.get("stream_frac", 0.0) * 3, p.get("jump_frac", 0.0) * 3, min(3.0, p.get("spacing", 0.0) / 100)]


def rank_similar(target: dict, candidates: list[dict], model: dict, k: int = 10, pop_weight: float | None = None,
                 target_patterns=None, patterns=None) -> list[dict]:
    """Rank candidate maps by cosine similarity in embedding space, optionally nudged by popularity."""
    t = embed(target, model) if not isinstance(target, list) else target
    w = model.get("pop_weight", 0.0) if pop_weight is None else pop_weight
    tp = pattern_vector(target_patterns)
    out = []
    pops = [math.log1p(c.get("playcount") or 0) for c in candidates]
    mu = sum(pops) / len(pops) if pops else 0
    sd = math.sqrt(sum((p - mu) ** 2 for p in pops) / len(pops)) if pops else 1
    for c, pop in zip(candidates, pops):
        e = embed(c, model)
        s = cosine(t, e)
        if tp and patterns and c.get("md5") in patterns:
            pv = pattern_vector(patterns[c["md5"]])
            s = 0.75 * s + 0.25 * (1 - min(1.0, math.dist(tp, pv) / 3))
        s += w * ((pop - mu) / sd if sd else 0)
        out.append({**c, "similarity": round(s, 4)})
    out.sort(key=lambda r: -r["similarity"])
    return out[:k]


def centroid(vectors: list[list[float]]) -> list[float]:
    n = len(vectors)
    return [sum(v[i] for v in vectors) / n for i in range(len(vectors[0]))] if n else []


# ---------------------------------------------------------------- player skill profile
PROFILE_FEATURES = ["stars", "acc", "hd", "hr", "dt", "fl", "bpm", "log_length", "log_best_pp", "acc_spread"]
STAR_MOD_FACTOR = {DT: 1.38, HR: 1.08, HT: 0.78, EZ: 0.62}


def play_stars(p: dict) -> float:
    if p.get("stars_mod") is not None:
        return float(p["stars_mod"])
    s = float(p.get("stars") or 0)
    mods = int(p.get("mods") or 0)
    for bit, f in STAR_MOD_FACTOR.items():
        if mods & bit or (bit == DT and mods & NC):
            s *= f
    return s


def profile_features(plays: list[dict], top: int = 50) -> list[float] | None:
    """plays: dicts with pp, stars (or stars_mod), accuracy (0..1), mods, bpm, length. Uses the top plays by pp."""
    ps = sorted((p for p in plays if p.get("pp")), key=lambda p: -p["pp"])[:top]
    if len(ps) < 5:
        return None
    n = len(ps)
    acc = [float(p.get("accuracy") or 0) for p in ps]
    am = sum(acc) / n
    mods = [int(p.get("mods") or 0) for p in ps]
    frac = lambda bit: sum(1 for m in mods if m & bit or (bit == DT and m & NC)) / n  # noqa: E731
    bpm = [float(p.get("bpm") or 0) * rate_of(m) for p, m in zip(ps, mods)]
    ln = [math.log1p(float(p.get("length") or 0) / rate_of(m)) for p, m in zip(ps, mods)]
    return [sum(play_stars(p) for p in ps) / n, am, frac(HD), frac(HR), frac(DT), frac(FL), sum(bpm) / n, sum(ln) / n,
            math.log1p(ps[0]["pp"]), math.sqrt(sum((a - am) ** 2 for a in acc) / n)]


def skill_profile(plays: list[dict], mode: int = 0, extra_dir=None) -> dict:
    model = require(f"profile-m{mode}", extra_dir)
    f = profile_features(plays)
    if f is None:
        raise LookupError("need at least 5 plays with pp for a skill profile")
    z = standardize(f, model["mean"], model["std"])
    d = [math.dist(z, c) for c in model["centroids"]]
    best = min(range(len(d)), key=d.__getitem__)
    pct = {name: round(percentile_of(v, model["quantiles"][i]), 1) for i, (name, v) in enumerate(zip(PROFILE_FEATURES, f))}
    return {"mode": mode, "source": model.get("source"), "cluster": best, "label": model["labels"][best],
            "share": model["sizes"][best] / sum(model["sizes"]), "features": dict(zip(PROFILE_FEATURES, [round(v, 4) for v in f])),
            "percentiles": pct, "others": [{"cluster": i, "label": model["labels"][i], "distance": round(x, 3)}
                                           for i, x in sorted(enumerate(d), key=lambda t: t[1])]}


# ---------------------------------------------------------------- next personal best
NEXTPB_FEATURES = ["log_best", "top10_ratio", "recent_ratio", "recent_slope", "log_days_since_pb", "log_plays", "near_best"]
HORIZON = 20


def nextpb_features(history: list[tuple[float, float]]) -> list[float] | None:
    """history: (unix_time, pp) in time order. Features describe the state after the last play."""
    if len(history) < 10:
        return None
    pps = [p for _, p in history]
    best, best_t = 0.0, history[0][0]
    for t, p in history:
        if p > best:
            best, best_t = p, t
    if best <= 0:
        return None
    top10 = sorted(pps, reverse=True)[:10]
    recent = pps[-20:]
    n = len(recent)
    xm = (n - 1) / 2
    ym = sum(recent) / n
    sxx = sum((i - xm) ** 2 for i in range(n)) or 1
    slope = sum((i - xm) * (y - ym) for i, y in enumerate(recent)) / sxx
    days = max(0.0, (history[-1][0] - best_t) / 86400)
    return [math.log(best), sum(top10) / len(top10) / best, ym / best, slope * n / best, math.log1p(days),
            math.log(len(pps)), sum(1 for p in recent if p >= 0.9 * best) / n]


def predict_next_pb(history: list[tuple[float, float]], mode: int = 0, extra_dir=None) -> dict:
    model = require(f"nextpb-m{mode}", extra_dir)
    f = nextpb_features(history)
    if f is None:
        raise LookupError("need at least 10 plays with pp to predict a next personal best")
    best = math.exp(f[0])
    prob = sigmoid(linear_forward(model["classifier"], f))
    ratio = math.exp(max(0.0, linear_forward(model["regressor"], f)))
    return {"mode": mode, "source": model.get("source"), "best_pp": round(best, 2), "horizon": model.get("horizon", HORIZON),
            "probability": round(prob, 3), "expected_next_pb": round(best * ratio, 1), "expected_gain_pct": round((ratio - 1) * 100, 1),
            "features": dict(zip(NEXTPB_FEATURES, [round(v, 4) for v in f]))}
