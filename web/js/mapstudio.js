/* ================= Maps: your own maps (map studio) =================
   The list of kept maps, and the editor: the full map with every base map (Street, Dark, Night, Topo, Satellite), Go to
   (a place by name, MGRS or coordinates), and Crop: a box in the paper's shape (Letter or A4, portrait or landscape,
   or Screen), moved and sized over the map, then the map locks to it so what you see is what prints. Saved on Piquet.
   Only the host and profiles given "Make maps" reach this page. */
const MS = { list: null, m: null, ml: null, mode: "", dirty: false, rect: null, q: 0 };
const MS_PAPER = { "letter-p": 8.5 / 11, "letter-l": 11 / 8.5, "a4-p": 8.27 / 11.69, "a4-l": 11.69 / 8.27, "screen": 16 / 9 };
const MS_PAPERS = [["letter-l", "Letter, landscape"], ["letter-p", "Letter, portrait"], ["a4-l", "A4, landscape"], ["a4-p", "A4, portrait"], ["screen", "Screen"]];

// Your drawings are your own work: whole (100%) unless you move this map's Marks slider (kept per map on this device).
// Their words (labels, text, a front's name) always stay whole.
const msMarksOf = id => { try { const v = localStorage.getItem("piquet.marks:ms:" + (id || "new")); if (v) return +v; } catch (_) {} return 100; };
function msMarks(ml = MS.ml) {
  if (!ml || !ml.getLayer || !MS.m) return; const k = msMarksOf(MS.m.id) / 100;
  const set = (id, prop, base) => { try { if (ml.getLayer(id)) ml.setPaintProperty(id, prop, +(base * k).toFixed(3)); } catch (_) {} };
  set("md-fill", "fill-opacity", .22); set("md-nogo", "fill-opacity", .16); set("md-edge", "line-opacity", 1); set("md-nogo-edge", "line-opacity", 1); set("md-line", "line-opacity", 1);
  set("md-dash", "line-opacity", 1); set("md-front", "line-opacity", 1); set("md-head", "fill-opacity", 1); set("md-mark", "icon-opacity", 1); set("md-arrow", "text-opacity", 1); set("md-front-teeth", "text-opacity", 1);
}
document.addEventListener("input", e => { if (e.target.id !== "msmk" || !MS.m) return;
  try { localStorage.setItem("piquet.marks:ms:" + (MS.m.id || "new"), e.target.value); } catch (_) {} msMarks(); });
