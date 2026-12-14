/* ================= Displays =================
   The Display tab's dashboard (#briefshow=dash, Owners): every display with a live preview, the picked one larger
   with its rotation, its screen settings and what it shows now; Send to Display from the pages that have it; and the
   slides of what was sent (PROSE pages, graphics, maps, reports, events, widget views) as the Display draws them. */
const DP = { d: null, sel: null };
const dpCan = () => typeof ACC !== "undefined" && ACC && ACC.owner;
// The button a page puts beside what it can send: an Owner's only.
function dpBtn(item, cls = "small") {
  return dpCan() ? `<button type="button" class="${cls}" data-dpsend="${esc(JSON.stringify(item))}">Send to Display</button>` : "";
}
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest("[data-dpsend]"); if (!b) return;
  e.preventDefault(); let it; try { it = JSON.parse(b.dataset.dpsend); } catch (_) { return; } dpSend(it); });

function dpDialog() {
  let d = $("#dpdlg");
  if (!d) { d = document.createElement("dialog"); d.id = "dpdlg"; d.className = "dpdlg"; d.setAttribute("aria-label", "Send to Display"); document.body.appendChild(d);
    d.addEventListener("click", e => { if (e.target === d || e.target.closest("[data-close]")) d.close(); }); }
  return d;
}
// Send to Display: tick the displays, then Show now (stays until cleared) or Add to rotation.
async function dpSend(item) {
  let D; try { D = await api("/api/displays"); } catch (e) { toast(e.message); return; }
  const dlg = dpDialog();
  const rows = [...D.displays].sort((a, b) => (b.online - a.online) || ((b.last || 0) - (a.last || 0)));
  dlg.innerHTML = `<div class="dlg-h"><h2>Send to Display</h2><span class="spacer"></span><button type="button" class="ghost" data-close aria-label="Close">✕</button></div>
    <div class="dlg-b"><p class="small"><b>${esc(item.title || D.kinds[item.kind] || "")}</b></p>
      <div class="checks">${rows.map((x, i) => `<label><input type="checkbox" value="${esc(x.id)}"${i === 0 ? " checked" : ""}><span>${esc(x.name)}<small>${x.online ? "On now" : x.last ? `Seen ${ago(x.last)}` : "Not seen yet"}${x.program.takeover ? ` · showing ${esc(x.program.takeover.title)}` : ""}</small></span></label>`).join("")}</div>
      <p class="small muted" id="dpmsg"></p></div>
    <div class="dlg-f"><a href="#briefshow=dash" class="small" data-close>Open the Display tab</a><span class="spacer"></span><button type="button" data-dphow="add">Add to rotation</button><button type="button" class="primary" data-dphow="now">Show now</button></div>`;
  dlg.querySelectorAll("[data-dphow]").forEach(b => b.onclick = async () => {
    const devs = [...dlg.querySelectorAll("input:checked")].map(x => x.value);
    if (!devs.length) { $("#dpmsg").textContent = "Pick a display."; return; }
    try { await post("/api/displays/send", { devs, item, how: b.dataset.dphow }); dlg.close(); toast(b.dataset.dphow === "now" ? "On the display now" : "Added to the rotation"); if (location.hash.startsWith("#briefshow=dash")) dpDash(); }
    catch (e) { $("#dpmsg").textContent = e.message; } });
  dlg.showModal();
}

