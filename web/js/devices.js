/* ================= Devices (the host and Owners) =================
   Everything about the devices that use this Piquet in one place: who is asking to come in (approve with a profile,
   deny, or deny and block), the welcome page a new device sees, every connection and what it did (Name, Kick, Block,
   Remove, Ban, profile), the access key and its address, and the access profiles with what new devices start as. */
const DV = { hours: 24, last: 0, tab: (() => { try { return localStorage.getItem("piquet.dvtab") || "conn"; } catch (_) { return "conn"; } })() };
// Three tabs: Connections (who is asking, who came, blocked and banned), Access (key, profiles, welcome page), Screens.
function dvTab(t) {
  if (!["conn", "access", "screens"].includes(t)) t = "conn";
  DV.tab = t; try { localStorage.setItem("piquet.dvtab", t); } catch (_) {}
  $$("#dvtabs [data-dvtab]").forEach(b => b.classList.toggle("cur", b.dataset.dvtab === t));
  $$("#v-devices [data-dvpane]").forEach(p => { p.hidden = p.dataset.dvpane !== t; });
  $("#dvwin").hidden = t !== "conn";
}
$("#dvtabs").addEventListener("click", e => { const b = e.target.closest("[data-dvtab]"); if (b) dvTab(b.dataset.dvtab); });
// The Access tab's own tabs: Access key, Devices, Guest access, Profiles and Welcome page, the last one kept.
const ACC_TABS = ["key", "devs", "guest", "profiles", "welcome", "agents"];
function accTab(t) {
  if (!ACC_TABS.includes(t)) t = "key";
  try { localStorage.setItem("piquet.acctab", t); } catch (_) {}
  $$("#acctabs [data-acctab]").forEach(b => { const on = b.dataset.acctab === t; b.classList.toggle("cur", on); b.setAttribute("aria-selected", on); });
  $$("#v-devices [data-accpane]").forEach(p => { p.hidden = p.dataset.accpane !== t; });
}
$("#acctabs").addEventListener("click", e => { const b = e.target.closest("[data-acctab]"); if (b) accTab(b.dataset.acctab); });
accTab((() => { try { return localStorage.getItem("piquet.acctab"); } catch (_) { return ""; } })());
async function loadDevices() {
  dvTab(DV.tab);
  $("#dvwin").innerHTML = [[1, "1h"], [24, "24h"], [72, "3d"], [168, "7d"]].map(([h, l]) => `<button type="button" data-dvh="${h}" class="${DV.hours === h ? "on" : ""}">${l}</button>`).join("");
  await Promise.all([dvRequests(), loadConns(), accessTab(), dvViews(), dvKiosks(), dvScreens(), dvAgents()]);
  dvGlance();
}
// Each tab opens on At a glance: what is waiting and on now, how the key stands, the screens and links kept.
function dvGlance() {
  const R = DV.req, C = typeof CN !== "undefined" && CN.d, A = DV.acc, K = DV.kio, S = DV.scr, W = typeof VW !== "undefined" && VW.meta;
  const held = C ? (C.blocked || []).length + (C.bans || []).length : null, num = x => x == null ? "–" : n(x);
  tabGlance($('#v-devices [data-dvpane="conn"]'), [
    { v: num(R && R.pending.length), l: "asking to come in", cls: R && R.pending.length ? "bad" : "" },
    { v: num(C && C.count), l: "other devices on now" },
    { v: num(C && Object.keys(C.devices || {}).length), l: `devices seen, last ${DV.hours} h` },
    { v: num(held), l: "blocked or banned" }], { key: "dvconn" });
  tabGlance($('#v-devices [data-dvpane="access"]'), [
    { v: !A ? "–" : A.default ? "Default" : A.on ? "Set" : "None", l: "access key", cls: A && (A.default || !A.on) ? "bad" : A ? "good" : "" },
    { v: num(R && R.profiles.length), l: "access profiles" },
    { v: num(R && R.decided.length), l: "requests decided" }], { key: "dvacc" });
  tabGlance($('#v-devices [data-dvpane="screens"]'), [
    { v: num(S && S.devices.length), l: "screen sizes" },
    { v: num(W && W.views.length), l: "widget views" },
    { v: num(K && K.kiosks.length), l: "kiosk links" }], { key: "dvscr" });
}
$("#dvwin").addEventListener("click", e => { const b = e.target.closest("[data-dvh]"); if (!b) return; DV.hours = +b.dataset.dvh; loadDevices(); });
// Who is asking to come in, and the welcome page they see.
async function dvRequests(d) {
  const box = $("#dvreq"), wb = $("#dvwelcome");
  try { d = d || await api("/api/access/requests"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  DV.req = d; dvGlance();
  { const t = $("#dvtabs .dvbadge2"); if (t) { t.textContent = d.pending.length || ""; t.hidden = !d.pending.length; } }
  const pick = sel => d.profiles.map(p => `<option value="${esc(p.id)}"${p.id === sel ? " selected" : ""}>${esc(p.name)}</option>`).join("");
  box.innerHTML = `<h2>Asking to come in <span class="muted">${n(d.pending.length)}</span></h2>
    ${d.pending.length ? `<div class="list">${d.pending.map(r => `<div class="li dvrq"><div class="row">${devIcon(r.kind)}<span class="lt"><b>${esc(r.name)}</b> <span class="small muted">${esc(r.words)} · ${esc(r.ip)}${r.mac ? ` · ${esc(r.mac)}` : ""} · ${posted(r.at)}</span></span></div>
      ${r.message ? `<div class="note small">“${esc(r.message)}”</div>` : ""}
      <div class="row small"><label>Profile <select data-dvprof="${esc(r.id)}">${pick(r.profile || d.welcome.offer[0] || "read")}</select></label>
        <button type="button" class="primary small" data-dvok="${esc(r.id)}">Approve</button><button type="button" class="small" data-dvno="${esc(r.id)}">Deny</button><button type="button" class="small danger" data-dvblock="${esc(r.id)}">Deny and block</button></div></div>`).join("")}</div>`
      : `<p class="small muted">No one is waiting.</p>`}
    ${d.decided.length ? `<details class="small"><summary>Decided <span class="muted">${n(d.decided.length)}</span></summary><div class="list">${d.decided.map(r => `<div class="li"><b>${esc(r.name)}</b> <span class="muted">${esc(r.words)} · ${esc(r.ip)} · asked ${posted(r.at)}</span> · <b style="color:${r.status === "approved" ? "var(--ok)" : "var(--flash)"}">${r.status === "approved" ? `approved as ${esc(r.profile_name)}` : "denied"}</b> ${posted(r.decided)}</div>`).join("")}</div></details>` : ""}`;
  dvWelcome(d);
}
// The welcome page, as a dashboard: what it shows at a glance, its wording, a preview that follows every change, what
// is on it, and the access offered to those who ask. Nothing is saved until Save welcome page.
// The draft lives in DVW.w so a redraw (a new request coming in) keeps what is typed but not yet saved.
const DVW = { w: null };
function dvWelcome(d) {
  const wb = $("#dvwelcome"); if (!wb) return;
  const W = DVW.w = DVW.w || { ...d.welcome, offer: [...(d.welcome.offer || [])] }, offerable = d.profiles.filter(p => !p.owner);
  const name = id => (offerable.find(p => p.id === id) || {}).name || id;
  const prevHtml = () => `<b class="dvwpt">${esc(W.title || "Piquet")}</b>${W.message ? `<p class="small dvwpm">${esc(W.message)}</p>` : ""}
    ${W.key ? `<div class="dvwpf">Access key</div>` : ""}
    ${W.requests ? `<div class="dvwpb">Request access</div>${W.offer.length ? `<p class="small muted">Asking for: ${esc(W.offer.map(name).join(", "))}</p>` : ""}` : ""}
    ${!W.key && !W.requests ? `<p class="small muted">No way in from this page.</p>` : ""}`;
  const draw = () => {
    const tog = (k, label) => `<button type="button" data-dvwt="${k}" aria-pressed="${!!W[k]}">${esc(label)}</button>`;
    wb.innerHTML = `<div class="dashg dvwdash">
      <section class="dcard"><header class="dhead"><h3>At a glance</h3></header><div class="dbody"><div class="kpis dglance">
        <div class="kpi"><b class="dvwkt">${esc(W.title || "Piquet")}</b><small>title</small></div>
        <div class="kpi"><b>${W.key ? "On" : "Off"}</b><small>access key field</small></div>
        <div class="kpi"><b>${W.requests ? "On" : "Off"}</b><small>request access</small></div>
        <div class="kpi"><b>${n(W.offer.length)}</b><small>profiles offered</small></div>
        <div class="kpi"><b>${n(d.pending.length)}</b><small>asking now</small></div></div></div></section>
      <section class="dcard" style="--dw:6"><header class="dhead"><h3>Wording</h3></header><div class="dbody"><div class="form">
        <label>Title<input id="dvwt" maxlength="60" value="${esc(W.title)}" placeholder="Piquet"></label>
        <label>Message<textarea id="dvwm" rows="4" maxlength="1000">${esc(W.message)}</textarea></label></div></div></section>
      <section class="dcard" style="--dw:6"><header class="dhead"><h3>Preview</h3></header><div class="dbody"><div class="dvwprev" aria-label="Welcome page preview">${prevHtml()}</div></div></section>
      <section class="dcard" style="--dw:6"><header class="dhead"><h3>On the page</h3></header><div class="dbody"><div class="chips dvwchips">${tog("key", "Access key field")}${tog("requests", "Request access")}</div></div></section>
      <section class="dcard" style="--dw:6"><header class="dhead"><h3>Offered to those who ask <span class="muted">${n(W.offer.length)} of ${n(offerable.length)}</span></h3></header><div class="dbody">
        <div class="chips dvwchips">${offerable.map(p => `<button type="button" data-dvwo="${esc(p.id)}" aria-pressed="${W.offer.includes(p.id)}">${esc(p.name)}</button>`).join("")}</div></div></section>
      <div class="row"><button type="button" class="primary" id="dvwsave">Save welcome page</button></div></div>`;
    // Typing redraws only the preview and the title tile, so the cursor stays put; a toggle redraws the dashboard.
    const typed = () => { W.title = $("#dvwt").value; W.message = $("#dvwm").value;
      wb.querySelector(".dvwprev").innerHTML = prevHtml(); wb.querySelector(".dvwkt").textContent = W.title || "Piquet"; };
    $("#dvwt").oninput = typed; $("#dvwm").oninput = typed;
    wb.querySelectorAll("[data-dvwt]").forEach(b => b.onclick = () => { W[b.dataset.dvwt] = !W[b.dataset.dvwt]; draw(); });
    wb.querySelectorAll("[data-dvwo]").forEach(b => b.onclick = () => { const id = b.dataset.dvwo; W.offer = W.offer.includes(id) ? W.offer.filter(x => x !== id) : [...W.offer, id]; draw(); });
    $("#dvwsave").onclick = async () => {
      try { await post("/api/devices/welcome", { title: W.title, message: W.message, key: !!W.key, requests: !!W.requests, offer: W.offer });
        d.welcome = { ...W, offer: [...W.offer] }; DVW.w = null; toast("Welcome page saved"); } catch (e) { toast(e.message); }
    };
  };
  draw();
}
$("#dvreq").addEventListener("click", async e => {
  const b = e.target.closest("[data-dvok],[data-dvno],[data-dvblock]"); if (!b) return;
  const id = b.dataset.dvok || b.dataset.dvno || b.dataset.dvblock, sel = $(`[data-dvprof="${CSS.escape(id)}"]`);
  if (b.dataset.dvblock && !await confirmDo("Deny and block?", "<p>This device and its address are refused until you unblock it.</p>", "Deny and block")) return;
  // Approving with more than new devices start with asks first, saying what it adds (postGrant).
  try { const r = await postGrant("/api/access/decide", { id, approve: !!b.dataset.dvok, profile: sel ? sel.value : "", block: !!b.dataset.dvblock }); if (!r) return;
    dvRequests(r); toast(b.dataset.dvok ? "Approved: it comes in by itself within seconds" : "Denied"); loadConns(); } catch (err) { toast(err.message); }
});
// A request waiting: the menu says so, and the host hears it once.
function dvBadge(nreq) {
  const a = document.querySelector('#nav a[data-v="devices"]'); if (!a) return;
  let b = a.querySelector(".dvbadge"); if (!b && nreq) { b = document.createElement("span"); b.className = "count dvbadge"; a.appendChild(b); }
  if (b) { b.textContent = nreq || ""; b.hidden = !nreq; }
  const t = $("#dvtabs .dvbadge2"); if (t) { t.textContent = nreq || ""; t.hidden = !nreq; }
  if (nreq > DV.last) toast(`${nreq} device${nreq === 1 ? " is" : "s are"} asking to come in: Devices`);
  DV.last = nreq;
  if (nreq && view() === "devices") dvRequests();
}

// Kiosk links: each a screen that opens one page or widget view without the key, revocable here.
async function dvKiosks(d) {
  const box = $("#dvkiosk"); if (!box) return;
  try { d = d || await api("/api/kiosks"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  DV.kio = d;
  const shows = sel => d.pages.map(p => `<option value="${esc(p.id)}"${p.id === sel ? " selected" : ""}>${esc(p.name)}</option>`).join("");
  box.innerHTML = `<h2>Kiosk links <span class="muted">${n(d.kiosks.length)}</span></h2>
    ${d.kiosks.length ? `<div class="list">${d.kiosks.map(k => `<div class="li dvk" data-dvk="${esc(k.id)}"><div class="row"><span class="lt"><b>${esc(k.name)}</b> <span class="small muted">shows ${esc(k.shows)} · ${k.last ? `last on ${posted(k.last)}` : "not opened yet"}</span></span><span class="spacer"></span>
        <button type="button" class="small" data-dvkcopy="${esc(k.url)}">Copy link</button>${k.embed ? `<button type="button" class="small" data-dvkha="${esc(k.url)}">Copy Home Assistant card</button>` : ""}<button type="button" class="small danger" data-dvkrev="${esc(k.id)}">Revoke</button></div>
      <div class="row small"><label>Shows <select data-dvkshow>${shows(k.show)}</select></label><label>Theme <select data-dvktheme>${d.themes.map(t => `<option${t === k.theme ? " selected" : ""}>${t}</option>`).join("")}</select></label>
        <label>Map <select data-dvkbase>${(d.bases || []).map(b => `<option value="${b}"${b === (k.base || "plain") ? " selected" : ""}>${{ plain: "Plain", street: "Street", dark: "Dark", night: "Night", topo: "Topo", sat: "Satellite" }[b] || b}</option>`).join("")}</select></label>
        ${k.show === "briefshow" ? `<label>Seconds a slide <input type="number" min="5" max="300" data-dvksecs value="${n(k.secs || 20)}" style="width:80px"></label>` : ""}
        <label class="lc"><input type="checkbox" data-dvkshift${k.shift ? " checked" : ""}> Pixel shift</label><label class="lc"><input type="checkbox" data-dvkembed${k.embed ? " checked" : ""}> May be shown inside another site (Home Assistant)</label></div>
      <div class="small faint dvkurl">${esc(k.url)}</div></div>`).join("")}</div>` : `<p class="small muted">None yet.</p>`}
    <div class="row"><input id="dvkname" maxlength="40" placeholder="Name, such as Kitchen tablet"><select id="dvkshow">${shows("")}</select><button type="button" id="dvknew">New kiosk link</button></div>`;
}
$("#dvkiosk").addEventListener("click", async e => {
  const t = e.target.closest("button"); if (!t) return;
  try {
    if (t.id === "dvknew") { const d = await post("/api/kiosks/save", { name: $("#dvkname").value, show: $("#dvkshow").value }); dvKiosks(d); toast("Kiosk link made: copy it to the screen"); loadConns(); return; }
    if (t.dataset.dvkcopy) { try { await navigator.clipboard.writeText(t.dataset.dvkcopy); toast("Copied"); } catch (_) { toast(t.dataset.dvkcopy); } return; }
    if (t.dataset.dvkha) { const c = scrHaCard(t.dataset.dvkha); try { await navigator.clipboard.writeText(c); toast("Card copied: paste it in Home Assistant's card code editor"); } catch (_) { cardPop("Home Assistant card", `<textarea rows="6" style="width:100%" readonly>${esc(c)}</textarea>`, "scrcopy"); } return; }
    if (t.dataset.dvkrev) { if (!await confirmDo("Revoke this kiosk link?", "<p>The screen using it is signed out at once, and the link stops working.</p>", "Revoke")) return;
      dvKiosks(await post("/api/kiosks/revoke", { id: t.dataset.dvkrev })); toast("Revoked"); loadConns(); }
  } catch (err) { toast(err.message); }
});
$("#dvkiosk").addEventListener("change", async e => {
  const row = e.target.closest("[data-dvk]"); if (!row) return;
  const body = { id: row.dataset.dvk, show: row.querySelector("[data-dvkshow]").value, theme: row.querySelector("[data-dvktheme]").value, base: (row.querySelector("[data-dvkbase]") || {}).value,
    shift: row.querySelector("[data-dvkshift]").checked, embed: row.querySelector("[data-dvkembed]").checked,
    ...(row.querySelector("[data-dvksecs]") ? { secs: +row.querySelector("[data-dvksecs]").value || 20 } : {}) };
  try { dvKiosks(await post("/api/kiosks/save", body)); toast("Saved. The screen changes within seconds."); } catch (err) { toast(err.message); }
});
// Screen sizes: each device's screen, the size the Display lays its slides out to. A kind sets a typical size; − and +
// change its width or height by a twentieth of that, and Typical gives it back. Bigger makes the type smaller on it.
async function dvScreens(d) {
  const box = $("#dvscreens"); if (!box) return;
  try { d = d || await api("/api/screens"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  DV.scr = d;
  const K = Object.fromEntries(d.kinds.map(k => [k.id, k]));
  const box_ = s => { const r = Math.min(64 / s.w, 40 / s.h); return `<span class="dvscr" style="width:${Math.round(s.w * r)}px;height:${Math.round(s.h * r)}px" aria-hidden="true"></span>`; };
  box.innerHTML = `<h2>Screen sizes <span class="muted">${n(d.devices.length)}</span></h2><div class="list">${d.devices.map(x => { const s = x.screen, st = Math.max(10, Math.round(K[s.kind].w / 20 / 10) * 10), sh = Math.max(10, Math.round(K[s.kind].h / 20 / 10) * 10);
    return `<div class="li dvsrow" data-dvs="${esc(x.id)}" data-kind="${esc(s.kind)}" data-w="${s.w}" data-h="${s.h}"><div class="row">${box_(s)}<span class="lt"><b>${esc(x.name)}</b> <span class="small muted">${esc(x.words || "")}</span></span><span class="spacer"></span>
      <select data-dvskind aria-label="Kind of screen">${d.kinds.map(k => `<option value="${k.id}"${k.id === s.kind ? " selected" : ""}>${esc(k.name)}</option>`).join("")}</select>
      <span class="dstep" role="group" aria-label="Width"><button type="button" data-dvsd="w" data-by="${-st}" aria-label="Narrower">−</button><span class="num small">${n(s.w)} wide</span><button type="button" data-dvsd="w" data-by="${st}" aria-label="Wider">+</button></span>
      <span class="dstep" role="group" aria-label="Height"><button type="button" data-dvsd="h" data-by="${-sh}" aria-label="Shorter">−</button><span class="num small">${n(s.h)} high</span><button type="button" data-dvsd="h" data-by="${sh}" aria-label="Taller">+</button></span>
      <button type="button" class="small" data-dvsreset${s.w === s.dw && s.h === s.dh ? " disabled" : ""}>Typical</button></div></div>`; }).join("")}</div>`;
}
$("#dvscreens").addEventListener("click", async e => {
  const b = e.target.closest("button"), row = b && b.closest("[data-dvs]"); if (!row) return;
  const id = row.dataset.dvs, w = +row.dataset.w, h = +row.dataset.h;
  try {
    if (b.hasAttribute("data-dvsreset")) return dvScreens(await post("/api/screens/save", { device: id, reset: true }));
    if (b.dataset.dvsd) dvScreens(await post("/api/screens/save", { device: id, kind: row.dataset.kind, w: b.dataset.dvsd === "w" ? w + +b.dataset.by : w, h: b.dataset.dvsd === "h" ? h + +b.dataset.by : h }));
  } catch (err) { toast(err.message); }
});
$("#dvscreens").addEventListener("change", async e => {
  const row = e.target.closest("[data-dvs]"); if (!row || !e.target.matches("[data-dvskind]")) return;
  try { dvScreens(await post("/api/screens/save", { device: row.dataset.dvs, kind: e.target.value })); } catch (err) { toast(err.message); }
});

// Agents: the owner's own AI tools with a key each (MCP or the API). Made here, the key shown once; what each may do is
// its profile, never the Never list. Stop all agents shuts every key at once. Their PROSE proposals wait below.
const DVA = { f: { name: "", kind: "Claude Code", profile: "", days: 7, reach: ["local", "lan"] }, key: "" };
async function dvAgents() {
  const box = $("#dvagents"); if (!box) return;
  let d; try { d = await api("/api/agents"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const F = DVA.f; if (!F.profile) F.profile = (d.profiles[0] || {}).id || "read";
  const dayL = x => x === 0 ? "Until revoked" : x < 1 ? "8 hours" : `${x} days`, reachL = { local: "This computer", lan: "Home network", remote: "Remote" };
  const prof = id => (d.profiles.find(p => p.id === id) || {}).name || id;
  const live = d.agents.filter(a => !a.revoked && (!a.expires || a.expires * 1000 > Date.now())), wait = d.proposals.filter(p => p.state === "waiting");
  const conn = DVA.key ? `<div class="note"><b>Key for ${esc(DVA.name)}</b> <span class="small muted">shown once</span><pre class="small">${esc(DVA.key)}</pre>
      <p class="small">Claude Code:</p><pre class="small">claude mcp add piquet --env PIQUET_URL=${esc(location.origin)} --env PIQUET_AGENT_KEY=${esc(DVA.key)} -- python3 -m piquet.mcp</pre>
      <div class="row"><button type="button" class="small" data-dvacopy>Copy key</button><button type="button" class="small ghost" data-dvahide>Done</button></div></div>` : "";
  box.innerHTML = dashGrid([
    dashGlance([{ v: n(live.length), l: "agents with a working key" }, { v: n(wait.length), l: "proposals waiting", cls: wait.length ? "bad" : "" },
      { v: d.stopped ? "Stopped" : "On", l: "agents", cls: d.stopped ? "bad" : "good" }], { key: "dvaglance",
      btns: `<button type="button" class="small ${d.stopped ? "primary" : "danger"}" data-dvastop="${d.stopped ? "0" : "1"}">${d.stopped ? "Let agents in again" : "Stop all agents"}</button>` }),
    dashCard({ key: "dvanew", title: "New agent", w: 6, body: `${conn}
      <label>Name<input type="text" id="dvaname" maxlength="60" value="${esc(F.name)}" placeholder="Claude Code on the laptop"></label>
      ${chipRow("dvakind", d.kinds.map(k => [k, esc(k)]), F.kind, "Kind")}
      <label>Profile <select id="dvaprof">${d.profiles.map(p => `<option value="${esc(p.id)}"${p.id === F.profile ? " selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label>
      ${chipRow("dvadays", d.days.map(x => [x, dayL(x)]), F.days, "Expires")}
      <div class="chips dchips" role="group" aria-label="Reach">${d.reach.map(r => `<button type="button" data-dvareach="${r}" aria-pressed="${F.reach.includes(r)}" class="${F.reach.includes(r) ? "on" : ""}">${reachL[r]}</button>`).join("")}</div>
      <div class="row"><button type="button" class="primary" data-dvamake>Make agent</button></div>` }),
    dashCard({ key: "dvalist", title: "Agents", w: 6, body: d.agents.length ? `<div class="list">${d.agents.map(a => { const gone = a.revoked || (a.expires && a.expires * 1000 < Date.now());
      return `<div class="li"><div class="row"><span class="lt"><b>${esc(a.name)}</b> <span class="small muted">${esc(a.kind)} · ${esc(prof(a.profile))} · ${a.reach.map(r => reachL[r]).join(", ")}
        · ${a.revoked ? "revoked" : a.expires ? (gone ? "expired" : `until ${new Date(a.expires * 1000).toLocaleDateString()}`) : "until revoked"}${a.last ? ` · last call ${ago(a.last)}` : ""}</span></span><span class="spacer"></span>
        ${a.revoked ? "" : `<button type="button" class="small" data-dvarot="${esc(a.id)}">New key</button><button type="button" class="small danger" data-dvarev="${esc(a.id)}">Revoke</button>`}</div></div>`; }).join("")}</div>` : `<p class="small muted">None yet.</p>` }),
    dashCard({ key: "dvaprop", title: "Proposals", w: 12, body: d.proposals.length ? `<div class="list">${d.proposals.slice(0, 60).map(p => `<div class="li"><div class="row"><span class="lt"><b>${esc(p.decision)}</b> ·
        <span class="small">${esc(p.rationale.slice(0, 220))}</span><div class="small muted">${esc(p.agent)} · ${ago(p.at)} · issue ${esc(p.build)} · <a href="${esc(p.source)}" target="_blank" rel="noopener noreferrer">source</a> · ${esc(p.state)}</div></span><span class="spacer"></span>
        ${p.state === "waiting" ? `<button type="button" class="small primary" data-dvaopen="${esc(p.build)}" data-fp="${esc(p.fp)}">Open in Findings</button><button type="button" class="small" data-dvaset="${esc(p.id)}" data-st="done">Signed</button><button type="button" class="small ghost" data-dvaset="${esc(p.id)}" data-st="rejected">Reject</button>` : ""}</div></div>`).join("")}</div>` : `<p class="small muted">None yet.</p>` })]);
  const save = async body => { try { const r = await post("/api/agents/save", body); if (r.key) { DVA.key = r.key; DVA.name = r.agent.name; } toast(r.key ? "Agent made. Copy its key now." : "Saved"); dvAgents(); } catch (e) { toast(e.message); } };
  box.onclick = async e => {
    const t = e.target.closest("button"); if (!t) return;
    if (t.dataset.dvakind) { F.kind = t.dataset.dvakind; return dvAgents(); }
    if (t.dataset.dvadays) { F.days = +t.dataset.dvadays; return dvAgents(); }
    if (t.dataset.dvareach) { const r = t.dataset.dvareach; F.reach = F.reach.includes(r) ? F.reach.filter(x => x !== r) : [...F.reach, r]; return dvAgents(); }
    if (t.matches("[data-dvamake]")) { F.name = $("#dvaname").value; F.profile = $("#dvaprof").value; return save({ name: F.name, kind: F.kind, profile: F.profile, days: F.days, reach: F.reach }); }
    if (t.dataset.dvarot) { const a = d.agents.find(x => x.id === t.dataset.dvarot); if (await confirmDo(`New key for ${a.name}?`, "<p>The old key stops at once.</p>", "New key")) save({ ...a, rotate: true }); return; }
    if (t.dataset.dvarev) { const a = d.agents.find(x => x.id === t.dataset.dvarev); if (!await confirmDo(`Revoke ${a.name}?`, "<p>Its key stops at once.</p>", "Revoke")) return; try { await post("/api/agents/revoke", { id: a.id }); dvAgents(); } catch (err) { toast(err.message); } return; }
    if (t.dataset.dvastop) { try { await post("/api/agents/stop", { on: t.dataset.dvastop === "1" }); dvAgents(); } catch (err) { toast(err.message); } return; }
    if (t.dataset.dvaset) { try { await post("/api/agents/proposal", { id: t.dataset.dvaset, state: t.dataset.st }); dvAgents(); } catch (err) { toast(err.message); } return; }
    if (t.dataset.dvaopen) { pfOpen(t.dataset.dvaopen, t.dataset.fp); return; }
    if (t.matches("[data-dvacopy]")) { toast(await copyOut(DVA.key) ? "Copied" : "Couldn't copy here."); return; }
    if (t.matches("[data-dvahide]")) { DVA.key = ""; dvAgents(); }
  };
  const nm = $("#dvaname"); if (nm) nm.oninput = () => { F.name = nm.value; };
}
