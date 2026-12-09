"""Training for the small models in ml.py, from a database filled by `osutk import-dump` (data.ppy.sh dumps).

Needs numpy (`pip install "osu-toolkit[ml]"`). Everything is seeded, so the same data gives the same model.
Splits are by beatmap set (maps) or by player (scores), so no test example leaks into training.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from pathlib import Path

from . import legacydb, ml

try:
    import numpy as np
except ImportError:  # pragma: no cover - checked by need_numpy()
    np = None

RANKED = (1, 2, 3, 4)  # ranked, approved, qualified, loved


def need_numpy():
    if np is None:
        raise RuntimeError("training needs numpy: pip install \"osu-toolkit[ml]\"")


def _g(v, n=5):
    return float(f"{float(v):.{n}g}")


def _gl(a, n=5):
    return [_gl(x, n) for x in a] if hasattr(a, "__len__") and not isinstance(a, (str, bytes)) else _g(a, n)


def _test_split(keys, pct=20):
    k = np.asarray(keys, dtype=np.uint64)
    return ((k * np.uint64(2654435761)) % np.uint64(2 ** 32)) % np.uint64(100) < np.uint64(pct)


# ---------------------------------------------------------------- metrics
def mae(y, p):
    return float(np.mean(np.abs(np.asarray(y) - np.asarray(p))))


def r2(y, p):
    y, p = np.asarray(y), np.asarray(p)
    ss = float(np.sum((y - y.mean()) ** 2))
    return 1 - float(np.sum((y - p) ** 2)) / ss if ss else 0.0


def auc(y, s):
    y, s = np.asarray(y).astype(bool), np.asarray(s)
    _, inv, cnt = np.unique(s, return_inverse=True, return_counts=True)
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    sums = np.bincount(inv, weights=ranks)
    ranks = (sums / cnt)[inv]  # average ranks for ties
    npos, nneg = int(y.sum()), int((~y).sum())
    if not npos or not nneg:
        return 0.5
    return float((ranks[y].sum() - npos * (npos + 1) / 2) / (npos * nneg))


def logloss(y, p):
    p = np.clip(np.asarray(p), 1e-6, 1 - 1e-6)
    y = np.asarray(y)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


# ---------------------------------------------------------------- learners
def _stats(X):
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std < 1e-9] = 1.0
    return mean, std


def fit_ridge(X, y, alpha=1.0) -> dict:
    mean, std = _stats(X)
    Z = (X - mean) / std
    A = Z.T @ Z + alpha * np.eye(Z.shape[1])
    w = np.linalg.solve(A, Z.T @ (y - y.mean()))
    return {"w": _gl(w), "b": _g(y.mean()), "mean": _gl(mean), "std": _gl(std)}


def ridge_np(lin, X):
    return ((X - np.array(lin["mean"])) / np.array(lin["std"])) @ np.array(lin["w"]) + lin["b"]


def fit_logistic(X, y, l2=1e-3, iters=600, lr=0.5) -> dict:
    mean, std = _stats(X)
    Z = (X - mean) / std
    w = np.zeros(Z.shape[1])
    b = math.log(max(1e-6, y.mean()) / max(1e-6, 1 - y.mean()))
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        g = p - y
        w -= lr * (Z.T @ g / len(y) + l2 * w)
        b -= lr * g.mean()
    return {"w": _gl(w), "b": _g(b), "mean": _gl(mean), "std": _gl(std)}


def fit_mlp(X, y, hidden=32, epochs=30, lr=3e-3, batch=1024, seed=0, l2=1e-6, min_steps=3000) -> dict:
    """One hidden tanh layer, Adam, MSE on standardized targets. Small on purpose (a few KB of JSON).
    Small datasets get more epochs so every model sees at least `min_steps` updates."""
    rng = np.random.default_rng(seed)
    batch = min(batch, max(32, len(y) // 8))
    epochs = max(epochs, math.ceil(min_steps / math.ceil(len(y) / batch)))
    mean, std = _stats(X)
    Z = (X - mean) / std
    ym, ys = float(y.mean()), float(y.std() or 1.0)
    t = (y - ym) / ys
    d = Z.shape[1]
    W1 = rng.normal(0, 1 / math.sqrt(d), (hidden, d))
    b1 = np.zeros(hidden)
    W2 = rng.normal(0, 1 / math.sqrt(hidden), (1, hidden))
    b2 = np.zeros(1)
    params = [W1, b1, W2, b2]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    step = 0
    n = len(t)
    for ep in range(epochs):
        order = rng.permutation(n)
        cur_lr = lr * (0.5 * (1 + math.cos(math.pi * ep / epochs)))  # cosine decay
        for i in range(0, n, batch):
            idx = order[i:i + batch]
            xb, tb = Z[idx], t[idx]
            h = np.tanh(xb @ W1.T + b1)
            out = (h @ W2.T + b2)[:, 0]
            g = 2 * (out - tb) / len(idx)
            gW2 = g[None, :] @ h + l2 * W2
            gb2 = np.array([g.sum()])
            gh = g[:, None] * W2 * (1 - h ** 2)
            gW1 = gh.T @ xb + l2 * W1
            gb1 = gh.sum(axis=0)
            step += 1
            for j, (p, gr) in enumerate(zip(params, (gW1, gb1, gW2, gb2))):
                m[j] = 0.9 * m[j] + 0.1 * gr
                v[j] = 0.999 * v[j] + 0.001 * gr * gr
                p -= cur_lr * (m[j] / (1 - 0.9 ** step)) / (np.sqrt(v[j] / (1 - 0.999 ** step)) + 1e-8)
    return {"mean": _gl(mean), "std": _gl(std), "y_mean": _g(ym), "y_std": _g(ys),
            "layers": [[_gl(W1), _gl(b1)], [_gl(W2), _gl(b2)]]}


def mlp_np(net, X):
    h = (X - np.array(net["mean"])) / np.array(net["std"])
    for i, (W, b) in enumerate(net["layers"]):
        h = h @ np.array(W).T + np.array(b)
        if i < len(net["layers"]) - 1:
            h = np.tanh(h)
    return h[:, 0] * net["y_std"] + net["y_mean"]


def kmeans(Z, k=6, seed=0, iters=60, n_init=4):
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(n_init):
        c = [Z[rng.integers(len(Z))]]
        for _ in range(1, k):  # k-means++
            d = np.min(((Z[:, None, :] - np.array(c)[None]) ** 2).sum(-1), axis=1)
            c.append(Z[rng.choice(len(Z), p=d / d.sum())])
        c = np.array(c)
        for _ in range(iters):
            lab = np.argmin(((Z[:, None, :] - c[None]) ** 2).sum(-1), axis=1)
            new = np.array([Z[lab == j].mean(0) if (lab == j).any() else c[j] for j in range(k)])
            if np.allclose(new, c):
                break
            c = new
        inertia = float(((Z - c[lab]) ** 2).sum())
        if best is None or inertia < best[0]:
            best = (inertia, c, lab)
    return best


def silhouette(Z, lab, sample=1500, seed=0):
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(Z), min(sample, len(Z)), replace=False)
    Zs, ls = Z[idx], lab[idx]
    D = np.sqrt(((Zs[:, None] - Zs[None]) ** 2).sum(-1))
    s = []
    for i in range(len(Zs)):
        same = ls == ls[i]
        same[i] = False
        if not same.any():
            continue
        a = D[i, same].mean()
        b = min(D[i, ls == j].mean() for j in set(ls.tolist()) if j != ls[i])
        s.append((b - a) / max(a, b))
    return float(np.mean(s)) if s else 0.0


# ---------------------------------------------------------------- data
MAP_SQL = """SELECT beatmap_id, beatmapset_id, stars, bpm, length, drain, ar, od, cs, hp, circles, sliders, spinners,
  playcount, mode FROM beatmaps WHERE mode = ? AND stars > 0 AND bpm > 0 AND length > 0 AND status IN (1,2,3,4)"""
KEYS = ["beatmap_id", "beatmapset_id", "stars", "bpm", "length", "drain", "ar", "od", "cs", "hp", "circles", "sliders",
        "spinners", "playcount", "mode"]


def load_maps(conn, mode):
    return [dict(zip(KEYS, r)) for r in conn.execute(MAP_SQL, (mode,))]


def _diff_table(conn, mode):
    from .store import table_exists
    if not table_exists(conn, "raw_osu_beatmap_difficulty"):
        return {}
    return {(b, m): s for b, m, s in conn.execute(
        "SELECT beatmap_id, mods, diff_unified FROM raw_osu_beatmap_difficulty WHERE mode = ?", (mode,))}


def _diff_for(conn, mode, beatmap_ids):
    from .store import table_exists
    if not table_exists(conn, "raw_osu_beatmap_difficulty") or not beatmap_ids:
        return {}
    ids = list(beatmap_ids)
    out = {}
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        out.update({(b, m): s for b, m, s in conn.execute(
            f"SELECT beatmap_id, mods, diff_unified FROM raw_osu_beatmap_difficulty WHERE mode = ? AND beatmap_id IN "
            f"({','.join('?' * len(chunk))})", (mode, *chunk))})
    return out


def load_plays(conn, mode, min_scores=1, user_id=None):
    """Dump scores of one mode joined to their map, with stars for the score's mods when the dump has them."""
    rows = conn.execute("""SELECT s.user_id, s.beatmap_id, s.n300, s.n100, s.n50, s.geki, s.katu, s.miss, s.mods, s.date,
        s.pp, b.stars, b.bpm, b.length, b.drain, b.ar, b.od, b.cs, b.hp, b.circles, b.sliders, b.spinners, b.mode
        FROM scores s JOIN beatmaps b ON b.beatmap_id = s.beatmap_id WHERE s.mode = ? AND s.pp > 0"""
        + (" AND s.user_id = ?" if user_id is not None else ""), (mode,) + ((user_id,) if user_id is not None else ())).fetchall()
    diff = _diff_table(conn, mode) if user_id is None else _diff_for(conn, mode, {r[1] for r in rows})
    by_user = {}
    for r in rows:
        (uid, bid, n300, n100, n50, geki, katu, miss, mods, date, pp, stars, bpm, length, drain, ar, od, cs, hp,
         c, s, sp, bmode) = r
        mods = int(mods or 0)
        key = mods & ml.DIFF_MODS | (ml.DT if mods & ml.NC else 0)
        sm = diff.get((bid, key))
        if sm is None and bmode == mode:
            sm = ml.play_stars({"stars": stars, "mods": mods})
        if sm is None:  # a converted map without a per-mode star rating in this dump
            continue
        objects = (n300 + n100 + miss) if mode == 1 else (n300 + n100 + n50 + miss + (geki + katu if mode == 3 else 0))
        try:
            t = datetime.fromisoformat(str(date).replace("Z", "")).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
        by_user.setdefault(uid, []).append({
            "user_id": uid, "beatmap_id": bid, "pp": float(pp), "stars": stars, "stars_mod": float(sm), "mods": mods,
            "accuracy": legacydb.accuracy(mode, n300, n100, n50, geki, katu, miss), "miss": miss, "objects": objects,
            "bpm": bpm, "length": length, "drain": drain, "ar": ar, "od": od, "cs": cs, "hp": hp, "circles": c,
            "sliders": s, "spinners": sp, "t": t, "native": bmode == mode})
    return {u: sorted(v, key=lambda p: p["t"]) for u, v in by_user.items() if len(v) >= min_scores}


