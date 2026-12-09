# osu-toolkit

Repository: [github.com/softee-p/osu-slopkit](https://github.com/softee-p/osu-slopkit)

![Built 100% by AI agents](https://img.shields.io/badge/built%20by-100%25%20AI%20agents-ff66aa) ![License: MIT](https://img.shields.io/badge/license-MIT-a1a1a6)

A free, open-source, local-first toolkit for osu! players. It works on your own computer, from files you already have:

- **Exact pp and star rating** in all four modes, with mods (HD, HR, DT, NC, EZ, HT, FL), custom speed, accuracy or exact hit counts. It uses [rosu-pp](https://github.com/MaxOhn/rosu-pp), the same open-source calculator many osu! tools use.
- **Replay analysis**: open your `.osr` replays to see hit errors and unstable rate, which misses were aim and which were tap, a cursor heatmap, and a side-by-side comparison of two plays, on a scrubbable timeline.
- **Offline mode**: load the public data dumps from [data.ppy.sh](https://data.ppy.sh) into a local database, then search maps, get pp numbers, get map suggestions and see stats.
- **Local mode**: read your own osu! (stable) folder (your Songs, Replays, `scores.db`, `collection.db` and `osu!.db`) to see your play history, practice suggestions and a stream overlay.
- **Desktop window**: `osutk desktop` opens the app in its own window instead of a browser tab.
- **Export**: make a single-file HTML report, a music playlist, a `collection.db` osu! can load, or CSV/JSON files.
- **User mode (optional)**: sign in with *your own* osu! account and *your own* API app to pull your latest scores now and then.

No API keys come with it, it never scrapes, and nothing runs on a server somewhere else. Only user mode talks to osu!, and only when you start it.

![Replay timeline](docs/screenshot-replay.png)

## Setup

You need Python 3.10 or newer. The only required package is `rosu-pp-py` (MIT), which pip installs for you. It comes as a ready-built wheel for Windows, macOS and Linux.

```bash
cd osu-toolkit
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .                   # add ".[dev]" for the tests, ".[desktop]" for the desktop window
osutk --help
```

All data goes into one SQLite file. By default that's `~/.local/share/osutk/osutk.sqlite` (Windows: `%LOCALAPPDATA%\osutk\osutk.sqlite`). Use `--db path` or the `OSUTK_DB` environment variable to put it somewhere else.

Want to try it before using your own data? Sample data is in `fixtures/`, or you can make a fresh copy with `osutk make-fixtures some/folder`. All of it is invented: tiny made-up maps, scores and dump rows, with no real beatmaps or music.

## Offline mode (data dumps)

1. Download a dump from data.ppy.sh (for example the monthly `osu_files` / `performance` dumps), then unpack it. You get `.sql` files such as `osu_beatmaps.sql`, `osu_beatmapsets.sql`, `osu_scores_high.sql` and `osu_user_stats.sql`. Files ending in `.sql.gz`, `.sql.bz2` and `.sql.xz` work without unpacking.
2. Import a folder or individual files:

```bash
osutk import-dump ~/Downloads/2026_12_01_performance_osu_top_1000
osutk import-dump fixtures/dump          # sample data
```

The importer reads the file a piece at a time, so it never needs MySQL or loads a whole file into memory. Running it again skips files that haven't changed (it checks size and a fingerprint), and only a changed file gets imported again.

3. Use it:

```bash
osutk search "night shift" --stars-min 4 --stars-max 6 --bpm-min 170 --status ranked
osutk search --mapper mapper_beta --mode osu --sort playcount --desc --csv maps.csv
osutk pp --file "Songs/.../map [Insane].osu" --mods HDDT --acc 98.5 --misses 2
osutk pp --file map.osu --n300 812 --n100 14 --n50 1 --misses 2 --combo 1103
osutk pp --file map.osu --mods HR --clock-rate 1.2      # custom speed (like lazer's rate changer)
osutk pp --file map.osu --mode mania --acc 96           # an osu!standard map converted to mania
osutk osu-files ~/Downloads/2026_12_01_osu_files        # exact pp for dump maps (see below)
osutk pp --beatmap 1011 --mods DT --acc 97              # pp for a map from the dump
osutk recommend --stars 4.5                             # popular maps near 4.5 stars
osutk recommend --pp 250 --acc 98                       # maps worth about 250 pp at 98%
osutk recommend --like 1011                             # maps that feel similar
osutk recommend --user 7                                # for a player in the dump: maps a bit above their top plays that they haven't played
osutk stats
```

You can filter search by: words in the title, artist, mapper or difficulty name, `--artist`, `--title`, `--mapper`, `--mode` (osu, taiko, catch, mania), `--status` (ranked, approved, qualified, loved, pending, wip, graveyard), and minimum and maximum `--stars`, `--bpm`, `--length` (in seconds), `--ar`, `--od`, `--cs` and `--hp`.

### About the pp numbers

pp and star ratings come from **rosu-pp** (through `rosu-pp-py` 4.0.2) whenever the toolkit has the map's `.osu` file. That covers every map in your Songs folder, and dump maps once you point `osutk osu-files` at the `osu_files` dump from data.ppy.sh (a folder of `<beatmap_id>.osu` files). rosu-pp works out the real difficulty from the map's objects, so mods, custom speed, mode conversion and exact hit counts are all handled. The numbers follow osu! stable's scoring (lazer-only mods and lazer's slider rules aren't used).

When there's no `.osu` file, the toolkit falls back to a **rough estimate** and says so: the CLI prints `engine: fallback`, the web page shows a "Fallback" tag and a `~` before the number. That fallback is a simplified 2014-era formula from the star rating, OD, AR, accuracy, misses and combo, only for osu!standard, and can be off by 15 to 30%. It's written out at the top of `src/osutk/pp.py`.

The tests pin rosu-pp's results for the sample maps (with no mods, DT, HR and EZ) so any change in the numbers shows up.

## Local mode (your osu! folder)

Point it at your osu! stable folder (on Windows that's usually `%LOCALAPPDATA%\osu!`):

```bash
osutk scan "C:\Users\you\AppData\Local\osu!"
osutk scan fixtures/osu_install                          # sample data
osutk history                                            # recent plays with accuracy, grade and pp
osutk practice                                           # maps to retry, weakest maps, weekly accuracy
osutk search --source local --stars-min 4                # search the maps you have
osutk recommend --from-local --source local              # suggestions based on your best plays
```

What it reads:

| File | What it gets from it |
| --- | --- |
| `Songs/**/*.osu` (file format v3 to v14) | Title, artist, mapper, difficulty settings, BPM (main, lowest, highest), length, drain time, object counts, max combo |
| `osu!.db` | Star ratings, ranked status and play dates for every installed map |
| `scores.db` | Every local score: hit counts, combo, mods, date (accuracy and grade are worked out from these) |
| `collection.db` (or `collections.db`) | Your collections |
| `Replays/*.osr` and `Data/r/*.osr` | Your saved replays (player, mods, hit counts, cursor and key presses) |

Scanning again only re-reads files whose size or modified time changed, so it's quick after the first run. Nothing in your osu! folder is ever changed.

**Practice tools**: "Worth a retry" lists maps you were 1 to 3 misses (or most of the combo) away from a full combo on. "Weakest maps" lists maps you've played at least twice, sorted by your lowest best accuracy. There's also weekly average accuracy, with the change from the week before.

Star ratings for local maps are worked out by rosu-pp during the scan, so maps osu! hasn't processed yet get one too. Your play history uses each score's own hit counts, combo and mods, so its pp is exact.

## Replay analysis

Save a replay in osu! (F2 on the results screen; osu! stable also keeps replays of your local scores in `Data/r`), scan your folder, then:

```bash
osutk replay analyze "Replays/you - artist - title [diff] (2026-12-01) Osu.osr"
osutk replay compare today.osr last_week.osr -o compare.svg
osutk replay heatmap today.osr -o heatmap.svg
osutk replay analyze some.osr --map "Songs/.../map.osu" --json result.json   # without scanning first
```

What you get, for osu!standard:

- **Hit errors and unstable rate.** Each circle and slider head is matched to the key press that hit it, using the map's OD hit windows (HR, EZ, DT and HT are taken into account). Unstable rate is the spread of your hit errors × 10, divided by the speed for DT/HT, the way osu! shows it.
- **Aim misses and tap misses.** For every miss the toolkit checks where your cursor was: you pressed in time but outside the circle (aim), your cursor was on the circle but you didn't press or pressed too late (tap).
- **Cursor heatmap** as an SVG file: where the cursor spent its time, with the map's objects drawn faintly.
- **Comparing two replays** of the same map: unstable rate, early/late split, misses only one of you had, an error histogram (one play above the line, the other below), and how far apart the two cursors were over time.

In the web app the **Replays** page shows a timeline of every hit error with misses marked; drag along it and a small playfield shows the circles and your cursor at that moment.

**Other modes are best effort.** mania: note heads per column are timed (hold-note releases aren't checked). taiko: hits are timed, but drum colour (don or kat) isn't checked, and drumrolls and swells are skipped. catch: only the heatmap; no timing analysis. Spinners and slider ends/ticks are not judged in any mode, so the re-judged counts can differ slightly from what osu! showed. The replay's own hit counts from osu! are always shown next to them.

## The local web app

```bash
osutk serve                    # then open http://127.0.0.1:8727
osutk serve --osu-dir "C:\Users\you\AppData\Local\osu!" --open
```

It has pages for search, a **pp calculator** (mods, speed, mode conversion, accuracy or hit counts), suggestions, stats, your plays, **replays**, practice, the overlay and exports. It only listens on your own computer (127.0.0.1), refuses requests from other addresses, and the page can't load anything from the internet.

**Stream overlay**: in OBS, add a Browser source with `http://127.0.0.1:8727/overlay`, sized 420 × 140. The background is see-through. It shows your last play and your current session, and checks your `scores.db` every 3 seconds. osu! stable writes a score when a play ends, so the overlay updates after each play, not during it.

## Desktop window

```bash
pip install -e ".[desktop]"     # pywebview with its Qt backend
osutk desktop                   # opens the app in its own window
osutk desktop --osu-dir "C:\Users\you\AppData\Local\osu!"
```

It starts the same 127.0.0.1 server on a free port and shows it in a native window, using [pywebview](https://pywebview.flowrl.com/) (BSD licence). On Windows and macOS pywebview can use the system's own web view instead of Qt (`pip install pywebview`).

### Single-file build

```bash
pip install -e ".[desktop,build]"
bash packaging/build.sh          # makes dist/osutk (one file, CLI and desktop window)
./dist/osutk                     # no arguments opens the window; ./dist/osutk scan ... works too
```

On Linux this was built and checked with a headless display (`./dist/osutk desktop --smoke 3` loads the window, confirms the page's script ran, then closes). PyInstaller needs a Python built with a shared `libpython` (for example one installed by `uv python install` or pyenv with `--enable-shared`).

**Windows and macOS builds are not tested yet.** The same command should work there:

```powershell
# Windows (PowerShell)
pip install -e ".[desktop,build]"
pyinstaller --noconfirm --onefile --windowed --name osutk --add-data "src/osutk/web;osutk/web" --collect-submodules osutk --hidden-import rosu_pp_py --collect-binaries rosu_pp_py --copy-metadata rosu-pp-py packaging/osutk_entry.py
```

```bash
# macOS
pip install -e ".[desktop,build]"
pyinstaller --noconfirm --onefile --windowed --name osutk --add-data "src/osutk/web:osutk/web" --collect-submodules osutk --hidden-import rosu_pp_py --collect-binaries rosu_pp_py --copy-metadata rosu-pp-py packaging/osutk_entry.py
```

## Export

```bash
osutk export report report.html                           # one file with your plays and dump stats, charts included, works offline
osutk export playlist warmup.m3u --collection "Warmup"    # M3U playlist of the songs in one of your collections
osutk export playlist fast.m3u --bpm-min 180              # ...or of a search over your local maps
osutk export collection collection.db --name "Hard ones" --source local --stars-min 4
osutk export collection collection.db --name "Hard ones" --source local --stars-min 4 --merge "C:\...\osu!\collection.db"
osutk export csv maps.csv --stars-min 5
osutk export json plays.json --what history
```

The collection file is written in the format osu! uses. `--merge` reads your existing file and writes a new one that has your old collections plus the new one; it never changes the original. Close osu! and keep a backup before you replace your own `collection.db`.

## User mode (optional, your own account)

Use this only if you want your latest scores from osu! itself. The automated tests run it against a fake osu! server. The owner of this project also tried it for real on 8–9 December 2026: he signed in with his own test account and his own OAuth app, and it read his profile and score lists correctly (the test account had no scores yet).

User mode is meant for a person using their own account and their own app. As of 8 December 2026 the osu! API documentation asks AI agents not to use the API, so the AI agents that build this project never call it, and none of the automated tests reach it.

1. On osu!, go to *Settings → OAuth → New OAuth Application* and create your own app. Set the callback URL to `http://127.0.0.1:8728/callback`.
2. Run it. It asks for your app's client id and secret, or reads `OSU_CLIENT_ID` / `OSU_CLIENT_SECRET` from the environment:

```bash
osutk user me          # sign in and show your profile
osutk user sync        # also save your latest 50 recent and best scores to the local database
```

Your browser opens the osu! sign-in page. After you approve, the app gets a short-lived access token. It asks for read-only permissions only (`identify public`).

- Your client id and secret are never saved to disk, and the app never asks for your osu! password.
- The token is kept in memory and forgotten when the command ends. If you install the extra `keyring` package (`pip install -e ".[keyring]"`) and add `--keyring`, the short-lived token is kept in your system's password store instead, so you don't have to sign in again for about a day.

## How this avoids live API abuse

- **The main features never go online.** Offline mode uses the public dump files that osu! publishes for exactly this kind of use. Local mode reads files on your own computer. The web app only listens on 127.0.0.1, and its security settings stop the page from loading anything from the internet. The tests fail if any code tries to connect anywhere except your own computer.
- **No shared keys.** There's no API key or app secret in this code. User mode works only with an app *you* registered on *your* account, entered when you run it.
- **No server in the middle.** Requests in user mode go straight from your computer to osu!. There's nothing hosted that could collect or forward requests.
- **Only your own data.** User mode can only ask for your own profile and your own recent and best scores. Any other request (other players, beatmap lists, rankings) is blocked before it's sent.
- **Kept well under the limit.** osu! asks for no more than 60 requests a minute. User mode allows at most 30 a minute and gets one page of up to 100 scores per request. It never loops through pages, users or maps.
- **Saved answers.** Responses are saved on your computer for 10 minutes (without your token), so running a command again doesn't send the same requests again.
- **It backs off.** If osu! says "too many requests" (HTTP 429), the command stops and tells you instead of retrying. If the token is rejected, it's thrown away.
- **Only when you ask.** Nothing runs in the background or on a timer. User mode only runs when you type `osutk user ...`.

## Built 100% by AI agents

Every line of code, every test, the sample data and this README were written by AI coding agents (running in Grok Bot), with one human owner deciding what to build, checking the results and trying user mode with his own account. We're proud of that, and we also think it's worth being clear about: you can read every file, the tests show what has been checked, and the limits are written down in this README instead of hidden.

How it was built, in practice:

- The agents work only with local files, generated test data and open-source libraries with permissive licences (rosu-pp-py is MIT, pywebview is BSD).
- They never call the osu! API, never scrape osu! pages and never use anyone's keys. The test suite fails if anything tries to connect to another computer.
- Replays and maps used in the tests are generated by the toolkit itself (`osutk make-fixtures`), so the expected answers are known exactly.

If you find something wrong, an issue with a replay or map that shows it is the fastest way to get it fixed. See [AGENTS.md](AGENTS.md) for how the project is laid out.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The tests cover reading and writing `scores.db`, `collection.db` and `osu!.db` (including byte-for-byte round trips and an old 2013-style `osu!.db` entry), `.osu` files (v3, v9 and v14, BPM changes, slider velocity, mania hold notes), the dump importer (escaped text, comments, gzip, tiny read sizes, skipping unchanged files), pp and star ratings (pinned rosu-pp values with and without mods, custom speed, mode conversion, hit counts, the labelled fallback), `.osr` replays (byte-for-byte round trip, frame quirks, life bar, Target Practice), replay analysis against generated replays where the true hit errors and misses are known (NM, HR, DT, mania, taiko, catch), comparison and heatmaps, suggestions, local scans, exports, the web app, the command line, and user mode's speed limit, saved answers, allowed requests and sign-in checks (all with a fake osu! server).

## Known limits

- pp is exact (rosu-pp, stable scoring) only when the `.osu` file is available; otherwise it's the labelled rough fallback, for osu!standard only.
- Replay analysis is complete for osu!standard circles and slider heads; mania and taiko are best effort and catch has no timing analysis (see above).
- osu!lazer isn't supported (it stores data in a different database format). Only osu! stable files are read.
- `.osu` max combo is worked out from sliders and timing, so it can be off by a little on unusual sliders.
- In imported dumps, max combo comes from `osu_beatmap_difficulty_attribs` if that file is imported, and otherwise it's estimated.
- Importing very large dumps is limited by Python's speed: about 3 million rows a minute on the test machine, so a full scores dump with hundreds of millions of rows takes hours. The smaller "top 1000" or "random" dumps import in seconds to minutes.
- The overlay shows your last finished play, not live gameplay.

## License

MIT, see [LICENSE](LICENSE). osu! is a trademark of ppy Pty Ltd. This project is not affiliated with or endorsed by ppy.
The interface design followed the unslop approach by Damir Sokolovsky (@heydamir, CC BY 4.0).
pp and star ratings: [rosu-pp](https://github.com/MaxOhn/rosu-pp) / [rosu-pp-py](https://github.com/MaxOhn/rosu-pp-py) by MaxOhn (MIT). Desktop window: [pywebview](https://github.com/r0x0r/pywebview) (BSD-3-Clause).
