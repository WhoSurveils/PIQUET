const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
// Once on each device: the map settings the CIP uses go back to how they start, after live aircraft and
// satellites froze its world map. Runs before any map code reads them.
try { if (localStorage.getItem("piquet.cipreset") !== "1") {
  ["piquet.tmlayers", "piquet.maplive", "piquet.mapstreet", "piquet.mapsym", "piquet.mapbase", "piquet.mgrsgrid", "piquet.coordfmt", "piquet.legopen", "piquet.cipscope", "piquet.marks:x:world", "pqloadn"].forEach(k => localStorage.removeItem(k));
  localStorage.setItem("piquet.cipreset", "1"); } } catch (_) {}
// Once on each device: the still map is the default again; the street map is one press away (Street).
try { if (localStorage.getItem("piquet.stillreset") !== "1") { localStorage.removeItem("piquet.mapstreet"); localStorage.setItem("piquet.stillreset", "1"); } } catch (_) {}
// A display's preview on the Display tab (displays.js): the app in a frame showing only that display's slides.
const DP_FRAME = window.top !== window && /^#briefshow=dev:/.test(location.hash);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
// A link from a feed or a post is someone else's words: one that would run script here is never followed.
for (const ev of ["click", "auxclick"]) document.addEventListener(ev, e => {
  const a = e.target.closest && e.target.closest("a[href]");
  if (a && /^\s*(javascript|data|vbscript):/i.test(a.getAttribute("href"))) { e.preventDefault(); e.stopImmediatePropagation(); }
}, true);
const LV = ["FLASH","IMMEDIATE","PRIORITY","ROUTINE"];
const TIER = {1:"Core", 2:"Discovered", 3:"GDELT"};
const MON = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"];
const pad = n => String(n).padStart(2, "0");
const dtg = ts => { const d = new Date(ts * 1000); return `${pad(d.getDate())}${pad(d.getHours())}${pad(d.getMinutes())} ${MON[d.getMonth()]}`; };
const ago = ts => { if (!ts) return "never"; const m = Math.round((Date.now() / 1000 - ts) / 60);
  return m < 1 ? "just now" : m < 60 ? `${m}m ago` : m < 1440 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`; };
const n = x => (x ?? 0).toLocaleString();
// When something was posted and how old it is: "12 Oct 14:05 · 3h ago", with the full date on hover.
const posted = ts => { if (!ts) return ""; const d = new Date(ts * 1000);
  return `<time datetime="${d.toISOString()}" title="${esc(d.toLocaleString())}">${d.getDate()} ${MON[d.getMonth()].charAt(0) + MON[d.getMonth()].slice(1).toLowerCase()} ${pad(d.getHours())}:${pad(d.getMinutes())} · ${ago(ts)}</time>`; };
const plural = (k, w) => `${n(k)} ${w}${k === 1 ? "" : "s"}`;
const money = x => x == null ? "" : "$" + Number(x).toFixed(x < 10 ? 2 : 2);
const pct = (a, b) => (a == null || !b) ? null : Math.round((a - b) / b * 1000) / 10;
let toastT;
function toast(msg) { if (typeof tsNote === "function") tsNote("toast", `Toast: ${msg}`); const t = $("#toast"); t.textContent = msg;
  // An open modal window (setup, a popup) covers the page: the message goes inside the top one so it can be read.
  const top = [...document.querySelectorAll("dialog[open]")].filter(d => d.matches(":modal")).pop() || document.body; if (t.parentElement !== top) top.appendChild(t); t.style.display = "block"; clearTimeout(toastT); toastT = setTimeout(() => t.style.display = "none", 3600); }
async function api(path, opt = {}) {
  const fin = loadReq(path);
  try { return await apiRaw(path, opt, fin); } finally { if (fin) fin(); }
}
// How long each request took last time, by its path, so a slow one (a command's map) moves while it is worked on
// instead of sitting at 0% until it lands.
let LOAD_DUR = {}; try { LOAD_DUR = JSON.parse(localStorage.getItem("pqloaddur") || "{}") || {}; } catch (_) {}
const loadDurKey = p => p.split("?")[0];
function loadDurNote(p, ms) {
  const k = loadDurKey(p), was = LOAD_DUR[k];
  LOAD_DUR[k] = Math.round(was ? was * .6 + ms * .4 : ms);
  clearTimeout(loadDurNote.t); loadDurNote.t = setTimeout(() => { try { localStorage.setItem("pqloaddur", JSON.stringify(LOAD_DUR)); } catch (_) {} }, 2000);
}
async function apiRaw(path, opt = {}, fin = null) {
  // During a test (the Tests page) each request and its answer go with the test.
  const t0 = Date.now(), meth = (opt.method || "GET").toUpperCase(), rec = (st, err) => { if (typeof tsApi === "function") tsApi(path, meth, st, Date.now() - t0, err); };
  let r, kt = ""; try { kt = localStorage.getItem("pqkiosk") || ""; } catch (_) {}
  // Until the reply starts, the share moves with the time this request took before (to 90% of it at most).
  const exp = LOAD_DUR[loadDurKey(path)] || 2500, tick = fin && fin.prog ? setInterval(() => fin.prog(Math.min(.9, (Date.now() - t0) / exp) * .7), 250) : 0;
  try { r = await fetch(path, { ...opt, headers: { "X-Piquet": "1", ...(kt ? { "X-Piquet-Kiosk": kt } : {}), ...(opt.headers || {}) } }); } catch (e) { clearInterval(tick); rec(0, e.message); throw e; }
  clearInterval(tick);
  if (!r.ok && r.status !== 401) { let e = `${r.status}`; try { e = (await r.clone().json()).error || e; } catch (_) {} rec(r.status, e); } else rec(r.status, "");
  // Signed out (kicked, or the key changed): back to the boot screen and its key field.
  // A kiosk whose link was revoked forgets it, so the page shows why.
  if (r.status === 401 && !path.startsWith("/api/signin")) { if (kt) try { localStorage.removeItem("pqkiosk"); } catch (_) {} location.replace("/"); throw new Error("Signed out"); }
  // This device is asleep on the server (the key wakes it): the sleep screen comes back, whatever reloaded the page.
  if (r.status === 423) { let at = 0; try { at = (await r.clone().json()).at || 0; } catch (_) {} if (typeof slpSleep === "function") slpSleep(at || true); throw new Error("Asleep"); }
  if (!r.ok) { let e = `${r.status}`, j = null; try { j = await r.json(); e = j.error || e; } catch (_) {} const er = new Error(e); er.status = r.status; er.body = j; throw er; }
  const json = (r.headers.get("content-type") || "").includes("json"), size = +r.headers.get("X-Body-Length") || 0;
  // A large reply is read as it comes, its share moving with the bytes (the server says the full size).
  if (fin && fin.prog && size > 150000 && r.body && r.body.getReader) {
    const rd = r.body.getReader(), parts = []; let got = 0;
    for (;;) { const { done, value } = await rd.read(); if (done) break; parts.push(value); got += value.length; fin.prog(.7 + .3 * Math.min(1, got / size)); }
    const txt = new TextDecoder().decode(parts.length === 1 ? parts[0] : parts.reduce((a, b) => { const c = new Uint8Array(a.length + b.length); c.set(a); c.set(b, a.length); return c; }));
    loadDurNote(path, Date.now() - t0);
    return json ? JSON.parse(txt) : txt;
  }
  const out = json ? await r.json() : await r.text();
  loadDurNote(path, Date.now() - t0);
  return out;
}
/* ----- the loader: the updating logo over a page from the moment it is opened until everything it asked
   for has come in and been drawn (its requests, then the pictures it shows on screen), with how much is done
   under it. It goes by itself. Drawers and boxes that fill later show the same logo and count in place. ----- */
const LOAD = { total: 0, done: 0, pend: 0, max: 0, key: "", expect: 0, page: false, ready: false, seen: new WeakSet(), t: 0, cap: 0, settle: 0, part: new Map(), pid: 0 };
// Requests that run on their own in the background are not part of opening a page.
const LOAD_SKIP = /^\/api\/(status|here|activity)\b/;
// It never goes back: when a page asks for more on the way, the share holds until the new work catches up.
// How many requests each page made last time it opened, so the share is right from the start; until then,
// while a page is still drawing, one more is taken to be on its way (pages often ask one after another).
let LOAD_SEEN = {}; try { LOAD_SEEN = JSON.parse(localStorage.getItem("pqloadn") || "{}") || {}; } catch (_) {}
const loadPct = () => {
  const more = LOAD.page && (!LOAD.ready || LOAD.pend) ? 1 : 0, of = Math.max(LOAD.total + more, LOAD.page ? LOAD.expect : 0);
  let part = 0; for (const f of LOAD.part.values()) part += f;      // requests under way, each by how far along it is
  return (LOAD.max = Math.max(LOAD.max, of ? Math.min(99, Math.floor((LOAD.done + part) / of * 100)) : 0));
};
const loaderHtml = () => `<div class="inload" role="status" aria-label="Loading"><img src="/loader.webp" alt=""><b class="ldp">${loadPct()}%</b></div>`;
function loadPaint() { const p = loadPct() + "%"; $$(".ldp").forEach(e => { e.textContent = p; }); }
function loadReq(path) {
  if (LOAD_SKIP.test(path)) return null;
  LOAD.total++; LOAD.pend++; loadPaint();
  let once = false; const id = ++LOAD.pid;
  const fin = () => { if (once) return; once = true; LOAD.part.delete(id); LOAD.done++; LOAD.pend--; loadPaint(); loadCheck(); };
  fin.prog = f => { if (once) return; LOAD.part.set(id, Math.max(LOAD.part.get(id) || 0, Math.min(.99, f))); clearTimeout(LOAD.pp); LOAD.pp = setTimeout(loadPaint, 60); };
  return fin;
}
function pageLoadBegin(key) {
  LOAD.key = key || ""; LOAD.expect = +LOAD_SEEN[LOAD.key] || 0;
  clearTimeout(LOAD.t); clearTimeout(LOAD.cap); clearTimeout(LOAD.settle);
  LOAD.total = LOAD.pend; LOAD.done = 0; LOAD.max = 0; LOAD.page = true; LOAD.ready = false;
  const o = $("#pgload"); o.classList.remove("out");
  // A page that is in quickly never shows the loader (at 120 ms most pages flashed it, the page then
  // the loader then the page again); only one still loading after 600 ms gets it.
  LOAD.t = setTimeout(() => { if (LOAD.page) { o.hidden = false; loadPaint(); } }, 600);
  // After 45 s the loader gives way, and the page says it is still loading (vstateSlow) instead of going blank.
  LOAD.cap = setTimeout(() => { pageLoadEnd(); if (typeof vstateSlow === "function") vstateSlow(); }, 45000);
}
function pageLoadReady() { LOAD.ready = true; loadCheck(); }
// The pictures on screen in the open page that have not come in yet: each one counts until it loads or fails.
function loadImgs() {
  const box = document.querySelector(".view.cur"); if (!box) return 0;
  const h = innerHeight; let n = 0;
  box.querySelectorAll("img").forEach(im => {
    if (LOAD.seen.has(im) || im.complete) return;
    const r = im.getBoundingClientRect(); if (r.bottom < 0 || r.top > h || !r.width) return;
    LOAD.seen.add(im); n++;
    // A picture holds the loader 1.5 s at most (8 s each kept pages "loading" long after they were usable).
    const fin = loadReq("img"); const t = setTimeout(fin, 1500);
    const end = () => { clearTimeout(t); fin(); };
    im.addEventListener("load", end, { once: true }); im.addEventListener("error", end, { once: true });
  });
  return n;
}
function loadCheck() {
  if (LOAD.pend > 0) return;
  clearTimeout(LOAD.settle);
  // A moment for a request that follows another, then the pictures it drew.
  LOAD.settle = setTimeout(() => {
    if (LOAD.pend > 0) return;
    if (LOAD.page && LOAD.ready) { if (!loadImgs()) pageLoadEnd(); }
    else if (!LOAD.page) { LOAD.total = LOAD.done = LOAD.max = 0; }
  }, 90);
}
function pageLoadEnd() {
  clearTimeout(LOAD.t); clearTimeout(LOAD.cap); clearTimeout(LOAD.settle);
  const o = $("#pgload"), was = LOAD.page; LOAD.page = false; LOAD.ready = false;
  if (was && LOAD.key && LOAD.total) { LOAD_SEEN[LOAD.key] = LOAD.total; try { localStorage.setItem("pqloadn", JSON.stringify(LOAD_SEEN)); } catch (_) {} }
  if (LOAD.pend === 0) { LOAD.total = LOAD.done = LOAD.max = 0; LOAD.part.clear(); }
  if (!was || o.hidden) { o.hidden = true; return; }
  $("#pgloadp").textContent = "100%"; o.classList.add("out");
  setTimeout(() => { if (!LOAD.page) { o.hidden = true; o.classList.remove("out"); } }, 320);
}
// Stars: whatever is starred is never purged. One button for every kind; Settings > Storage lists them all.
const STARS = new Set();
async function starsLoad() {
  try { const d = await api("/api/stars"); STARS.clear(); d.stars.forEach(s => STARS.add(s.kind + ":" + s.id)); } catch (e) { /* this device can't star */ }
}
function starBtn(kind, id, label = "", icon = false) {
  const on = STARS.has(kind + ":" + id), t = on ? "Starred" : "Star";
  return `<button type="button" class="small ghost starbtn${on ? " on" : ""}" data-star="${esc(kind)}" data-sid="${esc(id)}" data-slabel="${esc(label)}" aria-pressed="${on}"${icon ? ` aria-label="${t}"` : ""}>${on ? "★" : "☆"}${icon ? "" : " " + t}</button>`;
}
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-star]");
  if (!b) return;
  e.preventDefault(); e.stopPropagation();
  const key = b.dataset.star + ":" + b.dataset.sid, on = !STARS.has(key);
  try { await post("/api/star", { kind: b.dataset.star, id: b.dataset.sid, label: b.dataset.slabel, on }); } catch (er) { toast(er.message); return; }
  on ? STARS.add(key) : STARS.delete(key);
  document.querySelectorAll("[data-star]").forEach(x => { if (x.dataset.star + ":" + x.dataset.sid === key) x.outerHTML = starBtn(x.dataset.star, x.dataset.sid, x.dataset.slabel, !!x.getAttribute("aria-label")); });
  const sl = document.getElementById("starlist"); if (sl) starsList(sl);
}, true);
async function starsList(box) {
  let d; try { d = await api("/api/stars"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const mb = x => `${Math.round(x / 1e6).toLocaleString()} MB`;
  box.innerHTML = `<p class="small">${mb(d.used)} of ${mb(d.cap)} · starred ${mb(d.starred_bytes)} · fingerprints ${mb(d.fp_used)} of ${mb(d.fp_cap)}</p>
    ${d.over ? `<p class="err small">Starred things alone pass the size limit. They are never deleted: unstar some, or raise the limit.</p>` : ""}
    ${d.stars.length ? `<div class="list">${d.stars.map(s => `<div class="li"><div><b>${esc(s.label || s.id)}</b><div class="lm">${esc(s.what)} · starred ${posted(s.at)}</div></div>${starBtn(s.kind, s.id, s.label)}</div>`).join("")}</div>` : `<p class="small muted">Nothing starred.</p>`}`;
}
const post = (path, body) => {
  // Anything pressed that takes over a second: the progress line at the foot of the screen starts watching (jobsWatch).
  const t = setTimeout(() => { if (typeof jobsWatch === "function") jobsWatch(); }, 900);
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined })
    .finally(() => clearTimeout(t));
};

/* ================= shared pieces ================= */
let PROF = null, META = null, MODS = [];
const MODINFO = {
  surveillance: ["Surveillance tech", "City releases and news on Flock, Axon and Fusus, Motorola Solutions, Genetec, license plate readers, facial recognition and real-time crime or video integration centers."],
  datacenters: ["Data centers", "News and city or county releases on data center proposals, rezonings, power deals and moratoriums."],
  survival: ["Survival", "Fuel, food and ammo prices with trends, plus shortage, outage and supply news."],
  traffic: ["Traffic", "Closures, incidents, road work and planned construction on interstates and highways in your state."],
  crime: ["Crime", "Recent crime and arrest news that names your city or state."],
  politics: ["Politics", "Congress, the courts, the White House and the statehouses you pick: bills and laws, rulings, executive orders, indictments and elections, narrowed to the subjects you care about. Pick the perspectives to read (libertarian, conservative, center, progressive), the desks to follow (House, Senate and the rest) and flag the bills and words to watch for."],
  religion: ["Religion", "The faiths you pick, worldwide, near you or both: each faith's own outlets are read and its news is searched for, with Catholic, Protestant, Orthodox, Latter-day Saint, Jewish, Muslim, Hindu, Buddhist and Sikh news and religious freedom."],
  sports: ["Sports", "The sports you pick, national (your country's leagues), international (world competitions and foreign leagues) or your local teams: each sport's own outlets are read and its news is searched for."],
  cyber: ["Cyber", "Cyber security news from around the world: breaches, ransomware, exploited vulnerabilities, threat actors and takedowns, plus CISA and FBI advisories."],
  simplycyber: ["SC Daily Brief", "Simply Cyber's Daily Cyber Threat Brief. At 11:00 each day, if that day's episode streamed live, Piquet saves a report from their show notes and shows which stories the rest of the press carried."],
};
function spark(arr, w = 72, h = 22) {
  const a = arr || [], max = Math.max(1, ...a), bw = w / Math.max(1, a.length);
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${a.map((v, i) =>
    `<rect x="${(i * bw + .5).toFixed(1)}" y="${(h - Math.max(1.5, v / max * h)).toFixed(1)}" width="${Math.max(1, bw - 1.5).toFixed(1)}" height="${Math.max(1.5, v / max * h).toFixed(1)}"${i >= a.length - 3 && v ? ' class="hot"' : ""}/>`).join("")}</svg>`;
}
function youBadge(y) {
  if (!y) return "";
  const p = PROF || {};
  if (y.local) return `<span class="badge you">${esc(y.local === "city" ? p.city : p.state)}</span>`;
  if (y.pri && y.pri.length) return `<span class="badge you">Your priority</span>`;
  if (y.reg && y.reg.length) return `<span class="badge you">Your region</span>`;
  return "";
}
const catsOf = r => Array.isArray(r.categories) ? r.categories : Object.keys(r.categories || {});
/* An event's picture, Flash and Immediate only: its publisher's share image, fetched and checked by Piquet. */
const PIC_LV = ["FLASH", "IMMEDIATE"];
function pic(r, cls = "") {
  if (!r || !PIC_LV.includes(r.level)) return "";
  return picU(r.id, r.headline_url || r.url, cls);
}
function picU(id, u, cls = "") {
  if (META && META.pictures === false) return "";
  return `<img class="pic ${cls}" loading="lazy" alt="" src="/api/pic?id=${encodeURIComponent(id || "")}&u=${encodeURIComponent(u || "")}" onerror="this.remove()">`;
}
/* the outlets behind an event, told apart: reported it themselves, ran a syndicated copy, gave Piquet only a headline. */
function srcMore(r) {
  return [r.n_copies ? `+${n(r.n_copies)} cop${r.n_copies === 1 ? "y" : "ies"}` : "", r.n_heads ? `${n(r.n_heads)} headline only` : ""].filter(Boolean).join(" · ");
}
function srcCounts(r) {
  const ind = r.n_indep ?? r.n_sources;
  return [`${n(ind)} independent outlet${ind === 1 ? "" : "s"}`, r.n_copies ? `${n(r.n_copies)} syndicated cop${r.n_copies === 1 ? "y" : "ies"}` : "",
    r.n_heads ? `${n(r.n_heads)} headline only` : "", `${n(r.n_reports)} report${r.n_reports === 1 ? "" : "s"}`].filter(Boolean).join(" · ");
}
function card(r) {
  const where = (r.countries && r.countries.length ? r.countries.slice(0, 2) : r.regions || []).join(", ");
  const grow = r.recent ? `<span class="badge up" title="Reports in the last 6 hours">+${r.recent} in 6h</span>` : "";
  const ind = r.n_indep ?? r.n_sources, more = srcMore(r);
  return `<article class="card ${r.level}" data-ev="${esc(r.id)}">
    <div class="c-top"><span class="lv ${r.level}">${r.level}</span><span title="Latest report">${posted(r.last_seen)}</span>${youBadge(r.you)}${r.wire ? '<span class="badge bw">The Wire</span>' : ""}${grow}</div>
    ${pic(r)}<h3 class="c-hl"><button type="button" class="c-open" data-ev="${esc(r.id)}" aria-label="${esc(r.level + ": " + r.headline)}">${esc(r.headline)}</button></h3>
    <div class="c-src">${flagRow(r.countries, 2)}${esc(r.headline_source)}${where ? " · " + esc(where) : ""}</div>
    <div class="c-stats">
      <div class="st" title="${esc(srcCounts(r))}"><b>${n(ind)}</b><span>${r.n_indep == null ? "sources" : "independent"}</span>${more ? `<i class="c-more">${esc(more)}</i>` : ""}</div>
      <div class="st"><b>${n(r.n_reports)}</b><span>reports</span></div>
      <div class="st"><b>${n(r.n_countries || 0)}</b><span>countries</span></div>
      ${r.spark ? `<span class="sp" title="Reports per 2 hours, last 24 hours">${spark(r.spark)}</span>` : ""}
    </div></article>`;
}
// A theater or group card pinned to a place keeps it on its page, in briefs and in editorials.
const pinBtns = (kind, id, pin, i) => i == null ? "" : pin == null ? `<button type="button" class="ghost small pinb" data-pin="${kind}" data-pid="${esc(id)}" data-at="${i}">Pin</button>`
  : `<span class="pinbox"><button type="button" class="ghost small" data-pin="${kind}" data-pid="${esc(id)}" data-at="${Math.max(0, pin - 1)}" aria-label="Move earlier"${pin ? "" : " disabled"}>‹</button><button type="button" class="small pinb on" data-pin="${kind}" data-pid="${esc(id)}" data-at="off" aria-label="Unpin">Pinned ${pin + 1}</button><button type="button" class="ghost small" data-pin="${kind}" data-pid="${esc(id)}" data-at="${pin + 1}" aria-label="Move later">›</button></span>`;
