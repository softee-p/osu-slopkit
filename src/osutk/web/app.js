"use strict";
// osu-toolkit local UI. Talks only to the local server (same origin). No outside requests.

const ICONS = {
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  compass: '<circle cx="12" cy="12" r="10"/><path d="m16.24 7.76-2.12 6.36-6.36 2.12 2.12-6.36z"/>',
  chart: '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  history: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  monitor: '<rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
};
const icon = n => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
const SPECTRUM = [[0.1,"#4290fb"],[1.25,"#4fc0ff"],[2,"#4fffd5"],[2.5,"#7cff4f"],[3.3,"#f6f05c"],[4.2,"#ff8068"],[4.9,"#ff4e6f"],[5.8,"#c645b8"],[6.7,"#6563de"],[7.7,"#18158e"],[9,"#000000"]];
function starColor(s) {
  if (s == null) return "#85858b";
  if (s <= SPECTRUM[0][0]) return SPECTRUM[0][1];
  for (let i = 1; i < SPECTRUM.length; i++) {
    const [a, ca] = SPECTRUM[i - 1], [b, cb] = SPECTRUM[i];
    if (s <= b) {
      const t = (s - a) / (b - a);
      return "#" + [1, 3, 5].map(j => { const p = parseInt(ca.slice(j, j + 2), 16), q = parseInt(cb.slice(j, j + 2), 16);
        return Math.round(p + (q - p) * t).toString(16).padStart(2, "0"); }).join("");
    }
  }
  return "#000000";
}
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtLen = s => s == null ? "–" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const fmtNum = (v, d = 0) => v == null ? "–" : Number(v).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const pct = v => v == null ? "–" : (v * 100).toFixed(2) + "%";
const dot = s => `<span class="dot" data-stars="${s ?? ""}"></span>`;
const MODES = ["osu!", "taiko", "catch", "mania"];
const main = document.getElementById("main");
const state = {source: "dump", summary: null, selected: null, lastSearch: {}};

async function api(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();
  const r = await fetch(path + (qs ? "?" + qs : ""), {cache: "no-store"});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || r.statusText);
  return d;
}
function paint(root = main) {
  root.querySelectorAll("[data-stars]").forEach(el => { const v = el.dataset.stars; el.style.background = starColor(v === "" ? null : Number(v)); });
  root.querySelectorAll("i[data-icon]").forEach(el => { el.innerHTML = icon(el.dataset.icon); });
}
function page(title, sub, right = "") {
  return `<header class="page-head"><div><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ""}</div>${right}</header>`;
}
function sourceToggle() {
  const s = state.summary || {};
  return `<div class="seg" role="group" aria-label="Data source">
    <button data-src="dump" aria-pressed="${state.source === "dump"}">Dump <span class="faint">${fmtNum(s.dump_maps)}</span></button>
    <button data-src="local" aria-pressed="${state.source === "local"}">My osu! <span class="faint">${fmtNum(s.local_maps)}</span></button></div>`;
}
function bindToggle(rerender) {
  main.querySelectorAll("[data-src]").forEach(b => b.addEventListener("click", () => { state.source = b.dataset.src; state.selected = null; rerender(); }));
}
function mapCell(r) {
  return `<td class="map">${dot(r.stars)}<span class="t">${esc(r.artist)} - ${esc(r.title)}</span>
    <div class="s">${esc(r.version)}${r.creator ? " · " + esc(r.creator) : ""}</div></td>`;
}
function mapTable(rows, extraHead = "", extraCell = () => "", selectable = true) {
  if (!rows.length) return `<p class="empty">No maps match. Try a wider star range or clear a filter.</p>`;
  return `<table><thead><tr><th class="n">Stars</th><th>Map</th><th class="n">BPM</th><th class="n">Length</th>
    <th class="n hide-sm">AR</th><th class="n hide-sm">OD</th><th class="n hide-sm">CS</th>${extraHead}</tr></thead><tbody>` +
    rows.map((r, i) => `<tr ${selectable ? `tabindex="0" data-i="${i}"` : ""}>
      <td class="n num">${r.stars != null ? r.stars.toFixed(2) : "–"}</td>${mapCell(r)}
      <td class="n num">${fmtNum(r.bpm)}</td><td class="n num">${fmtLen(r.length)}</td>
      <td class="n num hide-sm">${fmtNum(r.ar, 1)}</td><td class="n num hide-sm">${fmtNum(r.od, 1)}</td><td class="n num hide-sm">${fmtNum(r.cs, 1)}</td>
      ${extraCell(r)}</tr>`).join("") + `</tbody></table>`;
}

