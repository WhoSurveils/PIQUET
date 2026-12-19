/* ================= Symbols & Icons: every symbol and icon in one panel =================
   Chips along the top: All · Simple · Forces · NATO · Places · Lucide · Tabler · My icons. All shows every set in one
   grid under its own heading; the search finds names, tags and other names (armor and armour, UAV and drone) across
   every set at once, and a NATO code works too. Forces is the group-of-soldiers mark in its side's colour with the
   country's flag small above. NATO builds a standard symbol from pictures: whose, what, size, then a live preview read
   back in words. My icons takes the reader's own SVG, PNG, JPEG or WebP files.
   symPick({ title, selected, onPick, forces: [{id, name, cc, side}], noPics }) resolves to the item picked
   ({ id, name, svg, set, color, raw, sidc?, side?, src? }) or null. With onPick the panel stays docked beside the
   work and each tap places again (a stamp) until it is closed. */
const SP = { o: null, set: "all", q: "", side: "H", size: "-", hq: false, nato: "Land units", whose: "", color: "#16191D", pinned: false, res: null, cat: null, packs: {}, more: {} };
const SP_RECENT_KEY = "piquet.symRecent";
const SP_SETS = [["all", "All"], ["simple", "Simple"], ["forces", "Forces"], ["nato", "NATO"], ["places", "Places"], ["lucide", "Lucide"], ["tabler", "Tabler"], ["mine", "My icons"]];
const SP_SIDES = [["F", "Friendly"], ["H", "Hostile"], ["N", "Neutral"], ["U", "Unknown"]];
// Unit sizes, as the marks above a NATO symbol and their names.
const SP_SIZES = [["-", "", "None"], ["A", "Ø", "Team"], ["B", "•", "Squad"], ["C", "••", "Section"], ["D", "•••", "Platoon"], ["E", "|", "Company"], ["F", "||", "Battalion"],
  ["G", "|||", "Regiment"], ["H", "X", "Brigade"], ["I", "XX", "Division"], ["J", "XXX", "Corps"], ["K", "XXXX", "Army"]];
