import json
import shutil
import zipfile

import pytest

from osutk import difficulty, fixtures, lazer
from osutk.replay import parse_osr, write_osr


def test_lazer_replay_round_trip(fx):
    p = next((fx / "lazer" / "exports").glob("*.osr"))
    data = p.read_bytes()
    rp = parse_osr(data)
    assert rp.is_lazer and rp.version == 30000016
    info = rp.lazer_info()
    assert info["mods"] == [{"acronym": "HD"}] and info["client_version"].endswith("lazer")
    assert write_osr(rp) == data
    assert len(rp.frames) > 100


def test_stable_replays_are_not_lazer(fx):
    rp = parse_osr(next((fx / "osu_install" / "Replays").glob("*.osr")).read_bytes())
    assert not rp.is_lazer and rp.lazer_info() is None


def test_accuracy_matches_lazer_rules():
    stats = {"great": 90, "ok": 8, "meh": 1, "miss": 1, "slider_tail_hit": 19, "large_tick_hit": 30, "small_bonus": 5}
    mx = {"great": 100, "slider_tail_hit": 20, "large_tick_hit": 30, "small_bonus": 5}
    got = 90 * 300 + 8 * 100 + 50 + 19 * 150 + 30 * 30
    top = 100 * 300 + 20 * 150 + 30 * 30
    assert lazer.lazer_accuracy(stats, mx) == pytest.approx(got / top)
    # PascalCase keys (older exports) work too
    assert lazer.lazer_accuracy({"Great": 1}, {"Great": 1}) == 1.0
    # mania perfect is worth 305
    assert lazer.lazer_accuracy({"perfect": 1, "great": 1}, {"perfect": 2}, mode=3) == pytest.approx(605 / 610)


def test_classic_score():
    mx = {"great": 500}
    assert lazer.classic_score(1_000_000, mx, 0) == round(500 * 500 * 32.57 + 100000)
    assert lazer.classic_score(500_000, mx, 1) == round((500 * 1109 + 100000) / 2)
    assert lazer.classic_score(800_000, mx, 3) == 800_000
    assert lazer.object_count({"great": 3, "slider_tail_hit": 2, "large_tick_hit": 4}) == 3


def test_rosu_args_mapping():
    a = lazer.rosu_args({"great": 10, "ok": 2, "meh": 1, "miss": 1, "slider_tail_hit": 4, "large_tick_hit": 6}, 0)
    assert a == {"n300": 10, "n100": 2, "n50": 1, "misses": 1, "slider_end_hits": 4, "large_tick_hits": 6, "small_tick_hits": 0}
    m = lazer.rosu_args({"perfect": 5, "great": 4, "good": 3, "ok": 2, "meh": 1, "miss": 0}, 3)
    assert (m["n_geki"], m["n300"], m["n_katu"], m["n100"]) == (5, 4, 3, 2)


@pytest.mark.skipif(not difficulty.HAVE_ROSU, reason="rosu-pp-py missing")
def test_lazer_pp_differs_from_stable_and_accepts_lazer_mods():
    text = fixtures.replay_map()
    base = dict(n300=60, misses=1, combo=40)
    lz = difficulty.calculate(text, lazer=True, slider_end_hits=14, **base)
    st = difficulty.calculate(text, lazer=False, **base)
    assert lz["lazer"] and not st["lazer"] and lz["pp"] != st["pp"]
    dt = difficulty.calculate(text, mods=[{"acronym": "DT", "settings": {"speed_change": 1.2}}], lazer=True)
    assert dt["clock_rate"] == pytest.approx(1.2) and dt["stars"] > lz["stars"]


def test_sniff(fx, tmp_path):
    kinds = {lazer.sniff(p) for p in (fx / "lazer" / "files").rglob("*") if p.is_file()}
    assert kinds == {"beatmap", "replay", "audio"}
    (tmp_path / "x").write_bytes(b"\x00\x01")
    assert lazer.sniff(tmp_path / "x") == "other"


def test_scan_lazer_maps_replays_to_beatmaps(conn, fx):
    r = lazer.scan_lazer(conn, fx / "lazer")
    assert r["store_files"] == {"beatmap": 2, "replay": 1, "audio": 1}
    assert r["beatmaps"]["parsed"] == 2 and r["replays"]["parsed"] == 2
    assert r["realm"]["realm_header"] and not r["realm"]["readable"]
    reps = lazer.lazer_replays(conn)
    assert len(reps) == 1  # same replay in files/ and exports/ counted once
    x = reps[0]
    assert x["map_found"] and x["title"] == "Replay Study"
    assert 0.9 < x["accuracy"] < 1 and x["classic_score"] < x["standardised_score"]
    if difficulty.HAVE_ROSU:
        assert x["pp_lazer"]["pp"] > 0 and x["pp_stable"]["pp"] > 0
    # hash-store maps have no audio path (names live in client.realm)
    assert all(r[0] is None for r in conn.execute("SELECT audio_path FROM local_beatmaps"))


def test_scan_lazer_does_not_touch_stable_entries(loaded, fx):
    c, _ = loaded
    before = c.execute("SELECT COUNT(*) FROM local_beatmaps").fetchone()[0]
    reps = c.execute("SELECT COUNT(*) FROM replays").fetchone()[0]
    lazer.scan_lazer(c, fx / "lazer")
    assert c.execute("SELECT COUNT(*) FROM local_beatmaps").fetchone()[0] == before + 2
    assert c.execute("SELECT COUNT(*) FROM replays").fetchone()[0] == reps + 2


def test_import_osz_and_zip_safety(conn, fx, tmp_path):
    osz = next((fx / "lazer" / "exports").glob("*.osz"))
    r = lazer.import_osz(conn, osz, tmp_path / "lib")
    assert r["parsed"] == 1 and (tmp_path / "lib" / osz.stem / "audio.wav").is_file()
    with pytest.raises(FileExistsError):
        lazer.import_osz(conn, osz, tmp_path / "lib")
    evil = tmp_path / "evil.osz"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../escape.osu", "osu file format v14\n")
        z.writestr("ok.osu", fixtures.pattern_map())
    lazer.import_osz(conn, evil, tmp_path / "lib2")
    assert not (tmp_path / "escape.osu").exists() and not (tmp_path / "lib2" / "escape.osu").exists()
    empty = tmp_path / "empty.osz"
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("readme.txt", "x")
    with pytest.raises(ValueError):
        lazer.import_osz(conn, empty, tmp_path / "lib3")


def test_skin_info(fx):
    s = lazer.skin_info(next((fx / "lazer" / "exports").glob("*.osk")))
    assert (s["name"], s["author"], s["version"], s["files"]) == ("Quiet Graphite", "fixture-bot", "2.7", 3)


def test_realm_header(tmp_path, fx):
    assert lazer.realm_info(fx / "lazer" / "client.realm")["file_format"] == [24, 24]
    (tmp_path / "client.realm").write_bytes(b"nope" * 10)
    assert lazer.realm_info(tmp_path / "client.realm")["realm_header"] is False
    assert lazer.realm_info(tmp_path / "missing.realm") == {"present": False}
