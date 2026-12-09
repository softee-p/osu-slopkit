"""CLI for library tools, collections, tosu and sharing (Phase 3a)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

from . import export, library, share, tosu


def _size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def _dry(res, apply):
    if not apply:
        print("dry run: nothing was changed. Add --apply to do it.")


def _print_quarantine(res, apply):
    verb = "moved" if res["applied"] else "would move"
    print(f"{verb} {res['files']} files ({_size(res['bytes'])}) to quarantine" + (f": {res['batch']}" if res["applied"] else ""))
    for it in res["items"][:40]:
        print(f"  {it['from']}  ({it['reason']})")
    if len(res["items"]) > 40:
        print(f"  ... and {len(res['items']) - 40} more")
    if res["applied"]:
        print(f"undo with: osutk library undo \"{res['batch']}\" --apply")
    _dry(res, apply)


def cmd_library(a, conn):
    root = library.osu_dir(conn, a.osu_dir)
    if a.action in ("scan", "dupes", "broken"):
        r = library.library_report(conn, a.osu_dir)
        if a.json:
            if a.json == "-":
                print(export.to_json(r))
            else:
                Path(a.json).write_text(export.to_json(r), encoding="utf-8")
                print(f"wrote {a.json}")
            return
        if a.action == "scan":
            m = r["media"]
            print(f"{r['songs']}: {r['sets']} set folders, {r['maps']} .osu files")
            print(f"  duplicates: {len(r['duplicates']['same_md5'])} identical .osu files, {len(r['duplicates']['same_set'])} sets in more than one folder")
            print(f"  broken: {len(r['broken'])} (unparsable or missing audio); {len(r['missing_media'])} with a missing background or video")
            print(f"  empty folders: {len(r['empty_folders'])}")
            print(f"  backgrounds: {m['backgrounds']} ({_size(m['background_bytes'])}), videos: {m['videos']} ({_size(m['video_bytes'])})")
            print(f"  quarantine batches: {len(r['quarantine'])}, database backups: {len(r['backups'])}")
        if a.action in ("scan", "dupes"):
            for d in r["duplicates"]["same_md5"]:
                print(f"same .osu ({d['md5'][:8]}) in:")
                for p in d["paths"]:
                    print(f"    {p}")
            for g in r["duplicates"]["same_set"]:
                print(f"same set ({g['match']}{' ' + str(g['set_id']) if g['set_id'] else ''}):")
                for f in g["folders"]:
                    tag = "keep" if f["keep"] else ("redundant" if f["redundant"] else "has other difficulties")
                    print(f"    {Path(f['folder']).name}  {f['osu_files']} .osu, {_size(f['size'])}  [{tag}]")
        if a.action in ("scan", "broken"):
            for b in r["broken"] + r["missing_media"]:
                print(f"  {Path(b['path']).parent.name}/{Path(b['path']).name}: {'; '.join(b['problems'])}")
        return
    if a.action == "cleanup":
        return _print_quarantine(library.cleanup(conn, a.apply, a.broken, a.osu_dir), a.apply)
    if a.action == "strip":
        bg, vid = a.backgrounds, a.videos
        if not (bg or vid):
            bg = vid = True
        return _print_quarantine(library.strip_media(conn, bg, vid, a.match, a.apply, a.osu_dir), a.apply)
    if a.action == "quarantine":
        q = library.list_quarantine(root)
        if not q:
            print("quarantine is empty")
        for b in q:
            print(f"  {b['batch']}  {b['files']} files, {_size(b['bytes'])}" + (f"  (undone {b['undone_at']})" if b["undone_at"] else ""))
        return
    if a.action == "undo":
        r = library.undo(root, a.batch or "last", a.apply)
        print(f"{'restored' if a.apply else 'would restore'} {r['restore']} files from {r['batch']}")
        for c in r["conflicts"]:
            print(f"  kept in quarantine, something else is at the original place now: {c}")
        for c in r["missing"]:
            print(f"  missing from quarantine: {c}")
        return _dry(r, a.apply)
    if a.action == "backups":
        b = library.list_backups(root)
        if not b:
            print("no backups yet")
        for x in b:
            print(f"  {x['file']}  {_size(x['size'])}  {x['modified']}")
        return
    if a.action == "restore":
        if not a.batch:
            raise ValueError("restore needs the backup file name (see osutk library backups)")
        r = library.restore_backup(root, a.batch, a.apply)
        print(f"{'restored' if r['applied'] else 'would restore'} {Path(r['restore']).name} -> {r['to']}"
              + (f" (current file backed up as {Path(r['backup_of_current']).name})" if r.get("backup_of_current") else ""))
        return _dry(r, a.apply)


def cmd_collections(a, conn):
    if a.action in ("list", "show"):
        cols = library.list_collections(conn, a.osu_dir)
        if a.action == "list":
            for c in cols:
                print(f"  {c['name']:<32} {c['count']:>4} maps" + (f"  ({c['missing']} not in your Songs)" if c["missing"] else ""))
            if not cols:
                print("no collections")
            return
        c = next((c for c in cols if c["name"] == a.name), None)
        if not c:
            raise LookupError(f"no collection named {a.name!r}")
        for m in c["maps"]:
            print(f"  {m['md5']}  " + ("(not in your Songs)" if m.get("missing") else f"{m['artist']} - {m['title']} [{m['version']}]"))
        return
    if a.action == "export":
        r = library.export_collections(conn, a.out, a.names or None, a.format, a.osu_dir, a.force)
        print(f"wrote {r['collections']} collections ({r['maps']} maps) to {r['file']}")
        return
    g = lambda k: getattr(a, k, None)  # noqa: E731
    kw = {"create": dict(name=g("name"), maps=g("maps")), "rename": dict(name=g("name"), new=g("new")), "delete": dict(name=g("name")),
          "merge": dict(names=g("names"), into=g("into"), delete_sources=g("delete_sources")),
          "add": dict(name=g("name"), maps=g("maps")), "remove": dict(name=g("name"), maps=g("maps")),
          "import": dict(file=g("file"), into=g("into"))}[a.action]
    r = library.change_collections(conn, a.action, a.apply, a.osu_dir, **kw)
    if not r["changes"]:
        print("no change")
    for ch in r["changes"]:
        b = "new" if ch["before"] is None else f"{ch['before']} maps"
        af = "deleted" if ch["after"] is None else f"{ch['after']} maps"
        print(f"  {ch['name']}: {b} -> {af}")
    if r["applied"]:
        print(f"wrote {r['file']}" + (f" (backup: {Path(r['backup']).name})" if r.get("backup") else ""))
        print("restart osu! (or close it before writing next time) so it reads the new collections")
    else:
        _dry(r, a.apply)


def cmd_tosu(a, conn):
    if a.action == "status":
        try:
            c = tosu.TosuClient(a.url, timeout=3).connect()
            msg = tosu.normalize(c.recv_json())
            c.close()
            m = msg["map"]
            print(f"tosu is running ({msg['source']}): state {msg['state_name'] or msg['state']}, map {m['artist']} - {m['title']} [{m['version']}]")
        except tosu.TosuError as e:
            print(f"tosu not reachable: {e}")
            return 1
        return
    client = tosu.TosuClient(a.url).connect()
    try:
        n = 0
        last = 0.0
        while a.count is None or n < a.count:
            msg = tosu.normalize(client.recv_json())
            n += 1
            if time.time() - last < a.every and a.count is None:
                continue
            last = time.time()
            p, m = msg["play"], msg["map"]
            print(f"{msg['state_name'] or msg['state']:<10} {(m['title'] or '')[:30]:<30} acc {p['accuracy'] or 0:6.2f}%  "
                  f"combo {p['combo'] or 0:>4}  pp {p['pp'] or 0:7.1f}  miss {p['misses'] or 0}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()


def cmd_share(a, conn):
    if a.action == "site":
        r = share.export_site(conn, a.out, a.player, None if not a.no_png else False, a.force)
        print(f"wrote {len(r['pages'])} pages and {len(r['cards'])} card files to {r['folder']}")
        print(f"open {Path(r['folder']) / 'index.html'} in a browser; it works offline and loads nothing from the internet")
        if not r["png"]:
            print("PNG cards skipped (install Pillow for them); SVG cards were written")
        return
    card = share.make_card(conn, a.action, a.which)
    out = Path(a.out or f"{a.action}-card.{a.format}")
    if out.exists() and not a.force:
        raise FileExistsError(f"{out} exists; pass --force")
    share.write_card(card, out, a.format if a.out is None else None)
    print(f"wrote {out}")


def register(sub):
    s = sub.add_parser("library", help="library tools: scan | dupes | broken | cleanup | strip | quarantine | undo | backups | restore")
    s.add_argument("action", choices=["scan", "dupes", "broken", "cleanup", "strip", "quarantine", "undo", "backups", "restore"])
    s.add_argument("batch", nargs="?", help="undo: quarantine batch name (default: the last one); restore: backup file")
    s.add_argument("--apply", action="store_true", help="really do it (default is a dry run)")
    s.add_argument("--broken", action="store_true", help="cleanup: also quarantine unparsable .osu files")
    s.add_argument("--backgrounds", action="store_true", help="strip: backgrounds"); s.add_argument("--videos", action="store_true", help="strip: videos")
    s.add_argument("--match", help="strip: only set folders whose name contains this text")
    s.add_argument("--osu-dir", help="osu! folder (default: the scanned one)"); s.add_argument("--json", metavar="FILE")
    s.set_defaults(fn=cmd_library)

    s = sub.add_parser("collections", help="collection manager (writes collection.db only with --apply, after a backup)")
    cs = s.add_subparsers(dest="action", required=True)
    for name, helptext in (("list", "list collections"), ("show", "maps in a collection"), ("create", "new collection"),
                           ("rename", "rename"), ("delete", "delete a collection"), ("merge", "merge collections"),
                           ("add", "add maps"), ("remove", "remove maps"), ("import", "import .db/.json/.csv"),
                           ("export", "export to .db/.json/.csv")):
        p = cs.add_parser(name, help=helptext)
        p.add_argument("--osu-dir"); p.add_argument("--apply", action="store_true", help="really write (default: dry run)")
        if name in ("show", "create", "rename", "delete", "add", "remove"):
            p.add_argument("name")
        if name == "rename":
            p.add_argument("new")
        if name in ("create", "add", "remove"):
            p.add_argument("maps", nargs="*" if name == "create" else "+", help="md5, beatmap id or .osu path")
        if name == "merge":
            p.add_argument("names", nargs="+"); p.add_argument("--into", required=True)
            p.add_argument("--delete-sources", action="store_true")
        if name == "import":
            p.add_argument("file"); p.add_argument("--into", help="put everything into this collection")
        if name == "export":
            p.add_argument("out"); p.add_argument("--name", dest="names", action="append", help="only this collection (repeat)")
            p.add_argument("--format", choices=["db", "json", "csv"]); p.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_collections)

    s = sub.add_parser("tosu", help="optional: read live data from tosu's local WebSocket (only if you run tosu)")
    s.add_argument("action", choices=["status", "watch"])
    s.add_argument("--url", default=tosu.DEFAULT_URL, help=f"default {tosu.DEFAULT_URL}")
    s.add_argument("--count", type=int, help="stop after N messages"); s.add_argument("--every", type=float, default=0.5)
    s.set_defaults(fn=cmd_tosu)

    s = sub.add_parser("share", help="cards (session | pb | radar | replay) or a static profile site, all made locally")
    s.add_argument("action", choices=["site", "session", "pb", "radar", "replay"])
    s.add_argument("which", nargs="?", help="session/pb: 0 = latest, 1 = the one before...; replay: replay id")
    s.add_argument("-o", "--out", help="output file (card) or folder (site)")
    s.add_argument("--format", choices=["svg", "png"], default="svg"); s.add_argument("--player")
    s.add_argument("--no-png", action="store_true", help="site: SVG cards only"); s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_share)


def check(a):
    if a.cmd == "share" and a.action == "site" and not a.out:
        raise ValueError("share site needs -o FOLDER")
