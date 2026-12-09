"""Sharing, all local: shareable cards (SVG always, PNG with Pillow) and a static multi-page profile site.
Nothing is uploaded; files are written where you say."""
from __future__ import annotations

import html
import math
import sys
from datetime import datetime
from pathlib import Path

from . import analysis, export, local, progress
from .osufile import parse_osu
from .replay import parse_osr

W, H = 1200, 630
BG, CARD, RAISED, LINE = "#141415", "#19191b", "#232325", "#2a2a2d"
T1, T2, T3, ACCENT = "#ededed", "#a1a1a6", "#85858b", "#ff66aa"
SANS = "system-ui,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',sans-serif"
MONO = "ui-monospace,'SF Mono','JetBrains Mono',Menlo,Consolas,monospace"


# ---------------------------------------------------------------- one drawing, two renderers
class PillowMissing(RuntimeError):
    """PNG output was asked for but Pillow isn't installed."""


class Card:
    """A tiny vector scene rendered to SVG (always) or PNG (needs Pillow)."""

    def __init__(self, w=W, h=H, title="osu-toolkit card"):
        self.w, self.h, self.title, self.ops = w, h, title, []

    def rect(self, x, y, w, h, fill, r=0, stroke=None):
        self.ops.append(("rect", x, y, w, h, fill, r, stroke)); return self

    def text(self, x, y, s, size=24, fill=T1, mono=False, weight=400, anchor="start"):
        self.ops.append(("text", x, y, str(s), size, fill, mono, weight, anchor)); return self

    def line(self, pts, stroke, width=2):
        self.ops.append(("line", [tuple(p) for p in pts], stroke, width)); return self

    def polygon(self, pts, fill, stroke=None, width=2):
        self.ops.append(("poly", [tuple(p) for p in pts], fill, stroke, width)); return self

    def circle(self, x, y, r, fill, stroke=None, width=2):
        self.ops.append(("circle", x, y, r, fill, stroke, width)); return self

    def svg(self) -> str:
        e = lambda s: html.escape(str(s), quote=True)
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
               f'role="img" aria-label="{e(self.title)}"><title>{e(self.title)}</title>']
        for op in self.ops:
            k = op[0]
            if k == "rect":
                _, x, y, w, h, fill, r, stroke = op
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"'
                           + (f' stroke="{stroke}"' if stroke else "") + "/>")
            elif k == "text":
                _, x, y, s, size, fill, mono, weight, anchor = op
                out.append(f'<text x="{x}" y="{y}" font-family="{e(MONO if mono else SANS)}" font-size="{size}" '
                           f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{e(s)}</text>')
            elif k == "line":
                _, pts, stroke, width = op
                out.append(f'<polyline fill="none" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round" '
                           f'stroke-linecap="round" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}"/>')
            elif k == "poly":
                _, pts, fill, stroke, width = op
                out.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="{fill}"'
                           + (f' stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round"' if stroke else "") + "/>")
            elif k == "circle":
                _, x, y, r, fill, stroke, width = op
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}"'
                           + (f' stroke="{stroke}" stroke-width="{width}"' if stroke else "") + "/>")
        return "".join(out) + "</svg>"

    def png(self, scale: int = 1) -> bytes:
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            raise PillowMissing("PNG cards need Pillow: pip install 'osu-toolkit[cards]' (SVG cards work without it)") from None
        import io
        s = scale
        img = Image.new("RGBA", (self.w * s, self.h * s), BG)
        d = ImageDraw.Draw(img, "RGBA")
        for op in self.ops:
            k = op[0]
            if k == "rect":
                _, x, y, w, h, fill, r, stroke = op
                d.rounded_rectangle([x * s, y * s, (x + w) * s, (y + h) * s], radius=r * s, fill=_rgba(fill),
                                    outline=_rgba(stroke) if stroke else None)
            elif k == "text":
                _, x, y, txt, size, fill, mono, weight, anchor = op
                f = _font(size * s, mono, weight)
                a = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
                d.text((x * s, y * s), txt, font=f, fill=_rgba(fill), anchor=a)
            elif k == "line":
                _, pts, stroke, width = op
                d.line([(x * s, y * s) for x, y in pts], fill=_rgba(stroke), width=max(1, int(width * s)), joint="curve")
            elif k == "poly":
                _, pts, fill, stroke, width = op
                f = _rgba(fill)
                if f and f[3] < 255:  # translucent fill: draw on a layer and blend
                    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
                    ImageDraw.Draw(layer).polygon([(x * s, y * s) for x, y in pts], fill=f)
                    img.alpha_composite(layer)
                    d = ImageDraw.Draw(img, "RGBA")
                elif f:
                    d.polygon([(x * s, y * s) for x, y in pts], fill=f)
                if stroke:
                    d.line([(x * s, y * s) for x, y in pts + pts[:1]], fill=_rgba(stroke), width=max(1, int(width * s)), joint="curve")
            elif k == "circle":
                _, x, y, r, fill, stroke, width = op
                d.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=_rgba(fill),
                          outline=_rgba(stroke) if stroke else None, width=max(1, int(width * s)))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG", optimize=True)
        return buf.getvalue()


