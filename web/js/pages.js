/* ================= opt-in pages ================= */
// Every watch page is the same module dashboard: its head and filters on top, then each of
// its sections a card on show (no tabs), the short ones half width so they sit side by side on a wide screen.
const MOD_HALF = ["Fuel", "Ammo", "Food", "Official releases", "Outlets read for your picks", "Also covering this", "Official records"];
const modDash = (h, pre = [], widths = {}) => dashSections(h, { key: "mod-", half: MOD_HALF, pre, widths });
// A watch page's figures: its events by precedence, its official releases, what the last crawl brought, and where.
function modGlance(d, extra = []) {
  const E = d.events || [], lv = k => E.filter(e => e.level === k).length, where = {};
  E.forEach(e => { const k = (e.countries || [])[0] || (e.regions || [])[0]; if (k) where[k] = (where[k] || 0) + 1; });
  return [dashGlance([{ v: n(E.length), l: "Events", go: "mod-in-the-news" }, { v: n(lv("FLASH")), l: "Flash", cls: "FLASH" }, { v: n(lv("IMMEDIATE")), l: "Immediate", cls: "IMMEDIATE" },
      { v: n(lv("PRIORITY")), l: "Priority", cls: "PRIORITY" }, (d.official || []).length ? { v: n(d.official.length), l: "Official releases", go: "mod-official-releases" } : null,
      d.run ? { v: n(d.run.new), l: "New last crawl", sub: ago(d.run.at) } : null, ...extra], { key: "mod-glance", w: Object.keys(where).length ? 8 : 12 }),
    Object.keys(where).length ? dashCard({ key: "mod-where", title: "Where", w: 4, body: dashBars(Object.entries(where), { max: 6 }) }) : ""];
}
async function loadModule(mid) {
  const info = MODINFO[mid] || [mid, ""];
  if (!MODS.includes(mid)) {
    $("#v-mod").innerHTML = `<div class="vhead"><div><h1>${esc(info[0])}</h1></div></div><div class="optin"><p>${esc(info[1])}</p><p class="muted">This page is off. Turn it on in Settings under Pages.</p><button class="primary" id="modon">Open Settings</button></div>`;
    $("#modon").onclick = openSettings; return;
  }
  $("#v-mod").innerHTML = `<div class="vhead"><div><h1>${esc(info[0])}</h1></div></div>${loaderHtml()}`;
  if (mid === "cyber" && SW.tab !== "news") { swRender(); return; }
  const d = await api(`/api/module?id=${mid}`);
  if (mid === "simplycyber") { renderSC(d); return; }
  if (mid === "politics") { renderPolitics(d); return; }
  if (mid === "religion" || mid === "sports") { renderInterest(d); return; }
  const P = PROF || {};
  let h = `<div class="vhead${mid === "cyber" ? " vtabs" : ""}"><div><h1>${esc(d.name)}</h1>${mid === "cyber" ? swTabs("news") : ""}${d.local ? `<p>Limited to ${esc([P.city, P.state].filter(Boolean).join(" or ") || "your area")}.</p>` : ""}</div><span class="spacer"></span>
    <span class="small muted">${d.run ? `Last crawl ${ago(d.run.at)}, ${d.run.new} new articles` : "Not crawled yet"}</span>${pageRefresh(d.id)}</div>`;
  if (d.local && !(P.city || P.state)) h += `<p class="help">This page needs your city or state. Add them in <a href="#" class="opset">Settings</a>.</p>`;
  if (mid === "survival") h += pricesHtml(d.prices || {});
  if (mid === "traffic") h += d.traffic_live ? trafficHtml(d.traffic || {}, d.traffic_state, P.state)
    : P.state ? `<div class="optin"><p><b>${esc(P.state)}</b> does not publish its 511 data in a form Piquet can read for free, so this page shows closure, crash and road work news that names ${esc(P.state)}.</p>${d.traffic_state ? `<p><a href="https://${esc(d.traffic_state)}" target="_blank" rel="noopener noreferrer">Open ${esc(d.traffic_state)} for the live map ↗</a></p>` : ""}<p class="small muted">Live 511 data works for Alaska, Arizona, Connecticut, Florida, Georgia, Idaho, Louisiana, Maine, Nevada, New Hampshire, North Carolina, Pennsylvania, Utah, Vermont and Wisconsin.</p></div>`
    : `<div class="empty">Pick your state in Settings to see its road closures.</div>`;
  if (mid === "crime") h += `<p class="help">Arrest and crime reporting that names ${esc([P.city, P.state].filter(Boolean).join(" or ") || "your area")}. Booking photos are not collected. Most sheriff's offices post their own jail roster, which you can open from their site.</p>`;
  // Official releases sit beside the news, a third of the row, so neither leaves the row half empty.
  let off = "";
  if (d.official.length) off += `<h2>Official releases <span class="muted">from city, county, state and federal sites, last 14 days</span></h2><div class="list">${d.official.map(o =>
    `<div class="li"><div class="lm"><span class="badge off">${esc(o.host)}</span> ${dtg(o.published)}</div><a class="lt" href="${esc(o.url)}" target="_blank" rel="noopener noreferrer">${esc(o.title)}</a>${o.lede ? `<div class="small muted">${esc(o.lede)}</div>` : ""}</div>`).join("")}</div>`;
  if (!d.terms.length || !d.events.length) { h += off; off = ""; }
  if (d.terms.length) h += `<h2>In the news <span class="muted">${d.events.length} events</span></h2>` + (d.events.length ? `<div class="grid">${d.events.map(card).join("")}</div>` :
    `<div class="empty">Nothing yet. The first crawl for this page runs within ${d.run ? "the hour" : "a few minutes"}, or press Refresh.</div>`)
    + `<p class="help">Watching for: ${esc(d.terms.join(", "))}. Change the list in config.json under modules.</p>`;
  h += off;
  $("#v-mod").innerHTML = modDash(h, modGlance(d, [d.terms.length ? { v: n(d.terms.length), l: "Words watched" } : null]), off ? { "In the news": 8, "Official releases": 4 } : {});
  $$("#v-mod .opset").forEach(a => a.onclick = e => { e.preventDefault(); openSettings(); });
  $$("#v-mod [data-tf]").forEach(b => b.onclick = () => { $$("#v-mod [data-tf]").forEach(x => x.classList.toggle("on", x === b)); filterTraffic(); });
  const tq = $("#tfq"); if (tq) tq.oninput = filterTraffic;
}
/* Politics: every control saves at once and the page redraws from the server's answer. */
let POL = null, POLTAB = "conus";
const KINDNAME = { rulings: "Ruling", bills: "Law or bill", executive: "Executive", charges: "Charges", elections: "Election" };
function renderPolitics(d) {
  POL = d; const c = d.cfg, ct = d.counts || {};
  const chip = (group, k, label, on, n, title = "") => `<button type="button" class="${on ? "on" : ""}" aria-pressed="${on}" data-pg="${group}" data-pk="${esc(k)}"${title ? ` title="${esc(title)}"` : ""}>${esc(label)}${n ? ` <span class="muted">${n}</span>` : ""}</button>`;
  const scopeName = x => x === "national" ? "National" : x === "oconus" ? "OCONUS" : x;
  const tags = pol => [...(pol.flags || []).map(f => "⚑ " + f), ...pol.scopes.map(scopeName), ...(pol.desks || []).map(k => d.desks[k]), ...pol.kinds.map(k => d.kinds[k]), ...pol.topics.map(k => d.topics[k])];
  const LEANC = { libertarian: "var(--priority)", republican: "var(--flash)", independent: "var(--muted)", democrat: "var(--accent)" };
  const leanBar = L => { const tot = Object.values(L || {}).reduce((a, b) => a + b, 0); if (!tot) return "";
    return `<div class="leanbar" title="${esc(Object.entries(L).map(([k, v]) => `${d.leans[k] ? d.leans[k].name : k}: ${v}`).join(", "))}">${Object.keys(d.leans).filter(k => L[k]).map(k => `<i style="flex:${L[k]};background:${LEANC[k] || "var(--muted)"}"></i>`).join("")}</div>
      <div class="small muted">${Object.keys(d.leans).filter(k => L[k]).map(k => `${esc(d.leans[k].name.split(" ")[0])} ${L[k]}`).join(" · ")}${Object.keys(L).length === 1 ? ` · <b>only one lean covers this</b>` : ""}</div>`; };
  let h = `<div class="vhead"><div><h1>Politics</h1></div><span class="spacer"></span>
    <span class="small muted">${d.docs_at ? `Records read ${ago(d.docs_at)}` : "Not read yet"}</span>${pageRefresh("politics")}</div>
    ${pageFilters("politics", `<div style="display:grid;gap:10px">
      <div><b class="small">Where</b> <span class="small muted">National covers Congress, the Supreme Court and federal courts, the White House and agencies.</span>
        <div class="chips" style="margin-top:6px">${chip("national", "1", "National", c.national, ct.scopes?.national)}
          ${c.states.map(st => chip("state", st, st + " ✕", true, ct.scopes?.[st])).join("")}
          <select id="poladd" aria-label="Add a state" style="max-width:180px"><option value="">Add a state</option>${d.states.filter(x => !c.states.includes(x)).map(x => `<option>${esc(x)}</option>`).join("")}</select></div></div>
      <div><b class="small">What kind</b> <span class="small muted">${c.kinds.length ? "Only these." : "All kinds. Tap to narrow."}</span>
        <div class="chips" style="margin-top:6px">${Object.entries(d.kinds).map(([k, l]) => chip("kind", k, l, c.kinds.includes(k), ct.kinds?.[k])).join("")}</div></div>
      <div><b class="small">About</b> <span class="small muted">${c.topics.length ? "Only these subjects." : "Every subject. Tap to narrow."}</span>
        <div class="chips" style="margin-top:6px">${Object.entries(d.topics).map(([k, l]) => chip("topic", k, l, c.topics.includes(k), ct.topics?.[k])).join("")}</div>
        <label class="small muted" style="display:flex;gap:6px;align-items:center;margin-top:8px">Your own words, comma separated
          <input type="text" id="polwords" value="${esc(c.words || "")}" placeholder="Flock, school board, data center" style="flex:1;min-width:160px"></label></div>
      <div><b class="small">Perspectives</b> <span class="small muted">Read the outlets of each lean you pick. Every story shows which leans carry it, picked or not.</span>
        <div class="chips" style="margin-top:6px">${Object.entries(d.leans).map(([k, x]) => chip("lean", k, x.name, c.leans.includes(k), ct.leans?.[k], x.about + ` · ${x.outlets} outlets`)).join("")}
          ${c.leans.length ? chip("leanonly", "1", "Only stories these cover", c.lean_only) : ""}</div></div>
      <div><b class="small">Desks</b> <span class="small muted">${c.desks.length ? "Only stories and records from these." : "Every desk. Tap to narrow."}</span>
        <div class="chips" style="margin-top:6px">${Object.entries(d.desks).map(([k, l]) => chip("desk", k, l, c.desks.includes(k), ct.desks?.[k])).join("")}</div></div>
      <div><b class="small">Flags</b> <span class="small muted">Bills, acts or words to watch for anywhere in the news and the official records: <code>H.R. 1234</code>, <code>S. 512</code>, <code>SAVE Act</code>, <code>stablecoin</code>. Flagged stories lead the page, and those set to alert push to dossiers that take Politics alerts.</span>
        <div class="chips" style="margin-top:6px">${c.flags.map((f, i) => `<span class="flagchip"><button type="button" class="${f.alert ? "on" : ""}" data-pflag="${i}" aria-pressed="${!!f.alert}" title="${f.alert ? "Alerts on. Tap to turn off." : "Tap to alert on this flag."}">⚑ ${esc(f.text)}${ct.flags?.[f.text] ? ` <span class="muted">${ct.flags[f.text]}</span>` : ""}</button><button type="button" class="ghost small" data-pflagdel="${i}" aria-label="Remove flag ${esc(f.text)}">✕</button></span>`).join("")}
          <input type="text" id="polflag" placeholder="Add a flag and press Enter" maxlength="80" style="max-width:240px"></div></div>
    </div>`, (c.national ? 1 : 0) + c.states.length + c.kinds.length + c.topics.length + c.leans.length + c.desks.length + c.flags.length + (c.words ? 1 : 0))}`;
  const home = d.events.filter(e => e.pol.us !== false), abroad = d.events.filter(e => e.pol.us === false), world = POLTAB === "oconus", shown = world ? abroad : home;
  h += `<div class="tabstrip cards nocm">${[["conus", "CONUS", home.length], ["oconus", "OCONUS", abroad.length], ["elections", "Elections", ""]].map(([k, t, n]) => `<button type="button" data-poltab="${k}" class="${POLTAB === k ? "cur" : ""}">${t}${n !== "" ? ` <span class="muted">${n}</span>` : ""}</button>`).join("")}</div>` + winOpen();
  if (POLTAB === "elections") { $("#v-mod").innerHTML = h + `<div id="elexbox" class="elbox"><p class="small muted">Loading results…</p></div>` + winClose(); fixWin(); polBind(); elexDraw(); return; }
  if (!world && !c.national && !c.states.length) h += `<div class="empty">Pick National, a state, or both to start.</div>`;
  const docs = world ? [] : d.docs || [];
  if (docs.length) {
    const groups = ["rulings", "bills", "executive"].map(k => [k, docs.filter(x => x.kind === k)]).filter(([, v]) => v.length);
    h += `<h2>Official records <span class="muted">opinions, laws and federal actions, last 60 days</span></h2>` + groups.map(([k, v]) =>
      `<details class="region"${k === groups[0][0] ? " open" : ""}><summary>${esc(d.kinds[k])} <span class="badge">${v.length}</span></summary><div class="list">${v.slice(0, 60).map(x =>
        `<div class="li"><div class="lm"><span class="badge off">${esc(x.source)}</span> ${esc(scopeName(x.scope))} · ${dtg(x.ts)}</div>
          <a class="lt" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>${x.summary ? `<div class="small muted">${esc(x.summary)}</div>` : ""}
          ${x.pol.topics.length || (x.pol.flags || []).length ? `<div class="small">${(x.pol.flags || []).map(f => `<span class="badge closed">⚑ ${esc(f)}</span>`).join(" ")} ${x.pol.topics.map(t => `<span class="badge">${esc(d.topics[t])}</span>`).join(" ")}</div>` : ""}</div>`).join("")}</div></details>`).join("");
  }
  h += `<h2>In the news <span class="muted">${shown.length} events</span></h2>` + (shown.length
    ? `<div class="grid">${shown.map(e => card(e).replace(/<\/article>\s*$/, `${leanBar(e.pol.leans)}<div class="small" style="margin-top:6px">${tags(e.pol).map(t => `<span class="badge${t.startsWith("⚑") ? " closed" : ""}">${esc(t)}</span>`).join(" ")}</div></article>`)).join("")}</div>`
    : `<div class="empty">Nothing matches yet. ${c.topics.length || c.kinds.length || c.words ? "Try fewer filters, or" : "The first crawl brings the statehouse papers in, or"} press Refresh.</div>`);
  const kinds = Object.entries(ct.kinds || {}).map(([k, v]) => [d.kinds[k] || k, v]), fl = c.flags.reduce((a, f) => a + ((ct.flags || {})[f.text] || 0), 0);
  const pre = [dashGlance([{ v: n(home.length), l: "CONUS events" }, { v: n(abroad.length), l: "OCONUS events" }, { v: n((d.docs || []).length), l: "Official records", go: "mod-official-records" },
      { v: n(c.flags.length), l: "Flags", sub: fl ? `${n(fl)} hits` : "" }, { v: n(c.states.length + (c.national ? 1 : 0)), l: "Places followed" }, { v: n(c.leans.length), l: "Leans read" }], { key: "pol-glance", w: kinds.length ? 8 : 12 }),
    kinds.length ? dashCard({ key: "pol-kinds", title: "By kind", w: 4, body: dashBars(kinds, { max: 6 }) }) : ""];
  $("#v-mod").innerHTML = modDash(h, pre) + winClose();
  pageTabs($("#v-mod"), "politics-" + POLTAB);
  polBind();
}
function polBind() {
  const save = async patch => {
    const body = { ...POL.cfg, ...patch }, nAdd = addedPicks(POL.cfg, patch);
    if (nAdd && !await askData("picks", { n: nAdd, label: "Politics" }, null, "Follow")) return;
    try { const r = await post("/api/politics", body); renderPolitics(r); if (r.chrome) chromePrompt(r.chrome, () => loadModule("politics")); } catch (e) { toast(e.message); }
  };
  $$("#v-mod [data-poltab]").forEach(b => b.onclick = () => { POLTAB = b.dataset.poltab; renderPolitics(POL); });
  $$("#v-mod [data-pg]").forEach(b => b.onclick = () => {
    const g = b.dataset.pg, k = b.dataset.pk, cfg = POL.cfg;
    if (g === "national") save({ national: !cfg.national });
    else if (g === "state") save({ states: cfg.states.filter(x => x !== k) });
    else if (g === "kind") save({ kinds: cfg.kinds.includes(k) ? cfg.kinds.filter(x => x !== k) : [...cfg.kinds, k] });
    else if (g === "topic") save({ topics: cfg.topics.includes(k) ? cfg.topics.filter(x => x !== k) : [...cfg.topics, k] });
    else if (g === "lean") save({ leans: cfg.leans.includes(k) ? cfg.leans.filter(x => x !== k) : [...cfg.leans, k] });
    else if (g === "leanonly") save({ lean_only: !cfg.lean_only });
    else if (g === "desk") save({ desks: cfg.desks.includes(k) ? cfg.desks.filter(x => x !== k) : [...cfg.desks, k] });
  });
  $$("#v-mod [data-pflag]").forEach(b => b.onclick = () => save({ flags: POL.cfg.flags.map((f, i) => i === +b.dataset.pflag ? { ...f, alert: !f.alert } : f) }));
  $$("#v-mod [data-pflagdel]").forEach(b => b.onclick = () => save({ flags: POL.cfg.flags.filter((_, i) => i !== +b.dataset.pflagdel) }));
  $("#polflag").onkeydown = e => { if (e.key !== "Enter") return; const t = e.target.value.trim(); if (t.length < 2) return;
    if (POL.cfg.flags.some(f => f.text.toLowerCase() === t.toLowerCase())) { toast("Already flagged."); return; }
    save({ flags: [...POL.cfg.flags, { text: t, alert: true }] }); };
  $("#poladd").onchange = e => { if (e.target.value) save({ states: [...POL.cfg.states, e.target.value] }); };
  $("#polwords").onchange = e => save({ words: e.target.value.trim() });
}
/* Elections: AP's results for the general election, as a map of each office with every race's numbers. */
let ELX = null, ELXO = "S", ELXV = "seats", ELXQ = "", ELXPIN = "", ELXT = null;
const ELXC = { Dem: ["#2F5BD3", "#97ABE8"], GOP: ["#D2281E", "#EA9690"], Ind: ["#7B6A9E", "#C2B7D6"] };
const elxParty = p => ELXC[p] ? p : "Ind";
function elxSvg(E, o, view) { const B = E.base, L = E.offices[o].layers[view]; if (!B || !L) return "";
  // each state is a named control a keyboard reaches (Enter or Space shows its races), not only a shape to hover.
  return `<svg class="elmap" ${B.frame} role="group" aria-label="${esc(E.offices[o].name)} results map, one control per state"><defs>${L.defs}</defs><style>${B.css}</style>${Object.entries(B.paths).map(([st, d]) => `<path d="${d}" fill="${L.fills[st] || "#fff"}" class="es" data-st="${st}" tabindex="0" role="button" aria-label="${esc(E.states[st] || st)}"/>`).join("")}<g aria-hidden="true">${L.marks}</g></svg>`; }
function elxCall(r) { if (r.runoff) return "Runoff"; const won = r.c.some(c => c.w); return won ? `Called${r.eevp ? `, ${Math.round(r.eevp)}% of votes counted` : ""}` : r.eevp ? `${Math.round(r.eevp)}% of votes counted` : (r.call || "No results yet"); }
function elxTitle(r) { const n = (r.sn || ELX.states[r.st] || r.st).toUpperCase(); if (r.o === "H") return `${n} ${["", "0", "00"].includes(r.dist) || r.seat === "At Large" ? "AT LARGE" : "DISTRICT " + (+r.dist)}`;
  return `${n} ${ELX.offices[r.o].name.toUpperCase()}${r.o === "S" && /special/i.test(r.seat) ? ` (${r.seat.toUpperCase()})` : ""}`; }
function elxRace(r, n = 6) { const up = r.upd ? new Date(r.upd).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
  return `<div class="elrace"><div class="elrh"><b>${esc(elxTitle(r))}</b><span class="small muted">${esc(elxCall(r))}</span></div>
    <table><tr><th>Candidate</th><th>Votes</th><th>Pct</th></tr>${r.c.slice(0, n).map(c => `<tr class="${c.w ? "w" : ""}"><td><i style="background:${ELXC[elxParty(c.p)][0]}"></i>${c.w ? "✓ " : ""}${esc(c.n)}${c.inc ? " <span class=\"muted\">(i)</span>" : ""} <small class="muted">${esc(c.p)}</small></td><td>${c.v.toLocaleString()}</td><td>${(+c.pct).toFixed(1)}%</td></tr>`).join("")}</table>
    ${r.flip && r.held ? `<div class="small muted">Flipped from ${esc(r.held)}</div>` : ""}${up ? `<div class="small muted">Updated ${esc(up)}</div>` : ""}</div>`; }
function elxBar(t, need) { const tot = t.total, D = t.seats.Dem || 0, G = t.seats.GOP || 0, I = t.seats.Ind || 0, open = Math.max(0, tot - D - G - I), pc = x => (x / tot * 100).toFixed(2) + "%";
  return `<div class="elbar" role="img" aria-label="Dem ${D}, GOP ${G}${I ? `, others ${I}` : ""}, ${open} not called"><i style="width:${pc(D)};background:${ELXC.Dem[0]}"></i><i style="width:${pc(I)};background:${ELXC.Ind[0]}"></i><i style="width:${pc(open)};background:var(--line)"></i><i style="width:${pc(G)};background:${ELXC.GOP[0]}"></i><b style="left:${pc(need)}"></b></div>
    <div class="elbarn"><span><b>${D}</b> Dem</span>${I ? `<span><b>${I}</b> Others</span>` : ""}<span class="muted">${open} not called · ${need} for control</span><span><b>${G}</b> GOP</span></div>`; }
async function elexDraw(force) {
  const box = $("#elexbox"); if (!box) return;
  try { if (!ELX || force) ELX = await api("/api/elections"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const E = ELX; if (E.none || !E.base) { box.innerHTML = `<div class="empty">No results for the ${esc(E.date || "")} election yet. They come in with the Politics refresh.</div>`; return; }
  const O = E.offices[ELXO], t = O.totals;
  box.innerHTML = `<div class="elhead"><div class="tabstrip">${Object.entries(E.offices).map(([k, x]) => `<button type="button" data-elo="${k}" class="${ELXO === k ? "cur" : ""}">${esc(x.name)}</button>`).join("")}</div><span class="spacer"></span>
      <select id="elxst" aria-label="State"><option value="">Pick a state</option>${Object.keys(E.base.paths).sort((a, b) => (E.states[a] || a).localeCompare(E.states[b] || b)).map(st => `<option value="${esc(st)}"${st === ELXPIN ? " selected" : ""}>${esc(E.states[st] || st)}</option>`).join("")}</select>
      <input type="search" id="elxq" value="${esc(ELXQ)}" placeholder="Search races, states, candidates" aria-label="Search races, states, candidates"></div>
    ${elxBar(t, t.needed)}
    <div class="elwrap"><div id="elxmap">${elxSvg(E, ELXO, ELXV)}</div><div id="elxtip" class="eltip" hidden></div></div>
    <div class="elfoot">${O.legend[ELXV]}<span class="spacer"></span><div class="seg">${Object.entries({ geo: "Geographic", seats: "Seats" }).map(([k, l]) => `<button type="button" data-elv="${k}" class="${ELXV === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
    <p class="small muted">AP estimates · Updated ${esc(E.when)}</p><div id="elxlist"></div>`;
  box.querySelectorAll("[data-elo]").forEach(b => b.onclick = () => { ELXO = b.dataset.elo; elexDraw(); });
  box.querySelectorAll("[data-elv]").forEach(b => b.onclick = () => { ELXV = b.dataset.elv; elexDraw(); });
  const q = $("#elxq"); q.oninput = () => { ELXQ = q.value; elxFind(); };
  const map = $("#elxmap"), tip = $("#elxtip"), races = st => E.races.filter(r => r.o === ELXO && r.st === st);
  const show = (ev, html) => { tip.innerHTML = html; tip.hidden = false; const w = map.getBoundingClientRect(), x = ev.clientX - w.left, y = ev.clientY - w.top;
    tip.style.left = Math.max(4, Math.min(w.width - tip.offsetWidth - 4, x + 14)) + "px"; tip.style.top = Math.max(4, Math.min(w.height - tip.offsetHeight - 4, y - tip.offsetHeight - 10 < 0 ? y + 16 : y - tip.offsetHeight - 10)) + "px"; };
  const tipFor = el => { const st = el.dataset.st, rid = el.dataset.r, rs = rid ? E.races.filter(r => r.id === rid) : races(st), nu = ((E.not_up || {})[ELXO] || {})[st] || {};
    const held = Object.entries(nu).flatMap(([p, ns]) => ns.map(n => `${esc(n)} <small class="muted">${esc(p)}</small>`));
    return rs.length ? rs.slice(0, ELXO === "H" && !rid ? 4 : 2).map(r => elxRace(r, 4)).join("") + (ELXO === "H" && !rid && rs.length > 4 ? `<div class="small muted">${rs.length - 4} more districts. Tap the state.</div>` : "")
      + (held.length && !rid ? `<div class="small muted">No election this year: ${held.join(", ")}</div>` : "")
      : `<div class="elrace"><div class="elrh"><b>${esc((E.states[st] || st).toUpperCase())}</b></div><div class="small">${held.length ? `No election this year: ${held.join(", ")}` : "No race this year"}</div></div>`; };
  map.onmousemove = ev => { const el = ev.target.closest("[data-st]"); if (!el) { tip.hidden = true; return; } show(ev, tipFor(el)); };
  map.onmouseleave = () => { tip.hidden = true; };
  map.onclick = ev => { const el = ev.target.closest("[data-st]"); if (!el) return; ELXPIN = el.dataset.st; $("#elxst").value = ELXPIN; elxList(); $("#elxlist").scrollIntoView({ block: "nearest", behavior: "smooth" }); };
  // A state with focus shows its tip beside it, as hovering does; Enter or Space picks it.
  map.onfocusin = ev => { const el = ev.target.closest("[data-st]"); if (!el) return; const b = el.getBoundingClientRect(); show({ clientX: b.left + b.width / 2, clientY: b.top + b.height / 2 }, tipFor(el)); };
  map.onfocusout = () => { tip.hidden = true; };
  map.onkeydown = ev => { if ((ev.key === "Enter" || ev.key === " ") && ev.target.closest("[data-st]")) { ev.preventDefault(); ev.target.closest("[data-st]").dispatchEvent(new MouseEvent("click", { bubbles: true })); } };
  $("#elxst").onchange = () => { ELXPIN = $("#elxst").value; elxList(); if (ELXPIN) announce(`${E.states[ELXPIN] || ELXPIN} races shown below`); };
  elxFind(); elxList();
  clearInterval(ELXT); if (E.live) ELXT = setInterval(() => { if (POLTAB === "elections" && $("#elexbox") && !document.hidden) elexDraw(true); else clearInterval(ELXT); }, 120000);
}
// Search dims what does not match: a state by name or postal code, a candidate, or a district.
function elxFind() { const q = ELXQ.trim().toLowerCase(), E = ELX, map = $("#elxmap"); if (!map) return;
  const hit = !q ? null : new Set(E.races.filter(r => r.o === ELXO && (r.st.toLowerCase() === q || (E.states[r.st] || "").toLowerCase().includes(q) || r.c.some(c => c.n.toLowerCase().includes(q)) || elxTitle(r).toLowerCase().includes(q))).map(r => r.st));
  map.querySelectorAll("[data-st]").forEach(el => el.classList.toggle("dim", !!hit && !hit.has(el.dataset.st)));
  if (hit && hit.size === 1) { ELXPIN = [...hit][0]; elxList(); } }
function elxList() { const L = $("#elxlist"), E = ELX; if (!L) return; const st = ELXPIN; if (!st) { L.innerHTML = ""; return; }
  const q = ELXQ.trim().toLowerCase(), rs = E.races.filter(r => r.st === st).sort((a, b) => "SGH".indexOf(a.o) - "SGH".indexOf(b.o) || (+a.dist || 0) - (+b.dist || 0))
    .filter(r => !q || r.st.toLowerCase() === q || (E.states[r.st] || "").toLowerCase().includes(q) || r.c.some(c => c.n.toLowerCase().includes(q)) || elxTitle(r).toLowerCase().includes(q));
  L.innerHTML = `<div class="elhead"><h3 style="margin:8px 0 4px">${esc(E.states[st] || st)}</h3><span class="spacer"></span><button type="button" class="ghost small" id="elxclose" aria-label="Close">✕</button></div><div class="elgrid">${rs.map(r => elxRace(r)).join("") || `<p class="small muted">No race this year</p>`}</div>`;
  $("#elxclose").onclick = () => { ELXPIN = ""; elxList(); }; }
/* Religion and Sports: pick faiths or sports and their scope. Each control saves at once. A pick
   whose outlets refuse plain requests asks about Chrome. */
let INT = null;
const SCOPENAME = { global: ["Worldwide", "The faith's own outlets and a worldwide news search"], local: ["Near me", "Bing News for your city and state"],
  national: ["National", "Your country's leagues"], international: ["International", "World competitions and foreign leagues"] };
function renderInterest(d) {
  INT = d; const c = d.cfg, key = d.id === "religion" ? "faiths" : "sports", picked = c[key];
  const chip = (g, k, label, on, n, title = "") => `<button type="button" class="${on ? "on" : ""}" aria-pressed="${on}" data-ig="${g}" data-ik="${esc(k)}"${title ? ` title="${esc(title)}"` : ""}>${esc(label)}${n ? ` <span class="muted">${n}</span>` : ""}</button>`;
  const sc = k => d.id === "sports" && k === "local" ? ["Local teams", "Bing News for sports in your city and state"] : SCOPENAME[k];
  let h = `<div class="vhead"><div><h1>${esc(d.name)}</h1></div><span class="spacer"></span>
    <span class="small muted">${d.at ? `Searched ${ago(d.at)}` : "Not searched yet"}</span>${pageRefresh(d.id, "Search now")}</div>
    <div class="morefilters on" style="display:grid;gap:10px">
      <div><b class="small">${d.id === "religion" ? "Faiths" : "Sports"}</b> <span class="small muted">${picked.length ? "Tap to add or remove." : "Pick one or more to start."}</span>
        <div class="chips" style="margin-top:6px">${Object.entries(d.choices).map(([k, x]) => chip("pick", k, x.name, picked.includes(k), x.n)).join("")}</div></div>
      <div><b class="small">Where</b> <span class="small muted">${d.id === "religion" ? "Worldwide, near you, or both." : "National, international, your local teams, or any mix."}</span>
        <div class="chips" style="margin-top:6px">${d.scopes.map(k => chip("scope", k, sc(k)[0], c.scope.includes(k), 0, sc(k)[1])).join("")}</div>
        ${c.scope.includes("local") && !d.where.length ? `<p class="help">Near me needs your city or state. <a href="#" class="opset">Add them in Settings</a>.</p>` : c.scope.includes("local") ? `<p class="help">Near me searches for ${esc(d.where.join(" or "))}.</p>` : ""}</div>
      <label class="small muted" style="display:flex;gap:6px;align-items:center">Your own words, comma separated
        <input type="text" id="iwords" value="${esc(c.words || "")}" placeholder="${d.id === "religion" ? "Pope Leo, Southern Baptist Convention" : "Your teams, your school"}" style="flex:1;min-width:160px"></label>
      ${d.id === "sports" ? `<p class="help" style="margin:4px 0 0">Your words also count as sports under Priorities, so a team you follow is ranked with Sports wherever it plays.</p>` : ""}
    </div>`;
  h += `<h2>In the news <span class="muted">${d.events.length} events</span></h2>` + (d.events.length
    ? `<div class="grid">${d.events.map(e => card(e).replace(/<\/article>\s*$/, `<div class="small" style="margin-top:6px">${e.picks.map(t => `<span class="badge">${esc(t)}</span>`).join(" ")}</div></article>`)).join("")}</div>`
    : `<div class="empty">${picked.length ? "Nothing yet. The outlets join the next core crawl and the searches run with your pages, or press Search now." : "Pick something above."}</div>`);
  if (d.sources.length) {
    const st = { ok: "Working", quiet: "Quiet", covered: "Covered", failing: "Failing", none: "Not read yet", off: "Off" };
    h += `<h2>Outlets read for your picks <span class="muted">${d.sources.length}, always crawled whatever the region setting</span></h2>
      <div class="list">${d.sources.map(s => `<div class="li row"><span class="lt"><b>${esc(s.name)}</b> <span class="small muted">${esc(s.domain)} · ${esc(s.country)}</span><br><span class="small">${s.picks.map(t => `<span class="badge">${esc(t)}</span>`).join(" ")}</span>
          ${s.why && s.state === "failing" ? `<div class="small err">${esc(s.why)}</div>` : ""}</span><span class="spacer"></span>
        <span class="small st-${s.state}">${st[s.state] || ""}${s.day ? ` · ${s.day} in 24h` : ""}</span>
        ${s.needs_chrome || s.chrome ? `<button type="button" class="small${s.chrome ? " on" : ""}" data-ichrome="${esc(s.name)}" aria-pressed="${!!s.chrome}">${s.chrome ? "Chrome on" : "Use Chrome"}</button>` : ""}</div>`).join("")}</div>`;
  }
  if (d.suggest.length) h += `<h2>Also covering this <span class="muted">outlets the searches keep finding that Piquet does not read yet</span></h2>
    <div class="list">${d.suggest.map(x => `<div class="li row"><span class="lt"><b>${esc(x.domain)}</b> <span class="small muted">${x.hits} reports in the last searches</span></span><span class="spacer"></span>
      <button type="button" class="small" data-iadd="${esc(x.domain)}">Read it</button></div>`).join("")}</div>
    <p class="help">Read it adds the site under Settings, Your sources, so it joins every core crawl.</p>`;
  $("#v-mod").innerHTML = modDash(h);
  $$("#v-mod .opset").forEach(a => a.onclick = e => { e.preventDefault(); openSettings("Location and AO"); });
  const save = async patch => {
    const nAdd = addedPicks(INT.cfg, patch);
    if (nAdd && !await askData("picks", { n: nAdd, label: INT.id === "religion" ? "Religion" : "Sports" }, null, "Follow")) return;
    try {
      const r = await post(`/api/interest?kind=${INT.id}`, { ...INT.cfg, ...patch });
      renderInterest(r);
      if (r.chrome) chromePrompt(r.chrome, () => loadModule(INT.id));
    } catch (e) { toast(e.message); } };
  $$("#v-mod [data-ig]").forEach(b => b.onclick = () => {
    const k = b.dataset.ik, cfg = INT.cfg;
    if (b.dataset.ig === "pick") save({ [key]: cfg[key].includes(k) ? cfg[key].filter(x => x !== k) : [...cfg[key], k] });
    else { const s2 = cfg.scope.includes(k) ? cfg.scope.filter(x => x !== k) : [...cfg.scope, k]; if (!s2.length) { toast("Keep at least one."); return; } save({ scope: s2 }); }
  });
  $("#iwords").onchange = e => save({ words: e.target.value.trim() });
  $$("#v-mod [data-ichrome]").forEach(b => b.onclick = async () => {
    const on = b.getAttribute("aria-pressed") !== "true";
    if (on && !await ipNotice("chrome")) return;
    try { const C = await post("/api/chrome", on ? { add_sites: [b.dataset.ichrome] } : { remove_sites: [b.dataset.ichrome] });
      if (on && !C.installed) chromePrompt({ sites: [b.dataset.ichrome], installed: false, install: C.install });
      else toast(`${on ? "Chrome on" : "Chrome off"} for ${b.dataset.ichrome}. Estimated use now ${gbTxt(C.total_gb)} GB a month.`);
      loadModule(INT.id); } catch (e) { toast(e.message); } });
  $$("#v-mod [data-iadd]").forEach(b => b.onclick = async () => {
    if (!await askData("source", { kind: "site" }, null, "Add")) return;
    b.disabled = true;
    try { const cur = (await api("/api/mysources")).sources;
      await post("/api/mysources", { sources: [...cur, { url: "https://" + b.dataset.iadd, name: b.dataset.iadd, label: INT.id === "religion" ? "Religious" : "Sports", feed: "" }] });
      toast(`${b.dataset.iadd} added to your sources. It is read on the next core crawl.`); b.textContent = "Added"; }
    catch (e) { b.disabled = false; toast(e.message); } });
}
function chg(a, b, unit = "") {
  const p = pct(a, b); if (p == null) return "";
  return `<span class="${p > 0 ? "up" : p < 0 ? "down" : "muted"}">${p > 0 ? "▲" : p < 0 ? "▼" : ""} ${Math.abs(p)}%</span>`;
}
function pricesHtml(p) {
  if (!p.at) return `<div class="empty">Prices have not been read yet. Press Refresh. It takes about a minute, since ammo prices load in Chrome.</div>`;
  let h = `<p class="small muted">Prices read ${ago(p.at)}. Fuel from AAA, food from the US Bureau of Labor Statistics (national monthly averages) and ammo from AmmoSeek listings.</p>`;
  const fuel = Object.entries(p.fuel || {});
  if (fuel.length) h += `<h2>Fuel</h2><div class="pricegrid">` + fuel.flatMap(([lab, f]) => f.grades.map((g, i) => {
    const cur = f.rows.current && f.rows.current[i], wk = f.rows["week ago"] && f.rows["week ago"][i], yr = f.rows["year ago"] && f.rows["year ago"][i];
    if (cur == null || (g !== "Regular" && g !== "Diesel")) return "";
    return `<div class="tile"><div class="tn">${esc(lab)} ${esc(g.toLowerCase())}</div><div class="tv">${money(cur)}</div><div class="tm">week ${chg(cur, wk)} · year ${chg(cur, yr)}</div></div>`;
  })).join("") + `</div>`;
  if ((p.ammo || []).length) h += `<h2>Ammo <span class="muted">cents per round across current listings</span></h2><div class="pricegrid">` + p.ammo.map(a => {
    const hist = Object.values((p.hist || {})["ammo:" + a.caliber] || {});
    return `<a class="tile" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:none"><div class="tn">${esc(a.caliber)}</div><div class="tv">${a.low}¢ <span class="small muted">low</span></div><div class="tm">median ${a.median}¢ of ${a.listings} listings${hist.length > 1 ? " " + chg(a.median, hist[hist.length - 2]) : ""}</div></a>`;
  }).join("") + `</div>`;
  if ((p.food || []).length) h += `<h2>Food <span class="muted">${esc(p.food[0].month)}</span></h2><div class="pricegrid">` + p.food.map(f =>
    `<div class="tile"><div class="tn">${esc(f.item)}</div><div class="tv">${money(f.price)}</div><div class="tm">month ${chg(f.price, f.prev)} · year ${chg(f.price, f.year_ago)}</div></div>`).join("") + `</div>`;
  if ((p.errors || []).length) h += `<p class="help">Not read this time: ${esc(p.errors.join(". "))}</p>`;
  return h;
}
let TRAFFIC = null;
function trafficHtml(t, host, state) {
  TRAFFIC = t;
  if (!state) return `<div class="empty">Pick your state in Settings to see its road closures.</div>`;
  if (!t.at) return `<div class="empty">${host ? `Not read yet. Press Refresh to pull ${esc(host)}.` : "No 511 system is known for this state."}</div>`;
  if (!Object.keys(t.groups || {}).length) return `<div class="empty">${esc(t.error || "Nothing came back.")} <a href="https://${esc(t.host)}" target="_blank" rel="noopener noreferrer">Open ${esc(t.host)} ↗</a></div>`;
  const G = t.groups, all = Object.values(G).flatMap(g => g.items);
  const big = all.filter(i => i.class !== "Local road");
  return `<p class="small muted">From <a href="https://${esc(t.host)}" target="_blank" rel="noopener noreferrer">${esc(t.host)}</a>, read ${ago(t.at)}.</p>
    <div class="kpis"><div class="kpi bad"><b>${all.filter(i => i.closed).length}</b><span>full closures</span></div>
      <div class="kpi"><b>${(G.traffic || {}).n || 0}</b><span>incidents and closures</span></div><div class="kpi"><b>${(G.construction || {}).n || 0}</b><span>road work and construction</span></div>
      <div class="kpi"><b>${(G.specialevents || {}).n || 0}</b><span>special events</span></div><div class="kpi"><b>${big.filter(i => i.class === "Interstate").length}</b><span>on interstates</span></div></div>
    <div class="toolbar"><input type="search" id="tfq" placeholder="Filter by road, county or words" aria-label="Filter road events">
      <div class="seg"><button data-tf="major" class="on">Interstates and highways</button><button data-tf="closed">Closures</button><button data-tf="all">All roads</button></div></div>
    <div id="tfl"></div>`;
}
function filterTraffic() {
  const t = TRAFFIC; if (!t || !t.groups || !$("#tfl")) return;
  const mode = ($("#v-mod [data-tf].on") || {}).dataset?.tf || "major", q = ($("#tfq").value || "").toLowerCase();
  $("#tfl").innerHTML = Object.entries(t.groups).map(([k, g]) => {
    const items = g.items.filter(i => (mode === "all" || (mode === "closed" ? i.closed : i.class !== "Local road"))
      && (!q || `${i.road} ${i.county} ${i.desc}`.toLowerCase().includes(q)));
    return `<h2>${esc(g.label)} <span class="muted">${items.length}</span></h2>` + (items.length ? `<div class="list">${items.slice(0, 150).map(i => `<div class="li">
      <div class="row"><b>${esc(i.road || "Unnamed road")}</b>${i.dir ? `<span class="small muted">${esc(i.dir)}</span>` : ""}<span class="badge">${esc(i.class)}</span>${i.closed ? '<span class="badge closed">Closed</span>' : ""}<span class="spacer"></span><span class="small muted">${esc(i.county)}</span></div>
      <div class="small">${esc(i.desc)}</div>
      <div class="lm">${esc(i.type)}${i.start ? " · since " + dtg(i.start) : ""}${i.end ? " · until " + dtg(i.end) : ""}${i.updated ? " · updated " + ago(i.updated) : ""} · <a href="${esc(i.url)}" target="_blank" rel="noopener noreferrer">map ↗</a></div>
      ${i.detour ? `<div class="lm">Detour: ${esc(i.detour)}</div>` : ""}</div>`).join("")}</div>` : `<p class="small muted">None match.</p>`);
  }).join("");
}
/* ================= sources ================= */
let SROWS = [], sortK = "state", sortDir = 1;
const SORDER = { failing: 0, covered: 1, quiet: 2, ok: 3, none: 4, off: 5 };
async function loadSources() { SROWS = (await api("/api/status?rows=1")).rows || []; renderSources(); loadInventory(); srcMine(); srcTab(SRCTAB); }
// The tables as tabs, each a sheet that scrolls inside the card with its head kept in view: Sources, Your sources,
// Outside services and (the host and Owners) the search advisor's changes to approve or veto.
let SRCTAB = (() => { try { return localStorage.getItem("piquet.srctab") || "list"; } catch (_) { return "list"; } })();
function srcTab(t) {
  const adv = $('#srctabs [data-srctab="adv"]'); if (adv) adv.hidden = !(typeof ACC !== "undefined" && ACC && ACC.owner);
  if (!["list", "mine", "out", "adv"].includes(t) || (t === "adv" && adv.hidden)) t = "list";
  SRCTAB = t; try { localStorage.setItem("piquet.srctab", t); } catch (_) {}
  $$("#srctabs [data-srctab]").forEach(b => { b.classList.toggle("cur", b.dataset.srctab === t); b.setAttribute("aria-selected", b.dataset.srctab === t); });
  $$("#v-sources [data-srcpane]").forEach(p => { p.hidden = p.dataset.srcpane !== t; });
}
$("#srctabs").addEventListener("click", e => { const b = e.target.closest("[data-srctab]"); if (b) srcTab(b.dataset.srctab); });
// Your sources: what you added, how each is doing, and Remove.
let SMINE = null;
async function srcMine() {
  try { SMINE = await api("/api/mysources"); } catch (_) { return; }
  const L = SMINE.sources || [], st = { ok: "Working", quiet: "Quiet", covered: "Covered", failing: "Failing", none: "Not run", off: "Off" };
  $("#srcn-mine").textContent = n(L.length);
  tabGlance($('#v-sources [data-srcpane="mine"]'), [{ v: n(L.length), l: "added" }, { v: n(L.filter(m => m.state === "ok").length), l: "working", cls: "good" },
    { v: n(L.filter(m => m.state === "failing").length), l: "failing", cls: L.some(m => m.state === "failing") ? "bad" : "" }, { v: n(L.reduce((a, m) => a + (+m.day || 0), 0)), l: "items, 24 h" }], { key: "srcmine" });
  $("#smine").innerHTML = L.map((m, i) => `<tr class="${esc(m.state || "")}"><td><b>${m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener noreferrer">${esc(m.name || m.url)}</a>` : esc(m.name)}</b> <span class="muted small">${esc((m.url || "").replace(/^https?:\/\/(www\.)?/, ""))}</span></td>
    <td class="small">${esc(m.label || "")}${m.feed ? " · feed" : ""}</td><td class="st-${esc(m.state || "none")}">${esc(st[m.state] || "Not run")}${m.why ? ` <span class="small muted">${esc(m.why)}</span>` : ""}</td>
    <td class="num">${m.day || ""}</td><td class="small muted">${m.at ? ago(m.at) : "never"}</td>
    <td class="sacts"><button type="button" class="small danger" data-smrm="${i}">Remove</button></td></tr>`).join("") || `<tr><td colspan="6" class="small muted">None added. Add a source at the top of the page.</td></tr>`;
}
$("#smine").addEventListener("click", async e => {
  const b = e.target.closest("[data-smrm]"); if (!b || !SMINE) return;
  const m = SMINE.sources[+b.dataset.smrm]; if (!m || !await confirmDo(`Remove ${m.name || m.url}?`, "<p>Piquet stops reading it. What it already brought in stays.</p>", "Remove")) return;
  const rest = SMINE.sources.filter((_, i) => i !== +b.dataset.smrm).map(({ url, name, label, feed }) => ({ url, name, label, feed }));
  try { await post("/api/mysources", { sources: rest }); toast("Removed"); srcMine(); } catch (err) { toast(err.message); }
});
// every outside service, from the network log's week: how it is read, keys and imports, when, its terms
// verdict, what happened last and how much it moved. A site no service covers is listed as not in the inventory yet.
async function loadInventory() {
  let I; try { I = await api("/api/inventory"); } catch (_) { return; }
  const kb = b => b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : b ? Math.max(1, Math.round(b / 1e3)) + " KB" : "";
  const used = I.rows.filter(r => r.n).length;
  $("#srcn-out").textContent = n(I.rows.length);
  $("#sinvsum").innerHTML = "";
  tabGlance($('#v-sources [data-srcpane="out"]'), [{ v: n(I.rows.length), l: "services" }, { v: n(used), l: `used, last ${I.days} days` },
    { v: n(I.rows.filter(r => r.last && !r.last.ok).length), l: "failed last time", cls: I.rows.some(r => r.last && !r.last.ok) ? "bad" : "good" },
    { v: n(I.unlisted || 0), l: "not in the inventory yet", cls: I.unlisted ? "bad" : "" }], { key: "srcout" });
  $("#sinv").innerHTML = I.rows.map(r => { const L = r.last;
    const last = !L ? `<span class="muted">not in the last ${I.days} days</span>` : `${L.ok ? "Worked" : `<span class="err">Failed${L.status ? " " + esc(String(L.status)) : ""}</span>`} ${ago(L.t)}${!L.ok && L.err ? `<div class="small muted">${esc(L.err)}</div>` : ""}`;
    return `<tr class="${r.listed ? "" : "failing"}"><td><b>${esc(r.name)}</b>${r.seen.length ? `<div class="small muted">${r.seen.slice(0, 4).map(esc).join(", ")}${r.seen.length > 4 ? " …" : ""}</div>` : ""}</td>
      <td class="small">${esc(r.method)}${r.keys.map(k => `<div>${k.set ? "Key set" : "<span class=\"muted\">No key</span>"}: ${esc(k.label)}</div>`).join("")}${r.imports ? `<div class="muted">Imports: ${esc(r.imports)}</div>` : ""}</td>
      <td class="small">${esc(r.schedule)}</td><td class="small">${esc(r.terms)}</td><td class="small">${last}</td>
      <td class="num">${r.n ? n(r.n) + (r.fails ? `<div class="small err">${n(r.fails)} failed</div>` : "") : ""}</td><td class="num">${kb(r.down + r.up)}</td></tr>`; }).join("");
}
function renderSources() {
  const q = $("#sq").value.toLowerCase(), tf = $("#stier").value;
  const c = s => SROWS.filter(r => r.state === s).length;
  $("#skpi").innerHTML = `<div class="kpi"><b>${SROWS.length}</b><span>sources known</span></div><div class="kpi good"><b>${c("ok")}</b><span>new items last run</span></div>
    <div class="kpi"><b>${c("quiet")}</b><span>reachable, nothing new</span></div><div class="kpi cov"><b>${c("covered")}</b><span>walled, covered by Chrome or GDELT</span></div>
    <div class="kpi bad"><b>${c("failing")}</b><span>failing</span></div>${c("off") ? `<div class="kpi"><b>${c("off")}</b><span>outside your regions, not crawled</span></div>` : ""}`;
  $("#shealth").innerHTML = srcHealth(SROWS);
  $("#srcn-list").textContent = n(SROWS.length);
  srcAdvisor();
  const cf = $("#schrome").value;
  let f = SROWS.filter(r => (!q || `${r.name} ${r.country} ${r.owner} ${r.why} ${r.url} ${r.lean}`.toLowerCase().includes(q)) && (!tf || String(r.tier) === tf)
    && (!cf || (cf === "on" ? r.chrome : r.needs_chrome)) && (!SCAUSE || srcCause(r)[0] === SCAUSE));
  f.sort((a, b) => { let x = sortK === "state" ? SORDER[a.state] : a[sortK] ?? "", y = sortK === "state" ? SORDER[b.state] : b[sortK] ?? ""; return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
  sortMark($("#v-sources table"), sortK, sortDir);
  filterSummary($("#sfsum"), f.length, SROWS.length, [
    q && { label: `Search: “${$("#sq").value.trim()}”`, clear: () => { $("#sq").value = ""; } },
    tf && { label: `Tier: ${$("#stier").selectedOptions[0].text}`, clear: () => { $("#stier").value = ""; } },
    cf && { label: $("#schrome").selectedOptions[0].text, clear: () => { $("#schrome").value = ""; } },
    SCAUSE && { label: `Cause: ${SCAUSE}`, clear: () => { SCAUSE = ""; } }], () => { SLIM = 100; renderSources(); }, "sources");
  const more = f.length - SLIM;
  const ST_ = { ok: "Working", quiet: "Quiet", covered: "Covered", failing: "Failing", none: "Not run", off: "Off" };
  $("#stb").innerHTML = f.slice(0, SLIM).map(r => `<tr class="${r.state}">
    <td><b>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.name)}</a>` : esc(r.name)}</b> <span class="small muted">${r.owner ? (r.owner_cite ? `<a href="${esc(r.owner_cite)}" target="_blank" rel="noopener noreferrer">${esc(r.owner)}</a>` : `${esc(r.owner)}${r.owner !== "unlisted" ? " (uncited)" : ""}`) : ""}${r.owner && r.listed ? " · " : ""}${esc(r.listed || "")}</span></td>
    <td class="st-${r.state}">${ST_[r.state]}${r.state === "failing" && r.last_error ? ` <span class="err small">${esc(r.last_error)}</span>` : r.why ? ` <span class="small muted">${esc(r.why)}</span>` : ""}</td>
    <td class="small">${esc(r.lean || "")}</td><td>${TIER[r.tier] || ""}</td><td>${esc(r.country || "")}</td>
    <td class="num">${r.day || ""}</td><td class="num">${r.week || ""}</td><td class="num">${r.rate == null ? "" : r.rate + "%"}</td><td class="small muted">${r.at ? ago(r.at) : "never"}${r.at && r.ok_at && r.ok_at < r.at - 3600 ? `, reached ${ago(r.ok_at)}` : ""}</td>
    <td class="sacts">${r.needs_chrome || r.chrome ? `<button type="button" class="small${r.chrome ? " on" : ""}" data-chrome="${esc(r.name)}" aria-pressed="${!!r.chrome}">${r.chrome ? "Chrome on" : "Use Chrome"}</button>` : ""}${r.tier === 1 || r.tier === 2 ? `<button type="button" class="small${r.off ? "" : " danger"}" data-soff="${esc(r.name)}" data-on="${r.off ? "" : "1"}">${r.off ? "Turn on" : "Turn off"}</button>` : ""}</td></tr>`).join("")
    + (more > 0 ? `<tr><td colspan="10"><button class="more" id="smore" style="width:100%">Show ${Math.min(100, more)} more (${n(more)} left)</button></td></tr>` : "");
}
// Sources show 30 rows at a time; searching or filtering covers all of them.
let SLIM = 100, SCAUSE = "";
// why a source gives nothing, in a few kinds a reader can act on: [cause, what to do].
function srcCause(r) {
  if (r.state !== "failing") return ["", ""];
  const w = r.why || "", e = r.last_error || "";
  if (/bot check/i.test(w + e)) return ["Bot check page", "Use Chrome for it; if Chrome is refused too, leave it to GDELT."];
  if (/Chrome is off/i.test(w)) return ["Walled, Chrome off", "Use Chrome for it (its button in the row)."];
  if (/^Walled\. (?!No way|Chrome is off)/.test(w)) return ["Walled, Chrome refused too", "Open it in a browser; it may refuse automated reading. Turn it off if so."];
  if (/No way in/i.test(w)) return ["Walled, no way in yet", "Look for its feed: Add a source, paste its address, Test it."];
  return ["Errors reading it", "See the error in its row; Turn off if it keeps failing."];
}
// the health of every source in plain words, failures grouped by cause with what to do about each.
// The search advisor: what it holds now and what waits for a decision, for the host and Owners; Veto reverses.
async function srcAdvisor() {
  const box = $("#sadv"); if (!box || !(typeof ACC !== "undefined" && ACC && ACC.owner)) return;
  let a; try { a = await api("/api/advisor"); } catch (_) { return; }
  const holds = a.holds || [], open = [...(a.review || []).map(p => ({ ...p, auto: true })), ...(a.open || [])];
  const cn = $("#srcn-adv"); if (cn) cn.textContent = open.length ? n(open.length) : "";
  if (!holds.length && !open.length && !a.bing && !(a.quiet_hours || []).length) { box.innerHTML = `<p class="small muted">Nothing for the search advisor to change.</p>`; return; }
  box.innerHTML = `
    ${open.length ? `<ul class="small">${open.map(p => `<li><b>${esc(p.title)}</b>: ${esc(p.action.toLowerCase())}${p.auto ? " (applied for you)" : ""}. <span class="muted">${esc(p.evidence)}</span>
      ${(p.auto ? [["keep", "Keep"], ["veto", "Veto"]] : [["approve", "Approve"], ["not_now", "Not now"], ["never", "Never"]]).map(([k, t]) => `<button type="button" class="small${k === "veto" || k === "never" ? " danger" : ""}" data-sadv="${esc(p.id)}" data-c="${k}">${t}</button>`).join("")}</li>`).join("")}</ul>` : ""}
    ${holds.length ? `<p class="small muted" style="margin:6px 0 2px">In place</p><ul class="small">${holds.map(h => `<li>${esc(h.host)}: ${esc(h.why || h.mode)} <button type="button" class="small danger" data-sadv="${esc(h.pid)}" data-c="veto">Veto</button></li>`).join("")}</ul>` : ""}
    ${a.bing ? `<p class="small">Bing: ${n(a.bing.fan)} searches, ${a.bing.gap} s apart <button type="button" class="small danger" data-sadv="${esc(a.bing.pid)}" data-c="veto">Veto</button></p>` : ""}
    ${(a.quiet_hours || []).length ? `<p class="small">No heavy pulls at ${a.quiet_hours.map(h => String(h).padStart(2, "0") + ":00").join(", ")}</p>` : ""}`;
  box.querySelectorAll("[data-sadv]").forEach(b => b.onclick = async () => {
    if (b.dataset.c === "veto" && !await confirmDo("Veto this change?", "<p>It is reversed now; the advisor asks again only if the evidence grows threefold.</p>", "Veto")) return;
    try { await post("/api/advisor/decide", { items: [{ id: b.dataset.sadv, choice: b.dataset.c }] }); toast("Done"); srcAdvisor(); } catch (e) { toast(e.message); } });
}
function srcHealth(rows) {
  const on = rows.filter(r => r.state !== "off"), day = 2 * 86400, now = Date.now() / 1000;
  const healthy = on.filter(r => ["ok", "quiet", "covered"].includes(r.state)).length;
  const fail = on.filter(r => r.state === "failing"), causes = {};
  fail.forEach(r => { const [c, act] = srcCause(r); (causes[c] ||= { n: 0, act }).n++; });
  const blocked = fail.filter(r => srcCause(r)[0] !== "Errors reading it").length;
  const stale = on.filter(r => r.at && now - r.at > day).length, untested = on.filter(r => r.state === "none").length;
  const bits = [`${n(healthy)} healthy`, fail.length - blocked ? `${n(fail.length - blocked)} failing` : "", blocked ? `${n(blocked)} blocked` : "",
    stale ? `${n(stale)} not tried in 2 days` : "", untested ? `${n(untested)} not tried yet` : ""].filter(Boolean);
  return `<p class="small"><b>Of ${n(on.length)} sources read:</b> ${bits.join(" · ")}.</p>`
    + (fail.length ? `<details class="small"><summary>Failures by cause</summary><ul class="scauses">${Object.entries(causes).sort((a, b) => b[1].n - a[1].n).map(([c, x]) =>
      `<li><button type="button" class="ghost small" data-scause="${esc(c)}" aria-pressed="${SCAUSE === c}">${esc(c)} <b>${n(x.n)}</b></button> ${esc(x.act)}</li>`).join("")}</ul></details>` : "");
}
$("#shealth").addEventListener("click", e => { const b = e.target.closest("[data-scause]"); if (!b) return; SCAUSE = SCAUSE === b.dataset.scause ? "" : b.dataset.scause; SLIM = 100; srcTab("list"); renderSources(); });
$("#stb").addEventListener("click", async e => {
  if (e.target.id === "smore") { SLIM += 100; renderSources(); return; }
  const o = e.target.closest("[data-soff]");
  if (o) { o.disabled = true; try { await post("/api/sources/off", { name: o.dataset.soff, off: !!o.dataset.on }); await loadSources(); } catch (err) { o.disabled = false; toast(err.message); } return; }
  const b = e.target.closest("[data-chrome]"); if (!b) return;
  const name = b.dataset.chrome, row = SROWS.find(r => r.name === name), on = !row.chrome;
  if (on && !await ipNotice("chrome")) return;
  b.disabled = true;
  try {
    const C = await post("/api/chrome", on ? { add_sites: [name] } : { remove_sites: [name] });
    row.chrome = on; renderSources();
    if (on && !C.installed) chromePrompt({ sites: [name], installed: false, install: C.install, theme: "", label: "" });
    else toast(`${on ? "Chrome on for" : "Chrome off for"} ${name}. Estimated use now ${gbTxt(C.total_gb)} GB a month.`);
  } catch (err) { b.disabled = false; toast(err.message); }
});
["#sq", "#stier", "#schrome"].forEach(s => $(s).addEventListener("input", () => { SLIM = 30; renderSources(); }));
$("#sexport").onclick = () => { const a = document.createElement("a"); a.href = "/api/sources.txt"; a.download = "sources.txt"; document.body.append(a); a.click(); a.remove(); };
$("#simport").onclick = () => $("#simportf").click();
$("#simportf").onchange = async e => { const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try { const r = await post("/api/sources/import", { text: await f.text() }); toast(`${r.added} added · ${r.off} turned off · ${r.on} turned on`); await loadSources(); } catch (err) { toast(err.message); } };
// Add a source: any kind Piquet reads, each to its own place. Testing first is up to the reader.
const SA = { test: null };
const saKind = async () => { const k = $("#sakind").value; if (k !== "auto") return { kind: k };
  if (/arcgis\.com|\/(FeatureServer|MapServer)\b/i.test($("#saurl").value)) return { kind: "map" }; return api(`/api/sources/kind?url=${encodeURIComponent($("#saurl").value.trim())}`); };
