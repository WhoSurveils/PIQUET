/* ================= the PROSE Editor: an issue's pages in a full-window studio =================
   Opens like Editorial mode: the tools down the left, the issue's pages beside them, the page on a canvas to zoom, and
   the inspector on the right. Everything on a page can be picked: moved, resized, turned, copied, deleted, brought
   forward or sent back, its text typed in place, its colours taken from the book's own. Bars take a value, symbol rows
   gain or lose symbols, a map is drawn again with new bounds, frame or layers, and new pages come from any PROSE layout
   or a blank grid. Each change is kept on the issue's edit layer on the server at once (undo, redo and revert work on
   them), a changed figure asks for its source or marks its page DRAFT, and Save and score prints the issue again and
   has PIQB score it. The server decides what may be done; the studio only follows it.
   Saving is the editor's choice: the server keeps a copy of the layer from when the studio opened, Save keeps the
   changes since and Cancel puts the copy back. The Hand moves and zooms the page (two fingers zoom with any tool), so a
   tap picks something only with the Select tool. */
const PXS = { bid: "", no: 1, el: 0, v: null, cat: null, zoom: 0, tool: "sel", sym: "tank", fill: "", mapi: -1, busy: false, ed: null, drag: null, rows: null,
  pts: new Map(), pinch: null, pan: null };
const PXS_TOUCH = matchMedia("(pointer: coarse)").matches;
const pxs$ = s => document.querySelector("#pxstudio " + s);
const PXS_TOOLS = [["hand", "Hand", "H"], ["sel", "Select", "V"], ["text", "Text", "T"], ["box", "Box", "B"], ["callout", "Callout", ""], ["arrow", "Arrow", "A"], ["line", "Line", "L"],
  ["circle", "Circle", "O"], ["symbol", "Symbol", "S"], ["picture", "Picture", "P"]];
// The tools' icons, drawn for Piquet as in the other Studio modes.
const PXS_ICO = { hand: "M8 13V5.5a1.5 1.5 0 0 1 3 0V12M11 11V4a1.5 1.5 0 0 1 3 0v7M14 11V5.5a1.5 1.5 0 0 1 3 0V13M17 8.5a1.5 1.5 0 0 1 3 0V15a6 6 0 0 1-6 6h-1a6 6 0 0 1-5-2.7L5 14a1.5 1.5 0 0 1 2.5-1.7L8 13",
  sel: "M5 3l13 8-6 1.5 3.5 6.5-2.5 1.3-3.5-6.5L5 18z", text: "M5 6V4h14v2M12 4v16M9 20h6", box: "M4 6h16v12H4z", callout: "M4 5h16v10H10l-4 4v-4H4z",
  arrow: "M4 20 19 5M10 5h9v9", line: "M4 20 20 4", circle: "M12 4a8 8 0 1 1 0 16 8 8 0 0 1 0-16", symbol: "M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7z",
  picture: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15.5 8.5h.01", page: "M6 3h9l4 4v14H6zM14 3v5h5M12 11v6M9 14h6",
  findings: "M11 4a7 7 0 1 1 0 14 7 7 0 0 1 0-14M16 16l4.5 4.5M11 8v4M11 14.5h.01" };
const PXS_HELP = { hand: "<b>Drag</b> to move around the page | <b>Space</b> held does the same with any tool", sel: "<b>Click</b> to select | <b>Drag</b> to move | <b>Enter</b> types in place | <b>Right-click</b> for more",
  text: "<b>Click</b> where the words go", box: "<b>Drag</b> a corner to the opposite corner", callout: "<b>Drag</b> the box, then the pointer", arrow: "<b>Click</b> the start, then the end",
  line: "<b>Click</b> the start, then the end", circle: "<b>Drag</b> from the centre out", symbol: "<b>Click</b> to place the symbol in hand | Symbols & Icons picks another", picture: "<b>Click</b> where the picture goes" };
const PXS_KEYS = [["H, V, T, B, A, L, O, S, P", "Hand, Select, Text, Box, Arrow, Line, Circle, Symbol, Picture"], ["Space (held)", "Hand while held"], ["Arrow keys", "Nudge what is selected (Shift: ten times as far)"],
  ["Delete", "Delete what is selected"], ["Ctrl+D", "Duplicate"], ["[ and ]", "Send back one, bring forward one (Shift: to the back, to the front)"],
  ["Enter", "Type the selected text in place"], ["Escape", "Pick what holds it, then nothing"], ["+ and −", "Zoom"], ["Page Up, Page Down", "The page before, the page after"]];

function pxsDlg() {
  let d = document.getElementById("pxstudio");
  if (d) return d;
  d = document.createElement("dialog"); d.id = "pxstudio"; d.className = "laycustom"; d.setAttribute("aria-label", "PROSE Editor");
  d.innerHTML = `<nav class="stfmenu pxsmbar" id="pxsmbar" aria-label="Menus">${["File", "Edit", "Object", "Page", "View", "Help"].map(n => `<button type="button" data-pxsmb="${n}" aria-haspopup="menu">${n}</button>`).join("")}</nav><div class="edw edleft pxsw">
    <header class="edtop"><button type="button" id="pxscancel">Cancel</button><img class="edbrand" src="/favicon.svg" alt=""><b class="edname" id="pxsname">PROSE Editor</b><span class="small" id="pxsst"></span><span class="small" id="pxsmsg" aria-live="polite"></span>
      <span class="edsep"></span><button type="button" id="pxsundo" aria-label="Undo"><span class="edic">↶</span><span class="edlab"> Undo</span></button><button type="button" id="pxsredo" aria-label="Redo"><span class="edic">↷</span><span class="edlab"> Redo</span></button>
      <select id="pxspgsel" class="pxsphone" data-keep aria-label="Page"></select>
      <span class="spacer"></span>
      <span class="pxszoom"><button type="button" id="pxszo" aria-label="Zoom out">−</button><button type="button" id="pxszfit" aria-label="Fit the page">Fit</button><button type="button" id="pxszi" aria-label="Zoom in">+</button></span>
      <div class="edmorew"><button type="button" id="pxsmore" aria-label="More" aria-haspopup="true" aria-expanded="false">⋯</button>
        <div class="edmorem" id="pxsmorem" hidden role="menu">
          <button type="button" id="pxsscorem">Save and score</button>
          <button type="button" id="pxscmp">Compare with the generated page</button>
          <button type="button" id="pxsrevp">Revert this page</button><button type="button" id="pxsreva">Revert all</button>
          <button type="button" id="pxsfind">Findings</button>
          <button type="button" id="pxskeys">Shortcuts <kbd>?</kbd></button></div></div>
      <button type="button" class="pxswide" id="pxsscore">Save and score</button>
      <button type="button" class="primary" id="pxssave" disabled>Save</button></header>
    <nav class="edrail" id="pxsrail" aria-label="Tools"></nav>
    <div class="edctx" id="pxsctx" role="toolbar" aria-label="Selected" hidden></div>
    <aside class="edl"><div class="edlh"><b>Pages</b><button type="button" class="small" id="pxsnewp">＋ New page</button></div><div class="dlg-b pxspages" id="pxspages"></div></aside>
    <div class="edc pxsc" id="pxsc"><div class="pxscan" id="pxscan"><div class="pxspage" id="pxspage"></div><div class="pxssel" id="pxssel" hidden></div><div class="pxsguides" id="pxsguides"></div></div><div class="pxscmp" id="pxscmpv" hidden></div></div>
    <aside class="edrt pxsinsp" id="pxsinsp"></aside>
    <nav class="edbot" id="pxsbot" aria-label="Editor"><button type="button" data-pxsbot="pages">Pages</button><button type="button" data-pxsbot="fit">Fit</button><button type="button" data-pxsbot="insp">Inspect</button></nav>
  </div><div class="stfhelp" id="pxshelp"></div><footer class="stfstatus" id="pxsstatus"></footer><dialog id="pxsdlg" aria-label="PROSE Editor"></dialog>`;
  document.body.appendChild(d);
  pxsWire(d);
  d.querySelector("#pxsmbar").addEventListener("click", e => { const b = e.target.closest("[data-pxsmb]"); if (!b) return; const r = b.getBoundingClientRect(); stMenu(r.left, r.bottom + 2, pxsMenus()[b.dataset.pxsmb](), b); });
  return d;
}
// The help bar's line for the tool in hand, and the menus: each item presses a button the editor already has.
function pxsChrome() { pxsStatus(); pxsGridShow(); const h = pxs$("#pxshelp"); if (!h) return; h.hidden = !STF.help; h.innerHTML = PXS_HELP[PXS.tool] || ""; }
function pxsMenus() {
  const click = id => () => { const b = pxs$(id); if (b && !b.disabled) b.click(); }, key = (k, o = {}) => () => pxs$("#pxsc").dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, ...o }));
  const tool = k => () => { const b = pxs$(`[data-pxstool="${k}"]`); if (b) b.click(); };
  return {
    File: () => [{ label: "Save", run: click("#pxssave") }, { label: "Save and score", run: click("#pxsscore") }, "-", { label: "Compare with the generated page", run: click("#pxscmp") }, { label: "Findings", run: click("#pxsfind") }, "-", { label: "Close", run: click("#pxscancel") }],
    Edit: () => [{ label: "Undo", key: "Ctrl Z", run: click("#pxsundo") }, { label: "Redo", key: "Ctrl Y", run: click("#pxsredo") }, "-", { label: "Duplicate", key: "Ctrl D", run: key("d", { ctrlKey: true }) }, { label: "Delete", key: "Del", run: key("Delete") }],
    Page: () => [{ label: "New page", run: click("#pxsnewp") }, { label: "Revert this page", run: click("#pxsrevp") }, { label: "Revert all", run: click("#pxsreva") }],
    View: () => [{ label: "Zoom in", key: "+", run: click("#pxszi") }, { label: "Zoom out", key: "−", run: click("#pxszo") }, { label: "Fit the page", run: click("#pxszfit") }, "-",
      ...PXS_TOOLS.map(([k, l, kk]) => ({ label: l + " tool", key: kk, run: tool(k) })), "-", { label: (STF.help ? "Hide" : "Show") + " the help bar", run: () => { stHelpToggle(); pxsChrome(); } }, "-",
      ...[["smart", "Smart guides"], ["page", "Snap to page"], ["grid", "Snap to grid"]].map(([k, l]) => ({ label: l + (PXS_SNAP[k] ? "  ✓" : ""), run: () => pxsSnapSet(k) }))],
    Object: () => [...PXS_ALIGN.map(([k, l]) => ({ label: l + " to the page", run: () => pxsAlign(k) })), "-", { label: "Bring to front", key: "Shift ]", run: key("]", { shiftKey: true }) }, { label: "Bring forward", key: "]", run: key("]") }, { label: "Send backward", key: "[", run: key("[") }, { label: "Send to back", key: "Shift [", run: key("[", { shiftKey: true }) }],
    Help: () => [{ label: "Shortcuts", key: "?", run: click("#pxskeys") }, { label: "Learn the Studio", run: () => { click("#pxscancel")(); openTour(false, { learn: true }); } }] };
}

