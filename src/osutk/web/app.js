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
  gauge: '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  play: '<circle cx="12" cy="12" r="10"/><path d="m10 8 6 4-6 4z"/>',
  split: '<path d="M16 3h5v5"/><path d="M8 3H3v5"/><path d="M12 22v-8.3a4 4 0 0 0-1.172-2.872L3 3"/><path d="m15 9 6-6"/>',
  trend: '<path d="M22 7 13.5 15.5 8.5 10.5 2 17"/><path d="M16 7h6v6"/>',
  flag: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>',
  crosshair: '<circle cx="12" cy="12" r="10"/><path d="M22 12h-4"/><path d="M6 12H2"/><path d="M12 6V2"/><path d="M12 22v-4"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><path d="M8.12 8.12 12 12"/><path d="M20 4 8.12 15.88"/><circle cx="6" cy="18" r="3"/><path d="M14.8 14.8 20 20"/>',
  layers: '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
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
  root.querySelectorAll("[data-w]").forEach(el => { el.style.width = Math.max(0, Math.min(100, Number(el.dataset.w))) + "%"; });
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
    box.innerHTML = `<div class="toolbar"><h2 class="flush">Results <span class="meta">${rows.length} maps · pp at 98%${rows.some(r => (r.pp_engine || "").startsWith("fallback")) ? " · ~ = rough fallback, no .osu file" : ""}</span></h2>
      <a class="btn" href="/export/search.csv?${new URLSearchParams({...state.lastSearch, source: state.source})}">${icon("download")}CSV</a></div>` +
      mapTable(rows, `<th class="n">pp</th>`, r => `<td class="n num">${r.pp_estimate != null ? ((r.pp_engine || "").startsWith("fallback") ? "~" : "") + fmtNum(r.pp_estimate) : "–"}</td>`);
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
    <h2>pp</h2><div id="calc-slot"></div>
    <button class="btn gap-top" id="c-like" type="button">${icon("compass")}Find similar maps</button>`;
  paint(el);
  calcUI(el.querySelector("#calc-slot"), m, {compact: true});
  el.querySelector("#c-like").addEventListener("click", () => { state.recommend = {kind: "like", like: key}; location.hash = "#recommend"; });
}

// ---------------------------------------------------------------- pp calculator (rosu-pp on the server)
const MOD_CHIPS = ["HD", "HR", "DT", "NC", "EZ", "HT", "FL"];
const CLASH = {HR: ["EZ"], EZ: ["HR"], DT: ["HT", "NC"], NC: ["HT", "DT"], HT: ["DT", "NC"]};
const COUNT_FIELDS = {
  0: [["n300", "300"], ["n100", "100"], ["n50", "50"], ["misses", "Miss"]],
  1: [["n300", "Great"], ["n100", "Good"], ["misses", "Miss"]],
  2: [["n300", "Fruits"], ["n100", "Drops"], ["n50", "Droplets"], ["n_katu", "Missed droplets"], ["misses", "Miss"]],
  3: [["n_geki", "MAX"], ["n300", "300"], ["n_katu", "200"], ["n100", "100"], ["n50", "50"], ["misses", "Miss"]],
};
function calcUI(el, m, {compact = false} = {}) {
  const key = m.beatmap_id || m.md5;
  const st = {mods: new Set(), input: "acc", mode: ""};
  const mapMode = m.mode || 0;
  const field = (id, label, extra = "") => `<label class="f">${label}<input id="${id}" type="number" ${extra}></label>`;
  el.innerHTML = `
    <div class="chips" role="group" aria-label="Mods">${MOD_CHIPS.map(x => `<button type="button" class="chip" data-mod="${x}" aria-pressed="false">${x}</button>`).join("")}</div>
    <div class="calc">
      <label class="f">Speed<input id="c-rate" type="number" step="0.05" min="0.5" max="2" placeholder="from mods"></label>
      ${mapMode === 0 ? `<label class="f">Play as<select id="c-mode"><option value="">osu!</option><option value="taiko">taiko</option><option value="catch">catch</option><option value="mania">mania</option></select></label>` : `<label class="f">Mode<input value="${MODES[mapMode]}" disabled></label>`}
      <label class="f">Combo<input id="c-combo" type="number" min="0" placeholder="max"></label>
    </div>
    <div class="seg seg-sm" role="group" aria-label="Input"><button type="button" data-in="acc" aria-pressed="true">Accuracy</button><button type="button" data-in="counts" aria-pressed="false">Hit counts</button></div>
    <div class="calc gap-top-sm" id="c-acc-box">${field("c-acc", "Accuracy %", 'step="0.01" value="98"')}${field("c-miss", "Misses", 'min="0" value="0"')}</div>
    <div class="calc gap-top-sm" id="c-cnt-box" hidden></div>
    <div class="pp-out">
      <div><div class="pp-figure" id="c-pp">–</div><div class="pp-parts" id="c-parts"></div></div>
      <div class="pp-stars" id="c-stars"></div>
    </div>
    <div class="kv kv-tight" id="c-set"></div>
    <p class="note" id="c-engine"></p>`;
  const $ = s => el.querySelector(s);
  const counts = () => {
    const mode = st.mode ? {taiko: 1, catch: 2, mania: 3}[st.mode] : mapMode;
    $("#c-cnt-box").innerHTML = COUNT_FIELDS[mode].map(([k, l]) => field("c-" + k, l, 'min="0"')).join("");
    $("#c-cnt-box").querySelectorAll("input").forEach(i => i.addEventListener("input", calc));
  };
  let seq = 0;
  const calc = async () => {
    const p = {source: state.source, beatmap: key, mods: [...st.mods].join("") || "NM", clock_rate: $("#c-rate").value, combo: $("#c-combo").value, mode: st.mode};
    if (st.input === "acc") { p.acc = $("#c-acc").value; p.misses = $("#c-miss").value; }
    else $("#c-cnt-box").querySelectorAll("input").forEach(i => { p[i.id.slice(2)] = i.value; });
    const my = ++seq;
    try {
      const d = await api("/api/pp", p);
      if (my !== seq) return;
      const e = d.estimate;
      if (!e) { $("#c-pp").textContent = "–"; $("#c-parts").textContent = "No .osu file and not osu!standard, so no pp."; $("#c-engine").textContent = ""; $("#c-stars").innerHTML = ""; $("#c-set").innerHTML = ""; return; }
      $("#c-pp").textContent = `${fmtNum(e.pp, compact ? 0 : 1)} pp`;
      $("#c-parts").textContent = [["aim", e.pp_aim ?? e.aim], ["speed", e.pp_speed ?? e.speed], ["accuracy", e.pp_accuracy ?? e.accuracy], ["flashlight", e.pp_flashlight], ["strain", e.pp_difficulty]]
        .filter(([, v]) => v != null && v > 0.05).map(([k, v]) => `${k} ${fmtNum(v)}`).join(" · ");
      $("#c-stars").innerHTML = e.stars != null ? `${dot(e.stars)}<b>${e.stars.toFixed(2)}</b><span>stars${e.mods ? " with mods" : ""}</span>` : "";
      $("#c-set").innerHTML = e.ar != null ? [["AR", e.ar], ["OD", e.od], ["CS", e.cs], ["HP", e.hp], ["BPM", e.bpm], ["Max combo", e.max_combo]]
        .map(([k, v]) => `<div><span class="k">${k}</span><span class="v">${v == null ? "–" : (Number.isInteger(v) ? v : Number(v).toFixed(k === "BPM" ? 0 : 2))}</span></div>`).join("") : "";
      $("#c-engine").innerHTML = e.approximate
        ? `<span class="tag warn">Fallback</span> ${esc(e.reason || "")}. Rough osu!standard formula, expect ±15–30%.`
        : `<span class="tag">Exact</span> ${esc(e.engine)}, stable scoring`;
      paint(el);
    } catch (err) { if (my === seq) { $("#c-pp").textContent = "–"; $("#c-parts").textContent = err.message; } }
  };
  el.querySelectorAll("[data-mod]").forEach(b => b.addEventListener("click", () => {
    const x = b.dataset.mod;
    if (st.mods.has(x)) st.mods.delete(x); else { st.mods.add(x); (CLASH[x] || []).forEach(c => st.mods.delete(c)); }
    el.querySelectorAll("[data-mod]").forEach(c => c.setAttribute("aria-pressed", st.mods.has(c.dataset.mod)));
    calc();
  }));
  el.querySelectorAll("[data-in]").forEach(b => b.addEventListener("click", () => {
    st.input = b.dataset.in;
    el.querySelectorAll("[data-in]").forEach(c => c.setAttribute("aria-pressed", c === b));
    $("#c-acc-box").hidden = st.input !== "acc"; $("#c-cnt-box").hidden = st.input === "acc";
    calc();
  }));
  const modeSel = $("#c-mode");
  if (modeSel) modeSel.addEventListener("change", () => { st.mode = modeSel.value; counts(); calc(); });
  ["#c-rate", "#c-combo", "#c-acc", "#c-miss"].forEach(s => $(s).addEventListener("input", calc));
  counts(); paint(el); calc();
  return {setMods(list) { list.forEach(x => st.mods.add(x)); el.querySelectorAll("[data-mod]").forEach(c => c.setAttribute("aria-pressed", st.mods.has(c.dataset.mod))); calc(); }};
}

async function viewPP() {
  main.innerHTML = page("pp calculator", "Star rating and pp in every mode, with mods, from the map file itself", sourceToggle()) + `
  <div class="split split-calc enter">
    <div class="card"><div class="toolbar"><input id="pp-q" class="grow" placeholder="Find a map by title, artist or mapper" value="${esc(state.ppQuery || "")}"></div><div id="pp-list"></div></div>
    <section class="card detail" id="pp-calc"><p class="empty">Pick a map</p></section>
  </div>`;
  bindToggle(viewPP);
  const list = main.querySelector("#pp-list"), q = main.querySelector("#pp-q");
  const pick = m => {
    const el = main.querySelector("#pp-calc");
    el.innerHTML = `<h3>${dot(m.stars)}${esc(m.title)}</h3><p class="by">${esc(m.artist)} · ${esc(m.version)} · ${MODES[m.mode || 0]}${m.creator ? " · mapped by " + esc(m.creator) : ""}</p><div id="pp-slot"></div>`;
    paint(el);
    state.ppCalc = calcUI(el.querySelector("#pp-slot"), m);
    if (state.ppMods && state.ppMods.length && (m.md5 === state.ppPick || String(m.beatmap_id) === String(state.ppPick))) { state.ppCalc.setMods(state.ppMods); state.ppMods = []; }
  };
  const load = async () => {
    state.ppQuery = q.value;
    const d = await api("/api/search", {q: q.value, source: state.source, limit: 40, sort: "stars", desc: 1});
    if (!d.results.length) { list.innerHTML = `<p class="empty">No maps match.</p>`; return; }
    list.innerHTML = `<ol class="list pick">${d.results.map((r, i) => `<li tabindex="0" data-i="${i}"><div class="grow">${dot(r.stars)}<span>${esc(r.title)}</span> <span class="faint">[${esc(r.version)}]</span><div class="s faint">${esc(r.artist)} · ${MODES[r.mode || 0]}</div></div><span class="r">${r.stars != null ? r.stars.toFixed(2) + "★" : ""}</span></li>`).join("")}</ol>`;
    list.querySelectorAll("li[data-i]").forEach(li => {
      const go = () => { list.querySelectorAll("li.sel").forEach(x => x.classList.remove("sel")); li.classList.add("sel"); pick(d.results[+li.dataset.i]); };
      li.addEventListener("click", go); li.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
    });
    paint(list);
    const isPick = r => state.ppPick != null && (r.md5 === state.ppPick || String(r.beatmap_id) === String(state.ppPick));
    const want = d.results.findIndex(isPick);
    list.querySelectorAll("li[data-i]")[Math.max(0, want)].click();
  };
  let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 180); });
  await load();
}

// ---------------------------------------------------------------- replays
const JUDGE = {"MAX": "#ededed", "300": "#a1a1a6", "200": "#4fffd5", "100": "#4fc0ff", "50": "#f6f05c"};
const msFmt = v => v == null ? "–" : `${v > 0 ? "+" : ""}${Number(v).toFixed(1)} ms`;
const tFmt = ms => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}.${String(Math.floor(ms % 1000 / 100))}`;

