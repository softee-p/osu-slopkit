"""CLI commands for practice tools, progress tracking and osu!lazer (Phase 2)."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from . import export, lazer, progress, tools
from .replay import parse_osr


def _local_time(iso):
    if not iso:
        return "-"
    d = datetime.fromisoformat(iso).astimezone(progress.local_tz())
    return d.strftime("%Y-%m-%d %H:%M")


def _write(obj, path):
    text = export.to_json(obj)
    if path == "-":
        sys.stdout.write(text + "\n")
    else:
        Path(path).write_text(text, encoding="utf-8")
        print(f"wrote {path}")


def cmd_mapgen(a, conn):
    res = tools.make_map(conn, a.map, out=a.out, rate=a.rate, ar=a.ar, od=a.od, cs=a.cs, hp=a.hp,
                         scale_ar=a.scale_ar, scale_od=a.scale_od, cut=a.cut, cut_auto=a.cut_auto,
                         replay_id=a.replay, length_ms=int(a.length * 1000), keep_pitch=a.keep_pitch,
                         engine=a.engine, label=a.label, dry_run=a.dry_run)
    if a.json:
        res.pop("text", None)
        return _write(res, a.json)
    s = res["summary"]
    print(("would write " if a.dry_run else "wrote ") + res["path"])
    print(f"  version [{res['version']}]  md5 {res['md5']}  BeatmapID 0")
    print(f"  AR {s['ar']}  OD {s['od']}  CS {s['cs']}  HP {s['hp']}  {s['bpm']:.0f} BPM  {s['length_s']}s  "
          f"{s['circles']} circles {s['sliders']} sliders")
    if res.get("cut_reason"):
        print(f"  section: {res['cut_reason']} ({res['params']['cut'][0] / 1000:.1f}s - {res['params']['cut'][1] / 1000:.1f}s)")
    if res.get("audio"):
        print(f"  audio: {res['audio']}")
    if not a.dry_run:
        print("  the original files were not touched; press F5 in osu! song select to see the new difficulty")


def cmd_drills(a, conn):
    if a.make:
        made = tools.make_drills(conn, a.make, a.rate, a.kind, a.band, a.out, a.dry_run)
        for m in made:
            print(("would write " if a.dry_run else "wrote ") + m["path"])
        return 0 if made else 1
    rep = tools.drill_report(conn, a.kind, a.band)
    if a.json:
        return _write(rep, a.json)
    w = rep["weakness"]
    print(f"from {w['replays']} analysed replays: " + ", ".join(
        f"{k} {v['misses']}/{v['objects']} missed ({v['miss_rate'] * 100:.1f}%)" for k, v in w["totals"].items() if v["objects"]))
    for r in w["by_band"][:6]:
        print(f"  {r['kind']:<6} {r['band']:>3}-{r['band'] + 19} BPM  {r['misses']:>3}/{r['objects']:<4} "
              f"{r['miss_rate'] * 100:5.1f}%  (aim {r['aim']}, tap {r['tap']})")
    print(rep["advice"])
    print(f"drill sections ({rep['kind']}s):")
    for p in rep["plan"]:
        print(f"  {p['artist']} - {p['title']} [{p['version']}]  {p['count']} notes at {p['bpm']} BPM, "
              f"{p['spacing']:.0f}px  at {p['start'] / 1000:.1f}s")
    print("make them with: osutk drills --make 3 [--rate 0.9]")


def cmd_progress(a, conn):
    d = progress.dashboard(conn, a.player)
    if a.json:
        return _write({k: d[k] for k in d if a.view == "all" or k in (a.view, "plays")}, a.json)
    v = a.view
    if v in ("radar", "all"):
        print(f"skill radar from {d['radar']['plays']} plays ({d['radar']['replays_with_ur']} replays with UR):")
        for k, val in d["radar"]["axes"].items():
            bar = "#" * int((val or 0) / 5)
            print(f"  {k:<12} {('-' if val is None else f'{val:5.1f}'):>5}  {bar:<20}  {d['radar']['notes'][k]}")
    if v in ("streaks", "all"):
        s = d["streaks"]
        print(f"streak: {s['current']} day(s) now, longest {s['longest']} ({' to '.join(s['longest_range'] or [])}), "
              f"{s['days_played']} days played")
    if v in ("sessions", "all", "tilt"):
        print(f"sessions (gap > {d['thresholds']['session_gap_min']} min starts a new one), newest first; times in {d['timezone']}:")
        for s in d["sessions"][: a.limit]:
            if v == "tilt" and not s["tilt"]:
                continue
            acc = f"{s['avg_accuracy'] * 100:.2f}%" if s["avg_accuracy"] is not None else "-"
            print(f"  {_local_time(s['start'])}  {s['plays']:>3} plays  {s['minutes']:>5.0f} min  avg {acc}"
                  + (f"  UR {s['avg_ur']}" if s["avg_ur"] else "") + ("  TILT" if s["tilt"] else ""))
            for t in s["tilt"]:
                print(f"      ! {t['text']}")
    if v in ("pbs", "all"):
        print("personal bests (last 7 days):")
        for p in d["pbs"]["alerts"][: a.limit]:
            print(f"  {_local_time(p['at'])}  {p['text']}")
        if not d["pbs"]["alerts"]:
            print("  none")


def cmd_goals(a, conn):
    if a.action == "add":
        gid = progress.add_goal(conn, a.kind, a.target, a.period, a.label)
        print(f"added goal {gid}: {progress.GOAL_KINDS[a.kind]} >= {a.target} ({a.period})")
        return
    if a.action == "remove":
        if not progress.remove_goal(conn, a.id):
            raise LookupError(f"goal {a.id} not found")
        print(f"removed goal {a.id}")
        return
    d = progress.dashboard(conn, a.player)
    if not d["goals"]:
        print("no goals yet. Example: osutk goals add plays 20 --period week")
    for g in d["goals"]:
        val = "-" if g["value"] is None else g["value"]
        print(f"  #{g['id']} {'done' if g['done'] else '    '}  {g['label'] or g['describe']}: {val} / {g['target']:g} "
              f"({g['period']}, {g['fraction'] * 100:.0f}%)")


def cmd_lazer(a, conn):
    if a.action == "scan":
        r = lazer.scan_lazer(conn, a.path)
        if a.json:
            return _write(r, a.json)
        print(f"lazer folder {r['dir']}")
        print(f"  files/ store: " + ", ".join(f"{v} {k}" for k, v in sorted(r["store_files"].items())) if r["store_files"] else "  no files/ store")
        print(f"  beatmaps indexed: {r['beatmaps']['parsed']} new, {r['beatmaps']['unchanged']} unchanged")
        print(f"  replays indexed: {r['replays']['parsed']} new, {r['replays']['unchanged']} unchanged")
        rl = r["realm"]
        if rl.get("present"):
            print(f"  client.realm: {rl['size']:,} bytes, Realm header {'found' if rl['realm_header'] else 'not found'}; "
                  "not read (see osutk lazer info)")
        print(f"  exports: {len(r['exports']['osz'])} .osz, {len(r['exports']['osk'])} .osk")
        return
    if a.action == "import-osz":
        lib = Path(a.library) if a.library else tools.db_dir(conn) / "library"
        r = lazer.import_osz(conn, a.path, lib)
        print(f"unpacked {r['files']} files into {r['dest']} and indexed {r['parsed']} .osu files")
        return
    if a.action == "skin":
        s = lazer.skin_info(a.path)
        print(f"{s['name'] or '(no name)'} by {s['author'] or '?'}  version {s['version'] or '?'}  {s['files']} files "
              + ", ".join(f"{v} {k}" for k, v in sorted(s["by_type"].items())))
        return
    if a.action == "replay":
        rp = parse_osr(Path(a.path).read_bytes())
        mp = a.map
        if not mp:
            r = conn.execute("SELECT path FROM local_maps WHERE md5 = ?", (rp.beatmap_md5,)).fetchone()
            mp = r[0] if r and r[0] and Path(r[0]).is_file() else None
        s = lazer.replay_score(rp, mp)
        if a.json:
            return _write(s, a.json)
        print(f"{rp.player}: {'lazer' if s['lazer'] else 'stable'} replay (version {rp.version})")
        if s["lazer"]:
            mods = " ".join(m.get("acronym", "?") + (str(m.get("settings")) if m.get("settings") else "") for m in s["mods"]) or "NM"
            print(f"  client {s['client_version']}  mods {mods}  rank {s['rank']}")
            print(f"  accuracy {s['accuracy'] * 100:.2f}% (lazer)  score {s['standardised_score']:,} standardised = "
                  f"{s['classic_score']:,} classic")
            print("  statistics: " + ", ".join(f"{k} {v}" for k, v in s["statistics"].items()))
        if s.get("pp_lazer"):
            print(f"  pp {s['pp_lazer']['pp']:.2f} (lazer scoring)  /  {s['pp_stable']['pp']:.2f} (stable scoring)")
        elif not mp:
            print("  pp: beatmap not found locally (scan the lazer folder or pass --map)")
        return
    st = lazer.status(conn)
    if a.json:
        return _write(st, a.json)
    print(f"lazer folder: {st['lazer_dir'] or 'not scanned yet (osutk lazer scan <folder>)'}")
    rl = st.get("realm") or {}
    if rl.get("present"):
        print(f"client.realm: {rl['why']}")
    print("works:")
    for w in st["works"]:
        print(f"  - {w}")
    print("partial:")
    for w in st["partial"]:
        print(f"  - {w}")
    print(f"lazer replays found: {len(st['replays'])}; hash-store beatmaps: {st['hash_store_maps']}")


def register(sub):
    s = sub.add_parser("mapgen", help="make a practice copy of a map: rate change, AR/OD/CS/HP, cut a section")
    s.add_argument("map", help=".osu path, local md5 or beatmap id")
    s.add_argument("--rate", type=float, default=1.0, help="speed, 0.5-2.0 (e.g. 0.8, 1.2)")
    s.add_argument("--keep-pitch", dest="keep_pitch", action="store_true", default=True, help="keep the pitch (default)")
    s.add_argument("--no-keep-pitch", dest="keep_pitch", action="store_false", help="pitch follows the speed, like NC/DC")
    s.add_argument("--engine", choices=["atempo", "rubberband"], default="atempo")
    for k in ("ar", "od", "cs", "hp"):
        s.add_argument(f"--{k}", type=float)
    s.add_argument("--scale-ar", action="store_true", help="AR changes with the rate, like DT/HT (default: keep it)")
    s.add_argument("--scale-od", action="store_true", help="OD changes with the rate, like DT/HT")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--cut", help="time range, e.g. 1:02-1:20 or 62000-80000")
    g.add_argument("--cut-auto", choices=["density", "misses"], help="pick the section automatically")
    s.add_argument("--replay", type=int, help="replay id (from osutk scan) for --cut-auto misses")
    s.add_argument("--length", type=float, default=20, help="seconds for --cut-auto (default 20)")
    s.add_argument("--label", help="extra text in the difficulty name")
    s.add_argument("--out", help="parent folder for the generated set (default: your Songs folder)")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--json", metavar="FILE")
    s.set_defaults(fn=cmd_mapgen)

    s = sub.add_parser("drills", help="your weakest patterns (jumps, streams by BPM) and practice sections for them")
    s.add_argument("--kind", choices=["jump", "stream"]); s.add_argument("--band", type=int, help="BPM band, e.g. 180")
    s.add_argument("--make", type=int, metavar="N", help="generate N drill difficulties")
    s.add_argument("--rate", type=float, help="speed for generated drills (e.g. 0.9 to build up)")
    s.add_argument("--out"); s.add_argument("--dry-run", action="store_true"); s.add_argument("--json", metavar="FILE")
    s.set_defaults(fn=cmd_drills)

    s = sub.add_parser("progress", help="skill radar, streaks, sessions, tilt and personal bests")
    s.add_argument("view", nargs="?", default="all", choices=["all", "radar", "sessions", "streaks", "tilt", "pbs"])
    s.add_argument("--player"); s.add_argument("--limit", type=int, default=10); s.add_argument("--json", metavar="FILE")
    s.set_defaults(fn=cmd_progress)

    s = sub.add_parser("goals", help="session goals: list | add KIND TARGET | remove ID")
    s.add_argument("action", nargs="?", default="list", choices=["list", "add", "remove"])
    s.add_argument("kind", nargs="?", choices=list(progress.GOAL_KINDS))
    s.add_argument("target", nargs="?", type=float)
    s.add_argument("--period", default="week", choices=list(progress.PERIODS)); s.add_argument("--label")
    s.add_argument("--id", type=int); s.add_argument("--player")
    s.set_defaults(fn=cmd_goals)

    s = sub.add_parser("lazer", help="osu!lazer: scan <folder> | replay <osr> | import-osz <osz> | skin <osk> | info")
    s.add_argument("action", choices=["scan", "replay", "import-osz", "skin", "info"])
    s.add_argument("path", nargs="?"); s.add_argument("--map"); s.add_argument("--library", help="where .osz files are unpacked")
    s.add_argument("--json", metavar="FILE")
    s.set_defaults(fn=cmd_lazer)


def check(a):
    if a.cmd == "goals":
        if a.action == "add" and (a.kind is None or a.target is None):
            raise ValueError("goals add needs KIND and TARGET, e.g. osutk goals add plays 20 --period week")
        if a.action == "remove":
            a.id = a.id if a.id is not None else (int(a.kind) if a.kind and a.kind.isdigit() else None)
            if a.id is None:
                raise ValueError("goals remove needs --id N")
    if a.cmd == "lazer" and a.action != "info" and not a.path:
        raise ValueError(f"lazer {a.action} needs a path")