const SP_INKS = ["#16191D", "#2E6FD8", "#D0312D", "#2E9E5B", "#C99A06", "#E67E22", "#7D3C98", "#FFFFFF"];
// [dimension letter, function code, name], grouped; every code checked against milsymbol
const SP_NATO = {
  "Land units": [["G", "UCI", "infantry"], ["G", "UCIZ", "mechanised infantry"], ["G", "UCIM", "motorised infantry"], ["G", "UCIA", "airborne infantry"], ["G", "UCIL", "light infantry"],
    ["G", "UCA", "armour"], ["G", "UCAT", "tracked armour"], ["G", "UCAW", "wheeled armour"], ["G", "UCAA", "anti-armour"], ["G", "UCR", "reconnaissance"], ["G", "UCRVA", "armoured reconnaissance"],
    ["G", "UCF", "artillery"], ["G", "UCFHE", "self-propelled artillery"], ["G", "UCFM", "mortar"], ["G", "UCFR", "rocket artillery"], ["G", "UCFRM", "multiple rocket launcher"],
    ["G", "UCD", "air defence"], ["G", "UCDM", "missile air defence"], ["G", "UCDG", "gun air defence"], ["G", "UCE", "engineer"], ["G", "UCEC", "combat engineer"],
    ["G", "UCV", "aviation"], ["G", "UCVR", "rotary-wing aviation"], ["G", "UCS", "internal security"], ["G", "UCM", "missile"], ["G", "USM", "medical"], ["G", "USS", "supply"],
    ["G", "UUS", "signals"], ["G", "UUM", "military intelligence"], ["G", "UUA", "chemical, biological, radiological, nuclear"], ["G", "UH", "special operations"], ["G", "U", "unit"]],
  "Vehicles": [["G", "EVAT", "tank"], ["G", "EVAA", "armoured personnel carrier"], ["G", "EVAI", "infantry fighting vehicle"], ["G", "EVAC", "armoured car"],
    ["G", "EWHH", "howitzer"], ["G", "EWHL", "light howitzer"], ["G", "EWR", "rocket launcher"], ["G", "EWRR", "multiple rocket launcher"], ["G", "EWM", "missile launcher"],
    ["G", "EWMA", "air defence missile launcher"], ["G", "EWMS", "surface-to-surface missile launcher"], ["G", "EWA", "air defence gun"], ["G", "EWD", "direct fire gun"],
    ["G", "EWT", "anti-tank weapon"], ["G", "EVU", "utility vehicle"], ["G", "EVUB", "bus"], ["G", "EVC", "engineer vehicle"], ["G", "ES", "sensor"], ["G", "ESR", "radar"], ["G", "EXM", "mine"]],
  "Air": [["A", "MF", "military aircraft"], ["A", "MFF", "fighter"], ["A", "MFB", "bomber"], ["A", "MFA", "attack aircraft"], ["A", "MFC", "cargo aircraft"], ["A", "MFK", "tanker"],
    ["A", "MFP", "patrol aircraft"], ["A", "MFR", "reconnaissance aircraft"], ["A", "MFRW", "early warning aircraft"], ["A", "MFJ", "electronic warfare aircraft"], ["A", "MFQ", "drone"],
    ["A", "MH", "military helicopter"], ["A", "MHA", "attack helicopter"], ["A", "MHU", "utility helicopter"], ["A", "MHC", "cargo helicopter"], ["A", "CF", "civil aircraft"], ["A", "CH", "civil helicopter"]],
  "Sea": [["S", "CL", "warship"], ["S", "CLCV", "aircraft carrier"], ["S", "CLBB", "battleship"], ["S", "CLCC", "cruiser"], ["S", "CLDD", "destroyer"], ["S", "CLFF", "frigate"],
    ["S", "CLLL", "littoral combat ship"], ["S", "CA", "amphibious ship"], ["S", "CM", "mine warfare ship"], ["S", "CP", "patrol ship"], ["S", "G", "naval group"],
    ["S", "XM", "merchant ship"], ["S", "XMC", "cargo ship"], ["S", "XMO", "oiler"], ["S", "XF", "fishing vessel"], ["S", "XL", "law enforcement vessel"], ["S", "XH", "hovercraft"],
    ["U", "S", "submarine"], ["U", "SN", "nuclear submarine"], ["U", "SC", "conventional submarine"], ["U", "SU", "unmanned underwater vehicle"], ["U", "WT", "torpedo"], ["U", "WM", "sea mine"]],
  "Missiles": [["A", "WM", "missile in flight"], ["A", "WMS", "surface-launched missile"], ["A", "WMA", "air-launched missile"], ["A", "WMCM", "cruise missile"]],
  "Places": [["G", "I", "installation"], ["G", "IBA", "airport"], ["G", "IBN", "seaport"], ["G", "IE", "equipment manufacture"], ["G", "IG", "government leadership"],
    ["G", "IMN", "nuclear plant"], ["G", "IP", "petroleum facility"], ["G", "IR", "raw materials"], ["G", "IT", "telecommunications"], ["G", "IU", "utilities"], ["G", "IX", "medical facility"]],
};
// Other names for the same thing: a word of the search finds any name in its group.
const SP_SYN = [["armour", "armor", "armoured", "armored", "tank", "tanks"], ["drone", "drones", "uav", "uas", "unmanned"], ["rocket artillery", "mlrs", "multiple rocket launcher", "himars", "grad"],
  ["artillery", "arty", "howitzer", "gun", "guns", "cannon"], ["helicopter", "heli", "chopper", "rotary"], ["aircraft", "plane", "jet", "airplane", "aeroplane", "fighter"],
  ["ship", "boat", "vessel", "warship", "navy", "naval"], ["submarine", "sub"], ["infantry", "troops", "soldiers", "soldier", "foot", "forces"], ["air defence", "air defense", "sam", "anti-aircraft", "patriot"],
  ["missile", "missiles", "rocket", "rockets"], ["explosion", "blast", "strike", "impact", "bomb"], ["hospital", "medical", "medic"], ["airport", "airfield", "airbase", "air base"],
  ["port", "harbour", "harbor", "seaport", "anchor"], ["checkpoint", "roadblock", "barrier"], ["truck", "lorry"], ["car", "vehicle", "auto"], ["recon", "reconnaissance", "scout"],
  ["engineer", "engineers", "sapper"], ["mine", "ied"], ["fire", "burning", "flame"], ["city", "town", "urban", "buildings"], ["house", "home", "building"], ["radar", "sensor"]];
