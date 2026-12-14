/* ================= dossiers ================= */
// One ntfy subscription each, with its own content, filter, layout and optional sealing.
const DS = { list: [], meta: null, sel: null, tab: "Subscribe", os: /iPhone|iPad|iPod/.test(navigator.userAgent) ? "ios" : "android", draft: null };
const DTABS = ["Subscribe", "Content", "Focus", "Filter", "Push", "Attachment", "Tearline", "Seal", "Preview"];
const DS_WIDE = new Set(["Content", "Push", "Preview"]);
// The tearline: a fax-style text sheet of what its rules pick, on its own times, with each brief, or both.
const TEAR_DEF = () => ({ on: false, when: "own", times: ["06:00"], pages: 1, unit: "chars", len: 240, cover: false, head: { from: "", to: "", subject: "", handling: "" },
  rules: [{ k: "stories", lv: "PRIORITY", n: 5, secs: [], look: "lines" }, { k: "figures" }] });
const TEAR_KINDS = { stories: "Stories", figures: "Figures", deps: "Troop counts", coms: "Commands", dates: "Dates ahead", note: "Note" };
let TEARS = null;
function tearPane(d) { TEARS = JSON.parse(JSON.stringify(d.tear || TEAR_DEF())); return `<div id="tearbox">${tearBody()}</div>`; }
function tearBody() { const t = TEARS, S = (DS.meta.layouts || {}).sections || {}, lv = ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"], o = (obj, v) => Object.entries(obj).map(([k, x]) => `<option value="${esc(k)}"${String(k) === String(v) ? " selected" : ""}>${esc(x)}</option>`).join("");
  const rule = (r, i) => { let f = "";
    if (r.k === "stories") f = `<label>At least<select data-tr="lv">${o(Object.fromEntries(lv.map(x => [x, x[0] + x.slice(1).toLowerCase()])), r.lv)}</select></label><label>How many<input type="number" min="1" max="30" data-tr="n" value="${r.n}"></label>
      <label>Each<select data-tr="look">${o({ lines: "Headline and summary", line: "Headline only" }, r.look)}</select></label>
      <details style="grid-column:1/-1"><summary class="small">From sections: ${r.secs.length ? esc(r.secs.map(k => (S[k] || {}).label || k).join(", ")) : "all"}</summary><div class="checks">${Object.entries(S).filter(([k]) => k !== "tearline").map(([k, x]) => `<label><input type="checkbox" data-trsec="${esc(k)}"${r.secs.includes(k) ? " checked" : ""}><span>${esc(x.label)}</span></label>`).join("")}</div></details>`;
    if (r.k === "deps") f = `<label>Forces<input type="number" min="1" max="12" data-tr="n" value="${r.n || 5}"></label>`;
    if (r.k === "coms") f = `<label>Commands<input type="number" min="1" max="6" data-tr="n" value="${r.n || 6}"></label>`;
    if (r.k === "dates") f = `<label>Days ahead<input type="number" min="1" max="60" data-tr="days" value="${r.days || 7}"></label><label>How many<input type="number" min="1" max="20" data-tr="n" value="${r.n || 5}"></label>`;
    if (r.k === "note") f = `<label style="grid-column:1/-1">Text<input data-tr="text" maxlength="600" value="${esc(r.text || "")}"></label>`;
    return `<div class="panel tearrule" data-ri="${i}"><div class="row"><b>${i + 1}. ${TEAR_KINDS[r.k]}</b><span class="spacer"></span><button type="button" class="small" data-trmv="-1"${i ? "" : " disabled"}>Up</button><button type="button" class="small" data-trmv="1"${i < t.rules.length - 1 ? "" : " disabled"}>Down</button><button type="button" class="small" data-trdel="1">Remove</button></div>${f ? `<div class="form">${f}</div>` : ""}</div>`; };
  return `<div class="checks" style="margin-top:0"><label><input type="checkbox" data-tt="on"${t.on ? " checked" : ""}><span>Send a tearline</span></label><label><input type="checkbox" data-tt="cover"${t.cover ? " checked" : ""}><span>Cover sheet first, with pictures</span></label></div>
    <div class="form"><label>When<select data-tt="when">${o({ own: "On its own times", with: "With each brief", both: "Both" }, t.when)}</select></label>
      <label>Times<input data-tt="times" value="${esc(t.times.join(", "))}" placeholder="06:00, 18:00"></label>
      <label>Pages<input type="number" min="1" max="6" data-tt="pages" value="${t.pages}"></label>
      <label>Each item at most<input type="number" min="20" max="2000" data-tt="len" value="${t.len}"></label><label>Counted in<select data-tt="unit">${o({ chars: "Characters", lines: "Lines" }, t.unit)}</select></label></div>
    <h3>Header</h3><div class="form">${[["from", "From"], ["to", "To"], ["subject", "Subject"], ["handling", "Handling"]].map(([k, n]) => `<label>${n}<input data-th="${k}" maxlength="120" value="${esc(t.head[k] || "")}"></label>`).join("")}</div>
    <h3>What goes on it, in order</h3>${t.rules.map(rule).join("")}
    <div class="row">${Object.entries(TEAR_KINDS).map(([k, n]) => `<button type="button" class="small" data-tradd="${k}">Add ${n.toLowerCase()}</button>`).join("")}</div>
    <div class="row" style="margin-top:12px"><button type="button" id="tearprev">Preview</button><span class="small muted" id="tearmsg"></span></div>`; }
function tearRead() { return TEARS ? JSON.parse(JSON.stringify(TEARS)) : undefined; }
function tearRedraw() { const box = $("#tearbox"); if (box) box.innerHTML = tearBody(); }
document.addEventListener("change", e => { const x = e.target; if (!x.closest || !x.closest("#tearbox") || !TEARS) return; const D = x.dataset, ri = x.closest("[data-ri]"), r = ri && TEARS.rules[+ri.dataset.ri];
  if (D.tt) TEARS[D.tt] = x.type === "checkbox" ? x.checked : D.tt === "times" ? x.value.split(",").map(q => q.trim()).filter(Boolean) : ["pages", "len"].includes(D.tt) ? +x.value : x.value;
  else if (D.th) TEARS.head[D.th] = x.value;
  else if (D.tr && r) r[D.tr] = ["n", "days"].includes(D.tr) ? +x.value : x.value;
  else if (D.trsec && r) { r.secs = x.checked ? [...new Set([...r.secs, D.trsec])] : r.secs.filter(q => q !== D.trsec); tearRedraw(); } });
document.addEventListener("click", async e => { const b = e.target.closest && e.target.closest("#tearbox button"); if (!b || !TEARS) return; const D = b.dataset, ri = b.closest("[data-ri]"), i = ri ? +ri.dataset.ri : -1;
  if (D.tradd) { TEARS.rules.push(D.tradd === "stories" ? { k: "stories", lv: "ROUTINE", n: 5, secs: [], look: "lines" } : D.tradd === "deps" ? { k: "deps", n: 5 } : D.tradd === "coms" ? { k: "coms", n: 6 } : D.tradd === "dates" ? { k: "dates", days: 7, n: 5 } : D.tradd === "note" ? { k: "note", text: "" } : { k: D.tradd }); tearRedraw(); }
  else if (D.trdel) { TEARS.rules.splice(i, 1); tearRedraw(); }
  else if (D.trmv) { const j = i + +D.trmv; [TEARS.rules[i], TEARS.rules[j]] = [TEARS.rules[j], TEARS.rules[i]]; tearRedraw(); }
  else if (b.id === "tearprev") { const w = window.open("", "_blank"); $("#tearmsg").textContent = "Making the PDF";
    try { const u = URL.createObjectURL(await fetchBlob("/api/tear/preview", { id: curDossier().id, tear: TEARS })); if (w) w.location = u; $("#tearmsg").textContent = ""; } catch (err) { if (w) w.close(); $("#tearmsg").textContent = err.message; } } });
const BLANK = () => ({ id: "", name: "", active: true, server: (DS.meta || {}).server || "https://ntfy.sh", topic: "",
  sends: { briefs: ["AM", "MD", "PM"], alert_levels: ["FLASH"], local: false, modules: [], handoff: false, handoff_enc: false, update: false, social: false, sc: false, requests: true, tripwire: true },
  filter: { words: [], regions: [], groups: [], min_sources: 1, min_level: "ROUTINE", tripwire_km: 50, fresh_hours: 6, trip_layers: Object.keys((DS.meta || {}).trip_layers || {}) },
  format: { heading: "teletype", custom: "{app} // {title} // {dtg}", links: true, outlets: true, basis: false, max_items: 6, attach: true, attach_as: "text", markdown: false, priority: "auto", control_page: false, offer: false, skip_empty: false, runon: false, layout: { preset: "piquet" }, push: JSON.parse(JSON.stringify((DS.meta || {}).push_meta ? DS.meta.push_meta.default : {})) },
  encrypt: { on: false, fp: "" }, quiet: "", stats: {}, focus: JSON.parse(JSON.stringify((DS.meta || {}).focus_meta ? DS.meta.focus_meta.default : {})) });
