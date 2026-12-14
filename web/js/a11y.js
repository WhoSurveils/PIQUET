/* Shared accessibility and page-state pieces, used by every page instead of each page doing its own:
   - announce(): one polite live region and one alert region for screen readers.
   - Drawers and the phone menu act as modal: focus goes in, the page behind is inert, Escape closes, focus comes back.
   - Tabs, segmented buttons and the menu expose their state (role, aria-selected, aria-pressed, aria-current),
     with arrow keys, Home and End in every tab strip.
   - Route focus: opening a page moves focus to its heading; background refreshes never move it.
   - Page states: a page that fails to load keeps what it showed, says it is stale and since when, and offers Retry;
     a slow page says so with the time it has taken; an empty page says it is empty; losing the server shows a bar. */

/* ----- live regions ----- */
function announce(msg, urgent = false) {
  const el = document.getElementById(urgent ? "a11yalert" : "a11ylive"); if (!el || !msg) return;
  // Cleared first, so the same words said twice are read twice.
  el.textContent = ""; setTimeout(() => { el.textContent = msg; }, 40);
}

/* ----- modal drawers and the phone menu ----- */
const A11Y = { open: [], routeFocus: false };
// What is behind a modal surface: made inert while it is open, so Tab and a screen reader stay inside it.
const a11yBehind = el => el.id === "side" ? [document.querySelector(".maincol")] : [document.querySelector(".app"), ...["drawer", "actdrawer"].map(i => document.getElementById(i)).filter(d => d && d !== el)];
function a11yModal(el, on) {
  const at = A11Y.open.findIndex(x => x.el === el);
  if (on && at < 0) {
    const opener = document.activeElement && document.activeElement !== document.body ? document.activeElement : null;
    const behind = a11yBehind(el).filter(b => b && !b.inert);
    behind.forEach(b => { b.inert = true; });
    A11Y.open.push({ el, opener, behind });
    el.setAttribute("aria-modal", "true");
    if (!el.contains(document.activeElement)) setTimeout(() => {
      const f = el.querySelector("[autofocus], button:not([disabled]), a[href], input:not([type=hidden]), select, textarea, [tabindex]:not([tabindex='-1'])");
      if (f && !el.contains(document.activeElement)) f.focus({ preventScroll: true });
    }, 30);
  } else if (!on && at >= 0) {
    const { opener, behind } = A11Y.open.splice(at, 1)[0];
    behind.forEach(b => { if (!A11Y.open.some(x => x.behind.includes(b))) b.inert = false; });
    el.removeAttribute("aria-modal");
    // Focus comes back to what opened it, if focus was left inside (or nowhere).
    const a = document.activeElement;
    if (opener && opener.isConnected && (!a || a === document.body || el.contains(a))) opener.focus({ preventScroll: true });
  }
}
// The phone menu is a modal drawer only when it slides over the page (a phone); the side or top menu on a wide screen is not.
const a11ySideModal = () => innerWidth <= 860;
function a11yWatchModals() {
  const watch = (el, isOn) => { if (!el) return; new MutationObserver(() => a11yModal(el, isOn())).observe(el, { attributes: true, attributeFilter: ["class"] }); };
  ["drawer", "actdrawer"].forEach(id => { const d = document.getElementById(id); watch(d, () => d.classList.contains("on")); });
  const side = document.getElementById("side"), mb = document.getElementById("menubtn");
  if (side) {
    side.setAttribute("aria-label", "Navigation");
    if (mb) { mb.setAttribute("aria-controls", "side"); mb.setAttribute("aria-expanded", "false"); }
    watch(side, () => { const on = side.classList.contains("on"); if (mb) mb.setAttribute("aria-expanded", on ? "true" : "false"); return on && a11ySideModal(); });
  }
}

