"use strict";
// Phase 2 views: progress, goals, drills, map tools, osu!lazer. Same origin only; writes use POST + X-Osutk.

async function post(path, body) {
  const r = await fetch(path, {method: "POST", cache: "no-store", headers: {"Content-Type": "application/json", "X-Osutk": "1"}, body: JSON.stringify(body)});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || r.statusText);
  return d;
}
const localTime = iso => { if (!iso) return "–"; const d = new Date(iso);
  return d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false}); };
const localDay = iso => iso ? new Date(iso + (iso.length === 10 ? "T00:00:00" : "")).toLocaleDateString("en-GB", {day: "numeric", month: "short"}) : "–";
const AXES = [["aim", "Aim"], ["speed", "Speed"], ["accuracy", "Accuracy"], ["stamina", "Stamina"], ["consistency", "Consistency"]];

function radarSVG(axes, size = 360) {
  const c = size / 2, R = size / 2 - 64, n = AXES.length, padX = 48;
  const pt = (i, f) => { const a = -Math.PI / 2 + i * 2 * Math.PI / n; return [c + Math.cos(a) * R * f, c + 8 + Math.sin(a) * R * f]; };
  let s = `<svg class="radar" viewBox="${-padX} 0 ${size + 2 * padX} ${size}" role="img" aria-label="Skill radar">`;
  for (const f of [.25, .5, .75, 1]) s += `<polygon class="ring" points="${AXES.map((_, i) => pt(i, f).join(",")).join(" ")}"/>`;
  const [cx, cy] = pt(0, 0);
  AXES.forEach((_, i) => { const [x, y] = pt(i, 1); s += `<line class="spoke" x1="${cx}" y1="${cy}" x2="${x}" y2="${y}"/>`; });
  const vals = AXES.map(([k]) => (axes[k] ?? 0) / 100);
  s += `<polygon class="shape" points="${vals.map((v, i) => pt(i, Math.max(.02, v)).join(",")).join(" ")}"/>`;
  vals.forEach((v, i) => { const [x, y] = pt(i, Math.max(.02, v)); s += `<circle class="node" cx="${x}" cy="${y}" r="3.5"/>`; });
  AXES.forEach(([k, label], i) => { const [x, y] = pt(i, 1.2); const v = axes[k];
    const anchor = Math.abs(x - c) < 8 ? "middle" : x > c ? "start" : "end";
    s += `<text class="r-label" x="${x}" y="${y - 2}" text-anchor="${anchor}">${label}</text><text class="r-val" x="${x}" y="${y + 14}" text-anchor="${anchor}">${v == null ? "no data" : v.toFixed(0)}</text>`; });
  return s + `</svg>`;
}

