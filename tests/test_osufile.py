import hashlib

from osutk.fixtures import classic_map, easy_map, hard_map, mania_map
from osutk.osufile import parse_osu


def test_easy_map():
    data = easy_map().encode()
    bm = parse_osu(data)
    s = bm.summary()
    assert s["format_version"] == 14 and s["md5"] == hashlib.md5(data).hexdigest()
    assert (s["circles"], s["sliders"], s["spinners"]) == (8, 2, 1)
    assert s["max_combo"] == 16  # 8 circles + (1+1) + (1+2*2) + 1 spinner
    assert s["bpm"] == 120 and s["bpm_min"] == s["bpm_max"] == 120
    assert s["length_s"] == 13 and s["drain_s"] == 10  # 3 s break
    assert (s["ar"], s["od"], s["cs"], s["hp"]) == (4, 3, 3.5, 3)
    assert s["title"] == "Metronome Study" and s["beatmap_id"] == 9100001 and s["audio"] == "audio.wav"


def test_hard_map_bpm_change_and_sv():
    s = parse_osu(hard_map()).summary()
    assert s["bpm_min"] == 120 and s["bpm_max"] == 180 and s["bpm"] == 120
    assert s["max_combo"] == 30  # SV 1.5 makes the 210px slider one beat long


def test_v3_classic_defaults():
    s = parse_osu(classic_map()).summary()
    assert s["format_version"] == 3
    assert s["ar"] == s["od"] == 6  # no ApproachRate before v8
    assert s["bpm"] == 100 and s["circles"] == 10 and s["mode"] == 0


def test_mania_holds():
    s = parse_osu(mania_map()).summary()
    assert s["mode"] == 3 and s["holds"] == 4 and s["circles"] == 8 and s["bpm"] == 200


def test_bom_comments_and_garbage_lines():
    text = "\ufeffosu file format v9\n\n[General]\nMode: 1\n// comment\n[Difficulty]\nOverallDifficulty:7\n" \
           "[TimingPoints]\nbad\n0,250,4,1,0,100,1,0\n[HitObjects]\n1,2\n10,10,0,1,0\n10,10,250,1,0\n"
    s = parse_osu(text).summary()
    assert s["format_version"] == 9 and s["mode"] == 1 and s["circles"] == 2 and s["bpm"] == 240


def test_empty_map():
    s = parse_osu(b"osu file format v14\n").summary()
    assert s["length_s"] == 0 and s["bpm"] is None and s["max_combo"] == 0