def _rgba(c):
    if c is None or c == "none":
        return None
    if c.startswith("rgba("):
        r, g, b, a = [float(x) for x in c[5:-1].split(",")]
        return (int(r), int(g), int(b), int(a * 255))
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


_FONT_CACHE: dict = {}
_FONT_FILES = {
    False: ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/SFNS.ttf",
            "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"],
    True: ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/System/Library/Fonts/Menlo.ttc",
           "C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/cour.ttf"],
}


def _font(size, mono, weight):
    from PIL import ImageFont
    key = (int(size), mono, weight >= 500)
    if key not in _FONT_CACHE:
        f = None
        files = list(_FONT_FILES[mono])
        for p in files:
            if Path(p).is_file():
                try:
                    f = ImageFont.truetype(p, int(size))
                    break
                except OSError:
                    continue
        _FONT_CACHE[key] = f or ImageFont.load_default(int(size))
    return _FONT_CACHE[key]


def has_png() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------- helpers
def _local(iso, fmt="%d %b %Y, %H:%M"):
    if not iso:
        return "–"
    return datetime.fromisoformat(iso).astimezone(progress.local_tz()).strftime(fmt).lstrip("0")


def _frame(c: Card, kicker: str, subtitle: str = ""):
    c.rect(0, 0, c.w, c.h, BG)
    c.rect(32, 32, c.w - 64, c.h - 64, CARD, r=20, stroke=LINE)
    # the toolkit mark: ring with an accent core
    c.circle(80, 84, 11, "none", stroke=T1, width=3).circle(80, 84, 5, ACCENT)
    c.text(102, 92, "osu-toolkit", 22, T2)
    c.text(c.w - 72, 92, kicker, 20, T3, mono=True, anchor="end")
    if subtitle:
        c.text(72, c.h - 64, subtitle, 18, T3)
    return c


def _stat(c: Card, x, y, label, value, unit="", accent=False):
    c.text(x, y, label, 20, T2)
    c.text(x, y + 52, value, 46, ACCENT if accent else T1, mono=True, weight=500)
    if unit:
        c.text(x + 30 * len(str(value)) + 8, y + 52, unit, 22, T3)


def _f1(v, d=1):
    return "" if not v else f"{v:.{d}f}"