async function viewProgress() {
  const d = await api("/api/progress");
  if (!d.plays) { main.innerHTML = page("Progress", "") + emptyLocal(); return; }
  const st = d.streaks, last = d.sessions[0], alerts = d.pbs.alerts;
  const weekPbs = alerts.filter(a => a.kind === "map_pb").length;
  const tilted = d.sessions.filter(s => s.tilt.length);
  main.innerHTML = page("Progress", `${fmtNum(d.plays)} local plays · times in ${d.timezone}`) + `
  <div class="stats enter">
    <div class="card stat"><div class="label">Streak</div><div class="value">${st.current} <span class="unit">${st.current === 1 ? "day" : "days"}</span></div><div class="sub">longest ${st.longest} · ${localDay(st.longest_range?.[0])} to ${localDay(st.longest_range?.[1])}</div></div>
    <div class="card stat"><div class="label">Last session</div><div class="value">${last.plays} <span class="unit">plays</span></div><div class="sub">${localTime(last.start)} · ${fmtNum(last.minutes)} min · ${pct(last.avg_accuracy)}</div></div>
    <div class="card stat"><div class="label">Best play</div><div class="value">${fmtNum(d.pbs.best_pp, 0)} <span class="unit">pp</span></div><div class="sub">${esc(d.pbs.per_map[0]?.title || "")} [${esc(d.pbs.per_map[0]?.version || "")}]</div></div>
    <div class="card stat"><div class="label">New map bests</div><div class="value">${weekPbs}</div><div class="sub">last 7 days · ${tilted.length} tilted sessions in ${d.sessions.length}</div></div>
  </div>
  <div class="split-radar enter">
    <div class="card"><h2>Skill radar<span class="meta">${d.radar.plays} plays · ${d.radar.replays_with_ur} replays with UR</span></h2>${radarSVG(d.radar.axes)}</div>
    <div class="card"><h2>How each axis is made</h2><ol class="list axes">${AXES.map(([k, l]) => `<li><div class="grow"><div>${l}</div><div class="faint">${esc(d.radar.notes[k])}</div></div><span class="r">${d.radar.axes[k] == null ? "–" : d.radar.axes[k].toFixed(1)}</span></li>`).join("")}</ol>
      <p class="note gap-top-sm">0 to 100 on each axis. These are rough guides built from your own plays, not official numbers.</p></div>
  </div>
  <div class="row2 gap-top enter">
    <div class="card"><h2>Sessions<span class="meta">a gap over ${d.thresholds.session_gap_min} min starts a new one</span></h2>
      <table class="sessions"><thead><tr><th>Started</th><th class="n">Plays</th><th class="n">Minutes</th><th class="n">Accuracy</th><th class="n">UR</th><th class="n">Misses</th><th></th></tr></thead><tbody>
      ${d.sessions.slice(0, 14).map(s => `<tr class="${s.tilt.length ? "tilted" : ""}"><td>${localTime(s.start)}</td><td class="n num">${s.plays}</td><td class="n num">${fmtNum(s.minutes)}</td><td class="n num">${pct(s.avg_accuracy)}</td><td class="n num">${s.avg_ur == null ? "–" : fmtNum(s.avg_ur)}</td><td class="n num">${s.misses}</td><td class="n">${s.tilt.length ? `<span class="tag aim">tilt</span>` : ""}</td></tr>
        ${s.tilt.map(t => `<tr class="tilt-row"><td colspan="7">${esc(t.text)}</td></tr>`).join("")}`).join("")}
      </tbody></table></div>
    <div class="card"><h2>Personal bests<span class="meta">last 7 days</span></h2><ol class="list pb">${alerts.slice(0, 12).map(a => `<li><div class="grow"><div>${esc(a.title)} <span class="faint">[${esc(a.version)}]</span></div><div class="faint">${a.kind === "pp_pb" ? "highest pp play ever" : "new best on this map"} · ${localTime(a.at)}</div></div><span class="r"><b>${a.value.toFixed(2)}</b> ${a.metric === "pp" ? "pp" : "%"}<br><span class="faint">was ${a.previous.toFixed(2)}</span></span></li>`).join("") || `<li class="faint">No new bests this week</li>`}</ol></div>
  </div>`;
  paint();
}