async function pinCard(b) { const kind = b.dataset.pin;
  try { await post("/api/pins", { kind, id: b.dataset.pid, at: b.dataset.at === "off" ? null : +b.dataset.at }); } catch (err) { toast(err.message); return; }
  if (kind === "war") { WAR_AT = 0; loadWar(); } else loadGroups(); }
document.addEventListener("click", e => {
  const pn = e.target.closest("[data-pin]"); if (pn) { e.preventDefault(); e.stopPropagation(); pinCard(pn); return; }
  const ts = e.target.closest("[data-tracestart]"); if (ts) { e.preventDefault(); traceSetup(ts.dataset.tracestart); return; }
  if (e.target.closest("a[href]:not([data-ev]), [data-track]")) return;
  const c = e.target.closest("[data-ev]"); if (c) { e.preventDefault(); openEvent(c.dataset.ev); return; }
  const t = e.target.closest("[data-theater]"); if (t) { e.preventDefault(); openTheater(t.dataset.theater); return; }
  const gp = e.target.closest("[data-group]"); if (gp) { e.preventDefault(); openGroup(gp.dataset.group); return; }
});
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-ev],[data-theater],[data-group]")) { e.preventDefault(); e.target.click(); }
  if (e.key === "Escape" && $("#drawer").classList.contains("on")) closeDrawer();
});
function bars(obj, limit = 8) {
  const e = Object.entries(obj || {}).sort((a, b) => b[1] - a[1]).slice(0, limit);
  const max = Math.max(1, ...e.map(x => x[1]));
  return e.map(([k, v]) => `<div><span title="${esc(k)}">${esc(k)}</span><i style="width:${Math.max(4, v / max * 100)}%"></i><span class="muted num">${v}</span></div>`).join("");
}

