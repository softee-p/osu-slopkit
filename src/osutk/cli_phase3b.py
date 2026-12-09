"""CLI for ML models, the coach, tournament helpers and Discord presence (Phase 3b)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import ml


def _src_note(src):
    if src and "generated" in src:
        return "  (model trained on GENERATED fixtures, not real players: a rough guide until you train on a real dump)"
    return f"  (model: {src})" if src else ""


def _bar(p, width=20):
    n = int(round(p / 100 * width))
    return "#" * n + "." * (width - n)


def cmd_ml(a, conn):
    from . import insights
    if a.action == "train":
        from . import ml_train
        out = Path(a.out)
        modes = tuple(int(m) for m in (a.modes or "0,1,2,3").split(","))
        r = ml_train.train_all(conn, out, modes, source=a.source, seed=a.seed, only=set(a.only.split(",")) if a.only else None)
        print(f"wrote {len(r['written'])} models to {out}" + (f"; skipped {len(r['skipped'])}" if r["skipped"] else ""))
        for s in r["skipped"]:
            print(f"  skipped {s['model']}: {s['why']}")
        print(f"use them with: OSUTK_MODELS=\"{out}\" osutk ml ...  (they win over the shipped ones)")
        return
    if a.action == "info":
        info = insights.models_info()
        for m in info["models"]:
            mt = m["metrics"]
            key = ", ".join(f"{k} {v}" for k, v in mt.items() if k in ("mae", "r2", "mae_pp", "median_abs_pct_error", "auc", "silhouette", "explained_variance"))
            print(f"  {m['name']:<12} {m['size'] / 1024:5.1f} KB  {key}")
            print(f"  {'':<12} source: {m['source']}")
        total = sum(m["size"] for m in info["models"])
        print(f"{len(info['models'])} models, {total / 1024:.0f} KB in total")
        return
    if a.action == "stars":
        if not a.target:
            raise ValueError("ml stars needs a map: md5, beatmap id or .osu path")
        r = insights.star_check(conn, a.target, a.mods or 0)
        m = r["map"]
        print(f"{m['artist']} - {m['title']} [{m['version']}]  mods {a.mods or 'NM'}")
        print(f"  predicted from attributes: {r['predicted']:.2f} stars")
        if r.get("listed") is not None:
            print(f"  listed (nomod): {r['listed']:.2f}" + (f", with mods estimated: {r['listed_with_mods_estimate']:.2f}" if a.mods else ""))
        if r.get("exact") is not None:
            print(f"  exact (rosu-pp, from the .osu file): {r['exact']:.2f}")
        print(_src_note(r["model_source"]))
        return
    if a.action == "similar":
        if not a.target:
            raise ValueError("ml similar needs a map: md5, beatmap id or .osu path")
        r = insights.similar(conn, a.target, a.k, a.source_maps)
        t = r["target"]
        print(f"maps like {t['artist']} - {t['title']} [{t['version']}] ({t['stars']:.2f} stars), from your {r['source']} maps"
              + (", patterns included" if r["patterns_used"] else ""))
        for m in r["maps"]:
            print(f"  {m['similarity']:+.3f}  {m['stars']:.2f}  {m['artist']} - {m['title']} [{m['version']}]  (id {m['beatmap_id']})")
        return
    if a.action == "recommend":
        r = insights.recommend(conn, a.k, a.source_maps)
        print(f"based on your {r['based_on']} best local plays (average {r['mean_stars']} stars); looking at {r['band'][0]}-{r['band'][1]} stars")
        for m in r["maps"]:
            print(f"  {m['stars']:.2f}  {m['artist']} - {m['title']} [{m['version']}]  (id {m['beatmap_id']})")
        print(_src_note(r["model_source"]))
        return
    if a.action == "profile":
        r = insights.profile(conn, a.user, a.mode)
        print(f"{r['player']}: closest to the \"{r['label']}\" group ({r['share']:.0%} of players in the training data)")
        for k, v in r["percentiles"].items():
            print(f"  {k:<12} {_bar(v)} {v:5.1f} percentile")
        print(_src_note(r["source"]))
        return
    if a.action == "next-pb":
        r = insights.next_pb(conn, a.user, a.mode)
        print(f"{r['player']}: best play {r['best_pp']} pp")
        print(f"  chance of a new best in the next {r['horizon']} plays: {r['probability']:.0%}")
        print(f"  if it comes, expect about {r['expected_next_pb']} pp (+{r['expected_gain_pct']}%)")
        print(_src_note(r["source"]))
        return


def cmd_coach(a, conn):
    from . import coach
    if a.prompt:
        f = coach.gather(conn)
        print(coach.build_prompt(f, coach.rule_based(f)))
        return
    if a.status:
        s = coach.ollama_status(a.url)
        print(f"Ollama at {a.url}: " + (f"running, local models: {', '.join(s['models']) or 'none'}" if s["running"] else s["error"]))
        return
    r = coach.coach(conn, a.ollama, a.url, a.model)
    print(r["text"])
    print()
    if r["source"] == "rules":
        print("(written by fixed rules" + (f"; Ollama wasn't used: {r['fallback_reason']}" if r.get("fallback_reason") else "") + ")")
    else:
        print(f"(rephrased by your local model {r['source'].split(':', 1)[1]} from the facts above; check numbers against the Progress page)")


def cmd_tourney(a, conn):
    from . import tourney
    if a.action == "pool":
        pool = tourney.build_pool(conn, a.slots, a.stars, a.mode, a.seed, loved=a.loved, mapper_limit=a.mapper_limit)
        for m in pool["maps"]:
            print(f"  {m['slot']:<4} {m['stars']:5.2f}{'*' if m['stars_estimated'] else ' '} {m['bpm']:5.0f} BPM {m['length'] // 60}:{m['length'] % 60:02d}  "
                  f"{m['artist']} - {m['title']} [{m['version']}] ({m['creator']})")
        _print_stats(pool["stats"])
        print("* HR/DT stars estimated with the star model")
        for out in a.out or []:
            print(f"wrote {tourney.export_pool(pool, out, force=a.force)}")
        return
    if a.action == "stats":
        if not a.file:
            raise ValueError("tourney stats needs a pool .json file")
        _print_stats(tourney.pool_stats(tourney.load_pool(a.file)["maps"]))
        return
    if a.action == "seed":
        players = [p for p in (a.players or "").split(",") if p.strip()] or None
        r = tourney.seed_players(conn, players, a.top, a.country, a.mode, a.method, a.groups)
        for s in r["seeds"]:
            print(f"  #{s['seed']:<3} {s['username'] or s['user_id']:<20} {s['country'] or '':<3} {s['pp'] or 0:9.1f} pp  top-10 avg {s['top10_pp'] or 0:7.1f}  skill {s['skill']}")
        print(f"first round ({r['bracket_size']}-player bracket):")
        for m in r["first_round"]:
            print(f"  ({m['high']['seed']}) {m['high'].get('username')}  vs  ({m['low']['seed']}) {m['low'].get('username')}")
        for g in r.get("groups", []):
            print(f"  group {g['group']}: seeds {', '.join(map(str, g['seeds']))}")
        if a.json:
            Path(a.json).write_text(json.dumps(r, indent=1), encoding="utf-8")
            print(f"wrote {a.json}")


def _print_stats(s):
    print(f"pool: {s['maps']} maps, {s['total_minutes']} minutes, {s['stars_min']}-{s['stars_max']} stars (mean {s['stars_mean']}), "
          f"{s['mappers']} mappers, {s['sets']} sets, stars rise within each slot: {'yes' if s['rising_within_slots'] else 'no'}")
    for k, v in s["slots"].items():
        print(f"  {k}: {v['maps']} maps, {v['stars_min']}-{v['stars_max']} stars, ~{v['bpm_mean']} BPM, AR {v['ar_mean']}, OD {v['od_mean']}, ~{v['length_mean']} s")


def cmd_discord(a, conn):
    from . import presence
    bridge = presence.PresenceBridge(a.client_id, a.db or conn.execute("PRAGMA database_list").fetchone()[2])
    if a.once:
        print("showing:", bridge.current())
        try:
            bridge.tick()
        except Exception as e:  # pypresence raises DiscordNotFound, pipe errors, ... when the Discord app isn't running
            raise RuntimeError(f"couldn't reach the Discord app on this computer: {e}") from None
        finally:
            bridge.stop()
        print("Discord presence works: updated once, cleared on exit")
        return
    bridge.start()
    print("Discord presence on (Ctrl+C to stop); updates at most every 15 s")
    try:
        while True:
            time.sleep(5)
            s = bridge.snapshot()
            print(f"  {s['status']}: {s['showing']}" + (f" ({s['error']})" if s["error"] else ""), flush=True)
    except KeyboardInterrupt:
        bridge.stop()


def register(sub):
    s = sub.add_parser("ml", help="small local models trained on the public dumps: train | info | stars | similar | recommend | profile | next-pb")
    s.add_argument("action", choices=["train", "info", "stars", "similar", "recommend", "profile", "next-pb"])
    s.add_argument("target", nargs="?", help="stars/similar: md5, beatmap id or .osu path")
    s.add_argument("--mods", help="stars: e.g. HR, DT, HDDT"); s.add_argument("-k", type=int, default=10)
    s.add_argument("--from", dest="source_maps", choices=["dump", "local"], default="dump", help="similar/recommend: search the dump or your own maps")
    s.add_argument("--user", type=int, help="profile/next-pb: a player id from the imported dump (default: you)")
    s.add_argument("--mode", type=int, default=0, help="0 osu!, 1 taiko, 2 catch, 3 mania")
    s.add_argument("--out", default="osutk-models", help="train: output folder"); s.add_argument("--modes", help="train: e.g. 0,1")
    s.add_argument("--only", help="train: e.g. stars,embed"); s.add_argument("--source", help="train: data source label")
    s.add_argument("--seed", type=int, default=0)
    s.set_defaults(fn=cmd_ml)

    s = sub.add_parser("coach", help="plain-words coaching from your local data; --ollama asks a model on this computer (off by default)")
    s.add_argument("--ollama", action="store_true", help="rephrase with a local Ollama model")
    s.add_argument("--model", default="llama3.2"); s.add_argument("--url", default="http://127.0.0.1:11434")
    s.add_argument("--status", action="store_true", help="is Ollama running? which local models?")
    s.add_argument("--prompt", action="store_true", help="print the prompt that would be sent, and stop")
    s.set_defaults(fn=cmd_coach)

    s = sub.add_parser("tourney", help="tournament helpers from the dump: pool | stats | seed")
    s.add_argument("action", choices=["pool", "stats", "seed"]); s.add_argument("file", nargs="?", help="stats: pool .json")
    s.add_argument("--slots", default="NM5 HD3 HR3 DT4 FM2 TB1"); s.add_argument("--stars", default="5.0-5.8")
    s.add_argument("--mode", type=int, default=0); s.add_argument("--seed", type=int, default=0)
    s.add_argument("--loved", action="store_true", help="pool: allow loved maps")
    s.add_argument("--mapper-limit", type=int, default=2, help="pool: most maps by one mapper")
    s.add_argument("-o", "--out", action="append", help="pool: write .json, .csv, .md or .db (repeat)"); s.add_argument("--force", action="store_true")
    s.add_argument("--players", help="seed: comma-separated ids or usernames"); s.add_argument("--top", type=int, default=16)
    s.add_argument("--country", help="seed: e.g. GR"); s.add_argument("--method", choices=["skill", "pp"], default="skill")
    s.add_argument("--groups", type=int, default=0); s.add_argument("--json", help="seed: also write the seeding as JSON")
    s.set_defaults(fn=cmd_tourney)

    s = sub.add_parser("discord", help="optional Discord Rich Presence via the local Discord app (your own application id)")
    s.add_argument("--client-id", help="your Discord application id (or OSUTK_DISCORD_CLIENT_ID)")
    s.add_argument("--once", action="store_true", help="update once and exit")
    s.set_defaults(fn=cmd_discord)