# ---------------------------------------------------------------- trainers
def train_stars(conn, mode, seed=0, epochs=30, log=print):
    maps = load_maps(conn, mode)
    if len(maps) < 200:
        raise LookupError(f"only {len(maps)} {ml.MODE_NAMES[mode]} maps in the database; import a dump first")
    X = np.array([ml.map_features(m) for m in maps])
    y = np.minimum(np.array([m["stars"] for m in maps]), 12.0)
    test = _test_split([m["beatmapset_id"] for m in maps])
    # Where the dump has real star ratings with mods (per-mode difficulty table), train on those rows too,
    # so the model learns what HR/DT/HT/EZ do from data instead of only from the attribute changes.
    diff = _diff_table(conn, mode)
    aug_X, aug_y = [], []
    if diff:
        for m, t in zip(maps, test):
            if t:
                continue
            for bit in (ml.HR, ml.DT, ml.HT, ml.EZ):
                v = diff.get((m["beatmap_id"], bit))
                if v:
                    aug_X.append(ml.map_features(m, bit))
                    aug_y.append(min(12.0, v))
    Xtr, ytr = X[~test], y[~test]
    if aug_X:
        Xtr, ytr = np.vstack([Xtr, np.array(aug_X)]), np.concatenate([ytr, np.array(aug_y)])
    net = fit_mlp(Xtr, ytr, epochs=epochs, seed=seed)
    lin = fit_ridge(Xtr, ytr)
    p, pl = mlp_np(net, X[test]), ridge_np(lin, X[test])
    metrics = {"maps_train": int((~test).sum()), "maps_test": int(test.sum()), "mae": round(mae(y[test], p), 4),
               "r2": round(r2(y[test], p), 4), "ridge_mae": round(mae(y[test], pl), 4), "ridge_r2": round(r2(y[test], pl), 4),
               "mean_baseline_mae": round(mae(y[test], np.full(test.sum(), y[~test].mean())), 4),
               "trained_on_mod_ratings": len(aug_X)}
    model = {"kind": "stars", "mode": mode, "features": ml.STAR_FEATURES, **net, "metrics": metrics}
    mods_check = _mods_check(conn, mode, maps, test, net)
    if mods_check:
        model["metrics"]["mods_check"] = mods_check
    log(f"stars {ml.MODE_NAMES[mode]}: MAE {metrics['mae']} R2 {metrics['r2']} (ridge MAE {metrics['ridge_mae']}, "
        f"guessing the mean {metrics['mean_baseline_mae']}) on {metrics['maps_test']} held-out maps"
        + "".join(f"; {k} MAE {v['mae']} (nomod stars as-is {v['nomod_as_is_mae']})" for k, v in (mods_check or {}).items()))
    return model


