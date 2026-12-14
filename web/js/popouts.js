/* ================= Pop-outs: a country, theater, command or event in a window of its own ================= */
// Pop out puts it in a small window over the page: drag its title bar to move it, its corner to resize it, – to
// tuck it into the strip along the bottom, ✕ to close. Each has the same tabs, each tab its own filters. The
// windows stay through page changes and are kept on this device. On a phone they sit in a row along the bottom,
// one at a time, swiped between.
const POP_TABS = [["overview", "Overview"], ["events", "Events"], ["articles", "Articles"], ["incidents", "Incidents"], ["forces", "Counts"], ["casualties", "Casualties"], ["balance", "Balance"], ["adiz", "ADIZ"], ["signals", "24h"], ["data", "Data"]];
// Pages that only show now (a Compare column at another time has no ADIZ page).
const POP_NOW_ONLY = new Set(["adiz", "signals"]);
const POP_MAX = 16;
const POP = { list: [], data: {}, z: 40, save: 0, cmp: { tab: "overview", q: "" }, cache: {} };
const popKey = p => `${p.kind}|${p.key}`;
const popPhone = () => matchMedia("(max-width: 760px)").matches;
function popStore() { clearTimeout(POP.save); POP.save = setTimeout(() => { try { localStorage.setItem("piquet.pops", JSON.stringify(POP.list.map(({ id, kind, key, title, tab, f, x, y, w, h, min, linked, when, bar, fold, bh, fopen }) => ({ id, kind, key, title, tab, f, x, y, w, h, min, linked, when, bar, fold, bh, fopen })))); } catch (_) {} }, 300); }
function popRoot() {
  let r = document.getElementById("pops");
  if (!r) { r = document.createElement("div"); r.id = "pops"; document.body.appendChild(r);
    const d = document.createElement("div"); d.id = "popdock"; d.className = "popdock"; document.body.appendChild(d); }
  return r;
}
// Pop out: a second press on one already out brings it forward instead of opening it twice.
async function popOut(kind, key, title, bar) {
  const have = POP.list.find(p => p.kind === kind && p.key === key);
  if (have) { if (bar) { sbPop(have, bar); return; } have.min = false; popDraw(have); popFront(have); popDock(); popStore(); return; }
  if (POP.list.length >= POP_MAX) { toast(`Up to ${POP_MAX} pop-outs. Close one first.`); return; }
  // Beside the last one when it fits, so two can be read side by side; else a step down and across.
  const i = POP.list.length, last = POP.list.filter(q => !q.min).pop(), w = Math.min(420, innerWidth - 16), h = Math.min(480, innerHeight - 100);
  let x = 60, y = 90;
  if (last) { x = last.x + last.w + 12; y = last.y; if (x + w > innerWidth - 8) { x = 60 + (i % 6) * 32; y = 90 + (i % 6) * 32; } }
  const p = { id: "po" + Date.now().toString(36), kind, key, title: title || key, tab: "overview", f: {}, x, y, w, h, min: false, bar: bar ? "R" : null };
  if (bar && typeof SB !== "undefined") { SB.col.R = false; sbStore(); }
  POP.list.push(p); await popLoad(p); popStore(); if (p.bar) sbDraw();
}
async function popLoad(p) {
  popDraw(p);
  try { POP.data[p.id] = await api(`/api/popout?kind=${encodeURIComponent(p.kind)}&key=${encodeURIComponent(p.key)}`); p.title = POP.data[p.id].title; }
  catch (e) { POP.data[p.id] = { error: e.message }; }
  popDraw(p); popDock();
}
function popEl(p) { return document.getElementById(p.id); }
function popFront(p) { const el = popEl(p); if (el) el.style.zIndex = ++POP.z; }
function popDraw(p) {
  const R = popRoot(); let el = popEl(p);
  if (!el) { el = document.createElement("section"); el.id = p.id; el.className = "popw"; el.setAttribute("aria-label", p.title); R.appendChild(el); popWire(p, el); if (p.bar && typeof sbDraw === "function") setTimeout(sbDraw, 0); }
  el.hidden = !!p.min; el.classList.toggle("inbar", !!p.bar); el.classList.remove("tuck");
  if (p.bar) Object.assign(el.style, { left: "", top: "", width: "", height: "" });
  else if (!popPhone()) {
    // Never larger than the window, and wholly inside it (a size kept from a bigger screen is cut down to this one).
    const w = Math.min(p.w, innerWidth - 16), h = Math.min(p.h, innerHeight - 16);
    Object.assign(el.style, { left: Math.max(0, Math.min(innerWidth - w - 8, p.x)) + "px", top: Math.max(0, Math.min(innerHeight - h - 8, p.y)) + "px", width: w + "px", height: h + "px" });
  }
  else Object.assign(el.style, { left: "", top: "", width: "", height: "" });
  const D = POP.data[p.id], open = POP.list.filter(q => !q.min), at = open.indexOf(p);
  // On a phone the open ones sit in a row to swipe: which one this is of how many.
  const of = popPhone() && open.length > 1 && at >= 0 ? ` · ${at + 1} of ${open.length}` : "";
  el.innerHTML = `<header class="poph"><span class="pott"><b>${esc(D && D.title || p.title)}</b><small>${esc(D && D.sub || p.kind)}${of}</small></span><button type="button" class="ghost small potog" data-ctog aria-label="Show the tabs" title="Tabs">☰</button><button type="button" class="small${p.linked ? " on" : ""}" data-polink aria-pressed="${!!p.linked}">Link</button>${p.bar ? `<button type="button" class="ghost small" data-pofold aria-label="${p.fold ? "Open" : "Fold"}" title="${p.fold ? "Open" : "Fold to its title"}">${p.fold ? "▸" : "▾"}</button><button type="button" class="ghost small" data-pofloat aria-label="Float over the page">Float</button>` : `<button type="button" class="ghost small" data-pobar="R" title="Send to the right bar">Right bar</button><button type="button" class="ghost small" data-pomin aria-label="Tuck away">–</button>`}<button type="button" class="ghost small" data-pox aria-label="Close">✕</button></header>
    ${!D ? `<div class="pobody">${typeof loaderHtml === "function" ? loaderHtml() : ""}</div>` : D.error ? `<div class="pobody"><p class="small err">${esc(D.error)}</p></div>` :
    p.bar && p.fold ? "" : `${popPages(p, D)}${popFilters(p, D)}<div class="pobody">${popList(p, D)}</div>`}`;
  el.classList.toggle("fold", !!(p.bar && p.fold));
  if (p.bar && p.bh && !p.fold) el.style.height = p.bh + "px"; else if (p.bar) el.style.height = "";
}
// The pop-out's pages as buttons, each with how many it holds, ‹ and › to step through them (the arrow keys too).
function popPages(p, D) {
  if (p.bar) {
    const c = k => k === "overview" ? "" : k === "signals" ? (D.signals ? D.signals.signals.length : 0) : k === "balance" ? (D.balance_on === false ? "" : (D.balance || []).length) : (D[k] || []).length;
    return `<div class="popsel"><select data-popage aria-label="Page">${POP_TABS.map(([k, t]) => `<option value="${k}"${p.tab === k ? " selected" : ""}>${t}${c(k) !== "" ? ` (${n(c(k))})` : ""}</option>`).join("")}</select>
      ${p.tab !== "overview" && p.tab !== "signals" ? `<button type="button" class="ghost small${p.fopen ? " on" : ""}" data-pofilt aria-pressed="${!!p.fopen}">Filter</button>` : ""}</div>`;
  }
  const at = POP_TABS.findIndex(([k]) => k === p.tab), cnt = k => k === "overview" ? "" : k === "signals" ? (D.signals ? D.signals.signals.length : 0) : k === "balance" ? (D.balance_on === false ? "" : (D.balance || []).length) : (D[k] || []).length;
  return `<nav class="popages" aria-label="Pages"><button type="button" class="ghost small pgstep" data-postep="-1" aria-label="Previous page"${at <= 0 ? " disabled" : ""}>‹</button>
    <div class="pggrid">${POP_TABS.map(([k, t]) => { const c = cnt(k);
      return `<button type="button" data-potab="${k}" class="pgb${p.tab === k ? " cur" : ""}${c === 0 ? " empty" : ""}"${p.tab === k ? ' aria-current="page"' : ""}><span>${t}</span>${c !== "" ? `<b>${n(c)}</b>` : ""}</button>`; }).join("")}</div>
    <button type="button" class="ghost small pgstep" data-postep="1" aria-label="Next page"${at >= POP_TABS.length - 1 ? " disabled" : ""}>›</button></nav>`;
}
// Each tab's own filters: words, and a pick that suits it (kind, outlet, level, side, official or estimate).
function popFilters(p, D) {
  if (p.tab === "overview" || p.tab === "signals" || (p.bar && !p.fopen)) return "";
  const f = p.f[p.tab] || {}, rows = D[p.tab] || [], uniq = k => [...new Set(rows.map(x => x[k]).filter(Boolean))].sort();
  const pick = (k, label, opts) => opts.length > 1 ? `<select data-pof="${k}" aria-label="${label}"><option value="">${label}</option>${opts.map(([v, t]) => `<option value="${esc(v)}"${f[k] === v ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>` : "";
  let extra = "";
  if (p.tab === "events") extra = pick("level", "Any level", uniq("level").map(v => [v, v[0] + v.slice(1).toLowerCase()])) + pick("source", "Any outlet", uniq("source").map(v => [v, v]));
  else if (p.tab === "articles") extra = pick("source", "Any outlet", uniq("source").map(v => [v, v]));
  else if (p.tab === "forces") extra = pick("side", "Here and abroad", [["here", "Here"], ["abroad", "Abroad"]]) + pick("kind", "Any kind", uniq("kind").map(v => [v, v])) + pick("off", "Official and estimates", [["1", "Official"], ["0", "Estimates"]]);
  else if (p.tab === "balance") extra = pick("group", "Every part", uniq("group").map(v => [v, v]));
  else if (p.tab === "incidents") extra = pick("kind", "Any kind", [...new Map(rows.map(x => [x.kind, x.label])).entries()]) + pick("src", "Any source", uniq("src").map(v => [v, v]));
  else extra = pick("source", "Any outlet", uniq("source").map(v => [v, v]));
  return `<div class="row pofilt"><input type="search" data-pof="q" value="${esc(f.q || "")}" placeholder="Search" aria-label="Search this tab">${extra}</div>`;
}
const popWhen = ts => ts ? new Date(ts * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
function popRows(p, D) {
  const f = p.f[p.tab] || {}, q = (f.q || "").toLowerCase();
  return (D[p.tab] || []).filter(x => (!q || JSON.stringify(x).toLowerCase().includes(q)) && (!f.level || x.level === f.level) && (!f.source || x.source === f.source)
    && (!f.group || x.group === f.group) && (!f.side || x.side === f.side) && (!f.kind || x.kind === f.kind) && (!f.src || x.src === f.src) && (!f.off || String(+!!x.official) === f.off));
}
function popList(p, D) {
  if (p.tab === "overview") return `<dl class="podl">${D.overview.map(o => `<dt>${esc(o.label)}</dt><dd>${esc(typeof o.value === "number" ? n(o.value) : o.value)}</dd>`).join("")}</dl>${D.own && typeof mzOwnForces === "function" ? mzOwnForces(D.own) : ""}`;
  if (p.tab === "balance" && D.balance_on === false && !(D.balance || []).length) return balUnfilled();
  if (p.tab === "signals") return D.signals ? sigTable(D.signals, "h4") : `<p class="small muted">Kept for a theater, command or country.</p>`;
  if (p.tab === "adiz") return popAdiz(popRows(p, D), (D.adiz || []).length) + (D.adiz_missing || []).map(x => `<p class="small muted"><b>Not drawn:</b> ${esc(x.name)}. ${esc(x.why)}</p>`).join("");
  const rows = popRows(p, D);
  if (!rows.length) return `<p class="small muted">${(D[p.tab] || []).length ? "Nothing matches." : "Nothing here."}</p>`;
  const L = {
    events: x => `<div class="li" data-poev="${esc(x.id)}" role="button" tabindex="0"><span class="dot ${esc(x.level)}"></span> <span class="lt">${esc(x.headline)}</span><div class="lm">${esc([x.source, x.n > 1 ? `${x.n} outlets` : "", popWhen(x.ts)].filter(Boolean).join(" · "))}</div></div>`,
    articles: x => `<div class="li"><a class="lt" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title || x.url)}</a><div class="lm">${esc([x.source, popWhen(x.ts)].filter(Boolean).join(" · "))}</div></div>`,
    forces: x => depRow(x),
    incidents: x => `<div class="li"><span class="lt">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.headline)}</a>` : esc(x.headline)}</span><div class="lm">${esc([popWhen(x.ts), x.label, x.place, x.src].filter(Boolean).join(" · "))}</div>${popUcdp(x)}</div>`,
    balance: x => `<div class="li"><span class="lt">${esc(x.label)} <b>${balLink(x.text, x.proof)}</b>${typeof cntRowSup === "function" ? cntRowSup(x) : balCites(x.cites)}</span>${x.spark && x.spark.length > 1 ? balSpark(x.spark) : ""}<div class="lm">${esc([x.note, x.src].filter(Boolean).join(" · "))}${x.how ? `<div class="small">${esc(x.how)}</div>` : ""}${(x.more || []).map(m => ` · ${balLink(m.text, m.proof)}`).join("")}${balProof(x.proof)}</div>${balDeals(x)}</div>`,
    fig: x => `<div class="li" data-poev="${esc(x.event)}" role="button" tabindex="0"><span class="lt"><b>${esc(x.figure)}</b></span><div class="lm">${esc([x.kind === "news" ? "news estimate" : x.kind === "ucdp" ? "UCDP estimate" : "", x.source, x.headline, popWhen(x.ts)].filter(Boolean).join(" · "))}${x.url ? ` · <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">source</a>` : ""}</div></div>`,
  };
  const fn = L[p.tab] || L.fig, cap = 150;
  // The Balance tab's rows under their part's heading; where the figures come from at the foot.
  const one = p.tab === "balance" ? (x, i, a) => (!i || a[i - 1].group !== x.group ? `<h4 class="pobh">${esc(x.group)}</h4>` : "") + fn(x) : fn;
  const U = p.tab === "balance" && D.balance_un, un = U ? `<div class="row small"><button type="button" class="small" data-bun="${esc(U.country)}">${U.read ? "Read its UN Register report again" : "Read its UN Register report"}</button>${U.read && !U.n ? `<span class="muted">No holdings reported to the UN</span>` : ""}</div>` : "";
  const foot = un + (p.tab === "balance" && (D.balance_src || []).length ? `<p class="small faint">${D.balance_src.map(x => `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)}</a> (${esc(x.note)}, read ${esc(popWhen(x.read))}${x.file ? `, <a href="${esc(x.file)}" target="_blank" rel="noopener noreferrer">its file</a>` : ""}${(x.copies || []).map(c => `, <a href="${balCopy(c)}" target="_blank" rel="noopener noreferrer">Piquet's copy${x.copies.length > 1 ? ` (${esc(c)})` : ""}</a>`).join("")})`).join(" · ")}</p>` : "");
  const all = D[p.tab] || [], srcs = new Set(rows.map(x => x.source || x.src).filter(Boolean)).size, newest = Math.max(0, ...rows.map(x => +x.ts || 0));
  const word = { events: "events", articles: "articles", incidents: "incidents", forces: "counts", casualties: "figures", balance: "figures" }[p.tab] || "rows";
  const glance = tabSlim([{ v: n(rows.length) + (rows.length !== all.length ? `<small> / ${n(all.length)}</small>` : ""), l: word }, srcs && { v: n(srcs), l: srcs === 1 ? "source" : "sources" }, newest && { v: esc(popWhen(newest)), l: "newest" }]);
  return `${glance}${p.tab === "balance" && D.balance_on === false ? balUnfilled() : ""}<div class="list">${rows.slice(0, cap).map(one).join("")}</div>${foot}${rows.length > cap ? `<p class="small muted">${n(rows.length - cap)} more: narrow it with the search.</p>` : ""}`;
}
// The ADIZ page: each zone with what it covers, its altitudes and hours, what the rule asks of aircraft, its boundary
// as the law words it, and its sources.
function popAdiz(rows, all) {
  if (!rows.length) return `<p class="small muted">${all ? "Nothing matches." : "No ADIZ Piquet holds reaches here."}</p>`;
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`, C = z => z.covers || {};
  return rows.map(z => `<article class="adzc"><h4><span class="adzk">ADIZ</span> ${esc(z.name)}</h4>
    <div class="small muted">${z.us || z.own ? `Declared by ${z.us ? "the United States" : esc(z.claimant)} · ${z.law_url ? a(z.law_url, z.law) : esc(z.law)}` : `Declared by ${esc(z.claimant)} · ${esc(z.governs)}`}</div>
    <dl class="podl adzdl">
      <dt>Covers</dt><dd>${[C(z).seas && C(z).seas.length ? `Seas: ${esc(C(z).seas.join(", "))}` : "", C(z).countries && C(z).countries.length ? `Countries: ${esc(C(z).countries.join(", "))}` : "",
        C(z).cities && C(z).cities.length ? `Largest cities in it: ${esc(C(z).cities.join(", "))}` : ""].filter(Boolean).join("<br>") || "Open water and coast; no country's middle or listed city lies in it"}</dd>
      <dt>Size</dt><dd>${C(z).km2 ? `About ${n(C(z).km2)} km²` : ""}${C(z).span ? `<div class="small muted">${esc(C(z).span)}</div>` : ""}</dd>
      <dt>Altitudes</dt><dd>${esc(z.alt)}</dd>
      <dt>Hours</dt><dd>${esc(z.hours || "Not given")}</dd>
      <dt>Aircraft must</dt><dd>${z.rules.length ? `<ul class="adzul">${z.rules.map(r => `<li>${esc(r.text)} <span class="small">${r.refs.map(x => a(x.url, "§ " + x.sec)).join(", ")}</span></li>`).join("")}</ul>` : `Not in Piquet's sources: ${esc(z.claimant)}'s own publication sets it`}</dd>
      <dt>${z.own ? "Authority" : "Air defence"}</dt><dd${!z.defence_info && /^Not /.test(z.defence) ? ' class="muted"' : ""}>${z.defence_info ? adzDef(z.defence_info, a) : esc(z.defence)}</dd>
    </dl>
    ${z.boundary ? `<details class="adzb"><summary>Boundary, as ${z.own ? "its publication gives it" : "the law words it"}</summary><p class="small">${esc(z.boundary)}</p>${(z.approx || []).map(x => `<p class="small muted">${esc(x)}</p>`).join("")}</details>` : ""}
    <p class="small faint">${z.sources.map(x => a(x.url, x.name)).join(" · ")}</p></article>`).join("");
}
// Who watches a zone: its NORAD region, what it does in the page's words, its equipment, and the archived copy it was
// read from, with that copy's date and how long before today it was made.
function adzDef(d, a) {
  return `<b>${esc(d.region)}</b>, ${esc(d.hq)}<div class="small">${esc(d.watch)}</div>
    ${(d.equipment || []).length ? `<ul class="adzul">${d.equipment.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    <div class="small muted">${a(d.archive_url, d.offset)}${d.text_older ? `. ${esc(d.text_older)}` : ""}${d.newer ? `. ${a(d.newer_url, d.newer)}` : ""} · ${a(d.page, "NORAD's page")}</div>`;
}
function popWire(p, el) {
  el.tabIndex = -1;
  el.addEventListener("keydown", e => { if ((e.key !== "ArrowLeft" && e.key !== "ArrowRight") || e.target.closest("input,select,textarea")) return;
    const at = POP_TABS.findIndex(([k]) => k === p.tab), to = POP_TABS[at + (e.key === "ArrowRight" ? 1 : -1)]; if (!to) return;
    e.preventDefault(); p.tab = to[0]; popDraw(p); popStore(); const b = el.querySelector(".pgb.cur"); if (b) b.focus(); });
  el.addEventListener("pointerdown", () => popFront(p));
  el.addEventListener("click", e => {
    const t = e.target.closest("button,[data-poev]"); if (!t) return;
    if (t.matches("[data-bfill]")) { balFill(); return; }
    if (t.dataset.bun) { balUn(t.dataset.bun, p); return; }
    if (t.matches("[data-pox]")) { POP.list = POP.list.filter(x => x !== p); delete POP.data[p.id]; el.remove(); popDock(); popStore(); if (typeof sbDraw === "function") sbDraw(); return; }
    if (t.dataset.pobar) { sbPop(p, t.dataset.pobar); return; }
    if (t.matches("[data-pofold]")) { p.fold = !p.fold; popDraw(p); popStore(); return; }
    if (t.matches("[data-pofilt]")) { p.fopen = !p.fopen; popDraw(p); popStore(); return; }
    if (t.matches("[data-pofloat]")) { sbPop(p, null); popFront(p); return; }
    if (t.matches("[data-polink]")) { p.linked = !p.linked; t.classList.toggle("on", p.linked); t.setAttribute("aria-pressed", p.linked); popDock(); popStore(); if (p.bar && typeof sbDraw === "function") sbDraw(); return; }
    if (t.matches("[data-pomin]")) { p.min = true; el.hidden = true; popDock(); popStore(); return; }
    if (t.dataset.potab) { p.tab = t.dataset.potab; popDraw(p); popStore(); return; }
    if (t.dataset.postep) { const to = POP_TABS[POP_TABS.findIndex(([k]) => k === p.tab) + +t.dataset.postep]; if (to) { p.tab = to[0]; popDraw(p); popStore(); } return; }
    if (t.dataset.poev && typeof openEvent === "function") openEvent(t.dataset.poev);
  });
  el.addEventListener("change", e => { if (!e.target.matches("[data-popage]")) return; p.tab = e.target.value; popDraw(p); popStore(); });
  el.addEventListener("input", e => { const k = e.target.dataset.pof; if (!k) return; p.f[p.tab] = { ...(p.f[p.tab] || {}), [k]: e.target.value };
    const D = POP.data[p.id], b = el.querySelector(".pobody"); if (D && b) b.innerHTML = popList(p, D); popStore(); });
  // The title bar drags it; the corner (CSS resize) sizes it, kept when let go.
  let drag = null;
  el.addEventListener("pointerdown", e => { const h = e.target.closest(".poph"); if (!h || e.target.closest("button") || popPhone() || p.bar) return;
    drag = { x: e.clientX - p.x, y: e.clientY - p.y, id: e.pointerId }; h.setPointerCapture(e.pointerId); e.preventDefault(); });
  el.addEventListener("pointermove", e => { if (!drag || e.pointerId !== drag.id) return;
    p.x = Math.max(0, Math.min(innerWidth - 120, e.clientX - drag.x)); p.y = Math.max(0, Math.min(innerHeight - 40, e.clientY - drag.y)); el.style.left = p.x + "px"; el.style.top = p.y + "px"; });
  el.addEventListener("pointerup", () => { if (drag) { drag = null; popStore(); } });
  if (window.ResizeObserver) new ResizeObserver(() => { if (p.bar) { if (!p.fold && el.offsetHeight > 60 && Math.abs(el.offsetHeight - (p.bh || 0)) > 4) { p.bh = Math.round(el.offsetHeight); popStore(); } return; }
    if (popPhone() || el.hidden) return; const w = Math.round(el.offsetWidth), h = Math.round(el.offsetHeight);
    if (w && h && (w !== p.w || h !== p.h)) { p.w = w; p.h = h; popStore(); } }).observe(el);
}
// The strip along the bottom: one chip for each pop-out tucked away; tap to bring it back.
function popDock() {
  popRoot(); if (popPhone()) POP.list.forEach(p => { if (!p.min && POP.data[p.id] && popEl(p)) { const s_ = popEl(p).querySelector(".pott small"), open = POP.list.filter(q => !q.min), at = open.indexOf(p);
    if (s_) s_.textContent = (POP.data[p.id].sub || p.kind) + (open.length > 1 ? ` · ${at + 1} of ${open.length}` : ""); } }); const d = document.getElementById("popdock"), mins = POP.list.filter(p => p.min);
  const linked = POP.list.filter(p => p.linked);
  d.hidden = !mins.length && linked.length < 2; document.body.classList.toggle("popsopen", POP.list.some(p => !p.min && !p.bar));
  d.innerHTML = (linked.length >= 2 ? `<button type="button" class="small primary" data-pocmp>Compare ${linked.length}</button>` : "")
    + mins.map(p => `<button type="button" class="small" data-pore="${esc(p.id)}">${esc(p.title)}</button>`).join("");
  const cb = d.querySelector("[data-pocmp]"); if (cb) cb.onclick = popCompare;
  d.querySelectorAll("[data-pore]").forEach(b => b.onclick = () => { const p = POP.list.find(x => x.id === b.dataset.pore); if (p) { p.min = false; popDraw(p); popFront(p); popDock(); popStore(); } });
}
/* ---------------- compare ---------------- */
// The linked pop-outs side by side (stacked on a phone), on one tab with one search, each column at its own time:
// now, a month, a year or a span ("today" against "2025"). Each differs from the first column where it is marked:
// a number up or down, a row the first column lacks. A past column reads what Piquet kept then and says what it
// does not hold.
const POP_WHEN = [["now", "Now"], ["month", "A month"], ["year", "A year"], ["span", "Dates"]];
const POP_HELD = { events: ["briefs", "briefs"], articles: ["articles", "articles"], incidents: ["incidents", "incidents"], forces: ["forces", "force counts"], casualties: ["briefs", "briefs"], data: ["briefs", "briefs"] };
function popRange(w) {
  w = w || {}; const pad = x => String(x).padStart(2, "0");
  if (w.mode === "month" && /^\d{4}-\d{2}$/.test(w.month || "")) { const [y, m] = w.month.split("-").map(Number), last = new Date(y, m, 0).getDate(); return [`${w.month}-01`, `${w.month}-${pad(last)}`]; }
  if (w.mode === "year" && /^\d{4}$/.test(w.year || "")) return [`${w.year}-01-01`, `${w.year}-12-31`];
  if (w.mode === "span" && w.from && w.to && w.from <= w.to) return [w.from, w.to];
  return null;
}
async function popColData(p) {
  const r = popRange(p.when), k = `${p.kind}|${p.key}|${r ? r.join("|") : "now"}`;
  if (!POP.cache[k]) POP.cache[k] = api(`/api/popout?kind=${encodeURIComponent(p.kind)}&key=${encodeURIComponent(p.key)}${r ? `&from=${r[0]}&to=${r[1]}` : ""}`).catch(e => ({ error: e.message }));
  return POP.cache[k];
}
// An incident beside its match: a UCDP event lists the reports of the same place and day; a report carries UCDP's estimate.
const popUcdp = x => [...(x.also || []).map(a => `<div class="small">Also reported: ${a.url ? `<a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.headline)}</a>` : esc(a.headline)} <span class="muted">${esc(a.src)}</span></div>`),
  ...(x.match || []).map(m => `<div class="small">UCDP: <a href="${esc(m.url)}" target="_blank" rel="noopener noreferrer">${n(m.best)} killed${m.low !== m.high ? ` (${n(m.low)} to ${n(m.high)})` : ""}</a> <span class="muted">${esc(m.violence)}, ${esc(m.date)}, release ${esc(m.release)}</span></div>`)].join("");
