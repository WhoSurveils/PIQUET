/* ================= the Piquet Encyclopedia (Create, Encyclopedia) =================
   Every page this instance has drawn, as one book: its contents by section with each entry's page, earlier editions
   under each entry, a search by entry name, the pages as a grid, and any page opened at full size (‹ › to turn). */
const LIB = { d: null, q: "", at: 0 };
const libSrc = (id, v) => `/api/library/page?id=${encodeURIComponent(id)}&v=${Math.round(v || 0)}`;
// Tabs: Dashboard (the issue with every button, PIQB and its benchmark, the book's own actions, recent issues), Book (the
// contents and the pages), Issues (every build kept) and Your pages (when there are any).
const LIB_TABS = [["dash", "Dashboard"], ["book", "Book"], ["issues", "Issues"], ["mine", "Your pages"]];
LIB.tab = (() => { try { return localStorage.getItem("piquet.libtab") || "dash"; } catch (_) { return "dash"; } })();
function libTab(t) {
  if (!LIB_TABS.some(x => x[0] === t)) t = "dash";
  LIB.tab = t; try { localStorage.setItem("piquet.libtab", t); } catch (_) {}
  $$("#libtabs [data-libtab]").forEach(b => { b.classList.toggle("cur", b.dataset.libtab === t); b.setAttribute("aria-selected", b.dataset.libtab === t); });
  $$("#v-library [data-libpane]").forEach(p => { p.hidden = p.dataset.libpane !== t; });
  if (t === "issues") pxIssuesTab();
}
async function loadLibrary() {
  const box = $("#v-library");
  box.innerHTML = `<div class="vhead"><div><h1>PROSE</h1></div></div>${loaderHtml()}`;
  let d; try { d = await api("/api/library"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  LIB.d = d;
  const asof = d.asof ? new Date(d.asof * 1000).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "";
  const pull = accCan("pull"), rbRun = d.rebuild && d.rebuild.run;
  const bookCard = dashCard({ key: "prose-book", title: "Book", w: d.n_entries ? 6 : 12, body: `<div class="pxbook"><div><b>${n(d.n_entries)}</b><span>entries</span></div><div><b>${n(d.n_pages)}</b><span>pages</span></div>${asof ? `<div><b>${esc(asof)}</b><span>edition</span></div>` : ""}</div>
      <p class="small muted" id="libstat" hidden></p><p class="small muted" id="librb" hidden></p>
      <div class="row pxpbtns">${d.n_entries ? `<button type="button" data-libtab-go="book">Open the book</button><button type="button" id="libsend">Send or use…</button>` : ""}
        ${pull ? `<button type="button" id="librebuild"${rbRun ? " disabled" : ""}>${rbRun ? "Rebuilding…" : "Rebuild PROSE"}</button>
        <button type="button" class="ghost" id="libthemes" title="From the weekly handoffs and records Piquet already holds; nothing is downloaded">Build theme pages</button>` : ""}</div>` });
  const cards = d.n_entries ? [
      dashCard({ key: "prose-issue", title: "Issue", w: 6, body: `<div id="libissue">${loaderHtml()}</div>` }),
      bookCard,
      dashCard({ key: "prose-piqb", title: "PIQB benchmark", w: 6, body: `<div id="libpiqb">${loaderHtml()}</div>` }),
      dashCard({ key: "prose-recent", title: "Recent issues", w: 6, btns: `<button type="button" class="small ghost" data-libtab-go="issues">All issues</button>`, body: `<div id="librecent">${loaderHtml()}</div>` }),
      dashCard({ key: "prose-enc", title: "Close encounters", w: 12, body: `<div id="libenc">${loaderHtml()}</div>` })]
    : [bookCard];
  box.innerHTML = `<div class="vhead"><div><h1>PROSE</h1><div class="small muted">${asof ? `Edition of ${esc(asof)} · ` : ""}${n(d.n_entries)} entries · ${n(d.n_pages)} pages</div></div>
      <span class="spacer"></span>${typeof dpBtn === "function" ? dpBtn({ kind: "prose", title: "PROSE", pages: d.sheets.map(s => s.id) }, "") : ""}<input id="libq" type="search" placeholder="Find an entry" aria-label="Find an entry" value="${esc(LIB.q)}"></div>
    <div class="tabstrip" id="libtabs" role="tablist" aria-label="PROSE">${LIB_TABS.map(([k, t]) => `<button type="button" role="tab" data-libtab="${k}"${k === "mine" ? " hidden" : ""}>${t}</button>`).join("")}</div>
    <div data-libpane="dash">${dashGrid(cards)}</div>
    <div data-libpane="book" hidden>${d.n_entries ? `<div class="libwrap"><nav class="libtoc" id="libtoc"></nav><div class="libgrid" id="libgrid"></div></div>` : `<p class="empty">No drawn pages yet.</p>`}</div>
    <div data-libpane="issues" hidden><div id="libissues">${loaderHtml()}</div></div>
    <div data-libpane="mine" hidden><div id="libmine"></div></div>`;
  if (d.n_entries) $('[data-libpane="book"]').insertAdjacentHTML("afterbegin", tabSlim([{ v: n(d.n_entries), l: "entries" }, { v: n(d.n_pages), l: "pages" }, { v: n((d.stale || []).length), l: "drawn before the last accuracy update", cls: (d.stale || []).length ? "bad" : "good" }]));
  $("#libtabs").onclick = e => { const b = e.target.closest("[data-libtab]"); if (b) libTab(b.dataset.libtab); };
  box.querySelectorAll("[data-libtab-go]").forEach(b => b.onclick = () => libTab(b.dataset.libtabGo));
  const tb = $("#libthemes");
  if (tb) tb.onclick = async () => { tb.disabled = true; tb.textContent = "Building…";
    try { const r = await post("/api/library/themes", {}); toast(r.made.length ? `Theme pages built for ${r.made.join(", ")}` : "Every week kept already has its theme pages"); loadLibrary(); }
    catch (e) { toast(e.message); tb.disabled = false; tb.textContent = "Build theme pages"; } };
  const rb = $("#librebuild");
  if (rb) rb.onclick = async () => {
    if (!await confirmDo("Rebuild PROSE?", `<p>Every kept week and month of every theater, last week of each command and group, and every week's theme and event pages are built again from what Piquet holds now and drawn, then the whole book is printed as a new issue and PIQB scores it. Nothing is downloaded.</p>`, "Rebuild")) return;
    try { await post("/api/encyclopedia/rebuild", {}); toast("Rebuilding PROSE"); libRebuildWatch(); } catch (e) { toast(e.message); } };
  libRebuildShow(d.rebuild);
  if ((d.stale || []).length && !rbRun) { const el = $("#librb"); el.hidden = false;
    el.innerHTML = `<b>${n(d.stale.length)} entr${d.stale.length === 1 ? "y" : "ies"} drawn before the last accuracy update</b> (${esc(d.stale.slice(0, 6).join(", "))}${d.stale.length > 6 ? "…" : ""}): press Rebuild PROSE.`; }
  if (rbRun) libRebuildWatch();
  libCustom();
  libTab(LIB.tab);
  if (!d.n_entries) return;
  libIssue();
  libEnc();
  $("#libsend").onclick = libSendDlg;
  libPoll(true);
  const q = $("#libq");
  q.oninput = () => { LIB.q = q.value.trim().toLowerCase(); if (LIB.tab !== "book") libTab("book"); libDraw(); };
  libDraw();
}
// Close encounters in PROSE: which pages, pairs and kinds go in, whether news-only reports count, and records left
// out one by one. Applies the next time the pages are drawn.
async function libEnc(v) {
  const el = $("#libenc"); if (!el) return;
  if (!v) { try { v = await api("/api/encounters/prose"); } catch (e) { el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; } }
  const c = v.cfg, can = accCan("prose_edit");
  const chip = (attr, key, on, label) => `<button type="button" data-${attr}="${esc(key)}" aria-pressed="${on}"${can ? "" : " disabled"}>${label}</button>`;
  const off = v.records.filter(r => !r.on).length;
  const pOn = v.pages.filter(p => c.pages[p.key] !== false).length, prOn = v.pairs.filter(p => !c.pairs_off.includes(p.key)), kOn = v.kinds.filter(k => !c.kinds_off.includes(k.key)).length;
  const yr = v.pairs.reduce((a, p) => a + (p.year || 0), 0), top = Math.max(1, ...v.pairs.map(p => p.year || 0));
  const pairRow = p => { const on = !c.pairs_off.includes(p.key);
    return `<div class="encprow${on ? "" : " off"}">${chip("encpair", p.key, on, esc(p.name))}<i style="width:${Math.max(2, (p.year || 0) / top * 100)}%"></i><span class="num small">${n(p.year)} this year · ${n(p.all)} held</span></div>`; };
  el.innerHTML = `<div class="encp">
    <div class="kpis dglance">
      <div class="kpi"><b>${n(v.records.length - off)}<small>/${n(v.records.length)}</small></b><span>Records go in</span><small>last ${n(v.days)} days</small></div>
      <div class="kpi"><b>${n(yr)}</b><span>Encounters this year</span></div>
      <div class="kpi"><b>${n(prOn.length)}<small>/${n(v.pairs.length)}</small></b><span>Pairs printed</span></div>
      <div class="kpi"><b>${n(pOn)}<small>/${n(v.pages.length)}</small></b><span>Pages printed</span></div>
      <div class="kpi"><b>${n(kOn)}<small>/${n(v.kinds.length)}</small></b><span>Kinds counted</span></div></div>
    <div class="encpcols">
      <div><div class="edfindg">Pages</div><div class="edchips">${v.pages.map(p => chip("encpage", p.key, c.pages[p.key] !== false, esc(p.name))).join("")}</div>
        <div class="edfindg">Kinds</div><div class="edchips">${v.kinds.map(k => chip("enckind", k.key, !c.kinds_off.includes(k.key), esc(k.name))).join("")}</div></div>
      <div><div class="edfindg">Pairs</div><div class="encpairs">${v.pairs.map(pairRow).join("") || `<span class="small muted">None held yet.</span>`}</div></div></div>
    <div class="row"><label><input type="checkbox" id="encnews"${c.news ? " checked" : ""}${can ? "" : " disabled"}> News-only reports</label>
      <span class="spacer"></span>${can ? `<button type="button" id="encrecs">Choose records</button>` : ""}</div></div>`;
  const save = async b => { try { libEnc(await post("/api/encounters/prose", b)); toast("Saved. Rebuild PROSE to redraw the pages."); } catch (e) { toast(e.message); } };
  const toggle = (attr, list) => el.querySelectorAll(`[data-${attr}]`).forEach(b => b.onclick = () => {
    const k = b.dataset[attr.replace(/-./g, m => m[1].toUpperCase())];
    if (attr === "encpage") return save({ pages: { [k]: c.pages[k] === false } });
    const cur = new Set(c[list]); cur.has(k) ? cur.delete(k) : cur.add(k); save({ [list]: [...cur] }); });
  toggle("encpage"); toggle("encpair", "pairs_off"); toggle("enckind", "kinds_off");
  const nw = $("#encnews"); if (nw) nw.onchange = () => save({ news: nw.checked });
  const rb = $("#encrecs");
  if (rb) rb.onclick = async () => {
    const items = v.records.map(r => ({ id: r.id, title: r.story, sub: `${r.pair} · ${r.kind} · ${r.stance}`, ts: Date.parse(r.day + "T12:00:00") / 1000, tags: { Pair: r.pair, Kind: r.kind } }));
    const got = await browse({ title: "Records in PROSE", action: "Keep in PROSE", multi: true, items, selected: v.records.filter(r => r.on).map(r => r.id) });
    if (!got) return;
    const keep = new Set(got.map(x => x.id));
    const out = new Set(c.off.filter(id => !v.records.some(r => r.id === id)));
    v.records.forEach(r => { if (!keep.has(r.id)) out.add(r.id); });
    save({ off: [...out] }); };
}
// Your pages: custom PROSE pages made from maps (Maps, Send, Make PROSE page), each with where it went.
async function libCustom() {
  let c; try { c = await api("/api/encyclopedia/custom"); } catch (_) { return; }
  const pages = c.pages || []; if (!pages.length) { if (LIB.tab === "mine") libTab("dash"); return; }
  const src = x => x.owner === "library" ? `/api/encyclopedia/custom/page?id=${encodeURIComponent(x.id)}` : `/api/encyclopedia/page?theater=${encodeURIComponent(x.owner)}&id=${encodeURIComponent(x.eid)}&key=${encodeURIComponent(x.id)}`;
  const el = document.createElement("section"); el.className = "libcustom";
  const tabb = $('#libtabs [data-libtab="mine"]'); if (tabb) tabb.hidden = false;
  el.innerHTML = `<div class="libgrid">${pages.map(x => `<figure class="libpg"><a href="${src(x)}" target="_blank" rel="noopener"><img src="${src(x)}" alt="" loading="lazy"></a>
    <figcaption>${esc(x.title)} <span class="muted small">${x.owner === "library" ? "on its own" : esc(x.name || x.owner)}</span>${accCan("maps") ? ` <button type="button" class="ghost small" data-libcdel="${esc(x.id)}">Delete</button>` : ""}</figcaption></figure>`).join("")}</div>`;
  const at = $("#libmine"); if (at) { at.innerHTML = ""; at.appendChild(el); }
  el.querySelectorAll("[data-libcdel]").forEach(b => b.onclick = async () => { if (!await confirmDo("Delete this page?", "<p>It comes out of PROSE, and out of the edition it was added to.</p>", "Delete")) return;
    try { await post("/api/encyclopedia/custom/drop", { id: b.dataset.libcdel }); loadLibrary(); } catch (e) { toast(e.message); } });
}
function libDraw() {
  const d = LIB.d, q = LIB.q, hit = nm => !q || nm.toLowerCase().includes(q);
  const ed = e => (e.earlier || []).length ? `<details class="libold"><summary>Earlier editions (${e.earlier.length})</summary>${e.earlier.map(x =>
      `<a href="#" data-libold="${esc(e.owner)}|${esc(x.eid)}|${esc(x.pages[0] || "")}">${esc(x.label)}</a>`).join("")}</details>` : "";
  $("#libtoc").innerHTML = `<a href="#" data-libgo="1" class="libfm">Front matter</a>` + d.chapters.map(c => {
    const es = c.entries.filter(e => hit(e.name)), cs = c.countries.filter(x => hit(x.name));
    if (q && !es.length && !cs.length) return "";
    return `<div class="libch"><a href="#" data-libgo="${c.start}"><b>${c.n}. ${esc(c.title)}</b><span>${c.start}</span></a>
      ${es.map(e => `<div class="libe"><a href="#" data-libgo="${e.start}">${esc(e.name)}<span>${e.start}</span></a><div class="lm">${esc(e.label)} · ${e.pages} pages</div>${ed(e)}</div>`).join("")}
      ${cs.map(x => `<div class="libe"><a href="#" data-libgo="${x.start}">${esc(x.name)}: data<span>${x.start}</span></a></div>`).join("")}</div>`;
  }).join("") + `<a href="#" data-libgo="${d.back_start}" class="libfm">Reference</a>`;
  const names = {}; d.chapters.forEach(c => c.entries.forEach(e => { names[e.owner] = e.name; }));
  const shown = d.sheets.map((s, i) => ({ ...s, no: i + 1 })).filter(s => !q || (s.entry && hit(names[s.entry] || "")) || (s.id.startsWith("cd:") && hit(s.id.slice(3))));
  $("#libgrid").innerHTML = shown.map(s => `<figure class="libpg" id="libp${s.no}"><a href="#" data-libopen="${s.no}" aria-label="Open page ${s.no}">
      <img src="${libSrc(s.id, d.asof)}" alt="" loading="lazy"></a><figcaption><b>${s.no}</b> ${esc(s.title)}${s.entry ? ` <span class="muted">${esc(names[s.entry] || "")}</span>` : ""}</figcaption></figure>`).join("");
}
function libOpen(no, src) {
  const d = LIB.d;
  let dlg = document.getElementById("libdlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "libdlg"; dlg.className = "libdlg"; dlg.setAttribute("aria-label", "PROSE page"); document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close();
      const t = e.target.closest("[data-libstep]"); if (t && LIB.at) libOpen(Math.min(d.n_pages, Math.max(1, LIB.at + +t.dataset.libstep))); });
    dlg.addEventListener("keydown", e => { if (!LIB.at) return; if (e.key === "ArrowRight") libOpen(Math.min(d.n_pages, LIB.at + 1)); if (e.key === "ArrowLeft") libOpen(Math.max(1, LIB.at - 1)); }); }
  LIB.at = src ? 0 : no;
  const s = src ? null : d.sheets[no - 1];
  dlg.innerHTML = `<div class="dlg-h"><h2>${src ? "Earlier edition" : `Page ${no}: ${esc(s.title)}`}</h2><span class="spacer"></span>
      ${src || typeof dpBtn !== "function" ? "" : dpBtn({ kind: "prose", title: `PROSE page ${no}`, pages: [s.id] })}${src ? "" : `<button class="ghost" data-libstep="-1" aria-label="Previous page">‹</button><button class="ghost" data-libstep="1" aria-label="Next page">›</button>`}
      <button class="ghost" data-close aria-label="Close">✕</button></div>
    <div class="dlg-b"><img class="libbig" src="${src || libSrc(s.id, d.asof)}" alt=""></div>`;
  if (!dlg.open) dlg.showModal();
}
document.addEventListener("click", e => {
  const t = e.target.closest && e.target.closest("[data-libgo],[data-libopen],[data-libold]"); if (!t) return;
  e.preventDefault();
  if (t.dataset.libopen) return libOpen(+t.dataset.libopen);
  if (t.dataset.libold) { const [o, eid, key] = t.dataset.libold.split("|");
    return libOpen(0, `/api/encyclopedia/page?theater=${encodeURIComponent(o)}&id=${encodeURIComponent(eid)}&key=${encodeURIComponent(key)}`); }
  const el = document.getElementById("libp" + t.dataset.libgo); if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
});

