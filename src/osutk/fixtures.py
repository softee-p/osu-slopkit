"""Generates small synthetic fixtures: .osu files, osu!.db, scores.db, collection.db and a tiny
data.ppy.sh-style .sql dump. Everything is invented; no real beatmap or audio content."""
from __future__ import annotations

import hashlib
import random
import struct
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import legacydb
from .binio import datetime_to_ticks

PLAYER = "fixture_player"


def _osu_v14(title, artist, creator, version, mode, hp, cs, od, ar, timing, objects, breaks=(), bid=0, sid=0):
    lines = ["osu file format v14", "", "[General]", "AudioFilename: audio.wav", "AudioLeadIn: 0", "PreviewTime: 0",
             "Countdown: 0", "SampleSet: Soft", "StackLeniency: 0.7", f"Mode: {mode}", "", "[Editor]", "BeatDivisor: 4", "",
             "[Metadata]", f"Title:{title}", f"TitleUnicode:{title}", f"Artist:{artist}", f"ArtistUnicode:{artist}",
             f"Creator:{creator}", f"Version:{version}", "Source:osu-toolkit fixtures", "Tags:synthetic test",
             f"BeatmapID:{bid}", f"BeatmapSetID:{sid}", "", "[Difficulty]", f"HPDrainRate:{hp}", f"CircleSize:{cs}",
             f"OverallDifficulty:{od}", f"ApproachRate:{ar}", "SliderMultiplier:1.4", "SliderTickRate:1", "",
             "[Events]", "//Background and Video events", "//Break Periods"]
    lines += [f"2,{a},{b}" for a, b in breaks]
    lines += ["", "[TimingPoints]"] + timing + ["", "", "[HitObjects]"] + objects
    return "\r\n".join(lines) + "\r\n"


def easy_map() -> str:
    objs = [f"{64 + i * 40},{192},{1000 + i * 500},{5 if i == 0 else 1},0,0:0:0:0:" for i in range(8)]
    objs.append("100,100,5000,2,0,B|240:100,1,140")          # 1 beat slider: combo 2
    objs.append("100,200,6000,2,0,B|240:200,2,280")          # 2 beats x2: combo 5
    objs.append("256,192,12000,12,0,14000,0:0:0:0:")         # spinner after the break
    return _osu_v14("Metronome Study", "osutk Fixtures", "fixture-bot", "Easy", 0, 3, 3.5, 3, 4,
                    ["1000,500,4,2,0,60,1,0"], objs, breaks=[(8500, 11500)], bid=9100001, sid=900001)


def hard_map() -> str:
    objs = [f"{(i * 37) % 512},{(i * 53) % 384},{1000 + i * 250},1,0,0:0:0:0:" for i in range(16)]
    objs += [f"{(i * 41) % 512},{(i * 29) % 384},{6000 + i * 167},1,0,0:0:0:0:" for i in range(12)]
    objs.append("200,200,9000,2,0,L|300:200,1,210")          # SV 1.5 -> 1 beat: combo 2
    timing = ["1000,500,4,2,0,60,1,0", "6000,333.333333333333,4,2,0,60,1,0", "8900,-66.6666666666667,4,2,0,60,0,0"]
    return _osu_v14("Metronome Study", "osutk Fixtures", "fixture-bot", "Hard", 0, 6, 4.2, 8, 9, timing, objs,
                    bid=9100002, sid=900001)


def classic_map() -> str:
    """An old v3-style file: no ApproachRate, 2-field timing points, sparse sections."""
    objs = [f"{100 + i * 30},150,{2000 + i * 600},1,0" for i in range(10)]
    return "\r\n".join(["osu file format v3", "", "[General]", "AudioFilename: audio.wav", "", "[Metadata]",
                        "Title:Metronome Study", "Artist:osutk Fixtures", "Creator:fixture-bot", "Version:Classic",
                        "", "[Difficulty]", "HPDrainRate:4", "CircleSize:4", "OverallDifficulty:6",
                        "SliderMultiplier:1", "SliderTickRate:2", "", "[TimingPoints]", "2000,600", "",
                        "[HitObjects]"] + objs) + "\r\n"


def mania_map() -> str:
    objs = []
    for i in range(12):
        x = [64, 192, 320, 448][i % 4]
        t = 1000 + i * 300
        objs.append(f"{x},192,{t},128,0,{t + 200}:0:0:0:0:" if i % 3 == 0 else f"{x},192,{t},1,0,0:0:0:0:")
    return _osu_v14("Square Wave", "Test Pattern", "fixture-bot", "Keys", 3, 7, 4, 7, 5,
                    ["1000,300,4,2,0,60,1,0"], objs, bid=9100004, sid=900002)


def _silent_wav(path: Path, seconds=0.25):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))


def _sqlq(v):
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    s = str(v).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
    return f"'{s}'"


def _dump(table: str, cols: list[tuple[str, str]], rows: list[list], split: int = 0) -> str:
    out = ["-- MySQL dump 10.13  Distrib 8.0 (synthetic osu-toolkit fixture)", "--",
           f"-- Table structure for table `{table}`", "--", "",
           "/*!40101 SET @saved_cs_client     = @@character_set_client */;",
           f"DROP TABLE IF EXISTS `{table}`;", f"CREATE TABLE `{table}` ("]
    out.append(",\n".join([f"  `{c}` {t}" for c, t in cols] + [f"  PRIMARY KEY (`{cols[0][0]}`)",
                                                                  f"  KEY `idx_{cols[1][0]}` (`{cols[1][0]}`,`{cols[0][0]}`)"]))
    out += [") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci ROW_FORMAT=COMPRESSED;", "",
            f"LOCK TABLES `{table}` WRITE;", f"/*!40000 ALTER TABLE `{table}` DISABLE KEYS */;"]
    chunks = [rows[:split], rows[split:]] if split else [rows]
    for ch in chunks:
        if ch:
            out.append(f"INSERT INTO `{table}` VALUES " + ",".join("(" + ",".join(_sqlq(v) for v in r) + ")" for r in ch) + ";")
    out += [f"/*!40000 ALTER TABLE `{table}` ENABLE KEYS */;", "UNLOCK TABLES;", "# trailing hash comment", ""]
    return "\n".join(out)


ARTISTS = ["Fixture Ensemble", "Null Pointer Choir", "O'Brien & the Escapes", "Back\\slash Unit",
           "Ångström Collective", "Semi;colon Society", "The Metronomes", "Quiet Hours",
           "Delta Time", "Offset Club", "Hit Window", "Slider Tick"]
TITLES = ["Practice Loop", "Night Shift (Extended)", "It's Fine", "Path C:\\Songs", "Lumière", "Stop; Go",
          "Four on the Floor", "Low Tide", "Frame Pacing", "Late by 5ms", "Great Timing", "Repeat Arrow"]
