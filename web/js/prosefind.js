/* ================= PROSE findings: one window to read, decide and sign what PIQB found =================
   The score first, with what holds it (each cap, the binding one first); then every finding by gravity, its page beside
   it with the element marked, and the editor's decision, signed one finding at a time. Edit opens the PROSE Editor at
   the element and comes back here, to the same finding, when it closes. The server decides who may do what. */
const PF = { bid: "", v: null, f: null, sec: "", cap: "", undecided: false, at: 0, list: [], pages: {}, ret: null, form: "" };
const PF_SECTIONS = [["pages", "By source page"], ["holds", "Holds the score"], ["critical", "Critical"], ["major", "Major"], ["unread", "Not read yet"], ["minor", "Minor"], ["decided", "Decided"]];
const PF_DO = [["verified", "Verified, I read it"], ["fix", "Fix"], ["remove", "Remove"], ["false_positive", "PIQB false positive"],
  ["qualified", "Accept with qualification"], ["needs_source", "Needs source"], ["defer", "Defer"], ["not_reproducible", "Not reproducible"]];
const PF_WHY = ["verified", "false_positive", "qualified", "defer", "not_reproducible"], PF_SRC = ["verified", "qualified"];
// One decision for every figure read on one source page (the server keeps a record per figure, same signature).
const PF_GDO = [["verified", "Verified, I read the page"], ["needs_source", "Needs source"], ["defer", "Defer"], ["false_positive", "PIQB false positive"]];

