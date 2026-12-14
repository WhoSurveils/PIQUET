/* ================= encyclopedia (the Encyclopedia tab of a theater, an area command or a group) =================
   The editions kept, newest first, with a picker; each edition's pages, those it has and those left out and why,
   and the figures each page is drawn from, each against the week before. A drawn page shows as drawn, with its
   figure-to-source table under it; Draw pages draws a kept edition again with today's layouts. */
const ENCV = { pick: {}, poll: 0, seen: null };
const encNum = v => typeof v === "number" ? n(v) : esc(String(v ?? ""));
function encChange(f) {
  if (typeof f.value !== "number" || typeof f.prev !== "number") return "";
  const d = f.value - f.prev;
  if (!d) return `<span class="encd muted">same</span>`;
  return `<span class="encd ${d > 0 ? "up" : "down"}">${d > 0 ? "▲" : "▼"} ${n(Math.abs(Math.round(d * 10) / 10))}</span>`;
}
async function encFill(box, tid) {
  const eid = ENCV.pick[tid] || "";
  let d; try { d = await api(`/api/encyclopedia?theater=${encodeURIComponent(tid)}${eid ? "&id=" + encodeURIComponent(eid) : ""}`); }
  catch (e) { box.innerHTML = `<p class="err small">${esc(e.message)}</p>`; return; }
  const ed = d.edition, can = accCan("pull");
  const bar = `<div class="row small encbar">
      ${d.editions.length ? `<button type="button" class="small" data-encbrowse>${esc(ed ? ed.label : "Edition")} ▾</button>` : ""}
      <span class="spacer"></span>
      ${d.building ? `<span class="muted"><span class="tsdot" style="display:inline-block"></span> Building${d.step ? `: ${esc(d.step)}` : ""}</span>`
        : can && !d.has_last ? `<button type="button" class="small" data-encbuild="${esc(tid)}">Build ${esc(d.last_label)}</button>` : ""}
      ${can && d.portrait && d.portrait.can ? `<button type="button" class="small ghost" data-encportrait="${esc(tid)}">${d.portrait.held ? "Portrait again" : "Portrait"}</button>` : ""}
    </div>`;
  if (!ed) { box.innerHTML = bar + `<p class="empty">No edition yet.</p>`; encWatch(box, tid, d); return; }
  const on = ed.pages.filter(p => p.on), off = ed.pages.filter(p => !p.on);
  const undrawn = can && on.some(p => !p.drawn && (d.drawable || []).includes(p.key));
  const figs = p => `<div class="encfigs">${p.figures.map(f => `<div class="encf${typeof f.value === "number" ? "" : " txt"}"><span class="encl">${esc(f.label)}</span><b>${encNum(f.value)}</b>${encChange(f)}${f.src ? `<span class="encs">${esc(f.src)}</span>` : ""}</div>`).join("")}</div>`;
  const srcs = p => (p.sources || []).length ? `<details class="encsrc"><summary>Figures and sources (${p.sources.length})</summary><div class="encsrcw"><table><tbody>${p.sources.map(s =>
      `<tr><td>${esc(s.figure)}</td><td>${esc(s.value)}</td><td>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.source)}</a>` : esc(s.source)}</td></tr>`).join("")}</tbody></table></div></details>` : "";
  const L = d.lead, nL = L ? L.pages.length : 0;
  const lead = L ? L.pages.map((p, i) => `<section class="encpg encdrawn"><h4><span class="encno">${i + 1}</span>${esc(L.name)}: ${esc(p.title)}</h4>
        <div class="encsvg" data-encsvg="${esc(p.key)}" data-encown="${esc(L.owner)}"><p class="small muted">Loading the page…</p></div>${srcs(p)}</section>`).join("") : "";
  const pg = p => p.drawn
    ? `<section class="encpg encdrawn"><h4><span class="encno">${nL + ed.pages.indexOf(p) + 1}</span>${esc(p.title)}<span class="lm">${esc(p.layout_name || "")}</span></h4>
        <div class="encsvg" data-encsvg="${esc(p.key)}"><p class="small muted">Loading the page…</p></div>${srcs(p)}</section>`
    : `<section class="encpg"><h4><span class="encno">${nL + ed.pages.indexOf(p) + 1}</span>${esc(p.title)}</h4>${figs(p)}${p.why_drawn ? `<p class="small muted">Not drawn: ${esc(p.why_drawn)}</p>` : ""}</section>`;
  box.innerHTML = bar + `<p class="small muted">${esc(ed.label)} · built ${posted(ed.at)} · ${n(ed.n_events || 0)} events · ${on.length} of ${ed.pages.length} pages</p>
    ${Object.keys(ed.errors || {}).length ? `<p class="small err">Not read: ${esc(Object.entries(ed.errors).map(([k, v]) => `${k} (${v})`).join("; "))}</p>` : ""}
    <div class="row small encacts">${starBtn("prose", tid.replace(/[^\w-]+/g, "-") + "/" + ed.id.replace(/[^\w-]+/g, "-"), ed.label)}
      ${undrawn ? `<button type="button" class="small" data-encdraw="${esc(ed.id)}">Draw pages</button>` : ""}
      ${on.some(p => p.drawn) ? `<button type="button" class="small" data-encpdf="${esc(ed.id)}">PDF</button><button type="button" class="small" data-encpdf="${esc(ed.id)}" data-zine="1">Zine</button>` : ""}
      ${on.some(p => p.drawn) && (accCan("dossiers") || accCan("editorial")) ? `<button type="button" class="small" data-encsend="${esc(ed.id)}">Send or use…</button>` : ""}
      ${can && ed.kind === "week" ? `<button type="button" class="small ghost" data-encmonth="${esc(new Date(ed.start * 1000).toISOString().slice(0, 7))}">Build ${esc(new Date(ed.start * 1000).toLocaleString(undefined, { month: "long", year: "numeric" }))} monthly</button>` : ""}
    </div>
    <div class="encgrid">${lead}${on.map(pg).join("")}</div>
    ${off.length ? `<h4 class="encoff">Left out</h4><div class="list">${off.map(p => `<div class="li"><span class="lt">${esc(p.title)}</span> <span class="lm">${esc(p.why)}</span></div>`).join("")}</div>` : ""}`;
  encWatch(box, tid, d);
  encLoad(box, tid, ed.id);
}
// Each drawn page loads when it comes into view.
function encLoad(box, tid, eid) {
  if (ENCV.seen) ENCV.seen.disconnect();
  ENCV.seen = new IntersectionObserver(es => es.forEach(async en => {
    if (!en.isIntersecting) return;
    const el = en.target; ENCV.seen.unobserve(el);
    try { el.innerHTML = gfxFit(await api(`/api/encyclopedia/page?theater=${encodeURIComponent(el.dataset.encown || tid)}&id=${encodeURIComponent(eid)}&key=${encodeURIComponent(el.dataset.encsvg)}`)); }
    catch (er) { el.innerHTML = `<p class="small err">${esc(er.message)}</p>`; }
  }), { rootMargin: "400px" });
  box.querySelectorAll("[data-encsvg]").forEach(el => ENCV.seen.observe(el));
}
// While a build runs, look again every few seconds until it ends.
function encWatch(box, tid, d) {
  clearTimeout(ENCV.poll);
  if (d.building) ENCV.poll = setTimeout(() => { if (document.body.contains(box)) encFill(box, tid); }, 4000);
}
// Which edition: the browser, by date, over every edition this theater, command or group keeps.
document.addEventListener("click", async e => {
  const s = e.target.closest && e.target.closest("[data-encbrowse]"); if (!s) return;
  const box = s.closest("[data-encth]"), tid = box.dataset.encth;
  const pick = await browse({ title: "Open an edition", kind: "editions", action: "Open", selected: tid + "|" + (ENCV.pick[tid] || ""),
    items: async () => (await api("/api/browse?kind=editions")).items.filter(x => x.data.owner === tid) });
  if (!pick) return;
  ENCV.pick[tid] = pick[0].data.eid; encFill(box, tid);
});
// One edition as a PDF, opened in a new tab.
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-encpdf]"); if (!b) return;
  const box = b.closest("[data-encth]"), w = window.open("", "_blank"), label = b.textContent; b.disabled = true; b.textContent = "Printing…";
  try { const blob = await fetchBlob(`/api/encyclopedia/pdf?theater=${encodeURIComponent(box.dataset.encth)}&id=${encodeURIComponent(b.dataset.encpdf)}${b.dataset.zine ? "&zine=1" : ""}`);
    const u = URL.createObjectURL(blob); if (w) w.location = u; else location.href = u; }
  catch (err) { if (w) w.close(); toast(err.message); }
  b.disabled = false; b.textContent = label;
});
// Send an edition to a dossier (by hand only), or put it in an editorial.
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-encsend]"); if (!b) return;
  const box = b.closest("[data-encth]"), tid = box.dataset.encth, eid = b.dataset.encsend, ref = `${tid}|${eid}`;
  let T, E; try { [T, E] = await Promise.all([api("/api/graphics/targets"), api(`/api/encyclopedia?theater=${encodeURIComponent(tid)}&id=${encodeURIComponent(eid)}`)]); } catch (err) { toast(err.message); return; }
  const inPubs = T.pubs.filter(p => (p.enc || []).some(r => r === ref || r.startsWith(ref + "|")));
  const drawn = ((E.edition || {}).pages || []).filter(p => p.drawn);
  const dlg = gxDlg("Send or use this edition", `<div class="gxgrp"><b>Pages</b>${drawn.map(p => `<label class="row small"><input type="checkbox" data-enpg="${esc(p.key)}" checked> ${esc(p.title)}</label>`).join("")}</div>
    ${accCan("dossiers") ? `<div class="gxgrp"><b>A dossier</b><select id="ensd">${T.dossiers.map(d => `<option value="${esc(d.id)}">${esc(d.name)}${d.sealed ? " (sealed)" : ""}</option>`).join("") || `<option value="">No dossiers</option>`}</select>
      <div class="row small"><button type="button" class="small primary" data-ens="send"${T.dossiers.length ? "" : " disabled"}>Send these pages</button><span class="muted small">attached where it fits, else on Wormhole with its QR code</span></div></div>` : ""}
    ${accCan("editorial") ? `<div class="gxgrp"><b>An editorial</b><select id="ensp"><option value="">Pick an editorial</option>${T.pubs.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.of ? ` (${esc(p.of)})` : ""}</option>`).join("")}</select>
      <div class="row small"><button type="button" class="small" data-ens="pub">Add these pages</button></div></div>` : ""}
    ${inPubs.length ? `<div class="gxgrp"><b>In these editorials</b>${inPubs.map(p => `<div class="row small"><span>${esc(p.name)}</span><span class="spacer"></span><button type="button" class="small ghost" data-enout="${esc(p.id)}">Take out</button></div>`).join("")}</div>` : ""}
    <p class="small muted" id="ensmsg"></p>`);
  const say = t => { dlg.querySelector("#ensmsg").textContent = t; };
  dlg.querySelectorAll("[data-ens]").forEach(x => x.onclick = async () => {
    const k = x.dataset.ens;
    if (k === "pub" && !dlg.querySelector("#ensp").value) { say("Pick an editorial"); return; }
    const ticked = [...dlg.querySelectorAll("[data-enpg]")].filter(c => c.checked).map(c => c.dataset.enpg);
    if (!ticked.length) { say("Tick at least one page"); return; }
    const pages = ticked.length === drawn.length ? [] : ticked;
    x.disabled = true; say("Working…");
    try {
      if (k === "send") { await post("/api/encyclopedia/send", { theater: tid, id: eid, dossiers: [dlg.querySelector("#ensd").value], pages }); say("Printing and sending: the Log shows when it has gone."); }
      else { const r = await post("/api/encyclopedia/topub", { theater: tid, id: eid, pub: dlg.querySelector("#ensp").value, pages }); say(`Added to ${r.pub.name}`); }
    } catch (er) { say(er.message); }
    x.disabled = false;
  });
  dlg.querySelectorAll("[data-enout]").forEach(x => x.onclick = async () => { try { await post("/api/encyclopedia/topub", { theater: tid, id: eid, pub: x.dataset.enout, on: false }); x.closest(".row").remove(); say("Taken out"); } catch (er) { say(er.message); } });
});
// A month built by hand from its weekly editions.
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-encmonth]"); if (!b) return;
  const box = b.closest("[data-encth]"); b.disabled = true;
  try { const r = await post("/api/encyclopedia/month", { theater: box.dataset.encth, month: b.dataset.encmonth }); toast(r.made ? "Monthly edition built" : "No weekly editions for that month");
    delete ENCV.pick[box.dataset.encth]; encFill(box, box.dataset.encth); }
  catch (err) { toast(err.message); b.disabled = false; }
});
document.addEventListener("click", async e => {
  const dr = e.target.closest && e.target.closest("[data-encdraw]"); if (!dr) return;
  const box = dr.closest("[data-encth]"); dr.disabled = true; dr.textContent = "Drawing…";
  try { const r = await post("/api/encyclopedia/draw", { theater: box.dataset.encth, id: dr.dataset.encdraw }); toast(`${r.drawn} of ${r.pages} pages drawn`); encFill(box, box.dataset.encth); }
  catch (err) { toast(err.message); dr.disabled = false; dr.textContent = "Draw pages"; }
});
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-encbuild]"); if (!b) return;
  const box = b.closest("[data-encth]"); b.disabled = true;
  try { await post("/api/encyclopedia/build", { theater: b.dataset.encbuild }); delete ENCV.pick[box.dataset.encth]; setTimeout(() => encFill(box, box.dataset.encth), 800); }
  catch (err) { toast(err.message); b.disabled = false; }
});

// a profile's portrait from Wikimedia Commons (open licences only), after the data estimate. Build an edition after.
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-encportrait]"); if (!b) return;
  if (!await askData("portrait", {}, null, "Get it")) return;
  b.disabled = true;
  try { const r = await post("/api/encyclopedia/portrait", { theater: b.dataset.encportrait }); toast(`Portrait kept: ${r.portrait.credit}`); b.textContent = "Portrait again"; }
  catch (err) { toast(err.message); }
  b.disabled = false;
});