function saFields() { const k = $("#sakind").value; $("#safeedl").hidden = k === "social" || k === "show"; $("#salabl").hidden = k === "social" || k === "show"; }
$("#sadd").onclick = async () => { ["#saurl", "#saname", "#safeed"].forEach(x => $(x).value = ""); $("#sakind").value = "auto"; $("#sares").innerHTML = ""; $("#samsg").textContent = ""; SA.test = null;
  try { const m = await api("/api/mysources"); $("#salab").innerHTML = m.labels.map(l => `<option${l === "Other" ? " selected" : ""}>${esc(l)}</option>`).join(""); } catch (_) {}
  saFields(); $("#srcadddlg").showModal(); };
$("#sax").onclick = () => $("#srcadddlg").close();
$("#sakind").onchange = saFields;
$("#saurl").oninput = () => { SA.test = null; };
async function saSend(test) { const url = $("#saurl").value.trim(), name = $("#saname").value.trim(), feed = $("#safeed").value.trim(); if (!url) return null;
  const k = await saKind(); if (k.error) throw new Error(k.error);
  if (k.kind === "map") { $("#srcadddlg").close(); mlOpen(url); return { kind: "map", r: { ok: true } }; }
  if (k.kind === "social") return { kind: "social", r: await api(`/api/social/add?url=${encodeURIComponent(url)}&name=${encodeURIComponent(name)}&alert=0${test ? "&test=1" : ""}`, { method: "POST" }) };
  if (k.kind === "show") return { kind: "show", r: await api(`/api/shows/add?url=${encodeURIComponent(url)}&name=${encodeURIComponent(name)}&only=&info=0&times=${test ? "&test=1" : ""}`, { method: "POST" }) };
  if (test) return { kind: "site", r: await api(`/api/mysources/test?url=${encodeURIComponent(url)}${feed ? "&feed=" + encodeURIComponent(feed) : ""}`, { method: "POST" }) };
  const cur = (await api("/api/mysources")).sources.map(({ url, name, label, feed }) => ({ url, name, label, feed }));
  cur.push({ url, name: name || (SA.test && SA.test.domain) || "", label: $("#salab").value || "Other", feed: feed || ((SA.test && SA.test.feeds) || [])[0] || "" });
  await post("/api/mysources", { sources: cur }); return { kind: "site", r: { ok: true } }; }
