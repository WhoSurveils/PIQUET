/* ================= Maps: print, picture, GPX, KML and ATAK =================
   Print (PDF) and Picture (PNG) draw the map again off screen at 300 dots an inch for the paper picked, with a white
   margin of a quarter inch all round so printing and laminating never cut into it: a title band (title, date, units
   and grid), the map in a frame with its north arrow and legend, and a foot band with the scale bar and every source's
   credit. GPX and KML carry the markers, lines, areas and circles for phone GPS apps and handheld GPS, and the ATAK data
   package every item as Cursor-on-Target for ATAK. */
const MX_DPI = 300, MX_PAPER = { "letter-p": [8.5, 11], "letter-l": [11, 8.5], "a4-p": [8.27, 11.69], "a4-l": [11.69, 8.27], "screen": [13.333, 7.5] };
// Each base map's credit, as its maker asks it to be given (the style's own lines come only once its tiles are asked for).
const MX_CREDIT = { street: "OpenFreeMap, © OpenMapTiles, data © OpenStreetMap contributors", dark: "OpenFreeMap, © OpenMapTiles, data © OpenStreetMap contributors",
  night: "OpenFreeMap, © OpenMapTiles, data © OpenStreetMap contributors", topo: "© OpenStreetMap contributors, SRTM; map style © OpenTopoMap (CC BY-SA)",
  sat: "EOxCloudless 2024 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024), CC BY-NC-SA 4.0; OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors" };
const MX_INK = "#111", MX_FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, Arial, sans-serif";