// ---------------------------------------------------------------- charts (inline SVG)
function barChart(items, w = 720, h = 300) {
  if (!items.length) return `<p class="empty">No data yet</p>`;
  const pl = 36, pb = 28, pt = 12, max = Math.max(...items.map(i => i.v)) || 1, bw = (w - pl - 8) / items.length;
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Bar chart">`;
  for (const f of [0, .5, 1]) { const y = pt + (h - pt - pb) * (1 - f);
    s += `<line class="grid" x1="${pl}" x2="${w - 4}" y1="${y}" y2="${y}"/><text class="axis" x="${pl - 6}" y="${y + 4}" text-anchor="end">${Math.round(max * f)}</text>`; }
  items.forEach((it, i) => { const bh = (h - pt - pb) * it.v / max, x = pl + i * bw + bw * .15;
    s += `<rect x="${x}" y="${h - pb - bh}" width="${bw * .7}" height="${bh}" rx="2" fill="${it.c}"><title>${esc(it.l)}: ${it.v}</title></rect>`;
    s += `<text class="axis" x="${x + bw * .35}" y="${h - 10}" text-anchor="middle">${esc(it.l)}</text>`; });
  return s + `</svg>`;
}
function lineChart(points, fmt = v => v.toFixed(1), w = 720, h = 300) {
  if (!points.length) return `<p class="empty">No data yet</p>`;
  const pl = 48, pb = 28, pt = 12; let lo = Math.min(...points.map(p => p.v)), hi = Math.max(...points.map(p => p.v));
  if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * .15; lo -= pad; hi += pad;
  const xy = (i, v) => [pl + 16 + (w - pl - 48) * i / Math.max(1, points.length - 1), pt + (h - pt - pb) * (1 - (v - lo) / (hi - lo))];
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Line chart">`;
  for (const f of [0, .5, 1]) { const v = lo + (hi - lo) * f, y = pt + (h - pt - pb) * (1 - f);
    s += `<line class="grid" x1="${pl}" x2="${w - 4}" y1="${y}" y2="${y}"/><text class="axis" x="${pl - 6}" y="${y + 4}" text-anchor="end">${fmt(v)}</text>`; }
  const pts = points.map((p, i) => xy(i, p.v));
  s += `<polyline fill="none" stroke="#ff66aa" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="${pts.map(p => p.join(",")).join(" ")}"/>`;
  pts.forEach(([x, y], i) => { s += `<circle cx="${x}" cy="${y}" r="3.5" fill="#141415" stroke="#ff66aa" stroke-width="2"><title>${esc(points[i].l)}: ${fmt(points[i].v)}</title></circle>`;
    s += `<text class="axis" x="${x}" y="${h - 10}" text-anchor="middle">${esc(points[i].l)}</text>`; });
  return s + `</svg>`;
}

