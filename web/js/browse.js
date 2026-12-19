/* ================= The browser: one window for opening and picking anything =================
   Like a file picker, in Editorial mode's frame: folders down the left (everything, today, this week, then by year,
   month and day, and the kind's own groups), the items in the middle as a list or a grid, a preview on the right,
   search and the action along the top. On a phone the folders and the preview come up as sheets from a foot bar.
   browse({ title, kind | items, multi, action, group, preview }) resolves to the items picked, or null.
   kind reads the server's catalog (/api/browse); items is an array (or a function that returns one) of
   { id, title, sub, ts, tags: {name: value}, thumb, preview, data }. Nothing here downloads a picture Piquet does not hold. */
const BW = { o: null, all: [], q: "", fold: "all", tags: {}, sort: "new", view: "list", sel: new Set(), cur: "", res: null };
const BW_MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const bwDay = ts => { const d = new Date(ts * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const bwWhen = ts => ts ? new Date(ts * 1000).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "";

function bwDlg() {
  let d = document.getElementById("bwdlg"); if (d) return d;
  d = document.createElement("dialog"); d.id = "bwdlg"; d.className = "laycustom"; d.setAttribute("aria-labelledby", "bwtitle");
  d.innerHTML = `<div class="bww">
    <header class="edtop bwtop"><img class="edbrand" src="/favicon.svg" alt=""><b class="edname" id="bwtitle"></b>
      <input type="search" id="bwq" class="bwq" placeholder="Search  /" aria-label="Search" autocomplete="off">
      <span class="spacer"></span>
      <span class="seg bwview" role="group" aria-label="View"><button type="button" data-bwview="list" aria-pressed="true">List</button><button type="button" data-bwview="grid" aria-pressed="false">Grid</button></span>
      <span class="seg bwsort" role="group" aria-label="Sort"><button type="button" data-bwsort="new" aria-pressed="true">Newest</button><button type="button" data-bwsort="old" aria-pressed="false">Oldest</button><button type="button" data-bwsort="name" aria-pressed="false">Name</button></span>
      <button type="button" id="bwup" hidden></button><button type="button" id="bwcancel">Cancel</button><button type="button" class="primary" id="bwgo" disabled></button></header>
    <nav class="bwfold" id="bwfold" aria-label="Folders"></nav>
    <div class="bwmain"><nav class="bwpath" id="bwpath" aria-label="Where"></nav><div class="bwbar" id="bwbar"></div><div class="bwlist" id="bwlist" role="listbox" tabindex="0"></div></div>
    <aside class="bwprev" id="bwprev" aria-label="Preview"></aside>
    <nav class="edbot bwbot" aria-label="Browser"><button type="button" data-bwsheet="fold">Folders</button><button type="button" data-bwsheet="prev">Preview</button></nav>
  </div>`;
  document.body.appendChild(d);
  bwWire(d);
  return d;
}

async function browse(o) {
  const d = bwDlg();
  BW.o = Object.assign({ action: "Open", multi: false, group: "", title: "Browse" }, o);
  Object.assign(BW, { q: "", fold: "all", tags: {}, sort: "new", sel: new Set(), cur: "", all: [], loaded: new Set() });
  if (BW.o.view) BW.view = BW.o.view;
  d.querySelector("#bwtitle").textContent = BW.o.title;
  const up = d.querySelector("#bwup"); up.hidden = !BW.o.upload; up.textContent = BW.o.upload || "";
  d.querySelector("#bwq").value = "";
  d.querySelector(".bww").classList.remove("bw-fold", "bw-prev");
  d.querySelector("#bwlist").innerHTML = loaderHtml();
  bwSeg(); bwFold(); bwPrev();
  if (!d.open) d.showModal();
  const p = new Promise(res => { BW.res = res; });
  try {
    let items = BW.o.items;
    if (typeof items === "function") items = await items();
    if (!items && BW.o.kind) items = (await api(`/api/browse?kind=${encodeURIComponent(BW.o.kind)}`)).items;
    BW.all = (items || []).map(bwNorm);
    if (BW.o.lazy && BW.o.lazy.first != null) { BW.all.push(...(await bwLoad(BW.o.lazy.first))); BW.fold = BW.o.lazy.folders.length > 1 ? "l:" + BW.o.lazy.first : "all"; }
  } catch (e) { d.querySelector("#bwlist").innerHTML = `<p class="err">${esc(e.message)}</p>`; return p; }
  if (BW.o.selected) [].concat(BW.o.selected).forEach(id => { if (BW.all.some(x => x.id === String(id))) { BW.cur = String(id); if (BW.o.multi) BW.sel.add(String(id)); } });
  bwDraw();
  setTimeout(() => d.querySelector("#bwq").focus(), 30);
  return p;
}
const bwNorm = x => Object.assign({ tags: {}, sub: "", ts: 0, thumb: "", preview: "" }, x, { id: String(x.id) });
// A folder whose items come only when it is opened (an editorial's other dossiers and modules).
async function bwLoad(id) {
  if (BW.loaded.has(id)) return [];
  BW.loaded.add(id);
  try { return ((await BW.o.lazy.load(id)) || []).map(x => bwNorm(Object.assign({}, x, { from: id }))); } catch (e) { toast(e.message); return []; }
}
function bwEnd(v) { const d = document.getElementById("bwdlg"), r = BW.res; BW.res = null; if (d && d.open) d.close(); if (r) r(v); }

// ---------------------------------------------------------------- what is in view
function bwIn() {
  const q = BW.q.trim().toLowerCase(), now = Date.now() / 1000, today = bwDay(now);
  let xs = BW.all.filter(x => {
    if (q && !(x.title + " " + x.sub + " " + Object.values(x.tags).join(" ")).toLowerCase().includes(q)) return false;
    for (const [k, v] of Object.entries(BW.tags)) if (v && x.tags[k] !== v) return false;
    const f = BW.fold;
    if (f === "all") return true;
    if (f === "today") return bwDay(x.ts) === today;
    if (f === "week") return x.ts >= now - 7 * 86400;
    if (f.startsWith("g:")) return (x.tags[BW.o.group] || "") === f.slice(2);
    if (f.startsWith("l:")) return x.from === f.slice(2);
    return bwDay(x.ts).startsWith(f);                         // a year, a month (yyyy-mm) or a day (yyyy-mm-dd)
  });
  const by = { new: (a, b) => b.ts - a.ts, old: (a, b) => a.ts - b.ts, name: (a, b) => a.title.localeCompare(b.title) }[BW.sort];
  return xs.sort(by);
}
function bwDraw() { bwFold(); bwPath(); bwBar(); bwList(); bwPrev(); bwGo(); }
// Folders as a file picker has them: each folder's name, the one it sits in, and the folders inside it.
function bwName(f) {
  if (f === "all") return "Everything";
  if (f === "today") return "Today";
  if (f === "week") return "Last 7 days";
  if (f.startsWith("g:")) return f.slice(2);
  if (f.startsWith("l:")) { const L = BW.o.lazy, x = L && L.folders.find(([id]) => id === f.slice(2)); return x ? x[1] : f.slice(2); }
  if (/^\d{4}$/.test(f)) return f;
  if (/^\d{4}-\d{2}$/.test(f)) return BW_MON[+f.slice(5, 7) - 1];
  return new Date(f + "T12:00").toLocaleDateString([], { weekday: "short", day: "numeric" });
}
const bwUp = f => /^\d{4}-\d{2}-\d{2}$/.test(f) ? f.slice(0, 7) : /^\d{4}-\d{2}$/.test(f) ? f.slice(0, 4) : f === "all" ? null : "all";
function bwKids(f) {
  const days = [...new Set(BW.all.filter(x => x.ts).map(x => bwDay(x.ts)))].sort().reverse();
  if (f === "all") {
    const L = BW.o.lazy, gs = BW.o.group ? [...new Set(BW.all.map(x => x.tags[BW.o.group]).filter(Boolean))].sort() : [];
    return ["today", "week", ...(gs.length > 1 ? gs.map(g => "g:" + g) : []), ...(L && L.folders.length > 1 ? L.folders.map(([id]) => "l:" + id) : []), ...new Set(days.map(d => d.slice(0, 4)))];
  }
  if (/^\d{4}$/.test(f)) return [...new Set(days.filter(d => d.startsWith(f)).map(d => d.slice(0, 7)))];
  if (/^\d{4}-\d{2}$/.test(f)) return days.filter(d => d.startsWith(f));
  return [];
}
function bwPath() {
  const box = document.querySelector("#bwpath"); if (!box) return;
  const trail = []; for (let f = BW.fold; f; f = bwUp(f)) trail.unshift(f);
  box.innerHTML = trail.map((f, i) => i === trail.length - 1 ? `<b aria-current="location">${esc(bwName(f))}</b>` : `<button type="button" data-bwf="${esc(f)}">${esc(bwName(f))}</button><i aria-hidden="true">›</i>`).join("");
}
function bwSeg() {
  document.querySelectorAll("#bwdlg [data-bwview]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.bwview === BW.view)));
  document.querySelectorAll("#bwdlg [data-bwsort]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.bwsort === BW.sort)));
}
function bwFold() {
  const box = document.querySelector("#bwfold"); if (!box) return;
  const now = Date.now() / 1000, today = bwDay(now), n = f => { const was = BW.fold; BW.fold = f; const k = bwIn().length; BW.fold = was; return k; };
  const row = (f, label, lvl = 0, kids = false) => `<button type="button" class="bwf${BW.fold === f ? " on" : ""}" data-bwf="${esc(f)}" style="padding-left:${10 + lvl * 14}px"${BW.fold === f ? ' aria-current="true"' : ""}>${kids ? `<span class="bwcar" aria-hidden="true">${BW.fold.startsWith(f) ? "▾" : "▸"}</span>` : ""}<span>${esc(label)}</span><small>${n(f)}</small></button>`;
  let h = row("all", "Everything") + row("today", "Today") + row("week", "Last 7 days");
  if (BW.o.group) { const gs = [...new Set(BW.all.map(x => x.tags[BW.o.group]).filter(Boolean))].sort(); if (gs.length > 1) h += `<b class="bwfh">${esc(BW.o.group)}</b>` + gs.map(g => row("g:" + g, g)).join(""); }
  const L = BW.o.lazy;
  if (L && L.folders.length > 1) h += `<b class="bwfh">${esc(L.label)}</b>` + L.folders.map(([id, label]) => `<button type="button" class="bwf${BW.fold === "l:" + id ? " on" : ""}" data-bwf="l:${esc(id)}"><span>${esc(label)}</span><small>${BW.loaded.has(id) ? n(BW.all.filter(x => x.from === id).length) : ""}</small></button>`).join("");
  const days = [...new Set(BW.all.filter(x => x.ts).map(x => bwDay(x.ts)))].sort().reverse();
  if (days.length) {
    h += `<b class="bwfh">By date</b>`;
    for (const y of [...new Set(days.map(d => d.slice(0, 4)))]) {
      h += row(y, y, 0, true);
      if (!BW.fold.startsWith(y)) continue;
      for (const m of [...new Set(days.filter(d => d.startsWith(y)).map(d => d.slice(0, 7)))]) {
        h += row(m, BW_MON[+m.slice(5, 7) - 1], 1, true);
        if (!BW.fold.startsWith(m)) continue;
        for (const dd of days.filter(d => d.startsWith(m))) h += row(dd, new Date(dd + "T12:00").toLocaleDateString([], { weekday: "short", day: "numeric" }) + (dd === today ? " (today)" : ""), 2);
      }
    }
  }
  box.innerHTML = h;
}
function bwBar() {
  const box = document.querySelector("#bwbar"); if (!box) return;
  const keys = [...new Set(BW.all.flatMap(x => Object.keys(x.tags)))].filter(k => k !== BW.o.group);
  box.innerHTML = keys.map(k => { const vals = [...new Set(BW.all.map(x => x.tags[k]).filter(Boolean))].sort(); if (vals.length < 2 || vals.length > 40) return "";
    return `<span class="bwtag"><b>${esc(k)}</b>${["", ...vals.slice(0, 14)].map(v => `<button type="button" data-bwtag="${esc(k)}" data-v="${esc(v)}" aria-pressed="${(BW.tags[k] || "") === v}">${esc(v || "Any")}</button>`).join("")}</span>`; }).join("");
}
function bwList() {
  const box = document.querySelector("#bwlist"); if (!box) return;
  const xs = bwIn();
  box.className = "bwlist " + (BW.view === "grid" ? "bwgrid" : "bwrows"); box.setAttribute("aria-multiselectable", String(!!BW.o.multi));
  // On a phone the folders inside this one head the list (the folder tree is the computer's left column).
  const count = f => { if (f.startsWith("l:") && !BW.loaded.has(f.slice(2))) return ""; const was = BW.fold; BW.fold = f; const k = bwIn().length; BW.fold = was; return String(k); };
  const dirs = BW.q.trim() ? "" : bwKids(BW.fold).map(f => `<div class="bwit bwdir" data-bwf="${esc(f)}" role="button" tabindex="-1"><span class="bwth" aria-hidden="true">📁</span>
      <span class="bwtx"><b>${esc(bwName(f))}</b></span><small class="bwn">${esc(count(f))} ›</small></div>`).join("");
  if (!xs.length) { box.innerHTML = dirs + `<p class="small muted bwempty">${BW.all.length ? "Nothing matches" : esc(BW.o.empty || "Nothing here yet")}</p>`; return; }
  box.innerHTML = dirs + xs.slice(0, 600).map(x => { const on = BW.o.multi ? BW.sel.has(x.id) : BW.cur === x.id;
    return `<div class="bwit${on ? " on" : ""}${BW.cur === x.id ? " cur" : ""}" role="option" aria-selected="${on}" data-bwid="${esc(x.id)}" tabindex="-1">
      ${BW.o.multi ? `<span class="bwck" aria-hidden="true">${BW.sel.has(x.id) ? "☑" : "☐"}</span>` : ""}
      <span class="bwth">${x.thumb ? `<img loading="lazy" alt="" src="${esc(x.thumb)}" onerror="this.parentNode.classList.add('none');this.remove()">` : ""}</span>
      <span class="bwtx"><b>${esc(x.title)}</b><small>${esc(x.sub)}</small></span><span class="bwdt small muted">${esc(bwWhen(x.ts))}</span></div>`; }).join("")
    + (xs.length > 600 ? `<p class="small muted bwempty">${n(xs.length - 600)} more: search or pick a folder</p>` : "");
}
function bwPrev() {
  const box = document.querySelector("#bwprev"); if (!box) return;
  const x = BW.all.find(y => y.id === BW.cur);
  if (!x) { box.innerHTML = BW.o.multi && BW.sel.size ? `<p class="small">${n(BW.sel.size)} picked</p>` : ""; return; }
  const extra = BW.o.preview ? BW.o.preview(x) : "";
  box.innerHTML = `${x.preview || x.thumb ? `<div class="bwpic"><img alt="" src="${esc(x.preview || x.thumb)}" onerror="this.parentNode.remove()"></div>` : ""}
    <h3>${esc(x.title)}</h3><p class="small muted">${esc(bwWhen(x.ts))}</p>${x.sub ? `<p class="small">${esc(x.sub)}</p>` : ""}
    <dl class="bwdl">${Object.entries(x.tags).filter(([, v]) => v).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>${extra || ""}
    ${BW.o.multi && BW.sel.size ? `<p class="small">${n(BW.sel.size)} picked</p>` : ""}`;
}
function bwGo() {
  const b = document.querySelector("#bwgo"); if (!b) return;
  const k = BW.o.multi ? BW.sel.size : (BW.cur ? 1 : 0);
  b.disabled = !k; b.textContent = BW.o.multi && k > 1 ? `${BW.o.action} ${n(k)}` : BW.o.action;
}
function bwPicked() { return BW.o.multi ? BW.all.filter(x => BW.sel.has(x.id)) : BW.all.filter(x => x.id === BW.cur); }
function bwPick(id, toggle) {
  BW.cur = id;
  if (BW.o.multi && toggle) { if (BW.sel.has(id)) BW.sel.delete(id); else BW.sel.add(id); }
  else if (BW.o.multi && !BW.sel.size) BW.sel.add(id);
  document.querySelectorAll("#bwlist .bwit").forEach(e => { const on = BW.o.multi ? BW.sel.has(e.dataset.bwid) : e.dataset.bwid === id;
    e.classList.toggle("on", on); e.classList.toggle("cur", e.dataset.bwid === id); e.setAttribute("aria-selected", String(on));
    const ck = e.querySelector(".bwck"); if (ck) ck.textContent = BW.sel.has(e.dataset.bwid) ? "☑" : "☐"; });
  bwPrev(); bwGo();
}

function bwWire(d) {
  d.addEventListener("cancel", e => { e.preventDefault(); bwEnd(null); });
  d.querySelector("#bwq").addEventListener("input", e => { BW.q = e.target.value; bwFold(); bwList(); });
  d.addEventListener("click", e => { if (e.target === d) bwEnd(null); });           // a tap outside the window closes it
  d.addEventListener("click", e => {
    const t = e.target;
    if (t.closest("#bwcancel")) return bwEnd(null);
    if (t.closest("#bwup")) return bwEnd([{ id: "", upload: true }]);
    if (t.closest("#bwgo")) { const v = bwPicked(); if (v.length) bwEnd(v); return; }
    const f = t.closest("[data-bwf]"); if (f && f.dataset.bwf.startsWith("l:") && !BW.loaded.has(f.dataset.bwf.slice(2))) {
      const id = f.dataset.bwf.slice(2); BW.fold = "l:" + id; d.querySelector("#bwlist").innerHTML = loaderHtml(); bwFold();
      bwLoad(id).then(xs => { BW.all.push(...xs); bwDraw(); }); return; }
    if (f) { const k = f.dataset.bwf; BW.fold = BW.fold === k && k.length <= 7 && /^\d/.test(k) ? k.slice(0, k.length === 7 ? 4 : 0) || "all" : k; bwDraw(); d.querySelector(".bww").classList.remove("bw-fold"); return; }
    const tg = t.closest("[data-bwtag]"); if (tg) { BW.tags[tg.dataset.bwtag] = tg.dataset.v; bwDraw(); return; }
    const vw = t.closest("[data-bwview]"); if (vw) { BW.view = vw.dataset.bwview; bwSeg(); bwList(); return; }
    const so = t.closest("[data-bwsort]"); if (so) { BW.sort = so.dataset.bwsort; bwSeg(); bwList(); return; }
    const sh = t.closest("[data-bwsheet]"); if (sh) { const w = d.querySelector(".bww"), k = "bw-" + sh.dataset.bwsheet, on = w.classList.contains(k); w.classList.remove("bw-fold", "bw-prev"); if (!on) w.classList.add(k); return; }
    const it = t.closest("[data-bwid]"); if (it) bwPick(it.dataset.bwid, BW.o.multi);
  });
  d.addEventListener("dblclick", e => { const it = e.target.closest("[data-bwid]"); if (!it) return; if (!BW.o.multi) { BW.cur = it.dataset.bwid; bwEnd(bwPicked()); } });
  d.addEventListener("keydown", e => {
    const inQ = e.target.id === "bwq";
    if (e.key === "/" && !inQ) { e.preventDefault(); d.querySelector("#bwq").focus(); return; }
    if (!["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key) || (inQ && e.key === " ")) return;
    const ids = [...d.querySelectorAll("#bwlist [data-bwid]")].map(x => x.dataset.bwid); if (!ids.length) return;
    let i = ids.indexOf(BW.cur);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const step = BW.view === "grid" && !inQ ? Math.max(1, Math.round(d.querySelector("#bwlist").clientWidth / 170)) : 1;
      i = Math.max(0, Math.min(ids.length - 1, i < 0 ? 0 : i + (e.key === "ArrowDown" ? step : -step))); bwPick(ids[i], false);
      const el = d.querySelector(`#bwlist [data-bwid="${CSS.escape(ids[i])}"]`); if (el) { el.scrollIntoView({ block: "nearest" }); if (!inQ) el.focus(); } return; }
    if (e.key === " " && BW.o.multi && BW.cur) { e.preventDefault(); bwPick(BW.cur, true); return; }
    if (e.key === "Enter") { e.preventDefault(); if (!BW.o.multi && BW.cur) bwEnd(bwPicked()); else if (BW.o.multi && BW.sel.size) bwEnd(bwPicked()); else if (BW.o.multi && BW.cur) { BW.sel.add(BW.cur); bwEnd(bwPicked()); } }
  });
}

// ---------------------------------------------------------------- a picture to place
// The pictures Piquet holds for its stories (and any the page offers, extra), or one from this device. Resolves to
// { url: a data: URI no wider than max, ar, credit, source, item } or null; a held picture's credit comes with it.
function bwShrink(src, max = 2400) {
  return new Promise((ok, no) => { const img = new Image(); img.onload = () => { const k = Math.min(1, max / Math.max(img.width, img.height)), c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k)); c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    ok({ url: c.toDataURL("image/jpeg", .86), ar: c.width / c.height }); }; img.onerror = () => no(new Error("That picture could not be read")); img.src = src; });
}
function bwFile(credit = false) {
  return new Promise(ok => { const inp = document.createElement("input"); inp.type = "file"; inp.accept = "image/jpeg,image/png,image/webp,image/svg+xml";
    inp.onchange = () => { const f = inp.files && inp.files[0]; if (!f) return ok(null); picFromFile(f, credit).then(ok); };
    inp.click(); });
}
// A picture file from this computer (PNG, JPEG, WebP or SVG, 20 MB at most before it is made smaller), drawn no larger
// than 2,400 pixels across; with credit, its credit asked for before it goes in.
async function picFromFile(f, credit = false) {
  if (!/^image\/(jpeg|png|webp|svg\+xml)$/.test(f.type || "")) { toast("Only a PNG, JPEG, WebP or SVG picture can go in"); return null; }
  if (f.size > 20e6) { toast("That picture is too big"); return null; }
  const u = URL.createObjectURL(f);
  try { const r = await bwShrink(u); return Object.assign(r, { credit: credit ? await picCredit() : "", source: f.name, upload: true }); }
  catch (e) { toast(e.message); return null; } finally { URL.revokeObjectURL(u); }
}
function picCredit(def = "") {
  return new Promise(ok => { const dlg = cardPop("Credit", `<label class="small lw">Who made this picture<input id="piccr" value="${esc(def)}" maxlength="120" autocomplete="off"></label>
    <div class="row"><span class="spacer"></span><button type="button" class="primary" id="piccrok">Use</button></div>`, "piccrdlg"), i = dlg.querySelector("#piccr");
    let done = false; const end = () => { if (done) return; done = true; if (dlg.open) dlg.close(); ok(i.value.trim()); };
    dlg.querySelector("#piccrok").onclick = end; i.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); end(); } }; dlg.addEventListener("close", end, { once: true }); i.focus(); });
}
// The Library beside the stories' pictures: saved maps (by their saved picture) and graphics (drawn here), each credited.
async function picLibItems() {
  const [maps, gfx] = await Promise.all(["maps", "graphics"].map(k => api(`/api/browse?kind=${k}`).then(r => r.items || []).catch(() => [])));
  return [...maps.filter(x => x.thumb).map(x => Object.assign(x, { tags: Object.assign({}, x.tags, { Where: "Maps" }), data: Object.assign({}, x.data, { libk: "maps" }) })),
    ...gfx.map(x => Object.assign(x, { tags: Object.assign({}, x.tags, { Where: "Graphics" }), data: Object.assign({}, x.data, { libk: "graphics" }) }))];
}
async function picLibUse(x) {
  if (x.data.libk === "maps") { const b = await fetch(x.thumb).then(r => { if (!r.ok) throw new Error("That map has no picture yet"); return r.blob(); }), u = URL.createObjectURL(b);
    try { return Object.assign(await bwShrink(u), { credit: `Map: Piquet${x.title ? ", " + x.title : ""}`, item: x }); } finally { URL.revokeObjectURL(u); } }
  const d = await api(`/api/graphics/get?id=${encodeURIComponent(x.id)}`), r = await post("/api/graphics/render", d);
  return Object.assign(await bwShrink(await wrSvgPng(r.svg)), { credit: "Graphic: Piquet", item: x });
}
// Edit picture, shared by every mode: crop to a shape, brightness and contrast, black and white, a quarter turn.
// Resolves with the edited copy as a JPEG data URL, or null.
function picEdit(url) {
  return new Promise(ok => {
    const E = { crop: "", fx: 50, fy: 50, b: 100, c: 100, g: false, rot: 0 };
    let dlg = document.getElementById("picedlg"); if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "picedlg"; dlg.className = "wrpedlg"; dlg.setAttribute("aria-label", "Edit picture"); document.body.appendChild(dlg); }
    const src = new Image(); src.crossOrigin = "anonymous"; src.src = url; let out = null;
    const draw = () => { const cv = dlg.querySelector("canvas"); if (!cv || !src.naturalWidth) return; const o = wrPicRender(src, E, 900); cv.width = o.width; cv.height = o.height; cv.getContext("2d").drawImage(o, 0, 0); };
    dlg.innerHTML = `<div class="dlg-h"><h2>Edit picture</h2><span class="spacer"></span><button type="button" class="ghost" data-close aria-label="Close">✕</button></div>
      <div class="dlg-b wrpe"><canvas aria-label="The picture as it will be"></canvas><div class="wrpef">
        <div class="gxf"><span>Crop to</span><span class="seg">${WR_CROPS.map(([k, l]) => `<button type="button" data-pec="${k}" class="${E.crop === k ? "on" : ""}">${l}</button>`).join("")}</span></div>
        <label class="small">Across<input type="range" min="0" max="100" value="50" data-pe="fx"></label><label class="small">Up and down<input type="range" min="0" max="100" value="50" data-pe="fy"></label>
        <label class="small">Brightness<input type="range" min="50" max="150" value="100" data-pe="b"></label><label class="small">Contrast<input type="range" min="50" max="150" value="100" data-pe="c"></label>
        <label class="small"><input type="checkbox" data-peg> Black and white</label><button type="button" class="small" data-perot>Turn a quarter</button></div></div>
      <div class="dlg-f"><button type="button" data-close>Cancel</button><button type="button" class="primary" data-peuse>Use</button></div>`;
    dlg.onclick = e => { if (e.target === dlg || e.target.closest("[data-close]")) { dlg.close(); return; }
      const c = e.target.closest("[data-pec]"); if (c) { E.crop = c.dataset.pec; dlg.querySelectorAll("[data-pec]").forEach(x => x.classList.toggle("on", x === c)); draw(); return; }
      if (e.target.closest("[data-perot]")) { E.rot = (E.rot + 90) % 360; draw(); return; }
      if (e.target.closest("[data-peuse]")) { try { out = wrPicRender(src, E, 2000).toDataURL("image/jpeg", .9); } catch (_) { toast("That picture cannot be edited here"); } dlg.close(); } };
    dlg.oninput = e => { const t = e.target; if (t.dataset.pe) E[t.dataset.pe] = +t.value; if (t.matches("[data-peg]")) E.g = t.checked; draw(); };
    dlg.onclose = () => ok(out);
    src.onload = draw; src.onerror = () => toast("That picture could not be opened for editing");
    dlg.showModal(); draw(); });
}
async function pickPicture(o = {}) {
  const pick = await browse({ title: o.title || "Pictures", action: "Place", view: "grid", upload: "Upload from this device", group: "Where",
    items: async () => [...(o.extra || []), ...(await api("/api/browse?kind=pictures")).items.map(x => Object.assign(x, { tags: Object.assign({ Where: "Stories now" }, x.tags) })),
      ...(o.lib ? await picLibItems() : [])] });
  if (!pick || !pick.length) return null;
  if (pick[0].upload) return o.rawUpload ? { upload: true } : bwFile(!!o.lib);
  const x = pick[0];
  if (o.keep && o.keep(x)) return { item: x };
  if (x.data && x.data.libk) { try { return await picLibUse(x); } catch (e) { toast(e.message); return null; } }
  try { const r = await bwShrink(x.preview || x.thumb); return Object.assign(r, { credit: (x.data || {}).credit || "", source: (x.data || {}).u || "", item: x }); }
  catch (e) { toast(e.message); return null; }
}