const SP_SIDEWORDS = { hostile: "H", enemy: "H", red: "H", friendly: "F", friend: "F", own: "F", blue: "F", neutral: "N", unknown: "U" };

function spSidc(dim, fn, side, size, hq) {
  const unit = /^U/.test(fn) && dim === "G";
  return `S${side}${dim}P${fn.padEnd(6, "-")}${unit && hq ? "A" : "-"}${unit ? size : "-"}---`;
}
const spSideName = s => (SP_SIDES.find(x => x[0] === s) || SP_SIDES[3])[1];
function spNatoName(fn, name, side, size, dim, hq) {
  const unit = /^U/.test(fn) && dim === "G", z = unit && size !== "-" ? " " + SP_SIZES.find(x => x[0] === size)[2].toLowerCase() : "";
  return `${spSideName(side)} ${name}${z}${unit && hq ? ", HQ" : ""}`;
}
function spMs(sidc, size = 26) { try { return window.ms && window.ms.Symbol ? new ms.Symbol(sidc, { size }).asSVG() : ""; } catch (_) { return ""; } }
function spRecent() { try { return JSON.parse(localStorage.getItem(SP_RECENT_KEY) || "[]").filter(x => x && x.id).slice(0, 15); } catch (_) { return []; } }
function spRemember(x) { try { localStorage.setItem(SP_RECENT_KEY, JSON.stringify([{ id: x.id, name: x.name, svg: x.svg, set: x.set, src: x.src }, ...spRecent().filter(r => r.id !== x.id)].slice(0, 15))); } catch (_) {} }