// ---------------------------------------------------------------- opening, loading and drawing
async function pxStudio(bid, no, el) {
  const d = pxsDlg();
  PXS.bid = bid; PXS.no = +no || 0; PXS.el = +el || 0;
  if (!PXS.cat) { try { PXS.cat = await api("/api/prose/studio"); } catch (e) { toast(e.message); return; } }
  if (PXS.ed) PXS.ed.close();
  PXS.ed = edReg("prose:" + bid, { label: "PROSE Editor", kind: "prose", id: () => bid, el: () => pxs$("#pxsst"), manual: true,
    save: async () => { await pxsKeep(); if (PXS.ed.st === "saving") PXS.ed.set(PXS.v && PXS.v.pending ? "dirty" : "saved"); },
    snapshot: () => ({}), active: () => d.open, keys: PXS_KEYS, nokeys: [] });
  if (!d.open) d.showModal();
  PXS.tool = PXS_TOUCH ? "hand" : "sel"; PXS.zoom = 0;
  pxsRail();
  await pxsLoad();
  if (PXS.v && !PXS.ro) { try { const r = await post("/api/prose/op", { id: bid, op: "session", act: "begin" }); pxsStatus(r.pending); } catch (e) { toast(e.message); } }
}
// The Save button and the status follow how many changes the open session holds.
function pxsStatus(n) {
  if (PXS.v) PXS.v.pending = n;
  const b = pxs$("#pxssave"); b.disabled = !n || PXS.ro; b.textContent = n ? `Save (${n})` : "Save";
  b.setAttribute("aria-label", n ? `Save ${n} change${n === 1 ? "" : "s"}` : "Nothing to save");
  if (!PXS.ed) return;
  if (n) PXS.ed.set("dirty"); else if (PXS.ed.st !== "saved") PXS.ed.set("saved");
}
async function pxsKeep() {
  if (!PXS.v || !PXS.v.pending) return true;
  try { await post("/api/prose/op", { id: PXS.bid, op: "session", act: "keep" }); } catch (e) { toast(e.message); return false; }
  PXS.v.pending = 0; PXS.ed.saved(); pxsStatus(0); pxsMsg("Saved");
  try { await post("/api/prose/op", { id: PXS.bid, op: "session", act: "begin" }); } catch (_) {}
  return true;
}
// Leaving the studio: with unsaved changes, Save, Discard or keep editing. True when it closed.
function pxsClose() {
  const d = pxs$("#pxsdlg"), n_ = PXS.v && !PXS.ro ? PXS.v.pending || 0 : 0;
  if (!n_) { pxsDlg().close(); return Promise.resolve(true); }
  return new Promise(res => {
    d.innerHTML = `<div class="dlg-h"><h2>Save your changes?</h2></div><div class="dlg-b"><p>${n_} change${n_ === 1 ? "" : "s"} since the editor opened.</p></div>
      <div class="dlg-f"><button type="button" class="ghost" data-pxsq="">Keep editing</button><span class="spacer"></span><button type="button" data-pxsq="discard">Discard</button><button type="button" class="primary" data-pxsq="keep">Save</button></div>`;
    d.onclick = async e => {
      const b = e.target.closest("[data-pxsq]"); if (!b) return;
      const k = b.dataset.pxsq; d.close();
      if (!k) return res(false);
      if (k === "keep") { if (!await pxsKeep()) return res(false); }
      else { try { await post("/api/prose/op", { id: PXS.bid, op: "session", act: "discard" }); } catch (e_) { toast(e_.message); return res(false); }
        PXS.v.pending = 0; PXS.ed.discard(); toast(`${n_} change${n_ === 1 ? "" : "s"} discarded`); }
      pxsDlg().close(); res(true);
    };
    d.showModal();
  });
}
async function pxsLoad(keepSel = true) {
  const want = PXS.no || 1;
  let v, svg;
  try {
    v = await api(`/api/prose/pageview?id=${encodeURIComponent(PXS.bid)}&no=${want}`);
    PXS.no = v.page;
    svg = await fetch(`/api/prose/page?id=${encodeURIComponent(PXS.bid)}&no=${PXS.no}&draft=1`, { credentials: "same-origin", headers: { "X-Piquet": "1" } })
      .then(r => { if (!r.ok) throw new Error("Page not found"); return r.text(); });
  } catch (e) { toast(e.message); return; }
  PXS.v = v; PXS.n = (PXS.n || 0) + 1;
  const b = v.build, locked = ["APPROVED / SIGNED", "SENT", "REVOKED", "SUPERSEDED"].includes(b.status);
  PXS.ro = ["REVOKED", "SUPERSEDED"].includes(b.status);
  pxs$("#pxsname").textContent = `PROSE issue of ${pxWhen(b.at)}${b.rev > 1 ? `, rev. ${b.rev}` : ""} · ${b.status}${locked && !PXS.ro ? " (edits make a new revision)" : ""}`;
  pxs$("#pxsundo").disabled = !v.n || PXS.ro; pxs$("#pxsredo").disabled = !(v.of > v.n) || PXS.ro;
  for (const id of ["#pxsscore", "#pxsscorem"]) { pxs$(id).disabled = !v.n || PXS.ro; pxs$(id).title = v.n ? `Print the issue with its ${v.n} edit${v.n === 1 ? "" : "s"} and score it with PIQB` : "No edits to score"; }
  pxsStatus(v.pending || 0);
  const page = pxs$("#pxspage"); page.innerHTML = "";
  const node = pxSafeSvg(svg); if (node) page.appendChild(node); else page.innerHTML = `<p class="err">This page could not be drawn.</p>`;
  PXS.svg = node;
  pxsZoom(PXS.zoom || 0);
  pxsPages();
  if (!keepSel || (PXS.el && !pxsNode(PXS.el))) PXS.el = 0;
  pxsSelect(PXS.el, true);
  if (PXS.cmp) pxsCompare(true);
}
const pxsNode = el => el && PXS.svg ? PXS.svg.querySelector(`[data-pq="${el}"]`) : null;
// z 0 fits the page; with (cx, cy) the point of the page under them stays put (a pinch, Ctrl+wheel).
function pxsZoom(z, cx, cy) {
  const c = pxs$("#pxsc"), W = PXS.cat.page.w, H = PXS.cat.page.h, p = pxs$("#pxspage");
  const fit = Math.max(.15, Math.min((c.clientWidth - 40) / W, (c.clientHeight - 40) / H));
  let rel = null;
  if (cx != null) { const r = p.getBoundingClientRect(); if (r.width) rel = [(cx - r.left) / r.width, (cy - r.top) / r.height]; }
  PXS.zoom = z; const k = z || fit; PXS.k = k; pxsStatus(); pxsGridShow();
  p.style.width = `${W * k}px`; p.style.height = `${H * k}px`;
  if (rel) { const r = p.getBoundingClientRect(); c.scrollLeft += r.left + rel[0] * r.width - cx; c.scrollTop += r.top + rel[1] * r.height - cy; }
  pxs$("#pxszfit").textContent = z ? `${Math.round(k * 100)}%` : "Fit";
  pxsSelBox();
}
const PXS_ZMAX = 6;
function pxsRail() {
  pxs$("#pxsrail").innerHTML = PXS_TOOLS.map(([k, l, key]) => `<button type="button" data-pxstool="${k}"${PXS.tool === k ? ' class="on"' : ""} aria-pressed="${PXS.tool === k}" title="${l}${key ? ` (${key})` : ""}"><span class="pxsico">${stIc(PXS_ICO[k])}</span><span>${l}</span></button>`).join("")
    + `<i></i><button type="button" data-pxstool="page" title="New page"><span class="pxsico">${stIc(PXS_ICO.page)}</span><span>Page</span></button>`
    + `<button type="button" data-pxstool="findings"${PXS.findOn ? ' class="on"' : ""} aria-pressed="${!!PXS.findOn}" title="Findings on this page"><span class="pxsico">${stIc(PXS_ICO.findings)}</span><span>Findings</span></button>`;
  const c = pxs$("#pxsc"); if (c) c.dataset.tool = PXS.tool;
  pxsChrome();
}
function pxsPages() {
  const v = PXS.v; if (!v) return;
  const src = p => `/api/prose/page?id=${encodeURIComponent(PXS.bid)}&no=${p.no}&draft=1&v=${PXS.n}`;
  pxs$("#pxspages").innerHTML = `<ol class="pxsplist">${v.pages.map((p, i) => `<li class="pxsp${p.no === PXS.no ? " on" : ""}">
      <button type="button" class="pxsthumb" data-pxspg="${p.no}" aria-label="Page ${p.pos}: ${esc(p.title || "")}"${p.no === PXS.no ? ' aria-current="page"' : ""}><img loading="lazy" src="${src(p)}" alt=""></button>
      <div class="pxspm"><b>${p.pos}</b> <span>${esc(p.title || "")}</span>${p.new ? ` <span class="pxstag">new</span>` : ""}${p.unsourced ? ` <span class="pxstag pxsdraft">DRAFT</span>` : p.released ? ` <span class="pxstag">released</span>` : ""}
        <span class="pxspa"><button type="button" class="small ghost" data-pxspmv="${p.no}|-1" aria-label="Move page ${p.pos} up"${i ? "" : " disabled"}>↑</button><button type="button" class="small ghost" data-pxspmv="${p.no}|1" aria-label="Move page ${p.pos} down"${i < v.pages.length - 1 ? "" : " disabled"}>↓</button>
        <button type="button" class="small ghost" data-pxspdup="${p.no}" aria-label="Copy page ${p.pos}">⧉</button><button type="button" class="small ghost" data-pxspdel="${p.no}" aria-label="Delete page ${p.pos}"${v.pages.length > 1 ? "" : " disabled"}>✕</button></span></div></li>`).join("")}</ol>`;
  pxs$("#pxspgsel").innerHTML = v.pages.map(p => `<option value="${p.no}"${p.no === PXS.no ? " selected" : ""}>p. ${p.pos} ${esc(p.title || "")}</option>`).join("");
}

// ---------------------------------------------------------------- picking
function pxsPickable(t) {
  if (!t || !PXS.svg || !PXS.svg.contains(t)) return null;
  if (t.closest('[data-pxkey="1"]')) t = t.closest('[data-pxkey="1"]');
  let e = t.closest("[data-pq]");
  if (e && e.tagName.toLowerCase() === "tspan") e = e.parentNode.closest("[data-pq]");
  if (!e || e === PXS.svg) return null;
  return e;
}
function pxsMapAt(px, py) {
  return (PXS.v.maps || []).findIndex(m => m.frame && px >= m.frame[0] && px <= m.frame[0] + m.frame[2] && py >= m.frame[1] && py <= m.frame[1] + m.frame[3]);
}
function pxsSelect(el, quiet) {
  PXS.el = +el || 0; PXS.rows = null;
  const n = pxsNode(PXS.el);
  if (n && n.closest("svg svg") && n.closest("svg svg") !== PXS.svg) {        // inside the base map: the map itself is picked
    const r = pxsPageBox(n); PXS.mapi = pxsMapAt(r.x + r.w / 2, r.y + r.h / 2); PXS.el = 0;
  } else if (n) { const r = pxsPageBox(n); PXS.mapi = pxsMapAt(r.x + r.w / 2, r.y + r.h / 2); }
  else if (!quiet) PXS.mapi = -1;
  pxsSelBox(); pxsCtx(); pxsInspect();
  if (n && !quiet) announce(`${pxsKind(n)} selected`);
}
function pxsKind(n) {
  const t = n.tagName.toLowerCase();
  if (n.getAttribute("data-sym")) return "Symbol";
  if (n.getAttribute("data-pxkey")) return "Symbol key";
  return { text: "Text", rect: "Box", circle: "Circle", ellipse: "Ellipse", line: "Line", polyline: "Line", polygon: "Shape", path: "Shape", image: "Picture", g: "Group", use: "Symbol", a: "Link", svg: "Drawing" }[t] || t;
}
// an element's box on the page, in page units
function pxsPageBox(n) {
  const r = n.getBoundingClientRect(), root = PXS.svg.getBoundingClientRect(), k = root.width / PXS.cat.page.w;
  return { x: (r.left - root.left) / k, y: (r.top - root.top) / k, w: r.width / k, h: r.height / k };
}
function pxsSelBox() {
  const box = pxs$("#pxssel"), n = pxsNode(PXS.el);
  if (!n) { box.hidden = true; return; }
  const r = n.getBoundingClientRect(), c = pxs$("#pxscan").getBoundingClientRect();
  box.hidden = false;
  Object.assign(box.style, { left: `${r.left - c.left - 2}px`, top: `${r.top - c.top - 2}px`, width: `${r.width + 4}px`, height: `${r.height + 4}px` });
  const t = n.tagName.toLowerCase(), fixed = PXS.ro;
  box.innerHTML = fixed ? "" : `${["nw", "ne", "sw", "se"].map(h => `<i class="pxsh pxsh-${h}" data-pxsh="${h}"></i>`).join("")}${["text", "rect", "g", "path", "image", "polygon", "use"].includes(t) ? `<i class="pxsrot" data-pxsh="rot" title="Turn"></i>` : ""}`;
  // an arrow: its start, end and bend as handles to drag
  if (!fixed && n.getAttribute("data-arrow") && !n.getAttribute("transform")) {
    const root = PXS.svg.getBoundingClientRect(), k = root.width / PXS.cat.page.w, P = pxsArrowPts(n), bend = !["straight", "zigzag"].includes(n.getAttribute("data-arrow"));
    box.innerHTML += [["a", P[0], "Start"], ["b", P[1], "End"], ...(bend ? [["c", P[2], n.getAttribute("data-arrow") === "arc" ? "Height" : "Bend"]] : [])]
      .map(([w, [x, y], lab]) => `<i class="pxsah${w === "c" ? " pxsah-c" : ""}" data-pxsah="${w}" title="${lab}" style="left:${(root.left + x * k - r.left + 2).toFixed(1)}px;top:${(root.top + y * k - r.top + 2).toFixed(1)}px"></i>`).join("");
  }
}

