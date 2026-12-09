import json
import shutil
from pathlib import Path

import pytest

from osutk import legacydb, library, local
from osutk.store import connect


@pytest.fixture()
def lib(tmp_path, fx):
    root = tmp_path / "osu"
    shutil.copytree(fx / "osu_library", root)
    c = connect(tmp_path / "l.sqlite")
    local.scan(c, root)
    yield c, root
    c.close()


def cols_on_disk(root):
    return {c.name: c.md5s for c in legacydb.read_collections((root / "collection.db").read_bytes())[1]}


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_report_finds_duplicates_broken_media_and_empty(lib):
    c, root = lib
    r = library.library_report(c, root)
    assert r["sets"] == 6 and r["maps"] == 5
    assert len(r["duplicates"]["same_md5"]) == 1 and len(r["duplicates"]["same_md5"][0]["paths"]) == 2
    (g,) = r["duplicates"]["same_set"]
    keep = [Path(f["folder"]).name for f in g["folders"] if f["keep"]]
    red = [Path(f["folder"]).name for f in g["folders"] if f["redundant"]]
    assert keep == ["900010 Lib Fixtures - Alpha"] and red == ["900010 Lib Fixtures - Alpha (2)"]
    broken = {Path(b["path"]).name: b["problems"] for b in r["broken"]}
    assert "broken.osu" in broken and any("song.mp3" in p for ps in broken.values() for p in ps)
    media = " ".join(p for b in r["missing_media"] for p in b["problems"])
    assert "missing.png" in media and "intro.mp4" in media
    assert [Path(p).name for p in r["empty_folders"]] == ["Leftover folder"]
    assert r["media"]["backgrounds"] == 3 and r["media"]["videos"] == 1


def test_collection_ops_dry_run_by_default_then_backup_and_write(lib):
    c, root = lib
    before = (root / "collection.db").read_bytes()
    alpha = library.resolve_md5s(c, ["9100010"])[0]
    r = library.change_collections(c, "create", name="Fresh", maps=[alpha], root=root)
    assert not r["applied"] and r["changes"] == [{"name": "Fresh", "before": None, "after": 1}]
    assert (root / "collection.db").read_bytes() == before and not (root / library.BACKUP_DIR).exists()
    r = library.change_collections(c, "create", True, root, name="Fresh", maps=[alpha])
    assert r["applied"] and Path(r["backup"]).read_bytes() == before
    assert cols_on_disk(root)["Fresh"] == [alpha]
    library.change_collections(c, "rename", True, root, name="Fresh", new="Fresher")
    library.change_collections(c, "add", True, root, name="Fresher", maps=["7571f7316744d50a599650e3ad2206fe"])
    library.change_collections(c, "remove", True, root, name="Fresher", maps=[alpha])
    assert cols_on_disk(root)["Fresher"] == ["7571f7316744d50a599650e3ad2206fe"]
    r = library.change_collections(c, "merge", True, root, names=["Warmup", "Tourney"], into="All", delete_sources=True)
    on = cols_on_disk(root)
    assert "Warmup" not in on and "Tourney" not in on and len(on["All"]) == 3
    library.change_collections(c, "delete", True, root, name="All")
    assert set(cols_on_disk(root)) == {"Fresher"}
    assert len(library.list_backups(root)) >= 6
    assert not list(root.glob("*.tmp"))
    with pytest.raises(ValueError):
        library.change_collections(c, "create", root=root, name="Fresher")
    with pytest.raises(LookupError):
        library.change_collections(c, "rename", root=root, name="nope", new="x")
    with pytest.raises(LookupError):
        library.resolve_md5s(c, ["123456789"])


