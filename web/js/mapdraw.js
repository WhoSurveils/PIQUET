/* ================= Maps: drawing tools =================
   On a cropped map: Select (tap an item to edit it, drag to move it, drag its points to reshape it), Pen (freehand),
   Line (tap point by point, each leg's and the total distance), Area (shaded, with its size), Circle (a centre and a
   radius, typed or dragged), Marker (checkpoint, camp, food cache, water, viewpoint and more, a numbered pin, or any NATO
   symbol), Text and Picture. Each item has a name, a note, a colour and a layer; the legend is made from them; undo and
   redo. Everything is drawn inside the map itself (MapLibre layers), so a print or a picture of it carries it all.
   A route's elevation profile comes from OpenTopoData after its estimate and is kept with the route. */
const MD = { tool: "select", sel: null, undo: [], redo: [], draft: null, icon: "checkpoint", color: "#D0312D", drag: null, bound: null,
  mil: { type: "inf", ech: "-", hq: false, actor: "U" }, flagc: "", flags: new Map() };
const MD_COLORS = ["#D0312D", "#E67E22", "#E2B007", "#1E8449", "#2E86C1", "#7D3C98", "#17202C", "#FFFFFF"];
const MD_TOOLS = [["select", "Select"], ["pen", "Pen"], ["line", "Line"], ["arrow", "Arrow"], ["area", "Area"], ["rect", "Rectangle"], ["circle", "Circle"], ["nogo", "No-go zone"], ["front", "Front line"], ["satpatch", "Satellite patch"],
  ["marker", "Marker"], ["sym", "Symbol"], ["flag", "Flag"], ["text", "Text"], ["pic", "Picture"], ["erase", "Eraser"]];
// Military symbols (MIL-STD-2525C): what it is (battle dimension and function), its echelon and whether it is a
// headquarters; the side comes from the force picked (an actor on this map, or Neutral or Unknown).
const MD_SYMS = [["inf", "Infantry", "G", "UCI---"], ["mech", "Mechanized infantry", "G", "UCIZ--"], ["armor", "Armor", "G", "UCA---"], ["recon", "Reconnaissance", "G", "UCR---"],
  ["arty", "Artillery", "G", "UCF---"], ["rocket", "Rocket artillery", "G", "UCFR--"], ["mortar", "Mortar", "G", "UCFM--"], ["ad", "Air defense", "G", "UCD---"], ["eng", "Engineer", "G", "UCE---"],
  ["avn", "Aviation", "G", "UCV---"], ["sof", "Special forces", "G", "UCFS--"], ["mp", "Military police", "G", "UULM--"], ["signal", "Signal", "G", "UUS---"], ["cbrn", "CBRN", "G", "UUA---"],
  ["med", "Medical", "G", "USM---"], ["supply", "Supply", "G", "USS---"], ["maint", "Maintenance", "G", "USX---"], ["transport", "Transportation", "G", "UST---"], ["unit", "Unit (any)", "G", "U-----"],
  ["tank", "Tank", "G", "EVAT--"], ["apc", "Armored personnel carrier", "G", "EVAA--"], ["truck", "Truck", "G", "EVUS--"], ["install", "Installation", "G", "I-----"],
  ["fw", "Fixed-wing aircraft", "A", "MF----"], ["heli", "Helicopter", "A", "MH----"], ["uav", "Drone (UAV)", "A", "MFQ---"],
  ["ship", "Warship", "S", "CL----"], ["boat", "Small boat", "S", "CLM---"], ["sub", "Submarine", "U", "S-----"]];
const MD_ECH = [["-", "None"], ["A", "Team or crew"], ["B", "Squad"], ["C", "Section"], ["D", "Platoon"], ["E", "Company"], ["F", "Battalion"], ["G", "Regiment"], ["H", "Brigade"], ["I", "Division"], ["J", "Corps"], ["K", "Army"]];
const MD_AFF = { F: "Friendly", H: "Hostile", N: "Neutral", U: "Unknown" };
const MD_AFFCOL = { F: "#2E6FD8", H: "#D0312D", N: "#1E8449", U: "#C9A400" };
const mdActors = () => (MS.m && MS.m.actors) || [];
// The side of a force: an actor's, or N or U for those picked directly.
const mdAffOf = a => /^[FHNU]$/.test(a) ? a : ((mdActors().find(x => x.id === a) || {}).aff || "U");
const mdForceName = a => /^[FHNU]$/.test(a) ? MD_AFF[a] : ((mdActors().find(x => x.id === a) || {}).name || "Unknown");
function mdSidc(m) {
  // A symbol built in the Symbols & Icons panel: its own dimension and function code.
  if (m.fn) { const u = m.dim === "G" && /^U/.test(m.fn); return ("S" + mdAffOf(m.actor) + m.dim + "P" + m.fn.padEnd(6, "-") + (u && m.hq ? "A" : "-") + (u ? (m.ech || "-") : "-") + "---").slice(0, 15); }
  const S = MD_SYMS.find(x => x[0] === m.type) || MD_SYMS[0], g = S[2] === "G" && S[3][0] !== "E" && S[3][0] !== "I";
  return ("S" + mdAffOf(m.actor) + S[2] + "P" + S[3] + (g && m.hq ? "A" : "-") + (g ? (m.ech || "-") : "-") + "---").slice(0, 15); }
// A country's flag, read once from Piquet's own flags and kept drawn for the map (a white edge so it reads on any base).
function mdFlagCanvas(country) {
  const cc = FLAGS[country]; if (!cc) return Promise.resolve(null);
  if (MD.flags.has(cc)) return MD.flags.get(cc);
  const p = new Promise(ok => { const img = new Image(); img.onload = () => { const c = document.createElement("canvas"); c.width = 72; c.height = 52; const g = c.getContext("2d");
      g.fillStyle = "#fff"; g.fillRect(0, 0, 72, 52); g.drawImage(img, 4, 4, 64, 44); g.strokeStyle = "#17202C"; g.lineWidth = 2; g.strokeRect(1, 1, 70, 50); MD.flags.set(cc, Promise.resolve(c)); ok(c); };
    img.onerror = () => ok(null); img.src = `/flags/${cc}.svg`; });
  MD.flags.set(cc, p); return p;
}

// Marker icons: a white glyph (an SVG path on a 24 by 24 grid) in a round badge of the item's colour.
const MD_ICONS = {
  checkpoint: ["Checkpoint", "M7 3v18M7 4h10l-3 4 3 4H7"], camp: ["Camp", "M12 5 4 19h16zM12 5v14M9.5 19 12 14l2.5 5"],
  food: ["Food cache", "M7 3v18M5 3v5a2 2 0 0 0 4 0V3M16 21V3c-2 1.5-3 4-3 7h3"], water: ["Water", "M12 3C8 9 6 12 6 15a6 6 0 0 0 12 0c0-3-2-6-6-12z"],
  view: ["Viewpoint", "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"], shelter: ["Shelter", "M3 12 12 4l9 8M6 10v10h12V10"],
  rally: ["Rally point", "M12 3l2.6 5.6 6.2.7-4.6 4.2 1.3 6.1L12 16.5l-5.5 3.1 1.3-6.1-4.6-4.2 6.2-.7z"], hazard: ["Hazard", "M12 3 2 21h20zM12 10v5M12 17.5v.5"],
  medical: ["Medical", "M10 4h4v6h6v4h-6v6h-4v-6H4v-4h6z"], vehicle: ["Vehicle", "M4 16h16M5.5 16 7 10h10l1.5 6M7.5 19.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM16.5 19.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z"],
  home: ["Home", "M4 11 12 4l8 7v9h-5v-6H9v6H4z"], start: ["Start", "M8 5v14l11-7z"], finish: ["Finish", "M6 3v18M6 4h12v8H6zM6 8h12M10 4v8M14 4v8"],
  roadclosed: ["Road closed", "M5 5h14v14H5zM5 5l14 14"], accident: ["Accident", "M4 15l3-6h6l2 6M4 15h12M7 18a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM14 18a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM17 4l1 3 3 1-3 1-1 3-1-3-3-1 3-1z"],
  bridgeout: ["Bridge collapsed", "M3 10h7l1.5 4M13 14l1.5-4H21M5 10v8M19 10v8M3 20l3-2M21 20l-3-2"], roadblock: ["Roadblock", "M3 9h18v5H3zM6 9l-2 5M11 9l-2 5M16 9l-2 5M21 9l-2 5M6 14v5M18 14v5"],
  flood: ["Flooding", "M3 15c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 19c2-2 4-2 6 0s4 2 6 0 4-2 6 0M12 3c-2 3-3 5-3 6a3 3 0 0 0 6 0c0-1-1-3-3-6z"],
  fire: ["Fire", "M12 3c1 3 5 5 5 10a5 5 0 0 1-10 0c0-3 2-4 2-6 1 1 2 2 2 3 0-3 0-5 1-7z"], detour: ["Detour", "M5 20V9h10M12 5l4 4-4 4"],
  works: ["Road works", "M4 20h16M7 20l5-14 5 14M9 14h6"], powerdown: ["Power line down", "M13 3 7 13h5l-1 8 6-10h-5z"], tree: ["Tree down", "M3 18l14-8M14 6a3 3 0 1 1 4 5M5 21h14"],
  helipad: ["Landing zone", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 7v10M16 7v10M8 12h8"], ammo: ["Supply point", "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"],
  obs: ["Observation post", "M12 4 21 20H3zM12 11a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"], mine: ["Mines", "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"],
  pin: ["Numbered pin", ""],
};
const mdItems = () => (MS.m && MS.m.items) || [];
// What a page shows: its book's own marks (read-only, their ids marked "p-") under its own.
const mdAll = () => [...(MS.inherit || []).map(x => ({ ...x, id: "p-" + x.id, inh: 1 })), ...mdItems()];
const mdId = () => "i" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const mdGet = id => mdItems().find(x => x.id === id);
const mdUnits = () => (MS.m && MS.m.units === "mi") ? "mi" : "km";

// ---- distances and areas on the earth
const MD_R = 6371.0088;
function mdKm(a, b) { const r = Math.PI / 180, dl = (b[1] - a[1]) * r, dn = (b[0] - a[0]) * r;
  return 2 * MD_R * Math.asin(Math.sqrt(Math.sin(dl / 2) ** 2 + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin(dn / 2) ** 2)); }
const mdLen = c => c.reduce((s, p, i) => i ? s + mdKm(c[i - 1], p) : 0, 0);
function mdAreaKm2(ring) { const r = Math.PI / 180; let s = 0;
  for (let i = 0; i < ring.length; i++) { const a = ring[i], b = ring[(i + 1) % ring.length]; s += (b[0] - a[0]) * r * (2 + Math.sin(a[1] * r) + Math.sin(b[1] * r)); }
  return Math.abs(s * MD_R * MD_R / 2); }
function mdDist(km) { if (mdUnits() === "mi") { const mi = km / 1.609344; return mi < .1 ? `${Math.round(mi * 5280).toLocaleString()} ft` : `${mi < 10 ? mi.toFixed(2) : mi.toFixed(1)} mi`; }
  return km < 1 ? `${Math.round(km * 1000).toLocaleString()} m` : `${km < 10 ? km.toFixed(2) : km.toFixed(1)} km`; }
function mdArea(km2) { if (mdUnits() === "mi") { const sq = km2 / 2.589988; return sq < .1 ? `${(km2 * 247.105).toFixed(1)} acres` : `${sq.toFixed(2)} sq mi`; }
  return km2 < 1 ? `${(km2 * 100).toFixed(1)} ha` : `${km2.toFixed(2)} km²`; }
// A circle of radius km about [lon, lat], as a ring.
function mdRing(c, km) { const r = Math.PI / 180, d = km / MD_R, p1 = c[1] * r, l1 = c[0] * r, out = [];
  for (let i = 0; i <= 72; i++) { const t = i / 72 * 2 * Math.PI, p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(t));
    out.push([(l1 + Math.atan2(Math.sin(t) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2))) / r, p2 / r]); }
  return out; }

