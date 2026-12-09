"""Exports: self-contained HTML reports (inline SVG, no CDN), M3U playlists,
collection.db files, CSV and JSON."""
from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from . import legacydb, local, offline

_SPECTRUM = [(0.1, "#4290fb"), (1.25, "#4fc0ff"), (2.0, "#4fffd5"), (2.5, "#7cff4f"), (3.3, "#f6f05c"),
             (4.2, "#ff8068"), (4.9, "#ff4e6f"), (5.8, "#c645b8"), (6.7, "#6563de"), (7.7, "#18158e"), (9.0, "#000000")]


def star_color(stars: float | None) -> str:
    """osu!'s difficulty colour spectrum, interpolated."""
    if stars is None:
        return "#85858b"
    if stars <= _SPECTRUM[0][0]:
        return _SPECTRUM[0][1]
    for (a, ca), (b, cb) in zip(_SPECTRUM, _SPECTRUM[1:]):
        if stars <= b:
            t = (stars - a) / (b - a)
            x = [int(ca[i:i + 2], 16) for i in (1, 3, 5)]
            y = [int(cb[i:i + 2], 16) for i in (1, 3, 5)]
            return "#" + "".join(f"{round(p + (q - p) * t):02x}" for p, q in zip(x, y))
    return _SPECTRUM[-1][1]


# ------------------------------------------------------------------ CSV / JSON
def to_csv(rows: list[dict], fields=None) -> str:
    rows = list(rows)
    fields = fields or (list(rows[0].keys()) if rows else [])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k) for k in fields})
    return buf.getvalue()


def to_json(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False, default=str)


# ------------------------------------------------------------------ playlist / collection
def playlist_m3u(rows: list[dict]) -> tuple[str, list[str]]:
    """Returns (m3u_text, missing_paths). One entry per distinct audio file."""
    lines, seen, missing = ["#EXTM3U"], set(), []
    for r in rows:
        a = r.get("audio_path")
        if not a or a in seen:
            continue
        seen.add(a)
        if not Path(a).is_file():
            missing.append(a)
        lines.append(f"#EXTINF:{int(r.get('length') or -1)},{r.get('artist') or ''} - {r.get('title') or ''}")
        lines.append(a)
    return "\n".join(lines) + "\n", missing


def collection_rows(conn, name: str) -> list[dict]:
    md5s = [r[0] for r in conn.execute("SELECT md5 FROM collections WHERE name = ? ORDER BY position", (name,))]
    by = {r["md5"]: r for r in offline.search(conn, "local", md5s=md5s, limit=1000)}
    return [by[m] for m in md5s if m in by]


def collection_db(name: str, md5s: list[str], merge_with: bytes | None = None, version: int = 20240820) -> bytes:
    cols: list[legacydb.Collection] = []
    if merge_with:
        version, cols = legacydb.read_collections(merge_with)
    uniq = list(dict.fromkeys(m for m in md5s if m))
    for c in cols:
        if c.name == name:
            c.md5s = list(dict.fromkeys(c.md5s + uniq))
            break
    else:
        cols.append(legacydb.Collection(name, uniq))
    return legacydb.write_collections(version, cols)


