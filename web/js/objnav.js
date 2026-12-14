/* Shared object navigator for the spatial editors: Map Studio, Graphics and the Cork Board use it instead of
   each doing its own. Everything that can be done by dragging on the drawing can be done here by keyboard, touch or a
   screen reader, and the drawing stays as it was (this layer only adds).
   - A list (a tree where things hold other things: a board's frames, a map's layers) of every object, each with its
     kind, its name, where it is and whether it is locked. Up and Down move along it, Right and Left open and close a
     group, Enter or Space selects the object in the editor.
   - On the object in the list: Alt+arrows move it (with Shift, ten times as far), [ and ] make it smaller and bigger,
     Page Up and Page Down bring it forward or send it back (with Shift, to the front or the back), L locks it,
     Delete deletes it, and C ties it to another (press C on the first, then on the second; the board only).
   - The same as buttons for touch, and the selected object's place as numbers to type (a map's points as a table).
   - A plain-language description of the whole drawing, read in order, with who added what.
   Each editor hands over an adapter: list(), sel(), select(id) and whichever of move, size, order, lock, remove,
   connect, fields, set, verts, setVert, addVert, delVert and describe it can do. Each change says what it did aloud. */

const ONAV = { restore: "", from: {} };
// The list's keys, for each editor's Keys help (edit.js).
const ON_KEYS = [["Arrow keys", "Move what is selected on the drawing (Shift: ten times as far)"], ["In the list: Up, Down, Home, End", "Go along the objects; Right and Left open and close a group"],
  ["In the list: Enter or Space", "Select the object"], ["In the list: Alt + arrows", "Move it (Shift: farther)"], ["In the list: [ and ]", "Smaller, bigger"],
  ["In the list: Page Up, Page Down", "Forward, back (Shift: to the front, to the back)"], ["In the list: L", "Lock or unlock"], ["In the list: Delete", "Delete it"]];