/* ================= drawer ================= */
let drawerPrevHash = null;
function showDrawer(html, tools = "") {
  $("#dbody").innerHTML = html; $("#dtools").innerHTML = tools; $("#dbody").scrollTop = 0;
  $("#drawer").classList.add("on"); $("#scrim").classList.add("on"); $("#drawer").setAttribute("aria-hidden", "false");
  document.body.classList.add("lock"); $("#dclose").focus();
}
function closeDrawer() {
  $("#drawer").classList.remove("on"); $("#scrim").classList.remove("on"); $("#drawer").setAttribute("aria-hidden", "true");
  document.body.classList.remove("lock");
  if (location.hash.startsWith("#event=") || location.hash.startsWith("#theater=")) history.replaceState(null, "", drawerPrevHash || "#overview");
}
$("#dclose").onclick = closeDrawer;
$("#dbody").addEventListener("click", e => { const b = e.target.closest("[data-evretry]"); if (b) openEvent(b.dataset.evretry); }); $("#scrim").onclick = closeDrawer;
async function openEvent(id) {
  if (!location.hash.startsWith("#event=")) drawerPrevHash = location.hash || "#overview";
  history.replaceState(null, "", "#event=" + encodeURIComponent(id));
  showDrawer(`${loaderHtml()}`);
  let r;
  try { r = await api(`/api/event?id=${encodeURIComponent(id)}`); }
  catch (e) { showDrawer(`<div class="vstate error" role="alert"><span class="vsl">Couldn't open this event: ${esc(e.message)}</span><button type="button" class="small" data-evretry="${esc(id)}">Retry</button></div>`); return; }
  EVSHOW = {};
  renderEvent(r);
}
// Which on-demand sections the reader has fetched for the open event.
let EVSHOW = {};
const titleOnly = r => r.members.filter(m => m.title_only).length;
function renderEvent(r, keepScroll = false) {
  const top = $("#dbody").scrollTop;
  showDrawer(eventHtml(r, EVSHOW), `${starBtn("event", r.id, r.headline)}${stAct("pin", r.id, r.headline)}${stAct("hide", r.id, r.headline)}<a class="small" href="#event=${encodeURIComponent(r.id)}" title="Bookmark this link to come back to this event">Link</a>${typeof stBtn === "function" ? stBtn("event", r.id, r.headline, "ghost small") : ""}<button type="button" class="ghost small" id="evpush">Send to phone</button><button type="button" class="ghost small" data-write="|${esc(r.id)}">Write a spread</button><button type="button" class="ghost small" data-pop="event|${esc(r.id)}">Pop out</button>${sbBtns(`data-sbpop="event|${esc(r.id)}|${esc(r.headline)}"`)}`);
  $("#evpush").onclick = () => pushDoc("event", r.id);
  if (keepScroll) $("#dbody").scrollTop = top;
  $("#dbody").querySelectorAll("[data-fpkey]").forEach(b => b.onclick = () => fpCard(b.dataset.fpkey));
  $("#dbody").querySelectorAll("[data-srcf]").forEach(b => b.onclick = () => {
    $("#dbody").querySelectorAll("[data-srcf]").forEach(x => x.classList.toggle("on", x === b));
    const f = b.dataset.srcf;
    $("#dbody").querySelectorAll(".srcs li").forEach(li => li.hidden = f && li.dataset.t !== f);
  });
  $("#dbody").querySelectorAll("[data-check]").forEach(b => b.onclick = async () => {
    const what = b.dataset.check, note = b.parentElement.querySelector(".cmsg");
    if (!(what === "reports" && !titleOnly(r)) && !await askData("event", { id: r.id, what }, null, what === "who" ? "Search" : "Fetch")) return;
    b.disabled = true; note.textContent = what === "who" ? "Searching GDELT for other outlets. Up to a minute." : "Fetching the full reports. Up to a minute.";
    try {
      // Nothing to download when every report already has its text.
      const nr = what === "reports" && !titleOnly(r) ? r : await api(`/api/event/check?id=${encodeURIComponent(r.id)}&what=${what}`, { method: "POST" });
      EVSHOW[what] = true;
      if (nr.id !== r.id) history.replaceState(null, "", "#event=" + encodeURIComponent(nr.id));
      renderEvent(nr, true);
      if (nr.checked) toast(`${nr.added} ${what === "who" ? "new reports found" : "reports fetched"}, ${nr.mb} MB`);
    } catch (e) { b.disabled = false; note.textContent = e.message; }
  });
}
function checkBox(what, text, label) {
  return `<div class="check"><p class="help" style="margin-top:0">${text}</p><div class="row"><button type="button" data-check="${what}">${label}</button><span class="small muted cmsg"></span></div></div>`;
}
// One line per headline: a wire story run by ten outlets is listed once, naming the others.
const normTitle = t => (t || "").split(/\s+[|\u2013\u2014-]\s+(?=[^|\u2013\u2014-]{2,40}$)/)[0].toLowerCase().match(/[a-z][a-z'\-]+/g)?.join(" ") || "";
function uniqueMembers(ms) {
  const out = [], at = {};
  for (const m of ms) {
    const k = normTitle(m.title) || m.url;
    if (at[k]) { if (m.source !== at[k].source && !at[k].also.includes(m.source)) at[k].also.push(m.source); continue; }
    out.push(at[k] = { ...m, also: [] });
  }
  return out;
}
function eventHtml(r, show = {}) {
  const tiers = r.coverage.tier || {};
  const firstSrc = r.members[0] || {};
  const tl = r.spark || [];
  const mx = Math.max(1, ...tl);
  const recent = r.members.filter(m => Date.now() / 1000 - m.published < 6 * 3600).length;
  const um = uniqueMembers(r.members.slice().reverse());
  const srcs = um.map(m => `
    <li data-t="${m.title_only ? "head" : m.tier === 1 ? "core" : m.tier === 2 ? "disc" : "gdelt"}"><div class="who">${dtg(m.published)}${m.est ? " (est.)" : ""} <b>${esc(m.source)}</b>
      ${esc(m.country)} · ${esc(m.owner)} · ${TIER[m.tier] || "GDELT"}${m.wire_precedence ? " · rated " + esc(m.wire_precedence) : ""}</div>
      <a class="t" href="${esc(m.url)}" target="_blank" rel="noopener noreferrer">${esc(m.title)}</a> ${starBtn("article", m.url, m.title, true)}${sbBtns(`data-sbt="${esc(m.title)}" data-sbu="${esc(m.url)}" data-sbh="${esc(m.source)} · ${esc(dtg(m.published))}"`)}
      ${m.also.length ? `<div class="small muted">Also ran it: ${esc(m.also.join(", "))}</div>` : ""}
      ${m.fp ? `<div class="small fprole">${m.fp.role ? esc(m.fp.role[0].toUpperCase() + m.fp.role.slice(1)) + " · " : ""}<button type="button" class="linkish" data-fpkey="${esc(m.fp.key)}">Fingerprint</button></div>` : ""}
      ${m.lede && m.lede !== m.title ? `<p class="ld">${esc(m.lede)}</p>` : m.title_only ? `<p class="ld small muted">Headline only so far.</p>` : ""}
      ${m.analyst ? `<div class="note"><b>S2 analyst comment</b> (their assessment, not aggregated fact): ${esc(m.analyst)}</div>` : ""}
    </li>`).join("");
  const y = r.you || {};
  const youTxt = [y.local && `Mentions your ${y.local}`, y.pri && y.pri.length && `Matches your priorities: ${y.pri.join(", ")}`, y.reg && y.reg.length && `In your region: ${y.reg.join(", ")}`].filter(Boolean);
  return `${pic(r, "big")}<div class="ev-stripe ${r.level}">
      <div class="row small"><span class="lv ${r.level}">${r.level}</span><span class="muted">score ${r.score}</span>${r.wire ? '<span class="badge bw">The Wire</span>' : ""}${(r.topics || []).map(t => `<span class="badge">${esc(t)}</span>`).join("")}</div>
      <div class="ev-hl">${flagRow(r.countries, 3)}${esc(r.headline)}</div>
      <div class="small muted" style="margin:2px 0 6px">First reported ${posted(r.first_seen)} · latest ${posted(r.last_seen)}</div>
      <div class="row"><a class="primary" href="${esc(r.headline_url)}" target="_blank" rel="noopener noreferrer"><b>Read at ${esc(r.headline_source)} ↗</b></a>
        <button type="button" data-track="${esc(r.id)}" title="Show on the CIP map everything this event is tied to: its places, CIP reports, related events, theaters and groups">Track relevance</button>
        <button type="button" data-tracestart="${esc(r.id)}" title="Start a portfolio for this story: every report from the first to the latest, its citations, edits and spread">Trace this story</button>
        <span class="muted small">${esc((r.countries.length ? r.countries : r.regions).join(", "))} · ${esc(catsOf(r).join(", ") || "uncategorized")}</span></div>
      ${youTxt.length ? `<p class="small" style="color:var(--you);margin:6px 0 0">${esc(youTxt.join(". "))}.</p>` : ""}
    </div>
    <div class="kpis" style="margin-top:16px">
      <div class="kpi"><b>${n(r.n_indep ?? r.n_sources)}</b><span>${r.n_indep == null ? "outlets" : "independent outlets"}</span></div>
      ${r.n_copies ? `<div class="kpi"><b>${n(r.n_copies)}</b><span>syndicated copies</span></div>` : ""}
      ${r.n_heads ? `<div class="kpi"><b>${n(r.n_heads)}</b><span>headline only</span></div>` : ""}
      <div class="kpi"><b>${n(r.n_reports)}</b><span>reports</span></div>
      <div class="kpi"><b>${n(Object.keys(r.coverage.country).length)}</b><span>countries</span></div>
      <div class="kpi"><b>${n(tiers["1"] || 0)}</b><span>core outlets</span></div>
      <div class="kpi"><b>${n(recent)}</b><span>in last 6h</span></div>
      <div class="kpi"><b style="font-size:17px">${ago(r.first_seen)}</b><span>first, by ${esc(firstSrc.source || "")}</span></div>
    </div>
    <h3>Reporting over time</h3>
    <div class="timeline" title="Reports per 2 hours, last 36 hours">${tl.map((v, i) => `<i style="height:${v / mx * 100}%" class="${i >= tl.length - 3 ? "r" : ""}" title="${v} reports"></i>`).join("")}</div>
    <div class="tl-axis"><span>36h ago</span><span>18h ago</span><span>now</span></div>
    <h3>Why this precedence</h3><ul class="why">${r.why.map(w => `<li>${esc(w)}</li>`).join("")}</ul>
    ${r.figures.length ? `<h3>Figures as reported <span class="muted small">${r.figures.length}</span></h3><p class="small">${r.figures.slice(0, 10).map(f => `${esc(f.figure)} <span class="muted">(${esc(f.source)})</span>`).join("<br>")}</p>${r.figures.length > 10 ? `<details><summary class="small muted" style="cursor:pointer">Show all ${r.figures.length}</summary><p class="small">${r.figures.slice(10).map(f => `${esc(f.figure)} <span class="muted">(${esc(f.source)})</span>`).join("<br>")}</p></details>` : ""}` : ""}
    <h3>Who is reporting</h3>
    ${show.who
      ? `<div class="grid2"><div class="bars">${bars(r.coverage.owner)}</div><div class="bars">${bars(r.coverage.country)}</div></div>`
      : checkBox("who", "Search GDELT once for every outlet covering this event, then show who owns them and where they are. About 0.1 MB.", "Find who is reporting")}
    <h3>All reports, newest first</h3>
    ${show.reports
      ? `<div class="tabs"><button class="on" data-srcf="">All ${um.length}${um.length < r.members.length ? ` <span class="muted">(${r.members.length} reports)</span>` : ""}</button><button data-srcf="core">Core</button><button data-srcf="disc">Discovered</button><button data-srcf="gdelt">GDELT</button><button data-srcf="head">Headline only</button></div>
    <ul class="srcs">${srcs}</ul>`
      : checkBox("reports", titleOnly(r)
          ? `Fetch the full text of ${Math.min(25, titleOnly(r))} headline-only reports (about ${(Math.min(25, titleOnly(r)) * 0.06).toFixed(1)} MB), then list all ${r.members.length}.`
          : `List all ${r.members.length} reports. They already have their text, so nothing is downloaded.`, "Load all reports")}
    ${r.related.length ? `<h3>Related events</h3><div class="list">${r.related.map(x => `<div class="li" data-ev="${esc(x.id)}" role="button" tabindex="0" style="cursor:pointer"><div class="lt">${esc(x.headline)}</div><div class="lm">${x.how ? `${esc(x.how[0].toUpperCase() + x.how.slice(1))} · ${esc(x.first === "this" ? x.mine : x.theirs)} first` : `shares ${esc(x.shared.join(", "))}`}</div></div>`).join("")}</div>` : ""}
    <h3>Key terms</h3><p class="small muted">${esc([...r.entities.slice(0, 10), ...r.terms.slice(0, 5)].join(", "))}</p>`;
}

/* ================= navigation ================= */
const NAV = [
  ["Monitor", [["overview", "HUB", "overview"], ["war", "War Room", "war"], ["commands", "Commands", "commands"], ["groups", "Groups", "groups"], ["handoffs", "Handoffs", "handoffs"], ["traces", "Traces and profiles", "trace"], ["briefshow", "Display", "brief"]]],
  ["Pages", null],
  ["Feeds", [["social", "Social", "social"], ["shows", "Shows", "wire"], ["radio", "Radio", "radio"], ["wire", "The Wire", "wire"], ["sources", "Sources", "sources"]]],
  ["Create", [["studio", "Studio", "studio"], ["dossiers", "Dossiers", "dossiers"], ["pubs", "Editorial", "brief"], ["maps", "Maps", "map"], ["graphics", "Graphics", "graphics"], ["library", "PROSE", "book"]]],
  ["Operations", [["devices", "Devices", "tablet"], ["log", "Log", "log"], ["tests", "Tests", "check"], ["settings", "Settings", "settings"]]],
];
const TITLES = {};
// Display settings (Settings, Display): how visible map marks are, and the sleep screen. Loaded at the start.
let DISP = { marks: 85, sleep: { on: true, mins: 15, key: true } };
// A map's marks: its own value on this device (its Layers slider), else the setting.
const marksOf = key => { try { const v = localStorage.getItem("piquet.marks:" + key); if (v) return +v; } catch (_) {} return DISP.marks; };
const marksApply = () => { document.documentElement.style.setProperty("--marks", (DISP.marks / 100).toFixed(2)); document.body.classList.toggle("textspill", !!DISP.textspill); };
let COUNTS = {};
// Flags by country name, and group badges: small, for recognising a place or a bloc at a glance.
let FLAGS = {};
const flag = c => FLAGS[c] ? `<img class="flag" src="/flags/${FLAGS[c]}.svg" alt="" title="${esc(c)}" loading="lazy" onerror="this.remove()">` : "";
const flagRow = (list, max = 3) => { const f = (list || []).filter(c => FLAGS[c]); return f.length ? `<span class="flags">${f.slice(0, max).map(flag).join("")}${f.length > max ? `<span class="fmore">+${f.length - max}</span>` : ""}</span>` : ""; };
const gbadge = (b, big) => !b ? "" : b.logo ? `<img class="gbadge${big ? " big" : ""}" src="${esc(b.logo)}" alt="">`
  : b.flag ? `<img class="gbadge flagb${big ? " big" : ""}" src="/flags/${esc(b.flag)}.svg" alt="">`
  : `<span class="gbadge${big ? " big" : ""}" style="--c:${esc(b.color || "#4A5568")}">${esc(b.text || "")}</span>`;
// Each page's badge: what is new since this device last visited or cleared it (Settings, Display turns a page's off).
// Visiting the page clears it; a tap on the badge clears it without opening the page; Clear all at the menu's foot.
let NOTES = {};
function navCount(k) {
  const x = NOTES[k]; if (!x) return "";
  return `<span class="cnt ${esc(x.cls || "")}" data-nclr="${esc(k)}" role="button" tabindex="0" title="${esc(x.title || "")}" aria-label="${esc(x.title || "")}">${n(x.n)}</span>`;
}
async function notesClear(pages) {
  try { const r = await post("/api/notes/clear", pages ? { pages } : {}); NOTES = r.notes || {}; buildNav(); } catch (_) {}
}
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-nclr]"); if (!b) return;
  e.preventDefault(); e.stopPropagation();
  notesClear(b.dataset.nclr === "*" ? null : [b.dataset.nclr]);
}, true);
function buildNav() {
  const v = view();
  let h = "";
  for (const [grp, items] of NAV) {
    // System and Settings are one console with one entry, Settings: it opens through whichever door this device has.
    const list = (items || MODS.map(m => [`mod=${m}`, (MODINFO[m] || [m])[0], "mod"]))
      .map(x => x[0] === "settings" && !accPage("settings") ? ["system", x[1], x[2]] : x).filter(([k]) => accPage(k));
    if (grp === "Operations") TITLES.system = TITLES.settings = [grp, "Settings"];
    if (!list.length) continue;
    // Each group in a box of its own: spaced apart in the side menu, a column of its own in the top menu.
    h += `<div class="navg"><div class="grp">${grp}</div>` + list.map(([k, t, ic]) => { TITLES[k] = [grp, t];
      return `<a href="#${k}" data-v="${k}" title="${esc(t)}">${ICON[ic] || ICON.mod}<span>${esc(t)}</span>${navCount(k)}</a>`; }).join("") + `</div>`;
  }
  if (Object.keys(NOTES).length > 1) h += `<div class="navclr"><button type="button" class="small ghost" data-nclr="*">Clear all</button></div>`;
  $("#nav").innerHTML = h;
  const cv = v === "system" ? "settings" : v;
  $$("#nav a").forEach(a => a.classList.toggle("cur", (a.dataset.v === "system" ? "settings" : a.dataset.v) === cv));
}
function setCrumb(v) { const t = TITLES[v] || ["", v]; $("#crumbg").textContent = t[0]; $("#crumb").textContent = t[1]; document.title = `${t[1]} · Piquet`; if (typeof navBack === "function") navBack(); }
function sideOpen(on) {
  // The top menu opens just under the top bar, however tall it is.
  if (on && document.body.classList.contains("navtop") && innerWidth > 860) { const t = $("header.top"); if (t) $("#side").style.top = Math.round(t.getBoundingClientRect().bottom + 4) + "px"; }
  else if (!document.body.classList.contains("navtop")) $("#side").style.top = "";
  $("#side").classList.toggle("on", on); $("#sidescrim").classList.toggle("on", on);
  // On a phone the menu slides over the page, and the page stays put behind it.
  if (innerWidth <= 860 && !$("#drawer").classList.contains("on")) document.body.classList.toggle("lock", !!on);
}
addEventListener("keydown", e => { if (e.key === "Escape" && $("#side").classList.contains("on")) sideOpen(false); });
// On a phone the top bar is one row: search and the rest of the buttons (⋯) open a row of their own.
$("#gsbtn").innerHTML = ICON.search; $("#morebtn").innerHTML = ICON.more;
$("#gsbtn").onclick = () => { const on = $(".bar").classList.toggle("searching"); $("#gsbtn").setAttribute("aria-expanded", on); if (on) $("#gq").focus(); };
$("#morebtn").onclick = () => { const on = $(".bar").classList.toggle("moreopen"); $("#morebtn").setAttribute("aria-expanded", on); };
$("#menubtn").innerHTML = ICON.menu + `<span class="menulbl">Pages</span>`; $("#menubtn").onclick = () => sideOpen(!$("#side").classList.contains("on"));
/* The menu, kept on this device: Side (the menu down the left, folded to its icons or open) or Top (a Pages button in
   the top bar that opens every page in columns, like a website's menu, and the page takes the whole width). */