async function loadMaps() {
  // "#maps=<id>&gfx=<graphic>": a graphic's map, opened from the graphic's editor; its bar has Return to infographic.
  const v = location.hash.slice(1), q = v.startsWith("maps=") ? v.slice(5).split("&") : [""], id = q[0];
  MS.gfx = (q.find(x => x.startsWith("gfx=")) || "").slice(4).replace(/[^\w]/g, "");
  if (MS.ml && (!id || (MS.m && id !== (MS.m.id || "new")))) {
    // Leaving a map with changes not saved has already asked (edGuard, before the page changed).
    msClose(); }
  if (id) return msEdit(id === "new" ? null : id);
  let d; try { d = await api("/api/maps"); } catch (e) { $("#v-maps").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  MS.list = d;
  const card = m => `<div class="mscard">
      <a class="msthumb" href="#maps=${esc(m.id)}" aria-label="Open ${esc(m.title)}">${m.thumb ? `<img src="/api/maps/thumb?id=${esc(m.id)}&v=${Math.round(m.updated || 0)}" alt="" loading="lazy">` : `<span>${ICON.map}</span>`}</a>
      <div class="mscb"><a class="lt" href="#maps=${esc(m.id)}">${esc(m.title)}</a>${starBtn("map", m.id, m.title, true)}
        <div class="lm">${esc(d.papers[m.paper] || m.paper)} · ${m.crop ? "cropped" : "not cropped yet"} · ${n(m.n)} mark${m.n === 1 ? "" : "s"}${m.pages ? ` · book of ${n(m.pages)} pages` : ""} · ${n(m.kb)} KB</div><div class="lm">Saved ${posted(m.updated)}</div>
        <div class="row small"><button type="button" class="small" data-msopen="${esc(m.id)}">Open in Studio</button><button type="button" class="small" data-msren="${esc(m.id)}" data-mst="${esc(m.title)}">Rename</button><button type="button" class="small" data-msdup="${esc(m.id)}">Duplicate</button>${dpBtn({ kind: "map", ref: m.id, title: m.title })}<span class="spacer"></span><button type="button" class="small danger" data-msdel="${esc(m.id)}" data-mst="${esc(m.title)}">Delete</button></div></div></div>`;
  const M = d.maps;
  $("#v-maps").innerHTML = `<div class="vhead"><div><h1>Maps</h1></div><span class="spacer"></span>${M.length ? `<button type="button" id="msbrowse">Open a map…</button>` : ""}<button type="button" class="primary" id="msnew">New map</button></div>
    <div class="msl">${dashGrid([
      dashGlance([{ v: n(M.length), l: "Maps", go: "ms-all" }, { v: n(M.filter(m => m.pages).length), l: "Books" }, { v: n(M.reduce((a, m) => a + (m.n || 0), 0)), l: "Marks" },
        { v: n(M.filter(m => !m.crop).length), l: "Not cropped yet" }, { v: n(Math.round(M.reduce((a, m) => a + (m.kb || 0), 0) / 1024 * 10) / 10), l: "MB kept" }], { key: "ms-glance" }),
      dashCard({ key: "ms-all", title: "All maps", srcs: String(M.length), body: M.length ? `<div class="msgrid">${M.map(card).join("")}</div>` : `<div class="empty">No maps yet. New map starts from the whole map: find your area, crop it, and mark it up.</div>` }),
      dashCard({ key: "ms-off", title: "Offline", body: `<section class="msoff" id="msoff">${loaderHtml()}</section>` })])}
      <section id="mstrash"></section></div>`;
  $("#msnew").onclick = () => { location.hash = "#maps=new"; };
  const mb = $("#msbrowse"); if (mb) mb.onclick = async () => { const p = await browse({ title: "Open a map", kind: "maps", action: "Open", view: "grid" }); if (p) location.hash = "#maps=" + p[0].id; };
  edTrash($("#mstrash"), ["map", "mapbook"], loadMaps);
  msOffLoad();
}
document.addEventListener("click", async e => {
  const o = e.target.closest("[data-msopen]"); if (o) { location.hash = "#maps=" + o.dataset.msopen; return; }
  const r = e.target.closest("[data-msren]");
  if (r) { const t = prompt("New name for this map", r.dataset.mst); if (!t || !t.trim() || t.trim() === r.dataset.mst) return;
    try { await post("/api/maps/save", { id: r.dataset.msren, title: t.trim() }); toast("Renamed"); loadMaps(); } catch (err) { toast(err.message); } return; }
  const du = e.target.closest("[data-msdup]");
  if (du) { du.disabled = true; try { const m = await post("/api/maps/duplicate", { id: du.dataset.msdup }); toast(`Made ${m.title}`); loadMaps(); } catch (err) { toast(err.message); du.disabled = false; } return; }
  const b = e.target.closest("[data-msdel]"); if (!b) return;
  // To Recently deleted, with Undo at once: a book takes its pages along.
  try { const r = await post("/api/maps/delete", { id: b.dataset.msdel }); edDeleted(b.dataset.mst, r.trash, loadMaps); loadMaps(); } catch (err) { toast(err.message); }
});

// ---- the editor
// The drawing tools' icons, drawn for Piquet.
const MS_TOOL_IC = {
  select: "M5 3l13 8-6 1.5 3.5 6.5-2.5 1.3-3.5-6.5L5 18z", pen: "M3 21c3-1 6-3 8-6l7-11 3 2-7 11c-2 3-5 4-8 5M15 6l3 2",
  line: "M4 20 20 4", arrow: "M4 20 19 5M10 5h9v9", area: "M4 8l6-4 10 4-2 10-10 2z", rect: "M4 6h16v12H4z", circle: "M12 4a8 8 0 1 1 0 16 8 8 0 0 1 0-16",
  nogo: "M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18M5.6 5.6l12.8 12.8", front: "M3 16c4-6 7 2 11-4s5-2 7-4M6 13l1 3M11 13l1 3M16 9l1 3",
  satpatch: "M4 4h7v7H4zM13 13h7v7h-7zM13 4l7 7M4 13l7 7", marker: "M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21zM12 7.5a2 2 0 1 1 0 4 2 2 0 0 1 0-4",
  sym: "M4 6h16v12H4zM4 6l16 12M20 6 4 18", flag: "M5 21V4M5 4h12l-2 4 2 4H5", text: "M5 6V4h14v2M12 4v16M9 20h6", pic: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15.5 8.5h.01",
  erase: "M8 20h12M4 15l9-9 6 6-8 8H8z", base: "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14" };
// The help bar's line for each tool.
const MS_HELP = { select: "<b>Click</b> an item to select it | <b>Drag</b> to move it | <b>Shift+Click</b> another to add | <b>Right-click</b> for more",
  pen: "<b>Drag</b> to draw freehand", line: "<b>Click</b> each point | <b>Double-click</b> to finish", arrow: "<b>Click</b> the start, then the end | <b>Drag</b> its middle to bend it",
  area: "<b>Click</b> each corner | <b>Click</b> the first to close", rect: "<b>Drag</b> a corner to the opposite corner", circle: "<b>Drag</b> from the centre out",
  nogo: "<b>Click</b> each corner of the zone | <b>Click</b> the first to close", front: "<b>Click</b> along the line | <b>Double-click</b> to finish",
  satpatch: "<b>Drag</b> over the area for its satellite view", marker: "<b>Click</b> to place", sym: "<b>Click</b> to place the symbol in hand | Symbols & Icons picks another",
  flag: "<b>Click</b> to place the flag", text: "<b>Click</b> where the words go", pic: "<b>Click</b> where the picture goes", erase: "<b>Click</b> an item to remove it" };
function msToolHelp() { stHelp(MS.mode === "locked" ? (MS_HELP[MD.tool] || "") : "<b>Drag</b> the map and the crop box to the area | <b>Use this area</b> to start drawing"); const n = $("#mstooln"); if (n) n.textContent = (MD_TOOLS.find(t => t[0] === MD.tool) || [, ""])[1]; }
// The menu bar: File, Edit, Object, Select, View, Window, Map, Help. Each item runs what its button does.
function msMenus() {
  const click = sel => () => { const b = $(sel); if (b && !b.disabled) b.click(); }, sel = () => MD.sel && mdGet(MD.sel), tool = k => () => { const b = $(`#v-maps [data-mdtool="${k}"]`); if (b && !b.disabled) b.click(); };
  const dock = k => () => { const f = $("#v-maps .stf"); if (f && f.stDock) f.stDock(k); };
  return {
    File: () => [{ label: "New map", run: () => { location.hash = "#maps=new"; } }, { label: "Open…", run: () => { location.hash = "#studio"; setTimeout(() => stPalette(), 50); } }, "-",
      { label: "Save", key: "Ctrl S", run: click("#mssave") }, { label: "History", run: click("#mshist") }, "-",
      { label: "Export", sub: [["pdf", "Print (PDF)"], ["png", "Picture (PNG)"], ["gpx", "GPX (GPS)"], ["kml", "KML (Google Earth)"], ["atak", "ATAK data package"]].map(([k, l]) => ({ label: l, run: click(`[data-mxexp="${k}"]`) })) },
      { label: "Send…", run: click("#mssend") }, "-", { label: "Close", run: () => { location.hash = "#studio"; } }],
    Edit: () => [{ label: "Undo", key: "Ctrl Z", run: click("#mdundo") }, { label: "Redo", key: "Ctrl Y", run: click("#mdredo") }, "-",
      { label: "Duplicate", key: "Ctrl D", off: !sel(), run: () => { const it = sel(); if (it) toast(MD_NAV.dup(it.id)); } },
      { label: "Delete", key: "Del", off: !sel(), run: () => { const it = sel(); if (it) toast(MD_NAV.remove(it.id)); } }],
    Object: () => { const it = sel(); return [{ label: "Bring to front", off: !it, run: () => toast(MD_NAV.order(it.id, "front")) }, { label: "Send to back", off: !it, run: () => toast(MD_NAV.order(it.id, "back")) }, "-",
      { label: it && it.lock ? "Unlock" : "Lock", off: !it, run: () => toast(MD_NAV.lock(it.id, !it.lock)) }]; },
    Select: () => [{ label: "Select tool", key: "V", run: tool("select") }, { label: "Deselect", key: "Esc", run: () => { MD.sel = null; mdSync(); } }, { label: "Find an item…", run: dock("layers") }],
    View: () => [{ label: "Zoom in", run: click('[data-mszoom="1"]') }, { label: "Zoom out", run: click('[data-mszoom="-1"]') }, { label: "Fit the page", run: click('[data-mszoom="0"]') }, "-",
      { label: (STF.help ? "Hide" : "Show") + " the help bar", run: stHelpToggle }, { label: "Keys…", run: () => { const k = document.querySelector("[data-edkeys]"); if (k) k.click(); else if (typeof edKeys === "function") edKeys(); } }],
    Window: () => [["props", "Properties"], ["layers", "Layers"], ["lib", "Libraries"], ["places", "Places"], ["base", "Base map"], ["paper", "Paper"]].map(([k, l]) => ({ label: l, run: dock(k) })).concat([{ label: "Symbols & Icons", run: () => { if (MS.mode === "locked") mdSymbols(false); else toast("Crop the map first"); } }]),
    Map: () => [{ label: "Crop or move the area", run: click("#mscrop") }, { label: "Base map", run: dock("base") }, { label: "Paper and units", run: dock("paper") }, { label: "Go to a place…", run: () => { dock("places")(); setTimeout(() => { const q = $("#msq"); if (q) q.focus(); }, 30); } }],
    Help: () => [{ label: "Learn the Studio", run: () => openTour(false, { learn: true }) }, { label: "Search tools and work", key: "Ctrl K", run: stPalette }] };
}

// The help bar, the tool's name in the status bar and the task bar under the selected item.
function msChrome() { msToolHelp(); msTask(); }
function msItemMenu(it) {
  if (!it) return [];
  return [{ label: "Duplicate", key: "Ctrl D", off: it.t === "pic" && it.sat, run: () => toast(MD_NAV.dup(it.id)) },
    { label: "Arrange", sub: [["front", "Bring to front"], ["up", "Bring forward"], ["down", "Send backward"], ["back", "Send to back"]].map(([k, l]) => ({ label: l, run: () => toast(MD_NAV.order(it.id, k)) })) },
    { label: it.lock ? "Unlock" : "Lock", run: () => toast(MD_NAV.lock(it.id, !it.lock)) },
    { label: "Show in Layers", run: () => { const f = $("#v-maps .stf"); if (f && f.stDock) f.stDock("layers"); } }, "-",
    { label: "Delete", key: "Del", danger: true, off: !!it.lock, run: () => toast(MD_NAV.remove(it.id)) }];
}
// Quick actions in the item's Properties, as in the task bar and the right-click menu.
function msQuickHtml(it) {
  return `<h4>Quick actions</h4><div class="msqa">${[["dup", "Duplicate"], ["front", "Bring to front"], ["back", "Send to back"], ["lock", it.lock ? "Unlock" : "Lock"]].map(([k, l]) => `<button type="button" class="small" data-msqa="${k}"${k === "dup" && it.t === "pic" && it.sat ? " disabled" : ""}>${l}</button>`).join("")}</div>`;
}
document.addEventListener("click", e => { const b = e.target.closest("#v-maps [data-msqa]"); if (!b || !MD.sel) return; const it = mdGet(MD.sel); if (!it) return; const k = b.dataset.msqa;
  toast(k === "dup" ? MD_NAV.dup(it.id) : k === "lock" ? MD_NAV.lock(it.id, !it.lock) : MD_NAV.order(it.id, k)); });
function msTask() {
  const root = $("#v-maps"), it = MS.ml && MS.mode === "locked" && MD.sel && !MD.drag && mdGet(MD.sel);
  if (!it) { stTask(root, null); return; }
  const pts = mdPts(it).filter(p => p && isFinite(p[0])); if (!pts.length) { stTask(root, null); return; }
  const xy = pts.map(p => MS.ml.project([p[0], p[1]])), c = $(".msgl").getBoundingClientRect(), f = root.querySelector(".stfcanvas").getBoundingClientRect();
  const x = (Math.min(...xy.map(p => p.x)) + Math.max(...xy.map(p => p.x))) / 2 + c.left - f.left, y = Math.max(...xy.map(p => p.y)) + c.top - f.top;
  const art = it.t === "marker" && (it.svg || it.src || it.mil);
  stTask(root, [x, y], [art ? { label: "Change symbol", icon: MS_TOOL_IC.sym, run: () => mdSymbols(it) } : null,
    { label: "Duplicate", icon: "M8 8h12v12H8zM4 16V4h12", run: () => toast(MD_NAV.dup(it.id)) },
    { label: it.lock ? "Unlock" : "Lock", icon: "M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3", run: () => toast(MD_NAV.lock(it.id, !it.lock)) }].filter(Boolean), () => msItemMenu(mdGet(MD.sel)));
}
// Right-click on the map: the item under the pointer (selected first), else the map's own choices.
function msMapMenu() {
  const el = MS.ml.getCanvasContainer(); let at = null;
  el.addEventListener("contextmenu", e => { at = [e.clientX, e.clientY]; }, true);
  el.addEventListener("pointerdown", e => { if (e.pointerType === "touch") at = [e.clientX, e.clientY]; }, true);
  stMenuBind(el, () => {
    if (MS.mode !== "locked") return [];
    const id = at && MD.hit ? MD.hit(at[0], at[1]) : null;
    if (id) { if (MD.sel !== id) { MD.sel = id; mdSync(); mdPanel(); } return msItemMenu(mdGet(id)); }
    return [{ label: "Symbols & Icons…", run: () => mdSymbols(false) }, "-",
      { label: "Undo", key: "Ctrl Z", off: !MD.undo.length, run: () => $("#mdundo").click() }, { label: "Fit the page", run: () => msFit() }, "-",
      { label: "Make an infographic from this map", off: !(MS.m && MS.m.id), run: async () => { try { const g = await post("/api/graphics/draft", { map: MS.m.id }); location.hash = "#graphics=" + g.id; } catch (e) { toast(e.message); } } }];
  });
  MS.ml.on("move", () => msTask());
}

// A choice as a row of buttons, its value in a hidden field that sends "change" as a drop-down did.
const msSeg = (id, list, cur) => `<span class="seg msseg" role="group">${list.map(([k, l]) => `<button type="button" data-msseg="${id}" data-v="${k}" class="${cur === k ? "on" : ""}" aria-pressed="${cur === k}">${esc(l)}</button>`).join("")}</span><input type="hidden" id="${id}" value="${esc(cur)}">`;
document.addEventListener("click", e => { const b = e.target.closest("[data-msseg]"); if (!b) return; const f = document.getElementById(b.dataset.msseg); if (!f || f.value === b.dataset.v) return;
  b.parentElement.querySelectorAll("button").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); }); f.value = b.dataset.v; f.dispatchEvent(new Event("change", { bubbles: true })); });

