/* ================= Cork board =================
   One board on every profile and story trace, drawn on a canvas by this page (no libraries, offline).
   World coordinates are the board's own; V maps them to the screen. Items draw in their order, frames
   first, then the strings over them, then the pins. Every change is a snapshot for undo, and the board
   is saved a moment after the last change. */
const BD = { owner: "", b: null, src: null, V: { x: 0, y: 0, z: 1 }, sel: new Set(), tool: "select", undo: [], redo: [], dirty: false, saveT: 0,
  drag: null, pinch: null, ptrs: new Map(), firstStr: null, edit: null, raf: 0, img: new Map(), wrap: new Map(), frameAt: -1, side: true };
const BDCOL = ["#FFE97A", "#FFB3B3", "#B8E1FF", "#C9F2C2", "#E5D1FF", "#FFFFFF", "#C0392B", "#1F3F7A", "#17202C", "#2F7D4F"];
const BDTOOLS = [["select", "Select", "V"], ["pan", "Pan", "H"], ["note", "Note", "N"], ["text", "Text", "T"], ["rect", "Box", "R"], ["ellipse", "Circle", "O"],
  ["arrow", "Arrow", "A"], ["pen", "Pen", "P"], ["image", "Picture", "I"], ["article", "Article", "L"], ["string", "String", "S"], ["frame", "Frame", "F"], ["eraser", "Eraser", "E"]];
const BDSIZE = { note: [180, 140], text: [220, 40], rect: [200, 130], ellipse: [180, 130], frame: [700, 480], article: [240, 130], trace: [240, 120],
  profile: [230, 120], subject: [280, 150], noteref: [200, 130], image: [240, 180], record: [240, 130] };
const bdId = p => p + Math.random().toString(36).slice(2, 10);
const bdItem = id => BD.b.items.find(x => x.id === id);
const bdSketch = () => BD.b.style === "sketch";
const bdFont = (px, bold) => `${bold ? "700 " : ""}${px}px ${bdSketch() ? "'Segoe Print','Bradley Hand','Comic Sans MS',cursive" : "system-ui,-apple-system,'Segoe UI',sans-serif"}`;

async function boardOpen(owner, title) {
  let d; try { d = await api(`/api/board?owner=${encodeURIComponent(owner)}`); } catch (e) { toast(e.message); return; }
  Object.assign(BD, { owner, b: d.board, src: d.sources, sel: new Set(), undo: [], redo: [], dirty: false, firstStr: null, edit: null, frameAt: -1, tool: "select" });
  if (!BD.b.items.some(x => x.t === "subject") && d.sources && d.sources.subject) BD.b.items.unshift({ id: "subject", x: -140, y: -75, w: 280, h: 150, ...d.sources.subject });
  $("#bdname").textContent = title || "Cork board"; $("#bdstyle").value = BD.b.style || "clean"; $("#bdstate").textContent = "";
  bdTools(); bdSide(); bdProps();
  $("#bddlg").showModal();
  // One save state with the other editors (edit.js): Retry, a newer copy elsewhere, History, and a copy on this device.
  BD.ed = edReg("board", { label: "This board", kind: "board", id: () => BD.owner, el: () => $("#bdstate"),
    save: force => { BD.dirty = true; return bdSave(true, force); }, reload: async () => { const x = await api(`/api/board?owner=${encodeURIComponent(BD.owner)}`); BD.b = x.board; BD.undo = []; BD.redo = []; BD.sel.clear(); BD.dirty = false; bdProps(); bdDraw(); },
    snapshot: () => ({ items: BD.b.items, strings: BD.b.strings, style: BD.b.style, v: BD.b.v }), active: () => $("#bddlg").open && !BD.live, stays: () => true,
    keys: [["V H N T R O A P I L S F E", "Tools: select, pan, note, text, box, circle, arrow, pen, picture, article, string, frame, eraser"], ["Space + drag", "Pan"], ["+ − 0", "Zoom in, out, fit all"], ["Delete", "Delete what is selected"], ...ON_KEYS, ["In the list: C", "Tie it to another (C on the first, then on the second)"]] });
  if (!window.GUEST) { const kept = edKept("board", owner, BD.b.updated);
    if (kept && kept.doc && await edAsk("Unsaved changes to this board", `<p>Changes made ${esc(edWhen(kept.at))} were not saved, and were kept on this device. Put them back?</p>`, [["keep", "Put them back", "solid"], ["drop", "Discard them", "danger"]]) === "keep") {
      Object.assign(BD.b, { items: kept.doc.items, strings: kept.doc.strings, style: kept.doc.style }); bdChanged(); } }
  BD.side = innerWidth > 900; $("#bdwrap").classList.toggle("noside", !BD.side);
  bdResize(); bdFit(); bdDraw();
  // A guest is in the session from the start; a host page joins one already running on this board.
  BD.live = null; BD.roTools = false; bdLiveUi();
  if (window.GUEST) { if (d.guest) await bdLiveStart({ pid: d.guest.pid, guest: true }); return; }
  try { const st = await api("/api/live/state"); if (st.on && st.owner === owner) { const e = await post("/api/live/enter", {}); await bdLiveStart({ pid: e.pid, guest: false }); } } catch (_) {}
}
document.addEventListener("click", e => { if (e.target.closest("#bdhist") && BD.owner) edHistory("board", BD.owner, ($("#bdname").textContent || "this board"), async () => { const x = await api(`/api/board?owner=${encodeURIComponent(BD.owner)}`); BD.b = x.board; BD.undo = []; BD.redo = []; BD.sel.clear(); BD.dirty = false; bdProps(); bdDraw(); }); });
async function bdClose() {
  const L = BD.live;
  if (L && L.guest) { if (!await confirmDo("Leave the session", "You can join again with the code while the session runs.", "Leave")) return;
    try { await post("/api/live/leave", {}); } catch (_) {} liveGone("You left the session."); return; }
  if (L) { L.gone = true; BD.live = null; post("/api/live/leave", { pid: L.pid }).catch(() => {}); }
  else if (BD.dirty) bdSave(true);
  $("#bdpop").hidden = true; $("#bddlg").close(); }

/* ----- saving and undo ----- */
const bdSnap = () => JSON.stringify({ items: BD.b.items, strings: BD.b.strings, style: BD.b.style });
// In a session an undo step is a patch back over only what that step changed, not a whole board.
function bdCommit(before) { BD.undo.push(BD.live ? { p: bdPatch(bdStateNow(), bdStateOf(JSON.parse(before))) } : before); if (BD.undo.length > 120) BD.undo.shift(); BD.redo = []; bdChanged(); }
function bdChanged() { if (BD.live) bdLiveSend(); else { BD.dirty = true; if (BD.ed) BD.ed.dirty(); clearTimeout(BD.saveT); BD.saveT = setTimeout(() => bdSave(), 900); }
  bdProps(); bdDraw(); $("#bdundo").disabled = !BD.undo.length; $("#bdredo").disabled = !BD.redo.length; }
function bdStep(from, to) { const u = from.pop(); if (u == null) return;
  if (typeof u === "object") { const cur = bdStateNow(); bdApply(u.p); to.push({ p: bdPatch(bdStateNow(), cur) }); BD.sel.clear(); }
  else { to.push(bdSnap()); bdRestore(u); }
  bdChanged(); }
function bdRestore(s) { const o = JSON.parse(s); BD.b.items = o.items; BD.b.strings = o.strings; BD.b.style = o.style; BD.sel.clear(); BD.wrap.clear(); }
function bdUndo() { bdStep(BD.undo, BD.redo); }
function bdRedo() { bdStep(BD.redo, BD.undo); }
// Never throws: a failure shows on the save state with Retry; a newer copy elsewhere asks what to do (edit.js).
async function bdSave(quiet, force = false) {
  clearTimeout(BD.saveT); if (!BD.dirty || !BD.b || BD.live) return;
  BD.dirty = false; if (BD.ed) BD.ed.saving(); else $("#bdstate").textContent = "Saving…";
  try { const r = await post("/api/board/save", { owner: BD.owner, v: BD.b.v, force: !!force, items: BD.b.items, strings: BD.b.strings, style: BD.b.style });
    BD.b.v = r.v; BD.b.updated = r.updated; const pv = Object.fromEntries((r.items || []).map(x => [x.id, x.prov])); BD.b.items.forEach(x => { if (pv[x.id]) x.prov = pv[x.id]; });
    if (BD.ed && !BD.dirty) BD.ed.saved(); else if (!BD.ed) $("#bdstate").textContent = "Saved"; }
  catch (e) { BD.dirty = true; if (BD.ed) BD.ed.failed(e); else { $("#bdstate").textContent = "Not saved"; if (!quiet) toast(e.message); } }
}

/* ----- view ----- */
function bdResize() { const c = $("#bdcan"), r = c.parentElement.getBoundingClientRect(), dpr = devicePixelRatio || 1;
  c.width = Math.max(1, r.width * dpr); c.height = Math.max(1, r.height * dpr); c.style.width = r.width + "px"; c.style.height = r.height + "px"; bdDraw(); }
const bdW2S = (x, y) => [(x - BD.V.x) * BD.V.z, (y - BD.V.y) * BD.V.z];
const bdS2W = (x, y) => [x / BD.V.z + BD.V.x, y / BD.V.z + BD.V.y];
function bdBounds(xs) { if (!xs.length) return null; let a = 1e9, b = 1e9, c = -1e9, d = -1e9;
  for (const x of xs) { const r = bdRect(x); a = Math.min(a, r[0]); b = Math.min(b, r[1]); c = Math.max(c, r[0] + r[2]); d = Math.max(d, r[1] + r[3]); } return [a, b, c - a, d - b]; }
function bdRect(x) { if (x.pts) { let a = 1e9, b = 1e9, c = -1e9, d = -1e9; for (const [px, py] of x.pts) { a = Math.min(a, px); b = Math.min(b, py); c = Math.max(c, px); d = Math.max(d, py); } return [a, b, c - a, d - b]; } return [x.x, x.y, x.w, x.h]; }
function bdZoomTo(r, pad = 60) { if (!r) { BD.V = { x: -400, y: -300, z: 1 }; bdDraw(); return; } const c = $("#bdcan"), W = c.clientWidth, H = c.clientHeight;
  const z = Math.min(3, Math.max(0.05, Math.min((W - pad * 2) / Math.max(r[2], 1), (H - pad * 2) / Math.max(r[3], 1))));
  BD.V = { z, x: r[0] + r[2] / 2 - W / 2 / z, y: r[1] + r[3] / 2 - H / 2 / z }; bdDraw(); }
const bdFit = () => bdZoomTo(bdBounds(BD.b.items));
function bdZoomBy(f, sx, sy) { const c = $("#bdcan"); sx = sx ?? c.clientWidth / 2; sy = sy ?? c.clientHeight / 2;
  const [wx, wy] = bdS2W(sx, sy), z = Math.min(4, Math.max(0.05, BD.V.z * f)); BD.V = { z, x: wx - sx / z, y: wy - sy / z }; bdDraw(); }
function bdFrames() { return BD.b.items.filter(x => x.t === "frame").sort((a, b) => a.y - b.y || a.x - b.x); }
function bdFrameGo(step) { const fs = bdFrames(); if (!fs.length) { toast("No frames on this board"); return; }
  BD.frameAt = (BD.frameAt + step + fs.length) % fs.length; bdZoomTo(bdRect(fs[BD.frameAt]), 30); $("#bdfr").textContent = `${BD.frameAt + 1} of ${fs.length}`; }

/* ----- drawing ----- */
function bdDraw() { if (BD.raf) return; BD.raf = requestAnimationFrame(() => { BD.raf = 0; bdPaint(); bdMini(); }); }
let BDCORK = null;
function bdCork(ctx) { if (BDCORK) return BDCORK; const p = document.createElement("canvas"); p.width = p.height = 160; const g = p.getContext("2d");
  g.fillStyle = "#C9A26B"; g.fillRect(0, 0, 160, 160); let s = 7;
  const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 900; i++) { g.fillStyle = r() < .5 ? `rgba(90,55,20,${.08 + r() * .18})` : `rgba(255,240,210,${.06 + r() * .12})`; g.fillRect(r() * 160, r() * 160, 1 + r() * 2.2, 1 + r() * 2.2); }
  return (BDCORK = ctx.createPattern(p, "repeat")); }