const GOAL_UNITS = {plays: "plays", avg_acc: "%", fc: "FCs", pp_play: "pp", ur_below: "UR", streak_days: "days"};
function goalName(g) {
  const t = fmtNum(g.target, g.kind === "avg_acc" ? 1 : 0), per = {session: "this session", day: "today", week: "this week", all: ""}[g.period];
  return ({plays: `${t} plays`, avg_acc: `${t}% average accuracy`, fc: `${t} full combos`, pp_play: `A ${t} pp play`,
    ur_below: `A replay at ${t} UR or lower`, streak_days: `A ${t}-day streak`}[g.kind] + (per ? " " + per : "")).trim();
}
async function viewGoals() {
  const d = await api("/api/progress", {sessions: 1});
  const fmtV = (g, v) => v == null ? "–" : g.kind === "avg_acc" ? Number(v).toFixed(2) : g.kind === "pp_play" || g.kind === "ur_below" ? fmtNum(v, 0) : fmtNum(v);
  const period = {session: "this session", day: "today", week: "this week", all: "all time"};
  main.innerHTML = page("Goals", `Checked against your local plays · times in ${d.timezone}`) + `
  <div class="split-goals enter">
    <div class="card"><h2>Your goals<span class="meta">${d.goals.filter(g => g.done).length} of ${d.goals.length} met</span></h2>
      ${d.goals.length ? `<ol class="list goals">${d.goals.map(g => `<li><div class="grow"><div class="goal-top"><span>${esc(g.label || goalName(g))}</span><span class="num faint">${period[g.period]}</span></div>
        <div class="bar goal-bar ${g.done ? "done" : ""}"><span data-w="${g.fraction * 100}"></span></div>
        <div class="faint num">${g.kind === "ur_below" ? `best ${fmtV(g, g.value)} · target ${fmtV(g, g.target)} or lower` : `${fmtV(g, g.value)} of ${fmtV(g, g.target)} ${GOAL_UNITS[g.kind]}`}${g.done ? " · met" : ""}</div></div>
        <button class="btn icon-btn" data-del="${g.id}" aria-label="Remove goal">${icon("x")}</button></li>`).join("")}</ol>` : `<p class="empty">No goals yet. Add one on the right, for example 20 plays this week.</p>`}</div>
    <form class="card" id="gf" autocomplete="off"><h2>Add a goal</h2>
      <label class="f">Kind<select id="g-kind">${Object.entries(d.goal_kinds).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></label>
      <div class="calc c2 gap-top-sm"><label class="f">Target<input id="g-target" type="number" step="any" min="0" value="20" required></label>
      <label class="f">Period<select id="g-period">${d.periods.map(p => `<option value="${p}" ${p === "week" ? "selected" : ""}>${period[p]}</option>`).join("")}</select></label></div>
      <label class="f gap-top-sm">Label <input id="g-label" maxlength="120" placeholder="optional"></label>
      <button class="btn primary gap-top" type="submit">${icon("plus")}Add goal</button><p class="err" id="g-err"></p></form>
  </div>`;
  paint();
  main.querySelector("#gf").addEventListener("submit", async e => { e.preventDefault();
    try { await post("/api/goals", {kind: main.querySelector("#g-kind").value, target: main.querySelector("#g-target").value,
      period: main.querySelector("#g-period").value, label: main.querySelector("#g-label").value}); viewGoals(); }
    catch (err) { main.querySelector("#g-err").textContent = err.message; } });
  main.querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => { await post("/api/goals/delete", {id: Number(b.dataset.del)}); viewGoals(); }));
}

