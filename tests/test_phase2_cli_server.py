import http.client
import json
import shutil

import pytest

from osutk import cli, fixtures
from osutk.server import serve_in_thread
from osutk.store import connect


@pytest.fixture()
def season(tmp_path, fx):
    shutil.copytree(fx / "osu_season", tmp_path / "osu")
    shutil.copytree(fx / "lazer", tmp_path / "lazer")
    db = tmp_path / "s.sqlite"
    assert cli.main(["--db", str(db), "scan", str(tmp_path / "osu")]) == 0
    return tmp_path, db


def run(capsys, *args):
    rc = cli.main(list(args))
    return rc, capsys.readouterr()


def test_cli_progress_goals_drills(season, capsys):
    tmp, db = season
    rc, out = run(capsys, "--db", str(db), "progress")
    assert rc == 0 and "skill radar" in out.out and "TILT" in out.out and "personal bests" in out.out
    rc, out = run(capsys, "--db", str(db), "goals", "add", "plays", "10", "--period", "all")
    assert rc == 0 and "added goal 1" in out.out
    rc, out = run(capsys, "--db", str(db), "goals")
    assert "#1 done" in out.out
    assert run(capsys, "--db", str(db), "goals", "add")[0] == 2
    assert run(capsys, "--db", str(db), "goals", "remove", "--id", "1")[0] == 0
    rc, out = run(capsys, "--db", str(db), "drills")
    assert rc == 0 and "jump" in out.out and "180-199 BPM" in out.out
    rc, out = run(capsys, "--db", str(db), "drills", "--make", "1", "--rate", "0.9", "--out", str(tmp / "gen"))
    assert rc == 0 and "drill jump" in out.out


def test_cli_mapgen(season, capsys):
    tmp, db = season
    md5 = __import__("hashlib").md5(fixtures.pattern_map().encode()).hexdigest()
    rc, out = run(capsys, "--db", str(db), "mapgen", md5, "--cut-auto", "misses", "--length", "6", "--od", "9", "--out", str(tmp / "gen"))
    assert rc == 0 and "BeatmapID 0" in out.out and "replay misses" in out.out
    rc, out = run(capsys, "--db", str(db), "mapgen", md5, "--cut", "0:01-0:04", "--dry-run")
    assert rc == 0 and "would write" in out.out and "osutk generated" in out.out
    assert not list((tmp / "osu" / "Songs").glob("osutk generated*"))  # dry run wrote nothing
    assert run(capsys, "--db", str(db), "mapgen", "nope")[0] == 1


def test_cli_lazer(season, capsys):
    tmp, db = season
    rc, out = run(capsys, "--db", str(db), "lazer", "scan", str(tmp / "lazer"))
    assert rc == 0 and "Realm header found" in out.out
    osr = next((tmp / "lazer" / "exports").glob("*.osr"))
    rc, out = run(capsys, "--db", str(db), "lazer", "replay", str(osr))
    assert rc == 0 and "lazer replay" in out.out and "classic" in out.out and "lazer scoring" in out.out
    rc, out = run(capsys, "--db", str(db), "lazer", "info")
    assert "works:" in out.out and "client.realm" in out.out
    rc, out = run(capsys, "--db", str(db), "lazer", "skin", str(next((tmp / "lazer" / "exports").glob("*.osk"))))
    assert "Quiet Graphite" in out.out
    rc, out = run(capsys, "--db", str(db), "lazer", "import-osz", str(next((tmp / "lazer" / "exports").glob("*.osz"))),
                  "--library", str(tmp / "lib"))
    assert rc == 0 and "indexed 1" in out.out
    file = tmp / "osu" / "Songs" / "900003 osutk Fixtures - Replay Study" / "osutk Fixtures - Replay Study (fixture-bot) [Analysis].osu"
    rc, out = run(capsys, "--db", str(db), "pp", "--file", str(file), "--lazer", "--n300", "60", "--misses", "1", "--slider-ends", "14")
    assert rc == 0 and "scoring: lazer" in out.out


@pytest.fixture()
def srv(season):
    tmp, db = season
    c = connect(db)
    from osutk import lazer
    lazer.scan_lazer(c, tmp / "lazer")
    c.close()
    s, _ = serve_in_thread(db, port=0)
    yield s.server_address[1], tmp
    s.shutdown()
    s.server_close()


def req(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = {"Host": f"127.0.0.1:{port}"}
    h.update(headers or {})
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse()
    data = r.read()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, data


WRITE = {"Content-Type": "application/json", "X-Osutk": "1"}


def test_server_phase2_reads(srv):
    port, _ = srv
    s, d = req(port, "GET", "/api/progress")
    assert s == 200 and d["plays"] == 151 and len(d["radar"]["axes"]) == 5
    s, d = req(port, "GET", "/api/drills")
    assert s == 200 and d["kind"] == "jump"
    s, d = req(port, "GET", "/api/mapgen/maps")
    assert s == 200 and d["maps"] and "ffmpeg" in d
    md5 = __import__("hashlib").md5(fixtures.pattern_map().encode()).hexdigest()
    s, d = req(port, "GET", f"/api/mapgen/preview?map={md5}&od=9&cut_auto=density&length=5")
    assert s == 200 and d["summary"]["od"] == 9 and d["density"] and "text" not in d
    s, d = req(port, "GET", "/api/lazer")
    assert s == 200 and len(d["replays"]) == 1 and d["realm"]["realm_header"]
    for page in ("/static/phase2.js", "/"):
        assert req(port, "GET", page)[0] == 200


def test_server_writes_need_header_json_and_same_origin(srv):
    port, tmp = srv
    body = {"kind": "plays", "target": 5, "period": "week"}
    assert req(port, "POST", "/api/goals", body, {"Content-Type": "application/json"})[0] == 403
    assert req(port, "POST", "/api/goals", body, {"X-Osutk": "1", "Content-Type": "text/plain"})[0] == 403
    assert req(port, "POST", "/api/goals", body, {**WRITE, "Origin": "http://evil.example"})[0] == 403
    assert req(port, "POST", "/api/goals", body, {**WRITE, "Host": "evil.example"})[0] == 403
    s, d = req(port, "POST", "/api/goals", body, {**WRITE, "Origin": f"http://127.0.0.1:{port}"})
    assert s == 201 and d["id"] == 1
    assert req(port, "POST", "/api/goals", {"kind": "bad", "target": 1}, WRITE)[0] == 400
    assert req(port, "POST", "/api/goals/delete", {"id": 1}, WRITE)[0] == 200
    assert req(port, "POST", "/api/goals/delete", {"id": 1}, WRITE)[0] == 404


def test_server_mapgen_and_drills(srv):
    port, tmp = srv
    md5 = __import__("hashlib").md5(fixtures.pattern_map().encode()).hexdigest()
    s, d = req(port, "POST", "/api/mapgen", {"map": md5, "cs": 5, "cut": "0:01-0:05"}, WRITE)
    assert s == 201 and d["path"].startswith(str(tmp / "osu" / "Songs" / "osutk generated"))
    s, g = req(port, "GET", "/api/generated")
    assert len(g["generated"]) == 1 and g["generated"][0]["exists"]
    s, d = req(port, "POST", "/api/drills/make", {"count": 1, "rate": 0.9}, WRITE)
    assert s == 201 and len(d["made"]) == 1
    assert req(port, "POST", "/api/mapgen", {"map": md5, "rate": 5}, WRITE)[0] == 400
