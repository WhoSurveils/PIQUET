/* ================= tests (the Tests page) =================
   Run a test: pick the button to try (every button in the program, by page), Start, press it, then End with how it
   went. Test mode: everything, until it is turned off from the bar at the top. While either runs, the browser that
   started it sends what it saw (each click, each field changed, each toast, each request and its answer, each page
   error, the page's own functions that ran) and Piquet keeps its log, console lines and network requests of the
   window, and each request it answered with the Piquet functions that request ran.
   Piquet's checks: the program's own tests (tests/), run on the computer running Piquet, each check's result kept. */
const TS = { cur: null, q: "", buf: [], t: 0, tests: [], buttons: null, pick: null, view: "all", sent: 0, fns: null };
const TS_SRC = [["all", "Everything"], ["page", "What you pressed and saw"], ["code", "Page code"], ["server", "Requests and Piquet code"], ["log", "Piquet's log"], ["network", "Network"], ["console", "Console lines"]];
const tsWhen = ts => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const tsDur = (a, b) => secsTxt(Math.round((b || Date.now() / 1000) - a));
// Only the browser that started a test records what it saw; other screens show the bar.
const tsOwnKey = "piquet.tsown";
const tsMine = () => { try { return !!TS.cur && localStorage.getItem(tsOwnKey) === TS.cur.id; } catch (_) { return !!TS.cur; } };
function tsNote(kind, text, status = "info", detail = "") {
  if (!TS.cur || !tsMine()) return;
  TS.buf.push({ t: Date.now() / 1000, kind, text: String(text).slice(0, 600), status, detail: String(detail || "").slice(0, 4000) });
  TS.sent++; const c = $("#tscount"); if (c) c.textContent = n(TS.sent);
  clearTimeout(TS.t); TS.t = setTimeout(tsFlush, 1200);
}
async function tsFlush() {
  if (!TS.cur || !TS.buf.length) return;
  const rows = TS.buf.splice(0, 400);
  try { await apiRaw("/api/test/client", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: TS.cur.id, rows }) }); }
  catch (_) { TS.buf.unshift(...rows); }
  if (TS.buf.length) { clearTimeout(TS.t); TS.t = setTimeout(tsFlush, 300); }
}
// Called by apiRaw for each request the page makes during a test (the test's own requests left out).
function tsApi(path, method, status, ms, err) {
  if (!TS.cur || /^\/api\/(test|status|here|tests|checks)\b/.test(path)) return;
  tsNote("api", `${method} ${path}`, err ? "fail" : "ok", [status ? `status ${status}` : "", `${ms} ms`, err ? `error: ${err}` : ""].filter(Boolean).join(" · "));
}
const tsLabel = el => (el.getAttribute("aria-label") || el.textContent || el.title || el.value || el.placeholder || "").replace(/\s+/g, " ").trim().slice(0, 120);
const tsWhere = el => [`page ${location.hash || "#"}`, el.id ? `id ${el.id}` : "", el.className && typeof el.className === "string" ? `class ${el.className.slice(0, 80)}` : "",
  ...[...el.attributes].filter(a => a.name.startsWith("data-")).slice(0, 4).map(a => `${a.name}="${a.value.slice(0, 60)}"`)].filter(Boolean).join(" · ");
document.addEventListener("click", e => {
  if (!TS.cur || !e.target.closest || e.target.closest("#testbar")) return;
  const b = e.target.closest("button, a[href], [role=button], input, label, summary, select, [data-ev], [tabindex]");
  // A test of one button keeps presses; test mode keeps every click, on anything.
  if (!b && !TS.cur.mode) return;
  const el = b || e.target;
  tsNote("click", `${b ? "Pressed" : "Clicked"}: ${tsLabel(el).slice(0, 80) || el.tagName.toLowerCase()}`, "info", tsWhere(el));
}, true);
// Each field changed, its words shown unless it holds a key or a password.
const TS_SECRET = /pass|key|token|secret|seal|pin\b|cipher/i;
document.addEventListener("change", e => {
  const t = e.target; if (!TS.cur || !t.matches || !t.matches("input, select, textarea") || t.closest("#testbar")) return;
  const name = (t.labels && t.labels[0] ? t.labels[0].textContent : "") || t.getAttribute("aria-label") || t.placeholder || t.name || t.id || t.tagName.toLowerCase();
  const val = t.type === "password" || TS_SECRET.test(`${t.id} ${t.name} ${name}`) ? "(hidden)" : t.type === "checkbox" || t.type === "radio" ? (t.checked ? "on" : "off")
    : t.type === "file" ? `${(t.files || []).length} file(s)` : String(t.value).slice(0, 200);
  tsNote("input", `Set ${name.replace(/\s+/g, " ").trim().slice(0, 60)}: ${val}`, "info", tsWhere(t));
}, true);
addEventListener("error", e => tsNote("error", `Page error: ${e.message}`, "fail", [`${e.filename || ""}:${e.lineno || ""}:${e.colno || ""}`, e.error && e.error.stack].filter(Boolean).join("\n")));
addEventListener("unhandledrejection", e => tsNote("error", `Page error: ${(e.reason && e.reason.message) || e.reason}`, "fail", (e.reason && e.reason.stack) || ""));
addEventListener("hashchange", () => tsNote("page", `Page: ${location.hash || "#"}`));

/* The page's own code during a test: each function its scripts declare (the list comes from Piquet), followed while
   the test runs. Calls are counted and sent once a second: which ran, in order, nested under the one that called
   them, and any that threw. */
const TSC = { on: false, orig: new Map(), order: [], cnt: {}, depth: 0, more: 0, t: 0 };
const TSC_MAX = 400;
const tscPair = new WeakMap();   // traced <-> untraced, so a listener added with one is removed with the other
(() => { const rm = EventTarget.prototype.removeEventListener;
  EventTarget.prototype.removeEventListener = function (type, fn, opt) { rm.call(this, type, fn, opt); const o = fn && tscPair.get(fn); if (o) rm.call(this, type, o, opt); }; })();
function tscCall(k) {
  TSC.cnt[k] = (TSC.cnt[k] || 0) + 1;
  if (TSC.order.length < TSC_MAX) TSC.order.push("  ".repeat(Math.min(TSC.depth, 12)) + k); else TSC.more++;
  if (!TSC.t) TSC.t = setTimeout(tscFlush, 1000);
}
function tscFlush() {
  TSC.t = 0;
  const names = Object.keys(TSC.cnt); if (!names.length) return;
  const calls = names.reduce((a, k) => a + TSC.cnt[k], 0);
  tsNote("code", `Ran ${names.length} function${names.length === 1 ? "" : "s"}, ${n(calls)} call${calls === 1 ? "" : "s"}: ${names.slice(0, 12).map(k => TSC.cnt[k] > 1 ? `${k} x${TSC.cnt[k]}` : k).join(", ")}${names.length > 12 ? ", …" : ""}`,
    "info", names.map(k => `${k} (${TS.fns[k] || "?"}) x${TSC.cnt[k]}`).join("\n") + `\n\nIn the order called:\n${TSC.order.join("\n")}${TSC.more ? `\n…and ${n(TSC.more)} more calls` : ""}`);
  TSC.order = []; TSC.cnt = {}; TSC.more = 0;
}
async function tscOn() {
  if (TSC.on || !tsMine()) return;
  if (!TS.fns) { try { TS.fns = (await api("/api/tests?fns=1")).fns || {}; } catch (_) { return; } }
  if (TSC.on || !TS.cur) return;
  TSC.on = true;
  for (const k of Object.keys(TS.fns)) {
    if (/^tsc?[A-Z]/.test(k) || k === "toast" || k === "apiRaw") continue;   // the recorder itself, and what it hooks
    const f = window[k]; if (typeof f !== "function" || tscPair.has(f)) continue;
    const p = new Proxy(f, {
      apply(t, self, args) { tscCall(k); TSC.depth++; try { return Reflect.apply(t, self, args); } catch (e) { tsNote("code", `Error in ${k}: ${e && e.message}`, "fail", (e && e.stack) || ""); throw e; } finally { TSC.depth--; } },
      construct(t, args, nt) { tscCall(k); return Reflect.construct(t, args, nt === p ? t : nt); },
    });
    try { window[k] = p; } catch (_) { continue; }
    if (window[k] !== p) continue;
    TSC.orig.set(k, f); tscPair.set(p, f); tscPair.set(f, p);
  }
}
function tscOff() {
  if (!TSC.on) return;
  tscFlush();
  for (const [k, f] of TSC.orig) { try { window[k] = f; } catch (_) {} }
  TSC.orig.clear(); TSC.on = false; TSC.depth = 0;
}