// ---------------------------------------------------------------- views
async function viewSearch() {
  const f = state.lastSearch;
  main.innerHTML = page("Search beatmaps", state.source === "dump" ? "From your imported data dump" : "From your osu! Songs folder and osu!.db", sourceToggle()) + `
  <form class="card enter" id="sf" autocomplete="off">
    <div class="filters">
      <label class="f">Title, artist, mapper<input name="q" value="${esc(f.q)}" placeholder="Search"></label>
      <label class="f">Mode<select name="mode"><option value="">Any</option>${MODES.map((m, i) => `<option value="${i}" ${f.mode == i ? "selected" : ""}>${m}</option>`).join("")}</select></label>
      <label class="f">Status<select name="status"><option value="">Any</option>${["ranked","approved","qualified","loved","pending","graveyard"].map(s => `<option ${f.status === s ? "selected" : ""}>${s}</option>`).join("")}</select></label>
      <label class="f">Stars from<input name="stars_min" type="number" step="0.1" value="${esc(f.stars_min)}"></label>
      <label class="f">Stars to<input name="stars_max" type="number" step="0.1" value="${esc(f.stars_max)}"></label>
      <label class="f">BPM from<input name="bpm_min" type="number" value="${esc(f.bpm_min)}"></label>
      <label class="f">BPM to<input name="bpm_max" type="number" value="${esc(f.bpm_max)}"></label>
    </div>
    <div class="filters more">
      <label class="f">Length from (s)<input name="length_min" type="number" value="${esc(f.length_min)}"></label>
      <label class="f">Length to (s)<input name="length_max" type="number" value="${esc(f.length_max)}"></label>
      <label class="f">AR from<input name="ar_min" type="number" step="0.1" value="${esc(f.ar_min)}"></label>
      <label class="f">AR to<input name="ar_max" type="number" step="0.1" value="${esc(f.ar_max)}"></label>
      <label class="f">OD from<input name="od_min" type="number" step="0.1" value="${esc(f.od_min)}"></label>
      <label class="f">CS to<input name="cs_max" type="number" step="0.1" value="${esc(f.cs_max)}"></label>
      <label class="f">Sort<select name="sort">${["stars","bpm","length","playcount","title","artist"].map(s => `<option ${f.sort === s ? "selected" : ""}>${s}</option>`).join("")}</select></label>
      <button class="btn primary" type="submit">${icon("search")}Search</button>
    </div>
  </form>
  <div class="split gap-top enter" id="split"><div class="card" id="results"><p class="empty">Searching</p></div><aside class="card detail" id="detail"></aside></div>`;
  bindToggle(viewSearch);
  const form = main.querySelector("#sf");
  form.addEventListener("submit", e => { e.preventDefault(); state.lastSearch = Object.fromEntries(new FormData(form)); runSearch(); });
  await runSearch();
}
async function runSearch() {
  const box = main.querySelector("#results");
  try {
    const d = await api("/api/search", {...state.lastSearch, source: state.source, limit: 100, desc: state.lastSearch.sort === "playcount" ? 1 : ""});
    const rows = d.results;
    box.innerHTML = `<div class="toolbar"><h2 class="flush">Results <span class="meta">${rows.length} maps · pp at 98%, approximate</span></h2>
      <a class="btn" href="/export/search.csv?${new URLSearchParams({...state.lastSearch, source: state.source})}">${icon("download")}CSV</a></div>` +
      mapTable(rows, `<th class="n">pp</th>`, r => `<td class="n num">${r.pp_estimate != null ? fmtNum(r.pp_estimate) : "–"}</td>`);
    box.querySelectorAll("tr[data-i]").forEach(tr => {
      const open = () => { box.querySelectorAll("tr.sel").forEach(x => x.classList.remove("sel")); tr.classList.add("sel"); showDetail(rows[+tr.dataset.i]); };
      tr.addEventListener("click", open); tr.addEventListener("keydown", e => { if (e.key === "Enter") open(); });
    });
    paint(box);
    if (rows.length) { box.querySelector("tr[data-i]").classList.add("sel"); showDetail(rows[0]); } else main.querySelector("#detail").innerHTML = "";
  } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
}
async function showDetail(m) {
  const el = main.querySelector("#detail");
  const key = m.beatmap_id || m.md5;
  el.innerHTML = `<h3>${dot(m.stars)}${esc(m.title)}</h3><p class="by">${esc(m.artist)} · ${esc(m.version)} · mapped by ${esc(m.creator)}</p>
    <div class="kv">
      <div><span class="k">Stars</span><span class="v">${m.stars != null ? m.stars.toFixed(2) : "–"}</span></div>
      <div><span class="k">BPM</span><span class="v">${fmtNum(m.bpm)}</span></div>
      <div><span class="k">Length</span><span class="v">${fmtLen(m.length)}</span></div>
      <div><span class="k">AR / OD</span><span class="v">${fmtNum(m.ar, 1)} / ${fmtNum(m.od, 1)}</span></div>
      <div><span class="k">CS / HP</span><span class="v">${fmtNum(m.cs, 1)} / ${fmtNum(m.hp, 1)}</span></div>
      <div><span class="k">Max combo</span><span class="v">${fmtNum(m.max_combo)}</span></div>
    </div>
    <h2>pp estimate</h2>
    <div class="calc"><label class="f">Accuracy %<input id="c-acc" type="number" step="0.1" value="98"></label>
      <label class="f">Misses<input id="c-miss" type="number" min="0" value="0"></label>
      <label class="f">Combo<input id="c-combo" type="number" min="0" placeholder="max"></label></div>
    <div class="pp-figure" id="c-pp">–</div><div class="pp-parts" id="c-parts"></div>
    <button class="btn" id="c-like" type="button">${icon("compass")}Find similar maps</button>
    <p class="note calc-note">${esc((state.summary || {}).pp_formula || "")}</p>`;
  paint(el);
  const calc = async () => {
    try {
      const d = await api("/api/pp", {source: state.source, beatmap: key, acc: el.querySelector("#c-acc").value,
        misses: el.querySelector("#c-miss").value, combo: el.querySelector("#c-combo").value});
      const e = d.estimate;
      el.querySelector("#c-pp").textContent = e ? `${fmtNum(e.pp)} pp` : "osu!standard only";
      el.querySelector("#c-parts").textContent = e ? `aim ${fmtNum(e.aim)} · speed ${fmtNum(e.speed)} · accuracy ${fmtNum(e.accuracy)}` : "";
    } catch (err) { el.querySelector("#c-pp").textContent = "–"; }
  };
  el.querySelectorAll("input").forEach(i => i.addEventListener("input", calc));
  el.querySelector("#c-like").addEventListener("click", () => { state.recommend = {kind: "like", like: key}; location.hash = "#recommend"; });
  calc();
}

