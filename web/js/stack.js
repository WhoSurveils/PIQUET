/* ================= Stack Watch =================
   The Cyber page's My stack, Findings and History tabs (News is the page as it was), the Stack Watch widget in its
   four looks (small, medium, large, board), and the Display's Stack Watch slide. piquet/stack.py holds the rest. */
const SW = { tab: "news", d: null, sel: null, det: null, f: { host: "", match: "" } };
const SW_LV = { FLASH: "Flash", IMMEDIATE: "Immediate", PRIORITY: "Priority", ROUTINE: "Routine" };
const SW_ST = { act: ["Act now", "FLASH"], attention: ["Attention", "IMMEDIATE"], watch: ["Watch", "PRIORITY"], clear: ["Clear", "OK"] };
const SW_MATCH = { exact: "Exact", likely: "Likely", component: "Component" };
const swLv = (l, short) => `<span class="swlv ${esc(l)}">${esc(short ? l.slice(0, 3) : SW_LV[l] || l)}</span>`;
const swTabs = cur => `<div class="tabstrip swtabs" role="tablist" aria-label="Cyber">${[["news", "News"], ["stack", "My stack"], ["findings", "Findings"], ["history", "History"]]
  .map(([k, l]) => `<button type="button" role="tab" data-swtab="${k}" aria-selected="${k === cur}" class="${k === cur ? "cur" : ""}">${l}</button>`).join("")}</div>`;
document.addEventListener("click", e => { const b = e.target.closest("[data-swtab]"); if (!b) return; SW.tab = b.dataset.swtab; SW.sel = null; loadModule("cyber"); });
const swAgo = ts => ts ? ago(ts) : "never";
const swDay = ts => ts ? new Date(ts * 1000).toLocaleDateString([], { day: "numeric", month: "short" }) : "";

async function swRender() {
  const box = $("#v-mod");
  try { SW.d = await api(`/api/stack?tab=${SW.tab === "history" ? "history" : "findings"}`); }
  catch (e) { box.innerHTML = `<div class="vhead vtabs"><div><h1>Cyber</h1>${swTabs(SW.tab)}</div></div><div class="empty">${esc(e.message)}</div>`; return; }
  const D = SW.d, st = SW_ST[D.status] || SW_ST.clear;
  let h = `<div class="vhead vtabs"><div><h1>Cyber</h1>${swTabs(SW.tab)}</div><span class="spacer"></span>${dpBtn({ kind: "stack", title: "Stack Watch" }, "")}
    <span class="swlv ${st[1]}">${esc(st[0])}</span><span class="small muted">Checked ${swAgo(D.checked)}</span>
    <button type="button" class="small" id="swrun">Check now</button></div>`;
  if (D.errors.length) h += `<p class="small err">${D.errors.map(esc).join(" · ")}</p>`;
  h += SW.tab === "stack" ? swStackHtml(D) : SW.tab === "history" ? swHistHtml(D) : swFindHtml(D);
  box.innerHTML = h;
  $("#swrun").onclick = swRun;
  if (SW.tab === "findings") swFindWire(); else if (SW.tab === "stack") swStackWire(); else swHistWire();
}
async function swRun() {
  if (!await askData("stack", {}, null, "Check now")) return;
  try { await api("/api/run?task=stack", { method: "POST" }); toast("Checking the stack"); pullStarted("Stack Watch"); } catch (e) { toast(e.message); }
}