async function loadDossiers(sel) {
  const d = await api("/api/dossiers");
  // A dossier just made (or a new one begun) opens in the editor.
  if (sel !== undefined && (sel === "new" || (DS.list.length || DS.meta) && !DS.list.some(x => x.id === sel))) DS.view = "edit";
  DS.list = d.dossiers; DS.meta = d;
  if (sel !== undefined) DS.sel = sel;
  if (DS.sel !== "new" && !DS.list.some(x => x.id === DS.sel)) DS.sel = DS.list[0] ? DS.list[0].id : "new";
  renderDossiers();
}
function curDossier() { return DS.sel === "new" ? (DS.draft ||= BLANK()) : DS.list.find(x => x.id === DS.sel); }
// Dashboard first: every dossier's state at a glance, what each gets and the sends ahead; Dossiers holds the editor.
DS.view = (() => { try { return localStorage.getItem("piquet.dstab") || "dash"; } catch (_) { return "dash"; } })();
function dsView(t) {
  DS.view = t === "edit" ? "edit" : "dash"; try { localStorage.setItem("piquet.dstab", DS.view); } catch (_) {}
  $$("#dstabs [data-dstab]").forEach(b => { b.classList.toggle("cur", b.dataset.dstab === DS.view); b.setAttribute("aria-selected", b.dataset.dstab === DS.view); });
  $$("#v-dossiers [data-dspane]").forEach(p => { p.hidden = p.dataset.dspane !== DS.view; });
}
// The next time a scheduled send goes, from its weekdays (Mon = 0) and its time.
function dsNext(r) {
  const [h, m] = (r.time || "12:00").split(":").map(Number), now = new Date();
  for (let i = 0; i < 8; i++) { const t = new Date(now); t.setDate(now.getDate() + i); t.setHours(h, m || 0, 0, 0);
    if (t > now && (r.days || []).includes((t.getDay() + 6) % 7)) return t; }
  return null;
}
function dsDash() {
  const M = DS.meta, P = M.push, L = DS.list, act = L.filter(x => x.active).length, sealed = L.filter(x => x.encrypt.on).length;
  const sent = L.reduce((a, x) => a + ((x.stats || {}).sent || 0), 0), failed = L.reduce((a, x) => a + ((x.stats || {}).failed || 0), 0);
  const glance = dashGlance([
    { v: n(L.length), l: "Dossiers", go: "dsd-list" }, { v: n(act), l: "Active", cls: act ? "good" : "" }, { v: n(L.length - act), l: "Paused" },
    { v: n(sealed), l: "Sealed" }, { v: `${n(P.hour)}<small>/${n(P.per_hour)}</small>`, l: "Pushes this hour", cls: P.hour >= P.per_hour ? "bad" : "" },
    { v: `${n(P.day)}<small>/${n(P.per_day)}</small>`, l: "Pushes today", cls: P.day >= P.per_day ? "bad" : "" },
    { v: n(sent), l: "Sent in all", sub: failed ? `${n(failed)} failed` : "" }], { key: "dsd-glance",
    btns: `${accCan("owner") && L.length ? `<button type="button" data-dsdo="msg">Send a message</button>` : ""}<button type="button" data-dsdo="new">New dossier</button>` });
  const row = x => { const st = x.stats || {};
    return `<div class="drow"><div><b><span class="livedot${x.active ? "" : " off"}"></span>${esc(x.name)}${x.encrypt.on ? ` <span class="badge">Sealed</span>` : ""}${x.focus_live ? ` <span class="badge">Own focus</span>` : ""}</b>
      <small>${st.last_at ? `Last ${ago(st.last_at)}: ${esc(st.last_what || "")}${st.last_ok === false ? " (failed)" : ""}` : "Nothing sent yet"} · ${n(st.sent || 0)} sent</small></div>
      <button type="button" data-dsdo="open" data-id="${esc(x.id)}">Open</button><button type="button" data-dsdo="test" data-id="${esc(x.id)}"${x.topic ? "" : " disabled"}>Send a test</button>
      <button type="button" data-dsdo="act" data-id="${esc(x.id)}" data-on="${x.active ? 0 : 1}">${x.active ? "Pause" : "Resume"}</button></div>`; };
  const list = dashCard({ key: "dsd-list", title: "Dossiers", srcs: `${n(act)} of ${n(L.length)} active`, w: 8,
    body: L.length ? `<div class="drows">${L.map(row).join("")}</div>` : `<p class="small muted">None yet.</p><button type="button" data-dsdo="guide">Walk me through making one</button>` });
  const ahead = L.flatMap(x => (x.sched || []).map(r => ({ x, r, t: dsNext(r) }))).filter(a => a.t && a.x.active).sort((a, b) => a.t - b.t).slice(0, 8);
  const sched = dashCard({ key: "dsd-sched", title: "Scheduled sends", srcs: ahead.length ? `next ${ahead.length}` : null, w: 4,
    body: ahead.length ? `<div class="drows">${ahead.map(a => `<div class="drow"><div><b>${esc(a.t.toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" }))}</b><small>${esc(a.x.name)} · ${esc((a.r.what || []).map(k => SCHED_WHAT[k] || k).join(", "))}</small></div></div>`).join("")}</div>`
      : `<p class="small muted">No scheduled sends. Add them under a dossier's Content.</p>` });
  const yes = on => on ? `<span class="ok" aria-label="yes">●</span>` : `<span class="faint" aria-label="no">·</span>`;
  const cols = [["Briefs", x => (x.sends.briefs || []).join(" ") || yes(false)], ["Flash", x => yes((x.sends.alert_levels || []).includes("FLASH"))], ["Immediate", x => yes((x.sends.alert_levels || []).includes("IMMEDIATE"))],
    ["Tripwires", x => yes(x.sends.tripwire !== false)], ["Handoffs", x => yes(x.sends.handoff)], ["Tearline", x => yes((x.tear || {}).on)], ["Requests", x => yes(x.sends.requests)], ["Attachment", x => esc(x.format.attach ? (x.format.attach_as || "text").toUpperCase() : "none")]];
  const gets = L.length ? dashCard({ key: "dsd-gets", title: "What each gets", w: 12, body: `<div class="tbl"><table class="small"><thead><tr><th>Dossier</th>${cols.map(c => `<th>${c[0]}</th>`).join("")}</tr></thead>
    <tbody>${L.map(x => `<tr><td><b>${esc(x.name)}</b></td>${cols.map(c => `<td>${c[1](x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` }) : "";
  return dashGrid([glance, list, sched, gets]);
}
function dsDashWire() {
  const box = $('#v-dossiers [data-dspane="dash"]'); if (!box) return;
  box.onclick = async e => { const b = e.target.closest("[data-dsdo]"); if (!b) return; const id = b.dataset.id, x = DS.list.find(q => q.id === id);
    try {
      if (b.dataset.dsdo === "new") return quickSetup();
      if (b.dataset.dsdo === "msg") return dossierMessage();
      if (b.dataset.dsdo === "guide") return dossierTutorial();
      if (b.dataset.dsdo === "open") { if (id !== DS.sel && !await dsLeaveOk()) return; DS.sel = id; DS.draft = null; DS.view = "edit"; try { localStorage.setItem("piquet.dstab", "edit"); } catch (_) {} return renderDossiers(); }
      if (b.dataset.dsdo === "test") { b.disabled = true; await post(`/api/dossiers/test?id=${id}`); toast(`Test sent to ${x ? x.name : "the dossier"}`); b.disabled = false; return; }
      if (b.dataset.dsdo === "act") { await post(`/api/dossiers/active?id=${id}&on=${b.dataset.on}`); toast(b.dataset.on === "1" ? "Resumed" : "Paused. The phone gets one last notice."); return loadDossiers(); }
    } catch (err) { toast(err.message); b.disabled = false; } };
}
function renderDossiers() {
  const M = DS.meta, d = curDossier(), P = M.push;
  const item = x => `<button type="button" class="mitem${x.id === DS.sel ? " cur" : ""}${x.active ? "" : " off"}" data-dsel="${esc(x.id)}">
      <b><span class="livedot${x.active ? "" : " off"}"></span>${esc(x.name)}${x.encrypt.on ? `<span title="Sealed" style="color:var(--muted)">${ICON.lock}</span>` : ""}${x.focus_live ? `<span class="badge" title="Has its own focus">Own focus</span>` : ""}</b>
      <span class="mono">${esc(x.topic ? x.topic.slice(0, 18) + "…" : "no topic")}</span>
      <span>${x.stats && x.stats.last_at ? `Last ${ago(x.stats.last_at)}: ${esc(x.stats.last_what || "")}` : "Nothing sent yet"}</span></button>`;
  $("#v-dossiers").innerHTML = `
    <div class="vhead"><div><h1>Dossiers</h1></div>
      <span class="spacer"></span><span class="small muted">Pushes ${P.hour}/${P.per_hour} this hour · ${P.day}/${P.per_day} today${P.hold ? ` · held ${dur(P.hold)}` : ""}</span>
      ${accCan("owner") && DS.list.length ? `<button type="button" id="dsmsgbtn">Send a message</button>` : ""}<button type="button" id="dsback">Dossier layouts</button><button class="primary" type="button" id="dsnew">${ICON.plus}New dossier</button></div>
    ${M.moved ? `<div class="note dsmoved"><b>This install looks copied or moved.</b> Its dossiers have the same topics as the install it came from, so nothing is sent until you pick.
      <div class="row small" style="margin-top:6px"><button type="button" class="primary" data-dsinst="new">New topics for this copy</button><button type="button" data-dsinst="same">This is the same install</button></div></div>` : ""}
    <div class="tabstrip" id="dstabs" role="tablist" aria-label="Dossiers">${[["dash", "Dashboard"], ["edit", "Dossiers"]].map(([k, t]) => `<button type="button" role="tab" data-dstab="${k}" class="${DS.view === k ? "cur" : ""}" aria-selected="${DS.view === k}">${t}</button>`).join("")}</div>
    <div data-dspane="dash"${DS.view === "dash" ? "" : " hidden"}>${dsDash()}</div>
    <div class="md" data-dspane="edit"${DS.view === "edit" ? "" : " hidden"}>
      <div class="mlist"><div class="mh">Subscriptions <span class="spacer"></span>${DS.list.length}</div>
        ${DS.list.map(item).join("")}${DS.sel === "new" ? item({ ...d, id: "new", name: d.name || "New dossier", encrypt: { on: d.encrypt.on }, topic: "", stats: {} }) : ""}
        ${!DS.list.length && DS.sel !== "new" ? `<div style="padding:12px 14px"><p class="small muted" style="margin:0 0 8px">None yet.</p><button type="button" class="small primary" id="dsguide">Walk me through making one</button></div>` : ""}<div id="dstrash" style="padding:0 14px 10px"></div></div>
      <div id="dsed"></div>
    </div>`;
  $$("#v-dossiers [data-dsinst]").forEach(b => b.onclick = async () => {
    const nw = b.dataset.dsinst === "new";
    if (nw && !confirm("Every dossier gets new topics. Phones subscribed to this copy have to subscribe again.")) return;
    try { await post("/api/dossiers/install", { how: b.dataset.dsinst }); toast(nw ? "New topics issued. Scan each dossier's new code." : "Topics kept."); loadDossiers(); } catch (e) { toast(e.message); } });
  $("#dstabs").onclick = e => { const b = e.target.closest("[data-dstab]"); if (b) dsView(b.dataset.dstab); };
  dsDashWire();
  $("#dsnew").onclick = () => quickSetup();
  $("#dsback").onclick = backOpen;
  const mb = $("#dsmsgbtn"); if (mb) mb.onclick = dossierMessage;
  const gd = $("#dsguide"); if (gd) gd.onclick = () => dossierTutorial();
  // Another dossier with changes not saved on this one asks first.
  $$("#v-dossiers [data-dsel]").forEach(b => b.onclick = async () => { if (b.dataset.dsel === "new" || b.dataset.dsel === DS.sel) return; if (!await dsLeaveOk()) return; DS.sel = b.dataset.dsel; DS.draft = null; renderDossiers(); });
  edTrash($("#dstrash"), ["dossier"], () => loadDossiers());
  renderEditor(d);
}
// Changes not saved on the dossier open: Save, Leave without saving or Keep editing. True to go on.
async function dsLeaveOk() {
  if (!DS.ed || !DS.ed.busy()) return true;
  const go = await edAsk("Save this dossier?", `<p>${esc(curDossier().name || "This dossier")} has changes that are not saved.</p>`, [["save", "Save", "solid"], ["leave", "Leave without saving", "danger"], ["", "Keep editing"]]);
  if (go === "save") return DS.ed.flush();
  if (go === "leave") { DS.ed.discard(); return true; }
  return false;
}
// What the form holds without the seal's words (never kept on this device) or the save count.
const dsPlain = () => { const b = readDossier(); return Object.fromEntries(Object.entries(b).filter(([k]) => k !== "encrypt" && k !== "v")); };
const dsSig = () => { try { return JSON.stringify(dsPlain()); } catch (_) { return ""; } };
function dsTrack(d) {
  DS.sig = dsSig();
  DS.ed = edReg("dossier", { label: "This dossier", kind: "dossier", manual: true, id: () => d.id || "new", el: () => $("#dsedst"),
    save: force => saveDossier(force), reload: () => loadDossiers(d.id || undefined),
    snapshot: dsPlain, active: () => !!$("#dsed") && location.hash.replace(/^#?/, "#") === "#dossiers" && !document.querySelector("dialog[open]"),
    stays: h => h === "#dossiers" || h === "" });
  const ed = $("#dsed"), chk = () => { if (!DS.ed) return; if (dsSig() !== DS.sig) DS.ed.dirty(); else if (DS.ed.st === "dirty") DS.ed.discard(); };
  ed.addEventListener("input", chk); ed.addEventListener("change", chk);
  // The layout field changes from the editorial (no input event): watched as well.
  // The layout field changes from the editorial without an input event: its put() calls DS.edChk.
  DS.edChk = chk;
  // Changes not saved last time, kept on this device: offered back once a dossier.
  if (d.id && !(DS.asked ||= new Set()).has(d.id)) { DS.asked.add(d.id); const k = edKept("dossier", d.id, d.updated || 0);
    if (k) edAsk("Unsaved changes to this dossier", `<p>Changes made ${esc(edWhen(k.at))} were not saved, and were kept on this device. Put them back?</p>`, [["keep", "Put them back", "solid"], ["drop", "Discard them", "danger"]]).then(go => {
      if (go === "keep") { const x = k.doc; renderEditor({ ...d, ...x, sends: { ...d.sends, ...x.sends }, filter: { ...d.filter, ...x.filter }, format: { ...d.format, ...x.format }, encrypt: d.encrypt }); DS.sig = ""; DS.ed.dirty(); }
      else if (go === "drop") try { localStorage.removeItem(`pqed:dossier:${d.id}`); } catch (_) {} }); }
}
// Scheduled sends: weekdays, a time and what goes then. The rows held, plus one empty row to add another.
const SCHED_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], SCHED_WHAT = { war: "War Room brief", prose: "PROSE theater report" };
function schedRows(rows) {
  return [...rows, { days: [], time: "12:00", what: [] }].slice(0, 6).map((r, i) => `<fieldset class="checks" data-sched="${i}"><legend class="small">${i < rows.length ? `Send ${i + 1}` : "Add a send"}</legend>
    ${SCHED_DAYS.map((x, k) => dchk(`sc_day_${i}`, String(k), (r.days || []).includes(k), x)).join("")}
    <label>Time<input type="time" name="sc_time_${i}" value="${esc(r.time || "12:00")}"></label>
    ${Object.entries(SCHED_WHAT).map(([k, label]) => dchk(`sc_what_${i}`, k, (r.what || []).includes(k), label)).join("")}</fieldset>`).join("");
}
function schedRead(ed) {
  return [...ed.querySelectorAll("[data-sched]")].map(f => { const i = f.dataset.sched, all = k => [...f.querySelectorAll(`[name="${k}"]:checked`)].map(x => x.value);
    return { days: all(`sc_day_${i}`).map(Number), time: (f.querySelector(`[name="sc_time_${i}"]`) || {}).value || "", what: all(`sc_what_${i}`) }; })
    .filter(r => r.days.length && r.what.length);
}
const dchk = (name, val, on, label, sub = "") => `<label><input type="checkbox" name="${name}" value="${esc(val)}"${on ? " checked" : ""}><span>${label}${sub ? `<small>${sub}</small>` : ""}</span></label>`;
function renderEditor(d) {
  const M = DS.meta, S = d.sends, F = d.filter, L = d.format, isNew = !d.id;
  const pane = (t, html) => `<section class="dcard dpane" data-pane="${t}" data-arr="ds-${t}" data-arrl="${t}" style="--dw:${DS_WIDE.has(t) ? 12 : 6}"><header class="dhead"><h3>${t}</h3></header><div class="dbody">${html}</div></section>`;
  const qr = d.topic ? (DS.os === "ios" ? d.qr_web : d.qr_android) : "";
  $("#dsed").innerHTML = `<div class="panel">
    <div class="row" style="margin-bottom:6px"><input type="text" name="name" value="${esc(d.name)}" placeholder="Name: Morning desk, Dad's phone, Ukraine watch" style="flex:1;font-size:16px;font-weight:600" maxlength="40">
      ${isNew ? "" : `<span class="badge${d.active ? " ok" : ""}">${d.active ? "Active" : "Paused"}</span>${d.encrypt.on ? `<span class="badge" title="Cipher fingerprint">Sealed · ${esc(d.encrypt.fp)}</span>` : ""}`}</div>
    <div class="chips dsjump" role="group" aria-label="Go to">${DTABS.map(t => `<button type="button" data-dtab="${t}">${t}</button>`).join("")}</div>
    <div class="dashg dsgrid">
    ${pane("Subscribe", isNew ? `<div class="optin"><p><b>Save this dossier to issue its topic.</b> Piquet makes a private topic in the usual format (watch- and 32 random characters), checks it was never issued here and that ntfy has nothing on it, then shows the code to scan.</p></div>`
      : `<div class="row" style="align-items:flex-start;gap:20px">
        <div class="qrbox">${qr.replace(/width="\d+" height="\d+"/, 'width="200" height="200"')}</div>
        <div style="flex:1;min-width:240px">
          <div class="seg" style="margin-bottom:10px"><button type="button" data-os="android" class="${DS.os === "android" ? "on" : ""}">Android</button><button type="button" data-os="ios" class="${DS.os === "ios" ? "on" : ""}">iPhone</button></div>
          ${DS.os === "android" ? `<ol class="small" style="padding-left:20px;margin:0"><li>Install the ntfy app.</li><li>Scan this code with the camera and open the link. ntfy subscribes on its own.</li><li>Press Send a test.</li></ol><p class="small">On this phone? <a href="${esc(d.links.android)}">Tap to subscribe</a>.</p>`
            : `<ol class="small" style="padding-left:20px;margin:0"><li>Install ntfy from the App Store.</li><li>Tap <b>+</b>, paste the topic below${d.server !== "https://ntfy.sh" ? ` and set the server to <code>${esc(d.server)}</code>` : ", server ntfy.sh"}.</li><li>Press Send a test.</li></ol>`}
          <div class="keyline" style="margin-top:10px"><code>${esc(d.topic)}</code><button type="button" class="small" data-copy="${esc(d.topic)}">Copy</button></div>
          <p class="help">Keep the topic private: anyone who has it can read this dossier${d.encrypt.on ? ", though sealed pushes still need the cipher" : ""}.</p>
        </div></div>
        <div class="row" style="margin-top:14px"><button type="button" class="primary" id="dstest">Send a test</button><button type="button" id="dssample">Send the latest brief</button>
          <span class="spacer"></span><button type="button" id="dsdup" title="A new dossier with the same content, filter and layout, on its own topic">Duplicate</button><button type="button" id="dsact">${d.active ? "Pause" : "Resume"}</button><button type="button" id="dsre">New topic…</button><button type="button" class="danger" id="dsdel">Delete…</button></div>
        <p class="small muted" id="dsmsg"></p>
        ${(d.requests || []).length ? `<h3>Ask for a brief from this phone</h3>
          <p class="small" style="margin-top:0">Open one of these on the phone and a brief arrives on this dossier in a minute or two, laid out its way. Works anywhere. At most 6 requests an hour.</p>
          <div class="row" style="align-items:flex-start;gap:18px"><div class="qrbox" title="Scan to request a current brief">${d.request_qr.replace(/width="\d+" height="\d+"/, 'width="132" height="132"')}</div>
          <div class="small" style="flex:1;min-width:220px">${[...new Set(d.requests.map(r => r.group))].map(g => `<b>${esc(g || "Briefs")}</b><ul style="margin:2px 0 8px;padding-left:18px">${d.requests.filter(r => r.group === g).map(r => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.label)}</a> <code>${esc(r.command)}</code></li>`).join("")}</ul>`).join("")}</div></div>
          <p class="help">The QR asks for a current brief. The same list, as a one-page grid of links, is the control page this dossier gets when its phone taps Control page on a push. Make your own: <code>brief 24h flash ukraine</code> or <code>brief 24h topic:cyber analyst</code>. Open <code style="overflow-wrap:anywhere">${esc(d.request_url)}/publish?message=brief%2024h%20ukraine</code> with your words. Anyone with these links can ask for a brief, so keep them private.</p>` : ""}`)}
    ${pane("Content", `
      <h3>Briefs</h3><div class="checks">${Object.entries(M.briefs).map(([k, l]) => dchk("briefs", k, S.briefs.includes(k), esc(l))).join("")}</div>
      <h3>Alerts</h3><div class="checks">${dchk("alert_levels", "FLASH", S.alert_levels.includes("FLASH"), "Flash events", "The few a day that clear the top bar")}
        ${dchk("alert_levels", "IMMEDIATE", S.alert_levels.includes("IMMEDIATE"), "Immediate events", "Roughly a few dozen a day")}
        ${dchk("local", "1", S.local, "Events in your AO", "Priority or higher and naming your city or state")}</div>
      
      <h3>Danger nearby</h3><div class="checks">${dchk("tripwire", "1", S.tripwire !== false, "Tripwires", "A CIP incident from the last two days, or a NOAA warning, wildfire or quake, inside the radius below. Sent at once, in quiet hours too, and again if it comes closer")}</div>
      <div class="form"><label>Tripwire radius, km<input type="number" name="tripwire_km" min="5" max="500" value="${(F.tripwire_km ?? 50)}"></label>
        <label>Alert only on what was first reported in the last, hours<input type="number" name="fresh_hours" min="1" max="48" value="${(F.fresh_hours ?? 6)}"></label></div>
      <div class="checks">${Object.entries(M.trip_layers || {}).map(([k, label]) => dchk("trip_layers", k, (F.trip_layers || Object.keys(M.trip_layers)).includes(k), label)).join("")}</div>
      <h3>Also</h3><div class="checks">${dchk("handoff", "1", S.handoff, "Weekly and monthly handoffs")}${dchk("handoff_enc", "1", S.handoff_enc, "PROSE pages with handoffs")}${dchk("update", "1", S.update, "Piquet updates", "What changed when new code is installed")}
        ${dchk("social", "1", S.social, "Social posts", "Accounts you marked Push on the Social page")}${dchk("sc", "1", S.sc, "Simply Cyber daily report")}
        ${dchk("requests", "1", S.requests, "Answer brief requests from this phone", "Gives it a private request topic. Its requests share one limit with every other dossier: 6 an hour")}
        ${dchk("control_page", "1", L.control_page, "Control page button", "Each push carries one button, Control page. Its reply is a page of every command, and the dossiers below offered to subscribe to. A tap counts as a request. Needs requests on")}
        ${dchk("offer", "1", L.offer, "Offer on other dossiers' control pages", "This dossier's QR code, subscribe link and topic appear on the others' control pages. Anyone who subscribes shares its topic. Never offered while sealed")}</div>
      <h3>Scheduled sends</h3><div id="schedrows">${schedRows(d.sched || [])}</div>
      <h3>Where it goes</h3><div class="checks">${dchk("dest_ntfy", "1", !d.dest || d.dest.ntfy !== false, "ntfy")}
        ${(DS.meta.chats || []).map(c => { const other = c.dossier && c.dossier !== d.id ? DS.list.find(x => x.id === c.dossier) : null;
          return `<label${other ? ' class="faint"' : ""}><input type="checkbox" name="dest_chat" value="${esc(c.key)}"${((d.dest || {}).chats || []).includes(c.key) ? " checked" : ""}${other ? " disabled" : ""}><span>${esc(c.label)}${c.held ? ' <small class="err">held</small>' : ""}${other ? `<small>On ${esc(other.name)}</small>` : ""}</span></label>`; }).join("")}
        ${(DS.meta.chats || []).length ? "" : `<a href="#settings=chatbots" class="small">Link a Discord or Telegram channel</a>`}</div>
      ${d.encrypt.on && ((d.dest || {}).chats || []).length ? `<p class="small warn">Sealed covers ntfy only: Discord and Telegram see what they carry.</p>` : ""}
      <h3>Where its briefs go</h3><div class="checks">${dchk("route_own", "1", !d.route || d.route.own !== false, "Its own phone")}
        ${DS.list.filter(x => x.id !== d.id).map(x => dchk("route_to", x.id, ((d.route || {}).to || []).includes(x.id), `Also to ${esc(x.name)}`)).join("")}</div>
      <p class="help">No push carries a way to pause. Pause a dossier here, on the machine running Piquet.</p>
      <h3>Alert on these pages</h3><div class="checks">${Object.entries(M.modules).map(([k, l]) => dchk("modules", k, S.modules.includes(k), esc(l))).join("")}</div>`)}
    ${pane("Filter", `
      <div class="form"><label>Only events naming any of these words<input type="text" name="words" value="${esc(F.words.join(", "))}" placeholder="Ukraine, Taiwan, ransomware"></label>
        <label>Lowest precedence<select name="min_level">${M.levels.map(l => `<option${l === F.min_level ? " selected" : ""}>${l}</option>`).join("")}</select></label>
        <label>At least this many outlets<input type="number" name="min_sources" min="1" max="50" value="${F.min_sources}"></label>
        <label>Quiet hours for alerts<input type="text" name="quiet" value="${esc(d.quiet)}" placeholder="22:00-06:00"></label></div>
      <h3>Only these regions</h3><div class="checks">${M.regions.map(r => dchk("regions", r, F.regions.includes(r), esc(r))).join("")}</div>
      <h3>Only these groups</h3><p class="help">Events that name the group, or are in its members and on its subject. None ticked: any.</p><div class="checks">${(M.groups || []).map(g => dchk("groups", g.id, (F.groups || []).includes(g.id), esc(g.name))).join("")}</div>`)}
    ${pane("Focus", focusPane(d))}
    ${pane("Push", pushPane(d))}
    ${pane("Attachment", `<h3 style="margin-top:0">Full brief attached as</h3><div class="checks">
        ${[["text", "Text file", "Plain, small, opens anywhere"],
           ["pdf", "PDF", M.pdf_ok ? "Formatted, with the logo and tappable links. A sealed dossier gets the text file" : "Needs Chrome or Chromium, not found here, so the text file goes instead"],
           ["none", "No attachment", "Only the summary push"]].map(([v, t, sub]) =>
          `<label><input type="radio" name="attach_pick" value="${v}"${(L.attach ? (L.attach_as || "text") : "none") === v ? " checked" : ""}><span>${t}<small>${sub}</small></span></label>`).join("")}</div>
      <div class="checks">${dchk("runon", "1", !!L.runon, "Run on stories that don't fit")}</div>
      ${layoutPicker(L.layout || { preset: "piquet" })}`)}
    ${pane("Tearline", tearPane(d))}
    ${pane("Seal", `
      <div class="checks" style="margin:10px 0"><label><input type="checkbox" name="enc_on"${d.encrypt.on ? " checked" : ""}><span>Seal this dossier<small>Titles become "Piquet sealed dispatch · fingerprint". Attachments are sealed too.</small></span></label></div>
      <div class="form" id="encf"${d.encrypt.on ? "" : " hidden"}>
        <label>Key<input type="text" name="enc_key" autocomplete="off" spellcheck="false" placeholder="${d.encrypt.on ? "unchanged" : "HEARTS"}"></label>
        <label>Value<input type="text" name="enc_value" autocomplete="off" spellcheck="false" placeholder="${d.encrypt.on ? "unchanged" : "1429"}"></label>
        <label style="grid-column:1/-1">Phrase<input type="password" name="enc_phrase" autocomplete="new-password" spellcheck="false" placeholder="${d.encrypt.on ? "unchanged" : "At least 8 characters. A sentence is best."}"></label></div>
      ${d.encrypt.on ? `<div class="row" style="margin-top:12px"><span class="badge">Fingerprint ${esc(d.encrypt.fp)}</span><button type="button" id="dscipher">${ICON.lock}Show cipher</button><a class="small" href="/decode" target="_blank" rel="noopener">Open decoder</a><a class="small" href="/decode?dl=1">Download decoder</a></div>
        <p class="help">Fill in all three to change the cipher. Phones then need the new one.</p>` : `<p class="help">After saving you get the cipher, the decoder page and an OpenSSL command. Write the cipher down somewhere safe.</p>`}
      `)}
    ${pane("Preview", `
      <div id="dsprev">${loaderHtml()}</div>`)}
    </div>
    <div class="savebar"><span class="small muted spacer" id="dssave_msg"></span>${isNew ? `<button type="button" id="dscancel">Cancel</button>` : `<button type="button" id="dsreset">Discard</button>`}<span class="small" id="dsedst"></span>${isNew ? "" : `<button type="button" id="dshist">History</button>`}<button type="button" class="primary" id="dssave">${isNew ? "Create dossier" : "Save dossier"}</button></div>
  </div>`;
  const ed = $("#dsed");
  // A name in the row scrolls to its card; the Preview and the push's live look load once their card comes into view.
  ed.querySelectorAll("[data-dtab]").forEach(b => b.onclick = () => { DS.tab = b.dataset.dtab; const c = ed.querySelector(`[data-pane="${CSS.escape(DS.tab)}"]`); if (c) c.scrollIntoView({ block: "start" }); });
  { const io = new IntersectionObserver(es => es.forEach(e => { if (!e.isIntersecting) return; io.unobserve(e.target); if (!e.target.isConnected) return; e.target.dataset.pane === "Preview" ? preview() : livePush(0); }));
    ["Preview", "Push"].forEach(k => { const c = ed.querySelector(`[data-pane="${k}"]`); if (c) io.observe(c); }); }
  ed.querySelectorAll("[data-os]").forEach(b => b.onclick = () => { DS.os = b.dataset.os; renderEditor(d); });
  ed.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.copy); toast("Copied"); } catch (_) { toast(b.dataset.copy); } });
  ed.querySelector('[name="enc_on"]').onchange = e => $("#encf").hidden = !e.target.checked;
  ed.querySelectorAll('[name="attach_pick"]').forEach(r => r.addEventListener("change", () => {
    if (r.checked && r.value === "pdf" && !M.pdf_ok) chromePrompt({ sites: [], installed: false, install: "sudo apt install chromium", title: "PDFs need Chrome",
      what: "Piquet prints the PDF brief with headless Chrome or Chromium on this machine. Until it is installed, this dossier gets the text file instead." }); }));
  $("#dssave").onclick = () => saveDossier();
  const hb = $("#dshist"); if (hb) hb.onclick = () => edHistory("dossier", d.id, d.name, () => loadDossiers(d.id));
  bindLayout(ed, d);
  bindPush(ed);
  bindFocus(ed);
  if (isNew) $("#dscancel").onclick = () => { DS.draft = null; DS.sel = DS.list[0] ? DS.list[0].id : "new"; DS.tab = "Subscribe"; renderDossiers(); };
  else {
    $("#dsreset").onclick = () => { if (DS.ed) DS.ed.discard(); renderEditor(DS.list.find(x => x.id === d.id)); };
    const msg = t => $("#dsmsg").textContent = t;
    $("#dstest").onclick = async () => { msg("Sending"); try { await post(`/api/dossiers/test?id=${d.id}`); msg("Sent. It should show on the phone within seconds."); } catch (e) { msg("Not sent: " + e.message); } };
    $("#dssample").onclick = async () => { msg("Sending the latest brief"); try { await post(`/api/dossiers/sample?id=${d.id}`); msg("Sent."); } catch (e) { msg("Not sent: " + e.message); } };
    $("#dsact").onclick = async () => { try { await post(`/api/dossiers/active?id=${d.id}&on=${d.active ? 0 : 1}`); toast(d.active ? "Paused. The phone gets one last notice." : "Resumed"); }
      catch (e) { toast(e.message); } loadDossiers(); poll(); };
    $("#dsre").onclick = async () => { if (!await confirmDo("Issue a new topic?", `<p>${esc(d.name)} moves to a fresh topic. The old one gets one last notice and then nothing, so phones must scan the new code.</p>`, "New topic")) return;
      try { await post(`/api/dossiers/reissue?id=${d.id}`); toast("New topic issued. Scan the new code."); DS.tab = "Subscribe"; loadDossiers(); } catch (e) { toast(e.message); } };
    $("#dsdel").onclick = async () => { if (!await confirmDo(`Delete ${d.name}?`, `<p>The phone gets one last notice now and nothing more arrives on its topic. The dossier goes to Recently deleted, under the list, for 30 days: restored, it comes back paused, with its topic and cipher.</p>`, "Delete", "DELETE")) return;
      const b = $("#dsdel"); b.disabled = true; msg("Deleting");
      try { await post(`/api/dossiers/delete?id=${d.id}`); if (DS.ed) DS.ed.discard(); edDeleted(d.name, { kind: "dossier", id: d.id }, () => loadDossiers(d.id)); DS.sel = null; DS.tab = "Subscribe"; await loadDossiers(); poll(); }
      catch (e) { b.disabled = false; msg("Not deleted: " + e.message); toast("Not deleted: " + e.message); await loadDossiers(); } };
    const cb = $("#dscipher"); if (cb) cb.onclick = async () => { try { showCipher(await post(`/api/dossiers/cipher?id=${d.id}`)); } catch (e) { toast(e.message); } };
    $("#dsdup").onclick = async () => { msg("Issuing a topic for the copy");
      try { const r = await post(`/api/dossiers/duplicate?id=${d.id}`); DS.tab = "Subscribe"; await loadDossiers(r.dossier.id); poll(); toast(`${r.dossier.name} made. Scan its code to subscribe.`); }
      catch (e) { msg("Not copied: " + e.message); } };
  }
  // Opened for one part (a quick setup's Focus, a missing seal): that card is brought into view.
  if (DS.tab && DS.tab !== "Subscribe") requestAnimationFrame(() => { const c = ed.querySelector(`[data-pane="${CSS.escape(DS.tab)}"]`); if (c) c.scrollIntoView({ block: "start" }); });
  dsTrack(d);
}
// The Focus tab: what this dossier reads and receives instead of the shared picture, and whose priorities
// order it. What it pulls is kept for it alone.
let FRW = [];
function focusPane(d) {
  const FM = DS.meta.focus_meta, F = { ...FM.default, ...(d.focus || {}) }, on = F.on;
  const R = F.religion || FM.default.religion, S = F.sports || FM.default.sports, rank = F.rank || {};
  const sc = { global: "Worldwide", local: "Near me", national: "National", international: "International" };
  const chips = (name, obj, sel) => `<div class="chips">${Object.entries(obj).map(([k, l]) => tchip(name, k, typeof l === "string" ? l : l.name, (sel || []).includes(k))).join("")}</div>`;
  const lv = (group, key, label, val) => `<label><span>${label}</span><select data-frk="${group}" data-k="${esc(key)}">${RKL.map(([k, l]) => `<option value="${k}"${k === (val || "normal") ? " selected" : ""}>${l}</option>`).join("")}</select></label>`;
  FRW = (rank.words || []).map(w => ({ ...w }));
  FOL = (F.outlets || []).map(o => ({ ...o }));
  const gen = FM.general;
  return `<div class="checks"><label><input type="checkbox" name="f_on"${on ? " checked" : ""}><span><b>Give this dossier its own focus</b><small>It receives only what you pick below: its briefs, alerts and attachment cover these and nothing else. What it pulls for them is kept for this dossier alone, so your briefs, pages and other dossiers stay exactly as they are.</small></span></label></div>
    <div id="ffields"${on ? "" : " hidden"}>
    <h3>Religion</h3>${chips("f_faith", FM.faiths, R.faiths)}<div class="chips" style="margin-top:6px">${FM.scopes.religion.map(k => tchip("f_rscope", k, sc[k], R.faiths.length > 0 && R.scope.includes(k))).join("")}</div>
    <h3>Sports</h3>${chips("f_sport", FM.sports, S.sports)}<div class="chips" style="margin-top:6px">${FM.scopes.sports.map(k => tchip("f_sscope", k, k === "local" ? "Local teams" : sc[k], S.sports.length > 0 && S.scope.includes(k))).join("")}</div>
    <h3>Political perspectives</h3>${chips("f_lean", FM.leans, F.leans)}
    ${FM.pol ? (() => { const PP = F.pol || {}; return `<h3>Politics desks</h3>${chips("f_pold", FM.pol.d, PP.d)}
      <h3>Politics, where</h3><div id="fpolw">${chips("f_polw", Object.fromEntries(Object.entries(FM.pol.w).filter(([k]) => k in { national: 1, oconus: 1 } || (PP.w || []).includes(k))), PP.w)}</div>
        <div class="form" style="margin-top:6px"><label>Add a state<select id="fpolst"><option value="">State</option>${Object.keys(FM.pol.w).filter(k => !(k in { national: 1, oconus: 1 })).map(k => `<option>${esc(k)}</option>`).join("")}</select></label></div>
      <h3>Politics, what kind</h3>${chips("f_polk", FM.pol.k, PP.k)}
      <h3>Politics, about</h3>${chips("f_polt", FM.pol.t, PP.t)}`; })() : ""}
    <h3>Anything mainly about</h3>${chips("f_topic", Object.fromEntries(FM.topics), F.topics)}
    <div class="form" style="margin-top:10px"><label style="grid-column:1/-1">Your words, comma separated<input type="text" name="f_words" value="${esc((F.words || []).join(", "))}" placeholder="Pope Leo, your team, a local school board"></label>
      <label>At least this many outlets<input type="number" name="f_min" min="1" max="20" value="${F.min_sources || 1}"></label></div>
    <h3>Its own outlets</h3><div id="folist"></div>
    <div class="form" style="margin-top:8px"><label style="grid-column:1/-1">Site or feed address<input type="text" id="folt" maxlength="300" placeholder="example.com or https://example.com/feed"></label></div>
    <div class="row" style="margin-top:8px"><button type="button" id="foladd">Add</button><button type="button" id="foldisc">Discover news outlets</button></div>
    <div class="checks" style="margin-top:8px"><label><input type="checkbox" name="f_alert"${F.alert ? " checked" : ""}><span>Alert on each new event in its focus<small>Besides any Flash, Immediate or local alerts set under Content. Paced like every alert, and held in quiet hours.</small></span></label></div>
    
    </div>
    <h3>Priorities</h3>
    <div class="checks"><label><input type="radio" name="f_rank" value="general"${F.rank_mode !== "own" ? " checked" : ""}><span>Use my general priorities<small>As set under Settings, Priorities. Changes there change this dossier too.</small></span></label>
      <label><input type="radio" name="f_rank" value="own"${F.rank_mode === "own" ? " checked" : ""}><span>Its own priorities<small>Set here for this dossier alone. Settings, Priorities and every other dossier are left as they are.</small></span></label></div>
    <div id="frank"${F.rank_mode === "own" ? "" : " hidden"}>
      
      <h3>Topics</h3><div class="form">${FM.topics.map(([k, l]) => lv("topics", k, esc(l), (rank.topics || {})[k] || gen.topics[k])).join("")}</div>
      <h3>Where</h3><div class="form">${FM.zones.map(([k, l, sub]) => lv("zones", k, `${esc(l)} <small class="faint">${esc(sub)}</small>`, (rank.zones || {})[k] || gen.zones[k])).join("")}</div>
      <h3>Regions</h3><div class="form">${FM.regions.map(r => lv("regions", r, esc(r), (rank.regions || {})[r] || gen.regions[r])).join("")}</div>
      <h3>Words</h3><div id="frwords"></div>
      <div class="form" style="margin-top:8px"><label>Word or phrase<input type="text" id="frwt" maxlength="80" placeholder="A base, plant or landmark"></label>
        <label>What it is<select id="frwk">${FM.word_kinds.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></label>
        <label>Priority<select id="frwl">${RKL.map(([k, l]) => `<option value="${k}"${k === "high" ? " selected" : ""}>${l}</option>`).join("")}</select></label></div>
      <div class="row" style="margin-top:8px"><button type="button" id="frwadd">Add</button></div>
    </div>`;
}
function frWords(root = document) {
  const box = root.querySelector("#frwords"); if (!box) return;
  const kinds = Object.fromEntries(DS.meta.focus_meta.word_kinds);
  box.innerHTML = FRW.length ? `<div class="list">${FRW.map((w, i) => `<div class="li row"><span class="lt"><b>${esc(w.text)}</b> <span class="badge">${esc(kinds[w.kind] || w.kind)}</span></span><span class="spacer"></span>
      <select data-frwl="${i}" aria-label="Priority of ${esc(w.text)}">${RKL.map(([k, l]) => `<option value="${k}"${k === w.level ? " selected" : ""}>${l}</option>`).join("")}</select>
      <button type="button" class="ghost small" data-frwdel="${i}" aria-label="Remove ${esc(w.text)}">✕</button></div>`).join("")}</div>` : `<p class="small muted">None.</p>`;
  box.querySelectorAll("[data-frwl]").forEach(x => x.onchange = () => FRW[+x.dataset.frwl].level = x.value);
  box.querySelectorAll("[data-frwdel]").forEach(x => x.onclick = () => { FRW.splice(+x.dataset.frwdel, 1); frWords(root); });
}
// A dossier's own outlets: read for it alone, never for the briefs, pages or other dossiers.
let FOL = [];
function folList(root = document) {
  const box = root.querySelector("#folist"); if (!box) return;
  box.innerHTML = FOL.length ? `<div class="list">${FOL.map((o, i) => `<div class="li row"><span class="lt"><b>${esc(o.name)}</b> <span class="small muted">${esc(o.domain)}${o.feed ? " · feed" : ""}</span></span><span class="spacer"></span>
      <button type="button" class="ghost small" data-foldel="${i}" aria-label="Remove ${esc(o.name)}">✕</button></div>`).join("")}</div>` : `<p class="small muted">None.</p>`;
  box.querySelectorAll("[data-foldel]").forEach(x => x.onclick = () => { FOL.splice(+x.dataset.foldel, 1); folList(root); });
}
function folAdd(list) {
  const n = FOL.length;
  list.forEach(o => { if (!FOL.some(x => x.domain === o.domain)) FOL.push(o); });
  return FOL.length - n;
}
// What the focus searches turned up in the last three days that Piquet does not read, to tick and add.
async function discoverOutlets(focus, id, onAdd) {
  const b = $("#odb"), go = $("#odgo");
  if (!await askData("discover", {}, null, "Search")) return;
  b.innerHTML = `<p class="small muted">Searching.</p>`; go.disabled = true; $("#oddlg").showModal();
  try {
    const r = await post(`/api/dossiers/discover${id ? "?id=" + id : ""}`, { focus });
    b.innerHTML = r.outlets.length ? `<p class="small muted">${esc(r.terms.join(", "))}</p><div class="checks">${r.outlets.map((o, i) => `<label><input type="checkbox" data-odi="${i}"><span>${esc(o.name)} <span class="muted">${esc(o.domain)}</span><small>${plural(o.hits, "report")} · ${esc(o.example || "")}</small></span></label>`).join("")}</div>`
      : `<p>Nothing new turned up. Every outlet covering it is read already.</p>`;
    go.disabled = !r.outlets.length;
    go.onclick = () => { const pick = [...b.querySelectorAll("[data-odi]:checked")].map(x => ({ domain: r.outlets[+x.dataset.odi].domain, name: r.outlets[+x.dataset.odi].name }));
      $("#oddlg").close(); if (pick.length) onAdd(pick); };
  } catch (e) { b.innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
}
function bindFocus(ed) {
  const on = ed.querySelector('[name="f_on"]'); if (!on) return;
  on.onchange = () => ed.querySelector("#ffields").hidden = !on.checked;
  ed.querySelectorAll('[name="f_rank"]').forEach(r => r.onchange = () => ed.querySelector("#frank").hidden = ed.querySelector('[name="f_rank"]:checked').value !== "own");
  frWords(ed); folList(ed);
  const fst = ed.querySelector("#fpolst"); if (fst) fst.onchange = () => { const k = fst.value, box = ed.querySelector("#fpolw .chips"); fst.value = ""; if (!k || !box) return;
    const was = box.querySelector(`[name="f_polw"][value="${CSS.escape(k)}"]`); if (was) { was.checked = true; return; } box.insertAdjacentHTML("beforeend", tchip("f_polw", k, k, true)); };
  ed.querySelector("#foladd").onclick = () => {
    const t = ed.querySelector("#folt").value.trim(), host = t.replace(/^https?:\/\//i, "").replace(/^www\./i, "").split(/[/?#]/)[0].toLowerCase();
    if (!/^[a-z0-9.-]+\.[a-z]{2,}$/.test(host)) { toast("A site like example.com, or a feed's full address"); return; }
    folAdd([/^https?:\/\/[^/]+\/./i.test(t) ? { domain: host, name: host, feed: t } : { domain: host, name: host }]);
    ed.querySelector("#folt").value = ""; folList(ed); };
  ed.querySelector("#foldisc").onclick = () => discoverOutlets(readFocus(ed), curDossier().id, list => { folAdd(list); folList(ed); toast("Added. Save to keep them."); });
  ed.querySelector("#frwadd").onclick = () => { const t = ed.querySelector("#frwt").value.trim(); if (t.length < 2) return;
    FRW.push({ text: t, kind: ed.querySelector("#frwk").value, level: ed.querySelector("#frwl").value }); ed.querySelector("#frwt").value = ""; frWords(ed); };
}
function readFocus(ed) {
  const all = k => [...ed.querySelectorAll(`[name="${k}"]:checked`)].map(x => x.value), v = k => (ed.querySelector(`[name="${k}"]`) || {}).value || "";
  const rank = { topics: {}, zones: {}, regions: {}, words: FRW };
  ed.querySelectorAll("[data-frk]").forEach(x => rank[x.dataset.frk][x.dataset.k] = x.value);
  return { on: !!(ed.querySelector('[name="f_on"]') || {}).checked, religion: { faiths: all("f_faith"), scope: all("f_rscope") }, sports: { sports: all("f_sport"), scope: all("f_sscope") },
    leans: all("f_lean"), pol: { d: all("f_pold"), w: all("f_polw"), k: all("f_polk"), t: all("f_polt") }, topics: all("f_topic"), words: v("f_words").split(",").map(x => x.trim()).filter(Boolean), min_sources: +v("f_min") || 1,
    outlets: FOL, alert: !!(ed.querySelector('[name="f_alert"]') || {}).checked, rank_mode: (ed.querySelector('[name="f_rank"]:checked') || {}).value || "general", rank };
}
// The Push tab: every part of the message, with a live preview beside it.
function pushPane(d) {
  const M = DS.meta, PM = M.push_meta, L = d.format, P0 = L.push || {};
  const P = { ...PM.default, ...P0, prio: { ...PM.default.prio, ...(P0.prio || {}) } };
  const secs = [...P.sections, ...Object.keys(PM.sections).filter(k => !P.sections.includes(k))];
  const pr = (name, val) => `<select name="${name}">${M.priorities.map(x => `<option value="${x}"${x === val ? " selected" : ""}>${x === "auto" ? "Automatic" : x[0].toUpperCase() + x.slice(1)}</option>`).join("")}</select>`;
  return `<div class="pushgrid"><div>
    <h3 style="margin-top:0">Title</h3>
    <div class="form">
      <label>Heading<select name="heading"><option value="teletype"${L.heading === "teletype" ? " selected" : ""}>Teletype: O IMMEDIATE // POST-BRIEF // 091800 EDT OCT 26</option><option value="plain"${L.heading === "plain" ? " selected" : ""}>Plain: Post-brief</option><option value="custom"${L.heading === "custom" ? " selected" : ""}>My own</option></select></label>
      <label>My own heading<input type="text" name="custom" value="${esc(L.custom)}" maxlength="80" placeholder="{dossier} · {title} · {level}"></label></div>
    <p class="help">Heading words: <code>{app}</code> <code>{title}</code> <code>{level}</code> <code>{prosign}</code> <code>{dtg}</code> <code>{dossier}</code> <code>{count}</code>.</p>
    <h3>The brief push, top to bottom</h3>
    
    <div class="layrows" id="pushrows">${secs.map(k => `<div class="layrow" data-sec="${k}"><label><input type="checkbox" name="p_sec" value="${k}"${P.sections.includes(k) ? " checked" : ""}><span><b>${esc(PM.sections[k].label)}</b><small>${esc(PM.sections[k].about)}</small></span></label>
      <span class="spacer"></span><button type="button" class="small" data-pmv="-1" aria-label="Move ${esc(PM.sections[k].label)} up">↑</button><button type="button" class="small" data-pmv="1" aria-label="Move ${esc(PM.sections[k].label)} down">↓</button></div>`).join("")}</div>
    <div class="form" style="margin-top:10px">
      <label>Events in each zone<input type="number" name="p_per_zone" min="1" max="10" value="${P.per_zone}"></label>
      <label>Events in the whole push, BLUF included<input type="number" name="max_items" min="1" max="15" value="${L.max_items}"></label></div>
    <h3>Each event line shows</h3>
    <div class="form"><label>Precedence mark<select name="p_sign"><option value="prosign"${P.sign === "prosign" ? " selected" : ""}>Prosign: (O) for Immediate</option><option value="word"${P.sign === "word" ? " selected" : ""}>Word: [Immediate]</option><option value="none"${P.sign === "none" ? " selected" : ""}>None</option></select></label></div>
    <div class="checks">${dchk("p_flags", "1", P.flags !== false, "Flags", "Its countries' flags, before the headline and in alert titles")}${dchk("p_where", "1", P.where, "Where", "Its countries or region")}${dchk("p_age", "1", P.age, "Age", "Hours old when the brief was built")}
      ${dchk("p_source", "1", P.source, "Outlet", "Who reported it, and how many others")}${dchk("p_figures", "1", P.figures, "Figures", "Up to two numbers as reported")}
      ${dchk("p_counts", "1", P.counts, "BLUF counts", "How many events and how many above Routine")}${dchk("p_summary", "1", P.summary, "Big picture", "What the window was mostly about and where, home, and what is growing")}${dchk("p_hazards", "1", P.hazards, "Nearest hazard", "Under HOMEFRONT, unless the dossier is filtered")}</div>
    <h3>Single-event alerts show</h3>
    <div class="checks">${dchk("p_alert_why", "1", P.alert_why, "Why it alerted")}${dchk("p_alert_posted", "1", P.alert_posted, "Times", "When it was posted and first reported")}
      ${dchk("outlets", "1", L.outlets, "Outlets", "Who reported it")}${dchk("p_alert_gist", "1", P.alert_gist, "Summary", "A few sentences")}
      ${dchk("p_alert_figures", "1", P.alert_figures, "Figures", "Numbers as reported")}${dchk("basis", "1", L.basis, "Basis", "Why it got its precedence")}
      ${dchk("links", "1", L.links, "Links", "A link to read each story in the push. The attachment always links every article it lists")}</div>
    <h3>On the phone</h3>
    
    <div class="form">${Object.entries(PM.prio).map(([k, l]) => `<label>${esc(l)}<select data-prio="${k}">${M.priorities.map(x => `<option value="${x}"${x === P.prio[k] ? " selected" : ""}>${x === "auto" ? "Automatic" : x[0].toUpperCase() + x.slice(1)}</option>`).join("")}</select></label>`).join("")}
      <label>Anything set to Automatic${pr("priority", L.priority)}</label></div>
    <div class="checks">${dchk("markdown", "1", L.markdown, "Markdown formatting", "Bold headings and tidy links in the ntfy app")}
${dchk("p_click", "1", P.click, "Tap opens the story", "Off: tapping only opens the push")}
      ${dchk("skip_empty", "1", L.skip_empty, "Skip briefs with nothing that passes the filter")}</div>
    <div class="form" style="margin-top:10px"><label>ntfy server<input type="url" name="server" value="${esc(d.server)}"></label></div>
    <p class="help">Changing the server issues new topics.</p>
  </div>
  <aside class="pushprev"><h3 style="margin-top:0">Live preview</h3><div id="pushprev"><p class="small muted">Change anything to see it here.</p></div></aside></div>`;
}
let pushT;
function bindPush(ed) {
  const box = ed.querySelector("#pushrows"); if (!box) return;
  box.addEventListener("click", e => {
    const b = e.target.closest("[data-pmv]"); if (!b) return;
    const row = b.closest(".layrow"), sib = +b.dataset.pmv < 0 ? row.previousElementSibling : row.nextElementSibling;
    if (!sib) return; +b.dataset.pmv < 0 ? sib.before(row) : sib.after(row); b.focus(); livePush();
  });
  const pane = ed.querySelector('[data-pane="Push"]');
  pane.addEventListener("input", livePush); pane.addEventListener("change", livePush);
}
function livePush(wait = 400) {
  clearTimeout(pushT);
  pushT = setTimeout(async () => {
    const box = $("#pushprev"); if (!box) return;
    const d = curDossier();
    try {
      const p = await post(`/api/dossiers/preview${d.id ? "?id=" + d.id : ""}`, readDossier());
      const card = (t, b) => `<div class="pn"><img src="/favicon.svg" alt=""><b>${esc(t)}</b><pre>${esc(b)}</pre></div>`;
      box.innerHTML = `<p class="small muted" style="margin:0 0 6px">The latest brief</p><div class="phone">${card(p.title, p.body)}</div>
        ${p.alert ? `<p class="small muted" style="margin:12px 0 6px">An alert</p><div class="phone">${card(p.alert.title, p.alert.body)}</div>` : ""}
        <p class="help">${p.chars ? `${n(p.chars)} characters${p.markdown ? ", Markdown" : ""}.` : ""} Not saved until you press Save.</p>`;
    } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
  }, typeof wait === "number" ? wait : 400);
}
/* Quick setup: what it is for, how it reads, and a name. Three steps, then the code to scan. Every
   choice can be changed later in the full editor. */
const QS = { step: 0, recipe: "briefs", look: "standard", attach: "text", name: "", quiet: "", words: "", regions: [], groups: [], faiths: [] };
function quickSetup() {
  Object.assign(QS, { step: 0, recipe: "briefs", look: "standard", attach: "text", name: "", quiet: "", words: "", regions: [], groups: [], faiths: [] });
  qsShow(); $("#qsdlg").showModal();
}
function qsRead() {
  const b = $("#qsb"), v = k => (b.querySelector(`[name="${k}"]`) || {}).value, all = k => [...b.querySelectorAll(`[name="${k}"]:checked`)].map(x => x.value);
  if (QS.step === 0) { QS.recipe = (b.querySelector('[name="qs_recipe"]:checked') || {}).value || QS.recipe;
    if (QS.recipe === "beat") { QS.words = v("qs_words") || ""; QS.regions = all("qs_regions"); QS.groups = all("qs_groups"); }
    if (QS.recipe === "faith") { QS.faiths = all("qs_faiths"); if (!QS.faiths.length) { $("#qsmsg").textContent = "Pick the faith it follows."; return false; } } }
  if (QS.step === 1) { QS.look = (b.querySelector('[name="qs_look"]:checked') || {}).value || QS.look; QS.attach = (b.querySelector('[name="qs_attach"]:checked') || {}).value || QS.attach; }
  if (QS.step === 2) { QS.name = (v("qs_name") || "").trim(); QS.quiet = (v("qs_quiet") || "").trim(); }
}
function qsShow() {
  const M = DS.meta, b = $("#qsb"), card = (name, k, x, on) => `<label class="laycard"><input type="radio" name="${name}" value="${k}"${on ? " checked" : ""}><span><b>${esc(x.label)}</b><small>${esc(x.about)}</small></span></label>`;
  $("#qsdots").innerHTML = [0, 1, 2].map(i => `<i class="${i === QS.step ? "on" : ""}"></i>`).join("");
  $("#qsh").textContent = ["What is this dossier for?", "How should pushes read?", "Name it"][QS.step];
  if (QS.step === 0) b.innerHTML = `<p class="help" style="margin-top:0">A dossier is one ntfy subscription: one phone, one person or one beat. Pick a starting point; everything can be changed later.</p>
      <div class="laypick">${Object.entries(M.recipes).map(([k, x]) => card("qs_recipe", k, x, QS.recipe === k)).join("")}</div>
      <div id="qsbeat"${QS.recipe === "beat" ? "" : " hidden"}><h3>Your beat</h3>
        <div class="form"><label>Events naming any of these words<input type="text" name="qs_words" value="${esc(QS.words)}" placeholder="Ukraine, Taiwan, ransomware"></label></div>
        <h3>Regions</h3><div class="checks">${M.regions.map(r => dchk("qs_regions", r, QS.regions.includes(r), esc(r))).join("")}</div>
        <h3>Groups</h3><div class="checks">${(M.groups || []).map(g => dchk("qs_groups", g.id, QS.groups.includes(g.id), esc(g.name))).join("")}</div></div>
      <div id="qsfaith"${QS.recipe === "faith" ? "" : " hidden"}><h3>Which faith</h3><div class="checks">${Object.entries((M.focus_meta || {}).faiths || {}).map(([k, t]) => dchk("qs_faiths", k, QS.faiths.includes(k), esc(t))).join("")}</div></div>
      ${QS.recipe === "local" && !M.ao ? `<p class="help">My area needs your city or state under Settings, Location and AO.</p>` : ""}`;
  else if (QS.step === 1) b.innerHTML = `<div class="laypick">${Object.entries(M.looks).map(([k, x]) => card("qs_look", k, x, QS.look === k)).join("")}</div>
      <h3>The full brief, attached</h3><div class="checks">${[["text", "Text file", "Small, opens anywhere"], ["pdf", "PDF", M.pdf_ok ? "Formatted, with tappable links" : "Needs Chrome on this machine, so the text file goes until it is installed"], ["none", "Nothing", "Only the push"]].map(([k, t, sub]) =>
        `<label><input type="radio" name="qs_attach" value="${k}"${QS.attach === k ? " checked" : ""}><span>${t}<small>${sub}</small></span></label>`).join("")}</div>
      <p class="help">The Push tab in the full editor sets every part of the message: what each line shows, the order of the parts, how many events, and how loudly each kind arrives.</p>`;
  else b.innerHTML = `<div class="form"><label>Name<input type="text" name="qs_name" maxlength="40" value="${esc(QS.name || (QS.recipe === "faith" && QS.faiths.length ? QS.faiths.slice(0, 2).map(k => ((M.focus_meta || {}).faiths || {})[k] || k).join(" and ") : M.recipes[QS.recipe].label))}" placeholder="Morning desk, Dad's phone, Ukraine watch"></label>
      <label>Quiet hours for alerts (optional)<input type="text" name="qs_quiet" value="${esc(QS.quiet)}" placeholder="22:00-06:00"></label></div>
      <p class="help">Create issues a private topic for it and shows the code to scan with the ntfy app. Sealing, filters and the rest are in the full editor.</p>`;
  $("#qsback").disabled = QS.step === 0;
  $("#qsnext").textContent = QS.step === 2 ? "Create dossier" : "Next";
  $("#qsmsg").textContent = "";
  b.querySelectorAll('[name="qs_recipe"]').forEach(r => r.onchange = () => { QS.recipe = r.value; $("#qsbeat").hidden = r.value !== "beat"; $("#qsfaith").hidden = r.value !== "faith"; });
  b.querySelectorAll('[name="qs_attach"]').forEach(r => r.onchange = () => { if (r.value === "pdf" && !M.pdf_ok) chromePrompt({ sites: [], installed: false, install: "sudo apt install chromium", title: "PDFs need Chrome",
    what: "Piquet prints the PDF brief with headless Chrome or Chromium on this machine. Until it is installed, this dossier gets the text file instead." }); });
}
$("#qsback").onclick = () => { qsRead(); QS.step = Math.max(0, QS.step - 1); qsShow(); };
$("#qsnext").onclick = async () => {
  if (qsRead() === false) return;
  if (QS.step < 2) { QS.step++; qsShow(); return; }
  $("#qsnext").disabled = true; $("#qsmsg").textContent = "Issuing a unique topic. A few seconds.";
  try {
    const r = await post("/api/dossiers/quick", { recipe: QS.recipe, look: QS.look, attach: QS.attach, name: QS.name, quiet: QS.quiet, words: QS.words, regions: QS.regions, groups: QS.groups, faiths: QS.faiths });
    $("#qsdlg").close(); DS.tab = QS.recipe === "focus" ? "Focus" : "Subscribe"; await loadDossiers(r.dossier.id); poll();
    toast(QS.recipe === "focus" ? `${r.dossier.name} created. Pick what it follows, then Save. Its code is on the Subscribe tab.` : `${r.dossier.name} created. Scan the code to subscribe.`);
  } catch (e) { $("#qsmsg").textContent = e.message; }
  $("#qsnext").disabled = false;
};
$("#qsfull").onclick = () => { $("#qsdlg").close(); DS.draft = BLANK(); DS.sel = "new"; DS.tab = "Content"; DS.view = "edit"; renderDossiers(); };
function readDossier() {
  const ed = $("#dsed"), v = k => (ed.querySelector(`[name="${k}"]`) || {}).value || "", on = k => !!(ed.querySelector(`[name="${k}"]`) || {}).checked;
  const all = k => [...ed.querySelectorAll(`[name="${k}"]:checked`)].map(x => x.value);
  const d = curDossier(), pick = (ed.querySelector('[name="attach_pick"]:checked') || {}).value || "text";
  const b = { name: v("name").trim() || "Dossier", server: v("server").trim(), quiet: v("quiet").trim(),
    sends: { briefs: all("briefs"), alert_levels: all("alert_levels"), local: on("local"), modules: all("modules"), handoff: on("handoff"), handoff_enc: on("handoff_enc"), update: on("update"), social: on("social"), sc: on("sc"), requests: on("requests"), tripwire: on("tripwire") },
    filter: { words: v("words").split(",").map(x => x.trim()).filter(Boolean), regions: all("regions"), groups: all("groups"), min_sources: +v("min_sources") || 1, min_level: v("min_level") || "ROUTINE", tripwire_km: +v("tripwire_km") || 50, fresh_hours: +v("fresh_hours") || 6, trip_layers: all("trip_layers") },
    format: { heading: v("heading"), custom: v("custom"), max_items: +v("max_items") || 6, priority: v("priority"), attach_as: pick === "pdf" ? "pdf" : "text", attach: pick !== "none",
      links: on("links"), outlets: on("outlets"), basis: on("basis"), markdown: on("markdown"), control_page: on("control_page"), offer: on("offer"), skip_empty: on("skip_empty"), runon: on("runon"),
      layout: readLayout(ed),
      push: { sections: [...ed.querySelectorAll('#pushrows [name="p_sec"]:checked')].map(x => x.value), per_zone: +v("p_per_zone") || 3, sign: v("p_sign") || "prosign",
        where: on("p_where"), age: on("p_age"), source: on("p_source"), figures: on("p_figures"), counts: on("p_counts"), summary: on("p_summary"), flags: on("p_flags"), hazards: on("p_hazards"),
        alert_why: on("p_alert_why"), alert_posted: on("p_alert_posted"), alert_gist: on("p_alert_gist"), alert_figures: on("p_alert_figures"), click: on("p_click"),
        prio: Object.fromEntries([...ed.querySelectorAll("[data-prio]")].map(x => [x.dataset.prio, x.value])) } }, focus: readFocus(ed), tear: tearRead(), sched: schedRead(ed), route: { own: on("route_own"), to: all("route_to") },
    dest: { ntfy: on("dest_ntfy"), chats: all("dest_chat") } };
  const encOn = on("enc_on"), parts = { key: v("enc_key").trim(), value: v("enc_value").trim(), phrase: v("enc_phrase") };
  b.encrypt = !encOn ? { on: false } : (parts.key || parts.value || parts.phrase || !d.encrypt.on) ? { on: true, ...parts } : { on: true };
  return b;
}
// A dossier with its own focus has nothing for the general picture's sections, and its picks in their
// place; one without has no picks. As the server lays it out (focus_layout).
const GENERAL_SECS = ["war", "groups", "cip", "wire", "shows", "radio", "kev"];
function focusSecs(secs, preset) {
  const F = (curDossier() || {}).focus || {};
  if (!F.on) return secs.filter(k => k !== "picks" && k !== "today");
  const out = secs.filter(k => !GENERAL_SECS.includes(k) || (["shows", "radio"].includes(k) && !preset));
  if (preset && !out.includes("picks")) out.splice(out[0] === "front" || out[0] === "bluf" ? 1 : 0, 0, "picks");
  const faith = ((F.religion || {}).faiths || []).length;
  if (preset && faith && !out.includes("today")) out.splice(out.indexOf("picks"), 0, "today");
  if (!faith) return out.filter(k => k !== "today");
  return out;
}
// The full brief's layout: a preset, or the dossier's own sections, order, detail and pages.
function layoutPicker(LY) {
  const LM = DS.meta.layouts, P = LM.presets, cur = LY.preset === "custom" ? LY : (P[LY.preset] || P.standard);
  const card = (k, p) => `<label class="laycard"><input type="radio" name="lay_preset" value="${k}"${LY.preset === k ? " checked" : ""}><span><b>${esc(p.label)}</b><small>${esc(p.about)}</small>
      ${p.sections ? `<span class="laymini">${focusSecs(p.sections, true).map(s => `<i>${esc(LM.sections[s].label)}</i>`).join("")}</span><small class="faint">${esc(LM.pages[p.page])} · ${esc(p.detail)} · ${p.sources} other outlet${p.sources === 1 ? "" : "s"} · ${esc(p.breaks)}</small>` : ""}</span></label>`;
  const opts = (obj, v) => Object.entries(obj).map(([k, t]) => `<option value="${k}"${k === v ? " selected" : ""}>${esc(t)}</option>`).join("");
  return `<h3>Full brief layout</h3>
    <div class="laypick">${Object.entries(P).map(([k, p]) => card(k, p)).join("")}${card("custom", { label: "Custom", about: "Your own sections, order and detail, set below." })}</div>
    ${coverRow(LY)}
    <textarea name="lay_state" hidden>${esc(JSON.stringify({ desk: LY.desk || "", plan: LY.plan || null, tones: LY.tones || {}, tear: LY.tear === undefined ? null : LY.tear, tear_off: LY.tear_off || [], articles: LY.articles || [], mast: LY.mast || {}, sign: LY.sign || {}, affs: LY.affs || [], logo: LY.logo || "", extra: LY.extra || [], sig: LY.sig || {} }))}</textarea>
    <dialog class="laycustom" id="laystudio" aria-label="Layout studio"><div class="ls">
      <div class="ls-l">
        <div class="dlg-h"><h2>Layout studio</h2><span class="spacer"></span><button type="button" class="primary" id="lsdone">Done</button></div>
        <div class="edtabs ls3" id="lstabs"><button type="button" data-lsp="page" class="on">Pages</button><button type="button" data-lsp="cover">Covers</button><button type="button" data-lsp="secs">Sections</button></div>
        <div class="dlg-b lsnoscroll">
          <div data-lspane="page"><div class="form ls-top">
            <label>Page size<select name="lay_page">${opts(LM.pages, cur.page)}</select></label>
            <label>Each event shows<select name="lay_detail">${Object.entries(LM.details).map(([k, t]) => `<option value="${k}"${k === cur.detail ? " selected" : ""} title="${esc(t)}">${esc(k[0].toUpperCase() + k.slice(1))}</option>`).join("")}</select></label>
            <label>Other outlets per event<input type="number" name="lay_sources" min="0" max="8" value="${cur.sources}"></label>
            <label>Page breaks<select name="lay_breaks">${Object.entries(LM.breaks).map(([k, t]) => `<option value="${k}"${k === cur.breaks ? " selected" : ""} title="${esc(t)}">${esc(k[0].toUpperCase() + k.slice(1))}</option>`).join("")}</select></label>
            <label>Order<select name="lay_order">${opts(LM.orders, cur.order)}</select></label>
</div></div>
          <div data-lspane="cover" hidden>${coverRow(LY, true)}</div>
          <div data-lspane="secs" hidden><div class="layrows" id="layrows">${layRows(focusSecs(cur.sections, LY.preset !== "custom"), cur.modes, cur.sizes, cur.views, cur.joins, cur.alone)}</div><div class="edpager"><button type="button" id="lsrowb">Back</button><span class="small muted" id="lsrown"></span><button type="button" id="lsrown2">Next</button></div></div>
        </div>
      </div>
      <div class="ls-r">
        <div class="ls-bar"><button type="button" id="lsback">Back</button><b class="edwhere" id="lswhere"></b><button type="button" id="lsnext">Next</button><div class="seg" id="lsas"><button type="button" data-as="html" class="on">Pages</button><button type="button" data-as="text">Text file</button></div><span class="small muted" id="lsmsg"></span><span class="spacer"></span><span class="small muted" id="lssize"></span><button type="button" class="ghost" id="lspdf">Open PDF</button></div>
        <iframe id="lsframe" title="Attachment preview" sandbox="allow-scripts"></iframe>
      </div>
    </div></dialog>
    <div class="row" style="margin-top:10px"><button type="button" id="dsstudio" class="primary">Attachment layout</button><button type="button" id="dsread">Read attachment</button><button type="button" id="dsnext">Preview next issue</button><button type="button" id="dsedit" class="primary">Editorial mode</button><button type="button" id="dssend">Send editorial</button><button type="button" id="dspost">Post</button><select id="dsusel" aria-label="My layouts"><option value="">My layouts</option></select><button type="button" id="dsuse">Use on editorial</button><input id="dslname" placeholder="Name this layout" aria-label="Name this layout"><button type="button" id="dslsave">Save layout</button><button type="button" id="dspdf">Preview attachment PDF</button><button type="button" id="dstxtf">Preview text file</button><button type="button" id="dsctlf" title="The reply to the Control page button, as this dossier's phone gets it">Preview control page</button><span class="small muted" id="dslaymsg">Uses the latest brief and the choices on screen.</span></div>`;
}
// The covers go with any layout, so these fields read the same in every place they are shown.
function coverRow(LY, more) {
  const LM = DS.meta.layouts, cv = LY.cover === true ? "map" : LY.cover || "", F = { mode: "", ...LM.foot_default, ...(LY.foot || {}) };
  const sel = (name, obj, v, label) => `<label class="small">${label}<select name="${name}"><option value="">None</option>${Object.entries(obj).map(([k, t]) => `<option value="${k}"${k === v ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const box = (name, on, label) => `<label class="small lc"><input type="checkbox" name="${name}"${on ? " checked" : ""}> ${label}</label>`;
  return `<div class="laycovers">${sel("lay_cover", LM.covers, cv, "Cover")}${sel("lay_back", LM.backs, LY.back || "", "Back cover")}
    ${box("lay_cover_toc", LY.cover_toc, "Contents on the cover")}${box("lay_cover_about", LY.cover_about, "About on the cover")}${box("lay_back_even", LY.back_even, "Back cover on an even page")}
    ${more ? `<label class="small lw">About<textarea name="lay_blurb" rows="3">${esc(LY.blurb || "")}</textarea></label>
      <label class="small">Footer<select name="lay_foot_mode">${Object.entries(LM.foot_modes).map(([k, t]) => `<option value="${k}"${k === F.mode ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
      <label class="small">Left<input name="lay_foot_left" value="${esc(F.left)}"></label><label class="small">Centre<input name="lay_foot_centre" value="${esc(F.centre)}"></label><label class="small">Right<input name="lay_foot_right" value="${esc(F.right)}"></label>
      <label class="small lw">Second line<input name="lay_foot_line" value="${esc(F.line)}"></label>
      <small class="muted lw">{title} {dtg} {date} {edition} {vol} {no} {dossier} {built} {page} {pages} {end}</small>` : ""}</div>`;
}
function layRows(on, modes = {}, sizes = {}, views = {}, joins = [], alone = []) {
  const LM = DS.meta.layouts, S = LM.sections, M = LM.modes, keys = focusSecs([...on, ...Object.keys(S).filter(k => !on.includes(k) && k !== "desk")]);
  const pick = (name, k, obj, v, what) => `<select name="${name}" data-k="${k}" aria-label="${esc(S[k].label)}: ${what}">${Object.entries(obj).map(([m, l]) => `<option value="${m}"${(v || "auto") === m ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  return keys.map(k => `<div class="layrow" data-sec="${k}"><label class="ln" title="${esc(S[k].about)}"><input type="checkbox" name="lay_sec" value="${k}"${on.includes(k) ? " checked" : ""}><span><b>${esc(S[k].label)}</b></span></label>
    <span class="spacer"></span><label class="lj"><input type="checkbox" name="lay_join" value="${k}"${joins.includes(k) ? " checked" : ""}>Same page as above</label><label class="lj la"><input type="checkbox" name="lay_alone" value="${k}"${alone.includes(k) ? " checked" : ""}>Own pages</label>
    <span class="lo">${pick("lay_size", k, LM.sizes || {}, sizes[k], "size")}${pick("lay_view", k, LM.views || {}, views[k], "list or columns")}${pick("lay_mode", k, M, modes[k] || "regular", "detail")}<button type="button" class="small" data-mv="-1" aria-label="Move ${esc(S[k].label)} up">↑</button><button type="button" class="small" data-mv="1" aria-label="Move ${esc(S[k].label)} down">↓</button></span></div>`).join("");
}
function readLayout(ed) {
  const pick = (ed.querySelector('[name="lay_preset"]:checked') || {}).value || "standard";
  const v = k => (ed.querySelector(`[name="${k}"]`) || {}).value, on = k => !!(ed.querySelector(`[name="${k}"]`) || {}).checked;
  const finish = { cover: v("lay_cover") || "", back: v("lay_back") || "", cover_toc: on("lay_cover_toc"), cover_about: on("lay_cover_about"), back_even: on("lay_back_even"),
    blurb: v("lay_blurb") || "", ...JSON.parse(v("lay_state") || "{}"),
    foot: { mode: v("lay_foot_mode") || "", left: v("lay_foot_left") ?? "", centre: v("lay_foot_centre") ?? "", right: v("lay_foot_right") ?? "", line: v("lay_foot_line") ?? "" } };
  if (pick !== "custom") return { preset: pick, ...finish };
  return { preset: "custom", ...finish, sections: [...ed.querySelectorAll('#layrows [name="lay_sec"]:checked')].map(x => x.value),
    page: v("lay_page"), detail: v("lay_detail"), sources: +v("lay_sources") || 0, breaks: v("lay_breaks"), order: v("lay_order"),
    modes: Object.fromEntries([...ed.querySelectorAll('#layrows [name="lay_mode"]')].filter(x => x.value !== "regular").map(x => [x.dataset.k, x.value])),
    joins: [...ed.querySelectorAll('#layrows [name="lay_join"]:checked')].map(x => x.value),
    alone: [...ed.querySelectorAll('#layrows [name="lay_alone"]:checked')].map(x => x.value),
    sizes: Object.fromEntries([...ed.querySelectorAll('#layrows [name="lay_size"]')].filter(x => x.value !== "auto").map(x => [x.dataset.k, x.value])),
    views: Object.fromEntries([...ed.querySelectorAll('#layrows [name="lay_view"]')].filter(x => x.value !== "auto").map(x => [x.dataset.k, x.value])) };
}
function bindLayout(ed, d) {
  const box = ed.querySelector(".laycustom"); if (!box) return;
  const toCustom = () => { const c = ed.querySelector('[name="lay_preset"][value="custom"]'); if (c) c.checked = true; };
  const studio = () => { if (!box.open) box.showModal(); lsRows(); live(); };
  let rowAt = 0;
  // The sections a few at a time, as many as the panel holds.
  const lsRows = () => { const rows = [...box.querySelectorAll("#layrows .layrow")]; if (!rows.length) return; rows.forEach(r => { r.hidden = false; });
    const room = (box.querySelector(".lsnoscroll").clientHeight || 600) - 76, at = []; let used = 0, group = 0;
    rows.forEach(r => { const h = r.offsetHeight + 2; if (used && used + h > room) { group++; used = 0; } used += h; at.push(group); });
    const n = group + 1; rowAt = Math.max(0, Math.min(rowAt, n - 1)); rows.forEach((r, i) => { r.hidden = at[i] !== rowAt; });
    $("#lsrown").textContent = `${rowAt + 1} of ${n}`; $("#lsrowb").disabled = !rowAt; $("#lsrown2").disabled = rowAt >= n - 1; };
  $("#lsrowb").onclick = () => { rowAt--; lsRows(); }; $("#lsrown2").onclick = () => { rowAt++; lsRows(); };
  $("#lstabs").onclick = e => { const k = e.target.dataset.lsp; if (!k) return; box.querySelectorAll("[data-lsp]").forEach(x => x.classList.toggle("on", x === e.target)); box.querySelectorAll("[data-lspane]").forEach(x => { x.hidden = x.dataset.lspane !== k; }); lsRows(); };
  // One page at a time: the frame says where it is, and the place is kept when the pages are drawn again.
  let lsAt = 0, lsWant = null;
  if (window.__lsMsg) window.removeEventListener("message", window.__lsMsg);
  window.__lsMsg = e => { if (e.source !== $("#lsframe").contentWindow || !e.data || e.data.t !== "page") return; const m = e.data; lsAt = m.i; $("#lswhere").textContent = `${m.i + 1} of ${m.n}`; $("#lsback").disabled = !m.i; $("#lsnext").disabled = m.i >= m.n - 1;
    if (lsWant) { const w = lsWant; lsWant = null; e.source.postMessage({ ed: 1, at: w }, "*"); } };
  window.addEventListener("message", window.__lsMsg);
  $("#lsback").onclick = () => $("#lsframe").contentWindow.postMessage({ ed: 1, step: -1 }, "*"); $("#lsnext").onclick = () => $("#lsframe").contentWindow.postMessage({ ed: 1, step: 1 }, "*");
  ed.querySelectorAll('[name="lay_preset"]').forEach(r => r.onchange = () => {
    if (r.value === "custom") { studio(); return; }
    const p = DS.meta.layouts.presets[r.value];
    $("#layrows").innerHTML = layRows(focusSecs(p.sections, true));
    for (const k of ["page", "detail", "sources", "breaks", "order"]) { const el = ed.querySelector(`[name="lay_${k}"]`); if (el) el.value = p[k]; }
  });
  // The studio redraws the preview a moment after each change, and keeps only the newest.
  let as = "html", timer = 0, seq = 0;
  const live = () => { clearTimeout(timer); timer = setTimeout(async () => {
    const my = ++seq, msg = $("#lsmsg"); msg.textContent = "Updating…";
    try { const t = await (await fetchBlob(`/api/dossiers/attachment?as=${as}${d.id ? "&id=" + d.id : ""}`, readDossier())).text();
      if (my !== seq) return;
      lsWant = lsAt; $("#lsframe").srcdoc = as === "html" ? t : `<pre style="font:13px/1.45 ui-monospace,monospace;white-space:pre-wrap;margin:14px">${esc(t)}</pre>`;
      msg.textContent = "";
    } catch (e) { if (my === seq) msg.textContent = e.message; }
  }, 600); sized(); };
  // The attachment's size against what the dossier's ntfy takes, measured once the changes settle
  // (printing the PDF is slow), with a notice the moment it goes over.
  let stimer = 0, sseq = 0, over = false;
  const mb = n => `${(n / 1048576).toFixed(1)} MB`;
  const sized = () => { clearTimeout(stimer); stimer = setTimeout(async () => {
    const my = ++sseq, el = $("#lssize"); el.textContent = "Measuring…"; el.classList.remove("big");
    try { const r = await post(`/api/dossiers/attachsize${d.id ? "?id=" + d.id : ""}`, readDossier());
      if (my !== sseq) return;
      if (!r.attach) { el.textContent = "No attachment"; over = false; return; }
      const big = r.bytes > r.cap, kind = r.name.endsWith(".pdf") ? "PDF" : "Text file";
      el.textContent = `${kind} ${mb(r.bytes)} of ${mb(r.cap)}` + (r.left != null && r.left < r.bytes ? `, ${mb(r.left)} left on ntfy` : "");
      el.classList.toggle("big", big || (r.left != null && r.left < r.bytes));
      if (big && !over) toast(`${kind} is ${mb(r.bytes)}, over the ${mb(r.cap)} ntfy takes: it goes without pictures, or as the text file`);
      over = big;
    } catch (e) { if (my === sseq) el.textContent = ""; }
  }, 2500); };
  // Covers go with any layout, so changing one keeps the preset; the same field in each place stays alike.
  const COVER = ["lay_cover", "lay_back", "lay_cover_toc", "lay_cover_about", "lay_back_even", "lay_blurb", "lay_foot_mode", "lay_foot_left", "lay_foot_centre", "lay_foot_right", "lay_foot_line"];
  if (ed._cover) ed.removeEventListener("change", ed._cover);
  ed._cover = e => { if (!COVER.includes(e.target.name)) return;
    ed.querySelectorAll(`[name="${e.target.name}"]`).forEach(x => { x.checked = e.target.checked; x.value = e.target.value; });
    if (box.open) live(); };
  ed.addEventListener("change", ed._cover);
  box.addEventListener("change", e => { if (e.target.name && e.target.name.startsWith("lay_") && !COVER.includes(e.target.name)) { toCustom(); live(); } });
  box.addEventListener("input", e => { if (e.target.name === "lay_sources") live(); });
  box.addEventListener("click", e => {
    const t = e.target.closest("[data-as]");
    if (t) { as = t.dataset.as; box.querySelectorAll("[data-as]").forEach(x => x.classList.toggle("on", x === t)); live(); return; }
    const b = e.target.closest("[data-mv]"); if (!b) return;
    const row = b.closest(".layrow"), sib = +b.dataset.mv < 0 ? row.previousElementSibling : row.nextElementSibling;
    if (!sib) return;
    +b.dataset.mv < 0 ? sib.before(row) : sib.after(row); toCustom(); lsRows(); b.focus(); live();
  });
  $("#dsstudio").onclick = () => { toCustom(); studio(); };
  const host = dossierHost(ed, d);
  $("#dsedit").onclick = () => dossierEditorial(d, host).catch(e => toast(e.message));
  let others = [];
  const usel = saved => { const u = $("#dsusel"); if (u) u.innerHTML = `<option value="">My layouts</option>` + saved.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join("") + (others.length ? `<optgroup label="Another dossier's editorial">${others.map(x => `<option value="dossier:${x.id}">${esc(x.name)}</option>`).join("")}</optgroup>` : ""); };
  api("/api/layouts/state").then(r => { others = r.dossiers.filter(x => x.editorial && x.id !== d.id); usel(r.saved); }).catch(() => {});
  $("#dslsave").onclick = () => post("/api/layouts/save", { name: $("#dslname").value, layout: readLayout(ed) }).then(r => { usel(r.saved); $("#dslname").value = ""; toast("Layout saved"); }).catch(e => toast(e.message));
  $("#dsuse").onclick = () => { const id = $("#dsusel").value; if (!id) return; if (!d.id) return toast("Save the dossier first"); post("/api/layouts/use", { id, dossiers: [d.id] }).then(r => { if ((r.moved || []).includes(d.id)) host.put({ ...host.get(), plan: null }); toast("Layout on this dossier's editorial"); }).catch(e => toast(e.message)); };
  $("#dsread").onclick = () => readOpen(host.fetch);
  $("#dsnext").onclick = () => readOpen(as => fetchBlob(`/api/dossiers/next?as=${as}${d.id ? "&id=" + d.id : ""}`, readDossier()));
  $("#dssend").onclick = () => dossierPub(d, host).then(async p => { PB.d = PB.d || await api("/api/studio"); sendOpen(p); }).catch(e => toast(e.message));
  $("#dspost").onclick = () => dossierPub(d, host).then(p => postOpen({ pub: p.id })).catch(e => toast(e.message));
  $("#lspdf").onclick = () => open("pdf");
  $("#lsdone").onclick = () => box.close();
  const open = async (as, what = "attachment") => {
    const w = window.open("", "_blank"), msg = $("#dslaymsg");
    msg.textContent = as === "pdf" ? "Printing the PDF" : "Building the text file";
    try { const blob = await fetchBlob(`/api/dossiers/${what}?as=${as}${d.id ? "&id=" + d.id : ""}`, readDossier());
      const u = URL.createObjectURL(blob); if (w) w.location = u; else location.href = u; msg.textContent = "Opened in a new tab.";
    } catch (e) { if (w) w.close(); msg.textContent = e.message; }
  };
  $("#dspdf").onclick = () => open("pdf"); $("#dstxtf").onclick = () => open("text"); $("#dsctlf").onclick = () => open("pdf", "controls");
}
async function fetchBlob(path, body) {
  const r = await fetch(path, { method: body ? "POST" : "GET", headers: { "X-Piquet": "1", ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) { let e = `${r.status}`; try { e = (await r.json()).error || e; } catch (_) {} throw new Error(e); }
  return r.blob();
}
function stashDraft() { if (DS.sel !== "new" || !$("#dsed")) return; const b = readDossier(); DS.draft = { ...DS.draft, ...b, encrypt: { on: b.encrypt.on, fp: "" } }; }
async function preview() {
  const box = $("#dsprev"); if (!box) return;
  const d = curDossier();
  try {
    const p = await post(`/api/dossiers/preview${d.id ? "?id=" + d.id : ""}`, readDossier());
    const card = (t, b) => `<div class="pn"><img src="/favicon.svg" alt=""><b>${esc(t)}</b><pre>${esc(b)}</pre></div>`;
    box.innerHTML = `<div class="row" style="align-items:flex-start;gap:16px"><div class="phone">${card(p.title, p.body)}</div>
      ${p.sealed ? `<div class="phone" title="What ntfy and the phone actually receive">${card(p.sealed_title, p.sealed)}</div>` : ""}</div>
      <p class="help">${p.chars ? `${n(p.chars)} characters${p.markdown ? ", Markdown" : ""}${p.attach ? `, full brief attached as a ${p.attach === true ? "text file" : p.attach} in the ${esc(p.layout || "Standard")} layout` : ""}.` : ""}${p.sealed ? " Right: what actually travels. Left: what the decoder shows." : ""}</p>
      ${d.id ? `<div id="dsenc">${loaderHtml()}</div>` : ""}`;
    if (d.id) dsEncPreview(d.id);
  } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
}
// The PROSE pages this dossier's handoffs carry when "PROSE pages with handoffs" is ticked (off by default).
async function dsEncPreview(id) {
  const box = $("#dsenc"); if (!box) return;
  const d = curDossier();
  let v; try { v = await api(`/api/dossiers/encpages?id=${encodeURIComponent(id)}`); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const img = p => p.owner ? `/api/encyclopedia/page?theater=${encodeURIComponent(p.owner)}&id=${encodeURIComponent(p.eid)}&key=${encodeURIComponent(p.key)}` : `/api/library/page?id=${encodeURIComponent(p.id)}`;
  box.innerHTML = `<h3>PROSE pages</h3><p class="small muted">${esc(v.subject)} · ${n(v.pages.length)} page${v.pages.length === 1 ? "" : "s"} · ${d.sends && d.sends.handoff_enc ? "go with its handoffs" : "not sent: PROSE pages with handoffs is off"}</p>
    ${v.pages.length ? `<div class="row small"><a class="small" href="/api/dossiers/encpages/pdf?id=${encodeURIComponent(id)}" target="_blank" rel="noopener">Open as PDF</a>
      ${accCan("editorial") ? `<button type="button" class="small" id="dsencadd">Add to its editorial</button>` : ""}<span class="small muted" id="dsencmsg"></span></div>
    <div class="libgrid">${v.pages.map(p => `<figure class="libpg"><a href="${img(p)}" target="_blank" rel="noopener"><img src="${img(p)}" alt="" loading="lazy"></a>
      <figcaption><b>${esc(p.title)}</b> <span class="muted">${esc(p.entry)} · ${esc(p.why)}</span></figcaption></figure>`).join("")}</div>` : `<p class="small muted">No PROSE pages match it yet.</p>`}`;
  const b = $("#dsencadd");
  if (b) b.onclick = async () => { b.disabled = true;
    try { const r = await post(`/api/dossiers/encpages/add?id=${encodeURIComponent(id)}`, {}); $("#dsencmsg").textContent = `${r.added} pages added to ${r.pub.name}`; }
    catch (e) { $("#dsencmsg").textContent = e.message; b.disabled = false; } };
}
// force: over a newer copy saved elsewhere (Keep mine, edit.js). A failure stays on the save state with Retry.
async function saveDossier(force = false) {
  const d = curDossier(), b = readDossier(), msg = $("#dssave_msg");
  if (d.id) { b.v = d.v || 0; if (force) b.force = true; }
  if (JSON.stringify(b.focus || {}) !== JSON.stringify(d.focus || {}) && addedPicks(d.focus || {}, b.focus || {}) &&
      !await askData("focus", d.id ? { id: d.id } : {}, b, "Save")) return;
  if (b.encrypt.on && b.encrypt.phrase !== undefined && !(b.encrypt.key && b.encrypt.value && b.encrypt.phrase)) {
    DS.tab = "Seal"; renderEditor(d); toast("Sealing needs a key, a value and a phrase"); return; }
  msg.textContent = d.id ? "" : "Issuing a unique topic. A few seconds.";
  $("#dssave").disabled = true; if (DS.ed) DS.ed.saving();
  try {
    const r = await post(`/api/dossiers/save${d.id ? "?id=" + d.id : ""}`, b);
    if (DS.ed) DS.ed.saved();
    DS.draft = null;
    if (!d.id) DS.tab = "Subscribe";
    await loadDossiers(r.dossier.id); poll();
    toast(d.id ? "Dossier saved" : "Dossier created. Scan the code to subscribe.");
    if (r.cipher) showCipher(r.cipher, true);
    else if (r.chrome) chromePrompt(r.chrome);
    // The step after a focus is first picked: outlets that cover it, for it alone.
    const F0 = d.focus || {}, F1 = r.dossier.focus || {}, picked = F => !!((F.religion || {}).faiths || []).length || !!((F.sports || {}).sports || []).length || !!(F.leans || []).length || !!(F.words || []).length;
    if (!r.cipher && F1.on && picked(F1) && !(F0.on && picked(F0)) && !(F1.outlets || []).length)
      discoverOutlets(F1, r.dossier.id, list => { folAdd(list); saveDossier(); });
  } catch (e) { msg.textContent = ""; $("#dssave").disabled = false; if (DS.ed) DS.ed.failed(e); else msg.textContent = e.message; }
}
function showCipher(c, fresh) {
  $("#cipb").innerHTML = `${fresh ? `<p><b>Write this down now</b> and keep it somewhere safe, apart from the phone if you can. Anyone with it and the topic can read this dossier.</p>` : ""}
    <div class="form"><label>Key<div class="keyline"><code>${esc(c.key)}</code></div></label><label>Value<div class="keyline"><code>${esc(c.value)}</code></div></label>
      <label style="grid-column:1/-1">Phrase<div class="keyline"><code>${esc(c.phrase)}</code></div></label></div>
    <h3>Cipher</h3><div class="keyline"><code>${esc(c.cipher)}</code><button type="button" class="small" data-ccopy="${esc(c.cipher)}">Copy</button></div>
    <p class="help">Fingerprint <b>${esc(c.fp)}</b> appears in the title of every sealed push from this dossier, so you know which cipher opens it.</p>
    <h3>Opening a sealed push</h3>
    <ol class="small" style="padding-left:20px"><li>Long-press the push in ntfy and Copy.</li><li>Tap <b>Open decoder</b> on the push, or open <a href="/decode" target="_blank" rel="noopener">the decoder</a> (<a href="/decode?dl=1">download it</a> to use with no connection to Piquet).</li><li>Paste, enter the key, value and phrase, and Open. Tick Remember to keep them on that phone.</li></ol>
    <h3>Or with OpenSSL on any computer</h3><div class="keyline"><code style="font-size:12px">${esc(c.openssl)}</code><button type="button" class="small" data-ccopy="${esc(c.openssl)}">Copy</button></div>
    <p class="help">${esc(c.algorithm)}.</p>`;
  $$("#cipb [data-ccopy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.ccopy); toast("Copied"); } catch (_) { toast("Select and copy it by hand"); } });
  $("#cipdlg").showModal();
}

// The host's own push to the dossiers picked. Nothing is picked to start with: the host chooses.
function dossierMessage() {
  const live = DS.list.filter(x => x.active && x.topic), off = DS.list.filter(x => !(x.active && x.topic));
  $("#dmb").innerHTML = `<div class="form">
      <label style="grid-column:1/-1">Title<input type="text" id="dmtitle" maxlength="120"></label>
      <label style="grid-column:1/-1">Message<textarea id="dmtext" rows="6" maxlength="3000"></textarea></label>
      <label>Priority<select id="dmprio">${[["min", "Min"], ["low", "Low"], ["default", "Default"], ["high", "High"], ["urgent", "Urgent"]].map(([v, l]) => `<option value="${v}"${v === "default" ? " selected" : ""}>${l}</option>`).join("")}</select></label>
      <label>Link<input type="url" id="dmlink" placeholder="https://"></label></div>
    <h3>To</h3><div class="row small"><button type="button" class="small" id="dmall">All active</button><button type="button" class="small" id="dmnone">None</button></div>
    <div class="checks" id="dmto">${live.map(x => dchk("dmto", x.id, false, esc(x.name) + (x.encrypt.on ? " " + ICON.lock : ""))).join("")}
      ${off.map(x => `<label class="faint"><input type="checkbox" disabled><span>${esc(x.name)}<small>Paused</small></span></label>`).join("")}</div>`;
  const go = $("#dmgo"), msg = t => $("#dmmsg").textContent = t;
  const picked = () => $$("#dmto input[name=dmto]:checked").map(c => c.value);
  const check = () => { go.disabled = !picked().length || !($("#dmtitle").value.trim() || $("#dmtext").value.trim()); };
  $$("#dmb input, #dmb textarea").forEach(e => e.addEventListener("input", check));
  $$("#dmto input").forEach(e => e.addEventListener("change", check));
  $("#dmall").onclick = () => { $$("#dmto input[name=dmto]").forEach(c => c.checked = true); check(); };
  $("#dmnone").onclick = () => { $$("#dmto input[name=dmto]").forEach(c => c.checked = false); check(); };
  msg("");
  go.onclick = async () => {
    const ids = picked(); go.disabled = true; msg("Sending");
    try {
      const r = await post("/api/dossiers/message", { ids, title: $("#dmtitle").value, text: $("#dmtext").value, priority: $("#dmprio").value, link: $("#dmlink").value.trim() });
      const parts = [r.sent.length ? `Sent to ${r.sent.join(", ")}` : "", r.skipped.length ? `skipped ${r.skipped.join(", ")} (paused)` : "", r.failed.length ? `failed: ${r.failed.join("; ")}` : ""].filter(Boolean);
      if (r.failed.length) { msg(parts.join(" · ")); go.disabled = false; return; }
      $("#dmdlg").close(); toast(parts.join(" · ")); loadDossiers(DS.sel);
    } catch (e) { msg("Not sent: " + e.message); go.disabled = false; }
  };
  $("#dmdlg").showModal(); $("#dmtitle").focus();
}
