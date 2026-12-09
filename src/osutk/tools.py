"""Glue for the practice tools shared by the CLI and the web UI: find a map, pick the output folder,
choose a section automatically, and make drills."""
from __future__ import annotations

from pathlib import Path

from . import analysis, drills, local, mapgen
from .osufile import parse_osu
from .replay import parse_osr
from .store import get_meta


def resolve_map(conn, key) -> dict:
    """key: path to a .osu file, a local beatmap md5, or a beatmap id."""
    k = str(key).strip()
    if k.lower().endswith(".osu") and Path(k).expanduser().is_file():
        p = Path(k).expanduser().resolve()
        r = conn.execute("SELECT * FROM local_maps WHERE path = ?", (str(p),)).fetchone()
        return dict(r) if r else {"path": str(p), "md5": None}
    r = conn.execute("SELECT * FROM local_maps WHERE md5 = ? OR (beatmap_id = ? AND beatmap_id > 0)",
                     (k.lower(), int(k) if k.isdigit() else -1)).fetchone()
    if not r or not r["path"] or not Path(r["path"]).is_file():
        raise LookupError(f"no local .osu file for {k!r}; run osutk scan <osu folder> or pass a .osu path")
    return dict(r)


def db_dir(conn) -> Path:
    for row in conn.execute("PRAGMA database_list"):
        if row[1] == "main" and row[2]:
            return Path(row[2]).parent
    return Path.cwd()


def out_root(conn, out=None) -> Path:
    """Where generated sets go: --out if given, else your osu! Songs folder (osu! picks new sets up
    with F5), else a 'generated' folder next to the toolkit database. Only new folders are created."""
    if out:
        return Path(out).expanduser()
    songs = get_meta(conn, "songs_dir")
    if songs and Path(songs).is_dir():
        return Path(songs)
    return db_dir(conn) / "generated"


def _replay_misses(conn, md5, replay_id=None) -> tuple[list[int], dict | None]:
    reps = [r for r in local.list_replays(conn) if r["beatmap_md5"] == md5]
    if replay_id is not None:
        reps = [r for r in reps if r["id"] == int(replay_id)]
        if not reps:
            raise LookupError(f"replay {replay_id} is not for this map")
    times, used = [], None
    for r in reps[:5]:  # newest first
        try:
            res = analysis.analyze(parse_osr(Path(r["path"]).read_bytes()), parse_osu(Path(r["map_path"]).read_bytes()))
        except Exception:
            continue
        times += [m["time"] for m in res.get("misses", [])]
        used = used or {"id": r["id"], "player": r["player"], "played_at": r["played_at"]}
        if replay_id is not None:
            break
    return times, used


def pick_cut(conn, row, cut=None, cut_auto=None, replay_id=None, length_ms=20000) -> tuple[tuple | None, str | None]:
    if cut:
        return (mapgen.parse_range(cut) if isinstance(cut, str) else tuple(cut)), "chosen range"
    if not cut_auto:
        return None, None
    bm = parse_osu(Path(row["path"]).read_bytes())
    if cut_auto == "density":
        return mapgen.densest_section(bm, length_ms), f"densest {length_ms // 1000}s"
    if cut_auto == "misses":
        times, used = _replay_misses(conn, row.get("md5"), replay_id)
        if not times:
            return mapgen.densest_section(bm, length_ms), "no replay misses found, so the densest part"
        return mapgen.miss_section(bm, times, length_ms), f"{len(times)} replay misses ({used['player']}, {(used['played_at'] or '')[:10]})"
    raise ValueError("cut_auto must be 'density' or 'misses'")


def make_map(conn, key, out=None, rate=1.0, ar=None, od=None, cs=None, hp=None, scale_ar=False, scale_od=False,
             cut=None, cut_auto=None, replay_id=None, length_ms=20000, keep_pitch=True, engine="atempo",
             label=None, dry_run=False) -> dict:
    row = resolve_map(conn, key)
    rng, why = pick_cut(conn, row, cut, cut_auto, replay_id, length_ms)
    rate = float(rate)
    if not 0.5 <= rate <= 2.0:
        raise ValueError("rate must be between 0.5x and 2.0x")
    for name, v in (("AR", ar), ("OD", od), ("CS", cs), ("HP", hp)):
        if v is not None and not 0 <= float(v) <= (11 if name == "AR" else 10):
            raise ValueError(f"{name} out of range")
    audio_src = Path(row["audio_path"]) if row.get("audio_path") else None
    res = mapgen.generate(Path(row["path"]), out_root(conn, out), rate, ar, od, cs, hp, scale_ar, scale_od, rng,
                          keep_pitch, engine, label, dry_run, audio_src)
    res["cut_reason"] = why
    if not dry_run:
        mapgen.record(conn, res)
        local.index_osu_files(conn, [Path(res["path"])], scope=Path(res["folder"]))
        local.rebuild_local_maps(conn)
        conn.commit()
    return res


def drill_report(conn, kind=None, band=None, limit=8) -> dict:
    w = drills.gather_weakness(conn)
    weakest = w.get("weakest")
    k = kind or (weakest["kind"] if weakest else "jump")
    b = band if band is not None else (weakest["band"] if weakest and weakest["kind"] == k else None)
    plan = drills.drill_plan(conn, k, b, limit)
    for p in plan:
        p["window"] = drills.section_window(p)
    return {"weakness": w, "kind": k, "band": b, "plan": plan,
            "advice": (f"Your misses cluster in {k}s around {b}-{b + 19} BPM "
                       f"({weakest['misses']} of {weakest['objects']} objects, {weakest['miss_rate'] * 100:.1f}%)."
                       if weakest else "Not enough replays yet; the plan uses map patterns only.")}


def make_drills(conn, count=3, rate=None, kind=None, band=None, out=None, dry_run=False) -> list[dict]:
    rep = drill_report(conn, kind, band, limit=count)
    made = []
    for p in rep["plan"][:count]:
        r = rate if rate is not None else 1.0
        made.append(make_map(conn, p["path"], out=out, rate=r, cut=p["window"],
                             label=f"drill {p['kind']} {p['bpm']}bpm", dry_run=dry_run))
    return made