async function viewReplays() {
  const d = await api("/api/replays");
  if (!d.replays.length) { main.innerHTML = page("Replays", "") + `<div class="card enter"><h2>No replays found</h2><p class="muted">Save a replay in osu! (F2 on the results screen) and scan again. The toolkit reads osu!/Replays and osu!/Data/r.</p><div class="code">osutk scan "C:\\Users\\you\\AppData\\Local\\osu!"</div></div>`; return; }
  main.innerHTML = page("Replays", `${d.replays.length} replays from your osu! folder. Pick one to see hit errors, misses and cursor.`) + `
  <div class="card enter"><table><thead><tr><th>Date</th><th>Map</th><th>Player</th><th>Mode</th><th>Mods</th><th class="n">Accuracy</th><th class="n">Miss</th><th class="n">Combo</th><th></th></tr></thead><tbody>` +
  d.replays.map(r => `<tr tabindex="0" data-id="${r.id}"><td class="num faint">${esc((r.played_at || "").slice(0, 10))}</td>${mapCell(r)}<td>${esc(r.player)}</td><td class="muted">${MODES[r.mode]}</td><td class="num">${esc(r.mods_str)}</td><td class="n num">${pct(r.accuracy)}</td><td class="n num">${r.miss}</td><td class="n num">${r.max_combo}x</td><td class="n">${r.map_path ? "" : `<span class="faint">map missing</span>`}</td></tr>`).join("") + `</tbody></table></div>`;
  main.querySelectorAll("tr[data-id]").forEach(tr => {
    const go = () => { location.hash = "#replay/" + tr.dataset.id; };
    tr.addEventListener("click", go); tr.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  });
  paint();
}

