/* ================= console: System and Settings as one place, made of windows =================
   One fixed window with an area row across its top (Dashboard, Monitoring, Configuration, Preferences). Each area
   is a grid of window cards; a card opens as a window inside the console, its sections as tabs. The menu has one
   entry for it, Settings; #system and #settings both open it, on the Dashboard when the device has System. #system=<window> or #settings=<window>
   opens a window, and #system=<window>/<tab> a tab in it.
   The sections themselves are drawn as before, by loadSystem (into #sysstage) and renderSettings (into #setbody),
   both inside a hidden stage; a window borrows its sections from the stage and gives them back when it closes,
   so every id, handler, live refresh and Save keeps working. */
const CONS_AREAS = [["dash", "Dashboard"], ["mon", "Monitoring"], ["cfg", "Configuration"], ["pref", "Preferences"], ["pages", "Pages"]];
// Page settings: for each page that has settings of its own, the settings that shape it (each opens the real one;
// nothing is copied) and the pulls that fill it. The page's gear opens its window.
const CONS_PAGES = [
  { view: "overview", title: "HUB", set: [["content", "Priorities"], ["content", "Words"], ["content", "Scoring"], ["content", "Regions"], ["content", "Location and AO"], ["alerts", ""]],
    pulls: ["wire", "gdelt", "tier1", "topics", "ao"] },
  { view: "cip", title: "HUB dashboard", set: [["look", "Display"], ["look", "Map plugins"]], pulls: ["cip", "maplayers", "tfr"] },
  { view: "war", title: "War Room", set: [["content", "Regions"], ["content", "Words"], ["crawling", "GDELT pacing"], ["alerts", ""]], pulls: ["trackers", "outages", "baseline", "official"] },
  { view: "commands", title: "Commands", set: [["content", "Regions"]], pulls: ["commands"] },
  { view: "traces", title: "Traces and profiles", set: [["crawling", "GDELT pacing"], ["datause", ""]], pulls: ["traces", "profiles"] },
  { view: "sources", title: "Sources", set: [["content", "Your sources"], ["crawling", "How Piquet reads sites"], ["crawling", "Chrome"], ["crawling", "Free keys"]],
    pulls: ["tier1", "tier2", "promote", "walled", "feeds"] },
  { view: "wire", title: "The Wire", set: [["datause", ""]], pulls: ["wire"] },
  { view: "social", title: "Social", set: [["datause", ""]], pulls: ["social"] },
  { view: "shows", title: "Shows", set: [["datause", ""]], pulls: ["shows"] },
  { view: "dossiers", title: "Dossiers", set: [["alerts", ""]], pulls: ["focus"] },
  { view: "maps", title: "Maps", set: [["look", "Display"], ["look", "Map plugins"]], pulls: ["maplayers"] },
  { view: "mod", title: "Opt-in pages", set: [["content", "Pages"], ["alerts", ""]], pulls: ["modules"] },
];
// Each window: its area, its name, and its tabs as [where the section is in the stage, the tab's name, whose it is].
const CONS_WINS = [
  { id: "control", area: "mon", title: "Control center", parts: [["#sp-kpis", "Status", "system"], ["#sp-ctl", "Now and next", "system"], ["#sp-controls", "Controls", "system"]] },
  { id: "bandwidth", area: "mon", title: "Bandwidth", parts: [["#sp-bw", "Bandwidth", "system"], ["#sp-hist", "History", "system"]] },
  { id: "network", area: "mon", title: "Network", parts: [["#sp-manners", "Manners", "system"], ["#netbox", "Requests", "settings"]] },
  { id: "rates", area: "mon", title: "Rate limits", parts: [["#sp-rate", "Rate limits", "system"]] },
  { id: "pulls", area: "mon", title: "Pulls", parts: [["#sp-pulls", "Pulls", "system"]] },
  { id: "machine", area: "mon", title: "Machine", parts: [["#sp-mach", "Machine", "system"], ["#sp-setup", "Setup check", "system"]] },
  { id: "datause", area: "cfg", title: "Data use and caps", parts: [['fieldset[data-tab="Data use"]', "Mode and data use", "settings"]] },
  { id: "pacing", area: "cfg", title: "Network pacing", parts: [["#pacebox", "Pacing", "settings"], ["#sp-manners", "Now", "system"]] },
  { id: "crawling", area: "cfg", title: "Crawling", parts: [["#crawlbox", "How Piquet reads sites", "settings"], ["#dohbox", "Encrypted DNS", "settings"], ["#iprgbox", "IP reputation guard", "settings"],
    ["#gdeltbox", "GDELT pacing", "settings"], ['fieldset[data-tab="Chrome"]', "Chrome", "settings"], ["#keysbox", "Free keys", "settings"]] },
  { id: "tokens", area: "cfg", title: "Tokens", parts: [["#keysbox", "Free keys", "settings"]] },
  { id: "chatbots", area: "cfg", title: "Chat bots", parts: [["#botbox", "Discord and Telegram", "settings"]] },
  { id: "llm", area: "cfg", title: "Local LLM", parts: [["#llmbox", "Local LLM", "settings"]] },
  { id: "updates", area: "cfg", title: "Updates", parts: [['fieldset[data-tab="Updates"]', "Settings", "settings"], ["#sp-upd", "Status", "system"]] },
  { id: "storage", area: "cfg", title: "Storage", parts: [['fieldset[data-tab="Storage"]', "Settings", "settings"], ["#sp-store", "Status", "system"]] },
  { id: "content", area: "pref", title: "Content", parts: [['fieldset[data-tab="Your sources"]', "Your sources", "settings"], ['fieldset[data-tab="Priorities"]', "Priorities", "settings"],
    ["#wordsbox", "Words", "settings"], ["#tunebox", "Scoring", "settings"], ['fieldset[data-tab="Regions"]', "Regions", "settings"],
    ['fieldset[data-tab="Location and AO"]', "Location and AO", "settings"], ['fieldset[data-tab="Pages"]', "Pages", "settings"]] },
  { id: "alerts", area: "pref", title: "Alerts", parts: [['fieldset[data-tab="Email and text"]', "Alerts and briefs", "settings"]] },
  { id: "look", area: "pref", title: "Appearance", parts: [['fieldset[data-tab="Look"]', "Look", "settings"], ['fieldset[data-tab="Display"]', "Display", "settings"],
    ['fieldset[data-tab="Plugins"]', "Map plugins", "settings"]] },
];
CONS_WINS.find(w => w.id === "tokens").render = consTokens;   // its Readiness tab is drawn, not borrowed
// The old Settings tab names, for links made before the console (openSettings("Free keys")).
const CONS_OLDTAB = { "Data use": ["datause"], Network: ["network", "Requests"], Plugins: ["look", "Map plugins"], Display: ["look", "Display"], Chrome: ["crawling", "Chrome"],
  Look: ["look", "Look"], "Location and AO": ["content", "Location and AO"], "Your sources": ["content", "Your sources"], Priorities: ["content", "Priorities"],
  "Free keys": ["crawling", "Free keys"], Crawling: ["crawling", "How Piquet reads sites"], Words: ["content", "Words"], Scoring: ["content", "Scoring"],
  GDELT: ["crawling", "GDELT pacing"], Pacing: ["pacing", "Pacing"], Regions: ["content", "Regions"], Pages: ["content", "Pages"], Updates: ["updates", "Settings"],
  "Email and text": ["alerts"], Storage: ["storage", "Settings"], "Chat bots": ["chatbots"], "Local LLM": ["llm"] };
