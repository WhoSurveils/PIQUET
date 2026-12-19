// Piquet Studio: the one front door to every create tool. The start screen (#studio) has Start new (a row for
// each mode, with what there is to work with, and its Start from choices) beside Open (Recent in Studio, and
// everything Piquet holds by kind). Anything opened goes to its mode. Ctrl+K finds and starts anything from any
// page. The right-click menu (stMenu) is shared by every mode: right-click, a long press or the Menu key.
const ST = { tab: "recent", chip: "briefs", open: "", start: null, cat: {}, catAt: {} };
const ST_MODES = [
  { id: "editorial", name: "Editorial", c: "#6EA8FE", icon: "brief", what: "Dossier editorials, handoffs, magazines" },
  { id: "graphic", name: "Graphic", c: "#F0913A", icon: "graphics", what: "A one-page infographic" },
  { id: "map", name: "Map", c: "#3FB27F", icon: "map", what: "Draw, place symbols, print" },
  { id: "prose", name: "PROSE", c: "#B190F0", icon: "book", what: "Edit an issue of the book" },
  { id: "spread", name: "Spread", c: "#E5484D", icon: "people", what: "Write from connected stories" }];
const ST_MODE = Object.fromEntries(ST_MODES.map(m => [m.id, m]));
// What Piquet holds, by kind (the browser's catalog), and the mode each opens in.
const ST_KINDS = [["briefs", "Briefs", "editorial"], ["handoffs", "Handoffs", "editorial"], ["prose", "PROSE", "prose"], ["reports", "Reports", "editorial"],
  ["maps", "Maps", "map"], ["graphics", "Graphics", "graphic"], ["spreads", "Spreads", "spread"], ["pictures", "Pictures", "graphic"]];
const ST_KIND = Object.fromEntries(ST_KINDS.map(k => [k[0], k]));
const stCan = m => typeof accCan !== "function" || (m === "map" || m === "graphic" ? accCan("maps") : m === "prose" ? accCan("prose_edit") : accCan("editorial"));
const stBadge = m => `<em class="stbadge" style="--mc:${ST_MODE[m].c}">${esc(ST_MODE[m].name.toUpperCase())}</em>`;
// "Open in Studio" for anything: a kind of the catalog goes to its mode; an event, theater, group or command asks
// which mode (stChoose).
const stBtn = (kind, id, title, cls = "small") => `<button type="button" class="${cls}" data-studio="${esc(kind)}" data-sid="${esc(id)}" data-st="${esc(title || "")}">Open in Studio</button>`;
document.addEventListener("click", e => { const b = e.target.closest("[data-studio]"); if (!b) return; e.preventDefault();
  const k = b.dataset.studio, id = b.dataset.sid, t = b.dataset.st;
  if (ST_KIND[k]) stOpen(k, id, t); else stChoose(k, id, t); });

/* ----- recent work ----- */
function stRecent() { try { return JSON.parse(localStorage.getItem("pqstudio-recent") || "[]"); } catch (_) { return []; } }
function stRemember(kind, id, title, data) { if (!id) return;
  const L = stRecent().filter(x => !(x.kind === kind && x.id === id));
  L.unshift({ kind, id, title: title || "", data: data || {}, at: Date.now() / 1000 });
  try { localStorage.setItem("pqstudio-recent", JSON.stringify(L.slice(0, 40))); } catch (_) {} }