async function viewDrills() {
  const d = await api("/api/drills");
  const w = d.weakness;
  const rows = w.by_band;
  const maxRate = Math.max(.01, ...rows.map(r => r.miss_rate));
  main.innerHTML = page("Drills", `${d.advice}`) + `
  <div class="row2 enter">
    <div class="card"><h2>Misses by pattern<span class="meta">${w.replays} analysed replays · osu!standard</span></h2>
      ${rows.length ? `<ol class="list bands">${rows.map((r, i) => `<li><div class="grow"><div>${r.kind === "jump" ? "Jumps" : "Streams"} <span class="faint">${r.band}–${r.band + 19} BPM</span></div>
        <div class="bar ${i === 0 && r.misses ? "lead" : ""}"><span data-w="${r.miss_rate / maxRate * 100}"></span></div></div>
        <span class="r">${(r.miss_rate * 100).toFixed(1)}%<br><span class="faint">${r.misses}/${r.objects} · aim ${r.aim} · tap ${r.tap}</span></span></li>`).join("")}</ol>`
        : `<p class="empty">Save a few replays (F2 on the results screen) and scan again. Misses are placed in the jump or stream they happened in.</p>`}
      <p class="note gap-top-sm">Streams: 5+ notes at 1/4 beat or faster, close together. Jumps: 3+ gaps at about 1/2 beat, at least 2.5 circle widths apart.</p></div>
    <div class="card"><h2>Make drills</h2><p>Cuts each section below into its own difficulty in a separate generated folder. Your original maps stay as they are.</p>
      <div class="calc c2 gap-top-sm"><label class="f">Speed<select id="d-rate"><option value="0.8">0.80x</option><option value="0.9" selected>0.90x</option><option value="1">1.00x</option><option value="1.1">1.10x</option></select></label>
      <label class="f">How many<input id="d-n" type="number" min="1" max="10" value="${Math.min(3, d.plan.length) || 1}"></label></div>
      <button class="btn primary gap-top" id="d-make" ${d.plan.length ? "" : "disabled"}>${icon("scissors")}Make ${esc(d.kind)} drills</button><p class="note gap-top-sm" id="d-out"></p></div>
  </div>
  <div class="card gap-top enter"><h2>Practice sections<span class="meta">${esc(d.kind)}s${d.band != null ? ` near ${d.band}–${d.band + 19} BPM` : ""} in your maps</span></h2>
    ${d.plan.length ? `<table><thead><tr><th class="n">Stars</th><th>Map</th><th class="n">Notes</th><th class="n">BPM</th><th class="n">Spacing</th><th class="n">At</th><th></th></tr></thead><tbody>
    ${d.plan.map((p, i) => `<tr><td class="n num">${p.stars != null ? p.stars.toFixed(2) : "–"}</td>${mapCell(p)}<td class="n num">${p.count}</td><td class="n num">${p.bpm}</td><td class="n num">${fmtNum(p.spacing)} px</td><td class="n num">${tFmt(p.start)}</td>
      <td class="n"><a class="btn btn-sm" href="#mapgen/${p.md5}/${p.window[0]}-${p.window[1]}">${icon("scissors")}Open in map tools</a></td></tr>`).join("")}</tbody></table>`
      : `<p class="empty">No ${esc(d.kind)} sections found in your scanned maps.</p>`}</div>`;
  paint();
  const btn = main.querySelector("#d-make");
  btn?.addEventListener("click", async () => { btn.disabled = true; const out = main.querySelector("#d-out"); out.textContent = "Writing";
    try { const r = await post("/api/drills/make", {count: Number(main.querySelector("#d-n").value), rate: Number(main.querySelector("#d-rate").value), kind: d.kind, band: d.band});
      out.textContent = `Made ${r.made.length}: ` + r.made.map(m => m.version).join(", ") + ". Press F5 in osu! song select."; }
    catch (e) { out.textContent = e.message; } btn.disabled = false; });
}

