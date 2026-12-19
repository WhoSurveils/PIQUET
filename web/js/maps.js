/* Every SVG map on the app's own pages is a still map, as ACLED's conflict monitor is: it does not pan or zoom by
   wheel, drag, pinch or double tap, so the page scrolls past it and it loads at once. A click on a country (then a
   province, then a town) eases the view onto it and fades the rest; Back or a double-click steps out one level, never
   past the map's own ground, and Reset zoom shows the whole map. The map's viewBox is what moves, so lines stay sharp; marks and names keep their size on screen while
   the land grows (--ik in piquet.css). Street opens the street map (MapLibre), which pans and zooms freely, with every
   layer. Briefs and magazines are read in their own frame and stay still. */
const MZ_MAX = 40, mzKeep = new Map();
// The street map: MapLibre GL (kept with Piquet, loaded the first time one opens) drawing OpenFreeMap's tiles.
const MZ_ML = "/vendor/maplibre-gl-5.6.0", MZ_STYLE = "https://tiles.openfreemap.org/styles/liberty";
// The still map is the map; Street, once picked, stays picked in this browser until Plain is picked.
let mzLib = null;
const mzStreetDef = () => { try { return localStorage.getItem("piquet.mapstreet") === "1"; } catch (_) { return false; } };
const mzStreetOf = el => !!mzPGet(el, "street", mzStreetDef());
// Military symbols (NATO / MIL-STD-2525) by milsymbol, kept with Piquet and loaded the first time a map has a mark to draw
// one for. Each mark the server gives a symbol code (data-sym) gets its symbol drawn over it, at the same size on screen
// at any zoom; the mark stays under it for taps. Layers' Symbols: Military or Plain (today's dots), kept on this device.
const MS_SRC = "/vendor/milsymbol-3.0.5.js";
let msLib = null;
function msLoad() {
  if (window.ms && window.ms.Symbol) return Promise.resolve(window.ms);
  if (!msLib) msLib = new Promise((ok, no) => { const js = document.createElement("script"); js.src = MS_SRC; js.onload = () => ok(window.ms);
    js.onerror = () => { msLib = null; no(new Error("Military symbols could not load")); }; document.head.appendChild(js); });
  return msLib;
}
// One size scale for every map's marks (M5): a mark's diameter on screen stays between MZ_MK_MIN and MZ_MK_MAX
// pixels however the server drew it, and military symbols are drawn at MZ_SYM_PX.
const MZ_MK_MIN = 5, MZ_MK_MAX = 14, MZ_SYM_PX = 10;
function mzMarkSizes(svg, W) {
  const R = svg.getBoundingClientRect(); if (!R.width) return;
  if (Math.abs((svg.mzMkW || 0) - R.width) < 1) return; svg.mzMkW = R.width;
  const pxu = R.width / W;
  svg.querySelectorAll("[data-j]:not(text):not(g.mzbadge)").forEach(m => { let b; try { b = m.getBBox(); } catch (_) { return; }
    const d = Math.max(b.width, b.height) * pxu; if (!d) return;
    const f = d > MZ_MK_MAX ? MZ_MK_MAX / d : d < MZ_MK_MIN ? MZ_MK_MIN / d : 1;
    if (Math.abs(f - 1) < .02) { m.removeAttribute("data-mkcap"); m.style.removeProperty("--mk"); return; }
    m.setAttribute("data-mkcap", ""); m.style.setProperty("--mk", f.toFixed(3)); });
}
// Each map's own choices: layers, filters, dates, base map, street or plain, symbols, stacks, grid, live
// and legend are kept per map (a theater's, a command's, the CIP's, each its own), never shared. A map is known by its
// source (.tmap data-src), else the nearest element with an id. "piquet.mapbase"/"piquet.mapstreet" are only the
// device's starting point (a kiosk link sets them).
const MZP_KEY = "piquet.mapprefs";
function mzMapId(el) {
  if (!el || !el.closest) return "map";
  const t = el.closest(".tmap"); if (t && t.dataset.src) return t.dataset.src;
  const c = el.closest("[data-mapid], [id]"); return c ? (c.dataset.mapid || c.id) : "map";
}
const mzPAll = () => { try { return JSON.parse(localStorage.getItem(MZP_KEY) || "{}") || {}; } catch (_) { return {}; } };
const mzPGet = (el, k, d) => { const v = (mzPAll()[mzMapId(el)] || {})[k]; return v === undefined ? d : v; };
const mzPSet = (el, k, v) => { const A = mzPAll(), id = mzMapId(el); A[id] = { ...(A[id] || {}), [k]: v }; try { localStorage.setItem(MZP_KEY, JSON.stringify(A)); } catch (_) {} };
const mzSymOn = el => mzPGet(el, "sym", "mil") !== "plain";
const MS_CACHE = new Map();
function msSvg(code, size) {
  const k = code + "|" + size; if (MS_CACHE.has(k)) return MS_CACHE.get(k);
  const s = new window.ms.Symbol(code, { size, outlineWidth: 2, outlineColor: "#fff" }), out = { svg: s.asSVG(), w: s.getSize().width, h: s.getSize().height, ax: s.getAnchor().x, ay: s.getAnchor().y };
  MS_CACHE.set(k, out); return out;
}
// Draw (or take off) the symbols on one plain map. Marks in a layer that is off have no place yet: drawn when it comes on.
async function mzSym(svg) {
  if (!svg || !svg.querySelector("[data-sym]")) return;
  if (!mzSymOn(svg)) { svg.querySelectorAll("g.msym").forEach(g => g.remove()); svg.querySelectorAll(".symd").forEach(m => m.classList.remove("symd")); return; }
  try { await msLoad(); } catch (e) { return; }
  const box = svg.closest(".mzw"), R = svg.getBoundingClientRect(); if (!R.width || !box || !box.mzVB) return;
  const u = box.mzVB[2] / R.width, base = svg.getScreenCTM(); if (!base) return;
  const inv = base.inverse(), NS = "http://www.w3.org/2000/svg";
  svg.querySelectorAll("[data-sym]:not(.symd)").forEach(m => {
    let b; try { b = m.getBBox(); } catch (_) { return; }
    const ctm = m.getScreenCTM(); if (!ctm || !(b.width || b.height)) return;
    const p = new DOMPoint(b.x + b.width / 2, b.y + b.height / 2).matrixTransform(inv.multiply(ctm));
    const S = msSvg(m.dataset.sym, MZ_SYM_PX), g = document.createElementNS(NS, "g");
    g.setAttribute("class", "msym"); if (m.dataset.mk) g.dataset.mk = m.dataset.mk;
    g.innerHTML = S.svg.replace("<svg", `<svg x="${(p.x - S.ax * u).toFixed(2)}" y="${(p.y - S.ay * u).toFixed(2)}" width="${(S.w * u).toFixed(2)}" height="${(S.h * u).toFixed(2)}"`);
    m.classList.add("symd"); m.after(g);
  });
  if (box.mzLab) box.mzLab();
}
// ---- Coordinates and the MGRS grid. mgrs (proj4js, MIT) is kept with Piquet and loaded the first time it is needed.
const MG_SRC = "/vendor/mgrs-2.2.0.js";
let mgLib = null;
function mgLoad() {
  if (window.mgrs && window.mgrs.forward) return Promise.resolve(window.mgrs);
  if (!mgLib) mgLib = new Promise((ok, no) => { const js = document.createElement("script"); js.src = MG_SRC; js.onload = () => ok(window.mgrs);
    js.onerror = () => { mgLib = null; no(new Error("MGRS could not load")); }; document.head.appendChild(js); });
  return mgLib;
}
const mzPref = (k, d) => { try { return localStorage.getItem(k) || d; } catch (_) { return d; } };
const mzFmt = () => mzPref("piquet.coordfmt", "mgrs");
const mzGridOn = el => mzPGet(el, "grid", "off") === "on";
// A place in the three ways: MGRS to the metre (spaced as it is read aloud), decimal degrees, degrees-minutes-seconds.
function mzCoords(lat, lon) {
  const dms = (v, pos, neg) => { const a = Math.abs(v), d = Math.floor(a), mf = (a - d) * 60, m = Math.floor(mf), s = (mf - m) * 60;
    return `${d}°${String(m).padStart(2, "0")}′${s.toFixed(1).padStart(4, "0")}″${v >= 0 ? pos : neg}`; };
  let mg = "";
  try { const r = window.mgrs.forward([lon, lat], 5), m = r.match(/^(\d{1,2}[A-Z])([A-Z]{2})(\d{5})(\d{5})$/); mg = m ? `${m[1]} ${m[2]} ${m[3]} ${m[4]}` : r; } catch (_) { mg = lat > 84 || lat < -80 ? "Outside MGRS's UTM zones (polar)" : ""; }
  return { mgrs: mg, dd: `${lat.toFixed(5)}, ${lon.toFixed(5)}`, dms: `${dms(lat, "N", "S")} ${dms(lon, "E", "W")}` };
}
function mzCoordCard(lat, lon, title) {
  const C = mzCoords(lat, lon), lab = { mgrs: "MGRS", dd: "Decimal degrees", dms: "Degrees, minutes, seconds" }, first = mzFmt();
  const order = [first, ...["mgrs", "dd", "dms"].filter(k => k !== first)];
  let light = ""; try { light = mzLight(lat, lon); } catch (_) {}
  return `<div class="mzm mzcoord">${title ? `<div class="small muted">${esc(title)}</div>` : ""}${order.map(k => C[k] ? `<div class="mzcrow"><span class="small muted">${lab[k]}</span><b>${esc(C[k])}</b><button type="button" class="small ghost" data-mzcopy="${esc(C[k])}">Copy</button></div>` : "").join("")}
    <details class="mzlightd" open><summary>Sun, moon and light</summary>${light}</details></div>`;
}
if (typeof document !== "undefined") document.addEventListener("click", async e => { const b = e.target.closest && e.target.closest("[data-mzcopy]"); if (!b) return; e.stopPropagation();
  try { await navigator.clipboard.writeText(b.dataset.mzcopy); toast("Copied"); } catch (_) { toast(b.dataset.mzcopy); } }, true);
// ---- Sun and moon at a spot (as S2 Underground's Illum does): sunrise and sunset, the twilights (BMNT and EENT are
// nautical), moonrise and moonset, the moon's phase and how much of it is lit, and the night's light level by the Army's
// rule (high light while the moon is 23% lit or more and 30° or more up). Worked out in the page from the standard
// formulas (Meeus; the low-precision solar and lunar series); nothing is downloaded.
const AST = { rad: Math.PI / 180, dayMs: 864e5, J1970: 2440588, J2000: 2451545, e: 23.4397 * Math.PI / 180 };
const astJ = d => d.valueOf() / AST.dayMs - .5 + AST.J1970, astD = j => new Date((j + .5 - AST.J1970) * AST.dayMs), astN = d => astJ(d) - AST.J2000;
const astRA = (l, b) => Math.atan2(Math.sin(l) * Math.cos(AST.e) - Math.tan(b) * Math.sin(AST.e), Math.cos(l));
const astDec = (l, b) => Math.asin(Math.sin(b) * Math.cos(AST.e) + Math.cos(b) * Math.sin(AST.e) * Math.sin(l));
const astSid = (d, lw) => AST.rad * (280.16 + 360.9856235 * d) - lw;
const astAlt = (H, phi, dec) => Math.asin(Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(H));
function astSun(d) { const M = AST.rad * (357.5291 + .98560028 * d), C = AST.rad * (1.9148 * Math.sin(M) + .02 * Math.sin(2 * M) + .0003 * Math.sin(3 * M)), L = M + C + AST.rad * 102.9372 + Math.PI;
  return { M, L, dec: astDec(L, 0), ra: astRA(L, 0) }; }
function astMoon(d) { const L = AST.rad * (218.316 + 13.176396 * d), M = AST.rad * (134.963 + 13.064993 * d), F = AST.rad * (93.272 + 13.22935 * d);
  const l = L + AST.rad * 6.289 * Math.sin(M), b = AST.rad * 5.128 * Math.sin(F), dist = 385001 - 20905 * Math.cos(M); return { ra: astRA(l, b), dec: astDec(l, b), dist }; }
function moonAlt(date, lat, lon) { const lw = AST.rad * -lon, phi = AST.rad * lat, d = astN(date), c = astMoon(d), H = astSid(d, lw) - c.ra;
  let h = astAlt(H, phi, c.dec); h += AST.rad * .017 / Math.tan(h + AST.rad * 10.26 / (h / AST.rad + 5.10)) * (h > 0 ? 1 : 0); return h / AST.rad; }
function sunAlt(date, lat, lon) { const lw = AST.rad * -lon, phi = AST.rad * lat, d = astN(date), c = astSun(d); return astAlt(astSid(d, lw) - c.ra, phi, c.dec) / AST.rad; }
function moonLit(date) { const d = astN(date), s = astSun(d), m = astMoon(d), sd = 149598000;
  const phi = Math.acos(Math.sin(s.dec) * Math.sin(m.dec) + Math.cos(s.dec) * Math.cos(m.dec) * Math.cos(s.ra - m.ra)),
    inc = Math.atan2(sd * Math.sin(phi), m.dist - sd * Math.cos(phi)),
    ang = Math.atan2(Math.cos(s.dec) * Math.sin(s.ra - m.ra), Math.sin(s.dec) * Math.cos(m.dec) - Math.cos(s.dec) * Math.sin(m.dec) * Math.cos(s.ra - m.ra));
  const frac = (1 + Math.cos(inc)) / 2, phase = .5 + .5 * inc * (ang < 0 ? -1 : 1) / Math.PI;
  const name = phase < .03 || phase > .97 ? "New moon" : phase < .22 ? "Waxing crescent" : phase < .28 ? "First quarter" : phase < .47 ? "Waxing gibbous" : phase < .53 ? "Full moon" : phase < .72 ? "Waning gibbous" : phase < .78 ? "Last quarter" : "Waning crescent";
  return { frac, phase, name }; }
// When an altitude curve crosses a height over the 24 hours from t0, found every 10 minutes and refined: [{t, up}].
function astCross(fn, t0, h) { const out = []; let prev = fn(new Date(t0)) - h;
  for (let k = 1; k <= 144; k++) { const t = t0 + k * 6e5, v = fn(new Date(t)) - h; if ((prev < 0) !== (v < 0)) { let a = t - 6e5, b = t;
    for (let i = 0; i < 12; i++) { const m = (a + b) / 2; ((fn(new Date(a)) - h < 0) !== (fn(new Date(m)) - h < 0)) ? b = m : a = m; } out.push({ t: new Date((a + b) / 2), up: v > 0 }); } prev = v; }
  return out; }
