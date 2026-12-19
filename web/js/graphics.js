/* ================= Graphics: Piquet's own news-agency style infographics =================
   #graphics lists them; #graphics=<id> opens the editor: the graphic itself on the left, drawn by Piquet exactly as
   it prints, and its parts on the right (Words, Map, Callouts, Figures). Tap any part of the graphic to edit it;
   drag a callout's box to move it, or its pin to move the place it points to; markers (icons, military symbols, flags)
   are placed by tapping the map and dragged the same way. Every change saves itself and can be undone (up to 80 steps);
   each part has a Reset that gives it back to Piquet's own layout. */
const GX = { d: null, list: null, th: null, save: 0, busy: false, tab: "words", open: -1, svgBox: null, again: false, undo: [], redo: [], hist: 0, add: false, mk: null };
const GX_TABS = [["objects", "Objects"], ["words", "Words"], ["map", "Map"], ["marks", "Markers"], ["callouts", "Callouts"], ["figures", "Figures"], ["sources", "Sources"], ["style", "Style"]];
const GX_SHAPES = { portrait: "Portrait", landscape: "Landscape", square: "Square" };
// What Piquet draws when nothing is overridden (the colours a reset gives back), by look.
const GX_TH = { agency: { sea: "#AAD3DF", land: "#F3EEE4", border: "#A99E8D", panel: "#EEF3F7" }, night: { sea: "#16283A", land: "#2A313B", border: "#56606E", panel: "#18202B" } };
const GX_WEIGHTS = [["", "Auto"], ["400", "Regular"], ["500", "Medium"], ["600", "Semibold"], ["700", "Bold"], ["800", "Extra bold"], ["900", "Black"]];
const GX_PLACES = [["bottom", "Bottom"], ["top", "Top"], ["right", "Right"], ["left", "Left"]];
const GX_AFFS = [["F", "Friendly"], ["H", "Hostile"], ["N", "Neutral"], ["U", "Unknown"]];
const GX_STYLES = [["accent", "Amber"], ["alert", "Red"], ["plain", "White"]];

async function loadGraphics() {
  // "#graphics=<id>&embed=1": the editor over an editorial page, with Done in its bar, back to the page.
  const v = location.hash.slice(1), q = v.startsWith("graphics=") ? v.slice(9).split("&") : [""], id = q[0];
  GX.embed = q.includes("embed=1"); document.body.classList.toggle("gxembed", GX.embed);
  if (id) return gxEdit(id);
  let d; try { d = await api("/api/graphics"); } catch (e) { $("#v-graphics").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  GX.list = d; GX.pick = GX.pick || null;
  setTimeout(() => { const b = document.getElementById("gxbrowse"); if (b) b.onclick = async () => { const p = await browse({ title: "Open a graphic", kind: "graphics", action: "Open", group: "Size" }); if (p) location.hash = "#graphics=" + p[0].id; }; }, 0);
  if (GX.pick) GX.pick = new Set([...GX.pick].filter(id => d.graphics.some(g => g.id === id)));
  const sel = !!GX.pick;
  const G = d.graphics, last = [...G].sort((x, y) => (y.updated || 0) - (x.updated || 0))[0];
  const card = g => `<div class="gxcard${sel && GX.pick.has(g.id) ? " picked" : ""}">${sel ? `<label class="gxpick"><input type="checkbox" data-gxpick="${esc(g.id)}"${GX.pick.has(g.id) ? " checked" : ""} aria-label="Pick ${esc(g.title)}"></label>` : ""}
      <a class="gxthumb" href="#graphics=${esc(g.id)}" aria-label="Open ${esc(g.title)}"><img src="/api/graphics/svg?id=${esc(g.id)}&v=${Math.round(g.updated)}" alt="" loading="lazy"></a>
      <div class="gxcb"><a class="lt" href="#graphics=${esc(g.id)}">${esc(g.title)}</a>
        <div class="lm">${esc(d.sizes[g.size] || g.size)} · ${esc(d.themes[g.theme] || g.theme)} · ${n(g.n_callouts)} callout${g.n_callouts === 1 ? "" : "s"} · ${n(g.n_items)} figure${g.n_items === 1 ? "" : "s"} · saved ${posted(g.updated)}</div>
        <div class="row small">${starBtn("graphic", g.id, g.title)}<button type="button" class="small" data-gxopen="${esc(g.id)}">Open in Studio</button><button type="button" class="small" data-gxdup="${esc(g.id)}">Duplicate</button>${dpBtn({ kind: "graphic", ref: g.id, title: g.title })}<span class="spacer"></span>
          ${accCan("maps") ? `<button type="button" class="small danger" data-gxdel="${esc(g.id)}" data-gxt="${esc(g.title)}">Delete</button>` : ""}</div></div></div>`;
  $("#v-graphics").innerHTML = `<div class="vhead"><div><h1>Graphics</h1></div><span class="spacer"></span>
      ${G.length ? `<button type="button" id="gxselect" aria-pressed="${sel}" class="${sel ? "on" : ""}">${sel ? "Done" : "Select"}</button>${accCan("maps") ? `<button type="button" class="danger" id="gxdelall">Delete all…</button>` : ""}` : ""}
      ${G.length ? `<button type="button" id="gxbrowse">Open a graphic…</button>` : ""}<button type="button" class="primary" id="gxnew">New graphic</button></div>
    ${dashGrid([
      dashGlance([{ v: n(G.length), l: "Graphics", go: "gx-all" }, { v: n(G.reduce((a, g) => a + (g.n_callouts || 0), 0)), l: "Callouts" },
        { v: n(G.reduce((a, g) => a + (g.n_items || 0), 0)), l: "Figures" }, { v: n(G.filter(g => g.updated > Date.now() / 1000 - 7 * 86400).length), l: "Saved this week" }], { key: "gx-glance" }),
      last ? dashCard({ key: "gx-last", title: "Last worked on", ts: last.updated, w: 12, body: `<div class="dhero"><a href="#graphics=${esc(last.id)}" aria-label="Open ${esc(last.title)}"><img src="/api/graphics/svg?id=${esc(last.id)}&v=${Math.round(last.updated)}" alt=""></a>
        <div><b>${esc(last.title)}</b><p class="small muted">${esc(d.sizes[last.size] || last.size)} · ${esc(d.themes[last.theme] || last.theme)}</p>
        <div class="row"><button type="button" data-gxopen="${esc(last.id)}">Open</button><button type="button" data-gxdup="${esc(last.id)}">Duplicate</button></div></div></div>` }) : "",
      dashCard({ key: "gx-all", title: "All graphics", srcs: String(G.length), body: `${sel ? `<div class="gxselbar" id="gxselbar"></div>` : ""}${G.length ? `<div class="gxgrid${sel ? " gxpicking" : ""}">${G.map(card).join("")}</div>` : `<div class="empty">No graphics yet.</div>`}` })])}
    <section id="gxtrash"></section>`;
  $("#gxnew").onclick = gxNew;
  edTrash($("#gxtrash"), ["graphic"], loadGraphics);
  const sb = $("#gxselect"); if (sb) sb.onclick = () => { GX.pick = GX.pick ? null : new Set(); loadGraphics(); };
  const da = $("#gxdelall"); if (da) da.onclick = async () => {
    if (!await confirmDo("Delete every graphic?", `<p>All ${d.graphics.length} graphics go to Recently deleted, below the list, for 30 days; each can be restored from there. Editorials that hold one lose that page until it is restored.</p>`, "Delete all", "DELETE")) return;
    try { const r = await post("/api/graphics/deletemany", { all: true }); toast(`${r.deleted} graphic${r.deleted === 1 ? "" : "s"} moved to Recently deleted`); GX.pick = null; loadGraphics(); } catch (er) { toast(er.message); } };
  if (sel) gxSelBar();
}
// Select: pick graphics, then send them to dossiers as one PDF (each graphic one page), put that PDF on Wormhole with its
// QR code sent to the dossiers picked, or delete them. No dossier is picked for you.
async function gxSelBar() {
  const bar = $("#gxselbar"); if (!bar) return;
  const n_ = GX.pick.size, all = GX.list.graphics.length;
  if (!GX.tg) { try { GX.tg = await api("/api/graphics/targets"); } catch (_) { GX.tg = { dossiers: [] }; } }
  const D = (GX.tg.dossiers || []).filter(x => !x.sealed);
  bar.innerHTML = `<div class="row"><b>${n_} of ${all} picked</b><button type="button" class="small ghost" data-gxsall>${n_ === all ? "Pick none" : "Pick all"}</button><span class="spacer"></span>
      ${accCan("maps") ? `<button type="button" class="small danger" data-gxsdel${n_ ? "" : " disabled"}>Delete picked…</button>` : ""}</div>
    ${accCan("dossiers") ? `<div class="gxseld"><span class="small muted">Dossiers</span>${D.map(x => `<label class="small"><input type="checkbox" data-gxsd="${esc(x.id)}"> ${esc(x.name)}</label>`).join("") || `<span class="small muted">No dossiers</span>`}</div>
    <div class="row small"><button type="button" class="small primary" data-gxsgo="send"${n_ && D.length ? "" : " disabled"}>Send to dossiers</button><button type="button" class="small" data-gxsgo="wh"${n_ && D.length ? "" : " disabled"}>Wormhole + QR code</button><span class="muted small" id="gxselmsg"></span></div>` : ""}`;
}
// One PDF of the picked graphics, a page each, drawn on the page from each graphic's own drawing.
async function gxManyPdf(ids, say) {
  const pages = [];
  for (const [i, id] of ids.entries()) {
    say(`Drawing ${i + 1} of ${ids.length}…`);
    const svg = await (await fetch(`/api/graphics/svg?id=${encodeURIComponent(id)}`, { credentials: "same-origin" })).text();
    const blob = await gxPng(2, svg), img = await createImageBitmap(blob), c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0);
    const pw = img.width >= img.height ? 11 : 8.5;
    pages.push({ jpg: await mxJpg(c), w: c.width, h: c.height, pw, ph: pw * img.height / img.width });
  }
  const pdf = mxPdfPages(pages, "Piquet graphics");
  return { pdf, url: await new Promise(ok => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(pdf); }) };
}
document.addEventListener("change", e => {
  const c = e.target.closest && e.target.closest("[data-gxpick]"); if (!c || !GX.pick) return;
  c.checked ? GX.pick.add(c.dataset.gxpick) : GX.pick.delete(c.dataset.gxpick); c.closest(".gxcard").classList.toggle("picked", c.checked); gxSelBar();
});
document.addEventListener("click", e => { const o = e.target.closest && e.target.closest("[data-gxopen]"); if (o) location.hash = "#graphics=" + o.dataset.gxopen; });
document.addEventListener("click", async e => {
  if (!GX.pick || !e.target.closest("#v-graphics")) return;
  if (e.target.closest("[data-gxsall]")) { const all = GX.list.graphics.map(g => g.id); GX.pick = GX.pick.size === all.length ? new Set() : new Set(all); loadGraphics(); return; }
  // While picking, a tap on a card picks it rather than opening it.
  const card = e.target.closest(".gxgrid.gxpicking .gxcard"); if (card && !e.target.closest("input, button")) { e.preventDefault(); const c = card.querySelector("[data-gxpick]"); if (c) { c.checked = !c.checked; c.dispatchEvent(new Event("change", { bubbles: true })); } return; }
  if (e.target.closest("[data-gxsdel]")) { const ids = [...GX.pick];
    if (!await confirmDo(`Delete ${ids.length} graphic${ids.length === 1 ? "" : "s"}?`, "<p>They go to Recently deleted, below the list, for 30 days; each can be restored from there.</p>", "Delete")) return;
    try { const r = await post("/api/graphics/deletemany", { ids }); toast(`${r.deleted} moved to Recently deleted`); GX.pick = new Set(); loadGraphics(); } catch (er) { toast(er.message); } return; }
  const go = e.target.closest("[data-gxsgo]"); if (!go) return;
  const say = t => { const m = $("#gxselmsg"); if (m) m.textContent = t; }, ids = [...GX.pick], dossiers = [...document.querySelectorAll("[data-gxsd]:checked")].map(x => x.dataset.gxsd);
  if (!dossiers.length) { say("Pick a dossier"); return; }
  $$("[data-gxsgo]").forEach(x => { x.disabled = true; });
  try {
    const P = await gxManyPdf(ids, say), mb = P.pdf.size / 1048576;
    if (go.dataset.gxsgo === "send") {
      if (mb > 12) { say(`The PDF is ${mb.toFixed(1)} MB, over what one push carries (12 MB): use Wormhole + QR code.`); return; }
      say("Sending…"); const r = await post("/api/graphics/sendmany", { ids, dossiers, pdf: P.url });
      say([r.sent.length ? `Sent to ${r.sent.join(", ")}` : "", ...r.errors].filter(Boolean).join(". ") || "Not sent");
    } else {
      if (!confirm(`Uploads about ${mb < 1 ? Math.max(1, Math.round(mb * 1024)) + " KB" : (mb * 1.01).toFixed(1) + " MB"} to Wormhole, encrypted here. The link works for 24 hours, and each dossier picked gets its QR code and link.`)) { say(""); return; }
      const { job } = await post("/api/graphics/wormhole/start", { ids, dossiers, pdf: P.url });
      for (;;) { await new Promise(r => setTimeout(r, 1500)); const J = await post("/api/graphics/wormhole/job", { job }); say(J.step || "");
        if (!J.done) continue; if (J.error) { say(J.error); break; }
        say(`Online until ${new Date(J.result.until * 1000).toLocaleString()}; the QR code and link went to ${J.result.sent.join(", ") || "no dossier"}${J.result.errors.length ? ". " + J.result.errors.join("; ") : ""}.`); break; }
    }
  } catch (er) { say(er.message); } finally { $$("[data-gxsgo]").forEach(x => { x.disabled = false; }); }
});
document.addEventListener("click", async e => {
  const du = e.target.closest("[data-gxdup]");
  if (du) { du.disabled = true; try { const g = await post("/api/graphics/duplicate", { id: du.dataset.gxdup }); toast(`Made ${g.title}`); loadGraphics(); } catch (er) { toast(er.message); du.disabled = false; } return; }
  const de = e.target.closest("[data-gxdel]");
  // To Recently deleted, with Undo at once.
  if (de) { try { const r = await post("/api/graphics/delete", { id: de.dataset.gxdel }); edDeleted(de.dataset.gxt, r.trash, loadGraphics); loadGraphics(); } catch (er) { toast(er.message); } return; }
  const dr = e.target.closest("[data-gfxdraft]");
  if (dr) { dr.disabled = true; try { const g = await post("/api/graphics/draft", { theater: dr.dataset.gfxdraft }); location.hash = "#graphics=" + g.id; } catch (er) { toast(er.message); dr.disabled = false; } }
});

// Preset layouts: each sets where the map and the figures sit, which show and how the figures are drawn, through the
// same layout settings Reset clears. The words, callouts, markers, figures and sources stay as they are; Undo takes it back.
// Thumbnails on a 30 by 40 page: h headline, m map, f figures, n note lines.
const GX_LAYOUTS = [
  ["sidebar", "Map with sidebar", "M3 3h24v4H3zM3 9h15v26H3zM20 9h7v4h-7zM20 15h7v4h-7zM20 21h7v4h-7z", { style: { panel_place: "right", panel_size: .34, pins: "auto" }, map: { on: true } }],
  ["bignum", "Big number", "M3 3h24v4H3zM5 10h20v12H5zM3 25h24v10H3z", { style: { panel_place: "top", panel_size: .42 }, kind: "numbers", map: { on: true }, locator: false }],
  ["timeline", "Timeline", "M3 3h24v4H3zM3 9h24v17H3zM3 29h24v1H3zM6 27h2v5H6zM14 27h2v5h-2zM22 27h2v5h-2z", { style: { panel_place: "bottom", panel_size: .32 }, kind: "timeline", map: { on: true } }],
  ["sidebyside", "Side by side", "M3 3h24v4H3zM3 9h11v26H3zM16 9h11v26H16z", { style: { panel_place: "left", panel_size: .5 }, kind: "bars", map: { on: true } }],
  ["callout", "Callout map", "M3 3h24v4H3zM3 9h24v22H3zM3 32h24v3H3z", { style: { figs_off: true, pins: "numbers" }, map: { on: true }, legend: "bl" }],
  ["factsheet", "Fact sheet", "M3 3h24v4H3zM3 9h11v8H3zM16 9h11v8H16zM3 19h11v8H3zM16 19h11v8H16zM3 29h24v2H3zM3 33h16v2H3z", { kind: "numbers", map: { on: false } }]];