$("#satest").onclick = async () => { if (!$("#saurl").value.trim()) return;
  if (!await askData("source", { kind: "site" }, null, "Read it")) return;
  $("#samsg").textContent = "Reading it"; $("#sares").innerHTML = "";
  try { const { kind, r } = await saSend(true); if (kind === "map") return; SA.test = r; const heads = r.headlines || r.posts || r.items || r.episodes || [];
    $("#samsg").textContent = r.ok === false ? "" : { social: "Account found.", show: "Show found.", site: r.how === "feed" ? "Found its feed." : "No feed, its pages work." }[kind];
    $("#sares").innerHTML = (heads.length ? `<ul class="small">${heads.slice(0, 8).map(h => `<li>${esc(h.title || h.text || h.url || "")}${h.ts ? ` <span class="muted">${ago(h.ts)}</span>` : ""}</li>`).join("")}</ul>` : "")
      + (r.warn ? `<p class="small">${esc(r.warn)}</p>` : "") + (r.ok === false && r.error ? `<p class="small err">${esc(r.error)}</p>` : ""); }
  catch (err) { $("#samsg").textContent = err.message; } };
$("#sago").onclick = async () => { if (!$("#saurl").value.trim()) return; if (!SA.test && !await askData("source", { kind: "site" }, null, "Add")) return; $("#samsg").textContent = "Adding";
  try { const { kind } = await saSend(false); if (kind === "map") return; $("#srcadddlg").close(); toast(kind === "social" ? "Following it on the Social page" : kind === "show" ? "Added to Shows" : "Added"); await loadSources(); }
  catch (err) { $("#samsg").textContent = err.message; } };
