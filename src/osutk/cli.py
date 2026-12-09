"""osutk command line. Run `osutk --help` or `osutk <command> --help`."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import webbrowser
from pathlib import Path

from . import __version__, analysis, difficulty, export, legacydb, local, offline
from . import pp as ppmod
from .store import connect, default_db_path

STATUS_HELP = "ranked, approved, qualified, loved, pending, wip, graveyard"


def _add_filters(p):
    g = p.add_argument_group("filters")
    g.add_argument("query", nargs="?", help="words to match in title, artist, mapper or difficulty name")
    g.add_argument("--source", choices=["dump", "local"], default="dump", help="search the imported dump or your local osu! maps")
    g.add_argument("--artist"); g.add_argument("--title"); g.add_argument("--mapper")
    g.add_argument("--mode", help="osu, taiko, catch, mania (or 0-3)")
    g.add_argument("--status", help=STATUS_HELP)
    for c in offline.RANGES:
        g.add_argument(f"--{c}-min", type=float, dest=f"{c}_min")
        g.add_argument(f"--{c}-max", type=float, dest=f"{c}_max")
    g.add_argument("--sort", choices=list(offline.SORTS), default="stars")
    g.add_argument("--desc", action="store_true")
    g.add_argument("--limit", type=int, default=25)


def _filters(a) -> dict:
    f = {"source": a.source, "q_text": a.query, "artist": a.artist, "title": a.title, "mapper": a.mapper,
         "mode": a.mode, "status": a.status, "sort": a.sort, "desc": a.desc, "limit": a.limit}
    for c in offline.RANGES:
        f[f"{c}_min"] = getattr(a, f"{c}_min")
        f[f"{c}_max"] = getattr(a, f"{c}_max")
    return f


def _fmt_len(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}" if s is not None else "-"


def _print_maps(rows, extra=None):
    if not rows:
        print("No maps matched.")
        return
    print(f"{'id':>9}  {'stars':>5}  {'bpm':>5}  {'len':>5}  {'AR':>4}  {'OD':>4}  map")
    for r in rows:
        name = f"{r.get('artist') or ''} - {r.get('title') or ''} [{r.get('version') or ''}] ({r.get('creator') or ''})"
        tail = f"  {extra}={r.get(extra)}" if extra and r.get(extra) is not None else ""
        ident = r.get("beatmap_id") or (r.get("md5") or "")[:8]
        print(f"{ident!s:>9}  {(r.get('stars') or 0):5.2f}  {(r.get('bpm') or 0):5.0f}  {_fmt_len(r.get('length')):>5}  "
              f"{(r.get('ar') or 0):4.1f}  {(r.get('od') or 0):4.1f}  {name}{tail}")


def _out(text: str | bytes, path: str | None):
    if path in (None, "-"):
        sys.stdout.write(text if isinstance(text, str) else text.decode("utf-8", "replace"))
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    print(f"wrote {p}")


def cmd_import(a, conn):
    rep = offline.import_dumps(conn, a.paths, force=a.force,
                               progress=(lambda p, n: print(f"  {p.name}: {n:,} rows", file=sys.stderr)) if a.verbose else None)
    for f in rep["files"]:
        print(f"imported {Path(f['path']).name}: {f['rows']:,} rows ({', '.join(f['tables'])})")
    for s in rep["skipped"]:
        print(f"unchanged, skipped {Path(s).name}")
    if "normalized" in rep:
        n = rep["normalized"]
        print(f"ready: {n['beatmaps']:,} beatmaps, {n['scores']:,} scores, {n['user_stats']:,} player stats")


def cmd_search(a, conn):
    rows = offline.search(conn, **_filters(a))
    if a.json:
        return _out(export.to_json(rows), a.json)
    if a.csv:
        return _out(export.to_csv(rows), a.csv)
    _print_maps(rows)


def _pp_kw(a) -> dict:
    kw = {"mods": a.mods or 0}
    if a.acc is not None:
        kw["acc"] = a.acc / 100 if a.acc > 1 else a.acc
    for k in ("misses", "combo", "n300", "n100", "n50", "n_geki", "n_katu", "slider_end_hits", "large_tick_hits",
              "small_tick_hits"):
        if getattr(a, k) is not None:
            kw[k] = getattr(a, k)
    if a.clock_rate:
        kw["clock_rate"] = a.clock_rate
    if a.mode:
        kw["mode"] = a.mode
    if a.lazer:
        kw["lazer"] = True
    return kw


def _print_pp(est, label):
    if not est:
        print("no pp available for this map (the rough fallback only covers osu!standard)")
        return 1
    parts = [f"{k[3:]} {est[k]:.1f}" for k in ("pp_aim", "pp_speed", "pp_accuracy", "pp_flashlight", "pp_difficulty")
             if est.get(k) is not None]
    mods = legacydb.mods_to_str(est.get("mods") or 0)
    print(f"{label}")
    print(f"{est['pp']:.2f} pp  ({', '.join(parts)})")
    stars = f"{est['stars']:.2f}" if est.get("stars") is not None else "?"
    extra = f"  AR {est['ar']}  OD {est['od']}  CS {est['cs']}  HP {est['hp']}  x{est['clock_rate']}" if est.get("ar") is not None else ""
    print(f"{stars} stars +{mods}  max combo {est.get('max_combo')}{extra}")
    print(f"engine: {est['engine']}" + (f" ({est.get('reason')})" if est.get("approximate") else "")
          + ("  scoring: lazer" if est.get("lazer") else ""))
    if est.get("approximate"):
        print(f"note: {ppmod.FORMULA_LABEL}")
    return 0


def cmd_pp(a, conn):
    kw = _pp_kw(a)
    if a.file:
        if not difficulty.HAVE_ROSU:
            print("rosu-pp-py is not installed; --file needs it", file=sys.stderr)
            return 1
        return _print_pp(difficulty.calculate(a.file, **kw), Path(a.file).name)
    if a.beatmap:
        m = offline.get_map(conn, a.source, a.beatmap)
        if not m:
            print(f"beatmap {a.beatmap} not found in {a.source} data", file=sys.stderr)
            return 1
        from .store import get_meta
        est = difficulty.for_map(m, get_meta(conn, "osu_files_dir"), **kw)
        return _print_pp(est, f"{m['artist']} - {m['title']} [{m['version']}]")
    if a.stars is None:
        print("give --file, --beatmap or --stars", file=sys.stderr)
        return 2
    acc = kw.get("acc", 1.0)
    est = ppmod.estimate_pp(a.stars, acc, kw.get("misses", 0), a.combo, a.max_combo, a.objects, None, a.od, a.ar,
                            difficulty.parse_mods(kw["mods"]))
    if est:
        est.update(engine=difficulty.FALLBACK_ENGINE, reason="only a star rating was given", stars=a.stars,
                   max_combo=a.max_combo, pp_aim=est["aim"], pp_speed=est["speed"], pp_accuracy=est["accuracy"],
                   approximate=True, mods=difficulty.parse_mods(kw["mods"]))
    return _print_pp(est, f"{a.stars} stars (no map given)")


def _resolve_map(conn, rp, map_path):
    if map_path:
        return Path(map_path)
    r = conn.execute("SELECT path FROM local_maps WHERE md5 = ?", (rp.beatmap_md5,)).fetchone()
    if r and r[0] and Path(r[0]).is_file():
        return Path(r[0])
    raise LookupError("cannot find the beatmap for this replay; run osutk scan <osu folder> or pass --map file.osu")


def cmd_replay(a, conn):
    from .osufile import parse_osu
    from .replay import parse_osr
    rp = parse_osr(Path(a.file).read_bytes())
    bm = parse_osu(_resolve_map(conn, rp, a.map).read_bytes())
    if a.action == "heatmap":
        return _out(analysis.heatmap_svg(rp, bm, title=f"{rp.player} · cursor heatmap"), a.out or "heatmap.svg")
    if a.action == "compare":
        if not a.other:
            print("compare needs two replay files", file=sys.stderr)
            return 2
        rb = parse_osr(Path(a.other).read_bytes())
        if rb.beatmap_md5 != rp.beatmap_md5:
            print("the two replays are for different beatmaps", file=sys.stderr)
            return 1
        cmp = analysis.compare(rp, rb, bm)
        if a.json:
            return _out(export.to_json(cmp), a.json)
        for side in ("a", "b"):
            s = cmp[side]
            print(f"{side.upper()} {s['player']:<16} UR {s['summary']['unstable_rate']:>7}  mean {s['summary']['mean_error']:+} ms  "
                  f"300/100/50/miss {s['counts'].get('300')}/{s['counts'].get('100')}/{s['counts'].get('50')}/{s['counts']['miss']}  "
                  f"aim misses {s['aim_misses']}  tap misses {s['tap_misses']}")
        cd = cmp.get("cursor_diff")
        if cd:
            print(f"cursor distance between the two: mean {cd['mean']} px, median {cd['median']} px, max {cd['max']} px")
        print(f"misses only in A: {cmp['misses_only_a']}  only in B: {cmp['misses_only_b']}  both: {cmp['misses_both']}")
        if a.out:
            _out(analysis.compare_svg(cmp), a.out)
        return
    res = analysis.analyze(rp, bm)
    if a.json:
        return _out(export.to_json(res), a.json)
    s = res["summary"]
    print(f"{rp.player} on {bm.metadata.get('Artist')} - {bm.metadata.get('Title')} [{bm.metadata.get('Version')}] "
          f"+{legacydb.mods_to_str(rp.mods)}  ({['osu!', 'taiko', 'catch', 'mania'][rp.mode]})")
    if not res["supported"]:
        print(res["note"])
        return
    print(f"unstable rate {s['unstable_rate']}  mean error {s['mean_error']:+} ms  ({s['early']} early, {s['late']} late)")
    print("judgements: " + "  ".join(f"{k} {v}" for k, v in res["counts"].items())
          + f"   (replay header: 300 {rp.n300}, 100 {rp.n100}, 50 {rp.n50}, miss {rp.miss})")
    print(f"hit windows (ms): " + "  ".join(f"{k} ±{v}" for k, v in res["windows"].items()))
    print(f"misses: {len(res['misses'])} ({res['aim_misses']} aim, {res['tap_misses']} tap)")
    for m in res["misses"]:
        print(f"  {m['time'] / 1000:7.2f}s  object {m['index']:>4}  {m['type']:<3}  {m['detail']}")
    if res.get("best_effort") or res.get("note"):
        print(f"note: {res['note']}")


def cmd_osu_files(a, conn):
    from .store import set_meta
    d = Path(a.folder).expanduser().resolve()
    if not d.is_dir():
        print(f"not a folder: {d}", file=sys.stderr)
        return 1
    n = sum(1 for _ in d.glob("*.osu"))
    set_meta(conn, "osu_files_dir", str(d))
    conn.commit()
    print(f"using {n:,} .osu files in {d} for exact pp of dump maps (named <beatmap_id>.osu)")


def cmd_desktop(a, conn):
    from .desktop import run
    if a.osu_dir:
        local.scan(conn, a.osu_dir)
    conn.close()
    return run(a.db, port=a.port, smoke=a.smoke)


def cmd_recommend(a, conn):
    acc = a.acc / 100 if a.acc > 1 else a.acc
    if a.like:
        rows = offline.similar(conn, a.source, a.like, a.limit)
        print(f"maps similar to {a.like}:")
        return _print_maps(rows, "distance")
    if a.user is not None:
        res = offline.recommend_for_user(conn, a.user, acc, a.limit)
        print(f"target ~{res['target_pp']:.0f} pp ({res['basis']}), maps the player has not played:")
        return _print_maps(res["maps"], "pp_estimate")
    if a.from_local:
        s = local.local_stats(conn)
        if not s["top_plays"]:
            print("no local osu!standard plays with a star rating; run osutk scan first", file=sys.stderr)
            return 1
        tops = [t["pp_estimate"] for t in s["top_plays"][:5]]
        target = round(sum(tops) / len(tops) * 1.05, 1)
        played = [r[0] for r in conn.execute("SELECT DISTINCT beatmap_md5 FROM local_scores")]
        print(f"target ~{target:.0f} pp (your top local plays +5%):")
        return _print_maps(offline.near_pp(conn, a.source, target, acc, 0.15, a.limit, exclude_md5=played), "pp_estimate")
    if a.pp:
        print(f"maps worth ~{a.pp:.0f} pp at {acc * 100:.1f}% (rosu-pp where a .osu file is known, else the labelled fallback):")
        return _print_maps(offline.near_pp(conn, a.source, a.pp, acc, a.band or 0.1, a.limit), "pp_estimate")
    stars = a.stars if a.stars is not None else 4.0
    print(f"popular maps near {stars:.2f} stars:")
    _print_maps(offline.near_stars(conn, a.source, stars, a.band or 0.3, a.mode or 0, a.limit))


def cmd_stats(a, conn):
    s = offline.stats(conn, a.source)
    if a.json:
        return _out(export.to_json(s), a.json)
    print(f"{s['maps']:,} maps ({a.source})  avg {s['avg_stars']} stars, {s['avg_bpm']} bpm, {_fmt_len(s['avg_length'])} long")
    print("by status: " + ", ".join(f"{k} {v}" for k, v in s["by_status"].items()))
    print("stars:     " + "  ".join(f"{h['stars']:.1f}:{h['count']}" for h in s["star_histogram"]))
    print("mappers:   " + ", ".join(f"{m['creator']} ({m['maps']})" for m in s["top_mappers"][:5]))
    if a.source == "dump" and s.get("top_users"):
        print(f"{s['scores']:,} scores, {s['users']} players. top players:")
        for u in s["top_users"][:5]:
            print(f"  {u['username'] or u['user_id']:<16} {u['pp'] or 0:8.0f} pp  {u['accuracy'] or 0:6.2f}%  {u['country']}")


def cmd_scan(a, conn):
    r = local.scan(conn, a.osu_dir, a.songs, force=a.force)
    print(f"osu! folder: {r['osu_dir']}")
    print(f"osu!.db maps: {r['osudb_maps']}   scores: {r['scores']}   collections: {r['collections']}")
    if isinstance(r["songs"], dict):
        s = r["songs"]
        print(f"Songs: {s['parsed']} parsed, {s['unchanged']} unchanged, {s['removed']} removed, {len(s['errors'])} errors")
        for e in s["errors"][:10]:
            print(f"  skipped {e}")
    else:
        print("Songs folder: missing")
    rep = r.get("replays") or {}
    print(f"Replays: {rep.get('parsed', 0)} read, {rep.get('unchanged', 0)} unchanged, {rep.get('removed', 0)} removed")
    print(f"{r['local_maps']} maps known locally")


def cmd_history(a, conn):
    rows = local.history(conn, a.player, a.limit)
    if a.json:
        return _out(export.to_json(rows), a.json)
    if a.csv:
        return _out(export.to_csv(rows), a.csv)
    s = local.local_stats(conn, a.player)
    if not s["plays"]:
        print("no local scores; run osutk scan <osu folder> first")
        return
    print(f"{s['plays']} plays on {s['unique_maps']} maps, avg accuracy {s['avg_accuracy'] * 100:.2f}%, "
          f"grades " + " ".join(f"{g}:{n}" for g, n in s["grades"].items()))
    for h in rows:
        pp = (f"{h['pp_estimate']:.0f}pp" if (h.get("pp_engine") or "").startswith("rosu") else f"~{h['pp_estimate']:.0f}pp") if h["pp_estimate"] else ""
        print(f"{(h['played_at'] or '')[:16]}  {h['grade']:>3}  {h['accuracy'] * 100:6.2f}%  {h['max_combo']:>4}x  "
              f"{h['miss']:>2} miss  {h['mods_str']:<6} {pp:>7}  {h.get('artist') or '?'} - {h.get('title') or h['beatmap_md5']} [{h.get('version') or ''}]")


def cmd_practice(a, conn):
    p = local.practice(conn, a.player)
    if a.json:
        return _out(export.to_json(p), a.json)
    print("Worth a retry:")
    for r in p["retry"] or [{"title": "nothing yet", "why": ""}]:
        print(f"  {r.get('artist') or ''} - {r.get('title')} [{r.get('version') or ''}]  {r['why']}")
    print("Weakest maps (2+ plays):")
    for r in p["weakest"] or [{"title": "nothing yet", "why": ""}]:
        print(f"  {r.get('artist') or ''} - {r.get('title')} [{r.get('version') or ''}]  {r['why']}")
    print("Weekly accuracy: " + "  ".join(f"{t['week']}: {t['accuracy'] * 100:.2f}%" for t in p["accuracy_trend"]))
    if p["accuracy_change_vs_previous_week"] is not None:
        print(f"Change vs previous week: {p['accuracy_change_vs_previous_week']:+.2f} points")


def cmd_export(a, conn):
    if a.kind == "report":
        sources = (a.source,) if a.source else ("local", "dump")
        return _out(export.report_html(conn, sources, a.report_title), a.out)
    if a.kind == "playlist":
        rows = export.collection_rows(conn, a.collection) if a.collection else offline.search(conn, **{**_filters(a), "source": "local"})
        text, missing = export.playlist_m3u(rows)
        _out(text, a.out)
        print(f"{text.count(chr(10)) // 2} tracks" + (f", {len(missing)} audio files not found" if missing else ""))
        return
    if a.kind == "collection":
        if a.from_collection:
            md5s = [r[0] for r in conn.execute("SELECT md5 FROM collections WHERE name=? ORDER BY position", (a.from_collection,))]
        else:
            md5s = [r["md5"] for r in offline.search(conn, **_filters(a)) if r.get("md5")]
        merge = Path(a.merge).read_bytes() if a.merge else None
        _out(export.collection_db(a.name, md5s, merge), a.out)
        print(f"collection '{a.name}' with {len(md5s)} maps" + (" (merged)" if merge else ""))
        print("tip: close osu! before replacing its collection.db, and keep a backup")
        return
    rows = offline.search(conn, **_filters(a)) if a.what == "search" else local.history(conn, None, a.limit)
    _out(export.to_csv(rows) if a.kind == "csv" else export.to_json(rows), a.out)


def cmd_serve(a, conn):
    from .server import make_server
    if a.osu_dir:
        local.scan(conn, a.osu_dir)
    conn.close()
    srv = make_server(a.db, port=a.port, tosu_url=a.tosu, coach_model=a.coach_ollama, discord=a.discord, ollama_url=a.ollama_url)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"osu-toolkit is running at {url}  (overlay: {url}overlay)  Ctrl+C to stop")
    if a.open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def cmd_user(a, conn):
    from . import usermode
    cid = os.environ.get("OSU_CLIENT_ID") or input("Your osu! OAuth client id: ").strip()
    secret = os.environ.get("OSU_CLIENT_SECRET") or getpass.getpass("Your osu! OAuth client secret (not stored): ")
    client = usermode.OsuUserClient(cid, secret, redirect_uri=a.redirect)
    if not (a.keyring and usermode.keyring_load(client)):
        url = client.authorize_url()
        print("Open this address and approve access (only your own data is requested):\n" + url)
        if not a.no_browser:
            webbrowser.open(url)
        code, state = usermode.wait_for_code(a.redirect)
        client.exchange_code(code, state)
        if a.keyring and not usermode.keyring_save(client):
            print("keyring package not installed; token kept in memory only")
    me = client.me(a.mode)
    st = me.get("statistics") or {}
    print(f"signed in as {me.get('username')} (#{me.get('id')}): {st.get('pp', 0):,.0f} pp, "
          f"rank #{st.get('global_rank') or '-'}, accuracy {st.get('hit_accuracy', 0):.2f}%")
    if a.action == "sync":
        recent = client.recent_scores(a.mode, a.limit)
        best = client.best_scores(a.mode, a.limit)
        n = usermode.store_scores(conn, "recent", recent) + usermode.store_scores(conn, "best", best)
        print(f"saved {n} of your scores locally (3 API requests, cached for 10 minutes)")
    client.forget()


def cmd_fixtures(a, conn):
    from .fixtures import make_all
    md5 = make_all(Path(a.out))
    print(f"wrote synthetic fixtures to {a.out}: osu_install/ ({len(md5)} .osu files, osu!.db, scores.db, collection.db, "
          f"replays), dump/*.sql, osu_season/ (six weeks of plays and replays), lazer/ (a fake lazer folder), osu_library/ (duplicates, broken maps and collections for the library tools) "
          f"and ml_dump/ (900 maps and 120 generated players for training and testing the models)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="osutk", description="Local-first osu! toolkit. Works offline; no API keys.")
    p.add_argument("--db", default=None, help=f"SQLite file (default: $OSUTK_DB or {default_db_path()})")
    p.add_argument("--version", action="version", version=f"osutk {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("import-dump", help="import data.ppy.sh .sql dumps (files or folders); unchanged files are skipped")
    s.add_argument("paths", nargs="+"); s.add_argument("--force", action="store_true"); s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_import)

    s = sub.add_parser("search", help="search beatmaps"); _add_filters(s)
    s.add_argument("--json", metavar="FILE"); s.add_argument("--csv", metavar="FILE"); s.set_defaults(fn=cmd_search)

    s = sub.add_parser("pp", help="star rating and pp in all modes with mods (rosu-pp)")
    s.add_argument("--file", help="a .osu file"); s.add_argument("--beatmap", help="beatmap id (dump) or md5 (local)")
    s.add_argument("--source", choices=["dump", "local"], default="dump")
    s.add_argument("--mods", help="e.g. HDDT, +HR, NC, EZFL"); s.add_argument("--clock-rate", type=float, help="custom speed, e.g. 1.2")
    s.add_argument("--mode", help="convert an osu!standard map: taiko, catch or mania")
    s.add_argument("--acc", type=float, help="accuracy, e.g. 98.5"); s.add_argument("--misses", type=int); s.add_argument("--combo", type=int)
    s.add_argument("--n300", type=int); s.add_argument("--n100", type=int); s.add_argument("--n50", type=int)
    s.add_argument("--geki", type=int, dest="n_geki", help="gekis (mania: MAX/320s)"); s.add_argument("--katu", type=int, dest="n_katu", help="katus (mania: 200s)")
    s.add_argument("--lazer", action="store_true", help="score like osu!lazer (slider ends and ticks count)")
    s.add_argument("--slider-ends", type=int, dest="slider_end_hits", help="lazer: slider ends hit")
    s.add_argument("--large-ticks", type=int, dest="large_tick_hits", help="lazer: slider ticks/repeats hit")
    s.add_argument("--small-ticks", type=int, dest="small_tick_hits", help="lazer: small ticks hit")
    g = s.add_argument_group("fallback only (no map)")
    g.add_argument("--stars", type=float); g.add_argument("--max-combo", type=int); g.add_argument("--objects", type=int)
    g.add_argument("--od", type=float, default=8.0); g.add_argument("--ar", type=float, default=9.0)
    s.set_defaults(fn=cmd_pp)

    s = sub.add_parser("replay", help="analyze | compare | heatmap for .osr replays")
    s.add_argument("action", choices=["analyze", "compare", "heatmap"]); s.add_argument("file", help=".osr replay")
    s.add_argument("other", nargs="?", help="second .osr (compare)"); s.add_argument("--map", help="the .osu file (found automatically after osutk scan)")
    s.add_argument("--json", metavar="FILE"); s.add_argument("-o", "--out", help="SVG output (heatmap, compare)")
    s.set_defaults(fn=cmd_replay)

    s = sub.add_parser("osu-files", help="folder of <beatmap_id>.osu files (data.ppy.sh osu_files dump) for exact dump pp")
    s.add_argument("folder"); s.set_defaults(fn=cmd_osu_files)

    s = sub.add_parser("desktop", help="open the app in a desktop window (pywebview)")
    s.add_argument("--port", type=int, default=0); s.add_argument("--osu-dir")
    s.add_argument("--smoke", type=float, help="check the window loads, then close after N seconds")
    s.set_defaults(fn=cmd_desktop)

    s = sub.add_parser("recommend", help="map suggestions by stars, pp, similarity, a dump player, or your local plays")
    s.add_argument("--source", choices=["dump", "local"], default="dump")
    s.add_argument("--stars", type=float); s.add_argument("--pp", type=float); s.add_argument("--like", help="beatmap id or md5")
    s.add_argument("--user", type=int, help="user id from the dump"); s.add_argument("--from-local", action="store_true")
    s.add_argument("--acc", type=float, default=98.0); s.add_argument("--band", type=float); s.add_argument("--mode")
    s.add_argument("--limit", type=int, default=15); s.set_defaults(fn=cmd_recommend)

    s = sub.add_parser("stats", help="summary statistics")
    s.add_argument("--source", choices=["dump", "local"], default="dump"); s.add_argument("--json", metavar="FILE")
    s.set_defaults(fn=cmd_stats)

    s = sub.add_parser("scan", help="read your osu! stable folder (Songs, osu!.db, scores.db, collection.db)")
    s.add_argument("osu_dir"); s.add_argument("--songs", help="Songs folder if it is somewhere else")
    s.add_argument("--force", action="store_true"); s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("history", help="your local plays")
    s.add_argument("--player"); s.add_argument("--limit", type=int, default=20)
    s.add_argument("--json", metavar="FILE"); s.add_argument("--csv", metavar="FILE"); s.set_defaults(fn=cmd_history)

    s = sub.add_parser("practice", help="weakest maps, retry suggestions and accuracy trend")
    s.add_argument("--player"); s.add_argument("--json", metavar="FILE"); s.set_defaults(fn=cmd_practice)

    s = sub.add_parser("export", help="report | playlist | collection | csv | json")
    s.add_argument("kind", choices=["report", "playlist", "collection", "csv", "json"])
    s.add_argument("out", help="output file ('-' for stdout)")
    s.add_argument("--report-title", default="osu! toolkit report"); s.add_argument("--collection", help="playlist from a local collection")
    s.add_argument("--name", default="osutk export", help="collection name to write")
    s.add_argument("--from-collection", help="copy an existing local collection")
    s.add_argument("--merge", help="existing collection.db to merge into (it is read, never modified)")
    s.add_argument("--what", choices=["search", "history"], default="search")
    _add_filters(s)
    s.set_defaults(fn=cmd_export, source=None)

    s = sub.add_parser("serve", help="local web UI on 127.0.0.1")
    s.add_argument("--port", type=int, default=8727); s.add_argument("--osu-dir", help="scan this osu! folder first")
    s.add_argument("--open", action="store_true", help="open the browser")
    s.add_argument("--tosu", nargs="?", const="ws://127.0.0.1:24050/websocket/v2", metavar="URL",
                   help="optional: feed the overlay from tosu's local WebSocket (only if you run tosu)")
    s.add_argument("--coach-ollama", nargs="?", const="llama3.2", metavar="MODEL",
                   help="optional: let the Coach page ask a local Ollama model (off by default)")
    s.add_argument("--ollama-url", default="http://127.0.0.1:11434", help="Ollama address; loopback only")
    s.add_argument("--discord", nargs="?", const="", metavar="CLIENT_ID",
                   help="optional: Discord Rich Presence with your own application id (or OSUTK_DISCORD_CLIENT_ID)")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("user", help="optional: your own osu! account via your own OAuth app")
    s.add_argument("action", choices=["me", "sync"]); s.add_argument("--mode", default="osu", choices=["osu", "taiko", "fruits", "mania"])
    s.add_argument("--limit", type=int, default=50); s.add_argument("--redirect", default="http://127.0.0.1:8728/callback")
    s.add_argument("--keyring", action="store_true", help="keep the short-lived token in your OS keyring")
    s.add_argument("--no-browser", action="store_true"); s.set_defaults(fn=cmd_user)

    from . import cli_phase2, cli_phase3, cli_phase3b
    cli_phase2.register(sub)
    cli_phase3.register(sub)
    cli_phase3b.register(sub)

    s = sub.add_parser("make-fixtures", help="write synthetic sample data")
    s.add_argument("out"); s.set_defaults(fn=cmd_fixtures)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if getattr(a, "source", "x") is None and a.cmd == "export" and a.kind != "report":
        a.source = "dump" if a.kind != "playlist" else "local"
    from .cli_phase2 import check
    from .cli_phase3 import check as check3
    try:
        check(a)
        check3(a)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    from .share import PillowMissing
    from .tosu import TosuError
    conn = connect(a.db)
    try:
        rc = a.fn(a, conn)
    except (LookupError, ValueError, FileNotFoundError, FileExistsError, PillowMissing, TosuError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return int(rc or 0)
