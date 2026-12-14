/* ================= Write a spread: crawl for connected stories, then the writer ================= */
// Started from an article (its event), a theater, a group or a command. The lead first (a theater, group or command
// picks one), then the offer to crawl, then the stories found, ticked; Start writing keeps them as the draft's sources.
const WR = { owner: "", lead: "", leads: null, name: "", head: null, items: [], off: new Set(), step: "", busy: false, draft: null, poll: 0 };
const wrDay = t => t ? new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
async function wrOpen(owner, lead) {
  Object.assign(WR, { owner: owner || "", lead: lead || "", leads: null, name: "", head: null, items: [], off: new Set(), step: lead ? "ask" : "lead", busy: false });
  if (!lead) {
    try { const o = await api(`/api/report/options?owner=${encodeURIComponent(owner)}`); WR.leads = o.leads; WR.name = o.name; }
    catch (e) { toast(e.message); return; }
  }
  wrDraw(); if (!$("#wrdlg").open) $("#wrdlg").showModal();
}
document.addEventListener("click", e => { const b = e.target.closest("[data-write]"); if (!b) return; const [o, l] = b.dataset.write.split("|"); wrOpen(o, l); });
function wrRow(x, i) {
  return `<label class="pkrow wrrow"><input type="checkbox" data-wri="${i}"${WR.off.has(i) ? "" : " checked"}><span class="pkt"><b>${esc(x.title)}</b>
    <small>${esc([x.source, x.also ? `+${x.also} outlet${x.also > 1 ? "s" : ""}` : "", wrDay(x.published), x.why].filter(Boolean).join(" · "))}</small></span>
    <span class="small ${x.text ? "ok" : "faint"}">${x.text ? "Text held" : "Headline"}</span></label>`;
}
function wrDraw() {
  const B = $("#wrb"), go = $("#wrgo"), alt = $("#wralt");
  $("#wrmsg").textContent = ""; alt.hidden = true; go.disabled = WR.busy;
  if (WR.step === "lead") {
    $("#wrh").textContent = `Write a spread: ${WR.name}`;
    B.innerHTML = `<h3>Lead story</h3>${WR.leads.length ? `<div class="mrleads">${WR.leads.map(x => `<label class="pkrow"><input type="radio" name="wrlead" data-wrlead="${esc(x.id)}"${WR.lead === x.id ? " checked" : ""}><span class="dot ${esc(x.level || "")}"></span><span class="pkt">${esc(x.headline)}<small>${esc([x.source, x.n_sources > 1 ? `${x.n_sources} outlets` : "", wrDay(x.last_seen)].filter(Boolean).join(" · "))}</small></span></label>`).join("")}</div>` : `<p class="small muted">No stories here now.</p>`}`;
    $$("#wrb [data-wrlead]").forEach(c => c.onchange = () => { WR.lead = c.dataset.wrlead; go.disabled = false; });
    go.textContent = "Next"; go.disabled = !WR.lead;
    go.onclick = () => { if (WR.lead) { WR.step = "ask"; wrDraw(); } };
    return;
  }
  if (WR.step === "ask") {
    $("#wrh").textContent = "Write a spread";
    B.innerHTML = `<p class="wrask">Crawl for connected stories?</p>`;
    go.textContent = "Crawl"; alt.hidden = false; alt.textContent = "Write from the lead alone";
    go.onclick = () => wrCrawl(); alt.onclick = () => wrStart(true);
    return;
  }
  // The stories found: the lead, then those connected, each ticked; untick to leave one out.
  const on = WR.items.length - WR.off.size, groups = {};
  WR.items.forEach((x, i) => { const g = x.why === "Web search" ? "Web search" : x.why === "Same story" ? "Same story" : x.why === "Linked by Piquet" ? "Linked by Piquet" : "Same names"; (groups[g] = groups[g] || []).push([x, i]); });
  $("#wrh").textContent = "Connected stories";
  B.innerHTML = `${WR.head ? `<div class="wrlead"><span class="small muted">Lead</span><b>${esc(WR.head.head)}</b><small class="muted">${esc([WR.head.source, wrDay(WR.head.ts)].filter(Boolean).join(" · "))}</small></div>` : ""}
    <div class="row wrbar"><span class="small muted">${on} of ${WR.items.length} ticked</span><span class="spacer"></span><button type="button" class="small ghost" data-wrall="1">All</button><button type="button" class="small ghost" data-wrall="0">None</button></div>
    <div class="wrlist">${WR.items.length ? ["Same story", "Linked by Piquet", "Same names", "Web search"].filter(g => groups[g]).map(g => `<h4>${g}</h4>${groups[g].map(([x, i]) => wrRow(x, i)).join("")}`).join("") : `<p class="small muted">Nothing connected found.</p>`}
    ${WR.busy ? `<p class="small muted">Searching the web…</p>` : ""}</div>`;
  $$("#wrb [data-wri]").forEach(c => c.onchange = () => { const i = +c.dataset.wri; if (c.checked) WR.off.delete(i); else WR.off.add(i); wrCount(); });
  $$("#wrb [data-wrall]").forEach(b => b.onclick = () => { WR.off = b.dataset.wrall === "1" ? new Set() : new Set(WR.items.map((_, i) => i)); wrDraw(); });
  go.textContent = `Start writing`; go.onclick = () => wrStart(false);
}
function wrCount() { const s = $("#wrb .wrbar .muted"); if (s) s.textContent = `${WR.items.length - WR.off.size} of ${WR.items.length} ticked`; }
// What Piquet holds comes at once; the web search goes ahead only once its data is approved.
async function wrCrawl() {
  let held;
  try { held = await api(`/api/writer/held?owner=${encodeURIComponent(WR.owner)}&lead=${encodeURIComponent(WR.lead)}`); }
  catch (e) { $("#wrmsg").textContent = e.message; return; }
  WR.head = held.lead; WR.items = held.items; WR.off = new Set(); WR.step = "pick";
  const web = await askData("writer_crawl", {}, null, "Search");
  WR.busy = web; wrDraw();
  if (!web) return;
  try { const r = await post("/api/writer/crawl", { owner: WR.owner, lead: WR.lead }); const have = new Set(WR.items.map(x => x.url));
    r.items.forEach(x => { if (!have.has(x.url)) WR.items.push(x); }); }
  catch (e) { toast(e.message); }
  WR.busy = false; if (WR.step === "pick" && $("#wrdlg").open) wrDraw();
}
// The ticked stories become the draft's sources; those without their text are read once approved.
async function wrStart(alone) {
  const picked = alone ? [] : WR.items.filter((_, i) => !WR.off.has(i));
  const need = picked.filter(x => !x.text).length + (WR.head && !WR.head.text ? 1 : alone ? 1 : 0);
  let read = false;
  if (need) read = await askData("writer_read", { n: need }, null, "Read them");
  $("#wrgo").disabled = true; $("#wrmsg").textContent = "Starting…";
  let d;
  try { d = await post("/api/writer/make", { owner: WR.owner, lead: WR.lead, sources: picked, read }); }
  catch (e) { $("#wrmsg").textContent = e.message; $("#wrgo").disabled = false; return; }
  $("#wrdlg").close(); wrWriter(d);
}
/* ---------------- the writer window ---------------- */
// Left: the reader's own article (headline, the line under it, the body), saved as it is typed. Right: Sources (the
// list, then one opened: its text and picture) and Notes. On a phone the two sides are tabs.
const WW = { tab: "Sources", open: "", src: null, side: "write", save: 0, dirty: false, found: null };
async function wrWriter(d) {
  // Typing not saved last time (a closed tab, a restart), kept on this device: offered back (edit.js).
  const kept = await edOfferKept("writer", d.id, d.updated, "this article");
  if (kept) Object.assign(d, { title: kept.title || d.title, stand: kept.stand || "", body: kept.body || "" });
  WR.draft = d; Object.assign(WW, { tab: "Sources", open: "", src: null, side: "write", dirty: !!kept, found: null });
  wrDoc(); wrSide(); wrMob(); if (!$("#wrwin").open) $("#wrwin").showModal();
  WW.ed = edReg("writer", { label: "This article", kind: "writer", id: () => WR.draft && WR.draft.id, el: () => $("#wrsaved"),
    save: force => { WW.dirty = true; return wrSave(force); }, reload: async () => wrWriter(await api(`/api/writer/get?id=${encodeURIComponent(WR.draft.id)}`)),
    snapshot: () => ({ title: ($("#wrhl") || {}).value, stand: ($("#wrst") || {}).value, body: ($("#wred") || {}).innerHTML }),
    active: () => $("#wrwin").open, stays: () => true,
    keys: [["Ctrl+B", "Bold"], ["Ctrl+I", "Italic"], ["Tab", "From the article to the sources and back"]] });
  if (kept) { WW.ed.dirty(); WW.save = setTimeout(wrSave, 900); }
  clearTimeout(WR.poll); if ((d.reading || []).length) WR.poll = setTimeout(wrPoll, 4000);
}
async function wrPoll() {
  if (!$("#wrwin").open || !WR.draft) return;
  let d; try { d = await api(`/api/writer/get?id=${encodeURIComponent(WR.draft.id)}`); } catch (_) { return; }
  const was = new Set(WR.draft.reading || []); WR.draft.sources = d.sources; WR.draft.reading = d.reading; WR.draft.notes = d.notes;
  if (WW.open && was.has(WW.open) && !(d.reading || []).includes(WW.open)) wrOpenSrc(WW.open); else if (!WW.open) wrSide();
  if ((d.reading || []).length) WR.poll = setTimeout(wrPoll, 4000);
}
const WR_TOOLS = [["b", "bold", "B"], ["i", "italic", "I"], ["h3", "formatBlock:h3", "Subhead"], ["q", "formatBlock:blockquote", "Quote"],
  ["p", "formatBlock:p", "Text"], ["ul", "insertUnorderedList", "• List"], ["ol", "insertOrderedList", "1. List"]];
