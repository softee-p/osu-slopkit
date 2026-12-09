import shutil
import time

import pytest

from osutk import cli, legacydb, library
from osutk.server import make_server, serve_in_thread
from mock_tosu import MockTosu
from test_phase2_cli_server import WRITE, req, run, season  # noqa: F401


@pytest.fixture()
def libdb(tmp_path, fx):
    shutil.copytree(fx / "osu_library", tmp_path / "osu")
    db = tmp_path / "l.sqlite"
    assert cli.main(["--db", str(db), "scan", str(tmp_path / "osu")]) == 0
    return tmp_path, db


def test_cli_library_and_collections(libdb, capsys):
    tmp, db = libdb
    d = ["--db", str(db)]
    rc, out = run(capsys, *d, "library", "scan")
    assert rc == 0 and "6 set folders" in out.out and "[redundant]" in out.out and "broken.osu" in out.out
    rc, out = run(capsys, *d, "library", "cleanup")
    assert rc == 0 and "would move 4 files" in out.out and "dry run" in out.out
    assert (tmp / "osu" / "Songs" / "Leftover folder").exists()
    rc, out = run(capsys, *d, "library", "cleanup", "--apply")
    assert rc == 0 and "moved 4 files" in out.out and "undo with" in out.out
    rc, out = run(capsys, *d, "library", "strip", "--videos", "--apply")
    assert "moved 1 files" in out.out
    rc, out = run(capsys, *d, "library", "quarantine")
    assert "remove videos" in out.out and "cleanup" in out.out
    rc, out = run(capsys, *d, "library", "undo", "--apply")
    assert "restored 1 files" in out.out
    assert (tmp / "osu" / "Songs" / "900010 Lib Fixtures - Alpha" / "intro.mp4").exists()
    rc, out = run(capsys, *d, "collections", "list")
    assert "Warmup" in out.out and "Tourney" in out.out
    rc, out = run(capsys, *d, "collections", "create", "Fresh", "9100010")
    assert rc == 0 and "Fresh: new -> 1 maps" in out.out and "dry run" in out.out
    rc, out = run(capsys, *d, "collections", "create", "Fresh", "9100010", "--apply")
    assert "backup:" in out.out
    rc, out = run(capsys, *d, "collections", "merge", "Warmup", "Tourney", "--into", "All", "--apply")
    assert "All: new -> 3 maps" in out.out
    rc, out = run(capsys, *d, "collections", "rename", "All", "Everything", "--apply")
    rc, out = run(capsys, *d, "collections", "show", "Everything")
    assert out.out.count("Lib Fixtures") == 3
    rc, out = run(capsys, *d, "collections", "export", str(tmp / "c.csv"))
    assert rc == 0 and "wrote 4 collections" in out.out
    assert run(capsys, *d, "collections", "export", str(tmp / "c.csv"))[0] != 0
    rc, out = run(capsys, *d, "collections", "delete", "Fresh", "--apply")
    assert "deleted" in out.out
    rc, out = run(capsys, *d, "library", "backups")
    assert out.out.count("collection.db.") == 4
    name = out.out.split()[0]
    rc, out = run(capsys, *d, "library", "restore", name, "--apply")
    assert rc == 0 and "restored collection.db" in out.out


def test_cli_share_and_tosu(season, capsys):  # noqa: F811
    tmp, db = season
    d = ["--db", str(db)]
    rc, out = run(capsys, *d, "share", "site", "-o", str(tmp / "site"))
    assert rc == 0 and "wrote 5 pages" in out.out and (tmp / "site" / "index.html").is_file()
    rc, out = run(capsys, *d, "share", "radar", "-o", str(tmp / "r.png"))
    assert rc == 0 and (tmp / "r.png").read_bytes()[:4] == b"\x89PNG"
    rc, out = run(capsys, *d, "share", "session", "--format", "svg", "-o", str(tmp / "s.svg"))
    assert rc == 0 and (tmp / "s.svg").read_text().startswith("<svg")
    assert run(capsys, *d, "share", "site")[0] != 0
    rc, out = run(capsys, *d, "tosu", "status", "--url", "ws://127.0.0.1:9/websocket/v2")
    assert rc == 1 and "not reachable" in out.out
    assert run(capsys, *d, "tosu", "status", "--url", "ws://10.0.0.2:24050/websocket/v2")[0] != 0
    m = MockTosu()
    try:
        rc, out = run(capsys, *d, "tosu", "status", "--url", m.url)
        assert rc == 0 and "tosu is running" in out.out and "Alpha" in out.out
        rc, out = run(capsys, *d, "tosu", "watch", "--url", m.url, "--count", "2")
        assert rc == 0 and out.out.count("combo") == 2 and "combo  400" in out.out
    finally:
        m.close()