# ------------------------------------------------------------------ SVG charts
def svg_bars(items: list[tuple[str, float, str]], width=640, height=220, unit="") -> str:
    if not items:
        return '<p class="empty">No data</p>'
    pad_l, pad_b, pad_t = 36, 28, 12
    vmax = max(v for _, v, _ in items) or 1
    n = len(items)
    bw = (width - pad_l - 8) / n
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" class="chart">']
    for frac in (0, 0.5, 1):
        y = pad_t + (height - pad_t - pad_b) * (1 - frac)
        out.append(f'<line x1="{pad_l}" x2="{width - 4}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                   f'<text x="{pad_l - 6}" y="{y + 4:.1f}" class="axis" text-anchor="end">{round(vmax * frac)}</text>')
    for i, (label, v, color) in enumerate(items):
        h = (height - pad_t - pad_b) * v / vmax
        x = pad_l + i * bw + bw * 0.15
        out.append(f'<rect x="{x:.1f}" y="{height - pad_b - h:.1f}" width="{bw * 0.7:.1f}" height="{h:.1f}" rx="2" fill="{color}">'
                   f'<title>{html.escape(label)}: {v:g}{unit}</title></rect>')
        if n <= 24 or i % 2 == 0:
            out.append(f'<text x="{x + bw * 0.35:.1f}" y="{height - 10}" class="axis" text-anchor="middle">{html.escape(label)}</text>')
    out.append("</svg>")
    return "".join(out)


def svg_line(points: list[tuple[str, float]], width=640, height=220, fmt=lambda v: f"{v:.1f}", color="#ff66aa") -> str:
    if not points:
        return '<p class="empty">No data</p>'
    pad_l, pad_b, pad_t = 44, 28, 12
    vals = [v for _, v in points]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    span = width - pad_l - 12
    def xy(i, v):
        x = pad_l + (span * i / max(1, len(points) - 1))
        y = pad_t + (height - pad_t - pad_b) * (1 - (v - lo) / (hi - lo))
        return x, y
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" class="chart">']
    for frac in (0, 0.5, 1):
        v = lo + (hi - lo) * frac
        y = pad_t + (height - pad_t - pad_b) * (1 - frac)
        out.append(f'<line x1="{pad_l}" x2="{width - 4}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                   f'<text x="{pad_l - 6}" y="{y + 4:.1f}" class="axis" text-anchor="end">{fmt(v)}</text>')
    pts = [xy(i, v) for i, (_, v) in enumerate(points)]
    out.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" points="'
               + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) + '"/>')
    for (label, v), (x, y) in zip(points, pts):
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"><title>{html.escape(label)}: {fmt(v)}</title></circle>')
    step = max(1, len(points) // 6)
    for i in range(0, len(points), step):
        x, _ = pts[i]
        out.append(f'<text x="{x:.1f}" y="{height - 10}" class="axis" text-anchor="middle">{html.escape(points[i][0][5:])}</text>')
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------------ HTML report
_CSS = """
:root{color-scheme:dark;--bg:#141415;--card:#19191b;--raised:#232325;--line:rgba(237,237,237,.08);
--t1:#ededed;--t2:#a1a1a6;--t3:#85858b;--accent:#ff66aa}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--t1);
font:14px/20px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1120px;margin:0 auto;padding:32px 24px 64px}
h1{font-size:28px;line-height:1.15;font-weight:500;margin:0 0 4px}h2{font-size:16px;font-weight:500;margin:0 0 12px}
.meta{color:var(--t3);font:12px/16px ui-monospace,"SF Mono",Menlo,monospace;margin:0 0 32px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px}
.stat .label{color:var(--t2);font-size:13px}.stat .value{font-size:28px;line-height:1;font-weight:500;margin-top:12px;
font-variant-numeric:tabular-nums}.stat .sub{color:var(--t3);font-size:12px;margin-top:8px}
.row{display:grid;grid-template-columns:2fr 1fr;gap:12px;margin-bottom:24px}
section{margin-bottom:24px}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{color:var(--t3);font-weight:400;font-size:12px;text-align:left;padding:8px;border-bottom:1px solid var(--line)}
td{padding:8px;border-bottom:1px solid var(--line)}td.n,th.n{text-align:right}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px;vertical-align:1px}
.muted{color:var(--t2)}.chart{width:100%;height:auto}.chart .grid{stroke:rgba(237,237,237,.08)}
.chart .axis{fill:#85858b;font:11px ui-monospace,"SF Mono",Menlo,monospace}.empty{color:var(--t3)}
ol.list{margin:0;padding:0;list-style:none}ol.list li{display:flex;justify-content:space-between;padding:6px 0;
border-bottom:1px solid var(--line)}ol.list li span:last-child{color:var(--t2);font-variant-numeric:tabular-nums}
@media (max-width:760px){.stats{grid-template-columns:repeat(2,1fr)}.row{grid-template-columns:1fr}}
"""


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _stat(label, value, sub=""):
    return f'<div class="card stat"><div class="label">{_e(label)}</div><div class="value">{_e(value)}</div>' + \
           (f'<div class="sub">{_e(sub)}</div>' if sub else "") + "</div>"


def _map_cell(r) -> str:
    return (f'<span class="dot" style="background:{star_color(r.get("stars"))}"></span>{_e(r.get("artist"))} - '
            f'{_e(r.get("title"))} <span class="muted">[{_e(r.get("version"))}]</span>')


def report_html(conn, sources=("local", "dump"), title="osu! toolkit report") -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts = [f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>{_e(title)}</title><style>{_CSS}</style><main><h1>{_e(title)}</h1>"
             f"<p class=meta>Generated {now} from local files only. pp values are approximate estimates.</p>"]
    if "local" in sources and conn.execute("SELECT 1 FROM local_scores LIMIT 1").fetchone():
        s = local.local_stats(conn)
        p = local.practice(conn)
        top_pp = s["top_plays"][0]["pp_estimate"] if s["top_plays"] else None
        parts.append(f"<h2>Your plays{(' · ' + _e(s['player_name'])) if s['player_name'] else ''}</h2><div class=stats>"
                     + _stat("Plays", f"{s['plays']:,}", f"{s['unique_maps']} maps")
                     + _stat("Average accuracy", f"{s['avg_accuracy'] * 100:.2f}%" if s["avg_accuracy"] else "–")
                     + _stat("Best estimated pp", f"{top_pp:,.0f}" if top_pp else "–", "approximate")
                     + _stat("Last play", (s["last_play"] or "–")[:10]) + "</div>")
        trend = [(t["week"], t["accuracy"] * 100) for t in s["accuracy_trend"]]
        grades = "".join(f"<li><span>{_e(g)}</span><span>{n}</span></li>"
                         for g, n in sorted(s["grades"].items(), key=lambda kv: "SSH SS SH S A B C D".split().index(kv[0])
                                            if kv[0] in "SSH SS SH S A B C D".split() else 99))
        parts.append(f"<div class=row><div class=card><h2>Weekly accuracy</h2>{svg_line(trend, fmt=lambda v: f'{v:.1f}%')}</div>"
                     f"<div class=card><h2>Grades</h2><ol class=list>{grades}</ol></div></div>")
        rows = "".join(f"<tr><td>{_map_cell(h)}</td><td class=n>{h['accuracy'] * 100:.2f}%</td><td>{_e(h['mods_str'])}</td>"
                       f"<td class=n>{h['pp_estimate']:.0f}</td><td class=n>{_e((h['played_at'] or '')[:10])}</td></tr>"
                       for h in s["top_plays"])
        parts.append(f"<section class=card><h2>Top plays by estimated pp</h2><table><tr><th>Map</th><th class=n>Accuracy</th>"
                     f"<th>Mods</th><th class=n>pp (est.)</th><th class=n>Date</th></tr>{rows}</table></section>")
        retry = "".join(f"<li><span>{_map_cell(r)}</span><span>{_e(r['why'])}</span></li>" for r in p["retry"])
        weak = "".join(f"<li><span>{_map_cell(r)}</span><span>{_e(r['why'])}</span></li>" for r in p["weakest"])
        parts.append(f"<div class=row><div class=card><h2>Worth a retry</h2><ol class=list>{retry or '<li>Nothing yet</li>'}</ol></div>"
                     f"<div class=card><h2>Weakest maps</h2><ol class=list>{weak or '<li>Nothing yet</li>'}</ol></div></div>")
    if "dump" in sources and conn.execute("SELECT 1 FROM beatmaps LIMIT 1").fetchone():
        d = offline.stats(conn, "dump")
        parts.append("<h2>Beatmap dump</h2><div class=stats>" + _stat("Beatmaps", f"{d['maps']:,}")
                     + _stat("Average stars", d["avg_stars"]) + _stat("Average BPM", d["avg_bpm"])
                     + _stat("Scores", f"{d['scores']:,}", f"{d['users']} players") + "</div>")
        bars = [(f"{h['stars']:.1f}", h["count"], star_color(h["stars"] + 0.25)) for h in d["star_histogram"]]
        mappers = "".join(f"<li><span>{_e(m['creator'])}</span><span>{m['maps']}</span></li>" for m in d["top_mappers"])
        parts.append(f"<div class=row><div class=card><h2>Maps by star rating</h2>{svg_bars(bars)}</div>"
                     f"<div class=card><h2>Most maps by mapper</h2><ol class=list>{mappers}</ol></div></div>")
        if d["top_users"]:
            rows = "".join(f"<tr><td>{_e(u['username'] or u['user_id'])}</td><td>{_e(u['country'])}</td>"
                           f"<td class=n>{(u['pp'] or 0):,.0f}</td><td class=n>{(u['accuracy'] or 0):.2f}%</td>"
                           f"<td class=n>{(u['playcount'] or 0):,}</td></tr>" for u in d["top_users"])
            parts.append(f"<section class=card><h2>Top players in the dump</h2><table><tr><th>Player</th><th>Country</th>"
                         f"<th class=n>pp</th><th class=n>Accuracy</th><th class=n>Plays</th></tr>{rows}</table></section>")
    if len(parts) == 1:
        parts.append("<p class=empty>No data yet. Import a dump or scan your osu! folder first.</p>")
    parts.append("</main></html>")
    return "".join(parts)