/* The bar at the top of every page while a test or test mode runs. */
function tsBar() {
  const bar = $("#testbar"), c = TS.cur, was = !bar.hidden;
  bar.hidden = !c;
  document.body.classList.toggle("tsmode", !!c);
  if (c && tsMine()) tscOn(); else tscOff();
  if (was !== !!c && typeof fixWin === "function") fixWin();
  if (!c) return;
  const mine = tsMine();
  bar.innerHTML = c.mode
    ? `<span class="tsdot"></span><span class="tst"><b>Test mode on</b> <span class="mono" id="tsclock">${tsDur(c.start)}</span>${mine ? ` · <span id="tscount">${n(TS.sent)}</span> kept` : ` · <span class="muted">another screen</span>`}</span>
       <button type="button" class="small" data-tsend="" aria-label="Turn test mode off">Turn off</button>`
    : `<span class="tsdot"></span><span class="tst"><b>Testing:</b> ${esc(c.label)}${c.page ? ` <span class="muted">${esc(c.page)}</span>` : ""} <span class="mono" id="tsclock">${tsDur(c.start)}</span></span>
       <button type="button" class="small" data-tsend="worked">Worked</button><button type="button" class="small" data-tsend="failed">Didn't work</button><button type="button" class="small ghost" data-tsend="">End</button>`;
}
setInterval(() => { const k = $("#tsclock"); if (k && TS.cur) k.textContent = tsDur(TS.cur.start); }, 1000);
$("#testbar").addEventListener("click", async e => {
  const b = e.target.closest("[data-tsend]"); if (!b || !TS.cur) return;
  const note = b.dataset.tsend === "failed" ? (prompt("What went wrong? (optional)") || "") : "";
  tscOff(); await tsFlush();
  const id = TS.cur.id;
  try { const t = await post("/api/test/end", { id, outcome: b.dataset.tsend, note }); toast(t.mode ? "Test mode off" : "Test ended"); tsOpen(t.id); }
  catch (err) { toast(err.message); }
  TS.cur = null; TS.buf = []; tsBar();
  try { localStorage.removeItem(tsOwnKey); } catch (_) {}
  if (view() === "tests") loadTests();
});
async function tsBegin(body, hash) {
  TS.cur = await post("/api/test/start", body);
  TS.buf = []; TS.sent = 0;
  try { localStorage.setItem(tsOwnKey, TS.cur.id); } catch (_) {}
  tsBar();
  tsNote("note", `Started on ${location.hash || "#"} · ${navigator.userAgent}`);
  if (hash && hash !== location.hash) location.hash = hash;
}