// ---------------- Send or use the book (the whole of it, some sections or some entries)
function libStat(st) {
  const el = $("#libstat"); if (!el || !st) return;
  const l = st.last;
  el.hidden = !l && !st.pdf;
  const qr = l && l.wormhole && l.wormhole.qr ? `<img class="libqr" src="data:image/png;base64,${l.wormhole.qr}" alt="QR code for the Wormhole link">` : "";
  el.innerHTML = st.run ? `<span class="tsdot" style="display:inline-block"></span> Building ${esc(l.name || "")}: ${esc(l.step || "")}`
    : l && l.state === "failed" ? `<span class="err">Not built: ${esc(l.error || "")}</span>`
    : l && l.state === "done" ? `Built ${esc(l.name)}: ${n(l.pages)} pages, ${esc(String(l.mb))} MB · <a href="/api/library/pdf" target="_blank" rel="noopener">Open the PDF</a>`
        + (st.sources ? ` · <a href="/api/library/sources" target="_blank" rel="noopener">Source tables</a>` : "")
        + ((l.small || []).length ? ` · <span class="err">Small type on ${l.small.length} page${l.small.length === 1 ? "" : "s"}: ${esc(l.small.slice(0, 12).map(x => `p. ${x[0]} (${x[1]} pt)`).join(", "))}${l.small.length > 12 ? "…" : ""}</span>` : "")
        + (l.wormhole ? ` · <a href="${esc(l.wormhole.url)}" target="_blank" rel="noopener noreferrer">Wormhole link</a>, until ${esc(new Date(l.wormhole.until * 1000).toLocaleString())}${qr}` : "")
        + ((l.sent || []).length ? ` · sent to ${esc(l.sent.join(", "))}` : "") + ((l.errors || []).length ? ` <span class="err">${esc(l.errors.join("; "))}</span>` : "")
    : st.pdf ? `<a href="/api/library/pdf" target="_blank" rel="noopener">The last PDF built</a>, ${esc(new Date(st.pdf_at * 1000).toLocaleString())}`
        + (st.sources ? ` · <a href="/api/library/sources" target="_blank" rel="noopener">Source tables</a>` : "") : "";
}
function libRebuildShow(r) {
  const el = $("#librb"); if (!el || !r || (!r.run && !r.msg)) return;
  el.hidden = false; el.textContent = r.run ? "Rebuilding every edition…" : `Last rebuild ${new Date(r.at * 1000).toLocaleString()}: ${r.msg}`;
}
async function libRebuildWatch() {
  const b = $("#librebuild"); if (b) { b.disabled = true; b.textContent = "Rebuilding…"; }
  libRebuildShow({ run: true });
  let d; try { d = await api("/api/library"); } catch (_) { return; }
  if (!document.getElementById("librebuild")) return;
  if (d.rebuild && d.rebuild.run) { setTimeout(libRebuildWatch, 4000); return; }
  await loadLibrary(); toast("PROSE rebuilt");
}
async function libPoll(once) {
  let st; try { st = await api("/api/library/send"); } catch (_) { return; }
  libStat(st);
  if (st.run && document.getElementById("libstat")) setTimeout(() => libPoll(), 2000);
}
async function libSendDlg() {
  const d = LIB.d;
  let T = { dossiers: [], pubs: [] }; try { T = await api("/api/graphics/targets"); } catch (_) {}
  const inPubs = (T.pubs || []).filter(p => (p.enc || []).some(r => r.startsWith("lib|")));
  const ents = d.chapters.flatMap(c => c.entries);
  const dlg = gxDlg("Send or use PROSE", `<div class="gxgrp"><b>What</b>
      ${d.weekly ? `<label class="row small"><input type="radio" name="libw" value="weekly" checked> PROSE Weekly, ${esc(d.weekly.label)} (${n(d.weekly.pages)} pages)</label>` : ""}
      <label class="row small"><input type="radio" name="libw" value="monthly"> PROSE Monthly, ${esc(d.monthly.label)} (${n(d.n_pages)} pages)</label>
      <label class="row small"><input type="radio" name="libw" value="all"${d.weekly ? "" : " checked"}> The whole book (${n(d.n_pages)} pages)</label>
      <label class="row small"><input type="radio" name="libw" value="ch"> Some sections</label>
      <div class="libpick" data-libw="ch" hidden>${d.chapters.map(c => `<label class="row small"><input type="checkbox" data-libt="ch${c.n}"> ${esc(c.title)}</label>`).join("")}</div>
      <label class="row small"><input type="radio" name="libw" value="e"> Some entries</label>
      <div class="libpick" data-libw="e" hidden>${ents.map(e => `<label class="row small"><input type="checkbox" data-libt="e~${esc(e.owner.replace(":", "~"))}"> ${esc(e.name)}</label>`).join("")}</div></div>
    <div class="gxgrp"><b>Layout</b>
      <label class="row small"><input type="radio" name="liblay" value="screen" checked> As drawn</label>
      <label class="row small"><input type="radio" name="liblay" value="bound"> US Letter, bound</label>
      <label class="row small"><input type="radio" name="liblay" value="punch"> US Letter, three-hole punch</label></div>
    <div class="gxgrp"><b>Do</b>
      <div class="row small"><button type="button" class="small" data-libdo="pdf">Build the PDF</button><span class="muted small">to open or download here</span></div>
      ${accCan("dossiers") ? `<div class="row small"><button type="button" class="small" data-libdo="wormhole">Put on Wormhole</button><span class="muted small">a link and QR code, for 24 hours</span></div>
      <div class="row small"><select id="libd">${T.dossiers.map(x => `<option value="${esc(x.id)}">${esc(x.name)}${x.sealed ? " (sealed)" : ""}</option>`).join("") || `<option value="">No dossiers</option>`}</select>
        <button type="button" class="small primary" data-libdo="dossier"${T.dossiers.length ? "" : " disabled"}>Send to this dossier</button></div>` : ""}
      ${accCan("editorial") ? `<div class="row small"><select id="libp"><option value="">Pick an editorial</option>${T.pubs.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.of ? ` (${esc(p.of)})` : ""}</option>`).join("")}</select>
        <button type="button" class="small" data-libdo="pub">Add to this editorial</button></div>` : ""}</div>
    ${accCan("dossiers") ? `<div class="gxgrp"><b>After the Monday build</b>
      <label class="row small"><input type="checkbox" data-libed="weekly"${d.editions.weekly ? " checked" : ""}> Print the Weekly</label>
      <label class="row small"><input type="checkbox" data-libed="monthly"${d.editions.monthly ? " checked" : ""}> Print the Monthly with the month's first build</label>
      <label class="row small"><input type="checkbox" data-libed="online"${d.editions.online ? " checked" : ""}> Read the issue's new sources with PIQB at 06:30</label></div>` : ""}
    ${inPubs.length ? `<div class="gxgrp"><b>In these editorials</b>${inPubs.map(p => `<div class="row small"><span>${esc(p.name)}</span><span class="spacer"></span><button type="button" class="small ghost" data-libout="${esc(p.id)}">Take out</button></div>`).join("")}</div>` : ""}
    <p class="small muted" id="libmsg"></p>`);
  const say = t => { dlg.querySelector("#libmsg").textContent = t; };
  dlg.querySelectorAll("[name=libw]").forEach(r => r.onchange = () => dlg.querySelectorAll(".libpick").forEach(x => { x.hidden = x.dataset.libw !== dlg.querySelector("[name=libw]:checked").value; }));
  const pick = () => { const w = dlg.querySelector("[name=libw]:checked").value;
    return ["all", "weekly", "monthly"].includes(w) ? [w] : [...dlg.querySelectorAll(`.libpick[data-libw="${w}"] [data-libt]`)].filter(c => c.checked).map(c => c.dataset.libt); };
  dlg.querySelectorAll("[data-libdo]").forEach(b => b.onclick = async () => {
    const k = b.dataset.libdo, pk = pick();
    if (!pk.length) { say("Tick at least one"); return; }
    try {
      if (k === "pub") {
        if (!dlg.querySelector("#libp").value) { say("Pick an editorial"); return; }
        const r = await post("/api/library/topub", { pick: pk, pub: dlg.querySelector("#libp").value }); say(`Added to ${r.pub.name}`); return;
      }
      if (!(await askData("libsend", { pick: pk.join(","), mode: k }, null, k === "pdf" ? "Build" : k === "wormhole" ? "Build and upload" : "Build and send"))) return;
      await post("/api/library/send", { pick: pk, mode: k, layout: dlg.querySelector("[name=liblay]:checked").value, dossiers: k === "dossier" ? [dlg.querySelector("#libd").value] : [] });
      say("Building: the progress shows at the top of the page."); libPoll();
    } catch (er) { say(er.message); }
  });
  dlg.querySelectorAll("[data-libed]").forEach(c => c.onchange = async () => {
    if (c.dataset.libed === "online" && c.checked && !(await ipNotice("piqb"))) { c.checked = false; return; }
    try { d.editions = await post("/api/library/editions", { [c.dataset.libed]: c.checked }); say("Saved"); } catch (er) { c.checked = !c.checked; say(er.message); } });
  dlg.querySelectorAll("[data-libout]").forEach(b => b.onclick = async () => {
    try { await post("/api/library/topub", { pick: ["all"], pub: b.dataset.libout, on: false }); b.closest(".row").remove(); say("Taken out"); } catch (er) { say(er.message); } });
}
