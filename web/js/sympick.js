/* ================= The symbol picker: every symbol in one window =================
   Tabs along the top (Recent, Land, Air, Sea, Missiles and blasts, Places, NATO symbols, Pictograms), search, and
   small tiles: one tap picks. NATO symbols (MIL-STD-2525, drawn by milsymbol, which ships with Piquet) take a side and,
   for units, a size before they are placed. The pin keeps the picker open as a drawer beside the page, so several
   symbols go down one after another. Recent keeps the last 15 picked on this device.
   symPick({ selected, onPick }) resolves to { id, name, svg? } (svg: a NATO symbol's drawing), or null; with the pin
   on, each tap calls onPick and the picker stays open until closed. */
const SP = { o: null, tab: "Recent", q: "", side: "H", size: "-", nato: "Land units", pinned: false, res: null };
const SP_RECENT_KEY = "piquet.symRecent";
const SP_SIDES = [["F", "Friendly"], ["H", "Hostile"], ["N", "Neutral"], ["U", "Unknown"]];
const SP_SIZES = [["-", "None"], ["A", "Team"], ["B", "Squad"], ["C", "Section"], ["D", "Platoon"], ["E", "Company"], ["F", "Battalion"], ["G", "Regiment"], ["H", "Brigade"], ["I", "Division"], ["J", "Corps"], ["K", "Army"]];
// [dimension letter, function code, name], grouped; every code checked against milsymbol
const SP_NATO = {
  "Land units": [["G", "UCI", "infantry"], ["G", "UCIZ", "mechanised infantry"], ["G", "UCIM", "motorised infantry"], ["G", "UCIA", "airborne infantry"], ["G", "UCIL", "light infantry"],
    ["G", "UCA", "armour"], ["G", "UCAT", "tracked armour"], ["G", "UCAW", "wheeled armour"], ["G", "UCAA", "anti-armour"], ["G", "UCR", "reconnaissance"], ["G", "UCRVA", "armoured reconnaissance"],
    ["G", "UCF", "artillery"], ["G", "UCFHE", "self-propelled artillery"], ["G", "UCFM", "mortar"], ["G", "UCFR", "rocket artillery"], ["G", "UCFRM", "multiple rocket launcher"],
    ["G", "UCD", "air defence"], ["G", "UCDM", "missile air defence"], ["G", "UCDG", "gun air defence"], ["G", "UCE", "engineer"], ["G", "UCEC", "combat engineer"],
    ["G", "UCV", "aviation"], ["G", "UCVR", "rotary-wing aviation"], ["G", "UCS", "internal security"], ["G", "UCM", "missile"], ["G", "USM", "medical"], ["G", "USS", "supply"],
    ["G", "UUS", "signals"], ["G", "UUM", "military intelligence"], ["G", "UUA", "chemical, biological, radiological, nuclear"], ["G", "UH", "special operations"]],
  "Equipment": [["G", "EVAT", "tank"], ["G", "EVAA", "armoured personnel carrier"], ["G", "EVAI", "infantry fighting vehicle"], ["G", "EVAC", "armoured car"],
    ["G", "EWHH", "howitzer"], ["G", "EWHL", "light howitzer"], ["G", "EWR", "rocket launcher"], ["G", "EWRR", "multiple rocket launcher"], ["G", "EWM", "missile launcher"],
    ["G", "EWMA", "air defence missile launcher"], ["G", "EWMS", "surface-to-surface missile launcher"], ["G", "EWA", "air defence gun"], ["G", "EWD", "direct fire gun"],
    ["G", "EWT", "anti-tank weapon"], ["G", "EVU", "utility vehicle"], ["G", "EVUB", "bus"], ["G", "EVC", "engineer vehicle"], ["G", "ES", "sensor"], ["G", "ESR", "radar"], ["G", "EXM", "mine"]],
  "Air": [["A", "MF", "military aircraft"], ["A", "MFF", "fighter"], ["A", "MFB", "bomber"], ["A", "MFA", "attack aircraft"], ["A", "MFC", "cargo aircraft"], ["A", "MFK", "tanker"],
    ["A", "MFP", "patrol aircraft"], ["A", "MFR", "reconnaissance aircraft"], ["A", "MFRW", "early warning aircraft"], ["A", "MFJ", "electronic warfare aircraft"], ["A", "MFQ", "drone"],
    ["A", "MH", "military helicopter"], ["A", "MHA", "attack helicopter"], ["A", "MHU", "utility helicopter"], ["A", "MHC", "cargo helicopter"], ["A", "CF", "civil aircraft"],
    ["A", "CH", "civil helicopter"], ["A", "WM", "missile in flight"], ["A", "WMS", "surface-launched missile"], ["A", "WMA", "air-launched missile"], ["A", "WMCM", "cruise missile"]],
  "Sea": [["S", "CL", "warship"], ["S", "CLCV", "aircraft carrier"], ["S", "CLBB", "battleship"], ["S", "CLCC", "cruiser"], ["S", "CLDD", "destroyer"], ["S", "CLFF", "frigate"],
    ["S", "CLLL", "littoral combat ship"], ["S", "CA", "amphibious ship"], ["S", "CM", "mine warfare ship"], ["S", "CP", "patrol ship"], ["S", "G", "naval group"],
    ["S", "XM", "merchant ship"], ["S", "XMC", "cargo ship"], ["S", "XMO", "oiler"], ["S", "XF", "fishing vessel"], ["S", "XL", "law enforcement vessel"], ["S", "XH", "hovercraft"]],
  "Under the sea": [["U", "S", "submarine"], ["U", "SN", "nuclear submarine"], ["U", "SC", "conventional submarine"], ["U", "SB", "submarine (surfaced)"], ["U", "SU", "unmanned underwater vehicle"],
    ["U", "W", "underwater weapon"], ["U", "WT", "torpedo"], ["U", "WM", "sea mine"]],
  "Installations": [["G", "I", "installation"], ["G", "IBA", "airport"], ["G", "IBN", "seaport"], ["G", "IE", "equipment manufacture"], ["G", "IG", "government leadership"],
    ["G", "IMN", "nuclear plant"], ["G", "IP", "petroleum facility"], ["G", "IR", "raw materials"], ["G", "IT", "telecommunications"], ["G", "IU", "utilities"], ["G", "IX", "medical facility"]],
};
const SP_SILTABS = ["Land", "Air", "Sea", "Missiles and blasts", "Places"];
const SP_TABS = ["Recent", ...SP_SILTABS, "NATO symbols", "Pictograms"];