def _cut(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------- cards
def session_card(session: dict, tz_label: str) -> Card:
    c = _frame(Card(title="Session card"), "session", f"times in {tz_label} · made locally with osu-toolkit")
    c.text(72, 168, f"Session · {_local(session['start'])}", 40, T1, weight=500)
    c.text(72, 206, f"{session['minutes']:.0f} minutes" + (" · tilt warning" if session.get("tilt") else ""), 22, T2)
    _stat(c, 72, 268, "Plays", session["plays"])
    _stat(c, 272, 268, "Accuracy", f"{(session['avg_accuracy'] or 0) * 100:.2f}%")
    _stat(c, 552, 268, "Best pp", f"{session['best_pp']:.0f}" if session.get("best_pp") else "–", accent=True)
    _stat(c, 812, 268, "Misses", session["misses"])
    accs = [p["accuracy"] * 100 for p in session.get("items", []) if p.get("accuracy") is not None]
    if len(accs) >= 2:
        x0, x1, y0, y1 = 72, c.w - 72, 400, 520
        lo, hi = min(accs) - 0.5, max(accs) + 0.5
        pts = [(x0 + (x1 - x0) * i / (len(accs) - 1), y1 - (y1 - y0) * (a - lo) / (hi - lo)) for i, a in enumerate(accs)]
        for f in (0, 0.5, 1):
            y = y1 - (y1 - y0) * f
            c.line([(x0, y), (x1, y)], RAISED, 1)
        c.line(pts, ACCENT, 3)
        for x, y in pts:
            c.circle(x, y, 4, CARD, stroke=ACCENT, width=2)
        c.text(x1, y0 - 12, f"accuracy per play · {lo + 0.5:.1f}% to {hi - 0.5:.1f}%", 16, T3, mono=True, anchor="end")
    return c


def pb_card(pb: dict, stars=None, mods="", tz_label="") -> Card:
    from .export import star_color
    c = _frame(Card(title="Personal best card"), "personal best", f"{_local(pb['at'])} ({tz_label}) · made locally with osu-toolkit")
    c.text(72, 176, "Highest pp play ever" if pb["kind"] == "pp_pb" else "New best on this map", 26, T2)
    c.circle(84, 236, 10, star_color(stars))
    c.text(106, 248, _cut(pb.get("title"), 40), 44, T1, weight=500)
    c.text(106, 292, f"[{_cut(pb.get('version'), 40)}]" + (f"  {stars:.2f} stars" if stars else "") + (f"  +{mods}" if mods and mods != "NM" else ""), 24, T2)
    unit = "pp" if pb["metric"] == "pp" else "%"
    c.text(72, 470, f"{pb['value']:.2f}", 132, ACCENT, mono=True, weight=500)
    c.text(72 + 80 * len(f"{pb['value']:.2f}") + 12, 470, unit, 40, T2)
    c.text(c.w - 72, 470, f"was {pb['previous']:.2f} {unit}", 28, T3, mono=True, anchor="end")
    return c


AXES = [("aim", "Aim"), ("speed", "Speed"), ("accuracy", "Accuracy"), ("stamina", "Stamina"), ("consistency", "Consistency")]


def radar_card(radar: dict, player: str | None = None) -> Card:
    c = _frame(Card(title="Skill radar card"), "skill radar", f"from {radar['plays']} local plays · rough guide, not an official rating")
    c.text(72, 168, f"{player}'s skill radar" if player else "Skill radar", 40, T1, weight=500)
    cx, cy, R = 820, 340, 190
    pt = lambda i, f: (cx + math.cos(-math.pi / 2 + i * 2 * math.pi / 5) * R * f, cy + math.sin(-math.pi / 2 + i * 2 * math.pi / 5) * R * f)
    for f in (0.25, 0.5, 0.75, 1):
        c.polygon([pt(i, f) for i in range(5)], "none", stroke=RAISED, width=1.5)
    for i in range(5):
        c.line([(cx, cy), pt(i, 1)], RAISED, 1.5)
    vals = [(radar["axes"].get(k) or 0) / 100 for k, _ in AXES]
    shape = [pt(i, max(0.02, v)) for i, v in enumerate(vals)]
    c.polygon(shape, "rgba(255,102,170,0.16)", stroke=ACCENT, width=3)
    for x, y in shape:
        c.circle(x, y, 5, CARD, stroke=ACCENT, width=2.5)
    for i, (k, label) in enumerate(AXES):
        x, y = pt(i, 1.22)
        anchor = "middle" if abs(x - cx) < 10 else ("start" if x > cx else "end")
        c.text(x, y, label, 18, T2, anchor=anchor)
    for j, (k, label) in enumerate(AXES):
        v = radar["axes"].get(k)
        y = 236 + j * 62
        c.text(72, y, label, 22, T2)
        c.text(380, y, "–" if v is None else f"{v:.0f}", 30, T1, mono=True, weight=500, anchor="end")
        c.rect(72, y + 14, 308, 4, RAISED, r=2)
        if v:
            c.rect(72, y + 14, 308 * v / 100, 4, ACCENT if v == max(x or 0 for x in radar["axes"].values()) else T3, r=2)
    return c


def replay_card(res: dict, info: dict) -> Card:
    c = _frame(Card(title="Replay summary card"), "replay", f"{_local(info.get('played_at'))} · made locally with osu-toolkit")
    c.text(72, 168, _cut(f"{info.get('artist') or ''} - {info.get('title') or ''}", 46), 36, T1, weight=500)
    c.text(72, 204, f"[{_cut(info.get('version'), 40)}]  {info.get('player')}" + (f"  +{info['mods_str']}" if info.get("mods_str") not in (None, "NM") else ""), 22, T2)
    s = res.get("summary") or {}
    cnt = res.get("counts") or {}
    _stat(c, 72, 260, "Unstable rate", f"{s['unstable_rate']:.0f}" if s.get("unstable_rate") is not None else "–", accent=True)
    _stat(c, 332, 260, "Mean error", f"{s['mean_error']:+.1f}" if s.get("mean_error") is not None else "–", "ms")
    _stat(c, 632, 260, "Accuracy", f"{(info.get('accuracy') or 0) * 100:.2f}%")
    c.text(880, 280, "Misses", 20, T2)
    c.text(880, 332, f"{res.get('aim_misses', 0)} aim · {res.get('tap_misses', 0)} tap", 28, T1, mono=True, weight=500)
    hits = res.get("hits") or []
    if hits:
        x0, x1, y0, y1 = 72, c.w - 72, 400, 536
        tmax = max(h["time"] for h in hits) or 1
        lim = max(abs(h["error"]) for h in hits) or 1
        c.line([(x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)], RAISED, 1.5)
        for h in hits:
            x = x0 + (x1 - x0) * h["time"] / tmax
            y = (y0 + y1) / 2 - (y1 - y0) / 2 * h["error"] / lim
            c.circle(x, y, 3, T2 if h.get("judgement") in ("300", "MAX") else ACCENT)
        for m in res.get("misses") or []:
            x = x0 + (x1 - x0) * min(1, m["time"] / tmax)
            c.line([(x, y0), (x, y1)], ACCENT, 2)
        c.text(x1, y0 - 12, f"hit error over time · ±{lim:.0f} ms · 300s {cnt.get('300', 0)}, 100s {cnt.get('100', 0)}, 50s {cnt.get('50', 0)}",
               16, T3, mono=True, anchor="end")
    return c


def write_card(card: Card, out: Path, fmt: str | None = None) -> Path:
    out = Path(out)
    fmt = fmt or out.suffix.lower().lstrip(".") or "svg"
    if fmt == "png":
        out.write_bytes(card.png())
    elif fmt == "svg":
        out.write_text(card.svg(), encoding="utf-8")
    else:
        raise ValueError("card format must be svg or png")
    return out


# ---------------------------------------------------------------- cards from data
def replay_analysis(conn, replay_id) -> tuple[dict, dict]:
    r = local.get_replay(conn, replay_id)
    if not r.get("map_path") or not Path(r["map_path"]).is_file():
        raise LookupError("the beatmap for this replay is not found locally")
    res = analysis.analyze(parse_osr(Path(r["path"]).read_bytes()), parse_osu(Path(r["map_path"]).read_bytes()))
    return res, r


def make_card(conn, kind: str, which=None) -> Card:
    d = progress.dashboard(conn)
    tz = d["timezone"]
    if kind == "radar":
        from .store import get_meta
        return radar_card(d["radar"], get_meta(conn, "osudb_player"))
    if kind == "session":
        if not d["sessions"]:
            raise LookupError("no sessions yet")
        i = int(which or 0)
        full = progress.sessions(progress.gather(conn))[::-1]
        return session_card(full[i], tz)
    if kind == "pb":
        alerts = progress.pbs(progress.gather(conn))["alerts"]
        if not alerts:
            raise LookupError("no personal bests yet (a PB needs at least two plays on a map)")
        pb = alerts[int(which or 0)]
        star = conn.execute("SELECT stars FROM local_maps WHERE md5 = ?", (pb["beatmap_md5"],)).fetchone()
        return pb_card(pb, star[0] if star else None, tz_label=tz)
    if kind == "replay":
        reps = local.list_replays(conn)
        if not reps:
            raise LookupError("no replays yet")
        res, r = replay_analysis(conn, which if which is not None else reps[0]["id"])
        return replay_card(res, r)
    raise ValueError("card kind must be session, pb, radar or replay")


# ---------------------------------------------------------------- static site
CSS = """:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#141415;color:#ededed;
font:15px/22px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}a{color:inherit}
.wrap{max-width:1120px;margin:0 auto;padding:32px 24px 64px}
header{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:32px}
.brand{display:flex;align-items:center;gap:10px;font-weight:500}
.mark{width:16px;height:16px;border-radius:50%;border:2px solid #ededed;position:relative;display:inline-block}
.mark::after{content:"";position:absolute;inset:3px;border-radius:50%;background:#ff66aa}
nav{display:flex;gap:4px;flex-wrap:wrap}nav a{padding:6px 12px;border-radius:8px;color:#a1a1a6;text-decoration:none}
nav a[aria-current]{background:#232325;color:#ededed}
h1{font-size:32px;line-height:1.15;font-weight:500;margin:0 0 4px}h2{font-size:16px;font-weight:500;margin:0 0 12px}
.sub{color:#a1a1a6;margin:0 0 24px}.card{background:#19191b;border:1px solid rgba(237,237,237,.08);border-radius:14px;padding:20px;margin-bottom:12px}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:12px}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
.k{color:#a1a1a6;font-size:13px}.v{font:500 28px/1.1 ui-monospace,Menlo,Consolas,monospace;margin-top:10px;font-variant-numeric:tabular-nums}
.s{color:#85858b;font-size:12px;margin-top:6px}
table{width:100%;border-collapse:collapse;font-size:14px}th{color:#85858b;font-weight:400;text-align:left;font-size:12px;padding:6px 8px}
td{padding:8px;border-top:1px solid rgba(237,237,237,.08)}td.n,th.n{text-align:right;font-family:ui-monospace,Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px;vertical-align:1px}
.faint{color:#85858b}.tilt{color:#a1a1a6;font-size:13px;padding:0 8px 10px 24px;border-top:0}
img.cardimg{width:100%;height:auto;border-radius:12px;display:block}
footer{color:#85858b;font-size:12px;margin-top:32px}
@media (max-width:800px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.two{grid-template-columns:1fr}}"""


def _page(title, current, body, player, tz):
    e = html.escape
    pages = [("index.html", "Profile"), ("plays.html", "Plays"), ("sessions.html", "Sessions"), ("replays.html", "Replays"), ("cards.html", "Cards")]
    nav = "".join(f'<a href="{f}"' + (' aria-current="page"' if f == current else "") + f">{l}</a>" for f, l in pages)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src \'self\' data:">'
            f"<title>{e(title)} · {e(player or 'osu! profile')}</title><style>{CSS}</style></head><body><div class=\"wrap\">"
            f'<header><div class="brand"><span class="mark"></span>{e(player or "osu! profile")}</div><nav>{nav}</nav></header>'
            f"{body}<footer>Made on {datetime.now().astimezone().strftime('%d %b %Y')} with osu-toolkit from local files. "
            f"Times in {e(tz)}. pp numbers are estimates from rosu-pp, not official.</footer></div></body></html>")


