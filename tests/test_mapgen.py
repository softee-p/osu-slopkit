import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from osutk import fixtures, mapgen
from osutk.osufile import parse_osu


def _write_set(tmp_path, text, audio=True, seconds=3.0):
    d = tmp_path / "Songs" / "900001 set"
    d.mkdir(parents=True)
    p = d / "map.osu"
    p.write_text(text, encoding="utf-8")
    if audio:
        fixtures.tone_wav(d / "audio.wav", seconds)
    return p


def test_ar_od_maths():
    assert mapgen.ar_to_ms(5) == 1200 and mapgen.ar_to_ms(10) == 450 and mapgen.ar_to_ms(0) == 1800
    for ar in (0, 3.5, 5, 8, 9.7, 10):
        assert mapgen.ms_to_ar(mapgen.ar_to_ms(ar)) == pytest.approx(ar)
    assert mapgen.scaled_ar(9, 1.5) == pytest.approx(10.33, abs=0.01)  # DT on AR9
    assert mapgen.scaled_ar(9, 0.75) == pytest.approx(7.67, abs=0.01)  # HT on AR9
    assert mapgen.scaled_od(8, 1.5) == pytest.approx(9.78, abs=0.01)


def test_parse_range():
    assert mapgen.parse_range("1:02-1:20") == (62000, 80000)
    assert mapgen.parse_range("62000-80000") == (62000, 80000)
    assert mapgen.parse_range("62s-80s") == (62000, 80000)
    with pytest.raises(ValueError):
        mapgen.parse_range("80s-62s")


def test_transform_rate_scales_every_time():
    src = fixtures.pattern_map()
    out = parse_osu(mapgen.transform(src, rate=1.25, version="x 1.25x"))
    orig = parse_osu(src)
    assert [round(h.time) for h in out.hit_objects] == [round(h.time / 1.25) for h in orig.hit_objects] or \
        all(abs(a.time - b.time / 1.25) <= 1 for a, b in zip(out.hit_objects, orig.hit_objects))
    assert out.timing_points[0].beat_length == pytest.approx(orig.timing_points[0].beat_length / 1.25, rel=1e-6)
    assert out.metadata["Version"] == "x 1.25x" and out.metadata["BeatmapID"] == "0"
    assert "osutk-generated" in out.metadata["Tags"]
    assert out.summary()["bpm"] == pytest.approx(225, abs=0.5)
    assert out.ar == orig.ar  # the number stays unless scale_ar


def test_transform_settings_and_cut():
    src = fixtures.pattern_map()
    out = parse_osu(mapgen.transform(src, ar=9.5, od=7, cs=4.5, hp=6, cut=(1000, 6000), version="cut"))
    assert (out.ar, out.od, out.cs, out.hp) == (9.5, 7, 4.5, 6)
    assert all(1000 <= h.time <= 6000 for h in out.hit_objects) and out.hit_objects
    assert out.hit_objects[0].new_combo if hasattr(out.hit_objects[0], "new_combo") else True
    with pytest.raises(ValueError):
        mapgen.transform(src, cut=(900000, 950000), version="empty")
    with pytest.raises(ValueError):
        mapgen.transform(fixtures.mania_map(), cs=5, version="m")


def test_generate_unique_versions_md5_and_never_overwrites(tmp_path):
    src = _write_set(tmp_path, fixtures.pattern_map())
    before = src.read_bytes()
    out = tmp_path / "out"
    a = mapgen.generate(src, out, od=9)
    b = mapgen.generate(src, out, od=9)  # same settings again: new version name, new file
    assert a["path"] != b["path"] and a["version"] != b["version"] and a["md5"] != b["md5"]
    assert b["version"].endswith("#2")
    for r in (a, b):
        data = Path(r["path"]).read_bytes()
        assert hashlib.md5(data).hexdigest() == r["md5"]
        assert parse_osu(data).metadata["BeatmapID"] == "0"
        assert Path(r["path"]).parent.name.startswith("osutk generated - ")
    assert src.read_bytes() == before  # original untouched
    assert sorted(p.name for p in src.parent.iterdir()) == ["audio.wav", "map.osu"]
    dry = mapgen.generate(src, out, cs=5, dry_run=True)
    assert not Path(dry["path"]).exists() and "text" in dry


def test_rate_change_needs_audio(tmp_path):
    src = _write_set(tmp_path, fixtures.pattern_map(), audio=False)
    with pytest.raises(FileNotFoundError):
        mapgen.generate(src, tmp_path / "out", rate=1.2)


def test_audio_filter_chain():
    assert mapgen.audio_filter(1.5, True) == "atempo=1.5"
    assert "atempo=2.0" in mapgen.audio_filter(3.0, True) or mapgen.audio_filter(3.0, True).count("atempo") == 2
    f = mapgen.audio_filter(0.8, False, 44100)
    assert "asetrate=35280" in f and "aresample=44100" in f
    assert mapgen.audio_filter(1.2, True, engine="rubberband").startswith("rubberband=tempo=1.2")


@pytest.mark.skipif(not mapgen.ffmpeg_path(), reason="ffmpeg not installed")
@pytest.mark.parametrize("keep_pitch", [True, False])
def test_rate_change_renders_audio(tmp_path, keep_pitch):
    src = _write_set(tmp_path, fixtures.pattern_map(), seconds=3.0)
    r = mapgen.generate(src, tmp_path / "out", rate=1.5, keep_pitch=keep_pitch)
    audio = Path(r["audio"])
    assert audio.is_file() and audio.suffix == ".mp3"
    dur = float(subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", str(audio)], capture_output=True, text=True).stdout)
    assert dur == pytest.approx(2.0, abs=0.12)
    assert parse_osu(Path(r["path"]).read_bytes()).general["AudioFilename"].strip() == audio.name


def test_auto_sections():
    bm = parse_osu(fixtures.pattern_map())
    s, e = mapgen.densest_section(bm, 3000)
    assert e - s >= 3000
    times = [h.time for h in bm.hit_objects]
    start, end = mapgen.miss_section(bm, [times[40], times[41], times[42]], 4000)
    assert start <= times[40] and end >= times[42]
