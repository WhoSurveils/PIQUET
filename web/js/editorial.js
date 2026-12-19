// Editorial mode: a blank page with the tools on the left and what its sources hold on the right. The pages
// in the middle are the real ones, in a frame. Whatever the editor does is held here, stands on the page as
// a marked spot, and is drawn only by Update editorial. A host says where the layout comes from and goes: a
// dossier's form, or a publication.
const ED = { cut: [], cutDone: new Set(), host: null, meta: null, s: null, sel: null, story: null, page: 0, at: 0, end: 0, want: null, total: 1, view: "focus", tab: null, sub: {}, pop: "", lists: {}, art: null, undo: [], redo: [], vers: [], dirty: false, seq: 0, settle: null, pend: false, studio: null, cat: {}, srcAt: "", elAt: {}, inst: {}, as: "article", size: { w: 6, h: 8 }, tool: "", drop: "swap", live: false, last: null, spot: null, mspot: null, drawn: {}, custom: false };
const edFrame = () => $("#edframe"), edMsg = t => { $("#edmsg").textContent = t; };
const edSend = o => edFrame().contentWindow && edFrame().contentWindow.postMessage({ ed: 1, ...o }, "*");
const edPlan = () => ED.s.plan, edBlock = () => (edPlan().blocks || []).find(b => b.id === ED.sel);
// A page's drawing lies over the page and takes no room, so it is never counted among the blocks on it.
const edOn = p => edPlan().blocks.filter(b => b.p === p && b.k !== "ink");
const edId = p => p + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
function edKeep() { ED.undo.push(JSON.stringify(ED.s)); if (ED.undo.length > 40) ED.undo.shift(); ED.redo = []; $("#edundo").disabled = false; $("#edredo").disabled = true; }
function edStep(from, to) { const last = from.pop(); if (!last) return; to.push(JSON.stringify(ED.s)); ED.s = JSON.parse(last); edPut(); $("#edundo").disabled = !ED.undo.length; $("#edredo").disabled = !ED.redo.length; ED.sel = null; ED.story = null; edSend({ sel: null }); edStage(); edDraw(); }
function edPut() { ED.host.put(ED.s); }
async function edLoad() {
  const my = ++ED.seq; edMsg("Updating…"); ED.want = ED.at; ED.drawing = true;
  try { const t = await (await ED.host.fetch("edit")).text(); if (my === ED.seq) { edFrame().srcdoc = t; edMsg(""); } }
  catch (e) { if (my === ED.seq) { ED.drawing = false; edMsg(e.message); } }
}
// Where every block stands now, for the frame to show. Nothing here redraws what a block holds.
function edLabel(b) { const L = ED.studio.layouts, v = b.v || {};
  if (b.k === "info") return (L.info_kinds || {})[v.what] || "Cover piece";
  if (b.k === "rel") return b.title || "Related";
  if (b.k === "card") return v.h || (v.snap || {}).h || L.card_types[v.ct] || "Card";
  if (b.k === "prof") { const P = edProf(v.owner), p = P && P.parts.find(q => q.key === v.part); return [P ? P.name : "Profile", p ? p.title : "", v.snap ? "Frozen " + edDay(v.at) : ""].filter(Boolean).join(" · "); }
  if (b.k === "rep") { const R = edReport(v.rid), p = R && R.parts.find(q => q.key === v.part); return [R ? R.title : "Report", p ? p.title : ""].filter(Boolean).join(" · "); }
  if (b.k === "board") { const B = edBoard(v.owner), f = B && (B.frames || []).find(q => q.id === v.frame);
    return [B ? B.name : "Cork board", v.part === "items" ? "Item list" : "", f ? f.title : v.frame ? "Frame" : "", v.snap ? "Frozen " + edDay(v.at) : ""].filter(Boolean).join(" · "); }
  if (b.k === "dep") { const f = ["force", "country", "group", "region", "theater"].map(k => v[k]).filter(Boolean); return `Deployments${f.length ? " · " + f.slice(0, 2).join(", ") : ""}`; }
  if (b.k === "bal") { const X = ED.studio.bal || {}; return `${(X.scopes || {})[v.src] || "Military balance"} · ${(X.shows || {})[v.show || "all"] || ""}`; }
  if (b.k === "com") { const C = ((ED.studio.com || {}).commands || []).find(x => x.id === v.id); return `${C ? C.short : "Command"} · ${((ED.studio.com || {}).shows || {})[v.show || "all"] || ""}`; }
  if (b.k === "cal") { const C = ED.studio.cal || {}; return `Coming up · ${(C.pages || {})[v.page] || ""}${v.tag ? " · " + ((C.tags || {})[v.tag] || v.tag) : ""}`; }
  if (b.k === "vote") { const X = ED.studio.elex || {}, o = (X.offices || {})[v.o || "S"] || "Election", st = v.st || []; return `${o} ${v.show === "results" ? "results" : "map"}${st.length ? " · " + st.slice(0, 4).join(", ") + (st.length > 4 ? "…" : "") : ""}`; }
  if (b.k === "part" || b.k === "map" || b.k === "track") return `${(L.sections[b.s] || {}).label || b.s}${b.k === "map" ? " map" : b.k === "track" ? " trackers" : ""}`;
  return b.label || ({ text: "Text", head: "Bottom line", map: "Map", slot: "Open spot", pic: "Picture", toc: "Contents", nums: "The numbers", seal: "Sealed message", sign: "Sign-off", aff: "Affiliates", who: "People", mast: "Masthead", heat: "Heat map", art: "Article" })[b.k] || "Block"; }
// Where every block stands, and for one with something new, what to show until it is drawn for real: a story
// card or text as it will read, anything else marked as waiting.
const edGeo = () => ({ pages: edPlan().pages, ink: edPlan().blocks.filter(b => b.k === "ink").map(b => ({ id: b.id, p: b.p, s: (b.v || {}).s || [] })), blocks: edPlan().blocks.filter(b => b.k !== "ink").map(b => { const was = ED.drawn[b.id], same = was === edSig(b), live = ["card", "text", "pic"].includes(b.k); return { id: b.id, k: b.k, text: b.text, p: b.p, x: b.x, y: b.y, w: b.w, h: b.h, label: edLabel(b), mini: same || (was !== undefined && !live) ? null : edStand(b), chg: !same && was !== undefined && !live }; }) });
function edStage(sync = true) { ED.dirty = true; $("#edsize").textContent = ""; if (sync) edSend({ sync: edGeo() }); edBar(); if (ED.live) { clearTimeout(ED.lt); ED.lt = setTimeout(() => { if (ED.dirty) edUpdate(); }, 900); } }
// A section block taken away, or a page holding one, takes its section's leftovers with it: they run
// on no more, so no page comes back for them. Put back undoes it.
const edParts = () => ((edPlan() || {}).blocks || []).filter(b => b.k === "part").reduce((n, b) => (n[b.s] = (n[b.s] || 0) + 1, n), {});
function edChange(fn, sync = true) { const was = edParts(); edKeep(); fn(ED.s); const now = edParts(), lost = Object.keys(was).filter(k => (now[k] || 0) < was[k]), P = edPlan();
  if (P && lost.length) P.drop = [...new Set([...(P.drop || []), ...lost])]; edPut(); edStage(sync); if (ED.settle) { edSend({ settle: ED.settle }); ED.settle = null; } edDraw(); }
function edBar() {
  $("#edupdate").disabled = !ED.dirty; $("#edupdate").classList.toggle("due", ED.dirty); $("#edrevert").disabled = !ED.dirty && ED.vers.length < 2;
  const book = ED.view === "book", all = ED.view === "all", a = ED.at + 1, z = ED.end + 1;
  $("#edwhere").textContent = all ? `${ED.total} pages` : book ? (ED.at === 0 ? "Cover" : z > a ? `Pages ${a} and ${z}` : `Page ${a}`) + ` of ${ED.total}` : `Page ${a} of ${ED.total}`;
  $("#edback").disabled = all || ED.at <= 0; $("#ednext").disabled = all || ED.end >= ED.total - 1;
  $$("#edviews [data-edv]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.edv === (ED.view || "focus"))));
}
// What does not fit its spot as drawn: asked about once for each shape of the problem, answered for a
// spot or for one story. Spots set to run on are never asked about; what is not answered runs on as always.
const edCutSig = c => [c.id, c.b.w, c.b.h, c.b.z || 0, JSON.stringify(c.b.o || {}).length, c.stories.map(q => q.key).join(",")].join("|");
function edCutList() { const P = edPlan(); if (!P || !P.blocks) return [];
  return (ED.cut || []).map(c => ({ ...c, b: P.blocks.find(q => q.id === c.id) })).filter(c => c.b && !(c.b.o || {}).ro && !ED.cutDone.has(edCutSig(c))); }
function edCutBar() { const n = (ED.cut || []).filter(c => { const b = edPlan() && edPlan().blocks.find(q => q.id === c.id); return b && !(b.o || {}).ro; }).length, e = $("#edcut");
  e.hidden = !n; e.textContent = `Does not fit: ${n}`; }
function edCutShow() { const L = edCutList(), box = $("#cutb");
  if (!L.length) { if ($("#cutdlg").open) $("#cutdlg").close(); return; }
  box.innerHTML = L.map(c => { const b = c.b, nm = esc(edLabel(b) || b.title || "Spot"), pg = `page ${b.p + 1}`;
    const stories = c.part && c.stories.length ? `<ul class="cutlist">${c.stories.map(q => `<li><span>${esc(q.title || q.key)}</span><span class="spacer"></span>
      <button type="button" class="small" data-cutown="${esc(q.key)}" data-id="${esc(b.id)}">Own page</button><button type="button" class="small" data-cutleave="${esc(q.key)}" data-id="${esc(b.id)}">Leave out</button></li>`).join("")}</ul>` : "";
    const what = c.part ? `${c.stories.length || "Some"} stor${c.stories.length === 1 ? "y runs" : "ies run"} past the spot` : "Its text is cut off";
    return `<section class="cutone"><h3>${nm} <span class="muted small">${pg}</span></h3><p class="small">${what}.</p>${stories}
      <div class="row"><button type="button" class="primary" data-cutdo="big" data-id="${esc(b.id)}">Make the spot bigger</button><button type="button" data-cutdo="short" data-id="${esc(b.id)}">Shorter look</button>
      ${c.part ? `<button type="button" data-cutdo="run" data-id="${esc(b.id)}">Let it run on</button><button type="button" data-cutdo="always" data-id="${esc(b.id)}">Always run on here</button>` : `<button type="button" data-cutdo="run" data-id="${esc(b.id)}">Keep as is</button>`}</div></section>`; }).join("");
  if (!$("#cutdlg").open) $("#cutdlg").showModal(); }
function edCutAct(t) { const D = t.dataset, c = edCutList().find(q => q.id === D.id); if (!c) return edCutShow(); const b = c.b;
  if (D.cutdo === "run") ED.cutDone.add(edCutSig(c));
  else if (D.cutdo === "always") edChange(() => { b.o = { ...(b.o || {}), ro: true }; });
  else if (D.cutdo === "big") edChange(() => { b.h = Math.min(24 - b.y, Math.max(b.h + 1, c.need || b.h + 2)); ED.settle = b.id; });
  else if (D.cutdo === "short") edChange(() => { if (b.k === "card") b.v = { ...b.v, len: "line", ip: "none" };
    else if (b.k === "part") { b.o = { ...(b.o || {}), text: "line", stats: false, meta: false }; b.img = false; }
    else { const zs = Object.keys(ED.studio.layouts.plan_sizes).map(Number).filter(z => z && z < (b.z || 100)).sort((x, y) => y - x); if (zs.length) b.z = zs[0]; } });
  else if (D.cutleave) edChange(x => { x.plan.hide = [...new Set([...(x.plan.hide || []), D.cutleave])]; });
  else if (D.cutown) { edKeep(); const at = edNewSheet(edPlan().pages - 1); edPull(b, { key: D.cutown, p: at, c: 0, r: 0 }); edStage(); edDraw(); }
  ED.cut = ED.cut.filter(q => !(q.id === b.id && (D.cutdo || D.cutleave || D.cutown)) || D.cutdo === "run");
  edCutBar(); edCutShow(); }
$("#cutb").addEventListener("click", e => { const t = e.target.closest("button"); if (t) edCutAct(t); });
$("#cutlater").onclick = $("#cutback").onclick = () => { edCutList().forEach(c => ED.cutDone.add(edCutSig(c))); $("#cutdlg").close(); edCutBar(); };
$("#edcut").onclick = () => { ED.cutDone.clear(); edCutShow(); };
// A cover template becomes ordinary blocks on a cover page of its own, each one to tap, move, resize or
// take away. Picking a template again starts the cover over from it.
function edCoverToBlocks(style) { const src = (ED.studio.layouts.cover_plans || {})[style]; if (!src) return false;
  edChange(x => { const P = x.plan, rows = edSheets(), first = rows[0];
    if (first && first.t === "cover") P.blocks = P.blocks.filter(b => b.p !== 0);
    else { P.blocks.forEach(b => { b.p += 1; }); rows.unshift({ id: edId("sh"), t: "cover", n: 1, src: [], lay: "custom" }); P.pages += 1; }
    src.forEach(q => P.blocks.push({ s: "", i: 0, img: false, d: "", z: 0, tone: "", title: "", text: "", a: "", o: {}, v: {}, src: "", r: 0, ...JSON.parse(JSON.stringify(q)), id: edId("b"), p: 0 }));
    x.cover = ""; });
  ED.page = 0; ED.sel = null; edSend({ p: 0, sel: null }); return true; }
const edCoverBlocks = () => { const r = edSheets()[0]; return !!(r && r.t === "cover"); };
// A story continued on a spread: the spot keeps a teaser with "Continued on page", and two facing pages at
// the end of the plan take its headline and picture, then its whole text beside the other reports of it.
// A spread always starts on a left-hand page; a page of figures goes before it when it would not.
function edSpread(b, key) { const P = edPlan(), rows = edSheets(), x = { s: b.s, from: b.src || "" };
  const it = b.k === "card" ? { key: (b.v || {}).key, label: ((b.v || {}).snap || {}).h || "", t: ((b.v || {}).snap || {}).t || "", u: ((b.v || {}).snap || {}).u || "", by: ((b.v || {}).snap || {}).by || "", level: ((b.v || {}).snap || {}).lv || "", m: ((b.v || {}).snap || {}).m || "" }
    : (((edEls(x) || []).find(t => t.key === "part") || {}).items || []).find(q => q.key === key) || (b.stories || []).find(q => q.key === key) || { key };
  if (!it.key) { edMsg("Pick a story first."); return; }
  edKeep(); const off = ED.s.cover && !edCoverBlocks() ? 1 : 0, base = { i: 0, d: "", z: 0, tone: "", title: "", text: "", a: "", o: {}, r: 0 };
  let at = P.pages;
  if ((at + off) % 2 === 0) { rows.push({ id: edId("sh"), t: "section", n: 1, src: [], lay: "custom" }); P.blocks.push({ ...base, id: edId("b"), k: "nums", s: "", src: "", p: at, x: 0, y: 0, w: 12, h: 24, img: false, v: {} }); P.pages += 1; at += 1; }
  rows.push({ id: edId("sh"), t: "expose", n: 2, src: [], lay: "custom" }); P.pages += 2;
  const card = (ct, p, r, more) => { const c = edCardOf(x, it, 0, ct); return { ...base, ...c, id: edId("b"), p, ...r, v: { ...c.v, ...more } }; };
  P.blocks.push(card("headline", at, { x: 0, y: 0, w: 12, h: 6 }, { from: b.p }), card("image", at, { x: 0, y: 6, w: 12, h: 18 }, {}),
    card("text", at + 1, { x: 0, y: 0, w: 8, h: 24 }, { len: "full" }), { ...base, id: edId("b"), k: "rel", s: x.s, src: x.from, p: at + 1, x: 8, y: 0, w: 4, h: 24, img: false, title: "Related", v: { key: it.key, n: 6 } });
  if (b.k === "card") b.v = { ...b.v, cont: at, len: b.v.len && b.v.len !== "full" ? b.v.len : "short" };
  else { const o = (b.o = b.o || {}); o.each = { ...(o.each || {}), [key]: { ...((o.each || {})[key] || {}), cont: at } }; }
  edPut(); edStage(); edDraw(); edMsg(`Continued on a spread from page ${at + 1}.`); }
function edOnMsg(e) {
  if (e.source !== edFrame().contentWindow || !e.data || !e.data.ed || !$("#edstudio").open) return;
  const m = e.data, find = id => edPlan().blocks.find(q => q.id === id);
  if (!["page", "act"].includes(m.t)) edMenuOff();
  // A tap in the page closes a right-click menu left open, as a click anywhere else does.
  if (!["page", "act", "ready", "ctx", "uz"].includes(m.t)) stMenuClose();
  if (m.t === "ready") { ED.meta = m.meta; ED.drawing = false;
    // A redrawn frame starts fitted: put back the zoom and where it was scrolled to.
    if ((ED.uz || 1) > 1) edSend({ uz: ED.uz, sx: ED.usx || 0, sy: ED.usy || 0 });
    if (!m.meta.plan) { $("#edpanel").innerHTML = `<p>There is nothing to arrange yet.</p>`; return; }
    // Only a first arrangement comes from the server. Otherwise the blocks here are the newest, and the
    // server only says what each holds in this brief.
    if (!ED.s.plan || ED.s.plan.auto) { ED.s.plan = m.meta.plan; ED.settledAuto = true; }
    else { const by = Object.fromEntries(m.meta.plan.blocks.map(b => [b.id, b])); ED.s.plan.blocks.forEach(b => { const x = by[b.id]; if (x) for (const k of ["label", "key", "count", "event", "has_img", "stories"]) b[k] = x[k]; });
      // What would have run on comes as pages of the plan's own, to edit or remove like any other.
      const have = new Set(ED.s.plan.blocks.map(b => b.id)), add = (m.meta.added || []).map(id => by[id]).filter(b => b && !have.has(b.id));
      if (add.length) { const P = ED.s.plan; edSheets(); const z = Math.max(P.pages, ...add.map(b => b.p + 1));
        P.blocks.push(...add.map(b => JSON.parse(JSON.stringify(b)))); for (let i = P.pages; i < z; i++) P.sheets.push({ id: edId("sh"), t: "section", n: 1, src: [], lay: "custom" }); P.pages = z; edPut(); } }
    edSheets(); edPut(); if (!ED.view) ED.view = edPlan().pages > 1 ? "book" : "focus";
    ED.drawn = Object.fromEntries(edPlan().blocks.map(b => [b.id, edSig(b)])); if (ED.settledAuto) { ED.autoSig = edShape(); ED.settledAuto = false; }
    edSend({ sync: { ...edGeo(), view: ED.view, at: ED.want }, sel: ED.sel, mode: ED.drop, tool: ED.tool }); ED.want = null; edSoft(); }
  else if (m.t === "page") { if (ED.drawing) return; Object.assign(ED, { at: m.at, end: m.end, total: m.n, view: m.view, map: m.map || ED.map });
    if (m.p != null && !(ED.page >= m.p && ED.page <= m.q)) ED.page = m.p; ED.run = m.p == null && (m.run || []).length ? m.run : null; edBar(); if (!ED.pend) edSoft(); }
  else if (m.t === "act") { if (m.run) { ED.run = m.run; edSoft(); } else if (ED.page !== m.p || ED.run) { ED.page = m.p; ED.run = null; edSoft(); } }
  else if (m.t === "plan") { edKeep(); const by = Object.fromEntries(m.blocks.map(b => [b.id, b]));
    edPlan().blocks.forEach(b => Object.assign(b, by[b.id])); edOver(m.over || []); edPut(); edStage(!!(m.over || []).length); edDraw(); }
  else if (m.t === "sel") { if (ED.sel === m.id && !m.id) return; ED.sel = m.id; ED.story = ED.keep || null; ED.keep = null; ED.pop = ""; const b = edBlock(); if (b) ED.page = b.p; edDraw(); }
  else if (m.t === "story") { ED.sel = m.id; ED.story = m.key; ED.pop = ""; edDraw(); }
  else if (m.t === "tap") { ED.page = m.p; edTap(m); }
  else if (m.t === "ctx") { ED.page = m.p; edPageMenu(m); }
  else if (m.t === "ink") { ED.page = m.p; edInkAdd(m.p, m.s); }
  else if (m.t === "inkdel") { edInkDrop(m.p, m.i); }
  // A block tapped (or a story in it): its own menu where the finger landed.
  else if (m.t === "btap") { const b = find(m.id); if (!b || ED.tool) return; ED.page = m.p; edBlockMenu(b, m, edSpotOf(b)); }
  else if (m.t === "dropat" && ED.dropPics) { const files = ED.dropPics, on = m.on && find(m.on), g = on ? null : edGap(m.p, m.c, m.r); ED.dropPics = null; ED.page = m.p;
    edPicFiles(files, on && on.k === "slot" ? edSpotOf(on) : g ? { ...edTrim({ ...g, tap: m.r }, 10), fixed: true } : edNextSpot(m.p)).catch(err => edMsg(err.message)); }
  else if (m.t === "dropat") { const on = m.on && find(m.on), g = on ? null : edGap(m.p, m.c, m.r), r = ED.drag_; ED.drag_ = null; ED.page = m.p; if (r) edDockPut(r, on && on.k === "slot" ? edSpotOf(on) : g ? { ...edTrim({ ...g, tap: m.r }, r.items && r.items.length > 1 ? 24 : 12), fixed: true } : edNextSpot(m.p)); }
  else if (m.t === "cover") { const st = ED.s.cover === true ? "map" : ED.s.cover; if (st && edCoverToBlocks(st)) { edMsg("The cover is in blocks now: tap any part of it."); return; } ED.tab = "Issue"; ED.sub.Issue = "Covers"; edDraw(); }
  else if (m.t === "fav") edChange(x => { x.fav = { ...(x.fav || {}), x: m.x, y: m.y }; });
  else if (m.t === "foot") { ED.tab = "Issue"; ED.sub.Issue = "Footer"; edDraw(); }
  else if (m.t === "mast") { ED.tab = "Issue"; ED.sub.Issue = "Masthead"; edDraw(); }
  else if (m.t === "text") { const b = find(m.id); if (b && b.text !== m.text) edChange(() => { b.text = m.text; }); }
  else if (m.t === "sorder") { const b = find(m.id); if (b) edChange(() => { const rows = edRows(b), a = rows.indexOf(m.key), z = rows.indexOf(m.to); if (a < 0 || z < 0) return; if (m.mode === "swap") { rows[a] = m.to; rows[z] = m.key; } else { rows.splice(a, 1); rows.splice(rows.indexOf(m.to), 0, m.key); } b.o = { ...(b.o || {}), order: rows }; }, false); }
  else if (m.t === "spull") { const b = find(m.id), on = m.on && find(m.on); if (b) edPull(b, m, on); }
  else if (m.t === "ssize") { const b = find(m.id); if (b) edChange(() => { const o = (b.o = b.o || {}); o.each = { ...(o.each || {}), [m.key]: { ...((o.each || {})[m.key] || {}), size: m.size } }; }); }
  else if (m.t === "cis") { const b = find(m.id); if (b) edChange(() => { b.v = { ...(b.v || {}), is: m.is, ip: (b.v || {}).ip || "top" }; }); }
  else if (m.t === "cut") { ED.cut = m.list || []; edCutBar(); if (edCutList().length && !$("#cutdlg").open) edCutShow(); }
  else if (m.t === "key") edKey(m);
  else if (m.t === "uz") { edZoomShow(m.v); if (m.sx != null) { ED.usx = m.sx; ED.usy = m.sy; } }
  else if (m.t === "addpage") edAddPage();
}
// A story pulled out of a section block becomes a card where it was let go, and leaves the block.
function edPull(b, m, on) { const x = { s: b.s, from: b.src || "" }, tab = (edEls(x) || []).find(t => t.key === "part"), items = (tab || {}).items || [], at = items.findIndex(q => q.key === m.key), st = (b.stories || []).find(q => q.key === m.key) || {};
  const it = items[at] || { key: m.key, label: st.label || m.key }, g = on ? null : edGap(m.p, m.c, m.r), sp = on && on.k === "slot" ? edSpotOf(on) : g ? { ...g, w: Math.min(g.w, 6), x: Math.max(g.x, Math.min(m.c - 2, g.x + g.w - Math.min(g.w, 6))), h: Math.min(g.h, 8), y: Math.max(g.y, Math.min(m.r, g.y + g.h - Math.min(g.h, 8))), fixed: true } : edNextSpot(m.p);
  edPlace(sp, [(c => { Object.assign(c.v, { ip: b.img ? "top" : "none", is: 33, len: "short" }); return c; })(edCardOf(x, it, Math.max(0, at), "article"))]);
  b.o = { ...(b.o || {}), off: [...new Set([...((b.o || {}).off || []), m.key])] }; edPut(); }
function edKey(m) { const b = edBlock();
  if (m.ctrl && m.k.toLowerCase() === "z") return m.sh ? edStep(ED.redo, ED.undo) : edStep(ED.undo, ED.redo);
  if (m.ctrl && m.k.toLowerCase() === "y") return edStep(ED.redo, ED.undo);
  if (edShort(m.k, m.ctrl, m.sh)) return;
  if (ED.tool && !m.ctrl && /^v$/i.test(m.k)) return edArm("");
  if (m.k === "Escape") { edMenuOff(); if (ED.tool) return edArm(""); ED.sel = null; ED.story = null; edSend({ sel: null }); return edDraw(); }
  if (!b) return;
  if (m.k.toLowerCase() === "d" && !m.sh) return edDup(b);
  if (m.k === "Delete" || m.k === "Backspace") return edDrop_(b.id);
  const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[m.k]; if (!d) return;
  edKeep(); b.x = Math.max(0, Math.min(12 - b.w, b.x + d[0])); b.y = Math.max(0, Math.min(24 - b.h, b.y + d[1])); edPut(); edStage(); }
const edOpt = (obj, v, none) => (none === undefined ? "" : `<option value="">${esc(none)}</option>`) + Object.entries(obj).map(([k, t]) => `<option value="${esc(k)}"${String(k) === String(v) ? " selected" : ""}>${esc(t)}</option>`).join("");
function edFree(p, w, h) { const on = edOn(p);
  for (let y = 0; y + h <= 24; y++) for (let x = 0; x + w <= 12; x++) if (!on.some(b => x < b.x + b.w && b.x < x + w && y < b.y + b.h && b.y < y + h)) return { x, y };
  return null; }
const edPresets = n => Object.entries(ED.studio.layouts.page_presets).filter(([, q]) => q.rects.length >= n).sort((a, b) => a[1].rects.length - b[1].rects.length);
/* ----- Pages: each sheet is what the editor said a page is, and spans 1 to 4 pages of the plan ----- */
function edSheets() { const P = edPlan();
  if (!(P.sheets || []).length || P.sheets.reduce((n, s) => n + s.n, 0) !== P.pages) P.sheets = Array.from({ length: P.pages }, (_, p) => ({ id: edId("sh"), t: edOn(p).length ? "article" : "", n: 1, src: [], lay: edOn(p).length ? "custom" : "" }));
  return P.sheets; }
const edFrom = sh => edSheets().slice(0, edSheets().indexOf(sh)).reduce((n, s) => n + s.n, 0);
function edSheet(p = ED.page) { let n = 0; for (const s of edSheets()) { if (p < n + s.n) return s; n += s.n; } return edSheets()[edSheets().length - 1]; }
const edIn = sh => { const a = edFrom(sh), z = a + sh.n; return edPlan().blocks.filter(b => b.p >= a && b.p < z); };
function edSlot(p, x, y, w, h) { return { id: edId("slot"), k: "slot", s: "", i: 0, img: false, d: "", z: 0, tone: "", title: "", text: "", p, x, y, w, h }; }
const edReal = sh => edIn(sh).filter(b => b.k !== "slot" && !(b.o && b.o.cont));
// A sheet's blocks poured into a ready-made layout, in reading order, over every page it spans. A section
// carries on in the same place overleaf; other spots left over wait to be filled.
function edPourSheet(sh, key) { edPour(sh, ED.studio.layouts.page_presets[key].rects); sh.lay = key; }
function edPour(sh, rects) {
  const P = edPlan(), a = edFrom(sh), z = a + sh.n, list = edReal(sh).sort((m, n) => m.p - n.p || m.y - n.y || m.x - n.x), first = [];
  P.blocks = P.blocks.filter(b => !(b.p >= a && b.p < z && (b.k === "slot" || (b.o && b.o.cont))));
  let i = 0;
  for (let p = a; p < z; p++) rects.forEach(([x, y, w, h], j) => { const b = list[i];
    if (b) { Object.assign(b, { p, x, y, w, h }); i += 1; if (p === a) first[j] = b; }
    else if (first[j] && first[j].k === "part") P.blocks.push({ ...JSON.parse(JSON.stringify(first[j])), id: edId("cont"), p, x, y, w, h, o: { ...(first[j].o || {}), cont: true } });
    else P.blocks.push(edSlot(p, x, y, w, h)); });
  for (; i < list.length; i++) Object.assign(list[i], { p: z - 1, x: 0, y: Math.min(24 - list[i].h, list[i].y), w: list[i].w });
}
const ED_PREFER = { infographic: ["full"], cover: ["front", "lead12", "lead2"], contents: ["full", "side"], article: ["lead3", "lead12", "mside"], expose: ["side", "lead2", "feat3"], section: ["stack3", "grid4"], people: ["full"], affiliates: ["full"], back: ["full"] };
function edLayouts(sh) { const n = Math.ceil(Math.max(edReal(sh).length, 1) / sh.n), rank = ED_PREFER[sh.t] || [], at = k => { const i = rank.indexOf(k); return i < 0 ? 99 : i; };
  return edPresets(n).sort((a, b) => at(a[0]) - at(b[0])); }
const edFit = sh => { const l = edLayouts(sh)[0]; if (l) edPourSheet(sh, l[0]); };
function edAddPage() { edChange(x => { const P = x.plan, rows = edSheets(), sh = edSheet(), i = rows.indexOf(sh), at = edFrom(sh) + sh.n;
    P.blocks.forEach(b => { if (b.p >= at) b.p += 1; }); rows.splice(i + 1, 0, { id: edId("sh"), t: "", n: 1, src: [], lay: "" }); P.pages += 1; ED.page = at; ED.sel = null; });
  ED.view = "book"; edSend({ view: "book", p: ED.page }); edBar(); }
// A new page after this one, made an infographic, with its panel open to pick what it is of.
function edAddGfxPage() { edAddPage(); edSetType(edSheet(), "infographic"); ED.tab = "Pages"; ED.sub.Pages = "This page"; edDraw(); }
function edDropSheet(sh) { edChange(x => { const P = x.plan, rows = edSheets(), a = edFrom(sh), n = sh.n;
    if (rows.length < 2) { P.blocks = []; Object.assign(sh, { t: "", n: 1, src: [], lay: "" }); P.pages = 1; ED.page = 0; ED.sel = null; return; }
    P.blocks = P.blocks.filter(b => b.p < a || b.p >= a + n).map(b => b.p >= a + n ? { ...b, p: b.p - n } : b); rows.splice(rows.indexOf(sh), 1); P.pages -= n; ED.page = Math.max(0, Math.min(a, P.pages - 1)); ED.sel = null; }); }
function edShift(sh, d) { const rows = edSheets(), i = rows.indexOf(sh), o = rows[i + d]; if (!o) return;
  edChange(x => { const a = edFrom(sh), b = edFrom(o), P = x.plan;
    P.blocks.forEach(q => { if (q.p >= a && q.p < a + sh.n) q.p += d > 0 ? o.n : -o.n; else if (q.p >= b && q.p < b + o.n) q.p += d > 0 ? -sh.n : sh.n; });
    rows[i] = o; rows[i + d] = sh; ED.page = edFrom(sh); }); }
function edSpan(sh, n) { if (n === sh.n) return; const a = edFrom(sh), z = a + sh.n, gone = edPlan().blocks.filter(b => b.p >= a + n && b.p < z && b.k !== "slot" && !(b.o && b.o.cont));
  if (gone.length && !confirm(`The cards on the pages taken away go with them (${gone.length}).`)) return;
  edChange(x => { const P = x.plan, d = n - sh.n; P.blocks = P.blocks.filter(b => !(b.p >= a + n && b.p < z)); P.blocks.forEach(b => { if (b.p >= z) b.p += d; }); sh.n = n; P.pages += d; if (ED.page >= a + n) ED.page = a + n - 1;
    if (sh.lay && sh.lay !== "custom") edPourSheet(sh, sh.lay); });
  if (n > 1) { ED.view = "book"; edSend({ view: "book", p: a }); } }
/* ----- A cover made a page: the design picked, set out as blocks to change like any other page ----- */
async function edCoverPage(back) { const s = ED.s, P = edPlan(), style = back ? s.back : s.cover === true ? "map" : s.cover; if (!style) return;
  if (P.pages >= (ED.studio.layouts.plan_pages || 200)) { edMsg("The issue has its most pages. Remove one first."); return; }
  let c; try { c = await edCatP(""); } catch (e) { edMsg(e.message); return; }
  const find = t => { for (const sec of c.sections || []) { const tab = (sec.tabs || []).find(q => q.key === "part"), i = tab ? tab.items.findIndex(q => q.key === t.key) : -1; if (i >= 0) return { x: { s: sec.key, from: "" }, it: tab.items[i], i }; } return null; };
  const top = (c.top || []).map(find).filter(Boolean), B = [], about = s.blurb ? { k: "text", title: "About", text: s.blurb, v: { st: "body" } } : null;
  const card = (n, ct, set) => { const q = top[n]; if (!q) return null; const b = edCardOf(q.x, q.it, q.i, ct); Object.assign(b.v, set || {}); return b; };
  const put = (o, x, y, w, h) => { if (o) B.push({ s: "", i: 0, img: false, d: "", z: 0, tone: "", title: "", text: "", ...o, id: edId("b"), p: 0, x, y, w, h }); };
  const row = (list, y, h) => { list = list.filter(Boolean); list.forEach((b, j) => { const a = Math.round(j * 12 / list.length); put(b, a, y, Math.round((j + 1) * 12 / list.length) - a, h); }); return list.length ? y + h : y; };
  let y = 0;
  if (back) {
    if (style === "map") { put({ k: "heat" }, 0, 0, 12, 14); y = 14; }
    else if (style === "notes") { put({ k: "text", title: "Notes", text: "", v: { st: "body" } }, 0, 0, 12, 24); y = 24; }
    else { put({ k: "mast" }, 0, 0, 12, 5); y = 5; if (about) { put({ ...about, title: style === "colophon" ? "Colophon" : "About" }, 0, y, 12, 6); y += 6; } }
    if (y < 24) put({ k: "sign" }, 0, y, 12, Math.min(6, 24 - y));
  } else {
    const foot = [s.cover_toc ? { k: "toc", title: "Contents" } : null, s.cover_about ? about : null].filter(Boolean);
    put({ k: "mast" }, 0, 0, 12, 4); y = 4;
    if (style === "contents") { put({ k: "toc", title: "In this issue" }, 0, y, 12, about ? 14 : 20); y += about ? 14 : 20; if (about) { put(about, 0, y, 12, 6); y += 6; } }
    else if (style === "title") { if (about) { put(about, 0, 14, 12, 6); } y = 20; }
    else {
      const map = style === "map" || style === "report";
      if (map) { put({ k: "heat" }, 0, y, 12, 8); y += 8; }
      const leadH = Math.max(5, Math.round((24 - y - (foot.length ? 4 : 0)) * .62));
      put(card(0, "article", style === "broadsheet" ? { ip: "none", len: "long" } : map ? { ip: "left", is: 33, len: "short" } : { ip: "top", is: 66, len: "short" }), 0, y, 12, leadH); y += top.length ? leadH : 0;
      y = row([1, 2, 3].map(n => card(n, style === "broadsheet" ? "article" : "headline", style === "broadsheet" ? { ip: "none", len: "short" } : {})), y, Math.max(3, 24 - y - (foot.length ? 4 : 0)));
    }
    if (foot.length && y <= 20) y = row(foot, y, 24 - y);
  }
  edChange(x => { const Q = x.plan, rows = edSheets();
    if (back) { const at = Q.pages; B.forEach(b => b.p = at); rows.push({ id: edId("sh"), t: "back", n: 1, src: [], lay: "custom" }); Q.pages += 1; x.back = ""; ED.page = at; }
    else { Q.blocks.forEach(b => { b.p += 1; }); rows.unshift({ id: edId("sh"), t: "cover", n: 1, src: [], lay: "custom" }); Q.pages += 1; x.cover = ""; ED.page = 0; }
    Q.blocks.push(...B); ED.sel = null; });
  ED.at = back ? ED.total : 0; }
/* ----- Sources: what a page draws on. An element of a source can go without losing the source ----- */
const edKeyOf = x => `${x.from || ""}|${x.s}`;
function edSrcs(sh) { const out = new Map(); (sh.src || []).forEach(x => out.set(edKeyOf(x), { s: x.s, from: x.from || "" }));
  edIn(sh).forEach(b => { const s = b.k === "rep" ? "rp:" + ((b.v || {}).rid || "") : b.k === "prof" ? "pf:" + ((b.v || {}).owner || "") : b.k === "board" ? "bd:" + ((b.v || {}).owner || "") : b.k === "dep" ? "dep" : b.k === "com" ? "com" : b.k === "bal" ? "bal" : b.k === "cal" ? "cal" : b.k === "vote" ? "elex" : b.k === "heat" ? b.s || "summary" : ["head", "nums"].includes(b.k) ? "summary" : b.k === "art" ? "desk" : ["part", "map", "track", "card"].includes(b.k) ? b.s : ""; if (s && !out.has(edKeyOf({ s, from: b.src }))) out.set(edKeyOf({ s, from: b.src }), { s, from: b.src || "" }); });
  return [...out.values()]; }
function edCat(from) { if (ED.cat[from]) return ED.cat[from]; ED.cat[from] = { wait: true };
  ED.host.fetch(`catalog&src=${encodeURIComponent(from)}`).then(b => b.text()).then(t => { ED.cat[from] = JSON.parse(t); edDraw(); }).catch(e => { ED.cat[from] = { sections: [], err: e.message }; edDraw(); });
  return ED.cat[from]; }
function edEls(x) {
  if (x.s === "summary") return [{ key: "head", label: "Bottom line", items: [] }, { key: "nums", label: "The numbers", items: [] }, { key: "heat", label: "Heat map", items: [] }];
  if (x.s === "elex") return edElexEls() || [];
  if (x.s === "cal") return edCalEls();
  if (x.s === "dep") return edDepEls();
  if (x.s === "com") return edComEls();
  if (x.s === "bal") return edBalEls();
  if (x.s.startsWith("bd:")) return edBoardEls(x.s.slice(3));
  if (x.s.startsWith("rp:")) return edReportEls(x.s.slice(3));
  if (x.s.startsWith("pf:")) return edProfEls(x.s.slice(3));
  if (x.s === "desk") return [{ key: "art", label: "Articles", items: (ED.s.articles || []).map(a => ({ key: a.id, label: a.headline || "Untitled", t: a.body, u: a.url, by: a.byline, level: "", m: "" })) }];
  const c = edCat(x.from); if (c.wait) return null; const sec = (c.sections || []).find(t => t.key === x.s); return sec ? sec.tabs : []; }
function edSrcName(x) { const L = ED.studio.layouts; if (x.s.startsWith("pf:")) { const P = edProf(x.s.slice(3)); return `${L.source_extra.prof || "Profile"} · ${P ? P.name : "gone"}`; } if (x.s.startsWith("rp:")) { const R = edReport(x.s.slice(3)); return `${L.source_extra.rep || "Report"} · ${R ? R.title : "gone"}`; } if (x.s.startsWith("bd:")) { const B = edBoard(x.s.slice(3)); return `${L.source_extra.board || "Cork board"} · ${B ? B.name : "gone"}`; } return (L.source_extra[x.s] || (L.sections[x.s] || {}).label || (L.handoff_sections || {})[x.s] || x.s) + (x.from ? ` · ${edFromName(x.from)}` : ""); }
// A source by name, a narrowed Politics one with what it is narrowed to.
function edFromName(f) { const A = edFromAll(); if (A[f]) return A[f]; const [b, q] = (f || "").split("?"); if (!q || !A[b]) return f;
  const F = ED.studio.pol_filters || {}, P = new URLSearchParams(q); return [A[b], ...["d", "w", "k", "t"].filter(k => P.get(k)).map(k => (F[k] || {})[P.get(k)] || P.get(k))].join(" · "); }
const edFromOpts = cur => { const A = edFromAll(); return cur && !A[cur] ? { ...A, [cur]: edFromName(cur) } : A; };
function edElBlock(x, el, it) { if (x.s.startsWith("pf:")) return el === "pf_p:board" ? { k: "board", v: { owner: x.s.slice(3), part: "board", frame: "", snap: "", at: 0 } } : { k: "prof", v: { owner: x.s.slice(3), part: el.slice(5), snap: "", at: 0 } }; if (x.s.startsWith("rp:")) return { k: "rep", v: { rid: x.s.slice(3), part: el.startsWith("rp_p:") ? el.slice(5) : "" } }; if (x.s.startsWith("bd:")) return { k: "board", v: { owner: x.s.slice(3), part: el === "bd_items" ? "items" : "board", frame: el.startsWith("bd_f:") ? el.slice(5) : "", snap: "", at: 0 } }; if (x.s === "dep") return { k: "dep", v: { show: el.slice(4), n: 20 } }; if (x.s === "com") return { k: "com", v: { id: el.slice(4), show: "all", n: 12 } }; if (x.s === "bal") return { k: "bal", v: { src: el.slice(4), show: "all", mode: "usd" } }; if (x.s === "cal") return { k: "cal", v: { page: el.slice(4), days: 30, kinds: [], tag: "", n: 12 } }; if (x.s === "elex") return el.startsWith("vote_") ? { k: "vote", v: { o: el.slice(5), show: "map", view: "seats", st: [] } } : null; const base = { s: x.s === "summary" ? "" : x.s, src: x.from || "" };
  return { part: { k: "part", ...base, o: { map: false } }, track: { k: "track", ...base, v: { off: [] } }, map: { k: "map", ...base }, heat: { k: "heat", s: x.s === "summary" ? "" : "war", src: "" }, head: { k: "head" }, nums: { k: "nums" }, art: it ? { k: "art", a: it.key, img: true } : null }[el]; }
const edElIs = (b, x, el) => x.s.startsWith("pf:") ? (el === "pf_p:board" ? b.k === "board" && (b.v || {}).owner === x.s.slice(3) && (b.v || {}).part !== "items" && !(b.v || {}).frame : b.k === "prof" && (b.v || {}).owner === x.s.slice(3) && (b.v || {}).part === el.slice(5)) : x.s.startsWith("rp:") ? b.k === "rep" && (b.v || {}).rid === x.s.slice(3) && ((b.v || {}).part || "") === (el.startsWith("rp_p:") ? el.slice(5) : "") : x.s.startsWith("bd:") ? b.k === "board" && (b.v || {}).owner === x.s.slice(3) && (el === "bd_items" ? (b.v || {}).part === "items" : (b.v || {}).part !== "items" && ((b.v || {}).frame || "") === (el.startsWith("bd_f:") ? el.slice(5) : "")) : x.s === "dep" ? b.k === "dep" && ((b.v || {}).show || "both") === el.slice(4) : x.s === "com" ? b.k === "com" && (b.v || {}).id === el.slice(4) : x.s === "bal" ? b.k === "bal" && (b.v || {}).src === el.slice(4) : x.s === "cal" ? b.k === "cal" && (b.v || {}).page === el.slice(4) : x.s === "elex" ? b.k === "vote" && (el.startsWith("vote_") ? (b.v || {}).o === el.slice(5) && (b.v || {}).show !== "results" : (b.v || {}).show === "results") : el === "art" ? b.k === "art" : b.k === el && (["head", "nums"].includes(el) || el === "heat" || (b.s === x.s && (b.src || "") === (x.from || "")));
const edOf = (sh, x, el) => edIn(sh).filter(b => edElIs(b, x, el));
function edNew(o) { const P = edPlan(); const b = { id: edId("b"), s: "", i: 0, img: false, d: "", z: 0, tone: "", title: "", text: "", p: edFrom(edSheet()), x: 0, y: 24, w: 12, h: 6, ...o }; P.blocks.push(b); return b; }
function edDropSource(sh, x) { const k = edKeyOf(x); sh.src = (sh.src || []).filter(q => edKeyOf(q) !== k); const a = edFrom(sh), z = a + sh.n, P = edPlan();
  P.blocks = P.blocks.filter(b => !(b.p >= a && b.p < z && [...(edEls(x) || []).map(t => t.key), "card"].some(el => el === "card" ? b.k === "card" && b.s === x.s && (b.src || "") === x.from : edElIs(b, x, el)))); if (sh.lay && sh.lay !== "custom") edPourSheet(sh, sh.lay); }
// A card of one story, as it stands now, so the card outlives the brief it came from.
function edCardOf(x, it, i, ct) { return { k: "card", s: x.s === "desk" || x.s === "summary" ? "" : x.s, src: x.from || "", i, img: ["article", "image"].includes(ct), v: { ct, key: it ? it.key : "", h: "", t: "", u: "", src: "", cap: "", fit: "cover", snap: it ? { h: it.label, t: it.t || "", u: it.u || "", by: it.by || "", lv: it.level || "", m: it.m || "" } : {} } }; }
function edImgUse() { const P = edPlan(); return P.blocks.reduce((n, b) => n + ((b.v || {}).src || "").length + Object.values((b.o || {}).each || {}).reduce((m, q) => m + (q.pic || "").length, 0), 0); }
const edShrink = f => arrShrink(f).then(img => { if (edImgUse() + img.length > ED.studio.layouts.plan_img_all) throw new Error("Images are full. Remove one first."); return img; });
// A full page makes room: its largest block gives up the bottom of its space, so nothing lands on anything.
function edRoom(p, h) { const big = edOn(p).filter(b => b.h >= 4).sort((a, b) => b.w * b.h - a.w * a.h)[0]; if (!big) return null;
  const take = Math.min(h, Math.floor(big.h / 2)); big.h -= take; return { x: big.x, y: big.y + big.h, w: big.w, h: take }; }
function edAdd(o, w = ED.size.w, h = ED.size.h) { if (ED.spot) { const sp = ED.spot; ED.spot = null; edPlace(sp, [o]); return; }
  edKeep(); const P = edPlan(), sel = edBlock(), open = sel && (sel.k === "slot" || (sel.k === "card" && !(sel.v || {}).key && !(sel.v || {}).src && !(sel.v || {}).h && !(sel.v || {}).t)) ? sel : null;
  const b = { s: "", i: 0, img: false, d: "", z: 0, tone: "", title: "", text: "", ...o, id: edId("b"), p: ED.page };
  if (open) { Object.assign(b, { p: open.p, x: open.x, y: open.y, w: open.w, h: open.h }); if (open.k === "card" && o.k === "card") b.v.ct = open.v.ct; P.blocks = P.blocks.filter(x => x !== open); P.blocks.push(b); ED.sel = null; }
  else { const at = edFree(ED.page, w, h), slots = edOn(ED.page).filter(x => x.k === "slot");
    if (at) { Object.assign(b, at, { w, h }); P.blocks.push(b); }
    else if (slots.length) { Object.assign(b, { x: slots[0].x, y: slots[0].y, w: slots[0].w, h: slots[0].h }); P.blocks = P.blocks.filter(x => x !== slots[0]); P.blocks.push(b); }
    else { Object.assign(b, edRoom(ED.page, h) || { x: 0, y: Math.max(0, 24 - h), w, h }); P.blocks.push(b); } }
  const sh = edSheet(b.p); if (!sh.t) sh.t = "article"; if (!sh.lay) sh.lay = "custom";
  edPut(); edStage(); edDraw();
}
// The order a section block's stories stand in, for moving one up or down.
function edRows(b) { const o = b.o || {}, x = { s: b.s, from: b.src || "" }, tab = (edEls(x) || []).find(t => t.key === "part"), all = tab ? tab.items.map(q => q.key) : (b.stories || []).map(q => q.key);
  const at = Object.fromEntries((o.order || []).map((k, i) => [k, i])), n = (o.order || []).length; return all.filter(k => !(o.off || []).includes(k)).sort((p, q) => (at[p] ?? n) - (at[q] ?? n)); }
/* ----- Spots: where a tap landed, the room around it, and that room shared out ----- */
function edGap(p, c, r) { const on = edOn(p), busy = (x, y) => on.some(b => x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h); if (busy(c, r)) return null;
  const clear = (a, z, y) => { for (let x = a; x <= z; x++) if (busy(x, y)) return false; return true; }; let best = null;
  for (let a = c; a >= 0 && !busy(a, r); a--) for (let z = c; z < 12 && !busy(z, r); z++) { let t = r, u = r; while (t > 0 && clear(a, z, t - 1)) t--; while (u < 23 && clear(a, z, u + 1)) u++;
    const area = (z - a + 1) * (u - t + 1); if (!best || area > best.area) best = { area, p, x: a, y: t, w: z - a + 1, h: u - t + 1 }; }
  return best; }
function edNextSpot(p = ED.page) { for (let q = p; q < edPlan().pages; q++) for (let y = 0; y < 24; y++) for (let x = 0; x < 12; x++) { const g = edGap(q, x, y); if (g && g.w >= 3 && g.h >= 3) return g; } return null; }
// A tap in a large space takes a sensible part of it, at the tap. A spot that was drawn or is already there is taken whole.
function edTrim(sp, h) { if (sp.fixed || sp.h <= h) return sp; const y = Math.max(sp.y, Math.min(sp.tap ?? sp.y, sp.y + sp.h - h)); return { ...sp, y, h }; }
// n spaces out of one, in reading order, as near the shape of a story as they will go. A last row that is short stretches.
function edSplit(r, n, mw = 2, mh = 3) { const most = Math.max(1, Math.min(n, Math.floor(r.w / mw))), fit = Math.max(1, Math.floor(r.h / mh)); let best = null;
  for (let c = 1; c <= most; c++) { const rows = Math.min(fit, Math.ceil(n / c)), q = Math.abs(Math.log((r.w / c * 1.5) / (r.h / rows) / 1.4)) + (c * rows < n ? 2 : 0); if (!best || q < best.q) best = { c, rows, q }; }
  const out = []; let left = Math.min(n, best.c * best.rows);
  for (let i = 0; i < best.rows && left; i++) { const k = Math.min(best.c, left), y = r.y + Math.round(i * r.h / best.rows), h = r.y + Math.round((i + 1) * r.h / best.rows) - y;
    for (let j = 0; j < k; j++) { const x = r.x + Math.round(j * r.w / k); out.push({ x, y, w: r.x + Math.round((j + 1) * r.w / k) - x, h }); } left -= k; }
  return out; }
function edNewSheet(after) { const P = edPlan(), rows = edSheets(), sh = edSheet(after), at = edFrom(sh) + sh.n; P.blocks.forEach(b => { if (b.p >= at) b.p += 1; }); rows.splice(rows.indexOf(sh) + 1, 0, { id: edId("sh"), t: "article", n: 1, src: [], lay: "custom" }); P.pages += 1; return at; }
// Blocks into a spot, sharing it out. What it has no room for goes on to pages of its own, so nothing is left behind.
function edPlace(sp, list, mw, mh) { edKeep(); const P = edPlan(), ids = [];
  sp = sp || edNextSpot() || { p: edNewSheet(ED.page), x: 0, y: 0, w: 12, h: 24 };
  if (sp.id) { P.blocks = P.blocks.filter(q => q.id !== sp.id); if (ED.sel === sp.id) ED.sel = null; }
  let left = list.slice(), p = sp.p, room = { x: sp.x, y: sp.y, w: sp.w, h: sp.h };
  while (left.length) { const rects = edSplit(room, left.length, mw, mh);
    rects.forEach((q, i) => { const id = edId("b"); ids.push(id); P.blocks.push({ s: "", i: 0, img: false, d: "", z: 0, tone: "", title: "", text: "", ...left[i], id, p, ...q }); });
    left = left.slice(rects.length); if (left.length) { p = edNewSheet(p); room = { x: 0, y: 0, w: 12, h: 24 }; } }
  const sh = edSheet(sp.p); if (!sh.t) sh.t = "article"; if (!sh.lay || sh.lay !== "custom") sh.lay = "custom";
  edPut(); edStage(); edDraw(); return ids; }
function edOver(ids) { if (!ids.length) return; const P = edPlan(), at = edNewSheet(P.pages - 1), rects = edSplit({ x: 0, y: 0, w: 12, h: 24 }, ids.length);
  ids.forEach((id, i) => { const b = P.blocks.find(q => q.id === id); if (b) Object.assign(b, { p: at }, rects[i] || rects[0]); }); }
function edSplitSpot(sp, cols, rows) { edChange(x => { const P = x.plan, w = sp.w / cols, h = sp.h / rows; if (sp.id) P.blocks = P.blocks.filter(q => q.id !== sp.id); if (ED.sel === sp.id) ED.sel = null;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) { const a = sp.x + Math.round(c * w), t = sp.y + Math.round(r * h); P.blocks.push(edSlot(sp.p, a, t, sp.x + Math.round((c + 1) * w) - a, sp.y + Math.round((r + 1) * h) - t)); } edSheet(sp.p).lay = "custom"; }); ED.spot = null; edDraw(); }
const edSpotOf = b => ({ p: b.p, x: b.x, y: b.y, w: b.w, h: b.h, id: b.id, fixed: true });
function edDup(b) { const c = JSON.parse(JSON.stringify(b)); delete c.id; const g = edFree(b.p, b.w, b.h), at = g ? { p: b.p, ...g, w: b.w, h: b.h, fixed: true } : null; ED.settle = null; edPlace(at, [c]); }
function edDrop_(id) { edChange(x => { x.plan.blocks = x.plan.blocks.filter(q => q.id !== id); if (ED.sel === id) { ED.sel = null; ED.story = null; } }); }
/* ----- The tap: a small menu where it landed ----- */
function edMenuOff() { $("#edmenu").hidden = true; }
function edTap(m) { const b = m.id && edPlan().blocks.find(q => q.id === m.id);
  let sp = b ? edSpotOf(b) : m.rect ? { p: m.p, ...m.rect, fixed: true } : edGap(m.p, m.c, m.r); if (!sp) return;
  if (!b && !m.rect) sp.tap = m.r;
  if (ED.tool) { const t = ED.tool; edArm(""); edFlow(t, sp); return; }
  // A block tapped: its own menu (edit it, swap its story, picture, heading, size, align, width, remove); the add
  // menu waits behind Add here. An empty spot opens the add menu straight away.
  if (b && !m.add && b.k !== "slot") return edBlockMenu(b, m, sp);
  edAddMenu(m, sp, b);
}
// Right-click on a page: the editor's own menu, for the block under the pointer and the page it is on.
// A page's stories as headline and event id, for an infographic made from them.
function edPageStories(p) { const seen = new Set(); return edOn(p).flatMap(b => (b.stories || []).map(q => ({ h: q.h || q.label || "", key: q.key || "" }))).filter(q => q.h && !seen.has(q.h) && seen.add(q.h)).slice(0, 60); }
function edPageHeads(p) { return edOn(p).flatMap(b => [edLabel(b), ...((b.stories || []).map(q => q.h || q.label || ""))]).filter(h => h && h.length > 12).slice(0, 60); }
function edPageMenu(m) {
  const b = m.id && edPlan().blocks.find(q => q.id === m.id), f = $("#edframe").getBoundingClientRect(), x = f.left + m.fx * f.width, y = f.top + m.fy * f.height;
  const sp = b ? edSpotOf(b) : edGap(m.p, m.c, m.r), act = a => () => edBlockAct(b, { bm: a });
  const items = [];
  if (b && b.k !== "slot") {
    if (b.id !== ED.sel) { ED.sel = b.id; edSend({ sel: b.id }); }
    items.push({ label: "Edit", run: act("edit") });
    if (ED_SWAPS.has(b.k)) items.push({ label: "Swap story…", run: act("swap") });
    if (["card", "part", "art", "item"].includes(b.k)) items.push({ label: "Picture on or off", run: act("pic") });
    if (b.k === "pic" && (b.v || {}).src) items.push({ label: "Edit picture…", run: () => edPicEdit(b) }, { label: "Credit…", run: async () => { const c = await picCredit((b.v || {}).cr || ""); edChange(() => { b.v = { ...b.v, cr: c }; }); } });
    items.push({ label: "Width", sub: [["Full", 12], ["Half", 6], ["Third", 4], ["Quarter", 3]].map(([t, w]) => ({ label: t, run: () => edBlockAct(b, { bm: "w", v: w }) })) });
    items.push({ label: "Text", sub: [{ label: "Larger", run: () => edBlockAct(b, { bm: "z", d: 1 }) }, { label: "Smaller", run: () => edBlockAct(b, { bm: "z", d: -1 }) }] });
    items.push("-");
  }
  if (sp) items.push({ label: "Add here…", run: () => edAddMenu({ ...m, add: 1 }, sp, b) });
  items.push({ label: "Draw on this page", run: () => edArm("pen") });
  if (edInkOf(m.p)) items.push({ label: "Clear the drawing on this page", run: () => edInkDrop(m.p, edInkOf(m.p).v.s.map((_, i) => i)) });
  items.push({ label: "Add a page", run: edAddPage }, { label: "New infographic page", run: edAddGfxPage });
  items.push("-");
  items.push({ label: "Make an infographic from this page", run: () => edMakeGfx(m.p) });
  items.push({ label: "Make a PROSE issue from this page", run: () => edMakeProse(m.p) });
  if (b && b.k !== "slot") items.push("-", { label: "Remove", danger: true, run: act("del") });
  stMenu(x, y, items);
}
async function edMakeGfx(p) {
  const st = edPageStories(p), stories = st.length ? st : edPageHeads(p).map(h => ({ h, key: "" })); if (!stories.length) return edMsg("This page has no stories to draw from.");
  try { const g = await post("/api/graphics/draft", { stories }); location.hash = "#graphics=" + g.id; } catch (e) { edMsg(e.message); }
}
async function edMakeProse(p) {
  const heads = edPageHeads(p); if (!heads.length) return edMsg("This page has no stories to draw from.");
  let r; try { r = await post("/api/library/pickfor", { heads }); } catch (e) { return edMsg(e.message); }
  if (!(await askData("libsend", { pick: r.pick.join(","), mode: "pdf" }, null, `Build PROSE: ${r.name}`))) return;
  try { await post("/api/library/send", { pick: r.pick, mode: "pdf", layout: "screen" }); edMsg(`Building a PROSE issue on ${r.name}. It opens under PROSE when it is ready.`); } catch (e) { edMsg(e.message); }
}
function edMenuAt(M, m) { const f = $("#edframe").getBoundingClientRect(); M.hidden = false; const x = m.fx * f.width, y = m.fy * f.height;
  M.style.left = Math.max(6, Math.min(f.width - M.offsetWidth - 6, x + 6)) + "px"; M.style.top = Math.max(6, Math.min(f.height - M.offsetHeight - 6, y + 6)) + "px"; }
