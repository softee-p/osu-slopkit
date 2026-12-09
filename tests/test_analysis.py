import hashlib
import statistics

import pytest

from osutk import analysis, fixtures
from osutk.osufile import parse_osu
from osutk.replay import Frame, Replay, parse_osr, write_osr

MAP = fixtures.replay_map()
BM = parse_osu(MAP.encode("utf-8"))


def test_std_matches_planted_truth():
    rp, truth = fixtures.make_std_replay(MAP, "a", 4, 12, 11, aim_miss=(20,), tap_no_press=(41,), tap_late=(52,))
    res = analysis.analyze(parse_osr(write_osr(rp)), BM)
    assert res["supported"] and res["counts"]["miss"] == 3
    kinds = {m["index"]: m["type"] for m in res["misses"]}
    assert kinds == {20: "aim", 41: "tap", 52: "tap"} and res["aim_misses"] == 1 and res["tap_misses"] == 2
    planted = truth["errors"]
    assert res["summary"]["unstable_rate"] == pytest.approx(statistics.pstdev(planted) * 10, abs=0.01)
    assert res["summary"]["mean_error"] == pytest.approx(statistics.mean(planted), abs=0.01)
    assert res["counts"]["300"] == rp.n300
    assert res["windows"] == {"300": 38.0, "100": 84.0, "50": 130.0}
    assert sum(b["count"] for b in res["histogram"]) == len(planted)


def test_hard_rock_flips_and_tightens():
    rp, truth = fixtures.make_std_replay(MAP, "hr", 0, 20, 3, mods=16)
    res = analysis.analyze(rp, BM)
    assert res["windows"]["300"] == pytest.approx(80 - 6 * 9.8, abs=0.01)
    assert (res["counts"]["300"], res["counts"]["100"], res["counts"]["miss"]) == (rp.n300, rp.n100, rp.miss)


def test_double_time_ur_is_scaled():
    rp, truth = fixtures.make_std_replay(MAP, "dt", 0, 10, 4, mods=64)
    res = analysis.analyze(rp, BM)
    assert res["clock_rate"] == 1.5
    assert res["summary"]["unstable_rate"] == pytest.approx(statistics.pstdev(truth["errors"]) * 10 / 1.5, abs=0.01)


def test_mania_best_effort():
    m = fixtures.mania_map()
    rp, truth = fixtures.make_mania_replay(m, "k", 3, miss=(2, 7))
    res = analysis.analyze(rp, parse_osu(m.encode("utf-8")))
    assert res["best_effort"] and [x["index"] for x in res["misses"]] == [2, 7]
    assert res["summary"]["unstable_rate"] == pytest.approx(statistics.pstdev(truth["errors"]) * 10, abs=0.01)


def _taiko():
    objs = [f"256,192,{1000 + i * 300},1,{0 if i % 2 else 8},0:0:0:0:" for i in range(12)]
    return fixtures._osu_v14("Drums", "osutk", "bot", "Taiko", 1, 5, 5, 5, 5, ["0,300,4,2,0,60,1,0"], objs)


def test_taiko_best_effort():
    text = _taiko()
    bm = parse_osu(text.encode("utf-8"))
    errs = [5, -8, 12, 0, -3, 7, 20, -15, 2, 9, -1]
    frames, prev = [], 0
    for i, h in enumerate(bm.hit_objects[:11]):
        t = h.time + errs[i]
        frames += [Frame(t - prev, 0, 0, 1, t), Frame(30, 0, 0, 0, t + 30)]
        prev = t + 30
    rp = Replay(1, 20240820, hashlib.md5(text.encode()).hexdigest(), "d", "", 11, 0, 0, 0, 0, 1, 1, 11, False, 0, "",
                0, frames, 0, None, None)
    res = analysis.analyze(rp, bm)
    assert res["best_effort"] and res["counts"]["miss"] == 1 and res["misses"][0]["index"] == 11
    assert res["summary"]["unstable_rate"] == pytest.approx(statistics.pstdev(errs) * 10, abs=0.01)


def test_catch_is_not_analysed_but_heatmap_works():
    rp, _ = fixtures.make_std_replay(MAP, "c", 0, 10, 1)
    rp.mode = 2
    res = analysis.analyze(rp, BM)
    assert res["supported"] is False and "catch" in res["note"]
    assert "<svg" in analysis.heatmap_svg(rp, None)


def test_compare_and_heatmap():
    a, _ = fixtures.make_std_replay(MAP, "a", 4, 12, 11, aim_miss=(20,))
    b, _ = fixtures.make_std_replay(MAP, "b", -6, 20, 12, aim_miss=(9,))
    c = analysis.compare(a, b, BM)
    assert c["misses_only_a"] == [20] and c["misses_only_b"] == [9]
    assert c["a"]["summary"]["unstable_rate"] < c["b"]["summary"]["unstable_rate"]
    assert c["cursor_diff"]["max"] > c["cursor_diff"]["mean"] > 0
    assert {"a", "b"} <= set(c["histogram"][0])
    svg = analysis.compare_svg(c)
    assert svg.startswith("<svg") and "polyline" in svg
    grid = analysis.heatmap_grid(a)
    assert sum(map(sum, grid)) > 0
    h = analysis.heatmap_svg(a, BM, title="x & y")
    assert h.startswith("<svg") and "x &amp; y" in h
    track = analysis.cursor_track(a, 16)
    assert track[1][0] - track[0][0] == 16