const POP_KEY = { balance: x => x.key, events: x => x.id || x.headline, articles: x => x.url, forces: x => `${x.force}|${x.where}|${x.kind}|${x.unit}`, incidents: x => x.id, casualties: x => x.figure, data: x => x.figure };
async function popCompare() {
  let C = document.getElementById("popcmp");
  if (!C) { C = document.createElement("section"); C.id = "popcmp"; C.className = "popcmp"; C.setAttribute("aria-label", "Compare"); document.body.appendChild(C);
    C.addEventListener("click", e => { const ev = e.target.closest("[data-poev]"); if (ev && typeof openEvent === "function") { C.hidden = true; openEvent(ev.dataset.poev); return; }
      const t = e.target.closest("button"); if (!t) return;
      if (t.matches("[data-pcx]")) { C.hidden = true; return; }
      if (t.matches("[data-bfill]")) { balFill(); return; }
      if (t.matches("[data-pcfill]")) { popFill(POP.list.find(x => x.id === t.closest("[data-pcol]").dataset.pcol)); return; }
      if (t.matches("[data-pcstop]")) { post("/api/pastscan/stop", {}).catch(e => toast(e.message)); return; }
      if (t.dataset.pctab) { POP.cmp.tab = t.dataset.pctab; popCmpDraw(); } });
    C.addEventListener("input", e => { const t = e.target;
      if (t.matches("[data-pcq]")) { POP.cmp.q = t.value; popCmpDraw(true); return; }
      const p = POP.list.find(x => x.id === t.closest("[data-pcol]")?.dataset.pcol); if (!p || !t.dataset.pcw) return;
      // A new mode redraws its column's controls; a date or a year only fetches and redraws the lists, keeping your place.
      p.when = { ...(p.when || { mode: "now" }), [t.dataset.pcw]: t.value }; popStore(); popCmpDraw(t.dataset.pcw !== "mode"); }); }
  C.hidden = false; popCmpDraw();
}
// Fill this time: its estimate first; then it runs in the background, its progress in the column, and the
// columns are drawn again with what it found.
async function popFill(p) {
  const r = p && popRange(p.when); if (!r) return;
  if (!await askData("pastscan", { kind: p.kind, key: p.key, from: r[0], to: r[1] }, null, "Fill")) return;
  try { await post("/api/pastscan/start", { kind: p.kind, key: p.key, from: r[0], to: r[1] }); } catch (e) { toast(e.message); return; }
  POP.fill = p.id; popFillPoll();
}
async function popFillPoll() {
  clearTimeout(POP.fillT); let st;
  try { st = await api("/api/pastscan"); } catch (_) { return; }
  const box = document.querySelector(`#popcmp [data-pcol="${POP.fill}"] .pcfst`);
  if (box) box.innerHTML = st.run ? `${n(st.done || 0)} of ${n(st.total || 0)} · ${n(st.found || 0)} found <button type="button" class="small ghost" data-pcstop>Stop</button>`
    : st.state === "failed" ? `<span class="err">${esc(st.msg || "Failed")}</span>` : `${st.state === "stopped" ? "Stopped" : "Filled"}: ${n(st.found || 0)} found${st.state === "stopped" && st.msg && st.msg !== "Stopped by you." ? ` <span class="muted">${esc(st.msg)}</span>` : ""}`;
  if (st.run) { POP.fillT = setTimeout(popFillPoll, 3000); return; }
  POP.cache = {}; if (!document.getElementById("popcmp").hidden) await popCmpDraw(true);
  const b2 = document.querySelector(`#popcmp [data-pcol="${POP.fill}"] .pcfst`); if (b2 && box) b2.innerHTML = box.innerHTML;
}
async function popCmpDraw(keepQ) {
  const C = document.getElementById("popcmp"), cols = POP.list.filter(p => p.linked), T = POP.cmp.tab, yr = new Date().getFullYear();
  if (!keepQ || !C.querySelector(".pcgrid")) {
    C.innerHTML = `<header class="dlg-h pch"><h2>Compare</h2><span class="spacer"></span><button type="button" class="ghost" data-pcx aria-label="Close">✕</button></header>
      <div class="tabstrip pctabs">${POP_TABS.filter(([k]) => !POP_NOW_ONLY.has(k)).map(([k, t]) => `<button type="button" data-pctab="${k}"${T === k ? ' class="cur" aria-pressed="true"' : ""}>${t}</button>`).join("")}</div>
      ${T !== "overview" ? `<div class="row pcq"><input type="search" data-pcq value="${esc(POP.cmp.q)}" placeholder="Search every column" aria-label="Search every column"></div>` : ""}
      <div class="pcgrid" style="--n:${cols.length}">${cols.map(p => { const w = p.when || { mode: "now" };
        return `<div class="pcol" data-pcol="${esc(p.id)}"><div class="pcolh"><b>${esc(p.title)}</b><small class="muted">${esc((POP.data[p.id] || {}).sub || p.kind)}</small>
          <div class="row pcwhen"><select data-pcw="mode" aria-label="When">${POP_WHEN.map(([k, t]) => `<option value="${k}"${w.mode === k ? " selected" : ""}>${t}</option>`).join("")}</select>
          ${w.mode === "month" ? `<input type="month" data-pcw="month" value="${esc(w.month || "")}" aria-label="Month">` : ""}
          ${w.mode === "year" ? `<select data-pcw="year" aria-label="Year"><option value="">Year</option>${Array.from({ length: 12 }, (_, i) => yr - i).map(y => `<option${String(y) === w.year ? " selected" : ""}>${y}</option>`).join("")}</select>` : ""}
          ${w.mode === "span" ? `<input type="date" data-pcw="from" value="${esc(w.from || "")}" aria-label="From"><input type="date" data-pcw="to" value="${esc(w.to || "")}" aria-label="To">` : ""}</div>
          ${popRange(w) && p.kind !== "event" ? `<div class="row pcfill"><button type="button" class="small" data-pcfill>Fill this time</button><span class="small muted pcfst"></span></div>` : ""}</div>
          <div class="pcb">${typeof loaderHtml === "function" ? loaderHtml() : ""}</div></div>`; }).join("")}</div>`;
  }
  // Fill this time shows once a column has a whole month, year or span, whichever control finished it.
  cols.forEach(p => { const h = C.querySelector(`[data-pcol="${p.id}"] .pcolh`), f = h && h.querySelector(".pcfill"), ok = popRange(p.when) && p.kind !== "event";
    if (h && ok && !f) h.insertAdjacentHTML("beforeend", `<div class="row pcfill"><button type="button" class="small" data-pcfill>Fill this time</button><span class="small muted pcfst"></span></div>`);
    else if (f && !ok) f.remove(); });
  const D = await Promise.all(cols.map(popColData));
  if (POP.cmp.tab !== T) return;
  const first = D[0] && !D[0].error ? D[0] : null, q = (POP.cmp.q || "").toLowerCase();
  cols.forEach((p, i) => { const box = C.querySelector(`[data-pcol="${p.id}"] .pcb`); if (box) box.innerHTML = popCmpCol(p, D[i], i ? first : null, T, q); });
}
function popCmpCol(p, D, first, T, q) {
  if (!D || D.error) return `<p class="small err">${esc(D ? D.error : "")}</p>`;
  const r = popRange(p.when);
  if (T === "overview") { const base = first ? Object.fromEntries(first.overview.map(o => [o.label, o.value])) : {};
    return `<dl class="podl">${D.overview.map(o => { const b = base[o.label], d = typeof o.value === "number" && typeof b === "number" ? o.value - b : null;
      return `<dt>${esc(o.label)}</dt><dd>${esc(typeof o.value === "number" ? n(o.value) : o.value)}${d ? ` <span class="pcd ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : "−"}${n(Math.abs(d))}</span>` : ""}</dd>`; }).join("")}</dl>`; }
  if (T === "balance" && D.balance_on === false && !(D.balance || []).length) return balUnfilled();
  const key = POP_KEY[T] || (x => JSON.stringify(x)), had = first ? new Map((first[T] || []).map(x => [key(x), x])) : null;
  const rows = (D[T] || []).filter(x => !q || JSON.stringify(x).toLowerCase().includes(q));
  if (!rows.length) {
    const [hk, hl] = POP_HELD[T] || [], since = D.held && D.held[hk], sinceTs = typeof since === "number" ? since * 1000 : since ? Date.parse(since) : 0;
    const gap = r && sinceTs && Date.parse(r[1]) < sinceTs;
    const from = sinceTs ? ` Piquet holds ${hl} from ${esc(new Date(sinceTs).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }))}.` : "";
    return `<p class="small muted">${(D[T] || []).length ? "Nothing matches." : gap ? `Nothing stored for then.${from}` : r ? `None kept for then.${from}` : "Nothing here."}</p>`; }
  const fake = { tab: T, f: {} };
  return `<p class="small muted">${n(rows.length)}${first ? ` · ${n(rows.filter(x => !had.has(key(x))).length)} not in the first column` : ""}</p>`
    + popList(fake, { [T]: rows }).split('<div class="li"').map((chunk, i) => {
      if (!i || !first) return chunk; const x = rows[i - 1], old = x && had.get(key(x)); let mark = "";
      if (!old) mark = ' data-pnew="1"';
      else if (T === "balance" && x.num != null && old.num && x.num !== old.num) { const d = (x.num / old.num - 1) * 100; if (Math.abs(d) >= 0.05) chunk = chunk.replace(/<\/b>/, `</b> <span class="pcd ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : "−"}${Math.abs(d).toFixed(1)}%</span>`); }
      else if (T === "forces" && (x.count || 0) !== (old.count || 0)) { const d = (x.count || 0) - (old.count || 0); chunk = chunk.replace(/<\/b>/, `</b> <span class="pcd ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : "−"}${n(Math.abs(d))}</span>`); }
      return mark + chunk; }).join('<div class="li"');
}
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest("[data-pop]"); if (!b) return; e.preventDefault();
  const [kind, key, title] = b.dataset.pop.split("|"); popOut(kind, key, title); });
