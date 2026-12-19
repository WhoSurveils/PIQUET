/* ================= Simply Cyber ================= */
let SCSEL = null;
function renderSC(d) {
  const reps = d.sc || [];
  const r = reps.find(x => x.id === SCSEL) || reps[0];
  let h = `<div class="vhead"><div><h1>SC Daily Brief</h1></div><span class="spacer"></span>
    <span class="small muted">${d.run ? (d.run.live ? "Today's episode found" : `Checked ${ago(d.run.tried)}, no live stream yet`) : `Next check at ${esc(d.at)}`}</span>
    <button id="scnow" class="small">Check today now</button>${pageRefresh("simplycyber", "", true)}</div>`;
  if (!reps.length) { $("#v-mod").innerHTML = h + `<div class="empty">No reports yet. The first one is built at ${esc(d.at)} on a day the Daily Cyber Threat Brief streams live.</div>`; bindSC(); return; }
  h += `<div class="chips" style="margin-bottom:14px">${reps.map(x => `<button class="${x.id === r.id ? "on" : ""}" data-scid="${esc(x.id)}">${esc(x.id)}${x.stories.length ? ` <span class="muted">${x.stories.length}</span>` : ""}</button>`).join("")}</div>
    <div class="msg PRIORITY"><h1>${esc(r.episode.replace(/^🔴\s*/, ""))}</h1>
      <div class="meta">Streamed live ${dtg(r.start)}${r.minutes ? `, ${r.minutes} minutes` : ""} · <a href="${esc(r.video)}" target="_blank" rel="noopener noreferrer">Watch on YouTube ↗</a>${r.notes_url ? ` · <a href="${esc(r.notes_url)}" target="_blank" rel="noopener noreferrer">Show notes ↗</a>` : ""}</div></div>
    <div class="row" style="margin:-6px 0 12px">${["txt", "md", "html"].map(f => `<a class="small" href="/api/screport?id=${encodeURIComponent(r.id)}&format=${f}&dl=${f === "html" ? 0 : 1}" target="_blank" rel="noopener">${f === "html" ? "View or print" : f.toUpperCase()}</a>`).join(" ")}</div>`;
  if (r.glance) h += `<div class="note" style="max-width:90ch"><b>At a glance</b> (Simply Cyber's summary): ${esc(r.glance)}</div>`;
  const covered = r.stories.filter(s => s.watch.length).length;
  if (r.stories.length) h += `<div class="kpis" style="margin-top:14px"><div class="kpi"><b>${r.stories.length}</b><span>stories covered</span></div><div class="kpi good"><b>${covered}</b><span>also in Piquet's picture</span></div><div class="kpi"><b>${r.stories.length - covered}</b><span>only on the show so far</span></div></div>`;
  h += `<div class="list" style="gap:10px">${r.stories.map((s, i) => `<div class="li" style="padding:12px 14px">
      <div class="lt" style="font:600 16px/1.3 var(--din)">${i + 1}. ${esc(s.title)}</div>
      <p style="margin:6px 0 0"><b>What happened:</b> ${esc(s.what)}</p>
      ${s.why ? `<p class="small" style="margin:6px 0 0"><b>Why it matters</b> <span class="muted">(their assessment)</span>: ${esc(s.why)}</p>` : ""}
      ${s.todo ? `<p class="small" style="margin:6px 0 0"><b>What to do</b> <span class="muted">(their advice)</span>: ${esc(s.todo)}</p>` : ""}
      ${s.watch.length ? `<div style="margin-top:8px">${s.watch.map(e => `<a class="badge you" style="display:inline-block;margin:2px 4px 0 0" href="${esc(e.url)}" target="_blank" rel="noopener noreferrer" data-scev="${esc(e.id)}">${esc(e.level)} · ${e.n_sources} outlets · ${esc(e.headline.slice(0, 80))}</a>`).join("")}</div>` : `<div class="tiny faint" style="margin-top:6px">Not in Piquet's picture yet</div>`}
    </div>`).join("")}</div>`;
  $("#v-mod").innerHTML = h; bindSC();
}
function bindSC() {
  $$("[data-scid]").forEach(b => b.onclick = () => { SCSEL = b.dataset.scid; loadModule("simplycyber"); });
  $$("[data-scev]").forEach(a => a.onclick = e => { e.preventDefault(); openEvent(a.dataset.scev).catch(() => window.open(a.href, "_blank")); });
  const b = $("#scnow"); if (b) b.onclick = async () => { b.disabled = true; toast("Checking YouTube");
    try { const r = await api("/api/simplycyber", { method: "POST" }); SCSEL = r.id; toast("Episode found"); loadModule("simplycyber"); }
    catch (e) { toast(e.message); b.disabled = false; } };
}

