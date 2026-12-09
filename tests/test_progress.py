import shutil
from datetime import date, datetime, timedelta, timezone

import pytest

from osutk import local, progress
from osutk.store import connect

UTC = timezone.utc
T0 = datetime(2026, 11, 2, 18, 0, tzinfo=UTC)


def play(minutes, acc=0.97, miss=0, md5="a", pp=None, ur=None, **kw):
    return {"played_at": (T0 + timedelta(minutes=minutes)).isoformat(), "accuracy": acc, "miss": miss, "beatmap_md5": md5,
            "pp_estimate": pp, "ur": ur, "max_combo": 100, "map_max_combo": 100, "title": "T", "version": "V", **kw}


def test_sessions_split_on_gaps():
    ps = [play(0), play(10), play(35), play(80), play(85)]
    ss = progress.sessions(ps)
    assert [s["plays"] for s in ss] == [3, 2]  # 35 -> 80 is a 45 min gap
    assert ss[0]["minutes"] == 35


def test_streaks():
    tz = UTC
    days = [date(2026, 11, d) for d in (1, 2, 3, 5, 6, 7, 8)]
    ps = [{"played_at": datetime(d.year, d.month, d.day, 12, tzinfo=UTC).isoformat()} for d in days]
    s = progress.streaks(ps, today=date(2026, 11, 9), tz=tz)
    assert s["longest"] == 4 and s["current"] == 4 and s["longest_range"] == ["2026-11-05", "2026-11-08"]
    assert progress.streaks(ps, today=date(2026, 11, 12), tz=tz)["current"] == 0
    assert progress.streaks([], tz=tz)["current"] == 0


def test_streak_days_follow_local_time_zone():
    # 23:30 UTC on 1 Nov is 2 Nov in UTC+8
    ps = [{"played_at": "2026-11-01T23:30:00+00:00"}, {"played_at": "2026-11-01T01:00:00+00:00"}]
    plus8 = timezone(timedelta(hours=8))
    assert progress.streaks(ps, today=date(2026, 11, 2), tz=plus8)["current"] == 2
    assert progress.streaks(ps, today=date(2026, 11, 1), tz=UTC)["current"] == 1


def test_tilt_acc_drop_and_retry_spike_in_plain_words():
    ps = [play(i * 3, acc=0.97) for i in range(5)] + [play(15 + i * 3, acc=0.92 - i * 0.01, md5="b") for i in range(5)]
    t = progress.tilt(ps)
    kinds = {x["kind"] for x in t}
    assert kinds == {"acc_drop", "retry_spike"}
    drop = next(x for x in t if x["kind"] == "acc_drop")
    assert drop["value"] >= 2.5 and "break" in drop["text"]
    assert "5 times" in next(x for x in t if x["kind"] == "retry_spike")["text"]


def test_no_tilt_on_a_steady_session():
    assert progress.tilt([play(i * 4, acc=0.96 + (i % 2) * 0.004, md5=str(i)) for i in range(10)]) == []


def test_tilt_ur_rise():
    ps = [play(i * 4, md5=str(i), ur=u) for i, u in enumerate([100, 104, 120, 130])]
    t = progress.tilt(ps)
    assert [x["kind"] for x in t] == ["ur_rise"] and "unstable rate" in t[0]["text"]


def test_pbs():
    ps = [play(0, pp=100, md5="a"), play(5, pp=90, md5="a"), play(10, pp=120, md5="a"), play(15, pp=80, md5="b"),
          play(20, pp=85, md5="b"), play(25, acc=0.9, md5="c"), play(30, acc=0.95, md5="c")]
    r = progress.pbs(ps)
    kinds = [(a["kind"], a["beatmap_md5"], a["value"]) for a in r["alerts"]]
    assert ("pp_pb", "a", 120) in kinds and ("map_pb", "b", 85) in kinds and ("map_pb", "c", 95.0) in kinds
    assert not any(k == "map_pb" and m == "a" for k, m, _ in kinds)  # the overall PB replaces the map PB
    assert r["best_pp"] == 120
    since = (T0 + timedelta(minutes=18)).isoformat()
    assert [a["beatmap_md5"] for a in progress.pbs(ps, since=since)["alerts"]] == ["c", "b"]


def test_radar_axes_bounded_and_explained():
    ps = [play(i, acc=0.95, pp=150, pp_aim=80, pp_speed=50, length_s=200 if i % 2 else 60, mode=0, ur=150) for i in range(10)]
    r = progress.radar(ps)
    assert set(r["axes"]) == {"aim", "speed", "accuracy", "stamina", "consistency"}
    assert all(0 <= v <= 100 for v in r["axes"].values())
    assert all(r["notes"][k] for k in r["axes"])
    assert progress.radar([])["axes"]["aim"] is None


def test_goals_crud_and_progress(conn):
    gid = progress.add_goal(conn, "plays", 3, "all")
    progress.add_goal(conn, "ur_below", 120, "all", "steady")
    with pytest.raises(ValueError):
        progress.add_goal(conn, "nonsense", 1)
    with pytest.raises(ValueError):
        progress.add_goal(conn, "avg_acc", 120)
    with pytest.raises(ValueError):
        progress.add_goal(conn, "plays", -1)
    goals = progress.list_goals(conn)
    assert len(goals) == 2
    ps = [play(0, ur=150), play(5, ur=110)]
    g = progress.goal_progress(goals[0], ps, now=T0 + timedelta(minutes=10), tz=UTC)
    assert g["value"] == 2 and not g["done"] and g["fraction"] == pytest.approx(0.667, abs=0.001)
    u = progress.goal_progress(goals[1], ps, now=T0, tz=UTC)
    assert u["value"] == 110 and u["done"]
    s = progress.goal_progress({"kind": "plays", "target": 1, "period": "session"}, ps, now=T0 + timedelta(hours=3), tz=UTC)
    assert s["value"] == 0  # the session ended
    assert progress.remove_goal(conn, gid) and not progress.remove_goal(conn, gid)


def test_dashboard_on_season(tmp_path, fx):
    shutil.copytree(fx / "osu_season", tmp_path / "osu")
    c = connect(tmp_path / "p.sqlite")
    local.scan(c, tmp_path / "osu")
    now = datetime(2026, 12, 8, 14, 0, tzinfo=UTC)
    d = progress.dashboard(c, now=now, tz=UTC)
    assert d["plays"] == 150 and d["radar"]["replays_with_ur"] == 6
    tilted = [s for s in d["sessions"] if s["tilt"]]
    assert len(tilted) == 1 and {t["kind"] for t in tilted[0]["tilt"]} >= {"acc_drop", "retry_spike"}
    assert d["streaks"]["current"] >= 1 and d["streaks"]["longest"] >= 5
    assert d["pbs"]["alerts"] and all(a["at"] >= (now - timedelta(days=7)).isoformat() for a in d["pbs"]["alerts"])
