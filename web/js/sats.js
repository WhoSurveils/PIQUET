/* ================= Satellites and aircraft tracks on the maps =================
   Satellites (Layers, off at first): CelesTrak's military and navigation satellites, their positions worked out on this
   device from the orbital elements Piquet reads once a day (satellite.js, SGP4), moved every 15 seconds while a map is on
   screen, with no further download. Each is a NATO space symbol coloured by its owner (friendly, hostile, neutral);
   a tap opens its card (name, NORAD number, owner, orbit, height, speed) and draws its ground track for the next orbit
   and the area it can see (to the horizon). A military aircraft's card draws where it flew over the last 6 hours.
   Turning either layer on when its reads are off first shows its data estimate and asks. */
const SAT_SRC = "/vendor/satellite-5.0.0.js";
const SAT = { d: null, at: 0, recs: new Map(), lib: null, t: 0, every: 15000 };
function satLib() {
  if (window.satellite && window.satellite.twoline2satrec) return Promise.resolve(window.satellite);
  if (!SAT.lib) SAT.lib = new Promise((ok, no) => { const js = document.createElement("script"); js.src = SAT_SRC; js.onload = () => ok(window.satellite);
    js.onerror = () => { SAT.lib = null; no(new Error("The satellite library could not load")); }; document.head.appendChild(js); });
  return SAT.lib;
}
// The elements, read from Piquet at most once an hour (they change once a day).
async function satData() {
  if (SAT.d && Date.now() - SAT.at < 3600e3) return SAT.d;
  const d = await api("/api/sats"), lib = await satLib();
  SAT.d = d; SAT.at = Date.now(); SAT.recs = new Map();
  for (const s of d.sats || []) { try { const r = lib.twoline2satrec(s.l1, s.l2); if (!r.error) SAT.recs.set(s.n, r); } catch (_) {} }
  return d;
}
// Where a satellite is at a time: latitude, longitude, height (km) and speed (km/s), or null.
function satAt(n, date) {
  const r = SAT.recs.get(n), lib = window.satellite; if (!r || !lib) return null;
  const pv = lib.propagate(r, date); if (!pv || !pv.position || typeof pv.position !== "object") return null;
  const g = lib.eciToGeodetic(pv.position, lib.gstime(date)), v = pv.velocity;
  const lat = lib.degreesLat(g.latitude), lon = lib.degreesLong(g.longitude);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  return { lat, lon, h: g.height, v: v ? Math.hypot(v.x, v.y, v.z) : 0 };
}
const satSym = s => "S" + (s.aff || "U") + "PPS-----";
const SAT_COL = { F: "#2E6FD8", H: "#D0312D", N: "#2E9B4F", U: "#C9A400" };
const satJ = s => ({ k: `Satellite, ${s.g === "gnss" ? "navigation" : "military"}`, h: s.name, sat: s.n });
// The satellite's card: what it is, whose, its orbit, and where it is now.
function satCard(n) {
  const s = (SAT.d && SAT.d.sats || []).find(x => x.n === n); if (!s) return `<p class="small muted">Not in the list any more.</p>`;
  const p = satAt(n, new Date()), f = (v, u) => v == null || v === "" ? "" : `${typeof v === "number" ? Math.round(v).toLocaleString() : esc(v)}${u}`;
  const rows = [["NORAD", `${s.n}${s.id ? ` · ${esc(s.id)}` : ""}`], ["Owner", esc(s.own)], ["Orbit", esc(s.orbit || "")], ["Period", s.per ? `${(+s.per).toFixed(1)} min` : ""],
    ["Inclination", s.inc != null ? `${(+s.inc).toFixed(1)}°` : ""], ["Height", s.apo ? `${f(s.peri, "")} to ${f(s.apo, " km")}` : ""],
    ["Launched", esc(s.launch || "")], ["Status", esc(s.status || "")],
    ["Now", p ? `${p.lat.toFixed(2)}, ${p.lon.toFixed(2)} · ${Math.round(p.h).toLocaleString()} km up · ${p.v.toFixed(2)} km/s` : "not worked out"]].filter(r => r[1]);
  return `<div class="mzm"><div class="small muted">Satellite · ${esc(s.g === "gnss" ? "navigation" : "military")}</div><b>${esc(s.name)}</b>
    <table class="small satt">${rows.map(([a, b]) => `<tr><th>${a}</th><td>${b}</td></tr>`).join("")}</table>
    <div class="small muted">Ground track: the next orbit. Shaded: the area it can see, to the horizon. Worked out on this device from CelesTrak's elements${SAT.d && SAT.d.at ? `, read ${posted(SAT.d.at)}` : ""}.</div>
    <div class="row small mzrow"><a class="small" href="https://celestrak.org/satcat/table-satcat.php?CATNR=${s.n}" target="_blank" rel="noopener noreferrer">CelesTrak ↗</a></div><span hidden data-sattrack="${s.n}"></span></div>`;
}
// The aircraft's card adds when it was heard and its track.
function airCardMore(j) {
  return `<div class="small">Heard ${j.t ? posted(j.t) : "at a time not given"}${j.t && Date.now() / 1000 - j.t > 1800 ? " (old: it may have moved far since)" : ""}. Its track over the last 6 hours is drawn.</div><span hidden data-airtrack="${esc(j.air)}"></span>`;
}