const RATES = [0.75, 0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.5];
function densitySVG(prev, w = 640, h = 112) {
  const b = prev.density, n = b.length, max = Math.max(1, ...b), bw = w / Math.max(1, n);
  const cut = prev.params.cut;
  let s = `<svg class="chart density" viewBox="0 0 ${w} ${h + 24}" role="img" aria-label="Notes per second">`;
  b.forEach((v, i) => { const bh = (h - 8) * v / max, inCut = cut ? (i * 1000 + 999 >= cut[0] && i * 1000 <= cut[1]) : true;
    s += `<rect x="${i * bw + 1}" y="${h - bh}" width="${Math.max(1, bw - 2)}" height="${bh}" rx="1" class="${inCut ? (cut ? "in" : "all") : "out"}"><title>${tFmt(i * 1000)}: ${v} notes</title></rect>`; });
  (prev.miss_times || []).forEach(t => { const x = t / 1000 * bw; s += `<line class="miss-tick" x1="${x}" x2="${x}" y1="${h + 4}" y2="${h + 12}"/>`; });
  for (let i = 0; i < n; i += Math.max(1, Math.round(n / 8))) s += `<text class="axis" x="${i * bw}" y="${h + 22}">${tFmt(i * 1000).slice(0, -2)}</text>`;
  return s + `</svg>`;
}
async function viewMapgen(pick, range, rate0) {
  const d = await api("/api/mapgen/maps");
  const maps = d.maps.filter(m => !m.generated);
  if (!maps.length) { main.innerHTML = page("Map tools", "") + emptyLocal(); return; }
  const sel = maps.find(m => m.md5 === pick) || maps.find(m => m.mode === 0) || maps[0];
  main.innerHTML = page("Map tools", "Practice copies: slower or faster, other AR, OD, CS or HP, or one hard section") + `
  <div class="split-mapgen enter">
    <form class="card" id="mg" autocomplete="off">
      <label class="f">Map<select id="m-map">${maps.map(m => `<option value="${m.md5}" ${m.md5 === sel.md5 ? "selected" : ""}>${esc(m.artist)} - ${esc(m.title)} [${esc(m.version)}] · ${m.stars != null ? m.stars.toFixed(2) + "★" : "?"}</option>`).join("")}</select></label>
      <div class="f gap-top-sm"><span class="flabel">Speed</span><div class="seg seg-sm" id="m-rates">${RATES.map(r => `<button type="button" data-rate="${r}" aria-pressed="${r === 1}">${r.toFixed(2)}x</button>`).join("")}</div></div>
      <div class="calc gap-top-sm"><label class="f">Custom speed<input id="m-rate" type="number" step="0.01" min="0.5" max="2" value="1"></label>
        <label class="f">Audio<select id="m-pitch"><option value="1">keep pitch</option><option value="0">pitch follows speed</option></select></label>
        <label class="f">Stretcher<select id="m-engine"><option value="atempo">ffmpeg atempo</option>${d.rubberband ? `<option value="rubberband">rubberband</option>` : ""}</select></label></div>
      <div class="calc calc4 gap-top-sm">${["ar", "od", "cs", "hp"].map(k => `<label class="f">${k.toUpperCase()}<input id="m-${k}" type="number" step="0.1" min="0" max="${k === "ar" ? 11 : 10}" placeholder="${sel[k] ?? ""}"></label>`).join("")}</div>
      <div class="checks gap-top-sm"><label><input type="checkbox" id="m-sar"> AR scales with speed, like DT</label><label><input type="checkbox" id="m-sod"> OD scales with speed</label></div>
      <div class="f gap-top"><span class="flabel">Section</span><div class="seg seg-sm" id="m-cut">${[["none", "Whole map"], ["range", "Time range"], ["density", "Densest part"], ["misses", "Where I miss"]].map(([k, l]) => `<button type="button" data-cut="${k}" aria-pressed="${k === (range ? "range" : "none")}">${l}</button>`).join("")}</div></div>
      <div class="calc gap-top-sm"><label class="f" id="m-range-box">Range<input id="m-range" placeholder="1:02-1:20" value="${esc(range ? range.split("-").map(v => tFmt(Number(v)).slice(0, -2)).join("-") : "")}"></label>
        <label class="f">Length (s)<input id="m-len" type="number" min="4" max="120" value="20"></label>
        <label class="f">Label<input id="m-label" maxlength="40" placeholder="optional"></label></div>
      <div class="toolbar gap-top"><button class="btn primary" type="submit">${icon("scissors")}Write new difficulty</button><span class="count">${d.ffmpeg ? "ffmpeg found" : "ffmpeg missing: speed changes are off"}</span></div>
      <p class="note">New files go to <span class="mono">${esc(d.out_root)}</span>, in a folder named “osutk generated - …”. Originals are never changed.</p>
      <p class="note" id="m-result"></p>
    </form>
    <div><div class="card" id="m-preview"><p class="empty">Reading the map</p></div>
      <div class="card gap-top" id="m-recent"></div></div>
  </div>`;
  paint();
  const $ = q => main.querySelector(q);
  let cutMode = range ? "range" : "none";
  if (rate0 && Number(rate0) >= 0.5 && Number(rate0) <= 2) { $("#m-rate").value = Number(rate0); main.querySelectorAll("[data-rate]").forEach(b => b.setAttribute("aria-pressed", String(Math.abs(Number(b.dataset.rate) - Number(rate0)) < 1e-6))); }
  const args = () => ({map: $("#m-map").value, rate: $("#m-rate").value, keep_pitch: $("#m-pitch").value === "1", engine: $("#m-engine").value,
    ar: $("#m-ar").value, od: $("#m-od").value, cs: $("#m-cs").value, hp: $("#m-hp").value, scale_ar: $("#m-sar").checked, scale_od: $("#m-sod").checked,
    cut: cutMode === "range" ? $("#m-range").value : "", cut_auto: ["density", "misses"].includes(cutMode) ? cutMode : "", length: $("#m-len").value, label: $("#m-label").value});
  let timer = null, seq = 0;
  const preview = () => { clearTimeout(timer); timer = setTimeout(async () => {
    const my = ++seq, box = $("#m-preview");
    try {
      const a = args(); if (cutMode === "range" && !a.cut) a.cut = "";
      const p = await api("/api/mapgen/preview", Object.fromEntries(Object.entries(a).map(([k, v]) => [k, typeof v === "boolean" ? (v ? 1 : 0) : v])));
      if (my !== seq) return;
      const o = p.original, n = p.summary, row = (k, l, f = v => fmtNum(v, 1)) => `<tr><td>${l}</td><td class="n num">${f(o[k])}</td><td class="n num ${Math.abs((o[k] ?? 0) - (n[k] ?? 0)) > 1e-6 ? "chg" : ""}">${f(n[k])}</td></tr>`;
      box.innerHTML = `<h2>Preview<span class="meta">${esc(p.version)}</span></h2>${densitySVG(p)}
        <p class="note">Notes per second${p.params.cut ? `, the section kept is in pink (${esc(p.cut_reason || "")})` : ""}${p.miss_times.length ? `. Ticks under the bars: misses in your replays` : ""}</p>
        <table class="cmp gap-top-sm"><thead><tr><th></th><th class="n">Original</th><th class="n">New</th></tr></thead><tbody>
        ${row("ar", "AR")}${row("od", "OD")}${row("cs", "CS")}${row("hp", "HP")}${row("bpm", "BPM", v => fmtNum(v))}${row("length_s", "Length", fmtLen)}${row("circles", "Circles", v => fmtNum(v))}${row("sliders", "Sliders", v => fmtNum(v))}
        </tbody></table><p class="note gap-top-sm mono">md5 ${p.md5} · BeatmapID 0</p>`;
    } catch (e) { if (my === seq) box.innerHTML = `<h2>Preview</h2><p class="err">${esc(e.message)}</p>`; }
  }, 180); };
  const recent = async () => { const g = await api("/api/generated");
    $("#m-recent").innerHTML = `<h2>Made so far<span class="meta">${g.generated.length}</span></h2>` + (g.generated.length ? `<ol class="list">${g.generated.slice(0, 8).map(x => `<li><div class="grow"><div>${esc(x.version)}</div><div class="faint">${localTime(x.created_at)}${x.exists ? "" : " · file removed"}</div></div><span class="r">${x.params.rate ? Number(x.params.rate).toFixed(2) + "x" : ""}</span></li>`).join("")}</ol>` : `<p class="empty">Nothing yet</p>`); };
  const syncRates = () => main.querySelectorAll("[data-rate]").forEach(b => b.setAttribute("aria-pressed", String(Math.abs(Number(b.dataset.rate) - Number($("#m-rate").value)) < 1e-6)));
  main.querySelectorAll("[data-rate]").forEach(b => b.addEventListener("click", () => { $("#m-rate").value = b.dataset.rate; syncRates(); preview(); }));
  main.querySelectorAll("[data-cut]").forEach(b => b.addEventListener("click", () => { cutMode = b.dataset.cut;
    main.querySelectorAll("[data-cut]").forEach(x => x.setAttribute("aria-pressed", String(x === b))); preview(); }));
  $("#m-map").addEventListener("change", () => { const m = maps.find(x => x.md5 === $("#m-map").value); ["ar", "od", "cs", "hp"].forEach(k => { $("#m-" + k).placeholder = m[k] ?? ""; }); preview(); });
  $("#mg").addEventListener("input", e => { if (e.target.id === "m-rate") syncRates(); if (e.target.tagName !== "SELECT" || e.target.id !== "m-map") preview(); });
  $("#mg").addEventListener("submit", async e => { e.preventDefault(); const out = $("#m-result"); out.textContent = "Writing";
    try { const r = await post("/api/mapgen", args()); out.textContent = `Wrote [${r.version}]. Press F5 in osu! song select to see it.`; recent(); }
    catch (err) { out.textContent = err.message; } });
  preview(); recent();
}

