# AGENTS.md

Guide for AI coding agents (and people) working on osu-toolkit. Read this before changing anything.

## What this is

A local-first osu! toolkit: exact pp/star rating (rosu-pp-py), `.osr` replay analysis, offline search over data.ppy.sh dumps, reading a local osu! stable folder, small local models, a coach, tournament helpers, exports, a 127.0.0.1 web UI and a pywebview desktop window. Python 3.10+, standard library plus `rosu-pp-py` (numpy only for training, Pillow and pypresence optional). SQLite for storage.

## Layout

```
src/osutk/
  cli.py          argparse entry point `osutk` (all subcommands)
  difficulty.py   rosu-pp wrapper: parse_mods, calculate, for_map, labelled fallback
  pp.py           old rough formula, used ONLY as the labelled fallback (FORMULA_LABEL)
  replay.py       .osr parse/write (header, LZMA frames, life bar, seed, TP extra)
  analysis.py     hit errors, UR, aim/tap misses, cursor track, heatmap SVG, compare
  osufile.py      .osu parser (v3-v14)
  legacydb.py     osu!.db / scores.db / collection.db readers and writers
  binio.py        osu! binary primitives (ULEB128 strings, etc.)
  sqldump.py      streaming MySQL dump reader for data.ppy.sh files
  offline.py      dump import, search, similar maps, recommendations, stats
  local.py        scan of an osu! folder (Songs, dbs, Replays), history, practice, replays index
  store.py        SQLite schema, connect(), meta helpers
  export.py       HTML report, SVG charts, M3U, collection.db, CSV/JSON
  server.py       loopback-only HTTP server + JSON API for the web UI
  desktop.py      pywebview window around server.py (`osutk desktop [--smoke N]`)
  usermode.py     optional OAuth user mode (the user's OWN app and account)
  mapgen.py       practice copies of a .osu: rate change (+ffmpeg audio), AR/OD/CS/HP, cut a section
  drills.py       stream/jump detection, misses per pattern and BPM band, drill sections
  tools.py        glue for mapgen/drills shared by CLI and server (map lookup, output folder, auto cut)
  progress.py     sessions, streaks, tilt, personal bests, skill radar, goals (pure functions + gather)
  lazer.py        osu!lazer: lazer .osr score data, accuracy/classic score, files/ store, .osz/.osk, realm header
  cli_phase2.py   CLI commands mapgen, drills, progress, goals, lazer
  library.py      Songs scan (duplicates, broken maps, missing media), collections manager, backups,
                  quarantine moves with a manifest, undo, cleanup, background/video removal
  tosu.py         OPTIONAL stdlib WebSocket client for the user's own tosu (loopback only), normalizer, bridge thread
  share.py        session/PB/radar/replay cards (one vector scene -> SVG, or PNG via Pillow), static profile site
  cli_phase3.py   CLI commands library, collections, tosu, share
  ml.py           model files (load/save JSON, OSUTK_MODELS override), features, plain-Python predictions
  ml_train.py     numpy training from an imported dump: stars, pp, embedding, profile (k-means), next PB; metrics, card.json
  models/         shipped model JSON + card.json (source and metrics per model); keep the total under 5 MB
  insights.py     models applied to local plays and dump players: profile, next PB, similar, recommend, star check
  coach.py        rule-based coaching text; OPTIONAL Ollama on loopback only (check_url, check_model refuses cloud)
  tourney.py      mappool builder by slots and star range, pool stats/exports, seeding and bracket order
  presence.py     OPTIONAL Discord Rich Presence (pypresence, user's own client id, >= 15 s between updates)
  cli_phase3b.py  CLI commands ml, coach, tourney, discord
  fixtures.py     generated sample data, maps and replays (`osutk make-fixtures DIR`)
  web/            index.html, app.js, phase2.js, phase3.js, phase3b.js, app.css, overlay.*  (no build step, no CDN)
tests/            pytest; conftest.py blocks every non-loopback socket; mock_tosu.py / mock_ollama.py are fakes on 127.0.0.1
fixtures/         committed output of `osutk make-fixtures fixtures`
packaging/        PyInstaller entry point and build.sh
docs/             README screenshots
```

