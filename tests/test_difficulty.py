"""pp and star rating through rosu-pp-py. Reference values were computed once with
rosu-pp-py 4.0.2 (lazer=False, stable scoring) on the generated fixture maps and pinned here."""
import pytest

from osutk import difficulty, fixtures

MAPS = {"easy": fixtures.easy_map, "hard": fixtures.hard_map, "classic": fixtures.classic_map, "mania": fixtures.mania_map}
# map: {mods: (stars, pp at 98%)}
REF = {
    "easy": {"NM": (1.224, 1.436), "DT": (1.4555, 3.258), "HR": (1.3115, 1.97), "EZ": (1.1019, 0.936)},
    "hard": {"NM": (2.7335, 32.331), "DT": (3.5669, 70.817), "HR": (2.9631, 59.261), "EZ": (2.5682, 16.034)},
    "classic": {"NM": (0.6956, 2.024), "DT": (0.8429, 5.505), "HR": (0.7147, 5.598), "EZ": (0.678, 0.64)},
    "mania": {"NM": (0.5238, 0.775), "DT": (0.5188, 0.753), "HR": (0.5238, 0.775), "EZ": (0.5238, 0.388)},
}

pytestmark = pytest.mark.skipif(not difficulty.HAVE_ROSU, reason="rosu-pp-py not installed")


@pytest.mark.parametrize("name", list(REF))
@pytest.mark.parametrize("mods", ["NM", "DT", "HR", "EZ"])
def test_reference_values(name, mods):
    r = difficulty.calculate(MAPS[name](), mods=mods, acc=98)
    stars, pp = REF[name][mods]
    assert r["engine"].startswith("rosu-pp-py") and r["approximate"] is False
    assert r["stars"] == pytest.approx(stars, abs=0.002)
    assert r["pp"] == pytest.approx(pp, abs=0.01)


def test_max_combo_and_breakdown():
    r = difficulty.calculate(fixtures.hard_map(), acc=1.0)
    assert r["max_combo"] == 30 and r["mode"] == 0
    assert r["pp_aim"] > 0 and r["pp_speed"] > 0 and r["pp_accuracy"] > 0
    assert r["pp"] > difficulty.calculate(fixtures.hard_map(), acc=0.95, misses=2)["pp"]


def test_clock_rate_matches_dt_and_nc():
    m = fixtures.hard_map()
    dt = difficulty.calculate(m, mods="DT")
    assert difficulty.calculate(m, clock_rate=1.5)["stars"] == pytest.approx(dt["stars"], abs=1e-6)
    assert difficulty.calculate(m, mods="NC")["stars"] == pytest.approx(dt["stars"], abs=1e-6)
    assert difficulty.calculate(m, mods="HT")["stars"] < difficulty.calculate(m)["stars"]
    assert dt["ar"] > 9 and dt["clock_rate"] == 1.5


def test_hit_counts_and_hidden_flashlight():
    m = fixtures.hard_map()
    exact = difficulty.calculate(m, n300=28, n100=1, n50=0, misses=1, combo=20)
    assert exact["pp"] < difficulty.calculate(m)["pp"]
    assert difficulty.calculate(m, mods="HDFL")["pp"] > difficulty.calculate(m, mods="HD")["pp"] > difficulty.calculate(m)["pp"]
    assert difficulty.calculate(m, mods="FL")["pp_flashlight"] > 0


@pytest.mark.parametrize("mode,mid", [("taiko", 1), ("catch", 2), ("mania", 3), ("fruits", 2)])
def test_convert_from_standard(mode, mid):
    r = difficulty.calculate(fixtures.replay_map(), mode=mode, acc=97)
    assert r["mode"] == mid and r["stars"] > 0 and r["pp"] > 0


def test_cannot_convert_mania_to_standard():
    with pytest.raises(ValueError):
        difficulty.calculate(fixtures.mania_map(), mode="taiko")


def test_mania_hit_counts():
    m = fixtures.mania_map()
    a = difficulty.calculate(m, n_geki=19, n300=1, n_katu=0, n100=0, n50=0, misses=0)
    b = difficulty.calculate(m, n_geki=10, n300=5, n_katu=3, n100=1, n50=0, misses=1)
    assert a["mode"] == 3 and a["pp"] > b["pp"]


def test_parse_mods():
    assert difficulty.parse_mods("HDDT") == 8 + 64
    assert difficulty.parse_mods("+HD,HR") == 8 + 16
    assert difficulty.parse_mods("NC") & 64 and difficulty.parse_mods("NC") & 512
    assert difficulty.parse_mods("nm") == 0 and difficulty.parse_mods(None) == 0 and difficulty.parse_mods(24) == 24
    with pytest.raises(ValueError):
        difficulty.parse_mods("XYZ")
    assert difficulty.mod_clock(64) == 1.5 and difficulty.mod_clock(256) == 0.75


def test_adjusted_settings():
    s = difficulty.adjusted_settings(9, 8, 4, 5, difficulty.parse_mods("HR"))
    assert s["ar"] == 10 and s["od"] == 10 and s["cs"] == 5.2 and s["hp"] == 7
    e = difficulty.adjusted_settings(9, 8, 4, 5, difficulty.parse_mods("EZ"))
    assert e["ar"] == 4.5 and e["cs"] == 2


def test_for_map_uses_osu_file_then_falls_back(tmp_path, monkeypatch):
    row = {"beatmap_id": 4242, "stars": 2.7, "mode": 0, "od": 8, "ar": 9, "circles": 20, "sliders": 10,
           "spinners": 0, "max_combo": 30}
    fb = difficulty.for_map(row, None, acc=0.98)
    assert fb["approximate"] is True and fb["engine"] == difficulty.FALLBACK_ENGINE and "formula" in fb
    (tmp_path / "4242.osu").write_text(fixtures.hard_map(), encoding="utf-8")
    exact = difficulty.for_map(row, str(tmp_path), acc=0.98)
    assert exact["approximate"] is False and exact["pp"] == pytest.approx(32.331, abs=0.01)
    monkeypatch.setattr(difficulty, "HAVE_ROSU", False)
    assert difficulty.for_map(row, str(tmp_path), acc=0.98)["approximate"] is True
    assert difficulty.for_map(dict(row, mode=3), None) is None
