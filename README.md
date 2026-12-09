# osu-toolkit

A free, open-source, local-first toolkit for osu! players. It works on your own computer, from files you already have:

- **Offline mode**: load the public data dumps from [data.ppy.sh](https://data.ppy.sh) into a local database, then search maps, get rough pp numbers, get map suggestions and see stats.
- **Local mode**: read your own osu! (stable) folder (your Songs, `scores.db`, `collection.db` and `osu!.db`) to see your play history, practice suggestions and a stream overlay.
- **Export**: make a single-file HTML report, a music playlist, a `collection.db` osu! can load, or CSV/JSON files.
- **User mode (optional)**: sign in with *your own* osu! account and *your own* API app to pull your latest scores now and then.

No API keys come with it, it never scrapes, and nothing runs on a server somewhere else. Only user mode talks to osu!, and only when you start it.

![Search page](docs/screenshot-search.png)

## Setup

You need Python 3.10 or newer. Nothing else is required: the app itself has no third-party dependencies.

```bash
cd osu-toolkit
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .                   # add ".[dev]" to also install pytest for the tests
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
osutk pp --stars 6.2 --acc 98.5 --misses 2             # rough pp for a star rating
osutk pp --beatmap 1011 --acc 97                        # rough pp for a map from the dump
osutk recommend --stars 4.5                             # popular maps near 4.5 stars
osutk recommend --pp 250 --acc 98                       # maps worth about 250 pp at 98%
osutk recommend --like 1011                             # maps that feel similar
osutk recommend --user 7                                # for a player in the dump: maps a bit above their top plays that they haven't played
osutk stats
```

You can filter search by: words in the title, artist, mapper or difficulty name, `--artist`, `--title`, `--mapper`, `--mode` (osu, taiko, catch, mania), `--status` (ranked, approved, qualified, loved, pending, wip, graveyard), and minimum and maximum `--stars`, `--bpm`, `--length` (in seconds), `--ar`, `--od`, `--cs` and `--hp`.

### About the pp numbers

pp here is a **rough estimate, not the official number**. It uses a simplified version of the 2014-era pp formula, worked out from the map's star rating, OD, AR, object count, and your accuracy, misses and combo. It splits the star rating evenly into aim and speed and adds an accuracy part. Expect it to be off by about 15 to 30%. Speed-up or harder mods (DT, HR) only count if you give the modded star rating. It only covers osu!standard; taiko, catch and mania show no pp. The exact formula is written out at the top of `src/osutk/pp.py`.

## Local mode (your osu! folder)

Point it at your osu! stable folder (on Windows that's usually `%LOCALAPPDATA%\osu!`):

```bash
osutk scan "C:\Users\you\AppData\Local\osu!"
osutk scan fixtures/osu_install                          # sample data
osutk history                                            # recent plays with accuracy, grade and rough pp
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

Scanning again only re-reads files whose size or modified time changed, so it's quick after the first run. Nothing in your osu! folder is ever changed.

**Practice tools**: "Worth a retry" lists maps you were 1 to 3 misses (or most of the combo) away from a full combo on. "Weakest maps" lists maps you've played at least twice, sorted by your lowest best accuracy. There's also weekly average accuracy, with the change from the week before.

## The local web app

```bash
osutk serve                    # then open http://127.0.0.1:8727
osutk serve --osu-dir "C:\Users\you\AppData\Local\osu!" --open
```

It has pages for search (with a pp calculator for each map), suggestions, stats, your plays, practice, the overlay and exports. It only listens on your own computer (127.0.0.1), refuses requests from other addresses, and the page can't load anything from the internet.

**Stream overlay**: in OBS, add a Browser source with `http://127.0.0.1:8727/overlay`, sized 420 × 140. The background is see-through. It shows your last play and your current session, and checks your `scores.db` every 3 seconds. osu! stable writes a score when a play ends, so the overlay updates after each play, not during it.

A desktop wrapper (Electron or Tauri) isn't included. If you want one, point it at `http://127.0.0.1:8727` after starting `osutk serve`. Nothing else needs to change.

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

Use this only if you want your latest scores from osu! itself. It's built and tested against a fake osu! server, but **it hasn't been tried against the real osu! API yet**.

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

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The tests cover reading and writing `scores.db`, `collection.db` and `osu!.db` (including byte-for-byte round trips and an old 2013-style `osu!.db` entry), `.osu` files (v3, v9 and v14, BPM changes, slider velocity, mania hold notes), the dump importer (escaped text, comments, gzip, tiny read sizes, skipping unchanged files), the pp estimate, suggestions, local scans, exports, the web app, the command line, and user mode's speed limit, saved answers, allowed requests and sign-in checks (all with a fake osu! server).

## Known limits

- pp is a rough estimate (see above), and only for osu!standard.
- osu!lazer isn't supported (it stores data in a different database format). Only osu! stable files are read.
- Star ratings for local maps come from `osu!.db`. A map that's in your Songs folder but not in `osu!.db` yet has no star rating until osu! has seen it.
- `.osu` max combo is worked out from sliders and timing, so it can be off by a little on unusual sliders.
- In imported dumps, max combo comes from `osu_beatmap_difficulty_attribs` if that file is imported, and otherwise it's estimated.
- Importing very large dumps is limited by Python's speed: about 3 million rows a minute on the test machine, so a full scores dump with hundreds of millions of rows takes hours. The smaller "top 1000" or "random" dumps import in seconds to minutes.
- The overlay shows your last finished play, not live gameplay.

## License

MIT, see [LICENSE](LICENSE). osu! is a trademark of ppy Pty Ltd. This project is not affiliated with or endorsed by ppy.
The interface design followed the unslop approach by Damir Sokolovsky (@heydamir, CC BY 4.0).