## Commands

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"                 # add ,desktop for the window, ,build for PyInstaller
pytest -q                               # full suite, must stay green and offline
osutk make-fixtures fixtures            # regenerate committed sample data after changing fixtures.py
osutk --db /tmp/t.sqlite import-dump fixtures/dump
osutk --db /tmp/t.sqlite scan fixtures/osu_install
osutk --db /tmp/t.sqlite replay analyze "fixtures/osu_install/Replays/<file>.osr"
osutk --db /tmp/t.sqlite serve --port 18931            # add --tosu to relay a running tosu to the overlay
osutk --db /tmp/t.sqlite scan fixtures/osu_library && osutk --db /tmp/t.sqlite library scan   # (copy it to tmp before --apply)
osutk --db /tmp/t.sqlite import-dump fixtures/ml_dump && osutk --db /tmp/t.sqlite ml train --out /tmp/m --modes 0   # needs .[ml]
osutk --db /tmp/t.sqlite tourney pool --stars 4-5 && osutk --db /tmp/t.sqlite coach
xvfb-run -a osutk desktop --smoke 3     # headless window check (prints SMOKE OK)
bash packaging/build.sh                 # one-file build into dist/ (needs a shared-libpython Python)
```

## Tests

- `tests/conftest.py` patches `socket.connect` so any connection that isn't loopback fails the test. Keep it.
- Replay tests use generated replays whose true hit errors and misses are known (`fixtures.make_std_replay`, `make_mania_replay`). Assert against that truth, not against current output.
- `tests/test_difficulty.py` pins rosu-pp-py 4.0.2 values. If you upgrade rosu-pp-py, re-derive them on purpose and say so in the commit.
- User-mode tests use a fake osu! server on 127.0.0.1. Keep them mocked.
- `fixtures.make_season` builds six weeks of plays with one tilted session and replays whose misses sit on jumps;
  `fixtures.make_lazer` builds a fake lazer folder. Tests copy them to tmp before anything writes.
- `fixtures.make_library` builds a Songs folder with a duplicate set, a missing audio file, a missing background,
  an unparsable .osu and an empty folder, plus a collection.db. Library tests copy it to tmp.
- tosu tests use `tests/mock_tosu.py` (WebSocket server on 127.0.0.1 with a ping and a fragmented frame). Never a real tosu.
- `fixtures.make_ml_dump` builds 900 maps and 120 generated players with four styles that improve over time; ML tests
  train on it and assert sane metrics and determinism (same seed, same JSON apart from trained_at). Shipped models are
  separate: retrain them from a real dump, never from the API, and keep each model's `source` honest in card.json.
- Coach tests use `tests/mock_ollama.py`; presence tests inject a fake Presence class. Never a real Ollama or Discord.
- Audio tests run ffmpeg on a generated sine tone and are skipped when ffmpeg is missing.

## Hard limits (do not cross)

- Agents never call the osu! API (`osu.ppy.sh/api`, OAuth endpoints) and never sign in to osu!. As of 8 Dec 2026 the osu! API docs ask AI agents not to use the API. User mode is for a human using their own OAuth app.
- Never read, print or commit secrets (OAuth client secrets, tokens, `.env` files). No API keys in the code.
- No private or undocumented osu! endpoints, no scraping of osu! web pages, no shared keys.
- No reading game memory, no injecting into the game, nothing that touches anti-cheat. Only files on disk.
- The web server binds to 127.0.0.1 only and the page CSP blocks outside requests and inline scripts/styles (set styles from JS via `el.style`, never `style=""` attributes, and never use eval).
- Only permissive-licence dependencies (MIT/BSD/Apache). Test data is generated; don't commit real beatmaps, audio or other people's replays.
- Never delete anything in the user's osu! or lazer folders, and never overwrite a file there except as below.
  Allowed writes in the osu! folder:
  1. NEW files from the map generator, inside a NEW folder named `osutk generated - <artist> - <title>` in Songs
     (`mapgen.generate` raises FileExistsError instead of overwriting). Every generated .osu gets a unique version
     name, so a unique MD5, and BeatmapID 0.
  2. `collection.db` (and `restore` of collection.db/osu!.db/scores.db) through `library.py` only: dry run by default,
     `library.backup()` into `osutk backups/` first, then an atomic write (temp file + os.replace).
  3. Moves into `osutk quarantine/<date time> <action>/files/` with a manifest.json (from, to, size, reason, sha256),
     through `library.quarantine()` only. `library.undo()` moves them back and never overwrites a file that is
     there again (it reports a conflict and keeps the quarantined copy). Dry run by default everywhere.
  Nothing writes osu!.db. Exports, .osz imports, the share site and everything else go next to the database.
- tosu is optional and is a separate program the user runs. Only connect to its documented local WebSocket
  (`ws://127.0.0.1:24050/websocket/v2` or `/ws`), loopback only (`tosu.check_url`). Never add our own memory reader.
- ML trains only on the public data.ppy.sh dumps or generated fixtures, never on API data. Label generated-data models
  as such (`source` contains "generated") wherever they show up.
- Ollama is optional and off by default: loopback URLs only, no cloud models (`coach.check_url`, `coach.check_model`),
  and the rule-based text must keep working without it.
- Discord presence is optional and off by default, through the local Discord IPC only, with the user's own client id.
  Never ship an application id. Keep at least 15 s between updates.
- Never read lazer's client.realm beyond its 24-byte header. Lazer data comes from exports and the files/ store.
- Server writes are POST only, need `X-Osutk: 1`, a JSON body and a same-origin Origin; keep that check.

## UI direction

Dark graphite, one pink accent (#ff66aa), the star-spectrum difficulty dot as the signature, system-ui text with mono figures, lucide-style inline SVG icons. Follow the unslop-ui approach (Damir Sokolovsky, CC BY 4.0) for UI work; keep the existing direction instead of restyling.