// ---------------------------------------------------------------- committing a change
async function pxsSend(url, body, then) {
  if (PXS.ro) { toast("This revision is closed: open the current one."); return null; }
  try { const r = await post(url, Object.assign({ id: PXS.bid }, body)); if (then !== false) await pxsLoad(); else pxsStatus((PXS.v.pending || 0) + 1); return r; }
  catch (e) {
    if (url === "/api/prose/edit" && /prints the figure|needs the link|Say why the figure/.test(e.message)) return pxsFigure(body, e.message);
    toast(e.message); await pxsLoad(); return null;
  }
}
const pxsSet = (el, prop, value, extra) => pxsSend("/api/prose/edit", Object.assign({ page: PXS.no, el, prop, value }, extra || {}));
const pxsOp = (op, body, then) => pxsSend("/api/prose/op", Object.assign({ op, page: PXS.no }, body), then);
// a figure changed: its new value and source, or the page goes DRAFT
function pxsFigure(body, why) {
  return new Promise(res => {
    const d = pxs$("#pxsdlg"), nums = String(body.value || "").match(/\d[\d,.]*/g) || [];
    d.innerHTML = `<div class="dlg-h"><h2>A figure changes</h2></div><div class="dlg-b"><p>${esc(why)}</p>
      <label class="lw">New value of the figure<input id="pxsfv" value="${esc(body.claim_value || nums[0] || "")}"></label>
      <label class="lw">Source link<input id="pxsfs" type="url" placeholder="https://" value="${esc(body.source || "")}"></label>
      <label class="lw">Why it changes<input id="pxsfr" value="${esc(body.reason || "")}"></label>
      <p class="small">Without a source the page prints DRAFT.</p></div>
      <div class="dlg-f"><button type="button" class="ghost" data-pxsf="">Cancel</button><span class="spacer"></span><button type="button" data-pxsf="draft">Save as DRAFT</button><button type="button" class="primary" data-pxsf="src">Save with its source</button></div>`;
    d.onclick = async e => {
      const b = e.target.closest("[data-pxsf]"); if (!b) return;
      const k = b.dataset.pxsf, val = d.querySelector("#pxsfv").value, src = d.querySelector("#pxsfs").value.trim(), why_ = d.querySelector("#pxsfr").value;
      if (k === "src" && !/^https?:\/\/\S+$/.test(src)) { toast("Give the link to its source, or save as DRAFT."); return; }
      d.close();
      if (!k) { await pxsLoad(); return res(null); }
      res(await pxsSend("/api/prose/edit", Object.assign({}, body, { claim_value: val, source: k === "src" ? src : "", reason: why_, draft: k === "draft" })));
    };
    d.showModal(); d.querySelector("#pxsfv").focus();
  });
}

// how a move by (dx, dy) on screen is written for this element
function pxsMoveOf(n, cdx, cdy) {
  const t = n.tagName.toLowerCase();
  const inv = (m, x, y) => { const p = new DOMPoint(x, y).matrixTransform(m.inverse()); return [p.x, p.y]; };
  const par = n.parentNode.getScreenCTM(), own = n.getScreenCTM();
  const [ax, ay] = inv(par, 0, 0), [bx, by] = inv(par, cdx, cdy), dx = bx - ax, dy = by - ay;
  const r1 = v => Math.round(v * 10) / 10;
  if ((t === "circle" || t === "ellipse") && !n.getAttribute("transform")) {
    const [ox, oy] = inv(own, 0, 0), [qx, qy] = inv(own, cdx, cdy);
    return [["cx", r1(+n.getAttribute("cx") + qx - ox)], ["cy", r1(+n.getAttribute("cy") + qy - oy)]];
  }
  const tr = (n.getAttribute("transform") || "").trim(), m = tr.match(/^translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*\)(.*)$/);
  return [["transform", m ? `translate(${r1(+m[1] + dx)} ${r1(+m[2] + dy)})${m[3]}` : `translate(${r1(dx)} ${r1(dy)}) ${tr}`.trim()]];
}
async function pxsCommit(changes) {
  for (const [k, v] of changes) { const r = await pxsSet(PXS.el, k, String(v), {}); if (!r) return; }
}
async function pxsNudge(dx, dy) {
  const n = pxsNode(PXS.el); if (!n) return;
  const k = n.getScreenCTM().a || 1;
  await pxsCommit(pxsMoveOf(n, dx * k, dy * k));
}