def _mods_check(conn, mode, maps, test, net):
    """Where the dump has real star ratings with mods, check the HR/DT estimate (nomod stars x model's mod ratio)."""
    diff = _diff_table(conn, mode)
    if not diff:
        return None
    out = {}
    for name, bit in (("DT", ml.DT), ("HR", ml.HR), ("HT", ml.HT)):
        rows = [(m, diff[(m["beatmap_id"], 0)], diff[(m["beatmap_id"], bit)]) for m, t in zip(maps, test)
                if t and (m["beatmap_id"], bit) in diff and (m["beatmap_id"], 0) in diff and diff[(m["beatmap_id"], 0)] > 0.3]
        if len(rows) < 50:
            continue
        X0 = np.array([ml.map_features(m) for m, _, _ in rows])
        Xm = np.array([ml.map_features(m, bit) for m, _, _ in rows])
        ratio = mlp_np(net, Xm) / np.maximum(0.05, mlp_np(net, X0))
        base = np.array([b for _, b, _ in rows])
        true = np.array([t for _, _, t in rows])
        out[name] = {"maps": len(rows), "mae": round(mae(true, base * ratio), 4), "direct_mae": round(mae(true, mlp_np(net, Xm)), 4),
                     "nomod_as_is_mae": round(mae(true, base), 4), "r2": round(r2(true, base * ratio), 4)}
    return out or None


