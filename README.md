# osu-toolkit

Repository: [github.com/softee-p/osu-slopkit](https://github.com/softee-p/osu-slopkit)

![Built 100% by AI agents](https://img.shields.io/badge/built%20by-100%25%20AI%20agents-ff66aa) ![License: MIT](https://img.shields.io/badge/license-MIT-a1a1a6)

A free, open-source, local-first toolkit for osu! players. It works on your own computer, from files you already have:

- **Exact pp and star rating** in all four modes, with mods (HD, HR, DT, NC, EZ, HT, FL), custom speed, accuracy or exact hit counts. It uses [rosu-pp](https://github.com/MaxOhn/rosu-pp), the same open-source calculator many osu! tools use.
- **Replay analysis**: open your `.osr` replays to see hit errors and unstable rate, which misses were aim and which were tap, a cursor heatmap, and a side-by-side comparison of two plays, on a scrubbable timeline.
- **Offline mode**: load the public data dumps from [data.ppy.sh](https://data.ppy.sh) into a local database, then search maps, get pp numbers, get map suggestions and see stats.
- **Local mode**: read your own osu! (stable) folder (your Songs, Replays, `scores.db`, `collection.db` and `osu!.db`) to see your play history, practice suggestions and a stream overlay.
- **Practice tools**: slower or faster copies of a map (with the audio re-timed by ffmpeg), AR/OD/CS/HP changes, one hard section cut into its own difficulty (picked by you, by note density or by where your replays miss), and drills for your weakest pattern (jumps or streams at a BPM).
- **Progress**: a skill radar, streaks, sessions, tilt warnings in plain words, personal-best alerts and goals.
- **osu!lazer**: lazer replays with lazer accuracy, classic and standardised score and lazer-mode pp, the `files/` folder, `.osz` and `.osk` exports. (lazer's `client.realm` database itself isn't read; see below.)
- **Library tools**: find duplicate and broken maps, clean up your Songs folder, remove backgrounds or videos, and manage collections. Everything is a dry run first, files are moved to a quarantine folder instead of deleted, and `undo` puts them back.
- **Sharing**: cards for a session, a personal best, your skill radar or a replay (SVG or PNG), and a static profile site you can host anywhere. All made on your computer; nothing is uploaded.
- **Live overlay with tosu (optional)**: if you already run [tosu](https://github.com/tosuapp/tosu), the overlay can show live accuracy, combo, pp and misses from it.
- **Insights from small local models**: a star predictor, maps like your best plays, which kind of player you resemble and how likely a new top play is. Trained on the public data.ppy.sh dumps (never the API); the model files ship with the toolkit (34 KB) and run without extra packages.
- **Coach**: your weak spots in plain words from your own scores, replays, radar and drills. Optionally a model you run yourself in [Ollama](https://ollama.com) on your own computer rephrases it; off by default.
- **Tournament helpers**: build a mappool by slots (NM/HD/HR/DT/FM/TB) and a star range from a dump, see pool stats, export it (JSON, CSV, Markdown or a `collection.db`), and seed players from the dump's player stats.
- **Discord Rich Presence (optional)**: show your current map or last play in Discord, through the Discord app on your computer, with your own Discord application id. Off by default.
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

## Practice tools

Make practice copies of any map you have locally. The original files are never changed: each copy is a new `.osu`
in a new folder named `osutk generated - <artist> - <title>` inside your Songs folder (press F5 in song select).
Every copy gets its own difficulty name (so its own MD5) and `BeatmapID: 0`, so it never claims to be a ranked map.

```bash
osutk mapgen <map.osu | md5 | beatmap id> --rate 0.8              # slower, pitch kept (ffmpeg atempo)
osutk mapgen 9100006 --rate 1.2 --no-keep-pitch                   # faster, pitch follows like NC
osutk mapgen 9100006 --rate 1.3 --scale-ar --scale-od             # AR/OD change with speed, like DT
osutk mapgen 9100006 --ar 9.5 --od 8 --cs 4.2 --hp 5              # settings only, same audio
osutk mapgen 9100006 --cut 1:02-1:20                              # one section as its own difficulty
osutk mapgen 9100006 --cut-auto misses --length 20                # the 20 s where your replays miss most
osutk mapgen 9100006 --cut-auto density                           # the densest 20 s
osutk mapgen ... --dry-run                                        # show what would be written
```

- Speed changes rewrite every time in the file (objects, slider/spinner/hold ends, timing points, breaks, preview
  point) and render a new mp3 with ffmpeg (`atempo`, or `rubberband` when your ffmpeg has it; `--no-keep-pitch`
  uses `asetrate` so the pitch moves with the speed). ffmpeg must be installed; without it only non-speed changes work.
- By default AR and OD keep their number at the new speed (so they feel the same in milliseconds of the new song
  time). `--scale-ar`/`--scale-od` give the DT/HT feel instead.
- Background images are copied; videos and storyboards are dropped from copies.

### Drills

`osutk drills` finds your weakest pattern from your replays and points you at sections to practise.

- A **stream** is 5 or more notes in a row, each at most about 1/4 beat apart (≤ 1.15 × beat/4) and less than
  2.2 circle radii apart. A **jump** is 3 or more gaps of about 1/2 beat (0.85 × beat/2 to 1.1 beat) with at least
  2.5 circle radii between notes. BPM is taken from the actual gaps.
- Each miss from replay analysis is placed in the pattern it happened in, and miss rates are counted per pattern
  and 20-BPM band (aim misses and tap misses are kept apart).
- The plan lists sections of that pattern in your maps, closest to that BPM first. `osutk drills --make 3 --rate 0.9`
  cuts them into drill difficulties (slower first is a good way to build up).

### Session goals

`osutk goals add plays 20 --period week`, `goals add avg_acc 97 --period session`, `goals add fc 3 --period day`,
`goals add pp_play 200`, `goals add ur_below 110`, `goals add streak_days 14`. Periods: session, day, week, all.
`osutk goals` shows progress. Goals live in your local database only.

## Progress tracking

`osutk progress [radar|sessions|streaks|tilt|pbs]` and the Progress page. It reads your scores.db plays (pp from
rosu-pp) and adds unstable rate from your replays; replays without a matching score (for example lazer exports)
count as plays too. Days and times use your computer's time zone.

### Progress: how the numbers are made

These are rough guides from your own plays, not official numbers.

- **Sessions.** A new session starts after more than 30 minutes without a play.
- **Streaks.** Days in a row with at least one play. Today or yesterday keeps the current streak alive.
- **Tilt.** Checked inside each session, explained in plain words:
  - accuracy drop: the average of 5 plays in a row falls at least 2.5 points below the session's first 5 plays;
  - retry spike: the same map 4+ times within 15 minutes without beating the first try;
  - timing drift: the last two replays' unstable rate is at least 15% above the first two.
- **Personal bests.** A new best on a map (by pp when the map file is there, else by accuracy) and new overall
  highest-pp plays. Alerts show the last 7 days. The first play on a map is not an alert.
- **Skill radar** (0 to 100 per axis):
  - aim and speed: the weighted top 20 of rosu-pp's aim and speed pp of your plays (weights 0.95^i), on a log scale
    where 400 pp is 100;
  - accuracy: average accuracy mapped 80% → 0 and 100% → 100, averaged with replay UR mapped 250 → 0 and 70 → 100;
  - consistency: 60% from the share of plays with at most one miss, 40% from how tight your accuracy is
    (100 minus 10 × the standard deviation in points);
  - stamina: the longest map you cleared with 94%+ and at most 2 misses (300 s = 100), averaged with how your
    accuracy on maps of 2 minutes and more compares to shorter maps.

## osu!lazer

Honest status, checked in December 2026:

- **client.realm is not read.** It is a Realm database. There is no maintained Python reader (MongoDB deprecated
  the Realm SDKs in 2024) and the file format is an undocumented binary tree, so writing a reader would be guesswork,
  and a Node or .NET bridge is too heavy for this tool. The toolkit only reads its 24-byte header to confirm it.
- **Works:**
  - lazer `.osr` replays (version 30000000+): header, frames and the extra lazer score data (mods with settings,
    full hit statistics, maximum statistics, client version). They also work in the replay pages.
  - lazer accuracy (lazer's own rule: base score of every judgement, slider ends and ticks included), the
    standardised score and the classic score converted from it.
  - pp with rosu-pp's lazer mode (slider ends and ticks counted, mods with settings like DT 1.2x) next to stable pp.
    `osutk pp --file map.osu --lazer --slider-ends N --large-ticks N`.
  - the `files/` hash store: beatmaps and replays are recognised by their content and indexed; replays are matched
    to beatmaps by the beatmap MD5.
  - `.osz` import (`osutk lazer import-osz`, unpacked into a library folder next to the database, with zip-path
    checks) and `.osk` skin inspection.
- **Partly:** maps from the hash store have no audio or background (their file names are only in client.realm),
  so speed-changed copies need an `.osz` export. Scores that were never saved as a replay are only in client.realm.

```bash
osutk lazer scan ~/.local/share/osu        # Windows: %AppData%\osu   macOS: ~/Library/Application Support/osu
osutk lazer replay "exports/player playing Map (Diff).osr"
osutk lazer import-osz "exports/Artist - Title.osz"
osutk lazer skin "exports/My Skin.osk"
osutk lazer info
```

## Library tools

These work on your osu! (stable) folder after `osutk scan`. **Every command is a dry run until you add `--apply`.**

```bash
osutk library scan                 # set folders, duplicates, broken maps, missing backgrounds/videos, empty folders, media size
osutk library dupes                # the same .osu in two places, or the same set in two folders (which one is kept and why)
osutk library broken               # .osu files that don't parse or whose audio file is missing
osutk library cleanup [--broken]   # empty folders and redundant duplicate folders (+ unparsable .osu with --broken)
osutk library strip --videos       # backgrounds and/or videos (--backgrounds, --videos, --match "folder text")
osutk library quarantine           # what's in quarantine
osutk library undo [BATCH] --apply # put a batch back (default: the last one)
osutk library backups              # database backups
osutk library restore collection.db.2026-12-09-101500.bak --apply
```

- **Nothing is deleted.** Files are moved to `osutk quarantine/<date time> <action>/` inside your osu! folder, with a `manifest.json` that lists where each file came from, its size, why it was moved and its SHA-256. `undo` moves them back. If something new is in a file's old place, undo leaves both alone and tells you.
- A duplicate folder is only called **redundant** when every difficulty in it is also in the folder that's kept (same MD5). Folders with extra difficulties are shown but never moved.
- To really free the space, empty the quarantine folder yourself when you're sure.
- osu! notices moved maps when you press F5 in song select or restart it. The toolkit never writes `osu!.db`.

### Collections

```bash
osutk collections list
osutk collections show Warmup
osutk collections create "Stream practice" 9100010 1234567 --apply    # beatmap ids, MD5s or .osu paths
osutk collections rename "Stream practice" Streams --apply
osutk collections add Streams path/to/map.osu --apply
osutk collections remove Streams 9100010 --apply
osutk collections merge Warmup Tourney --into "All practice" [--delete-sources] --apply
osutk collections delete Streams --apply
osutk collections import friends.json --into "From a friend" --apply   # .db, .json ({name: [md5,...]}) or .csv (collection,md5)
osutk collections export my-collections.json                           # .db, .json or .csv; never overwrites without --force
```

Before every write, `collection.db` is copied to `osutk backups/` and the new file is written to a temp file and swapped in, so a crash can't leave half a file. **Close osu! first**: osu! keeps collections in memory and saves its own copy when it closes, which would undo the change. The same tools are on the **Songs and collections** page of the web app, with a preview before every change.

## The local web app

```bash
osutk serve                    # then open http://127.0.0.1:8727
osutk serve --osu-dir "C:\Users\you\AppData\Local\osu!" --open
```

It has pages for search, a **pp calculator** (mods, speed, mode conversion, accuracy or hit counts), suggestions, stats, your plays, **replays**, **progress**, **goals**, the overlay, practice, **drills**, **map tools**, **songs and collections**, **share**, **insights**, **coach**, **tournament**, **osu!lazer** and exports. Pages that write something (goals, generated maps, collections, cleanup) only accept requests from the page itself. It only listens on your own computer (127.0.0.1), refuses requests from other addresses, and the page can't load anything from the internet.

**Stream overlay**: in OBS, add a Browser source with `http://127.0.0.1:8727/overlay`, sized 420 × 140. The background is see-through. It shows your last play and your current session, and checks your `scores.db` every 3 seconds. osu! stable writes a score when a play ends, so the overlay updates after each play, not during it.

**Live overlay with tosu (optional)**: [tosu](https://github.com/tosuapp/tosu) is a separate open-source program that reads live gameplay data; if you already use it, start the toolkit with

```bash
osutk serve --tosu                 # default ws://127.0.0.1:24050/websocket/v2 (tosu's documented v2 WebSocket)
osutk tosu status                  # is tosu running? which map?
osutk tosu watch                   # print live accuracy, combo, pp and misses
```

While you play, the overlay switches to live accuracy, combo, pp and misses, and back to your last saved score in menus. The toolkit only listens to tosu's WebSocket on your own computer (it refuses any other address). It does not read game memory itself and never will; without tosu, everything works as before.

## Sharing

```bash
osutk share radar -o radar.png              # also: session, pb, replay; .svg or .png
osutk share session 1 -o last-but-one.svg   # 0 = latest, 1 = the one before...
osutk share replay 12 -o replay.png         # replay id from `osutk replay list`
osutk share site -o my-osu-site             # profile, plays, sessions, replays and cards pages
```

Cards are 1200 × 630 (the usual size for link previews). SVG needs nothing extra; PNG needs Pillow (`pip install "osu-toolkit[cards]"`). The site is plain HTML and CSS with the cards as files: no scripts, no web fonts, nothing loaded from the internet, so it opens offline and you can put it on any static host (GitHub Pages, Cloudflare, a USB stick). Nothing is uploaded by the toolkit. The **Share** page in the web app previews and downloads the cards and writes the site.

## Insights (small local models)

```bash
osutk ml info                          # the models, where their data came from and how well they did
osutk ml profile                       # which group of players your top plays look like, with percentiles
osutk ml next-pb                       # chance of a new top play in your next 20 plays
osutk ml recommend -k 15               # maps from the imported dump like your best plays, a bit harder, not played yet
osutk ml similar 75 -k 10              # maps like beatmap 75 (md5, beatmap id or .osu path; --from local for your own maps)
osutk ml stars map.osu --mods DT       # star prediction from the map's numbers, next to the exact rosu-pp value
osutk ml profile --user 123 --mode 1   # a player from an imported dump instead of you
```

The models are small on purpose: a one-layer neural net for star rating and taiko pp, a 6-number "map fingerprint" (PCA of BPM, length, AR/OD/CS/HP, note counts and density) for similar maps, k-means groups for the player profile, and logistic regression for the next top play. Predictions run in plain Python. Training needs numpy:

```bash
pip install "osu-toolkit[ml]"
osutk --db dump.sqlite ml train --out my-models          # after osutk import-dump <a data.ppy.sh folder>
OSUTK_MODELS=my-models osutk ml profile                  # your own models win over the shipped ones
```

**Where the shipped models come from.** The standard data.ppy.sh samples are 1–1.3 GB each, too big to train on here, so the shipped models use `2026_12_01_performance_taiko_random_10000` (196 MB). It has the beatmap table for all four modes, but scores and player stats only for taiko. So:

| Model | Data | Result on held-out data |
|---|---|---|
| Star rating, osu! / taiko / catch / mania | real dump beatmaps | off by 0.23 / 0.29 / 0.28 / 0.26 stars on average (guessing the average: 1.39–1.59) |
| Taiko star rating with DT / HR / HT | real dump mod ratings | off by 0.16 / 0.15 / 0.09 stars |
| Taiko pp | real dump, 50,428 scores | median error 9.6 % |
| Map fingerprint, all modes | real dump beatmaps | keeps 91–96 % of the variation |
| Taiko player groups | real dump, 1,667 players | 6 groups, silhouette 0.25 (groups overlap a lot) |
| Taiko next top play | real dump, 1,360 players | AUC 0.79 (0.5 is a coin flip); the size of the next top play is barely better than a fixed guess |
| **osu! player groups and next top play** | **generated fixtures, not real players** | labelled as such in the app and the command line |

Honest notes: on the real taiko data, "maps like my best plays" found the map a player went on to play 8.5 % of the time in the top 50, against 0.7 % for random picks, but plain popularity found it 9.0 % of the time. The fingerprint is useful for "maps like this one"; it doesn't beat popularity at guessing what people play next. For osu!standard, rosu-pp is already exact when you have the `.osu` file, so there's no pp model for it, and its HR/DT star estimates use a fixed factor scaled by the model, which couldn't be checked against real mod ratings in this sample. Train on a standard dump to get real-player standard models.

## Coach

```bash
osutk coach                          # plain words from fixed rules; no model needed
osutk coach --prompt                 # the exact prompt a local model would get
osutk coach --status                 # is Ollama running here, which models
osutk coach --ollama --model llama3.2
osutk serve --coach-ollama llama3.2  # adds a "Rephrase" button to the Coach page
```

The coach reads your radar, sessions and tilt, personal bests, your weakest pattern from the drills, your latest replay analysis and the player-group model, and writes three to five short notes. With `--ollama` it sends those facts and notes to [Ollama](https://github.com/ollama/ollama) (MIT) on `127.0.0.1:11434` and shows the model's rewording. It only talks to your own computer: other addresses and Ollama's cloud models are refused, and if Ollama isn't running you get the rule-based text and the reason. The prompt template is in `coach.py` and on the Coach page.

## Tournament helpers

```bash
osutk tourney pool --slots "NM5 HD3 HR3 DT4 FM2 TB1" --stars 5.0-5.8 --seed 1 -o pool.json -o pool.db
osutk tourney stats pool.json
osutk tourney seed --top 16 --groups 4            # or --players "id,name,..." or --country GR; --method pp
```

The pool builder picks ranked or approved maps (add `--loved`) from the imported dump: stars rise across each slot, one map per beatmap set, at most two per mapper (`--mapper-limit`), 75 s to 5 min (the tiebreaker is longer), and a small preference for well-known maps. HR and DT star ratings come from the star model and are marked with `*`; check them with `osutk pp` on the `.osu` files before you publish a pool. HR maps with big circles and DT maps over 300 BPM are avoided. Seeding ranks players by 60 % total pp and 40 % their top-10 average pp (or by pp alone), and prints the first round of a standard bracket and snake-order groups. The **Tournament** page does the same.

## Discord Rich Presence (optional)

```bash
pip install "osu-toolkit[discord]"
osutk discord --client-id 123456789012345678         # or set OSUTK_DISCORD_CLIENT_ID
osutk serve --discord 123456789012345678              # same, while the web app runs
```

Create your own application at [discord.com/developers/applications](https://discord.com/developers/applications) and use its id; none ships with the toolkit. It uses [pypresence](https://github.com/qwertyquerty/pypresence) (MIT) to talk to the Discord app on your computer through its local connection, shows your last play and session (or the live map while tosu runs) and updates at most every 15 seconds. It's off unless you start it.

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

- The agents work only with local files, generated test data and open-source libraries with permissive licences (rosu-pp-py is MIT, pywebview and NumPy are BSD, pypresence is MIT).
- They never call the osu! API, never scrape osu! pages and never use anyone's keys. The test suite fails if anything tries to connect to another computer.
- Replays and maps used in the tests are generated by the toolkit itself (`osutk make-fixtures`), so the expected answers are known exactly.

If you find something wrong, an issue with a replay or map that shows it is the fastest way to get it fixed. See [AGENTS.md](AGENTS.md) for how the project is laid out.

## Tests

```bash
pip install -e ".[dev]"     # includes Pillow (PNG cards), numpy (model training) and pypresence
pytest
```

The tests cover reading and writing `scores.db`, `collection.db` and `osu!.db` (including byte-for-byte round trips and an old 2013-style `osu!.db` entry), `.osu` files (v3, v9 and v14, BPM changes, slider velocity, mania hold notes), the dump importer (escaped text, comments, gzip, tiny read sizes, skipping unchanged files), pp and star ratings (pinned rosu-pp values with and without mods, custom speed, mode conversion, hit counts, lazer scoring and lazer mods, the labelled fallback), the map generator (timings at every speed, cuts, AR/OD maths, unique names and MD5s, BeatmapID 0, never overwriting, real ffmpeg audio checked by duration), stream/jump detection and misses per pattern, sessions, streaks, tilt, personal bests, the radar and goals, lazer replays, lazer accuracy and classic score, the `files/` store, `.osz` zip-path safety and `.osk`, `.osr` replays (byte-for-byte round trip, frame quirks, life bar, Target Practice), replay analysis against generated replays where the true hit errors and misses are known (NM, HR, DT, mania, taiko, catch), comparison and heatmaps, the library tools (duplicates, broken maps, every collection change with its backup and atomic write, import/export, cleanup and strip moved to quarantine and undone back to the exact same files, undo refusing to overwrite), the tosu client against a fake tosu on 127.0.0.1 (ping, fragmented frames, v1 and v2 messages, refusing non-local addresses), cards (valid SVG, PNG size, same output every time) and the profile site (every link resolves, no scripts or outside URLs), the models (sane metrics on generated data, the same seed giving the same files, plain-Python predictions matching numpy, mode-aware mods, the shipped models loading with honest labels), insights on your plays, the coach with and without a fake Ollama on 127.0.0.1 (and refusing other addresses and cloud models), mappools (slots, one map per set, the mapper limit, every export format), seeding and brackets, Discord presence with a fake Discord client and the 15-second minimum, suggestions, local scans, exports, the web app, the command line, and user mode's speed limit, saved answers, allowed requests and sign-in checks (all with a fake osu! server).

## Known limits

- pp is exact (rosu-pp, stable scoring) only when the `.osu` file is available; otherwise it's the labelled rough fallback, for osu!standard only.
- Replay analysis is complete for osu!standard circles and slider heads; mania and taiko are best effort and catch has no timing analysis (see above).
- osu!lazer's `client.realm` database isn't read (see the osu!lazer section); lazer works through replays, exports and the `files/` folder.
- Speed-changed copies need ffmpeg and the map's audio file.
- The radar, tilt and drill rules are simple heuristics, written out above. They are a guide, not a rating.
- `.osu` max combo is worked out from sliders and timing, so it can be off by a little on unusual sliders.
- In imported dumps, max combo comes from `osu_beatmap_difficulty_attribs` if that file is imported, and otherwise it's estimated.
- Importing very large dumps is limited by Python's speed: about 3 million rows a minute on the test machine, so a full scores dump with hundreds of millions of rows takes hours. The smaller "top 1000" or "random" dumps import in seconds to minutes.
- Without tosu, the overlay shows your last finished play, not live gameplay. Live data needs tosu running.
- Library tools are for osu! stable's Songs folder. lazer stores maps by hash in `files/` and isn't cleaned up.
- The shipped osu!standard player-group and next-top-play models were trained on generated data, and the other player models on taiko players. Run `osutk ml train` on a standard dump for real standard models.
- The recommender doesn't beat plain popularity at guessing what a player plays next (see Insights).
- Pool HR/DT star ratings are model estimates; check important ones with `osutk pp` on the `.osu` file.
- The coach's Ollama text is a rewording by a small local model; the facts and numbers come from the toolkit, but a model can still phrase something wrong.
- Moving maps doesn't update `osu!.db` (the toolkit never writes it); osu! picks it up after F5 or a restart.

## License

MIT, see [LICENSE](LICENSE). osu! is a trademark of ppy Pty Ltd. This project is not affiliated with or endorsed by ppy.
The interface design followed the unslop approach by Damir Sokolovsky (@heydamir, CC BY 4.0).
pp and star ratings: [rosu-pp](https://github.com/MaxOhn/rosu-pp) / [rosu-pp-py](https://github.com/MaxOhn/rosu-pp-py) by MaxOhn (MIT). Desktop window: [pywebview](https://github.com/r0x0r/pywebview) (BSD-3-Clause). Model training: [NumPy](https://numpy.org) (BSD-3-Clause). Discord: [pypresence](https://github.com/qwertyquerty/pypresence) (MIT). Shipped models are trained on the public [data.ppy.sh](https://data.ppy.sh) dumps.