async function viewLazer() {
  const d = await api("/api/lazer");
  const rl = d.realm || {};
  main.innerHTML = page("osu!lazer", d.lazer_dir ? `Reading ${d.lazer_dir}` : "Not scanned yet") + `
  ${d.lazer_dir ? "" : `<div class="card enter"><h2>Point the toolkit at your lazer folder</h2><p>Windows: %AppData%\\osu · macOS: ~/Library/Application Support/osu · Linux: ~/.local/share/osu</p><div class="code">osutk lazer scan "C:\\Users\\you\\AppData\\Roaming\\osu"</div></div>`}
  <div class="card gap-top enter"><h2>Lazer replays<span class="meta">${d.replays.length} found · lazer and stable scoring side by side</span></h2>
      ${d.replays.length ? `<table><thead><tr><th>Date</th><th>Map</th><th>Player</th><th>Mods</th><th class="n">Accuracy</th><th class="n">Standardised</th><th class="n">Classic</th><th class="n">pp lazer</th><th class="n">pp stable</th></tr></thead><tbody>
      ${d.replays.map(r => `<tr><td>${localTime(r.played_at)}</td><td>${esc(r.title || "map not found")} <span class="faint">[${esc(r.version_name || "?")}]</span></td><td>${esc(r.player)}</td>
        <td class="num">${esc((r.mods || []).map(m => m.acronym).join("") || "NM")}</td><td class="n num">${pct(r.accuracy)}</td><td class="n num">${fmtNum(r.standardised_score)}</td><td class="n num">${fmtNum(r.classic_score)}</td>
        <td class="n num">${r.pp_lazer ? fmtNum(r.pp_lazer.pp, 2) : "–"}</td><td class="n num">${r.pp_stable ? fmtNum(r.pp_stable.pp, 2) : "–"}</td></tr>`).join("")}</tbody></table>`
        : `<p class="empty">No lazer replays yet. Export one from lazer (results screen, or the replay's context menu) into the exports folder, then scan again.</p>`}</div>
  <div class="row2 gap-top enter">
    <div class="card"><h2>client.realm</h2><p>${rl.present ? `${fmtNum(rl.size)} bytes · Realm header ${rl.realm_header ? "found" : "not found"}${rl.file_format ? ` · format ${rl.file_format.join(".")}` : ""}` : "Not found"}</p>
      <p class="note">${esc(rl.why || "lazer keeps its database in client.realm. There is no maintained Python reader for Realm files, so the toolkit reads exports and the files/ folder instead.")}</p>
      <h2 class="gap-top">What works</h2><ol class="list">${d.works.map(w => `<li><span>${esc(w)}</span></li>`).join("")}</ol>
      <h2 class="gap-top">Partly</h2><ol class="list">${d.partial.map(w => `<li><span class="faint">${esc(w)}</span></li>`).join("")}</ol></div>
    <div class="card"><h2>Exports<span class="meta">${fmtNum(d.hash_store_maps)} maps from files/</span></h2>
      <ol class="list">${(d.skins || []).map(s => `<li><div class="grow"><div>${esc(s.name || s.file)}</div><div class="faint">skin · ${esc(s.author || "?")} · version ${esc(s.version || "?")}</div></div><span class="r">${s.files} files</span></li>`).join("")}
      ${(d.osz || []).map(n => `<li><div class="grow"><div>${esc(n)}</div><div class="faint">beatmap set · <span class="kbd">osutk lazer import-osz</span></div></div></li>`).join("") || ((d.skins || []).length ? "" : `<li class="faint">No .osz or .osk files in exports/</li>`)}</ol></div>
  </div>`;
  paint();
}

Object.assign(window.OSUTK_VIEWS, {progress: viewProgress, goals: viewGoals, drills: viewDrills, lazer: viewLazer});
window.OSUTK_ROUTES = {mapgen: (args) => viewMapgen(args[0], args[1] && args[1] !== "all" ? args[1] : null, args[2])};