function wrDoc() {
  const d = WR.draft;
  $("#wrwh").textContent = d.title;
  $("#wrdoc").innerHTML = `<textarea class="wrhl" id="wrhl" rows="1" aria-label="Headline" placeholder="Headline">${esc(d.title)}</textarea>
    <input class="wrst" id="wrst" value="${esc(d.stand || "")}" aria-label="Standfirst" placeholder="The line under it">
    <div class="wrtools" role="toolbar" aria-label="Text style">${WR_TOOLS.map(([k, c, t]) => `<button type="button" class="small ghost" data-wrc="${c}" title="${esc(t)}">${t}</button>`).join("")}<span class="spacer"></span><span class="small" id="wrsaved"></span><button type="button" class="small ghost" id="wrhist">History</button><button type="button" class="small ghost" data-edkeys>Keys</button></div>
    <div class="wred" id="wred" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Your article">${d.body || "<p><br></p>"}</div>
    <div class="wrfig" id="wrfig" hidden></div><span class="wrgrip" id="wrgrip" hidden></span>`;
  const mark = () => { WW.dirty = true; if (WW.ed) WW.ed.dirty(); clearTimeout(WW.save); WW.save = setTimeout(() => { wrNumber(); wrSave(); }, 900); };
  WW.mark = mark; WW.range = null; WW.fig = null; wrFigs();
  $("#wred").addEventListener("click", e => { const f = e.target.closest("figure"); if (f && !e.target.closest("figcaption")) wrFigBar(f); else wrFigOff(); });
  $("#wrdoc").addEventListener("scroll", () => { if (WW.fig) wrFigBar(WW.fig); });
  wrGrip();
  const grow = () => { const h = $("#wrhl"); h.style.height = "auto"; h.style.height = h.scrollHeight + "px"; };
  $("#wrhl").oninput = () => { $("#wrhl").value = $("#wrhl").value.replace(/\n/g, " "); grow(); $("#wrwh").textContent = $("#wrhl").value || d.title; mark(); };
  requestAnimationFrame(grow);
  $("#wrst").oninput = mark; $("#wred").oninput = mark;
  $$("#wrdoc [data-wrc]").forEach(b => { b.onmousedown = e => e.preventDefault(); b.onclick = () => {
    const [c, v] = b.dataset.wrc.split(":"); $("#wred").focus(); document.execCommand(c, false, v ? `<${v}>` : null); mark(); }; });
}
// Where the cursor was in the article, so a cited passage goes in there even after the source pane took the focus.
document.addEventListener("selectionchange", () => { const s = getSelection(), ed = $("#wred");
  if (ed && s.rangeCount && ed.contains(s.anchorNode)) WW.range = s.getRangeAt(0).cloneRange(); });
