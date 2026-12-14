/* ================= The Turnover Brief: "From the Picket Line: while you were away" =================
   -W4 (2026-12-01), in place of What's changed. Opens full-window when the screen wakes after
   sleeping 30 minutes or more, or when this device opens Piquet 30 minutes or more after it was last seen, and stays
   until every item is read or cleared, Flash and Immediate are acknowledged and (host and Owners) every decision is made.
   Keep in side bar puts it off; it opens again next time. Periods by time away: days under 2 days, weeks up to 5 weeks,
   months beyond. Its items are Piquet's own copy (tb_items), so they outlive the picture and the log. A kiosk never gets it. */
const TB = { d: null, period: "all", sub: "all", tab: "dash", showCleared: false, undo: null, step: 0, picks: {}, readT: 0 };
const TB_AWAY_MS = 30 * 60 * 1000;
const tbKiosk = () => { try { return !!localStorage.getItem("pqkiosk"); } catch (_) { return false; } };
const TB_LV = { FLASH: "Flash", IMMEDIATE: "Immediate", PRIORITY: "Priority", THEATER: "Theater days", STATUS: "Piquet status" };
const TB_TABS = [["dash", "Dashboard"], ["news", "News"], ["status", "Piquet status"], ["net", "Network"], ["dec", "Decisions"], ["log", "Log"]];

// When this device was last seen: kept each minute while a page is open and awake, read when Piquet opens.
function tbSeen() { if (tbKiosk() || (typeof SLP !== "undefined" && SLP.asleep) || document.hidden) return; try { localStorage.setItem("pqseen", String(Date.now())); } catch (_) {} }
setInterval(tbSeen, 60000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) tbBack(); else tbSeen(); });

// Opening Piquet (start.js) or coming back to its tab: an unfinished Turnover Brief opens, or one for the time away.
async function tbStart() {
  if (tbKiosk()) return;
  let seen = 0; try { seen = +localStorage.getItem("pqseen") || 0; } catch (_) {}
  tbSeen();
  if (seen && Date.now() - seen >= TB_AWAY_MS) return tbOpen(seen / 1000);
  try { const d = await api("/api/turnover"); if (d.open) tbShow(d); } catch (_) {}
}
function tbBack() {
  if (tbKiosk() || document.getElementById("tbpop")) return;
  let seen = 0; try { seen = +localStorage.getItem("pqseen") || 0; } catch (_) {}
  if (seen && Date.now() - seen >= TB_AWAY_MS && !(typeof SLP !== "undefined" && SLP.asleep)) tbOpen(seen / 1000);
  tbSeen();
}
// Waking (sleep.js): asleep 30 minutes or more opens it from when the screen went to sleep.
async function tbOpen(since) {
  if (tbKiosk()) return;
  tbSeen();       // what is away is now in the Turnover Brief; the next absence counts from here
  let d; try { d = await post("/api/turnover/open", { since }); } catch (_) { return; }
  if (d && d.open) tbShow(d);
}

