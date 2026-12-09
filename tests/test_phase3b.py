"""Phase 3b: ML models, coach, tournament helpers, Discord presence. No outside network (see conftest)."""
import json
import shutil

import pytest

from osutk import cli, coach, insights, legacydb, ml, ml_train, offline, presence, tourney
from osutk.server import make_server
from osutk.store import connect
from mock_ollama import MockOllama
from test_phase2_cli_server import WRITE, req, run

np = pytest.importorskip("numpy")
SHIPPED = ml.MODEL_DIR


@pytest.fixture(scope="module")
def mldb(tmp_path_factory, fx):
    d = tmp_path_factory.mktemp("ml")
    db = d / "m.sqlite"
    c = connect(db)
    offline.import_dumps(c, [fx / "ml_dump"])
    c.close()
    return db


@pytest.fixture(scope="module")
def trained(tmp_path_factory, mldb):
    out = tmp_path_factory.mktemp("models")
    c = connect(mldb)
    r = ml_train.train_all(c, out, modes=(0,), seed=0, log=lambda *a: None)
    c.close()
    return out, r


@pytest.fixture()
def both(tmp_path, fx, mldb):
    """Your local season plays plus the ML fixture dump."""
    shutil.copytree(fx / "osu_season", tmp_path / "osu")
    db = tmp_path / "b.sqlite"
    shutil.copy(mldb, db)
    assert cli.main(["--db", str(db), "scan", str(tmp_path / "osu")]) == 0
    return tmp_path, db


# ---------- models ----------

def test_training_writes_small_models_with_sane_metrics(trained):
    out, r = trained
    names = {p.stem for p in out.glob("*-m0.json")}
    assert names == {"stars-m0", "embed-m0", "pp-m0", "profile-m0", "nextpb-m0"}
    card = json.loads((out / "card.json").read_text())
    m = {k: v["metrics"] for k, v in card["models"].items()}
    assert all("generated fixtures" in v["source"] for v in card["models"].values())
    assert m["stars-m0"]["r2"] > 0.9 and m["stars-m0"]["mae"] < m["stars-m0"]["mean_baseline_mae"] / 3
    assert m["pp-m0"]["median_abs_pct_error"] < 25
    assert m["nextpb-m0"]["auc"] > 0.7
    assert m["profile-m0"]["k"] == 6 and m["profile-m0"]["silhouette"] > 0.15
    rec = m["embed-m0"]["recommender"]
    assert rec["blend"] > rec["random"] and rec["blend"] > rec["stars_only"] * 0.8
    assert sum(p.stat().st_size for p in out.iterdir()) < 200_000


def test_training_is_deterministic(trained, mldb, tmp_path):
    out, _ = trained
    c = connect(mldb)
    ml_train.train_all(c, tmp_path, modes=(0,), seed=0, log=lambda *a: None, only={"stars", "profile", "nextpb"})
    c.close()
    for n in ("stars-m0", "profile-m0", "nextpb-m0"):
        a, b = (json.loads((x / f"{n}.json").read_text()) for x in (tmp_path, out))
        a.pop("trained_at"), b.pop("trained_at")
        assert a == b


def test_model_shapes_and_pure_python_matches_numpy(trained):
    out, _ = trained
    net = ml.load("stars-m0", out)
    assert len(net["mean"]) == len(ml.STAR_FEATURES) == len(net["std"])
    assert len(net["layers"][0]["W"][0]) == len(ml.STAR_FEATURES) if isinstance(net["layers"][0], dict) else True
    X = np.random.default_rng(1).normal(size=(20, len(ml.STAR_FEATURES)))
    Xr = X * np.array(net["std"]) + np.array(net["mean"])
    a = ml_train.mlp_np(net, Xr)
    b = [ml.mlp_forward(net, list(row)) for row in Xr]
    assert np.allclose(a, b, atol=1e-9)
    emb = ml.load("embed-m0", out)
    assert len(ml.embed({"stars": 4, "bpm": 180, "length": 120, "drain": 110, "ar": 9, "od": 8, "cs": 4, "hp": 5,
                         "circles": 300, "sliders": 150, "spinners": 1, "playcount": 100}, emb)) == len(emb["components"]) == emb["metrics"]["dims"]


def test_mods_are_mode_aware():
    m = {"ar": 9, "od": 8, "cs": 4, "hp": 5, "bpm": 180, "length": 120, "drain": 110}
    hr = ml.apply_mods(m, ml.HR)
    assert hr["cs"] == pytest.approx(5.2) and hr["ar"] == 10 and hr["od"] == 10
    taiko = ml.apply_mods({**m, "mode": 1}, ml.HR)
    assert taiko["cs"] == 4 and taiko["ar"] == 9 and taiko["od"] == 10  # HR only changes OD/HP in taiko
    dt = ml.apply_mods(m, ml.DT)
    assert dt["bpm"] == pytest.approx(270) and dt["length"] == pytest.approx(80) and dt["ar"] == pytest.approx(10.33, abs=0.01)
    ht = ml.apply_mods(m, ml.HT)
    assert ht["bpm"] == pytest.approx(135) and ht["ar"] < 9
    assert ml.apply_mods(m, 0)["ar"] == 9