function stForget(kind, id) { try { localStorage.setItem("pqstudio-recent", JSON.stringify(stRecent().filter(x => !(x.kind === kind && x.id === id)))); } catch (_) {} }
// A map or graphic opened from its own page counts as recent work too.
addEventListener("hashchange", () => { const m = location.hash.match(/^#(maps|graphics)=([\w-]+)/); if (m && m[2] !== "new") stRemember(m[1], m[2], ""); });

/* ----- opening work in its mode ----- */
async function stEditorial(pub) {
  history.pushState(null, "", "#pubs"); await showView("pubs");
  edOpen(pubHost(await api(`/api/pubs/get?id=${encodeURIComponent(pub.id)}`), { back: () => { location.hash = "#studio"; } }));
}
// A brief or a handoff opens in the publication built from it, made the first time.
async function stPubFrom(kind, from, name) {
  const D = await api("/api/studio"), had = D.pubs.find(p => p.kind === kind && p.from === from);
  return had || await post("/api/pubs/save", { kind, name, from });
}
async function stOpen(kind, id, title, data = {}) {
  try {
    if (kind === "pictures") return stChoose("picture", id, title);
    if (kind === "reports" && data.form === "own") kind = "spreads";
    stRemember(kind, id, title, data);
    if (kind === "maps") { location.hash = "#maps=" + id; return; }
    if (kind === "graphics") { location.hash = "#graphics=" + id; return; }
    if (kind === "prose") return pxStudio(id, 1, 0);
    if (kind === "spreads") return wrWriter(await api(`/api/writer/get?id=${encodeURIComponent(id)}`));
    if (kind === "reports") { if (!data.rid) { toast("Only profile reports open in the Studio"); return; }
      return mrOpen(data.owner || "", data.rid); }
    if (kind === "briefs") return stEditorial(await stPubFrom("publication", id, title || "Brief " + id));
    if (kind === "handoffs") return stEditorial(await stPubFrom("handoff", id, title || "Handoff " + id));
    if (kind === "pubs") return stEditorial({ id });
  } catch (e) { toast(e.message); }
}
// The small chooser: an event, theater, group, command or picture becomes a spread, a graphic or a map.
const ST_OWNER = { theater: "w:", group: "g:", command: "c:" };
function stChoose(kind, id, title) {
  let d = $("#stchoose");
  if (!d) { d = document.createElement("dialog"); d.id = "stchoose"; d.className = "stchoose"; d.setAttribute("aria-label", "Open in Studio as"); document.body.appendChild(d); }
  const modes = kind === "picture" ? ["graphic"] : ["spread", "graphic", "map"];
  d.innerHTML = `<div class="muted small">${esc(title || "")}</div><h3>Open in Studio as</h3>
    <div class="stmodes3">${modes.filter(stCan).map(m => `<button type="button" data-stm="${m}" style="--mc:${ST_MODE[m].c}">${ICON[ST_MODE[m].icon] || ""}<b>${ST_MODE[m].name}</b></button>`).join("")}</div>
    <div class="row"><span class="spacer"></span><button type="button" data-stx>Cancel</button></div>`;
  d.querySelector("[data-stx]").onclick = () => d.close();
  d.querySelectorAll("[data-stm]").forEach(b => b.onclick = async () => { d.close(); const m = b.dataset.stm, owner = ST_OWNER[kind] ? ST_OWNER[kind] + id : "";
    try {
      if (m === "spread") return wrOpen(owner, kind === "event" ? id : "");
      if (m === "graphic") { const from = { event: "e:", command: "c:", group: "gr:" }[kind];
        const g = await post("/api/graphics/draft", kind === "theater" ? { theater: id } : from ? { from: from + id } : { title: (title || "Untitled graphic").slice(0, 120) });
        stRemember("graphics", g.id, g.title || title); location.hash = "#graphics=" + g.id; return; }
      location.hash = "#maps=new";
    } catch (e) { toast(e.message); } });
  d.showModal(); const f = d.querySelector("[data-stm]"); if (f) f.focus();
}

/* ----- Start new: each mode's Start from choices ----- */
// Templates: a ready start for each mode, beside Blank in its Start from row.
const ST_MAP_TPL = [["Briefing map", { paper: "letter-l", base: "topo" }], ["Area overview", { paper: "a4-p", base: "sat" }], ["Screen map", { paper: "screen", base: "dark" }]];
const ST_GFX_TPL = [["Figures in bars", { size: "landscape", stats: { kind: "bars", title: "", note: "", items: [] } }], ["Timeline", { size: "landscape", stats: { kind: "timeline", title: "", note: "", items: [] } }],
  ["Before and now", { size: "square", stats: { kind: "change", title: "", note: "", items: [] } }]];
function stFrom(m) { const S = ST.start || {}, T = (S.theaters || []).slice(0, 4);
  const pub = async (kind, name, from) => stEditorial(await post("/api/pubs/save", { kind, name, ...(from ? { from } : {}) }));
  if (m === "editorial") return [["Blank", () => pub("blank", "Blank")], ["From today's brief", () => pub("publication", "Publication", "latest")],
    ["From the latest handoff", () => pub("handoff", "Handoff", "latest")], ["Magazine…", () => magOpen()]];
  if (m === "graphic") return [["Blank", async () => { const g = await post("/api/graphics/draft", { title: "Untitled graphic" }); location.hash = "#graphics=" + g.id; }],
    ...T.map(t => [`From ${t.name}`, async () => { const g = await post("/api/graphics/draft", { theater: t.id }); location.hash = "#graphics=" + g.id; }]),
    ...ST_GFX_TPL.map(([name, t]) => [name, async () => { const g = await post("/api/graphics/save", { title: name, ...t }); location.hash = "#graphics=" + g.doc.id; }]),
    ["Preset layouts…", async () => { const g = await post("/api/graphics/draft", { title: "Untitled graphic" }); try { sessionStorage.setItem("piquet.gxlayouts", "1"); } catch (_) {} location.hash = "#graphics=" + g.id; }],
    ["More choices…", () => gxNew()]];
  if (m === "map") return [["Blank", () => { location.hash = "#maps=new"; }], ...ST_MAP_TPL.map(([name, t]) => [name, () => {
    try { sessionStorage.setItem("piquet.maptpl", JSON.stringify({ title: name, ...t })); } catch (_) {} location.hash = "#maps=new&tpl=1"; }])];
  if (m === "prose") return [...(S.prose ? [[`Latest issue · ${S.prose.status || "draft"}`, () => stOpen("prose", S.prose.id, "PROSE issue")]] : []),
    ["Pick an issue…", async () => { const p = await browse({ title: "Open a PROSE issue", kind: "prose", action: "Open" }); if (p) stOpen("prose", p[0].id, p[0].title); }]];
  if (m === "spread") return [["From a story…", async () => { const p = await browse({ title: "Lead story", kind: "pictures", action: "Write" }); if (p) wrOpen("", p[0].id); }], ...T.map(t => [`From ${t.name}`, () => wrOpen("w:" + t.id, "")])];
  return [];
}
function stLive(m) { const S = ST.start; if (!S) return ""; const p = (k, w) => plural(S[k] || 0, w);
  return { editorial: `${p("stories", "story")} today · ${p("dossiers", "dossier")}`, graphic: p("graphics", "graphic"), map: p("maps", "map"),
    prose: S.prose ? `Latest ${S.prose.status || "draft"}${S.prose.score != null ? " " + (+S.prose.score).toFixed(2) : ""}` : "No issue yet", spread: p("spreads", "spread") }[m] || ""; }
async function stRun(fn) { try { await fn(); } catch (e) { toast(e.message); } }

/* ----- the start screen ----- */
async function loadStudio() {
  const box = $("#v-studio");
  if (!ST.start) box.innerHTML = loaderHtml();
  try { ST.start = await api("/api/studio/start"); } catch (_) { ST.start = ST.start || {}; }
  stDraw();
}
function stDraw() {
  const box = $("#v-studio"), modes = ST_MODES.filter(m => stCan(m.id));
  box.innerHTML = `<div class="sthome">
    <div class="sthead"><b class="stbrand">PIQUET</b><span class="stword">STUDIO</span></div>
    <button type="button" class="stsearch" id="stsearch">${ICON.radar || ""}<span>Open or start anything</span><kbd>Ctrl K</kbd></button>
    <div class="stcols">
      <section aria-labelledby="stnewh"><h2 class="stlab" id="stnewh">Start new</h2>
        ${modes.map(m => `<div class="stmode${ST.open === m.id ? " on" : ""}" style="--mc:${m.c}">
          <button type="button" class="strow" data-stmode="${m.id}" aria-expanded="${ST.open === m.id}"><span class="stmi">${ICON[m.icon] || ""}</span>
            <span class="stmt"><b>${m.name}</b><span>${esc(m.what)}</span></span><span class="stlive">${esc(stLive(m.id))}</span></button>
          ${ST.open === m.id ? `<div class="stfrom" role="group" aria-label="${m.name}: start from">${stFrom(m.id).map(([t], i) => `<button type="button" class="chip${i ? "" : " on"}" data-stfrom="${i}">${esc(t)}</button>`).join("")}</div>` : ""}</div>`).join("")}
        <div class="stlearn">Learn: <a href="#" data-sttour>Tour of Piquet</a></div>
      </section>
      <section aria-labelledby="stopenh"><h2 class="stlab" id="stopenh">Open</h2>
        <div class="tabstrip" role="tablist"><button type="button" role="tab" data-sttab="recent" aria-selected="${ST.tab === "recent"}" class="${ST.tab === "recent" ? "cur" : ""}">Recent in Studio</button><button type="button" role="tab" data-sttab="piquet" aria-selected="${ST.tab === "piquet"}" class="${ST.tab === "piquet" ? "cur" : ""}">From Piquet</button></div>
        ${ST.tab === "piquet" ? `<div class="chips stchips">${ST_KINDS.filter(k => stCan(k[2])).map(([k, t]) => `<button type="button" class="${ST.chip === k ? "on" : ""}" data-stchip="${k}">${t}</button>`).join("")}</div>` : ""}
        <div class="stlist" id="stlist">${ST.tab === "recent" ? stRecentRows() : loaderHtml()}</div>
        ${ST.tab === "piquet" ? `<div class="row"><button type="button" id="stbrowse">Browse all…</button></div>` : ""}
      </section></div></div>`;
  if (ST.tab === "piquet") stCatRows();
  $("#stsearch").onclick = () => stPalette();
  box.onclick = e => { const t = e.target.closest("button, a"); if (!t) return; const X = t.dataset;
    if (X.stmode) { ST.open = ST.open === X.stmode ? "" : X.stmode; stDraw(); const f = box.querySelector(`[data-stmode="${X.stmode}"]`); if (f) f.focus(); return; }
    if (X.stfrom != null) { const c = stFrom(t.closest(".stmode").querySelector("[data-stmode]").dataset.stmode)[+X.stfrom]; if (c) stRun(c[1]); return; }
    if (X.sttab) { ST.tab = X.sttab; stDraw(); return; }
    if (X.stchip) { ST.chip = X.stchip; stDraw(); return; }
    if (t.hasAttribute("data-sttour")) { e.preventDefault(); if (typeof openTour === "function") openTour(false, { learn: true }); return; }
    if (t.id === "stbrowse") return stBrowse();
    if (X.stopen) { const r = stRowOf(t); if (r) stOpen(r.kind, r.id, r.title, r.data); } };
  // A double-click or Enter on a mode starts it blank, as its first choice.
  box.ondblclick = e => { const t = e.target.closest("[data-stmode]"); if (t) stRun(stFrom(t.dataset.stmode)[0][1]); };
  box.onkeydown = e => { const t = e.target.closest("[data-stmode]"); if (t && e.key === "Enter" && e.shiftKey) { e.preventDefault(); stRun(stFrom(t.dataset.stmode)[0][1]); } };
  stMenuBind(box, el => {
    const mode = el.closest("[data-stmode]"), row = el.closest("[data-stopen]");
    if (mode) return stFrom(mode.dataset.stmode).map(([t, fn]) => ({ label: t, run: () => stRun(fn) }));
    if (row) { const r = stRowOf(row); if (!r) return null;
      return [{ label: "Open", key: "Enter", run: () => stOpen(r.kind, r.id, r.title, r.data) },
        ...(ST.tab === "recent" ? ["-", { label: "Remove from recent", run: () => { stForget(r.kind, r.id); stDraw(); } }] : []),
        "-", { label: "Browse all…", run: () => stBrowse() }]; }
    return null; });
}
const stRowHtml = (r, i) => { const m = (ST_KIND[r.kind] || [])[2] || "editorial";
  return `<button type="button" class="strow stopen" data-stopen="${i}"><span class="stmt"><b>${esc(r.title || ST_KIND[r.kind][1])}</b><span>${esc([r.sub, r.ts || r.at ? posted(r.ts || r.at) : ""].filter(Boolean).join(" · "))}</span></span>${stBadge(m)}</button>`; };
function stRecentRows() { const L = stRecent().filter(r => ST_KIND[r.kind] && stCan(ST_KIND[r.kind][2])); ST.rows = L;
  return L.length ? L.map((r, i) => stRowHtml({ ...r, sub: ST_KIND[r.kind][1] }, i)).join("") : `<div class="empty">Nothing opened in the Studio yet.</div>`; }
const stRowOf = el => (ST.rows || [])[+el.closest("[data-stopen]").dataset.stopen];
async function stCat(kind) {
  if (ST.cat[kind] && Date.now() - ST.catAt[kind] < 60000) return ST.cat[kind];
  const d = await api(`/api/browse?kind=${kind}`); ST.catAt[kind] = Date.now();
  return (ST.cat[kind] = d.items.map(x => ({ kind, id: x.id, title: x.title, sub: x.sub, ts: x.ts, data: x.data || {} })));
}
async function stCatRows() { const kind = ST.chip, el = $("#stlist");
  try { let L = await stCat(kind); if (kind === "reports") L = L.filter(x => x.data.rid);
    if (ST.chip !== kind || ST.tab !== "piquet" || !el.isConnected) return;
    ST.rows = L.slice(0, 60); el.innerHTML = ST.rows.length ? ST.rows.map(stRowHtml).join("") : `<div class="empty">None yet.</div>`;
  } catch (e) { el.innerHTML = `<p class="err">${esc(e.message)}</p>`; } }
async function stBrowse() { const k = ST.tab === "piquet" ? ST.chip : "briefs";
  const p = await browse({ title: "Open in Studio", kind: k, action: "Open" }); if (p) stOpen(k, p[0].id, p[0].title, p[0].data || {}); }

/* ----- Ctrl+K: find and start anything ----- */
const PAL = { items: [], at: 0 };
document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); stPalette(); } });
function stPalette() {
  let d = $("#stpal");
  if (!d) { d = document.createElement("dialog"); d.id = "stpal"; d.className = "stpal"; d.setAttribute("aria-label", "Open or start anything");
    d.innerHTML = `<input type="search" id="stpalq" placeholder="Open or start anything" aria-label="Open or start anything" autocomplete="off" role="combobox" aria-controls="stpall" aria-expanded="true"><div id="stpall" role="listbox"></div>`;
    document.body.appendChild(d);
    const q = d.querySelector("#stpalq");
    q.oninput = () => stPalDraw(q.value);
    q.onkeydown = e => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); PAL.at = Math.max(0, Math.min(PAL.items.length - 1, PAL.at + (e.key === "ArrowDown" ? 1 : -1))); stPalMark(); }
      else if (e.key === "Enter") { e.preventDefault(); stPalGo(PAL.at); } };
    d.querySelector("#stpall").onclick = e => { const r = e.target.closest("[data-pi]"); if (r) stPalGo(+r.dataset.pi); };
    d.onclick = e => { if (e.target === d) d.close(); };
  }
  if (d.open) { d.close(); return; }
  const q = d.querySelector("#stpalq"); q.value = ""; d.showModal(); q.focus(); stPalDraw("");
  // The catalog loads once while the list is open, so typing finds briefs, maps and the rest.
  Promise.all(ST_KINDS.filter(k => k[0] !== "pictures" && stCan(k[2])).map(k => stCat(k[0]).catch(() => []))).then(() => { if (d.open) stPalDraw(q.value); });
}
function stPalAll() {
  const out = [];
  ST_MODES.filter(m => stCan(m.id)).forEach(m => out.push({ g: "Start", label: `New ${m.name.toLowerCase()}`, alt: `${m.name} ${m.what}`, m: m.id, run: () => stRun(stFrom(m.id)[0][1]) }));
  out.push({ g: "Start", label: "Studio start screen", alt: "home create", run: () => { location.hash = "#studio"; } });
  stRecent().filter(r => ST_KIND[r.kind]).forEach(r => out.push({ g: "Recent", label: r.title || ST_KIND[r.kind][1], alt: ST_KIND[r.kind][1], m: ST_KIND[r.kind][2], run: () => stOpen(r.kind, r.id, r.title, r.data) }));
  NAV.forEach(([g, L]) => (L || []).forEach(([v, t]) => { if (typeof accPage !== "function" || accPage(v)) out.push({ g: "Go to", label: t, alt: g, run: () => { location.hash = "#" + v; } }); }));
  ST_KINDS.forEach(([k, t, m]) => (ST.cat[k] || []).forEach(x => { if (k === "reports" && !x.data.rid) return; out.push({ g: t, label: x.title, alt: x.sub || "", m, run: () => stOpen(k, x.id, x.title, x.data), item: true }); }));
  return out;
}
function stPalDraw(q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean), A = stPalAll();
  const hit = x => { const s = (x.label + " " + x.alt).toLowerCase(); return words.every(w => s.includes(w)); };
  const score = x => (x.label.toLowerCase().startsWith(words[0] || "") ? 0 : 1) + (x.item ? 1 : 0);
  PAL.items = (words.length ? A.filter(hit).sort((a, b) => score(a) - score(b)) : A.filter(x => !x.item && x.g !== "Go to")).slice(0, 50); PAL.at = 0;
  let g = ""; const el = $("#stpall");
  el.innerHTML = PAL.items.map((x, i) => `${x.g !== g ? `<div class="stpalg">${esc(g = x.g)}</div>` : ""}<div class="stpalr" role="option" id="stpal${i}" data-pi="${i}"><span>${esc(x.label)}</span><small>${esc(x.alt)}</small>${x.m ? stBadge(x.m) : ""}</div>`).join("") || `<div class="empty">Nothing found.</div>`;
  stPalMark();
}
function stPalMark() { $$("#stpall [data-pi]").forEach(r => r.classList.toggle("on", +r.dataset.pi === PAL.at)); const c = $(`#stpal${PAL.at}`);
  if (c) { c.scrollIntoView({ block: "nearest" }); $("#stpalq").setAttribute("aria-activedescendant", c.id); } }
