"""Local-only web UI: a stdlib HTTP server bound to 127.0.0.1 serving static files and a JSON API.
It makes no outgoing network calls."""
from __future__ import annotations

import json
import mimetypes
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from functools import lru_cache

from . import analysis, difficulty, export, lazer, library, local, mapgen, offline, progress, share, tools
from .osufile import parse_osu
from .replay import parse_osr
from . import pp as ppmod
from .store import connect, get_meta

WEB = Path(__file__).parent / "web"
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "frame-ancestors 'self'; base-uri 'none'; form-action 'self'")
FILTER_KEYS = ["q", "artist", "title", "mapper", "mode", "status", "sort", "desc", "limit", "offset"] + \
              [f"{c}_{e}" for c in offline.RANGES for e in ("min", "max")]


def _filters(qs: dict) -> dict:
    f = {k: qs[k] for k in FILTER_KEYS if qs.get(k) not in (None, "")}
    if "q" in f:
        f["q_text"] = f.pop("q")
    if "desc" in f:
        f["desc"] = f["desc"] in ("1", "true", "yes")
    return f


@lru_cache(maxsize=64)
def _load_pair(osr_path: str, osr_mtime: int, map_path: str, map_mtime: int):
    rp = parse_osr(Path(osr_path).read_bytes())
    bm = parse_osu(Path(map_path).read_bytes())
    return rp, bm


def replay_and_map(conn, replay_id):
    row = local.get_replay(conn, replay_id)
    if not row.get("map_path") or not Path(row["map_path"]).is_file():
        raise LookupError("the beatmap for this replay is not in your Songs folder")
    rp, bm = _load_pair(row["path"], Path(row["path"]).stat().st_mtime_ns, row["map_path"],
                        Path(row["map_path"]).stat().st_mtime_ns)
    return row, rp, bm


@lru_cache(maxsize=64)
def _analysis(osr_path: str, osr_mtime: int, map_path: str, map_mtime: int) -> dict:
    rp, bm = _load_pair(osr_path, osr_mtime, map_path, map_mtime)
    return analysis.analyze(rp, bm)


PP_INT = ("misses", "combo", "n300", "n100", "n50", "n_geki", "n_katu")