/* ================= handoffs ================= */
let HO = null, HOLIST = [];
const hoLabel = h => `${h.kind === "week" ? "Week" : "Month"} ${h.id.split("-").slice(1).join("-")}${h.partial ? " (to date)" : ""}`;
function hoCard(r) {
  return `<article class="card ${r.level}" data-hoev="${esc(r.id)}">
    <div class="c-top"><span class="lv ${r.level}">${r.level}</span><span>${dtg(r.first_seen)}</span>${r.briefs > 1 ? `<span class="badge">in ${r.briefs} briefs</span>` : ""}${r.wire ? '<span class="badge bw">The Wire</span>' : ""}</div>
    ${pic(r)}<h3 class="c-hl"><button type="button" class="c-open" data-hoev="${esc(r.id)}" aria-label="${esc(r.level + ": " + r.headline)}">${esc(r.headline)}</button></h3>
    <div class="c-src">${flagRow(r.countries, 2)}${esc(r.headline_source)}${r.countries.length ? " · " + esc(r.countries.slice(0, 2).join(", ")) : ""}</div>
    <div class="c-stats"><div class="st" title="${esc(srcCounts(r))}"><b>${n(r.n_indep ?? r.n_sources)}</b><span>${r.n_indep == null ? "outlets" : "independent"}</span>${srcMore(r) ? `<i class="c-more">${esc(srcMore(r))}</i>` : ""}</div><div class="st"><b>${n(r.n_reports)}</b><span>reports</span></div><div class="st"><b>${r.briefs}</b><span>briefs</span></div></div></article>`;
}
async function loadHandoffs(select) {
  HOLIST = await api("/api/handoffs");
  const id = select || (HO && HOLIST.some(x => x.id === HO.id) ? HO.id : HOLIST[0] && HOLIST[0].id);
  // Like the War Room and Commands: every handoff a tab in the head, newest first; the one open fills the
  // window, its sections grouped in tabs.
  const tabs = HOLIST.length ? headPick("Handoff", "", "", id, [["Weekly", HOLIST.filter(x => x.kind === "week").map(x => [x.id, `${hoLabel(x)} · ${plural(x.counts.events, "event")}${hpLevel(x.precedence)}`])],
    ["Monthly", HOLIST.filter(x => x.kind !== "week").map(x => [x.id, `${hoLabel(x)} · ${plural(x.counts.events, "event")}${hpLevel(x.precedence)}`])]], "data-hpho") : "";
  const h = `<div class="vhead vtabs"><div><h1${HOLIST.length ? ' class="sr"' : ""}>Handoffs</h1>${tabs}</div><span class="spacer"></span>
    <button type="button" data-ho="week">Build this week so far</button><button type="button" data-ho="month" data-vmore>Build this month so far</button></div>`;
  if (!HOLIST.length) { $("#v-handoffs").innerHTML = h + `<div class="empty">No handoffs yet. The first weekly one builds at the next handoff time (Monday noon unless changed in Settings). You can build one now from the briefs collected so far.</div>`; return; }
  $("#v-handoffs").innerHTML = h + `<div class="fwin"><div class="fwscroll" id="hobody">${typeof loaderHtml === "function" ? loaderHtml() : ""}</div></div>`;
  if (typeof fixWin === "function") fixWin();
  await showHandoff(id);
}
async function showHandoff(id) {
  const H = HO = await api(`/api/handoff?id=${encodeURIComponent(id)}`), E = H.events, c = H.counts, pv = H.previous;
  // Each event once, in the first section that lists it, as in the text copy.
  const shown = new Set(), once = ids => ids.filter(i => E[i] && !shown.has(i) && shown.add(i));
  const cards = ids => once(ids).map(i => hoCard(E[i])).join("");
  const delta = (a, b) => b == null ? "" : `<span class="small ${a > b ? "up" : a < b ? "down" : "muted"}">${a > b ? "▲" : a < b ? "▼" : ""} ${Math.abs(a - b)} on previous</span>`;
  let h = `<div class="toolbar"><span class="spacer"></span>${starBtn("handoff", H.id, H.title)}
      ${["html", "md", "txt", "json"].map(f => `<a class="small" style="margin-left:10px" href="/api/handoff?id=${encodeURIComponent(H.id)}&format=${f}&dl=${f === "html" ? 0 : 1}" target="_blank" rel="noopener">${f === "html" ? "View or print" : f.toUpperCase()}</a>`).join("")}
      ${stBtn("handoffs", H.id, H.title, "ghost")}<button class="ghost" id="hopush">Send to phone</button><button class="ghost" id="hosend">${H.wormhole ? "Send again" : "Send on alert channels"}</button></div>
    ${H.wormhole ? `<div class="note small howh">Magazine on Wormhole, ${esc(String(H.wormhole.mb))} MB: <a href="${esc(H.wormhole.url)}" target="_blank" rel="noopener noreferrer">open</a> · ${H.wormhole.until * 1000 > Date.now() ? `works until ${esc(new Date(H.wormhole.until * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))}` : "expired; Send again puts it up anew"}</div>` : ""}
    <div class="msg ${H.precedence}"><h1>//PIQUET//${esc(H.title.toUpperCase())}//</h1>
      <div class="lv ${H.precedence}" style="font-size:16px;margin-top:6px">//${H.precedence}//</div>
      <div class="meta">${esc(H.window_text)}${H.partial ? " · period still open, built to date" : ""}<br>Built from ${H.briefs.length} of ${H.briefs_expected} expected briefs, ${ago(H.created)}</div></div>
    <div class="kpis"><div class="kpi"><b>${n(c.events)}</b><span>events ${delta(c.events, pv && pv.counts.events)}</span></div>
      <div class="kpi FLASH"><b>${c.flash}</b><span>Flash ${delta(c.flash, pv && pv.counts.flash)}</span></div>
      <div class="kpi IMMEDIATE"><b>${c.immediate}</b><span>Immediate ${delta(c.immediate, pv && pv.counts.immediate)}</span></div>
      <div class="kpi"><b>${n(c.outlets)}</b><span>outlets</span></div><div class="kpi"><b>${n(c.reports)}</b><span>reports</span></div></div>`;
  const G = { over: h, war: "", events: "", more: "" };
  h = "";
  h += `<h2>Bottom line</h2><ol class="bluf">${once(H.top.slice(0, 6)).map(i => `<li data-hoev="${esc(i)}" tabindex="0" role="button"><div>${pic(E[i], "sm")}<span class="lv ${E[i].level}">${E[i].level}</span> <b>${esc(E[i].headline)}</b>
    <div class="small muted">${flagRow(E[i].countries, 2)}${esc(E[i].headline_source)} · ${plural(E[i].n_sources, "outlet")} · in ${plural(E[i].briefs, "brief")}</div></div></li>`).join("")}</ol>`;
  if (H.carry.length) h += `<h2>Still reporting at period end <span class="muted">carry these into the next ${H.kind}</span></h2><div class="grid">${cards(H.carry)}</div>`;
  if (H.for_you.length) h += `<h2>For you</h2><div class="grid">${cards(H.for_you.map(x => x.id))}</div>`;
  G.over += h; h = "";
  if (H.theaters.length) {
    const pt = (pv && pv.theaters) || {};
    h += `<h2>War Room</h2><div class="grid tight">${H.theaters.map(t => `<div class="tile"><div class="row"><span class="lv ${t.level}">${t.level}</span><span class="tn">${flagRow(t.countries, 4)}${esc(t.name)}</span></div>
      <div class="row" style="margin-top:6px"><div><div class="tv">${t.n_events}</div><div class="tm">events</div></div><div><div class="tv">${n(t.n_sources)}</div><div class="tm">outlets</div></div><div><div class="tv">${n(t.reports)}</div><div class="tm">reports ${pt[t.name] ? delta(t.reports, pt[t.name]) : ""}</div></div></div>
      ${t.figures.length ? `<div class="small up" style="margin-top:4px">${esc(t.figures[0].figure)} <span class="muted">(${esc(t.figures[0].source)})</span></div>` : ""}
      ${t.lead[0] ? `<p class="lead" style="margin-top:6px">${pic({ id: t.lead[0].id, level: t.lead[0].level || t.level, url: t.lead[0].url || (E[t.lead[0].id] || {}).headline_url }, "sm")}${esc(t.lead[0].headline)}</p>` : ""}</div>`).join("")}</div>`;
  }
  G.war += h; h = "";
  const fi = [...H.flash, ...H.immediate];
  const fio = once(fi);
  if (fio.length) h += `<h2>Flash and Immediate <span class="muted">${fio.length}</span></h2><div class="grid">${fio.slice(0, 8).map(i => hoCard(E[i])).join("")}</div>` + (fio.length > 8 ? `<details class="region"><summary>Show ${fio.length - 8} more</summary><div class="grid">${fio.slice(8).map(i => hoCard(E[i])).join("")}</div></details>` : "");
  const per = H.persistent.filter(x => once([x.id]).length), grew = H.grew.filter(x => once([x.id]).length);
  if (per.length) h += `<h2>Longest running</h2><div class="list">${per.map(x => `<div class="li" data-hoev="${esc(x.id)}" role="button" tabindex="0" style="cursor:pointer">${pic(E[x.id], "sm")}<div class="lt"><span class="lv ${E[x.id].level}">${E[x.id].level}</span> ${esc(E[x.id].headline)}</div><div class="lm">in ${x.briefs} briefs · ${plural(E[x.id].n_sources, "outlet")}</div></div>`).join("")}</div>`;
  if (grew.length) h += `<h2>Grew the most</h2><div class="list">${grew.map(x => `<div class="li" data-hoev="${esc(x.id)}" role="button" tabindex="0" style="cursor:pointer">${pic(E[x.id], "sm")}<div class="lt">${esc(E[x.id].headline)}</div><div class="lm">${x.from} to ${x.to} outlets</div></div>`).join("")}</div>`;
  const rgs = Object.keys(H.regions).sort().map(rg => [rg, once(H.regions[rg])]).filter(([, v]) => v.length);
  if (rgs.length) h += `<h2>By region</h2>` + rgs.map(([rg, v]) => `<details class="region"><summary>${esc(rg)} <span class="badge">${v.length}</span></summary><div class="grid">${v.map(i => hoCard(E[i])).join("")}</div></details>`).join("");
  G.events += h; h = "";
  h += `<h2>Most named <span class="muted">weighted by outlets</span></h2><div class="bars" style="max-width:640px">${bars(Object.fromEntries(H.names.map(x => [x.name, x.weight])), 15)}</div>`;
  if ((H.intel_updates || []).length) h += `<h2>S2 Underground Intel Update <span class="muted">their weekly video briefing, their assessment</span></h2><div class="list">${H.intel_updates.map(u => `<div class="li"><div class="lt"><a href="${esc(u.url)}" target="_blank" rel="noopener noreferrer">${esc(u.title)}</a></div><div class="lm">${dtg(u.ts)}${(u.chapters || []).length ? ` · covers ${esc(u.chapters.join(", "))}` : ""}</div></div>`).join("")}</div>`;
  if (H.wire.length) h += `<h2>The Wire in this period</h2><div class="list">${H.wire.map(w => `<div class="li"><div class="lm"><span class="lv ${esc(w.precedence)}">${esc(w.precedence)}</span> ${dtg(w.ts)}</div><div>${esc(w.bluf)}</div>${w.analyst ? `<div class="note"><b>S2 analyst comment</b> (their assessment, not aggregated fact): ${esc(w.analyst)}</div>` : ""}<a class="small" href="${esc(w.url)}" target="_blank" rel="noopener noreferrer">Read the report ↗</a></div>`).join("")}</div>`;
  h += `<h2>Events by category</h2><div class="bars" style="max-width:560px">${bars(H.categories, 12)}</div>`;
  h += `<h2>Briefs in this ${H.kind}</h2><p class="small muted">${H.briefs.map(b => esc(b.id)).join(", ")}</p>`;
  G.more += h;
  // Each section a card, the cards grouped in tabs: the short lists side by side.
  const half = ["Longest running", "Grew the most", "Most named", "Events by category", "The Wire in this period", "S2 Underground Intel Update", "Briefs in this " + H.kind];
  const htabs = [["over", "Overview"], ["war", "War Room"], ["events", "Events"], ["more", "More"]].filter(([k]) => G[k].trim());
  const cur = htabs.some(t => t[0] === THTAB.ho) ? THTAB.ho : htabs[0][0];
  $("#hobody").innerHTML = `<div class="thdash" data-thdash="ho" data-thcur="${cur}">
    <div class="tabstrip thtabs" role="tablist" aria-label="Sections">${htabs.map(([k, l]) => `<button type="button" role="tab" data-thtab="${k}" aria-selected="${k === cur}" class="${k === cur ? "cur" : ""}">${l}</button>`).join("")}</div>
    <div class="thgrid">${htabs.map(([k]) => `<section class="thgrpw" data-thgrp="${k}"${k === cur ? "" : " hidden"}>${dashSections(G[k], { key: "ho-", half })}</section>`).join("")}</div></div>`;
  $("#hopush").onclick = () => pushDoc("handoff", H.id);
  $("#hosend").onclick = async () => { try { await api(`/api/handoff?kind=${H.kind}&which=${H.partial ? "current" : "last"}&send=1`, { method: "POST" }); toast("Sent on your alert channels"); } catch (e) { toast(e.message); } };
}
function hoBrief(id) {
  const b = ((HO && HO.briefs) || []).find(x => x.id === id);
  return b ? `${b.kind} ${new Date(b.created * 1000).toLocaleDateString(undefined, { day: "2-digit", month: "short" })}` : id;
}
function hoEventHtml(r) {
  return `${pic(r, "big")}<div class="ev-stripe ${r.level}"><div class="row small"><span class="lv ${r.level}">${r.level}</span><span class="muted">in ${plural(r.briefs, "brief")}</span>${r.wire ? '<span class="badge bw">The Wire</span>' : ""}</div>
      <div class="ev-hl">${flagRow(r.countries, 3)}${esc(r.headline)}</div>
      <div class="row"><a href="${esc(r.headline_url)}" target="_blank" rel="noopener noreferrer"><b>Read at ${esc(r.headline_source)} ↗</b></a><span class="muted small">${esc((r.countries.length ? r.countries : r.regions).join(", "))} · ${esc(r.categories.join(", ") || "uncategorized")}</span></div></div>
    <div class="kpis" style="margin-top:16px"><div class="kpi"><b>${n(r.n_sources)}</b><span>outlets</span></div><div class="kpi"><b>${n(r.n_reports)}</b><span>reports</span></div>
      <div class="kpi"><b style="font-size:17px">${dtg(r.first_seen)}</b><span>first report</span></div><div class="kpi"><b style="font-size:17px">${dtg(r.last_seen)}</b><span>last report</span></div></div>
    <p class="help">Saved in the handoff. The full event may have aged out of the live picture.</p>
    <h3>Why this precedence</h3><ul class="why">${r.why.map(w => `<li>${esc(w)}</li>`).join("")}</ul>
    ${r.figures.length ? `<h3>Figures as reported</h3><p class="small">${r.figures.map(f => `${esc(f.figure)} <span class="muted">(${esc(f.source)})</span>`).join("<br>")}</p>` : ""}
    ${(r.sources || []).length ? `<h3>Outlets</h3><p class="small">${esc(r.sources.join(", "))}</p>` : ""}
    ${(r.brief_ids || []).length ? `<h3>Briefs</h3><p class="small">${r.brief_ids.map(b => esc(hoBrief(b))).join(", ")}</p>` : ""}
    <h3>Reports, oldest first</h3><ul class="srcs">${uniqueMembers(r.members).map(m => `<li><div class="who">${dtg(m.published)} <b>${esc(m.source)}</b> ${esc(m.country || "")} · ${esc(m.owner || "")}</div><a class="t" href="${esc(m.url)}" target="_blank" rel="noopener noreferrer">${esc(m.title)}</a>${m.also.length ? `<div class="small muted">Also ran it: ${esc(m.also.join(", "))}</div>` : ""}</li>`).join("")}</ul>`;
}
document.addEventListener("click", async e => {
  const ev = e.target.closest("[data-hoev]");
  if (ev && HO && HO.events[ev.dataset.hoev]) { e.preventDefault(); drawerPrevHash = location.hash || "#handoffs"; showDrawer(hoEventHtml(HO.events[ev.dataset.hoev])); return; }
  const mk = e.target.closest("[data-ho]"); if (!mk) return;
  mk.disabled = true; toast("Building handoff");
  try { const r = await api(`/api/handoff?kind=${mk.dataset.ho}&which=current`, { method: "POST" }); await loadHandoffs(r.id); toast("Handoff built"); }
  catch (err) { toast(err.message); }
  mk.disabled = false;
});
document.addEventListener("keydown", e => { if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-hoev]")) { e.preventDefault(); e.target.click(); } });