function errorStrip(res, w = 1200, h = 240) {
  const win = res.windows || {}, lim = Math.max(...Object.values(win), 20);
  const t0 = 0, t1 = Math.max(res.duration_ms, ...(res.objects || []).map(o => o.end || o.t)) + 200;
  const pl = 52, pr = 12, pt = 10, pb = 26, ih = h - pt - pb;
  const X = t => pl + (w - pl - pr) * (t - t0) / (t1 - t0), Y = e => pt + ih / 2 - (ih / 2) * Math.max(-1, Math.min(1, e / lim));
  let s = `<svg class="chart strip" viewBox="0 0 ${w} ${h}" role="img" aria-label="Hit error over time">`;
  const bands = Object.entries(win).sort((a, b) => b[1] - a[1]);
  bands.forEach(([k, v], i) => { s += `<rect x="${pl}" y="${Y(v)}" width="${w - pl - pr}" height="${Y(-v) - Y(v)}" fill="rgba(237,237,237,${0.025 + i * 0.012})"/>`; });
  for (const v of [lim, 0, -lim]) s += `<text class="axis" x="${pl - 8}" y="${Y(v) + 4}" text-anchor="end">${v > 0 ? "+" : ""}${Math.round(v)}</text>`;
  s += `<line class="grid" x1="${pl}" x2="${w - pr}" y1="${Y(0)}" y2="${Y(0)}"/>`;
  s += `<text class="axis" x="${pl}" y="${h - 6}">early ↑  late ↓ · ms</text>`;
  for (let t = 0; t < t1; t += 5000) s += `<text class="axis" x="${X(t)}" y="${h - 6}" text-anchor="middle">${t ? Math.round(t / 1000) + "s" : ""}</text>`;
  (res.misses || []).forEach(m => { s += `<line x1="${X(m.time)}" x2="${X(m.time)}" y1="${pt}" y2="${pt + ih}" stroke="#ff66aa" stroke-width="1.5" stroke-dasharray="3 3"/><text x="${X(m.time) + 4}" y="${pt + 11}" class="miss-label">${m.type}</text>`; });
  (res.hits || []).forEach(hh => { s += `<circle cx="${X(hh.time)}" cy="${Y(-hh.error)}" r="3" fill="${JUDGE[hh.judgement] || "#a1a1a6"}"><title>${tFmt(hh.time)} · ${msFmt(hh.error)} · ${hh.judgement}</title></circle>`; });
  s += `<line id="scrub-line" x1="${pl}" x2="${pl}" y1="${pt}" y2="${pt + ih}" stroke="#ededed" stroke-width="1"/>`;
  return {svg: s + `</svg>`, X, t0, t1, pl, pr, w};
}