def test_shipped_models_load_and_are_labelled_honestly():
    info = insights.models_info()
    names = {m["name"] for m in info["models"]}
    assert {"stars-m0", "stars-m1", "stars-m2", "stars-m3", "embed-m0", "pp-m1", "profile-m1", "nextpb-m1",
            "profile-m0", "nextpb-m0"} <= names
    card = info["card"]["models"]
    assert "data.ppy.sh" in card["stars-m0"]["source"] and "data.ppy.sh" in card["profile-m1"]["source"]
    assert "generated" in card["profile-m0"]["source"] and "generated" in card["nextpb-m0"]["source"]
    assert sum(p.stat().st_size for p in SHIPPED.iterdir()) < 5_000_000
    assert card["stars-m0"]["metrics"]["r2"] > 0.9


def test_predictions_and_insights_on_local_plays(both, trained):
    _, db = both
    out, _ = trained
    c = connect(db)
    p = insights.profile(c, models=out)
    assert p["player"].startswith("you") and p["label"] and len(p["percentiles"]) == len(ml.PROFILE_FEATURES)
    assert all(0 <= v <= 100 for v in p["percentiles"].values())
    n = insights.next_pb(c, models=out)
    assert 0 <= n["probability"] <= 1 and n["expected_next_pb"] >= n["best_pp"]
    r = insights.recommend(c, 5, models=out)
    played = {x["md5"] for x in insights.local_plays(c)}
    assert len(r["maps"]) == 5 and not played & {m["md5"] for m in r["maps"]}
    bad = [m for m in r["maps"] if not r["band"][0] <= m["stars"] <= r["band"][1]]
    assert not bad, (r["band"], bad)
    target = c.execute("SELECT beatmap_id FROM beatmaps WHERE mode = 0 LIMIT 1").fetchone()[0]
    s = insights.similar(c, str(target), 4, models=out)
    assert len(s["maps"]) == 4 and s["maps"][0]["similarity"] >= s["maps"][-1]["similarity"]
    assert target not in [m["beatmap_id"] for m in s["maps"]]
    st = insights.star_check(c, str(target), "DT", models=out)
    assert st["predicted"] > 0 and st["listed_with_mods_estimate"] > st["listed"]
    u = insights.profile(c, user_id=700057, mode=0, models=out)
    assert u["player"] == "ml_precision_57" and "precision" in u["label"]
    c.close()


def test_missing_data_gives_clear_errors(conn):
    with pytest.raises(LookupError):
        insights.profile(conn)
    with pytest.raises(LookupError):
        insights.next_pb(conn)


# ---------- coach ----------

def test_coach_rules_without_ollama(both):
    _, db = both
    c = connect(db)
    r = coach.coach(c)
    assert r["source"] == "rules" and len(r["notes"]) >= 3 and "weakest" in r["text"]
    assert "{facts}" in coach.PROMPT_TEMPLATE and "{notes}" in coach.PROMPT_TEMPLATE
    assert json.dumps(r["facts"]) in r["prompt"] or "plays" in r["prompt"]
    c.close()


def test_coach_with_mock_ollama(both):
    _, db = both
    c = connect(db)
    with MockOllama() as o:
        st = coach.ollama_status(o.url)
        assert st["running"] and st["models"] == ["llama3.2:latest"]
        r = coach.coach(c, True, o.url, "llama3.2")
        assert r["source"] == "ollama:llama3.2" and r["text"].startswith("Mock coach")
        method, path, body = o.requests[-1]
        assert path == "/api/generate" and body["stream"] is False and "weakest" in body["prompt"]
        bad = coach.coach(c, True, o.url, "missing-model")
        assert bad["source"] == "rules" and "not found" in bad["fallback_reason"]
    gone = coach.coach(c, True, o.url, "llama3.2")  # server stopped
    assert gone["source"] == "rules" and gone["fallback_reason"]
    c.close()


def test_coach_refuses_remote_urls_and_cloud_models():
    for u in ("http://example.com:11434", "http://10.0.0.5:11434", "https://127.0.0.1:11434", "http://ollama.com"):
        with pytest.raises(ValueError):
            coach.check_url(u)
    with pytest.raises(coach.CoachError):
        coach.check_model("gpt-oss:120b-cloud")
    assert coach.check_url("http://localhost:11434") == ("localhost", 11434)