function gxLayoutApply(key) {
  const L = GX_LAYOUTS.find(x => x[0] === key); if (!L || !GX.d) return; const o = L[3];
  gxSet(d => {
    const keep = Object.fromEntries(Object.entries(d.style || {}).filter(([k]) => !["panel_place", "panel_size", "pins", "figs_off", "layout"].includes(k)));
    d.style = { ...keep, ...(o.style || {}), layout: key };
    if (o.kind) d.stats = { ...d.stats, kind: o.kind };
    if (o.map) d.map = { ...d.map, ...o.map };
    if (o.locator != null) d.locator = { ...d.locator, on: o.locator };
    if (o.legend) d.legend = { ...d.legend, corner: o.legend };
  }, true);
}
function gxLayouts() {
  const cur = ((GX.d || {}).style || {}).layout || "";
  const dlg = gxDlg("Layout", `<div class="gxlays">${GX_LAYOUTS.map(([k, name, d]) => `<button type="button" class="gxlay${k === cur ? " on" : ""}" data-gxlay="${k}" aria-pressed="${k === cur}">
      <svg viewBox="0 0 30 38" aria-hidden="true"><rect width="30" height="38" fill="#fff" stroke="#9AA3AF"/><path d="${d}" fill="#3B4A5E"/></svg><span>${esc(name)}</span></button>`).join("")}</div>`);
  dlg.querySelectorAll("[data-gxlay]").forEach(b => b.onclick = () => { dlg.close(); gxLayoutApply(b.dataset.gxlay); });
}
// New graphic: blank, a draft from a theater, or from a saved map.
async function gxNew() {
  let th = [], maps = [];
  try { [th, maps] = await Promise.all([api("/api/theaters").then(r => r.theaters.filter(t => !t.retired)), api("/api/maps").then(r => r.maps.filter(m => m.crop)).catch(() => [])]); } catch (_) {}
  const dlg = gxDlg("New graphic", `<div class="gxnew">
      <button type="button" class="gxopt" data-new="blank"><b>Blank</b><span>Start from an empty graphic.</span></button>
      <div class="gxopt"><b>Draft from a theater</b><span>Its area, fighting countries, ISW's ground, the best-placed reports of the last two weeks as callouts, and its figures.</span>
        <div class="row small"><select id="gxth">${th.map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("")}</select><button type="button" class="small primary" data-new="theater"${th.length ? "" : " disabled"}>Draft</button></div></div>
      <div class="gxopt"><b>From a saved map</b><span>Its crop as the area, its named markers as callouts.</span>
        <div class="row small"><button type="button" class="small" data-new="map"${maps.length ? "" : " disabled"}>${maps.length ? "Pick a map…" : "No cropped maps"}</button></div></div></div>`);
  dlg.querySelectorAll("[data-new]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    const k = b.dataset.new;
    let mapId = "";
    if (k === "map") { const ids = new Set(maps.map(m => m.id)); const p = await browse({ title: "From a saved map", action: "Use", view: "grid",
        items: async () => (await api("/api/browse?kind=maps")).items.filter(x => ids.has(x.id)) });
      if (!p) { b.disabled = false; return; } mapId = p[0].id; }
    const body = k === "theater" ? { theater: dlg.querySelector("#gxth").value } : k === "map" ? { map: mapId } : { title: "Untitled graphic" };
    try { const g = await post("/api/graphics/draft", body); dlg.close(); location.hash = "#graphics=" + g.id; } catch (er) { toast(er.message); b.disabled = false; }
  });
}
function gxDlg(title, body) {
  let dlg = document.getElementById("gxdlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "gxdlg"; dlg.className = "gxdlg"; document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); }); }
  dlg.innerHTML = `<div class="dlg-h"><h2>${esc(title)}</h2><span class="spacer"></span><button class="ghost" data-close aria-label="Close">✕</button></div><div class="dlg-b">${body}</div>`;
  if (!dlg.open) dlg.showModal();
  return dlg;
}

// ---------------- the editor
// Graphic mode's tools, its strip's icons and the help bar's line for each tool.
const GX_TOOLS = [["select", "Select (V)", "M5 3l13 8-6 1.5 3.5 6.5-2.5 1.3-3.5-6.5L5 18z"], ["marker", "Marker (M)", "M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21zM12 7.5a2 2 0 1 1 0 4 2 2 0 0 1 0-4"],
  ["callout", "Callout (C)", "M4 5h16v10H10l-4 4v-4H4z"], ["text", "Words (W)", "M5 6V4h14v2M12 4v16M9 20h6"], ["box", "Text box (T)", "M3 5h18v14H3zM8 9h8M12 9v7"], ["pic", "Picture (I)", "M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 6M15.500 9.500h.01"], ["pen", "Draw (D)", "M4 20l4-1 11-11-3-3L5 16zM14 6l3 3"], ["figure", "Figures (F)", "M5 20V10M12 20V4M19 20v-7"],
  ["map", "Map (P)", "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14"]];
const GX_TAB_IC = { words: "M5 6V4h14v2M12 4v16M9 20h6", map: "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14", marks: "M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z",
  callouts: "M4 5h16v10H10l-4 4v-4H4z", figures: "M5 20V10M12 20V4M19 20v-7", sources: "M7 4h10v16l-5-3-5 3z", style: "M12 3a9 9 0 1 0 0 18c1 0 1.5-.8 1.5-1.5 0-1.5-1.5-1.5-1.5-3s1.2-1.5 2.5-1.5H17a4 4 0 0 0 4-4c0-4.4-4-8-9-8zM7.5 11h.01M10 7h.01M15 7h.01" };
const GX_HELP = { select: "<b>Click</b> a part to edit it | <b>Drag</b> a callout or marker to move it | <b>Right-click</b> for more",
  marker: "<b>Click</b> the map to place the marker in hand | Symbols & Icons picks another", callout: "<b>Add a callout</b> in Properties, then <b>drag</b> its box and its pin",
  text: "<b>Type</b> the headline, deck and note", pic: "<b>Pick</b> a picture, or <b>drop</b> one on the graphic | <b>Drag</b> it to move it, its corner to size it (<b>Shift</b> keeps its shape) | <b>Right-click</b> to edit it", box: "<b>Drag</b> a box on the graphic, or <b>click</b>, and type | <b>Click</b> a box to edit it, <b>drag</b> it to move it", pen: "<b>Drag</b> on the graphic to draw | Pen, Highlighter and Eraser in the bar | <b>Esc</b> or <b>V</b> gives the pointer back", figure: "<b>Add</b> figures from Piquet's numbers, each with its source", map: "<b>Click</b> the map for Move and zoom, Layers or Map mode" };
function gxTool(k, lock) {
  if (k === "pic") { gxPicAdd(); return; }
  if (inkIsTool(k) || k === "") { GX.tool = k || "select"; GX.add = false; GX.lock = false; gxInkBar(); gxChrome(); return; }
  GX.tool = k; GX.add = k === "marker"; GX.lock = !!lock && k !== "select";
  if (k === "marker") { GX.tab = "marks"; GX.mk = GX.mk || gxMkNew(); }
  else if (k === "callout") GX.tab = "callouts"; else if (k === "text") GX.tab = "words"; else if (k === "figure") GX.tab = "figures"; else if (k === "map") GX.tab = "map";
  gxTabs(); gxPanel(); gxInkBar(); if (k === "text") { const t = $("#gxt"); if (t) t.focus(); }
}
// Draw: the pen stays in hand stroke after stroke; Esc, V or Done gives the pointer back.
function gxInkBar() { const el = $("#gxinkbar"); if (!el) return; el.hidden = !inkIsTool(GX.tool); if (!el.hidden) inkBar(el, GX.tool, t => gxTool(t)); }
function gxChrome() {
  const k = inkIsTool(GX.tool) ? "pen" : GX.tool || "select"; const stg = $("#gxstage"); if (stg) { stg.classList.toggle("inking", k === "pen"); stg.classList.toggle("boxing", k === "box"); }
  $$("#v-graphics [data-gxtool]").forEach(b => { const on = b.dataset.gxtool === (GX.add ? "marker" : k); b.classList.toggle("on", on); b.classList.toggle("locked", on && !!GX.lock); });
  stHelp(GX_HELP[GX.add ? "marker" : k] || ""); const n = $("#gxtooln"); if (n) n.textContent = (GX_TOOLS.find(t => t[0] === (GX.add ? "marker" : k)) || [, ""])[1].replace(/ \(.\)$/, "");
  const sm = $("#gxsum"); if (sm && GX.d) sm.textContent = GX_NAV.summary();
  gxTask();
}
// The task bar under the selected callout or marker.
function gxItemMenu(id) {
  const x = gxObj(id); if (!x) return [];
  return [{ label: "Edit", run: () => GX_NAV.act(id, "edit") },
    { label: "Arrange", sub: [["front", "Bring to front"], ["up", "Bring forward"], ["down", "Send backward"], ["back", "Send to back"]].map(([k, l]) => ({ label: l, run: () => toast(GX_NAV.order(id, k)) })) },
    { label: x.lock ? "Unlock" : "Lock", run: () => toast(GX_NAV.lock(id, !x.lock)) }, { label: "Show in Layers", run: () => { GX.tab = "objects"; gxTabs(); gxPanel(); } }, "-",
    { label: "Delete", key: "Del", danger: true, off: !!x.lock, run: () => toast(GX_NAV.remove(id)) }];
}
function gxTask() {
  const root = $("#v-graphics"), id = GX.navSel || "", [k, i] = id.split(":"), el = (k === "c" || k === "m") && $(`#gxstage [data-gk="${k === "c" ? "callout" : "mark"}"][data-i="${i}"]`);
  if (!el || !gxObj(id)) { stTask(root, null); return; }
  const r = el.getBoundingClientRect(), f = root.querySelector(".stfcanvas").getBoundingClientRect(), x = gxObj(id);
  stTask(root, [r.left + r.width / 2 - f.left, r.bottom - f.top - 18], [{ label: "Edit", icon: "M4 20l1-5L16 4l4 4L9 19z", run: () => GX_NAV.act(id, "edit") },
    k === "m" ? { label: "Change symbol", icon: "M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7z", run: () => gxMkPick(x, (p, re) => gxSet(d => { Object.assign(d.marks[+i], p); }, re)) } : null,
    { label: x.lock ? "Unlock" : "Lock", icon: "M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3", run: () => toast(GX_NAV.lock(id, !x.lock)) }].filter(Boolean), () => gxItemMenu(id));
}
// Right-click on the graphic: a callout's or marker's menu, the map's, or the graphic's.
function gxGraphicMenu() {
  const st = $("#gxstage"); if (!st) return;
  stMenuBind(st, t => {
    const g = t.closest && t.closest("[data-gk]"), k = g && g.dataset.gk, i = g && g.dataset.i;
    if (k === "pic") { const p = GX.d.pics[+i]; return [{ label: "Edit picture…", run: () => gxPicEdit(+i) }, { label: p.fit === "contain" ? "Fill its box" : "Show it all", run: () => gxSet(d => { d.pics[+i].fit = p.fit === "contain" ? "cover" : "contain"; }) },
      { label: "Credit…", run: async () => { const c = await picCredit(p.credit); gxSet(d => { d.pics[+i].credit = c; }); } }, "-", { label: "Delete", danger: true, run: () => gxSet(d => { d.pics.splice(+i, 1); }) }]; }
    if (k === "box") return [{ label: "Edit", run: () => gxBoxEdit($("#gxstage svg.gfx"), { ...GX.d.boxes[+i] }, +i) }, "-", { label: "Delete", key: "Del", danger: true, run: () => gxSet(d => { d.boxes.splice(+i, 1); }) }];
    if (k === "callout" || k === "pin" || k === "mark") { const id = (k === "mark" ? "m:" : "c:") + i; GX_NAV.select(id); gxTask(); return gxItemMenu(id); }
    if (k === "map" || k === "locator" || k === "legend") return [{ label: "Move and zoom", run: () => GX_NAV.act("part:map", "move") }, { label: "Layers", run: () => GX_NAV.act("part:map", "layers") }, { label: "Edit in Map mode", run: gxEditMap }, "-",
      { label: "Place a marker here", run: () => gxTool("marker") }];
    if (k) return [{ label: "Edit " + (GX_PART[k] || k).toLowerCase(), run: () => gxFocus(k, +i) }];
    return [{ label: "Undo", key: "Ctrl Z", off: !GX.undo.length, run: () => gxStep("undo") }, { label: "Style", run: () => fxTab("style") }];
  });
  const fxTab = k => { GX.tab = k; gxTabs(); gxPanel(); };
}
function gxMenus() {
  const click = sel => () => { const b = $(sel); if (b && !b.disabled) b.click(); }, tab = k => () => { GX.tab = k; gxTabs(); gxPanel(); }, sel = () => GX.navSel && gxObj(GX.navSel) ? GX.navSel : "";
  return {
    File: () => [{ label: "New graphic…", run: () => { location.hash = "#graphics"; setTimeout(gxNew, 50); } }, { label: "Open…", run: () => { location.hash = "#studio"; setTimeout(stPalette, 50); } }, "-",
      { label: "History", run: click("#gxhist") }, { label: "Export", sub: [{ label: "Picture (PNG)", run: click("#gxpng") }, { label: "SVG", run: click("#gxsvgd") }, { label: "Print (PDF)", run: () => gxPdf() }] },
      { label: "Send…", run: click("#gxsend") }, "-", { label: "Close", run: () => { location.hash = GX.embed ? location.hash : "#studio"; } }],
    Edit: () => [{ label: "Undo", key: "Ctrl Z", off: !GX.undo.length, run: () => gxStep("undo") }, { label: "Redo", key: "Ctrl Y", off: !GX.redo.length, run: () => gxStep("redo") }, "-",
      { label: "Delete", key: "Del", off: !sel(), run: () => toast(GX_NAV.remove(sel())) }],
    Object: () => sel() ? gxItemMenu(sel()) : [{ label: "Select a callout or marker first", off: true }],
    Select: () => [{ label: "Select tool", key: "V", run: () => gxTool("select") }, { label: "Deselect", key: "Esc", run: () => { GX_NAV.select(""); gxTask(); } }, { label: "Find a part…", run: tab("objects") }],
    View: () => [...Object.entries((GX.list || {}).sizes || { portrait: "Portrait", landscape: "Landscape", square: "Square" }).map(([k, v]) => ({ label: v + (GX.d.size === k ? "  ✓" : ""), run: click(`[data-gxsize="${k}"]`) })), "-",
      { label: (STF.help ? "Hide" : "Show") + " the help bar", run: stHelpToggle }, { label: "Keys…", run: () => edKeys() }],
    Window: () => GX_TABS.map(([k, l]) => ({ label: k === "objects" ? "Layers" : l, run: tab(k) })).concat([{ label: "Symbols & Icons", run: () => $('#v-graphics [data-stfly="sym"]').click() }]),
    Graphic: () => [{ label: "Add a marker", run: () => gxTool("marker") }, { label: "Draw", key: "D", run: () => gxTool("pen") }, { label: "Add a text box", key: "T", run: () => gxTool("box") }, { label: "Add a picture", key: "I", run: gxPicAdd }, { label: "Add a callout", run: () => { gxTool("callout"); setTimeout(click("#gxcadd"), 30); } }, { label: "Figures", run: tab("figures") }, { label: "Sources", run: tab("sources") }, "-",
      { label: "Edit the map in Map mode", run: gxEditMap }, { label: "Look and colours", run: tab("style") }],
    Layout: () => [...GX_LAYOUTS.map(([k, name]) => ({ label: name + (((GX.d || {}).style || {}).layout === k ? "  ✓" : ""), run: () => gxLayoutApply(k) })), "-", { label: "All layouts…", run: gxLayouts }],
    Help: () => [{ label: "Learn the Studio", run: () => openTour(false, { learn: true }) }, { label: "Search tools and work", key: "Ctrl K", run: stPalette }] };
}
document.addEventListener("click", e => { const b = e.target.closest("#v-graphics [data-gxtool]"); if (b && e.detail < 2) gxTool(b.dataset.gxtool); });
// Double-click a tool to keep it on; Esc or V gives Select back.
document.addEventListener("dblclick", e => { const b = e.target.closest && e.target.closest("#v-graphics [data-gxtool]"); if (b && b.dataset.gxtool !== "select") gxTool(b.dataset.gxtool, true); });
document.addEventListener("click", e => { const b = e.target.closest("#v-graphics [data-gxqa]"), id = GX.navSel; if (!b || !id || !gxObj(id)) return; const k = b.dataset.gxqa;
  toast(k === "del" ? GX_NAV.remove(id) : k === "lock" ? GX_NAV.lock(id, !gxObj(id).lock) : GX_NAV.order(id, k)); gxPanel(); });
document.addEventListener("keydown", e => {
  if (!GX.d || !location.hash.startsWith("#graphics=") || e.ctrlKey || e.metaKey || e.altKey || !e.target.closest || e.target.closest("input, textarea, select, [contenteditable], dialog")) return;
  if (e.key === "Escape" && GX.tool && GX.tool !== "select") { e.preventDefault(); gxTool("select"); return; }
  const k = { v: "select", m: "marker", c: "callout", w: "text", t: "box", i: "pic", d: "pen", f: "figure", p: "map" }[e.key.toLowerCase()]; if (k) { e.preventDefault(); gxTool(k); }
});

async function gxEdit(id) {
  let d; try { d = await api(`/api/graphics/get?id=${encodeURIComponent(id)}`); } catch (e) { $("#v-graphics").innerHTML = `<p class="err">${esc(e.message)}</p> <a href="#graphics">Back to Graphics</a>`; return; }
  d.marks = d.marks || []; d.style = d.style || {};
  // Changes not saved last time, kept on this device: offered back (edit.js).
  const kept = await edOfferKept("graphic", d.id, d.updated, "this graphic");
  if (kept) d = { ...d, ...kept, id: d.id, v: d.v };
  GX.d = d; GX.open = -1; GX.navSel = ""; GX.tool = "select"; GX.undo = []; GX.redo = []; GX.hist = 0; GX.add = false; GX.mk = null;
  if (!GX.th) { try { GX.th = (await api("/api/theaters")).theaters.filter(t => !t.retired); } catch (_) { GX.th = []; } }
  const L = GX.list || { sizes: { portrait: "Portrait", landscape: "Landscape", square: "Square" }, themes: { agency: "Agency (light)", night: "Night (dark)" } };
  // Graphic mode in the Studio's frame: its tools down the left, the part's settings, Layers and Libraries docked on
  // the right with a strip for each kind of part, the shape and look along the document's tab.
  $("#v-graphics").innerHTML = stFrame({ mode: "graphic", back: GX.embed ? null : ["#studio", "Studio"], backId: "gxback",
    name: `<span class="stfname">${esc(d.title || "Graphic")}</span>`,
    undo: `<button type="button" class="small" id="gxundo" aria-label="Undo" disabled>Undo</button><button type="button" class="small" id="gxredo" aria-label="Redo" disabled>Redo</button>`,
    top: `<span class="gxseg" role="group" aria-label="Shape">${Object.entries(L.sizes).map(([k, v]) => `<button type="button" data-gxsize="${k}" class="${d.size === k ? "on" : ""}" aria-pressed="${d.size === k}">${esc(v)}</button>`).join("")}</span>
      <button type="button" class="small" id="gxlayb">Layout</button>
      <span class="gxseg" role="group" aria-label="Look">${Object.entries(L.themes).map(([k, v]) => `<button type="button" data-gxtheme="${k}" class="${d.theme === k ? "on" : ""}" aria-pressed="${d.theme === k}">${esc(v)}</button>`).join("")}</span>
      <label class="gxacc" title="Accent colour"><input type="color" id="gxaccent" value="${esc(d.accent || "#F2A33A")}" aria-label="Accent colour"></label>
      <span class="small" id="gxstate"></span><button type="button" class="small ghost" id="gxhist">History</button>
      <button type="button" class="small" id="gxpng">Picture</button><button type="button" class="small" id="gxsvgd">SVG</button><button type="button" class="small primary" id="gxsend">Send…</button>${GX.embed ? `<button type="button" class="small primary" id="gxdone">Done, back to the page</button>` : ""}`,
    tools: GX_TOOLS.map(([k, l, ic]) => [k, l, ic, "data-gxtool"]), menus: gxMenus(),
    dock: [["props", "Properties", `<h3 id="gxph"></h3><div id="gxqa"></div><div class="gxpanel" id="gxpanel"></div>`], ["layers", "Layers", `<div id="gxlayers"></div>`],
      ["lib", "Libraries", `<p class="small muted">Symbols, icons and flags for markers.</p><button type="button" data-stfly="sym">Symbols &amp; Icons</button>`]],
    strip: GX_TABS.filter(t => t[0] !== "objects").map(([k, l]) => ["gx-" + k, l, GX_TAB_IC[k]]).concat([["layers", "Layers", "M12 3 2 8l10 5 10-5zM2 13l10 5 10-5M2 17.5l10 5 10-5"]]),
    canvas: `<div class="edinkbar" id="gxinkbar" hidden></div><div class="gxstage" id="gxstage">${loaderHtml()}</div>`,
    status: `<span class="small muted" id="gxsum"></span><span class="spacer"></span><span class="stftool" id="gxtooln"></span>` });
  const fx = { menus: gxMenus(), sym: () => { GX.tab = "marks"; gxTabs(); gxPanel(); gxMkPick(GX.mk || (GX.mk = gxMkNew()), (p, re) => { Object.assign(GX.mk, p); if (re) gxPanel(); }); },
    "open:layers": () => { GX.tab = "objects"; gxPanel(); }, "open:props": () => { if (GX.tab === "objects") { GX.tab = "words"; gxPanel(); } } };
  GX_TABS.forEach(([k]) => { fx["gx-" + k] = () => { GX.tab = k; gxTabs(); gxPanel(); }; });
  stFrameBind($("#v-graphics"), fx);
  inkCapture($("#gxstage"), { tool: () => GX.tool, box: () => $("#gxstage svg.gfx"), list: () => GX.d.ink || [], paths: () => $$("#gxstage svg.gfx g.ink path"),
    add: st => gxSet(d => { d.ink = [...(d.ink || []), st].slice(-400); }), drop: idx => gxSet(d => { d.ink = (d.ink || []).filter((_, i) => !idx.includes(i)); }) });
  gxGraphicMenu();
  $$("#v-graphics [data-gxsize]").forEach(b => b.onclick = () => { $$("#v-graphics [data-gxsize]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }); gxSet(d => { d.size = b.dataset.gxsize; }); });
  const stg0 = $("#gxstage"); stg0.addEventListener("dragover", e => { if ([...(e.dataTransfer.types || [])].includes("Files")) e.preventDefault(); });
  stg0.addEventListener("drop", async e => { const f = e.dataTransfer.files && e.dataTransfer.files[0]; if (!f) return; e.preventDefault(); const s = $("#gxstage svg.gfx"), at = s ? gxBoxAt(s, e) : null; gxPicPut(await picFromFile(f, true), at); });
  $("#gxlayb").onclick = gxLayouts; if (sessionStorage.getItem("piquet.gxlayouts")) { sessionStorage.removeItem("piquet.gxlayouts"); setTimeout(gxLayouts, 0); }
  $("#gxundo").onclick = () => gxStep("undo"); $("#gxredo").onclick = () => gxStep("redo"); gxHistBtns();
  $$("#v-graphics [data-gxtheme]").forEach(b => b.onclick = () => { $$("#v-graphics [data-gxtheme]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }); gxSet(d => { d.theme = b.dataset.gxtheme; }); });
  $("#gxaccent").oninput = e => gxSet(d => { d.accent = e.target.value; });
  $("#gxpng").onclick = () => gxPng().then(b => mxSaveBlob(b, gxFile("png"))).catch(er => toast(er.message));
  $("#gxsvgd").onclick = () => mxSaveBlob(new Blob([GX.svg || ""], { type: "image/svg+xml" }), gxFile("svg"));
  $("#gxsend").onclick = gxSend;
  $$("#v-graphics [data-gxtab]").forEach(b => b.onclick = () => { GX.tab = b.dataset.gxtab; gxTabs(); gxPanel(); });
  $("#gxhist").onclick = () => edHistory("graphic", GX.d.id, GX.d.title || "this graphic", () => gxEdit(GX.d.id));
  GX.ed = edReg("graphic", { label: "This graphic", kind: "graphic", id: () => GX.d && GX.d.id, el: () => $("#gxstate"),
    save: force => { clearTimeout(GX.save); return gxSaveNow(force); }, reload: () => gxEdit(GX.d.id),
    copy: async () => { const r = await post("/api/graphics/save", { ...GX.d, id: "", v: undefined, title: `${GX.d.title} (my copy)`.slice(0, 120) }); toast(`Saved as ${r.doc.title}`); location.hash = "#graphics=" + r.doc.id; },
    snapshot: () => GX.d, active: () => !!GX.d && location.hash.startsWith("#graphics=") && !document.querySelector("#gxdlg[open]"),
    stays: h => !!GX.d && h.startsWith("#graphics=" + GX.d.id), nokeys: [],
    keys: [...ON_KEYS, ["Shift+F10 or the menu key on the map", "Move and zoom, Layers, Edit in map editor"]] });
  if (kept) { GX.ed.dirty(); GX.save = setTimeout(gxSaveNow, 450); }
  gxPanel(); gxRender();
}
const gxFile = ext => ((GX.d && GX.d.title) || "graphic").replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-").slice(0, 60) + "." + ext;
function mxSaveBlob(blob, name) { const a = document.createElement("a"), u = URL.createObjectURL(blob); a.href = u; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000); }
function gxTabs() {
  const f = $("#v-graphics .stf"); if (f && f.stDock) f.stDock(GX.tab === "objects" ? "layers" : "props");
  $$("#v-graphics [data-stfly^='gx-']").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.stfly === "gx-" + GX.tab)));
  const h = $("#gxph"); if (h) h.textContent = (GX_TABS.find(t => t[0] === GX.tab) || [, ""])[1];
}
// Change the graphic, then save it (a moment after the last change) and draw it again.
function gxSet(fn, panel) { gxPush(panel); fn(GX.d); if (panel) gxPanel(); gxState("Saving…"); clearTimeout(GX.save); GX.save = setTimeout(gxSaveNow, 450); }
// History: a snapshot of the graphic before each change (typing and sliding within a moment count as one), 80 at most.
function gxPush(force) {
  const now = Date.now(), burst = !force && GX.undo.length && now - GX.hist < 800; GX.hist = now;
  if (burst) return;
  GX.undo.push(JSON.stringify(GX.d)); if (GX.undo.length > 80) GX.undo.shift(); GX.redo = []; gxHistBtns();
}
function gxHistBtns() { const u = $("#gxundo"), r = $("#gxredo"); if (u) u.disabled = !GX.undo.length; if (r) r.disabled = !GX.redo.length; }
function gxStep(way) {
  const from = way === "undo" ? GX.undo : GX.redo, to = way === "undo" ? GX.redo : GX.undo;
  if (!from.length || !GX.d) return;
  clearTimeout(GX.save); to.push(JSON.stringify(GX.d)); GX.d = JSON.parse(from.pop()); GX.hist = 0; GX.open = -1;
  $$("#v-graphics [data-gxsize]").forEach(x => { x.classList.toggle("on", x.dataset.gxsize === GX.d.size); x.setAttribute("aria-pressed", x.dataset.gxsize === GX.d.size); });
  const th = $("#gxtheme"); if (th) th.value = GX.d.theme; const ac = $("#gxaccent"); if (ac) ac.value = GX.d.accent || "#F2A33A";
  gxHistBtns(); gxPanel(); gxState("Saving…"); GX.save = setTimeout(gxSaveNow, 200);
}
document.addEventListener("keydown", e => {
  if (!(e.ctrlKey || e.metaKey) || !GX.d || !location.hash.startsWith("#graphics=")) return;
  const k = e.key.toLowerCase(); if (k !== "z" && k !== "y") return;
  const t = e.target; if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && !/^(range|color|checkbox)$/.test(t.type || "")) return;
  e.preventDefault(); gxStep(k === "y" || e.shiftKey ? "redo" : "undo");
});
// The save state is edit.js's: "Saving…" here means changes waiting to save.
const gxState = t => { if (!GX.ed) { const s = $("#gxstate"); if (s) s.textContent = t; return; } if (t === "Saving…") GX.ed.dirty(); else if (t === "Saved") { if (!GX.busy && GX.ed.st === "saving") GX.ed.saved(); } else GX.ed.failed({ message: t }); };
// Never throws: a failure shows on the save state with Retry; a save on an older copy asks what to do (edit.js).
async function gxSaveNow(force = false) {
  if (GX.busy) { GX.again = true; return; }
  GX.busy = true; if (GX.ed) GX.ed.saving();
  const sent = JSON.stringify(GX.d);
  try { const r = await post("/api/graphics/save", { ...GX.d, force: !!force });
    // Changed while it saved: keep what is on screen (it saves next), take only the save count and who added what.
    if (JSON.stringify(GX.d) !== sent) { GX.d.v = r.doc.v; for (const k of ["callouts", "marks"]) { const pv = Object.fromEntries((r.doc[k] || []).map(x => [x.id, x.prov])); (GX.d[k] || []).forEach(x => { if (pv[x.id]) x.prov = pv[x.id]; }); } }
    else GX.d = { ...r.doc, callouts: r.doc.callouts };
    gxShow(r.svg); GX.busy = false; if (GX.ed && !GX.again) GX.ed.saved(); }
  catch (e) { GX.busy = false; GX.again = false; if (GX.ed) GX.ed.failed(e); return; }
  if (GX.again) { GX.again = false; gxSaveNow(); }
}
async function gxRender() { try { const r = await post("/api/graphics/render", GX.d); gxShow(r.svg); gxState("Saved"); } catch (e) { $("#gxstage").innerHTML = `<p class="err">${esc(e.message)}</p>`; } }
function gxShow(svg) {
  GX.svg = svg; const st = $("#gxstage"); if (!st) return;
  st.innerHTML = `<div class="gxpaper">${svg}</div>`;
  const s = st.querySelector("svg"); s.removeAttribute("width"); s.removeAttribute("height");
  s.querySelectorAll("a").forEach(a => { a.addEventListener("click", e => e.preventDefault()); a.setAttribute("tabindex", "-1"); });
  gxWire(s); gxParts(s); gxChrome();
}
// Every part of the graphic is a control a keyboard reaches: Enter or Space edits it (the map opens its menu, as
// Shift+F10 or the menu key does), arrow keys move a callout's box or a marker. Focus stays on the part as it redraws.
const GX_PART = { pic: "Picture", box: "Text box", title: "Headline", deck: "Deck", map: "Map", locator: "Locator globe", legend: "Key", stats: "Figures panel", sources: "Sources line" };
function gxParts(s) {
  s.querySelectorAll("[data-gk]").forEach(g => {
    const k = g.dataset.gk, i = +g.dataset.i, c = GX.d.callouts[i], m = GX.d.marks[i];
    const name = k === "callout" ? `Callout ${i + 1}${c && (c.title || c.place) ? ": " + (c.title || c.place) : ""}${c && c.lock ? ", locked" : ""}` : k === "pin" ? `Pin of callout ${i + 1}`
      : k === "mark" ? `Marker ${i + 1}${m && m.label ? ": " + m.label : ""}${m && m.lock ? ", locked" : ""}` : k === "item" ? `Figure ${i + 1}` : GX_PART[k] || k;
    g.setAttribute("tabindex", "0"); g.setAttribute("role", "button"); g.setAttribute("aria-label", name + (k === "map" ? ", opens a menu" : ""));
    if (k === "map") g.setAttribute("aria-haspopup", "menu");
  });
  const hi = GX.navSel || ""; const [hk, hi_] = hi.split(":");
  const sel = hk === "c" ? `[data-gk=callout][data-i="${hi_}"]` : hk === "m" ? `[data-gk=mark][data-i="${hi_}"]` : "";
  if (sel) { const el = s.querySelector(sel); if (el) el.classList.add("gxsel"); }
  if (GX.svgFocus) { const el = s.querySelector(GX.svgFocus); GX.svgFocus = ""; if (el) el.focus({ preventScroll: true }); }
}
document.addEventListener("keydown", e => {
  const g = e.target.closest && e.target.closest(".gxstage [data-gk]"); if (!g || !GX.d) return;
  const k = g.dataset.gk, i = +g.dataset.i, focusSel = `[data-gk="${k}"][data-i="${g.dataset.i || ""}"]`;
  if (k === "map" && (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10") || e.key === "Enter" || e.key === " ")) { e.preventDefault(); const r = g.getBoundingClientRect(); gxMapMenu(r.left + r.width / 2, r.top + r.height / 3, g); return; }
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); gxFocus(k, i); return; }
  const st = onArrow(e); if (!st || e.altKey || e.ctrlKey || e.metaKey) return;
  if (k === "callout" || k === "mark") { e.preventDefault(); GX.svgFocus = focusSel; onSay(GX_NAV.move((k === "mark" ? "m:" : "c:") + i, st[0], st[1])); }
});
// Tap a part to edit it; drag a callout's box or pin.
function gxWire(s) {
  const map = (s.dataset.map || "").split(",").map(Number), box = (s.dataset.box || "").split(",").map(Number);
  const pt = e => { const p = s.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; return p.matrixTransform(s.getScreenCTM().inverse()); };
  s.addEventListener("pointerdown", e => {
    if (e.button > 0) return;      // the right button is the menu's alone
    if (GX.tool === "box") { gxBoxDraw(s, e); return; }
    if (GX.add && map.length === 4 && box.length === 4) {      // "Place on the map": the next tap on the map puts the marker there
      const a = pt(e);
      if (a.x >= map[0] && a.x <= map[2] && a.y >= map[1] && a.y <= map[3]) { e.preventDefault(); gxPlaceMark(...gxLL(a.x, a.y, map, box), e.shiftKey, [e.clientX, e.clientY]); return; }
    }
    const g = e.target.closest("[data-gk]"); if (!g) { if (GX.navSel) { GX_NAV.select(""); gxPanel(); } return; }
    const k = g.dataset.gk, i = +g.dataset.i;
    if (k === "box") { gxBoxMove(s, g, e, i); return; }
    if (k === "pic") { gxPicMove(s, g, e, i); return; }
    if (k === "map") { gxMapMenu(e.clientX, e.clientY); return; }
    if ((k === "callout" || k === "pin" || k === "mark") && map.length === 4) {
      const obj = (k === "mark" ? GX.d.marks : GX.d.callouts)[i];
      if (obj && obj.lock) { gxFocus(k, i); toast("Locked: unlock it in Objects to move it"); return; }
      e.preventDefault(); g.setPointerCapture(e.pointerId);
      const a = pt(e); let moved = false, dx = 0, dy = 0;
      const mv = ev => { const b = pt(ev); dx = b.x - a.x; dy = b.y - a.y; if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
        g.setAttribute("transform", k === "mark" ? `translate(${+g.dataset.cx + dx} ${+g.dataset.cy + dy})` : `translate(${dx} ${dy})`); };
      const up = () => { g.removeEventListener("pointermove", mv); g.removeEventListener("pointerup", up); g.removeEventListener("pointercancel", up);
        if (!moved) { gxFocus(k, i); return; }
        if (k === "callout") {
          const r = g.querySelector("rect").getBBox();
          gxSet(d => { const c = d.callouts[i]; c.x = Math.max(0, Math.min(1, (r.x + dx - map[0]) / (map[2] - map[0]))); c.y = Math.max(0, Math.min(1, (r.y + dy - map[1]) / (map[3] - map[1]))); });
        } else if (k === "mark" && box.length === 4) {
          const [lat, lon] = gxLL(+g.dataset.cx + dx, +g.dataset.cy + dy, map, box);
          gxSet(d => { const m = d.marks[i]; m.lat = lat; m.lon = lon; }, true);
        } else if (box.length === 4) {
          const c = g.querySelector("circle"), [lat, lon] = gxLL(+c.getAttribute("cx") + dx, +c.getAttribute("cy") + dy, map, box);
          gxSet(d => { const cc = d.callouts[i]; cc.lon = lon; cc.lat = lat; }, true);
        } };
      g.addEventListener("pointermove", mv); g.addEventListener("pointerup", up); g.addEventListener("pointercancel", up);
      return;
    }
    gxFocus(k, i);
  });
}
// Pictures: from the stories, a saved map, a graphic or this computer (credit asked), kept by their hash, placed in the
// middle (or where one is dropped) and back to the pointer. Drag to move, drag the lower right corner to size.
async function gxPicPut(r, at) {
  if (!r || !GX.d) return; if ((GX.d.pics || []).length >= 12) { toast("Twelve pictures at most"); return; }
  let k; try { k = (await post("/api/graphics/pic", { data: r.url, credit: r.credit || "" })).k; } catch (e) { toast(e.message); return; }
  const s = $("#gxstage svg.gfx"), vb = s ? s.viewBox.baseVal : { width: 900, height: 1200 }, w = 400, h = Math.min(1000, Math.round(w * vb.width / vb.height / (r.ar || 1.5)));
  const x = Math.round(Math.max(0, Math.min(1000 - w, (at ? at[0] : 500) - w / 2))), y = Math.round(Math.max(0, Math.min(1000 - h, (at ? at[1] : 500) - h / 2)));
  GX.tool = "select"; gxChrome(); gxSet(d => { d.pics = [...(d.pics || []), { k, x, y, w, h, credit: r.credit || "", fit: "cover" }]; });
}
async function gxPicAdd() { gxPicPut(await pickPicture({ title: "A picture for the graphic", lib: true })); }
async function gxPicEdit(i) {
  const g = $(`#gxstage [data-gk="pic"][data-i="${i}"] image`); if (!g) return; const data = await picEdit(g.getAttribute("href")); if (!data) return;
  try { const k = (await post("/api/graphics/pic", { data, credit: "" })).k; gxSet(d => { d.pics[i].k = k; }); } catch (e) { toast(e.message); } }
function gxPicMove(s, g, e, i) {
  e.preventDefault(); const a = gxBoxAt(s, e), vb = s.viewBox.baseVal, p0 = { ...GX.d.pics[i] }, im = g.querySelector("image"), r = im.getBoundingClientRect();
  const sizing = e.clientX > r.right - 22 && e.clientY > r.bottom - 22; let q = { ...p0 }, moved = false; try { g.setPointerCapture(e.pointerId); } catch (_) {}
  const mv = ev => { const b = gxBoxAt(s, ev), dx = b[0] - a[0], dy = b[1] - a[1]; if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
    if (sizing) { q.w = Math.round(Math.max(20, Math.min(1000 - p0.x, p0.w + dx))); q.h = Math.round(Math.max(20, Math.min(1000 - p0.y, ev.shiftKey ? q.w * p0.h / p0.w : p0.h + dy)));
      im.setAttribute("width", q.w * vb.width / 1000); im.setAttribute("height", q.h * vb.height / 1000); }
    else { q.x = Math.round(Math.max(0, Math.min(1000 - p0.w, p0.x + dx))); q.y = Math.round(Math.max(0, Math.min(1000 - p0.h, p0.y + dy))); g.setAttribute("transform", `translate(${(q.x - p0.x) * vb.width / 1000} ${(q.y - p0.y) * vb.height / 1000})`); } };
  const up = () => { g.removeEventListener("pointermove", mv); g.removeEventListener("pointerup", up); g.removeEventListener("pointercancel", up); if (moved) gxSet(d => { d.pics[i] = q; }); };
  g.addEventListener("pointermove", mv); g.addEventListener("pointerup", up); g.addEventListener("pointercancel", up); }
// Text boxes: the Text box tool drags one out and the caret is in it at once; a click on a box edits it again, a drag
// moves it. Places and widths in thousandths of the graphic; the box grows as tall as its words.
const GX_BOX_FONTS = { "": "Inter, 'Segoe UI', Roboto, Arial, sans-serif", head: "'Archivo Narrow', 'Roboto Condensed', 'Arial Narrow', sans-serif", serif: "Georgia, 'Liberation Serif', serif", mono: "'DejaVu Sans Mono', monospace" };
const gxBoxAt = (s, e) => { const p = s.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; const q = p.matrixTransform(s.getScreenCTM().inverse()), vb = s.viewBox.baseVal;
  return [Math.max(0, Math.min(1000, q.x / vb.width * 1000)), Math.max(0, Math.min(1000, q.y / vb.height * 1000))]; };
function gxBoxDraw(s, e) {
  e.preventDefault(); const a = gxBoxAt(s, e), vb = s.viewBox.baseVal, gh = document.createElementNS("http://www.w3.org/2000/svg", "rect"); let b = a;
  gh.setAttribute("class", "gxboxgh"); s.appendChild(gh); try { s.setPointerCapture(e.pointerId); } catch (_) {}
  const put = () => { gh.setAttribute("x", Math.min(a[0], b[0]) * vb.width / 1000); gh.setAttribute("y", Math.min(a[1], b[1]) * vb.height / 1000);
    gh.setAttribute("width", Math.abs(b[0] - a[0]) * vb.width / 1000); gh.setAttribute("height", Math.abs(b[1] - a[1]) * vb.height / 1000); };
  const mv = ev => { b = gxBoxAt(s, ev); put(); };
  const up = () => { s.removeEventListener("pointermove", mv); s.removeEventListener("pointerup", up); s.removeEventListener("pointercancel", up); gh.remove();
    let w = Math.abs(b[0] - a[0]), h = Math.abs(b[1] - a[1]); if (w < 30) { w = 360; h = 0; } w = Math.max(40, w);
    const x = Math.min(Math.min(a[0], b[0]), 1000 - w), y = Math.min(a[1], b[1]);
    if (!GX.lock) { GX.tool = "select"; gxChrome(); }
    gxBoxEdit(s, { x, y, w, h: Math.max(20, h), t: "", fs: 22, ff: "", b: false, it: false, al: "", c: "", f: "" }, -1); };
  s.addEventListener("pointermove", mv); s.addEventListener("pointerup", up); s.addEventListener("pointercancel", up); }
function gxBoxMove(s, g, e, i) {
  e.preventDefault(); const a = gxBoxAt(s, e), vb = s.viewBox.baseVal; let d = [0, 0], moved = false; try { g.setPointerCapture(e.pointerId); } catch (_) {}
  const mv = ev => { const b = gxBoxAt(s, ev); d = [b[0] - a[0], b[1] - a[1]]; if (Math.abs(d[0]) + Math.abs(d[1]) > 3) moved = true; g.setAttribute("transform", `translate(${d[0] * vb.width / 1000} ${d[1] * vb.height / 1000})`); };
  const up = () => { g.removeEventListener("pointermove", mv); g.removeEventListener("pointerup", up); g.removeEventListener("pointercancel", up);
    if (!moved) return gxBoxEdit(s, { ...GX.d.boxes[i] }, i);
    gxSet(D => { const x = D.boxes[i]; x.x = Math.round(Math.max(0, Math.min(1000 - x.w, x.x + d[0]))); x.y = Math.round(Math.max(0, Math.min(990, x.y + d[1]))); }); };
  g.addEventListener("pointermove", mv); g.addEventListener("pointerup", up); g.addEventListener("pointercancel", up); }
function gxBoxEdit(s, bx, i) {
  if (!s || !bx) return; document.querySelectorAll(".gxboxed, .gxboxbar").forEach(x => x.remove());
  const st = $("#gxstage"), sr = st.getBoundingClientRect(), r = s.getBoundingClientRect(), vb = s.viewBox.baseVal, k = r.width / vb.width;
  const L = r.left - sr.left + st.scrollLeft + bx.x * r.width / 1000, T = r.top - sr.top + st.scrollTop + bx.y * r.height / 1000;
  const g = s.querySelector(`[data-gk="box"][data-i="${i}"]`); if (g) g.style.visibility = "hidden";
  const ta = document.createElement("textarea"), bar = document.createElement("div"); ta.className = "gxboxed"; ta.value = bx.t || ""; ta.setAttribute("aria-label", "Text box");
  bar.className = "gxboxbar"; bar.setAttribute("role", "toolbar"); bar.setAttribute("aria-label", "Text box");
  const fit = () => { ta.style.height = "auto"; ta.style.height = Math.max(ta.scrollHeight, bx.h * r.height / 1000) + "px"; };
  const look = () => { Object.assign(ta.style, { left: L + "px", top: T + "px", width: bx.w * r.width / 1000 + "px", fontSize: bx.fs * k + "px", lineHeight: 1.25, fontFamily: GX_BOX_FONTS[bx.ff] || GX_BOX_FONTS[""],
      fontWeight: bx.b ? 700 : 400, fontStyle: bx.it ? "italic" : "normal", textAlign: bx.al || "left", color: bx.c || "", background: bx.f || "" });
    bar.innerHTML = `<select data-bx="ff" aria-label="Font">${[["", "Sans"], ["head", "Narrow"], ["serif", "Serif"], ["mono", "Mono"]].map(([v, t]) => `<option value="${v}"${bx.ff === v ? " selected" : ""}>${t}</option>`).join("")}</select>`
      + `<button type="button" data-bx="fs-" aria-label="Smaller type"${bx.fs <= 14 ? " disabled" : ""}>A−</button><b>${bx.fs}</b><button type="button" data-bx="fs+" aria-label="Larger type">A+</button>`
      + `<button type="button" data-bx="b" aria-pressed="${bx.b}" aria-label="Bold"><b>B</b></button><button type="button" data-bx="it" aria-pressed="${bx.it}" aria-label="Italic"><i>I</i></button>`
      + [["", "Left"], ["center", "Centre"], ["right", "Right"]].map(([v, t]) => `<button type="button" data-bx="al" data-v="${v}" aria-pressed="${(bx.al || "") === v}">${t}</button>`).join("")
      + `<label>Colour<input type="color" data-bx="c" value="${bx.c || "#16191D"}"></label><label>Fill<input type="color" data-bx="f" value="${bx.f || "#FFFFFF"}"></label>${bx.f ? `<button type="button" data-bx="nof">No fill</button>` : ""}`
      + `${i >= 0 ? `<button type="button" data-bx="del">Delete</button>` : ""}<button type="button" class="primary" data-bx="done">Done</button>`;
    bar.style.left = L + "px"; bar.style.top = Math.max(0, T - 40) + "px"; fit(); };
  st.append(ta, bar); look(); ta.focus();
  let gone = false;
  const done = drop => { if (gone) return; gone = true; bx.t = ta.value.replace(/\s+$/, ""); bx.h = Math.round(Math.min(1000, ta.offsetHeight / r.height * 1000)); ta.remove(); bar.remove(); if (g) g.style.visibility = "";
    document.removeEventListener("pointerdown", off, true);
    if (i < 0 && (drop || !bx.t)) return;
    gxSet(D => { D.boxes = D.boxes || []; if (i < 0) D.boxes.push(bx); else if (drop || !bx.t) D.boxes.splice(i, 1); else D.boxes[i] = bx; }); };
  const off = ev => { if (!ta.contains(ev.target) && !bar.contains(ev.target)) done(); };
  setTimeout(() => document.addEventListener("pointerdown", off, true), 0);
  ta.addEventListener("input", fit); ta.addEventListener("keydown", ev => { ev.stopPropagation(); if (ev.key === "Escape") done(); });
  bar.addEventListener("click", ev => { const t = ev.target.closest("button[data-bx]"); if (!t) return; const q = t.dataset.bx;
    if (q === "done") return done(); if (q === "del") return done(true);
    if (q === "fs-") bx.fs = Math.max(14, bx.fs - 2); else if (q === "fs+") bx.fs = Math.min(96, bx.fs + 2); else if (q === "b" || q === "it") bx[q] = !bx[q]; else if (q === "al") bx.al = t.dataset.v; else if (q === "nof") bx.f = "";
    look(); ta.focus(); });
  bar.addEventListener("input", ev => { const t = ev.target; if (!t.dataset.bx) return; bx[t.dataset.bx] = t.value; look(); });
  bar.addEventListener("change", ev => { const t = ev.target; if (t.dataset.bx) ta.focus(); }); }
// A point on the drawn map as latitude and longitude (the drawing is as wide as the area, scaled by the latitude's cosine).
const gxLL = (x, y, map, box) => { const kx = Math.cos((box[1] + box[3]) / 2 * Math.PI / 180), sx = (map[2] - map[0]) / ((box[2] - box[0]) * kx);
  return [+(box[3] - (y - map[1]) / sx).toFixed(4), +(box[0] + (x - map[0]) / (kx * sx)).toFixed(4)]; };
// One marker and the tool goes back to Select with nothing open; a locked Marker tool (double-click it) or Shift keeps
// placing, its card open as before.
function gxPlaceMark(lat, lon, shift, at) {
  const m = GX.mk || (GX.mk = gxMkNew());
  if (m.kind === "flag" && !(typeof FLAGS !== "undefined" && FLAGS[m.value])) { toast("Pick a country first"); return; }
  if (m.kind === "art" && !m.svg) { toast("Pick a symbol or icon first"); return; }
  if (GX.d.marks.length >= 40) { toast("Forty markers at most"); GX.add = false; gxPanel(); return; }
  const keep = GX.lock || shift;
  if (keep) { GX.add = GX.tool === "marker"; GX.open = GX.d.marks.length; GX.navSel = "m:" + GX.d.marks.length; }
  else { GX.add = false; GX.tool = "select"; GX.open = -1; GX.navSel = ""; }
  gxSet(d => { d.marks.push({ lat, lon, kind: m.kind, value: m.value, size: m.size, color: m.color, label: m.label, ...(m.kind === "art" ? { svg: m.svg, name: m.name } : {}) }); }, true);
  if (!keep && at) stFlash(at[0], at[1]);
}
// A tap on the graphic's map: Move and zoom, Layers, or Edit in map editor (the whole map studio on a map made for
// the graphic; Return to infographic brings the drawing back, drawn by Piquet in the graphic's style).
function gxMapMenu(x, y, opener) {
  document.querySelectorAll(".gxmenu").forEach(m => m.remove());
  opener = opener || document.activeElement;
  const m = document.createElement("div"); m.className = "gxmenu"; m.setAttribute("role", "menu"); m.setAttribute("aria-label", "Map");
  m.innerHTML = `<button type="button" role="menuitem" data-gxmm="move">Move and zoom</button><button type="button" role="menuitem" data-gxmm="layers">Layers</button>`
    + `<button type="button" role="menuitem" data-gxmm="edit">${GX.d.map && GX.d.map.drawing ? "Edit in map editor" : "Edit in map editor"}</button>`;
  document.body.appendChild(m);
  const w = m.offsetWidth, h = m.offsetHeight;
  Object.assign(m.style, { left: Math.max(8, Math.min(innerWidth - w - 8, x + 8)) + "px", top: Math.max(8, Math.min(innerHeight - h - 8, y + 8)) + "px" });
  const off = ev => { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener("pointerdown", off, true); } };
  setTimeout(() => document.addEventListener("pointerdown", off, true), 0);
  // A menu by keyboard: focus starts on its first item, Up, Down, Home and End move along, Escape closes it and
  // gives focus back to what opened it, Tab closes it.
  const items = [...m.querySelectorAll("[role=menuitem]")]; items.forEach((b, j) => { b.tabIndex = j ? -1 : 0; }); items[0].focus();
  const close = back => { m.remove(); document.removeEventListener("pointerdown", off, true); if (back && opener && opener.isConnected) opener.focus(); };
  m.addEventListener("keydown", ev => { const j = items.indexOf(document.activeElement);
    const to = ev.key === "ArrowDown" ? (j + 1) % items.length : ev.key === "ArrowUp" ? (j - 1 + items.length) % items.length : ev.key === "Home" ? 0 : ev.key === "End" ? items.length - 1 : -1;
    if (to >= 0) { ev.preventDefault(); items[to].focus(); return; }
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); close(true); return; }
    if (ev.key === "Tab") close(false); });
  m.addEventListener("click", ev => { const b = ev.target.closest("[data-gxmm]"); if (!b) return; m.remove(); document.removeEventListener("pointerdown", off, true);
    if (b.dataset.gxmm === "edit") { gxEditMap(); return; }
    gxFocus("map"); const sec = document.querySelector(`#gxpanel [data-gxsec="${b.dataset.gxmm}"]`); if (sec) sec.scrollIntoView({ block: "start" }); });
}
document.addEventListener("click", async e => { if (!e.target.closest("#gxdone")) return;
  clearTimeout(GX.save); try { await gxSaveNow(); } catch (_) {}
  try { parent.postMessage({ t: "gfxdone", id: GX.d && GX.d.id }, location.origin); } catch (_) {} });