const ED_SWAPS = new Set(["card", "art"]);
function edBlockMenu(b, m, sp) {
  const M = $("#edmenu"), L = ED.studio.layouts, o = b.o || {}, v = b.v || {}; ED.mspot = sp; ED.mtap = m;
  if (ED.sel !== b.id) { ED.sel = b.id; edSend({ sel: b.id }); }
  const pic = b.k === "card" ? (v.ip || "top") !== "none" : b.k === "part" || b.k === "art" || b.k === "item" ? !!b.img : null;
  const head = b.k === "part" ? o.head !== false : null, align = b.k === "part" ? o.align || "" : null;
  const sizes = Object.keys(L.plan_sizes).map(Number).filter(n => n), z = b.z || 0;
  const name = b.k === "card" ? (v.h || (v.snap || {}).h || L.card_types[v.ct] || "Card") : b.title || b.label || "Block";
  M.innerHTML = `<div class="edmh">${esc(String(name).slice(0, 60))}</div>
    <div class="edmrow"><button type="button" data-bm="edit">${edIco("text")}<span>Edit</span></button>${ED_SWAPS.has(b.k) ? `<button type="button" data-bm="swap">${edIco("article")}<span>Swap story</span></button>` : ""}<button type="button" data-bm="move"><span>Move</span></button></div>
    <div class="edmrow">${pic == null ? "" : `<button type="button" data-bm="pic" aria-pressed="${pic}">${edIco("image")}<span>Picture ${pic ? "on" : "off"}</span></button>`}${head == null ? "" : `<button type="button" data-bm="head" aria-pressed="${head}"><span>Heading ${head ? "on" : "off"}</span></button>`}</div>
    <div class="edmrow"><span class="edml">Text</span><button type="button" data-bm="z" data-d="-1" aria-label="Smaller text">A−</button><button type="button" data-bm="z" data-d="1" aria-label="Larger text">A+</button><span class="small muted">${z ? z + "%" : "fit"}</span></div>
    ${align == null ? "" : `<div class="edmrow"><span class="edml">Align</span>${Object.entries(L.look_fields.aligns || { "": "Fill" }).map(([k, t]) => `<button type="button" data-bm="al" data-v="${k}"${align === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>`}
    <div class="edmrow"><span class="edml">Width</span>${[["Full", 12], ["½", 6], ["⅓", 4], ["¼", 3]].map(([t, w]) => `<button type="button" data-bm="w" data-v="${w}"${b.w === w ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
    <div class="edmrow"><button type="button" data-bm="add">Add here…</button><button type="button" data-bm="del" class="danger">Remove</button></div>`;
  edMenuAt(M, m);
}
function edBlockAct(b, D) {
  const L = ED.studio.layouts, a = D.bm;
  if (a === "add") { edAddMenu(ED.mtap || { fx: .5, fy: .5 }, ED.mspot || edSpotOf(b), b); return; }
  edMenuOff();
  if (a === "edit") { ED.sel = b.id; edSend({ sel: b.id, edit: ["card", "text"].includes(b.k) ? b.id : undefined }); edDraw(); return; }
  if (a === "move") { edDraw(); return; }
  if (a === "swap") return edSwapStory(b);
  if (a === "del") return edDrop_(b.id);
  ED.settle = b.id;
  edChange(() => {
    if (a === "pic") { if (b.k === "card") { const on = (b.v.ip || "top") === "none"; b.v = { ...b.v, ip: on ? "top" : "none", is: b.v.is || 33 }; b.img = on; } else b.img = !b.img; }
    else if (a === "head") b.o = { ...(b.o || {}), head: (b.o || {}).head === false };
    else if (a === "al") b.o = { ...(b.o || {}), align: D.v };
    else if (a === "w") { const w = +D.v; b.w = w; b.x = Math.min(b.x, 12 - w); }
    else if (a === "z") { const sizes = Object.keys(L.plan_sizes).map(Number).filter(n => n).sort((p, q) => p - q), cur = b.z || 100;
      const i = sizes.findIndex(n => n >= cur); const j = Math.max(0, Math.min(sizes.length - 1, (i < 0 ? sizes.length - 1 : i) + +D.d)); b.z = sizes[j]; }
  });
}
function edAddMenu(m, sp, b) {
  const f = $("#edframe").getBoundingClientRect(), M = $("#edmenu"), name = ED.last ? edSrcName(ED.last) : ""; ED.mspot = sp;
  M.innerHTML = `${name ? `<button type="button" data-go="more">${edIco("article")}<span>More from ${esc(name)}</span></button>` : ""}${[["article", "Article"], ["source", "Story list"], ["text", "Text"], ["image", "Photos"], ["blocks", "Elements"], ["gfx", "Infographic page"], ["layout", "Spots"]].map(([k, t]) => `<button type="button" data-go="${k}">${edIco(k)}<span>${t}</span></button>`).join("")}
    ${b ? `<div class="edmsplit">${[[2, 1, "2 across"], [1, 2, "2 down"], [3, 1, "3 across"], [2, 2, "4 squares"]].map(([c, r, t]) => `<button type="button" data-splitc="${c}" data-splitr="${r}" title="${t}" aria-label="${t}">${edMini(edSplit({ x: 0, y: 0, w: 12, h: 24 }, c * r, 1, 1).map(q => [q.x, q.y, q.w, q.h]))}</button>`).join("")}</div><button type="button" data-go="drop">Remove this spot</button>` : ""}`;
  M.hidden = false; const x = m.fx * f.width, y = m.fy * f.height; M.style.left = Math.max(6, Math.min(f.width - M.offsetWidth - 6, x + 6)) + "px"; M.style.top = Math.max(6, Math.min(f.height - M.offsetHeight - 6, y + 6)) + "px"; }
function edArm(t) { ED.tool = t; edSend({ tool: t, ink: inkIsTool(t) ? inkStyle(t) : undefined }); edRail(); edInkBar(); edChrome(); }
// Draw: the pen stays in hand stroke after stroke (Esc, V or Done gives the pointer back). A page's strokes are one
// drawing block over the whole page, printed over everything on it.
function edInkBar() { const el = $("#edinkbar"); if (!el) return; el.hidden = !inkIsTool(ED.tool); if (!el.hidden) inkBar(el, ED.tool, t => edArm(t)); }
const edInkOf = p => edPlan().blocks.find(b => b.k === "ink" && b.p === p);
function edInkAdd(p, st) { edKeep(); let b = edInkOf(p);
  if (!b) edPlan().blocks.push(b = { id: edId("b"), k: "ink", s: "", i: 0, p, x: 0, y: 0, w: 12, h: 24, img: false, d: "", z: 0, tone: "", title: "", text: "", a: "", o: {}, v: { s: [] }, src: "", r: 0 });
  b.v = b.v || {}; b.v.s = [...(b.v.s || []), st].slice(-400); ED.drawn[b.id] = edSig(b); edStage(); }
function edInkDrop(p, idx) { const b = edInkOf(p); if (!b) return; edKeep(); const gone = new Set(idx); b.v.s = (b.v.s || []).filter((_, i) => !gone.has(i));
  if (!b.v.s.length) edPlan().blocks.splice(edPlan().blocks.indexOf(b), 1); else ED.drawn[b.id] = edSig(b); edStage(); }
const edCatP = from => (ED.cat[from] && !ED.cat[from].wait ? Promise.resolve(ED.cat[from]) : ED.host.fetch(`catalog&src=${encodeURIComponent(from)}`).then(b => b.text()).then(t => (ED.cat[from] = JSON.parse(t))));
function edExtras() { const L = ED.studio.layouts, desk = edEls({ s: "desk" }), X = edElexEls(); return [{ key: "summary", label: L.source_extra.summary, tabs: edEls({ s: "summary" }) }, ...(desk[0].items.length ? [{ key: "desk", label: L.source_extra.desk, tabs: desk }] : []), ...(X ? [{ key: "elex", label: L.source_extra.elex || "Election results", tabs: X }] : []), ...(ED.studio.cal ? [{ key: "cal", label: L.source_extra.cal || "Coming up", tabs: edCalEls() }] : []), ...(ED.studio.dep ? [{ key: "dep", label: L.source_extra.dep || "Deployments", tabs: edDepEls() }] : []), ...(ED.studio.com ? [{ key: "com", label: L.source_extra.com || "Commands", tabs: edComEls() }] : []), ...((ED.studio.bal || {}).on ? [{ key: "bal", label: L.source_extra.bal || "Military balance", tabs: edBalEls() }] : []), ...(ED.studio.boards || []).map(B => ({ key: "bd:" + B.owner, label: `${L.source_extra.board || "Cork board"} · ${B.name}`, tabs: edBoardEls(B.owner) })), ...(ED.studio.reports || []).map(R => ({ key: "rp:" + R.id, label: `${L.source_extra.rep || "Report"} · ${R.title}`, tabs: edReportEls(R.id) })), ...(ED.studio.profiles || []).map(P => ({ key: "pf:" + P.owner, label: `${P.kind === "Story trace" ? "Story trace" : L.source_extra.prof || "Profile"} · ${P.name}`, tabs: edProfEls(P.owner) }))]; }
const edReport = id => (ED.studio.reports || []).find(R => R.id === id);
const edReportEls = id => [{ key: "rp_all", label: "Whole report", items: [] }, ...((edReport(id) || {}).parts || []).map(p => ({ key: "rp_p:" + p.key, label: p.title, items: [] }))];
const edProf = o => (ED.studio.profiles || []).find(P => P.owner === o);
const edProfEls = o => ((edProf(o) || {}).parts || []).map(p => ({ key: "pf_p:" + p.key, label: p.title, items: [] }));
// A part placed before it was ever looked for: the popup, then the profile's own job. The block fills once it is done.
async function edProfNeed(o) { if (!o || o.k !== "prof") return; const v = o.v, P = edProf(v.owner), p = P && P.parts.find(q => q.key === v.part), n = p && p.need; if (!n) return;
  const id = v.owner.slice(2); if (!await askData(n.what, { id }, null, "Look")) return;
  try { await post(n.job === "refresh" ? `/api/entity/refresh?id=${encodeURIComponent(id)}` : `/api/entity/job?id=${encodeURIComponent(id)}&kind=${n.job}`, {}); P.parts.filter(q => q.need && q.need.job === n.job).forEach(q => { q.need = null; }); toast("Looking it up"); } catch (e) { toast(e.message); } }
const edBoard = o => (ED.studio.boards || []).find(B => B.owner === o);
const edBoardEls = o => [{ key: "bd_board", label: "Whole board", items: [] }, ...((edBoard(o) || {}).frames || []).map(f => ({ key: "bd_f:" + f.id, label: f.title, items: [] })), { key: "bd_items", label: "Item list", items: [] }];
// The military balance: a tab for each theater and area command; a country is picked in the element's own settings.
const edBalEls = () => Object.entries((ED.studio.bal || {}).scopes || {}).filter(([k]) => !k.startsWith("k:")).map(([k, l]) => ({ key: "bal_" + k, label: l, items: [] }));
const edComEls = () => ((ED.studio.com || {}).commands || []).map(c => ({ key: "com_" + c.id, label: c.short, items: [] }));
const edDepEls = () => [["both", "Map and table"], ["map", "Map"], ["table", "Table"]].map(([k, l]) => ({ key: "dep_" + k, label: l, items: [] }));
const edCalEls = () => Object.entries((ED.studio.cal || {}).pages || {}).map(([k, n]) => ({ key: "cal_" + k, label: n, items: [] }));
// The election results: each state's races to pick, and a map of each office.
function edElexEls() { const X = ED.studio.elex; if (!X) return null;
  return [{ key: "part", label: "State results", items: X.states.map(x => ({ key: "elex:" + x.st, st: x.st, label: x.name, level: "", t: x.races.map(r => `${r.t}: ${r.lead || r.call}`).join(" · "), m: x.races.map(r => r.call).filter((c, i, a) => a.indexOf(c) === i).slice(0, 2).join(" · "), by: "AP" })) },
    ...Object.entries(X.offices).map(([o, n]) => ({ key: "vote_" + o, label: `${n} map`, items: [] }))]; }
const edPicks = () => ({ cat: edCatP, froms: edFromAll(), extra: edExtras(), as: ED.studio.layouts.card_types, placed: new Set(edPlan().blocks.map(b => (b.v || {}).key || b.a).filter(Boolean)) });
async function edFlow(kind, sp) { edMenuOff(); sp = sp || edNextSpot() || null;
  if (kind === "drop") return edDrop_(sp.id);
  if (kind === "text") { const ids = edPlace(sp && edTrim(sp, 6), [{ k: "text", title: "", text: "", v: { st: "body" } }]); ED.sel = ids[0]; edSend({ sel: ids[0], edit: ids[0] }); edDraw(); return; }
  if (kind === "image") return edPicPick(sp);
  if (kind === "gfx") return edAddGfxPage();
  if (kind === "layout") { ED.spot = sp; ED.tab = "Page"; ED.sub.Page = "Spots"; edDraw(); return; }
  if (kind === "blocks") { ED.spot = sp; ED.tab = "Elements"; ED.sub.Elements = "Sections"; edDraw(); return; }
  const r = await storyPick({ ...edPicks(), mode: kind === "source" ? "source" : "article", x: kind === "more" ? ED.last : null, as0: ED.as }); if (!r) return;
  ED.last = r.x; if (r.as) ED.as = r.as;
  if (r.items) { edPutStories(r, sp); (r.more || []).forEach(m => edPutStories(m, null)); } else edPutSource(r, sp); }
function edPieces(x, it, i) { return ["image", "article", "stats"].map(ct => { const c = edCardOf(x, it, i, ct); if (ct === "article") Object.assign(c.v, { ip: "none", off: ["stats"], is: 33 }); return c; }); }
function edPutStories(r, sp) { if (r.x.s === "elex") { const st = r.items.map(it => it.st); return edPlace(sp, ["S", "G", "H"].filter(o => ED.studio.elex.states.some(x => st.includes(x.st) && x.races.some(q => q.o === o))).map(o => ({ k: "vote", v: { o, show: "results", view: "seats", st } }))); }
  const x = r.x, parts = r.as === "parts", list = r.items.flatMap(it => x.s === "desk" ? [{ k: "art", a: it.key, img: true }] : parts ? edPieces(x, it, it.i) : [edCardOf(x, it, it.i, r.as)]);
  sp = sp || edNextSpot(); if (sp && list.length === 1 && !sp.fixed) { sp = edTrim(sp, 12); if (sp.w > 6) sp = { ...sp, w: 6 }; } edPlace(sp, list); }
function edPutSource(r, sp) { const x = r.x, o = edElBlock(x, r.el); if (!o) return; edProfNeed(o);
  const again = edPlan().blocks.some(q => q.k === "part" && q.s === x.s && (q.src || "") === (x.from || ""));
  if (o.k === "part" && again) o.o = { ...o.o, skip: true }; edPlace(sp, [o]); }
// Every story of a section block on a card of its own, in the block's place and on pages after it if they need them.
async function edBreak(b) { const x = { s: b.s, from: b.src || "" }, tab = ((await edCatP(x.from)).sections || []).find(t => t.key === x.s), items = ((tab || {}).tabs || []).find(t => t.key === "part")?.items || [], o = b.o || {};
  const keys = edRows(b), rows = (b.stories || []).length ? b.stories.map(q => q.key).filter(k => keys.includes(k)) : keys; if (!rows.length) return;
  const list = rows.map(k => { const at = items.findIndex(q => q.key === k), c = edCardOf(x, items[at] || { key: k, label: k }, Math.max(0, at), "article"); Object.assign(c.v, { ip: b.img ? "left" : "none", is: 33, len: "short" }); return c; });
  const sp = edSpotOf(b); ED.sel = null; ED.story = null; edPlace(sp, list, 4, 6); }
function edStoryPieces(b) { const sp = edSpotOf(b), v = b.v || {}, x = { s: b.s, from: b.src || "" }, it = { key: v.key, label: (v.snap || {}).h, ...(v.snap || {}), t: (v.snap || {}).t, u: (v.snap || {}).u, by: (v.snap || {}).by, level: (v.snap || {}).lv, m: (v.snap || {}).m }; ED.sel = null; edPlace(sp, edPieces(x, it, b.i), 2, 2); }
async function edSwapStory(b) { const r = await storyPick({ ...edPicks(), mode: "article", one: true, x: b.s ? { s: b.s, from: b.src || "" } : ED.last }); if (!r || !r.items[0]) return; const n = edCardOf(r.x, r.items[0], r.items[0].i, (b.v || {}).ct || "article");
  edChange(() => { Object.assign(b, { s: n.s, src: n.src, i: n.i }); b.v = { ...b.v, key: n.v.key, snap: n.v.snap, h: "", t: "", u: "" }; }); ED.last = r.x; }
// A text block's own type as inline style, the same as the page prints it.
const ED_FONTS = { serif: "'Liberation Serif','DejaVu Serif',Georgia,serif", sans: "'Liberation Sans','DejaVu Sans',Arial,sans-serif", mono: "'DejaVu Sans Mono','Liberation Mono',monospace" };
const edTextCss = v => [v.al ? `text-align:${v.al}` : "", ED_FONTS[v.ff] ? `--tf:${ED_FONTS[v.ff]}` : "", v.b ? "--tw:700" : "", v.it ? "--ts:italic" : "", v.c ? `color:${v.c}` : "", v.f ? `background:${v.f}` : ""].filter(Boolean).join(";");
// What a block shows until Update editorial draws it.
function edStand(b) { const v = b.v || {}, q = v.snap || {}, cut = (t, n) => t.length > n ? t.slice(0, n).trim() + "…" : t;
  if (b.k === "text") return `<div class="edt${v.st ? " plain" : ""}"${v.st ? ` data-st="${v.st}"` : ""} style="${esc(edTextCss(v))}">${b.title ? `<h3>${esc(b.title)}</h3>` : ""}<p>${esc(b.text || "")}</p></div>`;
  if (b.k === "pic") return v.src ? `<figure class="bpic"><img${v.fit === "contain" ? ' class="ct"' : ""} src="${esc(v.src)}" alt=""></figure>` : esc(edLabel(b));
  if (b.k !== "card") return esc(edLabel(b));
  const h = v.h || q.h || "", t = v.t || q.t || "", ct = v.ct, ph = v.src ? `<img class="pic" src="${esc(v.src)}" alt="">` : `<span class="pic ph"></span>`, by = [q.by, q.m].filter(Boolean)[1] || q.by || "";
  if (ct === "image") return `<figure class="bpic">${v.src ? `<img class="pc" src="${esc(v.src)}" alt="">` : `<span class="pic ph" style="height:100%"></span>`}</figure>`;
  if (ct === "headline") return `<div class="cd cdh"><h3>${esc(h)}</h3></div>`;
  if (ct === "text") return `<div class="cd"><p>${esc(t)}</p></div>`;
  if (ct !== "article") return `<div class="cd cdt"><p>${esc(h || edLabel(b))}</p></div>`;
  const off = v.off || [], ln = { none: 0, line: 90, short: 190, long: 520 }[v.len], words = v.t ? t : off.includes("text") || ln === 0 ? "" : cut(t, ln ?? 1500), spot = v.ip || "top";
  const head = (off.includes("head") ? "" : `<h3>${esc(h)}</h3>`) + (by && !off.includes("meta") ? `<p class="by">${esc(by)}</p>` : ""), body = `<div class="cdb">${v.hf ? "" : head}${words ? `<p>${esc(words)}</p>` : ""}</div>`;
  return spot === "none" ? `<div class="cd art">${v.hf ? head : ""}${body}</div>` : `<div class="cd art cdg" data-ip="${spot}" style="--is:${v.is || 33}">${v.hf ? head : ""}${ph}${body}</div>`; }
function edSig(b) { const { p, x, y, w, h, label, key, count, event, has_img, stories, r, ...rest } = b; return JSON.stringify(rest); }
/* ----- The story picker: a source, then what is in it ----- */
const PK = { o: null, ok: null, step: "src", from: "", x: null, cat: null, sel: new Map(), q: "", off: [], at: 0, sat: 0, as: "article" };
// The picker opens on stories: those of the source and section picked last (kept per tool in this browser), or the first
// section with stories. Chips across the top switch source and section; "All" opens every source with search.
const pkMemo = (o, x) => { const k = "pqpk:" + (o.memo || "ed"); try { if (x) localStorage.setItem(k, JSON.stringify({ s: x.s, from: x.from || "" })); else return JSON.parse(localStorage.getItem(k) || "null"); } catch (_) {} return null; };
// Picking stories or a source: the browser, its folders the places an editorial reads from (this dossier first, the
// whole picture, modules, scopes, other dossiers, each opened when picked), the sources as a group, stories by date.
async function storyPick(o) {
  const froms = o.froms && Object.keys(o.froms).length ? Object.entries(o.froms) : [[o.from || "", "Here"]];
  const lvName = l => l ? l[0] + l.slice(1).toLowerCase() : "";
  const load = async f => {
    const c = await o.cat(f), secs = [...((c || {}).sections || []), ...(f === froms[0][0] ? o.extra || [] : [])], src = (o.froms || {})[f] || "", out = [];
    for (const s of secs) {
      if (o.mode === "source") { (s.tabs || []).forEach(t => out.push({ id: `${f}|${s.key}|${t.key}`, title: (s.tabs || []).length > 1 ? `${s.label}: ${t.label}` : s.label,
        sub: [src, (t.items || []).length ? `${n(t.items.length)} items` : ""].filter(Boolean).join(" · "), tags: { Source: s.label }, data: { x: { s: s.key, from: f }, el: t.key } })); continue; }
      const t = (s.tabs || []).find(q => ["part", "art"].includes(q.key)); if (!t) continue;
      (t.items || []).forEach((it, i) => { if (o.levels && it.level && !o.levels.includes(it.level)) return;
        out.push({ id: `${f}|${s.key}|${it.key}`, title: it.label || "Untitled", sub: [it.by, it.m].filter(Boolean).join(" · "), ts: it.ts || 0,
          tags: { Source: s.label, Level: lvName(it.level) }, thumb: it.u ? `/api/pic?held=1&id=${encodeURIComponent(it.key || "")}&u=${encodeURIComponent(it.u)}` : "",
          data: { x: { s: s.key, from: f }, el: t.key, it: { ...it, i } } }); });
    }
    return out;
  };
  const last = !o.x && o.mode !== "source" ? pkMemo(o) : null, start = o.x ? o.x.from || "" : last && froms.some(f => f[0] === last.from) ? last.from : froms[0][0];
  const pick = await browse({ title: o.mode === "source" ? "Add a source" : o.one ? "Pick a story" : "Add stories", multi: !o.one && o.mode !== "source", group: "Source",
    action: o.mode === "source" ? "Add" : o.one ? "Use" : "Put here", items: [], lazy: { label: "From", folders: froms, first: start, load } });
  if (!pick || !pick.length) return null;
  const r = { x: pick[0].data.x, el: pick[0].data.el, as: o.as0 || "article" };
  pkMemo(o, r.x);
  if (o.mode === "source") return r;
  // Stories from several sources: the first source's go in the place asked for, the others after it.
  const by = new Map(); pick.forEach(q => { const k = q.data.x.from + "|" + q.data.x.s; if (!by.has(k)) by.set(k, { x: q.data.x, el: q.data.el, items: [], as: r.as }); by.get(k).items.push(q.data.it); });
  const groups = [...by.values()];
  return Object.assign(groups[0], { more: groups.slice(1) });
}
function pkClose(r) { const ok = PK.ok; PK.ok = null; if (r && r.x && PK.o) pkMemo(PK.o, r.x); if ($("#pickdlg").open) $("#pickdlg").close(); if (ok) ok(r || null); }
// The rows of chips over a source's stories: where it comes from, then its sections.
function pkChips() { const O = PK.o, fb = (PK.from || "").split("?")[0], cur = (PK.x || {}).s;
  const froms = O.froms && Object.keys(O.froms).length > 1 ? `<div class="pkchiprow" role="group" aria-label="From">${Object.entries(O.froms).map(([k, l]) => `<button type="button" data-pkfromc="${esc(k)}"${k === fb ? ' class="on"' : ""}>${esc(l)}</button>`).join("")}</div>` : "";
  const secs = `<div class="pkchiprow" role="group" aria-label="Sections"><button type="button" data-pkback="1">All</button>${pkSecs().filter(s => (s.tabs || []).some(t => (t.items || []).length)).map(s => `<button type="button" data-pksrc="${esc(s.key)}"${s.key === cur ? ' class="on"' : ""}>${esc(pkName(s))}</button>`).join("")}</div>`;
  return froms + secs; }
async function pkLoad() { PK.cat = null; pkDraw(); const from = PK.from; try { const c = await PK.o.cat(from); if (from === PK.from) { PK.cat = c; pkDraw(); } } catch (e) { PK.cat = { sections: [], err: e.message }; pkDraw(); } }
const pkSecs = () => [...((PK.cat || {}).sections || []), ...(PK.o.extra || [])], pkSec = () => pkSecs().find(s => s.key === (PK.x || {}).s), pkName = s => s.label;
const pkLists = s => (s.tabs || []).filter(t => ["part", "art"].includes(t.key));
function pkItems() { const s = pkSec(), t = s && pkLists(s)[0], q = PK.q.trim().toLowerCase(); return !t ? [] : t.items.map((it, i) => ({ ...it, i })).filter(it => !(it.level && PK.off.includes(it.level)) && (!q || `${it.label} ${it.t || ""} ${it.m || ""} ${it.by || ""}`.toLowerCase().includes(q))); }
function pkList() { const rows = pkItems(), placed = PK.o.placed || new Set(), L = $("#pkl"), top = L.scrollTop, dock = PK.o.dock;
  L.innerHTML = rows.map(it => `<div class="pkrow" data-pkrow="${esc(it.key)}"><label class="pkck"><input type="${PK.o.one ? "radio" : "checkbox"}" name="pkit" data-pkit="${esc(it.key)}"${PK.sel.has(it.key) ? " checked" : ""} aria-label="Pick ${esc(it.label)}"></label><span class="pkth">${picU(it.key, it.u, "")}<span class="dot ${esc(it.level)}"></span></span><span class="pkt"><b>${esc(it.label)}</b>${dock ? "" : `<small>${esc([it.by, it.m].filter(Boolean).join(" · "))}</small>${it.t ? `<small class="pks">${esc(it.t.slice(0, 150))}</small>` : ""}`}</span>${placed.has(it.key) ? `<small class="pkon">Placed</small>` : ""}${dock && ED.s && PK.o.mode === "article" ? `<button type="button" class="pkfeat" data-pkfeat="${esc(it.key)}" aria-pressed="${(ED.s.feature || {}).key === it.key}" title="Front-page feature" aria-label="Front-page feature: ${esc(it.label)}">★</button>` : ""}${dock ? `<button type="button" data-pkadd="${esc(it.key)}" aria-label="Add ${esc(it.label)}">+</button>` : ""}</div>`).join("") || `<p class="small muted">No stories</p>`;
  L.scrollTop = top; pkFoot(); }
function pkFoot() { const g = $("#pkgo"); if (g) { const n = PK.sel.size; g.disabled = !n; g.textContent = n ? `Put ${n} here` : "Put here"; } const a = $("#pkall"); if (a) { const rows = pkItems(); a.textContent = rows.length && rows.every(q => PK.sel.has(q.key)) ? "Pick none" : `Pick all ${rows.length}`; } }
function pkDraw() { const O = PK.o, B = O.dock ? $("#edpanel") : $("#pickb"), close = O.dock ? "" : `<button type="button" class="ghost" data-pkx="1" aria-label="Close">✕</button>`; let h = "";
  if (!PK.cat) { B.innerHTML = `<div class="pkh"><h2 class="small">Sources</h2><span class="spacer"></span>${close}</div>${loaderHtml()}`; return; }
  B.classList.toggle("pkdock", !!O.dock); const [fb, fq] = (PK.from || "").split("?"), pq = new URLSearchParams(fq || ""), PF = ED.studio && ED.studio.pol_filters;
  const pol = fb === "m:politics" && PF ? `<div class="form edf pkpol">${[["d", "Desk"], ["w", "Where"], ["k", "Kind"], ["t", "Subject"]].map(([k, l]) => `<label>${l}<select data-pkpol="${k}">${edOpt({ "": "Any", ...PF[k] }, pq.get(k) || "")}</select></label>`).join("")}</div>` : "";
  const spread = /^[wgc]:/.test(fb || "") ? `<div class="row"><button type="button" class="small" data-pkspread="spread">Make a spread</button><button type="button" class="small" data-pkspread="expose">Make an exposé</button><button type="button" class="small" data-write="${esc((fb || "").split("?")[0])}">Write a spread</button></div>` : "";
  const from = O.froms && PK.step === "src" ? `<div class="form edf"><label>From<select data-pkfrom="1">${edOpt(O.froms, fb)}</select></label></div>${pol}${spread}` : "";
  if (PK.step === "first" && O.dock && O.mode !== "source") PK.step = "src";
  if (PK.step === "first") { const s0 = pkSecs().find(s => pkLists(s).some(t => (t.items || []).length)); if (s0) { PK.x = { s: s0.key, from: PK.from }; PK.step = "arts"; } else PK.step = "src"; }
  if (PK.step === "src") { const secs = pkSecs();
    h = `<div class="pkh"><h2>${O.mode === "source" ? "Add a story list" : "Find a story"}</h2><span class="spacer"></span>${close}</div>${from}${O.mode === "source" ? "" : `<div class="pkbar"><input type="search" id="pkq0" value="${esc(PK.q)}" placeholder="Search every story" aria-label="Search every story"></div><div id="pkfind" class="pkl"${PK.q.trim() ? "" : " hidden"}></div>`}<div class="pkgrid"${PK.q.trim() && O.mode !== "source" ? " hidden" : ""}>${secs.map(s => { const t = (s.tabs || []).find(q => (q.items || []).length); return `<button type="button" data-pksrc="${esc(s.key)}"><b>${esc(pkName(s))}</b>${t ? `<small>${t.items.length}</small>` : ""}</button>`; }).join("") || `<p class="small muted">Nothing here yet</p>`}</div>
      ${PK.cat.err ? `<p class="small err">${esc(PK.cat.err)}</p>` : ""}`; }
  if (PK.step === "els") { const s = pkSec(); h = `<div class="pkh"><button type="button" data-pkback="1">Back</button><h2>${esc(pkName(s))}</h2><span class="spacer"></span>${close}</div><div class="pkgrid">${(s.tabs || []).map(t => `<button type="button" data-pkel="${esc(t.key)}"><b>${esc(t.label)}</b>${(t.items || []).length ? `<small>${t.items.length}</small>` : ""}</button>`).join("")}</div>`; }
  if (PK.step === "arts") { const s = pkSec(), lv = O.levels || ED.studio.layouts.levels; if (!s) { PK.x = null; PK.step = "first"; return pkDraw(); }
    h = `<div class="pkh"><h2>${esc(pkName(s))}</h2><span class="spacer"></span>${close}</div>${pkChips()}${pol}${O.dock && !O.one ? `<div class="row"><button type="button" class="small" data-pkwhole="1">Put the whole ${esc(pkName(s))} list here</button><span class="small muted">fills itself with each brief</span></div>` : ""}
      <div class="pkbar"><input type="search" id="pkq" value="${esc(PK.q)}" placeholder="Search" aria-label="Search stories"><span class="pkchips">${lv.map(k => `<button type="button" data-pklv="${k}"${PK.off.includes(k) ? "" : ' class="on"'}>${esc(k[0] + k.slice(1).toLowerCase())}</button>`).join("")}</span></div>
      <div id="pkl" class="pkl"></div><div class="edfoot pkf">${O.one ? "" : `<button type="button" id="pkall"></button>${O.as ? `<label class="small">As <select data-pkas="1">${edOpt({ ...O.as, ...(PK.x.s === "desk" ? {} : { parts: "Image, text and stats apart" }) }, PK.as)}</select></label>` : ""}`}<span class="spacer"></span>${O.dock ? "" : `<button type="button" data-pkx="1">Cancel</button>`}<button type="button" class="primary" id="pkgo" disabled>Put here</button></div>`; }
  const was = $("#pkl") ? $("#pkl").scrollTop : 0; B.innerHTML = h; if (PK.step === "arts") { pkList(); $("#pkl").scrollTop = was; } if (PK.step === "src") pkFind(); }
// Stories from every section of the source at once, matching the words: a pick opens its section with it ticked.
function pkFind() { const L = $("#pkfind"), G = L && L.nextElementSibling; if (!L) return; const q = PK.q.trim().toLowerCase(); L.hidden = !q; if (G) G.hidden = !!q; if (!q) return;
  const rows = pkSecs().flatMap(s => (pkLists(s)[0] || { items: [] }).items.map((it, i) => ({ ...it, i, sec: s }))).filter(it => `${it.label} ${it.t || ""} ${it.m || ""} ${it.by || ""}`.toLowerCase().includes(q)).slice(0, 60);
  L.innerHTML = rows.map(it => `<div class="pkfrow"><button type="button" class="pkrow" data-pkput="${esc(it.sec.key)}" data-pkfit="${esc(it.key)}"><span class="pkth">${picU(it.key, it.u, "")}<span class="dot ${esc(it.level)}"></span></span><span class="pkt"><b>${esc(it.label)}</b><small>${esc([pkName(it.sec), it.by].filter(Boolean).join(" · "))}</small></span></button><button type="button" class="small ghost" data-pkfind="${esc(it.sec.key)}" data-pkfit="${esc(it.key)}">Its list</button></div>`).join("") || `<p class="small muted">No stories</p>`; }
function pkBind() { $("#pickdlg").oncancel = e => { e.preventDefault(); pkClose(null); }; [$("#pickb"), $("#edpanel")].forEach(pkHook); pkDrag(); }
const pkDone = r => { if (PK.o.dock) edDockPut(r); else pkClose(r); };
// A story dragged out of the panel lands where it is let go. The frame is covered while it moves, so the page keeps the pointer.
function pkDrag() { const F = $("#edfly2"), C_ = $("#edcatch"); let D = null;
  $("#edpanel").addEventListener("pointerdown", e => { const r = e.target.closest(".pkrow"); if (e.pointerType === "touch" || !r || e.target.closest("input, button") || !PK.o || !PK.o.dock) return; D = { key: r.dataset.pkrow, x: e.clientX, y: e.clientY, on: false }; });
  addEventListener("pointermove", e => { if (!D) return; if (!D.on) { if (Math.abs(e.clientX - D.x) + Math.abs(e.clientY - D.y) < 7) return; D.on = true; const it = pkItems().find(q => q.key === D.key), many = PK.sel.has(D.key) && PK.sel.size > 1; D.items = many ? [...PK.sel.values()] : [it]; F.textContent = many ? `${PK.sel.size} stories` : it.label; F.hidden = false; C_.hidden = false; document.body.style.userSelect = "none"; }
    F.style.left = e.clientX + 12 + "px"; F.style.top = e.clientY + 12 + "px"; });
  addEventListener("pointerup", e => { const d = D; D = null; if (!d || !d.on) return; F.hidden = true; C_.hidden = true; document.body.style.userSelect = ""; const f = $("#edframe").getBoundingClientRect(); if (e.clientX < f.left || e.clientX > f.right || e.clientY < f.top || e.clientY > f.bottom) return; ED.drag_ = { x: PK.x, el: pkLists(pkSec())[0].key, items: d.items, as: PK.as }; edSend({ drop: { fx: (e.clientX - f.left) / f.width, fy: (e.clientY - f.top) / f.height } }); e.preventDefault(); });
  $("#edpanel").addEventListener("click", e => { if (e.target.closest(".pkrow") && !e.target.closest("input, button") && PK.o && PK.o.dock) e.preventDefault(); }, true); }
function pkHook(B) {
  B.addEventListener("click", e => { const row = e.target.closest("div.pkrow");
    if (row && !e.target.closest("input, label, button") && PK.o && (!PK.o.dock || edPhone()) && PK.step === "arts") { const it = pkItems().find(q => q.key === row.dataset.pkrow); if (it) return pkDone({ x: PK.x, el: pkLists(pkSec())[0].key, items: [it], as: PK.as }); }
    const t = e.target.closest("button"); if (!t) return; const D = t.dataset, O = PK.o;
    if (D.pkx) return pkClose(null);
    if (D.pkfromc != null) { PK.from = D.pkfromc; PK.sat = 0; PK.sel = new Map(); if (PK.x) PK.x = { ...PK.x, from: PK.from }; if (PK.step !== "arts") PK.step = "first"; return pkLoad(); }
    if (D.pkspread) return mrOpen((PK.from || "").split("?")[0], null, D.pkspread, true);
    if (D.pkfind) { PK.x = { s: D.pkfind, from: PK.from }; const s = pkSec(), it = s && (pkLists(s)[0] || { items: [] }).items.map((q, i) => ({ ...q, i })).find(q => q.key === D.pkfit); PK.step = "arts"; PK.sel = new Map(it ? [[it.key, it]] : []); return pkDraw(); }
    // A search result goes straight in: the spot picked, else the next free one.
    if (D.pkput) { PK.x = { s: D.pkput, from: PK.from }; const s = pkSec(), it = s && (pkLists(s)[0] || { items: [] }).items.map((q, i) => ({ ...q, i })).find(q => q.key === D.pkfit); if (it) return pkDone({ x: PK.x, el: pkLists(s)[0].key, items: [it], as: PK.as }); return; }
    if (D.pkback) { PK.step = "src"; PK.x = null; PK.sel = new Map(); return pkDraw(); }
    // The front-page feature: one story leads the cover, its picture and headline, for the next issue; a second tap takes it off.
    if (D.pkfeat) { e.preventDefault(); const on = (ED.s.feature || {}).key === D.pkfeat; edChange(x => { if (on) delete x.feature; else x.feature = { key: D.pkfeat, at: Date.now() / 1000 }; }); return pkList(); }
    if (D.pkadd) { e.preventDefault(); const it = pkItems().find(q => q.key === D.pkadd); return pkDone({ x: PK.x, el: pkLists(pkSec())[0].key, items: [it], as: PK.as }); }
    if (D.pklv) { PK.off = PK.off.includes(D.pklv) ? PK.off.filter(k => k !== D.pklv) : [...PK.off, D.pklv]; t.classList.toggle("on", !PK.off.includes(D.pklv)); PK.at = 0; return pkList(); }
    if (D.pksrc) { PK.x = { s: D.pksrc, from: PK.from }; const s = pkSec(); if (O.mode === "source") { if ((s.tabs || []).length > 1) { PK.step = "els"; return pkDraw(); } return pkDone({ x: PK.x, el: s.tabs[0].key }); }
      if (!pkLists(s).length) { PK.step = "els"; return pkDraw(); } PK.step = "arts"; return pkDraw(); }
    if (D.pkel) return pkDone({ x: PK.x, el: D.pkel });
    if (D.pkwhole) { const t = pkLists(pkSec())[0]; if (t) return pkDone({ x: PK.x, el: t.key }); }
    if (t.id === "pkall") { const rows = pkItems(), every = rows.every(q => PK.sel.has(q.key)); rows.forEach(q => { if (every) PK.sel.delete(q.key); else PK.sel.set(q.key, q); }); return pkList(); }
    if (t.id === "pkgo") return pkDone({ x: PK.x, el: pkLists(pkSec())[0].key, items: [...PK.sel.values()], as: PK.as }); });
  B.addEventListener("input", e => { if (e.target.id === "pkq") { PK.q = e.target.value; PK.at = 0; pkList(); } else if (e.target.id === "pkq0") { PK.q = e.target.value; pkFind(); } });
  B.addEventListener("change", e => { const t = e.target, D = t.dataset;
    if (D.pkfrom != null) { PK.from = t.value; PK.sat = 0; pkLoad(); }
    else if (D.pkpol) { const [b0, q0] = PK.from.split("?"), Q = new URLSearchParams(q0 || ""); if (t.value) Q.set(D.pkpol, t.value); else Q.delete(D.pkpol); PK.from = b0 + (Q.toString() ? "?" + Q : ""); PK.sat = 0; pkLoad(); }
    else if (D.pkas) PK.as = t.value;
    else if (D.pkit) { const it = pkItems().find(q => q.key === D.pkit); if (PK.o.one) PK.sel = new Map(); if (t.checked && it) PK.sel.set(D.pkit, it); else PK.sel.delete(D.pkit); pkFoot(); } }); }
/* ----- The tool rail ----- */
const ED_ICONS = { gfx: "M4 20V10M10 20V4M16 20v-7M21 20H3", live: "M3 12h4l3-8 4 16 3-8h4", auto: "M12 3l1.800 5.200L19 10l-5.200 1.800L12 17l-1.800-5.200L5 10l5.200-1.800zM19 16l.8 2.200L22 19l-2.200.8L19 22l-.8-2.200L16 19l2.200-.8z", select: "M6 3l12 10-5.500.8 3.200 6.200-2.400 1.200-3.100-6.300L6 18z", text: "M5 6V4h14v2M12 4v16M9 20h6", image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01", article: "M4 5h16v14H4zM7 9h5M7 12h10M7 15h10M15 8h3v2h-3z", source: "M4 6c0-1.700 3.600-3 8-3s8 1.300 8 3-3.600 3-8 3-8-1.300-8-3zM4 6v12c0 1.700 3.600 3 8 3s8-1.300 8-3V6M4 12c0 1.700 3.600 3 8 3s8-1.300 8-3",
  layout: "M4 4h16v16H4zM4 10h16M10 10v10", blocks: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM16.500 13v7M13 16.500h7", filter: "M4 5h16l-6 8v6l-4-2v-4z", page: "M6 3h9l4 4v14H6zM15 3v4h4", pages: "M8 3h10v14H8zM5 6v15h10", issue: "M4 7h10M18 7h2M4 17h2M10 17h10M14 5v4h4V5zM6 15v4h4v-4z", send: "M3 11l18-8-8 18-2-8z", draw: "M4 20l4-1 11-11-3-3L5 16zM14 6l3 3" };
const edIco = k => `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="${ED_ICONS[k] || ED_ICONS.blocks}" fill="none" stroke="currentColor" stroke-width="1.700" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
// Two groups: what goes on the page, then how the issue is set up. A string starts a group; each tool keeps its
// name on the rail, on its panel and in Find. (Auto layout is under Design, and in Find.)
const ED_TOOLS = ["Add", ["article", "Stories"], ["live", "Live data", "Live data"], ["text", "Text"], ["image", "Photos", "Photos"], ["blocks", "Elements", "Elements"], ["draw", "Draw"],
  "Set up", ["layout", "Design", "Design"], ["pages", "Pages", "Pages"], ["issue", "Issue", "Issue"], ["send", "Send", "Send"]];
function edRail() { const on = t => t[0] === "draw" ? inkIsTool(ED.tool) : t[0] === "text" ? ED.tool === "text" : t[2] ? ED.tab === t[2] : ED.tab === "Library" && PK.o && PK.o.mode === { article: "article", source: "source" }[t[0]]; $("#edrail").innerHTML = ED_TOOLS.map(t => typeof t === "string" ? `<b class="edgrp">${t}</b>` : `<button type="button" data-tool="${t[0]}"${t[2] ? ` data-pane="${t[2]}"` : ""}${on(t) ? ' class="on"' : ""} aria-pressed="${!!on(t)}" title="${t[1]}" aria-label="${t[1]}">${edIco(t[0])}<span>${t[1]}</span></button>`).join(""); }
// Auto: the pages worked out from what is in the brief. They stay worked out afresh for each brief until they are edited.
function edAuto() { edKeep(); const s = ED.s, L = ED.studio.layouts, was = s.plan || {}; if (ED.host.pub) { if ((s.sections || []).length < 2) s.sections = L.presets.smart.sections; } else if (s.preset !== "custom") s.preset = "smart";
  s.plan = { auto: true, notes: was.notes || {}, hide: was.hide || [], by: was.by || {}, cut: was.cut || {}, drop: was.drop || [] }; Object.assign(ED, { dirty: false, sel: null, story: null, smart: true, drawn: {}, view: null, at: 0, page: 0 }); edPut(); edUpdate(); }
const edShape = () => JSON.stringify(edPlan().blocks.map(b => [b.id, b.p, b.x, b.y, b.w, b.h, edSig(b)]));
async function edSavedUse(id) { const x = await post("/api/layouts/get", { id }); edKeep(); const was = ED.s.plan || {}; Object.assign(ED.s, x.layout); if (ED.s.plan) ED.s.plan = { ...ED.s.plan, notes: was.notes || {}, hide: was.hide || [], by: was.by || {}, drop: was.drop || [] }; else ED.s.plan = { auto: true, drop: was.drop || [] }; ED.sel = null; ED.page = 0; ED.smart = false; edPut(); edUpdate(); edDraw(); }
function edDockPut(r, sp) { ED.as = r.as || ED.as; ED.last = r.x; sp = sp || ED.spot || (edBlock() && edBlock().k === "slot" ? edSpotOf(edBlock()) : null); ED.spot = null; if (r.items) edPutStories(r, sp); else edPutSource(r, sp); PK.sel = new Map(); if (PK.step === "arts") pkList(); }
// The controls of what is selected sit along the top, as well as in the panel.
// Every choice is a button on show (no drop-downs): picture place, length, style, alignment; type size steps.
function edCtx() { const C_ = $("#edctx"), b = edBlock(), L = ED.studio.layouts; if (!b) { C_.innerHTML = ""; C_.hidden = true; return; } C_.hidden = false; const v = b.v || {};
  const chips = (k, obj, cur, name) => `<div class="edcg" role="group" aria-label="${name}">${Object.entries(obj).map(([q, t]) => `<button type="button" data-ctx="${k}" data-cv="${esc(q)}" aria-pressed="${String(q) === String(cur)}">${esc(t)}</button>`).join("")}</div>`; let h = "";
  if (b.k === "card" && v.ct === "article") h = chips("ip", L.card_spots, v.ip || "top", "Picture") + chips("len", L.card_lengths, v.len || "short", "Length");
  if (b.k === "text") h = chips("st", L.text_styles, v.st || "", "Style") + chips("ff", L.text_fonts || {}, v.ff || "", "Font")
    + `<div class="edcg" role="group" aria-label="Weight and slant"><button type="button" data-ctxt="b" aria-pressed="${!!v.b}" aria-label="Bold"><b>B</b></button><button type="button" data-ctxt="it" aria-pressed="${!!v.it}" aria-label="Italic"><i>I</i></button></div>`
    + chips("al", L.text_align, v.al || "", "Align")
    + `<div class="edcg" role="group" aria-label="Colours"><label>Colour<input type="color" data-ctx="c" value="${esc(v.c || "#1A1A1A")}"></label><label>Fill<input type="color" data-ctx="f" value="${esc(v.f || "#FFFFFF")}"></label>${v.c || v.f ? `<button type="button" data-ctxt="nocol">No colour</button>` : ""}</div>`;
  if (b.k === "part") h = `<button type="button" data-pact="break">Arrange every story</button>`;
  if (b.k !== "slot") { const z = b.z || 0; h += `<div class="edcg edtype" role="group" aria-label="Type size"><button type="button" data-ctxz="-1" aria-label="Smaller type">A−</button><b>${esc(L.plan_sizes[z] || "")}</b><button type="button" data-ctxz="1" aria-label="Larger type">A+</button>${z ? `<button type="button" data-ctxz="0">Fit to card</button>` : ""}</div><button type="button" id="eddup">Duplicate</button><button type="button" id="edtake">Delete</button>`; }
  C_.innerHTML = h; }
// Type size one step: from Fit to card it starts at 100%.
function edTypeStep(z, d) { if (!d) return 0; const k = Object.keys(ED.studio.layouts.plan_sizes).map(Number).filter(n => n > 0).sort((a, c) => a - c), at = k.indexOf(z || 100);
  return k[Math.max(0, Math.min(k.length - 1, (at < 0 ? k.indexOf(100) : at) + d))]; }
// Special edition pages sit among the plan's pages in the frame: each gets a button where it falls, which goes to that page.
function edStrip() { const P = edPlan(), sp = {}, run = (ED.run || []).includes("special"); let last = -1;
  (ED.map || []).forEach((m, i) => { if (typeof m === "number") last = m; else if (m === "s") (sp[last] = sp[last] || []).push(i); });
  const sbtn = i => `<button type="button" class="edsp${run && i >= ED.at && i <= ED.end ? " on" : ""}" data-gofr="${i}" aria-label="Special edition page"><svg viewBox="0 0 36 50"><rect x="6" y="8" width="24" height="5"/><rect x="6" y="17" width="24" height="2"/><rect x="6" y="22" width="24" height="2"/><rect x="6" y="27" width="18" height="2"/></svg><small>SE</small></button>`;
  $("#edstrip").innerHTML = (sp[-1] || []).map(sbtn).join("") + Array.from({ length: P.pages }, (_, i) => `<button type="button" data-gop="${i}"${i === ED.page && !run ? ' class="on"' : ""} aria-label="Page ${i + 1}">${edMini(edOn(i).map(b => [b.x, b.y, b.w, b.h]))}<small>${i + 1}</small></button>` + (sp[i] || []).map(sbtn).join("")).join("") + `<button type="button" class="edstadd" id="edstadd" aria-label="Add page">+</button>`; }
// The page strip: drag a page to move it (with the pages it spans), as in a slide or design program; Alt+arrows
// move the page that has focus.
function edStripBind() { const S = $("#edstrip"); let D = null;
  S.addEventListener("pointerdown", e => { const b = e.target.closest("[data-gop]"); if (!b || e.button) return; D = { i: +b.dataset.gop, b, x: e.clientX, on: false }; });
  S.addEventListener("pointermove", e => { if (!D) return; if (!D.on) { if (Math.abs(e.clientX - D.x) < 6) return; D.on = true; D.b.classList.add("edlift"); try { S.setPointerCapture(e.pointerId); } catch (_) {} }
    const o = document.elementFromPoint(e.clientX, e.clientY), q = o && o.closest("#edstrip [data-gop]"); S.querySelectorAll(".to").forEach(x => x.classList.remove("to")); if (q && q !== D.b) q.classList.add("to"); D.to = q ? +q.dataset.gop : null; });
  const up = () => { if (!D) return; const d = D; D = null; d.b.classList.remove("edlift"); S.querySelectorAll(".to").forEach(x => x.classList.remove("to")); if (!d.on) return; ED.noTap = Date.now();
    if (d.to != null && d.to !== d.i) { edMoveSheet(edSheet(d.i), edSheets().indexOf(edSheet(d.to))); edSend({ p: ED.page }); edStrip(); } };
  S.addEventListener("pointerup", up); S.addEventListener("pointercancel", up);
  S.addEventListener("click", e => { if (Date.now() - (ED.noTap || 0) < 400) { e.preventDefault(); e.stopPropagation(); } }, true);
  S.addEventListener("keydown", e => { const b = e.target.closest("[data-gop]"); if (!b || !e.altKey || !/^Arrow(Left|Right)$/.test(e.key)) return; e.preventDefault(); e.stopPropagation();
    const sh = edSheet(+b.dataset.gop), i = edSheets().indexOf(sh); edMoveSheet(sh, i + (e.key === "ArrowRight" ? 1 : -1)); edSend({ p: ED.page }); edStrip(); const n = $(`#edstrip [data-gop="${ED.page}"]`); if (n) n.focus(); }); }
function edLevels(f, attr, cut) { const on = k => cut ? !f.lv.includes(k) : !f.lv.length || f.lv.includes(k); return `<div class="edsz edlv">${ED.studio.layouts.levels.map(k => `<button type="button" ${attr}="${k}"${on(k) ? ' class="on"' : ""}>${esc(k[0] + k.slice(1).toLowerCase())}</button>`).join("")}</div>`; }
const edF = f => ({ lv: [], has: "", no: "", hours: 0, ...(f || {}) });
function edFlip(f, k, cut) { const all = ED.studio.layouts.levels; if (cut) return f.lv.includes(k) ? f.lv.filter(q => q !== k) : [...f.lv, k]; const now = f.lv.length ? f.lv : all, next = now.includes(k) ? now.filter(q => q !== k) : [...now, k]; return next.length === all.length || !next.length ? [] : next; }
function edFilterPanels() { const c = edF(edPlan().cut), n = ED.meta.cut || 0;
  return { Filter: `<h3>Leave out of the issue</h3>${edLevels(c, "data-cutlv", true)}<label class="small lw">Words<input data-cutw="has" value="${esc(c.has)}" placeholder="sport, weather"></label><label class="small lw">Older than, hours<input type="number" min="0" max="720" data-cutn="hours" value="${c.hours || ""}"></label>${n ? `<p class="small muted">${n} left out</p>` : ""}
      ${ED.meta.hidden.length ? `<h3>Left out by hand</h3>${ED.meta.hidden.map(x => `<button type="button" data-back="${esc(x.key)}">Put back: ${esc(x.label)}</button>`).join("")}` : ""}` }; }
function edBlockFilter(b) { const o = b.o || {}, f = edF(o.f), F = ED.studio.layouts;
  return `<h3>${esc(edLabel(b))}${b.count != null ? ` <small class="muted">${b.count}</small>` : ""}</h3>${edLevels(f, "data-flv")}<label class="small lw">Must mention<input data-flt="has" value="${esc(f.has)}" placeholder="drone, strait"></label><label class="small lw">Must not mention<input data-flt="no" value="${esc(f.no)}"></label>
    <div class="form edf"><label>Newer than, hours<input type="number" min="0" max="720" data-fltn="hours" value="${f.hours || ""}"></label><label>Order<select data-o="sort">${edOpt(F.look_sorts, o.sort || "")}</select></label></div>
    <div class="edchk">${edCheck("skip", "Skip stories already placed", o.skip)}</div>`; }
// A picture's focus, credit and border, and how a link shows, on every card and picture.
function edPicLink(b) { const L = ED.studio.layouts, v = b.v || {}, pic = b.k === "pic" || !["headline", "text", "quote", "meta", "stats", "link"].includes(v.ct);
  return `${pic ? `<h3>Picture</h3><div class="form edf"><label>Focus<select data-v="fp">${edOpt(L.img_focus || {}, v.fp || "")}</select></label></div>
    <label class="small lw">Credit<input data-v="cr" value="${esc(v.cr || "")}" placeholder="Photo: …"></label><label class="small lc"><input type="checkbox" data-vb="bd"${v.bd ? " checked" : ""}> Border</label>` : ""}
    ${b.k === "card" && v.key && (v.ct || "article") === "article" ? `<div class="row" style="margin-top:8px"><button type="button" data-cspread="1"${v.cont >= 0 ? " disabled" : ""}>${v.cont >= 0 ? "Continues on a spread" : "Continue on a spread"}</button></div>` : ""}
    ${b.k === "card" && v.ct !== "image" ? `<h3>Link</h3><div class="edsz">${Object.entries(L.link_looks || {}).map(([k, t]) => `<button type="button" data-lk="${k}"${(v.lk || "") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>` : ""}`; }
// The issue's look: a theme, the type for each role, the palette, and themes of the editor's own.
const edLum = h => { const c = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]; };
const edContrast = (a, b) => { const x = edLum(a), y = edLum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
// Text sizes from the smallest to the largest the layout takes, in tens; 100 is as drawn.
function edFszSteps() { const [lo, hi] = ED.studio.layouts.fsz_range || [70, 160], out = {}; for (let v = lo; v <= hi; v += 10) out[v] = v === 100 ? "As drawn" : `${v}%`; return out; }
function edStyle() { const s = ED.s, L = ED.studio.layouts, t = s.type || {}, p = s.pal || {}, lv = p.lv || {}, own = ED.studio.themes_saved || [];
  const ink = p.ink || "#17202C", paper = p.paper || "#FFFFFF", r = edContrast(ink, paper);
  const tile = (id, T, mine) => `<button type="button" data-theme="${esc(id)}"${mine ? ' data-mine="1"' : ""}${s.theme === id ? ' class="on"' : ""}><b style="font-family:${T.type && T.type.title ? `'P ${esc((L.fonts || {})[T.type.title] || "")}',serif` : "serif"};color:${esc((T.pal || {}).ink || "#17202C")};background:${esc((T.pal || {}).paper || "#FFFFFF")}">Aa</b><small>${esc(T.label)}</small></button>`;
  return `<h3>Themes</h3><div class="edthemes">${Object.entries(L.themes || {}).map(([k, T]) => tile(k, T)).join("")}${own.map(T => tile(T.id, T, true)).join("")}</div>
    <h3>Type</h3><div class="form edf">${Object.entries(L.font_roles || {}).map(([k, n]) => `<label>${esc(n)}<select data-font="${k}">${edOpt(L.fonts || {}, t[k] || "", "As drawn")}</select></label>`).join("")}</div>
    <h3>Text size</h3><div class="form edf">${Object.entries(L.fsz_roles || {}).map(([k, n]) => `<label>${esc(n)}<select data-fsz="${k}">${edOpt(edFszSteps(), String((s.fsz || {})[k] || 100))}</select></label>`).join("")}</div>
    <h3>Colours</h3><div class="form edf edcols">${Object.entries(L.pal_keys || {}).map(([k, n]) => `<label>${esc(n)}<input type="color" data-pal="${k}" value="${esc(p[k] || { ink: "#17202C", paper: "#FFFFFF", accent: "#1D5FA8" }[k])}"></label>`).join("")}
      ${Object.entries(L.level_colors || {}).map(([k, c]) => `<label>${esc(k[0] + k.slice(1).toLowerCase())}<input type="color" data-pallv="${k}" value="${esc(lv[k] || c)}"></label>`).join("")}</div>
    ${r < 4.5 ? `<p class="small err">Ink on paper is hard to read: ${r.toFixed(1)} to 1, under 4.5.</p>` : ""}
    <div class="row"><button type="button" id="edpalclr">Clear colours</button><button type="button" id="edtypeclr">Clear type</button><button type="button" id="edfszclr">Clear sizes</button></div>
    <h3>My themes</h3><div class="row"><input id="edthname" placeholder="Name" maxlength="60"><button type="button" id="edthsave">Save as theme</button></div>
    ${own.length ? `<div class="edlist nomax">${own.map(T => `<div class="row"><span class="edchip">${esc(T.label)}</span><span class="spacer"></span><button type="button" class="small" data-thexp="${esc(T.id)}">Export</button><button type="button" class="small" data-thdel="${esc(T.id)}">Delete</button></div>`).join("")}</div>` : ""}
    <label class="small lw">Import a theme<input type="file" id="edthimp" accept="application/json,.json"></label>`; }
function edThemeUse(id, mine) { const T = mine ? (ED.studio.themes_saved || []).find(q => q.id === id) : (ED.studio.layouts.themes || {})[id]; if (!T) return;
  edChange(x => { x.type = { ...(T.type || {}) }; x.pal = JSON.parse(JSON.stringify(T.pal || {})); x.theme = mine ? "" : id; const tn = { ...(x.tones || {}) }; if (T.tone) tn["*"] = T.tone; else delete tn["*"]; x.tones = tn; }); }
function edCardLook(b) { const L = ED.studio.layouts, v = b.v || {}, spot = v.ip || "top", size = v.is || 33, len = v.len || "short", off = v.off || [], art = v.ct === "article";
  const same = q => spot === q.ip && (v.is || 33) === q.is && len === q.len && JSON.stringify([...off].sort()) === JSON.stringify([...q.off].sort()), look = Object.entries(L.card_looks).find(([, q]) => same(q.set)), cus = ED.custom || (!look && (v.ip || v.off));
  const seg = (attr, obj, cur) => `<div class="edsz">${Object.entries(obj).map(([k, t]) => `<button type="button" ${attr}="${k}"${String(cur) === String(k) ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>`;
  const tiles = Object.entries(L.card_looks).map(([k, q]) => `<button type="button" data-cl="${k}"${look && look[0] === k && !cus ? ' class="on"' : ""}>${edCardIcon(q.set)}<small>${esc(q.label)}</small></button>`).join("");
  return `<h3>${esc(edLabel(b))}</h3>${art ? `<div class="edpre edcl">${tiles}<button type="button" data-cl="custom"${cus ? ' class="on"' : ""}>${edCardIcon({ ip: spot, is: size, len })}<small>Custom</small></button></div>` : ""}
    ${art && cus ? `<label class="small">Image</label>${seg("data-cip", L.card_spots, spot)}${spot === "none" ? "" : `<label class="small">Image size</label>${seg("data-cis", L.card_sizes, size)}`}<label class="small">Text</label>${seg("data-clen", L.card_lengths, len)}
      <div class="edchk two">${Object.entries(L.card_parts).map(([k, t]) => `<label class="small lc"><input type="checkbox" data-coff="${k}"${off.includes(k) ? "" : " checked"}> ${esc(t)}</label>`).join("")}<label class="small lc"><input type="checkbox" data-chf="1"${v.hf ? " checked" : ""}> Headline first</label></div>` : !art && v.ct === "text" ? `<label class="small">Text</label>${seg("data-clen", L.card_lengths, len)}` : ""}
    <div class="row edacts">${(v.key || v.snap) ? `<button type="button" data-cact="swap">Change article</button>` : `<button type="button" data-cact="swap">Pick article</button>`}${art && v.key ? `<button type="button" data-cact="split">Split apart</button>` : ""}${art ? `<button type="button" data-cact="page">Use on this page</button><button type="button" data-cact="issue">Use on every page</button>` : ""}</div>`; }
const edCardIcon = q => { const R = { top: [[1, 1, 10, 9]], bottom: [[1, 14, 10, 9]], left: [[1, 1, 4, 22]], right: [[7, 1, 4, 22]], none: [] }[q.ip] || [], T = { top: [[1, 12, 10, 2], [1, 16, 10, 1], [1, 19, 7, 1]], bottom: [[1, 1, 10, 2], [1, 5, 10, 1], [1, 8, 7, 1]], left: [[6, 2, 5, 2], [6, 6, 5, 1], [6, 9, 4, 1]], right: [[1, 2, 5, 2], [1, 6, 5, 1], [1, 9, 4, 1]], none: [[1, 2, 10, 3], [1, 8, 10, 1], [1, 11, 10, 1], [1, 14, 7, 1]] }[q.ip] || [], n = q.len === "none" ? 1 : q.len === "line" ? 2 : T.length;
  return `<svg viewBox="0 0 12 24" aria-hidden="true">${R.map(([x, y, w, h]) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" class="im"/>`).join("")}${T.slice(0, n).map(([x, y, w, h]) => `<rect x="${x}" y="${y}" width="${w}" height="${h}"/>`).join("")}</svg>`; };
const edMini = rects => `<svg viewBox="0 0 12 24" aria-hidden="true">${rects.map(([x, y, w, h]) => `<rect x="${x + .2}" y="${y + .2}" width="${w - .4}" height="${h - .4}" rx=".3"/>`).join("")}</svg>`;
function edWho(id, v, label) {
  const ppl = ED.studio.people, shown = ppl.find(p => p.id === v), opts = ppl.map(p => `<option value="${esc(p.alias || p.name)}">${esc(p.role)}</option>`).join("") + ED.studio.roles.map(r => `<option value="${r}">`).join("");
  return `<label class="small lw">${label}<input data-who="${id}" list="edppl-${id}" value="${esc(shown ? shown.alias || shown.name : v || "")}" autocomplete="off"><datalist id="edppl-${id}">${opts}</datalist></label>`;
}
const edWhoRef = t => { const v = t.trim(), p = ED.studio.people.find(x => (x.alias || x.name) === v || x.name === v); return p ? p.id : v; };
function edCheck(k, label, on) { return `<label class="small lc"><input type="checkbox" data-look="${k}"${on ? " checked" : ""}> ${label}</label>`; }

const edCheckImg = b => `<label class="small lc"><input type="checkbox" data-c="img"${b.img ? " checked" : ""}> Images</label>`;
function edNote(key, by) { const L = ED.studio.layouts;
  return `<label class="small lw">Comment<textarea id="ednote" rows="3">${esc((edPlan().notes || {})[key] || "")}</textarea></label>${edWho("noteby", by.who, "Comment by")}<div class="form edf"><label>As a<select id="edverb">${edOpt(Object.fromEntries(L.note_verbs.map(x => [x, x])), by.verb || "Note")}</select></label></div>`; }

// A list too long for the panel goes a few at a time, with buttons.
function edPaged(rows, name, per) { const n = Math.max(1, Math.ceil(rows.length / per)), at = ED.lists[name] = Math.min(ED.lists[name] || 0, n - 1);
  return rows.slice(at * per, at * per + per).join("") + (n > 1 ? `<div class="edpager"><button type="button" data-list="${name}" data-step="-1"${at ? "" : " disabled"}>Back</button><span class="small muted">${at + 1} of ${n}</span><button type="button" data-list="${name}" data-step="1"${at < n - 1 ? "" : " disabled"}>Next</button></div>` : ""); }

function edArticles() { const s = ED.s, a = (s.articles || []).find(x => x.id === ED.art), LM = ED.studio.layouts, today = new Date().toLocaleDateString("en-CA");
  return `<h3>Articles</h3><div class="edlist">${(s.articles || []).map(x => `<button type="button" data-art-edit="${esc(x.id)}"${x.id === ED.art ? ' class="on"' : ""}>${esc(x.headline || "Untitled")}${x.until && x.until < today ? " (ended)" : ""}</button>`).join("")}</div>
    ${a ? `<label class="small lw">Headline<input data-a="headline" value="${esc(a.headline)}"></label>${edWho("artby", a.byline, "Byline")}
      <label class="small lw">Text<textarea data-a="body" rows="8">${esc(a.body)}</textarea></label><label class="small lw">Link<input data-a="url" type="url" value="${esc(a.url)}"></label>
      <div class="form edf"><label>Goes under<select data-a="s"><option value="desk">${esc(s.desk || LM.desk)}</option>${ED.meta.secs.filter(x => x.key !== "desk").map(x => `<option value="${esc(x.key)}"${a.s === x.key ? " selected" : ""}>${esc(x.label)}</option>`).join("")}</select></label>
      <label>Last day<input data-a="until" type="date" value="${esc(a.until)}"></label></div>
      <label class="small lw">Image<input id="edartimg" type="file" accept="image/*"></label>${a.img ? `<button type="button" id="edartnoimg">Remove image</button>` : ""}
      <div class="row" style="margin-top:6px"><button type="button" id="edartdel">Delete article</button></div>` : ""}
    ${(s.articles || []).length ? `<label class="small lw">Section title<input id="eddesk" placeholder="${esc(LM.desk)}" value="${esc(s.desk || "")}"></label>` : ""}`; }
function edIssue() {
  const s = ED.s, L = ED.studio.layouts, m = s.mast || {}, g = s.sign || {}, T = L.tones, meta = ED.meta, F = { mode: "", ...L.foot_default, ...(s.foot || {}) }, tear = s.tear == null ? meta.tear : s.tear;
  const logos = { ...L.logos, none: "None" }, fv = { cover: "", x: 0, y: 0, s: 10, end: "", ...(s.fav || {}) };
  const panes = {};
  panes.Masthead = `<label class="small lw">Name<input data-m="name" value="${esc(m.name || "")}" placeholder="Piquet"></label><label class="small lw">Title<input data-m="title" value="${esc(m.title || "")}"></label><label class="small lw">Tagline<input data-m="tag" value="${esc(m.tag || "")}"></label>
    <div class="form edf"><label>Precedence<select data-m="level">${edOpt({ FLASH: "Flash", IMMEDIATE: "Immediate", PRIORITY: "Priority", ROUTINE: "Routine" }, m.level || "", "As computed")}</select></label>${ED.host.pub ? `<label>Page size<select data-lay="page">${edOpt(L.pages, s.page)}</select></label>` : ""}</div>
    <h3>Logo</h3><div class="edlogos">${Object.entries(logos).map(([k, t]) => `<button type="button" data-logo="${k}" title="${esc(t)}"${(s.logo || "") === k ? ' class="on"' : ""}>${k === "none" ? "None" : `<img src="/logo.svg" alt="${esc(t)}">`}</button>`).join("")}</div>`;
  panes["Sign-off"] = `${edWho("signby", g.by, "Prepared by")}${edWho("signok", g.ok, "Signed off by")}<label class="small lw">Date<input data-g="on" value="${esc(g.on || "")}"></label><label class="small lw">Note<input data-g="note" value="${esc(g.note || "")}"></label>`;
  panes.Affiliates = edPaged((s.affs || []).map((a, i) => `<div class="edaff"><label class="small lw">Name<input data-af="${i}" data-afk="name" value="${esc(a.name)}"></label><label class="small lw">Organization<input data-af="${i}" data-afk="org" value="${esc(a.org)}"></label><label class="small lw">Signing as<input data-af="${i}" data-afk="line" value="${esc(a.line)}"></label><label class="small lw">Logo<input data-aflogo="${i}" type="file" accept="image/*"></label><button type="button" data-afdel="${i}">Remove</button></div>`), "affs", 1) + `<div class="row"><button type="button" id="edafadd">Add an affiliate</button></div>`;
  panes.Covers = `<div class="form edf"><label>Cover<select data-lay="cover"${edCoverBlocks() ? ' data-coverblocks="1"' : ""}>${edCoverBlocks() ? `<option value="" selected>In blocks</option>` : ""}${edOpt(L.covers, edCoverBlocks() ? "-" : s.cover === true ? "map" : s.cover || "", edCoverBlocks() ? undefined : "None")}</select></label><label>Back cover<select data-lay="back">${edOpt(L.backs, s.back || "", "None")}</select></label>${(ED.studio.reports || []).length || s.special ? `<label>Special edition<select data-lay="special">${edOpt(Object.fromEntries((ED.studio.reports || []).map(R => [R.id, R.title])), s.special || "", "None")}</select></label>` : ""}</div>
    <div class="form edf"><label>On the cover<select data-fav="cover">${edOpt(L.fav_cover, fv.cover)}</select></label>${fv.cover ? `<label>Size<select data-fav="s">${edOpt(L.fav_sizes, String(fv.s))}</select></label>` : ""}<label>End mark<select data-fav="end">${edOpt(L.fav_end, fv.end)}</select></label></div>
    ${fv.cover ? `<div class="row edfavat">${[["0,0", "Top left"], ["1,0", "Top right"], ["0.5,0.5", "Center"], ["0,1", "Bottom left"], ["1,1", "Bottom right"]].map(([k, t]) => `<button type="button" data-favat="${k}"${`${fv.x},${fv.y}` === k ? ' class="on"' : ""}>${t}</button>`).join("")}</div>` : ""}
    <div class="edchk">${[["cover_toc", "Contents on the cover"], ["cover_about", "About on the cover"], ["back_even", "Back cover on an even page"]].map(([k, t]) => `<label class="small lc"><input type="checkbox" data-layb="${k}"${s[k] ? " checked" : ""}> ${t}</label>`).join("")}</div>
    <label class="small lw">About<textarea data-lay="blurb" rows="3">${esc(s.blurb || "")}</textarea></label>
    ${s.cover || s.back ? `<div class="row">${s.cover ? `<button type="button" id="edcoverpg">Edit cover as a page</button>` : ""}${s.back ? `<button type="button" id="edbackpg">Edit back cover as a page</button>` : ""}</div>` : ""}`;
  panes.Footer = `<div class="form edf"><label>Footer<select data-ft="mode">${edOpt(L.foot_modes, F.mode)}</select></label></div>
    <label class="small">Page count</label><div class="edsz">${[["{page}", "3"], ["page {page} of {pages}", "page 3 of 12"], ["{page}/{pages}", "3/12"], ["", "None"]].map(([v, t]) => `<button type="button" data-pcf="${esc(v)}"${F.mode === "custom" && F.right === v || F.mode !== "custom" && v === L.foot_default.right ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>
    ${F.mode === "custom" ? `${[["left", "Left"], ["centre", "Centre"], ["right", "Right"], ["line", "Second line"]].map(([k, t]) => `<label class="small lw">${t}<input data-ft="${k}" value="${esc(F[k])}"></label>`).join("")}<small class="muted">{title} {dtg} {date} {edition} {vol} {no} {dossier} {built} {page} {pages} {end}</small>` : ""}`;
  panes.Style = edStyle();
  panes.Tones = `<div class="form edf">${[["*", "Whole issue"], ["cover", "Cover"], ["back", "Back cover"], ...meta.secs.map(x => [x.key, x.label])].map(([k, t]) => `<label>${esc(t)}<select data-tone="${esc(k)}">${edOpt(T, (s.tones || {})[k], "Colour")}</select></label>`).join("")}</div>`;
  panes["Last 24h"] = edSigPane();
  panes["Tear line"] = `<label class="small lc"><input type="checkbox" id="edtear"${tear ? " checked" : ""}> Beyond the tear line</label>
    ${tear ? `<div class="edchk">${[...meta.secs.filter(x => x.key !== "desk").map(x => [x.key, x.label]), [L.tear_rest, "Stories no section took"]].map(([k, t]) => `<label class="small lc"><input type="checkbox" data-carry="${esc(k)}"${(s.tear_off || []).includes(k) ? "" : " checked"}> ${esc(t)}</label>`).join("")}</div>` : ""}`;
  return panes;
}

// The theaters a Last 24h section covers, in the order ticked; none ticked, those with something unusual.
function edSigPane() {
  const pick = ((ED.s.sig || {}).theaters) || [], ths = ED.studio.layouts.theaters || [];
  return `<div class="edchk">${ths.map(t => `<label class="small lc"><input type="checkbox" data-sigth="${esc(t.id)}"${pick.includes(t.id) ? " checked" : ""}> ${esc(t.name)}</label>`).join("")}</div>
    ${pick.length ? `<button type="button" class="small" id="edsigclr">Untick all</button>` : ""}`;
}
function edPeople() {
  return edPaged(ED.studio.people.map((p, i) => `<div class="edaff">${p.img ? `<img class="edface" src="${esc(p.img)}" alt="">` : ""}<label class="small lw">Name<input data-p="${i}" data-pk="name" value="${esc(p.name)}"></label><label class="small lw">Alias<input data-p="${i}" data-pk="alias" value="${esc(p.alias)}"></label>
    <div class="form edf"><label>Role<input list="edroles" data-p="${i}" data-pk="role" value="${esc(p.role)}"></label></div><label class="small lw">About them<textarea data-p="${i}" data-pk="bio" rows="2">${esc(p.bio)}</textarea></label><label class="small lw">Picture<input data-pimg="${i}" type="file" accept="image/*"></label><button type="button" data-pdel="${i}">Remove</button></div>`), "people", 1)
    + `<datalist id="edroles">${ED.studio.roles.map(r => `<option value="${r}">`).join("")}</datalist><div class="row"><button type="button" id="edpadd">Add a person</button></div>`;
}

function edStart() { const p = ED.host.p, D = ED.studio, day = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const from = p.kind === "handoff" ? { latest: "The latest handoff", ...Object.fromEntries(D.handoffs.map(h => [h.id, h.id])) } : { current: "The current brief", latest: "The latest brief", ...Object.fromEntries(D.briefs.map(b => [b.id, `${b.kind} ${day(b.created)}`])) };
  return `<label class="small lw">Name<input data-pub="name" value="${esc(p.name)}"></label><div class="form edf"><label>Built from<select data-pub="from">${edOpt(from, p.from || "latest")}</select></label>
    ${p.kind === "handoff" ? "" : `<label>As read by<select data-pub="src">${edOpt(Object.fromEntries(D.dossiers.filter(d => !d.sealed).map(d => [d.id, d.name])), p.src || "", "The whole picture")}</select></label>`}
    <label>Page size<select data-lay="page">${edOpt(D.layouts.pages, ED.s.page)}</select></label></div>`; }
function edSendStep() { const D = ED.studio;
  const own = (ED.host.p || {}).of || "", att = ED.host.pub ? `<h3>Dossier attachment</h3><div class="form edf"><label>Dossier<select id="edattd">${edOpt(Object.fromEntries(D.dossiers.map(d => [d.id, d.name])), own, "Pick a dossier")}</select></label></div><div class="row"><button type="button" id="edattach" class="primary">Make dossier attachment</button></div>` : "";
  return `<div class="row"><button type="button" id="edread2">Read it first</button><button type="button" id="edpdf">Open PDF</button>${ED.host.zine ? `<button type="button" id="edzine">Zine PDF</button>` : ""}</div>${att}<h3>Send editorial</h3><div class="edchk nomax">${D.dossiers.map(d => `<label class="small lc"><input type="checkbox" name="edsd" value="${d.id}"> ${esc(d.name)}</label>`).join("") || `<span class="small muted">No dossiers yet</span>`}</div>
    <div class="row" style="margin-top:6px"><button type="button" class="primary" id="edsendgo">Send editorial</button><span class="small muted" id="edsendm"></span></div>
    <h3>Post</h3><div class="row"><button type="button" id="edpostgo">Post to accounts</button></div>`; }
function edBlockPanel(b) {
  const L = ED.studio.layouts, F = L.look_fields, P = edPlan(), T = L.tones;
  const name = b.k === "info" ? edLabel(b) : b.label || ({ text: "Text", head: "Bottom line", sec: "Heading", map: "Map", slot: "Open spot", pic: "Picture", toc: "Contents", nums: "The numbers", seal: "Sealed message", sign: "Sign-off", aff: "Affiliates", who: "People", mast: "Masthead", heat: "Heat map", track: "Trackers", card: edLabel(b), vote: edLabel(b), cal: edLabel(b), dep: edLabel(b), board: edLabel(b), rep: edLabel(b), prof: edLabel(b), bal: edLabel(b), tmap: "Map", gfx: "Infographic" })[b.k] || "Empty";
  const size = `<div class="edsz">${[["Full", 12], ["½", 6], ["⅓", 4], ["¼", 3]].map(([t, w]) => `<button type="button" data-w="${w}"${b.w === w ? ' class="on"' : ""}>${t}</button>`).join("")}</div>`;
  const move = `<div class="form edf"><label>Page<select data-move="1">${Array.from({ length: P.pages + 1 }, (_, i) => `<option value="${i}"${i === b.p ? " selected" : ""}>${i === P.pages ? "New page" : i + 1}</option>`).join("")}</select></label>
    ${[["w", "Wide", 1, 12], ["h", "Tall", 1, 24]].map(([k, t, a, z]) => `<label>${t}<input type="number" data-f="${k}" min="${a}" max="${z}" value="${b[k]}"></label>`).join("")}
    <label>Type<select data-t="z">${edOpt(L.plan_sizes, b.z)}</select></label><label>Tone<select data-t="tone">${edOpt(T, b.tone, "As its section")}</select></label></div>
    <label class="small lw">Angle <b id="edrv">${b.r || 0}°</b><input type="range" min="-45" max="45" step="1" data-r="1" value="${b.r || 0}"></label>
    <div class="edsz">${[-10, -5, -2, 0, 2, 5, 10].map(r => `<button type="button" data-rot="${r}"${(b.r || 0) === r ? ' class="on"' : ""}>${r > 0 ? "+" : ""}${r}°</button>`).join("")}</div>`;
  let body = "";
  if (b.k === "slot") body = `<div class="edlist edgrid">${Object.entries(L.card_types).map(([k, t]) => `<button type="button" data-card="${k}">${esc(t)}</button>`).join("")}</div>`;
  if (b.k === "card") { const v = b.v || {}, q = v.snap || {};
    body = `<div class="form edf"><label>Card<select data-cv="ct">${edOpt(L.card_types, v.ct)}</select></label></div><label class="small lw">Headline<input data-cv="h" value="${esc(v.h || "")}" placeholder="${esc(q.h || "")}"></label>
      <label class="small lw">Text<textarea data-cv="t" rows="4" placeholder="${esc(q.t || "")}">${esc(v.t || "")}</textarea></label><label class="small lw">Link<input data-cv="u" type="url" value="${esc(v.u || "")}" placeholder="${esc(q.u || "")}"></label>
      <label class="edfile"><input id="edcimg" type="file" accept="image/*">Import image</label>${v.src ? `<button type="button" id="edcnoimg">Remove imported image</button>` : ""}
      <label class="small lw">Caption<input data-cv="cap" value="${esc(v.cap || "")}"></label><div class="form edf"><label>Fit<select data-cv="fit">${edOpt({ cover: "Fill the card", contain: "Show it all" }, v.fit || "cover")}</select></label></div>`; }
  if (b.k === "mast") body = `<label class="small lw">Name<input data-txt="title" value="${esc(b.title)}"></label><div class="row"><button type="button" data-tabgo="Issue" data-subgo="Masthead">Masthead and logo</button></div>`;
  if (b.k === "part") { const o = b.o || {}, looks = Object.entries(L.looks).filter(([, x]) => x.for === "any" || x.for === (b.event ? "event" : "stat"));
    body = `<div class="row edacts"><button type="button" class="primary" data-pact="break">Arrange every story</button></div><div class="edlooks">${looks.map(([k, x]) => `<button type="button" data-lookset="${k}">${esc(x.label)}</button>`).join("")}</div>
      <div class="seg edseg">${Object.entries(F.modes).map(([k, t]) => `<button type="button" data-o="mode" data-v="${k}"${(o.mode || "regular") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>
      <div class="edchk">${edCheckImg(b)}${edCheck("links", "Links", o.links !== false)}${edCheck("stats", "Stats", o.stats !== false)}${edCheck("meta", "Time and place", o.meta !== false)}${edCheck("marks", "Precedence marks", o.marks !== false)}${edCheck("head", "Heading", o.head !== false)}${["war", "cip"].includes(b.s) ? edCheck("map", "Map", o.map !== false) : ""}${edCheck("lead", "First story large", o.lead)}</div>
      <label class="small">Image</label><div class="edsz">${Object.entries(L.card_spots).filter(([k]) => k !== "bottom").map(([k, t]) => `<button type="button" data-o="ip" data-v="${k}"${(o.ip || "top") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>
      <!--more--><div class="form edf"><label>Text<select data-o="text">${edOpt(F.texts, o.text || "auto")}</select></label><label>View<select data-o="view">${edOpt(F.views, o.view || "auto")}</select></label>
        <label>Columns<select data-o="cols" data-num="1">${edOpt({ 0: "Fit", 1: 1, 2: 2, 3: 3, 4: 4 }, o.cols || 0)}</select></label><label>Stories<input type="number" data-o="n" data-num="1" min="0" max="60" value="${o.n || 0}"></label>
        <label>Frame<select data-o="frame">${edOpt(F.frames, o.frame || "")}</select></label>
        <label>Align<select data-o="align">${edOpt(F.aligns || { "": "Fill" }, o.align || "")}</select></label>
        <label>From<select data-src="1">${edOpt(edFromOpts(b.src || ""), b.src || "")}</select></label></div>
      <label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="${esc(name)}"></label>`; }
  if (b.k === "item") { const by = (P.by || {})[b.key] || {};
    body = `${edCheckImg(b)}<div class="form edf"><label>Shows<select data-t="d">${edOpt(L.plan_details, b.d)}</select></label></div>${edNote(b.key, by)}<div class="row"><button type="button" id="edhide">Leave out of the brief</button></div>`; }
  if (b.k === "art") body = edCheckImg(b);
  if (b.k === "text") { const v = b.v || {};
    body = `<label class="small">Style</label><div class="edsz">${Object.entries(L.text_styles).map(([k, t]) => `<button type="button" data-ts="${k}"${(v.st || "") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div><div class="edsz">${Object.entries(L.text_align).map(([k, t]) => `<button type="button" data-ta="${k}"${(v.al || "") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>
      <label class="small lw">Title<input data-txt="title" value="${esc(b.title)}"></label><label class="small lw">Text<textarea data-txt="text" rows="6">${esc(b.text)}</textarea></label>
      ${edWho("textby", v.who, "By")}<div class="form edf"><label>As a<select data-v="verb">${edOpt(Object.fromEntries(L.note_verbs.map(x => [x, x])), v.verb || "Note")}</select></label></div>`; }
  if (b.k === "pic") { const v = b.v || {};
    body = `<label class="small lw">Picture<input id="edpicf" type="file" accept="image/*"></label><label class="small lw">Caption<input data-v="cap" value="${esc(v.cap || "")}"></label>
      <div class="form edf"><label>Fit<select data-v="fit">${edOpt({ cover: "Fill the block", contain: "Show it all" }, v.fit || "cover")}</select></label></div>${edPicLink(b)}`; }
  if (b.k === "seal") { const v = b.v || {}, keyed = !["atbash", "morse"].includes(v.m || "aes");
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="Sealed"></label>
      <div class="form edf"><label>Cipher<select id="edsm">${edOpt(L.seal_methods, v.m || "aes")}</select></label>${keyed ? `<label>Key<input id="edsk" autocomplete="off"></label>` : ""}</div>
      <label class="small lw">Message<textarea id="edst" rows="4"></textarea></label><div class="row"><button type="button" class="primary" id="edseal">${v.c ? "Seal again" : "Seal"}</button></div>
      ${v.c ? `<label class="small lw">Sealed<textarea rows="3" readonly>${esc(v.c)}</textarea></label>` : ""}
      <label class="small lw">Clue<input data-v="hint" value="${esc(v.hint || "")}"></label>
      <div class="edchk"><label class="small lc"><input type="checkbox" data-vb="named"${v.named !== false ? " checked" : ""}> Name the cipher</label><label class="small lc"><input type="checkbox" data-vb="qr"${v.qr ? " checked" : ""}> Code to scan</label>
      ${keyed ? `<label class="small lw">Key printed on the page<input data-v="key" value="${esc(v.key || "")}"></label>` : ""}</div>`; }
  if (b.k === "who") { const v = b.v || {}, ids = v.ids || [];
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="Contributors"></label><div class="edchk">${ED.studio.people.filter(p => p.id && (p.name || p.alias)).map(p => `<label class="small lc"><input type="checkbox" data-pick="${esc(p.id)}"${!ids.length || ids.includes(p.id) ? " checked" : ""}> ${esc(p.alias || p.name)}</label>`).join("") || `<span class="small muted">No people yet</span>`}</div><div class="row"><button type="button" data-tabgo="Issue" data-subgo="People">People</button></div>`; }
  if (b.k === "dep") { const v = b.v || {}, X = ED.studio.dep || {}, li = a => Object.fromEntries((a || []).map(x => [x, x]));
    const sel = (k, l, o) => `<label>${l}<select data-v="${k}">${edOpt({ "": "Any", ...o }, v[k] || "")}</select></label>`;
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="Deployments"></label>
      <div class="form edf"><label>Shows<select data-v="show">${edOpt({ both: "Map and table", map: "Map", table: "Table" }, v.show || "both")}</select></label><label>Rows<input type="number" data-vnum="n" min="1" max="80" value="${v.n || 20}"></label>
      ${sel("force", "Force", li(X.forces))}${sel("country", "Country", li(X.countries))}${sel("gkind", "Kind of force", X.gkinds || {})}${sel("group", "Group", X.groups || {})}
      ${sel("region", "Region", li(X.regions))}${sel("theater", "Theater", X.theaters || {})}${sel("kind", "What", X.kinds || {})}${sel("src", "Source", X.srcs || {})}</div>`; }
  if (b.k === "com") { const v = b.v || {}, X = ED.studio.com || { commands: [], shows: {} };
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="${esc((X.commands.find(c => c.id === v.id) || {}).name || "Command")}"></label>
      <div class="form edf"><label>Command<select data-v="id">${edOpt(Object.fromEntries(X.commands.map(c => [c.id, c.short])), v.id || "")}</select></label>
      <label>Shows<select data-v="show">${edOpt(X.shows, v.show || "all")}</select></label><label>Rows<input type="number" data-vnum="n" min="1" max="40" value="${v.n || 12}"></label></div>`; }
  if (b.k === "bal") { const v = b.v || {}, X = ED.studio.bal || { scopes: {}, shows: {} };
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="${esc(((X.scopes || {})[v.src] || "") + ": military balance")}"></label>
      <div class="form edf"><label>Of<select data-v="src">${edOpt(X.scopes, v.src || "")}</select></label><label>Shows<select data-v="show">${edOpt(X.shows, v.show || "all")}</select></label>
      <label>Chart<select data-v="mode">${edOpt({ usd: "Spending", gdp: "Share of GDP" }, v.mode || "usd")}</select></label></div>`; }
  if (b.k === "rep") { const v = b.v || {}, R = edReport(v.rid) || { parts: [], title: "Report" };
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="${esc(R.title)}"></label>
      <div class="form edf"><label>Part<select data-v="part">${edOpt({ "": "Whole report", ...Object.fromEntries(R.parts.map(p => [p.key, p.title])) }, v.part || "")}</select></label></div>`; }
  if (b.k === "prof") { const v = b.v || {}, P = edProf(v.owner) || { parts: [], name: "Profile" }, pt = P.parts.filter(p => p.key !== "board"), cur = pt.find(p => p.key === v.part);
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="${esc(P.name + (cur ? ": " + cur.title : ""))}"></label>
      ${v.snap ? `<p class="small">${esc(cur ? cur.title : v.part)}</p>` : `<div class="form edf"><label>Part<select data-v="part">${edOpt(Object.fromEntries(pt.map(p => [p.key, p.title])), v.part || "summary")}</select></label>
        <label>Time frame<select data-vframe="1">${edOpt({ "": "As the profile or trace has it", 7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days", 365: "Last year", 730: "Last 2 years", custom: "From and to" }, !v.frame ? "" : v.frame.mode === "custom" ? "custom" : String(v.frame.days))}</select></label>
        ${v.frame && v.frame.mode === "custom" ? `<label>From<input type="date" data-vfr="from" value="${esc(v.frame.from || "")}"></label><label>To<input type="date" data-vfr="to" value="${esc(v.frame.to || "")}"></label>` : ""}
        <label>How many<input type="number" data-vnum="n" min="0" max="500" value="${v.n || 0}" title="0 for all"></label>
        <label class="lc small"><input type="checkbox" data-vb="sum"${v.sum ? " checked" : ""}> Summary only</label></div>`}
      <div class="row">${v.snap ? `<span class="small">Frozen ${esc(edDay(v.at))}</span><button type="button" id="edpffreeze">Freeze again</button><button type="button" id="edpflive">Make live</button>` : `<span class="small">Live</span><button type="button" id="edpffreeze">Freeze</button>`}</div>`; }
  if (b.k === "board") { const v = b.v || {}, B = edBoard(v.owner) || { frames: [] };
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="${esc(B.name || "Cork board")}"></label>
      <div class="form edf"><label>Shows<select data-v="part">${edOpt({ board: "The board", items: "Item list" }, v.part || "board")}</select></label>
      <label>Part<select data-v="frame">${edOpt({ "": "Whole board", ...Object.fromEntries(B.frames.map(f => [f.id, f.title])), ...(v.frame && !B.frames.some(f => f.id === v.frame) ? { [v.frame]: "Frame" } : {}) }, v.frame || "")}</select></label></div>
      <div class="row">${v.snap ? `<span class="small">Frozen ${esc(edDay(v.at))}</span><button type="button" id="edbdfreeze">Freeze again</button><button type="button" id="edbdlive">Make live</button>` : `<span class="small">Live</span><button type="button" id="edbdfreeze">Freeze</button>`}</div>`; }
  if (b.k === "cal") { const v = b.v || {}, C = ED.studio.cal || { pages: {}, kinds: {}, ranges: {}, tags: {} }, on = v.kinds || [];
    body = `<label class="small lw">Title<input data-txt="title" value="${esc(b.title)}" placeholder="Coming up"></label>
      <div class="form edf"><label>Page<select data-v="page">${edOpt(C.pages, v.page || "politics")}</select></label><label>Ahead<select data-vnum="days">${edOpt(C.ranges, String(v.days || 30))}</select></label>
      <label>Dates<input type="number" data-vnum="n" min="1" max="60" value="${v.n || 12}"></label><label>Only<select data-v="tag">${edOpt({ "": "Everything", ...C.tags }, v.tag || "")}</select></label></div>
      <div class="edchk">${Object.entries(C.kinds).map(([k, l]) => `<label class="small lc"><input type="checkbox" data-vkind="${k}"${on.includes(k) ? " checked" : ""}> ${esc(l)}</label>`).join("")}</div>`; }
  if (b.k === "vote") { const v = b.v || {}, X = ED.studio.elex || { offices: { S: "Senate", H: "House", G: "Governor" }, views: { seats: "Seats", geo: "Geographic" }, show: { map: "Map", results: "Results", both: "Map and results" }, states: [] }, on = v.st || [];
    body = `<div class="form edf"><label>Office<select data-v="o">${edOpt(X.offices, v.o || "S")}</select></label><label>Shows<select data-v="show">${edOpt(X.show, v.show || "map")}</select></label><label>Map<select data-v="view">${edOpt(X.views, v.view || "seats")}</select></label></div>
      <label class="small">States <span class="muted">${on.length ? on.length : "All"}</span></label><div class="edchk edsts">${X.states.map(x => `<label class="small lc"><input type="checkbox" data-vst="${esc(x.st)}"${on.includes(x.st) ? " checked" : ""}> ${esc(x.st)}</label>`).join("")}</div>
      ${on.length ? `<div class="row"><button type="button" id="edvstall">All states</button></div>` : ""}`; }
  if (b.k === "head" || b.k === "nums") body = (body || "") + `<div class="form edf"><label>Figures<select data-v="fl">${edOpt(L.fig_looks || {}, (b.v || {}).fl || "")}</select></label></div>`;
  if (b.k === "rel") body = `<label class="small lw">Heading<input data-txt="title" value="${esc(b.title || "Related")}"></label><div class="form edf"><label>How many<input type="number" min="1" max="12" data-vnum="n" value="${(b.v || {}).n || 6}"></label></div>`;
  if (b.k === "toc") body = (body || "") + `<label class="small lc"><input type="checkbox" data-vb="leads"${(b.v || {}).leads ? " checked" : ""}> Each section's lead headline</label>`;
  if (b.k === "info") { const v = b.v || {}, many = v.what === "lines" || v.what === "stories";
    body = `<div class="form edf"><label>Shows<select data-v="what">${edOpt(L.info_kinds || {}, v.what || "strip")}</select></label><label>Align<select data-v="al">${edOpt(L.text_align || {}, v.al || "")}</select></label>
      ${many ? `<label>Stories<input type="number" data-vnum="n" min="1" max="8" value="${v.n || 3}"></label>` : ""}</div>
      ${many ? `<label class="small lc"><input type="checkbox" data-vb="lead"${v.lead ? " checked" : ""}> Start with the lead story</label>` : ""}
      ${v.what === "name" ? `<label class="small lw">Name as printed<input data-txt="title" value="${esc(b.title || "")}" placeholder="The publication's name"></label>` : ""}
      ${v.what === "logo" ? `<div class="row"><button type="button" data-tabgo="Issue" data-subgo="Masthead">Pick the logo</button></div>` : ""}`; }
  if (b.k === "sign" || b.k === "aff") body = `<div class="row"><button type="button" data-tabgo="Issue" data-subgo="${b.k === "aff" ? "Affiliates" : "Sign-off"}">${b.k === "aff" ? "Affiliates" : "Sign-off"}</button></div>`;
  const dress = `<div class="form edf"><label>Font<select data-t="fn">${edOpt(L.fonts || {}, b.fn || "", "As the issue")}</select></label>
    <label>Text<input type="color" data-t="col" value="${esc(b.col || "#17202C")}"></label><label>Fill<input type="color" data-t="bgc" value="${esc(b.bgc || "#FFFFFF")}"></label></div>
    ${b.col || b.bgc ? `<div class="row">${b.col ? `<button type="button" class="small" data-clr="col">Clear text colour</button>` : ""}${b.bgc ? `<button type="button" class="small" data-clr="bgc">Clear fill</button>` : ""}</div>` : ""}`;
  // Any block that carries a heading of its own (a source's title, Bottom line up front, Contents...) can leave it off.
  const hasHead = !["part", "card", "text", "slot", "pic", "mast", "sec", "art", "item", "info"].includes(b.k);
  const place = `${hasHead ? `<div class="edchk">${edCheck("head", "Heading", (b.o || {}).head !== false)}</div>` : ""}${size}${move}${dress}<div class="row" style="margin-top:6px"><button type="button" data-bfx="1"${b.fx ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"'}>Fixed size</button><button type="button" id="eddup">Duplicate</button><button type="button" id="edtake">Remove</button></div>`;
  const head = `<h3>${esc(name)}${b.k === "part" && b.count != null ? ` <small class="muted">${b.count}</small>` : ""}</h3>`;
  return b.k === "slot" ? { Fill: head + body, Place: place } : b.k === "part" ? { Style: head + body.split("<!--more-->")[0], Rule: edRule(b), Filter: edBlockFilter(b), More: body.split("<!--more-->")[1], Place: place } : b.k === "card" ? { Look: edCardLook(b) + edPicLink(b), Content: head + body, Rule: edRule(b), Place: place } : { Content: head + body, Place: place };
}
/* ----- The panels ----- */
const edFromAll = () => { const D = ED.studio; return { "": ED.host.pub ? "This issue's source" : "This dossier", all: "The whole picture", ...Object.fromEntries((D.modules || []).map(m => [`m:${m.id}`, m.name])), ...Object.fromEntries((D.scopes || []).map(x => [x.id, x.name])), ...edRefs(), ...Object.fromEntries(D.dossiers.filter(d => !d.sealed).map(d => [d.id, d.name])) }; };
const edDay = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
// A spot's rule: where it takes stories from, which ones, and what happens when none match. How they look
// stays the spot's own look; the looks are here too, to set both in one place.
const RU_DEF = () => ({ on: true, from: [], fb: [], lv: "", n: 0, sort: "", has: "", no: "", hours: 0, pic: false, min_src: 0, empty: "fill", dupes: true });
const RU_PRESETS = { pics: ["Top stories with pictures", { lv: "PRIORITY", n: 3, pic: true }, "cards"], heads: ["Headlines only", { n: 10 }, "headlines"],
  lead: ["Analyst lead", { lv: "IMMEDIATE", n: 1 }, "analyst"], all: ["Everything from…", { n: 0 }, "briefing"] };
function edRuleOf(b) { return { ...RU_DEF(), ...(((b.o || {}).rule) || {}) }; }
function edRulePreview(b, r) { const froms = r.from.length ? r.from : [{ s: b.s, src: b.src || "" }], lv = ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"], seen = new Set(), rows = [];
  const words = t => t.split(",").map(x => x.trim().toLowerCase()).filter(Boolean), has = words(r.has), no = words(r.no), now = Date.now() / 1000;
  let wait = false;
  for (const f of froms) { const cat = edCat(f.src || ""); if (cat.wait) { wait = true; continue; }
    const sec = (cat.sections || []).find(q => q.key === f.s), tab = sec && sec.tabs.find(t => t.key === "part");
    for (const it of (tab || {}).items || []) { const k = it.id || it.key, hay = `${it.label} ${it.t} ${it.m}`.toLowerCase(), outl = +((it.m || "").match(/(\d+) outlets?/) || [0, 0])[1];
      if (seen.has(k) || r.lv && it.level && lv.indexOf(it.level) > lv.indexOf(r.lv) || has.length && !has.some(w => hay.includes(w)) || no.some(w => hay.includes(w))
        || r.hours && it.ts && now - it.ts > r.hours * 3600 || r.min_src && outl < r.min_src) continue;
      seen.add(k); rows.push(it); } }
  rows.sort(r.sort === "new" ? (a, z) => (z.ts || 0) - (a.ts || 0) : (a, z) => (z.rank || 0) - (a.rank || 0));
  return { wait, rows: r.n ? rows.slice(0, r.n) : rows }; }
function edRule(b) { const L = ED.studio.layouts, r = edRuleOf(b), on = !!((b.o || {}).rule || {}).on, A = edFromAll(), secs = (ED.meta.all || []), card = b.k === "card";
  const fromList = (k, list) => `<div class="edlist nomax">${list.map((f, i) => `<div class="row"><span class="edchip">${esc((secs.find(q => q.key === f.s) || {}).label || f.s)} · ${esc(A[f.src || ""] || f.src || "")}</span><span class="spacer"></span><button type="button" class="small" data-rudel="${k}:${i}">✕</button></div>`).join("") || `<span class="small muted">${k === "from" ? (card && !b.s ? "Add where it takes its story from" : "This spot's own section") : "None"}</span>`}</div>
    <div class="form edf"><label>Section<select data-runs="${k}">${secs.map(q => `<option value="${esc(q.key)}"${q.key === b.s ? " selected" : ""}>${esc(q.label)}</option>`).join("")}</select></label><label>From<select data-runf="${k}">${edOpt(A, b.src || "")}</select></label></div>
    <div class="row"><button type="button" class="small" data-ruadd="${k}">Add</button></div>`;
  const pv = on ? edRulePreview(b, card ? { ...r, n: 1 } : r) : null;
  return `<label class="small lc"><input type="checkbox" data-ruon="1"${on ? " checked" : ""}> ${card ? "Pick this card's story by rule on every issue" : "Pick by rule on every issue"}</label>
    <div class="edsz">${Object.entries(RU_PRESETS).map(([k, x]) => `<button type="button" data-rupre="${k}">${esc(x[0])}</button>`).join("")}</div>
    ${on ? `<h3>From</h3>${fromList("from", r.from)}
    <h3>Which</h3><div class="form edf"><label>At least<select data-ru="lv">${edOpt({ FLASH: "Flash", IMMEDIATE: "Immediate", PRIORITY: "Priority" }, r.lv, "Any")}</select></label>
      ${card ? "" : `<label>How many<input type="number" min="0" max="60" data-run="n" value="${r.n}" placeholder="All"></label>`}<label>Order<select data-ru="sort">${edOpt(L.rule_sorts || {}, r.sort)}</select></label>
      <label>Words<input data-ru="has" value="${esc(r.has)}" placeholder="any of, comma separated"></label><label>Not<input data-ru="no" value="${esc(r.no)}"></label>
      <label>Newer than, hours<input type="number" min="0" max="720" data-run="hours" value="${r.hours}"></label><label>At least outlets<input type="number" min="0" max="50" data-run="min_src" value="${r.min_src}"></label></div>
    <div class="edchk"><label class="small lc"><input type="checkbox" data-rub="pic"${r.pic ? " checked" : ""}> With a picture</label><label class="small lc"><input type="checkbox" data-rub="dupes"${r.dupes ? " checked" : ""}> Each story once in the issue</label></div>
    <h3>When none match</h3><div class="form edf"><label>Then<select data-ru="empty">${edOpt(L.rule_empty || {}, r.empty)}</select></label></div>${r.empty === "next" ? `<label class="small">Fallback sources</label>${fromList("fb", r.fb)}` : ""}
    ${card ? "" : `<h3>How</h3><div class="edlooks">${Object.entries(L.looks).filter(([, x]) => x.for === "any" || x.for === "event").map(([k, x]) => `<button type="button" data-lookset="${k}">${esc(x.label)}</button>`).join("")}</div>`}
    <h3>It picks now${pv.wait ? " (loading)" : ` (${pv.rows.length})`}</h3><ol class="small edrupv">${pv.rows.slice(0, 12).map(it => `<li>${it.level ? `<b>${esc(it.level[0])}</b> ` : ""}${esc(it.label)}</li>`).join("") || `<li class="muted">Nothing matches.</li>`}</ol>${pv.rows.length > 12 ? `<p class="small muted">and ${pv.rows.length - 12} more</p>` : ""}${r.pic ? `<p class="small muted">Pictures are checked when the issue is built.</p>` : ""}` : ""}`; }
function edRuleSet(b, fn) { edChange(() => { const r = edRuleOf(b); fn(r); b.o = { ...(b.o || {}), rule: r }; }); }
function edRefs() { const D = ED.studio; return { current: "The current brief", ...Object.fromEntries(D.briefs.map(b => [`b:${b.id}`, `Brief: ${b.kind} ${edDay(b.created)}`])), ...Object.fromEntries(D.handoffs.map(h => [`h:${h.id}`, `Handoff: ${h.id}`])) }; }
function edLayoutPick(sh) { const on = sh.lay, rows = edLayouts(sh).map(([k, q]) => `<button type="button" data-lay="${k}" title="${esc(q.label)}"${on === k ? ' class="on"' : ""}>${edMini(q.rects)}<small>${esc(q.label)}</small></button>`);
  return `<div class="edpre"><button type="button" data-lay="custom"${on === "custom" ? ' class="on"' : ""}><svg viewBox="0 0 12 24" aria-hidden="true"><rect x=".2" y=".2" width="11.6" height="23.6" rx=".3" fill="none" stroke="currentColor" stroke-width=".4" stroke-dasharray="1 1"/></svg><small>Custom</small></button>${edPaged(rows, "lays", 8).replace('<div class="edpager">', '</div><div class="edpager">')}${rows.length > 8 ? "" : "</div>"}`; }
// Layouts: the browser over the layouts saved here and the starter layouts.
async function edLayoutBrowse() {
  const items = [...(ED.studio.saved || []).map(x => ({ id: x.id, title: x.name, sub: [x.label, x.pages ? `${x.pages} page${x.pages === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · "), ts: x.at || x.saved || 0, tags: { Kind: "My layouts" } })),
    ...(ED.studio.starters || []).map(x => ({ id: x.id, title: x.name, sub: x.about || "", tags: { Kind: "Starter layouts" } }))];
  const p = await browse({ title: "Layouts", action: "Use", group: "Kind", items }); if (!p) return;
  edSavedUse(p[0].id).catch(err => edMsg(err.message));
}
function edLayoutPanels() { const sh = edSheet(), sp = ED.spot || (edBlock() && edBlock().k === "slot" ? edSpotOf(edBlock()) : null), g = ED.grid || { c: 3, r: 2 };
  const saved = ED.studio.saved || [];
  return { Layouts: `<div class="row"><button type="button" class="primary" data-tool="auto">${edIco("auto")} Auto layout</button></div><h3>Save this design</h3><div class="edsave"><input id="edlname" placeholder="Name" aria-label="Layout name"><button type="button" id="edlsave">Save</button></div>
      <div class="row"><button type="button" data-lbrowse>Open a layout…</button></div>
      <h3>My layouts</h3><div class="edsaved">${saved.map(x => `<div><button type="button" data-luse="${x.id}"><b>${esc(x.name)}</b><small>${esc(x.label)}${x.pages ? ` · ${x.pages} page${x.pages === 1 ? "" : "s"}` : ""}</small></button><button type="button" class="ghost" data-lexp="${x.id}" aria-label="Export ${esc(x.name)}">⇩</button><button type="button" class="ghost" data-ldel="${x.id}" aria-label="Delete ${esc(x.name)}">✕</button></div>`).join("") || `<span class="small muted">None yet</span>`}</div>
      <label class="small lw">Import a layout<input type="file" id="edlimp" accept="application/json,.json"></label>
      <h3>Starter layouts</h3><div class="edsaved">${(ED.studio.starters || []).map(x => `<div><button type="button" data-luse="${x.id}"><b>${esc(x.name)}</b><small>${esc(x.about)}</small></button></div>`).join("")}</div>`,
    Spots: `${sp ? `<h3>This spot</h3><div class="edpre edsplit">${[[2, 1, "2 across"], [1, 2, "2 down"], [3, 1, "3 across"], [1, 3, "3 down"], [2, 2, "4 squares"], [3, 2, "6 squares"]].map(([c, r, t]) => `<button type="button" data-splitc="${c}" data-splitr="${r}">${edMini(edSplit({ x: 0, y: 0, w: 12, h: 24 }, c * r, 1, 1).map(q => [q.x, q.y, q.w, q.h]))}<small>${t}</small></button>`).join("")}</div>` : ""}
      <h3>Page</h3>${edLayoutPick(sh)}<h3>Grid of spots</h3><div class="form edf"><label>Across<input type="number" min="1" max="6" data-gridk="c" value="${g.c}"></label><label>Down<input type="number" min="1" max="8" data-gridk="r" value="${g.r}"></label></div><div class="row"><button type="button" data-gridgo="1">Set the grid</button></div>` }; }
function edPagePanels() { const sh = edSheet(), a = edFrom(sh), L = ED.studio.layouts, srcs = edSrcs(sh), n = sh.n, P = edPlan(), name = k => [...((ED.meta || {}).secs || []), ...((ED.meta || {}).all || [])].find(x => x.key === k)?.label || k;
  const gone = (P.drop || []).length ? `<h3>Removed</h3><div class="edlist nomax">${P.drop.map(k => `<div class="row"><span class="edchip">${esc(name(k))}</span><button type="button" data-undrop="${esc(k)}">Put back</button></div>`).join("")}</div>` : "";
  // A page after the plan's holds what runs on: removing it stops those sections running on.
  if ((ED.run || []).includes("special")) { const R = (ED.studio.reports || []).find(q => q.id === ED.s.special);
    return { Page: `<h3>Special edition</h3><p class="small">${esc(R ? R.title : "Report")}</p><div class="row" style="margin-top:12px"><button type="button" data-pgact="nospecial">Remove special edition</button></div>` }; }
  if ((ED.run || []).length) return { Page: `<h3>Runs on</h3><div class="edlist nomax">${ED.run.map(k => `<span class="edchip">${esc(name(k))}</span>`).join("")}</div>
    <div class="row" style="margin-top:12px"><button type="button" data-pgact="drop">Remove page</button></div>${gone}` };
  const page = `<h3>${n > 1 ? `Pages ${a + 1} to ${a + n}` : `Page ${a + 1}`}</h3><div class="form edf"><label>Type<select data-ptype="1">${edOpt(L.page_types, sh.t, "Blank")}</select></label></div>
    ${sh.t === "infographic" ? edGfxPanel(sh) : ""}
    <label class="small">Pages it spans</label><div class="edsz">${[1, 2, 3, 4].map(k => `<button type="button" data-span="${k}"${n === k ? ' class="on"' : ""}>${k}</button>`).join("")}</div>
    <h3>Sources</h3><div class="edlist nomax">${srcs.map(x => `<span class="edchip">${esc(edSrcName(x))}</span>`).join("")}</div><div class="row"><button type="button" data-tool="source">Add a story list</button></div>
    <div class="form edf"><label>Background<input type="color" data-pbg="1" value="${esc(sh.bg || "#FFFFFF")}"></label><label>Margins<select data-pmg="1">${edOpt(L.margins || {}, sh.mg || "")}</select></label></div>
    <div class="row" style="margin-top:12px"><button type="button" data-pfx="1"${sh.fx ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"'}>Fixed page</button></div>
    <div class="row" style="margin-top:12px"><button type="button" data-pgact="back">Move back</button><button type="button" data-pgact="on">Move on</button><button type="button" data-pgact="del">Remove page</button></div>${gone}
    ${ED.host.pub ? "" : `<div class="row"><button type="button" id="edauto">Arrange again</button><button type="button" id="edoff">Automatic layout</button></div>`}`;
  return { Page: page }; }
function edCardPanels() { const L = ED.studio.layouts, z = ED.size;
  const sizes = `<label class="small">Wide</label><div class="edsz">${[["¼", 3], ["⅓", 4], ["½", 6], ["⅔", 8], ["Full", 12]].map(([t, w]) => `<button type="button" data-csw="${w}"${z.w === w ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
    <label class="small">Tall</label><div class="edsz">${[["Short", 4], ["Medium", 8], ["Tall", 12], ["Whole page", 24]].map(([t, h]) => `<button type="button" data-csh="${h}"${z.h === h ? ' class="on"' : ""}>${t}</button>`).join("")}</div>`;
  return { Cards: `${sizes}<div class="edlist edgrid">${Object.entries(L.card_types).map(([k, t]) => `<button type="button" data-card="${k}">${esc(t)}</button>`).join("")}</div>
      <label class="edfile"><input id="edimport" type="file" accept="image/*" multiple>Import images</label>`,
    Sections: `<div class="edlist edgrid">${[["mast", "Masthead"], ["toc", "Contents"], ["head", "Bottom line"], ["nums", "The numbers"], ["who", "People"], ["aff", "Affiliates"], ["sign", "Sign-off"], ["text", "Note"], ["seal", "Sealed message"], ["article", "New article"]].map(([k, t]) => `<button type="button" data-add="${k}">${esc(t)}</button>`).join("")}</div>`,
    Articles: edArticles() }; }
// The right column, as in a design program: Properties of what is selected, with Sources one tab away.
const edPropsOn = () => !edPhone() && !$("#edw").classList.contains("edsrcoff");
function edRight() { const R = $("#edr"), b = edBlock();
  if (ED.rtabSel !== ED.sel) { ED.rtabSel = ED.sel; ED.rtab = "props"; }
  const tabs = b && edPropsOn() ? `<div class="edsub edrtab" role="group" aria-label="Right column"><button type="button" data-rtab="props" aria-pressed="${ED.rtab !== "src"}">Properties</button><button type="button" data-rtab="src" aria-pressed="${ED.rtab === "src"}">Sources</button></div>` : "";
  if (tabs && ED.rtab !== "src") { const panes = ED.story ? { Story: edStoryPanel(b, ED.story) } : edBlockPanel(b), names = Object.keys(panes), cur = names.includes(ED.pop) ? ED.pop : names[0];
    R.innerHTML = tabs + `<div class="edprops">${names.length > 1 ? `<div class="edsub">${names.map(n => `<button type="button" data-popsub="${esc(n)}"${n === cur ? ' class="on"' : ""}>${esc(n)}</button>`).join("")}</div>` : ""}${panes[cur]}</div>`; return; }
  edSources(R, tabs); }
function edSources(R, tabs) { const sh = edSheet(), srcs = edSrcs(sh); if (!srcs.length) { R.innerHTML = tabs; return; }
  const cur = srcs.find(x => edKeyOf(x) === ED.srcAt) || srcs[0], key = ED.srcAt = edKeyOf(cur), els = edEls(cur);
  const top = tabs + `<div class="edsub">${srcs.map(x => `<span class="edsrc${edKeyOf(x) === key ? " on" : ""}"><button type="button" data-srctab="${esc(edKeyOf(x))}">${esc(edSrcName(x))}</button><button type="button" data-srcdel="${esc(edKeyOf(x))}" aria-label="Remove ${esc(edSrcName(x))}">✕</button></span>`).join("")}</div>`;
  if (!els) { R.innerHTML = `${top}${loaderHtml()}`; return; }
  if (!els.length) { R.innerHTML = `${top}<span class="small muted">Nothing from this source in this issue</span>`; return; }
  const el = els.find(t => t.key === ED.elAt[key]) || els[0]; ED.elAt[key] = el.key;
  const on = edOf(sh, cur, el.key), b0 = on.find(q => q.id === ED.inst[key]) || on[0], offs = el.key === "track" ? ((b0 || {}).v || {}).off || [] : ((b0 || {}).o || {}).off || [];
  const rows = (el.items || []).map(it => { const has = el.key === "art" ? on.some(b => b.a === it.key) : b0 && !offs.includes(it.key);
    return `<div class="edrow"><input type="checkbox" data-rowon="${esc(it.key)}" aria-label="Include ${esc(it.label)}"${has ? " checked" : ""}><button type="button" class="edrl" data-row="${esc(it.key)}">${esc(it.label)}${it.sub ? `<small>${esc(it.sub)}</small>` : ""}</button>${el.key === "track" ? "" : `<button type="button" data-addrow="${esc(it.key)}" aria-label="Add ${esc(it.label)} as a card">+</button>`}</div>`; });
  R.innerHTML = top + `<div class="edsub">${els.map(t => `<button type="button" data-eltab="${t.key}"${t.key === el.key ? ' class="on"' : ""}>${esc(t.label)}</button>`).join("")}</div>
    ${on.length > 1 && el.key !== "art" ? `<div class="edsub">${on.map((q, i) => `<button type="button" data-inst="${esc(q.id)}"${q === b0 ? ' class="on"' : ""}>${i + 1}</button>`).join("")}</div>` : ""}
    ${el.key === "art" ? "" : `<label class="small lc"><input type="checkbox" data-elon="1"${on.length ? " checked" : ""}> On this page</label>`}
    ${rows.length && el.key !== "track" ? `<div class="form edf"><label>Add as<select data-as="1">${edOpt(ED.studio.layouts.card_types, ED.as)}</select></label></div>` : ""}
    ${rows.length ? `<div class="edrows">${edPaged(rows, `r${key}${el.key}`, 8)}</div>` : el.key === "art" ? `<button type="button" data-add="article">New article</button>` : ""}`;
}
// A story in a section block: how it appears there, without touching the rest of the section.
function edStoryPanel(b, key) { const o = b.o || {}, one = (o.each || {})[key] || {}, L = ED.studio.layouts, tab = (edEls({ s: b.s, from: b.src || "" }) || []).find(t => t.key === "part"), it = ((tab || {}).items || []).find(q => q.key === key) || (b.stories || []).find(q => q.key === key) || {};
  const pic = one.img == null ? b.img : one.img;
  return `<h3>${esc(it.label || key)}</h3><label class="small lc"><input type="checkbox" data-simg="1"${pic ? " checked" : ""}> Image</label>
    <label class="edfile"><input id="edsfile" type="file" accept="image/*">Import image</label>${one.pic ? `<button type="button" data-story="nopic">Remove imported image</button>` : ""}
    <label class="small">Size</label><div class="edsz">${["", "2", "3", "full"].map(k => `<button type="button" data-ssize="${k}"${(one.size || "") === k ? ' class="on"' : ""}>${esc(L.story_sizes[k])}</button>`).join("")}</div>
    <label class="small">Image</label><div class="edsz">${Object.entries({ "": "As the block", ...L.card_spots }).filter(([k]) => k !== "bottom").map(([k, t]) => `<button type="button" data-sip="${k}"${(one.ip || "") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>
    <label class="small">Text</label><div class="edsz">${Object.entries({ "": "As the block", none: "None", line: "One line", short: "Short", full: "Long" }).map(([k, t]) => `<button type="button" data-slen="${k}"${(one.len || "") === k ? ' class="on"' : ""}>${esc(t)}</button>`).join("")}</div>
    <div class="row"><button type="button" data-story="up">Earlier</button><button type="button" data-story="down">Later</button><button type="button" data-story="topi"${o.top === key && o.topi ? ' class="on"' : ""}>${o.top === key && o.topi ? "Headliner this issue" : "Headliner this issue only"}</button><button type="button" data-story="top"${o.top === key && !o.topi ? ' class="on"' : ""}>${o.top === key && !o.topi ? "Headliner" : "Make headliner"}</button></div>
    <div class="row"><button type="button" data-story="spread"${one.cont >= 0 ? " disabled" : ""}>${one.cont >= 0 ? "Continues on a spread" : "Continue on a spread"}</button><button type="button" data-story="del">Remove from this section</button></div>`; }
function edPop() { const P = $("#edpop"), b = edBlock(); if (!b) ED.popOpen = false; if (!b || (edPhone() && !ED.popOpen) || edPropsOn()) { P.hidden = true; P.innerHTML = ""; return; }
  const panes = ED.story ? { Story: edStoryPanel(b, ED.story) } : edBlockPanel(b), names = Object.keys(panes), cur = names.includes(ED.pop) ? ED.pop : names[0];
  P.hidden = false; P.innerHTML = `<button type="button" class="edx" data-popx="1" aria-label="Close">✕</button>${names.length > 1 ? `<div class="edsub">${names.map(n => `<button type="button" data-popsub="${esc(n)}"${n === cur ? ' class="on"' : ""}>${esc(n)}</button>`).join("")}</div>` : ""}${panes[cur]}`; }
// An Infographic page: its block shows one graphic, drawn to the page. Pick what it is of (a saved graphic, or
// Piquet drafts one from a theater, command, country, event, trace or saved map, shaped to the page); Edit opens the
// graphics editor over the editorial, the same tools as on the Graphics page, and Done comes back here.
const edGfxBlock = sh => edIn(sh).find(b => b.k === "gfx");
function edGfxPanel(sh) {
  const G = ED.studio.gfx || {}, b = edGfxBlock(sh), g = b && b.v && b.v.g, grp = (lab, pre, xs) => (xs || []).length ? `<optgroup label="${esc(lab)}">${xs.map(x => `<option value="${pre}${esc(x.id)}">${esc(x.name)}</option>`).join("")}</optgroup>` : "";
  const cur = g ? (G.graphics || []).find(x => x.id === g) : null;
  const encp = g && g.startsWith("n:") ? (G.encyclopedia || []).find(x => x.id === g) : null;
  return `<h3>Infographic</h3>${cur || encp ? `<p class="small">${esc((cur || encp).name)}</p>` : ""}<div class="form edf"><label>Of<select data-gfxsrc="1"><option value="">Pick…</option>${grp("Saved graphics", "g:", G.graphics)}${grp("Theaters", "w:", G.theaters)}${grp("Commands", "c:", G.commands)}${grp("Events", "e:", G.events)}${grp("Traces", "t:", G.traces)}${grp("Saved maps", "m:", G.maps)}${grp("PROSE pages", "", G.encyclopedia)}</select></label>
    <label>Or a country<input type="text" data-gfxk="1" placeholder="Ukraine"></label></div>
    <div class="row"><button type="button" class="primary" data-gfxmake="1">${g ? "Make it again" : "Make it"}</button><button type="button" data-gfxedit="1"${g && !g.startsWith("n:") ? "" : " disabled"}>Edit</button></div>`;
}
async function edGfxMake(sh, src) {
  const shape = /-l$|landscape/.test(String(ED.s.page || "")) ? "landscape" : "portrait";
  let g; try { g = await post("/api/graphics/draft", { from: src, size: shape }); } catch (e) { edMsg(e.message); return; }
  const G = ED.studio.gfx = ED.studio.gfx || {}; G.graphics = [{ id: g.id, name: g.title }, ...(G.graphics || []).filter(x => x.id !== g.id)];
  edChange(() => { let b = edGfxBlock(sh); if (!b) b = edNew({ k: "gfx", v: { g: "" }, p: edFrom(sh), x: 0, y: 0, w: 12, h: 24 }); b.v = { ...(b.v || {}), g: g.id }; });
}
function edGfxEdit(id) {
  let dlg = document.getElementById("edgfx");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "edgfx"; dlg.className = "edgfx"; document.body.appendChild(dlg); }
  dlg.innerHTML = `<iframe title="Edit the infographic" src="/#graphics=${encodeURIComponent(id)}&embed=1"></iframe>`;
  if (!dlg.open) dlg.showModal();
}
addEventListener("message", e => { if (e.origin !== location.origin || !e.data || e.data.t !== "gfxdone") return;
  const dlg = document.getElementById("edgfx"); if (dlg && dlg.open) dlg.close(); if (typeof ED !== "undefined" && ED.s) edPut(); });
document.addEventListener("click", e => {
  const mk = e.target.closest("[data-gfxmake]"), ed = e.target.closest("[data-gfxedit]"); if (!mk && !ed) return;
  const sh = edSheet(), b = edGfxBlock(sh);
  if (ed) { if (b && b.v && b.v.g) edGfxEdit(b.v.g); return; }
  const root = mk.parentElement.parentElement;
  const k = ((root.querySelector("[data-gfxk]") || {}).value || "").trim(), src = k ? "k:" + k : (root.querySelector("[data-gfxsrc]") || {}).value;
  if (!src) { edMsg("Pick what the infographic is of"); return; }
  // An encyclopedia page is placed as drawn: its figures are put right in the data, not on the page.
  if (src.startsWith("n:")) { edChange(() => { let b = edGfxBlock(sh); if (!b) b = edNew({ k: "gfx", v: { g: "" }, p: edFrom(sh), x: 0, y: 0, w: 12, h: 24 }); b.v = { ...(b.v || {}), g: src }; }); return; }
  edGfxMake(sh, src);
});
function edSetType(sh, t) { edChange(() => { sh.t = t; const a = edFrom(sh), start = { cover: { k: "mast", id: edId("b") }, contents: { k: "toc", title: "Contents" }, people: { k: "who", title: "Contributors", v: { ids: [] } }, affiliates: { k: "aff" }, back: { k: "sign" }, infographic: { k: "gfx", v: { g: "" }, x: 0, y: 0, w: 12, h: 24 } }[t];
    if (start && !edReal(sh).length) { edNew({ ...start, p: a }); edFit(sh); } }); }
// Each set-up panel's tabs. Design is the whole issue's look; Page is this page, its spots among it.
function edPanes(T) {
  if (T === "Design") { const I = edIssue(); return { Layouts: edLayoutPanels().Layouts, Style: I.Style, Tones: I.Tones }; }
  if (T === "Page") return { ...edPagePanels(), Spots: edLayoutPanels().Spots };
  if (T === "Filter") return edFilterPanels();
  if (T === "Pages") { const pg = edPagePanels(); return { Pages: edPagesPane(), "This page": pg.Page, Spots: edLayoutPanels().Spots }; }
  if (T === "Elements") return edCardPanels();
  if (T === "Photos") return { Photos: edPhotos() };
  if (T === "Live data") return { "Live data": edLivePane() };
  if (T === "Send") return { Send: edSendStep() };
  const I = edIssue(); delete I.Style; delete I.Tones;
  return { ...(ED.host.pub ? { Issue: edStart() } : {}), ...I, People: edPeople(), "Leave out": edFilterPanels().Filter };
}
/* ----- the menu bar and help bar, as in the rest of the Studio ----- */
function edChrome() {
  const M = $("#edmbar"); if (M && !M.childElementCount) {
    M.innerHTML = ["File", "Edit", "Object", "Page", "View", "Window", "Help"].map(n => `<button type="button" data-edmb="${n}" aria-haspopup="menu">${n}</button>`).join("") + `<span class="spacer"></span><button type="button" class="stfqa" data-edmbfind aria-label="Find a tool or setting">Find <kbd>/</kbd></button>`;
    M.onclick = e => { if (e.target.closest("[data-edmbfind]")) { $("#edfind").focus(); return; } const b = e.target.closest("[data-edmb]"); if (!b) return; const r = b.getBoundingClientRect(); stMenu(r.left, r.bottom + 2, edMenus()[b.dataset.edmb](), b); };
  }
  const h = $("#edhelp"); if (!h) return; h.hidden = !STF.help;
  const b = edBlock();
  h.innerHTML = ED.tool === "text" ? "<b>Drag</b> a box on the page, or <b>click</b> a space, and type | <b>Esc</b> or <b>V</b> gives the pointer back"
    : ED.tab === "Live data" ? "<b>Tap</b> a card to place it in the spot picked, or the next free one"
    : b ? "<b>Drag</b> to move it | <b>Drag</b> an edge to size it | <b>Arrow keys</b> nudge it | <b>Delete</b> removes it | <b>Right-click</b> for more"
    : "<b>Click</b> a block to select it | <b>Drag</b> a story or card onto the page | <b>/</b> finds any tool | <b>?</b> lists the keys";
}
function edMenus() {
  const act = name => { const a = ED_ACTS.find(x => x[0] === name); return () => a && a[1](); }, it = (label, key) => ({ label, key, run: act(label) }), pane = T => () => { ED.tab = T; edArm(""); edDraw(); };
  const b = edBlock();
  return {
    File: () => [it("Update editorial"), it("Read"), it("History of saved versions"), it("Revert"), "-", it("Calculate size"), "-", { label: "Send…", run: pane("Send") }, { label: "Done", run: () => $("#eddone").click() }],
    Edit: () => [it("Undo", "Ctrl Z"), it("Redo", "Ctrl Y"), "-", { label: "Delete", key: "Del", off: !b, run: () => { const d = new KeyboardEvent("keydown", { key: "Delete", bubbles: true }); $("#edstudio").dispatchEvent(d); } },
      { label: "Find a tool or setting…", key: "/", run: () => $("#edfind").focus() }],
    Object: () => b ? [{ label: "Settings of this block", run: () => { if ($("#edw").classList.contains("edsrcoff")) $("#edsrcs").click(); } }, "-", it("Swap when dropped"), it("Move along when dropped")] : [{ label: "Select a block first", off: true }],
    Page: () => [it("Add page"), { label: "New infographic page", run: edAddGfxPage }, { label: "Pages…", run: pane("Pages") }, { label: "This page…", run: () => { ED.tab = "Pages"; ED.sub.Pages = "This page"; edDraw(); } }, it("Auto layout"), "-", { label: "Live data…", run: pane("Live data") }, { label: "Elements…", run: pane("Elements") }],
    View: () => [it("One page"), it("Spreads"), it("Grid view"), "-", it("Zoom in"), it("Zoom out"), it("Fit the page"), "-", it("Live preview"), it("Sources column"),
      { label: (STF.help ? "Hide" : "Show") + " the help bar", run: () => { stHelpToggle(); edChrome(); } }],
    Window: () => ED_TOOLS.filter(t => typeof t !== "string").map(t => ({ label: t[1], run: () => $(`#edrail [data-tool="${t[0]}"]`).click() })),
    Help: () => [{ label: "Learn the Studio", run: () => { $("#edstudio").close(); openTour(false, { learn: true }); } }, { label: "Shortcuts", key: "?", run: () => $("#edkeysbtn").click() }] };
}
/* ----- Find: every tool, panel, setting and action by its name, and the ⋯ menu ----- */
const ED_ACTS = [["Add page", () => edAddPage()], ["Undo", () => $("#edundo").click()], ["Redo", () => $("#edredo").click()], ["Update editorial", () => $("#edupdate").click()],
  ["Revert", () => $("#edrevert").click()], ["Calculate size", () => edCalc()], ["Read", () => $("#edread").click()], ["Spreads", () => edView("book")], ["Grid view", () => edView("all")], ["One page", () => edView("focus")],
  ["Live preview", () => edLiveSet(!ED.live)], ["Swap when dropped", () => $('#eddrop [data-drop="swap"]').click()], ["Move along when dropped", () => $('#eddrop [data-drop="shift"]').click()],
  ["Auto layout", () => edFindGo("Design", "Layouts", "Auto layout")], ["Zoom in", () => edZoom("in")], ["Zoom out", () => edZoom("out")], ["Fit the page", () => edZoom(1)], ["Sources column", () => $("#edsrcs").click()],
  // every save of the dossier or publication is a revision; restoring one closes the studio and opens the saved copy.
  ["History of saved versions", () => { const h = ED.host, k = h.pub ? "pub" : "dossier", id = h.pub ? (h.p || {}).id : h.dossier; if (!id) { edMsg("Save it first: history starts at the first save."); return; }
    edHistory(k, id, h.name || "this editorial", async () => { ED.host.put(JSON.parse(ED.before)); $("#edstudio").close(); if (view() === "dossiers") await loadDossiers(id); else if (view() === "pubs") await loadPubs(); }); }]];
const ED_PANES = ["Design", "Pages", "Issue", "Send", "Elements", "Photos", "Live data"];
// Pages: every page as a card, in order. A tap opens it; the one open can move back or on, or go.
function edPagesPane() { const L = ED.studio.layouts, cur = edSheet(), P = edPlan(); let a = 0;
  const cards = edSheets().map(sh => { const at = a; a += sh.n; const nm = (L.page_types || {})[sh.t] || "Blank";
    return `<button type="button" class="edpgc${sh === cur ? " on" : ""}" data-gopg="${at}" aria-pressed="${sh === cur}" aria-label="${sh.n > 1 ? `Pages ${at + 1} to ${at + sh.n}` : `Page ${at + 1}`}, ${esc(nm)}">${edMini(edOn(at).map(b => [b.x, b.y, b.w, b.h]))}<span>${sh.n > 1 ? `${at + 1}–${at + sh.n}` : at + 1} · ${esc(nm)}</span></button>`; }).join("");
  return `<div class="edpgg">${cards}<button type="button" class="edpgc edphup" data-pgadd="1">+<span>Add page</span></button></div>
    <div class="row"><button type="button" data-pgact="back">Move back</button><button type="button" data-pgact="on">Move on</button><button type="button" data-pgact="del">Remove page</button></div>
    <p class="small">${P.pages} page${P.pages === 1 ? "" : "s"}</p>`; }
/* ----- Live data: the blocks that fill themselves from Piquet each issue, as cards with a small picture of what each
   draws, grouped by kind. A tap places the block in the spot picked (or the next free one). */
const ED_LIVE_PIC = {
  map: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#AAD3DF"/><path d="M6 24c4-9 9-14 17-14s13 6 19 3v16H6z" fill="#F3EEE4"/><circle cx="20" cy="16" r="2.6" fill="#D0312D"/><circle cx="31" cy="20" r="2.6" fill="#2E6FD8"/>',
  table: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#fff"/><rect x="1" y="1" width="46" height="6" fill="#C9D3DF"/><g fill="#8A94A3"><rect x="4" y="11" width="16" height="2.5"/><rect x="28" y="11" width="10" height="2.5"/><rect x="4" y="17" width="20" height="2.5"/><rect x="28" y="17" width="7" height="2.5"/><rect x="4" y="23" width="14" height="2.5"/><rect x="28" y="23" width="12" height="2.5"/></g>',
  counts: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#fff"/><text x="5" y="21" font-size="14" font-weight="800" fill="#16191D">120</text><rect x="31" y="9" width="5" height="16" fill="#D0312D"/><rect x="38" y="14" width="5" height="11" fill="#8A94A3"/>',
  calendar: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#fff"/><rect x="1" y="1" width="46" height="7" fill="#D0312D"/><g fill="#C9D3DF">' + [0, 1, 2, 3, 4, 5].map(c => [0, 1, 2].map(r => `<rect x="${4 + c * 7}" y="${11 + r * 6.5}" width="5" height="4.5"/>`).join("")).join("") + '</g><rect x="18" y="17.5" width="5" height="4.5" fill="#2E6FD8"/>',
  elections: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#fff"/><rect x="4" y="8" width="26" height="6" fill="#2E6FD8"/><rect x="30" y="8" width="14" height="6" fill="#D0312D"/><rect x="4" y="19" width="18" height="6" fill="#D0312D"/><rect x="22" y="19" width="22" height="6" fill="#2E6FD8"/>',
  reports: '<rect x="8" y="1" width="32" height="30" rx="2" fill="#fff"/><rect x="12" y="5" width="20" height="3.5" fill="#16191D"/><g fill="#C9D3DF"><rect x="12" y="12" width="24" height="2.2"/><rect x="12" y="16.5" width="24" height="2.2"/><rect x="12" y="21" width="18" height="2.2"/></g>',
  profiles: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#fff"/><circle cx="12" cy="13" r="5.5" fill="#C9D3DF"/><rect x="5" y="21" width="14" height="6" rx="3" fill="#C9D3DF"/><g fill="#8A94A3"><rect x="23" y="8" width="20" height="3"/><rect x="23" y="14" width="16" height="2.5"/><rect x="23" y="19" width="18" height="2.5"/></g>',
  news: '<rect x="1" y="1" width="46" height="30" rx="2" fill="#fff"/><rect x="4" y="4" width="40" height="5" fill="#16191D"/><rect x="4" y="12" width="17" height="15" fill="#C9D3DF"/><g fill="#8A94A3"><rect x="24" y="12" width="20" height="2.5"/><rect x="24" y="17" width="20" height="2.5"/><rect x="24" y="22" width="14" height="2.5"/></g>' };
const ED_LIVE_GROUPS = [["Maps", "map"], ["Tables", "table"], ["Counts", "counts"], ["Calendar", "calendar"], ["Elections", "elections"], ["Reports", "reports"], ["Profiles", "profiles"], ["News", "news"]];
// Which group a block and its element belong to, and the picture it gets.
function edLiveKind(sec, el) { const k = sec.key, e = el.key;
  if (k.startsWith("rp:")) return "reports"; if (k.startsWith("pf:")) return "profiles";
  if (/^cal_/.test(e) || /cal/.test(k)) return "calendar"; if (/^vote_|elex/.test(e) || /elex/.test(k)) return "elections";
  if (/map/.test(e) || e === "heat" || /dep_map/.test(e)) return "map"; if (/table|dep_both|^bal_|^com_/.test(e)) return "table";
  if (e === "nums" || /count/.test(k)) return "counts"; return "news"; }
function edLivePane() {
  const secs = edExtras().filter(Boolean), placed = edPicks().placed, groups = {};
  secs.forEach(sec => (sec.tabs || [{ key: "part", label: sec.label }]).forEach(el => { if (el.key === "part" && sec.tabs && sec.tabs.length > 1 && (el.items || []).length) return;
    const g = edLiveKind(sec, el); (groups[g] = groups[g] || []).push({ sec, el }); }));
  const card = ({ sec, el }) => { const name = el.label && el.label !== sec.label ? `${sec.label}: ${el.label}` : sec.label, on = placed.has(el.key) || placed.has(sec.key);
    return `<button type="button" class="edlive${on ? " on" : ""}" data-live="${esc(sec.key)}|${esc(el.key)}" title="${esc(name)}" aria-label="${esc(name)}${on ? ", on these pages" : ""}"><svg viewBox="0 0 48 32" aria-hidden="true">${ED_LIVE_PIC[edLiveKind(sec, el)]}</svg><span>${esc(name)}</span></button>`; };
  const out = ED_LIVE_GROUPS.filter(([, g]) => (groups[g] || []).length).map(([l, g]) => `<h3>${l}</h3><div class="edliveg">${groups[g].map(card).join("")}</div>`).join("");
  return out || `<p class="small muted">Nothing to show yet.</p>`;
}
/* ----- Photos: a grid of cards, as in a design program. Upload first, then the pictures already on these pages
   (to use again), then the pictures Piquet holds for the stories this page draws on. Held only: nothing downloads. */
function edPhotos() { const seen = new Set(), used = [], held = [];
  edPlan().blocks.forEach(b => { const src = (b.v || {}).src; if (src && src.startsWith("data:") && !seen.has(src)) { seen.add(src); used.push(src); } });
  for (const x of edSrcs(edSheet())) for (const el of edEls(x) || []) (el.items || []).forEach((it, i) => { if (it.u && !seen.has(it.u) && held.length < 48) { seen.add(it.u); held.push({ x, it, i }); } });
  ED.ph = { used, held };
  const card = (k, i, img, cap) => `<button type="button" class="edph" data-ph="${k}:${i}" title="${esc(cap)}" aria-label="${esc(cap)}">${img}${cap ? `<span>${esc(cap)}</span>` : ""}</button>`;
  return `<div class="edphg"><button type="button" class="edph edphup" data-phup="1">${edIco("image")}<span>Upload</span></button>
    ${used.map((src, i) => card("u", i, `<img src="${esc(src)}" alt="">`, "")).join("")}</div>
    ${held.length ? `<h3>From the stories</h3><div class="edphg">${held.map((q, i) => card("h", i, `<img loading="lazy" alt="" src="/api/pic?held=1&id=${encodeURIComponent(q.it.key || "")}&u=${encodeURIComponent(q.it.u)}" onerror="this.parentNode.remove()">`, q.it.label || "")).join("")}</div>` : ""}`; }
// Photos: the browser over the pictures already on these pages, those Piquet holds for this page's stories and its
// stories now, with Upload from this device; a story's picture goes in as its card, so its credit stays with it.
async function edPicPick(sp) {
  edPhotos();
  const extra = [...ED.ph.used.map((src, i) => ({ id: "u" + i, title: "On these pages", sub: "", thumb: src, preview: src, tags: { Where: "On these pages" }, data: { used: src } })),
    ...ED.ph.held.map((q, i) => ({ id: "h" + i, title: q.it.label || "Story", sub: q.it.by || "", ts: q.it.ts || 0, tags: { Where: "This page's stories" },
      thumb: `/api/pic?held=1&id=${encodeURIComponent(q.it.key || "")}&u=${encodeURIComponent(q.it.u)}`, data: { q } }))];
  const r = await pickPicture({ title: "Photos", extra, rawUpload: true, lib: true, keep: x => x.data && (x.data.used || x.data.q) });
  if (!r) return;
  if (r.upload) { ED.spot = sp; $("#edpick").click(); return; }
  if (sp) ED.spot = sp;
  const d = (r.item || {}).data || {};
  if (d.used) return edAdd({ k: "pic", v: { src: d.used, cap: "", fit: "cover" } });
  if (d.q) return edAdd(edCardOf(d.q.x, d.q.it, d.q.i, "image"));
  if ((r.item || {}).data && r.item.data.libk) return edAdd({ k: "pic", v: { src: r.url, cap: "", cr: r.credit, fit: "contain" } });
  edAdd({ k: "pic", v: { src: r.url, cap: r.credit ? `Picture: ${r.credit}` : "", fit: "cover" } });
}
// A tap puts it in the spot it was asked for, or else the selected empty spot or the next free place on the page.
// Edit picture: the shared editor's crop, light and turn; the edited copy takes the picture's place.
async function edPicEdit(b) { const data = await picEdit((b.v || {}).src); if (!data) return;
  try { const img = await edShrink(await (await fetch(data)).blob()); edChange(() => { b.v = { ...b.v, src: img }; }); } catch (e) { edMsg(e.message); } }
// Pictures from this computer, from Upload or dropped on a page: their credit asked once, then placed.
async function edPicFiles(files, sp) { const all = await Promise.all(files.map(edShrink)), cr = await picCredit();
  edPlace(sp && files.length === 1 ? edTrim(sp, 10) : sp, all.map(img => ({ k: "pic", v: { src: img, cap: "", cr, fit: "cover" } }))); }
function edPhotoUse(k) { const [w, i] = k.split(":"), q = (ED.ph[w === "u" ? "used" : "held"] || [])[+i]; if (!q) return;
  edAdd(w === "u" ? { k: "pic", v: { src: q, cap: "", fit: "cover" } } : edCardOf(q.x, q.it, q.i, "image")); }
function edFindAll() { const out = [], P = new DOMParser();
  ED_TOOLS.filter(t => typeof t !== "string").forEach(t => out.push({ label: t[1], where: "Tool", go: () => $(`#edrail [data-tool="${t[0]}"]`).click() }));
  ED_ACTS.forEach(([l, f]) => out.push({ label: l, where: "Action", go: f }));
  for (const T of ED_PANES) { let panes; try { panes = edPanes(T); } catch (_) { continue; }
    for (const [sub, html] of Object.entries(panes)) { const where = sub === T ? T : `${T} › ${sub}`, seen = new Set([sub]);
      if (sub !== T) out.push({ label: sub, where: T, go: () => edFindGo(T, sub) });
      // An inert copy: nothing in it loads or runs. Headings, field names and buttons, as the panel shows them.
      P.parseFromString(html || "", "text/html").querySelectorAll("h3, label, button").forEach(el => {
        const txt = (el.tagName === "LABEL" ? [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(" ") : el.textContent).replace(/\s+/g, " ").trim();
        if (txt.length < 3 || txt.length > 48 || !/[a-z]{3}/i.test(txt) || seen.has(txt)) return; seen.add(txt); out.push({ label: txt, where, go: () => edFindGo(T, sub, txt) }); }); } }
  return out; }
function edFindGo(T, sub, txt) { edMenuOff(); edArm(""); ED.tab = T; ED.sub[T] = sub; edDraw(); if (!txt) return;
  const el = [...$("#edpanel").querySelectorAll("h3, label, button")].find(x => x.textContent.replace(/\s+/g, " ").trim().startsWith(txt)); if (!el) return;
  el.scrollIntoView({ block: "center" }); el.classList.add("edflash"); setTimeout(() => el.classList.remove("edflash"), 1600);
  const f = el.matches("label") && el.querySelector("input:not([type=checkbox]), select, textarea"); if (f) f.focus(); }
function edFindShow() { const q = $("#edfind").value.trim().toLowerCase(), R = $("#edfindr"); if (!q) { R.hidden = true; return; }
  ED.findAll = ED.findAll || edFindAll();
  const words = q.split(/\s+/), score = x => { const l = x.label.toLowerCase(), w = x.where.toLowerCase(); if (!words.every(k => l.includes(k) || w.includes(k))) return -1; return (l.startsWith(q) ? 3 : l.includes(q) ? 2 : 1) + (x.where === "Tool" || ED_PANES.includes(x.where) ? 0.5 : 0); };
  ED.found = ED.findAll.map(x => [score(x), x]).filter(([s]) => s >= 0).sort((a, b) => b[0] - a[0]).slice(0, 12).map(([, x]) => x); ED.fi = 0;
  R.innerHTML = ED.found.map((x, i) => `<button type="button" role="option" data-fi="${i}"${i === 0 ? ' class="on"' : ""}><span>${esc(x.label)}</span><small>${esc(x.where)}</small></button>`).join("") || `<p class="small muted">Nothing by that name</p>`; R.hidden = false; }
function edFindPick(i) { const x = (ED.found || [])[i]; if (!x) return; $("#edfind").value = ""; $("#edfindr").hidden = true; $("#edfind").blur(); x.go(); }
/* ----- Keyboard shortcuts, from the page or the panels (not while typing, except Ctrl+Enter) ----- */
const ED_KEYS = [["N", "A new article in the next empty spot"], ["T", "Text box: drag a box on the page and type"], ["P", "Add a page"], ["[  ]", "Previous and next page"], ["+  −", "Zoom in and out (or pinch, or Ctrl and the wheel)"], ["0", "Fit the page to the window"], ["/", "Find a tool or setting"],
  ["Ctrl+Enter", "Update editorial"], ["Ctrl+Z", "Undo"], ["Ctrl+Shift+Z  or  Ctrl+Y", "Redo"], ["D", "Duplicate the selected block"],
  ["Delete", "Remove the selected block"], ["Arrows", "Nudge the selected block"], ["Esc", "Let go of the selection, or put a tool down"], ["?", "These shortcuts"]];
function edShort(k, ctrl, sh) { if (!k) return false; const l = k.toLowerCase();
  if (ctrl && k === "Enter") { if (!$("#edupdate").disabled) $("#edupdate").click(); return true; }
  if (ctrl) return false;
  if (k === "/") { if (edPhone()) $(".edtop").classList.add("edfinding"); $("#edfind").focus(); return true; }
  if (k === "?") { edKeysOpen(); return true; }
  if (l === "n" && !sh) { edFlow("article", edNextSpot() || null); return true; }
  if (l === "p" && !sh) { edAddPage(); return true; }
  if (l === "t" && !sh) { edArm(ED.tool === "text" ? "" : "text"); return true; }
  if (k === "[" || k === "]") { edSend({ step: k === "[" ? -1 : 1 }); return true; }
  if (k === "+" || k === "=") { edZoom("in"); return true; }
  if (k === "-") { edZoom("out"); return true; }
  if (k === "0") { edZoom(1); return true; }
  return false; }
// Zoom: the page frame keeps the size (1 is fitted to the window); this shows it and asks for another.
// Page, Spreads, or Grid view: every page at once, a tap on one opens it.
function edView(v) { ED.view = v; edSend({ view: v }); edBar(); }
function edZoom(how) { edSend({ uz: how }); }
function edZoomShow(v) { ED.uz = v || 1; const f = $("#edzfit"); f.textContent = ED.uz > 1 ? `${Math.round(ED.uz * 100)}%` : "Fit"; f.classList.toggle("on", ED.uz > 1); $("#edzout").disabled = ED.uz <= 1; $("#edzin").disabled = ED.uz >= 4; const r = $("#edzr"); if (r && document.activeElement !== r) r.value = Math.round(ED.uz * 100); }
function edKeysOpen() { const d = $("#edkeysdlg");
  $("#edkeysb").innerHTML = `<dl class="edkeys">${ED_KEYS.map(([k, t]) => `<dt>${k.split(/\s{2}/).map(x => x === "or" ? " or " : `<kbd>${esc(x)}</kbd>`).join("")}</dt><dd>${esc(t)}</dd>`).join("")}</dl>`;
  if (!d.open) d.showModal(); }
function edFindBind() { const F = $("#edfind"), R = $("#edfindr");
  F.onfocus = () => { ED.findAll = null; };
  F.oninput = edFindShow;
  F.onkeydown = e => { const n = (ED.found || []).length;
    if (e.key === "Escape") { e.preventDefault(); F.value = ""; R.hidden = true; F.blur(); return; }
    if (e.key === "Enter") { e.preventDefault(); return edFindPick(ED.fi || 0); }
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && n) { e.preventDefault(); ED.fi = (ED.fi + (e.key === "ArrowDown" ? 1 : n - 1)) % n; R.querySelectorAll("[data-fi]").forEach(b => b.classList.toggle("on", +b.dataset.fi === ED.fi)); } };
  R.onpointerdown = e => { const b = e.target.closest("[data-fi]"); if (b) { e.preventDefault(); edFindPick(+b.dataset.fi); } };
  F.onblur = () => setTimeout(() => { R.hidden = true; }, 150);
  $("#edstudio").addEventListener("keydown", e => { if (e.target.closest("dialog") !== $("#edstudio")) return;
    const typing = e.target.matches("input:not([type=checkbox]):not([type=radio]):not([type=range]), textarea, select, [contenteditable]");
    if (typing && !((e.ctrlKey || e.metaKey) && e.key === "Enter")) return;
    if (edShort(e.key, e.ctrlKey || e.metaKey, e.shiftKey)) e.preventDefault(); });
  $("#edkeysx").onclick = () => $("#edkeysdlg").close(); $("#edkeysbtn").onclick = edKeysOpen;
  const M = $("#edmorem"), B = $("#edmore"), shut = () => { M.hidden = true; B.setAttribute("aria-expanded", "false"); };
  B.onclick = e => { e.stopPropagation(); const on = M.hidden; M.hidden = !on; B.setAttribute("aria-expanded", String(on)); };
  $("#edstudio").addEventListener("click", e => { if (!M.hidden && !e.target.closest(".edmorew")) shut(); });
  M.addEventListener("click", e => { if (e.target.closest("button:not([data-drop])")) shut(); }); }
/* ----- Phone: a bar along the bottom (Add, Pages, Selected, Set up, Find), each opening a sheet from the bottom ----- */
const edPhone = () => matchMedia("(max-width: 699px)").matches;
const ED_BOT = [["add", "Add"], ["pages", "Pages"], ["sel", "Selected"], ["setup", "Set up"], ["find", "Find"]];
function edBotDraw() { const B = $("#edbot"); if (!B) return; const on = k => k === "sel" ? !!ED.popOpen : k === "find" ? $(".edtop").classList.contains("edfinding") : ED.sheet === k;
  const ic = { add: `<b class="edplus">+</b>`, pages: edIco("page"), sel: edIco("select"), setup: edIco("issue"), find: ICON.search };
  B.innerHTML = ED_BOT.map(([k, t]) => `<button type="button" data-bot="${k}"${on(k) ? ' class="on"' : ""}${k === "sel" && !edBlock() ? " disabled" : ""} aria-pressed="${on(k)}">${ic[k]}<span>${t}</span></button>`).join(""); }
const edGroup = g => { const i = ED_TOOLS.indexOf(g), out = []; for (let j = i + 1; j < ED_TOOLS.length && typeof ED_TOOLS[j] !== "string"; j++) out.push(ED_TOOLS[j]); return out; };
function edSheetDraw() { const S = $("#edsheet"), k = ED.sheet; if (!k || !edPhone()) { S.hidden = true; return; } S.hidden = false;
  const head = t => `<div class="edsheeth"><b>${t}</b><span class="spacer"></span><button type="button" class="ghost" data-sheetx="1" aria-label="Close">✕</button></div>`;
  if (k === "add" || k === "setup") { const g = k === "add" ? "Add" : "Set up";
    S.innerHTML = head(g) + `<div class="edsheetg">${edGroup(g).map(t => `<button type="button" data-tool="${t[0]}"${t[2] ? ` data-pane="${t[2]}"` : ""}>${edIco(t[0])}<span>${t[1]}</span></button>`).join("")}</div>`; }
  if (k === "pages") { const P = edPlan();
    S.innerHTML = head("Pages") + `<button type="button" data-edgrid="1">Grid view</button><div class="edpgs" id="edpgs">${Array.from({ length: P.pages }, (_, i) => `<button type="button" data-gop="${i}" data-pgi="${i}"${i === ED.page ? ' class="on"' : ""} aria-label="Page ${i + 1}">${edMini(edOn(i).map(b => [b.x, b.y, b.w, b.h]))}<small>${i + 1}</small></button>`).join("")}<button type="button" class="edpgadd" data-addpage="1" aria-label="Add page">+</button></div>`; } }
// One page (with the pages it spans) to another place, in one step that Undo takes back.
function edMoveSheet(sh, to) { const rows = edSheets(), i = rows.indexOf(sh); if (i < 0 || to === i || to < 0 || to >= rows.length) return;
  const starts = rows.map(r => edFrom(r)), order = rows.slice(); order.splice(i, 1); order.splice(to, 0, sh);
  edChange(x => { const P = x.plan, at = new Map(); let n = 0; order.forEach(r => { at.set(r, n); n += r.n; });
    P.blocks.forEach(q => { const k = rows.findIndex((r, j) => q.p >= starts[j] && q.p < starts[j] + r.n); if (k >= 0) q.p = at.get(rows[k]) + (q.p - starts[k]); });
    P.sheets = order; ED.page = at.get(sh); }); }
function edPhoneBind() { const S = $("#edsheet"), B = $("#edbot"), T = $(".edtop");
  B.onclick = e => { const b = e.target.closest("[data-bot]"); if (!b || b.disabled) return; const k = b.dataset.bot;
    if (k === "find") { const on = T.classList.toggle("edfinding"); if (on) $("#edfind").focus(); edBotDraw(); return; }
    if (k === "sel") { ED.popOpen = !ED.popOpen; ED.sheet = null; } else { ED.sheet = ED.sheet === k ? null : k; ED.popOpen = false; }
    if (ED.tab) ED.tab = null; edDraw(); };
  // Holding a page picks it up; let go over another to put it there. A quick touch goes to it; a slide scrolls.
  let D = null;
  S.addEventListener("pointerdown", e => { const b = e.target.closest("[data-pgi]"); if (!b) return; const G = $("#edpgs");
    D = { i: +b.dataset.pgi, b, x: e.clientX, y: e.clientY, ly: e.clientY, G, t: setTimeout(() => { if (D && !D.scroll) { D.on = true; b.classList.add("edhold"); try { navigator.vibrate && navigator.vibrate(12); } catch (_) {} } }, 350) }; });
  S.addEventListener("pointermove", e => { if (!D) return;
    if (!D.on) { if (D.scroll || Math.abs(e.clientX - D.x) + Math.abs(e.clientY - D.y) > 10) { clearTimeout(D.t); D.scroll = true; D.G.scrollTop -= e.clientY - D.ly; D.ly = e.clientY; } return; }
    e.preventDefault(); const o = document.elementFromPoint(e.clientX, e.clientY), q = o && o.closest("[data-pgi]");
    S.querySelectorAll(".to").forEach(x => x.classList.remove("to")); if (q && q !== D.b) q.classList.add("to"); D.to = q ? +q.dataset.pgi : null; });
  const up = () => { if (!D) return; clearTimeout(D.t); const d = D; D = null; if (!d.on && !d.scroll) return; ED.noTap = Date.now();
    if (d.on && d.to != null && d.to !== d.i) { edMoveSheet(edSheet(d.i), edSheets().indexOf(edSheet(d.to))); } edSheetDraw(); };
  S.addEventListener("pointerup", up); S.addEventListener("pointercancel", up);
  S.addEventListener("click", e => { if (Date.now() - (ED.noTap || 0) < 400) { e.preventDefault(); e.stopPropagation(); return; }
    const t = e.target.closest("button"); if (!t) return;
    if (t.dataset.sheetx) { ED.sheet = null; edDraw(); return; }
    if (t.dataset.edgrid) { ED.sheet = null; edDraw(); edView("all"); return; }
    if (t.dataset.addpage) { e.stopPropagation(); edAddPage(); setTimeout(edSheetDraw, 0); return; }
    if (t.dataset.tool || t.dataset.gop != null) { ED.sheet = null; setTimeout(edDraw, 0); } }, true);
  T.addEventListener("focusout", e => { if (!T.contains(e.relatedTarget)) setTimeout(() => { if (!T.contains(document.activeElement)) { T.classList.remove("edfinding"); edBotDraw(); } }, 200); });
  matchMedia("(max-width: 699px)").addEventListener("change", () => { ED.sheet = null; ED.popOpen = false; T.classList.remove("edfinding"); edDraw(); }); }
// This page lives in Pages, and what the issue leaves out in Issue: older names open there.
const ED_PANE_HOME = { Page: ["Pages", "This page"], Filter: ["Issue", "Leave out"] };
function edPaneHome() { const h = ED_PANE_HOME[ED.tab]; if (!h) return; const sub = ED.sub[ED.tab]; ED.tab = h[0]; ED.sub[h[0]] = sub === "Spots" ? "Spots" : h[1]; }
function edDraw() {
  edPaneHome(); const s = ED.s; if (!s || !s.plan || !ED.meta) return; edBar(); edRail(); edBotDraw(); edSheetDraw(); edChrome();
  const P = $("#edpanel"), W = $("#edw"), T = ED.tab; W.classList.toggle("edleft", !!T);
  edCtx(); edStrip(); P.classList.toggle("pkdock", T === "Library"); if (!T) P.innerHTML = "";
  if (T === "Library") { $("#edlt").textContent = PK.o.mode === "source" ? "Sources" : "Stories"; pkDraw(); }
  else if (T) { const panes = edPanes(T);
    const names = Object.keys(panes), cur = names.includes(ED.sub[T]) ? ED.sub[T] : names[0]; $("#edlt").textContent = T;
    P.innerHTML = (names.length > 1 ? `<div class="edsub">${names.map(n => `<button type="button" data-sub="${esc(n)}"${n === cur ? ' class="on"' : ""}>${esc(n)}</button>`).join("")}</div>` : "") + panes[cur]; }
  edRight(); edPop();
}
const edSoft = () => { const a = document.activeElement; if ($("#edw").contains(a) && a.matches("textarea, input:not([type=checkbox]):not([type=file])")) ED.pend = true; else edDraw(); };
// A preset edited and updated is the editor's own from then on: Custom, set as the preset was, so it looks the same.
function edCustom() { const s = ED.s, P = ED.host.pub ? null : (ED.studio.layouts.presets || {})[s.preset]; if (!P || s.preset === "custom") return;
  for (const k of ["sections", "page", "detail", "sources", "breaks", "order"]) if (P[k] !== undefined) s[k] = JSON.parse(JSON.stringify(P[k]));
  Object.assign(s, { preset: "custom", modes: {}, sizes: {}, views: {}, joins: [], alone: [] }); }
function edUpdate() { if (ED.dirty) { edCustom(); edPut(); } ED.vers.push(JSON.stringify(ED.s)); if (ED.vers.length > 12) ED.vers.splice(1, 1); ED.dirty = false; edBar(); edLoad(); }
// Revert drops what was done since the last Update editorial, and with nothing waiting, that update.
function edRevert() { if (!ED.dirty && ED.vers.length > 1) ED.vers.pop();
  ED.s = JSON.parse(ED.vers[ED.vers.length - 1]); if (!ED.s.plan) ED.s.plan = { auto: true }; Object.assign(ED, { sel: null, story: null, dirty: false }); edPut(); edBar(); edLoad(); }
async function edCalc() { const m = $("#edsize"), b = $("#edcalc"), n = ED.total, size = k => k < 1048576 ? `${Math.max(1, Math.round(k / 1024))} KB` : `${(k / 1048576).toFixed(1)} MB`, pages = `${n} page${n === 1 ? "" : "s"}`;
  m.textContent = "Calculating…"; b.disabled = true;
  try { const pdf = await ED.host.fetch("pdf"), real = ((await pdf.text()).match(/\/Type\s*\/Page[^s]/g) || []).length || n, cap = ED.studio.push_max || 0;
    m.textContent = `${real} page${real === 1 ? "" : "s"} · ${size(pdf.size)} PDF` + (cap && pdf.size > cap ? ` · over the ${size(cap)} a push carries: sent without its pictures, or as the text file` : ""); }
  catch (e) { try { m.textContent = `${pages} · about ${size((await ED.host.fetch("html")).size)}`; } catch (_) { m.textContent = e.message; } }
  b.disabled = false; }
/* ----- No drop-downs: every <select> the studio draws shows as chips or a search with its matches on show;
   the shared helper in chips.js does it on every page (the select stays hidden and a pick fires change). */
function edBind() {
  const P = $("#edw"), B = () => edBlock(), saveP = () => post("/api/people", { people: ED.studio.people }).then(r => { ED.studio.people = r.people; }).catch(e => edMsg(e.message));
  P.addEventListener("focusout", () => { if (ED.pend) { ED.pend = false; setTimeout(edDraw, 0); } });
  const row = (k, sh = edSheet()) => { const x = edSrcs(sh).find(q => edKeyOf(q) === ED.srcAt), el = (edEls(x) || []).find(t => t.key === ED.elAt[ED.srcAt]); return { x, el, sh, it: ((el || {}).items || []).find(q => q.key === k), i: ((el || {}).items || []).findIndex(q => q.key === k) }; };
  const each = (b, k, f) => { const o = (b.o = b.o || {}); o.each = o.each || {}; o.each[k] = { ...(o.each[k] || {}), ...f }; };
  P.addEventListener("click", e => {
    const t = e.target.closest("button"); if (!t) return; const D = t.dataset, b = B(), s = ED.s;
    if (D.tool) { const k = D.tool, sel = b && b.k === "slot" ? edSpotOf(b) : null;
      if (k === "auto") { if (edPlan().blocks.some(q => q.k !== "part" && q.k !== "head") && !confirm("Replace these pages with an automatic layout? Undo brings them back.")) return; return edAuto(); }
      if (k === "image") return edFlow("image", sel);
      if (k === "draw") return edArm(inkIsTool(ED.tool) ? "" : "pen");
      if (k === "text" && !sel) return edArm(ED.tool === "text" ? "" : "text");
      if (D.pane) { ED.tab = ED.tab === D.pane ? null : D.pane; edArm(""); edDraw(); return; }
      return edFlow(k, sel); }
    if (D.phup) { $("#edpick").click(); return; }
    if (D.gopg != null) { if (ED.view === "all") edView("focus"); ED.page = +D.gopg; edSend({ p: +D.gopg }); edDraw(); return; }
    if (D.pgadd) { edAddPage(); return; }
    if (D.ph) { edPhotoUse(D.ph); return; }
    if (D.live) { const [sk, el] = D.live.split("|"); edPutSource({ x: { s: sk, from: "" }, el }, ED.spot || (b && b.k === "slot" ? edSpotOf(b) : null) || edNextSpot() || null); ED.spot = null; edDraw(); return; }
    if (D.gop != null && D.gop !== "") { if (ED.view === "all") edView("focus"); ED.page = +D.gop; edSend({ p: +D.gop }); edStrip(); return; }
    if (D.gofr != null && D.gofr !== "") { edSend({ go: +D.gofr }); return; }
    if (t.id === "edstadd") { edAddPage(); return; }
    if (t.id === "edlsave") { const n = $("#edlname").value; post("/api/layouts/save", { name: n, layout: ED.s }).then(r => { ED.studio.saved = r.saved; edDraw(); }).catch(err => edMsg(err.message)); return; }
    if (D.luse) { edSavedUse(D.luse).catch(err => edMsg(err.message)); return; }
    if (D.lbrowse != null) { edLayoutBrowse(); return; }
    if (D.lexp) { post("/api/layouts/get", { id: D.lexp }).then(x => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify({ piquet_layout: 1, name: x.name, layout: x.layout }, null, 2)], { type: "application/json" }));
      a.download = (x.name || "layout").replace(/[^\w-]+/g, "-") + ".piquet-layout.json"; a.click(); }).catch(err => edMsg(err.message)); return; }
    if (D.ldel) { const nm = ((ED.studio.saved || []).find(q => q.id === D.ldel) || {}).name || "the layout"; post("/api/layouts/delete", { id: D.ldel }).then(r => { ED.studio.saved = r.saved; edDraw(); edDeleted(nm, r.trash, async () => { ED.studio = await api("/api/studio"); edDraw(); }); }); return; }
    if (D.bm) { const bb = edPlan().blocks.find(q => q.id === ED.sel); if (bb) edBlockAct(bb, D); return; }
    if (D.go) return edFlow(D.go, ED.mspot);
    if (D.splitc) { const sp = (!$("#edmenu").hidden && ED.mspot) || ED.spot || (b && edSpotOf(b)); edMenuOff(); if (sp) edSplitSpot(sp, +D.splitc, +D.splitr); return; }
    if (t.id === "edlx") { ED.tab = null; ED.spot = null; edDraw(); return; }
    if (D.inst) { ED.inst[ED.srcAt] = D.inst; edDraw(); return; }
    if (D.gridgo) { const sh = edSheet(), g = ED.grid || { c: 3, r: 2 }, rects = edSplit({ x: 0, y: 0, w: 12, h: 24 }, g.c * g.r, 1, 1).map(q => [q.x, q.y, q.w, q.h]); edChange(() => { edPour(sh, rects); sh.lay = "custom"; }); return; }
    if (D.pact) { edBreak(b).catch(err => edMsg(err.message)); return; }
    if (D.cl) { if (D.cl === "custom") { ED.custom = true; edDraw(); return; } ED.custom = false; const q = ED.studio.layouts.card_looks[D.cl].set; edChange(() => { b.v = { ...b.v, ...q }; b.img = q.ip !== "none"; }); return; }
    if (D.cip) { edChange(() => { b.v = { ...b.v, ip: D.cip, is: b.v.is || 33 }; b.img = D.cip !== "none"; }); return; }
    if (D.cis) { edChange(() => { b.v = { ...b.v, is: +D.cis }; }); return; }
    if (D.clen) { edChange(() => { b.v = { ...b.v, len: D.clen }; }); return; }
    if (D.cact) { const v = b.v, look = { ip: v.ip, is: v.is, len: v.len, off: v.off, hf: v.hf };
      if (D.cact === "swap") edSwapStory(b).catch(err => edMsg(err.message));
      else if (D.cact === "split") edStoryPieces(b);
      else edChange(x => x.plan.blocks.filter(q => q.k === "card" && q.v.ct === "article" && (D.cact === "issue" || q.p === b.p)).forEach(q => { q.v = { ...q.v, ...look }; q.img = look.ip !== "none"; }));
      return; }
    if (D.flv) { edChange(() => { const f = edF((b.o || {}).f); b.o = { ...(b.o || {}), f: { ...f, lv: edFlip(f, D.flv) } }; }); return; }
    if (D.cutlv) { edChange(x => { const f = edF(x.plan.cut); x.plan.cut = { ...f, lv: edFlip(f, D.cutlv, true) }; }); return; }
    if (D.ts != null) { edChange(() => { b.v = { ...(b.v || {}), st: D.ts }; }); return; }
    if (D.ta != null) { edChange(() => { b.v = { ...(b.v || {}), al: D.ta }; }); return; }
    if (D.sip != null) { edChange(() => each(b, ED.story, { ip: D.sip })); return; }
    if (D.slen != null) { edChange(() => each(b, ED.story, { len: D.slen })); return; }
    if (D.pcf != null && t.matches("[data-pcf]")) { edChange(x => { x.foot = { mode: "", ...ED.studio.layouts.foot_default, ...(x.foot || {}), mode: "custom", right: D.pcf }; }); return; }
    if (D.cspread) { edSpread(b, (b.v || {}).key); return; }
    if (D.lk != null && t.matches("[data-lk]")) { edChange(() => { b.v = { ...(b.v || {}), lk: D.lk }; }); return; }
    if (D.rupre) { const [, set, look] = RU_PRESETS[D.rupre], Lk = b.k === "card" ? null : ED.studio.layouts.looks[look]; edChange(() => { const r = { ...edRuleOf(b), ...set, on: true }; b.o = { ...(b.o || {}), ...(Lk ? Lk.set : {}), rule: r }; if (Lk) b.img = Lk.img; }); return; }
    if (D.ruadd) { const k = D.ruadd, box = t.closest(".edpop, .edprops") || document, s_ = box.querySelector(`[data-runs="${k}"]`).value, f = box.querySelector(`[data-runf="${k}"]`).value;
      edRuleSet(b, r => { if (!r[k].some(q => q.s === s_ && q.src === f) && r[k].length < 6) r[k].push({ s: s_, src: f }); }); return; }
    if (D.rudel) { const [k, i] = D.rudel.split(":"); edRuleSet(b, r => { r[k].splice(+i, 1); }); return; }
    if (D.theme) { edThemeUse(D.theme, !!D.mine); return; }
    if (t.id === "edpalclr") { edChange(x => { x.pal = {}; x.theme = ""; }); return; }
    if (t.id === "edtypeclr") { edChange(x => { x.type = {}; x.theme = ""; }); return; }
    if (t.id === "edfszclr") { edChange(x => { x.fsz = {}; }); return; }
    if (t.id === "edthsave") { const name = ($("#edthname").value || "").trim() || "My theme";
      post("/api/themes/save", { theme: { label: name, type: ED.s.type || {}, pal: ED.s.pal || {}, tone: (ED.s.tones || {})["*"] || "" } }).then(r => { ED.studio.themes_saved = r.themes; edDraw(); edMsg("Theme saved"); }).catch(err => edMsg(err.message)); return; }
    if (D.thdel) { post("/api/themes/delete", { id: D.thdel }).then(r => { ED.studio.themes_saved = r.themes; edDraw(); }).catch(err => edMsg(err.message)); return; }
    if (D.thexp) { const T = (ED.studio.themes_saved || []).find(q => q.id === D.thexp); if (T) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify({ piquet_theme: 1, ...T }, null, 2)], { type: "application/json" })); a.download = (T.label || "theme").replace(/[^\w-]+/g, "-") + ".piquet-theme.json"; a.click(); } return; }
    if (D.clr) { edChange(() => { b[D.clr] = ""; }); return; }
    if (D.bfx) { edChange(() => { b.fx = !b.fx; }); return; }
    if (D.pfx) { const sh = edSheet(); edChange(() => { sh.fx = !sh.fx; }); return; }
    if (t.id === "eddup") { edDup(b); return; }
    if (D.sub) { ED.sub[ED.tab] = D.sub; edDraw(); return; }
    if (D.popsub) { ED.pop = D.popsub; edDraw(); return; }
    if (D.rtab) { ED.rtab = D.rtab; edDraw(); return; }
    if (D.popx) { if (edPhone()) { ED.popOpen = false; edDraw(); return; } ED.sel = null; ED.story = null; edSend({ sel: null }); edDraw(); return; }
    if (D.lay) { const sh = edSheet(); edChange(() => { if (D.lay === "custom") sh.lay = "custom"; else edPourSheet(sh, D.lay); }); return; }
    if (D.span) { edSpan(edSheet(), +D.span); return; }
    if (D.pgact === "nospecial") { ED.run = null; edChange(x => { x.special = ""; }); return; }
    if (D.pgact === "drop") { const run = ED.run || []; ED.run = null; edChange(x => { x.plan.drop = [...new Set([...(x.plan.drop || []), ...run])]; }); return; }
    if (D.undrop) { edChange(x => { x.plan.drop = (x.plan.drop || []).filter(k => k !== D.undrop); }); return; }
    if (D.pgact) { const sh = edSheet(); if (D.pgact === "del") { if (!edReal(sh).length || confirm("Remove this page and what is on it?")) edDropSheet(sh); } else edShift(sh, D.pgact === "on" ? 1 : -1); return; }
    if (D.csw) { ED.size.w = +D.csw; edDraw(); return; }
    if (D.csh) { ED.size.h = +D.csh; edDraw(); return; }
    if (D.card) { edAdd(edCardOf({ s: "" }, null, 0, D.card)); return; }
    if (D.srctab) { ED.srcAt = D.srctab; edDraw(); return; }
    if (D.srcdel) { const sh = edSheet(), x = edSrcs(sh).find(q => edKeyOf(q) === D.srcdel); edChange(() => edDropSource(sh, x)); return; }
    if (D.eltab) { ED.elAt[ED.srcAt] = D.eltab; edDraw(); return; }
    if (D.row) { const { x, el, sh } = row(D.row), on = el && edOf(sh, x, "part")[0]; if (on && el.key === "part") { ED.sel = on.id; ED.story = D.row; ED.keep = D.row; edSend({ sel: on.id }); edDraw(); } return; }
    if (D.addrow) { const { x, it, i } = row(D.addrow); edAdd(x.s === "desk" ? { k: "art", a: it.key, img: true } : edCardOf(x, it, i, ED.as)); return; }
    if (D.story || D.ssize != null) { const k = ED.story; edChange(() => { const o = (b.o = b.o || {});
        if (D.ssize != null) return each(b, k, { size: D.ssize });
        if (D.story === "nopic") return each(b, k, { pic: "" });
        if (D.story === "top") { o.top = o.top === k && !o.topi ? "" : k; o.topi = ""; return; }
        if (D.story === "topi") { const on = o.top === k && o.topi; o.top = on ? "" : k; o.topi = on ? "" : (ED.meta.issue || ""); return; }
        if (D.story === "spread") { setTimeout(() => edSpread(b, k), 0); return; }
        if (D.story === "del") { o.off = [...new Set([...(o.off || []), k])]; ED.story = null; return; }
        const rows = edRows(b), at = rows.indexOf(k), to = at + (D.story === "up" ? -1 : 1); if (at < 0 || to < 0 || to >= rows.length) return; rows.splice(at, 1); rows.splice(to, 0, k); o.order = rows; });
      return; }
    if (t.id === "edcoverpg" || t.id === "edbackpg") { edCoverPage(t.id === "edbackpg"); return; }
    if (t.id === "edsigclr") { edChange(x => { x.sig = { theaters: [] }; }); return; }
    if (t.id === "edauto") { if (confirm("Arrange these pages again from the top? Your placements and sizes go; comments stay.")) { edChange(x => { x.plan.auto = true; x.plan.blocks = []; x.plan.sheets = []; ED.sel = null; }, false); edUpdate(); } return; }
    if (t.id === "edoff") { if (confirm("Go back to the automatic layout? Your placements, sizes, comments and left-out stories go.")) { ED.s.plan = null; edPut(); $("#edstudio").close(); ED.host.done(); } return; }
    if (t.id === "edread2") { readOpen(ED.host.fetch); return; }
    if (t.id === "edattach") { edAttach(); return; }
    if (t.id === "edpostgo") { ED.host.save().then(what => { $("#edstudio").close(); postOpen(what); }).catch(err => edMsg(err.message)); return; }
    if (t.id === "edsendgo") { const ids = [...P.querySelectorAll('[name="edsd"]:checked')].map(x => x.value), m = $("#edsendm"); if (!ids.length) { m.textContent = "Pick a dossier"; return; }
      t.disabled = true; m.textContent = "Sending…"; ED.host.send(ids).then(r => { m.textContent = [r.sent.length ? "Sent to " + r.sent.join(", ") : "", ...r.errors].filter(Boolean).join(". ") || "Nothing sent"; }).catch(err => { m.textContent = err.message; }).finally(() => { t.disabled = false; }); return; }
    if (D.list) { ED.lists[D.list] = (ED.lists[D.list] || 0) + +D.step; edDraw(); return; }
    if (D.tabgo) { ED.tab = D.tabgo; if (D.subgo) ED.sub[D.tabgo] = D.subgo; edDraw(); return; }
    if (t.id === "edpdf") { ED.host.pdf(); return; }
    if (t.id === "edzine") { ED.host.zine(); return; }
    if (t.id === "edcnoimg") { edChange(() => { b.v = { ...(b.v || {}), src: "" }; }); return; }
    if (D.add) { const a = D.add;
      if (a === "text") edAdd({ k: "text", title: "Editor's note", text: "" });
      else if (a === "mast") edAdd({ k: "mast" }, 12, 6);
      else if (a === "head") edAdd({ k: "head" }, 12, 8);
      else if (a === "toc") edAdd({ k: "toc", title: "Contents" });
      else if (a === "nums") edAdd({ k: "nums" }, 12, 4);
      else if (a === "seal") edAdd({ k: "seal", title: "", v: { m: "aes", named: true } });
      else if (a === "sign") edAdd({ k: "sign" }, 12, 4);
      else if (a === "aff") edAdd({ k: "aff" }, 12, 4);
      else if (a === "who") edAdd({ k: "who", title: "Contributors", v: { ids: [] } });
      else if (a === "article") { const id = "art-" + Date.now().toString(36); (s.articles = s.articles || []).push({ id, headline: "New article", byline: "", body: "", url: "", img: "", s: "desk", until: "", ts: Math.floor(Date.now() / 1000) }); ED.art = id; ED.tab = "Elements"; ED.sub.Elements = "Articles"; edAdd({ k: "art", a: id, img: true }, 12, 8); }
      return; }
    if (D.lookset) { const L = ED.studio.layouts.looks[D.lookset]; edChange(() => { b.o = { ...(b.o || {}), ...L.set }; b.img = L.img; }); return; }
    if (D.o) { edChange(() => { b.o = { ...(b.o || {}), [D.o]: D.v }; }); return; }
    if (D.rot != null && D.rot !== "") { edChange(() => { b.r = +D.rot; }); return; }
    if (D.w) { const w = +D.w; ED.settle = ED.sel; edChange(() => { b.w = w; b.x = Math.min(b.x, 12 - w); }); return; }
    if (D.logo) { edChange(x => { x.logo = D.logo; }); return; }
    if (D.favat) { const [fx, fy] = D.favat.split(",").map(Number); edChange(x => { x.fav = { ...(x.fav || {}), x: fx, y: fy }; }); return; }
    if (t.id === "edafadd") { edChange(x => { (x.affs = x.affs || []).push({ name: "", org: "", line: "", logo: "" }); }, false); return; }
    if (D.afdel) { edChange(x => { x.affs.splice(+D.afdel, 1); }); return; }
    if (t.id === "edpadd") { ED.studio.people.push({ id: "", name: "", alias: "", role: "Analyst", bio: "", img: "" }); edDraw(); return; }
    if (D.pdel) { ED.studio.people.splice(+D.pdel, 1); saveP(); edDraw(); edStage(); return; }
    if (t.id === "edbdfreeze") { post("/api/board/freeze", { owner: (b.v || {}).owner }).then(r => edChange(() => { b.v = { ...(b.v || {}), snap: r.id, at: r.at }; })).catch(err => edMsg(err.message)); return; }
    if (t.id === "edpffreeze") { post("/api/profpart/freeze", { owner: (b.v || {}).owner, part: (b.v || {}).part, frame: (b.v || {}).frame, sum: (b.v || {}).sum, n: (b.v || {}).n }).then(r => edChange(() => { b.v = { ...(b.v || {}), snap: r.id, at: r.at }; })).catch(err => edMsg(err.message)); return; }
    if (t.id === "edpflive") { edChange(() => { b.v = { ...(b.v || {}), snap: "", at: 0 }; }); return; }
    if (t.id === "edbdlive") { edChange(() => { b.v = { ...(b.v || {}), snap: "", at: 0 }; }); return; }
    if (t.id === "edseal") { const m = $("#edsm").value, k = ($("#edsk") || {}).value || "", text = $("#edst").value;
      post("/api/seal", { m, key: k, text }).then(r => edChange(() => { b.v = { ...(b.v || {}), m, c: r.c }; })).catch(err => edMsg(err.message)); return; }
    if (D.artEdit) { ED.art = ED.art === D.artEdit ? null : D.artEdit; edDraw(); return; }
    if (t.id === "edartdel") { if (!confirm("Delete this article?")) return; edChange(x => { x.articles = x.articles.filter(q => q.id !== ED.art); x.plan.blocks = x.plan.blocks.filter(q => q.a !== ED.art); ED.art = null; ED.sel = null; }); return; }
    if (t.id === "edartnoimg") { edChange(x => { x.articles.find(q => q.id === ED.art).img = ""; }); return; }
    if (D.ctx && D.cv != null && b) { const k = D.ctx, val = D.cv; edChange(() => { b.v = { ...(b.v || {}), [k]: val }; if (k === "ip") { b.v.is = b.v.is || 33; b.img = val !== "none"; } }); return; }
    if (D.ctxt && b) { const k = D.ctxt; edChange(() => { const v = { ...(b.v || {}) }; if (k === "nocol") { v.c = ""; v.f = ""; } else v[k] = !v[k]; b.v = v; }); return; }
    if (D.ctxz != null && b) { const z = edTypeStep(b.z || 0, +D.ctxz); edChange(() => { b.z = z; }); return; }
    if (t.id === "edtake") { edChange(x => { x.plan.blocks = x.plan.blocks.filter(q => q.id !== ED.sel); ED.sel = null; }); return; }
    if (D.back) { edChange(x => { x.plan.hide = x.plan.hide.filter(k => k !== D.back); }); return; }
    if (t.id === "edhide") { edChange(x => { x.plan.hide = [...new Set([...(x.plan.hide || []), b.key])]; x.plan.blocks = x.plan.blocks.filter(q => q.id !== ED.sel); ED.sel = null; }); return; }
  });
  P.addEventListener("input", e => { const t = e.target; if (t.dataset.r) { $("#edrv").textContent = t.value + "°"; const el = B(); if (el) { el.r = +t.value; edPut(); edStage(false); } } });
  P.addEventListener("change", e => { const t = e.target, D = t.dataset, b = B(), mime = v => (t.files[0] ? arrShrink(t.files[0]).then(v).catch(err => edMsg(err.message)) : 0);
    if (D.ptype) { if (t.value) edSetType(edSheet(), t.value); else edChange(() => { edSheet().t = ""; }); }
    else if (D.ctx) { edChange(() => { if (D.ctx === "z") b.z = +t.value; else { b.v = { ...(b.v || {}), [D.ctx]: t.value }; if (D.ctx === "ip") { b.v.is = b.v.is || 33; b.img = t.value !== "none"; } } }); }
    else if (D.gridk) { ED.grid = { ...(ED.grid || { c: 3, r: 2 }), [D.gridk]: Math.max(1, Math.min(D.gridk === "c" ? 6 : 8, +t.value || 1)) }; }
    else if (D.flt) edChange(() => { b.o = { ...(b.o || {}), f: { ...edF((b.o || {}).f), [D.flt]: t.value } }; });
    else if (D.fltn) edChange(() => { b.o = { ...(b.o || {}), f: { ...edF((b.o || {}).f), [D.fltn]: +t.value || 0 } }; });
    else if (D.cutw) edChange(x => { x.plan.cut = { ...edF(x.plan.cut), [D.cutw]: t.value }; });
    else if (D.cutn) edChange(x => { x.plan.cut = { ...edF(x.plan.cut), [D.cutn]: +t.value || 0 }; });
    else if (D.coff) edChange(() => { const off = (b.v.off || []).filter(k => k !== D.coff); b.v = { ...b.v, ip: b.v.ip || "top", off: t.checked ? off : [...off, D.coff] }; });
    else if (D.chf) edChange(() => { b.v = { ...b.v, ip: b.v.ip || "top", hf: t.checked }; });
    else if (D.as) { ED.as = t.value; }
    else if (D.elon) { const sh = edSheet(), x = edSrcs(sh).find(q => edKeyOf(q) === ED.srcAt), el = ED.elAt[ED.srcAt], list = edOf(sh, x, el);
      edChange(p => { if (t.checked) { ED.page = edFrom(sh); const o = edElBlock(x, el); edNew(o); edFit(sh); edProfNeed(o); } else { const ids = new Set(list.map(q => q.id)); p.plan.blocks = p.plan.blocks.filter(q => !ids.has(q.id)); if (ids.has(ED.sel)) ED.sel = null; if (sh.lay && sh.lay !== "custom") edPourSheet(sh, sh.lay); } }); }
    else if (D.rowon) { const { x, el, sh, it } = row(D.rowon), k = D.rowon;
      if (el.key === "art") edChange(p => { if (t.checked) { edNew({ k: "art", a: k, img: true }); edFit(sh); } else p.plan.blocks = p.plan.blocks.filter(q => !(q.k === "art" && q.a === k)); });
      else { const on = edOf(sh, x, el.key), list = on.filter(q => q.id === ED.inst[ED.srcAt]).length ? on.filter(q => q.id === ED.inst[ED.srcAt]) : on.slice(0, 1); if (!list.length) { t.checked = false; return; }
        edChange(() => list.forEach(q => { const on = !t.checked; if (el.key === "track") { const v = (q.v = q.v || {}); v.off = on ? [...new Set([...(v.off || []), k])] : (v.off || []).filter(z => z !== k); } else { const o = (q.o = q.o || {}); o.off = on ? [...new Set([...(o.off || []), k])] : (o.off || []).filter(z => z !== k); } })); } }
    else if (t.id === "edimport") { const files = [...t.files], w = ED.size.w, h = ED.size.h; files.reduce((run, f) => run.then(() => edShrink(f)).then(img => edAdd({ k: "pic", v: { src: img, cap: "", fit: "cover" } }, w, h)), Promise.resolve()).catch(err => edMsg(err.message)); }
    else if (t.id === "edcimg") { const f = t.files[0]; if (f) edShrink(f).then(img => edChange(() => { b.v = { ...(b.v || {}), src: img }; })).catch(err => edMsg(err.message)); }
    else if (t.id === "edsfile") { const f = t.files[0], k = ED.story; if (f) edShrink(f).then(img => edChange(() => each(b, k, { pic: img, img: true }))).catch(err => edMsg(err.message)); }
    else if (D.simg) edChange(() => each(b, ED.story, { img: t.checked }));
    else if (D.cv) edChange(() => { b.v = { ...(b.v || {}), [D.cv]: t.value }; if (D.cv === "ct") b.img = ["article", "image"].includes(t.value); });
    else if (D.pub) { ED.host.p[D.pub] = t.value; ED.cat = {}; edStage(false); }
    else if (D.f) { const v = +t.value; if (!Number.isNaN(v)) { ED.settle = ED.sel; edChange(() => { b[D.f] = v; }); } }
    else if (D.t) edChange(() => { b[D.t] = D.t === "z" ? +t.value : t.value; });
    else if (D.c) edChange(() => { b[D.c] = t.checked; });
    else if (D.look) edChange(() => { b.o = { ...(b.o || {}), [D.look]: t.checked }; });
    else if (D.o) edChange(() => { b.o = { ...(b.o || {}), [D.o]: D.num ? +t.value : t.value }; });
    else if (D.src != null && t.matches("[data-src]")) edChange(() => { b.src = t.value; });
    else if (D.txt) edChange(() => { b[D.txt] = t.value; });
    else if (D.v) edChange(() => { b.v = { ...(b.v || {}), [D.v]: t.value }; });
    else if (D.vb) edChange(() => { b.v = { ...(b.v || {}), [D.vb]: t.checked }; });
    else if (D.vnum) edChange(() => { b.v = { ...(b.v || {}), [D.vnum]: +t.value }; });
    // A placed part's own time frame: a span back, or from and to (a week to today to start).
    else if (D.vframe) edChange(() => { const x = t.value, day = d => new Date(Date.now() - d * 864e5).toISOString().slice(0, 10);
      b.v = { ...(b.v || {}), frame: !x ? null : x === "custom" ? { mode: "custom", from: day(7), to: day(0) } : { mode: "preset", days: +x } }; });
    else if (D.vfr) edChange(() => { b.v = { ...(b.v || {}), frame: { ...((b.v || {}).frame || { mode: "custom" }), mode: "custom", [D.vfr]: t.value } }; });
    else if (D.vkind) edChange(() => { const was = (b.v || {}).kinds || []; b.v = { ...(b.v || {}), kinds: t.checked ? [...new Set([...was, D.vkind])] : was.filter(x => x !== D.vkind) }; });
    else if (D.vst) edChange(() => { const was = (b.v || {}).st || []; b.v = { ...(b.v || {}), st: t.checked ? [...new Set([...was, D.vst])] : was.filter(x => x !== D.vst) }; });
    else if (D.pick) edChange(() => { const box = [...P.querySelectorAll("[data-pick]")], on = box.filter(x => x.checked).map(x => x.dataset.pick); b.v = { ...(b.v || {}), ids: on.length === box.length ? [] : on }; });
    else if (t.id === "edpicf") { const f = t.files[0]; if (f) edShrink(f).then(img => edChange(() => { b.v = { ...(b.v || {}), src: img }; })).catch(err => edMsg(err.message)); }
    else if (t.id === "ednote") edChange(x => { const n = (x.plan.notes = x.plan.notes || {}); if (t.value.trim()) n[b.key] = t.value; else delete n[b.key]; });
    else if (t.id === "edverb") edChange(x => { const y = (x.plan.by = x.plan.by || {}); y[b.key] = { ...(y[b.key] || {}), verb: t.value }; });
    else if (D.who) { const ref = edWhoRef(t.value);
      if (D.who === "noteby") edChange(x => { const y = (x.plan.by = x.plan.by || {}); y[b.key] = { ...(y[b.key] || {}), who: ref }; });
      else if (D.who === "textby") edChange(() => { b.v = { ...(b.v || {}), who: ref }; });
      else if (D.who === "artby") edChange(x => { x.articles.find(q => q.id === ED.art).byline = t.value; });
      else edChange(x => { x.sign = { ...(x.sign || {}), [D.who === "signby" ? "by" : "ok"]: ref }; }); }
    else if (D.m) edChange(x => { x.mast = { ...(x.mast || {}), [D.m]: t.value }; });
    else if (D.fav) edChange(x => { x.fav = { ...(x.fav || {}), [D.fav]: D.fav === "s" ? +t.value : t.value }; });
    else if (D.g) edChange(x => { x.sign = { ...(x.sign || {}), [D.g]: t.value }; });
    else if (D.ruon) edChange(() => { b.o = { ...(b.o || {}), rule: { ...edRuleOf(b), on: t.checked } }; });
    else if (D.ru) edRuleSet(b, r => { r[D.ru] = t.value; });
    else if (D.run) edRuleSet(b, r => { r[D.run] = Math.max(0, +t.value || 0); });
    else if (D.rub) edRuleSet(b, r => { r[D.rub] = t.checked; });
    else if (D.fsz) edChange(x => { x.fsz = { ...(x.fsz || {}), [D.fsz]: +t.value }; if (+t.value === 100) delete x.fsz[D.fsz]; });
    else if (D.font) edChange(x => { x.type = { ...(x.type || {}), [D.font]: t.value }; if (!t.value) delete x.type[D.font]; x.theme = ""; });
    else if (D.pal) edChange(x => { x.pal = { ...(x.pal || {}), [D.pal]: t.value }; x.theme = ""; });
    else if (D.pallv) edChange(x => { const p = { ...(x.pal || {}) }; p.lv = { ...(p.lv || {}), [D.pallv]: t.value }; x.pal = p; x.theme = ""; });
    else if (t.id === "edlimp") { const f = t.files[0]; if (f) f.text().then(txt => { let X; try { X = JSON.parse(txt); } catch (e) { throw new Error("That file is not a layout"); }
      if (!X || typeof X.layout !== "object") throw new Error("That file is not a layout"); return post("/api/layouts/save", { name: X.name || f.name.replace(/\..*$/, ""), layout: X.layout }); })
      .then(r => { if (r) { ED.studio.saved = r.saved; edDraw(); edMsg("Layout imported"); } }).catch(err => edMsg(err.message)); }
    else if (t.id === "edthimp") { const f = t.files[0]; if (f) f.text().then(txt => { let T; try { T = JSON.parse(txt); } catch (e) { throw new Error("That file is not a theme"); }
      return post("/api/themes/save", { theme: T }); }).then(r => { if (r) { ED.studio.themes_saved = r.themes; edDraw(); edMsg("Theme imported"); } }).catch(err => edMsg(err.message)); }
    else if (D.pbg != null && t.matches("[data-pbg]")) { const sh = edSheet(); edChange(() => { sh.bg = t.value; }); }
    else if (D.pmg != null && t.matches("[data-pmg]")) { const sh = edSheet(); edChange(() => { sh.mg = t.value; }); }
    else if (D.lay === "cover" && D.coverblocks) { if (t.value && confirm("Start the cover over from this template? The cover's blocks are replaced.")) edCoverToBlocks(t.value); else edDraw(); }
    else if (D.lay) edChange(x => { x[D.lay] = t.value; });
    else if (D.layb) edChange(x => { x[D.layb] = t.checked; });
    else if (D.ft) edChange(x => { x.foot = { mode: "", ...ED.studio.layouts.foot_default, ...(x.foot || {}), [D.ft]: t.value }; });
    else if (D.af) edChange(x => { x.affs[+D.af][D.afk] = t.value; });
    else if (D.aflogo) mime(img => edChange(x => { x.affs[+D.aflogo].logo = img; }));
    else if (D.p) { ED.studio.people[+D.p][D.pk] = t.value; saveP().then(() => edStage(false)); }
    else if (D.pimg) mime(img => { ED.studio.people[+D.pimg].img = img; saveP().then(() => { edDraw(); edStage(false); }); });
    else if (D.tone) edChange(x => { x.tones = x.tones || {}; if (t.value) x.tones[D.tone] = t.value; else delete x.tones[D.tone]; });
    else if (t.id === "edtear") edChange(x => { x.tear = t.checked; });
    else if (D.sigth) edChange(x => { const L = ((x.sig || {}).theaters) || []; x.sig = { theaters: t.checked ? [...L.filter(q => q !== D.sigth), D.sigth] : L.filter(q => q !== D.sigth) }; });
    else if (D.carry) edChange(x => { const k = D.carry; x.tear_off = t.checked ? (x.tear_off || []).filter(q => q !== k) : [...(x.tear_off || []), k]; });
    else if (t.id === "eddesk") edChange(x => { x.desk = t.value; });
    else if (D.a) edChange(x => { x.articles.find(q => q.id === ED.art)[D.a] = t.value; });
    else if (t.id === "edartimg") mime(img => edChange(x => { x.articles.find(q => q.id === ED.art).img = img; }));
  });
  $("#edzin").onclick = () => edZoom("in"); $("#edzout").onclick = () => edZoom("out"); $("#edzfit").onclick = () => edZoom(1);
  $("#edback").onclick = () => edSend({ step: -1 }); $("#ednext").onclick = () => edSend({ step: 1 });
  $("#edaddp").onclick = edAddPage;
  $("#edviews").onclick = e => { const b = e.target.closest("[data-edv]"); if (b) edView(b.dataset.edv); };
  $("#edzr").oninput = e => edZoom(+e.target.value / 100);
  edStripBind();
  $("#edupdate").onclick = edUpdate; $("#edrevert").onclick = edRevert; $("#edcalc").onclick = edCalc;
  $("#edsrcs").onclick = () => { const off = $("#edw").classList.toggle("edsrcoff"); $("#edsrcs").classList.toggle("on", !off); $("#edsrcs").setAttribute("aria-pressed", !off); edDraw(); };
  $("#edundo").onclick = () => edStep(ED.undo, ED.redo); $("#edredo").onclick = () => edStep(ED.redo, ED.undo);
  $("#eddrop").onclick = e => { const k = e.target.dataset.drop; if (!k) return; ED.drop = k; $$("#eddrop button").forEach(x => x.classList.toggle("on", x === e.target)); edSend({ mode: k }); };
  $("#edlive").onchange = e => edLiveSet(e.target.checked);
  $("#edpick").onchange = e => { const files = [...e.target.files], sp = ED.spot; ED.spot = null; e.target.value = ""; if (!files.length) return; edPicFiles(files, sp).catch(err => edMsg(err.message)); };
  // A picture file dragged in from this computer: the catch sheet over the pages takes the drop, and the page says where.
  const C0 = $("#edcatch"), fileDrag = e => [...((e.dataTransfer || {}).types || [])].includes("Files");
  $("#edstudio").addEventListener("dragenter", e => { if (fileDrag(e)) C0.hidden = false; });
  C0.addEventListener("dragover", e => { if (fileDrag(e)) e.preventDefault(); });
  C0.addEventListener("dragleave", e => { if (e.target === C0) C0.hidden = true; });
  C0.addEventListener("drop", e => { C0.hidden = true; const files = [...(e.dataTransfer.files || [])].filter(f => /^image\//.test(f.type)).slice(0, 8); if (!files.length) return; e.preventDefault();
    const f = $("#edframe").getBoundingClientRect(); ED.dropPics = files; edSend({ drop: { fx: (e.clientX - f.left) / f.width, fy: (e.clientY - f.top) / f.height } }); });
  P.addEventListener("click", e => { if (!e.target.closest("#edmenu")) edMenuOff(); }, true);
  $("#edstudio").addEventListener("keydown", e => { if (e.target.matches("input, textarea, select") || $("#pickdlg").open) return; if (["Delete", "Backspace", "Escape"].includes(e.key) && !edBlock() && !ED.tool) return; if (e.key === "Escape") e.preventDefault(); if (/^(Delete|Backspace|Escape)$/.test(e.key) || (ED.tool && /^v$/i.test(e.key) && !e.ctrlKey && !e.metaKey) || (edBlock() && (/^Arrow/.test(e.key) || (/^d$/i.test(e.key) && !e.altKey))) || ((e.ctrlKey || e.metaKey) && /^[zyd]$/i.test(e.key))) { if (/^Arrow/.test(e.key)) e.preventDefault(); if (e.ctrlKey || e.metaKey) e.preventDefault(); edKey({ k: e.key, ctrl: e.ctrlKey || e.metaKey, sh: e.shiftKey }); } });
  edFindBind(); edPhoneBind();
  $("#edread").onclick = () => readOpen(ED.host.fetch);
  // Only Done keeps what was done here; Esc leaves it as it was, once the editor has said so.
  $("#edstudio").oncancel = e => { if (JSON.stringify(ED.s) !== ED.before && !confirm("Leave without keeping these changes?")) { e.preventDefault(); return; } ED.host.put(JSON.parse(ED.before)); if (ED.host.back) ED.host.back(); };
  $("#eddone").onclick = () => { const none = !ED.undo.length && !ED.dirty; if (none) ED.host.put(JSON.parse(ED.before)); else if (ED.smart && ED.autoSig === edShape()) { const q = edPlan(), b0 = JSON.parse(ED.before); ED.s.plan = { auto: true, notes: q.notes || {}, hide: q.hide || [], by: q.by || {}, cut: q.cut || {}, drop: q.drop || [] }; if (b0.preset && b0.preset !== "custom") ED.s.preset = b0.preset; edPut(); }
    else { edCustom(); edPut(); }
    $("#edstudio").close(); if (!none) ED.host.done(); if (ED.host.back) ED.host.back(); };
}
async function edOpen(host) {
  const dlg = $("#edstudio");
  if (!ED.bound) { edBind(); ED.bound = true; window.addEventListener("message", edOnMsg); }
  ED.studio = await api("/api/studio");
  Object.assign(ED, { host, meta: null, sel: null, story: null, page: 0, run: null, at: 0, end: 0, want: null, sub: {}, lists: {}, tab: null, pop: "", undo: [], redo: [], dirty: false, cat: {}, srcAt: "", elAt: {}, inst: {}, view: null, tool: "", last: null, spot: null, drawn: {}, custom: false, s: host.get() });
  ED.uz = 1; ED.usx = ED.usy = 0; edZoomShow(1);
  ED.before = JSON.stringify(ED.s); ED.vers = [ED.before]; $("#edundo").disabled = true; $("#edsize").textContent = "";
  if (!ED.s.plan) ED.s.plan = { auto: true };
  ED.smart = false; ED.autoSig = ""; $("#edname").textContent = host.name || "Editorial"; const small = innerWidth <= 1000; $("#edw").classList.toggle("edsrcoff", small); $("#edsrcs").classList.toggle("on", !small); edPut(); dlg.showModal(); edBar(); edRail(); edLoad();
  edAskLive();
}
// Each opening asks whether the pages redraw as they are edited, the last answer picked already.
const edLiveWas = () => { try { return localStorage.getItem("pqlive") === "1"; } catch (_) { return false; } };
function edLiveSet(on) { ED.live = on; $("#edlive").checked = on; try { localStorage.setItem("pqlive", on ? "1" : "0"); } catch (_) {} if (on && ED.dirty) edUpdate(); }
function edAskLive() { const d = $("#edlivedlg"), was = edLiveWas();
  d.querySelectorAll("[data-live]").forEach(b => { const on = b.dataset.live === "1"; b.classList.toggle("primary", on === was); b.onclick = () => { d.close(); edLiveSet(on); }; });
  d.oncancel = e => { e.preventDefault(); d.close(); edLiveSet(was); };
  d.showModal(); d.querySelector("[data-live].primary").focus(); }
// Read mode: the issue as an open book, its cover alone, its pages side by side, its back cover last.
async function readOpen(fetchIt) {
  const dlg = $("#readdlg"), f = $("#readframe"); $("#readmsg").textContent = "Setting the pages…"; if (!dlg.open) dlg.showModal();
  try { f.srcdoc = await (await fetchIt("read")).text(); $("#readmsg").textContent = ""; f.onload = () => f.focus(); } catch (e) { $("#readmsg").textContent = e.message; }
}
$("#readdone").onclick = () => $("#readdlg").close();
// A dossier as a host: its layout lives in the form, the covers in their fields and the rest in lay_state.
function dossierHost(ed, d) {
  const field = ed.querySelector('[name="lay_state"]'), KEEP = ["desk", "plan", "tones", "tear", "tear_off", "articles", "mast", "sign", "affs", "logo", "fav", "extra", "sig"];
  const set = (k, v) => ed.querySelectorAll(`[name="${k}"]`).forEach(x => { if (x.type === "checkbox") x.checked = !!v; else x.value = v ?? ""; });
  const shape = s => { const r = ed.querySelector(`[name="lay_preset"][value="${s.preset}"]`); if (r) r.checked = true; const sig = s.preset === "custom" ? JSON.stringify(s.sections) : ""; if (sig && sig !== ed._secs) { ed._secs = sig; $("#layrows").innerHTML = layRows(s.sections, s.modes, s.sizes, s.views, s.joins, s.alone); ["page", "detail", "sources", "breaks", "order"].forEach(k => set("lay_" + k, s[k])); } };
  return { pub: false, name: d.name, get: () => readLayout(ed), put: s => { shape(s); field.value = JSON.stringify(Object.fromEntries(KEEP.map(k => [k, s[k] ?? (k === "tear" || k === "plan" ? null : k === "tones" ? {} : k === "tear_off" || k === "articles" || k === "affs" || k === "extra" ? [] : k === "mast" || k === "sign" || k === "sig" ? {} : "")])));
      ["cover", "back", "cover_toc", "cover_about", "back_even", "blurb"].forEach(k => set("lay_" + k, s[k])); const F = s.foot || {}; ["mode", "left", "centre", "right", "line"].forEach(k => set("lay_foot_" + k, F[k]));
      if (typeof DS !== "undefined" && DS.edChk) DS.edChk(); },
    fetch: as => fetchBlob(`/api/dossiers/attachment?as=${as}${d.id ? "&id=" + d.id : ""}`, readDossier()), done: () => { if (d.id) saveDossier(); }, pdf: () => $("#dspdf").click(),
    dossier: d.id, save: async () => { if (!d.id) throw new Error("Save the dossier first"); await saveDossier(); return { dossier: d.id }; },
    send: ids => post("/api/pubs/send", { dossiers: ids, pub: { kind: "publication", name: d.name || "Editorial", src: d.id || "", layout: readLayout(ed), keep: true } }) };
}
// A publication as a host.
function pubHost(p, opt = {}) {
  const hold = () => ({ ...p });
  const save = () => post("/api/pubs/save", hold());
  return { pub: true, p, name: p.name, get: () => JSON.parse(JSON.stringify(p.layout)), put: s => { p.layout = s; }, save: () => save().then(() => ({ pub: p.id })), send: ids => save().then(() => post("/api/pubs/send", { id: p.id, dossiers: ids })), fetch: as => fetchBlob(`/api/pubs/file?as=${as}`, hold()),
    done: () => post("/api/pubs/save", hold()).then(() => { toast("Saved"); if (view() === "pubs" && !opt.back) loadPubs(); }).catch(e => toast(e.message)),
    back: opt.back, attached: opt.attached,
    pdf: async () => { const w = window.open("", "_blank"); try { const u = URL.createObjectURL(await fetchBlob("/api/pubs/file?as=pdf", hold())); if (w) w.location = u; } catch (e) { if (w) w.close(); toast(e.message); } },
    // A zine: two pages to a landscape sheet in saddle-stitch order (print two-sided, flip on the short edge, fold, staple).
    zine: async () => { const w = window.open("", "_blank"); try { const u = URL.createObjectURL(await fetchBlob("/api/pubs/file?as=zine", hold())); if (w) w.location = u; } catch (e) { if (w) w.close(); toast(e.message); } } };
}
// Each dossier's layout, what it can go back to, and a saved layout to put on several at once.
async function backOpen() { const r = await api("/api/layouts/state"), dlg = $("#backdlg"), when = t => new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }), tag = { "": "", first: " · first arrangement", hand: " · edited pages" };
  $("#backm").textContent = ""; $("#backb").innerHTML = `<div class="bkrows">${r.dossiers.map(d => `<div class="bkrow"><label class="small lc"><input type="checkbox" data-bk="${d.id}"${d.state === "first" ? " checked" : ""}${d.state || d.was.length ? "" : " disabled"}> <b>${esc(d.name)}</b></label><small class="muted">${esc(d.label)}${tag[d.state]}</small><select data-bkat="${d.id}" aria-label="Back to">${d.state ? `<option value="">${esc(d.label)}, no editorial pages</option>` : ""}${d.was.map(x => `<option value="${x.ts}">${esc(when(x.ts))}: ${esc(x.label)}${tag[x.state]}</option>`).join("")}</select></div>`).join("")}</div>
    ${r.saved.length || r.dossiers.some(x => x.editorial) ? `<h3>Put a saved layout or another editorial on the editorials of the dossiers ticked</h3><div class="row"><select id="bksaved">${r.saved.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join("")}${r.dossiers.some(x => x.editorial) ? `<optgroup label="A dossier's editorial">${r.dossiers.filter(x => x.editorial).map(x => `<option value="dossier:${x.id}">${esc(x.name)}</option>`).join("")}</optgroup>` : ""}</select><button type="button" id="bkuse">Use on these</button></div>` : ""}`;
  dlg.showModal(); const picked = () => [...$$("[data-bk]:checked")].map(x => x.dataset.bk);
  $("#backx").onclick = () => dlg.close();
  $("#backgo").onclick = async () => { const picks = picked().map(id => ({ id, at: +$(`[data-bkat="${id}"]`).value || 0 })); if (!picks.length) { $("#backm").textContent = "Pick a dossier"; return; } await post("/api/layouts/back", { picks }); dlg.close(); DS.draft = null; await loadDossiers(); toast("Layouts put back"); };
  const u = $("#bkuse"); if (u) u.onclick = async () => { const ids = picked(); if (!ids.length) { $("#backm").textContent = "Pick a dossier"; return; } await post("/api/layouts/use", { id: $("#bksaved").value, dossiers: ids }); dlg.close(); DS.draft = null; await loadDossiers(); toast("Layout on their editorials"); }; }
/* ----- A dossier's editorial: built on the Editorial page, apart from its attachment ----- */
// The dossier's own editorial, made the first time it is asked for. Pages its attachment had move into it,
// so the form here forgets them too, and a later save does not bring them back.
async function dossierPub(d, host) { if (!d.id) throw new Error("Save the dossier first");
  const r = await post("/api/pubs/fordossier", { id: d.id }); if (r.made && r.layout) host.put({ ...host.get(), plan: null }); return r.pub; }
// Editorial mode on a dossier opens its editorial on the Editorial page. Done comes back to the dossier, as it was left.
async function dossierEditorial(d, host) { const p = await dossierPub(d, host), y = scrollY;
  history.pushState(null, "", "#pubs"); await showView("pubs");
  edOpen(pubHost(await api(`/api/pubs/get?id=${p.id}`), {
    attached: (id, lay) => { if (id === d.id) host.put(lay); },
    back: async () => { history.pushState(null, "", "#dossiers"); DS.keep = true; await showView("dossiers"); scrollTo(0, y); } })); }
// The editorial made the dossier's attachment, in place of the one it had.
async function edAttach() { const p = ED.host.p, D = ED.studio, id = ($("#edattd") || {}).value || "";
  if (!id) { toast("Pick a dossier"); return; }
  const name = (D.dossiers.find(x => x.id === id) || {}).name || "this dossier";
  if (!confirm(`Replace ${name}'s attachment with this editorial?`)) return;
  try { const r = await post("/api/pubs/attach", { ...p, layout: ED.s, dossier: id }); if (ED.host.attached) ED.host.attached(id, r.layout); toast(`${name}'s attachment replaced`); } catch (e) { toast(e.message); } }
/* ----- Editorial: publications, people, accounts ----- */
const PB = { d: null };
async function loadPubs() {
  const D = PB.d = await api("/api/studio"), box = $("#v-pubs"), day = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const live = D.pubs.filter(p => p.wormhole && p.wormhole.until * 1000 > Date.now()), wk = Date.now() / 1000 - 7 * 86400;
  const pubRow = p => `<div class="card pbrow"><div><b>${esc(p.name)}</b><small class="muted">${esc(D.kinds[p.kind])} · ${day(p.updated)}${p.sent ? ` · sent ${day(p.sent)}` : ""}${p.wormhole && p.wormhole.until * 1000 > Date.now() ? ` · <a href="${esc(p.wormhole.url)}" target="_blank" rel="noopener noreferrer">online</a> until ${new Date(p.wormhole.until * 1000).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : ""}</small>${pbCache(p, D)}</div>
      <div class="pbacts"><button type="button" data-pact="edit" data-id="${p.id}" class="primary">Edit</button>${p.kind === "magazine" ? `<button type="button" data-pact="remake" data-id="${p.id}">Remake</button><button type="button" data-pact="wormhole" data-id="${p.id}">Publish on Wormhole</button>` : ""}<button type="button" data-pact="read" data-id="${p.id}">Read</button><button type="button" data-pact="send" data-id="${p.id}">Send editorial</button><button type="button" data-pact="post" data-id="${p.id}">Post</button><button type="button" class="danger" data-pact="del" data-id="${p.id}" aria-label="Delete ${esc(p.name)}">Delete</button></div></div>`;
  const kinds = {}; D.pubs.forEach(p => { const k = D.kinds[p.kind] || p.kind; kinds[k] = (kinds[k] || 0) + 1; });
  box.innerHTML = `<div class="vhead"><div><h1>Editorial</h1></div></div>
    ${dashGrid([
      dashGlance([{ v: n(D.pubs.length), l: "Publications", go: "pb-pubs" }, { v: n(D.pubs.filter(p => p.kind === "magazine").length), l: "Magazines" },
        { v: n(D.pubs.filter(p => p.sent && p.sent > wk).length), l: "Sent this week" }, { v: n(live.length), l: "Online now", go: "pb-live", cls: live.length ? "good" : "" },
        { v: n(D.pubs.filter(p => p.cache_waiting).length), l: "New brief waiting" }, { v: n(D.accounts.length), l: "Accounts linked", go: "pb-acc" }], { key: "pb-glance" }),
      dashCard({ key: "pb-new", title: "Make", w: 4, body: `<div class="row pbnew">${Object.entries(D.kinds).filter(([k]) => k !== "blank").map(([k, t]) => `<button type="button" data-pnew="${k}">New ${esc(t.toLowerCase())}</button>`).join("")}</div>` }),
      dashCard({ key: "pb-live", title: "Online now", srcs: live.length ? String(live.length) : null, w: 4, body: live.length ? `<div class="drows">${live.map(p => `<div class="drow"><div><b>${esc(p.name)}</b><small>until ${esc(new Date(p.wormhole.until * 1000).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" }))}</small></div><a class="small" href="${esc(p.wormhole.url)}" target="_blank" rel="noopener noreferrer">Open ↗</a></div>`).join("")}</div>` : `<p class="small muted">Nothing on Wormhole now.</p>` }),
      dashCard({ key: "pb-kinds", title: "By kind", w: 4, body: dashBars(Object.entries(kinds)) }),
      dashCard({ key: "pb-pubs", title: "Publications", srcs: String(D.pubs.length), body: `<div class="pblist">${D.pubs.map(pubRow).join("") || `<div class="empty">No publications yet.</div>`}</div>` }),
      dashCard({ key: "pb-acc", title: "Accounts", srcs: String(D.accounts.length), body: `<div class="pblist">${D.accounts.map(a => `<div class="card pbrow"><div><b>${esc(a.name)}</b><small class="muted">${esc(D.social[a.kind].label)}</small></div><span class="spacer"></span><button type="button" data-aedit="${a.id}">Change</button><button type="button" class="danger" data-adel="${a.id}" aria-label="Unlink ${esc(a.name)}">Unlink</button></div>`).join("") || `<div class="empty">No accounts linked.</div>`}</div>
        <div class="row">${Object.entries(D.social).map(([k, x]) => `<button type="button" data-anew="${k}">Link ${esc(x.label)}</button>`).join("")}</div><div id="acform"></div>` })])}
    <div id="pbtrash"></div>`;
  codeBtn("pubs");
  edTrash($("#pbtrash"), ["pub", "layout"], loadPubs);
  box.onchange = async e => { const t = e.target, id = t.dataset.pcid; if (!id) return; const row = t.closest(".pbcache"), mode = row.querySelector("[data-pcmode]").value, v = +row.querySelector("[data-pcn]").value || 0;
    try { await post("/api/pubs/cache", { id, cache: mode === "every" ? { mode, hours: v || 6 } : mode === "brief" ? { mode, offset: v } : { mode } }); loadPubs(); } catch (err) { toast(err.message); } };
  box.onclick = async e => { const t = e.target.closest("button"); if (!t) return; const X = t.dataset;
    try {
      if (X.pnew) return await pubNew(X.pnew);
      if (X.prefresh) { t.disabled = true; t.textContent = "Refreshing…"; await post("/api/pubs/refresh", { id: X.prefresh }); return loadPubs(); }
      // To Recently deleted, with Undo at once.
      if (X.pact) { if (X.pact === "del") { const nm = (D.pubs.find(q => q.id === X.id) || {}).name || "the publication", r = await post("/api/pubs/delete", { id: X.id }); edDeleted(nm, r.trash, loadPubs); loadPubs(); return; }
        if (X.pact === "post") return postOpen({ pub: X.id });
        if (X.pact === "remake") return await magRemake(X.id);
        if (X.pact === "wormhole") return await whOpen(X.id);
        const p = await api(`/api/pubs/get?id=${X.id}`);
        if (X.pact === "edit") return edOpen(pubHost(p));
        if (X.pact === "read") return readOpen(pubHost(p).fetch);
        return sendOpen(p); }
      if (X.adel) { if (confirm("Unlink this account? Its token is removed from this machine.")) { await post("/api/accounts/delete", { id: X.adel }); loadPubs(); } return; }
      if (X.anew || X.aedit) return acForm(X.anew, X.aedit);
    } catch (err) { toast(err.message); } };
}
// Each editorial's copy of its brief: when it was taken, and when it is taken again.
function pbCache(p, D) { const c = p.cache, at = p.cache_at ? new Date(p.cache_at * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  return `<div class="pbcache small"><select data-pcid="${p.id}" data-pcmode="1" aria-label="Refresh">${Object.entries(D.cache_modes || {}).map(([k, t]) => `<option value="${k}"${c.mode === k ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>
    ${c.mode === "hand" ? `<input type="hidden" data-pcn="1" value="0">` : `<label>${c.mode === "brief" ? "+" : ""}<input type="number" data-pcid="${p.id}" data-pcn="1" min="${c.mode === "brief" ? 0 : 1}" max="${c.mode === "brief" ? 720 : 168}" value="${c.mode === "brief" ? c.offset : c.hours}" aria-label="${c.mode === "brief" ? "Minutes after the brief" : "Hours"}"> ${c.mode === "brief" ? "min" : "h"}</label>`}
    <span class="muted">${at ? `Cached ${esc(at)}${p.cache_waiting ? " · new brief waiting" : ""}` : "Not cached yet"}</span><button type="button" class="small" data-prefresh="${p.id}">Refresh now</button></div>`; }
function acForm(kind, id) {
  const D = PB.d, a = D.accounts.find(x => x.id === id) || {}, k = kind || a.kind, S = D.social[k], box = $("#acform");
  box.innerHTML = `<form class="card form" id="acf"><h3>${esc(S.label)}</h3><label>Name<input name="name" value="${esc(a.name || S.label)}"></label>${Object.entries(S.fields).map(([f, t]) => `<label>${esc(t)}<input name="${f}" autocomplete="off" ${f === "token" ? `type="password" placeholder="${a.linked ? "Kept" : ""}"` : `value="${esc(a[f] || "")}"`}></label>`).join("")}<div class="row"><button class="primary">Link</button><span class="small err" id="acm"></span></div></form>`;
  $("#acf").onsubmit = async e => { e.preventDefault(); const b = { id, kind: k, ...Object.fromEntries(new FormData(e.target)) }; try { await post("/api/accounts", b); box.innerHTML = ""; loadPubs(); } catch (err) { $("#acm").textContent = err.message; } };
}
async function pubNew(kind) {
  if (kind === "magazine") return magOpen();
  const p = await post("/api/pubs/save", { kind, name: PB.d.kinds[kind] });
  edOpen(pubHost(await api(`/api/pubs/get?id=${p.id}`))); loadPubs();
}
/* New magazine, a wizard in one window: Setup (a preset, its name, theme, focus, pages, pictures, and which chapters
   in what order), then, if wanted, Pick stories (each part's stories to take out, and its lead). Make builds it. */
const MG = { o: null, pre: "daily", step: "setup", c: null, picks: { out: new Set(), lead: {} }, st: null, part: "lead" };
async function magOpen() {
  try { MG.o = await post("/api/magazine/options", {}); } catch (e) { toast(e.message); return; }
  if (!MG.o.presets.some(p => p.id === MG.pre)) MG.pre = "daily";
  magPreset(MG.pre); MG.step = "setup"; magDraw(); $("#magdlg").showModal();
}
// Choosing a preset sets every choice from it, and starts the picks over.
function magPreset(id) { const P = MG.o.presets.find(p => p.id === id) || MG.o.presets[0]; MG.pre = P.id;
  MG.c = { name: "", theme: P.theme, focus: P.focus, pages: [...P.pages], order: [...P.order], lead: P.lead, level: P.level, pics: P.pics !== false };
  MG.picks = { out: new Set(), lead: {} }; MG.st = null; MG.part = "lead"; }
function magChoices() { return { preset: MG.pre, ...MG.c, picks: { out: [...MG.picks.out], lead: MG.picks.lead } }; }
function magDraw() {
  const O = MG.o, C = MG.c, P = O.presets.find(p => p.id === MG.pre), opt = (rows, on) => rows.map(x => `<option value="${esc(x.id)}"${x.id === on ? " selected" : ""}>${esc(x.name)}</option>`).join("");
  $("#magmsg").textContent = ""; $("#maggo").textContent = "Make magazine";
  if (MG.step === "picks") return magPicksDraw();
  const off = O.chapters.filter(c => !C.order.includes(c.id)), chap = [...C.order.map(id => O.chapters.find(c => c.id === id)), ...off];
  const npick = MG.picks.out.size + Object.keys(MG.picks.lead).length;
  $("#magb").innerHTML = `<div class="magpre">${O.presets.map(p => `<button type="button" data-mgp="${esc(p.id)}"${p.id === P.id ? ' class="on" aria-pressed="true"' : ""}><b>${esc(p.name)}</b><small>${esc(p.about)}</small>${p.own ? `<span data-mgdel="${esc(p.id)}" role="button" aria-label="Delete ${esc(p.name)}">✕</span>` : ""}</button>`).join("")}</div>
    <div class="form edf"><label>Name<input id="mgname" value="${esc(C.name)}" placeholder="${esc(P.name)}"></label>
      <label>Theme<select id="mgtheme">${opt(O.themes, C.theme)}</select></label>
      <label>Focus<select id="mgfocus">${opt(O.focus, C.focus)}</select></label>
      <label>Pages<span class="row"><input type="number" id="mglo" min="8" max="150" value="${C.pages[0]}" aria-label="Fewest pages"> to <input type="number" id="mghi" min="8" max="150" value="${C.pages[1]}" aria-label="Most pages"></span></label>
      <label>Lead pages<input type="number" id="mglead" min="1" max="6" value="${C.lead}"></label>
      <label class="chk"><input type="checkbox" id="mgpics"${C.pics ? " checked" : ""}> Pictures</label></div>
    <h3>Chapters</h3><div class="magch">${chap.map(c => { const on = C.order.includes(c.id), i = C.order.indexOf(c.id);
      return `<span class="magchip${on ? " on" : ""}"><label><input type="checkbox" data-mgch="${c.id}"${on ? " checked" : ""}> ${esc(c.name)}</label>${on ? `<button type="button" class="ghost" data-mgmv="${c.id}" data-d="-1"${i === 0 ? " disabled" : ""} aria-label="Earlier">◀</button><button type="button" class="ghost" data-mgmv="${c.id}" data-d="1"${i === C.order.length - 1 ? " disabled" : ""} aria-label="Later">▶</button>` : ""}</span>`; }).join("")}</div>
    <div class="row magfoot"><button type="button" id="mgpick">Pick stories${npick ? ` (${npick} picked)` : ""}</button><span class="spacer"></span><input id="mgsave" placeholder="Name for your preset" aria-label="Name for your preset"><button type="button" id="mgsavego">Save as preset</button></div>`;
}
// The setup's fields into the choices, as they are typed.
function magRead() { const C = MG.c, v = id => $(id) && $(id).value;
  if (!$("#mgname")) return; C.name = v("#mgname").trim(); C.theme = v("#mgtheme"); if (C.focus !== v("#mgfocus")) { C.focus = v("#mgfocus"); MG.st = null; delete MG.picks.lead.focus; }
  C.pages = [+v("#mglo") || 35, +v("#mghi") || 50]; C.lead = Math.max(1, Math.min(6, +v("#mglead") || 3)); C.pics = $("#mgpics").checked; }
async function magPicksDraw() {
  const B = $("#magb");
  if (!MG.st) { B.innerHTML = `<p class="small muted">Gathering today's stories…</p>`;
    try { MG.st = await post("/api/magazine/stories", magChoices()); } catch (e) { B.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; } }
  const parts = MG.st.parts, X = parts.find(p => p.key === MG.part) || parts[0]; if (!X) { B.innerHTML = `<p class="small muted">No stories today.</p>`; return; } MG.part = X.key;
  const leads = X.key === "lead" ? Array.from({ length: X.n }, (_, i) => MG.picks.lead["lead" + i]) : [MG.picks.lead[X.key]];
  const leadNo = id => leads.indexOf(id);
  B.innerHTML = `<div class="row magph"><button type="button" id="mgback">Back to setup</button><select id="mgpart" aria-label="Part">${parts.map(p => `<option value="${esc(p.key)}"${p.key === X.key ? " selected" : ""}>${esc(p.name)} (${p.stories.length})</option>`).join("")}</select>
      <span class="small muted">${X.key === "lead" ? `Pick up to ${X.n} leads, in order` : "Pick its lead"}</span></div>
    <div class="maglist">${X.stories.map(e => { const out = MG.picks.out.has(e.id), n = leadNo(e.id);
      return `<div class="magst${out ? " out" : ""}"><label class="small"><input type="checkbox" data-mgin="${esc(e.id)}"${out ? "" : " checked"}> In</label><span class="dot ${esc(e.level)}"></span><span class="pkt"><b>${esc(e.headline)}</b><small>${esc([e.source, e.n > 1 ? `${e.n} outlets` : ""].filter(Boolean).join(" · "))}</small></span>
        <button type="button" class="small${n >= 0 ? " primary" : ""}" data-mglead="${esc(e.id)}"${out ? " disabled" : ""}>${n >= 0 ? (X.key === "lead" ? `Lead ${n + 1}` : "Lead") : "Make lead"}</button></div>`; }).join("")}</div>`;
}
$("#magb").onchange = e => { if (e.target.id === "mgpart") { MG.part = e.target.value; return magPicksDraw(); }
  const i = e.target.dataset.mgin; if (i) { if (e.target.checked) MG.picks.out.delete(i); else { MG.picks.out.add(i); for (const k in MG.picks.lead) if (MG.picks.lead[k] === i) delete MG.picks.lead[k]; } return magPicksDraw(); }
  const c = e.target.dataset.mgch; if (c) { magRead(); MG.c.order = e.target.checked ? [...MG.c.order, c] : MG.c.order.filter(x => x !== c); MG.st = null; return magDraw(); }
  magRead(); };
$("#magb").onclick = async e => {
  const d = e.target.closest("[data-mgdel]"); if (d) { e.stopPropagation(); if (!confirm("Delete this preset?")) return;
    try { MG.o = await post("/api/magazine/preset", { id: d.dataset.mgdel, delete: true }); magPreset("daily"); magDraw(); } catch (err) { $("#magmsg").textContent = err.message; } return; }
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.mgp) { magPreset(b.dataset.mgp); return magDraw(); }
  if (b.dataset.mgmv) { magRead(); const o = MG.c.order, i = o.indexOf(b.dataset.mgmv), j = i + +b.dataset.d; if (j >= 0 && j < o.length) { [o[i], o[j]] = [o[j], o[i]]; MG.st = null; } return magDraw(); }
  if (b.id === "mgpick") { magRead(); MG.step = "picks"; return magDraw(); }
  if (b.id === "mgback") { MG.step = "setup"; return magDraw(); }
  if (b.dataset.mglead) { const id = b.dataset.mglead, L = MG.picks.lead;
    if (MG.part === "lead") { const n = (MG.st.parts.find(p => p.key === "lead") || {}).n || 1, have = Array.from({ length: n }, (_, i) => L["lead" + i]).filter(Boolean);
      const next = have.includes(id) ? have.filter(x => x !== id) : have.length < n ? [...have, id] : have;
      for (let i = 0; i < 6; i++) delete L["lead" + i]; next.forEach((x, i) => { L["lead" + i] = x; }); }
    else { if (L[MG.part] === id) delete L[MG.part]; else L[MG.part] = id; }
    return magPicksDraw(); }
  if (b.id === "mgsavego") { magRead(); const name = $("#mgsave").value.trim(); if (!name) { $("#magmsg").textContent = "Name the preset"; return; }
    try { MG.o = await post("/api/magazine/preset", { name, opts: magChoices() }); const P = MG.o.presets.find(p => p.name === name); if (P) MG.pre = P.id; magDraw(); $("#magmsg").textContent = `Saved ${name}`; } catch (err) { $("#magmsg").textContent = err.message; } } };
// Pictures not on disk yet are a download: what it comes to is shown first, to make with them or with only those held.
async function magAsk(choices) {
  const E = await post("/api/magazine/estimate", choices);
  if (!E.new) return { go: true, held: false };
  return new Promise(res => { const m = $("#magmsg"), mb = E.mb < 1 ? `${Math.max(1, Math.round(E.mb * 1024))} KB` : `${E.mb.toFixed(1)} MB`;
    m.innerHTML = `<span class="magask">About ${E.new} picture${E.new === 1 ? "" : "s"} to download, ${mb}${E.light ? " (lighter pictures)" : ""}; ${E.held} already held. <button type="button" class="small primary" data-mga="all">Download and make</button><button type="button" class="small" data-mga="held">Make with held pictures</button><button type="button" class="small ghost" data-mga="no">Cancel</button></span>`;
    m.onclick = e => { const b = e.target.closest("[data-mga]"); if (!b) return; m.onclick = null; m.textContent = ""; res({ go: b.dataset.mga !== "no", held: b.dataset.mga === "held" }); }; });
}
$("#maggo").onclick = async () => { magRead(); const g = $("#maggo"); g.disabled = true;
  try { const C = magChoices(), A = C.pics ? await magAsk(C) : { go: true, held: false }; if (!A.go) return;
    $("#magmsg").textContent = "Making the magazine…";
    const r = await post("/api/magazine/make", { ...C, held: A.held }); $("#magdlg").close();
    toast(`${r.printed || r.pages} pages${r.left_out ? `, ${r.left_out} stories left out` : ""}`); edOpen(pubHost(await api(`/api/pubs/get?id=${r.pub.id}`))); loadPubs(); }
  catch (err) { $("#magmsg").textContent = err.message; } finally { g.disabled = false; } };
// Remake: a magazine's pages again on the newest day, with the choices and picks it was made with.
async function magRemake(id) { if (!confirm("Build this magazine's pages again from the last 24 hours? Comments stay; the pages it has now are kept in its history.")) return;
  const p = (PB.d.pubs || []).find(x => x.id === id) || {}, C = p.mag || {};
  let held = false;
  if (C.pics !== false) { const E = await post("/api/magazine/estimate", C);
    if (E.new) { const mb = E.mb < 1 ? `${Math.max(1, Math.round(E.mb * 1024))} KB` : `${E.mb.toFixed(1)} MB`;
      held = !confirm(`About ${E.new} picture${E.new === 1 ? "" : "s"} to download (${mb}); ${E.held} already held.\n\nOK downloads them. Cancel makes it with the pictures already held.`); } }
  toast("Making the magazine again…"); const r = await post("/api/magazine/remake", { id, held }); toast(`${r.printed || r.pages} pages${r.left_out ? `, ${r.left_out} stories left out` : ""}`); loadPubs(); }
/* Publish on Wormhole: the PDF goes up encrypted, for 24 hours, and the chosen dossier gets its QR code and link. */
const WH = { id: "", job: "" };
async function whOpen(id) {
  const p = (PB.d.pubs || []).find(x => x.id === id) || {}; WH.id = id; WH.job = "";
  $("#whh").textContent = `Publish on Wormhole: ${p.name || "magazine"}`; $("#whmsg").textContent = ""; $("#whgo").disabled = true; $("#whgo").hidden = false;
  $("#whb").innerHTML = `<p class="small muted">Printing the PDF to see its size…</p>`; $("#whdlg").showModal();
  let S; try { S = await post("/api/magazine/wormhole/size", { id }); } catch (e) { $("#whb").innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const mb = S.mb < 1 ? `${Math.max(1, Math.round(S.mb * 1024))} KB` : `${S.mb.toFixed(1)} MB`;
  $("#whb").innerHTML = S.dossiers.length ? `<p>Uploads about ${mb}, encrypted here. The link works for 24 hours.</p>
    <div class="form edf"><label>Send the code to<select id="whd">${S.dossiers.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("")}</select></label></div>` : `<p class="small muted">No dossier to send the code to.</p>`;
  $("#whgo").disabled = !S.dossiers.length;
}
$("#whgo").onclick = async () => { const g = $("#whgo"), did = $("#whd") && $("#whd").value; if (!did) return; g.disabled = true;
  try { WH.job = (await post("/api/magazine/wormhole/start", { id: WH.id, dossier: did })).job; } catch (e) { $("#whmsg").textContent = e.message; g.disabled = false; return; }
  const job = WH.job;
  for (;;) { await new Promise(r => setTimeout(r, 1500)); if (WH.job !== job) return;
    let J; try { J = await post("/api/magazine/wormhole/job", { job }); } catch (e) { $("#whmsg").textContent = e.message; break; }
    $("#whmsg").textContent = J.step || "";
    if (!J.done) continue;
    if (J.error) { $("#whmsg").textContent = J.error; g.disabled = false; break; }
    const R = J.result; g.hidden = true; $("#whmsg").textContent = `Sent to ${R.to}`;
    $("#whb").innerHTML = `<p>Online until ${esc(new Date(R.until * 1000).toLocaleString())}${R.downloads ? ` or ${R.downloads} downloads` : ""}.</p><p><a href="${esc(R.url)}" target="_blank" rel="noopener noreferrer">Open the link</a></p>`;
    loadPubs(); break; } };
// Sending always starts from nothing ticked: the editor picks who gets it.
async function sendPick(host, name) {
  const dlg = $("#postdlg"), D = PB.d || (PB.d = await api("/api/studio"));
  $("#posth").textContent = `Send editorial: ${name}`; $("#postmsg").textContent = ""; $("#postgo").textContent = "Send editorial";
  $("#postb").innerHTML = `<div class="checks">${D.dossiers.map(d => `<label><input type="checkbox" name="pd" value="${d.id}"><span>${esc(d.name)}</span></label>`).join("")}</div>`;
  $("#postgo").onclick = async () => { const ids = [...dlg.querySelectorAll('[name="pd"]:checked')].map(x => x.value); if (!ids.length) { $("#postmsg").textContent = "Pick a dossier"; return; }
    $("#postgo").disabled = true; $("#postmsg").textContent = "Sending…";
    try { const r = await host.send(ids); $("#postmsg").textContent = [r.sent.length ? "Sent to " + r.sent.join(", ") : "", ...r.errors].filter(Boolean).join(". ") || "Nothing sent"; } catch (e) { $("#postmsg").textContent = e.message; }
    $("#postgo").disabled = false; };
  dlg.showModal();
}
function sendOpen(p) {
  const dlg = $("#postdlg"), D = PB.d;
  $("#posth").textContent = `Send editorial: ${p.name}`;
  $("#postb").innerHTML = `<div class="checks">${D.dossiers.map(d => `<label><input type="checkbox" name="pd" value="${d.id}"><span>${esc(d.name)}</span></label>`).join("")}</div>
    ${p.kind === "handoff" ? `<h3>Carries the weekly handoff</h3><div class="checks">${D.dossiers.map(d => `<label><input type="checkbox" name="pa" value="${d.id}"${p.auto.includes(d.id) ? " checked" : ""}><span>${esc(d.name)}</span></label>`).join("")}</div>` : ""}`;
  $("#postgo").textContent = "Send editorial"; $("#postmsg").textContent = "";
  $("#postgo").onclick = async () => { const pick = n => [...dlg.querySelectorAll(`[name="${n}"]:checked`)].map(x => x.value); $("#postgo").disabled = true; $("#postmsg").textContent = "Sending…";
    try { if (p.kind === "handoff") await post("/api/pubs/save", { ...p, auto: pick("pa") }); const ids = pick("pd"); const r = ids.length ? await post("/api/pubs/send", { id: p.id, dossiers: ids }) : { sent: [], errors: [] };
      $("#postmsg").textContent = [r.sent.length ? "Sent to " + r.sent.join(", ") : "", ...r.errors].filter(Boolean).join(". ") || "Saved"; loadPubs(); } catch (e) { $("#postmsg").textContent = e.message; }
    $("#postgo").disabled = false; };
  dlg.showModal();
}
// Post: nothing leaves until Post is pressed, and only to the accounts ticked.
async function postOpen(what) {
  const dlg = $("#postdlg"), D = PB.d || (PB.d = await api("/api/studio")); $("#posth").textContent = "Post"; $("#postmsg").textContent = "";
  if (!D.accounts.length) { toast("Link an account on the Editorial page first"); return; }
  let draft; try { draft = await post("/api/social/draft", what); } catch (e) { toast(e.message); return; }
  $("#postb").innerHTML = `<div class="checks">${D.accounts.map(a => `<label><input type="checkbox" name="pa" value="${a.id}" data-lim="${D.social[a.kind].limit}"><span>${esc(a.name)}<small>${esc(D.social[a.kind].label)}</small></span></label>`).join("")}</div>
    <label class="small lw">Post<textarea id="posttext" rows="7">${esc(draft.text)}</textarea></label><small class="muted" id="postn"></small>
    <div class="checks"><label><input type="checkbox" id="postimg" checked><span>Cover as a picture</span></label><label><input type="checkbox" id="postpdf"><span>PDF, where the service takes one</span></label></div>`;
  const count = () => { const on = [...dlg.querySelectorAll('[name="pa"]:checked')].map(x => +x.dataset.lim), n = $("#posttext").value.length, lim = on.length ? Math.min(...on) : 0; $("#postn").textContent = lim ? `${n} of ${lim}` : `${n}`; $("#postn").classList.toggle("err", !!lim && n > lim); };
  $("#postb").oninput = count; count(); $("#postgo").textContent = "Post"; 
  $("#postgo").onclick = async () => { const ids = [...dlg.querySelectorAll('[name="pa"]:checked')].map(x => x.value); if (!ids.length) { $("#postmsg").textContent = "Tick an account"; return; }
    if (!confirm(`Post this publicly to ${ids.length} account${ids.length > 1 ? "s" : ""}?`)) return; $("#postgo").disabled = true; $("#postmsg").textContent = "Posting…";
    try { const r = await post("/api/social/post", { ...what, ids, text: $("#posttext").value, image: $("#postimg").checked, pdf: $("#postpdf").checked });
      $("#postmsg").textContent = r.results.map(x => `${x.name}: ${x.ok ? "posted" : x.error}`).join(". "); } catch (e) { $("#postmsg").textContent = e.message; }
    $("#postgo").disabled = false; };
  dlg.showModal();
}
$("#postclose").onclick = () => $("#postdlg").close();