addEventListener("resize", () => POP.list.forEach(p => { if (!p.min && !p.bar) popDraw(p); }));
// Back as they were on this device.
(() => { let saved = []; try { saved = JSON.parse(localStorage.getItem("piquet.pops") || "[]"); } catch (_) {}
  POP.list = (Array.isArray(saved) ? saved : []).filter(p => p && p.kind && p.key).slice(0, POP_MAX).map(p => ({ tab: "overview", f: {}, x: 60, y: 90, w: 420, h: 480, ...p, bar: p.bar ? "R" : null }));
  POP.list.forEach(p => popLoad(p)); popDock(); })();

/* ---------------- the military balance ---------------- */
// Not filled yet: one button, its estimate first. Read in the background; every pop-out loads again when done.
const balUnfilled = () => `<p class="small muted">Not filled yet.</p>${balLastRun(POP.balSt)}<div class="row small"><button type="button" class="small" data-bfill${POP.balSt && POP.balSt.run ? " disabled" : ""}>${POP.balSt && POP.balSt.run ? "Reading…" : "Fill the military balance"}</button><button type="button" class="small" data-bstop${POP.balSt && POP.balSt.run ? "" : " hidden"}>Stop</button><span class="muted" data-bfst>${balStepText(POP.balSt)}</span></div>`;
// How the last run ended, kept on the page (not only a toast) when it failed or was stopped.
const balLastRun = st => st && !st.run && (st.state === "failed" || st.state === "stopped" || (st.state === "done" && st.msg)) ?
  `<p class="small ${st.state === "failed" ? "err" : "muted"}" data-bflast>Last run ${st.state === "done" ? "finished with errors" : esc(st.state)}${st.at ? ` ${new Date(st.at * 1000).toLocaleString()}` : ""}${st.msg ? `: ${esc(st.msg)}` : ""}</p>` : "";