// ---- the dashboard
async function dpDash() {
  const box = $("#v-briefshow");
  document.body.classList.remove("bsfull");
  if (!dpCan()) { location.hash = "#briefshow"; return; }
  try { DP.d = await api("/api/displays"); } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  const D = DP.d;
  if (!DP.sel || !D.displays.some(x => x.id === DP.sel)) DP.sel = (D.displays.find(x => x.online && x.id !== "host") || D.displays[0]).id;
  const prev = (x, w) => { const s = x.screen, k = w / s.w;
    return `<div class="dpprev" style="width:${w}px;height:${Math.round(s.h * k)}px"><iframe title="${esc(x.name)}" src="/#briefshow=dev:${encodeURIComponent(x.id)}" loading="lazy" tabindex="-1"
      style="width:${s.w}px;height:${s.h}px;transform:scale(${k})"></iframe></div>`; };
  box.innerHTML = `<div class="vhead"><div><h1>Display</h1></div><span class="spacer"></span>
      ${D.devices.length ? `<select id="dpadd" aria-label="Make a device a display"><option value="">Make a device a display…</option>${D.devices.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("")}</select>` : ""}
      <a class="button primary" href="#briefshow">Play on this screen</a></div>
    <div class="dpdash"><div class="dplist">${D.displays.map(x => `<button type="button" class="dpcard${x.id === DP.sel ? " sel" : ""}" data-dpsel="${esc(x.id)}">
        ${prev(x, 220)}<b>${esc(x.name)}</b><small><span class="dpdot${x.online ? " on" : ""}"></span>${x.online ? "On now" : x.last ? `Seen ${ago(x.last)}` : "Not seen yet"}${x.locked ? " · locked to the Display" : ""}</small>
        <small>${esc(x.showing)}</small></button>`).join("")}</div>
      <div class="dpmain" id="dpmain"></div></div>`;
  box.querySelectorAll("[data-dpsel]").forEach(b => b.onclick = () => { DP.sel = b.dataset.dpsel; box.querySelectorAll("[data-dpsel]").forEach(x => x.classList.toggle("sel", x === b)); dpMain(); });
  const ad = $("#dpadd"); if (ad) ad.onchange = async () => { if (!ad.value) return;
    if (!await confirmDo("Make it a display?", `<p>The device is locked to the Display: it shows the slides and nothing else, until you unlock it on Devices.</p>`, "Make it a display")) { ad.value = ""; return; }
    try { await post("/api/displays/add", { dev: ad.value }); DP.sel = ad.value; dpDash(); } catch (e) { toast(e.message); } };
  dpMain();
}
function dpMain() {
  const D = DP.d, x = D.displays.find(y => y.id === DP.sel), box = $("#dpmain"); if (!x || !box) return;
  const P = x.program, s = x.screen, W = Math.min(760, box.clientWidth || 760), k = W / s.w;
  const chip = (attr, v, label, on) => `<button type="button" ${attr}="${esc(v)}" class="${on ? "on" : ""}" aria-pressed="${on}">${esc(label)}</button>`;
  const editHash = it => ({ brief: "#overview", prose: "#library", gfx: "#war", graphic: `#graphics=${it.ref}`, map: /^[wc]:/.test(it.ref) ? "#war" : `#maps=${it.ref}`,
    view: `#view=${it.ref}`, stack: "#mod=cyber", report: "#overview", event: `#event=${it.ref}` })[it.kind] || "#overview";
  box.innerHTML = `<div class="dphead"><h2>${esc(x.name)}</h2><span class="small muted">${n(s.w)} × ${n(s.h)}</span><span class="spacer"></span>
      <button type="button" class="small ghost" data-dpstep="-1" aria-label="Previous slide">◀</button><button type="button" class="small ghost" data-dpstep="1" aria-label="Next slide">▶</button></div>
    <div class="dpbig" style="height:${Math.round(s.h * k)}px"><iframe id="dpbig" title="Preview of ${esc(x.name)}" src="/#briefshow=dev:${encodeURIComponent(x.id)}" style="width:${s.w}px;height:${s.h}px;transform:scale(${k})"></iframe></div>
    ${P.takeover ? `<div class="dptake"><span class="badge up">Showing now</span> <b>${esc(P.takeover.title)}</b> <span class="small muted">since ${esc(ago(P.takeover.at))}</span><span class="spacer"></span>
      <a class="small" href="${esc(editHash(P.takeover))}">Edit</a><button type="button" class="small primary" id="dpclear">Clear</button></div>` : ""}
    <section class="dpsec"><h3>Rotation</h3><ol class="dprot">${P.rotation.map((it, i) => `<li>
        <span class="badge">${esc(D.kinds[it.kind] || it.kind)}</span><span class="dprt">${esc(it.title)}${it.kind === "prose" ? ` <small class="muted">${n(it.pages.length)} pages</small>` : ""}</span>
        <label class="small">Seconds <input type="number" min="0" max="600" value="${it.secs || ""}" placeholder="${P.secs}" data-dpsecs="${i}"></label>
        <button type="button" class="small ghost" data-dpmv="${i}:-1" aria-label="Earlier"${i ? "" : " disabled"}>↑</button><button type="button" class="small ghost" data-dpmv="${i}:1" aria-label="Later"${i < P.rotation.length - 1 ? "" : " disabled"}>↓</button>
        <a class="small" href="${esc(editHash(it))}">Edit</a><button type="button" class="small ghost" data-dprm="${i}" aria-label="Remove"${P.rotation.length > 1 ? "" : " disabled"}>×</button></li>`).join("")}</ol>
      <div class="row"><select id="dpaddit" aria-label="Add to the rotation"><option value="">+ Add…</option><option value="brief">The newest brief</option><option value="stack">Stack Watch</option><option value="prose">PROSE: the whole book</option><option value="view">A widget view…</option></select>
        <span class="small muted">Pages with Send to Display add the rest: PROSE pages, graphics, maps, reports.</span></div></section>
    <section class="dpsec"><h3>Screen</h3>
      <div class="dprow"><b class="small">Seconds a slide</b><div class="chips">${[10, 15, 20, 30, 45, 60].map(v => chip("data-dpsec", v, v + " s", P.secs === v)).join("")}</div></div>
      <div class="dprow"><b class="small">Headline crawl</b><div class="chips">${chip("data-dpcrawl", "1", "On", P.crawl.on)}${chip("data-dpcrawl", "0", "Off", !P.crawl.on)}</div>
        ${P.crawl.on ? `<div class="chips">${[[40, "Slow"], [24, "Normal"], [14, "Fast"]].map(([v, l]) => chip("data-dpcs", v, l, P.crawl.secs === v)).join("")}</div>
        <div class="chips">${D.levels.map(l => chip("data-dpcl", l, l[0] + l.slice(1).toLowerCase(), P.crawl.levels.includes(l))).join("")}</div>` : ""}</div>
      <div class="dprow"><b class="small">Brief shows</b><div class="chips">${Object.entries(D.sections).map(([k_, l]) => chip("data-dpsect", k_, l, P.sections[k_])).join("")}</div></div>
      <div class="dprow"><b class="small">Pages and pictures</b><div class="chips">${[["fit", "Fit"], ["fill", "Fill"], ["zoom", "Zoom"]].map(([v, l]) => chip("data-dpfit", v, l, P.fit === v)).join("")}</div></div>
      <div class="dprow"><b class="small">Screen size</b><select id="dpsk" aria-label="Screen kind">${D.screen_kinds.map(q => `<option value="${q.id}"${q.id === s.kind ? " selected" : ""}>${esc(q.name)}</option>`).join("")}</select>
        <label class="small">W <input type="number" id="dpsw" value="${s.w}" min="200" max="7680"></label><label class="small">H <input type="number" id="dpsh" value="${s.h}" min="200" max="7680"></label>
        <button type="button" class="small" id="dpssave">Set</button><button type="button" class="small ghost" id="dpsreset">Typical</button></div>
      ${P.own ? `<div class="dprow"><button type="button" class="small ghost" id="dpreset">Back to the settings every display starts with</button></div>` : ""}</section>`;
  const save = async b => { try { await post("/api/displays/save", { dev: x.id, ...b }); DP.d = await api("/api/displays"); dpMain(); } catch (e) { toast(e.message); } };
  const rot = () => P.rotation.map(it => ({ ...it }));
  box.querySelectorAll("[data-dpstep]").forEach(b => b.onclick = () => { const f = $("#dpbig"); if (f && f.contentWindow) f.contentWindow.postMessage({ bs: "step", by: +b.dataset.dpstep }, location.origin); });
  const cl = $("#dpclear"); if (cl) cl.onclick = async () => { try { await post("/api/displays/clear", { dev: x.id }); DP.d = await api("/api/displays"); dpMain(); } catch (e) { toast(e.message); } };
  box.querySelectorAll("[data-dpsecs]").forEach(i => i.onchange = () => { const r = rot(); r[+i.dataset.dpsecs].secs = +i.value || 0; save({ rotation: r }); });
  box.querySelectorAll("[data-dpmv]").forEach(b => b.onclick = () => { const [i, d] = b.dataset.dpmv.split(":").map(Number), r = rot(); [r[i], r[i + d]] = [r[i + d], r[i]]; save({ rotation: r }); });
  box.querySelectorAll("[data-dprm]").forEach(b => b.onclick = () => { const r = rot(); r.splice(+b.dataset.dprm, 1); save({ rotation: r }); });
  $("#dpaddit").onchange = async e => { const v = e.target.value; e.target.value = ""; if (!v) return;
    let it = null;
    if (v === "brief") it = { kind: "brief", ref: "", title: "The newest brief" };
    else if (v === "stack") it = { kind: "stack", title: "Stack Watch" };
    else if (v === "prose") { try { const L = await api("/api/library"); it = { kind: "prose", title: "PROSE", pages: (L.sheets || []).map(q => q.id) }; } catch (err) { toast(err.message); return; } }
    else if (v === "view") { try { const V = await api("/api/views"); if (!V.views.length) { toast("No widget views yet: make one on Devices"); return; }
      const pick = await confirmDo("Add a widget view", `<label>View <select id="dpvw">${V.views.map(q => `<option value="${esc(q.id)}">${esc(q.name)}</option>`).join("")}</select></label>`, "Add");
      if (!pick) return; const q = V.views.find(z => z.id === $("#dpvw").value); it = { kind: "view", ref: q.id, title: q.name }; } catch (err) { toast(err.message); return; } }
    if (it) save({ rotation: [...rot(), it] }); };
  box.querySelectorAll("[data-dpsec]").forEach(b => b.onclick = () => save({ secs: +b.dataset.dpsec }));
  box.querySelectorAll("[data-dpcrawl]").forEach(b => b.onclick = () => save({ crawl: { on: b.dataset.dpcrawl === "1" } }));
  box.querySelectorAll("[data-dpcs]").forEach(b => b.onclick = () => save({ crawl: { secs: +b.dataset.dpcs } }));
  box.querySelectorAll("[data-dpcl]").forEach(b => b.onclick = () => { const l = b.dataset.dpcl, L = P.crawl.levels.includes(l) ? P.crawl.levels.filter(z => z !== l) : [...P.crawl.levels, l]; save({ crawl: { levels: L } }); });
  box.querySelectorAll("[data-dpsect]").forEach(b => b.onclick = () => save({ sections: { [b.dataset.dpsect]: !P.sections[b.dataset.dpsect] } }));
  box.querySelectorAll("[data-dpfit]").forEach(b => b.onclick = () => save({ fit: b.dataset.dpfit }));
  $("#dpssave").onclick = async () => { try { await post("/api/screens/save", { device: x.id, kind: $("#dpsk").value, w: +$("#dpsw").value, h: +$("#dpsh").value }); dpDash(); } catch (e) { toast(e.message); } };
  $("#dpsreset").onclick = async () => { try { await post("/api/screens/save", { device: x.id, reset: true }); dpDash(); } catch (e) { toast(e.message); } };
  const rs = $("#dpreset"); if (rs) rs.onclick = () => save({ reset: true });
}