async function msEdit(id) {
  let m = { id: "", title: "Untitled map", crop: null, paper: "letter-l", base: mzBase(), items: [] };
  // A template from the Studio's start screen: its paper and base map.
  if (!id && /[&]tpl=1/.test(location.hash)) { try { const t = JSON.parse(sessionStorage.getItem("piquet.maptpl") || "null"); sessionStorage.removeItem("piquet.maptpl");
    if (t) m = { ...m, title: String(t.title || m.title).slice(0, 120), paper: MS_PAPERS.some(p => p[0] === t.paper) ? t.paper : m.paper, base: MZ_BASES.some(b => b[0] === t.base) ? t.base : m.base }; } catch (_) {} }
  // A cutout from a theater's or command's map (Cutout): its area locked, its base, its marks as markers.
  if (!id && /[&]cut=1/.test(location.hash)) { try { const c = JSON.parse(sessionStorage.getItem("piquet.cutout") || "null"); sessionStorage.removeItem("piquet.cutout");
    if (c && Array.isArray(c.crop) && c.crop.length === 4) { const w_ = c.crop[2] - c.crop[0], h_ = c.crop[3] - c.crop[1];
      m = { ...m, title: c.title || "Cutout", crop: c.crop, paper: w_ * Math.cos((c.crop[1] + c.crop[3]) / 2 * Math.PI / 180) >= h_ ? "letter-l" : "letter-p", base: c.base || m.base, cutfrom: c.from || "",
        items: (c.items || []).map((it, i) => ({ ...it, id: "cut" + i.toString(36), color: it.color || "#D0312D" })) }; } } catch (_) {} }
  if (id) { try { m = await api(`/api/maps/get?id=${encodeURIComponent(id)}`); } catch (e) { $("#v-maps").innerHTML = `<p class="err">${esc(e.message)}</p> <a href="#maps">Back to Maps</a>`; return; } }
  // Changes not saved last time (a closed tab, a restart), kept on this device: offered back (edit.js).
  const kept = await edOfferKept("map", m.id, m.updated, "this map");
  if (kept) m = { ...m, ...kept, id: m.id, v: m.v, parent: m.parent, book: m.book };
  MS.m = m; MS.dirty = !!((m.crop && !m.id) || kept); MS.mode = m.crop ? "locked" : "crop"; MS.book = null; MS.inherit = [];
  MS.ed = edReg("map", { label: "This map", kind: "map", manual: true, id: () => MS.m && MS.m.id, el: () => $("#msed"),
    save: force => msSave(force), reload: () => msReopen(MS.m && MS.m.id || null), copy: () => msSave(false, true),
    snapshot: () => ({ title: MS.m.title, crop: MS.m.crop, paper: MS.m.paper, base: MS.m.base, colors: MS.m.colors || null, units: MS.m.units, grid: MS.m.grid, legend: MS.m.legend, actors: MS.m.actors, items: MS.m.items }),
    active: () => !!MS.m && location.hash.startsWith("#maps="), stays: h => !!MS.m && h === "#maps=" + (MS.m.id || "new") || (h.startsWith("#maps=" + (MS.m.id || "new") + "&")),
    keys: [["1 to 9", "The tools in the island, in order"], ["V, T, S", "Select, Text, Symbols & Icons"], ["Ctrl+K", "Find and start anything"], ["Delete", "Delete the selected item"], ["Escape", "Stop drawing; leave the selection"], ["Enter", "Finish a line or area"], ...ON_KEYS, ["On the crop box: arrows, + and −, Enter", "Move it, size it, use the area"]] });
  if (MS.dirty) MS.ed.dirty();
  // A book's pages, and on a page its book's own marks (drawn under the page's, read-only).
  if (m.id && (m.parent || m.book)) { try { MS.book = await api(`/api/maps/book?id=${encodeURIComponent(m.id)}`); if (m.parent) MS.inherit = MS.book.items || []; } catch (_) {} }
  Object.assign(MD, { tool: "select", sel: null, undo: [], redo: [], draft: null, drag: null, bound: null });
  // Map mode in the Studio's frame: the drawing tools down the left, the item's settings, Layers and Libraries docked on
  // the right with the map's own panels on the strip beside them, the book's pages and the zoom in the status bar.
  const tools = MD_TOOLS.map(([k, l], i) => [k, l + (i < 9 ? ` (${i + 1})` : ""), MS_TOOL_IC[k] || MS_TOOL_IC.marker, "data-mdtool"]);
  $("#v-maps").innerHTML = stFrame({ mode: "map", back: m.parent ? ["#maps=" + m.parent, "Book"] : ["#studio", "Studio"], backId: "msback",
    name: `${m.parent ? `<b class="mspage">Page ${esc(m.cell || "")}</b>` : ""}<input id="mstitle" class="stfname" value="${esc(m.title)}" maxlength="120" aria-label="Title">`,
    undo: `<button type="button" id="mdundo" class="small" disabled>Undo</button><button type="button" id="mdredo" class="small" disabled>Redo</button>`,
    top: `<span class="small muted" id="msst"></span><span class="small" id="msed"></span><button type="button" class="small ghost" id="mshist"${m.id ? "" : " hidden"}>History</button>
      EXPORT<button type="button" id="mssend" aria-haspopup="dialog">Send</button><button type="button" class="primary" id="mssave">Save</button>${MS.gfx ? `<button type="button" class="primary" id="msgfx">Return to infographic</button>` : ""}`,
    tools, menus: msMenus(),
    dock: [["props", "Properties", `<div class="msside" aria-label="Item"></div>`], ["layers", "Layers", `<div id="mslayers"></div>`],
      ["lib", "Libraries", `<p class="small muted">Symbols, icons and flags.</p><button type="button" data-stfly="sym">Symbols &amp; Icons</button>`]],
    strip: [["props", "Properties", "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4"], ["layers", "Layers", "M12 3 2 8l10 5 10-5zM2 13l10 5 10-5M2 17.5l10 5 10-5"],
      ["sym", "Symbols & Icons", "M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7z"], ["places", "Places", "M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21zM12 7.5a2 2 0 1 1 0 4 2 2 0 0 1 0-4"],
      ["base", "Base map", MS_TOOL_IC.base], ["paper", "Paper", "M6 3h9l4 4v14H6zM14 3v5h5"]],
    fly: [["places", "Places", `<div class="msgo"><input id="msq" placeholder="Place, MGRS or coordinates" autocomplete="off" aria-label="Go to"><div class="msgol" hidden></div></div>`],
      ["base", "Base map", `<div class="seg msbases" role="group" aria-label="Base map">${MZ_BASES.map(([k, l]) => `<button type="button" data-msbase="${k}" class="${m.base === k ? "on" : ""}">${l}</button>`).join("")}</div>
        <label class="small msmarks">How visible your drawings are<input type="range" min="40" max="100" step="5" id="msmk" value="${msMarksOf(m.id)}"></label>
        <div class="mscols" id="mscols"></div>`],
      ["paper", "Paper", `<div class="gxf" id="mspaperrow"><span>Paper</span>${msSeg("mspaper", MS_PAPERS, m.paper)}</div>
        <button type="button" id="mscrop"></button>
        <div class="gxf"><span>Units</span>${msSeg("msunits", [["mi", "Miles"], ["km", "Kilometres"], ["mgrs", "MGRS"]], m.units || "mi")}</div>
        <span id="msgridc"></span>`]],
    canvas: `<div class="mssendp" id="mssendp" role="dialog" aria-label="Send this map" hidden></div>
      <div class="msarea"><div class="msstage"><div class="msframe"><div class="msgl"></div><div class="mscrop" hidden tabindex="0" role="group" aria-label="Crop box. Arrow keys move it, plus and minus size it, Enter uses this area."><i data-h="nw"></i><i data-h="ne"></i><i data-h="sw"></i><i data-h="se"></i></div>
      <div class="msnorth" hidden aria-label="North"><svg viewBox="0 0 24 34" width="24" height="34"><path d="M12 2 20 26 12 21 4 26Z" fill="#17202C" stroke="#fff" stroke-width="1.5"/><text x="12" y="33" text-anchor="middle">N</text></svg></div>
      <div class="msscale" hidden><div class="msbar"></div><span></span></div></div></div></div>`,
    status: `<button type="button" class="small" data-mszoom="-1" aria-label="Zoom out">−</button><span id="mszl" class="small">—</span><button type="button" class="small" data-mszoom="1" aria-label="Zoom in">+</button><button type="button" class="small" data-mszoom="0">Fit</button>
      <span id="mspnav"></span><span class="spacer"></span><span class="stftool" id="mstooln"></span>` }).replace("EXPORT", `<span class="msexpw"><button type="button" id="msexp" aria-haspopup="menu">Export</button><span class="msexpm" id="msexpm" role="menu" hidden><button type="button" data-mxexp="pdf">Print (PDF)</button><button type="button" data-mxexp="png">Picture (PNG)</button><button type="button" data-mxexp="gpx">GPX (GPS)</button><button type="button" data-mxexp="kml">KML (Google Earth)</button><button type="button" data-mxexp="atak">ATAK data package</button><button type="button" data-msoffkeep>Keep this area offline…</button><button type="button" data-mxexp="bookpdf" data-mxbook hidden>Whole book (PDF)</button><button type="button" data-mxexp="bookatak" data-mxbook hidden>Whole book (ATAK)</button></span></span>`);
  stFrameBind($("#v-maps"), { menus: msMenus(), sym: () => { if (MS.mode !== "locked") { toast("Crop the map first"); return; } mdSymbols(false); }, "open:layers": () => mdNav($("#mslayers")) });
  $$("#v-maps [data-mszoom]").forEach(b => b.onclick = () => { if (!MS.ml) return; const z = +b.dataset.mszoom; if (z) MS.ml.zoomTo(MS.ml.getZoom() + z); else if (MS.mode === "locked") msFit(); });
  msGridUi();
  msModeUi();
  let lib; try { lib = await mzLoadLib(); } catch (e) { toast(e.message); return; }
  if (!mzWebGL()) { $(".msarea").innerHTML = `<p class="err">This browser cannot draw the map (WebGL is off or not there). The setup tour's Street maps step says how to turn it on.</p>`; return; }
  msColsUi();
  let style; try { style = await mzStyle(m.base, true, m.colors); } catch (_) { style = MZ_STYLE; }
  const el = $(".msgl"); if (!el) return;
  try {
    MS.ml = new lib.Map({ container: el, style, center: [-40, 30], zoom: 1.2, attributionControl: { compact: true }, dragRotate: false, pitchWithRotate: false, canvasContextAttributes: { preserveDrawingBuffer: true, antialias: true }, transformRequest: mzTx });
  } catch (e) { toast(`The map could not start (${String(e.message || e).slice(0, 100)})`); return; }
  MS.ml.touchZoomRotate.disableRotation();
  msMapMenu();
  MS.ml.on("zoom", () => { const z = $("#mszl"); if (z) z.textContent = "Zoom " + MS.ml.getZoom().toFixed(1); });
  new ResizeObserver(() => { if (!MS.ml) return; MS.ml.resize(); if (MS.mode === "locked") msFit(); else msRectFit(); }).observe($(".msstage"));
  MS.ml.once("load", () => { if (MS.mode === "locked") msLock(); else msStartCrop(); });
  // A new base map takes the grid away with its style: drawn again on it.
  MS.ml.on("style.load", () => { msGridDraw(); mdRender(); });
  if (m.items.some(x => x.sym)) msLoad().then(() => mdRender()).catch(() => {});
  MS.ml.on("move", () => msScale());
}
// The base map's colours: the presets, then land, water, borders, roads and names by hand (what a picture base can't
// take is greyed out).
function msColsUi() {
  const box = $("#mscols"); if (!box || !MS.m) return;
  const c = MS.m.colors || {}, p = c.p || "piquet", now = mzCols(c) || {}, base = MS.m.base, any = MZ_COL_KEYS.some(([k]) => mzColOk(base, k));
  box.innerHTML = `<b class="small">Colours</b><div class="seg mscolp" role="group" aria-label="Colours">${MZ_COLOURS.map(([k, l, v]) => `<button type="button" data-mscolp="${k}" class="${p === k ? "on" : ""}" aria-pressed="${p === k}"${any ? "" : " disabled"}>${v.land ? `<i class="mscolsw" style="background:${v.land};border-color:${v.water}"></i>` : ""}${esc(l)}</button>`).join("")}</div>
    <div class="mscolk">${MZ_COL_KEYS.map(([k, l]) => { const ok = mzColOk(base, k);
      return `<label class="small${ok ? "" : " muted"}"><input type="color" data-mscol="${k}" value="${esc(now[k] || "#808080")}"${ok ? "" : " disabled"} aria-label="${esc(l)}">${esc(l)}${ok ? "" : " <span class=\"muted\">Picture</span>"}</label>`; }).join("")}</div>`;
}
let msRestyleT = 0;
async function msRestyle() {
  if (!MS.ml || !MS.m) return; const n = ++msRestyleT;
  let st; try { st = await mzStyle(MS.m.base, true, MS.m.colors); } catch (_) { st = MZ_STYLE; }
  if (n === msRestyleT && MS.ml) MS.ml.setStyle(st, { diff: false });
}
document.addEventListener("input", e => { const k = e.target.dataset && e.target.dataset.mscol; if (!k || !MS.m) return;
  MS.m.colors = { ...(MS.m.colors || { p: "piquet" }), [k]: e.target.value }; msTouch(); clearTimeout(msColsUi.t); msColsUi.t = setTimeout(msRestyle, 120); });