const navPref = (k, d) => { try { return localStorage.getItem(k) || d; } catch (_) { return d; } };
function navApply() {
  const top = navPref("piquet.navmode", "side") === "top", col = !top && navPref("piquet.sidecol", "0") === "1";
  document.body.classList.toggle("navtop", top); document.body.classList.toggle("sidecol", col);
  $$("[data-navmode]").forEach(b => b.classList.toggle("on", (b.dataset.navmode === "top") === top));
  const f = $("#sidecolbtn"); if (f) { f.textContent = col ? "»" : "«"; f.title = col ? "Open the menu" : "Fold the menu to its icons"; f.setAttribute("aria-label", f.title); }
  sideOpen(false);
  if (typeof fixWin === "function") setTimeout(fixWin, 0);
  setTimeout(() => dispatchEvent(new Event("resize")), 200);
}
document.addEventListener("click", e => {
  const m = e.target.closest("[data-navmode]");
  if (m) { try { localStorage.setItem("piquet.navmode", m.dataset.navmode); } catch (_) {} navApply(); return; }
  if (e.target.closest("#sidecolbtn")) { try { localStorage.setItem("piquet.sidecol", navPref("piquet.sidecol", "0") === "1" ? "0" : "1"); } catch (_) {} navApply(); }
});
navApply();
$("#sidescrim").onclick = () => sideOpen(false);
$("#gsic").innerHTML = ICON.search; $("#refic").innerHTML = ICON.refresh; $("#repbtn").innerHTML = ICON.report;
$("#powbtn").innerHTML = ICON.power; $("#updic").innerHTML = ICON.update;
// Force quit in the header: a stop sign, apart from the power menu.
$("#killbtn").innerHTML = `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M8 2h8l6 6v8l-6 6H8l-6-6V8z" fill="none" stroke="currentColor" stroke-width="2"/><path d="M9 9l6 6M15 9l-6 6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;
$("#gq").addEventListener("keydown", e => { if (e.key !== "Enter") return;
  $("#q").value = $("#gq").value.trim(); OV.mine = false; $("#mine").classList.remove("on");
  if (view() !== "overview") location.hash = "#overview"; else loadOverview(true); });
const view = () => { const h = (location.hash.slice(1) || "overview").replace(/^brief$/, "overview"); if (h.startsWith("track=")) return "cip"; if (h.startsWith("trace=") || h.startsWith("profile=") || h === "fingerprints") return "traces"; if (h.startsWith("theater=") || h === "counts" || h.startsWith("counts=") || h === "wargfx") return "war"; if (h.startsWith("command=")) return "commands"; if (h.startsWith("group=")) return "groups"; if (h.startsWith("system=")) return "system"; if (h.startsWith("settings=")) return "settings"; return h.startsWith("event=") ? (drawerPrevHash || "#overview").slice(1) : h; };
async function route() {
  // An editor with unsaved changes saves once more, or asks, before the page changes (edit.js).
  if (typeof edGuard === "function" && !(await edGuard())) return;
  const h = location.hash;
  if (h.startsWith("#event=")) { if (!$("#v-" + (view().split("=")[0])).classList.contains("cur")) await showView(view()); openEvent(decodeURIComponent(h.slice(7))); return; }
  if (h.startsWith("#track=")) {
    const id = decodeURIComponent(h.slice(7));
    if (cpShown() && CM.d && $("#cpboard")) cmTrack(id); else { CM.pendingTrack = id; await showView("cip"); }
    return;
  }
  if ($("#drawer").classList.contains("on")) { $("#drawer").classList.remove("on"); $("#scrim").classList.remove("on"); document.body.classList.remove("lock"); }
  await showView(view());
}
async function showView(v) {
  if (v === "live") v = "overview";
  // A device locked to one page (Devices) opens that page whatever the address says.
  if (typeof ACC !== "undefined" && ACC && ACC.lock && v !== ACC.lock) { location.replace("#" + ACC.lock); v = ACC.lock; }
  if (v === "brief") v = "overview";
  // The brief as a page of its own (the Shift Desk's Brief button opens it in a window): the HUB's brief alone, no menu.
  let popB = null;
  if (v === "briefpop" || v.startsWith("briefpop=")) { popB = decodeURIComponent(v.split("=")[1] || ""); v = "overview"; document.body.classList.add("briefpop"); }
  // The CIP is folded into the HUB, in tabs: #cip opens the tab last picked, #cip=<tab> that tab. Its
  // Events list is gone, kept only for a device without the CIP.
  let hubT = popB !== null ? "brief" : accPage("cip") ? "dash" : "events";
  if (v === "cip" || v.startsWith("cip=")) {
    if (!accPage("cip")) { accBlocked("cip"); sideOpen(false); return; }
    const t = v.split("=")[1]; hubT = CIP_TABS.some(x => x[0] === t) ? t : "dash"; v = "overview";
  }
  const key = v.startsWith("mod=") ? "mod" : v.startsWith("view=") ? "view" : v.startsWith("briefshow=") ? "briefshow" : v.startsWith("maps=") ? "maps" : v.startsWith("graphics=") ? "graphics" : v;
  const known = ["maps", "graphics", "library", "overview", "cip", "war", "commands", "groups", "handoffs", "traces", "mod", "wire", "sources", "social", "shows", "radio", "log", "tests", "devices", "view", "dossiers", "studio", "pubs", "system", "settings", "briefshow"];
  if (!known.includes(key)) v = "overview";
  if (!accPage(v) && !(v === "overview" && (hubT === "dash" || CIP_TABS.some(x => x[0] === hubT)))) {
    // Opened at no page in particular: the first page this device has. Otherwise the plain line.
    const first = $("#nav a"); if (!location.hash && first) { location.replace(first.getAttribute("href")); return; }
    accBlocked(v); sideOpen(false); return;
  }
  $$(".view").forEach(s => s.classList.toggle("cur", s.id === "v-" + key));
  if (NOTES[key]) notesClear([key]);
  $$("#nav a").forEach(a => a.classList.toggle("cur", a.dataset.v === v || (key === "maps" && a.dataset.v === "maps") || (key === "graphics" && a.dataset.v === "graphics")));
  setCrumb(key === "maps" || key === "graphics" ? key : v); sideOpen(false); window.scrollTo(0, 0);
  pageLoadBegin(v.startsWith("mod=") ? v : key + (/^#(trace|profile)=/.test(location.hash) ? ":" + location.hash.slice(1, 6) : location.hash === "#fingerprints" ? ":fp" : ""));
  vstateBegin(key);
  let failed = null;
  try {
    if (v === "overview") await hubTab(accPage("overview") || hubT !== "events" ? hubT : "dash", popB);
    else if (v === "war") await loadWar();
    else if (v === "commands") await loadCommands();
    else if (v === "groups") await loadGroups();
    else if (v === "handoffs") await loadHandoffs();
    else if (v === "traces") await loadTraces();
    else if (v.startsWith("mod=")) await loadModule(v.slice(4));
    else if (v === "wire") await loadWire();
    else if (v === "social") await loadSocial();
    else if (v === "shows") await loadShows();
    else if (v === "radio") await loadRadio();
    else if (v === "sources") await loadSources();
    else if (v === "log") await loadLog();
    else if (v === "tests") await loadTests();
    else if (v === "devices") await loadDevices();
    else if (key === "view") await loadView(v.split("=")[1] || "");
    else if (key === "briefshow") await loadBriefShow();
    else if (v === "dossiers") { if (DS.keep) DS.keep = false; else await loadDossiers(); }
    else if (v === "studio") await loadStudio();
    else if (v === "pubs") await loadPubs();
    else if (key === "maps") await loadMaps();
    else if (key === "graphics") await loadGraphics();
    else if (v === "library") await loadLibrary();
    else if (v === "system" || v === "settings") await consOpen(v);
  } catch (e) { failed = e; }
  // A failed page keeps what it showed, marked stale with Retry; an empty one says so (a11y.js).
  vstateEnd(key, failed);
  if (typeof dashMark === "function") dashMark(v);
  pageLoadReady();
  a11yRouteDone(key);
  stickBack(key);
  codeBtn(key); if (typeof scrBtn === "function") scrBtn(key);
  if (typeof consGear === "function") consGear(key);
  arrShown();
}
addEventListener("hashchange", route);
// How this was made: the code map, read from intel.py itself, opened at the parts behind the page it is opened from.
const CODE_OF = { brief: ["briefs", "analysis", "your AO"], overview: ["analysis", "hot topics", "the reader's priorities"], cip: ["S2 Underground CIP"], war: ["War Room", "deployments"], commands: ["combatant commands", "deployments"],
  groups: ["groups"], handoffs: ["handoff reports"], traces: ["story traces", "profiles"], wire: ["The Wire"], sources: ["source registry", "the reader's own sources", "feeds", "crawling", "GDELT"],
  social: ["social accounts"], shows: ["shows"], radio: ["radio"], log: ["activity log", "live activity"], tests: ["test runs", "program checks"], dossiers: ["notifications", "briefs"], pubs: ["publications", "accounts for posting"],
  system: ["data use", "running as a service", "system", "purge"], settings: ["Settings", "profile", "network log"], mod: ["opt-in modules", "politics", "elections", "calendar"] };
const CODE = { d: null, want: [] };
function codeBtn(v) { const h = $(`#v-${v} .vhead`); if (!h || h.querySelector(".codebtn")) return;
  h.insertAdjacentHTML("beforeend", `<button type="button" class="ghost small codebtn" data-code="${esc(v)}">How this was made</button>`); }