// ---- slides of what was sent, for briefshow.js: a slide is drawn when it comes on screen
async function dpFill(slide) {
  if (slide.dataset.filled) return;
  slide.dataset.filled = "1";
  const body = slide.querySelector(".dspbody"), dev = BS.dev && BS.preview ? `&dev=${encodeURIComponent(BS.dev)}` : "";
  let c; try { c = await api(`/api/display/item?i=${encodeURIComponent(slide.dataset.item)}&p=${slide.dataset.page || 0}${dev}`); }
  catch (e) { body.innerHTML = `<p class="dspquiet">${esc(e.message)}</p>`; return; }
  const fit = (BS.prog && BS.prog.fit) || "fit";
  if (c.kind === "svg") { body.innerHTML = `<div class="dpfit ${fit}">${c.svg}</div>`; const sv = body.querySelector("svg"); if (sv) { sv.removeAttribute("width"); sv.removeAttribute("height"); sv.setAttribute("preserveAspectRatio", fit === "fit" ? "xMidYMid meet" : "xMidYMid slice"); } }
  else if (c.kind === "img") body.innerHTML = `<div class="dpfit ${fit}"><img src="${esc(c.src)}" alt=""></div>`;
  else if (c.kind === "html") { const f = document.createElement("iframe"); f.className = "dphtml"; f.setAttribute("sandbox", ""); f.srcdoc = c.html; body.innerHTML = ""; body.appendChild(f); }
  else if (c.kind === "event") body.innerHTML = `<article class="dspst lv-${esc(c.level)} dpev"><div class="dspm"><b class="dsplv">${esc(BS_LV[c.level] || c.level)}</b></div><h3>${esc(c.headline)}</h3>${c.line ? `<p>${esc(c.line)}</p>` : ""}<div class="dspm">${n(c.outlets)} outlets${c.source ? ` · ${esc(c.source)}` : ""}</div></article>`;
  else if (c.kind === "view" && typeof vwDraw === "function") { body.innerHTML = `<div class="dpview"></div>`; vwDraw(body.firstChild, c.view, true); }
  else if (c.kind === "stack") body.innerHTML = swSlideHtml(c.stack);
}