// ---- drawing on one map (plain and street)
// Piquet holds live aircraft and satellites off for now (signals.py LIVE_TRACKS_OFF): nothing drawn, neither turned on.
const liveOff = box => !!(box && box.tmMap && (box.tmMap.reads || {}).off);
function satMaps() { return [...document.querySelectorAll(".tmap")].filter(t => t.offsetParent && t.querySelector(".mzw") && t.tmMap && !liveOff(t)); }
async function satTick() {
  clearTimeout(SAT.t);
  const maps = satMaps().filter(t => tmlOn(t, "sats"));
  if (maps.length && !document.hidden) {
    try { await satData(); } catch (e) { SAT.t = setTimeout(satTick, 60000); return; }
    const now = new Date();
    maps.forEach(t => satDraw(t, now));
  }
  SAT.t = setTimeout(satTick, SAT.every);
}
function satDraw(box, now) {
  const z = box.querySelector(".mzw"), svg = z && z.querySelector(":scope > svg"); if (!svg || !z.mzVB || !SAT.d) return;
  const NS = "http://www.w3.org/2000/svg", [lon0, lat0, lon1, lat1] = z.mzGeo;
  let g = svg.querySelector('g.satg[data-layer="sats"]'); if (!g) { g = document.createElementNS(NS, "g"); g.setAttribute("class", "satg"); g.dataset.layer = "sats"; svg.appendChild(g); }
  const want = new Map();
  for (const s of SAT.d.sats || []) { const p = satAt(s.n, now); if (!p) continue;
    if (p.lon < lon0 || p.lon > lon1 || p.lat < lat0 || p.lat > lat1) continue; want.set(s.n, [s, p]); }
  // Plain map: each mark moved where it is now; its symbol drawn again there.
  g.querySelectorAll("[data-satn]").forEach(c => { if (!want.has(+c.dataset.satn)) { const nx = c.nextElementSibling; if (nx && nx.classList.contains("msym")) nx.remove(); c.remove(); } });
  for (const [n, [s, p]] of want) {
    const [x, y] = mzXY(z, p.lat, p.lon); let c = g.querySelector(`[data-satn="${n}"]`);
    if (!c) { c = document.createElementNS(NS, "circle"); c.setAttribute("r", "3.2"); c.setAttribute("fill", SAT_COL[s.aff] || SAT_COL.U); c.setAttribute("stroke", "#111"); c.setAttribute("stroke-width", ".5");
      c.dataset.satn = n; c.dataset.mk = "sats"; c.dataset.j = JSON.stringify(satJ(s)); c.dataset.sym = satSym(s); c.dataset.symlab = `${({ F: "Friendly", H: "Hostile", N: "Neutral", U: "Unknown" })[s.aff] || "Unknown"} satellite`; g.appendChild(c); }
    if (c.getAttribute("cx") !== x.toFixed(1) || c.getAttribute("cy") !== y.toFixed(1)) {
      c.setAttribute("cx", x.toFixed(1)); c.setAttribute("cy", y.toFixed(1));
      const nx = c.nextElementSibling; if (nx && nx.classList.contains("msym")) nx.remove(); c.classList.remove("symd"); }
  }
  g.style.display = tmlOn(box, "sats") ? "" : "none";
  mzSym(svg);
  // Street map: one marker each, moved with setLngLat.
  const ml = z.mzMl, lib = window.maplibregl;
  if (!ml || !lib) { if (z.satMk) { z.satMk.forEach(m => m.remove()); z.satMk = null; } return; }
  if (z.satMl !== ml) { if (z.satMk) z.satMk.forEach(m => m.remove()); z.satMk = new Map(); z.satMl = ml; }
  z.satMk.forEach((m, n) => { if (!want.has(n)) { m.remove(); z.satMk.delete(n); } });
  for (const [n, [s, p]] of want) {
    let m = z.satMk.get(n);
    if (!m) { const d = document.createElement("div"); d.className = "mzmk"; d.dataset.layer = "sats"; d.dataset.mk = "sats"; d.dataset.j = JSON.stringify(satJ(s));
      const S = mzSymOn(z) && window.ms && window.ms.Symbol ? msSvg(satSym(s), 15) : null;
      d.innerHTML = S ? S.svg : `<svg width="10" height="10" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="${SAT_COL[s.aff] || SAT_COL.U}" stroke="#111" stroke-width="1"/></svg>`;
      m = new lib.Marker({ element: d, anchor: "center" }).setLngLat([p.lon, p.lat]).addTo(ml); z.satMk.set(n, m); }
    else m.setLngLat([p.lon, p.lat]);
    m.getElement().hidden = !tmlOn(box, "sats");
  }
}