// The map opened again from the server (Take theirs, or after a restore): the old map view goes first.
function msReopen(id) { msClose(); return msEdit(id); }
function msClose() { if (MS.ml) { try { MS.ml.remove(); } catch (_) {} } MS.ml = null; MS.m = null; if (MS.ed) { MS.ed.close(); MS.ed = null; } }
const msAspect = () => MS_PAPER[(MS.m && MS.m.paper) || "letter-l"] || 1.3;
function msModeUi() {
  const b = $("#mscrop"); if (!b) return;
  // A page's area is its square: it is picked again by making the book again.
  b.style.display = MS.m && MS.m.parent ? "none" : ""; const pp = $("#mspaperrow"); if (pp) pp.style.display = MS.m && MS.m.parent ? "none" : "";
  const nav = $("#mspnav"); if (nav && MS.book && MS.m.parent) { const P = MS.book.pages, i = P.findIndex(x => x.id === MS.m.id);
    nav.innerHTML = `${i > 0 ? `<a class="small" href="#maps=${esc(P[i - 1].id)}">‹ ${esc(P[i - 1].cell)}</a>` : ""} <span class="small muted">${i + 1} of ${P.length}</span> ${i < P.length - 1 ? `<a class="small" href="#maps=${esc(P[i + 1].id)}">${esc(P[i + 1].cell)} ›</a>` : ""}`; }
  b.textContent = MS.mode === "crop" ? "Use this area" : "Change area";
  b.classList.toggle("primary", MS.mode === "crop");
  const st = $("#msst"); if (st) st.textContent = MS.mode === "crop" ? "Move and size the box over your area" : MS.dirty ? "Not saved" : (MS.m && MS.m.id ? "Saved" : "");
}
function msTouch() { MS.dirty = true; msModeUi(); if (MS.ed) MS.ed.dirty(); }