function histSVG(series, w = 560, h = 200) {
  // series: [{from,to,a,b?}] mirrored when b present
  const two = series.some(b => b.b != null);
  const max = Math.max(1, ...series.map(b => Math.max(b.a ?? b.count, b.b ?? 0)));
  const pl = 8, bw = (w - 2 * pl) / series.length, mid = two ? h / 2 : h - 24;
  const sc = two ? (h / 2 - 18) / max : (h - 36) / max;
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Hit error histogram">`;
  series.forEach((b, i) => {
    const a = b.a ?? b.count, x = pl + i * bw + 1;
    s += `<rect x="${x}" y="${mid - a * sc}" width="${Math.max(1, bw - 2)}" height="${a * sc}" rx="1" fill="#ff66aa"><title>${b.from} to ${b.to} ms: ${a}</title></rect>`;
    if (two) s += `<rect x="${x}" y="${mid}" width="${Math.max(1, bw - 2)}" height="${(b.b || 0) * sc}" rx="1" fill="#85858b"><title>${b.from} to ${b.to} ms: ${b.b}</title></rect>`;
  });
  const zi = series.findIndex(b => b.from >= 0);
  if (zi >= 0) s += `<line x1="${pl + zi * bw}" x2="${pl + zi * bw}" y1="6" y2="${two ? h - 6 : h - 22}" stroke="rgba(237,237,237,.35)" stroke-dasharray="2 3"/>`;
  s += `<line class="grid" x1="${pl}" x2="${w - pl}" y1="${mid}" y2="${mid}"/>`;
  if (!two) s += `<text class="axis" x="${pl}" y="${h - 6}">${series[0].from} ms</text><text class="axis" x="${w / 2}" y="${h - 6}" text-anchor="middle">0</text><text class="axis" x="${w - pl}" y="${h - 6}" text-anchor="end">+${series.at(-1).to} ms</text>`;
  return s + `</svg>`;
}