// ---- icons, made the moment the map asks for one (synchronously, so it shows at once)
function mdIconImage(id) {
  const c = document.createElement("canvas"), px = 64; c.width = c.height = px; const g = c.getContext("2d");
  if (id.startsWith("mds-") || id.startsWith("mds|")) {
    const [code, desig, higher] = id.startsWith("mds-") ? [id.slice(4), "", ""] : id.slice(4).split("|"); if (!(window.ms && window.ms.Symbol)) return null;
    const s = new window.ms.Symbol(code, { size: 34, outlineWidth: 3, outlineColor: "#fff", uniqueDesignation: desig || "", higherFormation: higher || "", infoOutlineWidth: 3, infoOutlineColor: "#fff" }).asCanvas(2); return { img: mdData(s), ratio: 2 };
  }
  if (id.startsWith("mdv|")) { const c0 = MD.svgDrawn && MD.svgDrawn.get(id.slice(4)); return c0 ? { img: mdData(c0), ratio: 2 } : null; }
  if (id.startsWith("mdf|")) { const c0 = MD.flagsDrawn && MD.flagsDrawn.get(id.slice(4)); return c0 ? { img: mdData(c0), ratio: 2 } : null; }
  if (id.startsWith("mdbox|")) {
    // A text box's ground: its fill and, if asked, a border, stretched to the words.
    const [, fill, bd] = id.split("|"), t = document.createElement("canvas"); t.width = t.height = 24; const h = t.getContext("2d");
    if (fill !== "none") { h.fillStyle = fill; h.fillRect(0, 0, 24, 24); }
    if (bd) { h.strokeStyle = bd; h.lineWidth = 2; h.strokeRect(1, 1, 22, 22); }
    return { img: h.getImageData(0, 0, 24, 24), ratio: 1, opts: { stretchX: [[4, 20]], stretchY: [[4, 20]], content: [4, 4, 20, 20] } };
  }
  if (id === "md-hatch") {
    // No-go zones: slanted red lines, repeated.
    const t = document.createElement("canvas"); t.width = t.height = 24; const h = t.getContext("2d"); h.strokeStyle = "#C0161F"; h.lineWidth = 2.6;
    for (const o of [-24, 0, 24]) { h.beginPath(); h.moveTo(o, 24); h.lineTo(o + 24, 0); h.stroke(); }
    return { img: h.getImageData(0, 0, 24, 24), ratio: 1 };
  }
  const [, icon, col, num] = id.split("|");
  g.beginPath(); g.arc(32, 32, 27, 0, Math.PI * 2); g.fillStyle = col; g.fill(); g.lineWidth = 4; g.strokeStyle = "#fff"; g.stroke();
  g.lineWidth = 1.5; g.strokeStyle = "rgba(0,0,0,.6)"; g.beginPath(); g.arc(32, 32, 30, 0, Math.PI * 2); g.stroke();
  const ink = /^#(fff|ffffff|e2b007)$/i.test(col) ? "#17202C" : "#fff";
  if (icon === "pin") { g.fillStyle = ink; g.font = `700 ${String(num || "").length > 2 ? 20 : 26}px system-ui, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(String(num || "1"), 32, 34); }
  else { g.save(); g.translate(14, 14); g.scale(1.5, 1.5); g.strokeStyle = ink; g.lineWidth = 2; g.lineJoin = g.lineCap = "round"; g.stroke(new Path2D((MD_ICONS[icon] || MD_ICONS.checkpoint)[1])); g.restore(); }
  return { img: g.getImageData(0, 0, px, px), ratio: 2 };
}
// An icon from the Symbols & Icons panel (the forces mark, Simple, Lucide, Tabler, My icons): its drawing or picture.
const mdArt = it => it.svg || (/^\/api\/icons\/file\?id=my[0-9a-f]{10}$/.test(it.src || "") ? it.src : "");
const mdArtKey = s => { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return (h >>> 0).toString(36) + s.length.toString(36); };
const mdIconId = it => mdArt(it) ? "mdv|" + mdArtKey(mdArt(it)) : it.flag ? "mdf|" + (FLAGS[it.flag] || "") : it.sym && window.ms ? `mds|${it.sym}|${(it.desig || "").replace(/\|/g, "/")}|${(it.higher || "").replace(/\|/g, "/")}` : `mdi|${it.icon || "checkpoint"}|${it.color || "#D0312D"}|${it.num || ""}`;
// The map takes pictures as image data, not as a canvas.
const mdData = c => c instanceof ImageData ? c : c.getContext("2d").getImageData(0, 0, c.width, c.height);
// Flags used on the map, drawn before the map asks for them (a flag is a picture read from Piquet, not drawn on the spot).
async function mdFlagsReady(ml) {
  MD.flagsDrawn = MD.flagsDrawn || new Map();
  const want = [...new Set(mdAll().filter(x => x.flag).map(x => x.flag))];
  await Promise.all(want.map(async f => { const c = await mdFlagCanvas(f), cc = FLAGS[f]; if (c && cc) { MD.flagsDrawn.set(cc, c); const id = "mdf|" + cc; if (ml && !ml.hasImage(id)) ml.addImage(id, mdData(c), { pixelRatio: 2 }); } }));
}
// Icons drawn as pictures before the map asks for them: an SVG as an image (its flags read in first, since a drawing
// shown as a picture loads nothing of its own), a picture as it is; 64 px on the longer side.
async function mdSvgReady(ml) {
  MD.svgDrawn = MD.svgDrawn || new Map();
  const want = [...new Set(mdAll().map(mdArt).filter(s => s && !MD.svgDrawn.has(mdArtKey(s))))];
  await Promise.all(want.map(async s => {
    let src = s;
    if (s.startsWith("<")) { let svg = s; for (const cc of new Set([...s.matchAll(/href="\/flags\/([a-z]{2})\.svg"/g)].map(m => m[1]))) {
        try { const t = await (await fetch(`/flags/${cc}.svg`)).text(); svg = svg.split(`/flags/${cc}.svg`).join("data:image/svg+xml;base64," + btoa(unescape(encodeURIComponent(t)))); } catch (_) {} }
      src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg.includes("xmlns=") ? svg : svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"')); }
    const img = await new Promise(ok => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; }); if (!img) return;
    const k = 64 / Math.max(img.naturalWidth || 64, img.naturalHeight || 64), c = document.createElement("canvas"); c.width = c.height = 64;
    const w = (img.naturalWidth || 64) * k, h = (img.naturalHeight || 64) * k; c.getContext("2d").drawImage(img, (64 - w) / 2, (64 - h) / 2, w, h);
    MD.svgDrawn.set(mdArtKey(s), c); const id = "mdv|" + mdArtKey(s); if (ml && !ml.hasImage(id)) ml.addImage(id, mdData(c), { pixelRatio: 2 }); }));
}
// An arrowhead at a line's end, a fifth of its last leg long (at most a tenth of the whole line), on the ground.
function mdHead(c, wide) {
  const n = c.length; if (n < 2) return null; const a = c[n - 2], b = c[n - 1], k = Math.cos(b[1] * Math.PI / 180);
  const dx = (b[0] - a[0]) * k, dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1e-9, tot = c.reduce((s, p, i) => i ? s + Math.hypot((p[0] - c[i - 1][0]) * k, p[1] - c[i - 1][1]) : 0, 0);
  const len = Math.min(L * .6, Math.max(tot * .06, L * .2), tot * .12), wd = len * (wide ? .9 : .55), ux = dx / L, uy = dy / L;
  const base = [b[0] - ux * len / k, b[1] - uy * len], P = [-uy, ux];
  return [b, [base[0] + P[0] * wd / k, base[1] + P[1] * wd], [base[0] - P[0] * wd / k, base[1] - P[1] * wd], b];
}

// ---- the map's layers
function mdFeatures() {
  const F = [];
  // A book's index: each page's outline and its square's name.
  if (MS.book && MS.m && !MS.m.parent) for (const pg of MS.book.pages || []) { const [w, s, e, n] = pg.crop || [];
    if (w == null) continue; F.push({ type: "Feature", properties: { t: "bookframe", cell: pg.cell, id: "b-" + pg.id }, geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } }); }
  for (const it of mdAll()) {
    const P = { id: it.id, t: it.t, color: it.color || "#D0312D", name: it.name || "" };
    if (it.t === "line" && it.c.length > 1) F.push({ type: "Feature", properties: { ...P, w: it.w || 3, dash: it.dash ? 1 : 0, arrows: it.arrows ? 1 : 0 }, geometry: { type: "LineString", coordinates: it.c } });
    else if (it.t === "area" && it.c.length > 2) F.push({ type: "Feature", properties: P, geometry: { type: "Polygon", coordinates: [[...it.c, it.c[0]]] } });
    else if (it.t === "front" && it.c.length > 1) { const a = it.actor || "U";
      F.push({ type: "Feature", properties: { ...P, color: MD_AFFCOL[mdAffOf(a)], force: mdForceName(a), flip: it.flip ? 1 : 0 }, geometry: { type: "LineString", coordinates: it.c } }); }
    else if (it.t === "nogo" && it.c.length > 2) F.push({ type: "Feature", properties: { ...P, color: it.color || "#C0161F" }, geometry: { type: "Polygon", coordinates: [[...it.c, it.c[0]]] } });
    else if (it.t === "arrow" && it.c.length > 1) { const wide = it.style === "axis";
      F.push({ type: "Feature", properties: { ...P, w: wide ? 4 : (it.w || 3), dash: it.dash ? 1 : 0, arrows: 0, axis: wide ? 1 : 0 }, geometry: { type: "LineString", coordinates: it.c.slice(0, -1).concat([it.c[it.c.length - 1]]) } });
      const h = mdHead(it.c, wide); if (h) F.push({ type: "Feature", properties: { ...P, t: "head" }, geometry: { type: "Polygon", coordinates: [h] } }); }
    else if (it.t === "circle") F.push({ type: "Feature", properties: P, geometry: { type: "Polygon", coordinates: [mdRing(it.c, it.r || 1)] } });
    else if (it.t === "marker") F.push({ type: "Feature", properties: { ...P, icon: mdIconId(it) }, geometry: { type: "Point", coordinates: it.c } });
    else if (it.t === "text") F.push({ type: "Feature", properties: { ...P, text: it.text || "", size: it.size || 16, halo: it.halo === false || it.fill ? 0 : 1, bw: it.bw || 14,
      ...(it.fill || it.bd ? { box: `mdbox|${it.fill || "none"}|${it.bd ? it.color || "#17202C" : ""}` } : {}) }, geometry: { type: "Point", coordinates: it.c } });
  }
  return { type: "FeatureCollection", features: F };
}
function mdSelFeatures() {
  const it = MD.sel && mdGet(MD.sel), F = [], D = MD.draft;
  if (D && D.c.length) { F.push({ type: "Feature", properties: { k: "draft" }, geometry: { type: "LineString", coordinates: D.t === "area" && D.c.length > 2 ? [...D.c, D.hover || D.c[0], D.c[0]] : [...D.c, ...(D.hover ? [D.hover] : [])] } });
    D.c.forEach(p => F.push({ type: "Feature", properties: { k: "v" }, geometry: { type: "Point", coordinates: p } })); }
  if (!it) return { type: "FeatureCollection", features: F };
  const pt = (p, k, i) => F.push({ type: "Feature", properties: { k, i }, geometry: { type: "Point", coordinates: p } });
  if (["line", "area", "nogo", "arrow", "front"].includes(it.t)) { F.push({ type: "Feature", properties: { k: "edge" }, geometry: { type: "LineString", coordinates: it.t === "area" || it.t === "nogo" ? [...it.c, it.c[0]] : it.c } });
    if (!it.free) it.c.forEach((p, i) => pt(p, "h", i)); else { pt(it.c[0], "h", 0); pt(it.c[it.c.length - 1], "h", it.c.length - 1); } }
  else if (it.t === "circle") { F.push({ type: "Feature", properties: { k: "edge" }, geometry: { type: "LineString", coordinates: mdRing(it.c, it.r) } }); pt(it.c, "c", 0); pt(mdRing(it.c, it.r)[18], "r", 0); }
  else if (it.t === "pic" && it.sat) F.push({ type: "Feature", properties: { k: "edge" }, geometry: { type: "LineString", coordinates: [...(it.ring || it.c), (it.ring || it.c)[0]] } });
  else if (it.t === "pic") { F.push({ type: "Feature", properties: { k: "edge" }, geometry: { type: "LineString", coordinates: [...it.c, it.c[0]] } }); pt(it.c[2], "s", 2); }
  else pt(it.c, "ring", 0);
  return { type: "FeatureCollection", features: F };
}
// ml: the map to draw on; out: the print's map drawn off screen (no selection, no taps, no legend box: the print draws its own).
function mdRender(ml = MS.ml, out = false) {
  // The print's map is drawn on once it has loaded (the grid's new sources can make it say "not loaded" for a moment).
  if (!ml) return;
  // A source just added (the grid's) makes the map say "not loaded" for a moment: drawn as soon as it settles.
  if (!out && (!ml.isStyleLoaded || !ml.isStyleLoaded())) { if (!ml._mdWait) { ml._mdWait = true; ml.once("idle", () => { ml._mdWait = false; mdRender(ml); mdPanel(); }); } return; }
  if (!out && (!MD.bound || MD.bound !== ml)) mdBind(ml);
  const selData = out ? { type: "FeatureCollection", features: [] } : mdSelFeatures();
  const font = mzFont(ml);
  if (!ml.getSource("mditems")) {
    ml.addSource("mditems", { type: "geojson", data: mdFeatures() }); ml.addSource("mdsel", { type: "geojson", data: selData });
    ml.addLayer({ id: "md-fill", type: "fill", source: "mditems", filter: ["in", ["get", "t"], ["literal", ["area", "circle"]]], paint: { "fill-color": ["get", "color"], "fill-opacity": .22 } });
    ml.addLayer({ id: "md-edge", type: "line", source: "mditems", filter: ["in", ["get", "t"], ["literal", ["area", "circle"]]], paint: { "line-color": ["get", "color"], "line-width": 2.5 } });
    ml.addLayer({ id: "md-nogo", type: "fill", source: "mditems", filter: ["==", ["get", "t"], "nogo"], paint: { "fill-color": ["get", "color"], "fill-opacity": .16 } });
    ml.addLayer({ id: "md-nogo-hatch", type: "fill", source: "mditems", filter: ["==", ["get", "t"], "nogo"], paint: { "fill-pattern": "md-hatch" } });
    ml.addLayer({ id: "md-nogo-edge", type: "line", source: "mditems", filter: ["==", ["get", "t"], "nogo"], paint: { "line-color": ["get", "color"], "line-width": 3 } });
    ml.addLayer({ id: "md-axis", type: "line", source: "mditems", filter: ["all", ["==", ["get", "t"], "arrow"], ["==", ["get", "axis"], 1]], layout: { "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": 22, "line-opacity": .28 } });
    // A force's front line: a heavy line in its side's colour with triangles along the side it holds, and its name.
    ml.addLayer({ id: "md-front-case", type: "line", source: "mditems", filter: ["==", ["get", "t"], "front"], layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#fff", "line-width": 8 } });
    ml.addLayer({ id: "md-front", type: "line", source: "mditems", filter: ["==", ["get", "t"], "front"], layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": ["get", "color"], "line-width": 4.5 } });
    ml.addLayer({ id: "md-front-teeth", type: "symbol", source: "mditems", filter: ["==", ["get", "t"], "front"],
      layout: { "symbol-placement": "line", "symbol-spacing": 26, "text-field": "▲", "text-size": 13, "text-keep-upright": false, "text-allow-overlap": true, "text-rotate": ["case", ["==", ["get", "flip"], 1], 180, 0], "text-offset": ["case", ["==", ["get", "flip"], 1], ["literal", [0, .55]], ["literal", [0, -.55]]], ...(font ? { "text-font": font } : {}) },
      paint: { "text-color": ["get", "color"], "text-halo-color": "#fff", "text-halo-width": 1 } });
    ml.addLayer({ id: "md-front-lab", type: "symbol", source: "mditems", filter: ["==", ["get", "t"], "front"],
      layout: { "symbol-placement": "line", "symbol-spacing": 320, "text-field": ["get", "force"], "text-size": 13, "text-offset": ["case", ["==", ["get", "flip"], 1], ["literal", [0, -1.3]], ["literal", [0, 1.3]]], ...(font ? { "text-font": font } : {}) },
      paint: { "text-color": ["get", "color"], "text-halo-color": "#fff", "text-halo-width": 2.2 } });
    ml.addLayer({ id: "md-case", type: "line", source: "mditems", filter: ["in", ["get", "t"], ["literal", ["line", "arrow"]]], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#fff", "line-width": ["+", ["coalesce", ["get", "w"], 3], 3], "line-opacity": .85 } });
    ml.addLayer({ id: "md-line", type: "line", source: "mditems", filter: ["all", ["in", ["get", "t"], ["literal", ["line", "arrow"]]], ["==", ["coalesce", ["get", "dash"], 0], 0]], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": ["coalesce", ["get", "w"], 3] } });
    ml.addLayer({ id: "md-head", type: "fill", source: "mditems", filter: ["==", ["get", "t"], "head"], paint: { "fill-color": ["get", "color"], "fill-outline-color": "#fff" } });
    ml.addLayer({ id: "md-dash", type: "line", source: "mditems", filter: ["all", ["in", ["get", "t"], ["literal", ["line", "arrow"]]], ["==", ["coalesce", ["get", "dash"], 0], 1]], layout: { "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": ["coalesce", ["get", "w"], 3], "line-dasharray": [2, 1.5] } });
    ml.addLayer({ id: "md-arrow", type: "symbol", source: "mditems", filter: ["all", ["==", ["get", "t"], "line"], ["==", ["get", "arrows"], 1]],
      layout: { "symbol-placement": "line", "symbol-spacing": 90, "text-field": "▶", "text-size": 14, "text-keep-upright": false, "text-allow-overlap": true, ...(font ? { "text-font": font } : {}) },
      paint: { "text-color": ["get", "color"], "text-halo-color": "#fff", "text-halo-width": 1.5 } });
    ml.addLayer({ id: "md-mark", type: "symbol", source: "mditems", filter: ["==", ["get", "t"], "marker"], layout: { "icon-image": ["get", "icon"], "icon-allow-overlap": true, "text-field": ["get", "name"],
      "text-size": 12, "text-offset": [0, 1.5], "text-anchor": "top", "text-optional": true, ...(font ? { "text-font": font } : {}) }, paint: { "text-color": "#17202C", "text-halo-color": "#fff", "text-halo-width": 2 } });
    ml.addLayer({ id: "md-text", type: "symbol", source: "mditems", filter: ["==", ["get", "t"], "text"], layout: { "text-field": ["get", "text"], "text-size": ["coalesce", ["get", "size"], 16], "text-allow-overlap": true,
      "icon-image": ["case", ["has", "box"], ["get", "box"], ""], "icon-text-fit": "both", "icon-text-fit-padding": [5, 8, 5, 8], "icon-allow-overlap": true,
      "text-max-width": ["coalesce", ["get", "bw"], 14], ...(font ? { "text-font": font } : {}) }, paint: { "text-color": ["get", "color"], "text-halo-color": ["case", ["==", ["get", "color"], "#FFFFFF"], "#17202C", "#fff"], "text-halo-width": ["*", ["coalesce", ["get", "halo"], 1], 2.2] } });
    if (typeof msMarks === "function" && !out) setTimeout(() => msMarks(ml), 0);
    ml.addLayer({ id: "md-book", type: "line", source: "mditems", filter: ["==", ["get", "t"], "bookframe"], paint: { "line-color": "#17202C", "line-width": 2.5, "line-dasharray": [3, 2] } });
    ml.addLayer({ id: "md-book-lab", type: "symbol", source: "mditems", filter: ["==", ["get", "t"], "bookframe"], layout: { "text-field": ["get", "cell"], "text-size": 18, "text-allow-overlap": true, ...(font ? { "text-font": font } : {}) },
      paint: { "text-color": "#17202C", "text-halo-color": "#fff", "text-halo-width": 3 } });
    ml.addLayer({ id: "md-sel-edge", type: "line", source: "mdsel", filter: ["in", ["get", "k"], ["literal", ["edge", "draft"]]], paint: { "line-color": "#2F5BD3", "line-width": 2, "line-dasharray": [2, 1] } });
    ml.addLayer({ id: "md-sel-h", type: "circle", source: "mdsel", filter: ["in", ["get", "k"], ["literal", ["h", "c", "r", "s", "v"]]], paint: { "circle-radius": 6, "circle-color": "#fff", "circle-stroke-color": "#2F5BD3", "circle-stroke-width": 2.5 } });
    ml.addLayer({ id: "md-sel-ring", type: "circle", source: "mdsel", filter: ["==", ["get", "k"], "ring"], paint: { "circle-radius": 20, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#2F5BD3", "circle-stroke-width": 2.5 } });
  } else { ml.getSource("mditems").setData(mdFeatures()); ml.getSource("mdsel").setData(selData); }
  // Flags not drawn yet: drawn, then the map again.
  if (mdAll().some(x => mdArt(x) && !(MD.svgDrawn && MD.svgDrawn.has(mdArtKey(mdArt(x)))))) mdSvgReady(ml).then(() => { if (ml.getSource("mditems")) ml.getSource("mditems").setData(mdFeatures()); });
  if (mdAll().some(x => x.flag && !(MD.flagsDrawn && MD.flagsDrawn.get(FLAGS[x.flag])))) mdFlagsReady(ml).then(() => { if (ml.getSource("mditems")) ml.getSource("mditems").setData(mdFeatures()); });
  mdPics(ml); if (!out) mdLegend();
}
// Pictures: each an image laid on the map at its four corners, under the drawings.
function mdPics(ml) {
  const want = new Set();
  for (const it of mdItems().filter(x => x.t === "pic" && x.f)) {
    const sid = "mdpic-" + it.id; want.add(sid);
    const url = `/api/maps/pic?map=${encodeURIComponent(MS.m.id)}&f=${encodeURIComponent(it.f)}`;
    if (ml.getSource(sid)) { try { ml.getSource(sid).setCoordinates(it.c); } catch (_) {} }
    else { ml.addSource(sid, { type: "image", url, coordinates: it.c }); ml.addLayer({ id: sid, type: "raster", source: sid, paint: { "raster-fade-duration": 0 } }, "md-fill"); }
  }
  (ml.getStyle().layers || []).filter(l => l.id.startsWith("mdpic-") && !want.has(l.id)).forEach(l => { ml.removeLayer(l.id); ml.removeSource(l.id); });
}
const mdSync = () => { const ml = MS.ml; if (ml && ml.getSource && ml.getSource("mdsel")) ml.getSource("mdsel").setData(mdSelFeatures()); };

// ---- undo, redo, change
function mdDo(fn) { MD.undo.push(JSON.stringify(mdItems())); if (MD.undo.length > 100) MD.undo.shift(); MD.redo = []; fn(); msTouch(); mdRender(); mdPanel(); }
function mdBack(redo) { const from = redo ? MD.redo : MD.undo, to = redo ? MD.undo : MD.redo; if (!from.length) return;
  to.push(JSON.stringify(mdItems())); MS.m.items = JSON.parse(from.pop()); if (MD.sel && !mdGet(MD.sel)) MD.sel = null; msTouch(); mdRender(); mdPanel(); }

// ---- pointer handling on the map
function mdBind(ml) {
  MD.bound = ml;
  ml.on("styleimagemissing", e => { const im = mdIconImage(e.id); if (im && !ml.hasImage(e.id)) ml.addImage(e.id, im.img, { pixelRatio: im.ratio, ...(im.opts || {}) }); });
  const el = ml.getCanvasContainer();
  el.addEventListener("dragover", e => { if ([...(e.dataTransfer.types || [])].includes("Files")) e.preventDefault(); });
  el.addEventListener("drop", mdPicDrop);
  const ll = ev => { const r = el.getBoundingClientRect(), p = ml.unproject([ev.clientX - r.left, ev.clientY - r.top]); return [p.lng, p.lat]; };
  const px = ev => { const r = el.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  const hitAt = (p, layers) => { const L = layers.filter(id => ml.getLayer(id)); return L.length ? ml.queryRenderedFeatures([[p[0] - 7, p[1] - 7], [p[0] + 7, p[1] + 7]], { layers: L }) : []; };
  const picAt = q => mdItems().filter(x => x.t === "pic").reverse().find(x => mzInside([q[0], q[1]], x.c.map(c => [c[0], c[1]])));
  // The item under a point on screen, for the right-click menu.
  MD.hit = (cx, cy) => { const r = el.getBoundingClientRect(), p = [cx - r.left, cy - r.top], q = ml.unproject(p);
    const f = hitAt(p, ["md-mark", "md-text", "md-head", "md-line", "md-dash", "md-case", "md-axis", "md-fill", "md-edge", "md-nogo", "md-nogo-edge", "md-front", "md-front-case"])[0], fid = f && f.properties.id;
    if (fid && !/^[pb]-/.test(fid)) return fid; const pic = picAt([q.lng, q.lat]); return pic ? pic.id : null; };
  el.addEventListener("pointerdown", ev => {
    if (MS.mode !== "locked" || ev.button > 0) return;
    const p = px(ev), q = ll(ev), t = MD.tool;
    if (t === "erase") {
      // The eraser takes out whatever it touches, by tap or by stroke.
      ev.preventDefault(); ml.dragPan.disable(); el.setPointerCapture(ev.pointerId); MD.erasing = { was: JSON.stringify(mdItems()), n: 0 }; mdEraseAt(p, q); return;
    }
    if (t === "select") {
      const h = MD.sel && hitAt(p, ["md-sel-h"])[0];
      if (h) { if ((mdGet(MD.sel) || {}).lock) { toast("Locked: unlock it in the list to change it"); return; } mdDragStart(ev, el, { kind: h.properties.k, i: h.properties.i }); return; }
      const f = hitAt(p, ["md-mark", "md-text", "md-head", "md-line", "md-dash", "md-case", "md-axis", "md-fill", "md-edge", "md-nogo", "md-nogo-edge", "md-front", "md-front-case"])[0], pic = f ? null : picAt(q);
      const fid = f && f.properties.id, id = fid && !/^[pb]-/.test(fid) ? fid : pic ? pic.id : null;
      if (id) { if (MD.sel !== id) { MD.sel = id; mdSync(); mdPanel(); } const it0 = mdGet(id); if (!(it0 && (it0.sat || it0.lock))) mdDragStart(ev, el, { kind: "move", from: q }); return; }
      if (MD.sel) { MD.sel = null; mdSync(); mdPanel(); }
      return;
    }
    if (t === "pen" || t === "nogo" || t === "satpatch" || t === "front") { ev.preventDefault(); MD.draft = { t: "pen", kind: t, c: [q], last: p }; ml.dragPan.disable(); el.setPointerCapture(ev.pointerId); return; }
    if (t === "rect") { ev.preventDefault(); MD.draft = { t: "rect", c: [q], end: q }; ml.dragPan.disable(); el.setPointerCapture(ev.pointerId); return; }
    if (t === "circle") { ev.preventDefault(); MD.draft = { t: "circle", c: [q], r: 0 }; ml.dragPan.disable(); el.setPointerCapture(ev.pointerId); return; }
    MD.down = p;
  });
  el.addEventListener("pointermove", ev => {
    if (MS.mode !== "locked") return;
    const D = MD.draft, p = px(ev), q = ll(ev);
    if (MD.erasing) { mdEraseAt(p, q); return; }
    if (MD.drag) { mdDragMove(q, p); return; }
    if (!D) return;
    if (D.t === "pen" && Math.hypot(p[0] - D.last[0], p[1] - D.last[1]) > 3) { D.c.push(q); D.last = p; mdDraft(); }
    else if (D.t === "circle") { D.r = mdKm(D.c[0], q); mdDraft(); }
    else if (D.t === "rect") { D.end = q; mdDraft(); }
    else if (D.t === "line" || D.t === "area" || D.t === "arrow") { D.hover = q; mdSync(); }
  });
  el.addEventListener("pointerup", ev => {
    if (MS.mode !== "locked") return;
    const D = MD.draft, p = px(ev), q = ll(ev), t = MD.tool; MD.shift = ev.shiftKey;
    if (MD.erasing) { const E = MD.erasing; MD.erasing = null; ml.dragPan.enable(); if (E.n) { MD.undo.push(E.was); MD.redo = []; msTouch(); mdPanel(); } return; }
    if (MD.drag) { mdDragEnd(); return; }
    if (D && D.t === "pen") { ml.dragPan.enable(); MD.draft = null;
      // A no-go zone is drawn freehand and always closes back on itself.
      if (D.kind === "front") { if (D.c.length > 1) { const a = MD.mil.actor; mdAdd({ t: "front", free: true, c: D.c, actor: a, color: MD_AFFCOL[mdAffOf(a)], name: `${mdForceName(a)} front` }); } else mdSync(); return; }
      if (D.kind === "satpatch") { if (D.c.length > 2) mdSatPatch(D.c); else { toast("Draw the patch's whole outline"); mdSync(); } return; }
      if (D.kind === "nogo") { if (D.c.length > 2) mdAdd({ t: "nogo", free: true, c: D.c, color: "#C0161F", name: "No-go" }); else { toast("Draw the zone's whole outline"); mdSync(); } return; }
      if (D.c.length > 1) mdAdd({ t: "line", free: true, c: D.c, w: 3 }); else mdSync(); return; }
    if (D && D.t === "rect") { ml.dragPan.enable(); MD.draft = null; const [a, b] = [D.c[0], D.end];
      if (Math.abs(a[0] - b[0]) > 1e-6 && Math.abs(a[1] - b[1]) > 1e-6) mdAdd({ t: "area", rect: true, c: [a, [b[0], a[1]], b, [a[0], b[1]]] }); else mdSync(); return; }
    if (D && D.t === "circle") { ml.dragPan.enable(); MD.draft = null;
      const r = D.r > 0 && D.r * 1 ? D.r : (() => { const f = $(".msframe"), a = ml.unproject([0, f.clientHeight / 2]), b = ml.unproject([f.clientWidth / 8, f.clientHeight / 2]); return mdKm([a.lng, a.lat], [b.lng, b.lat]); })();
      mdAdd({ t: "circle", c: D.c[0], r: +r.toFixed(4) }); return; }
    // A tap (not a drag of the map) places a point.
    if (!MD.down || Math.hypot(p[0] - MD.down[0], p[1] - MD.down[1]) > 6) { MD.down = null; return; }
    MD.down = null;
    if (t === "line" || t === "area" || t === "arrow") { if (!MD.draft) MD.draft = { t, c: [] }; MD.draft.c.push(q); mdSync(); mdPanel(); }
    else if (t === "sym" && MD.stamp) { const x = MD.stamp; mdAdd({ t: "marker", c: q, svg: x.src ? "" : x.svg, src: x.src || "", name: x.name, color: x.color, actor: x.actor || "" }); }
    else if (t === "sym") { const m = { ...MD.mil }; mdAdd({ t: "marker", c: q, sym: mdSidc(m), mil: m, actor: m.actor, color: MD_AFFCOL[mdAffOf(m.actor)] }); }
    else if (t === "flag") { if (!FLAGS[MD.flagc]) { toast("Pick the country first"); return; } mdAdd({ t: "marker", c: q, flag: MD.flagc, name: MD.flagc }); }
    else if (t === "marker") { const n_ = MD.icon === "pin" ? 1 + Math.max(0, ...mdItems().filter(x => x.icon === "pin").map(x => +x.num || 0)) : undefined; mdAdd({ t: "marker", c: q, icon: MD.icon, num: n_ }); }
    else if (t === "text") { mdAdd({ t: "text", c: q, text: "Text", size: 16 }); setTimeout(() => mdTypeOn(MD.sel), 50); }
    else if (t === "pic") mdPicPick(q);
  });
  MD.eraseAt = (p, q) => { const f = hitAt(p, ["md-mark", "md-text", "md-head", "md-line", "md-dash", "md-case", "md-axis", "md-fill", "md-edge", "md-nogo", "md-nogo-edge", "md-front", "md-front-case"])[0], pic = f ? null : picAt(q);
    const fid = f && f.properties.id, id = fid && !/^[pb]-/.test(fid) ? fid : pic ? pic.id : null; if (!id || (mdGet(id) || {}).lock) return;
    MS.m.items = mdItems().filter(x => x.id !== id); if (MD.sel === id) MD.sel = null; MD.erasing.n++; mdRender(); };
  el.addEventListener("dblclick", ev => { const r0 = el.getBoundingClientRect(), tx = !MD.draft && hitAt([ev.clientX - r0.left, ev.clientY - r0.top], ["md-text"])[0];
    if (tx && tx.properties.id) { ev.preventDefault(); ev.stopPropagation(); MD.sel = tx.properties.id; mdSync(); mdPanel(); mdTypeOn(MD.sel); return; }
    if (MD.draft && (MD.draft.t === "line" || MD.draft.t === "area" || MD.draft.t === "arrow")) { ev.preventDefault(); ev.stopPropagation(); mdFinish(); } }, true);
}
// A text item typed on the map itself: a box over its place, its words and size as drawn; Enter keeps it, Shift+Enter
// starts a new line, Esc leaves it as it was.
function mdTypeOn(id) {
  const it = id && mdGet(id), ml = MS.ml, f = $(".msframe"); if (!it || it.t !== "text" || !ml || !f) return;
  document.querySelectorAll(".mdtyping").forEach(x => x.remove());
  const p = ml.project(it.c), ta = document.createElement("textarea"), was = it.text || "";
  ta.className = "mdtyping"; ta.value = was === "Text" ? "" : was; ta.placeholder = "Text"; ta.setAttribute("aria-label", "Text on the map"); ta.maxLength = 600;
  Object.assign(ta.style, { left: p.x + "px", top: p.y + "px", width: Math.round((it.bw || 14) * (it.size || 16) * .62 + 24) + "px", fontSize: (it.size || 16) + "px", color: it.color || "#17202C", background: it.fill || "rgba(255,255,255,.92)" });
  f.appendChild(ta); ta.focus();
  const fit = () => { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + "px"; }; fit();
  let done = false;
  const end = keep => { if (done) return; done = true; const v = ta.value.trim(); ta.remove(); if (!keep || v === was) return;
    if (!v) { mdDo(() => { MS.m.items = mdItems().filter(x => x.id !== id); MD.sel = null; }); return; }
    mdDo(() => { it.text = v; }); };
  ta.addEventListener("input", fit);
  ta.addEventListener("keydown", e => { e.stopPropagation(); if (e.key === "Escape") { e.preventDefault(); end(false); } else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); end(true); } });
  ta.addEventListener("blur", () => end(true));
}
function mdEraseAt(p, q) { if (MD.eraseAt) MD.eraseAt(p, q); }
function mdDraft() { const ml = MS.ml, D = MD.draft; if (!ml || !D) return;
  const [a, b] = [D.c[0], D.end || D.c[0]];
  const F = D.t === "circle" ? [{ type: "Feature", properties: { k: "draft" }, geometry: { type: "LineString", coordinates: mdRing(D.c[0], D.r || .001) } }]
    : D.t === "rect" ? [{ type: "Feature", properties: { k: "draft" }, geometry: { type: "LineString", coordinates: [a, [b[0], a[1]], b, [a[0], b[1]], a] } }]
    : D.kind === "nogo" || D.kind === "satpatch" ? [{ type: "Feature", properties: { k: "draft" }, geometry: { type: "LineString", coordinates: [...D.c, D.c[0]] } }]
    : [{ type: "Feature", properties: { k: "draft" }, geometry: { type: "LineString", coordinates: D.c.length > 1 ? D.c : [D.c[0], D.c[0]] } }];
  ml.getSource("mdsel").setData({ type: "FeatureCollection", features: F }); }
function mdAdd(it) { mdDo(() => { it.id = mdId(); it.color = it.color || MD.color; it.name = it.name || ""; it.layer = it.layer || ""; MS.m.items = [...mdItems(), it]; MD.sel = it.id; }); mdPlaced(it); }
// One placement and the tool goes back to Select, its popups closed and nothing left selected; a brief ring shows
// where the new item landed. A locked tool (double-click it) or Shift held keeps placing. Text stays selected to type.
function mdPlaced(it) {
  if (MD.tool === "select" || MD.lock || MD.shift) return;
  if (typeof SP !== "undefined" && SP.pinned) spEnd(null);
  MD.tool = "select"; if (it.t !== "text") MD.sel = null;
  if (MS.ml) MS.ml.doubleClickZoom.enable();
  mdSync(); mdPanel(); mdFlash(it);
}
function mdFlash(it) {
  const f = $(".msframe"), ml = MS.ml; if (!f || !ml) return;
  const P = mdPts(it).filter(p => p && isFinite(p[0])); if (!P.length) return;
  const c = ml.project([P.reduce((a, p) => a + p[0], 0) / P.length, P.reduce((a, p) => a + p[1], 0) / P.length]);
  const r = document.createElement("i"); r.className = "mdflash"; r.style.left = c.x + "px"; r.style.top = c.y + "px";
  f.appendChild(r); setTimeout(() => r.remove(), 800);
}
function mdToolSet(k, lock) {
  if (MD.draft) mdFinish();
  MD.tool = k; MD.lock = !!lock && k !== "select"; MD.sel = null; mdSync(); mdPanel();
  if (k === "sym" && !(window.ms && window.ms.Symbol)) msLoad().then(mdPanel).catch(() => {});
  if (k === "sym") mdSymbols(false);
  if (MS.ml) MS.ml.doubleClickZoom[k === "line" || k === "area" || k === "arrow" ? "disable" : "enable"]();
}
function mdFinish() { const D = MD.draft; MD.draft = null;
  if (D && D.t === "arrow" && D.c.length > 1) mdAdd({ t: "arrow", c: D.c, w: 3, style: "arrow" });
  else if (D && D.t === "line" && D.c.length > 1) mdAdd({ t: "line", c: D.c, w: 3 }); else if (D && D.t === "area" && D.c.length > 2) mdAdd({ t: "area", c: D.c }); else { mdSync(); mdPanel(); } }
// Dragging: a whole item, one of its points, a circle's edge or a picture's corner.
function mdDragStart(ev, el, d) { ev.preventDefault(); MS.ml.dragPan.disable(); el.setPointerCapture(ev.pointerId); MD.drag = { ...d, was: JSON.stringify(mdItems()), moved: false }; }
function mdDragMove(q, p) {
  const it = mdGet(MD.sel), D = MD.drag; if (!it) return; D.moved = true;
  if (D.kind === "move") { const dx = q[0] - D.from[0], dy = q[1] - D.from[1]; D.from = q;
    const sh = c => [c[0] + dx, c[1] + dy]; it.c = Array.isArray(it.c[0]) ? it.c.map(sh) : sh(it.c); }
  else if (D.kind === "h") it.c[D.i] = q;
  else if (D.kind === "c") it.c = q;
  else if (D.kind === "r") it.r = Math.max(.001, mdKm(it.c, q));
  else if (D.kind === "s") { const ml = MS.ml, tl = ml.project(it.c[0]), w = Math.max(20, p[0] - tl.x), h = w / (it.ar || 1);
    const U = (x, y) => { const v = ml.unproject([x, y]); return [v.lng, v.lat]; }; it.c = [it.c[0], U(tl.x + w, tl.y), U(tl.x + w, tl.y + h), U(tl.x, tl.y + h)]; }
  if (it.elev && D.kind !== "move") delete it.elev;   // a reshaped route needs its heights read again
  mdRender();
}
function mdDragEnd() { const D = MD.drag; MD.drag = null; MS.ml.dragPan.enable();
  if (D.moved) { MD.undo.push(D.was); MD.redo = []; msTouch(); mdPanel(); } }

// ---- pictures
// A picture: the browser over the pictures Piquet holds for its stories, or one from this device.
async function mdPicPick(q) {
  mdPicPut(await pickPicture({ title: "A picture for the map", lib: true }), q);
}
// A picture dropped on the map from this computer: its credit asked, placed where it was dropped.
async function mdPicDrop(e) {
  const f = e.dataTransfer.files && e.dataTransfer.files[0], ml = MS.ml; if (!f || !ml) return; e.preventDefault();
  const r = $(".msframe").getBoundingClientRect(), v = ml.unproject([e.clientX - r.left, e.clientY - r.top]); mdPicPut(await picFromFile(f, true), [v.lng, v.lat]);
}
async function mdPicPut(data, q) {
  if (!data) return;
  if (!MS.m.id) { await msSave(); if (!MS.m.id) return; }
  let r; try { r = await post("/api/maps/picup", { map: MS.m.id, data: data.url }); } catch (e) { toast(e.message); return; }
  const ml = MS.ml, f0 = $(".msframe"), p = ml.project(q), w = f0.clientWidth / 4, h = w / data.ar;
  const U = (x, y) => { const v = ml.unproject([x, y]); return [v.lng, v.lat]; };
  mdAdd({ t: "pic", f: r.f, ar: data.ar, c: [U(p.x, p.y), U(p.x + w, p.y), U(p.x + w, p.y + h), U(p.x, p.y + h)], ...(data.credit ? { name: `Picture: ${data.credit}` } : {}) });
}
// A picture made no larger than 2,400 pixels across before it is sent, as JPEG (PNG kept for drawings with clear parts).
function mdShrink(file) {
  return new Promise((ok, no) => { const img = new Image(), u = URL.createObjectURL(file);
    img.onload = () => { const k = Math.min(1, 2400 / Math.max(img.width, img.height)), c = document.createElement("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(u);
      const png = file.type === "image/png" && c.width * c.height < 1.5e6; ok({ url: c.toDataURL(png ? "image/png" : "image/jpeg", .86), ar: c.width / c.height }); };
    img.onerror = () => { URL.revokeObjectURL(u); no(new Error("That picture could not be read")); }; img.src = u; });
}
async function mdAttachPic(it) {
  const d = await pickPicture({ title: "A picture for this mark" }); if (!d) return;
  if (!MS.m.id) { await msSave(); if (!MS.m.id) return; }
  try { const r = await post("/api/maps/picup", { map: MS.m.id, data: d.url }); mdDo(() => { it.pic = r.f; }); } catch (e) { toast(e.message); }
}

// ---- elevation profile of a route
async function mdElev(it) {
  const km = mdLen(it.c), n_ = Math.max(20, Math.min(300, Math.round(km * 10)));
  if (!await askData("elev", { n: n_ }, null, "Read heights")) return;
  // Points evenly along the route.
  const pts = [], dist = []; let acc = 0, seg = 0, segStart = 0;
  for (let k = 0; k < n_; k++) { const want = km * k / (n_ - 1);
    while (seg < it.c.length - 2 && segStart + mdKm(it.c[seg], it.c[seg + 1]) < want) { segStart += mdKm(it.c[seg], it.c[seg + 1]); seg++; }
    const a = it.c[seg], b = it.c[seg + 1] || a, L = mdKm(a, b) || 1, f = Math.max(0, Math.min(1, (want - segStart) / L));
    pts.push([a[1] + (b[1] - a[1]) * f, a[0] + (b[0] - a[0]) * f]); dist.push(want); acc = want; }
  let r; try { r = await post("/api/maps/elev", { pts }); } catch (e) { toast(e.message); return; }
  mdDo(() => { it.elev = { d: dist.map(x => +x.toFixed(4)), m: r.m, src: r.src, at: r.at }; });
}
function mdProfile(it) {
  const E = it.elev; if (!E || !E.m || !E.m.length) return "";
  const mi = mdUnits() === "mi", h = E.m.map(v => v == null ? null : mi ? v * 3.28084 : v), ok = h.filter(v => v != null); if (!ok.length) return `<p class="small muted">No heights there.</p>`;
  const lo = Math.min(...ok), hi = Math.max(...ok), span = Math.max(1, hi - lo), dmax = E.d[E.d.length - 1] || 1, W = 260, H = 90;
  let up = 0, down = 0; for (let i = 1; i < h.length; i++) if (h[i] != null && h[i - 1] != null) { const d = h[i] - h[i - 1]; if (d > 0) up += d; else down -= d; }
  const pts = h.map((v, i) => v == null ? null : `${(E.d[i] / dmax * W).toFixed(1)},${(H - (v - lo) / span * (H - 8) - 4).toFixed(1)}`).filter(Boolean).join(" ");
  const u = mi ? "ft" : "m";
  return `<svg class="mdprof" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Elevation profile"><polygon points="0,${H} ${pts} ${W},${H}" fill="${esc(it.color || "#2E86C1")}" fill-opacity=".18"/><polyline points="${pts}" fill="none" stroke="${esc(it.color || "#2E86C1")}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
    <div class="small">Low ${Math.round(lo).toLocaleString()} ${u} · high ${Math.round(hi).toLocaleString()} ${u} · climb ${Math.round(up).toLocaleString()} ${u} · descent ${Math.round(down).toLocaleString()} ${u}</div>
    <div class="small faint">${esc(E.src || "")}, read ${posted(E.at)}</div>`;
}

// ---- the side panel: the tool's choices, the selected item, or the list of items
function mdPanel() {
  const P = $(".msside"); if (!P || !MS.m) return;
  $$("[data-mdtool]").forEach(b => { b.classList.toggle("on", b.dataset.mdtool === MD.tool); b.classList.toggle("locked", MD.lock && b.dataset.mdtool === MD.tool); b.disabled = MS.mode !== "locked"; });
  const ub = $("#mdundo"), rb = $("#mdredo"); if (ub) ub.disabled = !MD.undo.length; if (rb) rb.disabled = !MD.redo.length;
  if (typeof msChrome === "function") msChrome();
  if (MS.mode !== "locked") { P.innerHTML = msCropForm(); return; }
  const sw = (cur, attr) => `<div class="mdsw">${MD_COLORS.map(c => `<button type="button" ${attr}="${c}" class="${c === cur ? "on" : ""}" style="--c:${c}" aria-label="Colour ${c}"></button>`).join("")}</div>`;
  const D = MD.draft;
  if (D && (D.t === "line" || D.t === "area" || D.t === "arrow")) {
    P.innerHTML = `<h4>${{ line: "Line", area: "Area", arrow: "Arrow" }[D.t]}</h4><p class="small">${D.c.length} point${D.c.length === 1 ? "" : "s"}${D.t !== "area" && D.c.length > 1 ? ` · ${mdDist(mdLen(D.c))}` : ""}</p>
      <div class="row"><button type="button" class="primary small" id="mdfinish"${D.c.length < (D.t === "area" ? 3 : 2) ? " disabled" : ""}>Finish</button><button type="button" class="small" id="mdcancel">Cancel</button></div>`; return; }
  const it = MD.sel && mdGet(MD.sel);
  if (!it) {
    const tool = MD.tool === "marker" ? `<h4>Marker</h4><div class="mdicons">${Object.entries(MD_ICONS).map(([k, [l]]) => `<button type="button" data-mdicon="${k}" class="${MD.icon === k ? "on" : ""}" title="${esc(l)}">${mdIconHtml(k, MD.color)}<span>${esc(l)}</span></button>`).join("")}</div>`
      : MD.tool === "sym" ? `<h4>Symbol</h4>${MD.stamp ? mdArtBtn(MD.stamp, "stamp") : mdMilForm(MD.mil, "data-mdmil")}<p class="small muted">Tap the map to place it.</p>`
      : MD.tool === "flag" ? `<h4>Flag</h4><label class="small">Country <input id="mdflagc" list="mdcountries" value="${esc(MD.flagc)}" placeholder="such as Ukraine"></label>${mdCountryList()}<p class="small muted">Tap the map to place it.</p>`
      : MD.tool === "nogo" ? `<h4>No-go zone</h4><p class="small muted">Draw its outline in one stroke; it closes by itself.</p>`
      : MD.tool === "front" ? `<h4>Front line</h4><label class="small">Force <select data-mdmil="actor">${mdActors().map(a => `<option value="${esc(a.id)}"${MD.mil.actor === a.id ? " selected" : ""}>${esc(a.name)} (${MD_AFF[a.aff].toLowerCase()})</option>`).join("")}<option value="N"${MD.mil.actor === "N" ? " selected" : ""}>Neutral</option><option value="U"${MD.mil.actor === "U" ? " selected" : ""}>Unknown</option></select></label><p class="small muted">Draw it in one stroke.</p>`
      : MD.tool === "satpatch" ? `<h4>Satellite patch</h4><p class="small muted">Outline the area in one stroke.</p>` : "";
    P.innerHTML = `${tool}${MD.tool !== "select" ? `<h4>Colour</h4>${sw(MD.color, "data-mdcolor")}` : ""}
      <div id="mdnav"></div>
      <label class="tmrow"><input type="checkbox" id="mdleg"${MS.m.legend === false ? "" : " checked"}> Legend on the map</label>
      <h4>Actors <span class="muted">${mdActors().length}</span></h4>
      ${mdActors().map(a => `<div class="mdact"><span class="mdaff" style="background:${MD_AFFCOL[a.aff]}"></span>${a.flag && FLAGS[a.flag] ? `<img class="flag" src="/flags/${FLAGS[a.flag]}.svg" alt="">` : ""}<input value="${esc(a.name)}" data-mdact="${esc(a.id)}" data-k="name" aria-label="Name" maxlength="60">
        <select data-mdact="${esc(a.id)}" data-k="aff" aria-label="Side">${Object.entries(MD_AFF).map(([k, l]) => `<option value="${k}"${a.aff === k ? " selected" : ""}>${l}</option>`).join("")}</select>
        <input value="${esc(a.flag || "")}" data-mdact="${esc(a.id)}" data-k="flag" list="mdcountries" placeholder="Country" aria-label="Country" maxlength="60"><button type="button" class="ghost small" data-mdactx="${esc(a.id)}" aria-label="Take out">✕</button></div>`).join("")}
      ${mdCountryList()}<button type="button" class="small" id="mdactadd">Add actor</button>${typeof msBookHtml === "function" ? msBookHtml() : ""}`;
    mdNav(P); return;
  }
  const layers = [...new Set(mdItems().map(x => x.layer).filter(Boolean))];
  let extra = "";
  if (it.t === "line") { const legs = it.free ? [] : it.c.slice(1).map((p, i) => mdKm(it.c[i], p));
    extra = `<p class="small"><b>${mdDist(mdLen(it.c))}</b>${legs.length > 1 ? ` in ${legs.length} legs` : ""}</p>${legs.length > 1 ? `<ol class="small mdlegs">${legs.map(l => `<li>${mdDist(l)}</li>`).join("")}</ol>` : ""}
      <div class="row small"><label><input type="checkbox" data-mdf="arrows"${it.arrows ? " checked" : ""}> Arrows</label><label><input type="checkbox" data-mdf="dash"${it.dash ? " checked" : ""}> Dashed</label>
      <select data-mdf="w" aria-label="Width">${[[2, "Thin"], [3, "Normal"], [5, "Thick"], [8, "Wide"]].map(([v, l]) => `<option value="${v}"${(it.w || 3) === v ? " selected" : ""}>${l}</option>`).join("")}</select></div>
      <h4>Elevation</h4>${it.elev ? mdProfile(it) : ""}<button type="button" class="small" id="mdelev">${it.elev ? "Read again" : "Elevation profile"}</button>`; }
  else if (it.t === "area" || it.t === "nogo") extra = `<p class="small"><b>${mdArea(mdAreaKm2(it.c))}</b> · edge ${mdDist(mdLen([...it.c, it.c[0]]))}</p>`;
  else if (it.t === "front") extra = `<p class="small"><b>${mdDist(mdLen(it.c))}</b></p><label class="small">Force <select data-mdfront="actor">${mdActors().map(a => `<option value="${esc(a.id)}"${it.actor === a.id ? " selected" : ""}>${esc(a.name)} (${MD_AFF[a.aff].toLowerCase()})</option>`).join("")}<option value="N"${it.actor === "N" ? " selected" : ""}>Neutral</option><option value="U"${(it.actor || "U") === "U" ? " selected" : ""}>Unknown</option></select></label>
      <label class="small"><input type="checkbox" data-mdf="flip"${it.flip ? " checked" : ""}> Triangles on the other side</label>`;
  else if (it.t === "arrow") extra = `<p class="small"><b>${mdDist(mdLen(it.c))}</b></p><div class="row small"><select data-mdfs="style" aria-label="Kind">${[["arrow", "Arrow"], ["axis", "Axis of advance"]].map(([v, l]) => `<option value="${v}"${(it.style || "arrow") === v ? " selected" : ""}>${l}</option>`).join("")}</select>
      <label><input type="checkbox" data-mdf="dash"${it.dash ? " checked" : ""}> Dashed</label></div>`;
  else if (it.t === "circle") { const u = mdUnits(), v = u === "mi" ? it.r / 1.609344 : it.r;
    extra = `<label class="small">Radius <input type="number" id="mdrad" min="0" step="any" value="${+v.toFixed(3)}"> ${u}</label><p class="small">Area ${mdArea(Math.PI * it.r * it.r)}</p>`; }
  else if (it.t === "marker" && it.mil) extra = `${mdMilForm(it.mil, "data-mdsetmil")}<label class="small">Designation <input id="mddesig" value="${esc(it.desig || "")}" maxlength="21" placeholder="such as 1-22 IN or A/2-7"></label>
      <label class="small">Higher formation <input id="mdhigher" value="${esc(it.higher || "")}" maxlength="21" placeholder="such as 3 BCT, 1 CAV"></label>`;
  else if (it.t === "marker" && mdArt(it)) extra = mdArtBtn(it, "item");
  else if (it.t === "marker" && it.flag) extra = `<label class="small">Country <input id="mdsetflag" list="mdcountries" value="${esc(it.flag)}"></label>${mdCountryList()}`;
  else if (it.t === "marker") extra = `<div class="mdicons">${Object.entries(MD_ICONS).map(([k, [l]]) => `<button type="button" data-mdseticon="${k}" class="${it.icon === k && !it.sym ? "on" : ""}" title="${esc(l)}">${mdIconHtml(k, it.color)}<span>${esc(l)}</span></button>`).join("")}</div>
      ${it.icon === "pin" ? `<label class="small">Number <input type="number" id="mdnum" min="0" value="${esc(it.num || 1)}"></label>` : ""}
      <label class="small">NATO symbol code <input id="mdsym" value="${esc(it.sym || "")}" placeholder="such as SFGPUCI----" maxlength="20"></label>
      ${it.pic ? `<img class="mdpicp" src="/api/maps/pic?map=${encodeURIComponent(MS.m.id)}&f=${encodeURIComponent(it.pic)}" alt=""><button type="button" class="small" id="mdpicx">Take the picture off</button>` : `<button type="button" class="small" id="mdpicadd">Attach a picture</button>`}`;
  else if (it.t === "text") extra = `<label class="small">Text <textarea id="mdtext" rows="3" maxlength="600">${esc(it.text || "")}</textarea></label>
      <div class="row small"><select data-mdf="bw" aria-label="Box width">${[[8, "Narrow"], [14, "Normal"], [22, "Wide"], [34, "Widest"]].map(([v, l]) => `<option value="${v}"${(it.bw || 14) === v ? " selected" : ""}>${l}</option>`).join("")}</select>
      <label>Fill <input type="color" data-mdfill="1" value="${esc(it.fill || "#FFFFFF")}"></label>${it.fill ? `<button type="button" class="small" data-mdnofill="1">No fill</button>` : ""}
      <label><input type="checkbox" data-mdf="bd"${it.bd ? " checked" : ""}> Border</label><button type="button" class="small" data-mdtype="1">Type on the map</button></div>
      <div class="row small"><select data-mdf="size" aria-label="Size">${[[12, "Small"], [16, "Normal"], [22, "Large"], [30, "Huge"]].map(([v, l]) => `<option value="${v}"${(it.size || 16) === v ? " selected" : ""}>${l}</option>`).join("")}</select>
      <label><input type="checkbox" data-mdf="halo"${it.halo === false ? "" : " checked"}> Outline</label></div>`;
  else if (it.t === "pic" && it.sat) extra = `<p class="small">EOX Sentinel-2 cloudless 2024 imagery of the area outlined, kept with the map.</p>`;
  else if (it.t === "pic") extra = `<p class="small">Drag it to move it; drag its corner to size it.</p><div class="row small"><button type="button" class="small" data-mdpicedit="1">Edit picture…</button><button type="button" class="small" data-mdpiccr="1">Credit…</button></div>`;
  P.innerHTML = `<h4>${esc(mdKind(it))}</h4>
    <label class="small">Name <input id="mdname" value="${esc(it.name || "")}" maxlength="80"></label>
    ${it.t !== "pic" && it.t !== "front" && !it.mil && !it.flag ? `<h4>Colour</h4>${sw(it.color, "data-mdsetcolor")}` : ""}
    ${extra}
    <label class="small">Note <textarea id="mdnote" rows="3" maxlength="2000">${esc(it.note || "")}</textarea></label>
    <label class="small">Layer <input id="mdlayer" list="mdlayers" value="${esc(it.layer || "")}" maxlength="40" placeholder="such as Day 1, Water, Exits"></label><datalist id="mdlayers">${layers.map(l => `<option value="${esc(l)}">`).join("")}</datalist>
    ${typeof msQuickHtml === "function" ? msQuickHtml(it) : ""}
    <div class="row"><button type="button" class="small" id="mddone">Done</button><span class="spacer"></span><button type="button" class="small danger" id="mddel">Delete</button></div>
    ${typeof provLine === "function" ? provLine(it.prov) : ""}`;
  mdNav(P);
}
const mdKind = it => it.t === "marker" ? (it.flag ? "Flag" : it.mil && it.mil.what ? mdMilName(it.mil) : it.mil ? `${mdForceName(it.mil.actor)} ${((MD_SYMS.find(x => x[0] === it.mil.type) || MD_SYMS[0])[1]).toLowerCase()}${it.mil.hq ? " HQ" : ""}${it.mil.ech && it.mil.ech !== "-" ? ` (${MD_ECH.find(e => e[0] === it.mil.ech)[1].toLowerCase()})` : ""}` : it.sym ? "NATO symbol" : (MD_ICONS[it.icon] || MD_ICONS.checkpoint)[0])
  : { line: it.free ? "Freehand line" : "Line", area: it.rect ? "Rectangle" : "Area", circle: "Circle", text: "Text", pic: it.sat ? "Satellite patch" : "Picture", nogo: "No-go zone", front: `${mdForceName(it.actor || "U")} front line`, arrow: it.style === "axis" ? "Axis of advance" : "Arrow" }[it.t] || it.t;
// The symbol's choices: the force (an actor on this map, Neutral or Unknown), what it is, its echelon and HQ.
// The symbol shown as itself, with its name; a tap opens the Symbols & Icons panel at NATO, this map's forces first.
const mdMilName = m => m.what ? `${mdForceName(m.actor)} ${m.what}${m.hq ? " HQ" : ""}${m.ech && m.ech !== "-" ? ` (${MD_ECH.find(e => e[0] === m.ech)[1].toLowerCase()})` : ""}` : "";
function mdMilForm(m, attr) {
  return `<button type="button" class="mdsymbtn" data-mdpick="${attr}">${window.ms && window.ms.Symbol ? new window.ms.Symbol(mdSidc(m), { size: 30 }).asSVG() : ""}<span>${esc(mdMilName(m) || mdKindMil(m))}</span><b>Change</b></button>`;
}
const mdKindMil = m => `${mdForceName(m.actor)} ${((MD_SYMS.find(x => x[0] === m.type) || MD_SYMS[0])[1]).toLowerCase()}`;
// What the panel picked, as this map's symbol: the force picked (else the side), what it is, its size and HQ.
function mdMilFrom(x) { const s = x.sidc, side = s[1], who = SP.whose && (mdActors().find(a => a.id === SP.whose) || {}).aff === side ? SP.whose : side;
  return { actor: who, dim: s[2], fn: s.slice(4, 10).replace(/-+$/, ""), hq: s[10] === "A", ech: s[11] === "-" ? "-" : s[11], what: (x.label || x.name.replace(/^(Friendly|Hostile|Neutral|Unknown) /, "").replace(/ (team|squad|section|platoon|company|battalion|regiment|brigade|division|corps|army)?(, HQ)?$/, "")).toLowerCase(), type: "unit" }; }
async function mdPickSym(attr) {
  const m = attr === "data-mdmil" ? MD.mil : (mdGet(MD.sel) || {}).mil; if (!m) return;
  const A = mdActors(); SP.whose = A.some(a => a.id === m.actor) ? m.actor : ""; SP.side = mdAffOf(m.actor); SP.size = m.ech || "-"; SP.hq = !!m.hq;
  const forces = A.map(a => ({ id: a.id, name: a.name, cc: FLAGS[a.flag] || "", side: a.aff }));
  const use = x => { if (!x || !x.sidc) return; const n = mdMilFrom(x);
    if (attr === "data-mdmil") { MD.mil = n; mdPanel(); return; }
    const it = MD.sel && mdGet(MD.sel); if (it && it.mil) mdDo(() => { it.mil = n; it.actor = n.actor; it.sym = mdSidc(n); it.color = MD_AFFCOL[mdAffOf(n.actor)]; }); };
  const p = await symPick({ title: "NATO symbol", set: "nato", sets: ["nato"], forces, onPick: attr === "data-mdmil" ? use : undefined });
  use(p);
}
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest("[data-mdpick]"); if (b) mdPickSym(b.dataset.mdpick);
  const a = e.target.closest && e.target.closest("[data-mdart]"); if (a) mdSymbols(a.dataset.mdart === "item"); });
const mdArtBtn = (x, k) => `<button type="button" class="mdsymbtn" data-mdart="${k}"><img src="${x.svg ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(x.svg.includes("xmlns=") ? x.svg : x.svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"')) : esc(x.src || "")}" alt="" width="30" height="30"><span>${esc(x.name || "Icon")}</span><b>Change</b></button>`;
// The Symbols & Icons panel on the map: what is picked becomes the Symbol tool's stamp (a tap places it, again and
// again), or replaces the selected icon. NATO symbols keep their own form; the forces on this map come first.
async function mdSymbols(item) {
  const forces = mdActors().map(a => ({ id: a.id, name: a.name, cc: FLAGS[a.flag] || "", side: a.aff }));
  const it = item && MD.sel && mdGet(MD.sel);
  const use = x => { if (!x) return;
    if (it) { if (x.sidc) return; mdDo(() => { Object.assign(it, { svg: x.src ? "" : x.svg, src: x.src || "", name: x.name, color: x.color }); }); return; }
    if (x.sidc) { MD.mil = mdMilFrom(x); MD.stamp = null; } else MD.stamp = { svg: x.svg, src: x.src || "", name: x.name, color: x.color, actor: x.set === "forces" ? SP.whose : "" };
    if (MD.draft) mdFinish(); MD.tool = "sym"; MD.sel = null; mdSync(); mdPanel(); };
  const p = await symPick({ title: "Symbols & Icons", forces, sets: it ? ["all", "simple", "forces", "places", "lucide", "tabler", "mine"] : undefined, onPick: it ? undefined : use });
  use(p);
}
const mdCountryList = () => document.getElementById("mdcountries") ? "" : `<datalist id="mdcountries">${Object.keys(FLAGS).sort().map(c => `<option value="${esc(c)}">`).join("")}</datalist>`;
const mdLabel = x => x.name || (x.t === "text" ? x.text : "") || mdKind(x) + (x.t === "marker" && x.icon === "pin" ? " " + (x.num || "") : "");
function mdIconHtml(k, col) {
  const ink = /^#(fff|ffffff|e2b007)$/i.test(col) ? "#17202C" : "#fff";
  return `<svg viewBox="0 0 32 32" width="26" height="26"><circle cx="16" cy="16" r="14" fill="${esc(col)}" stroke="#fff" stroke-width="2"/>${k === "pin" ? `<text x="16" y="21" text-anchor="middle" style="font:700 14px system-ui;fill:${ink}">1</text>` : `<g transform="translate(7 7) scale(.75)"><path d="${MD_ICONS[k][1]}" fill="none" stroke="${ink}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></g>`}</svg>`;
}
// The legend on the map: each layer (or kind) with its marks, from what is drawn.
function mdLegend() {
  const f = $(".msframe"); if (!f) return;
  let L = f.querySelector(".mslegend");
  const on = MS.m && MS.m.legend !== false && MS.mode === "locked" && mdAll().length;
  if (!on) { if (L) L.remove(); return; }
  if (!L) { L = document.createElement("div"); L.className = "mslegend"; f.appendChild(L); }
  const by = mdLegendRows();
  L.innerHTML = `<b>Legend</b>${Object.entries(by).map(([g, rs]) => `${g ? `<div class="mslg">${esc(g)}</div>` : ""}${rs.map(r => `<div class="mslr">${r.x.t === "marker" && mdArt(r.x) ? `<img src="${mdIconUrl(r.x)}" alt="" style="width:18px;height:auto">` : r.x.t === "marker" && !r.x.sym && !r.x.flag ? mdIconHtml(r.x.icon || "checkpoint", r.x.color) : r.x.t === "marker" ? `<img src="${mdIconUrl(r.x)}" alt="" style="width:18px;height:auto">` : `<i style="background:${esc(r.x.color || "#888")}${r.x.t === "line" || r.x.t === "arrow" ? ";height:3px;margin:6px 0" : ""}${r.x.t === "nogo" ? ";background:repeating-linear-gradient(135deg,#C0161F 0 2px,#fbe3e4 2px 5px)" : ""}"></i>`}<span>${esc(mdLegText(r))}</span></div>`).join("")}`).join("")}`;
}
// A marker's icon as a small picture, for the legend.
function mdIconUrl(it) { const im = mdIconImage(mdIconId(it)); if (!im) return "";
  const c = document.createElement("canvas"); if (im.img instanceof ImageData) { c.width = im.img.width; c.height = im.img.height; c.getContext("2d").putImageData(im.img, 0, 0); } else { c.width = im.img.width; c.height = im.img.height; c.getContext("2d").drawImage(im.img, 0, 0); }
  return c.toDataURL(); }
// The legend's rows, by layer: each kind and colour once, with how many or the first one's name.
const mdLegText = r => mdKind(r.x) + (r.n > 1 ? ` ×${r.n}` : r.names[0] ? `: ${r.names[0]}` : "");
function mdLegendRows() {
  const seen = new Map();
  for (const x of mdAll()) { const key = (x.layer || "") + "|" + mdKind(x) + "|" + (x.color || "") + "|" + (x.icon || "") + (x.sym || "");
    if (!seen.has(key)) seen.set(key, { x, n: 0, names: [] }); const s = seen.get(key); s.n++; if (x.name && s.names.length < 3) s.names.push(x.name); }
  const by = {}; [...seen.values()].forEach(r => { (by[r.x.layer || ""] = by[r.x.layer || ""] || []).push(r); });
  return by;
}

// ---- panel and toolbar events
// Double-click a tool to keep it on for every tap and stroke; Esc, V or a click on it gives Select back.
document.addEventListener("dblclick", e => { const t = e.target.closest && e.target.closest("#v-maps [data-mdtool]"); if (!t || t.dataset.mdtool === "select") return; mdToolSet(t.dataset.mdtool, true); });
document.addEventListener("click", e => {
  if (!e.target.closest("#v-maps")) return;
  const t = e.target.closest("[data-mdtool]");
  // A tool places once, then Select is back; pressing it again also gives Select. The pen and eraser stay on.
  if (t) { const k = t.dataset.mdtool; if (e.detail > 1) return;
    mdToolSet(MD.tool === k && k !== "select" ? "select" : k, k === "pen" || k === "erase"); return; }
  if (e.target.closest("#mdundo")) { mdBack(false); return; }
  if (e.target.closest("#mdredo")) { mdBack(true); return; }
  if (e.target.closest("#mdfinish")) { mdFinish(); return; }
  if (e.target.closest("#mdcancel")) { MD.draft = null; mdSync(); mdPanel(); return; }
  const ic = e.target.closest("[data-mdicon]"); if (ic) { MD.icon = ic.dataset.mdicon; mdPanel(); return; }
  const co = e.target.closest("[data-mdcolor]"); if (co) { MD.color = co.dataset.mdcolor; mdPanel(); return; }
  const s = e.target.closest("[data-mdsel]"); if (s) { MD.sel = s.dataset.mdsel; MD.tool = "select"; mdSync(); mdPanel(); return; }
  const it = MD.sel && mdGet(MD.sel); if (!it) return;
  const sc = e.target.closest("[data-mdsetcolor]"); if (sc) { mdDo(() => { it.color = sc.dataset.mdsetcolor; }); MD.color = it.color; return; }
  const si = e.target.closest("[data-mdseticon]"); if (si) { mdDo(() => { it.icon = si.dataset.mdseticon; it.sym = ""; if (it.icon === "pin" && !it.num) it.num = 1; }); return; }
  if (e.target.closest("#mddel")) { if (it.lock) { toast("Locked: unlock it first"); return; } mdDo(() => { MS.m.items = mdItems().filter(x => x.id !== it.id); MD.sel = null; }); return; }
  if (e.target.closest("#mddone")) { MD.sel = null; mdSync(); mdPanel(); return; }
  if (e.target.closest("#mdelev")) { mdElev(it); return; }
  if (e.target.closest("#mdpicadd")) { mdAttachPic(it); return; }
  if (e.target.closest("#mdpicx")) { mdDo(() => { delete it.pic; }); return; }
  if (e.target.closest("[data-mdnofill]")) { mdDo(() => { delete it.fill; }); return; }
  if (e.target.closest("[data-mdtype]")) { mdTypeOn(it.id); return; }
  if (e.target.closest("[data-mdpiccr]")) { picCredit((it.name || "").replace(/^Picture: /, "")).then(c => mdDo(() => { it.name = c ? `Picture: ${c}` : ""; })); return; }
  if (e.target.closest("[data-mdpicedit]")) { picEdit(`/api/maps/pic?map=${encodeURIComponent(MS.m.id)}&f=${encodeURIComponent(it.f)}`).then(async data => { if (!data) return;
    try { const r = await post("/api/maps/picup", { map: MS.m.id, data }); mdDo(() => { it.f = r.f; }); } catch (er) { toast(er.message); } }); return; }
});
// Typing changes the item as it goes (one undo step per field, taken when the field is entered).
document.addEventListener("focusin", e => { if (e.target.closest && e.target.closest(".msside") && /^md/.test(e.target.id || "")) { MD.undo.push(JSON.stringify(mdItems())); MD.redo = []; } });
document.addEventListener("input", e => {
  const it = MD.sel && mdGet(MD.sel); if (!it || !e.target.closest(".msside")) return;
  const v = e.target.value, id = e.target.id;
  if (id === "mdname") it.name = v; else if (id === "mdnote") it.note = v; else if (id === "mdlayer") it.layer = v.trim();
  else if (id === "mdtext") it.text = v; else if (id === "mdnum") it.num = Math.max(0, parseInt(v, 10) || 0);
  else if (id === "mdrad") { const r = parseFloat(v); if (r > 0) it.r = mdUnits() === "mi" ? r * 1.609344 : r; }
  else if (id === "mdsym") { const c = v.trim().toUpperCase(); it.sym = /^[A-Z*-]{10,20}$/.test(c) ? c : ""; if (it.sym && !window.ms) msLoad().then(mdRender).catch(() => {}); }
  else return;
  msTouch(); mdRender();
});
document.addEventListener("change", e => {
  if (e.target.id === "mdleg" && MS.m) { MS.m.legend = e.target.checked; msTouch(); mdLegend(); return; }
  if (e.target.dataset && e.target.dataset.mdfill) { const it0 = MD.sel && mdGet(MD.sel); if (it0) mdDo(() => { it0.fill = e.target.value; }); return; }
  const it = MD.sel && mdGet(MD.sel), f = e.target.dataset && e.target.dataset.mdf; if (!it || !f) return;
  mdDo(() => { it[f] = e.target.type === "checkbox" ? e.target.checked : +e.target.value; });
});
document.addEventListener("keydown", e => {
  if (!MS.ml || !$("#v-maps.cur") || e.target.closest("input, textarea, select")) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); mdBack(e.shiftKey); return; }
  if (e.key === "Enter" && MD.draft) { mdFinish(); return; }
  if (e.key === "Escape") { if (MD.draft) { MD.draft = null; mdSync(); mdPanel(); } else if (MD.tool !== "select") mdToolSet("select"); else if (MD.sel) { MD.sel = null; mdSync(); mdPanel(); } return; }
  if (e.key.toLowerCase() === "v" && !e.ctrlKey && !e.metaKey && !e.altKey && MD.tool !== "select") { e.preventDefault(); mdToolSet("select"); return; }
  if ((e.key === "Delete" || e.key === "Backspace") && MD.sel) { e.preventDefault(); if ((mdGet(MD.sel) || {}).lock) { announce("Locked. Unlock it first."); return; } const id = MD.sel; mdDo(() => { MS.m.items = mdItems().filter(x => x.id !== id); MD.sel = null; }); return; }
});

// Arrow keys move what is selected (Shift: ten times as far), as the list's Alt+arrows do; taken before the map's own
// keys would pan it. Not from the side panel, a menu or the crop box, which use arrows themselves.
document.addEventListener("keydown", e => {
  if (!MS.ml || !MD.sel || MS.mode !== "locked" || !$("#v-maps.cur") || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.target.closest("input, textarea, select, .msside, [role=menu], [role=tablist], .mscrop, dialog")) return;
  const st = onArrow(e); if (!st) return;
  e.preventDefault(); e.stopPropagation(); onSay(MD_NAV.move(MD.sel, st[0], st[1]));
}, true);

// ---- symbols, flags and actors
document.addEventListener("change", e => {
  if (!e.target.closest || !e.target.closest(".msside")) return;
  const tm = e.target.dataset.mdmil, sm = e.target.dataset.mdsetmil, val = e.target.type === "checkbox" ? e.target.checked : e.target.value;
  if (tm) { MD.mil[tm] = val; mdPanel(); return; }
  const it = MD.sel && mdGet(MD.sel);
  if (sm && it && it.mil) { mdDo(() => { it.mil[sm] = val; if (sm === "actor") it.actor = val; it.sym = mdSidc(it.mil); it.color = MD_AFFCOL[mdAffOf(it.mil.actor)]; }); return; }
  const fs = e.target.dataset.mdfs; if (fs && it) { mdDo(() => { it[fs] = val; }); return; }
  const ak = e.target.dataset.mdact;
  if (ak) { const a = mdActors().find(x => x.id === ak); if (!a) return; a[e.target.dataset.k] = String(val).trim();
    // An actor's side moves every symbol of its force to that side.
    mdItems().filter(x => x.mil && x.mil.actor === a.id).forEach(x => { x.sym = mdSidc(x.mil); x.color = MD_AFFCOL[mdAffOf(a.id)]; });
    msTouch(); mdRender(); mdPanel(); }
});
document.addEventListener("input", e => {
  if (!e.target.closest || !e.target.closest(".msside")) return;
  const it = MD.sel && mdGet(MD.sel), id = e.target.id;
  if (id === "mdflagc") { MD.flagc = e.target.value.trim(); return; }
  if (!it) return;
  if (id === "mddesig") it.desig = e.target.value; else if (id === "mdhigher") it.higher = e.target.value;
  else if (id === "mdsetflag") { if (!FLAGS[e.target.value.trim()]) return; it.flag = e.target.value.trim(); if (!it.name || FLAGS[it.name]) it.name = it.flag; }
  else return;
  msTouch(); mdRender();
});
document.addEventListener("click", e => {
  if (!e.target.closest || !e.target.closest(".msside")) return;
  if (e.target.closest("#mdactadd")) { MS.m.actors = [...mdActors(), { id: "a" + Date.now().toString(36), name: `Force ${mdActors().length + 1}`, aff: mdActors().length ? "H" : "F", flag: "" }]; msTouch(); mdPanel(); return; }
  const x = e.target.closest("[data-mdactx]");
  if (x) { const id = x.dataset.mdactx, used = mdItems().filter(i => i.mil && i.mil.actor === id).length;
    if (used && !confirm(`${used} symbol${used === 1 ? "" : "s"} belong to this force. They become Unknown. Take it out?`)) return;
    MS.m.actors = mdActors().filter(a => a.id !== id);
    mdItems().filter(i => i.mil && i.mil.actor === id).forEach(i => { i.mil.actor = "U"; i.actor = "U"; i.sym = mdSidc(i.mil); i.color = MD_AFFCOL.U; });
    if (MD.mil.actor === id) MD.mil.actor = "U"; msTouch(); mdRender(); mdPanel(); }
});

// ---- satellite patch: the area outlined shows EOX's Sentinel-2 cloudless imagery (2024, CC BY-NC-SA), its tiles read by
// this device (their size shown first), joined, cut to the outline and kept with the map as a picture, so it prints
// and can be drawn over like any part of the map. It stays where it was taken: moving it would put the wrong ground there.
const MD_EOX = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg";
const mdWorld = (lon, lat, z) => { const s = 256 * 2 ** z, r = Math.PI / 180; return [(lon + 180) / 360 * s, (1 - Math.log(Math.tan(lat * r) + 1 / Math.cos(lat * r)) / Math.PI) / 2 * s]; };
const mdUnworld = (x, y, z) => { const s = 256 * 2 ** z; return [x / s * 360 - 180, Math.atan(Math.sinh(Math.PI * (1 - 2 * y / s))) * 180 / Math.PI]; };
async function mdSatPatch(ring) {
  const lons = ring.map(p => p[0]), lats = ring.map(p => p[1]), w = Math.min(...lons), e = Math.max(...lons), s = Math.min(...lats), n = Math.max(...lats);
  // The closest zoom (up to EOX's 15) at which the patch is no more than 1,400 pixels across.
  let z = 15; while (z > 1) { const a = mdWorld(w, n, z), b = mdWorld(e, s, z); if (Math.max(b[0] - a[0], b[1] - a[1]) <= 1400) break; z--; }
  const a = mdWorld(w, n, z), b = mdWorld(e, s, z), tx0 = Math.floor(a[0] / 256), ty0 = Math.floor(a[1] / 256), tx1 = Math.floor(b[0] / 256), ty1 = Math.floor(b[1] / 256);
  const tiles = (tx1 - tx0 + 1) * (ty1 - ty0 + 1), kb = tiles * 28;
  if (!confirm(`Satellite patch: ${tiles} imagery tile${tiles === 1 ? "" : "s"} from EOX, about ${kb < 1024 ? kb + " KB" : (kb / 1024).toFixed(1) + " MB"}.`)) { MD.draft = null; mdSync(); return; }
  if (!MS.m.id) { await msSave(); if (!MS.m.id) return; }
  toast("Reading the imagery…");
  const W = Math.ceil(b[0] - a[0]), H = Math.ceil(b[1] - a[1]), c = document.createElement("canvas"); c.width = Math.max(1, W); c.height = Math.max(1, H); const g = c.getContext("2d");
  g.beginPath(); ring.forEach((p, i) => { const q = mdWorld(p[0], p[1], z); g[i ? "lineTo" : "moveTo"](q[0] - a[0], q[1] - a[1]); }); g.closePath(); g.clip();
  const jobs = [];
  for (let ty = ty0; ty <= ty1; ty++) for (let tx = tx0; tx <= tx1; tx++) jobs.push(new Promise(ok => { const im = new Image(); im.crossOrigin = "anonymous";
    im.onload = () => { g.drawImage(im, tx * 256 - a[0], ty * 256 - a[1]); ok(true); }; im.onerror = () => ok(false); im.src = mzTileUrl(MD_EOX.replace("{z}", z).replace("{x}", tx).replace("{y}", ty), true); }));
  const got = await Promise.all(jobs);
  if (!got.some(Boolean)) { toast("EOX's imagery did not come (is the internet there?)"); return; }
  let url; try { url = c.toDataURL("image/webp", .85); if (!url.startsWith("data:image/webp")) url = c.toDataURL("image/png"); } catch (_) { toast("The imagery could not be kept"); return; }
  let r; try { r = await post("/api/maps/picup", { map: MS.m.id, data: url }); } catch (err) { toast(err.message); return; }
  const nw = mdUnworld(a[0], a[1], z), se = mdUnworld(a[0] + W, a[1] + H, z);
  mdAdd({ t: "pic", sat: true, f: r.f, ar: W / H, ring, c: [[nw[0], nw[1]], [se[0], nw[1]], [se[0], se[1]], [nw[0], se[1]]], name: "Satellite" });
  if (got.some(x => !x)) toast("Some of the imagery did not come; that part is blank");
}

document.addEventListener("change", e => {
  const f = e.target.dataset && e.target.dataset.mdfront, it = MD.sel && mdGet(MD.sel); if (!f || !it) return;
  mdDo(() => { it.actor = e.target.value; it.color = MD_AFFCOL[mdAffOf(it.actor)]; it.name = `${mdForceName(it.actor)} front`; });
});

// ---- the object navigator (objnav.js): every mark as a list, its place as numbers, its points as a table, moved,
// sized, reordered, locked and deleted by keyboard or touch; the whole map described in words.
const mdPts = it => !it || !it.c ? [] : Array.isArray(it.c[0]) ? it.c : [it.c];
const mdVertKinds = it => ["line", "area", "nogo", "front", "arrow"].includes(it.t);
function mdWhere(it) {
  const c = mdPts(it); if (!c.length) return "";
  if (it.t === "circle") return `${onLL(c[0][1], c[0][0])}, radius ${mdDist(it.r || 0)}`;
  if (it.t === "pic") { const m = c.reduce((a, p) => [a[0] + p[0] / c.length, a[1] + p[1] / c.length], [0, 0]); return `centred ${onLL(m[1], m[0])}`; }
  if (c.length === 1) return onLL(c[0][1], c[0][0]);
  if (it.t === "area" || it.t === "nogo") return `${onPlural(c.length, "point")}, ${mdArea(mdAreaKm2(c))}`;
  return `${onPlural(c.length, "point")}, ${mdDist(mdLen(c))}, from ${onLL(c[0][1], c[0][0])}`;
}
// A point moved by dx, dy screen pixels as the map shows now (so a shape keeps its look), or by degrees when no map.
function mdNudge(c, dx, dy) {
  const ml = MS.ml;
  if (ml && ml.project) { const p = ml.project(c), q = ml.unproject([p.x + dx, p.y + dy]); return [+q.lng.toFixed(6), +q.lat.toFixed(6)]; }
  return [+(c[0] + dx * .001).toFixed(6), +(c[1] - dy * .001).toFixed(6)];
}
// Points scaled about their middle by k, on screen.
function mdScale(c, k, about) {
  const ml = MS.ml; if (!ml || !ml.project) return c;
  const P = c.map(p => ml.project(p)), m = about ? ml.project(about) : { x: P.reduce((a, p) => a + p.x, 0) / P.length, y: P.reduce((a, p) => a + p.y, 0) / P.length };
  return P.map(p => { const q = ml.unproject([m.x + (p.x - m.x) * k, m.y + (p.y - m.y) * k]); return [+q.lng.toFixed(6), +q.lat.toFixed(6)]; });
}
const MD_TEXT_SIZES = [12, 16, 22, 30];
const MD_NAV = {
  title: "On this map", noun: "this map", empty: "Nothing drawn yet.",
  list() {
    // Grouped by layer, and what belongs to a force on this map (its symbols, its front line) under that force.
    const xs = mdItems(), layers = [...new Set(xs.map(x => x.layer).filter(Boolean))], force = x => !x.layer && x.actor && mdActors().some(a => a.id === x.actor) ? x.actor : "";
    const forces = [...new Set(xs.map(force).filter(Boolean))];
    return [...layers.map(l => ({ id: "layer:" + l, kind: "Layer", name: l, fixed: true, where: "" })),
      ...forces.map(a => ({ id: "force:" + a, kind: "Force", name: mdForceName(a), fixed: true, where: "" })),
      ...xs.map(x => ({ id: x.id, kind: mdKind(x), name: mdLabel(x), where: mdWhere(x), locked: !!x.lock, parent: x.layer ? "layer:" + x.layer : force(x) ? "force:" + force(x) : "",
        sizable: !(x.t === "marker" || (x.t === "pic" && x.sat)), minPts: x.t === "area" || x.t === "nogo" ? 3 : 2 }))];
  },
  summary: xs => { const own = xs.filter(x => !x.fixed); return own.length ? onCount(own) : "nothing yet"; },
  sel: () => MD.sel || "",
  select(id) { if (id.startsWith("layer:") || id.startsWith("force:")) return; MD.sel = id; MD.tool = "select"; mdSync(); },
  redraw: () => mdPanel(),
  move(id, dx, dy) {
    const it = mdGet(id); if (!it) return ""; if (it.lock) return `${mdLabel(it)} is locked`;
    if (it.t === "pic" && it.sat) return "A satellite patch stays where it was taken";
    const k = 4; mdDo(() => { it.c = Array.isArray(it.c[0]) ? it.c.map(p => mdNudge(p, dx * k, dy * k)) : mdNudge(it.c, dx * k, dy * k); if (it.t === "pic" && it.ring) delete it.ring; });
    return `Moved ${onDir(dx, dy)}: ${mdWhere(it)}`;
  },
  size(id, n) {
    const it = mdGet(id); if (!it) return ""; const up = n > 0, k = Math.abs(n) > 1 ? (up ? 1.5 : 1 / 1.5) : (up ? 1.1 : 1 / 1.1);
    if (it.t === "marker" || (it.t === "pic" && it.sat)) return "This mark has no size to change";
    mdDo(() => {
      if (it.t === "circle") it.r = Math.max(.001, it.r * k);
      else if (it.t === "text") { const i = MD_TEXT_SIZES.indexOf(it.size || 16); it.size = MD_TEXT_SIZES[Math.max(0, Math.min(3, (i < 0 ? 1 : i) + (up ? 1 : -1)))]; }
      else if (it.t === "pic") it.c = mdScale(it.c, k, it.c[0]);
      else { it.c = mdScale(it.c, k); delete it.elev; }
    });
    return it.t === "text" ? `Text size ${it.size}` : `${up ? "Bigger" : "Smaller"}: ${mdWhere(it)}`;
  },
  order(id, how) {
    const xs = mdItems(), i = xs.findIndex(x => x.id === id); if (i < 0) return "";
    mdDo(() => { MS.m.items = onReorder(xs, i, how); });
    const j = mdItems().findIndex(x => x.id === id); return `${{ up: "Forward", down: "Back", front: "To the front", back: "To the back" }[how]}: ${j + 1} of ${xs.length}`;
  },
  lock(id, on) { const it = mdGet(id); if (!it) return ""; mdDo(() => { if (on) it.lock = true; else delete it.lock; }); return `${mdLabel(it)} ${on ? "locked" : "unlocked"}`; },
  dup(id) { const it = mdGet(id); if (!it || (it.t === "pic" && it.sat)) return "";
    const c = JSON.parse(JSON.stringify(it)); delete c.lock; c.c = Array.isArray(c.c[0]) ? c.c.map(p => mdNudge(p, 12, 12)) : mdNudge(c.c, 12, 12); delete c.ring;
    mdAdd(c); return `Duplicated ${mdLabel(it)}`; },
  remove(id) { const it = mdGet(id); if (!it) return ""; if (it.lock) return `${mdLabel(it)} is locked`;
    mdDo(() => { MS.m.items = mdItems().filter(x => x.id !== id); MD.sel = null; }); return `Deleted ${mdLabel(it)}. Undo brings it back.`; },
  fields(id) {
    const it = mdGet(id); if (!it || mdVertKinds(it)) return [];
    const c = mdPts(it)[0]; if (!c) return [];
    const F = [{ k: "lat", label: it.t === "pic" ? "Top left latitude" : it.t === "circle" ? "Centre latitude" : "Latitude", v: +c[1].toFixed(6), min: -85, max: 85 },
      { k: "lon", label: it.t === "pic" ? "Top left longitude" : it.t === "circle" ? "Centre longitude" : "Longitude", v: +c[0].toFixed(6), min: -180, max: 180 }];
    if (it.t === "circle") F.push({ k: "r", label: "Radius", unit: mdUnits(), v: +(mdUnits() === "mi" ? it.r / 1.609344 : it.r).toFixed(3), min: 0 });
    if (it.t === "pic" && it.sat) return [];
    return F;
  },
  set(id, k, v) {
    const it = mdGet(id); if (!it || v == null) return "";
    if (k === "r") { if (!(v > 0)) return "A radius is more than nothing"; mdDo(() => { it.r = mdUnits() === "mi" ? v * 1.609344 : v; }); return `Radius ${mdDist(it.r)}`; }
    if (k === "lat" && (v < -85 || v > 85)) return "Latitude runs from 85 south to 85 north";
    if (k === "lon" && (v < -180 || v > 180)) return "Longitude runs from 180 west to 180 east";
    const c = mdPts(it)[0], d = k === "lat" ? [0, v - c[1]] : [v - c[0], 0];
    mdDo(() => { const sh = p => [+(p[0] + d[0]).toFixed(6), +(p[1] + d[1]).toFixed(6)]; it.c = Array.isArray(it.c[0]) ? it.c.map(sh) : sh(it.c); });
    return `Now at ${mdWhere(it)}`;
  },
  verts(id) { const it = mdGet(id); return it && mdVertKinds(it) ? mdPts(it) : null; },
  setVert(id, i, ax, v) {
    const it = mdGet(id); if (!it || !it.c[i]) return "";
    if (ax === 1 && (v < -85 || v > 85)) return "Latitude runs from 85 south to 85 north";
    if (ax === 0 && (v < -180 || v > 180)) return "Longitude runs from 180 west to 180 east";
    mdDo(() => { it.c[i] = ax === 1 ? [it.c[i][0], v] : [v, it.c[i][1]]; delete it.elev; if (it.rect) delete it.rect; });
    return `Point ${i + 1} at ${onLL(it.c[i][1], it.c[i][0])}`;
  },
  addVert(id, i) {
    const it = mdGet(id); if (!it || !it.c[i]) return "";
    const a = it.c[i], b = it.c[i + 1] || ((it.t === "area" || it.t === "nogo") ? it.c[0] : null);
    const p = b ? [+((a[0] + b[0]) / 2).toFixed(6), +((a[1] + b[1]) / 2).toFixed(6)] : mdNudge(a, 30, 0);
    mdDo(() => { it.c.splice(i + 1, 0, p); delete it.elev; if (it.rect) delete it.rect; });
    return `Point ${i + 2} added at ${onLL(p[1], p[0])}`;
  },
  delVert(id, i) {
    const it = mdGet(id); if (!it) return ""; const min = it.t === "area" || it.t === "nogo" ? 3 : 2;
    if (it.c.length <= min) return `A ${mdKind(it).toLowerCase()} needs ${min} points`;
    mdDo(() => { it.c.splice(i, 1); delete it.elev; if (it.rect) delete it.rect; }); return `Point ${i + 1} taken out`;
  },
  describe() { return mdDescribe(); },
};
function mdNav(P) { P = document.getElementById("mslayers") || P; let h = P.querySelector("#mdnav"); if (!h) { h = document.createElement("div"); h.id = "mdnav"; P.appendChild(h); } onPanel(h, "map", MD_NAV); }
// The whole map in words, in order: its area, its forces, then each layer's marks with where they are and who added them.
function mdDescribe() {
  const m = MS.m || {}, xs = mdItems(), cr = m.crop;
  const area = cr ? `The map covers ${onLL(cr[3], cr[0])} to ${onLL(cr[1], cr[2])}, about ${mdDist(mdKm([cr[0], (cr[1] + cr[3]) / 2], [cr[2], (cr[1] + cr[3]) / 2]))} across.` : "No area picked yet.";
  const acts = mdActors().length ? ` Forces: ${mdActors().map(a => `${a.name} (${MD_AFF[a.aff].toLowerCase()})`).join(", ")}.` : "";
  if (!xs.length) return `<p>${esc(area + acts)} Nothing is drawn on it.</p>`;
  const groups = new Map(); xs.forEach(x => { const g = x.layer || ""; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(x); });
  const line = x => { const bits = [mdKind(x), mdWhere(x), x.note ? "note: " + x.note.slice(0, 200) : "", x.lock ? "locked" : "", onProv(x.prov)].filter(Boolean);
    return `<li><b>${esc(mdLabel(x))}</b>${bits.length ? ": " + esc(bits.join("; ")) : ""}</li>`; };
  return `<p>${esc(`${area}${acts} ${onPlural(xs.length, "mark")}: ${onCount(xs.map(x => ({ kind: mdKind(x) })))}.`)}</p>`
    + [...groups.entries()].map(([g, ys]) => `${g ? `<h5>Layer ${esc(g)}</h5>` : groups.size > 1 ? "<h5>Not in a layer</h5>" : ""}<ol>${ys.map(line).join("")}</ol>`).join("");
}
