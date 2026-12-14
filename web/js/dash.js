/* ----- Pages as dashboards (UI rework). A page is a grid of cards: 12 columns on a wide screen, 6 on a tablet,
   one on a phone. Every card has the same head: its title, how fresh it is, how many sources it draws on, then a row of
   plain buttons (no menu). Each card carries data-arr, so Arrange hides, sizes and orders it like any other block,
   and a hidden card leaves a "Hidden: X · Show" chip at the page's foot (controls.js arrApply). */
const DASH_STALE = 6 * 3600;
// "12 min ago", "3 h ago", "2 d ago" for a time in seconds; "" when there is none.
function dashAgo(ts) {
  if (!ts) return ""; const s = Math.max(0, Date.now() / 1000 - ts);
  return s < 90 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;
}
// The freshness mark in a card's head: when it was read, "stale" past `stale` seconds, or the error it gave.
function dashFresh(ts, { err = "", stale = DASH_STALE } = {}) {
  if (err) return `<span class="dfresh err" title="${esc(err)}">error</span>`;
  if (!ts) return "";
  const old = Date.now() / 1000 - ts > stale;
  return `<span class="dfresh${old ? " stale" : ""}" title="${esc(new Date(ts * 1000).toLocaleString())}">${old ? "stale · " : ""}${dashAgo(ts)}</span>`;
}
// One card. key names it for Arrange (kept with the page's layout), w is its width in the 12 columns (a phone stacks).
function dashCard({ key = "", title = "", ts = 0, err = "", stale, srcs = null, btns = "", body = "", w = 0, cls = "", attrs = "" } = {}) {
  const src = Number.isInteger(srcs) ? `<span class="dsrc">${srcs} source${srcs === 1 ? "" : "s"}</span>` : srcs ? `<span class="dsrc">${esc(srcs)}</span>` : "";
  return `<section class="dcard${cls ? " " + cls : ""}"${key ? ` data-arr="${esc(key)}"` : ""} data-arrl="${esc(title)}"${w ? ` style="--dw:${w}"` : ""}${attrs ? " " + attrs : ""}>
    <header class="dhead"><h3>${esc(title)}</h3>${dashFresh(ts, { err, stale })}${src}<span class="spacer"></span>${btns ? `<span class="dbtns">${btns}</span>` : ""}</header>
    <div class="dbody">${body}</div></section>`;
}
const dashGrid = (cards, cls = "") => `<div class="dashg${cls ? " " + cls : ""}">${Array.isArray(cards) ? cards.join("") : cards}</div>`;
/* ----- Chips for new code: a segmented row for a few choices, a search with its matches on show for a long list,
   a stepper for a number. Old pages' selects are turned into chips by chips.js; new code draws these directly. */
// opts: [[value, label], ...]; the chip carries data-<attr>="value".
const chipRow = (attr, opts, cur, label = "") => `<div class="chips dchips" role="group"${label ? ` aria-label="${esc(label)}"` : ""}>${opts.map(([v, t]) =>
  `<button type="button" data-${attr}="${esc(v)}" aria-pressed="${String(v) === String(cur)}" class="${String(v) === String(cur) ? "on" : ""}">${t}</button>`).join("")}</div>`;