async function gxEditMap() {
  clearTimeout(GX.save); try { await gxSaveNow(); } catch (_) {}
  let r; try { r = await post("/api/graphics/mapedit", { id: GX.d.id }); } catch (e) { toast(e.message); return; }
  GX.d.map.drawing = r.map;
  location.hash = `#maps=${r.map}&gfx=${r.graphic}`;
}
function gxFocus(k, i) {
  if (k === "box") return gxBoxEdit($("#gxstage svg.gfx"), { ...GX.d.boxes[i] }, i);
  if (k === "pic") return gxPicEdit(i);
  const tab = { title: "words", deck: "words", sources: "words", map: "map", locator: "map", legend: "map", callout: "callouts", pin: "callouts", mark: "marks", item: "figures", stats: "figures" }[k];
  if (!tab) return;
  GX.tab = tab; if (k === "callout" || k === "pin" || k === "item" || k === "mark") GX.open = i;
  GX.navSel = k === "callout" || k === "pin" ? "c:" + i : k === "mark" ? "m:" + i : GX.navSel;
  gxTabs(); gxPanel();
  const f = { title: "#gxt", deck: "#gxdeck", sources: "#gxnote" }[k]; if (f) { const el = $(f); if (el) el.focus(); }
  const card = document.querySelector(`#gxpanel [data-ci="${i}"]`); if (card) card.scrollIntoView({ block: "nearest" });
}