// One spot's day and night from t0 (a day's noon there, roughly): the times, the moon, and the night's light by the Army rule.
function astNight(lat, lon, t0) {
  const sf = d => sunAlt(d, lat, lon), mf = d => moonAlt(d, lat, lon), first = (arr, up) => (arr.find(x => x.up === up) || {}).t || null;
  const sun = astCross(sf, t0, -.833), naut = astCross(sf, t0, -12), civ = astCross(sf, t0, -6), moon = astCross(mf, t0, .125);
  const set = first(sun, false), eent = first(naut, false), bmnt = (astCross(sf, (eent || set || new Date(t0)).valueOf(), -12).find(x => x.up) || {}).t || null;
  const rise = (astCross(sf, (eent || set || new Date(t0)).valueOf(), -.833).find(x => x.up) || {}).t || first(sun, true);
  let hll = 0, all = 0;
  if (eent && bmnt) for (let t = eent.valueOf(); t < bmnt.valueOf(); t += 9e5) { all++; const d = new Date(t); if (moonLit(d).frac >= .23 && mf(d) >= 30) hll++; }
  const lit = moonLit(new Date((eent || new Date(t0)).valueOf() + 3 * 36e5));
  return { set, eent, bmnt, rise, civDusk: first(civ, false), moonrise: first(moon, true), moonset: first(moon, false), lit,
    level: !all ? "No night (the sun stays up or near)" : hll === all ? "High light all night" : hll === 0 ? "Low light all night" : `Mixed: high light ${Math.round(hll / all * 100)}% of the night`,
    tone: !all ? "" : hll === all ? "ok" : hll === 0 ? "bad" : "mid" };
}
function astTime(d) { if (!d) return "none"; const z = d.toISOString().slice(11, 16).replace(":", "") + "Z", l = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); return `${z} <span class="muted">(${l} yours)</span>`; }
function mzLight(lat, lon) {
  const now = new Date(), noon = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), 12) - lon / 15 * 36e5;
  const N = astNight(lat, lon, noon - 12 * 36e5 + (now.valueOf() > noon + 12 * 36e5 ? AST.dayMs : 0)), L = N.lit;
  const rows = [["Sunset", N.set], ["EENT (nautical dusk)", N.eent], ["BMNT (nautical dawn)", N.bmnt], ["Sunrise", N.rise], ["Moonrise", N.moonrise], ["Moonset", N.moonset]];
  const week = [...Array(7)].map((_, i) => { const n7 = astNight(lat, lon, noon + i * AST.dayMs); return `<tr><td>${new Date(noon + i * AST.dayMs).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}</td><td>${n7.eent ? n7.eent.toISOString().slice(11, 16) + "Z" : "-"}</td><td>${n7.bmnt ? n7.bmnt.toISOString().slice(11, 16) + "Z" : "-"}</td><td>${Math.round(n7.lit.frac * 100)}%</td><td class="lt${n7.tone}">${esc(n7.level.split(":")[0])}</td></tr>`; }).join("");
  return `<div class="mzlight"><div class="small muted">Tonight here (Army rule: high light while the moon is 23% lit or more and 30° or more up)</div>
    <div class="lt${N.tone}"><b>${esc(N.level)}</b></div><div class="small">Moon ${Math.round(L.frac * 100)}% lit, ${esc(L.name.toLowerCase())}</div>
    <table class="small">${rows.map(([k, v]) => `<tr><th>${k}</th><td>${astTime(v)}</td></tr>`).join("")}</table>
    <details class="small"><summary>Next 7 nights</summary><table><tr><th></th><th>EENT</th><th>BMNT</th><th>Moon</th><th>Light</th></tr>${week}</table></details>
    <div class="faint small">Worked out here from the standard astronomical formulas; flat ground (hills and buildings not counted).</div></div>`;
}
// What was typed into Go to: an MGRS reference, decimal degrees (with or without N S E W) or degrees-minutes-seconds. [lat, lon] or null.
function mzParse(q) {
  q = String(q || "").trim(); if (!q) return null;
  const mg = q.replace(/\s+/g, "").toUpperCase();
  if (/^\d{1,2}[C-HJ-NP-X][A-HJ-NP-Z]{2}(\d{2}|\d{4}|\d{6}|\d{8}|\d{10})?$/.test(mg) && window.mgrs) { try { const p = window.mgrs.toPoint(mg); return [p[1], p[0]]; } catch (_) {} }
  const dms = [...q.matchAll(/(\d{1,3})[°\s]+(\d{1,2})?['′\s]*([\d.]+)?["″\s]*([NSEW])/gi)];
  if (dms.length === 2 && /[°'′"″]/.test(q)) { const v = m => (+m[1] + (+m[2] || 0) / 60 + (+m[3] || 0) / 3600) * (/[SW]/i.test(m[4]) ? -1 : 1);
    const a = dms.find(m => /[NS]/i.test(m[4])), b = dms.find(m => /[EW]/i.test(m[4])); if (a && b) return [v(a), v(b)]; }
  const dd = q.match(/^(-?\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])?[\s,;]+(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])?$/i);
  if (dd) { const la = +dd[1] * (/S/i.test(dd[2] || "") ? -1 : 1), lo = +dd[3] * (/W/i.test(dd[4] || "") ? -1 : 1); if (Math.abs(la) <= 90 && Math.abs(lo) <= 180) return [la, lo]; }
  return null;
}
// UTM on WGS84 (the MGRS grid's ground): a place to (zone, easting, northing) and back, the USGS series.
const UTM = { a: 6378137, f: 1 / 298.257223563, k0: 0.9996 };
function utmFwd(lat, lon, zone) {
  const { a, f, k0 } = UTM, e2 = f * (2 - f), ep2 = e2 / (1 - e2), r = Math.PI / 180, L0 = ((zone - 1) * 6 - 180 + 3) * r, ph = lat * r;
  const N = a / Math.sqrt(1 - e2 * Math.sin(ph) ** 2), T = Math.tan(ph) ** 2, C = ep2 * Math.cos(ph) ** 2, A = Math.cos(ph) * (lon * r - L0);
  const M = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * ph - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * Math.sin(2 * ph) + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * Math.sin(4 * ph) - (35 * e2 ** 3 / 3072) * Math.sin(6 * ph));
  const E = k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A ** 5 / 120) + 500000;
  let No = k0 * (M + N * Math.tan(ph) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24 + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A ** 6 / 720));
  if (lat < 0) No += 10000000;
  return [E, No];
}
function utmInv(E, No, zone, south) {
  const { a, f, k0 } = UTM, e2 = f * (2 - f), ep2 = e2 / (1 - e2), r = Math.PI / 180, L0 = ((zone - 1) * 6 - 180 + 3) * r;
  const e1 = (1 - Math.sqrt(1 - e2)) / (1 + Math.sqrt(1 - e2)), x = E - 500000, y = south ? No - 10000000 : No;
  const M = y / k0, mu = M / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256));
  const p1 = mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * Math.sin(2 * mu) + (21 * e1 * e1 / 16 - 55 * e1 ** 4 / 32) * Math.sin(4 * mu) + (151 * e1 ** 3 / 96) * Math.sin(6 * mu);
  const N1 = a / Math.sqrt(1 - e2 * Math.sin(p1) ** 2), T1 = Math.tan(p1) ** 2, C1 = ep2 * Math.cos(p1) ** 2, R1 = a * (1 - e2) / (1 - e2 * Math.sin(p1) ** 2) ** 1.5, D = x / (N1 * k0);
  const lat = p1 - (N1 * Math.tan(p1) / R1) * (D * D / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1 * C1 - 9 * ep2) * D ** 4 / 24 + (61 + 90 * T1 + 298 * C1 + 45 * T1 * T1 - 252 * ep2 - 3 * C1 * C1) * D ** 6 / 720);
  const lon = L0 + (D - (1 + 2 * T1 + C1) * D ** 3 / 6 + (5 - 2 * C1 + 28 * T1 - 3 * C1 * C1 + 8 * ep2 + 24 * T1 * T1) * D ** 5 / 120) / Math.cos(p1);
  return [lat / r, lon / r];
}
const MG_BANDS = "CDEFGHJKLMNPQRSTUVWX";
// The MGRS grid inside a view (west, south, east, north) at a zoom: the grid zone lines and names always, then the 100 km
// squares with their two letters, then 10 km and 1 km lines with their figures as you come closer. GeoJSON lines and labels.
function mgGrid(w, s, e, n, z, dForce) {
  const lines = [], labs = [];
  s = Math.max(s, -80); n = Math.min(n, 84); w = Math.max(w, -180); e = Math.min(e, 180);
  if (s >= n || w >= e) return { lines, labs };
  const big = !dForce && z < 5;
  for (let lo = Math.ceil((w + 180) / 6) * 6 - 180; lo <= e; lo += 6) lines.push({ c: [[lo, s], [lo, n]], k: "gzd" });
  for (let i = 0; i <= 20; i++) { const la = -80 + i * 8; if (la > s && la < n) lines.push({ c: [[w, la], [e, la]], k: "gzd" }); }
  if (big) {
    for (let zo = Math.max(1, Math.floor((w + 180) / 6) + 1); zo <= Math.min(60, Math.floor((e + 180) / 6) + 1); zo++)
      for (let b = Math.max(0, Math.floor((s + 80) / 8)); b <= Math.min(19, Math.floor((n + 80) / 8)); b++) {
        const lo = (zo - 1) * 6 - 180 + 3, la = -80 + b * 8 + (b === 19 ? 6 : 4);
        if (lo > w && lo < e && la > s && la < n) labs.push({ c: [lo, la], t: `${zo}${MG_BANDS[b]}`, k: "gzd" });
      }
    return { lines, labs };
  }
  // dForce: a spacing the caller picks (Maps: 100 m, 1 km or 10 km), at any zoom.
  const d = dForce || (z < 9 ? 100000 : z < 12 ? 10000 : 1000);
  let budget = 900;
  for (let zo = Math.max(1, Math.floor((w + 180) / 6) + 1); zo <= Math.min(60, Math.floor((e + 180) / 6) + 1); zo++) {
    const zw = Math.max(w, (zo - 1) * 6 - 180), ze = Math.min(e, zo * 6 - 180);
    for (const [hs, hn, south] of [[s, Math.min(n, 0), true], [Math.max(s, 0), n, false]]) {
      if (hs >= hn) continue;
      const pts = []; for (const la of [hs, (hs + hn) / 2, hn]) for (const lo of [zw, (zw + ze) / 2, ze]) pts.push(utmFwd(la, lo, zo));
      const E0 = Math.floor(Math.min(...pts.map(p => p[0])) / d) * d, E1 = Math.max(...pts.map(p => p[0])), N0 = Math.floor(Math.min(...pts.map(p => p[1])) / d) * d, N1 = Math.max(...pts.map(p => p[1]));
      const inside = ([la, lo]) => lo >= zw - 1e-9 && lo <= ze + 1e-9 && la >= hs - 1e-9 && la <= hn + 1e-9;
      const run = (fixE, v, a0, a1) => { const seg = [], st = (a1 - a0) / 24; let cur = [];
        for (let t = a0; t <= a1 + st / 2; t += st) { const ll = fixE ? utmInv(v, t, zo, south) : utmInv(t, v, zo, south);
          if (inside(ll)) cur.push([ll[1], ll[0]]); else if (cur.length) { seg.push(cur); cur = []; } }
        if (cur.length) seg.push(cur); return seg.filter(x => x.length > 1); };
      for (let E = E0; E <= E1 && budget > 0; E += d) for (const sg of run(true, E, N0, N1)) { lines.push({ c: sg, k: "sq" }); budget--;
        if (d < 100000) labs.push({ c: sg[sg.length - 1], t: String(Math.round(E % 100000 / d)).padStart(d === 10000 ? 1 : d === 1000 ? 2 : 3, "0"), k: "num", e: 1 }); }
      for (let N = N0; N <= N1 && budget > 0; N += d) for (const sg of run(false, N, E0, E1)) { lines.push({ c: sg, k: "sq" }); budget--;
        if (d < 100000) labs.push({ c: sg[0], t: String(Math.round(N % 100000 / d)).padStart(d === 10000 ? 1 : d === 1000 ? 2 : 3, "0"), k: "num", n: 1 }); }
      if (d === 100000 && window.mgrs) for (let E = E0; E <= E1; E += d) for (let N = N0; N <= N1; N += d) {
        const ll = utmInv(E + d / 2, N + d / 2, zo, south); if (!inside(ll) || ll[1] < w || ll[1] > e) continue;
        try { const id = window.mgrs.forward([ll[1], ll[0]], 0); labs.push({ c: [ll[1], ll[0]], t: id.replace(/^(\d{1,2}[A-Z])/, "$1 "), k: "sqid" }); } catch (_) {}
      }
    }
  }
  return { lines, labs };
}
// The grid drawn on one street map, again after each move; off takes it away.
function mzGridDraw(ml) {
  if (!ml || !ml.isStyleLoaded()) return;
  const on = mzGridOn(ml.getContainer()), have = !!ml.getSource("mzgrid");
  if (!on) { ["mzgridlab", "mzgrid"].forEach(id => { if (ml.getLayer(id)) ml.removeLayer(id); }); ["mzgridlab", "mzgrid"].forEach(id => { if (ml.getSource(id)) ml.removeSource(id); }); return; }
  const b = ml.getBounds(), G = mgGrid(b.getWest(), b.getSouth(), b.getEast(), b.getNorth(), ml.getZoom());
  const L = { type: "FeatureCollection", features: G.lines.map(x => ({ type: "Feature", properties: { k: x.k }, geometry: { type: "LineString", coordinates: x.c } })) };
  const T = { type: "FeatureCollection", features: G.labs.map(x => ({ type: "Feature", properties: { t: x.t, k: x.k }, geometry: { type: "Point", coordinates: x.c } })) };
  if (have) { ml.getSource("mzgrid").setData(L); ml.getSource("mzgridlab").setData(T); return; }
  const font = mzFont(ml);
  ml.addSource("mzgrid", { type: "geojson", data: L }); ml.addSource("mzgridlab", { type: "geojson", data: T });
  ml.addLayer({ id: "mzgrid", type: "line", source: "mzgrid", paint: { "line-color": ["match", ["get", "k"], "gzd", "#C0392B", "#1F6FB2"], "line-width": ["match", ["get", "k"], "gzd", 1.6, 1], "line-opacity": .8 } });
  ml.addLayer({ id: "mzgridlab", type: "symbol", source: "mzgridlab", layout: { "text-field": ["get", "t"], "text-size": ["match", ["get", "k"], "gzd", 13, "sqid", 12, 10], "text-allow-overlap": false,
    ...(font ? { "text-font": font } : {}) }, paint: { "text-color": ["match", ["get", "k"], "gzd", "#C0392B", "#1F6FB2"], "text-halo-color": "#fff", "text-halo-width": 2 } });
}
// ---- Base maps for the street map: Street (OpenFreeMap Liberty), Dark (OpenFreeMap Dark), Night (Dark in red on black,
// for a dark room), Topo (OpenTopoMap, CC BY-SA) and Satellite (EOX's Sentinel-2 cloudless 2024, CC BY-NC-SA, with
// OpenFreeMap's borders, roads and names over it). All free, read by the browser; kept on this device.
const MZ_BASES = [["street", "Street"], ["dark", "Dark"], ["night", "Night"], ["topo", "Topo"], ["sat", "Satellite"]];
const MZ_OFM = "https://tiles.openfreemap.org/styles/";
const MZ_GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
const mzBase = el => { const b = mzPGet(el, "base", mzPref("piquet.mapbase", "street")); return MZ_BASES.some(x => x[0] === b) ? b : "street"; };
const mzFont = ml => ((ml.getStyle().layers.find(l => l.type === "symbol" && l.layout && l.layout["text-font"]) || {}).layout || {})["text-font"] || ["Noto Sans Regular"];
const MZ_STYLES = {};
// On the Maps page, tiles, styles and fonts come through Piquet, which keeps them so a map seen once opens offline.
const MZ_TILE_HOSTS = /^https:\/\/(tiles\.openfreemap\.org|tiles\.maps\.eox\.at|[abc]\.tile\.opentopomap\.org)\//;
const mzTileUrl = (u, proxy) => proxy && MZ_TILE_HOSTS.test(u) ? "/api/tiles?u=" + encodeURIComponent(u) : u;
const mzTx = u => (MZ_TILE_HOSTS.test(u) ? { url: location.origin + "/api/tiles?u=" + encodeURIComponent(u) } : { url: u });
// ---- A map's own colours: a preset, then any of land, water, borders, roads and names picked by hand. Piquet is the
// base as drawn. Satellite and Topo are pictures: only the lines and names drawn over Satellite take colours.
const MZ_COLOURS = [["piquet", "Piquet", {}],
  ["paper", "Paper", { land: "#FFFFFF", water: "#AAD3DF", border: "#4A4A4A", road: "#B5B5B5", name: "#1A1A1A" }],
  ["grey", "Grey", { land: "#E4E4E4", water: "#B9C2CA", border: "#5E5E5E", road: "#FFFFFF", name: "#222222" }],
  ["dark", "Dark", { land: "#1E242C", water: "#0D1520", border: "#9AA4B3", road: "#3A434F", name: "#EEF1F5" }],
  ["night", "Night red", { land: "#120404", water: "#000000", border: "#8A2020", road: "#4A1010", name: "#FF4040" }],
  ["desert", "Desert", { land: "#EAD9BA", water: "#7FB3C4", border: "#7A4A1E", road: "#C29A62", name: "#3E2A16" }],
  ["arctic", "Arctic", { land: "#F5F9FC", water: "#8FBAD6", border: "#3F5F80", road: "#BCCDDC", name: "#142A44" }]];