// ---------------------------------------------------------------- dragging, resizing, turning, snapping
function pxsSnaps(skip) {
  const xs = PXS_SNAP.page ? [36, PXS.cat.page.w / 2, PXS.cat.page.w - 36] : [], ys = PXS_SNAP.page ? [46, PXS.cat.page.h / 2, PXS.cat.page.h - 64] : [];
  let k = 0;
  if (PXS_SNAP.smart) for (const e of PXS.svg.querySelectorAll("[data-pq]")) {
    if (e === skip || skip.contains(e) || e.contains(skip) || e.closest("svg svg") !== null && e.closest("svg svg") !== PXS.svg) continue;
    if (++k > 500) break;
    const r = pxsPageBox(e); if (r.w > PXS.cat.page.w * .9 || (!r.w && !r.h)) continue;
    xs.push(r.x, r.x + r.w / 2, r.x + r.w); ys.push(r.y, r.y + r.h / 2, r.y + r.h);
  }
  return { xs, ys };
}
function pxsSnap(r, S, tol = 5) {
  let bx = 0, by = 0, gx = null, gy = null, best = tol + 1;
  for (const v of [r.x, r.x + r.w / 2, r.x + r.w]) for (const s of S.xs) if (Math.abs(s - v) < best) { best = Math.abs(s - v); bx = s - v; gx = s; }
  if (PXS_SNAP.grid) { const g = Math.round(r.x / PXS_GRID) * PXS_GRID; if (Math.abs(g - r.x) < best) { best = Math.abs(g - r.x); bx = g - r.x; gx = null; } }
  best = tol + 1;
  for (const v of [r.y, r.y + r.h / 2, r.y + r.h]) for (const s of S.ys) if (Math.abs(s - v) < best) { best = Math.abs(s - v); by = s - v; gy = s; }
  if (PXS_SNAP.grid) { const g = Math.round(r.y / PXS_GRID) * PXS_GRID; if (Math.abs(g - r.y) < best) { best = Math.abs(g - r.y); by = g - r.y; gy = null; } }
  return { bx, by, gx, gy };
}
function pxsGuides(gx, gy) {
  const k = PXS.k, g = pxs$("#pxsguides"), off = pxs$("#pxspage").offsetLeft, top = pxs$("#pxspage").offsetTop;
  g.innerHTML = (gx != null ? `<i class="pxsgv" style="left:${off + gx * k}px;top:${top}px;height:${PXS.cat.page.h * k}px"></i>` : "")
    + (gy != null ? `<i class="pxsgh" style="top:${top + gy * k}px;left:${off}px;width:${PXS.cat.page.w * k}px"></i>` : "");
}
function pxsDown(e) {
  if (e.button !== 0 || PXS.ro) return;
  const h = e.target.closest("[data-pxsh]"), n = pxsNode(PXS.el);
  if (PXS.tool !== "sel") { pxsPlace(e); return; }
  const ah = e.target.closest("[data-pxsah]");
  if (ah && n) { e.preventDefault(); PXS.adrag = { which: ah.dataset.pxsah, n, el: ah, x0: e.clientX, y0: e.clientY, l: parseFloat(ah.style.left), t: parseFloat(ah.style.top), pts: pxsArrowPts(n) }; pxs$("#pxsc").setPointerCapture(e.pointerId); return; }
  if (h && n) { e.preventDefault(); pxsStart(e, n, h.dataset.pxsh); return; }
  const t = pxsPickable(document.elementFromPoint(e.clientX, e.clientY));
  if (!t) {
    // the base map, or the page: the map's tools if a map is here
    const root = PXS.svg && PXS.svg.getBoundingClientRect();
    if (root) { const k = root.width / PXS.cat.page.w, i = pxsMapAt((e.clientX - root.left) / k, (e.clientY - root.top) / k); PXS.el = 0; PXS.mapi = i; pxsSelBox(); pxsCtx(); pxsInspect(); }
    return;
  }
  if (+t.dataset.pq !== PXS.el) pxsSelect(+t.dataset.pq);
  if (+t.dataset.pq !== PXS.el) return;                                          // the base map: its tools, never dragged
  e.preventDefault();
  pxsStart(e, t, "move");
}
function pxsStart(e, n, how) {
  if (n.getAttribute("data-pxmark") === "1" || n.closest('[data-pxmark="1"]')) { pxsMsg("Piquet sets this mark"); return; }
  const r = pxsPageBox(n);
  PXS.drag = { how, n, x0: e.clientX, y0: e.clientY, r, tr: n.getAttribute("transform") || "", S: how === "move" ? pxsSnaps(n) : null, moved: false };
  pxs$("#pxsc").setPointerCapture(e.pointerId);
}
function pxsMove(e) {
  if (PXS.adrag) return pxsAMove(e);
  const D = PXS.drag; if (!D) return;
  let dx = e.clientX - D.x0, dy = e.clientY - D.y0;
  if (!D.moved && Math.hypot(dx, dy) < 3) return;
  D.moved = true;
  const k = PXS.k;
  if (D.how === "move") {
    const sn = e.altKey ? { bx: 0, by: 0 } : pxsSnap({ x: D.r.x + dx / k, y: D.r.y + dy / k, w: D.r.w, h: D.r.h }, D.S);
    dx += sn.bx * k; dy += sn.by * k; pxsGuides(sn.gx, sn.gy);
    D.dx = dx; D.dy = dy;
    const par = D.n.parentNode.getScreenCTM(), a = new DOMPoint(0, 0).matrixTransform(par.inverse()), b = new DOMPoint(dx, dy).matrixTransform(par.inverse());
    D.n.setAttribute("transform", `translate(${b.x - a.x} ${b.y - a.y}) ${D.tr}`);
  } else if (D.how === "rot") {
    const sel = pxs$("#pxssel").getBoundingClientRect();
    const cx = sel.left + sel.width / 2, cy = sel.top + sel.height / 2;
    let ang = Math.atan2(e.clientY - cy, e.clientX - cx) * 180 / Math.PI + 90;
    if (e.shiftKey) ang = Math.round(ang / 15) * 15;
    D.ang = Math.round(ang);
    const par = D.n.parentNode.getScreenCTM(), p = new DOMPoint(cx, cy).matrixTransform(par.inverse());
    D.c = [Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10];
    D.n.setAttribute("transform", `rotate(${D.ang} ${D.c[0]} ${D.c[1]}) ${D.tr}`);
    pxsMsg(`${D.ang}°`);
  } else {
    // a corner: the box grows from the opposite corner, kept to its shape for symbols, text and groups
    const sx = D.how.includes("e") ? 1 : -1, sy = D.how.includes("s") ? 1 : -1;
    let w = Math.max(4, D.r.w + sx * dx / k), h = Math.max(4, D.r.h + sy * dy / k);
    const keep = !["rect", "image", "ellipse"].includes(D.n.tagName.toLowerCase()) || e.shiftKey;
    if (keep) { const s = Math.max(w / D.r.w, h / D.r.h); w = D.r.w * s; h = D.r.h * s; }
    D.sw = w / D.r.w; D.sh = h / D.r.h;
    const ox = sx > 0 ? D.r.x : D.r.x + D.r.w, oy = sy > 0 ? D.r.y : D.r.y + D.r.h;
    D.o = [ox, oy];
    const par = D.n.parentNode.getScreenCTM(), root = PXS.svg.getScreenCTM(), pt = new DOMPoint(ox, oy).matrixTransform(root).matrixTransform(par.inverse());
    D.po = [pt.x, pt.y];
    D.n.setAttribute("transform", `translate(${pt.x} ${pt.y}) scale(${D.sw} ${D.sh}) translate(${-pt.x} ${-pt.y}) ${D.tr}`);
    pxsMsg(`${Math.round(w)} × ${Math.round(h)}`);
  }
  pxsSelBox();
}
async function pxsUp() {
  if (PXS.adrag) return pxsAUp();
  const D = PXS.drag; PXS.drag = null; pxsGuides(null, null);
  if (!D || !D.moved) return;
  D.n.setAttribute("transform", D.tr); if (!D.tr) D.n.removeAttribute("transform");
  if (D.n.getAttribute("data-arrow") && !D.tr && D.how !== "rot") {
    const k = PXS.k, f = D.how === "move" ? ([x, y]) => [x + D.dx / k, y + D.dy / k] : ([x, y]) => [D.po[0] + (x - D.po[0]) * D.sw, D.po[1] + (y - D.po[1]) * D.sh];
    return pxsArrowTo(D.n, pxsArrowPts(D.n).map(f));
  }
  const t = D.n.tagName.toLowerCase(), r1 = v => Math.round(v * 10) / 10;
  if (D.how === "move") { if (D.n.getAttribute("data-map") != null) pxsMsg("The mark keeps its place on the map: its latitude and longitude follow."); return pxsCommit(pxsMoveOf(D.n, D.dx, D.dy)); }
  if (D.how === "rot") return pxsCommit([["transform", `rotate(${D.ang} ${D.c[0]} ${D.c[1]}) ${D.tr}`.trim()]]);
  // a resize: written as each element's own sizes where it has them, else as a scale about the fixed corner
  if (t === "rect" || t === "image") {
    const x = +D.n.getAttribute("x") || 0, y = +D.n.getAttribute("y") || 0, w = +D.n.getAttribute("width"), h = +D.n.getAttribute("height");
    const nw = r1(w * D.sw), nh = r1(h * D.sh), fx = D.how.includes("w") ? r1(x + w - nw) : x, fy = D.how.includes("n") ? r1(y + h - nh) : y;
    const out = [["width", nw], ["height", nh]]; if (fx !== x) out.push(["x", fx]); if (fy !== y) out.push(["y", fy]);
    const bar = pxsBarOf(D.n);
    await pxsCommit(out);
    if (bar && bar.label) pxsBarAsk(bar, bar.horiz ? D.sw : D.sh);
    return;
  }
  if (t === "circle") return pxsCommit([["r", r1(+D.n.getAttribute("r") * D.sw)]]);
  if (t === "ellipse") return pxsCommit([["rx", r1(+D.n.getAttribute("rx") * D.sw)], ["ry", r1(+D.n.getAttribute("ry") * D.sh)]]);
  if (t === "text") {
    const fs = parseFloat(D.n.getAttribute("font-size") || getComputedStyle(D.n).fontSize) || 16, nf = r1(Math.max(PXS.cat.min_font, fs * D.sh));
    if (fs * D.sh < PXS.cat.min_font) toast(`Text stays at ${PXS.cat.min_font} or larger: the book's smallest type.`);
    return pxsCommit([["font-size", nf]]);
  }
  return pxsCommit([["transform", `translate(${r1(D.po[0])} ${r1(D.po[1])}) scale(${Math.round(D.sw * 1000) / 1000} ${Math.round(D.sh * 1000) / 1000}) translate(${r1(-D.po[0])} ${r1(-D.po[1])}) ${D.tr}`.trim()]]);
}
// ---------------------------------------------------------------- arrows: type, line, heads, weight, colour; two taps; handles
const PXS_ARROWS = [["straight", "Straight", "M2 7H24"], ["curved", "Curved", "M2 11Q13 -2 24 9"], ["zigzag", "Zigzag", "M2 7L6 3L10 11L14 3L18 11L24 7"], ["arc", "Missile arc", "M2 12Q13 -6 24 12"], ["advance", "Advance", "M2 9Q12 2 22 7"]];
const PXS_ALINE = [["solid", "Solid", ""], ["dashed", "Dashed", "5 3"], ["dotted", "Dotted", "1 3"]];
const PXS_AHEAD = [["end", "End"], ["both", "Both"], ["none", "None"]];
const PXS_AW = [[2, "Thin"], [3, "Medium"], [5, "Bold"], [8, "Heavy"]];
function pxsArrowRows(A) {
  const seg = (key, list, cur, ico) => `<div class="pxsarow" role="group"><span>${{ type: "Type", style: "Line", heads: "Heads", sw: "Weight" }[key]}</span>${list.map(([v, n_, d]) => `<button type="button" data-pxsa-k="${key}" data-v="${v}" aria-pressed="${String(cur) === String(v)}">${ico ? `<svg viewBox="0 0 26 14" aria-hidden="true"><path d="${key === "type" ? d : "M2 7H24"}" fill="none" stroke="currentColor" stroke-width="1.8"${key === "style" && d ? ` stroke-dasharray="${d}"` : ""}/></svg>` : ""}${n_}</button>`).join("")}</div>`;
  return seg("type", PXS_ARROWS, A.type, true) + seg("style", PXS_ALINE, A.style, true) + seg("heads", PXS_AHEAD, A.heads) + seg("sw", PXS_AW, A.sw)
    + `<div class="pxsarow"><span>Colour</span>${pxsSwatches("acol", A.col)}</div>`;
}
function pxsArrowPick() {
  PXS.arrow = Object.assign({ type: "straight", style: "solid", heads: "end", sw: 3, col: "#E33A2C" }, (() => { try { return JSON.parse(localStorage.getItem("piquet.arrow") || "{}"); } catch (_) { return {}; } })(), PXS.arrow || {});
  const d = pxs$("#pxsdlg"), A = PXS.arrow;
  const draw = () => { d.innerHTML = `<div class="dlg-h"><h2>Arrow</h2></div><div class="dlg-b pxsadlg">${pxsArrowRows(A)}</div>
      <div class="dlg-f"><button type="button" class="ghost" data-pxsag="">Cancel</button><span class="spacer"></span><button type="button" class="primary" data-pxsag="go">Draw</button></div>`; };
  draw();
  d.onclick = e => {
    const b = e.target.closest("[data-pxsa-k]"); if (b) { A[b.dataset.pxsaK] = b.dataset.pxsaK === "sw" ? +b.dataset.v : b.dataset.v; return draw(); }
    const sw = e.target.closest('[data-pxswk="acol"]'); if (sw) { A.col = sw.dataset.pxsw; return draw(); }
    const g = e.target.closest("[data-pxsag]"); if (!g) return;
    d.close();
    if (!g.dataset.pxsag) { PXS.tool = "sel"; pxsRail(); return; }
    try { localStorage.setItem("piquet.arrow", JSON.stringify(A)); } catch (_) {}
    PXS.tool = "arrow"; PXS.astart = null; pxsRail(); pxsMsg("Tap where the arrow starts");
  };
  if (!d.open) d.showModal();
}
// the start tapped: a dot on the page until the end is tapped
function pxsAStart() {
  let m = pxs$("#pxsastart"); if (m) m.remove();
  if (!PXS.astart || !PXS.svg) return;
  m = document.createElementNS("http://www.w3.org/2000/svg", "circle"); m.id = "pxsastart";
  m.setAttribute("cx", PXS.astart.x); m.setAttribute("cy", PXS.astart.y); m.setAttribute("r", 7); m.setAttribute("fill", "#fff"); m.setAttribute("stroke", (PXS.arrow || {}).col || "#E33A2C"); m.setAttribute("stroke-width", 3); m.setAttribute("pointer-events", "none");
  PXS.svg.appendChild(m);
}
const pxsArrowPts = n => { const v = (n.getAttribute("data-pts") || "").split(/\s+/).map(Number); return [[v[0], v[1]], [v[2], v[3]], [v[4], v[5]]]; };
async function pxsArrowTo(n, P) {
  const r1 = v => Math.round(v * 10) / 10;
  const r = await pxsOp("arrow", { el: +n.dataset.pq, p: { x: r1(P[0][0]), y: r1(P[0][1]), x2: r1(P[1][0]), y2: r1(P[1][1]), cx: r1(P[2][0]), cy: r1(P[2][1]) } });
  if (r && r.edit.made && r.edit.made[0]) pxsSelect(r.edit.made[0], true);
}
function pxsAMove(e) {
  const A = PXS.adrag; A.moved = true;
  A.el.style.left = `${A.l + e.clientX - A.x0}px`; A.el.style.top = `${A.t + e.clientY - A.y0}px`;
}
async function pxsAUp() {
  const A = PXS.adrag; PXS.adrag = null;
  if (!A.moved) return;
  const root = PXS.svg.getBoundingClientRect(), k = root.width / PXS.cat.page.w, dx = (parseFloat(A.el.style.left) - A.l) / k, dy = (parseFloat(A.el.style.top) - A.t) / k;
  const P = A.pts.map(p => p.slice()), i = { a: 0, b: 1, c: 2 }[A.which];
  P[i] = [P[i][0] + dx, P[i][1] + dy];
  // an end moved on a straight line or a zigzag: its middle follows; on a bent one the bend keeps its offset
  if (i < 2) P[2] = [P[2][0] + dx / 2, P[2][1] + dy / 2];
  return pxsArrowTo(A.n, P);
}
const pxsMsg = t => { pxs$("#pxsmsg").textContent = t; clearTimeout(pxsMsg.t); pxsMsg.t = setTimeout(() => { pxs$("#pxsmsg").textContent = ""; }, 2500); };

// ---------------------------------------------------------------- text typed in place, fitted to its box
function pxsTextEdit(n) {
  if (!n || n.tagName.toLowerCase() !== "text" || PXS.ro) return;
  const r = n.getBoundingClientRect(), c = pxs$("#pxscan").getBoundingClientRect(), fs = parseFloat(getComputedStyle(n).fontSize) || 16;
  const ta = document.createElement("textarea"); ta.className = "pxsta"; ta.value = n.textContent;
  Object.assign(ta.style, { left: `${r.left - c.left - 3}px`, top: `${r.top - c.top - 3}px`, minWidth: `${Math.max(120, r.width + 30)}px`, height: `${r.height + 12}px`, fontSize: `${fs * (n.getScreenCTM().a || 1)}px` });
  pxs$("#pxscan").appendChild(ta); ta.focus(); ta.select();
  let done = false;
  const fin = async keep => { if (done) return; done = true; const val = ta.value; ta.remove(); if (keep && val !== n.textContent) { const r_ = await pxsSet(+n.dataset.pq, "text", val); if (r_) pxsFit(+n.dataset.pq); } };
  ta.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); fin(true); } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fin(false); } });
  ta.addEventListener("blur", () => fin(true));
}
// a text in a fitted box (data-fit) that runs past it gets smaller, never under the book's smallest type
async function pxsFit(el) {
  const n = pxsNode(el); if (!n) return;
  const box = n.closest("[data-fit]"); if (!box) return;
  const w = +(box.getAttribute("data-fit") || "").split(" ")[2]; if (!w) return;
  const len = n.getComputedTextLength ? n.getComputedTextLength() : 0, fs = parseFloat(n.getAttribute("font-size") || getComputedStyle(n).fontSize);
  if (!len || len <= w + .5) return;
  const want = Math.floor(fs * w / len * 10) / 10;
  if (want < PXS.cat.min_font) { toast(`Too long for its box even at the book's smallest type (${PXS.cat.min_font}): shorten it or make the box bigger.`); return; }
  await pxsSet(el, "font-size", String(want));
  pxsMsg(`Fitted to its box at ${want}`);
}