// Crop: a box in the paper's shape over the map, moved by its middle and sized by its corners (keeping the shape).
function msStartCrop() {
  MS.mode = "crop"; const ml = MS.ml, f = $(".msframe"); if (!ml || !f) return;
  msGridDraw(); $(".msnorth").hidden = $(".msscale").hidden = true; MD.sel = null; MD.draft = null; mdLegend(); mdPanel();
  f.classList.remove("locked"); f.style.width = f.style.height = "";
  try { ml.setMaxBounds(null); ml.setMinZoom(0); } catch (_) {}
  ml.resize();
  const W = f.clientWidth, H = f.clientHeight, a = msAspect();
  let w = W * .7, h = w / a; if (h > H * .7) { h = H * .7; w = h * a; }
  MS.rect = { x: (W - w) / 2, y: (H - h) / 2, w, h };
  if (MS.m.crop) {
    // Changing the area of a cropped map: the box starts on it.
    const [wv, s, e, n] = MS.m.crop; ml.fitBounds([[wv, s], [e, n]], { padding: Math.min(W, H) * .15, duration: 0 });
    const p0 = ml.project([wv, n]), p1 = ml.project([e, s]); MS.rect = { x: p0.x, y: p0.y, w: p1.x - p0.x, h: p1.y - p0.y };
  }
  msRectFit(); $(".mscrop").hidden = false; msModeUi(); mdPanel();
}
function msRectFit() {
  const c = $(".mscrop"), f = $(".msframe"), R = MS.rect; if (!c || !f || !R || MS.mode !== "crop") return;
  const W = f.clientWidth, H = f.clientHeight;
  R.w = Math.max(60, Math.min(R.w, W)); R.h = R.w / msAspect(); if (R.h > H) { R.h = H; R.w = R.h * msAspect(); }
  R.x = Math.max(0, Math.min(W - R.w, R.x)); R.y = Math.max(0, Math.min(H - R.h, R.y));
  Object.assign(c.style, { left: R.x + "px", top: R.y + "px", width: R.w + "px", height: R.h + "px" });
}
document.addEventListener("pointerdown", e => {
  const c = e.target.closest(".mscrop"); if (!c || MS.mode !== "crop") return;
  e.preventDefault(); e.stopPropagation();
  const h = e.target.dataset.h, R0 = { ...MS.rect }, x0 = e.clientX, y0 = e.clientY, id = e.pointerId, a = msAspect();
  c.setPointerCapture(id);
  const mv = ev => { if (ev.pointerId !== id) return; const dx = ev.clientX - x0, dy = ev.clientY - y0;
    if (!h) { MS.rect = { ...R0, x: R0.x + dx, y: R0.y + dy }; }
    else {
      // A corner: the opposite corner stays, the size follows the larger move, the paper's shape kept.
      const sx = h.includes("w") ? -1 : 1, sy = h.includes("n") ? -1 : 1;
      let w = Math.max(60, Math.max(R0.w + sx * dx, (R0.h + sy * dy) * a)), hh = w / a;
      MS.rect = { w, h: hh, x: sx < 0 ? R0.x + R0.w - w : R0.x, y: sy < 0 ? R0.y + R0.h - hh : R0.y };
    }
    msRectFit(); };
  const up = ev => { if (ev.pointerId !== id) return; c.removeEventListener("pointermove", mv); c.removeEventListener("pointerup", up); c.removeEventListener("pointercancel", up); msCropSay(); };
  c.addEventListener("pointermove", mv); c.addEventListener("pointerup", up); c.addEventListener("pointercancel", up);
}, true);
// The crop box by keyboard: arrows move it (Shift: farther), + and - size it about its middle, Enter uses the area.
document.addEventListener("keydown", e => {
  const c = e.target.closest && e.target.closest(".mscrop"); if (!c || MS.mode !== "crop" || !MS.rect) return;
  const st = onArrow(e), R = MS.rect;
  if (st) { e.preventDefault(); R.x += st[0] * 8; R.y += st[1] * 8; msRectFit(); msCropSay(); return; }
  if (e.key === "+" || e.key === "=" || e.key === "-" || e.key === "_") { e.preventDefault(); const k = /[+=]/.test(e.key) ? 1.1 : 1 / 1.1, cx = R.x + R.w / 2, cy = R.y + R.h / 2;
    R.w *= k; R.h = R.w / msAspect(); R.x = cx - R.w / 2; R.y = cy - R.h / 2; msRectFit(); msCropSay(); return; }
  if (e.key === "Enter") { e.preventDefault(); msUseArea(); }
});
// The box's area in degrees (west, south, east, north), as it lies on the map now.
function msRectArea() {
  const ml = MS.ml, R = MS.rect; if (!ml || !R) return null;
  const a = ml.unproject([R.x, R.y]), b = ml.unproject([R.x + R.w, R.y + R.h]);
  return [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)];
}
let msCropT = 0;
function msCropSay() { clearTimeout(msCropT); msCropT = setTimeout(() => { const A = msRectArea(); if (!A) return;
  ["w", "s", "e", "n"].forEach((k, i) => { const el = document.getElementById("mscr" + k); if (el && document.activeElement !== el) el.value = A[i].toFixed(5); });
  onSay(`Box from ${onLL(A[3], A[0])} to ${onLL(A[1], A[2])}`); }, 350); }
// While the area is being picked, the side panel offers it as numbers: type the edges and use them.
function msCropForm() {
  const A = msRectArea() || (MS.m && MS.m.crop) || [0, 0, 0, 0];
  const f = (k, label, v, lo, hi) => `<label><span>${label}</span><input type="number" step="any" min="${lo}" max="${hi}" id="mscr${k}" value="${(+v).toFixed(5)}"></label>`;
  return `<h4>Area</h4><p class="small muted">Move and size the box over the map, or type its edges.</p>
    <fieldset class="onform"><legend>Edges, in degrees</legend>${f("n", "North", A[3], -85, 85)}${f("w", "West", A[0], -180, 180)}${f("e", "East", A[2], -180, 180)}${f("s", "South", A[1], -85, 85)}</fieldset>
    <div class="row"><button type="button" class="small primary" id="mscruse">Use these edges</button><button type="button" class="small" id="mscrfocus">Move the box by keys</button></div>
    <p class="small muted">The paper keeps its shape, so a little more may show around the edges typed.</p>`;
}
document.addEventListener("click", e => {
  if (e.target.closest("#mscrfocus")) { const c = $(".mscrop"); if (c) c.focus(); return; }
  if (!e.target.closest("#mscruse") || !MS.m) return;
  const v = k => parseFloat(($("#mscr" + k) || {}).value), w = v("w"), s = v("s"), ea = v("e"), n = v("n");
  if (![w, s, ea, n].every(isFinite) || !(-180 <= w && w < ea && ea <= 180 && -85 <= s && s < n && n <= 85)) { toast("West must be less than east and south less than north, inside the map"); announce("Those edges are not an area on the map", true); return; }
  MS.m.crop = [w, s, ea, n]; msTouch(); msLock(); announce("Area set");
});
function msUseArea() {
  const ml = MS.ml, R = MS.rect; if (!ml || !R) return;
  const a = ml.unproject([R.x, R.y]), b = ml.unproject([R.x + R.w, R.y + R.h]);
  const w = Math.max(-180, Math.min(a.lng, b.lng)), e = Math.min(180, Math.max(a.lng, b.lng)), s = Math.max(-85, Math.min(a.lat, b.lat)), n = Math.min(85, Math.max(a.lat, b.lat));
  if (!(e > w && n > s)) { toast("Pick an area on the map"); return; }
  MS.m.crop = [w, s, e, n]; msTouch(); msLock();
}
// Locked: the map shaped to the paper inside the room it has, framed on the crop, never panned or zoomed out past it.
function msLock() {
  MS.mode = "locked"; $(".mscrop").hidden = true; const f = $(".msframe"); f.classList.add("locked");
  msFit(); msModeUi(); msGridUi(); msGridDraw(); $(".msnorth").hidden = $(".msscale").hidden = false; msScale(); mdRender(); mdPanel();
}
function msFit() {
  const ml = MS.ml, f = $(".msframe"), A = $(".msstage"); if (!ml || !f || !A || !MS.m.crop) return;
  const a = msAspect(); let w = A.clientWidth, h = w / a; if (h > A.clientHeight) { h = A.clientHeight; w = h * a; }
  f.style.width = Math.floor(w) + "px"; f.style.height = Math.floor(h) + "px"; ml.resize();
  const [wv, s, e, n] = MS.m.crop;
  try { ml.setMaxBounds(null); ml.setMinZoom(0); } catch (_) {}
  ml.fitBounds([[wv, s], [e, n]], { padding: 0, duration: 0 });
  try { ml.setMinZoom(Math.max(0, ml.getZoom() - .01)); const px = (e - wv) * .02, py = (n - s) * .02; ml.setMaxBounds([[wv - px, s - py], [e + px, n + py]]); } catch (_) {}
}

