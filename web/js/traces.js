/* ================= story traces ================= */
// A portfolio the reader starts on one story: every report from the first to the latest, what each
// cites, how it was edited and where it spread. Set up in a three-step popup.
const TR = { step: 0, f: null, test: null, list: [], v: null, tab: "Overview", T: null, play: null, geo: null, speed: 1, chg: null, rl: null, rlS: 0, rlPlay: null, rlF: null };
// Why a running trace has not searched yet, and around when it will.
const trWait = w => w ? esc(w.why) + (w.at ? ` Around ${new Date(w.at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.` : "") : "";
// A trace's time frame, as controllable as the reader likes: a number of days back, since a date and time, from and
// to (dates, or dates and times), or scattered dates and ranges, one a line.
const TRDAYS = [1, 3, 7, 14, 30, 90];
const trDT = v => (v || "").length > 10 ? v.slice(0, 16) : v ? v + "T00:00" : "";
const trFrameHtml = (f, id) => { const m = f.mode === "preset" ? (TRDAYS.includes(f.days) ? "d" + f.days : "dn") : f.mode;
  return `<div class="prframe"><select id="${id}m" aria-label="Time frame">${TRDAYS.map(d => `<option value="d${d}"${m === "d" + d ? " selected" : ""}>${d} day${d === 1 ? "" : "s"} back</option>`).join("")}
  <option value="dn"${m === "dn" ? " selected" : ""}>Days back…</option><option value="since"${m === "since" ? " selected" : ""}>Since a date and time</option><option value="custom"${m === "custom" ? " selected" : ""}>From and to</option><option value="spans"${m === "spans" ? " selected" : ""}>Scattered dates</option></select>
  <span id="${id}n"${m === "dn" ? "" : " hidden"}><input type="number" id="${id}d" min="1" max="3650" value="${f.mode === "preset" ? f.days : 7}" aria-label="Days back"> days</span>
  <span id="${id}c"${["since", "custom"].includes(m) ? "" : " hidden"}><input type="datetime-local" id="${id}a" value="${esc(trDT(f.from))}" aria-label="From"><span id="${id}t"${m === "custom" ? "" : " hidden"}> to <input type="datetime-local" id="${id}z" value="${esc(trDT(f.to))}" aria-label="To"></span></span>
  <label id="${id}s"${m === "spans" ? "" : " hidden"} class="small lw" style="flex-basis:100%">Dates, one a line<textarea id="${id}x" rows="4" placeholder="2026-03-02&#10;2026-03-10 to 2026-03-12&#10;2026-04-01T08:00 to 2026-04-01T20:00">${esc((f.spans || []).map(x => x.from === x.to ? x.from : `${x.from} to ${x.to}`).join("\n"))}</textarea></label></div>`; };
function trFrameWire(id, then) { const m = $("#" + id + "m"); m.onchange = () => { const v = m.value; $("#" + id + "n").hidden = v !== "dn"; $("#" + id + "c").hidden = !["since", "custom"].includes(v);
  $("#" + id + "t").hidden = v !== "custom"; $("#" + id + "s").hidden = v !== "spans"; if (then) then(); }; }
function trFrameRead(id) { const v = $("#" + id + "m").value, a = $("#" + id + "a").value;
  if (v === "dn") return { mode: "preset", days: Math.max(1, Math.min(3650, +$("#" + id + "d").value || 7)) };
  if (v.startsWith("d")) return { mode: "preset", days: +v.slice(1) };
  if (v === "since") return { mode: "since", from: a };
  if (v === "spans") return { mode: "spans", spans: $("#" + id + "x").value.split("\n").map(x => x.trim()).filter(Boolean).map(x => { const [f, t] = x.split(/\s+to\s+/i); return { from: f.trim(), to: (t || f).trim() }; }) };
  return { mode: "custom", from: a, to: $("#" + id + "z").value }; }
const trFrameBad = f => f.mode === "since" ? !f.from : f.mode === "custom" ? !f.from || !f.to || f.from > f.to : f.mode === "spans" ? !f.spans.length : false;
const trFrameTxt = f => f.mode === "preset" ? `${f.days} day${f.days === 1 ? "" : "s"} back, onward` : f.mode === "since" ? `Since ${f.from.replace("T", " ")}, onward`
  : f.mode === "spans" ? `${f.spans.length} span${f.spans.length === 1 ? "" : "s"}: ${f.spans.slice(0, 4).map(x => x.from === x.to ? x.from : `${x.from} to ${x.to}`).join("; ")}${f.spans.length > 4 ? "…" : ""}` : `${f.from.replace("T", " ")} to ${f.to.replace("T", " ")}, then it ends`;
