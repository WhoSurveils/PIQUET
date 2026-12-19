// Nothing makes a page scroll sideways. Every page and open popup is fitted after it draws and when the
// window changes size:
// - A row of tabs stays one line and scrolls sideways inside itself (wrapped rows filled a phone's
//   screen); the tab that is open is scrolled into view, a mouse wheel scrolls it, and a faded edge shows more.
// - A table too wide for the screen shows each row as a card, every value under its column's name. Tables
//   that fit stay tables.
const FIT = { raf: 0 }, FIT_PICK = false;
function fitTabs(strip) {
  if (strip.classList.contains("cards")) { const p = strip.previousElementSibling; if (p && p.classList.contains("tabpick")) p.hidden = true; strip.classList.remove("picked"); tabsOne(strip); cmApply(strip); return; }
  const btns = [...strip.querySelectorAll(":scope > button")];
  let pick = strip.previousElementSibling;
  if (!(pick && pick.classList.contains("tabpick"))) pick = null;
  strip.classList.remove("picked", "wrap"); tabsOne(strip);
  // No drop-downs: a row of tabs wraps onto as many lines as it needs; no picker.
  if (pick) pick.remove();
  if (!FIT_PICK) return;
  if (btns.length < 2 || !strip.offsetParent) return;
  const rows = new Set(btns.map(b => b.offsetTop)).size;
  if (rows <= 2) return;
  strip.classList.add("picked");
  const labels = btns.map(b => b.textContent.replace(/\s+/g, " ").trim()), cur = Math.max(0, btns.findIndex(b => b.classList.contains("cur") || b.getAttribute("aria-selected") === "true"));
  const sig = labels.join("\n") + "\n" + cur;
  if (!pick) {
    pick = document.createElement("select"); pick.className = "tabpick";
    pick.setAttribute("aria-label", strip.getAttribute("aria-label") || "Section");
    strip.before(pick);
  }
  pick.hidden = false;
  if (pick.dataset.sig !== sig) {
    pick.dataset.sig = sig;
    pick.innerHTML = labels.map((t, i) => `<option value="${i}"${i === cur ? " selected" : ""}>${esc(t)}</option>`).join("");
  }
  // A tab that opens something else (a trace's Cork board) leaves the picker on the tab still showing.
  pick.onchange = () => { const b = strip.querySelectorAll(":scope > button")[+pick.value]; if (b) b.click();
    requestAnimationFrame(() => { if (!pick.isConnected) return; const i = [...strip.querySelectorAll(":scope > button")].findIndex(x => x.classList.contains("cur") || x.classList.contains("on") || x.getAttribute("aria-selected") === "true"); if (i >= 0) pick.value = String(i); }); };
}
// Tabs wrap onto more lines (never sideways); the edge fades only matter if a strip still overflows somewhere.
function tabsOne(strip) {
  strip.classList.add("one");
  const edge = () => { const l = strip.scrollLeft > 2, r = strip.scrollLeft + strip.clientWidth < strip.scrollWidth - 2; strip.classList.toggle("fl", l); strip.classList.toggle("fr", r); };
  if (!strip.dataset.one) {
    strip.dataset.one = "1";
    strip.addEventListener("scroll", edge, { passive: true });
    // A mouse wheel turned up or down moves the row sideways while it has more to show.
    strip.addEventListener("wheel", e => { if (strip.scrollWidth <= strip.clientWidth + 2 || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
      e.preventDefault(); strip.scrollLeft += e.deltaY; }, { passive: false });
  }
  const cur = strip.querySelector(":scope > button.cur, :scope > button[aria-selected=\"true\"]");
  const key = cur ? cur.textContent : "";
  if (cur && strip.dataset.oncur !== key && strip.clientWidth) {
    strip.dataset.oncur = key;
    const l = cur.offsetLeft - strip.offsetLeft, r = l + cur.offsetWidth;
    if (l < strip.scrollLeft || r > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = Math.max(0, l - 24);
  }
  edge();
}
// Every table on a page is fitted, not only those drawn in a .tbl or .tablewrap box: one drawn bare (the War
// Room's running totals, a theater's forces table from the server) gets a box of its own first, so it is never
// clipped by the app's frame.
function fitTable(t) {
  // The troop grid scrolls in its own box with its first column and head pinned, so it stays a grid.
  if (t.classList.contains("pulltable") || t.classList.contains("dgrid") || t.closest(".pulltable, svg, .edfr, .cal")) return;
  let box = t.parentElement;
  if (!box) return;
  if (!box.classList.contains("tbl") && !box.classList.contains("tablewrap")) {
    const w = document.createElement("div"); w.className = "tablewrap"; t.before(w); w.appendChild(t); box = w;
  }
  // Each cell keeps its column's name, for the card it becomes on a narrow screen. The names come from the
  // table's head, or from a first row of headings when it has no head.
  let hr = t.tHead ? t.tHead.rows[0] : null;
  if (!hr && t.rows[0] && t.rows[0].cells.length > 1 && [...t.rows[0].cells].every(c => c.tagName === "TH")) { hr = t.rows[0]; hr.classList.add("fithead"); }
  const head = hr ? [...hr.cells] : [];
  if (head.length && t.dataset.lab !== String(t.rows.length)) {
    t.dataset.lab = String(t.rows.length);
    const names = []; head.forEach(h => { for (let k = 0; k < (h.colSpan || 1); k++) names.push(h.textContent.replace(/\s+/g, " ").trim()); });
    for (const r of t.rows) { if (r === hr || r.parentElement === t.tHead) continue; let i = 0; for (const c of r.cells) { if (names[i] && !c.hasAttribute("data-l")) c.setAttribute("data-l", names[i]); i += c.colSpan || 1; } }
  }
  box.classList.remove("cards");
  if (t.scrollWidth > box.clientWidth + 4 && box.clientWidth > 0) box.classList.add("cards");
}
function fitAll() {
  FIT.raf = 0;
  // Pop-outs and Compare sit outside the page, over it, so they are fitted too.
  const roots = [...document.querySelectorAll("main .view.cur, dialog[open], #drawer.on, #pops, #popcmp:not([hidden])")];
  for (const r of roots) {
    r.querySelectorAll(".vhead").forEach(vheadTidy);
    r.querySelectorAll(".tabstrip").forEach(s => { fitTabs(s); fitWatch(s.parentElement); });
    r.querySelectorAll("table").forEach(fitTable);
  }
}
// A box that changes size by itself (a pop-out dragged by its corner, a window narrowed) fits its tabs again;
// the window's own resize never fires for those.
const fitRO = window.ResizeObserver ? new ResizeObserver(() => fitSoon()) : null, fitSeen = new WeakSet();
function fitWatch(el) { if (fitRO && el && !fitSeen.has(el)) { fitSeen.add(el); fitRO.observe(el); } }
// A card menu: a row of three or more section cards opens first as a grid, each card its name and what it holds,
// with what sits under the row put away. A card picked opens its section, the row back to one line with
// ← Sections to return to the grid. The pick is kept per page address while the app is open.
const CMPICK = new Set();
function cmKey(s) {
  const b = s.querySelector(":scope > button:not(.cmback)"), a = b ? [...b.attributes].map(x => x.name).find(x => x.startsWith("data-") && x !== "data-cmh") : "";
  return location.hash.split("/")[0] + "|" + (s.id || a || "");
}
function cmApply(s) {
  if (s.classList.contains("nocm") || s.querySelectorAll(":scope > button:not(.cmback)").length < 3) return;
  if (!s.dataset.cm) {
    s.dataset.cm = "1";
    s.addEventListener("click", e => { const b = e.target.closest("button"); if (!b || b.parentElement !== s || b.classList.contains("cmback")) return; CMPICK.add(cmKey(s)); cmApply(s); }, true);
    const back = document.createElement("button"); back.type = "button"; back.className = "cmback"; back.textContent = "← Sections";
    back.onclick = e => { e.stopPropagation(); CMPICK.delete(cmKey(s)); cmApply(s); const sc = s.closest(".wpbody, .fwscroll"); if (sc) sc.scrollTop = 0; };
    s.prepend(back);
  }
  s.querySelectorAll(":scope > button[data-cmh]").forEach(b => { if (!b.querySelector(":scope > .cmh") && b.dataset.cmh) { const h = document.createElement("span"); h.className = "cmh"; h.textContent = b.dataset.cmh; b.appendChild(h); } });
  const land = !CMPICK.has(cmKey(s));
  s.classList.toggle("cmland", land);
  s.setAttribute("aria-label", s.getAttribute("aria-label") || "Sections");
  for (let x = s.nextElementSibling; x; x = x.nextElementSibling) x.classList.toggle("cmhide", land);
}
function fitSoon() { if (!FIT.raf) FIT.raf = requestAnimationFrame(fitAll); }
new MutationObserver(muts => { if (muts.some(m => !(m.target.classList && m.target.classList.contains("tabpick")))) fitSoon(); })
  .observe(document.body, { childList: true, subtree: true });
addEventListener("resize", fitSoon);

/* The page's head folds away while the page is scrolled down and comes back on the way up: its name,
   tabs and buttons give their room to the window. A popup's card menu folds the same way. Back at the top, or on
   another page, everything shows again. */
// At the bottom nothing changes: a phone's bounce past the end springs back up, which read as scrolling up, unfolded
// the head, pushed the page down and folded it again, over and over. After a fold the page is left to
// settle before the next scroll counts.
const HDF = { last: new WeakMap(), on: false, calm: 0 };
const HDF_SETTLE = 450, HDF_FOOT = 48;
function hdFold(on) { if (HDF.on === on) return; HDF.on = on; HDF.calm = performance.now() + HDF_SETTLE; document.body.classList.toggle("hdfold", on); if (typeof fitSoon === "function") fitSoon(); }
document.addEventListener("scroll", e => {
  const t = e.target === document ? document.scrollingElement : e.target;
  if (!t || !t.closest || (t !== document.scrollingElement && !t.closest("main .view.cur")) || t.closest(".tabstrip, .tmsvg, .depwrap, .tbl, .tablewrap, .pulltable, .edfr")) return;
  // A phone keeps its head: folding it moved the page under the finger by the head's height, so each
  // swipe jumped much further than it was dragged.
  if (document.documentElement.classList.contains("phone")) return hdFold(false);
  const y = t.scrollTop, prev = HDF.last.has(t) ? HDF.last.get(t) : y; HDF.last.set(t, y);
  if (y < 24) return hdFold(false);
  if (performance.now() < HDF.calm || y > t.scrollHeight - t.clientHeight - HDF_FOOT) return;
  // A box too short to scroll once the head is gone would fold and unfold for ever: it never folds.
  if (!HDF.on && t.scrollHeight - t.clientHeight < 160) return;
  if (y - prev > 6) hdFold(true); else if (prev - y > 10) hdFold(false);
}, { capture: true, passive: true });
addEventListener("hashchange", () => hdFold(false));

/* A page head keeps its name, its tabs and its main buttons on show; the rest waits behind ⋯: How this
   was made, Show on a screen and the page's Settings always, and on a phone every button that is not the main one.
   The buttons are moved, not copied, so they work as before; a tap on one closes the menu. */
const VMORE_ALL = ".codebtn, .scrbtn, .consgear, .foldall, [data-vmore]";
function vheadTidy(h) {
  if (h.closest(".wpop, dialog, .drawer")) return;
  // A phone: no ⋯; every button of the head in one row under its name and tabs.
  if (document.documentElement.classList.contains("phone")) {
    const pick = [...h.querySelectorAll(`:scope > :is(button, .btn, a.button, ${VMORE_ALL}), :scope > .vmorew .vmore > *`)];
    const mw = h.querySelector(":scope > .vmorew");
    let row = h.querySelector(":scope > .vbtns");
    if (!pick.length) { if (mw) mw.remove(); return; }
    if (!row) { row = document.createElement("div"); row.className = "vbtns"; row.setAttribute("role", "toolbar"); row.setAttribute("aria-label", "This page"); }
    pick.forEach(x => row.appendChild(x));
    if (mw) mw.remove();
    if (row.parentElement !== h || row.nextSibling) h.appendChild(row);
    return;
  }
  const phone = innerWidth < 700;
  const pick = [...h.querySelectorAll(`:scope > :is(${VMORE_ALL})`)].concat(phone ? [...h.querySelectorAll(":scope > button:not(.primary):not(.vmorebtn), :scope > .btn:not(.primary), :scope > a.button")] : []);
  let wrap = h.querySelector(":scope > .vmorew");
  if (!pick.length) return;
  if (!wrap) {
    wrap = document.createElement("span"); wrap.className = "vmorew";
    wrap.innerHTML = `<button type="button" class="ghost vmorebtn" aria-haspopup="true" aria-expanded="false" aria-label="More for this page" title="More">⋯</button><div class="vmore" role="menu" hidden></div>`;
    h.appendChild(wrap);
    const b = wrap.firstChild, m = wrap.lastChild;
    b.onclick = e => { e.stopPropagation(); const open = m.hidden; document.querySelectorAll(".vmore").forEach(x => { x.hidden = true; }); m.hidden = !open; b.setAttribute("aria-expanded", String(open)); };
    m.addEventListener("click", e => { if (e.target.closest("button, a")) { m.hidden = true; b.setAttribute("aria-expanded", "false"); } });
  }
  const m = wrap.querySelector(".vmore");
  pick.forEach(x => m.appendChild(x));
  // The menu always comes last in the head.
  if (wrap.nextSibling) h.appendChild(wrap);
}
document.addEventListener("click", e => { if (!e.target.closest || e.target.closest(".vmorew")) return;
  document.querySelectorAll(".vmore:not([hidden])").forEach(m => { m.hidden = true; const b = m.previousElementSibling; if (b) b.setAttribute("aria-expanded", "false"); }); });
document.addEventListener("keydown", e => { if (e.key === "Escape") document.querySelectorAll(".vmore:not([hidden])").forEach(m => { m.hidden = true; }); });

/* Every popup, menu, map card and window fits what the screen shows (the top menu's page list and the IP
   reputation popup ran off the top and bottom on every device). Each open one is measured against the visible part of
   the window (visualViewport: a phone's bars, a pinch zoom, the keyboard), less the phone's foot bar, and for a box
   inside a map or window, against the part of that box on screen. One that does not fit is moved down to the visible
   top and shortened to what is left, scrolling inside; one that fits is left as its own CSS draws it. The page windows
   (dashboards, the War Room, maps' pages) and the event drawer end at the visible bottom the same way. */
const FLOAT_SEL = "dialog[open], #side.on, [role=menu]:not([hidden]), [role=listbox]:not([hidden]), "
  + "[class*=menu]:not([hidden]):not(button):not(.menulbl), [class*=pop]:not([hidden]):not(button):not(.wpop):not(#pops):not(.popdock), "
  + ".mzcard, .mscard, .laycard, .tmpanel, .gxpanel, .bwpanel, .pxpanel, #arrpanel, .sbar, .tmap.full";
const WIN_SEL = "body.fixwin main .view.cur.fwv, body.fixwin #v-traces.cur, #drawer.on";
const FF = { raf: 0 }, ffRO = window.ResizeObserver ? new ResizeObserver(() => floatSoon()) : null, ffSeen = new WeakSet();
// What it set is put back before each measure, unless something else (a drag) has set that value since.
function ffSet(el, prop, val) { el._ff ??= {}; if (!(prop in el._ff)) el._ff[prop] = [el.style[prop], ""]; el.style[prop] = val; el._ff[prop][1] = el.style[prop]; }
function ffReset(el) { if (!el._ff) return; for (const [p, [was, set]] of Object.entries(el._ff)) if (el.style[p] === set) el.style[p] = was; el._ff = null; }
function ffArea(el, modal, pos) {
  const vv = window.visualViewport; let top = vv ? vv.offsetTop : 0, bot = top + (vv ? vv.height : innerHeight);
  if (!modal) { const pb = document.querySelector("html.phone .phbar"); if (pb && pb.offsetHeight && !pb.contains(el)) bot = Math.min(bot, pb.getBoundingClientRect().top); }
  if (pos === "absolute") for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) {
    const c = getComputedStyle(e); if (c.overflowY === "visible" && c.overflowX === "visible") continue;
    const q = e.getBoundingClientRect(); top = Math.max(top, q.top); bot = Math.min(bot, q.bottom); break; }
  return [top, bot];
}
// The phone's notch and status bar above, its home bar below (an app on the home screen draws under both): the
// part of the window a popup can use. A full-window one clears them with its own top bar.
const FF_SAFE = (() => { const p = document.createElement("div"); p.setAttribute("aria-hidden", "true");
  p.style.cssText = "position:fixed;top:0;left:0;width:0;height:0;visibility:hidden;pointer-events:none;padding-top:env(safe-area-inset-top);padding-bottom:env(safe-area-inset-bottom)";
  document.body.appendChild(p); return p; })();
function ffSafe() { const c = getComputedStyle(FF_SAFE); return [parseFloat(c.paddingTop) || 0, parseFloat(c.paddingBottom) || 0]; }
function fitFloat(el) {
  const modal = el.tagName === "DIALOG", pos = getComputedStyle(el).position;
  if (!modal && pos !== "fixed" && pos !== "absolute") return;
  ffReset(el);
  const r = el.getBoundingClientRect(); if (!r.height) return;
  const fullH = r.height >= innerHeight - 1;  // a full-window one (Timeline, editorial mode, a full map) takes the visible height
  let [top0, bot] = ffArea(el, modal, pos);
  if (!fullH) { const [st, sb] = ffSafe(); top0 = Math.max(top0, st); bot = Math.min(bot, innerHeight - sb); }
  const vh = bot - top0, gap = modal ? 8 : 4;
  if (vh < 60 || (r.top >= top0 - 0.5 && r.bottom <= bot + 0.5)) return;
  if (fullH) { ffSet(el, "height", vh + "px"); ffSet(el, "maxHeight", vh + "px"); }
  else ffSet(el, "maxHeight", Math.max(100, vh - 2 * gap - (modal ? 0 : Math.max(0, r.top - top0 - gap))) + "px");
  if (getComputedStyle(el).overflowY === "visible") ffSet(el, "overflowY", "auto");
  const r2 = el.getBoundingClientRect();
  if (r2.top >= top0 - 0.5 && r2.bottom <= bot + 0.5) return;
  // Still out: a popup goes to the visible top; a menu, card or panel starts there.
  if (modal) { ffSet(el, "marginTop", (fullH ? top0 : top0 + gap) + "px"); ffSet(el, "marginBottom", "auto"); return; }
  const shift = (fullH ? top0 : top0 + gap) - r2.top;
  if (shift > 0) { ffSet(el, "top", (parseFloat(getComputedStyle(el).top) || 0) + shift + "px"); ffSet(el, "bottom", "auto"); }
  if (!fullH) ffSet(el, "maxHeight", Math.max(100, bot - gap - Math.max(r2.top + Math.max(0, shift), top0 + gap)) + "px");
}
function fitWin(el) {
  ffReset(el);
  const r = el.getBoundingClientRect(); if (!r.height) return;
  const [, bot] = ffArea(el, false, "fixed");
  if (r.bottom > bot + 0.5 && bot - r.top > 120) { ffSet(el, "height", Math.floor(bot - r.top - 6) + "px"); if (el.id === "drawer") ffSet(el, "bottom", "auto"); }
}
function fitFloats() { FF.raf = 0;
  const watch = el => { if (ffRO && !ffSeen.has(el)) { ffSeen.add(el); ffRO.observe(el); } };
  document.querySelectorAll(WIN_SEL).forEach(el => { fitWin(el); watch(el); });
  document.querySelectorAll(FLOAT_SEL).forEach(el => { if (el.matches(WIN_SEL)) return; fitFloat(el); watch(el); }); }
function floatSoon() { if (!FF.raf) FF.raf = requestAnimationFrame(fitFloats); }
const FF_WAKE = FLOAT_SEL + ", " + WIN_SEL + ", dialog, #side, #drawer, body";
new MutationObserver(muts => { if (muts.some(m => m.target.matches && m.target.matches(FF_WAKE))) floatSoon(); })
  .observe(document.body, { attributes: true, attributeFilter: ["open", "hidden", "class"], subtree: true });
new MutationObserver(floatSoon).observe(document.body, { childList: true });
addEventListener("resize", floatSoon); addEventListener("hashchange", floatSoon);
if (window.visualViewport) { visualViewport.addEventListener("resize", floatSoon); visualViewport.addEventListener("scroll", floatSoon); }
