/* ================= The Display =================
   (2026-12-06, in place of the brief's paper page): a screen on a wall. The newest brief as slides made for the
   screen, each moving on after so many seconds (set per kiosk link on Devices; #briefshow=30 for 30 seconds
   elsewhere): the cover (its bottom line and how many at each precedence), its stories as whole cards (headline, one
   line, where, outlets, posted), then the CIP map, the War Room's theaters, the dates ahead and danger near you. A new
   Flash takes the screen for one slide. Along the bottom, a crawl of the headlines at Priority and above, newest at its
   tail; a tap pauses it. Each device lays the slides out at its own screen size (Devices, Screens) and scales them to
   fit, so the type suits the screen; a slide never cuts a story. A kiosk link or a device locked to it fills the screen.
   Anywhere else it sits in the page like any other, with Full screen in its head; Exit full screen or Esc comes back. */
const BS = { id: "", secs: 20, cyc: 0, poll: 0, clock: 0, paused: false, seen: new Set(), heads: [], anim: null, wA: 0, swap: 0,
  d: null, pend: null, at: 0, slides: [], flash: [], live: 0, ok: 0, first: true };
const BS_GAP = 48, BS_MAX = 80;
const BS_LV = { FLASH: "Flash", IMMEDIATE: "Immediate", PRIORITY: "Priority", ROUTINE: "Routine" };
// Seconds a slide: #briefshow=30, else the display's own program, else its kiosk link's, else the program every display starts with.
function bsSecs() {
  const k = typeof ACC !== "undefined" && ACC && ACC.kiosk && ACC.kiosk.secs, h = +(location.hash.split("=")[1] || 0), P = BS.prog;
  return Math.max(5, Math.min(600, h || (P && P.own ? P.secs : 0) || k || (P && P.secs) || 20));
}
// This device's screen size (Devices, Screens), else a typical one for the window it is in.
function bsScreen() {
  if (BS.preview) return { w: innerWidth, h: innerHeight };     // the Display tab's preview: its frame is that display's size
  const s = typeof ACC !== "undefined" && ACC && ACC.screen;
  if (s && s.w && s.h) return { w: s.w, h: s.h };
  const w = innerWidth, h = innerHeight;
  return w < 700 ? { w: 390, h: 844 } : w < 1300 ? { w: 1180, h: 820 } : w < 1700 ? { w: 1440, h: 900 } : { w: 1920, h: 1080 };
}
async function loadBriefShow() {
  const box = $("#v-briefshow");
  // #briefshow=dash: the dashboard (displays.js); #briefshow=dev:<id>: a preview of that display, for the dashboard.
  const hv = decodeURIComponent(location.hash.split("=").slice(1).join("=") || "");
  bsStop(true);
  if (hv === "dash" && typeof dpDash === "function") return dpDash();
  BS.preview = hv.startsWith("dev:"); BS.dev = BS.preview ? hv.slice(4) : ""; BS.prog = null; BS.pv = null; BS.briefs = {};
  const locked = !!(typeof ACC !== "undefined" && ACC && (ACC.kiosk || ACC.lock === "briefshow")) || BS.preview;
  BS.locked = locked;
  document.body.classList.toggle("bsfull", locked);
  const S = bsScreen(), u = Math.min(S.w, S.h) / 100;
  box.innerHTML = `<div class="dsp"><div class="dspstage${S.h > S.w ? " tall" : ""}" style="width:${S.w}px;height:${S.h}px;--u:${u}px">
      <header class="dsphead"><img src="/favicon.svg" alt=""><b>PIQUET</b><span class="dspt"></span><span class="spacer"></span>
        <span class="dspstale" hidden></span><span class="dspno"></span><span class="dspclock"></span>${locked ? "" : `<button type="button" class="dsprf">Refresh</button>${typeof dpCan === "function" && dpCan() ? `<a class="button dsprf" href="#briefshow=dash">Edit</a>` : ""}<button type="button" class="dspfs">Full screen</button>`}</header>
      <main class="dspslides" aria-live="polite"></main>
      <div class="bsticker" role="marquee" aria-label="Headlines at Priority and above"><div class="bsin"><div class="bstrack"></div></div></div>
    </div></div>`;
  Object.assign(BS, { id: "", secs: bsSecs(), seen: new Set(), heads: [], paused: false, anim: null, wA: 0, d: null, pend: null, at: 0, slides: [], flash: [], first: true });
  bsFit(); addEventListener("resize", bsFit); setTimeout(bsFit, 30);
  box.querySelector(".bsticker").onclick = () => { BS.paused = !BS.paused; box.querySelector(".bsticker").classList.toggle("paused", BS.paused);
    for (const x of box.querySelector(".bsticker").getAnimations({ subtree: true })) BS.paused ? x.pause() : x.play(); };
  const rf = box.querySelector("button.dsprf"); if (rf) rf.onclick = bsRefresh;
  const fs = box.querySelector(".dspfs"); if (fs) fs.onclick = () => bsFull(!document.body.classList.contains("bsfull"));
  bsTime(); BS.clock = setInterval(bsTime, 15000);
  await bsPoll();
  BS.poll = setInterval(bsPoll, 60000);
  // A change made on the Display tab reaches the screen within a few seconds.
  BS.vpoll = setInterval(async () => { if (document.hidden) return; try { const r = await api(`/api/display/v${BS.preview ? `?dev=${encodeURIComponent(BS.dev)}` : ""}`); if (r.v !== BS.pv) bsPoll(); } catch (_) {} }, 5000);
  bsTick(true);
}
// The next slide after the one on screen has had its seconds (its rotation item's own, else the display's).
function bsTick(first) {
  clearTimeout(BS.cyc);
  if (!first) bsNext();
  const s = BS.slides[BS.at], secs = (s && +s.dataset.secs) || BS.secs;
  BS.cyc = setTimeout(() => bsTick(false), Math.max(5, secs) * 1000);
}
addEventListener("message", e => { if (e.origin !== location.origin || !e.data || e.data.bs !== "step") return; bsShow(BS.at + (+e.data.by || 1)); bsTick(true); });
// Refresh: the newest brief now, on the cover, without waiting for the slides to come round.
async function bsRefresh() {
  const was = BS.id; BS.id = ""; await bsPoll();
  if (BS.pend) { BS.d = BS.pend; BS.pend = null; bsBuild(); bsShow(0); }
  else if (BS.id === was) { bsBuild(); bsShow(0); }
  if (typeof toast === "function") toast(BS.d && BS.d.title ? `Showing ${BS.d.title}` : "No brief yet");
}
// Full screen on a device not locked to the Display: its head's button says Exit full screen then, and Esc comes back too.
function bsFull(on) {
  if (BS.locked) return;
  document.body.classList.toggle("bsfull", on);
  const b = $(".dspfs"); if (b) b.textContent = on ? "Exit full screen" : "Full screen";
  try { if (on && document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(() => {}); else if (!on && document.fullscreenElement) document.exitFullscreen().catch(() => {}); } catch (_) {}
  setTimeout(bsFit, 30);
}
addEventListener("keydown", e => { if (e.key === "Escape" && document.body.classList.contains("bsfull") && !BS.locked) bsFull(false); });
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && document.body.classList.contains("bsfull") && !BS.locked) bsFull(false); });
function bsStop(keepBody) {
  clearInterval(BS.poll); clearInterval(BS.vpoll); clearTimeout(BS.cyc); clearInterval(BS.clock); clearTimeout(BS.swap);
  removeEventListener("resize", bsFit);
  if (BS.anim) { BS.anim.cancel(); BS.anim = null; }
  if (!keepBody) { document.body.classList.remove("bsfull"); try { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); } catch (_) {} }
}
addEventListener("hashchange", () => { if (!location.hash.startsWith("#briefshow")) bsStop(); });
// The stage at its own size, scaled to the space it has (the page, or the whole screen) and centred.
function bsFit() {
  const st = $(".dspstage"), sp = st && st.parentElement; if (!st || !sp.clientWidth) return;
  const k = Math.min(sp.clientWidth / st.offsetWidth, sp.clientHeight / st.offsetHeight);
  st.style.transform = `translate(-50%, -50%) scale(${k})`;
}
function bsTime() {
  const c = $(".dspclock"); if (c) c.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const s = $(".dspstale"); if (s) { const old = BS.ok && Date.now() - BS.ok > 3 * 60000; s.hidden = !old; if (old) s.textContent = `Last updated ${new Date(BS.ok).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`; }
}

