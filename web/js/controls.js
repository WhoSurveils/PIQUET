/* ================= status, update menu ================= */
let lastGen = null, build = null;
// The top bar's icons: each opens its page, and a badge counts what is there. A dot marks what is new
// since you last opened that page on this device.
const TRAYSEEN = (() => { try { return JSON.parse(localStorage.getItem("piquet-tray") || "{}"); } catch (_) { return {}; } })();
function traySeen(k, v) { TRAYSEEN[k] = v; try { localStorage.setItem("piquet-tray", JSON.stringify(TRAYSEEN)); } catch (_) {} }
function drawTray(s) {
  const t = s.tray || {}, c = s.counts || {}, d = s.data || {}, box = $("#tray"); if (!box) return;
  const alerts = (c.flash || 0) + (c.immediate || 0);
  const items = [
    { k: "bw", go: "system", ic: ICON.gauge, txt: rateTxt(t.rate || 0), badge: d.over || t.blocked ? "!" : "", tone: "flash",
      title: `Now ${rateTxt(t.rate || 0)}. Today ${t.day_gb ?? 0} GB, this month ${d.month_gb ?? 0}${d.budget_gb ? ` of ${d.budget_gb}` : ""} GB.${d.over ? " Cap reached." : ""}`,
      meter: d.budget_gb ? Math.min(100, (d.month_gb || 0) / d.budget_gb * 100) : null },
    { k: "alerts", go: "overview", ic: ICON.bell, badge: alerts || "", tone: c.flash ? "flash" : "immediate", fresh: alerts > (TRAYSEEN.alerts ?? alerts),
      title: `${c.flash || 0} Flash and ${c.immediate || 0} Immediate events in the last day` },
    { k: "near", go: "cip", ic: ICON.pin, badge: t.near || "", tone: "you", fresh: (t.near || 0) > (TRAYSEEN.near ?? t.near), title: `${t.near || 0} hazards and incidents near you in the last day` },
    { k: "trips", go: "dossiers", ic: ICON.radar, badge: t.trips || "", tone: "immediate", fresh: (t.trips || 0) > (TRAYSEEN.trips ?? t.trips), title: `${t.trips || 0} tripwires sent in the last day` },
    { k: "wire", go: "wire", ic: ICON.wire, badge: "", fresh: (t.wire || 0) > (TRAYSEEN.wire ?? t.wire), title: t.wire ? `The Wire: latest report ${ago(t.wire)}` : "The Wire" },
    ...(t.gdelt_wait ? [{ k: "gdelt", act: true, ic: ICON.hourglass, txt: `${Math.ceil(t.gdelt_wait / 60)}m`, title: `GDELT asked for a pause: ${t.gdelt_wait}s left` }] : []),
    { k: "fails", go: "log", ic: ICON.alert, badge: c.fails || "", tone: "flash", fresh: (c.fails || 0) > (TRAYSEEN.fails ?? c.fails), title: `${c.fails || 0} failures in the last day` },
  ];
  TRAYNOW = { alerts, near: t.near || 0, trips: t.trips || 0, wire: t.wire || 0, fails: c.fails || 0 };
  // An item with no count shows none, not "undefined".
  items.forEach(x => { if (x.badge == null) x.badge = ""; });
  box.innerHTML = items.map(x => `<button type="button" class="ti ghost${x.badge !== "" && x.badge !== 0 ? " has" : ""}" data-tk="${x.k}"${x.go ? ` data-go="${x.go}"` : ""}${x.act ? ' data-act="activity"' : ""} title="${esc(x.title)}" aria-label="${esc(x.title)}">${x.ic}${x.txt ? `<span class="tt">${esc(x.txt)}</span>` : ""}${x.badge !== "" && x.badge !== 0 ? `<b class="tb ${x.tone || ""}">${x.badge > 99 ? "99+" : x.badge}</b>` : ""}${x.fresh ? `<i class="td"></i>` : ""}${x.meter != null ? `<i class="tm" style="--w:${x.meter}%"></i>` : ""}</button>`).join("");
  box.querySelectorAll("[data-go]").forEach(b => b.onclick = () => { const k = b.dataset.tk; if (k in TRAYNOW) traySeen(k, TRAYNOW[k]); location.hash = "#" + b.dataset.go; drawTray(s); });
}
let TRAYNOW = {};
// The favicon loader in the top right corner while anything runs: a pull, a refresh, an update check. It opens Live activity.
const BUSY = {};
function busyShow(k, what) { if (what) BUSY[k] = what; else delete BUSY[k]; const v = Object.values(BUSY), b = $("#busyic");
  b.hidden = !v.length; if (v.length) { b.title = v.join(", "); b.setAttribute("aria-label", b.title); }
  if (typeof phLogo === "function") phLogo(v.length > 0); }
// Status every 30 seconds, every 4 while something runs, so the loader goes away when it ends.
let pollT = null;
function pollSoon(ms) { clearTimeout(pollT); pollT = setTimeout(poll, ms); }
// A pull just started here: the loader shows at once and the status is asked often until the pull is under way.
let KICK = 0;
function pullStarted(what) { KICK = Date.now() + 12000; busyShow("pull", what); pollSoon(1500); }
async function poll() {
  pollSoon(30000);
  try {
    const s = await api("/api/status");
    // Piquet was updated: reload for the new page, unless someone is mid-way through settings, a dialog or an event.
    build ??= s.build;
    if (s.tz && s.tz !== TZ_HOME) { TZ_HOME = s.tz; tzTick(); }
    if (typeof dvBadge === "function" && ACC && ACC.owner) dvBadge(s.requests || 0);
    if (typeof tsSync === "function") tsSync(s.test);
    $("#standbybar").hidden = !s.standby || !!s.setup;
    $("#pausebar").hidden = !s.paused || s.standby;
    if ((s.jobs || []).length) jobsWatch(s.jobs);
    if (s.asleep && typeof slpSleep === "function") slpSleep(true);
    if (s.ipr_drop && !s.asleep) iprDrop(s.ipr_drop, s.paused || s.standby);
    updLabel({ check: s.update_check !== false, avail: s.update || null });
    if (s.version) { $("#ver").textContent = `v ${s.version.commit}`; $("#ver").title = `Installed version ${s.version.commit}${s.version.date ? `, from ${s.version.date}` : ""}`; }
    if (s.build && s.build !== build && !document.querySelector("dialog[open]") && !$("#drawer").classList.contains("on") && !$("#actdrawer").classList.contains("on") && !["settings", "dossiers"].includes(view())) { location.reload(); return; }
    const d = s.data || {}, mode = { minimum: "Minimum", slim: "Slim", balanced: "Balanced", heavy: "Heavy" }[d.mode] || "Custom";
    drawTray(s);
    busyShow("pull", s.busy || (Date.now() < KICK ? BUSY.pull : ""));
    $("#stx").innerHTML = s.busy ? `<span class="busy">${esc(s.busy)}</span>` : s.paused ? `<span class="err">Pulls paused</span>` : s.generated ? `Picture updated ${ago(s.generated)}` : "No data yet";
    $("#live").className = "livedot"; $("#smode").textContent = `${mode} mode`;
    $("#sgb").textContent = d.budget_gb ? `${d.month_gb ?? 0} / ${d.budget_gb} GB` : `${d.month_gb ?? 0} GB`;
    $("#sbar").style.width = d.budget_gb ? Math.min(100, (d.month_gb || 0) / d.budget_gb * 100) + "%" : "0";
    $("#sbar").style.background = d.over ? "var(--flash)" : "";
    $("#sdisk").textContent = `${n(d.disk_mb ?? 0)} MB`;
    $("#sidefoot").title = `${mode} mode. ${d.month_gb ?? 0} GB downloaded this month${d.budget_gb ? ` of a ${d.budget_gb} GB cap` : ""}. That is internet traffic, not disk space, so a purge does not lower it; it starts again on the 1st. ${d.disk_mb ?? 0} MB of disk is in use for Piquet's data folder.${d.over ? " Cap reached, scheduled updates paused." : ""}`;
    if (JSON.stringify(s.counts || {}) !== JSON.stringify(COUNTS) || JSON.stringify(s.notes || {}) !== JSON.stringify(NOTES)) {
      COUNTS = s.counts || {}; NOTES = s.notes || {};
      // The page open now has been seen: its badge goes as soon as it comes.
      if (NOTES[view()] && document.visibilityState === "visible") notesClear([view()]); else buildNav(); }
    if (s.generated && lastGen && s.generated !== lastGen && view() === "overview" && !$("#drawer").classList.contains("on")) loadOverview(true);
    const nb = s.brief && s.brief.id;
    if (nb && NEWEST_BRIEF && nb !== NEWEST_BRIEF && view() === "brief" && !$("#drawer").classList.contains("on") && !document.querySelector("dialog[open]")) {
      if (BRIEF_FOLLOW) { await loadBriefList(nb); toast("New brief: " + nb); }
      else { BRIEFS = await api("/api/briefs"); toast(`New brief ${nb} built. Pick it from the list to open it.`); }
    }
    if (nb) NEWEST_BRIEF = nb;
    lastGen = s.generated;
    if (s.busy || Date.now() < KICK) pollSoon(s.busy ? 4000 : 2000);
  } catch (e) { $("#stx").textContent = "Server unreachable"; $("#live").className = "livedot off"; $("#smode").textContent = "Offline"; if (e.message !== "Asleep") netState(false); return; }
  netState(true);
}
// The sidebar's update button. With the daily check off and nothing found yet it only checks;
// once a new version is known it installs it.
let UPD = { check: true, avail: null };
function updLabel(u) {
  UPD = u; const b = $("#selfupd"); if (b.disabled) return;
  const a = u.avail, only = !a && !u.check;
  b.lastChild.textContent = a ? "Update ready" : only ? "Check for updates" : "Update";
  b.classList.toggle("primary", !!a); b.classList.toggle("ghost", !a);
  b.title = a ? `${a.commit} (${a.date}): ${a.changes} change${a.changes === 1 ? "" : "s"}. Press to install.` : only ? "Ask GitHub whether a new version is out" : "Get the newest version from GitHub";
}
$("#selfupd").onclick = async () => {
  const b = $("#selfupd");
  if (!await askData("update", { step: !UPD.avail && !UPD.check ? "check" : "update" }, null, !UPD.avail && !UPD.check ? "Check" : "Update")) return;
  b.disabled = true; b.lastChild.textContent = "Checking…"; busyShow("upd", "Checking for updates");
  if (!UPD.avail && !UPD.check) {
    try {
      const r = await api("/api/checkupdate", { method: "POST" });
      toast(r.update ? `${r.update.commit} is out (${r.update.date}). Press Update ready to install it.` : `Piquet is up to date (${r.version.commit}).`);
      b.disabled = false; updLabel({ ...UPD, avail: r.update });
    } catch (e) { toast(e.message); b.disabled = false; updLabel(UPD); }
    busyShow("upd"); return;
  }
  busyShow("upd", "Updating"); updWait(null);
  try {
    const r = await api("/api/selfupdate", { method: "POST" });
    if (r.status === "updating") { b.lastChild.textContent = "Updating…"; updWait(r.to); return; }
    updDone();
    if (r.status === "current") toast(r.note || `Piquet is up to date (${r.version.commit}).`);
    else toast(`Downloaded ${r.to}. Restart Piquet to switch to it.`);
  } catch (e) { updDone(); toast(e.message); }
  b.disabled = false; updLabel({ ...UPD, avail: null });
};
// While an update installs, the loader plays in the middle of the screen until the new version answers and the
// page reloads. Back on the same version after a restart means the new one did not start and was put back.
let UPDW = null;
function updDone() { UPDW = null; $("#updov").hidden = true; busyShow("upd"); }
function updWait(to) {
  $("#updovh").textContent = to ? `Updating to ${to}` : "Updating"; $("#updov").hidden = false;
  if (!to || UPDW) return;
  const me = UPDW = { t0: Date.now(), down: false, back: 0 };
  (async () => {
    while (UPDW === me) {
      await new Promise(r => setTimeout(r, 3000));
      let s = null; try { s = await api("/api/status"); } catch (_) { me.down = true; continue; }
      if (s.build && s.build !== build) { location.reload(); return; }
      if (me.down && !me.back) me.back = Date.now();
      if ((me.back && Date.now() - me.back > 30000) || Date.now() - me.t0 > 300000) {
        updDone(); const b = $("#selfupd"); b.disabled = false; updLabel({ ...UPD, avail: null });
        toast(me.down ? `${to} did not start, so the version you had is back. The Log says why.` : `Still on ${s.version ? s.version.commit : "the same version"} after five minutes. The Log says why.`); return;
      }
    }
  })();
}
$("#updbtn").onclick = e => { e.stopPropagation(); const on = !$("#updmenu").classList.contains("on"); $("#updmenu").classList.toggle("on", on); $("#updbtn").setAttribute("aria-expanded", on); };
$("#powbtn").onclick = e => { e.stopPropagation(); $("#updmenu").classList.remove("on"); const on = !$("#powmenu").classList.contains("on"); $("#powmenu").classList.toggle("on", on); $("#powbtn").setAttribute("aria-expanded", on); };
document.addEventListener("click", e => { if (!e.target.closest(".updmenu")) { $("#powmenu").classList.remove("on"); $("#powbtn").setAttribute("aria-expanded", false); } });
document.addEventListener("click", e => { if (!e.target.closest(".updmenu")) { $("#updmenu").classList.remove("on"); $("#updbtn").setAttribute("aria-expanded", false); } });
document.addEventListener("click", async e => {
  const b = e.target.closest("button[data-task]"); if (!b) return;
  $("#updmenu").classList.remove("on");
  if (b.dataset.task !== "purge" && !await askData("task", { task: b.dataset.task })) return;
  try { await api(`/api/run?task=${b.dataset.task}`, { method: "POST" }); toast(`Started: ${b.textContent.trim()}`); pullStarted(b.textContent.trim()); } catch (err) { toast(err.message); }
});
// Refresh on a page refreshes that page; the arrow beside it picks any of your pages to refresh together.
function pageRefresh(mid, label = "Refresh", menuOnly = false) {
  const on = MODS.filter(m => MODINFO[m]);
  return `<span class="prf">${menuOnly ? "" : `<button type="button" class="small" data-prf="${esc(mid)}">${esc(label)}</button>`}${on.length > 1 ? `<button type="button" class="small ghost" data-prfmore="${esc(mid)}" aria-label="Pick pages to refresh" aria-expanded="false">▾</button>
    <div class="prfmenu" hidden>${on.map(m => `<label class="small"><input type="checkbox" value="${esc(m)}"${m === mid ? " checked" : ""}> ${esc(MODINFO[m][0])}</label>`).join("")}<button type="button" class="small primary" data-prfgo="1">Refresh these</button></div>` : ""}</span>`; }
async function runPages(ids) { if (!ids.length) return; if (!await askData("task", { task: "modules", pages: ids.join(",") }, null, "Refresh")) return; try { await api(`/api/run?task=modules&pages=${encodeURIComponent(ids.join(","))}`, { method: "POST" }); toast(`Refreshing ${ids.map(m => (MODINFO[m] || [m])[0]).join(", ")}`); pullStarted("Refreshing pages"); } catch (err) { toast(err.message); } }
document.addEventListener("click", e => { const b = e.target.closest("[data-prf],[data-prfmore],[data-prfgo]"), open = $$(".prfmenu:not([hidden])");
  if (!b) { if (!e.target.closest(".prfmenu")) open.forEach(m => { m.hidden = true; }); return; }
  const box = b.closest(".prf"), menu = box.querySelector(".prfmenu");
  if (b.dataset.prf) runPages([b.dataset.prf]);
  else if (b.dataset.prfmore) { const was = !menu.hidden; open.forEach(m => { m.hidden = true; }); menu.hidden = was; b.setAttribute("aria-expanded", !was); }
  else { menu.hidden = true; runPages([...menu.querySelectorAll("input:checked")].map(x => x.value)); } });
/* Coming up: what is ahead, from every calendar Piquet reads. The Overview shows every page's dates; War Room
   and Groups their own, a theater's or a group's narrowed to it. How it shows (agenda, list or month) and
   its filters stay as they were left, per place, in this browser. */
const CALF = {}, CALR = { 7: "Week", 30: "Month", 90: "3 months", 365: "Year" }, CALV = { agenda: "Agenda", list: "List", month: "Month" };
const calBox = (page, tag = "", main = false) => `<div data-tab="Calendar" class="calbox${main ? " calmain" : ""}" data-calpage="${page}" data-caltag="${esc(tag)}"><p class="small muted">Loading dates…</p></div>`;
const calKey = box => box.dataset.calpage + "|" + box.dataset.caltag;
function calPrefs(key) { if (CALF[key]) return CALF[key]; let s = {}; try { s = JSON.parse(localStorage.getItem("piquet.cal." + key) || "{}"); } catch (_) {}
  return (CALF[key] = { days: 30, kinds: [], tag: "", q: "", sect: "", country: "", src: "", view: "agenda", month: 0, ...s }); }
