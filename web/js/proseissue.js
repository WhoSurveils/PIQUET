/* ================= PROSE issues: review, edit, reassess, sign =================
   Every kept build of the book, its PIQB findings with the editor's dispositions, its page editor, reassessment and the
   signed release. The server decides who may do what; these controls only follow it. */
const PX = { bid: "", me: null, f: null };
function pxDlg(title, body) {
  let dlg = document.getElementById("pxdlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "pxdlg"; dlg.className = "libdlg pxdlg"; document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); });
    dlg.addEventListener("close", () => { if (document.getElementById("libissue")) libIssue(); if (document.getElementById("libissues") && LIB.tab === "issues") pxIssuesTab(); }); }
  dlg.innerHTML = `<div class="dlg-h"><h2>${esc(title)}</h2><span class="spacer"></span><button class="ghost" data-close aria-label="Close">✕</button></div><div class="dlg-b">${body}</div>`;
  if (!dlg.open) dlg.showModal();
  return dlg;
}
// An issue's files: the PDFs open as before; the PIQB report, the claims and the machine-readable issue open in a
// window of the app's own, with Back and Export, so a phone running Piquet as an app is never left on a bare file.
const PX_FILE_VIEW = { report: "PIQB report", claims: "Claims (CSV)", issue: "Machine-readable issue" };
const pxFileUrl = (bid, k, dl) => `/api/prose/file?id=${encodeURIComponent(bid)}&f=${k}${dl ? "&dl=1" : ""}`;
const pxFileLink = (bid, k, t) => `<a href="${pxFileUrl(bid, k)}" target="_blank" rel="noopener"${PX_FILE_VIEW[k] ? ` data-pxfile="${k}" data-pxfbid="${esc(bid)}"` : ""}>${t}</a>`;
async function pxFile(bid, k) {
  let d = document.getElementById("pxfiledlg");
  if (!d) { d = document.createElement("dialog"); d.id = "pxfiledlg"; d.className = "fulldlg pxfiledlg"; d.setAttribute("aria-label", "File"); document.body.appendChild(d);
    d.addEventListener("click", e => { if (e.target.closest("[data-pxfback]")) d.close(); }); }
  d.innerHTML = `<div class="dlg-h"><button type="button" class="ghost dlgback" data-pxfback aria-label="Back">← Back</button><h2>${esc(PX_FILE_VIEW[k] || k)}</h2><span class="spacer"></span>
      <button type="button" data-pxfexp>Export</button></div><div class="dlg-b pxfileb"><p class="muted">Opening…</p></div>`;
  if (!d.open) d.showModal();
  let text = "", name = `piquet-prose-${bid}.${k === "report" ? "md" : k === "claims" ? "csv" : "json"}`, type = "text/plain";
  try {
    const r = await fetch(pxFileUrl(bid, k), { credentials: "same-origin", headers: { "X-Piquet": "1" } });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Not found");
    type = (r.headers.get("Content-Type") || type).split(";")[0];
    const m = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || ""); if (m) name = m[1];
    text = await r.text();
    if (k === "issue") { try { text = JSON.stringify(JSON.parse(text), null, 2); } catch (_) {} }
  } catch (e) { d.querySelector(".pxfileb").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  d.querySelector(".pxfileb").innerHTML = `<pre class="pxfilepre">${esc(text)}</pre>`;
  d.querySelector("[data-pxfexp]").onclick = async () => {
    const file = new File([text], name, { type });
    try { if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], title: name }); return; } }
    catch (e) { if (e && e.name === "AbortError") return; }
    const a = document.createElement("a"); a.href = pxFileUrl(bid, k, true); a.download = name; document.body.appendChild(a); a.click(); a.remove();
  };
}
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("a[data-pxfile]"); if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
  e.preventDefault(); pxFile(a.dataset.pxfbid, a.dataset.pxfile);
});
const pxWhen = t => t ? new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
const pxScore = b => b.score == null ? "unscored" : `${b.online ? "Online" : "Local"} PIQB ${Number(b.score).toFixed(2)} · ${esc(b.decision || "")}`;
// Local PIQB (held copies only) and Online PIQB (sources read) side by side. An online run is a revision of the build it
// read, so the local score is that parent's; a build not yet read online shows Online as waiting.
function pxPair(b, q) {
  const gate = ((q || {}).benchmark || {}).release_minimum || 9.5;
  const par = b.online ? (PX.builds || []).find(x => x.id === b.parent) : null;
  const tile = (label, score, dec, wait) => score == null
    ? `<div class="pxbig ${wait ? "wait" : "low"}"><b>${wait ? "…" : "–"}</b><span>${label}</span><span>${wait ? "waiting" : "not scored"}</span></div>`
    : `<div class="pxbig ${score >= gate ? "ok" : "low"}"><b>${Number(score).toFixed(2)}</b><span>${label}</span><span>${esc(dec || "")}</span></div>`;
  const loc = b.online ? (par ? [par.score, par.decision] : [null, ""]) : [(q || {}).score ?? b.score, (q || {}).decision || b.decision];
  const onl = b.online ? [(q || {}).score ?? b.score, (q || {}).decision || b.decision] : [null, ""];
  return `<div class="pxpair">${tile("Local PIQB", loc[0], loc[1], false)}${tile("Online PIQB", onl[0], onl[1], !b.online)}<span class="small muted">${gate.toFixed(2)} needed</span></div>`;
}
const pxState = s => `<span class="pxst pxst-${esc((s || "").toLowerCase().replace(/[^a-z]+/g, "-"))}">${esc(s || "")}</span>`;

