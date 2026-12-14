/* ================= brief ================= */
// BRIEF_FOLLOW: the page is on the newest brief, so a brief built in the background (the pre-brief,
// mid-day and post-brief, a phone request) replaces it. Picking an older one from the list holds it there.
let BRIEF = null, BRIEFS = [], BRIEF_FOLLOW = true, NEWEST_BRIEF = null;
async function loadBriefList(select) {
  BRIEFS = await api("/api/briefs");
  const keep = !BRIEF_FOLLOW && BRIEF && BRIEFS.some(b => b.id === BRIEF.id);
  const id = select || (keep ? BRIEF.id : BRIEFS[0] && BRIEFS[0].id);
  if (!id) {
    $("#v-brief").innerHTML = `<div class="row"><span class="spacer"></span><button data-make="CUR" class="primary">Build current brief</button><button data-make="AM">Build pre-brief now</button><button data-make="MD">Build mid-day brief now</button><button data-make="PM">Build post-brief now</button></div>
      <div class="empty">No briefs yet. They build on their own at the times in config.json, or build one now from whatever has been collected.</div>`;
    briefDeskDraw();
    return;
  }
  await showBrief(id);
}
function section(title, ids, R, opts = {}) {
  const cards = ids.filter(id => R[id]).map(id => card(R[id]));
  if (!cards.length) return "";
  const lim = opts.limit || 6;
  return `<h2>${esc(title)} <span class="muted">${cards.length}</span></h2><div class="grid">${cards.slice(0, lim).join("")}</div>`
    + (cards.length > lim ? `<details class="region"><summary>Show ${cards.length - lim} more</summary><div class="grid">${cards.slice(lim).join("")}</div></details>` : "");
}
async function showBrief(id) {
  const b = BRIEF = await api(`/api/brief?id=${encodeURIComponent(id)}`);
  BRIEF_FOLLOW = !BRIEFS.length || BRIEFS[0].id === b.id;
  const R = b.reports;
  const regs = Object.keys(b.regions).sort((a, c) => b.regions[c].length - b.regions[a].length);
  let h = `${briefTools(b)}
    <div class="mast"><div class="name">The Piquet Dispatch</div>
      <div class="line"><span>${esc(({ AM: "Morning", MD: "Mid-day", PM: "Evening", CUR: "Extra" })[b.kind] || "")} edition</span><span>TOC // all stations</span><span>${esc(new Date(b.created * 1000).toLocaleDateString([], { weekday: "long", month: "long", day: "numeric", year: "numeric" }))}</span></div></div>
    <div class="msg ${b.precedence}">
      <h1>//PIQUET//${esc(b.title.toUpperCase())}//${esc(b.dtg)}//</h1>
      <div class="lv ${b.precedence}" style="font-size:16px;margin-top:6px">//${b.precedence}//</div>
      <div class="meta">Window ${esc(b.window_text)}<br>${n(b.counts.reports)} reports in ${n(b.counts.events)} events from ${b.counts.sources_up} of ${b.counts.sources_total} sources</div>
    </div>
    <div class="kpis">
      <div class="kpi"><b>${n(b.counts.notable)}</b><span>notable events</span></div>
      <div class="kpi FLASH"><b>${b.counts.flash ?? b.priority.filter(i => R[i] && R[i].level === "FLASH").length}</b><span>Flash</span></div>
      <div class="kpi IMMEDIATE"><b>${b.counts.immediate ?? b.priority.filter(i => R[i] && R[i].level === "IMMEDIATE").length}</b><span>Immediate</span></div>
      <div class="kpi"><b>${(b.for_you || []).length}</b><span>for you</span></div>
      <div class="kpi"><b>${b.developing.length}</b><span>developing</span></div>
    </div>`;
  const H = b.health || {}, hm = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if ((H.warn || []).length || (b.kind === "CUR" && H.news_at)) h += `<div class="help" style="border-left:3px solid var(--flash, #E5484D);padding-left:10px">${(H.warn || []).map(w => `<div><b>Warning:</b> ${esc(w)}</div>`).join("")}${b.kind === "CUR" && H.news_at ? `<div>News as of ${hm(H.news_at)}.</div>` : ""}</div>`;
  const why = !b.health ? "No event in this window reached two outlets or Priority."
    : !H.articles ? "No reports came in during this window."
    : H.filtered && !H.below ? `${n(H.articles)} reports came in during this window, but none matched what you asked for.`
    : H.below ? `${n(H.articles)} reports came in during this window, making ${n(H.below)} events, but none reached two outlets or Priority. The HUB's event list shows every one, or set A brief lists to every event under Settings, What to send.`
    : `${n(H.articles)} reports came in during this window, and none made an event.`;
  if (!Object.keys(R).length) h += `<div class="empty">Nothing new since ${b.prev ? `the ${esc(b.prev.title.toLowerCase())} at ${hm(b.prev.created)}` : "the start of this window"}. ${why}
    <div class="row" style="justify-content:center;margin-top:10px"><button data-make="CUR" class="primary">Build current brief (last 12 hours)</button><a href="#overview">The events below</a></div></div>`;
  if (b.bluf.length) h += `<h2>BLUF</h2>${(b.summary || []).length ? `<p class="bigpic" style="margin:0 0 10px;line-height:1.5"><b>Big picture:</b> ${esc(b.summary.join(" "))}</p>` : ""}<ol class="bluf">${b.bluf.map(id => R[id] ? `<li data-ev="${esc(id)}" tabindex="0" role="button"><div>${pic(R[id], "sm")}<span class="lv ${R[id].level}">${R[id].level}</span> <b>${esc(R[id].headline)}</b>
      <div class="small muted">${flagRow(R[id].countries, 2)}${esc(R[id].headline_source)} · ${plural(R[id].n_sources, "source")} · ${esc((R[id].countries[0] || R[id].regions[0] || ""))} · latest ${posted(R[id].last_seen)}</div></div></li>` : "").join("")}</ol>`;
  const ch = b.changes;
  if (ch) {
    const evRow = (id, tag) => R[id] ? `<div class="li" data-ev="${esc(id)}" role="button" tabindex="0" style="cursor:pointer">${pic(R[id], "sm")}<div class="lt"><span class="lv ${R[id].level}">${R[id].level}</span> ${flagRow(R[id].countries, 2)}${esc(R[id].headline)}</div><div class="lm">${tag} · ${esc(R[id].headline_source)} · latest ${posted(R[id].last_seen)}</div></div>` : "";
    const col = (title, rows, more) => rows ? `<div><h3>${title}</h3><div class="list">${rows}</div>${more ? `<p class="small muted">${more}</p>` : ""}</div>` : "";
    const newIds = ch.new.filter(i => R[i]).sort((x, y) => ((b.rank || {})[y] ?? 0) - ((b.rank || {})[x] ?? 0));
    h += `<h2>What changed <span class="muted">since the ${esc(ch.prev.toLowerCase())}${ch.prev_at ? ` at ${posted(ch.prev_at)}` : ""}: ${n(ch.new.length)} new, ${n(ch.escalated.length)} escalated, ${n(ch.n_faded)} faded</span></h2>
      <div class="grid2 changes">
        ${col("Escalated", ch.escalated.map(x => evRow(x.id, `${x.from.toLowerCase()} to ${x.to.toLowerCase()}`)).join(""))}
        ${col("Rising fastest", ch.rising.map(x => evRow(x.id, `+${x.recent} reports in 6h`)).join(""))}
        ${col("New", newIds.slice(0, 6).map(i => evRow(i, "new")).join(""), newIds.length > 6 ? `and ${newIds.length - 6} more below` : "")}
        ${col("Faded", ch.faded.map(x => `<div class="li"><div class="lt"><span class="lv ${x.level}">${x.level}</span> <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.headline)}</a></div><div class="lm">no reports since ${posted(x.last_seen)} · ${esc(x.source)}</div></div>`).join(""), ch.n_faded > ch.faded.length ? `and ${ch.n_faded - ch.faded.length} more` : "")}
      </div>`;
  }
  if ((b.ao || []).length || (b.ao_hazards || []).length) h += `<div class="ao">${section(`HOMEFRONT // ${b.ao_label || "your area"}`, b.ao || [], R, { limit: 6 }) || `<h2>HOMEFRONT // ${esc(b.ao_label || "your area")}</h2>`}${(b.ao_hazards || []).length ? `<div class="hz">${b.ao_hazards.map(z => `<div><span class="lv IMMEDIATE">HAZARD</span> ${esc(z.title)}${z.km != null ? ` <span class="muted">· ${z.km} km</span>` : ""}${z.ts ? ` <span class="muted">· ${posted(z.ts)}</span>` : ""}${z.url ? ` <a href="${esc(z.url)}" target="_blank" rel="noopener noreferrer">↗</a>` : ""}</div>`).join("")}</div>` : ""}</div>`;
  if ((b.for_you || []).length) h += section("For you", b.for_you, R, { limit: 4 });
  else if (!PROF || !(PROF.city || PROF.state || (PROF.priorities || []).length)) h += `<p class="help">Set your city, state, AO places and priorities in <a href="#" id="bset">Settings</a> and every brief opens with your AO.</p>`;
  const rank = id => (b.rank || {})[id] ?? 0;
  // On the HUB the brief keeps what the event list under it does not show: its BLUF, what changed, your area, what is
  // for you and what is developing. The rest of each event is a tap away in the list.
  if (b.developing.length) h += `<h2>Developing since last brief</h2><div class="list">` + b.developing.filter(d => R[d.id]).map(d =>
    `<div class="li" data-ev="${esc(d.id)}" role="button" tabindex="0" style="cursor:pointer"><div class="lt">${flagRow(R[d.id].countries, 2)}${esc(R[d.id].headline)}</div><div class="lm">+${d.delta} sources, now ${R[d.id].n_sources}</div></div>`).join("") + `</div>`;
  $("#v-brief").innerHTML = h;
  const hs = $("#hubbriefs"); if (hs) hs.textContent = `${b.title} · ${new Date(b.created * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })} · ${b.precedence}`;
  briefDeskDraw();
  const bs = $("#bset"); if (bs) bs.onclick = e => { e.preventDefault(); openSettings(); };
}
// The brief's controls: which brief, build one, and its outputs. The same bar on the HUB's brief, its pop-out page and the
// Shift Desk (around its Brief button), each acting on the brief shown (BRIEF).
const BRIEF_KIND = { AM: "pre-brief", MD: "mid-day brief", PM: "post-brief", CUR: "current brief" };
function briefPick(b) {
  return `<button type="button" data-bbrowse aria-label="Choose brief">${b ? `${esc(b.id)} ${BRIEF_KIND[b.kind] || "brief"}` : "Choose brief"} ▾</button>`;
}
function briefMake() {
  return `<button data-make="CUR" class="primary" title="A brief of what is happening now. It is not sent anywhere unless you press Send to phone or Email it.">Current brief</button><button data-make="AM">New pre-brief</button><button data-make="MD">New mid-day brief</button><button data-make="PM">New post-brief</button>`;
}
function briefOut(b) {
  return `<select data-blay aria-label="PDF layout">${Object.entries((META && META.layouts) || { standard: "Standard" }).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select><button data-bact="pdf" class="ghost" title="The brief as the phone gets it, in the layout picked">Open as PDF</button>
    <button data-bact="txt" class="ghost">Open as text</button><button data-bact="copy" class="ghost">Copy text</button><button data-bact="mail" class="ghost">Email it</button><button data-bact="push" class="ghost">Send to phone</button><button class="ghost" data-encbrief="${esc(b.id)}" >PROSE brief</button>`;
}
function briefTools(b) {
  return `<div class="toolbar">${briefPick(b)}${briefMake()}<span class="spacer"></span>${starBtn("brief", b.id, b.title)}${briefOut(b)}</div>`;
}
// The Shift Desk's brief panel: the Brief button opens the brief shown as a page of its own, its controls either side.
function briefDeskDraw() {
  const box = document.getElementById("dkbrief"); if (!box) return;
  const b = BRIEF && BRIEFS.some(x => x.id === BRIEF.id) ? BRIEF : null;
  box.innerHTML = `<div class="cpph"><h2>Brief</h2><span class="muted">${b ? `${esc(b.title)} · ${esc(new Date(b.created * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }))} · <span class="lv ${b.precedence}">${b.precedence}</span>` : "None yet"}</span></div>
    <div class="dkbrow"><div class="dkbside">${b ? briefPick(b) : ""}${briefMake()}</div>
      <button type="button" class="primary dkbbtn" data-bpop${b ? "" : " disabled"}>Brief</button>
      <div class="dkbside">${b ? briefOut(b) : ""}${b && typeof dpBtn === "function" ? dpBtn({ kind: "brief", ref: b.id, title: b.title }) : ""}</div></div>`;
}
async function briefAct(act, bar) {
  const b = BRIEF; if (!b) return;
  if (act === "txt") { window.open(`/api/brief.txt?id=${encodeURIComponent(b.id)}`, "_blank"); return; }
  if (act === "pdf") {
    const lay = (bar && bar.querySelector("[data-blay]") || {}).value || "standard";
    const w = window.open("", "_blank"); toast("Printing the PDF");
    try { const u = URL.createObjectURL(await fetchBlob(`/api/brief.doc?id=${encodeURIComponent(b.id)}&layout=${lay}&as=pdf`)); if (w) w.location = u; else location.href = u; }
    catch (e) { if (w) w.close(); toast(e.message); }
    return;
  }
  if (act === "copy") { const t = await api(`/api/brief.txt?id=${encodeURIComponent(b.id)}`);
    try { await navigator.clipboard.writeText(t); } catch (_) { const a = document.createElement("textarea"); a.value = t; document.body.append(a); a.select(); document.execCommand("copy"); a.remove(); }
    toast("Brief copied"); return; }
  if (act === "push") { pushDoc("brief", b.id); return; }
  if (act === "mail") openReports({ sections: ["foryou", "bluf", "priority", "war", "cip", "modules", "wire"], title: `${b.title} ${b.dtg}` });
}
document.addEventListener("click", e => {
  const a = e.target.closest("[data-bact]"); if (a) { briefAct(a.dataset.bact, a.closest(".toolbar, .dkbrow")); return; }
  // The brief shown, as a page of its own in a window of its own (the HUB's brief alone, no menu).
  if (e.target.closest("[data-bpop]") && BRIEF) window.open(`/#briefpop=${encodeURIComponent(BRIEF.id)}`, "piquetbrief", "popup,width=980,height=1000");
});
// Which brief: the browser, by date and kind (pre-, mid-day, post- and current briefs).
document.addEventListener("click", async e => {
  if (!e.target.closest || !e.target.closest("[data-bbrowse]")) return;
  const pick = await browse({ title: "Open a brief", kind: "briefs", action: "Open", group: "Kind", selected: BRIEF && BRIEF.id });
  if (pick) showBrief(pick[0].id);
});