const MZ_COL_KEYS = [["land", "Land"], ["water", "Water"], ["border", "Borders"], ["road", "Roads"], ["name", "Names"]];
// The colours a map's setting gives: its preset's, then its own picks. Null when nothing changes.
function mzCols(c) {
  if (!c || typeof c !== "object") return null;
  const p = (MZ_COLOURS.find(x => x[0] === c.p) || MZ_COLOURS[0])[2], out = { ...p };
  MZ_COL_KEYS.forEach(([k]) => { if (/^#[0-9a-fA-F]{6}$/.test(c[k] || "")) out[k] = c[k]; });
  return Object.keys(out).length ? out : null;
}
// What a base lets be coloured: a picture's own land and water stay as photographed.
const mzColOk = (base, k) => base === "topo" ? false : base === "sat" ? !/^(land|water)$/.test(k) : true;
const mzDarker = (h, f) => "#" + [1, 3, 5].map(i => Math.round(parseInt(h.slice(i, i + 2), 16) * f).toString(16).padStart(2, "0")).join("");
function mzPaint(st, c) {
  const W = /water|ocean|lake|river|sea|marine|bay/, R = /road|highway|motorway|trunk|primary|secondary|tertiary|street|minor|service|track|path|bridge|tunnel|rail|aeroway/;
  st.layers.forEach(l => { const P = l.paint = l.paint || {}, id = l.id || "";
    if (l.type === "background") { if (c.land) P["background-color"] = c.land; }
    else if (l.type === "fill") {
      if (W.test(id)) { if (c.water) { P["fill-color"] = c.water; delete P["fill-pattern"]; } }
      else if (c.land) { P["fill-color"] = /building/.test(id) ? mzDarker(c.land, .9) : c.land; delete P["fill-pattern"]; delete P["fill-outline-color"]; } }
    else if (l.type === "fill-extrusion") { if (c.land) P["fill-extrusion-color"] = mzDarker(c.land, .9); }
    else if (l.type === "line") {
      if (/boundary|admin|border/.test(id)) { if (c.border) P["line-color"] = c.border; }
      else if (W.test(id)) { if (c.water) P["line-color"] = c.water; }
      else if (R.test(id)) { if (c.road) P["line-color"] = /casing|outline/.test(id) ? mzDarker(c.road, .7) : c.road; } }
    else if (l.type === "symbol") { if (c.name) P["text-color"] = c.name; if (c.land) P["text-halo-color"] = c.land; } });
  return st;
}
async function mzStyle(base, proxy = false, colours = null) {
  const c = mzCols(colours);
  if (c && base !== "topo") {
    let st = await mzStyle(base, proxy);
    if (typeof st === "string") { const k = "json:" + base; if (!MZ_STYLES[k]) MZ_STYLES[k] = JSON.stringify(await (await fetch(mzTileUrl(st, proxy))).json()); st = JSON.parse(MZ_STYLES[k]); }
    if (base === "sat") { delete c.land; delete c.water; }
    return mzPaint(st, c);
  }
  if (base === "street") return MZ_STYLE;
  if (base === "dark") return MZ_OFM + "dark";
  if (MZ_STYLES[base]) return JSON.parse(MZ_STYLES[base]);
  let st;
  if (base === "topo") {
    st = { version: 8, glyphs: MZ_GLYPHS, sources: { otm: { type: "raster", tiles: ["a", "b", "c"].map(s => `https://${s}.tile.opentopomap.org/{z}/{x}/{y}.png`), tileSize: 256, maxzoom: 17,
      attribution: 'Map data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors, SRTM · Map style © <a href="https://opentopomap.org" target="_blank" rel="noopener">OpenTopoMap</a> (CC BY-SA)' } },
      layers: [{ id: "otm", type: "raster", source: "otm" }] };
  } else {
    const src = await (await fetch(mzTileUrl(base === "night" ? MZ_OFM + "dark" : MZ_STYLE, proxy))).json();
    if (base === "night") {
      // Red on black: the dark style's land, water and lines dimmed to deep reds, its names in red.
      src.layers.forEach(l => { const P = l.paint = l.paint || {};
        if (l.type === "background") P["background-color"] = "#000";
        else if (l.type === "fill") { P["fill-color"] = /water|ocean|lake|river/.test(l.id) ? "#000" : "#120404"; delete P["fill-pattern"]; }
        else if (l.type === "line") { P["line-color"] = /water|river|stream|canal/.test(l.id) ? "#1a0505" : /boundary/.test(l.id) ? "#8a2020" : "#4a1010"; }
        else if (l.type === "symbol") { P["text-color"] = "#ff4040"; P["text-halo-color"] = "#000"; if (l.layout) delete l.layout["icon-image"]; } });
    } else {
      // Satellite: EOX's imagery under OpenFreeMap's borders, roads and names (its land and water fills left out).
      src.sources.eox = { type: "raster", tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg"], tileSize: 256, maxzoom: 15,
        attribution: '<a href="https://cloudless.eox.at" target="_blank" rel="noopener">EOxCloudless</a> 2024 by <a href="https://eox.at" target="_blank" rel="noopener">EOX IT Services GmbH</a> (contains modified Copernicus Sentinel data 2024), <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noopener">CC BY-NC-SA 4.0</a>' };
      src.layers = [{ id: "eox", type: "raster", source: "eox" }, ...src.layers.filter(l => l.type === "symbol" || (l.type === "line" && /boundary|road|highway|motorway|trunk|primary|bridge|tunnel/.test(l.id)))
        .map(l => { if (l.type === "line") { l.paint = Object.assign({}, l.paint, { "line-opacity": /boundary/.test(l.id) ? .9 : .55 }); }
          if (l.type === "symbol") { l.paint = Object.assign({}, l.paint, { "text-color": "#fff", "text-halo-color": "#000", "text-halo-width": 1.5 }); } return l; })];
    }
    st = src;
  }
  MZ_STYLES[base] = JSON.stringify(st);
  return st;
}
// ---- Live markers: while Live is on (after its data estimate, kept on this device), each map on screen asks Piquet every
// 2 minutes what its ground gained since it was drawn (/api/maplive): new incidents, new Flash and Immediate events, and
// the military aircraft heard in the last 30 minutes, which move to where they were last heard. Every mark with a time
// fades as it ages; an aircraft unheard for 30 minutes leaves the map.
const MZ_LIVE = { t: 0, every: 120000 };
// Live is per map too: with no map named, whether any map on screen has it on (the one timer serves them all).
const mzLiveOn = el => el ? mzPGet(el, "live", "off") === "on" : [...document.querySelectorAll(".tmap")].some(t => mzPGet(t, "live", "off") === "on");
function mzLiveStart() {
  clearInterval(MZ_LIVE.t);
  if (!mzLiveOn()) { if (typeof document !== "undefined") document.querySelectorAll(".mzlivebadge").forEach(x => x.remove()); return; }
  MZ_LIVE.t = setInterval(mzLiveTick, MZ_LIVE.every); mzLiveTick();
}
function mzXY(z, lat, lon) {
  const [X0, Y0, W] = z.mzVB, [lon0, lat0, lon1, lat1] = z.mzGeo, kx = Math.cos((lat0 + lat1) / 2 * Math.PI / 180), sx = W / ((lon1 - lon0) * kx);
  return [X0 + (lon - lon0) * kx * sx, Y0 + (lat1 - lat) * sx];
}
async function mzLiveTick() {
  if (document.hidden || !mzLiveOn()) return;
  for (const t of document.querySelectorAll(".tmap")) {
    const z = t.querySelector(".mzw"); if (!z || !z.mzVB || !t.offsetParent || !t.dataset.src || !mzLiveOn(t)) continue;
    const since = z.mzLiveAt || (z.mzBorn - 150);
    let d; try { d = await api(`/api/maplive?src=${encodeURIComponent(t.dataset.src)}&since=${since.toFixed(0)}`); } catch (_) { continue; }
    z.mzLiveAt = d.at; mzLiveDraw(z, d);
    if (typeof tmlApply === "function") tmlApply(t);
  }
  mzFade();
  if (typeof cipLive === "function") cipLive();
}
function mzLiveDraw(z, d) {
  const svg = z.querySelector(":scope > svg"); if (!svg) return;
  const NS = "http://www.w3.org/2000/svg", grp = lay => { let g = svg.querySelector(`g.mzlive[data-layer="${lay}"]`); if (!g) { g = document.createElementNS(NS, "g"); g.setAttribute("class", "mzlive"); g.dataset.layer = lay; svg.appendChild(g); } return g; };
  const add = [], J = o => esc(JSON.stringify(o));
  for (const x of d.incidents.concat(d.events.map(e => ({ ...e, kind: "event", color: e.level === "FLASH" ? "#C0392B" : "#E67E22" })))) {
    if (svg.querySelector(`[data-lid="${CSS.escape(x.id)}"]`)) continue;
    const [px, py] = mzXY(z, x.lat, x.lon), g = grp("incidents"), tmp = document.createElementNS(NS, "g");
    tmp.innerHTML = x.kind === "event" ? `<path class="dpm" d="M${px},${py - 5}L${px + 5},${py}L${px},${py + 5}L${px - 5},${py}Z" fill="${x.color}" data-lid="${esc(x.id)}" data-ts="${Math.round(x.ts)}" data-j="${J(x.j)}"/>`
      : `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="3.5" fill="${x.color}" data-mk="${esc(x.kind)}" data-lid="${esc(x.id)}" data-ts="${Math.round(x.ts)}" data-sym="${esc(x.sym)}" data-symlab="${esc(x.symlab)}" data-j="${J(x.j)}"/>`;
    const n = tmp.firstElementChild; g.appendChild(n); add.push(n);
  }
  for (const a of d.aircraft) {
    const old = [...z.querySelectorAll(`[data-hex="${CSS.escape(a.hex)}"]`)];
    if (old.some(o => +o.dataset.ts >= Math.round(a.ts))) continue;
    old.forEach(o => { o.classList.add("mzstale"); o.removeAttribute("data-hex"); });
    const [px, py] = mzXY(z, a.lat, a.lon), g = grp("air"), tmp = document.createElementNS(NS, "g");
    tmp.innerHTML = `<path d="M0,-5 L3.5,4 L0,2 L-3.5,4 Z" transform="translate(${px.toFixed(1)},${py.toFixed(1)}) rotate(${Math.round(a.track)})" fill="${a.color}" stroke="#111" stroke-width=".4" data-mk="air" data-hex="${esc(a.hex)}" data-ts="${Math.round(a.ts)}" data-sym="${esc(a.sym)}" data-symlab="${esc(a.symlab)}" data-j="${J(a.j)}"/>`;
    const n = tmp.firstElementChild; g.appendChild(n); add.push(n);
  }
  if (add.length) { mzSym(svg); if (z.mzMl && z.mzAddStreet) z.mzAddStreet(add); }
  let b = z.querySelector(".mzlivebadge"); if (!b) { b = document.createElement("div"); b.className = "mzlivebadge"; z.appendChild(b); }
  b.textContent = `Live · updated ${new Date(d.at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}${add.length ? ` · ${add.length} new` : ""}`;
  if (z.mzLab) z.mzLab();
}
// Marks fade as they age (an hour, six hours, a day); an aircraft unheard for 30 minutes leaves the map.
function mzFade(root) {
  const now = Date.now() / 1000;
  (root || document).querySelectorAll(".mzw [data-ts]").forEach(m => {
    const age = now - +m.dataset.ts, sym = m.nextElementSibling && m.nextElementSibling.matches && m.nextElementSibling.matches("g.msym") ? m.nextElementSibling : null;
    if (m.dataset.hex != null || m.classList.contains("mzstale")) { const gone = m.classList.contains("mzstale") || age > 1800; m.classList.toggle("mzstale", gone); if (sym) sym.style.display = gone ? "none" : ""; return; }
    const op = age < 3600 ? 1 : age < 6 * 3600 ? .85 : age < 86400 ? .65 : .45;
    // As --age, so the map's Marks setting and the age multiply (piquet.css).
    (sym && !m.classList.contains("mzmk") ? sym : m).style.setProperty("--age", op);
  });
}
function mzLoadLib() {
  if (mzLib) return mzLib;
  mzLib = new Promise((ok, no) => {
    const css = document.createElement("link"); css.rel = "stylesheet"; css.href = MZ_ML + ".css"; document.head.appendChild(css);
    const js = document.createElement("script"); js.src = MZ_ML + ".js"; js.onload = () => ok(window.maplibregl); js.onerror = () => { mzLib = null; no(new Error("The street map could not load")); };
    document.head.appendChild(js);
  });
  return mzLib;
}
let mzOn = null;

// The view {x, y, k} kept inside the map: k from 1 (the whole map) to MZ_MAX, the window never past an edge.
function mzClamp(V, W, H) {
  const k = Math.min(MZ_MAX, Math.max(1, V.k)), w = W / k, h = H / k;
  return { k, x: Math.min(W - w, Math.max(0, V.x)), y: Math.min(H - h, Math.max(0, V.y)) };
}
// Zoomed by f, the point (ux, uy) in map units staying where it is on screen.
function mzZoom(V, W, H, ux, uy, f) {
  const k = Math.min(MZ_MAX, Math.max(1, V.k * f)), r = V.k / k;
  return mzClamp({ k, x: ux - (ux - V.x) * r, y: uy - (uy - V.y) * r }, W, H);
}
const mzPan = (V, W, H, dx, dy) => mzClamp({ k: V.k, x: V.x - dx, y: V.y - dy }, W, H);

function mzAttach(svg) {
  if (svg.dataset.mz || svg.closest("[data-still]")) return;
  const vb = (svg.getAttribute("viewBox") || "").trim().split(/[\s,]+/).map(Number);
  if (vb.length !== 4 || !(vb[2] > 0 && vb[3] > 0)) return;
  svg.dataset.mz = "1";
  const [X0, Y0, W, H] = vb, box = document.createElement("div");
  box.className = "mzw";
  svg.replaceWith(box); box.appendChild(svg);
  const geo = (svg.dataset.box || "").split(",").map(Number), canStreet = geo.length === 4 && geo.every(Number.isFinite);
  box.mzVB = vb; box.mzGeo = geo; box.mzBorn = Date.now() / 1000;
  box.insertAdjacentHTML("beforeend", `<div class="mzb"><button type="button" data-mzb="back" class="mzback" hidden>‹ Back</button><button type="button" data-mzb="all" class="mzreset" hidden>Reset zoom</button><button type="button" data-mzb="in" class="mzsonly" aria-label="Zoom in">+</button><button type="button" data-mzb="out" class="mzsonly" aria-label="Zoom out">−</button>${canStreet ? `<button type="button" data-mzb="street" class="mzst" aria-pressed="false">Street</button>` : ""}<button type="button" data-mzb="sel" class="mzst" aria-pressed="false" title="Pick several countries or marks">Select</button><button type="button" data-mzb="goto" class="mzst" title="Go to a place by MGRS or coordinates">Go to</button></div>`);
  // A theater's map keeps its view when Forces, Incidents and S2 CIP swap (the same ground each time).
  const t = svg.closest(".tmap"), key = t ? t.dataset.src + "|" + W + "x" + H : null;
  let V = key && mzKeep.get(key) || { x: 0, y: 0, k: 1 }, quiet = false, qt = 0;
  const hush = ms => { quiet = true; clearTimeout(qt); qt = setTimeout(() => { quiet = false; }, ms); };
  const set = v => { V = mzClamp(v, W, H); if (key) mzKeep.set(key, V);
    svg.setAttribute("viewBox", `${(X0 + V.x).toFixed(2)} ${(Y0 + V.y).toFixed(2)} ${(W / V.k).toFixed(2)} ${(H / V.k).toFixed(2)}`);
    svg.style.setProperty("--ik", (1 / V.k).toFixed(4)); svg.classList.toggle("mzz", V.k > 1.001); box.classList.toggle("mzin", V.k > 1.001); if (box.mzLab) box.mzLab(); navBtns(); };
  // Where the clicks have led: each step in keeps the view before it, for Back. Reset zoom forgets them all.
  const nav = [];
  const navBtns = () => { const b = box.querySelector(".mzback"), r = box.querySelector(".mzreset"); if (!b) return; b.hidden = !nav.length; r.hidden = V.k <= 1.001 && !nav.length; };
  // The view eases onto its new ground over a third of a second (at once when the reader asks for less motion).
  let easeRaf = 0;
  const ease = (to, ms = 320) => { cancelAnimationFrame(easeRaf); const from = { ...V }, t0 = performance.now(), T = mzClamp(to, W, H);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { set(T); return; }
    const step = now => { const u = Math.min(1, (now - t0) / ms), e = u < .5 ? 2 * u * u : 1 - (-2 * u + 2) ** 2 / 2;
      const k = from.k * Math.pow(T.k / from.k, e); set({ k, x: from.x + (T.x - from.x) * e, y: from.y + (T.y - from.y) * e }); if (u < 1) easeRaf = requestAnimationFrame(step); };
    easeRaf = requestAnimationFrame(step); };
  // Onto a box in map units, keeping the step out for Back. pad: the share of the view the box fills.
  const zoomBox = (bx, by, bw, bh, pad = .82, kmax = MZ_MAX) => { nav.push({ V: { ...V }, sel: box.dataset.still || "" });
    const k = Math.max(1, Math.min(kmax, Math.min(W / Math.max(bw, 1e-6), H / Math.max(bh, 1e-6)) * pad));
    ease({ k, x: bx - X0 + bw / 2 - W / k / 2, y: by - Y0 + bh / 2 - H / k / 2 }); };
  box.mzZoomBox = zoomBox;
  // Cutout: drag a box over the map; that part opens in Maps as a new map, cropped to it, its base the
  // same, with the marks shown in it (each as a marker, its symbol kept) for drawing on and making a PROSE page.
  box.mzCut = tmap => {
    if (box.querySelector(".mzcutlay")) return;
    const lay = document.createElement("div"); lay.className = "mzcutlay"; lay.innerHTML = `<div class="mzcuthint">Drag a box over the part to take <button type="button" class="small ghost" data-mzcutx>Cancel</button></div><div class="mzcutr" hidden></div>`;
    box.appendChild(lay);
    const r = lay.querySelector(".mzcutr"); let a = null;
    lay.querySelector("[data-mzcutx]").onclick = ev => { ev.stopPropagation(); lay.remove(); };
    const ll = (cx, cy) => { if (box.mzMl) { const R0 = box.mzMl.getContainer().getBoundingClientRect(), p = box.mzMl.unproject([cx - R0.left, cy - R0.top]); return [p.lng, p.lat]; }
      const [ux, uy] = at(cx, cy); return mzLonLat(geo, W, ux, uy); };
    lay.addEventListener("pointerdown", e => { if (e.target.closest("button")) return; e.preventDefault(); lay.setPointerCapture(e.pointerId); a = [e.clientX, e.clientY]; r.hidden = false; });
    lay.addEventListener("pointermove", e => { if (!a) return; const R0 = lay.getBoundingClientRect();
      Object.assign(r.style, { left: Math.min(a[0], e.clientX) - R0.left + "px", top: Math.min(a[1], e.clientY) - R0.top + "px", width: Math.abs(e.clientX - a[0]) + "px", height: Math.abs(e.clientY - a[1]) + "px" }); });
    lay.addEventListener("pointerup", e => { if (!a) return; const b = [e.clientX, e.clientY], s0 = a; a = null;
      if (Math.abs(b[0] - s0[0]) < 12 || Math.abs(b[1] - s0[1]) < 12) { r.hidden = true; return; }
      const p1 = ll(Math.min(s0[0], b[0]), Math.min(s0[1], b[1])), p2 = ll(Math.max(s0[0], b[0]), Math.max(s0[1], b[1]));
      const crop = [Math.min(p1[0], p2[0]), Math.min(p1[1], p2[1]), Math.max(p1[0], p2[0]), Math.max(p1[1], p2[1])];
      const inside = ([lo, la]) => lo >= crop[0] && lo <= crop[2] && la >= crop[1] && la <= crop[3], items = [];
      const take = (lonlat, el) => { if (!lonlat || !inside(lonlat) || items.length >= 1500) return; let j = {}; try { j = JSON.parse(el.dataset.j || "{}"); } catch (_) {}
        const name = String(j.h || j.k || "").slice(0, 120), note = [j.k, j.d, j.p, j.s].filter(Boolean).join(" · ").slice(0, 500);
        items.push(el.dataset.sym ? { t: "marker", c: lonlat, sym: el.dataset.sym, name, note, layer: j.k || "" } : { t: "marker", c: lonlat, icon: "hazard", name, note, layer: j.k || "", color: el.getAttribute && (el.getAttribute("fill") || "") || "#D0312D" }); };
      if (box.mzMl) (box.mzSMk || []).forEach(mk => { const d = mk.getElement(); if (!d.hidden && d.style.display !== "none" && !d.classList.contains("mzstkmk")) { const p = mk.getLngLat(); take([p.lng, p.lat], d); } });
      else svg.querySelectorAll("[data-j]:not(.armsl):not([data-balpop])").forEach(m => { if (m.style.display === "none" || m.closest('[style*="display: none"]')) return; const p = markPt(m); if (p) take(mzLonLat(geo, W, p.x - X0, p.y - Y0), m); });
      const title = ((tmap && tmap.closest(".wpop") && tmap.closest(".wpop").getAttribute("aria-label")) || "Map") + ", cutout";
      try { sessionStorage.setItem("piquet.cutout", JSON.stringify({ crop, base: mzBase(box), title, items, from: tmap ? tmap.dataset.src || "" : "" })); } catch (_) { toast("Could not hand the cutout over"); return; }
      lay.remove(); location.hash = "#maps=new&cut=1"; });
  };
  box.mzBack = () => { const p = nav.pop(); if (!p) { ease({ x: 0, y: 0, k: 1 }); return null; } ease(p.V); return p.sel; };
  box.mzReset = () => { nav.length = 0; ease({ x: 0, y: 0, k: 1 }); };
  // A screen point in map units (from the map's origin), and screen pixels per map unit.
  const at = (cx, cy) => { const m = svg.getScreenCTM(); if (!m) return [W / 2, H / 2]; const p = new DOMPoint(cx, cy).matrixTransform(m.inverse()); return [p.x - X0, p.y - Y0]; };
  const px = () => { const m = svg.getScreenCTM(); return m && m.a ? m.a : 1; };
  const zoom = (cx, cy, f) => { const [ux, uy] = cx == null ? [V.x + W / V.k / 2, V.y + H / V.k / 2] : at(cx, cy); set(mzZoom(V, W, H, ux, uy, f)); };
  const arm = () => { if (mzOn && mzOn !== box) { mzOn.classList.remove("mzon"); if (mzOn.mzArm) mzOn.mzArm(false); } mzOn = box; box.classList.add("mzon"); if (box.mzArm) box.mzArm(true); };
  // The street map over the same ground. It takes the wheel and one-finger drags only once the map is on, like the rest.
  let ml = null;
  const street = async on => {
    box.classList.toggle("mzstreet", on); mzPSet(box, "street", on);
    const b = box.querySelector('[data-mzb="street"]'); if (b) { b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "Plain" : "Street"; }
    if (!on) { close(); if (ml) { ml.remove(); ml = null; box.mzMl = null; } box.mzAddStreet = null; box.mzStk = null; box.mzSMk = []; box.mzSStk = []; box.querySelectorAll(".mzsm").forEach(x => x.remove()); box.mzArm = null;
      box.dispatchEvent(new CustomEvent("mzplain", { bubbles: true })); return; }
    close();
    if (navigator.onLine === false) { toast("The street map needs the internet. This is the plain map."); street(false); return; }
    const el = document.createElement("div"); el.className = "mzsm"; box.insertBefore(el, box.querySelector(".mzb"));
    // A map of the whole world (the CIP page's) shows every land once: no copies to either side, and no panning past its edges.
    const world = geo[2] - geo[0] >= 300;
    let lib; try { lib = await mzLoadLib(); } catch (e) { toast(e.message); street(false); return; }
    if (!box.classList.contains("mzstreet") || !el.isConnected) return;
    try {
      let style0 = MZ_STYLE; try { style0 = await mzStyle(mzBase(box)); } catch (_) { style0 = MZ_STYLE; }
      if (!box.classList.contains("mzstreet") || !el.isConnected) return;
      // The whole world is framed by its centre and a zoom that fills the box: fitting its bounds into a wide, short box
      // asks for less than the world's own height, and the street map could not start (a null matrix).
      const wz = mzWorldZoom(el);
      const opts = { container: el, style: style0, ...(world ? { center: [0, 25], zoom: wz, minZoom: wz } : { bounds: [[geo[0], geo[1]], [geo[2], geo[3]]], fitBoundsOptions: { padding: 4 } }), attributionControl: { compact: true },
        renderWorldCopies: !world,
        dragRotate: false, pitchWithRotate: false, scrollZoom: false, dragPan: false, doubleClickZoom: false, keyboard: false, cooperativeGestures: false };
      // A browser draws only so many street maps at once (each holds a WebGL context): those on maps not on screen give
      // theirs back first, and come back by themselves when their map is shown again.
      mzSweep(); mzFreeHidden(box, MZ_MAX_GL - 1);
      try { ml = box.mzMl = new lib.Map(opts); }
      catch (e1) { mzFreeHidden(box, 0); ml = box.mzMl = new lib.Map(opts); }
    } catch (e) { el.remove(); ml = box.mzMl = null;
      toast(mzWebGL() ? `The street map could not start (${String(e && e.message || e).slice(0, 120)}). This is the plain map.` : "This browser cannot draw the street map (WebGL is off or not there). This is the plain map.");
      // This map falls back to the plain map; the device keeps its choice, so the next map tries the street map again.
      const keep = mzStreetOf(box); street(false); mzPSet(box, "street", keep);
      return; }
    // Made in a section not yet shown, the map had no size to frame its ground in: framed again the first time it shows.
    let framed = el.clientWidth > 0 && el.clientHeight > 0;
    new ResizeObserver(() => { if (!ml || !el.clientWidth || !el.clientHeight) return; ml.resize();
      if (world) { const z = mzWorldZoom(el); ml.setMinZoom(z); if (!framed) ml.jumpTo({ center: [0, 25], zoom: z }); framed = true; return; }
      if (!framed) { framed = true; ml.fitBounds([[geo[0], geo[1]], [geo[2], geo[3]]], { padding: 4, duration: 0 }); } }).observe(el);
    ml.touchZoomRotate.disableRotation();
    if (box.mzHoldStreet) box.mzHoldStreet(el);
    ml.on("moveend", () => { if (mzGridOn(box)) { mgLoad().then(() => mzGridDraw(ml)).catch(() => {}); } });
    const loaded = setTimeout(() => { if (ml && !ml.loaded()) { toast("The street map needs the internet. Back to the plain map."); street(false); } }, 15000);
    if (mzSymOn(box) && svg.querySelector("[data-sym]")) { try { await msLoad(); } catch (_) {} }
    ml.once("load", () => { clearTimeout(loaded); if (ml) { mzStreetAreas(ml, svg, geo, W); mzStreetArms(ml, lib, svg, geo, W); if (mzGridOn(box)) mgLoad().then(() => mzGridDraw(ml)).catch(() => {}); box.mzSMk = [];
      box.mzAddStreet = nodes => { const add = nodes.map(m => mzStreetMark(ml, lib, m, geo, W)).filter(Boolean); box.mzSMk = (box.mzSMk || []).concat(add); if (box.mzStk) box.mzStk(); return add; };
      box.mzStk = mzStreetStacker(box, ml, lib, el); ml.on("moveend", box.mzStk);
      box.dispatchEvent(new CustomEvent("mzstreet", { bubbles: true }));
      mzStreetChunks(box, ml, lib, geo, W, [...svg.querySelectorAll("[data-j]")].filter(m => !m.closest(".cmw"))); } });
    // No connection, or OpenFreeMap's style refused: back to the plain map at once, not after the wait.
    ml.on("error", e => { if (ml && !ml.loaded() && /style|Failed to fetch|NetworkError|Load failed/i.test(String(e && e.error && e.error.message || ""))) {
      clearTimeout(loaded); toast("The street map could not reach OpenFreeMap. Back to the plain map."); street(false); } });
    // A tap on the street map: the marks within reach first, as on the plain map; otherwise the country there.
    const pick = async (o, lngLat) => {
      const near = mzNear(el, o.clientX, o.clientY, o.pointerType === "touch" || matchMedia("(pointer: coarse)").matches ? 16 : 8);
      // Marks a page drew as its own map layer (the CIP's, on the graphics card rather than one element each).
      if (!S.on && !near.length && lngLat && box.mzLayerPick && box.mzLayerPick(lngLat, o)) return;
      const zl = ["mzadiz", "mztfr"].filter(id => ml.getLayer(id)), zf = !near.length && lngLat && zl.length ? ml.queryRenderedFeatures(ml.project(lngLat), { layers: zl }) : [];
      const zj = zf.map(f => { try { return Object.assign(JSON.parse(f.properties.j || "{}"), { _rings: f.geometry.coordinates }); } catch (_) { return null; } }).filter(x => x && x.h);
      if (S.on && zj.length && !near.length) { selZone(null, zj[0]); return; }
      if (!S.on && zj.length) { const key = "z:" + zj.map(z => z.h).join("|"); if (box.dataset.sel === key) { close(); return; }
        close(); box.dataset.sel = key; mzOutline(ml, zj.flatMap(z => z._rings)); open(zj.length === 1 ? esc(zj[0].k || "Zone") : `${zj.length} zones here`, zj.map(mzMark).join("")); return; }
      const iswF = !near.length && lngLat && ml.getLayer("mzareas") && ml.mzIsw ? [...new Set(ml.queryRenderedFeatures(ml.project(lngLat), { layers: ["mzareas"] }).filter(f => f.properties.isw && ml.mzIsw[f.id]).map(f => f.id))].map(i => ml.mzIsw[i]) : [];
      if (!S.on && iswF.length) { const key = "i:" + iswF.map(h => h.J.key + h.J.pub + h.km).join("|"); if (box.dataset.sel === key) { close(); return; }
        close(); box.dataset.sel = key; mzOutline(ml, iswF.flatMap(h => h.poly)); mzIswOpen(open, iswF, [lngLat.lng, lngLat.lat]); return; }
      if (S.on) { if (near.length) { selMark(near[0]); return; } if (!lngLat) return;
        let d; try { d = await api(`/api/mapcountry?lat=${lngLat.lat.toFixed(4)}&lon=${lngLat.lng.toFixed(4)}`); } catch (_) { return; }
        if (d && d.name) selCountry(d.name, null, d.outline); return; }
      if (near.length) { const key = near.map(m => m.dataset.j).join("|"); if (box.dataset.sel === key) { close(); return; }
        close(); box.dataset.sel = key; near.forEach(m => m.classList.add("mzpick")); mzOpenMarks(box, near, open); return; }
      if (!lngLat) return;
      if (world && ml.getZoom() < MZ_REGION_Z) { const at0 = lngLat; let d0; try { d0 = await api(`/api/mapcountry?lat=${at0.lat.toFixed(4)}&lon=${at0.lng.toFixed(4)}`); } catch (_) { close(); return; }
        if (d0 && d0.name && box.mzRegion) { box.mzRegion(d0.name); return; } }
      const at = lngLat, seq = (box.mzSeq = (box.mzSeq || 0) + 1);
      let d; try { d = await api(`/api/mapcountry?lat=${at.lat.toFixed(4)}&lon=${at.lng.toFixed(4)}`); } catch (_) { close(); return; }
      if (seq !== box.mzSeq || !ml) return;
      if (box.dataset.sel === d.geo) { close(); return; }
      close(); box.dataset.sel = d.geo;
      mzOutline(ml, d.outline);
      selEl = null; box.mzFit = mzStateFit(box, d) || (() => { const xs = d.outline.flat(), lo = xs.map(p => p[0]), la = xs.map(p => p[1]);
        ml.fitBounds([[Math.min(...lo), Math.min(...la)], [Math.max(...lo), Math.max(...la)]], { padding: 24, maxZoom: 9 }); });
      open(mzCardTitle(d), mzCardBody(d), "country");
    };
    ml.on("click", ev => { if (box.mzPlace) { const f = box.mzPlace; box.mzPlace = null; f(ev.lngLat.lat, ev.lngLat.lng); return; } const t = ev.originalEvent.target; if (t && t.closest && t.closest(".mzmk")) return; pick(ev.originalEvent, ev.lngLat); });
    el.addEventListener("click", e => { if (e.target.closest(".mzmk")) { e.stopPropagation(); pick(e, null); } });
    box.mzArm = on2 => { if (!ml) return; ["scrollZoom", "dragPan", "keyboard"].forEach(h => on2 ? ml[h].enable() : ml[h].disable()); };
    // A double-click steps out one level (a town, its state, its country, its region), never past this map's own
    // ground: a Russia-Ukraine map stops at its theater; the world map at the world.
    el.addEventListener("dblclick", e => { if (!ml || e.target.closest(".mzcard, .mzb")) return; e.preventDefault(); e.stopPropagation();
      const floor = world ? mzWorldZoom(el) : ((ml.cameraForBounds([[geo[0], geo[1]], [geo[2], geo[3]]], { padding: 4 }) || {}).zoom ?? 0), z = ml.getZoom();
      const step = [12, 9, 6, 4, 2.5].find(s => s < z - .4), to = Math.max(floor, step ?? floor);
      close(); if (to >= z - .05) { mzHome(ml, geo); return; } ml.easeTo({ zoom: to, duration: 350 }); });
    box.mzArm(mzOn === box);
    el.addEventListener("pointerdown", () => arm());
    // Ctrl or ⌘ with the wheel zooms before the map is on, as on the plain map.
    el.addEventListener("wheel", e => { if (mzOn === box || !(e.ctrlKey || e.metaKey) || !ml) return; e.preventDefault(); e.stopPropagation();
      ml.zoomTo(ml.getZoom() + (e.deltaY < 0 ? .5 : -.5), { around: ml.unproject([e.offsetX, e.offsetY]), duration: 150 }); }, { capture: true, passive: false });
  };
  // Names on the map: each scaled around its own anchor (a town's dot, or the point it is written at), so it stays
  // on its place while the land grows, and at a readable size on a small screen (--tk). Towns show largest first
  // wherever their name has room, so more come as you zoom in.
  // No transforms (browsers place an SVG transform's origin differently): each name's type size and halo are set in
  // map units, and a town's name moves with its offset from the dot, so it never leaves its place.
  const names = [...svg.querySelectorAll("text")].filter(t => !t.closest("defs") && !t.classList.contains("stkn")).map(t => { const cs = getComputedStyle(t), g = t.closest(".cty, .mzbadge"), c = g && g.querySelector("circle");
    return { t, fs: parseFloat(cs.fontSize) || 10, sw: parseFloat(cs.strokeWidth) || 0, badge: !!(g && g.classList.contains("mzbadge")),
      c: c ? [+c.getAttribute("cx"), +c.getAttribute("cy"), +t.getAttribute("x") - +c.getAttribute("cx"), +t.getAttribute("y") - +c.getAttribute("cy")] : null }; });
  const towns = [...svg.querySelectorAll(".cty")];
  let labRaf = 0, tk0 = 0;
  const lab = () => { labRaf = 0;
    const R = svg.getBoundingClientRect(); if (!R.width) return;
    const s = W / R.width, tk = Math.max(1, Math.min(s, 2.4)) / V.k, pxu = V.k / s;
    // A badge and its count take the readable size too (--tk scales its circle), so a count reads on a phone.
    svg.style.setProperty("--tk", tk.toFixed(4));
    if (Math.abs(tk - tk0) > 1e-4) { tk0 = tk; names.forEach(o => { const f = tk; o.t.style.fontSize = (o.fs * f).toFixed(3) + "px"; if (o.sw) o.t.style.strokeWidth = (o.sw * f).toFixed(3) + "px";
      if (o.c) { o.t.setAttribute("x", (o.c[0] + o.c[2] * f).toFixed(2)); o.t.setAttribute("y", (o.c[1] + o.c[3] * f).toFixed(2)); } }); }
    // A layer its publisher shows only from a scale in (an ArcGIS layer's minScale) waits until the zoom reaches it:
    // the map's scale now is its meters per screen pixel over a screen pixel's 0.28 mm.
    svg.querySelectorAll("[data-minscale]").forEach(g => { const scale = (+g.dataset.mpu * s / V.k) / .00028; g.classList.toggle("mzfar", scale > +g.dataset.minscale); });
    // What follows measures every name and mark on screen: done once the map has stopped moving (settle), never on
    // each frame of a pan or zoom. On a Pi, measuring a world map's names one by one each frame froze the page.
    clearTimeout(settleT); settleT = setTimeout(settle, MZ_SETTLE);
  };
  let settleT = 0;
  const settle = () => {
    const R = svg.getBoundingClientRect(); if (!R.width) return;
    mzMarkSizes(svg, W);
    const s = W / R.width, tk = Math.max(1, Math.min(s, 2.4)) / V.k, pxu = V.k / s;
    // Names never sit on one another: theaters first, then countries, then seas; one that would overlap a name
    // already placed waits for more zoom (.mzlo), and towns fill what room is left. Every class taken off first and
    // every name measured before any is put back, so the browser lays the map out once, not once a name.
    const fs = 10 * tk * pxu, taken = [], hit = b => taken.some(a => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]);
    const rank = t => { const c = t.getAttribute("class") || ""; return c.includes("tn") ? 0 : c.includes("cn") ? 1 : c.includes("wn") ? 2 : 1.5; };
    const nts = names.filter(o => !o.c && !o.badge).map(o => o.t).sort((a, b) => rank(a) - rank(b));
    nts.forEach(t => t.classList.remove("mzlo"));
    const lo = nts.map(t => { const r = t.getBoundingClientRect();
      if (!r.width) return false; const b = [r.left - R.left - 1, r.top - R.top - 1, r.right - R.left + 1, r.bottom - R.top + 1];
      if (b[2] < 0 || b[0] > R.width || b[3] < 0 || b[1] > R.height) return false;
      if (hit(b)) return true; taken.push(b); return false; });
    nts.forEach((t, i) => { if (lo[i]) t.classList.add("mzlo"); });
    // Marks closer than a finger's width gather into one stack icon with their count: a tap lists them all, and
    // zooming in parts them as they come apart. What Filters and Layers hide is left out, so the count follows them.
    { svg.querySelectorAll("g.mzstacks").forEach(g => g.remove());
      const ms = [...svg.querySelectorAll("[data-j]:not([data-balpop])")].filter(m => m.style.display !== "none"); ms.forEach(m => m.classList.remove("mzhid"));
      const pts = ms.map(m => { const r = m.getBoundingClientRect(); return { m, x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width + r.height }; }).filter(o => o.w > 0);
      const many = mzPGet(svg, "stack", "off") !== "on" ? [] : mzStackUp(pts, MZ_REACH).filter(g => g.m.length > 1), ctm = many.length && svg.getScreenCTM();
      if (ctm) { const NS = "http://www.w3.org/2000/svg", G = document.createElementNS(NS, "g"), inv = ctm.inverse(); G.setAttribute("class", "mzstacks");
        many.forEach(g => { g.m.forEach(o => o.m.classList.add("mzhid"));
          const p = new DOMPoint(g.x, g.y).matrixTransform(inv), cnt = g.m.reduce((a, o) => a + mzCount(o.m), 0), e = document.createElementNS(NS, "g");
          e.setAttribute("class", "mzbadge mzstack"); e.dataset.stk = cnt; e.mzMembers = g.m.map(o => o.m); e.innerHTML = mzStackSvg(p.x, p.y, cnt); G.appendChild(e); });
        svg.appendChild(G); } }
    if (!towns.length) return;
    const cap = Math.round((10 + 10 * Math.log2(V.k)) * Math.max(1, R.width / 700));
    let shown = 0;
    for (const g of towns) {
      const c = g.firstElementChild, x = (+c.getAttribute("cx") - X0 - V.x) * pxu, y = (+c.getAttribute("cy") - Y0 - V.y) * pxu;
      const b = [x - 2, y - fs - 2, x + 4 + g.textContent.length * fs * .56, y + 3];
      const ok = shown < cap && x >= 0 && x <= R.width && y >= 0 && y <= R.height && !hit(b);
      g.classList.toggle("on", ok); if (ok) { taken.push(b); shown++; }
    }
  };
  const labSoon = () => { if (!labRaf) labRaf = requestAnimationFrame(lab); };
  box.mzLab = labSoon;
  new ResizeObserver(labSoon).observe(svg);
  set(V);
  mzHide(svg);
  box.querySelector(".mzb").addEventListener("click", e => { const b = e.target.closest("[data-mzb]"); if (!b) return; e.stopPropagation(); arm();
    if (b.dataset.mzb === "street") { street(!box.classList.contains("mzstreet")); return; }
    if (b.dataset.mzb === "sel") { selMode(!S.on); return; }
    if (b.dataset.mzb === "goto") { mgLoad().catch(() => {}); const c = open("Go to", `<div class="mzm"><input type="text" class="mzgoto" placeholder="A name on the map, or 18S UJ 23371 06519 · 38.8977, -77.0365 · 38°53′52″N 77°02′11″W" aria-label="Search the map, or MGRS or coordinates"><div class="list mzqs"></div><div class="row small mzrow"><button type="button" class="small primary" data-mzgo>Go</button></div></div>`, "goto");
      const inp = c.querySelector(".mzgoto"), res = c.querySelector(".mzqs"); inp.focus();
      const go = async () => { try { await mgLoad(); } catch (_) {} const p = mzParse(inp.value); if (p) { box.mzPin(p[0], p[1], true); return; }
        const first = res.querySelector("[data-qs]"); if (first) { first.click(); return; } toast("Nothing on this map by that name, and not a place I can read: MGRS, decimal degrees or degrees-minutes-seconds"); };
      // Everything on the map by name (as S2 Underground's QuickSearch does): marks, zones, countries, the CIP's reports.
      const found = [];
      inp.addEventListener("input", () => { const q = inp.value.trim().toLowerCase(); found.length = 0; res.innerHTML = "";
        if (q.length < 2 || mzParse(inp.value)) return;
        const seen = new Set(), push = (name, kind, el, J) => { const k = kind + "|" + name; if (seen.has(k) || found.length >= 12) return; seen.add(k); found.push({ name, kind, el, J }); };
        svg.querySelectorAll("[data-j], [data-zj]").forEach(m => { let J = {}; try { J = JSON.parse(m.dataset.j || m.dataset.zj); } catch (_) { return; }
          if (J.cm && typeof CM !== "undefined" && CM.byKey && CM.byKey[J.cm]) J = Object.assign({}, J, { h: CM.byKey[J.cm].title });
          const hay = [J.h, J.k, J.p, J.x].filter(Boolean).join(" ").toLowerCase(); if (hay.includes(q)) push(J.h || J.k || "Mark", J.k || "Mark", m, J); });
        svg.querySelectorAll("[data-c]").forEach(cn => { if (cn.dataset.c.toLowerCase().includes(q)) push(cn.dataset.c, "Country", cn, null); });
        found.sort((a, b) => (a.name.toLowerCase().startsWith(q) ? 0 : 1) - (b.name.toLowerCase().startsWith(q) ? 0 : 1));
        res.innerHTML = found.length ? found.map((f, i) => `<div class="li" data-qs="${i}" role="button" tabindex="0"><span class="lt">${esc(f.name)}</span> <span class="lm">${esc(f.kind)}</span></div>`).join("") : `<p class="small muted">Nothing on this map by that name.</p>`; });
      res.addEventListener("click", ev => { const r = ev.target.closest("[data-qs]"); if (!r) return; const f = found[+r.dataset.qs]; if (!f) return;
        let bb; try { bb = f.el.getBBox(); } catch (_) { return; }
        const ctm = f.el.getScreenCTM(), base = svg.getScreenCTM(); let cx = bb.x + bb.width / 2, cy = bb.y + bb.height / 2;
        if (ctm && base) { const pt = new DOMPoint(cx, cy).matrixTransform(base.inverse().multiply(ctm)); cx = pt.x; cy = pt.y; }
        const [lon, lat] = mzLonLat(geo, W, cx - X0, cy - Y0), span = Math.max(bb.width, bb.height) / W * (geo[2] - geo[0]) * 111320;
        box.mzFitTo(lat, lon, Math.max(20000, span * .7));
        if (f.J) open(esc(f.J.k || "Mark"), mzMark(f.J)); else { const cc = f.el; cc.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 0, clientY: 0 })); } });
      inp.addEventListener("keydown", ev => { if (ev.key === "Enter") go(); }); c.querySelector("[data-mzgo]").onclick = go; return; }
    if (ml) { if (b.dataset.mzb === "all") mzHome(ml, geo); else if (b.dataset.mzb !== "back") ml[b.dataset.mzb === "in" ? "zoomIn" : "zoomOut"](); return; }
    if (b.dataset.mzb === "back") { close(); const sel = box.mzBack(); box.dispatchEvent(new CustomEvent("mzback", { bubbles: true, detail: { sel } })); return; }
    if (b.dataset.mzb === "all") { close(); box.mzReset(); box.dispatchEvent(new CustomEvent("mzback", { bubbles: true, detail: { sel: "" } })); } });
  // A drag or a pinch is not a click on what lay under it (a state, a deployment).
  svg.addEventListener("click", e => { if (quiet) { quiet = false; e.stopPropagation(); e.preventDefault(); } }, true);

  // A mark tapped (an incident, a force, a CIP report, a theater) opens its card, every mark under the finger listed
  // when several sit together; otherwise a country tapped is outlined and its card opens. The same again, the sea
  // or × closes it. The card sits at the map's foot.
  let selEl = null;
  const close = () => { svg.querySelectorAll(".mzhl").forEach(x => x.remove()); box.querySelectorAll(".mzpick").forEach(x => x.classList.remove("mzpick"));
    if (box.mzMl) mzOutline(box.mzMl, null); box.mzFit = null;
    const c = box.querySelector(".mzcard"); if (c) c.remove(); box.dataset.sel = ""; selEl = null; if (typeof mzTrackClear === "function") mzTrackClear(box); };
  const fit = el => { const b = el.getBBox(), k = Math.min(W / b.width, H / b.height) * .8;
    set({ k, x: b.x - X0 + b.width / 2 - W / k / 2, y: b.y - Y0 + b.height / 2 - H / k / 2 }); };
  // Its title bar drags it anywhere on the screen; Right bar sends it to the bar (sidebars.js).
  const open = (title, body, kind = "mark") => { box.insertAdjacentHTML("beforeend", `<div class="mzcard" role="dialog" aria-label="${esc(String(title).replace(/<[^>]*>/g, ""))}" data-kind="${kind}"><div class="mzch"><b>${title}</b><button type="button" class="ghost small mztog" data-ctog aria-label="Show the tabs" title="Tabs">☰</button><button type="button" class="ghost small mzbar" data-mzbar="R" title="Send to the right bar">Right bar</button><button type="button" class="mzx" aria-label="Close">×</button></div><div class="mzcb">${body}</div></div>`);
    const card = box.querySelector(".mzcard"); mzPlaceCard(box, card); if (typeof mzCardOpened === "function") mzCardOpened(box, card); return card; };
  // Where the finger or pointer last went down on this map: a card opens beside it (K5).
  box.addEventListener("pointerdown", e => { if (!e.target.closest(".mzcard, .mzb")) box.mzTap = [e.clientX, e.clientY]; }, true);
  box.addEventListener("click", ev => { const b = ev.target.closest(".mzcard .mzx, .mzcard [data-mzfit], .mzcard [data-mzth], .mzcard [data-mzq]"); if (!b) return; ev.stopPropagation();
    if (b.matches(".mzx")) close(); else if (b.dataset.mzth) openTheater(b.dataset.mzth);
    else if (b.dataset.mzq) { $("#q").value = b.dataset.mzq; location.hash = "#overview"; } else if (box.mzFit) box.mzFit(); else if (selEl) fit(selEl); });
  // ---- The still map's steps, as ACLED's monitor: a country, then a province, then a town. Each step eases the view
  // onto its ground, fades what lies outside (still clickable) and writes "Showing events in" at the top; Back steps
  // out (nav), Reset zoom goes to the whole map. box.dataset.still names the step: "c:Name", "p:Name|Province", "t:…".
  const NS = "http://www.w3.org/2000/svg";
  const [g0, , g2, g3] = geo, gkx = canStreet ? Math.cos((geo[1] + g3) / 2 * Math.PI / 180) : 1, gsx = canStreet ? W / ((g2 - g0) * gkx) : 1;
  const llXY = (lon, lat) => [X0 + (lon - g0) * gkx * gsx, Y0 + (g3 - lat) * gsx];
  const markPt = m => { try { const b = m.getBBox(), ctm = m.getCTM(), base = svg.getCTM(); let x = b.x + b.width / 2, y = b.y + b.height / 2;
    if (ctm && base) { const p = new DOMPoint(x, y).matrixTransform(base.inverse().multiply(ctm)); x = p.x; y = p.y; } return new DOMPoint(x, y); } catch (_) { return null; } };
  const banner = (name, more) => { let b = box.querySelector(".mzbanner"); if (!name) { if (b) b.remove(); return; }
    if (!b) { b = document.createElement("div"); b.className = "mzbanner"; box.appendChild(b); }
    const rng = box.mzRangeText ? box.mzRangeText() : ""; b.innerHTML = `Showing events in: <b>${esc(name)}</b>${more ? ` · ${esc(more)}` : ""}${rng ? ` | ${esc(rng)}` : ""}`; };
  // Marks outside the shapes (or farther than r map units from a point) fade; the rest stay.
  const fadeMarks = inside => { svg.querySelectorAll("[data-j], g.msym").forEach(m => { const p = markPt(m); m.classList.toggle("mzout", !!p && !inside(p)); }); };
  const stillClear = () => { svg.classList.remove("mzfocus", "mzpfocus"); svg.querySelectorAll(".mzfoc, .mzpf, .mzout").forEach(x => x.classList.remove("mzfoc", "mzpf", "mzout"));
    svg.querySelectorAll("g.mzprov, circle.mztown").forEach(x => x.remove()); box.dataset.still = ""; banner(""); };
  const inShapes = els => p => els.some(el => { try { return el.isPointInFill(p); } catch (_) { return true; } });
  // A country's provinces, drawn thin over the land (under the marks); fetched once if Piquet holds them.
  const drawProv = async (name, keep) => {
    let d; try { d = await api(`/api/provinces?c=${encodeURIComponent(name)}`); } catch (_) { return null; }
    if (!box.dataset.still.startsWith("c:" + name) && !box.dataset.still.startsWith("p:" + name + "|")) return null;
    svg.querySelectorAll("g.mzprov").forEach(x => x.remove());
    if (!d.held || !canStreet) return d;
    const g = document.createElementNS(NS, "g"); g.setAttribute("class", "mzprov");
    g.innerHTML = d.features.map(([pn, rings]) => `<path data-prov="${esc(pn)}" d="${rings.map(r => { let o = ""; for (let i = 0; i < r.length; i += 2) { const [x, y] = llXY(r[i], r[i + 1]); o += (i ? "L" : "M") + x.toFixed(1) + "," + y.toFixed(1); } return o + "Z"; }).join("")}"></path>`).join("");
    const lastLand = [...svg.querySelectorAll("path.ld, path.st, g[data-layer='admin1']")].pop(); if (lastLand) lastLand.after(g); else svg.prepend(g);
    if (keep) { const pf = g.querySelector(`[data-prov="${CSS.escape(keep)}"]`); if (pf) pf.classList.add("mzpf"); }
    box.mzProvSrc = d.source; return d;
  };
  const stillApply = async sel => {
    stillClear(); if (!sel) return;
    const kind = sel.slice(0, 2), rest = sel.slice(2);
    if (kind === "c:") { const els = [...svg.querySelectorAll(`[data-c="${CSS.escape(rest)}"]`)]; if (!els.length) return;
      box.dataset.still = sel; svg.classList.add("mzfocus"); els.forEach(x => x.classList.add("mzfoc")); fadeMarks(inShapes(els)); banner(rest);
      const d = await drawProv(rest); if (d && !d.held && d.known) provBanner(rest); return; }
    if (kind === "p:") { const [cn, pn] = rest.split("|"); const els = [...svg.querySelectorAll(`[data-c="${CSS.escape(cn)}"]`)];
      box.dataset.still = sel; svg.classList.add("mzfocus", "mzpfocus"); els.forEach(x => x.classList.add("mzfoc")); banner(pn, cn);
      await drawProv(cn, pn); const pf = svg.querySelector("g.mzprov path.mzpf"); fadeMarks(pf ? inShapes([pf]) : inShapes(els)); return; }
    if (kind === "t:") { const [tn, tx, ty, tr] = rest.split("|"); box.dataset.still = sel; svg.classList.add("mzfocus");
      const c = document.createElementNS(NS, "circle"); c.setAttribute("class", "mztown"); c.setAttribute("cx", tx); c.setAttribute("cy", ty); c.setAttribute("r", tr); svg.appendChild(c);
      fadeMarks(p => Math.hypot(p.x - +tx, p.y - +ty) <= +tr); banner(tn); }
  };
  box.addEventListener("mzback", e => { stillApply(e.detail.sel || "").then(() => box.mzEvCount && box.mzEvCount()); });
  // A double-click steps out one level: a town to its province, a province to its country, a country to this map's
  // whole ground, and no farther. The two clicks inside it are undone first.
  let dbl0 = null;
  svg.addEventListener("pointerdown", e => { if (e.detail <= 1) dbl0 = { n: nav.length, V: { ...V }, still: box.dataset.still || "" }; }, true);
  svg.addEventListener("dblclick", e => { e.preventDefault(); e.stopPropagation(); if (box.mzPlace || S.on) return;
    const was = dbl0 || { n: nav.length, V: { ...V }, still: box.dataset.still || "" }; dbl0 = null;
    while (nav.length > was.n) nav.pop();
    close();
    const p = nav.pop();
    if (p) { ease(p.V); stillApply(p.sel || "").then(() => box.mzEvCount && box.mzEvCount()); }
    else { ease({ x: 0, y: 0, k: 1 }); stillApply("").then(() => box.mzEvCount && box.mzEvCount()); }
    navBtns(); });
  const stillCountry = name => { const els = [...svg.querySelectorAll(`[data-c="${CSS.escape(name)}"]`)]; if (!els.length) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    els.forEach(el => { try { const b = el.getBBox(); x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height); } catch (_) {} });
    if (!isFinite(x0)) return;
    // A country that crosses the date line (Russia, Fiji) draws on both edges: the larger side is framed.
    if (x1 - x0 > W * .8) { const big = els.map(el => el.getBBox()).sort((a, b) => b.width * b.height - a.width * a.height)[0]; x0 = big.x; y0 = big.y; x1 = big.x + big.width; y1 = big.y + big.height; }
    zoomBox(x0, y0, x1 - x0, y1 - y0, .8); stillApply("c:" + name).then(() => box.mzEvCount && box.mzEvCount()); };
  const stillProv = async pv => { const cn = (box.dataset.still.match(/^[cp]:([^|]+)/) || [])[1]; if (!cn) return;
    const b = pv.getBBox(); zoomBox(b.x, b.y, b.width, b.height, .78); await stillApply(`p:${cn}|${pv.dataset.prov}`); if (box.mzEvCount) box.mzEvCount();
    const inside = [...svg.querySelectorAll("[data-j]")].filter(m => !m.classList.contains("mzout") && m.style.display !== "none");
    close(); box.dataset.sel = "p:" + pv.dataset.prov;
    if (inside.length) mzOpenMarks(box, inside, open); else open(esc(pv.dataset.prov), `<p class="small muted">No events on the map here for the layers and dates shown.</p>`, "province"); };
  // A town under the pointer (within a finger's reach) once a country or province is in view.
  const stillTown = (cx, cy) => { let best = null, bd = 14;
    svg.querySelectorAll(".cty.on").forEach(g => { const c = g.querySelector("circle"); if (!c) return; const r = c.getBoundingClientRect(), d = Math.hypot(r.left + r.width / 2 - cx, r.top + r.height / 2 - cy); if (d < bd) { bd = d; best = g; } });
    return best; };
  const stillTownGo = g => { const c = g.querySelector("circle"), x = +c.getAttribute("cx"), y = +c.getAttribute("cy"), r = 30 / 111.32 * gsx, name = g.textContent.trim();
    zoomBox(x - r, y - r, 2 * r, 2 * r, .9); stillApply(`t:${name}|${x}|${y}|${r.toFixed(2)}`).then(() => box.mzEvCount && box.mzEvCount()); };

  // ---- Hover (pointer devices only, as ACLED's map): what is under the pointer gets a bold edge and a small tag with
  // its name and how many events the shown layers have there. Nothing opens on hover; a click does that.
  if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
    const tag = document.createElement("div"); tag.className = "mztag"; tag.hidden = true; box.appendChild(tag);
    const counts = new Map(); let hovEls = [], hovRaf = 0, hovEv = null, hovKey = "";
    const shown = () => [...svg.querySelectorAll("[data-j]")].filter(m => m.style.display !== "none" && !m.classList.contains("mzfilt") && !m.closest("[data-layer]")?.classList.contains("off"));
    const countIn = (key, els) => { const hit = counts.get(key); if (hit && Date.now() - hit[0] < 60000) return hit[1];
      const test = inShapes(els), n = shown().reduce((a, m) => { const p = markPt(m); return a + (p && test(p) ? mzCount(m) : 0); }, 0); counts.set(key, [Date.now(), n]); return n; };
    const unhov = () => { hovEls.forEach(x => x.classList.remove("mzhov")); hovEls = []; hovKey = ""; tag.hidden = true; };
    const hov = () => { hovRaf = 0; const e = hovEv; if (!e || box.classList.contains("mzstreet")) { unhov(); return; }
      const near = mzNear(svg, e.clientX, e.clientY, 8);
      let els = [], text = "";
      if (near.length) { els = near; let J = {}; try { J = JSON.parse(near[0].dataset.j); } catch (_) {}
        text = `<b>${esc(J.k || "Mark")}</b>${near.length > 1 ? ` · ${near.length} here` : J.h ? ` · ${esc(String(J.h).slice(0, 80))}` : ""}`; }
      else { const pv = e.target.closest && e.target.closest("g.mzprov path"), c = !pv && e.target.closest && e.target.closest("[data-c]");
        if (pv) { els = [pv]; const n = countIn("p:" + pv.dataset.prov, [pv]); text = `<b>${esc(pv.dataset.prov)}</b> · Number of events: ${n.toLocaleString()}`; }
        else if (c) {
          // The same country as the last frame: its shapes and count are kept, only the tag moves.
          if (hovKey === "c:" + c.dataset.c && hovEls.length) { els = hovEls; text = tag.innerHTML; }
          else { els = [...svg.querySelectorAll(`[data-c="${CSS.escape(c.dataset.c)}"]`)]; const n = countIn("c:" + c.dataset.c, els); text = `<b>${esc(c.dataset.c)}</b> · Number of events: ${n.toLocaleString()}`; } } }
      if (!els.length) { unhov(); return; }
      if (els[0] !== hovEls[0]) { unhov(); hovEls = els; els.forEach(x => x.classList.add("mzhov")); }
      hovKey = near.length ? "" : (els[0].dataset && els[0].dataset.c ? "c:" + els[0].dataset.c : "");
      const R = box.getBoundingClientRect(); tag.innerHTML = text; tag.hidden = false;
      const x = Math.min(R.width - tag.offsetWidth - 4, e.clientX - R.left + 14), y = Math.max(4, e.clientY - R.top - tag.offsetHeight - 10);
      tag.style.left = Math.max(4, x) + "px"; tag.style.top = y + "px"; };
    svg.addEventListener("pointermove", e => { if (e.pointerType !== "mouse" && e.pointerType !== "pen") return; hovEv = e; if (!hovRaf) hovRaf = requestAnimationFrame(hov); });
    svg.addEventListener("pointerleave", () => { hovEv = null; unhov(); });
    // Layers or dates changing what shows: the counts are worked out again.
    box.addEventListener("click", () => counts.clear(), true);
  }

  svg.addEventListener("click", async e => {
    // A tool waiting for a place (Blast rings): this tap is the place, not a pick.
    if (box.mzPlace) { const [ux, uy] = at(e.clientX, e.clientY), [lon, lat] = mzLonLat(geo, W, ux, uy), f = box.mzPlace; box.mzPlace = null; f(lat, lon); return; }
    const near = mzNear(svg, e.clientX, e.clientY, e.pointerType === "touch" || matchMedia("(pointer: coarse)").matches ? 16 : 8);
    const zones = near.length ? [] : mzZonesAt(svg, e.clientX, e.clientY);
    if (S.on) { if (near.length) selMark(near[0]); else { const c0 = e.target.closest("[data-c]"); if (c0) selCountry(c0.dataset.c, c0); else if (zones.length) selZone(zones[0][0], zones[0][1]); } return; }
    if (zones.length && !e.target.closest("[data-c]")) { const key = "z:" + zones.map(z => z[1].h).join("|"); if (box.dataset.sel === key) { close(); return; }
      close(); box.dataset.sel = key; zones.forEach(([p]) => { const hl = p.cloneNode(false); hl.removeAttribute("data-zj"); hl.setAttribute("class", "mzhl mzzone"); p.after(hl); });
      open(zones.length === 1 ? esc(zones[0][1].k || "Zone") : `${zones.length} zones here`, zones.map(z => mzMark(z[1])).join("")); return; }
    const iswHits = near.length || zones.length ? [] : mzIswAt(svg, geo, W, e.clientX, e.clientY);
    if (iswHits.length) { const key = "i:" + iswHits.map(h => h.d).join("|"); if (box.dataset.sel === key) { close(); return; }
      close(); box.dataset.sel = key; const last = [...svg.querySelectorAll("path.isw")].pop();
      iswHits.forEach(h => { const hl = document.createElementNS("http://www.w3.org/2000/svg", "path"); hl.setAttribute("d", h.d); hl.setAttribute("fill-rule", "evenodd"); hl.setAttribute("class", "mzhl mzzone"); last.after(hl); });
      mzIswOpen(open, iswHits, iswHits[0].ll); return; }
    if (near.length) { const key = near.map(m => m.dataset.j).join("|"); if (box.dataset.sel === key) { close(); return; }
      close(); box.dataset.sel = key; near.forEach(m => m.classList.add("mzpick")); mzOpenMarks(box, near, open); return; }
    // The still map's next step in: a town in view, then a province of the country in view.
    if (box.dataset.still) { const tw = stillTown(e.clientX, e.clientY); if (tw) { close(); stillTownGo(tw); return; } }
    const pv = e.target.closest("g.mzprov path");
    if (pv) { stillProv(pv); return; }
    const c = e.target.closest("[data-c]");
    if (!c) { if (e.target === svg || e.target.matches(".sea")) close(); return; }
    const name = c.dataset.c; if (box.dataset.sel === name && box.dataset.still === "c:" + name) { close(); return; }
    if (box.dataset.still !== "c:" + name) stillCountry(name);
    const zonesHere = mzZonesAt(svg, e.clientX, e.clientY);
    close(); box.dataset.sel = name; selEl = c;
    const hl = c.cloneNode(false); hl.removeAttribute("data-c"); hl.removeAttribute("style"); hl.setAttribute("class", "mzhl");
    const lastLand = [...svg.querySelectorAll("path.ld, path.st")].pop(); lastLand.after(hl);
    const card = open(flag(name) + esc(name), loaderHtml(), "country");
    const [tx, ty] = at(e.clientX, e.clientY), [tlon, tlat] = mzLonLat(geo, W, tx, ty);
    let d; try { d = await api(`/api/mapcountry?c=${encodeURIComponent(name)}&lat=${tlat.toFixed(4)}&lon=${tlon.toFixed(4)}`); } catch (err) { if (box.dataset.sel === name) card.querySelector(".mzcb").innerHTML = `<p class="small err">${esc(err.message)}</p>`; return; }
    if (box.dataset.sel !== name) return;
    if (d.name !== name || d.state) card.querySelector(".mzch b").innerHTML = mzCardTitle(d);
    card.querySelector(".mzcb").innerHTML = mzCardBody(d, zonesHere);
    // Zoom to it: the state tapped when there is one (its country is already in view), else the country.
    box.mzFit = mzStateFit(box, d);
    // On the world map the region's card is one press away (the still map goes straight to the country).
    if (isWorld) card.querySelector(".mzcb").insertAdjacentHTML("afterbegin", `<div class="row small"><button type="button" class="small ghost" data-mzrg="${esc(name)}">Its region</button></div>`);
    provOffer(card, name);
  });
  box.addEventListener("click", ev => { const b = ev.target.closest(".mzcard [data-mzrg]"); if (!b) return; ev.stopPropagation(); regionCard(b.dataset.mzrg); });
  // The step in past a country needs its states or provinces: when Piquet does not hold them, the banner offers them
  // for every country on this map at once (one estimate, one approval), so each country can be clicked into after.
  async function provBanner(name) {
    if (!canStreet || typeof accCan !== "function" || !accCan("settings")) return;
    const b = box.querySelector(".mzbanner"); if (!b || b.querySelector("[data-mzprovall]")) return;
    const names = [...new Set([...svg.querySelectorAll("path[data-c]")].map(p => p.dataset.c))];
    let st; try { st = await api("/api/provinces/status"); } catch (_) { return; }
    const want = [...new Set([name, ...names.filter(c => (st.missing || []).includes(c))])];
    b.insertAdjacentHTML("beforeend", ` <button type="button" class="small" data-mzprovall>Get states and provinces</button>`);
    b.querySelector("[data-mzprovall]").onclick = async ev => { ev.stopPropagation(); if (!await askData("provinces", { c: want.join("|") }, null, "Get")) return;
      try { await post("/api/provinces/get", { countries: want }); } catch (e) { toast(e.message); return; }
      ev.target.disabled = true; ev.target.textContent = "Getting…";
      for (let i = 0; i < 150; i++) { await new Promise(r => setTimeout(r, 2000)); let s2; try { s2 = await api("/api/provinces/status"); } catch (_) { break; }
        if (!s2.job.run) { if (s2.job.error) toast(s2.job.error); break; } }
      if (box.dataset.still) stillApply(box.dataset.still); };
  }
  // A country whose provinces Piquet does not hold yet: its card offers them (after the estimate), for the next step in.
  async function provOffer(card, name) {
    if (!canStreet || typeof accCan !== "function" || !accCan("settings")) return;
    let d; try { d = await api(`/api/provinces?c=${encodeURIComponent(name)}`); } catch (_) { return; }
    if (d.held || !d.known || !card.isConnected) return;
    card.querySelector(".mzcb").insertAdjacentHTML("afterbegin", `<div class="row small"><button type="button" class="small" data-mzprovget>Get its provinces</button><span class="muted">for clicking in to a province</span></div>`);
    card.querySelector("[data-mzprovget]").onclick = async ev => { ev.stopPropagation(); if (!await askData("provinces", { c: name }, null, "Get")) return;
      try { await post("/api/provinces/get", { countries: [name] }); } catch (e) { toast(e.message); return; }
      ev.target.disabled = true; ev.target.textContent = "Getting…";
      for (let i = 0; i < 90; i++) { await new Promise(r => setTimeout(r, 2000)); let st; try { st = await api("/api/provinces/status"); } catch (_) { break; }
        if (!st.job.run) { if (st.job.error) toast(st.job.error); break; } }
      if (box.dataset.still) stillApply(box.dataset.still); if (ev.target.isConnected) ev.target.closest(".row").remove(); };
  }

  // A world map zoomed far out picks a region; closer in, a country (K7). A country in the region's list opens its card.
  const isWorld = geo.length === 4 && geo[2] - geo[0] >= 300;
  async function regionCard(name) {
    close(); box.dataset.sel = "r:" + name;
    const card = open(`${typeof flag === "function" ? flag(name) : ""}${esc(name)}`, loaderHtml(), "region");
    let d; try { d = await api(`/api/mapregion?c=${encodeURIComponent(name)}`); } catch (err) { card.querySelector(".mzcb").innerHTML = `<p class="small err">${esc(err.message)}</p>`; return; }
    if (box.dataset.sel !== "r:" + name || !card.isConnected) return;
    card.querySelector(".mzch b").innerHTML = esc(d.region || name) + `<span class="mzck"> · region</span>`;
    card.querySelector(".mzcb").innerHTML = mzRegionBody(d);
  }
  box.mzRegion = regionCard;
  box.addEventListener("click", async ev => { const r = ev.target.closest(".mzcard [data-mzrc]"); if (!r || ev.target.closest("a")) return; ev.stopPropagation();
    const name = r.dataset.mzrc; close(); box.dataset.sel = name; const card = open(flag(name) + esc(name), loaderHtml(), "country");
    let d; try { d = await api(`/api/mapcountry?c=${encodeURIComponent(name)}`); } catch (err) { card.querySelector(".mzcb").innerHTML = `<p class="small err">${esc(err.message)}</p>`; return; }
    if (box.dataset.sel !== name || !card.isConnected) return; card.querySelector(".mzch b").innerHTML = mzCardTitle(d); card.querySelector(".mzcb").innerHTML = mzCardBody(d); });

  // Select: tap several countries and marks, each kept highlighted, then send them all to a bar or to Compare.
  const S = { on: false, items: new Map() };
  const selKey = (t, k) => t + ":" + k;
  const selOutlines = () => { if (!box.mzMl) return; const rings = [...S.items.values()].filter(x => x.outline).flatMap(x => x.outline).filter(r => Array.isArray(r) && Array.isArray(r[0]));
    const ml2 = box.mzMl, data = { type: "FeatureCollection", features: rings.map(r => ({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [r] } })) };
    try { const src = ml2.getSource("mzsels"); if (src) src.setData(data); else if (ml2.isStyleLoaded()) { ml2.addSource("mzsels", { type: "geojson", data });
      const ac = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#2F5BD3";
      ml2.addLayer({ id: "mzsels", type: "fill", source: "mzsels", paint: { "fill-color": ac, "fill-opacity": .18 } }); ml2.addLayer({ id: "mzsels-edge", type: "line", source: "mzsels", paint: { "line-color": ac, "line-width": 2.5 } }); } } catch (_) {} };
  const selBar = () => {
    let bar = box.querySelector(".mzselbar");
    if (!S.on) { if (bar) bar.remove(); return; }
    if (!bar) { bar = document.createElement("div"); bar.className = "mzselbar"; box.appendChild(bar); }
    const n_ = S.items.size, can = [...S.items.values()].filter(x => x.pop).length;
    bar.innerHTML = `<b>${n_ ? `${n_} selected` : "Tap countries and marks to select them"}</b><span class="spacer"></span>
      ${n_ ? `<button type="button" class="small" data-mzs="R">Right bar</button>
      <button type="button" class="small" data-mzs="cmp"${can >= 2 ? "" : " disabled title=\"Pick two or more countries, theaters, commands or events\""}>Compare${can >= 2 ? ` ${can}` : ""}</button><button type="button" class="small ghost" data-mzs="clear">Clear</button>` : ""}
      <button type="button" class="small primary" data-mzs="done">Done</button>`;
  };
  const selPopOf = J => J.ev ? ["event", J.ev, J.h || "Event"] : J.cm && J.cm.startsWith("e:") ? ["event", J.cm.slice(2), (typeof CM !== "undefined" && CM.byKey && CM.byKey[J.cm] || {}).title || "Event"] : J.th ? ["theater", J.th, J.h || J.th] : J.com ? ["command", J.com, J.h || J.com] : null;
  function selMark(m) {
    let J = {}; try { J = JSON.parse(m.dataset.j); } catch (_) {}
    const k = selKey("m", m.dataset.j);
    if (S.items.has(k)) { S.items.delete(k); box.querySelectorAll(".mzsel").forEach(x => { if (x.dataset.j === m.dataset.j) x.classList.remove("mzsel"); }); }
    else { S.items.set(k, { J, pop: selPopOf(J) }); box.querySelectorAll("[data-j]").forEach(x => { if (x.dataset.j === m.dataset.j) x.classList.add("mzsel"); }); }
    selBar();
  }
  function selCountry(name, el, outline) {
    const k = selKey("c", name);
    if (S.items.has(k)) { S.items.delete(k); svg.querySelectorAll(`.mzhl.mzselc[data-selc="${CSS.escape(name)}"]`).forEach(x => x.remove()); }
    else { S.items.set(k, { name, pop: ["country", name, name], outline: outline || null });
      const c = el || svg.querySelector(`[data-c="${CSS.escape(name)}"]`);
      if (c) { const hl = c.cloneNode(false); hl.removeAttribute("data-c"); hl.removeAttribute("style"); hl.setAttribute("class", "mzhl mzselc"); hl.dataset.selc = name;
        const lastLand = [...svg.querySelectorAll("path.ld, path.st")].pop(); (lastLand || c).after(hl); } }
    selOutlines(); selBar();
  }
  function selZone(p, J) {
    const k = selKey("z", J.h);
    if (S.items.has(k)) { S.items.delete(k); svg.querySelectorAll(`.mzselc[data-selz="${CSS.escape(J.h)}"]`).forEach(x => x.remove()); }
    else { S.items.set(k, { J, pop: null, outline: p ? null : (J._rings || null) });
      if (p) { const hl = p.cloneNode(false); hl.removeAttribute("data-zj"); hl.setAttribute("class", "mzhl mzselc"); hl.dataset.selz = J.h; p.after(hl); } }
    selOutlines(); selBar();
  }
  function selMode(on) {
    S.on = on; close();
    const b = box.querySelector('[data-mzb="sel"]'); if (b) b.setAttribute("aria-pressed", String(on));
    box.classList.toggle("mzselon", on);
    if (!on) { S.items.clear(); box.querySelectorAll(".mzsel").forEach(x => x.classList.remove("mzsel")); svg.querySelectorAll(".mzselc").forEach(x => x.remove()); selOutlines(); }
    selBar();
  }
  box.addEventListener("click", async ev => {
    const b = ev.target.closest(".mzselbar [data-mzs]"); if (!b) return; ev.stopPropagation();
    const a = b.dataset.mzs, items = [...S.items.values()];
    if (a === "done") { selMode(false); return; }
    if (a === "clear") { selMode(false); selMode(true); return; }
    if (a === "L" || a === "R") {
      for (const x of items) {
        if (x.pop) await popOut(x.pop[0], x.pop[1], x.pop[2], a);
        else if (typeof SB !== "undefined") { SB.col[a] = false; SB.cards.push({ id: "sc" + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), bar: a, title: esc(x.J.k || "Mark"), html: mzMark(x.J) }); }
      }
      if (typeof sbStore === "function") { sbStore(); sbDraw(); }
      toast(`${items.length} sent to the right bar`); selMode(false); return;
    }
    if (a === "cmp") {
      const ps = items.filter(x => x.pop);
      for (const x of ps) await popOut(x.pop[0], x.pop[1], x.pop[2]);
      POP.list.forEach(p => { p.linked = ps.some(x => x.pop[0] === p.kind && x.pop[1] === p.key); popDraw(p); });
      popStore(); popCompare(); selMode(false);
    }
  });

  // The still map takes no drags, wheel, pinch or double taps: the page scrolls past it, and clicks do the zooming.
  // A tap still turns it "on" (for the street map's gestures when Street is picked).
  svg.addEventListener("pointerdown", e => { if (!e.button) arm(); });
  box.mzStreetOff = () => { if (ml) { ml.remove(); ml = null; box.mzMl = null; box.mzAddStreet = null; box.querySelectorAll(".mzsm").forEach(x => x.remove()); box.classList.remove("mzstreet"); box.mzFreed = true; } };
  // Given back while off screen: the street map again once the map is shown (it was on when it was given back).
  new IntersectionObserver(es => es.forEach(en => { if (en.isIntersecting && box.mzFreed && mzStreetOf(box) && canStreet) { box.mzFreed = false; street(true); } })).observe(box);
  // Zoomed onto a spot and a radius in metres (a tool's rings), on whichever map is showing.
  box.mzFitTo = (lat, lon, m) => {
    const d = m * 1.25 / 111320, dl = d / Math.cos(lat * Math.PI / 180);
    if (ml) { ml.fitBounds([[lon - dl, lat - d], [lon + dl, lat + d]], { padding: 10, maxZoom: 16 }); return; }
    if (!canStreet) return;
    const [lon0, , lon1, lat1] = geo, kx = Math.cos((geo[1] + lat1) / 2 * Math.PI / 180), sx = W / ((lon1 - lon0) * kx);
    const x = (lon - lon0) * kx * sx, y = (lat1 - lat) * sx, r = Math.max(2, d * sx), k = Math.min(W, H) / (2 * r);
    // Too small to see on the plain map even at its closest: the street map goes down to the street.
    if (k > MZ_MAX) { street(true).then(() => { if (ml) ml.once("idle", () => box.mzFitTo(lat, lon, m)); }); return; }
    nav.push({ V: { ...V }, sel: box.dataset.still || "" }); ease({ k, x: x - W / k / 2, y: y - H / k / 2 });
  };
  // A spot's coordinates: a pin there (on whichever map is showing) and its card, MGRS, decimal degrees and DMS.
  let pinMk = null;
  box.mzPin = async (lat, lon, fly) => {
    try { await mgLoad(); } catch (_) {}
    svg.querySelectorAll(".mzpin").forEach(x => x.remove()); if (pinMk) { pinMk.remove(); pinMk = null; }
    if (canStreet) { const [lon0, , lon1, lat1] = geo, kx = Math.cos((geo[1] + lat1) / 2 * Math.PI / 180), sx = W / ((lon1 - lon0) * kx);
      const NS = "http://www.w3.org/2000/svg", c = document.createElementNS(NS, "circle");
      c.setAttribute("cx", (X0 + (lon - lon0) * kx * sx).toFixed(2)); c.setAttribute("cy", (Y0 + (lat1 - lat) * sx).toFixed(2)); c.setAttribute("r", "5"); c.setAttribute("class", "mzpin"); svg.appendChild(c); }
    if (ml && window.maplibregl) { const d = document.createElement("div"); d.className = "mzpinm"; pinMk = new window.maplibregl.Marker({ element: d }).setLngLat([lon, lat]).addTo(ml); }
    if (fly) box.mzFitTo(lat, lon, 4000);
    const c = box.querySelector(".mzcard"); if (c) c.remove(); box.dataset.sel = "";
    open("Coordinates", mzCoordCard(lat, lon), "coord");
  };
  // Tap and hold (or right-click) anywhere on a map: that spot's coordinates.
  const hold = (el, toLL) => { let t = null, x0 = 0, y0 = 0;
    el.addEventListener("touchstart", e => { if (e.touches.length !== 1) { clearTimeout(t); return; } x0 = e.touches[0].clientX; y0 = e.touches[0].clientY;
      t = setTimeout(() => { t = null; const ll = toLL(x0, y0); if (ll) { hush(500); box.mzPin(ll[0], ll[1]); } }, 550); }, { passive: true });
    el.addEventListener("touchmove", e => { if (t && Math.hypot(e.touches[0].clientX - x0, e.touches[0].clientY - y0) > 8) { clearTimeout(t); t = null; } }, { passive: true });
    el.addEventListener("touchend", () => { clearTimeout(t); t = null; });
    el.addEventListener("contextmenu", e => { const ll = toLL(e.clientX, e.clientY); if (!ll) return; e.preventDefault(); box.mzPin(ll[0], ll[1]); }); };
  if (canStreet) hold(svg, (cx, cy) => { const [ux, uy] = at(cx, cy), [lon, lat] = mzLonLat(geo, W, ux, uy); return [lat, lon]; });
  box.mzHoldStreet = el => hold(el, (cx, cy) => { if (!ml) return null; const r = el.getBoundingClientRect(), ll = ml.unproject([cx - r.left, cy - r.top]); return [ll.lat, ll.lng]; });
  // For a page driving its map (the CIP page): a card opened from outside, and the whole map again.
  box.mzShow = (title, body) => { close(); return open(title, body); };
  box.mzAll = () => { if (ml) mzHome(ml, geo); else box.mzReset(); };
  box.mzRestreet = () => { if (ml) { street(false); street(true); } };
  mzEvents(box, svg);
  mzSym(svg).then(() => mzFade(box));
  mzBoxes.add(box);
  // Picked once, the street map opens on every map that can show it, until Plain is picked.
  if (mzStreetOf(box) && canStreet) street(true);
}
// ---- The still map's events box and filters, as ACLED's monitor lays them out: the box at the foot counts the
// events shown in the country, province or town in view, by ACLED's groups, with the total and civilian fatalities;
// Filters opens the panel: All events or Attacks on infrastructure, a date range, a subset, events outside the area
// shown or hidden, and the territorial control lines. All of it filters what the map already holds (no downloads).
// Choices are kept for each map on this device.
const MZ_EV_CATS = [["battles", "Battles", "#4FA8E8"], ["air", "Air strikes", "#8B1538"], ["drone", "Drone strikes", "#F5A623"], ["shelling", "Shelling attacks", "#1E8C78"],
  ["explosive", "Other (explosive)", "#D2645A"], ["civilians", "Violence against civilians", "#2C4A6E"], ["protest", "Protests and riots", "#9AA4B1"], ["strategic", "Strategic developments", "#C9B79C"]];