document.addEventListener("click", e => { const b = e.target.closest("[data-code]"); if (b && !ARR.on) codeOpen(CODE_OF[b.dataset.code] || []); });
async function codeOpen(want = []) { CODE.want = want; $("#codeq").value = ""; if (!$("#codedlg").open) $("#codedlg").showModal();
  if (!CODE.d) { $("#codeb").innerHTML = `${loaderHtml()}`; try { CODE.d = await api("/api/codemap"); } catch (e) { $("#codeb").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; } }
  codeDraw(); }
function codeDraw() { const q = $("#codeq").value.trim().toLowerCase(), W = CODE.want.map(x => x.toLowerCase());
  const hit = x => W.some(w => x.name.toLowerCase().startsWith(w));
  const rows = CODE.d.sections.filter(x => !q || `${x.name} ${x.about} ${x.sites.join(" ")} ${x.settings.join(" ")} ${x.functions.join(" ")}`.toLowerCase().includes(q))
    .sort((a, b) => (q ? 0 : hit(b) - hit(a)) || CODE.d.sections.indexOf(a) - CODE.d.sections.indexOf(b));
  $("#codeb").innerHTML = `<p class="small muted">intel.py and piquet/ at ${esc(CODE.d.commit)} · docs/CODEMAP.md</p>` + rows.map(x => `<details${!q && hit(x) ? " open" : ""}><summary><b>${esc(x.name)}</b> <small class="muted">${esc(x.file)} · lines ${x.start}–${x.end}</small></summary>
    ${x.about ? `<p class="small">${esc(x.about)}</p>` : ""}<dl class="codedl small">${x.sends.length ? `<dt>Sends</dt><dd>${esc(x.sends.join(", "))}</dd>` : ""}${x.sites.length ? `<dt>Sites</dt><dd class="mono">${esc(x.sites.join(", "))}</dd>` : ""}
    ${x.settings.length ? `<dt>Settings</dt><dd class="mono">${esc(x.settings.join(", "))}</dd>` : ""}<dt>Functions</dt><dd class="mono">${esc(x.functions.join(", ")) || "–"}</dd></dl></details>`).join("") || `<p class="small muted">Nothing matches</p>`; }