async function bsPoll() {
  let d; try { d = await api(`/api/display/show?have=${encodeURIComponent(BS.id)}${BS.preview ? `&dev=${encodeURIComponent(BS.dev)}` : ""}`); } catch (_) { bsTime(); return; }
  BS.ok = Date.now(); bsTime();
  BS.danger = d.danger; BS.dates = d.dates || []; BS.stack = d.stack || null;
  // The display's program: a change (from the Display tab) rebuilds the slides at once and starts again from the first.
  const P = d.program, changed = BS.pv !== null && P && P.v !== BS.pv;
  BS.prog = P; BS.pv = P ? P.v : 0; BS.secs = bsSecs();
  for (const it of P ? [...P.rotation, ...(P.takeover ? [P.takeover] : [])] : []) {
    if (it.kind === "brief" && it.ref && !BS.briefs[it.ref]) { try { BS.briefs[it.ref] = (await api(`/api/display/item?i=${encodeURIComponent(it.id)}`)).brief; } catch (_) {} }
  }
  const tk = $(".bsticker"); if (tk) tk.hidden = !!(P && !P.crawl.on);
  if (changed) { BS.heads = []; BS.seen = new Set(); if (BS.anim) { BS.anim.cancel(); BS.anim = null; } }
  if (d.brief) { BS.id = d.id; if (!BS.d || BS.d.empty || changed) { BS.d = d.brief; bsBuild(); bsShow(0); if (changed) bsTick(true); } else BS.pend = d.brief; }
  else if (changed && BS.d) { bsBuild(); bsShow(0); bsTick(true); }
  else if (!BS.d && !d.id) { BS.d = { empty: true, title: "No brief yet", stories: [], summary: [], levels: {}, war: [] }; bsBuild(); bsShow(0); }
  // A new Flash takes the screen once (none on the first look: those were there before the screen came on).
  const fl = (d.heads || []).filter(h => h.level === "FLASH" && !BS.seen.has(h.id));
  if (!BS.first) BS.flash.push(...fl.filter(h => (h.ts || 0) > Date.now() / 1000 - 3600));
  BS.first = false;
  bsHeads(d.heads || []);
}

