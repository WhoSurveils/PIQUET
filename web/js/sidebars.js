/* ================= The side bar: pop-outs and map cards kept at the right edge =================
   Right bar on a pop-out or a map card sends it to the bar (one bar, on the right; the left one was taken out), to keep what is being followed in view beside
   the page: pop-outs (a country, theater, command or event, with all their pages) and cards (a mark tapped on a map,
   as it was). A bar lists them one under another; Link all links its pop-outs for Compare, × takes one out, Remove all
   empties it, and the tab on its edge (Right bar; Hide while open) folds the bar into the edge or brings it back. Kept on this device. */
const SB = { cards: [], col: { R: true }, save: 0 };
const SB_SIDE = { R: "Right bar" };
function sbStore() { clearTimeout(SB.save); SB.save = setTimeout(() => { try { localStorage.setItem("piquet.sbar", JSON.stringify({ cards: SB.cards, col: SB.col, w: SB.w })); } catch (_) {} }, 200); }
const sbWide = () => matchMedia("(min-width: 1000px)").matches;
function sbRoot(side) {
  let el = document.getElementById("sbar" + side);
  if (!el) {
    el = document.createElement("aside"); el.id = "sbar" + side; el.className = `sbar sbar${side}`; el.setAttribute("aria-label", SB_SIDE[side]);
    el.innerHTML = `<button type="button" class="sbtog" data-sbtog="${side}" aria-label="Tuck away or bring back the ${SB_SIDE[side].toLowerCase()}"></button>
      <div class="sbin"><header class="sbh"></header><div class="sbbody"></div></div><div class="sbgrip" data-side="${side}" title="Drag to make the bar wider or narrower"></div>`;
    document.body.appendChild(el);
    el.addEventListener("click", sbClick);
  }
  return el;
}
const sbSig = c => `${c.fold ? 1 : 0}|${c.bar}|${c.kind || ""}|${c.tz || ""}`;
// A widget's or card's body: a clock ticks in its zone, a note is written into, anything else as it was sent.
function sbBody(c) {
  if (c.kind === "clock") return `<div class="sbclock" data-tzc="${esc(c.tz)}"><b></b><span class="muted small">${esc(c.tz)}</span></div>`;
  if (c.kind === "note") return `<textarea class="sbnote" data-sbnote="${esc(c.id)}" placeholder="Note" aria-label="Note">${esc(c.text || "")}</textarea>`;
  return c.html || "";
}
const sbPops = side => POP.list.filter(p => p.bar === side);
const sbCards = side => SB.cards.filter(c => c.bar === side);
function sbDraw() {
  const gone = document.getElementById("sbarL"); if (gone) gone.remove(); document.body.classList.remove("sbL");
  for (const side of ["R"]) {
    const el = sbRoot(side), pops = sbPops(side), cards = sbCards(side), n_ = pops.length + cards.length, col = SB.col[side];
    el.hidden = false; el.classList.toggle("col", col);
    el.querySelector(".sbtog").innerHTML = `<span>${col ? SB_SIDE[side] : "Hide"}</span>${col && n_ ? `<b>${n_}</b>` : ""}`;
    el.querySelector(".sbtog").title = col ? `Open the ${SB_SIDE[side].toLowerCase()}` : `Fold the ${SB_SIDE[side].toLowerCase()}`;
    const linked = pops.filter(p => p.linked).length, allLinked = POP.list.filter(p => p.linked).length;
    el.querySelector(".sbh").innerHTML = `<b>${SB_SIDE[side]}</b><span class="muted small">${n_}</span><span class="spacer"></span>
      ${pops.length ? `<button type="button" class="small${linked === pops.length ? " on" : ""}" data-sblink="${side}" aria-pressed="${linked === pops.length}">Link all</button>` : ""}
      ${allLinked >= 2 ? `<button type="button" class="small primary" data-sbcmp>Compare ${allLinked}</button>` : ""}
      <select class="small" data-sbadd="${side}" aria-label="Add to the ${SB_SIDE[side].toLowerCase()}"><option value="">Add…</option><option value="clock">Clock</option><option value="note">Note</option></select>
      <button type="button" class="small ghost" data-sbclear="${side}">Remove all</button>`;
    const body = el.querySelector(".sbbody");
    // Pop-outs keep their own window element, moved in here; cards are drawn as they were.
    const want = [...pops.map(p => popEl(p)).filter(Boolean)];
    want.forEach(w => { if (w.parentElement !== body) body.appendChild(w); });
    body.querySelectorAll(".sbcard").forEach(c => { if (!cards.some(x => x.id === c.dataset.sbc)) c.remove(); });
    for (const c of cards) {
      const was = body.querySelector(`[data-sbc="${c.id}"]`);
      if (was && was.dataset.v === sbSig(c)) continue;
      const html = `<section class="sbcard${c.fold ? " fold" : ""}" data-sbc="${esc(c.id)}" data-v="${esc(sbSig(c))}"><header class="sbch"><b>${c.title}</b><span class="spacer"></span>
        <button type="button" class="ghost small" data-sbfold="${esc(c.id)}" aria-label="${c.fold ? "Open" : "Fold"}">${c.fold ? "▸" : "▾"}</button><button type="button" class="ghost small" data-sbx="${esc(c.id)}" aria-label="Take out">✕</button></header>
        <div class="sbcb"${c.h ? ` style="height:${c.h}px"` : ""}>${sbBody(c)}</div></section>`;
      if (was) was.outerHTML = html; else body.insertAdjacentHTML("beforeend", html);
    }
    body.querySelectorAll(".sbcb").forEach(b => { if (b.sbRo || !window.ResizeObserver) return; b.sbRo = new ResizeObserver(() => { const id = b.closest(".sbcard").dataset.sbc, c = SB.cards.find(x => x.id === id);
      if (c && b.offsetHeight > 30 && Math.abs(b.offsetHeight - (c.h || 0)) > 4 && b.style.height) { c.h = Math.round(b.offsetHeight); sbStore(); } }); b.sbRo.observe(b); });
    // Wide screens make room for an open bar; narrower ones lay it over the page.
    document.body.classList.toggle("sb" + side, !!n_ && !col && sbWide());
  }
}
addEventListener("resize", () => { sbDraw(); });
function sbClick(e) {
  const t = e.target.closest("button"); if (!t) return;
  const D = t.dataset;
  if (D.sbtog) { SB.col[D.sbtog] = !SB.col[D.sbtog]; sbStore(); sbDraw(); return; }
  if (D.sblink) { const ps = sbPops(D.sblink), on = !ps.every(p => p.linked); ps.forEach(p => { p.linked = on; popDraw(p); }); popDock(); popStore(); sbDraw(); return; }
  if (D.sbcmp) { popCompare(); return; }
  if (D.sbclear) {
    if (!confirm(`Take everything out of the ${SB_SIDE[D.sbclear].toLowerCase()}?`)) return;
    sbPops(D.sbclear).forEach(p => { POP.list = POP.list.filter(x => x !== p); delete POP.data[p.id]; const w = popEl(p); if (w) w.remove(); });
    SB.cards = SB.cards.filter(c => c.bar !== D.sbclear); popDock(); popStore(); sbStore(); sbDraw(); return;
  }
  if (D.sbx) { SB.cards = SB.cards.filter(c => c.id !== D.sbx); sbStore(); sbDraw(); return; }
  if (D.sbfold) { const c = SB.cards.find(x => x.id === D.sbfold); if (c) c.fold = !c.fold; sbStore(); sbDraw(); return; }
}
// A pop-out to a bar, or back out to float over the page.
function sbPop(p, side) {
  if (side) side = "R";
  p.bar = side || null; p.min = false; if (side) SB.col[side] = false;
  const el = popEl(p);
  if (!side && el) { popRoot().appendChild(el); if (popPhone()) Object.assign(el.style, { left: "", top: "" }); }
  popDraw(p); popDock(); popStore(); sbDraw();
}
// A map card to a bar: a country's card becomes its pop-out (all its pages, and it can be linked); a mark's card is kept as it was.
function sbFromCard(card, side) {
  side = "R"; SB.col[side] = false;
  const pop = card.querySelector("[data-pop]");
  if (pop && card.dataset.kind === "country") { const [kind, key, title] = pop.dataset.pop.split("|"); popOut(kind, key, title, side); }
  else {
    const title = card.querySelector(".mzch b").innerHTML, body = card.querySelector(".mzcb").cloneNode(true);
    body.querySelectorAll(".mzpick, [data-mzfit], [data-mzq]").forEach(x => x.remove());
    SB.cards.push({ id: "sc" + Date.now().toString(36), bar: side, title, html: body.innerHTML });
    sbStore(); sbDraw();
  }
  toast(`Sent to the ${SB_SIDE[side].toLowerCase()}`);
}
// Map cards move: drag the title bar anywhere on the screen.
document.addEventListener("pointerdown", e => {
  const h = e.target.closest(".mzcard .mzch"); if (!h || e.target.closest("button")) return;
  const card = h.closest(".mzcard"), r = card.getBoundingClientRect();
  card.classList.add("moved"); Object.assign(card.style, { position: "fixed", left: r.left + "px", top: r.top + "px", bottom: "auto", width: r.width + "px", zIndex: 60 });
  const dx = e.clientX - r.left, dy = e.clientY - r.top, id = e.pointerId;
  h.setPointerCapture(id); e.preventDefault();
  const mv = ev => { if (ev.pointerId !== id) return; card.style.left = Math.max(0, Math.min(innerWidth - 80, ev.clientX - dx)) + "px"; card.style.top = Math.max(0, Math.min(innerHeight - 30, ev.clientY - dy)) + "px"; };
  const up = ev => { if (ev.pointerId !== id) return; h.removeEventListener("pointermove", mv); h.removeEventListener("pointerup", up); };
  h.addEventListener("pointermove", mv); h.addEventListener("pointerup", up);
});
document.addEventListener("click", e => { const b = e.target.closest(".mzcard [data-mzbar]"); if (!b) return; e.preventDefault(); e.stopPropagation(); sbFromCard(b.closest(".mzcard"), b.dataset.mzbar); }, true);
// What was in the bars last time, back again.
(() => { try { const s = JSON.parse(localStorage.getItem("piquet.sbar") || "{}"); SB.cards = (Array.isArray(s.cards) ? s.cards : []).map(c => ({ ...c, bar: "R" })); SB.col = { R: !(s.col && (s.col.R === false || s.col.L === false)) }; if (s.w) { SB.w = s.w; document.documentElement.style.setProperty("--sbw", s.w + "px"); } } catch (_) {} setTimeout(sbDraw, 0); })();

