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
        <div class="row small">${starBtn("graphic", g.id, g.title)}<button type="button" class="small" data-gxopen="${esc(g.id)}">Open</button><button type="button" class="small" data-gxdup="${esc(g.id)}">Duplicate</button>${dpBtn({ kind: "graphic", ref: g.id, title: g.title })}<span class="spacer"></span>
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
async function gxEdit(id) {
  let d; try { d = await api(`/api/graphics/get?id=${encodeURIComponent(id)}`); } catch (e) { $("#v-graphics").innerHTML = `<p class="err">${esc(e.message)}</p> <a href="#graphics">Back to Graphics</a>`; return; }
  d.marks = d.marks || []; d.style = d.style || {};
  // Changes not saved last time, kept on this device: offered back (edit.js).
  const kept = await edOfferKept("graphic", d.id, d.updated, "this graphic");
  if (kept) d = { ...d, ...kept, id: d.id, v: d.v };
  GX.d = d; GX.open = -1; GX.navSel = ""; GX.undo = []; GX.redo = []; GX.hist = 0; GX.add = false; GX.mk = null;
  if (!GX.th) { try { GX.th = (await api("/api/theaters")).theaters.filter(t => !t.retired); } catch (_) { GX.th = []; } }
  const L = GX.list || { sizes: { portrait: "Portrait", landscape: "Landscape", square: "Square" }, themes: { agency: "Agency (light)", night: "Night (dark)" } };
  $("#v-graphics").innerHTML = `<div class="vhead gxhead">${GX.embed ? `<button type="button" class="small primary" id="gxdone">Done, back to the page</button>` : `<a class="small" href="#graphics">← Graphics</a>`}
      <span class="gxseg" role="group" aria-label="Shape">${Object.entries(L.sizes).map(([k, v]) => `<button type="button" data-gxsize="${k}" class="${d.size === k ? "on" : ""}" aria-pressed="${d.size === k}">${esc(v)}</button>`).join("")}</span>
      <button type="button" class="small" id="gxundo" aria-label="Undo" disabled>Undo</button><button type="button" class="small" id="gxredo" aria-label="Redo" disabled>Redo</button>
      <select id="gxtheme" aria-label="Look">${Object.entries(L.themes).map(([k, v]) => `<option value="${k}"${d.theme === k ? " selected" : ""}>${esc(v)}</option>`).join("")}</select>
      <label class="gxacc" title="Accent colour"><input type="color" id="gxaccent" value="${esc(d.accent || "#F2A33A")}" aria-label="Accent colour"></label>
      <span class="spacer"></span><span class="small" id="gxstate"></span><button type="button" class="small ghost" id="gxhist">History</button><button type="button" class="small ghost" data-edkeys>Keys</button>
      <button type="button" class="small" id="gxpng">Picture</button><button type="button" class="small" id="gxsvgd">SVG</button><button type="button" class="small primary" id="gxsend">Send…</button></div>
    <div class="gxed"><div class="gxstage" id="gxstage">${loaderHtml()}</div>
      <aside class="gxside"><div class="tabstrip gxtabs">${GX_TABS.map(([k, v]) => `<button type="button" data-gxtab="${k}" class="${GX.tab === k ? "cur" : ""}">${v}</button>`).join("")}</div><div class="gxpanel" id="gxpanel"></div></aside></div>`;
  $$("#v-graphics [data-gxsize]").forEach(b => b.onclick = () => { $$("#v-graphics [data-gxsize]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }); gxSet(d => { d.size = b.dataset.gxsize; }); });
  $("#gxundo").onclick = () => gxStep("undo"); $("#gxredo").onclick = () => gxStep("redo"); gxHistBtns();
  $("#gxtheme").onchange = e => gxSet(d => { d.theme = e.target.value; });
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
function gxTabs() { $$("#v-graphics [data-gxtab]").forEach(b => b.classList.toggle("cur", b.dataset.gxtab === GX.tab)); }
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
  gxWire(s); gxParts(s);
}
// Every part of the graphic is a control a keyboard reaches: Enter or Space edits it (the map opens its menu, as
// Shift+F10 or the menu key does), arrow keys move a callout's box or a marker. Focus stays on the part as it redraws.
const GX_PART = { title: "Headline", deck: "Deck", map: "Map", locator: "Locator globe", legend: "Key", stats: "Figures panel", sources: "Sources line" };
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
    if (GX.add && map.length === 4 && box.length === 4) {      // "Place on the map": the next tap on the map puts the marker there
      const a = pt(e);
      if (a.x >= map[0] && a.x <= map[2] && a.y >= map[1] && a.y <= map[3]) { e.preventDefault(); gxPlaceMark(...gxLL(a.x, a.y, map, box)); return; }
    }
    const g = e.target.closest("[data-gk]"); if (!g) return;
    const k = g.dataset.gk, i = +g.dataset.i;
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
// A point on the drawn map as latitude and longitude (the drawing is as wide as the area, scaled by the latitude's cosine).
const gxLL = (x, y, map, box) => { const kx = Math.cos((box[1] + box[3]) / 2 * Math.PI / 180), sx = (map[2] - map[0]) / ((box[2] - box[0]) * kx);
  return [+(box[3] - (y - map[1]) / sx).toFixed(4), +(box[0] + (x - map[0]) / (kx * sx)).toFixed(4)]; };
function gxPlaceMark(lat, lon) {
  const m = GX.mk || (GX.mk = gxMkNew());
  if (m.kind === "flag" && !(typeof FLAGS !== "undefined" && FLAGS[m.value])) { toast("Pick a country first"); return; }
  if (GX.d.marks.length >= 40) { toast("Forty markers at most"); GX.add = false; gxPanel(); return; }
  GX.add = false; GX.open = GX.d.marks.length;
  gxSet(d => { d.marks.push({ lat, lon, kind: m.kind, value: m.value, size: m.size, color: m.color, label: m.label }); }, true);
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
  const tab = { title: "words", deck: "words", sources: "words", map: "map", locator: "map", legend: "map", callout: "callouts", pin: "callouts", mark: "marks", item: "figures", stats: "figures" }[k];
  if (!tab) return;
  GX.tab = tab; if (k === "callout" || k === "pin" || k === "item" || k === "mark") GX.open = i;
  gxTabs(); gxPanel();
  const f = { title: "#gxt", deck: "#gxdeck", sources: "#gxnote" }[k]; if (f) { const el = $(f); if (el) el.focus(); }
  const card = document.querySelector(`#gxpanel [data-ci="${i}"]`); if (card) card.scrollIntoView({ block: "nearest" });
}

// ---------------- the panels
const gxIn = (id, label, val, attrs = "") => `<label class="gxf"><span>${esc(label)}</span><input id="${id}" value="${esc(val ?? "")}" ${attrs}></label>`;
function gxPanel() {
  const P = $("#gxpanel"); if (!P) return;
  const stg = $("#gxstage"); if (stg) stg.classList.toggle("adding", !!GX.add);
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
  else if (GX.tab === "objects") onPanel(P, "graphic", GX_NAV);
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
  P.innerHTML = `<div class="gxf"><span>Show them as</span><span class="row small">${Object.entries(kinds).map(([k, v]) => `<button type="button" class="small${st.kind === k ? " on primary" : ""}" data-fkind="${k}">${esc(v)}</button>`).join("")}</span></div>
    ${gxIn("gxft", "Panel title", st.title, `maxlength="40"`)}<label class="gxf"><span>Panel note</span><textarea id="gxfn" rows="2" maxlength="200">${esc(st.note)}</textarea></label>
    <div class="row small gxbar"><button type="button" class="small primary" id="gxfadd"${st.items.length >= 6 ? " disabled" : ""}>Add a figure</button><button type="button" class="small" id="gxfpick"${st.items.length >= 6 ? " disabled" : ""}>From Piquet…</button></div>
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
const gxMkDef = k => k === "icon" ? "checkpoint" : k === "symbol" ? gxSidc("F", MD_SYMS[0][0], "-") : ((typeof FLAGS !== "undefined" && FLAGS["Ukraine"]) ? "Ukraine" : Object.keys(typeof FLAGS !== "undefined" ? FLAGS : {})[0] || "");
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
function gxMkFields(m) {
  const kinds = [["icon", "Icon"], ["symbol", "Military symbol"], ["flag", "Flag"]], col = m.color || (m.kind === "icon" ? "#D0312D" : "#80E0FF");
  let pick = "";
  if (m.kind === "icon") pick = `<div class="gxicons" role="group" aria-label="Icon">${Object.entries(MD_ICONS).filter(([k]) => k !== "pin").map(([k, [l]]) => `<button type="button" data-mki="${k}" class="${m.value === k ? "on" : ""}" title="${esc(l)}" aria-label="${esc(l)}">${mdIconHtml(k, m.color || "#D0312D")}</button>`).join("")}</div>`;
  else if (m.kind === "symbol") { const u = gxUnSidc(m.value), g = (MD_SYMS.find(x => x[0] === u.type) || MD_SYMS[0]);
    pick = `<div class="gxrow2"><label class="gxf"><span>Side</span><select data-mks="aff">${gxOpts(GX_AFFS, u.aff)}</select></label>
      <label class="gxf"><span>Kind</span><select data-mks="type">${gxOpts(MD_SYMS.map(x => [x[0], x[1]]), u.type)}</select></label></div>
      ${g[2] === "G" && g[3][0] !== "E" && g[3][0] !== "I" ? `<label class="gxf"><span>Size of unit</span><select data-mks="ech">${gxOpts(MD_ECH, u.ech)}</select></label>` : ""}`; }
  else pick = `<label class="gxf"><span>Country</span><input data-mkflag value="${esc(m.value)}" list="gxflags" placeholder="Country"></label>
    <datalist id="gxflags">${Object.keys(typeof FLAGS !== "undefined" ? FLAGS : {}).sort().map(c => `<option value="${esc(c)}">`).join("")}</datalist>`;
  return `<div class="gxf"><span>Kind</span><span class="gxseg">${kinds.map(([k, v]) => `<button type="button" data-mkk="${k}" class="${m.kind === k ? "on" : ""}" aria-pressed="${m.kind === k}">${v}</button>`).join("")}</span></div>${pick}
    <label class="gxf"><span>Label</span><input data-mkl value="${esc(m.label)}" maxlength="60"></label>
    ${gxRng("Size", m.size, `data-mksz min="16" max="120" step="2" value="${m.size}"`)}
    <div class="gxf"><span>Colour</span><span class="row small"><input type="color" class="gxcolor" data-mkc value="${esc(col)}" aria-label="Colour"><button type="button" class="small ghost" data-mkcx${m.color ? "" : " disabled"}>Default</button></span></div>`;
}
// set(patch, redraw): change this marker (a new one still to be placed, or one on the graphic).
function gxMkWire(root, get, set) {
  root.querySelectorAll("[data-mkk]").forEach(b => b.onclick = () => set({ kind: b.dataset.mkk, value: gxMkDef(b.dataset.mkk) }, true));
  root.querySelectorAll("[data-mki]").forEach(b => b.onclick = () => set({ value: b.dataset.mki }, true));
  root.querySelectorAll("[data-mks]").forEach(sel => sel.onchange = () => { const v = k => (root.querySelector(`[data-mks=${k}]`) || {}).value;
    set({ value: gxSidc(v("aff"), v("type"), v("ech")) }, true); });
  const fl = root.querySelector("[data-mkflag]"); if (fl) fl.onchange = () => { if (typeof FLAGS !== "undefined" && FLAGS[fl.value]) set({ value: fl.value }, true); else toast("Pick a country from the list"); };
  root.querySelector("[data-mkl]").oninput = e => set({ label: e.target.value }, false);
  const sz = root.querySelector("[data-mksz]"); sz.oninput = e => { sz.previousElementSibling.querySelector(".muted").textContent = e.target.value; set({ size: +e.target.value }, false); };
  const c = root.querySelector("[data-mkc]"); c.oninput = e => set({ color: e.target.value }, false); c.onchange = () => gxPanel();
  root.querySelector("[data-mkcx]").onclick = () => set({ color: "" }, true);
}
function gxMarksPanel(P) {
  const ms = GX.d.marks, m = GX.mk || (GX.mk = gxMkNew()), full = ms.length >= 40;
  const kindLabel = x => x.kind === "icon" ? ((MD_ICONS[x.value] || MD_ICONS.checkpoint)[0]) : x.kind === "symbol" ? `${(GX_AFFS.find(a => a[0] === gxUnSidc(x.value).aff) || [])[1] || ""} ${((MD_SYMS.find(s => s[0] === gxUnSidc(x.value).type) || MD_SYMS[0])[1]).toLowerCase()}` : x.value;
  P.innerHTML = `<div class="gxgrp"><b>New marker</b>${gxMkFields(m)}
      <div class="row small gxbar"><button type="button" class="small${GX.add ? " on primary" : ""}" id="gxmadd"${full ? " disabled" : ""} aria-pressed="${GX.add}">${GX.add ? "Tap the map now" : "Place on the map"}</button>
        <button type="button" class="small" id="gxmmid"${full ? " disabled" : ""}>Add at the centre</button></div></div>
    ${ms.length ? ms.map((x, i) => `<details class="gxcard2" data-mi="${i}"${GX.open === i && GX.tab === "marks" ? " open" : ""}><summary><b>${esc(x.label || kindLabel(x))}</b> <span class="muted small">${esc(x.label ? kindLabel(x) : "")}</span></summary>
        ${gxMkFields(x)}
        <div class="row small"><button type="button" class="small ghost" data-mreset${x.size === 34 && !x.color ? " disabled" : ""}>Reset size and colour</button><span class="spacer"></span><button type="button" class="small danger" data-mdel>Remove</button></div>${provLine(x.prov)}</details>`).join("")
      : `<p class="small muted">None yet.</p>`}`;
  gxMkWire(P.querySelector(".gxgrp"), () => GX.mk, (p, re) => { Object.assign(GX.mk, p); if (re) gxPanel(); });
  P.querySelector("#gxmadd").onclick = () => { GX.add = !GX.add; gxPanel(); };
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
    + grp("Map colours", "sea,land,border", `${col("sea", "Sea", S.sea, th.sea)}${col("land", "Land", S.land, th.land)}${col("border", "Borders", S.border, th.border)}`)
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
const gxMkName = x => x.label || (x.kind === "icon" ? (MD_ICONS[x.value] || MD_ICONS.checkpoint)[0] : x.kind === "symbol" ? "Military symbol" : x.value);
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