function stPalGo(i) { const x = PAL.items[i]; if (!x) return; $("#stpal").close(); x.run(); }

/* ----- the right-click menu, shared by every mode -----
   items: {label, key (the shortcut shown), run, sub: [items], danger, off} or "-" for a line. It opens beside the
   pointer, or the focused item for the Menu key; a sub-menu opens on click or the right arrow, never on hover. */
const MENU = { stack: [] };
// A brief ring where something was just placed, so it can be found once its tool has let go.
function stFlash(x, y) { const r = document.createElement("i"); r.className = "stflash"; r.style.left = x + "px"; r.style.top = y + "px";
  ([...document.querySelectorAll("dialog[open]")].pop() || document.body).appendChild(r); setTimeout(() => r.remove(), 800); }
function stMenuClose(to = 0) { while (MENU.stack.length > to) { const m = MENU.stack.pop(); m.remove(); } if (!to && MENU.back) { const b = MENU.back; MENU.back = null; if (b.isConnected) b.focus(); } }
function stMenu(x, y, items, back) {
  if (!back) stMenuClose(); else MENU.back = MENU.back || back;
  const m = document.createElement("div"), lvl = MENU.stack.length; m.className = "stmenu"; m.setAttribute("role", "menu"); m.tabIndex = -1;
  m.innerHTML = items.map((it, i) => it === "-" ? `<hr>` : `<button type="button" role="menuitem" data-mi="${i}" class="${it.danger ? "danger" : ""}"${it.off ? " disabled" : ""}${it.sub ? ` aria-haspopup="menu"` : ""}><span>${esc(it.label)}</span>${it.sub ? "<kbd>▸</kbd>" : it.key ? `<kbd>${esc(it.key)}</kbd>` : ""}</button>`).join("");
  // Over an open dialog the menu goes in the top layer with it.
  const host = [...document.querySelectorAll("dialog[open]")].pop() || document.body; host.appendChild(m);
  if (m.showPopover) { m.popover = "manual"; m.showPopover(); }
  const r = m.getBoundingClientRect(); m.style.left = Math.max(4, Math.min(x, innerWidth - r.width - 4)) + "px"; m.style.top = Math.max(4, Math.min(y, innerHeight - r.height - 4)) + "px";
  MENU.stack.push(m);
  const btns = () => [...m.querySelectorAll("button:not([disabled])")];
  const open = b => { const it = items[+b.dataset.mi]; if (!it) return;
    if (it.sub) { stMenuClose(lvl + 1); const br = b.getBoundingClientRect(); stMenu(br.right - 2, br.top, it.sub, b); return; }
    stMenuClose(); if (it.run) it.run(); };
  m.onclick = e => { const b = e.target.closest("[data-mi]"); if (b) open(b); };
  m.onkeydown = e => { const B = btns(), i = B.indexOf(document.activeElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const n = B.length, dn = e.key === "ArrowDown"; if (n) B[i < 0 ? (dn ? 0 : n - 1) : (i + (dn ? 1 : n - 1)) % n].focus(); }
    else if (e.key === "Home" || e.key === "End") { e.preventDefault(); (e.key === "Home" ? B[0] : B[B.length - 1]).focus(); }
    else if (e.key === "ArrowRight" && i >= 0 && items[+B[i].dataset.mi].sub) { e.preventDefault(); open(B[i]); }
    else if (e.key === "ArrowLeft" && lvl) { e.preventDefault(); const owner = MENU.stack[lvl - 1]; stMenuClose(lvl); const f = owner.querySelector(":focus") || owner.querySelector("button"); if (f) f.focus(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); stMenuClose(); }
    else if (e.key === "Tab") { e.preventDefault(); } };
  const f = btns()[0]; if (f) f.focus();
  return m;
}
document.addEventListener("pointerdown", e => { if (MENU.stack.length && !e.target.closest(".stmenu")) stMenuClose(); }, true);
addEventListener("resize", () => stMenuClose()); addEventListener("hashchange", () => stMenuClose());
// A click in a page frame (or another window) takes focus from this one: the menu closes, as a system menu does.
addEventListener("blur", () => stMenuClose());
// Binds the menu on an element: getItems(target) gives the items for what was hit, or null for the browser's own.
function stMenuBind(el, getItems) {
  if (el._stmenu) { el._stmenu = getItems; return; } el._stmenu = getItems;
  const at = (t, x, y) => { const items = el._stmenu(t); if (!items || !items.length) return false; stMenu(x, y, items); MENU.back = t.closest("button, [tabindex]") || t; return true; };
  el.addEventListener("contextmenu", e => { if (!e.shiftKey && at(e.target, e.clientX, e.clientY)) e.preventDefault(); });
  // A long press on touch opens it too; moving the finger lets go.
  let lp = null;
  el.addEventListener("pointerdown", e => { if (e.pointerType !== "touch") return; const x = e.clientX, y = e.clientY, t = e.target;
    lp = { x, y, id: setTimeout(() => { lp = null; if (at(t, x, y)) el.addEventListener("click", k => { k.preventDefault(); k.stopPropagation(); }, { capture: true, once: true }); }, 550) }; });
  const cancel = e => { if (lp && (e.type !== "pointermove" || Math.hypot(e.clientX - lp.x, e.clientY - lp.y) > 8)) { clearTimeout(lp.id); lp = null; } };
  ["pointermove", "pointerup", "pointercancel"].forEach(k => el.addEventListener(k, cancel));
  el.addEventListener("keydown", e => { if (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) { const t = document.activeElement; if (!el.contains(t)) return; const r = t.getBoundingClientRect(); if (at(t, r.left + 12, r.bottom - 4)) e.preventDefault(); } });
}