// Notes are numbered by where each source is first cited in the article; quotes moved or deleted renumber them.
function wrNumber() {
  const ed = $("#wred"); if (!ed) return []; const order = [];
  ed.querySelectorAll("sup[data-s]").forEach(x => { const k = x.dataset.s; if (!order.includes(k)) order.push(k); const n = order.indexOf(k) + 1; x.dataset.n = n; x.textContent = n; });
  ed.querySelectorAll("blockquote[data-s]").forEach(x => { const i = order.indexOf(x.dataset.s); if (i >= 0) x.dataset.n = i + 1; else x.removeAttribute("data-n"); });
  WW.order = order; if (WW.tab === "Notes") wrSide(); else wrTabs(); return order;
}
// Never throws: a failure shows on the save state with Retry; typing on an older copy asks what to do (edit.js).
async function wrSave(force = false) {
  if (!WR.draft || !WW.dirty || !$("#wrhl")) return; WW.dirty = false; clearTimeout(WW.save);
  const b = { id: WR.draft.id, title: $("#wrhl").value, stand: $("#wrst").value, body: $("#wred").innerHTML, v: WR.draft.v || 0, force: !!force };
  if (WW.ed) WW.ed.saving();
  try { const r = await post("/api/writer/save", b); Object.assign(WR.draft, { title: b.title.trim() || WR.draft.title, stand: b.stand, body: b.body, v: r.v, updated: r.updated }); if (WW.ed && !WW.dirty) WW.ed.saved(); }
  catch (e) { WW.dirty = true; if (WW.ed) WW.ed.failed(e); }
}
document.addEventListener("click", e => { if (e.target.closest("#wrhist") && WR.draft) edHistory("writer", WR.draft.id, WR.draft.title || "this article", async () => wrWriter(await api(`/api/writer/get?id=${encodeURIComponent(WR.draft.id)}`))); });
function wrSide() {
  const d = WR.draft, reading = new Set(d.reading || []), S = $("#wrsrc");
  wrTabs();
  if (WW.tab === "Notes") {
    const order = WW.order || wrNumber(), notes = d.notes || [], byId = Object.fromEntries(notes.map(n => [n.id, n]));
    const used = order.map(k => byId[k]).filter(Boolean), rest = notes.filter(n => !order.includes(n.id));
    S.innerHTML = notes.length ? `${used.length ? `<ol class="wrnotes">${used.map(n => `<li>${esc(n.note || n.text || "")}</li>`).join("")}</ol>` : ""}
      ${rest.length ? `<h4 class="wrnh">Cited, not in the article</h4><ul class="wrnotes">${rest.map(n => `<li>${esc(n.note || n.text || "")}</li>`).join("")}</ul>` : ""}`
      : `<p class="small muted">No notes yet.</p>`;
    return;
  }
  if (WW.open && WW.src) return wrReader();
  S.innerHTML = `<div class="row wradd"><input id="wraq" placeholder="Search held articles or paste a link" aria-label="Add a source"><button type="button" class="small" id="wrago">Add</button></div>
    ${WW.found ? `<div class="wrfound">${WW.found.length ? WW.found.map((x, i) => `<button type="button" class="wrf" data-wrf="${i}"><b>${esc(x.title)}</b><small>${esc([x.source, wrDay(x.published)].filter(Boolean).join(" · "))}</small></button>`).join("") : `<p class="small muted">Nothing held with those words.</p>`}</div>` : ""}
    <ul class="wrsl">${d.sources.map((x, i) => `<li><button type="button" class="wrsb" data-wro="${i}"><b>${esc(x.title)}</b><small>${esc([x.source, wrDay(x.published), x.why].filter(Boolean).join(" · "))}</small>
    <span class="small ${x.err ? "err" : reading.has(x.url) ? "muted" : x.text ? "ok" : "faint"}">${x.err ? esc(x.err) : reading.has(x.url) ? "Reading…" : x.text ? "Text held" : "Headline"}${x.pic ? " · Picture" : ""}</span></button>
    ${i ? `<button type="button" class="ghost small wrx" data-wrdrop="${i}" aria-label="Take off the sources">✕</button>` : ""}</li>`).join("")}</ul>`;
  $("#wrago").onclick = wrFind; $("#wraq").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); wrFind(); } };
  $$("#wrsrc [data-wro]").forEach(b => b.onclick = () => wrOpenSrc(d.sources[+b.dataset.wro].url));
  $$("#wrsrc [data-wrf]").forEach(b => b.onclick = () => wrAdd(WW.found[+b.dataset.wrf], false));
  $$("#wrsrc [data-wrdrop]").forEach(b => b.onclick = async () => { try { wrSet(await post("/api/writer/source", { id: d.id, url: d.sources[+b.dataset.wrdrop].url, drop: true })); } catch (e) { toast(e.message); } });
}
function wrTabs() {
  const d = WR.draft, n = (d.notes || []).length;
  $("#wrtabs").innerHTML = ["Sources", "Notes"].map(t => `<button type="button" data-wrtab="${t}"${WW.tab === t ? ' class="cur" aria-pressed="true"' : ""}>${t}${t === "Notes" && n ? ` ${n}` : ""}</button>`).join("");
  $$("#wrtabs [data-wrtab]").forEach(b => b.onclick = () => { WW.tab = b.dataset.wrtab; WW.open = ""; wrSide(); });
}
function wrSet(d) { Object.assign(WR.draft, { sources: d.sources, reading: d.reading }); wrSide(); clearTimeout(WR.poll); if ((d.reading || []).length) WR.poll = setTimeout(wrPoll, 4000); }
// A pasted link is added (read once approved); words search the articles Piquet holds.
async function wrFind() {
  const q = $("#wraq").value.trim(); if (!q) return;
  if (/^https?:\/\//.test(q)) return wrAdd({ url: q }, true);
  try { WW.found = (await api(`/api/writer/search?q=${encodeURIComponent(q)}`)).items; } catch (e) { toast(e.message); return; }
  wrSide(); const i = $("#wraq"); if (i) i.value = q;
}
async function wrAdd(x, ask) {
  const read = ask ? await askData("writer_read", { n: 1 }, null, "Read it") : false;
  try { wrSet(await post("/api/writer/source", { id: WR.draft.id, url: x.url, title: x.title, source: x.source, published: x.published, read })); WW.found = null; wrSide(); }
  catch (e) { toast(e.message); }
}
async function wrOpenSrc(url) {
  WW.open = url; WW.src = null; $("#wrsrc").innerHTML = `<p class="small muted">Opening…</p>`; if (WW.side !== "src") { WW.side = "src"; wrMob(); }
  try { WW.src = await api(`/api/writer/source?id=${encodeURIComponent(WR.draft.id)}&url=${encodeURIComponent(url)}`); } catch (e) { $("#wrsrc").innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  if (WW.open === url) wrReader();
}
function wrReader() {
  const x = WW.src;
  $("#wrsrc").innerHTML = `<div class="row wrrb"><button type="button" class="small ghost" id="wrback">‹ Sources</button><span class="spacer"></span>${x.paras.length ? `<button type="button" class="small${WW.cite ? " on" : ""}" id="wrcitego" aria-pressed="${!!WW.cite}">Cite</button>` : ""}<a class="small" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">Open the page</a></div>
    <div class="wrcite" id="wrcite" hidden></div>
    <article class="wrart${WW.cite ? " citing" : ""}"><h3>${esc(x.title)}</h3><p class="small muted">${esc([x.authors.length ? "By " + x.authors.join(", ") : "", x.source, wrDay(x.published)].filter(Boolean).join(" · "))}</p>
    ${x.pic ? `<figure class="wrpic"><img alt="" loading="lazy" src="/api/spread/pic?u=${encodeURIComponent(x.url)}"><button type="button" class="small" id="wrusepic">Use picture</button></figure>` : ""}
    ${x.paras.length ? x.paras.map(p => `<p>${esc(p)}</p>`).join("") : ""}
    ${!x.text ? `<p class="small muted">${x.reading ? "Reading the page…" : x.err ? esc(x.err) : "Headline only so far."}</p>${x.reading ? "" : `<button type="button" class="small" id="wrread">Read the page</button>`}` : ""}</article>`;
  $("#wrback").onclick = () => { WW.open = ""; WW.src = null; WW.cite = false; wrSide(); };
  const cg = $("#wrcitego"); if (cg) cg.onclick = () => { WW.cite = !WW.cite; wrReader(); };
  const art = $("#wrsrc .wrart"), pick = () => setTimeout(wrPicked, 10);
  art.addEventListener("mouseup", pick); art.addEventListener("touchend", pick); art.addEventListener("keyup", pick);
  const im = $("#wrsrc .wrpic img"); if (im) im.onerror = () => im.closest("figure").remove();
  const up = $("#wrusepic"); if (up) up.onclick = wrUsePic;
  const rd = $("#wrread"); if (rd) rd.onclick = async () => { if (!await askData("writer_read", { n: 1 }, null, "Read it")) return;
    try { wrSet(await post("/api/writer/read", { id: WR.draft.id, url: x.url })); WW.src.reading = true; wrReader(); } catch (e) { toast(e.message); } };
}
// Cite: with Cite on, a passage highlighted in the open source shows in a bar with its word count (red past 60) and
// goes into the article at the cursor with its note's number, or is copied with it.
const wrWords = t => (t.match(/\S+/g) || []).length;
function wrPicked() {
  const bar = $("#wrcite"), art = $("#wrsrc .wrart"); if (!bar || !art || !WW.cite) return;
  const s = getSelection(), q = s.rangeCount && art.contains(s.anchorNode) && art.contains(s.focusNode) ? s.toString().replace(/\s+/g, " ").trim() : "";
  if (!q) return; WW.quote = q; const n = wrWords(q);
  bar.innerHTML = `<p class="wrq">\u201c${esc(q.length > 280 ? q.slice(0, 280) + "\u2026" : q)}\u201d</p><div class="row"><span class="small wrwc${n > 60 ? " over" : ""}">${n} word${n === 1 ? "" : "s"}</span><span class="spacer"></span>
    <button type="button" class="small ghost" data-wrq="no">Cancel</button><button type="button" class="small" data-wrq="copy">Copy</button><button type="button" class="small primary" data-wrq="put">Put in article</button></div>`;
  bar.hidden = false;
  $$("#wrcite [data-wrq]").forEach(b => b.onclick = () => wrCite(b.dataset.wrq));
}
async function wrCite(how) {
  const bar = $("#wrcite"); if (how === "no") { bar.hidden = true; getSelection().removeAllRanges(); return; }
  const q = WW.quote; let r;
  try { r = await post("/api/writer/cite", { id: WR.draft.id, url: WW.src.url, quote: q }); } catch (e) { toast(e.message); return; }
  WR.draft.notes = r.notes;
  const id = r.note.id, long = wrWords(q) > 25, sup = `<sup data-s="${id}">0</sup>`;
  const html = long ? `<blockquote data-s="${id}">\u201c${esc(q)}\u201d${sup}</blockquote><p><br></p>` : `\u201c${esc(q)}\u201d${sup}&nbsp;`;
  if (how === "copy") {
    const text = `\u201c${q}\u201d`;
    try { if (window.ClipboardItem) await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([html], { type: "text/html" }), "text/plain": new Blob([text], { type: "text/plain" }) })]);
      else await navigator.clipboard.writeText(text); toast("Copied with its note"); } catch (_) { toast("Copy was blocked here. Use Put in article."); }
  } else wrInsert(html);
  bar.hidden = true; getSelection().removeAllRanges(); wrNumber(); WW.mark();
}
function wrInsert(html) {
  const ed = $("#wred"); let rg = WW.range && ed.contains(WW.range.startContainer) ? WW.range : null;
  if (!rg) { rg = document.createRange(); rg.selectNodeContents(ed); rg.collapse(false); }
  rg.deleteContents(); const f = rg.createContextualFragment(html), last = f.lastChild; rg.insertNode(f);
  if (last) { rg.setStartAfter(last); rg.collapse(true); WW.range = rg.cloneRange(); }
}
// Pictures: a source's picture goes in at the cursor with its credit and the source's note number. Tapped in the
// article, a bar sizes it (S, M, L, Full, or drag its corner) and places it: the spread's opening page (one picture
// only), the top, left or right with the text running round it, or in the text.
const WR_SIZES = [["s", "S"], ["m", "M"], ["l", "L"], ["full", "Full"]];
const WR_PLACES = [["opening", "Opening page"], ["top", "Top"], ["left", "Left"], ["right", "Right"], ["text", "In text"]];
async function wrUsePic() {
  let r; try { r = await post("/api/writer/pic", { id: WR.draft.id, url: WW.src.url }); } catch (e) { toast(e.message); return; }
  WR.draft.notes = r.notes; const id = r.note.id;
  wrInsert(`<figure data-pic="${id}" data-size="m" data-place="text"><img src="${esc(r.src)}" alt=""><figcaption>${esc(r.credit)}<sup data-s="${id}">0</sup></figcaption></figure><p><br></p>`);
  wrFigs(); wrNumber(); WW.mark(); toast("Picture put in at the cursor");
}
// A picture is one piece in the editor: only its caption is typed into.
function wrFigs() { $$("#wred figure").forEach(f => { f.contentEditable = "false"; const c = f.querySelector("figcaption"); if (c) c.contentEditable = "true";
  const z = f.dataset.size; f.style.width = /^\d+$/.test(z || "") ? z + "%" : ""; }); }