@pytest.fixture()
def lsrv(libdb):
    tmp, db = libdb
    s, _ = serve_in_thread(db, port=0)
    yield s.server_address[1], tmp
    s.shutdown()
    s.server_close()


def test_server_library_endpoints(lsrv):
    port, tmp = lsrv
    root = tmp / "osu"
    s, d = req(port, "GET", "/api/library")
    assert s == 200 and d["sets"] == 6 and len(d["broken"]) == 2
    s, d = req(port, "GET", "/api/collections")
    assert s == 200 and [c["name"] for c in d["collections"]] == ["Warmup", "Tourney"]
    assert req(port, "POST", "/api/library/cleanup", {}, {"Content-Type": "application/json"})[0] == 403
    s, d = req(port, "POST", "/api/library/cleanup", {}, WRITE)
    assert s == 200 and not d["applied"] and d["files"] == 4 and (root / "Songs" / "Leftover folder").exists()
    s, d = req(port, "POST", "/api/library/cleanup", {"apply": True}, WRITE)
    assert s == 200 and d["applied"] and not (root / "Songs" / "Leftover folder").exists()
    s, d = req(port, "POST", "/api/library/strip", {"videos": False, "match": "Alpha"}, WRITE)
    assert s == 200 and d["files"] == 1 and not d["applied"]
    s, d = req(port, "POST", "/api/library/undo", {}, WRITE)
    assert s == 200 and d["restore"] == 4 and not d["applied"]
    s, d = req(port, "POST", "/api/library/undo", {"apply": True}, WRITE)
    assert s == 200 and d["applied"] and (root / "Songs" / "Leftover folder" / "readme.txt").exists()
    s, d = req(port, "POST", "/api/collections", {"op": "create", "name": "Web", "maps": ["9100011"]}, WRITE)
    assert s == 200 and not d["applied"] and "Web" not in {c.name for c in legacydb.read_collections((root / "collection.db").read_bytes())[1]}
    s, d = req(port, "POST", "/api/collections", {"op": "create", "name": "Web", "maps": ["9100011"], "apply": True}, WRITE)
    assert s == 200 and d["applied"] and library.list_backups(root)
    assert req(port, "POST", "/api/collections", {"op": "create", "name": "Web", "apply": True}, WRITE)[0] == 400
    assert req(port, "POST", "/api/collections", {"op": "import", "file": "/etc/passwd"}, WRITE)[0] == 400
    assert req(port, "POST", "/api/collections", {"op": "rename", "name": "nope", "new": "x"}, WRITE)[0] == 404
    for p in ("/static/phase3.js", "/overlay"):
        assert req(port, "GET", p)[0] == 200


def test_server_share_endpoints(season):  # noqa: F811
    tmp, db = season
    s, _ = serve_in_thread(db, port=0)
    port = s.server_address[1]
    try:
        st, d = req(port, "GET", "/api/share/info")
        assert st == 200 and d["png"] and d["sessions"] > 0 and d["replays"]
        for kind in ("session", "pb", "radar", "replay"):
            st, body = req(port, "GET", f"/api/share/card.svg?kind={kind}")
            assert st == 200 and body.startswith(b"<svg")
        st, body = req(port, "GET", "/api/share/card.png?kind=radar")
        assert st == 200 and body[:4] == b"\x89PNG"
        assert req(port, "GET", "/api/share/card.svg?kind=bad")[0] == 400
        st, d = req(port, "POST", "/api/share/site", {}, WRITE)
        assert st == 201 and len(d["pages"]) == 5 and "share" in d["folder"]
        st, d = req(port, "GET", "/api/overlay/live")
        assert st == 200 and d == {"enabled": False}
    finally:
        s.shutdown()
        s.server_close()


def test_server_overlay_live_from_mock_tosu(season):  # noqa: F811
    tmp, db = season
    m = MockTosu(forever=True)
    srv = make_server(db, port=0, tosu_url=m.url)
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        for _ in range(60):
            st, d = req(port, "GET", "/api/overlay/live")
            if d.get("connected") and d.get("live"):
                break
            time.sleep(0.05)
        assert d["enabled"] and d["connected"] and d["live"]["play"]["combo"] in (321, 400) and d["live"]["map"]["title"] == "Alpha"
    finally:
        srv.tosu.stop()
        srv.shutdown()
        srv.server_close()
        m.close()
    with pytest.raises(ValueError):
        make_server(db, port=0, tosu_url="ws://8.8.8.8:24050/websocket/v2")


def test_overlay_can_be_framed_by_the_app_only(lsrv):
    port, _ = lsrv
    c = __import__("http.client").client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("GET", "/overlay", headers={"Host": f"127.0.0.1:{port}"})
    csp = c.getresponse().getheader("Content-Security-Policy")
    assert "frame-ancestors 'self'" in csp and "connect-src 'self'" in csp
