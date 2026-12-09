# AGENTS.md

Guide for AI coding agents (and people) working on osu-toolkit. Read this before changing anything.

## What this is

A local-first osu! toolkit: exact pp/star rating (rosu-pp-py), `.osr` replay analysis, offline search over data.ppy.sh dumps, reading a local osu! stable folder, exports, a 127.0.0.1 web UI and a pywebview desktop window. Python 3.10+, standard library plus `rosu-pp-py`. SQLite for storage.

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
  fixtures.py     generated sample data, maps and replays (`osutk make-fixtures DIR`)
  web/            index.html, app.js, app.css, overlay.*  (no build step, no CDN)
tests/            pytest; conftest.py blocks every non-loopback socket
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
osutk --db /tmp/t.sqlite serve --port 18931
xvfb-run -a osutk desktop --smoke 3     # headless window check (prints SMOKE OK)
bash packaging/build.sh                 # one-file build into dist/ (needs a shared-libpython Python)
```

## Tests

- `tests/conftest.py` patches `socket.connect` so any connection that isn't loopback fails the test. Keep it.
- Replay tests use generated replays whose true hit errors and misses are known (`fixtures.make_std_replay`, `make_mania_replay`). Assert against that truth, not against current output.
- `tests/test_difficulty.py` pins rosu-pp-py 4.0.2 values. If you upgrade rosu-pp-py, re-derive them on purpose and say so in the commit.
- User-mode tests use a fake osu! server on 127.0.0.1. Keep them mocked.

## Hard limits (do not cross)

- Agents never call the osu! API (`osu.ppy.sh/api`, OAuth endpoints) and never sign in to osu!. As of 8 Dec 2026 the osu! API docs ask AI agents not to use the API. User mode is for a human using their own OAuth app.
- Never read, print or commit secrets (OAuth client secrets, tokens, `.env` files). No API keys in the code.
- No private or undocumented osu! endpoints, no scraping of osu! web pages, no shared keys.
- No reading game memory, no injecting into the game, nothing that touches anti-cheat. Only files on disk.
- The web server binds to 127.0.0.1 only and the page CSP blocks outside requests and inline scripts/styles (set styles from JS via `el.style`, never `style=""` attributes, and never use eval).
- Only permissive-licence dependencies (MIT/BSD/Apache). Test data is generated; don't commit real beatmaps, audio or other people's replays.
- Never write into the user's osu! folder. Exports go to new files.

## UI direction

Dark graphite, one pink accent (#ff66aa), the star-spectrum difficulty dot as the signature, system-ui text with mono figures, lucide-style inline SVG icons. Follow the unslop-ui approach (Damir Sokolovsky, CC BY 4.0) for UI work; keep the existing direction instead of restyling.
