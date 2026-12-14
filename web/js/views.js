/* ================= Widget views =================
   A view is a grid twelve columns wide of widgets, laid out on Devices and opened at #view=<id>, on any screen the
   host allows, or as the one thing a locked device shows. Each widget reads what Piquet holds and keeps itself current. */
const VW = { timers: [], edit: null, meta: null };
const VW_ROW = 64;   // one grid row, in pixels
// Each widget: what it asks for, and how it draws what came back. Theirs are the same drawings the War Room uses.
const VW_DRAW = {
  clock: async o => `<div class="vwclock" data-tzc="${esc(o.tz || "UTC")}"><span class="muted">${esc(o.label || o.tz || "UTC")}</span><b></b></div>`,
  sig: async o => sigTable(await api(`/api/signals?kind=theater&key=${encodeURIComponent(o.theater || "")}`), "h4"),
  unusual: async () => sigAllHtml(await api("/api/signals")),
  map: async o => { const m = await api(`/api/theatermap?src=${encodeURIComponent(o.src || "")}&kind=all`); return m.svg ? `<div class="vwmap">${tzStrip(m.clocks)}${m.svg}</div>` : `<p class="small muted">No map</p>`; },
  events: async () => { const d = await api("/api/picture?lvl=1&hours=24"); const xs = (d.clusters || []).slice(0, 12);
    return `<h4>Flash and Immediate <span class="muted">last 24h</span></h4>` + (xs.length ? `<div class="list">${xs.map(r => `<div class="li" data-ev="${esc(r.id)}" role="button" tabindex="0"><span class="dot ${esc(r.level)}"></span> <span class="lt">${esc(r.headline)}</span><div class="lm">${esc(r.headline_source || "")} · ${n(r.n_sources)} outlets</div></div>`).join("")}</div>` : `<p class="small muted">None.</p>`); },
  pla: async () => plaHtml(await api("/api/pla")),
  air: async o => airHtml(await api(`/api/aircraft?kind=${encodeURIComponent(o.kind || "theater")}&key=${encodeURIComponent(o.key || "")}`), false),
  ioda: async o => iodaHtml(await api(`/api/outages?kind=${encodeURIComponent(o.kind || "theater")}&key=${encodeURIComponent(o.key || "")}`)),
  hum: async o => humHtml(await api(`/api/displaced?kind=${encodeURIComponent(o.kind || "theater")}&key=${encodeURIComponent(o.key || "")}`)),
  unsc: async o => unscHtml(await api(`/api/unsc?kind=${encodeURIComponent(o.kind || "theater")}&key=${encodeURIComponent(o.key || "")}`)),
  adv: async o => advHtml(await api(`/api/advisories?kind=${encodeURIComponent(o.kind || "theater")}&key=${encodeURIComponent(o.key || "")}`)),
  actors: async o => actorsHtml(await api(`/api/actors?id=${encodeURIComponent(o.theater || "")}`)),
  note: async o => `<div class="vwnote">${esc(o.text || "")}</div>`,
  stack: async o => swWidgetHtml(await api("/api/stack/widget"), o.look || "m"),
  // Infographics: the picked ones, or every one of the picked theaters and kinds, one at a time, turning every few seconds.
  gfx: async o => { const q = new URLSearchParams(); ["theaters", "kinds", "ids"].forEach(k => { if (o[k]) q.set(k, o[k]); });
    const d = await api("/api/gfxcycle?" + q); const ids = d.graphics.map(g => g.id);
    return ids.length ? `<div class="vwgfx" data-ids="${esc(ids.join(","))}" data-every="${Math.max(5, +o.every || 20)}"></div>` : `<p class="small muted">No infographics yet.</p>`; },
};
// How often each refreshes, in seconds (a clock ticks with every other clock).
const VW_EVERY = { gfx: 1800, sig: 300, unusual: 300, map: 900, events: 120, pla: 1800, air: 300, ioda: 600, adv: 3600, unsc: 3600, hum: 3600, actors: 3600, stack: 300 };
function vwStop() { VW.timers.forEach(clearInterval); VW.timers = []; }
async function vwWidget(el, w) {
  try { el.querySelector(".vwb").innerHTML = (await (VW_DRAW[w.type] || VW_DRAW.note)(w.opts || {})) || `<p class="small muted">Nothing here yet.</p>`; }
  catch (e) { el.querySelector(".vwb").innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
  tzTick();
  const g = el.querySelector(".vwgfx"); if (g) vwGfx(el, g);
}
// Turns the Infographics widget: the next drawing every few seconds (one alone stays), fetched as it comes.
function vwGfx(el, box) {
  clearInterval(el._gfxT);
  const ids = box.dataset.ids.split(","); let i = 0;
  const show = async () => { if (document.hidden || !box.isConnected) return; const id = ids[i++ % ids.length];
    try { box.innerHTML = gfxFit(await api(`/api/gfxcycle/svg?id=${encodeURIComponent(id)}`)); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; } };
  show();
  if (ids.length > 1) { el._gfxT = setInterval(() => { if (!box.isConnected) { clearInterval(el._gfxT); return; } show(); }, +box.dataset.every * 1000); VW.timers.push(el._gfxT); }
}
// Draws a view into an element: its grid, then each widget, each refreshed on its own.
function vwDraw(box, v, live = true) {
  if (live) vwStop();
  box.innerHTML = `<div class="vwgrid" style="--vwrow:${VW_ROW}px">${(v.widgets || []).map(w => `<section class="vww" data-vw="${esc(w.id)}" style="grid-column:span ${w.w};grid-row:span ${w.h}"><div class="vwb">${typeof loaderHtml === "function" ? loaderHtml() : ""}</div></section>`).join("") || `<p class="empty">No widgets yet.</p>`}</div>`;
  for (const w of v.widgets || []) {
    const el = box.querySelector(`[data-vw="${CSS.escape(w.id)}"]`); if (!el) continue;
    vwWidget(el, w);
    if (live && VW_EVERY[w.type]) VW.timers.push(setInterval(() => { if (!document.hidden && el.isConnected) vwWidget(el, w); }, VW_EVERY[w.type] * 1000));
  }
}
// #view=<id>: the view on its own page.
async function loadView(id) {
  const box = $("#v-view");
  let v; try { v = await api(`/api/view?id=${encodeURIComponent(id)}`); } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  if (typeof TITLES !== "undefined") { TITLES["view=" + id] = ["Widget view", v.name]; setCrumb("view=" + id); }
  box.innerHTML = `<div class="vwpage"></div>`;
  vwDraw(box.querySelector(".vwpage"), v);
}
addEventListener("hashchange", () => { if (!location.hash.startsWith("#view=")) vwStop(); });

/* ----- On Devices: the views, made new or from a preset, laid out widget by widget ----- */
async function dvViews() {
  const box = $("#dvviews"); if (!box) return;
  try { VW.meta = await api("/api/views"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const M = VW.meta;
  box.innerHTML = `<h2>Widget views</h2>
    ${M.views.length ? `<div class="list">${M.views.map(v => `<div class="li row"><span class="lt"><b>${esc(v.name)}</b> <span class="small muted">${n(v.widgets.length)} widget${v.widgets.length === 1 ? "" : "s"}</span></span><span class="spacer"></span>
      <a class="small" href="#view=${esc(v.id)}">Open</a><button type="button" class="small" data-vwedit="${esc(v.id)}">Edit</button>${dpBtn({ kind: "view", ref: v.id, title: v.name })}<button type="button" class="small ghost" data-vwdel="${esc(v.id)}">Delete</button></div>`).join("")}</div>` : `<p class="small muted">None yet.</p>`}
    <div class="row"><select id="vwfrom" aria-label="Start from"><option value="">Blank</option>${M.presets.map(p => `<option value="${esc(p.id)}">Preset: ${esc(p.name)}</option>`).join("")}</select><button type="button" id="vwnew">New view</button></div>
    <div id="vwed"></div>`;
}
$("#dvviews").addEventListener("click", async e => {
  const t = e.target.closest("button"); if (!t) return;
  const M = VW.meta;
  if (t.id === "vwnew") { const p = M.presets.find(x => x.id === $("#vwfrom").value);
    VW.edit = { id: "", name: p ? p.name : "New view", widgets: (p ? p.widgets : []).map((w, i) => ({ id: "w" + i + Date.now().toString(36), opts: {}, ...w })) }; vwEditor(); return; }
  if (t.dataset.vwedit) { VW.edit = JSON.parse(JSON.stringify(M.views.find(v => v.id === t.dataset.vwedit))); vwEditor(); return; }
  if (t.dataset.vwdel) { if (!await confirmDo("Delete this view?", "<p>A device locked to it is unlocked.</p>", "Delete")) return; await post("/api/views/delete", { id: t.dataset.vwdel }); dvViews(); loadConns(); return; }
});
// The editor: the view's name, each widget with its size and what it shows, its place in the order, and a preview.
function vwEditor() {
  const E = VW.edit, M = VW.meta, box = $("#vwed");
  const sel = (k, v, opts) => `<select data-vwo="${k}">${opts.map(([a, b]) => `<option value="${esc(a)}"${a === v ? " selected" : ""}>${esc(b)}</option>`).join("")}</select>`;
  const th = M.theaters.map(t => [t.id, t.name]), places = [...M.theaters.map(t => ["theater|" + t.id, t.name]), ...M.commands.map(c => ["command|" + c.id, c.name])];
  const maps = [...M.theaters.map(t => ["w:" + t.id, t.name]), ...M.commands.map(c => ["c:" + c.id, c.name])];
  const opts = w => { const o = w.opts || {};
    if (w.type === "clock") return `<label>Label<input data-vwo="label" value="${esc(o.label || "")}"></label><label>Time zone<input data-vwo="tz" value="${esc(o.tz || "UTC")}" placeholder="Europe/Kyiv"></label>`;
    if (w.type === "sig" || w.type === "actors") return `<label>Theater${sel("theater", o.theater, th)}</label>`;
    if (w.type === "map") return `<label>Map${sel("src", o.src, maps)}</label>`;
    if (w.type === "stack") return `<label>Look${sel("look", o.look || "m", [["s", "Small"], ["m", "Medium"], ["l", "Large"], ["board", "Board"]])}</label>`;
    if (["air", "ioda", "adv", "unsc", "hum"].includes(w.type)) return `<label>Where${sel("place", `${o.kind || "theater"}|${o.key || ""}`, places)}</label>`;
    if (w.type === "gfx") { const on = k => (o[k] || "").split(",").filter(Boolean), T = on("theaters"), K = on("kinds"), I = on("ids");
      const G = (VW.gfx || []).filter(g => !T.length || T.includes(g.theater));
      const OW = [...new Map((VW.gfx || []).filter(g => /^[cg]:/.test(g.theater)).map(g => [g.theater, g.theater_name])).entries()];
      return `<div class="vwchk"><b class="small">Theaters</b>${M.theaters.map(t => `<label class="small"><input type="checkbox" data-vwchk="theaters" value="${esc(t.id)}"${T.includes(t.id) ? " checked" : ""}> ${esc(t.name)}</label>`).join("")}</div>
        ${OW.length ? `<div class="vwchk"><b class="small">Commands and groups</b>${OW.map(([id, nm]) => `<label class="small"><input type="checkbox" data-vwchk="theaters" value="${esc(id)}"${T.includes(id) ? " checked" : ""}> ${esc(nm)}</label>`).join("")}</div>` : ""}
        <div class="vwchk"><b class="small">Kinds</b>${Object.entries(VW.gfxKinds || {}).map(([k, l]) => `<label class="small"><input type="checkbox" data-vwchk="kinds" value="${esc(k)}"${K.includes(k) ? " checked" : ""}> ${esc(l)}</label>`).join("")}</div>
        <div class="vwchk vwchkl"><b class="small">Only these</b>${VW.gfx ? G.map(g => `<label class="small"><input type="checkbox" data-vwchk="ids" value="${esc(g.id)}"${I.includes(g.id) ? " checked" : ""}> ${esc(g.title)}</label>`).join("") || `<span class="small muted">None yet</span>` : (typeof loaderHtml === "function" ? loaderHtml() : "")}</div>
        <label>Turn every${sel("every", o.every || "20", [["10", "10 seconds"], ["20", "20 seconds"], ["30", "30 seconds"], ["60", "1 minute"], ["120", "2 minutes"], ["300", "5 minutes"]])}</label>`; }
    if (w.type === "note") return `<label>Text<textarea data-vwo="text" rows="2">${esc(o.text || "")}</textarea></label>`;
    return ""; };
  box.innerHTML = `<div class="panel vwedp"><div class="form"><label>Name<input id="vwname" maxlength="60" value="${esc(E.name)}"></label></div>
    <div class="list">${E.widgets.map((w, i) => `<div class="li vwrow" data-vwi="${i}"><div class="row"><b>${esc(M.types[w.type])}</b><span class="spacer"></span>
      <label class="small">Wide <select data-vws="w">${[...Array(12)].map((_, k) => `<option${k + 1 === w.w ? " selected" : ""}>${k + 1}</option>`).join("")}</select></label>
      <label class="small">Tall <select data-vws="h">${[...Array(10)].map((_, k) => `<option${k + 1 === w.h ? " selected" : ""}>${k + 1}</option>`).join("")}</select></label>
      <button type="button" class="ghost small" data-vwup="${i}" aria-label="Earlier">↑</button><button type="button" class="ghost small" data-vwdn="${i}" aria-label="Later">↓</button><button type="button" class="ghost small" data-vwx="${i}" aria-label="Remove">✕</button></div>
      <div class="form vwopts">${opts(w)}</div></div>`).join("")}</div>
    <div class="row"><select id="vwadd" aria-label="Add a widget"><option value="">Add a widget…</option>${Object.entries(M.types).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>
      <span class="spacer"></span><button type="button" id="vwcancel" class="ghost">Close</button><button type="button" class="primary" id="vwsave">Save view</button></div>
    <h3>Preview</h3><div id="vwprev" class="vwprev"></div></div>`;
  vwDraw($("#vwprev"), E, false);
  if (E.widgets.some(w => w.type === "gfx") && !VW.gfx) Promise.all([api("/api/gfxcycle"), api("/api/gfxcycle?kinds=encyclopedia").catch(() => ({ graphics: [] }))]).then(([d, e]) => {
    const seen = new Set(d.graphics.map(g => g.id)); VW.gfx = d.graphics.concat(e.graphics.filter(g => !seen.has(g.id))); VW.gfxKinds = d.kinds; if (VW.edit) vwEditor(); }).catch(() => {});
}
$("#dvviews").addEventListener("change", e => {
  const E = VW.edit; if (!E) return;
  const t = e.target, row = t.closest("[data-vwi]"), w = row ? E.widgets[+row.dataset.vwi] : null;
  if (t.id === "vwadd" && t.value) { const def = { sig: { theater: VW.meta.theaters[0]?.id }, actors: { theater: VW.meta.theaters[0]?.id }, map: { src: "w:" + (VW.meta.theaters[0]?.id || "") }, clock: { tz: "UTC", label: "UTC" },
      air: { kind: "theater", key: VW.meta.theaters[0]?.id }, ioda: { kind: "theater", key: VW.meta.theaters[0]?.id }, adv: { kind: "theater", key: VW.meta.theaters[0]?.id }, unsc: { kind: "theater", key: VW.meta.theaters[0]?.id }, hum: { kind: "theater", key: VW.meta.theaters[0]?.id } }[t.value] || {};
    E.widgets.push({ id: "w" + Date.now().toString(36), type: t.value, w: t.value === "map" || t.value === "gfx" ? 8 : 4, h: t.value === "clock" ? 2 : t.value === "gfx" ? 6 : 4, opts: def }); vwEditor(); return; }
  if (!w) return;
  if (t.dataset.vws) { w[t.dataset.vws] = +t.value; vwEditor(); return; }
  if (t.dataset.vwchk) { w.opts = { ...w.opts, [t.dataset.vwchk]: [...row.querySelectorAll(`[data-vwchk="${t.dataset.vwchk}"]:checked`)].map(x => x.value).join(",") }; vwEditor(); return; }
  if (t.dataset.vwo === "place") { const [kind, key] = t.value.split("|"); w.opts = { ...w.opts, kind, key }; vwEditor(); return; }
  if (t.dataset.vwo) { w.opts = { ...w.opts, [t.dataset.vwo]: t.value }; vwEditor(); }
});
$("#dvviews").addEventListener("input", e => { if (e.target.id === "vwname" && VW.edit) VW.edit.name = e.target.value; });
$("#dvviews").addEventListener("click", async e => {
  const t = e.target.closest("button"); const E = VW.edit; if (!t || !E) return;
  const swap = (i, j) => { if (j < 0 || j >= E.widgets.length) return; [E.widgets[i], E.widgets[j]] = [E.widgets[j], E.widgets[i]]; vwEditor(); };
  if (t.dataset.vwup) swap(+t.dataset.vwup, +t.dataset.vwup - 1);
  else if (t.dataset.vwdn) swap(+t.dataset.vwdn, +t.dataset.vwdn + 1);
  else if (t.dataset.vwx) { E.widgets.splice(+t.dataset.vwx, 1); vwEditor(); }
  else if (t.id === "vwcancel") { VW.edit = null; $("#vwed").innerHTML = ""; }
  else if (t.id === "vwsave") { try { const v = await post("/api/views/save", E); VW.edit = null; toast(`Saved: ${v.name}`); dvViews(); loadConns(); } catch (err) { toast(err.message); } }
});
