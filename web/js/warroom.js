/* ================= war room ================= */
// The commands a theater falls under: a badge each, opening that command's tab.
const cfrBadges = cs => (cs || []).map(c => `<a class="cfrb ${esc((c.status || "").toLowerCase())}" href="${esc(c.url)}" target="_blank" rel="noopener noreferrer" title="${esc(`CFR Global Conflict Tracker: ${c.name}. Impact on U.S. interests: ${c.impact}`)}">CFR ${esc(c.status)}</a>`).join("");
const comBadges = cs => (cs || []).map(c => `<a class="combadge" href="#command=${esc(c.id)}" style="--cc:${esc(c.color || "#4A5568")}">${esc(c.short)}</a>`).join("");
let WAR = null;
function theaterCard(t, i) {
  const tr = t.trend == null ? "" : t.trend >= 1.3 ? `<span class="badge up">▲ ${t.trend}x reporting</span>` : t.trend <= .7 ? `<span class="badge">▼ ${t.trend}x reporting</span>` : `<span class="badge">steady</span>`;
  const lead = t.lead[0];
  return `<article class="card theater ${t.level || ""}" data-theater="${esc(t.id)}" tabindex="0" role="button" aria-label="${esc(t.name)}">
    <div class="c-top">${t.level ? `<span class="lv ${t.level}">${t.level}</span>` : '<span class="faint">quiet</span>'}<span class="kind">${esc(t.kind)}</span>${comBadges(t.commands)}${cfrBadges(t.cfr)}${tr}${t.last_seen ? `<span title="Latest report">${posted(t.last_seen)}</span>` : ""}${typeof i === "number" ? `<span class="spacer"></span>${pinBtns("war", t.id, t.pin, i)}` : ""}</div>
    ${lead ? pic({ id: lead.id, level: lead.level || t.level, url: lead.url }) : ""}<h3 class="c-hl">${flagRow(t.countries, 4)}${esc(t.name)}</h3>
    ${lead ? `<p class="lead">${lead.url ? `<a href="${esc(lead.url)}" target="_blank" rel="noopener noreferrer">${esc(lead.headline)}</a>` : esc(lead.headline)} <span class="faint">(${esc(lead.source)}${lead.posted ? ", " : ""}${posted(lead.posted)})</span></p>` : `<p class="lead faint">No reporting in the window.</p>`}
    ${t.figures.length ? `<div class="small up">${esc(t.figures[0].figure)} <span class="muted">(${esc(t.figures[0].source)})</span></div>` : ""}
    ${(t.tracks || [])[0] ? `<div class="small"><b>${esc(t.tracks[0].name)}${t.tracks[0].claims ? " (claim)" : ""}:</b> ${esc(t.tracks[0].title)} <span class="faint">${posted(t.tracks[0].ts)}</span></div>` : ""}
    ${battleLine(t.battle)}
    ${t.ucdp && t.ucdp.line ? `<div class="small">${esc(t.ucdp.line)}</div>` : ""}
    ${forcesLine(t.forces, t.id)}${gearLine(t.forces)}
    <div class="c-stats"><div class="st"><b>${n(t.n_events)}</b><span>events</span></div><div class="st"><b>${n(t.n_sources)}</b><span>outlets</span></div><div class="st"><b>${n(t.reports)}</b><span>reports</span></div>${t.cip && t.cip.length ? `<div class="st"><b style="color:var(--cip)">${t.cip.length}</b><span>S2 CIP</span></div>` : ""}${t.n_tracks ? `<div class="st"><b>${n(t.n_tracks)}</b><span>tracker posts</span></div>` : ""}
      <span class="sp" title="Reports per 3 hours, last 36 hours">${spark(t.spark)}</span></div></article>`;
}
// Who has forces in a theater or around it, from the deployment counts and the news' estimates.
// Each number is a button that lists the rows it adds up and where each came from.
const depN = (v, unit, force, th, scope) => `<button type="button" class="depn" data-depwhy="${esc(force)}" data-depth="${esc(th || "")}" data-depsc="${scope}">${n(v)}${unit ? " " + unit : ""}</button>`;
function forcesLine(f, th) {
  if (!f || !f.length) return "";
  // Troops and ships both show, inside the theater and nearby: a carrier's crew is in the troops, the carrier in the ships.
  const one = x => [x.troops && depN(x.troops, "troops", x.force, th, "in"), x.ships && depN(x.ships, `ship${x.ships === 1 ? "" : "s"}`, x.force, th, "in"),
    x.troops_near && depN(x.troops_near, "troops nearby", x.force, th, "near"), x.ships_near && depN(x.ships_near, `ship${x.ships_near === 1 ? "" : "s"} nearby`, x.force, th, "near")].filter(Boolean).join(" ");
  return `<div class="small forces"><b>Forces:</b> ${f.map(x => `${flagRow([x.country], 1)}${esc(x.force)} ${one(x)}`).join(" · ")}</div>`;
}
// Troops by what each figure counts: a row a force in a place, a column for each basis and the total counted.
// Each number says under it whose it is and when (DMDC, Aug 2026), and whether it is an estimate, a ship's crew size
// or left out of the total (the larger of rotational and deployed stands; a total present stands in for its parts;
// a crew in a port DMDC counts). A tap on it lists every figure behind it, with its link.
const DEPB = [["assigned", "Assigned (permanent)"], ["rotational", "Rotational"], ["deployed", "Deployed"], ["afloat", "Afloat (ships' crews)"], ["present", "Total present"]];
const DGF = [];  // the cells drawn, for a tap to open: [{c, basis, force, where}]
const dgMon = d => { const m = /^(\d{4})-(\d{2})/.exec(d || ""); return m ? new Date(+m[1], +m[2] - 1, 15).toLocaleDateString(undefined, { month: "short", year: "numeric" }) : d || ""; };
const dgWho = w => String(w || "").replace(/, as reported by .*$/, "").replace(/, estimate$/, "").replace(/^Congressional Research Service$/, "CRS").replace(/^U\.S\. Navy crew size$/, "crew size");
function depCell(c, basis = "", r = {}) {
  if (!c) return `<td class="num faint dge">–</td>`;
  if (DGF.length > 4000) DGF.length = 0;
  DGF.push({ c, basis, force: r.force || "", where: r.where || "" });
  const lead = (c.figs.find(f => f.counted) || c.figs.slice().sort((a, b) => b.n - a.n)[0]);
  const est = c.figs.some(f => !f.official && !f.crew), crew = c.figs.every(f => f.crew);
  const marks = [crew ? "crew size" : est ? "estimate" : "", c.counted ? "" : "not in total", c.figs.length > 1 ? `${c.figs.length} figures` : ""].filter(Boolean);
  return `<td class="num${c.counted ? "" : " nc"}${est ? " est" : ""}"><button type="button" class="dgn" data-dgf="${DGF.length - 1}" aria-label="${esc(`${n(c.n)} ${(DEPB.find(b => b[0] === basis) || [, basis])[1]}: where it comes from`)}">${c.approx ? "about " : ""}${n(c.n)}</button>
    <div class="dgid">${esc(dgWho(lead.who))}${lead.asof ? ` · ${esc(dgMon(lead.asof))}` : ""}</div>${marks.length ? `<div class="dgmk">${marks.map(esc).join(" · ")}</div>` : ""}</td>`;
}
// Above a grid of more than a few rows: find a force or place, a region, a basis, official or estimates, and a sort.
const DGS = {};  // each grid's rows and settings, by its id
let DGN = 0;
function depGrid(g, o = {}) {
  if (!g || !g.length) return "";
  const id = "dg" + (++DGN); DGS[id] = { g, o, q: "", region: "", basis: "", src: "", sort: "total" };
  const regions = [...new Set(g.map(r => r.region).filter(Boolean))].sort();
  const tools = g.length > 4 ? `<div class="dgtools" data-dg="${id}">
      <input type="search" data-dgk="q" placeholder="${o.force ? "Force or place" : "Place"}" aria-label="Find a ${o.force ? "force or " : ""}place">
      ${regions.length > 1 ? `<select data-dgk="region" aria-label="Region"><option value="">Every region</option>${regions.map(x => `<option>${esc(x)}</option>`).join("")}</select>` : ""}
      <select data-dgk="basis" aria-label="What it counts"><option value="">Any basis</option>${DEPB.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>
      <select data-dgk="src" aria-label="Source"><option value="">Official and estimates</option><option value="official">Official only</option><option value="est">With estimates</option></select>
      <select data-dgk="sort" aria-label="Sort"><option value="total">Sort: total</option>${DEPB.map(([k, l]) => `<option value="${k}">Sort: ${esc(l.toLowerCase())}</option>`).join("")}<option value="where">Sort: place</option>${o.force ? `<option value="force">Sort: force</option>` : ""}<option value="asof">Sort: newest</option></select>
      <span class="small muted" data-dgcount></span></div>` : "";
  return `<div class="dgw" id="${id}">${tools}<div class="tablewrap dgbox">${depGridTable(id)}</div></div>`;
}
function depGridRows(S) {
  const q = S.q.trim().toLowerCase();
  const rows = S.g.filter(r => (!q || `${r.force} ${r.where}`.toLowerCase().includes(q)) && (!S.region || r.region === S.region)
    && (!S.basis || r.cells[S.basis]) && (!S.src || (S.src === "official" ? r.official : !r.official)));
  const by = { where: (a, b) => a.where.localeCompare(b.where), force: (a, b) => a.force.localeCompare(b.force) || a.where.localeCompare(b.where),
    asof: (a, b) => (b.asof || "").localeCompare(a.asof || ""), total: (a, b) => (a.near - b.near) || b.total - a.total };
  return rows.slice().sort(by[S.sort] || ((a, b) => ((b.cells[S.sort] || {}).n || 0) - ((a.cells[S.sort] || {}).n || 0)));
}
function depGridTable(id) {
  const S = DGS[id], o = S.o, g = depGridRows(S), tot = g.reduce((a, r) => a + r.total, 0);
  return `<table class="deptab dgrid"><thead><tr><th class="dgp">${o.force ? "Force, where" : "Where"}</th>${DEPB.map(([, l]) => `<th class="num">${l}</th>`).join("")}<th class="num">Total counted</th>${o.src ? "<th>Latest figure</th>" : ""}</tr></thead>
    <tbody>${g.map(r => `<tr><td class="dgp">${o.force ? `${flagRow([r.country], 1)}<b>${esc(r.force)}</b><div>${esc(r.where)}</div>` : `${flagRow([r.where], 1)}${esc(r.where)}`}${r.near ? ` <span class="faint">nearby</span>` : ""}${r.region && o.force ? `<div class="small faint">${esc(r.region)}</div>` : ""}</td>
      ${DEPB.map(([k]) => depCell(r.cells[k], k, r)).join("")}<td class="num"><b>${n(r.total)}</b>${r.official ? `<div class="dgmk">official</div>` : `<div class="dgmk">includes estimates</div>`}</td>${o.src ? `<td>${esc(dgMon(r.asof))}</td>` : ""}</tr>`).join("") || `<tr><td colspan="${7 + (o.src ? 1 : 0)}" class="muted">None match.</td></tr>`}</tbody>
    ${g.length > 1 ? `<tfoot><tr><td class="dgp"><b>Total</b> <span class="small faint">${g.length} rows</span></td>${DEPB.map(() => `<td class="dge"></td>`).join("")}<td class="num"><b>${n(tot)}</b></td>${o.src ? `<td class="dge"></td>` : ""}</tr></tfoot>` : ""}</table>`;
}
document.addEventListener("input", e => { const t = e.target.closest && e.target.closest(".dgtools [data-dgk]"); if (!t) return;
  const box = t.closest(".dgtools"), S = DGS[box.dataset.dg]; if (!S) return;
  S[t.dataset.dgk] = t.value; const w = document.getElementById(box.dataset.dg); w.querySelector(".dgbox").innerHTML = depGridTable(box.dataset.dg);
  const k = depGridRows(S).length; box.querySelector("[data-dgcount]").textContent = k === S.g.length ? "" : `${k} of ${S.g.length}`; if (typeof fitSoon === "function") fitSoon(); });
// A tapped number: every figure behind it, who gave it, when, whether it is counted, and its link.
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest("[data-dgf]"); if (!b) return;
  e.preventDefault(); e.stopPropagation();
  const x = DGF[+b.dataset.dgf]; if (!x) return;
  let d = document.getElementById("dgfdlg");
  if (!d) { d = document.createElement("dialog"); d.id = "dgfdlg"; d.className = "dgfdlg"; document.body.appendChild(d);
    d.addEventListener("click", ev => { if (ev.target === d || ev.target.closest("[data-dgx]")) d.close(); }); }
  const lab = (DEPB.find(k => k[0] === x.basis) || [, x.basis])[1];
  d.innerHTML = `<header class="dlg-h wphead"><b>${esc(x.force ? x.force + ", " : "")}${esc(x.where)}</b>${x.where ? `<span class="spacer"></span><button type="button" class="small" data-pop="country|${esc(x.where)}|${esc(x.where)}" data-dgx>Pop out</button>` : ""}</header>
    <div class="dgfb"><p class="small muted">${esc(lab)}: ${x.c.counted ? `${x.c.approx ? "about " : ""}${n(x.c.n)} in the total` : "not in the total"}</p>
    <div class="list">${x.c.figs.map(f => `<div class="li"><div class="lt"><b>${f.approx ? "about " : ""}${n(f.n)}</b> · ${f.url ? `<a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.who)}</a>` : esc(f.who)}</div>
      <div class="lm">${f.asof ? `as of ${esc(f.asof)} · ` : ""}${f.crew ? "a ship class's crew, not a head count" : f.official ? "official" : "estimate"}${f.counted ? "" : " · not in the total"}</div></div>`).join("")}</div></div>`;
  d.showModal(); }, true);
// Equipment where it stands, under its owner: a row an item, never added across items.
const gearN = g => g.nocount ? "No count published" : `${g.approx ? "about " : ""}${n(g.count)}`;
function gearTable(gs, o = {}) {
  if (!gs || !gs.length) return "";
  return `<div class="tablewrap"><table class="deptab"><thead><tr>${o.force === false ? "" : "<th>Owner</th>"}<th>What</th><th class="num">How many</th><th>Where</th><th>Source</th><th>As of</th></tr></thead><tbody>
    ${gs.map(g => `<tr>${o.force === false ? "" : `<td>${flagRow([g.country], 1)}<b>${esc(g.force)}</b>${g.owner_unstated ? `<div class="small faint">owner not stated</div>` : ""}${g.supplied_by ? `<div class="small faint">supplied by ${esc(g.supplied_by)}</div>` : ""}</td>`}
      <td>${esc(g.item)}${g.note ? `<div class="small faint">${esc(g.note)}</div>` : ""}</td><td class="num">${gearN(g)}</td><td>${esc(g.where)}${g.near ? ` <span class="faint">nearby</span>` : ""}</td>
      <td title="${esc(g.words)}">${g.url ? `<a href="${esc(g.url)}" target="_blank" rel="noopener noreferrer">${esc(g.who)}</a>` : esc(g.who)}${g.official ? "" : ` <span class="faint">(estimate)</span>`}</td><td>${esc(g.asof)}</td></tr>`).join("")}</tbody></table></div>`;
}
function gearLine(f) {
  const gs = (f || []).flatMap(x => x.gear || []);
  return gs.length ? `<div class="small forces"><b>Equipment:</b> ${gs.slice(0, 4).map(g => `${g.nocount ? "" : gearN(g) + " "}${esc(g.item)} <span class="faint">(${esc(g.force)}, ${esc(g.where)})</span>`).join(" · ")}${gs.length > 4 ? ` <span class="faint">and ${gs.length - 4} more under the theater</span>` : ""}</div>` : "";
}
// Each place with more than one figure, checked: Confirmed, Differs (explained) or Conflict, every figure with who gave it.
function depChecks(cs, open) {
  if (!cs || !cs.length) return "";
  return `<div class="ckl">${cs.map(c => `<details class="ck"${open ? " open" : ""}><summary><span class="ckb ${esc(c.status)}">${esc(c.label)}</span> ${esc(c.where)}${c.what ? `, ${esc(c.what.toLowerCase())}` : ""}</summary>
    <div class="small">${c.counts.map(k => `<div>${k.approx ? "about " : ""}${n(k.count)} <b>${esc(k.bases.toLowerCase())}</b> · ${k.url ? `<a href="${esc(k.url)}" target="_blank" rel="noopener noreferrer">${esc(k.who)}</a>` : esc(k.who)}${k.asof ? `, ${esc(k.asof)}` : ""}${k.counted ? "" : ` <span class="faint">not in the total</span>`}</div>`).join("")}
    ${c.reason ? `<p class="small muted" style="margin:4px 0 0">${esc(c.reason)}</p>` : ""}</div></details>`).join("")}</div>`;
}
function forcesList(f, th) {
  if (!f || !f.length) return "";
  const posts = (a, label, scope, x) => { if (!a.length) return "";
    const tot = scope === "in" ? [x.troops && depN(x.troops, "troops", x.force, th, scope), x.ships && depN(x.ships, `ship${x.ships === 1 ? "" : "s"}`, x.force, th, scope)]
      : [x.troops_near && depN(x.troops_near, "troops", x.force, th, scope), x.ships_near && depN(x.ships_near, `ship${x.ships_near === 1 ? "" : "s"}`, x.force, th, scope)];
    const t = tot.filter(Boolean).join(", ");
    return `<div class="lm">${label}${t ? ` (${t})` : ""}: ${esc(a.slice(0, 4).join("; "))}${a.length > 4 ? `<details class="depmore"><summary>${a.length - 4} more</summary>${esc(a.slice(4).join("; "))}</details>` : ""}</div>`; };
  return `<h3>Forces in and around</h3><div class="list">${f.map(x => `<div class="li"><div class="lt">${flagRow([x.country], 1)}<b>${esc(x.force)}</b>${x.official ? "" : ` <span class="faint">news estimates listed, not counted</span>`}</div>
    ${depGrid(x.grid)}${gearTable(x.gear, { force: false })}${posts(x.gear_in || [], "Ships in the theater", "in", x)}${posts(x.gear_near || [], "Ships nearby", "near", x)}${depChecks(x.checks)}</div>`).join("")}</div>`;
}
async function depWhy(force, th, scope, com, src) {
  const dlg = $("#depdlg"), b = $("#depb");
  $("#deph").textContent = force + (th ? "" : " abroad"); b.innerHTML = `${loaderHtml()}`; if (!dlg.open) dlg.showModal();
  let d; try { d = await api(`/api/deployments/sources?${new URLSearchParams({ force, theater: th || "", scope: scope || "all", command: com || "", src: src || "" })}`); } catch (e) { b.innerHTML = `<p class="err small">${esc(e.message)}</p>`; return; }
  const where = d.theater ? (d.scope === "in" ? ` in ${d.theater}` : d.scope === "near" ? ` near ${d.theater}` : ` in and around ${d.theater}`) : d.command ? ` in ${d.command}` : "";
  $("#deph").textContent = force + where;
  b.innerHTML = `<p class="small">${[d.troops && `${n(d.troops)} troops`, d.ships && `${n(d.ships)} ship${d.ships === 1 ? "" : "s"}`].filter(Boolean).join(", ") || "No figure"}, from ${d.rows.length} post${d.rows.length === 1 ? "" : "s"}.</p>
    ${depGrid(d.grid)}
    ${depChecks((d.checks || []).filter(c => c.status !== "single"), true)}
    <h4>Every figure</h4><div class="tablewrap"><table class="deptab"><thead><tr><th>Where</th><th>What</th><th>How many</th><th>As of</th><th>Source</th></tr></thead><tbody>
    ${d.rows.map(x => `<tr><td>${esc(x.where)}${x.near ? ` <span class="faint">nearby</span>` : ""}</td><td>${esc(x.kinds)}${x.kind === "troops" ? `<div class="small"><b>${esc(x.bases)}</b>${x.counted ? "" : ` <span class="faint">not in the total${x.crew ? ": in port where DMDC already counts those assigned there, ships homeported there included" : ""}</span>`}</div>` : ""}${x.what && x.kind !== "carrier" && x.kind !== "amphib" ? `<div class="small faint">${esc(x.what)}</div>` : ""}</td>
      <td class="num">${x.kind === "carrier" || x.kind === "amphib" ? esc(x.what) : x.count ? `${n(x.count)} ${esc(x.unit)}` : x.nocount ? "No count published" : "?"}${!x.official && x.lo != null && x.hi != null && x.lo !== x.hi ? `<div class="small faint">reports gave ${n(x.lo)}–${n(x.hi)}</div>` : ""}${x.detail ? `<div class="small faint">${esc(x.detail)}</div>` : ""}${x.parts.length > 12 ? `<details class="depmore"><summary class="small">All ${x.parts.length} countries</summary><div class="small faint">${x.parts.map(p => `${esc(p.force)} ${n(p.count)}`).join(", ")}</div></details>` : ""}</td>
      <td>${esc(x.asof)}</td><td>${x.crew ? `${esc(x.src)}, the class's crew, not a head count` : x.official ? `${esc(x.src)}, official` : x.said_by ? `${esc(x.said_by)}, as reported` : "News estimate"}${x.links.map(l => `<div class="small"><a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.label)}</a></div>`).join("")}</td></tr>`).join("")}</tbody></table></div>`;
}
document.addEventListener("click", e => { const t = e.target.closest && e.target.closest("[data-depwhy]"); if (!t) return;
  e.preventDefault(); e.stopPropagation(); depWhy(t.dataset.depwhy, t.dataset.depth, t.dataset.depsc, t.dataset.depcom, t.dataset.depsrc); }, true);