function bdRng(id) { let h = 2166136261; for (const ch of id) h = Math.imul(h ^ ch.charCodeAt(0), 16777619); return () => ((h = Math.imul(h ^ (h >>> 15), 2246822507) >>> 0) % 1000) / 1000; }
function bdLine(ctx, pts, close, id) {
  if (!bdSketch()) { ctx.beginPath(); pts.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); if (close) ctx.closePath(); ctx.stroke(); return; }
  const r = bdRng(id || "x"), j = 1.6 / BD.V.z, P = close ? [...pts, pts[0]] : pts;
  for (let pass = 0; pass < 2; pass++) { ctx.beginPath(); P.forEach(([x, y], i) => { const dx = (r() - .5) * 2 * j, dy = (r() - .5) * 2 * j; i ? ctx.lineTo(x + dx, y + dy) : ctx.moveTo(x + dx, y + dy); }); ctx.stroke(); }
}
function bdWrap(ctx, text, w, font) { const k = font + "|" + w + "|" + text; if (BD.wrap.has(k)) return BD.wrap.get(k);
  ctx.font = font; const out = []; for (const para of String(text || "").split("\n")) { let line = "";
    for (const word of para.split(/\s+/)) { const t = line ? line + " " + word : word; if (ctx.measureText(t).width > w && line) { out.push(line); line = word; } else line = t; } out.push(line); }
  if (BD.wrap.size > 3000) BD.wrap.clear(); BD.wrap.set(k, out); return out; }
function bdText(ctx, text, x, y, w, h, px, color, bold) { const font = bdFont(px, bold), lines = bdWrap(ctx, text, w, font), lh = px * 1.25;
  ctx.font = font; ctx.fillStyle = color; ctx.textBaseline = "top"; for (let i = 0; i < lines.length && (i + 1) * lh <= h + 1; i++) ctx.fillText(lines[i], x, y + i * lh); }