$("#codeq").addEventListener("input", () => CODE.d && codeDraw());
$("#codex").onclick = () => $("#codedlg").close();
// Each page keeps its last tab and filter words in this browser, and gets them back when opened again.
const STICK = (() => { try { return JSON.parse(localStorage.getItem("piquet.stick") || "{}"); } catch (_) { return {}; } })();
const STICK_NOT = ["tq", "lkq", "bdaq", "gq"];   // boxes that start something rather than filter
function stickSave() { try { localStorage.setItem("piquet.stick", JSON.stringify(STICK)); } catch (_) {} }
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest(".view .tabstrip button"); if (!b || !e.isTrusted) return;
  const a = [...b.attributes].find(x => x.name.startsWith("data-") && x.name !== "data-wtab"); if (!a) return;
  (STICK[b.closest(".view").id] ||= {}).tab = [a.name, a.value]; stickSave(); }, true);   // before the tab redraws its strip
document.addEventListener("input", e => { const t = e.target; if (!e.isTrusted || !t.matches || !t.matches(".view input[type=search][id]") || STICK_NOT.includes(t.id)) return;
  const S = (STICK[t.closest(".view").id] ||= {}); S.q = { ...S.q, [t.id]: t.value }; stickSave(); });
function stickBack(v) { const S = STICK["v-" + v], box = $("#v-" + v); if (!S || !box) return;
  Object.entries(S.q || {}).forEach(([id, q]) => { const t = box.querySelector("#" + CSS.escape(id)); if (t && q && !t.value) { t.value = q; t.dispatchEvent(new Event("input", { bubbles: true })); } });
  if (S.tab) { const b = box.querySelector(`.tabstrip button[${S.tab[0]}="${CSS.escape(S.tab[1])}"]`); if (b && !b.classList.contains("cur")) b.click(); } }
// A page opened from another (a trace, a profile, a theater, an event or group) shows a way back to the page
// it belongs to in the top bar, so the side menu is never needed to get back.
// A trace or a profile sits in a window that fits the screen: its head and tabs stay put and only what is
// under them scrolls, inside the window.
// The War Room and Commands sit in one too: the page never scrolls, only the window does, and a theater or
// command opens as a popup inside the window.
const FIXWIN = /^#(trace|profile|war|theater|counts|commands|command|groups|group|mod=politics|maps|graphics|wargfx|system|settings)(=|$)/;
// The reading pages too: each is wrapped into the shell after it draws (autoShell).
const SHELLV = ["brief", "overview", "cip", "groups", "handoffs", "social", "shows", "radio", "wire", "mod", "dossiers", "pubs", "sources", "log", "tests"];
function fixWin() { const h = location.hash, on = FIXWIN.test(h) || SHELLV.includes(view().split("=")[0]); document.body.classList.toggle("fixwin", on);
  document.body.classList.toggle("fwtr", /^#(trace|profile)=/.test(h));
  $$("main .view").forEach(v => v.classList.toggle("fwv", on && v.classList.contains("cur") && v.id !== "v-traces"));
  if (on) { const v = $("main .view.cur") || $("#v-traces"); let top = 0;
    if (v.offsetParent) for (let e = v; e; e = e.offsetParent) top += e.offsetTop;
    else { const m = $("main"); for (let e = m; e; e = e.offsetParent) top += e.offsetTop; top += parseFloat(getComputedStyle(m).paddingTop || 0); }
    document.documentElement.style.setProperty("--vtop", Math.ceil(top + 12) + "px");
    autoShell($("main .view.cur")); } }
// A window's content split into tabs by its headings (sel), one shown at a time; a box drawn later (deployments,
// a calendar) is its own tab by its data-tab. What came before the first heading is the Overview. The tab picked
// is kept per window (key) while the app is open.
const WINTAB = {};
function winTabs(body, sel, key, at = body) {
  const secs = []; let cur = null;
  const label = el => { const c = el.cloneNode(true); c.querySelectorAll(".muted, .faint, .badge").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim() || "More"; };
  [...body.childNodes].forEach(node => {
    const el = node.nodeType === 1 ? node : null, lab = el && (el.matches(sel) ? label(el) : el.dataset.tab || "");
    if (lab || !cur) { cur = document.createElement("div"); cur.className = "wsec"; cur.dataset.tab = lab || "Overview"; secs.push(cur); }
    cur.appendChild(node);
  });
  const keep = secs.filter(x => x.children.length);
  body.replaceChildren(...keep);
  if (keep.length < 2) return;
  // A section's heading that only repeats its tab's name is left out; one with more to say (a line beside it) stays.
  keep.forEach(x => { const h = x.firstElementChild; if (h && h.matches(sel) && !h.querySelector(".muted, .faint, .badge, button, a")) h.classList.add("wsech"); });
  // A card menu: small cards that wrap, never folded into a picker (fit.js leaves .cards alone).
  const strip = document.createElement("div"); strip.className = "tabstrip wptabs cards"; strip.setAttribute("aria-label", "Sections");
  const show = t => { keep.forEach(x => { x.hidden = x.dataset.tab !== t; }); strip.querySelectorAll("button").forEach(b => b.classList.toggle("cur", b.dataset.wt === t)); WINTAB[key] = t; body.scrollTop = 0; if (typeof fitSoon === "function") fitSoon(); };
  const holds = x => [...new Set([...x.querySelectorAll("h3, h4")].filter(h => !h.closest(".tabstrip, dialog")).map(label))].filter(l => l !== x.dataset.tab).slice(0, 4).join(" · ");
  strip.innerHTML = keep.map(x => `<button type="button" data-wt="${esc(x.dataset.tab)}" data-cmh="${esc(holds(x))}">${esc(x.dataset.tab)}</button>`).join("");
  strip.querySelectorAll("button").forEach(b => b.onclick = () => show(b.dataset.wt));
  at.before(strip);
  show(keep.some(x => x.dataset.tab === WINTAB[key]) ? WINTAB[key] : keep[0].dataset.tab);
}
// A page's shell: its head, its filters folded behind Filters (how many are on shown while folded, and left open
// or folded as it was when the page redraws), and its window. pageTabs then splits the window by its h2s.
const PFOPEN = {};
const pageFilters = (key, html, on = 0) => `<details class="pfil" data-pf="${esc(key)}"${PFOPEN[key] ? " open" : ""}><summary>Filters${on ? ` <span class="badge">${on} on</span>` : ""}</summary><div class="pfilb">${html}</div></details>`;
document.addEventListener("toggle", e => { const d = e.target; if (d.classList && d.classList.contains("pfil")) PFOPEN[d.dataset.pf] = d.open; }, true);
const winOpen = () => `<div class="fwin"><div class="fwscroll">`, winClose = () => `</div></div>`;
// A reading page in the shell: its head, and a tab row or filters right under it, stay put; a box of filters
// folds behind Filters; the rest goes into the window, as tabs when the page has 2 to 9 main headings. What the
// page adds later at its top level goes into the window too.
function autoShell(v) {
  if (!v || v.id === "v-overview" || !v.classList.contains("cur") || !document.body.classList.contains("fixwin")) return;
  const fw0 = v.querySelector(":scope > .fwin");
  if (fw0) { const w = fw0.firstElementChild; let x = fw0.nextSibling; while (x) { const nx = x.nextSibling; w.appendChild(x); x = nx; } return; }
  const head = v.querySelector(":scope > .vhead"); if (!head) return;
  let at = head.nextElementSibling;
  while (at && at.matches(".tabstrip, .tabpick, .pfil, .morefilters, .depfil, .toolbar")) {
    if (at.matches(".morefilters")) { const d = document.createElement("details"); d.className = "pfil"; d.dataset.pf = v.id; d.open = !!PFOPEN[v.id];
      d.innerHTML = "<summary>Filters</summary>"; const b = document.createElement("div"); b.className = "pfilb"; d.appendChild(b); at.before(d); b.appendChild(at); at = d; }
    at = at.nextElementSibling; }
  if (!at) return;
  const fw = document.createElement("div"); fw.className = "fwin"; const w = document.createElement("div"); w.className = "fwscroll"; fw.appendChild(w);
  at.before(fw); let x = fw.nextSibling; while (x) { const nx = x.nextSibling; w.appendChild(x); x = nx; }
  // A save bar stays under the window, always in reach.
  w.querySelectorAll(":scope > .savebar").forEach(b => fw.after(b));
  // Its sections become cards on show (controls.js foldView), never tabs.
}
SHELLV.forEach(k => { const v = document.getElementById("v-" + k); if (v) new MutationObserver(() => autoShell(v)).observe(v, { childList: true }); });
addEventListener("hashchange", () => setTimeout(() => autoShell($("main .view.cur")), 0));
function pageTabs(root, key) { fixWin(); const w = root.querySelector(".fwin > .fwscroll"); if (w) winTabs(w, "h2", key, w.parentElement); }
// A popup inside a page's window: its name, a close that goes back to the page (to), its sections as tabs.
function winPop(title, html, to, key, sel = "h2, h3") {
  const box = document.createElement("div"); box.className = "wpop"; box.setAttribute("role", "dialog"); box.setAttribute("aria-label", title);
  box.innerHTML = `<div class="wphead"><b>${esc(title)}</b><span class="spacer"></span><button type="button" class="ghost" data-wpclose aria-label="Close">✕</button></div><div class="wpbody">${html}</div>`;
  box.querySelector("[data-wpclose]").onclick = () => { location.hash = to; };
  winTabs(box.querySelector(".wpbody"), sel, key);
  // With tabs, the tabs take the title's row (its name is already in the page's picker and the window's label), beside ✕.
  const strip = box.querySelector(":scope > .tabstrip:not(.cards)"), head = box.querySelector(".wphead");
  if (strip) { head.classList.add("wptabbed"); head.querySelector("b").classList.add("sr"); head.insertBefore(strip, head.querySelector(".spacer")); head.querySelector(".spacer").remove(); }
  return box;
}
document.addEventListener("keydown", e => { if (e.key !== "Escape" || document.querySelector("dialog[open], #drawer.on")) return; const c = document.querySelector("main .view.cur .wpop [data-wpclose]"); if (c) c.click(); });
new MutationObserver(() => fixWin()).observe($("#v-traces"), { childList: true });
new ResizeObserver(() => fixWin()).observe($("header.top"));
function fwWrap(root) { const head = root.querySelector(":scope > .vhead"); if (!head || root.querySelector(":scope > .fwscroll")) return;
  const w = document.createElement("div"); w.className = "fwscroll"; while (head.nextSibling) w.appendChild(head.nextSibling); root.appendChild(w); }
addEventListener("resize", fixWin);
function navBack() { fixWin(); const h = location.hash, b = $("#navback"), m = h.match(/^#(trace|profile|theater|counts|event|group)=/);
  if (!m) { b.hidden = true; return; }
  const to = m[1] === "event" ? (drawerPrevHash || "#overview") : "#" + view();
  const t = TITLES[to.slice(1).split("=")[0]] || ["", ""]; b.textContent = "← " + (t[1] ? "Back to " + t[1] : "Back"); b.hidden = false;
  b.onclick = () => { location.hash = to; }; }
addEventListener("hashchange", navBack);  // and once at start (start.js)
// Every popup has a plain way back at its top left; Esc closes it too. A full-window one goes back through
// its own Done, so whatever Done saves is saved.
const DLG_DONE = { edstudio: "#eddone", bddlg: "#bdx", tourdlg: "#tourskip", pxstudio: "#pxscancel" };
// While any popup, drawer or editorial mode is open, the page behind is pinned where it was, so scrolling the
// popup never moves it (overflow alone does not hold an iPad's page still). Each opening counts; the last to
// close lets the page go, at the same place.
const PIN = { n: 0, y: 0 };
function pinPage(on) { const b = document.body, h = document.documentElement;
  // The top bar and the side menu stick to the top while the page scrolls; pinning moves the page up by its scroll,
  // which took them along off the screen (half the top bar and its IP reputation ring gone on a phone
  // with a popup or the menu open). They are held where they were.
  const held = [$("header.top"), $("#side")].filter(Boolean);
  if (on) { if (PIN.n++ === 0) { PIN.y = scrollY; const was = held.map(e => e.getBoundingClientRect().top);
      h.classList.add("pinned"); Object.assign(b.style, { position: "fixed", top: -PIN.y + "px", left: "0", right: "0", width: "100%" });
      held.forEach((e, i) => { const d = was[i] - e.getBoundingClientRect().top; e.style.translate = Math.abs(d) > 0.5 ? `0 ${d}px` : ""; }); } return; }
  if (PIN.n > 0 && --PIN.n === 0) { h.classList.remove("pinned"); Object.assign(b.style, { position: "", top: "", left: "", right: "", width: "" }); held.forEach(e => { e.style.translate = ""; }); scrollTo(0, PIN.y); } }
(function () { const sm = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function () { try { dlgBack(this); } catch (e) {}
    const was = this.open, r = sm.apply(this, arguments);
    if (!was && !this._pinned) { this._pinned = true; pinPage(true); this.addEventListener("close", () => { if (this._pinned) { this._pinned = false; pinPage(false); } }, { once: true }); }
    return r; }; })();
// The drawers (an event, Live activity) and the phone's menu say so with body.lock; that pins the page too.
(function () { let on = false; new MutationObserver(() => { const now = document.body.classList.contains("lock"); if (now !== on) { on = now; pinPage(now); } })
  .observe(document.body, { attributes: true, attributeFilter: ["class"] }); })();
function dlgBack(d) { if (d.querySelector(".dlgback")) return;
  const b = document.createElement("button"); b.type = "button"; b.className = "ghost dlgback";
  const step = d.querySelector("#trback, #tourback"); b.textContent = step ? "✕ Close" : "← Back"; b.setAttribute("aria-label", step ? "Close" : "Back");
  b.onclick = () => { const done = DLG_DONE[d.id] && d.querySelector(DLG_DONE[d.id]); if (done) done.click(); else d.close(); };
  const head = d.querySelector(".dlg-h, .edtop, .bdtop, header");
  if (head) head.insertBefore(b, head.firstChild); else { const bar = document.createElement("div"); bar.className = "dlgbar"; bar.appendChild(b); d.insertBefore(bar, d.firstChild); } }

// A card menu's popout: one dialog sized to what it holds (a table as wide as it needs, up to the screen), ← Back and ✕.
function cardPop(title, html, id = "cardpop") {
  let dlg = document.getElementById(id);
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = id; dlg.className = "cardpop"; document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); }); }
  dlg.setAttribute("aria-label", title);
  dlg.innerHTML = `<div class="dlg-h"><h2>${esc(title)}</h2><span class="spacer"></span><button type="button" class="ghost" data-close aria-label="Close">✕</button></div><div class="dlg-b"></div>`;
  dlg.querySelector(".dlg-b").innerHTML = html;
  if (!dlg.open) dlg.showModal();
  if (typeof fitSoon === "function") fitSoon();
  return dlg;
}

