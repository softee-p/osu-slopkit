import os
import time

from osutk import local
from osutk.store import connect


def test_scan_and_incremental(tmp_path, fx):
    import shutil
    d = tmp_path / "osu"
    shutil.copytree(fx / "osu_install", d)
    c = connect(tmp_path / "l.sqlite")
    r = local.scan(c, d)
    assert r["scores"] == 15 and r["collections"] == 2 and r["osudb_maps"] == 5
    assert r["songs"]["parsed"] == 5 and r["local_maps"] == 6
    r2 = local.scan(c, d)
    assert r2["songs"] == {"parsed": 0, "unchanged": 5, "removed": 0, "errors": []}
    assert r["replays"]["parsed"] == 3 and r2["replays"]["parsed"] == 0 and r2["replays"]["unchanged"] == 3
    assert r2["scores"] == "unchanged"
    f = next((d / "Songs").rglob("*[[]Easy[]].osu"))
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
    next((d / "Songs").rglob("*[[]Keys[]].osu")).unlink()
    (d / "Songs" / "broken.osu").write_bytes(b"\xff\xfe garbage")
    r3 = local.scan(c, d)
    assert r3["songs"]["parsed"] == 2 and r3["songs"]["removed"] == 1 and r3["songs"]["unchanged"] == 3
    c.close()


def test_history_stats_practice(loaded):
    c, _ = loaded
    h = local.history(c, limit=100)
    assert len(h) == 15 and h[0]["played_at"] >= h[-1]["played_at"]
    hard = [x for x in h if x["version"] == "Hard"]
    assert all(x["pp_estimate"] for x in hard)
    assert all(x["pp_estimate"] and x["pp_engine"].startswith("rosu") for x in h if x["mode"] == 3)
    s = local.local_stats(c)
    assert s["plays"] == 15 and s["unique_maps"] == 4 and s["player_name"] == "fixture_player"
    assert len(s["accuracy_trend"]) == 5 and s["collections"][0] == {"name": "Warmup", "maps": 2}
    p = local.practice(c)
    assert p["weakest"][0]["version"] == "Hard" and p["weakest"][0]["plays"] == 5
    assert any(r["version"] == "Hard" for r in p["retry"])
    assert all(r["version"] != "Classic" for r in p["retry"])  # full combos are not retry suggestions
    assert p["accuracy_change_vs_previous_week"] is not None


def test_overlay(loaded):
    c, _ = loaded
    o = local.overlay(c)
    assert o["latest"]["version"] == "Easy" and o["session"]["plays"] >= 1


def test_missing_folder(conn, tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        local.scan(conn, tmp_path / "nope")


def test_rescan_fills_missing_star_ratings(tmp_path, fx):
    c = connect(tmp_path / "s.sqlite")
    local.scan(c, fx / "osu_install")
    c.execute("UPDATE local_beatmaps SET stars = NULL WHERE version = 'Hard'")
    r = local.scan(c, fx / "osu_install")
    assert r["songs"]["parsed"] == 1
    assert c.execute("SELECT stars FROM local_beatmaps WHERE version = 'Hard'").fetchone()[0] > 2