async function viewReplay(id) {
  main.innerHTML = page("Replay", "Reading replay") ;
  const [res, list] = await Promise.all([api("/api/replay/analyze", {id}), api("/api/replays")]);
  const r = res.replay, s = res.summary || {}, c = res.counts || {};
  const peers = list.replays.filter(x => x.beatmap_md5 === res.beatmap_md5 && String(x.id) !== String(id));
  const std = res.mode === 0;
  const judge = ["MAX", "300", "200", "100", "50", "miss"].filter(k => k in c).map(k => [k, c[k]]).map(([k, v]) => `<span class="jc"><i class="sw" data-c="${k === "miss" ? "#ff66aa" : (JUDGE[k] || "#a1a1a6")}"></i>${k} <b>${v}</b></span>`).join("");
  main.innerHTML = page(`${r.title} [${r.version}]`, `${r.player} · ${MODES[res.mode]} · ${r.mods_str} · ${pct(r.accuracy)} · ${(r.played_at || "").slice(0, 16).replace("T", " ")}`,
    `<div class="head-actions">${peers.length ? `<label class="f-inline">Compare with<select id="cmp">${peers.map(p => `<option value="${p.id}">${esc(p.player)} · ${esc(p.mods_str)} · ${esc((p.played_at || "").slice(0, 10))}</option>`).join("")}</select></label><button class="btn" id="cmp-go">${icon("split")}Compare</button>` : ""}
     ${std ? `<a class="btn" href="/api/replay/heatmap.svg?id=${r.id}" download="heatmap-${r.id}.svg">${icon("download")}Heatmap SVG</a>` : ""}</div>`) + `
  ${res.note ? `<p class="note page-note">${esc(res.note)}</p>` : ""}
  <div class="stats enter">
    <div class="card stat"><div class="label">Unstable rate</div><div class="value">${s.unstable_rate != null ? s.unstable_rate.toFixed(1) : "–"}</div><div class="sub">mean ${msFmt(s.mean_error)} · ${s.early} early, ${s.late} late</div></div>
    <div class="card stat"><div class="label">Judgements</div><div class="value value-sm">${judge}</div><div class="sub">re-judged from the cursor and key presses</div></div>
    <div class="card stat"><div class="label">Misses</div><div class="value">${(res.misses || []).length}</div><div class="sub">${std ? `${res.aim_misses} aim · ${res.tap_misses} tap` : "timing only"}</div></div>
    <div class="card stat"><div class="label">pp for this play</div><div class="value">${res.pp ? fmtNum(res.pp.pp, 1) : "–"}</div><div class="sub">${res.pp ? `${dot(res.pp.stars)}${res.pp.stars.toFixed(2)} stars · rosu-pp` : ""}</div></div>
  </div>
  <div class="card enter"><div class="toolbar"><h2 class="flush">Timeline<span class="meta">hit error per object · dashed pink = miss · drag to scrub</span></h2><span class="count" id="scrub-t">0:00.0</span></div>
    <div id="strip" class="strip-wrap"></div>
    <input type="range" id="scrub" class="scrub" min="0" max="1000" value="0" aria-label="Replay time">
  </div>
  <div class="row2 gap-top enter">
    <div class="card"><h2>${std ? "Playfield" : "Hit errors"}<span class="meta" id="pf-meta"></span></h2>${std ? `<svg class="playfield" id="pf" viewBox="-16 -16 544 416" role="img" aria-label="Playfield at the scrubbed time"></svg>` : histSVG(res.histogram || [])}</div>
    <div class="card"><h2>${std ? "Error spread" : "Misses"}<span class="meta">${std ? "5 ms buckets" : ""}</span></h2>${std ? histSVG(res.histogram || []) : ""}
      <ol class="list misses">${(res.misses || []).map(m => `<li tabindex="0" data-t="${m.time}"><div class="grow"><span class="tag ${m.type === "aim" ? "aim" : ""}">${m.type}</span> ${esc(m.detail)}</div><span class="r">${tFmt(m.time)}</span></li>`).join("") || `<li class="faint">No misses</li>`}</ol></div>
  </div>
  ${std ? `<div class="card gap-top enter"><h2>Cursor heatmap<span class="meta">where the cursor spent its time · log scale</span></h2><img class="heatmap" src="/api/replay/heatmap.svg?id=${r.id}" alt="Cursor heatmap"></div>` : ""}`;
  const strip = errorStrip(res);
  main.querySelector("#strip").innerHTML = strip.svg;
  main.querySelectorAll("i.sw[data-c]").forEach(x => { x.style.background = x.dataset.c; });
  const cur = res.cursor || [], objs = res.objects || [], rad = res.radius || 30, pre = res.preempt || 600;
  const pf = main.querySelector("#pf");
  const cursorAt = t => { if (!cur.length) return null; const i = Math.max(0, Math.min(cur.length - 1, Math.round((t - cur[0][0]) / ((cur[1] || cur[0])[0] - cur[0][0] || 16)))); return cur[i]; };
  const missIdx = new Set((res.misses || []).map(m => m.index));
  const drawPF = t => {
    if (!pf) return;
    let g = `<rect x="0" y="0" width="512" height="384" fill="none" stroke="rgba(237,237,237,.14)" stroke-dasharray="4 4" rx="4"/>`;
    objs.forEach((o, i) => {
      if (o.kind === "spinner") { if (t >= o.t - pre && t <= o.end) g += `<circle cx="256" cy="192" r="${Math.max(8, 150 * (1 - (t - o.t) / Math.max(1, o.end - o.t)))}" fill="none" stroke="#85858b"/>`; return; }
      const end = Math.max(o.end || o.t, o.t);
      if (t < o.t - pre || t > end + 200) return;
      const y = res.flip ? 384 - o.y : o.y;
      const a = t < o.t ? 0.35 + 0.65 * (1 - (o.t - t) / pre) : Math.max(0, 1 - (t - end) / 200);
      const ap = t < o.t ? rad * (1 + 3 * (o.t - t) / pre) : 0;
      const col = missIdx.has(i) ? "#ff66aa" : "#ededed";
      g += `<g opacity="${a.toFixed(2)}"><circle cx="${o.x}" cy="${y}" r="${rad}" fill="rgba(237,237,237,.06)" stroke="${col}" stroke-width="2"/>${ap ? `<circle cx="${o.x}" cy="${y}" r="${ap}" fill="none" stroke="${col}" stroke-width="1" opacity=".5"/>` : ""}<text x="${o.x}" y="${y + 4}" text-anchor="middle" class="pf-num">${i + 1}</text></g>`;
    });
    const trail = cur.filter(p => p[0] <= t && p[0] > t - 240);
    if (trail.length > 1) g += `<polyline points="${trail.map(p => p[1] + "," + p[2]).join(" ")}" fill="none" stroke="#ff66aa" stroke-width="2" stroke-linecap="round" opacity=".55"/>`;
    const c0 = cursorAt(t);
    if (c0) g += `<circle cx="${c0[1]}" cy="${c0[2]}" r="7" fill="#ff66aa" stroke="#141415" stroke-width="2"/>`;
    pf.innerHTML = g;
  };
  const range = main.querySelector("#scrub"), line = main.querySelector("#scrub-line"), label = main.querySelector("#scrub-t");
  const setT = t => {
    t = Math.max(strip.t0, Math.min(strip.t1, t));
    const x = strip.X(t); line.setAttribute("x1", x); line.setAttribute("x2", x);
    range.value = Math.round(1000 * (t - strip.t0) / (strip.t1 - strip.t0));
    label.textContent = tFmt(t);
    const near = (res.hits || []).reduce((b, hh) => Math.abs(hh.time - t) < Math.abs((b || {time: 1e12}).time - t) ? hh : b, null);
    const pm = main.querySelector("#pf-meta"); if (pm && near) pm.textContent = `${tFmt(t)} · nearest hit ${msFmt(near.error)}`;
    drawPF(t);
  };
  range.addEventListener("input", () => setT(strip.t0 + (strip.t1 - strip.t0) * range.value / 1000));
  const svg = main.querySelector("#strip svg");
  const fromEvent = e => { const b = svg.getBoundingClientRect(); const vx = (e.clientX - b.left) * strip.w / b.width; return strip.t0 + (strip.t1 - strip.t0) * (vx - strip.pl) / (strip.w - strip.pl - strip.pr); };
  svg.addEventListener("pointerdown", e => { svg.setPointerCapture(e.pointerId); setT(fromEvent(e)); });
  svg.addEventListener("pointermove", e => { if (e.buttons) setT(fromEvent(e)); });
  main.querySelectorAll(".misses li[data-t]").forEach(li => { const go = () => setT(+li.dataset.t - 60); li.addEventListener("click", go); li.addEventListener("keydown", e => { if (e.key === "Enter") go(); }); });
  const go = main.querySelector("#cmp-go"); if (go) go.addEventListener("click", () => { location.hash = `#compare/${id}/${main.querySelector("#cmp").value}`; });
  const firstMiss = (res.misses || [])[0];
  setT(state.scrubTo != null ? state.scrubTo : (firstMiss ? firstMiss.time - 60 : (objs[0] ? objs[0].t : 0)));
  state.scrubTo = null;
  paint();
}