const dashStepper = (attr, v, { min = 0, max = 999, step = 1, label = "" } = {}) => `<span class="dstep" role="group"${label ? ` aria-label="${esc(label)}"` : ""}><button type="button" data-${attr}-step="-${step}" aria-label="Less"${v <= min ? " disabled" : ""}>−</button><input type="number" data-${attr} value="${v}" min="${min}" max="${max}" step="${step}" inputmode="numeric"${label ? ` aria-label="${esc(label)}"` : ""}><button type="button" data-${attr}-step="${step}" aria-label="More"${v >= max ? " disabled" : ""}>+</button></span>`;
// A stepper's − and + change its box and fire change on it, so a page listens to the box only.
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest(".dstep > button"); if (!b) return;
  const inp = b.parentNode.querySelector("input"); if (!inp) return;
  const k = Object.keys(b.dataset).find(x => x.endsWith("Step")), d = +b.dataset[k] || 0, lo = +(inp.min || -Infinity), hi = +(inp.max || Infinity);
  inp.value = Math.min(hi, Math.max(lo, (+inp.value || 0) + d)); inp.dispatchEvent(new Event("change", { bubbles: true }));
  b.parentNode.querySelectorAll("button").forEach(x => { const s = +x.dataset[Object.keys(x.dataset).find(y => y.endsWith("Step"))]; x.disabled = s < 0 ? +inp.value <= lo : +inp.value >= hi; });
});
// An older page's sections, each made a card (B2-B6): the html is split at its h2 headings; each heading's words are
// the card's title and a muted note beside them stays in its head. What comes before the first heading stays above the
// grid. half names the titles that sit half width (side by side on a wide screen); key prefixes each card's Arrange key.
function dashSections(html, { key = "", half = [], pre = [], widths = {} } = {}) {
  const T = document.createElement("template"); T.innerHTML = html;
  const lead = document.createElement("div"), secs = []; let cur = null;
  [...T.content.childNodes].forEach(n => {
    if (n.nodeType === 1 && n.tagName === "H2") {
      const c = n.cloneNode(true), note = [...c.querySelectorAll(".muted")].map(x => { const t = x.textContent.trim(); x.remove(); return t; }).filter(Boolean).join(" · ");
      const btns = [...c.querySelectorAll("button, a")].map(x => { x.remove(); return x.outerHTML; }).join("");
      cur = { title: c.textContent.replace(/\s+/g, " ").trim(), note, btns, body: document.createElement("div") }; secs.push(cur); return;
    }
    (cur ? cur.body : lead).appendChild(n);
  });
  const slug = t => t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 30);
  const first = pre.filter(Boolean);
  return lead.innerHTML + (secs.length || first.length ? dashGrid([...first, ...secs.map(s => dashCard({ key: key + slug(s.title), title: s.title, srcs: s.note || null, btns: s.btns, w: widths[s.title] || (half.includes(s.title) ? 6 : 12), body: s.body.innerHTML }))]) : "");
}
// At a glance: tiles of a figure and what it counts ({ v, l, sub, cls, go }); a tile with go is a button that brings
// that card (its Arrange key) into view.
function dashGlance(tiles, { key = "glance", title = "At a glance", btns = "", w = 12, ts = 0 } = {}) {
  const t = tiles.filter(Boolean).map(x => { const inner = `<b>${x.v}</b><span>${esc(x.l)}</span>${x.sub ? `<small>${x.sub}</small>` : ""}`;
    return x.go ? `<button type="button" class="kpi${x.cls ? " " + x.cls : ""}" data-dgo="${esc(x.go)}">${inner}</button>` : `<div class="kpi${x.cls ? " " + x.cls : ""}">${inner}</div>`; }).join("");
  return dashCard({ key, title, btns, w, ts, body: `<div class="kpis dglance">${t}</div>` });
}
// Bars: rows of [label, count]; the biggest runs the full width.
function dashBars(rows, { max = 8 } = {}) {
  const r = rows.filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]).slice(0, max), top = Math.max(1, ...r.map(x => x[1]));
  return r.length ? `<div class="dbars">${r.map(([l, v]) => `<div><span title="${esc(l)}">${esc(l)}</span><i style="width:${Math.max(2, v / top * 100)}%"></i><span class="num">${n(v)}</span></div>`).join("")}</div>` : `<p class="small muted">None yet.</p>`;
}
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-dgo]"); if (!b) return;
  const v = b.closest(".view") || document, c = v.querySelector(`[data-arr="${CSS.escape(b.dataset.dgo)}"]`); if (!c) return;
  c.scrollIntoView({ behavior: "smooth", block: "start" }); c.classList.add("dflash"); setTimeout(() => c.classList.remove("dflash"), 1200);
});
// The pages that are dashboards: their head's buttons wear the dashboard look too. An editor opened on one is not.
const DASHV = ["dossiers", "pubs", "maps", "graphics", "library", "social", "shows", "radio", "wire", "sources"];
function dashMark(v) { $$("main .view").forEach(x => x.classList.toggle("dashv", x.classList.contains("cur") && (DASHV.includes(v) || v.startsWith("mod=")))); }