function pxIssuesTable(builds, limit) {
  const bs = limit ? builds.slice(0, limit) : builds;
  const rows = bs.map(b => `<tr><td>${esc(pxWhen(b.at))}</td><td>${b.rev > 1 ? `rev. ${b.rev}` : ""}</td><td>${pxState(b.status)}</td>
      <td>${pxScore(b)}</td>${limit ? "" : `<td>${b.editor ? esc(b.editor.name) : ""}${(b.candidate || {}).override || b.override ? ` <span class="pxovr">over PIQB hold</span>` : ""}</td>`}<td>${starBtn("issue", "builds/" + b.id, "PROSE issue " + pxWhen(b.at), true)}<button type="button" class="small" data-pxopen="${esc(b.id)}">Open</button></td></tr>`).join("");
  return rows ? `<div class="tbl"><table class="pxtbl"><thead><tr><th>Built</th><th></th><th>State</th><th>Assessment</th>${limit ? "" : "<th>Signed by</th>"}<th></th></tr></thead><tbody>${rows}</tbody></table></div>`
    : `<p class="empty">No issue built yet.</p>`;
}
// Open goes straight into the PROSE Editor; its Findings button leads to the review.
const pxOpenWire = el => el.querySelectorAll("[data-pxopen]").forEach(b => b.onclick = () => { const d = document.getElementById("pxdlg"); if (d && d.open) d.close(); pxStudio(b.dataset.pxopen, 1, 0); });
async function pxIssues() {
  if (document.getElementById("libtabs")) { libTab("issues"); return; }
  let d; try { d = await api("/api/prose/builds"); } catch (e) { toast(e.message); return; }
  PX.me = d.me;
  const dlg = pxDlg("PROSE issues", `${pxNameRow()}${pxIssuesTable(d.builds)}`);
  pxNameWire(dlg, pxIssues);
  pxOpenWire(dlg);
}
// The Issues tab of the PROSE page: every build kept, newest first, each opening its findings, editor and sign-off.
async function pxIssuesTab() {
  const box = $("#libissues"); if (!box) return;
  let d; try { d = await api("/api/prose/builds"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  PX.me = d.me;
  box.innerHTML = `${pxNameRow()}<div class="row"><button type="button" class="primary" data-pxbrowse>Open an issue…</button></div>${pxIssuesTable(d.builds)}`;
  box.querySelector("[data-pxbrowse]").onclick = pxOpenPick;
  pxNameWire(box, pxIssuesTab);
  pxOpenWire(box);
}
function pxNameRow() {
  const me = PX.me || {};
  if (!me.can_edit && !me.can_sign) return "";
  return `<div class="row small pxname"><label for="pxname">Your name on signed issues</label>
    <input id="pxname" maxlength="40" value="${esc(me.name || "")}" placeholder="Your name"><button type="button" class="small" id="pxnamesave">Save</button></div>`;
}
function pxNameWire(dlg, again) {
  const b = dlg.querySelector("#pxnamesave"); if (!b) return;
  b.onclick = async () => { try { const r = await post("/api/prose/editor", { name: dlg.querySelector("#pxname").value }); toast(`Signed issues will read: Editor Sign-off: ${r.name}`); again(); } catch (e) { toast(e.message); } };
}

// An issue's findings open in the findings window (prosefind.js).
function pxReview(bid, fp) { const d = document.getElementById("pxdlg"); if (d && d.open) d.close(); return pfOpen(bid, fp); }

// ---------------- the issue editor: pick an element on the page, change what it prints or how it is drawn
function pxSafeSvg(text) {
  const doc = new DOMParser().parseFromString(text, "image/svg+xml");
  const root = doc.documentElement;
  if (!root || root.nodeName.toLowerCase() !== "svg") return null;
  root.querySelectorAll("script, foreignObject, iframe, object, embed").forEach(x => x.remove());
  root.querySelectorAll("*").forEach(x => [...x.attributes].forEach(a => {
    const nm = a.name.toLowerCase(), v = (a.value || "").trim().toLowerCase();
    if (nm.startsWith("on") || ((nm === "href" || nm === "xlink:href") && !(v.startsWith("#") || v.startsWith("data:image/")))) x.removeAttribute(a.name);
  }));
  root.removeAttribute("width"); root.removeAttribute("height"); root.setAttribute("class", "pxsvg");
  return document.importNode(root, true);
}
// The page editor is the full-window PROSE Editor (prosestudio.js).
function pxEdit(bid, no, el) { const d = document.getElementById("pxdlg"); if (d && d.open) d.close(); return pxStudio(bid, no, el); }

// ---------------- / what can be done with this build now
function pxActions(dlg, v, f) {
  const b = v.build, me = v.me, box = dlg.querySelector("#pxacts"); if (!box) return;
  const live = !["REVOKED", "SUPERSEDED"].includes(b.status), signed = ["APPROVED / SIGNED", "SENT"].includes(b.status);
  const btns = [];
  if (me.can_edit && live && v.pages_kept) btns.push(`<button type="button" class="small" data-pxedit-open>${signed ? "Edit (makes a new unsigned revision)" : "Edit pages"}</button>`);
  if (me.can_edit && live && v.edits) btns.push(`<button type="button" class="small primary" id="pxreassess">Reassess with PIQB (${n(v.edits)} edit${v.edits === 1 ? "" : "s"})</button>`);
  if (typeof pxSignButtons === "function") btns.push(...pxSignButtons(v, f));
  box.innerHTML = btns.join("") + `<span class="small muted" id="pxrun"></span>`;
  const eo = box.querySelector("[data-pxedit-open]"); if (eo) eo.onclick = () => pxEdit(b.id, 1, 0);
  const ra = box.querySelector("#pxreassess");
  if (ra) ra.onclick = async () => { try { await post("/api/prose/reassess", { id: b.id }); pxWatch(dlg, "/api/prose/reassess"); } catch (e) { toast(e.message); } };
  if (v.reassess && v.reassess.run) pxWatch(dlg, "/api/prose/reassess");
  if (typeof pxSignWire === "function") pxSignWire(dlg, v, f);
}
async function pxWatch(dlg, url) {
  const el = dlg.querySelector("#pxrun");
  let r; try { r = await api(url); } catch (_) { return; }
  if (r.run) { if (el) el.innerHTML = `<span class="tsdot" style="display:inline-block"></span> ${esc(r.step || "Working")}`; setTimeout(() => dlg.open && pxWatch(dlg, url), 3000); return; }
  if (r.error) { if (el) el.innerHTML = `<span class="err">${esc(r.error)}</span>`; return; }
  if (r.result && r.result.id) { toast(`New revision: ${r.result.status}, PIQB ${r.result.score}`); pxReview(r.result.id); }
}
function pxSignButtons(v) {
  const b = v.build, me = v.me, out = [];
  if (!me.can_sign) return out;
  if (b.status === "READY FOR SIGN-OFF" && !v.edits) out.push(`<button type="button" class="small primary" id="pxcandidate">Prepare for sign-off</button>`);
  if (b.status === "SIGNED CANDIDATE" && b.candidate && b.candidate.device === me.device) out.push(`<button type="button" class="small primary" id="pxsign">Sign off and lock</button>`);
  if (b.status === "SIGNED CANDIDATE" && b.candidate && b.candidate.device !== me.device) out.push(`<span class="small muted">Prepared by ${esc(b.candidate.name || "")}: only they can sign it.</span>`);
  if (["APPROVED / SIGNED", "SENT"].includes(b.status)) out.push(`<button type="button" class="small ghost" id="pxrevoke">Revoke</button>`);
  return out;
}
function pxSignWire(dlg, v) {
  const b = v.build, me = v.me;
  const c = dlg.querySelector("#pxcandidate");
  if (c) c.onclick = async () => {
    if (!me.name) { toast("Save your name on signed issues first"); return; }
    if (!await confirmDo("Prepare for sign-off?", `<p>The issue is printed again with <b>Editor Sign-off: ${esc(me.name)}</b> and today's date on its title page, and PIQB assesses that exact copy.</p>`, "Prepare")) return;
    try { await post("/api/prose/candidate", { id: b.id }); pxWatch(dlg, "/api/prose/reassess"); } catch (e) { toast(e.message); } };
  const s = dlg.querySelector("#pxsign");
  if (s) s.onclick = async () => {
    if (!await confirmDo("Sign off and lock?", `<p><b>Editor Sign-off: ${esc(me.name)}</b> · ${pxScore(b)}</p><p>These files are locked as released. A later edit makes a new revision that needs its own sign-off.</p>`, "Sign off")) return;
    try { await post("/api/library/signoff", { id: b.id }); toast("Signed"); pxReview(b.id); } catch (e) { toast(e.message); } };
  const r = dlg.querySelector("#pxrevoke");
  if (r) r.onclick = () => {
    const box = dlg.querySelector("#pxacts");
    box.insertAdjacentHTML("beforeend", `<span class="row small"><input id="pxwhy" placeholder="Why it is revoked" size="40"><button type="button" class="small" id="pxrevgo">Revoke</button></span>`);
    r.disabled = true;
    dlg.querySelector("#pxrevgo").onclick = async () => { try { await post("/api/prose/revoke", { id: b.id, reason: dlg.querySelector("#pxwhy").value }); pxReview(b.id); } catch (e) { toast(e.message); } };
  };
}

// ---------------- The issue on the PROSE page itself: PIQB's assessment against its benchmark, test, edit,
// reassess, sign (over PIQB's hold too, with a reason), or send as a DRAFT with DRAFT across every page.
const PXP = { bid: "" };
const PX_DOMAINS = { fact: "Facts", number: "Numbers", source: "Sources", map: "Maps", time: "Dates and times", editorial: "Editorial", production: "Production" };
const PX_CAPS = { incomplete: "Not every page or claim assessed", critical_error: "A critical claim false or misleading", material_error: "A major claim false or misleading", material_unverified: "A material claim unsupported or only qualified" };
const pxLive = s => !["SUPERSEDED", "REVOKED"].includes(s);
function pxBench(q) {
  if (!q || q.score == null) return `<p class="small muted">PIQB has not scored this issue.</p>`;
  const bm = q.benchmark || {}, gate = bm.release_minimum || 9.5, dmin = bm.domain_minimum || 8.5, w = bm.weights || {};
  const bar = (v, min) => `<span class="pxbar"><i style="width:${Math.max(0, Math.min(100, (v - 1) / 9 * 100))}%" class="${v >= min ? "ok" : "low"}"></i><b style="left:${(min - 1) / 9 * 100}%"></b></span>`;
  return `<div class="pxbench">
      <table class="pxdom"><tbody>${Object.keys(w).map(k => { const v = q.domains[k] ?? 1;
        return `<tr><td>${esc(PX_DOMAINS[k] || k)} <span class="muted small">${w[k]}%</span></td><td>${bar(v, dmin)}</td><td class="num">${Number(v).toFixed(2)}</td></tr>`; }).join("")}</tbody></table>
    </div>
    ${Object.keys(q.caps || {}).length ? `<p class="small"><b>Held by:</b> ${Object.entries(q.caps).map(([k, v]) => `${esc(PX_CAPS[k] || k)} (at most ${v})`).join(" · ")}</p>` : ""}
    <p class="small muted">${esc(q.decision || "")} · ${n(q.items || 0)} claims · ${Object.entries(q.counts || {}).map(([k, v]) => `${n(v)} ${esc(k.toLowerCase())}`).join(", ")}${q.material_open ? ` · <span class="err">${n(q.material_open)} material open</span>` : ""}</p>
    <details class="small"><summary>${esc(bm.name || "PIQB")} ${esc(bm.version || "")}: the benchmark</summary>
      <p>Release at ${gate} or more, every area at ${dmin} or more, nothing material open. Weights: ${Object.entries(w).map(([k, v]) => `${esc(PX_DOMAINS[k] || k)} ${v}%`).join(", ")}.</p>
      <ul>${(bm.rules || []).map(r => `<li>${esc(r)}</li>`).join("")}</ul></details>`;
}
async function libIssue() {
  const box = $("#libissue"); if (!box) return;
  let d; try { d = await api("/api/prose/builds"); }
  catch (e) { for (const el of [box, $("#libpiqb"), $("#librecent")]) if (el) el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  PX.me = d.me;
  const cur = d.builds.find(b => pxLive(b.status));
  // Local PIQB scores with the copies already held (nothing downloaded); Online PIQB reads the sources it holds no copy
  // of, its data shown on the button and asked before it runs.
  const test = (accCan("pull") ? `<button type="button" class="primary" data-pxtest>Local PIQB</button>` +
    (d.builds.length ? `<button type="button" class="primary" data-pxonline>Online PIQB <span class="pxest" data-pxest></span></button>` : "") : "") +
    `<button type="button" data-pxlive>Watch PIQB</button>`;
  PX.builds = d.builds;
  const rec = $("#librecent"); if (rec) { rec.innerHTML = pxIssuesTable(d.builds, 5); pxOpenWire(rec); }
  const bench = $("#libpiqb");
  if (!cur) { box.innerHTML = `<div class="pxpanel"><p class="small muted">No issue tested yet.</p><div class="row pxpbtns">${test}<span class="small muted" id="pxprun"></span></div></div>`;
    if (bench) bench.innerHTML = `<p class="small muted">PIQB scores an issue once it is tested.</p>`; pxPanelWire(box, null); pxOnlineEst(box, d.builds[0] && d.builds[0].id); return; }
  let v, f; try { [v, f] = await Promise.all([api(`/api/prose/build?id=${encodeURIComponent(cur.id)}`), api(`/api/prose/findings?id=${encodeURIComponent(cur.id)}`)]); }
  catch (e) { for (const el of [box, bench]) if (el) el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  PXP.bid = cur.id; PX.f = f;
  const b = v.build, me = v.me, signed = ["APPROVED / SIGNED", "SENT"].includes(b.status), held = ["EDITOR REVIEW", "IN EDIT"].includes(b.status);
  const file = (k, t) => pxFileLink(b.id, k, t);
  const ovr = (b.candidate || {}).override || b.override;
  const btns = [test,
    `<button type="button" data-pxfind>Findings (${n(f.findings.length)}${f.blockers ? `, ${n(f.blockers)} blocking` : ""})</button>`,
    me.can_edit && v.pages_kept ? `<button type="button" data-pxeditor>${signed ? "Edit (new unsigned revision)" : "Open the editor"}</button>` : "",
    me.can_edit && v.edits ? `<button type="button" class="primary" data-pxre>Reassess with PIQB (${n(v.edits)} edit${v.edits === 1 ? "" : "s"})</button>` : "",
    me.can_sign && b.status === "READY FOR SIGN-OFF" && !v.edits ? `<button type="button" class="primary" data-pxcand>Sign off…</button>` : "",
    me.can_sign && held && !v.edits ? `<button type="button" data-pxover>Sign over PIQB hold…</button>` : "",
    me.can_sign && b.status === "SIGNED CANDIDATE" && b.candidate && b.candidate.device === me.device ? `<button type="button" class="primary" data-pxlock>Sign off and lock</button>` : "",
    me.can_edit && !signed && accCan("dossiers") ? `<button type="button" data-pxdraft>Send as DRAFT…</button>` : "",
    ].filter(Boolean);
  if (bench) bench.innerHTML = pxBench(v.piqb);
  box.innerHTML = `<div class="pxpanel">
    <div class="pxtop">${pxPair(Object.assign({}, cur, b), v.piqb)}<div class="pxtopr"><div class="row">${pxState(b.status)}<span class="small muted">built ${esc(pxWhen(b.at))}${b.rev > 1 ? `, rev. ${b.rev}` : ""} · ${n(b.pages || 0)} pages</span>
      ${b.editor ? `<span class="small">Editor Sign-off: <b>${esc(b.editor.name)}</b>${ovr ? ` <span class="pxovr">over PIQB hold</span>` : ""}</span>` : ""}
      ${!v.intact ? `<span class="small err">Files changed since assessment</span>` : ""}</div>
      ${f.actions ? `<p class="small"><span class="pfact${f.actions.needed < 50 ? " ok" : ""}" style="display:inline"><b style="font-size:16px">${n(f.actions.needed)}</b></span> editor action${f.actions.needed === 1 ? "" : "s"} needed · ${n(f.actions.pages)} source page${f.actions.pages === 1 ? "" : "s"} to read, ${n(f.actions.singles)} on${f.actions.singles === 1 ? "e" : "es"} on their own${f.carried ? ` · ${n(f.carried)} confirmation${f.carried === 1 ? "" : "s"} carried from earlier issues` : ""}</p>` : ""}
      <p class="small muted">${n(f.findings.length)} finding${f.findings.length === 1 ? "" : "s"}${f.blockers ? `, <span class="err">${n(f.blockers)} blocking</span>` : ""} · ${n((v.piqb || {}).pages_reviewed || 0)} of ${n((v.piqb || {}).pages_total || b.pages || 0)} pages assessed${v.edits ? ` · ${n(v.edits)} edit${v.edits === 1 ? "" : "s"} not yet reassessed` : ""}</p></div></div>
    ${!me.name && (me.can_edit || me.can_sign) ? pxNameRow() : ""}
    ${bench ? "" : pxBench(v.piqb)}
    ${ovr ? `<p class="small pxovr">Signed over PIQB's hold (PIQB ${esc(String(ovr.score))}): ${esc(ovr.reason)}</p>` : ""}
    <div class="row small">${file("pdf", signed ? "PDF" : "PDF (draft)")} · ${file("report", "PIQB report")} · ${file("sources", "Source tables")} · ${file("claims", "Claims (CSV)")} · ${file("issue", "Machine-readable issue")}</div>
    <div class="row pxpbtns">${btns.join("")}<span class="small muted" id="pxprun"></span></div></div>`;
  pxPanelWire(box, v);
  pxOnlineEst(box, cur.id);
  pxNameWire(box, libIssue);
  if (v.reassess && v.reassess.run) pxPanelWatch("/api/prose/reassess");
}
// Watch PIQB: every check the moment it is decided and the benchmark's running score, for a local or an online run.
// Read from /api/prose/live every second and a half while the window is open; the last run stays to read afterwards.
const PXL = { seq: 0, t: 0, key: "" };
const PXL_V = { VERIFIED: "ok", QUALIFIED: "warn", UNSUPPORTED: "warn", UNTESTED: "muted", FALSE: "err", MISLEADING: "err" };
function pxScoreLog() {
  const d = pxDlg("Watch PIQB", `<div class="pxlive"><div class="pxlhead" data-pxlhead><p class="muted">Opening…</p></div>
      <div class="pxlfilt row small"><label><input type="checkbox" data-pxlonly> Only problems (false, unsupported, not read)</label><span class="spacer"></span><span class="muted" data-pxlcount></span></div>
      <ol class="pxllog" data-pxllog></ol></div>`);
  d.classList.add("pxlivedlg");
  PXL.seq = 0; PXL.key = ""; clearTimeout(PXL.t);
  const only = d.querySelector("[data-pxlonly]");
  only.onchange = () => d.querySelector("[data-pxllog]").classList.toggle("only", only.checked);
  d.addEventListener("close", () => { clearTimeout(PXL.t); d.classList.remove("pxlivedlg"); }, { once: true });
  pxScoreLogTick(d);
}
async function pxScoreLogTick(d) {
  if (!d.open || !d.querySelector("[data-pxllog]")) return;
  let r; try { r = await api(`/api/prose/live?after=${PXL.seq}`); } catch (e) { PXL.t = setTimeout(() => pxScoreLogTick(d), 4000); return; }
  const key = `${r.bid}|${r.at}`;
  const log = d.querySelector("[data-pxllog]");
  if (key !== PXL.key) { PXL.key = key; log.innerHTML = ""; if (r.events.length && r.events[0].n > PXL.seq + 1 && PXL.seq) PXL.seq = 0; }
  const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  const t = x => new Date(x * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  log.insertAdjacentHTML("beforeend", r.events.map(e => e.kind === "row"
    ? `<li class="pxl-${PXL_V[e.verdict] || "muted"}"><span class="muted">${t(e.at)}</span><b class="pxlv">${esc(e.verdict)}</b><span class="muted">${esc(e.id)}${e.page != null && e.page !== "" ? ` · p${esc(String(e.page))}` : ""} · ${esc(PX_DOMAINS[e.domain] || e.domain)}${e.risk ? ` · ${esc(e.risk)}` : ""}</span>
         <span class="pxlc">${esc(e.claim)}</span>${e.evidence ? `<span class="pxle muted">${esc(e.evidence)}</span>` : ""}${e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener" class="small">source</a>` : ""}</li>`
    : `<li class="pxl-note"><span class="muted">${t(e.at)}</span><b class="pxlv">${e.kind === "read" ? "READING" : "STEP"}</b><span class="pxlc">${esc(e.text)}</span>${e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener" class="small">${esc(e.url.replace(/^https?:\/\//, "").slice(0, 60))}</a>` : ""}</li>`).join(""));
  if (r.events.length) PXL.seq = r.events[r.events.length - 1].n;
  if (atEnd) log.scrollTop = log.scrollHeight;
  d.querySelector("[data-pxlcount]").textContent = r.seq ? `${n(log.querySelectorAll("li:not(.pxl-note)").length)} checks shown` : "";
  d.querySelector("[data-pxlhead]").innerHTML = pxScoreLogHead(r);
  if (r.run) PXL.t = setTimeout(() => pxScoreLogTick(d), 1500);
  else if (!r.bid) PXL.t = setTimeout(() => pxScoreLogTick(d), 3000);
}
function pxScoreLogHead(r) {
  if (!r.bid) return `<p class="muted">No PIQB run since Piquet started. Press Local PIQB or Online PIQB; this window follows it.</p>`;
  const s = r.final || r.score || {}, gate = r.gate || 9.5, dmin = r.domain_min || 8.5, w = r.weights || {};
  const big = s.score == null ? "–" : Number(r.final ? s.score : s.raw_score).toFixed(2);
  const state = r.run ? `<span class="tsdot" style="display:inline-block"></span> ${r.kind === "online" ? "Online" : "Local"} PIQB running` : r.error ? `<span class="err">Stopped: ${esc(r.error)}</span>` : `${r.kind === "online" ? "Online" : "Local"} PIQB finished`;
  const caps = Object.entries(s.caps || {}).filter(([k]) => r.final || k !== "incomplete");
  const bar = (v, min) => `<span class="pxbar"><i style="width:${Math.max(0, Math.min(100, (v - 1) / 9 * 100))}%" class="${v >= min ? "ok" : "low"}"></i><b style="left:${(min - 1) / 9 * 100}%"></b></span>`;
  const secs = Math.round(((r.end || Date.now() / 1000) - r.at));
  return `<div class="pxtop"><div class="pxbig ${s.score != null && (r.final ? s.score : s.raw_score) >= gate ? "ok" : "low"}"><b>${big}</b><span>${r.final ? "PIQB score" : "running score"}</span><span>${gate.toFixed(2)} needed</span></div>
    <div class="pxtopr"><div class="row small"><b>${state}</b><span class="muted">issue ${esc(r.bid)} · ${secs} s</span></div>
      <p class="small">${Object.entries(s.status_counts || {}).map(([k, v]) => `<span class="pxl-${PXL_V[k] || "muted"}"><b>${n(v)}</b> ${esc(k.toLowerCase())}</span>`).join(" · ") || "No checks yet"}${s.material_open ? ` · <span class="err">${n(s.material_open)} material open</span>` : ""}</p>
      ${caps.length ? `<p class="small"><b>Held by:</b> ${caps.map(([k, v]) => `${esc(PX_CAPS[k] || k)} (at most ${v})`).join(" · ")}</p>` : ""}
      ${r.final ? `<p class="small muted">${esc(s.decision || "")}${s.pages_total ? ` · ${n(s.pages_reviewed || 0)} of ${n(s.pages_total)} pages assessed` : ""}</p>` : `<p class="small muted">The running score is the benchmark's raw score of the checks so far; its caps for unread pages apply when the run ends.</p>`}</div></div>
    <table class="pxdom"><tbody>${Object.keys(w).map(k => { const v = (s.domain_scores || {})[k] ?? 1;
      return `<tr><td>${esc(PX_DOMAINS[k] || k)} <span class="muted small">${w[k]}%</span></td><td>${bar(v, dmin)}</td><td class="num">${Number(v).toFixed(2)}</td></tr>`; }).join("")}</tbody></table>`;
}
async function pxPanelWatch(url) {
  const el = $("#pxprun"); if (!el) return;
  let r; try { r = await api(url); } catch (_) { return; }
  if (r.run) { el.innerHTML = `<span class="tsdot" style="display:inline-block"></span> ${esc((url === "/api/library/send" ? (r.last || {}).step : r.step) || "Working")}`; setTimeout(() => pxPanelWatch(url), 3000); return; }
  const err = url === "/api/library/send" ? (r.last || {}).state === "failed" && r.last.error : r.error;
  if (err) { el.innerHTML = `<span class="err">${esc(err)}</span>`; return; }
  libIssue();
}
// Run PIQB: which issue it scores. The book as it stands is printed as a new issue first; a kept issue is scored as it
// was printed, or printed again with its edits when it has some.
async function pxPiqbPick(online) {
  const kept = async () => (await api("/api/browse?kind=prose")).items.filter(x => x.tags.Status !== "REVOKED");
  const pick = await browse(online
    ? { title: "Online PIQB on", action: "Online PIQB", group: "Status", items: kept }
    : { title: "Local PIQB on", action: "Local PIQB", group: "Status",
      items: async () => [{ id: "new", title: "The book as it stands now", sub: "Printed as a new issue", ts: Date.now() / 1000, tags: { Status: "New issue" } }, ...(await kept())] });
  return pick ? pick[0].id : "";
}
// The Online PIQB button's data for the issue shown: what reading its unread sources will use.
async function pxOnlineEst(box, bid) {
  const el = box.querySelector("[data-pxest]"); if (!el || !bid) return;
  try { const e = await api(`/api/estimate?${new URLSearchParams({ what: "piqbonline", id: bid })}`);
    el.textContent = e.mb ? `· about ${mbTxt(e.mb)}` : "· nothing new to read"; } catch (_) { el.textContent = ""; }
}
// Open an issue: the browser over every kept issue, then the PROSE Editor.
async function pxOpenPick() {
  const pick = await browse({ title: "Open a PROSE issue", kind: "prose", action: "Open", group: "Status" });
  if (pick) pxStudio(pick[0].id, 1, 0);
}
function pxPanelWire(box, v) {
  const on = (sel, fn) => { const x = box.querySelector(sel); if (x) x.onclick = fn; };
  const b = v && v.build, me = v ? v.me : PX.me || {};
  on("[data-pxtest]", async () => {
    const which = await pxPiqbPick(); if (!which) return;
    if (which === "new") {
      const pick = b && (b.tokens || []).length ? b.tokens : ["all"], layout = (b && b.layout) || "screen";
      if (!(await askData("libsend", { pick: pick.join(","), mode: "pdf" }, null, "Run PIQB"))) return;
      try { await post("/api/library/send", { pick, mode: "pdf", layout }); libPoll(); pxPanelWatch("/api/library/send"); } catch (e) { toast(e.message); }
      return;
    }
    try { await post("/api/prose/piqb", { id: which }); pxPanelWatch("/api/prose/reassess"); pxScoreLog(); } catch (e) { toast(e.message); } });
  on("[data-pxonline]", async () => {
    const which = await pxPiqbPick(true); if (!which) return;
    if (!(await askData("piqbonline", { id: which }, null, "Read the sources"))) return;
    try { await post("/api/prose/online", { id: which }); pxPanelWatch("/api/prose/reassess"); pxScoreLog(); toast("PIQB is reading the sources"); } catch (e) { toast(e.message); } });
  on("[data-pxlive]", () => pxScoreLog());
  if (!b) return;
  on("[data-pxfind]", () => pxReview(b.id));
  on("[data-pxeditor]", () => pxEdit(b.id, 1, 0));
  on("[data-pxre]", async () => { try { await post("/api/prose/reassess", { id: b.id }); pxPanelWatch("/api/prose/reassess"); } catch (e) { toast(e.message); } });
  const name = () => { if (me.name) return true; toast("Save your name on signed issues first"); const i = box.querySelector("#pxname"); if (i) i.focus(); return false; };
  on("[data-pxcand]", async () => {
    if (!name() || !await confirmDo("Sign off this issue?", `<p>The issue is printed again with <b>Editor Sign-off: ${esc(me.name)}</b> on its title page and PIQB checks that exact copy. Then press Sign off and lock.</p>`, "Prepare")) return;
    try { await post("/api/prose/candidate", { id: b.id }); pxPanelWatch("/api/prose/reassess"); } catch (e) { toast(e.message); } });
  on("[data-pxover]", async () => {
    if (!name()) return;
    if (!await confirmDo("Sign over PIQB's hold?", `<p>PIQB scores this issue <b>${esc(String(b.score))}</b> of 9.50 and holds it. Signing over the hold prints <b>Editor Sign-off: ${esc(me.name)}</b> and <b>Signed over PIQB hold</b>, with the score and your reason, on its title page and in its machine-readable copy.</p>
        <label class="pxf">Why it is fit to release<textarea id="pxovwhy" rows="3" maxlength="200" placeholder="Checked by hand: the held claims are…"></textarea></label>`, "Prepare")) return;
    const why = ($("#pxovwhy") || {}).value || "";
    try { await post("/api/prose/candidate", { id: b.id, override: why }); pxPanelWatch("/api/prose/reassess"); } catch (e) { toast(e.message); } });
  on("[data-pxlock]", async () => {
    const o = (b.candidate || {}).override;
    if (!await confirmDo("Sign off and lock?", `<p><b>Editor Sign-off: ${esc(me.name)}</b> · PIQB ${esc(String(b.score))}${o ? `, <b>over PIQB's hold</b>: ${esc(o.reason)}` : ""}</p><p>These files are locked as released. A later edit makes a new revision that needs its own sign-off.</p>`, "Sign off")) return;
    try { await post("/api/library/signoff", { id: b.id }); toast("Signed"); libIssue(); } catch (e) { toast(e.message); } });
  on("[data-pxdraft]", () => pxDraftDlg(b));
}
async function pxDraftDlg(b) {
  let T = { dossiers: [] }; try { T = await api("/api/graphics/targets"); } catch (_) {}
  const dlg = pxDlg("Send as DRAFT", `<p class="small">This issue goes as it is now${b.status === "IN EDIT" ? ", with its edits" : ""}, with <b>DRAFT</b> across every page and <b>DRAFT — NOT EDITOR APPROVED</b> on its title page. It is not signed and is not recorded as a release.</p>
    <div class="row small"><button type="button" class="small" data-pxdgo="wormhole">Put on Wormhole</button><span class="muted small">a link and QR code, for 24 hours</span></div>
    <div class="row small"><select id="pxdd">${T.dossiers.map(x => `<option value="${esc(x.id)}">${esc(x.name)}${x.sealed ? " (sealed)" : ""}</option>`).join("") || `<option value="">No dossiers</option>`}</select>
      <button type="button" class="small primary" data-pxdgo="dossier"${T.dossiers.length ? "" : " disabled"}>Send to this dossier</button></div><p class="small muted" id="pxdmsg"></p>`);
  dlg.querySelectorAll("[data-pxdgo]").forEach(x => x.onclick = async () => {
    const mode = x.dataset.pxdgo;
    if (!(await askData("libsend", { pick: (b.tokens || ["all"]).join(","), mode }, null, mode === "wormhole" ? "Build and upload" : "Build and send"))) return;
    try { await post("/api/library/send", { pick: b.tokens || ["all"], mode, layout: b.layout || "screen", draft: true, bid: b.id, dossiers: mode === "dossier" ? [dlg.querySelector("#pxdd").value] : [] });
      dlg.querySelector("#pxdmsg").textContent = "Building the draft: the progress shows at the top of the PROSE page."; libPoll(); }
    catch (e) { dlg.querySelector("#pxdmsg").textContent = e.message; } });
}