async function viewCompare(a, b) {
  const c = await api("/api/replay/compare", {a, b});
  const A = c.a, B = c.b, cd = c.cursor_diff;
  const row = (k, fa, fb, better) => { const va = fa(A), vb = fb(B); return `<tr><td class="muted">${k}</td><td class="n num ${better === "a" ? "win" : ""}">${va}</td><td class="n num ${better === "b" ? "win" : ""}">${vb}</td></tr>`; };
  const ua = A.summary.unstable_rate, ub = B.summary.unstable_rate;
  const ma = A.counts.miss, mb = B.counts.miss;
  main.innerHTML = page("Compare replays", "Same map, two plays. A is pink, B is grey.", `<a class="btn" href="#replay/${a}">Back to A</a>`) + `
  <div class="row2 enter">
    <div class="card"><h2>Side by side</h2><table class="cmp"><thead><tr><th></th><th class="n"><span class="sw-a"></span>A ${esc(A.label)}</th><th class="n"><span class="sw-b"></span>B ${esc(B.label)}</th></tr></thead><tbody>
      ${row("Unstable rate", x => x.summary.unstable_rate.toFixed(1), x => x.summary.unstable_rate.toFixed(1), ua < ub ? "a" : ub < ua ? "b" : "")}
      ${row("Mean error", x => msFmt(x.summary.mean_error), x => msFmt(x.summary.mean_error), Math.abs(A.summary.mean_error) < Math.abs(B.summary.mean_error) ? "a" : "b")}
      ${row("Early / late", x => `${x.summary.early} / ${x.summary.late}`, x => `${x.summary.early} / ${x.summary.late}`, "")}
      ${row("300 / 100 / 50", x => `${x.counts["300"]} / ${x.counts["100"]} / ${x.counts["50"]}`, x => `${x.counts["300"]} / ${x.counts["100"]} / ${x.counts["50"]}`, "")}
      ${row("Misses (aim · tap)", x => `${x.counts.miss} (${x.aim_misses} · ${x.tap_misses})`, x => `${x.counts.miss} (${x.aim_misses} · ${x.tap_misses})`, ma < mb ? "a" : mb < ma ? "b" : "")}
    </tbody></table>
    <p class="note gap-top">Misses only in A: objects ${c.misses_only_a.map(i => i + 1).join(", ") || "none"} · only in B: ${c.misses_only_b.map(i => i + 1).join(", ") || "none"} · both: ${c.misses_both.map(i => i + 1).join(", ") || "none"}</p></div>
    <div class="card"><h2>Error spread<span class="meta">A up, B down, 5 ms buckets</span></h2>${histSVG(c.histogram, 560, 240)}</div>
  </div>
  <div class="card enter"><h2>Hit error over time<span class="meta">each dot is one object</span></h2>${dualStrip(A.errors, B.errors, A.windows)}</div>
  ${cd ? `<div class="card gap-top enter"><h2>Cursor path difference<span class="meta">distance between the two cursors · mean ${cd.mean} px · median ${cd.median} px · max ${Math.round(cd.max)} px</span></h2>${lineSeries(cd.series)}</div>` : ""}`;
  paint();
}
function dualStrip(ea, eb, win, w = 1200, h = 220) {
  const lim = Math.max(...Object.values(win || {50: 100})), pts = [...ea, ...eb];
  const t1 = Math.max(...pts.map(p => p[0])) + 300, pl = 52, pr = 12, pt = 10, pb = 26, ih = h - pt - pb;
  const X = t => pl + (w - pl - pr) * t / t1, Y = e => pt + ih / 2 - (ih / 2) * Math.max(-1, Math.min(1, e / lim));
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Hit error over time, both replays">`;
  Object.values(win || {}).sort((a, b) => b - a).forEach((v, i) => { s += `<rect x="${pl}" y="${Y(v)}" width="${w - pl - pr}" height="${Y(-v) - Y(v)}" fill="rgba(237,237,237,${0.025 + i * 0.012})"/>`; });
  for (const v of [lim, 0, -lim]) s += `<text class="axis" x="${pl - 8}" y="${Y(v) + 4}" text-anchor="end">${v > 0 ? "+" : ""}${Math.round(v)}</text>`;
  for (let t = 5000; t < t1; t += 5000) s += `<text class="axis" x="${X(t)}" y="${h - 6}" text-anchor="middle">${t / 1000}s</text>`;
  eb.forEach(([t, e]) => { s += `<circle cx="${X(t)}" cy="${Y(-e)}" r="3" fill="#85858b"/>`; });
  ea.forEach(([t, e]) => { s += `<circle cx="${X(t)}" cy="${Y(-e)}" r="3" fill="#ff66aa"/>`; });
  return s + `</svg>`;
}
function lineSeries(series, w = 1200, h = 180) {
  const pl = 52, pr = 12, pt = 10, pb = 24, max = Math.max(1, ...series.map(p => p[1]));
  const t0 = series[0][0], t1 = series.at(-1)[0] || 1;
  const X = t => pl + (w - pl - pr) * (t - t0) / Math.max(1, t1 - t0), Y = d => pt + (h - pt - pb) * (1 - d / max);
  let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Cursor distance over time">`;
  for (const f of [0, .5, 1]) s += `<line class="grid" x1="${pl}" x2="${w - pr}" y1="${Y(max * f)}" y2="${Y(max * f)}"/><text class="axis" x="${pl - 8}" y="${Y(max * f) + 4}" text-anchor="end">${Math.round(max * f)}</text>`;
  s += `<polyline points="${series.map(p => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" ")}" fill="none" stroke="#ededed" stroke-width="1.5" stroke-linejoin="round"/>`;
  for (let t = Math.ceil(t0 / 5000) * 5000; t < t1; t += 5000) s += `<text class="axis" x="${X(t)}" y="${h - 6}" text-anchor="middle">${t / 1000}s</text>`;
  return s + `</svg>`;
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
    <div class="card stat"><div class="label">Best play, pp</div><div class="value">${top ? fmtNum(top.pp_estimate) : "–"}</div><div class="sub">${top ? esc(top.title + " [" + top.version + "]") : "osu!standard only"}</div></div>
    <div class="card stat"><div class="label">Last play</div><div class="value">${esc((s.last_play || "–").slice(0, 10))}</div><div class="sub">first ${esc((s.first_play || "").slice(0, 10))}</div></div></div>
  <div class="row2 enter"><div class="card chart-wrap"><h2>Weekly accuracy<span class="meta">average per week</span></h2>${lineChart(trend, v => v.toFixed(1) + "%")}</div>
    <div class="card"><h2>Grades</h2><ol class="list">${grades.map(([g, n]) => `<li><div class="grow"><div>${esc(g)}</div><div class="bar"><span data-w="${n / gmax}"></span></div></div><span class="r">${n}</span></li>`).join("")}</ol></div></div>
  <div class="card enter"><h2>Recent plays<span class="meta">pp from rosu-pp with each play's hit counts and mods</span></h2><table><thead><tr><th>Date</th><th>Map</th><th class="n">Grade</th><th class="n">Accuracy</th><th class="n">Combo</th><th class="n">Miss</th><th>Mods</th><th class="n">pp</th></tr></thead><tbody>` +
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

const VIEWS = window.OSUTK_VIEWS = {search: viewSearch, pp: viewPP, replays: viewReplays, recommend: viewRecommend, stats: viewStats, plays: viewPlays, practice: viewPractice, overlay: viewOverlay, export: viewExport};
async function route() {
  const [v, ...args] = (location.hash || "#search").slice(1).split("/");
  const nav = {replay: "replays", compare: "replays"}[v] || v;
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.dataset.view === nav));
  try {
    if (v === "pp" && args[0]) { state.ppPick = args[0]; state.ppMods = (args[1] || "").match(/../g) || []; if (/^[0-9a-f]{32}$/.test(args[0])) state.source = "local"; }
    if (v === "replay") await viewReplay(args[0]);
    else if (v === "compare") await viewCompare(args[0], args[1]);
    else if (window.OSUTK_ROUTES && window.OSUTK_ROUTES[v]) await window.OSUTK_ROUTES[v](args);
    else await (VIEWS[v] || viewSearch)();
  } catch (e) { main.innerHTML = page("Something went wrong", "") + `<p class="err">${esc(e.message)}</p>`; }
}
async function boot() {
  paint(document);
  try {
    state.summary = await api("/api/summary");
    const s = state.summary;
    if (!s.dump_maps && s.local_maps) state.source = "local";
    document.getElementById("data-status").innerHTML =
      `<div><b>${fmtNum(s.dump_maps)}</b> dump maps</div><div><b>${fmtNum(s.local_maps)}</b> local maps</div><div><b>${fmtNum(s.local_scores)}</b> local scores</div><div><b>${fmtNum(s.replays)}</b> replays</div><div>${esc((s.pp_engine || "").split(" ")[0])} · 127.0.0.1</div>`;
  } catch (e) { document.getElementById("data-status").textContent = "Server not reachable"; }
  window.addEventListener("hashchange", route);
  route();
}
window.addEventListener("DOMContentLoaded", boot);