/* ================= HUB tabs ================= */
// The HUB in tabs: the CIP's Shift Desk, Board, Sectors and Map each a
// tab of its own in the page head, then the Brief; the Events list only for a device that may not open the CIP. The
// address says which (#cip=<tab>); plain #cip opens the tab last picked on this device.
const HUB = { tab: "desk" };
const cpShown = () => $("#v-overview").classList.contains("cur") && HUB.tab !== "events" && HUB.tab !== "brief";
function hubStrip() {
  const tabs = [...(accPage("cip") ? CIP_TABS : [["events", "Events"]]), ...(accPage("overview") ? [["brief", "Brief"]] : [])], el = $("#hubtabs");
  el.hidden = tabs.length < 2 || document.body.classList.contains("briefpop");
  // With the tabs on show they name the page (the top bar says HUB already); alone, the name shows.
  $("#hubh1").classList.toggle("sr", !el.hidden);
  el.innerHTML = tabs.map(([k, l]) => `<button type="button" role="tab" data-hubtab="${k}" aria-selected="${HUB.tab === k}" class="${HUB.tab === k ? "cur" : ""}">${l}</button>`).join("");
}
async function hubTab(t, briefId) {
  // "dash" (plain #cip) is the CIP tab last picked here.
  if (t === "dash") t = CM.page;
  const cip = CIP_TABS.some(x => x[0] === t);
  if (cip) { CM.page = t; try { localStorage.setItem("piquet.cippage", t); } catch (_) {} }
  HUB.tab = t;
  hubStrip();
  $$("#v-overview > .hubev").forEach(x => { x.hidden = t !== "events" && !(t === "brief" && x.id === "hubbrief"); });
  $("#v-cip").hidden = !cip;
  const sc = document.querySelector("#v-overview > .hubcip"); if (sc) sc.scrollTop = 0;
  if (typeof hdFold === "function") hdFold(false);
  if (t === "brief") { document.title = "Brief · Piquet"; await loadBriefList(briefId || undefined); return; }
  const want = t === "events" ? "#overview" : "#cip=" + t;
  if (!/^#(track|event)=/.test(location.hash) && location.hash !== want) history.replaceState(null, "", want);
  if (t === "events") { await loadOverview(true); loadBriefList().catch(() => {}); return; }
  CM.sel = null;
  if (CM.d) cpRender(); else await loadCip();
  cpShowTab();
}
document.addEventListener("click", e => { const b = e.target.closest("[data-hubtab]"); if (b) hubTab(b.dataset.hubtab); });

/* ================= overview ================= */
const OV = { lvl: 3, mine: false, cats: new Set(), offset: 0, data: null };
let ovTimer;
function ovParams(extra = {}) {
  const p = new URLSearchParams({ hours: $("#hours").value, lvl: OV.lvl, reg: $("#reg").value, mins: $("#mins").value,
    sort: $("#sort").value, q: $("#q").value.trim(), topic: $("#top").value, grp: $("#grp").value, cats: [...OV.cats].join(","),
    wire: $("#wonly").checked ? 1 : 0, mysrc: $("#mysrc1").checked ? 1 : 0, mine: OV.mine ? 1 : 0, limit: 18, ...extra });
  return p.toString();
}
async function loadOverview(reset = false) {
  if (reset) OV.offset = 0;
  const d = await api("/api/picture?" + ovParams({ offset: OV.offset }));
  if (OV.offset === 0) OV.data = d; else OV.data.clusters.push(...d.clusters);
  OV.gen = d.generated;
  const k = d.kpi;
  $("#okpi").innerHTML = `
    <div class="kpi"><b>${n(k.events)}</b><span>events in window</span></div>
    <button class="kpi FLASH${OV.lvl === 0 ? " on" : ""}" data-kl="0"><b>${n(k.flash)}</b><span>Flash</span></button>
    <button class="kpi IMMEDIATE${OV.lvl === 1 ? " on" : ""}" data-kl="1"><b>${n(k.immediate)}</b><span>Immediate</span></button>
    <button class="kpi PRIORITY${OV.lvl === 2 ? " on" : ""}" data-kl="2"><b>${n(k.priority)}</b><span>Priority</span></button>
    <div class="kpi"><b>${n(k.sources)}</b><span>outlets reporting</span></div>
    <div class="kpi"><b>${n(k.recent)}</b><span>reports, last 6h</span></div>`;
  if ($("#grp").options.length < 2 && META && META.groups) $("#grp").innerHTML = `<option value="">All groups</option>` + META.groups.map(g => `<option value="${esc(g.id)}">${esc(g.name)}</option>`).join("");
  const regs = Object.keys(d.facets.regions).sort(), curR = $("#reg").value;
  $("#reg").innerHTML = `<option value="">All regions</option>` + regs.map(x => `<option${x === curR ? " selected" : ""}>${esc(x)}</option>`).join("");
  $("#cats").innerHTML = Object.entries(d.facets.cats).sort((a, b) => b[1] - a[1]).map(([c, v]) =>
    `<button class="${OV.cats.has(c) ? "on" : ""}" data-cat="${esc(c)}" aria-pressed="${OV.cats.has(c)}">${esc(c)} <span class="muted">${v}</span></button>`).join("");
  const act = [OV.cats.size, $("#reg").value, $("#grp").value, $("#mins").value !== "2", $("#top").value, $("#wonly").checked, $("#mysrc1").checked, $("#hours").value !== "24"].filter(Boolean).length;
  $("#mf").textContent = act ? `More filters (${act})` : "More filters";
  ovFilters();
  ovCal();
  $("#ocount").textContent = `${n(d.total)} matching events` + (d.generated ? `, updated ${ago(d.generated)}` : "") + (OV.mine ? ". Showing only events tied to your settings." : "");
  if (!d.kpi.events) { $("#ogrid").innerHTML = `<div class="empty">No events yet. Open Refresh and pick Refresh everything. The first run takes several minutes.</div>`; return; }
  if (!OV.data.clusters.length) { $("#ogrid").innerHTML = `<div class="empty">Nothing matches these filters. Try a longer window, set Sources to Any or turn off For me.</div>`; return; }
  $("#ogrid").innerHTML = OV.data.clusters.map(card).join("") + (OV.data.clusters.length < d.total ? `<button class="more" id="omore" style="grid-column:1/-1">Show more (${n(d.total - OV.data.clusters.length)} left)</button>` : "");
  loadHot();
}
// every filter narrowing the events, each removable on its own.
function ovFilters() {
  const sel = id => $(id).selectedOptions[0] ? $(id).selectedOptions[0].text : $(id).value, q = $("#q").value.trim();
  const lv = { 0: "Flash", 1: "Immediate+", 2: "Priority+" }[OV.lvl];
  filterSummary($("#ofsum"), null, null, [
    q && { label: `Search: “${q}”`, clear: () => { $("#q").value = ""; } },
    lv && { label: lv, clear: () => { OV.lvl = 3; syncSeg(); } },
    OV.mine && { label: "For me", clear: () => { OV.mine = false; $("#mine").classList.remove("on"); $("#mine").setAttribute("aria-pressed", "false"); } },
    $("#hours").value !== "24" && { label: `Last ${sel("#hours")}`, clear: () => { $("#hours").value = "24"; } },
    $("#reg").value && { label: $("#reg").value, clear: () => { $("#reg").value = ""; } },
    $("#mins").value !== "2" && { label: `Sources: ${sel("#mins")}`, clear: () => { $("#mins").value = "2"; } },
    $("#top").value && { label: `Topic: ${$("#top").value}`, clear: () => { $("#top").value = ""; } },
    $("#grp").value && { label: `Group: ${sel("#grp")}`, clear: () => { $("#grp").value = ""; } },
    $("#wonly").checked && { label: "Carried by The Wire", clear: () => { $("#wonly").checked = false; } },
    $("#mysrc1").checked && { label: "Only my sources", clear: () => { $("#mysrc1").checked = false; } },
    ...[...OV.cats].map(c => ({ label: c, clear: () => OV.cats.delete(c) }))], () => loadOverview(true));
}
// Coming up on the Overview, drawn once and kept while the events reload.
function ovCal() { const c = $("#ovcal"); if (!c) return; ovPlace(); if (!c.querySelector(".calbox")) { c.innerHTML = calBox("all", "", true); calFill(c); } }
async function loadHot() {
  const hot = await api("/api/hot");
  $("#ohot").innerHTML = hot.slice(0, 18).map(hotChip).join("");
}
function hotChip(h) {
  const tr = h.trend == null ? "" : h.trend >= 1.3 ? `<span class="trend-up">▲ ${h.trend}x</span>` : h.trend <= .7 ? `<span class="trend-down">▼ ${h.trend}x</span>` : "";
  return `<button class="hot" data-hot="${esc(h.name)}" title="${esc(h.events + " events, " + h.sources + " outlets, " + h.recent + " reports in 6 hours")}">
    <div class="hn"><span class="dot ${h.level}"></span>${esc(h.name)}${h.watched ? ' <span class="badge">watched</span>' : ""}</div>
    <div class="hs"><span>${h.events} ev</span><span>${h.sources} src</span>${tr}${h.hist && h.hist.length > 2 ? spark(h.hist, 50, 14) : ""}</div></button>`;
}
document.addEventListener("click", e => {
  const h = e.target.closest("[data-hot]"); if (!h) return;
  $("#q").value = h.dataset.hot; OV.mine = false; $("#mine").classList.remove("on");
  if (view() !== "overview") location.hash = "#overview"; else loadOverview(true);
});
$("#okpi").addEventListener("click", e => { const b = e.target.closest("[data-kl]"); if (!b) return;
  const l = +b.dataset.kl; OV.lvl = OV.lvl === l ? 3 : l; syncSeg(); loadOverview(true); });
function syncSeg() { $$("#lvlseg button").forEach(b => b.classList.toggle("on", +b.dataset.l === OV.lvl)); }
$("#lvlseg").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; OV.lvl = +b.dataset.l; syncSeg(); loadOverview(true); });
$("#mine").onclick = () => {
  if (!PROF || !(PROF.city || PROF.state || (PROF.priorities || []).length || (PROF.regions || []).length)) { toast("Set your location and priorities in Settings first"); openSettings(); return; }
  OV.mine = !OV.mine; $("#mine").classList.toggle("on", OV.mine); $("#mine").setAttribute("aria-pressed", OV.mine); loadOverview(true);
};
$("#mf").onclick = () => { const on = !$("#mfp").classList.contains("on"); $("#mfp").classList.toggle("on", on); $("#mf").setAttribute("aria-expanded", on); if (on) loadTopics(); };
$("#q").addEventListener("input", () => { clearTimeout(ovTimer); ovTimer = setTimeout(() => loadOverview(true), 250); });
["#sort", "#hours", "#reg", "#grp", "#mins", "#top", "#wonly", "#mysrc1"].forEach(s => $(s).addEventListener("change", () => loadOverview(true)));
$("#cats").addEventListener("click", e => { const b = e.target.closest("[data-cat]"); if (!b) return;
  const c = b.dataset.cat; OV.cats.has(c) ? OV.cats.delete(c) : OV.cats.add(c); loadOverview(true); });