/* ----- tabs, segmented buttons, the current page, close buttons and dialog names ----- */
const A11Y_SEL = /\b(on|cur|sel|active)\b/;
function a11yTabs(list) {
  if (!list.getAttribute("role")) list.setAttribute("role", "tablist");
  const tabs = [...list.querySelectorAll(":scope > button, :scope > a, :scope > [data-tab]")].filter(t => !t.hidden);
  if (!tabs.length) return;
  tabs.forEach(t => {
    if (t.getAttribute("role") !== "tab") t.setAttribute("role", "tab");
    const on = A11Y_SEL.test(t.className);
    t.setAttribute("aria-selected", on ? "true" : "false");
    // Roving focus: only the open tab is in the Tab order, unless focus is already moving along the strip.
    if (!list.contains(document.activeElement)) t.tabIndex = on ? 0 : -1;
  });
  if (!tabs.some(t => t.tabIndex === 0)) tabs[0].tabIndex = 0;
  if (!list.dataset.a11ykeys) {
    list.dataset.a11ykeys = "1";
    // Arrows, Home and End move along the strip; Enter or Space opens the tab (opening one can load a page, so
    // moving along never does by itself).
    list.addEventListener("keydown", e => {
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(e.key)) return;
      const ts = [...list.querySelectorAll(":scope > [role=tab]")].filter(t => !t.hidden && !t.disabled);
      const i = ts.indexOf(document.activeElement); if (i < 0) return;
      e.preventDefault();
      const j = e.key === "Home" ? 0 : e.key === "End" ? ts.length - 1 : (i + (/Right|Down/.test(e.key) ? 1 : -1) + ts.length) % ts.length;
      ts.forEach(t => { t.tabIndex = -1; }); ts[j].tabIndex = 0; ts[j].focus();
    });
  }
}
function a11ySeg(g) {
  if (g.closest("[role=tablist]")) return;
  if (!g.getAttribute("role")) g.setAttribute("role", "group");
  g.querySelectorAll(":scope > button").forEach(b => b.setAttribute("aria-pressed", A11Y_SEL.test(b.className) ? "true" : "false"));
}
function a11ySweep() {
  A11Y.t = 0;
  document.querySelectorAll('[role=tablist], .tabstrip, .tabs').forEach(a11yTabs);
  document.querySelectorAll(".seg").forEach(a11ySeg);
  document.querySelectorAll("nav a[data-v]").forEach(a => { if (a.classList.contains("cur")) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  // A button that only shows ✕ or × is a Close button to a screen reader too.
  document.querySelectorAll("button:not([aria-label])").forEach(b => { const t = b.textContent.trim(); if (t === "✕" || t === "×") b.setAttribute("aria-label", "Close"); });
  // a sortable column head is a real button, so a keyboard reaches it and a screen reader hears "sort".
  document.querySelectorAll("th[data-k]").forEach(th => { if (th.querySelector(".thsort")) return;
    const b = document.createElement("button"); b.type = "button"; b.className = "thsort"; b.append(...th.childNodes); th.append(b);
    if (!th.hasAttribute("aria-sort")) th.setAttribute("aria-sort", "none"); });
  // a record table (class "rec") turns into one card per row on a phone; each cell carries its column's name.
  document.querySelectorAll("table.rec").forEach(t => {
    const heads = [...t.querySelectorAll("thead th")].map(th => th.textContent.trim());
    if (!heads.length) return;
    t.querySelectorAll("tbody tr").forEach(tr => [...tr.children].forEach((td, i) => { if (!td.hasAttribute("data-label") && heads[i] && !td.hasAttribute("colspan")) td.setAttribute("data-label", heads[i]); }));
  });
  // a full-screen view (Timeline, Original, Changes, Citations) has a Close button you can see, not only Escape.
  document.querySelectorAll("dialog.fulldlg > .dlg-h").forEach(h => { if (h.querySelector(".dlgx") || [...h.querySelectorAll("button")].some(x => /^(✕|×|Close)$/.test(x.textContent.trim()))) return;
    const b = document.createElement("button"); b.type = "button"; b.className = "dlgx ghost"; b.textContent = "Close";
    b.onclick = () => h.closest("dialog").close(); h.append(b); });
  // A dialog is named by its visible heading.
  document.querySelectorAll("dialog:not([aria-labelledby])").forEach((d, i) => {
    const h = d.querySelector("h1, h2"); if (!h) return;
    if (!h.id) h.id = `dlgh-${d.id || i}`;
    d.setAttribute("aria-labelledby", h.id);
  });
}
// At most four sweeps a second, however busy the page is.
const a11ySoon = () => { if (!A11Y.t) A11Y.t = setTimeout(a11ySweep, 250); };

// the reader asked for less motion: views that would play by themselves open still, with Play to start them.
const calmMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
/* ----- sorted columns and active filters ----- */
// Marks which column a table is sorted by, and which way, for a screen reader (the column heads are buttons).
function sortMark(table, key, dir) {
  if (!table) return;
  table.querySelectorAll("th[data-k]").forEach(th => th.setAttribute("aria-sort", th.dataset.k === key ? (dir > 0 ? "ascending" : "descending") : "none"));
}
// What a list is narrowed by, said in one line above it: "Showing 12 of 340 · Tier: Core ✕ · Search: “gaza” ✕ · Clear all".
// chips: [{label, clear}], each clear() undoes that one filter; onDone redraws. Nothing narrowing it: the line is empty.
function filterSummary(el, shown, total, chips, onDone, noun = "") {
  if (!el) return;
  chips = (chips || []).filter(c => c && c.label);
  el.classList.add("fsum");
  if (!chips.length) { el.innerHTML = total != null ? `<span class="small muted">${shown === total ? "" : `Showing ${n(shown)} of `}${n(total)}${noun ? " " + esc(noun) : ""}</span>` : ""; el.onclick = null; return; }
  el.innerHTML = `<span class="small">${total != null ? `Showing ${n(shown)} of ${n(total)}${noun ? " " + esc(noun) : ""} · ` : ""}Filtered by</span>`
    + chips.map((c, i) => `<button type="button" class="fchip small" data-fchip="${i}" aria-label="Remove filter ${esc(c.label)}">${esc(c.label)} <span aria-hidden="true">✕</span></button>`).join("")
    + (chips.length > 1 ? `<button type="button" class="ghost small" data-fchip="all">Clear all</button>` : "");
  el.onclick = e => { const b = e.target.closest("[data-fchip]"); if (!b) return;
    (b.dataset.fchip === "all" ? chips : [chips[+b.dataset.fchip]]).forEach(c => c.clear());
    announce(b.dataset.fchip === "all" ? "Filters cleared" : `Filter removed: ${chips[+b.dataset.fchip].label}`); onDone(); };
}
/* ----- disclosure menus in the top bar (Refresh, Power): Escape closes and focus goes back to the button ----- */
function a11yMenus() {
  [["updbtn", "updmenu"], ["powbtn", "powmenu"]].forEach(([b, m]) => {
    const btn = document.getElementById(b), menu = document.getElementById(m); if (!btn || !menu) return;
    btn.setAttribute("aria-controls", m); menu.removeAttribute("role");
    new MutationObserver(() => btn.setAttribute("aria-expanded", menu.classList.contains("on") ? "true" : "false")).observe(menu, { attributes: true, attributeFilter: ["class"] });
    menu.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); menu.classList.remove("on"); btn.focus(); } });
  });
  const gs = document.getElementById("gsbtn"); if (gs) gs.setAttribute("aria-controls", "gq");
}