// ---- a track and an area drawn for the open card, taken off when it closes
// Lines split where they cross the date line, so none is drawn across the whole map.
function trkSplit(pts) {
  const out = [[]];
  pts.forEach((p, i) => { if (i && Math.abs(p[1] - pts[i - 1][1]) > 180) out.push([]); out[out.length - 1].push(p); });
  return out.filter(l => l.length > 1);
}
function trkCircle(lat, lon, deg) {
  const r = Math.PI / 180, p1 = lat * r, l1 = lon * r, d = deg * r, out = [];
  for (let i = 0; i <= 96; i++) { const t = i / 96 * 2 * Math.PI, p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(t));
    let l2 = l1 + Math.atan2(Math.sin(t) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2)); l2 = ((l2 / r + 540) % 360) - 180; out.push([p2 / r, l2]); }
  return out;
}
function mzTrackClear(z) {
  if (!z) return; z.querySelectorAll(":scope > svg g.mztrk").forEach(g => g.remove());
  const ml = z.mzMl; if (ml && ml.getSource && ml.getSource("mztrk")) { try { ml.getSource("mztrk").setData({ type: "FeatureCollection", features: [] }); } catch (_) {} }
}
// lines: [[lat, lon], ...] each; area: one ring [[lat, lon], ...] (filled only when it crosses neither the date line nor a pole).
function mzTrackDraw(z, lines, area, color) {
  mzTrackClear(z);
  const svg = z.querySelector(":scope > svg"); if (!svg || !z.mzVB) return;
  const NS = "http://www.w3.org/2000/svg", g = document.createElementNS(NS, "g"); g.setAttribute("class", "mztrk");
  const parts = lines.flatMap(trkSplit), ring = area && area.length ? area : null;
  const fillOk = ring && trkSplit(ring).length === 1 && Math.abs(ring[0][1] - ring[ring.length - 1][1]) < 1;
  const path = l => l.map((p, i) => (i ? "L" : "M") + mzXY(z, p[0], p[1]).map(v => v.toFixed(1)).join(",")).join("");
  g.innerHTML = (ring ? (fillOk ? `<path d="${path(ring)}Z" fill="${color}" fill-opacity=".1" stroke="${color}" stroke-opacity=".7" stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke" pointer-events="none"/>`
      : trkSplit(ring).map(l => `<path d="${path(l)}" fill="none" stroke="${color}" stroke-opacity=".7" stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke" pointer-events="none"/>`).join("")) : "")
    + parts.map(l => `<path d="${path(l)}" fill="none" stroke="#111" stroke-opacity=".55" stroke-width="4" vector-effect="non-scaling-stroke" pointer-events="none"/><path d="${path(l)}" fill="none" stroke="${color}" stroke-width="2.2" vector-effect="non-scaling-stroke" pointer-events="none"/>`).join("");
  svg.appendChild(g);
  const ml = z.mzMl; if (!ml || !ml.isStyleLoaded || !ml.isStyleLoaded()) return;
  const ll = l => l.map(p => [p[1], p[0]]);
  const feats = parts.map(l => ({ type: "Feature", properties: { k: "line" }, geometry: { type: "LineString", coordinates: ll(l) } }));
  if (ring) { if (fillOk) feats.push({ type: "Feature", properties: { k: "area" }, geometry: { type: "Polygon", coordinates: [ll(ring)] } });
    else trkSplit(ring).forEach(l => feats.push({ type: "Feature", properties: { k: "edge" }, geometry: { type: "LineString", coordinates: ll(l) } })); }
  const data = { type: "FeatureCollection", features: feats };
  try {
    if (ml.getSource("mztrk")) ml.getSource("mztrk").setData(data);
    else { ml.addSource("mztrk", { type: "geojson", data });
      ml.addLayer({ id: "mztrk-area", type: "fill", source: "mztrk", filter: ["==", ["get", "k"], "area"], paint: { "fill-color": color, "fill-opacity": .1 } });
      ml.addLayer({ id: "mztrk-edge", type: "line", source: "mztrk", filter: ["!=", ["get", "k"], "line"], paint: { "line-color": color, "line-width": 1.5, "line-dasharray": [3, 2], "line-opacity": .8 } });
      ml.addLayer({ id: "mztrk-case", type: "line", source: "mztrk", filter: ["==", ["get", "k"], "line"], paint: { "line-color": "#111", "line-width": 4.5, "line-opacity": .5 } });
      ml.addLayer({ id: "mztrk", type: "line", source: "mztrk", filter: ["==", ["get", "k"], "line"], paint: { "line-color": color, "line-width": 2.5 } }); }
    ["mztrk-area", "mztrk-edge"].forEach(id => ml.setPaintProperty(id, id === "mztrk-area" ? "fill-color" : "line-color", color));
    ml.setPaintProperty("mztrk", "line-color", color);
  } catch (_) {}
}
// A card just opened on a map: a satellite's next orbit and its area, or an aircraft's last 6 hours.
async function mzCardOpened(z, card) {
  const st = card.querySelector("[data-sattrack]"), at = card.querySelector("[data-airtrack]");
  if (st) { const n = +st.dataset.sattrack, r = SAT.recs.get(n); if (!r) return;
    const per = 2 * Math.PI / r.no, t0 = Date.now(), pts = [];
    for (let i = 0; i <= 180; i++) { const p = satAt(n, new Date(t0 + i / 180 * per * 60000)); if (p) pts.push([p.lat, p.lon]); }
    const p = satAt(n, new Date(t0)), lam = p ? Math.acos(6371 / (6371 + Math.max(0, p.h))) * 180 / Math.PI : 0;
    const s = (SAT.d.sats || []).find(x => x.n === n) || {};
    mzTrackDraw(z, [pts], p ? trkCircle(p.lat, p.lon, lam) : null, SAT_COL[s.aff] || SAT_COL.U); return; }
  if (at) { let d; try { d = await api(`/api/airtrack?hex=${encodeURIComponent(at.dataset.airtrack)}`); } catch (_) { return; }
    if (!card.isConnected || !(d.pts || []).length) return;
    mzTrackDraw(z, [d.pts.map(p => [p[0], p[1]])], null, "#D35400"); }
}

