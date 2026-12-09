import lzma
import struct

import pytest

from osutk import fixtures
from osutk.binio import Writer
from osutk.replay import Frame, frames_text, parse_frames, parse_osr, write_osr


@pytest.fixture(scope="module")
def std():
    rp, truth = fixtures.make_std_replay(fixtures.replay_map(), "tester", 3, 10, 5, aim_miss=(7,))
    return rp, truth


def test_round_trip_is_byte_exact(std):
    rp, _ = std
    data = write_osr(rp)
    back = parse_osr(data)
    assert write_osr(back) == data
    assert back.player == "tester" and back.mode == 0 and back.beatmap_md5 == rp.beatmap_md5
    assert len(back.frames) == len(rp.frames) and back.seed == rp.seed
    assert [f.t for f in back.frames] == [f.t for f in rp.frames]


def test_header_fields(fx):
    d = fx / "osu_install" / "Replays"
    rp = parse_osr(next(d.glob("fixture_player*Osu.osr")).read_bytes())
    assert (rp.n300, rp.n100, rp.n50, rp.miss) == (61, 0, 0, 3)
    assert rp.version >= 20000000 and rp.timestamp > 0 and rp.online_id == 0
    life = rp.life()
    assert life and all(0 <= v <= 1 for _, v in life)
    m = parse_osr(next(d.glob("*OsuMania.osr")).read_bytes())
    assert m.mode == 3 and m.player == "fixture_player"


def test_frame_quirks():
    text = "0|256|-500|0,-1|256|-500|0,16|100|200|1,16|110|210|0,-12345|0|0|777,"
    frames, seed = parse_frames(text)
    assert seed == 777 and [f.t for f in frames] == [0, -1, 15, 31]
    assert frames_text(frames, seed).rstrip(",") == text.rstrip(",")


def test_cursor_interpolation():
    from osutk.replay import Replay
    fr = [Frame(0, 0, 0, 0, 0), Frame(100, 100, 50, 0, 100)]
    rp = Replay(0, 1, "", "p", "", 0, 0, 0, 0, 0, 0, 0, 0, False, 0, "", 0, fr, 0, None, None)
    assert rp.cursor_at(50) == pytest.approx((50, 25))
    assert rp.cursor_at(500) == (100, 50)


def test_target_practice_extra(std):
    rp, _ = std
    rp2 = type(rp)(**{**rp.__dict__, "mods": rp.mods | (1 << 23), "extra": 98.25})
    back = parse_osr(write_osr(rp2))
    assert back.extra == pytest.approx(98.25) and back.mods & (1 << 23)


def test_rejects_garbage():
    with pytest.raises(Exception):
        parse_osr(b"\x00\x01\x02")
