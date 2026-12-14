/* ----- Tabs as dashboards. Every tab opens on At a glance, then its sections as cards (controls.js foldView
   makes the cards). The Tab map (Tests page) keeps, on this device, every tab that was open: its cards, how many
   items and links each shows, and which cards on other tabs show the same links, so redundant tabs can be found and
   merged without losing any of what they show. */

// At a glance at the top of a tab's pane: tiles as dashGlance takes them. Drawn again over the old one.
function tabGlance(pane, tiles, opts = {}) {
  if (!pane) return;
  let box = pane.querySelector(":scope > .tglance");
  if (!box) { box = document.createElement("div"); box.className = "tglance"; pane.prepend(box); }
  box.innerHTML = dashGlance(tiles, { key: "glance:" + (opts.key || ""), ...opts });
}

// The map: { view: { "tab › subtab": { at, cards: [{ t, i, l: [link hashes], ds }] } } }.
const TABMAP = (() => { try { return JSON.parse(localStorage.getItem("piquet.tabmap") || "{}"); } catch (_) { return {}; } })();
const TABMAP_LINKS = 400;            // links kept per card
const tmHash = s => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return (h >>> 0).toString(36); };
const tmShown = el => !!(el && el.offsetParent);
const tmLabel = el => { const c = el.cloneNode(true); c.querySelectorAll(".count, .badge, .muted").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim(); };
// The tab path on show in a page: each visible tab row's current tab, outermost first.
function tmPath(v) {
  return [...v.querySelectorAll(".tabstrip, [role=tablist]")].filter(tmShown)
    .map(s => s.querySelector(":scope > button.cur, :scope > [aria-selected=true], :scope > button.on, :scope > [aria-pressed=true]"))
    .filter(Boolean).map(tmLabel).filter((x, i, a) => x && a.indexOf(x) === i).join(" › ") || "Page";
}
function tmNote() {
  const v = $("main .view.cur"); if (!v || v.id === "v-tests") return;
  const cards = [...v.querySelectorAll(".dcard")].filter(c => tmShown(c) && !c.parentElement.closest(".dcard"));
  if (!cards.length) return;
  const page = v.id.replace(/^v-/, ""), path = tmPath(v);
  (TABMAP[page] = TABMAP[page] || {})[path] = { at: Math.round(Date.now() / 1000), cards: cards.map(c => {
    const h = c.querySelector(".dhead h3, .dhead h2");
    const links = [...new Set([...c.querySelectorAll("a[href^='http']")].map(a => a.href.split("#")[0]))];
    return { t: c.dataset.arrl || (h ? tmLabel(h) : "Card"), i: c.querySelectorAll(".li, tbody tr, .tile, .kpi").length,
             l: links.slice(0, TABMAP_LINKS).map(tmHash), ds: c.dataset.ds || "" };
  }) };
  try { localStorage.setItem("piquet.tabmap", JSON.stringify(TABMAP)); } catch (_) {}
}
let tmT = 0;
new MutationObserver(() => { if (!tmT) tmT = setTimeout(() => { tmT = 0; tmNote(); }, 1500); }).observe(document.querySelector("main") || document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "class"] });

// Pairs of cards on different tabs that show the same links (at least half of the smaller card's) or say they show
// the same data: the candidates to merge.
function tmOverlaps() {
  const all = [];
  Object.entries(TABMAP).forEach(([p, tabs]) => Object.entries(tabs).forEach(([t, x]) => x.cards.forEach(c => all.push({ p, t, c }))));
  const out = [];
  for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
    const a = all[i], b = all[j]; if (a.p === b.p && a.t === b.t) continue;
    const A = new Set(a.c.l), shared = b.c.l.filter(h => A.has(h)).length, small = Math.min(a.c.l.length, b.c.l.length);
    const ds = a.c.ds && b.c.ds ? a.c.ds.split(" ").filter(x => b.c.ds.split(" ").includes(x)) : [];
    if ((small >= 3 && shared / small >= 0.5) || ds.length) out.push({ a, b, shared, small, ds });
  }
  return out.sort((x, y) => y.shared - x.shared);
}
function tmDraw() {
  const box = $("#tabmap"); if (!box) return;
  const pages = Object.entries(TABMAP).sort((a, b) => a[0].localeCompare(b[0]));
  const tabs = pages.reduce((s, [, t]) => s + Object.keys(t).length, 0), ov = tmOverlaps();
  const where = x => `${esc(x.p)} › ${esc(x.t)} › <b>${esc(x.c.t)}</b>`;
  box.innerHTML = dashGrid([
    dashGlance([{ v: n(pages.length), l: "pages seen" }, { v: n(tabs), l: "tabs seen" }, { v: n(ov.length), l: "cards showing the same", cls: ov.length ? "bad" : "good" }],
      { key: "tmglance", btns: `<button type="button" class="small ghost" id="tmclear">Clear</button>` }),
    dashCard({ key: "tmover", title: "Showing the same", w: 12, body: ov.length ? `<div class="tbl"><table><thead><tr><th>Card</th><th>Also on</th><th class="num">Same links</th><th>Same data</th></tr></thead><tbody>${ov.map(o =>
      `<tr><td>${where(o.a)}</td><td>${where(o.b)}</td><td class="num">${n(o.shared)} of ${n(o.small)}</td><td>${esc(o.ds.join(", "))}</td></tr>`).join("")}</tbody></table></div>` : `<p class="small muted">None found yet.</p>` }),
    dashCard({ key: "tmtabs", title: "Every tab seen", w: 12, body: pages.length ? `<div class="tbl"><table><thead><tr><th>Page</th><th>Tab</th><th>Cards</th><th class="num">Items</th><th class="num">Links</th><th>Seen</th></tr></thead><tbody>${pages.map(([p, t]) =>
      Object.entries(t).sort((a, b) => a[0].localeCompare(b[0])).map(([k, x]) => `<tr><td>${esc(p)}</td><td>${esc(k)}</td><td class="small">${x.cards.map(c => esc(c.t)).join(" · ")}</td><td class="num">${n(x.cards.reduce((s, c) => s + c.i, 0))}</td><td class="num">${n(x.cards.reduce((s, c) => s + c.l.length, 0))}</td><td class="small">${dashAgo(x.at)}</td></tr>`).join("")).join("")}</tbody></table></div>` : `<p class="small muted">None seen yet.</p>` })]);
  const c = $("#tmclear"); if (c) c.onclick = () => { Object.keys(TABMAP).forEach(k => delete TABMAP[k]); try { localStorage.removeItem("piquet.tabmap"); } catch (_) {} tmDraw(); };
}
// A slim At a glance for a tab whose view fills the window (a chart, a graph, a map): the figures in one short row.
const tabSlim = tiles => `<div class="kpis tslim">${tiles.filter(Boolean).map(x => `<div class="kpi${x.cls ? " " + x.cls : ""}"><b>${x.v}</b><span>${esc(x.l)}</span></div>`).join("")}</div>`;