async function viewRecommend() {
  const r = state.recommend || {kind: "stars", stars: 4.5};
  main.innerHTML = page("Recommend", "Suggestions from the maps you have locally or in the dump", sourceToggle()) + `
  <form class="card enter" id="rf"><div class="filters">
    <label class="f">Suggest by<select name="kind">
      <option value="stars" ${r.kind === "stars" ? "selected" : ""}>Star rating</option>
      <option value="pp" ${r.kind === "pp" ? "selected" : ""}>pp target</option>
      <option value="like" ${r.kind === "like" ? "selected" : ""}>Similar to a map</option>
      <option value="user" ${r.kind === "user" ? "selected" : ""}>Dump player</option></select></label>
    <label class="f">Stars<input name="stars" type="number" step="0.1" value="${esc(r.stars ?? 4.5)}"></label>
    <label class="f">pp<input name="pp" type="number" value="${esc(r.pp ?? 150)}"></label>
    <label class="f">Accuracy %<input name="acc" type="number" step="0.1" value="${esc(r.acc ?? 98)}"></label>
    <label class="f">Map id or md5<input name="like" value="${esc(r.like ?? "")}"></label>
    <label class="f">Player id<input name="user" type="number" value="${esc(r.user ?? "")}"></label>
    <button class="btn primary" type="submit">${icon("compass")}Suggest</button></div></form>
  <div class="card enter" id="rec"><p class="empty">Working</p></div>`;
  bindToggle(viewRecommend);
  const form = main.querySelector("#rf");
  const run = async () => {
    const v = Object.fromEntries(new FormData(form)); state.recommend = v;
    const p = {source: state.source, acc: v.acc / 100, limit: 25};
    if (v.kind === "stars") p.stars = v.stars; else if (v.kind === "pp") p.pp = v.pp; else if (v.kind === "like") p.like = v.like; else p.user = v.user;
    const box = main.querySelector("#rec");
    try {
      const d = await api("/api/recommend", p);
      const head = {stars: `Popular maps near ${v.stars} stars`, pp: `Maps worth about ${v.pp} pp at ${v.acc}%`,
        similar: "Closest by stars, BPM, length, AR, OD and CS", user: `Target about ${fmtNum(d.target_pp)} pp (${esc(d.basis || "")}), maps they have not played`}[d.kind];
      const extra = d.kind === "similar" ? [`<th class="n">Distance</th>`, m => `<td class="n num">${m.distance.toFixed(2)}</td>`]
        : d.kind === "stars" ? [`<th class="n">Plays</th>`, m => `<td class="n num">${fmtNum(m.playcount)}</td>`]
        : [`<th class="n">pp</th>`, m => `<td class="n num">${fmtNum(m.pp_estimate)}</td>`];
      box.innerHTML = `<h2>${head}<span class="meta">${d.maps.length} maps</span></h2>` + mapTable(d.maps, extra[0], extra[1], false);
      paint(box);
    } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
  form.addEventListener("submit", e => { e.preventDefault(); run(); });
  run();
}

async function viewStats() {
  main.innerHTML = page("Stats", state.source === "dump" ? "Your imported dump at a glance" : "Maps in your osu! folder", sourceToggle()) + `<div id="sv"><p class="empty">Counting</p></div>`;
  bindToggle(viewStats);
  const d = await api("/api/stats", {source: state.source});
  const ranked = (d.by_status.ranked || 0) + (d.by_status.approved || 0);
  let html = `<div class="stats enter">
    <div class="card stat"><div class="label">Beatmaps</div><div class="value">${fmtNum(d.maps)}</div><div class="sub">${fmtNum(ranked)} ranked or approved</div></div>
    <div class="card stat"><div class="label">Average stars</div><div class="value">${dot(d.avg_stars)}${fmtNum(d.avg_stars, 2)}</div><div class="sub">across all modes</div></div>
    <div class="card stat"><div class="label">Average BPM</div><div class="value">${fmtNum(d.avg_bpm)}</div><div class="sub">range ${fmtNum(d.bpm_range[0])} to ${fmtNum(d.bpm_range[1])}</div></div>
    <div class="card stat"><div class="label">${d.source === "dump" ? "Scores" : "Average length"}</div><div class="value">${d.source === "dump" ? fmtNum(d.scores) : fmtLen(d.avg_length)}</div><div class="sub">${d.source === "dump" ? fmtNum(d.users) + " players" : "per map"}</div></div></div>`;
  const bars = d.star_histogram.map(b => ({l: b.stars.toFixed(1), v: b.count, c: starColor(b.stars + .25)}));
  const maxM = Math.max(1, ...d.top_mappers.map(m => m.maps));
  html += `<div class="row2 enter"><div class="card chart-wrap"><h2>Maps by star rating<span class="meta">half-star steps</span></h2>${barChart(bars)}</div>
    <div class="card"><h2>Most maps by mapper</h2><ol class="list">${d.top_mappers.map(m => `<li><div class="grow"><div>${esc(m.creator)}</div><div class="bar"><span data-w="${m.maps / maxM}"></span></div></div><span class="r">${m.maps}</span></li>`).join("") || `<li class="faint">No mappers yet</li>`}</ol></div></div>`;
  if (d.top_users && d.top_users.length) {
    html += `<div class="card enter"><h2>Top players in the dump</h2><table><thead><tr><th>Player</th><th>Country</th><th class="n">pp</th><th class="n">Accuracy</th><th class="n">Plays</th></tr></thead><tbody>` +
      d.top_users.map(u => `<tr><td>${esc(u.username || u.user_id)} <span class="faint">#${esc(u.user_id)}</span></td><td>${esc(u.country)}</td><td class="n num">${fmtNum(u.pp)}</td><td class="n num">${fmtNum(u.accuracy, 2)}%</td><td class="n num">${fmtNum(u.playcount)}</td></tr>`).join("") + `</tbody></table></div>`;
  }
  const sv = main.querySelector("#sv"); sv.innerHTML = html;
  sv.querySelectorAll("[data-w]").forEach(s => { s.style.width = (s.dataset.w * 100) + "%"; });
  paint(sv);
}

async function viewPlays() {
  const s = await api("/api/local/stats");
  if (!s.plays) { main.innerHTML = page("My plays", "") + emptyLocal(); return; }
  const h = await api("/api/local/history", {limit: 50});
  const top = s.top_plays[0];
  const order = ["SSH", "SS", "SH", "S", "A", "B", "C", "D"];
  const grades = Object.entries(s.grades).sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  const gmax = Math.max(1, ...grades.map(g => g[1]));
  const trend = s.accuracy_trend.map(t => ({l: t.week.slice(5), v: t.accuracy * 100}));
  const last = s.accuracy_trend.at(-1), prev = s.accuracy_trend.at(-2);
  const delta = last && prev ? (last.accuracy - prev.accuracy) * 100 : null;
  main.innerHTML = page("My plays", `${s.player_name ? s.player_name + " · " : ""}from your local scores.db`) + `
  <div class="stats enter">
    <div class="card stat"><div class="label">Plays</div><div class="value">${fmtNum(s.plays)}</div><div class="sub">on ${s.unique_maps} maps</div></div>
    <div class="card stat"><div class="label">Average accuracy</div><div class="value">${pct(s.avg_accuracy)}</div><div class="sub">${delta == null ? "all modes" : `${delta >= 0 ? "+" : ""}${delta.toFixed(2)} points vs previous week`}</div></div>
    <div class="card stat"><div class="label">Best estimated pp</div><div class="value">${top ? fmtNum(top.pp_estimate) : "–"}</div><div class="sub">${top ? esc(top.title + " [" + top.version + "]") : "osu!standard only"}</div></div>
    <div class="card stat"><div class="label">Last play</div><div class="value">${esc((s.last_play || "–").slice(0, 10))}</div><div class="sub">first ${esc((s.first_play || "").slice(0, 10))}</div></div></div>
  <div class="row2 enter"><div class="card chart-wrap"><h2>Weekly accuracy<span class="meta">average per week</span></h2>${lineChart(trend, v => v.toFixed(1) + "%")}</div>
    <div class="card"><h2>Grades</h2><ol class="list">${grades.map(([g, n]) => `<li><div class="grow"><div>${esc(g)}</div><div class="bar"><span data-w="${n / gmax}"></span></div></div><span class="r">${n}</span></li>`).join("")}</ol></div></div>
  <div class="card enter"><h2>Recent plays<span class="meta">pp is an estimate</span></h2><table><thead><tr><th>Date</th><th>Map</th><th class="n">Grade</th><th class="n">Accuracy</th><th class="n">Combo</th><th class="n">Miss</th><th>Mods</th><th class="n">pp</th></tr></thead><tbody>` +
    h.results.map(r => `<tr><td class="num faint">${esc((r.played_at || "").slice(0, 10))}</td>${mapCell(r)}<td class="n">${esc(r.grade)}</td><td class="n num">${pct(r.accuracy)}</td>
      <td class="n num">${r.max_combo}x</td><td class="n num">${r.miss}</td><td class="num">${esc(r.mods_str)}</td><td class="n num">${r.pp_estimate != null ? fmtNum(r.pp_estimate) : "–"}</td></tr>`).join("") + `</tbody></table></div>`;
  main.querySelectorAll("[data-w]").forEach(x => { x.style.width = (x.dataset.w * 100) + "%"; });
  paint();
}
function emptyLocal() {
  return `<div class="card enter"><h2>No local osu! data yet</h2><p class="muted">Point the toolkit at your osu! stable folder, then reload this page.</p>
    <div class="code">osutk scan "C:\\Users\\you\\AppData\\Local\\osu!"</div></div>`;
}

async function viewPractice() {
  const p = await api("/api/local/practice");
  if (!p.accuracy_trend.length) { main.innerHTML = page("Practice", "") + emptyLocal(); return; }
  const item = r => `<li>${dot(r.stars)}<div class="grow"><div>${esc(r.title || r.beatmap_md5)} <span class="faint">[${esc(r.version || "?")}]</span></div><div class="faint">${esc(r.artist || "")}</div></div><span class="r">${esc(r.why)}</span></li>`;
  const ch = p.accuracy_change_vs_previous_week;
  main.innerHTML = page("Practice", ch == null ? "Built from your local scores" : `Accuracy ${ch >= 0 ? "up" : "down"} ${Math.abs(ch).toFixed(2)} points vs previous week`) + `
  <div class="row2 enter"><div class="card"><h2>Worth a retry<span class="meta">close to a full combo</span></h2><ol class="list">${p.retry.map(item).join("") || `<li class="faint">Nothing close right now</li>`}</ol></div>
    <div class="card"><h2>Weakest maps<span class="meta">lowest best accuracy, 2+ plays</span></h2><ol class="list">${p.weakest.map(item).join("") || `<li class="faint">Play a map twice to see it here</li>`}</ol></div></div>
  <div class="card enter"><h2>Weekly accuracy</h2>${lineChart(p.accuracy_trend.map(t => ({l: t.week.slice(5), v: t.accuracy * 100})), v => v.toFixed(1) + "%")}</div>`;
  paint();
}

function viewOverlay() {
  const url = `${location.origin}/overlay`;
  main.innerHTML = page("Stream overlay", "Your last play and session, read from local files") + `
  <div class="row2 enter"><div class="card"><h2>Preview</h2><iframe class="overlay-frame" src="/overlay" title="Overlay preview"></iframe></div>
  <div class="card"><h2>Add to OBS</h2><ol class="list">
    <li><span>1. Add a Browser source</span></li><li><span>2. Paste the address</span></li><li><span>3. Size 420 × 140</span></li></ol>
    <div class="code gap-top-sm">${esc(url)}</div>
    <p class="note gap-top-sm">Updates every 3 seconds from your scores.db while <span class="kbd">osutk serve</span> runs. osu! stable saves a score when a play ends.</p></div></div>`;
}

async function viewExport() {
  const c = await api("/api/local/collections");
  main.innerHTML = page("Export", "Everything is written from local data, nothing is uploaded") + `
  <div class="export-grid enter">
    <div class="card"><h2>HTML report</h2><p>One self-contained page with your plays, practice lists and dump stats. Opens offline.</p>
      <a class="btn primary" href="/export/report.html" target="_blank" rel="noopener">${icon("file")}Open report</a></div>
    <div class="card"><h2>Playlist</h2><p>An M3U playlist of the audio files in one of your collections.</p>
      <div class="toolbar"><select id="pl">${c.collections.map(x => `<option>${esc(x.name)}</option>`).join("") || "<option value=''>No collections</option>"}</select>
      <a class="btn" id="pl-go" href="#">${icon("download")}playlist.m3u</a></div></div>
    <div class="card"><h2>Collection for osu!</h2><p>A collection.db built from your last search. Close osu! and keep a backup before you replace yours.</p>
      <a class="btn" id="col-go" href="#">${icon("download")}collection.db</a></div>
    <div class="card"><h2>Spreadsheet</h2><p>Your last search as CSV or JSON.</p>
      <div class="toolbar"><a class="btn" id="csv-go" href="#">${icon("download")}CSV</a><a class="btn" id="json-go" href="#">${icon("download")}JSON</a><span></span></div></div></div>`;
  const q = () => new URLSearchParams({...state.lastSearch, source: state.source});
  const pl = main.querySelector("#pl");
  const upd = () => {
    main.querySelector("#pl-go").href = "/export/playlist.m3u?" + new URLSearchParams({collection: pl.value});
    main.querySelector("#col-go").href = "/export/collection.db?" + q() + "&name=" + encodeURIComponent("osutk " + (state.lastSearch.q || "search"));
    main.querySelector("#csv-go").href = "/export/search.csv?" + q();
    main.querySelector("#json-go").href = "/export/search.json?" + q();
  };
  pl.addEventListener("change", upd); upd(); paint();
}

const VIEWS = {search: viewSearch, recommend: viewRecommend, stats: viewStats, plays: viewPlays, practice: viewPractice, overlay: viewOverlay, export: viewExport};
async function route() {
  const v = (location.hash || "#search").slice(1);
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.dataset.view === v));
  try { await (VIEWS[v] || viewSearch)(); } catch (e) { main.innerHTML = page("Something went wrong", "") + `<p class="err">${esc(e.message)}</p>`; }
}
async function boot() {
  paint(document);
  try {
    state.summary = await api("/api/summary");
    const s = state.summary;
    if (!s.dump_maps && s.local_maps) state.source = "local";
    document.getElementById("data-status").innerHTML =
      `<div><b>${fmtNum(s.dump_maps)}</b> dump maps</div><div><b>${fmtNum(s.local_maps)}</b> local maps</div><div><b>${fmtNum(s.local_scores)}</b> local scores</div><div>offline, 127.0.0.1</div>`;
  } catch (e) { document.getElementById("data-status").textContent = "Server not reachable"; }
  window.addEventListener("hashchange", route);
  route();
}
boot();
