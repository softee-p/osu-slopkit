"""Local-only web UI: a stdlib HTTP server bound to 127.0.0.1 serving static files and a JSON API.
It makes no outgoing network calls."""
from __future__ import annotations

import json
import mimetypes
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import export, local, offline
from . import pp as ppmod
from .store import connect, get_meta

WEB = Path(__file__).parent / "web"
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
FILTER_KEYS = ["q", "artist", "title", "mapper", "mode", "status", "sort", "desc", "limit", "offset"] + \
              [f"{c}_{e}" for c in offline.RANGES for e in ("min", "max")]


def _filters(qs: dict) -> dict:
    f = {k: qs[k] for k in FILTER_KEYS if qs.get(k) not in (None, "")}
    if "q" in f:
        f["q_text"] = f.pop("q")
    if "desc" in f:
        f["desc"] = f["desc"] in ("1", "true", "yes")
    return f


def _f(qs, key, default=None, cast=float):
    v = qs.get(key)
    if v in (None, ""):
        return default
    return cast(v)


class Handler(BaseHTTPRequestHandler):
    server_version = "osutk"
    db_path = None
    allowed_hosts: set = set()

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", (extra or {}).pop("CSP", CSP) if extra else CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(status, export.to_json(obj).encode("utf-8"), "application/json; charset=utf-8")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        host = (self.headers.get("Host") or "").lower()
        if host not in self.allowed_hosts:  # blocks DNS-rebinding style access
            return self._send(403, b"forbidden host", "text/plain")
        u = urllib.parse.urlparse(self.path)
        qs = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path in ("/overlay", "/overlay.html"):
                return self._static("overlay.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            conn = connect(self.db_path)
            try:
                return self._route(conn, path, qs)
            finally:
                conn.close()
        except (ValueError, LookupError, FileNotFoundError) as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:  # pragma: no cover
            return self._json({"error": f"internal error: {e}"}, 500)

    def _static(self, name: str):
        p = (WEB / name).resolve()
        if WEB.resolve() not in p.parents or not p.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        return self._send(200, p.read_bytes(), ctype)

    def _route(self, conn, path, qs):
        src = qs.get("source", "dump")
        if path == "/api/summary":
            return self._json({
                "dump_maps": conn.execute("SELECT COUNT(*) FROM beatmaps").fetchone()[0],
                "dump_scores": conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0],
                "dump_files": conn.execute("SELECT COUNT(*) FROM dump_files").fetchone()[0],
                "local_maps": conn.execute("SELECT COUNT(*) FROM local_maps").fetchone()[0],
                "local_scores": conn.execute("SELECT COUNT(*) FROM local_scores").fetchone()[0],
                "osu_dir": get_meta(conn, "osu_dir"), "player": get_meta(conn, "osudb_player"),
                "pp_formula": ppmod.FORMULA_LABEL})
        if path == "/api/search":
            rows = offline.search(conn, src, **_filters(qs))
            acc = _f(qs, "acc", 0.98)
            for r in rows:
                est = ppmod.pp_for_map(r, acc=acc)
                r["pp_estimate"] = est["pp"] if est else None
            return self._json({"source": src, "count": len(rows), "results": rows})
        if path == "/api/pp":
            acc = _f(qs, "acc", 1.0)
            if acc > 1:
                acc /= 100
            kw = dict(acc=acc, misses=_f(qs, "misses", 0, int), combo=_f(qs, "combo", None, int))
            if qs.get("beatmap"):
                m = offline.get_map(conn, src, qs["beatmap"])
                if not m:
                    raise LookupError("beatmap not found")
                return self._json({"map": m, "estimate": ppmod.pp_for_map(m, **kw)})
            return self._json({"estimate": ppmod.estimate_pp(
                _f(qs, "stars"), max_combo=_f(qs, "max_combo", None, int), n_objects=_f(qs, "objects", None, int),
                od=_f(qs, "od", 8.0), ar=_f(qs, "ar", 9.0), **kw)})
        if path == "/api/recommend":
            limit = _f(qs, "limit", 20, int)
            if qs.get("like"):
                return self._json({"kind": "similar", "maps": offline.similar(conn, src, qs["like"], limit)})
            if qs.get("pp"):
                acc = _f(qs, "acc", 0.98)
                maps = offline.near_pp(conn, src, float(qs["pp"]), acc, _f(qs, "band", 0.1), limit)
                return self._json({"kind": "pp", "maps": maps})
            if qs.get("user"):
                return self._json({"kind": "user", **offline.recommend_for_user(conn, int(qs["user"]), limit=limit)})
            stars = _f(qs, "stars", 4.0)
            return self._json({"kind": "stars", "maps": offline.near_stars(conn, src, stars, _f(qs, "band", 0.3),
                                                                           qs.get("mode", 0), limit)})
        if path == "/api/stats":
            return self._json(offline.stats(conn, src))
        if path == "/api/local/history":
            return self._json({"results": local.history(conn, qs.get("player"), _f(qs, "limit", 50, int))})
        if path == "/api/local/stats":
            return self._json(local.local_stats(conn, qs.get("player")))
        if path == "/api/local/practice":
            return self._json(local.practice(conn, qs.get("player")))
        if path == "/api/local/collections":
            return self._json({"collections": [{"name": r[0], "maps": r[1]} for r in conn.execute(
                "SELECT name, COUNT(*) FROM collections GROUP BY name ORDER BY MIN(rowid)")]})
        if path == "/api/overlay":
            return self._json(local.overlay(conn))
        if path == "/export/report.html":
            sources = (src,) if qs.get("source") else ("local", "dump")
            return self._send(200, export.report_html(conn, sources).encode("utf-8"), "text/html; charset=utf-8",
                              {"CSP": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"})
        if path in ("/export/search.csv", "/export/search.json"):
            rows = offline.search(conn, src, **_filters(qs))
            if path.endswith(".csv"):
                return self._send(200, export.to_csv(rows).encode("utf-8"), "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=search.csv"})
            return self._send(200, export.to_json(rows).encode("utf-8"), "application/json; charset=utf-8",
                              {"Content-Disposition": "attachment; filename=search.json"})
        if path == "/export/playlist.m3u":
            rows = export.collection_rows(conn, qs["collection"]) if qs.get("collection") else \
                offline.search(conn, "local", **_filters(qs))
            text, _missing = export.playlist_m3u(rows)
            return self._send(200, text.encode("utf-8"), "audio/x-mpegurl; charset=utf-8",
                              {"Content-Disposition": "attachment; filename=playlist.m3u"})
        if path == "/export/collection.db":
            rows = offline.search(conn, src, **_filters(qs))
            data = export.collection_db(qs.get("name") or "osutk export", [r["md5"] for r in rows if r.get("md5")])
            return self._send(200, data, "application/octet-stream",
                              {"Content-Disposition": "attachment; filename=collection.db"})
        return self._json({"error": "not found"}, 404)


def make_server(db_path, host="127.0.0.1", port=8727) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("the web UI only binds to loopback (127.0.0.1)")
    handler = type("BoundHandler", (Handler,), {})
    handler.db_path = db_path
    srv = ThreadingHTTPServer((host, port), handler)
    real_port = srv.server_address[1]
    handler.allowed_hosts = {f"127.0.0.1:{real_port}", f"localhost:{real_port}", f"[::1]:{real_port}"}
    connect(db_path).close()
    return srv


def serve_in_thread(db_path, port=0):
    srv = make_server(db_path, port=port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, t
