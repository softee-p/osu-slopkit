"use strict";
// Phase 3a views: library tools, collections, sharing, tosu status. Every write is a dry run first; the apply step is a second click.

Object.assign(ICONS, {
  folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
  share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.59 13.51 6.83 3.98"/><path d="m15.41 6.51-6.82 3.98"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
  archive: '<rect width="20" height="5" x="2" y="3" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
  radio: '<path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9"/><path d="M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5"/><circle cx="12" cy="12" r="2"/><path d="M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5"/><path d="M19.1 4.9C23 8.8 23 15.1 19.1 19"/>',
});

const size = n => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`;
const base = p => String(p).split(/[\\/]/).pop();
const rel = (p, root) => String(p).startsWith(root) ? String(p).slice(root.length).replace(/^[\\/]/, "") : String(p);

function previewList(res, root) {
  if (!res.items.length) return `<p class="empty">Nothing to move.</p>`;
  return `<ol class="list files">${res.items.slice(0, 30).map(it => `<li><div class="grow"><div class="mono-sm">${esc(rel(it.from, root))}</div><div class="faint">${esc(it.reason)} · ${size(it.size)}</div></div></li>`).join("")}
    ${res.items.length > 30 ? `<li class="faint">and ${res.items.length - 30} more</li>` : ""}</ol>`;
}

// One "preview, then apply" flow for cleanup, strip and undo.
function twoStep(btn, out, root, call, render, applyLabel) {
  btn.addEventListener("click", async () => {
    btn.disabled = true; out.innerHTML = `<p class="note">Checking</p>`;
    try {
      const res = await call(false);
      out.innerHTML = render(res) + (res.files || res.restore || res.changes?.length ? `<div class="actions gap-top-sm"><button class="btn primary btn-sm" data-apply>${icon("archive")}${applyLabel(res)}</button><span class="note">Dry run so far: nothing has changed.</span></div>` : "");
      out.querySelector("[data-apply]")?.addEventListener("click", async e => {
        e.currentTarget.disabled = true;
        try { const done = await call(true); out.innerHTML = `<p class="ok">${done.restore != null ? `Restored ${done.restore} files` : done.files != null ? `Moved ${done.files} files to ${esc(done.batch)}` : "Wrote collection.db (backup made first)"}</p>`; setTimeout(viewLibrary, 900); }
        catch (err) { out.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
      });
    } catch (err) { out.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
    btn.disabled = false;
  });
}

async function viewLibrary() {
  let r;
  try { r = await api("/api/library"); } catch (e) { main.innerHTML = page("Songs and collections", "") + emptyLocal(); return; }
  const cols = await api("/api/collections");
  const root = r.osu_dir, d = r.duplicates;
  const redundant = d.same_set.flatMap(g => g.folders.filter(f => f.redundant));
  main.innerHTML = page("Songs and collections", `${esc(r.songs)} · every change is a dry run first, and moved files can be put back`) + `
  <div class="stats enter">
    <div class="card stat"><div class="label">Set folders</div><div class="value">${fmtNum(r.sets)}</div><div class="sub">${fmtNum(r.maps)} difficulties</div></div>
    <div class="card stat"><div class="label">Duplicates</div><div class="value">${d.same_md5.length + d.same_set.length}</div><div class="sub">${redundant.length} folder${redundant.length === 1 ? "" : "s"} safe to remove</div></div>
    <div class="card stat"><div class="label">Broken</div><div class="value">${r.broken.length}</div><div class="sub">${r.missing_media.length} missing a background or video</div></div>
    <div class="card stat"><div class="label">Backgrounds and videos</div><div class="value">${size(r.media.background_bytes + r.media.video_bytes).replace(" ", ' <span class="unit">')}</span></div><div class="sub">${r.media.backgrounds} images · ${r.media.videos} videos</div></div>
  </div>
  <div class="row2 eq enter">
    <div class="card"><h2>Duplicates<span class="meta">same .osu file, or the same set in more than one folder</span></h2>
      ${d.same_set.length || d.same_md5.length ? `<table><thead><tr><th>Folder</th><th class="n">Difficulties</th><th class="n">Size</th><th></th></tr></thead><tbody>
      ${d.same_set.map(g => g.folders.map(f => `<tr><td>${esc(base(f.folder))}</td><td class="n num">${f.osu_files}</td><td class="n num">${size(f.size)}</td><td class="n">${f.keep ? `<span class="tag">keep</span>` : f.redundant ? `<span class="tag aim">redundant</span>` : `<span class="tag warn">other diffs</span>`}</td></tr>`).join("")).join("")}
      </tbody></table>
      ${d.same_md5.filter(x => !d.same_set.some(g => g.folders.length >= x.paths.length)).map(x => `<p class="note">${esc(x.md5.slice(0, 8))}: ${x.paths.map(p => esc(rel(p, root))).join(", ")}</p>`).join("")}`
      : `<p class="empty">No duplicates.</p>`}</div>
    <div class="card"><h2>Broken maps</h2>
      ${r.broken.length + r.missing_media.length ? `<ol class="list">${[...r.broken.map(b => [b, true]), ...r.missing_media.map(b => [b, false])].map(([b, hard]) => `<li><div class="grow"><div>${esc(base(b.path.replace(/[\\/][^\\/]*$/, "")))}</div><div class="faint">${esc(b.problems.join("; "))}</div></div>${hard ? `<span class="tag warn">broken</span>` : `<span class="tag">media</span>`}</li>`).join("")}</ol>`
      : `<p class="empty">Every map parses and has its audio.</p>`}</div>
  </div>
  <div class="row2 eq enter">
    <div class="card"><h2>Clean up Songs<span class="meta">${r.empty_folders.length} empty folders · ${redundant.length} redundant</span></h2>
      <p>Moves empty folders and redundant duplicate folders into <span class="kbd">osutk quarantine</span> inside your osu! folder. Nothing is deleted, and <b>Undo</b> below puts it all back.</p>
      <label class="check gap-top-sm"><input type="checkbox" id="c-broken"> Also move unparsable .osu files</label>
      <div class="actions gap-top-sm"><button class="btn" id="c-go">${icon("search")}Preview cleanup</button></div><div id="c-out" class="gap-top-sm"></div></div>
    <div class="card"><h2>Remove backgrounds or videos</h2>
      <p>Moves the files to quarantine, so maps load without them. Use the filter to touch only some set folders.</p>
      <div class="calc c2 gap-top-sm"><label class="check"><input type="checkbox" id="s-bg" checked> Backgrounds</label><label class="check"><input type="checkbox" id="s-vid" checked> Videos</label></div>
      <label class="f gap-top-sm">Only folders containing<input id="s-match" placeholder="any folder"></label>
      <div class="actions gap-top-sm"><button class="btn" id="s-go">${icon("search")}Preview</button></div><div id="s-out" class="gap-top-sm"></div></div>
  </div>
  <div class="row2 enter">
    <div class="card"><h2>Collections<span class="meta">${esc(base(cols.file))}</span></h2>
      ${cols.collections.length ? `<table><thead><tr><th>Name</th><th class="n">Maps</th><th class="n">Not in Songs</th></tr></thead><tbody>${cols.collections.map(c => `<tr><td>${esc(c.name)}</td><td class="n num">${c.count}</td><td class="n num">${c.missing || "–"}</td></tr>`).join("")}</tbody></table>` : `<p class="empty">No collections yet.</p>`}
      <div class="calc c2 gap-top"><label class="f">Change<select id="k-op"><option value="create">Create</option><option value="rename">Rename</option><option value="add">Add maps</option><option value="remove">Remove maps</option><option value="merge">Merge into</option><option value="delete">Delete</option></select></label>
        <label class="f">Collection<input id="k-name" list="k-names" placeholder="name"></label></div>
      <datalist id="k-names">${cols.collections.map(c => `<option value="${esc(c.name)}">`).join("")}</datalist>
      <label class="f gap-top-sm" id="k-extra-l"><span id="k-extra-t">Maps</span><input id="k-extra" placeholder="md5, beatmap id or .osu path, comma separated"></label>
      <div class="actions gap-top-sm"><button class="btn" id="k-go">${icon("search")}Preview change</button></div><div id="k-out" class="gap-top-sm"></div>
      <p class="note gap-top-sm">collection.db is backed up to <span class="kbd">osutk backups</span> before every write. Close osu! first, or it may save its own copy over the change.</p></div>
    <div class="card"><h2>Quarantine<span class="meta">${r.backups.length} database backups</span></h2>
      ${r.quarantine.length ? `<ol class="list">${r.quarantine.map(b => `<li><div class="grow"><div>${esc(b.batch)}</div><div class="faint">${b.files} file${b.files === 1 ? "" : "s"} · ${size(b.bytes)}${b.undone_at ? " · undone" : ""}</div></div>${b.undone_at ? "" : `<button class="btn btn-sm" data-undo="${esc(b.batch)}">${icon("undo")}Undo</button>`}</li>`).join("")}</ol><div id="u-out" class="gap-top-sm"></div>`
      : `<p class="empty">Nothing in quarantine.</p>`}</div>
  </div>`;
  paint();
  twoStep(main.querySelector("#c-go"), main.querySelector("#c-out"), root,
    apply => post("/api/library/cleanup", {apply, broken: main.querySelector("#c-broken").checked}),
    res => previewList(res, root), res => `Move ${res.files} files (${size(res.bytes)})`);
  twoStep(main.querySelector("#s-go"), main.querySelector("#s-out"), root,
    apply => post("/api/library/strip", {apply, backgrounds: main.querySelector("#s-bg").checked, videos: main.querySelector("#s-vid").checked, match: main.querySelector("#s-match").value.trim()}),
    res => previewList(res, root), res => `Move ${res.files} files (${size(res.bytes)})`);
  main.querySelectorAll("[data-undo]").forEach(b => twoStep(b, main.querySelector("#u-out"), root,
    apply => post("/api/library/undo", {batch: b.dataset.undo, apply}),
    res => `<p>${res.restore} files go back to where they were.${res.conflicts.length ? ` ${res.conflicts.length} stay in quarantine because something else is at their old place now.` : ""}</p>`,
    res => `Restore ${res.restore} files`));
  const op = main.querySelector("#k-op"), extraL = main.querySelector("#k-extra-l"), extraT = main.querySelector("#k-extra-t"), extra = main.querySelector("#k-extra");
  const sync = () => { const v = op.value; extraL.hidden = v === "delete";
    extraT.textContent = v === "rename" ? "New name" : v === "merge" ? "Collections to merge in" : "Maps";
    extra.placeholder = v === "rename" ? "new name" : v === "merge" ? "names, comma separated" : "md5, beatmap id or .osu path, comma separated"; };
  op.addEventListener("change", sync); sync();
  const body = apply => { const v = op.value, name = main.querySelector("#k-name").value.trim(), list = extra.value.split(",").map(s => s.trim()).filter(Boolean);
    const b = {op: v, apply};
    if (v === "merge") Object.assign(b, {names: list, into: name}); else b.name = name;
    if (v === "rename") b.new = extra.value.trim();
    if (["create", "add", "remove"].includes(v)) b.maps = list;
    return b; };
  twoStep(main.querySelector("#k-go"), main.querySelector("#k-out"), root, apply => post("/api/collections", body(apply)),
    res => res.changes.length ? `<ol class="list">${res.changes.map(c => `<li><span>${esc(c.name)}</span><span class="r">${c.before == null ? "new" : c.before + " maps"} → ${c.after == null ? "deleted" : c.after + " maps"}</span></li>`).join("")}</ol>` : `<p class="empty">No change.</p>`,
    () => "Write collection.db");
}

const CARD_KINDS = [["session", "Session", "Your latest session: plays, accuracy, best pp, accuracy per play"], ["pb", "Personal best", "Your latest new best on a map"],
  ["radar", "Skill radar", "Aim, speed, accuracy, stamina and consistency"], ["replay", "Replay summary", "Unstable rate, mean error, aim and tap misses"]];

async function viewShare() {
  const info = await api("/api/share/info");
  const ok = {session: info.sessions > 0, pb: info.pbs > 0, radar: true, replay: info.replays.length > 0};
  main.innerHTML = page("Share", "Cards and a profile site, made on this computer. Nothing is uploaded; you decide where they go.") + `
  <div class="cards-grid enter">${CARD_KINDS.map(([k, t, s]) => `<div class="card share-card"><h2>${t}<span class="meta">${s}</span></h2>
    ${ok[k] ? `<img class="card-preview" alt="${t} card" src="/api/share/card.svg?kind=${k}" width="1200" height="630">
    <div class="actions gap-top-sm"><a class="btn btn-sm" download="${k}-card.svg" href="/api/share/card.svg?kind=${k}">${icon("download")}SVG</a>${info.png ? `<a class="btn btn-sm" download="${k}-card.png" href="/api/share/card.png?kind=${k}">${icon("download")}PNG</a>` : `<span class="note">PNG needs Pillow (pip install "osu-toolkit[cards]")</span>`}</div>`
    : `<p class="empty">${k === "replay" ? "No analysed replays yet." : k === "pb" ? "No personal bests yet: a best needs two plays on the same map." : "No sessions yet."}</p>`}</div>`).join("")}</div>
  <div class="card gap-top enter"><h2>Profile site</h2>
    <p>Five static pages (profile, plays, sessions, replays, cards) with the cards as files. No scripts, no fonts or images from the internet, so it opens offline and you can host it anywhere.</p>
    <div class="actions gap-top-sm"><button class="btn primary" id="site-go">${icon("folder")}Write the site</button><span class="note">into ${esc(info.share_dir)}</span></div><p class="note gap-top-sm" id="site-out"></p></div>`;
  paint();
  const btn = main.querySelector("#site-go");
  btn.addEventListener("click", async () => { btn.disabled = true; const out = main.querySelector("#site-out"); out.textContent = "Writing";
    try { const r = await post("/api/share/site", {}); out.innerHTML = `Wrote ${r.pages.length} pages and ${r.cards.length} card files. Open <span class="kbd">${esc(r.folder)}/index.html</span>`; }
    catch (e) { out.textContent = e.message; }
    btn.disabled = false; });
}

async function viewOverlay3() {
  const url = `${location.origin}/overlay`;
  const live = await api("/api/overlay/live");
  const st = !live.enabled ? ["off", "Off", "Start with osutk serve --tosu to use it"] : live.connected ? ["on", "Connected", `${live.messages} updates · ${esc(live.url)}`] : ["wait", "Waiting for tosu", esc(live.error || live.url)];
  main.innerHTML = page("Stream overlay", "Your last play and session from local files, or live data from tosu if you run it") + `
  <div class="row2 enter"><div class="card"><h2>Preview</h2><iframe class="overlay-frame" src="/overlay" title="Overlay preview"></iframe></div>
  <div class="card"><h2>Add to OBS</h2><ol class="list">
    <li><span>1. Add a Browser source</span></li><li><span>2. Paste the address</span></li><li><span>3. Size 420 × 140</span></li></ol>
    <div class="code gap-top-sm">${esc(url)}</div>
    <p class="note gap-top-sm">Updates every 3 seconds from your scores.db while <span class="kbd">osutk serve</span> runs. osu! stable saves a score when a play ends.</p></div></div>
  <div class="row2 enter"><div class="card"><h2>Live data from tosu<span class="meta">optional</span></h2>
    <div class="live-state ${st[0]}"><span class="pip"></span><b>${st[1]}</b><span class="faint">${st[2]}</span></div>
    ${live.connected && live.live ? `<div class="live-figs gap-top-sm">${[["Accuracy", live.live.play.accuracy != null ? live.live.play.accuracy.toFixed(2) + "%" : "–"], ["Combo", (live.live.play.combo ?? "–") + "x"], ["pp", live.live.play.pp != null ? live.live.play.pp.toFixed(0) : "–"], ["Misses", live.live.play.misses ?? "–"]].map(([k, v]) => `<div><div class="label">${k}</div><div class="v num">${v}</div></div>`).join("")}</div>
      <p class="note gap-top-sm">${esc(live.live.map.artist || "")} - ${esc(live.live.map.title || "")} [${esc(live.live.map.version || "")}] · ${esc(live.live.state_name || "")}</p>` : ""}
    <p class="note gap-top-sm">tosu is a separate open-source program that you install and run yourself. osu-toolkit only listens to its WebSocket on 127.0.0.1 and never reads game memory itself.</p></div>
  <div class="card"><h2>How to turn it on</h2><ol class="list"><li><span>1. Install and start tosu</span></li><li><span>2. Run <span class="kbd">osutk serve --tosu</span></span></li><li><span>3. The overlay switches to live figures while you play</span></li></ol>
    <p class="note gap-top-sm">Default address ws://127.0.0.1:24050/websocket/v2. Only addresses on this computer are accepted.</p></div></div>`;
  paint();
}

Object.assign(window.OSUTK_VIEWS, {library: viewLibrary, share: viewShare, overlay: viewOverlay3});
