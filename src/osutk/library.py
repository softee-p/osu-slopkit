"""Library tools for an osu! stable folder: collections, duplicates, broken maps, Songs cleanup and
background/video removal.

Safety rules (also in AGENTS.md):
- Everything that changes files is a dry run unless `apply=True`.
- collection.db (and osu!.db, if anything ever writes it) is copied to `<osu>/osutk backups/` first, then
  replaced atomically. Nothing in this module writes osu!.db; osu! notices moved files itself (F5 in song select).
- Files are never deleted. They are moved to `<osu>/osutk quarantine/<date time> <action>/files/...` with a
  manifest.json (original path, size, SHA-256), and `undo()` moves them back.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import legacydb
from .osufile import parse_osu
from .store import get_meta

BACKUP_DIR = "osutk backups"
QUARANTINE_DIR = "osutk quarantine"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"}
VIDEO_EXT = {".mp4", ".avi", ".flv", ".wmv", ".m4v", ".mkv", ".mov", ".mpg", ".mpeg", ".webm"}


def _now_tag() -> str:
    return datetime.now().strftime("%Y-%m-%d %H%M%S")


def osu_dir(conn=None, given=None) -> Path:
    d = given or (get_meta(conn, "osu_dir") if conn is not None else None)
    if not d:
        raise LookupError("no osu! folder known; run osutk scan <osu folder> or pass --osu-dir")
    p = Path(d).expanduser().resolve()
    if not p.is_dir():
        raise FileNotFoundError(f"osu! folder not found: {p}")
    return p


def songs_dir(conn, root: Path) -> Path:
    s = get_meta(conn, "songs_dir") if conn is not None else None
    return Path(s) if s and Path(s).is_dir() else root / "Songs"


# ---------------------------------------------------------------- backups
def backup(path: Path, root: Path) -> Path | None:
    """Copy a database file into `<osu>/osutk backups/` before it is written. Returns the copy."""
    path = Path(path)
    if not path.is_file():
        return None
    d = root / BACKUP_DIR
    d.mkdir(exist_ok=True)
    dst = d / f"{path.name}.{_now_tag().replace(' ', '-')}.bak"
    n = 1
    while dst.exists():
        n += 1
        dst = d / f"{path.name}.{_now_tag().replace(' ', '-')}-{n}.bak"
    shutil.copy2(path, dst)
    return dst


def list_backups(root: Path) -> list[dict]:
    d = root / BACKUP_DIR
    out = []
    for p in sorted(d.glob("*.bak"), reverse=True) if d.is_dir() else []:
        out.append({"file": p.name, "path": str(p), "of": p.name.split(".")[0] + "." + p.name.split(".")[1],
                    "size": p.stat().st_size, "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")})
    return out


def _atomic_write(path: Path, data: bytes):
    tmp = path.with_name(path.name + ".osutk-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def restore_backup(root: Path, backup_file: str, apply: bool = False) -> dict:
    src = (root / BACKUP_DIR / Path(backup_file).name)
    if not src.is_file():
        raise LookupError(f"backup not found: {backup_file}")
    target = root / re.sub(r"\.\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.bak$", "", src.name)
    if target.name not in ("collection.db", "osu!.db", "scores.db"):
        raise ValueError(f"not a known osu! database backup: {src.name}")
    out = {"restore": str(src), "to": str(target), "applied": False}
    if apply:
        out["backup_of_current"] = str(backup(target, root)) if target.exists() else None
        _atomic_write(target, src.read_bytes())
        out["applied"] = True
    return out


# ---------------------------------------------------------------- collections
def collection_file(conn, root=None) -> Path:
    return osu_dir(conn, root) / "collection.db"


def read_cols(path: Path) -> tuple[int, list[legacydb.Collection]]:
    if not Path(path).is_file():
        return 20240820, []
    return legacydb.read_collections(Path(path).read_bytes())


def resolve_md5s(conn, keys) -> list[str]:
    """Map keys (md5, beatmap id or .osu path) to beatmap MD5s."""
    out = []
    for k in keys:
        k = str(k).strip()
        if re.fullmatch(r"[0-9a-fA-F]{32}", k):
            out.append(k.lower())
            continue
        if k.lower().endswith(".osu") and Path(k).is_file():
            out.append(hashlib.md5(Path(k).read_bytes()).hexdigest())
            continue
        if k.isdigit():
            r = conn.execute("SELECT md5 FROM local_maps WHERE beatmap_id = ? AND md5 IS NOT NULL", (int(k),)).fetchone()
            if r:
                out.append(r[0])
                continue
        raise LookupError(f"cannot find a local map for {k!r} (use an md5, beatmap id or .osu path)")
    return list(dict.fromkeys(out))


def _find(cols, name):
    for c in cols:
        if c.name == name:
            return c
    raise LookupError(f"no collection named {name!r}")


def change_collections(conn, op: str, apply: bool = False, root=None, **kw) -> dict:
    """op: create | rename | delete | merge | add | remove | import. Dry run unless apply=True."""
    path = collection_file(conn, root)
    version, cols = read_cols(path)
    before = {c.name: len(c.md5s) for c in cols}
    names = [c.name for c in cols]
    if op == "create":
        name = kw["name"].strip()
        if not name:
            raise ValueError("collection name is empty")
        if name in names:
            raise ValueError(f"collection {name!r} already exists")
        cols.append(legacydb.Collection(name, resolve_md5s(conn, kw.get("maps") or [])))
    elif op == "rename":
        new = kw["new"].strip()
        if not new or new in names:
            raise ValueError(f"cannot rename to {new!r}")
        _find(cols, kw["name"]).name = new
    elif op == "delete":
        c = _find(cols, kw["name"])
        cols.remove(c)
    elif op == "merge":
        target = kw["into"].strip()
        srcs = [_find(cols, n) for n in kw["names"]]
        md5s = list(dict.fromkeys(m for c in srcs for m in c.md5s))
        try:
            t = _find(cols, target)
            t.md5s = list(dict.fromkeys(t.md5s + md5s))
        except LookupError:
            t = legacydb.Collection(target, md5s)
            cols.append(t)
        if kw.get("delete_sources"):
            cols = [c for c in cols if c is t or c not in srcs]
    elif op in ("add", "remove"):
        c = _find(cols, kw["name"])
        md5s = resolve_md5s(conn, kw["maps"]) if op == "add" else \
            [m for m in (resolve_md5s(conn, kw["maps"]))]
        c.md5s = list(dict.fromkeys(c.md5s + md5s)) if op == "add" else [m for m in c.md5s if m not in set(md5s)]
    elif op == "import":
        incoming = import_file(kw["file"])
        into = kw.get("into")
        for name, md5s in incoming.items():
            name = into or name
            try:
                c = _find(cols, name)
                c.md5s = list(dict.fromkeys(c.md5s + md5s))
            except LookupError:
                cols.append(legacydb.Collection(name, list(dict.fromkeys(md5s))))
    else:
        raise ValueError(f"unknown collection operation {op!r}")
    after = {c.name: len(c.md5s) for c in cols}
    diff = [{"name": n, "before": before.get(n), "after": after.get(n)} for n in dict.fromkeys(list(before) + list(after))
            if before.get(n) != after.get(n)]
    out = {"op": op, "file": str(path), "applied": False, "changes": diff, "collections": after}
    if apply and diff:
        out["backup"] = str(backup(path, path.parent)) if path.exists() else None
        _atomic_write(path, legacydb.write_collections(version, cols))
        out["applied"] = True
        from . import local
        local.load_collections(conn, path, force=True)
        conn.commit()
    return out


def import_file(file) -> dict[str, list[str]]:
    """Read collections from a collection.db, a JSON export ({name: [md5, ...]}) or a CSV (collection,md5)."""
    p = Path(file)
    data = p.read_bytes()
    if p.suffix.lower() == ".db":
        _, cols = legacydb.read_collections(data)
        return {c.name: c.md5s for c in cols}
    if p.suffix.lower() == ".json":
        obj = json.loads(data)
        obj = obj.get("collections", obj) if isinstance(obj, dict) else obj
        if isinstance(obj, list):
            obj = {c["name"]: c.get("md5s") or c.get("maps") or [] for c in obj}
        return {str(k): [str(m).lower() for m in v if re.fullmatch(r"[0-9a-fA-F]{32}", str(m))] for k, v in obj.items()}
    if p.suffix.lower() == ".csv":
        out: dict[str, list[str]] = {}
        for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
            m = (row.get("md5") or "").strip().lower()
            if re.fullmatch(r"[0-9a-f]{32}", m):
                out.setdefault((row.get("collection") or "imported").strip(), []).append(m)
        return out
    raise ValueError("import expects a .db, .json or .csv file")


def export_collections(conn, out, names=None, fmt=None, root=None, force=False) -> dict:
    path = collection_file(conn, root)
    version, cols = read_cols(path)
    if names:
        wanted = set(names)
        missing = wanted - {c.name for c in cols}
        if missing:
            raise LookupError(f"no collection named {sorted(missing)[0]!r}")
        cols = [c for c in cols if c.name in wanted]
    out = Path(out)
    fmt = fmt or out.suffix.lower().lstrip(".")
    if out.exists() and not force:
        raise FileExistsError(f"{out} exists; pass --force to replace it")
    if fmt == "db":
        out.write_bytes(legacydb.write_collections(version, cols))
    elif fmt == "json":
        meta = {r[0]: dict(r) for r in conn.execute("SELECT md5, artist, title, version FROM local_maps")}
        out.write_text(json.dumps({"collections": [{"name": c.name, "md5s": c.md5s,
                                                    "maps": [meta.get(m, {"md5": m}) for m in c.md5s]} for c in cols]},
                                  indent=2, ensure_ascii=False), encoding="utf-8")
    elif fmt == "csv":
        meta = {r[0]: r for r in conn.execute("SELECT md5, artist, title, version FROM local_maps")}
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["collection", "md5", "artist", "title", "version"])
        for c in cols:
            for m in c.md5s:
                r = meta.get(m)
                w.writerow([c.name, m] + ([r["artist"], r["title"], r["version"]] if r else ["", "", ""]))
        out.write_text(buf.getvalue(), encoding="utf-8")
    else:
        raise ValueError("format must be db, json or csv")
    return {"file": str(out), "format": fmt, "collections": len(cols), "maps": sum(len(c.md5s) for c in cols)}


def list_collections(conn, root=None) -> list[dict]:
    _, cols = read_cols(collection_file(conn, root))
    known = {r[0]: dict(r) for r in conn.execute("SELECT md5, artist, title, version, stars FROM local_maps")}
    return [{"name": c.name, "count": len(c.md5s), "missing": sum(1 for m in c.md5s if m not in known),
             "maps": [known.get(m, {"md5": m, "missing": True}) for m in c.md5s]} for c in cols]


# ---------------------------------------------------------------- scanning Songs
def _events(text: str) -> dict:
    """Background and video file names from the [Events] section."""
    bg, video, section = None, None, None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section != "Events" or not line or line.startswith("//"):
            continue
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 3 and p[0] == "0" and bg is None:
            bg = p[2].strip('"')
        elif len(p) >= 3 and p[0] in ("1", "Video") and video is None:
            video = p[2].strip('"')
    return {"background": bg, "video": video}


def _ci(folder: Path, name: str | None) -> Path | None:
    """Find a file by name the way Windows does (case-insensitive, either slash)."""
    if not name:
        return None
    p = folder / name.replace("\\", "/")
    if p.exists():
        return p
    cur = folder
    for part in name.replace("\\", "/").split("/"):
        try:
            cur = next(c for c in cur.iterdir() if c.name.lower() == part.lower())
        except (StopIteration, FileNotFoundError, NotADirectoryError):
            return None
    return cur


def scan_songs_folder(songs: Path) -> dict:
    songs = Path(songs)
    if not songs.is_dir():
        raise FileNotFoundError(f"Songs folder not found: {songs}")
    sets, maps = [], []
    for folder in sorted(p for p in songs.iterdir() if p.is_dir()):
        osus = sorted(folder.glob("*.osu"))
        entry = {"folder": str(folder), "name": folder.name, "osu_files": len(osus), "maps": [],
                 "size": sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()),
                 "generated": folder.name.startswith("osutk generated")}
        for f in osus:
            data = f.read_bytes()
            m = {"path": str(f), "md5": hashlib.md5(data).hexdigest(), "folder": str(folder), "problems": []}
            try:
                text = data.decode("utf-8-sig", "replace")
                if "osu file format" not in text[:200]:
                    raise ValueError("not an .osu file (no 'osu file format' header)")
                bm = parse_osu(data)
                if not bm.hit_objects:
                    raise ValueError("no hit objects")
                ev = _events(text)
                m.update(artist=bm.metadata.get("Artist"), title=bm.metadata.get("Title"),
                         creator=bm.metadata.get("Creator"), version=bm.metadata.get("Version"),
                         set_id=int(bm.metadata.get("BeatmapSetID", "-1") or -1) if str(bm.metadata.get("BeatmapSetID", "-1")).lstrip("-").isdigit() else -1,
                         audio=bm.general.get("AudioFilename", "").strip() or None, **ev)
                if not m["audio"] or not _ci(folder, m["audio"]):
                    m["problems"].append(f"missing audio: {m['audio'] or '(none set)'}")
                bgp = _ci(folder, ev["background"])
                if ev["background"] and not bgp:
                    m["problems"].append(f"missing background: {ev['background']}")
                vp = _ci(folder, ev["video"])
                if ev["video"] and not vp:
                    m["problems"].append(f"missing video: {ev['video']}")
                m["background_path"] = str(bgp) if bgp else None
                m["video_path"] = str(vp) if vp else None
            except Exception as e:
                m["problems"].append(f"unparsable: {e}")
                m["unparsable"] = True
            entry["maps"].append(m)
            maps.append(m)
        sets.append(entry)
    return {"songs": str(songs), "sets": sets, "maps": maps}


def find_duplicates(scan: dict) -> dict:
    by_md5: dict[str, list[str]] = {}
    for m in scan["maps"]:
        by_md5.setdefault(m["md5"], []).append(m["path"])
    same_md5 = [{"md5": k, "paths": v} for k, v in by_md5.items() if len(v) > 1]
    by_set: dict[tuple, list[dict]] = {}
    for s in scan["sets"]:
        ok = [m for m in s["maps"] if not m.get("unparsable")]
        if not ok or s["generated"]:
            continue
        sid = next((m["set_id"] for m in ok if m.get("set_id", -1) > 0), -1)
        key = ("id", sid) if sid > 0 else ("meta", ok[0].get("artist"), ok[0].get("title"), ok[0].get("creator"))
        by_set.setdefault(key, []).append(s)
    same_set = []
    for key, ss in by_set.items():
        if len(ss) < 2:
            continue
        md5sets = [{m["md5"] for m in s["maps"]} for s in ss]
        keep = max(range(len(ss)), key=lambda i: (len(md5sets[i]), ss[i]["size"]))
        same_set.append({"set_id": key[1] if key[0] == "id" else None, "match": "set id" if key[0] == "id" else "artist, title and mapper",
                         "folders": [{"folder": s["folder"], "osu_files": s["osu_files"], "size": s["size"],
                                      "keep": i == keep, "redundant": i != keep and md5sets[i] <= md5sets[keep]}
                                     for i, s in enumerate(ss)]})
    return {"same_md5": same_md5, "same_set": same_set}


def find_broken(scan: dict) -> list[dict]:
    """Maps osu! cannot play: unparsable .osu files and maps whose audio file is missing."""
    return [{"path": m["path"], "problems": m["problems"], "unparsable": bool(m.get("unparsable"))}
            for m in scan["maps"] if m.get("unparsable") or any(p.startswith("missing audio") for p in m["problems"])]


def find_missing_media(scan: dict) -> list[dict]:
    """Playable maps whose background or video file is missing (osu! shows its default background)."""
    return [{"path": m["path"], "problems": [p for p in m["problems"] if not p.startswith("missing audio")]}
            for m in scan["maps"] if not m.get("unparsable")
            and any(p.startswith(("missing background", "missing video")) for p in m["problems"])]


def library_report(conn, root=None) -> dict:
    r = osu_dir(conn, root)
    scan = scan_songs_folder(songs_dir(conn, r))
    dup = find_duplicates(scan)
    bgs = {m["background_path"] for m in scan["maps"] if m.get("background_path")}
    vids = {m["video_path"] for m in scan["maps"] if m.get("video_path")}
    return {"osu_dir": str(r), "songs": scan["songs"], "sets": len(scan["sets"]), "maps": len(scan["maps"]),
            "duplicates": dup, "broken": find_broken(scan), "missing_media": find_missing_media(scan),
            "empty_folders": [s["folder"] for s in scan["sets"] if s["osu_files"] == 0],
            "media": {"backgrounds": len(bgs), "background_bytes": sum(Path(p).stat().st_size for p in bgs),
                      "videos": len(vids), "video_bytes": sum(Path(p).stat().st_size for p in vids)},
            "quarantine": list_quarantine(r), "backups": list_backups(r)}


# ---------------------------------------------------------------- quarantine (reversible moves)
def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def quarantine(root: Path, items: list[tuple[Path, str]], action: str, apply: bool = False) -> dict:
    """Move files (or whole folders) under the osu! folder into a dated quarantine batch with a manifest."""
    root = Path(root).resolve()
    files: list[tuple[Path, str]] = []
    folders = []
    for p, reason in items:
        p = Path(p).resolve()
        if root not in p.parents:
            raise ValueError(f"refusing to move something outside the osu! folder: {p}")
        if QUARANTINE_DIR in p.relative_to(root).parts or BACKUP_DIR in p.relative_to(root).parts:
            continue
        if p.is_dir():
            folders.append(str(p.relative_to(root)))
            files += [(f, reason) for f in sorted(p.rglob("*")) if f.is_file()]
        elif p.is_file():
            files.append((p, reason))
    seen, uniq = set(), []
    for f, reason in files:
        if f not in seen:
            seen.add(f)
            uniq.append((f, reason))
    total = sum(f.stat().st_size for f, _ in uniq)
    batch_name = f"{_now_tag()} {action}"
    batch = root / QUARANTINE_DIR / batch_name
    plan = [{"from": str(f.relative_to(root)), "to": str(Path("files") / f.relative_to(root)), "size": f.stat().st_size,
             "reason": reason} for f, reason in uniq]
    out = {"action": action, "batch": batch_name, "files": len(plan), "bytes": total, "folders": folders, "items": plan,
           "applied": False}
    if not apply or not plan:
        return out
    n = 1
    while batch.exists():
        n += 1
        batch = root / QUARANTINE_DIR / f"{batch_name} {n}"
    (batch / "files").mkdir(parents=True)
    manifest = {"tool": "osutk", "version": 1, "action": action, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "osu_dir": str(root), "folders": folders, "items": []}
    try:
        for it, (f, _) in zip(plan, uniq):
            it["sha256"] = _sha256(f)
            dst = batch / it["to"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dst))
            manifest["items"].append(it)
    finally:
        (batch / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    for d in sorted(folders, key=len, reverse=True):  # emptied folders go too (recreated on undo)
        full = root / d
        for sub in sorted((x for x in full.rglob("*") if x.is_dir()), key=lambda x: len(str(x)), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()
        if full.is_dir() and not any(full.iterdir()):
            full.rmdir()
    out.update(applied=True, batch=batch.name, path=str(batch))
    return out


def list_quarantine(root: Path) -> list[dict]:
    d = Path(root) / QUARANTINE_DIR
    out = []
    for b in sorted((x for x in d.iterdir() if x.is_dir()), reverse=True) if d.is_dir() else []:
        mf = b / "manifest.json"
        if not mf.is_file():
            continue
        m = json.loads(mf.read_text(encoding="utf-8"))
        out.append({"batch": b.name, "action": m.get("action"), "created_at": m.get("created_at"),
                    "files": len(m.get("items", [])), "bytes": sum(i.get("size", 0) for i in m.get("items", [])),
                    "undone_at": m.get("undone_at")})
    return out


def undo(root: Path, batch: str = "last", apply: bool = False) -> dict:
    """Move a quarantine batch back where it came from. Files whose original place is taken are left in
    quarantine and reported; nothing is overwritten."""
    root = Path(root).resolve()
    batches = [b for b in list_quarantine(root) if not b["undone_at"]]
    if batch == "last":
        if not batches:
            raise LookupError("nothing to undo")
        batch = batches[0]["batch"]
    bdir = root / QUARANTINE_DIR / batch
    mf = bdir / "manifest.json"
    if not mf.is_file():
        raise LookupError(f"no quarantine batch {batch!r}")
    m = json.loads(mf.read_text(encoding="utf-8"))
    if m.get("undone_at"):
        raise ValueError(f"batch {batch!r} was already undone")
    restored, conflicts, missing = [], [], []
    for it in m["items"]:
        src, dst = bdir / it["to"], root / it["from"]
        if not src.is_file():
            missing.append(it["from"])
        elif dst.exists():
            conflicts.append(it["from"])
        else:
            restored.append(it["from"])
            if apply:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
    for d in m.get("folders", []):
        if apply:
            (root / d).mkdir(parents=True, exist_ok=True)
    out = {"batch": batch, "restore": len(restored), "conflicts": conflicts, "missing": missing, "applied": apply}
    if apply:
        if not conflicts and not missing:
            m["undone_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        else:
            m["items"] = [it for it in m["items"] if it["from"] in conflicts]
        mf.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
        for sub in sorted((x for x in (bdir / "files").rglob("*") if x.is_dir()), key=lambda x: len(str(x)), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()
    return out


# ---------------------------------------------------------------- actions built on quarantine
def cleanup(conn, apply: bool = False, include_broken: bool = False, root=None) -> dict:
    """Empty set folders and redundant duplicate set folders (every .osu also in the kept copy) go to
    quarantine. Unparsable .osu files too, with include_broken."""
    r = osu_dir(conn, root)
    scan = scan_songs_folder(songs_dir(conn, r))
    items = [(Path(s["folder"]), "empty set folder (no .osu files)") for s in scan["sets"] if s["osu_files"] == 0]
    for g in find_duplicates(scan)["same_set"]:
        keep = next(f["folder"] for f in g["folders"] if f["keep"])
        for f in g["folders"]:
            if f["redundant"]:
                items.append((Path(f["folder"]), f"duplicate of {Path(keep).name}"))
    if include_broken:
        items += [(Path(b["path"]), "unparsable .osu") for b in find_broken(scan) if b["unparsable"]]
    return quarantine(r, items, "cleanup", apply)


def strip_media(conn, backgrounds: bool = True, videos: bool = True, match: str | None = None, apply: bool = False,
                root=None) -> dict:
    """Move beatmap backgrounds and/or videos (as referenced by the .osu files) to quarantine."""
    if not (backgrounds or videos):
        raise ValueError("pick backgrounds, videos or both")
    r = osu_dir(conn, root)
    scan = scan_songs_folder(songs_dir(conn, r))
    items = []
    for m in scan["maps"]:
        if match and match.lower() not in Path(m["folder"]).name.lower():
            continue
        if backgrounds and m.get("background_path") and Path(m["background_path"]).suffix.lower() in IMAGE_EXT:
            items.append((Path(m["background_path"]), "background"))
        if videos and m.get("video_path") and Path(m["video_path"]).suffix.lower() in VIDEO_EXT:
            items.append((Path(m["video_path"]), "video"))
    kind = "backgrounds and videos" if backgrounds and videos else "backgrounds" if backgrounds else "videos"
    return quarantine(r, items, f"remove {kind}", apply)