const CONS = { area: "dash", q: "", open: null, borrowed: [], loaded: { system: 0, settings: 0 }, flash: "", here: false, door: "" };
let CONSROOT = null;

const consCan = who => accCan(who === "system" ? "system" : "settings") && accPage(who);
const consPageWins = () => CONS_PAGES.filter(p => accPage(p.view) && (consCan("settings") || consCan("system")))
  .map(p => ({ id: "page-" + p.view, area: "pages", title: p.title, page: p, parts: [] }));
const consWins = () => CONS_WINS.filter(w => w.parts.some(p => consCan(p[2]))).concat(consPageWins());
function consAreas() { return CONS_AREAS.filter(([k]) => k === "dash" ? consCan("system") : consWins().some(w => w.area === k)); }

function consBuild() {
  if (CONSROOT) return CONSROOT;
  CONSROOT = document.createElement("div"); CONSROOT.className = "consroot";
  CONSROOT.innerHTML = `<div class="vhead"><div><h1 id="conshd">Settings</h1></div><span class="spacer"></span>
      <input type="search" id="consq" placeholder="Find a setting" aria-label="Find a setting" autocomplete="off">
      <span id="conssys"><button data-sys="restart">${ICON.refresh}Restart</button><button class="danger" data-sys="stop">${ICON.power}Stop</button></span>
      <button class="ghost" id="tourbtn2" type="button">Setup and tour</button></div>
    <div class="tabstrip" id="constabs" role="tablist" aria-label="Areas"></div>
    <div class="fwin" id="conswin"><div class="fwscroll" id="consbody"></div></div>
    <div id="consstage" hidden><div id="sysstage"></div></div>`;
  // Settings' own body and save bar move in, so saving reads the same fields it always did.
  const sb = $("#setbody"), bar = $("#v-settings .savebar");
  CONSROOT.querySelector("#consstage").appendChild(sb);
  CONSROOT.appendChild(bar);
  CONSROOT.querySelector("#tourbtn2").onclick = () => openTour(!!ACC && !ACC.host);
  const q = CONSROOT.querySelector("#consq");
  q.oninput = () => { CONS.q = q.value.trim(); consDraw(); };
  q.onkeydown = e => { if (e.key === "Enter") { const b = $("#consbody [data-cgo]"); if (b) b.click(); } if (e.key === "Escape") { q.value = ""; CONS.q = ""; consDraw(); } };
  CONSROOT.addEventListener("click", e => {
    const a = e.target.closest("[data-carea]"); if (a) { CONS.area = a.dataset.carea; CONS.q = ""; q.value = ""; consGo(""); consDraw(); return; }
    const l = e.target.closest("[data-clink]"); if (l) { location.hash = l.dataset.clink; return; }
    if (e.target.closest("[data-ipropen]")) { IPR.d = CONS.S && CONS.S.ipr ? { ...CONS.S.ipr, guard: IPR.d && IPR.d.guard } : IPR.d; IPR.at = Date.now(); iprOpen(); return; }
    const g = e.target.closest("[data-cgo]"); if (!g) return;
    const [w, t] = g.dataset.cgo.split("/"); CONS.flash = g.dataset.cfind || "";
    if (CONS.q) { CONS.q = ""; q.value = ""; }
    consGo(w, t ? decodeURIComponent(t) : "");
  });
  return CONSROOT;
}