// ---------------------------------------------------------------- data graphics: bars and rows of symbols
const pxsNums = s => (String(s || "").match(/-?\d[\d,]*(?:\.\d+)?/g) || []);
const pxsVal = s => { const m = pxsNums(s)[0]; return m == null ? null : parseFloat(m.replace(/,/g, "")); };
function pxsBarOf(n) {
  if (!n || n.tagName.toLowerCase() !== "rect") return null;
  const sib = [...n.parentNode.children].filter(e => e.tagName.toLowerCase() === "rect" && e !== n);
  const W = +n.getAttribute("width"), H = +n.getAttribute("height");
  const horiz = sib.filter(e => Math.abs(+e.getAttribute("height") - H) < .6 && Math.abs(+e.getAttribute("y") - +n.getAttribute("y")) > .5).length >= 1 && W > H;
  const vert = !horiz && sib.filter(e => Math.abs(+e.getAttribute("width") - W) < .6 && Math.abs(+e.getAttribute("x") - +n.getAttribute("x")) > .5).length >= 1 && H > W;
  if (!horiz && !vert) return null;
  const r = pxsPageBox(n);
  let label = null, best = 1e9;
  for (const t of PXS.svg.querySelectorAll("text[data-pq]")) {
    if (pxsVal(t.textContent) == null) continue;
    const q = pxsPageBox(t), cx = q.x + q.w / 2, cy = q.y + q.h / 2;
    const d = horiz ? (cy >= r.y - 2 && cy <= r.y + r.h + 2 && q.x >= r.x + r.w - 6 && q.x <= r.x + r.w + 140 ? q.x - (r.x + r.w) : 1e9)
      : (cx >= r.x - 4 && cx <= r.x + r.w + 4 && q.y + q.h <= r.y + 6 && q.y + q.h >= r.y - 60 ? r.y - (q.y + q.h) : 1e9);
    if (Math.abs(d) < best) { best = Math.abs(d); label = t; }
  }
  return { n, horiz, label, value: label ? pxsVal(label.textContent) : null };
}
function pxsFmt(v, like) {
  const dec = (String(pxsNums(like)[0] || "").split(".")[1] || "").length, s = Number(v).toFixed(dec);
  return /,/.test(pxsNums(like)[0] || "") || Math.abs(v) >= 10000 ? Number(s).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec }) : s;
}
async function pxsBarSet(bar, val) {
  if (!(val >= 0) || bar.value == null) return;
  const old = bar.value, n = bar.n, lab = bar.label;
  const text = lab.textContent.replace(pxsNums(lab.textContent)[0], pxsFmt(val, lab.textContent));
  const r = await pxsSend("/api/prose/edit", { page: PXS.no, el: +lab.dataset.pq, prop: "text", value: text });
  if (!r) return;
  if (old > 0) {
    const k = val / old, r1 = v => Math.round(v * 10) / 10;
    const m = pxsNode(+n.dataset.pq); if (!m) return;
    if (bar.horiz) await pxsSend("/api/prose/edit", { page: PXS.no, el: +n.dataset.pq, prop: "width", value: String(r1(+m.getAttribute("width") * k)) });
    else { const h = +m.getAttribute("height"), y = +m.getAttribute("y"); await pxsSend("/api/prose/edit", { page: PXS.no, el: +n.dataset.pq, prop: "height", value: String(r1(h * k)) }, false);
      await pxsSend("/api/prose/edit", { page: PXS.no, el: +n.dataset.pq, prop: "y", value: String(r1(y + h - h * k)) }); }
  }
}
async function pxsBarAsk(bar, k) {
  if (bar.value == null) return;
  const val = Math.round(bar.value * k * 100) / 100;
  const d = pxs$("#pxsdlg");
  d.innerHTML = `<div class="dlg-h"><h2>The bar's figure</h2></div><div class="dlg-b"><p>The bar is now ${Math.round(k * 100)}% of its length. Its label reads “${esc(bar.label.textContent)}”.</p>
    <label class="lw">Its figure<input id="pxsbv" inputmode="decimal" value="${esc(pxsFmt(val, bar.label.textContent))}"></label></div>
    <div class="dlg-f"><button type="button" class="ghost" data-pxsb="">Keep the label</button><span class="spacer"></span><button type="button" class="primary" data-pxsb="1">Change the label</button></div>`;
  d.onclick = async e => { const b = e.target.closest("[data-pxsb]"); if (!b) return; d.close(); if (!b.dataset.pxsb) return;
    const v = parseFloat(d.querySelector("#pxsbv").value.replace(/,/g, "")); const lab = bar.label;
    if (v >= 0) await pxsSend("/api/prose/edit", { page: PXS.no, el: +lab.dataset.pq, prop: "text", value: lab.textContent.replace(pxsNums(lab.textContent)[0], pxsFmt(v, lab.textContent)) }); };
  d.showModal();
}
// a row (or grid) of the same symbol: troop-count icons, waffle squares
function pxsRowOf(n) {
  if (!n) return null;
  const t = n.tagName.toLowerCase(), sig = e => {
    const tt = e.tagName.toLowerCase(); if (tt !== t) return null;
    if (tt === "g") { const p = e.querySelector("path"); return p ? "g:" + p.getAttribute("d") : null; }
    if (tt === "rect") return `r:${e.getAttribute("width")}x${e.getAttribute("height")}:${e.getAttribute("rx") || ""}`;
    if (tt === "circle") return "c:" + e.getAttribute("r");
    if (tt === "path") return "p:" + e.getAttribute("d");
    if (tt === "use") return "u:" + (e.getAttribute("href") || e.getAttribute("xlink:href"));
    return null;
  };
  const s = sig(n); if (!s) return null;
  const all = [...n.parentNode.children].filter(e => e.hasAttribute("data-pq") && sig(e) === s);
  if (all.length < 3) return null;
  return { items: all, n: all.length };
}
async function pxsRowAdd(row, d) {
  const items = row.items, last = items[items.length - 1];
  if (d < 0) { if (PXS.el === +last.dataset.pq) PXS.el = +items[items.length - 2].dataset.pq; await pxsOp("delete", { el: +last.dataset.pq }); return; }
  const prev = items[items.length - 2], a = pxsPageBox(prev), b = pxsPageBox(last);
  let dx = b.x - a.x, dy = b.y - a.y;
  // a grid's row ends: the next symbol starts the next row
  const first = pxsPageBox(items[0]), perRow = items.filter(e => Math.abs(pxsPageBox(e).y - first.y) < 1).length;
  if (perRow > 1 && items.length % perRow === 0 && Math.abs(dy) < 1) { dx = first.x - b.x; const sec = items[perRow]; dy = sec ? pxsPageBox(sec).y - first.y : b.h * 1.25; }
  const par = last.parentNode.getScreenCTM(), k = PXS.svg.getScreenCTM().a;
  const p0 = new DOMPoint(0, 0).matrixTransform(par.inverse()), p1 = new DOMPoint(dx * k, dy * k).matrixTransform(par.inverse());
  const r = await pxsOp("dup", { el: +last.dataset.pq, dx: Math.round((p1.x - p0.x) * 10) / 10, dy: Math.round((p1.y - p0.y) * 10) / 10 });
  if (r && r.edit.made && r.edit.made[0]) { PXS.el = r.edit.made[0]; pxsSelect(PXS.el, true); }
}
function pxsCountLabels(n) {
  return [...PXS.svg.querySelectorAll("text[data-pq]")].filter(t => pxsNums(t.textContent).some(x => parseFloat(x.replace(/,/g, "")) === n));
}

// ---------------------------------------------------------------- placing new shapes and symbols
async function pxsPlace(e) {
  const root = PXS.svg.getBoundingClientRect(), k = root.width / PXS.cat.page.w;
  const x = Math.round((e.clientX - root.left) / k), y = Math.round((e.clientY - root.top) / k);
  const tool = PXS.tool, fill = PXS.fill || "";
  let p = { x, y };
  if (tool === "symbol") p = { x, y, s: 40, sym: PXS.sym, fill: fill || "#16191D", name: (PXS.symData || {}).name || "", svg: (PXS.symData || {}).raw ? String(PXS.symData.svg || "").replace(/<image\b[^>]*\/>/g, "") : undefined };
  else if (tool === "text") p = { x, y: y - 18, size: 18, text: "Text", fill };
  else if (tool === "arrow") {
    if (!PXS.astart) { PXS.astart = { x, y }; pxsAStart(); pxsMsg("Tap where it ends"); return; }
    const A = PXS.arrow; p = { type: A.type, style: A.style, heads: A.heads, sw: A.sw, stroke: A.col, x: PXS.astart.x, y: PXS.astart.y, x2: x, y2: y };
    const mi0 = pxsMapAt(PXS.astart.x, PXS.astart.y); if (mi0 >= 0 && mi0 === pxsMapAt(x, y)) p.map = mi0;   // both ends on one map: they keep their places
    PXS.astart = null; pxsAStart();
  }
  else if (tool === "line") p = { x, y, x2: x + 180, y2: y, sw: 4, stroke: fill };
  else if (tool === "circle") p = { x, y, r: 40, fill: fill || "#EDEFF2" };
  else p = { x, y, w: tool === "callout" ? 240 : 200, h: tool === "callout" ? 80 : 120, fill: fill || "#EDEFF2", text: tool === "callout" ? "Callout" : "" };
  const mi = pxsMapAt(x, y);
  if (tool === "symbol" && mi >= 0) p.map = mi;                                  // a symbol on a map is placed on its latitude and longitude
  if (tool === "arrow" && p.map == null) delete p.map;
  if (!(tool === "symbol" && typeof SP !== "undefined" && SP.pinned)) { PXS.tool = "sel"; pxsRail(); }   // a pinned picker keeps placing
  const r = await pxsOp("insert", { kind: tool, p });
  if (r && r.edit.made && r.edit.made[0]) { pxsSelect(r.edit.made[0]); if (tool === "text" || tool === "callout") pxsTextEdit(pxsNode(tool === "text" ? r.edit.made[0] : r.edit.made[r.edit.made.length - 1])); }
}
// A picture: the browser over the pictures Piquet holds for its stories, or one from this device (whose credit is asked).
async function pxsPicPick() {
  const r = await pickPicture({ title: "A picture for the page" }); if (!r) return;
  let credit = r.credit, lic = r.upload ? "own" : "news";
  if (!credit) { credit = (prompt("Whose picture is it? The credit prints under it.", "") || "").trim(); if (!credit) return; }
  const W = PXS.cat.page.w, w = 420, h = Math.round(w / (r.ar || 1.5));
  const res = await pxsOp("insert", { kind: "picture", p: { x: Math.round((W - w) / 2), y: 300, w, h, src: r.url, credit, source: r.source || credit, lic } });
  if (res && res.edit.made && res.edit.made[0]) pxsSelect(res.edit.made[0]);
}
// A symbol: the symbol picker (silhouettes, NATO symbols, pictograms, Recent); then a tap on the page places it (on a
// map, on its place). With the picker pinned open, each pick arms the next tap and the picker stays.
async function pxsSymPick() {
  const arm = x => { PXS.sym = x.id; PXS.symData = x; PXS.tool = "symbol"; pxsRail(); pxsMsg(`Tap the page where the ${x.name || "symbol"} goes`); };
  const p = await symPick({ title: "Symbols & Icons", selected: PXS.sym, onPick: arm, noPics: true });
  if (!p) { if (SP.pinned) { SP.pinned = false; } PXS.tool = "sel"; pxsRail(); return; }
  arm(p);
}
const pxsSwatches = (key, cur) => `<div class="pxssw" role="group" aria-label="The book's colours">${PXS.cat.palette.map(c => `<button type="button" data-pxsw="${c.hex}" data-pxswk="${key}" style="background:${c.hex}" title="${esc(c.name)}" aria-label="${esc(c.name)}" aria-pressed="${String(cur || "").toLowerCase() === c.hex.toLowerCase()}"></button>`).join("")}</div>`;