// ---- turning a layer on: its estimate first when its reads are off
async function mapLayerOn(box, id) {
  const R = (box.tmMap && box.tmMap.reads) || {};
  if ((id === "sats" || id === "air") && R.off) { toast("Live aircraft and satellites are turned off for now."); return false; }
  if (id === "sats") {
    if (!R.sats) { if (!await askData("sats", {}, null, "Turn on")) return false;
      try { await post("/api/sats/set", { on: true }); } catch (e) { toast(e.message); return false; }
      document.querySelectorAll(".tmap").forEach(t => { if (t.tmMap) t.tmMap.reads = { ...(t.tmMap.reads || {}), sats: true }; });
      SAT.at = 0; toast("Satellites: reading CelesTrak's elements"); setTimeout(() => { SAT.at = 0; satTick(); }, 5000); }
    return true;
  }
  if (id === "air" && !R.air) {
    if (!await askData("air", { every: 15 }, null, "Start")) return false;
    try { await post("/api/aircraft/set", { every: 15 }); } catch (e) { toast(e.message); return false; }
    document.querySelectorAll(".tmap").forEach(t => { if (t.tmMap) t.tmMap.reads = { ...(t.tmMap.reads || {}), air: 15 }; });
    toast("Military aircraft: read every 15 minutes"); setTimeout(() => { if (box.isConnected) tmapLoad(box); }, 8000);
  }
  return true;
}
document.addEventListener("tmloaded", e => { const box = e.target.closest && e.target.closest(".tmap"); if (box && tmlOn(box, "sats")) satTick(); });
document.addEventListener("mzstreet", e => { const box = e.target.closest && e.target.closest(".tmap"); if (box && !liveOff(box) && tmlOn(box, "sats")) satDraw(box, new Date()); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) satTick(); });