const tbDay = t => new Date(t * 1000).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
const tbKey = (t, mode) => {
  const d = new Date(t * 1000), y = d.getFullYear(), p = x => String(x).padStart(2, "0");
  if (mode === "day") return `${y}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  if (mode === "month") return `${y}-${p(d.getMonth() + 1)}`;
  const m = new Date(d); m.setHours(0, 0, 0, 0); m.setDate(m.getDate() - ((m.getDay() + 6) % 7));  // weeks from Monday
  return `${m.getFullYear()}-${p(m.getMonth() + 1)}-${p(m.getDate())}`;
};
function tbAgo(t) {
  const s = Math.max(0, Date.now() / 1000 - t), m = Math.round(s / 60);
  return m < 60 ? `${m} min ago` : m < 1440 ? `${Math.floor(m / 60)} h ago` : `${Math.floor(m / 1440)} day${m >= 2880 ? "s" : ""} ago`;
}
const tbWhen = t => `${new Date(t * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}, ${tbAgo(t)}`;
function tbSpan(a, b) { const m = Math.round((b - a) / 60); return m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${Math.floor(m / 1440)} d ${Math.floor(m % 1440 / 60)} h`; }
const tbMode = d => { const days = (d.now - d.since) / 86400; return days < 2 ? "day" : days <= 35 ? "week" : "month"; };
const tbSubMode = mode => mode === "week" ? "day" : mode === "month" ? "week" : "";
function tbPeriodName(k, mode) {
  const [y, m, dd] = k.split("-").map(Number);
  if (mode === "month") return new Date(y, m - 1, 1).toLocaleDateString([], { month: "long", year: "numeric" });
  const d = new Date(y, m - 1, dd);
  if (mode === "week") { const e = new Date(d); e.setDate(e.getDate() + 6); return `Week of ${d.toLocaleDateString([], { day: "numeric", month: "short" })}–${e.toLocaleDateString([], { day: "numeric", month: "short" })}`; }
  return d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
}
// The items in view: the period and the part of it picked, cleared ones only when asked.
function tbScope(all) {
  const d = TB.d, mode = tbMode(d), sm = tbSubMode(mode);
  return d.items.filter(x => (all || TB.period === "all" || tbKey(x.ts, mode) === TB.period) && (all || TB.sub === "all" || !sm || tbKey(x.ts, sm) === TB.sub));
}
const tbLive = xs => xs.filter(x => !x.cleared);
function tbLeft() {
  const d = TB.d, live = tbLive(d.items), dec = d.decisions || {};
  return { unread: live.filter(x => !x.read).length, unacked: live.filter(x => ["FLASH", "IMMEDIATE"].includes(x.level) && !x.ack).length,
           decisions: d.owner ? (dec.open || []).length + (dec.review || []).length : 0 };
}

function tbShow(d) {
  TB.d = d; TB.picks = {}; TB.step = 0;
  const mode = tbMode(d);
  if (TB.period !== "all" && !d.items.some(x => tbKey(x.ts, mode) === TB.period)) { TB.period = "all"; TB.sub = "all"; }
  if (!d.owner && TB.tab === "dec") TB.tab = "dash";
  let el = document.getElementById("tbpop");
  if (!el) {
    el = document.createElement("div");
    el.className = "tbpop"; el.id = "tbpop"; el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true"); el.setAttribute("aria-label", "Turnover Brief");
    document.body.appendChild(el);
    const app = document.querySelector(".app"); if (app) app.inert = true;
    document.body.classList.add("lock");
    if (typeof SB !== "undefined" && SB.cards.some(c => c.id === "tb")) { SB.cards = SB.cards.filter(c => c.id !== "tb"); sbStore(); sbDraw(); }
  }
  tbDraw();
}
function tbClose() {
  const el = document.getElementById("tbpop"); if (el) el.remove();
  const app = document.querySelector(".app"); if (app) app.inert = false;
  document.body.classList.remove("lock");
}
// Put off: into the right bar with what is left; it opens again on the next wake or visit.
function tbDefer() {
  const l = tbLeft(); tbClose();
  if (typeof SB === "undefined") return;
  SB.cards = SB.cards.filter(c => c.id !== "tb");
  SB.cards.unshift({ id: "tb", bar: "R", title: "Turnover Brief", html: `<p class="small">${n(l.unread)} unread · ${n(l.unacked)} to acknowledge${TB.d.owner ? ` · ${n(l.decisions)} decisions` : ""}</p><button type="button" class="small primary" data-tbopen>Open the Turnover Brief</button>` });
  SB.col.R = false; sbStore(); sbDraw(); toast("The Turnover Brief waits in the right bar");
}
document.addEventListener("click", async e => {
  if (!e.target.closest("[data-tbopen]")) return;
  try { const d = await api("/api/turnover"); if (d.open) tbShow(d); else toast("Nothing is waiting"); } catch (err) { toast(err.message); }
});

function tbDraw() {
  const d = TB.d, el = document.getElementById("tbpop"); if (!el) return;
  // A redraw on the same tab and period (a Keep, a Veto, a read mark) stays where it was scrolled to.
  const at = `${TB.tab}|${TB.period}|${TB.sub}`, ob = el.querySelector("#tbbody"), keepY = TB.drawn === at ? { b: ob ? ob.scrollTop : 0, p: el.scrollTop } : null;
  TB.drawn = at;
  const mode = tbMode(d), sm = tbSubMode(mode), l = tbLeft(), done = !l.unread && !l.unacked && !l.decisions;
  const keys = [...new Set(d.items.map(x => tbKey(x.ts, mode)))].sort().reverse();
  const unreadIn = k => tbLive(d.items).filter(x => !x.read && tbKey(x.ts, mode) === k).length;
  const subs = TB.period !== "all" && sm ? [...new Set(d.items.filter(x => tbKey(x.ts, mode) === TB.period).map(x => tbKey(x.ts, sm)))].sort().reverse() : [];
  const tabs = TB_TABS.filter(t => t[0] !== "dec" || d.owner);
  const still = [l.unread ? `${n(l.unread)} unread` : "", l.unacked ? `${n(l.unacked)} Flash or Immediate to acknowledge` : "", l.decisions ? `${n(l.decisions)} decision${l.decisions !== 1 ? "s" : ""} to make` : ""].filter(Boolean).join(" · ");
  el.innerHTML = `<header class="tbh">
      <div class="tbtitle"><b>TURNOVER BRIEF</b><span class="tbtag">From the Picket Line: while you were away</span>
        <span class="small muted">Away ${esc(tbSpan(d.since, d.now))}, since ${esc(tbWhen(d.since))}</span></div>
      <span class="spacer"></span>
      <span class="small ${done ? "ok" : "muted"} tbstill" aria-live="polite">${done ? "All caught up" : `Still to do: ${esc(still)}`}</span>
      <button type="button" class="small" data-tbdefer>Keep in side bar</button>
      <button type="button" class="small primary" data-tbdone${done ? "" : " aria-disabled=\"true\""}>Done</button></header>
    <nav class="tbper" aria-label="Period">
      <select class="tbpersel" data-tbper aria-label="Period"><option value="all">Whole time away</option>${keys.map(k => `<option value="${esc(k)}"${TB.period === k ? " selected" : ""}>${esc(tbPeriodName(k, mode))} (${n(unreadIn(k))} unread)</option>`).join("")}</select>
      <div class="tbpertabs" role="tablist"><button type="button" role="tab" class="tbpt${TB.period === "all" ? " on" : ""}" aria-selected="${TB.period === "all"}" data-tbp="all">Whole time away</button>
        ${keys.map(k => `<button type="button" role="tab" class="tbpt${TB.period === k ? " on" : ""}" aria-selected="${TB.period === k}" data-tbp="${esc(k)}">${esc(tbPeriodName(k, mode))}${unreadIn(k) ? ` <span class="tbn">${n(unreadIn(k))}</span>` : ""}</button>`).join("")}</div>
      ${subs.length > 1 ? `<select data-tbsub aria-label="${sm === "day" ? "Day" : "Week"}"><option value="all">Every ${sm}</option>${subs.map(k => `<option value="${esc(k)}"${TB.sub === k ? " selected" : ""}>${esc(tbPeriodName(k, sm))}</option>`).join("")}</select>` : ""}
    </nav>
    <nav class="tbtabs" role="tablist" aria-label="Section">${tabs.map(([k, t]) => `<button type="button" role="tab" class="tbt${TB.tab === k ? " on" : ""}" aria-selected="${TB.tab === k}" data-tbt="${k}">${esc(t)}${k === "dec" && l.decisions ? ` <span class="tbn">${n(l.decisions)}</span>` : ""}</button>`).join("")}</nav>
    <div class="tbbody" id="tbbody">${tbBody()}</div>
    ${TB.undo ? `<div class="tbundo" role="status">${esc(TB.undo.text)} <button type="button" class="small" data-tbundo>Undo</button></div>` : ""}`;
  el.querySelector("[data-tbdefer]").onclick = tbDefer;
  el.querySelector("[data-tbdone]").onclick = tbDone;
  el.querySelectorAll("[data-tbp]").forEach(b => b.onclick = () => { TB.period = b.dataset.tbp; TB.sub = "all"; tbDraw(); });
  const ps = el.querySelector("[data-tbper]"); if (ps) ps.onchange = () => { TB.period = ps.value; TB.sub = "all"; tbDraw(); };
  const ss = el.querySelector("[data-tbsub]"); if (ss) ss.onchange = () => { TB.sub = ss.value; tbDraw(); };
  el.querySelectorAll("[data-tbt]").forEach(b => b.onclick = () => { TB.tab = b.dataset.tbt; TB.step = 0; tbDraw(); });
  const ub = el.querySelector("[data-tbundo]"); if (ub) ub.onclick = tbUndo;
  tbWire(el);
  if (keepY) { const nb = el.querySelector("#tbbody"); if (nb) nb.scrollTop = keepY.b; el.scrollTop = keepY.p; }
  clearTimeout(TB.readT); TB.readT = setTimeout(tbReadShown, 1500);
}

// What is on screen in the News, Piquet status and Log tabs counts as read after a moment there.
async function tbReadShown() {
  if (!["news", "status", "log"].includes(TB.tab) || !document.getElementById("tbpop")) return;
  const ids = [...document.querySelectorAll("#tbbody [data-tbid][data-unread]")].map(x => x.dataset.tbid);
  if (!ids.length) return;
  try { const d = await post("/api/turnover/mark", { ids, what: "read" }); TB.d = d; tbDraw(); } catch (_) {}
}

function tbItem(x) {
  const lv = x.level_first && x.level_first !== x.level && TB_LV[x.level] ? ` <span class="tbnow">now ${esc(TB_LV[x.level])}</span>` : "";
  const st = x.kind === "status" ? `<span class="tbst ${esc(x.status || "")}">${esc(x.what || "Piquet")}</span> ` : "";
  return `<li class="tbi lv-${esc(x.level)}${x.cleared ? " cleared" : ""}" data-tbid="${esc(x.id)}"${x.read || x.cleared ? "" : " data-unread"}>
    <div class="tbil">${st}<a href="${esc(x.href || "#")}" data-tbgo>${esc(x.headline || "")}</a>${lv}</div>
    <div class="small muted">${esc(tbWhen(x.ts))}${x.where ? ` · ${esc(x.where)}` : ""}${x.sources ? ` · ${n(x.sources)} outlet${x.sources !== 1 ? "s" : ""}` : ""}${x.ack ? " · acknowledged" : ""}</div>
    ${x.summary ? `<p class="small tbsum">${esc(x.summary)}</p>` : ""}
    ${(x.links || []).length ? `<p class="small tblinks">${x.links.map(k => `<a href="${esc(k.url)}" target="_blank" rel="noopener noreferrer">${esc(k.source || "source")}</a>`).join(" · ")}</p>` : ""}
    <div class="tbia">${x.cleared ? `<button type="button" class="small ghost" data-tbput="${esc(x.id)}">Put back</button>` : `<button type="button" class="small ghost" data-tbclr="${esc(x.id)}">Clear</button>`}</div></li>`;
}
// Batch clears for what is in view, each saying how many it takes; Flash and Immediate are acknowledged as they go.
function tbBatch() {
  const sc = tbLive(tbScope()), where = TB.period === "all" ? "" : ` in ${tbPeriodName(TB.sub !== "all" ? TB.sub : TB.period, TB.sub !== "all" ? tbSubMode(tbMode(TB.d)) : tbMode(TB.d))}`;
  const opts = [["all", `Clear all${where}`, sc],
    ["status", `Clear only Piquet status${where}`, sc.filter(x => x.kind === "status")],
    ["news", `Clear everything but Piquet status${where}`, sc.filter(x => x.kind !== "status")],
    ["read", `Clear what's read${where}`, sc.filter(x => x.read)],
    ["PRIORITY", `Clear Priority${where}`, sc.filter(x => x.level === "PRIORITY")],
    ["THEATER", `Clear theater days${where}`, sc.filter(x => x.level === "THEATER")],
    ["IMMEDIATE", `Clear Immediate${where}`, sc.filter(x => x.level === "IMMEDIATE")],
    ["FLASH", `Clear Flash${where}`, sc.filter(x => x.level === "FLASH")]].filter(o => o[2].length);
  const allLive = tbLive(TB.d.items);
  if (TB.period !== "all" && allLive.length > sc.length) opts.push(["everything", "Clear all, every period", allLive]);
  TB.batch = Object.fromEntries(opts.map(o => [o[0], o[2].map(x => x.id)]));
  const cl = tbScope().filter(x => x.cleared).length;
  return `<div class="tbbatch" role="group" aria-label="Clear in one go">${opts.map(o => `<button type="button" class="small" data-tbbatch="${o[0]}">${esc(o[1])} <b>${n(o[2].length)}</b></button>`).join("")}
    ${cl ? `<button type="button" class="small ghost" data-tbshowcl>${TB.showCleared ? "Hide" : "Show"} cleared (${n(cl)})</button>` : ""}</div>`;
}
function tbList(xs, groupBy) {
  const shown = xs.filter(x => TB.showCleared || !x.cleared);
  if (!shown.length) return `<p class="muted">Nothing here.</p>`;
  if (!groupBy) return `<ul class="tblist">${shown.map(tbItem).join("")}</ul>`;
  const groups = {}; shown.forEach(x => (groups[groupBy(x)] = groups[groupBy(x)] || []).push(x));
  return Object.entries(groups).map(([g, ys]) => {
    const unacked = ys.filter(x => ["FLASH", "IMMEDIATE"].includes(x.level) && !x.ack && !x.cleared);
    return `<section class="tbg"><h4>${esc(g)} <span class="muted">${n(ys.length)}</span>${unacked.length ? ` <button type="button" class="small primary" data-tback="${esc(unacked.map(x => x.id).join(","))}">I've seen these ${n(unacked.length)}</button>` : ""}</h4><ul class="tblist">${ys.map(tbItem).join("")}</ul></section>`;
  }).join("");
}
// A list tab's At a glance: how many, how many still unread, how many to acknowledge, how many cleared.
function tbGlance(xs) {
  const live = xs.filter(x => !x.cleared), unacked = live.filter(x => ["FLASH", "IMMEDIATE"].includes(x.level) && !x.ack).length;
  return tabSlim([{ v: n(xs.length), l: "items" }, { v: n(live.filter(x => !x.read).length), l: "unread" }, { v: n(unacked), l: "to acknowledge", cls: unacked ? "bad" : "" }, { v: n(xs.length - live.length), l: "cleared" }]);
}
function tbBody() {
  const d = TB.d, sc = tbScope();
  if (TB.tab === "news") {
    const order = ["FLASH", "IMMEDIATE", "PRIORITY", "THEATER"], xs = sc.filter(x => x.kind === "news").sort((a, b) => order.indexOf(a.level) - order.indexOf(b.level) || b.ts - a.ts);
    return tbGlance(xs) + tbBatch() + tbList(xs, x => TB_LV[x.level] || x.level);
  }
  if (TB.tab === "status") { const xs = sc.filter(x => x.kind === "status"); return tbGlance(xs) + tbBatch() + tbList(xs, x => x.what || "Piquet"); }
  if (TB.tab === "log") return tbGlance(sc) + tbBatch() + tbList([...sc].sort((a, b) => b.ts - a.ts));
  if (TB.tab === "net") { const t = Object.values(d.network.days || {}).reduce((a, v) => ({ r: a.r + v.requests, f: a.f + v.refused, c: a.c + v.checks, x: a.x + v.drops }), { r: 0, f: 0, c: 0, x: 0 });
    return tabSlim([{ v: n(t.r), l: "requests" }, { v: n(t.f), l: "refused", cls: t.f ? "bad" : "" }, { v: n(t.c), l: "bot checks" }, { v: n(t.x), l: "dropped" }]) + tbNet(); }
  if (TB.tab === "dec") return tabSlim([{ v: n(tbLeft().decisions), l: "decisions waiting", cls: tbLeft().decisions ? "bad" : "good" }]) + tbDec();
  return tbDash();
}
function tbCard(t, big, sub, go, tone) { return `<button type="button" class="tbcard${tone ? " " + tone : ""}" data-tbt="${go}"><span class="small muted">${esc(t)}</span><b>${big}</b><span class="small">${sub}</span></button>`; }
function tbDash() {
  const d = TB.d, sc = tbLive(tbScope()), l = tbLeft(), c = lv => sc.filter(x => x.level === lv).length;
  const st = sc.filter(x => x.kind === "status"), fails = st.filter(x => x.status === "fail"), sends = st.filter(x => x.log === "push"), briefs = st.filter(x => x.log === "brief");
  const mode = tbMode(d), dayTs = k => { const [y, m, dd] = k.split("-").map(Number); return new Date(y, m - 1, dd, 12).getTime() / 1000; };
  const net = Object.entries(d.network.days || {}).filter(([k]) => TB.period === "all" || tbKey(dayTs(k), mode) === TB.period);
  const nsum = net.reduce((a, [, v]) => ({ refused: a.refused + v.refused, drops: a.drops + v.drops, checks: a.checks + v.checks }), { refused: 0, drops: 0, checks: 0 });
  const ip = d.ipr || {}, u = d.update;
  // A new version waits here for Update (or installs by itself when Settings, Updates says so).
  const upd = u ? `<div class="tbupd${u.diverged ? " warn" : ""}"><div><b>Update ready: ${esc(u.commit)}</b> <span class="small muted">${esc(u.date || "")} · ${n(u.changes)} change${u.changes === 1 ? "" : "s"}${u.source === "fork" ? " · from your fork" : ""}</span>
      ${(u.titles || []).length ? `<ul class="small">${u.titles.slice(0, 5).map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
      ${u.diverged ? `<p class="small">This copy has commits the update source doesn't have. Merge them by hand, then press Update.</p>` : u.auto ? `<p class="small muted">Installs by itself at the next check.</p>` : ""}</div>
      ${u.diverged ? "" : `<button type="button" class="primary" data-tbupd>${u.auto ? "Update now" : "Update"}</button>`}</div>` : "";
  return `${TB.period === "all" && (d.bluf || []).length ? `<div class="tbbluf"><b>BLUF</b> ${d.bluf.map(esc).join(" ")}</div>` : ""}${upd}<div class="tbdash">
    ${tbCard("Flash · Immediate · Priority", `${n(c("FLASH"))} · ${n(c("IMMEDIATE"))} · ${n(c("PRIORITY"))}`, "events while away", "news", c("FLASH") ? "flash" : "")}
    ${tbCard("Theater days", n(c("THEATER")), "days of fighting reported", "news")}
    ${tbCard("Briefs built", n(briefs.filter(x => x.status !== "fail").length), `${n(sends.filter(x => x.status === "ok").length)} sends, ${n(sends.filter(x => x.status === "fail").length)} failed`, "status")}
    ${tbCard("Failures", n(fails.length), fails[0] ? esc(fails[0].headline.slice(0, 70)) : "none", "status", fails.length ? "warn" : "")}
    ${tbCard("IP reputation (estimate)", ip.score == null ? esc(ip.level || "–") : `${n(ip.score)} · ${esc(ip.level)}`, ip.range ? `likely ${ip.range[0]}–${ip.range[1]}${ip.yesterday != null ? `, yesterday ${ip.yesterday}` : ""}` : "", "net", ip.tone === "ok" ? "" : "warn")}
    ${tbCard("Network", `${n(nsum.refused)} refused`, `${n(nsum.checks)} bot checks, ${n(nsum.drops)} dropped`, "net")}
    ${(() => { const a = (d.network || {}).answers || {}, cs = a.codes || [], not = cs.reduce((s, c) => s + c.n, 0), bad = cs.filter(c => c.code !== 304).reduce((s, c) => s + c.n, 0);
      return a.total ? tbCard("Answers other than 200", n(not), cs.slice(0, 3).map(c => `${c.code || "none"}: ${n(c.n)}`).join(", ") || "every answer 200", "net", bad ? "warn" : "") : ""; })()}
    ${d.owner ? tbCard("Decisions", n(l.decisions), l.decisions ? "waiting for you" : "none waiting", "dec", l.decisions ? "warn" : "") : ""}
    ${tbCard("Left to do", n(l.unread + l.unacked), `${n(l.unread)} unread, ${n(l.unacked)} to acknowledge`, "news", l.unread + l.unacked ? "" : "ok")}
  </div>${tbBatch()}`;
}
function tbNet() {
  const d = TB.d, ip = d.ipr || {}, days = Object.entries(d.network.days || {}).reverse();
  return `<div class="tbnet">
    ${typeof iprHtml === "function" && ip.score != null ? `<div class="iprdlg">${iprHtml(Object.assign({ counts: {}, reasons: ip.reasons || [] }, ip))}</div>` : ""}
    <h4>By day</h4><div class="tbl-wrap"><table class="tbnett"><thead><tr><th>Day</th><th>Requests</th><th>Refused</th><th>Bot checks</th><th>Slow down</th><th>Dropped</th></tr></thead>
    <tbody>${days.map(([k, v]) => `<tr><td>${esc(tbPeriodName(k, "day"))}</td><td class="num">${n(v.requests)}</td><td class="num">${n(v.refused)}</td><td class="num">${n(v.checks)}</td><td class="num">${n(v.rate)}</td><td class="num">${n(v.drops)}</td></tr>`).join("")}</tbody></table></div>
    ${(d.network.hosts || []).length ? `<h4>Sites that refused most</h4><ul class="small">${d.network.hosts.map(h => `<li>${esc(h.host)} <span class="muted">${n(h.n)}</span></li>`).join("")}</ul>` : ""}
    ${tbAnswers()}</div>`;
}
// Answers other than 200 while away, by code: what each means, what can be done, and the sites that gave it, each
// with Find in Sources so the owner can fix, slow or turn it off there.
function tbAnswers() {
  const a = (TB.d.network || {}).answers || {}, codes = a.codes || [];
  if (!a.total) return "";
  const not = codes.reduce((s, c) => s + c.n, 0);
  return `<h4>Answers other than 200 <span class="muted">${n(not)} of ${n(a.total)}</span></h4>
    ${codes.length ? `<div class="tbcodes">${codes.map(c => `<details class="tbcode"${c.code !== 304 && c.n >= 5 ? " open" : ""}>
      <summary><b class="tbcodeno">${c.code ? esc(String(c.code)) : "–"}</b> <b>${esc(c.name)}</b> <span class="muted">${n(c.n)} answer${c.n !== 1 ? "s" : ""}, ${n(c.hosts.length + (c.more || 0))} site${c.hosts.length + (c.more || 0) !== 1 ? "s" : ""}</span></summary>
      <p class="small">${esc(c.meaning)}</p><p class="small"><b>What to do:</b> ${esc(c.todo)}</p>
      <table class="tbnett"><thead><tr><th>Site</th><th class="num">${c.code ? esc(String(c.code)) : "No answer"}</th><th class="num">200</th><th></th></tr></thead><tbody>
      ${c.hosts.map(h => `<tr><td>${esc(h.host)}${h.only && h.n >= 3 ? ` <span class="tbonly">only ${c.code ? esc(String(c.code)) : "no answer"}</span>` : ""}</td><td class="num">${n(h.n)}</td><td class="num">${n(h.ok)}</td>
        <td><button type="button" class="small ghost" data-tbsrc="${esc(h.host)}">Find in Sources</button></td></tr>`).join("")}
      ${c.more ? `<tr><td colspan="4" class="small muted">and ${n(c.more)} more</td></tr>` : ""}</tbody></table></details>`).join("")}</div>`
    : `<p class="small muted">Every answer was 200.</p>`}`;
}

/* ---- The decision matrix. Each proposal a row: its evidence, what it would cost and save, the recommendation and
   the choices; Walk through steps one at a time; Apply decisions sends them together. Changes applied for you wait
   for Keep or Veto. Only the host and Owners see this tab (the server checks again). */
function tbDec() {
  const dec = TB.d.decisions || {}, open = dec.open || [], rev = dec.review || [], rows = [...rev.map(p => ({ ...p, auto: true })), ...open];
  if (dec.error) return `<p class="muted">${esc(dec.error)}</p>`;
  const choice = p => TB.picks[p.id] || {};
  const vals = p => (p.values || []).length > 1 ? `<select data-tbval="${esc(p.id)}" aria-label="Value for ${esc(p.title)}">${p.values.map((v, i) => `<option value="${i}"${JSON.stringify(choice(p).value ?? p.value) === JSON.stringify(v) ? " selected" : ""}>${esc(p.value_labels[i])}</option>`).join("")}</select>` : "";
  const btns = p => p.auto ? [["keep", "Keep"], ["veto", "Veto"]] : [["approve", "Approve"], ["not_now", "Not now"], ["never", "Never"]];
  const row = (p, i) => `<tr class="${choice(p).choice ? "picked" : ""}${TB.walk && i === TB.step ? " here" : ""}" data-tbrow="${i}">
      <td><b>${esc(p.title)}</b>${p.auto ? `<br><span class="tbauto">Applied for you ${p.decided ? esc(tbAgo(p.decided.at)) : ""}</span>` : ""}</td>
      <td class="small">${esc(p.evidence)}</td><td class="small">${esc(p.lost)}</td><td class="small">${esc(p.saved)}</td>
      <td class="small"><b>${esc(p.action)}</b>${p.low_risk ? ' <span class="muted">(low risk)</span>' : ""}</td>
      <td><div class="tbch" role="group" aria-label="Choice for ${esc(p.title)}">${btns(p).map(([k, t]) => `<button type="button" class="small${choice(p).choice === k ? " on" : ""}" data-tbpick="${esc(p.id)}" data-c="${k}" aria-pressed="${choice(p).choice === k}">${t}</button>`).join("")}${p.auto ? "" : vals(p)}</div></td></tr>`;
  const picked = rows.filter(p => choice(p).choice).length;
  const walk = TB.walk && rows[TB.step] ? (() => { const p = rows[TB.step]; return `<div class="tbwalk"><p class="small muted">${n(TB.step + 1)} of ${n(rows.length)}</p><h3>${esc(p.title)}</h3>
      <p>${esc(p.evidence)}</p><p class="small"><b>What it costs:</b> ${esc(p.lost)} · <b>What it saves:</b> ${esc(p.saved)}</p>
      <p class="small"><b>Recommended:</b> ${esc(p.action)}${p.auto ? " (already applied for you)" : ""}</p>
      <div class="tbch">${btns(p).map(([k, t]) => `<button type="button" class="${choice(p).choice === k ? "on " : ""}" data-tbpick="${esc(p.id)}" data-c="${k}" aria-pressed="${choice(p).choice === k}">${t}</button>`).join("")}${p.auto ? "" : vals(p)}</div>
      <div class="row"><button type="button" class="small" data-tbstep="-1"${TB.step ? "" : " disabled"}>Back</button><button type="button" class="small" data-tbstep="1">${TB.step < rows.length - 1 ? "Next" : "Summary"}</button></div></div>`; })() : "";
  const summary = TB.walk && TB.step >= rows.length ? `<div class="tbwalk"><h3>Summary</h3><ul>${rows.map(p => `<li>${esc(p.title)}: <b>${esc({ approve: "Approve", not_now: "Not now", never: "Never", keep: "Keep", veto: "Veto" }[choice(p).choice] || "not decided")}</b>${choice(p).value !== undefined && !p.auto ? ` (${esc(p.value_labels[p.values.findIndex(v => JSON.stringify(v) === JSON.stringify(choice(p).value))] || "")})` : ""}</li>`).join("")}</ul></div>` : "";
  const holds = (dec.holds || []).length ? `<details class="tbholds"><summary>In place now (${n(dec.holds.length)})</summary><ul class="small">${dec.holds.map(h => `<li>${esc(h.host)}: ${esc(h.why || h.mode)}${h.pid ? ` <button type="button" class="small ghost" data-tbveto="${esc(h.pid)}">Veto</button>` : ""}</li>`).join("")}</ul>${dec.bing ? `<p class="small">Bing: ${n(dec.bing.fan)} searches, ${dec.bing.gap} s apart <button type="button" class="small ghost" data-tbveto="${esc(dec.bing.pid)}">Veto</button></p>` : ""}${(dec.quiet_hours || []).length ? `<p class="small">No heavy pulls at: ${dec.quiet_hours.map(h => String(h).padStart(2, "0") + ":00").join(", ")}</p>` : ""}</details>` : "";
  const hist = (dec.history || []).filter(h => !rows.some(p => p.id === h.id)).slice(0, 20);
  return `<div class="tbdec">
    ${rows.length ? `<div class="row tbdecbar"><button type="button" class="small" data-tbwalk>${TB.walk ? "Show as a table" : "Walk through"}</button>
      <button type="button" class="small" data-tbrec>Recommended for all</button>
      ${rev.length ? `<button type="button" class="small" data-tbkeepall>Keep all applied for you (${n(rev.length)})</button>` : ""}
      ${open.length ? `<button type="button" class="small" data-tbnotnow>Not now for all (${n(open.length)})</button>` : ""}
      <span class="spacer"></span><button type="button" class="small primary" data-tbapply${picked ? "" : " disabled"}>Apply decisions (${n(picked)})</button></div>` : `<p class="muted">No decisions waiting.</p>`}
    ${TB.walk ? walk + summary : rows.length ? `<div class="tbl-wrap"><table class="tbmx"><thead><tr><th>Proposal</th><th>Evidence</th><th>What it costs</th><th>What it saves</th><th>Recommended</th><th>Your choice</th></tr></thead><tbody>${rows.map(row).join("")}</tbody></table></div>` : ""}
    ${holds}
    ${hist.length ? `<details class="tbhist"><summary>Decided before (${n(hist.length)})</summary><ul class="small">${hist.map(h => `<li>${esc(h.title)}: <b>${esc(h.choice)}</b> by ${esc(h.by || "")} ${esc(tbAgo(h.at))}${["approve", "auto", "keep"].includes(h.choice) ? ` <button type="button" class="small ghost" data-tbveto="${esc(h.id)}">Veto</button>` : ""}</li>`).join("")}</ul></details>` : ""}
  </div>`;
}
async function tbDecide(items) {
  try { const v = await post("/api/advisor/decide", { items }); TB.d.decisions = v; TB.picks = {}; TB.walk = false; TB.step = 0; tbDraw(); toast(`${items.length} decision${items.length !== 1 ? "s" : ""} applied`); }
  catch (err) { toast(err.message); }
}

function tbWire(el) {
  const ids = s => s.split(",").filter(Boolean);
  el.querySelectorAll("[data-tbclr]").forEach(b => b.onclick = () => tbClear([b.dataset.tbclr]));
  el.querySelectorAll("[data-tbput]").forEach(b => b.onclick = () => tbMark([b.dataset.tbput], "cleared", false));
  el.querySelectorAll("[data-tback]").forEach(b => b.onclick = () => tbMark(ids(b.dataset.tback), "ack", true));
  el.querySelectorAll("[data-tbbatch]").forEach(b => b.onclick = () => tbClear(TB.batch[b.dataset.tbbatch] || [], b.textContent.replace(/\s+\d[\d,]*$/, "").trim()));
  const ub = el.querySelector("[data-tbupd]"); if (ub) ub.onclick = () => { const s = $("#selfupd"); if (!s) return; tbDefer(); if (typeof updLabel === "function") updLabel({ ...UPD, avail: TB.d.update }); s.click(); };
  const sc = el.querySelector("[data-tbshowcl]"); if (sc) sc.onclick = () => { TB.showCleared = !TB.showCleared; tbDraw(); };
  el.querySelectorAll("[data-tbgo]").forEach(a => a.onclick = () => { tbDefer(); });
  el.querySelectorAll("[data-tbsrc]").forEach(b => b.onclick = () => { const h = b.dataset.tbsrc; tbDefer(); location.hash = "#sources";
    setTimeout(() => { const q = document.getElementById("sq"); if (q) { q.value = h.replace(/^www\./, ""); q.dispatchEvent(new Event("input", { bubbles: true })); } }, 400); });
  el.querySelectorAll("[data-tbpick]").forEach(b => b.onclick = () => { const p = TB.picks[b.dataset.tbpick] || {}; TB.picks[b.dataset.tbpick] = { ...p, choice: p.choice === b.dataset.c ? undefined : b.dataset.c }; tbDraw(); });
  el.querySelectorAll("[data-tbval]").forEach(s => s.onchange = () => { const all = [...(TB.d.decisions.open || []), ...(TB.d.decisions.review || [])], p = all.find(x => x.id === s.dataset.tbval);
    TB.picks[p.id] = { ...(TB.picks[p.id] || {}), value: p.values[+s.value], choice: (TB.picks[p.id] || {}).choice || "approve" }; tbDraw(); });
  const w = el.querySelector("[data-tbwalk]"); if (w) w.onclick = () => { TB.walk = !TB.walk; TB.step = 0; tbDraw(); };
  el.querySelectorAll("[data-tbstep]").forEach(b => b.onclick = () => { TB.step = Math.max(0, TB.step + +b.dataset.tbstep); tbDraw(); });
  const rec = el.querySelector("[data-tbrec]"); if (rec) rec.onclick = () => { const dec = TB.d.decisions; (dec.review || []).forEach(p => TB.picks[p.id] = { choice: "keep" }); (dec.open || []).forEach(p => TB.picks[p.id] = { choice: "approve", value: p.value }); tbDraw(); };
  const ka = el.querySelector("[data-tbkeepall]"); if (ka) ka.onclick = () => { (TB.d.decisions.review || []).forEach(p => TB.picks[p.id] = { choice: "keep" }); tbDraw(); };
  const nn = el.querySelector("[data-tbnotnow]"); if (nn) nn.onclick = () => { (TB.d.decisions.open || []).forEach(p => TB.picks[p.id] = { choice: "not_now" }); tbDraw(); };
  const ap = el.querySelector("[data-tbapply]"); if (ap) ap.onclick = () => tbDecide(Object.entries(TB.picks).filter(([, v]) => v.choice).map(([id, v]) => ({ id, choice: v.choice, value: v.value })));
  el.querySelectorAll("[data-tbveto]").forEach(b => b.onclick = async () => { if (await confirmDo("Veto this change?", "<p>It is reversed now; the advisor asks again only if the evidence grows threefold.</p>", "Veto")) tbDecide([{ id: b.dataset.tbveto, choice: "veto" }]); });
}
async function tbMark(ids, what, on) {
  if (!ids.length) return;
  try { TB.d = await post("/api/turnover/mark", { ids, what, on }); tbDraw(); } catch (err) { toast(err.message); }
}
async function tbClear(ids, label) {
  if (!ids.length) return;
  const byId = Object.fromEntries(TB.d.items.map(x => [x.id, x]));
  const un = ids.filter(i => byId[i] && ["FLASH", "IMMEDIATE"].includes(byId[i].level) && !byId[i].ack);
  if (un.length && !(await confirmDo("Flash and Immediate", `<p>This clears ${n(un.length)} Flash or Immediate item${un.length !== 1 ? "s" : ""} you haven't acknowledged. Clearing them says you've seen them.</p>`, "I've seen them, clear"))) return;
  try {
    if (un.length) await post("/api/turnover/mark", { ids: un, what: "ack" });
    TB.d = await post("/api/turnover/mark", { ids, what: "cleared" });
    TB.undo = { ids, text: `${label || "Cleared"}: ${n(ids.length)} item${ids.length !== 1 ? "s" : ""}.` };
    tbDraw();
  } catch (err) { toast(err.message); }
}
async function tbUndo() {
  if (!TB.undo) return;
  const ids = TB.undo.ids; TB.undo = null;
  await tbMark(ids, "cleared", false);
}
async function tbDone() {
  const l = tbLeft();
  if (l.unread || l.unacked || l.decisions) {
    TB.tab = l.decisions && !l.unread && !l.unacked ? "dec" : "news"; tbDraw();
    toast("Read, clear or acknowledge what's left first" + (l.decisions ? ", and make the decisions" : ""));
    return;
  }
  try { await post("/api/turnover/done", {}); tbClose(); TB.d = null; TB.undo = null; toast("Caught up"); }
  catch (err) { toast(err.message); }
}