function spSidc(dim, fn, side, size) {
  const unit = /^U/.test(fn) && dim === "G";
  return `S${side}${dim}P${fn.padEnd(6, "-")}-${unit ? size : "-"}---`;
}
function spNatoName(fn, name, side, size, dim) {
  const s = SP_SIDES.find(x => x[0] === side)[1], z = /^U/.test(fn) && dim === "G" && size !== "-" ? " " + SP_SIZES.find(x => x[0] === size)[1].toLowerCase() : "";
  return `${s} ${name}${z}`;
}
function spMs(sidc, size = 26) { try { return window.ms && window.ms.Symbol ? new ms.Symbol(sidc, { size }).asSVG() : ""; } catch (_) { return ""; } }
function spRecent() { try { return JSON.parse(localStorage.getItem(SP_RECENT_KEY) || "[]").filter(x => x && x.id).slice(0, 15); } catch (_) { return []; } }
function spRemember(x) { try { localStorage.setItem(SP_RECENT_KEY, JSON.stringify([{ id: x.id, name: x.name }, ...spRecent().filter(r => r.id !== x.id)].slice(0, 15))); } catch (_) {} }

// Every symbol there is, as tiles: { id, name, group, svg, nato? }
function spAll() {
  const cat = (typeof PXS !== "undefined" && PXS.cat) || {};
  const out = (cat.silhouettes || []).map(s => ({ id: s.id, name: s.name, group: s.group, svg: s.svg }));
  (cat.symbols || []).forEach(s => out.push({ id: s.id, name: s.name, group: "Pictograms", svg: `<svg viewBox="0 0 24 24"><path d="${esc(s.d)}" fill="#16191D" fill-rule="evenodd"/></svg>` }));
  return out;
}
function spNatoTiles(group) {
  return (SP_NATO[group] || []).map(([dim, fn, name]) => { const sidc = spSidc(dim, fn, SP.side, SP.size);
    return { id: "ms-" + sidc, name: spNatoName(fn, name, SP.side, SP.size, dim), label: name[0].toUpperCase() + name.slice(1), group: "NATO symbols", nato: true, svg: spMs(sidc) }; });
}
function spById(id) {
  if (id.startsWith("ms-")) { const sidc = id.slice(3); return { id, name: "", group: "NATO symbols", nato: true, svg: spMs(sidc) }; }
  return spAll().find(x => x.id === id) || null;
}