// Opening the console from the menu, a link or the address.
async function consOpen(door) {
  const root = consBuild(), v = $("#v-" + door), arrived = !CONS.here || CONS.door !== door;
  if (root.parentElement !== v) { consGive(); v.replaceChildren(root); }
  $("#conshd").textContent = "Settings";
  $("#conssys").hidden = !consCan("system");
  const bar = root.querySelector(".savebar"); if (bar) bar.hidden = !consCan("settings");
  // Coming in from another page: the console opens on the Dashboard (Preferences without System), with fresh data. Moving between windows inside
  // the console keeps what is drawn, so a change not yet saved is not lost.
  if (arrived) {
    CONS.door = door; CONS.here = true; CONS.q = ""; $("#consq").value = "";
    CONS.area = consCan("system") ? "dash" : "pref";
    const jobs = [];
    if (consCan("system")) jobs.push(["System", loadSystem()]);
    if (consCan("settings")) jobs.push(["Settings", renderSettings()]);
    // A part that fails to load never leaves the console blank: it draws with what came, and says
    // which part failed, with Retry.
    const res = await Promise.allSettled(jobs.map(j => j[1]));
    CONS.err = res.map((r, i) => r.status === "rejected" ? `${jobs[i][0]}: ${(r.reason && r.reason.message) || r.reason}` : "").filter(Boolean).join("; ");
  }
  consDraw();
}
addEventListener("hashchange", () => { if (!/^#(system|settings)(=|$)/.test(location.hash)) CONS.here = false; });
const consHash = () => { const m = location.hash.match(/^#(?:system|settings)=([^/]+)(?:\/(.*))?$/); return m ? [decodeURIComponent(m[1]), decodeURIComponent(m[2] || "")] : ["", ""]; };
function consGo(win, tab) {
  const door = view() === "settings" ? "settings" : "system";
  const h = "#" + door + (win ? "=" + encodeURIComponent(win) + (tab ? "/" + encodeURIComponent(tab) : "") : "");
  if (location.hash !== h) location.hash = h; else consDraw();
}

// After System or Settings redrew its sections: an open window takes the new ones.
function consStaged(who) { CONS.loaded[who] = Date.now(); if (CONSROOT && CONSROOT.isConnected) consDraw(); }

// Hand every borrowed section back to the stage, where it was.
function consGive() {
  CONS.borrowed.forEach(([node, ph]) => { if (ph.isConnected) ph.replaceWith(node); else node.remove(); });
  CONS.borrowed = []; CONS.open = null;
  document.querySelectorAll("#conswin > .conswpop").forEach(b => b.remove());
}

function consDraw() {
  if (!CONSROOT) return;
  const areas = consAreas(), [win, tab] = consHash(), w = consWins().find(x => x.id === win);
  if (w) CONS.area = w.area;
  if (!areas.some(a => a[0] === CONS.area) && areas.length) CONS.area = areas[0][0];
  $("#constabs").innerHTML = areas.map(([k, l]) => `<button type="button" role="tab" data-carea="${k}" class="${k === CONS.area && !CONS.q ? "cur" : ""}">${esc(l)}</button>`).join("");
  consGive();
  const body = $("#consbody");
  if (CONS.q) body.innerHTML = consFind(CONS.q);
  else if (CONS.area === "dash") body.innerHTML = consDash();
  else body.innerHTML = consCards(CONS.area);
  if (CONS.area === "dash" && !CONS.q) consDashMount();
  if (w) consWindow(w, tab);
  if (CONS.err) {
    const n = document.createElement("div"); n.className = "vstate error"; n.setAttribute("role", "alert");
    n.innerHTML = `<span class="vsl">Not all of Settings loaded</span><span class="vsm">${esc(CONS.err)}</span><button type="button" data-consretry>Retry</button>`;
    n.querySelector("[data-consretry]").onclick = () => { CONS.here = false; CONS.err = ""; consOpen(CONS.door || "system"); };
    (CONSROOT.querySelector(".conswpop .wpbody") || body).prepend(n);
  }
  if (typeof fitSoon === "function") fitSoon();
}

function consCards(area) {
  const ws = consWins().filter(w => w.area === area);
  const what = w => w.page ? consPageSet(w.page).map(([, , l]) => l).join(" · ") : w.parts.filter(p => consCan(p[2])).map(p => p[1]).join(" · ");
  return `<div class="ccards">${ws.map(w => `<button type="button" class="ccard" data-cgo="${w.id}"><b>${esc(w.title)}</b><span>${esc(what(w))}</span></button>`).join("")}</div>`;
}
// A page's settings as [window, tab, name], kept to the windows this device may open.
function consPageSet(p) {
  const wins = CONS_WINS.filter(w => w.parts.some(q => consCan(q[2])));
  return p.set.map(([w, t]) => { const win = wins.find(x => x.id === w); return win && [w, t, t || win.title]; }).filter(Boolean);
}
// A page's window: its settings, each opening the real one, and the pulls that fill it, with Run now.
function consPageHtml(p) {
  const set = consPageSet(p), S = CONS.S;
  const every = e => e === "brief" ? "Before each brief" : !e ? "Off" : e < 3600 ? `Every ${Math.round(e / 60)} min` : e < 86400 ? `Every ${+(e / 3600).toFixed(1)} h` : "Daily";
  const tasks = S && consCan("system") ? p.pulls.map(k => S.tasks.find(t => t.name === k)).filter(Boolean) : [];
  return (set.length ? `<div data-tab="Settings"><div class="cfind">${set.map(([w, t, l]) => {
      const win = CONS_WINS.find(x => x.id === w);
      return `<button type="button" data-cgo="${w}${t ? "/" + encodeURIComponent(t) : ""}"><b>${esc(l)}</b><span>${esc(win.title)}${t ? " › " + esc(t) : ""}</span></button>`; }).join("")}</div></div>` : "")
    + (tasks.length ? `<div data-tab="Pulls"><div class="tbl"><table><thead><tr><th>Pull</th><th>Schedule</th><th>Last worked</th><th>Last failed</th><th></th></tr></thead><tbody>
      ${tasks.map(t => `<tr class="${t.fail && (!t.ok || t.fail.at > t.ok) ? "failing" : ""}"><td><b>${esc(t.label)}</b>${t.paused ? ` <span class="badge closed">Paused</span>` : ""}</td><td class="small">${every(t.every)}</td>
        <td class="small st-ok">${t.ok ? ago(t.ok) : "–"}</td><td class="small">${t.fail ? `<span class="st-failing">${ago(t.fail.at)}</span><div class="err">${esc(t.fail.error)}</div>` : "–"}</td>
        <td style="text-align:right"><button class="small" data-task="${esc(t.name)}">Run now</button></td></tr>`).join("")}</tbody></table></div>
      ${consCan("settings") ? `<div class="row" style="margin-top:10px"><button type="button" class="ghost" data-cgo="datause">Schedules and data use</button></div>` : ""}</div>` : "");
}
// The gear on a page that has settings of its own.
function consGear(key) {
  const p = CONS_PAGES.find(x => x.view === key), h = $(`#v-${key} .vhead`);
  if (!p || !h || h.querySelector(".consgear") || !consPageWins().some(w => w.page === p)) return;
  h.insertAdjacentHTML("beforeend", `<button type="button" class="ghost small consgear" data-consgear="${esc(key)}" aria-label="${esc(p.title)} settings">${ICON.settings}Settings</button>`);
}
document.addEventListener("click", e => { const b = e.target.closest("[data-consgear]"); if (!b) return;
  location.hash = "#" + (accPage("system") ? "system" : "settings") + "=page-" + encodeURIComponent(b.dataset.consgear); });

// The Dashboard: a tile for each part of the machine, its state and main number, with Details (where it is
// watched) and Configure (where it is set), each opening its window.
function consDash() {
  const S = CONS.S; if (!S) return loaderHtml();
  const D = S.dash || {}, N = S.net || {}, B = S.bw || {}, H = B.host || {}, U = S.updates || {}, have = new Set(consWins().map(w => w.id));
  const go = (label, to) => { const w = to.split("/")[0]; return have.has(w) ? `<button type="button" class="small${label === "Configure" ? " ghost" : ""}" data-cgo="${esc(to)}">${label}</button>` : ""; };
  const failing = (S.tasks || []).filter(t => t.fail && (!t.ok || t.fail.at > t.ok)).length;
  const g = D.gdelt, dns = D.dns;
  const tiles = [
    { t: "Pulls", tone: S.paused ? "warn" : failing ? "bad" : "ok", big: S.paused ? "Paused" : S.busy ? "Busy" : "Running", sub: failing ? `${failing} failing` : S.busy ? esc(S.busy) : "Nothing failing", d: "pulls", c: "datause" },
    { t: "Bandwidth", tone: S.over ? "bad" : "ok", big: `${S.month_gb} GB`, sub: `this month${S.budget_gb ? ` of ${S.budget_gb}` : ""} · ${rateTxt(B.rate || 0)} now`, d: "bandwidth", c: "datause" },
    { t: "Network pace", tone: (N.cooling || []).length > 5 ? "warn" : "ok", big: `${N.open ?? 0} / ${N.slots}`, sub: `connections · ${N.rps ? N.rps + " a second" : "no request limit"} · ${N.kbps ? n(N.kbps) + " KB/s cap" : "no speed cap"}`, d: "network/Manners", c: "pacing" },
    g && { t: "GDELT", tone: g.cooling ? "warn" : g.refused > g.ok ? "bad" : "ok", big: g.cooling ? `Resting ${dur(g.cooling)}` : `${g.ok} answered`, sub: `last hour · ${g.refused} refused`, d: "rates", c: "crawling/GDELT pacing" },
    dns && { t: "Encrypted DNS", tone: dns.provider ? (dns.fallback ? "warn" : "ok") : "off", big: dns.provider ? dns.providers[dns.provider] : "Off", sub: dns.provider ? `${n(dns.encrypted)} encrypted · ${n(dns.fallback)} to the router` : "lookups go to the router", c: "crawling/Encrypted DNS" },
    { t: "Machine", tone: H.strain ? "warn" : "ok", big: H.strain ? "Easing off" : "Healthy", sub: [H.temp_c != null && `${H.temp_c.toFixed(0)} °C`, `up ${dur(S.uptime)}`].filter(Boolean).join(" · "), d: "machine" },
    { t: "Storage", tone: "ok", big: `${n(S.disk_mb)} MB`, sub: `on disk · ${n((S.storage || {}).articles)} articles`, d: "storage/Status", c: "storage/Settings" },
    { t: "Updates", tone: U.last && U.last.state === "held" ? "warn" : "ok", big: esc((S.version || {}).commit || ""), sub: U.last ? `checked ${ago(U.last.at)}` : "not checked yet", d: "updates/Status", c: "updates/Settings" },
    D.tokens && { t: "Tokens", tone: D.tokens.issues.length ? "warn" : D.tokens.on ? "ok" : "off", big: `${D.tokens.on} of ${D.tokens.total} set`, sub: D.tokens.issues.length ? esc(D.tokens.issues.join(", ")) : `${D.tokens.working} working`, d: "tokens", c: "tokens/Free keys" },
    D.online != null && { t: "Devices", tone: "ok", big: `${D.online} online`, sub: `${S.dossiers} dossiers`, link: "#devices" },
    S.ipr && { t: "IP reputation (estimate)", tone: S.ipr.tone === "risk" ? "warn" : S.ipr.tone, big: `${S.ipr.score == null ? "" : `<span class="iprep ${S.ipr.tone}" style="vertical-align:middle">${iprRing(S.ipr)}</span> `}${esc(S.ipr.level)}`,
      sub: esc(S.ipr.reasons[0] || ""), act: "ipr" },
    D.fails != null && { t: "Failures", tone: D.fails ? "warn" : "ok", big: n(D.fails), sub: "in the last 24 hours", link: "#log" },
  ].filter(Boolean);
  return `<div class="ctiles">${tiles.map(x => `<div class="ctile ${x.tone}"><span class="ctname">${esc(x.t)}</span><b>${x.big}</b><span class="ctsub">${x.sub}</span>
      <div class="row">${x.act === "ipr" ? `<button type="button" class="small" data-ipropen>Why</button>` : ""}${x.d ? go("Details", x.d) : ""}${x.c ? go("Configure", x.c) : ""}${x.link && accPage(x.link.slice(1)) ? `<button type="button" class="small" data-clink="${x.link}">Open</button>` : ""}</div></div>`).join("")}</div>`;
}
function consDashMount() {}
// Tokens: every token-gated stream, ready or not: its state, budget use, last request and pull, and where its data
// shows. Free keys (the next tab) is where each is set.
async function consTokens(box) {
  let d; try { d = await api("/api/keys/ready"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const tone = { working: "ok", set: "ok", "not set": "off", "wrong key": "bad", "no api": "bad", expiring: "warn", "over budget": "warn" };
  const lab = { working: "Working", set: "Set, not tested", "not set": "Not set", "wrong key": "Wrong key", "no api": "No API access", expiring: "Expiring", "over budget": "Budget spent" };
  box.innerHTML = `<div class="ctiles">${d.tokens.map(t => `<div class="ctile ${tone[t.state] || "off"}"><span class="ctname">${esc(t.label)}</span><b>${lab[t.state] || esc(t.state)}${t.left != null ? ` · ${t.left} d left` : ""}</b>
    <span class="ctsub">${t.state === "not set" ? `Would add: ${esc(t.unlocks)}` : esc(t.detail || t.unlocks)}</span>
    ${t.budget.length ? `<span class="ctsub">${t.budget.map(b => `${b.used} of ${b.most} this ${esc(b.window)}`).join(" · ")}</span>` : ""}
    <span class="ctsub">${t.last ? `Last request ${ago(t.last)}` : "No request yet"}${t.pull && t.pull.at ? ` · last read ${ago(t.pull.at)}: ${esc(t.pull.what)}` : ""}${t.pull && t.pull.error ? ` · <span class="err">${esc(t.pull.error)}</span>` : ""}</span>
    <span class="ctsub">${t.used.map(u => `<a href="${esc(u.href)}">${esc(u.label)}</a>`).join(" · ")}</span></div>`).join("")}</div>`;
}

// A window over the cards, its sections as tabs.
function consWindow(w, tab) {
  const box = document.createElement("div"); box.className = "wpop conswpop"; box.setAttribute("role", "dialog"); box.setAttribute("aria-label", w.title);
  box.innerHTML = `<div class="wphead"><b>${esc(w.title)}</b><span class="spacer"></span><button type="button" class="ghost" data-wpclose aria-label="Close">✕</button></div><div class="wpbody"></div>`;
  const body = box.querySelector(".wpbody");
  if (w.page) body.innerHTML = consPageHtml(w.page) || `<p class="muted">Nothing to set here.</p>`;
  // Every part of the window is a card on show, not a tab: the parts borrowed from System and
  // Settings keep their own elements (moved, so their handlers stay) inside each card's body.
  const grid = document.createElement("div"); grid.className = "dashg conscards"; body.appendChild(grid);
  const card = (label, wide) => { const c = document.createElement("section"); c.className = "dcard"; c.dataset.tab = label; c.dataset.arr = "cons-" + w.id + "-" + label; c.dataset.arrl = label;
    if (!wide) c.style.setProperty("--dw", "6");
    c.innerHTML = `<header class="dhead"><h3>${esc(label)}</h3></header><div class="dbody cpartw"></div>`; grid.appendChild(c); return c.lastChild; };
  const parts = w.parts.filter(p => consCan(p[2]) && $("#consstage").querySelector(p[0])), wide = parts.length + (w.render && accCan("owner") ? 1 : 0) < 2;
  if (w.render && accCan("owner")) { const sec = card("Readiness", wide); sec.innerHTML = loaderHtml(); w.render(sec); }
  parts.forEach(([sel, label]) => {
    let node = $("#consstage").querySelector(sel); if (!node) return;
    node = node.closest("fieldset, .cpart") || node;
    const ph = document.createComment("cpart"); node.before(ph); CONS.borrowed.push([node, ph]);
    // Long parts (tables of requests, lists of sources) run across; short ones sit side by side.
    card(label, wide || /^(Requests|Your sources|Priorities|Words|Scoring|Regions|Pages|Mode and data use|Alerts and briefs|Pulls|Rate limits|History|Chrome|Free keys)$/.test(label)).appendChild(node);
  });
  // Nothing to borrow (its section did not load): say so, with Retry, never an empty window.
  if (!w.page && !parts.length && !(w.render && accCan("owner"))) {
    body.insertAdjacentHTML("afterbegin", `<div class="vstate error" role="alert"><span class="vsl">This window's settings did not load</span><button type="button" data-consretry>Retry</button></div>`);
    body.querySelector("[data-consretry]").onclick = () => { CONS.here = false; CONS.err = ""; consOpen(CONS.door || "system"); };
  }
  box.querySelector("[data-wpclose]").onclick = () => consGo("");
  $("#conswin").appendChild(box);
  CONS.open = w.id;
  if (w.parts.some(p => p[1] === "Requests") && consCan("settings")) netLoad();
  if (tab) requestAnimationFrame(() => { const c = [...grid.children].find(x => x.dataset.tab === tab); if (c) c.scrollIntoView({ block: "start" }); });
  if (CONS.flash) { const f = CONS.flash; CONS.flash = ""; setTimeout(() => consMark(box, f), 30); }
}

// Search: every window's sections, and the names inside them, matched as you type.
const CONS_NAMES = "legend, h2, h3, h4, label > span > b, .checks label > span, .form > label, .ctl > b, dt, .kpi > span, button:not(.ghost)";
function consFind(q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean), hit = t => words.every(x => t.toLowerCase().includes(x));
  const out = [];
  consPageWins().forEach(w => { if (hit(`${w.title} page settings`)) out.push([w, "", "", `${w.title} › Page settings`]); });
  consWins().forEach(w => w.parts.filter(p => consCan(p[2])).forEach(([sel, label]) => {
    const n0 = $("#consstage").querySelector(sel); if (!n0) return;
    const node = n0.closest("fieldset, .cpart") || n0, seen = new Set();
    if (hit(`${w.title} ${label}`)) out.push([w, label, "", `${w.title} › ${label}`]);
    node.querySelectorAll(CONS_NAMES).forEach(el => {
      const t = (el.firstChild && el.firstChild.nodeType === 3 ? el.firstChild.textContent : el.textContent).replace(/\s+/g, " ").trim();
      if (t.length < 3 || t.length > 90 || seen.has(t) || !hit(t)) return;
      seen.add(t); out.push([w, label, t, t]);
    });
  }));
  if (!out.length) return `<p class="muted">Nothing matches “${esc(q)}”.</p>`;
  return `<div class="cfind">${out.slice(0, 60).map(([w, label, find, t]) => `<button type="button" data-cgo="${w.id}/${esc(encodeURIComponent(label))}" data-cfind="${esc(find)}"><b>${esc(t)}</b><span>${esc(w.title)} › ${esc(label)}</span></button>`).join("")}</div>`;
}
// The setting a search picked, scrolled to and marked for a moment.
function consMark(box, find) {
  const el = [...box.querySelectorAll(CONS_NAMES)].find(e => !e.closest("[hidden]") && e.textContent.replace(/\s+/g, " ").trim().startsWith(find));
  if (!el) return;
  const row = el.closest("label, .ctl, dt, .kpi, fieldset h3") || el;
  row.scrollIntoView({ block: "center" }); row.classList.add("cmark"); setTimeout(() => row.classList.remove("cmark"), 2400);
}