function calSave(key) { const { q, month, pick, ...keep } = CALF[key]; try { localStorage.setItem("piquet.cal." + key, JSON.stringify(keep)); } catch (_) {} }
// Deployments on the War Room and each theater: the map, its key, filters, every row and a CSV. On a theater
// it holds the forces in the theater and around it.
const DEPF = {};
const depBox = (theater = "") => `<div data-tab="Deployments" class="depbox" data-deptheater="${esc(theater)}"><p class="small muted">Loading deployments…</p></div>`;
const DEPCOUNT = x => x.kind === "carrier" || x.kind === "amphib" ? x.what : x.count ? n(x.count) + (!x.official && x.lo != null && x.hi != null && x.lo !== x.hi ? ` (reports: ${n(x.lo)}–${n(x.hi)})` : "") : "?";
async function depFill(root = document) {
  for (const box of root.querySelectorAll(".depbox")) {
    const th = box.dataset.deptheater || "", key = th || "all", f = DEPF[key] = DEPF[key] || {};
    const q = new URLSearchParams({ ...f, ...(th ? { theater: th } : {}) }).toString();
    let d; try { d = await api(`/api/deployments?${q}`); } catch (e) { box.innerHTML = `<p class="err small">${esc(e.message)}</p>`; continue; }
    const sel = (k, all, o) => { const e = Array.isArray(o) ? o.map(x => [x, x]) : Object.entries(o || {}); return e.length ? `<label class="small">${all}<select data-depf="${k}"><option value="">All</option>${e.map(([v, l]) => `<option value="${esc(v)}"${f[k] === v ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label>` : ""; };
    const asof = Object.entries(d.asof || {}).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(", ");
    box.innerHTML = `<h2>Deployments${th ? " in and around" : ""} <span class="muted">${n(d.rows.length)} post${d.rows.length === 1 ? "" : "s"}${asof ? `, official counts as of ${esc(asof)}` : ""}</span></h2>
      <div class="depfil">${sel("force", "Force", d.forces)}${sel("kind", "What", d.kinds)}${sel("gkind", "Kind of force", d.gkinds)}${th ? "" : sel("theater", "Theater", d.theaters)}${sel("region", "Region", d.regions)}${sel("src", "Source", d.srcs)}
        <a class="small" href="/api/deployments?${esc(q)}&format=csv" download style="align-self:end">CSV</a></div>
      ${d.rows.length ? `<div class="depwrap depmap">${d.svg}</div>${d.legend}
      ${depGrid(d.grid, { force: true, src: true })}
      ${(() => { const gear = d.rows.filter(x => x.kind !== "troops"); return gear.length ? `<h3>Ships and equipment</h3><div class="tablewrap"><table class="deptab"><thead><tr><th>Force</th><th>What</th><th>How many</th><th>Where</th><th>As of</th><th>Source</th></tr></thead><tbody>
        ${gear.slice(0, 80).map(x => `<tr><td>${flagRow([x.country], 1)}<b>${esc(x.force)}</b></td><td>${esc((d.kinds || {})[x.kind] || x.kind)}</td><td class="num">${esc(DEPCOUNT(x))}</td>
          <td>${esc(x.where)}${th && (x.near_theaters || []).includes(th) ? ` <span class="faint">nearby</span>` : ""}</td><td>${esc(x.asof || "")}</td>
          <td>${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.src)}</a>` : esc(x.src)}${x.official ? "" : " <span class=\"faint\">(estimate)</span>"}</td></tr>`).join("")}</tbody></table></div>
        ${gear.length > 80 ? `<p class="small muted">The first 80 of ${n(gear.length)}. The CSV has them all.</p>` : ""}` : ""; })()}`
      : `<p class="small muted">${Object.keys(f).some(k => f[k]) ? "None match." : "No deployments known yet."}</p>`}
      ${Object.keys(d.errors || {}).length ? `<p class="small err">${Object.entries(d.errors).map(([k, v]) => `${esc(k)}: ${esc(v)}`).join("; ")}</p>` : ""}`;
    box.querySelectorAll("[data-depf]").forEach(s => s.onchange = () => { if (s.value) f[s.dataset.depf] = s.value; else delete f[s.dataset.depf]; depFill(box.parentElement); });
  }
}
async function calFill(root = document) {
  for (const box of root.querySelectorAll(".calbox")) { const key = calKey(box), f = calPrefs(key); if (box.dataset.caltag) f.tag = box.dataset.caltag;
    const days = f.view === "month" ? Math.max(f.days, 31 * (f.month + 1) + 7) : f.days;
    let d; try { d = await api(`/api/calendar?page=${box.dataset.calpage}&days=${days}&tag=${encodeURIComponent(f.tag)}`); } catch (e) { box.innerHTML = `<p class="err small">${esc(e.message)}</p>`; continue; }
    calDraw(box, d, f); } }
const calIsNews = (d, x) => !(d.srcs || []).includes(x.src) || x.src === "News";
function calRows(d, f) { const q = f.q.trim().toLowerCase();
  return d.items.filter(x => (!f.kinds.length || f.kinds.includes(x.kind)) && (!f.sect || (x.pages || []).includes(f.sect)) && (!f.country || (x.countries || []).includes(f.country))
    && (!f.src || (f.src === "News" ? calIsNews(d, x) : x.src === f.src)) && (!q || `${x.name} ${x.about} ${x.src} ${x.tags.join(" ")}`.toLowerCase().includes(q))); }
function calItem(d, x, small) { const name = x.ev ? `<a href="#event=${esc(x.ev)}">${esc(x.name)}</a>` : x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)}</a>` : esc(x.name);
  return `<div class="calt">${flagRow(x.countries, 3)}<span class="badge ck-${esc(x.kind)}">${esc((d.kind_one || {})[x.kind] || x.kind)}</span> ${name}${!small && x.about ? `<div class="small muted">${esc(x.about)}</div>` : ""}
    ${small ? "" : `<div class="small faint">${x.ev && x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.src)}</a>` : esc(x.src)}</div>`}</div>`; }
function calDraw(box, d, f) {
  const key = calKey(box), yr = new Date().getFullYear(), has = new Set(d.items.map(x => x.kind)), rows = calRows(d, f), main = box.classList.contains("calmain"), wide = !main || OVCAL === "wide";
  const when = x => x.days === 0 ? "Today" : x.days === 1 ? "Tomorrow" : `in ${x.days} days`, day = x => +x.date.slice(0, 4) === yr ? x.day.slice(0, 10) : x.day;
  const sel = (k, all, o) => `<select data-calf="${k}" aria-label="${all}"><option value="">${all}</option>${Object.entries(o).map(([v, l]) => `<option value="${esc(v)}"${f[k] === v ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  const list = a => Object.fromEntries(a.map(x => [x, x]));
  let body = "";
  if (f.view === "list") body = `<div class="callist">${rows.map(x => `<div class="calrow"><div class="cald"><b>${esc(day(x))}</b><small>${when(x)}</small></div>${calItem(d, x)}</div>`).join("") || `<p class="small muted">Nothing in this range.</p>`}</div>`;
  else if (f.view === "agenda") { const by = new Map(); rows.forEach(x => { if (!by.has(x.date)) by.set(x.date, []); by.get(x.date).push(x); });
    body = `<div class="calagenda">${[...by.entries()].map(([dt, xs]) => `<div class="calday"><div class="caldh"><b>${esc(day(xs[0]))}</b><small>${when(xs[0])}</small></div><div class="caldi">${xs.map(x => calItem(d, x, !wide)).join("")}</div></div>`).join("") || `<p class="small muted">Nothing in this range.</p>`}</div>`; }
  else { const t = new Date(); t.setDate(1); t.setMonth(t.getMonth() + f.month); const m = t.getMonth(), first = (t.getDay() + 6) % 7, n = new Date(t.getFullYear(), m + 1, 0).getDate(), today = new Date().toISOString().slice(0, 10);
    const at = {}; rows.forEach(x => { (at[x.date] = at[x.date] || []).push(x); });
    const iso = dd => `${t.getFullYear()}-${String(m + 1).padStart(2, "0")}-${String(dd).padStart(2, "0")}`;
    body = `<div class="calmhead"><button type="button" class="small ghost" data-calm="-1"${f.month <= 0 ? " disabled" : ""} aria-label="Previous month">‹</button><b>${t.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</b><button type="button" class="small ghost" data-calm="1" aria-label="Next month">›</button></div>
      <div class="calgrid">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(w => `<div class="calwd">${w}</div>`).join("")}${"<div></div>".repeat(first)}${Array.from({ length: n }, (_, i) => { const xs = at[iso(i + 1)] || [];
        return `<div class="calcell${iso(i + 1) === today ? " today" : ""}${xs.length ? " has" : ""}${f.pick === iso(i + 1) ? " pick" : ""}"${xs.length ? ` data-calday="${iso(i + 1)}" role="button" tabindex="0"` : ""}><span class="caln">${i + 1}</span>${xs.slice(0, wide ? 3 : 2).map(x => `<span class="calchip ck-${esc(x.kind)}" title="${esc(x.name)}">${flagRow((x.countries || []).slice(0, 1), 1)}${esc(x.name)}</span>`).join("")}${xs.length > (wide ? 3 : 2) ? `<span class="calmore">+${xs.length - (wide ? 3 : 2)}</span>` : ""}</div>`; }).join("")}</div>
      ${f.pick && at[f.pick] ? `<div class="calagenda"><div class="calday"><div class="caldh"><b>${esc(day(at[f.pick][0]))}</b><small>${when(at[f.pick][0])}</small></div><div class="caldi">${at[f.pick].map(x => calItem(d, x, !wide)).join("")}</div></div></div>` : ""}`; }
  box.innerHTML = `<div class="calhead"><h2>Coming up</h2><span class="spacer"></span><div class="seg">${Object.entries(CALV).map(([k, l]) => `<button type="button" data-calv="${k}" class="${f.view === k ? "on" : ""}">${l}</button>`).join("")}</div>
      ${main ? `<div class="seg">${[["side", "Side"], ["wide", "Wide"]].map(([k, l]) => `<button type="button" data-calp="${k}" class="${(OVCAL || "side") === k ? "on" : ""}" title="Where Coming up sits on the Overview">${l}</button>`).join("")}</div>` : ""}</div>
    <div class="calfil">${f.view === "month" ? "" : `<div class="seg">${d.ranges.map(n => `<button type="button" data-cald="${n}" class="${+f.days === n ? "on" : ""}">${CALR[n] || n}</button>`).join("")}</div>`}
      ${d.page === "all" ? sel("sect", "Every section", d.pages || {}) : ""}${box.dataset.caltag ? "" : sel("tag", "Every theater and group", d.tags)}
      ${sel("country", "Every country", list(d.country_list || []))}${sel("src", "Every source", list(d.srcs || []))}
      <input type="search" data-calq value="${esc(f.q)}" placeholder="Search dates" aria-label="Search dates"></div>
    <div class="chips calkinds">${Object.entries(d.kinds).filter(([k]) => has.has(k)).map(([k, l]) => `<button type="button" data-calk="${k}" class="${f.kinds.includes(k) ? "on" : ""}" aria-pressed="${f.kinds.includes(k)}">${esc(l)} <span class="muted">${d.items.filter(x => x.kind === k).length}</span></button>`).join("")}</div>${body}`;
  const again = () => { calSave(key); calFill(box.parentNode); };
  box.onclick = e => { const c = e.target.closest("[data-calday]"); if (c && !e.target.closest("a")) { f.pick = f.pick === c.dataset.calday ? "" : c.dataset.calday; calDraw(box, d, f); return; }
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.cald) { f.days = +b.dataset.cald; again(); }
    else if (b.dataset.calv) { f.view = b.dataset.calv; f.month = 0; again(); }
    else if (b.dataset.calm) { f.month = Math.max(0, f.month + +b.dataset.calm); calFill(box.parentNode); }
    else if (b.dataset.calp) { OVCAL = b.dataset.calp; try { localStorage.setItem("piquet.ovcal", OVCAL); } catch (_) {} ovPlace(); calDraw(box, d, f); }
    else if (b.dataset.calk) { const k = b.dataset.calk; f.kinds = f.kinds.includes(k) ? f.kinds.filter(x => x !== k) : [...f.kinds, k]; calSave(key); calDraw(box, d, f); } };
  box.onchange = e => { const k = e.target.dataset.calf; if (!k) return; f[k] = e.target.value; calSave(key); if (k === "tag") calFill(box.parentNode); else calDraw(box, d, f); };
  box.oninput = e => { if (e.target.matches("[data-calq]")) { f.q = e.target.value; const at = e.target.selectionStart; calDraw(box, d, f); const s = box.querySelector("[data-calq]"); s.focus(); s.setSelectionRange(at, at); } };
}
// Where Coming up sits on the Overview: in the side column, or full width under the events.
let OVCAL = (() => { try { return localStorage.getItem("piquet.ovcal") || "side"; } catch (_) { return "side"; } })();
function ovPlace() { const c = $("#ovcal"), side = $("#ovside"), main = $("#ovmain"); if (!c || !side || !main) return;
  (OVCAL === "wide" ? main : side).appendChild(c); $("#ovlay").classList.toggle("calwide", OVCAL === "wide"); }
async function runTopic() {
  const q = $("#tq").value.trim(); if (!q) { toast("Type one or more topic words first"); return; }
  if (!await askData("topic", { q, watch: $("#tw").checked ? 1 : 0 })) return;
  try { const r = await api(`/api/topic?q=${encodeURIComponent(q)}&watch=${$("#tw").checked ? 1 : 0}`, { method: "POST" });
    toast(`Crawling topic: ${r.terms.join(", ")}. It shows up on the HUB when done.`); $("#updmenu").classList.remove("on"); pullStarted("Crawling a topic"); }
  catch (e) { toast(e.message); }
}
$("#tgo").onclick = runTopic;

/* ================= folding sections ================= */
// Each section of a page (an h2 and what follows it) folds, closed to start except the page's first one
// and any h2 marked data-open.
// What someone opens or closes is remembered in this browser, through auto-refresh and reloads.
// A page with two sections or more gets Collapse all and Expand all in its header.
const FOLD = new Map((() => { try { return JSON.parse(localStorage.getItem("piquet.fold") || "[]"); } catch (_) { return []; } })());
let foldSaveT = 0;
function foldSave() { clearTimeout(foldSaveT); foldSaveT = setTimeout(() => { try { localStorage.setItem("piquet.fold", JSON.stringify([...FOLD].slice(-400))); } catch (_) {} }, 200); }
function foldAll(v) {
  const head = v.querySelector(":scope > .vhead");
  if (!head || v.querySelectorAll("details.sec").length < 2 || head.querySelector(".foldall")) return;
  const box = document.createElement("span"); box.className = "foldall";
  box.innerHTML = `<button class="small ghost" data-fold="0" title="Close every section on this page">Collapse all</button><button class="small ghost" data-fold="1" title="Open every section on this page">Expand all</button>`;
  box.onclick = e => { const b = e.target.closest("[data-fold]"); if (!b) return; v.querySelectorAll("details.sec").forEach(d => { d.open = b.dataset.fold === "1"; }); };
  head.append(box);
}
/* Every page's sections are cards on show: each h2 a page draws, with what follows it up
   to the next one, is moved (not redrawn, so ids and handlers stay) into a card of a dashboard grid (dash.js); the h2
   itself heads the card, a muted note beside it kept. Nothing folds and nothing is a tab: Arrange hides a card,
   leaving its Hidden chip. Sections inside cards, popups, the drawer and dialogs are left as they are. */
function foldView(v) {
  const hs = [...v.querySelectorAll("h2")].filter(h => !h.closest(".tile, .cipcard, .card, .dcard, dialog, .drawer, .prtabbed, .wpop, .wsec, .edw, svg"));
  hs.forEach(h => {
    if (h.parentNode.tagName === "SUMMARY" || h.parentNode.classList.contains("dhead")) return;
    const title = (h.firstChild?.textContent || h.textContent || "").trim();
    const card = document.createElement("section"), head = document.createElement("header"), body = document.createElement("div");
    card.className = "dcard dfoldc"; card.dataset.arr = "s:" + title.slice(0, 40); card.dataset.arrl = title.slice(0, 60);
    head.className = "dhead"; body.className = "dbody"; card.append(head, body);
    // The grid it joins: the one just before it, or a new one where the section stood.
    const prev = h.previousElementSibling;
    let grid = prev && prev.matches(".dashg.dfold") ? prev : null;
    if (!grid) { grid = document.createElement("div"); grid.className = "dashg dfold"; h.parentNode.insertBefore(grid, h); }
    const after = grid.nextSibling;
    for (let n = after === h ? h.nextSibling : after; n;) {
      if (n.nodeType === 1 && (n.tagName === "H2" || n.tagName === "H1" || n.matches("details.sec, .vhead, .savebar, .pgfoot, .pghid, .pghidc, .dashg"))) break;
      const nx = n.nextSibling; body.append(n); n = nx;
    }
    head.append(h); grid.append(card);
  });
}
let foldQ = 0;
const foldObs = new MutationObserver(() => { cancelAnimationFrame(foldQ); foldQ = requestAnimationFrame(() => { $$("main .view").forEach(v => { foldView(v); foldAll(v); }); arrApply(); }); });
$$("main .view").forEach(v => foldObs.observe(v, { childList: true, subtree: true }));
/* ================= arranging a page ================= */
// Each direct child of a page is a block. Pages redraw on their own timers, so the arrangement is laid
// over whatever is there after each draw: nothing here changes how a page builds its contents. A block
// goes by its heading, or its id or kind, and takes the place it was given; one that appears later (a
// section that only shows when there is news) stays beside what it came after.
const ARR = { pages: {}, on: false, sel: null, drag: null, t: 0, tab: "Page", story: null, sd: null, undo: [], cutn: 0 };
const ARR_NAMES = { vhead: "Page title", kpis: "Figures", toolbar: "Filters", grid: "Cards", list: "List", tbl: "Table", mast: "Masthead", hotstrip: "Trending",
  morefilters: "More filters", count: "Count", tabstrip: "Tabs", help: "Note", msg: "Message", empty: "Empty notice", panels: "Panels", panel: "Panel", savebar: "Save bar", region: "Filters", rdial: "Dial" };