# ---------- tournament ----------

def test_pool_slots_unique_sets_mapper_limit_and_stats(mldb, tmp_path):
    c = connect(mldb)
    pool = tourney.build_pool(c, "NM3 HD2 HR2 DT2 FM1 TB1", "4.0-5.0", seed=1)
    maps = pool["maps"]
    assert [m["slot"] for m in maps] == ["NM1", "NM2", "NM3", "HD1", "HD2", "HR1", "HR2", "DT1", "DT2", "FM1", "TB1"]
    assert len({m["beatmapset_id"] for m in maps}) == len(maps)
    counts = {}
    for m in maps:
        counts[m["creator"]] = counts.get(m["creator"], 0) + 1
    assert max(counts.values()) <= 2
    assert all(m["stars_estimated"] == (m["mods"] in ("HR", "DT")) for m in maps)
    st = pool["stats"]
    assert st["maps"] == 11 and set(st["slots"]) == {"NM", "HD", "HR", "DT", "FM", "TB"}
    assert tourney.build_pool(c, "NM3 HD2 HR2 DT2 FM1 TB1", "4.0-5.0", seed=1)["maps"] == maps  # deterministic
    for ext in ("json", "csv", "md", "db"):
        p = tourney.export_pool(pool, tmp_path / f"pool.{ext}")
        assert p.stat().st_size > 0
    with pytest.raises(FileExistsError):
        tourney.export_pool(pool, tmp_path / "pool.json")
    assert tourney.load_pool(tmp_path / "pool.json")["maps"][0]["slot"] == "NM1"
    _, cols = legacydb.read_collections((tmp_path / "pool.db").read_bytes())
    assert cols and sum(len(x.md5s) for x in cols) == 11
    with pytest.raises(ValueError):
        tourney.parse_slots("XX3")
    with pytest.raises(LookupError):
        tourney.build_pool(c, "NM3", "9.5-9.6")
    c.close()


def test_seeding_and_bracket(mldb):
    assert tourney.bracket_order(8) == [1, 8, 4, 5, 2, 7, 3, 6]
    c = connect(mldb)
    r = tourney.seed_players(c, top=6, groups=2)
    s = r["seeds"]
    assert [x["seed"] for x in s] == list(range(1, 7)) and s[0]["skill"] >= s[-1]["skill"]
    assert r["bracket_size"] == 8 and len(r["first_round"]) == 4 and len(r["groups"]) == 2
    byp = tourney.seed_players(c, top=6, method="pp")["seeds"]
    assert [x["pp"] for x in byp] == sorted([x["pp"] for x in byp], reverse=True)
    c.close()


# ---------- Discord ----------

class FakePresence:
    instances = []

    def __init__(self, client_id):
        self.client_id, self.updates, self.closed = client_id, [], False
        FakePresence.instances.append(self)

    def connect(self):
        pass

    def update(self, **kw):
        self.updates.append(kw)

    def clear(self):
        pass

    def close(self):
        self.closed = True


def test_presence_activity_and_bridge(both, monkeypatch):
    _, db = both
    a = presence.activity({"title": "T", "version": "V", "artist": "A", "stars": 5.1, "accuracy": 0.97, "pp": 200, "grade": "S"}, None,
                          {"plays": 12})
    assert "T" in a["details"] and a["state"]
    live = presence.activity(None, {"state": 2, "state_name": "play", "map": {"title": "Live", "version": "X", "artist": "B", "stars": 4.0},
                                    "play": {"accuracy": 99.1, "combo": 10, "misses": 0}}, None)
    assert "Live" in live["details"]
    with pytest.raises(ValueError):
        presence.PresenceBridge(None, db, presence_cls=FakePresence)
    monkeypatch.setenv("OSUTK_DISCORD_CLIENT_ID", "123456789")
    b = presence.PresenceBridge(None, db, interval=1, presence_cls=FakePresence)
    assert b.interval == presence.MIN_INTERVAL == 15
    assert b.tick() is True and b.tick() is False  # unchanged activity: no second update
    fp = FakePresence.instances[-1]
    assert fp.client_id == "123456789" and len(fp.updates) == 1 and fp.updates[0]["start"]
    b.stop()
    assert fp.closed and b.snapshot()["updates"] == 1


# ---------- CLI and server ----------