def train_pp(conn, mode, plays=None, seed=0, epochs=25, log=print, cap=250_000):
    plays = plays if plays is not None else load_plays(conn, mode)
    rows = [p for ps in plays.values() for p in ps if p["objects"] > 0]
    if len(rows) < 500:
        raise LookupError(f"only {len(rows)} {ml.MODE_NAMES[mode]} scores with pp; import a scores dump first")
    users = np.array([p["user_id"] for p in rows])
    if len(rows) > cap:
        idx = np.sort(np.random.default_rng(seed).choice(len(rows), cap, replace=False))
        rows, users = [rows[i] for i in idx], users[idx]
    X = np.array([ml.pp_features(p["stars_mod"], p["accuracy"], p["miss"], p["objects"], p["mods"]) for p in rows])
    y = np.log1p(np.array([p["pp"] for p in rows]))
    test = _test_split(users)
    net = fit_mlp(X[~test], y[~test], epochs=epochs, seed=seed)
    pt, yt = np.expm1(mlp_np(net, X[test])), np.expm1(y[test])
    rel = np.abs(pt - yt) / np.maximum(1, yt)
    metrics = {"scores_train": int((~test).sum()), "scores_test": int(test.sum()), "mae_pp": round(mae(yt, pt), 3),
               "median_abs_pct_error": round(float(np.median(rel)) * 100, 2), "r2_log": round(r2(y[test], mlp_np(net, X[test])), 4)}
    log(f"pp {ml.MODE_NAMES[mode]}: MAE {metrics['mae_pp']} pp, median error {metrics['median_abs_pct_error']}% "
        f"on {metrics['scores_test']} held-out scores")
    return {"kind": "pp", "mode": mode, "features": ml.PP_FEATURES, **net, "target": "log1p(pp)", "metrics": metrics}