$$("th[data-k]").forEach(th => th.addEventListener("click", () => {
  sortDir = sortK === th.dataset.k ? -sortDir : (["name", "country", "state"].includes(th.dataset.k) ? 1 : -1); sortK = th.dataset.k; renderSources(); }));
// Map layers: ArcGIS layers drawn on the CIP map, each in its own colour and read on its own schedule.
// S2 Underground's public catalog is offered first; any ArcGIS address works too.
const ML = { s2: null, have: [], pick: [] };
const ML_EVERY = [[6, "Every 6 hours"], [12, "Every 12 hours"], [24, "Once a day"], [48, "Every 2 days"], [168, "Once a week"], [0, "Only by hand"]];
async function mlOpen(addr) {
  $("#mlmsg").textContent = ""; $("#mlpick").innerHTML = ""; ML.pick = [];
  if (!$("#mldlg").open) $("#mldlg").showModal();
  await mlHave(); mlTab(addr ? "url" : "s2");
  if (addr) { $("#mladdr").value = addr; mlFind(); }
}
async function mlHave() {
  const { layers } = await api("/api/maplayers"); ML.have = layers;
  $("#mlhave").innerHTML = layers.length ? `<div class="tbl"><table class="mltbl"><tbody>${layers.map(L => `<tr data-ml="${esc(L.id)}">
    <td><input type="color" value="${esc(L.color)}" data-mlc aria-label="Colour"></td>
    <td><label class="chk"><input type="checkbox" data-mlon${L.on ? " checked" : ""}> <b>${esc(L.title)}</b></label><div class="small muted">${esc([L.group, L.count ? plural(L.count, "record") : L.at ? "nothing read" : "not read yet", L.at ? "read " + ago(L.at) : ""].filter(Boolean).join(" · "))}</div>${L.error ? `<div class="small err">${esc(L.error)}</div>` : ""}</td>
    <td><select data-mlev aria-label="How often">${ML_EVERY.map(([h, t]) => `<option value="${h}"${h === L.every_h ? " selected" : ""}>${t}</option>`).join("")}</select></td>
    <td class="num"><button type="button" data-mlread>Read now</button><button type="button" class="ghost" data-mlrm aria-label="Remove">✕</button></td></tr>`).join("")}</tbody></table></div>`
    : `<p class="small muted">None yet.</p>`;
}
function mlTab(t) { $$("#mltabs button").forEach(b => b.classList.toggle("cur", b.dataset.mlt === t)); $("#mls2").hidden = t !== "s2"; $("#mlurl").hidden = t !== "url"; $("#mlkml").hidden = t !== "kml"; if (t === "s2") mlS2(); }
// A KML or KMZ (ATAK's overlays, S2's GhostMaps): picked from this device, or from an address (its size asked first).
// Each top folder becomes a layer of its own, in the file's colours.
async function mlKml(file, url) {
  $("#mlmsg").textContent = "Reading it";
  try {
    let r;
    if (file) { const res = await fetch(`/api/maplayers/kml?name=${encodeURIComponent(file.name)}`, { method: "POST", headers: { "X-Piquet": "1", "Content-Type": "application/octet-stream" }, body: file, credentials: "same-origin" });
      r = await res.json(); if (!res.ok) throw new Error(r.error || "Could not read that file"); }
    else { if (!await askData("kml", { url }, null, "Add")) { $("#mlmsg").textContent = ""; return; } r = await post("/api/maplayers/kml", { url }); }
    $("#mlmsg").textContent = `${plural(r.added, "layer")} added, one for each folder. They show on the maps now.`; await mlHave();
  } catch (err) { $("#mlmsg").textContent = err.message; }
}
$("#mlpickf").onclick = () => $("#mlfile").click();
$("#mlfile").onchange = e => { const f = e.target.files[0]; if (f) mlKml(f); e.target.value = ""; };
$("#mlkgo").onclick = () => { const u = $("#mlkaddr").value.trim(); if (u) mlKml(null, u); };
$("#mlkaddr").onkeydown = e => { if (e.key === "Enter") $("#mlkgo").click(); };
async function mlS2() {
  if (!ML.s2) { $("#mls2").innerHTML = `<p class="small muted">Reading S2's catalog</p>`;
    try { ML.s2 = (await api("/api/maplayers/s2")).items; } catch (err) { $("#mls2").innerHTML = `<p class="small err">${esc(err.message)}</p>`; return; } }
  $("#mls2").innerHTML = `<div class="mls2">${ML.s2.map(x => `<button type="button" class="mlitem" data-mlitem="${esc(x.id)}"><b>${esc(x.title)}</b><small>${x.type === "Web Map" ? "Map with several layers" : "Layer"} · updated ${ago(x.modified)}</small>${x.snippet ? `<small class="muted">${esc(x.snippet)}</small>` : ""}</button>`).join("")}</div>`;
}
async function mlFind(addr) {
  addr = addr || $("#mladdr").value.trim(); if (!addr) return;
  $("#mlmsg").textContent = "Finding its layers"; $("#mlpick").innerHTML = "";
  try { const r = await api(`/api/maplayers/resolve?url=${encodeURIComponent(addr)}`); const have = new Set(r.have);
    ML.pick = r.layers.filter(L => !have.has(L.url)); $("#mlmsg").textContent = "";
    $("#mlpick").innerHTML = r.layers.length ? `<h3>Pick layers</h3><div class="checks mlchecks">${r.layers.map(L => have.has(L.url) ? `<label class="chk muted"><input type="checkbox" disabled checked> ${esc(L.title)} <span class="small">added</span></label>`
      : `<label class="chk"><input type="checkbox" data-mlp="${ML.pick.indexOf(L)}"${r.layers.length === 1 ? " checked" : ""}> ${esc(L.title)}${L.group ? ` <span class="small muted">${esc(L.group)}</span>` : ""}</label>`).join("")}</div>
      <div class="row"><button type="button" class="primary" id="mladd"${ML.pick.length ? "" : " disabled"}>Add</button></div>` : `<p class="small muted">No layers Piquet can draw.</p>`;
    $("#mlpick").scrollIntoView({ block: "nearest" }); }
  catch (err) { $("#mlmsg").textContent = err.message; }
}
$("#mlopen").onclick = () => mlOpen();
$("#mlx").onclick = () => $("#mldlg").close();
$("#mlfind").onclick = () => mlFind();
$("#mladdr").onkeydown = e => { if (e.key === "Enter") mlFind(); };
$("#mltabs").onclick = e => { const b = e.target.closest("[data-mlt]"); if (b) mlTab(b.dataset.mlt); };
$("#mls2").onclick = e => { const b = e.target.closest("[data-mlitem]"); if (b) mlFind(b.dataset.mlitem); };
$("#mlpick").onclick = async e => {
  if (!e.target.closest("#mladd")) return;
  const layers = $$("#mlpick [data-mlp]:checked").map(c => ML.pick[+c.dataset.mlp]); if (!layers.length) return;
  if (!await askData("maplayer", {}, { layers }, "Add")) return;
  $("#mlmsg").textContent = "Adding";
  try { const r = await post("/api/maplayers/add", { layers }); $("#mlmsg").textContent = `${plural(r.added, "layer")} added, reading now. They show on the CIP map once read.`; $("#mlpick").innerHTML = ""; await mlHave(); setTimeout(mlHave, 8000); }
  catch (err) { $("#mlmsg").textContent = err.message; }
};
$("#mlhave").onchange = async e => {
  const tr = e.target.closest("[data-ml]"); if (!tr) return; const ch = { id: tr.dataset.ml };
  if (e.target.matches("[data-mlc]")) ch.color = e.target.value; else if (e.target.matches("[data-mlon]")) ch.on = e.target.checked; else if (e.target.matches("[data-mlev]")) ch.every_h = +e.target.value; else return;
  try { await post("/api/maplayers/edit", ch); } catch (err) { toast(err.message); }
};
$("#mlhave").onclick = async e => {
  const tr = e.target.closest("[data-ml]"); if (!tr) return; const id = tr.dataset.ml;
  if (e.target.closest("[data-mlrm]")) { try { await post("/api/maplayers/edit", { id, remove: true }); await mlHave(); } catch (err) { toast(err.message); } return; }
  if (e.target.closest("[data-mlread]")) { if (!await askData("maplayer", { id }, null, "Read it")) return;
    try { await post("/api/maplayers/pull", { id }); toast("Reading it"); setTimeout(mlHave, 6000); } catch (err) { toast(err.message); } }
};
