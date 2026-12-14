/* ================= same story ================= */
// A point a show or station made: the news event it joined when others carried it, and the other episodes that told it.
function pointMarks(p, clock) {
  const ev = p.event ? ` <button type="button" class="ghost small" data-ev="${esc(p.event.id)}" title="${esc(p.event.headline)}">In the news · ${n(p.event.n)} outlets</button>` : "";
  const also = (p.also || []).length ? `<div class="muted">Same story also on ${p.also.map(a => a.url ? `<a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.name || "")}${a.t != null && clock ? " " + clock(a.t) : ""}</a>` : esc(a.name || "")).join(", ")}</div>` : "";
  return ev + also;
}
// One story once: the first of each group stands, the rest of the group beneath it under "Same story", none dropped.
function storyGroups(items, one, noun) {
  const by = new Map(); items.forEach(x => { const k = x.story ?? x; if (!by.has(k)) by.set(k, []); by.get(k).push(x); });
  return [...by.values()].map(g => one(g[0], g.length > 1 ? `<details class="small samest"><summary>Same story: ${n(g.length - 1)} more ${noun}${g.length > 2 ? "s" : ""} from ${esc([...new Set(g.slice(1).map(x => x.name))].slice(0, 4).join(", "))}</summary><div class="list">${g.slice(1).map(x => one(x, "")).join("")}</div></details>` : "")).join("");
}
/* ================= wire ================= */
function wireBlock(w) {
  const d = new Date(w.ts * 1000), secs = {};
  (w.items || []).forEach(it => (secs[it.section || "Report"] ||= []).push(it));
  return `<div class="wire ${esc(w.precedence)}">
    <div class="wh">//The Wire//${pad(d.getUTCHours())}${pad(d.getUTCMinutes())}Z ${d.toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" })}//</div>
    <div class="lv ${esc(w.precedence)}">//${esc(w.precedence)}//</div>
    <p><b>BLUF:</b> ${esc(w.bluf)}</p>
    <details><summary class="small muted" style="cursor:pointer">${(w.items || []).length} items</summary>
    ${Object.entries(secs).map(([s, items]) => `<h3>${esc(s)}</h3>` + items.map(it =>
      `<div class="item"><b>${esc(it.label)}:</b> ${esc(it.text)}${it.analyst ? `<div class="note"><b>S2 analyst comment:</b> ${esc(it.analyst)}</div>` : ""}${(it.also || []).length ? `<div class="small muted">Same story in the reports of ${it.also.map(a => `${pad(new Date(a.ts * 1000).getUTCHours())}${pad(new Date(a.ts * 1000).getUTCMinutes())}Z ${new Date(a.ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`).join(", ")}</div>` : ""}</div>`).join("")).join("")}
    ${w.analyst ? `<div class="note"><b>S2 analyst comments</b> (their assessment, not aggregated fact): ${esc(w.analyst)}</div>` : ""}
    ${(w.bib || []).length ? `<h3>Their sources</h3><p class="small">${w.bib.map(x => `${esc(x.label)}: <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 70))}</a>`).join("<br>")}</p>` : ""}
    </details>
    <p class="small"><a href="${esc(w.url)}" target="_blank" rel="noopener noreferrer">Read the original report</a>${w.kind === "youtube" ? " (video version)" : ""}</p></div>`;
}
/* ================= social ================= */
const SOC = { account: "", q: "" };
async function loadSocial() {
  const d = await api(`/api/social?account=${encodeURIComponent(SOC.account)}&q=${encodeURIComponent(SOC.q)}`);
  const A = d.accounts;
  let h = `<div class="vhead"><div><h1>Social</h1></div><span class="spacer"></span>
    <button data-task="social" class="small">Refresh</button></div>
    <h2>Accounts <span class="muted">${A.length}</span></h2>
    <details class="region"${A.length ? "" : " open"}><summary>Follow an account</summary>
      <div class="form" style="margin-top:10px"><label>Profile or channel link<input type="url" id="socurl" placeholder="x.com/elonmusk, reddit.com/r/news, bsky.app/profile/apnews.com, youtube.com/@TheEconomist"></label>
        <label>Name<input type="text" id="socname" placeholder="Optional"></label></div>
      <label class="small" style="display:flex;gap:6px;align-items:center;margin-top:8px"><input type="checkbox" id="socalert"> Push each new post to my phone</label>
      <div class="row" style="margin-top:8px"><button type="button" id="soctest">Test it</button><button type="button" id="socadd" class="primary">Follow</button><span class="small muted" id="socmsg"></span></div>
      <div id="socres"></div>
    </details>
      ${A.length ? `<div class="list" style="margin-top:10px">${A.map(a => `<div class="li row"><span class="lt"><b>${esc(a.name)}</b> <span class="badge">${esc(a.platform)}</span>${["X", "Threads", "Facebook"].includes(a.platform) ? ` <span class="badge" title="Read logged out in headless Chrome. Only part of the account shows.">via Chrome, partial</span>` : ""} <span class="small muted">${esc(a.handle)}</span></span>
        <span class="lm">${a.n} posts${a.at ? ` · read ${ago(a.at)}` : " · not read yet"}${a.error ? ` · <span class="err">${esc(a.error)}</span>` : ""}</span><span class="spacer"></span>
        <label class="small"><input type="checkbox" data-socalert="${esc(a.handle)}"${a.alert ? " checked" : ""}> Push</label>
        <button type="button" class="ghost small" data-socdel="${esc(a.handle)}" aria-label="Unfollow ${esc(a.name)}">✕</button></div>`).join("")}</div>` : ""}`;
  if (A.length) {
    h += `<h2>Posts</h2><div class="toolbar"><select id="socacct" aria-label="Account"><option value="">All accounts</option>${A.map(a => `<option value="${esc(a.handle)}"${a.handle === SOC.account ? " selected" : ""}>${esc(a.name)} (${esc(a.platform)})</option>`).join("")}</select>
      <input type="search" id="socq" value="${esc(SOC.q)}" placeholder="Search posts" aria-label="Search posts"><span class="small muted">${n(d.total)} posts${SOC.account ? "" : ", last 14 days"}${d.read_at ? ` · read ${ago(d.read_at)}` : ""}${d.failing ? ` · <span class="err">${n(d.failing)} account${d.failing > 1 ? "s" : ""} not read</span>` : ""}</span></div>
      <div id="socfsum" aria-live="polite"></div>`;
    const post1 = (p, more) => `<div class="li"><div class="lm"><b>${esc(p.name)}</b> <span class="badge">${esc(p.platform)}</span> ${ago(p.ts)}</div>
      <a class="lt" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.title)}</a>
      ${(p.text || "").length > p.title.length + 20 ? `<div class="small">${esc(p.text.slice(0, 600))}${p.text.length > 600 ? "..." : ""}</div>` : ""}${more}</div>`;
    h += d.posts.length ? `<div class="list">${storyGroups(d.posts, post1, "post")}</div>`
      : SOC.account || SOC.q ? `<div class="empty">No posts match. Remove a filter above.</div>` : `<div class="empty">No posts yet. Press Refresh, or wait for the next scheduled read.</div>`;
  }
  const plat = {}; A.forEach(a => { plat[a.platform] = (plat[a.platform] || 0) + 1; });
  $("#v-social").innerHTML = dashSections(h, { key: "soc-", pre: [
    dashGlance([{ v: n(A.length), l: "Accounts", go: "soc-accounts" }, { v: n(d.total || 0), l: "Posts", sub: SOC.account ? "" : "last 14 days", go: "soc-posts" },
      { v: n(A.filter(a => a.alert).length), l: "Pushed to phones" }, { v: n(A.filter(a => a.error).length), l: "Not read", cls: A.some(a => a.error) ? "bad" : "" }], { key: "soc-glance", w: A.length ? 8 : 12, ts: d.read_at || 0 }),
    A.length ? dashCard({ key: "soc-plat", title: "By platform", w: 4, body: dashBars(Object.entries(plat)) }) : ""] });
  const add = async test => {
    const url = $("#socurl").value.trim(); if (!url) return;
    if (!await askData("source", { kind: "social" }, null, test ? "Read it" : "Follow")) return;
    $("#socmsg").textContent = test ? "Reading it" : "Following"; $("#socres").innerHTML = "";
    try {
      const r = await api(`/api/social/add?url=${encodeURIComponent(url)}&name=${encodeURIComponent($("#socname").value.trim())}&alert=${$("#socalert").checked ? 1 : 0}${test ? "&test=1" : ""}`, { method: "POST" });
      if (test) { $("#socmsg").textContent = `${r.account.platform}: ${r.account.handle}`; $("#socres").innerHTML = `<ul class="small">${r.posts.map(p => `<li>${esc(p.title)} <span class="muted">${p.ts ? ago(p.ts) : ""}</span></li>`).join("")}</ul>`; }
      else { toast(`Following ${r.account.name}`); loadSocial(); }
    } catch (e) { $("#socmsg").textContent = e.message; }
  };
  $("#soctest").onclick = () => add(true);
  $("#socadd").onclick = () => add(false);
  $$("#v-social [data-socdel]").forEach(b => b.onclick = async () => { await api(`/api/social/remove?handle=${encodeURIComponent(b.dataset.socdel)}`, { method: "POST" }); if (SOC.account === b.dataset.socdel) SOC.account = ""; loadSocial(); });
  $$("#v-social [data-socalert]").forEach(c => c.onchange = () => api(`/api/social/alert?handle=${encodeURIComponent(c.dataset.socalert)}&on=${c.checked ? 1 : 0}`, { method: "POST" }));
  if ($("#socfsum")) filterSummary($("#socfsum"), null, null, [
    SOC.account && { label: `Account: ${(A.find(a => a.handle === SOC.account) || {}).name || SOC.account}`, clear: () => { SOC.account = ""; } },
    SOC.q && { label: `Search: “${SOC.q}”`, clear: () => { SOC.q = ""; } }], loadSocial);
  const sa = $("#socacct"); if (sa) sa.onchange = () => { SOC.account = sa.value; loadSocial(); };
  const sq = $("#socq"); if (sq) sq.onchange = () => { SOC.q = sq.value.trim(); loadSocial(); };
}
/* ================= shows ================= */
const SHOW_STATUS = { queued: "In line", reading: "Reading now", done: "Read", failed: "Failed", paste: "No transcript yet" };
// When a show posts: at set times (checked then, and 30 and 60 minutes after), or at different times, checked every so many hours.
const SHOW_EVERY = [1, 2, 3, 4, 6, 8, 12, 24];
const showWhen = (sel, attr) => `<select ${attr}><option value="0"${sel ? "" : " selected"}>Posted at set times</option><optgroup label="Posted at different times">${SHOW_EVERY.map(h => `<option value="${h}"${sel === h ? " selected" : ""}>Check every ${h === 1 ? "hour" : `${h} hours`}</option>`).join("")}</optgroup></select>`;
async function loadShows() {
  const d = await api("/api/shows");
  const clock = t => `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
  let h = `<div class="vhead"><div><h1>Shows</h1></div><span class="spacer"></span>
    <button data-task="shows" class="small">Refresh</button></div>
    <h2>Shows <span class="muted">${d.shows.length}</span></h2>
    <details class="region"${d.shows.length ? "" : " open"}><summary>Follow a show</summary>
      <div class="form" style="margin-top:10px"><label>YouTube channel or podcast feed<input type="url" id="shurl" placeholder="youtube.com/@BearIndependent"></label>
        <label>Name<input type="text" id="shname" placeholder="Optional"></label>
        <label>Only titles with<input type="text" id="shonly" placeholder="Optional: SITREP, Daily Brief"></label>
        <label>When it posts${showWhen(0, 'id="shevery"')}</label>
        <label id="shtimesl">Posted at<input type="text" id="shtimes" placeholder="Optional: 07:00, 19:00"></label></div>
      <label class="small" style="display:flex;gap:6px;align-items:center;margin-top:8px"><input type="checkbox" id="shinfo"> Not a news source</label>
      <div class="row" style="margin-top:8px"><button type="button" id="shtest">Test it</button><button type="button" id="shadd" class="primary">Follow</button><span class="small muted" id="shmsg"></span></div>
    </details>
      ${d.shows.length ? `<div class="list shlist">${d.shows.map(s => `<div class="li row"><span class="lt"><b>${esc(s.name)}</b> <span class="badge">${s.feed ? "Podcast" : "YouTube"}</span>
        <span class="lm">${s.n} episodes${s.at ? ` · read ${ago(s.at)}` : " · not read yet"}${s.error ? ` · <span class="err">${esc(s.error)}</span>` : ""}</span></span><span class="spacer"></span>
        ${showWhen(s.every || 0, `class="small" data-shevery="${esc(s.id)}" aria-label="When ${esc(s.name)} posts"`)}
        ${s.every ? "" : `<input type="text" class="small" size="11" data-shtimes="${esc(s.id)}" value="${esc((s.times || []).join(", "))}" placeholder="07:00" aria-label="Times ${esc(s.name)} posts">`}
        <button type="button" class="ghost small" data-shdel="${esc(s.id)}" aria-label="Unfollow ${esc(s.name)}">✕</button></div>`).join("")}</div>` : ""}
    ${channelsHtml(d.channels)}`;
  const rd = Math.max(0, ...d.shows.map(x => x.at || 0)), sf = d.shows.filter(x => x.error).length, wait = d.episodes.filter(e => e.status === "queued").length;
  h += `<h2>Episodes</h2>`;
  if (d.shows.length) h += `<p class="small muted" style="margin:0">${n(d.episodes.length)} episodes${rd ? ` · read ${ago(rd)}` : ""}${wait ? ` · ${n(wait)} in line` : ""}${sf ? ` · <span class="err">${n(sf)} show${sf > 1 ? "s" : ""} not read</span>` : ""}${d.engine ? "" : ` · <span class="err">no speech engine</span>`}</p>`;
  h += d.episodes.length ? `<div class="list eplist">${d.episodes.map(e => `<div class="li"><div class="lm"><b>${esc(e.name)}</b> <span class="badge">${esc(SHOW_STATUS[e.status] || e.status)}</span> ${e.ts ? ago(e.ts) : ""}${e.error ? ` · <span class="err">${esc(e.error)}</span>` : ""}</div>
      <a class="lt" href="${esc(e.video || e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.title)}</a>
      ${(e.points || []).length ? `<ul class="small">${e.points.map(p => `<li><a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${clock(p.t)}</a> ${esc(p.title)}${pointMarks(p, clock)}</li>`).join("")}</ul>` : ""}
      <div class="row eprow">${e.status === "failed" && e.audio ? `<button type="button" class="small" data-shretry="${esc(e.id)}">Try again</button>` : ""}
      ${e.status === "reading" ? "" : `<details class="small"><summary>Paste transcript</summary><textarea rows="6" style="width:100%" data-shtext="${esc(e.id)}" aria-label="Transcript of ${esc(e.title)}"></textarea><button type="button" class="small" data-shpaste="${esc(e.id)}">Make articles</button></details>`}</div></div>`).join("")}</div>`
    : `<div class="empty">No episodes yet. Press Refresh, or wait for the next scheduled read.</div>`;
  const per = {}; d.episodes.forEach(e => { per[e.name] = (per[e.name] || 0) + 1; });
  $("#v-shows").innerHTML = dashSections(h, { key: "sh-", half: ["Shows", "News channels"], pre: [
    dashGlance([{ v: n(d.shows.length), l: "Shows", go: "sh-shows" }, { v: n(d.episodes.length), l: "Episodes", go: "sh-episodes" },
      { v: n(d.episodes.filter(e => (e.points || []).length).length), l: "Read into stories" }, { v: n(wait), l: "In line" },
      { v: n(d.episodes.filter(e => e.status === "failed").length + sf), l: "Failed", cls: sf ? "bad" : "" }], { key: "sh-glance", w: d.episodes.length ? 8 : 12, ts: rd }),
    d.episodes.length ? dashCard({ key: "sh-per", title: "Episodes by show", w: 4, body: dashBars(Object.entries(per), { max: 6 }) }) : ""] });
  const add = async test => {
    const url = $("#shurl").value.trim(); if (!url) return;
    if (!await askData("source", { kind: "shows" }, null, test ? "Read it" : "Follow")) return;
    $("#shmsg").textContent = test ? "Reading it" : "Following";
    try {
      const r = await api(`/api/shows/add?url=${encodeURIComponent(url)}&name=${encodeURIComponent($("#shname").value.trim())}&only=${encodeURIComponent($("#shonly").value.trim())}&info=${$("#shinfo").checked ? 1 : 0}&times=${encodeURIComponent($("#shtimes").value.trim())}&every=${$("#shevery").value}${test ? "&test=1" : ""}`, { method: "POST" });
      if (test) $("#shmsg").textContent = `${r.show.name}: ${r.show.feed ? r.show.feed : "no podcast found, videos only"}`;
      else { toast(`Following ${r.show.name}`); loadShows(); }
    } catch (e) { $("#shmsg").textContent = e.message; }
  };
  $("#shtest").onclick = () => add(true);
  $("#shadd").onclick = () => add(false);
  channelsWire(d.channels);
  $$("#v-shows [data-shdel]").forEach(b => b.onclick = async () => { await api(`/api/shows/remove?id=${encodeURIComponent(b.dataset.shdel)}`, { method: "POST" }); loadShows(); });
  $$("#v-shows [data-shtimes]").forEach(i => i.onchange = async () => { try { const r = await api(`/api/shows/times?id=${encodeURIComponent(i.dataset.shtimes)}&times=${encodeURIComponent(i.value)}`, { method: "POST" }); i.value = r.times.join(", "); toast("Saved"); } catch (e) { toast(e.message); } });
  $$("#v-shows [data-shevery]").forEach(x => x.onchange = async () => { const t = $(`#v-shows [data-shtimes="${CSS.escape(x.dataset.shevery)}"]`);
    try { const r = await api(`/api/shows/times?id=${encodeURIComponent(x.dataset.shevery)}&every=${x.value}&times=${encodeURIComponent(t ? t.value : "")}`, { method: "POST" });
      toast(r.every ? `Checked every ${r.every === 1 ? "hour" : `${r.every} hours`}` : "Checked at its set times"); loadShows(); } catch (e) { toast(e.message); } });
  { const se = $("#shevery"), tl = $("#shtimesl"); if (se && tl) se.onchange = () => { tl.hidden = se.value !== "0"; }; }
  $$("#v-shows [data-shretry]").forEach(b => b.onclick = async () => { if (!await askData("retry", {}, null, "Try again")) return; await api(`/api/shows/retry?id=${encodeURIComponent(b.dataset.shretry)}`, { method: "POST" }); loadShows(); });
  $$("#v-shows [data-shpaste]").forEach(b => b.onclick = async () => {
    const text = $(`#v-shows [data-shtext="${b.dataset.shpaste}"]`).value;
    if (!text.trim()) return;
    const r = await api("/api/shows/paste", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: b.dataset.shpaste, text }) });
    toast(`${r.articles} articles`); loadShows();
  });
}
// News outlets' YouTube channels, read as headlines from each channel's feed.
function channelsHtml(C) {
  if (!C) return "";
  const on = C.list.filter(c => c.on !== false).length;
  return `<h2>News channels <span class="muted">${C.on ? `${on} on` : "Off"}</span></h2>
    <div class="row" style="margin-top:10px"><label class="small" style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="chon"${C.on ? " checked" : ""}> Read news channels</label></div>
    <div class="list chlist">${C.list.map(c => `<div class="li row"><label class="small" style="display:flex;gap:6px;align-items:center"><input type="checkbox" data-chone="${esc(c.id)}"${c.on !== false ? " checked" : ""}><b>${esc(c.name)}</b></label>
      <span class="lm">${c.at ? `${n(c.n || 0)} videos · read ${ago(c.at)}` : "not read yet"}${c.error ? ` · <span class="err">${esc(c.error)}</span>` : ""}</span><span class="spacer"></span>
      <a class="small" href="https://www.youtube.com/channel/${esc(c.id)}" target="_blank" rel="noopener noreferrer">Channel</a>
      <button type="button" class="ghost small" data-chdel="${esc(c.id)}" aria-label="Remove ${esc(c.name)}">✕</button></div>`).join("")}</div>
    <div class="form" style="margin-top:10px"><label>YouTube channel<input type="url" id="churl" placeholder="youtube.com/@Reuters"></label><label>Name<input type="text" id="chname" placeholder="Optional"></label></div>
    <div class="row" style="margin-top:8px"><button type="button" id="chadd">Add</button><button type="button" class="ghost small" id="chstarter">Starter list</button><span class="small muted" id="chmsg"></span></div>`;
}
function channelsWire(C) {
  if (!C) return;
  const save = async b => { try { await post("/api/shows/channels", b); loadShows(); } catch (e) { toast(e.message); } };
  const cb = $("#chon"); if (cb) cb.onchange = async () => {
    if (cb.checked && !await askData("source", { kind: "channels", n: C.list.filter(c => c.on !== false).length }, null, "Turn on")) { cb.checked = false; return; }
    await save({ on: cb.checked }); };
  $$("#v-shows [data-chone]").forEach(x => x.onchange = () => save({ id: x.dataset.chone, on: x.checked }));
  $$("#v-shows [data-chdel]").forEach(x => x.onclick = () => save({ id: x.dataset.chdel, remove: true }));
  const add = $("#chadd"); if (add) add.onclick = async () => { const url = $("#churl").value.trim(); if (!url) return;
    if (!await askData("source", { kind: "channels", n: 1 }, null, "Add")) return;
    $("#chmsg").textContent = "Looking it up"; try { await post("/api/shows/channels", { url, name: $("#chname").value.trim() }); loadShows(); } catch (e) { $("#chmsg").textContent = e.message; } };
  const st = $("#chstarter"); if (st) st.onclick = async () => { if (await confirmDo("Starter list", "<p>Put the starter list of news channels back in place of this one?</p>", "Put it back")) save({ reset: true }); };
}
/* ================= radio ================= */
const RAD = { d: null, cur: null, all: false, draft: {} };
const radScale = { FM: [88, 108], AM: [530, 1700] };
const radPos = (r, list) => r.band === "NET" ? (list.indexOf(r) + 1) / (list.length + 1) * 100
  : (r.freq - radScale[r.band][0]) / (radScale[r.band][1] - radScale[r.band][0]) * 100;
