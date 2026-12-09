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
    assert json.loads(get(server, "/api/stats?source=local")[2])["maps"] == 5
    assert len(json.loads(get(server, "/api/local/history")[2])["results"]) == 15
    assert json.loads(get(server, "/api/local/stats")[2])["plays"] == 15
    assert "weakest" in json.loads(get(server, "/api/local/practice")[2])
    assert json.loads(get(server, "/api/overlay")[2])["latest"]["grade"]
    assert get(server, "/api/recommend?like=999999")[0] == 400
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