// ---------------- the panels
const gxIn = (id, label, val, attrs = "") => `<label class="gxf"><span>${esc(label)}</span><input id="${id}" value="${esc(val ?? "")}" ${attrs}></label>`;
function gxPanel() {
  const P = $("#gxpanel"); if (!P) return;
  const stg = $("#gxstage"); if (stg) stg.classList.toggle("adding", !!GX.add);
  gxChrome();
  const qa = $("#gxqa"); if (qa) { const id = GX.navSel && gxObj(GX.navSel) ? GX.navSel : "", x = id && gxObj(id);
    qa.innerHTML = id ? `<h4>Quick actions</h4><div class="msqa">${[["front", "Bring to front"], ["back", "Send to back"], ["lock", x.lock ? "Unlock" : "Lock"], ["del", "Delete"]].map(([k, l]) => `<button type="button" class="small${k === "del" ? " danger" : ""}" data-gxqa="${k}">${l}</button>`).join("")}</div>` : ""; }
  const d = GX.d;
  if (GX.tab === "words") {
    P.innerHTML = `<label class="gxf"><span>Headline</span><textarea id="gxt" rows="2" maxlength="120">${esc(d.title)}</textarea></label>
      <label class="gxf"><span>Deck</span><textarea id="gxdeck" rows="4" maxlength="320">${esc(d.deck)}</textarea></label>
      <label class="gxf"><span>Note after the sources</span><textarea id="gxnote" rows="2" maxlength="300">${esc(d.note)}</textarea></label>`;
    $("#gxt").oninput = e => gxSet(d => { d.title = e.target.value; });
    $("#gxdeck").oninput = e => gxSet(d => { d.deck = e.target.value; });
    $("#gxnote").oninput = e => gxSet(d => { d.note = e.target.value; });
  } else if (GX.tab === "map") gxMapPanel(P);
  else if (GX.tab === "marks") gxMarksPanel(P);
  else if (GX.tab === "style") gxStylePanel(P);
  else if (GX.tab === "callouts") gxCallPanel(P);
  else if (GX.tab === "sources") gxSrcPanel(P);
  else if (GX.tab === "objects") onPanel($("#gxlayers") || P, "graphic", GX_NAV);
  else gxFigPanel(P);
}
function gxMapPanel(P) {
  const m = GX.d.map, chk = (id, label, on) => `<label class="gxchk"><input type="checkbox" id="${id}"${on ? " checked" : ""}><span>${esc(label)}</span></label>`;
  const corner = (id, val) => `<select id="${id}">${[["tl", "Top left"], ["tr", "Top right"], ["bl", "Bottom left"], ["br", "Bottom right"]].map(([k, v]) => `<option value="${k}"${val === k ? " selected" : ""}>${v}</option>`).join("")}</select>`;
  P.innerHTML = `${chk("gxmon", "Show the map", m.on)}
    <div class="gxgrp" data-gxsec="draw"><b>Drawing</b><div class="row small"><button type="button" class="small primary" data-gxedmap>Edit in map editor</button>${m.drawing ? `<button type="button" class="small ghost" data-gxunmap>Take the drawing off</button>` : ""}</div></div>
    <div class="gxgrp" data-gxsec="move"><b>Area</b><div class="row small"><select id="gxmth"><option value="">A theater's area…</option>${(GX.th || []).map(t => `<option value="${esc(t.id)}"${m.theater === t.id ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select></div>
      <div class="gxpad" role="group" aria-label="Move and zoom the map"><button type="button" data-mv="n" aria-label="North">▲</button><button type="button" data-mv="w" aria-label="West">◀</button>
        <button type="button" data-mv="in" aria-label="Zoom in">＋</button><button type="button" data-mv="out" aria-label="Zoom out">－</button><button type="button" data-mv="e" aria-label="East">▶</button><button type="button" data-mv="s" aria-label="South">▼</button>
        <button type="button" data-mv="fit" class="small">Fit the callouts</button></div></div>
    <div class="gxgrp" data-gxsec="layers"><b>Layers</b><label class="gxf"><span>Marks <span class="muted" id="gxmkv">${m.marks}%</span></span><input type="range" min="40" max="100" step="5" id="gxmk" value="${m.marks}" aria-label="How visible the shading and ground are"></label>
      ${chk("gxtowns", "Towns", m.towns)}${chk("gxfront", "Front lines (ISW), where they reach", m.front)}${chk("gxscale", "Scale bar", m.scale)}
      ${chk("gxloc", "Locator globe", GX.d.locator.on)}<label class="gxf"><span>Globe corner</span>${corner("gxlocc", GX.d.locator.corner)}</label>
      <label class="gxf"><span>Key corner</span>${corner("gxlegc", GX.d.legend.corner)}</label></div>
    <div class="gxgrp"><b>Shaded countries</b><datalist id="gxcountries">${(typeof CNT !== "undefined" && CNT.list ? CNT.list.all : []).map(c => `<option value="${esc(c)}">`).join("")}</datalist>
      ${m.shade.map((s, i) => `<div class="gxrow" data-si="${i}"><input value="${esc(s.country)}" list="gxcountries" data-sf="country" aria-label="Country"><input value="${esc(s.label)}" placeholder="Key label" data-sf="label" aria-label="Key label">
        <input type="color" value="${esc(s.color)}" data-sf="color" aria-label="Colour"><button type="button" class="ghost small" data-sdel="${i}" aria-label="Remove">✕</button></div>`).join("")}
      <button type="button" class="small" id="gxshadd"${m.shade.length >= 8 ? " disabled" : ""}>Add a country</button></div>`;
  const on = (id, fn) => { const el = P.querySelector("#" + id); if (el) el.onchange = e => gxSet(d => fn(d, e.target.checked, e.target.value)); };
  const ed = P.querySelector("[data-gxedmap]"); if (ed) ed.onclick = gxEditMap;
  const un = P.querySelector("[data-gxunmap]"); if (un) un.onclick = () => { if (confirm("Take the map editor's drawing off this graphic? The map itself stays in Maps.")) gxSet(d => { d.map.drawing = ""; }, true); };
  on("gxmon", (d, c) => { d.map.on = c; }); on("gxtowns", (d, c) => { d.map.towns = c; }); on("gxfront", (d, c) => { d.map.front = c; }); on("gxscale", (d, c) => { d.map.scale = c; });
  P.querySelector("#gxmk").oninput = e => { P.querySelector("#gxmkv").textContent = e.target.value + "%"; gxSet(d => { d.map.marks = +e.target.value; }); };
  on("gxloc", (d, c) => { d.locator.on = c; }); on("gxlocc", (d, _, v) => { d.locator.corner = v; }); on("gxlegc", (d, _, v) => { d.legend.corner = v; });
  P.querySelector("#gxmth").onchange = async e => { const id = e.target.value; if (!id) return;
    try { const r = await api(`/api/graphics/figures?theater=${encodeURIComponent(id)}`); gxSet(d => { d.map.box = r.box; d.map.theater = id; d.callouts.forEach(c => { c.x = null; c.y = null; }); }); }
    catch (er) { toast(er.message); } };
  P.querySelectorAll("[data-mv]").forEach(b => b.onclick = () => gxSet(d => gxMove(d, b.dataset.mv)));
  P.querySelectorAll("[data-si] [data-sf]").forEach(inp => inp.onchange = () => { const i = +inp.closest("[data-si]").dataset.si; gxSet(d => { d.map.shade[i][inp.dataset.sf] = inp.value; }); });
  P.querySelectorAll("[data-sdel]").forEach(b => b.onclick = () => gxSet(d => { d.map.shade.splice(+b.dataset.sdel, 1); }, true));
  P.querySelector("#gxshadd").onclick = () => gxSet(d => { d.map.shade.push({ country: "", label: "", color: "#E8B68C" }); }, true);
  if (typeof CNT !== "undefined" && !CNT.list) api("/api/counts/countries").then(r => { CNT.list = r; if (GX.tab === "map") gxPanel(); }).catch(() => {});
}
// Move, zoom, or fit the map's area around the callouts.
function gxMove(d, how) {
  let [w, s, e, n_] = d.map.box; const cw = e - w, ch = n_ - s, cx = (w + e) / 2, cy = (s + n_) / 2;
  if (how === "fit" && d.callouts.length) {
    const la = d.callouts.map(c => c.lat), lo = d.callouts.map(c => c.lon), pad = .35;
    const a = Math.min(...lo), b = Math.max(...lo), c = Math.min(...la), f = Math.max(...la), pw = Math.max(1, (b - a) * pad), ph = Math.max(.8, (f - c) * pad);
    d.map.box = [a - pw, c - ph, b + pw, f + ph]; d.callouts.forEach(x => { x.x = null; x.y = null; }); return;
  }
  const k = how === "in" ? .8 : how === "out" ? 1.25 : 1, step = .2;
  const nw = cw * k, nh = ch * k, mx = how === "e" ? cw * step : how === "w" ? -cw * step : 0, my = how === "n" ? ch * step : how === "s" ? -ch * step : 0;
  d.map.box = [cx + mx - nw / 2, cy + my - nh / 2, cx + mx + nw / 2, cy + my + nh / 2].map(v => +v.toFixed(4));
}
function gxCallPanel(P) {
  const cs = GX.d.callouts;
  P.innerHTML = `<div class="row small gxbar"><button type="button" class="small primary" id="gxcadd"${cs.length >= 8 ? " disabled" : ""}>Add a callout</button>
      <button type="button" class="small" id="gxcinc"${GX.d.map.theater && cs.length < 8 ? "" : " disabled"}>From recent incidents…</button></div>
    ${cs.length ? cs.map((c, i) => `<details class="gxcard2" data-ci="${i}"${GX.open === i ? " open" : ""}><summary><span class="gxsw s-${esc(c.style)}"></span><b>${esc(c.title || c.place || "Callout " + (i + 1))}</b> <span class="muted small">${esc((c.text || "").slice(0, 60))}</span></summary>
      ${gxIn(`gxct${i}`, "Bold start", c.title, `data-cf="title" maxlength="60"`)}
      <label class="gxf"><span>Text</span><textarea rows="3" data-cf="text" maxlength="260">${esc(c.text)}</textarea></label>
      <label class="gxf"><span>Place</span><span class="row small"><input data-cplace value="${esc(c.place)}" placeholder="Search a town or place"><button type="button" class="small" data-cfind>Find</button></span></label>
      <div class="gxplaces" data-cres></div>
      <div class="gxf"><span>Colour</span><span class="row small">${GX_STYLES.map(([k, v]) => `<button type="button" class="small gxstyle s-${k}${c.style === k && !c.color ? " on" : ""}" data-cstyle="${k}">${v}</button>`).join("")}
        <input type="color" class="gxcolor" value="${esc(c.color || "#F2A33A")}" data-ccolor aria-label="Own colour"><button type="button" class="small ghost" data-ccolorx${c.color ? "" : " disabled"}>Default</button></span></div>
      ${gxRng("Box width", c.w == null ? "Auto" : Math.round(c.w * 100) + "%", `data-cw min="14" max="60" step="1" value="${Math.round((c.w || .27) * 100)}"`)}
      ${gxRng("Text size", c.fs == null ? "Auto" : c.fs, `data-cfs min="10" max="28" step="1" value="${c.fs || 15}"`)}
      ${gxIn(`gxcp${i}`, "Source", (gxCiteList(c)[0] || {}).publisher, `data-cc="publisher" maxlength="80"`)}${gxIn(`gxcu${i}`, "Source address", (gxCiteList(c)[0] || {}).url, `data-cc="url" placeholder="https://…"`)}
      ${gxTieHtml(gxCiteList(c), 3)}
      <div class="row small"><button type="button" class="small ghost" data-cup${i ? "" : " disabled"}>Up</button><button type="button" class="small ghost" data-cdown${i < cs.length - 1 ? "" : " disabled"}>Down</button>
        <button type="button" class="small ghost" data-creset${c.x == null && c.w == null && !c.color && c.fs == null ? " disabled" : ""}>Reset layout</button><span class="spacer"></span><button type="button" class="small danger" data-cdel>Remove</button></div>${provLine(c.prov)}</details>`).join("")
      : `<p class="small muted">None yet.</p>`}`;
  P.querySelector("#gxcadd").onclick = () => { const [w, s, e, n_] = GX.d.map.box; GX.open = cs.length;
    gxSet(d => { d.callouts.push({ lat: +((s + n_) / 2).toFixed(4), lon: +((w + e) / 2).toFixed(4), title: "", text: "", place: "", style: "accent", cite: {} }); }, true); };
  P.querySelector("#gxcinc").onclick = gxIncPick;
  P.querySelectorAll("[data-ci]").forEach(card => {
    const i = +card.dataset.ci;
    card.addEventListener("toggle", () => { if (card.open) GX.open = i; });
    card.querySelectorAll("[data-cf]").forEach(inp => inp.oninput = () => gxSet(d => { d.callouts[i][inp.dataset.cf] = inp.value; }));
    card.querySelectorAll("[data-cc]").forEach(inp => inp.oninput = () => gxSet(d => { const c = d.callouts[i], cs = gxCiteList(c).slice(); cs[0] = { ...(cs[0] || {}), [inp.dataset.cc]: inp.value }; c.cites = cs; c.cite = cs[0]; }));
    gxTieWire(card, 3, () => gxCiteList(GX.d.callouts[i]), cs => gxSet(d => { d.callouts[i].cites = cs; d.callouts[i].cite = cs[0] || {}; }, true));
    card.querySelectorAll("[data-cstyle]").forEach(b => b.onclick = () => gxSet(d => { d.callouts[i].style = b.dataset.cstyle; }, true));
    const q = card.querySelector("[data-cplace]"), res = card.querySelector("[data-cres]");
    const find = async () => { res.innerHTML = loaderHtml(); let r; try { r = await api(`/api/places?q=${encodeURIComponent(q.value)}`); } catch (er) { res.innerHTML = `<p class="small err">${esc(er.message)}</p>`; return; }
      res.innerHTML = (r.places || []).slice(0, 6).map((p, j) => `<button type="button" class="small ghost" data-pj="${j}">${esc(p.name)}${p.kind ? ` <span class="muted">${esc(p.kind)}</span>` : ""}</button>`).join("") || `<p class="small muted">Nothing found.</p>`;
      res.querySelectorAll("[data-pj]").forEach(b => b.onclick = () => { const p = r.places[+b.dataset.pj];
        gxSet(d => { const c = d.callouts[i]; c.lat = +p.lat; c.lon = +p.lon; c.place = p.name; if (!c.title) c.title = p.name; c.x = null; c.y = null; }, true); }); };
    card.querySelector("[data-cfind]").onclick = find; q.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); find(); } };
    const sw = (a, b) => gxSet(d => { const t = d.callouts[a]; d.callouts[a] = d.callouts[b]; d.callouts[b] = t; GX.open = b; }, true);
    card.querySelector("[data-cup]").onclick = () => sw(i, i - 1); card.querySelector("[data-cdown]").onclick = () => sw(i, i + 1);
    card.querySelector("[data-creset]").onclick = () => gxSet(d => { Object.assign(d.callouts[i], { x: null, y: null, w: null, color: "", fs: null }); }, true);
    card.querySelector("[data-ccolor]").oninput = e => gxSet(d => { d.callouts[i].color = e.target.value; });
    card.querySelector("[data-ccolor]").onchange = () => gxPanel();
    card.querySelector("[data-ccolorx]").onclick = () => gxSet(d => { d.callouts[i].color = ""; }, true);
    card.querySelector("[data-cw]").oninput = e => gxSet(d => { d.callouts[i].w = +e.target.value / 100; });
    card.querySelector("[data-cfs]").oninput = e => gxSet(d => { d.callouts[i].fs = +e.target.value; });
    card.querySelectorAll("[data-cw],[data-cfs]").forEach(r => r.onchange = () => gxPanel());
    card.querySelector("[data-cdel]").onclick = () => gxSet(d => { d.callouts.splice(i, 1); GX.open = -1; }, true);
  });
}
async function gxIncPick() {
  let r; try { r = await api(`/api/graphics/figures?theater=${encodeURIComponent(GX.d.map.theater)}`); } catch (e) { toast(e.message); return; }
  const dlg = gxDlg("Add a callout from an incident", (r.incidents || []).length ? `<div class="list">${r.incidents.map((x, j) => `<button type="button" class="li gxpick" data-ij="${j}"><span class="lt">${esc(x.headline)}</span>
      <span class="lm">${esc([x.place, x.kind, x.cite.publisher, x.cite.date].filter(Boolean).join(" · "))}</span></button>`).join("")}</div>` : `<p class="small muted">No placed incidents in the last two weeks.</p>`);
  dlg.querySelectorAll("[data-ij]").forEach(b => b.onclick = () => { const x = r.incidents[+b.dataset.ij]; dlg.close(); GX.open = GX.d.callouts.length;
    gxSet(d => { d.callouts.push({ lat: x.lat, lon: x.lon, place: x.place, title: new Date(x.ts * 1000).toLocaleDateString([], { month: "short", day: "numeric" }), text: x.headline, style: "accent", cite: x.cite }); }, true); });
}
function gxFigPanel(P) {
  const st = GX.d.stats, kinds = GX.list ? GX.list.stats : { bubbles: "Bubbles", bars: "Bars", numbers: "Big numbers" };
  const kmax = ((GX.list || {}).kind_max || {})[st.kind] || 6, full = st.items.length >= kmax;
  // In three steps, as a chart tool does it: the figures in, the kind of chart as a picture of each, then each figure.
  P.innerHTML = `<ol class="gxsteps"><li><b>Data</b><div class="row small gxbar"><button type="button" class="small primary" id="gxfadd"${full ? " disabled" : ""}>Add a figure</button><button type="button" class="small" id="gxfpick"${full ? " disabled" : ""}>From Piquet…</button><button type="button" class="small" id="gxfpaste"${full ? " disabled" : ""}>Paste a table…</button></div></li>
    <li><b>Chart</b><div class="gxkinds" role="group" aria-label="Show them as">${Object.entries(kinds).map(([k, v]) => `<button type="button" data-fkind="${k}" class="${st.kind === k ? "on" : ""}" aria-pressed="${st.kind === k}">${GX_KIND_PIC[k] ? `<svg viewBox="0 0 48 32" aria-hidden="true">${GX_KIND_PIC[k]}</svg>` : ""}<span>${esc(v)}</span></button>`).join("")}</div></li>
    <li><b>Figures</b> <span class="small muted">${n(st.items.length)} of ${n(kmax)}</span>
    ${gxIn("gxft", "Panel title", st.title, `maxlength="40"`)}<label class="gxf"><span>Panel note</span><textarea id="gxfn" rows="2" maxlength="200">${esc(st.note)}</textarea></label></li></ol>
    ${st.items.map((it, i) => `<details class="gxcard2" data-ci="${i}"${GX.open === i ? " open" : ""}><summary><b>${esc(it.text || n(it.value))}</b> ${esc(it.label)} <span class="muted small">${esc(it.sub)}</span>${(it.cites || []).length ? ` <span class="muted small">· ${esc(it.cites[0].publisher)}</span>` : ""}</summary>
      <div class="gxrow2">${gxIn(`gxfv${i}`, "Value", it.value, `type="number" min="0" step="any" data-ff="value"`)}${gxIn(`gxfx${i}`, "Shown as (optional)", it.text, `data-ff="text" maxlength="20" placeholder="${esc(n(it.value))}"`)}</div>
      <div class="gxrow2">${gxIn(`gxfl${i}`, "Label", it.label, `data-ff="label" maxlength="40"`)}${gxIn(`gxfs${i}`, "Under it", it.sub, `data-ff="sub" maxlength="40"`)}</div>
      ${st.kind === "bubbles" || st.kind === "change" ? `<div class="gxrow2">${gxIn(`gxfiv${i}`, st.kind === "change" ? "Before" : "Part of it (inner bubble)", it.inner ? it.inner.value : "", `type="number" min="0" step="any" data-fi="value"`)}${gxIn(`gxfil${i}`, st.kind === "change" ? "When (e.g. 2021)" : "Its label", it.inner ? it.inner.label : "", `data-fi="label" maxlength="30"`)}</div>` : ""}
      <div class="gxf"><span>${st.kind === "bars" || st.kind === "change" ? "Bar colour" : st.kind === "numbers" ? "Number colour" : "Bubble colour"}</span><span class="row small"><input type="color" class="gxcolor" value="${esc(it.color || (st.kind === "numbers" ? "#D7263D" : "#F2A33A"))}" data-fcolor aria-label="Colour"><button type="button" class="small ghost" data-fcolorx${it.color ? "" : " disabled"}>Default</button></span></div>
      ${gxIn(`gxfp${i}`, "Source", (it.cites[0] || {}).publisher, `data-fc="publisher" maxlength="80"`)}${gxIn(`gxfu${i}`, "Source address", (it.cites[0] || {}).url, `data-fc="url" placeholder="https://…"`)}
      ${gxTieHtml(it.cites || [], 6)}
      ${(it.cites || []).length > 1 ? `<p class="small muted">${n(it.cites.length - 1)} more source${it.cites.length > 2 ? "s" : ""}: ${it.cites.slice(1).map(c => esc(c.publisher)).join(", ")}</p>` : ""}
      <div class="row small"><button type="button" class="small ghost" data-fup${i ? "" : " disabled"}>Up</button><button type="button" class="small ghost" data-fdown${i < st.items.length - 1 ? "" : " disabled"}>Down</button><span class="spacer"></span><button type="button" class="small danger" data-fdel>Remove</button></div></details>`).join("")}`;
  P.querySelectorAll("[data-fkind]").forEach(b => b.onclick = () => gxSet(d => { d.stats.kind = b.dataset.fkind; }, true));
  P.querySelector("#gxft").oninput = e => gxSet(d => { d.stats.title = e.target.value; });
  P.querySelector("#gxfn").oninput = e => gxSet(d => { d.stats.note = e.target.value; });
  P.querySelector("#gxfadd").onclick = () => { GX.open = st.items.length; gxSet(d => { d.stats.items.push({ label: "", value: 0, sub: "", cites: [] }); }, true); };
  P.querySelector("#gxfpick").onclick = gxFigPick;
  P.querySelector("#gxfpaste").onclick = () => gxFigPaste(kmax - st.items.length);
  P.querySelectorAll("[data-ci]").forEach(card => {
    const i = +card.dataset.ci;
    card.addEventListener("toggle", () => { if (card.open) GX.open = i; });
    card.querySelectorAll("[data-ff]").forEach(inp => inp.oninput = () => gxSet(d => { const it = d.stats.items[i]; it[inp.dataset.ff] = inp.dataset.ff === "value" ? (+inp.value || 0) : inp.value; }));
    card.querySelectorAll("[data-fi]").forEach(inp => inp.oninput = () => gxSet(d => { const it = d.stats.items[i]; const cur = it.inner || { value: null, label: "" };
      cur[inp.dataset.fi] = inp.dataset.fi === "value" ? (inp.value === "" ? null : +inp.value) : inp.value; if (inp.dataset.fi === "value") cur.text = ""; it.inner = cur.value == null ? null : cur; }));
    gxTieWire(card, 6, () => GX.d.stats.items[i].cites || [], cs => gxSet(d => { d.stats.items[i].cites = cs; }, true));
    card.querySelectorAll("[data-fc]").forEach(inp => inp.oninput = () => gxSet(d => { const it = d.stats.items[i]; it.cites = it.cites && it.cites.length ? it.cites : [{}]; it.cites[0] = { ...it.cites[0], [inp.dataset.fc]: inp.value }; }));
    const sw = (a, b) => gxSet(d => { const t = d.stats.items[a]; d.stats.items[a] = d.stats.items[b]; d.stats.items[b] = t; GX.open = b; }, true);
    card.querySelector("[data-fup]").onclick = () => sw(i, i - 1); card.querySelector("[data-fdown]").onclick = () => sw(i, i + 1);
    card.querySelector("[data-fcolor]").oninput = e => gxSet(d => { d.stats.items[i].color = e.target.value; });
    card.querySelector("[data-fcolor]").onchange = () => gxPanel();
    card.querySelector("[data-fcolorx]").onclick = () => gxSet(d => { d.stats.items[i].color = ""; }, true);
    card.querySelector("[data-fdel]").onclick = () => gxSet(d => { d.stats.items.splice(i, 1); GX.open = -1; }, true);
  });
}
// A small picture of each kind of figure panel, for its tile.
const GX_KIND_PIC = {
  bubbles: '<circle cx="14" cy="18" r="10" fill="currentColor" opacity=".35"/><circle cx="14" cy="21" r="6" fill="currentColor"/><circle cx="36" cy="20" r="7" fill="currentColor" opacity=".35"/><circle cx="36" cy="22" r="4" fill="currentColor"/>',
  bars: '<rect x="4" y="5" width="34" height="5" fill="currentColor"/><rect x="4" y="13.5" width="24" height="5" fill="currentColor" opacity=".7"/><rect x="4" y="22" width="14" height="5" fill="currentColor" opacity=".45"/>',
  numbers: '<text x="4" y="22" font-size="17" font-weight="800" fill="currentColor">12</text><text x="27" y="22" font-size="17" font-weight="800" fill="currentColor" opacity=".55">4</text><rect x="4" y="25" width="16" height="2" fill="currentColor" opacity=".5"/>',
  change: '<rect x="8" y="12" width="10" height="16" fill="currentColor" opacity=".4"/><rect x="28" y="4" width="10" height="24" fill="currentColor"/><path d="M19 10l7-4" stroke="currentColor" stroke-width="2" fill="none"/>',
  pictogram: '<g fill="currentColor"><circle cx="8" cy="11" r="3"/><rect x="5" y="15" width="6" height="10" rx="2"/><circle cx="20" cy="11" r="3"/><rect x="17" y="15" width="6" height="10" rx="2"/><circle cx="32" cy="11" r="3"/><rect x="29" y="15" width="6" height="10" rx="2"/></g><g fill="currentColor" opacity=".3"><circle cx="44" cy="11" r="3"/><rect x="41" y="15" width="6" height="10" rx="2"/></g>',
  timeline: '<path d="M4 16h40" stroke="currentColor" stroke-width="2"/><g fill="currentColor"><circle cx="10" cy="16" r="3.5"/><circle cx="24" cy="16" r="3.5"/><circle cx="38" cy="16" r="3.5"/></g><g fill="currentColor" opacity=".5"><rect x="6" y="5" width="8" height="3"/><rect x="20" y="24" width="8" height="3"/><rect x="34" y="5" width="8" height="3"/></g>',
  line: '<path d="M4 26l9-8 8 4 9-12 7 5 7-9" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linejoin="round"/><path d="M30 4v24" stroke="currentColor" stroke-dasharray="2 2" opacity=".6"/>',
  flags: '<g stroke="currentColor" stroke-width="1"><rect x="4" y="8" width="11" height="8" fill="currentColor" opacity=".7"/><rect x="18.5" y="8" width="11" height="8" fill="currentColor" opacity=".4"/><rect x="33" y="8" width="11" height="8" fill="currentColor" opacity=".55"/></g><g fill="currentColor" opacity=".5"><rect x="4" y="20" width="11" height="2.5"/><rect x="18.5" y="20" width="11" height="2.5"/><rect x="33" y="20" width="11" height="2.5"/></g>',
  specs: '<rect x="4" y="5" width="18" height="22" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><rect x="26" y="5" width="18" height="22" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><g fill="currentColor" opacity=".55"><rect x="7" y="9" width="12" height="2.5"/><rect x="7" y="15" width="9" height="2.5"/><rect x="29" y="9" width="12" height="2.5"/><rect x="29" y="15" width="9" height="2.5"/></g>' };
// A table pasted from a spreadsheet or a page: its columns matched to the label, the value and the line under it.
function gxFigPaste(room) {
  const dlg = gxDlg("Paste a table", `<label class="gxf"><span>Rows from a spreadsheet or a page, the first row the column names</span><textarea id="gxpt" rows="7" placeholder="Country	Troops	As of"></textarea></label><div id="gxpm"></div>
    <div class="row"><span class="spacer"></span><button type="button" data-close>Cancel</button><button type="button" class="primary" id="gxpgo" disabled>Add the figures</button></div>`);
  let rows = [], cols = [];
  const num = v => { const x = String(v || "").replace(/[,\s]/g, "").replace(/[^\d.\-]/g, ""); return x === "" || isNaN(+x) ? null : +x; };
  const draw = () => {
    const t = dlg.querySelector("#gxpt").value.trim(), lines = t.split(/\r?\n/).filter(l => l.trim());
    const sep = lines[0] && lines[0].includes("\t") ? "\t" : lines[0] && lines[0].includes(";") ? ";" : ",";
    const cells = lines.map(l => l.split(sep).map(c => c.trim().replace(/^"|"$/g, "")));
    cols = cells[0] || []; rows = cells.slice(1).filter(r => r.some(Boolean));
    const guess = cols.findIndex((_, j) => rows.length && rows.every(r => num(r[j]) != null)), opt = (cur, none) => `${none ? `<option value="-1">None</option>` : ""}${cols.map((c, j) => `<option value="${j}"${j === cur ? " selected" : ""}>${esc(c || "Column " + (j + 1))}</option>`).join("")}`;
    dlg.querySelector("#gxpm").innerHTML = cols.length ? `<div class="gxrow2"><label class="gxf"><span>Label</span><select data-pc="label">${opt(guess === 0 ? 1 : 0)}</select></label><label class="gxf"><span>Value</span><select data-pc="value">${opt(guess < 0 ? 1 : guess, true)}</select></label></div>
      <label class="gxf"><span>Under it</span><select data-pc="sub">${opt(-1, true)}</select></label><p class="small muted">${n(rows.length)} row${rows.length === 1 ? "" : "s"}${rows.length > room ? `; the first ${n(room)} fit this chart` : ""}. Each figure still needs its source.</p>` : "";
    dlg.querySelector("#gxpgo").disabled = !rows.length || room < 1;
  };
  dlg.querySelector("#gxpt").oninput = draw;
  dlg.querySelector("#gxpgo").onclick = () => {
    const c = k => +((dlg.querySelector(`[data-pc="${k}"]`) || {}).value ?? -1), L = c("label"), V = c("value"), S = c("sub");
    const add = rows.slice(0, room).map(r => ({ label: String(r[L] || "").slice(0, 40), value: V >= 0 ? (num(r[V]) || 0) : 0, sub: S >= 0 ? String(r[S] || "").slice(0, 40) : "", cites: [] }));
    dlg.close(); GX.open = GX.d.stats.items.length; gxSet(d => { d.stats.items.push(...add); }, true); toast(`Added ${add.length} figure${add.length === 1 ? "" : "s"}`);
  };
}
// Figures from what Piquet holds: a theater's figures to date, UCDP's months and running totals; a country's Counts.
async function gxFigPick() {
  const dlg = gxDlg("Add a figure from Piquet", `<div class="row small"><select id="gxfth"><option value="">A theater…</option>${(GX.th || []).map(t => `<option value="${esc(t.id)}"${GX.d.map.theater === t.id ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
      <input id="gxfco" placeholder="or a country (Counts)" list="gxfcl"><datalist id="gxfcl">${(typeof CNT !== "undefined" && CNT.list ? CNT.list.all : []).map(c => `<option value="${esc(c)}">`).join("")}</datalist><button type="button" class="small" id="gxfgo">Show</button></div><div id="gxfres" class="gxfres"></div>`);
  const go = async () => { const t = dlg.querySelector("#gxfth").value, c = dlg.querySelector("#gxfco").value.trim(), out = dlg.querySelector("#gxfres");
    if (!t && !c) { out.innerHTML = ""; return; } out.innerHTML = loaderHtml();
    let r; try { r = await api(`/api/graphics/figures?theater=${encodeURIComponent(t)}&country=${encodeURIComponent(c)}`); } catch (e) { out.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
    const groups = [...new Set(r.figures.map(f => f.group))];
    out.innerHTML = groups.length ? groups.map(g => `<h4>${esc(g)}</h4><div class="list">${r.figures.map((f, j) => f.group !== g ? "" : `<button type="button" class="li gxpick" data-fj="${j}"><span class="lt"><b>${esc(f.text || n(f.value))}</b> ${esc(f.label)} <span class="muted">${esc(f.sub)}</span></span>
        <span class="lm">${esc((f.cites || []).map(x => x.publisher).filter(Boolean).join(", "))}</span></button>`).join("")}</div>`).join("") : `<p class="small muted">No figures there yet.</p>`;
    out.querySelectorAll("[data-fj]").forEach(b => b.onclick = () => { const f = r.figures[+b.dataset.fj];
      if (GX.d.stats.items.length >= 6) { toast("Six figures at most"); return; } GX.open = GX.d.stats.items.length;
      gxSet(d => { d.stats.items.push({ label: f.label, value: f.value, text: f.text || "", sub: f.sub || "", cites: f.cites || [] }); if (!d.stats.title) d.stats.title = f.group.split(": ").pop(); }, true);
      b.classList.add("on"); b.disabled = true; }); };
  dlg.querySelector("#gxfgo").onclick = go; dlg.querySelector("#gxfth").onchange = go;
  if (typeof CNT !== "undefined" && !CNT.list) api("/api/counts/countries").then(r => { CNT.list = r; }).catch(() => {});
  if (GX.d.map.theater) go();
}

// ---------------- sources: imported into the source line, numbered, tied to callouts and figures
const gxKey = c => [c.url || "", c.publisher || "", c.title || ""].join("\u0001");
const gxHas = c => !!(c && (c.publisher || c.url));
const gxCiteList = c => (c.cites && c.cites.length ? c.cites : (gxHas(c.cite) ? [c.cite] : [])).filter(gxHas);
// The numbers the source line gives: tied ones in order of first use (figures, then callouts), then the untied.
function gxNums() {
  const m = new Map(), add = c => { if (gxHas(c) && !m.has(gxKey(c))) m.set(gxKey(c), m.size + 1); };
  GX.d.stats.items.forEach(it => (it.cites || []).forEach(add)); GX.d.callouts.forEach(c => gxCiteList(c).forEach(add)); (GX.d.sources || []).forEach(add);
  return m;
}
const gxSrcName = c => [c.publisher, c.title].filter(Boolean).join(": ") || c.url;
function gxTieHtml(cites, max) {
  const src = GX.d.sources || [], nums = gxNums(), tied = new Set(cites.map(gxKey));
  return `<div class="gxf"><span>Sources</span><span class="row small gxtie" data-tie>${src.length ? src.map((c, j) => `<button type="button" class="small${tied.has(gxKey(c)) ? " on primary" : ""}" data-tj="${j}"${!tied.has(gxKey(c)) && cites.length >= max ? " disabled" : ""} title="${esc(gxSrcName(c))}">[${nums.get(gxKey(c))}] ${esc((c.publisher || c.title || "").slice(0, 22))}</button>`).join("")
    : `<span class="muted small">None imported</span>`}</span></div>`;
}
function gxTieWire(card, max, get, put) {
  card.querySelectorAll("[data-tj]").forEach(b => b.onclick = () => {
    const c = GX.d.sources[+b.dataset.tj], cs = get().slice(), at = cs.findIndex(x => gxKey(x) === gxKey(c));
    if (at >= 0) cs.splice(at, 1); else if (cs.length < max) cs.push({ publisher: c.publisher, title: c.title, url: c.url, date: c.date, where: c.where || "", says: c.says || "" });
    put(cs); });
}
function gxSrcAdd(list) {
  const have = new Set((GX.d.sources || []).map(gxKey)); let n_ = 0;
  gxSet(d => { d.sources = d.sources || [];
    for (const c of list) { if (d.sources.length >= 30 || !gxHas(c) || have.has(gxKey(c))) continue; have.add(gxKey(c)); n_++;
      d.sources.push({ id: Math.random().toString(36).slice(2, 8), publisher: c.publisher || "", title: c.title || "", url: c.url || "", date: c.date || "", where: c.where || "", says: c.says || "" }); } }, GX.tab === "sources");
  if (!n_ && list.length) toast((GX.d.sources || []).length >= 30 ? "Thirty sources at most" : "Already in the sources");
  return n_;
}
function gxSrcDrop(j) {
  gxSet(d => { const c = d.sources[j], k = gxKey(c); d.sources.splice(j, 1);
    d.stats.items.forEach(it => { it.cites = (it.cites || []).filter(x => gxKey(x) !== k); });
    d.callouts.forEach(co => { const cs = gxCiteList(co).filter(x => gxKey(x) !== k); co.cites = cs; co.cite = cs[0] || {}; }); }, true);
}
const GX_SRC_KINDS = [["event", "An event"], ["trace", "A trace"], ["report", "A report"], ["article", "An article Piquet holds"], ["url", "A pasted address"]];
function gxSrcPanel(P) {
  const src = GX.d.sources || [], nums = gxNums();
  P.innerHTML = `<div class="row small gxbar">${GX_SRC_KINDS.map(([k, v]) => `<button type="button" class="small${k === "url" ? "" : " primary"}" data-skind="${k}"${src.length >= 30 ? " disabled" : ""}>${esc(v)}</button>`).join("")}</div>
    ${src.length ? src.map((c, j) => `<div class="gxcard2 gxsrc"><b>[${nums.get(gxKey(c))}]</b> ${esc(gxSrcName(c))} <span class="muted small">${esc(c.date)}</span>
      ${c.url ? `<a class="small" href="${esc(c.url)}" target="_blank" rel="noopener">Open</a>` : ""} <button type="button" class="small danger" data-sdrop="${j}">Remove</button></div>`).join("") : `<p class="small muted">None yet.</p>`}`;
  P.querySelectorAll("[data-skind]").forEach(b => b.onclick = () => gxSrcImport(b.dataset.skind));
  P.querySelectorAll("[data-sdrop]").forEach(b => b.onclick = () => gxSrcDrop(+b.dataset.sdrop));
}
async function gxSrcImport(kind) {
  const label = Object.fromEntries(GX_SRC_KINDS)[kind], ph = kind === "url" ? "https://…" : "Search";
  const dlg = gxDlg(`Import: ${label}`, `<div class="row small"><input id="gxsq" placeholder="${ph}"><button type="button" class="small primary" id="gxsgo">${kind === "url" ? "Add" : "Search"}</button></div><div id="gxsres"></div>`);
  const out = dlg.querySelector("#gxsres"), q = dlg.querySelector("#gxsq");
  const showSources = (r, back) => {
    const list = r.sources || [];
    out.innerHTML = `${back ? `<div class="row small gxbar"><button type="button" class="small ghost" id="gxsback">Back</button><span class="spacer"></span>` : `<div class="row small gxbar"><span class="spacer"></span>`}${list.length > 1 ? `<button type="button" class="small" id="gxsall">Add all</button>` : ""}</div>
      <div class="list">${list.map((c, j) => `<button type="button" class="li gxpick" data-sj="${j}"><span class="lt">${esc(c.title || c.url)}</span><span class="lm">${esc([c.publisher, c.date].filter(Boolean).join(" · "))}</span></button>`).join("") || `<p class="small muted">Nothing found.</p>`}</div>`;
    out.querySelectorAll("[data-sj]").forEach(b => b.onclick = () => { if (gxSrcAdd([list[+b.dataset.sj]])) { b.classList.add("on"); b.disabled = true; } });
    const all = out.querySelector("#gxsall"); if (all) all.onclick = () => { gxSrcAdd(list); out.querySelectorAll("[data-sj]").forEach(b => { b.classList.add("on"); b.disabled = true; }); };
    const bk = out.querySelector("#gxsback"); if (bk) bk.onclick = go;
  };
  const get = async (id) => { out.innerHTML = loaderHtml(); try { return await api(`/api/graphics/sources?kind=${kind}&q=${encodeURIComponent(q.value)}&id=${encodeURIComponent(id || "")}`); } catch (e) { out.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return null; } };
  const go = async () => {
    const r = await get(""); if (!r) return;
    if (r.sources) return showSources(r, false);
    out.innerHTML = `<div class="list">${(r.rows || []).map((x, j) => `<button type="button" class="li gxpick" data-rj="${j}"><span class="lt">${esc(x.label)}</span><span class="lm">${esc(x.sub || "")}</span></button>`).join("") || `<p class="small muted">Nothing found.</p>`}</div>`;
    out.querySelectorAll("[data-rj]").forEach(b => b.onclick = async () => { const s2 = await get(r.rows[+b.dataset.rj].id); if (s2) showSources(s2, true); });
  };
  dlg.querySelector("#gxsgo").onclick = go; q.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); go(); } };
  if (kind !== "url") go(); else q.focus();
}