def train_embedding(conn, mode, plays=None, dims=6, seed=0, log=print):
    maps = load_maps(conn, mode)
    if len(maps) < 200:
        raise LookupError(f"only {len(maps)} maps for {ml.MODE_NAMES[mode]}")
    X = np.array([ml.embed_input(m) for m in maps])
    mean, std = _stats(X)
    Z = (X - mean) / std
    rng = np.random.default_rng(seed)
    S = Z[rng.choice(len(Z), min(40000, len(Z)), replace=False)]
    _, sv, Vt = np.linalg.svd(S - S.mean(0), full_matrices=False)
    Vt = Vt * np.sign(Vt[:, :1] + 1e-12)  # deterministic sign
    ev = (sv ** 2) / (sv ** 2).sum()
    model = {"kind": "embedding", "mode": mode, "features": ml.EMBED_FEATURES, "mean": _gl(mean), "std": _gl(std),
             "components": _gl(Vt[:dims]), "pop_weight": 0.0,
             "metrics": {"maps": len(maps), "dims": dims, "explained_variance": round(float(ev[:dims].sum()), 4)}}
    if plays:
        ev_ = eval_recommender(maps, model, plays, seed=seed)
        if ev_:
            model["pop_weight"] = ev_.pop("pop_weight")
            model["metrics"]["recommender"] = ev_
    r = model["metrics"].get("recommender")
    log(f"embedding {ml.MODE_NAMES[mode]}: {dims} dims keep {model['metrics']['explained_variance']:.0%} of the variance"
        + (f"; held-out hit rate@{r['k']}: {r['blend']:.1%} (embedding only {r['embedding_only']:.1%}, stars only "
           f"{r['stars_only']:.1%}, popularity {r['popularity']:.1%}, random {r['random']:.1%})" if r else ""))
    return model


def eval_recommender(maps, model, plays, k=50, seed=0, users_per_split=400):
    """Leave one top play out per player; rank same-star-band maps by similarity to the rest; is it in the top k?"""
    bid = np.array([m["beatmap_id"] for m in maps])
    pos = {b: i for i, b in enumerate(bid.tolist())}
    E = ((np.array([ml.embed_input(m) for m in maps]) - np.array(model["mean"])) / np.array(model["std"])) @ np.array(model["components"]).T
    En = E / np.maximum(1e-9, np.linalg.norm(E, axis=1, keepdims=True))
    stars = np.array([m["stars"] for m in maps])
    pop = np.log1p(np.array([m["playcount"] or 0 for m in maps], dtype=float))
    cases = []
    for uid, ps in plays.items():
        idx = [pos[p["beatmap_id"]] for p in sorted(ps, key=lambda p: -p["pp"])[:50] if p["native"] and p["beatmap_id"] in pos]
        idx = list(dict.fromkeys(idx))
        if len(idx) >= 15:
            cases.append((uid, idx))
    if len(cases) < 40:
        return None
    test_mask = _test_split([u for u, _ in cases])

    def run(sel, weights):
        rng = np.random.default_rng(seed)
        hits = {w: 0 for w in weights}
        extra = {"stars_only": 0, "popularity": 0, "random": 0.0}
        n = 0
        for uid, idx in sel:
            h = idx[rng.integers(len(idx))]
            ctx = [i for i in idx if i != h]
            c = En[ctx].mean(0)
            ms = stars[ctx].mean()
            pool = np.where(np.abs(stars - ms) <= 0.6)[0]
            pool = pool[~np.isin(pool, ctx)]
            if h not in pool or len(pool) <= k:
                continue
            n += 1
            sim = En[pool] @ c
            pz = (pop[pool] - pop[pool].mean()) / (pop[pool].std() or 1)
            hp = int(np.where(pool == h)[0][0])
            for w in weights:
                s = sim + w * pz
                hits[w] += int((s > s[hp]).sum() < k)
            extra["stars_only"] += int((np.abs(stars[pool] - ms) < abs(stars[h] - ms)).sum() < k)
            extra["popularity"] += int((pz > pz[hp]).sum() < k)
            extra["random"] += k / len(pool)
        return n, hits, extra

    train = [c for c, t in zip(cases, test_mask) if not t][:users_per_split]
    test = [c for c, t in zip(cases, test_mask) if t][:users_per_split]
    weights = [0.0, 0.25, 0.5, 1.0, 2.0, 4.0]
    n, hits, _ = run(train, weights)
    if not n:
        return None
    w = max(weights, key=lambda x: (hits[x], -x))
    n, hits, extra = run(test, sorted({0.0, w}))
    if not n:
        return None
    return {"k": k, "test_players": n, "pop_weight": w, "blend": round(hits[w] / n, 4), "embedding_only": round(hits[0.0] / n, 4),
            "stars_only": round(extra["stars_only"] / n, 4), "popularity": round(extra["popularity"] / n, 4),
            "random": round(extra["random"] / n, 4)}