/* ----- route focus ----- */
// Set when the address changes by the reader's hand (a link, the menu, Back); the page then takes focus once it is drawn.
addEventListener("hashchange", () => { A11Y.routeFocus = true; }, true);
function a11yRouteDone(key) {
  if (!A11Y.routeFocus) return; A11Y.routeFocus = false;
  if (document.querySelector("dialog[open]") || A11Y.open.length) return;
  const a = document.activeElement;
  if (a && a.matches && a.matches("input, textarea, select, [contenteditable]") && !a.closest("header.top")) return;
  const v = document.getElementById("v-" + key) || document.querySelector(".view.cur"); if (!v) return;
  const h = v.querySelector("h1") || v.querySelector("h2, [role=heading]");
  if (h) { if (!h.hasAttribute("tabindex")) h.tabIndex = -1; h.focus({ preventScroll: true }); }
}

/* ----- page states: stale, failed, slow, empty, offline ----- */
// When each page last loaded in full on this device, so a failed refresh can say how old what is shown is.
const VSTATE = { ok: {}, slowT: 0, slowAt: 0, slowKey: "" };
const vsClock = t => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
function vstateBox(v) {
  let b = v.querySelector(":scope > .vstate");
  if (!b) { b = document.createElement("div"); b.className = "vstate"; const head = v.querySelector(":scope > .vhead"); head ? head.after(b) : v.prepend(b); }
  return b;
}
function vstateClear(key, kinds = null) {
  const v = document.getElementById("v-" + key); if (!v) return;
  v.querySelectorAll(":scope > .vstate").forEach(b => { if (!kinds || kinds.includes(b.dataset.kind)) b.remove(); });
}
function vstateShow(key, kind, html, role = "status") {
  const v = document.getElementById("v-" + key); if (!v) return null;
  const b = vstateBox(v); b.dataset.kind = kind; b.className = `vstate ${kind}`; b.setAttribute("role", role); b.innerHTML = html;
  return b;
}
const vstateRetry = `<button type="button" class="small" data-vretry>Retry</button>`;
document.addEventListener("click", e => { if (e.target.closest("[data-vretry]")) { e.preventDefault(); route(); } });
// The page has started: a slow one says so after a while, with the time it has taken, rather than going blank.
function vstateBegin(key) {
  clearInterval(VSTATE.slowT); VSTATE.slowAt = Date.now(); VSTATE.slowKey = key;
  vstateClear(key, ["slow", "error", "empty"]);
  const t = document.getElementById("pgloadt"); if (t) t.textContent = "";
  VSTATE.slowT = setInterval(() => {
    const s = Math.round((Date.now() - VSTATE.slowAt) / 1000), t = document.getElementById("pgloadt");
    if (t && s >= 8) t.textContent = `Still working · ${s} s`;
  }, 1000);
}
// The loader gives way after its cap: the page keeps loading, and says so in place of the loader.
function vstateSlow() {
  const key = VSTATE.slowKey; if (!key || !VSTATE.slowAt) return;
  const draw = () => { const s = Math.round((Date.now() - VSTATE.slowAt) / 1000);
    vstateShow(key, "slow", `<span class="vsl">Still loading · ${s < 60 ? s + " s" : Math.floor(s / 60) + " min " + (s % 60) + " s"}</span><span class="vsm">It fills in when it arrives.</span>${vstateRetry}`); };
  draw(); clearInterval(VSTATE.slowT); VSTATE.slowT = setInterval(draw, 1000);
}
// The page finished: on success the time is kept and an empty page says so; on failure what was shown stays, marked.
function vstateEnd(key, err) {
  clearInterval(VSTATE.slowT); VSTATE.slowAt = 0;
  vstateClear(key, ["slow"]);
  const v = document.getElementById("v-" + key); if (!v) return;
  if (err) {
    const msg = String(err.message || err);
    if (msg === "Asleep" || msg === "Signed out") { vstateShow(key, "error", `<span class="vsl">${msg === "Asleep" ? "This device is asleep." : "Signed out."}</span><span class="vsm">Wake it to load this page.</span>`); return; }
    const was = VSTATE.ok[key];
    vstateShow(key, "error", was
      ? `<span class="vsl">Couldn't refresh this page: ${esc(msg)}</span><span class="vsm">Showing what loaded at ${vsClock(was)}.</span>${vstateRetry}`
      : `<span class="vsl">Couldn't load this page: ${esc(msg)}</span>${vstateRetry}`, "alert");
    announce(`Couldn't load this page: ${msg}`, true);
    return;
  }
  VSTATE.ok[key] = Date.now();
  vstateClear(key, ["error"]);
  // Nothing drawn at all (no words, pictures, maps or charts): the page says it is empty instead of sitting blank.
  const body = [...v.children].filter(c => !c.classList.contains("vstate") && !c.classList.contains("vhead"));
  const blank = !body.some(c => (c.textContent || "").trim() || c.querySelector("img, svg, canvas, iframe, video, input, select, button"));
  if (blank) vstateShow(key, "empty", `<span class="vsl">Nothing to show here yet.</span>${vstateRetry}`);
}

/* ----- the connection to Piquet ----- */
const NETST = { down: 0 };
function netState(ok) {
  const bar = document.getElementById("offbar"); if (!bar) return;
  if (ok) {
    if (NETST.down) { NETST.down = 0; bar.hidden = true; announce("Connected to Piquet again."); }
    return;
  }
  if (!NETST.down) { NETST.down = Date.now(); announce("Can't reach Piquet.", true); }
  bar.hidden = false;
  bar.querySelector(".offt").textContent = `Can't reach Piquet since ${vsClock(NETST.down)}. What is on screen may be out of date.`;
}
addEventListener("offline", () => netState(false));
addEventListener("online", () => { if (typeof poll === "function") poll(); });

document.addEventListener("DOMContentLoaded", () => {
  a11yWatchModals(); a11yMenus(); a11ySweep();
  new MutationObserver(a11ySoon).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden"] });
  const skip = document.getElementById("skiplink");
  if (skip) skip.addEventListener("click", e => { e.preventDefault(); const m = document.getElementById("main"); if (m) { const v = m.querySelector(".view.cur h1"); (v || m).tabIndex = -1; (v || m).focus(); } });
});