def _pp_kwargs(qs) -> dict:
    kw = {"mods": qs.get("mods") or 0}
    if qs.get("acc") not in (None, ""):
        a = float(qs["acc"])
        kw["acc"] = a / 100 if a > 1 else a
    for k in PP_INT:
        if qs.get(k) not in (None, ""):
            kw[k] = int(qs[k])
    if qs.get("clock_rate") not in (None, ""):
        kw["clock_rate"] = float(qs["clock_rate"])
    if qs.get("mode") not in (None, ""):
        kw["mode"] = qs["mode"]
    return kw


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

    def do_POST(self):
        """Writes (goals, generated maps) need: a known Host, a same-origin Origin if one is sent, a JSON body
        and the X-Osutk header. A page on another site cannot send that header without a CORS preflight,
        and this server never answers preflights, so cross-site forms and fetches are refused."""
        host = (self.headers.get("Host") or "").lower()
        origin = self.headers.get("Origin")
        if host not in self.allowed_hosts or (origin is not None and origin.lower() != f"http://{host}"):
            return self._send(403, b"forbidden", "text/plain")
        if self.headers.get("X-Osutk") != "1" or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._send(403, b"missing X-Osutk header or JSON body", "text/plain")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= 65536:
            return self._send(413, b"body too large", "text/plain")
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("JSON object expected")
            path = urllib.parse.urlparse(self.path).path
            conn = connect(self.db_path)
            try:
                return self._post(conn, path, body)
            finally:
                conn.close()
        except (LookupError, FileNotFoundError) as e:
            return self._json({"error": str(e)}, 404)
        except FileExistsError as e:
            return self._json({"error": f"already exists: {e}"}, 409)
        except (ValueError, TypeError) as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:  # pragma: no cover
            return self._json({"error": f"internal error: {e}"}, 500)

    def _post(self, conn, path, b):
        if path == "/api/goals":
            gid = progress.add_goal(conn, str(b.get("kind")), b.get("target"), str(b.get("period") or "week"), b.get("label"))
            return self._json({"id": gid}, 201)
        if path == "/api/goals/delete":
            if not progress.remove_goal(conn, int(b.get("id"))):
                raise LookupError("goal not found")
            return self._json({"ok": True})
        if path == "/api/mapgen":
            res = tools.make_map(conn, **_mapgen_args(b))
            res.pop("text", None)
            return self._json(res, 201)
        if path == "/api/collections":
            op = str(b.get("op") or "")
            allowed = {"create": ("name", "maps"), "rename": ("name", "new"), "delete": ("name",),
                       "merge": ("names", "into", "delete_sources"), "add": ("name", "maps"), "remove": ("name", "maps")}
            if op not in allowed:
                raise ValueError("op must be create, rename, delete, merge, add or remove")
            kw = {k: b[k] for k in allowed[op] if k in b}
            return self._json(library.change_collections(conn, op, bool(b.get("apply")), **kw))
        if path == "/api/coach/ollama":
            from . import coach
            model = getattr(self.server, "coach_model", None)
            if not model:
                raise LookupError("the local Ollama coach is off; start with `osutk serve --coach-ollama [MODEL]`")
            return self._json(coach.coach(conn, True, self.server.ollama_url, model))
        if path == "/api/tourney/pool":
            from . import tourney
            return self._json(tourney.build_pool(conn, str(b.get("slots") or tourney.DEFAULT_SLOTS), b.get("stars") or "5.0-5.8",
                                                 int(b.get("mode") or 0), int(b.get("seed") or 0), loved=bool(b.get("loved"))))
        if path == "/api/library/cleanup":
            return self._json(library.cleanup(conn, bool(b.get("apply")), bool(b.get("broken"))))
        if path == "/api/library/strip":
            return self._json(library.strip_media(conn, bool(b.get("backgrounds", True)), bool(b.get("videos", True)),
                                                  b.get("match") or None, bool(b.get("apply"))))
        if path == "/api/library/undo":
            return self._json(library.undo(library.osu_dir(conn), str(b.get("batch") or "last"), bool(b.get("apply"))))
        if path == "/api/share/site":
            from datetime import datetime as _dt
            out = tools.db_dir(conn) / "share" / _dt.now().strftime("profile %Y-%m-%d %H%M%S")
            return self._json(share.export_site(conn, out), 201)
        if path == "/api/drills/make":
            made = tools.make_drills(conn, int(b.get("count") or 3), _num(b.get("rate")), b.get("kind") or None,
                                     _num(b.get("band"), int))
            return self._json({"made": [{k: m[k] for k in ("path", "version", "md5")} for m in made]}, 201)
        return self._json({"error": "not found"}, 404)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        host = (self.headers.get("Host") or "").lower()
        if host not in self.allowed_hosts:  # blocks DNS-rebinding style access
            return self._send(403, b"forbidden host", "text/plain")
        u = urllib.parse.urlparse(self.path)
        qs = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path
        seen = getattr(self.server, "seen", None)
        if seen is not None:
            seen.add(path)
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
        except (LookupError, FileNotFoundError) as e:
            return self._json({"error": str(e)}, 404)
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:  # pragma: no cover
            return self._json({"error": f"internal error: {e}"}, 500)

    def _phase3b(self, conn, path, qs):
        from . import insights
        user = int(qs["user"]) if qs.get("user") else None
        mode = int(qs.get("mode") or 0)
        if path == "/api/ml/models":
            return self._json(insights.models_info())
        if path == "/api/ml/profile":
            return self._json(insights.profile(conn, user, mode))
        if path == "/api/ml/nextpb":
            return self._json(insights.next_pb(conn, user, mode))
        if path == "/api/ml/recommend":
            return self._json(insights.recommend(conn, int(qs.get("k") or 12), qs.get("from") or "dump"))
        if path == "/api/ml/similar":
            return self._json(insights.similar(conn, qs["map"], int(qs.get("k") or 10), qs.get("from") or "dump"))
        if path == "/api/ml/stars":
            return self._json(insights.star_check(conn, qs["map"], qs.get("mods") or 0))
        if path == "/api/coach":
            from . import coach
            r = coach.coach(conn)
            model = getattr(self.server, "coach_model", None)
            r["ollama"] = {"enabled": bool(model), "model": model,
                           **(coach.ollama_status(self.server.ollama_url) if model else {})}
            r["prompt_template"] = coach.PROMPT_TEMPLATE
            return self._json(r)
        if path == "/api/tourney/seed":
            from . import tourney
            players = [p for p in (qs.get("players") or "").split(",") if p.strip()] or None
            return self._json(tourney.seed_players(conn, players, int(qs.get("top") or 16), qs.get("country") or None, mode,
                                                   qs.get("method") or "skill", int(qs.get("groups") or 0)))
        if path == "/api/discord":
            d = getattr(self.server, "discord", None)
            return self._json(d.snapshot() if d else {"enabled": False})
        raise LookupError("not found")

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
                "pp_engine": difficulty.ENGINE or difficulty.FALLBACK_ENGINE,
                "osu_files_dir": get_meta(conn, "osu_files_dir"),
                "replays": conn.execute("SELECT COUNT(*) FROM replays").fetchone()[0],
                "pp_formula": ppmod.FORMULA_LABEL})
        if path == "/api/search":
            rows = offline.search(conn, src, **_filters(qs))
            acc = _f(qs, "acc", 0.98)
            files = get_meta(conn, "osu_files_dir")
            for r in rows:
                est = difficulty.for_map(r, files, acc=acc)
                r["pp_estimate"] = est["pp"] if est else None
                r["pp_engine"] = est["engine"] if est else None
            return self._json({"source": src, "count": len(rows), "results": rows})
        if path == "/api/pp":
            kw = _pp_kwargs(qs)
            if qs.get("beatmap"):
                m = offline.get_map(conn, src, qs["beatmap"])
                if not m:
                    raise LookupError("beatmap not found")
                return self._json({"map": m, "estimate": difficulty.for_map(m, get_meta(conn, "osu_files_dir"), **kw)})
            acc = kw.get("acc", 1.0)
            est = ppmod.estimate_pp(_f(qs, "stars"), acc, kw.get("misses", 0), kw.get("combo"),
                                    _f(qs, "max_combo", None, int), _f(qs, "objects", None, int), None,
                                    _f(qs, "od", 8.0), _f(qs, "ar", 9.0), difficulty.parse_mods(kw["mods"]))
            if est:
                est["engine"] = difficulty.FALLBACK_ENGINE
            return self._json({"estimate": est, "note": "No map given: this is the rough fallback formula"})
        if path == "/api/replays":
            return self._json({"replays": local.list_replays(conn)})
        if path == "/api/replay/analyze":
            row, rp, bm = replay_and_map(conn, qs.get("id"))
            res = dict(_analysis(row["path"], Path(row["path"]).stat().st_mtime_ns, row["map_path"],
                                 Path(row["map_path"]).stat().st_mtime_ns))
            res["replay"] = {k: row[k] for k in ("id", "player", "artist", "title", "version", "stars", "mods_str",
                                                 "accuracy", "played_at", "max_combo", "score")}
            res["objects"] = [{"t": h.time, "x": h.x, "y": h.y, "kind": h.kind, "end": h.end_time} for h in bm.hit_objects]
            res["cursor"] = analysis.cursor_track(rp, _f(qs, "step", 16, int))
            res["life"] = rp.life()
            st = difficulty.adjusted_settings(bm.ar, bm.od, bm.cs, bm.hp, rp.mods)
            ar = st["ar"]
            res["preempt"] = round((1200 + 600 * (5 - ar) / 5 if ar < 5 else 1200 - 750 * (ar - 5) / 5) * st["clock_rate"], 1)
            res["flip"] = bool(rp.mods & 16)
            res["settings"] = st
            try:
                res["pp"] = difficulty.calculate(row["map_path"], mods=rp.mods & ~(1 << 23), combo=rp.max_combo,
                                                 misses=rp.miss, n300=rp.n300, n100=rp.n100, n50=rp.n50,
                                                 n_geki=rp.geki, n_katu=rp.katu, mode=rp.mode)
            except Exception:
                res["pp"] = None
            return self._json(res)
        if path == "/api/replay/heatmap.svg":
            row, rp, bm = replay_and_map(conn, qs.get("id"))
            return self._send(200, analysis.heatmap_svg(rp, bm).encode("utf-8"), "image/svg+xml; charset=utf-8")
        if path == "/api/replay/compare":
            ra, a, bm = replay_and_map(conn, qs.get("a"))
            rb, b, _ = replay_and_map(conn, qs.get("b"))
            if ra["beatmap_md5"] != rb["beatmap_md5"]:
                raise ValueError("pick two replays of the same beatmap")
            res = analysis.compare(a, b, bm)
            res["a"]["label"] = f"{ra['player']} · {ra['mods_str']} · {(ra['played_at'] or '')[:10]}"
            res["b"]["label"] = f"{rb['player']} · {rb['mods_str']} · {(rb['played_at'] or '')[:10]}"
            res["a"]["errors"] = [[h["time"], h["error"]] for h in analysis.analyze(a, bm)["hits"]]
            res["b"]["errors"] = [[h["time"], h["error"]] for h in analysis.analyze(b, bm)["hits"]]
            return self._json(res)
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
        if path == "/api/progress":
            d = progress.dashboard(conn, qs.get("player"))
            d["sessions"] = d["sessions"][:_f(qs, "sessions", 30, int)]
            return self._json(d)
        if path == "/api/drills":
            return self._json(tools.drill_report(conn, qs.get("kind") or None, _f(qs, "band", None, int)))
        if path == "/api/mapgen/maps":
            gen = {r[0] for r in conn.execute("SELECT path FROM generated")}
            rows = [dict(r) for r in conn.execute(
                "SELECT md5, artist, title, version, stars, bpm, length, ar, od, cs, hp, mode, path, audio_path FROM local_maps "
                "WHERE path IS NOT NULL ORDER BY artist, title, stars")]
            for r in rows:
                r["generated"] = r["path"] in gen
                r["has_audio"] = bool(r["audio_path"] and Path(r["audio_path"]).is_file())
                r.pop("path"), r.pop("audio_path")
            return self._json({"maps": rows, "ffmpeg": bool(mapgen.ffmpeg_path()), "rubberband": mapgen.has_rubberband(),
                               "out_root": str(tools.out_root(conn))})
        if path == "/api/mapgen/preview":
            args = _mapgen_args(qs)
            res = tools.make_map(conn, **args, dry_run=True)
            row = tools.resolve_map(conn, args["key"])
            bm = parse_osu(Path(row["path"]).read_bytes())
            res.pop("text", None)
            res["original"] = {k: bm.summary()[k] for k in ("ar", "od", "cs", "hp", "bpm", "length_s", "circles", "sliders")}
            end = max((h.end_time for h in bm.hit_objects), default=0)
            buckets = [0] * (int(end // 1000) + 1)
            for h in bm.hit_objects:
                buckets[int(h.time // 1000)] += 1
            res["density"] = buckets
            res["miss_times"] = tools._replay_misses(conn, row.get("md5"))[0] if row.get("md5") else []
            return self._json(res)
        if path == "/api/generated":
            return self._json({"generated": mapgen.list_generated(conn)})
        if path == "/api/lazer":
            return self._json(lazer.status(conn))
        if path == "/api/library":
            return self._json(library.library_report(conn))
        if path.startswith("/api/ml/") or path.startswith("/api/coach") or path in ("/api/tourney/seed", "/api/discord"):
            return self._phase3b(conn, path, qs)
        if path == "/api/collections":
            return self._json({"collections": library.list_collections(conn),
                               "file": str(library.collection_file(conn))})
        if path == "/api/overlay/live":
            bridge = getattr(self.server, "tosu", None)
            return self._json(bridge.snapshot() if bridge else {"enabled": False})
        if path in ("/api/share/card.svg", "/api/share/card.png"):
            card = share.make_card(conn, qs.get("kind", "radar"), qs.get("which"))
            if path.endswith(".png"):
                try:
                    data = card.png()
                except RuntimeError as e:
                    raise LookupError(str(e))
                return self._send(200, data, "image/png", {"Content-Disposition": f"inline; filename={qs.get('kind', 'radar')}-card.png"})
            return self._send(200, card.svg().encode("utf-8"), "image/svg+xml; charset=utf-8")
        if path == "/api/share/info":
            d = progress.gather(conn)
            return self._json({"png": share.has_png(), "sessions": len(progress.sessions(d)),
                               "pbs": len(progress.pbs(d)["alerts"]),
                               "replays": [{"id": r["id"], "title": r.get("title"), "version": r.get("version"), "player": r["player"],
                                            "played_at": r["played_at"]} for r in local.list_replays(conn) if r.get("map_path")],
                               "share_dir": str(tools.db_dir(conn) / "share")})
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


def _num(v, cast=float):
    return None if v in (None, "") else cast(v)


def _mapgen_args(b: dict) -> dict:
    flag = lambda k, d=False: d if b.get(k) in (None, "") else str(b.get(k)).lower() in ("1", "true", "on", "yes")
    key = b.get("map") or b.get("key")
    if not key:
        raise ValueError("pick a map")
    cut = b.get("cut") or None
    if isinstance(cut, list):
        cut = (int(cut[0]), int(cut[1]))
    return {"key": str(key), "rate": _num(b.get("rate")) or 1.0, "ar": _num(b.get("ar")), "od": _num(b.get("od")),
            "cs": _num(b.get("cs")), "hp": _num(b.get("hp")), "scale_ar": flag("scale_ar"), "scale_od": flag("scale_od"),
            "cut": cut, "cut_auto": b.get("cut_auto") or None, "replay_id": _num(b.get("replay"), int),
            "length_ms": int((_num(b.get("length")) or 20) * 1000), "keep_pitch": flag("keep_pitch", True),
            "engine": "rubberband" if b.get("engine") == "rubberband" else "atempo", "label": (b.get("label") or None)}


def make_server(db_path, host="127.0.0.1", port=8727, tosu_url: str | None = None, coach_model: str | None = None,
                discord: str | None = None, ollama_url: str = "http://127.0.0.1:11434") -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("the web UI only binds to loopback (127.0.0.1)")
    handler = type("BoundHandler", (Handler,), {})
    handler.db_path = db_path
    srv = ThreadingHTTPServer((host, port), handler)
    srv.tosu = None
    if tosu_url:  # optional live data from tosu (a separate program the user runs); never our own memory reading
        from .tosu import TosuBridge
        srv.tosu = TosuBridge(tosu_url).start()
    srv.coach_model, srv.ollama_url = coach_model, ollama_url  # None = Coach page uses rules only (default)
    if coach_model:
        from .coach import check_model, check_url
        check_model(coach_model)
        check_url(ollama_url)
    srv.discord = None
    if discord is not None:  # optional Discord Rich Presence through the local Discord app
        from .presence import PresenceBridge
        srv.discord = PresenceBridge(discord or None, db_path, tosu=srv.tosu).start()
    srv.seen = set()  # paths requested so far (lets `osutk desktop --smoke` prove the page's JS ran)
    real_port = srv.server_address[1]
    handler.allowed_hosts = {f"127.0.0.1:{real_port}", f"localhost:{real_port}", f"[::1]:{real_port}"}
    connect(db_path).close()
    return srv


def serve_in_thread(db_path, port=0):
    srv = make_server(db_path, port=port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, t