const MZ_SUBSETS = [["", "Show all"], ["civ", "Violence targeting civilians"], ["airdrone", "Air and drone strikes"], ["clash", "Armed clashes"], ["shell", "Shelling events"]];
function mzEvents(box, svg) {
  const ac = () => [...svg.querySelectorAll('[data-mk^="acled-"]')], inc = () => [...svg.querySelectorAll('[data-layer="incidents"] [data-j]')];
  if (!ac().length && !inc().length) return;
  const key = "piquet.mzev:" + ((box.closest(".tmap") || {}).dataset?.src || svg.dataset.box || "map");
  let F = { tab: "all", from: "", to: "", sub: "", out: "show", front: true, open: false };
  try { F = Object.assign(F, JSON.parse(localStorage.getItem(key) || "{}")); } catch (_) {}
  const keep = () => { try { localStorage.setItem(key, JSON.stringify(F)); } catch (_) {} };
  const days = ac().map(m => m.dataset.d).filter(Boolean).sort(), d0 = days[0] || "", d1 = days[days.length - 1] || "";
  const fmt = d => { if (!d) return ""; const t = new Date(d + "T12:00:00Z"); return t.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }); };
  box.mzRangeText = () => d0 ? `${fmt(F.from || d0)} – ${fmt(F.to || d1)}` : "";
  const subOk = (cat, m) => !F.sub || (F.sub === "civ" ? cat === "civilians" || m.dataset.cv : F.sub === "airdrone" ? cat === "air" || cat === "drone" : F.sub === "clash" ? cat === "battles" : cat === "shelling");
  const apply = () => {
    ac().forEach(m => { const cat = m.dataset.mk.slice(6), d = m.dataset.d || "";
      const ok = (F.tab !== "infra" || m.dataset.inf) && (!F.from || d >= F.from) && (!F.to || d <= F.to) && subOk(cat, m);
      m.classList.toggle("mzfilt", !ok); });
    svg.classList.toggle("mzhideout", F.out === "hide"); svg.classList.toggle("mznofront", !F.front);
    count(); };
  const foot = document.createElement("div"); foot.className = "mzevbox"; box.appendChild(foot);
  const panel = document.createElement("div"); panel.className = "mzevpanel"; panel.hidden = !F.open; box.appendChild(panel);
  const fb = document.createElement("button"); fb.type = "button"; fb.className = "mzevbtn"; fb.textContent = "Filters"; fb.setAttribute("aria-expanded", String(!!F.open)); box.appendChild(fb);
  fb.onclick = e => { e.stopPropagation(); F.open = panel.hidden; panel.hidden = !F.open; fb.setAttribute("aria-expanded", String(F.open)); keep(); };
  const live = m => m.style.display !== "none" && !m.classList.contains("mzfilt") && !m.classList.contains("mzout");
  const count = () => {
    const where = (box.querySelector(".mzbanner b") || {}).textContent || "this map";
    const by = {}; let total = 0, civf = 0; ac().filter(live).forEach(m => { const c = m.dataset.mk.slice(6); by[c] = (by[c] || 0) + 1; total++; if (m.dataset.cv) civf += +m.dataset.f || 0; });
    const ni = inc().filter(live).length;
    foot.innerHTML = `<div class="mzevh">Events (${esc(where)})</div>${ac().length ? MZ_EV_CATS.filter(([c]) => by[c] || ["battles", "air", "drone", "shelling", "explosive", "civilians"].includes(c)).map(([c, l, col]) =>
      `<div class="mzevr"><i style="background:${col}"></i><span>${l}</span><b>${(by[c] || 0).toLocaleString()}</b></div>`).join("") + `<div class="mzevr mzevt"><span>Total</span><b>${total.toLocaleString()}</b></div><div class="mzevr"><span>Civilian fatalities</span><b>${civf.toLocaleString()}</b></div>` : ""}
      ${ni || !ac().length ? `<div class="mzevr"><span>News incidents</span><b>${ni.toLocaleString()}</b></div>` : ""}`;
    const b = box.querySelector(".mzbanner"); if (b && box.mzRangeText) { const t = b.innerHTML.split(" | ")[0]; b.innerHTML = t + (box.mzRangeText() ? " | " + esc(box.mzRangeText()) : ""); } };
  box.mzEvCount = count;
  panel.innerHTML = `${ac().length ? `<div class="seg mzevtabs" role="group"><button type="button" data-evtab="all">All events</button><button type="button" data-evtab="infra">Attacks on infrastructure</button></div>
    <div class="mzevg"><b class="small">Select date range</b><div class="row"><label class="small">From<input type="date" data-evd="from" min="${d0}" max="${d1}"></label><label class="small">To<input type="date" data-evd="to" min="${d0}" max="${d1}"></label></div>
    <button type="button" class="linkish small" data-evreset>Reset to default</button></div>
    <div class="mzevg"><b class="small">Select subset</b>${MZ_SUBSETS.map(([k, l]) => `<button type="button" class="mzevsub" data-evsub="${k}">${l}</button>`).join("")}</div>` : ""}
    <div class="mzevg"><b class="small">Events outside the area</b><div class="seg" role="group"><button type="button" data-evout="show">Show</button><button type="button" data-evout="hide">Hide</button></div></div>
    ${svg.querySelector(".isw") ? `<label class="small"><input type="checkbox" data-evfront> Show territorial control lines</label>` : ""}`;
  const sync = () => { panel.querySelectorAll("[data-evtab]").forEach(b => b.classList.toggle("on", b.dataset.evtab === F.tab));
    panel.querySelectorAll("[data-evsub]").forEach(b => b.classList.toggle("on", b.dataset.evsub === F.sub));
    panel.querySelectorAll("[data-evout]").forEach(b => b.classList.toggle("on", b.dataset.evout === F.out));
    panel.querySelectorAll("[data-evd]").forEach(i => { i.value = F[i.dataset.evd] || (i.dataset.evd === "from" ? d0 : d1); });
    const fr = panel.querySelector("[data-evfront]"); if (fr) fr.checked = !!F.front; };
  panel.addEventListener("click", e => { e.stopPropagation(); const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.evtab) F.tab = b.dataset.evtab; else if (b.dataset.evsub != null) F.sub = b.dataset.evsub; else if (b.dataset.evout) F.out = b.dataset.evout;
    else if (b.hasAttribute("data-evreset")) { F.from = ""; F.to = ""; F.sub = ""; F.tab = "all"; }
    keep(); sync(); apply(); });
  panel.addEventListener("change", e => { const i = e.target; if (i.dataset.evd) F[i.dataset.evd] = i.value === (i.dataset.evd === "from" ? d0 : d1) ? "" : i.value; else if (i.hasAttribute("data-evfront")) F.front = i.checked; keep(); apply(); });
  sync(); apply();
}
// A map's box gone from the page (its view redrawn) frees its street map: browsers allow only a few WebGL maps at once.
const mzBoxes = new Set();
const MZ_MAX_GL = 6;
let mzGL = null;
// Whether this browser can draw WebGL at all (asked once): only then is "no WebGL" the reason a street map fails.
function mzWebGL() {
  if (mzGL === null) { try { const c = document.createElement("canvas"); mzGL = !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (_) { mzGL = false; } }
  return mzGL;
}
// Street maps on maps not on screen give their WebGL context back, the oldest first, until at most keep are left.
function mzFreeHidden(except, keep) {
  const live = [...mzBoxes].filter(b => b !== except && b.mzMl);
  const hidden = live.filter(b => !b.isConnected || !b.offsetParent || b.getBoundingClientRect().bottom < 0 || b.getBoundingClientRect().top > innerHeight);
  for (const b of hidden) { if (live.filter(x => x.mzMl).length <= keep) break; b.mzStreetOff(); }
}
// The zoom at which the whole world (512 px square at zoom 0) fills a street map's box, never smaller.
const mzWorldZoom = el => Math.max(0, Math.log2(Math.max(el.clientWidth || 512, el.clientHeight || 512) / 512));
// Back to a map's whole ground: the world by centre and zoom, any other ground by its bounds.
function mzHome(ml, geo) {
  if (geo[2] - geo[0] >= 300) { const c = ml.getContainer(), z = mzWorldZoom(c); ml.setMinZoom(z); ml.easeTo({ center: [0, 25], zoom: z }); }
  else ml.fitBounds([[geo[0], geo[1]], [geo[2], geo[3]]], { padding: 4 });
}
function mzSweep() { mzBoxes.forEach(b => { if (!b.isConnected) { b.mzStreetOff(); mzBoxes.delete(b); } }); }

// ISW's assessed ground. A tap inside an area finds the ring it fell in (the smallest holding the point, less its holes);
// the plain map reads the rings from the path, the street map from the polygons kept when its areas were copied (mzStreetAreas).
function mzRingKm2(r) {
  const lat0 = r.reduce((a, p) => a + p[1], 0) / r.length * Math.PI / 180, kx = 111.32 * Math.cos(lat0), ky = 110.57; let a = 0;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += (r[j][0] * kx) * (r[i][1] * ky) - (r[i][0] * kx) * (r[j][1] * ky);
  return Math.abs(a) / 2;
}
function mzPolyKm2(rings) { return Math.max(0, mzRingKm2(rings[0]) - rings.slice(1).reduce((a, r) => a + mzRingKm2(r), 0)); }
function mzIswAt(svg, geo, W, cx, cy) {
  const out = [];
  svg.querySelectorAll("path.isw[data-isw]").forEach(p => { const g = p.closest("[data-layer]"); if ((g && g.style.display === "none") || p.style.display === "none") return;
    const m = p.getScreenCTM(); if (!m) return; const pt = new DOMPoint(cx, cy).matrixTransform(m.inverse());
    try { if (!p.isPointInFill(pt)) return; } catch (_) { return; }
    let J; try { J = JSON.parse(p.dataset.isw); } catch (_) { return; }
    const subs = (p.getAttribute("d") || "").split("M").map(x => x.replace(/Z\s*$/i, "").trim()).filter(Boolean),
      rings = subs.map(x => x.split(/\s+/).map(q => q.split(",").map(Number)).filter(q => q.length === 2 && q.every(Number.isFinite))), P = [pt.x, pt.y];
    const area = r => Math.abs(r.reduce((a, q, i) => { const o = r[(i + 1) % r.length]; return a + q[0] * o[1] - o[0] * q[1]; }, 0));
    const holders = rings.map((r, i) => i).filter(i => rings[i].length >= 3 && mzInside(P, rings[i])).sort((a, b) => area(rings[a]) - area(rings[b])); if (!holders.length) return;
    const i = holders[0], kids = rings.map((r, k) => k).filter(k => k !== i && rings[k].length >= 3 && mzInside(rings[k][0], rings[i])),
      holes = kids.filter(k => !kids.some(o => o !== k && mzInside(rings[k][0], rings[o])));
    const ll = [i, ...holes].map(k => rings[k].map(([x, y]) => mzLonLat(geo, W, x, y)));
    out.push({ J, km: mzPolyKm2(ll), d: [i, ...holes].map(k => "M" + subs[k] + "Z").join(""), ll: mzLonLat(geo, W, pt.x, pt.y) }); });
  return out.reverse();
}
// The card for the areas under a tap: what each is, ISW's date, its size, and the sources, each a link. The country the
// point lies in is filled in from the server and carries a button to its own card.
function mzIswBody(hits) {
  const today = new Date().setHours(0, 0, 0, 0), kmf = v => Math.round(v).toLocaleString("en");
  return `<div data-iswc class="small"></div>` + hits.map(h => { const J = h.J, days = J.pub ? Math.round((today - new Date(J.pub + "T00:00:00").getTime()) / 864e5) : null;
    const chg = J.gain != null ? `<div class="small">Latest change, ${esc(J.pub)}: +${kmf(J.gain)} km² gained, ${kmf(J.loss || 0)} km² lost${J.prev ? ` (against ${esc(J.prev)})` : ""}</div>` : "";
    return `<div class="mzm"><b>${esc(J.t)}</b><div class="small muted">${esc(J.l)}</div>
      <div class="small">ISW's date: ${esc(J.pub || "not given")}${days != null && days >= 0 ? ` · ${days === 0 ? "today" : days === 1 ? "1 day before today" : days + " days before today"}` : ""}</div>
      <div class="small">Size: ${kmf(h.km)} km²</div>${chg}
      <div class="small"><b>Sources</b></div><ul class="small mzsrc">${J.a ? `<li><a href="${esc(J.a)}" target="_blank" rel="noopener noreferrer">ISW's assessment for that date ↗</a></li>` : ""}
      <li><a href="${esc(J.m)}" target="_blank" rel="noopener noreferrer">ISW and CTP's interactive map ↗</a></li><li>ISW and AEI's Critical Threats Project</li></ul></div>`; }).join("");
}
function mzIswOpen(open, hits, ll) {
  const card = open(hits.length === 1 ? esc(hits[0].J.t) : `${hits.length} areas here`, mzIswBody(hits), "isw");
  api(`/api/mapcountry?lat=${ll[1].toFixed(4)}&lon=${ll[0].toFixed(4)}`).then(d => { const e = card.querySelector("[data-iswc]"); if (e && d && d.name)
    e.innerHTML = `<button type="button" class="small" data-iswpop="${esc(d.name)}">${flag(d.name)}${esc(d.name)}</button>`; }).catch(() => {});
  return card;
}
document.addEventListener("click", e => { const b = e.target.closest("[data-iswpop]"); if (!b) return; e.preventDefault(); e.stopPropagation();
  const c = b.dataset.iswpop; popOut("country", c, c); }, true);

// The ADIZ zones a tap falls inside, on the plain map: [path, card] for each.
function mzZonesAt(svg, cx, cy) {
  const out = [], base = svg.getScreenCTM(); if (!base) return out;
  svg.querySelectorAll("path[data-zj]").forEach(p => { const g = p.closest("[data-layer]"); if (g && g.style.display === "none") return;
    const m = p.getScreenCTM(); if (!m) return; const pt = new DOMPoint(cx, cy).matrixTransform(m.inverse());
    try { if (p.isPointInFill(pt)) out.push([p, JSON.parse(p.dataset.zj)]); } catch (_) {} });
  return out;
}
document.addEventListener("click", e => { const b = e.target.closest("[data-adzpop]"); if (!b) return; e.preventDefault(); e.stopPropagation();
  const c = b.dataset.adzpop; popOut("country", c, c).then(() => { const p = POP.list.find(x => x.kind === "country" && x.key === c); if (p) { p.tab = "adiz"; popDraw(p); popStore(); } }); }, true);
// A tap on a cost badge opens its country's pop-out on the Balance tab (plain map and street map alike).
document.addEventListener("click", e => { const b = e.target.closest("[data-balpop]"); if (!b) return; e.preventDefault(); e.stopPropagation();
  const c = b.dataset.balpop; popOut("country", c, c).then(() => { const p = POP.list.find(x => x.kind === "country" && x.key === c); if (p) { p.tab = "balance"; popDraw(p); popStore(); } }); }, true);
// The marks within reach of a tap, nearest first (at most 30): a small dot is hard to hit with a finger.
// A card opens beside the point tapped, inside the map's window: to its right, or its left where there is no room,
// a little above it, and never past an edge. It keeps its place by the tap as its content loads, until dragged.
function mzPlaceCard(box, card) {
  const place = () => {
    if (!card.isConnected || card.classList.contains("moved")) return;
    const B = box.getBoundingClientRect(); if (!B.width) return;
    const [tx, ty] = box.mzTap && box.mzTap[0] >= B.left && box.mzTap[0] <= B.right && box.mzTap[1] >= B.top && box.mzTap[1] <= B.bottom ? box.mzTap : [B.left + B.width / 2, B.top + B.height / 2];
    const w = card.offsetWidth, h = card.offsetHeight, m = 6, gap = 16;
    let x = tx + gap; if (x + w > B.right - m) x = tx - gap - w; if (x < B.left + m) x = Math.max(B.left + m, Math.min(B.right - m - w, tx - w / 2));
    let y = ty - Math.min(h / 3, 60); y = Math.max(B.top + m, Math.min(B.bottom - m - h, y));
    Object.assign(card.style, { left: Math.round(x - B.left) + "px", top: Math.round(y - B.top) + "px", bottom: "auto" });
  };
  place();
  if (typeof ResizeObserver === "function") { const ro = new ResizeObserver(() => { if (!card.isConnected || card.classList.contains("moved")) { ro.disconnect(); return; } place(); }); ro.observe(card); }
}
// A stack within reach stands for every mark in it.
// Where each mark sits on screen, measured once and kept until the map changes (a zoom, a pan, layers, a redraw):
// measuring every mark on every pointer move made hovering a full map lag. Kept relative to the map, so
// scrolling the page needs no new measure.
function mzMarkPts(root) {
  let C = root._mzc;
  if (!C) {
    C = root._mzc = { pts: null };
    new MutationObserver(ms => {
      for (const m of ms) {
        if (m.type === "attributes" && m.attributeName === "class") {
          const was = new Set((m.oldValue || "").split(/\s+/)), now = new Set(String(m.target.getAttribute("class") || "").split(/\s+/));
          const diff = [...was, ...now].filter(c => c && (was.has(c) !== now.has(c)));
          if (diff.every(c => c === "mzhov")) continue;          // the hover's own edge changes nothing
        }
        C.pts = null; return;
      }
    }).observe(root, { subtree: true, childList: true, attributes: true, attributeOldValue: true, attributeFilter: ["class", "style", "transform", "viewBox", "hidden", "cx", "cy", "x", "y"] });
  }
  if (!C.pts) {
    const R = root.getBoundingClientRect(); C.pts = [];
    root.querySelectorAll("[data-j]:not([data-balpop]), [data-stk]").forEach(m => { if (m.style.display === "none" || m.hidden) return; const r = m.getBoundingClientRect(); if (!r.width && !r.height) return;
      C.pts.push([m, r.left + r.width / 2 - R.left, r.top + r.height / 2 - R.top, r.width]); });
  }
  return C.pts;
}
addEventListener("resize", () => document.querySelectorAll("svg").forEach(s => { if (s._mzc) s._mzc.pts = null; }));
function mzNear(root, cx, cy, reach) {
  const out = [], R = root.getBoundingClientRect(), x = cx - R.left, y = cy - R.top;
  for (const [m, mx, my, w] of mzMarkPts(root)) { const d = Math.hypot(mx - x, my - y); if (d <= Math.max(reach, w / 2)) out.push([d, m]); }
  const loose = out.filter(x => !x[1].mzMembers).sort((a, b) => a[0] - b[0]).slice(0, 30), stacks = out.filter(x => x[1].mzMembers).sort((a, b) => a[0] - b[0]);
  const all = stacks.concat(loose).sort((a, b) => a[0] - b[0]).flatMap(x => x[1].mzMembers || [x[1]]);
  return [...new Set(all)].slice(0, 400);
}
// Marks closer than reach (screen pixels) as stacks: each joins the stack it is within reach of, else starts one.
// pts [{x, y, ...}] -> [{x, y, m: [pts]}], each stack at the middle of its marks. Looked up on a grid, so a full map
// (1,500 CIP marks) stacks within a frame.
const MZ_REACH = 22;
// A world map zoomed out past these (plain map's zoom, street map's zoom) picks a region on a tap, not a country.
const MZ_REGION_K = 1.8, MZ_REGION_Z = 2.4;
function mzStackUp(pts, reach) {
  const cells = new Map(), out = [], key = (i, j) => i + "," + j;
  for (const p of pts) {
    const i = Math.floor(p.x / reach), j = Math.floor(p.y / reach);
    let g = null, best = reach;
    for (let a = -1; a <= 1 && best > 0; a++) for (let b = -1; b <= 1; b++) for (const h of cells.get(key(i + a, j + b)) || []) { const d = Math.hypot(h.x0 - p.x, h.y0 - p.y); if (d < best) { best = d; g = h; } }
    if (g) { g.m.push(p); g.x += (p.x - g.x) / g.m.length; g.y += (p.y - g.y) / g.m.length; continue; }
    g = { x0: p.x, y0: p.y, x: p.x, y: p.y, m: [p] }; out.push(g); const k = key(i, j); (cells.get(k) || cells.set(k, []).get(k)).push(g);
  }
  return out;
}
// How many marks one mark stands for: a stack the server made carries its count (data-n).
const mzCount = m => +(m.dataset && m.dataset.n) || 1;
// The stack icon, as stack_svg in core.py: three squares layered and the count in a badge at the top right.
function mzStackSvg(x, y, cnt, plain) {
  const t = cnt < 10000 ? cnt.toLocaleString("en-US") : Math.floor(cnt / 1000) + "k", r = 4.4 + 1.5 * Math.max(0, t.length - 1), f = v => v.toFixed(1);
  const sq = (dx, dy, fill, stroke) => `<rect x="${f(x - 4.5 + dx)}" y="${f(y - 4.5 + dy)}" width="9" height="9" rx="1.4" fill="${fill}" stroke="${stroke}" stroke-width="1"/>`;
  return `<g class="stk" style="transform-origin:${f(x)}px ${f(y)}px">${sq(3, -3, "#7D8899", "#FFFFFF")}${sq(1.5, -1.5, "#55617A", "#FFFFFF")}${plain ? sq(0, 0, "#FFFFFF", "#2E3A4B") : sq(0, 0, "#2E3A4B", "#FFFFFF")}`
    + `<rect x="${f(x + 6.2 - r)}" y="${f(y - 11.6)}" width="${f(2 * r)}" height="8.8" rx="4.4" fill="#F2B705" stroke="#17202C" stroke-width=".8"/>`
    + `<text class="stkn" x="${f(x + 6.2)}" y="${f(y - 5)}" text-anchor="middle" style="font:700 6.6px system-ui,sans-serif;fill:#17202C">${t}</text></g>`;
}
// The same icon on its own for the street map, centred on its place.
function mzStackEl(cnt, plain) {
  const t = String(cnt < 10000 ? cnt.toLocaleString("en-US") : Math.floor(cnt / 1000) + "k"), hw = 7.6 + 4.4 + 1.5 * Math.max(0, t.length - 1), k = 1.7;
  return `<svg width="${(2 * hw * k).toFixed(0)}" height="${(26 * k).toFixed(0)}" viewBox="${-hw} -13 ${2 * hw} 26">${mzStackSvg(0, 0, cnt, plain)}</svg>`;
}
// The street map's marks stacked as on the plain map, again each time it moves.
// Run once the map stops moving (moveend), not on each frame of it: on every frame it took every mark's class off and
// on and made each stack again, which a Pi could not keep up with.
const MZ_SETTLE = 140;
function mzStreetStacker(box, ml, lib, el) {
  let raf = 0;
  const run = () => { raf = 0; if (!box.mzMl) return;
    (box.mzSStk || []).forEach(mk => mk.remove()); box.mzSStk = [];
    if (mzPGet(box, "stack", "off") !== "on") { (box.mzSMk || []).forEach(mk => mk.getElement().classList.remove("mzhid")); return; }
    box.mzSMk = (box.mzSMk || []).filter(mk => mk.getElement().isConnected);
    const W = el.clientWidth, H = el.clientHeight, pts = [];
    box.mzSMk.forEach(mk => { const d = mk.getElement(); d.classList.remove("mzhid");
      if (d.hidden || d.style.display === "none" || d.classList.contains("mzstale") || d.dataset.balpop) return;  // a cost badge is placed clear of marks: never stacked
      const p = ml.project(mk.getLngLat()); if (p.x < -40 || p.y < -40 || p.x > W + 40 || p.y > H + 40) return;
      pts.push({ m: d, x: p.x, y: p.y }); });
    mzStackUp(pts, MZ_REACH).filter(g => g.m.length > 1).forEach(g => { g.m.forEach(o => o.m.classList.add("mzhid"));
      const cnt = g.m.reduce((a, o) => a + mzCount(o.m), 0), d = document.createElement("div");
      d.className = "mzmk mzstkmk"; d.dataset.stk = cnt; d.mzMembers = g.m.map(o => o.m); d.innerHTML = mzStackEl(cnt);
      box.mzSStk.push(new lib.Marker({ element: d, anchor: "center" }).setLngLat(ml.unproject([g.x, g.y])).addTo(ml)); });
  };
  return () => { if (!raf) raf = requestAnimationFrame(run); };
}
// What a tap found: one mark opens its card; several (a stack, or marks side by side) a list, each with its own
// symbol, kind, headline and date, each opening its own card, with a way back to the list.
function mzItems(els, box) {
  const out = [];
  els.forEach(m => { let J = {}; try { J = JSON.parse(m.dataset.j); } catch (_) {}
    const col = J.c || mzColor(m), ll = box ? mzMarkLL(box, m) : null, cn = ll ? mzCountryAt(box, ll[0], ll[1]) : "", cat = mzCat(m, J);
    if (J.L) { J.L.forEach(x => out.push({ J: x, c: x.c || col, m, cn, cat })); if (J.x) out.push({ more: J.x, cat }); return; }
    out.push({ J, c: col, sym: m.dataset.sym || "", m, cn, cat }); });
  return out;
}
function mzColor(m) {
  const s = m.tagName && m.tagName.toLowerCase() === "div" ? m.querySelector("svg > :not(text)") : m.matches("g") ? m.querySelector("circle, rect, path") : m;
  return (s && (s.getAttribute("fill") || "")) || "#5B6576";
}
function mzListRow(it, i) {
  if (it.more) return `<div class="small muted">${esc(it.more)}</div>`;
  const J = it.J, cm = J.cm && typeof CM !== "undefined" && CM.byKey ? CM.byKey[J.cm] : null;
  const head = (cm && cm.title) || J.h || J.k || "Mark", when = J.d || (cm && cm.ts ? posted(cm.ts) : "");
  const sw = it.sym && mzSymOn(mzListRow.box) && window.ms && window.ms.Symbol && typeof msSvg === "function" ? (msSvg(it.sym, 12) || {}).svg : null;
  const cn = it.cn && it.cn !== mzListRow.here ? ` · ${mzWhere(it.cn)}` : "";
  return `<div class="li mzli" data-mzi="${i}" role="button" tabindex="0"><span class="mzsw">${sw || `<svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="5" fill="${esc(it.c)}" stroke="#fff" stroke-width="1"/></svg>`}</span><span class="mzlb"><span class="small muted">${esc([J.k, when].filter(Boolean).join(" · "))}${cn}</span><span>${esc(head)}</span></span></div>`;
}
// Every card names the country (a strike's card the country it hit; a list, the country they are in, and each row
// its own when they differ), and a list is split into tabs by what each mark is (K6).
function mzListBody(items) {
  const T = {}, C = {};
  items.forEach((it, i) => { const k = it.cat || "other"; T[k] = (T[k] || "") + mzListRow(it, i); if (!it.more) C[k] = (C[k] || 0) + 1; });
  Object.keys(T).forEach(k => { T[k] = `<div class="list mzl">${T[k]}</div>`; });
  return mzTabs(T, C);
}
function mzOpenMarks(box, els, open) {
  const items = mzItems(els, box), real = items.filter(x => !x.more);
  if (real.length === 1 && items.length === 1) { const it = real[0]; open(`${mzWhere(it.cn)}<span class="mzck"> · ${esc(it.J.k || "Mark")}</span>`, mzMark(it.J)); return; }
  const total = real.length + items.filter(x => x.more).reduce((a, x) => a + (+String(x.more).replace(/[^\d]/g, "") || 0), 0);
  const cs = [...new Set(real.map(x => x.cn))], here = cs.length === 1 ? cs[0] : "";
  box.mzList = items; box.mzHere = here; mzListRow.here = here; mzListRow.box = box;
  const card = open(`${cs.length === 1 ? mzWhere(here) : esc(cs.filter(Boolean).slice(0, 3).join(", ") || "At sea")}<span class="mzck"> · ${n(total)} here</span>`, mzListBody(items)); if (card) card.dataset.list = "1";
}
// A row of the list opens its mark's card; Back returns to the list.
document.addEventListener("click", e => {
  const r = e.target.closest(".mzcard .mzli[data-mzi], .mzcard [data-mzback]"); if (!r) return;
  const box = r.closest(".mzw"), card = r.closest(".mzcard"); if (!box || !box.mzList) return; e.stopPropagation();
  const body = card.querySelector(".mzcb");
  if (r.dataset.mzback != null) { mzListRow.here = box.mzHere || ""; mzListRow.box = box; body.innerHTML = mzListBody(box.mzList); return; }
  const it = box.mzList[+r.dataset.mzi]; if (!it || !it.J) return;
  body.innerHTML = `<div class="row small mzrow"><button type="button" class="small ghost" data-mzback>‹ All ${n(box.mzList.filter(x => !x.more).length)}</button><span class="small">${mzWhere(it.cn)}</span></div>` + mzMark(it.J);
});
document.addEventListener("keydown", e => { if ((e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest(".mzcard .mzli[data-mzi]")) { e.preventDefault(); e.target.click(); } });
// The plain map's marks on the street map: each mark's place worked back from the plain map's projection (map_svg: an
// equirectangular frame squeezed by the cosine of its middle latitude), drawn the same shape, colour and size, and
// carrying the same details (data-j) and legend keys (data-mk), so taps, cards and hiding work the same.
function mzLonLat(geo, W, x, y) {
  const [lon0, lat0, lon1, lat1] = geo, kx = Math.cos((lat0 + lat1) / 2 * Math.PI / 180), sx = W / ((lon1 - lon0) * kx);
  return [lon0 + x / (kx * sx), lat1 - y / sx];
}
function mzStreetMarks(ml, lib, svg, geo, W, el, nodes) {
  return (nodes || [...svg.querySelectorAll("[data-j]")]).map(m => mzStreetMark(ml, lib, m, geo, W)).filter(Boolean);
}
// The plain map's marks put on the street map a few at a time, about 12 ms of work a frame, so the map moves and
// answers taps while a full map's marks are still coming (a Pi's map froze the page doing them all at once).
function mzStreetChunks(box, ml, lib, geo, W, nodes) {
  const seq = box.mzChunkSeq = (box.mzChunkSeq || 0) + 1; let i = 0;
  const step = () => {
    if (seq !== box.mzChunkSeq || box.mzMl !== ml) return;
    const t0 = performance.now();
    while (i < nodes.length && performance.now() - t0 < 12) { const mk = mzStreetMark(ml, lib, nodes[i++], geo, W); if (mk) box.mzSMk.push(mk); }
    if (box.mzStk) box.mzStk();
    if (i < nodes.length) requestAnimationFrame(step); else box.dispatchEvent(new CustomEvent("mzmarksdone", { bubbles: true }));
  };
  step();
}
// One plain-map mark on the street map; returns its marker (the CIP page takes its own off and on as its filters change).
function mzStreetMark(ml, lib, m, geo, W) {
  const ll = (x, y) => mzLonLat(geo, W, x, y);
  if (m.matches && m.matches(".armsl, [data-armsoff]")) return null;   // drawn as lines by mzStreetArms
  {
    let b; try { b = m.getBBox(); } catch (_) { return null; }
    const tag = m.tagName.toLowerCase(), size = Math.max(6, Math.min(26, Math.max(b.width, b.height))), A = n => m.getAttribute(n) || "";
    const fill = A("fill") || "#5B7090", paint = `fill="${esc(fill)}" fill-opacity="${esc(A("fill-opacity") || 1)}" stroke="${esc(A("stroke") || "#fff")}" stroke-width="${esc(A("stroke-width") || 1)}"`;
    const s = size + 2, c = s / 2, r = size / 2;
    const shape = tag === "rect" ? `<rect x="1" y="1" width="${size}" height="${size}" ${paint}/>`
      : tag === "path" ? `<path d="M${c},1L${s - 1},${c}L${c},${s - 1}L1,${c}Z" ${paint}/>` : `<circle cx="${c}" cy="${c}" r="${r}" ${paint}/>`;
    const sym = m.dataset.sym && mzSymOn(m) && window.ms && window.ms.Symbol ? msSvg(m.dataset.sym, 15) : null;
    const d = document.createElement("div"); d.className = "mzmk"; d.dataset.j = m.dataset.j; if (m.dataset.mk) d.dataset.mk = m.dataset.mk; if (m.dataset.cm) d.dataset.cm = m.dataset.cm;
    if (m.dataset.ts) d.dataset.ts = m.dataset.ts; if (m.dataset.hex) d.dataset.hex = m.dataset.hex; if (m.classList.contains("mzstale")) d.classList.add("mzstale");
    const lay = m.closest("[data-layer]"); if (lay) { d.dataset.layer = lay.dataset.layer; if (lay.style.display === "none") d.hidden = true; }  // the Layers panel shows or hides it
    d.style.display = m.style.display; d.innerHTML = sym ? sym.svg : `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}">${shape}</svg>`;
    if (tag === "g" && m.classList.contains("mzbadge")) { d.dataset.n = m.dataset.n || "1"; d.innerHTML = mzStackEl(+m.dataset.n || 1, m.classList.contains("mzctry")); }
    // A troop mark (the group of soldiers and the country's flag above): its drawing carried over whole into a standalone svg, the
    // invisible padding included so the marker's centre stays on the frame; with the symbols on, the flag over the milsymbol.
    if (tag === "g" && m.classList.contains("tfm")) {
      const k = 1.3, W = b.width * k, H = b.height * k, keep = [...m.children].filter(e => !e.classList.contains("tfp") && !(sym && e.classList.contains("tfs")));
      const parts = keep.map(e => e.outerHTML).join(""), sy = sym ? `<svg x="${(W / 2 - sym.ax).toFixed(1)}" y="${(H / 2 - sym.ay).toFixed(1)}" width="${sym.w}" height="${sym.h}"${sym.svg.replace(/^<svg/, "").replace(/\swidth="[^"]*"|\sheight="[^"]*"/g, "")}` : "";
      d.innerHTML = `<svg width="${W.toFixed(0)}" height="${H.toFixed(0)}" viewBox="0 0 ${W.toFixed(1)} ${H.toFixed(1)}" style="overflow:visible"><g transform="scale(${k}) translate(${(-b.x).toFixed(2)} ${(-b.y).toFixed(2)})" stroke="#10151B" stroke-width="1.2">${parts}</g>${sy}</svg>`;
    }
    // A cost badge (Costs layer): drawn again as it is, on the street map; a tap opens its country's Balance tab.
    const inner = m.querySelector && m.querySelector(".stk");
    if (m.dataset.balpop && inner) { d.dataset.balpop = m.dataset.balpop; const k = 1.4;
      d.innerHTML = `<svg width="${(b.width * k).toFixed(0)}" height="${(b.height * k).toFixed(0)}" viewBox="${b.x - 1} ${b.y - 1} ${b.width + 2} ${b.height + 2}" style="overflow:visible">${inner.outerHTML}</svg>`; }
    const at = ll(b.x + b.width / 2, b.y + b.height / 2); d.dataset.ll = at[0].toFixed(5) + "," + at[1].toFixed(5);
    return new lib.Marker({ element: d, anchor: "center" }).setLngLat(at).addTo(ml);
  }
}
// The arms flows on the street map: each curve read back from its path, red, dotted and faint as on the
// plain map, and the supplier's name where a line comes onto the theater's map. The Layers panel's Arms flows shows or hides it.
function mzStreetArms(ml, lib, svg, geo, W) {
  const ps = [...svg.querySelectorAll("path.armsl")]; if (!ps.length) return;
  const feats = ps.map(p => { const v = (p.getAttribute("d") || "").match(/-?[\d.]+/g); if (!v || v.length < 6) return null;
    const [x0, y0, cx, cy, x1, y1] = v.map(Number), pts = [];
    for (let i = 0; i <= 32; i++) { const t = i / 32; pts.push(mzLonLat(geo, W, (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1, (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1)); }
    return { type: "Feature", properties: { w: +(p.getAttribute("stroke-width") || 1.5) }, geometry: { type: "LineString", coordinates: pts } }; }).filter(Boolean);
  try {
    ml.addSource("mzarms", { type: "geojson", data: { type: "FeatureCollection", features: feats } });
    ml.addLayer({ id: "mzarms", type: "line", source: "mzarms", layout: { "line-cap": "round" }, paint: { "line-color": "#D7263D", "line-opacity": .45, "line-width": ["get", "w"], "line-dasharray": [1, 2.5] } });
  } catch (_) { return; }
  const box = svg.closest(".mzw"), lay = svg.querySelector('[data-layer="arms"]'), shown = () => !lay || lay.style.display !== "none";
  const labs = [...svg.querySelectorAll("[data-armsoff]")].map(t => { const d = document.createElement("div"); d.className = "mzarmsoff"; d.textContent = t.dataset.armsoff; d.dataset.layer = "arms";
    return new lib.Marker({ element: d, anchor: "bottom" }).setLngLat(mzLonLat(geo, W, +t.getAttribute("x"), +t.getAttribute("y"))).addTo(ml); });
  const sync = () => { const on = shown(); try { ml.setLayoutProperty("mzarms", "visibility", on ? "visible" : "none"); } catch (_) {} labs.forEach(m => { m.getElement().hidden = !on; }); };
  sync(); if (box) box.mzArmsSync = sync;
}
// The plain map's areas on the street map: countries shaded (sides, NATO, neighbours, a command's countries) and ISW's
// assessed ground, each read back from its SVG path ("Mx,y x,y ...Z" rings) into longitude and latitude, a ring inside
// another taken as its hole, and laid under the street map's names so roads and towns still read. Troop totals written
// at countries come across as labels.
function mzRings(d, geo, W) {
  return d.split("M").map(s => s.replace(/Z\s*$/i, "").trim()).filter(Boolean)
    .map(s => s.split(/\s+/).map(p => p.split(",").map(Number)).filter(p => p.length === 2 && p.every(Number.isFinite)).map(([x, y]) => mzLonLat(geo, W, x, y)))
    .filter(r => r.length >= 3).map(r => { const a = r[0], b = r[r.length - 1]; return a[0] === b[0] && a[1] === b[1] ? r : r.concat([a]); });
}
function mzInside(p, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
function mzPolys(rings) {
  // Each ring inside an odd number of others is a hole of the smallest one holding it.
  const depth = rings.map((r, i) => rings.filter((o, k) => k !== i && mzInside(r[0], o)).length), polys = new Map();
  rings.forEach((r, i) => { if (depth[i] % 2 === 0) polys.set(i, [r]); });
  rings.forEach((r, i) => { if (depth[i] % 2) { const holder = [...polys.keys()].filter(k => mzInside(r[0], rings[k])).sort((a, b) => depth[b] - depth[a])[0];
    if (holder !== undefined) polys.get(holder).push(r); } });
  return [...polys.values()];
}
function mzStreetAreas(ml, svg, geo, W) {
  // The base map's own names: a heavier halo, so each reads over roads, fills and imagery.
  try { const dark = /night|dark|sat/.test(mzBase(svg)); ml.getStyle().layers.forEach(l => { if (l.type === "symbol" && !/^mz|^cm/.test(l.id)) {
    ml.setPaintProperty(l.id, "text-halo-width", 2); ml.setPaintProperty(l.id, "text-halo-color", dark ? "#000" : "#fff"); } }); } catch (_) {}
  // State and province lines from far out (OpenFreeMap's style shows them only from zoom 5): a country's first
  // divisions (US states, provinces, oblasts) from zoom 2, under the names; counties and smaller come as before.
  try {
    const b3 = ml.getLayer("boundary_3"), src = b3 && (ml.getStyle().layers.find(l => l.id === "boundary_3") || {});
    if (b3 && !ml.getLayer("mzstates")) ml.addLayer({ id: "mzstates", type: "line", source: src.source, "source-layer": src["source-layer"] || "boundary", minzoom: 2, maxzoom: 5,
      filter: ["all", ["==", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]],
      paint: { "line-color": "#9e9cab", "line-width": ["interpolate", ["linear"], ["zoom"], 2, 0.5, 5, 1], "line-dasharray": [3, 2] } }, "boundary_3");
  } catch (_) {}
  // States and provinces in their colours, under the street map's roads and names; shown and hidden by Layers (tmlApply).
  const adm = [];
  svg.querySelectorAll("path.adm1").forEach(p => mzPolys(mzRings(p.getAttribute("d") || "", geo, W)).forEach(poly =>
    adm.push({ type: "Feature", properties: { c: p.getAttribute("fill") || "#ddd" }, geometry: { type: "Polygon", coordinates: poly } })));
  if (adm.length) { const below0 = (ml.getStyle().layers.find(l => l.type === "line" && /road|highway|transport/.test(l.id)) || ml.getStyle().layers.find(l => l.type === "symbol") || {}).id;
    ml.addSource("mzadm1", { type: "geojson", data: { type: "FeatureCollection", features: adm } });
    ml.addLayer({ id: "mzadm1", type: "fill", source: "mzadm1", paint: { "fill-color": ["get", "c"], "fill-opacity": .3 } }, below0);
    ml.addLayer({ id: "mzadm1-edge", type: "line", source: "mzadm1", paint: { "line-color": "#2B3440", "line-width": 1, "line-opacity": .7 } }, below0); }
  const feats = [], isw = []; ml.mzIsw = isw;
  svg.querySelectorAll("path.isw, path[data-c][style]").forEach(p => {
    const fill = p.getAttribute("fill") || p.style.fill, op = +(p.getAttribute("fill-opacity") || p.style.fillOpacity || .45);
    if (!fill || fill === "none") return;
    let J = null; try { J = p.dataset.isw ? JSON.parse(p.dataset.isw) : null; } catch (_) {}
    mzPolys(mzRings(p.getAttribute("d") || "", geo, W)).forEach(poly => { const f = { type: "Feature", properties: { c: fill, o: op, isw: p.classList.contains("isw") }, geometry: { type: "Polygon", coordinates: poly } };
      if (J) { f.id = isw.length; isw.push({ J, poly, km: mzPolyKm2(poly) }); } feats.push(f); });
  });
  const below = (ml.getStyle().layers.find(l => l.type === "symbol") || {}).id;
  if (feats.length) {
    ml.addSource("mzareas", { type: "geojson", data: { type: "FeatureCollection", features: feats } });
    ml.addLayer({ id: "mzareas", type: "fill", source: "mzareas", paint: { "fill-color": ["get", "c"], "fill-opacity": ["get", "o"] } }, below);
    ml.addLayer({ id: "mzareas-edge", type: "line", source: "mzareas", filter: ["==", ["get", "isw"], true], paint: { "line-color": ["get", "c"], "line-width": 1 } }, below);
  }
  // ADIZ zones: each zone's outline, lightly shaded with a dashed edge, shown and hidden by its Layers entry (tmlApply).
  const adiz = [];
  svg.querySelectorAll("path.adiz").forEach(p => mzPolys(mzRings(p.getAttribute("d") || "", geo, W)).forEach(poly =>
    adiz.push({ type: "Feature", properties: { c: p.getAttribute("stroke") || "#6A3D9A", j: p.dataset.zj || "" }, geometry: { type: "Polygon", coordinates: poly } })));
  if (adiz.length) {
    ml.addSource("mzadiz", { type: "geojson", data: { type: "FeatureCollection", features: adiz } });
    ml.addLayer({ id: "mzadiz", type: "fill", source: "mzadiz", paint: { "fill-color": ["get", "c"], "fill-opacity": .08 } }, below);
    ml.addLayer({ id: "mzadiz-edge", type: "line", source: "mzadiz", paint: { "line-color": ["get", "c"], "line-width": 2.6 } }, below);
    const al = [...svg.querySelectorAll("text.adizlab")].map(t => ({ type: "Feature", properties: { t: t.textContent },
      geometry: { type: "Point", coordinates: mzLonLat(geo, W, +t.getAttribute("x"), +t.getAttribute("y")) } }));
    const font = mzFont(ml);
    if (al.length) { ml.addSource("mzadizlab", { type: "geojson", data: { type: "FeatureCollection", features: al } });
      ml.addLayer({ id: "mzadizlab", type: "symbol", source: "mzadizlab", layout: { "text-field": ["get", "t"], "text-size": 12, "text-anchor": "left", "text-offset": [0.6, 0],
        "text-allow-overlap": true, "text-letter-spacing": 0.05, ...(font ? { "text-font": font } : {}) }, paint: { "text-color": "#6A3D9A", "text-halo-color": "#fff", "text-halo-width": 2 } }); }
  }
  // Flight restrictions: each area lightly shaded in its type's colour, its edge solid, dashed (upcoming) or dotted
  // (possibly cancelled), a tap inside opening its card; shown and hidden by Layers (tmlApply).
  const tf = [];
  svg.querySelectorAll("path.tfr").forEach(p => mzPolys(mzRings(p.getAttribute("d") || "", geo, W)).forEach(poly =>
    tf.push({ type: "Feature", properties: { c: p.getAttribute("stroke") || "#C0392B", j: p.dataset.zj || "", d: (p.getAttribute("stroke-dasharray") || "").startsWith("1.5") ? 2 : p.getAttribute("stroke-dasharray") ? 1 : 0 },
      geometry: { type: "Polygon", coordinates: poly } })));
  if (tf.length) {
    ml.addSource("mztfr", { type: "geojson", data: { type: "FeatureCollection", features: tf } });
    ml.addLayer({ id: "mztfr", type: "fill", source: "mztfr", paint: { "fill-color": ["get", "c"], "fill-opacity": .18 } }, below);
    ml.addLayer({ id: "mztfr-edge", type: "line", source: "mztfr", filter: ["==", ["get", "d"], 0], paint: { "line-color": ["get", "c"], "line-width": 2.4 } }, below);
    ml.addLayer({ id: "mztfr-dash", type: "line", source: "mztfr", filter: ["==", ["get", "d"], 1], paint: { "line-color": ["get", "c"], "line-width": 2.4, "line-dasharray": [3, 2] } }, below);
    ml.addLayer({ id: "mztfr-dot", type: "line", source: "mztfr", filter: ["==", ["get", "d"], 2], paint: { "line-color": ["get", "c"], "line-width": 2.4, "line-dasharray": [.6, 1.6] } }, below);
  }
  const labs = [...svg.querySelectorAll("text.tmlab")].map(t => ({ type: "Feature", properties: { t: t.textContent },
    geometry: { type: "Point", coordinates: mzLonLat(geo, W, +t.getAttribute("x"), +t.getAttribute("y")) } }));
  if (labs.length) {
    ml.addSource("mzlabs", { type: "geojson", data: { type: "FeatureCollection", features: labs } });
    const font = mzFont(ml);
    ml.addLayer({ id: "mzlabs", type: "symbol", source: "mzlabs", layout: { "text-field": ["get", "t"], "text-size": 13, "text-anchor": "bottom", "text-allow-overlap": true,
      ...(font ? { "text-font": font } : {}) }, paint: { "text-color": "#17202C", "text-halo-color": "#fff", "text-halo-width": 2 } });
  }
}
// A country picked on the street map, outlined; null clears it.
function mzOutline(ml, rings) {
  const src = ml.getSource && ml.getSource("mzsel"), data = { type: "FeatureCollection", features: rings ? rings.map(r => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: r } })) : [] };
  if (src) { src.setData(data); return; }
  if (!rings || !ml.isStyleLoaded()) return;
  ml.addSource("mzsel", { type: "geojson", data });
  ml.addLayer({ id: "mzsel", type: "line", source: "mzsel", paint: { "line-color": getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#2F5BD3", "line-width": 2.5 } });
}
// One mark's details: k what it is, h its headline or name, d date, p place, n a count, x more, s source, u address,
// ev an event in the picture, th a War Room theater.
function mzMark(j) {
  // A satellite: its card worked out now (sats.js).
  if (j.sat && typeof satCard === "function") return satCard(j.sat);
  // A CIP page mark: the CIP's own card for it.
  if (j.cm && typeof cmPopFor === "function") { const h = cmPopFor(j.cm); if (h) return h; }
  // A badge: the incidents it stands for, newest first, each with its event or source.
  if (j.L) return `<div class="mzm"><div class="list mzl">${j.L.map(x => `<div class="li"${x.ev ? ` data-ev="${esc(x.ev)}" role="button" tabindex="0"` : ""}><div class="small muted">${esc([x.k, x.d].filter(Boolean).join(" · "))}</div><div>${esc(x.h || "")}</div>${x.n ? `<div><b>${esc(x.n)}</b>${x.p ? ` · ${esc(x.p)}` : ""}</div>` : ""}<div class="small muted">${esc(x.s || "")}${x.u ? ` · <a href="${esc(x.u)}" target="_blank" rel="noopener noreferrer">source ↗</a>` : ""}</div></div>`).join("")}</div>${j.x ? `<div class="small muted">${esc(j.x)}</div>` : ""}</div>`;
  const btns = [j.ev ? `<button type="button" class="small" data-ev="${esc(j.ev)}">Open event</button>` : "", j.th ? `<button type="button" class="small" data-mzth="${esc(j.th)}">Open in War Room</button>` : "",
    j.com ? `<a class="small" href="#command=${esc(j.com)}">Open in Commands</a>` : "",
    j.adz ? `<button type="button" class="small" data-adzpop="${esc(j.adz)}">ADIZ details</button>` : "",
    j.u ? `<a class="small" href="${esc(j.u)}" target="_blank" rel="noopener noreferrer">Source ↗</a>` : ""].join("");
  return `<div class="mzm"><div class="small muted">${esc([j.k, j.d].filter(Boolean).join(" · "))}</div>${j.h ? `<b>${esc(j.h)}</b>` : ""}${j.n ? `<div>${esc(j.n)}</div>` : ""}${j.p ? `<div class="small">${esc(j.p)}</div>` : ""}${j.x ? `<div class="small">${esc(j.x)}</div>` : ""}${j.air && typeof airCardMore === "function" ? airCardMore(j) : ""}${j.s ? `<div class="small muted">${esc(j.s)}</div>` : ""}${btns ? `<div class="row small mzrow">${btns}</div>` : ""}</div>`;
}

// A force count as a row: whose, how many, where (a news figure with no place inside the country says so), who
// reported it, and the sentence it was read from with its address, so a reading can be checked. The figure's own
// words ("1,000 troops") are left out when they only repeat the count.
function depRow(x) {
  const cnt = x.count ? n(x.count) + " " : "", what = x.what && !new RegExp("^[\\d,.]+\\s*(k|thousand)?\\s*" + "(troops|soldiers|personnel|servicemen|forces)?$", "i").test(x.what.trim()) ? `, ${esc(x.what)}` : "";
  const place = x.town ? `${esc(x.town)}, ${esc(x.where)}` : esc(x.where || "");
  const where = x.where ? (x.side === "abroad" ? `abroad, in ${place}` : `in ${place}`) + (x.wide ? " (place not named)" : "") : "";
  const by = x.official ? `${esc(x.src)}, official` : `reported by ${esc(x.src || "the news")} (news estimate)`;
  return `<div class="li"><span class="lt"><b>${cnt}</b>${esc(x.force)} ${esc(x.unit || "")}${what}</span><div class="lm">${[where, x.kind && x.kind !== "troops" ? esc(x.kind) : "", by].filter(Boolean).join(" · ")}${x.asof ? ` · ${esc(x.asof)}` : ""}</div>`
    + (x.detail ? `<div class="small muted depq">“${esc(x.detail)}”${x.url ? ` <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">source ↗</a>` : ""}</div>` : x.url ? `<div class="small"><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">source ↗</a></div>` : "") + `</div>`;
}
// Zoom to it on a state's card: onto the state's own box (lon/lat), on whichever map is showing. Null without a state.
function mzStateFit(box, d) {
  const b = d && d.state && d.state.box; if (!b) return null;
  return () => { const ml = box.mzMl;
    if (ml) { ml.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 24, maxZoom: 10 }); return; }
    const lat = (b[1] + b[3]) / 2, lon = (b[0] + b[2]) / 2;
    const m = Math.max((b[3] - b[1]) / 2, (b[2] - b[0]) / 2 * Math.cos(lat * Math.PI / 180)) * 111320;
    if (box.mzFitTo) box.mzFitTo(lat, lon, m); };
}
// A country's card title; inside a state Piquet keeps the outline of, the state first: "Georgia, United States of America".
const mzCardTitle = d => d.state ? `${flag(d.name)}${esc(d.state.name)}, ${esc(d.name)}` : flag(d.name) + esc(d.name);
// The state's own part of the card: what stands in it and the stories naming it.
function mzStateBody(st) {
  const dep = depRow;
  return `<h4>In ${esc(st.name)}</h4>${st.events.length ? `<div class="list">${st.events.map(e => `<div class="li" data-ev="${esc(e.id)}" role="button" tabindex="0"><span class="dot ${esc(e.level)}"></span> <span class="lt">${esc(e.headline)}</span> <span class="lm">${n(e.n)} src</span></div>`).join("")}</div>` : ""}
    ${st.forces.length ? `<div class="list">${st.forces.map(dep).join("")}</div>` : ""}${!st.events.length && !st.forces.length ? `<p class="small muted">No stories or forces placed in ${esc(st.name)}.</p>` : ""}<h4>${esc(st.country || "The country")}</h4>`;
}
function mzCardBody(d, zones) {
  const dep = depRow;
  const more = (shown, all) => all > shown ? `<div class="small muted">${n(all - shown)} more</div>` : "";
  const I = d.incidents, T = {};
  const add = (k, h) => { if (h) T[k] = (T[k] || "") + h; };
  // Overview: where it sits (its command and theaters), the state tapped, pop out, zoom and search.
  add("overview", `<div class="row mzpop"><button type="button" class="small" data-pop="country|${esc(d.geo)}|${esc(d.name)}">Pop out</button><button type="button" class="small" data-mzfit>Zoom to it</button><button type="button" class="small" data-mzq="${esc(d.name)}">Search</button></div>`);
  if (d.state) add("overview", mzStateBody(d.state));
  if (d.theaters.length || d.command) add("overview", `<div class="row small mzrow">${d.command ? `<a class="combadge" href="#command=${esc(d.command.id)}" style="--cc:${esc(d.command.color || "#4A5568")}">${esc(d.command.short)}</a>` : ""}${d.theaters.map(t => `<button type="button" class="small" data-mzth="${esc(t.id)}">${esc(t.name)}${t.near ? " (near)" : ""}</button>`).join("")}</div>`);
  add("overview", `<dl class="podl">${[["Events", d.n_events], ["Incidents, 30 days", I.n], ["Forces here", d.n_forces], ["Its forces abroad", d.n_abroad]].map(([k, v]) => `<dt>${k}</dt><dd>${n(v || 0)}</dd>`).join("")}</dl>`);
  if (d.events.length) add("news", `<div class="list">${d.events.map(e => `<div class="li" data-ev="${esc(e.id)}" role="button" tabindex="0"><span class="dot ${esc(e.level)}"></span> <span class="lt">${esc(e.headline)}</span> <span class="lm">${n(e.n)} src</span></div>`).join("")}</div>${more(d.events.length, d.n_events)}`);
  if (I.n) add("kinetic", `<h4>Incidents, last 30 days <span class="muted">${n(I.n)}</span></h4><div class="small">${Object.entries(I.kinds).map(([k, v]) => `${esc(I.labels[k] || k)} ${n(v)}`).join(" · ")}</div><div class="list">${I.recent.map(e => `<div class="li"><span class="lt">${e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.headline)}</a>` : esc(e.headline)}</span> <span class="lm">${posted(e.ts)} · ${esc(e.place)} · ${esc(e.src)}</span></div>`).join("")}</div>`);
  if (d.own) add("troops", mzOwnForces(d.own));
  if (d.forces.length) add("troops", `<h4>Forces here <span class="muted">${n(d.n_forces)}</span></h4><div class="list">${d.forces.map(dep).join("")}</div>${more(d.forces.length, d.n_forces)}${typeof depChecks === "function" ? depChecks(d.checks) : ""}`);
  if ((d.gear || []).length) add("troops", `<h4>Equipment here <span class="muted">${n(d.gear.length)}</span></h4><div class="list">${d.gear.map(g => `<div class="li"><span class="lt">${g.nocount ? "" : `${g.approx ? "about " : ""}${n(g.count)} `}${esc(g.item)}</span> <span class="lm">${esc(g.force)}${g.owner_unstated ? " (owner not stated)" : ""}${g.supplied_by ? `, supplied by ${esc(g.supplied_by)}` : ""} · ${esc(g.who)}${g.official ? "" : " (news estimate)"}</span></div>`).join("")}</div>`);
  if (d.abroad.length) add("troops", `<h4>Its forces abroad <span class="muted">${n(d.n_abroad)}</span></h4><div class="list">${d.abroad.map(dep).join("")}</div>${more(d.abroad.length, d.n_abroad)}`);
  const B = d.balance;
  const bl = (t, p) => typeof balLink === "function" ? balLink(t, p) : esc(t);
  if (B) add("balance", `<div class="small">${[B.spend ? `${bl(B.spend, B.spend_proof)} on its military (${B.spend_year}${B.gdp != null ? `, ${bl(B.gdp + "% of GDP", B.gdp_proof)}` : ""})` : "", B.personnel ? `${bl(n(B.personnel), B.personnel_proof)} ${esc(B.personnel_label || "armed forces")} personnel (${B.personnel_tier ? esc(B.personnel_tier) + ", as of " : ""}${esc(B.personnel_year)})` : "",
    B.imports ? `arms imports ${B.years[0]} to ${B.years[1]}: ${bl(n(Math.round(B.imports)) + " TIV m", B.reg_proof)}${B.suppliers.length ? `, from ${esc(B.suppliers.join(", "))}` : ""}` : "",
    B.received.length ? `received since ${B.since}: ${B.received.map(r => bl(`${n(r.n)} ${r.kind}`, B.reg_proof)).join(", ")}` : ""].filter(Boolean).join(" · ")}</div><div class="row small mzrow"><button type="button" class="small" data-balpop="${esc(d.name)}">Balance pop-out</button></div>`);
  const A = d.agencies || { list: [], partial: [] };
  if (A.list.length) add("agencies", `<div class="list">${A.list.map(a => `<div class="li"><span class="lt">${esc(a.name)}</span> <span class="lm">${esc(a.offices.join(", "))} · <a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">its page</a>${a.archived ? `, archive copy of ${esc(a.archived)}` : a.page_date ? `, dated ${esc(a.page_date)}` : ""}, checked ${esc(a.checked)}${a.complete ? "" : ", list incomplete"}</span></div>`).join("")}</div>`);
  if (A.partial.length && (A.list.length || d.forces.length || d.events.length)) add("agencies", `<div class="small faint">Not fully read: ${esc(A.partial.map(a => a.name).join(", "))}.</div>`);
  if ((zones || []).length) add("zones", zones.map(z => mzMark(z[1])).join(""));
  return mzTabs(T);
}
// A country's own forces (K7): its total, every figure held with its source and year, and for the United States
// where they are (CONUS, OCONUS and its parts), each linked to where it can be checked.
function mzOwnForces(o) {
  const lk = (txt, r) => r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${txt}</a>` : txt;
  const src = r => `<span class="lm">${lk(esc(r.src || ""), r)}${r.year ? `, ${esc(r.year)}` : ""}</span>`;
  const T = o.total, groups = [...new Set(o.rows.map(r => r.group))];
  let h = `<h4>Its own forces</h4>` + (T ? `<div class="ownt"><b>${lk(n(T.value), T)}</b> <span>${esc(T.label)}</span> ${src(T)}</div>` : "");
  h += groups.map(g => `<div class="small muted ownh">${esc(g)}</div><div class="list">${o.rows.filter(r => r.group === g).map(r => `<div class="li"><span class="lt"><b>${lk(n(r.value), r)}</b> ${esc(r.label)}</span> ${src(r)}</div>`).join("")}</div>`).join("");
  if ((o.split || []).length) h += `<div class="small muted ownh">Where they are</div><div class="tblwrap"><table class="owns"><thead><tr><th></th><th>Active</th><th>Guard, Reserve</th><th>Civilians</th><th>All</th></tr></thead><tbody>${o.split.map(r => `<tr${/^OCONUS/.test(r.label) ? ' class="ownoc"' : ""}><th>${esc(r.label)}</th>${["active", "guard", "civ", "all"].map(k => `<td>${lk(n(r[k] || 0), r)}</td>`).join("")}</tr>`).join("")}</tbody></table></div><div class="small">${src(o.split[0])}</div>`;
  return h;
}
// A region's card for a world map zoomed far out: its countries, each with its own forces' total and source; a tap on
// one opens that country's card.
function mzRegionBody(d) {
  if (!d.countries.length) return `<p class="small muted">No region holds it.</p>`;
  return `<div class="small muted">${n(d.countries.length)} countries · ${n(d.total)} in their forces where a figure is held</div><div class="list">${d.countries.map(c => `<div class="li mzrc" data-mzrc="${esc(c.name)}" role="button" tabindex="0"><span class="lt">${typeof flag === "function" ? flag(c.name) : ""}${esc(c.name)}</span> <span class="lm">${c.total ? `<b>${n(c.total)}</b> ${esc(c.label)} · ${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.src)}</a>` : esc(c.src)}${c.year ? `, ${esc(c.year)}` : ""}` : "no figure held"}</span></div>`).join("")}</div>`;
}
// A card's content in tabs (K6): each tab only when it has something, the first open. The tab row sits at the top of
// the card's body, tucks away as the body scrolls down and comes back on scrolling up, at the top, or with ☰.
const MZ_TABS = [["overview", "Overview"], ["kinetic", "Kinetic"], ["news", "News"], ["troops", "Troops"], ["air", "Air"], ["balance", "Balance"], ["agencies", "Agencies"], ["zones", "Zones"], ["territory", "Territory"], ["other", "Other"]];
function mzTabs(T, counts) {
  const ks = MZ_TABS.filter(([k]) => T[k]);
  if (!ks.length) return `<p class="small muted">Nothing on it in the picture.</p>`;
  if (ks.length === 1) return T[ks[0][0]];
  return `<div class="ctw"><div class="ctabs" role="tablist">${ks.map(([k, t], i) => `<button type="button" role="tab" data-ctab="${k}" aria-selected="${!i}"${i ? "" : ' class="cur"'}>${t}${counts && counts[k] ? ` <b>${n(counts[k])}</b>` : ""}</button>`).join("")}</div>`
    + ks.map(([k], i) => `<div class="ctp" data-ctp="${k}"${i ? " hidden" : ""}>${T[k]}</div>`).join("") + `</div>`;
}
document.addEventListener("click", e => {
  const t = e.target.closest("[data-ctab]");
  if (t) { const w = t.closest(".ctw"); if (!w) return; e.stopPropagation();
    w.querySelectorAll(":scope > .ctabs [data-ctab]").forEach(b => { const on = b === t; b.classList.toggle("cur", on); b.setAttribute("aria-selected", String(on)); });
    w.querySelectorAll(":scope > .ctp").forEach(p => { p.hidden = p.dataset.ctp !== t.dataset.ctab; });
    const sc = w.closest(".mzcb, .pobody, .sbcb"); if (sc) sc.scrollTop = 0; return; }
  const g = e.target.closest("[data-ctog]");
  if (g) { e.stopPropagation(); const c = g.closest(".mzcard, .popw"); if (c) c.classList.toggle("tuck"); }
});
// The tab row tucks as a card or pop-out scrolls down, and comes back on scrolling up or at the top.
const MZ_SCROLL = new WeakMap();
document.addEventListener("scroll", e => {
  const sc = e.target; if (!sc || !sc.matches || !sc.matches(".mzcard > .mzcb, .popw > .pobody")) return;
  const c = sc.parentElement, top = sc.scrollTop, was = MZ_SCROLL.get(sc) || 0; MZ_SCROLL.set(sc, top);
  if (top > 8 && top > sc.scrollHeight - sc.clientHeight - 48) return;     // at the bottom a phone's bounce is not a scroll up (see fit.js HDF)
  if (top < 8) c.classList.remove("tuck"); else if (top - was > 6) c.classList.add("tuck"); else if (was - top > 6) c.classList.remove("tuck");
}, true);
// The country a point on this map lies in, from the map's own country outlines; "" at sea.
function mzCountryAt(box, lon, lat) {
  const svg = box.querySelector(":scope > svg"); if (!svg || !box.mzGeo || box.mzGeo.length !== 4) return "";
  if (!svg.mzCtry) svg.mzCtry = [...svg.querySelectorAll("path[data-c]")].map(p => ({ name: p.dataset.c, rings: mzRings(p.getAttribute("d") || "", box.mzGeo, box.mzVB[2]) }));
  for (const c of svg.mzCtry) { let inside = false; for (const r of c.rings) if (mzInside([lon, lat], r)) inside = !inside; if (inside) return c.name; }
  return "";
}
// A mark's place: a street marker keeps it; a plain mark is worked back from its middle.
function mzMarkLL(box, m) {
  if (m.dataset.ll) return m.dataset.ll.split(",").map(Number);
  try { const b = m.getBBox(), svg = m.ownerSVGElement; let cx = b.x + b.width / 2, cy = b.y + b.height / 2;
    const ctm = m.getCTM && m.getCTM(), base = svg && svg.getCTM && svg.getCTM(); if (ctm && base) { const p = new DOMPoint(cx, cy).matrixTransform(base.inverse().multiply(ctm)); cx = p.x; cy = p.y; }
    return mzLonLat(box.mzGeo, box.mzVB[2], cx - box.mzVB[0], cy - box.mzVB[1]); } catch (_) { return null; }
}
const mzWhere = name => name ? `${typeof flag === "function" ? flag(name) : ""}${esc(name)}` : "At sea";
// What tab a mark goes under: its layer, or what it is.
function mzCat(m, J) {
  const lay = m && m.closest ? (m.closest("[data-layer]") || {}).dataset : null, L = (lay && lay.layer) || (m && m.dataset && m.dataset.layer) || "";
  if (/^(incidents|ucdp|fires|acled|ground)$/.test(L)) return "kinetic";
  if (/^(air|sats)$/.test(L) || (J && (J.air || J.sat))) return "air";
  if (/^(costs|arms)$/.test(L) || (m && m.dataset && m.dataset.balpop)) return "balance";
  if (/^(adiz|tfr)$/.test(L)) return "zones";
  if (L === "cip" || (J && (J.cm || J.ev))) return "news";
  if (m && m.classList && (m.classList.contains("dpm") || m.classList.contains("tfm") || m.classList.contains("dpb"))) return "troops";
  return "other";
}

// A legend entry tapped hides the marks it stands for, or shows them again. A theater's map keeps what is hidden when
// Forces, Incidents and S2 CIP swap and when the dates change. Marks can stand for several entries ("strike|inexact").
const mzOff = el => { const t = el.closest(".tmap"); return new Set(((t && t.dataset.mkoff) || "").split("\n").filter(Boolean)); };
function mzHide(svg) {
  const off = mzOff(svg), root = svg.closest(".mzw") || svg; root.querySelectorAll("[data-mk]").forEach(m => { m.style.display = m.dataset.mk.split("|").some(k => off.has(k)) ? "none" : ""; });
  if (root.mzLab) root.mzLab();
}
function mzKey(k) {
  const t = k.closest(".tmap"), svg = t ? t.querySelector(".mzw svg") : k.closest(".tml") && k.closest(".tml").parentElement.querySelector(".mzw svg");
  if (!svg) return;
  const off = mzOff(k), key = k.dataset.mk; off.has(key) ? off.delete(key) : off.add(key);
  if (t) { t.dataset.mkoff = [...off].join("\n"); mzPSet(t, "mkoff", t.dataset.mkoff); }
  (t || k.closest(".tml")).querySelectorAll(".tmk[data-mk]").forEach(x => { x.classList.toggle("off", off.has(x.dataset.mk)); x.setAttribute("aria-pressed", String(!off.has(x.dataset.mk))); });
  mzHide(svg);
}
document.addEventListener("click", e => { const k = e.target.closest(".tmk[data-mk]"); if (k) mzKey(k); });
document.addEventListener("keydown", e => { const k = (e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest(".tmk[data-mk]"); if (k) { e.preventDefault(); mzKey(k); } });

// Touching or clicking anywhere off the map that is on turns it off, and the page scrolls over it again.
document.addEventListener("pointerdown", e => { if (mzOn && !mzOn.contains(e.target)) { mzOn.classList.remove("mzon"); if (mzOn.mzArm) mzOn.mzArm(false); mzOn = null; } }, true);
let mzQueued = false;
new MutationObserver(() => { if (mzQueued) return; mzQueued = true;
  requestAnimationFrame(() => { mzQueued = false; mzSweep(); document.querySelectorAll("svg.map:not([data-mz]), svg.elmap:not([data-mz])").forEach(mzAttach); });
}).observe(document.body, { childList: true, subtree: true });

// Every map fits its window, so it is never seen in part: its room is the window's height less where it starts
// (when it starts in the window's top half; lower down, the window's whole height, so it fits once scrolled to).
// A theater's one map shapes itself to its room (warroom.js); other maps and the CIP map are capped to theirs.
function mzRoom(el) {
  const sc = el.closest(".wpbody, .fwscroll, .fwin, #dbody, .dlg-b, main .view.cur") || document.scrollingElement;
  const H = sc.clientHeight || innerHeight, top = el.getBoundingClientRect().top - sc.getBoundingClientRect().top + (sc.scrollTop || 0);
  return Math.max(260, (top < H / 2 ? H - top : H) - 14);
}
function mzFitAll() {
  document.querySelectorAll("main .view.cur .mzw, dialog[open] .mzw, #drawer.on .mzw").forEach(w => {
    if (w.closest(".tmap") || !w.offsetParent) return;
    const svg = w.querySelector(":scope > svg"); if (svg) svg.style.maxHeight = mzRoom(w) + "px"; });
  document.querySelectorAll("main .view.cur .cmcanvas").forEach(c => { if (!c.offsetParent) return;
    const h = mzRoom(c); if (Math.abs((parseFloat(c.style.height) || 0) - h) > 4) { c.style.height = h + "px"; c.style.minHeight = "0"; dispatchEvent(new Event("resize")); } });
}
let mzFitT = 0;
const mzFitSoon = () => { clearTimeout(mzFitT); mzFitT = setTimeout(mzFitAll, 120); };
new MutationObserver(mzFitSoon).observe(document.querySelector("main") || document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
addEventListener("resize", () => { if (!mzFitT) mzFitSoon(); });
if (typeof document !== "undefined") { setTimeout(mzLiveStart, 1500); document.addEventListener("visibilitychange", () => { if (!document.hidden && mzLiveOn()) mzLiveTick(); }); }