function mxSave(blob, name) { const a = document.createElement("a"), u = URL.createObjectURL(blob); a.href = u; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000); }
const mxName = ext => (((MS.m && MS.m.title) || "map").replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-").slice(0, 60) || "map") + "." + ext;

// The map drawn again off screen at print resolution: its base, grid, pictures and drawings, framed on the crop.
async function mxRender(wpx, hpx, base) {
  const lib = await mzLoadLib(), ratio = MX_DPI / 96;
  const box = document.createElement("div"); box.style.cssText = `position:fixed;left:-20000px;top:0;width:${wpx / ratio}px;height:${hpx / ratio}px;`;
  document.body.appendChild(box);
  let style; try { style = await mzStyle(base, true, MS.m.colors); } catch (_) { style = MZ_STYLE; }
  const [w, s, e, n] = MS.m.crop;
  const ml = new lib.Map({ container: box, style, bounds: [[w, s], [e, n]], fitBoundsOptions: { padding: 0 }, pixelRatio: ratio, interactive: false, attributionControl: false,
    fadeDuration: 0, canvasContextAttributes: { preserveDrawingBuffer: true, antialias: true }, transformRequest: mzTx });
  ml.on("styleimagemissing", ev => { const im = mdIconImage(ev.id); if (im && !ml.hasImage(ev.id)) ml.addImage(ev.id, im.img, { pixelRatio: im.ratio, ...(im.opts || {}) }); });
  try {
    await new Promise((ok, no) => { const t = setTimeout(() => no(new Error("The map's tiles took too long (is the internet there?)")), 60000); ml.once("load", () => { clearTimeout(t); ok(); }); ml.on("error", ev => { if (!ml.loaded()) { clearTimeout(t); no(new Error(String(ev.error && ev.error.message || "the map could not load"))); } }); });
    if (mdAll().some(x => x.sym)) { try { await msLoad(); } catch (_) {} }
    await mdFlagsReady(ml); mdRender(ml, true); await msGridDraw(ml, true);
    await new Promise(ok => { const t = setTimeout(ok, 45000); ml.once("idle", () => { clearTimeout(t); ok(); }); });
    const c = ml.getCanvas(), out = document.createElement("canvas"); out.width = c.width; out.height = c.height; out.getContext("2d").drawImage(c, 0, 0);
    // Kilometres across 100 CSS pixels at the middle, for the scale bar; and every source's credit.
    const y = hpx / ratio / 2, a = ml.unproject([0, y]), b = ml.unproject([100, y]);
    const km100 = mdKm([a.lng, a.lat], [b.lng, b.lat]);
    const credits = [...new Set([MX_CREDIT[base] || MX_CREDIT.street, ...Object.values(ml.getStyle().sources || {}).map(src => String(src.attribution || "").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim()).filter(Boolean)])];
    return { canvas: out, kmPerPx: km100 / (100 * ratio), credits };
  } finally { ml.remove(); box.remove(); }
}
function mxWrap(g, text, maxW) { const words = String(text).split(" "), lines = []; let cur = "";
  for (const w of words) { const t = cur ? cur + " " + w : w; if (g.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t; }
  if (cur) lines.push(cur); return lines; }
// The whole page: margin, title band, framed map, north arrow, legend, foot band with scale and credits.
async function mxPage(baseOverride) {
  const m = MS.m, [pw, ph] = MX_PAPER[m.paper] || MX_PAPER["letter-l"], W = Math.round(pw * MX_DPI), H = Math.round(ph * MX_DPI), M = Math.round(.25 * MX_DPI);
  const head = Math.round(.42 * MX_DPI), foot = Math.round(.5 * MX_DPI), mw = W - 2 * M, mh = H - 2 * M - head - foot;
  const R = await mxRender(mw, mh, baseOverride || m.base);
  const c = document.createElement("canvas"); c.width = W; c.height = H; const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, W, H);
  // Title band.
  g.fillStyle = MX_INK; g.textBaseline = "alphabetic";
  g.font = `700 54px ${MX_FONT}`; g.fillText((m.title || "Untitled map").slice(0, 90), M, M + 62);
  const units = { mi: "Miles", km: "Kilometres", mgrs: "MGRS" }[m.units || "mi"];
  const grid = !m.grid ? "no grid" : m.units === "mgrs" ? `MGRS grid ${m.grid >= 1000 ? m.grid / 1000 + " km" : m.grid + " m"}` : `grid squares ${m.grid} ${m.units === "km" ? "km" : "mi"}`;
  g.font = `500 30px ${MX_FONT}`; g.textAlign = "right";
  g.fillText(`${new Date().toLocaleDateString([], { year: "numeric", month: "long", day: "numeric" })} · ${units} · ${grid}`, W - M, M + 58);
  if (m.note) { g.font = `400 26px ${MX_FONT}`; g.textAlign = "left"; g.fillText(String(m.note).replace(/\s+/g, " ").slice(0, 160), M, M + head - 14); }
  g.textAlign = "left";
  // The map, framed.
  const mx = M, my = M + head; g.drawImage(R.canvas, mx, my, mw, mh);
  g.lineWidth = 6; g.strokeStyle = MX_INK; g.strokeRect(mx, my, mw, mh);
  // North arrow, top right inside the frame.
  const nx = mx + mw - 70, ny = my + 40;
  g.save(); g.translate(nx, ny); g.beginPath(); g.moveTo(0, 0); g.lineTo(28, 80); g.lineTo(0, 62); g.lineTo(-28, 80); g.closePath();
  g.fillStyle = MX_INK; g.strokeStyle = "#fff"; g.lineWidth = 6; g.stroke(); g.fill();
  g.font = `800 34px ${MX_FONT}`; g.textAlign = "center"; g.lineWidth = 8; g.strokeText("N", 0, 118); g.fillText("N", 0, 118); g.restore(); g.textAlign = "left";
  // Legend, bottom right inside the frame.
  if (m.legend !== false && mdAll().length) mxLegend(g, mx + mw - 20, my + mh - 20, Math.min(mw * .4, 900));
  // Foot band: scale bar left, credits right.
  const mi = (m.units || "mi") === "mi", perPx = mi ? R.kmPerPx / 1.609344 : R.kmPerPx, want = perPx * mw / 5;
  const nice = [.01, .02, .05, .1, .2, .25, .5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].reduce((p, x) => Math.abs(x - want) < Math.abs(p - want) ? x : p);
  const bar = nice / perPx, by = H - M - foot + 40, bx = M;
  g.fillStyle = MX_INK; for (let i = 0; i < 4; i++) { if (i % 2 === 0) g.fillRect(bx + bar * i / 4, by, bar / 4, 18); }
  g.lineWidth = 4; g.strokeStyle = MX_INK; g.strokeRect(bx, by, bar, 18);
  g.font = `600 28px ${MX_FONT}`; g.fillText("0", bx - 6, by + 52);
  const lab = mi ? (nice < .25 ? `${Math.round(nice * 5280).toLocaleString()} ft` : `${nice} mi`) : (nice < 1 ? `${Math.round(nice * 1000)} m` : `${nice} km`);
  g.textAlign = "center"; g.fillText(lab, bx + bar, by + 52); g.textAlign = "left";
  const cred = ["Map: " + R.credits.join("; "), mdAll().some(x => x.elev) ? "Elevation: OpenTopoData (SRTM, ASTER)" : "", mdAll().some(x => x.sat) ? "Satellite patches: EOxCloudless 2024 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024), CC BY-NC-SA 4.0" : "", "Made with Piquet"].filter(Boolean).join(" · ");
  g.font = `400 22px ${MX_FONT}`; g.fillStyle = "#333"; const cw = W - M - (bx + bar + 160);
  mxWrap(g, cred, cw).slice(0, 3).forEach((l, i) => { g.textAlign = "right"; g.fillText(l, W - M, by + 4 + i * 28); }); g.textAlign = "left";
  return { canvas: c, pw, ph };
}
function mxLegend(g, right, bottom, maxW) {
  const by = mdLegendRows(), rows = [];
  Object.entries(by).forEach(([grp, rs]) => { if (grp) rows.push({ grp }); rs.forEach(r => rows.push({ r })); });
  const lh = 40, pad = 18; g.font = `500 26px ${MX_FONT}`;
  const textW = Math.min(maxW - 80, Math.max(160, ...rows.map(x => g.measureText(x.grp || mdLegText(x.r)).width)));
  const fit = Math.max(1, Math.floor((bottom - 200) / lh)), shown = rows.slice(0, Math.min(rows.length, 24, fit));
  const w = textW + 80 + pad * 2, h = (shown.length + 1) * lh + pad * 2, x = right - w, y = bottom - h;
  g.fillStyle = "rgba(255,255,255,.95)"; g.fillRect(x, y, w, h); g.lineWidth = 3; g.strokeStyle = MX_INK; g.strokeRect(x, y, w, h);
  g.fillStyle = MX_INK; g.font = `700 28px ${MX_FONT}`; g.fillText("Legend", x + pad, y + pad + 28);
  shown.forEach((row, i) => { const ry = y + pad + (i + 1) * lh + 28;
    if (row.grp) { g.font = `700 24px ${MX_FONT}`; g.fillStyle = MX_INK; g.fillText(row.grp, x + pad, ry); return; }
    const it = row.r.x;
    if (it.t === "marker") { const im = mdIconImage(mdIconId(it)); if (im) { const t = document.createElement("canvas");
        if (im.img instanceof ImageData) { t.width = im.img.width; t.height = im.img.height; t.getContext("2d").putImageData(im.img, 0, 0); } else { t.width = im.img.width; t.height = im.img.height; t.getContext("2d").drawImage(im.img, 0, 0); }
        const k = Math.min(44 / t.width, 36 / t.height); g.drawImage(t, x + pad + (44 - t.width * k) / 2, ry - 30 + (36 - t.height * k) / 2, t.width * k, t.height * k); } }
    else if (it.t === "line" || it.t === "front" || it.t === "arrow") { g.strokeStyle = it.t === "front" ? MD_AFFCOL[mdAffOf(it.actor || "U")] : it.color || "#888"; g.lineWidth = it.t === "front" ? 10 : 7; g.setLineDash(it.dash ? [12, 8] : []); g.beginPath(); g.moveTo(x + pad, ry - 10); g.lineTo(x + pad + 44, ry - 10); g.stroke(); g.setLineDash([]); }
    else if (it.t === "text") { g.fillStyle = it.color || MX_INK; g.font = `800 30px ${MX_FONT}`; g.fillText("Aa", x + pad, ry); }
    else { g.fillStyle = it.color || "#888"; g.globalAlpha = .35; g.fillRect(x + pad, ry - 26, 44, 26); g.globalAlpha = 1; g.strokeStyle = it.color || "#888"; g.lineWidth = 4; g.strokeRect(x + pad, ry - 26, 44, 26); }
    g.fillStyle = MX_INK; g.font = `500 26px ${MX_FONT}`; g.fillText(mdLegText(row.r).slice(0, 60), x + pad + 64, ry); });
  if (rows.length > shown.length) { g.font = `400 22px ${MX_FONT}`; g.fillText(`and ${rows.length - shown.length} more`, x + pad, y + h - 8); }
}
// A PDF of one page holding the page as a JPEG, at the paper's size (written here: no library needed).
async function mxPdf(canvas, pw, ph) { return mxPdfPages([{ jpg: await mxJpg(canvas), w: canvas.width, h: canvas.height, pw, ph }]); }
async function mxJpg(canvas) { return new Uint8Array(await (await new Promise(ok => canvas.toBlob(ok, "image/jpeg", .9))).arrayBuffer()); }
// A PDF of pages, each one JPEG at its paper's size (a book's index and its pages).
function mxPdfPages(pages, title) {
  const enc = new TextEncoder(), parts = [], offs = [], N = pages.length;
  let len = 0; const put = x => { const b = typeof x === "string" ? enc.encode(x) : x; parts.push(b); len += b.length; };
  const obj = (i, body) => { offs[i] = len; put(`${i} 0 obj\n`); body(); put("\nendobj\n"); };
  // Objects: 1 catalog, 2 pages, 3 info, then for each page: page, image, contents.
  put("%PDF-1.4\n%\xE2\xE3\xCF\xD3\n");
  obj(1, () => put("<< /Type /Catalog /Pages 2 0 R >>"));
  obj(2, () => put(`<< /Type /Pages /Kids [${pages.map((_, i) => `${4 + i * 3} 0 R`).join(" ")}] /Count ${N} >>`));
  obj(3, () => put(`<< /Title (${String(title || (MS.m && MS.m.title) || "Map").replace(/[()\\]/g, "").slice(0, 100)}) /Producer (Piquet) >>`));
  pages.forEach((p, i) => { const o = 4 + i * 3, W = (p.pw * 72).toFixed(2), H = (p.ph * 72).toFixed(2), cs = `q ${W} 0 0 ${H} 0 0 cm /Im0 Do Q`;
    obj(o, () => put(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /XObject << /Im0 ${o + 1} 0 R >> >> /Contents ${o + 2} 0 R >>`));
    obj(o + 1, () => { put(`<< /Type /XObject /Subtype /Image /Width ${p.w} /Height ${p.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${p.jpg.length} >>\nstream\n`); put(p.jpg); put("\nendstream"); });
    obj(o + 2, () => put(`<< /Length ${cs.length} >>\nstream\n${cs}\nendstream`)); });
  const n_ = 4 + N * 3, xref = len;
  put(`xref\n0 ${n_}\n0000000000 65535 f \n${Array.from({ length: n_ - 1 }, (_, i) => String(offs[i + 1]).padStart(10, "0") + " 00000 n \n").join("")}`);
  put(`trailer\n<< /Size ${n_} /Root 1 0 R /Info 3 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
  return new Blob(parts, { type: "application/pdf" });
}
// ---- a whole book: the index (the book itself, its pages outlined) and then each page, each drawn as it prints.
// fn(map, page) for each; the editor's own map comes back as it was after.
async function mxBookEach(fn, base, render = true) {
  const keep = { m: MS.m, inh: MS.inherit, book: MS.book };
  if (MS.dirty) await msSave();
  const root = MS.m.parent ? await api(`/api/maps/get?id=${encodeURIComponent(MS.m.parent)}`) : MS.m;
  const B = await api(`/api/maps/book?id=${encodeURIComponent(root.id)}`);
  const list = [root]; for (const p of B.pages) list.push(await api(`/api/maps/get?id=${encodeURIComponent(p.id)}`));
  try { for (let i = 0; i < list.length; i++) { toast(`Book: page ${i + 1} of ${list.length}…`);
      MS.m = list[i]; MS.inherit = i ? (root.items || []) : []; MS.book = i ? { ...B, items: root.items } : B;
      await fn(list[i], render ? await mxPage(base || (MS.m.base === "dark" || MS.m.base === "night" ? "street" : MS.m.base)) : null, i); } }
  finally { MS.m = keep.m; MS.inherit = keep.inh; MS.book = keep.book; }
  return { root, list };
}
async function mxBookPdf() { const pages = [];
  const { root } = await mxBookEach(async (m, P) => { pages.push({ jpg: await mxJpg(P.canvas), w: P.canvas.width, h: P.canvas.height, pw: P.pw, ph: P.ph }); });
  return mxPdfPages(pages, `${root.title || "Map"} (book)`); }
async function mxBookAtak() { const all = [];
  const { root } = await mxBookEach(async (m, P, i) => { all.push(...(m.items || []).map(x => ({ ...x, id: (i ? m.id + "-" : "") + x.id }))); }, null, false);
  const keep = MS.m; MS.m = { ...root, items: all }; MS.inherit = []; try { return mxAtak(); } finally { MS.m = keep; } }
async function mxPrint(kind) {
  const m = MS.m; if (!m || !m.crop || MS.mode !== "locked") { toast("Pick the area first"); return; }
  let base = m.base;
  if ((base === "dark" || base === "night") && confirm("Dark and Night print mostly black ink, which smears and darkens under lamination. Print on the Street base instead?")) base = "street";
  const b = $("#msexp"); if (b) b.disabled = true; toast(kind === "pdf" ? "Making the print…" : "Making the picture…");
  try { const P = await mxPage(base);
    if (kind === "png") mxSave(await new Promise(ok => P.canvas.toBlob(ok, "image/png")), mxName("png"));
    else mxSave(await mxPdf(P.canvas, P.pw, P.ph), mxName("pdf"));
  } catch (e) { toast(`The print could not be made: ${String(e.message || e).slice(0, 140)}`); }
  finally { if (b) b.disabled = false; }
}

// ---- GPX and KML: markers as waypoints, lines as tracks, areas and circles as closed shapes, by layer.
const mxX = s => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const mxShape = it => it.t === "circle" ? mdRing(it.c, it.r) : it.t === "area" || it.t === "nogo" ? [...it.c, it.c[0]] : it.c;
function mxGpx() {
  const its = mdAll(), name = it => it.name || (it.t === "text" ? it.text : "") || mdKind(it);
  const wpt = its.filter(x => x.t === "marker" || x.t === "text").map(it => `  <wpt lat="${it.c[1].toFixed(6)}" lon="${it.c[0].toFixed(6)}"><name>${mxX(name(it))}</name>${it.note ? `<desc>${mxX(it.note)}</desc>` : ""}<sym>${mxX(it.t === "marker" ? mdKind(it) : "Text")}</sym>${it.layer ? `<type>${mxX(it.layer)}</type>` : ""}</wpt>`);
  const trk = its.filter(x => ["line", "area", "circle", "nogo", "arrow", "front"].includes(x.t)).map(it => { const E = it.elev, pts = mxShape(it);
    return `  <trk><name>${mxX(name(it))}</name>${it.note ? `<desc>${mxX(it.note)}</desc>` : ""}${it.layer ? `<type>${mxX(it.layer)}</type>` : ""}<trkseg>${pts.map(p => `<trkpt lat="${p[1].toFixed(6)}" lon="${p[0].toFixed(6)}"/>`).join("")}</trkseg></trk>`; });
  return `<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Piquet" xmlns="http://www.topografix.com/GPX/1/1">\n  <metadata><name>${mxX(MS.m.title)}</name><time>${new Date().toISOString()}</time></metadata>\n${wpt.join("\n")}\n${trk.join("\n")}\n</gpx>\n`;
}
function mxKml() {
  const kc = (hex, a) => { const h = String(hex || "#D0312D").replace("#", "").padEnd(6, "0"); return a + h.slice(4, 6) + h.slice(2, 4) + h.slice(0, 2); };
  const co = pts => pts.map(p => `${p[0].toFixed(6)},${p[1].toFixed(6)},0`).join(" ");
  const pm = it => { const nm = it.name || (it.t === "text" ? it.text : "") || mdKind(it), st = `<Style><LineStyle><color>${kc(it.color, "ff")}</color><width>${it.w || 3}</width></LineStyle><PolyStyle><color>${kc(it.color, "55")}</color></PolyStyle><IconStyle><color>${kc(it.color, "ff")}</color></IconStyle></Style>`;
    const geo = it.t === "marker" || it.t === "text" ? `<Point><coordinates>${co([it.c])}</coordinates></Point>`
      : it.t === "line" || it.t === "arrow" || it.t === "front" ? `<LineString><tessellate>1</tessellate><coordinates>${co(it.c)}</coordinates></LineString>`
      : `<Polygon><outerBoundaryIs><LinearRing><coordinates>${co(mxShape(it))}</coordinates></LinearRing></outerBoundaryIs></Polygon>`;
    return `<Placemark><name>${mxX(nm)}</name>${it.note ? `<description>${mxX(it.note)}</description>` : ""}${st}${geo}</Placemark>`; };
  const by = {}; mdAll().filter(x => x.t !== "pic").forEach(x => { (by[x.layer || ""] = by[x.layer || ""] || []).push(x); });
  return `<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>${mxX(MS.m.title)}</name>\n${Object.entries(by).map(([g, xs]) => g ? `<Folder><name>${mxX(g)}</name>${xs.map(pm).join("")}</Folder>` : xs.map(pm).join("")).join("\n")}\n</Document></kml>\n`;
}
// ---- ATAK: a data package (a zip ATAK imports) holding each item as a Cursor-on-Target event: military symbols as their
// 2525 types (a-f-G-U-C-I and so on), other markers and text as spot markers, lines and arrows as drawings, areas and
// no-go zones as closed shapes, rectangles and circles as ATAK's own. Pictures are left out.
const MX_CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
const mxCrc = d => { let c = 0xFFFFFFFF; for (let i = 0; i < d.length; i++) c = MX_CRC[(c ^ d[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
// A zip of the files as they are (stored), which every unzip and ATAK read.
function mxZip(files) {
  const enc = new TextEncoder(), parts = [], cen = []; let off = 0;
  const u16 = v => [v & 255, (v >>> 8) & 255], u32 = v => [v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255];
  for (const f of files) {
    const name = enc.encode(f.name), data = typeof f.data === "string" ? enc.encode(f.data) : f.data, crc = mxCrc(data);
    const head = [...u32(0x04034b50), ...u16(20), ...u16(0x0800), ...u16(0), ...u16(0), ...u16(0x21), ...u32(crc), ...u32(data.length), ...u32(data.length), ...u16(name.length), ...u16(0)];
    parts.push(new Uint8Array(head), name, data);
    cen.push(new Uint8Array([...u32(0x02014b50), ...u16(20), ...u16(20), ...u16(0x0800), ...u16(0), ...u16(0), ...u16(0x21), ...u32(crc), ...u32(data.length), ...u32(data.length), ...u16(name.length), ...u16(0), ...u16(0), ...u16(0), ...u16(0), ...u32(0), ...u32(off)]), name);
    off += head.length + name.length + data.length;
  }
  const csize = cen.reduce((n, x) => n + x.length, 0);
  return new Blob([...parts, ...cen, new Uint8Array([...u32(0x06054b50), ...u16(0), ...u16(0), ...u16(files.length), ...u16(files.length), ...u32(csize), ...u32(off), ...u16(0)])], { type: "application/zip" });
}
const mxArgb = (hex, a = 255) => { const h = String(hex || "#D0312D").replace("#", "").padEnd(6, "0"); return ((a << 24) | (parseInt(h.slice(0, 2), 16) << 16) | (parseInt(h.slice(2, 4), 16) << 8) | parseInt(h.slice(4, 6), 16)) | 0; };
// A 2525C symbol code to its Cursor-on-Target type: a-f-G-U-C-I for SFGPUCI---.
const mxCotType = sidc => { const c = String(sidc || "").toUpperCase(); if (c.length < 10) return "a-u-G";
  return ["a", c[1].toLowerCase(), c[2], ...c.slice(4, 10).replace(/-+$/, "").split("").filter(x => x !== "-")].join("-"); };
function mxCot(it, uid) {
  const now = new Date(), t = now.toISOString(), stale = new Date(now.getTime() + 365 * 864e5).toISOString();
  const name = it.name || (it.t === "text" ? it.text : "") || mdKind(it), rem = it.note ? `<remarks>${mxX(it.note)}</remarks>` : "<remarks/>";
  const ev = (type, lat, lon, detail) => `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<event version="2.0" uid="${uid}" type="${type}" time="${t}" start="${t}" stale="${stale}" how="h-g-i-g-o"><point lat="${lat.toFixed(7)}" lon="${lon.toFixed(7)}" hae="9999999.0" ce="9999999.0" le="9999999.0"/><detail><contact callsign="${mxX(name)}"/>${rem}<archive/>${detail}</detail></event>\n`;
  const links = pts => pts.map(p => `<link point="${p[1].toFixed(7)},${p[0].toFixed(7)}"/>`).join("");
  const stroke = `<strokeColor value="${mxArgb(it.color)}"/><strokeWeight value="${(it.w || 3).toFixed(1)}"/><strokeStyle value="${it.dash ? "dashed" : "solid"}"/><labels_on value="true"/>`;
  if (it.t === "marker" && it.sym) return ev(mxCotType(it.sym), it.c[1], it.c[0], `<__milsym id="${mxX(it.sym)}"/>${it.desig ? `<__group name="${mxX(it.desig)}"/>` : ""}`);
  if (it.t === "marker" || it.t === "text") return ev("b-m-p-s-m", it.c[1], it.c[0], `<usericon iconsetpath="COT_MAPPING_SPOTMAP/b-m-p-s-m/${mxArgb(it.color)}"/><color argb="${mxArgb(it.color)}"/>`);
  if (it.t === "line" || it.t === "arrow" || it.t === "front") return ev("u-d-f", it.c[0][1], it.c[0][0], links(it.c) + stroke);
  if (it.t === "circle") { const m = (it.r * 1000).toFixed(1);
    return ev("u-d-c-c", it.c[1], it.c[0], `<shape><ellipse major="${m}" minor="${m}" angle="360"/></shape>${stroke}<fillColor value="${mxArgb(it.color, 70)}"/>`); }
  if (it.t === "area" && it.rect && it.c.length === 4) return ev("u-d-r", it.c[0][1], it.c[0][0], links(it.c) + stroke + `<fillColor value="${mxArgb(it.color, 70)}"/>`);
  if (it.t === "area" || it.t === "nogo") return ev("u-d-f", it.c[0][1], it.c[0][0], links([...it.c, it.c[0]]) + stroke + `<fillColor value="${mxArgb(it.color || "#C0161F", it.t === "nogo" ? 110 : 70)}"/>`);
  return "";
}
function mxAtak() {
  const base = (MS.m.id || "map") + "-", files = [], content = [];
  for (const it of mdAll()) { if (it.t === "pic") continue; const uid = base + it.id, x = mxCot(it, uid); if (!x) continue;
    files.push({ name: `${uid}/${uid}.cot`, data: x }); content.push(`<Content ignore="false" zipEntry="${uid}/${uid}.cot"><Parameter name="uid" value="${uid}"/></Content>`); }
  const pkg = crypto.randomUUID ? crypto.randomUUID() : base + Date.now();
  files.unshift({ name: "MANIFEST/manifest.xml", data: `<MissionPackageManifest version="2"><Configuration><Parameter name="uid" value="${pkg}"/><Parameter name="name" value="${mxX(MS.m.title || "Map")}"/><Parameter name="onReceiveDelete" value="false"/></Configuration><Contents>${content.join("")}</Contents></MissionPackageManifest>` });
  return mxZip(files);
}
document.addEventListener("click", e => {
  if (!e.target.closest("#v-maps")) return;
  if (e.target.closest("#msexp")) { const p = $("#msexpm"); if (p) { p.hidden = !p.hidden; p.querySelectorAll("[data-mxbook]").forEach(b => { b.hidden = !(MS.book && MS.book.pages && MS.book.pages.length); }); } return; }
  const x = e.target.closest("[data-mxexp]"); if (!x) { const p = $("#msexpm"); if (p && !p.hidden && !e.target.closest("#msexpm")) p.hidden = true; return; }
  $("#msexpm").hidden = true; const k = x.dataset.mxexp;
  if (k === "pdf" || k === "png") { mxPrint(k); return; }
  if (k === "bookpdf" || k === "bookatak") { (async () => { const b = $("#msexp"); if (b) b.disabled = true;
    try { if (k === "bookpdf") mxSave(await mxBookPdf(), mxName("pdf").replace(/\.pdf$/, "-book.pdf")); else mxSave(await mxBookAtak(), mxName("zip").replace(/\.zip$/, "-book-atak.zip")); }
    catch (err) { toast(`The book could not be made: ${String(err.message || err).slice(0, 140)}`); } finally { if (b) b.disabled = false; } })(); return; }
  if (!mdAll().some(i => i.t !== "pic")) { toast("Nothing drawn to export yet"); return; }
  if (k === "gpx") mxSave(new Blob([mxGpx()], { type: "application/gpx+xml" }), mxName("gpx"));
  if (k === "kml") mxSave(new Blob([mxKml()], { type: "application/vnd.google-earth.kml+xml" }), mxName("kml"));
  if (k === "atak") mxSave(mxAtak(), mxName("zip").replace(/\.zip$/, "-atak.zip"));
});

// ---- Send: the map once to a dossier (its PDF; a sealed dossier gets its GPX, sealed), or into an editorial as a page of
// its own after the cover (a dossier's own editorial, or any other). The dossier is never picked for you.
const MX = { t: null };
async function mxSendOpen() {
  const P = $("#mssendp"); if (!P) return;
  if (!P.hidden) { P.hidden = true; return; }
  if (!MS.m.crop || MS.mode !== "locked") { toast("Pick the area first"); return; }
  P.hidden = false; P.innerHTML = loaderHtml();
  try { MX.t = await api("/api/maps/targets"); } catch (e) { P.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  try { MX.t.prose = (await api("/api/encyclopedia/custom")).where || []; } catch (_) { MX.t.prose = []; }
  mxSendDraw();
}
function mxSendDraw(msg) {
  const P = $("#mssendp"), T = MX.t; if (!P || !T) return;
  const inPubs = T.pubs.filter(p => (p.maps || []).includes(MS.m.id));
  P.innerHTML = `<div class="row"><b>Send this map</b><span class="spacer"></span><button type="button" class="ghost small" id="mxclose" aria-label="Close">✕</button></div>
    <label class="small">Dossier <select id="mxd"><option value="">Pick a dossier</option>${T.dossiers.map(d => `<option value="${esc(d.id)}">${esc(d.name)}${d.sealed ? " (sealed: gets the GPX)" : ""}</option>`).join("")}</select></label>
    ${MS.book && MS.book.pages && MS.book.pages.length ? `<label class="small"><input type="checkbox" id="mxbook"> The whole book (the index and ${MS.book.pages.length} pages)</label>` : ""}
    <div class="row small"><button type="button" class="small primary" data-mxs="once">Send once</button><button type="button" class="small" data-mxs="ed">Put in its editorial</button><button type="button" class="small" data-mxs="wh">Wormhole + QR code</button></div>
    ${MS.m.wormhole && MS.m.wormhole.until * 1000 > Date.now() ? `<div class="small">Online until ${esc(new Date(MS.m.wormhole.until * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }))} · <a href="${esc(MS.m.wormhole.url)}" target="_blank" rel="noopener noreferrer">link</a> · code sent to ${esc(MS.m.wormhole.to)}</div>` : ""}
    <label class="small">Or an editorial <select id="mxp"><option value="">Pick an editorial</option>${T.pubs.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.of ? ` (${esc(p.of)})` : ""}</option>`).join("")}</select></label>
    <div class="row small"><button type="button" class="small" data-mxs="pub">Add to this editorial</button></div>
    ${inPubs.length ? `<div class="small muted">In: ${inPubs.map(p => `${esc(p.name)} <button type="button" class="ghost small" data-mxout="${esc(p.id)}">Take out</button>`).join(" · ")}</div>` : ""}
    <div class="mxprose"><b class="small">Make PROSE page</b>
      <label class="small">Title <input id="mxpt" maxlength="120" value="${esc(MS.m.title || "")}"></label>
      <label class="small">Caption <textarea id="mxpc" rows="3" maxlength="1200"></textarea></label>
      <label class="small">Put it in <select id="mxpw"><option value="">Pick where</option><option value="library">PROSE library, on its own</option>${(T.prose || []).map(w => `<option value="${esc(w.owner)}"${MS.m.cutfrom === w.owner || ("w:" + w.owner) === MS.m.cutfrom ? " selected" : ""}>${esc(w.name)}: ${esc(w.label)}</option>`).join("")}</select></label>
      <div class="row small"><button type="button" class="small" data-mxs="prose">Make PROSE page</button></div></div>
    <p class="small" id="mxmsg">${esc(msg || "")}</p>`;
}
// The map's print, made once for each send and kept with it on Piquet (the editorial's page reads it).
async function mxPrintUp() {
  if (!MS.m.id || MS.dirty) await msSave(); if (!MS.m.id) throw new Error("Save the map first");
  const P = await mxPage(MS.m.base === "dark" || MS.m.base === "night" ? "street" : MS.m.base);
  const jpg = P.canvas.toDataURL("image/jpeg", .86);
  await post("/api/maps/printup", { map: MS.m.id, data: jpg });
  return P;
}
document.addEventListener("click", async e => {
  if (!e.target.closest("#v-maps")) return;
  if (e.target.closest("#mssend")) { mxSendOpen(); return; }
  if (e.target.closest("#mxclose")) { $("#mssendp").hidden = true; return; }
  const o = e.target.closest("[data-mxout]");
  if (o) { try { await post("/api/maps/topub", { map: MS.m.id, pub: o.dataset.mxout, on: false }); MX.t = await api("/api/maps/targets"); mxSendDraw("Taken out of that editorial"); } catch (err) { mxSendDraw(err.message); } return; }
  const b = e.target.closest("[data-mxs]"); if (!b) return;
  const did = ($("#mxd") || {}).value, pid = ($("#mxp") || {}).value, k = b.dataset.mxs, say = t => { const m = $("#mxmsg"); if (m) m.textContent = t; };
  if (k === "prose") { const where = ($("#mxpw") || {}).value; if (!where) { say("Pick where the page goes"); return; }
    $$("[data-mxs]").forEach(x => { x.disabled = true; });
    try { say("Making the print…"); await mxPrintUp(); say("Making the page…");
      const r = await post("/api/encyclopedia/custom/make", { map: MS.m.id, title: ($("#mxpt") || {}).value || "", caption: ($("#mxpc") || {}).value || "", owner: where });
      say(where === "library" ? "Made: in PROSE (Create, PROSE) under Your pages." : `Made: the last page of ${r.name}'s PROSE Reports.`); }
    catch (err) { say(err.message); } finally { $$("[data-mxs]").forEach(x => { x.disabled = false; }); }
    return; }
  if ((k === "once" || k === "ed" || k === "wh") && !did) { say("Pick a dossier"); return; }
  if (k === "pub" && !pid) { say("Pick an editorial"); return; }
  $$("[data-mxs]").forEach(x => { x.disabled = true; });
  const book = !!($("#mxbook") && $("#mxbook").checked);
  try {
    if (book) { await mxBookSend(k, did, pid, say); return; }
    say("Making the print…"); const P = await mxPrintUp();
    if (k === "once") {
      say("Sending…"); const pdf = await mxPdf(P.canvas, P.pw, P.ph);
      const r = await post("/api/maps/send", { map: MS.m.id, dossiers: [did], pdf: await mxB64(pdf), gpx: mxGpx() });
      say(r.errors.length ? r.errors.join("; ") : `Sent to ${r.sent.join(", ")}`);
    } else if (k === "wh") {
      // Its size first (the upload is the PDF, about a hundredth more once encrypted); then up, and the code to the dossier.
      const pdf = await mxPdf(P.canvas, P.pw, P.ph), mb = pdf.size * 1.01 / 1048576;
      if (!confirm(`Uploads about ${mb < 1 ? Math.max(1, Math.round(mb * 1024)) + " KB" : mb.toFixed(1) + " MB"} to Wormhole, encrypted here. The link works for 24 hours, and the dossier gets its QR code and link.`)) { say(""); return; }
      const { job } = await post("/api/maps/wormhole/start", { map: MS.m.id, dossier: did, pdf: await mxB64(pdf) });
      for (;;) { await new Promise(r => setTimeout(r, 1500)); const J = await post("/api/maps/wormhole/job", { job }); say(J.step || "");
        if (!J.done) continue; if (J.error) { say(J.error); break; }
        MS.m.wormhole = J.result; mxSendDraw(`Online until ${new Date(J.result.until * 1000).toLocaleString()}; the QR code and link went to ${J.result.to}.`); break; }
    } else {
      const r = await post("/api/maps/topub", k === "ed" ? { map: MS.m.id, dossier: did } : { map: MS.m.id, pub: pid });
      MX.t = await api("/api/maps/targets"); mxSendDraw(`In ${r.pub.name} as a page after the cover. The dossier's attachment changes when you make it on the Editorial page.`);
    }
  } catch (err) { say(err.message); }
  finally { $$("[data-mxs]").forEach(x => { x.disabled = false; }); }
});

// A file as base64, for sending with the rest.
async function mxB64(blob) { const buf = new Uint8Array(await blob.arrayBuffer()); let bin = "";
  for (let i = 0; i < buf.length; i += 32768) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 32768)); return btoa(bin); }

// The whole book sent: one PDF once or on Wormhole, or every page into the editorial (each its own page after the cover).
async function mxBookSend(k, did, pid, say) {
  if (k === "ed" || k === "pub") {
    const ids = []; await mxBookEach(async (m, P) => { await post("/api/maps/printup", { map: m.id, data: P.canvas.toDataURL("image/jpeg", .86) }); ids.push(m.id); });
    let r; for (const id of ids) r = await post("/api/maps/topub", k === "ed" ? { map: id, dossier: did } : { map: id, pub: pid });
    MX.t = await api("/api/maps/targets"); mxSendDraw(`The book's ${ids.length} pages are in ${r.pub.name}, after the cover. The dossier's attachment changes when you make it on the Editorial page.`); return; }
  const pdf = await mxBookPdf(), mb = pdf.size * 1.01 / 1048576, id = MS.m.parent || MS.m.id;
  if (k === "once") { say("Sending…"); const keep = MS.m;
    const root = MS.m.parent ? await api(`/api/maps/get?id=${encodeURIComponent(id)}`) : MS.m; MS.m = root;
    let gpx; try { gpx = mxGpx(); } finally { MS.m = keep; }
    const r = await post("/api/maps/send", { map: id, dossiers: [did], pdf: await mxB64(pdf), gpx }); say(r.errors.length ? r.errors.join("; ") : `The book went to ${r.sent.join(", ")}`); return; }
  if (!confirm(`Uploads about ${mb < 1 ? Math.max(1, Math.round(mb * 1024)) + " KB" : mb.toFixed(1) + " MB"} to Wormhole, encrypted here. The link works for 24 hours, and the dossier gets its QR code and link.`)) { say(""); return; }
  const { job } = await post("/api/maps/wormhole/start", { map: id, dossier: did, pdf: await mxB64(pdf) });
  for (;;) { await new Promise(r => setTimeout(r, 1500)); const J = await post("/api/maps/wormhole/job", { job }); say(J.step || "");
    if (!J.done) continue; if (J.error) { say(J.error); break; } mxSendDraw(`The book is online until ${new Date(J.result.until * 1000).toLocaleString()}; the QR code and link went to ${J.result.to}.`); break; }
}
