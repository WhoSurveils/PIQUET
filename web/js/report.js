/* ================= Make report: a profile's or a trace's parts over a time frame, exported or sent to a dossier ================= */
const MR = { o: null, owner: "", r: null, form: "spread", lead: "", pic: "", ed: false };
// owner p: or t: makes a report; w:, g: or c: (a theater, group or command) a spread or an exposé from a lead story.
async function mrOpen(owner, rid, form, ed) {
  try { MR.o = await api(`/api/report/options?owner=${encodeURIComponent(owner)}`); } catch (e) { toast(e.message); return; }
  MR.owner = owner; MR.r = rid ? MR.o.reports.find(x => x.id === rid) || null : null;
  Object.assign(MR, { form: form || "spread", lead: "", pic: "", ed: !!ed });
  mrDraw(); if (!$("#mrdlg").open) $("#mrdlg").showModal();
}
document.addEventListener("click", e => { const b = e.target.closest("[data-spread]"); if (!b) return; const [o, f] = b.dataset.spread.split("|"); mrOpen(o, null, f); });
const spreadBtns = owner => `<div class="row" style="margin-top:8px">${/^[wgc]:/.test(owner) ? stBtn({ w: "theater", g: "group", c: "command" }[owner[0]], owner.slice(2), "") : ""}<button type="button" class="small" data-spread="${esc(owner)}|spread">Make a spread</button><button type="button" class="small" data-spread="${esc(owner)}|expose">Make an exposé</button><button type="button" class="small" data-write="${esc(owner)}">Write a spread</button>${/^[wc]:/.test(owner) ? `<button type="button" class="small" data-pop="${owner[0] === "w" ? "theater" : "command"}|${esc(owner.slice(2))}">Pop out</button>` : ""}</div>`;
function mrSpreadDraw() {
  const O = MR.o, F = O.forms.find(f => f.key === MR.form) || O.forms[0], day = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  $("#mrh").textContent = `${F.title}: ${O.name}`; $("#mrgo").textContent = F.key === "expose" ? "Make exposé" : "Make spread";
  $("#mrb").innerHTML = `<div class="seg">${O.forms.map(f => `<button type="button" data-mrform="${f.key}"${f.key === F.key ? ' class="on" aria-pressed="true"' : ""}>${esc(f.title)}</button>`).join("")}</div>
    <label class="small lw">Title<input id="mrt" placeholder="${esc(O.name)}: the lead's headline"></label>
    <h3>Lead story</h3>${O.leads.length ? `<div class="mrleads">${O.leads.map(x => `<label class="pkrow"><input type="radio" name="mrlead" data-mrlead="${esc(x.id)}"${MR.lead === x.id ? " checked" : ""}><span class="dot ${esc(x.level || "")}"></span><span class="pkt"><b>${esc(x.headline)}</b><small>${esc([x.source, x.n_sources > 1 ? `${x.n_sources} outlets` : "", posted(x.last_seen)].filter(Boolean).join(" · "))}</small></span></label>`).join("")}</div>` : `<p class="small muted">No stories here now.</p>`}
    <h3>Picture</h3><div id="mrpics" class="mrpics">${MR.lead ? "" : `<p class="small muted">Pick a lead story.</p>`}</div>
    <h3>Parts</h3><div class="checks">${F.parts.map(p => `<label><input type="checkbox" data-mrp="${p.key}" checked${p.key === "lead" ? " disabled" : ""}><span>${esc(p.title)}</span></label>`).join("")}</div>
    ${F.parts.some(p => p.key === "map") ? `<label class="small lw">Map<select id="mrmap">${Object.entries(O.maps || {}).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></label>` : ""}
    ${F.key === "expose" ? `<label class="small lw">Timeline<select id="mrdays">${O.days.map(d => `<option value="${d}"${d === 30 ? " selected" : ""}>Last ${d} days</option>`).join("")}</select></label>` : ""}
    ${O.reports.length ? `<h3>Made before</h3><ul class="prheld">${O.reports.map(x => `<li><button type="button" class="small ghost" data-mro="${esc(x.id)}">${esc(x.title)}</button><br><span class="small muted">${esc(x.kind)} · ${esc(day(x.created))}</span></li>`).join("")}</ul>` : ""}`;
  $$("#mrb [data-mrlead]").forEach(c => c.onchange = () => { MR.lead = c.dataset.mrlead; MR.pic = ""; mrPics(); });
  if (MR.lead) mrPics();
}
// The lead's own picture first, then other outlets' with the same story; one that fails to load is taken off.
async function mrPics() {
  const B = $("#mrpics"); if (!B) return; B.innerHTML = `<p class="small muted">Looking…</p>`; const lead = MR.lead;
  let P; try { P = (await api(`/api/spread/pics?id=${encodeURIComponent(lead)}`)).pics; } catch (e) { B.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  if (lead !== MR.lead) return;
  if (MR.pic === "" && P.length) MR.pic = P[0].u;
  B.innerHTML = P.map(x => `<label class="mrpic"><input type="radio" name="mrpic" data-mrpic="${esc(x.u)}"${MR.pic === x.u ? " checked" : ""}><img alt="" loading="lazy" src="/api/spread/pic?u=${encodeURIComponent(x.u)}"><small>${esc(x.source)}${x.own ? " · the lead's own" : ""}</small></label>`).join("")
    + Object.entries(MR.o.maps || {}).map(([k, l]) => `<label class="mrpic none"><input type="radio" name="mrpic" data-mrpic="map:${k}"${MR.pic === "map:" + k ? " checked" : ""}><span>Map: ${esc(l)}</span></label>`).join("")
    + `<label class="mrpic none"><input type="radio" name="mrpic" data-mrpic="-"${MR.pic === "-" || !P.length ? " checked" : ""}><span>None</span></label>`;
  $$("#mrpics [data-mrpic]").forEach(c => c.onchange = () => { MR.pic = c.dataset.mrpic; });
  $$("#mrpics img").forEach(im => im.onerror = () => { const l = im.closest("label"), was = l.querySelector("input").checked; l.remove();
    if (was) { const n = $("#mrpics [data-mrpic]"); if (n) { n.checked = true; MR.pic = n.dataset.mrpic; } } });
}
function mrDraw() {
  const O = MR.o, R = MR.r, day = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  $("#mrmsg").textContent = ""; $("#mrh").textContent = R ? R.title : `Make report: ${O.name}`;
  $("#mrgo").hidden = !!R; $("#mrgo").textContent = "Make report";
  if (O.scope && !R) return mrSpreadDraw();
  if (R) {
    $("#mrb").innerHTML = `<p class="small muted">${esc(R.kind)} · ${esc(R.frame_text)} · ${esc(day(R.created))}</p><p>${R.parts.map(p => esc(p.title)).join(" · ")}</p>
      <h3>Export</h3><div class="row"><button type="button" class="small" data-mrx="pdf">PDF</button><button type="button" class="small" data-mrx="md">Markdown</button><button type="button" class="small" data-mrx="text">Text file</button>${dpBtn({ kind: "report", ref: R.id, title: R.title })}</div>
      <h3>Send to a dossier</h3>${O.dossiers.length ? `<div class="row"><select id="mrd" aria-label="Dossier"><option value="">Pick a dossier</option>${O.dossiers.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("")}</select></div>
      <div class="row" style="margin-top:8px"><button type="button" class="small" data-mrs="once">Send once</button><button type="button" class="small" data-mrs="hand">Place in its editorial</button><button type="button" class="small primary" data-mrs="auto">Auto layout</button></div>` : `<p class="small muted">No dossiers.</p>`}
      ${MR.ed ? `<h3>This editorial</h3><div class="row"><button type="button" class="small primary" id="mrhere">Special edition here</button></div>` : ""}
      <div class="row" style="margin-top:14px"><button type="button" class="small ghost" id="mrback">${O.scope ? "Make another" : "All reports"}</button><span class="spacer"></span><button type="button" class="small danger" id="mrdel">Delete report</button></div>`;
    return;
  }
  const f = O.frame || { mode: "all" };
  $("#mrb").innerHTML = `<label class="small lw">Title<input id="mrt" placeholder="${esc(O.name)}: report"></label>
    <h3>Parts</h3><div class="checks">${O.parts.filter(p => p.key !== "board" || O.board).map(p => `<label><input type="checkbox" data-mrp="${p.key}" checked><span>${esc(p.title)}</span></label>`).join("")}</div>
    ${O.board && O.frames.length ? `<h3>Cork board</h3><div class="checks"><label><input type="checkbox" data-mrf="" checked><span>Whole board</span></label>${O.frames.map(x => `<label><input type="checkbox" data-mrf="${esc(x.id)}"><span>${esc(x.title)}</span></label>`).join("")}</div>` : ""}
    <h3>Time frame</h3>${frameHtml(f, "mrv")}
    ${MR.owner.startsWith("t:") ? `<div class="checks"><label><input type="checkbox" id="mrsum"><span>Summaries only: counts and the top items instead of every report</span></label></div>` : ""}
    ${O.reports.length ? `<h3>Made before</h3><ul class="prheld">${O.reports.map(x => `<li><button type="button" class="small ghost" data-mro="${esc(x.id)}">${esc(x.title)}</button><br><span class="small muted">${esc(x.frame_text)} · ${esc(day(x.created))} · ${x.parts.length} part${x.parts.length === 1 ? "" : "s"}</span></li>`).join("")}</ul>` : ""}`;
  frameWire("mrv");
  $$("#mrb [data-mrf]").forEach(c => c.onchange = () => { const whole = c.dataset.mrf === ""; if (c.checked) $$("#mrb [data-mrf]").forEach(o => { if ((o.dataset.mrf === "") !== whole) o.checked = false; });
    if (!$$("#mrb [data-mrf]").some(o => o.checked)) $('#mrb [data-mrf=""]').checked = true; });
}
async function mrMake() {
  if (MR.o.scope) {
    if (!MR.lead) { $("#mrmsg").textContent = "Pick a lead story"; return; }
    const parts = $$("#mrb [data-mrp]").filter(c => c.checked).map(c => c.dataset.mrp), days = $("#mrdays") ? +$("#mrdays").value : 0;
    $("#mrgo").disabled = true; $("#mrmsg").textContent = MR.form === "expose" ? "Making the exposé…" : "Making the spread…";
    try { const r = await post("/api/report/make", { owner: MR.owner, form: MR.form, lead: MR.lead, pic: MR.pic === "-" ? "" : MR.pic, parts, days, map: $("#mrmap") ? $("#mrmap").value : "", title: $("#mrt").value.trim() });
      MR.o.reports.unshift(r); MR.r = r; mrDraw(); if (MR.ed) await mrEdRefresh(); }
    catch (e) { $("#mrmsg").textContent = e.message; } finally { $("#mrgo").disabled = false; }
    return;
  }
  const parts = $$("#mrb [data-mrp]").filter(c => c.checked).map(c => c.dataset.mrp);
  if (!parts.length) { $("#mrmsg").textContent = "Pick at least one part"; return; }
  const frames = $$("#mrb [data-mrf]").filter(c => c.checked && c.dataset.mrf).map(c => c.dataset.mrf);
  $("#mrgo").disabled = true; $("#mrmsg").textContent = "Making the report…";
  try { const r = await post("/api/report/make", { owner: MR.owner, parts, frames, frame: frameRead("mrv"), title: $("#mrt").value.trim(), sum: !!($("#mrsum") && $("#mrsum").checked) });
    MR.o.reports.unshift(r); MR.r = r; mrDraw(); }
  catch (e) { $("#mrmsg").textContent = e.message; } finally { $("#mrgo").disabled = false; }
}
// Into a dossier's editorial, on the Editorial page; Done comes back to the profile or trace.
async function mrEditorial(pub) {
  const kind = MR.owner.slice(0, 1), id = MR.owner.slice(2);
  $("#mrdlg").close(); history.pushState(null, "", "#pubs"); await showView("pubs");
  const where = { w: "#theater=", g: "#group=", c: "#command=" }[kind];
  edOpen(pubHost(await api(`/api/pubs/get?id=${pub.id}`), { back: async () => { if (where) { location.hash = where + encodeURIComponent(id); return; } history.pushState(null, "", "#traces"); await showView("traces"); if (kind === "p") openProfile(id); else openTrace(id); } }));
}
// Made from the editorial: it joins the editorial's Sources and its Special edition list at once.
async function mrEdRefresh() { try { ED.studio.reports = (await api("/api/studio")).reports; } catch (_) { return; } if (PK.o && PK.o.extra) { PK.o.extra = edExtras(); pkDraw(); } }
$("#mrgo").onclick = mrMake;
$("#mrb").onclick = async e => { const t = e.target.closest("button"); if (!t) return; const D = t.dataset, R = MR.r;
  if (D.mrform) { MR.form = D.mrform; mrDraw(); return; }
  if (t.id === "mrhere") { edChange(x => { x.special = R.id; }); $("#mrdlg").close(); toast(`Special edition: ${R.title}`); return; }
  if (D.mro) { const x = MR.o.reports.find(q => q.id === D.mro);
    if (x && x.form === "own") { api(`/api/writer/get?id=${encodeURIComponent(x.id)}`).then(d => { $("#mrdlg").close(); wrWriter(d); }).catch(e => toast(e.message)); return; }
    MR.r = x; mrDraw(); return; }
  if (t.id === "mrback") { MR.r = null; mrDraw(); return; }
  if (t.id === "mrdel") { if (!confirm("Delete this report?")) return;
    try { await post("/api/report/delete", { id: R.id }); MR.o.reports = MR.o.reports.filter(x => x.id !== R.id); MR.r = null; mrDraw(); } catch (err) { $("#mrmsg").textContent = err.message; } return; }
  if (D.mrx) { $("#mrmsg").textContent = D.mrx === "pdf" ? "Printing the PDF…" : "";
    try { bdDownload(await fetchBlob(`/api/report/file?id=${R.id}&as=${D.mrx}`), `${bdSlug(R.title)}.${{ pdf: "pdf", md: "md", text: "txt" }[D.mrx]}`); $("#mrmsg").textContent = ""; } catch (err) { $("#mrmsg").textContent = err.message; } return; }
  if (D.mrs) { const did = $("#mrd").value, name = (MR.o.dossiers.find(x => x.id === did) || {}).name; if (!did) { $("#mrmsg").textContent = "Pick a dossier"; return; }
    t.disabled = true;
    try {
      if (D.mrs === "once") { $("#mrmsg").textContent = "Sending…"; const r = await post("/api/report/send", { id: R.id, dossiers: [did] });
        $("#mrmsg").textContent = r.errors.length ? r.errors.join("; ") : `Sent to ${name}`; return; }
      await mrEditorial(D.mrs === "auto" ? (await post("/api/report/special", { id: R.id, dossier: did })).pub : (await post("/api/pubs/fordossier", { id: did })).pub);
    } catch (err) { $("#mrmsg").textContent = err.message; } finally { t.disabled = false; } } };
