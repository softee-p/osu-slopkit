import http.client
import json

import pytest

from osutk import legacydb
from osutk.server import make_server, serve_in_thread


@pytest.fixture()
def server(loaded):
    _, db = loaded
    srv, _t = serve_in_thread(db, port=0)
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def get(port, path, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("GET", path, headers={"Host": host or f"127.0.0.1:{port}"})
    r = c.getresponse()
    body = r.read()
    return r.status, dict(r.getheaders()), body


def test_pages(server):
    for path in ("/", "/overlay", "/static/app.js", "/static/app.css", "/static/overlay.js"):
        status, headers, body = get(server, path)
        assert status == 200, path
        assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert b"osu-toolkit" in get(server, "/")[2]
    assert get(server, "/static/../server.py")[0] == 404


def test_api(server):
    s = json.loads(get(server, "/api/summary")[2])
    assert s["dump_maps"] == 35 and s["local_scores"] == 15
    r = json.loads(get(server, "/api/search?stars_min=4&limit=5")[2])
    assert r["count"] == 5 and all(x["stars"] >= 4 for x in r["results"]) and "pp_estimate" in r["results"][0]
    assert json.loads(get(server, "/api/pp?stars=5&acc=98")[2])["estimate"]["pp"] > 0
    assert json.loads(get(server, "/api/pp?beatmap=1011&acc=0.97")[2])["map"]["beatmap_id"] == 1011
    assert json.loads(get(server, "/api/recommend?like=1011")[2])["kind"] == "similar"
    assert json.loads(get(server, "/api/recommend?pp=120")[2])["maps"]
    assert json.loads(get(server, "/api/recommend?user=7")[2])["kind"] == "user"
    assert json.loads(get(server, "/api/stats?source=local")[2])["maps"] == 6
    assert len(json.loads(get(server, "/api/local/history")[2])["results"]) == 15
    assert json.loads(get(server, "/api/local/stats")[2])["plays"] == 15
    assert "weakest" in json.loads(get(server, "/api/local/practice")[2])
    assert json.loads(get(server, "/api/overlay")[2])["latest"]["grade"]
    assert get(server, "/api/recommend?like=999999")[0] == 404
    assert get(server, "/api/nope")[0] == 404


def test_exports(server):
    st, h, body = get(server, "/export/report.html")
    assert st == 200 and b"<svg" in body and "unsafe-inline" in h["Content-Security-Policy"]
    assert get(server, "/export/search.csv?stars_min=5")[2].startswith(b"beatmap_id,")
    assert get(server, "/export/playlist.m3u?collection=Warmup")[2].startswith(b"#EXTM3U")
    data = get(server, "/export/collection.db?source=local&name=Mine")[2]
    assert legacydb.read_collections(data)[1][0].name == "Mine"


def test_host_header_check(server):
    assert get(server, "/api/summary", host="evil.example:80")[0] == 403


def test_refuses_public_bind(tmp_path):
    with pytest.raises(ValueError):
        make_server(tmp_path / "x.sqlite", host="0.0.0.0", port=0)


def test_pp_endpoint_exact_and_fallback(server):
    d = json.loads(get(server, "/api/local/history?limit=50")[2])
    md5 = next(r["beatmap_md5"] for r in d["results"] if r["version"] == "Hard")
    r = json.loads(get(server, f"/api/pp?source=local&beatmap={md5}&mods=HDDT&acc=97&misses=1")[2])
    assert r["estimate"]["engine"].startswith("rosu") and r["estimate"]["mods"] == 72 and r["estimate"]["clock_rate"] == 1.5
    r2 = json.loads(get(server, f"/api/pp?source=local&beatmap={md5}&n300=28&n100=2&misses=0&clock_rate=1.2")[2])
    assert r2["estimate"]["clock_rate"] == 1.2
    fb = json.loads(get(server, "/api/pp?stars=5&acc=98")[2])
    assert fb["estimate"]["engine"].startswith("fallback")
    s = json.loads(get(server, "/api/summary")[2])
    assert s["pp_engine"].startswith("rosu") and s["replays"] == 3


def test_replay_endpoints(server):
    reps = json.loads(get(server, "/api/replays")[2])["replays"]
    assert len(reps) == 3
    a = next(r for r in reps if r["player"] == "fixture_player" and r["mode"] == 0)
    b = next(r for r in reps if r["player"] == "fixture_rival")
    m = next(r for r in reps if r["mode"] == 3)
    res = json.loads(get(server, f"/api/replay/analyze?id={a['id']}")[2])
    assert res["summary"]["unstable_rate"] == 114.63 and res["aim_misses"] == 1 and res["tap_misses"] == 2
    assert res["objects"] and res["cursor"] and res["pp"]["engine"].startswith("rosu")
    assert json.loads(get(server, f"/api/replay/analyze?id={m['id']}")[2])["best_effort"]
    st, h, body = get(server, f"/api/replay/heatmap.svg?id={a['id']}")
    assert st == 200 and h["Content-Type"].startswith("image/svg+xml") and body.startswith(b"<svg")
    c = json.loads(get(server, f"/api/replay/compare?a={a['id']}&b={b['id']}")[2])
    assert c["misses_only_a"] == [20, 41, 52] and c["misses_only_b"] == [9, 33] and c["a"]["errors"]
    assert get(server, f"/api/replay/compare?a={a['id']}&b={m['id']}")[0] == 400
    assert get(server, "/api/replay/analyze?id=999")[0] == 404