function spDlg() {
  let d = document.getElementById("spdlg"); if (d) return d;
  d = document.createElement("dialog"); d.id = "spdlg"; d.className = "spdlg"; d.setAttribute("aria-labelledby", "sptitle");
  d.innerHTML = `<div class="spw">
    <header class="sphead"><b id="sptitle">Symbol</b><input type="search" id="spq" placeholder="Search: destroyer, brigade, Patriot, blast" aria-label="Search symbols" autocomplete="off">
      <button type="button" id="sppin" aria-pressed="false" title="Keep open beside the page">📌</button><button type="button" id="spclose">Cancel</button></header>
    <nav class="sptabs" id="sptabs" role="tablist" aria-label="Kinds of symbol"></nav>
    <div class="spnato" id="spnato" hidden></div>
    <div class="spgrid" id="spgrid" role="listbox" aria-label="Symbols"></div>
  </div>`;
  document.body.appendChild(d);
  d.querySelector("#spq").oninput = e => { SP.q = e.target.value.trim().toLowerCase(); spDraw(); };
  d.querySelector("#spclose").onclick = () => spEnd(null);
  d.querySelector("#sppin").onclick = () => { SP.pinned = !SP.pinned; spPinned(); };
  d.addEventListener("cancel", e => { e.preventDefault(); spEnd(null); });
  d.addEventListener("click", e => {
    const t = e.target.closest("[data-sptab]"); if (t) { SP.tab = t.dataset.sptab; spDraw(); return; }
    const g = e.target.closest("[data-spng]"); if (g) { SP.nato = g.dataset.spng; spDraw(); return; }
    const s = e.target.closest("[data-spside]"); if (s) { SP.side = s.dataset.spside; spDraw(); return; }
    const z = e.target.closest("[data-spsize]"); if (z) { SP.size = z.dataset.spsize; spDraw(); return; }
    const it = e.target.closest("[data-spid]"); if (it) spTake(it.dataset.spid, it.dataset.spname);
  });
  return d;
}
function spPinned() {
  const d = spDlg(), b = d.querySelector("#sppin");
  b.setAttribute("aria-pressed", String(SP.pinned)); d.classList.toggle("docked", SP.pinned);
  d.querySelector("#spclose").textContent = SP.pinned ? "Done" : "Cancel";
  if (d.open) { d.close(); SP.pinned ? d.show() : d.showModal(); }
}
async function symPick(o) {
  const d = spDlg();
  SP.o = Object.assign({ title: "Symbol" }, o || {}); SP.q = ""; d.querySelector("#spq").value = "";
  d.querySelector("#sptitle").textContent = SP.o.title;
  if (!spRecent().length && SP.tab === "Recent") SP.tab = "Land";
  try { if (typeof msLoad === "function") await msLoad(); } catch (_) {}
  spDraw(); spPinned();
  if (!d.open) SP.pinned ? d.show() : d.showModal();
  return new Promise(res => { SP.res = res; });
}
function spEnd(v) {
  const d = spDlg(); if (d.open) d.close();
  const r = SP.res; SP.res = null; if (r) r(v);
}
function spTake(id, name) {
  const x = spById(id); if (!x) return;
  if (name) x.name = name;
  if (!x.name && x.nato) x.name = "NATO symbol";
  spRemember(x);
  if (SP.pinned && SP.o.onPick) { SP.o.onPick(x); spDlg().querySelectorAll("[data-spid]").forEach(e => e.setAttribute("aria-selected", String(e.dataset.spid === id))); return; }
  spEnd(x);
}
function spDraw() {
  const d = spDlg();
  d.querySelector("#sptabs").innerHTML = SP_TABS.map(t => `<button type="button" role="tab" data-sptab="${t}" aria-selected="${!SP.q && SP.tab === t}">${t}</button>`).join("");
  const nb = d.querySelector("#spnato"), nato = !SP.q && SP.tab === "NATO symbols";
  nb.hidden = !nato;
  if (nato) nb.innerHTML = `<div class="spchips">${Object.keys(SP_NATO).map(g => `<button type="button" data-spng="${g}" aria-pressed="${SP.nato === g}">${g}</button>`).join("")}</div>
    <div class="spchips spside">${SP_SIDES.map(([k, n]) => `<button type="button" data-spside="${k}" aria-pressed="${SP.side === k}">${n}</button>`).join("")}</div>
    ${SP.nato === "Land units" ? `<div class="spchips">${SP_SIZES.map(([k, n]) => `<button type="button" data-spsize="${k}" aria-pressed="${SP.size === k}">${n}</button>`).join("")}</div>` : ""}`;
  let xs;
  if (SP.q) {
    const all = spAll().concat(...Object.keys(SP_NATO).map(spNatoTiles));
    xs = all.filter(x => (x.name + " " + x.group).toLowerCase().includes(SP.q)).slice(0, 120);
  } else if (SP.tab === "Recent") xs = spRecent().map(r => { const x = spById(r.id); return x && Object.assign(x, { name: r.name || x.name }); }).filter(Boolean);
  else if (SP.tab === "NATO symbols") xs = spNatoTiles(SP.nato);
  else xs = spAll().filter(x => x.group === SP.tab);
  const sel = SP.o && SP.o.selected;
  d.querySelector("#spgrid").innerHTML = xs.length ? xs.map(x => `<button type="button" class="sptile" role="option" data-spid="${esc(x.id)}" data-spname="${esc(x.name)}" aria-selected="${x.id === sel}" title="${esc(x.name)}">
      <span class="spart">${x.svg || ""}</span><span class="spname">${esc(!SP.q && x.label ? x.label : x.name)}</span></button>`).join("")
    : `<p class="small muted">${SP.tab === "Recent" && !SP.q ? "Symbols you pick show here." : "No symbol by that name."}</p>`;
}