/* The Tests page. */
const TSP = { checks: null, poll: 0 };
const tsHow = t => t.outcome === "worked" ? `<span style="color:var(--ok)">Worked</span>` : t.outcome === "failed" ? `<span style="color:var(--flash)">Didn't work</span>` : `<span class="muted">Not said</span>`;
async function loadTests() {
  let d, k;
  try { [d, k] = await Promise.all([api("/api/tests"), api("/api/checks").catch(() => null)]); } catch (e) { $("#tslist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  TS.tests = d.tests; TS.cur = d.cur; tsBar(); TSP.checks = k; clTraceLine();
  const last = k && k.runs[0], bad = last ? last.counts.fail + last.counts.error : 0;
  const tile = (v, label, cls = "") => `<div class="kpi ${cls}"><b>${v}</b><span>${label}</span></div>`;
  $("#tskpi").innerHTML = tile(n(d.tests.length), "tests kept") + tile(n(d.tests.filter(t => t.outcome === "worked").length), "worked", "good")
    + tile(n(d.tests.filter(t => t.outcome === "failed").length), "didn't work", d.tests.some(t => t.outcome === "failed") ? "bad" : "")
    + (last ? tile(`${n(last.counts.ok)}<small style="font-size:15px;color:var(--muted)"> / ${n(last.total)}</small>`, "checks passed, last run", bad ? "bad" : "good") : "");
  $("#tsmode").textContent = d.cur && d.cur.mode ? "Turn test mode off" : "Turn test mode on";
  $("#tsmode").classList.toggle("on", !!(d.cur && d.cur.mode));
  $("#tsmode").disabled = !!(d.cur && !d.cur.mode);
  $("#tsrun").disabled = !!d.cur;
  $("#tslist").innerHTML = d.tests.length || d.cur ? `<div class="tbl"><table><thead><tr><th>Test</th><th>When</th><th>Took</th><th>How it went</th><th>By</th><th class="num">Entries</th><th class="num">Failed</th></tr></thead><tbody>
      ${d.cur ? `<tr class="click" data-tsopen="${esc(d.cur.id)}"><td><span class="tsdot" style="display:inline-block"></span> <button type="button" class="linkbtn" data-tsopen="${esc(d.cur.id)}"><b>${esc(d.cur.label)}</b></button>${d.cur.page ? ` <span class="small muted">${esc(d.cur.page)}</span>` : ""}</td><td>${tsWhen(d.cur.start)}</td><td>running</td><td></td><td>${esc(d.cur.by || "")}</td><td class="num"></td><td class="num"></td></tr>` : ""}
      ${d.tests.map(t => `<tr class="click" data-tsopen="${esc(t.id)}"><td><button type="button" class="linkbtn" data-tsopen="${esc(t.id)}"><b>${esc(t.label)}</b></button>${t.page ? ` <span class="small muted">${esc(t.page)}</span>` : ""}</td><td>${tsWhen(t.start)}</td><td>${tsDur(t.start, t.end)}</td>
        <td>${tsHow(t)}</td><td class="small">${esc(t.by || "")}</td><td class="num">${n(t.n || 0)}</td><td class="num">${t.fails ? `<b style="color:var(--flash)">${n(t.fails)}</b>` : "0"}</td></tr>`).join("")}</tbody></table></div>`
    : `<p class="empty">No tests yet.</p>`;
  ckDraw();
  ppLoad();
  qtLoad();
  fsLoad();
  srLoad();
  acLoad();
  tmDraw();
}
$("#tsmode").onclick = async () => {
  if (TS.cur && TS.cur.mode) { const b = $("#testbar [data-tsend]"); if (b) b.click(); return; }
  try { await tsBegin({ mode: true }); toast("Test mode on"); loadTests(); } catch (e) { toast(e.message); }
};
$("#tsrun").onclick = () => tsPicker();
$("#tslist").addEventListener("click", e => { const r = e.target.closest("[data-tsopen]"); if (r) tsOpen(r.dataset.tsopen); });
// A test in the log opens its results.
document.addEventListener("click", e => { const a = e.target.closest("[data-testopen]"); if (!a) return; e.preventDefault(); e.stopPropagation(); tsOpen(a.dataset.testopen); }, true);

// Pick what to test: every button in the program, by page, with a search; or anything else, named by hand.
async function tsPicker() {
  if (!TS.buttons) { try { TS.buttons = (await api("/api/tests?buttons=1")).buttons; } catch (e) { toast(e.message); return; } }
  TS.pick = null; TS.q = "";
  $("#testdlg").showModal(); tsPickDraw();
  setTimeout(() => $("#tsq") && $("#tsq").focus(), 50);
}
function tsPickDraw() {
  const q = TS.q.toLowerCase(), rows = TS.buttons.filter(b => !q || (b.label + " " + b.page).toLowerCase().includes(q));
  let page = "", h = "";
  for (const b of rows.slice(0, 400)) {
    if (b.page !== page) { page = b.page; h += `<div class="tspg">${esc(page)}</div>`; }
    const k = TS.buttons.indexOf(b);
    h += `<button type="button" class="tsb${TS.pick === k ? " on" : ""}" data-tspick="${k}">${esc(b.label)}</button>`;
  }
  $("#tsb").innerHTML = `<input type="search" id="tsq" placeholder="Search ${n(TS.buttons.length)} buttons" value="${esc(TS.q)}" aria-label="Search buttons">
    <div class="tslist">${h || `<p class="small muted">No button matches. Name it below.</p>`}</div>
    <label class="small lw">Or name what you are testing<input id="tsname" value="${TS.pick == null ? esc(TS.q) : ""}"></label>
    <label class="small lw">Note<input id="tsnote"></label>`;
  $("#tsgo").disabled = false;
}
$("#testdlg").addEventListener("input", e => { if (e.target.id === "tsq") { TS.q = e.target.value; const at = e.target.selectionStart; tsPickDraw(); const q = $("#tsq"); q.focus(); q.setSelectionRange(at, at); } });
$("#testdlg").addEventListener("click", e => { const b = e.target.closest("[data-tspick]"); if (!b) return; TS.pick = +b.dataset.tspick; $$("#testdlg .tsb").forEach(x => x.classList.toggle("on", x === b)); $("#tsname").value = ""; });
$("#tsgo").onclick = async () => {
  const b = TS.pick != null ? TS.buttons[TS.pick] : null, name = $("#tsname").value.trim();
  const label = b ? b.label : name, page = b ? b.page : "";
  if (!label) { toast("Pick a button or name what you are testing"); return; }
  try {
    const note = $("#tsnote").value;
    $("#testdlg").close();
    await tsBegin({ label, page, note }, b && b.hash);
    toast(`Testing ${label}: press it now, then End`);
    if (view() === "tests") loadTests();
  } catch (e) { toast(e.message); }
};
$("#tsclose").onclick = () => $("#testdlg").close();

// One test's results, apart from the rest of the log: filter by where each entry came from, copy them all.
async function tsOpen(id) {
  let t; try { t = await api(`/api/test?id=${encodeURIComponent(id)}`); } catch (e) { toast(e.message); return; }
  TS.view = "all"; let q = "";
  const draw = () => {
    const ql = q.toLowerCase();
    const rows = t.rows.filter(r => (TS.view === "all" || r.src === TS.view || (TS.view === "fail" && r.status === "fail")) && (!ql || `${r.text} ${r.detail}`.toLowerCase().includes(ql)));
    const fails = t.rows.filter(r => r.status === "fail").length;
    showDrawer(`<h2>${t.mode ? "Test mode" : `Test: ${esc(t.label)}`}</h2>
      <p class="small muted">${esc([t.page, tsWhen(t.start), t.end ? `took ${tsDur(t.start, t.end)}` : "running", t.by].filter(Boolean).join(" · "))}</p>
      ${t.running ? "" : `<div class="seg" id="tsmark">${[["worked", "Worked"], ["failed", "Didn't work"], ["", "Not said"]].map(([k, l]) => `<button type="button" data-tsmark="${k}" class="${(t.outcome || "") === k ? "on" : ""}">${l}</button>`).join("")}</div>`}
      ${t.note ? `<p class="small">${esc(t.note)}</p>` : ""}
      <div class="seg" id="tsseg">${[...TS_SRC, ["fail", "Failed"]].map(([k, l]) => { const c = k === "all" ? t.rows.length : k === "fail" ? fails : t.rows.filter(r => r.src === k).length;
        return k !== "all" && !c ? "" : `<button type="button" data-tsv="${k}" class="${TS.view === k ? "on" : ""}">${l} <span class="muted">${n(c)}</span></button>`; }).join("")}</div>
      <div class="row" style="margin:8px 0"><input type="search" id="tsrq" placeholder="Search entries" aria-label="Search entries" value="${esc(q)}"><button type="button" id="tscopy">Copy ${TS.view === "all" && !q ? "all" : "these"} (${n(rows.length)})</button>${t.running ? "" : `<button type="button" id="tsdel" class="ghost">Delete test</button>`}</div>
      <div class="tsrows">${rows.slice(0, 3000).map(r => `<details class="ev ${r.status}"><summary><span class="t">${hhmm(r.t)}</span><span class="stb ${r.status}">${{ ok: "OK", fail: "FAIL", warn: "WARN", skip: "SKIP", info: "INFO" }[r.status] || esc(r.status)}</span><span class="k">${esc(r.src)} · ${esc(r.kind)}</span><span class="s">${esc(r.text)}</span></summary>${r.detail ? `<pre>${esc(r.detail)}</pre>` : `<pre class="muted">No more detail.</pre>`}</details>`).join("") || `<p class="empty">Nothing here.</p>`}
      ${rows.length > 3000 ? `<p class="small muted">First 3,000 of ${n(rows.length)} shown. Copy takes them all.</p>` : ""}</div>`);
    $("#tsseg").onclick = e => { const b = e.target.closest("[data-tsv]"); if (b) { TS.view = b.dataset.tsv; draw(); } };
    $("#tsrq").oninput = e => { q = e.target.value; const at = e.target.selectionStart; draw(); const x = $("#tsrq"); x.focus(); x.setSelectionRange(at, at); };
    if ($("#tsmark")) $("#tsmark").onclick = async e => {
      const b = e.target.closest("[data-tsmark]"); if (!b) return;
      const note = b.dataset.tsmark === "failed" ? prompt("What went wrong? (optional)", t.note || "") : null;
      try { Object.assign(t, await post("/api/test/mark", { id: t.id, outcome: b.dataset.tsmark, ...(note != null ? { note } : {}) })); draw(); if (view() === "tests") loadTests(); } catch (err) { toast(err.message); }
    };
    $("#tscopy").onclick = async () => {
      const head = `${t.mode ? "Test mode" : `Test: ${t.label}`}${t.page ? ` (${t.page})` : ""}\nStarted ${new Date(t.start * 1000).toISOString()}${t.end ? `, took ${tsDur(t.start, t.end)}` : ""}${t.outcome ? `, ${t.outcome === "worked" ? "worked" : "didn't work"}` : ""}${t.note ? `\nNote: ${t.note}` : ""}\n`;
      const txt = head + rows.map(r => `${new Date(r.t * 1000).toISOString().slice(0, 23).replace("T", " ")} ${r.status.toUpperCase()} ${r.src}/${r.kind}: ${r.text}${r.detail ? `\n    ${r.detail.replace(/\n/g, "\n    ")}` : ""}`).join("\n");
      try { await navigator.clipboard.writeText(txt); toast(`Copied ${rows.length} entries`); } catch (_) { toast("Couldn't copy here. Try a desktop browser."); }
    };
    if ($("#tsdel")) $("#tsdel").onclick = async () => { if (!confirm("Delete this test and its entries?")) return; await post("/api/test/delete", { id: t.id }); closeDrawer(); if (view() === "tests") loadTests(); };
  };
  draw();
}

/* Piquet's checks: run them, watch them go, open a run to read each check. */
const CK = { view: "bad", q: "" };
const ckName = id => { const p = id.split("."); return { cls: p.length > 1 ? p[p.length - 2] : "", fn: p[p.length - 1].replace(/^test_/, "").replace(/_/g, " ") }; };
function ckDraw() {
  const k = TSP.checks, box = $("#cklist");
  if (!k) { box.innerHTML = ""; return; }
  const r = k.run, can = typeof accCan !== "function" || accCan("system");
  $("#ckrun").disabled = !!r || !can;
  $("#ckrun").hidden = !can;
  const bad = c => c.fail + c.error;
  box.innerHTML = (r ? `<div class="ckrun"><span class="tsdot"></span><b>Running</b> <span class="mono">${n(r.done)} / ${r.total ? n(r.total) : "…"}</span>
      ${bad(r.counts) ? `<b style="color:var(--flash)">${n(bad(r.counts))} failed</b>` : ""}<span class="muted">${tsDur(r.start)}</span>
      <div class="ckbar"><i style="width:${r.total ? Math.round(100 * r.done / r.total) : 0}%"></i></div>${can ? `<button type="button" class="small ghost" id="ckstop">Stop</button>` : ""}</div>` : "")
    + (k.runs.length ? `<div class="tbl"><table><thead><tr><th>When</th><th>Version</th><th>Took</th><th class="num">Passed</th><th class="num">Failed</th><th class="num">Skipped</th><th>How it went</th></tr></thead><tbody>
      ${k.runs.map(x => `<tr class="click" data-ckopen="${esc(x.id)}"><td><button type="button" class="linkbtn" data-ckopen="${esc(x.id)}" aria-label="Open the checks run of ${esc(tsWhen(x.start))}">${tsWhen(x.start)}</button></td><td class="mono small">${esc(x.commit || "")}</td><td>${tsDur(x.start, x.end)}</td>
        <td class="num">${n(x.counts.ok)}</td><td class="num">${bad(x.counts) ? `<b style="color:var(--flash)">${n(bad(x.counts))}</b>` : "0"}</td><td class="num">${n(x.counts.skip)}</td>
        <td>${x.how === "stopped" ? `<span class="muted">Stopped at ${n(x.ran)} of ${n(x.total)}</span>` : x.how === "broke" ? `<span style="color:var(--flash)">Could not finish</span>` : bad(x.counts) ? `<span style="color:var(--flash)">Failed</span>` : `<span style="color:var(--ok)">All passed</span>`}</td></tr>`).join("")}</tbody></table></div>`
      : r ? "" : `<p class="empty">No checks run yet.</p>`);
  clearTimeout(TSP.poll);
  if (r) TSP.poll = setTimeout(async () => { if (view() !== "tests") return; try { TSP.checks = await api("/api/checks"); } catch (_) {} ckDraw(); if (!TSP.checks || !TSP.checks.run) loadTests(); }, 2000);
}
/* The encyclopedia before printing: each owner's newest editions with what a careful reader would catch. */
const PP = { d: null, poll: 0 };
// The 22 Nov audit's quarantine: each kind withheld until a rebuilt edition is checked, then lifted here.
const QT_NAME = { tolls: "Dead and hurt read from reports", attacks: "Attacks placed from reports" };
async function qtLoad() {
  let d;
  try { d = await api("/api/quarantine"); } catch (e) { $("#qtlist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const can = typeof accCan !== "function" || accCan("system");
  $("#qtlist").innerHTML = `<div class="list">${d.kinds.map(k => `<div class="li"><div class="lt"><b>${esc(QT_NAME[k.kind] || k.kind)}</b> · ${k.withheld ? "withheld" : "shown"}</div>
    <div class="lm">${esc(k.why)}</div><div class="row"><button type="button" data-qt="${esc(k.kind)}" data-qtl="${k.withheld ? 1 : 0}"${can ? "" : " disabled"}>${k.withheld ? "Lift" : "Withhold again"}</button></div></div>`).join("")}</div>
    <p class="small muted">Lift a kind after rebuilding every edition and checking its pages.</p>`;
}
$("#qtlist").addEventListener("click", async e => {
  const b = e.target.closest("[data-qt]"); if (!b) return;
  const lift = b.dataset.qtl === "1";
  if (lift && !await confirmDo("Lift the quarantine?", `<p>${esc(QT_NAME[b.dataset.qt] || b.dataset.qt)} will show again on every page.</p>`, "Lift")) return;
  try { await post("/api/quarantine", { kind: b.dataset.qt, lift }); toast(lift ? "Lifted" : "Withheld again"); qtLoad(); } catch (err) { toast(err.message); }
});
// PROSE claims: each source-table figure with its status; Verified needs evidence and a note.
const CL = { d: null };
async function clLoad() {
  const pg = $("#clpage").value, q = $("#clq").value, st = $("#clstate").value;
  try { CL.d = await api(`/api/claims?page=${encodeURIComponent(pg)}&q=${encodeURIComponent(q)}&state=${encodeURIComponent(st)}`); }
  catch (e) { $("#cllist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const d = CL.d, can = typeof accCan !== "function" || accCan("system");
  const sel = $("#clstate"); if (sel.options.length < 2) sel.innerHTML += d.states.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join("");
  const opts = cur => d.states.map(x => `<option value="${x.id}"${x.id === cur ? " selected" : ""}>${esc(x.name)}</option>`).join("");
  $("#cllist").innerHTML = `<p class="small muted">${n(d.total)} figures${pg ? ` on p. ${esc(pg)}` : " in the book"}: ${d.states.filter(x => x.n).map(x => `${esc(x.name)} ${n(x.n)}`).join(" · ")}</p>
    <div class="list">${d.rows.map(r => `<div class="li" data-cl="${r.id}" data-clp="${r.page}"><div class="lt"><b>p. ${r.page}</b> · ${esc(r.figure)}: ${esc(r.value)}</div>
      <div class="lm">${esc(r.source)}${r.url ? ` · <a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">source</a>` : ""} · <span class="small muted">${r.id}</span>${r.by ? ` · ${esc(r.by)}, ${esc(r.day || "")}` : ""}</div>
      <div class="row"><select data-cls>${opts(r.state)}</select><input data-cle type="url" placeholder="Evidence link (archived copy or data file)" value="${esc(r.evidence || "")}"><input data-cln placeholder="How it was checked or recomputed" value="${esc(r.note || "")}"><button type="button" data-clsave${can ? "" : " disabled"}>Save</button></div></div>`).join("")}</div>
    ${d.rows.length < d.total ? `<p class="small muted">The first ${d.rows.length} shown: pick a page or search.</p>` : ""}`;
}
$("#clgo").onclick = clLoad;
// read each linked source once, keep a dated copy, and check every printed value against it (no AI). The size is
// shown before it starts; a source kept in the last 30 days is not read again.
async function clTraceLine() {
  try {
    const t = await api("/api/claims/trace"), l = t.last;
    $("#cltstate").textContent = t.running ? `Tracing: ${l && l.step || "…"}` : l && l.state === "done" ? `Traced ${tsWhen(l.end)}: ${Object.entries(l.counts || {}).map(([k, v]) => `${v} ${k}`).join(", ")}`
      : l && l.state === "failed" ? `Trace failed: ${l.error || ""}` : "";
    $("#cltrace").disabled = !!t.running || !(typeof accCan !== "function" || accCan("pull"));
    if (t.running) setTimeout(() => { if (view() === "tests") clTraceLine(); }, 3000);
    return t;
  } catch (_) { return null; }
}
$("#cltrace").onclick = async () => {
  const t = await clTraceLine(); if (!t) return;
  const e = t.estimate || {};
  if (!await confirmDo("Trace claims to their sources?", `<p>${n(e.sources || 0)} linked sources; ${n(e.cached || 0)} already kept from the last 30 days. About <b>${e.mb || 0} MB</b> to read.</p><p>Each figure is checked against its kept copy without AI; a match still needs a person to mark it Verified.</p>`, "Trace")) return;
  try { await post("/api/claims/trace", {}); toast("Tracing"); clTraceLine(); } catch (err) { toast(err.message); }
};
$("#cllist").addEventListener("click", async e => {
  const b = e.target.closest("[data-clsave]"); if (!b) return;
  const li = b.closest("[data-cl]");
  try {
    await post("/api/claims", { id: li.dataset.cl, page: +li.dataset.clp, state: li.querySelector("[data-cls]").value,
      evidence: li.querySelector("[data-cle]").value, note: li.querySelector("[data-cln]").value });
    toast("Saved"); clLoad();
  } catch (err) { toast(err.message); }
});
async function ppLoad() {
  try { PP.d = await api("/api/encyclopedia/preprint"); } catch (e) { $("#pplist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  ppDraw();
}
function ppDraw() {
  const d = PP.d, box = $("#pplist"), rb = d.rebuild || {}, can = typeof accCan !== "function" || accCan("pull");
  $("#pprebuild").disabled = !!rb.run || !can;
  $("#pprebuild").hidden = !can;
  $("#ppstate").textContent = rb.run ? "Rebuilding every edition…" : rb.msg ? `Last rebuild ${tsWhen(rb.at)}: ${rb.msg}` : "";
  const fl = d.editions.filter(x => x.flags.length);
  box.innerHTML = `<p class="small">${n(d.editions.length)} editions checked, ${fl.length ? `<b style="color:var(--flash)">${n(fl.length)} flagged</b>` : "none flagged"}.</p>`
    + (fl.length ? `<div class="tbl"><table><thead><tr><th>Edition</th><th>Flag</th><th>Page</th><th>What</th></tr></thead><tbody>
      ${fl.map(x => x.flags.map((f, i) => `<tr>${i ? "<td></td>" : `<td><b>${esc(x.name)}</b> <span class="small muted">${esc(x.label)}</span></td>`}<td>${esc(f.label)}</td><td class="small mono">${esc(f.page)}</td><td class="small">${esc(f.text)}</td></tr>`).join("")).join("")}</tbody></table></div>` : "");
  clearTimeout(PP.poll);
  if (rb.run) PP.poll = setTimeout(() => { if (view() === "tests") ppLoad(); }, 4000);
}
$("#ppcheck").onclick = () => ppLoad();
/* Files copied by hand: when each was last checked, and which are due a look. */
async function hfLoad() {
  let d; try { d = await api("/api/handfiles"); } catch (e) { $("#hflist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const due = d.files.filter(f => f.due);
  $("#hflist").innerHTML = `<p class="small">${n(d.files.length)} files, ${due.length ? `<b style="color:var(--warn)">${n(due.length)} due a look</b>` : "none due"}.</p>
    <div class="tbl"><table><thead><tr><th>File</th><th>Holds</th><th>Read by</th><th>Checked</th><th>Every</th><th>Note</th></tr></thead><tbody>
    ${d.files.map(f => `<tr><td class="mono small">${esc(f.file)}</td><td class="small">${esc(f.what)}</td><td class="small muted">${esc(f.read_by)}</td>
      <td class="small">${f.error ? `<span class="err">${esc(f.error)}</span>` : f.checked ? `${esc(f.checked)} <span class="${f.due ? "" : "muted"}" ${f.due ? 'style="color:var(--warn)"' : ""}>(${n(f.days)} days)</span>` : `<span style="color:var(--warn)">not dated</span>`}</td>
      <td class="small muted">${n(f.every)} days</td><td class="small">${esc(f.note)}</td></tr>`).join("")}</tbody></table></div>`;
}
$("#hfcheck").onclick = () => hfLoad();
/* Evidence store: which copy each kept file's pages read (shipped, or this Piquet's own build), the person's changes
   kept over it, files rebuilt from their open source, and disagreements with an update to settle. */
const EV = { d: null, pv: null };
async function evLoad() { try { EV.d = await api("/api/evidence"); } catch (e) { $("#evlist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; } evDraw(); }
function evDraw() {
  const d = EV.d, can = typeof accCan !== "function" || accCan("pull");
  const cls = { 1: "Settings", 2: "Built from source", 3: "Imported", 4: "Kept by hand", 5: "Seed" };
  const pv = EV.pv;
  $("#evstate").textContent = `${n(d.snapshots)} source copies kept`;
  $("#evlist").innerHTML = `${d.conflicts.length ? `<p class="small"><b style="color:var(--warn)">${n(d.conflicts.length)} to settle</b></p>
    <div class="tbl"><table><thead><tr><th>File</th><th>Figure</th><th>Shipped now</th><th>Yours</th><th></th></tr></thead><tbody>
    ${d.conflicts.map(c => `<tr><td class="mono small">${esc(c.collection)}</td><td class="small">${esc(c.what)}</td><td class="small mono">${esc(c.shipped.slice(0, 120))}</td>
      <td class="small mono"><b>${esc(c.mine.slice(0, 120) || "removed")}</b></td><td>${can ? `<button type="button" data-evk="${esc(c.id)}" data-keep="mine">Keep mine</button> <button type="button" data-evk="${esc(c.id)}" data-keep="shipped">Take shipped</button>` : ""}</td></tr>`).join("")}</tbody></table></div>` : ""}
    <div class="tbl"><table><thead><tr><th>File</th><th>Kind</th><th>Pages read</th><th class="num">Your changes</th><th>Built</th><th></th></tr></thead><tbody>
    ${d.collections.map(c => `<tr><td class="mono small">${esc(c.file)}</td><td class="small muted">${esc(cls[c.class] || "")}</td>
      <td class="small">${c.reads === "store" ? "<b>This Piquet's build</b>" : "Shipped file"}</td><td class="num">${c.layers ? n(c.layers) : ""}</td>
      <td class="small">${c.view ? `${tsWhen(c.view.built * 1000)} <span class="muted">${n(c.view.facts)} values</span>` : ""}</td>
      <td class="small">${!can ? "" : [c.derive ? `<button type="button" data-evp="${esc(c.file)}">Preview rebuild</button>` : "",
        c.reads === "store" && !c.layers ? `<button type="button" data-evr="${esc(c.file)}">Read shipped file</button>` : "",
        c.layers ? `<button type="button" data-evx="${esc(c.file)}">Drop my changes</button>` : ""].join(" ")}</td></tr>`).join("")}</tbody></table></div>
    ${evFacts(d.facts || [])}
    ${pv ? `<div class="card"><p class="small"><b>${esc(pv.file)}</b>: ${n(pv.added)} added, ${n(pv.changed)} changed, ${n(pv.dropped)} dropped</p>
      ${pv.rows.length ? `<div class="tbl"><table><tbody>${pv.rows.slice(0, 40).map(r => `<tr><td class="small">${esc(r.what)}</td><td class="small mono">${esc(r.path)}</td><td class="small mono muted">${esc(r.value)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${can ? `<div class="row"><button type="button" class="primary" id="evbuild">Build it</button><button type="button" id="evcancel">Cancel</button></div>` : ""}</div>` : ""}`;
}
/* Each recorded figure against the words kept from its source: Verified, Qualified (no number given), Unsupported. */
function evFacts(fs) {
  if (!fs.length) return "";
  const lv = { VERIFIED: "Verified", QUALIFIED: "Qualified", UNSUPPORTED: "Unsupported" };
  const isBad = f => f.level === "UNSUPPORTED" || f.status === "STALE";
  const unsup = fs.filter(f => f.level === "UNSUPPORTED").length, due = fs.filter(f => f.status === "STALE").length;
  const files = [...new Set(fs.map(f => f.collection))].sort();
  if (EV.fbad == null) EV.fbad = unsup + due > 0;
  if (EV.fopen == null) EV.fopen = unsup > 0;
  const rows = fs.filter(f => (!EV.ff || f.collection === EV.ff) && (!EV.fbad || isBad(f)));
  const num = v => v == null ? "—" : typeof v === "number" ? n(v) : Array.isArray(v) ? v.join(", ") : String(v);
  const shown = rows.slice(0, 300);
  return `<details${EV.fopen ? " open" : ""} id="evfacts"><summary class="small"><b>Figures and their words</b>: ${n(fs.length)}${unsup ? `, <b style="color:var(--warn)">${n(unsup)} unsupported</b>` : ""}${due ? `, <span style="color:var(--warn)">${n(due)} due a look or not dated</span>` : ""}</summary>
    <div class="row"><select id="evff"><option value="">Every file</option>${files.map(f => `<option${f === EV.ff ? " selected" : ""}>${esc(f)}</option>`).join("")}</select>
      <label class="small"><input type="checkbox" id="evfbad"${EV.fbad ? " checked" : ""}> Only ones to look at</label><span class="small muted">${n(rows.length)}</span></div>
    <div class="tbl"><table><thead><tr><th>File</th><th>Figure</th><th class="num">Value</th><th>Check</th><th>Words</th><th>Source</th><th>Checked</th></tr></thead><tbody>
    ${shown.map(f => `<tr><td class="mono small">${esc(f.collection)}</td><td class="small">${esc(f.subject)}${f.measure !== "count" ? ` <span class="muted">${esc(f.measure)}</span>` : ""}</td>
      <td class="num small">${esc(num(f.value).slice(0, 80))}</td>
      <td class="small"${f.level === "UNSUPPORTED" ? ' style="color:var(--warn)"' : ""}><b>${esc(lv[f.level] || f.level)}</b> <span class="muted">${esc(f.basis)}</span></td>
      <td class="small">${f.quote ? esc(f.quote.slice(0, 160)) : `<span class="muted">${esc(f.locator || "")}</span>`}</td>
      <td class="small">${f.url ? `<a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.publisher || f.url)}</a>` : esc(f.publisher)}${f.title ? `<div class="muted">${esc(f.title)}</div>` : ""}</td>
      <td class="small"${f.status === "STALE" ? ' style="color:var(--warn)"' : ""}>${esc(f.checked || "not dated")}</td></tr>`).join("")}</tbody></table></div>
    ${rows.length > shown.length ? `<p class="small muted">First ${n(shown.length)} of ${n(rows.length)}; pick a file to see the rest.</p>` : ""}</details>`;
}
$("#evlist").addEventListener("change", e => {
  if (e.target.id === "evff") { EV.ff = e.target.value; EV.fopen = true; evDraw(); }
  if (e.target.id === "evfbad") { EV.fbad = e.target.checked; EV.fopen = true; evDraw(); }
});
$("#evlist").addEventListener("toggle", e => { if (e.target.id === "evfacts") EV.fopen = e.target.open; }, true);
$("#evcheck").onclick = () => { EV.pv = null; evLoad(); api("/api/evidence/cleanproof").then(r => typeof cpDraw === "function" && cpDraw(r)).catch(() => {}); };
/* Clean-instance proof: a copy of Piquet with no shipped fact files, each file reported filled, empty or failing. */
function cpDraw(r) {
  if (!r || !r.files) { $("#cplist").innerHTML = r && r.error ? `<p class="err">${esc(r.error.slice(-400))}</p>` : ""; return; }
  const st = { filled: "Filled", empty: "Empty", failing: "Failing" };
  $("#cpstate").textContent = `${tsWhen(r.at * 1000)} · ${r.ok ? "nothing failed" : "something failed"} · ${n(r.counts.empty)} empty, ${n(r.counts.filled)} filled, ${n(r.counts.failing)} failing`;
  $("#cplist").innerHTML = `<div class="tbl"><table><thead><tr><th>File</th><th>Without it</th><th>Feeds</th><th>Filled again by</th></tr></thead><tbody>
    ${r.files.map(x => `<tr><td class="mono small">${esc(x.file)}</td><td class="small"${x.state === "failing" ? ' style="color:var(--warn)"' : ""}><b>${st[x.state]}</b>${x.error ? ` <span class="err">${esc(x.error)}</span>` : x.n ? ` <span class="muted">${n(x.n)}</span>` : ""}${x.built ? `<div class="muted">${x.built.ok ? "rebuilt from its source" : esc(x.built.why)}</div>` : ""}</td>
      <td class="small">${esc(x.feeds)}</td><td class="small muted">${esc(x.rebuild)}</td></tr>`).join("")}</tbody></table></div>
    <div class="tbl"><table><thead><tr><th>Page</th><th>Answered</th></tr></thead><tbody>${r.pages.map(p_ => `<tr><td class="small">${esc(p_.page)}</td><td class="small"${p_.ok ? "" : ' style="color:var(--warn)"'}>${p_.ok ? `yes <span class="muted">${n(p_.n)}</span>` : esc(p_.error)}</td></tr>`).join("")}</tbody></table></div>
    ${(r.unprobed || []).length ? `<p class="small" style="color:var(--warn)">Not probed: ${r.unprobed.map(esc).join(", ")}</p>` : ""}`;
}
$("#cpgo").onclick = async () => {
  const can = typeof accCan !== "function" || accCan("pull"); if (!can) return;
  $("#cpstate").textContent = "Running a clean copy…";
  try { cpDraw(await post("/api/evidence/cleanproof", {})); } catch (e) { $("#cpstate").textContent = ""; toast(e.message); }
};

$("#evlist").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b) return;
  try {
    if (b.dataset.evp) { $("#evstate").textContent = "Reading…"; EV.pv = { file: b.dataset.evp, ...(await api("/api/evidence/preview?c=" + encodeURIComponent(b.dataset.evp))) }; evLoad(); return; }
    if (b.id === "evcancel") { EV.pv = null; evDraw(); return; }
    if (b.id === "evbuild") { EV.d = await post("/api/evidence/build", { c: EV.pv.file }); EV.pv = null; evDraw(); return; }
    if (b.dataset.evr) { if (!confirm(`Read the shipped ${b.dataset.evr} again?`)) return; EV.d = await post("/api/evidence/rollback", { c: b.dataset.evr }); evDraw(); return; }
    if (b.dataset.evx) { if (!confirm(`Drop your changes to ${b.dataset.evx}? They stay in the store as retired.`)) return; EV.d = await post("/api/evidence/retire", { c: b.dataset.evx }); evDraw(); return; }
    if (b.dataset.evk) { EV.d = await post("/api/evidence/resolve", { id: b.dataset.evk, keep: b.dataset.keep }); evDraw(); return; }
  } catch (err) { $("#evstate").textContent = ""; toast(err.message); }
});
/* Forces sources: fetch each source's document (headless Chrome, else its archived copy), read the figures from the
   saved files, and confirm the ones to copy into forces.json. */
const FS = { d: null, poll: 0 };
async function fsLoad() { try { FS.d = await api("/api/forces"); } catch (e) { $("#fslist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; } fsDraw(); }
function fsDraw() {
  const d = FS.d, can = typeof accCan !== "function" || accCan("pull");
  $("#fsfetch").disabled = d.running || !can; $("#fsread").disabled = d.running || !can;
  $("#fsstate").textContent = d.running ? "Fetching…" : "";
  const route = s => s.error ? `<span class="err">${esc(s.error)}</span>` : s.route === "chrome" ? "Chrome" : s.route === "archive" ? `Archived copy of ${esc(s.archived)}` : "";
  const ch = d.found.filter(f => f.new != null && !f.same);
  $("#fslist").innerHTML = `<div class="tbl"><table><thead><tr><th>Source</th><th>Fetched</th><th>How</th></tr></thead><tbody>
    ${d.sources.map(s => `<tr><td class="small"><b>${esc(s.publisher)}</b> ${esc(s.title)}</td><td class="small">${s.at ? tsWhen(s.at * 1000) : "–"}</td><td class="small">${route(s)}</td></tr>`).join("")}</tbody></table></div>
    ${d.found.length ? `<p class="small">${n(d.found.length)} figures read, ${ch.length ? `<b>${n(ch.length)} changed</b>` : "none changed"}.</p>
    <div class="tbl"><table><thead><tr><th></th><th>Figure</th><th class="num">Held</th><th class="num">Found</th><th>As of</th><th>Page and words</th></tr></thead><tbody>
    ${d.found.map((f, i) => `<tr><td>${f.new != null && !f.same ? `<input type="checkbox" data-fsi="${i}" checked aria-label="Copy in">` : ""}</td><td class="small">${esc(f.country)}: ${esc(f.label)}</td>
      <td class="num">${f.old != null ? n(f.old) : "–"}</td><td class="num">${f.new != null ? `<b>${n(f.new)}</b>` : `<span class="muted">not found</span>`}</td>
      <td>${f.new != null && !f.same ? `<input type="date" data-fsd="${i}" class="small">` : ""}</td><td class="small">${f.page ? `p. ${n(f.page)}: ` : ""}<span class="muted">${esc(f.says)}</span></td></tr>`).join("")}</tbody></table></div>
    ${ch.length && can ? `<div class="row"><button type="button" class="primary" id="fsok">Copy in the checked figures</button></div>` : ""}` : ""}
    ${(d.guard.chrome_refused || []).length ? `<p class="small">Chrome is leaving alone: ${d.guard.chrome_refused.map(x => `<b>${esc(x.host)}</b> until ${tsWhen(x.until * 1000)}`).join(", ")}.</p>` : ""}
    <p class="small muted">Never fetched (flagged by your ISP): ${d.guard.flagged.map(esc).join(", ")}.</p>`;
  fsImpDraw();
  const ok = $("#fsok");
  if (ok) ok.onclick = async () => {
    const picks = [...document.querySelectorAll("[data-fsi]:checked")].map(b => { const f = d.found[+b.dataset.fsi], dt = document.querySelector(`[data-fsd="${b.dataset.fsi}"]`);
      return { country: f.country, key: f.key, source: f.source, as_of: dt && dt.value ? dt.value : "" }; });
    if (!picks.length) return;
    try { const r = await post("/api/forces/confirm", { picks }); FS.d = r; toast(`${n(r.n)} figures copied in`); fsDraw(); } catch (e) { toast(e.message); }
  };
  clearTimeout(FS.poll);
  if (d.running) FS.poll = setTimeout(() => { if (view() === "tests") fsLoad(); }, 4000);
}
$("#fsfetch").onclick = async () => { if (!await ipNotice("fetch") || !await askData("forces_fetch", {}, null, "Fetch")) return; try { FS.d = await post("/api/forces/fetch", {}); toast("Fetching the sources"); fsDraw(); } catch (e) { toast(e.message); } };
/* Import a saved file: a page or PDF saved in the browser; its numbers near strength words are listed, the user sorts
   each one into a measure with its as-of date, names the source, and copies the ticked ones in. */
function fsImpDraw() {
  const d = FS.d, I = d.imported, can = typeof accCan !== "function" || accCan("pull");
  $("#fsimp").disabled = !can;
  let box = $("#fsimpbox");
  if (!box) { box = document.createElement("div"); box.id = "fsimpbox"; $("#fslist").after(box); }
  if (!I) { box.innerHTML = ""; return; }
  const opt = (o, v) => Object.entries(o).map(([k, t]) => `<option value="${esc(k)}"${k === v ? " selected" : ""}>${esc(t)}</option>`).join("");
  box.innerHTML = `<h3>Imported: ${esc(I.name)}</h3><p class="small muted">${esc(I.kind)}, ${n(I.pages)} page${I.pages === 1 ? "" : "s"}, ${n(I.candidates.length)} figures near strength words · ${tsWhen(I.at * 1000)}</p>
    ${I.candidates.length ? `<div class="fsimeta row" style="flex-wrap:wrap;gap:8px">
      <label class="small">Country <input id="fsic" list="fsicl" required><datalist id="fsicl">${d.countries.map(c => `<option value="${esc(c)}">`).join("")}</datalist></label>
      <label class="small">Source <select id="fsis"><option value="">A new source</option>${d.all_sources.map(s => `<option value="${esc(s.id)}">${esc(s.publisher)}: ${esc(s.title.slice(0, 60))}</option>`).join("")}</select></label></div>
    <div class="row" id="fsinew" style="flex-wrap:wrap;gap:8px">
      <label class="small">Publisher <input id="fsip" placeholder="Ministerio de Defensa Nacional"></label>
      <label class="small">Title <input id="fsit"></label>
      <label class="small">Where it was saved from <input id="fsiu" type="url" placeholder="https://"></label>
      <label class="small">Tier <select id="fsitr"><option value="">Pick</option>${opt(d.tiers, "")}</select></label>
      <label class="small">Published <input id="fsipd" type="date"></label>
      <label class="small">Via <input id="fsiv" placeholder="if quoted by another outlet"></label></div>
    <div class="tbl"><table><thead><tr><th></th><th class="num">Figure</th><th>Measure</th><th>As of</th><th>Page</th><th>Words</th></tr></thead><tbody>
    ${I.candidates.map((c, i) => `<tr><td><input type="checkbox" data-fii="${i}" aria-label="Copy in"></td><td class="num"><b>${n(c.value)}</b></td>
      <td><select data-fik="${i}" class="small">${opt(d.measures, c.key)}</select></td><td><input type="date" data-fid="${i}" class="small"></td>
      <td><input data-fipg="${i}" class="small" size="4" placeholder="${I.kind === "pdf" ? n(c.page) : ""}" aria-label="Printed page number"></td>
      <td class="small muted">${esc(c.says)}</td></tr>`).join("")}</tbody></table></div>
    ${can ? `<div class="row"><button type="button" class="primary" id="fsiok">Copy in the ticked figures</button></div>` : ""}` : `<p class="small">No numbers near words for armed forces strength were found in it.</p>`}`;
  const sel = $("#fsis"); if (sel) sel.onchange = () => { $("#fsinew").style.display = sel.value ? "none" : ""; };
  const ok = $("#fsiok");
  if (ok) ok.onclick = async () => {
    const picks = [...box.querySelectorAll("[data-fii]:checked")].map(b => { const i = b.dataset.fii;
      return { i: +i, key: box.querySelector(`[data-fik="${i}"]`).value, as_of: box.querySelector(`[data-fid="${i}"]`).value, page: box.querySelector(`[data-fipg="${i}"]`).value.trim() }; });
    if (!picks.length) return toast("Tick at least one figure");
    const meta = { country: $("#fsic").value.trim(), source: sel.value, publisher: $("#fsip").value, title: $("#fsit").value, url: $("#fsiu").value, tier: $("#fsitr").value, published: $("#fsipd").value, via: $("#fsiv").value };
    try { const r = await post("/api/forces/import/confirm", { meta, picks }); FS.d = r; toast(`${n(r.n)} figures copied in`); fsDraw(); } catch (e) { toast(e.message); }
  };
}
$("#fsimp").onclick = () => $("#fsimpf").click();
$("#fsimpf").onchange = async e => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  try { FS.d = await api(`/api/forces/import?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); toast("File read"); fsDraw(); } catch (err) { toast(err.message); }
};
/* Strike counts: a report saved in the browser (CRS, JINSA, ISW...) is read here; each number near words for
   strikes, launches or interceptions is listed, the reader says what it counts, for which theater and days, and keeps the
   ticked ones. The Ukrainian Air Force's daily series as a saved CSV goes straight into the official figures. */
const SR = {};
async function srLoad() { try { SR.d = await api("/api/strikes/import"); } catch (e) { $("#srlist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; } srDraw(); }
function srDraw() {
  const d = SR.d, I = d.imported, can = typeof accCan !== "function" || accCan("pull");
  $("#srimp").disabled = !can;
  $("#srstate").textContent = d.official && d.official.line ? d.official.line : "";
  const opt = (o, v) => Object.entries(o).map(([k, t]) => `<option value="${esc(k)}"${k === v ? " selected" : ""}>${esc(t)}</option>`).join("");
  const th = d.theaters.map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("");
  let h = "";
  if (I && I.kind === "series") h += `<p class="small">Imported ${esc(I.name)}: ${n(I.rows)} rows of the daily series${Object.keys(I.skipped || {}).length ? `; models left out (neither drone nor missile): ${esc(Object.keys(I.skipped).join(", "))}` : ""}.</p>`;
  else if (I) h += `<h3>Imported: ${esc(I.name)}</h3><p class="small muted">${esc(I.kind)}, ${n(I.pages)} page${I.pages === 1 ? "" : "s"}, ${n(I.candidates.length)} figures near words for strikes · ${tsWhen(I.at * 1000)}</p>
    ${I.candidates.length ? `<div class="row" style="flex-wrap:wrap;gap:8px">
      <label class="small">Theater <select id="srth"><option value="">Pick</option>${th}</select></label>
      <label class="small">Publisher <input id="srp" placeholder="Congressional Research Service"></label>
      <label class="small">Title <input id="srt"></label>
      <label class="small">Where it was saved from <input id="sru" type="url" placeholder="https://"></label>
      <label class="small">Published <input id="srpd" type="date"></label>
      <label class="small">First day covered <input id="srd0" type="date"></label>
      <label class="small">Last day covered <input id="srd1" type="date"></label></div>
    <div class="tbl"><table><thead><tr><th></th><th class="num">Figure</th><th>Kind</th><th>Counts</th><th>Page</th><th>Words</th></tr></thead><tbody>
    ${I.candidates.map((c, i) => `<tr><td><input type="checkbox" data-sri="${i}" aria-label="Keep"></td><td class="num"><b>${n(c.value)}</b></td>
      <td><select data-srk="${i}" class="small">${opt(d.kinds, c.kind)}</select></td><td><select data-srm="${i}" class="small">${opt(d.measures, c.measure)}</select></td>
      <td class="num small">${n(c.page)}</td><td class="small muted">${esc(c.says)}</td></tr>`).join("")}</tbody></table></div>
    ${can ? `<div class="row"><button type="button" class="primary" id="srok">Keep the ticked figures</button></div>` : ""}` : `<p class="small">No numbers near words for strikes, launches or interceptions were found in it.</p>`}`;
  if (d.tallies.length) h += `<h3>Kept tallies <span class="muted">${n(d.tallies.length)}</span></h3><div class="tbl"><table class="small"><thead><tr><th>Theater</th><th>Report</th><th>Period</th><th>Figure</th><th class="num">Report</th><th class="num">Piquet</th><th></th></tr></thead><tbody>
    ${d.tallies.map(r => `<tr><td>${esc((d.theaters.find(t => t.id === r.theater) || {}).name || r.theater)}</td><td>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.publisher)}: ${esc(r.title)}</a>` : esc(`${r.publisher}: ${r.title}`)}</td>
      <td>${esc(r.d0)} to ${esc(r.d1)}</td><td>${esc(r.label)}</td><td class="num"><b>${n(r.value)}</b></td><td class="num">${r.ours == null ? "–" : n(r.ours)}${r.ours_note ? `<div class="muted">${esc(r.ours_note)}</div>` : ""}</td>
      <td>${can ? `<button type="button" class="small" data-srdel="${esc(r.id)}">Take back</button>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
  $("#srlist").innerHTML = h;
  const ok = $("#srok");
  if (ok) ok.onclick = async () => {
    const picks = [...document.querySelectorAll("[data-sri]:checked")].map(b => { const i = b.dataset.sri; return { i: +i, kind: $(`[data-srk="${i}"]`).value, measure: $(`[data-srm="${i}"]`).value }; });
    if (!picks.length) return toast("Tick at least one figure");
    const meta = { theater: $("#srth").value, publisher: $("#srp").value, title: $("#srt").value, url: $("#sru").value, published: $("#srpd").value, d0: $("#srd0").value, d1: $("#srd1").value };
    try { SR.d = await post("/api/strikes/import/confirm", { meta, picks }); toast(`${n(SR.d.n)} figures kept`); srDraw(); } catch (e) { toast(e.message); }
  };
  $$("[data-srdel]").forEach(b => b.onclick = async () => { try { SR.d = await post("/api/strikes/tally/delete", { id: b.dataset.srdel }); srDraw(); } catch (e) { toast(e.message); } });
}
/* The ledger's own check: each theater matched again, any S2 record or ACLED row in two strikes, and kept strikes close
   enough to be one, with why they stayed apart. */
function srAuditHtml(A) {
  const th = A.theaters.filter(t => t.twice.length || t.n_near);
  const row = (x) => `${esc(x.day)} ${esc(x.kinds.join(", "))} ${esc(x.place || x.country || "")} <span class="muted">(${esc(x.srcs.map(s => s.via).join(", "))})</span>`;
  return `<h3>Ledger check <span class="muted">${tsWhen(A.at * 1000)}</span></h3>
    <p class="small"><b>${n(A.twice)}</b> S2 records or ACLED rows in two strikes · <b>${n(A.suspect)}</b> close pairs no rule keeps apart · ${n(A.near - A.suspect)} close pairs each holding its own S2 or ACLED record</p>
    ${th.map(t => `<details><summary>${esc(t.name)}: ${n(t.kept)} strikes, ${n(t.twice.length)} in two, ${n(t.n_suspect)} to look at, ${n(t.n_near - t.n_suspect)} kept apart by S2 or ACLED</summary>
      ${t.twice.length ? `<p class="small err">In two strikes: ${esc(t.twice.join(", "))}</p>` : ""}
      <ul class="small">${t.near.map(p => `<li>${row(p.a)} and ${row(p.b)}: ${n(p.km)} km, ${esc(p.why)}</li>`).join("")}</ul></details>`).join("")}`;
}
$("#sraudit").onclick = async () => {
  try { const A = await api("/api/strikes/audit"); let box = $("#sraudbox"); if (!box) { box = document.createElement("div"); box.id = "sraudbox"; $("#srlist").after(box); } box.innerHTML = srAuditHtml(A); } catch (e) { toast(e.message); }
};
$("#srimp").onclick = () => $("#srimpf").click();
$("#srimpf").onchange = async e => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  try { SR.d = await api(`/api/strikes/import?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); toast("File read"); srDraw(); } catch (err) { toast(err.message); }
};
$("#fsread").onclick = async () => { try { FS.d = await post("/api/forces/read", {}); fsDraw(); } catch (e) { toast(e.message); } };
$("#pprebuild").onclick = async () => {
  if (!await confirmDo("Rebuild every edition?", `<p>Every kept week and month of every theater, last week of each command and group, and every week's theme and event pages are built again from what Piquet holds now and drawn, then the whole book is printed as a new issue and PIQB scores it. Nothing is downloaded.</p>`, "Rebuild")) return;
  try { await post("/api/encyclopedia/rebuild", {}); toast("Rebuilding every edition"); ppLoad(); } catch (e) { toast(e.message); }
};
$("#ckrun").onclick = async () => { try { TSP.checks = await post("/api/checks/start", {}); toast("Checks started"); ckDraw(); } catch (e) { toast(e.message); } };
$("#cklist").addEventListener("click", async e => {
  if (e.target.closest("#ckstop")) { if (!confirm("Stop the checks?")) return; try { await post("/api/checks/stop", {}); } catch (err) { toast(err.message); } return; }
  const r = e.target.closest("[data-ckopen]"); if (r) ckOpen(r.dataset.ckopen);
});
async function ckOpen(id) {
  let k; try { k = await api(`/api/checks?id=${encodeURIComponent(id)}`); } catch (e) { toast(e.message); return; }
  CK.view = k.counts.fail + k.counts.error ? "bad" : "all"; CK.q = "";
  const isBad = r => r.st === "fail" || r.st === "error";
  const draw = () => {
    const ql = CK.q.toLowerCase();
    const rows = k.rows.filter(r => (CK.view === "all" || (CK.view === "bad" ? isBad(r) : r.st === CK.view)) && (!ql || `${r.id} ${r.err}`.toLowerCase().includes(ql)));
    let cls = "", h = "";
    for (const r of rows.slice(0, 2500)) {
      const nm = ckName(r.id);
      if (nm.cls !== cls) { cls = nm.cls; h += `<div class="tspg">${esc(cls)}</div>`; }
      const st = { ok: "OK", fail: "FAIL", error: "ERROR", skip: "SKIP" }[r.st] || r.st;
      h += r.err ? `<details class="ev ${isBad(r) ? "fail" : "skip"}"><summary><span class="stb ${isBad(r) ? "fail" : "skip"}">${st}</span><span class="s">${esc(nm.fn)}</span><span class="x">${n(r.ms)} ms</span></summary><pre>${esc(r.id)}\n\n${esc(r.err)}</pre></details>`
        : `<div class="ev ok ckok"><span class="stb ok">${st}</span><span class="s">${esc(nm.fn)}</span><span class="x">${n(r.ms)} ms</span></div>`;
    }
    const seg = [["bad", "Failed", k.rows.filter(isBad).length], ["all", "All", k.rows.length], ["ok", "Passed", k.counts.ok], ["skip", "Skipped", k.counts.skip]];
    showDrawer(`<h2>Piquet's checks</h2>
      <p class="small muted">${esc([tsWhen(k.start), `took ${tsDur(k.start, k.end)}`, k.commit, k.by, k.how === "stopped" ? `stopped at ${k.ran} of ${k.total}` : k.how === "broke" ? "could not finish" : `${k.total} checks`].filter(Boolean).join(" · "))}</p>
      <div class="seg" id="ckseg">${seg.map(([v, l, c]) => `<button type="button" data-ckv="${v}" class="${CK.view === v ? "on" : ""}">${l} <span class="muted">${n(c)}</span></button>`).join("")}</div>
      <div class="row" style="margin:8px 0"><input type="search" id="ckq" placeholder="Search checks" aria-label="Search checks" value="${esc(CK.q)}"><button type="button" id="ckcopy">Copy ${n(rows.length)}</button><button type="button" id="ckdel" class="ghost">Delete run</button></div>
      ${k.out ? `<details class="ev fail"><summary><span class="stb fail">OUT</span><span class="s">What the run printed</span></summary><pre>${esc(k.out)}</pre></details>` : ""}
      <div class="tsrows">${h || `<p class="empty">${CK.view === "bad" ? "None failed." : "Nothing here."}</p>`}${rows.length > 2500 ? `<p class="small muted">First 2,500 of ${n(rows.length)} shown. Copy takes them all.</p>` : ""}</div>`);
    $("#ckseg").onclick = e => { const b = e.target.closest("[data-ckv]"); if (b) { CK.view = b.dataset.ckv; draw(); } };
    $("#ckq").oninput = e => { CK.q = e.target.value; const at = e.target.selectionStart; draw(); const x = $("#ckq"); x.focus(); x.setSelectionRange(at, at); };
    $("#ckcopy").onclick = async () => {
      const txt = `Piquet's checks, ${new Date(k.start * 1000).toISOString()}, ${k.commit || ""}: ${k.counts.ok} passed, ${k.counts.fail + k.counts.error} failed, ${k.counts.skip} skipped of ${k.total}\n`
        + rows.map(r => `${r.st.toUpperCase()} ${r.id}${r.err ? `\n    ${r.err.replace(/\n/g, "\n    ")}` : ""}`).join("\n");
      try { await navigator.clipboard.writeText(txt); toast(`Copied ${rows.length} checks`); } catch (_) { toast("Couldn't copy here. Try a desktop browser."); }
    };
    $("#ckdel").onclick = async () => { if (!confirm("Delete this run?")) return; await post("/api/checks/delete", { id: k.id }); closeDrawer(); if (view() === "tests") loadTests(); };
  };
  draw();
}
// Every screen follows the status poll: a test started or ended elsewhere shows or hides its bar here.
function tsSync(t) {
  if ((t && t.id) === (TS.cur && TS.cur.id)) return;
  if (!t && TS.cur && Date.now() / 1000 - TS.cur.start < 15) return;   // an answer sent before this test began
  if (!t) { TS.buf = []; try { localStorage.removeItem(tsOwnKey); } catch (_) {} }
  TS.cur = t || null; tsBar();
  if (view() === "tests") loadTests();
}
// A test still running when the page opens (or after a reload): show its bar again.
setTimeout(async () => { try { const d = await api("/api/tests"); TS.cur = d.cur; tsBar(); } catch (_) {} }, 1200);

// Acceptance packs: one per source or feature family. Held checks read what this Piquet keeps; live checks send
// one small request per source after the estimate; hand checks are ticked from a real device. Source unavailable is
// coverage, kept apart from a defect.
const AC = { d: null, open: new Set(), hist: {} };
const acSt = { pass: ["Passed", "var(--ok)"], defect: ["Defect", "var(--flash)"], unavailable: ["Source unavailable", "var(--warn)"], waiting: ["Not run yet", "var(--muted)"], off: ["Turned off", "var(--muted)"] };
const acBadge = st => { const [t, c] = acSt[st] || acSt.waiting; return `<b class="small" style="color:${c}">${esc(t)}</b>`; };
async function acLoad() { try { AC.d = await api("/api/acceptance"); } catch (e) { $("#aclist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; } acDraw(); }
function acDraw() {
  const d = AC.d; if (!d) return;
  const owner = typeof ACC === "undefined" || !ACC || ACC.owner, log = typeof accCan !== "function" || accCan("log"), set = typeof accCan !== "function" || accCan("settings");
  const show = $("#acshow").value;
  const packs = d.packs.filter(p => !show || (show === "defect" ? p.counts.defect : !p.accepted));
  const tot = k => d.packs.reduce((a, p) => a + (p.counts[k] || 0), 0);
  $("#acstate").textContent = `${n(d.packs.filter(p => p.accepted).length)} of ${n(d.packs.length)} packs accepted · ${n(tot("defect"))} defects · ${n(tot("unavailable"))} source gaps · ${n(tot("waiting"))} not run`;
  $("#acall").disabled = !log;
  $("#aclist").innerHTML = packs.map(p => {
    const rows = k => p.checks.filter(c => c.kind === k);
    const row = c => `<tr><td class="small">${esc(c.label)}${c.mb ? ` <span class="faint">${mbTxt(c.mb)}</span>` : ""}</td><td>${acBadge(c.st)}</td>
      <td class="small">${esc(c.detail || "")}${c.rows && c.rows.length ? `<details><summary class="small">${n(c.rows.length)} listed</summary><ul class="small">${c.rows.map(r => `<li>${esc(r)}</li>`).join("")}</ul></details>` : ""}</td>
      <td class="small muted">${c.at ? tsWhen(c.at * 1000) : "–"}${c.by ? ` · ${esc(c.by)}` : ""}${c.before ? ` · ${n(c.before)} earlier` : ""}</td>
      <td>${c.kind === "manual" && log ? `<button type="button" class="small" data-acm="${esc(p.id)}|${esc(c.id)}">Mark</button>` : c.kind === "live" && owner ? `<button type="button" class="small" data-acl="${esc(p.id)}|${esc(c.id)}">Run</button>` : ""}</td></tr>`;
    const sec = (k, h) => rows(k).length ? `<tr><th colspan="5" class="small">${h}</th></tr>${rows(k).map(row).join("")}` : "";
    const fams = p.families.map(f => `<label class="small"><input type="checkbox" data-acf="${esc(f.id)}"${f.on ? " checked" : ""}${set ? "" : " disabled"}> ${esc(f.label)}</label>`).join(" ");
    return `<details class="card acpack" data-acp="${esc(p.id)}"${AC.open.has(p.id) ? " open" : ""}><summary><b>${esc(p.title)}</b>
      ${p.accepted ? `<span class="small" style="color:var(--ok)">accepted</span>` : ""}
      <span class="small muted">${["pass", "defect", "unavailable", "waiting", "off"].filter(k => p.counts[k]).map(k => `${n(p.counts[k])} ${acSt[k][0].toLowerCase()}`).join(" · ")}</span></summary>
      <p class="small muted">${esc(p.plans.join(", "))} · Rollback: ${esc(p.rollback)}</p>
      ${fams ? `<div class="row">${fams}</div>` : ""}
      <div class="row">${rows("auto").length ? `<button type="button" class="small" data-acrun="${esc(p.id)}|auto"${log ? "" : " disabled"}>Check what is held</button>` : ""}
        ${rows("live").length ? `<button type="button" class="small" data-acrun="${esc(p.id)}|live"${owner ? "" : " disabled"}>Run live checks</button>` : ""}
        <button type="button" class="small ghost" data-achist="${esc(p.id)}" aria-expanded="${AC.hist[p.id] ? "true" : "false"}">History</button></div>
      <div class="tbl"><table><thead><tr><th>Check</th><th>Result</th><th>What it found</th><th>When</th><th></th></tr></thead><tbody>
        ${sec("auto", "On what is held")}${sec("live", "Live")}${sec("manual", "By hand")}</tbody></table></div>
      ${AC.hist[p.id] ? acHistHtml(AC.hist[p.id]) : ""}</details>`;
  }).join("") || `<p class="small muted">No pack matches.</p>`;
  $$("[data-acp]").forEach(x => x.ontoggle = () => x.open ? AC.open.add(x.dataset.acp) : AC.open.delete(x.dataset.acp));
  $$("[data-acrun]").forEach(b => b.onclick = () => { const [pk, kind] = b.dataset.acrun.split("|"); acRun(pk, kind); });
  $$("[data-acl]").forEach(b => b.onclick = () => { const [pk, id] = b.dataset.acl.split("|"); acRun(pk, "live", [id]); });
  $$("[data-acm]").forEach(b => b.onclick = () => { const [pk, id] = b.dataset.acm.split("|"); acMark(pk, id); });
  $$("[data-acf]").forEach(c => c.onchange = async () => { try { await post("/api/acceptance/family", { id: c.dataset.acf, on: c.checked }); acLoad(); } catch (e) { toast(e.message); c.checked = !c.checked; } });
  $$("[data-achist]").forEach(b => b.onclick = async () => { const pk = b.dataset.achist;
    if (AC.hist[pk]) { delete AC.hist[pk]; acDraw(); return; }
    try { AC.hist[pk] = await api("/api/acceptance?pack=" + encodeURIComponent(pk)); acDraw(); } catch (e) { toast(e.message); } });
}
function acHistHtml(h) {
  const items = [...h.runs.map(r => ({ at: r.at, what: r.kind === "live" ? "Live checks" : "Held checks", by: r.by, res: Object.entries(r.items).map(([k, v]) => `${k}: ${(acSt[v.st] || acSt.waiting)[0]}`).join(", ") })),
    ...h.marks.map(m => ({ at: m.at, what: `Hand check ${m.item}`, by: m.by, res: `${(acSt[m.result] || acSt.waiting)[0]}${m.note ? ": " + m.note : ""}` }))].sort((a, b) => b.at - a.at);
  return `<div class="tbl"><table class="small"><thead><tr><th>When</th><th>What</th><th>By</th><th>Results</th></tr></thead><tbody>
    ${items.map(x => `<tr><td>${tsWhen(x.at * 1000)}</td><td>${esc(x.what)}</td><td>${esc(x.by || "")}</td><td>${esc(x.res)}</td></tr>`).join("") || `<tr><td colspan="4" class="muted">Nothing yet.</td></tr>`}</tbody></table></div>`;
}
async function acRun(pack, kind, only) {
  if (kind === "live" && !await askData("acceptance", { pack, only: (only || []).join(",") }, null, "Run")) return;
  AC.open.add(pack); $("#acstate").textContent = kind === "live" ? "Running live checks…" : "Checking…";
  try { const v = await post(kind === "live" ? "/api/acceptance/run" : "/api/acceptance/check", { pack, only });
    AC.d.packs = AC.d.packs.map(p => p.id === pack ? v : p); delete AC.hist[pack]; acDraw(); }
  catch (e) { toast(e.message); acLoad(); }
}
function acMark(pack, item) {
  const p = AC.d.packs.find(x => x.id === pack), c = p && p.checks.find(x => x.id === item && x.kind === "manual");
  if (!c) return;
  const dl = $("#acdlg");
  $("#acdlgh").textContent = c.label; $("#acnote").value = ""; $("#acerr").textContent = "";
  dl.querySelector("[name=acr][value=pass]").checked = true;
  $("#acx").onclick = () => dl.close();
  $("#acok").onclick = async () => {
    try { const v = await post("/api/acceptance/mark", { pack, item, result: dl.querySelector("[name=acr]:checked").value, note: $("#acnote").value });
      AC.d.packs = AC.d.packs.map(x => x.id === pack ? v : x); delete AC.hist[pack]; dl.close(); acDraw(); announce("Kept."); }
    catch (e) { $("#acerr").textContent = e.message; }
  };
  dl.showModal(); dl.querySelector("[name=acr]").focus();
}
$("#acall").onclick = async () => {
  $("#acstate").textContent = "Checking every pack…";
  for (const p of AC.d ? AC.d.packs : []) { if (p.checks.some(c => c.kind === "auto")) { try { await post("/api/acceptance/check", { pack: p.id }); } catch (e) { toast(e.message); break; } } }
  acLoad();
};
$("#acshow").onchange = acDraw;