const balStepText = st => st && st.run && st.step ? `${st.step}${st.of ? `: ${n(st.done)} of ${n(st.of)}` : ""}` : "";
// While a fill runs, every Fill button says what it is reading.
function balShow(st) {
  POP.balSt = st;
  document.querySelectorAll("[data-bfill]").forEach(b => { b.disabled = !!st.run; b.textContent = st.run ? "Reading…" : "Fill the military balance"; });
  document.querySelectorAll("[data-bupd]").forEach(b => { b.disabled = !!st.run; b.textContent = st.run ? "Reading…" : "Update balance data"; });
  document.querySelectorAll("[data-bretry]").forEach(b => { b.hidden = !!st.run; });
  document.querySelectorAll("[data-bstop]").forEach(b => { b.hidden = !st.run; });
  document.querySelectorAll("[data-bfst]").forEach(x => { x.textContent = balStepText(st); });
}
document.addEventListener("click", async e => { const b = e.target.closest("[data-bstop]"); if (!b) return; e.preventDefault(); b.disabled = true;
  try { await post("/api/balance/stop", {}); } catch (err) { toast(err.message); } b.disabled = false; }, true);
// Fill, Update balance data, or (retry) Retry failed parts: each shows its estimate first.
async function balFill(retry) {
  if (!await askData("balance", retry ? { only: "failed" } : {}, null, retry ? "Retry" : (POP.balSt && POP.balSt.on) ? "Update" : "Fill")) return;
  try { await post("/api/balance/start", retry ? { only: "failed" } : {}); } catch (e) { toast(e.message); return; }
  toast(retry ? "Reading the failed parts again" : "Reading the military balance"); POP.balWatch = true; balPoll();
}
// A fill already running when the page opens: show it, and say when it ends.
setTimeout(async () => { try { const st = await api("/api/balance"); POP.balSt = st; if (st.run) { POP.balWatch = true; balPoll(); } } catch (_) {} }, 1500);
async function balPoll() {
  clearTimeout(POP.balT); let st;
  try { st = await api("/api/balance"); } catch (_) { return; }
  balShow(st);
  if (st.run) { POP.balT = setTimeout(balPoll, 3000); return; }
  if (!POP.balWatch) return;
  POP.balWatch = false;
  toast(st.state === "done" ? (st.msg ? `Military balance read, except ${st.msg}` : "Military balance read") : (st.msg || "Not read"));
  POP.cache = {}; POP.list.forEach(p => popLoad(p));
  document.dispatchEvent(new CustomEvent("piquet:balance"));
}
// A spending line: [[year, US$ m], ...], its first and last year under it.
function balSpark(pts) {
  const w = 132, h = 30, ys = pts.map(p => p[1]), lo = Math.min(...ys), hi = Math.max(...ys), sx = i => 2 + i * (w - 4) / (pts.length - 1), sy = v => h - 3 - (hi > lo ? (v - lo) / (hi - lo) : 0.5) * (h - 6);
  return `<svg class="bspark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="Spending ${pts[0][0]} to ${pts[pts.length - 1][0]}"><polyline fill="none" stroke="currentColor" stroke-width="1.6" points="${pts.map((p, i) => `${sx(i).toFixed(1)},${sy(p[1]).toFixed(1)}`).join(" ")}"/></svg><span class="small faint bsparky">${pts[0][0]} to ${pts[pts.length - 1][0]}</span>`;
}
// Every figure links to its source; where to look in it and Piquet's kept copy of what was read sit beside it.
const balCopy = name => `/api/balance/file?name=${encodeURIComponent(name)}`;
const balLink = (text, p) => p && p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer" title="${esc(p.how || "")}">${esc(text)}</a>` : esc(text);
const balProof = p => p && p.how ? `<div class="small faint">${esc(p.how)}${p.copy ? ` · <a href="${balCopy(p.copy)}" target="_blank" rel="noopener noreferrer">Piquet's copy</a>` : ""}${balArch(p)}</div>` : "";
// The archived copy that was read when the source itself refuses reads: its date and how many days before today.
const balArch = p => p && p.archive ? ` · <a href="${esc(p.archive)}" target="_blank" rel="noopener noreferrer">archived copy, ${esc(p.archived)}${p.archived_days != null ? ` (${n(p.archived_days)} days before today)` : ""}</a>` : "";
// A figure from more than one source: a number for each, linked to it, its words in the link's title.
function balCites(cites) {
  const seen = new Map(); (cites || []).forEach(c => { const k = c.url || c.title; if (k && !seen.has(k)) seen.set(k, c); });
  if (seen.size < 2) return "";
  return `<sup class="bcite">${[...seen.values()].map((c, i) => `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer" title="${esc([c.publisher, c.title, c.published || c.date, c.says].filter(Boolean).join(" · "))}">[${i + 1}]</a>`).join("")}</sup>`;
}
// The deals behind a total, each as SIPRI lists it, with its register and the copy it was read from.
const balDeals = x => (x.deals || []).length ? `<details class="bdeals"><summary>${x.fold ? esc(x.fold) : `${n(x.deals.length)}${x.n_deals > x.deals.length ? ` of ${n(x.n_deals)}` : ""} deal${x.n_deals === 1 ? "" : "s"}`}</summary><div class="list">${x.deals.map(d => `<div class="li"><span class="lt">${balLink(d.text, d.proof)}</span><div class="lm">${esc(d.detail)}${(d.links || []).length > 1 ? ` · ${d.links.map((u, i) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${i + 1}</a>`).join(" ")}` : ""}${balProof(d.proof)}</div></div>`).join("")}</div></details>` : "";
// One country's report to the UN Register, read when asked (its estimate first); its pop-out loads again after.
async function balUn(country, p) {
  if (!await askData("balance_un", { country }, null, "Read")) return;
  try { const r = await post("/api/balance/un", { country }); toast(r.n ? `${n(r.n)} figures from its UN Register reports` : "It has reported no holdings to the UN"); }
  catch (e) { toast(e.message); return; }
  POP.cache = {}; if (p) popLoad(p);
}

// The window changed size (a phone turned, a browser made smaller): every pop-out is fitted to it again.
addEventListener("resize", () => { clearTimeout(POP.fitT); POP.fitT = setTimeout(() => (POP.list || []).forEach(p => { if (!p.min) popDraw(p); }), 200); });