const ARR_WIDTHS = { 12: "Full", 9: "¾", 8: "⅔", 6: "½", 4: "⅓", 3: "¼" };
const arrName = () => view();
const arrCur = () => $("main .view.cur");
const arrPage = () => ARR.pages[arrName()] || (ARR.pages[arrName()] = { order: [], b: {}, title: "", foot: "", tone: "", articles: [], pin: [], hide: [], card: {}, f: {}, sort: [], ev: {} });
// A dashboard's cards are blocks of their own: the window a page sits in (.fwin) and a card grid (.dashg) are looked through.
const ARR_FLAT = ".fwin, .fwscroll, .dashg";
function arrKids(v) { const out = [], walk = p => [...p.children].forEach(c => c.matches(ARR_FLAT) ? walk(c) : out.push(c)); walk(v); return out; }
function arrBlocks(v) {
  const seen = {};
  return arrKids(v).filter(c => !c.matches("dialog, script, template, .pgfoot, .pghid, .pghidc, .arradd")).map(c => {
    const head = c.matches("details.sec, .dfoldc") ? (c.querySelector("h2")?.firstChild?.textContent || "").trim() : (c.querySelector(":scope > h2, :scope > h3")?.textContent || "").trim().slice(0, 40);
    const base = c.dataset.arr || head || c.id || c.classList[0] || c.tagName.toLowerCase();
    seen[base] = (seen[base] || 0) + 1;
    return { el: c, key: seen[base] > 1 ? `${base}#${seen[base]}` : base, label: c.dataset.arrl || head || ARR_NAMES[c.classList[0]] || base };
  });
}
function arrArticle(a) {
  const by = [a.byline && "By " + a.byline].filter(Boolean).join(" · ");
  if (a.k === "text") return `<p class="pgtxt">${esc(a.body)}</p>`;
  if (!a.headline && !a.body && a.img) return `<img class="pgimg" src="${esc(a.img)}" alt="">`;
  return `${a.img ? `<img class="pgimg" src="${esc(a.img)}" alt="">` : a.ev && a.ip !== "none" ? picU(a.ev, a.url, "pgimg") : ""}<h3 class="pgh">${/^https?:\/\//.test(a.url) ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.headline)}</a>` : esc(a.headline)}</h3>${by ? `<p class="small muted">${esc(by)}</p>` : ""}${a.body.split(/\n\s*\n/).map(x => `<p>${esc(x)}</p>`).join("")}`;
}
function arrApply() {
  const v = arrCur(); if (!v) return;
  const P = ARR.pages[arrName()];
  v.classList.toggle("arr", !!P || ARR.on);
  v.dataset.tone = (P && P.tone) || "";
  const today = new Date().toLocaleDateString("en-CA");
  // Articles and the foot are this page's own, so a redraw that took them away gets them back.
  const arts = ((P && P.articles) || []).filter(a => (a.headline || a.body || a.img || (ARR.on && a.k)) && (ARR.on || !a.until || a.until >= today));
  stApply(v, P);
  v.querySelectorAll(":scope > [data-arr]:not(.pgpins)").forEach(x => { if (!arts.some(a => a.id === x.dataset.arr)) x.remove(); });
  arts.forEach(a => { let x = v.querySelector(`:scope > [data-arr="${CSS.escape(a.id)}"]`), html = arrArticle(a);
    if (!x) { x = document.createElement("article"); x.className = "pgart panel"; x.dataset.arr = a.id; v.append(x); }
    x.dataset.arrl = a.headline || (a.k === "text" ? "Text" : "Image"); x.dataset.cip = a.ip || ""; x.classList.toggle("pgplain", a.k === "text"); if (x.dataset.html !== html) { x.innerHTML = html; x.dataset.html = html; } });
  let add = v.querySelector(":scope > .arradd");
  if (ARR.on) { if (!add) { add = document.createElement("button"); add.type = "button"; add.className = "arradd"; add.textContent = "+"; add.setAttribute("aria-label", "Add to this page"); v.append(add); } } else if (add) add.remove();
  let foot = v.querySelector(":scope > .pgfoot");
  if (P && P.foot) { if (!foot) { foot = document.createElement("footer"); foot.className = "pgfoot"; v.append(foot); } if (foot.textContent !== P.foot) foot.textContent = P.foot; }
  else if (foot) foot.remove();
  const h1 = v.querySelector(".vhead h1");
  // Some titles are drawn once with the page, so the real one is kept to go back to.
  if (h1) { if (P && P.title) { if (h1.textContent !== P.title) { h1.dataset.was ??= h1.textContent; h1.textContent = P.title; } }
    else if (h1.dataset.was !== undefined) { h1.textContent = h1.dataset.was; delete h1.dataset.was; } }
  const list = arrBlocks(v), at = new Map(((P && P.order) || []).map((k, i) => [k, (i + 1) * 100]));
  let last = 0;
  list.forEach(({ el, key }) => {
    const b = (P && P.b[key]) || {}, o = at.get(key) ?? last + 1; last = o;
    el.style.order = P ? o : "";
    el.style.gridColumn = b.w ? `span ${b.w}` : "";
    el.style.zoom = b.z ? b.z / 100 : "";
    el.style.maxHeight = b.h ? b.h + "px" : ""; el.style.overflow = b.h ? "auto" : "";
    el.dataset.tone = b.tone || "";
    el.classList.toggle("arrhide", !!b.hide); el.classList.toggle("arrnoimg", !!b.noimg);
    el.classList.toggle("arrsel", ARR.on && ARR.sel === key);
    let tag = el.querySelector(":scope > .arrtag");
    if (ARR.on) { if (!tag) { tag = document.createElement("span"); tag.className = "arrtag"; tag.textContent = "Move"; el.prepend(tag); } } else if (tag) tag.remove();
    let n = el.querySelector(":scope > .pgnote");
    if (b.note) { if (!n) { n = document.createElement("p"); n.className = "pgnote"; el.append(n); } if (n.textContent !== b.note) n.textContent = b.note; }
    else if (n) n.remove();
  });
  // A window or card grid that was looked through sits where its first block does.
  v.querySelectorAll(ARR_FLAT).forEach(c => { const os = list.filter(b => c.contains(b.el)).map(b => +b.el.style.order || 0); c.style.order = P && os.length ? Math.min(...os) : ""; });
  // A hidden block or card leaves a chip at the page's foot, so nothing goes silently: a tap shows it again.
  const hid = ARR.on ? [] : list.filter(x => ((P && P.b[x.key]) || {}).hide);
  let hc = v.querySelector(".pghidc");
  if (hid.length) { if (!hc) { hc = document.createElement("div"); hc.className = "pghidc"; v.append(hc); }
    const html = hid.map(x => `<button type="button" class="small ghost" data-arrshow="${esc(x.key)}">Hidden: ${esc(x.label)} · Show</button>`).join("");
    if (hc.dataset.html !== html) { hc.innerHTML = html; hc.dataset.html = html; } }
  else if (hc) hc.remove();
}
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest("[data-arrshow]"); if (!b || ARR.on) return; arrSet(b.dataset.arrshow, { hide: false }); });
// Stories pinned or hidden on a page go by event, wherever on it they show: every card and row of an event
// carries data-ev. A pinned story's own row steps aside for its copy in the Pinned block, which is drawn
// from the page as it stands, or from its saved headline when a filter or the news has taken it off.
function stAll(v) { return [...v.querySelectorAll("[data-ev]")].filter(x => !x.matches("button") && !x.closest(".pgpins, dialog")); }
const stTitle = el => (el.querySelector("h3, .lt") || el).textContent.trim().slice(0, 200);
const stAct = (kind, id, label) => `<button type="button" class="small ghost" data-pinact="${kind}" data-id="${esc(id)}" data-title="${esc(label)}">${{ pin: "Pin", hide: "Hide", unpin: "Unpin", show: "Show" }[kind]}</button>`;
// Where each story stands, what it shows and whether the page's filter leaves it out. A story keeps to
// the places the moved stories held, so a new one comes in where the page's own order puts it.
function stSort(v, P) { const at = new Map(((P && P.sort) || []).map((k, i) => [k, i])); if (!at.size || ARR.sd) return; const rows = new Map();
  stAll(v).forEach(el => { if (at.has(el.dataset.ev)) rows.set(el.parentNode, [...(rows.get(el.parentNode) || []), el]); });
  rows.forEach((els, box) => { if (els.length < 2) return; const want = [...els].sort((a, b) => at.get(a.dataset.ev) - at.get(b.dataset.ev)); if (want.every((x, i) => x === els[i])) return;
    const marks = els.map(x => { const m = document.createComment(""); box.insertBefore(m, x); return m; }); want.forEach((x, i) => box.replaceChild(x, marks[i])); }); }
function stLook(v, P) { const c = (P && P.card) || {}, f = (P && P.f) || {}, each = (P && P.ev) || {}, words = String(f.has || "").toLowerCase().split(",").map(x => x.trim()).filter(Boolean); let cut = 0;
  stAll(v).forEach(el => { const one = each[el.dataset.ev] || {}, lv = (el.className.match(/\b(FLASH|IMMEDIATE|PRIORITY|ROUTINE)\b/) || (el.querySelector(".lv") || { className: "" }).className.match(/\b(FLASH|IMMEDIATE|PRIORITY|ROUTINE)\b/) || [])[1], out = (f.lv || []).includes(lv) || (words.length && words.some(w => el.textContent.toLowerCase().includes(w)));
    el.dataset.cip = one.ip || c.ip || ""; el.dataset.clen = one.len || c.len || ""; el.style.gridColumn = one.w ? `span ${one.w}` : ""; el.classList.toggle("stcut", !!out); el.classList.toggle("stsel", ARR.on && ARR.story === el.dataset.ev); cut += !!out; });
  ARR.cutn = cut; v.querySelectorAll(".grid").forEach(g => { g.style.gridTemplateColumns = c.cols ? `repeat(${c.cols}, minmax(0, 1fr))` : ""; }); }
function stApply(v, P) {
  stSort(v, P); stLook(v, P);
  const pins = (P && P.pin) || [], hide = (P && P.hide) || [], pinned = new Set(pins.map(x => x.id)), gone = new Set(hide.map(x => x.id)), live = {};
  stAll(v).forEach(el => { const id = el.dataset.ev;
    el.classList.toggle("stpin", pinned.has(id)); el.classList.toggle("sthide", gone.has(id));
    if (pinned.has(id) && !live[id]) live[id] = el;
    let t = el.querySelector(":scope > .stact");
    if (ARR.on && !pinned.has(id)) { if (!t) { t = document.createElement("span"); t.className = "stact"; t.dataset.for = gone.has(id) ? "show" : "live"; t.innerHTML = gone.has(id) ? stAct("show", id, stTitle(el)) : stAct("pin", id, stTitle(el)) + stAct("hide", id, stTitle(el)); el.append(t); }
      else if ((t.dataset.for === "show") !== gone.has(id)) t.remove(); }
    else if (t) t.remove(); });
  let box = v.querySelector(":scope > .pgpins");
  if (!pins.length) { if (box) box.remove(); }
  else {
    if (!box) { box = document.createElement("section"); box.className = "pgpins"; box.dataset.arr = "pins"; box.dataset.arrl = "Pinned"; const h = v.querySelector(":scope > .vhead"); h ? h.after(box) : v.prepend(box); }
    const sig = pins.map(x => live[x.id] ? live[x.id].outerHTML : x.title).join("\n");
    if (box.dataset.sig !== sig) { box.dataset.sig = sig; box.innerHTML = `<h3 class="pgh">Pinned</h3><div class="grid">${pins.map(x => live[x.id]
      ? (c => { c.classList.remove("stpin"); c.querySelector(":scope > .stact")?.remove(); return c.outerHTML.replace(/<\/(\w+)>$/, `<span class="stact">${stAct("unpin", x.id, x.title)}</span></$1>`); })(live[x.id].cloneNode(true))
      : `<div class="li" data-ev="${esc(x.id)}" role="button" tabindex="0"><div class="lt">${esc(x.title)}</div><span class="stact">${stAct("unpin", x.id, x.title)}</span></div>`).join("")}</div>`; }
  }
  let note = v.querySelector(":scope > .pghid");
  if (hide.length && !ARR.on) { if (!note) { note = document.createElement("button"); note.type = "button"; note.className = "pghid small ghost"; v.append(note); } const t = `${hide.length} hidden on this page`; if (note.textContent !== t) note.textContent = t; }
  else if (note) note.remove();
}
function stDo(kind, id, title) { const P = arrPage(); P.pin ||= []; P.hide ||= [];
  P.pin = P.pin.filter(x => x.id !== id); P.hide = P.hide.filter(x => x.id !== id);
  if (kind === "pin") P.pin.push({ id, title }); else if (kind === "hide") P.hide.push({ id, title });
  arrApply(); arrSave(); if (ARR.on) arrPanel(); }
// Ahead of everything else: a press on one of these never opens the story it sits on.
document.addEventListener("click", e => { const b = e.target.closest("[data-pinact]");
  if (b) { e.preventDefault(); e.stopPropagation(); if (b.closest("#drawer")) closeDrawer(); return stDo(b.dataset.pinact, b.dataset.id, b.dataset.title); }
  if (e.target.closest(".pghid")) { arrPage(); arrToggle(true); } }, true);
function arrSave(now) { clearTimeout(ARR.t); const name = arrName(), layout = ARR.pages[name];
  const was = ARR.undo[ARR.undo.length - 1], is = JSON.stringify(layout || null); if (ARR.on && was !== is) { ARR.undo.push(is); if (ARR.undo.length > 40) ARR.undo.shift(); const u = $("#arrbar [data-aundo]"); if (u) u.disabled = false; }
  ARR.t = setTimeout(() => post("/api/pages", { view: name, layout: layout || null }).catch(e => toast(e.message)), now ? 0 : 400); }
function arrUndo() { if (ARR.undo.length < 2) return; ARR.undo.pop(); const P = JSON.parse(ARR.undo[ARR.undo.length - 1]), name = arrName(); if (P) ARR.pages[name] = P; else delete ARR.pages[name]; ARR.art = null; arrPage(); arrApply(); arrSave(true); arrPanel(); arrBar(); }
const ARR_TOOLS = [["text", "Text"], ["image", "Image"], ["article", "Article"]];
function arrBar() { const B = $("#arrbar"); B.hidden = !ARR.on; if (!ARR.on) return;
  B.innerHTML = `<b>Arrange</b>${ARR_TOOLS.map(([k, t]) => `<button type="button" data-ago="${k}">${edIco(k)}<span>${t}</span></button>`).join("")}<span class="edsep"></span>${[["Cards", "layout", "Cards"], ["Filter", "filter", "Filter"]].map(([k, i, t]) => `<button type="button" data-atab="${k}"${ARR.tab === k ? ' class="on"' : ""}>${edIco(i)}<span>${t}</span></button>`).join("")}<span class="edsep"></span><button type="button" data-aundo="1"${ARR.undo.length > 1 ? "" : " disabled"}>Undo</button>`; }
// Something new goes after the block picked, or at the foot of the page.
function arrInsert(a) { const P = arrPage(), bl = arrBlocks(arrCur()); P.articles.push(a); if (!P.order.length) P.order = bl.map(x => x.key); const at = P.order.indexOf(ARR.sel); P.order.splice(at < 0 ? P.order.length : at + 1, 0, a.id); ARR.art = a.id; ARR.sel = a.id; ARR.story = null; ARR.tab = "Page"; arrApply(); arrSave(); arrPanel(); }
const arrNew = o => ({ id: "art-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), headline: "", byline: "", body: "", url: "", img: "", until: "", s: "desk", ts: Math.floor(Date.now() / 1000), k: "", ev: "", ip: "", ...o });
const arrCat = from => fetchBlob(`/api/pubs/file?as=catalog&src=${encodeURIComponent(from)}`, { kind: "publication", name: "Page" }).then(b => b.text()).then(t => JSON.parse(t));
async function arrGo(k) { $("#arrmenu").hidden = true;
  if (k === "text") { arrInsert(arrNew({ k: "text" })); const t = $("#arrtext"); if (t) t.focus(); return; }
  if (k === "image") return $("#arrpick").click();
  if (k === "article") { const r = await storyPick({ cat: arrCat, mode: "article", memo: "arr", levels: ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"] }); if (!r) return; [...r.items, ...(r.more || []).flatMap(m => m.items)].reverse().forEach(it => { const a = arrNew({ headline: it.label, body: it.t || "", url: it.u || "", byline: it.by || "", ev: it.key }); arrInsert(a); }); } }
function arrMenu(x, y) { const M = $("#arrmenu"); M.innerHTML = ARR_TOOLS.map(([k, t]) => `<button type="button" data-ago="${k}">${edIco(k)}<span>${t}</span></button>`).join(""); M.hidden = false; M.style.position = "fixed"; M.style.left = Math.min(innerWidth - M.offsetWidth - 8, x + 4) + "px"; M.style.top = Math.min(innerHeight - M.offsetHeight - 8, y + 4) + "px"; }
function arrOne(id, patch) { const P = arrPage(); P.ev ||= {}; P.ev[id] = { ...(P.ev[id] || {}), ...patch }; arrApply(); arrSave(); arrPanel(); }
function arrCards(P) { const c = P.card || {}, f = P.f || {}, seg = (k, obj, cur) => `<div class="edsz">${Object.entries(obj).map(([v, t]) => `<button data-card="${k}" data-v="${v}"${String(cur || "") === v ? ' class="on"' : ""}>${t}</button>`).join("")}</div>`;
  return ARR.tab === "Cards" ? `<h3>Every story on this page</h3><label class="small">Columns</label>${seg("cols", { 0: "Auto", 1: "1", 2: "2", 3: "3", 4: "4" }, c.cols || 0)}<label class="small">Image</label>${seg("ip", ARR_SPOTS, c.ip)}<label class="small">Shows</label>${seg("len", ARR_LENS, c.len)}
      <label class="small">Every block</label><div class="edsz">${Object.entries(ARR_WIDTHS).reverse().map(([w, t]) => `<button data-allw="${w}">${t}</button>`).join("")}</div>`
    : `<h3>Leave out of this page</h3><div class="edsz edlv">${["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].map(k => `<button data-flv="${k}"${(f.lv || []).includes(k) ? "" : ' class="on"'}>${k[0] + k.slice(1).toLowerCase()}</button>`).join("")}</div><label class="small lw">Words<input data-fw="has" value="${esc(f.has || "")}" placeholder="sport, weather"></label>${ARR.cutn ? `<p class="small muted">${ARR.cutn} left out</p>` : ""}`; }
const ARR_SPOTS = { "": "As set", top: "On top", left: "Left", right: "Right", none: "No image" }, ARR_LENS = { "": "As set", head: "Headline only", short: "With source", full: "Everything" };
function arrPanel() {
  const box = $("#arrpanel"); if (!ARR.on) { box.hidden = true; return; }
  box.hidden = false;
  const a = document.activeElement; if (box.contains(a) && a.matches("textarea, input:not([type=checkbox]):not([type=file])")) { ARR.pend = true; return; }
  ARR.pend = false;
  const P = arrPage(), bl = arrBlocks(arrCur()), cur = bl.find(x => x.key === ARR.sel), b = cur ? P.b[cur.key] || {} : {};
  const tabs = `<div class="edsub">${["Page", "Cards", "Filter"].map(k => `<button data-atab="${k}"${ARR.tab === k ? ' class="on"' : ""}>${k}</button>`).join("")}</div>`, one = ARR.story ? (P.ev || {})[ARR.story] || {} : null, seg1 = (k, obj, cur_) => `<div class="edsz">${Object.entries(obj).map(([v, t]) => `<button data-st1="${k}" data-v="${v}"${String(cur_ || "") === v ? ' class="on"' : ""}>${t}</button>`).join("")}</div>`, storyPane = one ? `<h3>This story</h3><label class="small">Image</label>${seg1("ip", ARR_SPOTS, one.ip)}<label class="small">Shows</label>${seg1("len", ARR_LENS, one.len)}<label class="small">Wide</label>${seg1("w", { 0: "One", 2: "Two", 3: "Three", 4: "Four" }, one.w || 0)}` : "";
  const sel = (f, obj, v, none) => `<select data-f="${f}">${none ? `<option value="">${none}</option>` : ""}${Object.entries(obj).map(([k, t]) => `<option value="${k}"${String(k) === String(v || "") ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
  const tones = { bw: "Black and white", inv: "White on black" }, ed = P.articles.find(x => x.id === ARR.art);
  if (ARR.tab !== "Page") { arrPopDraw(storyPane, "", "", null); box.innerHTML = `<div class="dlg-h"><h2>Arrange page</h2><span class="spacer"></span><button class="primary" id="arrdone">Done</button></div><div class="dlg-b">${tabs}${storyPane}${arrCards(P)}</div>`; return; }
  const blockPane = cur ? `<h3>${esc(cur.label)}</h3><div class="edsz">${Object.entries(ARR_WIDTHS).reverse().map(([w, t]) => `<button data-w="${w}"${+b.w === +w || (!b.w && +w === 12) ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
      <div class="form edf"><label>Tone${sel("tone", tones, b.tone, "As the page")}</label><label>Type${sel("z", { 80: "80%", 90: "90%", 110: "110%", 125: "125%", 150: "150%" }, b.z, "100%")}</label>
      <label>Height${sel("h", { 240: "240", 360: "360", 520: "520", 720: "720" }, b.h, "Auto")}</label></div>
      <label class="small lc"><input type="checkbox" data-c="hide"${b.hide ? " checked" : ""}> Hide</label><label class="small lc"><input type="checkbox" data-c="noimg"${b.noimg ? " checked" : ""}> No images</label>
      <div class="row" style="margin:6px 0"><button data-mv="-1">Move up</button><button data-mv="1">Move down</button></div>
      <label class="small lw">Comment<textarea data-n="note" rows="2">${esc(b.note || "")}</textarea></label>` : "";
  const artPane = ed && ed.k === "text" ? `<label class="small lw">Text<textarea id="arrtext" data-a="body" rows="7">${esc(ed.body)}</textarea></label><div class="row" style="margin-top:6px"><button id="arrdel">Remove</button></div>` : ed ? `<label class="small lw">Headline<input data-a="headline" value="${esc(ed.headline)}"></label><label class="small lw">Byline<input data-a="byline" value="${esc(ed.byline)}"></label>
      <label class="small lw">Text<textarea data-a="body" rows="7">${esc(ed.body)}</textarea></label><label class="small lw">Link<input data-a="url" type="url" value="${esc(ed.url)}"></label>
      <label class="small lw">Last day<input data-a="until" type="date" value="${esc(ed.until)}"></label><label class="small lw">Image<input id="arrimg" type="file" accept="image/*"></label><label class="small">Image place</label><div class="edsz">${Object.entries({ "": "On top", left: "Left", right: "Right", none: "No image" }).map(([v, t]) => `<button data-aip="${v}"${(ed.ip || "") === v ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
      <div class="row" style="margin-top:6px">${ed.img ? `<button id="arrnoimg">Remove image</button>` : ""}<button id="arrdel">Delete article</button></div>` : "";
  arrPopDraw(storyPane, blockPane, artPane, ed);
  box.innerHTML = `<div class="dlg-h"><h2>Arrange page</h2><span class="spacer"></span><button class="primary" id="arrdone">Done</button></div><div class="dlg-b">${tabs}${storyPane}${blockPane}
    <h3>On this page</h3><div class="edlist">${[...bl].sort((x, y) => +x.el.style.order - +y.el.style.order).map(x => `<button data-pick="${esc(x.key)}"${x.key === ARR.sel ? ' class="on"' : ""}>${(P.b[x.key] || {}).hide ? "(hidden) " : ""}${esc(x.label)}</button>`).join("")}</div>
    ${(P.pin || []).length ? `<h3>Pinned stories</h3><div class="stlist">${P.pin.map(x => `<div><span>${esc(x.title)}</span>${stAct("unpin", x.id, x.title)}</div>`).join("")}</div>` : ""}
    ${(P.hide || []).length ? `<h3>Hidden stories</h3><div class="stlist">${P.hide.map(x => `<div><span>${esc(x.title)}</span>${stAct("show", x.id, x.title)}</div>`).join("")}</div>` : ""}
    <h3>Page</h3><div class="form edf"><label>Tone<select data-p="tone"><option value="">Colour</option>${Object.entries(tones).map(([k, t]) => `<option value="${k}"${P.tone === k ? " selected" : ""}>${t}</option>`).join("")}</select></label></div>
    <label class="small lw">Title<input data-p="title" value="${esc(P.title)}"></label><label class="small lw">Footer<textarea data-p="foot" rows="2">${esc(P.foot)}</textarea></label>
    <h3>Articles</h3><div class="edlist">${P.articles.map(x => `<button data-art="${esc(x.id)}"${x.id === ARR.art ? ' class="on"' : ""}>${esc(x.headline || "Untitled")}</button>`).join("")}</div>
    <div class="row" style="margin-top:4px"><button id="arrnew">New article</button></div>
    ${ARR.pop && !ARR.story && !$("#arrpop").hidden ? "" : artPane}
    <div class="row" style="margin-top:14px"><button id="arrreset">Put this page back</button></div></div>`;
}
// Tapping a block, a story or an article while arranging opens its options beside it, as the panel has them.
function arrPopAt(el) { ARR.pop = el || null; arrPanel(); }
function arrPopDraw(storyPane, blockPane, artPane, ed) { const B = $("#arrpop"), el = ARR.pop;
  if (!ARR.on || !el || !el.isConnected || ARR.drag && ARR.drag.on || ARR.sd && ARR.sd.on) { B.hidden = true; return; }
  const a = document.activeElement; if (B.contains(a) && a.matches("textarea, input:not([type=checkbox]):not([type=file])")) { ARR.pend = true; return; }
  const h = ARR.story ? storyPane : ed ? artPane + blockPane : blockPane; if (!h) { B.hidden = true; return; }
  B.innerHTML = `<div class="pkh"><span class="spacer"></span><button type="button" class="ghost" data-apx="1" aria-label="Close">✕</button></div>${h}`; B.hidden = false;
  const r = el.getBoundingClientRect(), w = B.offsetWidth, ht = B.offsetHeight, right = $("#arrpanel").hidden ? innerWidth : $("#arrpanel").getBoundingClientRect().left;
  let x = Math.min(r.left, right - w - 8), y = r.bottom + 6; if (y + ht > innerHeight - 8) y = Math.max(8, r.top - ht - 6); if (y + ht > innerHeight - 8) y = Math.max(8, innerHeight - ht - 8);
  B.style.left = Math.max(8, x) + "px"; B.style.top = y + "px"; }
function arrSet(key, patch) { const P = arrPage(); P.b[key] = { ...(P.b[key] || {}), ...patch }; arrApply(); arrSave(); }
function arrToggle(on) { ARR.on = on; ARR.story = null; ARR.pop = null; $("#arrpop").hidden = true; if (on) ARR.undo = [JSON.stringify(ARR.pages[arrName()] || null)]; if (!on) { ARR.sel = null; $("#arrmenu").hidden = true; const P = ARR.pages[arrName()]; if (P && !P.order.length && !Object.keys(P.b).length && !P.title && !P.foot && !P.tone && !P.articles.length && !(P.pin || []).length && !(P.hide || []).length && !(P.sort || []).length && !Object.keys(P.ev || {}).length && !Object.values(P.card || {}).some(Boolean) && !(P.f || {}).has && !((P.f || {}).lv || []).length) delete ARR.pages[arrName()]; } document.body.classList.toggle("arring", on); $("#arrbtn").setAttribute("aria-pressed", on); arrApply(); arrPanel(); arrBar(); }
function arrShown() { ARR.sel = null; ARR.art = null; ARR.story = null; ARR.pop = null; $("#arrpop").hidden = true; arrApply(); if (ARR.on) { arrPage(); ARR.undo = [JSON.stringify(ARR.pages[arrName()] || null)]; arrPanel(); arrBar(); } }
$("#arrbtn").onclick = () => { if (ARR.on) return arrToggle(false); arrPage(); arrToggle(true); };
const arrBlockAt = t => { const v = arrCur(); if (!v || !t.closest || !v.contains(t)) return null; const L = arrBlocks(v);
  for (let x = t; x && x !== v; x = x.parentElement) { const b = L.find(q => q.el === x); if (b) return b; } return null; };
const main_ = $("main");
// While arranging, the page is a board: a press picks a block up, and nothing in it opens or follows.
main_.addEventListener("click", e => { if (ARR.on) { e.preventDefault(); e.stopPropagation(); } }, true);
main_.addEventListener("pointerdown", e => { if (!ARR.on || e.target.closest("[data-pinact]")) return; $("#arrmenu").hidden = true; if (ARR.pop) { ARR.pop = null; $("#arrpop").hidden = true; }
  if (e.target.closest(".arradd") || e.target === arrCur()) { e.preventDefault(); e.stopPropagation(); arrMenu(e.clientX, e.clientY); return; }
  // A story takes a press of its own: it can be picked and dragged, and the others make room. Its block moves by its tag.
  const ev = !e.target.closest(".arrtag") && e.target.closest("[data-ev]"), st = ev && !ev.matches("button") && arrCur().contains(ev) && !ev.closest(".pgpins") ? ev : null;
  if (st) { e.preventDefault(); e.stopPropagation(); ARR.story = st.dataset.ev; ARR.sel = null; ARR.pop = st; arrApply(); arrPanel(); ARR.sd = { el: st, on: false, x: e.clientX, y: e.clientY }; return; }
  const b = arrBlockAt(e.target); if (!b) return;
  e.preventDefault(); e.stopPropagation(); ARR.sel = b.key; ARR.story = null; ARR.art = b.el.dataset.arr && arrPage().articles.some(a => a.id === b.el.dataset.arr) ? b.el.dataset.arr : null; ARR.pop = b.el; arrApply(); arrPanel();
  const r = b.el.getBoundingClientRect(), rs = e.clientX > r.right - 16 && e.clientY > r.bottom - 16;
  if (e.pointerType === "touch" && !rs && !e.target.closest(".arrtag")) return;
  ARR.drag = { b, rs, on: false, x: e.clientX, y: e.clientY, to: null, after: false }; }, true);
addEventListener("pointermove", e => { const S = ARR.sd;
  if (S) { if (!S.on) { if (Math.abs(e.clientX - S.x) + Math.abs(e.clientY - S.y) < 5) return; S.on = true; S.el.classList.add("stdrag"); $("#arrpop").hidden = true; }
    if (e.clientY < 50) scrollBy(0, -16); else if (e.clientY > innerHeight - 50) scrollBy(0, 16);
    const o = document.elementFromPoint(e.clientX, e.clientY), t = o && o.closest("[data-ev]"); if (!t || t === S.el || t.parentNode !== S.el.parentNode) return;
    const box = S.el.parentNode, kids = [...box.children]; if (kids.indexOf(S.el) < kids.indexOf(t)) t.after(S.el); else t.before(S.el); return; }
  const D = ARR.drag; if (!D) return;
  if (!D.on) { if (Math.abs(e.clientX - D.x) + Math.abs(e.clientY - D.y) < 5) return; D.on = true; D.b.el.classList.add("arrgrab"); $("#arrpop").hidden = true; ARR.pop = null; }
  if (e.clientY < 50) scrollBy(0, -16); else if (e.clientY > innerHeight - 50) scrollBy(0, 16);
  if (D.rs) { const r = D.b.el.getBoundingClientRect(), V = arrCur().getBoundingClientRect(), w = Math.round((e.clientX - r.left) / V.width * 12);
    D.w = [2, 3, 4, 5, 6, 7, 8, 9, 10, 12].reduce((a, c) => Math.abs(c - w) < Math.abs(a - w) ? c : a, 12); D.b.el.style.gridColumn = `span ${D.w}`; return; }
  $$(".arrto").forEach(x => x.classList.remove("arrto", "arrend"));
  const others = arrBlocks(arrCur()).filter(x => x.el !== D.b.el && x.el.offsetParent);
  let best = null, gap = 1e9;
  for (const o of others) { const r = o.el.getBoundingClientRect(), dx = Math.max(r.left - e.clientX, 0, e.clientX - r.right), dy = Math.max(r.top - e.clientY, 0, e.clientY - r.bottom), g = dx + dy * 2; if (g < gap) { gap = g; best = { o, r }; } }
  if (!best) return;
  D.to = best.o; D.after = e.clientY > best.r.top + best.r.height * .66 || (e.clientX > best.r.left + best.r.width / 2 && e.clientY > best.r.top && e.clientY < best.r.bottom && best.r.width < arrCur().clientWidth * .8);
  best.o.el.classList.add("arrto"); best.o.el.classList.toggle("arrend", D.after); });
function arrDrop() { const S = ARR.sd; ARR.sd = null;
  if (S && S.on) { S.el.classList.remove("stdrag"); const P = arrPage(), ids = [...S.el.parentNode.children].filter(x => x.dataset.ev).map(x => x.dataset.ev); P.sort = [...(P.sort || []).filter(k => !ids.includes(k)), ...ids]; arrApply(); arrSave(); return; }
  const D = ARR.drag; ARR.drag = null; if (!D) return; D.b.el.classList.remove("arrgrab"); $$(".arrto").forEach(x => x.classList.remove("arrto", "arrend")); if (!D.on) return;
  if (D.rs) { arrSet(D.b.key, { w: D.w === 12 ? 0 : D.w }); arrPanel(); return; }
  if (!D.to) return;
  const P = arrPage(), order = arrBlocks(arrCur()).sort((x, y) => +x.el.style.order - +y.el.style.order).map(x => x.key).filter(k => k !== D.b.key);
  order.splice(order.indexOf(D.to.key) + (D.after ? 1 : 0), 0, D.b.key); P.order = order; arrApply(); arrSave(); arrPanel(); }
addEventListener("pointerup", arrDrop); addEventListener("pointercancel", arrDrop);
const arrBox = $("#arrpanel");
const arrPop_ = $("#arrpop");
const arrInput = e => { if (e.target.id === "arrtext") { arrPage().articles.find(x => x.id === ARR.art).body = e.target.value; arrApply(); } };
[arrBox, arrPop_].forEach(el => el.addEventListener("input", arrInput));
$("#arrbar").addEventListener("click", e => { const t = e.target.closest("button"); if (!t) return; if (t.dataset.ago) return arrGo(t.dataset.ago); if (t.dataset.aundo) return arrUndo(); if (t.dataset.atab) { ARR.tab = ARR.tab === t.dataset.atab ? "Page" : t.dataset.atab; arrBar(); arrPanel(); } });
$("#arrmenu").addEventListener("click", e => { const t = e.target.closest("[data-ago]"); if (t) arrGo(t.dataset.ago); });
$("#arrpick").onchange = e => { const f = e.target.files[0]; e.target.value = ""; if (f) arrShrink(f).then(img => arrInsert(arrNew({ img }))).catch(err => toast(err.message)); };
// Late enough that the press that moved the focus lands on its button before the panel is drawn again.
[arrBox, arrPop_].forEach(el => el.addEventListener("focusout", () => { if (ARR.pend) setTimeout(arrPanel, 300); }));
const arrClick = async e => { const t = e.target, D = t.dataset, P = arrPage();
  if (D.apx) { ARR.pop = null; return arrPanel(); }
  if (t.id === "arrdone") { if (ARR.pages[arrName()]) arrSave(true); return arrToggle(false); }
  if (D.atab) { ARR.tab = D.atab; arrBar(); return arrPanel(); }
  if (D.card) { P.card = { ...(P.card || {}), [D.card]: D.card === "cols" ? +D.v : D.v }; arrApply(); arrSave(); return arrPanel(); }
  if (D.st1) return arrOne(ARR.story, { [D.st1]: D.st1 === "w" ? +D.v : D.v });
  if (D.flv) { const lv = (P.f || {}).lv || []; P.f = { ...(P.f || {}), lv: lv.includes(D.flv) ? lv.filter(k => k !== D.flv) : [...lv, D.flv] }; arrApply(); arrSave(); return arrPanel(); }
  if (D.allw) { arrBlocks(arrCur()).filter(x => !x.el.matches(".vhead")).forEach(x => { P.b[x.key] = { ...(P.b[x.key] || {}), w: +D.allw === 12 ? 0 : +D.allw }; }); arrApply(); arrSave(); return arrPanel(); }
  if (D.aip != null) { P.articles.find(x => x.id === ARR.art).ip = D.aip; arrApply(); arrSave(); return arrPanel(); }
  if (D.w) { arrSet(ARR.sel, { w: +D.w === 12 ? 0 : +D.w }); return arrPanel(); }
  if (D.mv) { const order = arrBlocks(arrCur()).sort((x, y) => +x.el.style.order - +y.el.style.order).map(x => x.key), i = order.indexOf(ARR.sel), j = i + +D.mv;
    if (j < 0 || j >= order.length) return; [order[i], order[j]] = [order[j], order[i]]; P.order = order; arrApply(); arrSave(); return arrPanel(); }
  if (D.pick) { ARR.sel = D.pick; arrApply(); arrBlocks(arrCur()).find(x => x.key === D.pick)?.el.scrollIntoView({ block: "center" }); return arrPanel(); }
  if (D.art) { ARR.pop = null; ARR.art = ARR.art === D.art ? null : D.art; return arrPanel(); }
  if (t.id === "arrnew") { const id = "art-" + Date.now().toString(36); P.articles.push({ id, headline: "New article", byline: "", body: "", url: "", img: "", until: "", s: "desk", ts: Math.floor(Date.now() / 1000) }); ARR.art = id; arrApply(); arrSave(); return arrPanel(); }
  if (t.id === "arrnoimg") { P.articles.find(x => x.id === ARR.art).img = ""; arrApply(); arrSave(); return arrPanel(); }
  if (t.id === "arrdel" && await confirmDo("Delete this article?", "", "Delete")) { P.articles = P.articles.filter(x => x.id !== ARR.art); ARR.art = null; arrApply(); arrSave(); return arrPanel(); }
  if (t.id === "arrreset" && await confirmDo("Put this page back?", "<p>Its order, sizes, tones, comments, footer, articles, and pinned and hidden stories go.</p>", "Put back")) {
    delete ARR.pages[arrName()]; arrSave(); arrToggle(false); arrCur().querySelectorAll(":scope > [data-arr], :scope > .pgfoot, :scope > .pghid, .pghidc").forEach(x => x.remove()); arrBlocks(arrCur()).forEach(x => { x.el.style.cssText = ""; x.el.dataset.tone = ""; x.el.classList.remove("arrhide", "arrnoimg"); }); arrApply(); showView(view()); }
};
[arrBox, arrPop_].forEach(el => el.addEventListener("click", arrClick));
const arrChange = e => { const t = e.target, D = t.dataset, P = arrPage();
  if (D.f) arrSet(ARR.sel, { [D.f]: D.f === "tone" ? t.value : +t.value || 0 });
  else if (D.c) arrSet(ARR.sel, { [D.c]: t.checked });
  else if (D.n) arrSet(ARR.sel, { [D.n]: t.value });
  else if (D.p) { P[D.p] = t.value; arrApply(); arrSave(); }
  else if (D.fw) { P.f = { ...(P.f || {}), [D.fw]: t.value }; arrApply(); arrSave(); arrPanel(); }
  else if (D.a) { P.articles.find(x => x.id === ARR.art)[D.a] = t.value; arrApply(); arrSave(); }
  else if (t.id === "arrimg" && t.files[0]) arrShrink(t.files[0]).then(img => { P.articles.find(x => x.id === ARR.art).img = img; arrApply(); arrSave(); arrPanel(); }).catch(err => toast(err.message));
};
[arrBox, arrPop_].forEach(el => el.addEventListener("change", arrChange));
arrPop_.addEventListener("pointerdown", e => e.stopPropagation());
document.addEventListener("keydown", e => { if (e.key === "Escape" && ARR.pop) { ARR.pop = null; arrPanel(); } });
// A picture is shrunk here, in the browser, so a phone photo fits what is kept inline.
function arrShrink(file) { return new Promise((ok, no) => { const fr = new FileReader(), im = new Image();
  // Read as a data: address: the page's security policy turns away blob: pictures.
  im.onerror = fr.onerror = () => no(new Error("That file is not a picture"));
  im.onload = () => { const k = Math.min(1, 1100 / im.width), c = document.createElement("canvas"); c.width = im.width * k; c.height = im.height * k;
    c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
    for (const q of [.8, .65, .5, .35]) { const d = c.toDataURL("image/jpeg", q); if (d.length <= 340000) return ok(d); }
    no(new Error("That picture is too large")); };
  fr.onload = () => { im.src = fr.result; };
  fr.readAsDataURL(file); }); }
/* ================= confirm dialog ================= */
// A confirm step for anything hard to undo. With `word`, the button stays off until it is typed.
/* A notice before turning on anything that could harm this address's reputation (sites or their networks marking it as
   a bot, an ISP flagging it). Shown each time such a feature is turned on; turning one off asks nothing. */
const IP_NOTICE = {
  chrome: ["Chrome for walled sites", "These sites refuse plain requests to keep crawlers out. Opening them in Chrome from your connection can get your address marked as a bot by the site or the network in front of it (Cloudflare and others), so other sites behind that network may start showing you checks too, and some ISPs flag it. Piquet opens one page at a time, only while plain requests stay walled, and leaves a site alone for 7 days after it shows Chrome a bot check.", "Turn on"],
  identity: ["Crawling as a browser", "As a browser, Piquet no longer says it is a program. Sites that would refuse a named crawler then see many ordinary-looking visits from your address, which is what bot detection looks for: your address can be marked or blocked, and your ISP may flag it. Named crawling is the safe choice.", "Crawl as a browser"],
  piqb: ["PIQB reading sources", "Each Monday at 06:30 PIQB reads the source pages of the new PROSE issue that it has not kept a copy of, at most 60, 20 seconds apart, and keeps each one so it is not read again. Sites that refuse scripts are not asked; their archived copies are read instead. Not while Piquet is stopped, pulls are paused or the data budget is spent.", "Turn on"],
  fetch: ["Fetch sources", "Each listed document is opened once in headless Chrome, 20 seconds apart, then Piquet stops. A site that shows a bot check is left alone for 7 days and its archived copy is read instead. Some of these sites ask automated readers to stay away; each sees one visit from your address.", "Continue"]
};
function ipNotice(kind) {
  const [t, body, label] = IP_NOTICE[kind];
  return confirmDo(`${t}: your address's reputation`, `<p>${esc(body)}</p>`, label);
}
/* IP reputation, an estimate from Piquet's own replies: a ring by the logo and on the Settings Dashboard; a click shows
   the score, the level and every reason it was marked down. */
const IPR = { d: null, at: 0 };
function iprRing(d, cls) {
  const sc = d.score == null ? 0 : d.score, c = 2 * Math.PI * 12, on = c * sc / 100;
  return `<svg viewBox="0 0 30 30" class="${cls || ""}" aria-hidden="true"><circle class="iptrack" cx="15" cy="15" r="12" fill="none" stroke-width="3"/>
    <circle class="iparc" cx="15" cy="15" r="12" fill="none" stroke-width="3" stroke-linecap="round" stroke-dasharray="${on.toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 15 15)"/>
    <text x="15" y="18.2" text-anchor="middle">${d.score == null ? "–" : sc}</text></svg>`;
}
async function iprLoad() {
  try { IPR.d = await api("/api/ipreputation"); IPR.at = Date.now(); } catch (_) { $$("[data-iprep]").forEach(b => b.hidden = true); return; }
  const d = IPR.d;
  $$("[data-iprep]").forEach(b => { b.hidden = false; b.className = `iprep ${d.tone}${b.classList.contains("intop") ? " intop" : ""}`; b.innerHTML = iprRing(d);
    b.setAttribute("aria-label", `IP reputation, estimate: ${d.score == null ? d.level : d.score + " of 100, " + d.level}. Show why`); b.onclick = iprOpen; });
}
function iprHtml(d) {
  const c = d.counts || {};
  const tr = d.trend || [], moved = d.moved || [];
  const spark = tr.length > 1 ? (() => { const w = 140, h = 28, xs = i => (i * w / (tr.length - 1)).toFixed(1), ys = v => (h - 2 - v * (h - 4) / 100).toFixed(1);
    return `<svg class="iprspark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="Estimate, last ${tr.length} days: ${tr.map(x => x.score).join(", ")}">
      <polyline fill="none" stroke="currentColor" stroke-width="1.6" points="${tr.map((x, i) => `${xs(i)},${ys(x.score)}`).join(" ")}"/></svg>`; })() : "";
  return `<div class="iprbig"><span class="iprep ${d.tone}">${iprRing(d)}</span><div><b>${d.score == null ? esc(d.level) : `${d.score} of 100 · ${esc(d.level)}`}</b>
      <div class="small muted">Estimate${d.range ? ` · likely ${d.range[0]}–${d.range[1]}, ${esc(d.confidence)} confidence` : ""}${d.yesterday != null ? ` · yesterday ${d.yesterday}` : ""}</div></div>${spark}</div>
    ${moved.length ? `<p class="small"><b>Since yesterday:</b> ${moved.slice(0, 4).map(m => `${esc(m.text.split(" (")[0])} ${m.change > 0 ? "+" : "−"}${Math.abs(m.change)}`).join(" · ")}</p>` : ""}
    <p class="small">${esc(d.how || "")}</p>
    <ul class="small">${(d.reason_rows || d.reasons.map(t => ({ text: t }))).map(r => `<li>${esc(r.text)}${r.minus ? ` <b>(−${r.minus})</b>` : ""}${r.doc ? ` <a href="${esc(r.doc)}" target="_blank" rel="noopener noreferrer">source</a>` : ""}</li>`).join("")}</ul>
    ${d.abuseipdb ? `<p class="small">AbuseIPDB: ${n(d.abuseipdb.score)} of 100 abuse confidence for ${esc(d.abuseipdb.ip)}, ${n(d.abuseipdb.reports)} reports in 90 days.</p>` : ""}
    <p class="small muted">${n(c.requests || 0)} requests to ${n(c.sites || 0)} sites, last ${n(c.hours || 24)} hours · banned ${n(c.sites_ip_ban || 0)} · network flags ${n(c.network_flag || 0)} · bot checks ${n(c.sites_challenge || 0)} sites · slow down ${n(c.rate || 0)} · site rules ${n(c.sites_site_rule || 0)} sites · usual refusals ${n(c.sites_usual || 0)} sites · service limits ${n(c.api_refusals || 0)} · slower ${n(c.slow_sites || 0)} of ${n(c.judged_sites || 0)} sites · dropped ${n(c.drops || 0)}${c.drops_dns ? ` (${n(c.drops_dns)} name lookups)` : ""}</p>
    ${(d.basis || []).length ? `<p class="small faint">Signs as documented by ${d.basis.map(b => `<a href="${esc(b.url)}" target="_blank" rel="noopener noreferrer">${esc(b.label)}</a>`).join(", ")}.</p>` : ""}
    ${d.guard ? `<p class="small muted">Never fetched (flagged by your ISP): ${d.guard.flagged.map(esc).join(", ")}${d.guard.chrome_refused.length ? `. Chrome is leaving alone: ${d.guard.chrome_refused.map(x => esc(x.host)).join(", ")}` : ""}.</p>` : ""}`;
}
async function iprOpen() {
  if (!IPR.d || Date.now() - IPR.at > 60000) await iprLoad();
  if (!IPR.d) return;
  iprShow("IP reputation (estimate)", `<div class="iprdlg">${iprHtml(IPR.d)}</div>`, false);
}
function iprShow(title, html, pause) {
  const dl = $("#iprdlg"), pb = $("#iprpause");
  $("#iprh").textContent = title; $("#iprb").innerHTML = html; $("#iprmsg").textContent = "";
  pb.hidden = !pause; pb.disabled = false;
  pb.onclick = async () => { pb.disabled = true; try { await post("/api/system/pause", { on: true }); toast("All pulls paused"); dl.close(); poll(); } catch (e) { $("#iprmsg").textContent = e.message; pb.disabled = false; } };
  if (!dl.open) dl.showModal();
}
// The estimate fell fast (3 points in 5 minutes, watched on the host once a minute): warn once on each device.
async function iprDrop(dr, paused) {
  if (!dr || localStorage.getItem("ipr_drop_seen") === dr.id || document.querySelector("dialog[open]")) return;
  localStorage.setItem("ipr_drop_seen", dr.id);
  await iprLoad();
  iprShow("IP reputation falling", `<div class="note"><b>The estimate fell ${n(dr.from - dr.to)} points in ${n(dr.minutes)} minutes: ${n(dr.from)} to ${n(dr.to)}.</b>
      ${(dr.why || []).length ? `<ul class="small" style="margin:6px 0 0">${dr.why.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}</div>
    ${IPR.d ? `<div class="iprdlg">${iprHtml(IPR.d)}</div>` : ""}`, !paused && accCan("system"));
}
function confirmDo(title, html, label, word) {
  return new Promise(res => {
    $("#cfmh").textContent = title;
    $("#cfmb").innerHTML = html + (word ? `<label class="small muted" style="display:grid;gap:6px;margin-top:12px">Type <b style="color:var(--text)">${esc(word)}</b> to confirm<input type="text" id="cfmw" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="${esc(word)}"></label>
      <p class="small faint" style="margin:6px 0 0">The ${esc(label)} button turns on once it matches.</p>` : "");
    $("#cfmmsg").textContent = "";
    const go = $("#cfmgo"); go.textContent = label; go.disabled = !!word;
    if (word) { $("#cfmw").oninput = e => go.disabled = e.target.value.trim().toUpperCase() !== word;
      $("#cfmw").onkeydown = e => { if (e.key === "Enter" && !go.disabled) { e.preventDefault(); go.click(); } }; }
    const done = v => { $("#cfmdlg").close(); go.onclick = null; res(v); };
    go.onclick = () => done(true);
    $("#cfmdlg").onclose = () => res(false);
    $("#cfmdlg").showModal(); (word ? $("#cfmw") : go).focus();
  });
}
/* ================= data before it is spent ================= */
// Picks a save adds: new items in a list, a word field filled, a switch turned on.
function addedPicks(cur, patch) { let n = 0;
  for (const [k, v] of Object.entries(patch)) { const was = cur[k];
    if (Array.isArray(v)) n += v.filter(x => !(was || []).some(y => JSON.stringify(y) === JSON.stringify(x) || (y && x && y.text && y.text === x.text))).length;
    else if (typeof v === "string") n += v && v !== was ? 1 : 0;
    else if (v === true && !was) n += 1;
    else if (v && typeof v === "object") n += addedPicks(was || {}, v); }
  return n; }
// Everything pressed that downloads (Update, Refresh, Pull, a new topic, focus, page or source) shows
// what it will use first, and runs only once approved. what: the kind of action; q: its query; body: a draft.
const mbTxt = mb => mb == null ? "–" : mb >= 1000 ? (mb / 1000).toFixed(2) + " GB" : mb >= 10 ? Math.round(mb) + " MB" : mb >= 1 ? mb.toFixed(1) + " MB" : Math.max(1, Math.round(mb * 1000)) + " KB";
async function askData(what, q = {}, body, label = "Run") {
  let e;
  try { const qs = new URLSearchParams({ what, ...q }).toString();
    e = body ? await post(`/api/estimate?${qs}`, body) : await api(`/api/estimate?${qs}`); }
  catch (err) { toast(err.message); return false; }
  return new Promise(res => {
    const cost = (x, m) => x != null ? ` · ${money(x)}${m ? " a month" : ""}` : "";
    $("#askh").textContent = e.title || "Data this will use";
    $("#askb").innerHTML = `<div class="tbl"><table class="asktbl"><tbody>${e.lines.map(x => `<tr><td>${esc(x.label)}${x.basis && x.basis !== "estimate" ? ` <span class="faint small">${esc(x.basis)}</span>` : ""}</td><td class="num">${mbTxt(x.mb)}</td></tr>`).join("")}</tbody>
        ${e.lines.length ? `<tfoot><tr><th>Now</th><th class="num">${mbTxt(e.mb)}${cost(e.cost)}</th></tr></tfoot>` : ""}</table></div>
      ${e.month_gb ? `<p class="askmonth">Then about <b>${gbTxt(e.month_gb)} GB a month</b>${cost(e.month_cost, true)}</p>` : ""}
      ${e.left_mb != null ? `<p class="small ${e.over ? "err" : "muted"}">${mbTxt(e.left_mb)} left under the cap${e.over ? (e.strict ? ". A strict cap stops it at the line." : ". It runs past the cap.") : ""}</p>` : ""}
      ${e.blocked ? `<p class="small err">${esc(e.blocked)}</p>` : ""}`;
    $("#askmsg").textContent = "";
    const go = $("#askgo"); go.textContent = label; go.disabled = !!e.blocked;
    let done = false;
    const end = v => { if (done) return; done = true; go.onclick = null; if ($("#askdlg").open) $("#askdlg").close(); res(v); };
    go.onclick = () => end(true);
    $("#askdlg").onclose = () => end(false);
    $("#askdlg").showModal(); go.focus();
  });
}
function overlay(title, html) { $("#ovh").textContent = title; $("#ovp").innerHTML = html; $("#overlay").classList.add("on"); }
async function waitBack(oldBuild) {
  for (let i = 0; i < 90; i++) {
    await new Promise(r => setTimeout(r, 2000));
    try { const s = await api("/api/status"); if (s && (!oldBuild || s.build)) { location.reload(); return; } } catch (_) {}
  }
  $("#ovp").innerHTML = "Piquet has not come back after three minutes. Check the service on the machine: <code>journalctl -u watch -n 50</code>";
}
function svcCtl(V) {
  if (!V) return "";
  const kind = { systemd: "systemd user service", launchd: "launch agent", task: "task at sign-in" }[V.kind] || "service";
  if (V.state === "machine") return `<div class="ctl"><b>Service</b><p>The machine's watch.service runs Piquet.</p></div>`;
  if (V.state === "unsupported") return `<div class="ctl"><b>Service</b><p>No systemd here. Start <code>${esc(V.run)}</code> from the system's startup list.</p></div>`;
  return `<div class="ctl"><b>Service</b><p>${V.state === "running" ? `Runs as a ${kind}.` : V.state === "installed" ? `A ${kind} is set up; this copy was started by hand.` : "Started by hand."}</p>
    ${V.state !== "running" ? `<button data-svc="install">${V.state === "installed" ? "Run under the service" : "Install as a service"}</button>` : ""}${V.state !== "off" ? `<button class="danger" data-svc="remove">Remove service…</button>` : ""}</div>`;
}
// Piquet's own window (intel.py app): whether it can open here, and opening it in the tray at sign-in (Linux).
function appCtl(A) {
  if (!A) return "";
  const need = !A.window ? "pip install pywebview pystray" : "";
  return `<div class="ctl"><b>Desktop app</b><p>${need ? `Opens in the browser until <code>${esc(need)}</code>.` : `Piquet in its own window${A.tray ? ", with a tray icon" : "; no tray icon here, so closing the window quits"}.`} The desktop and app menu launchers open it.</p>
    ${A.plat ? `<label class="small"><input type="checkbox" data-appauto${A.autostart ? " checked" : ""}> Open at sign-in</label>` : ""}</div>`;
}
document.addEventListener("change", async e => { const t = e.target.closest && e.target.closest("[data-appauto]"); if (!t) return;
  try { const r = await post("/api/system/app", { autostart: t.checked }); t.checked = r.autostart; toast(r.autostart ? "Piquet opens in the tray at sign-in" : "Piquet no longer opens at sign-in"); }
  catch (er) { t.checked = !t.checked; toast(er.message); } });
async function svcAct(what) {
  let V;
  try { V = (await api("/api/system")).svc; } catch (e) { toast(e.message); return; }
  if (what === "install") {
    const fresh = V.state === "off";
    if (!await confirmDo(fresh ? "Install as a service?" : "Run under the service?",
      `${fresh ? `<p>Writes <code>${esc(V.file)}</code> and sets Piquet to start ${V.kind === "systemd" ? "when the machine boots" : V.kind === "launchd" ? "when you log in" : "when you sign in"}, and to come back if it stops.</p>` : ""}
       <p>This copy stops and the service starts in its place. The page reloads when it is back.</p>`, fresh ? "Install" : "Hand over")) return;
    let r;
    try { r = await post("/api/system/service", { do: "install" }); } catch (e) { toast(e.message); return; }
    overlay("STARTING THE SERVICE", `Handing over to the service. This page reloads when it answers.`);
    for (let i = 0; i < 25; i++) {
      await new Promise(res => setTimeout(res, 2000));
      try { const s = await api("/api/system"); if (s && s.run_by !== "manual") { location.reload(); return; } } catch (_) {}
    }
    $("#ovp").innerHTML = `The service has not answered after 50 seconds. On the machine, start it with <code>${esc(r.start)}</code>. What happened is in <code>${esc(r.log)}</code>.`;
  } else if (what === "remove") {
    const stop = V.state === "running";
    if (!await confirmDo("Remove the service?", `<p>${V.kind === "task" ? "Deletes the task" : `Deletes <code>${esc(V.file)}</code>`}. Piquet's files and data stay.</p>${stop ? `<p>Piquet stops now. To start it again, on the machine run <code>${esc(V.run)}</code>.</p>` : ""}`, "Remove", stop ? "REMOVE" : "")) return;
    let r;
    try { r = await post("/api/system/service", { do: "remove" }); } catch (e) { toast(e.message); return; }
    if (r.stopped) overlay("PIQUET STOPPED", `The service is removed and Piquet has stopped. To start it again, on the machine run <code>${esc(r.run)}</code>.`);
    else { toast(r.lines.join(" ")); if (view() === "system") loadSystem(); }
  }
}
document.addEventListener("click", e => { const b = e.target.closest("[data-svc]"); if (!b) return; e.preventDefault(); svcAct(b.dataset.svc); });
async function sysAction(what) {
  $("#powmenu").classList.remove("on");
  if (what === "system") { location.hash = "#system"; return; }
  if (what === "restart") {
    if (!await confirmDo("Restart Piquet?", `<p>Piquet stops and starts again on the same code. A pull that is running is cut short and runs again on its schedule. Takes about 10 seconds.</p>`, "Restart")) return;
    try { const r = await post("/api/system/restart"); overlay("RESTARTING", `Piquet is starting again. This page reloads when it is back.`); waitBack(build); }
    catch (e) { toast(e.message); }
  } else if (what === "kill") {
    if (!await confirmDo("Force quit Piquet?", `<p>Piquet is killed at once, whatever it is doing. A pull or a build running is lost. The service starts it again in about 10 seconds.</p>`, "Force quit")) return;
    try { await post("/api/system/kill"); overlay("FORCE QUIT", `Piquet was killed. This page reloads when the service has started it again.`); waitBack(build); }
    catch (e) { toast(e.message); }
  } else if (what === "stop") {
    if (!await confirmDo("Stop Piquet?", `<p>Piquet stops working: no pulls, no briefs, no alerts, no pushes, and phone requests go unanswered. It stays stopped through updates and reboots.</p><p class="help">This page stays up so you can press <b>Resume</b>. Briefs whose time passes while stopped are not sent late. On the machine, <code>python3 intel.py resume</code> does the same.</p>`, "Stop Piquet", "STOP")) return;
    try { await post("/api/system/stop", { confirm: "STOP" }); $("#standbybar").hidden = false; toast("Piquet is stopped. Press Resume to start it again."); }
    catch (e) { toast(e.message); }
  } else if (what === "resume") {
    try { await post("/api/system/resume"); $("#standbybar").hidden = true; toast("Piquet resumed. Pulls start again on their schedule."); }
    catch (e) { toast(e.message); }
  } else if (what === "purge") {
    // Purged data can't be brought back, so it asks first and says what goes.
    if (!await confirmDo("Purge old data now?", `<p>Deletes article text and references past your retention, old briefs and crawl history, Chrome's caches, and what has been in Recently deleted over 30 days, then compacts the database. Settings, dossiers, handoffs and Chrome's cookies stay.</p><p>What is purged can't be brought back.</p>`, "Purge")) return;
    toast("Purging old data. This can take a minute.");
    try { const r = await api("/api/purge", { method: "POST" }); toast(`Purged. Data folder ${(r.before.data / 1e6).toFixed(0)} MB → ${(r.after.data / 1e6).toFixed(0)} MB.`); if (view() === "system") loadSystem(); }
    catch (e) { toast(e.message); }
  } else if (what === "sweep") {
    if (!await confirmDo("Clean sweep", `<p>Deletes <b>everything Piquet has stored</b>: every article and headline, brief, saved report, handoff, Simply Cyber report, social post, log entry, crawl history, data-use history, cache, and the Chrome profile with its cookies.</p>
      <p><b>Kept:</b> your settings (location, AO, priorities, regions, pages, data mode, sources, social accounts, watched topics, email) and every dossier with its topic and cipher, so subscribed phones keep working.</p>
      <p class="help">Pulls carry on at their usual times; nothing is re-downloaded all at once. Press Refresh to start sooner. This cannot be undone.</p>`, "Sweep everything", "SWEEP")) return;
    overlay("SWEEPING", "Deleting stored data and compacting the database…");
    try { const r = await post("/api/system/sweep", { confirm: "SWEEP" }); $("#overlay").classList.remove("on");
      toast(`Clean sweep done. Freed ${(r.freed / 1e6).toFixed(0)} MB.`); BRIEF = null; route(); poll(); }
    catch (e) { $("#overlay").classList.remove("on"); toast("Sweep failed: " + e.message); }
  }
}
document.addEventListener("click", e => { const b = e.target.closest("[data-sys]"); if (!b) return; e.preventDefault(); sysAction(b.dataset.sys); });

/* ================= live activity and pull controls ================= */
// The status at the top opens this: what is running with Stop, Skip and Pause, then every request
// Piquet sent with the reply it got, each step a pull took and each console line, newest first.
const clock = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const msTxt = ms => ms == null ? "" : ms >= 1000 ? (ms / 1000).toFixed(ms >= 10000 ? 0 : 1) + "s" : ms + "ms";
function ctlHtml(N, next) {
  if (!N) return "";
  const nextTxt = x => x.paused ? "paused" : x.every === "brief" ? "before each brief" : !x.every ? "off" : !x.at ? "–" : x.at <= Date.now() / 1000 ? "due now" : "in " + dur(x.at - Date.now() / 1000);
  let h = `<div class="ctlnow">`;
  if (N.standby) h += `<div class="row"><b class="err">Piquet is stopped.</b><span class="spacer"></span><button data-sys="resume">Resume</button></div></div>`;
  else {
    h += N.name ? `<div class="row"><span class="busy"><b>${esc(N.label)}</b></span><span class="muted small">running ${dur(Date.now() / 1000 - N.since)}</span></div>
        <div class="small" style="margin-top:4px">${esc(N.busy)}</div>
        ${N.wait ? `<div class="small wait">Waiting ${dur(N.wait.left)} more: ${esc(N.wait.why)}</div>` : ""}`
      : N.busy ? `<div class="row"><span class="busy"><b>${esc(N.busy)}</b></span></div><div class="small muted">Not a pull, so it has no Stop. It finishes on its own.</div>`
      : `<div class="row"><b>${N.paused ? "Pulls are paused" : "Idle"}</b><span class="muted small">${N.paused ? "nothing is pulled or searched until you resume" : "nothing running between pulls"}</span></div>`;
    if (N.gdelt_cooling) h += `<div class="small wait">GDELT searches are cooling down: ${dur(N.gdelt_cooling)} left. Every topic, page and trace search waits for it.</div>`;
    h += `<div class="ctlbtns">
        ${N.name ? `<button class="danger" data-act="stoppull"${N.stopping ? " disabled" : ""}>${N.stopping ? "Stopping…" : "Stop this pull"}</button>` : ""}
        ${N.topic ? `<button data-act="skiptopic"${N.skipping ? " disabled" : ""}>${N.skipping ? "Skipping…" : `Skip topic “${esc(N.topic)}”`}</button>` : ""}
        ${N.paused ? `<button class="primary" data-act="unpause">Resume pulls</button>` : `<button data-act="pause">Pause all pulls</button>`}
      </div>
      <p class="small faint" style="margin:8px 0 0">Stop ends the pull at its next request, page or wait, and it runs again at its next time. Pause all keeps briefs, alerts and phone requests going from what is stored.${(N.paused_pulls || []).length ? ` Paused one by one: ${N.paused_pulls.map(esc).join(", ")}.` : ""}</p>`;
    if (next && next.length) h += `<div class="ctlnext"><b style="grid-column:1/-1;margin-bottom:2px">Up next</b>${next.slice(0, 6).map(x => `<span>${esc(x.label)}</span><span class="w">${esc(nextTxt(x))}</span>`).join("")}</div>`;
    h += `</div>`;
  }
  return h;
}
async function ctlAct(b) {
  const a = b.dataset.act;
  if (a === "open" || a === "activity") { openActivity(); return; }
  if (a === "pause" && !await confirmDo("Pause all pulls?", `<p>No pull or search starts until you resume, and the one running now stops at its next step.</p><p class="help">Briefs, alerts, phone requests and pushes carry on, built from what is already stored. It stays paused through restarts.</p>`, "Pause pulls")) return;
  b.disabled = true;
  try {
    if (a === "stoppull") { const r = await post("/api/system/stoppull"); toast(`Stopping ${r.stopping} at its next step`); }
    else if (a === "skiptopic") { const r = await post("/api/system/skiptopic"); toast(`Skipping ${r.skipping}`); }
    else if (a === "pause" || a === "unpause") { await post("/api/system/pause", { on: a === "pause" }); toast(a === "pause" ? "All pulls paused" : "Pulls resumed. They start again on their schedule."); }
    else if (a === "pausepull" || a === "unpausepull") { await post("/api/system/pausepull", { name: b.dataset.name, on: a === "pausepull" }); toast(a === "pausepull" ? "Paused" : "Resumed"); }
  } catch (e) { toast(e.message); }
  b.disabled = false;
  poll(); if (ACT.open) actTick(true); if (view() === "system") loadSystem();
}
document.addEventListener("click", e => { const b = e.target.closest("[data-act]"); if (!b) return; e.preventDefault(); ctlAct(b); });

const ACT = { open: false, only: "", q: "", last: 0, timer: null, rows: [] };
function actBadge(e) {
  if (e.kind === "step") return `<span class="ab">STEP</span>`;
  if (e.kind === "wait") return `<span class="ab warn">WAIT</span>`;
  if (e.kind === "stop") return `<span class="ab warn">STOP</span>`;
  if (e.kind === "log") return `<span class="ab ${e.fail ? "bad" : ""}">LOG</span>`;
  if (e.kind === "chrome") return `<span class="ab ${e.ok ? "ok" : "bad"}">${e.ok ? "PAGE" : "FAIL"}</span>`;
  return `<span class="ab ${e.ok ? "ok" : e.status ? "bad" : "bad"}">${e.status || (String(e.err || "").startsWith("Not sent") ? "HELD" : "ERR")}</span>`;
}
function actRow(e) {
  if (["step", "wait", "log", "stop"].includes(e.kind))
    return `<div class="arow anote" data-aid="${e.id}"><span class="mono small">${clock(e.t)}</span>${actBadge(e)}<span></span><span class="au">${esc(e.text)}</span><span></span><span></span></div>`;
  let host = e.url || "";
  try { const u = new URL(e.url); host = u.host.replace(/^www\./, "") + u.pathname + u.search; } catch (_) {}
  return `<div class="arow" data-aid="${e.id}" tabindex="0" role="button" aria-expanded="false"><span class="mono small">${clock(e.t)}</span>${actBadge(e)}<span class="am small muted">${esc(e.method || "")}</span>
    <span class="au mono" title="${esc(e.url)}">${esc(host)}</span><span class="num">${msTxt(e.ms)}</span><span class="num">${e.bytes != null ? bytesTxt(e.bytes) : ""}</span>
    ${e.err || e.during ? `<span class="ad">${e.err ? `<span class="err">${esc(e.err)}</span>` : ""}${e.err && e.during ? " · " : ""}${e.during ? esc(e.during) : ""}</span>` : ""}</div>`;
}
function actPaint() {
  $("#actlist").innerHTML = ACT.rows.length ? ACT.rows.map(actRow).join("") : `<p class="small muted" style="padding:10px 0">Nothing yet${ACT.q || ACT.only ? " that matches" : ""}. Requests show here the moment they are sent.</p>`;
}
async function actTick(full) {
  if (!ACT.open) return;
  const live = $("#actlive").checked;
  if (!full && !live) return;
  try {
    const qs = `only=${encodeURIComponent(ACT.only)}&q=${encodeURIComponent(ACT.q)}` + (full ? "&limit=400" : `&after=${ACT.last}&limit=400`);
    const A = await api("/api/activity?" + qs);
    $("#actnow").innerHTML = ctlHtml(A.now, A.next);
    $("#actmeta").textContent = `Keeps the newest ${n(A.kept.all)} entries and, apart from them, the newest ${n(A.kept.failed)} failures, through restarts. Tap a request to read the reply.`;
    if (full) { ACT.rows = A.items; ACT.last = A.last; actPaint(); return; }
    ACT.last = Math.max(ACT.last, A.last);
    if (!A.items.length) return;
    ACT.rows = [...A.items, ...ACT.rows].slice(0, 1000);
    const box = $("#actbody"), list = $("#actlist"), h0 = list.scrollHeight;
    const open = [...list.querySelectorAll(".adetail")].map(d => d.dataset.for);
    if (!open.length) { actPaint(); }
    else list.insertAdjacentHTML("afterbegin", A.items.map(actRow).join(""));
    // Reading further down: keep the same rows in view as new ones arrive on top.
    if (box.scrollTop > 40) box.scrollTop += list.scrollHeight - h0;
  } catch (_) {}
}
async function actDetail(row) {
  const nx = row.nextElementSibling;
  if (nx && nx.classList.contains("adetail")) { nx.remove(); row.setAttribute("aria-expanded", "false"); return; }
  row.setAttribute("aria-expanded", "true");
  const id = row.dataset.aid, d = document.createElement("div");
  d.className = "adetail"; d.dataset.for = id; d.innerHTML = `${loaderHtml()}`; row.after(d);
  try {
    const e = await api(`/api/activity/item?id=${id}`);
    const hdrs = o => Object.entries(o || {}).map(([k, v]) => `${esc(k)}: ${esc(v)}`).join("\n");
    d.innerHTML = `<dl>
        ${e.err ? `<dt>Problem</dt><dd class="err">${esc(e.err)}</dd>` : ""}
        <dt>${e.kind === "chrome" ? "Page" : "Request"}</dt><dd class="mono">${esc(e.method || "")} ${esc(e.url)}</dd>
        ${e.final && e.final !== e.url ? `<dt>Ended at</dt><dd class="mono">${esc(e.final)}</dd>` : ""}
        <dt>Reply</dt><dd>${e.status ? `HTTP ${e.status}` : e.kind === "chrome" ? "Chrome" : "none"}${e.ctype ? ` · ${esc(e.ctype)}` : ""}${e.bytes != null ? ` · ${bytesTxt(e.bytes)}${e.truncated ? " (kept the first part)" : ""}` : ""}${e.ms != null ? ` · ${msTxt(e.ms)}` : ""}</dd>
        <dt>When</dt><dd>${esc(tstamp(e.t))}:${String(new Date(e.t * 1000).getSeconds()).padStart(2, "0")}</dd>
        ${e.during ? `<dt>During</dt><dd>${esc(e.during)}</dd>` : ""}
        ${e.thread ? `<dt>Thread</dt><dd class="mono small">${esc(e.thread)}</dd>` : ""}
      </dl>
      ${e.req && Object.keys(e.req).length ? `<details><summary class="small">Request headers</summary><pre class="actpre">${hdrs(e.req)}</pre></details>` : ""}
      ${e.sent ? `<details open><summary class="small">What was sent</summary><pre class="actpre">${esc(e.sent)}</pre></details>` : ""}
      ${e.resp && Object.keys(e.resp).length ? `<details><summary class="small">Reply headers</summary><pre class="actpre">${hdrs(e.resp)}</pre></details>` : ""}
      ${e.body ? `<div class="row small"><b>Reply body</b><span class="muted">${n(e.body_len)} characters${e.body_cut ? ", the first 400,000 shown" : ""}</span><span class="spacer"></span>
          <button class="small ghost" data-copy>Copy</button><a class="small" href="/api/activity/raw?id=${e.id}" download>Download</a></div>
        <pre class="actpre">${esc(e.text_body) || `<span class="muted">(empty)</span>`}</pre>`
        : `<p class="small muted">${e.kind === "http" && String(e.err || "").startsWith("Not sent") ? "Piquet held this request back itself, so there is no reply." : "No reply body was kept for this one."}</p>`}`;
    const cp = d.querySelector("[data-copy]"); if (cp) cp.onclick = ev => { ev.stopPropagation(); navigator.clipboard.writeText(e.text_body).then(() => toast("Copied"), () => toast("Copy did not work here")); };
  } catch (err) { d.innerHTML = `<p class="small err">${esc(err.message)}</p>`; }
}
function openActivity() {
  ACT.open = true;
  $("#actdrawer").classList.add("on"); $("#actscrim").classList.add("on"); $("#actdrawer").setAttribute("aria-hidden", "false");
  document.body.classList.add("lock"); $("#actclose").focus();
  actTick(true); clearInterval(ACT.timer); ACT.timer = setInterval(() => { if (!document.hidden) actTick(false); }, 2000);
}
function closeActivity() {
  ACT.open = false; clearInterval(ACT.timer);
  $("#actdrawer").classList.remove("on"); $("#actscrim").classList.remove("on"); $("#actdrawer").setAttribute("aria-hidden", "true");
  if (!$("#drawer").classList.contains("on")) document.body.classList.remove("lock");
}
$("#stbtn").onclick = openActivity;
$("#actclose").onclick = closeActivity; $("#actscrim").onclick = closeActivity;
document.addEventListener("keydown", e => { if (e.key === "Escape" && ACT.open && !document.querySelector("dialog[open]")) closeActivity(); });
$("#acttabs").onclick = e => { const b = e.target.closest("[data-only]"); if (!b) return;
  $$("#acttabs button").forEach(x => x.classList.toggle("on", x === b)); ACT.only = b.dataset.only; actTick(true); };
let actQT = 0;
$("#actq").oninput = e => { clearTimeout(actQT); actQT = setTimeout(() => { ACT.q = e.target.value.trim(); actTick(true); }, 300); };
$("#actlive").onchange = e => { if (e.target.checked) actTick(false); };
$("#actlist").onclick = e => { if (e.target.closest(".adetail")) return; const r = e.target.closest(".arow:not(.anote)"); if (r) actDetail(r); };
$("#actlist").onkeydown = e => { const r = e.target.closest(".arow:not(.anote)"); if (r && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); actDetail(r); } };

/* ================= system ================= */
const dur = s => { s = Math.max(0, Math.round(s)); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`; };
async function loadSystem() {
  const S = await api("/api/system"), st = S.storage, N = S.net, P = S.push, U = S.updates || {};
  CONS.S = S;
  const every = e => e === "brief" ? "Before each brief" : !e ? "Off" : e < 3600 ? `Every ${Math.round(e / 60)} min` : e < 86400 ? `Every ${+(e / 3600).toFixed(1)} h` : "Daily";
  consBuild();
  $("#sysstage").innerHTML = `
    <div class="kpis cpart" id="sp-kpis">
      <div class="kpi ${S.paused ? "bad" : "good"}"><b>${S.paused ? "Paused" : S.busy ? "Busy" : "Running"}</b><span>${S.busy ? esc(S.busy) : S.paused ? "pulls are paused" : "idle between pulls"}</span></div>
      <div class="kpi"><b>${dur(S.uptime)}</b><span>uptime</span></div>
      <div class="kpi"><b class="mono" style="font-size:19px">${esc(S.version.commit)}</b><span>version${S.version.date ? " · " + esc(S.version.date) : ""}</span></div>
      <div class="kpi"><b>${S.run_by || (S.service ? "systemd" : "manual")}</b><span>run by · pid ${S.pid}</span></div>
      <div class="kpi${S.over ? " bad" : ""}"><b>${S.month_gb} GB</b><span>this month${S.budget_gb ? ` of ${S.budget_gb}` : ""}</span></div>
      <div class="kpi"><b>${n(S.disk_mb)} MB</b><span>on disk</span></div>
    </div>
    <div class="panel bwpanel cpart" id="sp-ctl"><h2 data-open>Control center</h2><div id="sysctl">${ctlHtml(S.now, S.next)}</div></div>
    <div class="panel bwpanel cpart" id="sp-bw"><h2 data-open>Bandwidth</h2><div id="bwbox">${bwHtml(S.bw)}</div></div>
    <div class="panels hrpanels">
      <div class="panel cpart" id="sp-mach"><h2 data-open>Machine</h2><div id="hrmach">${machHtml(S.bw)}</div></div>
      <div class="panel cpart" id="sp-rate"><h2 data-open>Rate limits</h2><div id="hrrate">${rateHtml(S.bw)}</div></div>
    </div>
    <div class="panel cpart" id="sp-setup" style="margin:0 0 14px"><h2 data-open>Setup check</h2><div id="syssetup">${setupHtml(SETUP.d)}</div></div>
    <div class="panels">
      <div class="panel cpart" id="sp-controls"><h2 data-open>Controls</h2>
        <div class="ctl"><b>Restart Piquet</b><p>Stop and start again on the same code. About 10 seconds.</p><button data-sys="restart">Restart</button></div>
        <div class="ctl"><b>Stop Piquet</b><p>Nothing is pulled or pushed until you press Resume, through updates and reboots too.</p><button class="danger" data-sys="stop">Stop…</button></div>
        <div class="ctl"><b>Force quit</b><p>Kill Piquet at once when it is stuck; the service starts it again in about 10 seconds.</p><button class="danger" data-sys="kill">Force quit…</button></div>
        ${svcCtl(S.svc)}${appCtl(S.app)}
        <div class="ctl"><b>Check for an update</b><p>Get the newest version from GitHub and restart on it.</p><button id="sysupd">Update</button></div>
        <div class="ctl"><b>Refresh everything</b><p>Pull The Wire, GDELT, the core sites and your AO now.</p><button data-task="all">Run</button></div>
        <div class="ctl"><b>Baseline plan</b><p>Fill every page's starting data, spaced out over time.</p><button data-bp="1">Plan…</button></div>
        <div class="ctl"><b>Purge old data</b><p>Trim old article text, drop expired references, clear caches and compact.</p><button data-sys="purge">Purge</button></div>
        <div class="ctl"><b>Clean sweep</b><p>Delete all stored data. Keeps settings and dossiers.</p><button class="danger" data-sys="sweep">Sweep…</button></div>
        <div class="ctl"><b>Setup and tour</b><p>Walk through the setup again.</p><button id="systour">Open</button></div>
      </div>
      <div class="panel cpart" id="sp-manners"><h2 data-open>Network manners</h2>
        <dl class="statgrid">
          <dt>Connections</dt><dd>${N.open ?? 0} open now, at most ${N.slots}, across every pull</dd>
          <dt>Pace</dt><dd>${N.rps ? `${N.rps} requests a second` : "No request limit"}, ${N.kbps ? `${n(N.kbps)} KB/s download cap` : "no speed cap"}</dd>
          <dt>Parallel sites</dt><dd>${N.workers}, ${N.per_site} pages at a time each</dd>
          <dt>Per-site pause</dt><dd>${N.delay}s between batches</dd>
          <dt>Timeout</dt><dd>${N.timeout}s a request</dd>
          <dt>Rate limits</dt><dd>Honored: a site that answers 429 or 503 rests 5 to 60 min; one that refuses Piquet 3 times running rests 10 min</dd>
          <dt>Data caps</dt><dd>${S.bw.caps.budget_gb || S.bw.caps.day_gb ? [S.bw.caps.budget_gb && S.bw.caps.budget_gb + " GB a cycle", S.bw.caps.day_gb && S.bw.caps.day_gb + " GB a day"].filter(Boolean).join(", ") + (S.bw.caps.strict ? ", strict: everything stops" : ", then scheduled pulls pause") : "None (Bandwidth, above)"}</dd>
          <dt>Off-limits</dt><dd>Router, this machine, the home network</dd>
        </dl>
        <h3>Hosts cooling down</h3>
        ${N.cooling.length ? `<div class="list">${N.cooling.map(([h, t]) => `<div class="li row"><span class="mono small">${esc(h)}</span><span class="spacer"></span><span class="small muted">${dur(t)} left</span></div>`).join("")}</div>` : `<p class="small muted">None. No site has asked Piquet to slow down.</p>`}
        <h3>Phone pushes</h3>
        <dl class="statgrid"><dt>This hour</dt><dd>${P.hour} of ${P.per_hour}</dd><dt>Today</dt><dd>${P.day} of ${P.per_day}</dd>
          <dt>ntfy hold</dt><dd>${P.hold ? `Paused ${dur(P.hold)}, ntfy asked to slow down` : "None"}</dd><dt>Dossiers</dt><dd>${S.dossiers} · <a href="#dossiers">manage</a></dd></dl>
      </div>
      <div class="panel cpart" id="sp-upd"><h2 data-open>Updates</h2>
        <dl class="statgrid">
          <dt>Running</dt><dd>${esc(S.version.commit)}${S.version.date ? ` · ${esc(S.version.date)}` : ""}</dd>
          <dt>Comes from</dt><dd class="mono small" style="overflow-wrap:anywhere">${esc(U.remote || "not a git checkout")} (${esc(U.branch || "main")})</dd>
          <dt>Signed updates</dt><dd>${U.verify ? `<span class="st-ok">On</span>: an update installs only when a trusted key signed it` : `<span class="st-failing">Off</span>: updates install without a signature check`}</dd>
          <dt>Trusted</dt><dd>${(U.signers || []).length ? U.signers.map(x => `${esc(x.name)} <span class="mono small">${esc(x.fp)}</span>`).join("<br>") : "Nobody yet"}</dd>
          <dt>Last check</dt><dd>${U.last ? `<span class="${U.last.state === "held" ? "st-failing" : U.last.state === "verified" ? "st-ok" : ""}">${esc({ held: "Held", verified: "Verified", unverified: "Not verified" }[U.last.state] || U.last.state)}</span> ${esc(U.last.commit)}, ${ago(U.last.at)}<div class="small muted">${esc(U.last.why)}</div>` : "None yet"}</dd>
        </dl>
        
      </div>
      <div class="panel cpart" id="sp-store"><h2 data-open>Storage</h2>
        <dl class="statgrid">
          <dt>Data folder</dt><dd>${(st.data / 1e6).toFixed(0)} MB</dd><dt>Database</dt><dd>${(st.db / 1e6).toFixed(0)} MB</dd>
          <dt>Chrome profile</dt><dd>${(st.chrome / 1e6).toFixed(0)} MB</dd><dt>Articles</dt><dd>${n(st.articles)}</dd><dt>Fingerprints</dt><dd><a href="#fingerprints">${((st.fingerprints || 0) / 1e6).toFixed(0)} MB</a></dd>
          <dt>Handoffs</dt><dd>${n(st.handoffs)}</dd><dt>Last purge</dt><dd>${st.last_purge ? `${ago(st.last_purge.at)}, freed ${(st.last_purge.freed / 1e6).toFixed(0)} MB` : "Not yet"}</dd>
          <dt>Python</dt><dd>${esc(S.python)} on ${esc(S.platform)}</dd>
        </dl>
        
      </div>
    </div>
    <div class="cpart" id="sp-hist"><h2 data-open>History</h2><div id="syshist"></div></div>
    <div class="cpart" id="sp-pulls"><h2 data-open>Pulls</h2>
    <div class="tbl"><table><thead><tr><th>Pull</th><th>Schedule</th><th>Last run</th><th>Last worked</th><th>Last failed</th><th></th></tr></thead><tbody>
      ${S.tasks.map(t => `<tr class="${t.fail && (!t.ok || t.fail.at > t.ok) ? "failing" : ""}"><td><b>${esc(t.label)}</b>${t.paused ? ` <span class="badge closed">Paused</span>` : ""}</td><td class="small">${every(t.every)}</td><td class="small">${ago(t.last)}</td>
        <td class="small st-ok">${t.ok ? ago(t.ok) : "–"}</td><td class="small">${t.fail ? `<span class="st-failing">${ago(t.fail.at)}</span><div class="err">${esc(t.fail.error)}</div>` : "–"}</td>
        <td style="text-align:right;white-space:nowrap">${t.name === "purge" ? "" : `<button class="small ghost" data-act="${t.paused ? "unpausepull" : "pausepull"}" data-name="${esc(t.name)}">${t.paused ? "Resume" : "Pause"}</button> `}<button class="small" data-task="${esc(t.name)}">Run now</button></td></tr>`).join("")}
    </tbody></table></div></div>`;
  $("#sysupd").onclick = () => $("#selfupd").click();
  $("#systour").onclick = () => openTour();
  histLoad(HIST.span);
  bindBw();
  setupLoad($("#syssetup"));
  consStaged("system");
}
/* ----- bandwidth: what the machine and Piquet moved since start, against strict caps ----- */
const bytesTxt = b => b == null ? "–" : b >= 1e9 ? (b / 1e9).toFixed(b >= 1e10 ? 1 : 2) + " GB" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.round(b / 1e3) + " KB";
const tstamp = ts => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
/* Records and checks carry a day, often years back: the day with its year. */
const dstamp = ts => new Date(ts * 1000).toLocaleDateString([], { year: "numeric", month: "short", day: "numeric" });
const rateTxt = r => r >= 1e6 ? (r * 8 / 1e6).toFixed(1) + " Mbit/s" : (r * 8 / 1e3).toFixed(0) + " kbit/s";
function gauge(used, cap, warn, label, sub) {
  const f = cap ? Math.min(1, used / cap) : 0, R = 54, C = Math.PI * R;
  const col = !cap ? "var(--faint)" : used >= cap ? "var(--flash)" : warn && used >= cap * warn / 100 ? "var(--immediate)" : "var(--accent)";
  return `<div class="gauge" role="meter" aria-label="${esc(label)}" aria-valuemin="0" aria-valuemax="${cap || 0}" aria-valuenow="${used}">
    <svg viewBox="0 0 128 74" aria-hidden="true"><path d="M10 68 A54 54 0 0 1 118 68" class="gtrack"/>
      <path d="M10 68 A54 54 0 0 1 118 68" style="stroke:${col};stroke-dasharray:${(f * C).toFixed(1)} ${C.toFixed(1)}" class="gfill"/>
      ${cap && warn ? (() => { const a = Math.PI * (1 - warn / 100); return `<line x1="${64 + 46 * Math.cos(a)}" y1="${68 - 46 * Math.sin(a)}" x2="${64 + 60 * Math.cos(a)}" y2="${68 - 60 * Math.sin(a)}" class="gwarn"/>`; })() : ""}</svg>
    <b>${bytesTxt(used)}</b><span>${cap ? `of ${bytesTxt(cap)} · ${Math.round(used / cap * 100)}%` : "no cap set"}</span><small>${esc(label)}${sub ? ` · ${sub}` : ""}</small></div>`;
}
/* ----- usage: where the data goes, feature by feature and site by site ----- */
const USE = { days: 30 };
async function useOpen(days = USE.days) { USE.days = days; const dlg = $("#usedlg"), box = $("#useb"); if (!dlg.open) dlg.showModal();
  let W; try { W = await api(`/api/usage/where?days=${days}`); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const name = { 1: "Today", 7: "7 days", 30: "30 days", 90: "90 days", 365: "Year" }, mx = Math.max(1, ...W.rows.map(r => r.bytes));
  const sched = e => e === undefined ? "" : e === "brief" ? "Before each brief" : everyTxt(e, {});
  box.innerHTML = `<div class="tabstrip">${W.spans.map(d => `<button type="button" data-usedays="${d}" class="${d === days ? "cur" : ""}">${name[d]}</button>`).join("")}</div>
    <div class="bwgrid"><div class="kpi"><b>${bytesTxt(W.total)}</b><span>Piquet</span></div><div class="kpi"><b>${W.net ? bytesTxt(W.net) : "–"}</b><span>this machine</span></div>
      <div class="kpi"><b>${W.logged}</b><span>day${W.logged === 1 ? "" : "s"} logged</span></div></div>
    ${W.rows.length ? `<div class="userows">${W.rows.map(r => `<div class="userow">
      <div class="row"><b>${esc(r.label)}</b><span class="badge">${r.share}%</span><span class="spacer"></span><b>${bytesTxt(r.bytes)}</b></div>
      <div class="histbar"><i style="width:${(r.bytes / mx * 100).toFixed(1)}%"></i></div>
      <div class="small muted">${r.month_gb} GB a month at this pace${r.est_gb != null ? ` · estimate ${r.est_gb} GB` : ""}${sched(r.every) ? ` · ${esc(sched(r.every))}` : ""}${r.paused ? " · <b>Paused</b>" : ""}</div>
      ${r.what ? `<div class="small muted">${esc(r.what)}</div>` : ""}
      ${r.sites.length ? `<details><summary class="small">Heaviest sites${days > W.sites_days ? `, last ${W.sites_days} days` : ""}</summary><div class="tbl"><table><tbody>${r.sites.map(x => `<tr><td class="small mono">${esc(x.site)}</td><td class="small" style="text-align:right">${bytesTxt(x.bytes)}</td></tr>`).join("")}</tbody></table></div></details>` : ""}
      <div class="row">${r.pull ? `<button type="button" class="small" data-usepause="${esc(r.key)}" data-on="${r.paused ? "" : "1"}">${r.paused ? "Resume" : "Pause"}</button><button type="button" class="small ghost" data-usesettings="1">Data settings</button>` : ""}<button type="button" class="small ghost" data-usenet="${esc(r.key)}">Requests</button></div>
    </div>`).join("")}</div>` : `<p class="small muted">Nothing recorded yet.</p>`}`;
  box.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.usedays) return useOpen(+b.dataset.usedays);
    if (b.dataset.usenet) { dlg.close(); return netShow(b.dataset.usenet); }
    if (b.dataset.usesettings) { dlg.close(); location.hash = "#settings"; return; }
    if (b.dataset.usepause) { try { await post("/api/system/pausepull", { name: b.dataset.usepause, on: !!b.dataset.on }); toast(b.dataset.on ? "Paused" : "Resumed"); useOpen(days); } catch (err) { toast(err.message); } } }; }
$("#usex").onclick = () => $("#usedlg").close();
$("#depx").onclick = () => $("#depdlg").close();
document.addEventListener("click", e => { if (e.target.closest("[data-useopen]")) useOpen(); });
/* ----- history: traffic and storage by day, week, month or year ----- */
const HIST = { span: "day" }, HKIND = { pull: "Pulls", pictures: "Pictures", phones: "Phones", app: "What you press", radio: "Radio", other: "Everything else" };
async function histLoad(span) { HIST.span = span; const box = $("#syshist"); if (!box) return;
  let H; try { H = await api(`/api/history?span=${span}`); } catch (e) { box.innerHTML = `<p class="err small">${esc(e.message)}</p>`; return; }
  const when = r => { const d = new Date(r.at.length === 4 ? `${r.at}-01-01T12:00` : r.at.length === 7 ? `${r.at}-01T12:00` : `${r.at}T12:00`);
    return span === "year" ? r.at : span === "month" ? d.toLocaleDateString(undefined, { month: "long", year: "numeric" }) : span === "week" ? `Week of ${d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}` : d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" }); };
  const mx = Math.max(1, ...H.rows.map(r => Math.max(r.net, r.own)));
  const tabs = `<div class="tabstrip">${[["day", "Day"], ["week", "Week"], ["month", "Month"], ["year", "Year"]].map(([k, t]) => `<button type="button" data-hist="${k}" class="${span === k ? "cur" : ""}">${t}</button>`).join("")}</div>`;
  box.innerHTML = tabs + (H.rows.length ? `<div class="tbl"><table><thead><tr><th>${{ day: "Day", week: "Week", month: "Month", year: "Year" }[span]}</th><th>Internet</th><th>Piquet</th><th>Piquet by kind</th><th>Data folder</th><th>Database</th><th>Articles</th></tr></thead><tbody>
    ${H.rows.map(r => `<tr><td class="small"><b>${esc(when(r))}</b>${span !== "day" ? `<div class="muted">${r.days} day${r.days === 1 ? "" : "s"}</div>` : ""}</td>
      <td class="small">${r.net ? bytesTxt(r.net) : "–"}<div class="histbar"><i style="width:${(r.net / mx * 100).toFixed(1)}%"></i></div></td>
      <td class="small">${r.own ? bytesTxt(r.own) : "–"}<div class="histbar own"><i style="width:${(r.own / mx * 100).toFixed(1)}%"></i></div></td>
      <td class="small muted">${Object.entries(r.kinds).filter(([, v]) => v).slice(0, 3).map(([k, v]) => `${esc(HKIND[k] || k)} ${bytesTxt(v)}`).join(" · ") || "–"}</td>
      <td class="small">${r.store ? bytesTxt(r.store.data) : "–"}</td><td class="small">${r.store ? bytesTxt(r.store.db) : "–"}</td><td class="small">${r.store ? n(r.store.articles) : "–"}</td></tr>`).join("")}
    </tbody></table></div>` : `<p class="small muted">Nothing recorded yet.</p>`);
  box.querySelectorAll("[data-hist]").forEach(b => b.onclick = () => histLoad(b.dataset.hist)); }
function bwChart(series) {
  if (!series.length) return `<p class="small muted">The history fills in every five minutes.</p>`;
  const s = series.slice(-288), mx = Math.max(1, ...s.map(x => x[1] + x[2]));
  return `<div class="timeline bwchart" title="Data per five minutes since ${esc(tstamp(s[0][0]))}">${s.map(x => {
      const tot = x[1] + x[2];
      return `<i style="height:${Math.max(tot ? 2 : 0, tot / mx * 100)}%" title="${esc(tstamp(x[0]))}: ${bytesTxt(tot)} (${bytesTxt(x[1])} in, ${bytesTxt(x[2])} out, Piquet's own ${bytesTxt(x[3])})"></i>`; }).join("")}</div>
    <div class="tl-axis"><span>${esc(tstamp(s[0][0]))}</span><span>five minutes a bar</span><span>now</span></div>`;
}
function bwHtml(B) {
  const st = B.budget, cap = B.caps, ss = B.since_start;
  return `<div class="row" style="align-items:flex-end"><button type="button" class="primary" data-useopen="1">Usage</button><span class="spacer"></span>
      ${B.blocked ? `<span class="badge closed">Strict cap reached: everything that uses the network is stopped</span>` : st.over ? `<span class="badge closed">Cap reached: scheduled pulls paused</span>` : ""}
      <span class="small muted">${B.whole_machine ? "Caps count everything this machine sends and receives, not only Piquet, so other use on it counts too" : "Caps count Piquet's own downloads (no system counter here)"}</span></div>
    <div class="bwgrid">
      <div class="kpi"><b data-bw="rate">${rateTxt(B.rate)}</b><span>right now, last minute</span></div>
      <div class="kpi"><b>${bytesTxt(ss.rx + ss.tx)}</b><span>since start · ${esc(dur(B.uptime))}</span><small class="muted">${bytesTxt(ss.rx)} in · ${bytesTxt(ss.tx)} out</small></div>
      <div class="kpi"><b>${bytesTxt(ss.piquet)}</b><span>Piquet's own downloads</span><small class="muted">pages, feeds and searches</small></div>
      <div class="kpi"><b>${B.since_boot ? bytesTxt(B.since_boot.rx + B.since_boot.tx) : "–"}</b><span>since the machine booted</span><small class="muted">${B.boot ? esc(dur(B.boot)) + " ago" : ""}</small></div>
      <div class="kpi"><b>${rateTxt(B.peak)}</b><span>peak since start</span><small class="muted">${B.peak_at ? esc(ago(B.peak_at)) : ""}</small></div>
    </div>
    <div class="gauges">
      ${gauge(st.month, st.month_cap, st.warn_pct, "this billing cycle", `resets ${esc(st.end)}, ${st.days_left} day${st.days_left === 1 ? "" : "s"} left`)}
      ${gauge(st.day, st.day_cap, st.warn_pct, "today")}
      <div class="gnote"><b>${st.projected_gb} GB</b><span>projected for the cycle at this pace</span>${st.month_cap ? `<small class="${st.projected > st.month_cap ? "err" : "muted"}">${st.projected > st.month_cap ? "Over the cap: Piquet will stop before the cycle ends" : "Under the cap"}</small>` : ""}</div>
    </div>
    ${bwChart(B.series)}
    <h3>Limits</h3>
    <div class="form" id="bwform">
      <label>Monthly cap, GB (0 for none)<input type="number" name="budget_gb" min="0" step="1" value="${cap.budget_gb}"></label>
      <label>Daily cap, GB (0 for none)<input type="number" name="day_gb" min="0" step="0.1" value="${cap.day_gb}"></label>
      <label>Billing cycle starts on day<input type="number" name="cycle_day" min="1" max="28" value="${cap.cycle_day}"></label>
      <label>Warn me at, % of the monthly cap<input type="number" name="warn_pct" min="0" max="99" value="${cap.warn_pct}"></label>
    </div>
    <div class="checks" style="margin-top:8px"><label><input type="checkbox" name="strict"${cap.strict ? " checked" : ""}><span>Strict: stop everything at a cap<small>Within 2 seconds of a cap, every page, feed, search, map and Chrome page stops, downloads in progress included, and buttons you press are refused. A pull that would cross the cap is skipped before it starts, and so is the daily check for a new version. Off: scheduled pulls stop at the cap, but one already running finishes and buttons still work. Either way briefs and phone pushes still go out, built from what is stored, and the once-a-minute check for phone requests carries on (about 12 MB a day).</small></span></label></div>
    <div class="row" style="margin-top:8px"><button type="button" class="primary" id="bwsave">Save limits</button><span class="small muted" id="bwmsg">Your ISP's cycle day is on your bill. A push goes to your dossiers at the warning share and when a cap is reached.</span></div>`;
}
// The machine Piquet runs on, and every outside service that limits how often Piquet may ask.
function meterRow(label, val, frac, bad, sub) {
  return `<div class="hrow"><div class="row"><b>${esc(label)}</b><span class="spacer"></span><span class="num${bad ? " err" : ""}">${val}</span></div>
    <div class="hbar"><i style="width:${Math.max(2, Math.min(100, frac * 100))}%;background:${bad ? "var(--flash)" : frac > .8 ? "var(--immediate)" : "var(--ok)"}"></i></div>${sub ? `<small class="muted">${sub}</small>` : ""}</div>`;
}
function machHtml(B) {
  const H = B.host, L = H.limits;
  const mem = H.mem_total ? 1 - H.mem_free / H.mem_total : 0, disk = 1 - H.disk_free / H.disk_total;
  return `<div class="row">${H.strain ? `<span class="badge closed">Easing off: ${esc(H.strain)}</span>` : `<span class="badge ok">Healthy</span>`}</div>
      ${H.load ? meterRow("CPU load", `${H.load[0]} on ${H.cpus} cores`, H.load_per_cpu / (L.max_load * 1.25), H.load_per_cpu > L.max_load, `1, 5 and 15 min: ${H.load.join(", ")}. Heavy work waits above ${L.max_load} a core.`)
        : H.cpu_pct != null ? meterRow("CPU", `${H.cpu_pct.toFixed(0)}% busy on ${H.cpus} cores`, H.cpu_pct / 100, H.cpu_pct > L.max_cpu_pct, `Heavy work waits above ${L.max_cpu_pct}% busy.`) : ""}
      ${H.mem_total ? meterRow("Memory", `${bytesTxt(H.mem_free)} free of ${bytesTxt(H.mem_total)}`, mem, H.mem_free < L.min_mem_mb * 1e6, `Heavy work waits under ${L.min_mem_mb} MB free.`) : ""}
      ${meterRow("Disk", `${bytesTxt(H.disk_free)} free of ${bytesTxt(H.disk_total)}`, disk, H.disk_free < L.min_disk_mb * 1e6, `Under ${(L.min_disk_mb / 1000).toFixed(1)} GB free, heavy work waits and the purge runs hourly.`)}
      ${H.temp_c != null ? meterRow("Temperature", `${H.temp_c.toFixed(0)} °C`, H.temp_c / (L.max_temp_c + 7), H.temp_c >= L.max_temp_c, `Heavy work waits from ${L.max_temp_c} °C.`) : ""}
      `;
}
function rateHtml(B) {
  const rows = B.rates;
  return `
      <div class="list">${rows.map(r => `<div class="li"><div class="row"><b>${esc(r.name)}</b><span class="spacer"></span>${r.wait ? `<span class="badge closed">Waiting ${esc(dur(r.wait))}</span>` : `<span class="badge ok">Clear</span>`}</div>
        <div class="small">${esc(r.rule)}</div>${r.used ? `<div class="small muted">${esc(r.used)}</div>` : ""}${r.note ? `<div class="small faint">${esc(r.note)}</div>` : ""}</div>`).join("")}</div>
    `;
}
let BWT = null;
function bindBw() {
  const box = $("#bwbox"); if (!box) return;
  $("#bwsave").onclick = async () => {
    const f = $("#bwform"), v = k => +f.querySelector(`[name="${k}"]`).value || 0;
    try {
      const B = await post("/api/limits", { budget_gb: v("budget_gb"), day_gb: v("day_gb"), cycle_day: v("cycle_day") || 1, warn_pct: v("warn_pct"), strict: box.querySelector('[name="strict"]').checked });
      box.innerHTML = bwHtml(B); bindBw(); toast("Limits saved"); poll();
    } catch (e) { $("#bwmsg").textContent = e.message; }
  };
  clearInterval(BWT);
  // The rate refreshes every 4 seconds while the page is open. The rest redraws only when nothing is being edited.
  BWT = setInterval(async () => {
    if (!CONS.here || document.hidden) { if (!CONS.here) clearInterval(BWT); return; }
    try {
      const B = await api("/api/bandwidth");
      const hm = $("#hrmach"), hr = $("#hrrate"); if (hm) hm.innerHTML = machHtml(B); if (hr) hr.innerHTML = rateHtml(B);
      const sc = $("#sysctl"); if (sc) api("/api/activity?limit=1").then(A => { sc.innerHTML = ctlHtml(A.now, A.next); }).catch(() => {});
      if (box.contains(document.activeElement) && document.activeElement.matches("input")) { box.querySelector('[data-bw="rate"]').textContent = rateTxt(B.rate); return; }
      box.innerHTML = bwHtml(B); bindBw();
    } catch (_) {}
  }, 4000);
}

// The baseline plan: pick pages and a pace, see every step laid out in time with its data, then Start; while it runs,
// the same window shows how far it has got.
const BPS = { pages: null, pace: "normal", v: null, timer: 0, fresh: false };
const bpWhen = ts => { const d = new Date(ts * 1000), today = new Date(); const t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === today.toDateString() ? t : d.toLocaleDateString([], { weekday: "short" }) + " " + t; };
const BP_ST = { done: "✓", running: "…", failed: "✕", busy: "✕", stopped: "■" };
async function bpLoad() {
  const q = new URLSearchParams({ pace: BPS.pace }); if (BPS.pages) q.set("pages", BPS.pages.join(","));
  try { BPS.v = await api("/api/baseplan?" + q); } catch (e) { $("#bpb").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  bpDraw(); }
function bpProgress(r) {
  const steps = r.steps || [], done = steps.filter(s => s.status === "done").length, running = r.state === "running";
  const mb = steps.reduce((a, s) => a + (s.status === "done" ? s.mb : 0), 0), all = steps.reduce((a, s) => a + s.mb, 0);
  $("#bpb").innerHTML = `<p><b>${esc({ running: "Running", done: "Done", stopped: "Stopped" }[r.state] || r.state)}</b> · ${done} of ${steps.length} steps · ${mbTxt(mb)} of ${mbTxt(all)}${r.msg ? ` · <span class="muted">${esc(r.msg)}</span>` : ""}</p>
    <div class="tbl bptbl"><table><tbody>${steps.map(s => `<tr class="bp-${esc(s.status || "wait")}"><td class="mono small">${bpWhen(s.started || s.at)}</td><td>${BP_ST[s.status] || ""}</td><td class="lbl">${esc(s.label)}${s.msg ? `<div class="small err">${esc(s.msg)}</div>` : ""}</td><td class="num">${mbTxt(s.mb)}</td></tr>`).join("")}</tbody></table></div>
    ${running ? "" : `<p><button class="small ghost" id="bpnew">New plan</button></p>`}`;
  $("#bpgo").hidden = true;
  const nb = $("#bpnew"); if (nb) nb.onclick = () => { BPS.fresh = true; bpDraw(); };
  if (running) BPS.timer = setTimeout(() => $("#bpdlg").open && bpLoad(), 5000); }
function bpDraw() {
  const v = BPS.v, r = v.run || {}, running = r.state === "running";
  $("#bpstop").hidden = !running; $("#bpresume").hidden = running || r.state !== "stopped" || !(r.steps || []).some(s => s.status !== "done");
  $("#bpgo").hidden = running; $("#bpmsg").textContent = "";
  clearTimeout(BPS.timer);
  if (running || (r.state && !BPS.fresh)) return bpProgress(r);
  const picked = new Set(v.picked);
  const pageMb = p => p.steps.filter(s => !s.filled).reduce((a, s) => a + s.mb, 0);
  $("#bpb").innerHTML = `<div class="bppages">${v.pages.map(p => { const left = p.steps.filter(s => !s.filled).length;
      return `<label class="bppage${left ? "" : " faint"}"><input type="checkbox" value="${esc(p.id)}"${picked.has(p.id) && left ? " checked" : ""}${left ? "" : " disabled"}>
        <span>${esc(p.name)}</span><span class="small muted">${left ? `${left} step${left !== 1 ? "s" : ""}` : "Filled"}</span><span class="num small">${left ? mbTxt(pageMb(p)) : ""}</span></label>`; }).join("")}</div>
    <div class="seg bppace">${Object.entries(v.paces).map(([k, mbh]) => `<button type="button" data-pace="${k}" class="${k === v.pace ? "on" : ""}">${k[0].toUpperCase() + k.slice(1)}${mbh ? ` · ${mbh} MB/h` : ""}</button>`).join("")}</div>
    ${v.plan.length ? `<div class="bpsum"><div class="kpi"><b>${mbTxt(v.mb)}</b><span>${v.cost != null ? money(v.cost) : "total"}</span></div>
      <div class="kpi"><b>${v.gdelt}</b><span>GDELT searches · ${v.gap}s apart</span></div>
      <div class="kpi"><b>${dur(v.end - v.start)}</b><span>done ${bpWhen(v.end)}${v.days > 1 ? ` · ${v.days} days` : ""}</span></div></div>
      ${v.month_left_mb != null && v.mb > v.month_left_mb ? `<p class="small err">${mbTxt(v.month_left_mb)} left this cycle</p>` : ""}
      ${v.plan.some(s => s.over_day) ? `<p class="small err">A step is larger than ${mbTxt(v.day_cap_mb)}, the plan's share of the daily cap</p>` : ""}
      ${v.blocked ? `<p class="small err">${esc(v.blocked)}</p>` : ""}
      <details class="bpsteps"><summary>${v.plan.length} steps</summary><div class="tbl bptbl"><table><tbody>${v.plan.map(s => `<tr><td class="mono small">${bpWhen(s.at)}</td><td class="lbl">${esc(s.label)}</td><td class="num">${mbTxt(s.mb)}</td></tr>`).join("")}</tbody></table></div></details>`
      : `<p class="muted">Every page picked has its baseline.</p>`}`;
  $("#bpgo").disabled = !v.plan.length || !!v.blocked;
  $$("#bpb .bppage input").forEach(x => x.onchange = () => { BPS.pages = $$("#bpb .bppage input:checked").map(y => y.value); if (!BPS.pages.length) BPS.pages = ["none"]; bpLoad(); });
  $$("#bpb [data-pace]").forEach(b => b.onclick = () => { BPS.pace = b.dataset.pace; bpLoad(); });
}
async function openBasePlan() {
  BPS.pages = null; BPS.fresh = false; $("#bpb").innerHTML = `<p class="muted">Working it out…</p>`;
  $("#bpgo").hidden = false; $("#bpgo").disabled = true; $("#bpstop").hidden = $("#bpresume").hidden = true;
  $("#bpdlg").showModal(); await bpLoad(); }
$("#bpgo").onclick = async () => {
  try { await post("/api/baseplan/start", { pages: BPS.v.picked, pace: BPS.v.pace }); BPS.fresh = false; toast("Baseline plan started"); bpLoad(); }
  catch (e) { $("#bpmsg").textContent = e.message; } };
$("#bpresume").onclick = async () => {
  try { await post("/api/baseplan/start", { resume: true }); BPS.fresh = false; bpLoad(); } catch (e) { $("#bpmsg").textContent = e.message; } };
$("#bpstop").onclick = async () => { try { await post("/api/baseplan/stop"); bpLoad(); } catch (e) { $("#bpmsg").textContent = e.message; } };
$("#bpdlg").addEventListener("close", () => clearTimeout(BPS.timer));
document.addEventListener("click", e => { if (!e.target.closest("button[data-bp]")) return; $("#updmenu").classList.toggle("on", false); openBasePlan(); });

/* The progress line: at the foot of the screen while something this device asked for takes a while (building PROSE,
   sending to a dossier, making an editorial), with its step and how far along; it stays a few seconds to say how it
   went, then goes. The feeds and crawling stay in the status at the top. */
// A failure stays on the line until it is dismissed with ✕, after the server has forgotten the job.
const JOBW = { on: false, t: 0, gone: new Set(), failed: new Map() };
function jobsDraw(js) {
  const bar = $("#jobbar"), now = Date.now() / 1000;
  (js || []).forEach(j => { if (j.end && !j.ok) JOBW.failed.set(j.id, j); });
  js = [...(js || []), ...[...JOBW.failed.values()].filter(f => !(js || []).some(j => j.id === f.id))];
  const show = js.filter(j => !JOBW.gone.has(j.id) && (j.end ? j.end - j.start > 1.5 || !j.ok : now - j.start > .8));
  bar.hidden = !show.length;
  bar.innerHTML = show.slice(0, 3).map(j => {
    const pct = j.total ? Math.min(100, Math.round(100 * (j.done || 0) / j.total)) : null, secs = Math.round((j.end || now) - j.start);
    const state = j.end ? (j.ok ? "ok" : "bad") : "run";
    return `<div class="jobrow ${state}"><span class="jobl"><b>${esc(j.label)}</b>${j.end ? (j.ok ? ` · done${j.msg ? ": " + esc(j.msg) : ""}` : ` · failed${j.msg ? ": " + esc(j.msg) : ""}`) : j.step ? ` · ${esc(j.step)}` : ""}</span>
      <span class="jobp"><span class="jobt${pct == null && !j.end ? " ind" : ""}"><i style="width:${j.end ? 100 : pct ?? 30}%"></i></span><span class="small muted">${pct != null && !j.end ? pct + "% · " : ""}${secs < 60 ? secs + " s" : Math.floor(secs / 60) + " min " + (secs % 60) + " s"}</span></span>
      <button type="button" class="ghost small" data-jobx="${esc(j.id)}" aria-label="${j.end && !j.ok ? "Dismiss" : "Hide"} ${esc(j.label)}">✕</button></div>`; }).join("");
  bar.querySelectorAll("[data-jobx]").forEach(b => b.onclick = () => { JOBW.gone.add(b.dataset.jobx); JOBW.failed.delete(b.dataset.jobx); jobsDraw(js); });
  return show;
}
async function jobsWatch(first) {
  if (first) jobsDraw(first);
  if (JOBW.on) return;
  JOBW.on = true;
  try {
    for (let quiet = 0; quiet < 10;) {
      let js = [];
      // Seen only while the screen shows it, so a job that ends while the screen sleeps is still there on waking.
      try { js = (await api(document.visibilityState === "visible" ? "/api/jobs?seen=1" : "/api/jobs")).jobs || []; } catch (_) { break; }
      jobsDraw(js);
      quiet = js.length ? 0 : quiet + 1;
      if (js.length && js.every(j => j.end)) quiet = Math.max(quiet, 1);
      await new Promise(r => setTimeout(r, 1000));
    }
  } finally { JOBW.on = false; }
}
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") jobsWatch(); });