// ---------------------------------------------------------------- the selected thing's toolbar and inspector
function pxsCtx() {
  const c = pxs$("#pxsctx"), n = pxsNode(PXS.el);
  if (!n || PXS.ro) { c.hidden = true; c.innerHTML = ""; return; }
  c.hidden = false;
  c.innerHTML = `<b class="small">${esc(pxsKind(n))}</b><span class="edcg"><button type="button" data-pxsa="dup">Duplicate</button><button type="button" data-pxsa="del">Delete</button></span>
    <span class="edcg"><button type="button" data-pxsa="front">To front</button><button type="button" data-pxsa="up">Forward</button><button type="button" data-pxsa="down">Back</button><button type="button" data-pxsa="back">To back</button></span>
    ${n.parentNode && n.parentNode !== PXS.svg && n.parentNode.closest("[data-pq]") !== PXS.svg ? `<button type="button" data-pxsa="parent">Pick what holds it</button>` : ""}
    ${n.tagName.toLowerCase() === "text" ? `<button type="button" data-pxsa="type">Type</button>` : ""}`;
}
// Findings on this page, beside it: a tap selects the element; Decide opens the findings window at that finding, where
// decisions are signed as before.
async function pxsFindPane(box) {
  if (!PXS.f || PXS.f.bid !== PXS.bid || Date.now() - PXS.f.at > 60000) {
    box.innerHTML = loaderHtml();
    try { PXS.f = { bid: PXS.bid, at: Date.now(), d: await api(`/api/prose/findings?id=${encodeURIComponent(PXS.bid)}`) }; } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  }
  if (!PXS.findOn) return;
  const all = PXS.f.d.findings || [], here = all.filter(x => x.page === PXS.no), open = here.filter(x => !x.disposition);
  box.innerHTML = `<h3>Findings on this page</h3><p class="small muted">${n(open.length)} to decide · ${n(here.length - open.length)} decided · ${n(all.length)} in the issue</p>
    ${here.length ? here.map(x => { const el = (x.els && x.els[0]) || x.el || 0;
      return `<div class="pxsfind"><span class="pxv pxv-${esc((x.verdict || "").toLowerCase())}">${esc(x.verdict || "")}</span>${x.disposition ? ` <span class="small muted">${esc(String(x.disposition).replace(/_/g, " "))}</span>` : ""}
        <p class="small">${esc(String(x.claim || ""))}</p><div class="row small">${el ? `<button type="button" class="small" data-pxsfsel="${+el}">Select it</button>` : ""}<button type="button" class="small primary" data-pxsfdec="${esc(x.fp)}">Decide…</button></div></div>`; }).join("")
      : `<p class="small muted">None on this page.</p>`}`;
}
// Align to the page (its margins and centre line) and the quick actions, under the selected item's settings.
const PXS_ALIGN = [["l", "Align left", "M4 3v18M8 7h12v4H8zM8 14h7v4H8z"], ["c", "Align centre", "M12 3v18M6 7h12v4H6zM8.5 14h7v4h-7z"], ["r", "Align right", "M20 3v18M4 7h12v4H4zM9 14h7v4H9z"],
  ["t", "Align top", "M3 4h18M7 8h4v12H7zM14 8h4v7h-4z"], ["m", "Align middle", "M3 12h18M7 6h4v12H7zM14 8.5h4v7h-4z"], ["b", "Align bottom", "M3 20h18M7 4h4v12H7zM14 9h4v7h-4z"]];