// ---- slides
const bsWhen = t => t ? new Date(t * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
const bsStory = s => `<article class="dspst lv-${esc(s.level)}"><div class="dspm"><b class="dsplv">${esc(BS_LV[s.level] || s.level)}</b>${esc(s.where || s.region || "")}</div>
  <h3>${esc(s.headline)}</h3>${s.line ? `<p>${esc(s.line)}</p>` : ""}<div class="dspm">${n(s.outlets)} outlet${s.outlets === 1 ? "" : "s"}${s.source ? ` · ${esc(s.source)}` : ""} · ${esc(bsWhen(s.posted))}</div></article>`;
function bsSlide(title, body, cls = "") { return `<section class="dslide ${cls}"><h2>${title}</h2><div class="dspbody">${body}</div></section>`; }
// Every slide made again: each item of the display's rotation in turn (or only what was sent with Show now). A brief is
// its own slides, whole cards only, a card that does not fit starting the next slide; anything else is a slide drawn
// when it comes on screen (displays.js), one for each PROSE page.
function bsBuild() {
  const box = $(".dspslides"); if (!box) return;
  box.innerHTML = "";
  const P = BS.prog || { rotation: [{ kind: "brief", ref: "" }], sections: {}, takeover: null };
  for (const it of P.takeover ? [P.takeover] : P.rotation) {
    const before = box.children.length;
    if (it.kind === "brief") bsBriefSlides(box, it.ref ? BS.briefs[it.ref] : BS.d, P.sections || {});
    else { const pages = it.kind === "prose" ? it.pages.length : 1;
      for (let i = 0; i < pages; i++) box.insertAdjacentHTML("beforeend", `<section class="dslide dpitem" data-item="${esc(it.id)}" data-page="${i}"><h2>${esc(it.title)}${pages > 1 ? ` <small>${i + 1} of ${pages}</small>` : ""}</h2><div class="dspbody"></div></section>`); }
    if (it.secs) [...box.children].slice(before).forEach(x => { x.dataset.secs = it.secs; });
  }
  if (!box.children.length) box.innerHTML = bsSlide("Nothing to show", `<p class="dspquiet">Pick what this display shows on the Display tab.</p>`, "dsplist");
  BS.slides = [...box.children];
}
function bsBriefSlides(box, D, S) {
  if (!D) return;
  const on = k => S[k] !== false;
  const L = D.levels || {};
  if (on("cover")) box.insertAdjacentHTML("beforeend", `<section class="dslide dspcover"><div class="dspkick">${esc(D.dtg || "")}${D.window ? ` · ${esc(D.window)}` : ""}</div><h1>${esc(D.title || "")}</h1>
    <div class="dsptiles">${["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].map(k => `<div class="lv-${k}"><b>${n(L[k] || 0)}</b><span>${BS_LV[k]}</span></div>`).join("")}</div>
    ${(D.summary || []).length ? `<div class="dspbluf"><span>Bottom line</span>${D.summary.map(x => `<p>${esc(x)}</p>`).join("")}</div>` : ""}
    ${(D.warn || []).map(w => `<p class="dspwarn">${esc(w)}</p>`).join("")}</section>`);
  const pack = (title, cards, cls) => {
    let i = 0, no = 0; const out = [];
    while (i < cards.length) {
      no++; box.insertAdjacentHTML("beforeend", bsSlide(title, "", cls + " dspmeasure"));
      const sl = box.lastElementChild, body = sl.querySelector(".dspbody"); let k = 0;
      while (i < cards.length) { body.insertAdjacentHTML("beforeend", cards[i]); if (k && body.scrollHeight > body.clientHeight + 1) { body.lastElementChild.remove(); break; } i++; k++; }
      out.push(sl);
    }
    out.forEach((sl, j) => { sl.classList.remove("dspmeasure"); if (out.length > 1) sl.querySelector("h2").insertAdjacentHTML("beforeend", ` <small>${j + 1} of ${out.length}</small>`); });
  };
  if (on("stories")) pack("Top stories", (D.stories || []).map(bsStory), "dspgrid");
  if (on("cip") && D.cip) box.insertAdjacentHTML("beforeend", bsSlide(`S2 CIP <small>last ${n(D.cip.hours || 24)} h</small>`,
    `<div class="dspmap" data-still>${D.cip.svg || ""}</div><div class="dspfig">${[["Incidents", D.cip.incidents], ["Hazards", D.cip.hazards], ["Killed", D.cip.killed], ["Wounded", D.cip.wounded]]
      .map(([l, v]) => `<div><b>${n(v || 0)}</b><span>${l}</span></div>`).join("")}</div>`, "dspcip"));
  if (on("war") && (D.war || []).length) pack("War Room", D.war.map(t => `<article class="dspst lv-${esc(t.level)}"><div class="dspm"><b class="dsplv">${esc(BS_LV[t.level] || t.level)}</b>${n(t.events)} events · ${n(t.outlets)} outlets</div>
    <h3>${esc(t.name)}</h3>${t.figures.length ? `<div class="dspfx">${t.figures.map(f => `<span>${esc(f)}</span>`).join("")}</div>` : ""}${t.lead ? `<p>${esc(t.lead)}</p>` : ""}</article>`), "dspgrid");
  if (on("dates") && (BS.dates || []).length) pack("Dates ahead", BS.dates.map(x => `<div class="dspdate"><b>${x.days === 0 ? "Today" : x.days === 1 ? "Tomorrow" : esc(x.day || "")}</b><span>${esc(x.name)}${x.about ? `<small>${esc(x.about)}</small>` : ""}</span></div>`), "dsplist");
  if (on("stack") && BS.stack && typeof swSlideHtml === "function") box.insertAdjacentHTML("beforeend", bsSlide("Stack Watch", swSlideHtml(BS.stack), "dspstack"));
  const G = BS.danger;
  if (on("danger") && G && G.set) {
    const where = `${G.place ? esc(G.place) : "your area"}${G.km ? `, ${n(G.km)} km` : ""}`;
    if ((G.items || []).length) pack(`Danger near you <small>${where}</small>`, G.items.map(x => `<div class="dspdate"><b>${x.km != null ? `${n(Math.round(x.km))} km` : ""}</b><span>${esc(x.title)}<small>${esc(x.kind || "")} · ${esc(bsWhen(x.ts))}</small></span></div>`), "dsplist");
    else box.insertAdjacentHTML("beforeend", bsSlide(`Danger near you <small>${where}</small>`, `<p class="dspquiet">Nothing in the last day.</p>`, "dsplist"));
  }
}
function bsShow(i) {
  if (!BS.slides.length) return;
  BS.at = (i + BS.slides.length) % BS.slides.length;
  BS.slides.forEach((s, j) => s.classList.toggle("on", j === BS.at));
  const cur = BS.slides[BS.at]; if (cur && cur.classList.contains("dpitem") && typeof dpFill === "function") dpFill(cur);
  const no = $(".dspno"); if (no) no.textContent = `${BS.at + 1} / ${BS.slides.length}`;
  const t = $(".dspt"); if (t && BS.d) t.textContent = BS.d.title || "";
}
// The next slide; a new Flash first; a new brief goes in when the cycle comes back round to the cover.
function bsNext() {
  if (document.hidden) return;
  const box = $(".dspslides"); if (!box) return;
  box.querySelectorAll(".dspflash").forEach(x => x.remove());
  if (BS.flash.length) {
    const h = BS.flash.shift();
    box.insertAdjacentHTML("beforeend", `<section class="dslide dspflash on"><div class="dspkick">Flash · ${esc(bsWhen(h.ts))}</div><h1>${esc(h.headline)}</h1>${h.source ? `<p>${esc(h.source)}</p>` : ""}</section>`);
    BS.slides.forEach(s => s.classList.remove("on")); return;
  }
  if (BS.pend && BS.at === BS.slides.length - 1) { BS.d = BS.pend; BS.pend = null; bsBuild(); return bsShow(0); }
  bsShow(BS.at + 1);
}

// ---- the crawl
// New headlines join the crawl's tail, newest last in each batch, so they trail in after what is showing.
function bsHeads(hs) {
  const lv = BS.prog && BS.prog.crawl ? BS.prog.crawl.levels : null;
  const fresh = hs.filter(h => !BS.seen.has(h.id) && (!lv || lv.includes(h.level))).reverse();
  fresh.forEach(h => BS.seen.add(h.id));
  if (fresh.length || !BS.anim) { BS.heads.push(...fresh); bsSwap(); }
}
const bsSpan = h => h ? `<span class="bsh lv-${esc(h.level)}"><b>${esc({ FLASH: "FLASH", IMMEDIATE: "IMMEDIATE", PRIORITY: "PRIORITY" }[h.level] || "")}</b> ${esc(h.headline)}${h.source ? ` <i>${esc(h.source)}</i>` : ""}</span>`
  : `<span class="bsh">No headlines at Priority or above in the last day.</span>`;
// The crawl is the headlines twice over, slid left by one set's width again and again, which the browser runs off the
// page's own work (no script each frame), so nothing else on the screen holds it up. It crosses the screen in 24
// seconds whatever its size. New headlines go in at a moment the seam is off screen, at the place the crawl has
// reached, so nothing jumps; the oldest past the cap leave only once they are behind the left edge.
function bsSwap() {
  clearTimeout(BS.swap);
  const tk = $(".bsticker"), tr = $(".bstrack"), wrap = $(".bsin"); if (!tk || !tr || !wrap) return;
  const W = tk.clientWidth, PX = Math.max(20, W / ((BS.prog && BS.prog.crawl && BS.prog.crawl.secs) || 24)), a = BS.anim, t = a ? a.currentTime || 0 : 0, lead = t < 0 ? -t : 0;   // lead: still coming in
  let x = a && BS.wA && t > 0 ? (t / 1000 * PX) % BS.wA : 0;
  if (a && t > 0 && x + W > BS.wA - BS_GAP) { BS.swap = setTimeout(bsSwap, ((BS.wA - x) / PX) * 1000 + 120); return; }
  if (!BS.heads.length) { if (a) a.cancel(); BS.anim = null; tr.innerHTML = bsSpan(null); return; }
  const one = BS.heads.map(bsSpan).join("");
  tr.innerHTML = one;
  const kids = [...tr.children], wid = i => kids[i].offsetWidth + BS_GAP;   // the stage's own pixels, as the crawl moves in
  let wA = 0; kids.forEach((_, i) => { wA += wid(i); });
  // Over the cap: the oldest leave once their whole width is past the left edge.
  let drop = 0, gone = 0;
  while (BS.heads.length - drop > BS_MAX && gone + wid(drop) <= x) { gone += wid(drop); drop++; }
  if (drop) { BS.heads.splice(0, drop); if (a) a.currentTime = (x - gone) / PX * 1000; return bsSwap(); }
  // A set narrower than the screen is repeated until it is wider, so the seam never shows; then the whole set twice.
  let reps = 1; while (wA * reps < W + BS_GAP) reps++;
  const setW = wA * reps; tr.innerHTML = one.repeat(reps * 2);
  BS.wA = setW;
  if (a) a.cancel();
  // The first crawl comes in from the right edge (the wrapper slides in while the loop waits), at the same pace.
  const enter = !a ? W / PX * 1000 : lead;
  if (!a) wrap.animate([{ transform: `translateX(${W}px)` }, { transform: "translateX(0)" }], { duration: enter, easing: "linear" });
  BS.anim = tr.animate([{ transform: "translateX(0)" }, { transform: `translateX(${-setW}px)` }], { duration: setW / PX * 1000, iterations: Infinity, easing: "linear", delay: enter });
  if (!enter) BS.anim.currentTime = (x % setW) / PX * 1000;
  if (BS.paused) BS.anim.pause();
}