function pfPop() {
  let p = document.getElementById("pfpop");
  if (!p) {
    p = document.createElement("div"); p.id = "pfpop"; p.className = "tbpop pfpop"; p.setAttribute("role", "dialog"); p.setAttribute("aria-modal", "true");
    p.setAttribute("aria-label", "PROSE findings"); document.body.appendChild(p);
    document.addEventListener("keydown", e => {
      if (!p.open || e.target.closest("input, textarea, [contenteditable]")) return;
      if (e.key === "Escape") { e.preventDefault(); pfClose(); }
      else if (e.key === "ArrowRight" || e.key === "j") { e.preventDefault(); pfGo(PF.at + 1); }
      else if (e.key === "ArrowLeft" || e.key === "k") { e.preventDefault(); pfGo(PF.at - 1); }
    });
  }
  return p;
}
function pfClose() {
  const p = pfPop(); p.open = false; p.hidden = true;
  if (document.getElementById("libissue")) libIssue();
  if (document.getElementById("libissues") && LIB.tab === "issues") pxIssuesTab();
}
// Open (or refresh) the findings of a build; fp: the finding to show.
async function pfOpen(bid, fp) {
  let v, f; try { [v, f] = await Promise.all([api(`/api/prose/build?id=${encodeURIComponent(bid)}`), api(`/api/prose/findings?id=${encodeURIComponent(bid)}`)]); }
  catch (e) { toast(e.message); return; }
  if (PF.bid !== bid) { PF.pages = {}; PF.sec = ""; PF.cap = ""; }
  Object.assign(PF, { bid, v, f, form: "" });
  PX.me = v.me; PX.f = f;
  if (!PF.sec) PF.sec = (f.actions || {}).pages ? "pages" : (f.why || []).length ? "holds" : ((f.sections || [])[0] || {}).key || "decided";
  const p = pfPop(); p.hidden = false; p.open = true;
  pfRender(fp);
}
const pfOpenNow = () => !["APPROVED / SIGNED", "SENT", "REVOKED", "SUPERSEDED"].includes(PF.v.build.status);
const pfCapLabel = k => ((PF.f.why || []).find(w => w.cap === k) || {}).label || "";
function pfFiltered() {
  const all = PF.f.findings;
  if (PF.sec === "pages") return (PF.f.by_source || []).filter(g => !PF.undecided || g.open);
  let out = PF.sec === "holds" ? all.filter(x => x.holds && (!PF.cap || x.holds === PF.cap))
    : PF.sec === "decided" ? all.filter(x => x.disposition) : all.filter(x => x.section === PF.sec);
  if (PF.sec === "holds") {
    const order = (PF.f.why || []).map(w => w.cap);
    out = out.slice().sort((a, b) => order.indexOf(a.holds) - order.indexOf(b.holds));
  }
  if (PF.undecided && PF.sec !== "decided") out = out.filter(x => !x.disposition);
  return out;
}
function pfRender(fp) {
  const p = pfPop(), v = PF.v, f = PF.f, b = v.build, sc = f.score || {}, gate = 9.5;
  PF.list = pfFiltered();
  PF.at = Math.max(0, fp ? PF.list.findIndex(x => x.fp === fp) : Math.min(PF.at, PF.list.length - 1));
  if (PF.at < 0) PF.at = 0;
  const cnt = k => k === "pages" ? (f.by_source || []).length : k === "holds" ? f.findings.filter(x => x.holds).length : k === "decided" ? f.findings.filter(x => x.disposition).length : ((f.sections || []).find(s => s.key === k) || {}).n || 0;
  const left = k => k === "pages" ? (f.by_source || []).filter(g => g.open).length : k === "holds" ? f.findings.filter(x => x.holds && !x.disposition).length : k === "decided" ? 0 : (((f.sections || []).find(s => s.key === k) || {}).n || 0) - (((f.sections || []).find(s => s.key === k) || {}).decided || 0);
  const why = f.why || [];
  p.innerHTML = `<div class="tbh pfh">
      <div class="tbtitle"><b>FINDINGS</b><span class="tbtag">Issue of ${esc(pxWhen(b.at))}${b.rev > 1 ? `, rev. ${b.rev}` : ""} · ${n(b.pages || 0)} pages</span></div>
      ${pxState(b.status)}${v.release ? `<span class="pfrel s-${esc(v.release.state.toLowerCase())}">${esc(v.release.state)}</span>` : ""}
      <div class="pfscore ${sc.score >= gate ? "ok" : "low"}"><b>${sc.score == null ? "–" : Number(sc.score).toFixed(2)}</b><span>PIQB · ${gate.toFixed(2)} to release${f.raw != null && sc.score != null && f.raw > sc.score ? ` · ${Number(f.raw).toFixed(2)} before the cap` : ""}</span></div>
      <span class="small ${v.intact ? "muted" : "err"}">${v.intact ? `${n(sc.pages_reviewed || 0)} of ${n(sc.pages_total || b.pages || 0)} pages assessed` : `Files changed since assessment: ${esc((v.changed || []).join(", ") || "no hashes kept")}`}</span>
      ${(() => { const m = sc.measures; if (!m) return ""; const ea = m.engine_agreement || {}, cc = m.claim_coverage || {};
        return `<span class="pfmeas small">Accuracy <b>${m.accuracy == null ? "–" : Number(m.accuracy).toFixed(2)}</b> · read <b>${m.coverage == null ? "–" : m.coverage + "%"}</b>${ea.rate != null ? ` · engine agrees <b>${ea.rate}%</b>` : ""}${cc.rate != null ? ` · figures in claims <b>${cc.rate}%</b>` : ""}${m.citation_only ? ` · citation only <b>${n(m.citation_only)}</b>` : ""}</span>`; })()}
      ${f.actions ? `<span class="pfact${f.actions.needed < 50 ? " ok" : ""}"><b>${n(f.actions.needed)}</b> editor action${f.actions.needed === 1 ? "" : "s"} needed</span>` : ""}
      <span class="spacer"></span>
      <span class="small">${pxFileLink(b.id, "pdf", "PDF")} · ${pxFileLink(b.id, "report", "PIQB report")} · ${pxFileLink(b.id, "claims", "Claims")}</span>
      <button type="button" class="ghost" data-pfclose aria-label="Close">✕</button></div>
    ${why.length ? `<div class="pfwhy">${why.map((w, i) => `<button type="button" class="pfcap${w.binding ? " binding" : ""}${PF.sec === "holds" && PF.cap === w.cap ? " on" : ""}" data-pfcap="${esc(w.cap)}">
        <span class="pfcapn">${w.binding ? "Sets the score" : i === 0 ? "Holds" : "Then"} · at most ${Number(w.at_most).toFixed(2)}</span>
        <b>${esc(w.label)}</b><span class="small">${w.n ? `${n(w.n)} finding${w.n === 1 ? "" : "s"} · ${n(w.decided)} decided${w.pages.length ? ` · p. ${esc(w.pages.slice(0, 8).join(", "))}${w.pages.length > 8 ? "…" : ""}` : ""}` : "no finding to decide"}</span></button>`).join("")}</div>`
      : `<div class="pfwhy"><div class="pfcap ok"><b>Nothing holds the score</b></div></div>`}
    <div class="row pfacts" id="pxacts"></div>
    ${pxNameRow()}
    ${(f.lost || []).length || f.fixed.length || (v.audit || []).length ? `<details class="pfmore"><summary class="small">${(f.lost || []).length ? `<b class="err">${n(f.lost.length)} no longer assessed</b> · ` : ""}${n(f.fixed.length)} fixed since the last assessment · history</summary>
      ${(f.lost || []).length ? `<p class="small err">Lost from the inventory, not fixed:</p><ul class="small">${f.lost.map(x => `<li>p. ${esc(String(x.page))}: ${esc(x.claim)}</li>`).join("")}</ul>` : ""}
      ${f.fixed.length ? `<ul class="small">${f.fixed.map(x => `<li>Fixed, p. ${esc(String(x.page))}: ${esc(x.claim)}</li>`).join("")}</ul>` : ""}
      <ul class="small">${(v.audit || []).slice().reverse().slice(0, 80).map(e => `<li>${esc(pxWhen(e.at))} · ${esc(e.kind.replace(/_/g, " "))}${e.new ? ` → ${esc(e.new)}` : ""}${e.disp ? ` · ${esc(PF.f.dispositions[e.disp] || e.disp)}` : ""}${e.who && (e.who.name || e.who.device) ? ` · ${esc(e.who.name || e.who.device)}` : ""}</li>`).join("")}</ul></details>` : ""}
    <div class="tbtabs pftabs" role="tablist">${PF_SECTIONS.filter(([k]) => cnt(k) || k === PF.sec).map(([k, t]) => `<button type="button" class="tbt${PF.sec === k ? " on" : ""}" data-pfsec="${k}" role="tab" aria-selected="${PF.sec === k}">${esc(t)} <span class="tbn">${n(k === "decided" ? cnt(k) : left(k))}</span></button>`).join("")}
      <span class="spacer"></span>${PF.sec === "unread" && PF.v.me.can_edit && accCan("pull") ? `<button type="button" class="small" data-pfread>Read these sources</button>` : ""}
      <label class="small row"><input type="checkbox" data-pfund${PF.undecided ? " checked" : ""}> Undecided only</label></div>
    <div class="tbbody pfbody">
      <div class="pflist" role="listbox" aria-label="Findings">${PF.sec === "pages" ? pfGroupList() : PF.list.length ? PF.list.map((x, i) => `<button type="button" class="pfi${i === PF.at ? " on" : ""}${x.disposition ? " done" : ""}${x.blocker ? " blk" : ""}" data-pfi="${i}" role="option" aria-selected="${i === PF.at}">
          <span class="pfil"><span class="pxv pxv-${esc((x.verdict || "").toLowerCase())}">${esc(x.verdict || "")}</span>${x.page != null ? ` <b>p. ${esc(String(x.page))}</b>` : ""}${x.disposition ? ` <span class="pfok">✓ ${esc(PF.f.dispositions[x.disposition.disp] || x.disposition.disp)}</span>` : ""}</span>
          <span class="pfic">${esc(String(x.claim || "").slice(0, 140))}</span></button>`).join("")
        : `<p class="empty">${PF.sec === "decided" ? "Nothing decided yet." : "Nothing left here."}</p>`}</div>
      <div class="pfdet" id="pfdet"></div></div>`;
  p.querySelector("[data-pfclose]").onclick = pfClose;
  p.querySelectorAll("[data-pfcap]").forEach(x => x.onclick = () => { PF.sec = "holds"; PF.cap = PF.cap === x.dataset.pfcap ? "" : x.dataset.pfcap; PF.at = 0; pfRender(); });
  p.querySelectorAll("[data-pfsec]").forEach(x => x.onclick = () => { PF.sec = x.dataset.pfsec; PF.cap = ""; PF.at = 0; pfRender(); });
  const rb = p.querySelector("[data-pfread]");
  if (rb) rb.onclick = async () => {
    if (!(await askData("piqbonline", { id: PF.bid }, null, "Read them"))) return;
    try { await post("/api/prose/online", { id: PF.bid }); pxWatch(p, "/api/prose/reassess"); toast("PIQB is reading the sources"); } catch (e) { toast(e.message); } };
  p.querySelector("[data-pfund]").onchange = e => { PF.undecided = e.target.checked; PF.at = 0; pfRender(); };
  p.querySelectorAll("[data-pfi]").forEach(x => x.onclick = () => pfGo(+x.dataset.pfi));
  pxNameWire(p, () => pfOpen(PF.bid, (PF.list[PF.at] || {}).fp));
  if (typeof pxActions === "function") pxActions(p, v, f);
  pfDetail();
}
function pfGo(i) {
  if (!PF.list.length) return;
  PF.at = Math.max(0, Math.min(PF.list.length - 1, i)); PF.form = "";
  pfPop().querySelectorAll("[data-pfi]").forEach(x => { const on = +x.dataset.pfi === PF.at; x.classList.toggle("on", on); x.setAttribute("aria-selected", on); if (on) x.scrollIntoView({ block: "nearest" }); });
  pfDetail();
}
function pfDetail() {
  const box = document.getElementById("pfdet"); if (!box) return;
  const x = PF.list[PF.at], me = PF.v.me, open = pfOpenNow();
  if (!x) { box.innerHTML = ""; return; }
  if (PF.sec === "pages") { pfGroupDetail(box, x, open && me.can_edit); return; }
  const d = x.disposition, els = x.els && x.els.length ? x.els : x.el ? [x.el] : [];
  const can = open && me.can_edit;
  box.innerHTML = `<div class="pfnav"><button type="button" class="small" data-pfprev${PF.at ? "" : " disabled"} aria-label="Previous finding">‹ Previous</button>
      <span class="small">${n(PF.at + 1)} of ${n(PF.list.length)}</span>
      <button type="button" class="small" data-pfnext${PF.at < PF.list.length - 1 ? "" : " disabled"} aria-label="Next finding">Next ›</button>
      <span class="spacer"></span>${can && x.page != null ? `<button type="button" class="small primary" data-pfedit>Edit this page${x.el_exact || !els.length ? "" : " (best guess)"}</button>` : ""}</div>
    <div class="pfgrid">
      <figure class="pfpage" id="pfpage">${x.page != null ? `<span class="small muted">Loading p. ${esc(String(x.page))}…</span>` : `<span class="small muted">Not on a page${x.printed === "companion" ? ": in the source tables only" : ""}</span>`}</figure>
      <div class="pfwhat">
        <div class="row small"><span class="pxv pxv-${esc((x.verdict || "").toLowerCase())}">${esc(x.verdict || "")}</span><b>${esc(x.risk || "")}</b><span class="muted">${esc(x.domain || "")}</span>
          ${x.blocker ? `<b class="err">Blocker</b>` : ""}${x.trend ? `<span class="muted">${esc(x.trend)}</span>` : ""}</div>
        ${x.holds ? `<p class="pfholds">Holds the score: ${esc(pfCapLabel(x.holds))}</p>` : ""}
        <h3 class="pfclaim">${esc(x.claim || "")}</h3>
        <p class="small"><b>PIQB:</b> ${esc(String(x.evidence || ""))}</p>
        ${x.provenance ? `<p class="small"><b>Source check:</b> ${esc(x.provenance.verdict)}${x.provenance.evidence ? `, ${esc(String(x.provenance.evidence))}` : ""}</p>` : ""}
        ${x.source ? `<p class="small"><b>Printed source:</b> ${esc(x.source)}</p>` : ""}
        ${(x.urls || []).length ? `<p class="small pflinks">${x.urls.map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">Open the source: ${esc(u.replace(/^https?:\/\//, "").slice(0, 70))}</a>`).join("")}</p>` : ""}
        <div class="pfdec">${d ? `<p><b>Decided: ${esc(PF.f.dispositions[d.disp] || d.disp)}</b><br><span class="small">Signed ${esc(d.signed || (d.who || {}).name || (d.who || {}).device || "")}, ${esc(pxWhen(d.at))}${d.rationale ? ` · ${esc(d.rationale)}` : ""}${d.source ? ` · <a href="${esc(d.source)}" target="_blank" rel="noopener noreferrer">source</a>` : ""}</span></p>` : `<p class="small muted">Not decided</p>`}
          ${can ? `<div class="pfdo">${PF_DO.filter(([k]) => k !== "verified" || (x.urls || []).length).map(([k, t]) => `<button type="button" class="small${k === "verified" ? " primary" : ""}${PF.form === k ? " on" : ""}" data-pfdo="${k}">${esc(t)}</button>`).join("")}</div>
            <div id="pfform"></div>` : !me.can_edit ? `<p class="small muted">This device may not decide findings.</p>` : ""}</div>
      </div></div>`;
  const on = (s, fn) => { const e = box.querySelector(s); if (e) e.onclick = fn; };
  on("[data-pfprev]", () => pfGo(PF.at - 1)); on("[data-pfnext]", () => pfGo(PF.at + 1));
  on("[data-pfedit]", () => { PF.ret = { bid: PF.bid, fp: x.fp }; pfPop().open = false; pfPop().hidden = true; pxStudio(PF.bid, x.page, els[0] || 0); });
  box.querySelectorAll("[data-pfdo]").forEach(bt => bt.onclick = () => { PF.form = bt.dataset.pfdo; box.querySelectorAll("[data-pfdo]").forEach(z => z.classList.toggle("on", z === bt)); pfForm(x); });
  if (PF.form) pfForm(x);
  if (x.page != null) pfPage(x, els);
}
// The decision about to be made: what it needs, then the editor's signature (their own name, the button that saves it).
function pfForm(x) {
  const box = document.getElementById("pfform"), me = PF.v.me, k = PF.form; if (!box || !k) return;
  const why = PF_WHY.includes(k), src = PF_SRC.includes(k);
  if (!me.name) { box.innerHTML = `<p class="small err">Choose the name you sign with first.</p>`; return; }
  box.innerHTML = `<div class="pfsign">
      ${k === "verified" ? `<label class="row small"><input type="checkbox" data-pfread> I opened the source and it states this</label>` : ""}
      ${why ? `<label class="small">Rationale<textarea data-pfwhy rows="2">${k === "verified" ? "Read on the source page: it states this." : ""}</textarea></label>` : ""}
      ${src ? `<label class="small">Source link<input data-pfsrc value="${esc((x.urls || [])[0] || "")}"></label>` : ""}
      <button type="button" class="primary" data-pfsign${k === "verified" ? " disabled" : ""}>Sign as ${esc(me.name)}</button><span class="small err" data-pferr></span></div>`;
  const rd = box.querySelector("[data-pfread]"), sb = box.querySelector("[data-pfsign]");
  if (rd) rd.onchange = () => { sb.disabled = !rd.checked; };
  sb.onclick = async () => {
    sb.disabled = true;
    try {
      await post("/api/prose/dispose", { id: PF.bid, fp: x.fp, disp: k, sign: me.name,
        rationale: (box.querySelector("[data-pfwhy]") || {}).value || "", source: (box.querySelector("[data-pfsrc]") || {}).value || "" });
      const next = PF.list.slice(PF.at + 1).find(y => !y.disposition) || PF.list.find(y => !y.disposition && y.fp !== x.fp);
      toast(`Signed: ${PF.f.dispositions[k] || k}`);
      await pfOpen(PF.bid, PF.undecided && next ? next.fp : (next || x).fp);
    } catch (e) { const er = box.querySelector("[data-pferr]"); if (er) er.textContent = e.message; sb.disabled = false; }
  };
}
// The page the finding is on, with its elements marked.
async function pfPage(x, els) {
  const fig = document.getElementById("pfpage"); if (!fig) return;
  const key = String(x.page);
  if (!PF.pages[key]) {
    try { const r = await fetch(`/api/prose/page?id=${encodeURIComponent(PF.bid)}&no=${encodeURIComponent(key)}&draft=1`, { credentials: "same-origin" });
      if (!r.ok) throw new Error("This page could not be shown."); PF.pages[key] = await r.text(); }
    catch (e) { fig.innerHTML = `<span class="small err">${esc(e.message)}</span>`; return; }
  }
  if (PF.list[PF.at] !== x) return;                                       // moved on while it loaded
  const svg = pxSafeSvg(PF.pages[key]);
  if (!svg) { fig.innerHTML = `<span class="small err">This page could not be shown.</span>`; return; }
  fig.innerHTML = ""; fig.appendChild(svg);
  fig.insertAdjacentHTML("beforeend", `<figcaption class="small">p. ${esc(key)}${els.length ? ` · ${els.length > 1 ? `${els.length} elements marked` : "element marked"}${x.el_exact ? "" : " (best guess)"}` : ""}</figcaption>`);
  let first = null;
  for (const e of els) {
    const t = svg.querySelector(`[data-pq="${CSS.escape(String(e))}"]`); if (!t || !t.getBBox) continue;
    let bb; try { bb = t.getBBox(); } catch (_) { continue; }
    const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    Object.entries({ x: bb.x - 6, y: bb.y - 6, width: bb.width + 12, height: bb.height + 12, rx: 4, class: "pfmark" }).forEach(([a, v]) => r.setAttribute(a, v));
    svg.appendChild(r); first = first || r;
  }
}
// By source page: each page PIQB read for a blocker, its figures listed with what PIQB found, decided in one signed action.
function pfGroupList() {
  if (!PF.list.length) return `<p class="empty">No source page left to decide.</p>`;
  return PF.list.map((g, i) => `<button type="button" class="pfi${i === PF.at ? " on" : ""}${g.open ? " blk" : " done"}" data-pfi="${i}" role="option" aria-selected="${i === PF.at}">
      <span class="pfil"><b>${esc(g.host)}</b> <span class="muted">${n(g.n)} figure${g.n === 1 ? "" : "s"}${g.open ? `, ${n(g.open)} undecided` : " ✓"}</span></span>
      <span class="pfic">${esc(g.source || g.url.replace(/^https?:\/\//, "").slice(0, 90))}${g.pages.length ? ` · p. ${esc(g.pages.slice(0, 6).join(", "))}${g.pages.length > 6 ? "…" : ""}` : ""}</span></button>`).join("");
}
function pfGroupDetail(box, g, can) {
  const me = PF.v.me, byFp = Object.fromEntries(PF.f.findings.map(x => [x.fp, x]));
  const items = g.fps.map(fp => byFp[fp]).filter(Boolean), open = items.filter(x => !x.disposition);
  box.innerHTML = `<div class="pfnav"><button type="button" class="small" data-pfprev${PF.at ? "" : " disabled"}>‹ Previous</button><span class="small">${n(PF.at + 1)} of ${n(PF.list.length)} pages</span>
      <button type="button" class="small" data-pfnext${PF.at < PF.list.length - 1 ? "" : " disabled"}>Next ›</button></div>
    <div class="pfgroup">
      <p class="small"><b>${esc(g.source || g.host)}</b> · <a href="${esc(g.url)}" target="_blank" rel="noopener noreferrer">Open the source: ${esc(g.url.replace(/^https?:\/\//, "").slice(0, 80))}</a></p>
      <ol class="pfglist">${items.map(x => `<li class="${x.disposition ? "done" : ""}"><span class="pxv pxv-${esc((x.verdict || "").toLowerCase())}">${esc(x.verdict || "")}</span>
          ${x.page != null ? `<b>p. ${esc(String(x.page))}</b>` : ""} <span class="pfgc">${esc(x.claim || "")}</span>
          ${x.disposition ? `<span class="pfok">✓ ${esc(PF.f.dispositions[x.disposition.disp] || x.disposition.disp)}</span>` : `<button type="button" class="small ghost" data-pfalone="${esc(x.fp)}">Decide alone</button>`}
          <span class="small muted pfge">${esc(String(x.evidence || "").slice(0, 320))}</span></li>`).join("")}</ol>
      ${can && open.length ? `<div class="pfdo">${PF_GDO.map(([k, t]) => `<button type="button" class="small${k === "verified" ? " primary" : ""}${PF.form === k ? " on" : ""}" data-pfgdo="${k}">${esc(t)}</button>`).join("")}</div><div id="pfform"></div>`
        : open.length ? "" : `<p class="small ok">Every figure from this page is decided.</p>`}</div>`;
  const on = (sel, fn) => { const e = box.querySelector(sel); if (e) e.onclick = fn; };
  on("[data-pfprev]", () => pfGo(PF.at - 1)); on("[data-pfnext]", () => pfGo(PF.at + 1));
  box.querySelectorAll("[data-pfalone]").forEach(bt => bt.onclick = () => { const x = byFp[bt.dataset.pfalone]; PF.sec = x.section; PF.cap = ""; PF.undecided = false; pfRender(x.fp); });
  box.querySelectorAll("[data-pfgdo]").forEach(bt => bt.onclick = () => { PF.form = bt.dataset.pfgdo; box.querySelectorAll("[data-pfgdo]").forEach(z => z.classList.toggle("on", z === bt)); pfGroupForm(g, open); });
  if (PF.form && PF_GDO.some(([k]) => k === PF.form)) pfGroupForm(g, open);
}
function pfGroupForm(g, open) {
  const box = document.getElementById("pfform"), me = PF.v.me, k = PF.form; if (!box || !k) return;
  if (!me.name) { box.innerHTML = `<p class="small err">Choose the name you sign with first.</p>`; return; }
  const why = PF_WHY.includes(k), src = PF_SRC.includes(k);
  box.innerHTML = `<div class="pfsign">
      ${k === "verified" ? `<label class="row small"><input type="checkbox" data-pfread> I opened the page and it states each of the ${n(open.length)} figures listed</label>` : ""}
      ${why ? `<label class="small">Rationale<textarea data-pfwhy rows="2">${k === "verified" ? "Read on the source page: each figure listed stands there as quoted." : ""}</textarea></label>` : ""}
      ${src ? `<input type="hidden" data-pfsrc value="${esc(g.url)}">` : ""}
      <button type="button" class="primary" data-pfsign${k === "verified" ? " disabled" : ""}>Sign ${n(open.length)} as ${esc(me.name)}</button><span class="small err" data-pferr></span></div>`;
  const rd = box.querySelector("[data-pfread]"), sb = box.querySelector("[data-pfsign]");
  if (rd) rd.onchange = () => { sb.disabled = !rd.checked; };
  sb.onclick = async () => {
    sb.disabled = true;
    try {
      await post("/api/prose/dispose", { id: PF.bid, fps: open.map(x => x.fp), disp: k, sign: me.name, source: g.url,
        rationale: (box.querySelector("[data-pfwhy]") || {}).value || "" });
      toast(`Signed ${n(open.length)}: ${PF.f.dispositions[k] || k}`);
      PF.form = "";
      const at = PF.at;
      await pfOpen(PF.bid);
      PF.at = Math.min(at + (PF.undecided ? 0 : 1), PF.list.length - 1); pfRender();
    } catch (e) { const er = box.querySelector("[data-pferr]"); if (er) er.textContent = e.message; sb.disabled = false; }
  };
}