// ---------------- markers: icons, military symbols and flags on the map, apart from the callouts
const gxMkNew = () => ({ kind: "icon", value: "checkpoint", size: 34, color: "", label: "" });
const gxMkDef = k => k === "icon" ? "checkpoint" : k === "symbol" || k === "art" ? gxSidc("F", MD_SYMS[0][0], "-") : ((typeof FLAGS !== "undefined" && FLAGS["Ukraine"]) ? "Ukraine" : Object.keys(typeof FLAGS !== "undefined" ? FLAGS : {})[0] || "");
// A military symbol's code from its side, kind and echelon (as the map studio builds it); and back.
function gxSidc(aff, type, ech) {
  const S = MD_SYMS.find(x => x[0] === type) || MD_SYMS[0], g = S[2] === "G" && S[3][0] !== "E" && S[3][0] !== "I";
  return ("S" + aff + S[2] + "P" + S[3] + "-" + (g ? (ech || "-") : "-") + "---").slice(0, 15);
}
function gxUnSidc(v) {
  const c = String(v || "").padEnd(12, "-"), S = MD_SYMS.find(x => x[2] === c[2] && x[3] === c.slice(4, 10)) || MD_SYMS[0];
  return { aff: "FHNU".includes(c[1]) ? c[1] : "U", type: S[0], ech: c[11] || "-" };
}
const gxRng = (label, val, attrs) => `<label class="gxf"><span>${esc(label)} <span class="muted">${esc(val)}</span></span><input type="range" ${attrs}></label>`;
const gxOpts = (list, cur) => list.map(([k, v]) => `<option value="${esc(k)}"${String(cur) === String(k) ? " selected" : ""}>${esc(v)}</option>`).join("");
// A marker is a symbol or icon from the Symbols & Icons panel (any set: Simple, Forces, NATO, Places, Lucide, Tabler,
// My icons), or a country's flag. Older markers keep their badge icon or NATO code until another is picked.
function gxMkArt(m) {
  if (m.kind === "art" && m.svg) return `<span class="gxmkart">${m.svg.replace(/<image[^>]*>/g, "")}</span>`;
  if (m.kind === "symbol" && typeof ms !== "undefined") { try { return `<span class="gxmkart">${new ms.Symbol(m.value, { size: 22 }).asSVG()}</span>`; } catch (_) {} }
  if (m.kind === "icon") return mdIconHtml(m.value, m.color || "#D0312D");
  return "";
}
const gxMkKind = m => m.kind === "art" ? (m.name || "Symbol") : m.kind === "symbol" ? "NATO symbol" : m.kind === "icon" ? ((MD_ICONS[m.value] || MD_ICONS.checkpoint)[0]) : m.value;
function gxMkFields(m) {
  const kinds = [["art", "Symbol or icon"], ["flag", "Flag"]], kind = m.kind === "flag" ? "flag" : "art", col = m.color || (m.kind === "icon" ? "#D0312D" : "#16191D");
  const pick = kind === "art" ? `<button type="button" class="gxmkpick" data-mkpick aria-haspopup="dialog">${gxMkArt(m)}<span>${esc(gxMkKind(m))}</span><span class="muted small">Change…</span></button>`
    : `<label class="gxf"><span>Country</span><input data-mkflag value="${esc(m.value)}" list="gxflags" placeholder="Country"></label>
    <datalist id="gxflags">${Object.keys(typeof FLAGS !== "undefined" ? FLAGS : {}).sort().map(c => `<option value="${esc(c)}">`).join("")}</datalist>`;
  return `<div class="gxf"><span>Kind</span><span class="gxseg">${kinds.map(([k, v]) => `<button type="button" data-mkk="${k}" class="${kind === k ? "on" : ""}" aria-pressed="${kind === k}">${v}</button>`).join("")}</span></div>${pick}
    <label class="gxf"><span>Label</span><input data-mkl value="${esc(m.label)}" maxlength="60"></label>
    ${gxRng("Size", m.size, `data-mksz min="16" max="120" step="2" value="${m.size}"`)}
    ${m.kind === "art" ? "" : `<div class="gxf"><span>Colour</span><span class="row small"><input type="color" class="gxcolor" data-mkc value="${esc(col)}" aria-label="Colour"><button type="button" class="small ghost" data-mkcx${m.color ? "" : " disabled"}>Default</button></span></div>`}`;
}
// The Symbols & Icons panel for a marker: a NATO pick stays a NATO code (drawn crisp by Piquet), anything else is kept
// as its drawing.
async function gxMkPick(m, set) {
  const it = await symPick({ title: "Symbols & Icons", selected: m.kind === "art" ? m.value : m.kind === "symbol" ? "ms-" + m.value : "", noPics: true });
  if (!it) return;
  if (it.sidc) { set({ kind: "symbol", value: it.sidc, svg: undefined, name: undefined, color: "" }, true); return; }
  const svg = String(it.svg || "").replace(/<image[^>]*>/g, "");
  if (!svg || svg.length > 60000) { toast("That one cannot go on a graphic"); return; }
  set({ kind: "art", value: it.id, svg, name: it.name || "", color: "" }, true);
}
// set(patch, redraw): change this marker (a new one still to be placed, or one on the graphic).
function gxMkWire(root, get, set) {
  root.querySelectorAll("[data-mkk]").forEach(b => b.onclick = () => { const k = b.dataset.mkk, now = get(); if ((now.kind === "flag") === (k === "flag")) return;
    if (k === "flag") set({ kind: "flag", value: gxMkDef("flag"), svg: undefined, name: undefined }, true); else gxMkPick(now, set); });
  const pk = root.querySelector("[data-mkpick]"); if (pk) pk.onclick = () => gxMkPick(get(), set);
  const fl = root.querySelector("[data-mkflag]"); if (fl) fl.onchange = () => { if (typeof FLAGS !== "undefined" && FLAGS[fl.value]) set({ value: fl.value }, true); else toast("Pick a country from the list"); };
  root.querySelector("[data-mkl]").oninput = e => set({ label: e.target.value }, false);
  const sz = root.querySelector("[data-mksz]"); sz.oninput = e => { sz.previousElementSibling.querySelector(".muted").textContent = e.target.value; set({ size: +e.target.value }, false); };
  const c = root.querySelector("[data-mkc]"); if (c) { c.oninput = e => set({ color: e.target.value }, false); c.onchange = () => gxPanel();
    root.querySelector("[data-mkcx]").onclick = () => set({ color: "" }, true); }
}
function gxMarksPanel(P) {
  const ms = GX.d.marks, m = GX.mk || (GX.mk = gxMkNew()), full = ms.length >= 40;
  const kindLabel = x => x.kind === "symbol" ? `${(GX_AFFS.find(a => a[0] === gxUnSidc(x.value).aff) || [])[1] || ""} ${((MD_SYMS.find(s => s[0] === gxUnSidc(x.value).type) || MD_SYMS[0])[1]).toLowerCase()}` : gxMkKind(x);
  P.innerHTML = `<div class="gxgrp"><b>New marker</b>${gxMkFields(m)}
      <div class="row small gxbar"><button type="button" class="small${GX.add ? " on primary" : ""}" id="gxmadd"${full ? " disabled" : ""} aria-pressed="${GX.add}">${GX.add ? "Tap the map now" : "Place on the map"}</button>
        <button type="button" class="small" id="gxmmid"${full ? " disabled" : ""}>Add at the centre</button></div></div>
    ${ms.length ? ms.map((x, i) => `<details class="gxcard2" data-mi="${i}"${GX.open === i && GX.tab === "marks" ? " open" : ""}><summary><b>${esc(x.label || kindLabel(x))}</b> <span class="muted small">${esc(x.label ? kindLabel(x) : "")}</span></summary>
        ${gxMkFields(x)}
        <div class="row small"><button type="button" class="small ghost" data-mreset${x.size === 34 && !x.color ? " disabled" : ""}>Reset size and colour</button><span class="spacer"></span><button type="button" class="small danger" data-mdel>Remove</button></div>${provLine(x.prov)}</details>`).join("")
      : `<p class="small muted">None yet.</p>`}`;
  gxMkWire(P.querySelector(".gxgrp"), () => GX.mk, (p, re) => { Object.assign(GX.mk, p); if (re) gxPanel(); });
  P.querySelector("#gxmadd").onclick = () => { GX.add = !GX.add; GX.tool = GX.add ? "marker" : "select"; GX.lock = false; gxPanel(); };
  P.querySelector("#gxmmid").onclick = () => { const [w, s, e, n_] = GX.d.map.box; gxPlaceMark(+((s + n_) / 2).toFixed(4), +((w + e) / 2).toFixed(4)); };
  P.querySelectorAll("[data-mi]").forEach(card => {
    const i = +card.dataset.mi;
    card.addEventListener("toggle", () => { if (card.open) GX.open = i; });
    gxMkWire(card, () => GX.d.marks[i], (p, re) => gxSet(d => { Object.assign(d.marks[i], p); }, re));
    card.querySelector("[data-mreset]").onclick = () => gxSet(d => { Object.assign(d.marks[i], { size: 34, color: "" }); }, true);
    card.querySelector("[data-mdel]").onclick = () => gxSet(d => { d.marks.splice(i, 1); GX.open = -1; }, true);
  });
}

