/* ----- No drop-downs (UI rework), on every page. Each <select> any page draws shows as a row of chips, or for a
   long list as a search with its matches on show under it (no hidden list). The select itself stays in the page,
   hidden: a pick sets it and fires input and change as a real pick would, so every page's handlers work untouched,
   and code that sets .value or redraws the options is followed (the chips redraw with it).
   Left as they are: <select multiple>, and a select marked data-keep (the allow list B7's sweep checks). */
const CHIPS_MAX = 12, CHIPS_FIND = 16;
const chipName = sel => (sel.closest("label") ? [...sel.closest("label").childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(" ").trim() : "")
  || sel.getAttribute("aria-label") || sel.getAttribute("title") || "Choice";
function chipOpts(sel) { return [...sel.options].map(o => ({ v: o.value, t: o.textContent.trim() || "—", g: o.parentNode.tagName === "OPTGROUP" ? o.parentNode.label : "", off: o.disabled || o.hidden })); }
const chipBtn = (sel, o) => `<button type="button" data-chipv="${esc(o.v)}" aria-pressed="${o.v === sel.value}"${o.off || sel.disabled ? " disabled" : ""}>${esc(o.t)}</button>`;
// Draws (or draws again) the chips for one select.
function chipBuild(sel) {
  let box = sel._chips;
  const opts = chipOpts(sel).filter(o => !o.off || o.v === sel.value), name = chipName(sel), long = opts.length > CHIPS_MAX;
  if (!box) { box = document.createElement("div"); box.setAttribute("role", "group"); sel._chips = box; box._sel = sel; sel.after(box); }
  box.className = "edcg edchips chipsel" + (long ? " edfindc" : "") + (sel.id ? " chipfor-" + sel.id : "");
  box.setAttribute("aria-label", name); box.hidden = false;
  if (!long) { box.innerHTML = opts.map(o => chipBtn(sel, o)).join(""); box._draw = null; return; }
  const q0 = box.querySelector("input") ? box.querySelector("input").value : "";
  box.innerHTML = `<input type="search" placeholder="Search ${esc(name.toLowerCase())}" aria-label="Search ${esc(name)}"><div class="chipr"></div>`;
  const inp = box.firstChild, list = box.lastChild, show = sel.closest("#edw") ? 24 : CHIPS_FIND;
  box._draw = () => { const q = inp.value.trim().toLowerCase(), all = chipOpts(sel), cur = all.find(o => o.v === sel.value);
    const hit = all.filter(o => o !== cur && !o.off && (!q || (o.t + " " + o.g).toLowerCase().includes(q))).slice(0, show); let g = null;
    list.innerHTML = (cur ? chipBtn(sel, cur) : "") + hit.map(o => (o.g && o.g !== g ? `<b class="edfindg">${esc(g = o.g)}</b>` : "") + chipBtn(sel, o)).join("")
      + (hit.length === show ? `<span class="small muted">Type to find more</span>` : ""); };
  inp.value = q0; inp.addEventListener("input", box._draw); box._draw();
}
// The chips follow the select's value when code (not a tap) sets it.
function chipSync(sel) { const box = sel && sel._chips; if (!box) return;
  if (box._draw) return box._draw();
  box.querySelectorAll("[data-chipv]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.chipv === sel.value))); }
function chipify(root) {
  (root || document).querySelectorAll("select:not([data-chipped]):not([multiple]):not([data-keep])").forEach(sel => {
    sel.dataset.chipped = "1"; chipBuild(sel); sel.hidden = true; });
}
const edChipify = chipify;   // the editorial's old name
document.addEventListener("click", e => {
  const t = e.target.closest && e.target.closest(".chipsel [data-chipv]"); if (!t) return;
  const box = t.closest(".chipsel"), sel = box._sel; if (!sel) return;
  e.preventDefault(); e.stopPropagation();
  if (sel.value !== t.dataset.chipv) { sel.value = t.dataset.chipv; sel.dispatchEvent(new Event("input", { bubbles: true })); sel.dispatchEvent(new Event("change", { bubbles: true })); }
  chipSync(sel);
}, true);
// .value and .selectedIndex set by code keep the chips in step.
(() => { const P = HTMLSelectElement.prototype;
  ["value", "selectedIndex"].forEach(k => { const d = Object.getOwnPropertyDescriptor(P, k); if (!d || !d.set) return;
    Object.defineProperty(P, k, { configurable: true, enumerable: d.enumerable, get() { return d.get.call(this); }, set(v) { d.set.call(this, v); if (this._chips) chipSync(this); } }); });
})();
// New selects are turned into chips as they land; a select whose options are redrawn, or that is taken away, is followed.
(() => { let q = false; const redo = new Set();
  new MutationObserver(ms => {
    for (const m of ms) {
      const s = m.target.closest ? m.target.closest("select[data-chipped]") : null;
      if (s) { redo.add(s); continue; }
      if (m.type === "attributes" && m.target.tagName === "SELECT" && m.target._chips) redo.add(m.target);
      m.removedNodes.forEach(n => { if (n.nodeType === 1) (n.tagName === "SELECT" ? [n] : n.querySelectorAll ? n.querySelectorAll("select[data-chipped]") : []).forEach(x => { if (x._chips && !x.isConnected && x._chips.isConnected) x._chips.remove(); }); });
    }
    if (q) return; q = true;
    queueMicrotask(() => { q = false; redo.forEach(s => { if (!s.isConnected) return;
        if (s.multiple || s.hasAttribute("data-keep")) { s.hidden = false; if (s._chips) s._chips.remove(); s._chips = null; delete s.dataset.chipped; return; }
        if (s._chips && !s._chips.isConnected) { s._chips = null; }
        chipBuild(s); s.hidden = true; });
      redo.clear(); chipify(document); });
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled", "multiple", "data-keep"] });
  chipify(document);
})();