def test_cli_phase3b(both, capsys, tmp_path):
    _, db = both
    d = ["--db", str(db)]
    rc, out = run(capsys, *d, "ml", "info")
    assert rc == 0 and "stars-m0" in out.out and "generated fixtures" in out.out
    rc, out = run(capsys, *d, "ml", "profile")
    assert rc == 0 and "percentile" in out.out and "GENERATED" in out.out
    rc, out = run(capsys, *d, "ml", "next-pb")
    assert rc == 0 and "next 20 plays" in out.out
    rc, out = run(capsys, *d, "ml", "recommend", "-k", "3")
    assert rc == 0 and out.out.count("(id ") == 3
    rc, out = run(capsys, *d, "ml", "stars", "300000", "--mods", "HR")
    assert rc == 0 and "predicted from attributes" in out.out
    rc, out = run(capsys, *d, "ml", "similar", "300000", "-k", "3")
    assert rc == 0 and out.out.count("(id ") == 3
    rc, out = run(capsys, *d, "ml", "train", "--out", str(tmp_path / "m"), "--modes", "0", "--only", "stars")
    assert rc == 0 and (tmp_path / "m" / "stars-m0.json").exists()
    rc, out = run(capsys, *d, "coach")
    assert rc == 0 and "written by fixed rules" in out.out
    rc, out = run(capsys, *d, "coach", "--prompt")
    assert rc == 0 and "Facts" in out.out or "facts" in out.out
    with MockOllama() as o:
        rc, out = run(capsys, *d, "coach", "--ollama", "--url", o.url)
        assert rc == 0 and "Mock coach" in out.out and "local model" in out.out
        rc, out = run(capsys, *d, "coach", "--status", "--url", o.url)
        assert "llama3.2:latest" in out.out
    rc, out = run(capsys, *d, "coach", "--ollama", "--url", "http://example.com:11434")
    assert rc != 0 and "127.0.0.1" in out.err
    rc, out = run(capsys, *d, "tourney", "pool", "--slots", "NM2 HD1 HR1 DT1 TB1", "--stars", "4-5", "-o", str(tmp_path / "p.json"))
    assert rc == 0 and "TB1" in out.out and (tmp_path / "p.json").exists()
    rc, out = run(capsys, *d, "tourney", "stats", str(tmp_path / "p.json"))
    assert rc == 0 and "6 maps" in out.out
    rc, out = run(capsys, *d, "tourney", "seed", "--top", "4")
    assert rc == 0 and "#4" in out.out and "first round" in out.out
    rc, out = run(capsys, *d, "discord", "--once")
    assert rc != 0 and "application id" in out.err


def test_server_phase3b(both):
    _, db = both
    with MockOllama() as o:
        srv = make_server(db, port=0, coach_model="llama3.2", ollama_url=o.url)
        import threading
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            for path in ("/api/ml/models", "/api/ml/profile", "/api/ml/nextpb", "/api/ml/recommend?k=4",
                         "/api/ml/similar?map=300000&k=3", "/api/ml/stars?map=300000&mods=DT", "/api/coach", "/api/tourney/seed?top=4",
                         "/api/discord"):
                s, d = req(port, "GET", path)
                assert s == 200, (path, d)
            s, d = req(port, "GET", "/api/coach")
            assert d["ollama"]["enabled"] and d["ollama"]["running"] and d["source"] == "rules"
            s, d = req(port, "POST", "/api/coach/ollama", {}, WRITE)
            assert s == 200 and d["source"] == "ollama:llama3.2"
            s, d = req(port, "POST", "/api/coach/ollama", {})  # no X-Osutk header
            assert s == 403
            s, d = req(port, "POST", "/api/tourney/pool", {"slots": "NM2 HR1 DT1", "stars": "4-5"}, WRITE)
            assert s == 200 and len(d["maps"]) == 4
            s, d = req(port, "GET", "/api/ml/similar")
            assert s == 404
            s, d = req(port, "GET", "/api/discord")
            assert d == {"enabled": False}
        finally:
            srv.shutdown()
            srv.server_close()
    off = make_server(db, port=0)
    threading.Thread(target=off.serve_forever, daemon=True).start()
    try:
        s, d = req(off.server_address[1], "POST", "/api/coach/ollama", {}, WRITE)
        assert s == 404 and "off" in d["error"]
    finally:
        off.shutdown()
        off.server_close()
    with pytest.raises(coach.CoachError):
        make_server(db, port=0, coach_model="x-cloud")


def test_cli_discord_once_without_discord_running(both, capsys, monkeypatch):
    _, db = both
    pp = pytest.importorskip("pypresence")

    class NoDiscord(FakePresence):
        def connect(self):
            raise pp.exceptions.DiscordNotFound()

    monkeypatch.setattr(pp, "Presence", NoDiscord)
    rc, out = run(capsys, "--db", str(db), "discord", "--client-id", "123456789", "--once")
    assert rc != 0 and "couldn't reach the Discord app" in out.err and "Traceback" not in out.err
    monkeypatch.setattr(pp, "Presence", FakePresence)
    rc, out = run(capsys, "--db", str(db), "discord", "--client-id", "123456789", "--once")
    assert rc == 0 and "Discord presence works" in out.out and FakePresence.instances[-1].updates