// ---- Findings
function swTiles(c, closed) {
  return `<div class="swtiles">${["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].map(k => `<div class="swtile ${k}"><b>${n(c[k] || 0)}</b><span>${SW_LV[k]}</span></div>`).join("")}
    <div class="swtile OK"><b>${n(closed || 0)}</b><span>Closed · 30 days</span></div></div>`;
}
function swFindHtml(D) {
  const G = D.groups.filter(g => (!SW.f.host || g.host === SW.f.host) && (!SW.f.match || g.match === SW.f.match));
  const hosts = D.hosts.map(x => `<option value="${esc(x.id)}"${SW.f.host === x.id ? " selected" : ""}>${esc(x.name)}</option>`).join("");
  const rows = G.map(g => `<div class="swrow${SW.sel === g.grp ? " sel" : ""}${g.new ? " new" : ""}" data-swg="${esc(g.grp)}" role="button" tabindex="0">
      ${swLv(g.level, true)}<span class="swrt"><b>${esc(g.part ? `${g.part} in ${g.name}` : g.name)}</b> <span class="muted">${esc(g.part ? g.pver : g.version)}</span>
        <small>${esc(g.title)}</small></span>
      <span class="swrm">${g.kev ? `<span class="badge closed">Exploited</span>` : ""}${g.exposure === "internet" ? `<span class="badge up">Internet</span>` : ""}${g.check ? `<span class="badge">Check</span>` : ""}
        <small>${esc(g.host_name)} · ${esc(SW_MATCH[g.match] || g.match)}${g.fix ? ` · fix ${esc(g.fix)}` : ""} · ${swAgo(g.opened)}</small></span></div>`).join("");
  return swTiles(D.counts, D.closed30) + `<div class="swsplit"><div class="swlist">
      <div class="swfil"><select id="swfh" aria-label="Host"><option value="">Every host</option>${hosts}</select>
        <select id="swfm" aria-label="Match"><option value="">Every match</option>${Object.entries(SW_MATCH).map(([k, l]) => `<option value="${k}"${SW.f.match === k ? " selected" : ""}>${l}</option>`).join("")}</select>
        <span class="small muted">${n(G.length)} open</span></div>
      ${rows || `<div class="empty">${D.items.length ? "Nothing open." : "Nothing on the stack yet. Add what you run on My stack."}</div>`}</div>
    <div class="swdet" id="swdet">${SW.sel ? loaderHtml() : ""}</div></div>`;
}
function swFindWire() {
  $("#swfh").onchange = e => { SW.f.host = e.target.value; swRender(); };
  $("#swfm").onchange = e => { SW.f.match = e.target.value; swRender(); };
  $$("[data-swg]").forEach(r => { const go = () => { SW.sel = r.dataset.swg; $$("[data-swg]").forEach(x => x.classList.toggle("sel", x === r)); swDetail(); };
    r.onclick = go; r.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }; });
  if (SW.sel) swDetail();
}
async function swDetail() {
  const box = $("#swdet"); if (!box) return;
  box.innerHTML = loaderHtml();
  let G; try { G = SW.det = await api(`/api/stack/group?grp=${encodeURIComponent(SW.sel)}`); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const it = G.item, open = G.findings.filter(f => f.state !== "closed"), fresh = open.filter(f => f.state === "new").map(f => f.id);
  if (fresh.length) post("/api/stack/seen", { ids: fresh }).catch(() => {});
  const check = open.find(f => (f.check || {}).need);
  const ck = check ? check.check : null;
  box.innerHTML = `<div class="swdh">${open[0] ? swLv(open[0].level) : ""}<h3>${esc(open[0] && open[0].part ? `${open[0].part} in ${it.name}` : it.name)}</h3>
      <p class="small muted">${esc(it.name)} ${esc(it.version || "")} · ${esc(G.host_name)} · ${esc((SW.d.exposures || {})[it.exposure] || "")}</p></div>
    ${ck ? `<div class="swcheck"><b>Check</b> <span class="small muted">Exploitation reported</span>
      ${Object.entries(G.steps).map(([k, l]) => `<label class="small"><input type="checkbox" data-swck="${k}"${(ck.done || []).includes(k) ? " checked" : ""}> ${esc(l)}</label>`).join("")}
      ${ck.skip ? `<p class="small muted">Skipped: ${esc(ck.skip)}</p>` : `<button type="button" class="small ghost" id="swckskip">Skip the checks…</button>`}</div>` : ""}
    ${open.length ? `<div class="swclose">${Object.entries(SW.d.close).map(([k, l]) => `<button type="button" class="small${k === "patched" ? " primary" : ""}" data-swclose="${k}">${esc(l)}…</button>`).join("")}</div>` : ""}
    <div class="swfs">${G.findings.map(f => `<div class="swf${f.state === "closed" ? " shut" : ""}">
      <div class="swfh">${swLv(f.level, true)} <b class="mono">${esc(f.key)}</b>${f.kev ? ` <span class="badge closed">Exploited${f.kev.ransomware ? " · ransomware" : ""}</span>` : ""}
        ${f.state === "closed" ? `<span class="badge ok">${esc(SW.d.close[f.how] || "Closed")}</span> <button type="button" class="small ghost" data-swreopen="${esc(f.id)}">Open again</button>` : ""}</div>
      <p>${esc(f.title)}</p>
      <div class="swkv small"><span>Match</span><span>${esc(SW_MATCH[f.match] || f.match)}${f.pver ? ` · ${esc(f.pver)} installed` : ""}</span>
        ${f.fixed ? `<span>Fixed in</span><span>${esc(f.fixed)}</span>` : ""}
        ${f.score || f.epss != null ? `<span>Scores</span><span>${f.score ? `CVSS ${f.score}` : ""}${f.score && f.epss != null ? " · " : ""}${f.epss != null ? `EPSS ${f.epss.toFixed(2)}` : ""}</span>` : ""}
        ${f.kev && f.kev.due ? `<span>CISA due</span><span>${esc(f.kev.due)}</span>` : ""}
        <span>Sources</span><span>${(f.refs || []).slice(0, 4).map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(new URL(u, location.href).hostname.replace(/^www\./, ""))}</a>`).join(" · ")}</span></div>
      ${(f.news || []).length ? `<div class="small"><b>In the news</b> ${f.news.map(x => `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a> <span class="muted">${esc(x.source || "")}</span>`).join(" · ")}</div>` : ""}
      ${f.raised ? `<p class="small up">Opened again: ${esc(f.raised)}</p>` : ""}
      <details class="small"><summary>History</summary>${(f.history || []).map(x => `<div class="muted">${esc(swDay(x.t))} ${esc(new Date(x.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }))} · ${esc(x.what)}${x.by && x.by !== "Piquet" ? ` · ${esc(x.by)}` : ""}${x.note ? ` · ${esc(x.note)}` : ""}</div>`).join("")}</details>
    </div>`).join("")}</div>`;
  box.querySelectorAll("[data-swck]").forEach(c => c.onchange = async () => { try { await post("/api/stack/check", { id: check.id, step: c.dataset.swck, on: c.checked }); } catch (e) { toast(e.message); } });
  const sk = $("#swckskip"); if (sk) sk.onclick = async () => { const why = await swAsk("Skip the checks", `<label>Why<input id="swq1" maxlength="300"></label>`, "Skip", () => $("#swq1").value.trim());
    if (why) { try { await post("/api/stack/check", { id: check.id, skip: why }); swDetail(); } catch (e) { toast(e.message); } } };
  box.querySelectorAll("[data-swclose]").forEach(b => b.onclick = () => swCloseAsk(b.dataset.swclose, open, it));
  box.querySelectorAll("[data-swreopen]").forEach(b => b.onclick = async () => { try { await post("/api/stack/reopen", { id: b.dataset.swreopen }); swRender(); } catch (e) { toast(e.message); } });
}
async function swCloseAsk(how, open, it) {
  const label = SW.d.close[how], ver = how === "patched" || how === "updated", why = ["mitigated", "accepted", "not_affected"].includes(how);
  const fix = open.map(f => f.fixed).filter(Boolean).sort().pop() || "";
  const body = `<p class="small">${n(open.length)} finding${open.length === 1 ? "" : "s"} on ${esc(open[0].part || it.name)}.</p>
    ${ver ? `<label>Version now running<input id="swq1" value="${esc(fix)}" maxlength="80"></label>` : ""}
    ${how === "discontinued" ? `<p class="small">${esc(it.name)} leaves the stack. History keeps it.</p>` : ""}
    <label>${why ? "Why" : "Note"}<input id="swq2" maxlength="300"></label>`;
  const r = await swAsk(label, body, label, () => { const note = $("#swq2").value.trim(); if (why && !note) return null; return { version: ver ? $("#swq1").value.trim() : "", note }; });
  if (!r) return;
  try { await post("/api/stack/close", { ids: open.map(f => f.id), how, ...r }); toast(`Closed: ${label}`); SW.sel = null; swRender(); } catch (e) { toast(e.message); }
}
// A small form in a dialog: resolves with what read() gives (null keeps it open), or null when cancelled.
function swAsk(title, html, label, read, wide) {
  return new Promise(res => {
    const D = $("#swdlg"); D.classList.toggle("wide", !!wide);
    $("#swdh").textContent = title; $("#swdb").innerHTML = html; $("#swdmsg").textContent = "";
    const go = $("#swdgo"); go.textContent = label; go.hidden = !label; let done = false;
    const end = v => { if (done) return; done = true; go.onclick = null; if (D.open) D.close(); res(v); };
    go.onclick = async () => { const v = await read(); if (v === false) return; if (v === null || v === undefined || v === "") { $("#swdmsg").textContent = "Fill in what it asks."; return; } end(v); };
    D.onclose = () => end(null);
    D.showModal(); const f = D.querySelector(".dlg-b input, .dlg-b select, .dlg-b textarea"); if (f) f.focus();
  });
}

// ---- My stack
function swStackHtml(D) {
  const byHost = {}; D.items.forEach(i => (byHost[i.host] ||= []).push(i));
  const P = D.cfg.push;
  const pend = D.pending_bulk.length ? `<div class="optin swpend"><p><b>Download ${esc(D.pending_bulk.join(", "))} vulnerability lists</b> to match them here, on this machine.</p>
    <button type="button" class="primary" id="swbulk">Download…</button></div>` : "";
  return `${pend}<div class="swadd">
      <button type="button" data-swadd="pick"><b>Pick</b><span>OS, NAS, app, device</span></button>
      <button type="button" data-swadd="import"><b>Import file</b><span>SBOM · compose · package list · lockfile</span></button>
      <button type="button" data-swadd="checkin"><b>Host check-in</b><span>A script for a box</span></button>
      <button type="button" data-swadd="host"><b>Add host</b><span>Group what runs there</span></button></div>
    ${D.hosts.map(h => { const xs = byHost[h.id] || [];
      const worst = xs.map(i => i.worst).filter(Boolean).sort((a, b) => ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].indexOf(a) - ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].indexOf(b))[0];
      return `<section class="swhost"><div class="swhh"><h3>${esc(h.name)}</h3>${worst ? swLv(worst) : `<span class="swlv OK">Clear</span>`}
        <span class="small muted">${h.self ? `Read here ${swAgo((D.self || {}).at)}` : h.checkin ? `Checked in ${swAgo(h.checkin)}` : ""}</span><span class="spacer"></span>
        ${h.self ? "" : `<button type="button" class="small ghost" data-swhost="${esc(h.id)}">Edit host</button>`}</div>
        ${xs.map(i => `<div class="switem"><span class="badge">${esc(D.kinds[i.kind] || i.kind)}</span>
          <span class="swin"><b>${esc(i.name)}</b> ${esc(i.version || "")}${i.nparts ? `<small>${n(i.nparts)} packages${i.parts_from ? ` · ${esc(i.parts_from)}` : ""}</small>` : ""}${i.gone ? `<small class="up">Not in the last check-in</small>` : ""}</span>
          <span class="badge${i.exposure === "internet" ? " up" : ""}">${esc(D.exposures[i.exposure] || "")}</span>
          <span class="small">${i.open ? `${swLv(i.worst, true)} ${n(i.open)} open` : `<span class="muted">Clear</span>`}</span>
          <button type="button" class="small" data-switem="${esc(i.id)}">Edit</button></div>`).join("") || `<p class="small muted">Nothing on this host yet.</p>`}</section>`; }).join("")}
    <section class="swset"><h3>Alerts and screens</h3>
      <div class="swsr"><b class="small">Phone pushes</b><div class="chips"><button type="button" data-swpush="1" class="${P.on ? "on" : ""}" aria-pressed="${P.on}">On</button><button type="button" data-swpush="0" class="${P.on ? "" : "on"}" aria-pressed="${!P.on}">Off</button></div>
        ${P.on ? `<div class="chips">${["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].map(k => `<button type="button" data-swplv="${k}" class="${P.levels.includes(k) ? "on" : ""}" aria-pressed="${P.levels.includes(k)}">${SW_LV[k]}${k === "ROUTINE" ? " (daily)" : ""}</button>`).join("")}</div>` : ""}</div>
      <div class="swsr"><b class="small">Display slide</b><div class="chips">${[["open", "While something is open"], ["always", "Always"], ["off", "Off"]].map(([k, l]) => `<button type="button" data-swslide="${k}" class="${D.cfg.slide === k ? "on" : ""}" aria-pressed="${D.cfg.slide === k}">${l}</button>`).join("")}</div></div>
      <div class="swsr"><b class="small">Check every</b><div class="chips">${[1, 3, 6, 12, 24].map(k => `<button type="button" data-swevery="${k}" class="${D.cfg.every === k ? "on" : ""}" aria-pressed="${D.cfg.every === k}">${k} h</button>`).join("")}</div></div></section>`;
}
async function swCfg(b) { try { await post("/api/stack/cfg", b); swRender(); } catch (e) { toast(e.message); } }
function swStackWire() {
  const D = SW.d, P = D.cfg.push;
  $$("[data-swpush]").forEach(b => b.onclick = () => swCfg({ push: { on: b.dataset.swpush === "1", levels: P.levels.length ? P.levels : ["FLASH", "IMMEDIATE"] } }));
  $$("[data-swplv]").forEach(b => b.onclick = () => { const k = b.dataset.swplv, lv = P.levels.includes(k) ? P.levels.filter(x => x !== k) : [...P.levels, k]; swCfg({ push: { levels: lv } }); });
  $$("[data-swslide]").forEach(b => b.onclick = () => swCfg({ slide: b.dataset.swslide }));
  $$("[data-swevery]").forEach(b => b.onclick = () => swCfg({ every: +b.dataset.swevery }));
  $$("[data-switem]").forEach(b => b.onclick = () => swItemEdit(b.dataset.switem));
  $$("[data-swhost]").forEach(b => b.onclick = () => swHostEdit(D.hosts.find(h => h.id === b.dataset.swhost)));
  $$("[data-swadd]").forEach(b => b.onclick = () => ({ pick: swPick, import: swImport, checkin: swCheckin, host: () => swHostEdit(null) })[b.dataset.swadd]());
  const bk = $("#swbulk"); if (bk) bk.onclick = async () => { await post("/api/stack/cfg", { bulk_ok: true }); if (await askData("stack", {}, null, "Download")) { await api("/api/run?task=stack", { method: "POST" }); toast("Downloading"); pullStarted("Stack Watch"); } else await post("/api/stack/cfg", { bulk_ok: false }); swRender(); };
}
const swHostOpts = (cur, D = SW.d) => D.hosts.map(h => `<option value="${esc(h.id)}"${h.id === cur ? " selected" : ""}>${esc(h.name)}</option>`).join("");
const swSel = (id, obj, cur) => `<select id="${id}">${Object.entries(obj).map(([k, l]) => `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
async function swHostEdit(h) {
  const r = await swAsk(h ? "Edit host" : "Add host", `<label>Name<input id="swq1" maxlength="40" value="${esc(h ? h.name : "")}" placeholder="nas, pve1, gw"></label>
    ${h ? `<button type="button" class="small danger" id="swhdel">Remove host…</button>` : ""}`, "Save", () => $("#swq1").value.trim() || null);
  if (!r) return;
  try { await post("/api/stack/host/save", { id: h ? h.id : "", name: r }); swRender(); } catch (e) { toast(e.message); }
}
document.addEventListener("click", async e => { if (!e.target.closest("#swhdel")) return; const nm = $("#swq1").value; $("#swdlg").close();
  const h = SW.d.hosts.find(x => x.name === nm); if (!h || !await confirmDo("Remove host", `<p>${esc(h.name)} and everything on it leave the stack; their findings close as discontinued.</p>`, "Remove")) return;
  try { await post("/api/stack/host/delete", { id: h.id }); swRender(); } catch (err) { toast(err.message); } });
async function swNeedHost() {
  if (SW.d.hosts.length) return true;
  toast("Add a host first"); await swHostEdit(null); return SW.d.hosts.length > 0;
}
async function swPick() {
  if (!await swNeedHost()) return;
  const body = `<label>Search<input id="swq1" type="search" placeholder="Synology, Jellyfin, Proxmox" autocomplete="off"></label><div id="swres" class="swres"></div>`;
  let pick = null;
  const done = swAsk("Pick", body, "", () => null, true);
  const q = $("#swq1"); let t = 0;
  q.oninput = () => { clearTimeout(t); t = setTimeout(async () => { if (q.value.trim().length < 2) { $("#swres").innerHTML = ""; return; }
    try { const r = await api(`/api/stack/search?q=${encodeURIComponent(q.value.trim())}`);
      $("#swres").innerHTML = r.items.map((x, i) => `<button type="button" class="swpick" data-i="${i}"><b>${esc(x.name)}</b><small>${esc(SW.d.kinds[x.kind] || x.kind)}${x.cpe ? ` · ${esc(x.cpe)}` : ""}</small></button>`).join("")
        + `<button type="button" class="swpick" data-i="custom"><b>Something else: ${esc(q.value.trim())}</b><small>Fill in its details</small></button>`;
      $$("#swres [data-i]").forEach(b => b.onclick = () => { pick = b.dataset.i === "custom" ? { name: q.value.trim(), kind: "app" } : r.items[+b.dataset.i]; $("#swdlg").close(); });
    } catch (e) { $("#swres").innerHTML = `<p class="small err">${esc(e.message)}</p>`; } }, 250); };
  await done;
  if (pick) swItemEdit(null, pick);
}
async function swItemEdit(id, seed) {
  const D = SW.d;
  let it = seed || {};
  if (id) { try { it = await api(`/api/stack/item?id=${encodeURIComponent(id)}`); } catch (e) { toast(e.message); return; } }
  let rel = it.releases || [];
  if (!rel.length && it.eol) { try { rel = (await api(`/api/stack/versions?eol=${encodeURIComponent(it.eol)}`)).releases; } catch (_) {} }
  const body = `<div class="swform"><label>Name<input id="swi-name" value="${esc(it.name || "")}" maxlength="80"></label>
    <label>Version<input id="swi-version" value="${esc(it.version || "")}" list="swi-vl" maxlength="80" placeholder="7.2.1"><datalist id="swi-vl">${rel.map(r => `<option value="${esc(r.latest || r.name)}">${esc(r.name)}${r.maintained ? "" : " · end of life"}</option>`).join("")}</datalist></label>
    <label>Host<select id="swi-host">${swHostOpts(it.host || (D.hosts[0] || {}).id)}</select></label>
    <label>Kind${swSel("swi-kind", D.kinds, it.kind || "app")}</label>
    <label>Exposure${swSel("swi-exposure", D.exposures, it.exposure || "lan")}</label>
    <details class="swmore"${it.cpe || it.eco ? "" : " open"}><summary>Where its records are</summary>
      <label>NVD product (vendor:product)<input id="swi-cpe" value="${esc(it.cpe || "")}" placeholder="jellyfin:jellyfin"></label>
      <label>OSV ecosystem<input id="swi-eco" value="${esc(it.eco || "")}" placeholder="PyPI, npm, Go, Debian:12"></label>
      <label>OSV package<input id="swi-pkg" value="${esc(it.pkg || "")}"></label>
      <label>endoflife.date product<input id="swi-eol" value="${esc(it.eol || "")}" placeholder="debian"></label>
      <label>Advisory feeds (RSS or Atom, one a line)<textarea id="swi-feeds" rows="2">${esc((it.feeds || []).join("\n"))}</textarea></label></details>
    ${it.nparts ? `<details class="swmore"><summary>${n(it.nparts)} packages inside</summary><div class="swparts small mono">${(it.parts || []).map(p => `${esc(p.n)} ${esc(p.v)}`).join("<br>")}${it.nparts > 300 ? "<br>…" : ""}</div></details>` : ""}
    ${id ? `<button type="button" class="small danger" id="swidisc">Discontinue…</button>` : ""}</div>`;
  const r = await swAsk(id ? `Edit ${it.name}` : "Add to the stack", body, "Save", () => {
    const v = k => $("#swi-" + k).value.trim();
    if (!v("name")) return null;
    return { id: id || "", name: v("name"), version: v("version"), host: v("host"), kind: v("kind"), exposure: v("exposure"), cpe: v("cpe"), eco: v("eco"), pkg: v("pkg"), eol: v("eol"), feeds: v("feeds").split(/\s+/).filter(Boolean) };
  }, true);
  if (!r) return;
  try { await post("/api/stack/item/save", r); toast("Saved"); swRender(); } catch (e) { toast(e.message); }
}
document.addEventListener("click", async e => { if (!e.target.closest("#swidisc")) return; const nm = $("#swi-name").value; $("#swdlg").close();
  const it = SW.d.items.find(x => x.name === nm); if (!it) return;
  const why = await swAsk(`Discontinue ${it.name}`, `<p class="small">It leaves the stack and its open findings close. History keeps it.</p><label>Note<input id="swq1" maxlength="300"></label>`, "Discontinue", () => $("#swq1").value.trim() || "Discontinued");
  if (!why) return;
  try { await post("/api/stack/item/retire", { id: it.id, note: why }); swRender(); } catch (err) { toast(err.message); } });
async function swImport() {
  if (!await swNeedHost()) return;
  const D = SW.d;
  const body = `<div class="swform"><label>File<input id="swq1" type="file" accept=".json,.yml,.yaml,.txt,.lock,.sum,.cdx,.spdx,text/*,application/json"></label>
    <label>Host<select id="swq2">${swHostOpts((D.hosts[0] || {}).id)}</select></label>
    <label>Into<select id="swq3"><option value="">A new item</option>${D.items.map(i => `<option value="${esc(i.id)}">${esc(i.name)}</option>`).join("")}</select></label>
    <label>Exposure${swSel("swq4", D.exposures, "lan")}</label>
    <label>OS and release <small class="muted">for a package list</small><input id="swq5" placeholder="debian 12, ubuntu 22.04, alpine 3.19"></label>
    <div id="swprev" class="small"></div></div>`;
  let file = null;
  const read = async () => {
    const f = $("#swq1").files[0]; if (!f) return null;
    if (f.size > 5_500_000) { $("#swdmsg").textContent = "Up to 5 MB."; return null; }
    const [distro, release] = $("#swq5").value.trim().split(/\s+/);
    file = { file: f.name, text: await f.text(), host: $("#swq2").value, item: $("#swq3").value, exposure: $("#swq4").value, distro: distro || "", release: release || "" };
    if (!$("#swprev").dataset.ok) {
      try { const p = await post("/api/stack/import/preview", file);
        $("#swprev").innerHTML = p.items.length ? `<b>${n(p.items.length)} containers</b>: ${p.items.map(x => esc(`${x.name} ${x.version}`)).join(", ")}` : `<b>${n(p.parts)} packages</b>${p.sample.length ? `: ${p.sample.map(x => esc(`${x.n} ${x.v}`)).join(", ")}…` : ""}`;
        $("#swprev").dataset.ok = "1"; $("#swdgo").textContent = "Add"; } catch (e) { $("#swdmsg").textContent = e.message; }
      return false;
    }
    return file;
  };
  const r = await swAsk("Import file", body, "Read", read, true);
  if (!r) return;
  try { const x = await post("/api/stack/import/save", r); toast(x.parts ? `${n(x.parts)} packages added` : `${n(x.items.length)} items added`); swRender(); } catch (e) { toast(e.message); }
}
async function swCheckin() {
  const D = SW.d, hosts = D.hosts.filter(h => !h.self);
  if (!hosts.length) { await swHostEdit(null); if (!SW.d.hosts.some(h => !h.self)) return; return swCheckin(); }
  const body = `<label>Host<select id="swq1">${hosts.map(h => `<option value="${esc(h.id)}">${esc(h.name)}</option>`).join("")}</select></label>
    <textarea id="swscr" class="mono small" rows="12" readonly></textarea>
    <div class="row"><button type="button" class="small" id="swcopy">Copy</button><a class="small" id="swdl" download="piquet-checkin.sh">Download</a></div>`;
  const show = async () => { try { const r = await fetch(`/api/stack/script?host=${encodeURIComponent($("#swq1").value)}`, { headers: { "X-Piquet": "1" } });
    const t = await r.text(); $("#swscr").value = t; $("#swdl").href = URL.createObjectURL(new Blob([t], { type: "text/x-sh" })); } catch (e) { $("#swscr").value = e.message; } };
  const done = swAsk("Host check-in", body, "", () => null, true);
  $("#swq1").onchange = show; show();
  $("#swcopy").onclick = () => { navigator.clipboard.writeText($("#swscr").value).then(() => toast("Copied")).catch(() => { $("#swscr").select(); }); };
  await done;
}

// ---- History
function swHistHtml(D) {
  const tt = Object.entries(D.ttc || {}).map(([k, v]) => `${SW_LV[k]} ${v} d`).join(" · ");
  return `${tt ? `<p class="small muted">Median days to close: ${esc(tt)}</p>` : ""}
    <div class="tbl"><table><thead><tr><th>Closed</th><th>Finding</th><th>On</th><th>How</th><th>By</th><th></th></tr></thead><tbody>
    ${(D.history || []).map(f => `<tr><td>${esc(swDay(f.closed))}</td><td>${swLv(f.level, true)} <span class="mono small">${esc(f.key)}</span> ${esc(f.title)}${f.raised ? ` <span class="small up">(was opened again: ${esc(f.raised)})</span>` : ""}</td>
      <td>${esc(f.part ? `${f.part} in ${f.item}` : f.item)} <span class="muted small">${esc(f.host_name)}</span></td>
      <td>${esc(D.close[f.how] || f.how || "")}${f.closed_ver ? ` ${esc(f.closed_ver)}` : ""}${f.note ? ` <span class="muted small">${esc(f.note)}</span>` : ""}</td><td class="small">${esc(f.by || "")}</td>
      <td><button type="button" class="small ghost" data-swreopen="${esc(f.id)}">Open again</button></td></tr>`).join("") || `<tr><td colspan="6" class="muted">Nothing closed yet.</td></tr>`}</tbody></table></div>
    ${(D.retired || []).length ? `<h3>Discontinued</h3><div class="list">${D.retired.map(i => `<div class="li"><span class="lt">${esc(i.name)} ${esc(i.version)}</span> <span class="small muted">${esc(swDay(i.retired))}${i.note ? ` · ${esc(i.note)}` : ""}</span> <button type="button" class="small ghost" data-swrestore="${esc(i.id)}">Put back</button></div>`).join("")}</div>` : ""}`;
}
function swHistWire() {
  $$("[data-swreopen]").forEach(b => b.onclick = async () => { try { await post("/api/stack/reopen", { id: b.dataset.swreopen }); swRender(); } catch (e) { toast(e.message); } });
  $$("[data-swrestore]").forEach(b => b.onclick = async () => { try { await post("/api/stack/item/restore", { id: b.dataset.swrestore }); swRender(); } catch (e) { toast(e.message); } });
}

// ---- the widget (views.js) and the kiosk board: small, medium, large, board
function swWidgetHtml(w, look = "m") {
  const st = SW_ST[w.status] || SW_ST.clear, c = w.counts;
  const head = `<div class="swwh"><span class="muted">Stack Watch</span><span class="muted">${w.checked ? new Date(w.checked * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}</span></div>
    <div class="swws ${st[1]}">${esc(st[0])}</div>`;
  const counts = `<div class="swwc">${["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].map(k => `<span class="swlv ${k}">${n(c[k] || 0)}</span>`).join("")}</div>`;
  const top = k => `<ul class="swwl">${w.top.slice(0, k).map(t => `<li>${swLv(t.level, true)} ${esc(t.part ? `${t.part} in ${t.name}` : t.name)}${t.fix ? ` → ${esc(t.fix)}` : ""}${t.kev ? ` <span class="badge closed">Exploited</span>` : ""}</li>`).join("") || `<li class="muted">Nothing open.</li>`}</ul>`;
  if (look === "s") return `<div class="sww s">${head}<div class="small muted">${n(c.IMMEDIATE + c.FLASH)} Imm · ${n(c.PRIORITY)} Pri</div></div>`;
  if (look === "m") return `<div class="sww">${head}${top(3)}</div>`;
  if (look === "l") return `<div class="sww">${head}${counts}${top(6)}</div>`;
  const tile = h => { const worst = ["FLASH", "IMMEDIATE", "PRIORITY"].find(k => h.counts[k]);
    return `<div class="swbt ${worst || "OK"}"><b>${esc(h.name)}</b><span>${worst ? ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].filter(k => h.counts[k]).map(k => `${n(h.counts[k])} ${SW_LV[k]}`).join(" · ") : "Clear"}</span></div>`; };
  const tick = [...w.top.slice(0, 4).map(t => `${SW_LV[t.level]} · ${t.part ? `${t.part} in ${t.name}` : t.name}${t.fix ? ` · fix ${t.fix}` : ""}`), ...w.closed.map(x => `Closed ${swDay(x.at)} · ${x.title}`)];
  return `<div class="sww board"><div class="swbh"><div><div class="muted">STACK WATCH</div><div class="swws big ${st[1]}">${esc(st[0])}</div></div>
      <div class="muted">${n(w.hosts.length)} hosts · ${n(w.nitems)} items</div></div>
    <div class="swbtiles">${w.hosts.map(tile).join("")}</div><div class="swbtick">${tick.map(esc).join(" │ ") || "Nothing new."}</div></div>`;
}
// The Display's slide (briefshow.js): the board, on the screen's own scale.
function swSlideHtml(w) { return w ? swWidgetHtml(w, "board") : ""; }
