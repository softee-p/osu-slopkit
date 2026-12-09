import pytest

from osutk.pp import FORMULA_LABEL, estimate_pp, pp_for_map, stars_for_pp


def test_ballpark_and_label():
    e = estimate_pp(6.0, 0.985, 1)
    assert 200 < e["pp"] < 400
    assert e["approximate"] is True and "Approximate" in FORMULA_LABEL and "Not official" in FORMULA_LABEL


def test_monotonic():
    assert estimate_pp(5, 0.99)["pp"] > estimate_pp(5, 0.95)["pp"]
    assert estimate_pp(5, 0.98, 0)["pp"] > estimate_pp(5, 0.98, 3)["pp"]
    assert estimate_pp(5, 0.98, 0, 500, 1000)["pp"] < estimate_pp(5, 0.98, 0, 1000, 1000)["pp"]
    assert estimate_pp(6, 0.98)["pp"] > estimate_pp(5, 0.98)["pp"]
    assert estimate_pp(5, 0.98, mods=1)["pp"] == pytest.approx(estimate_pp(5, 0.98)["pp"] * 0.9, rel=1e-3)


def test_unsupported_inputs():
    assert estimate_pp(5, mode=3) is None
    assert estimate_pp(None) is None
    assert estimate_pp(0) is None


def test_stars_for_pp_inverts():
    s = stars_for_pp(200, 0.98)
    assert estimate_pp(s, 0.98, 0, None, None, 1000, 600, 8.5, 9.3)["pp"] == pytest.approx(200, abs=2)


def test_pp_for_map_uses_counts():
    m = {"stars": 5.0, "mode": 0, "od": 8, "ar": 9, "circles": 600, "sliders": 300, "spinners": 2, "max_combo": 1300}
    assert pp_for_map(m, 0.98)["pp"] > 0
    assert pp_for_map({**m, "mode": 1}) is None