$("#ogrid").addEventListener("click", e => { if (e.target.id === "omore") { OV.offset = OV.data.clusters.length; loadOverview(); } });
async function loadTopics() {
  const list = await api("/api/topics"); const cur = $("#top").value;
  $("#top").innerHTML = `<option value="">All topics</option>` + list.map(t => `<option${t.name === cur ? " selected" : ""}>${esc(t.name)}</option>`).join("");
  $("#wt").innerHTML = list.length ? `<div class="small muted" style="margin-bottom:4px">Watched topics, crawled every hour</div><div class="chips">${list.map(t =>
    `<span class="badge" title="${esc(t.terms.join(", "))}">${esc(t.name)}${t.new !== undefined ? ` · ${t.new} new` : ""}${t.removable ? ` <a href="#" data-unwatch="${esc(t.name)}" aria-label="Stop watching ${esc(t.name)}">✕</a>` : ""}</span>`).join("")}</div>` : "";
}
$("#wt").addEventListener("click", async e => { const a = e.target.closest("[data-unwatch]"); if (!a) return; e.preventDefault();
  await api(`/api/topic?remove=${encodeURIComponent(a.dataset.unwatch)}`, { method: "POST" }); toast(`Stopped watching ${a.dataset.unwatch}`); loadTopics(); });
// The stopped and paused notices sit in the top bar as small buttons that resume, following the old bars' state.
(function () { const sync = () => { const st = $("#standbybar"), pa = $("#pausebar");
    if (st) $("#standbypill").hidden = st.hidden; if (pa) $("#pausepill").hidden = pa.hidden || !st.hidden; };
  ["#standbybar", "#pausebar"].forEach(id => { const el = $(id); if (el) new MutationObserver(sync).observe(el, { attributes: true, attributeFilter: ["hidden"] }); });
  sync(); })();

/* ----- The time: the clock beside the logo (24-hour time over the date, in Piquet's time zone), and every clock and
   hour label on the maps, each in its own zone, kept current. ----- */
const TZ_MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
let TZ_HOME = "";
function tzParts(d, opt) {
  const p = {}; try { new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "numeric", year: "2-digit", hourCycle: "h23", ...opt }).formatToParts(d).forEach(x => { p[x.type] = x.value; }); } catch (_) { return null; }
  return { t: `${p.hour}${p.minute}`, d: `${p.day}${TZ_MON[+p.month - 1]}${p.year}` };
}
// The time in a zone ({timeZone}) or at an offset from UTC in minutes.
function tzAt(zone, off) {
  if (zone) return tzParts(new Date(), { timeZone: zone });
  const d = new Date(Date.now() + off * 60000); return tzParts(d, { timeZone: "UTC" });
}
function tzTick() {
  const h = tzAt(TZ_HOME || undefined, 0) || tzParts(new Date(), {});
  document.querySelectorAll(".hclock").forEach(c => { c.querySelector(".hct").textContent = h.t; c.querySelector(".hcd").textContent = h.d; c.title = `${TZ_HOME || "This device's time zone"}`; });
  document.querySelectorAll("[data-utcoff]").forEach(x => { const t = tzAt("", +x.dataset.utcoff); const o = +x.dataset.utcoff / 60; x.textContent = `UTC${o >= 0 ? "+" : ""}${o} ${t.t} ${t.d}`; });
  document.querySelectorAll("[data-tzc]").forEach(x => { const t = tzAt(x.dataset.tzc, 0); if (t) x.querySelector("b").textContent = `${t.t} ${t.d}`; });
}
setInterval(tzTick, 15000);
setInterval(() => { if (!document.hidden) iprLoad(); }, 10 * 60000);
document.addEventListener("DOMContentLoaded", () => setTimeout(iprLoad, 4000));
document.addEventListener("DOMContentLoaded", tzTick);
// A map's clocks: one per country on it, in its own zone, with UTC.
function tzStrip(clocks) {
  const cs = [...(clocks || []), { name: "UTC", tz: "UTC" }];
  return `<div class="tzstrip" aria-label="Local time">${cs.map(c => `<span data-tzc="${esc(c.tz)}" title="${esc(c.tz)}">${esc(c.name)} <b></b></span>`).join("")}</div>`;
}