// ---- toolbar
document.addEventListener("click", async e => {
  if (!e.target.closest("#v-maps")) return;
  const b = e.target.closest("[data-msbase]");
  if (b && MS.ml) { MS.m.base = b.dataset.msbase; $$("[data-msbase]").forEach(x => x.classList.toggle("on", x === b)); msTouch(); msColsUi(); msRestyle(); return; }
  const cp = e.target.closest("[data-mscolp]");
  if (cp && MS.m) { MS.m.colors = cp.dataset.mscolp === "piquet" ? null : { p: cp.dataset.mscolp }; msTouch(); msColsUi(); msRestyle(); return; }
  if (e.target.closest("#mscrop")) { if (MS.mode === "crop") msUseArea(); else msStartCrop(); return; }
  if (e.target.closest("#mssave")) { msSave(); return; }
  if (e.target.closest("#mshist") && MS.m && MS.m.id) { edHistory("map", MS.m.id, MS.m.title || "this map", () => msReopen(MS.m.id)); return; }
  // Back to the graphic: saved first, so the graphic draws what was just done.
  if (e.target.closest("#msgfx")) { const g = MS.gfx; (async () => { if (MS.dirty) await msSave(); if (!MS.dirty) location.hash = "#graphics=" + g; })(); return; }
  const g = e.target.closest("[data-msgo]");
  if (g) { const p = JSON.parse(g.dataset.msgo); msGoTo(p); return; }
  if (e.target.closest("[data-msweb]")) { msSearch(true); return; }
});
document.addEventListener("input", e => {
  if (e.target.id === "mstitle" && MS.m) { MS.m.title = e.target.value; msTouch(); }
  if (e.target.id === "msq") { clearTimeout(MS.q); MS.q = setTimeout(() => msSearch(false), 250); }
});
document.addEventListener("change", e => {
  if (e.target.id !== "mspaper" || !MS.m) return;
  MS.m.paper = e.target.value; msTouch();
  // Another paper is another shape: the area is picked again in it, starting on the old one.
  if (MS.mode === "locked") msStartCrop(); else { if (MS.rect) { const cx = MS.rect.x + MS.rect.w / 2, cy = MS.rect.y + MS.rect.h / 2; MS.rect.h = MS.rect.w / msAspect(); MS.rect.x = cx - MS.rect.w / 2; MS.rect.y = cy - MS.rect.h / 2; } msRectFit(); }
});
document.addEventListener("keydown", e => {
  if (e.target.id === "msq" && e.key === "Enter") { e.preventDefault(); const first = $(".msgol [data-msgo]"); if (first) first.click(); else msSearch(true); }
  if (e.target.id === "msq" && e.key === "Escape") { $(".msgol").hidden = true; }
});
// Saves the map. force: over a newer copy saved elsewhere (Keep mine); copy: as a new map (Save mine as a copy).
// Never throws: a failure shows on the save state with Retry, a conflict asks what to do (edit.js).
async function msSave(force = false, copy = false) {
  if (!MS.m) return;
  if (MS.ed) MS.ed.saving();
  try { const m = await post("/api/maps/save", { thumb: await msThumb(), id: copy ? "" : MS.m.id || "", v: copy ? undefined : MS.m.v || 0, force: !!force, title: copy ? `${MS.m.title} (my copy)`.slice(0, 120) : MS.m.title, crop: MS.m.crop, paper: MS.m.paper, base: MS.m.base, colors: MS.m.colors || null, units: MS.m.units || "mi", grid: MS.m.grid || null, legend: MS.m.legend !== false, actors: MS.m.actors || [], items: MS.m.items || [] });
    const was = copy ? "" : MS.m.id; MS.m.id = m.id; MS.m.v = m.v; MS.m.title = m.title; MS.m.created = m.created;
    // Who added each mark, from the server; the marks themselves stay as they are on screen (one may be mid-drawing).
    const pv = Object.fromEntries((m.items || []).map(x => [x.id, x.prov])); (MS.m.items || []).forEach(x => { if (pv[x.id]) x.prov = pv[x.id]; }); MS.dirty = false; msModeUi(); if (MS.ed) MS.ed.saved(); toast(copy ? `Saved as ${m.title}` : "Map saved");
    const hb = $("#mshist"); if (hb) hb.hidden = false; if (MD.sel) mdPanel();
    // The first save of a cropped map offers to keep its area offline (after its estimate); asked once a map.
    let asked = true; try { asked = !!localStorage.getItem("piquet.mapoff." + m.id); localStorage.setItem("piquet.mapoff." + m.id, "1"); } catch (_) {}
    if (!asked && MS.m.crop && MS.mode === "locked" && MS.m.base !== "topo") setTimeout(() => msOffKeep(), 400);
    if (!was) history.replaceState(null, "", "#maps=" + m.id);
  } catch (err) { if (MS.ed) MS.ed.failed(err); else toast(err.message); }
}
// Go to: MGRS or coordinates at once; a name from what Piquet keeps, then OpenStreetMap's search on request.
async function msSearch(web) {
  const q = ($("#msq") || {}).value || "", L = $(".msgol"); if (!L) return;
  if (q.trim().length < 2) { L.hidden = true; return; }
  if (!window.mgrs) { try { await mgLoad(); } catch (_) {} }
  const pt = mzParse(q), rows = [];
  if (pt) rows.push({ name: q.trim(), kind: "coordinates", lat: pt[0], lon: pt[1] });
  let d = { places: [] }; try { d = await api(`/api/places?q=${encodeURIComponent(q)}${web ? "&web=1" : ""}`); } catch (err) { d = { places: [], err: err.message }; }
  rows.push(...d.places);
  L.innerHTML = rows.map(p => `<button type="button" class="msgoi" data-msgo="${esc(JSON.stringify(p))}"><b>${esc(p.name)}</b> <span class="muted small">${esc(p.kind || "")}</span></button>`).join("")
    + (web ? (d.err ? `<p class="small err">${esc(d.err)}</p>` : d.credit ? `<p class="small faint">${esc(d.credit)}</p>` : "")
      : `<button type="button" class="msgoi small" data-msweb>Search OpenStreetMap for "${esc(q.trim())}" <span class="muted">(about 2 KB)</span></button>`)
    + (!rows.length && web && !d.err ? `<p class="small muted">Nothing found.</p>` : "");
  L.hidden = false;
}
function msGoTo(p) {
  const ml = MS.ml; $(".msgol").hidden = true; if (!ml) return;
  if (MS.mode === "locked") { toast("Change area first to go somewhere else"); return; }
  if (p.box && p.box.every(Number.isFinite)) ml.fitBounds([[p.box[0], p.box[1]], [p.box[2], p.box[3]]], { padding: 30, maxZoom: 15 });
  else ml.flyTo({ center: [p.lon, p.lat], zoom: p.kind === "country" ? 5 : p.kind === "state" ? 6 : p.kind === "coordinates" ? 13 : 11 });
}
// Closing or reloading the tab with changes not saved: edit.js asks the browser's question.

// ---- grid and scale. Miles or km: square cells from the crop's north-west corner (a part cell falls at the right or foot), columns lettered A, B, C along the
// top and rows numbered 1, 2, 3 down the left, so a place reads "C4". MGRS: the real 100 m, 1 km or 10 km lines with
// their figures at the edges. A scale bar in the units picked and a north arrow (the map is never turned).
const MS_GRID_MAX = 120;   // lines each way, at most
const MS_MGRS = [[100, "100 m"], [1000, "1 km"], [10000, "10 km"]];
function msGridUi() {
  const c = $("#msgridc"), m = MS.m; if (!c || !m) return;
  const u = m.units || "mi";
  // Taking the old box away blurs it, and it reports its old value as it goes: ignored while this redraws.
  MS.redraw = true;
  c.innerHTML = u === "mgrs"
    ? `<select id="msgrid" aria-label="Grid"><option value="">No grid</option>${MS_MGRS.map(([v, l]) => `<option value="${v}"${m.grid === v ? " selected" : ""}>Grid ${l}</option>`).join("")}</select>`
    : `<label class="small msgl2">Grid every <input id="msgrid" type="number" min="0" step="any" inputmode="decimal" value="${m.grid || ""}" placeholder="off" aria-label="Grid spacing"> ${u === "km" ? "km" : "mi"}</label>${msGridFits(m)}`;
  MS.redraw = false;
}
const msLetters = i => { let s = ""; i += 1; while (i > 0) { const r = (i - 1) % 26; s = String.fromCharCode(65 + r) + s; i = Math.floor((i - 1) / 26); } return s; };
function msGridData() {
  const m = MS.m, L = [], T = [];
  if (!m || !m.crop || !m.grid || MS.mode !== "locked") return { L, T };
  const [w, s, e, n] = m.crop;
  if ((m.units || "mi") === "mgrs") {
    if (!window.mgrs) return { L, T, wait: true };
    // Lines from a little past the crop, so each reaches the map's edge; figures from the crop's own edges.
    const G = mgGrid(w, s, e, n, 14, m.grid), px = (e - w) * .08, py = (n - s) * .08, GL = mgGrid(w - px, s - py, e + px, n + py, 14, m.grid);
    if (GL.lines.length >= 880) return { L: [], T: [], err: "That grid is too fine for this area: pick a larger spacing." };
    GL.lines.forEach(x => L.push({ c: x.c, k: x.k === "gzd" ? "gzd" : "g" }));
    G.labs.filter(x => x.k === "num").forEach(x => T.push({ c: x.c, t: x.t, a: x.e ? "top" : "left" }));
    return { L, T };
  }
  // A book's page draws its book's grid: the same origin (the book's top-left corner) and the same squares, so its
  // squares keep the book's letters and numbers.
  const [ow, on] = m.origin || [w, n], mlat = m.midlat != null ? m.midlat : (s + n) / 2;
  const km = m.grid * (m.units === "km" ? 1 : 1.609344), dlat = km / 111.32, dlon = km / (111.32 * Math.cos(mlat * Math.PI / 180));
  const i0 = Math.max(0, Math.floor((w - ow) / dlon + 1e-9)), i1 = Math.ceil((e - ow) / dlon - 1e-9), j0 = Math.max(0, Math.floor((on - n) / dlat + 1e-9)), j1 = Math.ceil((on - s) / dlat - 1e-9);
  if (i1 - i0 > MS_GRID_MAX || j1 - j0 > MS_GRID_MAX) return { L, T, err: `That grid is too fine for this area (${i1 - i0} by ${j1 - j0} squares): pick a larger spacing.` };
  for (let i = i0; i <= i1; i++) { const x = ow + i * dlon; if (x > w + 1e-9 && x < e - 1e-9) L.push({ c: [[x, s], [x, n]], k: "g" }); }
  for (let j = j0; j <= j1; j++) { const y = on - j * dlat; if (y < n - 1e-9 && y > s + 1e-9) L.push({ c: [[w, y], [e, y]], k: "g" }); }
  // Labels in each column's and row's middle, just inside the top and the left edge; rows counted from the top.
  // A part cell at the edge is labelled only when its middle is on the map.
  for (let i = i0; i < i1; i++) { const x = ow + (i + .5) * dlon; if (x > w && x < e) T.push({ c: [x, n], t: msLetters(i), a: "top" }); }
  for (let j = j0; j < j1; j++) { const y = on - (j + .5) * dlat; if (y < n && y > s) T.push({ c: [w, y], t: String(j + 1), a: "left" }); }
  return { L, T };
}
// ml: the map to draw on (the editor's, or the print's drawn off screen).
async function msGridDraw(ml = MS.ml, out = false) {
  if (!ml || (!out && (!ml.isStyleLoaded || !ml.isStyleLoaded()))) return;
  if (MS.m && (MS.m.units || "mi") === "mgrs" && MS.m.grid && !window.mgrs) { try { await mgLoad(); } catch (_) {} }
  const G = msGridData();
  if (G.err) toast(G.err);
  const L = { type: "FeatureCollection", features: G.L.map(x => ({ type: "Feature", properties: { k: x.k }, geometry: { type: "LineString", coordinates: x.c } })) };
  const T = { type: "FeatureCollection", features: G.T.map(x => ({ type: "Feature", properties: { t: x.t, a: x.a }, geometry: { type: "Point", coordinates: x.c } })) };
  if (ml.getSource("msgrid")) { ml.getSource("msgrid").setData(L); ml.getSource("msgridlab").setData(T); return; }
  const font = mzFont(ml), under = (ml.getStyle().layers || []).find(l => l.id.startsWith("mdpic-") || l.id === "md-fill");   // the grid under the drawings
  ml.addSource("msgrid", { type: "geojson", data: L }); ml.addSource("msgridlab", { type: "geojson", data: T });
  ml.addLayer({ id: "msgrid-case", type: "line", source: "msgrid", paint: { "line-color": "#fff", "line-width": 3, "line-opacity": .55 } }, under && under.id);
  ml.addLayer({ id: "msgrid", type: "line", source: "msgrid", paint: { "line-color": ["match", ["get", "k"], "gzd", "#C0392B", "#17202C"], "line-width": ["match", ["get", "k"], "gzd", 2, 1.3], "line-opacity": .85 } }, under && under.id);
  ml.addLayer({ id: "msgridlab", type: "symbol", source: "msgridlab", layout: { "text-field": ["get", "t"], "text-size": 14, "text-allow-overlap": true, "text-ignore-placement": true,
    "text-anchor": ["get", "a"], "text-offset": ["match", ["get", "a"], "top", ["literal", [0, .3]], ["literal", [.4, 0]]], ...(font ? { "text-font": font } : {}) },
    paint: { "text-color": "#17202C", "text-halo-color": "#fff", "text-halo-width": 2.2 } }, under && under.id);
}
// The scale bar: a round length in the units picked (km for MGRS), about a fifth of the map's width.
function msScale() {
  const ml = MS.ml, el = $(".msscale"), f = $(".msframe"); if (!ml || !el || el.hidden || !f.clientWidth) return;
  const y = f.clientHeight / 2, a = ml.unproject([0, y]), b = ml.unproject([100, y]);
  const R = 6371.0088, r = Math.PI / 180, dkm = 2 * R * Math.asin(Math.sqrt(Math.sin((b.lat - a.lat) * r / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin((b.lng - a.lng) * r / 2) ** 2));
  const mi = (MS.m.units || "mi") === "mi", per100 = mi ? dkm / 1.609344 : dkm, want = per100 * (f.clientWidth / 5) / 100;
  const nice = [.01, .02, .05, .1, .2, .25, .5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000].reduce((p, c) => Math.abs(c - want) < Math.abs(p - want) ? c : p);
  const px = nice / per100 * 100;
  let label = mi ? (nice < .25 ? `${Math.round(nice * 5280).toLocaleString()} ft` : `${nice} mi`) : (nice < 1 ? `${Math.round(nice * 1000)} m` : `${nice} km`);
  el.querySelector(".msbar").style.width = px.toFixed(0) + "px"; el.querySelector("span").textContent = label;
}
document.addEventListener("change", e => {
  if (!MS.m || !e.target.closest("#v-maps")) return;
  if (e.target.id === "msunits") { const was = MS.m.units || "mi"; MS.m.units = e.target.value;
    // Miles and km keep the spacing's length; MGRS starts at 1 km.
    if (MS.m.units === "mgrs") MS.m.grid = MS.m.grid ? 1000 : null;
    else if (was === "mgrs") MS.m.grid = null;
    else if (MS.m.grid) MS.m.grid = +(MS.m.grid * (was === "mi" ? 1.609344 : 1 / 1.609344)).toFixed(3);
    msTouch(); msGridUi(); msGridDraw(); msScale(); }
  if (e.target.id === "msgrid" && !MS.redraw && e.target.isConnected) { const v = parseFloat(e.target.value); MS.m.grid = v > 0 ? v : null; msTouch(); msGridDraw(); }
});

// The map as drawn, small (about 320 pixels across), for the list. Nothing when the browser keeps the drawing to itself.
function msThumb() {
  const ml = MS.ml; if (!ml) return Promise.resolve("");
  const grab = () => { try { const c = ml.getCanvas(); if (!c || !c.width) return "";
    const k = 320 / Math.max(c.width, c.height), t = document.createElement("canvas"); t.width = Math.round(c.width * k); t.height = Math.round(c.height * k);
    const g = t.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, t.width, t.height); g.drawImage(c, 0, 0, t.width, t.height); return t.toDataURL("image/jpeg", .8);
  } catch (_) { return ""; } };
  // Taken right after a frame is drawn, so the picture is the map as it stands.
  return new Promise(ok => { let done = false; const fin = () => { if (!done) { done = true; ok(grab()); } };
    ml.once("render", fin); ml.triggerRepaint(); setTimeout(fin, 1500); });
}