document.addEventListener("click", async e => {
  const b = e.target.closest("[data-make]"); if (!b) return;
  b.disabled = true; toast("Building brief");
  try { const r = await api(`/api/brief?kind=${b.dataset.make}`, { method: "POST" }); await loadBriefList(r.id); toast(b.dataset.make === "CUR" ? "Current brief built. Nothing was sent. Press Send to phone to export it." : "Brief built"); }
  catch (err) { toast("Brief failed: " + err.message); }
  b.disabled = false;
});

// The PROSE brief (kept beside the brief): the same brief's stories drawn as PROSE pages. Sent only by hand.
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-encbrief]"); if (!b) return;
  let v; try { v = await api(`/api/encbrief?id=${encodeURIComponent(b.dataset.encbrief)}`); }
  catch (err) { toast(err.message.includes("not kept") ? "Its PROSE pages are drawn a moment after the brief is built: try again shortly, or build a new brief." : err.message); return; }
  let T = { dossiers: [] }; try { T = await api("/api/graphics/targets"); } catch (_) {}
  const src = k => `/api/encyclopedia/page?theater=${encodeURIComponent(v.owner)}&id=${encodeURIComponent(v.id)}&key=${encodeURIComponent(k)}`;
  const dlg = gxDlg("PROSE brief", `<p class="small muted">${esc(v.label)} · ${v.pages.length} pages</p>
    <div class="row small"><a class="small" href="/api/encyclopedia/pdf?theater=${encodeURIComponent(v.owner)}&id=${encodeURIComponent(v.id)}" target="_blank" rel="noopener">Open as PDF</a>
      ${accCan("dossiers") && T.dossiers.length ? `<select id="ebd">${T.dossiers.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("")}</select><button type="button" class="small" id="ebsend">Send to this dossier</button>` : ""}
      <span class="small muted" id="ebmsg"></span></div>
    <div class="libgrid">${v.pages.map(p => `<figure class="libpg"><a href="${src(p.key)}" target="_blank" rel="noopener"><img src="${src(p.key)}" alt="" loading="lazy"></a><figcaption>${esc(p.title)}</figcaption></figure>`).join("")}</div>`);
  const sb = dlg.querySelector("#ebsend");
  if (sb) sb.onclick = async () => { sb.disabled = true;
    try { await post("/api/encyclopedia/send", { theater: v.owner, id: v.id, dossiers: [dlg.querySelector("#ebd").value] }); dlg.querySelector("#ebmsg").textContent = "Printing and sending: the Log shows when it has gone."; }
    catch (er) { dlg.querySelector("#ebmsg").textContent = er.message; sb.disabled = false; } };
});
