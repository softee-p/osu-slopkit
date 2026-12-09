"use strict";
// Phase 3b views: insights (local models), coach, tournament. Reads only; the Ollama call is a POST to our own server.

Object.assign(ICONS, {
  activity: '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>',
  message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  trophy: '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/>',
});

const FEATURE_NAMES = {stars: "Star rating of top plays", acc: "Accuracy", hd: "Plays with HD", hr: "Plays with HR", dt: "Plays with DT",
  fl: "Plays with FL", bpm: "BPM of top plays", log_length: "Map length", log_best_pp: "Best play pp", acc_spread: "Accuracy spread"};
const generated = src => (src || "").includes("generated");
const srcNote = src => generated(src) ? `<span class="tag warn">trained on generated data</span>` : `<span class="note">${esc(src || "")}</span>`;
const tryApi = async (p, q) => { try { return await api(p, q); } catch (e) { return {error: e.message}; } };

async function viewInsights() {
  const [prof, npb, rec, info] = await Promise.all([tryApi("/api/ml/profile"), tryApi("/api/ml/nextpb"), tryApi("/api/ml/recommend", {k: 12}), api("/api/ml/models")]);
  const real = info.models.filter(m => !generated(m.source)).length;
  main.innerHTML = page("Insights", "Small models trained on the public data.ppy.sh dumps, applied to your local plays on this computer") + `
  <div class="stats enter">
    <div class="card stat"><div class="label">Closest player group</div><div class="value v-text">${prof.error ? "–" : esc(prof.label)}</div><div class="sub">${prof.error ? esc(prof.error) : `${(prof.share * 100).toFixed(0)}% of players in the training data`}</div></div>
    <div class="card stat"><div class="label">New best in the next ${npb.horizon || 20} plays</div><div class="value">${npb.error ? "–" : (npb.probability * 100).toFixed(0) + '<span class="unit">%</span>'}</div><div class="sub">${npb.error ? esc(npb.error) : `if it comes, about ${fmtNum(npb.expected_next_pb)} pp`}</div></div>
    <div class="card stat"><div class="label">Best play</div><div class="value">${npb.error ? "–" : fmtNum(npb.best_pp) + ' <span class="unit">pp</span>'}</div><div class="sub">${npb.error ? "" : `${npb.plays} local plays with pp`}</div></div>
    <div class="card stat"><div class="label">Models</div><div class="value">${info.models.length}</div><div class="sub">${real} from real dump data · ${info.models.length - real} from generated data</div></div>
  </div>
  <div class="row2 enter">
    <div class="card"><h2>Skill profile<span class="meta">percentile among players in the training data</span></h2>
      ${prof.error ? `<p class="empty">${esc(prof.error)}</p>` : `<ol class="list bands">${Object.entries(prof.percentiles).map(([k, v]) => `<li><div class="grow"><div>${FEATURE_NAMES[k] || k}</div>
        <div class="bar ${v >= 75 ? "lead" : ""}"><span data-w="${v}"></span></div></div><span class="r">${v.toFixed(0)}</span></li>`).join("")}</ol>
      <div class="actions gap-top-sm">${srcNote(prof.source)}</div>`}</div>
    <div class="card"><h2>How close to each group</h2>
      ${prof.error ? `<p class="empty">–</p>` : `<ol class="list">${prof.others.map((o, i) => `<li><span>${i === 0 ? "<b>" : ""}${esc(o.label)}${i === 0 ? "</b>" : ""}</span><span class="r">${o.distance.toFixed(2)}</span></li>`).join("")}</ol>
      <p class="note gap-top-sm">Distance in standardised units; smaller is closer. Groups come from k-means on players' top 50 plays.</p>`}</div>
  </div>
  <div class="card enter"><h2>Maps like your best plays<span class="meta">${rec.error ? "" : `${rec.band[0]}–${rec.band[1]} stars · from the imported dump · not played yet`}</span></h2>
    ${rec.error ? `<p class="empty">${esc(rec.error)}</p>` : rec.maps.length ? `<table><thead><tr><th class="n">Stars</th><th>Map</th><th class="n">BPM</th><th class="n">Length</th><th class="n">AR</th><th class="n">OD</th><th class="n">Match</th></tr></thead><tbody>
      ${rec.maps.map(m => `<tr><td class="n num">${m.stars.toFixed(2)}</td>${mapCell(m)}<td class="n num">${fmtNum(m.bpm)}</td><td class="n num">${Math.floor(m.length / 60)}:${String(m.length % 60).padStart(2, "0")}</td><td class="n num">${fmtNum(m.ar, 1)}</td><td class="n num">${fmtNum(m.od, 1)}</td><td class="n num">${m.similarity.toFixed(2)}</td></tr>`).join("")}
      </tbody></table>` : `<p class="empty">No unplayed maps in that star range in the imported dump. Import a dump with <span class="kbd">osutk import-dump</span>.</p>`}</div>
  <div class="row2 enter">
    <div class="card"><h2>Star check</h2><p>The star predictor works from a map's attributes only. With the .osu file here, the exact rosu-pp number sits next to it.</p>
      <div class="calc c2 gap-top-sm"><label class="f">Map<input id="sc-map" placeholder="md5, beatmap id or .osu path"></label><label class="f">Mods<input id="sc-mods" placeholder="NM, HR, DT"></label></div>
      <button class="btn" id="sc-go">${icon("gauge")}Check</button><div id="sc-out" class="gap-top-sm"></div></div>
    <div class="card"><h2>Model card</h2><ol class="list">${info.models.map(m => `<li><div class="grow"><div>${esc(m.name)}</div><div class="faint">${esc(keyMetric(m))}</div></div><span class="r">${generated(m.source) ? '<span class="tag warn">generated</span>' : '<span class="tag">dump</span>'}<br>${(m.size / 1024).toFixed(1)} KB</span></li>`).join("")}</ol></div>
  </div>`;
  paint();
  const go = main.querySelector("#sc-go");
  go.addEventListener("click", async () => {
    const out = main.querySelector("#sc-out"); out.textContent = "Checking";
    try { const r = await api("/api/ml/stars", {map: main.querySelector("#sc-map").value.trim(), mods: main.querySelector("#sc-mods").value.trim()});
      out.innerHTML = `<ol class="list"><li><span>Predicted from attributes</span><span class="r"><b>${r.predicted.toFixed(2)}</b></span></li>
        ${r.listed != null ? `<li><span>Listed (nomod)</span><span class="r">${r.listed.toFixed(2)}</span></li>` : ""}
        ${r.mods && r.listed_with_mods_estimate ? `<li><span>Listed with mods, estimated</span><span class="r">${r.listed_with_mods_estimate.toFixed(2)}</span></li>` : ""}
        ${r.exact != null ? `<li><span>Exact (rosu-pp)</span><span class="r">${r.exact.toFixed(2)}</span></li>` : ""}</ol>`; }
    catch (e) { out.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  });
}

function keyMetric(m) {
  const x = m.metrics || {};
  if (m.kind === "stars") return `star error ±${x.mae} on ${fmtNum(x.maps_test)} held-out maps (R² ${x.r2})`;
  if (m.kind === "pp") return `pp error ${x.median_abs_pct_error}% (median) on ${fmtNum(x.scores_test)} held-out scores`;
  if (m.kind === "embedding") return x.recommender ? `hit rate@${x.recommender.k} ${(x.recommender.blend * 100).toFixed(1)}% vs ${(x.recommender.random * 100).toFixed(1)}% random` : `${x.dims} dims, ${(x.explained_variance * 100).toFixed(0)}% of variance`;
  if (m.kind === "profile") return `${x.players} players, ${x.k} groups, silhouette ${x.silhouette}`;
  if (m.kind === "nextpb") return `AUC ${x.auc} (0.5 = guessing)`;
  return "";
}

async function viewCoach() {
  const d = await api("/api/coach");
  const f = d.facts, o = d.ollama;
  main.innerHTML = page("Coach", "Your weak spots in plain words, from your own scores, replays, radar and drills") + `
  <div class="row2 enter">
    <div class="card coach-text"><h2>This week<span class="meta" id="co-src">${d.source === "rules" ? "written by fixed rules" : esc(d.source)}</span></h2>
      <div id="co-text">${d.notes.map(n => `<p>${esc(n)}</p>`).join("")}</div>
      <div class="actions gap-top">${o.enabled ? `<button class="btn primary" id="co-ask" ${o.running ? "" : "disabled"}>${icon("message")}Rephrase with ${esc(o.model)}</button>
        <span class="note">${o.running ? "runs on this computer through Ollama" : esc(o.error || "Ollama is not running")}</span>` : `<span class="note">Optional: start with <span class="kbd">osutk serve --coach-ollama</span> to let a local Ollama model rephrase this. Off by default.</span>`}</div></div>
    <div class="card"><h2>Facts used</h2><ol class="list">
      <li><span>Local plays</span><span class="r">${fmtNum(f.plays)}</span></li>
      ${f.radar ? Object.entries(f.radar).map(([k, v]) => `<li><span>Radar · ${esc(k)}</span><span class="r">${v == null ? "–" : v.toFixed(0)}</span></li>`).join("") : ""}
      ${f.weakest_pattern ? `<li><span>Weakest pattern</span><span class="r">${esc(f.weakest_pattern.kind)}s ${esc(f.weakest_pattern.bpm)} BPM</span></li>` : ""}
      ${f.latest_replay ? `<li><span>Latest replay UR</span><span class="r">${f.latest_replay.unstable_rate ?? "–"}</span></li>` : ""}
      <li><span>Tilted sessions</span><span class="r">${f.tilted_sessions ?? 0} of ${f.sessions ?? 0}</span></li>
      ${f.style ? `<li><span>Player group</span><span class="r">${esc(f.style.group)}</span></li>` : ""}</ol></div>
  </div>
  <div class="card enter"><h2>Prompt template<span class="meta">what a local model would get, with your facts filled in</span></h2><pre class="code prompt">${esc(d.prompt_template)}</pre></div>`;
  paint();
  main.querySelector("#co-ask")?.addEventListener("click", async e => {
    const b = e.currentTarget; b.disabled = true; main.querySelector("#co-src").textContent = "asking the local model";
    try { const r = await post("/api/coach/ollama", {});
      main.querySelector("#co-text").innerHTML = r.text.split(/\n{2,}/).map(p => `<p>${esc(p)}</p>`).join("");
      main.querySelector("#co-src").textContent = r.source === "rules" ? `rules (${r.fallback_reason || "fallback"})` : `${r.source.replace("ollama:", "")} on this computer`; }
    catch (err) { main.querySelector("#co-src").textContent = err.message; }
    b.disabled = false;
  });
}

let lastPool = null;
async function viewTourney() {
  main.innerHTML = page("Tournament", "Mappools and seeding from the imported dump. Nothing is posted anywhere") + `
  <div class="card enter"><h2>Mappool</h2>
    <div class="calc tz"><label class="f">Slots<input id="t-slots" value="NM5 HD3 HR3 DT4 FM2 TB1"></label><label class="f">Stars<input id="t-stars" value="5.0-5.8"></label>
      <label class="f">Seed<input id="t-seed" type="number" value="0"></label></div>
    <div class="actions"><button class="btn primary" id="t-go">${icon("trophy")}Build pool</button><span class="note">HR and DT stars are estimated with the star model, marked with *</span></div>
    <div id="t-out" class="gap-top"></div></div>
  <div class="card gap-top enter"><h2>Seeding<span class="meta">from the dump's player stats</span></h2>
    <div class="calc tz"><label class="f">Top players<input id="s-top" type="number" value="16"></label><label class="f">Country<input id="s-cc" placeholder="any"></label>
      <label class="f">Mode<select id="s-mode"><option value="0">osu!</option><option value="1" selected>taiko</option><option value="2">catch</option><option value="3">mania</option></select></label></div>
    <div class="actions"><button class="btn" id="s-go">${icon("history")}Seed</button></div><div id="s-out" class="gap-top"></div></div>`;
  paint();
  main.querySelector("#t-go").addEventListener("click", async e => {
    const b = e.currentTarget, out = main.querySelector("#t-out"); b.disabled = true; out.innerHTML = `<p class="note">Picking maps</p>`;
    try { const p = lastPool = await post("/api/tourney/pool", {slots: main.querySelector("#t-slots").value, stars: main.querySelector("#t-stars").value, seed: +main.querySelector("#t-seed").value});
      const st = p.stats;
      out.innerHTML = `<div class="pool-stats"><span><b>${st.maps}</b> maps</span><span><b>${st.total_minutes}</b> minutes</span><span><b>${st.stars_min}–${st.stars_max}</b> stars</span><span><b>${st.mappers}</b> mappers</span><span>${st.rising_within_slots ? "stars rise within each slot" : "stars don't rise in every slot"}</span></div>
        <table class="gap-top-sm"><thead><tr><th>Slot</th><th class="n">Stars</th><th>Map</th><th class="n">BPM</th><th class="n">Length</th><th class="n">CS</th><th class="n">AR</th><th class="n">OD</th></tr></thead><tbody>
        ${p.maps.map(m => `<tr><td><span class="tag ${m.mods === "NM" ? "" : "aim"}">${esc(m.slot)}</span></td><td class="n num">${m.stars.toFixed(2)}${m.stars_estimated ? "*" : ""}</td>${mapCell(m)}<td class="n num">${fmtNum(m.bpm)}</td><td class="n num">${Math.floor(m.length / 60)}:${String(m.length % 60).padStart(2, "0")}</td><td class="n num">${m.cs}</td><td class="n num">${m.ar}</td><td class="n num">${m.od}</td></tr>`).join("")}</tbody></table>
        <div class="actions gap-top-sm"><button class="btn btn-sm" id="t-json">${icon("download")}JSON</button><button class="btn btn-sm" id="t-csv">${icon("download")}CSV</button><span class="note">For a collection.db: osutk tourney pool -o pool.db</span></div>`;
      paint(out);
      out.querySelector("#t-json").addEventListener("click", () => download("pool.json", JSON.stringify(lastPool, null, 1), "application/json"));
      out.querySelector("#t-csv").addEventListener("click", () => download("pool.csv", ["slot,beatmap_id,artist,title,version,creator,stars,estimated,bpm,length"].concat(lastPool.maps.map(m => [m.slot, m.beatmap_id, m.artist, m.title, m.version, m.creator, m.stars, m.stars_estimated, m.bpm, m.length].map(v => `"${String(v).replace(/"/g, '""')}"`).join(","))).join("\n"), "text/csv"));
    } catch (err) { out.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
    b.disabled = false;
  });
  main.querySelector("#s-go").addEventListener("click", async () => {
    const out = main.querySelector("#s-out"); out.innerHTML = `<p class="note">Seeding</p>`;
    try { const r = await api("/api/tourney/seed", {top: main.querySelector("#s-top").value, country: main.querySelector("#s-cc").value.trim(), mode: main.querySelector("#s-mode").value});
      out.innerHTML = `<div class="row2 eq"><table><thead><tr><th class="n">Seed</th><th>Player</th><th class="n">pp</th><th class="n">Top 10 avg</th><th class="n">Skill</th></tr></thead><tbody>
        ${r.seeds.map(s => `<tr><td class="n num">${s.seed}</td><td>${esc(s.username || String(s.user_id))} <span class="faint">${esc(s.country || "")}</span></td><td class="n num">${fmtNum(s.pp)}</td><td class="n num">${fmtNum(s.top10_pp)}</td><td class="n num">${fmtNum(s.skill, 1)}</td></tr>`).join("")}</tbody></table>
        <div><h2>First round<span class="meta">${r.bracket_size}-player bracket</span></h2><ol class="list">${r.first_round.map(m => `<li><span>(${m.high.seed}) ${esc(m.high.username || "")}</span><span class="faint">vs</span><span>${m.low.username ? `(${m.low.seed}) ${esc(m.low.username)}` : "bye"}</span></li>`).join("")}</ol></div></div>`;
    } catch (err) { out.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
  });
}

function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], {type}));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

Object.assign(window.OSUTK_VIEWS, {insights: viewInsights, coach: viewCoach, tourney: viewTourney});