function pxsAlignHtml() {
  return `<h4>Align to the page</h4><div class="row pxsalign">${PXS_ALIGN.map(([k, l, d]) => `<button type="button" class="small ghost" data-pxsalign="${k}" title="${l}" aria-label="${l}">${stIc(d)}</button>`).join("")}</div>
    <h4>Quick actions</h4><div class="pxsqa">${[["dup", "Duplicate"], ["front", "Bring to front"], ["back", "Send to back"], ["parent", "Select what holds it"], ["del", "Delete"]].map(([k, l]) => `<button type="button" class="small" data-pxsqa="${k}">${l}</button>`).join("")}</div>`;
}
async function pxsAlign(k) {
  const n = pxsNode(PXS.el); if (!n) return;
  const r = pxsPageBox(n), W = PXS.cat.page.w, H = PXS.cat.page.h, L = 36, R = W - 36, T = 46, B = H - 64;
  const dx = k === "l" ? L - r.x : k === "c" ? W / 2 - (r.x + r.w / 2) : k === "r" ? R - (r.x + r.w) : 0;
  const dy = k === "t" ? T - r.y : k === "m" ? H / 2 - (r.y + r.h / 2) : k === "b" ? B - (r.y + r.h) : 0;
  if (Math.abs(dx) < .05 && Math.abs(dy) < .05) { pxsMsg("Already there"); return; }
  await pxsCommit(pxsMoveOf(n, dx * PXS.k, dy * PXS.k));
}
// What a move snaps to, each turned on or off in the status bar and kept on this device: other items (smart guides),
// the page's margins and centre, and an 8-point grid.
const PXS_SNAP = (() => { try { return Object.assign({ smart: true, page: true, grid: false }, JSON.parse(localStorage.getItem("pqprose-snap") || "{}")); } catch (_) { return { smart: true, page: true, grid: false }; } })();
const PXS_GRID = 8;
function pxsSnapSet(k) { PXS_SNAP[k] = !PXS_SNAP[k]; try { localStorage.setItem("pqprose-snap", JSON.stringify(PXS_SNAP)); } catch (_) {} pxsStatus(); pxsGridShow(); }
function pxsStatus() {
  const b = pxs$("#pxsstatus"); if (!b) return;
  b.innerHTML = `<span class="small">${PXS.k ? Math.round(PXS.k * 100) + "%" : ""}</span><span class="small muted">${esc((PXS_TOOLS.find(t => t[0] === PXS.tool) || [, ""])[1])}</span><span class="spacer"></span>`
    + [["smart", "Smart guides"], ["page", "Snap to page"], ["grid", "Snap to grid"]].map(([k, l]) => `<button type="button" class="small${PXS_SNAP[k] ? " on" : ""}" data-pxssnap="${k}" aria-pressed="${PXS_SNAP[k]}">${l}</button>`).join("");
}
function pxsGridShow() { const pg = pxs$("#pxspage"); if (pg) { pg.classList.toggle("pxsgridon", PXS_SNAP.grid); pg.style.setProperty("--pxsg", (PXS_GRID * (PXS.k || 1)) + "px"); } }
function pxsInspect() {
  const box = pxs$("#pxsinsp"), n = pxsNode(PXS.el), v = PXS.v; if (!v) return;
  if (PXS.findOn) { pxsFindPane(box); return; }
  const pg = v.pages.find(p => p.no === PXS.no) || {};
  const draft = pg.unsourced ? `<div class="pxsdraftbox"><b>DRAFT</b><p class="small">A figure on this page has no source.</p>
      <label class="lw">Why it goes out without a source<input id="pxsovr" placeholder="It prints on the page"></label><button type="button" class="small" id="pxsovrgo">User Draft Override</button></div>` : "";
  let body = "";
  if (n) {
    const t = n.tagName.toLowerCase(), a = k => n.getAttribute(k) || "", sch = (v.schema[t] || []);
    const r = pxsPageBox(n);
    const num = (k, l, val, step) => `<label class="pxsf"><span>${l}</span><input type="number" step="${step || "any"}" data-pxsp="${k}" value="${esc(val)}"></label>`;
    body += `<h3>${esc(pxsKind(n))}</h3><p class="small muted">${Math.round(r.x)}, ${Math.round(r.y)} · ${Math.round(r.w)} × ${Math.round(r.h)}</p><div class="pxsgrid">`;
    for (const k of ["x", "y", "width", "height", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2"]) if (sch.includes(k) && n.hasAttribute(k)) body += num(k, k === "width" ? "Width" : k === "height" ? "Height" : k.toUpperCase(), a(k));
    if (sch.includes("font-size")) body += num("font-size", "Text size", parseFloat(a("font-size") || getComputedStyle(n).fontSize) || "", ".5");
    body += `</div>`;
    body += pxsAlignHtml();
    if (t === "text") body += `<label class="lw">Text<textarea data-pxsp="text" rows="3" maxlength="600">${esc(n.textContent)}</textarea></label>
      <div class="row small"><button type="button" class="small" data-pxsp-b="font-weight" data-v="${a("font-weight") === "bold" || +a("font-weight") >= 700 ? "400" : "700"}">${a("font-weight") === "bold" || +a("font-weight") >= 700 ? "Not bold" : "Bold"}</button>
      ${["start", "middle", "end"].map(x => `<button type="button" class="small" data-pxsp-b="text-anchor" data-v="${x}" aria-pressed="${(a("text-anchor") || "start") === x}">${{ start: "Left", middle: "Centre", end: "Right" }[x]}</button>`).join("")}</div>`;
    if (sch.includes("fill") && t !== "g") body += `<p class="small">Fill</p>${pxsSwatches("fill", a("fill"))}`;
    if (sch.includes("stroke") && t !== "text") body += `<p class="small">Line</p>${pxsSwatches("stroke", a("stroke"))}`;
    if (t === "g" && n.getAttribute("data-arrow")) body += `<div class="pxsdata pxsadlg"><b>Arrow</b>${pxsArrowRows({ type: a("data-arrow"), style: a("data-style"), heads: a("data-heads"), sw: +a("data-sw"), col: a("data-col") })}</div>`;
    const ink = t === "g" && n.querySelector(":scope > [data-silink]");
    if (t === "g" && (ink || n.querySelector(":scope > path"))) body += `<p class="small">Colour</p>${pxsSwatches("gfill", (ink || n.querySelector(":scope > path")).getAttribute("fill"))}`;
    if (t === "g" && n.getAttribute("data-sym")) body += `<div class="row small"><button type="button" class="small" id="pxsflip">Face the other way</button></div>`;
    if (sch.includes("opacity")) body += `<label class="pxsf"><span>Opacity</span><input type="range" min="0.1" max="1" step="0.05" data-pxsp="opacity" value="${esc(a("opacity") || "1")}"></label>`;
    if (sch.includes("display")) body += `<label class="lc"><input type="checkbox" data-pxsp="display"${a("display") === "none" ? " checked" : ""}> Hidden</label>`;
    if (sch.includes("transform") && a("transform")) body += `<label class="lw small">Placement<input data-pxsp="transform" value="${esc(a("transform"))}"></label>`;
    // data graphics
    const bar = pxsBarOf(n);
    if (bar && bar.label) body += `<div class="pxsdata"><b>Bar</b><label class="pxsf"><span>Its figure</span><input id="pxsbar" inputmode="decimal" value="${esc(pxsNums(bar.label.textContent)[0] || "")}"></label>
      <button type="button" class="small" id="pxsbargo">Set</button></div>`;
    const row = pxsRowOf(n);
    if (row) { PXS.rows = row; body += `<div class="pxsdata"><b>${row.n} alike here</b> <span class="small muted">(${t === "rect" ? "squares" : "symbols"})</span>
      <div class="row"><button type="button" class="small" data-pxsrow="-1" aria-label="One fewer">−</button><button type="button" class="small" data-pxsrow="1" aria-label="One more">+</button></div>
      ${pxsCountLabels(row.n).length ? `<p class="small">Printed beside them: ${pxsCountLabels(row.n).map(x => `<button type="button" class="small ghost" data-pxscnt="${x.dataset.pq}">“${esc(x.textContent.slice(0, 40))}”</button>`).join(" ")}</p>` : ""}</div>`; }
  }
  if (PXS.mapi >= 0 && v.maps[PXS.mapi]) {
    const m = v.maps[PXS.mapi], b = m.bounds || [], f = m.frame || [], dr = m.draw || {};
    body += `<div class="pxsdata pxsmap"><b>Map</b><div class="pxsgrid">${["West", "South", "East", "North"].map((l, i) => `<label class="pxsf"><span>${l}</span><input type="number" step="0.1" data-pxsmb="${i}" value="${(+b[i]).toFixed(2)}"></label>`).join("")}</div>
      <div class="row small pxspan"><button type="button" class="small" data-pxsmv="w" aria-label="Pan west">◀</button><button type="button" class="small" data-pxsmv="n" aria-label="Pan north">▲</button><button type="button" class="small" data-pxsmv="s" aria-label="Pan south">▼</button><button type="button" class="small" data-pxsmv="e" aria-label="Pan east">▶</button>
        <button type="button" class="small" data-pxsmv="in">Zoom in</button><button type="button" class="small" data-pxsmv="out">Zoom out</button></div>
      <p class="small">Frame</p><div class="pxsgrid">${["X", "Y", "Width", "Height"].map((l, i) => `<label class="pxsf"><span>${l}</span><input type="number" data-pxsmf="${i}" value="${Math.round(+f[i])}"></label>`).join("")}</div>
      <p class="small">Layers</p><label class="lc"><input type="checkbox" data-pxsml="shade"${dr.shade_on === false ? "" : " checked"}> Shading</label> <label class="lc"><input type="checkbox" data-pxsml="towns"${dr.towns === false ? "" : " checked"}> Towns</label> <label class="lc"><input type="checkbox" data-pxsml="front"${dr.front ? " checked" : ""}> Front line</label>
      <div class="row"><button type="button" class="small primary" id="pxsmapgo">Draw the map again</button><button type="button" class="small" id="pxsmapsym">Place a symbol</button></div></div>`;
  }
  const eds = v.edits || [];
  body += `<details class="pxsedits"><summary>Edits on this page (${eds.length})</summary>${eds.length ? `<ol class="small">${eds.map(x => `<li>${esc(x.op && x.op !== "prop" ? x.op : `${x.tag} ${x.el} · ${x.prop}`)}${x.new != null ? `: “${esc(String(x.new).slice(0, 60))}”` : ""}${x.reason ? ` <span class="muted">(${esc(x.reason)})</span>` : ""}</li>`).join("")}</ol>` : `<p class="muted small">None.</p>`}</details>
    <details class="pxsnav"><summary>Everything on this page</summary><div id="pxsnavh"></div></details>`;
  box.innerHTML = draft + body;
  const nav = box.querySelector("#pxsnavh"); if (nav) box.querySelector(".pxsnav").addEventListener("toggle", e => { if (e.target.open) onPanel(nav, "prose", pxsNav()); }, { once: true });
}
// the object navigator: every element of the page in a tree, by keyboard and screen reader
function pxsNav() {
  return { title: "Everything on this page", noun: "this page", empty: "Nothing on this page.",
    list: () => [...PXS.svg.querySelectorAll("[data-pq]")].filter(e => e !== PXS.svg && e.tagName.toLowerCase() !== "tspan" && !(e.closest("svg svg") && e.closest("svg svg") !== PXS.svg) && !e.closest('[data-pxkey="1"] *')).slice(0, 800).map(e => {
      const p = e.parentNode.closest("[data-pq]"), r = pxsPageBox(e);
      return { id: e.dataset.pq, parent: p && p !== PXS.svg ? p.dataset.pq : "", kind: pxsKind(e), name: e.tagName.toLowerCase() === "text" ? e.textContent.slice(0, 40) : pxsKind(e), where: `${Math.round(r.x)}, ${Math.round(r.y)}`,
        hidden: e.getAttribute("display") === "none", fixed: e.getAttribute("data-pxmark") === "1" };
    }),
    sel: () => String(PXS.el || ""), select: id => pxsSelect(+id),
    move: (id, dx, dy) => { pxsSelect(+id, true); pxsNudge(dx, dy); return "Moved"; },
    order: (id, to) => { pxsOp("order", { el: +id, to }); return "Moved in the order"; },
    remove: id => { pxsOp("delete", { el: +id }); return "Deleted"; } };
}

// ---------------------------------------------------------------- pages: new, copied, moved, dropped
// New page: the browser over every PROSE layout (by the page it draws) and the blank grids; a layout then asks which
// theater, command or group fills it, from the newest edition held for it.
async function pxsNewPage() {
  const C = PXS.cat;
  const items = [...C.blanks.map(b => ({ id: "b:" + b.id, title: b.name, sub: "Blank grid", tags: { Page: "Blank" }, data: { blank: b.id } })),
    ...C.layouts.flatMap(s => s.layouts.map(l => ({ id: `l:${s.key}:${l.id}`, title: l.name, sub: s.title, tags: { Page: s.title }, data: { set: s.key, layout: l.id } })))];
  const p = await browse({ title: "New page", action: "Next", group: "Page", items }); if (!p) return;
  const d0 = p[0].data;
  let from;
  if (d0.blank) from = { kind: "blank", grid: d0.blank, title: "" };
  else {
    const kinds = { theater: "Theater", command: "Command", group: "Group" };
    const o = await browse({ title: `${p[0].title}: filled from`, action: "Add the page", group: "Kind",
      items: C.owners.map(x => ({ id: x.id, title: x.name, sub: kinds[x.kind] || x.kind, tags: { Kind: kinds[x.kind] || x.kind } })) });
    if (!o) return;
    from = { kind: "template", owner: o[0].id, set: d0.set, layout: d0.layout };
  }
  pxsMsg("Drawing the page…");
  const r = await pxsSend("/api/prose/op", { op: "page-insert", after: PXS.no, from }, false);
  if (r) { PXS.no = r.edit.key; PXS.el = 0; await pxsLoad(false); announce("Page added"); }
}

// ---------------------------------------------------------------- saving and scoring, comparing
async function pxsSaveScore() {
  if (!await confirmDo("Save and score", `<p>The issue is printed again with its ${n(PXS.v.n)} edit${PXS.v.n === 1 ? "" : "s"} as a new revision, and PIQB scores it. This one stays in the history.</p>`, "Save and score")) return;
  if (!await pxsKeep()) return;
  try { await post("/api/prose/reassess", { id: PXS.bid }); } catch (e) { toast(e.message); return; }
  const btn = pxs$("#pxsscore"); btn.disabled = true;
  const tick = async () => {
    let r; try { r = await api("/api/prose/reassess"); } catch (_) { setTimeout(tick, 3000); return; }
    if (r.run) { btn.textContent = r.step || "Scoring…"; setTimeout(tick, 2500); return; }
    btn.textContent = "Save and score";
    if (r.error) { toast(r.error); btn.disabled = false; return; }
    const nb = r.result || {};
    toast(`Scored: PIQB ${nb.score == null ? "unscored" : Number(nb.score).toFixed(2)} · ${nb.status || ""}`);
    if (nb.id) pxStudio(nb.id, 1, 0);
  };
  tick();
}
function pxsCompare(on) {
  PXS.cmp = on; const v = pxs$("#pxscmpv");
  v.hidden = !on; pxs$("#pxscmp").textContent = on ? "Hide the generated page" : "Compare with the generated page";
  v.innerHTML = on ? `<img src="/api/prose/page?id=${encodeURIComponent(PXS.bid)}&no=${PXS.no}" alt="The page as generated">` : "";
}

// ---------------------------------------------------------------- wiring
function pxsWire(d) {
  const c = d.querySelector("#pxsc");
  // Two fingers zoom and move the page with any tool; the Hand (or Space held) moves it with one; other tools as before.
  const two = () => { const [a, b] = [...PXS.pts.values()]; return { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
  const dropDrag = () => { const D = PXS.drag; PXS.drag = null; pxsGuides(null, null); if (D && D.moved) { D.n.setAttribute("transform", D.tr); if (!D.tr) D.n.removeAttribute("transform"); pxsSelBox(); } };
  c.addEventListener("pointerdown", e => {
    if (e.target.closest(".pxsta")) return;
    PXS.pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    try { c.setPointerCapture(e.pointerId); } catch (_) {}
    if (PXS.pts.size === 2) { dropDrag(); PXS.pan = null; const t = two(); PXS.pinch = { d0: t.d, k0: PXS.k || 1, x: t.x, y: t.y }; e.preventDefault(); return; }
    if (PXS.pts.size > 2 || PXS.pinch) return;
    if (PXS.tool === "hand" || PXS.space || e.button === 1) { e.preventDefault(); PXS.pan = { x: e.clientX, y: e.clientY, l: c.scrollLeft, t: c.scrollTop }; c.classList.add("pxsgrab"); return; }
    if (e.target.closest("#pxspage, #pxssel")) pxsDown(e);
    else if (PXS.tool === "sel" && PXS.el) pxsSelect(0);
  });
  c.addEventListener("pointermove", e => {
    if (PXS.pts.has(e.pointerId)) PXS.pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (PXS.pinch && PXS.pts.size >= 2) {
      const t = two(), P = PXS.pinch;
      pxsZoom(Math.max(.15, Math.min(PXS_ZMAX, P.k0 * t.d / P.d0)), t.x, t.y);
      c.scrollLeft -= t.x - P.x; c.scrollTop -= t.y - P.y; P.x = t.x; P.y = t.y;
      return;
    }
    if (PXS.pan) { c.scrollLeft = PXS.pan.l - (e.clientX - PXS.pan.x); c.scrollTop = PXS.pan.t - (e.clientY - PXS.pan.y); return; }
    pxsMove(e);
  });
  const lift = e => {
    PXS.pts.delete(e.pointerId);
    if (PXS.pinch) { if (PXS.pts.size < 2) PXS.pinch = null; return; }
    if (PXS.pan) { PXS.pan = null; c.classList.remove("pxsgrab"); return; }
    if (e.type === "pointercancel") { dropDrag(); return; }
    pxsUp();
  };
  c.addEventListener("pointerup", lift); c.addEventListener("pointercancel", lift);
  c.addEventListener("dblclick", e => { if (PXS.tool !== "sel") return; const t = pxsPickable(document.elementFromPoint(e.clientX, e.clientY)); if (t && t.tagName.toLowerCase() === "text") pxsTextEdit(t); });
  c.addEventListener("wheel", e => { if (!e.ctrlKey) return; e.preventDefault(); pxsZoom(Math.max(.15, Math.min(PXS_ZMAX, (PXS.k || 1) * (e.deltaY < 0 ? 1.1 : 1 / 1.1))), e.clientX, e.clientY); }, { passive: false });
  // Safari's own pinch would zoom the whole screen: the page zooms instead.
  for (const k of ["gesturestart", "gesturechange"]) c.addEventListener(k, e => e.preventDefault());
  d.addEventListener("keyup", e => { if (e.key === " ") { PXS.space = false; c.classList.remove("pxsspace"); } });
  addEventListener("resize", () => { if (d.open) pxsZoom(PXS.zoom); });
  d.addEventListener("click", async e => {
    const t = e.target;
    const al = t.closest("[data-pxsalign]"); if (al) { pxsAlign(al.dataset.pxsalign); return; }
    const qa = t.closest("[data-pxsqa]"); if (qa) { pxsAct(qa.dataset.pxsqa); return; }
    const sn = t.closest("[data-pxssnap]"); if (sn) { pxsSnapSet(sn.dataset.pxssnap); return; }
    const fs = t.closest("[data-pxsfsel]"); if (fs) { pxsSelect(+fs.dataset.pxsfsel); return; }
    const fd = t.closest("[data-pxsfdec]"); if (fd) { PF.ret = { bid: PXS.bid, fp: fd.dataset.pxsfdec }; if (!await pxsClose()) PF.ret = null; return; }
    const tool = t.closest("[data-pxstool]"); if (tool) { const k = tool.dataset.pxstool; if (k === "findings") { PXS.findOn = !PXS.findOn; pxsRail(); pxsInspect(); return; } if (k === "page") return pxsNewPage(); if (k === "symbol") return pxsSymPick(); if (k === "picture") return pxsPicPick(); if (k === "arrow") return pxsArrowPick(); PXS.tool = k; pxsRail(); if (k !== "sel" && k !== "hand") pxsMsg("Tap the page where it goes"); return; }
    const pg = t.closest("[data-pxspg]"); if (pg) { PXS.no = +pg.dataset.pxspg; PXS.el = 0; PXS.mapi = -1; d.querySelector(".edw").classList.remove("pxs-pages"); d.querySelectorAll("[data-pxsbot]").forEach(x => x.classList.remove("on")); return pxsLoad(false); }
    const mv = t.closest("[data-pxspmv]"); if (mv) { const [no, dd] = mv.dataset.pxspmv.split("|").map(Number), pos = PXS.v.pages.findIndex(p => p.no === no); return pxsOp("page-move", { key: no, to: pos + dd }); }
    const du = t.closest("[data-pxspdup]"); if (du) { const r = await pxsSend("/api/prose/op", { op: "page-dup", from: +du.dataset.pxspdup, after: +du.dataset.pxspdup }, false); if (r) { PXS.no = r.edit.key; await pxsLoad(false); } return; }
    const dl = t.closest("[data-pxspdel]"); if (dl) { if (!await confirmDo("Delete this page?", "<p>Undo brings it back; it stays in the issue's history.</p>", "Delete")) return; const no = +dl.dataset.pxspdel; if (no === PXS.no) { const i = PXS.v.pages.findIndex(p => p.no === no); PXS.no = (PXS.v.pages[i + 1] || PXS.v.pages[i - 1]).no; } return pxsOp("page-delete", { key: no }); }
    const a = t.closest("[data-pxsa]"); if (a) return pxsAct(a.dataset.pxsa);
    if (!t.closest("#pxsdlg")) {           // a selected arrow's own choices, in Inspect
      const an = pxsNode(PXS.el), ak = t.closest("[data-pxsa-k]"), ac = t.closest('[data-pxswk="acol"]');
      if (an && an.getAttribute("data-arrow") && (ak || ac)) {
        const p = ak ? { [ak.dataset.pxsaK]: ak.dataset.pxsaK === "sw" ? +ak.dataset.v : ak.dataset.v } : { stroke: ac.dataset.pxsw };
        const r = await pxsOp("arrow", { el: PXS.el, p }); if (r && r.edit.made && r.edit.made[0]) pxsSelect(r.edit.made[0], true); return;
      }
    }
    const sw = t.closest("[data-pxsw]"); if (sw && sw.dataset.pxswk && pxsNode(PXS.el)) { const k = sw.dataset.pxswk, n_ = pxsNode(PXS.el);
      if (k === "gfill") {
        const ink = n_.querySelector(":scope > [data-silink]");
        if (ink) { await pxsSet(+ink.dataset.pq, "fill", sw.dataset.pxsw); return pxsSet(+ink.dataset.pq, "stroke", sw.dataset.pxsw); }
        const p = n_.querySelector(":scope > path"); if (p) return pxsSet(+p.dataset.pq, "fill", sw.dataset.pxsw); return; }
      if (k === "fill" || k === "stroke") return pxsSet(PXS.el, k, sw.dataset.pxsw); }
    const pb = t.closest("[data-pxsp-b]"); if (pb) return pxsSet(PXS.el, pb.dataset.pxspB, pb.dataset.v);
    if (t.id === "pxsbargo") { const bar = pxsBarOf(pxsNode(PXS.el)); if (bar) pxsBarSet(bar, parseFloat(d.querySelector("#pxsbar").value.replace(/,/g, ""))); return; }
    const rw = t.closest("[data-pxsrow]"); if (rw && PXS.rows) { await pxsRowAdd(PXS.rows, +rw.dataset.pxsrow); return; }
    const cn = t.closest("[data-pxscnt]"); if (cn) { const lab = pxsNode(+cn.dataset.pxscnt), row = PXS.rows; if (!lab || !row) return; const num = pxsNums(lab.textContent).find(x => parseFloat(x.replace(/,/g, "")) === row.n) || pxsNums(lab.textContent)[0];
      const want = prompt(`Its count, printed as “${lab.textContent}”:`, String(row.n)); if (want == null) return;
      return pxsSet(+cn.dataset.pxscnt, "text", lab.textContent.replace(num, want)); }
    if (t.id === "pxsovrgo") { const why = d.querySelector("#pxsovr").value; return pxsOp("draft-override", { reason: why }); }
    const mm = t.closest("[data-pxsmv]"); if (mm) return pxsMapMove(mm.dataset.pxsmv);
    if (t.id === "pxsmapgo") return pxsMapGo();
    if (t.id === "pxsmapsym") return pxsSymPick();
    if (t.id === "pxsflip") { const n_ = pxsNode(PXS.el); if (!n_) return; const tr = (n_.getAttribute("transform") || "").trim();
      return pxsCommit([["transform", /\s*scale\(-1 1\)$/.test(tr) ? tr.replace(/\s*scale\(-1 1\)$/, "") : `${tr} scale(-1 1)`.trim()]]); }
    if (t.id === "pxsundo") return pxsSend("/api/prose/undo", {});
    if (t.id === "pxsredo") return pxsSend("/api/prose/undo", { redo: true });
    if (t.id === "pxszi") return pxsZoom(Math.min(PXS_ZMAX, (PXS.k || 1) * 1.25));
    if (t.id === "pxszo") return pxsZoom(Math.max(.2, (PXS.k || 1) / 1.25));
    if (t.id === "pxszfit") return pxsZoom(PXS.zoom ? 0 : 1);
    if (t.id === "pxsmore") { const m = d.querySelector("#pxsmorem"); m.hidden = !m.hidden; t.setAttribute("aria-expanded", !m.hidden); return; }
    if (t.closest("#pxsmorem")) d.querySelector("#pxsmorem").hidden = true;
    if (t.id === "pxscmp") return pxsCompare(!PXS.cmp);
    if (t.id === "pxsrevp" || t.id === "pxsreva") { const all = t.id === "pxsreva"; if (!await confirmDo(all ? "Revert every edit?" : "Revert this page's edits?", "<p>They stay in the issue's history.</p>", "Revert")) return; return pxsSend("/api/prose/revert", all ? {} : { page: PXS.no }); }
    if (t.id === "pxsfind") { if (!PF.ret || PF.ret.bid !== PXS.bid) PF.ret = { bid: PXS.bid }; if (!await pxsClose()) PF.ret = null; return; }
    if (t.id === "pxskeys") return edKeys(PXS.ed);
    if (t.id === "pxsscore" || t.id === "pxsscorem") return pxsSaveScore();
    if (t.id === "pxssave") return pxsKeep();
    if (t.id === "pxsnewp") return pxsNewPage();
    if (t.id === "pxscancel") return pxsClose();
    const bt = t.closest("[data-pxsbot]"); if (bt) { const w = d.querySelector(".edw"), k = bt.dataset.pxsbot;
      if (k === "fit") { w.classList.remove("pxs-pages", "pxs-insp"); return pxsZoom(0); }
      w.classList.toggle("pxs-pages", k === "pages" && !w.classList.contains("pxs-pages")); w.classList.toggle("pxs-insp", k === "insp" && !w.classList.contains("pxs-insp"));
      d.querySelectorAll("[data-pxsbot]").forEach(x => x.classList.toggle("on", w.classList.contains("pxs-" + x.dataset.pxsbot)));
      return; }
  });
  d.addEventListener("change", e => {
    const t = e.target;
    if (t.id === "pxspgsel") { PXS.no = +t.value; PXS.el = 0; return pxsLoad(false); }
    const p = t.dataset && t.dataset.pxsp; if (!p || !pxsNode(PXS.el)) return;
    const n_ = pxsNode(PXS.el);
    if (p === "display") return pxsSet(PXS.el, "display", t.checked ? "none" : "inline");
    if (p === "font-size" && +t.value < PXS.cat.min_font) { toast(`Text stays at ${PXS.cat.min_font} or larger: the book's smallest type.`); t.value = PXS.cat.min_font; return; }
    if (p === "text") return pxsSet(PXS.el, "text", t.value).then(r => { if (r) pxsFit(+n_.dataset.pq); });
    return pxsSet(PXS.el, p, t.value);
  });
  d.addEventListener("keydown", e => {
    if (e.target.closest("input, textarea, select") || pxs$("#pxsdlg").open) return;
    const n_ = pxsNode(PXS.el), ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && /^z$/i.test(e.key)) { e.preventDefault(); return pxsSend("/api/prose/undo", e.shiftKey ? { redo: true } : {}); }
    if (ctrl && /^y$/i.test(e.key)) { e.preventDefault(); return pxsSend("/api/prose/undo", { redo: true }); }
    if (ctrl && /^d$/i.test(e.key) && n_) { e.preventDefault(); return pxsAct("dup"); }
    if (/^Arrow/.test(e.key) && n_) { e.preventDefault(); const s = e.shiftKey ? 10 : 1; return pxsNudge({ ArrowLeft: -s, ArrowRight: s }[e.key] || 0, { ArrowUp: -s, ArrowDown: s }[e.key] || 0); }
    if ((e.key === "Delete" || e.key === "Backspace") && n_) { e.preventDefault(); return pxsAct("del"); }
    if (e.key === "Enter" && n_ && n_.tagName.toLowerCase() === "text") { e.preventDefault(); return pxsTextEdit(n_); }
    if (e.key === "[" && n_) return pxsAct(e.shiftKey ? "back" : "down");
    if (e.key === "]" && n_) return pxsAct(e.shiftKey ? "front" : "up");
    if (e.key === "Escape") { e.preventDefault(); if (PXS.tool !== "sel") { PXS.tool = "sel"; pxsRail(); return; } if (n_) return pxsAct("parent"); return; }
    if (e.key === " " && !e.repeat) { e.preventDefault(); PXS.space = true; c.classList.add("pxsspace"); return; }
    if (e.key === "+" || e.key === "=") return pxsZoom(Math.min(PXS_ZMAX, (PXS.k || 1) * 1.25));
    if (e.key === "-") return pxsZoom(Math.max(.2, (PXS.k || 1) / 1.25));
    if (e.key === "PageDown" || e.key === "PageUp") { e.preventDefault(); const i = PXS.v.pages.findIndex(p => p.no === PXS.no) + (e.key === "PageDown" ? 1 : -1), p = PXS.v.pages[i]; if (p) { PXS.no = p.no; PXS.el = 0; pxsLoad(false); } return; }
    if (!ctrl && !e.altKey) { const k = { h: "hand", v: "sel", t: "text", b: "box", a: "arrow", l: "line", o: "circle" }[e.key.toLowerCase()]; if (k) { PXS.tool = k; pxsRail(); return; } if (e.key.toLowerCase() === "s") return pxsSymPick(); if (e.key.toLowerCase() === "p") return pxsPicPick(); }
  });
  d.addEventListener("cancel", e => e.preventDefault());                          // Escape never closes the studio: Cancel does
  // Opened from the findings: closing the editor goes back to them, at the finding it was opened from.
  d.addEventListener("close", () => { if (PXS.ed) PXS.ed.close(); if (PF.ret) { const r = PF.ret; PF.ret = null; pfOpen(r.bid, r.fp); return; }
    if (document.getElementById("libissue")) libIssue(); });
}
async function pxsAct(k) {
  const n_ = pxsNode(PXS.el); if (!n_) return;
  if (k === "dup") { const r = await pxsOp("dup", { el: PXS.el, dx: 12, dy: 12 }); if (r && r.edit.made && r.edit.made[0]) pxsSelect(r.edit.made[0], true); return; }
  if (k === "del") { const el = PXS.el; PXS.el = 0; return pxsOp("delete", { el }); }
  if (["front", "back", "up", "down"].includes(k)) return pxsOp("order", { el: PXS.el, to: k });
  if (k === "parent") { const p = n_.parentNode.closest("[data-pq]"); return pxsSelect(p && p !== PXS.svg ? +p.dataset.pq : 0); }
  if (k === "type") return pxsTextEdit(n_);
}
function pxsMapBounds() { return [0, 1, 2, 3].map(i => +pxs$(`[data-pxsmb="${i}"]`).value); }
function pxsMapMove(k) {
  const b = pxsMapBounds(), w = b[2] - b[0], h = b[3] - b[1], s = .2;
  const nb = { w: [b[0] - w * s, b[1], b[2] - w * s, b[3]], e: [b[0] + w * s, b[1], b[2] + w * s, b[3]], n: [b[0], b[1] + h * s, b[2], b[3] + h * s], s: [b[0], b[1] - h * s, b[2], b[3] - h * s],
    in: [b[0] + w * .125, b[1] + h * .125, b[2] - w * .125, b[3] - h * .125], out: [b[0] - w * .17, b[1] - h * .17, b[2] + w * .17, b[3] + h * .17] }[k];
  nb.forEach((v, i) => { pxs$(`[data-pxsmb="${i}"]`).value = v.toFixed(2); });
  return pxsMapGo();
}
function pxsMapGo() {
  const frame = [0, 1, 2, 3].map(i => +pxs$(`[data-pxsmf="${i}"]`).value), layers = {};
  document.querySelectorAll("#pxstudio [data-pxsml]").forEach(x => { layers[x.dataset.pxsml] = x.checked; });
  return pxsOp("map", { map: PXS.mapi, bounds: pxsMapBounds(), frame, layers });
}