document.addEventListener("keydown", e => { if ((e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest("[data-depwhy]")) e.stopPropagation(); }, true);
/* War Room: All theaters at a glance, or one theater's own view (#theater=<id>), and the theaters themselves to manage. */
let WAR_AT = 0;
let WAR_SIG = null, WAR_ADV = null;
const nz = (v, w) => v ? `${n(v)} ${w}` : "";
function battleLine(b) {
  const w = b && b.windows && b.windows["7d"];
  if (!w || !w.events) return "";
  const by = Object.entries(w.by || {}).slice(0, 2).map(([k, v]) => `${k} ${v}`).join(", ");
  const bits = [nz(w.killed, "killed"), nz(w.wounded, "wounded"), w.strikes ? `${w.strikes} strikes${by ? ` (${by})` : ""}` : "", nz(w.drones, "drones"), nz(w.ship_events, "ships hit")].filter(Boolean);
  return bits.length ? `<div class="small muted bl" title="Last 7 days, as reported">7d: ${esc(bits.join(" · "))}</div>` : "";
}
// The running totals: a column for each window and the war's figures to date. Every number opens the events
// behind it (largest first) and any figure left out as too large for one event.
const BTNAME = { killed: "Killed", wounded: "Wounded", missing: "Missing", civ_killed: "Civilians killed", civ_hurt: "Civilians hurt", civ_events: "Events hitting civilians",
  strikes: "Strike events", drones: "Drones launched", drones_down: "Drones downed", missiles: "Missiles", missiles_down: "Missiles intercepted", ship_events: "Ship incidents", events: "Events" };
const BTSPAN = { "24h": 1, "7d": 7, "30d": 30 }, BTSPANW = { 1: "24 hours", 7: "7 days", 30: "30 days" };
function battleTable(b, tid) {
  if (b && b.withheld) return `<p class="small muted">${esc(b.withheld)}</p>`;
  if (!b || !b.windows || !b.windows["7d"]) return `<p class="small muted">No battle figures yet. They build up as this theater's events come in.</p>`;
  const K = ["24h", "7d", "30d"], W = K.map(k => b.windows[k]), F = ((b.baseline || {}).figures) || {};
  const tap = (k, w, i, label) => `<button type="button" class="linkish" data-bf="${esc(k)}" data-bfs="${BTSPAN[K[i]]}" data-bft="${esc(tid)}" aria-label="${esc(BTNAME[k] || k)}, ${BTSPANW[BTSPAN[K[i]]]}: where it comes from">${label}</button>`;
  const base = kind => { const f = F[kind]; return f ? `<button type="button" class="linkish" data-bd="${esc(tid)}" data-bdk="${esc(kind)}">${n(f.value)}</button>` : ""; };
  const row = (label, f, o = {}) => { const v = W.map(f), td = o.to ? base(o.to) : ""; if (!v.some(x => x && x !== "0") && !td) return "";
    return `<tr><td>${label}</td>${v.map((x, i) => `<td class="num${o.txt ? " txt" : ""}">${x ? (o.k ? tap(o.k, W[i], i, x) : x) : "–"}</td>`).join("")}<td class="num">${td || "–"}</td></tr>`; };
  const num = k => w => w[k] ? (w[k + "_hi"] > w[k] ? `${n(w[k])}–${n(w[k + "_hi"])}` : n(w[k])) : "";
  const top = (o, k) => w => Object.entries(w[o] || {}).slice(0, k).map(([a, c]) => `${esc(a)} ${c}`).join(", ");
  const bySide = (w, i) => Object.entries(w.by || {}).slice(0, 3).map(([a, c]) => `${esc(a)} ${tap("by:" + a, w, i, String(c))}`).join(", ");
  const eq = ["tanks", "armoured vehicles", "aircraft", "artillery", "air defence", "boats"];
  const R = (k, o = {}) => row(BTNAME[k], num(k), { k, ...o });
  const lo = b.left_out || [];
  return `<table class="utable small bt"><thead><tr class="muted"><th></th><th class="num">24 hours</th><th class="num">7 days</th><th class="num">30 days</th><th class="num">To date</th></tr></thead>
    ${R("killed", { to: "killed" })}${R("wounded", { to: "wounded" })}${R("missing", { to: "missing" })}
    ${row("Casualties", () => "", { to: "casualties" })}${row("Displaced", () => "", { to: "displaced" })}
    ${R("civ_killed")}${R("civ_hurt")}${R("civ_events")}
    ${R("strikes")}${(() => { const v = W.map((w, i) => bySide(w, i)); return v.some(Boolean) ? `<tr><td>By whom</td>${v.map(x => `<td class="num txt">${x || "–"}</td>`).join("")}<td class="num">–</td></tr>` : ""; })()}${row("Kinds", top("kinds", 4), { txt: 1 })}
    ${R("drones")}${R("drones_down")}${R("missiles")}${R("missiles_down")}
    ${eq.map(k => row(`Lost: ${k}`, num("eq_" + k), { k: "eq_" + k })).join("")}${R("ship_events")}
    ${R("events")}${row("Events a day", w => w.events_day)}${row("Reports a day", w => w.reports_day)}${row("Outlets an event", w => w.outlets_event)}
    ${row("Days in the news", w => `${w.days} of ${w.span}`)}</table>
    ${lo.length ? `<details class="small btlo"><summary>${lo.length} figure${lo.length === 1 ? "" : "s"} left out of the sums, too large for one event</summary>
      <div class="list">${lo.map(f => `<div class="li" data-ev="${esc(f.id)}" role="button" tabindex="0"><div class="lt">${n(f.n)} ${esc((BTNAME[f.kind] || f.kind.replace("eq_", "lost: ")).toLowerCase())}</div><div class="lm">${esc(f.headline)} · ${new Date(f.ts * 1000).toLocaleDateString()}</div></div>`).join("")}</div></details>` : ""}
    <p class="small muted">As reported; the dead and hurt counted once an incident, a range where its reports differ; each side's claims are its own. ${b.streak ? `In the news ${b.streak} day${b.streak === 1 ? "" : "s"} running` : "Not in today's news"}${b.since ? `, tracked since ${new Date(b.since * 1000).toLocaleDateString()}` : ""}.</p>`;
}
// A tapped total: the events it adds up, each opening its event; a tapped figure to date: who gave it.
document.addEventListener("click", async e => {
  const c = e.target.closest("[data-bf], [data-bd]"); if (!c) return;
  e.preventDefault(); e.stopPropagation();
  drawerPrevHash = location.hash;
  if (c.dataset.bd) {
    const t = (WAR && WAR.theaters || []).find(x => x.id === c.dataset.bd), f = t && t.battle && t.battle.baseline && t.battle.baseline.figures[c.dataset.bdk];
    if (!f) return;
    showDrawer(`<h2>${n(f.value)} ${esc(c.dataset.bdk)} <span class="muted">to date, as reported</span></h2><p>${esc(f.text)}</p>
      <p class="small">${f.url ? `<a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.source)}</a>` : esc(f.source)}, ${new Date(f.ts * 1000).toLocaleDateString()}${f.agree > 1 ? ` · ${f.agree} outlets give it within 3%` : ""}</p>`);
    return;
  }
  const k = c.dataset.bf, span = +c.dataset.bfs, name = k.startsWith("by:") ? `Strike events by ${k.slice(3)}` : BTNAME[k] || k.replace("eq_", "Lost: ");
  showDrawer(loaderHtml());
  let d; try { d = await api(`/api/battlefrom?theater=${encodeURIComponent(c.dataset.bft)}&span=${span}&key=${encodeURIComponent(k)}`); } catch (er) { showDrawer(`<div class="empty">${esc(er.message)}</div>`); return; }
  const counts = !(["strikes", "civ_events", "ship_events", "events"].includes(k) || k.startsWith("by:"));
  const li = f => `<div class="li" data-ev="${esc(f.id)}" role="button" tabindex="0"><div class="lt">${counts ? `<b>${n(f.n)}</b> · ` : ""}${esc(f.headline)}</div><div class="lm">${new Date(f.ts * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })} · ${n(f.reports)} report${f.reports === 1 ? "" : "s"}${f.url ? ` · <a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">first report</a>` : ""}</div></div>`;
  showDrawer(`<h2>${esc(name)} <span class="muted">last ${BTSPANW[span]}</span></h2>
    <p class="small muted">${d.events.length} event${d.events.length === 1 ? "" : "s"}${counts ? ", each at the figure most of its reports give" : ""}. Tap one to open it.</p>
    <div class="list">${d.events.map(li).join("") || '<div class="empty">None.</div>'}</div>
    ${d.left_out.length ? `<h3>Left out <span class="muted">too large for one event: a war's or month's total</span></h3><div class="list">${d.left_out.map(li).join("")}</div>` : ""}`);
}, true);
// Figures to date are drawn on the encyclopedia's toll page; the search for them starts here.
function baselineBtn(t) {
  const B = ((t.battle || {}).baseline) || {};
  return `<div class="row small"><button type="button" data-baseline="${esc(t.id)}">Establish baseline</button>${B.at ? `<span class="muted">Searched ${ago(B.at)}</span>` : ""}</div>`;
}
async function loadWar() {
  if (!WAR || !WAR_SIG || Date.now() - WAR_AT > 60000) { [WAR, WAR_SIG, WAR_ADV] = await Promise.all([api("/api/war"), sigLoad(), api("/api/advisories").catch(() => null)]); WAR_AT = Date.now(); }
  const d = WAR, h = location.hash, cur = h.startsWith("#theater=") ? decodeURIComponent(h.slice(9)) : "";
  // Counts (#counts or #counts=Country): a country laid out like a Military Balance entry, over All like a theater.
  const counts = h === "#counts" || h.startsWith("#counts="), cntC = h.startsWith("#counts=") ? decodeURIComponent(h.slice(8)) : "";
  const act = d.theaters.filter(t => t.n_events || t.n_tracks || t.pin != null), quiet = d.theaters.filter(t => !t.n_events && !t.n_tracks && t.pin == null);
  const tabs = headPick("Theater", "#theater=", "#war", cur, [["", [["", "All theaters"]]], ["Reporting", act.map(t => [t.id, t.name + hpLevel(t.level)])], ["Quiet", quiet.map(t => [t.id, t.name])]]);
  // The theaters' picker takes the page name's place in the head row (the top bar names the page already).
  const head = `<div class="vhead vtabs"><div><h1 class="sr">War Room</h1>${tabs}</div><span class="spacer"></span><button type="button" id="thcounts"${counts ? ' class="on" aria-pressed="true"' : ""}>Counts</button><button type="button" id="thmanage" data-vmore>Manage theaters</button></div>`;
  const t = cur && d.theaters.find(x => x.id === cur);
  // All theaters always fill the window; a theater opens as a popup over it: its dashboard, the pages as a card menu.
  const pop = counts ? winPop("Counts", cntBox(), "#war", "counts", ".cnt-none") : cur ? (t ? winPop(t.name, await theaterView(t), "#war", "theater", ".th-none")
    : winPop("Theater", `<div class="empty">That theater is retired or gone. Manage theaters to bring it back.</div>`, "#war", "theater")) : null;
  {
    const lv = l => act.filter(t => t.level === l).length;
    // In tabs: the theaters first, then deployments, the calendar and the trackers, each on its own.
    const grp = (k, html) => `<section class="thgrpw" data-thgrp="${k}"${k === wcur ? "" : " hidden"}>${html}</section>`;
    const wtabs = [["theaters", "Theaters"], ["deploy", "Deployments"], ["cal", "Calendar"], ...((d.trackers || []).length ? [["trackers", "Trackers"]] : [])];
    const wcur = wtabs.some(t => t[0] === THTAB.war) ? THTAB.war : "theaters";
    $("#v-war").innerHTML = head + `<div class="fwin"><div class="fwscroll"><div class="thdash" data-thdash="war" data-thcur="${wcur}">
    <div class="tabstrip thtabs" role="tablist" aria-label="Sections">${wtabs.map(([k, l]) => `<button type="button" role="tab" data-thtab="${k}" aria-selected="${k === wcur}" class="${k === wcur ? "cur" : ""}">${l}</button>`).join("")}</div>
    <div class="thgrid">
    ${grp("theaters", `<div class="twbox" data-tw>${typeof loaderHtml === "function" ? loaderHtml() : ""}</div>
    <div class="kpis"><div class="kpi"><b>${act.filter(t => t.n_events || t.n_tracks).length}</b><span>theaters with reporting</span></div><div class="kpi FLASH"><b>${lv("FLASH")}</b><span>at Flash</span></div>
      <div class="kpi IMMEDIATE"><b>${lv("IMMEDIATE")}</b><span>at Immediate</span></div><div class="kpi"><b>${n(act.reduce((a, t) => a + t.reports, 0))}</b><span>conflict reports</span></div>
      <div class="kpi"><b>${act.filter(t => t.trend >= 1.3).length}</b><span>reporting up</span></div></div>
    ${sigAllHtml(WAR_SIG)}
    ${advChangesHtml(WAR_ADV)}
    <div class="grid">${act.map(theaterCard).join("")}</div>
    ${d.other.length ? `<h2>Other conflict reporting <span class="muted">military or conflict events outside the tracked theaters</span></h2><div class="chips">${d.other.map(o => `<button data-hot="${esc(o.country)}">${esc(o.country)} <span class="muted">${o.n}</span></button>`).join("")}</div>` : ""}
    ${quiet.length ? `<h2>Quiet in this window</h2><p class="small muted">${quiet.map(t => esc(t.name)).join(", ")}</p>` : ""}`)}
    ${grp("deploy", depBox())}
    ${grp("cal", calBox("war"))}
    ${(d.trackers || []).length ? grp("trackers", `<h2>Trackers <span class="muted">read directly, every hour by default (Settings, Data use)</span></h2><div class="list">${d.trackers.map(k => `<div class="li"><div class="lt">${esc(k.name)}${k.claims ? ' <span class="faint">party to the conflict, shown as claims</span>' : ""}</div><div class="lm">${k.at ? `read ${posted(k.at)}` : "not read yet"}${k.error ? ` · <span style="color:var(--flash)">${esc(k.error)}</span>` : k.at ? ` · ${n(k.n || 0)} items` : ""}</div></div>`).join("")}</div>`) : ""}
    </div></div></div></div>`;
    if (pop) $("#v-war .fwin").appendChild(pop);
  }
  fixWin(); twFill($("#v-war [data-tw]")); calFill($("#v-war")); calMiniFill($("#v-war")); ecAreaFill($("#v-war")); depFill($("#v-war")); balSecs($("#v-war")); cntSides($("#v-war"));
  if (counts) cntLoad(cntC);
  const eb = $("#v-war [data-encth]"); if (eb) encFill(eb, eb.dataset.encth);
  $("#thcounts").onclick = () => { location.hash = counts ? "#war" : "#counts"; };
  $$("#v-war [data-wtab]").forEach(b => b.onclick = () => { location.hash = b.dataset.wtab ? "#theater=" + encodeURIComponent(b.dataset.wtab) : "#war"; });
  $("#thmanage").onclick = theaterManage;
  $$("#v-war [data-baseline]").forEach(b => b.onclick = async () => {
    if (!await askData("task", { task: "baseline", theater: b.dataset.baseline }, null, "Search")) return;
    b.disabled = true; b.textContent = "Searching…";
    try { const r = await post("/api/theaters/baseline", { id: b.dataset.baseline }); toast(`${r.found} figure${r.found === 1 ? "" : "s"} to date found`); WAR_AT = 0; loadWar(); }
    catch (e) { toast(e.message); b.disabled = false; b.textContent = "Establish baseline"; } });
}
function openTheater(id) { location.hash = "#theater=" + encodeURIComponent(id); }
/* A theater's or area command's one map, like ATAK's: forces, the front, incidents, UCDP's events and S2's CIP as
   layers over one ground. The layer strip above it (tmlLegend) turns each layer on or off, picks the base map and the
   symbols, and under it the kinds of marks and the dates; Settings opens the rest over the map's side. What is
   on is kept in this browser for every map. */