function wrFigBar(f) {
  WW.fig = f; $$("#wred figure.sel").forEach(x => x.classList.toggle("sel", x === f)); f.classList.add("sel");
  const B = $("#wrfig"), D = $("#wrdoc"), r = f.getBoundingClientRect(), o = D.getBoundingClientRect();
  B.innerHTML = `<div class="row"><span class="small muted">Size</span>${WR_SIZES.map(([k, t]) => `<button type="button" class="small ghost${f.dataset.size === k ? " on" : ""}" data-wfs="${k}">${t}</button>`).join("")}</div>
    <div class="row"><span class="small muted">Place</span>${WR_PLACES.map(([k, t]) => `<button type="button" class="small ghost${(f.dataset.place || "text") === k ? " on" : ""}" data-wfp="${k}">${t}</button>`).join("")}<button type="button" class="small ghost danger" data-wfx="1">Remove</button></div>`;
  B.hidden = false; B.style.left = Math.max(4, r.left - o.left) + "px"; B.style.top = Math.max(4, r.top - o.top + D.scrollTop - B.offsetHeight - 6) + "px";
  const G = $("#wrgrip"); G.hidden = false; G.style.left = (r.right - o.left - 9) + "px"; G.style.top = (r.bottom - o.top + D.scrollTop - 9) + "px";
  $$("#wrfig [data-wfs]").forEach(b => b.onclick = () => { f.dataset.size = b.dataset.wfs; wrFigs(); wrFigBar(f); WW.mark(); });
  $$("#wrfig [data-wfp]").forEach(b => b.onclick = () => { const k = b.dataset.wfp;
    if (k === "opening") $$("#wred figure[data-place=opening]").forEach(x => { if (x !== f) x.dataset.place = "top"; });
    f.dataset.place = k; wrFigBar(f); WW.mark(); });
  $("#wrfig [data-wfx]").onclick = () => { f.remove(); wrFigOff(); wrNumber(); WW.mark(); };
}
function wrFigOff() { WW.fig = null; $$("#wred figure.sel").forEach(x => x.classList.remove("sel")); const B = $("#wrfig"), G = $("#wrgrip"); if (B) B.hidden = true; if (G) G.hidden = true; }
// Dragging the corner sets the width in percent of the column, in steps of 5, from 20 to 100.
function wrGrip() {
  const G = $("#wrgrip"); let on = false;
  G.onpointerdown = e => { if (!WW.fig) return; on = true; G.setPointerCapture(e.pointerId); e.preventDefault(); };
  G.onpointermove = e => { if (!on || !WW.fig) return; const ed = $("#wred").getBoundingClientRect(), fr = WW.fig.getBoundingClientRect();
    const w = Math.max(20, Math.min(100, Math.round((e.clientX - fr.left) / ed.width * 20) * 5)); WW.fig.dataset.size = String(w); wrFigs(); wrFigBar(WW.fig); };
  G.onpointerup = () => { if (on) { on = false; WW.mark(); } };
}
// A phone shows one side at a time: Write, or Sources.
function wrMob() {
  $("#wrmob").innerHTML = [["write", "Write"], ["src", "Sources"]].map(([k, t]) => `<button type="button" data-wrside="${k}"${WW.side === k ? ' class="cur" aria-pressed="true"' : ""}>${t}</button>`).join("");
  $$("#wrmob [data-wrside]").forEach(b => b.onclick = () => { WW.side = b.dataset.wrside; wrMob(); });
  $("#wrwin").dataset.side = WW.side;
}
$("#wrwin").addEventListener("close", () => { clearTimeout(WR.poll); wrSave(); });
/* ---------------- send ---------------- */
// To an editorial: it opens in editorial mode with the feature set after the cover, for the issue to be built
// round it. To a dossier: pushed once with the PDF (or text file), or set in the dossier's editorial.
$("#wrsend").onclick = async () => {
  WW.dirty = true; await wrSave(); let S;
  try { S = await api("/api/studio"); } catch (e) { toast(e.message); return; }
  const dn = Object.fromEntries((S.dossiers || []).map(d => [d.id, d.name]));
  const B = $("#wrb"); $("#wrh").textContent = `Send: ${WR.draft.title}`; $("#wrmsg").textContent = ""; $("#wralt").hidden = true;
  B.innerHTML = `<h3>To an editorial</h3>${S.pubs.length ? `<div class="row"><select id="wrpub" aria-label="Editorial">${S.pubs.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.of && dn[p.of] ? ` (${esc(dn[p.of])})` : ""}</option>`).join("")}</select>
      <button type="button" class="small primary" data-wrs="editorial">Open with it as the feature</button></div>` : `<p class="small muted">No editorials yet. Make one on the Editorial page.</p>`}
    <h3>To a dossier</h3>${(S.dossiers || []).length ? `<div class="row"><select id="wrdos" aria-label="Dossier">${S.dossiers.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("")}</select>
      <button type="button" class="small" data-wrs="once">Send once</button><button type="button" class="small" data-wrs="dossier">Into its editorial</button></div>` : `<p class="small muted">No dossiers yet.</p>`}`;
  const go = $("#wrgo"); go.textContent = "Done"; go.disabled = false; go.onclick = () => $("#wrdlg").close();
  $$("#wrb [data-wrs]").forEach(b => b.onclick = () => wrSend(b.dataset.wrs, b));
  if (!$("#wrdlg").open) $("#wrdlg").showModal();
};
async function wrSend(how, btn) {
  const body = { id: WR.draft.id, how };
  if (how === "editorial") body.pub = $("#wrpub").value; else if (how === "dossier") body.dossier = $("#wrdos").value; else body.dossiers = [$("#wrdos").value];
  btn.disabled = true; $("#wrmsg").textContent = how === "once" ? "Sending…" : "Setting the pages…";
  let r; try { r = await post("/api/writer/send", body); } catch (e) { $("#wrmsg").textContent = e.message; btn.disabled = false; return; }
  btn.disabled = false;
  if (how === "once") { $("#wrmsg").textContent = r.errors.length ? r.errors.join("; ") : `Sent to ${r.sent.join(", ")}`; return; }
  const d = WR.draft; $("#wrdlg").close(); $("#wrwin").close();
  history.pushState(null, "", "#pubs"); await showView("pubs");
  edOpen(pubHost(await api(`/api/pubs/get?id=${r.pub.id}`), { back: async () => { try { wrWriter(await api(`/api/writer/get?id=${encodeURIComponent(d.id)}`)); } catch (_) {} } }));
}