CREATORS = ["mapper_alpha", "mapper_beta", "mapper_gamma", "mapper_delta"]
DIFFS = [("Normal", 2.1), ("Hard", 3.6), ("Insane", 5.2)]


SET_COLS = [
        ("beatmapset_id", "mediumint unsigned NOT NULL AUTO_INCREMENT"), ("user_id", "int unsigned NOT NULL DEFAULT '0'"),
        ("artist", "varchar(80) NOT NULL DEFAULT ''"), ("title", "varchar(80) NOT NULL DEFAULT ''"),
        ("creator", "varchar(80) NOT NULL DEFAULT ''"), ("source", "varchar(200) DEFAULT NULL"),
        ("tags", "varchar(1000) NOT NULL DEFAULT ''"), ("bpm", "float NOT NULL DEFAULT '60'"),
        ("approved", "tinyint NOT NULL DEFAULT '0'"), ("play_count", "int unsigned NOT NULL DEFAULT '0'"),
        ("submit_date", "timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP")]
MAP_COLS_SQL = [
        ("beatmap_id", "mediumint unsigned NOT NULL AUTO_INCREMENT"), ("beatmapset_id", "mediumint unsigned DEFAULT NULL"),
        ("user_id", "int unsigned NOT NULL DEFAULT '0'"), ("filename", "varchar(150) DEFAULT NULL"),
        ("checksum", "varchar(32) CHARACTER SET latin1 DEFAULT NULL"), ("version", "varchar(80) NOT NULL DEFAULT ''"),
        ("total_length", "mediumint unsigned NOT NULL DEFAULT '0'"), ("hit_length", "mediumint unsigned NOT NULL DEFAULT '0'"),
        ("countTotal", "smallint unsigned NOT NULL DEFAULT '0'"), ("countNormal", "smallint unsigned NOT NULL DEFAULT '0'"),
        ("countSlider", "smallint unsigned NOT NULL DEFAULT '0'"), ("countSpinner", "smallint unsigned NOT NULL DEFAULT '0'"),
        ("diff_drain", "float unsigned NOT NULL DEFAULT '0'"), ("diff_size", "float unsigned NOT NULL DEFAULT '0'"),
        ("diff_overall", "float unsigned NOT NULL DEFAULT '0'"), ("diff_approach", "float unsigned NOT NULL DEFAULT '0'"),
        ("playmode", "tinyint unsigned NOT NULL DEFAULT '0'"), ("approved", "tinyint NOT NULL DEFAULT '0'"),
        ("last_update", "timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP"), ("difficultyrating", "float NOT NULL DEFAULT '0'"),
        ("playcount", "int unsigned NOT NULL DEFAULT '0'"), ("passcount", "int unsigned NOT NULL DEFAULT '0'"),
        ("bpm", "float DEFAULT NULL"), ("deleted_at", "timestamp NULL DEFAULT NULL")]
USER_COLS = [
        ("user_id", "int unsigned NOT NULL"), ("username", "varchar(32) NOT NULL"), ("user_warnings", "tinyint NOT NULL DEFAULT '0'"),
        ("user_type", "tinyint NOT NULL DEFAULT '0'")]