const tmlState = box => mzPGet(box, "layers", {}) || {};
const tmlSave = (box, st) => mzPSet(box, "layers", st);
const tmapBox = (src, h = "h3") => `<${h}>Map</${h}><div class="tmap" data-src="${esc(src)}" data-kind="all"><div class="tmbody">${loaderHtml()}</div></div>`;
function tmlOn(box, id) { const st = tmlState(box), L = (box.tmMap && box.tmMap.layers || []).find(x => x.id === id); return id in st ? !!st[id] : !!(L && L.on); }
async function tmapLoad(box) {
  const B = box.querySelector(".tmbody"), q = box.dataset.api ? new URLSearchParams(box.dataset.src ? { src: box.dataset.src } : {}) : new URLSearchParams({ src: box.dataset.src, kind: "all" });
  // The map takes the room it has: the window's width, and its height less the section's head, at least 220 px tall
  // and on a phone no taller than 1.4 times its width. The server shapes the ground to fit (box_aspect).
  const full = box.classList.contains("full"), sc = full ? null : box.closest(".wpbody, .fwscroll, .hubcip"), wd = B.clientWidth || box.clientWidth;
  // Its room: from where the map starts in the window (below the section's head and the Layers row) to the window's foot.
  const top0 = sc ? B.getBoundingClientRect().top - sc.getBoundingClientRect().top : 0;
  // The layer strip above the map takes its room too (as tall as it last was; two rows the first time).
  box.classList.toggle("laysopen", mzPGet(box, "laysopen", "") === "1");
  const strip = box.classList.contains("laysopen") ? [".tmstrip", ".tmkeys"].reduce((a, k) => a + ((B.querySelector(k) || {}).offsetHeight || 0), 0) || 64 : 0;
  // A map further down its window (under other cards) takes the window's full height, so scrolled to, it fills it.
  if (wd) { const room = full ? box.clientHeight - 52 - strip : sc ? sc.clientHeight - (top0 < sc.clientHeight * .4 ? top0 : 0) - 48 - strip : innerHeight * .7, ht = Math.max(Math.min(320, innerHeight * .5), Math.min(room, wd * 1.4));
    box.dataset.aspect = (wd / ht).toFixed(3); q.set("aspect", box.dataset.aspect); B.style.setProperty("--tmh", ht + "px"); }
  // This map's own filters and dates, as it was left (each map keeps its own).
  if (!box.dataset.prefd) { box.dataset.prefd = "1"; ["from", "to", "mkoff"].forEach(k => { const v = mzPGet(box, k, ""); if (v && !box.dataset[k]) box.dataset[k] = v; }); }
  if (box.dataset.from) q.set("from", box.dataset.from);
  if (box.dataset.to) q.set("to", box.dataset.to);
  B.style.opacity = ".5";
  let m; try { m = await api(`/api/${box.dataset.api || "theatermap"}?${q}`); } catch (e) { B.innerHTML = `<p class="small err">${esc(e.message)}</p>`; B.style.opacity = ""; return; }
  box.tmMap = m; B.style.opacity = "";
  box.style.setProperty("--marks", (marksOf(box.dataset.src || "map") / 100).toFixed(2));
  if (!m.svg) { B.innerHTML = `<p class="small muted">No map</p>`; return; }
  const open = box.dataset.panel || "";
  // Above the map: its tools, then the layer strip: every layer a chip with its colour and count, which is the
  // legend too, then the base map and symbols; under the strip the kinds of marks and the dates. Nothing covers the map.
  B.innerHTML = `<div class="tmtools" role="toolbar" aria-label="Map tools"><button type="button" data-tmlive aria-pressed="${mzLiveOn(box)}" title="New incidents, events and aircraft as they come, every 2 minutes">Live</button>${m.plugins && m.plugins.blast === false ? "" : `<button type="button" data-tmp="blast" aria-pressed="${open === "blast"}">Blast</button>`}<button type="button" data-tmlay aria-pressed="${box.classList.contains("laysopen")}" title="The layers, base map and symbols">Layers <b data-tmlayn></b></button><button type="button" data-tmp="layers" aria-pressed="${open === "layers"}">Settings</button><span class="spacer"></span><button type="button" data-tmcut title="Drag a box over the map to take that part to Maps">Cutout</button><button type="button" data-tmfull aria-pressed="${box.classList.contains("full")}" title="The map over the whole screen (Esc to leave)">${box.classList.contains("full") ? "Exit full" : "Full"}</button></div>
      <div class="tmstrip" role="group" aria-label="Layers"></div><div class="tmkeys tml"></div>
      <div class="tmwrap">${tzStrip(m.clocks)}<div class="depwrap depmap tmsvg">${m.svg}</div><div class="tmpanel" ${open ? "" : "hidden"}></div></div>
      <div class="tmfoot tmleg"></div>`;
  tmlPanel(box); tmlLegend(box); tzTick();
  if (mzLiveOn(box) && !MZ_LIVE.t) mzLiveStart();
  requestAnimationFrame(() => { tmlApply(box); blastDraw(box); box.dispatchEvent(new CustomEvent("tmloaded", { bubbles: true })); });
}
// The layer strip, drawn again whenever a layer or a kind goes on or off: a chip for each layer (its colour, its
// count, pressed while on), then Plain or a street base, then Military or Plain symbols. Under it, for the layers that
// are on, each kind of mark as a chip (a tap hides those marks) and, where the map has dates, the timeframe. Under the
// map: the symbols named, the sources and the date of the data.
function tmlLegend(box) {
  const m = box.tmMap, S = box.querySelector(".tmstrip"), K = box.querySelector(".tmkeys"), F = box.querySelector(".tmfoot"); if (!m || !S) return;
  const off = new Set((box.dataset.mkoff || "").split("\n").filter(Boolean));
  const sh = { dot: "", sq: " sq", dm: " dm", ring: " ring", area: " sq" };
  const sw = x => `<i class="dpk${sh[x.shape] || ""}" style="background:${esc(x.color)}${x.shape === "ring" ? `;background:none;border:1.5px solid ${esc(x.color)}` : ""}${x.shape === "area" ? ";opacity:.6" : ""}"></i>`;
  const street = !!box.querySelector(".mzw.mzstreet");
  S.innerHTML = m.layers.map(L => { const ent = m.legend.filter(x => x.layer === L.id), c = ent[0], ct = ent.reduce((a, x) => a + (Number.isInteger(x.n) ? x.n : 0), 0), on = tmlOn(box, L.id);
      return `<button type="button" class="tmlc${on ? " on" : ""}" data-tmlc="${esc(L.id)}" aria-pressed="${on}">${c ? sw(c) : ""}${esc(L.label)}${ct ? ` <b>${n(ct)}</b>` : ""}${L.far ? ` <span class="muted">zoom in</span>` : ""}</button>`; }).join("")
    + `<span class="tmsep" aria-hidden="true"></span><span class="seg tmbase tmbases" role="group" aria-label="Base map"><button type="button" data-tmbase="plain" class="${street ? "" : "on"}">Plain</button>${MZ_BASES.map(([k, l]) => `<button type="button" data-tmbase="street" data-tmb="${k}" class="${street && mzBase(box) === k ? "on" : ""}">${l}</button>`).join("")}</span>`
    + `<span class="seg tmbase" role="group" aria-label="Symbols"><button type="button" data-tmsym="mil" class="${mzSymOn(box) ? "on" : ""}">Military</button><button type="button" data-tmsym="plain" class="${mzSymOn(box) ? "" : "on"}">Plain</button></span>`;
  const ln = box.querySelector("[data-tmlayn]"); if (ln) ln.textContent = `${m.layers.filter(L => tmlOn(box, L.id)).length} on`;
  const items = m.legend.filter(x => tmlOn(box, x.layer) && m.legend.filter(y => y.layer === x.layer).length > 1);
  const day = x => new Date(x * 1000).toISOString().slice(0, 10), lo = m.min ? day(m.min) : "", hi = day(Date.now() / 1000);
  K.innerHTML = (items.length ? `<p class="dpg">${items.map(x => `<span class="tmk${x.key && off.has(x.key) ? " off" : ""}"${x.key ? ` data-mk="${esc(x.key)}" role="button" tabindex="0" aria-pressed="${!off.has(x.key)}"` : ""}>${sw(x)}${esc(x.label)}${Number.isInteger(x.n) ? ` <b>${n(x.n)}</b>` : ""}</span>`).join(" ")}</p>` : "")
    + (m.range ? `<div class="tmdrow"><span class="seg tmbase" role="group" aria-label="Timeframe">${[["7", "Last 7 days"], ["30", "Last month"], ["all", "All time"]].map(([k, l]) => `<button type="button" data-tmrange="${k}" class="${mzPGet(box, "range", "") === k ? "on" : ""}">${l}</button>`).join("")}</span>
        <span class="tmdates"><input type="date" data-tmd="from" min="${lo}" max="${hi}" value="${day(m.range[0])}" aria-label="From"> to <input type="date" data-tmd="to" min="${lo}" max="${hi}" value="${day(m.range[1])}" aria-label="To"></span></div>` : "");
  K.hidden = !K.innerHTML;
  // With military symbols on, the symbols on the map, each named (the first time, once the library has loaded).
  const svg0 = box.querySelector(".mzw svg"), syms = new Map();
  if (svg0 && mzSymOn(box) && window.ms && window.ms.Symbol) svg0.querySelectorAll("[data-sym]").forEach(m => { const g = m.closest("[data-layer]"); if ((!g || tmlOn(box, g.dataset.layer)) && !syms.has(m.dataset.sym)) syms.set(m.dataset.sym, m.dataset.symlab || ""); });
  else if (svg0 && mzSymOn(box) && svg0.querySelector("[data-sym]")) msLoad().then(() => tmlLegend(box)).catch(() => {});
  if (F) F.innerHTML = `<div class="tml">${syms.size ? `<p class="dpg tmsyms">${[...syms].slice(0, 16).map(([c, l]) => `<span class="tmk">${msSvg(c, 11).svg}${esc(l)}</span>`).join(" ")}</p>` : ""}
    ${m.sources.length ? `<p class="tms">Sources: ${esc(m.sources.join("; "))}.</p>` : ""}${m.asof ? `<p class="tms">${esc(m.asof)}</p>` : ""}</div>`;
}
// A layer turned on or off, from its chip in the strip.
async function tmlSet(box, id, on) {
  // Military aircraft and satellites: turned on while their reads are off, their estimate first.
  if (on && (id === "sats" || id === "air") && !await mapLayerOn(box, id)) return;
  const st = tmlState(box); st[id] = on; tmlSave(box, st); tmlApply(box); tmlLegend(box);
  if (id === "sats" && typeof satTick === "function") satTick();
}
function tmlPanel(box) {
  const m = box.tmMap, P = box.querySelector(".tmpanel"), which = box.dataset.panel || ""; if (!P || !m) return;
  P.hidden = !which;
  box.querySelectorAll(".tmtools [data-tmp]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.tmp === which)));
  if (which === "layers") {
    P.innerHTML = `<div class="tmph"><b>Map settings</b><button type="button" class="ghost" data-tmp="" aria-label="Close">✕</button></div>
      <label class="tmrow"><input type="checkbox" data-tmgrid${mzGridOn(box) ? " checked" : ""}> MGRS grid <span class="muted small">(street map)</span></label>
      <div class="tmsec">Coordinates shown first</div><div class="seg tmbase" role="group" aria-label="Coordinates shown first">${[["mgrs", "MGRS"], ["dd", "Decimal"], ["dms", "DMS"]].map(([k, l]) => `<button type="button" data-tmfmt="${k}" class="${mzFmt() === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <label class="tmrow"><input type="checkbox" data-tmstack${mzPGet(box, "stack", "off") === "on" ? " checked" : ""}> Stack nearby symbols</label>
      <div class="tmsec">Marks <span class="muted" data-tmmv>${marksOf(box.dataset.src || "map")}%</span></div>
      <div class="tmrow tmmarks"><input type="range" min="40" max="100" step="5" value="${marksOf(box.dataset.src || "map")}" data-tmmarks aria-label="How visible the marks are"><button type="button" class="small ghost" data-tmmreset>Default</button></div>
      ${m.layers.some(L => L.ml) ? `<div class="tmsec">Map layers <span class="muted">ArcGIS, top drawn last</span></div>
        ${m.layers.filter(L => L.ml).map((L, i, a) => `<div class="tmrow tmml"><span>${esc(L.label)}</span>
            <span class="tmord"><button type="button" class="ghost" data-tmmv="-1" data-ml="${esc(L.ml)}" aria-label="Draw ${esc(L.label)} lower"${i ? "" : " disabled"}>↓</button><button type="button" class="ghost" data-tmmv="1" data-ml="${esc(L.ml)}" aria-label="Draw ${esc(L.label)} higher"${i < a.length - 1 ? "" : " disabled"}>↑</button></span></div>`).join("")}` : ""}
      ${m.range ? `<div class="tmsec">Strikes and incidents</div><div class="incbf small" data-src="${esc(box.dataset.src)}"></div>` : ""}`;
    const F = P.querySelector(".incbf"); if (F) incbfLoad(F);
  } else if (which === "blast") blastPanel(box, P);
  else P.innerHTML = "";
}
// Layers on or off over the plain map and the street map alike.
function tmlApply(box) {
  const svg = box.querySelector(".mzw svg") || box.querySelector(".tmsvg svg"); if (!svg || !box.tmMap) return;
  const on = id => tmlOn(box, id), mzw = svg.closest(".mzw");
  svg.querySelectorAll("[data-layer]").forEach(g => { g.style.display = on(g.dataset.layer) ? "" : "none"; });
  if (mzw && mzw.mzArmsSync) mzw.mzArmsSync();
  svg.querySelectorAll("path.isw").forEach(p => { p.style.display = on("front") ? "" : "none"; });
  svg.querySelectorAll("path.ld").forEach(p => { if (p.dataset.fill == null) p.dataset.fill = p.style.fill || "";
    if (p.dataset.fill) { p.style.fill = on("fills") ? p.dataset.fill : ""; p.style.fillOpacity = on("fills") ? "" : "0"; } });
  if (!mzw) return;
  mzw.querySelectorAll(".mzmk[data-layer]").forEach(d => { d.hidden = !on(d.dataset.layer); });
  if (mzw.mzLab) mzw.mzLab();
  const ml = mzw.mzMl;
  if (ml && ml.getLayer && ml.getLayer("mzareas")) {
    try {
      ml.setFilter("mzareas", ["any", ["all", ["==", ["get", "isw"], true], on("front")], ["all", ["!=", ["get", "isw"], true], on("fills")]]);
      ml.setFilter("mzareas-edge", ["all", ["==", ["get", "isw"], true], on("front")]);
      if (ml.getLayer("mzlabs")) ml.setLayoutProperty("mzlabs", "visibility", on("forces") ? "visible" : "none");
    } catch (_) {}
  }
  if (ml && ml.getLayer && ml.getLayer("mztfr")) { try { ["mztfr", "mztfr-edge", "mztfr-dash", "mztfr-dot"].forEach(id => ml.setLayoutProperty(id, "visibility", on("tfr") ? "visible" : "none")); } catch (_) {} }
  if (ml && ml.getLayer && ml.getLayer("mzadm1")) { try { ["mzadm1", "mzadm1-edge"].forEach(id => ml.setLayoutProperty(id, "visibility", on("admin1") ? "visible" : "none")); } catch (_) {} }
  if (ml && ml.getLayer && ml.getLayer("mzadiz")) {
    try {
      ["mzadiz", "mzadiz-edge", "mzadizlab"].forEach(id => { if (ml.getLayer(id)) ml.setLayoutProperty(id, "visibility", on("adiz") ? "visible" : "none"); });
    } catch (_) {}
  }
  if (mzw.mzLab) mzw.mzLab();
  mzSym(svg);
  mzMarks(box);
}
// The street map's shaded areas follow the marks too (the plain map's follow by CSS).
function mzMarks(box) {
  const mzw = box.querySelector(".mzw"), ml = mzw && mzw.mzMl, k = marksOf(box.dataset.src || "map") / 100; if (!ml || !ml.getLayer) return;
  const set = (id, prop, base) => { try { if (ml.getLayer(id)) ml.setPaintProperty(id, prop, typeof base === "number" ? +(base * k).toFixed(3) : ["*", base, k]); } catch (_) {} };
  set("mzareas", "fill-opacity", ["get", "o"]); set("mzadm1", "fill-opacity", .3); set("mzadiz", "fill-opacity", .08); set("mztfr", "fill-opacity", .18);
  set("mztrk-area", "fill-opacity", .1);
}
document.addEventListener("input", e => {
  const r = e.target.closest && e.target.closest("[data-tmmarks]"); if (!r) return;
  const box = r.closest(".tmap"), key = box.dataset.src || "map";
  try { localStorage.setItem("piquet.marks:" + key, r.value); } catch (_) {}
  box.style.setProperty("--marks", (r.value / 100).toFixed(2)); const lab = box.querySelector("[data-tmmv]"); if (lab) lab.textContent = r.value + "%"; mzMarks(box);
});
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-tmmreset]"); if (!b) return;
  const box = b.closest(".tmap"), key = box.dataset.src || "map";
  try { localStorage.removeItem("piquet.marks:" + key); } catch (_) {}
  box.style.setProperty("--marks", (DISP.marks / 100).toFixed(2)); const r = box.querySelector("[data-tmmarks]"); if (r) r.value = DISP.marks;
  const lab = box.querySelector("[data-tmmv]"); if (lab) lab.textContent = DISP.marks + "%"; mzMarks(box);
});
document.addEventListener("click", e => {
  const p = e.target.closest("[data-tmp]");
  if (p && p.closest(".tmap")) { const box = p.closest(".tmap"); box.dataset.panel = box.dataset.panel === p.dataset.tmp ? "" : p.dataset.tmp; tmlPanel(box); return; }
  // An ArcGIS layer drawn higher or lower: the order is kept with the layers (Sources, Map layers) for every map.
  // The legend lies over the map's foot, so it is always on screen (an iPhone or iPad scrolls a window's inside poorly); a tap folds it.
  // Full: the map over the whole screen under the top bar, shaped again to it; again (or Esc) puts it back.
  const fl = e.target.closest("[data-tmfull]");
  if (fl) { tmFull(fl.closest(".tmap")); return; }
  const mv = e.target.closest("[data-tmmv]");
  if (mv) { const box = mv.closest(".tmap"); mv.disabled = true;
    post("/api/maplayers/edit", { id: mv.dataset.ml, move: +mv.dataset.tmmv }).then(() => tmapLoad(box)).catch(er => { toast(er.message); mv.disabled = false; }); return; }
  const lc = e.target.closest(".tmstrip [data-tmlc]");
  if (lc) { const box = lc.closest(".tmap"); tmlSet(box, lc.dataset.tmlc, !tmlOn(box, lc.dataset.tmlc)); return; }
  const lv = e.target.closest("[data-tmlive]");
  if (lv) { (async () => {
    const box = lv.closest(".tmap") || lv;
    if (!mzLiveOn(box) && !await askData("maplive", { src: box.dataset ? box.dataset.src || "" : "" }, null, "Turn on")) return;
    mzPSet(box, "live", mzLiveOn(box) ? "off" : "on");
    lv.setAttribute("aria-pressed", String(mzLiveOn(box)));
    mzLiveStart(); toast(mzLiveOn(box) ? "Live: this map checks every 2 minutes" : "Live off"); })(); return; }
  const rg = e.target.closest("[data-tmrange]");
  if (rg) { const box = rg.closest(".tmap"), m = box.tmMap || {}, day = x => new Date(x * 1000).toISOString().slice(0, 10), now = Date.now() / 1000, k = rg.dataset.tmrange;
    const from = k === "all" ? day(m.min || now - 180 * 86400) : day(now - (+k) * 86400), to = day(now);
    box.dataset.from = from; box.dataset.to = to; mzPSet(box, "from", from); mzPSet(box, "to", to); mzPSet(box, "range", k); tmapLoad(box); return; }
  const cu = e.target.closest("[data-tmcut]");
  if (cu) { const box = cu.closest(".tmap"), z = box && box.querySelector(".mzw"); if (z && z.mzCut) z.mzCut(box); return; }
  const fm = e.target.closest("[data-tmfmt]");
  if (fm) { try { localStorage.setItem("piquet.coordfmt", fm.dataset.tmfmt); } catch (_) {} $$("[data-tmfmt]").forEach(x => x.classList.toggle("on", x.dataset.tmfmt === fm.dataset.tmfmt)); return; }
  const sy = e.target.closest("[data-tmsym]");
  if (sy) { const t = sy.closest(".tmap"); mzPSet(t, "sym", sy.dataset.tmsym);
    // This map only: its symbols drawn or taken off, its street map redrawn with them.
    t.querySelectorAll(".mzw").forEach(z => { const s = z.querySelector(":scope > svg"); mzSym(s); if (z.mzRestreet) z.mzRestreet(); });
    t.querySelectorAll("[data-tmsym]").forEach(x => x.classList.toggle("on", x.dataset.tmsym === sy.dataset.tmsym)); tmlLegend(t); return; }
  const b = e.target.closest("[data-tmbase]");
  if (b) { const box = b.closest(".tmap"), btn = box.querySelector('.mzw [data-mzb="street"]');
    const want = b.dataset.tmbase === "street", is = !!box.querySelector(".mzw.mzstreet");
    if (b.dataset.tmb && b.dataset.tmb !== mzBase(box)) { mzPSet(box, "base", b.dataset.tmb);
      // This map's street map takes the new base.
      box.querySelectorAll(".mzw.mzstreet").forEach(z => { if (z.mzRestreet) z.mzRestreet(); }); }
    if (btn && want !== is) btn.click();
    box.querySelectorAll("[data-tmbase]").forEach(x => x.classList.toggle("on", x === b)); setTimeout(() => tmlApply(box), 800); }
});
document.addEventListener("change", e => {
  const box = e.target.closest && e.target.closest(".tmap"); if (!box) return;
  if (e.target.matches("[data-tmstack]")) { mzPSet(box, "stack", e.target.checked ? "on" : "off"); box.dataset.w = ""; tmapLoad(box); return; }
  if (e.target.matches("[data-tmgrid]")) { mzPSet(box, "grid", e.target.checked ? "on" : "off");
    mgLoad().then(() => box.querySelectorAll(".mzw").forEach(z => { if (z.mzMl) mzGridDraw(z.mzMl); })).catch(er => toast(er.message));
    if (e.target.checked && !box.querySelector(".mzw.mzstreet")) toast("The MGRS grid shows on the street map: pick Street");
    return; }
  const L = e.target.closest("[data-tml]");
  if (L) { tmlSet(box, L.dataset.tml, L.checked).then(() => { L.checked = tmlOn(box, L.dataset.tml); }); return; }
  const f = e.target.closest("[data-tmf]");
  if (f) { const off = new Set((box.dataset.mkoff || "").split("\n").filter(Boolean)); f.checked ? off.delete(f.dataset.tmf) : off.add(f.dataset.tmf);
    box.dataset.mkoff = [...off].join("\n"); mzPSet(box, "mkoff", box.dataset.mkoff); const svg = box.querySelector(".mzw svg"); if (svg) mzHide(svg); tmlLegend(box); return; }
  const d = e.target.closest("[data-tmd]"); if (d) { box.dataset[d.dataset.tmd] = d.value; mzPSet(box, d.dataset.tmd, d.value); mzPSet(box, "range", ""); tmapLoad(box); }
});
// Layers: the layer chips, base map and symbols fold away above the map until asked for, so the map
// itself has the room. Kept per map.
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-tmlay]"); if (!b) return;
  const box = b.closest(".tmap"), on = !box.classList.contains("laysopen");
  box.classList.toggle("laysopen", on); b.setAttribute("aria-pressed", String(on)); mzPSet(box, "laysopen", on ? "1" : "");
});
// A map loads once it is shown (a hidden section has no size to shape it to), and again when its room changes much
// (the window resized, the phone turned).
const tmRO = new ResizeObserver(es => es.forEach(e => { const b = e.target, w = Math.round(e.contentRect.width); if (!w) return;
  const was = +(b.dataset.w || 0); if (!was || Math.abs(w - was) > 80) { b.dataset.w = w; tmapLoad(b); } }));
new MutationObserver(() => $$(".tmap:not([data-on])").forEach(b => { b.dataset.on = "1"; tmRO.observe(b); })).observe(document.body, { childList: true, subtree: true });
// The street map drawn (its marks and areas copied from the plain map): the layers that are off go off there too.
document.addEventListener("mzstreet", e => { const box = e.target.closest && e.target.closest(".tmap"); if (box) tmlApply(box); });
// Its marks come over a few at a time (mzStreetChunks): once all are there, the layers and filters set again over them.
document.addEventListener("mzmarksdone", e => { const box = e.target.closest && e.target.closest(".tmap"); if (box) tmlApply(box); });
/* Filling the incidents' last 180 days from GDELT: the estimate first, then it runs in the background; it can be
   stopped and goes on where it stopped. Every .incbf on the page shows the one fill. */
async function incbfLoad(el) {
  let v; try { v = await api("/api/incbf"); } catch (e) { el.innerHTML = `<span class="err">${esc(e.message)}</span>`; return; }
  const src = el.dataset.src || "", mine = (v.src || "") === src, all = src ? "" : " (all theaters)";
  const btn = (k, l) => `<button type="button" class="small" data-incbf="${k}">${l}</button>`;
  const prog = `${n(v.done)} of ${n(v.total)} · ${n(v.found)} added`;
  const was = el.dataset.state; el.dataset.state = v.state;
  if (v.state === "running") el.innerHTML = `Filling from GDELT: ${prog} ${btn("stop", "Stop")}`;
  else if (v.state === "stopped" && mine && v.left) el.innerHTML = `Fill stopped at ${prog}${v.msg ? ` <span class="err">${esc(v.msg)}</span>` : ""} ${btn("go", "Go on")}`;
  else if (v.state === "done" && mine) el.innerHTML = `Filled from GDELT: ${n(v.found)} added${v.at ? `, ${posted(v.at)}` : ""} ${btn("go", "Fill again")}`;
  else el.innerHTML = btn("go", `Fill the last 180 days${all}`);
  if (v.state === "running") setTimeout(() => el.isConnected && incbfLoad(el), 3000);
  else if (was === "running") { const box = el.closest(".tmap"); if (box) tmapLoad(box); }
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-incbf]"); if (!b) return;
  const el = b.closest(".incbf"), src = el.dataset.src || "";
  try {
    if (b.dataset.incbf === "stop") await post("/api/incbf/stop");
    else { if (!await askData("incbf", { src }, null, "Fill")) return; await post("/api/incbf/start", { src }); }
  } catch (err) { toast(err.message); }
  $$(".incbf").forEach(x => x.isConnected && !x.hidden && incbfLoad(x));
});
// The dashboards: a theater or a command opens as its line, a small card menu of its pages, and the
// page picked under it. Situation Room comes first and is laid out the same on every one: the panels below in this
// order, each its natural height, packed in columns so there are no gaps; a panel with nothing in it drops out.
// What Situation Room shows has no card of its own. A page with nothing in it has no card.
const SIT_ORDER = ["season", "staff", "wire", "cip", "off", "adv", "hum", "cal"];
// The season's panel: its war events, strikes, drones and missiles so far against the season before, a day against a day.
function seasonHtml(S) {
  if (!S) return "";
  const d = x => new Date(x * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const P = S.prev, row = (l, a, b) => `<tr><td>${l}</td><td class="num"><b>${n(a)}</b></td>${P ? `<td class="num muted">${n(b)}</td>` : ""}</tr>`;
  return `<h3>${esc(S.label)} <span class="muted">day ${n(S.day)} of ${n(S.days)}</span></h3>
    <p class="small muted">Since ${esc(d(S.start))}: ${n(S.now.per_day)} war events a day${P ? `, against ${n(P.per_day)} in the ${esc(P.label.toLowerCase())}${P.partial ? ` (held from ${esc(d(P.held_from))})` : ""}` : `; Piquet holds nothing from the season before`}.</p>
    <div class="tbl"><table class="small"><thead><tr><th></th><th class="num">So far</th>${P ? `<th class="num">${esc(P.label.replace(/ offensive.*/, ""))}</th>` : ""}</tr></thead><tbody>
      ${row("War events", S.now.events, P && P.events)}${row("Strike events", S.now.strikes, P && P.strikes)}</tbody></table></div>`;
}
function sitRoom(P, fit) {
  return `<div class="sitgrid${fit ? " sitfit" : ""}">${SIT_ORDER.map(k => P[k] && P[k].trim() ? `<section class="sitp sit-${k}" data-sit="${k}">${P[k]}</section>` : "").join("")}</div>`;
}
// A command's Situation Room fits the window: its grid is as tall as the room left under it, and each card
// scrolls inside itself, so the dashboard never needs the page scrolled.
function sitFit() {
  for (const g of document.querySelectorAll(".sitgrid.sitfit")) {
    if (!g.offsetParent) continue;
    // Narrower than its three-column layout it is one column of cards that grows with them (a fixed height would push
    // the columns out sideways).
    if (!matchMedia("(min-width: 900px)").matches) { g.style.height = ""; continue; }
    const box = g.closest(".wpbody"), bottom = box ? box.getBoundingClientRect().bottom : innerHeight;
    g.style.height = Math.max(420, bottom - g.getBoundingClientRect().top - 12) + "px";
  }
}
addEventListener("resize", () => { clearTimeout(sitFit.t); sitFit.t = setTimeout(sitFit, 150); });
// The calendar as a small box: the next few dates (filled by calMiniFill), the full calendar on the HUB and War Room.
const calMini = (page, tag) => `<h3>Calendar</h3><div class="calmini" data-calmpage="${esc(page)}" data-calmtag="${esc(tag)}">${loaderHtml()}</div>`;
async function calMiniFill(root) {
  for (const el of (root || document).querySelectorAll("[data-calmpage]")) {
    let d; try { d = await api(`/api/calendar?page=${encodeURIComponent(el.dataset.calmpage)}&days=60&tag=${encodeURIComponent(el.dataset.calmtag)}`); } catch (e) { el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; continue; }
    const rows = (d.items || []).slice(0, 7), when = x => x.days === 0 ? "Today" : x.days === 1 ? "Tomorrow" : `in ${x.days} days`;
    el.innerHTML = rows.length ? `<div class="calmrows">${rows.map(x => `<div class="calmrow"><span class="calmd"><b>${esc(String(x.day || x.date || "").slice(0, 10))}</b><small>${when(x)}</small></span><span class="calmn">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)}</a>` : esc(x.name)}</span></div>`).join("")}</div>`
      : `<p class="small muted">Nothing in the next 60 days.</p>`;
  }
}
// Strikes: a theater's unique strikes, matched across the news, S2, ACLED and official figures, each counted
// once; corroborated beside all reported, by kind and over time; the night salvos with each source's claims; the check
// between sources; and every strike with its sources.
const SK = {};
function skCell(a, b) { return `<td class="num"><b>${n(a)}</b> <span class="muted">/ ${n(b)}</span></td>`; }
function skVia(v) { return { news: "News", s2: "S2", acled: "ACLED", ucdp: "UCDP", official: "Official" }[v] || v; }
function skSrcs(x) {
  return x.srcs.map(s => `<li><span class="badge">${esc(skVia(s.via))}</span> ${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.label || s.url)}</a>` : esc(s.label || "")}<span class="small muted"> · ${esc(s.day || "")}${s.place && s.place !== x.place ? ` · ${esc(s.place)}` : ""}${s.layers ? ` · ${esc(s.layers.join(", "))}` : ""}${s.outlets > 1 ? ` · ${n(s.outlets)} outlets` : ""}</span>${(s.links || []).slice(1).map((u, i) => ` <a class="small" href="${esc(u)}" target="_blank" rel="noopener noreferrer">[${i + 2}]</a>`).join("")}</li>`).join("");
}
function skRow(x, S) {
  return `<details class="skrow sk-${esc(x.level)}"><summary><span class="skday">${esc(x.day)}</span> <b>${esc(x.kinds.map(k => (S.kinds[k] || k).replace(/ strikes$/, "")).join(", "))}</b>
    ${esc(x.place || x.country || "")}${x.prec === "country" ? ` <span class="small muted">(country only)</span>` : x.prec === "province" ? ` <span class="small muted">(province)</span>` : ""}
    <span class="badge sklv">${esc(x.level)}</span>${x.srcs.map(s => `<span class="badge skv">${esc(skVia(s.via))}</span>`).join("")}${x.absorbed ? ` <span class="small muted">+${n(x.absorbed)} unplaced</span>` : ""}</summary>
    <ul class="small sksrc">${skSrcs(x)}</ul></details>`;
}
function skClaim(c, k) {
  if (!c) return "–";
  const v = c[k]; return v == null ? "–" : Array.isArray(v) ? (v[0] === v[1] ? n(v[0]) : `${n(v[0])}–${n(v[1])}`) : n(v);
}
function strikesHtml(S, tid) {
  if (!S || S.error) return S && S.error ? `<p class="small err">${esc(S.error)}</p>` : "";
  const st = SK[tid] || {}, can = typeof accCan !== "function" || accCan("pull");
  const kinds = Object.keys(S.w30.by_kind).length ? Object.keys(S.kinds).filter(k => S.w30.by_kind[k] || S.w7.by_kind[k]) : [];
  const max = Math.max(1, ...S.series.map(x => x.all));
  const opt = (v, cur, l) => `<option value="${esc(v)}"${v === (cur || "") ? " selected" : ""}>${esc(l)}</option>`;
  const ss = S.salvo_sums, C = S.check;
  return `<div class="skbar row" style="flex-wrap:wrap;gap:8px">
      <label class="small">Window <select data-skf="days">${[7, 30, 90, 180, 365].map(d => opt(String(d), String(S.days), `Last ${d} days`)).join("")}</select></label>
      <label class="small">By <select data-skf="bucket">${[["day", "Day"], ["week", "Week"], ["month", "Month"], ["season", "Season"]].map(([v, l]) => opt(v, S.bucket, l)).join("")}</select></label>
      <span class="spacer"></span>${can ? `<button type="button" data-skrun="${esc(tid)}">Read sources now</button>` : ""}</div>
    <div class="kpis sitkpis">
      <div class="kpi"><b>${n(S.w7.corr)}</b><span>Corroborated, 7 days</span></div><div class="kpi"><b>${n(S.w7.all)}</b><span>All reported, 7 days</span></div>
      <div class="kpi"><b>${n(S.w30.corr)}</b><span>Corroborated, 30 days</span></div><div class="kpi"><b>${n(S.w30.all)}</b><span>All reported, 30 days</span></div>
      <div class="kpi"><b>${n(ss.nights)}</b><span>Salvos, last ${n(S.days)} days</span></div></div>
    ${kinds.length ? `<h3>By kind <span class="muted">corroborated / all reported</span></h3><div class="tbl"><table class="small"><thead><tr><th></th><th class="num">7 days</th><th class="num">30 days</th><th class="num">${n(S.days)} days</th></tr></thead><tbody>
      ${kinds.map(k => { const a = S.w7.by_kind[k] || {}, b = S.w30.by_kind[k] || {}, c = S.win.by_kind[k] || {}; return `<tr><td>${esc(S.kinds[k])}</td>${skCell(a.corr, a.all)}${skCell(b.corr, b.all)}${skCell(c.corr, c.all)}</tr>`; }).join("")}
      <tr><th>Unique strikes</th>${skCell(S.w7.corr, S.w7.all)}${skCell(S.w30.corr, S.w30.all)}${skCell(S.win.corr, S.win.all)}</tr></tbody></table></div>` : `<p class="small muted">No strikes held for the last 30 days.</p>`}
    ${S.series.some(x => x.all) ? `<h3>Over time <span class="muted">by ${esc(S.bucket)}</span></h3><div class="skseries">${S.series.map(x => `<div class="skbarc" title="${esc(x.label)}: ${n(x.all)} reported, ${n(x.corr)} corroborated"><i style="height:${(x.all / max * 100).toFixed(1)}%"></i><b style="height:${(x.corr / max * 100).toFixed(1)}%"></b><span>${esc(x.label)}</span></div>`).join("")}</div>` : ""}
    ${S.salvos.length ? `<h3>Salvos <span class="muted">launched and downed, as claimed</span></h3><div class="tbl"><table class="small"><thead><tr><th>Night</th><th>By</th><th>At</th><th class="num">Drones</th><th class="num">Downed</th><th class="num">Missiles</th><th class="num">Downed</th><th>Source</th><th class="num">Strikes</th></tr></thead><tbody>
      ${S.salvos.map(v => ["official", "news"].filter(k => v.claims[k]).map((k, i) => `<tr${i ? ' class="skalt"' : ""}><td>${i ? "" : esc(v.night)}</td><td>${i ? "" : esc(v.side || "")}</td><td>${i ? "" : esc(v.place || v.target || "")}${!i && v.prec === "country" ? ' <span class="muted">(country)</span>' : ""}</td>
        <td class="num">${skClaim(v.claims[k], "drones")}</td><td class="num">${skClaim(v.claims[k], "drones_down")}</td><td class="num">${skClaim(v.claims[k], "missiles")}</td><td class="num">${skClaim(v.claims[k], "missiles_down")}</td>
        <td>${k === "official" ? v.srcs.filter(s => s.via === "official").map(s => s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.label)}</a>` : esc(s.label)).join(", ") : v.srcs.filter(s => s.via === "news").map((s, j) => `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer" title="${esc(s.label)}">[${j + 1}]</a>`).join(" ")}</td>
        <td class="num">${i ? "" : n(v.n)}</td></tr>`).join("")).join("")}
      <tr><th colspan="3">Total</th>${["drones", "drones_down", "missiles", "missiles_down"].map(k => `<td class="num">${ss.official[k] != null ? `<b>${n(ss.official[k])}</b>` : ""}${ss.news[k] ? `<div class="muted">${ss.news[k][0] === ss.news[k][1] ? n(ss.news[k][0]) : `${n(ss.news[k][0])}–${n(ss.news[k][1])}`}</div>` : ""}</td>`).join("")}<td class="small muted">${ss.nights_official ? `official on ${n(ss.nights_official)} of ${n(ss.nights)} nights; news below` : "news"}</td><td></td></tr></tbody></table></div>` : ""}
    ${C.rows.length ? `<h3>Sources against each other <span class="muted">${esc(C.from)} to ${esc(C.to)}, the days all of them cover</span></h3><div class="tbl"><table class="small"><thead><tr><th></th><th class="num">Strikes logged</th><th class="num">Only this source</th><th>Holds</th></tr></thead><tbody>
      ${C.rows.map(r => `<tr><td>${esc(r.label)}</td><td class="num">${n(r.logged)}</td><td class="num">${n(r.only)}</td><td class="small muted">${esc(r.held[0])} to ${esc(r.held[1])}</td></tr>`).join("")}
      ${C.pairs.map(p => `<tr><td>${esc(p.a)} and ${esc(p.b)}</td><td class="num">${n(p.both)}</td><td></td><td></td></tr>`).join("")}</tbody></table></div>
      ${C.vias.map(v => (C.gaps[v] || []).length ? `<details class="skgap"><summary>Only ${esc(S.vias[v])}: ${n(C.rows.find(r => r.via === v).only)}</summary>${C.gaps[v].map(x => skRow(x, S)).join("")}</details>` : "").join("")}` : ""}
    ${(S.tallies || []).length ? skTallies(S) : ""}
    <h3>Strikes <span class="muted">${n(S.listed)}</span></h3>
    <div class="row small" style="flex-wrap:wrap;gap:8px"><label>Level <select data-skf="level">${opt("", st.level, "Any")}${Object.entries(S.levels).map(([k, l]) => opt(k, st.level, l)).join("")}</select></label>
      <label>Kind <select data-skf="kind">${opt("", st.kind, "Any")}${Object.entries(S.kinds).map(([k, l]) => opt(k, st.kind, l)).join("")}</select></label></div>
    <div class="sklist">${S.list.map(x => skRow(x, S)).join("") || `<p class="small muted">None.</p>`}</div>
    <p class="small muted">${[S.built ? `Matched ${dtg(S.built)}` : "", ...(S.s2 || []).filter(l => l.strikes).map(l => `S2 ${l.title}: ${n(l.strikes)} strikes${l.at ? `, read ${ago(l.at)}` : ""}${l.error ? ` (${l.error})` : ""}`),
      S.official && S.official.line ? S.official.line : ""].filter(Boolean).map(esc).join(" · ")}</p>`;
}
function skTallies(S) {
  return `<h3>Report tallies <span class="muted">against the strikes held for the same days</span></h3><div class="tbl"><table class="small"><thead><tr><th>Report</th><th>Period</th><th>Figure</th><th class="num">Report</th><th class="num">Piquet</th></tr></thead><tbody>
    ${S.tallies.map(r => `<tr><td>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.publisher)}: ${esc(r.title)}</a>` : esc(`${r.publisher}: ${r.title}`)}${r.published ? ` <span class="muted">${esc(r.published)}</span>` : ""}</td>
      <td>${esc(r.d0)} to ${esc(r.d1)}</td><td>${esc(r.label)}</td><td class="num"><b>${n(r.value)}</b></td><td class="num">${r.ours == null ? "–" : n(r.ours)}${r.ours_note ? `<div class="muted">${esc(r.ours_note)}</div>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
}
async function skLoad(tid) {
  const st = SK[tid] || {}, q = new URLSearchParams({ t: tid, days: st.days || 30, bucket: st.bucket || "", level: st.level || "", kind: st.kind || "" });
  const box = document.querySelector(`[data-thdash="${CSS.escape(tid)}"] [data-thpage="strikes"] > .dbody`);
  if (!box) return;
  try { box.innerHTML = strikesHtml(await api(`/api/strikes?${q}`), tid); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
}
document.addEventListener("change", e => {
  const f = e.target.closest("[data-skf]"); if (!f) return;
  const tid = f.closest("[data-thdash]")?.dataset.thdash; if (!tid) return;
  SK[tid] = { ...(SK[tid] || {}), [f.dataset.skf]: f.value };
  if (f.dataset.skf === "days") SK[tid].bucket = "";
  skLoad(tid);
});
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-skrun]"); if (!b) return;
  if (!await askData("strikes", {}, null, "Read")) return;
  try { await api("/api/run?task=strikes", { method: "POST" }); toast("Reading the strike sources; the counts follow in a minute or two."); } catch (err) { toast(err.message); }
});
// The dashboard itself: every page of a theater or command is a card on show, no menu to
// pick from: Situation Room, the map and the events across the full width, the rest side by side (one column on a
// phone). Each card carries data-arr, so Arrange hides, sizes and orders it. pages [[key, label, count, html]]; a page
// with nothing in it has no card. A page's own first heading that only repeats its card's title is left out.
const TH_WIDE = new Set(["sit", "map", "events", "strikes", "base", "forces", "enc"]);
// Its cards are grouped in tabs (one run of 13 cards was too long): the overview first, the map on its
// own so it fills the window, then strikes, forces, events and the rest. The tab picked is kept per dashboard while
// the app is open; a hidden tab's cards are drawn but laid out only when shown (a map shapes itself then).
const TH_TABS = [["over", "Overview", ["sit", "actors", "sig", "theaters"]], ["map", "Map", ["map"]], ["strikes", "Strikes", ["strikes", "base"]],
  ["forces", "Forces", ["forces", "air", "enc", "trackers", "posture", "groups"]], ["events", "Events", ["events"]], ["more", "More", ["ioda", "unsc", "uscc", "prose"]]];
const THTAB = {};
const thTabOf = k => (TH_TABS.find(t => t[2].includes(k)) || TH_TABS[TH_TABS.length - 1])[0];
function dashHtml(id, line, pages) {
  pages = pages.filter(p => p[3] && p[3].trim());
  const body = (l, h) => { const t = `<h3>${esc(l)}</h3>`, x = h.trimStart(); return x.startsWith(t) ? x.slice(t.length) : h; };
  const tabs = TH_TABS.filter(t => pages.some(p => thTabOf(p[0]) === t[0])), cur = tabs.some(t => t[0] === THTAB[id]) ? THTAB[id] : (tabs[0] || [""])[0];
  return `<div class="thdash" data-thdash="${esc(id)}" data-thcur="${esc(cur)}">${line}
    ${tabs.length > 1 ? `<div class="tabstrip thtabs cards" role="tablist" aria-label="Sections">${tabs.map(([k, l]) => `<button type="button" role="tab" data-thtab="${k}" data-cmh="${esc(pages.filter(p => thTabOf(p[0]) === k).map(p => p[1]).join(" · "))}" aria-selected="${k === cur}" class="${k === cur ? "cur" : ""}">${esc(l)}</button>`).join("")}</div>` : ""}
    ${dashGrid([...tabs.map(([t]) => { const ps = pages.filter(p => thTabOf(p[0]) === t), counted = ps.filter(p => p[2]);
      return `<div class="thglance" style="--dw:12" data-thgrp="${t}"${t === cur ? "" : " hidden"}>${tabSlim(counted.length ? counted.map(p => ({ v: p[2], l: p[1] })) : [{ v: n(ps.length), l: ps.length === 1 ? "card" : "cards" }])}</div>`; }),
      ...pages.map(([k, l, c, h]) => dashCard({ key: "th-" + k, title: l, srcs: c ? String(c) : null, w: TH_WIDE.has(k) || thTabOf(k) === "map" ? 12 : 6, cls: "thpg", attrs: `data-thpage="${k}" data-thgrp="${thTabOf(k)}"${thTabOf(k) === cur ? "" : " hidden"}`, body: body(l, h) }))], "thgrid")}</div>`;
}
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-thtab]"); if (!b) return;
  const d = b.closest(".thdash"), k = b.dataset.thtab; THTAB[d.dataset.thdash] = k; d.dataset.thcur = k;
  d.querySelectorAll("[data-thtab]").forEach(x => { const on = x === b; x.classList.toggle("cur", on); x.setAttribute("aria-selected", String(on)); });
  d.querySelectorAll(":scope > .thgrid > [data-thgrp]").forEach(c => { c.hidden = c.dataset.thgrp !== k; });
  const sc = d.closest(".wpbody, .fwscroll"); if (sc) sc.scrollTop = 0;
  if (typeof hdFold === "function") hdFold(false);
  if (typeof fitSoon === "function") fitSoon();
});
async function theaterView(w) {
  let t, sig;
  try { [t, sig] = await Promise.all([api(`/api/theater?id=${encodeURIComponent(w.id)}`), sigLoad("theater", w.id)]); } catch (e) { return `<div class="empty">${esc(e.message)}</div>`; }
  const q = `kind=theater&key=${encodeURIComponent(w.id)}`, opt = p => p.catch(() => null);
  const [pla, air, outs, adv, actors, un, hum, off, sk] = await Promise.all([(t.countries || []).includes("Taiwan") ? opt(api("/api/pla")) : null, opt(api(`/api/aircraft?${q}`)),
    opt(api(`/api/outages?${q}`)), opt(api(`/api/advisories?${q}`)), opt(api(`/api/actors?id=${encodeURIComponent(w.id)}`)), opt(api(`/api/unsc?${q}`)), opt(api(`/api/displaced?${q}`)), offParts("theater=" + w.id),
    opt(api(`/api/strikes?${new URLSearchParams({ t: w.id, days: (SK[w.id] || {}).days || 30, bucket: (SK[w.id] || {}).bucket || "", level: (SK[w.id] || {}).level || "", kind: (SK[w.id] || {}).kind || "" })}`))]);
  const ec = await opt(api(`/api/encounters?days=30&key=${encodeURIComponent(w.id)}`));
  const wire = (w.wire || []).length ? `<h3>The Wire</h3>${w.wire.map(x => `<div class="note"><b>${esc(x.label)}:</b> ${esc(x.text)}${x.analyst ? `<div class="small" style="margin-top:4px"><b>S2 analyst comment</b> (their assessment): ${esc(x.analyst)}</div>` : ""}</div>`).join("")}` : "";
  const staff = (w.stats || []).map(x => `<h3>${esc(x.name)} <span class="muted">${esc(x.date || "")}, their claim</span></h3><div class="kpis sitkpis">${x.rows.slice(0, 12).map(r => `<div class="kpi"><b>${n(r.total)}</b><span>${esc(r.label)}${r.day ? ` (+${n(r.day)})` : ""}</span></div>`).join("")}</div>`).join("");
  const ev = t.events || [], tr = w.tracks || [], cip = w.cip || [];
  const cipP = cip.length ? `<h3>S2 CIP reports <span class="muted">${n(cip.length)}</span></h3><div class="list">${cip.slice(0, 8).map(i => `<div class="li"><div class="lt">${esc(i.title)}</div><div class="lm">${[i.layer, i.ts ? `${dtg(i.ts)} (${ago(i.ts)})` : "", [i.state, i.country].filter(Boolean).join(", ")].filter(Boolean).map(esc).join(" · ")}</div></div>`).join("")}</div>` : "";
  const line = `<div class="thline ev-stripe ${t.level || ""}"><span class="lv ${t.level || ""}">${t.level || "QUIET"}</span><span class="kind">${esc(t.kind)}</span>${t.season ? `<span class="badge season">${esc(t.season.label)}, day ${n(t.season.day)}</span>` : ""}${comBadges(t.commands)}${cfrBadges(t.cfr)}
      <span class="small muted">${flagRow(t.countries, 4)}${esc(t.countries.join(", "))}</span>${t.defcon ? `<a class="small" href="${esc(t.defcon)}" target="_blank" rel="noopener noreferrer">DEFCON Level's map</a>` : ""}<span class="spacer"></span>${spreadBtns("w:" + w.id)}</div>`;
  return dashHtml(w.id, line, [
    ["sit", "Situation Room", "", sitRoom({ season: seasonHtml(t.season), staff, wire, cip: cipP, off: off.off, adv: advHtml(adv), hum: humHtml(hum), cal: calMini("war", w.id) })],
    ["actors", "Key actors", "", actorsHtml(actors) + sigTable(sig)],
    ["map", "Map", "", tmapBox("w:" + w.id)],
    ["strikes", "Strikes", sk && sk.w30 && sk.w30.all ? n(sk.w30.all) : "", sk && (sk.w30.all || sk.salvos.length || (sk.tallies || []).length) ? strikesHtml(sk, w.id) : ""],
    ["air", "Aircraft", air && air.n ? n(air.n) : "", plaHtml(pla) + airHtml(air, accCan("pull"))],
    ["enc", "Close encounters", ec && ec.total ? n(ec.total) : "", ec && ((ec.records || []).length || (ec.areas || []).length) ? encountersHtml(ec) : ""],
    ["ioda", "Internet outages", "", iodaHtml(outs)],
    ["unsc", "UN Security Council", "", unscHtml(un)],
    ["base", "Baseline", "", `<h3>Running totals</h3>${baselineBtn(w)}${battleTable(w.battle, w.id)}`],
    ["forces", "Forces", (w.forces || []).length ? n(w.forces.length) : "", forcesList(w.forces, w.id)],
    ["trackers", "Trackers", tr.length ? n(tr.length) : "", tr.length ? `<h3>Trackers <span class="muted">straight from the source, last 36 hours</span></h3><div class="list">${tr.map(x => `<div class="li"><div class="lt"><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></div><div class="lm">${esc(x.name)}${x.claims ? " (their claim)" : ""} · ${posted(x.ts)}</div></div>`).join("")}</div>` : ""],
    ["events", "Events", n(ev.length), `<h3>Events</h3><div class="grid tight">${ev.map(card).join("") || '<div class="empty">None in the window.</div>'}</div>`],
    ["uscc", "USCC", "", off.uscc],
    ["prose", "PROSE", "", `<h3>PROSE Reports</h3><div class="encbox" data-encth="${esc(w.id)}"></div>`],
  ]);
}
async function theaterManage() {
  let M;
  try { M = await api("/api/theaters"); } catch (e) { toast(e.message); return; }
  const card = t => `<button type="button" class="ccard" data-thedit="${esc(t.id)}"><b>${esc(t.name)}</b><span>${esc([t.kind, t.custom ? "added by you" : ""].filter(Boolean).join(" · "))}</span><span>${esc((t.countries || []).join(", "))}</span></button>`;
  const live = M.theaters.filter(t => !t.retired), gone = M.theaters.filter(t => t.retired);
  const dlg = cardPop("Theaters", `<div class="ccards"><button type="button" class="ccard thadd" data-thedit=""><b>${ICON.plus}Add a theater</b></button>${live.map(card).join("")}</div>
    ${gone.length ? `<h3>Retired</h3><div class="ccards">${gone.map(card).join("")}</div>` : ""}`, "thpop");
  dlg.classList.add("wide");
  dlg.querySelectorAll("[data-thedit]").forEach(b => b.onclick = () => theaterEdit(M, M.theaters.find(t => t.id === b.dataset.thedit)));
}
function theaterEdit(M, t) {
  const isNew = !t;
  t = t || { id: "", name: "", kind: "war", countries: [], terms: [], strong: [], near: [], sides: {} };
  const sides = Object.entries(t.sides || {}).map(([k, v]) => `${k}: ${v.join(", ")}`).join("\n");
  const dlg = cardPop(t.id ? `Edit ${t.name}` : "Add a theater", `<div class="form">
    <label>Name<input name="th_name" value="${esc(t.name)}"></label>
    <label>Kind<select name="th_kind">${M.kinds.map(k => `<option${k === t.kind ? " selected" : ""}>${k}</option>`).join("")}</select></label>
    <label>Countries<input name="th_countries" list="thcountries" value="${esc((t.countries || []).join(", "))}"></label>
    <datalist id="thcountries">${M.countries.map(c => `<option value="${esc(c)}">`).join("")}</datalist>
    <label>Places<input name="th_terms" value="${esc((t.terms || []).join(", "))}"></label>
    <label>Groups and forces, enough on their own<input name="th_strong" value="${esc((t.strong || []).join(", "))}"></label>
    <label>Around it: countries and waters<input name="th_near" list="thcountries" value="${esc((t.near || []).join(", "))}"></label>
    <label>Sides, one a line: name: the words that name it<textarea name="th_sides" rows="4">${esc(sides)}</textarea></label>
    <label>Wikidata items of the conflict (Q numbers), for its Key actors<input name="th_wd" value="${esc((t.wikidata || []).join(", "))}" placeholder="Q110999040"></label>
    <label>Military symbols, friendly here<input name="th_affF" value="${esc(Object.keys(t.aff || {}).filter(k => t.aff[k] === "F").join(", "))}" placeholder="As the rule: the U.S. and its allies"></label>
    <label>Military symbols, hostile here<input name="th_affH" value="${esc(Object.keys(t.aff || {}).filter(k => t.aff[k] === "H").join(", "))}" placeholder="As the rule: Russia, China, Iran, North Korea, FTO groups"></label>
    <label>Military symbols, neutral here<input name="th_affN" value="${esc(Object.keys(t.aff || {}).filter(k => t.aff[k] === "N").join(", "))}"></label></div>
    <div class="row"><button type="button" class="primary" id="thsave">Save</button><button type="button" id="thback">Back to theaters</button><span class="spacer"></span>
      ${isNew ? "" : `<button type="button" id="thret">${t.retired ? "Bring back" : "Retire"}</button>${t.custom ? `<button type="button" class="danger" id="thdel">Delete</button>` : ""}`}</div>`, "thpop");
  dlg.classList.add("wide");
  const v = k => dlg.querySelector(`[name="${k}"]`).value;
  dlg.querySelector("#thback").onclick = () => theaterManage();
  const ret = dlg.querySelector("#thret");
  if (ret) ret.onclick = async () => { try { await post("/api/theaters/retire", { id: t.id, retired: !t.retired }); WAR_AT = 0; theaterManage(); loadWar(); } catch (e) { toast(e.message); } };
  const del = dlg.querySelector("#thdel");
  if (del) del.onclick = async () => { if (!await confirmDo("Delete this theater?", "<p>Its battle totals stay in the ledger until they age out.</p>", "Delete")) return;
    try { await post("/api/theaters/delete", { id: t.id }); WAR_AT = 0; theaterManage(); loadWar(); } catch (e) { toast(e.message); } };
  dlg.querySelector("#thsave").onclick = async () => {
    const sd = {};
    v("th_sides").split("\n").forEach(l => { const i = l.indexOf(":"); if (i > 0) sd[l.slice(0, i).trim()] = l.slice(i + 1).split(",").map(x => x.trim()).filter(Boolean); });
    try {
      const aff = {}; ["F", "H", "N"].forEach(a => v("th_aff" + a).split(",").map(x => x.trim()).filter(Boolean).forEach(x => { aff[x] = a; }));
      const r = await post("/api/theaters/save", { id: t.id, name: v("th_name"), kind: v("th_kind"), countries: v("th_countries"), terms: v("th_terms"), strong: v("th_strong"), near: v("th_near"), sides: sd, wikidata: v("th_wd"), aff });
      toast(`${r.name} saved. It fills in at the next analysis; press Establish baseline on its Baseline page for figures to date.`);
      WAR_AT = 0; theaterManage(); loadWar();
    } catch (e) { toast(e.message); }
  };
}

/* ================= Commands ================= */
/* The world as the U.S. military divides it: All commands, or one command's own tab (#command=<id>), and
   Manage commands to move a country or add waters. */
let COMS = null, COMS_AT = 0;
const comN = (v, unit, force, com, src) => `<button type="button" class="depn" data-depwhy="${esc(force)}" data-depcom="${esc(com)}" data-depsrc="${esc(src || "")}">${n(v)}${unit ? " " + unit : ""}</button>`;
function comCard(c) {
  const th = c.theaters || [], lit = th.filter(t => t.level);
  return `<article class="card comcard" data-comtab="${esc(c.id)}" tabindex="0" role="button" aria-label="${esc(c.name)}" style="--cc:${esc(c.color || "#4A5568")}">
    <div class="c-top"><span class="comsw"></span><b>${esc(c.short)}</b><span class="kind">${esc(c.name)}</span></div>
    <div class="small muted">${esc(c.hq || "")}</div>${c.leader ? `<div class="small">${esc(c.leader)}${c.since ? ` <span class="faint">since ${esc(c.since)}</span>` : ""}</div>` : ""}
    ${c.newest ? `<p class="lead small"><a href="${esc(c.newest.url)}" target="_blank" rel="noopener noreferrer">${esc(c.newest.title)}</a> <span class="faint">(${esc(c.newest.src)}${c.newest.ts ? ", " + posted(c.newest.ts) : ""})</span></p>` : ""}
    ${c.kind === "area" ? `<div class="c-stats"><div class="st"><b>${n(th.length)}</b><span>theaters</span></div><div class="st"><b>${n(c.us_active)}</b><span>active duty</span></div>
      ${c.has_guard ? `<div class="st"><b>${n(c.us_guard)}</b><span>Guard and Reserve</span></div>` : ""}<div class="st"><b>${n(c.ships)}</b><span>carriers and amphibs</span></div>
      <div class="st"><b>${n(c.others)}</b><span>other forces</span></div></div>
      ${lit.length ? `<div class="small comth">${lit.slice(0, 6).map(t => `<span><span class="dot ${t.level}"></span>${esc(t.name)}</span>`).join("")}${lit.length > 6 ? `<span class="faint">+${lit.length - 6}</span>` : ""}</div>` : ""}` : ""}</article>`;
}
async function loadCommands() {
  if (!COMS || Date.now() - COMS_AT > 60000) { COMS = await api("/api/commands"); COMS_AT = Date.now(); }
  const d = COMS, h = location.hash, cur = h.startsWith("#command=") ? decodeURIComponent(h.slice(9)) : "";
  const area = d.commands.filter(c => c.kind === "area"), fn = d.commands.filter(c => c.kind !== "area");
  const tabs = headPick("Command", "#command=", "#commands", cur, [["", [["", "All commands"]]], ["Area commands", area.map(c => [c.id, `${c.short} · ${c.name}`])], ["Functional commands", fn.map(c => [c.id, `${c.short} · ${c.name}`])]]);
  const head = `<div class="vhead vtabs"><div><h1 class="sr">Commands</h1>${tabs}</div><span class="spacer"></span><button type="button" id="comrefresh">${ICON.refresh}Refresh</button><button type="button" id="commanage" data-vmore>Manage commands</button></div>`;
  const asof = Object.entries(d.asof || {}).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(", ");
  const box = $("#v-commands");
  {
    box.innerHTML = head + `<div class="fwin"><div class="fwscroll">${dashGrid([
      d.svg ? dashCard({ key: "com-map", title: "Areas of responsibility", srcs: asof ? `official counts as of ${asof}` : null,
        body: `<div class="depwrap depmap">${d.svg}</div><p class="dpg small">${area.map(c => `<span class="comkey"><i style="background:${esc(c.color)}"></i>${esc(c.short)}</span>`).join(" ")}</p>` }) : "",
      dashCard({ key: "com-area", title: "Area commands", srcs: String(area.length), body: `<div class="grid">${area.map(comCard).join("")}</div>` }),
      dashCard({ key: "com-fn", title: "Functional commands", srcs: String(fn.length), body: `<div class="grid tight">${fn.map(comCard).join("")}</div>` }),
    ])}</div></div>`;
  }
  // A command opens as a popup over all of them, its sections as tabs.
  if (cur) {
    let c, pop; try { c = await api(`/api/command?id=${encodeURIComponent(cur)}`); } catch (e) { pop = winPop("Command", `<div class="empty">${esc(e.message)}</div>`, "#commands", "command"); }
    if (c) pop = winPop(`${c.short} · ${c.name}`, await commandView(c), "#commands", "command", ".th-none");
    box.querySelector(".fwin").appendChild(pop);
  }
  fixWin(); calFill(box); calMiniFill(box); ecAreaFill(box); balSecs(box); requestAnimationFrame(sitFit);
  const eb = box.querySelector("[data-encth]"); if (eb) encFill(eb, eb.dataset.encth);
  box.querySelectorAll("[data-comtab]").forEach(b => { const go = () => { location.hash = b.dataset.comtab ? "#command=" + encodeURIComponent(b.dataset.comtab) : "#commands"; };
    b.onclick = go; if (b.tagName !== "BUTTON") b.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }; });
  box.querySelectorAll("[data-comgroup]").forEach(b => b.onclick = () => { location.hash = "#group=" + encodeURIComponent(b.dataset.comgroup); });
  box.querySelectorAll("[data-comkeys]").forEach(b => b.onclick = () => openSettings("Free keys"));
  $("#comrefresh").onclick = async () => { if (!await askData("task", { task: "commands" }, null, "Refresh")) return;
    try { await api("/api/run?task=commands", { method: "POST" }); toast("Refreshing the commands"); pullStarted("Refreshing the commands"); setTimeout(() => { COMS_AT = 0; if (view() === "commands") loadCommands(); }, 20000); } catch (e) { toast(e.message); } };
  $("#commanage").onclick = commandManage;
}
// A command's U.S. forces, a row a country: DMDC's assigned active duty with its Guard and Reserve and civilians, then
// every other basis from the news, the official figures and ships' crews, and the total counted from them.
function comUS(us, cid) {
  const g = us.grid || [], dm = Object.fromEntries((us.rows || []).map(r => [r.where, r]));
  const where = [...new Set([...g.map(r => r.where), ...(us.rows || []).map(r => r.where)])];
  if (!where.length) return `<p class="small muted">No U.S. count in this area.</p>`;
  const by = Object.fromEntries(g.map(r => [r.where, r])), gd = us.has_guard;
  const rows = where.map(w => ({ w, r: by[w] || { cells: {}, total: 0, official: true }, d: dm[w] })).sort((a, b) => b.r.total - a.r.total);
  const tot = rows.reduce((a, x) => a + x.r.total, 0);
  return `<div class="tablewrap"><table class="deptab dgrid"><thead><tr><th>Where</th>${DEPB.map(([k, l]) => `<th class="num">${k === "assigned" ? "Assigned (permanent), active duty" : l}</th>${k === "assigned" && gd ? `<th class="num">Guard and Reserve</th><th class="num">DoD civilians</th>` : ""}`).join("")}<th class="num">Total</th></tr></thead>
    <tbody>${rows.map(({ w, r, d }) => `<tr><td>${flagRow([w], 1)}${esc(w)}</td>${DEPB.map(([k]) => depCell(r.cells[k], k, { force: "United States", where: w }) + (k === "assigned" && gd ? `<td class="num" title="${esc(d ? d.guard_detail : "")}">${d && d.guard != null ? n(d.guard) : "–"}</td><td class="num">${d && d.civ != null ? n(d.civ) : "–"}</td>` : "")).join("")}
      <td class="num"><b>${n(r.total)}</b>${r.official ? "" : `<div class="small faint">includes estimates</div>`}</td></tr>`).join("")}
      ${(us.uncounted || []).map(p => `<tr class="dgunc"><td>${flagRow([p.where], 1)}${esc(p.where)}</td><td colspan="${DEPB.length + (gd ? 2 : 0) + 1}" class="small">Present, not counted: ${esc(p.site)}, ${esc(p.what)}. <a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.source)}</a></td></tr>`).join("")}</tbody>
    <tfoot><tr><td><b>Total</b></td>${DEPB.map(([k]) => `<td class="num">${k === "assigned" ? `<b>${comN(us.active, "", "United States", cid, "official")}</b>` : ""}</td>${k === "assigned" && gd ? `<td class="num"><b>${n(us.guard)}</b></td><td class="num"><b>${n(us.civ)}</b></td>` : ""}`).join("")}<td class="num"><b>${comN(tot, "", "United States", cid)}</b></td></tr></tfoot></table></div>`;
}
async function commandView(c) {
  const line = `<div class="thline ev-stripe" style="border-left-color:${esc(c.color || "var(--routine)")}"><b>${esc(c.short)}</b><span class="kind">${c.kind === "area" ? "area command" : "functional command"}</span>${c.edited ? `<span class="faint">edited by you</span>` : ""}
      <span class="small">${esc(c.name)}</span><span class="small muted">${esc(c.hq || "")}</span>${comLeader(c)}<span class="spacer"></span>${c.kind === "area" ? spreadBtns("c:" + c.id) : ""}</div>`;
  if (c.kind !== "area") return dashHtml("c:" + c.id, line, [["sit", "Situation Room", "", sitRoom({ wire: comSaid(c, false, "h3") })], ["posture", "Posture", "", comPosture(c, "h3")]]);
  if (!WAR || Date.now() - WAR_AT > 60000) { try { WAR = await api("/api/war"); WAR_AT = Date.now(); } catch (_) { WAR = WAR || { theaters: [] }; } }
  const us = c.us, live = (WAR.theaters || []).filter(t => c.theaters.some(x => x.id === t.id));
  const asof = Object.entries(c.asof || {}).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(", ");
  const short = id => (COMS && COMS.commands.find(x => x.id === id) || {}).short || id;
  const shared = t => { const x = c.theaters.find(y => y.id === t.id); return x && x.shared.length ? `<div class="small faint">Shared with ${esc(x.shared.map(short).join(", "))}</div>` : ""; };
  const busy = live.filter(t => t.n_events || t.n_tracks), quiet = c.theaters.filter(t => !busy.some(w => w.id === t.id));
  const q = `kind=command&key=${encodeURIComponent(c.id)}`, opt = p => p.catch(() => null);
  const [sig, pla, air, outs, un, hum, adv, off] = await Promise.all([c.theaters.length ? opt(sigLoad("command", c.id)) : null,
    c.theaters.some(x => (x.countries || []).includes("Taiwan")) ? opt(api("/api/pla")) : null, c.theaters.length ? opt(api(`/api/aircraft?${q}`)) : null,
    opt(api(`/api/outages?${q}`)), opt(api(`/api/unsc?${q}`)), opt(api(`/api/displaced?${q}`)), opt(api(`/api/advisories?${q}`)), offParts("command=" + c.id)]);
  const ec = await opt(api(`/api/encounters?days=30&key=${encodeURIComponent("c:" + c.id)}`));
  const glance = `<h3>U.S. forces ${asof ? `<span class="muted">as of ${esc(asof)}</span>` : ""}</h3><div class="kpis sitkpis"><div class="kpi"><b>${n(c.theaters.length)}</b><span>theaters</span></div>
      <div class="kpi"><b>${us.active ? comN(us.active, "", "United States", c.id, "official") : 0}</b><span>U.S. assigned, active duty</span></div>
      ${Object.entries(us.bases || {}).filter(([, v]) => v).map(([b, v]) => `<div class="kpi"><b>${n(v)}</b><span>U.S. ${esc(us.base_names[b].toLowerCase())}, reported</span></div>`).join("")}
      ${us.has_guard ? `<div class="kpi"><b>${n(us.guard)}</b><span>Guard and Reserve</span></div>` : ""}
      <div class="kpi"><b>${n(us.ships.length)}</b><span>carriers and amphibs</span></div>${us.afloat ? `<div class="kpi"><b>${comN(us.afloat, "", "United States", c.id, "news")}</b><span>U.S. afloat, ships' crews</span></div>` : ""}<div class="kpi"><b>${n(c.others.length)}</b><span>other forces</span></div></div>`;
  const theaters = `<h3>Theaters</h3>${busy.length ? `<div class="grid">${busy.map(t => theaterCard(t).replace("</article>", shared(t) + "</article>")).join("")}</div>` : ""}
    ${quiet.length ? `<p class="small muted">Quiet: ${quiet.map(t => `<a href="#theater=${esc(t.id)}">${esc(t.name)}</a>`).join(", ")}</p>` : ""}${!c.theaters.length ? `<p class="small muted">No War Room theater in this area.</p>` : ""}`;
  const forces = `<h3>U.S. forces ${asof ? `<span class="muted">official counts as of ${esc(asof)}</span>` : ""}</h3>${comUS(us, c.id)}
    ${us.ships.length ? `<h3>Carriers and amphibious ships</h3><div class="list">${us.ships.map(s => `<div class="li"><div class="lt"><b>${esc(s.what)}</b> <span class="muted">${esc(s.where)}</span></div><div class="lm">${s.crew ? `<b>About ${n(s.crew)} aboard</b> <span class="faint">(Navy crew size)</span> ` : ""}${esc(s.detail)} ${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">USNI, ${esc(s.asof)}</a>` : ""}</div></div>`).join("")}</div>` : ""}`;
  const groups = c.groups.length ? `<h3>Groups</h3><div class="chips">${c.groups.map(g => `<button type="button" data-comgroup="${esc(g.id)}" title="${esc(g.members.join(", "))}">${esc(g.name)} <span class="muted">${g.n} of ${g.of}</span></button>`).join("")}</div>` : "";
  const area = `<details class="small comarea"><summary>${n(c.countries.length)} countries${c.seas.length ? ` and ${n(c.seas.length)} waters` : ""}</summary><p>${esc(c.countries.join(", "))}</p>${c.seas.length ? `<p class="muted">${esc(c.seas.join(", "))}</p>` : ""}</details>`;
  return dashHtml("c:" + c.id, line + area, [
    ["sit", "Situation Room", "", sitRoom({ staff: glance, wire: comSaid(c, false, "h3"), off: off.off, adv: advHtml(adv), hum: humHtml(hum), cal: calMini("all", "com:" + c.id) }, true)],
    ["sig", "Last 24h", "", sigTable(sig)],
    ["map", "Map", "", tmapBox("c:" + c.id)],
    ["air", "Aircraft", air && air.n ? n(air.n) : "", plaHtml(pla) + airHtml(air, accCan("pull"))],
    ["enc", "Close encounters", ec && ec.total ? n(ec.total) : "", ec && ((ec.records || []).length || (ec.areas || []).length) ? encountersHtml(ec) : ""],
    ["ioda", "Internet outages", "", iodaHtml(outs)],
    ["unsc", "UN Security Council", "", unscHtml(un)],
    ["theaters", "Theaters", c.theaters.length ? n(c.theaters.length) : "", theaters],
    ["forces", "U.S. forces", "", forces],
    ["posture", "Posture", "", comPosture(c, "h3")],
    ["groups", "Groups", c.groups.length ? n(c.groups.length) : "", groups],
    ["uscc", "USCC", "", off.uscc],
    ["prose", "PROSE", "", `<h3>PROSE Reports</h3><div class="encbox" data-encth="c:${esc(c.id)}"></div>`],
  ]);
}
function comLeader(c) {
  const l = c.leader || {};
  return l.leader ? `<div class="small">${esc(l.leader)}${l.since ? ` <span class="faint">since ${esc(l.since)}</span>` : ""} <span class="faint">· ${l.by === "you" ? "set by you" : `Wikidata${c.wd_at ? ", checked " + ago(c.wd_at) : ""}`}</span></div>`
    : c.wd_error ? `<div class="small err">Wikidata: ${esc(c.wd_error)}</div>` : "";
}
// What the command published itself (DVIDS, its own feed) with each source's state, then the news that names it.
function comSaid(c, posture = true, hd = "h2") {
  const S = c.sources || {}, st = [];
  st.push(c.dvids_key ? (S.dvids ? `DVIDS ${S.dvids.error ? `<span class="err">${esc(S.dvids.error)}</span>` : `${n(S.dvids.n)} · ${ago(S.dvids.at)}`}` : "DVIDS waiting for the next pull")
    : `DVIDS off <button type="button" class="small ghost" data-comkeys>Free keys</button>`);
  if (c.feed) st.push(S.feed ? `Feed ${S.feed.error ? `<span class="err">${esc(S.feed.error)}</span>` : S.feed.stale ? `stale, last item ${new Date(S.feed.newest * 1000).toLocaleDateString()}` : `${n(S.feed.n)} · ${ago(S.feed.at)}`}` : "Feed waiting for the next pull");
  const item = x => `<div class="li"><div class="lt"><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></div>
    <div class="lm">${[x.src === "DVIDS" ? "DVIDS" : c.short, x.by && x.by !== c.short ? x.by : "", x.where, x.ts ? posted(x.ts) : ""].filter(Boolean).map(esc).join(" · ")}</div>${x.descr ? `<div class="small muted">${esc(x.descr)}</div>` : ""}</div>`;
  return `<${hd}>From the command</${hd}><p class="small muted">${st.join(" · ")}</p>${(c.official || []).length ? `<div class="list">${c.official.slice(0, 12).map(item).join("")}</div>` : ""}
    <${hd}>In the news <span class="muted">last 14 days</span></${hd}>${(c.news || []).length ? `<div class="list">${c.news.map(x => `<div class="li"><div class="lt"><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></div>
      <div class="lm">${esc(x.source)} · ${posted(x.published)} · <span class="faint">${esc(x.named)}</span></div></div>`).join("")}</div>` : `<p class="small muted">Nothing held names ${esc(c.short)}.</p>`}
    ${posture ? comPosture(c, hd) : ""}`;
}
// Posture hearings before the House Armed Services Committee, each witness with a link to the written statement.
function comPosture(c, hd = "h2") {
  const P = c.posture || {}, hs = P.hearings || [];
  const st = [P.at ? `House Armed Services, checked ${ago(P.at)}` : "House Armed Services waiting for the next pull", P.error ? `<span class="err">${esc(P.error)}</span>` : "",
    P.senate ? `<a href="${esc(P.senate)}" target="_blank" rel="noopener noreferrer">Senate Armed Services hearings</a>` : ""].filter(Boolean);
  return `<${hd}>Posture statements to Congress</${hd}><p class="small muted">${st.join(" · ")}</p>${hs.length ? `<div class="list">${hs.map(h => `<div class="li"><div class="lt"><a href="${esc(h.url)}" target="_blank" rel="noopener noreferrer">${esc(h.title)}</a></div>
      <div class="lm">${esc([h.chamber, h.date].filter(Boolean).join(" · "))}</div>
      ${h.witnesses.map(w => `<div class="small${w.command === c.id ? "" : " muted"}">${w.pdf ? `<a href="${esc(w.pdf)}" target="_blank" rel="noopener noreferrer">${esc(w.name)}</a>` : esc(w.name)}${w.office ? ` <span class="faint">${esc(w.office)}</span>` : ""}</div>`).join("")}</div>`).join("")}</div>` : P.at ? `<p class="small muted">No posture hearing found for ${esc(c.short)}.</p>` : ""}`;
}
async function commandManage() {
  let M; try { M = await api("/api/commands/manage"); } catch (e) { toast(e.message); return; }
  const area = M.commands.filter(c => c.kind === "area");
  overlay("Commands", `<div class="form row" style="align-items:end;flex-wrap:wrap"><label>Move a country<input id="cmvc" list="cmplaces"></label>
      <label>to<select id="cmvto">${area.map(c => `<option value="${esc(c.id)}">${esc(c.short)}</option>`).join("")}</select></label><button type="button" class="primary" id="cmvgo">Move</button></div>
    <datalist id="cmplaces">${M.places.map(p => `<option value="${esc(p)}">`).join("")}</datalist>
    <div class="list">${M.commands.map(c => `<div class="li"><div class="lt"><b>${esc(c.short)}</b> <span class="muted small">${esc(c.name)}${c.edited ? ", edited by you" : ""}</span></div>
      ${c.kind === "area" ? `<div class="lm">${n((c.countries || []).length)} countries, ${n((c.seas || []).length)} waters</div>` : ""}
      <div class="row small" style="margin-top:4px"><button type="button" data-cmedit="${esc(c.id)}">Edit</button>${c.edited ? `<button type="button" data-cmreset="${esc(c.id)}">Back to the file</button>` : ""}</div></div>`).join("")}</div>`);
  const box = $("#ovp"), again = () => { COMS_AT = 0; commandManage(); if (view() === "commands") loadCommands(); };
  $("#cmvgo").onclick = async () => { const p = $("#cmvc").value.trim(), to = M.commands.find(c => c.id === $("#cmvto").value); if (!p || !to) return;
    try { await post("/api/commands/save", { id: to.id, countries: [...new Set([...(to.countries || []), p])] }); toast(`${p} is in ${to.short}`); again(); } catch (e) { toast(e.message); } };
  box.querySelectorAll("[data-cmreset]").forEach(b => b.onclick = async () => { try { await post("/api/commands/reset", { id: b.dataset.cmreset }); again(); } catch (e) { toast(e.message); } });
  box.querySelectorAll("[data-cmedit]").forEach(b => b.onclick = () => commandEdit(M, M.commands.find(c => c.id === b.dataset.cmedit)));
}
function commandEdit(M, c) {
  overlay(`Edit ${c.short}`, `<div class="form">
    <label>Name<input name="cm_name" value="${esc(c.name)}"></label><label>Short name<input name="cm_short" value="${esc(c.short)}"></label>
    <label>Headquarters<input name="cm_hq" value="${esc(c.hq || "")}"></label><label>Commander<input name="cm_leader" value="${esc(c.leader || "")}"></label><label>Since<input name="cm_since" type="date" value="${esc(c.leader_since || "")}"></label><label>Feed<input name="cm_feed" type="url" value="${esc(c.feed || "")}"></label>
    ${c.kind === "area" ? `<label>Countries<textarea name="cm_countries" rows="5">${esc((c.countries || []).join(", "))}</textarea></label>
    <label>Waters and regions<textarea name="cm_seas" rows="3">${esc((c.seas || []).join(", "))}</textarea></label>` : ""}</div>
    <div class="row"><button type="button" class="primary" id="cmsave">Save</button><button type="button" id="cmback">Back</button></div>`);
  const v = k => { const el = $(`#ovp [name="${k}"]`); return el ? el.value : undefined; };
  $("#cmback").onclick = commandManage;
  $("#cmsave").onclick = async () => {
    const b = { id: c.id, name: v("cm_name"), short: v("cm_short"), hq: v("cm_hq"), feed: v("cm_feed"), leader: v("cm_leader"), leader_since: v("cm_since") };
    if (c.kind === "area") { b.countries = v("cm_countries"); b.seas = v("cm_seas"); }
    try { await post("/api/commands/save", b); toast(`${b.short} saved`); COMS_AT = 0; commandManage(); if (view() === "commands") loadCommands(); } catch (e) { toast(e.message); } };
}

/* ================= the page's picker ================= */
// The War Room's theaters, the commands, the groups and the handoffs are picked from a drop-down in the page head
// (a row of tabs that scrolled sideways was hard to use). A native select, so a phone
// shows its own picker; one of the allow list's (data-keep). groups [[label, [[value, text]]]]; an empty label is no group.
const hpLevel = l => l === "FLASH" ? " · Flash" : l === "IMMEDIATE" ? " · Immediate" : l === "PRIORITY" ? " · Priority" : "";
function headPick(label, to, all, cur, groups, attrs = "") {
  const opt = ([v, t]) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(t)}</option>`;
  return `<select class="headpick" data-keep${attrs ? " " + attrs : ""} data-hpto="${esc(to)}" data-hpall="${esc(all)}" aria-label="${esc(label)}">${groups.filter(([, xs]) => xs.length)
    .map(([g, xs]) => g ? `<optgroup label="${esc(g)}">${xs.map(opt).join("")}</optgroup>` : xs.map(opt).join("")).join("")}</select>`;
}
document.addEventListener("change", e => {
  const s = e.target.closest && e.target.closest("select.headpick"); if (!s) return;
  if (s.dataset.hpho !== undefined) { showHandoff(s.value); return; }
  location.hash = s.value ? s.dataset.hpto + encodeURIComponent(s.value) : s.dataset.hpall;
});

/* ================= Groups ================= */
let GRP = null;
function groupCard(g, i) {
  const lead = g.lead[0], where = g.where.slice(0, 3).map(([c, k]) => `${esc(c)} <span class="faint">${k}</span>`).join(", ");
  return `<article class="card theater ${g.level || ""}" data-group="${esc(g.id)}" tabindex="0" role="button" aria-label="${esc(g.name)}">
    <div class="c-top">${g.level ? `<span class="lv ${g.level}">${g.level}</span>` : '<span class="faint">quiet</span>'}<span class="kind">${esc(g.kind)}</span>${g.last_seen ? `<span title="Latest report">${posted(g.last_seen)}</span>` : ""}<span class="spacer"></span>${g.watched && typeof i === "number" ? pinBtns("groups", g.id, g.pin, i) : ""}<button type="button" class="ghost small" data-gedit="${esc(g.id)}" aria-label="Edit ${esc(g.name)}">${g.edit ? "Edit" : "Badge"}</button></div>
    ${lead ? pic({ id: lead.id, level: lead.level || g.level, url: lead.url }) : ""}<h3 class="c-hl gname">${gbadge(g.badge, true)}<span>${esc(g.name)}</span></h3>
    ${(g.members || []).length ? `<div class="gmem">${flagRow(g.members, 12)}</div>` : ""}
    ${lead ? `<p class="lead">${lead.url ? `<a href="${esc(lead.url)}" target="_blank" rel="noopener noreferrer">${esc(lead.headline)}</a>` : esc(lead.headline)} <span class="faint">(${esc(lead.source)}${lead.posted ? ", " : ""}${posted(lead.posted)})</span></p>` : `<p class="lead faint">No reporting in the window.</p>`}
    ${where ? `<div class="small muted">Most in ${where}</div>` : ""}
    <div class="c-stats"><div class="st"><b>${n(g.n_events)}</b><span>events</span></div><div class="st"><b>${n(g.n_sources)}</b><span>outlets</span></div>
      <div class="st"><b>${n(g.recent)}</b><span>last 12h</span></div>${g.counts.FLASH + g.counts.IMMEDIATE ? `<div class="st"><b class="up">${g.counts.FLASH + g.counts.IMMEDIATE}</b><span>Flash or Immediate</span></div>` : ""}</div></article>`;
}
async function loadGroups() {
  const d = GRP = await api("/api/groups"), h = location.hash, cur = h.startsWith("#group=") ? decodeURIComponent(h.slice(7)) : "";
  const mine = d.groups.filter(g => g.watched), rest = d.groups.filter(g => !g.watched);
  // Like the War Room and Commands: every group a tab in the head (watched first, then those with
  // reporting, the quiet last); All is in tabs of its own; a group opens as a popup over All, its sections as tabs.
  const order = [...mine, ...rest.filter(g => g.n_events), ...rest.filter(g => !g.n_events)];
  const tabs = headPick("Group", "#group=", "#groups", cur, [["", [["", "All groups"]]], ["Watched", mine.map(g => [g.id, g.name + hpLevel(g.level)])], ["Other groups", order.filter(g => !g.watched).map(g => [g.id, g.name + hpLevel(g.level)])]]);
  const head = `<div class="vhead vtabs"><div><h1 class="sr">Groups</h1>${tabs}</div><span class="spacer"></span><button type="button" id="grpnew">New group</button></div>`;
  const outlets = list => list.reduce((a, g) => a + (g.n_sources || 0), 0);
  const gtabs = [["watched", "Watched"], ...(rest.length ? [["others", "Other groups"]] : []), ["cal", "Calendar"], ["watching", "Watching"]];
  const gcur = gtabs.some(t => t[0] === THTAB.groups) ? THTAB.groups : "watched";
  const grp = (k, html) => `<section class="thgrpw" data-thgrp="${k}"${k === gcur ? "" : " hidden"}>${html}</section>`;
  const box = $("#v-groups");
  box.innerHTML = head + `<div class="fwin"><div class="fwscroll"><div class="thdash" data-thdash="groups" data-thcur="${gcur}">
    <div class="tabstrip thtabs" role="tablist" aria-label="Sections">${gtabs.map(([k, l]) => `<button type="button" role="tab" data-thtab="${k}" aria-selected="${k === gcur}" class="${k === gcur ? "cur" : ""}">${l}</button>`).join("")}</div>
    <div class="thgrid">
    ${grp("watched", `<div class="kpis"><div class="kpi"><b>${mine.length}</b><span>watched of ${d.groups.length}</span></div><div class="kpi FLASH"><b>${mine.filter(g => g.level === "FLASH").length}</b><span>at Flash</span></div>
      <div class="kpi IMMEDIATE"><b>${mine.filter(g => g.level === "IMMEDIATE").length}</b><span>at Immediate</span></div><div class="kpi"><b>${n(mine.reduce((a, g) => a + (g.n_events || 0), 0))}</b><span>events</span></div><div class="kpi"><b>${n(outlets(mine))}</b><span>outlets</span></div></div>
      ${mine.length ? `<div class="grid">${mine.map(groupCard).join("")}</div>` : `<div class="empty">Pick groups in Watching.</div>`}`)}
    ${rest.length ? grp("others", `<div class="grid">${rest.filter(g => g.n_events).map(groupCard).join("")}</div>${rest.some(g => !g.n_events) ? `<h2>Quiet in this window</h2><p class="small muted">${rest.filter(g => !g.n_events).map(g => esc(g.name)).join(", ")}</p>` : ""}`) : ""}
    ${grp("cal", calBox("groups"))}
    ${grp("watching", `<div class="chips" id="grpw">${d.groups.map(g => `<button data-gw="${esc(g.id)}" class="${g.watched ? "on" : ""}" aria-pressed="${!!g.watched}" title="${esc(g.about)}">${gbadge(g.badge)}${esc(g.name)} <span class="muted">${g.n_events}</span></button>`).join("")}</div>`)}
    </div></div></div></div>`;
  if (cur) {
    const g0 = d.groups.find(x => x.id === cur);
    const pop = g0 ? winPop(g0.name, await groupView(cur), "#groups", "group", ".th-none")
      : winPop("Group", `<div class="empty">That group is gone. New group makes one.</div>`, "#groups", "group");
    box.querySelector(".fwin").appendChild(pop);
  }
  fixWin(); calFill(box);
  const eb = box.querySelector("[data-encth]"); if (eb) encFill(eb, eb.dataset.encth);
  $("#grpnew").onclick = () => groupEdit(null, d);
  $$("#v-groups [data-gedit]").forEach(b => b.onclick = e => { e.stopPropagation(); groupEdit(d.groups.find(g => g.id === b.dataset.gedit), d); });
  $$("#grpw [data-gw]").forEach(b => b.onclick = async () => {
    const id = b.dataset.gw, on = !b.classList.contains("on");
    const w = new Set(d.watched); on ? w.add(id) : w.delete(id);
    try { await post("/api/profile", { groups: [...w] }); if (PROF) PROF.groups = [...w]; await loadGroups(); }
    catch (err) { toast(err.message); }
  });
}
// A group's dashboard, in tabs like a theater's: Overview (its figures, where, the lead story), Events, More (the UN
// Security Council for the UN, its PROSE Reports).
async function groupView(id) {
  let g, un = null;
  try { g = await api(`/api/group?id=${encodeURIComponent(id)}`); } catch (e) { return `<div class="empty">${esc(e.message)}</div>`; }
  if (id === "un") { try { un = await api("/api/unsc"); } catch (_) {} }
  const lead = (g.lead || [])[0];
  const line = `<div class="thline ev-stripe ${g.level || ""}"><span class="lv ${g.level || ""}">${g.level || "QUIET"}</span><span class="kind">${esc(g.kind)}</span>${gbadge(g.badge, true)}<b>${esc(g.name)}</b>
      <span class="small muted">${esc(g.about || "")}</span><span class="spacer"></span><button type="button" class="ghost small" data-gedit="${esc(g.id)}">${g.edit ? "Edit" : "Badge"}</button>${spreadBtns("g:" + id)}</div>`;
  const over = `<div class="kpis sitkpis"><div class="kpi"><b>${n(g.n_events)}</b><span>events</span></div><div class="kpi"><b>${n(g.n_sources)}</b><span>outlets</span></div>
      <div class="kpi FLASH"><b>${g.counts.FLASH}</b><span>Flash</span></div><div class="kpi IMMEDIATE"><b>${g.counts.IMMEDIATE}</b><span>Immediate</span></div><div class="kpi"><b>${n(g.recent)}</b><span>last 12h</span></div></div>
    ${(g.members || []).length ? `<h3>Members <span class="muted">${n(g.members.length)}</span></h3><div class="gmem">${flagRow(g.members, 60)}</div>` : ""}
    ${(g.where || []).length ? `<h3>Most reported in</h3><p class="small">${g.where.slice(0, 8).map(([c, k]) => `${esc(c)} <span class="faint">${k}</span>`).join(", ")}</p>` : ""}
    ${lead ? `<h3>Leading</h3><p class="lead">${lead.url ? `<a href="${esc(lead.url)}" target="_blank" rel="noopener noreferrer">${esc(lead.headline)}</a>` : esc(lead.headline)} <span class="faint">(${esc(lead.source)}${lead.posted ? ", " : ""}${posted(lead.posted)})</span></p>` : `<p class="faint">No reporting in the window.</p>`}`;
  const evs = `<div class="grid tight">${g.events.map(card).join("") || '<div class="empty">None in the window.</div>'}</div>`;
  return dashHtml("g:" + id, line, [["sit", "Overview", "", over], ["events", "Events", g.events.length ? n(g.events.length) : "", evs],
    ["unsc", "UN Security Council", "", un ? unscGroupHtml(un) : ""], ["prose", "PROSE Reports", "", `<div class="encbox" data-encth="g:${esc(id)}"></div>`]]);
}
// A group of your own: who is in it, the words its headlines use, an optional subject, and its badge.
// For a built-in group only the badge changes.
function groupEdit(g, d) {
  const own = !g || g.edit, e = (g && g.edit) || {}, b = (g && g.badge) || { text: "", color: "#4A5568", flag: "", logo: "" };
  const all = Object.keys(FLAGS).sort();
  let dlg = $("#grpdlg"); if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "grpdlg"; dlg.className = "gdlg"; document.body.appendChild(dlg); }
  const sel = new Set(e.members || []);
  dlg.innerHTML = `<form method="dialog"><h2 style="margin-top:0">${g ? esc(g.name) : "New group"}</h2>
    ${own ? `<div class="form"><label>Name<input type="text" name="g_name" maxlength="60" value="${esc(e.name || "")}" required></label>
      <label>Kind<input type="text" name="g_kind" maxlength="40" value="${esc(e.kind || "")}" placeholder="alliance, bloc, coalition"></label>
      <label style="grid-column:1/-1">Words its headlines use, comma separated<input type="text" name="g_names" value="${esc((e.names || []).join(", "))}" placeholder="Arctic Council, Nordic defence"></label>
      <label>Acronyms, matched as written<input type="text" name="g_acr" value="${esc((e.acronyms || []).join(", "))}" placeholder="NB8, JEF"></label>
      <label>Subject words (optional)<input type="text" name="g_focus" value="${esc((e.focus_terms || []).join(", "))}" placeholder="military, exercise*"></label>
      <label>Members needed together<input type="number" name="g_min" min="1" max="10" value="${e.min_members || 1}"></label></div>
      <h3>Members</h3><input type="search" id="gmq" placeholder="Filter countries" style="width:100%;margin-bottom:6px">
      <div class="chips gmpick">${all.map(c => `<label class="tchip"><input type="checkbox" name="g_mem" value="${esc(c)}"${sel.has(c) ? " checked" : ""}><span>${flag(c)} ${esc(c)}</span></label>`).join("")}</div>` : ""}
    <h3>Badge</h3>
    <div class="row" style="align-items:center">${gbadge(b, true)}<span class="spacer"></span></div>
    <div class="form"><label>Initials<input type="text" name="b_text" maxlength="6" value="${esc(b.text || "")}"></label>
      <label>Colour<input type="color" name="b_color" value="${esc(b.color || "#4A5568")}"></label>
      <label>Or a flag<select name="b_flag"><option value="">None</option>${all.map(c => `<option value="${FLAGS[c]}"${FLAGS[c] === b.flag ? " selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
      <label>Or your own logo (PNG, JPEG or WebP, 120 KB at most)<input type="file" name="b_logo" accept="image/png,image/jpeg,image/webp"></label></div>
    ${b.logo ? `<label class="small"><input type="checkbox" name="b_nologo"> Remove the logo</label>` : ""}
    <p class="small err" id="gmsg"></p>
    <div class="row"><button type="submit" class="primary" value="save">Save</button>${g && g.edit ? `<button type="button" class="danger" id="gdel">Delete group</button>` : ""}<span class="spacer"></span><button type="button" id="gcancel">Cancel</button></div></form>`;
  const q = dlg.querySelector("#gmq"); if (q) q.oninput = () => dlg.querySelectorAll(".gmpick .tchip").forEach(l => l.hidden = !l.textContent.toLowerCase().includes(q.value.toLowerCase()));
  dlg.querySelector("#gcancel").onclick = () => dlg.close();
  const del = dlg.querySelector("#gdel"); if (del) del.onclick = async () => { try { await post("/api/groups/delete", { id: g.id }); dlg.close(); toast("Group deleted"); loadGroups(); } catch (x) { dlg.querySelector("#gmsg").textContent = x.message; } };
  dlg.querySelector("form").onsubmit = async ev => {
    ev.preventDefault();
    const f = ev.target, v = k => (f.elements[k] || {}).value || "";
    let logo = f.elements.b_nologo && f.elements.b_nologo.checked ? "" : b.logo || "";
    const file = f.elements.b_logo.files[0];
    if (file) { if (file.size > 120 * 1024) { dlg.querySelector("#gmsg").textContent = "Keep the logo under 120 KB."; return; }
      logo = await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(fr.result); fr.readAsDataURL(file); }); }
    const badge = { text: v("b_text"), color: v("b_color"), flag: v("b_flag"), logo };
    const body = own ? { id: g ? g.id : "", name: v("g_name"), kind: v("g_kind"), names: v("g_names"), acronyms: v("g_acr"), focus_terms: v("g_focus"),
      min_members: +v("g_min") || 1, members: [...f.querySelectorAll('[name="g_mem"]:checked')].map(x => x.value), badge } : { id: g.id, badge };
    try { await post("/api/groups/save", body); dlg.close(); toast(own ? "Saved. Its events fill in within a minute." : "Badge saved"); loadGroups(); }
    catch (x) { dlg.querySelector("#gmsg").textContent = x.message; }
  };
  dlg.showModal();
}
// A group opens on the Groups page, as a popup over All.
function openGroup(id) { location.hash = "#group=" + encodeURIComponent(id); }

/* Blast rings on a theater's map (Blast-TAK's method): the DHS/DOJ Bomb Threat Stand-Off Card's zones for a threat
   or an amount of explosive (the next card row at or above it, never scaled down; above 60,000 lb nothing is drawn),
   or FEMA's nuclear damage zones for a yield (0.5 / 1 / 3 mi at 10 kT, cube-root scaled). Placed by a tap on the map;
   kept in this browser and drawn on every map that covers the spot, plain or street. A planning picture, not a
   prediction: the card is the authority. */
const BLAST_CARD = { src: "DHS/DOJ Bomb Threat Stand-Off Card (CISA Office for Bombing Prevention and FBI Counter-IED Unit), as of Aug 2025; metres from ERG 2024 p. 367",
  url: "https://www.cisa.gov/resources-tools/resources/dhs-doj-bomb-threat-stand-card",
  // label, lb (TNT equivalent), mandatory evacuation m, preferred evacuation m (shelter in place between); feet on the card
  rows: [["Pipe Bomb", 5, 21, 366, 70, 1200], ["Suicide Bomber", 20, 34, 519, 110, 1700], ["Briefcase/Suitcase", 50, 46, 564, 150, 1850],
    ["Car", 500, 98, 580, 320, 1900], ["SUV/Van", 1000, 122, 732, 400, 2400], ["Small Delivery Truck", 4000, 195, 1159, 640, 3800],
    ["Container/Water Truck", 10000, 263, 1555, 860, 5100], ["Semi-Trailer", 60000, 475, 2835, 1570, 9300]] };
const BLAST_NUC = { src: "FEMA, Planning Guidance for Response to a Nuclear Detonation, 2nd ed. (2010): damage zones about 0.5 / 1 / 3 mi at 10 kT, cube-root scaled (Glasstone & Dolan 3.61)",
  air: [1683 / 1068, 4199 / 2516, 2] };
const BLAST_KEY = "piquet.blast";
const blastList = () => { try { return JSON.parse(localStorage.getItem(BLAST_KEY) || "[]") || []; } catch (_) { return []; } };
const blastSave = a => { try { localStorage.setItem(BLAST_KEY, JSON.stringify(a.slice(-40))); } catch (_) {} };
// The rings for a choice: {name, rings: [{m, color, label}], note, src}, or an error string.
function blastRings(c) {
  if (c.kind === "nuc") {
    const kt = +c.kt; if (!(kt >= 0.1 && kt <= 50000)) return "A yield from 0.1 kT to 50,000 kT";
    const k = Math.cbrt(kt / 10), f = c.burst === "surface" ? [1, 1, 1] : BLAST_NUC.air, mi = 1609.344;
    return { name: `${n(kt)} kT nuclear, ${c.burst === "surface" ? "surface burst" : c.burst === "air" ? "air burst (outer envelope)" : "burst unknown (outer envelope)"}`,
      rings: [{ m: 3 * mi * k * f[2], color: "#E6B800", label: "Light damage zone" }, { m: 1 * mi * k * f[1], color: "#E67E22", label: "Moderate damage zone" },
        { m: 0.5 * mi * k * f[0], color: "#C0392B", label: "Severe damage zone" }],
      note: "Get inside, stay inside, stay tuned. A planning reference, not a prediction.", src: BLAST_NUC.src };
  }
  let row = BLAST_CARD.rows.find(r => r[0] === c.threat);
  if (c.kind === "qty") { const lb = c.unit === "kg" ? +c.qty * 2.20462 : +c.qty; if (!(lb > 0)) return "An amount above zero";
    row = BLAST_CARD.rows.find(r => r[1] >= lb); if (!row) return "Above 60,000 lb the card gives no distance; nothing is drawn"; }
  if (!row) return "Pick a threat";
  return { name: c.kind === "qty" ? `${n(+c.qty)} ${c.unit} (card row: ${row[0]}, ${n(row[1])} lb)` : `${row[0]} (${n(row[1])} lb TNT equivalent)`,
    rings: [{ m: row[3], color: "#2E9E5B", label: `Preferred evacuation, ${n(row[5])} ft (${n(row[3])} m)` }, { m: row[3] - 1, color: "#E6A700", label: "Shelter in place between", fill: true },
      { m: row[2], color: "#C0392B", label: `Mandatory evacuation, ${n(row[4])} ft (${n(row[2])} m)` }],
    note: "Inside red: evacuate. Between red and green: shelter in place, away from windows, or evacuate past green.", src: BLAST_CARD.src };
}
// Drawn on one map: circles in map units on the plain map (meters over its scale at the spot), polygons on the street map.
function blastDraw(box) {
  if (box.tmMap && box.tmMap.plugins && box.tmMap.plugins.blast === false) { box.querySelectorAll(".blastg").forEach(g => g.remove()); return; }
  const svg = box.querySelector(".mzw svg") || box.querySelector(".tmsvg svg"); if (!svg) return;
  svg.querySelectorAll(".blastg").forEach(g => g.remove());
  const geo = (svg.dataset.box || "").split(",").map(Number), vb = (svg.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number);
  if (geo.length !== 4 || vb.length !== 4) return;
  const [lon0, lat0, lon1, lat1] = geo, W = vb[2], kx = Math.cos((lat0 + lat1) / 2 * Math.PI / 180), sx = W / ((lon1 - lon0) * kx);
  const xy = (lat, lon) => [(lon - lon0) * kx * sx, (lat1 - lat) * sx], upm = sx / 111320;
  const items = blastList().filter(b => b.lon >= lon0 - 2 && b.lon <= lon1 + 2 && b.lat >= lat0 - 2 && b.lat <= lat1 + 2);
  const g = document.createElementNS("http://www.w3.org/2000/svg", "g"); g.setAttribute("class", "blastg");
  g.innerHTML = items.map(b => { const R = blastRings(b.c); if (typeof R === "string") return ""; const [x, y] = xy(b.lat, b.lon);
    const j = esc(JSON.stringify({ k: "Blast rings", h: R.name, x: R.rings.filter(r => !r.fill).map(r => r.label).join(" · ") + ". " + R.note, s: R.src, d: new Date(b.at).toLocaleString() }));
    return R.rings.map(r => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(r.m * upm).toFixed(2)}" fill="${r.fill ? r.color : "none"}" fill-opacity="${r.fill ? .12 : 0}" stroke="${r.color}" stroke-width="2" vector-effect="non-scaling-stroke" class="ao"/>`).join("")
      + `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.4" fill="#111" stroke="#fff" stroke-width="1" data-j="${j}" data-blast="${esc(b.id)}"/>`; }).join("");
  svg.appendChild(g);
  const ml = svg.closest(".mzw") && svg.closest(".mzw").mzMl;
  if (ml && ml.isStyleLoaded && !ml.isStyleLoaded()) { ml.once("idle", () => blastDraw(box)); return; }  // drawn once the street map has settled
  if (ml && ml.isStyleLoaded) {
    const feats = [];
    items.forEach(b => { const R = blastRings(b.c); if (typeof R === "string") return;
      R.rings.forEach(r => { const pts = []; for (let i = 0; i <= 64; i++) { const a = i / 64 * 2 * Math.PI, dlat = r.m * Math.cos(a) / 111320, dlon = r.m * Math.sin(a) / (111320 * Math.cos(b.lat * Math.PI / 180)); pts.push([b.lon + dlon, b.lat + dlat]); }
        feats.push({ type: "Feature", properties: { c: r.color, f: r.fill ? .12 : 0 }, geometry: { type: "Polygon", coordinates: [pts] } }); }); });
    const data = { type: "FeatureCollection", features: feats };
    if (ml.getSource("blast")) ml.getSource("blast").setData(data);
    else { ml.addSource("blast", { type: "geojson", data }); ml.addLayer({ id: "blast-fill", type: "fill", source: "blast", paint: { "fill-color": ["get", "c"], "fill-opacity": ["get", "f"] } });
      ml.addLayer({ id: "blast-line", type: "line", source: "blast", paint: { "line-color": ["get", "c"], "line-width": 2 } }); }
  }
}
function blastPanel(box, P) {
  const c = box.blastC || (box.blastC = { kind: "card", threat: "Car", unit: "lb", qty: "", kt: 10, burst: "unknown" });
  const list = blastList();
  P.innerHTML = `<div class="tmph"><b>Blast rings</b><button type="button" class="ghost" data-tmp="" aria-label="Close">✕</button></div>
    <div class="seg tmbase" role="group" aria-label="What"><button type="button" data-blk="card" class="${c.kind === "card" ? "on" : ""}">Threat</button><button type="button" data-blk="qty" class="${c.kind === "qty" ? "on" : ""}">Amount</button><button type="button" data-blk="nuc" class="${c.kind === "nuc" ? "on" : ""}">Nuclear</button></div>
    ${c.kind === "card" ? `<select data-blf="threat" aria-label="Threat">${BLAST_CARD.rows.map(r => `<option${r[0] === c.threat ? " selected" : ""}>${esc(r[0])}</option>`).join("")}</select>`
      : c.kind === "qty" ? `<div class="tmdates"><input type="number" min="0" step="any" data-blf="qty" value="${esc(c.qty)}" placeholder="How much" aria-label="Amount"><select data-blf="unit" aria-label="Unit"><option${c.unit === "lb" ? " selected" : ""}>lb</option><option${c.unit === "kg" ? " selected" : ""}>kg</option></select></div><div class="small muted">TNT equivalent; the next card row at or above it.</div>`
      : `<div class="tmdates"><input type="number" min="0.1" max="50000" step="any" data-blf="kt" value="${esc(c.kt)}" aria-label="Yield in kT"> kT <select data-blf="burst" aria-label="Burst"><option value="unknown"${c.burst === "unknown" ? " selected" : ""}>Burst unknown</option><option value="surface"${c.burst === "surface" ? " selected" : ""}>Surface</option><option value="air"${c.burst === "air" ? " selected" : ""}>Air</option></select></div>`}
    <div class="row" style="margin-top:6px"><button type="button" class="primary" data-blplace>${box.blastArm ? "Tap the map…" : "Place on the map"}</button></div>
    <div class="small muted">${esc(c.kind === "nuc" ? BLAST_NUC.src : BLAST_CARD.src)}. A planning picture, not a prediction.</div>
    ${list.length ? `<div class="tmsec">Placed</div>${list.slice().reverse().map(b => { const R = blastRings(b.c); return `<div class="tmrow tmml"><span>${esc(typeof R === "string" ? "?" : R.name)} <span class="muted small">${b.lat.toFixed(3)}, ${b.lon.toFixed(3)}</span></span><span class="tmord"><button type="button" class="ghost" data-blgo="${esc(b.id)}">Go to</button><button type="button" class="ghost" data-bldel="${esc(b.id)}" aria-label="Delete">✕</button></span></div>`; }).join("")}
      <div class="row"><button type="button" class="ghost small" data-bldel="*">Delete all</button></div>` : ""}`;
}
document.addEventListener("click", e => {
  const box = e.target.closest && e.target.closest(".tmap"); if (!box) return;
  const k = e.target.closest("[data-blk]"); if (k) { box.blastC.kind = k.dataset.blk; tmlPanel(box); return; }
  const pl = e.target.closest("[data-blplace]");
  if (pl) { const R = blastRings(box.blastC); if (typeof R === "string") { toast(R); return; }
    box.blastArm = true; pl.textContent = "Tap the map…";
    const mzw = box.querySelector(".mzw"); if (mzw) mzw.mzPlace = (lat, lon) => { box.blastArm = false; const a = blastList();
      a.push({ id: Math.random().toString(36).slice(2, 9), lat, lon, c: { ...box.blastC }, at: Date.now() }); blastSave(a);
      $$(".tmap").forEach(blastDraw); tmlPanel(box); };
    return; }
  const go = e.target.closest("[data-blgo]");
  if (go) { const b = blastList().find(x => x.id === go.dataset.blgo), R = b && blastRings(b.c), mzw = box.querySelector(".mzw");
    if (b && typeof R !== "string" && mzw && mzw.mzFitTo) mzw.mzFitTo(b.lat, b.lon, Math.max(...R.rings.map(r => r.m))); return; }
  const d = e.target.closest("[data-bldel]");
  if (d) { blastSave(d.dataset.bldel === "*" ? [] : blastList().filter(b => b.id !== d.dataset.bldel)); $$(".tmap").forEach(blastDraw); tmlPanel(box); }
});
document.addEventListener("change", e => { const f = e.target.closest && e.target.closest("[data-blf]"); if (!f) return; const box = f.closest(".tmap"); box.blastC[f.dataset.blf] = f.value; });
document.addEventListener("input", e => { const f = e.target.closest && e.target.closest("[data-blf]"); if (!f) return; const box = f.closest(".tmap"); box.blastC[f.dataset.blf] = f.value; });
document.addEventListener("mzstreet", e => { const box = e.target.closest && e.target.closest(".tmap"); if (box) blastDraw(box); });
// Full: the map over the whole screen, the app's top bar and the page's header too, until Exit full or Esc. Where the
// browser allows it (Android, desktop, iPad) the page goes to the browser's own full screen as well, so its bars go
// too; the whole page, not the map alone, so pop-outs and the side bar still show over it. Elsewhere (iPhone Safari)
// the map covers the whole window.
const tmFsEl = () => document.fullscreenElement || document.webkitFullscreenElement || null;
function tmFsAsk(on) {
  const de = document.documentElement;
  try {
    if (on && !tmFsEl()) { const f = de.requestFullscreen || de.webkitRequestFullscreen; if (f) { const p = f.call(de); if (p && p.catch) p.catch(() => {}); } }
    else if (!on && tmFsEl()) { const x = document.exitFullscreen || document.webkitExitFullscreen; if (x) { const p = x.call(document); if (p && p.catch) p.catch(() => {}); } }
  } catch (_) {}
}
function tmFull(box, on = !box.classList.contains("full")) {
  box.classList.toggle("full", on); document.body.classList.toggle("tmfull", on);
  box.style.top = "";
  const b = box.querySelector("[data-tmfull]"); if (b) { b.textContent = on ? "Exit full" : "Full"; b.setAttribute("aria-pressed", String(on)); }
  tmFsAsk(on);
  box.dataset.w = ""; tmapLoad(box);
}
// Leaving the browser's full screen (its own gesture or key) leaves the map's too.
["fullscreenchange", "webkitfullscreenchange"].forEach(ev => document.addEventListener(ev, () => { if (tmFsEl()) return; const b = document.querySelector(".tmap.full"); if (b) tmFull(b, false); }));
document.addEventListener("keydown", e => { if (e.key !== "Escape") return; const b = document.querySelector(".tmap.full"); if (b && !document.querySelector("dialog[open]")) { e.stopPropagation(); tmFull(b, false); } }, true);
addEventListener("hashchange", () => { const b = document.querySelector(".tmap.full"); if (b) { b.classList.remove("full"); document.body.classList.remove("tmfull"); tmFsAsk(false); } });

/* ---------------- the military balance: a theater's or command's Balance section ---------------- */
// Its countries side by side, their spending over ten years, and the arms delivered into them; every figure a link to
// its source, with where to look in it and Piquet's copy (balLink, balProof, balDeals in popouts.js).
const balSecHtml = (kind, id, h = "h3") => `<${h}>Balance</${h}><div class="balsec" data-bal="${esc(kind)}|${esc(id)}">${loaderHtml()}</div>`;
// Series colours by the country's place in the section (largest spender first), the same in both views.
const BAL_COL = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c", "#9085e9", "#e66767"];
async function balSecs(root) {
  const els = (root || document).querySelectorAll("[data-bal]"); if (!els.length) return;
  try { POP.balSt = await api("/api/balance"); } catch (_) {}
  for (const el of els) {
    const [kind, id] = el.dataset.bal.split("|");
    let d; try { d = await api(`/api/balance/scope?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}`); } catch (e) { el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; continue; }
    el.balData = d; el.innerHTML = balSecBody(d, el.dataset.bmode || "usd");
  }
}
// A theater's switch: its Balance section on or off (the data is shared, read once for every page).
const balTog = d => d.kind === "theater" ? `<button type="button" class="small" data-btog="${esc(d.key)}" data-on="${d.off ? 1 : 0}">${d.off ? "Turn on" : "Turn off"}</button>` : "";
// Filled: when it was read, Update balance data, Retry failed parts, and each part's last read.
function balStatus(d) {
  const st = POP.balSt || {}, parts = Object.entries((st.meta || {}).parts || {}), bad = st.failed || [], run = !!st.run;
  const when = t => t ? new Date(t * 1000).toLocaleDateString() : "–";
  return `<div class="row small bstat">${st.meta && st.meta.checked ? `<span class="muted">Read ${when(st.meta.checked)}</span>` : ""}
    <button type="button" class="small" data-bupd${run ? " disabled" : ""}>${run ? "Reading…" : "Update balance data"}</button>
    ${bad.length && !run ? `<button type="button" class="small" data-bretry>Retry failed parts (${bad.length})</button>` : ""}
    <button type="button" class="small" data-bstop${run ? "" : " hidden"}>Stop</button><span class="muted" data-bfst>${balStepText(st)}</span>${balTog(d)}</div>
    ${balLastRun(st)}
    ${parts.length ? `<details class="bparts"><summary class="small${bad.length ? " err" : ""}">Sources${bad.length ? `: ${bad.length} failed` : ""}</summary><table class="utable small"><tbody>${parts.map(([k, v]) =>
      `<tr><td>${esc(v.label || k)}</td><td>${v.ok ? "OK" : `<span class="err">Failed</span>`}</td><td class="muted">${when(v.at)}</td><td class="txt${v.ok ? "" : " err"}">${esc(v.error || "")}</td></tr>`).join("")}</tbody></table></details>` : ""}`;
}
function balSecBody(d, mode) {
  if (d.off) return `<div class="row small"><span class="muted">Off for this theater.</span>${balTog(d)}</div>`;
  if (!d.on) return balUnfilled() + (d.kind === "theater" ? `<div class="row small">${balTog(d)}</div>` : "");
  if (!d.rows.length) return `${balStatus(d)}<p class="small muted">No figures for its countries.</p>`;
  const T = d.totals, [lo, hi] = d.years, cell = (f, txt) => f ? balLink(txt || f.text, f.proof) : "–";
  const rows = d.rows.map(r => `<tr><td>${esc(r.country)}</td><td class="num">${cell(r.spend)}${r.spend ? ` <span class="faint">${r.spend.year}</span>` : ""}</td><td class="num">${cell(r.gdp)}</td>
    <td class="num">${r.change == null ? "–" : balLink(`${r.change > 0 ? "+" : ""}${r.change}%`, r.change_from.proof)}${r.change_from ? ` <span class="faint">since ${r.change_from.year}</span>` : ""}</td>
    <td class="num">${cell(r.personnel)}${r.personnel ? ` <span class="faint">${r.personnel.year}</span>` : ""}</td>
    <td class="num">${r.imports.tiv ? balLink(n(Math.round(r.imports.tiv)), r.imports.proof) : "–"}</td><td class="txt">${esc(r.imports.from.map(x => x.country).join(", "))}</td></tr>`).join("");
  const flows = d.flows.slice(0, 15).map(f => ({ ...f, label: `${f.supplier} to ${f.recipient}`, text: `${n(f.n)} ${f.kind}`, proof: { url: "https://armstransfers.sipri.org/", how: "the deals listed" } }));
  return `${balStatus(d)}<div class="kpis"><div class="kpi"><b>${esc(T.spend)}</b><span>military spending, ${T.n} of ${T.of} countries, constant ${d.base || ""} US$</span></div>
      <div class="kpi"><b>${esc(T.personnel)}</b><span>armed forces personnel</span></div><div class="kpi"><b>${esc(T.imports)}</b><span>arms imports, ${lo} to ${hi}</span></div></div>
    <div class="tscroll"><table class="utable small baltab"><thead><tr class="muted"><th></th><th class="num">Spending</th><th class="num">Share of GDP</th><th class="num">Change</th><th class="num">Personnel</th><th class="num">Arms imports ${lo} to ${hi}, TIV m</th><th>From</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="row bchartbar" role="group" aria-label="Chart"><button type="button" class="small${mode === "usd" ? " on" : ""}" data-bmode="usd" aria-pressed="${mode === "usd"}">Spending</button><button type="button" class="small${mode === "gdp" ? " on" : ""}" data-bmode="gdp" aria-pressed="${mode === "gdp"}">Share of GDP</button></div>
    ${(d.suppliers || []).length ? `<p class="small">Top suppliers into it, ${lo} to ${hi}: ${d.suppliers.map(x => balLink(`${x.country} ${x.share}%`, x.proof)).join(", ")}${d.us_share != null && !d.suppliers.some(x => x.country === "United States") ? `; United States ${d.us_share}%` : ""}</p>` : ""}
    ${balChart(d.lines, mode, d.base)}
    ${balCostHtml(d.costs)}
    <details class="bdeals blog" data-blog="${esc(d.kind)}|${esc(d.key)}"><summary>Running log</summary><div class="blogb">${loaderHtml()}</div></details>
    ${balAidHtml(d.aid, d.kiel)}
    ${balLossHtml(d.losses)}
    ${flows.length ? `<h4>Arms delivered into it, ${lo} to ${hi}</h4><div class="list">${flows.map(f => `<div class="li"><span class="lt">${esc(f.label)}: <b>${balLink(f.text, f.proof)}</b></span><div class="lm">${n(Math.round(f.tiv))} TIV m · SIPRI</div>${balDeals(f)}</div>`).join("")}</div>${d.flows.length > 15 ? `<p class="small muted">${n(d.flows.length - 15)} more in each country's pop-out</p>` : ""}` : ""}
    <p class="small faint">${(d.sources || []).map(x => `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)}</a> (${esc(x.note)}${(x.copies || []).map(c => `, <a href="${balCopy(c)}" target="_blank" rel="noopener noreferrer">Piquet's copy</a>`).join("")})`).join(" · ")}</p>
    <div class="row small"><button type="button" class="small" data-costs>Price list</button></div>`;
}
// One line per country over the years, one axis; points link to their figure's source; a readout follows the pointer.
function balChart(lines, mode, base) {
  const L = lines.map((l, i) => ({ c: l.country, col: BAL_COL[i % BAL_COL.length], pts: l[mode] || [] })).filter(l => l.pts.length);
  if (!L.length) return "";
  const years = [...new Set(L.flatMap(l => l.pts.map(p => p.year)))].sort((a, b) => a - b), all = L.flatMap(l => l.pts.map(p => p.value));
  const W = 640, H = 240, pl = 52, pr = L.length <= 4 ? 90 : 12, pt = 10, pb = 24, top = Math.max(...all) * 1.08 || 1;
  const x = y => pl + (years.length > 1 ? (years.indexOf(y) / (years.length - 1)) * (W - pl - pr) : (W - pl - pr) / 2), y = v => pt + (1 - v / top) * (H - pt - pb);
  const fmt = v => mode === "gdp" ? `${v.toFixed(1)}%` : v >= 1000 ? `$${(v / 1000).toFixed(v >= 10000 ? 0 : 1)} bn` : `$${Math.round(v)} m`;
  const ticks = [0, .25, .5, .75, 1].map(k => top / 1.08 * k);
  const grid = ticks.map(t => `<line x1="${pl}" x2="${W - pr}" y1="${y(t).toFixed(1)}" y2="${y(t).toFixed(1)}" class="bgrid"/><text x="${pl - 6}" y="${(y(t) + 4).toFixed(1)}" class="baxis" text-anchor="end">${fmt(t)}</text>`).join("");
  const xs = years.filter((yr, i) => years.length <= 6 || i % 2 === (years.length - 1) % 2).map(yr => `<text x="${x(yr).toFixed(1)}" y="${H - 6}" class="baxis" text-anchor="middle">${yr}</text>`).join("");
  const paths = L.map(l => `<polyline fill="none" stroke="${l.col}" stroke-width="2" stroke-linejoin="round" points="${l.pts.map(p => `${x(p.year).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ")}"/>`
    + l.pts.map(p => `<a href="${esc(p.proof.url)}" target="_blank" rel="noopener noreferrer"><circle cx="${x(p.year).toFixed(1)}" cy="${y(p.value).toFixed(1)}" r="4" fill="${l.col}" stroke="var(--panel)" stroke-width="2"><title>${esc(l.c)}, ${p.year}: ${fmt(p.value)} · ${esc(p.proof.how)}</title></circle></a>`).join("")
    + (L.length <= 4 ? `<text x="${(x(l.pts[l.pts.length - 1].year) + 8).toFixed(1)}" y="${(y(l.pts[l.pts.length - 1].value) + 4).toFixed(1)}" class="blab">${esc(l.c)}</text>` : "")).join("");
  // The readout: the year under the pointer, each country's figure that year.
  const data = esc(JSON.stringify({ years, L: L.map(l => ({ c: l.c, col: l.col, v: Object.fromEntries(l.pts.map(p => [p.year, p.value])) })), mode, xs: years.map(x), pl, pr, W }));
  return `<div class="bchart" data-bc="${data}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${mode === "gdp" ? "Military spending as a share of GDP" : `Military spending, constant ${base || ""} US$`}, ${years[0]} to ${years[years.length - 1]}">${grid}${xs}<line class="bcross" x1="0" x2="0" y1="${pt}" y2="${H - pb}" style="display:none"/>${paths}</svg>
    <div class="btip" hidden></div><div class="row small blegend">${L.map(l => `<span><i style="background:${l.col}"></i>${esc(l.c)}</span>`).join("")}</div></div>`;
}
document.addEventListener("pointermove", e => {
  const box = e.target.closest && e.target.closest(".bchart"); if (!box) return;
  const D = JSON.parse(box.dataset.bc), svg = box.querySelector("svg"), r = svg.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * D.W;
  if (px < D.pl - 10 || px > D.W - D.pr + 10) return;
  let i = 0; D.xs.forEach((v, k) => { if (Math.abs(v - px) < Math.abs(D.xs[i] - px)) i = k; });
  const yr = D.years[i], tip = box.querySelector(".btip"), cr = svg.querySelector(".bcross");
  cr.setAttribute("x1", D.xs[i]); cr.setAttribute("x2", D.xs[i]); cr.style.display = "";
  const f = v => D.mode === "gdp" ? `${v.toFixed(1)}%` : v >= 1000 ? `$${(v / 1000).toFixed(1)} bn` : `$${Math.round(v)} m`;
  tip.innerHTML = `<b>${yr}</b>` + D.L.filter(l => l.v[yr] != null).sort((a, b) => b.v[yr] - a.v[yr]).map(l => `<div><i style="background:${l.col}"></i>${esc(l.c)} <b>${f(l.v[yr])}</b></div>`).join("");
  tip.hidden = false; tip.style.left = Math.min(r.width - 170, Math.max(0, D.xs[i] / D.W * r.width + 12)) + "px";
});
document.addEventListener("pointerleave", e => { const box = e.target.classList && e.target.classList.contains("bchart") ? e.target : null; if (box) { box.querySelector(".btip").hidden = true; box.querySelector(".bcross").style.display = "none"; } }, true);
document.addEventListener("click", e => {
  const m = e.target.closest && e.target.closest("[data-bmode]");
  if (m) { const sec = m.closest(".balsec"); if (sec && sec.balData) { sec.dataset.bmode = m.dataset.bmode; sec.innerHTML = balSecBody(sec.balData, m.dataset.bmode); } return; }
  // Fill the military balance outside a pop-out (those handle their own).
  const f = e.target.closest && e.target.closest("[data-bfill]");
  if (f && !f.closest(".popw, #popcmp") && typeof balFill === "function") balFill();
  const u = e.target.closest && e.target.closest("[data-bupd], [data-bretry]");
  if (u && typeof balFill === "function") balFill(u.matches("[data-bretry]"));
  const t = e.target.closest && e.target.closest("[data-btog]");
  if (t) balToggle(t.dataset.btog, t.dataset.on === "1", t);
});
async function balToggle(id, on, btn) {
  btn.disabled = true;
  try { await post("/api/balance/theaters", { id, on }); } catch (er) { toast(er.message); btn.disabled = false; return; }
  const sec = btn.closest(".balsec"); if (sec) { sec.innerHTML = loaderHtml(); balSecs(sec.parentNode); }
}
document.addEventListener("piquet:balance", () => balSecs(document));
// Equipment lost, as Oryx confirms it by photo or video: each side's categories side by side, each opening to its types.
function balLossHtml(L) {
  const sides = Object.keys(L || {}); if (!sides.length) return "";
  const cats = [...new Set(sides.flatMap(s => L[s].map(c => c.category)))];
  const get = (s, c) => L[s].find(x => x.category === c);
  return `<h4>Equipment lost <span class="muted">Oryx, each confirmed by a photo or video</span></h4><div class="tscroll"><table class="utable small baltab"><thead><tr class="muted"><th></th>${sides.map(s => `<th class="num">${esc(s)}</th>`).join("")}</tr></thead><tbody>
    ${cats.map(c => `<tr><td>${esc(c)}</td>${sides.map(s => { const x = get(s, c); return `<td class="num">${x ? balLink(n(x.n), x.proof) : "–"}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>
    ${sides.map(s => `<details class="bdeals"><summary>${esc(s)}: by type</summary>${L[s].map(c => balDeals({ deals: c.types, n_deals: c.n_types }).replace("<summary>", `<summary>${esc(c.category)}: `)).join("")}</details>`).join("")}`;
}
// The price list the war costs are worked out from: each item's low and high price, its year, official or estimate,
// and its sources.
async function costList() {
  let d; try { d = await api("/api/costs"); } catch (e) { toast(e.message); return; }
  const money = v => v >= 1 ? `$${v.toFixed(v >= 10 ? 1 : 2).replace(/\.?0+$/, "")} m` : `$${n(Math.round(v * 1000))},000`;
  overlay("Price list", Object.entries(d.roles).map(([r, label]) => { const L = d.items.filter(x => x.role === r); return L.length ? `<h3>${esc(label)}</h3><div class="list">${L.map(x =>
    `<div class="li"><div class="lt"><b>${esc(x.name)}</b> ${x.low === x.high ? money(x.low) : `${money(x.low)} to ${money(x.high)}`} <span class="muted">${x.dollars && x.dollars !== x.year ? `${d.dollars} dollars (${x.year}: ${x.low_given === x.high_given ? money(x.low_given) : `${money(x.low_given)} to ${money(x.high_given)}`})` : x.year}, ${x.basis === "official" ? "official" : "estimate"}</span></div>
     <div class="lm">${esc(x.note || "")}</div><div class="small">${x.sources.map(s_ => `<a href="${esc(s_.url)}" target="_blank" rel="noopener noreferrer">${esc(s_.name)}</a>`).join(" · ")}</div></div>`).join("")}</div>` : ""; }).join("")
    + `<p class="small faint">Checked ${esc(d.checked)}. Kept in costs.json.${d.dollars ? ` In ${d.dollars} dollars: ${costDeflCites(d.deflators, ["dod-procurement"])}.` : ""}</p>`);
}
document.addEventListener("click", e => { if (e.target.closest && e.target.closest("[data-costs]")) costList(); });
// The price indexes a cost was put in one year's dollars by, each linked to its table (and its archived copy).
const costDeflCites = (D, ids) => ids.filter(k => D && D[k]).map(k => { const c = D[k];
  return `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.name)}</a> (${esc(c.publisher)}${c.where ? `, ${esc(c.where.split(",")[0])}` : ""})${c.archive ? ` <a href="${esc(c.archive)}" target="_blank" rel="noopener noreferrer">archived ${esc(c.archived)}</a>` : ""}`; }).join("; ");
// What it has cost so far: each side's low and high total (lost, spent attacking, spent defending), and every priced
// event behind it with its reports and the price's sources.
const balMoney = m => m >= 1000 ? `$${(m / 1000).toFixed(1)} bn` : m >= 1 ? `$${m.toFixed(m >= 10 ? 0 : 1)} m` : `$${n(Math.round(m * 1000))},000`;
const balRange = (a, b) => a === b ? balMoney(a) : `${balMoney(a)} to ${balMoney(b)}`;
const BAL_ROLE = { platform: "lost", attack: "attacking", defence: "defending" };
function balCostHtml(C) {
  if (!C || !((C.sides || []).length || (C.damage || []).length || C.troops)) return "";
  const rows = C.sides.map(s => `<tr><td>${esc(s.side || "Side not named")}</td><td class="num"><b>${balRange(s.low, s.high)}</b></td>${Object.keys(BAL_ROLE).map(r => `<td class="num">${s.by[r] ? balRange(s.by[r][0], s.by[r][1]) : "–"}</td>`).join("")}</tr>`).join("");
  const ev = e => `<div class="li"><span class="lt">${e.urls[0] ? `<a href="${esc(e.urls[0])}" target="_blank" rel="noopener noreferrer">${esc(e.headline)}</a>` : esc(e.headline)}</span>
    <div class="lm">${esc(e.side || "side not named")}, ${BAL_ROLE[e.role]}: ${e.n[0] === e.n[1] ? n(e.n[0]) : `${n(e.n[0])} to ${n(e.n[1])}`} × ${esc(e.item)} = <b>${balRange(e.usd[0], e.usd[1])}</b> · ${esc(e.how)}${e.reports > 1 && e.how !== "oryx" ? `, ${n(e.reports)} reports` : ""} · ${new Date(e.ts * 1000).toLocaleDateString()}
    · price ${esc(e.price.basis)} ${e.price.year}${e.price.dollars && e.price.dollars !== e.price.year ? ` in ${e.price.dollars} dollars` : ""}: ${e.price.sources.map(s_ => `<a href="${esc(s_.url)}" target="_blank" rel="noopener noreferrer">${esc(s_.name.split(",")[0])}</a>`).join(", ")}${e.urls.length > 1 ? ` · ${e.urls.slice(1, 6).map((u, i) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${i + 2}</a>`).join(" ")}` : ""}</div></div>`;
  const unp = Object.entries(C.unpriced_oryx || {}).filter(([, v]) => v);
  return `<h4>Cost so far <span class="muted">${C.since ? `priced since ${new Date(C.since * 1000).toLocaleDateString()}` : "from Oryx's losses"}${C.dollars ? `, in ${C.dollars} dollars` : ""}</span></h4>
    ${C.sides.length ? `<div class="tscroll"><table class="utable small baltab"><thead><tr class="muted"><th></th><th class="num">Total</th><th class="num">Lost</th><th class="num">Attacking</th><th class="num">Defending</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}
    ${(C.damage || []).map(d => `<div class="li"><span class="lt">${esc(d.what)}, ${esc(d.side)}: <b>${balLink(balMoney(d.usd_m), d.sources[0])}</b>${d.dollars && d.usd_given !== d.usd ? ` <span class="muted">(${balMoney(d.usd_given)} in ${d.year} dollars)</span>` : ""}</span><div class="lm">${esc(d.period)} · ${esc(d.by)}, ${esc(d.published)} · ${esc(d.note)} · ${d.sources.map(s_ => `<a href="${esc(s_.url)}" target="_blank" rel="noopener noreferrer">${esc(s_.name.split(",")[0])}</a>`).join(", ")}</div></div>`).join("")}
    ${C.troops ? `<div class="li"><span class="lt">Keeping U.S. troops there, a year: ${C.troops.groups.map(g => `<b>${balRange(g.year[0], g.year[1])}</b> for ${n(g.n)} ${esc(g.label)}`).join("; ")}</span><div class="lm">At ${balMoney(C.troops.rate[0])} to ${balMoney(C.troops.rate[1])} a troop a year${C.troops.dollars ? ` in ${C.troops.dollars} dollars (${balMoney(C.troops.rate_given[0])} FY${C.troops.rate_years[0]}, ${balMoney(C.troops.rate_given[1])} FY${C.troops.rate_years[1]})` : ""} · ${esc(C.troops.note)} · ${C.troops.sources.map(s_ => `<a href="${esc(s_.url)}" target="_blank" rel="noopener noreferrer">${esc(s_.name.split(",")[0])}</a>`).join(", ")}</div></div>` : ""}
    ${unp.length ? `<p class="small muted">Not priced: ${unp.map(([s_, v]) => `${n(v)} of ${esc(s_)}'s losses on Oryx`).join(", ")} (types not on the price list)</p>` : ""}
    ${C.dollars ? `<p class="small faint">${C.dollars} dollars: ${costDeflCites(C.deflators, ["dod-procurement", "dod-total", "cpi-u"])}.</p>` : ""}
    ${C.n_events ? `<details class="bdeals"><summary>${n(C.n_events)} priced event${C.n_events === 1 ? "" : "s"}</summary><div class="list">${C.events.slice(0, 80).map(ev).join("")}</div></details>` : ""}`;
}
// The running log: every money entry for a theater or command, newest first, filtered by kind, country and words.
document.addEventListener("toggle", async e => {
  const d = e.target; if (!d.matches || !d.matches("details.blog") || !d.open || d.logData) return;
  const [kind, id] = d.dataset.blog.split("|");
  try { d.logData = await api(`/api/balance/log?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}`); } catch (er) { d.querySelector(".blogb").innerHTML = `<p class="small err">${esc(er.message)}</p>`; return; }
  const L = d.logData, opt = (k, label, list) => `<select data-blf="${k}" aria-label="${label}"><option value="">${label}</option>${list.map(v => `<option>${esc(v)}</option>`).join("")}</select>`;
  d.querySelector(".blogb").innerHTML = `<div class="row pofilt">${opt("kind", "Every kind", L.kinds)}${opt("country", "Every country", L.countries)}<input type="search" data-blf="q" placeholder="Search" aria-label="Search the log"></div><div class="list blogl"></div>`;
  balLogDraw(d);
}, true);
document.addEventListener("input", e => { const d = e.target.closest && e.target.closest("details.blog"); if (d && e.target.dataset.blf) balLogDraw(d); });
function balLogDraw(d) {
  const f = k => (d.querySelector(`[data-blf="${k}"]`) || {}).value || "", q = f("q").toLowerCase();
  const rows = d.logData.entries.filter(r => (!f("kind") || r.kind === f("kind")) && (!f("country") || r.country === f("country")) && (!q || JSON.stringify(r).toLowerCase().includes(q)));
  d.querySelector(".blogl").innerHTML = rows.slice(0, 200).map(r => `<div class="li"${r.event ? ` data-ev="${esc(r.event)}" role="button" tabindex="0"` : ""}><span class="lt"><span class="muted">${r.ts ? new Date(r.ts * 1000).toLocaleDateString() : ""}</span> <b>${esc(r.kind)}</b>${r.country ? `, ${esc(r.country)}` : ""}${r.usd ? `: <b>${balRange(r.usd[0], r.usd[1])}</b>` : ""}</span>
    <div class="lm">${esc(r.text)}${r.note ? ` · ${esc(r.note)}` : ""} · ${r.links.filter(l => l.url).map(l => `<a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.name)}</a>`).join(", ")}</div></div>`).join("")
    || `<p class="small muted">${d.logData.n ? "Nothing matches." : "Nothing in the log yet."}</p>`;
}
// Aid, promised against given: U.S. aid to its countries by stage (ForeignAssistance.gov), and for Ukraine every donor's
// commitments against allocations and the U.S. acts (Kiel), each figure linked.
function balAidHtml(A, K) {
  const ST = [["requested", "Requested"], ["appropriated", "Appropriated"], ["obligated", "Obligated"], ["disbursed", "Disbursed"]];
  let h = "";
  if ((A || []).length) h += `<h4>U.S. aid <span class="muted">fiscal years ${A[0].from} to ${A[0].to}, ForeignAssistance.gov</span></h4><p class="small faint">Requested and appropriated are State's and USAID's country plans; supplemental laws and drawdowns show under obligated.</p><div class="tscroll"><table class="utable small baltab"><thead><tr class="muted"><th></th>${ST.map(([, l]) => `<th class="num">${l}</th>`).join("")}<th class="num">Not yet disbursed</th></tr></thead><tbody>
    ${A.map(r => `<tr><td>${esc(r.country)}</td>${ST.map(([k]) => `<td class="num">${r.totals[k] ? balLink(balMoney(r.totals[k]), r.proof) : "–"}</td>`).join("")}<td class="num">${r.undisbursed ? balMoney(r.undisbursed) : "–"}</td></tr>`).join("")}</tbody></table></div>`;
  if (K) h += `<h4>Aid to Ukraine, every donor <span class="muted">Kiel Institute, release ${esc(K.release)}</span></h4><p class="small">${balMoney(K.total.allocated)} given of ${balMoney(K.total.committed)} committed</p>
    <div class="tscroll"><table class="utable small baltab"><thead><tr class="muted"><th>Donor</th><th class="num">Committed</th><th class="num">Allocated</th><th class="num">Not yet given</th></tr></thead><tbody>
    ${K.donors.slice(0, 15).map(d => `<tr><td>${esc(d.donor)}</td><td class="num">${balLink(balMoney(d.committed), d.proof)}</td><td class="num">${balMoney(d.allocated)}</td><td class="num">${d.gap ? balMoney(d.gap) : "–"}</td></tr>`).join("")}</tbody></table></div>
    ${(K.acts || []).length ? `<details class="bdeals"><summary>U.S. acts for Ukraine (${K.acts.length})</summary><div class="list">${K.acts.map(a => `<div class="li"><span class="lt">${balLink(a.name, { url: a.sources[0] })}: <b>${balMoney(a.total)}</b></span></div>`).join("")}</div></details>` : ""}`;
  return h;
}

const gfxFit = svg => String(svg).replace(/(<svg[^>]*?) width="\d+" height="\d+"/, '$1 width="100%" height="100%" preserveAspectRatio="xMidYMid meet"');

// The theaters' world map at the top of the War Room (as ACLED's Conflict Index): a still map, countries outside every
// theater grey, each theater filled by its level and outlined. Hover names it with its events; a click opens its card
// with an Open theater button. No marks on it.
const TW_LEVEL = { FLASH: "Flash", IMMEDIATE: "Immediate", PRIORITY: "Priority", ROUTINE: "Routine", QUIET: "Quiet" };
async function twFill(box) {
  if (!box) return;
  let d; try { d = await api("/api/war/world"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  if (!box.isConnected) return;
  const byId = Object.fromEntries(d.theaters.map(t => [t.id, t]));
  box.innerHTML = `<div class="twwrap">${d.svg}<div class="mztag twtag" hidden></div></div>
    <div class="twleg small">${d.legend.map(l => `<span><i style="background:${l.color}"></i>${TW_LEVEL[l.level] || esc(l.level)}</span>`).join("")}<span><i class="twgrey"></i>Not a theater</span></div>`;
  const svg = box.querySelector("svg"), wrap = box.querySelector(".twwrap"), tag = box.querySelector(".twtag");
  const ths = el => (el && el.dataset.th ? el.dataset.th.split(",") : []).map(id => byId[id]).filter(Boolean);
  const lit = ids => svg.querySelectorAll(".twth").forEach(p => p.classList.toggle("twon", !!ids && p.dataset.th.split(",").some(x => ids.includes(x))));
  if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
    svg.addEventListener("pointermove", e => { const p = e.target.closest(".twth"), T = ths(p);
      if (!T.length) { tag.hidden = true; lit(null); return; }
      lit(T.map(t => t.id)); tag.innerHTML = T.map(t => `<b>${esc(t.name)}</b> · Events: ${n(t.n_events)}`).join("<br>"); tag.hidden = false;
      const R = wrap.getBoundingClientRect(); tag.style.left = Math.max(4, Math.min(R.width - tag.offsetWidth - 4, e.clientX - R.left + 14)) + "px"; tag.style.top = Math.max(4, e.clientY - R.top - tag.offsetHeight - 10) + "px"; });
    svg.addEventListener("pointerleave", () => { tag.hidden = true; lit(null); });
  }
  svg.addEventListener("click", e => { wrap.querySelectorAll(".twcard").forEach(c => c.remove()); const p = e.target.closest(".twth"), T = ths(p); if (!T.length) return;
    const card = document.createElement("div"); card.className = "twcard"; card.setAttribute("role", "dialog");
    card.innerHTML = `<button type="button" class="mzx" aria-label="Close">×</button>` + T.map(t => `<div class="twc"><div class="twch" style="background:${(d.legend.find(l => l.level === (t.level || "QUIET")) || {}).color || "#888"}">${esc(t.name)}</div>
      <dl class="twdl"><dt>Level</dt><dd>${TW_LEVEL[t.level] || "Quiet"}</dd><dt>Countries</dt><dd>${esc(t.countries.join(", "))}</dd>
      <dt>Events now</dt><dd>${n(t.n_events)} from ${n(t.n_sources)} outlets${t.trend ? ` · trend ×${(+t.trend).toFixed(1)}` : ""}</dd>
      ${t.acled ? `<dt>ACLED</dt><dd>${n(t.acled.events)} events, ${n(t.acled.fatalities)} fatalities (${esc(t.acled.from)} to ${esc(t.acled.to)})</dd>` : ""}
      ${t.figures.length ? `<dt>Figures</dt><dd>${t.figures.map(esc).join(" · ")}</dd>` : ""}
      ${t.headline ? `<dt>Top story</dt><dd>${esc(t.headline)}</dd>` : ""}${t.last ? `<dt>Updated</dt><dd>${posted(t.last)}</dd>` : ""}</dl>
      <button type="button" class="small primary" data-twgo="${esc(t.id)}">Open theater</button>${t.acled ? `<p class="faint small">${esc(t.acled.cite)}</p>` : ""}</div>`).join("");
    wrap.appendChild(card);
    const R = wrap.getBoundingClientRect(); card.style.left = Math.max(4, Math.min(R.width - card.offsetWidth - 4, e.clientX - R.left + 10)) + "px"; card.style.top = Math.max(4, Math.min(R.height - card.offsetHeight - 4, e.clientY - R.top - 20)) + "px";
    card.onclick = ev => { ev.stopPropagation(); const g = ev.target.closest("[data-twgo]"); if (g) location.hash = "#theater=" + encodeURIComponent(g.dataset.twgo); else if (ev.target.closest(".mzx")) card.remove(); }; });
}

/* ----- Official assessments: chapters of official reports (official-reports.json) that cover a theater or a command,
   each chapter's key findings as published, linked to its page ----- */
// Fetched before the window is drawn, so the section is a tab of its own; nothing at all when no report covers it.
// Commands: one Official assessments tab (its h2) holding both, as before.
async function offHtml(q) { const p = await offParts(q); if (!p.off && !p.uscc) return ""; return "<h2>Official assessments</h2>" + p.off.replace(/^<h3>Official assessments<\/h3>/, "") + p.uscc; }
// The official assessments (with the budget books) and the USCC's other research, apart: a theater shows them on two pages.
async function offParts(q) {
  let d; try { d = await api("/api/official?" + q); } catch (_) { return { off: "", uscc: "" }; }
  if (!(d.reports || []).length && !(d.more || []).length && !d.budget) return { off: "", uscc: "" };
  const bud = d.budget, m = v => v ? "$" + (v / 1e6).toFixed(2) + " bn" : "-";
  const budHtml = bud ? `<h3>${esc(bud.title)} <span class="muted">US$, ${esc(bud.note)}</span></h3><div class="tbl"><table class="small"><tr><th>Category</th>${bud.years.map(y => `<th class="num">FY ${y}</th>`).join("")}</tr>
    ${bud.categories.map(([t, v]) => `<tr><td>${esc(t)}</td>${v.map(x => `<td class="num">${m(x)}</td>`).join("")}</tr>`).join("")}<tr><td><b>Total</b></td>${bud.total.map(x => `<td class="num"><b>${m(x)}</b></td>`).join("")}</tr></table></div>
    <details class="offch"><summary><b>By component</b></summary><div class="tbl"><table class="small">${bud.components.map(([t, v]) => `<tr><td>${esc(t)}</td>${v.map(x => `<td class="num">${m(x)}</td>`).join("")}</tr>`).join("")}</table></div><p class="small"><a href="${esc(bud.comp_url)}" target="_blank" rel="noopener noreferrer">Table 3, archive copy</a></p></details>
    <p class="small"><a href="${esc(bud.url)}" target="_blank" rel="noopener noreferrer">${esc(bud.where)}</a> · <a href="${esc(bud.archive)}" target="_blank" rel="noopener noreferrer">archive copy of ${esc(bud.archived)}</a> · FY ${bud.fy} requested, later years planned</p>` : "";
  const more = (d.more || []).length ? `<h3>More from USCC <span class="muted">research naming this theater's countries</span></h3><div class="list">${d.more.map(x => `<div class="li"><div class="lt"><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a></div>
    <div class="lm">${esc(x.type || "")}${x.ts ? ` · ${esc(new Date(x.ts * 1000).toLocaleDateString())}` : ""}${x.excerpt ? ` · ${esc(x.excerpt.slice(0, 220))}${x.excerpt.length > 220 ? "…" : ""}` : ""}</div></div>`).join("")}</div>` : "";
  const off = (d.reports || []).length || d.budget ? `<h3>Official assessments</h3>` + (d.reports || []).map(r => `<p class="small muted"><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.short || r.title)}</a>
      · ${esc(r.publisher)}, ${esc(r.kind_note || r.kind || "")} · published ${esc(r.published)}${r.current_as_of ? `, current as of ${esc(r.current_as_of)}` : ""}</p>
    ${r.chapters.map(c => `<details class="offch"><summary><b>Chapter ${c.n}: ${esc(c.title)}</b> <span class="muted">p. ${c.page}</span></summary>
      <ul>${c.findings.map(f => `<li>${esc(f)}</li>`).join("")}</ul>${(c.figures || []).length ? `<p class="small"><b>Figures:</b> ${c.figures.map(f => `${esc(f.text)} <span class="muted">(${esc(f.label)}, p. ${f.page})</span>`).join(" · ")}</p>` : ""}<p class="small"><a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">Key findings, page ${c.page}</a></p></details>`).join("")}`).join("") + budHtml : "";
  return { off, uscc: more };
}