// Grid sizes that fit the area: squares whose columns fill its width exactly and whose rows fill its height to within a
// few per cent (the map is the paper's shape, so both cannot always be exact), in the units picked, to the hundredth.
function msGridFitList(m) {
  if (!m || !m.crop) return [];
  const [w, s, e, n] = m.crop, mid = (s + n) / 2, wk = mdKm([w, mid], [e, mid]), hk = mdKm([w, s], [w, n]), per = m.units === "km" ? 1 : 1.609344;
  const out = [];
  for (let cols = 2; cols <= 40; cols++) {
    const sz = wk / cols / per, rows = hk / (sz * per), off = Math.abs(rows - Math.round(rows)) / Math.max(1, Math.round(rows));
    if (Math.round(rows) < 2 || off > .03) continue;
    const r = sz >= 10 ? Math.round(sz * 10) / 10 : Math.round(sz * 100) / 100;
    if (!out.some(x => x.size === r)) out.push({ size: r, cols, rows: Math.round(rows) });
  }
  return out.slice(0, 10);
}
function msGridFits(m) {
  const L = msGridFitList(m); if (!L.length) return "";
  const u = m.units === "km" ? "km" : "mi";
  return `<select id="msgridfit" aria-label="Grid sizes that fit"><option value="">Sizes that fit</option>${L.map(x => `<option value="${x.size}"${m.grid === x.size ? " selected" : ""}>${x.size} ${u}: ${x.cols} × ${x.rows} squares</option>`).join("")}</select>`;
}
document.addEventListener("change", e => {
  if (e.target.id !== "msgridfit" || !MS.m || !e.target.value) return;
  MS.m.grid = +e.target.value; const i = $("#msgrid"); if (i) i.value = MS.m.grid; msTouch(); msGridDraw();
});

// ---- map books: the squares of the grid cut into pages, one square or a block of squares to a page.
function msBookGeo(m) {
  const [w, s, e, n] = m.crop, mlat = (s + n) / 2, km = m.units === "mgrs" ? m.grid / 1000 : m.grid * (m.units === "km" ? 1 : 1.609344);
  const dlat = km / 111.32, dlon = km / (111.32 * Math.cos(mlat * Math.PI / 180));
  return { w, s, e, n, dlat, dlon, nx: Math.ceil((e - w) / dlon - 1e-9), ny: Math.ceil((n - s) / dlat - 1e-9) };
}
// A page's area: its square or block, widened to the paper's shape with a little room round it, so the square is whole.
function msFitPaper([x0, y0, x1, y1], a) {
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, k = Math.cos(cy * Math.PI / 180);
  let wk = (x1 - x0) * k * 1.06, hk = (y1 - y0) * 1.06; if (wk / hk < a) wk = hk * a; else hk = wk / a;
  return [cx - wk / k / 2, cy - hk / 2, cx + wk / k / 2, cy + hk / 2].map(v => +v.toFixed(6));
}
function msMgrsName(lon, lat, d) {
  try { const r = window.mgrs.forward([lon, lat], d >= 10000 ? 1 : d >= 1000 ? 2 : 3), m = r.match(/^(\d{1,2}[A-Z])([A-Z]{2})(\d+)$/);
    return m ? `${m[1]} ${m[2]} ${m[3].slice(0, m[3].length / 2)} ${m[3].slice(m[3].length / 2)}` : r; } catch (_) { return ""; }
}
function msBookCells(per) {
  const m = MS.m, G = msBookGeo(m), a = msAspect(), out = [];
  for (let gy = 0; gy < Math.ceil(G.ny / per); gy++) for (let gx = 0; gx < Math.ceil(G.nx / per); gx++) {
    const x0 = G.w + gx * per * G.dlon, x1 = Math.min(G.e, x0 + per * G.dlon), y1 = G.n - gy * per * G.dlat, y0 = Math.max(G.s, y1 - per * G.dlat);
    const lastX = Math.min(G.nx, (gx + 1) * per) - 1, lastY = Math.min(G.ny, (gy + 1) * per);
    const cell = m.units === "mgrs" ? (msMgrsName((x0 + x1) / 2, (y0 + y1) / 2, m.grid) || `${gx + 1}-${gy + 1}`)
      : per === 1 ? msLetters(gx) + (gy + 1) : `${msLetters(gx * per)}${gy * per + 1}–${msLetters(lastX)}${lastY}`;
    out.push({ cell, crop: msFitPaper([x0, y0, x1, y1], a) });
  }
  return out;
}
function msBookHtml() {
  const m = MS.m; if (!m || MS.mode !== "locked") return "";
  const B = MS.book, pages = (B && B.pages) || [];
  if (m.parent) return `<h4>Book: ${esc((B && B.title) || "")}</h4><div class="list">${pages.map(p => `<a class="li mdli${p.id === m.id ? " on" : ""}" href="#maps=${esc(p.id)}">${esc(p.cell)} <span class="muted small">${p.n ? `${n(p.n)} mark${p.n === 1 ? "" : "s"}` : ""}</span></a>`).join("")}</div>`;
  if (!m.grid) return `<h4>Map book</h4><p class="small muted">Set a grid to cut the map into pages.</p>`;
  const per = MS.bper || (m.book && m.book.per) || 1, cnt = Math.ceil(msBookGeo(m).nx / per) * Math.ceil(msBookGeo(m).ny / per);
  return `<h4>Map book${pages.length ? ` <span class="muted">${pages.length} pages</span>` : ""}</h4>
    <div class="row small"><select id="msbper" aria-label="Squares a page">${[[1, "1 square a page"], [2, "2 × 2 squares a page"], [3, "3 × 3 squares a page"]].map(([v, l]) => `<option value="${v}"${per === v ? " selected" : ""}>${l}</option>`).join("")}</select>
    <button type="button" class="small" id="msbmake"${cnt > 80 ? " disabled" : ""}>${pages.length ? "Make again" : "Make"} ${n(cnt)} page${cnt === 1 ? "" : "s"}</button></div>
    ${cnt > 80 ? `<p class="small err">More than 80 pages: pick more squares a page or a larger grid.</p>` : ""}
    ${pages.length ? `<div class="list">${pages.map(p => `<a class="li mdli" href="#maps=${esc(p.id)}">${esc(p.cell)} <span class="muted small">${p.n ? `${n(p.n)} mark${p.n === 1 ? "" : "s"}` : ""}</span></a>`).join("")}</div><button type="button" class="small ghost" id="msbdrop">Undo the book</button>` : ""}`;
}
document.addEventListener("change", e => { if (e.target.id === "msbper") { MS.bper = +e.target.value; mdPanel(); } });
document.addEventListener("click", async e => {
  if (!e.target.closest("#v-maps")) return;
  if (e.target.closest("#msbmake")) {
    if (MS.m.book && !confirm("Make the pages again? A page whose square is still there keeps what is drawn on it; the others are deleted.")) return;
    if (MS.m.units === "mgrs" && !window.mgrs) { try { await mgLoad(); } catch (_) {} }
    if (MS.dirty || !MS.m.id) { await msSave(); if (!MS.m.id) return; }
    const per = MS.bper || (MS.m.book && MS.m.book.per) || 1;
    try { MS.book = await post("/api/maps/book/make", { map: MS.m.id, per, cells: msBookCells(per) }); MS.m.book = { pages: MS.book.pages.map(p => p.id), per };
      toast(`${MS.book.pages.length} pages made`); mdRender(); mdPanel(); } catch (err) { toast(err.message); }
    return; }
  if (e.target.closest("#msbdrop")) {
    // Its pages go to Recently deleted together, and come back as the book while the map has no other.
    try { await post("/api/maps/book/drop", { map: MS.m.id }); MS.book = null; delete MS.m.book; mdRender(); mdPanel(); toast("Book undone: its pages are in Recently deleted on the Maps list"); } catch (err) { toast(err.message); } }
});