// Add… a widget: a clock for a country (its own time zone) or a note.
document.addEventListener("change", async e => {
  const s = e.target.closest("[data-sbadd]"); if (!s || !s.value) return;
  const side = "R", what = s.value; s.value = "";
  if (what === "note") { SB.cards.push({ id: "sc" + Date.now().toString(36), bar: side, kind: "note", title: "Note", text: "" }); sbStore(); sbDraw(); return; }
  let zones; try { zones = (await api("/api/timezones")).zones; } catch (err) { toast(err.message); return; }
  const q = prompt(`Clock for which country or city? (e.g. Ukraine, Taiwan, Tokyo)`); if (!q) return;
  const k = q.trim().toLowerCase(), z = zones.find(x => x.name.toLowerCase() === k) || zones.find(x => x.tz.toLowerCase().includes(k.replace(/\s+/g, "_"))) || zones.find(x => x.name.toLowerCase().startsWith(k));
  if (!z) { toast(`No time zone found for ${q}`); return; }
  SB.cards.push({ id: "sc" + Date.now().toString(36), bar: side, kind: "clock", title: `${esc(z.name)}`, tz: z.tz }); sbStore(); sbDraw(); tzTick();
});
document.addEventListener("input", e => { const t = e.target.closest("[data-sbnote]"); if (!t) return; const c = SB.cards.find(x => x.id === t.dataset.sbnote); if (c) { c.text = t.value.slice(0, 5000); sbStore(); } });
// Send something to a bar from anywhere: data-sbsend="L|R" with data-sbt (title) and data-sbh (what it says) or data-sbu (its link).
document.addEventListener("click", e => {
  const b = e.target.closest("[data-sbsend]"); if (!b) return; e.preventDefault(); e.stopPropagation();
  const side = "R", u = b.dataset.sbu || "", t = b.dataset.sbt || "Item", h = b.dataset.sbh || ""; SB.col[side] = false;
  if (b.dataset.sbpop) { const [kind, key, title] = b.dataset.sbpop.split("|"); popOut(kind, key, title, side); toast(`Sent to the ${SB_SIDE[side].toLowerCase()}`); return; }
  const link = u ? (u.startsWith("#") ? `<a href="${esc(u)}">Open</a>` : `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">Read ↗</a>`) : "";
  SB.cards.push({ id: "sc" + Date.now().toString(36), bar: side, title: esc(t), html: `${h ? `<div class="small">${esc(h)}</div>` : ""}${link ? `<div class="small">${link}</div>` : ""}` });
  sbStore(); sbDraw(); toast(`Sent to the ${SB_SIDE[side].toLowerCase()}`);
}, true);
const sbBtns = (attrs) => `<span class="sbsend"><button type="button" class="ghost small" data-sbsend="R" ${attrs} title="Send to the right bar">Right bar</button></span>`;
// A bar is made wider or narrower by dragging its inner edge.
document.addEventListener("pointerdown", e => {
  const g = e.target.closest(".sbgrip"); if (!g) return; e.preventDefault();
  const side = g.dataset.side, id = e.pointerId; g.setPointerCapture(id);
  const mv = ev => { const w = innerWidth - ev.clientX; SB.w = Math.max(240, Math.min(innerWidth * .6, w)); document.documentElement.style.setProperty("--sbw", SB.w + "px"); };
  const up = () => { g.removeEventListener("pointermove", mv); g.removeEventListener("pointerup", up); sbStore(); };
  g.addEventListener("pointermove", mv); g.addEventListener("pointerup", up);
});