def test_import_export_roundtrip(lib, tmp_path):
    c, root = lib
    for fmt in ("json", "csv", "db"):
        out = tmp_path / f"cols.{fmt}"
        r = library.export_collections(c, out, root=root)
        assert r["collections"] == 2 and r["maps"] == 3 and out.is_file()
        with pytest.raises(FileExistsError):
            library.export_collections(c, out, root=root)
        assert library.import_file(out) == {"Warmup": cols_on_disk(root)["Warmup"], "Tourney": cols_on_disk(root)["Tourney"]}
    data = json.loads((tmp_path / "cols.json").read_text())
    assert "Warmup" in json.dumps(data)
    r = library.change_collections(c, "import", True, root, file=str(tmp_path / "cols.csv"), into="Everything")
    assert len(cols_on_disk(root)["Everything"]) == 3
    (tmp_path / "x.txt").write_text("hello")
    with pytest.raises(ValueError):
        library.import_file(tmp_path / "x.txt")


def test_cleanup_and_strip_are_reversible(lib):
    c, root = lib
    start = snapshot(root)
    dry = library.cleanup(c, root=root)
    assert not dry["applied"] and dry["files"] == 4 and snapshot(root) == start
    done = library.cleanup(c, True, include_broken=True, root=root)
    assert done["applied"] and done["files"] == 5
    songs = root / "Songs"
    assert not (songs / "Leftover folder").exists() and not (songs / "900010 Lib Fixtures - Alpha (2)").exists()
    assert not (songs / "900013 Lib Fixtures - Broken" / "broken.osu").exists()
    man = json.loads((root / library.QUARANTINE_DIR / done["batch"] / "manifest.json").read_text())
    assert man["action"] == "cleanup" and len(man["items"]) == 5 and all(len(i["sha256"]) == 64 for i in man["items"])
    s = library.strip_media(c, backgrounds=True, videos=False, root=root, apply=True)
    assert s["files"] == 2 and not (songs / "900010 Lib Fixtures - Alpha" / "bg.jpg").exists()
    assert [b["batch"] for b in library.list_quarantine(root)] == [s["batch"], done["batch"]]
    u = library.undo(root, "last")
    assert u["restore"] == 2 and not u["applied"] and not (songs / "900010 Lib Fixtures - Alpha" / "bg.jpg").exists()
    library.undo(root, "last", True)
    library.undo(root, done["batch"], True)
    after = {k: v for k, v in snapshot(root).items() if not k.startswith(library.QUARANTINE_DIR)}
    assert after == start
    assert all(b["undone_at"] for b in library.list_quarantine(root))
    with pytest.raises(LookupError):
        library.undo(root, "last", True)  # nothing left to undo


def test_undo_never_overwrites(lib):
    c, root = lib
    res = library.strip_media(c, backgrounds=False, videos=True, root=root, apply=True)
    vid = root / "Songs" / "900010 Lib Fixtures - Alpha" / "intro.mp4"
    vid.write_bytes(b"new video the user put back")
    u = library.undo(root, res["batch"], True)
    assert u["restore"] == 0 and len(u["conflicts"]) == 1
    assert vid.read_bytes() == b"new video the user put back"
    assert library.list_quarantine(root)[0]["files"] == 1  # still kept in quarantine


def test_quarantine_refuses_outside_root(lib, tmp_path):
    c, root = lib
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("x")
    with pytest.raises(ValueError):
        library.quarantine(root, [(outside, "test")], "test", True)
    assert outside.exists()


def test_restore_backup(lib):
    c, root = lib
    before = (root / "collection.db").read_bytes()
    library.change_collections(c, "delete", True, root, name="Warmup")
    (b,) = library.list_backups(root)
    r = library.restore_backup(root, b["file"])
    assert not r["applied"] and "Warmup" not in cols_on_disk(root)
    r = library.restore_backup(root, b["file"], True)
    assert (root / "collection.db").read_bytes() == before and Path(r["backup_of_current"]).is_file()
    with pytest.raises(LookupError):
        library.restore_backup(root, "nope.bak")
    (root / library.BACKUP_DIR / "evil.txt.2026-01-01-000000.bak").write_bytes(b"x")
    with pytest.raises(ValueError):
        library.restore_backup(root, "evil.txt.2026-01-01-000000.bak", True)
