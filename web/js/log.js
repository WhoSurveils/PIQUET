/* ================= log ================= */
const LG = { hours: 24, status: "", name: "", kind: "", q: "", err: "", errLabel: "", sum: null, rows: [], more: false };
const LG_ST = [["", "All"], ["fail", "Failures"], ["warn", "Warnings"], ["ok", "OK"], ["skip", "Skipped"]];
const hhmm = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const dayOf = ts => new Date(ts * 1000).toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
const mb = b => b ? (b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB") : "";
const secsTxt = x => x == null ? "" : x < 60 ? `${x}s` : `${Math.floor(x / 60)}m ${Math.round(x % 60)}s`;
async function loadLog() {
  $("#lgwin").innerHTML = [[1, "1h"], [6, "6h"], [24, "24h"], [72, "3d"], [168, "7d"]].map(([h, l]) => `<button type="button" data-h="${h}" class="${LG.hours === h ? "on" : ""}">${l}</button>`).join("");
  $("#lgst").innerHTML = LG_ST.map(([k, l]) => `<button type="button" data-st="${k}" class="${LG.status === k ? "on" : ""}">${l}</button>`).join("");
  LG.sum = await api(`/api/log/summary?hours=${LG.hours}`);
  renderLogSummary();
  const S = LG.sum;
  $("#lgkind").innerHTML = `<option value="">Every kind</option>` + Object.entries(S.kinds).filter(([k]) => k !== "console").map(([k, l]) => `<option value="${k}"${LG.kind === k ? " selected" : ""}>${esc(l)}${S.counts[k] ? ` (${n(Object.values(S.counts[k]).reduce((a, b) => a + b, 0))})` : ""}</option>`).join("");
  const names = LG.kind ? (S.names[LG.kind] || []) : [...new Set(Object.entries(S.names).filter(([k]) => k !== "console").flatMap(([, v]) => v))].sort();
  if (LG.name && !names.includes(LG.name)) names.unshift(LG.name);
  $("#lgname").innerHTML = `<option value="">Any name</option>` + names.map(x => `<option${x === LG.name ? " selected" : ""}>${esc(x)}</option>`).join("");
  loadSlow();
  await loadLogRows(false);
}
/* ----- Slowest requests: how long each page request takes on this Piquet, slowest average first ----- */
const SLOW = { d: null, all: false };
async function loadSlow() {
  try { SLOW.d = await api("/api/timings"); } catch (e) { $("#lgslow").innerHTML = `<div class="small muted">${esc(e.message)}</div>`; return; }
  renderSlow();
}
function renderSlow() {
  const d = SLOW.d, rows = d.rows || [], shown = SLOW.all ? rows : rows.slice(0, 20);
  if (!rows.length) { $("#lgslow").innerHTML = `<div class="small muted">None counted yet.</div><div class="row small"><button class="ghost" id="slclear">Clear</button></div>`; return; }
  $("#lgslow").innerHTML = `<div class="small muted">Since ${d.since ? ago(d.since) : "now"}</div>
    <div class="tbl"><table><thead><tr><th>Request</th><th class="num">Times</th><th class="num">Average</th><th class="num">Slowest</th><th class="num">Last</th><th class="num">1 s+</th></tr></thead><tbody>
    ${shown.map(r => `<tr${r.avg >= 1000 ? ' class="slowrow"' : ""}><td><code>${esc(r.key)}</code></td><td class="num">${n(r.n)}</td><td class="num">${msTxt(r.avg)}</td>
      <td class="num" title="${esc(r.max_q || "")}">${msTxt(r.max)}</td><td class="num">${msTxt(r.last)}</td><td class="num">${r.slow ? n(r.slow) : ""}</td></tr>`).join("")}</tbody></table></div>
    <div class="row small">${rows.length > 20 ? `<button class="ghost" id="slall">${SLOW.all ? "Show 20" : `Show all ${n(rows.length)}`}</button>` : ""}<button class="ghost" id="slcopy">Copy list</button><button class="ghost" id="slclear">Clear</button></div>`;
}
async function copyOut(txt) {
  try { await navigator.clipboard.writeText(txt); return true; } catch (_) {}
  // A Pi reached over plain http is not a secure page, so the clipboard is refused: the old way still works.
  const t = document.createElement("textarea"); t.value = txt; t.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(t); t.select();
  let ok = false; try { ok = document.execCommand("copy"); } catch (_) {} t.remove(); return ok;
}
$("#lgslow").addEventListener("click", async e => {
  if (e.target.closest("#slall")) { SLOW.all = !SLOW.all; renderSlow(); return; }
  if (e.target.closest("#slclear")) { if (!await confirmDo("Clear the timing history?", "<p>Every request time kept for Slowest requests is deleted. It can't be brought back.</p>", "Clear")) return; try { SLOW.d = await post("/api/timings/clear", {}); renderSlow(); toast("Cleared"); } catch (er) { toast(er.message); } return; }
  if (e.target.closest("#slcopy")) {
    const d = SLOW.d, txt = `Slowest requests, since ${d.since ? new Date(d.since * 1000).toISOString().slice(0, 16).replace("T", " ") : "?"}\n` +
      d.rows.map(r => `${r.key} | ${r.n}x | avg ${msTxt(r.avg)} | max ${msTxt(r.max)}${r.max_q ? ` (${r.max_q})` : ""} | last ${msTxt(r.last)} | 1s+ ${r.slow}${r.fail ? ` | failed ${r.fail}` : ""}`).join("\n");
    toast(await copyOut(txt) ? `Copied ${d.rows.length} rows.` : "Couldn't copy here. Try a desktop browser."); }
});
function renderLogSummary() {
  const S = LG.sum, st = S.state, C = k => S.counts[k] || {};
  const pullRuns = Object.values(C("pull")).reduce((a, b) => a + b, 0);
  const tile = (v, label, cls = "") => `<div class="kpi ${cls}"><b>${v}</b><span>${label}</span></div>`;
  let h = `<div class="lgline"><span>Running <b>${esc(st.version || "?")}</b>${st.started ? `, started ${ago(st.started)}` : ""}</span>
    <span>${st.busy ? `Working on <b>${esc(st.busy)}</b>` : "Idle"}</span><span><b>${st.month_gb} GB</b> downloaded this month</span><span><b>${n(st.disk_mb)} MB</b> on disk</span>
    ${st.over_budget ? `<span style="color:var(--flash)"><b>Data cap reached, scheduled pulls paused</b></span>` : ""}</div>
  <div class="kpis">${tile(n(S.failures), "failures", S.failures ? "bad" : "good")}${tile(n(S.warnings), "warnings")}
    ${tile(`${n(C("pull").ok || 0)}<small style="font-size:15px;color:var(--muted)"> / ${n(pullRuns)}</small>`, "pulls worked")}
    ${tile(`${n(C("push").ok || 0)}${C("push").fail ? `<small style="font-size:15px;color:var(--flash)"> · ${C("push").fail} failed</small>` : ""}`, "pushes sent")}
    ${tile(n((C("request").info || 0)), "phone requests")}${tile(n(Object.values(C("brief")).reduce((a, b) => a + b, 0)), "briefs built")}</div>`;
  h += `<h2 data-open>Today's briefs</h2><div class="lgbriefs">${Object.entries(S.briefs).map(([k, b]) => `<div><b>${esc(b.name)} · ${esc(b.time || "")}</b>
    ${b.sent ? `<span style="color:var(--ok)">Sent ${hhmm(b.sent).slice(0, 5)} to ${esc((b.delivery.to || []).join(", "))}</span>`
      : b.delivery ? `<span style="color:${(b.delivery.failed || []).length ? "var(--flash)" : "var(--muted)"}">${esc(b.outcome.replace(b.name + " ", "").replace(/^./, c => c.toUpperCase()))}</span>`
      : b.handled ? `<span class="muted">Built ${hhmm(b.handled).slice(0, 5)}, not sent</span>` : `<span class="muted">Not built yet today</span>`}
    ${b.last ? `<div class="small ${b.last.status === "warn" ? "" : "muted"}" style="${b.last.status === "warn" ? "color:var(--immediate)" : ""}">${esc(b.last.summary)}</div>` : ""}</div>`).join("")}</div>`;
  $("#lgsum").innerHTML = h;
  const fp = S.pulls.filter(p => p.failing).length;
  $("#lgnpull").hidden = !fp; $("#lgnpull").textContent = fp ? `${fp} failing` : "";
  $("#lgnerr").hidden = !S.errors.length; $("#lgnerr").textContent = S.errors.length || "";
  h = `<div class="tbl"><table><thead><tr><th>Pull</th><th>Last worked</th><th>Last failed</th><th class="num">Runs</th><th class="num">Failed</th><th class="num">Avg time</th><th class="num">Data</th></tr></thead><tbody>
    ${S.pulls.map(p => `<tr class="click${p.failing ? " failing" : ""}" data-pull="${esc(p.name)}"><td><b>${esc(p.label)}</b>${p.news ? ` <span class="small muted">news</span>` : ""}${p.failing && p.error ? `<div class="err" style="color:var(--flash)">${esc(p.error)}</div>` : ""}</td>
      <td>${p.last_ok ? ago(p.last_ok) : "never"}</td><td>${p.last_fail ? ago(p.last_fail) : "–"}</td><td class="num">${n(p.runs)}</td><td class="num">${p.fails ? `<b style="color:var(--flash)">${p.fails}</b>` : "0"}</td>
      <td class="num">${secsTxt(p.avg_secs)}</td><td class="num">${p.mb ? p.mb + " MB" : ""}</td></tr>`).join("")}</tbody></table></div>`;
  $("#lgpulls").innerHTML = h;
  h = (S.errors.length ? `<div class="lgerr">${S.errors.map(e => `<button type="button" data-err="${esc(e.key)}" data-label="${esc(e.example)}"><span class="c">${e.count}×</span><span><span class="small muted">${esc(S.kinds[e.kind] || e.kind)} · ${esc(e.name)}</span><br>${esc(e.example)}</span><span class="small muted">${ago(e.last)}</span></button>`).join("")}</div>`
      : `<p class="help">Nothing failed in this window.${S.console_fails ? ` ${S.console_fails} console lines read like errors; tick Console lines to see them.` : ""}</p>`);
  $("#lgerrs").innerHTML = h;
}
async function loadLogRows(more) {
  const p = new URLSearchParams({ hours: LG.hours, limit: 150 });
  if (LG.kind) p.set("kind", LG.kind);
  if (LG.status) p.set("status", LG.status);
  if (LG.name) p.set("name", LG.name);
  if (LG.q) p.set("q", LG.q);
  if (LG.err) p.set("err", LG.err);
  if ($("#lgcon").checked) p.set("console", "1");
  if (more && LG.rows.length) p.set("before", LG.rows[LG.rows.length - 1].ts);
  const r = await api(`/api/log?${p}`);
  LG.rows = more ? LG.rows.concat(r.events) : r.events; LG.more = r.more;
  renderLogRows();
}
function renderLogRows() {
  const f = [LG.kind && (LG.sum.kinds[LG.kind] || LG.kind), LG.name && `name ${LG.name}`, LG.status && LG_ST.find(x => x[0] === LG.status)[1].toLowerCase(), LG.q && `"${LG.q}"`, LG.err && `error: ${LG.errLabel}`].filter(Boolean);
  $("#lgfilt").innerHTML = `${n(LG.rows.length)}${LG.more ? "+" : ""} shown${f.length ? " · " + f.map(esc).join(" · ") + ` · <a href="#" id="lgclear">clear filters</a>` : ""}`;
  let day = "", h = "";
  for (const e of LG.rows) {
    const d = dayOf(e.ts); if (d !== day) { day = d; h += `<div class="lgday">${esc(d)}</div>`; }
    const meta = Object.entries(e.meta || {}).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join("\n");
    const extra = [e.secs != null ? secsTxt(e.secs) : "", mb(e.bytes), e.n > 1 ? `×${e.n}` : ""].filter(Boolean).join(" · ");
    const body = [e.detail, meta].filter(Boolean).join("\n\n");
    h += `<details class="ev ${e.status}"><summary><span class="t">${hhmm(e.ts)}</span><span class="stb ${e.status}">${{ ok: "OK", fail: "FAIL", warn: "WARN", skip: "SKIP", info: "INFO" }[e.status] || esc(e.status)}</span>
      <span class="k">${esc(e.kind)} · ${esc(e.name)}</span><span class="s">${esc(e.summary)}${e.kind === "test" && e.meta && e.meta.test ? ` <a href="#tests" data-testopen="${esc(e.meta.test)}">Test results</a>` : ""}</span><span class="x">${esc(extra)}</span></summary>
      ${body ? `<pre>${esc(body)}</pre>` : `<pre class="muted">No more detail.</pre>`}</details>`;
  }
  $("#lglist").innerHTML = (h || `<p class="empty">Nothing matches these filters in this window.</p>`)
    + (LG.more ? `<button class="more" id="lgmore" style="width:100%;margin-top:10px">Show older</button>` : "");
}
$("#lgwin").addEventListener("click", e => { const b = e.target.closest("[data-h]"); if (b) { LG.hours = +b.dataset.h; loadLog(); } });
$("#lgst").addEventListener("click", e => { const b = e.target.closest("[data-st]"); if (!b) return; LG.status = b.dataset.st; $$("#lgst button").forEach(x => x.classList.toggle("on", x === b)); loadLogRows(false); });
$("#lgkind").addEventListener("change", () => { LG.kind = $("#lgkind").value; LG.name = ""; loadLog(); });
$("#lgname").addEventListener("change", () => { LG.name = $("#lgname").value; loadLogRows(false); });
$("#lgcon").addEventListener("change", () => loadLogRows(false));
let lgT; $("#lgq").addEventListener("input", () => { clearTimeout(lgT); lgT = setTimeout(() => { LG.q = $("#lgq").value.trim(); loadLogRows(false); }, 300); });
$("#lgreload").onclick = () => loadLog();
/* ----- Tabs: the log's rows one tap away, not under the summary ----- */
const LGT = { tab: (() => { try { return localStorage.getItem("piquet.lgtab") || "glance"; } catch (_) { return "glance"; } })() };
function lgTab(t) {
  LGT.tab = t; try { localStorage.setItem("piquet.lgtab", t); } catch (_) {}
  $$("#lgtabs [data-lgtab]").forEach(b => b.classList.toggle("cur", b.dataset.lgtab === t));
  $$("#v-log [data-lgpane]").forEach(p => { p.hidden = p.dataset.lgpane !== t; });
}
lgTab(LGT.tab);
$("#lgtabs").addEventListener("click", e => { const b = e.target.closest("[data-lgtab]"); if (b) lgTab(b.dataset.lgtab); });
$("#v-log").addEventListener("click", e => {
  if (!e.target.closest("#lgpulls, #lgerrs")) return;
  const pr = e.target.closest("[data-pull]"), er = e.target.closest("[data-err]");
  if (pr) { LG.kind = "pull"; LG.name = pr.dataset.pull; LG.err = ""; }
  else if (er) { LG.err = er.dataset.err; LG.errLabel = er.dataset.label; LG.kind = ""; LG.name = ""; LG.status = ""; }
  else return;
  lgTab("rows");
  loadLog();
});
$("#lglist").addEventListener("click", e => { if (e.target.id === "lgmore") loadLogRows(true); });
$("#lgfilt").addEventListener("click", e => { if (e.target.id === "lgclear") { e.preventDefault(); Object.assign(LG, { kind: "", name: "", status: "", q: "", err: "", errLabel: "" }); $("#lgq").value = ""; loadLog(); } });
$("#lgcopy").onclick = async () => {
  const txt = LG.rows.map(e => `${new Date(e.ts * 1000).toISOString().slice(0, 19).replace("T", " ")} ${e.status.toUpperCase()} ${e.kind}/${e.name}: ${e.summary}${e.n > 1 ? ` (x${e.n})` : ""}`).join("\n");
  try { await navigator.clipboard.writeText(txt); toast(`Copied ${LG.rows.length} rows.`); } catch (_) { toast("Couldn't copy here. Try a desktop browser."); }
};
/* ----- Devices, Connections: each device's visits (the host's too), what it is, and Kick (host only) ----- */
const CN = { d: null, dev: "", open: "", f: (() => { try { return Object.assign({ host: true, on: false, held: false, kind: "", q: "" }, JSON.parse(localStorage.getItem("piquet.cnf") || "{}"), { q: "" }); } catch (_) { return { host: true, on: false, held: false, kind: "", q: "" }; } })() };
const cnKind = (x, C) => x.host ? "host" : (C.devices[x.device] || {}).kind === "kiosk" ? "kiosk" : x.kind || "computer";
// The filters over the connections: with or without the host, on now only, blocked or banned only, a kind, a search.
function cnFiltered(C) {
  const f = CN.f, q = f.q.trim().toLowerCase();
  return C.conns.filter(x => (f.host || !x.host) && (!f.on || x.on) && (!f.held || x.blocked || x.banned) && (!f.kind || cnKind(x, C) === f.kind)
    && (!q || [x.name, x.words, x.ip, x.mac, x.rdns].some(v => String(v || "").toLowerCase().includes(q))));
}
const devIcon = (kind, color) => `<span class="cdot" style="background:${esc(color || "#888")}">${ICON[kind === "host" ? "host" : kind === "tablet" ? "tablet" : kind === "phone" ? "phone" : "computer"]}</span>`;
const connDur = s => s < 60 ? `${Math.round(s)}s` : s < 3600 ? `${Math.round(s / 60)}m` : `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`;
// Block (until Unblock), Remove (forget it) and Ban (for good, by device, address and hardware address) on a device's row.
const cnHold = (x, kiosk) => x.banned ? `<button type="button" class="small ghost" data-cunban="${esc(x.device)}">Lift ban</button>`
  : (x.blocked ? `<button type="button" class="small ghost" data-cunblock="${esc(x.device)}">Unblock</button>` : `<button type="button" class="small danger" data-cblock="${esc(x.device)}">Block</button>`)
    + (kiosk ? "" : `<button type="button" class="small danger" data-cremove="${esc(x.device)}">Remove</button><button type="button" class="small danger" data-cban="${esc(x.device)}">Ban</button>`);
async function loadConns() {
  const box = $("#lgconn"); if (!box) return;
  try { CN.d = await api(`/api/connections?hours=${DV.hours}${CN.dev ? `&device=${encodeURIComponent(CN.dev)}` : ""}`); } catch (_) { box.hidden = true; return; }
  box.hidden = false;
  const C = CN.d, rows = cnFiltered(C), F = CN.f, kinds = [...new Set(C.conns.map(x => cnKind(x, C)))];
  const devs = Object.entries(C.devices || {}).sort((a, b) => (b[1].last || 0) - (a[1].last || 0));
  box.innerHTML = `<h2 data-open>Connections <span class="muted">${C.count} other device${C.count === 1 ? "" : "s"} on now</span></h2>
    <div class="toolbar cnf"><select id="cndev" aria-label="Device"><option value="">Every device</option>${devs.map(([k, d]) => `<option value="${esc(k)}"${CN.dev === k ? " selected" : ""}>${esc(d.name)}${d.ip ? ` · ${esc(d.ip)}` : ""}</option>`).join("")}</select>
      <select id="cnkind" aria-label="Kind"><option value="">Every kind</option>${kinds.map(k => `<option value="${k}"${F.kind === k ? " selected" : ""}>${{ host: "This computer", kiosk: "Kiosks", phone: "Phones", tablet: "Tablets", computer: "Computers" }[k] || esc(k)}</option>`).join("")}</select>
      <input type="search" id="cnq" placeholder="Name, address or hardware address" value="${esc(F.q)}">
      <label class="small lc"><input type="checkbox" data-cnf="host"${F.host ? " checked" : ""}> Host</label>
      <label class="small lc"><input type="checkbox" data-cnf="on"${F.on ? " checked" : ""}> On now only</label>
      <label class="small lc"><input type="checkbox" data-cnf="held"${F.held ? " checked" : ""}> Blocked or banned only</label>
      <span class="small muted">${rows.length === C.conns.length ? `${n(rows.length)} connections` : `${n(rows.length)} of ${n(C.conns.length)} connections`}</span></div>`
    + (rows.length ? `<div class="tbl"><table class="conns"><thead><tr><th>Device</th><th>Connected</th><th>Disconnected</th><th>Did</th><th></th></tr></thead><tbody>
    ${rows.map(x => `<tr data-conn="${esc(x.id)}"><td><div class="row" style="gap:8px;flex-wrap:nowrap">${devIcon(x.kind, x.color)}<b>${esc(x.name)}</b>${x.blocked ? ` <span class="badge" style="color:var(--flash)">Blocked</span>` : ""}</div>
        <div class="ids">${[x.words, x.ip, x.mac, x.rdns].filter(Boolean).map(esc).join(" · ")}</div></td>
      <td>${esc(dayOf(x.start))}<br>${hhmm(x.start)}</td>
      <td>${x.on ? `<span class="on">On now</span><br><span class="small muted">${connDur(Date.now() / 1000 - x.start)}</span>` : `${hhmm(x.end || x.last)}<br><span class="small muted">${esc(x.why || "")} · ${connDur((x.end || x.last) - x.start)}</span>`}</td>
      <td><button type="button" class="small ghost" data-ctl="${esc(x.id)}">${x.pages} page${x.pages === 1 ? "" : "s"} · ${x.actions} change${x.actions === 1 ? "" : "s"} · ${x.buttons} press${x.buttons === 1 ? "" : "es"}</button></td>
      <td><div class="acts">${x.host ? "" : `<select class="small" data-clock="${esc(x.device)}" aria-label="Lock to a page"><option value="">Not locked</option>${(C.pages || []).map(p => `<option value="${esc(p.id)}"${p.id === (C.devices[x.device] || {}).lock ? " selected" : ""}>Locked to ${esc(p.name)}</option>`).join("")}</select>`}${x.host ? "" : `<select class="small" data-cprof="${esc(x.device)}" aria-label="Profile">${(C.profiles || []).map(p => `<option value="${esc(p.id)}"${p.id === (C.devices[x.device] || {}).profile ? " selected" : ""}>${esc(p.name)}</option>`).join("")}</select><button type="button" class="small ghost" data-cname="${esc(x.device)}">Name</button>${x.on ? `<button type="button" class="small" data-ckick="${esc(x.device)}">Kick</button>` : ""}${cnHold(x, (C.devices[x.device] || {}).kind === "kiosk")}`}</div></td></tr>`).join("")}
    </tbody></table></div>` : `<p class="help">${C.conns.length ? "None match the filters." : "No connections in this window."}</p>`)
    + ((C.blocked || []).length || (C.bans || []).length ? `<h3>Blocked and banned <span class="muted">${n((C.blocked || []).length + (C.bans || []).length)}</span></h3><div class="list">
      ${(C.bans || []).map(b => `<div class="li row"><span class="lt"><b>${esc(b.name)}</b> <span class="badge" style="color:var(--flash)">Banned</span> <span class="small muted">${[b.words, b.ip, b.mac].filter(Boolean).map(esc).join(" · ")} · ${posted(b.at)}</span></span><span class="spacer"></span><button type="button" class="small ghost" data-cunban="${esc(b.id)}">Lift ban</button></div>`).join("")}
      ${(C.blocked || []).map(b => `<div class="li row"><span class="lt"><b>${esc(b.name)}</b> <span class="badge" style="color:var(--flash)">Blocked</span> <span class="small muted">${[b.words, b.ip, b.mac].filter(Boolean).map(esc).join(" · ")}</span></span><span class="spacer"></span><button type="button" class="small ghost" data-cunblock="${esc(b.device)}">Unblock</button></div>`).join("")}</div>` : "");
  $("#cndev").onchange = e => { CN.dev = e.target.value; CN.open = ""; loadConns(); };
  const keepF = () => { try { localStorage.setItem("piquet.cnf", JSON.stringify({ host: F.host, on: F.on, held: F.held, kind: F.kind })); } catch (_) {} };
  $("#cnkind").onchange = e => { F.kind = e.target.value; keepF(); loadConns(); };
  box.querySelectorAll("[data-cnf]").forEach(c => c.onchange = () => { F[c.dataset.cnf] = c.checked; keepF(); loadConns(); });
  $("#cnq").oninput = e => { F.q = e.target.value; clearTimeout(CN.qt); CN.qt = setTimeout(() => { loadConns().then(() => { const i = $("#cnq"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }); }, 300); };
  box.querySelectorAll("[data-clock]").forEach(s => s.onchange = async () => {
    try { await post("/api/devices/lock", { device: s.dataset.clock, view: s.value }); toast(s.value ? "Locked. That device shows only this page within seconds." : "Unlocked"); } catch (e) { toast(e.message); }
    loadConns(); });
  box.querySelectorAll("[data-cprof]").forEach(s => s.onchange = async () => {
    try { if (await postGrant("/api/devices/profile", { device: s.dataset.cprof, profile: s.value })) toast("Changed. It takes effect on that device within seconds."); } catch (e) { toast(e.message); }
    loadConns(); });
  if (CN.open && rows.some(x => x.id === CN.open)) connTimeline(CN.open, true);
}
// One connection's timeline, to the second: the pages it opened, the changes it sent, the buttons it pressed.
async function connTimeline(id, keep) {
  $$("#lgconn tr.ctl").forEach(r => r.parentNode.removeChild(r));
  if (CN.open === id && !keep) { CN.open = ""; return; }
  CN.open = id;
  const tr = $(`#lgconn tr[data-conn="${CSS.escape(id)}"]`); if (!tr) return;
  const x = CN.d.conns.find(c => c.id === id);
  let ev = [];
  try { ev = (await api(`/api/connections?conn=${encodeURIComponent(id)}`)).events; } catch (e) { toast(e.message); }
  const lab = { page: "Page", action: "Change", button: "Press", on: "On", off: "Off" };
  const all = [{ ts: x.start, kind: "on", what: `Connected from ${x.ip}` }, ...ev, ...(x.on ? [] : [{ ts: x.end || x.last, kind: "off", what: `Disconnected: ${x.why || ""}` }])];
  const row = document.createElement("tr"); row.className = "ctl";
  row.innerHTML = `<td colspan="5"><div class="cntl">${all.map(e => `<div class="ce ${e.kind}"><span class="t">${hhmm(e.ts)}</span><span class="stb">${lab[e.kind]}</span><span class="s">${esc(e.what)}${e.kind === "page" && e.detail && e.detail !== e.what ? ` <span class="small muted">#${esc(e.detail)}</span>` : ""}${e.kind === "button" && e.detail ? ` <span class="small muted">on ${esc(e.detail)}</span>` : ""}</span>${e.kind === "action" && e.detail ? `<details><summary class="small muted">What was sent</summary><pre>${esc(e.detail)}</pre></details>` : ""}</div>`).join("")}</div></td>`;
  tr.after(row);
}
$("#lgconn").addEventListener("click", async e => {
  const t = e.target.closest("[data-ctl]"); if (t) return connTimeline(t.dataset.ctl);
  const b = e.target.closest("[data-cname],[data-ckick],[data-cblock],[data-cunblock],[data-cremove],[data-cban],[data-cunban]"); if (!b) return;
  const dev = b.dataset.cname || b.dataset.ckick || b.dataset.cblock || b.dataset.cunblock || b.dataset.cremove || b.dataset.cban || b.dataset.cunban, D = (CN.d.devices || {})[dev] || {};
  try {
    if (b.dataset.cname) {
      if (!await confirmDo("Name this device", `<label style="display:grid;gap:6px">Name<input type="text" id="cnname" maxlength="40" value="${esc(D.name || "")}"></label>`, "Save")) return;
      await post("/api/connections/name", { device: dev, name: $("#cnname").value });
    } else if (b.dataset.ckick) {
      if (!await confirmDo(`Kick ${D.name || "this device"}?`, "<p>It is signed out now and needs the key to come back.</p>", "Kick")) return;
      await post("/api/connections/kick", { device: dev }); toast("Kicked");
    } else if (b.dataset.cblock) {
      if (!await confirmDo(`Block ${D.name || "this device"}?`, `<p>It is signed out now, and it and its address${D.ip ? ` (${esc(D.ip)})` : ""} are refused until you unblock it.</p>`, "Block")) return;
      await post("/api/connections/kick", { device: dev, block: true }); toast("Blocked");
    } else if (b.dataset.cremove) {
      if (!await confirmDo(`Remove ${D.name || "this device"}?`, "<p>It is signed out now and forgotten: its name, profile, lock and connections go. It can come back as a new device with the key or a request.</p>", "Remove")) return;
      if (CN.dev === dev) CN.dev = "";
      await post("/api/connections/remove", { device: dev }); toast("Removed");
    } else if (b.dataset.cban) {
      if (!await confirmDo(`Ban ${D.name || "this device"}?`, `<p>It is signed out now and refused for good: this device, its address${D.ip ? ` (${esc(D.ip)})` : ""}${D.mac ? ` and its hardware address (${esc(D.mac)})` : ""}. It cannot ask for access either. Lift ban under Blocked and banned lets it back.</p>`, "Ban")) return;
      await post("/api/connections/ban", { device: dev }); toast("Banned");
    } else if (b.dataset.cunban) {
      await post("/api/connections/unban", { id: dev }); toast("Ban lifted");
    } else {
      await post("/api/connections/unblock", { device: dev }); toast("Unblocked");
    }
  } catch (err) { toast(err.message); }
  loadConns();
});
// Live: while the Log page is open and on screen, new rows come in every few seconds (not while a row is open
// to read, older rows are loaded, or a search is being typed).
setInterval(() => { if (view() !== "log" || document.hidden || LG.more && LG.rows.length > 150 || $("#lglist details[open]") || document.activeElement === $("#lgq")) return;
  loadLogRows(false).catch(() => {}); }, 4000);
