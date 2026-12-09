from osutk import analysis, drills, fixtures
from osutk.osufile import parse_osu


def test_find_patterns_on_known_map():
    pats = drills.find_patterns(parse_osu(fixtures.pattern_map()))
    kinds = [(p["kind"], p["count"]) for p in pats]
    assert kinds == [("stream", 16), ("jump", 12)] * 3
    assert all(179 <= p["bpm"] <= 182 for p in pats)
    s = next(p for p in pats if p["kind"] == "stream")
    j = next(p for p in pats if p["kind"] == "jump")
    assert s["spacing"] < 40 and j["spacing"] > 300


def test_non_std_maps_have_no_patterns():
    assert drills.find_patterns(parse_osu(fixtures.mania_map())) == []


def test_weakness_places_misses_in_patterns():
    text = fixtures.pattern_map()
    bm = parse_osu(text)
    pats = drills.find_patterns(bm)
    jump = next(p for p in pats if p["kind"] == "jump")
    aim = (jump["first"] + 2, jump["first"] + 5, jump["first"] + 8)
    rp, _ = fixtures.make_std_replay(text, "p", mu=0, sigma=10, seed=5, aim_miss=aim)
    w = drills.weakness_from([(analysis.analyze(rp, bm), bm)])
    assert w["weakest"]["kind"] == "jump" and w["weakest"]["band"] == 180
    assert w["totals"]["jump"]["misses"] == 3 and w["totals"]["stream"]["misses"] == 0
    assert w["weakest"]["aim"] == 3


def test_drill_plan_and_report(tmp_path, fx):
    import shutil
    from osutk import local, tools
    from osutk.store import connect
    shutil.copytree(fx / "osu_season", tmp_path / "osu")
    c = connect(tmp_path / "d.sqlite")
    local.scan(c, tmp_path / "osu")
    rep = tools.drill_report(c)
    assert rep["kind"] == "jump" and rep["band"] == 180 and rep["weakness"]["replays"] == 6
    assert rep["plan"][0]["title"] == "Pattern Lab"
    made = tools.make_drills(c, 1, rate=0.9, out=tmp_path / "gen")
    assert len(made) == 1 and "drill jump" in made[0]["version"]
    # generated drills are not suggested again as drill sources
    assert all("osutk" not in p["version"] for p in tools.drill_report(c)["plan"])