// ---------------- style: every part's own look, each with a Reset that gives it back to Piquet's layout
function gxStylePanel(P) {
  const d = GX.d, S = d.style || (d.style = {}), th = GX_TH[d.theme] || GX_TH.agency, show = (v, f) => v == null ? "Auto" : f ? f(v) : v;
  const col = (id, label, val, def) => `<div class="gxf"><span>${esc(label)}</span><span class="row small"><input type="color" class="gxcolor" data-sc="${id}" value="${esc(val || def)}" aria-label="${esc(label)}"><button type="button" class="small ghost" data-scx="${id}"${val ? "" : " disabled"}>Default</button></span></div>`;
  const place = S.panel_place || (d.size === "landscape" ? "right" : "bottom");
  const grp = (title, keys, body) => `<div class="gxgrp"><div class="row small"><b>${esc(title)}</b><span class="spacer"></span><button type="button" class="small ghost" data-sreset="${keys}"${keys.split(",").some(k => S[k] != null && S[k] !== "") ? "" : " disabled"}>Reset</button></div>${body}</div>`;
  P.innerHTML = grp("Headline", "title_size,title_weight", `${gxRng("Size", show(S.title_size), `data-sn="title_size" min="24" max="90" step="2" value="${S.title_size || (d.size === "landscape" ? 54 : 50)}"`)}
      <label class="gxf"><span>Weight</span><select data-sw="title_weight">${gxOpts(GX_WEIGHTS, S.title_weight || "")}</select></label>`)
    + grp("Deck", "deck_size,deck_weight", `${gxRng("Size", show(S.deck_size), `data-sn="deck_size" min="12" max="40" step="1" value="${S.deck_size || 21}"`)}
      <label class="gxf"><span>Weight</span><select data-sw="deck_weight">${gxOpts(GX_WEIGHTS, S.deck_weight || "")}</select></label>`)
    + grp("Spacing", "gap", gxRng("Between parts", show(S.gap), `data-sn="gap" min="0" max="60" step="2" value="${S.gap == null ? 12 : S.gap}"`))
    + grp("Figures panel", "panel_place,panel_size,panel_bg", `<div class="gxf"><span>Place</span><span class="gxseg">${GX_PLACES.map(([k, v]) => `<button type="button" data-splace="${k}" class="${place === k ? "on" : ""}" aria-pressed="${place === k}">${v}</button>`).join("")}</span></div>
      ${gxRng("Size", S.panel_size == null ? "Auto" : Math.round(S.panel_size * 100) + "%", `data-sf="panel_size" min="15" max="60" step="1" value="${Math.round((S.panel_size || .3) * 100)}"`)}
      ${col("panel_bg", "Background", S.panel_bg, th.panel)}`)
    + grp("Callouts", "call_size", gxRng("Text size, all", show(S.call_size), `data-sn="call_size" min="10" max="28" step="1" value="${S.call_size || 15}"`))
    + grp("Map colours", "sea,land,border", `<div class="seg mscolp" role="group" aria-label="Colours">${MZ_COLOURS.map(([k, l, v]) => { const on = k === "piquet" ? !S.sea && !S.land && !S.border : S.sea === v.water && S.land === v.land && S.border === v.border;
      return `<button type="button" data-gxcolp="${k}" class="${on ? "on" : ""}" aria-pressed="${on}">${v.land ? `<i class="mscolsw" style="background:${v.land};border-color:${v.water}"></i>` : ""}${esc(l)}</button>`; }).join("")}</div>${col("sea", "Sea", S.sea, th.sea)}${col("land", "Land", S.land, th.land)}${col("border", "Borders", S.border, th.border)}`)
    + grp("Key and globe", "key_size,globe_size", `${gxRng("Key size", show(S.key_size, v => Math.round(v * 100) + "%"), `data-sf="key_size" min="60" max="200" step="5" value="${Math.round((S.key_size || 1) * 100)}"`)}
      ${gxRng("Globe size", show(S.globe_size, v => Math.round(v * 100) + "%"), `data-sf="globe_size" min="50" max="200" step="5" value="${Math.round((S.globe_size || 1) * 100)}"`)}`)
    + `<button type="button" class="small" id="gxsall">Reset all style</button>`;
  const set = (k, v, re) => gxSet(x => { (x.style || (x.style = {}))[k] = v; }, re);
  P.querySelectorAll("[data-sn]").forEach(r => { r.oninput = () => { set(r.dataset.sn, +r.value, false); gxSlideLabel(r, r.value); }; r.onchange = () => gxPanel(); });
  P.querySelectorAll("[data-sf]").forEach(r => { const k = r.dataset.sf;
    r.oninput = () => { set(k, +r.value / 100, false); gxSlideLabel(r, r.value + "%"); }; r.onchange = () => gxPanel(); });
  P.querySelectorAll("[data-sw]").forEach(sel => sel.onchange = () => set(sel.dataset.sw, sel.value ? +sel.value : null, true));
  P.querySelectorAll("[data-splace]").forEach(b => b.onclick = () => set("panel_place", b.dataset.splace, true));
  P.querySelectorAll("[data-sc]").forEach(c => { c.oninput = () => set(c.dataset.sc, c.value, false); c.onchange = () => gxPanel(); });
  P.querySelectorAll("[data-gxcolp]").forEach(b => b.onclick = () => { const v = (MZ_COLOURS.find(x => x[0] === b.dataset.gxcolp) || MZ_COLOURS[0])[2];
    gxSet(x => { const st = x.style || (x.style = {}); st.sea = v.water || ""; st.land = v.land || ""; st.border = v.border || ""; }, true); });
  P.querySelectorAll("[data-scx]").forEach(b => b.onclick = () => set(b.dataset.scx, "", true));
  P.querySelectorAll("[data-sreset]").forEach(b => b.onclick = () => gxSet(x => { x.style = x.style || {}; b.dataset.sreset.split(",").forEach(k => { x.style[k] = /^(sea|land|border|panel_bg)$/.test(k) ? "" : null; }); }, true));
  P.querySelector("#gxsall").onclick = () => gxSet(x => { x.style = {};
    x.callouts.forEach(c => Object.assign(c, { x: null, y: null, w: null, color: "", fs: null })); x.stats.items.forEach(it => { it.color = ""; }); }, true);
}
const gxSlideLabel = (r, t) => { const m = r.closest("label") && r.closest("label").querySelector("span .muted"); if (m) m.textContent = t; };