// ---- offline areas: a U.S. state or a map's area, read ahead at the zooms picked (after the estimate), kept by Piquet.
let MSOFF_T = 0;
async function msOffLoad() {
  const box = $("#msoff"); if (!box) return;
  let d; try { d = await api("/api/offline"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const run = d.packs.some(p => p.running);
  box.innerHTML = `<p class="small muted">${n(d.tiles)} tiles kept · ${n(d.mb)} MB</p>
    <div class="row small msoffadd"><select id="msoffst" aria-label="State"><option value="">Pick a state</option>${d.states.map(x => `<option>${esc(x)}</option>`).join("")}</select>
      <select id="msoffbase" aria-label="Map"><option value="street">Street (also Dark and Night)</option><option value="sat">Satellite</option></select>
      <select id="msoffz" aria-label="Closest zoom">${[8, 10, 11, 12, 13, 14, 15].map(z => `<option value="${z}"${z === 12 ? " selected" : ""}>to zoom ${z}${z >= 14 ? " (streets)" : z >= 12 ? " (towns)" : " (roads)"}</option>`).join("")}</select>
      <button type="button" class="small" id="msoffgo">Download for offline</button></div>
    ${d.packs.length ? `<div class="list">${d.packs.map(p => `<div class="li msoffli"><div><b>${esc(p.name)}</b> <span class="muted small">${p.base === "sat" ? "Satellite" : "Street"} · zoom ${p.zmin}–${p.zmax}</span>
        <div class="lm">${n(p.kept || p.done || 0)} of ${n(p.tiles)} tiles · ${n(Math.round((p.bytes || 0) / 1e5) / 10)} MB · ${p.running ? "reading…" : p.status === "done" ? "ready offline" : "stopped"}${p.err ? ` · ${esc(p.err)}` : ""}</div></div><span class="spacer"></span>
        ${p.running ? `<button type="button" class="small" data-msoffstop="${esc(p.id)}">Stop</button>` : p.status !== "done" ? `<button type="button" class="small" data-msoffre="${esc(p.id)}">Resume</button>` : ""}<button type="button" class="small danger" data-msoffx="${esc(p.id)}" data-n="${esc(p.name)}">Remove…</button></div>`).join("")}</div>` : ""}
    <p class="small faint">Topo tiles are kept only as you view them: OpenTopoMap does not allow downloading in bulk.</p>`;
  clearTimeout(MSOFF_T); if (run && $("#msoff")) MSOFF_T = setTimeout(msOffLoad, 3000);
}
// Starting a download: its estimate first (tiles, megabytes, the disk left), then it runs on Piquet.
async function msOffStart(q, body) {
  if (!await askData("offline", q, null, "Download")) return false;
  try { await post("/api/offline/start", body); toast("Downloading for offline"); return true; } catch (e) { toast(e.message); return false; }
}
document.addEventListener("click", async e => {
  if (!e.target.closest("#v-maps")) return;
  if (e.target.closest("#msoffgo")) { const st = $("#msoffst").value, base = $("#msoffbase").value, z = +$("#msoffz").value;
    if (!st) { toast("Pick a state"); return; }
    if (await msOffStart({ state: st, base, zmax: Math.min(z, base === "sat" ? 15 : 14) }, { state: st, base, zmax: Math.min(z, base === "sat" ? 15 : 14) })) msOffLoad(); return; }
  const st = e.target.closest("[data-msoffstop]"); if (st) { await post("/api/offline/stop", { id: st.dataset.msoffstop }); msOffLoad(); return; }
  const x = e.target.closest("[data-msoffx]");
  if (x) { if (!confirm(`Remove ${x.dataset.n} from offline? Its tiles go unless another area keeps them.`)) return; await post("/api/offline/remove", { id: x.dataset.msoffx }); msOffLoad(); return; }
  const re = e.target.closest("[data-msoffre]");
  if (re) { const d = await api("/api/offline"), p = d.packs.find(q => q.id === re.dataset.msoffre); if (!p) return;
    const q = p.state ? { state: p.state, base: p.base, zmax: p.zmax, zmin: p.zmin } : { box: p.box.join(","), name: p.name, base: p.base, zmax: p.zmax, zmin: p.zmin };
    if (await msOffStart(q, { id: p.id, map: p.map, ...q, box: p.box })) msOffLoad(); return; }
  if (e.target.closest("[data-msoffkeep]")) { $("#msexpm").hidden = true; msOffKeep(); }
});
// This map's area kept offline: the zooms it is seen at, two closer and two farther, on its base.
async function msOffKeep(ask) {
  const m = MS.m; if (!m || !m.crop || !MS.ml) { toast("Pick the area first"); return; }
  if (!m.id) { await msSave(); if (!m.id) return; }
  const base = m.base === "sat" ? "sat" : "street", z = MS.ml.getZoom(), zmax = Math.min(base === "sat" ? 15 : 14, Math.ceil(z) + 2), zmin = Math.max(0, Math.floor(z) - 2);
  const q = { box: m.crop.join(","), name: m.title || "Map", base, zmax, zmin };
  await msOffStart(q, { map: m.parent || m.id, id: "map-" + m.id, box: m.crop, name: m.title || "Map", base, zmax, zmin });
  try { localStorage.setItem("piquet.mapoff." + m.id, "1"); } catch (_) {}
}
// Map mode's keys: 1 to 9 the tools in order, V select, T text, S the Symbols & Icons panel, Ctrl+D duplicate.
document.addEventListener("keydown", e => {
  if (MS.m && MD.sel && location.hash.startsWith("#maps=") && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d" && e.target.closest && !e.target.closest("input, textarea, select, [contenteditable], dialog")) { e.preventDefault(); toast(MD_NAV.dup(MD.sel)); return; }
  if (!MS.m || !location.hash.startsWith("#maps=") || e.ctrlKey || e.metaKey || e.altKey || !e.target.closest || e.target.closest("input, textarea, select, [contenteditable], dialog")) return;
  const k = e.key.toLowerCase(), B = $$("#v-maps [data-mdtool]");
  const b = /^[1-9]$/.test(k) ? B[+k - 1] : k === "v" ? B.find(x => x.dataset.mdtool === "select") : k === "t" ? B.find(x => x.dataset.mdtool === "text") : k === "s" ? B.find(x => x.dataset.mdtool === "sym") : null;
  if (b && !b.disabled) { e.preventDefault(); b.click(); }
});
