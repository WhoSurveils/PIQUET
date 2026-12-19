/* ================= settings ================= */
async function loadProfile() {
  META = await api("/api/profile"); PROF = META.profile; MODS = PROF.modules || []; buildNav();
}
function openSettings(tab) {
  // The console's window for an old Settings tab name.
  const [w, t] = (typeof tab === "string" && CONS_OLDTAB[tab]) || [];
  const door = accPage("settings") ? "settings" : "system";
  location.hash = "#" + door + (w ? "=" + encodeURIComponent(w) + (t ? "/" + encodeURIComponent(t) : "") : "");
}
async function renderSettings() {
  await loadProfile();
  const nt = await api("/api/notify"), N = nt.notify, P = PROF, M = META;
  UPCHK = nt.update_check; UPVER = nt.verify_updates; UPAUTO = nt.auto_update;
  const st = await api("/api/storage");
  const us = await api("/api/usage");
  const chk = (name, val, on, label, sub = "") => `<label><input type="checkbox" name="${name}" value="${esc(val)}"${on ? " checked" : ""}><span>${label}${sub ? `<small>${sub}</small>` : ""}</span></label>`;
  $("#setbody").innerHTML = `
  <fieldset data-tab="Data use"><legend>Mode and data use</legend><div id="usagebox">${usageHtml(us)}</div></fieldset>
  <fieldset data-tab="Network"><legend>What Piquet sends and receives</legend><div id="netbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Plugins"><legend>Map plugins</legend><div id="plugbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Display"><legend>Display</legend><div id="dispbox">${dispHtml()}</div></fieldset>
  <fieldset data-tab="Chrome"><legend>Chrome, site by site</legend><div id="chromebox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Look"><legend>Look</legend>
    <div class="row" id="themes">${Object.entries(THEMES).map(([k, t]) => `<button type="button" data-theme="${k}" class="swatch${(THEMES[themePref().name] ? themePref().name : "dispatch") === k ? " on" : ""}"><i style="background:${t.dark.base}"></i><i style="background:${t.light.base}"></i><i style="background:${t.dark.accent}"></i>${esc(t.label)}</button>`).join("")}</div>
    <div class="seg" style="margin-top:10px" id="themodes">${[["auto", "Match device"], ["dark", "Dark"], ["light", "Light"]].map(([k, l]) => `<button type="button" data-tmode="${k}" class="${(themePref().mode || "auto") === k ? "on" : ""}">${l}</button>`).join("")}</div>
    
  </fieldset>
  <fieldset data-tab="Location and AO"><legend>Where you are</legend>
    <div class="form">
      <label>Country<select name="country">${M.countries.map(c => `<option${c === P.country ? " selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
      <label>State<select name="state"><option value="">None</option>${M.states.map(s => `<option${s === P.state ? " selected" : ""}>${esc(s)}</option>`).join("")}</select></label>
      <label>City<input type="text" name="city" value="${esc(P.city)}" placeholder="Your city"></label>
      <label>Nearby radius, km<input type="number" name="radius_km" min="10" max="3000" value="${esc(P.radius_km)}"></label>
      <label>Latitude (optional)<input type="text" name="lat" value="${esc(P.lat ?? "")}" placeholder="33.75"></label>
      <label>Longitude (optional)<input type="text" name="lon" value="${esc(P.lon ?? "")}" placeholder="-84.39"></label>
      <label>Time zone<span id="tzbox">${loaderHtml()}</span></label>
    </div>
    <label class="small muted" style="display:grid;gap:4px;margin-top:10px">Your city, county, sheriff and police newsrooms, one link per line
      <textarea name="local_sources" rows="3" placeholder="https://www.yourcity.gov/news&#10;https://police.yourcity.gov/news">${esc((P.local_sources || []).join("\n"))}</textarea></label>
    <label class="small muted" style="display:grid;gap:4px;margin-top:10px">Also in my AO: counties, towns, bases, roads, one per line
      <textarea name="ao_places" rows="3" placeholder="Fulton County&#10;Marietta&#10;Dobbins&#10;I-285">${esc((P.ao_places || []).join("\n"))}</textarea></label>
    
    
  </fieldset>
  <fieldset data-tab="Your sources"><legend>Your sources</legend>
    
    <div id="mysrc">${loaderHtml()}</div>
    <div class="form" style="margin-top:10px"><label>Site address<input type="url" id="msurl" placeholder="https://www.louderwithcrowder.com"></label>
      <label>Name<input type="text" id="msname" placeholder="Louder with Crowder"></label>
      <label>Kind<select id="mslabel"></select></label></div>
    <div class="row" style="margin-top:8px"><button type="button" id="mstest">Test it</button><button type="button" id="msadd" class="primary" disabled>Add</button><span class="small muted" id="msmsg"></span></div>
    <div id="msres"></div>
  </fieldset>
  <fieldset data-tab="Priorities"><legend>Your priorities</legend>
    
    <h3>Topics</h3><div class="form">${M.rank_topics.map(([k, l]) => rkSel("topics", k, esc(l), M.rank.topics[k])).join("")}</div>
    <h3>Where</h3><div class="form">${M.zones.map(([k, l, sub]) => rkSel("zones", k, `${esc(l)} <small class="faint">${esc(sub)}</small>`, M.rank.zones[k])).join("")}</div>
    <h3>Regions</h3><div class="form">${M.regions.map(r => rkSel("regions", r, esc(r), M.rank.regions[r])).join("")}</div>
    <h3>Your words</h3>
    
    <div id="rkwords"></div>
    <div class="form" style="margin-top:10px"><label>Word or phrase<input type="text" id="rkwt" maxlength="80" placeholder="A base, plant or landmark"></label>
      <label>What it is<select id="rkwk">${M.word_kinds.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></label>
      <label>Priority<select id="rkwl">${RKL.map(([k, l]) => `<option value="${k}"${k === "high" ? " selected" : ""}>${l}</option>`).join("")}</select></label></div>
    <div class="row" style="margin-top:8px"><button type="button" id="rkwadd">Add</button><span class="small muted" id="rkwmsg"></span></div>
  </fieldset>
  ${ACC && !ACC.owner ? "" : `<fieldset data-tab="Free keys"><legend>Free keys</legend><div id="keysbox">${loaderHtml()}</div></fieldset>`}
  ${ACC && !ACC.owner ? "" : `<fieldset data-tab="Chat bots"><legend>Discord and Telegram</legend><div id="botbox">${loaderHtml()}</div></fieldset>`}
  ${ACC && !ACC.owner ? "" : `<fieldset data-tab="Local LLM"><legend>Local LLM</legend><div id="llmbox">${loaderHtml()}</div></fieldset>`}
  <fieldset data-tab="Crawling"><legend>How Piquet reads sites</legend><div id="crawlbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Crawling"><legend>Encrypted DNS</legend><div id="dohbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Crawling"><legend>IP reputation guard</legend><div id="iprgbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Words"><legend>Words</legend><div id="wordsbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Scoring"><legend>Scoring</legend><div id="tunebox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="GDELT"><legend>GDELT pacing</legend><div id="gdeltbox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Pacing"><legend>Network pacing</legend><div id="pacebox">${loaderHtml()}</div></fieldset>
  <fieldset data-tab="Regions"><legend>Regions you follow</legend><div class="checks">${M.regions.map(r => chk("regions", r, (P.regions || []).includes(r), esc(r))).join("")}</div></fieldset>
  <fieldset data-tab="Pages"><legend>Pages</legend>
    <div class="checks">${Object.keys(MODINFO).map(k => chk("modules", k, MODS.includes(k), esc(MODINFO[k][0]), esc(MODINFO[k][1]) + (k === "traffic" ? " Live 511 data in AK, AZ, CT, FL, GA, ID, LA, ME, NV, NH, NC, PA, UT, VT and WI. Other states get road news and a link to their 511 site." : ""))).join("")}</div></fieldset>
  <fieldset data-tab="Updates"><legend>Updates</legend>
    <div class="checks"><label><input type="checkbox" name="update_check"${nt.update_check ? " checked" : ""}><span>Check GitHub once a day for a new version</span></label>
      <label><input type="checkbox" name="auto_update"${nt.auto_update ? " checked" : ""}><span>Install new versions by themselves</span></label>
      <label><input type="checkbox" name="verify_updates"${nt.verify_updates ? " checked" : ""}><span>Only install updates signed by a trusted key<small>Optional. ${nt.signers ? `${nt.signers} trusted key${nt.signers === 1 ? "" : "s"} in deploy/trusted-signers.` : "No trusted keys are listed yet, so updates install unverified either way."} Off installs updates without checking who signed them.</small></span></label></div>
  
    ${(() => { const S = nt.update_source || { from: "origin", url: "", branch: "main", origin: "" }; return `<div class="form" id="upsrc" data-from="${S.from}">
      <label>Updates come from<select id="upfrom" aria-label="Updates come from"><option value="origin"${S.from === "origin" ? " selected" : ""}>Origin${S.origin ? ` (${esc(S.origin.replace(/^https:\/\//, ""))})` : ""}</option><option value="fork"${S.from === "fork" ? " selected" : ""}>My fork</option></select></label>
      <label class="upfork"${S.from === "fork" ? "" : " hidden"}>Fork address<input id="upurl" type="url" value="${esc(S.fork_url || S.url)}" placeholder="https://github.com/you/piquet.git" autocomplete="off"></label>
      <label class="upfork"${S.from === "fork" ? "" : " hidden"}>Branch<input id="upbr" value="${esc(S.branch)}" autocomplete="off"></label>
      <button type="button" id="upsrcgo">Use this source</button></div>`; })()}
  </fieldset>
  <fieldset data-tab="Email and text"><legend>Email and text</legend>
    
    <div class="checks" style="margin-top:10px">
      ${chk("alert_levels", "FLASH", (N.alert_levels || []).includes("FLASH"), "Flash events", "The few events a day that clear the top bar")}
      ${chk("alert_levels", "IMMEDIATE", (N.alert_levels || []).includes("IMMEDIATE"), "Immediate events", "More of them, roughly a few dozen a day")}
      ${chk("alert_local", "1", N.alert_local, "Events near you", "Priority or higher and naming your city or state")}
      ${chk("briefs", "AM", (N.briefs || []).includes("AM"), "Morning pre-brief", "Top six lines, with the full brief attached on the phone")}
      ${chk("briefs", "MD", (N.briefs || []).includes("MD"), "Mid-day brief")}
      ${chk("briefs", "PM", (N.briefs || []).includes("PM"), "Evening post-brief")}
    </div>
    <div class="form"><label>Pre-brief at<input type="time" name="brief_am" value="${esc((nt.brief_times || {}).AM || "06:00")}"></label>
      <label>Mid-day brief at<input type="time" name="brief_md" value="${esc((nt.brief_times || {}).MD || "12:00")}"></label>
      <label>Post-brief at<input type="time" name="brief_pm" value="${esc((nt.brief_times || {}).PM || "18:00")}"></label></div>
    
    <div class="form"><label>A brief lists<select name="brief_bar"><option value="notable"${N.brief_bar !== "all" ? " selected" : ""}>Events with two outlets, Priority or The Wire</option><option value="all"${N.brief_bar === "all" ? " selected" : ""}>Every event, even one outlet's report</option></select></label></div>
    <div class="checks">
      ${chk("handoffs", "1", N.handoffs !== false, "Weekly and monthly handoffs", "When each one is ready")}
    </div>
    <div class="form"><label>Weekly handoff on<select name="ho_day">${["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((d, i) => `<option value="${i}"${i === ((nt.handoff_time || {}).day ?? 6) ? " selected" : ""}>${d}</option>`).join("")}</select></label>
      <label>at<input type="time" name="ho_time" value="${esc((nt.handoff_time || {}).time || "12:00")}"></label>
      <label>Sent as<select name="ho_how"><option value="auto"${(nt.handoff_time || {}).how === "qr" ? "" : " selected"}>Magazine PDF, or QR code if too large</option><option value="qr"${(nt.handoff_time || {}).how === "qr" ? " selected" : ""}>Wormhole QR code</option></select></label></div>
    
    <h3>Also alert on these pages</h3><div class="checks">${Object.keys(MODINFO).map(k => chk("nmodules", k, (N.modules || []).includes(k), esc(MODINFO[k][0]))).join("")}</div>
    <div class="form" style="margin-top:12px">
      <label>Minimum outlets before an alert<input type="number" name="alert_min_sources" min="1" max="50" value="${esc(N.alert_min_sources)}"></label>
      <label>Quiet hours<input type="text" name="quiet" value="${esc(N.quiet)}" placeholder="22:00-06:00"></label>
    </div>
    <details style="margin-top:12px" open><summary class="small muted" style="cursor:pointer">Email and text accounts</summary>
      <div class="checks" style="margin-top:8px">${chk("chan", "email", (N.channels_alert || []).includes("email") && N.email_on, "Also send by email")}${chk("chan", "sms", (N.channels_alert || []).includes("sms"), "Also send as a text", "Through your carrier's email-to-text address. Needs email set up.")}</div>
      ${N.email_on ? `<div class="row" style="margin-top:10px"><button type="button" class="danger" id="chanoff">Turn off email and text</button></div>` : ""}
      <div class="form" style="margin-top:10px">
        <label>To address<input type="email" name="to" value="${esc(N.to)}" placeholder="you@example.com"></label>
        <label>Text address<input type="text" name="sms_to" value="${esc(N.sms_to)}" placeholder="5551234567@vtext.com"></label>
        <label>SMTP server<input type="text" name="smtp_host" value="${esc(N.smtp_host)}"></label>
        <label>SMTP port<input type="number" name="smtp_port" value="${esc(N.smtp_port)}"></label>
        <label>SMTP login<input type="text" name="smtp_user" value="${esc(N.smtp_user)}" autocomplete="off"></label>
        <label>SMTP password or app password<input type="password" name="smtp_pass" value="${esc(N.smtp_pass)}" autocomplete="new-password"></label>
        <label>From (optional)<input type="email" name="from" value="${esc(N.from)}"></label>
      </div>
      <p class="help">Gmail: turn on 2-step verification, make an app password and use smtp.gmail.com port 587. Verizon texts go to number@vtext.com and T-Mobile to number@tmomail.net. AT&T ended its email-to-text service in 2025.</p>
    </details>
    ${(nt.log || []).length ? `<p class="help">Last sent: ${esc(nt.log.slice(-3).reverse().map(l => `${ago(l.at)} ${l.subject} (${l.sent.join(", ") || "not sent"}${l.errors.length ? ", " + l.errors.join(", ") : ""})`).join(". "))}</p>` : ""}
  </fieldset>
  <fieldset data-tab="Storage"><legend>Storage</legend>
    <div class="kpis" style="margin:4px 0 10px"><div class="kpi"><b>${(st.data / 1e6).toFixed(0)} MB</b><span>data folder</span></div><div class="kpi"><b>${(st.db / 1e6).toFixed(0)} MB</b><span>database</span></div><div class="kpi"><b>${(st.chrome / 1e6).toFixed(0)} MB</b><span>Chrome profile</span></div><div class="kpi"><b>${n(st.articles)}</b><span>articles stored</span></div><div class="kpi"><b>${((st.fingerprints || 0) / 1e6).toFixed(0)} MB</b><span>fingerprints</span></div></div>
    <div class="form"><label>Keep headline references for, days<input type="number" name="retention_days" min="3" max="365" value="${esc(P.retention_days || 30)}"></label>
      <label>Size limit, MB<input type="number" name="max_data_mb" min="200" value="${esc(P.max_data_mb || 1500)}"></label>
      <label>Fingerprints limit, MB<input type="number" name="fp_max_mb" min="100" value="${esc(P.fp_max_mb || 1500)}"></label></div>
    <h3>Starred</h3><div id="starlist"><p class="small muted">Loading.</p></div>
    <div class="row"><button type="button" id="purgenow">Purge now</button><button type="button" class="danger" data-sys="sweep">Clean sweep…</button><span class="small muted" id="pmsg"></span></div>
    <p class="help">Clean sweep deletes every article, brief, report, handoff, log entry, cache and the Chrome profile. It keeps your settings and dossiers, so phones stay subscribed.</p>
  </fieldset>`;
  $("#setmsg").textContent = "";
  setTabs();
  wordsTab(); tuneTab(); tzTab(); crawlTab(); dohTab(); iprgTab(); keysTab(); botsTab(); llmTab();
  setTimeout(() => consStaged("settings"), 0);
  $$("#themes [data-theme]").forEach(b => b.onclick = () => { setTheme({ ...themePref(), name: b.dataset.theme });
    $$("#themes [data-theme]").forEach(x => x.classList.toggle("on", x === b)); });
  $$("#themodes [data-tmode]").forEach(b => b.onclick = () => { setTheme({ ...themePref(), mode: b.dataset.tmode });
    $$("#themodes [data-tmode]").forEach(x => x.classList.toggle("on", x === b)); });
  wireUsage(us);
  chromeTab(true);
  mySources();
  RKW = (M.rank.words || []).map(w => ({ ...w }));
  rkWords();
  $("#rkwk").onchange = () => { const d = $("#rkwk").value === "date"; $("#rkwt").type = d ? "date" : "text"; $("#rkwt").placeholder = d ? "" : "A base, plant or landmark"; };
  $("#rkwadd").onclick = () => {
    const text = $("#rkwt").value.trim(), kind = $("#rkwk").value, level = $("#rkwl").value;
    if (text.length < 2) { $("#rkwmsg").textContent = "Type a word, name or date first."; return; }
    if (RKW.some(w => w.text.toLowerCase() === text.toLowerCase() && w.kind === kind)) { $("#rkwmsg").textContent = "Already on the list."; return; }
    RKW.push({ text, kind, level }); $("#rkwt").value = ""; $("#rkwmsg").textContent = "Added. Save settings to keep it."; rkWords(); };
  starsList($("#starlist"));
  $("#purgenow").onclick = async () => { $("#pmsg").textContent = "Purging. This can take a minute.";
    try { const r = await api("/api/purge", { method: "POST" }); $("#pmsg").textContent = `Done. Data folder ${(r.before.data / 1e6).toFixed(0)} MB to ${(r.after.data / 1e6).toFixed(0)} MB.`; }
    catch (e) { $("#pmsg").textContent = e.message; } };
}
let SETTAB = "Data use", RKW = [];
const RKL = [["off", "Off (leave out)"], ["low", "Low"], ["normal", "Normal"], ["high", "High"], ["top", "Top"]];
const rkSel = (group, key, label, val) => `<label><span>${label}</span><select data-rk="${group}" data-k="${esc(key)}">${RKL.map(([k, l]) => `<option value="${k}"${k === (val || "normal") ? " selected" : ""}>${l}</option>`).join("")}</select></label>`;
function rkWords() {
  const box = $("#rkwords"); if (!box) return;
  const kinds = Object.fromEntries(META.word_kinds);
  box.innerHTML = RKW.length ? `<div class="list">${RKW.map((w, i) => `<div class="li row">
      <span class="lt"><b>${esc(w.text)}</b> <span class="badge">${esc(kinds[w.kind] || w.kind)}</span></span><span class="spacer"></span>
      <select data-rkwl="${i}" aria-label="Priority of ${esc(w.text)}">${RKL.map(([k, l]) => `<option value="${k}"${k === w.level ? " selected" : ""}>${l}</option>`).join("")}</select>
      <button type="button" class="ghost small" data-rkwdel="${i}" aria-label="Remove ${esc(w.text)}">✕</button></div>`).join("")}</div>` : `<p class="small muted">None yet.</p>`;
  box.querySelectorAll("[data-rkwl]").forEach(s => s.onchange = () => { RKW[+s.dataset.rkwl].level = s.value; });
  box.querySelectorAll("[data-rkwdel]").forEach(b => b.onclick = () => { RKW.splice(+b.dataset.rkwdel, 1); rkWords(); });
}
// Display: map marks (every map, every page and print), and the parts other pages add (notifications, sleep).
// Notifications: each page's badges on or off on this device.
function dispMore() { setTimeout(dispNotes, 0); return `<h4 style="margin:16px 0 6px">Notifications on this device</h4><div class="checks" id="dnotes">${loaderHtml()}</div>${typeof dispSleep === "function" ? dispSleep() : ""}`; }
async function dispNotes() {
  const box = $("#dnotes"); if (!box) return; let r; try { r = await api("/api/notes"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  box.innerHTML = Object.entries(r.pages).map(([k, l]) => `<label><input type="checkbox" data-nsw="${esc(k)}"${r.off.includes(k) ? "" : " checked"}><span>${esc(l)}</span></label>`).join("");
  box.querySelectorAll("[data-nsw]").forEach(c => c.onchange = async () => { try { const x = await post("/api/notes/switch", { page: c.dataset.nsw, on: c.checked }); NOTES = x.notes || {}; buildNav(); } catch (e) { toast(e.message); } });
}
function dispHtml() {
  return `<div class="form"><label>Map marks <span class="muted" id="dmkv">${DISP.marks}%</span><input type="range" min="40" max="100" step="5" value="${DISP.marks}" id="dmk" aria-label="How visible map marks are">
    <small class="muted">Symbols, squares, circles, heat and shaded areas on every map and in print. Names, borders and front lines stay full.</small></label></div>
    <div class="checks"><label><input type="checkbox" id="dspill"${DISP.textspill ? " checked" : ""}><span>Let text run past its card</span></label></div>${typeof dispMore === "function" ? dispMore() : ""}`;
}
async function dispSave(b) { try { DISP = await post("/api/display", b); marksApply(); document.querySelectorAll(".tmap").forEach(x => { if (!localStorage.getItem("piquet.marks:" + (x.dataset.src || "map"))) x.style.setProperty("--marks", (DISP.marks / 100).toFixed(2)); }); toast("Saved"); } catch (e) { toast(e.message); } }
document.addEventListener("input", e => { if (e.target.id === "dmk") { const v = $("#dmkv"); if (v) v.textContent = e.target.value + "%"; document.documentElement.style.setProperty("--marks", (e.target.value / 100).toFixed(2)); } });
document.addEventListener("change", e => { if (e.target.id === "dmk") dispSave({ marks: +e.target.value }); if (e.target.id === "dspill") dispSave({ textspill: e.target.checked }); });
function setTabs() {
  if (!$("#settabs") || !$("#settabs").isConnected) return;  // in the console, windows hold the tabs
  const fs = $$("#setbody fieldset[data-tab]");
  if (!fs.some(f => f.dataset.tab === SETTAB)) SETTAB = fs[0].dataset.tab;
  $("#settabs").innerHTML = fs.map(f => `<button type="button" role="tab" data-st="${esc(f.dataset.tab)}" class="${f.dataset.tab === SETTAB ? "cur" : ""}">${esc(f.dataset.tab)}</button>`).join("");
  fs.forEach(f => f.classList.toggle("cur", f.dataset.tab === SETTAB));
  $$("#settabs [data-st]").forEach(b => b.onclick = () => { SETTAB = b.dataset.st; setTabs(); });
  if (SETTAB === "Network") netLoad();
}
/* ----- Network: every request, and everything that goes out ----- */
const NET = { feat: "", site: "", show: "", q: "", rows: [], more: false, d: null };
const netQ = (extra = {}) => new URLSearchParams(Object.entries({ feat: NET.feat, site: NET.site, show: NET.show, q: NET.q, ...extra }).filter(([, v]) => v)).toString();
function netShow(feat) { Object.assign(NET, { feat: feat || "", site: "", show: "", q: "" }); location.hash = "#" + (accPage("system") ? "system" : "settings") + "=network/Requests"; }
async function netLoad(older) { const box = $("#netbox"); if (!box) return;
  try { const d = await api("/api/network?" + netQ(older ? { before: NET.rows[NET.rows.length - 1].t } : {})); NET.d = d; NET.rows = older ? [...NET.rows, ...d.rows] : d.rows; NET.more = d.more; }
  catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  netDraw(); }
function netDraw() { const box = $("#netbox"), d = NET.d; if (!box || !d) return;
  const tot = d.feats.reduce((a, f) => ({ n: a.n + f.n, up: a.up + f.uploads, fail: a.fail + f.fails }), { n: 0, up: 0, fail: 0 });
  const t = ts => new Date(ts * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const focus = document.activeElement && document.activeElement.id;
  box.innerHTML = `<div class="kpis"><div class="kpi"><b>${n(tot.n)}</b><span>requests, ${d.days} days</span></div><div class="kpi"><b>${n(tot.up)}</b><span>uploads</span></div><div class="kpi bad"><b>${n(tot.fail)}</b><span>failed</span></div></div>
    <h3>Uploads</h3>${d.uploads.length ? `<div class="tbl"><table><thead><tr><th>Site</th><th>How</th><th>What goes out</th><th class="num">Times</th><th>Last</th></tr></thead><tbody>${d.uploads.map(u => `<tr><td class="mono small">${esc(u.site)}</td><td class="small">${esc(u.method)}</td><td class="small">${esc(u.fields)}</td><td class="num">${n(u.n)}</td><td class="small muted">${ago(u.last)}</td></tr>`).join("")}</tbody></table></div>` : `<p class="small muted">None in ${d.days} days.</p>`}
    <h3>Requests</h3><div class="toolbar"><select id="netfeat" aria-label="Feature"><option value="">Every feature</option>${d.feats.map(f => `<option value="${esc(f.feat)}"${f.feat === NET.feat ? " selected" : ""}>${esc(f.label)} (${n(f.n)})</option>`).join("")}</select>
      <select id="netshow" aria-label="Show">${[["", "All"], ["up", "Uploads"], ["fail", "Failed"]].map(([k, l]) => `<option value="${k}"${k === NET.show ? " selected" : ""}>${l}</option>`).join("")}</select>
      <input type="search" id="netsite" value="${esc(NET.site)}" placeholder="Site" aria-label="Site"><input type="search" id="netq" value="${esc(NET.q)}" placeholder="Address or error" aria-label="Address or error">
      <button type="button" id="netcsv">Export CSV</button></div>
    <div class="tbl"><table><thead><tr><th>When</th><th>Feature</th><th>Site</th><th>Status</th><th class="num">Down</th><th class="num">Up</th></tr></thead><tbody>${NET.rows.map(r => `<tr${r.ok ? "" : ' class="failing"'} title="${esc(r.url)}"><td class="small muted">${t(r.t)}</td><td class="small">${esc(((d.feats.find(f => f.feat === r.feat) || {}).label) || r.feat)}</td>
      <td class="small"><span class="mono">${esc(r.site)}</span>${r.fields ? `<div class="small">${esc(r.method)}: ${esc(r.fields)}</div>` : ""}${r.err ? `<div class="err">${esc(r.err)}</div>` : ""}</td><td class="small">${r.status ?? "–"}</td><td class="num small">${bytesTxt(r.down)}</td><td class="num small">${bytesTxt(r.up)}</td></tr>`).join("") || `<tr><td colspan="6" class="small muted">No requests</td></tr>`}
      ${NET.more ? `<tr><td colspan="6"><button class="more" id="netmore" style="width:100%">Older</button></td></tr>` : ""}</tbody></table></div>`;
  if (focus && box.querySelector("#" + focus)) { const el = box.querySelector("#" + focus); el.focus(); if (el.setSelectionRange && el.value) el.setSelectionRange(el.value.length, el.value.length); } }
let netT = 0;
document.addEventListener("change", e => { if (e.target.id === "netfeat") { NET.feat = e.target.value; netLoad(); } else if (e.target.id === "netshow") { NET.show = e.target.value; netLoad(); } });
document.addEventListener("input", e => { if (e.target.id === "netsite" || e.target.id === "netq") { NET[e.target.id === "netsite" ? "site" : "q"] = e.target.value.trim(); clearTimeout(netT); netT = setTimeout(netLoad, 350); } });
document.addEventListener("click", e => { if (e.target.id === "netmore") netLoad(true);
  if (e.target.id === "netcsv") { const a = document.createElement("a"); a.href = "/api/network.csv?" + netQ(); a.download = ""; document.body.append(a); a.click(); a.remove(); } });
let MYS = { sources: [], labels: [] }, MSTEST = null, UPCHK = true, UPVER = true, UPAUTO = true;
const STLABEL = { ok: "Working", quiet: "Quiet", covered: "Covered", failing: "Failing", none: "Not run yet", off: "Off" };
async function mySources() {
  try { MYS = await api("/api/mysources"); } catch (_) { return; }
  const box = $("#mysrc"); if (!box) return;
  $("#mslabel").innerHTML = MYS.labels.map(l => `<option>${esc(l)}</option>`).join("");
  box.innerHTML = MYS.sources.length ? `<div class="list">${MYS.sources.map((m, i) => `<div class="li row">
      <span class="lt"><b>${esc(m.name || m.url)}</b> <span class="badge">${esc(m.label)}</span></span>
      <span class="lm st-${m.state}">${STLABEL[m.state] || ""}${m.day ? ` · ${m.day} in 24h` : ""}</span><span class="spacer"></span>
      <button type="button" class="ghost small" data-msdel="${i}" aria-label="Remove ${esc(m.name || m.url)}">✕</button></div>
      ${m.why && m.state === "failing" ? `<div class="small err">${esc(m.why)}</div>` : ""}`).join("")}</div>` : `<p class="small muted">None yet.</p>`;
  box.querySelectorAll("[data-msdel]").forEach(b => b.onclick = async () => {
    MYS.sources.splice(+b.dataset.msdel, 1); await post("/api/mysources", { sources: MYS.sources }); mySources(); });
  $("#msurl").oninput = () => { MSTEST = null; $("#msadd").disabled = true; $("#msres").innerHTML = ""; };
  $("#mstest").onclick = async () => {
    const url = $("#msurl").value.trim(); if (!url) return;
    if (!await askData("source", { kind: "site" }, null, "Read it")) return;
    $("#msmsg").textContent = "Reading the site"; $("#msres").innerHTML = "";
    try {
      const r = MSTEST = await api(`/api/mysources/test?url=${encodeURIComponent(url)}`, { method: "POST" });
      $("#msmsg").textContent = r.ok ? (r.how === "feed" ? "Found its feed." : "No feed, its pages work.") : "";
      $("#msres").innerHTML = (r.ok ? `<ul class="small">${r.headlines.map(h => `<li>${esc(h.title || h.url)}${h.ts ? ` <span class="muted">${ago(h.ts)}</span>` : ""}</li>`).join("")}</ul>` : "")
        + (r.warn ? `<p class="help">${esc(r.warn)}</p>` : "") + (!r.ok && r.error ? `<p class="small err">${esc(r.error)}</p>` : "");
      $("#msadd").disabled = !r.ok;
    } catch (e) { $("#msmsg").textContent = e.message; }
  };
  $("#msadd").onclick = async () => {
    const url = $("#msurl").value.trim(); if (!url || !MSTEST || !MSTEST.ok) return;
    MYS.sources.push({ url, name: $("#msname").value.trim() || MSTEST.domain, label: $("#mslabel").value, feed: (MSTEST.feeds || [])[0] || "" });
    await post("/api/mysources", { sources: MYS.sources });
    $("#msurl").value = ""; $("#msname").value = ""; $("#msres").innerHTML = ""; $("#msadd").disabled = true;
    $("#msmsg").textContent = "Added. It is read on the next core crawl, or press Pull now."; mySources();
  };
}
async function saveSettings(close = true) {
  const f = $("#setbody");
  const val = k => (f.querySelector(`[name="${k}"]`) || {}).value;
  const all = k => [...f.querySelectorAll(`[name="${k}"]:checked`)].map(x => x.value);
  const prof = { country: val("country"), state: val("state"), city: val("city").trim(), radius_km: +val("radius_km") || 300,
    lat: val("lat").trim() || null, lon: val("lon").trim() || null, regions: all("regions"), modules: all("modules"),
    retention_days: +val("retention_days") || 30, max_data_mb: +val("max_data_mb") || 1500, fp_max_mb: +val("fp_max_mb") || 1500,
    local_sources: val("local_sources").split(/\s+/).map(x => x.trim()).filter(x => /\./.test(x)),
    ao_places: val("ao_places").split(/[\n,]+/).map(x => x.trim()).filter(x => x.length >= 3).slice(0, 20) };
  const rk = { topics: {}, zones: {}, regions: {}, words: RKW };
  f.querySelectorAll("[data-rk]").forEach(s => { rk[s.dataset.rk][s.dataset.k] = s.value; });
  prof.rank = rk;
  const chans = all("chan");
  const nt = { handoffs: all("handoffs").length > 0, email_on: all("chan").includes("email") || all("chan").includes("sms"), briefs: all("briefs"), alert_levels: all("alert_levels"), alert_local: all("alert_local").length > 0,
    modules: all("nmodules"), channels_alert: chans, channels_brief: chans.filter(c => c !== "sms"), to: val("to").trim(), alert_min_sources: +val("alert_min_sources") || 1, quiet: val("quiet").trim(), brief_bar: val("brief_bar") || "notable",
    smtp_host: val("smtp_host").trim(), smtp_port: +val("smtp_port") || 587, smtp_user: val("smtp_user").trim(), smtp_pass: val("smtp_pass"),
    from: val("from").trim(), sms_to: val("sms_to").trim(), brief_times: { AM: val("brief_am"), MD: val("brief_md"), PM: val("brief_pm") },
    handoff_time: { day: +(val("ho_day") ?? 6), time: val("ho_time") || "12:00", how: val("ho_how") || "auto" } };
  const newMods = prof.modules.filter(m => !MODS.includes(m));
  if (newMods.length && !await askData("pages", { ids: newMods.join(",") }, null, "Turn on and save")) { toast("Not saved"); return; }
  // Each part is saved on its own, and the outcome says exactly which went in. When one fails, the form keeps what
  // was entered (nothing is reloaded over it) and the failure stays on screen until the next save.
  const parts = [["Location, pages and ranking", () => post("/api/profile", prof)], ["Alerts and briefs", () => post("/api/notify", nt)],
    ["Data use", async () => { const usv = await post("/api/usage", readUsage()); if (META) META.pictures = usv.cfg.pictures; }]];
  const okp = [], badp = [];
  for (const [name, fn] of parts) { try { await fn(); okp.push(name); } catch (e) { badp.push([name, e.message]); } }
  const sv = view().split("=")[0];
  if (badp.length) {
    vstateShow(sv, "error", `<span class="vsl">Not saved: ${badp.map(([k, m]) => `${esc(k)} (${esc(m)})`).join("; ")}</span>${okp.length ? `<span class="vsm">Saved: ${esc(okp.join(", "))}.</span>` : ""}`, "alert");
    announce(`Not saved: ${badp.map(x => x[0]).join(", ")}`, true);
    return false;
  }
  vstateClear(sv, ["error"]);
  const kb = $('[name="update_check"]'), uk = kb ? kb.checked : UPCHK, vb = $('[name="verify_updates"]'), uv = vb ? vb.checked : UPVER, ab = $('[name="auto_update"]'), ua = ab ? ab.checked : UPAUTO;
  if (uk !== UPCHK || uv !== UPVER || ua !== UPAUTO) {
    try { const r = await post("/api/updatecheck", { check: uk, verify: uv, auto: ua }); UPCHK = r.check; UPVER = r.verify; UPAUTO = r.auto; updLabel({ ...UPD, check: r.check }); if (r.error) toast(r.error); }
    catch (e) { toast(e.message); } }
  await loadProfile();
  if (newMods.includes("survival")) {
    try { const C = await api("/api/chrome");
      if (!C.installed) chromePrompt({ sites: [], installed: false, install: C.install, title: "Ammo prices need Chrome",
        what: "The Survival page reads ammo prices from AmmoSeek, which only loads in a browser. Fuel and food prices work without it." }); } catch (_) {} }
  if (newMods.length) { try { await api(`/api/run?task=modules&pages=${encodeURIComponent(newMods.join(","))}`, { method: "POST" }); toast("Saved. Crawling your new pages now."); pullStarted("Refreshing pages"); } catch (_) { toast("Saved. Your new pages crawl on the next cycle."); } }
  else if (close) toast("Settings saved");
  if (close) buildNav();
}
/* ----- data use: pick how often each pull runs and see what it costs before saving ----- */
const gbTxt = x => x >= 10 ? x.toFixed(0) : x >= 1 ? x.toFixed(1) : x.toFixed(2);
const everyTxt = (e, bt) => e === 0 ? "Off" : e === "brief" ? `Before each brief (${Object.values(bt).join(", ")})` : e < 60 ? `Every ${e} min` : e < 1440 ? `Every ${e / 60} h` : e === 1440 ? "Once a day" : "Once a week";
function usageHtml(v) {
  const c = v.cfg, mx = Math.max(0.001, ...v.days.map(d => d.gb));
  const sel = (r) => `<select name="u_every" data-task="${r.task}">${v.choices.map(e => `<option value="${e}"${e === r.every ? " selected" : ""}>${esc(everyTxt(e, v.brief_times))}</option>`).join("")}</select>`;
  return `
    <div class="kpis" style="margin:4px 0 10px">
      <div class="kpi"><b data-u="total">${gbTxt(v.total_gb)} GB</b><span>estimated a month</span></div>
      <div class="kpi"><b>${gbTxt(v.month_gb)} GB</b><span>used this month${v.whole_machine ? ", whole Pi" : ""}</span></div>
      ${v.pace.gb != null ? `<div class="kpi"><b>${gbTxt(v.pace.gb)} GB</b><span>a month at the last ${plural(v.pace.days, "day")}' pace${v.pace.own_gb != null && v.whole_machine ? `, ${gbTxt(v.pace.own_gb)} GB of it Piquet's` : ""}</span></div>` : ""}
      <div class="kpi"><b data-u="cap">${c.budget_gb ? gbTxt(c.budget_gb) + " GB" : "None"}</b><span>monthly cap</span></div>
    </div>
    ${capsFormHtml(c)}
    ${v.over ? `<p class="help" style="color:var(--flash, #E5484D)"><b>A data cap is reached.</b> Scheduled updates are paused until it resets${v.cfg.strict ? ", and with strict caps on, so is everything else" : ". Buttons you press still work"}. See System, Bandwidth.</p>` : ""}
    ${v.days.some(d => d.gb) ? `<div class="timeline" title="Data used each day, last 30 days">${v.days.map(d => `<i style="height:${d.gb / mx * 100}%" title="${esc(d.day)}: ${gbTxt(d.gb)} GB"></i>`).join("")}</div>
    <div class="tl-axis"><span>30 days ago</span><span>today</span></div>` : `<p class="small muted">Daily use shows here once Piquet has been running for a day.</p>`}
    <h3>Mode <span class="small muted" data-u="mode">${v.mode === "custom" ? "Custom" : esc(v.presets[v.mode].label)}</span></h3>
    <div class="seg modes">${Object.entries(v.presets).map(([k, p]) => `<button type="button" data-preset="${k}" class="${v.mode === k ? "on" : ""}">${esc(p.label)}<small>about <span data-pgb="${k}">${gbTxt(p.gb)}</span> GB a month</small></button>`).join("")}</div>
    
    <h3>Fresh news before</h3>
    <div class="checks"><label><input type="checkbox" name="u_bp_auto"${c.brief_pulls === "auto" ? " checked" : ""}><span>Automatic<small>The briefs your dossiers get and the ones you read here</small></span></label>
      ${v.pull_briefs.map(x => `<label><input type="checkbox" name="u_bp" value="${x.kind}"${x.on ? " checked" : ""}${c.brief_pulls === "auto" ? " disabled" : ""}><span>${esc(x.name)} ${esc(x.time)}<small>${esc(x.why.join("; ") || "Nobody gets or reads it")}</small></span></label>`).join("")}</div>
    <h3>How often each pull runs</h3>
    <table class="utable small pulltable" style="width:100%;border-collapse:collapse">
      <tr class="muted"><th style="text-align:left">Pull</th><th style="text-align:left">When</th><th style="text-align:right">A month</th><th style="text-align:right">Last 30 days</th></tr>
      ${v.rows.map(r => `<tr style="border-top:1px solid var(--line, #333)">
        <td style="padding:6px 6px 6px 0"><b>${esc(r.label)}</b><br><span class="muted">${esc(r.what)}</span></td>
        <td style="padding:6px 6px 6px 0">${r.side ? `<span class="small">As it happens</span>` : r.fixed ? `<span class="small">With each core crawl</span><br><a href="#" class="small" data-chrometab>Pick sites</a>` : sel(r)}</td>
        <td style="text-align:right;white-space:nowrap" data-l="A month"><span data-ugb="${r.task}">${gbTxt(r.gb_month)}</span> GB<br><span class="muted" data-ubasis="${r.task}">${r.basis}${r.runs_basis === "measured" ? ", runs as logged" : ""}</span></td>
        <td style="text-align:right;white-space:nowrap" class="muted" data-l="Last 30 days">${v.measured_gb[r.task] !== undefined ? gbTxt(v.measured_gb[r.task]) + " GB" : "–"}</td></tr>`).join("")}
    </table>
    <h3>How much each pull takes</h3>
    <div class="form">
      <label>Articles per site per crawl<input type="number" name="u_per_site" min="1" max="50" value="${c.per_site}"></label>
      <label>Chrome pages per pass<input type="number" name="u_chrome_pages" min="0" max="300" value="${c.chrome_pages}"></label>
      <label>Sites to crawl<select name="u_scope"><option value="all"${c.scope === "all" ? " selected" : ""}>All core sites</option><option value="regions"${c.scope === "regions" ? " selected" : ""}>Only my regions${v.regions.length ? ": " + esc(v.regions.join(", ")) : ""}</option></select></label>
      <label>Keep full article text for<select name="u_full_days">${v.full_days_choices.map(d => `<option value="${d}"${d === c.full_days ? " selected" : ""}>${d} days</option>`).join("")}</select></label>
    </div>
    <h3>Story traces: re-reading articles for changes</h3>
    <div class="form"><label style="grid-column:1/-1">Re-read each traced article<select name="u_trace_reread">${(v.reread || []).map(x => `<option value="${x.key}"${x.key === c.trace_reread ? " selected" : ""}>${esc(x.label)}</option>`).join("")}</select></label></div>
    <div class="tbl"><table data-u="reread"><thead><tr><th>Schedule</th><th class="num">Reads an article</th><th class="num">Data an article</th><th class="num">50 articles</th></tr></thead><tbody>${rereadRows(v)}</tbody></table></div>
    
    <p class="small muted" data-u="sites">Crawling ${v.sites.core} of ${v.sites.core_all} core sites and ${v.sites.discovered} discovered sites.</p>
    <div class="checks">
      <label><input type="checkbox" name="u_enrich"${c.enrich ? " checked" : ""}><span>Fill in headline-only reports automatically<small>Off: they fill in when you press Load all reports on an event.</small></span></label>
      <label><input type="checkbox" name="u_headlines_only"${c.headlines_only ? " checked" : ""}><span>Headlines only<small>Keep each feed item's headline, summary and time without opening its page. Sites with no feed are still read page by page. Full text then fills in only for events above Routine, 25 pages at most a pull.</small></span></label>
      <label><input type="checkbox" name="u_pictures"${c.pictures ? " checked" : ""}><span>Pictures<small>Flash and Immediate events, in PDFs and on the page</small></span></label>
      <label><input type="checkbox" name="u_pic_light"${c.pic_light ? " checked" : ""}><span>Lighter pictures<small>640 px wide, for smaller PDFs. New pictures only</small></span></label>
      <label><input type="checkbox" name="u_prose_pictures"${c.prose_pictures !== false ? " checked" : ""}><span>Pictures in PROSE pages<small>Held pictures only, each credited</small></span></label>
      <label><input type="checkbox" name="u_topic_scan"${c.topic_scan ? " checked" : ""}><span>Also scan every core site for watched topics<small>As much as a full crawl each time. Off: topics use GDELT search only.</small></span></label>
    </div>
    <h3>Fresh news</h3>
    <div class="form">
      <label>GDELT headlines from<select name="u_gdelt_via"><option value="files"${c.gdelt_via === "files" ? " selected" : ""}>Its 15-minute files: every headline, about 3 MB each</option><option value="search"${c.gdelt_via === "search" ? " selected" : ""}>A few searches: headlines with alert words, about 1 MB a pull</option></select></label>
      <label>GDELT catches up on the last<select name="u_gdelt_hours">${v.gdelt_hours_choices.map(h => `<option value="${h}"${h === c.gdelt_hours ? " selected" : ""}>${h} hours</option>`).join("")}</select></label>
    </div>
    <div class="checks">
      <label><input type="checkbox" name="u_gdelt_fallback"${c.gdelt_fallback !== false ? " checked" : ""}><span>When GDELT refuses searches, read its 15-minute files until it takes them again</span></label>
      <label><input type="checkbox" name="u_keep_headlines"${c.keep_headlines ? " checked" : ""}><span>Keep every new headline a site's feed lists<small>No extra data: the feed is already downloaded. Articles per site then limits only the full pages fetched. Off: only that many items per site are kept.</small></span></label>
      <label><input type="checkbox" name="u_brief_retry"${c.brief_retry ? " checked" : ""}><span>Make sure the news pulls worked before each brief<small>A pull that failed or has not run in time is run again, twice at most, waiting for any pull already running. Off: a failed pull is not retried until the next brief.</small></span></label>
      <label><input type="checkbox" name="u_request_pull"${c.request_pull ? " checked" : ""}><span>Pull fresh news before a brief you ask for from the phone<small>The Wire, GDELT and the core sites, unless each ran in the last 15 minutes. The brief takes a few minutes. Send "brief cached" for one right away.</small></span></label>
    </div>
    
    `;
}
// The caps (monthly, daily, cycle, warning, price) save on their own button, at once (/api/limits), so Save settings
// never sends an old cap back over one just changed here or in the Bandwidth window.
function capsFormHtml(c) {
  return `<h3>Caps</h3><div class="form" id="ucaps">
      <label>Monthly cap, GB (0 for none)<input type="number" inputmode="decimal" data-cap="budget_gb" min="0" step="1" value="${c.budget_gb || 0}"></label>
      <label>Daily cap, GB (0 for none)<input type="number" inputmode="decimal" data-cap="day_gb" min="0" step="0.1" value="${c.day_gb || 0}"></label>
      <label>Billing cycle starts on day<input type="number" inputmode="numeric" data-cap="cycle_day" min="1" max="28" value="${c.cycle_day || 1}"></label>
      <label>Warn me at, % of the monthly cap<input type="number" inputmode="numeric" data-cap="warn_pct" min="0" max="99" value="${c.warn_pct ?? 80}"></label>
      <label>Price per GB, $ (0 for none)<input type="number" inputmode="decimal" data-cap="price_gb" min="0" step="0.01" value="${c.price_gb || 0}"></label>
    </div>
    <div class="checks"><label><input type="checkbox" data-cap="strict"${c.strict ? " checked" : ""}><span>Strict: stop everything at a cap</span></label></div>
    <div class="row"><button type="button" class="primary" data-capsave>Save caps</button><span class="small muted" data-capmsg></span></div>`;
}
function bindCaps(box) {
  const b = box && box.querySelector("[data-capsave]"); if (!b) return;
  b.onclick = async () => {
    const f = box.querySelector("#ucaps"), v = k => +(f.querySelector(`[data-cap="${k}"]`) || {}).value || 0, msg = box.querySelector("[data-capmsg]");
    b.disabled = true;
    try {
      const B = await post("/api/limits", { budget_gb: v("budget_gb"), day_gb: v("day_gb"), cycle_day: v("cycle_day") || 1, warn_pct: v("warn_pct"), price_gb: v("price_gb"), strict: !!box.querySelector('[data-cap="strict"]').checked });
      const cap = (B && B.caps) || {}, k = box.querySelector('[data-u="cap"]');
      if (k) k.textContent = cap.budget_gb ? gbTxt(cap.budget_gb) + " GB" : "None";
      if (msg) msg.textContent = "Saved"; toast("Caps saved"); if (typeof poll === "function") poll();
    } catch (e) { if (msg) msg.textContent = e.message; }
    b.disabled = false;
  };
}
function rereadRows(v) { const c = v.cfg;
  return (v.reread || []).map(x => `<tr${x.key === c.trace_reread ? ' class="cur"' : ""}><td>${esc(x.label)}</td><td class="num">${x.reads}</td><td class="num">${x.mb} MB</td>
    <td class="num">${x.mb50} MB${x.cost50 != null ? ` · ${money(x.cost50)}` : ""}</td></tr>`).join(""); }
function readUsage() {
  const f = $("#usagebox"), v = k => (f.querySelector(`[name="${k}"]`) || {});
  const every = {};
  f.querySelectorAll('[name="u_every"]').forEach(s => every[s.dataset.task] = s.value === "brief" ? "brief" : +s.value);
  return { every, per_site: +v("u_per_site").value || 1, chrome_pages: +v("u_chrome_pages").value || 0, scope: v("u_scope").value,
    trace_reread: v("u_trace_reread").value || "6h", full_days: +v("u_full_days").value, enrich: !!v("u_enrich").checked, topic_scan: !!v("u_topic_scan").checked,
    gdelt_hours: +v("u_gdelt_hours").value, gdelt_via: v("u_gdelt_via").value, headlines_only: !!v("u_headlines_only").checked, pictures: !!v("u_pictures").checked, pic_light: !!v("u_pic_light").checked, prose_pictures: !!v("u_prose_pictures").checked,
    brief_pulls: v("u_bp_auto").checked ? "auto" : [...f.querySelectorAll('[name="u_bp"]:checked')].map(x => x.value), keep_headlines: !!v("u_keep_headlines").checked, gdelt_fallback: !!v("u_gdelt_fallback").checked, brief_retry: !!v("u_brief_retry").checked, request_pull: !!v("u_request_pull").checked };
}
let usageT;
function wireUsage(v) {
  const box = $("#usagebox");
  bindCaps(box);
  const preview = () => { clearTimeout(usageT); usageT = setTimeout(async () => {
    try {
      const p = await post("/api/usage?preview=1", readUsage());
      box.querySelector('[data-u="total"]').textContent = gbTxt(p.total_gb) + " GB";
      box.querySelector('[data-u="sites"]').textContent = `Crawling ${p.sites.core} of ${p.sites.core_all} core sites and ${p.sites.discovered} discovered sites.`;
      p.rows.forEach(r => { const g = box.querySelector(`[data-ugb="${r.task}"]`), b = box.querySelector(`[data-ubasis="${r.task}"]`);
        if (g) g.textContent = gbTxt(r.gb_month); if (b) b.textContent = r.basis + (r.runs_basis === "measured" ? ", runs as logged" : ""); });
      Object.entries(p.presets).forEach(([k, x]) => box.querySelector(`[data-pgb="${k}"]`).textContent = gbTxt(x.gb));
      box.querySelectorAll("[data-preset]").forEach(b => b.classList.toggle("on", b.dataset.preset === p.mode));
      box.querySelector('[data-u="mode"]').textContent = p.mode === "custom" ? "Custom" : p.presets[p.mode].label;
      const rr = box.querySelector('[data-u="reread"] tbody'); if (rr) rr.innerHTML = rereadRows(p);
    } catch (e) { $("#setmsg").textContent = e.message; } }, 250); };
  box.addEventListener("input", preview);
  box.addEventListener("change", preview);
  const bpa = box.querySelector('[name="u_bp_auto"]');
  if (bpa) bpa.addEventListener("change", () => box.querySelectorAll('[name="u_bp"]').forEach(x => x.disabled = bpa.checked));
  box.querySelectorAll("[data-chrometab]").forEach(a => a.onclick = e => { e.preventDefault(); SETTAB = "Chrome"; setTabs(); });
  box.querySelectorAll("[data-preset]").forEach(b => b.onclick = () => {
    const c = v.presets[b.dataset.preset].cfg;
    box.querySelectorAll('[name="u_every"]').forEach(s => s.value = String(c.every[s.dataset.task]));
    box.querySelector('[name="u_per_site"]').value = c.per_site;
    box.querySelector('[name="u_chrome_pages"]').value = c.chrome_pages;
    box.querySelector('[name="u_scope"]').value = c.scope;
    box.querySelector('[name="u_enrich"]').checked = c.enrich;
    box.querySelector('[name="u_topic_scan"]').checked = c.topic_scan;
    box.querySelector('[name="u_full_days"]').value = c.full_days;
    box.querySelector('[name="u_headlines_only"]').checked = c.headlines_only;
    box.querySelector('[name="u_gdelt_via"]').value = c.gdelt_via;
    preview(); toast(`${v.presets[b.dataset.preset].label} mode picked. Press Save to keep it.`);
  });
}
/* ----- Chrome, site by site: the prompt after a choice that needs it, and the Settings tab ----- */
// need: what the server said a choice needs ({sites, theme, label, installed, add_gb_sites, add_gb_theme, total_gb}).
function chromePrompt(need, after) {
  const N = need.sites.length, list = need.sites.slice(0, 8).map(esc).join(", ") + (N > 8 ? ` and ${N - 8} more` : "");
  $("#chromeh").textContent = need.title || (N === 1 ? `${need.sites[0]} needs Chrome` : `${N} of these sites need Chrome`);
  const foot = $("#chromef");
  if (!need.installed || need.enabled === false) {
    $("#chromeb").innerHTML = `<p>${need.what ? esc(need.what) : `${list} ${N === 1 ? "refuses" : "refuse"} plain requests, so Piquet reads ${N === 1 ? "it" : "them"} in headless Chrome.`} ${need.enabled === false
        ? `Chrome is turned off in <code>config.json</code> (<code>browser.enabled</code>). Set it to true and restart Piquet.`
        : `Chrome or Chromium is not installed on this machine.`}</p>
      ${need.enabled === false ? "" : `<p>Install it on the Pi or any Debian or Ubuntu machine with:</p><div class="keyline"><code>${esc(need.install || "sudo apt install chromium")}</code><button type="button" class="small" data-ccopy="${esc(need.install || "sudo apt install chromium")}">Copy</button></div>
      <p class="help">Then press Check again.${N ? ` Until then ${N === 1 ? "its" : "their"} headlines still come through GDELT and any news sitemap, without the article text.` : ""}</p>`}`;
    foot.innerHTML = `<span class="spacer"></span><button type="button" data-close>Not now</button>${need.enabled === false ? "" : `${need.can_install ? `<button type="button" id="chinst">Install for me</button>` : ""}<button type="button" class="primary" id="chrecheck">Check again</button>`}`;
    const ci = $("#chinst"); if (ci) ci.onclick = async () => { try { await post("/api/setup/install?id=chromium"); ci.disabled = true; ci.textContent = "Installing…"; toast("Installing Chromium. Press Check again in a few minutes."); } catch (e) { toast(e.message); } };
    const rc = $("#chrecheck"); if (rc) rc.onclick = async () => {
      try { const C = await post("/api/chrome?recheck=1&preview=1", {}); if (C.installed) { $("#chromedlg").close(); chromePrompt({ ...need, installed: true }, after); } else toast("Still not found. Install it, then check again."); }
      catch (e) { toast(e.message); } };
  } else {
    $("#chromeb").innerHTML = `<p><b>${list}</b> ${N === 1 ? "refuses" : "refuse"} plain requests${need.general ? ", and the Chrome pull reaches walled sites only every few hours, a few at a time" : ", and Chrome is off for them in your mode"}.</p>
      <p>Piquet can open ${N === 1 ? "it" : "them"} in headless Chrome with each core crawl, and only while plain requests stay walled. Chrome pages are the heaviest there are, so pick only what you read.</p>
      <div class="checks chopts">
        <label><input type="radio" name="chpick" value="sites" checked><span>Use Chrome on ${N === 1 ? "this site" : `these ${N} sites`} only<small>About ${gbTxt(need.add_gb_sites)} GB more a month</small></span></label>
        ${need.theme && need.theme_sites > N ? `<label><input type="radio" name="chpick" value="theme"><span>Use Chrome on every walled ${esc(need.label)} site<small>${need.theme_sites} sites now, and any added later. About ${gbTxt(need.add_gb_theme)} GB more a month</small></span></label>` : ""}
        <label><input type="radio" name="chpick" value="none"><span>Not now<small>${N === 1 ? "Its" : "Their"} headlines still come through GDELT and news sitemaps. Change this any time under Settings, Chrome, or on the Sources page.</small></span></label>
      </div>
      <p class="help">Estimated use now: ${gbTxt(need.total_gb)} GB a month.</p>`;
    foot.innerHTML = `<span class="small muted spacer" id="chmsg"></span><button type="button" class="primary" id="chgo">Apply</button>`;
    $("#chgo").onclick = async () => {
      const pick = ($("#chromeb").querySelector('[name="chpick"]:checked') || {}).value;
      if (pick === "none") { $("#chromedlg").close(); if (after) after(null); return; }
      $("#chromedlg").close();
      if (!await ipNotice("chrome")) { if (after) after(null); return; }
      try {
        const C = await post("/api/chrome", pick === "theme" ? { add_groups: [need.theme] } : { add_sites: need.sites });
        toast(`Chrome on for ${pick === "theme" ? "every walled " + need.label + " site" : N === 1 ? need.sites[0] : N + " sites"}. Estimated use now ${gbTxt(C.total_gb)} GB a month (was ${gbTxt(need.total_gb)}).`);
        if (after) after(C);
      } catch (e) { toast(e.message); }
    };
  }
  $$("#chromedlg [data-close]").forEach(b => b.onclick = () => $("#chromedlg").close());
  $$("#chromeb [data-ccopy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.ccopy); toast("Copied"); } catch (_) { toast(b.dataset.ccopy); } });
  $("#chromedlg").showModal();
}
let CHV = null, CHQ = "";
function chromeHtml(C) {
  const st = r => r.got ? `<span class="st-ok">Chrome got ${r.got} ${ago(r.tried)}</span>` : r.tried ? `<span class="muted">Tried ${ago(r.tried)}${r.error ? ": " + esc(r.error) : ", nothing new"}</span>` : `<span class="muted">Not tried in Chrome yet</span>`;
  const rows = C.sites.filter(r => !CHQ || `${r.name} ${r.domain} ${r.theme_label}`.toLowerCase().includes(CHQ));
  return `${C.installed ? `<p class="small" style="margin-top:0"><span class="livedot"></span>Chrome found at <code>${esc(C.path)}</code>.</p>`
      : `<div class="optin"><p><b>Chrome or Chromium is not installed here.</b> Sites that need it are read through GDELT and news sitemaps only. Install it with <code>${esc(C.install)}</code>, then <button type="button" class="small" id="chrecheck2">Check again</button>.</p></div>`}
    
    <div class="kpis"><div class="kpi"><b>${C.cfg.chrome_sites.length}</b><span>sites picked</span></div><div class="kpi"><b>${C.sites.length}</b><span>sites that need Chrome</span></div>
      <div class="kpi"><b>${gbTxt(C.picked_gb)} GB</b><span>a month for your picks</span></div><div class="kpi"><b>${n(C.runs_month)}</b><span>core crawls a month</span></div></div>
    <h3>By theme</h3><div class="checks">${Object.entries(C.groups).map(([k, g]) => `<label><input type="checkbox" data-chg="${k}"${g.on ? " checked" : ""}><span>Walled sites in ${esc(g.label)}<small>${g.sites ? `${g.sites} need${g.sites === 1 ? "s" : ""} Chrome now, about ${gbTxt(g.gb_month)} GB a month` : "None need it now. Any that do later are covered"}</small></span></label>`).join("")}</div>
    <h3>Site by site <span class="muted small" style="text-transform:none;letter-spacing:0">from the crawl log: sites that refused plain requests or showed a bot check</span></h3>
    <input type="search" id="chq" placeholder="Filter sites" value="${esc(CHQ)}" aria-label="Filter sites" style="margin-bottom:8px;width:min(320px,100%)">
    ${rows.length ? `<div class="list">${rows.map(r => `<label class="li row chrow"><input type="checkbox" data-chs="${esc(r.name)}"${r.picked || r.by_theme ? " checked" : ""}${r.by_theme && !r.picked ? " disabled" : ""}>
        <span class="lt"><b>${esc(r.name)}</b> ${r.theme_label ? `<span class="badge">${esc(r.theme_label)}</span>` : ""}<br><span class="small">${st(r)}</span>${r.headlines ? `<span class="small muted"> · headlines from its news sitemap meanwhile</span>` : ""}</span>
        <span class="spacer"></span><span class="small muted num" style="text-align:right">${gbTxt(r.gb_month)} GB a month<br>${r.mb} MB a visit, ${r.basis}</span></label>`).join("")}</div>`
      : `<p class="small muted">${C.sites.length ? "No site matches." : "No site has refused plain requests yet. Sites show here once the crawl finds them walled."}</p>`}`;
}
/* ----- Settings, Where you are: the time zone briefs and schedules keep. Changing it restarts Piquet. ----- */
async function tzTab() {
  const box = $("#tzbox"); if (!box) return;
  let v; try { v = await api("/api/timezone"); } catch (e) { box.innerHTML = `<span class="small err">${esc(e.message)}</span>`; return; }
  const here = `This computer's${v.system ? ` (${v.system})` : v.here ? ` (${v.here})` : ""}`;
  box.innerHTML = `<select data-tz aria-label="Time zone"><option value="local"${v.tz === "local" ? " selected" : ""}>${esc(here)}</option>
    ${v.zones.map(z => `<option value="${esc(z)}"${z === v.tz ? " selected" : ""}>${esc(z.replace(/_/g, " "))}</option>`).join("")}</select>`;
  const sel = box.querySelector("[data-tz]");
  sel.onchange = async () => {
    if (!await confirmDo("Change the time zone?", `<p>Briefs and schedules follow ${esc(sel.options[sel.selectedIndex].text)}. Piquet restarts to use it.</p>`, "Change and restart")) { sel.value = v.tz; return; }
    try { await post("/api/timezone", { tz: sel.value }); toast("Restarting in the new time zone"); } catch (e) { toast(e.message); sel.value = v.tz; }
  };
}
/* ----- Settings, Crawling: named by default, or as a browser ----- */
async function crawlTab() {
  const box = $("#crawlbox"); if (!box) return;
  let v; try { v = await api("/api/crawling"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  box.innerHTML = `<div class="checks">
    <label><input type="radio" name="crawl_id" value="honest"${v.identity === "honest" ? " checked" : ""}><span><b>Named</b><small><code>${esc(v.agent)}</code></small></span></label>
    <label><input type="radio" name="crawl_id" value="browser"${v.identity === "browser" ? " checked" : ""}><span><b>As a browser</b><small>Chrome or Safari</small></span></label></div>`;
  box.querySelectorAll('[name="crawl_id"]').forEach(r => r.onchange = async () => {
    if (r.value === "browser" && !await ipNotice("identity")) { crawlTab(); return; }
    try { await post("/api/crawling", { identity: r.value }); toast(r.value === "honest" ? "Named crawling from the next pull" : "Browser crawling from the next pull"); }
    catch (e) { toast(e.message); crawlTab(); } });
}
/* ----- Settings, Crawling: the IP reputation guard, when to warn, pause pulls and stop. 0 is off. ----- */
async function iprgTab(v) {
  const box = $("#iprgbox"); if (!box) return;
  try { v = v || await api("/api/iprguard"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const f = (k, label, max) => `<label>${label}<input type="number" data-iprg="${k}" min="0" max="${max}" value="${v[k]}"></label>`;
  box.innerHTML = `<div class="form">
      <label>Within, minutes<input type="number" data-iprg="minutes" min="1" max="60" value="${v.minutes}"></label>
      ${f("warn_points", "Warn on a fall of, points", 50)}
      ${f("pause_fall", "Pause pulls on a fall of, points", 50)}${f("pause_below", "Pause pulls below a score of", 99)}
      ${f("stop_fall", "Stop Piquet on a fall of, points", 50)}${f("stop_below", "Stop Piquet below a score of", 99)}</div>
    <p class="small muted">0 is off.</p>`;
  box.querySelectorAll("[data-iprg]").forEach(i => i.onchange = async () => {
    try { iprgTab(await post("/api/iprguard", { [i.dataset.iprg]: +i.value })); toast("Saved"); } catch (e) { toast(e.message); iprgTab(); } });
}
/* ----- Settings, Crawling: encrypted DNS for Piquet's own lookups, on or off with a yes/no that says what it does ----- */
async function dohTab(v) {
  const box = $("#dohbox"); if (!box) return;
  try { v = v || await api("/api/securedns"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const on = v.provider, name = on ? v.providers[on] : "";
  box.innerHTML = `<div class="checks"><label><input type="checkbox" id="dohon"${on ? " checked" : ""}><span><b>${on ? `On, through ${esc(name)}` : "Off"}</b>
      <small>${on ? `${n(v.encrypted)} lookups encrypted${v.fallback ? ` · <span class="err">${n(v.fallback)} went to the router</span>` : ""}` : "Lookups go to the router"}</small></span></label></div>
    <div class="row"><label class="small">Service <select id="dohprov">${Object.entries(v.providers).map(([k, l]) => `<option value="${k}"${k === (on || "cloudflare") ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label></div>
    ${v.fallback && v.error ? `<p class="small err">${esc(v.error)} · ${ago(v.error_at)}</p>` : ""}`;
  const set = async prov => {
    try { dohTab(await post("/api/securedns", { provider: prov })); toast(prov ? `Encrypted DNS on, through ${v.providers[prov]}` : "Encrypted DNS off"); }
    catch (e) { toast(e.message); dohTab(); }
  };
  $("#dohon").onchange = async e => {
    const prov = $("#dohprov").value, want = e.target.checked, who = esc(v.providers[prov]);
    const ok = want
      ? await confirmDo("Turn on encrypted DNS?",
        `<p>Before Piquet opens a site it looks up the site's address. Right now that question goes to your router and ISP in plain text, so they see the name of every site Piquet reads.</p>
         <p>With this on, Piquet asks <b>${who}</b> instead, over an encrypted connection. Your router and ISP no longer see those lookups.</p>
         <p><b>What it hides:</b> the names Piquet looks up.<br><b>What it does not hide:</b> that this machine is online, how much data it uses, and the addresses it connects to. Most sites still show their name when the secure connection opens.</p>
         <p><b>Who sees the lookups instead:</b> ${who}.</p>
         <p>Only Piquet changes. The machine's own settings, other apps and other devices on your network keep using the router. Names on your home network still go to the router.</p>
         <p>If ${who} can't be reached, Piquet asks the router so pulls keep working, and this box shows how often that happened. You can turn it off here at any time.</p>`, "Turn on")
      : await confirmDo("Turn off encrypted DNS?",
        `<p>Piquet will go back to asking your router for each site's address. Your router and ISP will see the names of the sites Piquet reads again.</p>`, "Turn off");
    if (!ok) { e.target.checked = !want; return; }
    set(want ? prov : "");
  };
  $("#dohprov").onchange = async e => {
    if (!on) return;
    const to = esc(v.providers[e.target.value]);
    if (await confirmDo(`Switch to ${v.providers[e.target.value]}?`, `<p>Piquet's lookups will go to <b>${to}</b> instead of ${esc(name)}. ${to} sees the names Piquet looks up; your router and ISP still don't.</p>`, "Switch")) set(e.target.value);
    else e.target.value = on;
  };
}
/* ----- Devices, Access key: the key other devices sign in with, set by the host; a code to scan for the address ----- */
async function accessTab(v) {
  const box = $("#accessbox"); if (!box) return;
  try { v = v || await api("/api/access"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  DV.acc = v; if (typeof dvGlance === "function") dvGlance();
  if (!v.host) {
    box.innerHTML = `<p style="margin-top:0">Signed in with the access key. Only the host can change it.</p><div class="row"><button type="button" class="ghost" data-aout>Sign out</button></div>`;
    box.querySelector("[data-aout]").onclick = async () => { try { await post("/api/signout"); } catch (_) {} location.reload(); };
    ["#accdevs", "#accguest", "#accprofs"].forEach(q => { const x = $(q); if (x) x.innerHTML = `<p class="small muted">Only the host can change this.</p>`; });
    return;
  }
  box.innerHTML = `
    <div class="acc">${v.local_only ? "" : `<div class="qrbox">${v.qr.replace(/width="\d+" height="\d+"/, 'width="180" height="180"')}</div>`}
      <div class="acc-d"><p style="margin-top:0"><b>${v.default ? "Default key in use: lahire" : v.on ? "Key set" : "No key set: other devices are locked out"}</b></p>
        <label>${v.on && !v.default ? "New key" : "Key"}<input type="password" id="acck" autocomplete="new-password" minlength="${v.min}" maxlength="200"></label>
        <label>Type it again<input type="password" id="acck2" autocomplete="new-password" maxlength="200"></label>
        <label class="small"><input type="checkbox" id="accshow"> Show</label>
        ${v.local_only ? "" : `<label>Address for other devices<input type="text" readonly value="${esc(v.link)}"></label>`}
        <div class="row"><button type="button" data-aset>${v.on && !v.default ? "Change key" : "Set key"}</button>${v.local_only ? "" : `<button type="button" class="ghost" data-acopy>Copy address</button>`}${v.on ? `<button type="button" class="ghost" data-aoff>Remove key</button>` : ""}</div></div></div>`;
  const k = $("#acck"), k2 = $("#acck2");
  $("#accshow").onchange = e => { k.type = k2.type = e.target.checked ? "text" : "password"; };
  box.querySelector("[data-aset]").onclick = async () => {
    if (k.value.trim().length < v.min) return toast(`At least ${v.min} characters`);
    if (k.value !== k2.value) return toast("The two keys differ");
    if (v.on && !v.default && !await confirmDo("Change the key?", "<p>Every other device is signed out and signs in with the new key.</p>", "Change key")) return;
    try { accessTab(await post("/api/access", { key: k.value })); toast("Key set"); } catch (e) { toast(e.message); }
  };
  box.querySelectorAll("[data-aoff]").forEach(b => b.onclick = async () => { if (await confirmDo("Remove the key?", "<p>Every other device is signed out and locked out until a key is set again.</p>", "Remove key")) { try { accessTab(await post("/api/access", { off: true })); toast("Key removed"); } catch (e) { toast(e.message); } } });
  box.querySelectorAll("[data-acopy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(v.link); toast("Copied"); } catch (_) { toast(v.link); } });
  accDevices();
}
/* ----- Devices, Access key: each device's profile, the profiles, and what new devices start as (the host and Owners) ----- */
// A change that gives a device more access comes back from the server (409) with what it adds. That is shown, and the
// change is sent again only once confirmed; null when the reader said no.
async function postGrant(url, body) {
  try { return await post(url, body); }
  catch (e) {
    const d = e.body && e.body.delta; if (!d) throw e;
    const li = [...(d.owner ? ["<b>Owner</b>: everything, including the host's controls and other devices' access"] : []),
      ...d.pages.map(x => `Page: ${esc(x)}`), ...d.abilities.map(x => esc(x))];
    if (!await confirmDo("Give more access?", `<p>${esc(e.message)}</p><p>This adds:</p><ul>${li.map(x => `<li>${x}</li>`).join("")}</ul>`, "Give this access")) return null;
    return post(url, { ...body, confirm: true });
  }
}
const accSum = p => p.owner ? "Everything, including the host's controls" : [`${p.pages.length} of ${Object.keys(AD.d.pages).length} pages`, ...p.abilities.map(a => AD.d.abilities[a])].join(" · ");
const AD = { d: null };
async function accDevices(d) {
  const box = $("#accdevs"), gb = $("#accguest"), pb = $("#accprofs"); if (!box || !gb || !pb) return;
  if (!d && !AD.d) box.innerHTML = gb.innerHTML = pb.innerHTML = loaderHtml();
  try { d = AD.d = d || await api("/api/devices"); } catch (e) { box.innerHTML = gb.innerHTML = pb.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const pick = (sel, skipOwner) => d.profiles.filter(p => !(skipOwner && p.owner)).map(p => `<option value="${esc(p.id)}"${p.id === sel ? " selected" : ""}>${esc(p.name)}</option>`).join("");
  box.innerHTML = `<h3>Devices <span class="muted">${n(d.devices.length)}</span></h3>${d.devices.length ? `<div class="list">${d.devices.map(x => `<div class="li row">${devIcon(x.kind, x.color)}
      <span class="lt"><b>${esc(x.name)}</b>${x.blocked ? ` <span class="badge" style="color:var(--flash)">Blocked</span>` : ""}<br><span class="small muted">${esc(x.words && x.words !== x.name ? x.words : x.kind)}${x.last ? ` · last on ${ago(x.last)}` : ""}</span></span>
      <span class="spacer"></span><select data-adev="${esc(x.id)}" aria-label="Profile for ${esc(x.name)}">${pick(x.profile)}</select></div>`).join("")}</div>` : `<p class="help">No other device has signed in yet.</p>`}`;
  gb.innerHTML = `<div class="panel tbguest"><h3>Guest access</h3>
      <div class="form"><label>New devices start as<select id="accdef">${pick(d.default, true)}</select></label>
        <label>They open on<select id="gstart"><option value="">The page they ask for (the HUB)</option>
          <optgroup label="Pages">${Object.entries(d.pages).map(([k, l]) => `<option value="${esc(k)}"${(d.guest || {}).start === k ? " selected" : ""}>${esc(l)}</option>`).join("")}</optgroup>
          ${(d.views || []).length ? `<optgroup label="Widget views">${d.views.map(v => `<option value="view=${esc(v.id)}"${(d.guest || {}).start === "view=" + v.id ? " selected" : ""}>${esc(v.name)}</option>`).join("")}</optgroup>` : ""}</select></label>
        <label class="row"><input type="checkbox" id="glock"${(d.guest || {}).lock ? " checked" : ""}${(d.guest || {}).start ? "" : " disabled"}> Keep them on it (locked)</label></div>
      <div class="row"><button type="button" class="small primary" id="gsave">Save guest access</button><button type="button" class="small" id="gapply">Apply to guests now</button></div></div>`;
  pb.innerHTML = `<h3>Access profiles <span class="muted">${n(d.profiles.length)}</span></h3><div class="list">${d.profiles.map(p => `<div class="li"><div class="row"><span class="lt"><b>${esc(p.name)}</b>${p.builtin ? ` <span class="badge">Built in</span>` : ""}</span><span class="spacer"></span>
      ${p.builtin ? "" : `<button type="button" class="small ghost" data-apedit="${esc(p.id)}">Edit</button><button type="button" class="small ghost" data-apdel="${esc(p.id)}">Delete</button>`}</div>
      <div class="small muted">${esc(p.about || accSum(p))}</div>
      ${p.builtin && !p.owner ? `<details class="small"><summary>Pages and abilities</summary>${esc(p.pages.map(k => d.pages[k]).join(", "))}${p.abilities.length ? `<br>${esc(p.abilities.map(a => d.abilities[a]).join(", "))}` : ""}</details>` : ""}</div>`).join("")}</div>
    <div class="row" style="margin-top:8px"><button type="button" id="apnew">New profile</button></div>`;
  const send = async (url, body, ok) => { try { const r = await postGrant(url, body); accDevices(r || undefined); if (r && ok) toast(ok); } catch (e) { toast(e.message); accDevices(); } };
  box.querySelectorAll("[data-adev]").forEach(s => s.onchange = () => send("/api/devices/profile", { device: s.dataset.adev, profile: s.value }, "Changed. It takes effect on that device within seconds."));
  $("#accdef").onchange = e => send("/api/profiles/default", { id: e.target.value }, "New devices start as " + e.target.selectedOptions[0].textContent);
  $("#gstart").onchange = e => { $("#glock").disabled = !e.target.value; if (!e.target.value) $("#glock").checked = false; };
  $("#gsave").onclick = () => send("/api/guest/save", { start: $("#gstart").value, lock: $("#glock").checked }, "Guest access saved. Devices let in from now get it.");
  $("#gapply").onclick = async () => { const n_ = d.devices.filter(x => x.profile === d.default).length;
    if (await confirmDo("Apply guest access now?", `<p>${n_} device${n_ === 1 ? "" : "s"} on ${esc((d.profiles.find(p => p.id === d.default) || {}).name || "the guest profile")} get the start page${(d.guest || {}).lock ? " and are locked to it" : ""}. Devices already locked are left as they are.</p>`, "Apply"))
      send("/api/guest/apply", {}, "Applied"); };
  $("#apnew").onclick = () => accProfileEdit(null);
  pb.querySelectorAll("[data-apedit]").forEach(b => b.onclick = () => accProfileEdit(d.profiles.find(p => p.id === b.dataset.apedit)));
  pb.querySelectorAll("[data-apdel]").forEach(b => b.onclick = async () => { const p = d.profiles.find(x => x.id === b.dataset.apdel), n = d.devices.filter(x => x.profile === p.id).length;
    const to = (d.profiles.find(x => x.id === (d.default === p.id ? "work" : d.default)) || {}).name;
    if (await confirmDo(`Delete ${p.name}?`, n ? `<p>${n} device${n === 1 ? "" : "s"} on it move${n === 1 ? "s" : ""} to ${esc(to)}.</p>` : "<p>No device is on it.</p>", "Delete")) send("/api/profiles/delete", { id: p.id }, "Deleted"); });
}
async function accProfileEdit(p) {
  const d = AD.d, has = (list, k) => p ? list.includes(k) : false;
  const ticks = (all, list, name) => `<div class="checks">${Object.entries(all).map(([k, l]) => `<label><input type="checkbox" name="${name}" value="${esc(k)}"${has(list, k) ? " checked" : ""}><span>${esc(l)}</span></label>`).join("")}</div>`;
  if (!await confirmDo(p ? `Edit ${p.name}` : "New profile", `<label style="display:grid;gap:6px">Name<input type="text" id="apname" maxlength="40" value="${esc(p ? p.name : "")}"></label>
    <h3>Pages</h3>${ticks(d.pages, p ? p.pages : [], "appage")}<h3>Abilities</h3>${ticks(d.abilities, p ? p.abilities : [], "apab")}`, "Save")) return;
  const vals = n => $$(`input[name="${n}"]:checked`).map(i => i.value);
  try { const r = await postGrant("/api/profiles/save", { id: p ? p.id : undefined, name: $("#apname").value, pages: vals("appage"), abilities: vals("apab") }); if (r) { accDevices(r); toast("Saved"); } }
  catch (e) { toast(e.message); }
}
/* ----- Settings, Words: every word list that sorts and scores the news, each editable and resettable ----- */
async function wordsTab(v) {
  const box = $("#wordsbox"); if (!box) return;
  try { v = v || await api("/api/lexicon"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  box.innerHTML = ``
    + v.groups.map(g => `<h3>${esc(g.label)}</h3><div class="list">${g.lists.map(l => `
      <details class="li"><summary class="row"><span class="lt"><b>${esc(l.label)}</b> <span class="small muted">${l.terms.length} words${l.extra ? `, plus ${l.extra} from the Religion page` : ""}</span>${l.own ? ` <span class="badge">Yours</span>` : ""}</span></summary>
        <textarea rows="5" style="width:100%;margin-top:8px" data-wl="${esc(g.group)}|${esc(l.name)}" aria-label="Words for ${esc(l.label)}">${esc(l.terms.join(", "))}</textarea>
        <div class="row" style="margin-top:6px"><button type="button" data-wsave="${esc(g.group)}|${esc(l.name)}">Save</button>${l.own ? `<button type="button" class="ghost" data-wreset="${esc(g.group)}|${esc(l.name)}">Reset to Piquet's</button>` : ""}<span class="small muted" data-wmsg="${esc(g.group)}|${esc(l.name)}"></span></div>
      </details>`).join("")}</div>`).join("");
  const send = async (id, terms) => { const [group, name] = id.split("|"), m = box.querySelector(`[data-wmsg="${CSS.escape(id)}"]`);
    try { const r = await post("/api/lexicon", { group, name, terms }); toast(terms === null ? "Put back Piquet's words" : "Saved. The next analysis uses them."); wordsTab(r); }
    catch (e) { if (m) m.textContent = e.message; } };
  box.querySelectorAll("[data-wsave]").forEach(b => b.onclick = () => send(b.dataset.wsave, box.querySelector(`[data-wl="${CSS.escape(b.dataset.wsave)}"]`).value.split(/[,\n]/).map(x => x.trim()).filter(Boolean)));
  box.querySelectorAll("[data-wreset]").forEach(b => b.onclick = () => send(b.dataset.wreset, null));
}
/* ----- Settings, Scoring and GDELT pacing: the numbers behind precedence, grouping and searching ----- */
async function tuneTab(v) {
  const tb = $("#tunebox"), gb = $("#gdeltbox"); if (!tb || !gb) return;
  try { v = v || await api("/api/tune"); } catch (e) { tb.innerHTML = gb.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const num = r => `<label>${esc(r.label)}<input type="number" data-tk="${esc(r.key)}" min="${r.min}" max="${r.max}" step="${r.step}" value="${r.value}"><small class="faint">Piquet's: ${r.shipped}</small></label>`;
  const bar = id => `<div class="row" style="margin-top:10px"><button type="button" data-tsave="${id}">Save</button><button type="button" class="ghost" data-treset="${id}">Reset to Piquet's</button><span class="small muted" data-tmsg="${id}"></span></div>`;
  tb.innerHTML = `
    <div class="form">${v.scoring.map(num).join("")}</div>
    <h3>Category bonus</h3>
    <div class="form">${v.bonus.map(r => `<label>${esc(r.label)}<input type="number" data-tb="${esc(r.key)}" min="0" max="20" step="1" value="${r.value}"><small class="faint">Piquet's: ${r.shipped}</small></label>`).join("")}</div>${bar("scoring")}`;
  gb.innerHTML = `
    <div class="form">${v.gdelt.map(num).join("")}</div>${bar("gdelt")}
    <h3>Incidents</h3><div class="incbf small" data-src=""></div>`;
  incbfLoad(gb.querySelector(".incbf"));
  paceTab(v);
  const read = box => { const values = {}; box.querySelectorAll("[data-tk]").forEach(x => values[x.dataset.tk] = +x.value);
    const bonus = {}; box.querySelectorAll("[data-tb]").forEach(x => bonus[x.dataset.tb] = +x.value);
    return box === tb ? { values, bonus } : { values }; };
  const go = async (id, reset) => { const box = id === "scoring" ? tb : gb, m = box.querySelector(`[data-tmsg="${id}"]`);
    try { const r = await post("/api/tune", { ...read(box), reset }); toast(reset ? "Put back Piquet's numbers" : "Saved"); tuneTab(r); }
    catch (e) { m.textContent = e.message; } };
  [tb, gb].forEach(box => { box.querySelectorAll("[data-tsave]").forEach(b => b.onclick = () => go(b.dataset.tsave, false));
    box.querySelectorAll("[data-treset]").forEach(b => b.onclick = () => go(b.dataset.treset, true)); });
}
/* ----- System, Configuration, Network pacing: how hard Piquet uses the line; a yes/no lists what changes ----- */
function paceTab(v) {
  const box = $("#pacebox"); if (!box || !v.net) return;
  box.innerHTML = `<div class="form">${v.net.map(r => `<label>${esc(r.label)}<input type="number" data-pk="${esc(r.key)}" min="${r.min}" max="${r.max}" step="${r.step}" value="${r.value}"><small class="faint">Piquet's: ${r.shipped}</small></label>`).join("")}</div>
    <div class="row" style="margin-top:10px"><button type="button" id="pacesave">Save</button><button type="button" class="ghost" id="pacereset">Reset to Piquet's</button><span class="small muted" id="pacemsg"></span></div>`;
  const go = async reset => {
    const values = {}, lines = [];
    box.querySelectorAll("[data-pk]").forEach(x => { const r = v.net.find(q => q.key === x.dataset.pk), to = reset ? r.shipped : +x.value;
      values[r.key] = to; if (+to !== +r.value) lines.push(`<li>${esc(r.label)}: <b>${r.value}</b> → <b>${to}</b></li>`); });
    if (!lines.length) { toast("Nothing changed"); return; }
    if (!await confirmDo(reset ? "Put back Piquet's pacing?" : "Change network pacing?",
      `<p>These change at once, for every pull and page:</p><ul>${lines.join("")}</ul>
       <p>Higher numbers finish pulls sooner and put more on your line at once. If the router has been cutting this machine off, raise one number at a time and give it a day.</p>`, reset ? "Reset" : "Save")) return;
    try { const r = await post("/api/tune", { values }); toast("Pacing saved"); tuneTab(r); }
    catch (e) { $("#pacemsg").textContent = e.message; }
  };
  $("#pacesave").onclick = () => go(false); $("#pacereset").onclick = () => go(true);
}
async function chromeTab(refresh) {
  const box = $("#chromebox"); if (!box) return;
  if (refresh || !CHV) CHV = await api("/api/chrome");
  box.innerHTML = chromeHtml(CHV);
  const save = async body => {
    if (((body.add_sites || []).length || (body.add_groups || []).length || (body.groups || []).length > ((CHV && CHV.groups ? Object.values(CHV.groups).filter(g => g.on).length : 0))) && !await ipNotice("chrome")) { chromeTab(); return; }
    try { const C = await post("/api/chrome", body); CHV = C; chromeTab(); toast(`Saved. Estimated use now ${gbTxt(C.total_gb)} GB a month.`); }
    catch (e) { toast(e.message); } };
  box.querySelectorAll("[data-chs]").forEach(c => c.onchange = () => save(c.checked ? { add_sites: [c.dataset.chs] } : { remove_sites: [c.dataset.chs] }));
  box.querySelectorAll("[data-chg]").forEach(c => c.onchange = () => save(c.checked ? { add_groups: [c.dataset.chg] } : { remove_groups: [c.dataset.chg] }));
  const q = $("#chq"); q.oninput = () => { CHQ = q.value.trim().toLowerCase(); const pos = q.selectionStart; chromeTab(); const q2 = $("#chq"); q2.focus(); q2.setSelectionRange(pos, pos); };
  const rc = $("#chrecheck2"); if (rc) rc.onclick = async () => { CHV = await post("/api/chrome?recheck=1&preview=1", {}); chromeTab(); toast(CHV.installed ? "Chrome found." : "Still not found."); };
}
$("#modebtn").onclick = () => setTheme({ ...themePref(), mode: document.documentElement.dataset.mode === "dark" ? "light" : "dark" });
applyTheme();
$("#setsave").onclick = () => saveSettings(true).catch(e => $("#setmsg").textContent = e.message);
// Email and text off at once: both unticked and saved now. The addresses and password stay for turning back on.
document.addEventListener("click", async e => {
  if (!e.target.closest("#chanoff")) return;
  document.querySelectorAll('#setbody [name="chan"]').forEach(x => x.checked = false);
  try { if (await saveSettings(false) === false) return; $("#chanoff")?.closest(".row").remove(); toast("Email and text are off"); }
  catch (err) { $("#setmsg").textContent = err.message; }
});
$("#setreset").onclick = () => { renderSettings(); toast("Changes discarded"); };
$$("dialog [data-close]").forEach(b => b.onclick = () => b.closest("dialog").close());

/* ================= reports ================= */
const RSECT = [["foryou", "For you"], ["bluf", "Bottom line"], ["priority", "Flash and Immediate events"], ["hot", "Hot topics"], ["war", "War Room"], ["cip", "CIP near you"], ["modules", "Your pages"], ["wire", "The Wire"]];
async function openReports(pre = {}) {
  const saved = await api("/api/reports"), gone = await api("/api/trash?kind=report").catch(() => []);
  const sel = pre.sections || RSECT.map(s => s[0]);
  $("#repbody").innerHTML = `
    <div class="form" style="margin-top:12px"><label>Title<input type="text" id="rtitle" value="${esc(pre.title || "")}" placeholder="Piquet report"></label>
      <label>Window<select id="rhours"><option value="6">6 hours</option><option value="12">12 hours</option><option value="24" selected>24 hours</option><option value="36">36 hours</option></select></label>
      <label>Scope<select id="rscope"><option value="mine">Ranked for me</option><option value="all">Everything, by precedence</option></select></label></div>
    <h3>Sections</h3><div class="checks">${RSECT.map(([k, l]) => `<label><input type="checkbox" name="rsec" value="${k}"${sel.includes(k) ? " checked" : ""}> ${l}</label>`).join("")}</div>
    <h3>Saved reports</h3>${saved.length ? `<div class="row"><button type="button" data-rbrowse>Open a saved report… <span class="muted">${n(saved.length)}</span></button></div>` : `<p class="small muted">None yet.</p>`}
    ${gone.length ? `<details class="small"><summary>Recently deleted <span class="muted">${n(gone.length)}</span></summary><div class="list">${gone.map(t => `<div class="li row"><span class="lt">${esc(t.title)}</span><span class="lm">deleted ${ago(t.deleted)}, kept until ${new Date(t.until * 1000).toLocaleDateString()}</span><span class="spacer"></span><button type="button" class="small" data-rrestore="${esc(t.id)}">Restore</button></div>`).join("")}</div></details>` : ""}
    `;
  $("#repmsg").textContent = "";
  $("#repbody").onclick = async e => { if (e.target.closest("[data-rbrowse]")) return repBrowse(pre);
    const ph = e.target.closest("[data-rpush]"); if (ph) { e.preventDefault(); return pushDoc("report", ph.dataset.rpush); }
    const rs = e.target.closest("[data-rrestore]");
    if (rs) { try { const r = await post("/api/trash/restore", { kind: "report", id: rs.dataset.rrestore }); await openReports(pre); $("#repmsg").textContent = `Restored “${r.title}”`; } catch (err) { $("#repmsg").textContent = err.message; } return; }
    const b = e.target.closest("[data-rdel]"); if (!b) return;
    try { const r = await post("/api/report/delete", { id: b.dataset.rdel, kind: "report" }); await openReports(pre);
      $("#repmsg").innerHTML = `Moved “${esc(r.title)}” to Recently deleted. <button type="button" class="small ghost" data-rrestore="${esc(b.dataset.rdel)}">Undo</button>`; }
    catch (err) { $("#repmsg").textContent = err.message; } };
  if (!$("#repdlg").open) $("#repdlg").showModal();
}
// A saved report: the browser by date, with its formats, Send to phone and Delete beside its preview.
async function repBrowse(pre) {
  const fmt = r => `<p class="row small">${["html", "md", "txt", "json"].map(f => `<a href="/api/report?id=${encodeURIComponent(r.id)}&format=${f}&dl=${f === "html" ? 0 : 1}" target="_blank" rel="noopener">${f === "html" ? "View or print" : f.toUpperCase()}</a>`).join(" · ")}</p>
    <p class="row">${starBtn("report", r.id, r.title)}<button type="button" class="small" data-bwrpush="${esc(r.id)}">Send to phone</button><button type="button" class="small ghost" data-bwrdel="${esc(r.id)}">Delete</button></p>`;
  const go = browse({ title: "Saved reports", action: "View or print", preview: fmt,
    items: async () => (await api("/api/browse?kind=reports")).items.filter(x => !x.id.startsWith("p:")) });
  const d = document.getElementById("bwdlg");
  d.onclick = async e => {
    const p = e.target.closest("[data-bwrpush]"); if (p) { pushDoc("report", p.dataset.bwrpush); return; }
    const x = e.target.closest("[data-bwrdel]"); if (!x) return;
    try { const r = await post("/api/report/delete", { id: x.dataset.bwrdel, kind: "report" }); bwEnd(null); toast(`Moved “${r.title}” to Recently deleted`); openReports(pre); } catch (err) { toast(err.message); } };
  const pick = await go; d.onclick = null;
  if (pick) window.open(`/api/report?id=${encodeURIComponent(pick[0].id)}&format=html&dl=0`, "_blank", "noopener");
}
// Send a brief, report, handoff or one event to the phone: the attachment's format and which dossier first.
async function pushDoc(what, id) {
  let M;
  try { M = await api("/api/dossiers"); } catch (e) { toast(e.message); return; }
  const live = M.dossiers.filter(d => d.active && d.topic);
  if (!live.length) { toast("No dossier is set up. Open Dossiers and make one."); return; }
  const fmts = [["pdf", "PDF"], ["text", "Text file"], ...(what === "report" || what === "handoff" ? [["md", "Markdown"]] : []), ["none", "No attachment"]];
  $("#snh").textContent = { brief: "Send this brief", report: "Send this report", handoff: "Send this handoff", event: "Send this event" }[what] || "Send to phone";
  $("#snb").innerHTML = `<h3 style="margin-top:0">Attach as</h3><div class="checks">${fmts.map(([k, l], i) => `<label><input type="radio" name="sn_as" value="${k}"${i === (M.pdf_ok ? 0 : 1) ? " checked" : ""}${k === "pdf" && !M.pdf_ok ? " disabled" : ""}><span>${l}${k === "pdf" && !M.pdf_ok ? "<small>Needs Chrome or Chromium on this machine</small>" : ""}</span></label>`).join("")}</div>
    <div class="form" style="margin-top:10px"><label>To<select name="sn_to"><option value="" selected disabled>Pick a dossier</option>${live.map(d => `<option value="${esc(d.id)}">${esc(d.name)}${d.encrypt.on ? " (sealed: text only)" : ""}</option>`).join("")}${live.length > 1 ? `<option value="*">Every dossier (${live.length})</option>` : ""}</select></label></div>`;
  $("#snmsg").textContent = "";
  const key = `${what}-${id}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  const pick = () => { const as = ($("#snb").querySelector('[name="sn_as"]:checked') || {}).value || "text", sel = $("#snb").querySelector('[name="sn_to"]'), to = sel.value;
    return { as, to, label: to === "*" ? `every dossier (${live.length})` : to ? sel.selectedOptions[0].textContent.replace(/ \(sealed: text only\)$/, "") : "" }; };
  const label = () => { const p = pick(), f = (fmts.find(x => x[0] === p.as) || [0, ""])[1];
    $("#sngo").disabled = !p.to; $("#sngo").textContent = p.to ? `Send${p.as === "none" ? "" : " as " + f} to ${p.label}` : "Send"; };
  $("#snb").onchange = label; label();
  $("#sngo").onclick = async () => {
    const p = pick(); if (!p.to) return;
    $("#sngo").disabled = true; $("#snmsg").textContent = "Sending";
    try { const r = await api(`/api/push?what=${what}&id=${encodeURIComponent(id)}&as=${p.as}&dossier=${encodeURIComponent(p.to)}&key=${encodeURIComponent(key)}`, { method: "POST" });
      $("#sndlg").close(); toast(r && r.again ? `Already sent to ${p.label}` : `Sent to ${p.label}`); }
    catch (e) { $("#snmsg").textContent = "Not sent: " + e.message; $("#sngo").disabled = false; }
  };
  $("#sndlg").showModal();
}
async function saveReport(email, phone) {
  const body = { title: $("#rtitle").value.trim(), hours: +$("#rhours").value, scope: $("#rscope").value,
    sections: [...$$('#repbody [name="rsec"]:checked')].map(x => x.value) };
  if (saveReport.on) return; saveReport.on = true;
  const btns = ["#repsave", "#repemail", "#reppush"].map(s => $(s)).filter(Boolean); btns.forEach(b => { b.disabled = true; });
  $("#repmsg").textContent = email ? "Saving and sending" : "Saving";
  try {
    const r = await post("/api/report" + (email ? "?email=1" : ""), body);
    if (phone) { await pushDoc("report", r.id); $("#repmsg").textContent = "Saved"; await openReports({ sections: body.sections, title: body.title }); return; }
    await openReports({ sections: body.sections, title: body.title });
    $("#repmsg").innerHTML = (r.email_error ? "Saved, but the email failed: " + esc(r.email_error) : email ? "Saved and emailed" : "Saved")
      + ` · <a href="/api/report?id=${esc(r.id)}&format=html" target="_blank" rel="noopener">Open “${esc(body.title || "Piquet report")}”</a>`;
  } catch (e) { $("#repmsg").textContent = e.message; }
  finally { saveReport.on = false; btns.forEach(b => { b.disabled = false; }); }
}
$("#repbtn").onclick = () => openReports();
$("#repsave").onclick = () => saveReport(false);
$("#repemail").onclick = () => saveReport(true);
$("#reppush").onclick = () => saveReport(false, true);
// Map plugins, each on or off for every device: saved as each is switched (not with Save).
async function plugLoad() { const box = $("#plugbox"); if (!box) return;
  let d; try { d = await api("/api/plugins"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  box.innerHTML = `<div class="plugs">${d.plugins.map(x => `<label class="plug"><input type="checkbox" data-plug="${esc(x.id)}"${x.on ? " checked" : ""}><span><b>${esc(x.label)}</b><small>${esc(x.about)}</small></span></label>`).join("")}</div><div id="geobox"></div>`;
  geoBox(); }
// Place names from GeoNames: downloaded once on approval, kept, sorted again for the theaters' countries.
async function geoBox() {
  const box = $("#geobox"); if (!box) return;
  let g; try { g = await api("/api/geonames"); } catch (_) { box.innerHTML = ""; return; }
  const run = g.state === "running";
  box.innerHTML = `<h3>Place names <span class="muted">GeoNames, CC BY 4.0</span></h3>
    <p class="small">${run ? "Reading…" : g.n ? `${n(g.n)} towns kept, ${n(g.story)} other names counted in stories${g.downloaded ? `; downloaded ${esc(new Date(g.downloaded * 1000).toLocaleDateString())}` : ""}` : g.state === "failed" || g.state === "stopped" ? `${esc(g.state)}: ${esc(g.msg)}` : "Not downloaded."}</p>
    <div class="row">${run ? `<button type="button" class="small" data-geostop>Stop</button>` : `<button type="button" class="small" data-geogo>${g.kept ? "Sort again" : "Download"}</button>`}</div>`;
  if (run) setTimeout(geoBox, 4000);
}
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-geogo],[data-geostop]"); if (!b) return;
  try {
    if (b.dataset.geostop !== undefined) await post("/api/geonames/stop", {});
    else { if (!await askData("geo", {}, null, "Download")) return; await post("/api/geonames/start", {}); toast("Reading the place names"); }
  } catch (er) { toast(er.message); }
  geoBox();
});
document.addEventListener("change", async e => { const c = e.target.closest && e.target.closest("[data-plug]"); if (!c) return; e.stopPropagation();
  try { await post("/api/plugins", { set: { [c.dataset.plug]: c.checked } }); toast(`${c.closest("label").querySelector("b").textContent} ${c.checked ? "on" : "off"}`); } catch (er) { toast(er.message); c.checked = !c.checked; } }, true);
new MutationObserver(() => { const b = $("#plugbox"); if (b && !b.dataset.on) { b.dataset.on = "1"; plugLoad(); } }).observe(document.body, { childList: true, subtree: true });

// Settings, Updates: where updates come from. Going back to origin from a fork leaves the fork's own commits for a merge by hand.
document.addEventListener("change", e => { if (e.target.id !== "upfrom") return; document.querySelectorAll("#upsrc .upfork").forEach(x => x.hidden = e.target.value !== "fork"); });
document.addEventListener("click", async e => {
  if (!e.target.closest || !e.target.closest("#upsrcgo")) return;
  const box = $("#upsrc"), from = $("#upfrom").value, was = box.dataset.from;
  const body = { from, url: ($("#upurl") || {}).value || "", branch: ($("#upbr") || {}).value || "main" };
  if (from === "origin" && was === "fork" && !await confirmDo("Go back to origin?", `<p>Updates come from origin again. Commits only your fork has stay on this copy, and origin's updates wait until you merge the two by hand (git fetch origin, then git merge origin/main, resolving any conflicts yourself).</p>`, "Go back to origin")) return;
  if (from === "fork" && was !== "fork" && !await confirmDo("Update from your fork?", `<p>Updates install from your fork's branch. If you go back to origin later, you'll need to merge your fork's commits with origin yourself. With "Only install updates signed by a trusted key" on, your commits must be signed by a key in deploy/trusted-signers.</p>`, "Use my fork")) return;
  try { const r = await post("/api/updatesource", body); box.dataset.from = r.from; toast(r.from === "fork" ? "Updates now come from your fork" : "Updates now come from origin");
    if (typeof updLabel === "function") updLabel({ ...UPD, avail: null }); }
  catch (err) { toast(err.message); }
});

// Settings, Local LLM: a model on this machine or network (Ollama) that PIQB may ask about a claim. Off unless set.
async function llmTab(v) {
  const box = $("#llmbox"); if (!box) return;
  try { v = v || await api("/api/llm"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  box.innerHTML = `<div class="checks"><label><input type="checkbox" id="llmon"${v.on ? " checked" : ""}><span>Use a local model</span></label></div>
    <div class="form" style="margin-top:8px"><label>Address<input type="text" id="llmurl" value="${esc(v.url)}" placeholder="http://127.0.0.1:11434"></label>
      <label>Model<input type="text" id="llmmodel" value="${esc(v.model)}" placeholder="qwen2.5:7b" list="llmlist"><datalist id="llmlist"></datalist></label></div>
    <div class="row" style="margin-top:8px"><button type="button" id="llmtest">Test</button><button type="button" class="primary" id="llmsave">Save</button><span class="small muted" id="llmmsg"></span></div>`;
  const read = () => ({ on: $("#llmon").checked, url: $("#llmurl").value.trim(), model: $("#llmmodel").value.trim() });
  $("#llmtest").onclick = async () => { const m = $("#llmmsg"); m.textContent = "Asking…";
    try { const r = await post("/api/llm/test", read());
      if (!r.ok) { m.textContent = r.error; return; }
      $("#llmlist").innerHTML = r.models.map(x => `<option value="${esc(x)}">`).join("");
      if (!$("#llmmodel").value && r.models.length) $("#llmmodel").value = r.models[0];
      m.textContent = r.models.length ? `Answered: ${r.models.join(", ")}` : "Answered, but it has no models yet: ollama pull qwen2.5:7b";
    } catch (e) { m.textContent = e.message; } };
  $("#llmsave").onclick = async () => { try { llmTab(await post("/api/llm", read())); toast("Saved"); } catch (e) { toast(e.message); } };
}