const bdPin = x => [x.x + x.w / 2, x.y + 8];
const bdPinned = x => !["text", "rect", "ellipse", "arrow", "pen", "frame"].includes(x.t);
function bdCard(ctx, x, band, bandColor, title, meta, body) {
  ctx.fillStyle = "#FFFFFF"; ctx.fillRect(x.x, x.y, x.w, x.h);
  ctx.strokeStyle = "rgba(0,0,0,.25)"; ctx.lineWidth = 1 / BD.V.z; bdLine(ctx, [[x.x, x.y], [x.x + x.w, x.y], [x.x + x.w, x.y + x.h], [x.x, x.y + x.h]], true, x.id);
  let y = x.y + 18;
  if (band) { ctx.fillStyle = bandColor; ctx.fillRect(x.x, x.y + 14, x.w, 20); ctx.font = bdFont(11, true); ctx.fillStyle = "#fff"; ctx.textBaseline = "middle"; ctx.fillText(band.toUpperCase().slice(0, 40), x.x + 8, x.y + 24); y = x.y + 40; }
  if (meta) { ctx.font = bdFont(11); ctx.fillStyle = "#5B6576"; ctx.textBaseline = "top"; ctx.fillText(meta.slice(0, 60), x.x + 8, y); y += 16; }
  bdText(ctx, title, x.x + 8, y, x.w - 16, x.y + x.h - y - (body ? 30 : 6), 14, "#17202C", true);
  if (body) bdText(ctx, body, x.x + 8, x.y + x.h - 30, x.w - 16, 26, 11, "#5B6576");
}
function bdItemPaint(ctx, x) {
  const c = x.color, z = BD.V.z;
  ctx.save();
  if (bdPinned(x) || x.t === "text") { ctx.shadowColor = x.t === "text" ? "transparent" : "rgba(40,25,10,.35)"; ctx.shadowBlur = 8; ctx.shadowOffsetY = 3; }
  if (x.t === "note" || x.t === "noteref") {
    ctx.fillStyle = c || (x.t === "noteref" ? "#B8E1FF" : "#FFE97A"); ctx.fillRect(x.x, x.y, x.w, x.h); ctx.shadowColor = "transparent";
    if (x.t === "noteref") { ctx.font = bdFont(11, true); ctx.fillStyle = "#1F3F7A"; ctx.textBaseline = "top"; ctx.fillText((x.kind || "Note").toUpperCase(), x.x + 10, x.y + 18); }
    bdText(ctx, x.text || "", x.x + 10, x.y + (x.t === "noteref" ? 34 : 22), x.w - 20, x.h - (x.t === "noteref" ? 40 : 28), 15, "#17202C");
  } else if (x.t === "text") { ctx.shadowColor = "transparent"; bdText(ctx, x.text || "Text", x.x, x.y, x.w, x.h, x.size || 20, c || "#17202C", true); }
  else if (x.t === "rect" || x.t === "ellipse" || x.t === "frame") {
    ctx.shadowColor = "transparent"; ctx.strokeStyle = c || (x.t === "frame" ? "#17202C" : "#1F3F7A"); ctx.lineWidth = (x.t === "frame" ? 2 : 3) / Math.max(.5, z) * Math.min(1, z * 1.2);
    if (x.t === "frame") { ctx.setLineDash([10 / z, 6 / z]); ctx.fillStyle = "rgba(255,255,255,.12)"; ctx.fillRect(x.x, x.y, x.w, x.h); }
    if (x.t === "ellipse") { const pts = []; for (let i = 0; i < 48; i++) { const a = i / 48 * Math.PI * 2; pts.push([x.x + x.w / 2 + Math.cos(a) * x.w / 2, x.y + x.h / 2 + Math.sin(a) * x.h / 2]); }
      if (x.fill) { ctx.fillStyle = (c || "#1F3F7A") + "33"; ctx.beginPath(); ctx.ellipse(x.x + x.w / 2, x.y + x.h / 2, x.w / 2, x.h / 2, 0, 0, Math.PI * 2); ctx.fill(); }
      bdLine(ctx, pts, true, x.id); }
    else { if (x.fill && x.t === "rect") { ctx.fillStyle = (c || "#1F3F7A") + "33"; ctx.fillRect(x.x, x.y, x.w, x.h); } bdLine(ctx, [[x.x, x.y], [x.x + x.w, x.y], [x.x + x.w, x.y + x.h], [x.x, x.y + x.h]], true, x.id); }
    ctx.setLineDash([]);
    if (x.t === "frame") { ctx.font = bdFont(16, true); ctx.fillStyle = "#17202C"; ctx.textBaseline = "bottom"; ctx.fillText(x.title || "Frame", x.x, x.y - 6); }
  } else if (x.t === "arrow" || x.t === "pen") {
    ctx.shadowColor = "transparent"; ctx.strokeStyle = c || (x.t === "pen" ? "#17202C" : "#C0392B"); ctx.lineWidth = x.t === "pen" ? (x.size || 3) : 3; ctx.lineCap = ctx.lineJoin = "round";
    bdLine(ctx, x.pts, false, x.id);
    if (x.t === "arrow") { const [a, b] = [x.pts[x.pts.length - 2], x.pts[x.pts.length - 1]], ang = Math.atan2(b[1] - a[1], b[0] - a[0]), L = 16;
      ctx.beginPath(); ctx.moveTo(b[0], b[1]); ctx.lineTo(b[0] - L * Math.cos(ang - .45), b[1] - L * Math.sin(ang - .45)); ctx.moveTo(b[0], b[1]); ctx.lineTo(b[0] - L * Math.cos(ang + .45), b[1] - L * Math.sin(ang + .45)); ctx.stroke(); }
  } else if (x.t === "image") {
    ctx.fillStyle = "#fff"; ctx.fillRect(x.x - 6, x.y - 6, x.w + 12, x.h + 12); ctx.shadowColor = "transparent";
    let im = BD.img.get(x.src); if (!im) { im = new Image(); im.onload = bdDraw; im.src = x.src; BD.img.set(x.src, im); }
    if (im.complete && im.naturalWidth) ctx.drawImage(im, x.x, x.y, x.w, x.h); else { ctx.fillStyle = "#DDD"; ctx.fillRect(x.x, x.y, x.w, x.h); }
  } else if (x.t === "article" || x.t === "trace" || x.t === "record") {
    ctx.shadowColor = "transparent"; ctx.shadowBlur = 0;
    const when = x.published ? new Date(x.published * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
    bdCard(ctx, x, "", "", x.title || "", [x.source, when].filter(Boolean).join(" · "), x.text || x.via || "");
  } else if (x.t === "profile" || x.t === "subject") {
    ctx.shadowColor = "transparent"; ctx.shadowBlur = 0;
    bdCard(ctx, x, x.kind || "Profile", x.t === "subject" ? "#7A1F1F" : "#1F3F7A", x.title || "", "", x.sub || "");
    if (x.t === "subject") { ctx.strokeStyle = "#7A1F1F"; ctx.lineWidth = 3 / Math.max(.6, z); ctx.strokeRect(x.x - 3, x.y - 3, x.w + 6, x.h + 6); }
  }
  ctx.restore();
}
function bdStrEnds(s) { const a = bdItem(s.a), b = bdItem(s.b); if (!a || !b) return null;
  const end = x => bdPinned(x) ? bdPin(x) : x.pts ? x.pts[0] : [x.x + x.w / 2, x.y + x.h / 2]; return [end(a), end(b)]; }
function bdStrPts(s) { const e = bdStrEnds(s); if (!e) return null; const [[ax, ay], [bx, by]] = e, d = Math.hypot(bx - ax, by - ay), sag = s.style === "yarn" ? Math.min(80, d * .12) : 0;
  return { ax, ay, bx, by, cx: (ax + bx) / 2, cy: (ay + by) / 2 + sag }; }
function bdStrPaint(ctx, s) { const p = bdStrPts(s); if (!p) return;
  ctx.save(); ctx.strokeStyle = s.color || "#C0392B"; ctx.lineWidth = (s.style === "yarn" ? 3 : 2) / Math.max(.5, BD.V.z) * Math.min(1.4, BD.V.z * 1.4); ctx.lineCap = "round";
  if (s.style === "dash") ctx.setLineDash([8 / BD.V.z, 6 / BD.V.z]);
  ctx.shadowColor = "rgba(0,0,0,.3)"; ctx.shadowBlur = 3; ctx.shadowOffsetY = 2;
  const passes = bdSketch() ? 2 : 1; for (let i = 0; i < passes; i++) { const o = i ? 1.2 / BD.V.z : 0; ctx.beginPath(); ctx.moveTo(p.ax + o, p.ay); ctx.quadraticCurveTo(p.cx + o, p.cy + o, p.bx, p.by + o); ctx.stroke(); }
  if (s.label) { const mx = .25 * p.ax + .5 * p.cx + .25 * p.bx, my = .25 * p.ay + .5 * p.cy + .25 * p.by; ctx.shadowColor = "transparent"; ctx.font = bdFont(12, true);
    const w = ctx.measureText(s.label).width + 10; ctx.fillStyle = "#FFFFF0"; ctx.fillRect(mx - w / 2, my - 10, w, 20); ctx.fillStyle = "#17202C"; ctx.textBaseline = "middle"; ctx.fillText(s.label, mx - w / 2 + 5, my); }
  ctx.restore(); }
function bdPaint() { bdPaintOn($("#bdcan"), devicePixelRatio || 1); }
function bdPaintOn(c, dpr) {
  if (!c || !BD.b) return; const ctx = c.getContext("2d"), z = BD.V.z;
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.fillStyle = bdCork(ctx);
  const ox = (-BD.V.x * z * dpr) % 160, oy = (-BD.V.y * z * dpr) % 160; ctx.translate(ox, oy); ctx.fillRect(-ox - 160, -oy - 160, c.width + 320, c.height + 320);
  ctx.setTransform(dpr * z, 0, 0, dpr * z, -BD.V.x * z * dpr, -BD.V.y * z * dpr);
  const vw = [BD.V.x, BD.V.y, c.width / dpr / z, c.height / dpr / z], seen = r => r[0] < vw[0] + vw[2] + 50 && r[0] + r[2] > vw[0] - 50 && r[1] < vw[1] + vw[3] + 50 && r[1] + r[3] > vw[1] - 50;
  const items = BD.b.items;
  for (const x of items) if (x.t === "frame" && seen(bdRect(x))) bdItemPaint(ctx, x);
  for (const x of items) if (x.t !== "frame" && seen(bdRect(x))) bdItemPaint(ctx, x);
  for (const s of BD.b.strings) bdStrPaint(ctx, s);
  for (const x of items) if (bdPinned(x) && seen(bdRect(x))) { const [px, py] = bdPin(x); ctx.fillStyle = "#B3261E"; ctx.beginPath(); ctx.arc(px, py, 6, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,.6)"; ctx.beginPath(); ctx.arc(px - 2, py - 2, 2, 0, Math.PI * 2); ctx.fill(); }
  // Selection, the string being tied, the rubber band and the shape being drawn.
  ctx.lineWidth = 2 / z; ctx.strokeStyle = "#2F5BD3"; ctx.setLineDash([6 / z, 4 / z]);
  for (const id of BD.sel) { const x = bdItem(id); if (x) { const r = bdRect(x); ctx.strokeRect(r[0] - 4 / z, r[1] - 4 / z, r[2] + 8 / z, r[3] + 8 / z); }
    const s = BD.b.strings.find(q => q.id === id); if (s) { const p = bdStrPts(s); if (p) { ctx.beginPath(); ctx.moveTo(p.ax, p.ay); ctx.quadraticCurveTo(p.cx, p.cy, p.bx, p.by); ctx.stroke(); } } }
  ctx.setLineDash([]);
  const one = BD.sel.size === 1 && bdItem([...BD.sel][0]);
  if (one && !one.pts) { ctx.fillStyle = "#2F5BD3"; ctx.fillRect(one.x + one.w - 6 / z, one.y + one.h - 6 / z, 12 / z, 12 / z); }
  if (BD.firstStr) { const x = bdItem(BD.firstStr); if (x) { ctx.strokeStyle = "#C0392B"; ctx.lineWidth = 3 / z; const r = bdRect(x); ctx.strokeRect(r[0] - 6 / z, r[1] - 6 / z, r[2] + 12 / z, r[3] + 12 / z); } }
  const dr = BD.drag;
  if (dr && dr.kind === "band") { ctx.strokeStyle = "#2F5BD3"; ctx.fillStyle = "rgba(47,91,211,.08)"; ctx.lineWidth = 1 / z; const r = bdNorm(dr.x0, dr.y0, dr.x1, dr.y1); ctx.fillRect(...r); ctx.strokeRect(...r); }
  if (c.id === "bdcan") bdPeersPaint(ctx, z);
}
function bdNorm(a, b, c, d) { return [Math.min(a, c), Math.min(b, d), Math.abs(c - a), Math.abs(d - b)]; }
function bdMini() {
  const m = $("#bdmini"); if (!m || !BD.b) return; const g = m.getContext("2d"), W = m.width, H = m.height, c = $("#bdcan");
  g.clearRect(0, 0, W, H); g.fillStyle = "rgba(255,255,255,.85)"; g.fillRect(0, 0, W, H);
  const vb = [BD.V.x, BD.V.y, c.clientWidth / BD.V.z, c.clientHeight / BD.V.z], all = bdBounds(BD.b.items) || vb;
  const a = Math.min(all[0], vb[0]), b = Math.min(all[1], vb[1]), e = Math.max(all[0] + all[2], vb[0] + vb[2]), f = Math.max(all[1] + all[3], vb[1] + vb[3]);
  const k = Math.min((W - 8) / Math.max(1, e - a), (H - 8) / Math.max(1, f - b)); BD.miniMap = { a, b, k };
  for (const x of BD.b.items) { const r = bdRect(x); g.fillStyle = x.t === "frame" ? "rgba(23,32,44,.15)" : x.t === "subject" ? "#7A1F1F" : x.t === "note" ? "#E8C93A" : "#5B7090";
    g.fillRect(4 + (r[0] - a) * k, 4 + (r[1] - b) * k, Math.max(2, r[2] * k), Math.max(2, r[3] * k)); }
  g.strokeStyle = "#C0392B"; g.lineWidth = 1.5; g.strokeRect(4 + (vb[0] - a) * k, 4 + (vb[1] - b) * k, vb[2] * k, vb[3] * k);
}

/* ----- finding what is under the pointer ----- */
function bdSegDist(px, py, a, b) { const dx = b[0] - a[0], dy = b[1] - a[1], L = dx * dx + dy * dy, t = L ? Math.max(0, Math.min(1, ((px - a[0]) * dx + (py - a[1]) * dy) / L)) : 0;
  return Math.hypot(px - a[0] - t * dx, py - a[1] - t * dy); }
function bdHit(wx, wy) {
  const tol = 8 / BD.V.z;
  for (let i = BD.b.strings.length - 1; i >= 0; i--) { const s = BD.b.strings[i], p = bdStrPts(s); if (!p) continue; let prev = [p.ax, p.ay];
    for (let k = 1; k <= 16; k++) { const t = k / 16, q = [(1 - t) * (1 - t) * p.ax + 2 * (1 - t) * t * p.cx + t * t * p.bx, (1 - t) * (1 - t) * p.ay + 2 * (1 - t) * t * p.cy + t * t * p.by];
      if (bdSegDist(wx, wy, prev, q) < tol) return { str: s }; prev = q; } }
  const order = [...BD.b.items].reverse().sort((a, b) => (a.t === "frame") - (b.t === "frame"));
  for (const x of order) {
    if (bdLocked(x.id)) continue;
    if (x.pts) { for (let k = 1; k < x.pts.length; k++) if (bdSegDist(wx, wy, x.pts[k - 1], x.pts[k]) < tol + (x.size || 3) / 2) return { item: x }; continue; }
    if (x.t === "frame") { const edge = wx > x.x - tol && wx < x.x + x.w + tol && wy > x.y - 30 && wy < x.y + x.h + tol && (wy < x.y + tol * 2 || wx < x.x + tol || wx > x.x + x.w - tol || wy > x.y + x.h - tol);
      if (edge) return { item: x }; continue; }
    if (wx >= x.x && wx <= x.x + x.w && wy >= x.y && wy <= x.y + x.h) return { item: x };
  }
  return null;
}

/* ----- the pointer ----- */
function bdPos(e) { const r = $("#bdcan").getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
function bdDown(e) {
  const c = $("#bdcan"); c.setPointerCapture(e.pointerId); BD.ptrs.set(e.pointerId, bdPos(e));
  if (BD.edit) bdEditEnd();
  if (BD.ptrs.size === 2) { const [p, q] = [...BD.ptrs.values()]; BD.pinch = { d: Math.hypot(p[0] - q[0], p[1] - q[1]), z: BD.V.z, mid: [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], V: { ...BD.V } }; BD.drag = null; return; }
  const [sx, sy] = bdPos(e), [wx, wy] = bdS2W(sx, sy), tool = e.button === 1 || BD.space || (bdGuest() && BD.live.view) ? "pan" : BD.tool, hit = bdHit(wx, wy), before = bdSnap();
  if (tool === "pan") { BD.drag = { kind: "pan", sx, sy, V: { ...BD.V } }; return; }
  if (tool === "eraser") { BD.drag = { kind: "erase", before, any: false }; bdErase(wx, wy); return; }
  if (tool === "string") { const it = hit && hit.item; if (!it || it.t === "frame") { BD.firstStr = null; bdDraw(); return; }
    if (!BD.firstStr) { BD.firstStr = it.id; bdDraw(); return; }
    if (BD.firstStr !== it.id) { BD.b.strings.push({ id: bdId("s"), a: BD.firstStr, b: it.id, color: "#C0392B", style: "yarn", label: "" }); BD.firstStr = null; bdCommit(before); } return; }
  if (["note", "text", "rect", "ellipse", "frame"].includes(tool)) {
    const [w, h] = BDSIZE[tool], x = { id: bdId("i"), t: tool, x: wx, y: wy, w: tool === "note" || tool === "text" ? w : 1, h: tool === "note" || tool === "text" ? h : 1, color: "", text: tool === "note" ? "" : tool === "text" ? "Text" : undefined, title: tool === "frame" ? `Frame ${bdFrames().length + 1}` : undefined };
    BD.b.items.push(x); BD.sel = new Set([x.id]);
    if (tool === "note" || tool === "text") { bdCommit(before); bdTool("select"); bdEditStart(x); return; }
    BD.drag = { kind: "size", x, x0: wx, y0: wy, before }; return; }
  if (tool === "arrow" || tool === "pen") { const x = { id: bdId("i"), t: tool, x: 0, y: 0, w: 0, h: 0, pts: [[wx, wy], [wx, wy]], color: "", size: tool === "pen" ? 3 : undefined };
    BD.b.items.push(x); BD.drag = { kind: tool, x, before }; return; }
  // Select: the resize handle, an item or a string, or a rubber band on the board.
  const one = BD.sel.size === 1 && bdItem([...BD.sel][0]);
  if (one && !one.pts && !one.lock && Math.abs(wx - (one.x + one.w)) < 10 / BD.V.z && Math.abs(wy - (one.y + one.h)) < 10 / BD.V.z) { BD.drag = { kind: "resize", x: one, before }; return; }
  if (hit && hit.str) { BD.sel = e.shiftKey ? new Set([...BD.sel, hit.str.id]) : new Set([hit.str.id]); bdProps(); bdDraw(); return; }
  if (hit && hit.item) {
    if (e.shiftKey) { BD.sel.has(hit.item.id) ? BD.sel.delete(hit.item.id) : BD.sel.add(hit.item.id); }
    else if (!BD.sel.has(hit.item.id)) BD.sel = new Set([hit.item.id]);
    // A frame carries what lies inside it.
    if (hit.item.lock) { bdProps(); bdDraw(); onSay(`${bdName(hit.item)} is locked`); return; }
    const moving = new Set(BD.sel); for (const id of BD.sel) { const f = bdItem(id); if (f && f.t === "frame") for (const y of BD.b.items) { const r = bdRect(y); if (y !== f && r[0] >= f.x && r[1] >= f.y && r[0] + r[2] <= f.x + f.w && r[1] + r[3] <= f.y + f.h) moving.add(y.id); } }
    for (const id of [...moving]) if ((bdItem(id) || {}).lock) moving.delete(id);
    BD.drag = { kind: "move", wx, wy, ids: [...moving], start: [...moving].map(id => JSON.stringify(bdItem(id))), before, moved: false };
    bdProps(); bdDraw(); return; }
  if (!e.shiftKey) BD.sel.clear();
  BD.drag = { kind: "band", x0: wx, y0: wy, x1: wx, y1: wy }; bdProps(); bdDraw();
}
function bdMove(e) {
  if (!BD.ptrs.has(e.pointerId)) return; BD.ptrs.set(e.pointerId, bdPos(e));
  if (BD.pinch && BD.ptrs.size >= 2) { const [p, q] = [...BD.ptrs.values()], d = Math.hypot(p[0] - q[0], p[1] - q[1]), P = BD.pinch, z = Math.min(4, Math.max(.05, P.z * d / P.d));
    const mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], wx = P.mid[0] / P.z + P.V.x, wy = P.mid[1] / P.z + P.V.y; BD.V = { z, x: wx - mid[0] / z, y: wy - mid[1] / z }; bdDraw(); return; }
  const dr = BD.drag; if (!dr) return; const [sx, sy] = bdPos(e), [wx, wy] = bdS2W(sx, sy);
  if (dr.kind === "pan") { BD.V = { ...dr.V, x: dr.V.x - (sx - dr.sx) / BD.V.z, y: dr.V.y - (sy - dr.sy) / BD.V.z }; }
  else if (dr.kind === "erase") bdErase(wx, wy);
  else if (dr.kind === "size") { const r = bdNorm(dr.x0, dr.y0, wx, wy); Object.assign(dr.x, { x: r[0], y: r[1], w: r[2], h: r[3] }); }
  else if (dr.kind === "arrow") dr.x.pts[1] = [wx, wy];
  else if (dr.kind === "pen") { const l = dr.x.pts[dr.x.pts.length - 1]; if (Math.hypot(wx - l[0], wy - l[1]) * BD.V.z > 2) dr.x.pts.push([wx, wy]); }
  else if (dr.kind === "resize") { dr.x.w = Math.max(30, wx - dr.x.x); dr.x.h = Math.max(20, wy - dr.x.y); BD.wrap.clear(); }
  else if (dr.kind === "move") { const dx = wx - dr.wx, dy = wy - dr.wy; dr.moved = dr.moved || Math.hypot(dx, dy) * BD.V.z > 2;
    dr.ids.forEach((id, i) => { const x = bdItem(id), o = JSON.parse(dr.start[i]); if (!x) return; if (o.pts) x.pts = o.pts.map(([a, b]) => [a + dx, b + dy]); else { x.x = o.x + dx; x.y = o.y + dy; } }); }
  else if (dr.kind === "band") { dr.x1 = wx; dr.y1 = wy; }
  bdDraw();
}
function bdUp(e) {
  BD.ptrs.delete(e.pointerId); if (BD.ptrs.size < 2) BD.pinch = null;
  const dr = BD.drag; BD.drag = null; if (!dr) return;
  if (dr.kind === "size") { if (dr.x.w < 12 || dr.x.h < 12) { const [w, h] = BDSIZE[dr.x.t]; Object.assign(dr.x, { w, h }); } bdCommit(dr.before); bdTool("select"); }
  else if (dr.kind === "arrow" || dr.kind === "pen") { const r = bdRect(dr.x); if (r[2] + r[3] < 6) { BD.b.items = BD.b.items.filter(x => x !== dr.x); bdDraw(); } else bdCommit(dr.before); }
  else if (dr.kind === "resize" || (dr.kind === "move" && dr.moved)) bdCommit(dr.before);
  else if (dr.kind === "erase" && dr.any) bdCommit(dr.before);
  else if (dr.kind === "band") { const r = bdNorm(dr.x0, dr.y0, dr.x1, dr.y1);
    if (r[2] > 3 || r[3] > 3) for (const x of BD.b.items) { const q = bdRect(x); if (q[0] >= r[0] && q[1] >= r[1] && q[0] + q[2] <= r[0] + r[2] && q[1] + q[3] <= r[1] + r[3]) BD.sel.add(x.id); }
    bdProps(); bdDraw(); }
}
function bdErase(wx, wy) { const h = bdHit(wx, wy); if (!h) return;
  if (h.str) BD.b.strings = BD.b.strings.filter(s => s !== h.str);
  else { if (h.item.t === "subject" || h.item.lock) return; BD.b.items = BD.b.items.filter(x => x !== h.item); BD.b.strings = BD.b.strings.filter(s => s.a !== h.item.id && s.b !== h.item.id); }
  BD.drag.any = true; bdDraw(); }
function bdDbl(e) {
  const [sx, sy] = bdPos(e), [wx, wy] = bdS2W(sx, sy), h = bdHit(wx, wy);
  if (h && h.str) { bdLabel(h.str); return; }
  if (!h) return; const x = h.item;
  if (["note", "text", "frame", "noteref"].includes(x.t)) bdEditStart(x);
  else if (x.url) window.open(x.url, "_blank", "noopener");
  else if (window.GUEST) return;
  else if (x.t === "profile" && x.ref) { bdClose(); location.hash = "#profile=" + x.ref; }
  else if (x.t === "trace" && x.ref) { bdClose(); location.hash = "#trace=" + x.ref; }
}
function bdEditStart(x) {
  const ta = $("#bdedit"), [sx, sy] = bdW2S(x.x, x.t === "frame" ? x.y - 28 : x.y), z = BD.V.z, frame = x.t === "frame";
  BD.edit = { x, before: bdSnap(), key: frame ? "title" : "text" };
  Object.assign(ta.style, { display: "block", left: sx + "px", top: sy + "px", width: Math.max(120, (frame ? 300 : x.w) * z) + "px", height: Math.max(30, (frame ? 26 : x.h) * z) + "px",
    font: bdFont(Math.max(11, (x.t === "text" ? (x.size || 20) : frame ? 16 : 15) * z), x.t === "text" || frame) });
  ta.value = x[BD.edit.key] || ""; ta.focus(); ta.select(); bdLiveHi();
}
function bdEditEnd() { const ta = $("#bdedit"), ed = BD.edit; if (!ed) return; BD.edit = null; ta.style.display = "none";
  if ((ed.x[ed.key] || "") !== ta.value) { ed.x[ed.key] = ta.value; BD.wrap.clear(); bdCommit(ed.before); } bdLiveHi(); }
async function bdLabel(s) { const before = bdSnap();
  if (!await confirmDo("Label the string", `<label class="small muted" style="display:grid;gap:4px">Label<input type="text" id="bdlab" maxlength="120" value="${esc(s.label || "")}"></label>`, "Save")) return;
  s.label = ($("#bdlab").value || "").trim(); bdCommit(before); }

/* ----- adding things ----- */
function bdAdd(src, wx, wy) {
  const before = bdSnap(), t = src.t === "note" ? "noteref" : src.t, [w, h] = BDSIZE[t] || [220, 120];
  if (wx == null) { const c = $("#bdcan"); [wx, wy] = bdS2W(c.clientWidth / 2, c.clientHeight / 2); wx -= w / 2; wy -= h / 2; }
  const x = { id: bdId("i"), t, x: wx, y: wy, w, h, color: "" };
  for (const k of ["title", "source", "url", "published", "kind", "sub", "ref", "via", "text", "src"]) if (src[k] != null) x[k] = src[k];
  if (src.t === "note") { x.text = src.text; x.kind = src.kind === "analyst" ? "Analyst note" : "Editor note"; }
  if (t === "image" && src.w) { const k = Math.min(1, 320 / src.w); x.w = src.w * k; x.h = src.h * k; }
  BD.b.items.push(x); BD.sel = new Set([x.id]); bdCommit(before); return x;
}
function bdStringAll() { const before = bdSnap(), subj = BD.b.items.find(x => x.t === "subject"); if (!subj) return;
  const have = new Set(BD.b.strings.flatMap(s => s.a === subj.id ? [s.b] : s.b === subj.id ? [s.a] : []));
  let n = 0; for (const x of BD.b.items) if (x !== subj && bdPinned(x) && !have.has(x.id)) { BD.b.strings.push({ id: bdId("s"), a: subj.id, b: x.id, color: "#C0392B", style: "yarn", label: "" }); n++; }
  if (n) bdCommit(before); toast(n ? `${n} string${n === 1 ? "" : "s"} tied to ${subj.title}` : "Everything is tied already"); }
function bdTie() { const ids = [...BD.sel].filter(id => bdItem(id)); if (ids.length < 2) return; const before = bdSnap();
  for (let i = 1; i < ids.length; i++) BD.b.strings.push({ id: bdId("s"), a: ids[i - 1], b: ids[i], color: "#C0392B", style: "yarn", label: "" }); bdCommit(before); }
function bdImageData(file) { return new Promise((res, rej) => { const r = new FileReader(); r.onerror = rej; r.onload = () => { const im = new Image(); im.onerror = rej;
  im.onload = () => { const k = Math.min(1, 1600 / Math.max(im.width, im.height)), c = document.createElement("canvas"); c.width = Math.round(im.width * k); c.height = Math.round(im.height * k);
    c.getContext("2d").drawImage(im, 0, 0, c.width, c.height); res({ src: c.toDataURL(file.type === "image/png" ? "image/png" : "image/jpeg", .85), w: c.width, h: c.height }); }; im.src = r.result; }; r.readAsDataURL(file); }); }
async function bdAddImage(file) { try { const d = await bdImageData(file); bdAdd({ t: "image", ...d }); } catch (_) { toast("That picture could not be read"); } }
async function bdImageTool() {
  if (!await confirmDo("Add a picture", `<div class="row"><label class="small" style="display:grid;gap:4px">From this device<input type="file" id="bdfile" accept="image/png,image/jpeg,image/webp,image/gif"></label></div>
      <label class="small muted" style="display:grid;gap:4px;margin-top:10px">Or a link to one<input type="url" id="bdimgurl" placeholder="https://"></label>`, "Add")) return;
  const f = $("#bdfile").files[0], url = ($("#bdimgurl").value || "").trim();
  if (f) return bdAddImage(f);
  if (!url) return;
  try { const r = await bdNet("boardimg", "/api/board/image", { url }, "Add"); if (!r) return; const im = new Image(); im.onload = () => bdAdd({ t: "image", src: r.src, w: im.naturalWidth, h: im.naturalHeight }); im.src = r.src; } catch (e) { toast(e.message); }
}
function bdArticleTool() {
  const box = $("#bdpop"); box.hidden = false;
  box.innerHTML = `<div class="row"><b>Add an article</b><span class="spacer"></span><button type="button" class="ghost small" id="bdpopx">✕</button></div>
    <div class="row"><input type="search" id="bdaq" placeholder="Search what Piquet holds" style="flex:1"><button type="button" class="small" id="bdagd">Search GDELT</button></div>
    <div class="row"><input type="url" id="bdau" placeholder="Or paste a link" style="flex:1"><button type="button" class="small" id="bdaadd">Add</button></div><div id="bdares" class="bdlist"></div>`;
  const show = xs => { $("#bdares").innerHTML = xs.length ? xs.map((x, i) => `<div class="bdrow" draggable="true" data-bda="${i}"><span class="lt"><b>${esc(x.title)}</b><br><span class="small muted">${esc(x.source)}${x.published ? " · " + esc(tstamp(x.published)) : ""}</span></span><button type="button" class="small" data-bdai="${i}">+</button></div>`).join("") : `<p class="small muted">None.</p>`;
    $$("#bdares [data-bdai]").forEach(b => b.onclick = () => bdAdd(xs[+b.dataset.bdai])); $$("#bdares [data-bda]").forEach(r => r.ondragstart = ev => ev.dataTransfer.setData("text/piquet-board", JSON.stringify(xs[+r.dataset.bda]))); };
  let t; $("#bdaq").oninput = () => { clearTimeout(t); t = setTimeout(async () => { const q = $("#bdaq").value.trim(); if (q.length < 2) return; try { show((await api(`/api/board/search?q=${encodeURIComponent(q)}`)).results); } catch (e) { toast(e.message); } }, 300); };
  $("#bdagd").onclick = async () => { const q = $("#bdaq").value.trim(); if (q.length < 2) { toast("Type what to search for"); return; }
    try { const r = await bdNet("boardsearch", `/api/board/gdelt?q=${encodeURIComponent(q)}`, { q }, "Search", true); if (r) show(r.results); } catch (e) { toast(e.message); } };
  $("#bdaadd").onclick = async () => { const url = $("#bdau").value.trim(); if (!url) return;
    try { const r = await bdNet("boardart", "/api/board/article", { url }, "Add"); if (r) { bdAdd(r.item); $("#bdau").value = ""; } } catch (e) { toast(e.message); } };
  $("#bdpopx").onclick = () => { box.hidden = true; }; $("#bdaq").focus();
}
function bdSide() {
  const S = BD.src || {}, sec = (title, xs) => xs.length ? `<details${title === "Articles" || title === "Reports" ? " open" : ""}><summary><b>${title}</b> <span class="small muted">${xs.length}</span></summary>${xs.map(x => `<div class="bdrow" draggable="true" data-bds='${esc(JSON.stringify(x))}'>
      <span class="lt"><b>${esc((x.title || x.text || "").slice(0, 120))}</b><br><span class="small muted">${esc([x.kind, x.source, x.via, x.sub].filter(Boolean).join(" · ").slice(0, 90))}</span></span><button type="button" class="small" data-bdadd>+</button></div>`).join("")}</details>` : "";
  const notes = (S.notes || []).map(n => ({ t: "note", text: n.text, kind: n.kind, title: n.text.slice(0, 80) }));
  const lay = BD.owner.startsWith("p:") && !BD.roTools;
  $("#bdside").innerHTML = `<div class="row" style="margin-bottom:6px"><b>Add</b><span class="spacer"></span>${lay ? `<button type="button" class="small" id="bdlay">Lay out this profile</button>` : ""}<button type="button" class="small" id="bdall">String everything</button></div>
    ${sec(BD.owner.startsWith("t:") ? "Reports" : "Articles", S.articles || [])}${sec("Records", S.records || [])}${sec("Connections", S.connections || [])}${sec("Notes", notes)}${sec("Profiles", S.profiles || [])}${sec("Story traces", S.traces || [])}`;
  $$("#bdside [data-bds]").forEach(r => { const x = JSON.parse(r.dataset.bds); r.ondragstart = ev => ev.dataTransfer.setData("text/piquet-board", JSON.stringify(x)); r.querySelector("[data-bdadd]").onclick = () => bdAdd(x); });
  $("#bdall").onclick = bdStringAll; if (lay) $("#bdlay").onclick = bdLayout;
}
/* Lay out this profile: frames of connections, news, records and notes around the subject, strung to it.
   What is on the board already stays where it is and is not added twice. One step to undo. */
function bdLayout() {
  const S = BD.src || {}, subj = BD.b.items.find(x => x.t === "subject"); if (!subj) return;
  const have = new Set(BD.b.items.map(x => x.url || (x.t === "profile" ? "p:" + x.title : x.t === "noteref" ? "n:" + x.text : "")).filter(Boolean));
  const fresh = xs => xs.filter(x => !have.has(x.url || (x.t === "profile" ? "p:" + x.title : x.t === "note" ? "n:" + x.text : "")));
  const notes = (S.notes || []).map(n => ({ t: "note", text: n.text, kind: n.kind }));
  const G = [["Connections", fresh(S.connections || []).slice(0, 24), "top", { color: "#C0392B", style: "yarn" }],
    ["News", fresh((S.articles || []).filter(x => x.via !== "Maybe")).slice(0, 24), "right", { color: "#C0392B", style: "yarn" }],
    ["Records", fresh(S.records || []).slice(0, 16), "left", { color: "#1F3F7A", style: "dash" }],
    ["Notes", fresh(notes).slice(0, 12), "bottom", null]].filter(g => g[1].length);
  if (!G.length) { toast("Everything this profile holds is on the board already"); return; }
  const before = bdSnap(), others = BD.b.items.filter(x => x !== subj), ob = bdBounds(others), gap = 60, pad = 40, head = 56;
  const cx = subj.x + subj.w / 2, cy = subj.y + subj.h / 2;
  for (const [title, xs, side, str] of G) {
    const t0 = xs[0].t === "note" ? "noteref" : xs[0].t, [w, h] = BDSIZE[t0] || [240, 130];
    const cols = side === "left" || side === "right" ? Math.min(3, Math.ceil(Math.sqrt(xs.length))) : Math.min(6, Math.ceil(Math.sqrt(xs.length * 2)));
    const rows = Math.ceil(xs.length / cols), fw = pad * 2 + cols * w + (cols - 1) * 30, fh = head + pad + rows * h + (rows - 1) * 30;
    let fx = side === "left" ? subj.x - gap * 2 - fw : side === "right" ? subj.x + subj.w + gap * 2 : cx - fw / 2;
    let fy = side === "top" ? subj.y - gap * 2 - fh : side === "bottom" ? subj.y + subj.h + gap * 2 : cy - fh / 2;
    // Clear of what the board holds already, pushed out on its own side.
    if (ob) { if (side === "left") fx = Math.min(fx, ob[0] - gap - fw); if (side === "right") fx = Math.max(fx, ob[0] + ob[2] + gap);
      if (side === "top") fy = Math.min(fy, ob[1] - gap - fh); if (side === "bottom") fy = Math.max(fy, ob[1] + ob[3] + gap); }
    BD.b.items.push({ id: bdId("i"), t: "frame", x: fx, y: fy, w: fw, h: fh, color: "", title });
    xs.forEach((src, i) => { const x = { id: bdId("i"), t: t0, x: fx + pad + (i % cols) * (w + 30), y: fy + head + Math.floor(i / cols) * (h + 30), w, h, color: "" };
      for (const k of ["title", "source", "url", "published", "kind", "sub", "ref", "via", "text"]) if (src[k] != null) x[k] = src[k];
      if (src.t === "note") x.kind = src.kind === "analyst" ? "Analyst note" : "Editor note";
      BD.b.items.push(x);
      if (str) BD.b.strings.push({ id: bdId("s"), a: subj.id, b: x.id, color: str.color, style: str.style, label: title === "Connections" ? (src.sub || "").split(",")[0].slice(0, 40) : "" }); });
  }
  BD.sel.clear(); bdCommit(before); bdFit();
  toast(`${G.reduce((a, g) => a + g[1].length, 0)} items laid out`);
}
function bdTools() {
  $("#bdtools").innerHTML = BDTOOLS.filter(([k]) => !BD.roTools || k === "select" || k === "pan").map(([k, l, key]) => `<button type="button" data-bdt="${k}" class="${BD.tool === k ? "on" : ""}" title="${l} (${key})">${l}</button>`).join("");
  $$("#bdtools [data-bdt]").forEach(b => b.onclick = () => bdTool(b.dataset.bdt));
}
function bdTool(k) {
  if (k === "image") { bdImageTool(); return; } if (k === "article") { bdArticleTool(); return; }
  BD.tool = k; BD.firstStr = null; $$("#bdtools [data-bdt]").forEach(b => b.classList.toggle("on", b.dataset.bdt === k));
  $("#bdcan").style.cursor = { pan: "grab", select: "default", eraser: "cell", string: "crosshair" }[k] || "crosshair"; bdDraw();
}
function bdProps() {
  const box = $("#bdprops"); if (!box || !BD.b) return; const ids = [...BD.sel], items = ids.map(bdItem).filter(Boolean), strs = ids.map(id => BD.b.strings.find(s => s.id === id)).filter(Boolean);
  bdNav();
  if (!items.length && !strs.length) { box.innerHTML = `<span class="small muted" id="bdstate2"></span>`; return; }
  const colors = BDCOL.map(c => `<button type="button" class="bdsw" data-bdc="${c}" style="background:${c}" aria-label="Colour ${c}"></button>`).join("");
  box.innerHTML = `${colors}${strs.length ? `<select id="bdsst" aria-label="String style">${[["yarn", "Yarn"], ["line", "Straight"], ["dash", "Dashed"]].map(([k, l]) => `<option value="${k}"${strs[0].style === k ? " selected" : ""}>${l}</option>`).join("")}</select>
      <button type="button" class="small" id="bdslab">Label</button>` : ""}
    ${items.some(x => ["rect", "ellipse"].includes(x.t)) ? `<button type="button" class="small" id="bdfill">Fill</button>` : ""}
    ${items.length >= 2 ? `<button type="button" class="small" id="bdtie">Tie together</button>` : ""}
    ${items.length ? `<button type="button" class="small" id="bdfront">Front</button><button type="button" class="small" id="bdback">Back</button><button type="button" class="small" id="bdzsel">Zoom to</button>` : ""}
    ${BD.live && !BD.live.guest && items.length ? `<button type="button" class="small" id="bdlock">${items.every(x => BD.live.locked.has(x.id)) ? "Unlock" : "Lock"}</button>` : ""}
    <button type="button" class="small danger" id="bddel">Delete</button>${items.length === 1 ? provLine(items[0].prov) : ""}`;
  box.querySelectorAll("[data-bdc]").forEach(b => b.onclick = () => { const before = bdSnap(); items.forEach(x => x.color = b.dataset.bdc); strs.forEach(s => s.color = b.dataset.bdc); bdCommit(before); });
  const st = $("#bdsst"); if (st) st.onchange = () => { const before = bdSnap(); strs.forEach(s => s.style = st.value); bdCommit(before); };
  const sl = $("#bdslab"); if (sl) sl.onclick = () => bdLabel(strs[0]);
  const fl = $("#bdfill"); if (fl) fl.onclick = () => { const before = bdSnap(); items.forEach(x => { if (["rect", "ellipse"].includes(x.t)) x.fill = !x.fill; }); bdCommit(before); };
  const ti = $("#bdtie"); if (ti) ti.onclick = bdTie;
  const fr = $("#bdfront"); if (fr) fr.onclick = () => { const before = bdSnap(); BD.b.items = [...BD.b.items.filter(x => !BD.sel.has(x.id)), ...items]; bdCommit(before); };
  const bk = $("#bdback"); if (bk) bk.onclick = () => { const before = bdSnap(); BD.b.items = [...items, ...BD.b.items.filter(x => !BD.sel.has(x.id))]; bdCommit(before); };
  const zs = $("#bdzsel"); if (zs) zs.onclick = () => bdZoomTo(bdBounds(items));
  $("#bddel").onclick = bdDelete;
  const lk = $("#bdlock"); if (lk) lk.onclick = () => { const all = items.every(x => BD.live.locked.has(x.id)), ids = items.map(x => x.id);
    ids.forEach(id => all ? BD.live.locked.delete(id) : BD.live.locked.add(id)); post("/api/live/set", { [all ? "unlock" : "lock"]: ids }).catch(e => toast(e.message)); bdProps(); bdDraw(); };
}
function bdDelete() { if (!BD.sel.size) return; const before = bdSnap(), gone = new Set([...BD.sel].filter(id => (bdItem(id) || {}).t !== "subject" && !(bdItem(id) || {}).lock));
  if ([...BD.sel].some(id => (bdItem(id) || {}).lock)) onSay("Locked items stay. Unlock them first.");
  BD.b.items = BD.b.items.filter(x => !gone.has(x.id)); BD.b.strings = BD.b.strings.filter(s => !gone.has(s.id) && !BD.sel.has(s.id) && !gone.has(s.a) && !gone.has(s.b));
  BD.sel.clear(); bdCommit(before); }

/* ----- export and import -----
   PNG and PDF are drawn here, as the board shows (the PDF is that picture on an A4 page); SVG comes from
   Piquet, the same drawing editorials print; the board file is the whole board, pictures and all. */
const bdSlug = s => (String(s || "board").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "board");
function bdDownload(blob, name) { const a = document.createElement("a"), u = URL.createObjectURL(blob); a.href = u; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 30000); }
async function bdRender(frame, maxPx) {
  const items = BD.b.items, f = frame && bdItem(frame); let r;
  if (f) r = [f.x - 20, f.y - 34, f.w + 40, f.h + 54]; else { const b = bdBounds(items); if (!b) return null; r = [b[0] - 40, b[1] - 50, b[2] + 80, b[3] + 90]; }
  await Promise.all(items.filter(x => x.t === "image").map(x => new Promise(ok => { let im = BD.img.get(x.src); if (!im) { im = new Image(); im.onload = bdDraw; im.src = x.src; BD.img.set(x.src, im); }
    if (im.complete) ok(); else { im.addEventListener("load", ok, { once: true }); im.addEventListener("error", ok, { once: true }); } })));
  const k = Math.min(2, maxPx / Math.max(r[2], r[3])), c = document.createElement("canvas"); c.width = Math.max(1, Math.round(r[2] * k)); c.height = Math.max(1, Math.round(r[3] * k));
  const keep = { V: BD.V, sel: BD.sel, firstStr: BD.firstStr, drag: BD.drag }; Object.assign(BD, { V: { x: r[0], y: r[1], z: k }, sel: new Set(), firstStr: null, drag: null });
  try { bdPaintOn(c, 1); } finally { Object.assign(BD, keep); }
  return c;
}
// One page, the picture fitted to A4 in whichever way round suits it.
function bdPdf(c) {
  const bin = atob(c.toDataURL("image/jpeg", .92).split(",")[1]), W = c.width, H = c.height, land = W > H, PW = land ? 842 : 595, PH = land ? 595 : 842, m = 28;
  const k = Math.min((PW - 2 * m) / W, (PH - 2 * m) / H), w = W * k, h = H * k, draw = `q ${w.toFixed(2)} 0 0 ${h.toFixed(2)} ${((PW - w) / 2).toFixed(2)} ${((PH - h) / 2).toFixed(2)} cm /Im0 Do Q`;
  const objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${PW} ${PH}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>`,
    `<< /Type /XObject /Subtype /Image /Width ${W} /Height ${H} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${bin.length} >>\nstream\n${bin}\nendstream`,
    `<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`];
  let out = "%PDF-1.4\n%\xE2\xE3\xCF\xD3\n"; const at = [];
  objs.forEach((o, i) => { at.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = out.length; out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${at.map(o => String(o).padStart(10, "0") + " 00000 n \n").join("")}trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  const u8 = new Uint8Array(out.length); for (let i = 0; i < out.length; i++) u8[i] = out.charCodeAt(i) & 255; return new Blob([u8], { type: "application/pdf" });
}
async function bdExport(kind, frame) {
  const f = frame && bdItem(frame), name = bdSlug($("#bdname").textContent) + (f ? "-" + bdSlug(f.title || "frame") : "");
  try {
    if (kind === "file") { bdDownload(new Blob([JSON.stringify({ kind: "cork-board", version: 1, from: BD.owner, name: $("#bdname").textContent, exported: Math.round(Date.now() / 1000), style: BD.b.style, items: BD.b.items, strings: BD.b.strings })], { type: "application/json" }), bdSlug($("#bdname").textContent) + ".board.json"); return; }
    if (kind === "svg") { await bdSave(true); bdDownload(await fetchBlob(`/api/board/svg?owner=${encodeURIComponent(BD.owner)}&frame=${encodeURIComponent(frame || "")}`), name + ".svg"); return; }
    const c = await bdRender(frame, kind === "pdf" ? 3000 : 4000); if (!c) { toast("Nothing to export"); return; }
    if (kind === "pdf") bdDownload(bdPdf(c), name + ".pdf"); else c.toBlob(b => b ? bdDownload(b, name + ".png") : toast("The picture is too large"), "image/png");
  } catch (e) { toast(e.message); }
}
function bdExportBox() {
  const box = $("#bdpop"), fs = bdFrames(); box.hidden = false;
  box.innerHTML = `<div class="row"><b>Export</b><span class="spacer"></span><button type="button" class="ghost small" id="bdpopx">✕</button></div>
    <label class="small" style="display:grid;gap:4px">Part<select id="bdxpart"><option value="">Whole board</option>${fs.map(f => `<option value="${esc(f.id)}">${esc(f.title || "Frame")}</option>`).join("")}</select></label>
    <div class="row"><button type="button" class="small" data-bdx="png">PNG</button><button type="button" class="small" data-bdx="svg">SVG</button><button type="button" class="small" data-bdx="pdf">PDF</button><button type="button" class="small" data-bdx="file">Board file</button></div>`;
  $$("#bdpop [data-bdx]").forEach(b => b.onclick = () => bdExport(b.dataset.bdx, $("#bdxpart").value));
  $("#bdpopx").onclick = () => { box.hidden = true; };
}
// A board file back on a board: added beside what is there, or in its place. The file's subject is this
// board's own when it came from here, and a profile card when it came from another.
async function bdImport() {
  if (!await confirmDo("Import a board file", `<label class="small" style="display:grid;gap:4px">Board file<input type="file" id="bdimpf" accept=".json,application/json"></label>
      <div class="row" style="margin-top:10px"><label class="small lc"><input type="radio" name="bdimpm" value="add" checked> Add to this board</label><label class="small lc"><input type="radio" name="bdimpm" value="replace"> Replace this board</label></div>`, "Import")) return;
  const file = $("#bdimpf").files[0], mode = (document.querySelector("input[name=bdimpm]:checked") || {}).value || "add"; if (!file) return;
  let d; try { d = JSON.parse(await file.text()); } catch (_) { d = null; }
  if (!d || d.kind !== "cork-board" || !Array.isArray(d.items)) { toast("That is not a board file"); return; }
  const r = bdImportMerge(d, mode); if (!r) return; bdFit(); toast(`${r} item${r === 1 ? "" : "s"} imported`);
}
function bdImportMerge(d, mode) {
  const before = bdSnap(), same = d.from === BD.owner, subj = BD.b.items.find(x => x.t === "subject"), ids = new Map(), add = mode !== "replace";
  const ok = x => x && typeof x === "object" && typeof x.t === "string" && typeof x.id === "string";
  let items = d.items.filter(ok).map(x => ({ ...x })), strings = (Array.isArray(d.strings) ? d.strings : []).filter(q => q && typeof q === "object").map(q => ({ ...q }));
  items = items.flatMap(x => { if (x.t !== "subject") return [x]; if (!same) return [{ ...x, t: "profile" }]; if (add && subj) { ids.set(x.id, subj.id); return []; } return [x]; });
  if (!items.length) { toast("That board file is empty"); return 0; }
  if (add || !same) { items.forEach(x => { const n = bdId("i"); ids.set(x.id, n); x.id = n; }); strings.forEach(q => { q.id = bdId("s"); }); }
  if (add) { const cur = bdBounds(BD.b.items), got = bdBounds(items); if (cur && got) { const dx = cur[0] + cur[2] + 200 - got[0], dy = cur[1] - got[1];
      items.forEach(x => { if (x.pts) x.pts = x.pts.map(([a, b]) => [a + dx, b + dy]); else { x.x += dx; x.y += dy; } }); } }
  strings = strings.map(q => ({ ...q, a: ids.get(q.a) || q.a, b: ids.get(q.b) || q.b }));
  const keepSubj = !add && subj && !items.some(x => x.t === "subject") ? [subj] : [];
  const all = add ? [...BD.b.items, ...items] : [...keepSubj, ...items], have = new Set(all.map(x => x.id));
  BD.b.items = all; BD.b.strings = [...(add ? BD.b.strings : []), ...strings.filter(q => have.has(q.a) && have.has(q.b) && q.a !== q.b)];
  if (!add && (d.style === "sketch" || d.style === "clean")) { BD.b.style = d.style; $("#bdstyle").value = d.style; }
  BD.sel = new Set(add ? items.map(x => x.id) : []); BD.wrap.clear(); bdCommit(before); return items.length;
}

/* ----- hosting on the home network -----
   While a session runs, every change goes out as a patch (the items and strings it touched, by id) and
   everyone else's patches come in through a long poll. The last patch to touch an item wins. Undo keeps
   patches too, so it takes back only this person's own changes. */
const bdLive = () => BD.live;
const bdGuest = () => !!(BD.live && BD.live.guest);
const bdLocked = id => !!(BD.live && BD.live.guest && BD.live.locked.has(id));
function bdStateOf(o) {
  return { i: new Map(o.items.map(x => [x.id, JSON.stringify(x)])), order: o.items.map(x => x.id),
    s: new Map(o.strings.map(x => [x.id, JSON.stringify(x)])), sorder: o.strings.map(x => x.id), style: o.style || "clean" };
}
const bdStateNow = () => bdStateOf(BD.b);
// What turns state A into state B: each item and string that differs, by id; the order when it moved.
function bdPatch(A, B) {
  const p = { i: {}, s: {} };
  for (const [k, q] of [["i", "order"], ["s", "sorder"]]) {
    for (const [id, j] of B[k]) if (A[k].get(id) !== j) p[k][id] = JSON.parse(j);
    for (const id of A[k].keys()) if (!B[k].has(id)) p[k][id] = null;
    const a = A[q].filter(id => B[k].has(id)), b = B[q].filter(id => A[k].has(id));
    if (a.join("\u0001") !== b.join("\u0001")) p[q] = B[q];
  }
  if (A.style !== B.style) p.style = B.style;
  return p;
}
const bdPatchEmpty = p => !Object.keys(p.i).length && !Object.keys(p.s).length && !p.order && !p.sorder && !p.style;
// A patch onto the board. Items change in place, so a drag or a text box holding one keeps it.
function bdApply(p) {
  for (const [k, list] of [["i", "items"], ["s", "strings"]]) for (const [id, x] of Object.entries(p[k] || {})) {
    const at = BD.b[list].findIndex(q => q.id === id);
    if (x === null) { if (at >= 0) BD.b[list].splice(at, 1); BD.sel.delete(id); continue; }
    if (at >= 0) { const o = BD.b[list][at]; for (const key of Object.keys(o)) if (!(key in x)) delete o[key]; Object.assign(o, x); }
    else BD.b[list].push({ ...x });
  }
  for (const [q, list] of [["order", "items"], ["sorder", "strings"]]) if (Array.isArray(p[q])) {
    const pos = new Map(p[q].map((id, i) => [id, i])), n = p[q].length;
    BD.b[list] = BD.b[list].map((x, i) => [x, pos.has(x.id) ? pos.get(x.id) : n + i]).sort((a, b) => a[1] - b[1]).map(r => r[0]);
  }
  if (p.style) { BD.b.style = p.style; $("#bdstyle").value = p.style; }
  BD.wrap.clear();
}
// A patch from someone else: onto the board and onto what this page knows the server holds.
function bdApplyRemote(p) {
  bdApply(p); const S = BD.live.synced;
  for (const [k, q] of [["i", "order"], ["s", "sorder"]]) {
    for (const [id, x] of Object.entries(p[k] || {})) { if (x === null) { S[k].delete(id); S[q] = S[q].filter(y => y !== id); } else { if (!S[k].has(id)) S[q].push(id); S[k].set(id, JSON.stringify(x)); } }
    if (Array.isArray(p[q])) S[q] = p[q].slice();
  }
  if (p.style) S.style = p.style;
}
async function bdLiveSend() {
  const L = BD.live; if (!L || L.gone) return;
  if (L.sending) { L.again = true; return; }
  let now = bdStateNow(), p = bdPatch(L.synced, now);
  if (L.guest) {
    // View-only, or a locked item: put it back as the board has it.
    const back = { i: {}, s: {} };
    if (L.view) { Object.assign(back, bdPatch(now, L.synced)); p = { i: {}, s: {} }; toast("The host made this board view-only"); }
    else for (const id of Object.keys(p.i)) if (L.locked.has(id)) { back.i[id] = L.synced.i.has(id) ? JSON.parse(L.synced.i.get(id)) : null; delete p.i[id]; }
    if (!bdPatchEmpty(back)) { bdApply(back); bdDraw(); now = bdStateNow(); }
  }
  if (bdPatchEmpty(p)) return;
  L.synced = now; L.sending = true; $("#bdstate").textContent = "Saving…";
  try { const r = await post("/api/live/ops", { pid: L.guest ? undefined : L.pid, patch: p });
    if (r.fix) { bdApplyRemote(r.fix); bdDraw(); } $("#bdstate").textContent = "Saved"; }
  catch (e) { $("#bdstate").textContent = "Not saved"; if (!L.gone) toast(e.message); }
  finally { L.sending = false; if (L.again) { L.again = false; bdLiveSend(); } }
}
function bdLiveHi() {
  const L = BD.live; if (!L || L.gone) return; const t = Date.now();
  if (t - (L.hiAt || 0) < 150) { clearTimeout(L.hiT); L.hiT = setTimeout(bdLiveHi, 160); return; }
  L.hiAt = t; const [x, y] = L.ptr || [null, null];
  post("/api/live/hi", { pid: L.guest ? undefined : L.pid, x, y, edit: BD.edit ? BD.edit.x.id : "", sel: [...BD.sel].slice(0, 50) }).catch(() => {});
}
async function bdLiveStart(o) {
  BD.live = { ...o, seq: 0, pv: -1, synced: null, people: [], locked: new Set(), view: false, export: true, queue: [], waits: new Map(), log: [] };
  BD.undo = []; BD.redo = []; $("#bdundo").disabled = $("#bdredo").disabled = true;
  try {
    const q = o.guest ? "" : `&pid=${encodeURIComponent(o.pid)}`, first = await api(`/api/live/poll?since=-1&pv=-1&wait=0${q}`);
    if (first.ended) { bdLiveStop("The session has ended."); return; }
    // The board as it stands now; anything newer comes in from the poll and sets the same items again.
    const d = await api(`/api/board?owner=${encodeURIComponent(BD.owner)}`);
    BD.b.items = d.board.items; BD.b.strings = d.board.strings; BD.b.style = d.board.style || "clean"; BD.b.v = d.board.v;
    if (!BD.b.items.some(x => x.t === "subject") && BD.src && BD.src.subject) BD.b.items.unshift({ id: "subject", x: -140, y: -75, w: 280, h: 150, ...BD.src.subject });
    BD.live.synced = bdStateOf({ items: d.board.items, strings: d.board.strings, style: d.board.style });
    BD.live.seq = first.seq; bdLiveTake(first); BD.wrap.clear(); bdDraw();
    if (BD.b.items.length !== d.board.items.length) bdLiveSend();
  } catch (e) { toast(e.message); BD.live = null; return; }
  bdLiveUi(); bdLivePoll();
}
function bdLiveTake(r) {
  const L = BD.live; Object.assign(L, { pv: r.pv, people: r.people || [], locked: new Set(r.locked || []), view: !!r.view, export: r.export !== false });
  if (r.queue) L.queue = r.queue;
  if (L.guest) for (const id of L.locked) if (BD.sel.delete(id)) bdProps();
  for (const a of r.answers || []) { const w = L.waits.get(a.id); if (!w) continue; L.waits.delete(a.id); a.ok ? w.res(a.result) : w.rej(new Error(a.error)); }
}
async function bdLivePoll() {
  const L = BD.live; if (!L || L.polling) return; L.polling = true;
  while (BD.live === L && !L.gone) {
    try {
      const r = await api(`/api/live/poll?since=${L.seq}&pv=${L.pv}${L.guest ? "" : "&pid=" + encodeURIComponent(L.pid)}`);
      if (BD.live !== L) break;
      if (r.ended) { bdLiveStop("The session has ended."); break; }
      if (r.reload) { const d = await api(`/api/board?owner=${encodeURIComponent(BD.owner)}`); BD.b.items = d.board.items; BD.b.strings = d.board.strings; BD.b.style = d.board.style;
        L.synced = bdStateOf(d.board); BD.sel.clear(); BD.wrap.clear(); }
      const had = new Set(BD.b.items.map(x => x.id)), was = new Map((L.people || []).map(p => [p.id, p.name]));
      for (const op of r.ops || []) bdApplyRemote(op.patch);
      bdLiveSay(r, had, was);
      L.seq = r.seq; bdLiveTake(r); bdLiveUi(); bdDraw(); if ((r.ops || []).length) bdProps();
    } catch (e) { if (BD.live !== L || L.gone) break; await new Promise(ok => setTimeout(ok, 2000)); }
  }
  L.polling = false;
}
// Out of the session: a guest sees why; a host page goes back to saving the board on its own.
async function bdLiveStop(msg) {
  const L = BD.live; if (!L) return; L.gone = true; BD.live = null; for (const w of L.waits.values()) w.rej(new Error(msg || "The session has ended."));
  if (L.guest) { liveGone(msg); return; }
  try { const d = await api(`/api/board?owner=${encodeURIComponent(BD.owner)}`); BD.b.v = d.board.v; } catch (_) {}
  BD.undo = []; BD.redo = []; bdLiveUi(); bdDraw(); if (msg) toast(msg);
}
function liveGone(msg) {
  if (!window.GUEST || document.querySelector(".gend")) return; if (BD.live) { BD.live.gone = true; BD.live = null; }
  const d = document.createElement("div"); d.className = "gend"; d.innerHTML = `<div><h2>${esc(msg || "The session has ended.")}</h2><p class="muted">The board stays with the host.</p></div>`;
  document.body.appendChild(d); try { $("#bddlg").close(); } catch (_) {}
}
// A download from a guest waits for the host; everyone else sees the data popup first.
async function bdNet(what, path, body, label, get) {
  if (bdGuest()) {
    const { id } = await post("/api/live/ask", { what, body }); toast("Asked the host");
    return new Promise((res, rej) => BD.live.waits.set(id, { res, rej }));
  }
  if (!await askData(what, {}, null, label)) return null;
  return get ? api(path) : post(path, body);
}
const BDASK = { boardimg: b => ["/api/board/image", false], boardart: b => ["/api/board/article", false], boardsearch: b => [`/api/board/gdelt?q=${encodeURIComponent(b.q || "")}`, true] };
async function bdApprove(q, ok) {
  try {
    if (!ok) { await post("/api/live/answer", { id: q.id, ok: false }); return; }
    const [path, get] = BDASK[q.what](q.body); let r;
    try { r = await bdNet(q.what, path, q.body, "Approve", get); } catch (e) { await post("/api/live/answer", { id: q.id, ok: false, error: e.message }); return; }
    if (r) await post("/api/live/answer", { id: q.id, ok: true, result: r });
  } catch (e) { toast(e.message); }
}
async function bdHost() {
  if (bdLive()) { bdSessionBox(); return; }
  try { await bdSave(true); const r = await post("/api/live/start", { owner: BD.owner }); const e = await post("/api/live/enter", {}); await bdLiveStart({ pid: e.pid, guest: false }); BD.live && bdSessionBox(); }
  catch (e) { toast(e.message); }
}
// The top bar while hosting or joined: the Session button, and what guests may not do.
function bdLiveUi() {
  const L = BD.live, g = bdGuest(), btn = $("#bdhost");
  if (btn) { btn.hidden = !!window.GUEST && !L; const n = L ? L.people.length : 0, w = L && !g ? L.queue.length : 0;
    btn.textContent = L ? `Session · ${n}${w ? ` · ${w} to approve` : ""}` : "Host"; btn.classList.toggle("primary", !!w); }
  if (window.GUEST) { const ro = !!(L && L.view);
    $("#bdimp").hidden = ro; $("#bdexp").hidden = !(L && L.export); $("#bdstyle").disabled = ro; $("#bdsidebtn").hidden = ro; $("#bdx").textContent = "Leave";
    if (ro && BD.side) { BD.side = false; $("#bdwrap").classList.add("noside"); setTimeout(bdResize, 0); }
    if (ro !== !!BD.roTools) { BD.roTools = ro; if (ro) bdTool("select"); bdTools(); } }
  // The panel redraws only when who is here, what waits or what guests may do has changed.
  const sig = L ? JSON.stringify([L.people.map(p => p.id + p.name), L.queue.map(q => q.id), L.view, L.export]) : "";
  if (sig !== BD.liveSig) { BD.liveSig = sig; if (!$("#bdpop").hidden && $("#bdpop").dataset.box === "session") bdSessionBox(true); }
}
async function bdSessionBox(refresh) {
  const L = BD.live, box = $("#bdpop"); if (!L) { box.hidden = true; return; }
  let H = L.hostView; if (!L.guest && (!H || !refresh)) { try { H = L.hostView = await api("/api/live/state"); } catch (_) {} }
  if (!refresh) { try { L.log = (await api("/api/live/log")).log; } catch (_) {} }
  const dot = c => `<span class="bddot" style="background:${esc(c)}"></span>`;
  const people = L.people.map(p => `<div class="bdrow"><span class="lt">${dot(p.color)} ${esc(p.name)}${p.id === L.pid ? " (you)" : ""}</span>${!L.guest && p.role === "guest" ? `<button type="button" class="small" data-bdkick="${esc(p.id)}">Remove</button>` : ""}</div>`).join("");
  const asks = !L.guest && L.queue.length ? `<b>To approve</b>${L.queue.map(q => `<div class="bdrow"><span class="lt">${esc(q.name)}: ${esc(q.label)}<br><span class="small muted">${esc(q.body.url || q.body.q || "")}</span></span>
      <button type="button" class="small" data-bdok="${esc(q.id)}">Approve</button><button type="button" class="small" data-bdno="${esc(q.id)}">Turn down</button></div>`).join("")}` : "";
  const log = (L.log || []).slice(0, 60).map(e => `<div class="small"><span class="muted">${esc(tstamp(e.at))}</span> ${esc(e.who)} ${esc(e.act)} ${esc(e.what)}</div>`).join("");
  box.dataset.box = "session"; box.hidden = false;
  box.innerHTML = `<div class="row"><b>Session</b><span class="spacer"></span><button type="button" class="ghost small" id="bdpopx">✕</button></div>
    ${!L.guest && H && H.on ? `<div class="bdjoin"><div class="bdqr">${H.qr}</div><div><div class="small muted">Join at</div><b class="bdurl">${esc(H.url)}</b><div class="small muted">Code</div><b class="bdcode">${esc(H.code.replace(/(\d{3})/, "$1 "))}</b></div></div>
      <label class="small lc"><input type="checkbox" id="bdlview"${L.view ? " checked" : ""}> Guests only view</label>
      <label class="small lc"><input type="checkbox" id="bdlexp"${L.export ? " checked" : ""}> Guests can export</label>` : ""}
    ${asks}<b>People</b>${people || `<p class="small muted">Nobody yet.</p>`}
    <details><summary class="small"><b>Session log</b></summary><div class="bdlog">${log || `<p class="small muted">Nothing yet.</p>`}</div></details>
    <div class="row"><span class="spacer"></span>${L.guest ? `<button type="button" class="small" id="bdlleave">Leave</button>` : `<button type="button" class="small danger" id="bdlend">End session</button>`}</div>`;
  $("#bdpopx").onclick = () => { box.hidden = true; box.dataset.box = ""; };
  $$("#bdpop [data-bdkick]").forEach(b => b.onclick = () => post("/api/live/set", { kick: b.dataset.bdkick }).catch(e => toast(e.message)));
  $$("#bdpop [data-bdok]").forEach(b => b.onclick = () => bdApprove(L.queue.find(q => q.id === b.dataset.bdok), true));
  $$("#bdpop [data-bdno]").forEach(b => b.onclick = () => bdApprove(L.queue.find(q => q.id === b.dataset.bdno), false));
  const v = $("#bdlview"); if (v) v.onchange = () => post("/api/live/set", { view: v.checked }).catch(e => toast(e.message));
  const x = $("#bdlexp"); if (x) x.onchange = () => post("/api/live/set", { export: x.checked }).catch(e => toast(e.message));
  const end = $("#bdlend"); if (end) end.onclick = async () => { if (!await confirmDo("End the session", "Everyone else leaves the board at once. Their changes stay on it.", "End session")) return;
    try { await post("/api/live/end", {}); } catch (_) {} box.hidden = true; bdLiveStop(); };
  const lv = $("#bdlleave"); if (lv) lv.onclick = bdClose;
}
// Everyone else in the session, over the board: what they have selected, what they type in, their pointer.
function bdPeersPaint(ctx, z) {
  const L = BD.live; if (!L) return;
  ctx.font = `700 ${12 / z}px system-ui,sans-serif`;
  for (const id of L.locked) { const x = bdItem(id); if (!x) continue; const r = bdRect(x), w = ctx.measureText("Locked").width + 10 / z;
    ctx.fillStyle = "rgba(23,32,44,.75)"; ctx.fillRect(r[0] + r[2] - w, r[1] - 18 / z, w, 16 / z); ctx.fillStyle = "#fff"; ctx.fillText("Locked", r[0] + r[2] - w + 5 / z, r[1] - 6 / z); }
  for (const p of L.people) {
    if (p.id === L.pid) continue;
    ctx.strokeStyle = p.color; ctx.lineWidth = 2 / z;
    for (const id of p.sel || []) { const x = bdItem(id); if (!x) continue; const r = bdRect(x); ctx.setLineDash([4 / z, 3 / z]); ctx.strokeRect(r[0] - 7 / z, r[1] - 7 / z, r[2] + 14 / z, r[3] + 14 / z); }
    ctx.setLineDash([]);
    const ed = p.edit && bdItem(p.edit);
    if (ed) { const r = bdRect(ed), t = `${p.name} is typing`, w = ctx.measureText(t).width + 10 / z; ctx.lineWidth = 3 / z; ctx.strokeRect(r[0] - 5 / z, r[1] - 5 / z, r[2] + 10 / z, r[3] + 10 / z);
      ctx.fillStyle = p.color; ctx.fillRect(r[0] - 5 / z, r[1] + r[3] + 6 / z, w, 18 / z); ctx.fillStyle = "#fff"; ctx.fillText(t, r[0], r[1] + r[3] + 19 / z); }
    if (p.x == null) continue;
    ctx.fillStyle = p.color; ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x + 4 / z, p.y + 16 / z); ctx.lineTo(p.x + 7 / z, p.y + 9 / z); ctx.lineTo(p.x + 14 / z, p.y + 7 / z); ctx.closePath(); ctx.fill();
    const w = ctx.measureText(p.name).width + 10 / z; ctx.fillRect(p.x + 12 / z, p.y + 14 / z, w, 17 / z); ctx.fillStyle = "#fff"; ctx.fillText(p.name, p.x + 17 / z, p.y + 27 / z);
  }
}
async function liveGuestBoot() { await boardOpen(GUEST.owner, GUEST.name); }

/* ----- wiring, once ----- */
(function bdBind() {
  const c = $("#bdcan");
  c.addEventListener("pointerdown", bdDown); c.addEventListener("pointermove", bdMove); c.addEventListener("pointerup", bdUp); c.addEventListener("pointercancel", bdUp);
  c.addEventListener("dblclick", bdDbl);
  c.addEventListener("wheel", e => { e.preventDefault(); const [sx, sy] = bdPos(e);
    if (e.ctrlKey || e.metaKey) bdZoomBy(Math.exp(-e.deltaY / 300), sx, sy); else { BD.V.x += e.deltaX / BD.V.z; BD.V.y += e.deltaY / BD.V.z; bdDraw(); } }, { passive: false });
  c.addEventListener("dragover", e => e.preventDefault());
  c.addEventListener("drop", e => { e.preventDefault(); const [sx, sy] = bdPos(e), [wx, wy] = bdS2W(sx, sy);
    const raw = e.dataTransfer.getData("text/piquet-board"); if (raw) { try { bdAdd(JSON.parse(raw), wx, wy); } catch (_) {} return; }
    const f = [...(e.dataTransfer.files || [])].find(f => f.type.startsWith("image/")); if (f) bdAddImage(f); });
  $("#bdmini").addEventListener("pointerdown", e => { const m = BD.miniMap; if (!m) return; const r = e.target.getBoundingClientRect(), cv = $("#bdcan");
    const wx = (e.clientX - r.left - 4) / m.k + m.a, wy = (e.clientY - r.top - 4) / m.k + m.b; BD.V.x = wx - cv.clientWidth / 2 / BD.V.z; BD.V.y = wy - cv.clientHeight / 2 / BD.V.z; bdDraw(); });
  $("#bdedit").addEventListener("blur", bdEditEnd); $("#bdedit").addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); bdEditEnd(); } });
  $("#bdundo").onclick = bdUndo; $("#bdredo").onclick = bdRedo; $("#bdzin").onclick = () => bdZoomBy(1.25); $("#bdzout").onclick = () => bdZoomBy(.8); $("#bdfit").onclick = bdFit;
  $("#bdexp").onclick = bdExportBox; $("#bdimp").onclick = bdImport; $("#bdhost").onclick = bdHost;
  c.addEventListener("pointermove", e => { if (!BD.live) return; BD.live.ptr = bdS2W(...bdPos(e)); bdLiveHi(); });
  c.addEventListener("pointerup", () => { if (BD.live) bdLiveHi(); });
  $("#bdfprev").onclick = () => bdFrameGo(-1); $("#bdfnext").onclick = () => bdFrameGo(1); $("#bdx").onclick = bdClose;
  $("#bdsidebtn").onclick = () => { BD.side = !BD.side; if (BD.side) bdNavOn(false); $("#bdwrap").classList.toggle("noside", !BD.side); setTimeout(bdResize, 0); };
  $("#bdnavbtn").onclick = () => bdNavOn(!$("#bdwrap").classList.contains("navon"));
  $("#bdstyle").onchange = () => { const before = bdSnap(); BD.b.style = $("#bdstyle").value; BD.wrap.clear(); bdCommit(before); };
  $("#bddlg").addEventListener("cancel", e => { if (BD.edit) { e.preventDefault(); bdEditEnd(); return; } e.preventDefault(); bdClose(); });
  addEventListener("resize", () => { if ($("#bddlg").open) bdResize(); });
  document.addEventListener("paste", e => { if (!$("#bddlg").open || BD.edit || /INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
    const f = [...(e.clipboardData.files || [])].find(f => f.type.startsWith("image/")); if (f) { e.preventDefault(); bdAddImage(f); } });
  document.addEventListener("keydown", e => { if (!$("#bddlg").open || BD.edit || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
    if (e.key === " ") { BD.space = true; e.preventDefault(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? bdRedo() : bdUndo(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); bdRedo(); return; }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); bdDelete(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    // Arrow keys move what is selected (Shift: ten times as far), frames with what is in them, locked items staying.
    const st = onArrow(e);
    if (st && BD.sel.size && !e.target.closest(".bdnav, .bdside, .bdprops, .bdtop, .bdtools, .bdpop")) { e.preventDefault(); bdNudge(st[0], st[1]); return; }
    const t = BDTOOLS.find(x => x[2].toLowerCase() === e.key.toLowerCase()); if (t) bdTool(t[0]);
    if (e.key === "+" || e.key === "=") bdZoomBy(1.25); if (e.key === "-") bdZoomBy(.8); if (e.key === "0") bdFit(); });
  document.addEventListener("keyup", e => { if (e.key === " ") BD.space = false; });
})();

/* ----- objects (objnav.js): the board as a tree (frames hold what lies inside them, an item holds the strings tied
   from it), every item moved, sized, reordered, locked, tied and deleted by keyboard or touch, placed by numbers; the
   board read out in order; what others in a session change said aloud. */
const BD_KIND = { note: "Note", text: "Text", rect: "Box", ellipse: "Circle", arrow: "Arrow", pen: "Drawing", image: "Picture", article: "Article", profile: "Profile",
  trace: "Report", frame: "Frame", subject: "Subject", noteref: "Note", record: "Record" };
const bdKind = x => (x.t === "noteref" || x.t === "profile" || x.t === "subject") && x.kind ? x.kind : x.t === "trace" && x.ref ? "Story trace" : BD_KIND[x.t] || x.t;
const bdName = x => { const t = String(x.title || x.text || x.label || "").trim().replace(/\s+/g, " "); return t ? t.slice(0, 80) : bdKind(x); };
// The smallest frame an item lies wholly inside, as a frame carries what is in it.
function bdFrameOf(x, frames) {
  const r = bdRect(x); let best = null;
  for (const f of frames) if (f !== x && r[0] >= f.x && r[1] >= f.y && r[0] + r[2] <= f.x + f.w && r[1] + r[3] <= f.y + f.h && (!best || f.w * f.h < best.w * best.h)) best = f;
  return best;
}
const bdWhere = x => { const r = bdRect(x); return `at ${Math.round(r[0])}, ${Math.round(r[1])}, ${Math.round(r[2])} by ${Math.round(r[3])}`; };
function bdContents(f) { return BD.b.items.filter(y => { const r = bdRect(y); return y !== f && r[0] >= f.x && r[1] >= f.y && r[0] + r[2] <= f.x + f.w && r[1] + r[3] <= f.y + f.h; }); }
const BD_NAV = {
  title: "On this board", noun: "this board", empty: "The board is empty.",
  list() {
    if (!BD.b) return [];
    const frames = BD.b.items.filter(x => x.t === "frame"), out = [];
    // Reading order: top to bottom, then left to right, as the printed board lists them.
    const xs = [...BD.b.items].sort((a, b) => Math.round(a.y / 40) - Math.round(b.y / 40) || a.x - b.x);
    for (const x of xs) { const f = bdFrameOf(x, frames);
      out.push({ id: x.id, kind: bdKind(x), name: bdName(x), where: bdWhere(x) + (x.t === "frame" ? `, holds ${onPlural(bdContents(x).length, "item")}` : ""), locked: !!x.lock || bdLocked(x.id),
        parent: f ? f.id : "" }); }
    for (const s of BD.b.strings) { const a = bdItem(s.a), b = bdItem(s.b); if (!a || !b) continue;
      out.push({ id: s.id, kind: "String", name: `${bdName(a)} to ${bdName(b)}`, where: s.label ? `labelled ${s.label}` : "", parent: a.id, sizable: false }); }
    return out;
  },
  summary() { const b = BD.b; if (!b) return ""; const fr = b.items.filter(x => x.t === "frame").length;
    return [onPlural(b.items.length - fr, "item"), onPlural(b.strings.length, "string"), fr ? onPlural(fr, "frame") : ""].filter(Boolean).join(", "); },
  sel: () => BD.sel.size === 1 ? [...BD.sel][0] : "",
  select(id) {
    BD.sel = new Set([id]); const x = bdItem(id), s = !x && BD.b.strings.find(y => y.id === id), t = x || (s && bdItem(s.a));
    // Brought into view when it is off the screen (the zoom stays).
    if (t) { const r = bdRect(t), c = $("#bdcan"), W = c.clientWidth / BD.V.z, H = c.clientHeight / BD.V.z;
      if (r[0] + r[2] < BD.V.x || r[0] > BD.V.x + W || r[1] + r[3] < BD.V.y || r[1] > BD.V.y + H) { BD.V.x = r[0] + r[2] / 2 - W / 2; BD.V.y = r[1] + r[3] / 2 - H / 2; } }
    bdDraw();
  },
  redraw: () => bdProps(),
  move(id, dx, dy) {
    const x = bdItem(id); if (!x) return "A string follows what it ties";
    if (x.lock || bdLocked(id)) return `${bdName(x)} is locked`;
    const before = bdSnap(), k = 10, ids = [x, ...(x.t === "frame" ? bdContents(x) : [])].filter(y => y === x || !y.lock);
    for (const y of ids) { if (y.pts) y.pts = y.pts.map(p => [p[0] + dx * k, p[1] + dy * k]); else { y.x += dx * k; y.y += dy * k; } }
    bdCommit(before); return `Moved ${onDir(dx, dy)}${ids.length > 1 ? ` with ${onPlural(ids.length - 1, "item")} inside` : ""}, ${bdWhere(x)}`;
  },
  size(id, n) {
    const x = bdItem(id); if (!x) return ""; const before = bdSnap(), k = Math.abs(n) > 1 ? (n > 0 ? 1.5 : 1 / 1.5) : (n > 0 ? 1.1 : 1 / 1.1);
    if (x.pts) { const r = bdRect(x), cx = r[0] + r[2] / 2, cy = r[1] + r[3] / 2; x.pts = x.pts.map(p => [cx + (p[0] - cx) * k, cy + (p[1] - cy) * k]); }
    else { x.w = Math.max(20, x.w * k); x.h = Math.max(20, x.h * k); }
    BD.wrap.clear(); bdCommit(before); return `${n > 0 ? "Bigger" : "Smaller"}, ${bdWhere(x)}`;
  },
  order(id, how) {
    const i = BD.b.items.findIndex(x => x.id === id); if (i < 0) return "Strings are drawn over the items they tie";
    const before = bdSnap(); BD.b.items = onReorder(BD.b.items, i, how); bdCommit(before);
    const j = BD.b.items.findIndex(x => x.id === id); return `${{ up: "Forward", down: "Back", front: "To the front", back: "To the back" }[how]}: ${j + 1} of ${BD.b.items.length} in drawing order`;
  },
  lock(id, on) { const x = bdItem(id); if (!x) return ""; const before = bdSnap(); if (on) x.lock = true; else delete x.lock; bdCommit(before); return `${bdName(x)} ${on ? "locked" : "unlocked"}`; },
  remove(id) {
    const x = bdItem(id), s = !x && BD.b.strings.find(y => y.id === id);
    if (x && x.t === "subject") return "The subject stays on its board";
    if (x && (x.lock || bdLocked(id))) return `${bdName(x)} is locked`;
    const before = bdSnap();
    if (x) { BD.b.items = BD.b.items.filter(y => y !== x); BD.b.strings = BD.b.strings.filter(t => t.a !== id && t.b !== id); }
    else if (s) BD.b.strings = BD.b.strings.filter(t => t !== s); else return "";
    BD.sel.clear(); bdCommit(before); return `Deleted ${x ? bdName(x) : "the string"}. Undo brings it back.`;
  },
  connect(a, b) {
    const A = bdItem(a), B = bdItem(b); if (!A || !B) return "Strings tie two items";
    if (A.t === "frame" || B.t === "frame") return "A frame cannot be tied";
    if (BD.b.strings.some(s => (s.a === a && s.b === b) || (s.a === b && s.b === a))) return "Those two are tied already";
    const before = bdSnap(); BD.b.strings.push({ id: bdId("s"), a, b, color: "#C0392B", style: "yarn", label: "" }); bdCommit(before);
    return `Tied ${bdName(A)} to ${bdName(B)}`;
  },
  fields(id) {
    const x = bdItem(id), s = !x && BD.b.strings.find(y => y.id === id);
    if (s) return [{ k: "style", label: "Style", type: "select", v: s.style, options: [["yarn", "Yarn"], ["line", "Straight"], ["dash", "Dashed"]] }];
    if (!x) return [];
    const others = BD.b.items.filter(y => y !== x && y.t !== "frame").slice(0, 300);
    const tie = x.t !== "frame" && others.length ? [{ k: "tie", label: "Tie to", type: "select", v: "", options: [["", "Pick an item…"], ...others.map(y => [y.id, `${bdName(y)} (${bdKind(y)})`])] }] : [];
    if (x.pts) return tie;
    return [{ k: "x", label: "Left", v: Math.round(x.x) }, { k: "y", label: "Top", v: Math.round(x.y) }, { k: "w", label: "Width", v: Math.round(x.w), min: 20 }, { k: "h", label: "Height", v: Math.round(x.h), min: 20 }, ...tie];
  },
  set(id, k, v) {
    const x = bdItem(id), s = !x && BD.b.strings.find(y => y.id === id);
    if (s && k === "style") { const before = bdSnap(); s.style = v; bdCommit(before); return `String ${v === "line" ? "straight" : v === "dash" ? "dashed" : "yarn"}`; }
    if (!x) return "";
    if (k === "tie") return v ? BD_NAV.connect(id, v) : "";
    if (v == null) return "A number is needed";
    if ((x.lock || bdLocked(id))) return `${bdName(x)} is locked`;
    if ((k === "w" || k === "h") && v < 20) return "20 at least";
    const before = bdSnap();
    if (x.t === "frame" && (k === "x" || k === "y")) { const d = v - x[k]; for (const y of bdContents(x)) if (!y.lock) { if (y.pts) y.pts = y.pts.map(p => k === "x" ? [p[0] + d, p[1]] : [p[0], p[1] + d]); else y[k] += d; } }
    x[k] = v; BD.wrap.clear(); bdCommit(before); return `${bdName(x)} ${bdWhere(x)}`;
  },
  describe() { return bdDescribe(); },
};
function bdNav() { const h = $("#bdnav"); if (h && $("#bdwrap").classList.contains("navon") && BD.b) onPanel(h, "board", BD_NAV); }
function bdNavOn(on) {
  const w = $("#bdwrap"); w.classList.toggle("navon", on); const b = $("#bdnavbtn"); if (b) b.setAttribute("aria-pressed", on ? "true" : "false");
  if (on) { bdNav(); const f = $("#bdnav .onli[tabindex='0']"); if (f) f.focus(); } setTimeout(bdResize, 0);
}
// The board in words: what it holds, each frame and what lies in it, in reading order, then every string.
function bdDescribe() {
  const b = BD.b; if (!b || !b.items.length) return "<p>The board is empty.</p>";
  const xs = BD_NAV.list(), byParent = new Map(); xs.forEach(x => { const k = x.parent || ""; if (!byParent.has(k)) byParent.set(k, []); byParent.get(k).push(x); });
  const line = x => { const it = bdItem(x.id) || {}; const bits = [x.kind, it.source || it.sub || "", it.published ? tstamp(it.published) : "", x.locked ? "locked" : "", onProv(it.prov)].filter(Boolean);
    return `<li><b>${esc(x.name)}</b>${bits.length ? ": " + esc(bits.join("; ")) : ""}${x.kind === "Frame" ? `<ul>${(byParent.get(x.id) || []).filter(y => y.kind !== "String").map(line).join("")}</ul>` : ""}</li>`; };
  const ties = b.strings.map(s => { const A = bdItem(s.a), B = bdItem(s.b); return A && B ? `<li>${esc(bdName(A))} tied to ${esc(bdName(B))}${s.label ? `, labelled ${esc(s.label)}` : ""}</li>` : ""; }).join("");
  return `<p>${esc(BD_NAV.summary())}.</p><ol>${(byParent.get("") || []).filter(x => x.kind !== "String").map(line).join("")}</ol>${ties ? `<h5>Tied together</h5><ul>${ties}</ul>` : ""}`;
}
// In a session: who joined or left, and what someone else changed, said aloud (once a poll, never for your own changes).
function bdLiveSay(r, had, was) {
  const now = new Map((r.people || []).map(p => [p.id, p.name])), say = [];
  if (BD.live && BD.live.saidPeople) { for (const [id, n] of now) if (!was.has(id)) say.push(`${n} joined`); for (const [id, n] of was) if (!now.has(id)) say.push(`${n} left`); }
  if (BD.live) BD.live.saidPeople = true;
  const by = new Map();
  for (const op of r.ops || []) { const who = now.get(op.by) || was.get(op.by) || "Someone", c = by.get(who) || { add: 0, del: 0, chg: 0, str: 0 };
    for (const [id, x] of Object.entries((op.patch && op.patch.i) || {})) { if (x === null) c.del++; else if (had.has(id)) c.chg++; else c.add++; }
    c.str += Object.keys((op.patch && op.patch.s) || {}).length; by.set(who, c); }
  for (const [who, c] of by) { const parts = [c.add ? `added ${onPlural(c.add, "item")}` : "", c.chg ? `changed ${onPlural(c.chg, "item")}` : "", c.del ? `removed ${onPlural(c.del, "item")}` : "", c.str ? `changed ${onPlural(c.str, "string")}` : ""].filter(Boolean);
    if (parts.length) say.push(`${who} ${parts.join(", ")}`); }
  if (say.length) onSay(say.join(". "));
}
function bdNudge(dx, dy) {
  const before = bdSnap(), moved = new Set();
  for (const id of BD.sel) { const x = bdItem(id); if (!x || x.lock || bdLocked(id)) continue; moved.add(x); if (x.t === "frame") bdContents(x).forEach(y => { if (!y.lock) moved.add(y); }); }
  if (!moved.size) { onSay("Nothing selected can move (locked, or a string)"); return; }
  for (const y of moved) { if (y.pts) y.pts = y.pts.map(p => [p[0] + dx * 10, p[1] + dy * 10]); else { y.x += dx * 10; y.y += dy * 10; } }
  bdCommit(before); const one = moved.size === 1 && [...moved][0]; onSay(one ? `Moved ${onDir(dx, dy)}, ${bdWhere(one)}` : `Moved ${onPlural(moved.size, "item")} ${onDir(dx, dy)}`);
}