PROFILE_LABELS = [("dt", 1, "speed (DT)"), ("hr", 1, "precision (HR)"), ("hd", 1, "reading (HD)"), ("fl", 1, "Flashlight"),
                  ("acc", 1, "accuracy"), ("acc", -1, "loose accuracy"), ("log_length", 1, "long maps"),
                  ("stars", 1, "hard maps"), ("stars", -1, "easier maps"), ("bpm", 1, "high BPM"),
                  ("acc_spread", -1, "consistent"), ("acc_spread", 1, "streaky"), ("log_best_pp", 1, "high pp"),
                  ("log_best_pp", -1, "newer players")]


def _label(c, used):
    """Name a group by its two strongest traits; never reuse a name (order doesn't make a new name)."""
    names = ml.PROFILE_FEATURES
    cand = [lab for v, lab in sorted(((c[names.index(f)] * s, lab) for f, s, lab in PROFILE_LABELS), reverse=True) if v > 0.4]
    taken = {frozenset(u.split(" + ")) for u in used}
    for a in range(len(cand)):
        for b in range(a + 1, len(cand)):
            if frozenset((cand[a], cand[b])) not in taken:
                return f"{cand[a]} + {cand[b]}"
    for a in cand:
        if frozenset((a,)) not in taken:
            return a
    return "all-rounder" if frozenset(("all-rounder",)) not in taken else f"group {len(used) + 1}"


def train_profile(conn, mode, plays=None, k=6, seed=0, log=print):
    plays = plays if plays is not None else load_plays(conn, mode)
    feats = [f for f in (ml.profile_features(ps) for ps in plays.values() if len(ps) >= 20) if f]
    if len(feats) < 60:
        raise LookupError(f"only {len(feats)} players with 20+ scores; need a scores dump")
    F = np.array(feats)
    mean, std = _stats(F)
    Z = (F - mean) / std
    inertia, cent, lab = kmeans(Z, k, seed)
    sizes = np.bincount(lab, minlength=k)
    used = []
    for c in cent:
        used.append(_label(c, used))
    q = np.percentile(F, np.arange(0, 101, 5), axis=0).T
    metrics = {"players": len(F), "k": k, "silhouette": round(silhouette(Z, lab, seed=seed), 4),
               "sizes": sizes.tolist(), "inertia_per_player": round(inertia / len(F), 4)}
    log(f"profile {ml.MODE_NAMES[mode]}: {len(F)} players in {k} groups ({', '.join(used)}), silhouette {metrics['silhouette']}")
    return {"kind": "profile", "mode": mode, "features": ml.PROFILE_FEATURES, "mean": _gl(mean), "std": _gl(std),
            "centroids": _gl(cent), "labels": used, "sizes": sizes.tolist(), "quantiles": _gl(q), "metrics": metrics}


def nextpb_samples(plays, per_user=25, horizon=ml.HORIZON):
    X, yc, yr, users = [], [], [], []
    for uid, ps in plays.items():
        hist = [(p["t"], p["pp"]) for p in ps]
        n = len(hist)
        if n < 30:
            continue
        cut = sorted(set(np.linspace(10, n - 2, min(per_user, n - 11)).astype(int).tolist()))
        for i in cut:
            f = ml.nextpb_features(hist[:i + 1])
            if f is None:
                continue
            best = math.exp(f[0])
            fut = [p for _, p in hist[i + 1:]]
            nxt = next((p for p in fut if p > best), None)
            X.append(f)
            yc.append(float(any(p > best for p in fut[:horizon])))
            yr.append(math.log(nxt / best) if nxt else float("nan"))
            users.append(uid)
    return np.array(X), np.array(yc), np.array(yr), np.array(users)