/* ----- small pieces any editor (and the tests) can use ----- */
const onPlural = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : (many || one + "s")}`;
// "3 markers, 2 lines and a circle": a count of each kind, most first.
function onCount(xs, kindOf = x => x.kind) {
  // A kind keeps its own capitals ("NATO symbol"); only a plain first capital ("Checkpoint") is lowered.
  const low = k => /^[A-Z][a-z]/.test(k) ? k[0].toLowerCase() + k.slice(1) : k;
  const many = k => /(s|x|ch|sh)$/.test(k) ? k + "es" : /[^aeiou]y$/.test(k) ? k.slice(0, -1) + "ies" : k + "s";
  const n = new Map(); for (const x of xs) { const k = low(String(kindOf(x) || "object")); n.set(k, (n.get(k) || 0) + 1); }
  const parts = [...n.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k, c]) => `${c.toLocaleString()} ${c === 1 ? k : many(k)}`);
  return parts.length < 2 ? parts.join("") : parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
}
// One object moved within a list: up (drawn later, over the others), down, front (last) or back (first).
function onReorder(arr, i, how) {
  const a = arr.slice(); if (i < 0 || i >= a.length) return a;
  const [x] = a.splice(i, 1), j = how === "front" ? a.length : how === "back" ? 0 : how === "up" ? Math.min(a.length, i + 1) : Math.max(0, i - 1);
  a.splice(j, 0, x); return a;
}
// An arrow key as a step: [dx, dy] in screen terms (y down), or null. Shift is ten times as far.
function onArrow(e) {
  const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d) return null;
  const k = e.shiftKey ? 10 : 1; return [d[0] * k, d[1] * k];
}
const onDir = (dx, dy) => [dy < 0 ? "up" : dy > 0 ? "down" : "", dx < 0 ? "left" : dx > 0 ? "right" : ""].filter(Boolean).join(" and ");
// Who added an object, in words, for the description (provLine is the panel's).
function onProv(p) {
  if (!p) return "";
  const when = p.at ? new Date(p.at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";
  return p.how === "earlier" && !p.by ? "" : `added${p.by ? " by " + p.by : " by Piquet"}${when ? " " + when : ""}`;
}
const onLL = (lat, lon) => `${Math.abs(lat).toFixed(4)}° ${lat < 0 ? "S" : "N"}, ${Math.abs(lon).toFixed(4)}° ${lon < 0 ? "W" : "E"}`;
// A focusable thing in the panel, named so the same one can take focus again after the panel is drawn anew.
const onKey = el => el && el.closest && (el.closest("[data-onk]") || {}).dataset ? el.closest("[data-onk]").dataset.onk : "";

/* ----- the panel ----- */
// host: the element to draw into; key: the editor ("map", "graphic", "board"); A: the adapter.
function onPanel(host, key, A) {
  if (!host || !A) return;
  ONAV.from[key] = { host, A };
  const xs = A.list() || [], sel = A.sel(), it = sel && xs.find(x => x.id === sel), open = ONAV["open:" + key] || (ONAV["open:" + key] = new Set());
  const can = k => typeof A[k] === "function";
  const vis = [], row = (x, lvl) => {
    const kids = xs.filter(y => y.parent === x.id), isOpen = open.has(x.id) || kids.some(y => y.id === sel);
    vis.push(x.id);
    const bits = [x.kind, x.where, x.locked ? "locked" : "", x.hidden ? "hidden" : "", kids.length ? onPlural(kids.length, "inside", "inside") : ""].filter(Boolean).join(" · ");
    return `<li role="treeitem" class="onli${x.id === sel ? " on" : ""}${x.fixed ? " fixed" : ""}" id="on-${key}-${esc(x.id)}" data-onk="item:${esc(x.id)}" data-onid="${esc(x.id)}" aria-level="${lvl}"
      aria-selected="${x.id === sel}"${kids.length ? ` aria-expanded="${isOpen}"` : ""} tabindex="-1"><span class="onn">${x.locked ? `<span aria-hidden="true">🔒 </span>` : ""}${esc(x.name || x.kind || "Object")}</span>
      <span class="onm">${esc(bits)}</span>${kids.length && isOpen ? `<ul role="group">${kids.map(y => row(y, lvl + 1)).join("")}</ul>` : ""}</li>`;
  };
  const top = xs.filter(x => !x.parent || !xs.some(y => y.id === x.parent));
  const btn = (k, label, aria, dis) => `<button type="button" class="small" data-onk="btn:${k}" data-onb="${k}"${aria ? ` aria-label="${esc(aria)}"` : ""}${dis ? " disabled" : ""}>${label}</button>`;
  const fx = it && !it.fixed, lk = it && it.locked;
  const tools = it ? `<div class="onbar" role="toolbar" aria-label="${esc(it.name || it.kind)}">
      ${can("move") && fx ? `<span class="onpad" role="group" aria-label="Move">${btn("l", "◀", "Move left", lk)}${btn("u", "▲", "Move up", lk)}${btn("d", "▼", "Move down", lk)}${btn("r", "▶", "Move right", lk)}</span>` : ""}
      ${can("size") && fx && it.sizable !== false ? btn("s-", "Smaller", "", lk) + btn("s+", "Bigger", "", lk) : ""}
      ${can("order") && fx ? btn("back", "Back", "Send back one") + btn("fwd", "Forward", "Bring forward one") : ""}
      ${can("lock") && fx ? btn("lock", lk ? "Unlock" : "Lock") : ""}
      ${can("connect") && fx ? btn("tie", ONAV.tie && ONAV.tie.key === key ? (ONAV.tie.id === it.id ? "Cancel tie" : "Tie here") : "Tie to…") : ""}
      ${(it.acts || []).map(([k, l]) => btn("act:" + k, esc(l))).join("")}
      ${can("remove") && fx ? btn("del", "Delete", "", lk) : ""}</div>` : "";
  const fields = it && can("fields") ? (A.fields(it.id) || []) : [];
  const form = fields.length ? `<fieldset class="onform"><legend>Place</legend>${fields.map(f => f.type === "select"
      ? `<label data-onk="f:${esc(f.k)}"><span>${esc(f.label)}</span><select data-onf="${esc(f.k)}"${lk ? " disabled" : ""}>${f.options.map(([v, l]) => `<option value="${esc(v)}"${String(v) === String(f.v) ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`
      : `<label data-onk="f:${esc(f.k)}"><span>${esc(f.label)}${f.unit ? ` <span class="muted">${esc(f.unit)}</span>` : ""}</span><input type="number" inputmode="decimal" data-onf="${esc(f.k)}" value="${f.v == null ? "" : esc(f.v)}"
          step="${f.step || "any"}"${f.min != null ? ` min="${f.min}"` : ""}${f.max != null ? ` max="${f.max}"` : ""}${f.v == null && f.auto ? ` placeholder="${esc(f.auto)}"` : ""}${lk ? " disabled" : ""}></label>`).join("")}</fieldset>` : "";
  const vs = it && can("verts") ? (A.verts(it.id) || null) : null;
  const vt = vs ? `<table class="onverts"><caption>Points <span class="muted">${vs.length}</span></caption><thead><tr><th scope="col">#</th><th scope="col">Latitude</th><th scope="col">Longitude</th><th scope="col"><span class="sr">Actions</span></th></tr></thead><tbody>
      ${vs.map((p, i) => `<tr><th scope="row">${i + 1}</th><td data-onk="v:${i}:1"><input type="number" step="any" min="-85" max="85" data-onv="${i}" data-ax="1" value="${(+p[1]).toFixed(6)}" aria-label="Point ${i + 1} latitude"${lk ? " disabled" : ""}></td>
        <td data-onk="v:${i}:0"><input type="number" step="any" min="-180" max="180" data-onv="${i}" data-ax="0" value="${(+p[0]).toFixed(6)}" aria-label="Point ${i + 1} longitude"${lk ? " disabled" : ""}></td>
        <td class="onvact">${can("addVert") ? `<button type="button" class="small ghost" data-onk="va:${i}" data-onva="${i}" aria-label="Add a point after point ${i + 1}"${lk ? " disabled" : ""}>+</button>` : ""}${can("delVert") ? `<button type="button" class="small ghost" data-onk="vd:${i}" data-onvd="${i}" aria-label="Take out point ${i + 1}"${lk || vs.length <= (it.minPts || 2) ? " disabled" : ""}>✕</button>` : ""}</td></tr>`).join("")}</tbody></table>` : "";
  const sum = can("summary") ? A.summary(xs) : `${onPlural(xs.filter(x => !x.fixed).length, "object")}`;
  // Drawn again from outside (another person's change, a save): focus stays on what had it.
  if (!ONAV.restore && host.contains(document.activeElement)) { const had = onKey(document.activeElement); if (had) ONAV.restore = key + "|" + had; }
  host.innerHTML = `<section class="onav" aria-label="${esc(A.title || "Objects")}">
    <div class="onhead"><b>${esc(A.title || "Objects")}</b> <span class="small muted">${esc(sum)}</span></div>
    ${xs.length ? `<ul class="ontree" role="tree" aria-label="${esc(A.title || "Objects")}" aria-describedby="onhelp-${key}">${top.map(x => row(x, 1)).join("")}</ul>` : `<p class="small muted">${esc(A.empty || "Nothing here yet.")}</p>`}
    <p class="sr" id="onhelp-${key}">Up and Down to move along, Enter to select. On an object: Alt and arrows move it, brackets size it, Page Up and Page Down change its order, L locks it, Delete deletes it${can("connect") ? ", C ties it to another" : ""}.</p>
    ${tools}${form}${vt}
    ${can("describe") ? `<details class="ondesc" data-onk="desc"${ONAV["desc:" + key] ? " open" : ""}><summary>Describe ${esc(A.noun || "this")}</summary><div class="ondtext">${ONAV["desc:" + key] ? A.describe() : ""}</div></details>` : ""}</section>`;
  // Roving focus: the selected object (or the first) is the one Tab reaches.
  const lis = [...host.querySelectorAll(".onli")], first = host.querySelector(".onli.on") || lis[0]; if (first) first.tabIndex = 0;
  onWire(host, key, A);
  if (ONAV.restore && ONAV.restore.startsWith(key + "|")) {
    const want = ONAV.restore.slice(key.length + 1); ONAV.restore = "";
    const el = [...host.querySelectorAll("[data-onk]")].find(e => e.dataset.onk === want);
    const f = el && (el.matches("button, input, select, li, details") ? el : el.querySelector("input, select, button, summary"));
    if (f && !f.disabled) { lis.forEach(l => { l.tabIndex = -1; }); if (f.matches("li")) f.tabIndex = 0; f.focus({ preventScroll: false }); }
    else if (first) first.focus();
  }
}
// Draw the editor's panel again, keeping focus where it was.
function onRedraw(key, focusKey) { const P = ONAV.from[key]; if (!P) return; ONAV.restore = key + "|" + (focusKey || ""); P.A.redraw ? P.A.redraw() : onPanel(P.host, key, P.A); }
function onSay(msg) { if (msg && typeof announce === "function") announce(msg); }

// One operation on an object, by name; the adapter's own function does it and says what it did.
function onDo(key, A, id, op, e) {
  const x = (A.list() || []).find(y => y.id === id); if (!x) return;
  const big = e && e.shiftKey, step = big ? 10 : 1, need = k => { if (typeof A[k] !== "function") return false; return true; };
  if (x.fixed && !["select", "act"].includes(op.split(":")[0])) { onSay(`${x.name} stays where the layout puts it`); return; }
  if (x.locked && /^(l|r|u|d|s[-+]|del)$/.test(op)) { onSay(`${x.name} is locked. Unlock it first.`); return; }
  let msg = "";
  if (/^[lrud]$/.test(op) && need("move")) { const [dx, dy] = { l: [-step, 0], r: [step, 0], u: [0, -step], d: [0, step] }[op]; msg = A.move(id, dx, dy); }
  else if ((op === "s+" || op === "s-") && need("size")) msg = A.size(id, op === "s+" ? step : -step);
  else if (["fwd", "back", "front", "rear"].includes(op) && need("order")) msg = A.order(id, { fwd: "up", back: "down", front: "front", rear: "back" }[op]);
  else if (op === "lock" && need("lock")) msg = A.lock(id, !x.locked);
  else if (op === "del" && need("remove")) { msg = A.remove(id); onRedraw(key, ""); onSay(msg); return; }
  else if (op === "tie" && need("connect")) {
    const T = ONAV.tie;
    if (!T || T.key !== key) { ONAV.tie = { key, id }; msg = `Tying from ${x.name}. Go to another object and press C, or Tie here.`; }
    else if (T.id === id) { ONAV.tie = null; msg = "Tie cancelled"; }
    else { ONAV.tie = null; msg = A.connect(T.id, id); }
  }
  else if (op.startsWith("act:") && typeof A.act === "function") { A.act(id, op.slice(4), e); return; }
  else return;
  onRedraw(key, op.length <= 5 && !/^(del)$/.test(op) && e && e.type === "click" ? "btn:" + op : "item:" + id);
  onSay(msg);
}

function onWire(host, key, A) {
  const tree = host.querySelector(".ontree"), cur = () => (A.list() || []).find(x => x.id === A.sel());
  if (tree) {
    tree.addEventListener("click", e => { const li = e.target.closest(".onli"); if (!li) return; e.stopPropagation();
      const id = li.dataset.onid; if (li.hasAttribute("aria-expanded")) onToggle(key, id, id === A.sel() ? undefined : true);
      A.select(id); onRedraw(key, "item:" + id); });
    tree.addEventListener("keydown", e => {
      const li = e.target.closest(".onli"); if (!li) return;
      const lis = [...tree.querySelectorAll(".onli")], i = lis.indexOf(li), id = li.dataset.onid, go = el => { if (!el) return; lis.forEach(l => { l.tabIndex = -1; }); el.tabIndex = 0; el.focus(); };
      const alt = e.altKey && !e.ctrlKey && !e.metaKey, k = e.key;
      if (alt && /^Arrow/.test(k)) { e.preventDefault(); if (A.sel() !== id) A.select(id); onDo(key, A, id, { ArrowLeft: "l", ArrowRight: "r", ArrowUp: "u", ArrowDown: "d" }[k], e); return; }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (k === "ArrowDown") { e.preventDefault(); go(lis[i + 1]); }
      else if (k === "ArrowUp") { e.preventDefault(); go(lis[i - 1]); }
      else if (k === "Home") { e.preventDefault(); go(lis[0]); }
      else if (k === "End") { e.preventDefault(); go(lis[lis.length - 1]); }
      else if (k === "ArrowRight") { e.preventDefault(); if (li.getAttribute("aria-expanded") === "false") { onToggle(key, id, true); onRedraw(key, "item:" + id); } else go(li.querySelector(".onli")); }
      else if (k === "ArrowLeft") { e.preventDefault(); if (li.getAttribute("aria-expanded") === "true") { onToggle(key, id, false); onRedraw(key, "item:" + id); } else go(li.parentElement.closest(".onli")); }
      else if (k === "Enter" || k === " ") { e.preventDefault(); A.select(id); onRedraw(key, "item:" + id); const x = cur(); if (x) onSay(`${x.name}, ${x.kind}${x.where ? ", " + x.where : ""} selected`); }
      else if (k === "[" || k === "{") { e.preventDefault(); if (A.sel() !== id) A.select(id); onDo(key, A, id, "s-", e); }
      else if (k === "]" || k === "}") { e.preventDefault(); if (A.sel() !== id) A.select(id); onDo(key, A, id, "s+", e); }
      else if (k === "PageUp") { e.preventDefault(); onDo(key, A, id, e.shiftKey ? "front" : "fwd", e); }
      else if (k === "PageDown") { e.preventDefault(); onDo(key, A, id, e.shiftKey ? "rear" : "back", e); }
      else if (k.toLowerCase() === "l") { e.preventDefault(); onDo(key, A, id, "lock", e); }
      else if (k.toLowerCase() === "c" && typeof A.connect === "function") { e.preventDefault(); onDo(key, A, id, "tie", e); }
      else if (k === "Delete" || k === "Backspace") { e.preventDefault(); e.stopPropagation(); onDo(key, A, id, "del", e); }
      else if (k === "Escape" && ONAV.tie) { e.preventDefault(); e.stopPropagation(); ONAV.tie = null; onSay("Tie cancelled"); onRedraw(key, "item:" + id); }
    });
    // Keys handled here never reach the editor's own keys (Delete on the canvas, tool letters on the board).
    const ours = /^(Arrow\w+|Home|End|Enter| |\[|\]|\{|\}|PageUp|PageDown|l|L|c|C|Delete|Backspace)$/;
    tree.addEventListener("keydown", e => { if (e.target.closest(".onli") && !e.ctrlKey && !e.metaKey && ours.test(e.key)) e.stopPropagation(); });
  }
  host.querySelectorAll("[data-onb]").forEach(b => b.addEventListener("click", e => { const x = cur(); if (x) onDo(key, A, x.id, b.dataset.onb, e); }));
  host.querySelectorAll("[data-onf]").forEach(inp => inp.addEventListener("change", () => { const x = cur(); if (!x || typeof A.set !== "function") return;
    const v = inp.tagName === "SELECT" ? inp.value : inp.value === "" ? null : parseFloat(inp.value);
    if (inp.tagName !== "SELECT" && inp.value !== "" && !isFinite(v)) { onSay("That is not a number"); return; }
    const msg = A.set(x.id, inp.dataset.onf, v); onRedraw(key, "f:" + inp.dataset.onf); onSay(msg); }));
  host.querySelectorAll("[data-onv]").forEach(inp => inp.addEventListener("change", () => { const x = cur(); if (!x) return; const v = parseFloat(inp.value); if (!isFinite(v)) { onSay("That is not a number"); return; }
    const msg = A.setVert(x.id, +inp.dataset.onv, +inp.dataset.ax, v); onRedraw(key, `v:${inp.dataset.onv}:${inp.dataset.ax}`); onSay(msg); }));
  host.querySelectorAll("[data-onva]").forEach(b => b.addEventListener("click", () => { const x = cur(); if (!x) return; const msg = A.addVert(x.id, +b.dataset.onva); onRedraw(key, `v:${+b.dataset.onva + 1}:1`); onSay(msg); }));
  host.querySelectorAll("[data-onvd]").forEach(b => b.addEventListener("click", () => { const x = cur(); if (!x) return; const msg = A.delVert(x.id, +b.dataset.onvd); onRedraw(key, `v:${Math.max(0, +b.dataset.onvd - 1)}:1`); onSay(msg); }));
  const d = host.querySelector(".ondesc"); if (d) d.addEventListener("toggle", () => { ONAV["desc:" + key] = d.open; if (d.open) d.querySelector(".ondtext").innerHTML = A.describe(); });
}
function onToggle(key, id, on) { const s = ONAV["open:" + key] || (ONAV["open:" + key] = new Set()); if (on === undefined) on = !s.has(id); if (on) s.add(id); else s.delete(id); }