/* ----- the Studio's frame, the same in every mode -----
   Laid out like an illustration app: the menu bar, the document's tab (its name, the mode, undo and redo, the mode's
   own buttons), the tool column on the left, the work on its pasteboard with a task bar under the selection, an icon
   strip on the right with its panels docked beside it (Properties · Layers · Libraries first), the help bar and the
   status bar. o: { mode, back: [href, label], name (html), undo (html), top (html), tools: [[key, label, icon d, attr]],
   menus: { name: () => items }, dock: [[key, label, html]], strip: [[key, label, icon d]], canvas (html), status (html) }.
   The mode keeps its own ids inside; its menus are items for stMenu. */
const STF = { help: (() => { try { return localStorage.getItem("pqstudio-help") !== "0"; } catch (_) { return true; } })() };
const stIc = d => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
function stFrame(o) {
  const M = ST_MODE[o.mode], menus = ["File", "Edit", "Object", "Select", "View", "Window", M.name, "Help"].filter(n => o.menus && o.menus[n]);
  return `<div class="stf" data-mode="${o.mode}" style="--mc:${M.c}">
    <nav class="stfmenu" aria-label="Menus">${o.back ? `<a class="stfback" href="${esc(o.back[0])}" id="${o.backId || "stfback"}" aria-label="Back to ${esc(o.back[1])}">◂ ${esc(o.back[1])}</a>` : ""}
      ${menus.map(n => `<button type="button" data-stmenu="${esc(n)}" aria-haspopup="menu">${esc(n)}</button>`).join("")}<span class="spacer"></span>
      <button type="button" class="stfqa" data-stpal aria-label="Search tools and work (Ctrl K)">${ICON.radar || ""}<span>Search</span><kbd>Ctrl K</kbd></button></nav>
    <header class="stftab"><span class="stfdoc">${o.name}${stBadge(o.mode)}</span>${o.undo || ""}<span class="spacer"></span>${o.top || ""}</header>
    <div class="stftools" role="toolbar" aria-orientation="vertical" aria-label="Tools">${(o.tools || []).map(([k, l, d, a]) => `<button type="button" ${a}="${k}" title="${esc(l)}" aria-label="${esc(l)}">${stIc(d)}</button>`).join("")}</div>
    <main class="stfcanvas">${o.canvas}<div class="stftask" role="toolbar" aria-label="Selection" hidden></div></main>
    <div class="stfstrip" role="tablist" aria-orientation="vertical" aria-label="Panels">${(o.strip || []).map(([k, l, d]) => `<button type="button" data-stfly="${k}" title="${esc(l)}" aria-label="${esc(l)}" aria-pressed="false">${stIc(d)}</button>`).join("")}</div>
    <aside class="stfdock"><div class="tabstrip stfdtabs" role="tablist">${o.dock.map(([k, l], i) => `<button type="button" role="tab" data-stdock="${k}" aria-selected="${!i}" class="${i ? "" : "cur"}">${esc(l)}</button>`).join("")}</div>
      ${o.dock.map(([k, , h], i) => `<div class="stfd" data-stdp="${k}"${i ? " hidden" : ""}>${h}</div>`).join("")}
      ${(o.fly || []).map(([k, l, h]) => `<div class="stfd" data-stdp="${k}" hidden><h3>${esc(l)}</h3>${h}</div>`).join("")}</aside>
    <div class="stfhelp" id="stfhelp"${STF.help ? "" : " hidden"}></div>
    <footer class="stfstatus">${o.status || ""}</footer></div>`;
}
// The panels beside the strip, the menus, the help bar.
function stFrameBind(root, o = {}) {
  const f = root.querySelector(".stf"); if (!f) return;
  const dock = k => { f.querySelectorAll("[data-stdp]").forEach(x => { x.hidden = x.dataset.stdp !== k; });
    f.querySelectorAll("[data-stdock]").forEach(x => { const on = x.dataset.stdock === k; x.classList.toggle("cur", on); x.setAttribute("aria-selected", String(on)); });
    f.querySelectorAll("[data-stfly]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.stfly === k)));
    if (o["open:" + k]) o["open:" + k](); };
  f.stDock = dock;
  f.addEventListener("click", e => {
    if (e.target.closest("[data-stpal]")) { stPalette(); return; }
    const d = e.target.closest("[data-stdock]"); if (d) { dock(d.dataset.stdock); return; }
    const s = e.target.closest("[data-stfly]"); if (s) { const k = s.dataset.stfly; if (o[k]) { o[k](); return; } dock(s.getAttribute("aria-pressed") === "true" ? (f.querySelector("[data-stdock]") || {}).dataset.stdock : k); return; }
    const m = e.target.closest("[data-stmenu]"); if (m && o.menus && o.menus[m.dataset.stmenu]) { const r = m.getBoundingClientRect(); stMenu(r.left, r.bottom + 2, o.menus[m.dataset.stmenu](), m); }
  });
}
// The help bar: one line for the tool in hand. View › Help bar shows or hides it.
function stHelp(text) { const h = document.getElementById("stfhelp"); if (h) h.innerHTML = text || ""; }
function stHelpToggle() { STF.help = !STF.help; try { localStorage.setItem("pqstudio-help", STF.help ? "1" : "0"); } catch (_) {} const h = document.getElementById("stfhelp"); if (h) h.hidden = !STF.help; }
// The task bar under the selection: the selection's quick actions, its colour, lock and More (the right-click menu).
// at: [x, y] in the canvas, or null to hide it. items: [{ label, run, icon }].
function stTask(root, at, items, more) {
  const t = root.querySelector(".stftask"); if (!t) return;
  if (!at || !items) { t.hidden = true; return; }
  t.innerHTML = items.map((x, i) => `<button type="button" data-sti="${i}">${x.icon ? stIc(x.icon) : ""}<span>${esc(x.label)}</span></button>`).join("") + (more ? `<button type="button" data-stmore aria-label="More" aria-haspopup="menu">⋯</button>` : "");
  t.hidden = false;
  const c = t.parentElement.getBoundingClientRect(), w = t.offsetWidth;
  t.style.left = Math.max(6, Math.min(at[0] - w / 2, c.width - w - 6)) + "px"; t.style.top = Math.max(6, Math.min(at[1] + 28, c.height - t.offsetHeight - 6)) + "px";
  t.onclick = e => { const b = e.target.closest("[data-sti]"); if (b) { items[+b.dataset.sti].run(); return; } const m = e.target.closest("[data-stmore]"); if (m) { const r = m.getBoundingClientRect(); stMenu(r.left, r.bottom + 2, more(), m); } };
}
