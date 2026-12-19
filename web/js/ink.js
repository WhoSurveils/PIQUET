// Pen, highlighter and eraser, shared by editorial pages, graphics and the spread writer's drawing pad. A stroke's
// points are whole numbers from 0 to 1000 across and down what it is drawn on; its width is in pixels on a page and
// in the graphic's own units on a graphic. Editorial pages draw inside their frame (briefs.py EDIT_JS), the same way.
const INK_NS = "http://www.w3.org/2000/svg";
const INK_COLS = [["#17202C", "Black"], ["#C8323A", "Red"], ["#1D5FA8", "Blue"], ["#2E7D32", "Green"], ["#F2D21B", "Yellow"], ["#E07A1F", "Orange"], ["#7A4FB0", "Purple"], ["#FFFFFF", "White"]];
const INK_SIZES = { pen: [2, 4, 8], hl: [12, 20, 32] };
const INK_TOOLS = [["pen", "Pen", "M4 20l4-1 11-11-3-3L5 16zM14 6l3 3"], ["hl", "Highlighter", "M5 20h7M8 16l-3 3M7 12l5 5 8-8-5-5z"], ["erase", "Eraser", "M9 20h11M5 15l8-8 6 6-6 6H9z"]];
const INK = (() => { try { const o = JSON.parse(localStorage.getItem("piquet.ink") || "{}"); return { c: { pen: "#C8323A", hl: "#F2D21B", ...(o.c || {}) }, n: [0, 1, 2].includes(o.n) ? o.n : 1 }; } catch (_) { return { c: { pen: "#C8323A", hl: "#F2D21B" }, n: 1 }; } })();
const inkIsTool = t => t === "pen" || t === "hl" || t === "erase";
const inkStyle = t => ({ c: INK.c[t] || "#C8323A", w: (INK_SIZES[t] || INK_SIZES.pen)[INK.n], hl: t === "hl" });
const inkIco = d => `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="${d}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
function inkD(pts) { let o = `M${pts[0][0]} ${pts[0][1]}`; if (pts.length === 1) o += `L${pts[0][0]} ${pts[0][1]}`; for (let i = 1; i < pts.length && o.length < 7900; i++) o += `L${pts[i][0]} ${pts[i][1]}`; return o; }
function inkAttrs(p, s) {
  p.setAttribute("d", s.d); p.setAttribute("fill", "none"); p.setAttribute("stroke", s.c); p.setAttribute("stroke-width", s.w);
  p.setAttribute("stroke-linecap", s.hl ? "butt" : "round"); p.setAttribute("stroke-linejoin", "round"); if (s.hl) p.setAttribute("stroke-opacity", ".4");
  p.setAttribute("vector-effect", "non-scaling-stroke"); return p;
}
// Whether a press at q (0-1000 units) touches a stroke, on a box sx by sy pixels to a unit.
function inkHits(s, q, sx, sy) {
  const n = (s.d.match(/\d+/g) || []).map(Number), r2 = Math.pow(8 + s.w / 2, 2), px = q[0] * sx, py = q[1] * sy;
  for (let j = 0; j + 1 < n.length; j += 2) {
    const ax = n[j] * sx, ay = n[j + 1] * sy, bx = (n[j + 2] ?? n[j]) * sx, by = (n[j + 3] ?? n[j + 1]) * sy, dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy;
    const t = l ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l)) : 0, x = ax + t * dx - px, y = ay + t * dy - py;
    if (x * x + y * y < r2) return true;
  }
  return false;
}
// The bar: which of the three is in hand, its colour and its size, and Done back to the pointer. pick(tool) is
// called with the tool now in hand, or "" for Done.
function inkBar(el, tool, pick) {
  const cur = (on, cls = "") => `${on || cls ? ` class="${[cls, on ? "cur" : ""].filter(Boolean).join(" ")}"` : ""} aria-pressed="${!!on}"`;
  el.innerHTML = `<div class="inkbar" role="toolbar" aria-label="Draw"><div class="seg">${INK_TOOLS.map(([k, l, d]) => `<button type="button" data-inkt="${k}"${cur(tool === k)}>${inkIco(d)}<span>${l}</span></button>`).join("")}</div>`
    + (tool === "erase" ? "" : `<div class="inkcols" role="group" aria-label="Colour">${INK_COLS.map(([c, l]) => `<button type="button" data-inkc="${c}"${cur(INK.c[tool] === c, "inksw")} style="--c:${c}" title="${l}" aria-label="${l}"></button>`).join("")}</div>`
      + `<div class="seg inksz" role="group" aria-label="Size">${["Fine", "Medium", "Bold"].map((l, i) => `<button type="button" data-inkn="${i}"${cur(INK.n === i)} title="${l}" aria-label="${l}"><i style="--w:${[3, 6, 10][i]}px"></i></button>`).join("")}</div>`)
    + `<button type="button" class="small" data-inkdone>Done</button></div>`;
  el.onclick = e => {
    const b = e.target.closest("button"); if (!b) return; const D = b.dataset;
    if (D.inkt) return pick(D.inkt);
    if (D.inkc) INK.c[tool] = D.inkc; else if (D.inkn) INK.n = +D.inkn; else if (D.inkdone != null) return pick("");
    try { localStorage.setItem("piquet.ink", JSON.stringify(INK)); } catch (_) { }
    pick(tool);
  };
}
// Strokes drawn straight onto an element. o.tool() names what is in hand ("" for none), o.box() the element the
// strokes are measured against, o.list() the strokes there now, o.add(stroke) and o.drop(indexes) keep a change, and
// o.paths(), when the strokes are drawn by someone else, the drawn paths in the same order, hidden as they are erased.
// Without o.paths the strokes are drawn here, and redraw() draws them again.
function inkCapture(el, o) {
  let k = null;
  const live = () => {
    let s = el.querySelector(":scope > svg.inklive");
    if (!s) { s = document.createElementNS(INK_NS, "svg"); s.setAttribute("class", "inklive"); s.setAttribute("viewBox", "0 0 1000 1000"); s.setAttribute("preserveAspectRatio", "none"); s.setAttribute("aria-hidden", "true"); el.appendChild(s); }
    const b = o.box().getBoundingClientRect(), e = el.getBoundingClientRect();
    Object.assign(s.style, { left: b.left - e.left + el.scrollLeft + "px", top: b.top - e.top + el.scrollTop + "px", width: b.width + "px", height: b.height + "px" });
    return s;
  };
  const xy = v => { const r = o.box().getBoundingClientRect(), cl = q => Math.round(Math.max(0, Math.min(1, q)) * 1000); return [cl((v.clientX - r.left) / r.width), cl((v.clientY - r.top) / r.height)]; };
  const erase = q => {
    const r = o.box().getBoundingClientRect(), P = o.paths ? o.paths() : Array.from(live().children);
    o.list().forEach((s, i) => { if (!k.gone.includes(i) && inkHits(s, q, r.width / 1000, r.height / 1000)) { k.gone.push(i); if (P[i]) P[i].style.display = "none"; } });
  };
  const redraw = () => { if (o.paths) return; const s = live(); s.innerHTML = ""; o.list().forEach(x => s.appendChild(inkAttrs(document.createElementNS(INK_NS, "path"), x))); };
  el.addEventListener("pointerdown", v => {
    const t = o.tool(); if (!inkIsTool(t) || k || !o.box() || (v.pointerType === "mouse" && v.button !== 0)) return;
    v.preventDefault(); v.stopPropagation(); try { el.setPointerCapture(v.pointerId); } catch (_) { }
    k = { t, id: v.pointerId, pts: [xy(v)], gone: [] };
    if (t === "erase") { erase(k.pts[0]); return; }
    k.st = inkStyle(t); k.el = inkAttrs(document.createElementNS(INK_NS, "path"), { ...k.st, d: inkD(k.pts) }); live().appendChild(k.el);
  }, true);
  el.addEventListener("pointermove", v => {
    if (!k || v.pointerId !== k.id) return; v.stopPropagation(); const q = xy(v), L = k.pts[k.pts.length - 1];
    if (k.t === "erase") { const n = Math.max(1, Math.ceil((Math.abs(q[0] - L[0]) + Math.abs(q[1] - L[1])) / 6)); for (let j = 1; j <= n; j++) erase([L[0] + (q[0] - L[0]) * j / n, L[1] + (q[1] - L[1]) * j / n]); k.pts.push(q); return; }
    if (Math.abs(q[0] - L[0]) + Math.abs(q[1] - L[1]) < 3) return; k.pts.push(q); k.el.setAttribute("d", inkD(k.pts));
  }, true);
  const up = v => {
    if (!k || v.pointerId !== k.id) return; v.stopPropagation(); const z = k; k = null;
    if (z.t === "erase") { if (z.gone.length) o.drop(z.gone); redraw(); return; }
    o.add({ d: inkD(z.pts), ...z.st }); redraw();
  };
  el.addEventListener("pointerup", up, true); el.addEventListener("pointercancel", up, true);
  return { redraw };
}