SCORE_COLS = [
        ("score_id", "bigint unsigned NOT NULL AUTO_INCREMENT"), ("beatmap_id", "mediumint unsigned NOT NULL DEFAULT '0'"),
        ("user_id", "int unsigned NOT NULL"), ("score", "int NOT NULL DEFAULT '0'"), ("maxcombo", "smallint unsigned NOT NULL DEFAULT '0'"),
        ("rank", "enum('A','B','C','D','S','SH','X','XH') NOT NULL"), ("count50", "smallint unsigned NOT NULL DEFAULT '0'"),
        ("count100", "smallint unsigned NOT NULL DEFAULT '0'"), ("count300", "smallint unsigned NOT NULL DEFAULT '0'"),
        ("countmiss", "smallint unsigned NOT NULL DEFAULT '0'"), ("countgeki", "smallint unsigned NOT NULL DEFAULT '0'"),
        ("countkatu", "smallint unsigned NOT NULL DEFAULT '0'"), ("perfect", "tinyint unsigned NOT NULL DEFAULT '0'"),
        ("enabled_mods", "smallint unsigned NOT NULL DEFAULT '0'"), ("date", "timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        ("pp", "float DEFAULT NULL"), ("replay", "tinyint unsigned NOT NULL DEFAULT '0'"), ("hidden", "tinyint NOT NULL DEFAULT '0'"),
        ("country_acronym", "char(2) NOT NULL DEFAULT ''")]
STATS_COLS = [
        ("user_id", "int unsigned NOT NULL"), ("count300", "int NOT NULL DEFAULT '0'"), ("count100", "int NOT NULL DEFAULT '0'"),
        ("rank_score", "float unsigned NOT NULL"), ("rank_score_index", "int unsigned NOT NULL"),
        ("accuracy_new", "float unsigned NOT NULL"), ("playcount", "mediumint NOT NULL"),
        ("country_acronym", "char(2) NOT NULL DEFAULT ''"), ("level", "float unsigned NOT NULL DEFAULT '0'")]


def make_dump(out: Path, seed: int = 7) -> None:
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    sets, maps = [], []
    for i in range(12):
        sid = 100 + i
        bpm = rng.choice([120, 150, 174, 180, 200, 222])
        sets.append([sid, 2 + i % 4, ARTISTS[i], TITLES[i], CREATORS[i % 4], "fixture source\nline two" if i == 3 else None,
                     "synthetic fixture", float(bpm), 1 if i < 9 else 4, rng.randint(100, 9000), "2024-01-0%d 12:00:00" % (1 + i % 9)])
        for j, (name, base) in enumerate(DIFFS):
            bid = 1000 + i * 10 + j
            stars = round(base + rng.uniform(-0.4, 0.9) + (i % 3) * 0.3, 2)
            length = rng.randint(90, 300)
            circles, sliders, spinners = rng.randint(150, 700), rng.randint(50, 300), rng.randint(0, 3)
            od = round(min(10, 4 + j * 2 + rng.uniform(-0.5, 0.8)), 1)
            ar = round(min(10, 5 + j * 2 + rng.uniform(-0.3, 0.8)), 1)
            mode = 3 if i == 11 else 0
            maps.append([bid, sid, 2 + i % 4, f"{ARTISTS[i]} - {TITLES[i]} ({CREATORS[i % 4]}) [{name}].osu",
                         hashlib.md5(f"fixture-{bid}".encode()).hexdigest(), name, length, length - rng.randint(0, 15),
                         circles + sliders + spinners, circles, sliders, spinners, round(rng.uniform(3, 7), 1),
                         round(rng.uniform(3, 5), 1), od, ar, mode, 1 if i < 9 else 4, "2024-02-01 00:00:00", stars,
                         rng.randint(1000, 500000), rng.randint(100, 50000), float(sets[-1][7]), None])
    maps[5][-1] = "2024-03-01 00:00:00"  # one deleted map, must be excluded
    (out / "osu_beatmapsets.sql").write_text(_dump("osu_beatmapsets", SET_COLS, sets, split=6), "utf-8")
    (out / "osu_beatmaps.sql").write_text(_dump("osu_beatmaps", MAP_COLS_SQL, maps, split=20), "utf-8")
    users = [(2, "fixture_alpha", "GR"), (3, "fixture_beta", "DE"), (4, "fixture_gamma", "JP"),
             (5, "fixture_delta", "US"), (6, "fixture_eps", "BR"), (7, "fixture_zeta", "KR")]
    (out / "sample_users.sql").write_text(_dump("sample_users", USER_COLS, [[u, n, 0, 0] for u, n, _ in users]), "utf-8")
    from .pp import pp_for_map
    std_maps = [m for m in maps if m[16] == 0 and m[-1] is None]
    scores, sid_ = [], 5000000
    for u, _n, cc in users:
        skill = 0.55 + 0.08 * u
        for m in rng.sample(std_maps, 12):
            stars, circles, sliders, spinners = m[19], m[9], m[10], m[11]
            if stars > skill * 6.5:
                continue
            total = circles + sliders + spinners
            miss = rng.choice([0, 0, 0, 1, 2, 5])
            n100 = rng.randint(0, total // 15)
            n50 = rng.randint(0, 3)
            n300 = max(0, total - n100 - n50 - miss)
            acc = (300 * n300 + 100 * n100 + 50 * n50) / (300 * total)
            maxc = circles + 2 * sliders + spinners
            combo = maxc if miss == 0 else rng.randint(maxc // 4, maxc - 1)
            est = pp_for_map({"stars": stars, "mode": 0, "od": m[14], "ar": m[15], "circles": circles, "sliders": sliders,
                              "spinners": spinners, "max_combo": maxc}, acc=acc, misses=miss, combo=combo)
            rank = legacydb.grade(0, n300, n100, n50, 0, 0, miss)
            sid_ += 1
            scores.append([sid_, m[0], u, rng.randint(100000, 9000000), combo, rank, n50, n100, n300, miss, 0, 0,
                           int(miss == 0), rng.choice([0, 0, 8, 64, 72, 16]), "2024-0%d-1%d 18:00:00" % (rng.randint(3, 9), rng.randint(0, 9)),
                           round(est["pp"], 3), 0, 0, cc])
    (out / "osu_scores_high.sql").write_text(_dump("osu_scores_high", SCORE_COLS, scores, split=len(scores) // 2), "utf-8")
    stats = []
    for u, _n, cc in users:
        mine = sorted((s[15] for s in scores if s[2] == u), reverse=True)
        total_pp = round(sum(p * 0.95 ** i for i, p in enumerate(mine)), 2)
        stats.append([u, rng.randint(10000, 900000), rng.randint(1000, 90000), total_pp, 0, round(rng.uniform(92, 99.5), 4),
                      rng.randint(500, 40000), cc, round(rng.uniform(40, 101), 3)])
    stats.sort(key=lambda r: -r[3])
    for i, r in enumerate(stats):
        r[4] = i + 1
    (out / "osu_user_stats.sql").write_text(_dump("osu_user_stats", STATS_COLS, stats), "utf-8")


def make_install(out: Path) -> dict:
    """Builds a tiny fake osu! stable folder: Songs/, osu!.db, scores.db, collection.db."""
    out.mkdir(parents=True, exist_ok=True)
    a = out / "Songs" / "900001 osutk Fixtures - Metronome Study"
    b = out / "Songs" / "900002 Test Pattern - Square Wave"
    a.mkdir(parents=True, exist_ok=True)
    b.mkdir(parents=True, exist_ok=True)
    files = {
        "easy": (a / "osutk Fixtures - Metronome Study (fixture-bot) [Easy].osu", easy_map()),
        "hard": (a / "osutk Fixtures - Metronome Study (fixture-bot) [Hard].osu", hard_map()),
        "classic": (a / "osutk Fixtures - Metronome Study (fixture-bot) [Classic].osu", classic_map()),
        "mania": (b / "Test Pattern - Square Wave (fixture-bot) [Keys].osu", mania_map()),
    }
    md5 = {}
    for k, (p, text) in files.items():
        data = text.encode("utf-8")
        p.write_bytes(data)
        md5[k] = hashlib.md5(data).hexdigest()
    _silent_wav(a / "audio.wav")
    _silent_wav(b / "audio.wav")

    stars = {"easy": 1.82, "hard": 4.61, "classic": 2.93, "mania": 2.35}
    meta = {"easy": ("Easy", 8, 2, 1, 4, 3.5, 3, 3, 9100001, 900001, 0, a.name),
            "hard": ("Hard", 28, 1, 0, 9, 4.2, 6, 8, 9100002, 900001, 0, a.name),
            "classic": ("Classic", 10, 0, 0, 6, 4, 4, 6, 0, 900001, 0, a.name),
            "mania": ("Keys", 8, 4, 0, 5, 4, 7, 7, 9100004, 900002, 3, b.name)}
    maps = []
    for k, (ver, nc, ns, nsp, ar, cs, hp, od, bid, sid, mode, folder) in meta.items():
        modename = legacydb.MODES[mode]
        maps.append({"artist": "osutk Fixtures" if mode == 0 else "Test Pattern", "artist_unicode": None,
                     "title": "Metronome Study" if mode == 0 else "Square Wave", "title_unicode": None,
                     "creator": "fixture-bot", "version": ver, "audio_file": "audio.wav", "md5": md5[k],
                     "osu_file": files[k][0].name, "status": 4 if k != "classic" else 2, "circles": nc, "sliders": ns,
                     "spinners": nsp, "ar": ar, "cs": cs, "hp": hp, "od": od, "slider_velocity": 1.4,
                     "stars": {modename: {0: stars[k], 64: round(stars[k] * 1.4, 2)}}, "drain_s": 10, "total_ms": 14000,
                     "timing_points": [(500.0, 1000.0, True)], "difficulty_id": bid, "beatmapset_id": sid,
                     "mode": mode, "folder": folder, "unplayed": False, "grades": [9, 9, 9, 9]})
    maps.append({"artist": "Ghost Entry", "title": "Only In osu!.db", "creator": "fixture-bot", "version": "Gone",
                 "audio_file": "missing.mp3", "md5": "0" * 32, "osu_file": "gone.osu", "status": 7, "stars": {"osu": {0: 3.3}},
                 "folder": "999 Ghost Entry - Only In osu!.db", "mode": 0, "ar": 8, "od": 7, "cs": 4, "hp": 5,
                 "circles": 300, "sliders": 100, "spinners": 1})
    (out / "osu!.db").write_bytes(legacydb.write_osudb(legacydb.OsuDb(20250108, 2, True, 0, PLAYER, maps, 4)))

    base = datetime(2026, 10, 5, 19, 0, tzinfo=timezone.utc)
    plan = [  # (map, days, n300, n100, n50, miss, combo, mods)
        ("easy", 0, 12, 2, 0, 1, 9, 0), ("easy", 1, 14, 1, 0, 0, 16, 0), ("hard", 2, 20, 6, 1, 2, 18, 0),
        ("hard", 8, 24, 4, 0, 1, 26, 0), ("hard", 9, 25, 3, 0, 1, 28, 8), ("classic", 10, 8, 2, 0, 0, 10, 0),
        ("classic", 15, 7, 2, 1, 0, 10, 0), ("hard", 16, 27, 2, 0, 1, 22, 64), ("easy", 22, 15, 0, 0, 0, 16, 8),
        ("classic", 23, 9, 1, 0, 0, 10, 0), ("hard", 29, 26, 2, 0, 1, 24, 0), ("easy", 30, 13, 2, 0, 0, 16, 1 << 23),
    ]
    max_combo = {"easy": 16, "hard": 30, "classic": 10}
    scores = []
    for i, (k, days, n300, n100, n50, miss, combo, mods) in enumerate(plan):
        ts = datetime_to_ticks(base + timedelta(days=days, minutes=7 * i))
        scores.append(legacydb.Score(0, 20240820, md5[k], PLAYER, hashlib.md5(f"replay{i}".encode()).hexdigest(),
                                     n300, n100, n50, 0, 0, miss, 50000 * (n300 + 1), combo, miss == 0 and combo >= max_combo[k],
                                     mods, ts, 0, 0.93 if mods & (1 << 23) else None))
    for i, (geki, n300, katu, n100, miss) in enumerate([(5, 4, 2, 1, 0), (7, 3, 1, 1, 0), (8, 4, 0, 0, 0)]):
        ts = datetime_to_ticks(base + timedelta(days=5 + i * 9, hours=1))
        scores.append(legacydb.Score(3, 20240820, md5["mania"], PLAYER, hashlib.md5(f"mania{i}".encode()).hexdigest(),
                                     n300, n100, 0, geki, katu, miss, 700000 + i * 50000, 12, miss == 0, 0, ts, 0))
    (out / "scores.db").write_bytes(legacydb.write_scores(20240820, scores))
    (out / "collection.db").write_bytes(legacydb.write_collections(20240820, [
        legacydb.Collection("Warmup", [md5["easy"], md5["classic"]]),
        legacydb.Collection("Practice: consistency", [md5["hard"], md5["mania"], "f" * 32]),
    ]))
    return md5


def make_all(out: Path) -> dict:
    out = Path(out)
    md5 = make_install(out / "osu_install")
    make_replays(out / "osu_install")
    make_dump(out / "dump")
    make_season(out / "osu_season")
    make_lazer(out / "lazer")
    make_library(out / "osu_library")
    make_ml_dump(out / "ml_dump")
    return md5


# ---------------------------------------------------------------- replays (generated)
import math as _math

from .binio import datetime_to_ticks as _ticks


def replay_map() -> str:
    """A 64-object osu!standard map for replay analysis: circles on a loop, every 4th a short slider."""
    objs = []
    for i in range(64):
        a = i * 2 * _math.pi / 16
        x, y = int(256 + 150 * _math.cos(a)), int(192 + 110 * _math.sin(a))
        t = 1000 + round(i * 1000 / 6)  # 180 BPM 1/2 notes
        if i % 4 == 3:
            objs.append(f"{x},{y},{t},2,0,L|{x + 40}:{y},1,40")
        else:
            objs.append(f"{x},{y},{t},{5 if i == 0 else 1},0,0:0:0:0:")
    objs.append(f"256,192,{1000 + round(64 * 1000 / 6) + 200},12,0,{1000 + round(64 * 1000 / 6) + 1700},0:0:0:0:")
    return _osu_v14("Replay Study", "osutk Fixtures", "fixture-bot", "Analysis", 0, 5, 4, 7, 9,
                    ["1000,333.333333333333,4,2,0,60,1,0"], objs, bid=9100005, sid=900003)


def _windows(od):
    return 80 - 6 * od, 140 - 8 * od, 200 - 10 * od


def make_std_replay(map_text: str, player: str, mu: float, sigma: float, seed: int, aim_miss=(), tap_no_press=(),
                    tap_late=(), mods: int = 0, days: int = 0):
    """Simulates a player. Returns (Replay, truth) where truth lists the planted errors and misses."""
    from .osufile import parse_osu
    from .replay import Frame, Replay
    rng = random.Random(seed)
    bm = parse_osu(map_text.encode("utf-8"))
    od, cs = bm.od, bm.cs
    if mods & 16:
        od, cs = min(10, od * 1.4), min(10, cs * 1.3)
    w300, w100, w50 = _windows(od)
    radius = 54.4 - 4.48 * cs
    objs = [h for h in bm.hit_objects if h.kind != "spinner"]
    keyframes, presses, truth = [(0, 256.0, 192.0)], [], {"errors": [], "aim": [], "tap": [], "counts": {"300": 0, "100": 0, "50": 0, "miss": 0}}
    idx_of = {id(h): i for i, h in enumerate(bm.hit_objects)}

    def kf(t, x, y):
        if t <= keyframes[-1][0]:
            t = keyframes[-1][0] + 4
        keyframes.append((t, x, y))
        return t

    key = 1
    for h in objs:
        i = idx_of[id(h)]
        x, y = float(h.x), float(384 - h.y if mods & 16 else h.y)
        if i in aim_miss:
            x += radius * 2.2
        arrive = kf(h.time - 60, x + rng.uniform(-2, 2), y + rng.uniform(-2, 2))
        stay = h.time + (155 if i in tap_late else 70)
        if i in tap_no_press:
            kf(stay, x, y)
            truth["tap"].append(i)
            truth["counts"]["miss"] += 1
            continue
        if i in tap_late:
            err = 150
        else:
            err = max(-55, min(65, round(rng.gauss(mu, sigma))))
            err = max(err, arrive - h.time + 1)
        kf(stay, x + rng.uniform(-2, 2), y + rng.uniform(-2, 2))
        presses.append((h.time + err, key))
        key = 2 if key == 1 else 1
        if i in tap_late:
            truth["tap"].append(i)
            truth["counts"]["miss"] += 1
        elif i in aim_miss:
            truth["aim"].append(i)
            truth["counts"]["miss"] += 1
        else:
            truth["errors"].append(err)
            truth["counts"]["300" if abs(err) <= w300 else "100" if abs(err) <= w100 else "50"] += 1
    end = bm.hit_objects[-1].end_time + 300
    kf(end, 256.0, 192.0)

    def pos(t):
        for (t0, x0, y0), (t1, x1, y1) in zip(keyframes, keyframes[1:]):
            if t0 <= t <= t1:
                k = (t - t0) / (t1 - t0) if t1 > t0 else 0
                return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
        return keyframes[-1][1], keyframes[-1][2]

    holds = [(t, t + 50, 5 if k == 1 else 10) for t, k in presses]
    times = sorted(set(list(range(0, end, 16)) + [t for t, _, _ in holds] + [e for _, e, _ in holds]))
    frames = [Frame(0, 256, -500, 0, 0), Frame(-1, 256, -500, 0, -1)]
    prev_t = -1
    for t in times:
        keys = 0
        for s, e, k in holds:
            if s <= t < e:
                keys |= k
        x, y = pos(t)
        frames.append(Frame(t - prev_t, round(x, 4), round(y, 4), keys, t))
        prev_t = t
    c = truth["counts"]
    rp = Replay(0, 20240820, hashlib.md5(map_text.encode("utf-8")).hexdigest(), player,
                hashlib.md5(f"{player}{seed}".encode()).hexdigest(), c["300"], c["100"], c["50"], 0, 0, c["miss"],
                12345 * c["300"], 40, c["miss"] == 0, mods, "0|1,4000|0.92,8000|0.85,12000|0.9,",
                _ticks(datetime(2026, 10, 20, 20, 0, tzinfo=timezone.utc) + timedelta(days=days)), frames,
                0, None, 7_654_321)
    return rp, truth


def make_mania_replay(map_text: str, player: str, seed: int, miss=(5,)):
    from .osufile import parse_osu
    from .replay import Frame, Replay
    rng = random.Random(seed)
    bm = parse_osu(map_text.encode("utf-8"))
    keys = int(round(bm.cs))
    events, errors = [], []
    for i, h in enumerate(bm.hit_objects):
        if i in miss:
            continue
        col = min(keys - 1, int(h.x * keys / 512))
        err = round(rng.gauss(3, 10))
        errors.append(err)
        end = max(h.end_time, h.time) + 40
        events.append((h.time + err, end + err, col))
    times = sorted({t for s, e, _ in events for t in (s, e)} | set(range(0, bm.hit_objects[-1].end_time + 300, 50)))
    frames, prev = [], 0
    for t in times:
        mask = 0
        for s, e, col in events:
            if s <= t < e:
                mask |= 1 << col
        frames.append(Frame(t - prev, float(mask), 0.0, 0, t))
        prev = t
    rp = Replay(3, 20240820, hashlib.md5(map_text.encode("utf-8")).hexdigest(), player,
                hashlib.md5(f"mania{seed}".encode()).hexdigest(), len(errors), 0, 0, 0, 0, len(miss), 900000, 8,
                False, 0, "", _ticks(datetime(2026, 10, 21, 20, 0, tzinfo=timezone.utc)), frames, 0, None, 99)
    return rp, {"errors": errors, "miss": list(miss)}


def make_replays(install: Path) -> dict:
    from .replay import write_osr
    songs = install / "Songs" / "900003 osutk Fixtures - Replay Study"
    songs.mkdir(parents=True, exist_ok=True)
    text = replay_map()
    (songs / "osutk Fixtures - Replay Study (fixture-bot) [Analysis].osu").write_bytes(text.encode("utf-8"))
    _silent_wav(songs / "audio.wav")
    out = install / "Replays"
    out.mkdir(parents=True, exist_ok=True)
    a, ta = make_std_replay(text, PLAYER, mu=4, sigma=12, seed=1, aim_miss=(20,), tap_no_press=(41,), tap_late=(52,))
    b, tb = make_std_replay(text, "fixture_rival", mu=-6, sigma=20, seed=2, aim_miss=(9, 33), days=1)
    (out / "fixture_player - osutk Fixtures - Replay Study [Analysis] (2026-10-20) Osu.osr").write_bytes(write_osr(a))
    (out / "fixture_rival - osutk Fixtures - Replay Study [Analysis] (2026-10-21) Osu.osr").write_bytes(write_osr(b))
    m, tm = make_mania_replay(mania_map(), PLAYER, seed=3)
    (out / "fixture_player - Test Pattern - Square Wave [Keys] (2026-10-21) OsuMania.osr").write_bytes(write_osr(m))
    return {"a": ta, "b": tb, "mania": tm}


# ---------------------------------------------------------------- Phase 2: patterns, a season of plays, lazer
def tone_wav(path: Path, seconds: float = 3.0, freq: float = 440.0, rate: int = 22050):
    """A short sine tone (so audio speed changes can be measured)."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * _math.sin(2 * _math.pi * freq * i / rate)))
                               for i in range(int(rate * seconds))))


def pattern_map() -> str:
    """180 BPM osu!standard map with known patterns, repeated 3 times:
    a 16-note 1/4 stream (25 px spacing), then 12 jumps at 1/2 (300+ px spacing)."""
    beat = 1000 / 3
    objs, t = [], 1000.0
    for rep in range(3):
        for i in range(16):  # stream
            a = i * _math.pi / 10
            x, y = int(256 + 80 * _math.cos(a)), int(192 + 80 * _math.sin(a))
            objs.append(f"{x},{y},{round(t)},{5 if i == 0 else 1},0,0:0:0:0:")
            t += beat / 4
        t += beat
        corners = [(96, 96), (416, 288), (416, 96), (96, 288)]
        for i in range(12):  # jumps
            x, y = corners[i % 4]
            objs.append(f"{x},{y},{round(t)},{5 if i == 0 else 1},0,0:0:0:0:")
            t += beat / 2
        t += beat * 2
    return _osu_v14("Pattern Lab", "osutk Fixtures", "fixture-bot", "Drills", 0, 5, 4, 8, 9,
                    ["1000,333.333333333333,4,2,0,60,1,0"], objs, bid=9100006, sid=900004)


def endurance_map() -> str:
    """A long (about 2:40) 160 BPM map of 1/2 notes with 1/4 bursts: stamina material."""
    beat = 60000 / 160
    objs, t = [], 1000.0
    for bar in range(200):
        for i in range(4):
            a = (bar * 4 + i) * 0.7
            x, y = int(256 + 160 * _math.cos(a)), int(192 + 120 * _math.sin(a))
            objs.append(f"{x},{y},{round(t)},{5 if i == 0 else 1},0,0:0:0:0:")
            t += beat / 2
        if bar % 4 == 3:
            for i in range(4):
                objs.append(f"{256 + i * 12},{192 + i * 6},{round(t)},1,0,0:0:0:0:")
                t += beat / 4
    return _osu_v14("Long Haul", "osutk Fixtures", "fixture-bot", "Endurance", 0, 5, 4, 7, 8,
                    [f"1000,{beat},4,2,0,60,1,0"], objs, bid=9100007, sid=900005)


def _map_objects(text: str) -> int:
    from .osufile import parse_osu
    bm = parse_osu(text.encode("utf-8"))
    return len(bm.hit_objects), bm.max_combo()


def make_season(out: Path, end: datetime | None = None, seed: int = 42) -> dict:
    """A fake osu! folder with about six weeks of plays for progress tracking and drills:
    steady improvement, PBs, one tilted session (dropping accuracy and a retry spike), and replays
    on the pattern map whose misses sit on the jumps (so the weakest pattern is "jumps")."""
    from .replay import write_osr
    rng = random.Random(seed)
    out = Path(out)
    end = end or datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc)
    sets = {
        "pattern": ("900004 osutk Fixtures - Pattern Lab", "osutk Fixtures - Pattern Lab (fixture-bot) [Drills].osu", pattern_map()),
        "endurance": ("900005 osutk Fixtures - Long Haul", "osutk Fixtures - Long Haul (fixture-bot) [Endurance].osu", endurance_map()),
        "analysis": ("900003 osutk Fixtures - Replay Study", "osutk Fixtures - Replay Study (fixture-bot) [Analysis].osu", replay_map()),
        "hard": ("900001 osutk Fixtures - Metronome Study", "osutk Fixtures - Metronome Study (fixture-bot) [Hard].osu", hard_map()),
        "easy": ("900001 osutk Fixtures - Metronome Study", "osutk Fixtures - Metronome Study (fixture-bot) [Easy].osu", easy_map()),
    }
    md5, info = {}, {}
    for k, (folder, fn, text) in sets.items():
        d = out / "Songs" / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / fn).write_bytes(text.encode("utf-8"))
        if not (d / "audio.wav").exists():
            tone_wav(d / "audio.wav", 3.0)
        md5[k] = hashlib.md5(text.encode("utf-8")).hexdigest()
        info[k] = _map_objects(text)
    replays_dir = out / "Replays"
    replays_dir.mkdir(parents=True, exist_ok=True)
    start = end - timedelta(days=41)
    scores = []

    def add(k, when, n100, n50, miss, combo=None, mods=0, rmd5=None):
        total, maxc = info[k]
        n300 = max(0, total - n100 - n50 - miss)
        combo = combo if combo is not None else (maxc if miss == 0 else max(1, int(maxc * rng.uniform(0.25, 0.8))))
        scores.append(legacydb.Score(0, 20240820, md5[k], PLAYER, rmd5 or hashlib.md5(f"s{len(scores)}".encode()).hexdigest(),
                                     n300, n100, n50, 0, 0, miss, 10000 * n300 + 3000 * n100, combo,
                                     miss == 0 and combo >= maxc, mods, datetime_to_ticks(when), 0))

    day = 0
    while day <= 41:
        d0 = start + timedelta(days=day)
        if day in (12, 13, 26) or (day % 9 == 8):  # rest days break streaks
            day += 1
            continue
        skill = day / 41  # 0 -> 1 over the season
        n_plays = rng.randint(2, 5)
        t = d0.replace(hour=11, minute=0) + timedelta(minutes=rng.randint(0, 40))
        for _ in range(n_plays):
            k = rng.choice(["hard", "analysis", "pattern", "easy", "hard", "endurance"] if day > 10 else ["easy", "hard", "analysis", "endurance"])
            total = info[k][0]
            miss_p = max(0.0, 0.05 - 0.035 * skill) * (1.6 if k == "endurance" else 1)
            miss = sum(1 for _ in range(total) if rng.random() < miss_p)
            n100 = sum(1 for _ in range(total) if rng.random() < 0.09 - 0.05 * skill)
            add(k, t, n100, 0, miss)
            t += timedelta(minutes=rng.randint(3, 9))
        if day == 6:  # a second session the same day, after a long gap
            t += timedelta(hours=3)
            for _ in range(3):
                add("easy", t, 1, 0, 0)
                t += timedelta(minutes=4)
        day += 1
    # the tilted session, two days before the end
    t = (end - timedelta(days=2)).replace(hour=12, minute=0)
    for n100, miss in [(1, 0), (2, 0), (1, 0), (2, 1), (2, 0), (3, 1)]:
        add("hard", t, n100, 0, miss)
        t += timedelta(minutes=5)
    for n100, miss in [(4, 2), (5, 2), (5, 3), (6, 3), (6, 4)]:  # retry spike on one map, getting worse
        add("analysis", t, n100 + 3, 1, miss)
        t += timedelta(minutes=2)
    for n100, miss in [(6, 3), (7, 3), (7, 4)]:
        add("hard", t, n100, 1, miss)
        t += timedelta(minutes=4)
    # replays on the pattern map: aim misses on jumps, a tap miss in a stream; UR improves over time
    from .osufile import parse_osu
    pbm = parse_osu(pattern_map().encode("utf-8"))
    pats = __import__("osutk.drills", fromlist=["find_patterns"]).find_patterns(pbm)
    jumps = [i for p in pats if p["kind"] == "jump" for i in range(p["first"], p["last"] + 1)]
    streams = [i for p in pats if p["kind"] == "stream" for i in range(p["first"], p["last"] + 1)]
    truths = []
    for j in range(6):
        when = start.replace(hour=0) + timedelta(days=14 + j * 5, hours=12, minutes=30)
        aim = tuple(rng.sample(jumps, 4 - j // 2))
        tap = (rng.choice(streams),) if j % 2 == 0 else ()
        rp, truth = make_std_replay(pattern_map(), PLAYER, mu=3, sigma=22 - j * 2, seed=100 + j, aim_miss=aim,
                                    tap_no_press=tap)
        rp.timestamp = datetime_to_ticks(when)
        rp.replay_md5 = hashlib.md5(f"season-replay{j}".encode()).hexdigest()
        c = truth["counts"]
        scores.append(legacydb.Score(0, 20240820, md5["pattern"], PLAYER, rp.replay_md5, c["300"], c["100"], c["50"], 0, 0,
                                     c["miss"], 12345 * c["300"], rp.max_combo, c["miss"] == 0, 0, rp.timestamp, 0))
        (replays_dir / f"{PLAYER} - osutk Fixtures - Pattern Lab [Drills] ({when:%Y-%m-%d}) Osu.osr").write_bytes(write_osr(rp))
        truths.append(truth)
    scores.sort(key=lambda s: s.timestamp)
    (out / "scores.db").write_bytes(legacydb.write_scores(20240820, scores))
    return {"md5": md5, "plays": len(scores), "replay_truths": truths, "end": end.isoformat()}


def make_lazer(out: Path) -> dict:
    """A fake osu!lazer data folder: files/ hash store (SHA-256 names) with .osu files, an audio file
    and a lazer-format replay, a placeholder client.realm, and exports/ with an .osz and an .osk."""
    import zipfile
    from .replay import lazer_blob, write_osr
    out = Path(out)

    def store(data: bytes) -> Path:
        h = hashlib.sha256(data).hexdigest()
        p = out / "files" / h[0] / h[:2] / h
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    maps = {"pattern": pattern_map().encode("utf-8"), "analysis": replay_map().encode("utf-8")}
    paths = {k: store(v) for k, v in maps.items()}
    wav = out / "_tmp.wav"
    _silent_wav(wav)
    store(wav.read_bytes())
    wav.unlink()
    rp, truth = make_std_replay(replay_map(), "lazer_player", mu=-2, sigma=14, seed=77, aim_miss=(12,), mods=8)
    rp.version = 30000016
    c = truth["counts"]
    info = {"online_id": -1, "mods": [{"acronym": "HD"}],
            "statistics": {"great": c["300"], "ok": c["100"], "meh": c["50"], "miss": c["miss"],
                           "slider_tail_hit": 15, "large_tick_hit": 0},
            "maximum_statistics": {"great": c["300"] + c["100"] + c["50"] + c["miss"], "slider_tail_hit": 16, "large_tick_hit": 0},
            "client_version": "2026.1201.0-lazer", "rank": "A", "user_id": -1, "total_score_without_mods": 905000,
            "pauses": []}
    rp.score = 951000
    rp.lazer_blob = lazer_blob(info)
    rp.timestamp = datetime_to_ticks(datetime(2026, 12, 1, 18, 30, tzinfo=timezone.utc))
    rpath = store(write_osr(rp))
    # client.realm: a placeholder with a Realm-style header only (16 bytes of top refs, "T-DB", versions)
    (out / "client.realm").write_bytes(b"\x00" * 16 + b"T-DB" + bytes([24, 24, 0, 0]) + b"\x00" * 40)
    exp = out / "exports"
    exp.mkdir(parents=True, exist_ok=True)
    (exp / "lazer_player playing Replay Study (Analysis).osr").write_bytes(write_osr(rp))
    tone = out / "_tone.wav"
    tone_wav(tone, 3.0)
    with zipfile.ZipFile(exp / "osutk Fixtures - Pattern Lab.osz", "w") as z:
        z.writestr("osutk Fixtures - Pattern Lab (fixture-bot) [Drills].osu", maps["pattern"])
        z.write(tone, "audio.wav")
    tone.unlink()
    with zipfile.ZipFile(exp / "Quiet Graphite.osk", "w") as z:
        z.writestr("skin.ini", "[General]\r\nName: Quiet Graphite\r\nAuthor: fixture-bot\r\nVersion: 2.7\r\n\r\n[Colours]\r\nCombo1: 255,102,170\r\n")
        z.writestr("hitcircle.png", _png_1x1())
        z.writestr("cursor.png", _png_1x1())
    return {"maps": {k: str(v) for k, v in paths.items()}, "replay": str(rpath), "truth": truth, "info": info}


def _png_1x1() -> bytes:
    import zlib
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x66\xaa\xff")) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- Phase 3: a messy library
def _lib_map(title, set_id, bid, audio="audio.wav", bg=None, video=None) -> str:
    objs = [f"{100 + i * 30},{150 + (i % 3) * 40},{1000 + i * 400},{5 if i == 0 else 1},0,0:0:0:0:" for i in range(12)]
    text = _osu_v14(title, "Lib Fixtures", "fixture-bot", "Normal", 0, 4, 4, 5, 6, ["1000,400,4,2,0,60,1,0"], objs,
                    bid=bid, sid=set_id)
    ev = "//Background and Video events"
    if bg:
        ev += f'\r\n0,0,"{bg}",0,0'
    if video:
        ev += f'\r\nVideo,0,"{video}"'
    return text.replace("//Background and Video events", ev).replace("AudioFilename: audio.wav", f"AudioFilename: {audio}")


def make_library(out: Path) -> dict:
    """A fake osu! folder with typical library problems: a duplicated set (two folders, same .osu),
    a map without its audio, one with a missing background, an unparsable .osu, an empty leftover folder,
    a background and a video, and a collection.db with two collections."""
    out = Path(out)
    songs = out / "Songs"
    alpha = _lib_map("Alpha", 900010, 9100010, bg="bg.jpg", video="intro.mp4")
    noaudio = _lib_map("No Audio", 900011, 9100011, audio="song.mp3", bg="cover.png")
    nobg = _lib_map("No Background", 900012, 9100012, bg="missing.png")
    layout = {
        "900010 Lib Fixtures - Alpha": {"Lib Fixtures - Alpha (fixture-bot) [Normal].osu": alpha},
        "900010 Lib Fixtures - Alpha (2)": {"Lib Fixtures - Alpha (fixture-bot) [Normal].osu": alpha},
        "900011 Lib Fixtures - No Audio": {"Lib Fixtures - No Audio (fixture-bot) [Normal].osu": noaudio},
        "900012 Lib Fixtures - No Background": {"Lib Fixtures - No Background (fixture-bot) [Normal].osu": nobg},
        "900013 Lib Fixtures - Broken": {"broken.osu": "this is not a beatmap\r\n"},
    }
    md5 = {}
    for folder, files in layout.items():
        d = songs / folder
        d.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (d / name).write_bytes(text.encode("utf-8"))
            md5[f"{folder}/{name}"] = hashlib.md5(text.encode("utf-8")).hexdigest()
        if "No Audio" not in folder:
            _silent_wav(d / "audio.wav")
    for folder in ("900010 Lib Fixtures - Alpha", "900010 Lib Fixtures - Alpha (2)", "900011 Lib Fixtures - No Audio"):
        name = "cover.png" if "No Audio" in folder else "bg.jpg"
        (songs / folder / name).write_bytes(_png_1x1() if name.endswith(".png") else b"\xff\xd8\xff\xe0fake-jpeg" + b"\x00" * 200)
    (songs / "900010 Lib Fixtures - Alpha" / "intro.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2000)
    (songs / "Leftover folder").mkdir(parents=True, exist_ok=True)
    (songs / "Leftover folder" / "readme.txt").write_text("left behind by a half-deleted set\n")
    ids = {"alpha": hashlib.md5(alpha.encode()).hexdigest(), "noaudio": hashlib.md5(noaudio.encode()).hexdigest(),
           "nobg": hashlib.md5(nobg.encode()).hexdigest()}
    (out / "collection.db").write_bytes(legacydb.write_collections(20240820, [
        legacydb.Collection("Warmup", [ids["alpha"], ids["noaudio"]]), legacydb.Collection("Tourney", [ids["nobg"]])]))
    return ids


# ---------------------------------------------------------------- ML fixtures (generated players and maps)
ML_TYPES = [("speed", 64, "bpm"), ("precision", 16, "od"), ("reader", 8, "ar"), ("all-round", 0, None)]


def ml_true_stars(cs, ar, od, bpm, density) -> float:
    """The hidden rule the generated maps follow, so tests know the right answer."""
    import math
    return max(0.3, min(9.5, -2.2 + 0.32 * ar + 0.1 * od + 1.7 * math.log1p(density) + 0.0075 * bpm + 0.06 * cs))


def make_ml_dump(out: Path, seed: int = 11, n_maps: int = 900, n_users: int = 120) -> dict:
    """A generated osu!standard dump for the ML pipeline: maps whose stars follow ml_true_stars, players of four
    styles (DT, HR, HD, no mods) who get better over ~300 days and pick maps that suit their style."""
    import math
    from .pp import pp_for_map
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    maps, sets = [], []
    for i in range(n_maps):
        sid, bid = 30000 + i // 4, 300000 + i
        if i % 4 == 0:
            bpm = rng.choice([120, 140, 160, 175, 180, 190, 200, 210, 222, 240, 260])
            sets.append([sid, 2, f"ML Artist {i // 4}", f"ML Song {i // 4}", f"mapper{rng.randint(1, 40)}", None, "ml fixture",
                         float(bpm), 1, 0, "2025-01-01 00:00:00"])
        bpm = sets[-1][7]
        cs, ar, od, hp = round(rng.uniform(2.5, 6), 1), round(rng.uniform(5, 10), 1), round(rng.uniform(4, 10), 1), round(rng.uniform(3, 8), 1)
        drain = rng.randint(50, 330)
        density = rng.uniform(0.8, 6.5)
        objects = max(30, int(density * drain))
        sliders = int(objects * rng.uniform(0.1, 0.5))
        spinners = rng.choice([0, 0, 1, 2])
        circles = objects - sliders - spinners
        stars = round(ml_true_stars(cs, ar, od, bpm, objects / drain) + rng.gauss(0, 0.12), 3)
        maps.append([bid, sid, 2, f"ml-{bid}.osu", hashlib.md5(f"ml-{bid}".encode()).hexdigest(), f"Diff {i % 4}", drain + rng.randint(0, 20),
                     drain, objects, circles, sliders, spinners, hp, cs, od, ar, 0, 1, "2025-02-01 00:00:00", max(0.3, stars),
                     0, 0, float(bpm), None])
    by_id = {m[0]: m for m in maps}
    users, scores, stats = [], [], []
    start = datetime(2025, 9, 1, 12, 0)
    score_id = 9000000
    plays_per_map = {}
    for u in range(n_users):
        uid = 700000 + u
        style, mod, prefers = ML_TYPES[u % 4]
        skill = rng.uniform(2.2, 6.2)
        growth = rng.uniform(0.2, 1.0)
        users.append([uid, f"ml_{style}_{u}", 0, 0])
        n = rng.randint(40, 90)
        days = sorted(rng.uniform(0, 300) for _ in range(n))
        used = set()
        for k, day in enumerate(days):
            s_now = skill + growth * day / 300 + rng.gauss(0, 0.15)
            this_mod = mod if rng.random() < 0.75 else 0
            factor = 1.38 if this_mod & 64 else 1.08 if this_mod & 16 else 1.0
            cand = [m for m in maps if m[0] not in used and abs(m[19] * factor - (s_now - 0.4)) < 0.6]
            if not cand:
                continue
            if prefers:
                key = {"bpm": lambda m: m[22], "od": lambda m: m[14], "ar": lambda m: m[15]}[prefers]
                cand.sort(key=key, reverse=True)
                cand = cand[:max(5, len(cand) // 3)]
            m = rng.choice(cand)
            used.add(m[0])
            plays_per_map[m[0]] = plays_per_map.get(m[0], 0) + 1
            sm = m[19] * factor
            margin = s_now - sm
            total = m[8]
            miss = max(0, int(rng.expovariate(1.0) * max(0.2, 1.5 - margin) * total / 400))
            acc_target = min(0.995, max(0.85, 0.955 + 0.02 * margin + rng.gauss(0, 0.01) + (0.01 if this_mod & 16 else 0)))
            n100 = max(0, int((1 - acc_target) * 1.5 * total))
            n50 = rng.randint(0, 2)
            n300 = max(0, total - n100 - n50 - miss)
            acc = (300 * n300 + 100 * n100 + 50 * n50) / (300 * total)
            maxc = m[9] + 2 * m[10] + m[11]
            combo = maxc if miss == 0 else rng.randint(maxc // 5, maxc - 1)
            pp = pp_for_map({"stars": sm, "mode": 0, "od": m[14], "ar": m[15], "circles": m[9], "sliders": m[10],
                             "spinners": m[11], "max_combo": maxc}, acc=acc, misses=miss, combo=combo)["pp"]
            score_id += 1
            when = start + timedelta(days=day)
            scores.append([score_id, m[0], uid, rng.randint(100000, 9000000), combo, legacydb.grade(0, n300, n100, n50, 0, 0, miss),
                           n50, n100, n300, miss, 0, 0, int(miss == 0), this_mod, when.strftime("%Y-%m-%d %H:%M:%S"),
                           round(pp, 3), 0, 0, "GR"])
    for m in maps:
        m[20] = plays_per_map.get(m[0], 0) * 1000 + rng.randint(0, 900)
        m[21] = m[20] // 3
    for u in users:
        mine = sorted((s[15] for s in scores if s[2] == u[0]), reverse=True)
        stats.append([u[0], 0, 0, round(sum(p * 0.95 ** i for i, p in enumerate(mine)), 2), 0, round(rng.uniform(93, 99), 3),
                      len(mine) * 30, "GR", 50.0])
    stats.sort(key=lambda r: -r[3])
    for i, r in enumerate(stats):
        r[4] = i + 1
    (out / "osu_beatmapsets.sql").write_text(_dump("osu_beatmapsets", SET_COLS, sets), "utf-8")
    (out / "osu_beatmaps.sql").write_text(_dump("osu_beatmaps", MAP_COLS_SQL, maps), "utf-8")
    (out / "sample_users.sql").write_text(_dump("sample_users", USER_COLS, users), "utf-8")
    (out / "osu_scores_high.sql").write_text(_dump("osu_scores_high", SCORE_COLS, scores), "utf-8")
    (out / "osu_user_stats.sql").write_text(_dump("osu_user_stats", STATS_COLS, stats), "utf-8")
    return {"maps": len(maps), "players": len(users), "scores": len(scores)}
