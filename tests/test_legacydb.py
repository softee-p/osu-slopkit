import hashlib

import pytest

from osutk import legacydb
from osutk.binio import Reader, Writer, datetime_to_ticks, ticks_to_datetime


@pytest.mark.parametrize("v", [0, 1, 127, 128, 300, 16383, 16384, 2**35])
def test_uleb_roundtrip(v):
    assert Reader(Writer().uleb(v).bytes()).uleb() == v


def test_uleb_known_bytes():
    assert Writer().uleb(300).bytes() == b"\xac\x02"


@pytest.mark.parametrize("s", [None, "", "abc", "Ångström ☆", "x" * 200])
def test_string_roundtrip(s):
    data = Writer().string(s).bytes()
    assert Reader(data).string() == s
    if s is None:
        assert data == b"\x00"
    else:
        assert data[0] == 0x0B


def test_bad_string_marker_and_truncation():
    with pytest.raises(ValueError):
        Reader(b"\x05abc").string()
    with pytest.raises(EOFError):
        Reader(b"\x0b\x05ab").string()
    with pytest.raises(EOFError):
        legacydb.read_scores(b"\x01\x00")


def test_ticks_roundtrip():
    from datetime import datetime, timezone
    dt = datetime(2026, 10, 5, 19, 0, 7, tzinfo=timezone.utc)
    assert ticks_to_datetime(datetime_to_ticks(dt)) == dt
    assert ticks_to_datetime(0) is None


def test_read_scores_fixture(fx):
    data = (fx / "osu_install" / "scores.db").read_bytes()
    version, scores = legacydb.read_scores(data)
    assert version == 20240820
    assert len(scores) == 15
    s0 = scores[0]
    assert s0.player == "fixture_player" and s0.mode == 0
    assert (s0.n300, s0.n100, s0.n50, s0.miss, s0.max_combo) == (12, 2, 0, 1, 9)
    assert s0.marker == 0xFFFFFFFF
    tp = [s for s in scores if s.mods & legacydb.MOD_TARGET_PRACTICE]
    assert len(tp) == 1 and tp[0].extra == pytest.approx(0.93)
    mania = [s for s in scores if s.mode == 3]
    assert len(mania) == 3 and mania[0].geki == 5
    assert legacydb.write_scores(version, scores) == data  # byte-exact round trip


def test_collections_roundtrip(fx):
    data = (fx / "osu_install" / "collection.db").read_bytes()
    version, cols = legacydb.read_collections(data)
    assert [c.name for c in cols] == ["Warmup", "Practice: consistency"]
    assert len(cols[0].md5s) == 2 and cols[1].md5s[-1] == "f" * 32
    assert legacydb.write_collections(version, cols) == data


def test_osudb_fixture(fx):
    db = legacydb.read_osudb((fx / "osu_install" / "osu!.db").read_bytes())
    assert db.version == 20250108 and db.player == "fixture_player" and db.permissions == 4
    assert len(db.beatmaps) == 5
    easy = next(m for m in db.beatmaps if m["version"] == "Easy")
    assert easy["stars"]["osu"][0] == pytest.approx(1.82, abs=1e-5)
    assert easy["timing_points"][0] == (500.0, 1000.0, True)
    osu_file = fx / "osu_install" / "Songs" / easy["folder"] / easy["osu_file"]
    assert hashlib.md5(osu_file.read_bytes()).hexdigest() == easy["md5"]


@pytest.mark.parametrize("version", [20191106, 20240101, 20250108])
def test_osudb_roundtrip_versions(version):
    m = {"artist": "A", "title": "T", "creator": "C", "version": "V", "md5": "a" * 32, "osu_file": "x.osu",
         "stars": {"osu": {0: 4.5, 64: 6.25}}, "folder": "1 A - T", "timing_points": [(400.0, 0.0, True), (-50.0, 900.0, False)]}
    db = legacydb.OsuDb(version, 1, True, 0, "me", [m], 1)
    back = legacydb.read_osudb(legacydb.write_osudb(db))
    b = back.beatmaps[0]
    assert back.version == version and b["title"] == "T" and b["stars"]["osu"][64] == pytest.approx(6.25)
    assert b["timing_points"][1] == (-50.0, 900.0, False)
    assert legacydb.write_osudb(back) == legacydb.write_osudb(db)


def test_osudb_old_format_with_entry_size():
    """Hand-built pre-2014 entry: size prefix, byte difficulties, no star ratings, trailing short."""
    v = 20131216
    e = Writer()
    for s in ["A", None, "T", None, "C", "Hard", "a.mp3", "b" * 32, "f.osu"]:
        e.string(s)
    e.byte(4).short(10).short(2).short(1).long(0)
    for x in (9, 4, 6, 8):
        e.byte(x)
    e.double(1.4).int(60).int(61000).int(0).int(1).double(500.0).double(0.0).bool(True)
    e.int(5).int(6).int(0)
    for _ in range(4):
        e.byte(9)
    e.short(0).single(0.7).byte(0).string("").string("").short(0).string("").bool(True).long(0).bool(False)
    e.string("6 A - T").long(0)
    for _ in range(5):
        e.bool(False)
    e.short(0).int(0).byte(0)
    entry = e.bytes()
    w = Writer().int(v).int(1).bool(True).long(0).string("old").int(1).int(len(entry))
    w.b += entry
    w.int(0)
    db = legacydb.read_osudb(w.bytes())
    m = db.beatmaps[0]
    assert (m["ar"], m["cs"], m["hp"], m["od"]) == (9, 4, 6, 8)
    assert m["stars"] == {} and m["folder"] == "6 A - T"


def test_accuracy_and_grades():
    assert legacydb.accuracy(0, 100, 0, 0, 0, 0, 0) == 1.0
    assert legacydb.accuracy(0, 90, 10, 0, 0, 0, 0) == pytest.approx((27000 + 1000) / 30000)
    assert legacydb.accuracy(1, 90, 10, 0, 0, 0, 0) == pytest.approx(0.95)
    assert legacydb.accuracy(3, 4, 1, 0, 5, 2, 0) == pytest.approx((300 * 9 + 400 + 100) / (300 * 12))
    assert legacydb.grade(0, 100, 0, 0, 0, 0, 0, mods=8) == "SSH"
    assert legacydb.grade(0, 95, 5, 0, 0, 0, 0) == "S"
    assert legacydb.grade(0, 95, 4, 0, 0, 0, 1) == "A"
    assert legacydb.grade(0, 50, 50, 0, 0, 0, 0) == "D"
    assert legacydb.mods_to_str(64 | 512 | 8) == "HDNC"
    assert legacydb.mods_to_str(0) == "NM"