/* ----- the drawings ----- */
// The forces mark: three soldiers in the side's colour, a white edge round each, the flag small above.
function forcesSvg(col, cc, est, px = 40, one = false) {
  const flag = cc ? `<image href="/flags/${esc(cc)}.svg" x="14" y="1" width="12" height="8" preserveAspectRatio="none"/><rect x="14" y="1" width="12" height="8" fill="none" stroke="#17202C" stroke-width=".8"/>` : "";
  const fig = one ? `<circle cx="20" cy="15" r="4"/><path d="M13.5 39V27.5a6.5 6.5 0 0 1 13 0V39z"/><path d="M25 21l6.5-9.5 1.3.9-6.5 9.5z"/>`
    : `<circle cx="9" cy="17" r="3.3"/><path d="M4 39v-9.5a5 5 0 0 1 10 0V39z"/><circle cx="31" cy="17" r="3.3"/><path d="M26 39v-9.5a5 5 0 0 1 10 0V39z"/><circle cx="20" cy="14.5" r="3.8"/><path d="M14 39V26.5a6 6 0 0 1 12 0V39z"/><path d="M25.5 20l6-9 1.3.9-6 9z"/>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${(px * 1.05).toFixed(0)}" viewBox="0 0 40 42">${flag}<g fill="${col}" fill-opacity="${est ? .6 : .95}" stroke="#FFFFFF" stroke-width="1.6" stroke-linejoin="round" paint-order="stroke"${est ? ` stroke-dasharray="2.4 1.4"` : ""}>${fig}</g></svg>`;
}
const spStroke = (d, col) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="${col}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</g></svg>`;
const spInk = (svg, col) => svg.replace(/#16191D/gi, col);
const spSideCol = s => ((SP.cat || {}).sides || {})[s] || { F: "#2E6FD8", H: "#D0312D", N: "#2E9E5B", U: "#C99A06" }[s];

async function spCatalog() {
  if (!SP.cat) { try { SP.cat = await api("/api/symbols"); } catch (_) { SP.cat = { silhouettes: [], pictograms: [], sides: {}, countries: [], icons: [] }; } }
  return SP.cat;
}
async function spPack(k) {
  if (!SP.packs[k]) SP.packs[k] = fetch(`/vendor/icons/${k}.json`).then(r => r.ok ? r.json() : {}).catch(() => ({}));
  return SP.packs[k];
}
// Each set's items: { id, name, tags, set, svg, raw (a drawing the host keeps whole), src (a picture) }
function spItems(set) {
  const C = SP.cat || {}, col = SP.color;
  if (set === "simple") return [...(C.silhouettes || []).filter(s => s.group !== "Places").map(s => ({ id: s.id, name: s.name, tags: s.group, set, group: s.group, svg: spInk(s.svg, col) })),
    ...(C.pictograms || []).map(s => ({ id: s.id, name: s.name, tags: "pictogram", set, group: "Pictograms", svg: `<svg viewBox="0 0 24 24"><path d="${esc(s.d)}" fill="${col}" fill-rule="evenodd"/></svg>` }))];
  if (set === "places") return (C.silhouettes || []).filter(s => s.group === "Places").map(s => ({ id: s.id, name: s.name, tags: "place", set, svg: spInk(s.svg, col) }));
  if (set === "forces") return spForceTiles();
  if (set === "nato") return spNatoTiles(SP.nato);
  if (set === "lucide" || set === "tabler") { const P = SP.packs[set + "!"] || {};
    return Object.entries(P).map(([n, v]) => ({ id: (set === "lucide" ? "lu-" : "tb-") + n, name: n.replace(/-/g, " "), tags: v[1] + " " + (v[2] || ""), set, raw: true, svg: spStroke(v[0], col) })); }
  if (set === "mine") return (C.icons || []).filter(i => i.kind === "svg" || !(SP.o || {}).noPics).map(i => ({ id: "my-" + i.id, name: i.name, tags: i.tags || "", set, raw: i.kind === "svg",
    svg: i.kind === "svg" ? (i.mono ? i.svg.replace(/(fill|stroke)="(?!none)[^"]+"/g, `$1="${col}"`) : i.svg) : `<img src="${esc(i.src)}" alt="">`, src: i.src, my: i.id }));
  return [];
}
function spForceTiles() {
  const F = (SP.o || {}).forces || [], w = F.find(f => f.id === SP.whose), side = w ? w.side : SP.side, cc = w ? w.cc : "", col = spSideCol(side), who = w ? w.name : spSideName(side);
  return [["g", "Forces", false], ["g", "Forces, estimate", true], ["s", "Detachment", false]].map(([k, n, est]) => ({ id: `fx-${side}-${cc || "x"}-${k}${est ? "e" : ""}`, name: `${who} ${n.toLowerCase()}`,
    tags: "troops soldiers group forces", set: "forces", raw: true, side, cc, svg: forcesSvg(col, cc, est, 40, k === "s") }));
}
function spNatoTiles(group, side = SP.side, size = SP.size, hq = SP.hq) {
  return (SP_NATO[group] || []).map(([dim, fn, name]) => { const sidc = spSidc(dim, fn, side, size, hq);
    return { id: "ms-" + sidc, sidc, side, name: spNatoName(fn, name, side, size, dim, hq), label: name[0].toUpperCase() + name.slice(1), tags: group, set: "nato", raw: true, nato: true, svg: spMs(sidc) }; });
}

/* ----- the panel ----- */
function spDlg() {
  let d = document.getElementById("spdlg"); if (d) return d;
  d = document.createElement("dialog"); d.id = "spdlg"; d.className = "spdlg"; d.setAttribute("aria-labelledby", "sptitle");
  d.innerHTML = `<div class="spw">
    <header class="sphead"><b id="sptitle">Symbols &amp; Icons</b><input type="search" id="spq" placeholder="tank, drone, artillery battalion, enemy HQ" aria-label="Search symbols and icons by name" autocomplete="off">
      <button type="button" id="spclose">Done</button></header>
    <nav class="sptabs" id="sptabs" role="tablist" aria-label="Sets"></nav>
    <div class="spnato" id="spnato" hidden></div>
    <div class="spgrid" id="spgrid" role="listbox" aria-label="Symbols and icons"></div>
    <input type="file" id="spfile" accept=".svg,image/svg+xml,image/png,image/jpeg,image/webp" multiple hidden>
  </div>`;
  document.body.appendChild(d);
  d.querySelector("#spq").oninput = e => { SP.q = e.target.value.trim().toLowerCase(); spDraw(); };
  d.querySelector("#spclose").onclick = () => spEnd(null);
  d.querySelector("#spfile").onchange = e => { spImport([...e.target.files]); e.target.value = ""; };
  d.addEventListener("cancel", e => { e.preventDefault(); spEnd(null); });
  d.addEventListener("dragover", e => { if (SP.set === "mine") e.preventDefault(); });
  d.addEventListener("drop", e => { if (SP.set !== "mine") return; e.preventDefault(); spImport([...e.dataTransfer.files]); });
  d.addEventListener("click", e => {
    const t = e.target.closest("[data-spset]"); if (t) { SP.set = t.dataset.spset; SP.q = ""; d.querySelector("#spq").value = ""; spShow(); return; }
    const g = e.target.closest("[data-spng]"); if (g) { SP.nato = g.dataset.spng; spDraw(); return; }
    const s = e.target.closest("[data-spside]"); if (s) { SP.side = s.dataset.spside; SP.whose = ""; spDraw(); return; }
    const w = e.target.closest("[data-spwho]"); if (w) { SP.whose = w.dataset.spwho; const f = (SP.o.forces || []).find(x => x.id === SP.whose); if (f) SP.side = f.side; spDraw(); return; }
    const z = e.target.closest("[data-spsize]"); if (z) { SP.size = z.dataset.spsize; spDraw(); return; }
    if (e.target.closest("[data-sphq]")) { SP.hq = !SP.hq; spDraw(); return; }
    const c = e.target.closest("[data-spink]"); if (c) { SP.color = c.dataset.spink; spDraw(); return; }
    const m = e.target.closest("[data-spmore]"); if (m) { SP.more[m.dataset.spmore] = true; spDraw(); return; }
    if (e.target.closest("[data-spimport]")) { d.querySelector("#spfile").click(); return; }
    const it = e.target.closest("[data-spid]"); if (it) spTake(it.dataset.spid);
  });
  d.addEventListener("input", e => { if (e.target.id === "spinkc") { SP.color = e.target.value; spDraw(); } });
  // Right-click on one of My icons: rename, tags, delete.
  if (typeof stMenuBind === "function") stMenuBind(d, el => { const t = el.closest("[data-spmy]"); if (!t) return null; const id = t.dataset.spmy, i = (SP.cat.icons || []).find(x => x.id === id);
    return i ? [{ label: "Delete", danger: true, key: "Del", run: () => spIconDel(i) }] : null; });
  return d;
}
async function symPick(o) {
  const d = spDlg();
  SP.o = Object.assign({ title: "Symbols & Icons" }, o || {}); SP.q = ""; d.querySelector("#spq").value = "";
  d.querySelector("#sptitle").textContent = SP.o.title;
  // With a host that places again and again, the panel docks beside the work instead of covering it.
  SP.pinned = !!SP.o.onPick && innerWidth > 700; d.classList.toggle("docked", SP.pinned);
  if (SP.o.forces && SP.o.forces.length && !SP.o.forces.some(f => f.id === SP.whose)) SP.whose = "";
  if (SP.o.set) SP.set = SP.o.set;
  if (SP.o.sets && !SP.o.sets.includes(SP.set)) SP.set = SP.o.sets[0];
  try { if (typeof msLoad === "function") await msLoad(); } catch (_) {}
  await spCatalog(); await spShow();
  if (!d.open) SP.pinned ? d.show() : d.showModal();
  d.querySelector("#spq").focus();
  return new Promise(res => { SP.res = res; });
}
function spEnd(v) {
  const d = spDlg(); if (d.open) d.close();
  const was = SP.pinned; SP.pinned = false;
  const r = SP.res; SP.res = null; if (r) r(v || null);
  if (was && SP.o && SP.o.onEnd) SP.o.onEnd();
}
// Lucide and Tabler load when their set, All or a search first needs them.
async function spShow() {
  const need = SP.q || SP.set === "all" ? ["lucide", "tabler"] : SP.set === "lucide" || SP.set === "tabler" ? [SP.set] : [];
  const miss = need.filter(k => !SP.packs[k + "!"]);
  spDraw(); if (!miss.length) return;
  await Promise.all(miss.map(async k => { SP.packs[k + "!"] = await spPack(k); }));
  spDraw();
}
function spTake(id) {
  const x = spFind(id); if (!x) return;
  const out = { ...x, color: SP.color };
  if (!out.name && x.nato) out.name = "NATO symbol";
  spRemember(out);
  if (SP.pinned && SP.o.onPick) { SP.o.onPick(out); spDlg().querySelectorAll("[data-spid]").forEach(e => e.setAttribute("aria-selected", String(e.dataset.spid === id))); return; }
  spEnd(out);
}
function spFind(id) {
  if (id.startsWith("ms-")) { const sidc = id.slice(3), f = SP.last && SP.last.find(x => x.id === id); return f || { id, sidc, side: sidc[1], name: "NATO symbol", set: "nato", raw: true, nato: true, svg: spMs(sidc) }; }
  const f = (SP.last || []).find(x => x.id === id); if (f) return f;
  const r = spRecent().find(x => x.id === id); return r ? { ...r, raw: !id.startsWith("sil-") } : null;
}

// The search: each word must be found in the item's name, tags or set, by itself or by another of its names; side,
// size and HQ words build the NATO symbols found.
function spSearch() {
  const words = SP.q.split(/\s+/).filter(Boolean), syn = w => (SP_SYN.find(g => g.includes(w)) || [w]);
  let side = SP.side, size = SP.size, hq = false;
  const rest = words.filter(w => { if (SP_SIDEWORDS[w]) { side = SP_SIDEWORDS[w]; return false; } const z = SP_SIZES.find(x => x[2].toLowerCase() === w.replace(/s$/, ""));
    if (z && z[0] !== "-") { size = z[0]; return false; } if (w === "hq" || w === "headquarters") { hq = true; return false; } return true; });
  const hit = x => { const s = `${x.name} ${x.label || ""} ${x.tags || ""} ${x.set}`.toLowerCase(); return rest.every(w => syn(w).some(v => s.includes(v))); };
  const out = [];
  if (/^[a-z*-]{10,20}$/i.test(SP.q) && /[a-z]/i.test(SP.q[0])) { const sidc = SP.q.toUpperCase().padEnd(15, "-"); out.push({ id: "ms-" + sidc, sidc, side: sidc[1], name: "NATO symbol " + sidc, set: "nato", raw: true, nato: true, svg: spMs(sidc) }); }
  out.push(...spItems("simple").filter(hit), ...spItems("places").filter(hit));
  if (!rest.length || rest.some(w => syn(w).some(v => "troops soldiers forces group".includes(v)))) out.push(...spForceTiles());
  Object.keys(SP_NATO).forEach(g => out.push(...spNatoTiles(g, side, size, hq).filter(hit)));
  ["lucide", "tabler", "mine"].forEach(k => out.push(...spItems(k).filter(hit)));
  return out;
}
const SP_HEAD = { simple: "Simple", places: "Places", forces: "Forces", nato: "NATO", lucide: "Lucide", tabler: "Tabler", mine: "My icons", recent: "Recent" };
function spTile(x) { const sel = SP.o && SP.o.selected === x.id;
  return `<button type="button" class="sptile" role="option" data-spid="${esc(x.id)}"${x.my ? ` data-spmy="${esc(x.my)}"` : ""} aria-selected="${sel}" title="${esc(x.name)}"><span class="spart">${x.svg || ""}</span><span class="spname">${esc(x.label || x.name)}</span></button>`; }
function spGroups(list, cap) {
  const by = {}; list.forEach(x => (by[x.set] = by[x.set] || []).push(x));
  return Object.entries(by).map(([k, xs]) => { const many = cap && xs.length > cap && !SP.more[k];
    return `<h4 class="sphd">${esc(SP_HEAD[k] || k)} <span class="muted">${xs.length}</span></h4>${(many ? xs.slice(0, cap) : xs).map(spTile).join("")}${many ? `<button type="button" class="spmore" data-spmore="${k}">All ${xs.length}</button>` : ""}`; }).join("");
}
function spDraw() {
  const d = spDlg(), F = (SP.o && SP.o.forces) || [];
  d.querySelector("#sptabs").innerHTML = SP_SETS.filter(([k]) => !SP.o.sets || SP.o.sets.includes(k)).map(([k, t]) => `<button type="button" role="tab" data-spset="${k}" aria-selected="${!SP.q && SP.set === k}">${t}</button>`).join("");
  const nb = d.querySelector("#spnato"), builder = !SP.q && (SP.set === "nato" || SP.set === "forces"), inks = !SP.q && ["all", "simple", "places", "lucide", "tabler", "mine"].includes(SP.set);
  // Whose: the forces on this work first, with their flags, then the four sides drawn as their NATO frames.
  const whose = `<div class="spchips spwho" role="group" aria-label="Whose">${F.map(f => `<button type="button" data-spwho="${esc(f.id)}" aria-pressed="${SP.whose === f.id}">${f.cc ? `<img src="/flags/${esc(f.cc)}.svg" alt="" class="spflag">` : ""}${esc(f.name)}</button>`).join("")}
    ${SP_SIDES.map(([k, n]) => `<button type="button" data-spside="${k}" aria-pressed="${!SP.whose && SP.side === k}" class="spside" style="--sc:${spSideCol(k)}">${SP.set === "nato" ? `<span class="spframe">${spMs(`S${k}GPU----------`, 14)}</span>` : `<i class="spdot"></i>`}${n}</button>`).join("")}</div>`;
  const sizes = SP.nato === "Land units" ? `<div class="spsizes" role="group" aria-label="Size">${SP_SIZES.map(([k, m, n]) => `<button type="button" data-spsize="${k}" aria-pressed="${SP.size === k}"><b>${m || "–"}</b><span>${n}</span></button>`).join("")}
    <button type="button" data-sphq aria-pressed="${SP.hq}"><b>HQ</b><span>Headquarters</span></button></div>` : "";
  nb.hidden = !builder && !inks;
  nb.innerHTML = builder ? `${whose}${SP.set === "nato" ? `<div class="spchips" role="group" aria-label="What">${Object.keys(SP_NATO).map(g => `<button type="button" data-spng="${g}" aria-pressed="${SP.nato === g}">${g}</button>`).join("")}</div>${sizes}` : ""}`
    : inks ? `<div class="spinks" role="group" aria-label="Colour">${SP_INKS.map(c => `<button type="button" data-spink="${c}" style="background:${c}" aria-label="Colour ${c}" aria-pressed="${SP.color.toLowerCase() === c.toLowerCase()}"></button>`).join("")}<input type="color" id="spinkc" value="${esc(SP.color)}" aria-label="Any colour"></div>` : "";
  let html;
  if (SP.q) { SP.last = spSearch().filter(x => !SP.o.sets || SP.o.sets.includes(x.set)); html = SP.last.length ? spGroups(SP.last, 48) : `<p class="small muted">Nothing by that name.</p>`; }
  else if (SP.set === "all") { const R = spRecent().map(r => ({ ...r, set: "recent", raw: !r.id.startsWith("sil-") }));
    SP.last = [...R, ...["simple", "places", "forces"].flatMap(spItems), ...Object.keys(SP_NATO).flatMap(g => spNatoTiles(g)), ...["lucide", "tabler", "mine"].flatMap(spItems)];
    html = spGroups(SP.last, 60); }
  else { SP.last = spItems(SP.set);
    const preview = SP.set === "nato" && SP.last.length ? `<div class="spread"><span>${spMs(SP.last[0].sidc, 30)}</span><b>${esc(spSideName(SP.side))}${SP.size !== "-" && SP.nato === "Land units" ? " · " + esc(SP_SIZES.find(x => x[0] === SP.size)[2]) : ""}${SP.hq && SP.nato === "Land units" ? " · HQ" : ""}</b></div>` : "";
    html = SP.set === "mine" ? `<div class="spdrop"><button type="button" data-spimport class="primary">Import icons…</button><span class="muted small">SVG, PNG, JPEG or WebP</span></div>${SP.last.map(spTile).join("")}`
      : preview + (SP.set === "simple" ? spGroupBy(SP.last) : SP.last.map(spTile).join("")) || loaderHtml(); }
  d.querySelector("#spgrid").innerHTML = html;
}
const spGroupBy = xs => { const by = {}; xs.forEach(x => (by[x.group] = by[x.group] || []).push(x)); return Object.entries(by).map(([g, L]) => `<h4 class="sphd">${esc(g)}</h4>${L.map(spTile).join("")}`).join(""); };

/* ----- My icons: import, delete ----- */
async function spImport(files) {
  for (const f of files.slice(0, 20)) {
    const name = f.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ").slice(0, 60);
    try {
      if (/svg/.test(f.type) || /\.svg$/i.test(f.name)) await post("/api/icons/add", { name, svg: await f.text() });
      else if (/^image\/(png|jpeg|webp)$/.test(f.type)) await post("/api/icons/add", { name, src: await spScale(f) });
      else { toast(`${f.name}: not an SVG, PNG, JPEG or WebP`); continue; }
    } catch (e) { toast(`${f.name}: ${e.message}`); }
  }
  SP.cat = null; await spCatalog(); SP.set = "mine"; spDraw();
}
// A picture icon scaled down to 256 px on its longer side, as a PNG.
function spScale(f) {
  return new Promise((ok, no) => { const img = new Image(), u = URL.createObjectURL(f);
    img.onload = () => { const k = Math.min(1, 256 / Math.max(img.width, img.height)), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k)); c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(u); ok(c.toDataURL("image/png")); };
    img.onerror = () => { URL.revokeObjectURL(u); no(new Error("That picture could not be read.")); }; img.src = u; });
}
async function spIconDel(i) {
  if (!confirm(`Delete ${i.name} from My icons?`)) return;
  try { SP.cat.icons = (await post("/api/icons/delete", { id: i.id })).icons; spDraw(); } catch (e) { toast(e.message); }
}