const durTxt = s => s == null ? "–" : s < 3600 ? `${Math.max(1, Math.round(s / 60))} min` : s < 86400 * 2 ? `${(s / 3600).toFixed(s < 36000 ? 1 : 0)} h` : `${(s / 86400).toFixed(1)} days`;
async function traceSetup(eid) {
  TR.step = 0; TR.test = null;
  TR.f = { event: eid || "", title: "", words: [], need: 2, frame: { mode: "preset", days: 7 }, quiet: 3, per_run: 12, edits: true, lookbacks: [1, 3, 7, 14, 30, 90], quiets: [0, 1, 2, 3, 7, 14, 30] };
  if (eid) { try { const sg = await api(`/api/trace/suggest?event=${encodeURIComponent(eid)}`); Object.assign(TR.f, sg); } catch (e) { toast(e.message); } }
  trShow(); $("#trdlg").showModal(); if (TR.f.words.length) trTest();
}
function trRead() {
  const b = $("#trb"), v = k => (b.querySelector(`[name="${k}"]`) || {}).value;
  if (TR.step === 0) { TR.f.title = (v("tr_title") || "").trim(); TR.f.words = (v("tr_words") || "").split(",").map(x => x.trim()).filter(x => x.length >= 2).slice(0, 8);
    TR.f.need = Math.max(1, Math.min(TR.f.words.length || 1, +v("tr_need") || 2)); }
  if (TR.step === 1) { TR.f.frame = trFrameRead("trf"); TR.f.quiet = +v("tr_quiet");
    TR.f.per_run = Math.max(3, Math.min(40, +v("tr_per") || 12)); TR.f.edits = !!(b.querySelector('[name="tr_edits"]') || {}).checked; }
}
let trTestT;
async function trTest() {
  clearTimeout(trTestT); trTestT = setTimeout(async () => {
    const box = $("#trtest"); if (!box) return;
    if (!TR.f.words.length) { box.innerHTML = `<p class="small muted">Add words to test them.</p>`; return; }
    try {
      const r = TR.test = await api(`/api/trace/test?words=${encodeURIComponent(TR.f.words.join(","))}&need=${TR.f.need}&event=${encodeURIComponent(TR.f.event)}`);
      box.innerHTML = `<p class="small"><b>${n(r.n)}</b> stored reports from <b>${n(r.outlets || 0)}</b> outlets match${r.seed ? `, including <b>${r.seed[0]} of ${r.seed[1]}</b> of this event's own` : ""}.
          ${r.seed && r.seed[0] < r.seed[1] / 2 ? `<span class="err">Fewer than half of the event's reports match: the words may be too narrow.</span>` : ""}</p>
        ${r.sample.length ? `<ul class="small trsample">${r.sample.map(m => `<li><span class="muted">${esc(tstamp(m.published))} · ${esc(m.source)}</span> ${esc(m.title)}</li>`).join("")}</ul>
        <p class="help">If unrelated stories show here, add a name or place, or ask for more of the words to match. Nothing is downloaded to test.</p>` : ""}`;
    } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
  }, 350);
}
function trShow() {
  const f = TR.f, b = $("#trb");
  $("#trdots").innerHTML = [0, 1, 2].map(i => `<i class="${i === TR.step ? "on" : ""}"></i>`).join("");
  $("#trh").textContent = ["What story?", "When, and for how long?", "Start the trace"][TR.step];
  const perMB = ((f.per_run + (f.edits ? 5 : 0)) * 0.06 + 0.2).toFixed(1);
  if (TR.step === 0) b.innerHTML = `
      <div class="row trurl"><input type="url" id="tr_url" placeholder="Or start from one article: paste its address" value="${esc(f.url || "")}" aria-label="Article address"><button type="button" id="tr_urlgo">Use this article</button></div>
      ${f.url ? `<p class="small">Anchored on <a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.source || f.url)}</a>${f.published ? `, ${esc(tstamp(f.published))}` : ""}</p>` : ""}
      <div class="form"><label style="grid-column:1/-1">Name<input type="text" name="tr_title" maxlength="160" value="${esc(f.title)}" placeholder="What the story is"></label>
        <label style="grid-column:1/-1">Search words, comma separated<input type="text" name="tr_words" value="${esc(f.words.join(", "))}" placeholder="Names, places, groups: OpenAI, listening device, FBI"></label>
        <label>A report must use<select name="tr_need">${[1, 2, 3, 4].map(k => `<option value="${k}"${k === f.need ? " selected" : ""}>${k === 1 ? "any one of them" : `at least ${k} of them`}</option>`).join("")}</select></label></div>
      <h3>Test the words</h3><div id="trtest"><p class="small muted">Testing</p></div>`;
  else if (TR.step === 1) b.innerHTML = `<h3 style="margin-top:0">Time frame</h3>${trFrameHtml(f.frame, "trf")}
      <div class="form" style="margin-top:12px"><label>End on its own after<select name="tr_quiet">${f.quiets.map(d => `<option value="${d}"${d === f.quiet ? " selected" : ""}>${d ? `${d} day${d === 1 ? "" : "s"} with no new report` : "Never: I will end it"}</option>`).join("")}</select></label>
        <label>Full articles read a run<input type="number" name="tr_per" min="3" max="40" value="${f.per_run}"></label></div>
      <div class="checks" style="margin-top:8px"><label><input type="checkbox" name="tr_edits"${f.edits ? " checked" : ""}><span>Watch for edits<small>Re-reads up to 5 reports a run while they are under three days old, and keeps every version that changed</small></span></label></div>
      <p class="help">About <b>${perMB} MB</b> a run. Each trace reads at most 150 full articles; after that new reports keep their headline only, to spare your line. It stops at your data caps like every other pull.</p>`;
  else b.innerHTML = `<dl class="statgrid"><dt>Story</dt><dd>${esc(f.title || f.words.join(", "))}</dd><dt>Words</dt><dd>${esc(f.words.join(", "))} (${f.need === 1 ? "any one" : `${f.need} or more`})</dd>
      ${f.url ? `<dt>Article</dt><dd>${esc(f.source || "")}: ${esc(f.title || f.url)}</dd>` : ""}<dt>Time frame</dt><dd>${esc(trFrameTxt(f.frame))}</dd><dt>Ends</dt><dd>${f.quiet ? `after ${f.quiet} quiet day${f.quiet === 1 ? "" : "s"}, or when you end it` : "when you end it"}</dd>
      <dt>Each run</dt><dd>up to ${f.per_run} articles read${f.edits ? ", 5 re-read for edits" : ""}, about ${perMB} MB</dd>${TR.test ? `<dt>Already stored</dt><dd>${n(TR.test.n)} matching reports</dd>` : ""}</dl>
      <p class="help">The first run starts now and takes a few minutes. After that it runs with the Story traces pull (Settings, Data use). Open it under Monitor, Story traces.</p>`;
  $("#trback").disabled = TR.step === 0; $("#trnext").textContent = TR.step === 2 ? "Start trace" : "Next"; $("#trmsg").textContent = "";
  const w = b.querySelector('[name="tr_words"]'), nd = b.querySelector('[name="tr_need"]');
  if (w) w.oninput = () => { trRead(); trTest(); }; if (nd) nd.onchange = () => { trRead(); trTest(); };
  b.querySelectorAll("input,select").forEach(x => x.addEventListener("change", () => { if (TR.step === 1 && !x.id.startsWith("trf")) { trRead(); trShow(); } }));
  if (TR.step === 1) trFrameWire("trf");
  if (TR.step === 0 && TR.test) trTest();
  const ug = $("#tr_urlgo"); if (ug) ug.onclick = async () => { const u = $("#tr_url").value.trim(); if (!/^https?:\/\//.test(u)) { $("#trmsg").textContent = "Paste the article's full address."; return; }
    if (!await askData("trace_url", {}, null, "Read it")) return; ug.disabled = true; $("#trmsg").textContent = "Reading the article…";
    try { const r = await post("/api/trace/fromurl", { url: u }); Object.assign(TR.f, { url: r.url, source: r.source, published: r.published, title: r.title, words: r.words, need: r.need, frame: r.frame }); TR.test = null; trShow(); trTest(); }
    catch (e) { $("#trmsg").textContent = e.message; } finally { ug.disabled = false; } };
}
$("#trback").onclick = () => { trRead(); TR.step = Math.max(0, TR.step - 1); trShow(); if (TR.step === 0) trTest(); };
$("#trnext").onclick = async () => {
  trRead();
  if (TR.step === 0 && !TR.f.words.length) { $("#trmsg").textContent = "Add at least one search word."; return; }
  if (TR.step === 1 && trFrameBad(TR.f.frame)) { $("#trmsg").textContent = TR.f.frame.mode === "custom" && TR.f.frame.from > TR.f.frame.to ? "The range ends before it starts." : TR.f.frame.mode === "spans" ? "Add at least one date." : "Pick the date."; return; }
  if (TR.step < 2) { TR.step++; trShow(); return; }
  if (!await askData("trace_start", {}, TR.f, "Start")) return;
  $("#trnext").disabled = true;
  try {
    const r = await post("/api/trace/start", TR.f);
    $("#trdlg").close(); closeDrawer();
    toast(r.note ? `Trace saved, but not started: ${r.note}` : "Trace started. The first run takes a few minutes.");
    location.hash = "#trace=" + r.trace.id;
  } catch (e) { $("#trmsg").textContent = e.message; }
  $("#trnext").disabled = false;
};
$$("#trdlg [data-close]").forEach(b => b.onclick = () => $("#trdlg").close());

async function loadTraces() {
  const h = location.hash;
  if (h.startsWith("#trace=")) return openTrace(decodeURIComponent(h.slice(7)));
  if (h.startsWith("#profile=")) return openProfile(decodeURIComponent(h.slice(9)));
  clearInterval(TR.play); TR.play = null;
  if (h === "#fingerprints") { $("#v-traces").innerHTML = `<div class="vhead"><div><h1>Traces and profiles</h1></div></div>${trHomeTabs(true)}<div id="fpbox"></div>`; trHomeWire(); return fpTab(); }
  const d = await api("/api/traces"); TR.list = d.traces;
  const card = t => `<a class="card trcard" href="#trace=${esc(t.id)}"><div class="c-top"><span class="badge${t.status === "active" ? " ok" : ""}">${t.status === "active" ? "Running" : "Ended"}</span><span>${t.docs || 0} reports</span><span>started ${esc(ago(t.created))}</span></div>
      <h3 class="c-hl">${esc(t.title)}</h3><div class="c-src">${esc((t.words || []).join(", "))}</div>
      <div class="small muted">${t.status === "active" ? (t.wait ? `Not searched yet. ${trWait(t.wait)}` : t.docs ? `Last new report ${ago(t.last_new)} · about ${t.est_mb} MB a run` : `Searched ${ago(t.last_run)}, nothing yet · about ${t.est_mb} MB a run`) : esc(t.end_reason || "Ended")}</div></a>`;
  PR.forms = d.forms; PR.list = d.profiles;
  const pcard = p => `<a class="card trcard" href="#profile=${esc(p.id)}"><div class="c-top"><span class="badge">${esc(PR.forms[p.type].label)}</span><span>${esc(p.frame)}</span></div>
      <h3 class="c-hl">${esc(p.name)}</h3><div class="c-src">${esc(p.sub)}</div></a>`;
  $("#v-traces").innerHTML = `<div class="vhead"><div><h1>Traces and profiles</h1></div>
      <span class="spacer"></span><button class="primary" id="prnew">${ICON.plus}Profile</button><button class="primary" id="trnew">${ICON.plus}Trace</button></div>
    ${trHomeTabs(false)}
    ${dashGrid([
      dashCard({ key: "lookup", title: "Look up", body: `<div class="lkbox"><input type="search" id="lkq" placeholder="Look up a person, company, group or agency" aria-label="Look up" autocomplete="off" maxlength="120"><div id="lkres"></div></div>` }),
      PR.list.length ? dashCard({ key: "profiles", title: "Profiles", srcs: String(PR.list.length), body: `<div class="grid">${PR.list.map(pcard).join("")}</div>` }) : "",
      dashCard({ key: "traces", title: "Story traces", srcs: TR.list.length ? `${TR.list.filter(t => t.status === "active").length} running of ${TR.list.length}` : null, ts: Math.max(0, ...TR.list.map(t => t.last_run || 0)),
        body: TR.list.length ? `<div class="grid">${TR.list.map(card).join("")}</div>` : `<div class="empty">No traces yet. Open an event and press <b>Trace this story</b>, or press <b>+ Trace</b>.</div>` }),
    ])}`;
  $("#trnew").onclick = () => traceSetup("");
  $("#prnew").onclick = () => profileForm({ type: "person", d: { name: "" } });
  trHomeWire();
  let lkT; $("#lkq").oninput = () => { clearTimeout(lkT); lkT = setTimeout(lookUp, 250); };
  $("#lkq").onkeydown = e => { if (e.key === "Enter") { clearTimeout(lkT); lookUp(); } };
}
const trHomeTabs = fp => `<div class="tabstrip cards"><button type="button" data-trhome="#traces" class="${fp ? "" : "cur"}">Traces and profiles</button><button type="button" data-trhome="#fingerprints" class="${fp ? "cur" : ""}">Fingerprints</button></div>`;
function trHomeWire() { $$("#v-traces [data-trhome]").forEach(b => b.onclick = () => { location.hash = b.dataset.trhome; }); }
/* ----- profiles: look up, form, page ----- */
const PR = { forms: null, list: [], f: null, v: null, wd: null };
const PRTYPES = ["person", "company", "group", "agency"];
async function lookUp() {
  const q = $("#lkq").value.trim(), box = $("#lkres"); if (!box) return;
  if (q.length < 2) { box.innerHTML = ""; return; }
  let r; try { r = await api(`/api/lookup?q=${encodeURIComponent(q)}`); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  if ($("#lkq").value.trim() !== q) return;
  PR.q = q;
  box.innerHTML = `<div class="lkchips"><span class="small muted">Start a profile for it as</span>${PRTYPES.map(t => `<button type="button" class="small${t === r.guess ? " primary" : ""}" data-lknew="${t}">${esc(PR.forms[t].label)}</button>`).join("")}
      <button type="button" class="small ghost" id="lkwd">Search Wikidata</button></div>
    ${r.matches.map((m, i) => `<div class="lkrow"><span class="badge">${esc(m.source)}</span><span class="lt"><b>${esc(m.name)}</b>${m.type ? ` <span class="small muted">${esc(PR.forms[m.type].label)}</span>` : ""}<br><span class="small muted">${esc(m.sub || "")}</span></span>
      <button type="button" class="small" data-lkm="${i}">${m.kind === "new" ? "Use" : "Open"}</button></div>`).join("")}
    <div id="lkwdres"></div>`;
  $$("#lkres [data-lknew]").forEach(b => b.onclick = () => profileForm({ type: b.dataset.lknew, d: { name: q } }));
  $$("#lkres [data-lkm]").forEach(b => b.onclick = () => { const m = r.matches[+b.dataset.lkm];
    if (m.kind === "profile") location.hash = "#profile=" + m.id; else if (m.kind === "trace") location.hash = "#trace=" + m.id;
    else profileForm({ type: m.type, d: { name: m.name, ...m.fill } }); });
  $("#lkwd").onclick = async () => {
    if (!await askData("lookup", { q }, null, "Search")) return;
    const box2 = $("#lkwdres"); box2.innerHTML = `<p class="small muted">Searching Wikidata</p>`;
    try { const w = await api(`/api/lookup/wikidata?q=${encodeURIComponent(q)}`);
      box2.innerHTML = w.results.length ? `<h3>Wikidata</h3>${w.results.map((x, i) => `<div class="lkrow"><span class="badge">Wikidata</span><span class="lt"><b>${esc(x.name)}</b> ${x.type ? `<span class="small muted">${esc(PR.forms[x.type].label)}</span>` : ""}<br><span class="small muted">${esc(x.description)}</span></span>
          <a class="small" href="${esc(x.url)}" target="_blank" rel="noopener">Entry</a><button type="button" class="small" data-lkw="${i}">Use</button></div>`).join("")}` : `<p class="small muted">Wikidata has nothing for it.</p>`;
      $$("#lkwdres [data-lkw]").forEach(b => b.onclick = () => { const x = w.results[+b.dataset.lkw];
        profileForm({ type: x.type || r.guess, d: { name: x.name }, wikidata: { id: x.id, label: x.name, description: x.description } }); });
    } catch (e) { box2.innerHTML = `<p class="small err">${esc(e.message)}</p>`; }
  };
}
const FRAME_PRE = [7, 30, 90, 365, 730];
const frameOpts = f => `<option value="all"${f.mode === "all" ? " selected" : ""}>All time</option>${FRAME_PRE.map(d => `<option value="d${d}"${f.mode === "preset" && f.days === d ? " selected" : ""}>${d === 365 ? "Last year" : d === 730 ? "Last 2 years" : `Last ${d} days`}</option>`).join("")}<option value="custom"${f.mode === "custom" ? " selected" : ""}>Custom range</option>`;
const frameHtml = (f, id) => `<div class="prframe"><select id="${id}m" aria-label="Time frame">${frameOpts(f)}</select>
  <span id="${id}c"${f.mode === "custom" ? "" : " hidden"}><input type="date" id="${id}a" value="${esc(f.from || "")}" aria-label="From"> to <input type="date" id="${id}z" value="${esc(f.to || "")}" aria-label="To"></span></div>`;
function frameWire(id) { const m = $("#" + id + "m"); m.onchange = () => { $("#" + id + "c").hidden = m.value !== "custom"; }; }
function frameRead(id) { const v = $("#" + id + "m").value;
  return v === "all" ? { mode: "all" } : v === "custom" ? { mode: "custom", from: $("#" + id + "a").value, to: $("#" + id + "z").value } : { mode: "preset", days: +v.slice(1) }; }
function profileForm(p) {
  PR.f = p; const F = PR.forms[p.type], d = p.d || {};
  $("#prh").textContent = (p.id ? "Edit " : "New ") + F.label.toLowerCase() + " profile";
  $("#prb").innerHTML = `<div class="seg" style="margin-bottom:12px">${PRTYPES.map(t => `<label class="segr"><input type="radio" name="prtype" value="${t}"${t === p.type ? " checked" : ""}${p.id ? " disabled" : ""}><span>${esc(PR.forms[t].label)}</span></label>`).join("")}</div>
    ${p.wikidata ? `<p class="small muted">Wikidata: <a href="https://www.wikidata.org/wiki/${esc(p.wikidata.id)}" target="_blank" rel="noopener">${esc(p.wikidata.label)}</a>${p.wikidata.description ? ", " + esc(p.wikidata.description) : ""}</p>` : ""}
    <div class="form">${F.fields.map(f => { const v = d[f.key];
      const inp = f.shape === "pick" ? `<select data-prf="${f.key}"><option value="">None</option>${f.options.map(o => `<option${o === v ? " selected" : ""}>${esc(o)}</option>`).join("")}</select>`
        : `<input type="${f.shape === "year" ? "number" : "text"}" data-prf="${f.key}" value="${esc(f.shape === "list" && Array.isArray(v) ? v.join(", ") : v || "")}"${f.key === "name" ? ' maxlength="120"' : ""}${f.shape === "list" ? ' placeholder="Separate with commas"' : ""}>`;
      return `<label${f.key === "name" || f.shape === "list" ? ' style="grid-column:1/-1"' : ""}>${esc(f.label)}${inp}</label>`; }).join("")}
      <label style="grid-column:1/-1">Not this one<input type="text" data-prnot value="${esc((p.not_this || []).join(", "))}" placeholder="Names of others it gets mixed up with, separated by commas"></label></div>
    <h3>Time frame</h3>${frameHtml(p.frame || { mode: "all" }, "prf")}`;
  frameWire("prf");
  $$('#prb [name="prtype"]').forEach(r => r.onchange = () => { const cur = readProfileForm(); profileForm({ ...cur, type: r.value }); });
  $("#prmsg").textContent = ""; $("#prdlg").showModal();
}
function readProfileForm() {
  const p = { ...PR.f, d: { ...(PR.f.d || {}) } };
  $$("#prb [data-prf]").forEach(x => { p.d[x.dataset.prf] = x.value; });
  p.not_this = $("#prb [data-prnot]").value.split(",").map(x => x.trim()).filter(Boolean);
  p.frame = frameRead("prf"); return p;
}
$("#prsave").onclick = async () => {
  const p = readProfileForm(), F = PR.forms[p.type], body = { id: p.id, type: p.type, not_this: p.not_this, frame: p.frame, wikidata: p.wikidata, ...p.d };
  F.fields.forEach(f => { if (f.shape === "list") body[f.key] = String(p.d[f.key] || "").split(",").map(x => x.trim()).filter(Boolean); });
  if (!body.id) delete body.id;
  $("#prsave").disabled = true;
  try { const r = await post("/api/entity/save", body); $("#prdlg").close(); toast(p.id ? "Profile saved" : "Profile started"); if (location.hash === "#profile=" + r.profile.id) openProfile(r.profile.id); else location.hash = "#profile=" + r.profile.id; }
  catch (e) { $("#prmsg").textContent = e.message; }
  $("#prsave").disabled = false;
};
$$("#prdlg [data-close]").forEach(b => b.onclick = () => $("#prdlg").close());
// A profile's panels as tabs: one at a time, filling the window, its own content scrolling inside it.
function prTabs() { const w = $("#v-traces > .fwscroll"); if (!w) return; const ps = [...w.querySelectorAll(":scope > .panel")].filter(p => p.querySelector(":scope > h2"));
  if (ps.length < 2) return; w.classList.add("prtabbed"); const name = p => p.querySelector(":scope > h2").firstChild.textContent.trim();
  if (!ps.some(p => name(p) === PR.tab)) PR.tab = name(ps.find(p => name(p) === "News") || ps[0]);
  const strip = document.createElement("div"); strip.className = "tabstrip prtabs cards";
  const holds = p => [...p.querySelectorAll("h3, summary > b")].map(h => h.textContent.replace(/\s+/g, " ").trim()).filter(Boolean).slice(0, 4).join(" · ");
  strip.innerHTML = ps.map(p => `<button type="button" data-prtab="${esc(name(p))}" data-cmh="${esc(holds(p))}" class="${name(p) === PR.tab ? "cur" : ""}">${esc(name(p))}</button>`).join("");
  w.prepend(strip); ps.forEach(p => p.classList.toggle("on", name(p) === PR.tab));
  strip.onclick = e => { const b = e.target.closest("[data-prtab]"); if (!b) return; PR.tab = b.dataset.prtab; strip.querySelectorAll("button").forEach(x => x.classList.toggle("cur", x === b)); ps.forEach(p => p.classList.toggle("on", name(p) === PR.tab)); }; }
async function openProfile(id) {
  let v; try { v = await api(`/api/entity?id=${encodeURIComponent(id)}`); } catch (e) { $("#v-traces").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  PR.v = v; PR.forms = v.forms;
  const F = v.forms[v.type], d = v.d, h = v.held, rows = F.fields.filter(f => f.key !== "name" && (f.shape === "list" ? (d[f.key] || []).length : d[f.key]));
  const VIA = { held: "Held", gdelt: "GDELT", gnews: "Bing News" }, P = v.plan, K = v.keep;
  const list = (title, xs, open) => `<details${open ? " open" : ""}><summary><b>${title}</b> <span class="small muted">${xs.length}</span></summary>${xs.length ? `<ul class="prheld">${xs.map(x => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a>
      <button type="button" class="small ghost" data-prnot="${esc(x.url)}" data-prnt="${esc(x.title)}">Not them</button><button type="button" class="small ghost" data-prnote="${esc(x.url)}" data-prnt="${esc(x.title)}">Note</button><br><span class="small muted"><span class="badge">${VIA[x.via] || esc(x.via)}</span> ${esc(tstamp(x.published))} · ${esc(x.source)} · ${esc(x.why)}</span>
      ${v.notes.filter(q => q.pin && q.pin.ref === x.url).map(q => `<div class="note small"><b>${q.kind === "analyst" ? "Analyst" : "Editor"}:</b> ${noteText(q.text)}</div>`).join("")}</li>`).join("")}</ul>` : ""}</details>`;
  const searched = v.busy ? "Searching…" : v.searched ? `Searched ${ago(v.searched)}` : "Not searched yet";
  $("#v-traces").innerHTML = `<div class="vhead"><div><p class="small trcrumb" style="margin:0"><a href="#traces">Traces and profiles</a></p><h1>${esc(d.name)}</h1>
      <p><span class="badge">${esc(F.label)}</span> ${v.wikidata ? `<a href="https://www.wikidata.org/wiki/${esc(v.wikidata.id)}" target="_blank" rel="noopener">Wikidata</a>` : ""}</p></div>
      <span class="spacer"></span>${sbBtns(`data-sbt="${esc(d.name)}" data-sbu="${esc(location.hash)}" data-sbh="Profile: ${esc(F.label)}"`)}<button type="button" class="small" id="prrep">Make report</button><button type="button" class="small" id="prboard">Cork board</button><button type="button" class="small" id="predit">Edit</button><button type="button" class="small danger" id="prdel">Delete…</button></div>
    ${rows.length || v.not_this.length || (v.wikidata && v.wikidata.description) ? `<div class="panel"><h2 data-open>Summary</h2>
      <dl class="prsum">${v.wikidata && v.wikidata.description ? `<dt>Wikidata</dt><dd>${esc(v.wikidata.description)}</dd>` : ""}
        ${rows.map(f => `<dt>${esc(f.label)}</dt><dd>${esc(f.shape === "list" ? d[f.key].join(", ") : d[f.key])}</dd>`).join("")}
        ${v.not_this.length ? `<dt>Not this one</dt><dd>${esc(v.not_this.join(", "))}</dd>` : ""}</dl></div>` : ""}
    <div class="panel"><h2 data-open>Time frame</h2>${frameHtml(v.frame, "prv")}</div>
    <div class="panel"><h2 data-open>News</h2>
      <div class="row"><button type="button" class="small${P.gdelt ? " primary" : ""}" id="prref"${v.busy ? " disabled" : ""}>${P.gdelt ? "Search the news" : "Refresh"}</button>
        <span class="small muted">${esc(searched)}${P.waiting ? ` · ${P.waiting} older window${P.waiting === 1 ? "" : "s"} still to search` : ""}${P.before_2017 ? " · Before 2017: what Piquet holds" : ""}</span></div>
      ${list("About them", h.about, true)}${list("Mentions them", h.mentions, !h.about.length)}${list("Maybe", h.maybe, false)}
      <p class="small muted">${n(h.scanned)} held, ${n(h.found)} found by search, ${esc(v.frame_text.toLowerCase())}.</p></div>
    ${tlHtml(v)}
    ${mineHtml(v)}
    ${recHtml(v)}
    ${bgHtml(v)}
    ${connHtml(v)}
    <div class="panel"><h2 data-open>PROSE Reports</h2><div class="encbox" data-encth="p:${esc(v.id)}"></div></div>
    <div class="panel" id="prnotes"><h2 data-open>Notes</h2>${notesHtml(v.notes)}</div>
    <div class="panel"><h2 data-open>Keep updated</h2>
      <div class="checks"><label><input type="checkbox" id="prkeep"${K.on ? " checked" : ""}><span>Keep updated</span></label></div>
      ${v.dossier_list.length ? `<h3>Send new reports to</h3><div class="checks">${v.dossier_list.map(x => `<label><input type="checkbox" data-prkd="${esc(x.id)}"${(K.dossiers || []).includes(x.id) ? " checked" : ""}><span>${esc(x.name)}</span></label>`).join("")}</div>` : ""}
      <div class="row" style="margin-top:8px"><button type="button" class="small" id="prkeepsave">Save</button></div></div>`;
  fwWrap($("#v-traces"));
  prTabs();
  const eb = $("#v-traces [data-encth]"); if (eb) encFill(eb, eb.dataset.encth);
  frameWire("prv");
  $("#prvm").addEventListener("change", saveFrame); $("#prva")?.addEventListener("change", saveFrame); $("#prvz")?.addEventListener("change", saveFrame);
  $("#predit").onclick = () => profileForm({ id: v.id, type: v.type, d: v.d, not_this: v.not_this, wikidata: v.wikidata, frame: v.frame });
  $("#prboard").onclick = () => boardOpen("p:" + v.id, d.name);
  $("#prrep").onclick = () => mrOpen("p:" + v.id);
  $("#prref").onclick = async () => { if (!await askData("entity_search", { id: v.id }, null, "Search")) return;
    try { await post(`/api/entity/refresh?id=${v.id}`); toast("Searching. The articles show here as they come in."); openProfile(v.id); } catch (e) { toast(e.message); } };
  $("#prkeepsave").onclick = async () => { const on = $("#prkeep").checked, ds = $$("#v-traces [data-prkd]").filter(x => x.checked).map(x => x.dataset.prkd);
    if (on && !K.on && !await askData("entity_keep", { id: v.id }, null, "Keep updated")) return;
    try { await post("/api/entity/save", { id: v.id, keep: { on, dossiers: ds } }); toast(on ? "Kept updated" : "No longer kept updated"); openProfile(v.id); } catch (e) { toast(e.message); } };
  $$("#v-traces [data-prnot]").forEach(b => b.onclick = () => notThem(v, b.dataset.prnot, b.dataset.prnt));
  const pins = [...h.about, ...h.mentions, ...h.maybe, ...v.mine.own_posts, ...v.mine.social_posts].map(x => ({ type: "article", ref: x.url, label: x.title }))
    .concat(v.records.groups.flatMap(g => g.records).map(r => ({ type: "record", ref: r.rid, label: r.title })))
    .concat(v.background ? v.background.groups.flatMap(g => g.hits).map(r => ({ type: "record", ref: r.rid, label: r.title })) : [])
    .concat(v.connections.list.map(c => ({ type: "connection", ref: c.key, label: c.name })));
  notesWire($("#prnotes"), "p:" + v.id, v.notes, pins, () => openProfile(v.id));
  $$("#v-traces [data-prnote]").forEach(b => b.onclick = () => noteEdit("p:" + v.id, null, "editor", { type: b.dataset.prnotek || "article", ref: b.dataset.prnote, label: b.dataset.prnt }, pins, () => openProfile(v.id)));
  mineWire(v); recWire(v); bgWire(v); connWire(v);
  clearTimeout(PR.poll); if (v.busy || Object.values(v.mine.jobs).some(j => j.state === "running")) PR.poll = setTimeout(() => { if (location.hash === "#profile=" + v.id) openProfile(v.id); }, 5000);
  $("#prdel").onclick = async () => { if (!await confirmDo(`Delete ${d.name}?`, `<p>The profile and its settings are deleted. Articles Piquet holds stay.</p>`, "Delete")) return;
    await post(`/api/entity/delete?id=${v.id}`); toast("Profile deleted"); location.hash = "#traces"; };
}
/* ----- profiles: timeline and connections ----- */
function tlHtml(v) {
  const T = v.timeline; if (!T || !T.n) return "";
  const B = T.buckets, top = Math.max(1, ...B.map(b => b.about + b.mentions)), W = 600, H = 90, bw = W / B.length;
  const lab = ts => new Date(ts * 1000).toLocaleDateString(undefined, T.unit === "month" ? { month: "short", year: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
  const bars = B.map((b, i) => { const ha = b.about / top * H, hm = b.mentions / top * H, x = (i * bw).toFixed(1), w = Math.max(.6, bw - (bw > 3 ? 1 : 0)).toFixed(1);
    return `<g><title>${esc(lab(b.at))}: ${b.about} about, ${b.mentions} mentions</title>${hm ? `<rect x="${x}" y="${(H - hm).toFixed(1)}" width="${w}" height="${hm.toFixed(1)}" class="tlm"/>` : ""}${ha ? `<rect x="${x}" y="${(H - hm - ha).toFixed(1)}" width="${w}" height="${ha.toFixed(1)}" class="tla"/>` : ""}</g>`; }).join("");
  const art = x => `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a><br><span class="small muted">${esc(tstamp(x.published))} · ${esc(x.source)}</span>`;
  return `<div class="panel" id="prtl"><h2 data-open>Timeline</h2>
    <dl class="prsum"><dt>First report</dt><dd>${art(T.first)}</dd><dt>Latest</dt><dd>${art(T.latest)}</dd>
      <dt>Busiest ${T.unit}</dt><dd>${esc(lab(T.peak.at))}: ${n(T.peak.about + T.peak.mentions)}</dd></dl>
    <h3>Mentions a ${T.unit} <span class="small muted"><span class="tlkey tla"></span> About them <span class="tlkey tlm"></span> Mentions them</span></h3>
    <svg class="tlbars" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Mentions a ${T.unit}">${bars}</svg>
    <div class="row small muted"><span>${esc(lab(B[0].at))}</span><span class="spacer"></span><span>${esc(lab(B[B.length - 1].at))}</span></div>
    <h3>Who reported first</h3><ol class="prheld">${T.firsts.map(x => `<li>${art(x)}</li>`).join("")}</ol>
    ${T.changes.length ? `<h3>Changes after publication <span class="small muted">${T.changes.length}</span></h3><ul class="prheld">${T.changes.map(c => `<li><a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.title)}</a> <a class="small" href="#trace=${esc(c.trace)}">Trace</a><br>
      <span class="small muted">${esc(tstamp(c.at))} · ${esc(c.source)}${c.was_title ? ` · headline was “${esc(c.was_title)}”` : ""}${c.removed ? ` · ${c.removed} sentence${c.removed === 1 ? "" : "s"} out` : ""}${c.added ? ` · ${c.added} in` : ""}</span></li>`).join("")}</ul>` : ""}</div>`;
}
const PRTYPES_L = { person: "Person", company: "Company", group: "Group", agency: "Agency" };
function connHtml(v) {
  const C = v.connections, m = v.mine, run = (m.jobs.connections || {}).state === "running", on = C.sources.filter(s => s.on);
  const row = c => `<li><b>${esc(c.name)}</b> <span class="badge">${esc(PRTYPES_L[c.type] || c.type)}</span>
      ${c.profile ? `<button type="button" class="small" data-prcopen="${esc(c.profile)}">Open</button>` : `<button type="button" class="small" data-prcnew="${esc(c.key)}">Start profile</button>`}
      <button type="button" class="small ghost" data-prnote="${esc(c.key)}" data-prnotek="connection" data-prnt="${esc(c.name)}">Note</button>
      ${c.mine && c.srcs.length === 1 ? `<button type="button" class="small ghost" data-prcrm="${esc(c.mine)}">Remove</button>` : `<button type="button" class="small ghost" data-prcno="${esc(c.key)}">Not connected</button>`}
      <br><span class="small">${esc(c.roles.join(", "))}</span><br><span class="small muted">${c.srcs.map(esc).join(", ")}${c.at ? " · " + esc(dstamp(c.at)) : ""}${c.desc ? " · " + esc(c.desc) : ""}${c.links.slice(0, 2).map((u, i) => ` · <a href="${esc(u)}" target="_blank" rel="noopener">${i ? "Another source" : "Source"}</a>`).join("")}</span>
      ${v.notes.filter(q => q.pin && q.pin.type === "connection" && q.pin.ref === c.key).map(q => `<div class="note small"><b>${q.kind === "analyst" ? "Analyst" : "Editor"}:</b> ${noteText(q.text)}</div>`).join("")}</li>`;
  const groups = [["person", "People"], ["company", "Companies"], ["group", "Groups"], ["agency", "Agencies"]].map(([t, l]) => [l, C.list.filter(c => c.type === t)]).filter(([, xs]) => xs.length);
  return `<div class="panel" id="prconn"><h2 data-open>Connections</h2>
    <div class="row">${C.sources.length ? `<button type="button" class="small${C.at ? "" : " primary"}" id="prconnref"${run || !on.length ? " disabled" : ""}>${C.at ? "Refresh" : "Find connections"}</button>` : ""}
      <span class="small muted">${C.at ? `Checked ${ago(C.at)}` : ""}</span>${mineJob(m, "connections")}</div>
    ${C.sources.length ? `<div class="row">${C.sources.map(s => `<span class="small muted">${esc(s.label)}${s.on ? (s.at ? `: ${n(s.n || 0)}` : "") : `: ${esc(s.off)}`}${s.error ? ` <span class="err">${esc(s.error)}</span>` : ""}</span>`).join("")}${C.sources.some(s => !s.on && /SEC EDGAR contact/.test(s.off)) ? `<button type="button" class="small ghost" id="prckeys">Free keys</button>` : ""}</div>` : ""}
    ${groups.map(([l, xs]) => `<details${groups.length <= 2 || xs.some(c => c.profile) ? " open" : ""}><summary><b>${l}</b> <span class="small muted">${xs.length}</span></summary><ul class="prheld">${xs.map(row).join("")}</ul></details>`).join("")}
    <div class="row"><input type="text" id="prcname" aria-label="Name" placeholder="Name" style="flex:2;min-width:140px"><input type="text" id="prcrole" aria-label="Role" placeholder="${v.type === "group" ? "Member, leader…" : "Role"}" style="flex:1;min-width:100px">
      <select id="prctype" aria-label="Type">${Object.entries(C.types).map(([k, l]) => `<option value="${k}"${k === (v.type === "person" ? "company" : "person") ? " selected" : ""}>${esc(l)}</option>`).join("")}</select><button type="button" class="small" id="prcadd">Add</button></div>
    ${C.left_out ? `<div class="row"><span class="small muted">${C.left_out} left out</span><button type="button" class="small ghost" id="prcback">Bring back</button></div>` : ""}</div>`;
}
function connStart(v, c) {
  const me = v.d.name, role = c.roles.find(r => !/^Names it/.test(r)) || "", d = { name: c.name };
  if (c.type === "person" && v.type !== "person") { d.org = me; if (role && !/ there$/.test(role)) d.role = role; }
  else if (c.type === "person") d.linked = [me];
  else if (v.type === "person" && /( there|^Founded)$/.test(role) && c.type !== "agency") d.people = [me];
  else if (v.type === "company" && c.type === "company" && role === "Subsidiary") d.parent = me;
  else if (v.type === "group" && c.type === "group") d.linked = [me];
  if (c.type === "agency" && v.type === "person" && /Leads/.test(role)) d.leader = me;
  profileForm({ type: c.type, d, wikidata: c.qid ? { id: c.qid, label: c.name, description: c.desc || "" } : null });
}
function connWire(v) {
  const again = () => openProfile(v.id), b = id => $("#" + id), C = v.connections;
  if (b("prconnref")) b("prconnref").onclick = async () => { if (!await askData("entity_connections", { id: v.id }, null, "Look")) return;
    try { await post(`/api/entity/job?id=${encodeURIComponent(v.id)}&kind=connections`, {}); again(); } catch (e) { toast(e.message); } };
  if (b("prckeys")) b("prckeys").onclick = () => openSettings("Free keys");
  const set = async body => { try { await post("/api/entity/conn", { id: v.id, ...body }); again(); } catch (e) { toast(e.message); } };
  $$("#prconn [data-prcopen]").forEach(x => x.onclick = () => { location.hash = "#profile=" + x.dataset.prcopen; });
  $$("#prconn [data-prcnew]").forEach(x => x.onclick = () => connStart(v, C.list.find(c => c.key === x.dataset.prcnew)));
  $$("#prconn [data-prcno]").forEach(x => x.onclick = () => set({ drop: x.dataset.prcno }));
  $$("#prconn [data-prcrm]").forEach(x => x.onclick = () => set({ remove: x.dataset.prcrm }));
  b("prcadd").onclick = () => { const name = b("prcname").value.trim(); if (name) set({ name, role: b("prcrole").value.trim(), type: b("prctype").value }); };
  b("prcname").onkeydown = b("prcrole").onkeydown = e => { if (e.key === "Enter") b("prcadd").click(); };
  if (b("prcback")) b("prcback").onclick = () => set({ back: true });
}
/* ----- profiles: own words, social and usernames ----- */
const UNL = { sherlock: "Sherlock", maigret: "Maigret", harvest: "theHarvester" };
function mineJob(m, k) { const j = m.jobs[k]; if (!j) return "";
  return `<span class="small ${j.state === "failed" ? "err" : "muted"}">${j.state === "running" ? "Running…" : esc(j.msg)}</span>`; }
function minePosts(xs, open, kind) {
  return `<details${open ? " open" : ""}><summary><b>${kind === "own" ? "From its site" : "Posts"}</b> <span class="small muted">${xs.length}</span></summary>${xs.length ? `<ul class="prheld">${xs.map(x => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a>
    <button type="button" class="small ghost" data-prnote="${esc(x.url)}" data-prnt="${esc(x.title)}">Note</button><br><span class="small muted">${x.platform ? `<span class="badge">${esc(x.platform)}</span> ` : ""}${x.undated ? "Seen " : ""}${esc(tstamp(x.published))} · ${esc(x.source)}</span>
    ${x.text && x.text !== x.title ? `<div class="small">${esc(x.text.slice(0, 280))}</div>` : ""}</li>`).join("")}</ul>` : ""}</details>`;
}
function mineHtml(v) {
  const m = v.mine, run = k => (m.jobs[k] || {}).state === "running", o = m.own;
  const harvest = v.type === "company" || v.type === "group";
  return `<div class="panel" id="prown"><h2 data-open>Own words</h2>
      <div class="row">${m.site ? `<button type="button" class="small" id="prownref"${run("own") ? " disabled" : ""}>Refresh</button><span class="small muted">${esc(m.site)}${o.checked ? ` · ${o.feeds && o.feeds.length ? `${o.feeds.length} feed${o.feeds.length === 1 ? "" : "s"}` : o.pages && o.pages.length ? "news pages, no feed" : "no feed or news page found"}` : ""}${o.read ? ` · read ${ago(o.read)}` : ""}</span>` : `<span class="small muted">No website</span>`}
        ${mineJob(m, "own")}${o.error ? `<span class="small err">${esc(o.error)}</span>` : ""}</div>
      ${minePosts(m.own_posts, true, "own")}</div>
    <div class="panel" id="prsoc"><h2 data-open>Social</h2>
      <div class="row"><button type="button" class="small" id="prfind"${run("find") ? " disabled" : ""}>Find accounts</button>
        <button type="button" class="small" id="prsocref"${run("social") || !m.accounts.length ? " disabled" : ""}>Refresh</button>${mineJob(m, "find")}${mineJob(m, "social")}</div>
      <div class="row" style="margin-top:8px"><input type="text" id="pracct" placeholder="Bluesky, Mastodon, Reddit, YouTube or Telegram link" aria-label="Account link" style="flex:1;min-width:200px"><button type="button" class="small" id="pracctadd">Add</button></div>
      ${m.accounts.length ? `<h3>Accounts</h3><ul class="prheld">${m.accounts.map(a => `<li><span class="badge">${esc(a.platform)}</span> <a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.handle)}</a>
        <span class="small muted">${a.via === "Wikidata" ? "Listed on Wikidata" : a.via === "you" ? "Confirmed by you" : esc(a.via)}${a.at ? ` · read ${ago(a.at)}` : ""}</span>${a.error ? ` <span class="small err">${esc(a.error)}</span>` : ""}
        <button type="button" class="small ghost" data-prunlink="${esc(a.url)}">Remove</button></li>`).join("")}</ul>` : ""}
      ${m.cands.length ? `<h3>Possible accounts <span class="small muted">${m.cands.length}</span></h3><ul class="prheld">${m.cands.map(c => `<li><span class="badge">${esc(c.site)}</span> <a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.url.replace(/^https?:\/\/(www\.)?/, ""))}</a>
        <button type="button" class="small" data-prok="${esc(c.id)}">Confirm</button><button type="button" class="small ghost" data-prno="${esc(c.id)}">Not them</button><br><span class="small muted">${esc(c.from)} · ${esc(c.why)}</span></li>`).join("")}</ul>` : ""}
      ${m.links.length ? `<h3>Linked profiles</h3><ul class="prheld">${m.links.map(x => `<li><span class="badge">${esc(x.site)}</span> <a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.url.replace(/^https?:\/\/(www\.)?/, ""))}</a> <span class="small muted">${esc(x.from)}</span>
        <button type="button" class="small ghost" data-prunlink="${esc(x.url)}">Remove</button></li>`).join("")}</ul>` : ""}
      ${m.accounts.length || m.social_posts.length ? minePosts(m.social_posts, true, "social") : ""}</div>
    ${m.handles.length || harvest ? `<div class="panel" id="prun"><h2 data-open>Usernames</h2>
      ${m.handles.length ? `<ul class="prheld">${m.handles.map(u => `<li><b>${esc(u.name)}</b> <span class="small muted">${esc(u.from)}</span>
        ${["sherlock", "maigret"].map(t => `<button type="button" class="small" data-prun="${t}" data-prunn="${esc(u.name)}"${!m.tools[t] || run(t) ? " disabled" : ""}>${UNL[t]}</button>`).join("")}
        <span class="small muted">${["sherlock", "maigret"].filter(t => u.runs[t]).map(t => `${UNL[t]} ${ago(u.runs[t].at)}: ${u.runs[t].found} found`).join(" · ")}</span></li>`).join("")}</ul>
        <div class="row">${!m.tools.sherlock || !m.tools.maigret ? `<span class="small muted">${["sherlock", "maigret"].filter(t => !m.tools[t]).map(t => UNL[t]).join(" and ")} not installed · <a href="#system">Settings</a></span>` : ""}${mineJob(m, "sherlock")}${mineJob(m, "maigret")}</div>` : ""}
      ${harvest ? `<h3>Domain</h3><div class="row"><button type="button" class="small" id="prharv"${!m.tools.harvester || !m.site || run("harvest") ? " disabled" : ""}>theHarvester</button>
        <span class="small muted">${m.site ? esc(m.site) : "No website"}${m.tools.harvester ? "" : ` · not installed · <a href="#system">Settings</a>`}${m.harvest ? ` · ${ago(m.harvest.at)}` : ""}</span>${mineJob(m, "harvest")}</div>
        ${m.harvest ? `<details><summary><b>Hosts</b> <span class="small muted">${m.harvest.hosts.length}</span></summary><p class="small">${m.harvest.hosts.map(esc).join(", ")}</p></details>
          <details><summary><b>Addresses</b> <span class="small muted">${m.harvest.emails.length}</span></summary><p class="small">${m.harvest.emails.map(esc).join(", ")}</p></details>` : ""}` : ""}</div>` : ""}`;
}
function mineWire(v) {
  const again = () => openProfile(v.id);
  const job = async (kind, what, q = {}, body = {}, label = "Run") => {
    if (!await askData(what, { id: v.id, ...q }, null, label)) return;
    try { await post(`/api/entity/job?id=${encodeURIComponent(v.id)}&kind=${kind}`, body); again(); } catch (e) { toast(e.message); } };
  const b = id => $("#" + id);
  if (b("prownref")) b("prownref").onclick = () => job("own", "entity_own", {}, {}, "Read");
  b("prfind").onclick = () => job("find", "entity_find", {}, {}, "Find");
  b("prsocref").onclick = () => job("social", "entity_social", {}, {}, "Read");
  b("pracctadd").onclick = async () => { const url = b("pracct").value.trim(); if (!url) return;
    if (!await askData("entity_account", { id: v.id, url }, null, "Add")) return;
    try { await post("/api/entity/account", { id: v.id, url }); toast("Account added"); again(); } catch (e) { toast(e.message); } };
  b("pracct").onkeydown = e => { if (e.key === "Enter") b("pracctadd").click(); };
  $$("#v-traces [data-prok], #v-traces [data-prno]").forEach(x => x.onclick = async () => {
    try { await post("/api/entity/confirm", { id: v.id, cid: x.dataset.prok || x.dataset.prno, yes: !!x.dataset.prok }); again(); } catch (e) { toast(e.message); } });
  $$("#v-traces [data-prunlink]").forEach(x => x.onclick = async () => {
    if (!await confirmDo("Remove it?", `<p>${esc(x.dataset.prunlink)}</p>`, "Remove")) return;
    try { await post("/api/entity/unlink", { id: v.id, url: x.dataset.prunlink }); again(); } catch (e) { toast(e.message); } });
  $$("#v-traces [data-prun]").forEach(x => x.onclick = () => job(x.dataset.prun, "entity_un", { tool: x.dataset.prun, name: x.dataset.prunn }, { name: x.dataset.prunn }, "Search"));
  if (b("prharv")) b("prharv").onclick = () => job("harvest", "entity_harvest", {}, {}, "Run");
}
/* ----- profiles: records ----- */
function recHtml(v) {
  const R = v.records, m = v.mine, run = (m.jobs.records || {}).state === "running", on = R.sources.filter(s => s.on);
  const facts = {}; R.groups.forEach(g => g.src === "wikidata" && g.records.forEach(r => { const i = r.title.indexOf(": ");
    if (r.kind === "fact" && r.title !== "Instance of: human") (facts[r.title.slice(0, i)] ||= []).push(r.title.slice(i + 2)); }));
  const maybe = r => r.fit === "possible" && r.verdict !== "yes";
  const rec = r => `<li>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>` : `<b>${esc(r.title)}</b>`}${r.amount ? ` <b>${esc(r.amount)}</b>` : ""}
      ${maybe(r) ? `<button type="button" class="small" data-prrok="${esc(r.rid)}">Confirm</button>` : ""}<button type="button" class="small ghost" data-prrno="${esc(r.rid)}">Not them</button><button type="button" class="small ghost" data-prnote="${esc(r.rid)}" data-prnotek="record" data-prnt="${esc(r.title)}">Note</button>
      <br><span class="small muted">${maybe(r) ? `<span class="badge">Possible</span> ` : ""}${r.at ? esc(dstamp(r.at)) + " · " : ""}${r.sub ? esc(r.sub) + " · " : ""}${esc(r.verdict === "yes" ? "confirmed by you" : r.why)}</span>
      ${v.notes.filter(q => q.pin && q.pin.ref === r.rid).map(q => `<div class="note small"><b>${q.kind === "analyst" ? "Analyst" : "Editor"}:</b> ${noteText(q.text)}</div>`).join("")}</li>`;
  return `<div class="panel" id="prrec"><h2 data-open>Records</h2>
    <div class="row"><button type="button" class="small${R.at ? "" : " primary"}" id="prrecref"${run || !on.length ? " disabled" : ""}>${R.at ? "Refresh" : "Find records"}</button>
      <span class="small muted">${R.at ? `Checked ${ago(R.at)}` : ""}</span>${mineJob(m, "records")}</div>
    <div class="row">${R.sources.map(s => s.on ? `<button type="button" class="small ghost" data-prrsrc="${s.id}"${run ? " disabled" : ""}>${esc(s.label)}${s.at ? ` <span class="muted">${n(s.n || 0)}</span>` : ""}${s.error ? ` <span class="err">${esc(s.error)}</span>` : ""}</button>`
      : `<span class="small muted">${esc(s.label)}: ${esc(s.off)}</span>`).join("")}${R.sources.some(s => !s.on && s.key) ? `<button type="button" class="small ghost" id="prrkeys">Free keys</button>` : ""}</div>
    ${Object.keys(facts).length ? `<dl class="prsum">${Object.entries(facts).map(([k, xs]) => `<dt>${esc(k)}</dt><dd>${esc(xs.join(", "))}</dd>`).join("")}</dl>` : ""}
    <h3>Identifiers</h3>
    ${R.ids.length ? `<ul class="prheld">${R.ids.map(x => `<li><span class="badge">${esc(x.label)}</span> <a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.v)}</a> <span class="small muted">${x.name ? esc(x.name) + " · " : ""}${x.via === "you" ? "Confirmed by you" : esc(x.via)}</span>
      <button type="button" class="small ghost" data-prridx="${esc(x.key)}">Remove</button></li>`).join("")}</ul>` : ""}
    ${R.cands.length ? `<h3>Possible identifiers <span class="small muted">${R.cands.length}</span></h3><ul class="prheld">${R.cands.map(c => `<li><span class="badge">${esc(c.label)}</span> <a href="${esc(c.link)}" target="_blank" rel="noopener">${esc(c.v)}</a> <b>${esc(c.name)}</b>
      <button type="button" class="small" data-prrid="${esc(c.id)}" data-yes="1">Confirm</button><button type="button" class="small ghost" data-prrid="${esc(c.id)}">Not them</button><br><span class="small muted">${esc(c.src)} · ${esc(c.why)}${c.sub ? " · " + esc(c.sub) : ""}</span></li>`).join("")}</ul>` : ""}
    <div class="row"><select id="prridk" aria-label="Kind of identifier">${R.id_keys.map(k => `<option value="${k.key}">${esc(k.label)}</option>`).join("")}</select><input type="text" id="prridv" aria-label="Identifier" style="flex:1;min-width:140px"><button type="button" class="small" id="prridadd">Add</button></div>
    ${R.groups.map(g => { const xs = g.src === "wikidata" ? g.records.filter(r => r.kind !== "fact") : g.records; return xs.length ? `<details${R.groups.length <= 3 ? " open" : ""}><summary><b>${esc(g.label)}</b> <span class="small muted">${xs.length}${g.more ? "+" + g.more : ""}${g.possible ? ` · ${g.possible} possible` : ""}</span></summary><ul class="prheld">${xs.map(rec).join("")}</ul></details>` : ""; }).join("")}
    ${R.left_out ? `<div class="row"><span class="small muted">${R.left_out} left out</span><button type="button" class="small ghost" id="prrback">Bring back</button></div>` : ""}</div>`;
}
function recWire(v) {
  const again = () => openProfile(v.id), b = id => $("#" + id);
  const go = async src => { if (!await askData("entity_records", src ? { id: v.id, src } : { id: v.id }, null, "Look")) return;
    try { await post(`/api/entity/job?id=${encodeURIComponent(v.id)}&kind=records`, src ? { src } : {}); again(); } catch (e) { toast(e.message); } };
  b("prrecref").onclick = () => go(null);
  if (b("prrkeys")) b("prrkeys").onclick = () => openSettings("Free keys");
  $$("#prrec [data-prrsrc]").forEach(x => x.onclick = () => go(x.dataset.prrsrc));
  const ids = async body => { try { await post("/api/entity/recid", { id: v.id, ...body }); again(); } catch (e) { toast(e.message); } };
  $$("#prrec [data-prrid]").forEach(x => x.onclick = () => ids({ cid: x.dataset.prrid, yes: !!x.dataset.yes }));
  $$("#prrec [data-prridx]").forEach(x => x.onclick = async () => { if (!await confirmDo("Remove it?", `<p>The records that came by it go with it.</p>`, "Remove")) return; ids({ key: x.dataset.prridx, remove: true }); });
  b("prridadd").onclick = () => { const val = b("prridv").value.trim(); if (val) ids({ key: b("prridk").value, v: val }); };
  b("prridv").onkeydown = e => { if (e.key === "Enter") b("prridadd").click(); };
  const verdict = async (rid, verdict) => { try { await post("/api/entity/record", { id: v.id, rid, verdict }); again(); } catch (e) { toast(e.message); } };
  $$("#prrec [data-prrok]").forEach(x => x.onclick = () => verdict(x.dataset.prrok, "yes"));
  $$("#prrec [data-prrno]").forEach(x => x.onclick = () => verdict(x.dataset.prrno, "no"));
  if (b("prrback")) b("prrback").onclick = () => verdict("*", "");
}
/* ----- profiles: background checks. Every hit is a possible match until confirmed. ----- */
function bgHtml(v) {
  const B = v.background; if (!B) return "";
  const m = v.mine, run = (m.jobs.background || {}).state === "running", on = B.sources.filter(s => s.on);
  const hit = r => { const yes = r.verdict === "yes";
    return `<li>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>` : `<b>${esc(r.title)}</b>`}${r.amount ? ` <b>${esc(r.amount)}</b>` : ""}
      ${yes ? "" : `<button type="button" class="small" data-bgok="${esc(r.rid)}">Confirm</button>`}<button type="button" class="small ghost" data-bgno="${esc(r.rid)}">Not them</button><button type="button" class="small ghost" data-prnote="${esc(r.rid)}" data-prnotek="record" data-prnt="${esc(r.title)}">Note</button>
      <br><span class="small muted"><span class="badge">${esc(B.kinds[r.kind] || r.kind)}</span> ${yes ? `<span class="badge">Confirmed</span>` : `<span class="badge">Possible${r.fit === "weak" ? ", weak" : ""}</span>`} ${r.at ? esc(dstamp(r.at)) + " · " : ""}${r.sub ? esc(r.sub) + " · " : ""}${r.matched ? `“${esc(r.matched)}” · ` : ""}${esc(r.why)}</span>
      ${v.notes.filter(q => q.pin && q.pin.ref === r.rid).map(q => `<div class="note small"><b>${q.kind === "analyst" ? "Analyst" : "Editor"}:</b> ${noteText(q.text)}</div>`).join("")}</li>`; };
  return `<div class="panel" id="prbg"><h2 data-open>Background</h2>
    <div class="row"><button type="button" class="small${B.at ? "" : " primary"}" id="prbgref"${run || !on.length ? " disabled" : ""}>${B.at ? "Refresh" : "Run checks"}</button>
      <span class="small muted">${B.at ? `Checked ${ago(B.at)}` : ""}</span>${mineJob(m, "background")}</div>
    <div class="row">${B.sources.map(s => s.on ? `<button type="button" class="small ghost" data-bgsrc="${s.id}"${run ? " disabled" : ""}>${esc(s.label)}${s.at ? ` <span class="muted">${n(s.n || 0)}</span>` : ""}${s.error ? ` <span class="err">${esc(s.error)}</span>` : ""}</button>`
      : `<span class="small muted">${esc(s.label)}: ${esc(s.off)}</span>`).join("")}${B.sources.some(s => !s.on && s.key) ? `<button type="button" class="small ghost" id="prbgkeys">Free keys</button>` : ""}</div>
    ${B.groups.map(g => `<details${g.confirmed || B.groups.length <= 2 ? " open" : ""}><summary><b>${esc(g.label)}</b> <span class="small muted">${g.hits.length}${g.more ? "+" + g.more : ""}${g.confirmed ? ` · ${g.confirmed} confirmed` : ""}${g.weak ? ` · ${g.weak} weak` : ""}</span></summary><ul class="prheld">${g.hits.map(hit).join("")}</ul></details>`).join("")}
    ${B.at && !B.groups.length ? `<p class="small muted">No possible matches.</p>` : ""}
    ${B.left_out ? `<div class="row"><span class="small muted">${B.left_out} left out</span><button type="button" class="small ghost" id="prbgback">Bring back</button></div>` : ""}</div>`;
}
function bgWire(v) {
  if (!v.background) return;
  const again = () => openProfile(v.id), b = id => $("#" + id);
  const go = async src => { if (!await askData("entity_background", src ? { id: v.id, src } : { id: v.id }, null, "Check")) return;
    try { await post(`/api/entity/job?id=${encodeURIComponent(v.id)}&kind=background`, src ? { src } : {}); again(); } catch (e) { toast(e.message); } };
  b("prbgref").onclick = () => go(null);
  if (b("prbgkeys")) b("prbgkeys").onclick = () => openSettings("Free keys");
  $$("#prbg [data-bgsrc]").forEach(x => x.onclick = () => go(x.dataset.bgsrc));
  const verdict = async (rid, verdict) => { try { await post("/api/entity/check", { id: v.id, rid, verdict }); again(); } catch (e) { toast(e.message); } };
  $$("#prbg [data-bgok]").forEach(x => x.onclick = () => verdict(x.dataset.bgok, "yes"));
  $$("#prbg [data-bgno]").forEach(x => x.onclick = () => verdict(x.dataset.bgno, "no"));
  if (b("prbgback")) b("prbgback").onclick = () => verdict("*", "");
}
/* ----- notes: editor and analyst, on a whole profile or trace or pinned to one of its articles ----- */
const NOTEK = { editor: "Editor notes", analyst: "Analyst notes" };
const noteWhen = x => `${tstamp(x.created)}${x.updated ? `, edited ${tstamp(x.updated)}` : ""}`;
const noteText = t => esc(t).replace(/\n/g, "<br>");
function notesHtml(notes, pins) {
  return `<div class="panels">${Object.entries(NOTEK).map(([k, label]) => { const xs = notes.filter(x => x.kind === k);
    return `<div><h3>${label} <span class="muted small">${xs.length}</span></h3>${xs.map(x => `<div class="note" data-note="${esc(x.id)}">
        <div class="small muted">${esc(noteWhen(x))}${x.pin ? ` · on ${esc(x.pin.label || x.pin.ref)}` : ""}</div><div>${noteText(x.text)}</div>
        <div class="row small" style="margin-top:4px"><button type="button" class="small ghost" data-noted="${esc(x.id)}">Edit</button><button type="button" class="small ghost danger" data-notex="${esc(x.id)}">Delete</button></div></div>`).join("")}
      <button type="button" class="small" data-notea="${k}">Add</button></div>`; }).join("")}</div>`;
}
function notesWire(root, owner, notes, pins, after) {
  root.querySelectorAll("[data-notea]").forEach(b => b.onclick = () => noteEdit(owner, null, b.dataset.notea, null, pins, after));
  root.querySelectorAll("[data-noted]").forEach(b => b.onclick = () => noteEdit(owner, notes.find(x => x.id === b.dataset.noted), null, null, pins, after));
  root.querySelectorAll("[data-notex]").forEach(b => b.onclick = async () => { if (!await confirmDo("Delete this note?", `<p>${noteText((notes.find(x => x.id === b.dataset.notex) || {}).text || "")}</p>`, "Delete")) return;
    await post(`/api/notes/delete?id=${encodeURIComponent(b.dataset.notex)}`); after(); });
}
async function noteEdit(owner, note, kind, pin, pins, after) {
  const cur = note || { kind: kind || "editor", text: "", pin };
  const pinOpts = (pins || []).filter(x => x.ref);
  const pinNow = cur.pin ? cur.pin.ref : "";
  if (!await confirmDo(note ? "Edit note" : "New note", `<div class="form">
      <label>Kind<select id="ntkind">${Object.entries(NOTEK).map(([k, l]) => `<option value="${k}"${k === cur.kind ? " selected" : ""}>${l.replace(" notes", " note")}</option>`).join("")}</select></label>
      ${pinOpts.length || cur.pin ? `<label>On<select id="ntpin"><option value="">The whole ${owner.startsWith("p:") ? "profile" : "trace"}</option>${(cur.pin && !pinOpts.some(x => x.ref === cur.pin.ref) ? [cur.pin] : []).concat(pinOpts).map(x => `<option value="${esc(x.ref)}"${x.ref === pinNow ? " selected" : ""}>${esc((x.label || x.ref).slice(0, 90))}</option>`).join("")}</select></label>` : ""}
      <label style="grid-column:1/-1">Note<textarea id="nttext" rows="6" maxlength="4000">${esc(cur.text)}</textarea></label></div>`, "Save")) return;
  const ref = $("#ntpin") ? $("#ntpin").value : "", all = (cur.pin ? [cur.pin] : []).concat(pinOpts), p = ref ? all.find(x => x.ref === ref) : null;
  try { await post("/api/notes/save", { id: note ? note.id : undefined, owner, kind: $("#ntkind").value, text: $("#nttext").value, pin: p ? { type: p.type || "article", ref: p.ref, label: p.label } : null });
    toast("Note saved"); after(); } catch (e) { toast(e.message); }
}
async function notThem(v, url, title) {
  let m = []; try { m = (await api(`/api/entity/marks?id=${v.id}&title=${encodeURIComponent(title)}`)).marks; } catch (_) {}
  if (!await confirmDo("Not them", `<p>${esc(title)}</p><div class="checks">${m.map((x, i) => `<label><input type="checkbox" data-ntm="${i}" checked><span>${esc(x)}</span></label>`).join("")}</div>
      <label class="small muted" style="display:grid;gap:4px;margin-top:8px">Also leave out<input type="text" id="ntmore" placeholder="Separate with commas"></label>`, "Not them")) return;
  const marks = m.filter((_, i) => document.querySelector(`[data-ntm="${i}"]`)?.checked).concat(($("#ntmore")?.value || "").split(",").map(x => x.trim()).filter(Boolean));
  try { await post("/api/entity/notthem", { id: v.id, url, marks }); toast(marks.length ? "Left out, with " + marks.join(", ") : "Left out"); openProfile(v.id); } catch (e) { toast(e.message); }
}
async function saveFrame() {
  const f = frameRead("prv"); if (f.mode === "custom" && (!f.from || !f.to)) return;
  try { await post("/api/entity/save", { id: PR.v.id, frame: f }); openProfile(PR.v.id); } catch (e) { toast(e.message); }
}
function keyHtml(k) {
  const st = { "not set": "Off", set: "Set", working: "Working", "wrong key": "Wrong key", "no api": "No API access" }[k.state];
  return `<div class="kyrow" data-ky="${esc(k.id)}"><div class="row"><b>${esc(k.label)}</b><span class="badge${k.state === "working" ? " ok" : ""}">${st}</span>
      <span class="small muted">${esc(k.unlocks)}</span><span class="spacer"></span><a class="small" href="${esc(k.link)}" target="_blank" rel="noopener">${esc(k.link_label || "Sign up")}</a>${k.link2 ? `<a class="small" href="${esc(k.link2)}" target="_blank" rel="noopener">${esc(k.link2_label || "More")}</a>` : ""}</div>
    <dl class="kyfacts small">${k.limits ? `<dt>Limits</dt><dd>${esc(k.limits)}${k.limits_src ? ` <a href="${esc(k.limits_src)}" target="_blank" rel="noopener">source</a>` : ""}</dd>` : ""}
      ${k.budget && k.budget.length ? `<dt>Used</dt><dd>${k.budget.map(b => `<span class="${b.used >= b.most ? "err" : ""}">${b.used} of ${b.most} this ${esc(b.window)}</span>`).join(" · ")} <span class="muted">(Piquet keeps to 80% of the limit)</span></dd>` : ""}
      ${k.life ? `<dt>Lasts</dt><dd>${esc(k.life)}${k.left != null ? ` · <b class="${k.left <= 7 ? "err" : ""}">${k.left} day${k.left === 1 ? "" : "s"} left</b>` : ""}</dd>` : ""}
      ${k.used && k.used.length ? `<dt>Used on</dt><dd>${k.used.map(u => `<a href="${esc(u.href)}">${esc(u.label)}</a>`).join(" · ")}</dd>` : ""}</dl>
    ${k.how && k.how.length ? `<details class="kyhow"${k.state === "not set" ? " open" : ""}><summary class="small">How to get it</summary><ol class="small">${k.how.map(x => `<li>${esc(x)}</li>`).join("")}
      <li>${k.fields.length > 1 ? "Fill in the boxes below" : `Paste it in ${esc(k.fields[0].label)} below`}, press Save, then Test. Working means it is on.</li></ol></details>` : ""}
    <div class="form">${k.fields.map(f => `<label>${esc(f.label)}<input type="${f.key === "key" || f.key === "password" ? "password" : f.key === "email" ? "email" : "text"}" data-kyf="${f.key}" autocomplete="off" value="${esc(f.key === "key" || f.key === "password" ? "" : f.shown)}" placeholder="${(f.key === "key" || f.key === "password") && f.set ? esc(f.shown) : ""}"></label>`).join("")}</div>
    <div class="row"><button type="button" class="small" data-kysave>Save</button><button type="button" class="small" data-kytest${k.state === "not set" ? " disabled" : ""}>Test</button>
      ${k.state !== "not set" ? `<button type="button" class="small ghost" data-kyclear>Clear</button>` : ""}<span class="small muted">${esc(k.detail || "")}</span></div>
    ${k.id === "acled" ? `<div class="row"><label class="small" style="display:grid;gap:4px">Import an ACLED export (CSV or Excel)<input type="file" accept=".csv,.xlsx,.txt" data-acimp></label>
      <button type="button" class="small ghost" data-acpull${k.state === "working" ? "" : " disabled"}>Read now</button><span class="small muted" data-acst></span></div>` : ""}</div>`;
}
// ACLED: what is kept, a hand-downloaded export to import (Open accounts), and a read now (Research accounts).
async function acledRow(row) {
  const st = row.querySelector("[data-acst]"), show = a => { st.textContent = a.rows ? `${a.rows.toLocaleString()} events kept, ${a.first} to ${a.last}${a.error ? " · " + a.error : ""} · ${a.cite}` : (a.error || "No events kept yet."); };
  try { show(await api("/api/keys/acled")); } catch (_) {}
  row.querySelector("[data-acimp]").onchange = async e => { const f = e.target.files[0]; if (!f) return; st.textContent = "Reading the file…";
    try { const d = await api(`/api/keys/acled/import?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } });
      toast(`${d.kept.toLocaleString()} events kept${d.skipped ? `, ${d.skipped} without a place left out` : ""}`); show(d.status); } catch (err) { st.textContent = err.message; } e.target.value = ""; };
  row.querySelector("[data-acpull]").onclick = async () => { if (!await askData("acledpull", {}, null, "Read now")) return; st.textContent = "Reading ACLED…";
    try { const d = await post("/api/keys/acled/pull"); toast(`${d.kept.toLocaleString()} events read`); show(d.status); } catch (err) { st.textContent = err.message; } };
}
async function keysTab() {
  const box = $("#keysbox"); if (!box) return;
  let d; try { d = await api("/api/keys"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  box.innerHTML = d.keys.map(keyHtml).join("");
  box.querySelectorAll("[data-ky]").forEach(row => {
    const id = row.dataset.ky, k = d.keys.find(x => x.id === id);
    const read = () => Object.fromEntries([...row.querySelectorAll("[data-kyf]")].map(x => [x.dataset.kyf, x.value]).filter(([f, v]) => f !== "key" || v.trim()));
    row.querySelector("[data-kysave]").onclick = async () => { try { await post("/api/keys", { id, ...read() }); toast("Saved"); keysTab(); } catch (e) { toast(e.message); } };
    const cl = row.querySelector("[data-kyclear]"); if (cl) cl.onclick = async () => { await post("/api/keys", { id, ...Object.fromEntries(k.fields.map(f => [f.key, ""])) }); keysTab(); };
    if (id === "acled") acledRow(row);
    row.querySelector("[data-kytest]").onclick = async () => { if (!await askData("keytest", { id }, null, "Test")) return;
      try { await post(`/api/keys/test?id=${id}`); } catch (e) { toast(e.message); } keysTab(); };
  });
}
async function openTrace(id) {
  let v;
  try { v = await api(`/api/trace?id=${encodeURIComponent(id)}`); } catch (e) { $("#v-traces").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  const same = TR.v && TR.v.trace.id === id;
  if (!same) { rlStop(); TR.chg = null; TR.rl = null; }
  TR.v = v;
  const last = v.stats.latest || v.stats.first;
  if (!same || TR.T == null || TR.T >= (TR.vLast || 0)) TR.T = last;
  TR.vLast = last;
  renderTrace();
}
const trTime = ts => ts ? tstamp(ts) : "–";
// The Timeline as a popup that plays by itself: the reports per period, the heat map and the newest
// reports, all sized to the screen, with nothing to scroll or tap while it plays.
const TL = { T: 0, play: null, speed: 1 };
function tlOpen() { const v = TR.v, st = v.stats; if (!st || !st.reports) return; Object.assign(TL, { t0: st.first, t1: Math.max(st.latest || st.first, st.first + 60), T: st.first });
  $("#tldlg").showModal(); tlDraw(); if (calmMotion()) { TL.T = TL.t1; tlDraw(); $("#tlplay").textContent = "Play"; } else tlRun(); }
function tlRun() { clearInterval(TL.play); $("#tlplay").textContent = "Pause"; const step = (TL.t1 - TL.t0) / 240;
  TL.play = setInterval(() => { if (!$("#tldlg").open) { clearInterval(TL.play); TL.play = null; return; } TL.T = Math.min(TL.t1, TL.T + step * TL.speed); tlDraw();
    if (TL.T >= TL.t1) { clearInterval(TL.play); TL.play = null; $("#tlplay").textContent = "Play again"; } }, 80); }
function tlDraw() { const v = TR.v, t0 = TL.t0, T = TL.T, upto = v.docs.filter(d => d.published <= T + 1), span = Math.max(3600, TL.t1 - t0), hrs = Math.ceil(span / 3600) + 1, step = Math.max(1, Math.ceil(hrs / 120));
  const bins = Array(Math.ceil(hrs / step)).fill(0); v.docs.forEach(d => { const i = Math.floor((d.published - t0) / 3600 / step); if (i >= 0 && i < bins.length) bins[i]++; });
  const mx = Math.max(1, ...bins), cut = Math.floor((T - t0) / 3600 / step);
  const day0 = new Date(t0 * 1000); day0.setHours(0, 0, 0, 0); const days = Math.min(60, Math.floor((TL.t1 * 1000 - day0) / 864e5) + 1), grid = Array.from({ length: days }, () => Array(24).fill(0));
  v.docs.forEach(d => { const dt = new Date(d.published * 1000), di = Math.floor((dt - day0) / 864e5); if (di >= 0 && di < days) grid[di][dt.getHours()]++; }); const gm = Math.max(1, ...grid.flat());
  const outlets = new Set(upto.map(d => d.source)).size, fresh = T - 3 * 3600 * Math.max(1, step);
  $("#tlh").textContent = `${trTime(T)} · ${upto.length} of ${v.docs.length} reports, ${outlets} outlet${outlets === 1 ? "" : "s"}`;
  $("#tlb").innerHTML = `<div class="small muted">Reports every ${step === 1 ? "hour" : step + " hours"}, ${esc(trTime(t0))} to ${esc(trTime(TL.t1))}</div>
    <div class="tlbars" style="height:${Math.round(innerHeight * .34)}px">${bins.map((c, i) => `<i style="height:${c / mx * 100}%" class="${i > cut ? "after" : ""}"></i>`).join("")}</div>
    <div class="heat" style="grid-template-columns:auto repeat(24,1fr);--hc:${Math.max(3, Math.min(14, Math.floor(innerHeight * .28 / days)))}px">${grid.map((row, di) => { const dd = new Date(day0.getTime() + di * 864e5);
      return `<span class="hd">${days > 20 && di % Math.ceil(days / 12) ? "" : dd.getDate() + " " + MON[dd.getMonth()]}</span>` + row.map((c, h) => `<i style="--a:${c ? .15 + .85 * c / gm : 0};height:var(--hc)" class="${dd.getTime() / 1000 + h * 3600 > T ? "after" : ""}"></i>`).join(""); }).join("")}</div>
    <div class="tllist">${upto.slice().reverse().slice(0, 400).map(d => `<button type="button" class="trrowbtn${d.published >= fresh ? " new" : ""}" data-tldoc="${esc(d.url)}"><span class="muted">${esc(trTime(d.published))}</span> · <b>${esc(d.source)}</b> · ${esc(d.title)}</button>`).join("") || `<div class="muted">The first report has not come in yet.</div>`}</div>`; }
// A report in the timeline opens its own view in the trace (what it said, its edits, who took from it, the lean
// of each change); Back comes to the timeline where it was.
$("#tlb").addEventListener("click", e => { const b = e.target.closest("[data-tldoc]"); if (!b) return; clearInterval(TL.play); TL.play = null;
  const back = { popup: true, tab: TR.tab, T: TL.T }; $("#tldlg").close(); trArticle(b.dataset.tldoc, back); });
function trArticle(url, back) { TR.back = back || null; TR.tab = "Changes"; TR.chg = url; TR.rl = null; TR.rlS = 0; const box = $("#trbody"); if (box) box.dataset.rl = ""; renderTrace(); }
function trGoBack() { const b = TR.back; if (!b) return; TR.back = null; rlStop(); TR.chg = null; TR.tab = b.tab || "Overview"; renderTrace();
  if (b.ch) { chOpen(b.url, b.at); return; }
  if (b.popup) { const st = TR.v.stats; Object.assign(TL, { t0: st.first, t1: Math.max(st.latest || st.first, st.first + 60), T: b.T }); $("#tldlg").showModal(); tlDraw(); $("#tlplay").textContent = "Play"; } }
$("#tlplay").onclick = () => { if (TL.play) { clearInterval(TL.play); TL.play = null; $("#tlplay").textContent = "Play"; } else { if (TL.T >= TL.t1) TL.T = TL.t0; tlRun(); } };
$("#tlspeed").onchange = e => { TL.speed = +e.target.value; };
$("#tldlg").addEventListener("close", () => { clearInterval(TL.play); TL.play = null; });
// The original report, marked by every source that took from it, played through time: as each one
// comes in, the book turns to the page it took from and shows what it copied, reworded and added.
const MK = { d: null, T: 0, off: new Set(), play: null, speed: 1, pages: [], at: 0, seen: new Set() };
async function mkOpen(url) { const t = TR.v.trace; let d; try { d = await api(`/api/trace/marks?id=${encodeURIComponent(t.id)}&url=${encodeURIComponent(url || "")}`); } catch (e) { toast(e.message); return; }
  if (d.none) { toast("No report in this trace has been read in full yet."); return; }
  Object.assign(MK, { d, off: new Set(), seen: new Set(), at: 0, t0: d.published, t1: Math.max(d.published + 60, ...d.sources.map(r => r.published)) }); MK.T = MK.t0;
  if (!$("#mkdlg").open) $("#mkdlg").showModal(); mkHead(); mkPaginate(); if (calmMotion()) { MK.T = MK.t1; mkDraw(); $("#mkplay").textContent = "Play"; } else { mkDraw(); mkRun(); } }
function mkHead() { const d = MK.d, n = d.sources.length, top = Object.entries(d.counts).sort((a, b) => b[1] - a[1])[0], seg = top && d.segs.find(x => String(x.id) === top[0]);
  $("#mkh").textContent = `${d.source}: ${d.title}`;
  $("#mkpick").innerHTML = d.choices.map(c => `<option value="${esc(c.url)}"${c.url === d.url ? " selected" : ""}>${esc(trTime(c.published))} · ${esc(c.source)}</option>`).join("");
  const outlets = [...new Set(d.sources.map(r => r.source))];
  $("#mkbar").innerHTML = `<span class="small">${n ? `${n} of ${d.read} reports read in full took from it.` : "No other report read in full took from it."}${seg ? ` Most taken: “${esc(seg.text.slice(0, 120))}${seg.text.length > 120 ? "…" : ""}”, ${top[1] === n ? `by every one of them` : `by ${top[1]} of ${n}`}.` : ""}</span>
    <button type="button" id="mkplay">Pause</button><select id="mkspeed" aria-label="Speed"><option value="0.5">½×</option><option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select>
    <input type="range" id="mkt" min="0" max="1000" value="0" aria-label="Time"><span class="small" id="mkdate"></span><button type="button" id="mkprev">‹</button><span class="small" id="mkpg"></span><button type="button" id="mknext">›</button>
    <div class="mkchips"><button type="button" data-mkall="1">All</button><button type="button" data-mknone="1">None</button>${outlets.map(o => `<button type="button" data-mkso="${esc(o)}">${esc(o)}</button>`).join("")}</div>`;
  $("#mkplay").onclick = () => { if (MK.play) { clearInterval(MK.play); MK.play = null; $("#mkplay").textContent = "Play"; } else { if (MK.T >= MK.t1) { MK.T = MK.t0; MK.seen.clear(); } mkRun(); } };
  $("#mkspeed").onchange = e => { MK.speed = +e.target.value; };
  $("#mkt").oninput = e => { MK.T = MK.t0 + (MK.t1 - MK.t0) * e.target.value / 1000; MK.seen = new Set(MK.d.sources.filter(r => r.published <= MK.T).map(r => r.url)); mkDraw(); };
  $("#mkprev").onclick = () => { MK.at = Math.max(0, MK.at - mkPer()); mkDraw(); }; $("#mknext").onclick = () => { MK.at = Math.min(MK.pages.length - 1, MK.at + mkPer()); mkDraw(); };
  $("#mkbar").querySelectorAll("[data-mkso],[data-mkall],[data-mknone]").forEach(b => b.onclick = () => { const D = b.dataset;
    if (D.mkall) MK.off.clear(); else if (D.mknone) outlets.forEach(o => MK.off.add(o)); else if (MK.off.has(D.mkso)) MK.off.delete(D.mkso); else MK.off.add(D.mkso); mkDraw(); }); }
const mkPer = () => $("#mkbook").clientWidth >= 1000 ? 2 : 1;
// The original set out on pages the size of the screen, two side by side when there is room.
function mkPaginate() { const box = $("#mkbook"), per = mkPer(), W = Math.min(640, Math.floor((box.clientWidth - 32 - 18 * (per - 1)) / per)), H = box.clientHeight - 24; MK.pages = [];
  box.innerHTML = ""; let pg = null; const fresh = () => { pg = document.createElement("div"); pg.className = "mkpage"; pg.style.width = W + "px"; pg.style.height = H + "px"; box.appendChild(pg); MK.pages.push(pg); return pg; };
  fresh(); MK.d.segs.forEach(sg => { const sp = document.createElement("span"); sp.className = "sg"; sp.dataset.id = sg.id; sp.textContent = sg.text + " "; pg.appendChild(sp);
    if (pg.scrollHeight > pg.clientHeight + 1 && pg.childNodes.length > 1) { pg.removeChild(sp); fresh().appendChild(sp); } });
  MK.pages.forEach((p, i) => { const n = document.createElement("span"); n.className = "pn"; n.textContent = `${i + 1} / ${MK.pages.length}`; p.appendChild(n); }); }
function mkRun() { clearInterval(MK.play); $("#mkplay").textContent = "Pause"; const step = (MK.t1 - MK.t0) / 300;
  MK.play = setInterval(() => { if (!$("#mkdlg").open) { clearInterval(MK.play); MK.play = null; return; } MK.T = Math.min(MK.t1, MK.T + step * MK.speed); mkDraw();
    if (MK.T >= MK.t1) { clearInterval(MK.play); MK.play = null; $("#mkplay").textContent = "Play again"; } }, 100); }
function mkDraw() { const d = MK.d, T = MK.T, on = d.sources.filter(r => r.published <= T && !MK.off.has(r.source)), used = {}, chg = {};
  on.forEach(r => { r.used.forEach(i => (used[i] = used[i] || []).push(r.source)); r.changed.forEach(c => (chg[c.id] = chg[c.id] || []).push(`${r.source}: “${c.text}”`)); });
  const vat = i => (d.versions[i] || {}).at || 0, nu = Math.max(1, on.length);
  // The newest source to come in, in the filter: the book turns to what it took.
  const fresh = on.filter(r => !MK.seen.has(r.url)); fresh.forEach(r => MK.seen.add(r.url)); const last = fresh[fresh.length - 1];
  const hot = last ? new Set([...last.used, ...last.changed.map(c => c.id)]) : null;
  MK.pages.forEach(pg => pg.querySelectorAll("span.sg").forEach(sp => { const id = +sp.dataset.id, sg = d.segs.find(x => x.id === id) || {}, u = used[id] || [], c = chg[id] || [];
    sp.classList.toggle("mu", !!u.length); sp.style.setProperty("--a", (.18 + .62 * u.length / nu).toFixed(2)); sp.classList.toggle("mc", !!c.length);
    sp.classList.toggle("mi", sg.v0 > 0 && vat(sg.v0) <= T); sp.classList.toggle("md", sg.v1 != null && vat(sg.v1) <= T); if (hot) sp.classList.toggle("mh", hot.has(id));
    let sup = sp.querySelector("sup"); if (u.length > 1) { if (!sup) { sup = document.createElement("sup"); sp.appendChild(sup); } sup.textContent = u.length; } else if (sup) sup.remove();
    sp.title = [u.length ? `Taken by ${u.join(", ")}` : "", c.length ? `Reworded by ${c.join("; ")}` : "", sg.v0 > 0 ? "Added in an edit of the original" : "", sg.v1 != null ? "Taken out in an edit of the original" : ""].filter(Boolean).join("\n"); }));
  if (last) { const first = [...last.used, ...last.changed.map(c => c.id)].map(id => MK.pages.findIndex(p => p.querySelector(`span.sg[data-id="${id}"]`))).filter(i => i >= 0).sort((a, b) => a - b)[0];
    if (first != null) MK.at = first - (first % mkPer());
    $("#mknote").innerHTML = `<b>${esc(trTime(last.published))} · ${esc(last.source)}</b>${last.credited ? ` <span class="badge ok">credits ${esc(d.source)}</span>` : ""} took ${last.used.length} sentence${last.used.length === 1 ? "" : "s"}, reworded ${last.changed.length}${last.added_n ? `, and added ${last.added_n}${last.added[0] ? `: “${esc(last.added[0])}”` : ""}` : ""}. <a href="${esc(last.url)}" target="_blank" rel="noopener noreferrer">${esc(last.title)}</a>`; }
  else if (!on.length) $("#mknote").innerHTML = `<span class="muted">${esc(trTime(d.published))} · ${esc(d.source)} publishes. The sources that took from it appear as the time comes.</span>`;
  const per = mkPer(); MK.pages.forEach((p, i) => { p.hidden = !(i >= MK.at && i < MK.at + per); });
  $("#mkdate").textContent = trTime(T); $("#mkt").value = Math.round((T - MK.t0) / Math.max(1, MK.t1 - MK.t0) * 1000);
  $("#mkpg").textContent = `${MK.at + 1}${per > 1 && MK.at + 1 < MK.pages.length ? `–${MK.at + 2}` : ""} of ${MK.pages.length}`; }
$("#mkpick").onchange = e => mkOpen(e.target.value);
// How the headline changed, and figures as they appeared: the original report, and every change to the story in
// time order, one step at a time (Play or the slider): an outlet citing the original (the passages it took
// light up), a headline changing, a figure first appearing, an edit caught, the original edited. Each step can
// open its report's own view; Back comes to this step again.
const CH = { d: null, steps: [], at: 0, play: null, speed: 1 };
async function chOpen(url, at) { const v = TR.v, t = v.trace; let d = null;
  try { d = await api(`/api/trace/marks?id=${encodeURIComponent(t.id)}&url=${encodeURIComponent(url || "")}`); } catch (_) { d = null; }
  if (d && d.none) d = null;
  CH.d = d; CH.steps = chSteps(v, d); CH.at = Math.max(0, Math.min(at || 0, CH.steps.length - 1));
  $("#chpick").innerHTML = d ? d.choices.map(c => `<option value="${esc(c.url)}"${c.url === d.url ? " selected" : ""}>${esc(trTime(c.published))} · ${esc(c.source)}</option>`).join("") : "";
  $("#chpick").hidden = !d; $("#chs").max = Math.max(0, CH.steps.length - 1);
  $("#chtext").innerHTML = d ? `<p class="small" style="font-family:sans-serif;color:#5B6576;margin:0 0 8px"><b>${esc(d.source)}</b> · ${esc(trTime(d.published))} · the original</p>` + d.segs.map(sg => `<span class="sg" data-id="${sg.id}">${esc(sg.text)} </span>`).join("")
    : `<p class="muted" style="font-family:sans-serif">No report in this trace has been read in full yet, so the steps show headlines, figures and edits only.</p>`;
  if (!$("#chdlg").open) $("#chdlg").showModal(); chDraw(); }
function chSteps(v, d) { const url = n => (v.docs[n] || {}).url || "", out = [], norm = x => (x || "").toLowerCase().replace(/\W+/g, " ").trim();
  if (d) out.push({ t: d.published, k: "Original", who: d.source, url: d.url, txt: `publishes the original: “${d.title}”` });
  let last = "";
  v.headlines.slice().sort((a, b) => a.ts - b.ts).forEach(h => { if (norm(h.title) !== last) { out.push({ t: h.ts, k: "Headline", who: h.source, url: url(h.n), txt: `headline: “${h.title}”`, head: h.title }); last = norm(h.title); } });
  v.figures.forEach(f => out.push({ t: f.ts, k: "Figure", who: f.source, url: url(f.n), txt: `first gives ${f.figure}`, fig: f.figure }));
  v.edits.forEach(e => out.push({ t: e.at, k: "Edit", who: e.source, url: url(e.n), txt: `edits its report${e.was_title ? `: headline was “${e.was_title}”, now “${e.title}”` : ""}${(e.removed || []).length ? `, ${e.removed.length} sentence${e.removed.length === 1 ? "" : "s"} out` : ""}${(e.added || []).length ? `, ${e.added.length} in` : ""}`, head: e.was_title ? e.title : "" }));
  if (d) { d.sources.forEach(r => out.push({ t: r.published, k: "Cites", who: r.source, url: r.url, txt: `${r.credited ? `credits ${d.source} and ` : ""}takes ${r.used.length} sentence${r.used.length === 1 ? "" : "s"}, rewords ${r.changed.length}${r.added_n ? `, adds ${r.added_n}` : ""}`, src: r }));
    (d.versions || []).slice(1).forEach((x, i) => out.push({ t: x.at, k: "Original edited", who: d.source, url: d.url, txt: `the original is edited${x.title && x.title !== d.title ? `: headline now “${x.title}”` : ""}`, ver: i + 1, head: x.title && x.title !== d.title ? x.title : "" })); }
  return out.sort((a, b) => a.t - b.t || (a.k === "Original" ? -1 : 1)); }
function chDraw() { const v = TR.v, d = CH.d, S = CH.steps, cur = S[CH.at], upto = S.slice(0, CH.at + 1), T = cur ? cur.t : 0;
  $("#chs").value = CH.at; $("#chn").textContent = S.length ? `${CH.at + 1} of ${S.length} · ${trTime(T)}` : "No changes yet";
  const heads = upto.filter(x => x.head), now = heads.length ? heads[heads.length - 1].head : d ? d.title : (v.headlines[0] || {}).title || "";
  const figs = upto.filter(x => x.fig);
  $("#chtop").innerHTML = `<h3>Headline</h3><div class="chhead">${esc(now)}</div>${heads.slice(0, -1).reverse().map(h => `<p class="chold"><s>${esc(h.head)}</s> · ${esc(h.who)}, ${esc(trTime(h.t))}</p>`).join("")}
    <h3>Figures as they appeared</h3>${figs.length ? figs.map(f => `<span class="chfig${f === cur ? " new" : ""}" title="${esc(f.who)}, ${esc(trTime(f.t))}">${esc(f.fig)} <span class="muted small">${esc(f.who)}</span></span>`).join("") : `<p class="small muted">None yet.</p>`}
    <h3>Who cites the original</h3>${upto.filter(x => x.k === "Cites").map(x => `<p class="chold"><b>${esc(x.who)}</b> ${esc(trTime(x.t))}</p>`).join("") || `<p class="small muted">No one yet.</p>`}`;
  $("#chstep").innerHTML = cur ? `<span class="chk">${esc(cur.k)}</span><span><b>${esc(trTime(cur.t))} · ${esc(cur.who)}</b> ${esc(cur.txt)}</span>${cur.url ? `<button type="button" class="small" id="chopen">Open ${esc(cur.who)}'s report</button>` : ""}` : "";
  if ($("#chopen")) $("#chopen").onclick = () => { chStop(); const back = { ch: true, url: d ? d.url : "", at: CH.at, tab: "Changes" }; $("#chdlg").close(); trArticle(cur.url, back); };
  if (!d) return;
  // The original as of this step: what the outlets so far took and reworded, its own edits so far; this step's passages outlined.
  const on = upto.filter(x => x.k === "Cites").map(x => x.src), used = {}, chg = {}, nu = Math.max(1, on.length);
  on.forEach(r => { r.used.forEach(i => (used[i] = used[i] || []).push(r.source)); r.changed.forEach(c => (chg[c.id] = chg[c.id] || []).push(r.source)); });
  const vat = i => (d.versions[i] || {}).at || 0, hot = cur && cur.src ? new Set([...cur.src.used, ...cur.src.changed.map(c => c.id)]) : new Set();
  let first = null;
  $("#chtext").querySelectorAll("span.sg").forEach(sp => { const id = +sp.dataset.id, sg = d.segs.find(x => x.id === id) || {}, u = used[id] || [], c = chg[id] || [];
    sp.classList.toggle("mu", !!u.length); sp.style.setProperty("--a", (.18 + .62 * u.length / nu).toFixed(2)); sp.classList.toggle("mc", !!c.length);
    sp.classList.toggle("mi", sg.v0 > 0 && vat(sg.v0) <= T); sp.classList.toggle("md", sg.v1 != null && vat(sg.v1) <= T); sp.classList.toggle("mh", hot.has(id));
    if (hot.has(id) && !first) first = sp;
    sp.title = [u.length ? `Taken by ${u.join(", ")}` : "", c.length ? `Reworded by ${c.join(", ")}` : "", sg.v0 > 0 ? "Added in an edit of the original" : "", sg.v1 != null ? "Taken out in an edit of the original" : ""].filter(Boolean).join("\n"); });
  if (first) first.scrollIntoView({ block: "center", behavior: "smooth" }); }
function chStop() { clearInterval(CH.play); CH.play = null; $("#chplay").textContent = "Play"; }
$("#chplay").onclick = () => { if (CH.play) return chStop(); if (CH.at >= CH.steps.length - 1) CH.at = 0; $("#chplay").textContent = "Pause";
  CH.play = setInterval(() => { if (!$("#chdlg").open || CH.at >= CH.steps.length - 1) return chStop(); CH.at++; chDraw(); }, 1600 / CH.speed); chDraw(); };
$("#chspeed").onchange = e => { CH.speed = +e.target.value; if (CH.play) { chStop(); $("#chplay").click(); } };
$("#chs").oninput = e => { chStop(); CH.at = +e.target.value; chDraw(); };
$("#chpick").onchange = e => { chStop(); chOpen(e.target.value, 0); };
$("#chdlg").addEventListener("close", chStop);
$("#mkdlg").addEventListener("close", () => { clearInterval(MK.play); MK.play = null; });
addEventListener("resize", () => { if ($("#mkdlg").open && MK.d) { mkPaginate(); mkDraw(); } });
function renderTrace() {
  const v = TR.v, t = v.trace, st = v.stats, o = v.origin;
  const TR_HOLDS = { Overview: "Figures, likely origin, first report, most credited", Timeline: "Reports by the hour, the day's heat map, every report in order",
    Citations: "Who credits whom", Spread: "Where it was reported, by country", Changes: "How the headline changed, figures as they appeared",
    Reports: "Every report, with a filter", "PROSE Reports": "Pages built from the trace", Notes: "Editor and analyst notes", "Cork board": "The trace's cork board" };
  const TABS = ["Overview", "Timeline", "Citations", "Spread", "Changes", "Reports", "PROSE Reports", "Notes", "Cork board"];
  const t0 = st.first, t1 = Math.max(st.latest || t0, t0 + 60);
  const meta = `Words: ${t.words.join(", ")} (${t.need === 1 ? "any one" : `${t.need} or more`}). ${t.frame_text}. ` + (t.status === "active" ? `${t.wait ? `Not searched yet: ${t.wait.why}${t.wait.at ? ` Around ${new Date(t.wait.at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.` : ""}` : `Last run ${ago(t.last_run)}`}, ends after ${t.quiet ? `${t.quiet} quiet day${t.quiet === 1 ? "" : "s"}` : "you end it"}. About ${st.est_mb} MB a run.${t.gdelt_held ? " GDELT turned the last search away; it searches again next run." : ""}` : (t.end_reason || "") + (t.ended ? ` ${ago(t.ended)}.` : ""));
  $("#v-traces").innerHTML = `<div class="vhead trhead"><div class="trtitle"><p class="small trcrumb" style="margin:0"><a href="#traces">Traces and profiles</a></p><h1>${esc(t.title)}</h1>
      <p class="trmeta" title="${esc(meta)}"><span class="badge${t.status === "active" ? " ok" : ""}">${t.status === "active" ? "Running" : "Ended"}</span> ${esc(meta)}</p></div>
      ${TR.back ? `<button type="button" class="small primary" id="trgoback">← Back to ${TR.back.popup ? "the timeline" : TR.back.ch ? "the changes" : esc(TR.back.tab)}</button>` : ""}<span class="spacer"></span><details class="tract"${innerWidth > 760 ? " open" : ""}><summary class="small">Actions</summary><div class="tractb"><p class="trmeta2 small muted">${esc(meta)}</p>
      ${starBtn("trace", t.id, t.title)}<button type="button" class="small" id="tredit">Edit</button><button type="button" class="small" id="trbase">Run baseline again</button>
      <button type="button" class="small" id="trrun"${t.status === "active" ? "" : " disabled"}>Run now</button>
      <button type="button" class="small" id="trend">${t.status === "active" ? "End trace" : "Resume"}</button>
      <select id="trnotes" class="small" aria-label="Notes in the Markdown">${[["both", "Both notes"], ["editor", "Editor notes"], ["analyst", "Analyst notes"], ["none", "No notes"]].map(([k, l]) => `<option value="${k}"${(TR.notes || "both") === k ? " selected" : ""}>${l}</option>`).join("")}</select>
      <a class="small" id="trmd" href="/api/trace/export?id=${esc(t.id)}&format=md&notes=${TR.notes || "both"}">Markdown</a><a class="small" href="/api/trace/export?id=${esc(t.id)}&format=json">JSON</a>
      ${sbBtns(`data-sbt="${esc(t.title)}" data-sbu="${esc(location.hash)}" data-sbh="Trace: ${esc(meta)}"`)}<button type="button" class="small" id="trrep">Make report</button><button type="button" class="small danger" id="trdel">Delete…</button></div></details></div>
    ${st.reports && !(TR.tab === "Changes" && TR.chg) ? `<div class="trslider"><button type="button" class="small" id="trplay" aria-label="Play the story from the first report">${TR.play ? "Pause" : "Play"}</button>
      <input type="range" id="trT" min="${Math.floor(t0)}" max="${Math.ceil(t1)}" step="60" value="${Math.round(TR.T)}" aria-label="Show the story as of">
      ${speedSel("trspeed", TR.speed)}<span class="small"><b id="trTl">${esc(trTime(TR.T))}</b> <span class="muted" id="trTn"></span></span></div>` : ""}
    <div class="tabstrip cards">${TABS.map(x => `<button type="button" data-trtab="${x}" data-cmh="${TR_HOLDS[x] || ""}" class="${TR.tab === x ? "cur" : ""}">${x}</button>`).join("")}</div>
    <div id="trbody"></div>`;
  $$("#v-traces [data-trtab]").forEach(b => b.onclick = () => { if (b.dataset.trtab === "Cork board") { boardOpen("t:" + t.id, t.title); return; } TR.back = null; TR.tab = b.dataset.trtab; if (TR.tab !== "Changes") rlStop(); if (TR.tab === "Changes") TR.chg = null; renderTrace(); if (TR.tab === "Timeline") tlOpen(); if (TR.tab === "Changes") chOpen(); });
  if ($("#trgoback")) $("#trgoback").onclick = trGoBack;
  $("#tredit").onclick = () => { $("#treb").innerHTML = trEditHtml(); trEditBind(); $("#tredlg").showModal(); };
  $("#trbase").onclick = () => { $("#trbb").innerHTML = trFrameHtml({ mode: "preset", days: 30 }, "trbf");
    trFrameWire("trbf"); $("#trbmsg").textContent = ""; $("#trbdlg").showModal(); };
  const sp = $("#trspeed"); if (sp) sp.onchange = () => { TR.speed = +sp.value; };
  $("#trnotes").onchange = () => { TR.notes = $("#trnotes").value; $("#trmd").href = `/api/trace/export?id=${encodeURIComponent(t.id)}&format=md&notes=${TR.notes}`; };
  $("#trrun").onclick = async () => { if (!await askData("trace", { id: t.id })) return; try { await post(`/api/trace/run?id=${t.id}`); toast("Running. New reports show in a few minutes."); } catch (e) { toast(e.message); } };
  $("#trend").onclick = async () => { await post(`/api/trace/${t.status === "active" ? "end" : "resume"}?id=${t.id}`); toast(t.status === "active" ? "Trace ended. Everything gathered is kept." : "Trace running again."); openTrace(t.id); };
  $("#trrep").onclick = () => mrOpen("t:" + t.id);
  $("#trdel").onclick = async () => { if (!await confirmDo("Delete this trace?", `<p>Every report, text and version it gathered is deleted. Export it first to keep a copy.</p>`, "Delete", "DELETE")) return;
    await post(`/api/trace/delete?id=${t.id}`); toast("Trace deleted"); location.hash = "#traces"; };
  const sl = $("#trT");
  if (sl) {
    sl.oninput = () => { TR.T = +sl.value; trBody(); };
    $("#trplay").onclick = () => {
      if (TR.play) { clearInterval(TR.play); TR.play = null; $("#trplay").textContent = "Play"; return; }
      if (TR.T >= t1) TR.T = t0;
      $("#trplay").textContent = "Pause";
      TR.play = setInterval(() => { if (view() !== "traces" || !$("#trT")) { clearInterval(TR.play); TR.play = null; return; }
        TR.T = Math.min(t1, TR.T + (t1 - t0) / 120 * TR.speed); $("#trT").value = TR.T; trBody();
        if (TR.T >= t1) { clearInterval(TR.play); TR.play = null; $("#trplay").textContent = "Play"; } }, 120);
    };
  }
  trBody();
}
function trBody() {
  const v = TR.v, st = v.stats, T = TR.T, upto = v.docs.filter(d => d.published <= T + 0.5);
  const lab = $("#trTl"); if (lab) { lab.textContent = trTime(T); $("#trTn").textContent = `· ${upto.length} of ${v.docs.length} reports, ${new Set(upto.map(d => d.source)).size} outlets`; }
  const box = $("#trbody"), tab = TR.tab;
  if (!(tab === "Changes" && TR.chg)) box.dataset.rl = "";
  if (!v.docs.length) { box.innerHTML = `<div class="empty">No reports yet. ${v.trace.wait ? trWait(v.trace.wait) + " " : ""}The first run searches ${esc(v.trace.frame_text.toLowerCase())} and takes a few minutes${v.trace.runs ? ". Nothing matched: try fewer or broader words with Edit" : ""}.</div>${trEditHtml()}`; trEditBind(); return; }
  const outs = new Set(upto.map(d => d.source)).size;
  const G = {
    Timeline: [{ v: n(upto.length), l: "reports so far" }, { v: n(outs), l: "outlets so far" }, { v: n(st.peak_n || 0), l: "in the busiest hour" }, { v: durTxt((st.latest || st.first) - st.first), l: "from first to latest" }],
    Citations: [{ v: n(st.cited.length), l: "outlets credited" }, st.cited[0] && { v: esc(st.cited[0][0]), l: `most credited, ${n(st.cited[0][1])} times` }, { v: st.wire_share + "%", l: "credit AP, Reuters or AFP" }],
    Spread: [{ v: n(st.countries), l: "countries" }, { v: n(st.outlets), l: "outlets" }, { v: n(upto.length), l: "reports so far" }],
    Changes: [{ v: n(v.headlines.length), l: "headlines" }, { v: n(v.figures.length), l: "figures" }, { v: n(st.edits), l: "edits caught", cls: st.edits ? "bad" : "" }],
    Reports: [{ v: n(st.reports), l: "reports" }, { v: n(st.read), l: "read in full" }, { v: st.per_day, l: "reports a day" }],
    Notes: [{ v: n((v.notes || []).length), l: "notes" }] };
  const glance = G[tab] ? tabSlim(G[tab]) : "";
  if (tab === "Overview") {
    const o = v.origin, od = o && o.n != null ? v.docs[o.n] : null, fd = v.docs[0];
    const mx = Math.max(1, ...st.cited.map(x => x[1]));
    box.innerHTML = `<div class="kpis trk">
        <div class="kpi"><b>${n(st.reports)}</b><span>reports</span></div><div class="kpi"><b>${n(st.outlets)}</b><span>outlets</span></div>
        <div class="kpi"><b>${n(st.countries)}</b><span>countries</span></div><div class="kpi"><b>${n(st.read)}</b><span>read in full</span></div>
        <div class="kpi"><b style="font-size:18px">${durTxt(st.to5)}</b><span>to reach 5 outlets</span></div><div class="kpi"><b style="font-size:18px">${durTxt(st.half)}</b><span>to half of all reports</span></div>
        <div class="kpi"><b>${st.per_day}</b><span>reports a day</span></div><div class="kpi"><b>${st.wire_share}%</b><span>credit AP, Reuters or AFP</span></div>
        <div class="kpi${st.edits ? " IMMEDIATE" : ""}"><b>${n(st.edits)}</b><span>edits caught</span></div><div class="kpi"><b>${n(st.pictures || 0)}</b><span>pictures, ${n(st.pictures_shared || 0)} shared</span></div></div>
      <div class="trov trfill">
        <div class="panel">${od || fd ? picU("", (od || fd).url, "big") : ""}<h3>Likely origin</h3>${o ? `<p style="margin:0"><b style="font-size:17px">${esc(o.outlet)}</b></p><p class="small muted" style="margin:2px 0 8px">${esc(o.why)}</p>` : ""}
          ${od ? `<p class="small"><span class="muted">${esc(trTime(od.published))}${od.dateline ? " · " + esc(od.dateline) : ""}</span><br><a href="#" data-trdoc="${esc(od.url)}">${esc(od.title)}</a></p>` : ""}
          ${fd && (!od || fd.url !== od.url) ? `<h3>First report found</h3><p class="small"><span class="muted">${esc(trTime(fd.published))} · ${esc(fd.source)}${fd.country ? " · " + esc(fd.country) : ""}</span><br><a href="#" data-trdoc="${esc(fd.url)}">${esc(fd.title)}</a></p>` : ""}
          ${(v.outliers || []).length ? `<details class="small"><summary>Set aside: ${v.outliers.length} outside the story</summary><ul>${v.outliers.map(x => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a> <span class="muted">${esc(x.source)} · ${esc(x.why)}</span></li>`).join("")}</ul></details>` : ""}
          </div>
        <div class="panel"><h3>Most credited</h3>${st.cited.length ? `<div class="bars">${st.cited.map(([k, c]) => `<div><span title="${esc(k)}">${esc(k)}</span><i style="width:${Math.max(4, c / mx * 100)}%"></i><span class="muted num">${c}</span></div>`).join("")}</div>`
          : `<p class="small muted">No report read so far credits another outlet.</p>`}
          <h3>Life so far</h3><dl class="statgrid"><dt>First</dt><dd>${esc(trTime(st.first))}</dd><dt>Latest</dt><dd>${esc(trTime(st.latest))}</dd>
            <dt>Busiest hour</dt><dd>${st.peak_hour ? `${esc(trTime(st.peak_hour))}, ${st.peak_n} reports` : "–"}</dd><dt>To 10 outlets</dt><dd>${durTxt(st.to10)}</dd></dl></div>
      </div>`;
  } else if (tab === "Timeline") {
    const t0 = st.first, span = Math.max(3600, (st.latest || t0) - t0), hrs = Math.ceil(span / 3600) + 1, step = Math.max(1, Math.ceil(hrs / 120));
    const bins = Array(Math.ceil(hrs / step)).fill(0); v.docs.forEach(d => bins[Math.floor((d.published - t0) / 3600 / step)]++);
    const mx = Math.max(1, ...bins), cut = Math.floor((T - t0) / 3600 / step);
    // Lifecycle heat map: a row a day, a column an hour.
    const day0 = new Date(t0 * 1000); day0.setHours(0, 0, 0, 0);
    const days = Math.min(60, Math.floor(((st.latest || t0) * 1000 - day0) / 864e5) + 1), grid = Array.from({ length: days }, () => Array(24).fill(0));
    v.docs.forEach(d => { const dt = new Date(d.published * 1000), di = Math.floor((dt - day0) / 864e5); if (di >= 0 && di < days) grid[di][dt.getHours()]++; });
    const gm = Math.max(1, ...grid.flat());
    const hc = Math.max(3, Math.min(14, Math.floor((box.clientHeight || 500) * .32 / Math.max(1, days))));
    box.innerHTML = glance + `<div class="trtlg trfill"><div style="min-height:0;display:flex;flex-direction:column"><div class="small muted">Reports every ${step === 1 ? "hour" : step + " hours"}, ${esc(trTime(t0))} to ${esc(trTime(st.latest))}</div>
      <div class="timeline trbars" style="flex:1;min-height:0">${bins.map((c, i) => `<i style="height:${c / mx * 100}%" class="${i > cut ? "after" : ""}" title="${esc(trTime(t0 + i * step * 3600))}: ${c} reports"></i>`).join("")}</div>
</div>
      <div class="heat" style="grid-template-columns:auto repeat(24,1fr);--hc:${hc}px"><span></span>${Array.from({ length: 24 }, (_, h) => `<span class="hh">${h % 6 ? "" : pad(h)}</span>`).join("")}
        ${grid.map((row, di) => { const dd = new Date(day0.getTime() + di * 864e5); return `<span class="hd">${dd.getDate()} ${MON[dd.getMonth()]}</span>` + row.map((c, h) => {
          const at = dd.getTime() / 1000 + h * 3600; return `<i style="--a:${c ? .15 + .85 * c / gm : 0};height:var(--hc)" class="${at > T ? "after" : ""}" title="${dd.getDate()} ${MON[dd.getMonth()]} ${pad(h)}:00: ${c} reports"></i>`; }).join(""); }).join("")}</div>
      <div class="trscroll">${upto.slice().reverse().map(d => `<button type="button" class="trrowbtn" data-trart="${esc(d.url)}"><span class="muted">${esc(trTime(d.published))}</span> · <b>${esc(d.source)}</b> · ${esc(d.title)}</button>`).join("")}</div></div>`;
    box.querySelectorAll("[data-trart]").forEach(b => b.onclick = () => trArticle(b.dataset.trart, { tab: "Timeline" }));
  } else if (tab === "Citations") {
    box.innerHTML = glance + `<div class="trcg trfill">${trFirstLine()}<div class="row small"><button type="button" class="small" id="cgfull">Full screen</button></div><div class="trgraph" id="trcgbox"></div></div>`;
    const g = $("#trcgbox"); g.innerHTML = trGraph(upto, { w: g.clientWidth, h: g.clientHeight, bare: true });
    $("#cgfull").onclick = () => cgOpen(upto);
  }
  else if (tab === "Spread") { box.innerHTML = glance + `<div class="trsp trfill"><div class="trmapwrap"><canvas id="trmap" aria-label="Where the story was reported"></canvas></div><div id="trcountries"></div></div>`; trMap(upto); }
  else if (tab === "Changes" && TR.chg) { if (box.dataset.rl !== TR.chg) { box.dataset.rl = TR.chg; rlLoad(TR.chg, true); } return; }
  else if (tab === "Changes") {
    const hd = v.headlines.filter(h => h.ts <= T + 1), fg = v.figures.filter(f => f.ts <= T + 1);
    box.innerHTML = glance + `<div class="row"><button type="button" class="primary" id="chgo">How the headline changed, and figures as they appeared</button><button type="button" id="mkgo">Original, marked by every source</button></div>
      <div class="trov trfill"><div class="panel"><h3>How the headline changed</h3>${hd.length ? `<ol class="small trlist">${hd.map(h => `<li><span class="muted">${esc(trTime(h.ts))} · ${esc(h.source)}</span><br>${esc(h.title)}</li>`).join("")}</ol>` : `<p class="small muted">–</p>`}</div>
      <div class="panel"><h3>Figures as they appeared</h3>${fg.length ? `<ul class="small trlist">${fg.map(f => `<li><b>${esc(f.figure)}</b> <span class="muted">first in ${esc(f.source)}, ${esc(trTime(f.ts))}</span></li>`).join("")}</ul>` : `<p class="small muted">No figures in the reports read so far.</p>`}</div></div>`;
    $("#chgo").onclick = () => chOpen();
    $("#mkgo").onclick = () => mkOpen();
  } else if (tab === "PROSE Reports") {
    // Built by hand from everything the trace holds; the slider leaves it as it is.
    const own = "t:" + v.trace.id;
    if (!box.querySelector(`[data-encth="${CSS.escape(own)}"]`)) { box.innerHTML = `<div class="trfill scroll"><div class="encbox" data-encth="${esc(own)}"></div></div>`; encFill(box.querySelector("[data-encth]"), own); }
    return;
  } else if (tab === "Notes") {
    box.innerHTML = glance + `<div class="trfill scroll">${notesHtml(v.notes || [])}</div>`;
    notesWire(box, "t:" + v.trace.id, v.notes || [], v.docs.map(d => ({ type: "article", ref: d.url, label: `${d.source}: ${d.title}` })), () => openTrace(v.trace.id));
    return;
  } else box.innerHTML = glance + `<input type="search" id="trq" placeholder="Filter reports" aria-label="Filter reports" style="width:min(340px,100%)"><div class="trfill scroll">${trList(v.docs, true)}</div>`;
  box.querySelectorAll("[data-trart]").forEach(a => { if (!a.onclick) a.onclick = e => { e.preventDefault(); trArticle(a.dataset.trart, { tab }); }; });
  box.querySelectorAll("[data-trdoc]").forEach(a => a.onclick = e => { e.preventDefault(); trArticle(a.dataset.trdoc, { tab }); });
  box.querySelectorAll("[data-trchg]").forEach(b => b.onclick = () => { TR.chg = b.dataset.trchg; TR.rl = null; TR.rlS = 0; box.dataset.rl = ""; renderTrace(); });
  const q = $("#trq"); if (q) q.oninput = () => { const k = q.value.toLowerCase(); box.querySelectorAll(".trrow").forEach(r => r.hidden = k && !r.textContent.toLowerCase().includes(k)); };
  box.querySelectorAll("[data-trn]").forEach(c => c.addEventListener("click", () => trArticle(v.docs[+c.dataset.trn].url, { tab })));
}
/* ----- an article's change document: the original, each later version over it, what outlets took from it ----- */
const SPEEDS = [0.5, 1, 2, 4];
const speedSel = (id, cur) => `<select id="${id}" class="small" aria-label="Speed">${SPEEDS.map(x => `<option value="${x}"${x === cur ? " selected" : ""}>${x}×</option>`).join("")}</select>`;
const SVGI = p => `<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true">${p}</svg>`;
const LEANI = {
  dem: [SVGI('<path fill="currentColor" d="M2.5 8.5h7l1.6-2.4.7-3.1.9 3 .8-2.6.6 3.3v2.4l-1.8.9v3.5h-1.4v-2.8H5.4v2.8H4v-2.9l-1.5-1.1z"/>'), "Leans Democrat (left)"],
  rep: [SVGI('<path fill="currentColor" d="M1.5 9.2C1.5 6 4 4.2 7 4.2c2.6 0 4.6 1.3 5.1 3.4h1.4c.6 0 1 .5 1 1v3.1c0 .6-.9.6-.9 0V9.3h-1.3v3.5h-1.6v-2.4H5.2v2.4H3.6V10.4l-2.1-.2z"/>'), "Leans Republican (right)"],
  ind: [SVGI('<circle cx="8" cy="8" r="6.3" fill="none" stroke="currentColor" stroke-width="1.6"/><path fill="currentColor" d="M7.1 4.6h1.8v6.8H7.1z"/>'), "Leans Independent, or loaded with no clear side"] };
const STANCEI = {
  for: [SVGI('<path fill="currentColor" d="M2 7h2.4v7H2zM5.4 13.8V7.2l2.8-4.9c.9 0 1.5.7 1.4 1.6L9.2 6.6h3.9c.9 0 1.6.8 1.4 1.7l-1 4.6c-.2.6-.7 1-1.3 1z"/>'), "For the story's subject"],
  against: [SVGI('<path fill="currentColor" d="M2 2h2.4v7H2zM5.4 2.2v6.6l2.8 4.9c.9 0 1.5-.7 1.4-1.6L9.2 9.4h3.9c.9 0 1.6-.8 1.4-1.7l-1-4.6c-.2-.6-.7-1-1.3-1z"/>'), "Against the story's subject"] };
const rlIcons = c => `<span class="rlic l-${c.lean}" title="${esc(LEANI[c.lean][1])}">${LEANI[c.lean][0]}</span>${c.stance ? `<span class="rlic s-${c.stance}" title="${esc(STANCEI[c.stance][1])}">${STANCEI[c.stance][0]}</span>` : ""}`;
const RLTYPES = { removed: "Removed", added: "Added", kept: "Kept", bias: "Bias" }, RLLEANS = { dem: "Dem", rep: "Rep", ind: "Ind" }, RLSTANCE = { for: "For", against: "Against" };
function rlStop() { clearInterval(TR.rlPlay); TR.rlPlay = null; }
function rlFilters() { return TR.rlF || (TR.rlF = { types: Object.keys(RLTYPES), leans: Object.keys(RLLEANS), stance: [...Object.keys(RLSTANCE), "none"], outlet: "", from: "", to: "", min: 0, speed: 1 }); }
async function rlLoad(url, ask) {
  const t = TR.v.trace, box = $("#trbody"); if (!box) return;
  if (!TR.rl || TR.rl.url !== url) box.innerHTML = `${loaderHtml()}`;
  let d; try { d = await api(`/api/trace/redline?id=${encodeURIComponent(t.id)}&url=${encodeURIComponent(url)}`); } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  if (TR.chg !== url) return;
  const grew = TR.rl && TR.rl.url === url && TR.rl.versions.length !== d.versions.length;
  TR.rl = d; if (grew) TR.rlS = 0;
  rlDraw();
  if (d.wayback.running) setTimeout(() => { if (TR.chg === url && TR.tab === "Changes") rlLoad(url); }, 3000);
  else if (ask && !d.wayback.at) rlWayback(url);
}
async function rlWayback(url) {
  if (!await askData("wayback", { id: TR.v.trace.id, url }, null, "Look")) return;
  try { await post(`/api/trace/wayback?id=${encodeURIComponent(TR.v.trace.id)}&url=${encodeURIComponent(url)}`); toast("Looking in the Wayback Machine"); setTimeout(() => rlLoad(url), 1500); }
  catch (e) { toast(e.message); }
}
function rlSteps(d, F) {
  const day = ts => new Date(ts * 1000).toISOString().slice(0, 10), inR = ts => (!F.from || day(ts) >= F.from) && (!F.to || day(ts) <= F.to);
  const out = [{ at: d.versions[0] ? d.versions[0].at : d.first_read, v: 0 }];
  d.versions.slice(1).forEach(v => { if (inR(v.at)) out.push({ at: v.at, v: v.i }); });
  d.cites.forEach((c, j) => { if (inR(c.at) && (!F.outlet || c.outlet === F.outlet)) out.push({ at: c.at, c: j }); });
  return [out[0], ...out.slice(1).sort((a, b) => a.at - b.at)];
}
function rlDraw() {
  const d = TR.rl, F = rlFilters(), box = $("#trbody"); if (!d || !box) return;
  const steps = rlSteps(d, F); TR.rlS = Math.max(0, Math.min(TR.rlS, steps.length - 1));
  const upto = steps.slice(0, TR.rlS + 1), k = Math.max(0, ...upto.filter(x => x.v != null).map(x => x.v)), cur = steps[TR.rlS];
  const cites = upto.filter(x => x.c != null).map(x => d.cites[x.c]), nc = {};
  cites.forEach(c => c.segs.forEach(i => { nc[i] = (nc[i] || 0) + 1; }));
  const top = Math.max(0, ...Object.values(nc)), vdate = i => d.versions[i] ? trTime(d.versions[i].at) : "";
  const coms = d.comments.filter(c => c.v <= k && F.leans.includes(c.lean) && F.stance.includes(c.stance || "none") && F.types.includes("bias"));
  const bySeg = {}; coms.forEach((c, i) => { c.n = i + 1; (bySeg[c.seg] = bySeg[c.seg] || []).push(c); });
  const shown = d.segs.filter(sg => sg.v0 <= k);
  const segHtml = sg => {
    const removed = sg.v1 != null && sg.v1 <= k, added = sg.v0 > 0, n = nc[sg.id] || 0, cls = [], tip = [];
    if (removed) { if (F.types.includes("removed")) { cls.push("rl-del"); tip.push(`Removed ${vdate(sg.v1)}`); } }
    else {
      if (F.min && n < F.min) cls.push("rl-dim");
      else if (n && n === top && F.types.includes("kept")) { cls.push("rl-top"); tip.push(`The most-cited passage: ${n} outlet${n === 1 ? "" : "s"}`); }
      else if (cites.length && !n && !added && F.types.includes("removed")) { cls.push("rl-nr"); tip.push("Never repeated by an outlet that cited it"); }
      else if (!added && F.types.includes("kept")) { cls.push("rl-kept"); tip.push(n ? `Kept in every version, repeated by ${n}` : "Kept in every version"); }
      if (added && F.types.includes("added")) { cls.push("rl-add"); tip.push(`Added ${vdate(sg.v0)}`); }
    }
    const marked = sg.words && (removed || added) && cls.length;
    const words = marked ? sg.words.map(([w, ch]) => ch ? `<b class="rlw">${esc(w)}</b>` : esc(w)).join(" ") : esc(sg.text);
    const cm = (bySeg[sg.id] || []).map(c => `<a href="#" class="rlcm" data-rlc="${c.n}" title="${esc(d.rules[c.rule] || c.rule)}">${rlIcons(c)}<sup>${c.n}</sup></a>`).join("");
    return `<span class="rl ${cls.join(" ")}" data-rlseg="${sg.id}"${tip.length ? ` title="${esc(tip.join(". "))}"` : ""}>${words}</span>${added && !removed && F.types.includes("added") ? `<sup class="rld">${esc(vdate(sg.v0))}</sup>` : ""}${cm}`;
  };
  const paras = []; shown.forEach((sg, i) => { if (i % 4 === 0) paras.push([]); paras[paras.length - 1].push(segHtml(sg)); });
  const title = (d.versions[k] || {}).title || d.title, t0 = (d.versions[0] || {}).title || d.title;
  const tcm = (bySeg.title || []).map(c => `<a href="#" class="rlcm" data-rlc="${c.n}">${rlIcons(c)}<sup>${c.n}</sup></a>`).join("");
  const wb = d.wayback || {}, chip = (on, k2, v, l) => `<button type="button" data-rlf="${k2}" data-v="${v}" class="${on ? "on" : ""}" aria-pressed="${on}">${l}</button>`;
  const what = cur.v != null && cur.v > 0 ? `Version ${cur.v + 1} of ${d.versions.length}` : cur.c != null ? `${esc(d.cites[cur.c].outlet)} cites it` : "As first captured";
  box.innerHTML = trPicNote(d.url) + `<div class="rlhead"><a href="#" id="rlback" class="small">All articles</a>
      <div class="rlt">${title !== t0 && F.types.includes("removed") ? `<s class="rl rl-del">${esc(t0)}</s><br>` : ""}<span class="${title !== t0 && F.types.includes("added") ? "rl rl-add" : ""}">${esc(title)}</span>${tcm}</div>
      <p class="small muted">${esc(d.source)} · first captured ${esc(trTime(d.versions[0] ? d.versions[0].at : d.first_read))} · <a href="${esc(d.url)}" target="_blank" rel="noopener noreferrer">Open ↗</a></p></div>
    <div class="trslider"><button type="button" class="small" id="rlplay">${TR.rlPlay ? "Pause" : "Play"}</button>
      <input type="range" id="rlT" min="0" max="${steps.length - 1}" step="1" value="${TR.rlS}" aria-label="Step through the versions and citations">${speedSel("rlspeed", F.speed)}
      <span class="small"><b>${esc(trTime(cur.at))}</b> <span class="muted">· ${what} · step ${TR.rlS + 1} of ${steps.length}</span></span></div>
    <div class="rlvers">${d.versions.map(v => `<button type="button" class="small${v.i === k ? " on" : ""}" data-rlv="${v.i}"><b>${v.i + 1}</b> ${v.src === "wayback" ? "Wayback " : ""}${esc(trTime(v.at))}${v.updated ? ` <span class="muted">· outlet updated ${esc(trTime(v.updated))}</span>` : ""}</button>`).join("")}
      <span class="small muted">${wb.running ? "Looking in the Wayback Machine…" : wb.at ? `Wayback ${ago(wb.at)}: ${wb.found} archived before the first read, ${wb.kept} kept${wb.error ? ` (${esc(wb.error)})` : ""}` : ""}</span>
      ${!wb.running ? `<button type="button" class="small ghost" id="rlwb">${wb.at ? "Look again" : "Look in the Wayback Machine"}</button>` : ""}</div>
    <div class="rlfil"><div class="chips">${Object.entries(RLTYPES).map(([k2, l]) => chip(F.types.includes(k2), "types", k2, l)).join("")}</div>
      <div class="chips">${Object.entries(RLLEANS).map(([k2, l]) => chip(F.leans.includes(k2), "leans", k2, `<span class="rlic l-${k2}">${LEANI[k2][0]}</span>${l}`)).join("")}</div>
      <div class="chips">${Object.entries(RLSTANCE).map(([k2, l]) => chip(F.stance.includes(k2), "stance", k2, `<span class="rlic s-${k2}">${STANCEI[k2][0]}</span>${l}`)).join("")}</div>
      <select id="rlout" aria-label="Outlet"><option value="">Every outlet</option>${d.outlets.map(o => `<option${o === F.outlet ? " selected" : ""}>${esc(o)}</option>`).join("")}</select>
      <label class="small">From <input type="date" id="rlfrom" value="${esc(F.from)}"></label><label class="small">To <input type="date" id="rlto" value="${esc(F.to)}"></label>
      <label class="small">Cited at least <input type="number" id="rlmin" min="0" max="50" value="${F.min}" style="width:4.5em"></label></div>
    <div class="rlwrap"><article class="rldoc">${paras.map(p => `<p>${p.join(" ")}</p>`).join("") || `<p class="muted">${esc(d.title)}</p>`}
        ${d.legacy && d.edits.length ? `<h3>Edits caught before versions were kept whole</h3>${d.edits.map(e => `<div class="small"><b>${esc(trTime(e.at))}</b>${(e.removed || []).map(x => `<p class="del">− ${esc(x)}</p>`).join("")}${(e.added || []).map(x => `<p class="ins">+ ${esc(x)}</p>`).join("")}</div>`).join("")}` : ""}</article>
      <aside class="rlside">${coms.length ? `<h3>Comments</h3><ol class="rlcoms">${coms.map(c => `<li data-rlcl="${c.n}"><div>${rlIcons(c)} <b>${esc(d.rules[c.rule] || c.rule)}</b> <span class="muted small">${esc(trTime(c.at))}</span></div>
          ${c.before ? `<div class="small"><s>${esc(c.before)}</s></div>` : ""}<div class="small">${esc(c.after)}</div></li>`).join("")}</ol>` : ""}
        <h3>Cited by</h3>${cites.length ? `<ul class="rlcites">${cites.map(c => `<li><b>${esc(c.outlet)}</b> <span class="muted small">${esc(trTime(c.at))} · ${esc(c.how)}</span>${c.passage ? `<div class="small">“${esc(c.passage)}”</div>` : ""}<a href="#" class="small" data-trdoc="${esc(c.url)}">${esc(c.title)}</a></li>`).join("")}</ul>` : `<p class="small muted">–</p>`}
        <div class="rlkey small"><span><i class="rl rl-del">Removed</i></span><span><i class="rl rl-nr">Never repeated</i></span><span><i class="rl rl-kept">Kept</i></span><span><i class="rl rl-top">Most cited</i></span><span><i class="rl rl-add">Added</i></span></div></aside></div>`;
  $("#rlback").onclick = e => { e.preventDefault(); rlStop(); TR.chg = null; TR.rl = null; renderTrace(); };
  const sl = $("#rlT"); sl.oninput = () => { TR.rlS = +sl.value; rlDraw(); };
  $("#rlspeed").onchange = e => { F.speed = +e.target.value; if (TR.rlPlay) { rlStop(); rlRun(); } };
  $("#rlplay").onclick = () => { if (TR.rlPlay) { rlStop(); rlDraw(); return; } if (TR.rlS >= steps.length - 1) TR.rlS = 0; rlRun(); rlDraw(); };
  box.querySelectorAll("[data-rlv]").forEach(b => b.onclick = () => { const i = steps.findIndex(x => x.v === +b.dataset.rlv); if (i >= 0) { TR.rlS = i; rlDraw(); } });
  box.querySelectorAll("[data-rlf]").forEach(b => b.onclick = () => { const a = F[b.dataset.rlf], v = b.dataset.v; F[b.dataset.rlf] = a.includes(v) ? a.filter(x => x !== v) : [...a, v]; rlDraw(); });
  $("#rlout").onchange = e => { F.outlet = e.target.value; rlDraw(); };
  $("#rlfrom").onchange = e => { F.from = e.target.value; rlDraw(); }; $("#rlto").onchange = e => { F.to = e.target.value; rlDraw(); };
  $("#rlmin").onchange = e => { F.min = Math.max(0, +e.target.value || 0); rlDraw(); };
  const wbb = $("#rlwb"); if (wbb) wbb.onclick = () => rlWayback(d.url);
  box.querySelectorAll("[data-rlc]").forEach(a => a.onclick = e => { e.preventDefault(); const li = box.querySelector(`[data-rlcl="${a.dataset.rlc}"]`); if (li) { li.scrollIntoView({ block: "nearest" }); li.classList.add("hot"); setTimeout(() => li.classList.remove("hot"), 1200); } });
  box.querySelectorAll("[data-trdoc]").forEach(a => a.onclick = e => { e.preventDefault(); trDoc(a.dataset.trdoc); });
}
function rlRun() {
  const F = rlFilters();
  TR.rlPlay = setInterval(() => {
    if (view() !== "traces" || !TR.rl || !$("#rlT")) { rlStop(); return; }
    const n = rlSteps(TR.rl, F).length;
    if (TR.rlS >= n - 1) { rlStop(); rlDraw(); return; }
    TR.rlS++; rlDraw();
  }, 1100 / (F.speed || 1));
}
function trList(docs, all) {
  const t0 = TR.v.stats.first;
  return `<div class="list">${docs.map(d => `<div class="li trrow"><div class="lm">${esc(trTime(d.published))} <span class="faint">${d.published - t0 < 60 ? "first" : "+" + durTxt(d.published - t0)}</span> · <b>${esc(d.source)}</b>${d.country ? " · " + esc(d.country) : ""}${d.dateline ? " · dateline " + esc(d.dateline) : ""}${d.via === "gdelt" ? ` · <span class="faint">via GDELT</span>` : ""}
      ${d.edits ? ` <span class="badge up">edited ${d.edits}x</span>` : ""}${d.n === (TR.v.origin || {}).n ? ` <span class="badge ok">origin</span>` : ""}</div>
    <a class="lt" href="#" data-trdoc="${esc(d.url)}">${esc(d.title)}</a>${d.cites.length ? `<div class="small muted">Credits ${esc(d.cites.join(", "))}</div>` : ""}${!d.has_text && d.error ? `<div class="small faint">Not read: ${esc(d.error)}</div>` : !d.has_text ? `<div class="small faint">Headline only</div>` : ""}</div>`).join("")}</div>`;
}
// The story's map of who reported and who credits whom: time runs left to right, one lane per outlet in
// the order they first reported; a line runs from a report back to the report it credits.
// A report's picture in its own view: the first to carry it, the same as others, or not the one in what it credits.
function trPicNote(url) { const v = TR.v, d = (v.docs || []).find(x => x.url === url), P = d && d.pic; if (!P) return "";
  const fd = v.docs[P.first] || {}, n = (v.pictures || []).find(g => g.first === P.group);
  const lines = [P.own ? (P.shared ? `First to carry this picture; ${n ? n.n - 1 : ""} later report${n && n.n - 1 === 1 ? "" : "s"} used it too (${esc((n ? n.outlets.slice(1, 6) : []).join(", "))})` : "Its own picture: no other report used it")
      : `The same picture ${esc(fd.source)} carried first, ${esc(trTime(fd.published))}`];
  (P.cited || []).forEach(c => lines.push(c.same ? `Credits ${esc(c.outlet)} and uses its picture` : `<b>Credits ${esc(c.outlet)} but uses a different picture</b>`));
  if (P.credit) lines.push(`Photo credit on the page: ${esc(P.credit)}`);
  return `<div class="trpic"><img alt="" src="/api/trace/pic?id=${encodeURIComponent(v.trace.id)}&u=${encodeURIComponent(url)}" onerror="this.remove()"><div class="small">${lines.map(x => `<div>${x}</div>`).join("")}</div></div>`; }
// Who credits whom, both ways, from the reports up to the time.
function trWho(docs) { const by = {}, of = {}; docs.forEach(d => (d.cites || []).forEach(c => { (by[d.source] = by[d.source] || {})[c] = (by[d.source][c] || 0) + 1; (of[c] = of[c] || {})[d.source] = (of[c][d.source] || 0) + 1; }));
  const row = (k, m) => `<tr><td><b>${esc(k)}</b></td><td>${Object.entries(m).sort((a, b) => b[1] - a[1]).map(([o, n]) => `${esc(o)}${n > 1 ? ` <span class="muted">${n}</span>` : ""}`).join(", ")}</td></tr>`;
  if (!Object.keys(of).length) return `<p class="small muted">No report up to this time credits another outlet.</p>`;
  return `<div class="trwho"><div><h3>Credited, and by whom</h3><table class="small">${Object.entries(of).sort((a, b) => Object.values(b[1]).reduce((x, y) => x + y) - Object.values(a[1]).reduce((x, y) => x + y)).map(([k, m]) => row(k, m)).join("")}</table></div>
    <div><h3>Who each outlet credits</h3><table class="small">${Object.keys(by).sort().map(k => row(k, by[k])).join("")}</table></div></div>`; }
// The pictures: each one, who carried it first and who used it after.
function trPics(docs) { const v = TR.v, on = new Set(docs.map(d => d.n)), gs = (v.pictures || []).filter(g => on.has(g.first));
  if (!gs.length) return `<p class="small muted">No picture caught yet. Pictures are kept as reports are read in full.</p>`;
  return `<div class="trpics">${gs.map(g => `<a href="#" class="trpicg" data-trart="${esc(v.docs[g.first].url)}"><img alt="" loading="lazy" src="/api/trace/pic?id=${encodeURIComponent(v.trace.id)}&u=${encodeURIComponent(v.docs[g.first].url)}" onerror="this.style.visibility='hidden'"><span class="small"><b>${esc(g.source)}</b> first, ${esc(trTime(v.docs[g.first].published))}${g.n > 1 ? `<br>then ${esc(g.outlets.slice(1, 5).join(", "))}${g.outlets.length > 5 ? ` and ${g.outlets.length - 5} more` : ""}` : "<br>no one else"}</span></a>`).join("")}</div>`; }
$("#trbgo").onclick = async () => { const f = trFrameRead("trbf"), id = TR.v.trace.id; if (trFrameBad(f)) { $("#trbmsg").textContent = "Pick the dates."; return; }
  if (!await askData("trace_rebase", { id }, { id, frame: f }, "Search again")) return;
  try { const r = await post(`/api/trace/rebase?id=${encodeURIComponent(id)}`, { frame: f }); $("#trbdlg").close(); toast(`Searching ${r.spans} span${r.spans === 1 ? "" : "s"} again. New reports show over the next runs.`); openTrace(id); }
  catch (e) { $("#trbmsg").textContent = e.message; } };
// The likely first report, named plainly above the graph and in the popup.
function trFirstLine() { const v = TR.v, o = v.origin, od = o && o.n != null ? v.docs[o.n] : v.docs[0];
  return od ? `<div class="trfirst"><span class="badge">Likely first</span><b>${esc(od.source)}</b><span class="muted">${esc(trTime(od.published))}</span><a href="#" data-trart="${esc(od.url)}">${esc(od.title)}</a>${o && o.why ? `<span class="muted">${esc(o.why)}</span>` : ""}</div>` : ""; }
// Full screen: every outlet, rows as tall as the screen allows and no smaller than legible.
function cgOpen(docs) { const d = $("#cgdlg"); $("#cgh").textContent = `Citations · ${TR.v.trace.title}`; d.showModal();
  const b = $("#cgb"); b.innerHTML = trFirstLine() + `<div id="cgg"></div><h3>Pictures</h3>${trPics(docs)}${trWho(docs)}`; const g = $("#cgg");
  g.innerHTML = trGraph(docs, { w: b.clientWidth - 28, h: b.clientHeight - 60, all: true });
  b.querySelectorAll("[data-trart]").forEach(a => a.onclick = e => { e.preventDefault(); d.close(); trArticle(a.dataset.trart, { tab: "Citations" }); });
  b.querySelectorAll("[data-trn]").forEach(c => c.addEventListener("click", () => { d.close(); trArticle(TR.v.docs[+c.dataset.trn].url, { tab: "Citations" }); })); }
function trGraph(docs, fit) {
  const v = TR.v, st = v.stats, t0 = st.first, t1 = Math.max(st.latest || t0, t0 + 60);
  if (!docs.length) return `<div class="empty">Move the slider to the right.</div>`;
  const lanes = [], laneOf = {}; v.docs.forEach(d => { if (!(d.source in laneOf)) { laneOf[d.source] = lanes.length; lanes.push(d.source); } });
  fit = fit || {};
  // Rows sized to the space: as tall as 22 px, never under 14 px (12 in the popup, which can scroll); what does not fit is counted.
  const fitRows = fit.h ? Math.max(4, Math.floor((fit.h - 54) / (fit.all ? 12 : 14))) : 40;
  const shown = new Set(docs.map(d => d.n)), MAXL = fit.all ? Math.max(fitRows, lanes.length) : Math.min(40, fitRows), LW = 180, RH = fit.h ? Math.max(fit.all ? 12 : 14, Math.min(22, Math.floor((fit.h - 54) / Math.max(1, Math.min(lanes.length, MAXL) + 1)))) : 22;
  // Outlets credited that Piquet has no report from get lanes of their own under the rest.
  const ext = [...new Set(v.edges.filter(e => shown.has(e.from) && e.to == null && !(e.outlet in laneOf)).map(e => e.outlet))].slice(0, 12);
  const nl = Math.min(lanes.length, MAXL + (lanes.length > MAXL ? 1 : 0)), W = fit.w ? Math.max(480, fit.w) : Math.max(720, ($("#trbody") || {}).clientWidth - 4 || 900), H = (nl + ext.length) * RH + 44;
  const X = ts => LW + 10 + (ts - t0) / (t1 - t0) * (W - LW - 30), Yi = i => 30 + i * RH, Y = s => Yi(Math.min(laneOf[s], MAXL)), YE = o => Yi(nl + ext.indexOf(o));
  const lines = v.edges.filter(e => shown.has(e.from) && (e.to != null ? shown.has(e.to) : ext.includes(e.outlet))).map(e => {
    const a = v.docs[e.from], x1 = X(a.published), y1 = Y(a.source);
    const [x2, y2] = e.to != null ? [X(v.docs[e.to].published), Y(v.docs[e.to].source)] : [LW + 4, YE(e.outlet)];
    return `<path d="M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}" class="tre${e.how === "linked" ? " lk" : ""}${e.to == null ? " ext" : ""}"><title>${esc(a.source)} credits ${esc(e.outlet)} (${esc(e.how)})</title></path>`;
  }).join("");
  const o = (v.origin || {}).n;
  const od = o != null ? v.docs[o] : null, firstTag = od && shown.has(o) ? `<text x="${X(od.published) + 10}" y="${Y(od.source) - 9}" class="trl trfirsttag">Likely first</text>` : "";
  const nodes = docs.map(d => `<circle cx="${X(d.published)}" cy="${Y(d.source)}" r="${d.n === o ? 7 : 4.5}" class="trn t${d.tier || 3}${d.n === o ? " origin" : ""}${d.edits ? " ed" : ""}" data-trn="${d.n}"><title>${esc(trTime(d.published))} · ${esc(d.source)}: ${esc(d.title)}${d.cites.length ? "\nCredits " + esc(d.cites.join(", ")) : ""}</title></circle>`).join("");
  const cut = x => x.length > 26 ? x.slice(0, 25) + "…" : x;
  const labels = lanes.slice(0, MAXL).map((x, i) => `<text x="${LW - 6}" y="${Yi(i) + 4}" class="trl" text-anchor="end">${esc(cut(x))}</text>`).join("")
    + (lanes.length > MAXL ? `<text x="${LW - 6}" y="${Yi(MAXL) + 4}" class="trl" text-anchor="end">${lanes.length - MAXL} more outlets</text>` : "")
    + ext.map(x => `<text x="${LW - 6}" y="${YE(x) + 4}" class="trl ext" text-anchor="end">${esc(cut(x))} (credited)</text><circle cx="${LW + 4}" cy="${YE(x)}" r="3.5" class="trx"/>`).join("");
  const ticks = Array.from({ length: 5 }, (_, i) => t0 + (t1 - t0) * i / 4).map((ts, i) => `<text x="${X(ts)}" y="14" class="trl" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${esc(trTime(ts))}</text><line x1="${X(ts)}" y1="20" x2="${X(ts)}" y2="${H - 10}" class="trg"/>`).join("");
  return `
    ${fit.bare ? "" : `<div class="trgraph">`}<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMinYMin meet" role="img" aria-label="Who reported and who credits whom">${ticks}${lines}${nodes}${firstTag}${labels}<line x1="${X(TR.T)}" y1="20" x2="${X(TR.T)}" y2="${H - 10}" class="trnow"/></svg>${fit.bare ? "" : `</div>`}
    <div class="row small muted"><span><i class="lgdot t1"></i>Core outlet</span><span><i class="lgdot t2"></i>Discovered</span><span><i class="lgdot t3"></i>GDELT</span><span><i class="lgdot ed"></i>Edited</span><span><i class="lgdot origin"></i>Likely origin</span></div>`;
}
const GEO_ALIAS = { "United States": "United States of America", "Czech Republic": "Czechia", "DR Congo": "Dem. Rep. Congo", "Palestinian Territories": "Palestine", "Georgia (country)": "Georgia", "Vatican City": "Vatican" };
async function trMap(docs) {
  const cv = $("#trmap"); if (!cv) return;
  if (!TR.geo) { try { TR.geo = cmPrep(await api("/api/geo?layer=countries")); } catch (e) { cv.replaceWith(Object.assign(document.createElement("p"), { className: "small err", textContent: "Map outlines: " + e.message })); } }
  const by = {}, firsts = {};
  docs.forEach(d => { if (d.country) { by[d.country] = (by[d.country] || 0) + 1; if (!(d.country in firsts)) firsts[d.country] = d; } });
  const cs = TR.v.countries.filter(c => by[c.name]);
  const wrapH = (cv.parentElement && cv.parentElement.clientHeight) || 0;
  const mx = Math.max(1, ...Object.values(by)), W = cv.clientWidth || 800, H = wrapH > 120 ? Math.min(wrapH - 4, Math.round(W * .62)) : Math.round(W * .5), dpr = devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px";
  const ctx = cv.getContext("2d"), css = getComputedStyle(document.documentElement), col = k => css.getPropertyValue(k).trim();
  const x0 = -170, x1 = 190, y0 = mercY(78), y1 = mercY(-56), k = Math.min(W / (x1 - x0), H / (y1 - y0)), tx = (W - k * (x0 + x1)) / 2, ty = (H - k * (y0 + y1)) / 2;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.fillStyle = col("--panel"); ctx.fillRect(0, 0, W, H);
  const fill = {}; for (const [nm, c] of Object.entries(by)) fill[GEO_ALIAS[nm] || nm] = c;
  if (TR.geo) {
    ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * tx, dpr * ty); ctx.lineWidth = .6 / k;
    for (const f of TR.geo) {
      const c = fill[f.name];
      ctx.fillStyle = c ? `color-mix(in srgb, ${col("--flash")} ${Math.round(25 + 75 * c / mx)}%, ${col("--panel2")})` : col("--panel2");
      ctx.fill(f.p); ctx.strokeStyle = col("--line2"); ctx.stroke(f.p);
    }
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  for (const c of cs) {
    if (c.lat == null) continue;
    const x = tx + k * c.lon, y = ty + k * mercY(c.lat), r = 4 + 14 * Math.sqrt(by[c.name] / mx);
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = `color-mix(in srgb, ${col("--accent")} 45%, transparent)`; ctx.fill();
    ctx.lineWidth = 1.5; ctx.strokeStyle = col("--accent"); ctx.stroke();
  }
  $("#trcountries").innerHTML = `<h3>Where it was reported <span class="muted small" style="text-transform:none;letter-spacing:0">by the outlet's country, in the order the story reached it</span></h3>
    ${cs.length ? `<div class="list">${cs.map(c => `<div class="li row"><span class="lt"><b>${esc(c.name)}</b> <span class="small muted">first ${esc(trTime(firsts[c.name].published))} by ${esc(firsts[c.name].source)}</span></span><span class="spacer"></span><span class="small num">${by[c.name]} report${by[c.name] === 1 ? "" : "s"}</span></div>`).join("")}</div>` : `<p class="small muted">No report up to the slider has a known country.</p>`}`;
}
async function trDoc(url) {
  const t = TR.v.trace;
  showDrawer(`${loaderHtml()}`);
  let d; try { d = await api(`/api/trace/doc?id=${encodeURIComponent(t.id)}&url=${encodeURIComponent(url)}`); } catch (e) { showDrawer(`<div class="empty">${esc(e.message)}</div>`); return; }
  const vs = (d.versions || []).slice(1);
  showDrawer(`<div class="ev-hl">${esc(d.title)}</div><p class="small muted">${esc(trTime(d.published))} · ${esc(d.source)}${d.dateline ? " · dateline " + esc(d.dateline) : ""}${d.read ? ` · read ${esc(ago(d.read))}` : ""}</p>
    <p><a class="primary" href="${esc(d.url)}" target="_blank" rel="noopener noreferrer"><b>Open at ${esc(d.source)} ↗</b></a></p>
    ${(d.cites || []).length ? `<h3>Credits</h3><ul class="small">${d.cites.map(c => `<li><b>${esc(c.outlet)}</b> <span class="muted">${esc(c.how)}</span>${c.quote ? `<br><span class="muted">“${esc(c.quote)}”</span>` : ""}</li>`).join("")}</ul>` : ""}
    ${vs.length ? `<h3>Edits</h3>${vs.map(e => `<div class="small"><b>${esc(trTime(e.at))}</b>${e.was_title ? `: headline was <s>${esc(e.was_title)}</s>` : ""}${(e.removed || []).map(x => `<p class="del">− ${esc(x)}</p>`).join("")}${(e.added || []).map(x => `<p class="ins">+ ${esc(x)}</p>`).join("")}</div>`).join("")}` : ""}
    <h3>What it said</h3>${d.text ? `<div class="trtext">${esc(d.text).replace(/([.!?]["”’]?)\s+(?=[A-Z“"])/g, "$1\u0000").split("\u0000").reduce((a, x, i) => a + (i % 4 === 0 ? "</p><p>" : " ") + x, "<p>") + "</p>"}</div>` : `<p class="small muted">${esc(d.error ? "Not read: " + d.error : "Only the headline so far.")}${d.lede ? "</p><p>" + esc(d.lede) : ""}</p>`}`);
}
function trEditHtml() {
  const t = TR.v.trace;
  return `<details class="laycustom" style="margin-top:14px"><summary>Edit the words and settings</summary>
    <div class="form"><label style="grid-column:1/-1">Name<input type="text" id="tre_title" value="${esc(t.title)}"></label>
      <label style="grid-column:1/-1">Search words, comma separated<input type="text" id="tre_words" value="${esc(t.words.join(", "))}"></label>
      <label>A report must use<select id="tre_need">${[1, 2, 3, 4].map(k => `<option value="${k}"${k === t.need ? " selected" : ""}>${k === 1 ? "any one" : `at least ${k}`}</option>`).join("")}</select></label>
      <label>End after<select id="tre_quiet">${[0, 1, 2, 3, 7, 14, 30].map(d => `<option value="${d}"${d === t.quiet ? " selected" : ""}>${d ? d + " quiet days" : "Never"}</option>`).join("")}</select></label>
      <label>Articles read a run<input type="number" id="tre_per" min="3" max="40" value="${t.per_run}"></label>
      <label style="grid-column:1/-1">Time frame${trFrameHtml(t.frame, "tref")}</label></div>
    <div class="checks"><label><input type="checkbox" id="tre_edits"${t.edits ? " checked" : ""}><span>Watch for edits</span></label></div>
    <div class="row" style="margin-top:8px"><button type="button" class="primary" id="tresave">Save</button><span class="small muted">New words apply from the next run; reports already gathered stay.</span></div></details>`;
}
function trEditBind() {
  const b = $("#tresave"); if (!b) return;
  trFrameWire("tref");
  b.onclick = async () => { const t = TR.v.trace, frame = trFrameRead("tref");
    if (trFrameBad(frame)) { toast(frame.mode === "custom" && frame.from > frame.to ? "The range ends before it starts." : "Pick the date."); return; }
    try { await post(`/api/trace/edit?id=${t.id}`, { title: $("#tre_title").value, words: $("#tre_words").value.split(",").map(x => x.trim()).filter(Boolean),
      need: +$("#tre_need").value, quiet: +$("#tre_quiet").value, per_run: +$("#tre_per").value, edits: $("#tre_edits").checked, frame });
      toast("Saved"); openTrace(t.id); } catch (e) { toast(e.message); } };
}