def train_nextpb(conn, mode, plays=None, log=print):
    plays = plays if plays is not None else load_plays(conn, mode)
    X, yc, yr, users = nextpb_samples(plays)
    if len(X) < 200:
        raise LookupError(f"only {len(X)} history points; need players with 30+ scores")
    test = _test_split(users)
    clf = fit_logistic(X[~test], yc[~test])
    has = ~np.isnan(yr)
    reg = fit_ridge(X[~test & has], yr[~test & has], alpha=5.0)
    p = 1 / (1 + np.exp(-ridge_np(clf, X[test])))
    base = float(yc[~test].mean())
    rt = test & has
    ratio_true, ratio_pred = np.exp(yr[rt]), np.exp(np.maximum(0, ridge_np(reg, X[rt])))
    med = float(np.exp(np.median(yr[~test & has])))
    metrics = {"samples_train": int((~test).sum()), "samples_test": int(test.sum()), "players": int(len(set(users.tolist()))),
               "auc": round(auc(yc[test], p), 4), "logloss": round(logloss(yc[test], p), 4),
               "base_rate": round(base, 4), "base_rate_logloss": round(logloss(yc[test], np.full(test.sum(), base)), 4),
               "gain_mae_pct": round(mae(ratio_true, ratio_pred) * 100, 2),
               "gain_median_baseline_mae_pct": round(mae(ratio_true, np.full(rt.sum(), med)) * 100, 2)}
    log(f"next PB {ml.MODE_NAMES[mode]}: AUC {metrics['auc']} (0.5 = guessing), log loss {metrics['logloss']} vs "
        f"{metrics['base_rate_logloss']} for the base rate; size of the next PB off by {metrics['gain_mae_pct']}% "
        f"(median guess: {metrics['gain_median_baseline_mae_pct']}%)")
    return {"kind": "nextpb", "mode": mode, "features": ml.NEXTPB_FEATURES, "horizon": ml.HORIZON,
            "classifier": clf, "regressor": reg, "metrics": metrics}


def source_of(conn) -> str:
    try:
        paths = [r[0] for r in conn.execute("SELECT path FROM dump_files")]
    except Exception:
        paths = []
    names = sorted({Path(p).parent.name for p in paths})
    if any("fixture" in p.lower() or "ml_dump" in p for p in paths):
        return "generated fixtures (osutk make-fixtures), not real players"
    return ("data.ppy.sh " + ", ".join(names)) if names else "unknown"


def train_all(conn, out_dir, modes=(0, 1, 2, 3), source=None, seed=0, log=print, only=None) -> dict:
    need_numpy()
    out = Path(out_dir)
    src = source or source_of(conn)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    written, skipped = [], []
    t0 = time.time()
    for mode in modes:
        plays = None
        if conn.execute("SELECT 1 FROM scores WHERE mode = ? AND pp > 0 LIMIT 1", (mode,)).fetchone():
            plays = load_plays(conn, mode)
        jobs = [("stars", lambda: train_stars(conn, mode, seed=seed, log=log)),
                ("embed", lambda: train_embedding(conn, mode, plays, seed=seed, log=log))]
        if plays:
            jobs += [("pp", lambda: train_pp(conn, mode, plays, seed=seed, log=log)),
                     ("profile", lambda: train_profile(conn, mode, plays, seed=seed, log=log)),
                     ("nextpb", lambda: train_nextpb(conn, mode, plays, log=log))]
        for name, job in jobs:
            if only and name not in only:
                continue
            try:
                model = job()
            except LookupError as e:
                skipped.append({"model": f"{name}-m{mode}", "why": str(e)})
                continue
            model.update(source=src, trained_at=stamp, seed=seed)
            written.append(str(ml.save(model, out / f"{name}-m{mode}.json")))
    card_path = out / "card.json"
    card = ml._load(str(card_path), card_path.stat().st_mtime) if card_path.is_file() else {"models": {}}
    card = {**card, "models": dict(card.get("models", {}))}
    for p in written:
        m = ml._load(p, Path(p).stat().st_mtime)
        card["models"][Path(p).stem] = {"source": m["source"], "trained_at": m["trained_at"], "metrics": m["metrics"]}
    card["updated_at"] = stamp
    card["last_run"] = {"source": src, "seconds": round(time.time() - t0, 1), "skipped": skipped}
    ml.save(card, card_path)
    return {"written": written, "skipped": skipped, "card": card, "folder": str(out)}