// ---------------- out: a picture, and into editorials and dossiers
async function gxPng(scale = 2, svgText = GX.svg) {
  const s = new DOMParser().parseFromString(svgText, "image/svg+xml").documentElement, W = +s.getAttribute("width") || 900, H = +s.getAttribute("height") || 1200;
  const url = URL.createObjectURL(new Blob([svgText], { type: "image/svg+xml" }));
  try {
    const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("The picture could not be made")); i.src = url; });
    const c = document.createElement("canvas"); c.width = W * scale; c.height = H * scale;
    const x = c.getContext("2d"); x.drawImage(img, 0, 0, c.width, c.height);
    return await new Promise(ok => c.toBlob(ok, "image/png"));
  } finally { URL.revokeObjectURL(url); }
}
// Just this graphic as one page: a picture and a one-page PDF of it (the PDF writer of the map studio's prints).
async function gxPdf() {
  const blob = await gxPng(2), toUrl = b => new Promise(ok => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(b); });
  const img = await createImageBitmap(blob), c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
  const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0);
  const pw = img.width >= img.height ? 11 : 8.5, ph = pw * img.height / img.width;
  const pdf = mxPdfPages([{ jpg: await mxJpg(c), w: c.width, h: c.height, pw, ph }], GX.d.title);
  return [await toUrl(blob), await toUrl(pdf)];
}
async function gxSend() {
  let T; try { T = await api("/api/graphics/targets"); } catch (e) { toast(e.message); return; }
  const id = GX.d.id, inPubs = T.pubs.filter(p => (p.graphics || []).includes(id));
  const dlg = gxDlg("Send this graphic", `<div class="gxgrp"><b>A dossier</b><select id="gxsd">${T.dossiers.map(d => `<option value="${esc(d.id)}">${esc(d.name)}${d.sealed ? " (sealed)" : ""}</option>`).join("") || `<option value="">No dossiers</option>`}</select>
      <div class="row small"><button type="button" class="small primary" data-gs="once"${T.dossiers.length ? "" : " disabled"}>Send to dossier</button><span class="muted small">this graphic only, one page</span></div></div>
    <div class="gxgrp"><b>An editorial</b><select id="gxsp"><option value="">Pick an editorial</option>${T.pubs.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.of ? ` (${esc(p.of)})` : ""}</option>`).join("")}</select>
      <div class="row small"><button type="button" class="small" data-gs="pub">Add as one page</button></div></div>
    ${inPubs.length ? `<div class="gxgrp"><b>In these editorials</b>${inPubs.map(p => `<div class="row small"><span>${esc(p.name)}</span><span class="spacer"></span><button type="button" class="small ghost" data-gout="${esc(p.id)}">Take out</button></div>`).join("")}</div>` : ""}
    <p class="small muted" id="gxsmsg"></p>`);
  const say = t => { dlg.querySelector("#gxsmsg").textContent = t; };
  dlg.querySelectorAll("[data-gs]").forEach(b => b.onclick = async () => {
    const k = b.dataset.gs, did = dlg.querySelector("#gxsd").value, pid = dlg.querySelector("#gxsp").value;
    if (k === "pub" && !pid) { say("Pick an editorial"); return; }
    b.disabled = true; say("Working…");
    try {
      if (k === "once") { const [png, pdf] = await gxPdf(); const r = await post("/api/graphics/send", { id, dossiers: [did], png, pdf });
        say(r.sent.length ? `Sent to ${r.sent.join(", ")}` : (r.errors[0] || "Not sent")); }
      else { const r = await post("/api/graphics/topub", { id, pub: pid }); say(`Added to ${r.pub.name} as one page`); }
    } catch (er) { say(er.message); }
    b.disabled = false;
  });
  dlg.querySelectorAll("[data-gout]").forEach(b => b.onclick = async () => { try { await post("/api/graphics/topub", { id, pub: b.dataset.gout, on: false }); b.closest(".row").remove(); say("Taken out"); } catch (er) { say(er.message); } });
}

// ---------------- Objects (objnav.js): every part, callout and marker as a list; callouts and markers moved, sized,
// reordered, locked and deleted by keyboard or touch, placed by numbers; the graphic described in its own words (the
// description Piquet writes into the SVG, so the one read here is the one a dossier or download carries).
const gxIdx = id => +String(id).split(":")[1];
const gxObj = id => { const [k, i] = String(id).split(":"); return k === "c" ? GX.d.callouts[+i] : k === "m" ? GX.d.marks[+i] : null; };
const gxMkName = x => x.label || gxMkKind(x);
// A callout's box as drawn: its left, top and width as parts of the map (what Piquet placed when they are Auto).
function gxBox(i) {
  const s = $("#gxstage svg"), map = ((s && s.dataset.map) || "").split(",").map(Number), r0 = s && s.querySelector(`[data-gk=callout][data-i="${i}"] rect`);
  const c = GX.d.callouts[i]; if (!c) return null;
  if (!r0 || map.length !== 4) return { x: c.x ?? .05, y: c.y ?? .05, w: c.w ?? .27 };
  const r = r0.getBBox(), W = map[2] - map[0], H = map[3] - map[1];
  return { x: c.x ?? Math.max(0, (r.x - map[0]) / W), y: c.y ?? Math.max(0, (r.y - map[1]) / H), w: c.w ?? Math.min(.6, Math.max(.14, r.width / W)) };
}
const gxPct = v => v == null ? null : +(v * 100).toFixed(1);
const GX_NAV = {
  title: "Objects", noun: "this graphic", empty: "Nothing on this graphic yet.",
  list() {
    const d = GX.d; if (!d) return [];
    const P = [["title", "Headline", d.title], ["deck", "Deck", d.deck], ["map", "Map", d.map.on ? "shown" : "hidden"], ["stats", "Figures", onPlural(d.stats.items.length, "figure")], ["sources", "Sources", onPlural(d.sources.length, "source")]]
      .filter(([k]) => k !== "deck" || d.deck).map(([k, kind, w]) => ({ id: "part:" + k, kind, name: k === "title" || k === "deck" ? String(w).slice(0, 80) : kind, where: k === "title" || k === "deck" ? "" : w, fixed: true,
        acts: k === "map" ? [["move", "Move and zoom"], ["layers", "Layers"], ["mapedit", "Edit in map editor"]] : [["edit", "Edit"]] }));
    const C = d.callouts.map((c, i) => ({ id: "c:" + i, kind: "Callout", name: c.title || c.place || `Callout ${i + 1}`, locked: !!c.lock, acts: [["edit", "All its settings"]],
      where: `pin ${onLL(c.lat, c.lon)}${c.x == null ? ", box placed by Piquet" : `, box at ${gxPct(c.x)}% across, ${gxPct(c.y)}% down`}` }));
    const M = d.marks.map((m, i) => ({ id: "m:" + i, kind: "Marker", name: gxMkName(m), locked: !!m.lock, acts: [["edit", "All its settings"]], where: `${onLL(m.lat, m.lon)}, size ${m.size}` }));
    return [...P, ...C, ...M];
  },
  summary() { const d = GX.d; return d ? [onPlural(d.callouts.length, "callout"), onPlural(d.marks.length, "marker"), onPlural(d.stats.items.length, "figure")].join(", ") : ""; },
  sel: () => GX.navSel || "",
  select(id) {
    GX.navSel = id; const [k, i] = id.split(":"); if (k === "c" || k === "m") GX.open = +i;
    const s = $("#gxstage svg"); if (s) { s.querySelectorAll(".gxsel").forEach(x => x.classList.remove("gxsel")); gxParts(s); }
  },
  redraw: () => gxPanel(),
  act(id, k) {
    const [t, i] = id.split(":");
    if (k === "edit") { gxFocus(t === "c" ? "callout" : t === "m" ? "mark" : i, t === "part" ? undefined : +i); return; }
    if (k === "mapedit") { gxEditMap(); return; }
    gxFocus("map"); const sec = document.querySelector(`#gxpanel [data-gxsec="${k}"]`); if (sec) { sec.scrollIntoView({ block: "start" }); const f = sec.querySelector("button, select, input"); if (f) f.focus(); }
  },
  move(id, dx, dy) {
    const x = gxObj(id), i = gxIdx(id); if (!x) return ""; if (x.lock) return "Locked";
    if (id[0] === "c") { const b = gxBox(i); gxSet(d => { const c = d.callouts[i]; c.x = Math.max(0, Math.min(1, +(b.x + dx * .01).toFixed(4))); c.y = Math.max(0, Math.min(1, +(b.y + dy * .01).toFixed(4))); }, true);
      return `Box moved ${onDir(dx, dy)}: ${gxPct(x.x)}% across, ${gxPct(x.y)}% down`; }
    const [w, s, e, n_] = GX.d.map.box;
    gxSet(d => { const m = d.marks[i]; m.lon = +Math.max(-180, Math.min(180, m.lon + dx * (e - w) * .01)).toFixed(4); m.lat = +Math.max(-85, Math.min(85, m.lat - dy * (n_ - s) * .01)).toFixed(4); }, true);
    return `Moved ${onDir(dx, dy)}: ${onLL(x.lat, x.lon)}`;
  },
  size(id, n) {
    const x = gxObj(id), i = gxIdx(id); if (!x) return "";
    if (id[0] === "c") { const b = gxBox(i); gxSet(d => { d.callouts[i].w = Math.max(.14, Math.min(.6, +(b.w + n * .01).toFixed(3))); }, true); return `Box width ${gxPct(x.w)}%`; }
    gxSet(d => { d.marks[i].size = Math.max(16, Math.min(120, d.marks[i].size + n * 2)); }, true); return `Size ${x.size}`;
  },
  order(id, how) {
    const i = gxIdx(id), key = id[0] === "c" ? "callouts" : "marks", L = GX.d[key]; if (!L[i]) return "";
    const it = L[i]; gxSet(d => { d[key] = onReorder(d[key], i, how); }, false);
    const j = GX.d[key].indexOf(it); GX.navSel = id[0] + ":" + j; GX.open = j; gxPanel();
    return `${id[0] === "c" ? "Callout" : "Marker"} ${j + 1} of ${L.length}${id[0] === "c" ? " (callouts are numbered in this order)" : ""}`;
  },
  lock(id, on) { const i = gxIdx(id), key = id[0] === "c" ? "callouts" : "marks"; gxSet(d => { d[key][i].lock = !!on; }, true); return on ? "Locked" : "Unlocked"; },
  remove(id) {
    const i = gxIdx(id), key = id[0] === "c" ? "callouts" : "marks", x = gxObj(id); if (!x) return ""; if (x.lock) return "Locked";
    GX.navSel = ""; gxSet(d => { d[key].splice(i, 1); GX.open = -1; }, true); return `Deleted. Undo brings it back.`;
  },
  fields(id) {
    const x = gxObj(id); if (!x) return [];
    if (id[0] === "c") return [{ k: "lat", label: "Pin latitude", v: x.lat, min: -85, max: 85 }, { k: "lon", label: "Pin longitude", v: x.lon, min: -180, max: 180 },
      { k: "x", label: "Box from the left", unit: "%", v: gxPct(x.x), min: 0, max: 100, auto: "Auto" }, { k: "y", label: "Box from the top", unit: "%", v: gxPct(x.y), min: 0, max: 100, auto: "Auto" },
      { k: "w", label: "Box width", unit: "%", v: gxPct(x.w), min: 14, max: 60, auto: "Auto" }];
    return [{ k: "lat", label: "Latitude", v: x.lat, min: -85, max: 85 }, { k: "lon", label: "Longitude", v: x.lon, min: -180, max: 180 }, { k: "size", label: "Size", v: x.size, min: 16, max: 120, step: 2 }];
  },
  set(id, k, v) {
    const x = gxObj(id), i = gxIdx(id); if (!x) return "";
    const lim = { lat: [-85, 85], lon: [-180, 180], x: [0, 100], y: [0, 100], w: [14, 60], size: [16, 120] }[k];
    if (v != null && (v < lim[0] || v > lim[1])) return `Pick from ${lim[0]} to ${lim[1]}`;
    if (v == null && !["x", "y", "w"].includes(k)) return "A number is needed";
    gxSet(d => { const o = id[0] === "c" ? d.callouts[i] : d.marks[i]; o[k] = ["x", "y", "w"].includes(k) ? (v == null ? null : v / 100) : v; }, true);
    return v == null ? "Back to where Piquet places it" : "Changed";
  },
  describe() {
    const t = (GX.svg || "").match(/<desc[^>]*>([\s\S]*?)<\/desc>/);
    if (!t) return `<p>${esc("Drawing it…")}</p>`;
    const raw = new DOMParser().parseFromString(`<x>${t[1]}</x>`, "text/xml").documentElement.textContent;
    return raw.split("\n").map(l => `<p>${esc(l)}</p>`).join("");
  },
};