def export_site(conn, out, player=None, cards_png: bool | None = None, force: bool = False) -> dict:
    """Write a static, self-contained profile site (no scripts, no outside requests) into `out`."""
    from .store import get_meta
    out = Path(out)
    if out.exists() and any(out.iterdir()) and not force:
        raise FileExistsError(f"{out} is not empty; pick a new folder or pass --force")
    (out / "cards").mkdir(parents=True, exist_ok=True)
    e = html.escape
    d = progress.dashboard(conn, player)
    player = player or get_meta(conn, "osudb_player") or next((p.get("player") for p in progress.gather(conn) if p.get("player")), None)
    tz = d["timezone"]
    stats = local.local_stats(conn, player if player in (local.local_stats(conn)["players"] or []) else None)
    st = d["streaks"]
    cards_png = has_png() if cards_png is None else cards_png
    written = []

    def card(name, c):
        write_card(c, out / "cards" / f"{name}.svg")
        written.append(f"cards/{name}.svg")
        if cards_png:
            write_card(c, out / "cards" / f"{name}.png")
            written.append(f"cards/{name}.png")

    card("radar", radar_card(d["radar"], player))
    full_sessions = progress.sessions(progress.gather(conn, player))[::-1]
    if full_sessions:
        card("session-latest", session_card(full_sessions[0], tz))
    alerts = progress.pbs(progress.gather(conn, player))["alerts"]
    if alerts:
        star = conn.execute("SELECT stars FROM local_maps WHERE md5 = ?", (alerts[0]["beatmap_md5"],)).fetchone()
        card("pb-latest", pb_card(alerts[0], star[0] if star else None, tz_label=tz))
    reps = [r for r in local.list_replays(conn) if r.get("map_path") and Path(r["map_path"]).is_file()]
    rep_rows = []
    for r in reps[:12]:
        try:
            res = analysis.analyze(parse_osr(Path(r["path"]).read_bytes()), parse_osu(Path(r["map_path"]).read_bytes()))
        except Exception:
            continue
        rep_rows.append((r, res))
    if rep_rows:
        card("replay-latest", replay_card(rep_rows[0][1], rep_rows[0][0]))

    def svg_inline(c: Card):
        return c.svg().replace("<svg ", '<svg style="width:100%;height:auto;display:block" ', 1)

    top = stats.get("top_plays") or []
    dot = lambda s: f'<span class="dot" style="background:{export.star_color(s)}"></span>'
    body = (f"<h1>{e(player or 'Profile')}</h1><p class=\"sub\">{d['plays']} local plays · {stats.get('unique_maps', 0)} maps · "
            f"first {e(_local(stats.get('first_play'), '%d %b %Y'))}, last {e(_local(stats.get('last_play'), '%d %b %Y'))}</p>"
            f'<div class="grid"><div class="card"><div class="k">Streak</div><div class="v">{st["current"]} days</div><div class="s">longest {st["longest"]}</div></div>'
            f'<div class="card"><div class="k">Average accuracy</div><div class="v">{(stats.get("avg_accuracy") or 0) * 100:.2f}%</div><div class="s">all local plays</div></div>'
            f'<div class="card"><div class="k">Best play</div><div class="v">{(d["pbs"].get("best_pp") or 0):.0f} pp</div><div class="s">rosu-pp estimate</div></div>'
            f'<div class="card"><div class="k">Sessions</div><div class="v">{len(d["sessions"])}</div><div class="s">gap over 30 min starts a new one</div></div></div>'
            f'<div class="card">{svg_inline(radar_card(d["radar"], player))}</div>'
            f'<div class="card"><h2>Top plays</h2><table><tr><th>Map</th><th class="n">Accuracy</th><th class="n">Misses</th><th class="n">pp</th></tr>'
            + "".join(f'<tr><td>{dot(t.get("stars"))}{e(t.get("artist") or "")} - {e(t.get("title") or "")} <span class="faint">[{e(t.get("version") or "")}]</span></td>'
                      f'<td class="n">{(t.get("accuracy") or 0) * 100:.2f}%</td><td class="n">{t.get("miss")}</td><td class="n">{(t.get("pp_estimate") or 0):.1f}</td></tr>' for t in top[:10])
            + "</table></div>")
    (out / "index.html").write_text(_page("Profile", "index.html", body, player, tz), encoding="utf-8")
    hist = local.history(conn, None, 500)
    body = "<h1>Plays</h1><p class=\"sub\">Newest first, from your local scores.db</p><div class=\"card\"><table><tr><th>Date</th><th>Map</th><th>Mods</th><th class=\"n\">Accuracy</th><th class=\"n\">Combo</th><th class=\"n\">Misses</th><th class=\"n\">pp</th></tr>" + \
        "".join(f'<tr><td>{e(_local(h["played_at"]))}</td><td>{dot(h.get("stars"))}{e(h.get("title") or h["beatmap_md5"][:8])} <span class="faint">[{e(h.get("version") or "?")}]</span></td>'
                f'<td>{e(h.get("mods_str"))}</td><td class="n">{(h.get("accuracy") or 0) * 100:.2f}%</td><td class="n">{h.get("max_combo")}</td><td class="n">{h.get("miss")}</td>'
                f'<td class="n">{_f1(h.get("pp_estimate"))}</td></tr>' for h in hist) + "</table></div>"
    (out / "plays.html").write_text(_page("Plays", "plays.html", body, player, tz), encoding="utf-8")
    body = "<h1>Sessions</h1><p class=\"sub\">A gap of more than 30 minutes starts a new session</p><div class=\"card\"><table><tr><th>Started</th><th class=\"n\">Plays</th><th class=\"n\">Minutes</th><th class=\"n\">Accuracy</th><th class=\"n\">Best pp</th></tr>" + \
        "".join(f'<tr><td>{e(_local(s["start"]))}</td><td class="n">{s["plays"]}</td><td class="n">{s["minutes"]:.0f}</td><td class="n">{(s["avg_accuracy"] or 0) * 100:.2f}%</td>'
                f'<td class="n">{_f1(s.get("best_pp"), 0)}</td></tr>' + "".join(f'<tr><td class="tilt" colspan="5">{e(t["text"])}</td></tr>' for t in s["tilt"])
                for s in d["sessions"]) + "</table></div>" + \
        ("<div class=\"card\"><h2>Personal bests</h2><table>" + "".join(f'<tr><td>{e(_local(a["at"]))}</td><td>{e(a["text"])}</td></tr>' for a in d["pbs"]["alerts"][:30]) + "</table></div>" if d["pbs"]["alerts"] else "")
    (out / "sessions.html").write_text(_page("Sessions", "sessions.html", body, player, tz), encoding="utf-8")
    body = "<h1>Replays</h1><p class=\"sub\">Hit timing from your saved replays</p>" + ("".join(
        f'<div class="card">{svg_inline(replay_card(res, r))}</div>' for r, res in rep_rows) or '<div class="card faint">No replays with their maps found.</div>')
    (out / "replays.html").write_text(_page("Replays", "replays.html", body, player, tz), encoding="utf-8")
    body = "<h1>Cards</h1><p class=\"sub\">Images to share. They are files in the cards folder next to this page</p>" + "".join(
        f'<div class="card"><img class="cardimg" src="{f}" alt="{e(f)}"><div class="s">{e(f)}</div></div>' for f in written if f.endswith(".svg"))
    (out / "cards.html").write_text(_page("Cards", "cards.html", body, player, tz), encoding="utf-8")
    pages = ["index.html", "plays.html", "sessions.html", "replays.html", "cards.html"]
    return {"folder": str(out), "pages": pages, "cards": written, "png": cards_png}