const radTop = { FM: 26, AM: 80, NET: 134 };
function radShown() {
  const d = RAD.d, on = new Set(d.stations.map(s => s.id));
  const seen = new Set();
  return [...d.stations, ...d.rows].filter(r => { if (seen.has(r.id)) return false; seen.add(r.id); return on.has(r.id) || RAD.all || r.news; });
}
function radBand(band, list) {
  const nums = { FM: [88, 92, 96, 100, 104, 108], AM: [530, 700, 900, 1100, 1300, 1500, 1700], NET: [] }[band];
  const mine = list.filter(r => r.band === band), on = new Set(RAD.d.stations.map(s => s.id));
  const live = new Set(RAD.d.stations.filter(s => s.live).map(s => s.id));
  return `<span class="rband" style="top:${radTop[band] + 8}px">${band}</span><div class="rrow" style="top:${radTop[band]}px"><i></i>
    ${nums.map(n => `<span class="rnum" style="left:${(n - radScale[band][0]) / (radScale[band][1] - radScale[band][0]) * 100}%">${n}</span>`).join("")}
    ${mine.map(r => `<button type="button" class="rmark${r.news ? " news" : ""}${on.has(r.id) ? " on" : ""}${live.has(r.id) ? " live" : ""}${r.id === RAD.cur ? " cur" : ""}" data-rmark="${esc(r.id)}" style="left:${radPos(r, mine)}%" title="${esc(r.name)}" aria-label="${esc(r.name)}"></button>`).join("")}</div>`;
}
const radMB = n => n >= 1000 ? `${(n / 1000).toFixed(2)} GB` : n >= 10 ? `${Math.round(n)} MB` : `${n.toFixed(1)} MB`;
function radCost(r, x) {
  const d = RAD.d, rate = r.rate || r.tested || r.kbps || 64;
  const one = rate * 125 * (x.minutes * 60 + d.lead + d.burst) * d.wire / 1e6;
  return { rate, one, month: one * x.times.length * (x.days === "week" ? 21.7 : 30.4) };
}
function radPlan(r) {
  const s = RAD.d.stations.find(x => x.id === r.id) || {};
  return RAD.draft[r.id] || { times: s.times || ["07:00", "17:00"], minutes: s.minutes || 5, days: s.days || "all" };
}
const RBASIS = { measured: "Measured", tested: "Tested", listed: "Listed", guess: "Guess" };
function radDetail(r) {
  const d = RAD.d, on = d.stations.some(s => s.id === r.id), x = radPlan(r), c = radCost(r, x), basis = r.basis || (r.tested ? "tested" : r.kbps ? "listed" : "guess");
  return `<div class="rcost"><div><b>${radMB(c.one)}</b><span>Each listen</span></div><div><b>${radMB(c.month)}</b><span>A month</span></div>
      <div><b>${c.rate} kbps</b><span>${RBASIS[basis]}${r.used_mb ? `, ${radMB(r.used_mb)} used` : ""}</span></div></div>
    <div class="form"><label>Listen at<input type="text" id="rtimes" value="${esc(x.times.join(", "))}" placeholder="07:00, 17:00"></label>
      <label>Minutes each<input type="number" id="rmins" min="1" max="30" value="${x.minutes}"></label>
      <label>Days<select id="rdays"><option value="all"${x.days !== "week" ? " selected" : ""}>Every day</option><option value="week"${x.days === "week" ? " selected" : ""}>Weekdays</option></select></label></div>
    <div class="row" style="margin-top:8px"><button type="button" id="rkeep" class="${on ? "" : "primary"}">${on ? "Stop collecting" : "Collect news"}</button>
      <button type="button" id="rtest">Test the stream</button><button type="button" id="rnow">Listen now</button>
      ${r.homepage ? `<a class="small" href="${esc(r.homepage)}" target="_blank" rel="noopener noreferrer">Station site</a>` : ""}<span class="small muted" id="rmsg">${r.last && !r.last.ok ? esc(r.last.err) : ""}</span></div>`;
}
function radDraw() {
  const d = RAD.d, list = radShown(), r = list.find(x => x.id === RAD.cur) || list[0];
  if (r) RAD.cur = r.id;
  const mine = r ? list.filter(x => x.band === r.band) : [];
  const pct = d.month_mb ? Math.min(1.1, d.plan_mb / d.month_mb) : 0, usedPct = d.month_mb ? Math.min(1, d.used_mb / d.month_mb) : 0;
  const idx = r ? list.indexOf(r) : 0;
  let h = `<div class="vhead"><div><h1>Radio</h1></div><span class="spacer"></span><button class="small" id="rfind">Scan again</button></div>
    ${d.engine ? "" : `<div class="small err" style="margin-bottom:8px">No speech engine. Install it on the System page.</div>`}
    <h2>Receiver</h2><div class="rdial"><div class="rbrand"><span><b>PIQUET</b> RECEIVER</span><span>${esc(d.place || "NO AO SET")}${d.km ? ` · ${d.km} KM` : ""}</span></div>
      <div class="rglass" id="rglass">${radBand("FM", list)}${radBand("AM", list)}${radBand("NET", list)}
        <div class="rneedle" id="rneedle" style="left:${r ? `calc((100% - 46px) * ${radPos(r, mine) / 100})` : "0"};top:${r ? radTop[r.band] - 8 : 0}px;bottom:auto;height:46px"></div></div>
      <div class="rdeck"><div class="rread"><b>${r ? esc(r.name) : "NO SIGNAL"}</b><span>${r ? `${r.band === "NET" ? "NET" : `${r.freq} ${r.band}`}${r.km != null ? ` · ${r.km} km` : ""}${r.state ? ` · ${esc(r.state)}` : ""}` : "Scan to find stations"}</span></div>
        <button type="button" class="rknob" id="rknob" role="slider" aria-label="Tune" aria-valuemin="1" aria-valuemax="${list.length}" aria-valuenow="${idx + 1}" aria-valuetext="${r ? esc(r.name) : ""}" style="transform:rotate(${idx * 24}deg)"></button>
        <div class="rvu" role="img" aria-label="${radMB(d.plan_mb)} planned of ${d.month_mb} MB limit"><svg viewBox="0 0 150 74"><path d="M18 58 A62 62 0 0 1 132 58" fill="none" stroke="#33230f" stroke-width="1.4"/><path d="M104 22 A62 62 0 0 1 132 58" fill="none" stroke="#b5271d" stroke-width="3"/>
          <text x="12" y="70" font-size="9" fill="#33230f">0</text><text x="118" y="70" font-size="9" fill="#b5271d">${d.month_mb}</text><text x="75" y="40" font-size="8.5" text-anchor="middle" fill="#33230f">MB/MO</text>
          <line x1="75" y1="72" x2="75" y2="12" stroke="#1a120a" stroke-width="1.6" style="transform:rotate(${-62 + pct * 112}deg)"/></svg></div></div></div>
    <div class="rcost" style="margin-top:12px"><div><b>${radMB(d.plan_mb)}</b><span>This plan, a month</span><div class="rbar"><i class="${pct > 1 ? "over" : ""}" style="width:${Math.min(100, pct * 100)}%"></i></div></div>
      <div><b>${radMB(d.used_mb)}</b><span>Used this month</span><div class="rbar"><i style="width:${usedPct * 100}%"></i></div></div>
      <div><b>${d.used_minutes} of ${d.day_minutes}</b><span>Minutes today</span></div></div>
    <details class="region"><summary>Limits</summary><div class="form" style="margin-top:8px"><label>MB a month<input type="number" id="rlmb" min="0" value="${d.month_mb}"></label><label>Minutes a day<input type="number" id="rlmin" min="0" value="${d.day_minutes}"></label></div></details>
    <div id="rdetail">${r ? radDetail(r) : ""}</div>
    <h2>Stations</h2><div class="toolbar"><label class="small"><input type="checkbox" id="rall"${RAD.all ? " checked" : ""}> All stations</label><span class="small muted">${n(list.length)} stations</span></div>
    <div class="list">${list.map(x => `<div class="li row"><button type="button" class="ghost small" data-rtune="${esc(x.id)}" aria-label="Tune ${esc(x.name)}">◉</button><span class="lt">${d.stations.some(s => s.id === x.id) ? "<b>" + esc(x.name) + "</b>" : esc(x.name)} <span class="badge">${x.band === "NET" ? "NET" : `${x.freq} ${x.band}`}</span></span><span class="lm">${x.km != null ? `${x.km} km · ` : ""}${x.kbps || "?"} kbps</span></div>`).join("")}</div>
    ${d.listens.length ? `<h2>Heard</h2><div class="list">${d.listens.map(e => `<div class="li"><div class="lm"><b>${esc(e.title)}</b> <span class="badge">${esc(SHOW_STATUS[e.status] || e.status)}</span>${e.error ? ` · <span class="err">${esc(e.error)}</span>` : ""}</div>${(e.points || []).length ? `<ul class="small">${e.points.map(p => `<li>${esc(p.title)}${pointMarks(p)}</li>`).join("")}</ul>` : ""}</div>`).join("")}</div>` : ""}`;
  $("#v-radio").innerHTML = dashSections(h, { key: "rad-", half: ["Stations", "Heard"], pre: [
    dashGlance([{ v: n(d.stations.length), l: "Stations kept", go: "rad-stations" }, { v: n(list.length), l: "In range" }, { v: radMB(d.plan_mb), l: "Plan a month" },
      { v: radMB(d.used_mb), l: "Used this month", cls: d.month_mb && d.used_mb > d.month_mb ? "bad" : "" }, { v: `${n(d.used_minutes)}<small>/${n(d.day_minutes)}</small>`, l: "Minutes today" },
      { v: n(d.listens.length), l: "Heard", go: "rad-heard" }], { key: "rad-glance" })] });
  const tune = id => { RAD.cur = id; radDraw(); const k = $("#rknob"); if (k) k.focus(); };
  const step = n => { if (list.length) tune(list[(idx + n + list.length) % list.length].id); };
  $$("#v-radio [data-rmark]").forEach(b => b.onclick = () => tune(b.dataset.rmark));
  $$("#v-radio [data-rtune]").forEach(b => b.onclick = () => tune(b.dataset.rtune));
  const k = $("#rknob");
  k.onclick = e => step(e.offsetX < k.clientWidth / 2 ? -1 : 1);
  k.onkeydown = e => { if (["ArrowRight", "ArrowUp"].includes(e.key)) { e.preventDefault(); step(1); } else if (["ArrowLeft", "ArrowDown"].includes(e.key)) { e.preventDefault(); step(-1); } };
  k.onwheel = e => { e.preventDefault(); step(e.deltaY > 0 ? 1 : -1); };
  const save = async stations => { RAD.d = await post("/api/radio/save", { stations, month_mb: +$("#rlmb").value, day_minutes: +$("#rlmin").value }); radDraw(); };
  const plans = () => RAD.d.stations.map(s => ({ id: s.id, ...radPlan(s) }));
  $("#rfind").onclick = async () => { $("#rfind").disabled = true; try { RAD.d = await post("/api/radio/find?force=1"); radDraw(); } catch (e) { toast(e.message); $("#rfind").disabled = false; } };
  $("#rall").onchange = () => { RAD.all = $("#rall").checked; radDraw(); };
  ["#rlmb", "#rlmin"].forEach(i => $(i).onchange = () => save(plans()).catch(e => toast(e.message)));
  if (!r) return;
  const read = () => ({ times: $("#rtimes").value.split(/[,\s]+/).filter(Boolean), minutes: Math.max(1, Math.min(30, +$("#rmins").value || 5)), days: $("#rdays").value });
  const change = () => { RAD.draft[r.id] = read(); if (d.stations.some(s => s.id === r.id)) save(plans()).catch(e => toast(e.message)); else radDraw(); };
  ["#rtimes", "#rmins", "#rdays"].forEach(i => $(i).onchange = change);
  $("#rkeep").onclick = () => { const on = d.stations.some(s => s.id === r.id); RAD.draft[r.id] = read(); save(on ? plans().filter(x => x.id !== r.id) : [...plans(), { id: r.id, ...read() }]).catch(e => toast(e.message)); };
  $("#rtest").onclick = async () => { const m = $("#rmsg"); m.textContent = "Measuring for 15 seconds"; $("#rtest").disabled = true;
    try { const t = await post("/api/radio/test", { id: r.id }); r.tested = t.kbps; if (d.stations.some(s => s.id === r.id)) RAD.d = await api("/api/radio"); radDraw(); } catch (e) { m.textContent = e.message; $("#rtest").disabled = false; } };
  $("#rnow").onclick = async () => { try { await post("/api/radio/listen", { id: r.id, minutes: read().minutes }); toast("Listening"); } catch (e) { toast(e.message); } };
}
async function loadRadio() {
  RAD.d = await api("/api/radio");
  if (!RAD.d.rows.length) try { RAD.d = await post("/api/radio/find"); } catch (e) { toast(e.message); }
  radDraw();
}
// The Wire searched and narrowed by precedence; each report stays whole, its own items, BLUF and sources.
const WIRE = { list: [], q: "", lv: "", up: null, end: false };
async function loadWire() {
  const [L, U] = await Promise.all([api("/api/wire"), api("/api/wire/updates").catch(() => null)]);
  WIRE.list = L; WIRE.up = U; WIRE.end = L.length < 20;
  wireDraw();
}
// Older reports: the next 20 kept before the oldest on show.
async function wireOlder(b) {
  const old = Math.min(...WIRE.list.map(w => w.ts || Infinity)); if (!isFinite(old)) return;
  b.disabled = true; b.textContent = "Loading…";
  try { const more = await api(`/api/wire?before=${old}&n=20`); WIRE.list.push(...more); WIRE.end = more.length < 20; wireDraw(); }
  catch (e) { toast(e.message); b.disabled = false; b.textContent = "Older reports"; }
}
// S2 Underground's Intel Updates (from Shows), each with its points at their times, and S2's own pages.
function wireUpdates() {
  const U = WIRE.up; if (!U) return "";
  const clock = t => `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
  return dashCard({ key: "wire-s2", title: "S2 Underground", srcs: U.updates.length ? `${n(U.updates.length)} Intel Updates` : null, w: 4,
    body: `<div class="row wires2l">${U.pages.map(p => `<a class="small" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.name)} ↗</a>`).join("")}</div>
      ${U.updates.length ? `<div class="list wires2">${U.updates.map((e, i) => `<details class="li"${i ? "" : " open"}><summary><b>${esc(e.title)}</b> <span class="small muted">${e.ts ? posted(e.ts) : ""}</span></summary>
        ${e.url ? `<a class="small" href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">Watch ↗</a>` : ""}
        ${e.points.length ? `<ul class="small">${e.points.map(p => `<li>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${clock(p.t || 0)}</a>` : clock(p.t || 0)} ${esc(p.title)}</li>`).join("")}</ul>` : `<p class="small muted">Not read into points yet.</p>`}</details>`).join("")}</div>`
        : `<p class="small muted">No Intel Updates kept yet. Follow S2 Underground on the Shows page.</p>`}` });
}
function wireDraw() {
  const L = WIRE.list, q = WIRE.q.toLowerCase();
  if (!L.length) { $("#wire").innerHTML = `<div class="empty">No Wire reports pulled yet. Open Refresh and pick Pull The Wire.</div>`; return; }
  const lvs = [...new Set(L.map(w => w.precedence).filter(Boolean))];
  const hay = w => [w.bluf, w.analyst, ...(w.items || []).map(i => `${i.label} ${i.text} ${i.analyst || ""}`)].join(" ").toLowerCase();
  const f = L.filter(w => (!WIRE.lv || w.precedence === WIRE.lv) && (!q || q.split(/\s+/).every(t => hay(w).includes(t))));
  const latest = Math.max(...L.map(w => w.ts || 0));
  const pr = {}; L.forEach(w => { if (w.precedence) pr[w.precedence] = (pr[w.precedence] || 0) + 1; });
  const wk = Date.now() / 1000 - 7 * 86400, items = L.reduce((a, w) => a + (w.items || []).length, 0);
  $("#wire").innerHTML = dashGrid([
    dashGlance([{ v: n(L.length), l: "Reports", go: "wire-list" }, { v: n(L.filter(w => w.ts > wk).length), l: "This week" }, { v: n(items), l: "Items" },
      { v: ago(latest), l: "Newest" }], { key: "wire-glance", w: 8, ts: latest }),
    dashCard({ key: "wire-prec", title: "By precedence", w: 4, body: dashBars(Object.entries(pr)) }),
    dashCard({ key: "wire-list", title: "Reports", srcs: f.length === L.length ? String(L.length) : `${f.length} of ${L.length}`, w: WIRE.up ? 8 : 12, body: `<div class="toolbar"><input type="search" id="wq" value="${esc(WIRE.q)}" placeholder="Search the Wire" aria-label="Search the Wire">
      <select id="wlv" aria-label="Precedence"><option value="">Every precedence</option>${lvs.map(l => `<option${l === WIRE.lv ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>
      <span class="small muted">${n(L.length)} reports · newest ${ago(latest)}</span></div><div id="wfsum" aria-live="polite"></div>`
    + (f.length ? f.map(wireBlock).join("") : `<div class="empty">No report matches. Remove a filter above.</div>`)
    + (WIRE.end ? `<p class="small muted">That is every report kept.</p>` : `<button type="button" id="wolder">Older reports</button>`) }), wireUpdates()]);
  const ob = $("#wolder"); if (ob) ob.onclick = () => wireOlder(ob);
  filterSummary($("#wfsum"), f.length, L.length, [WIRE.q && { label: `Search: “${WIRE.q}”`, clear: () => { WIRE.q = ""; } },
    WIRE.lv && { label: WIRE.lv, clear: () => { WIRE.lv = ""; } }], wireDraw, "reports");
  $("#wq").onchange = () => { WIRE.q = $("#wq").value.trim(); wireDraw(); };
  $("#wlv").onchange = () => { WIRE.lv = $("#wlv").value; wireDraw(); };
}
