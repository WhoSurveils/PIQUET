/* ================= CIP ================= */
function cipCard(i) {
  const when = i.ts ? `${dtg(i.ts)} (${ago(i.ts)})` : "undated";
  const cas = [i.killed && `${i.killed} killed`, i.wounded && `${i.wounded} wounded`].filter(Boolean).join(", ");
  const ex = i.extra || {};
  return `<div class="cipcard ${i.kind}">
    <div class="cm"><span class="kind">${esc(i.layer)}</span>${i.type ? `<span>${esc(i.type)}</span>` : ""}</div>
    <div class="ct">${esc(i.title)}</div>
    <div class="cm"><span>${esc(when)}</span><span>${esc([i.state, i.country].filter(Boolean).join(", ") || "location unnamed")}</span>${i.km != null ? `<span>${n(i.km)} km from you</span>` : ""}${cas ? `<span class="up">${esc(cas)}</span>` : ""}${ex.mag ? `<span>M${ex.mag}</span>` : ""}${ex.tsunami ? `<span class="up">tsunami flag</span>` : ""}</div>
    ${i.notes ? `<p>${esc(i.notes)}</p>` : ""}
    ${i.links && i.links.length ? `<div class="ln">${i.links.map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.replace(/^https?:\/\/(www\.)?/, "").split("/")[0])} ↗</a>`).join("")}</div>` : ""}
    ${i.events && i.events.length ? `<div class="evl"><div class="tiny faint">In the news picture</div>${i.events.map(e => `<button data-ev="${esc(e.id)}"><span class="dot ${e.level}"></span>${pic(e, "xs") || "<span></span>"}<span class="eh">${esc(e.headline)}</span><span class="muted">${e.n_sources} src</span></button>`).join("")}</div>` : ""}
  </div>`;
}
const CM_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const R2D = 180 / Math.PI;
const mercY = lat => -R2D * Math.log(Math.tan(Math.PI / 4 + Math.max(-85, Math.min(85, lat)) / R2D / 2));
const cmStamp = ts => { if (!ts) return "undated"; const d = new Date(ts * 1000); return `${d.getDate()} ${CM_MON[d.getMonth()]} ${pad(d.getHours())}:${pad(d.getMinutes())} (${ago(ts)})`; };
function cmKm(a, b) { const r = Math.PI / 180, dl = (b[0] - a[0]) * r, dn = (b[1] - a[1]) * r;
  const x = Math.sin(dl / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dn / 2) ** 2; return 12742 * Math.asin(Math.sqrt(x)); }

// Colour, severity and shape. Events take their precedence; CIP reports their age; hazards amber.
function cmVar(m) {
  if (m.kind === "event") return m.level.toLowerCase();
  if (m.kind === "hazard") return "warn";
  if (m.kind === "site") return "faint";
  const h = m.ts ? (Date.now() / 1000 - m.ts) / 3600 : 1e9;
  return h < 24 ? "flash" : h < 168 ? "immediate" : "routine";
}
function cmSev(m) {
  if (m.kind === "event") return ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"].indexOf(m.level);
  if (m.kind === "site") return 4;
  if (m.kind === "layer") return 3;
  if (m.kind === "hazard") return 2;
  const h = m.ts ? (Date.now() / 1000 - m.ts) / 3600 : 1e9;
  return h < 24 ? 1 : h < 168 ? 2 : 3;
}
function cmIcon(kind, v, ring) {
  if (kind === "layer") return `<svg class="cmic" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true"><path d="M2.5 2.5 H11.5 V11.5 H2.5 Z" fill="${/^#/.test(v) ? v : `var(--${v})`}" stroke="${ring ? "var(--you)" : "var(--panel)"}" stroke-width="${ring ? 2 : 1}"/></svg>`;
  const p = kind === "hazard" ? "M7 1.5 L12.5 11.5 H1.5 Z" : kind === "event" ? "M7 1 L13 7 L7 13 L1 7 Z" : kind === "site" ? "M2.5 2.5 H11.5 V11.5 H2.5 Z" : "M7 2 A5 5 0 1 1 6.99 2 Z";
  return `<svg class="cmic" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true"><path d="${p}" fill="var(--${v})" stroke="${ring ? "var(--you)" : "var(--panel)"}" stroke-width="${ring ? 2 : 1}"/></svg>`;
}

// Search: words match titles, notes, places, regions, layers, themes, outlets and linked headlines.
// Time words narrow the dates: 6h, 3d, 2w, today, yesterday, Oct 2, 2 Oct, 10/2, 2026-10-02, a month
// name, "since Oct 1". Two dates make a range. near, local or AO keeps what is near you.
function cmQuery(q) {
  const out = { words: [], since: null, until: null, near: false }, now = Date.now() / 1000, days = [];
  const toks = (q.toLowerCase().match(/"[^"]+"|\S+/g) || []).map(t => t.replace(/"/g, "").replace(/[,]$/, ""));
  const unit = u => /^(h|hr|hrs|hour|hours)$/.test(u) ? 3600 : /^(d|day|days)$/.test(u) ? 86400 : /^(w|wk|wks|week|weeks)$/.test(u) ? 604800 : 0;
  const FULL = "january february march april may june july august september october november december".split(" ");
  const month = t => FULL.findIndex(f => f.startsWith(t.replace(".", "")));
  const yr = new Date().getFullYear();
  let since = false;
  for (let i = 0; i < toks.length; i++) {
    const t = toks[i]; let m;
    if (t === "since" || t === "after" || t === "from") { since = true; continue; }
    if (t === "last" || t === "past" || t === "in" || t === "on") continue;
    if ((m = t.match(/^(\d+)(h|hr|hrs|hours?|d|days?|w|wks?|weeks?)$/))) { out.since = now - +m[1] * unit(m[2]); continue; }
    if (/^\d+$/.test(t) && toks[i + 1] && unit(toks[i + 1])) { out.since = now - +t * unit(toks[i + 1]); i++; continue; }
    if (t === "today") { const d = new Date(); d.setHours(0, 0, 0, 0); days.push(d); continue; }
    if (t === "yesterday") { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - 1); days.push(d); continue; }
    if ((m = t.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/))) { days.push(new Date(+m[1], m[2] - 1, +m[3])); continue; }
    if ((m = t.match(/^(\d{1,2})\/(\d{1,2})(?:\/(\d{2,4}))?$/))) { days.push(new Date(m[3] ? (m[3].length === 2 ? 2000 + +m[3] : +m[3]) : yr, m[1] - 1, +m[2])); continue; }
    const mi = /^[a-z]{3,9}\.?$/.test(t) ? month(t) : -1;
    if (mi >= 0) {
      const nx = toks[i + 1], pv = out.words[out.words.length - 1];
      if (nx && /^\d{1,2}(st|nd|rd|th)?$/.test(nx)) { days.push(new Date(yr, mi, parseInt(nx))); i++; }
      else if (pv && /^\d{1,2}(st|nd|rd|th)?$/.test(pv)) { out.words.pop(); days.push(new Date(yr, mi, parseInt(pv))); }
      else { out.since = new Date(yr, mi, 1) / 1000; out.until = new Date(yr, mi + 1, 1) / 1000; }
      continue;
    }
    if (t === "near" || t === "nearby" || t === "local" || t === "ao") { out.near = true; continue; }
    out.words.push(t);
  }
  if (days.length) {
    days.sort((a, b) => a - b);
    out.since = days[0] / 1000;
    out.until = since && days.length === 1 ? null : days[days.length - 1] / 1000 + 86400;
  }
  return out;
}

function cmBuild(d) {
  const here = d.here, R = d.radius || 300, all = [];
  const st = ((PROF || {}).state || "").toLowerCase();
  for (const i of d.items) {
    const evs = i.events || [];
    all.push({ key: "c:" + i.id, kind: i.kind, lat: i.lat, lon: i.lon, ts: i.ts, title: i.title, near: !!i.near, km: i.km, linked: evs.length > 0, item: i,
      place: [i.state, i.country].filter(Boolean).join(", "),
      hay: [i.title, i.notes, i.layer, i.type, i.country, i.state, i.s2 ? "s2" : "", ...evs.map(e => e.headline)].join(" ").toLowerCase() });
  }
  for (const e of d.events) {
    all.push({ key: "e:" + e.id, kind: "event", lat: e.lat, lon: e.lon, ts: e.ts, title: e.headline, level: e.level, km: e.km, ev: e,
      near: e.local || (e.km != null && e.km <= R) || (!!st && e.place.toLowerCase() === st), linked: e.theaters.length > 0 || e.wire,
      place: e.place, hay: [e.headline, e.place, e.level, e.cat, e.src, ...e.countries, ...e.regions, ...e.theaters, ...e.groups, e.wire ? "wire" : ""].join(" ").toLowerCase() });
  }
  d.sites.forEach((s, i) => {
    const km = here ? Math.round(cmKm(here, [s[0], s[1]])) : null;
    all.push({ key: "s:" + i, kind: "site", lat: s[0], lon: s[1], ts: null, title: s[4] || s[3], km, near: km != null && km <= R, linked: false,
      item: { layer: s[2], type: s[3], status: s[5] }, place: s[2], hay: [s[2], s[3], s[4], s[5]].join(" ").toLowerCase() });
  });
  // Map layers added under Sources, each in its own colour.
  // A record's own colour is its publisher's symbol (S2's symbology), when the layer had one.
  for (const L of CM.ml) (L.recs || []).forEach(([lat, lon, title, ts, notes, shape, fields, own], i) => {
    const km = here ? Math.round(cmKm(here, [lat, lon])) : null, color = own || L.color;
    all.push({ key: `l:${L.id}:${i}`, kind: "layer", lat, lon, ts, title, km, near: km != null && km <= R, linked: false, color,
      item: { layer: L.title, notes, shape, fields, color }, place: L.title, hay: [title, notes, L.title, ...Object.values(fields || {})].join(" ").toLowerCase() });
  });
  all.forEach(m => { m.x = m.lon; m.y = mercY(m.lat); m.sev = cmSev(m); });
  return all;
}


// The map layers added under Sources that are on, with their records.
async function cmLoadLayers() {
  try { const { layers } = await api("/api/maplayers");
    CM.ml = (await Promise.all(layers.filter(L => L.on && L.count).map(L => api(`/api/maplayers/data?id=${encodeURIComponent(L.id)}`).catch(() => null)))).filter(Boolean); }
  catch (_) { CM.ml = []; }
}

function cmRow(m) {
  const flags = [m.near && `<span class="cmf you">in your AO</span>`, m.linked && `<span class="cmf">linked to news</span>`,
    m.item && m.item.s2 && `<span class="cmf">S2</span>`, m.ev && m.ev.wire && `<span class="cmf">The Wire</span>`].filter(Boolean).join("");
  const meta = [m.kind === "site" ? "" : cmStamp(m.ts), m.place, m.km != null ? `${n(m.km)} km` : "",
    m.kind === "event" ? `${m.level.toLowerCase()}, ${m.ev.n} outlets` : m.item ? [m.item.layer, m.item.type].filter(Boolean).join(", ") : ""].filter(Boolean).join(" · ");
  const cs = m.item ? [m.item.country].filter(Boolean) : m.ev ? m.ev.countries || [] : [];
  return `<button type="button" class="cmrow${CM.sel === m.key ? " on" : ""}" data-cm="${esc(m.key)}">${cmIcon(m.kind, m.color || cmVar(m), m.near)}<span><b>${flagRow(cs, 2)}${esc(m.title)}</b><small>${esc(meta)}</small>${m.why ? `<small class="cmwhy">${esc(m.why)}</small>` : ""}${flags ? `<span class="cmfs">${flags}</span>` : ""}</span></button>`;
}
function cmPop(m) {
  const x = `<button type="button" class="cmx" data-popx aria-label="Close">×</button>`;
  if (m.kind === "event") {
    const e = m.ev;
    return `${x}${pic(e, "big")}<div class="cmph"><span class="lv ${e.level}">${e.level}</span><span class="muted small">${esc(e.place)}${e.km != null ? ` · ${n(e.km)} km` : ""}</span></div>
      <b class="cmpt">${flagRow(e.countries, 3)}${esc(e.headline)}</b>
      <div class="small muted">Posted ${esc(cmStamp(e.ts))} by ${esc(e.src)} · ${plural(e.n, "outlet")}${e.last && e.last - e.ts > 300 ? ` · latest ${esc(cmStamp(e.last))}` : ""}</div>
      ${e.theaters.length || e.groups.length ? `<div class="small">${esc([...e.theaters.map(t => "War Room: " + t), ...e.groups.map(g => "Group: " + g)].join(" · "))}</div>` : ""}
      <div class="row small"><a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">Read at ${esc(e.src)} ↗</a><span class="spacer"></span><button type="button" data-ev="${esc(e.id)}">Open</button><button type="button" class="primary" data-track="${esc(e.id)}">Track relevance</button></div>`;
  }
  if (m.kind === "layer") {
    const i = m.item, f = Object.entries(i.fields || {});
    return `${x}<div class="cmph"><span class="kind" style="border-color:${esc(i.color)};color:${esc(i.color)}">${esc(i.layer)}</span></div><b class="cmpt">${esc(m.title)}</b>
      <div class="small muted">${esc([m.ts ? cmStamp(m.ts) : "", m.km != null ? n(m.km) + " km from you" : "", `${m.lat.toFixed(5)}, ${m.lon.toFixed(5)}`].filter(Boolean).join(" · "))}</div>
      ${i.notes ? `<p class="small cmnote">${esc(i.notes)}</p>` : ""}
      ${f.length ? `<table class="cmfld small">${f.map(([k, v]) => `<tr><th>${esc(k.replace(/_/g, " "))}</th><td>${/^https?:\/\//.test(v) ? `<a href="${esc(v)}" target="_blank" rel="noopener noreferrer">${esc(v.replace(/^https?:\/\/(www\.)?/, "").slice(0, 40))} ↗</a>` : esc(v)}</td></tr>`).join("")}</table>` : ""}`;
  }
  if (m.kind === "site") {
    const s = m.item;
    return `${x}<div class="cmph"><span class="kind">${esc(s.layer)}</span></div><b class="cmpt">${esc(m.title)}</b><div class="small muted">${esc([s.type, s.status, m.km != null ? n(m.km) + " km from you" : ""].filter(Boolean).join(" · "))}</div>`;
  }
  const i = m.item, cas = [i.killed && `${i.killed} killed`, i.wounded && `${i.wounded} wounded`].filter(Boolean).join(", ");
  return `${x}<div class="cmph"><span class="kind">${esc(i.layer)}</span>${i.type ? `<span class="small muted">${esc(i.type)}</span>` : ""}${i.s2 ? `<span class="cmf">S2</span>` : ""}</div>
    <b class="cmpt">${flagRow([i.country].filter(Boolean), 1)}${esc(i.title)}</b>
    <div class="small muted">${esc(cmStamp(i.ts))} · ${esc(m.place || "place unnamed")}${i.km != null ? ` · ${n(i.km)} km from you` : ""}${cas ? ` · <span class="up">${esc(cas)}</span>` : ""}</div>
    ${i.notes ? `<p class="small cmnote">${esc(i.notes)}</p>` : ""}
    ${(i.links || []).length ? `<div class="small cmln">${i.links.map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.replace(/^https?:\/\/(www\.)?/, "").split("/")[0])} ↗</a>`).join("")}</div>` : ""}
    ${(i.events || []).length ? `<div class="tiny faint" style="margin-top:6px">In the news picture</div>${i.events.map(e => `<div class="cmpe"><span class="dot ${e.level}"></span><button type="button" class="linklike" data-ev="${esc(e.id)}">${esc(e.headline)}</button><button type="button" class="small" data-track="${esc(e.id)}">Track</button></div>`).join("")}` : ""}`;
}


document.addEventListener("click", e => {
  const b = e.target.closest("[data-track]"); if (!b) return;
  e.preventDefault(); e.stopPropagation(); trackRelevance(b.dataset.track);
}, true);
// Track relevance has its own address, #track=<event>, so a tracked event can be bookmarked or shared.
function trackRelevance(id) {
  if ($("#drawer").classList.contains("on")) closeDrawer();
  location.hash = "#track=" + encodeURIComponent(id);
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-watch]"); if (!b) return;
  if (!await askData("watch", { q: b.dataset.watch }, null, "Watch")) return;
  try { await api(`/api/topic?q=${encodeURIComponent(b.dataset.watch)}&watch=1&crawl=0`, { method: "POST" }); b.outerHTML = '<span class="badge">watched</span>'; toast(`Tracking ${b.dataset.watch}. It is crawled every hour.`); }
  catch (err) { toast(err.message); }
});


/* ================= the CIP board =================
   A watch floor's picture in one screen: the AO's status by line (incidents, weather, airspace, power, natural hazards,
   news, sites), the significant activity of the last 24 hours, every S2 layer as it is published with its tempo, the
   countries most active and the names recurring in the news. Anything on it opens its reports in the drawer, where the
   time frame and order can change and each report opens its card in place. */
// The CIP's tabs on the HUB.
const CIP_TABS = [["desk", "Shift Desk"], ["board", "Board"], ["sectors", "Sectors"], ["map", "Map"]];
const CM = { d: null, m: null, all: [], ml: [], byKey: {}, sel: null, track: null, pendingTrack: null, sheet: null, lists: {}, nas: null,
  page: (() => { try { const v = localStorage.getItem("piquet.cippage"); return CIP_TABS.some(x => x[0] === v) ? v : "desk"; } catch (_) { return "desk"; } })(),
  sec: (() => { try { return localStorage.getItem("piquet.cipsec") || ""; } catch (_) { return ""; } })(), mtime: "7d", mkinds: new Set(["incident", "hazard", "event", "layer"]), msort: "new" };
const CM_KIND = { incident: "CIP report", hazard: "Hazard", event: "News event", site: "Mapped site", layer: "Map layer" };
const CP_TIMES = [["24h", 24], ["7d", 168], ["30d", 720], ["all", 0]];
const CP_OFFICIAL = { "NWS alerts": "weather", "FAA TFRs": "air", "Power outages": "power" };
const cpNow = () => Date.now() / 1000;
const cpIn = (m, h) => !!m.ts && cpNow() - m.ts < h * 3600;
// The date-time group in Zulu: DDHHMMZ MON YY.
const cpZulu = (ts = cpNow()) => { const d = new Date(ts * 1000); return `${pad(d.getUTCDate())}${pad(d.getUTCHours())}${pad(d.getUTCMinutes())}Z ${CM_MON[d.getUTCMonth()].toUpperCase()} ${String(d.getUTCFullYear()).slice(2)}`; };

async function loadCip() {
  const [d, m, nas] = await Promise.all([api("/api/cip"), api("/api/cipmap"), api("/api/tfr").catch(() => null), cmLoadLayers()]);
  if (!d.at) {
    CM.frame = false; $("#v-cip").innerHTML = `<div class="empty">The S2 CIP has not been pulled yet. Open Refresh and pick Pull the S2 CIP. It takes under a minute.</div>`;
    return;
  }
  CM.d = d; CM.m = m; CM.nas = nas && nas.on ? nas : null;
  cpIndex();
  cpRender();
  if (CM.pendingTrack) { const id = CM.pendingTrack; CM.pendingTrack = null; cmTrack(id); }
}
function cpIndex() {
  CM.all = cmBuild(CM.m);
  CM.byKey = Object.fromEntries(CM.all.map(m => [m.key, m]));
}

// ---- what the board counts
// Each line of the AO: its reports, and its light (alert, watch or clear) by what is in force.
function cpLines() {
  const near = CM.all.filter(m => m.near), lay = m => (m.item && m.item.layer) || "";
  const nws = near.filter(m => lay(m) === "NWS alerts"), tfr = near.filter(m => lay(m) === "FAA TFRs"), pow = near.filter(m => lay(m) === "Power outages");
  const inc = near.filter(m => m.kind === "incident" && cpIn(m, 168));
  const nat = near.filter(m => m.kind === "hazard" && !CP_OFFICIAL[lay(m)]);
  const news = near.filter(m => m.kind === "event" && cpIn(m, 24) && (m.level === "FLASH" || m.level === "IMMEDIATE"));
  const sites = near.filter(m => m.kind === "site");
  const nat_ = CM.nas ? CM.nas.national || [] : [];
  return [
    { id: "inc", label: "Incidents", src: "S2", rows: inc, light: inc.some(m => cpIn(m, 24)) ? "alert" : inc.length ? "watch" : "clear" },
    { id: "wx", label: "Weather", src: "NWS", rows: nws, light: nws.some(m => /Warning|Emergency/i.test(m.item.type || m.title)) ? "alert" : nws.length ? "watch" : "clear" },
    { id: "air", label: "Airspace", src: "FAA", rows: tfr, light: nat_.some(a => a.kind !== "other") ? "alert" : tfr.length || nat_.length ? "watch" : "clear", extra: nat_.map(a => a.title) },
    { id: "pow", label: "Power", src: "ODIN", rows: pow, light: pow.some(m => (m.item.extra || {}).tripwire) ? "alert" : pow.length ? "watch" : "clear" },
    { id: "nat", label: "Natural hazards", src: "USGS · NOAA · fires", rows: nat, light: nat.some(m => /Tornado|Flash Flood|Tsunami/i.test(lay(m) + " " + m.title)) ? "alert" : nat.length ? "watch" : "clear" },
    { id: "news", label: "News", src: "Flash · Immediate", rows: news, light: news.some(m => m.level === "FLASH") ? "alert" : news.length ? "watch" : "clear" },
    { id: "site", label: "Sites", src: "mapped", rows: sites, light: "" },
  ];
}
// How much a report matters in the last day's log: casualties, the AO, a news link, a warning in force, a Flash event.
function cpWeight(m) {
  let w = m.near ? 40 : 0;
  if (m.kind === "incident") w += 30 + (m.item.killed || 0) * 5 + (m.item.wounded || 0) * 2 + (m.linked ? 15 : 0);
  else if (m.kind === "hazard") w += ((m.item.extra || {}).tripwire || /Warning|Emergency/i.test(m.item.type || "") ? 35 : 5);
  else if (m.kind === "event") w += m.level === "FLASH" ? 60 : m.level === "IMMEDIATE" ? 35 : 0;
  return w;
}
// Per day for the last n days, oldest first.
function cpDays(rows, nd = 7) {
  const out = Array(nd).fill(0), now = cpNow();
  for (const m of rows) { if (!m.ts) continue; const i = Math.floor((now - m.ts) / 86400); if (i >= 0 && i < nd) out[nd - 1 - i]++; }
  return out;
}
// The last 24 hours against the usual day (the seven before it).
function cpTempo(rows) {
  const now = cpNow(), d24 = rows.filter(m => m.ts && now - m.ts < 86400).length;
  const prior = rows.filter(m => m.ts && now - m.ts >= 86400 && now - m.ts < 8 * 86400).length / 7;
  return { d24, usual: prior, x: prior ? d24 / prior : null };
}
const cpX = t => t.x == null ? "" : `<span class="cptempo ${t.x >= 1.5 ? "up" : t.x <= .67 ? "down" : ""}">${t.x >= 10 ? Math.round(t.x) : t.x.toFixed(1)}×</span>`;

// ---- the board
function cpHead() {
  const d = CM.d, now = cpNow(), nas = CM.nas ? (CM.nas.national || []) : [];
  return `<div class="cphead">
      <div class="cpttl"><div class="cpclass">Unclassified · open source · common intelligence picture</div>
        <div class="cpdtg"><b class="mono" id="cpz">${cpZulu()}</b><span>${esc(hhmm(now).slice(0, 5))} local</span><span>S2 updated ${ago(d.at)}</span><a href="${esc(d.source)}" target="_blank" rel="noopener noreferrer">S2's map ↗</a></div></div>
      <form class="cpsearch" id="cpsearch" role="search"><input type="search" id="cpq" placeholder="Search: drone · Texas · Oct 2 · 3d · near" aria-label="Search the CIP" autocomplete="off"><button type="submit">Search</button></form>
    </div>
    ${nas.map(a => `<div class="nasban ${a.kind === "other" ? "amber" : ""}"><b>FAA national: ${esc(a.title)}</b> <span>advisory ${esc(a.num)}, sent ${esc(a.sent)}</span> <a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">Read it</a></div>`).join("")}`;
}
/* The HUB in tabs: the Shift Desk, Board, Sectors and Map are cards under the CIP's head (dash.js), one
   on show at a time, picked by the HUB's tabs; Arrange still sizes them. The map's card is the window's full height. */
function cpFrame() {
  const V = $("#v-cip");
  if (CM.frame && V.querySelector(":scope > .cpdash")) { const h = V.querySelector(":scope > .cpheadw"); if (h && !h.contains(document.activeElement)) h.innerHTML = cpHead(); return; }
  CM.frame = true;
  V.innerHTML = `<div class="cpheadw">${cpHead()}</div><div id="cptrack"></div>` + dashGrid(CIP_TABS.map(([k, l]) =>
    `<section class="dcard cpd" data-arr="cip-${k}" data-arrl="${l}" data-cpgrp="${k}" id="cipc-${k}"${k === CM.page ? "" : " hidden"}><header class="dhead"><h3>${l}</h3><span data-cpdf="${k}"></span></header><div class="dbody" id="cipp-${k}"></div></section>`), "cpdash");
}
// The CIP tab picked on the HUB shown, the others hidden (a map on a hidden tab shapes itself once shown).
function cpShowTab() { $$("#v-cip [data-cpgrp]").forEach(c => { c.hidden = c.dataset.cpgrp !== CM.page; }); if (typeof fitSoon === "function") fitSoon(); }
function cpFresh() { $$("#v-cip [data-cpdf]").forEach(x => { x.innerHTML = x.dataset.cpdf === "desk" ? "" : dashFresh(CM.d.at, { stale: 12 * 3600 }); }); }
function cpRender() {
  cpFrame(); cpFresh();
  cpBoardRender(); cpDeskRender(); cpSectRender(); cpMapRender();
  if (CM.track) cpTrackDraw();
  cpClock();
}
function cpBoardRender() {
  const B = $("#cipp-board"); if (!B) return;
  const d = CM.d, P = PROF || {}, all = CM.all;
  const where = [P.city, P.state].filter(Boolean).join(", ") || P.country || "";
  const reps = all.filter(m => m.kind === "incident"), tempo = cpTempo(reps);
  const day = reps.filter(m => cpIn(m, 24)), killed = day.reduce((a, m) => a + (m.item.killed || 0), 0), wounded = day.reduce((a, m) => a + (m.item.wounded || 0), 0);
  const haz = all.filter(m => m.kind === "hazard"), nearN = all.filter(m => m.near && m.kind !== "site" && (m.kind === "hazard" || cpIn(m, 168))).length;
  const linked = reps.filter(m => m.linked && cpIn(m, 168)).length;
  // The AO's lines are on the Shift Desk card, so the Board leaves them out.
  B.innerHTML = `<div class="cpread">
      ${cpTile("sig", n(tempo.d24), "S2 reports, 24h", cpX(tempo), tempo.usual ? `usual day ${tempo.usual < 10 ? tempo.usual.toFixed(1) : Math.round(tempo.usual)}` : "")}
      ${cpTile("cas", killed || wounded ? `${n(killed)}<small>/${n(wounded)}</small>` : "0", "Killed / wounded, 24h", "", killed || wounded ? "as S2 reports them" : "", killed ? "flash" : "")}
      ${cpTile("haz", n(haz.length), "Active hazards", "", "", haz.length ? "warn" : "")}
      ${cpTile("ao", n(nearN), where ? `In your AO` : "In your AO (not set)", "", where ? `${esc(where)} · ${n(d.radius)} km` : "", nearN ? "you" : "")}
      ${cpTile("lnk", n(linked), "In the news, 7d", "", "CIP reports a news event matches")}
    </div>
    <section class="cppanel cpsig"><div class="cpph"><h2>Significant activity</h2><span class="muted">last 24 hours</span><span class="spacer"></span><button type="button" class="ghost small" data-cpopen="day">All 24h</button></div><div id="cpsiglist"></div></section>
    <section class="cppanel cpboard" id="cpboard"><div class="cpph"><h2>S2 layers</h2><span class="muted">7 days, by day · 24h against the usual day</span></div>${cpLayers()}</section>`;
  // The significant activity: the weightiest of the last day, newest first.
  const sig = all.filter(m => m.kind !== "site" && m.kind !== "layer" && cpIn(m, 24) && cpWeight(m) >= 30).sort((a, b) => cpWeight(b) - cpWeight(a)).slice(0, 12).sort((a, b) => b.ts - a.ts);
  cpList("cpsiglist", "sig", sig, 12, `<p class="cpnone">Nothing significant in the last 24 hours.</p>`, true);
  $$("#cipp-board .opset").forEach(a => a.onclick = ev => { ev.preventDefault(); openSettings(); });
}
function cpTile(id, big, label, tag = "", sub = "", tone = "") {
  return `<button type="button" class="cptile ${tone}" data-cpopen="${id}"><span class="cptl">${label}</span><b>${big}${tag}</b><span class="cpts">${sub}</span></button>`;
}
function cpAo(where) {
  if (!where && !CM.d.here) return `<p class="cpnone"><a href="#" class="opset">Set your city or coordinates</a> to see your AO.</p>`;
  const W = { alert: "Alert", watch: "Watch", clear: "Clear" };
  return `<div class="cplines">${cpLines().map(L => {
    const top = L.rows.slice().sort((a, b) => cpWeight(b) - cpWeight(a) || (b.ts || 0) - (a.ts || 0))[0];
    const line = (L.extra || [])[0] || (top ? top.title : "");
    return `<button type="button" class="cpline ${L.light}" data-cpopen="ao:${L.id}"${L.rows.length || (L.extra || []).length ? "" : " data-empty"}>
      ${L.light ? `<span class="cplight" aria-hidden="true"></span>` : `<span class="cplight off" aria-hidden="true"></span>`}
      <span class="cplab"><b>${L.label}</b><small>${esc(L.src)}</small></span>
      <span class="cplast">${line ? esc(line) : `<span class="muted">None</span>`}</span>
      <span class="cpn">${n(L.rows.length)}</span>${L.light ? `<span class="cpw">${W[L.light]}</span>` : `<span class="cpw"></span>`}</button>`; }).join("")}</div>`;
}
// Every S2 layer as S2 publishes it, under S2's own groups; the agencies' feeds and the map layers added under Sources after.
function cpLayers() {
  const byL = {};
  for (const m of CM.all) { const L = m.kind === "event" || m.kind === "site" ? "" : (m.item && m.item.layer) || ""; if (L) (byL[L] = byL[L] || []).push(m); }
  const groups = [], gi = {};
  const put = (g, title, s2) => { if (!(g in gi)) { gi[g] = groups.length; groups.push({ g, cards: [] }); } groups[gi[g]].cards.push({ title, s2, rows: byL[title] || [] }); };
  for (const L of CM.d.layers || []) put(L.group === "Official" ? "Agencies" : L.group || "S2", L.title, L.s2);
  for (const L of CM.ml) if (!(CM.d.layers || []).some(x => x.title === L.title)) put("Your map layers", L.title, false);
  return groups.map(G => {
    const live = G.cards.filter(c => c.rows.some(m => m.kind === "hazard" || m.kind === "layer" || cpIn(m, 168)));
    const quiet = G.cards.filter(c => !live.includes(c));
    return `<div class="cplg"><h3>${esc(G.g)}</h3><div class="cpcards">${live.map(cpCard).join("")}</div>
      ${quiet.length ? `<div class="cpquiet"><span class="muted">Quiet 7 days</span>${quiet.map(c => `<button type="button" class="chipb" data-cpopen="layer:${esc(c.title)}">${esc(c.title)}${c.rows.length ? ` <span class="muted">${n(c.rows.length)}</span>` : ""}</button>`).join("")}</div>` : ""}</div>`;
  }).join("");
}
function cpCard(c) {
  const t = cpTempo(c.rows), days = cpDays(c.rows), w7 = c.rows.filter(m => cpIn(m, 168)), standing = c.rows.filter(m => m.kind === "hazard" || m.kind === "layer");
  const latest = c.rows.slice().sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 2);
  const k7 = w7.reduce((a, m) => a + ((m.item && m.item.killed) || 0), 0);
  const big = standing.length && !w7.length ? standing.length : t.d24, lab = standing.length && !w7.length ? "in force" : "24h";
  return `<button type="button" class="cpcard${t.x != null && t.x >= 1.5 ? " hot" : ""}" data-cpopen="layer:${esc(c.title)}">
    <span class="cpct">${esc(c.title)}</span>
    <span class="cpcn"><b>${n(big)}</b><small>${lab}</small>${cpX(t)}<span class="spacer"></span>${spark(days, 84, 26)}</span>
    <span class="cpcm">${n(w7.length)} in 7 days${k7 ? ` · <span class="up">${n(k7)} killed</span>` : ""}</span>
    ${latest.map(m => `<span class="cpcl"><i>${m.ts ? esc(dtg(m.ts)) : ""}</i>${esc(m.title)}</span>`).join("")}</button>`;
}
function cpClock() { clearInterval(CM.clk); CM.clk = setInterval(() => { const z = $("#cpz"); if (!z) { clearInterval(CM.clk); return; } z.textContent = cpZulu(); }, 20000); }

// ---- lists: rows that open their card in place
function cpList(elId, id, rows, limit, empty, compact) {
  CM.lists[id] = { rows, limit, empty, compact, el: elId };
  cpListDraw(id);
}
function cpListDraw(id) {
  const L = CM.lists[id], el = L && document.getElementById(L.el); if (!el) return;
  const list = L.rows.slice(0, L.limit);
  // Fixed, slim cards, as many as fit across; a card opens whole in a popup, never unfolding in the list.
  el.innerHTML = `<div class="cprows cpcardrows${L.compact ? " cplog" : ""}" data-cpl="${id}">${list.map(m => L.compact ? cpLogRow(m) : cmRow(m)).join("") || L.empty}
    ${L.rows.length > list.length ? `<button class="more" data-cpmore>Show more (${n(L.rows.length - list.length)} left)</button>` : ""}</div>`;
}
function cpLogRow(m) {
  const cas = m.item ? [m.item.killed && `${m.item.killed} killed`, m.item.wounded && `${m.item.wounded} wounded`].filter(Boolean).join(", ") : "";
  const what = m.kind === "event" ? m.level : (m.item && m.item.layer) || CM_KIND[m.kind];
  const cs = m.item ? [m.item.country].filter(Boolean) : m.ev ? m.ev.countries || [] : [];
  return `<button type="button" class="cplr${CM.sel === m.key ? " on" : ""} ${cmVar(m)}" data-cm="${esc(m.key)}"><span class="cplt mono">${m.ts ? esc(dtg(m.ts)) : ""}</span>
    <span class="cplb"><b>${flagRow(cs, 2)}${esc(m.title)}</b><small>${esc([what, m.place].filter(Boolean).join(" · "))}${cas ? ` · <span class="up">${esc(cas)}</span>` : ""}${m.near ? ` <span class="cmf you">in your AO</span>` : ""}</small></span></button>`;
}
document.addEventListener("click", e => {
  const box = e.target.closest("[data-cpl]"); if (!box) return;
  const id = box.dataset.cpl;
  if (e.target.closest("[data-popx]")) { CM.sel = null; cpListDraw(id); return; }
  if (e.target.closest("[data-cpmore]")) { CM.lists[id].limit += 100; cpListDraw(id); return; }
  const r = e.target.closest("[data-cm]"); if (!r) return;
  const m = CM.byKey[r.dataset.cm]; if (!m) return;
  cardPop(m.title || "Report", `<div class="cmpop cmin">${cmPop(m).replace(/^<button[^>]*data-popx[^>]*>×<\/button>/, "")}</div>`, "cppop");
});

// ---- the drawer: what a tile, line, card, country or search holds
const CP_SORTS = [["new", "Newest"], ["sev", "Most severe"], ["near", "Nearest"]];
function cpSheet(key) {
  const lay = m => (m.item && m.item.layer) || "";
  let title, fn, time = "7d";
  if (key === "sig") { title = "S2 reports"; fn = m => m.kind === "incident"; time = "24h"; }
  else if (key === "day") { title = "Last 24 hours"; fn = m => m.kind !== "site" && m.kind !== "layer" && cpWeight(m) >= 30; time = "24h"; }
  else if (key === "cas") { title = "Killed or wounded"; fn = m => m.item && (m.item.killed || m.item.wounded); time = "24h"; }
  else if (key === "haz") { title = "Active hazards"; fn = m => m.kind === "hazard"; time = "all"; }
  else if (key === "ao") { title = "In your AO"; fn = m => m.near && m.kind !== "site"; }
  else if (key === "lnk") { title = "CIP reports in the news"; fn = m => m.kind === "incident" && m.linked; }
  else if (key.startsWith("ao:")) { const L = cpLines().find(x => x.id === key.slice(3)); if (!L) return; const ks = new Set(L.rows.map(m => m.key));
    title = `AO · ${L.label}`; fn = m => ks.has(m.key); time = "all"; }
  else if (key.startsWith("layer:")) { const t = key.slice(6); title = t; fn = m => lay(m) === t && m.kind !== "event"; }
  else if (key.startsWith("ctry:")) { const c = key.slice(5); title = c; fn = m => m.kind !== "site" && (m.item ? m.item.country === c : (m.ev && (m.ev.countries || [])[0] === c)); }
  else if (key === "kev") { cpKevSheet(); return; }
  else if (key.startsWith("sector:")) { const S_ = cpSectList().find(x => x.id === key.slice(7)); if (!S_) return; title = S_.label; fn = m => cpSectOf(m, S_); }
  else if (key.startsWith("q:")) { const Q = cmQuery(key.slice(2)); title = `“${key.slice(2)}”`; time = "all";
    fn = m => (!Q.near || m.near) && (Q.since == null || (m.ts && m.ts >= Q.since)) && (Q.until == null || (m.ts && m.ts < Q.until)) && Q.words.every(w => m.hay.includes(w)); }
  else return;
  CM.sheet = { key, title, fn, time, sort: "new" }; CM.sel = null;
  showDrawer(`<div class="cpsh" id="cpsh"></div>`);
  cpSheetDraw();
}
function cpSheetDraw() {
  const S = CM.sheet, box = $("#cpsh"); if (!S || !box) return;
  const hrs = (CP_TIMES.find(t => t[0] === S.time) || [0, 0])[1], now = cpNow();
  const rows = CM.all.filter(m => S.fn(m) && (!hrs || !m.ts && (m.kind === "hazard" || m.kind === "site" || m.kind === "layer") || (m.ts && now - m.ts < hrs * 3600)));
  const by = { new: (a, b) => (b.ts || 0) - (a.ts || 0), sev: (a, b) => a.sev - b.sev || cpWeight(b) - cpWeight(a) || (b.ts || 0) - (a.ts || 0), near: (a, b) => (a.km ?? 1e9) - (b.km ?? 1e9) }[S.sort];
  rows.sort(by);
  box.innerHTML = `<div class="cpshh"><div class="cpclass">CIP</div><h2>${esc(S.title)}</h2><span class="muted">${plural(rows.length, "report")}</span></div>
    <div class="row cpsht"><div class="seg" role="group" aria-label="Time frame">${CP_TIMES.map(([k]) => `<button type="button" data-cpt="${k}" class="${S.time === k ? "on" : ""}">${k === "all" ? "All" : k}</button>`).join("")}</div>
      <select data-cps aria-label="Order">${CP_SORTS.map(([k, l]) => `<option value="${k}"${S.sort === k ? " selected" : ""}>${l}</option>`).join("")}</select></div>
    <div id="cpshl"></div>`;
  cpList("cpshl", "sheet", rows, 100, `<p class="cpnone">Nothing in this time frame. Try a longer one.</p>`, false);
}
document.addEventListener("click", e => {
  const o = e.target.closest("[data-cpopen]"); if (o && o.closest("#v-cip")) { e.preventDefault(); cpSheet(o.dataset.cpopen); return; }
  const q = e.target.closest("[data-cpq]"); if (q && q.closest("#v-cip")) { e.preventDefault(); cpSheet("q:" + q.dataset.cpq); return; }
  const t = e.target.closest("[data-cpt]"); if (t && t.closest("#cpsh")) { CM.sheet.time = t.dataset.cpt; cpSheetDraw(); }
});
document.addEventListener("change", e => { if (e.target.matches("#cpsh [data-cps]")) { CM.sheet.sort = e.target.value; cpSheetDraw(); } });
document.addEventListener("submit", e => {
  if (e.target.id !== "cpsearch") return; e.preventDefault();
  const v = $("#cpq").value.trim(); if (v) cpSheet("q:" + v);
});

// ---- the map page: the world in sections. Each section's map is built by Piquet with only what falls in
// it (x:<section>), and only the CIP's reports inside it are drawn on it, so no map carries the whole world's marks.
// All sections is a board of the sections with their counts; a tap opens one. The section is kept on this device.
const CP_MTIMES = [["24h", 24], ["7d", 168], ["30d", 720], ["all", 0]];
const CP_MKINDS = [["incident", "Reports"], ["hazard", "Hazards"], ["event", "News"], ["site", "Sites"], ["layer", "Your layers"]];
const CP_PLAIN_CAP = 1500;   // the plain map draws each mark as an element: the most severe this many
const cpSecs = () => (CM.m && CM.m.sections) || [];
const cpInSec = (m, b) => m.lat != null && m.lon >= b[0] && m.lon <= b[2] && m.lat >= b[1] && m.lat <= b[3];
function cpSecOf(lat, lon) { const s = cpSecs().find(x => cpInSec({ lat, lon }, x.box)); return s ? s.id : ""; }
function cpMapShown(sec) {
  const hrs = (CP_MTIMES.find(t => t[0] === CM.mtime) || [0, 0])[1], now = cpNow();
  return CM.all.filter(m => CM.mkinds.has(m.kind) && cpInSec(m, sec.box)
    && (!hrs || (!m.ts ? m.kind === "hazard" || m.kind === "site" || m.kind === "layer" : now - m.ts < hrs * 3600)));
}
function cpMapRender() {
  const secs = cpSecs(), here = CM.d.here || CM.m.here;
  if (!CM.sec || (CM.sec !== "all" && !secs.some(x => x.id === CM.sec))) CM.sec = (here && cpSecOf(here[0], here[1])) || "all";
  const sec = secs.find(x => x.id === CM.sec);
  const M = $("#cipp-map"); if (!M) return;
  let h = `<div class="chips cpsecs" role="group" aria-label="Section of the world"><button type="button" data-cpsec="all" class="${CM.sec === "all" ? "on" : ""}" aria-pressed="${CM.sec === "all"}">All sections</button>${secs.map(x => `<button type="button" data-cpsec="${esc(x.id)}" class="${CM.sec === x.id ? "on" : ""}" aria-pressed="${CM.sec === x.id}">${esc(x.name)}${here && cpInSec({ lat: here[0], lon: here[1] }, x.box) ? ` <span class="cmf you">AO</span>` : ""}</button>`).join("")}</div>
    <div id="cpmap">`;
  if (!sec) {
    h += `<div class="cpsecgrid">${secs.map(cpSecTile).join("")}</div></div>`;
    M.innerHTML = h; return;
  }
  h += `<div class="cpmtools"><div class="seg" role="group" aria-label="Time frame">${CP_MTIMES.map(([k]) => `<button type="button" data-cpmt="${k}" class="${CM.mtime === k ? "on" : ""}">${k === "all" ? "All" : k}</button>`).join("")}</div>
      <div class="chips">${CP_MKINDS.filter(([k]) => k !== "layer" || CM.ml.length).map(([k, l]) => `<button type="button" data-cpmk="${k}" class="${CM.mkinds.has(k) ? "on" : ""}" aria-pressed="${CM.mkinds.has(k)}">${cmIcon(k, { incident: "flash", hazard: "warn", event: "immediate", site: "faint", layer: "accent" }[k])}${l}</button>`).join("")}</div>
      ${here && cpInSec({ lat: here[0], lon: here[1] }, sec.box) ? `<button type="button" data-cpao>Your AO</button>` : ""}<span class="spacer"></span><span class="muted small" id="cpmcount"></span></div>
    <div class="tmap cpsecmap" data-src="x:${esc(sec.id)}" data-api="worldmap" data-kind="all"><div class="tmbody">${loaderHtml()}</div></div>
    <section class="cppanel"><div class="cpph"><h2>${esc(sec.name)}</h2><span class="muted" id="cpmlistn"></span><span class="spacer"></span><select data-cpms aria-label="Order">${CP_SORTS.map(([k, l]) => `<option value="${k}"${CM.msort === k ? " selected" : ""}>${l}</option>`).join("")}</select></div><div id="cpmlist"></div></section></div>`;
  M.innerHTML = h;
  const box = $("#v-cip .cpsecmap");
  box.addEventListener("tmloaded", () => { cpMapPaint(); if (!box.cpHomed) { box.cpHomed = true; cpAoHome(); } });
  box.addEventListener("mzstreet", () => cpMapPaint());
  box.addEventListener("mzplain", () => cpMapPaint());
  cpMapList();
}
function cpSecTile(x) {
  const rows = CM.all.filter(m => cpInSec(m, x.box)), reps = rows.filter(m => m.kind === "incident"), t = cpTempo(reps);
  const haz = rows.filter(m => m.kind === "hazard").length, hot = rows.filter(m => m.kind === "event" && cpIn(m, 24) && (m.level === "FLASH" || m.level === "IMMEDIATE")).length;
  const k7 = reps.filter(m => cpIn(m, 168)).reduce((a, m) => a + ((m.item && m.item.killed) || 0), 0), here = CM.d.here || CM.m.here;
  return `<button type="button" class="cpcard cpsect${t.x != null && t.x >= 1.5 ? " hot" : ""}" data-cpsec="${esc(x.id)}">
    <span class="cpct">${esc(x.name)}${here && cpInSec({ lat: here[0], lon: here[1] }, x.box) ? ` <span class="cmf you">AO</span>` : ""}</span>
    <span class="cpcn"><b>${n(t.d24)}</b><small>reports 24h</small>${cpX(t)}<span class="spacer"></span>${spark(cpDays(reps), 84, 26)}</span>
    <span class="cpcm">${n(reps.filter(m => cpIn(m, 168)).length)} in 7 days${k7 ? ` · <span class="up">${n(k7)} killed</span>` : ""} · ${plural(haz, "hazard")} · ${n(hot)} Flash or Immediate news, 24h</span></button>`;
}
const cpMz = () => { const b = $("#v-cip .cpsecmap"); return b && b.querySelector(".mzw"); };
function cpAoHome() { const z = cpMz(), here = CM.d.here || CM.m.here, sec = cpSecs().find(x => x.id === CM.sec);
  if (z && here && sec && cpInSec({ lat: here[0], lon: here[1] }, sec.box)) z.mzFitTo(here[0], here[1], (CM.m.radius || CM.d.radius || 300) * 1000); }
function cpMapList() {
  const sec = cpSecs().find(x => x.id === CM.sec); if (!sec || !$("#cpmlist")) return;
  const rows = cpMapShown(sec);
  const by = { new: (a, b) => (b.ts || 0) - (a.ts || 0), sev: (a, b) => a.sev - b.sev || (b.ts || 0) - (a.ts || 0), near: (a, b) => (a.km ?? 1e9) - (b.km ?? 1e9) }[CM.msort];
  rows.sort(by);
  $("#cpmlistn").textContent = plural(rows.length, "report");
  cpList("cpmlist", "map", rows.filter(m => m.kind !== "site" || CM.msort === "near"), 60, `<p class="cpnone">Nothing here in this time frame. Try a longer one.</p>`, false);
}
// The section's CIP marks: on the street map one map layer drawn by the graphics card (a tap finds them, mzLayerPick),
// on the plain map the most severe CP_PLAIN_CAP as elements. Both start from the same filtered list.
function cpMapPaint() {
  const z = cpMz(), sec = cpSecs().find(x => x.id === CM.sec); if (!z || !sec || !z.mzVB) return;
  const svg = z.querySelector(":scope > svg"), css = getComputedStyle(document.documentElement), col = k => css.getPropertyValue("--" + k).trim() || "#888";
  const ms = cpMapShown(sec).sort((a, b) => a.sev - b.sev || (b.ts || 0) - (a.ts || 0)), here = CM.d.here || CM.m.here, R = CM.m.radius || CM.d.radius || 300;
  const cnt = $("#cpmcount"); if (cnt) cnt.textContent = `${plural(ms.length, "mark")} on the map`;
  svg && svg.querySelectorAll(".cmw").forEach(g => g.remove());
  const ml = z.mzMl;
  if (ml) {
    const feats = ms.map(m => ({ type: "Feature", properties: { k: m.key, c: m.color || col(cmVar(m)), r: m.kind === "site" ? 3 : m.sev <= 1 ? 6 : 4.5, s: m.near ? col("you") : "#ffffff", w: m.near ? 2 : 1 },
      geometry: { type: "Point", coordinates: [m.lon, m.lat] } }));
    const shapes = [];
    ms.forEach(m => { const sh = m.item && m.item.shape; if (!sh) return; const c = m.color || col(cmVar(m));
      sh[1].forEach(part => { if (part.length < 2) return; shapes.push({ type: "Feature", properties: { c, a: sh[0] === "area" ? 1 : 0 },
        geometry: sh[0] === "area" ? { type: "Polygon", coordinates: [part.concat([part[0]])] } : { type: "LineString", coordinates: part } }); }); });
    const ao = here ? (() => { const r = R / 111.32, ring = []; for (let i = 0; i <= 64; i++) { const a = i / 64 * 2 * Math.PI; ring.push([here[1] + r * Math.cos(a) / Math.cos(here[0] * Math.PI / 180), here[0] + r * Math.sin(a)]); }
      return [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: ring } }]; })() : [];
    const put = (id, data, layers) => { const src = ml.getSource(id); if (src) { src.setData(data); return; } ml.addSource(id, { type: "geojson", data }); layers.forEach(L => ml.addLayer(L)); };
    try {
      put("cpshape", { type: "FeatureCollection", features: shapes }, [
        { id: "cpshape-fill", type: "fill", source: "cpshape", filter: ["==", ["get", "a"], 1], paint: { "fill-color": ["get", "c"], "fill-opacity": .2 } },
        { id: "cpshape-line", type: "line", source: "cpshape", paint: { "line-color": ["get", "c"], "line-width": 1.6 } }]);
      put("cpao", { type: "FeatureCollection", features: ao }, [{ id: "cpao", type: "line", source: "cpao", paint: { "line-color": col("you"), "line-width": 1.5, "line-dasharray": [3, 3] } }]);
      put("cppts", { type: "FeatureCollection", features: feats }, [{ id: "cppts", type: "circle", source: "cppts",
        paint: { "circle-color": ["get", "c"], "circle-radius": ["get", "r"], "circle-stroke-color": ["get", "s"], "circle-stroke-width": ["get", "w"], "circle-opacity": .9 } }]);
    } catch (_) {}
    z.mzLayerPick = (ll, o) => {
      if (!ml.getLayer("cppts")) return false;
      const p = ml.project(ll), r = o && o.pointerType === "touch" ? 14 : 8;
      const keys = [...new Set(ml.queryRenderedFeatures([[p.x - r, p.y - r], [p.x + r, p.y + r]], { layers: ["cppts"] }).map(f => f.properties.k))].filter(k => CM.byKey[k]);
      if (!keys.length) return false;
      cpMapOpen(z, keys); return true;
    };
    return;
  }
  // The plain map: the AO, the reports' own shapes and the marks, in the map's own units.
  const [X0, Y0, W] = z.mzVB, [lon0, lat0, lon1, lat1] = z.mzGeo, kx = Math.cos((lat0 + lat1) / 2 * Math.PI / 180), sx = W / ((lon1 - lon0) * kx);
  const xy = (lat, lon) => [X0 + (lon - lon0) * kx * sx, Y0 + (lat1 - lat) * sx], out = [];
  if (here) { const [x, y] = xy(here[0], here[1]); out.push(`<circle class="ao" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(R * sx / 111.32).toFixed(2)}" fill="${col("you")}" fill-opacity=".06" stroke="${col("you")}" stroke-width="1.5" stroke-dasharray="5 5" vector-effect="non-scaling-stroke"/>`); }
  const top = ms.slice(0, CP_PLAIN_CAP);
  for (const m of top) { const sh = m.item && m.item.shape; if (!sh) continue; const c = m.color || col(cmVar(m));
    const dd = sh[1].map(part => part.map(([lo, la], i) => (i ? "L" : "M") + xy(la, lo).map(v => v.toFixed(1)).join(",")).join("") + (sh[0] === "area" ? "Z" : "")).join("");
    out.push(`<path class="ao" d="${dd}" fill="${sh[0] === "area" ? c : "none"}" fill-opacity=".2" stroke="${c}" stroke-width="1.6" vector-effect="non-scaling-stroke"/>`); }
  for (const m of top) {
    const [x, y] = xy(m.lat, m.lon), r = m.kind === "site" ? 3.2 : m.sev <= 1 ? 5.6 : 4.6, c = m.color || col(cmVar(m));
    const paint = `fill="${c}" stroke="${m.near ? col("you") : "#fff"}" stroke-width="${m.near ? 2 : 1}" data-cm="${esc(m.key)}" data-j='${esc(JSON.stringify({ cm: m.key, k: m.kind === "layer" ? (m.item && m.item.layer) || "Map layer" : CM_KIND[m.kind] || "CIP" }))}'`;
    out.push(m.kind === "hazard" ? `<path d="M${x.toFixed(1)},${(y - r * 1.2).toFixed(1)}L${(x + r * 1.1).toFixed(1)},${(y + r * .85).toFixed(1)}L${(x - r * 1.1).toFixed(1)},${(y + r * .85).toFixed(1)}Z" ${paint}/>`
      : m.kind === "event" ? `<path d="M${x.toFixed(1)},${(y - r * 1.25).toFixed(1)}L${(x + r * 1.25).toFixed(1)},${y.toFixed(1)}L${x.toFixed(1)},${(y + r * 1.25).toFixed(1)}L${(x - r * 1.25).toFixed(1)},${y.toFixed(1)}Z" ${paint}/>`
      : m.kind === "site" || m.kind === "layer" ? `<rect x="${(x - r * .75).toFixed(1)}" y="${(y - r * .75).toFixed(1)}" width="${(r * 1.5).toFixed(1)}" height="${(r * 1.5).toFixed(1)}" ${paint}/>`
      : `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" ${paint}/>`);
  }
  if (svg) { const g = document.createElementNS("http://www.w3.org/2000/svg", "g"); g.setAttribute("class", "cmw"); g.innerHTML = out.join(""); svg.appendChild(g); }
  if (cnt && ms.length > top.length) cnt.textContent = `the ${n(top.length)} most severe of ${n(ms.length)} on the map (Street shows all)`;
  if (z.mzLab) z.mzLab();
}
// A tap on the street map's CIP marks: one opens its card; several, a list of them, each opening its own.
function cpMapOpen(z, keys) {
  if (keys.length === 1) { const m = CM.byKey[keys[0]]; z.mzShow(esc(m.kind === "layer" ? (m.item && m.item.layer) || "Map layer" : CM_KIND[m.kind] || "CIP"), cmPopFor(m.key)); return; }
  const ms = keys.map(k => CM.byKey[k]).sort((a, b) => a.sev - b.sev || (b.ts || 0) - (a.ts || 0)).slice(0, 60);
  z.mzShow(`${n(keys.length)} here`, `<div class="cprows cpmpick">${ms.map(cmRow).join("")}</div>`);
}
// The CIP's own card for a mark (maps.js asks for it for the plain map's marks), without its close button.
function cmPopFor(key) { const m = CM.byKey && CM.byKey[key]; if (!m) return ""; return `<div class="cmpop cmin">${cmPop(m).replace(/^<button[^>]*data-popx[^>]*>×<\/button>/, "")}</div>`; }
document.addEventListener("click", e => {
  if (!e.target.closest("#v-cip")) return;
  const sc = e.target.closest("[data-cpsec]");
  if (sc) { CM.sec = sc.dataset.cpsec; try { localStorage.setItem("piquet.cipsec", CM.sec); } catch (_) {} CM.sel = null; cpMapRender(); return; }
  const mt = e.target.closest("[data-cpmt]");
  if (mt) { CM.mtime = mt.dataset.cpmt; $$("#v-cip [data-cpmt]").forEach(b => b.classList.toggle("on", b === mt)); cpMapPaint(); cpMapList(); return; }
  const mk = e.target.closest("[data-cpmk]");
  if (mk) { const k = mk.dataset.cpmk; CM.mkinds.has(k) ? CM.mkinds.delete(k) : CM.mkinds.add(k); mk.classList.toggle("on", CM.mkinds.has(k)); mk.setAttribute("aria-pressed", String(CM.mkinds.has(k))); cpMapPaint(); cpMapList(); return; }
  if (e.target.closest("[data-cpao]")) { cpAoHome(); return; }
  // A row in a street-map list of marks opens that mark's card.
  const pr = e.target.closest(".cpmpick [data-cm]");
  if (pr) { const z = cpMz(), m = CM.byKey[pr.dataset.cm]; if (z && m) z.mzShow(esc(CM_KIND[m.kind] || "CIP"), cmPopFor(m.key)); }
});
document.addEventListener("change", e => { if (e.target.matches("#v-cip [data-cpms]")) { CM.msort = e.target.value; cpMapList(); } });

// ---- Track relevance (#track=<event>): the event, the CIP reports and the events it links, at the top of the board
async function cmTrack(id) {
  try {
    const t = await api(`/api/track?id=${encodeURIComponent(id)}`);
    if (!t.event) { toast("This event names no place to track."); return; }
    CM.track = t; CM.sel = "e:" + id;
    if (!cpShown()) await hubTab("dash");
    cpTrackDraw();
    const el = $("#cptrack"); if (el) el.scrollIntoView({ block: "start", behavior: "smooth" });
  } catch (e) { toast(e.message); }
}
function cmAsMarker(e) { return { key: "e:" + e.id, kind: "event", lat: e.lat, lon: e.lon, ts: e.ts, title: e.headline, level: e.level, km: e.km, ev: e, place: e.place, sev: 0 }; }
function cpTrackDraw() {
  const t = CM.track, el = $("#cptrack"); if (!el) return;
  if (!t) { el.innerHTML = ""; return; }
  const cips = t.cip.map(c => CM.byKey["c:" + c.id] ? { ...CM.byKey["c:" + c.id], why: c.why } : null).filter(Boolean);
  const rel = t.related.map(e => ({ ...(CM.byKey["e:" + e.id] || cmAsMarker(e)), why: e.why }));
  el.innerHTML = `<section class="cppanel cptrk"><div class="cpph"><span class="lv ${t.event.level}">${t.event.level}</span><h2>Tracking</h2><span class="cptt">${esc(t.event.headline)}</span><span class="spacer"></span>
      <button type="button" data-ev="${esc(t.event.id)}">Open event</button><button type="button" id="cmuntrack">Stop tracking</button></div>
    <div class="small muted">${plural(t.places.length, "place")} · ${plural(cips.length, "CIP report")} · ${plural(rel.length, "linked event")}</div><div id="cptrklist"></div></section>`;
  cpList("cptrklist", "track", [cmAsMarker(t.event), ...cips, ...rel], 40, "", false);
  $("#cmuntrack").onclick = () => { CM.track = null; CM.sel = null; history.replaceState(null, "", "#cip=board"); cpTrackDraw(); };
}

// ---- the Shift Desk: your AO's lines with a Cyber line, what came in since this device last looked, the
// items someone is acting on, and each entry marked Seen, Acting or Done with a note, shared by every device.
const kevMark = k => ({ key: "k:" + k.cve, kind: "cyber", ts: k.ts, title: `${k.vendor} ${k.product}: ${k.name}`, place: k.cve, kev: k });
function cpKevLine() {
  const kev = (CM.shift && CM.shift.kev) || [], d1 = kev.filter(k => cpIn(k, 24)), d7 = kev.filter(k => cpIn(k, 168));
  const light = d1.some(k => k.ransomware) ? "alert" : d7.length ? "watch" : "clear", W = { alert: "Alert", watch: "Watch", clear: "Clear" };
  return `<div class="cplines"><button type="button" class="cpline ${light}" data-cpopen="kev"${kev.length ? "" : " data-empty"}><span class="cplight" aria-hidden="true"></span>
    <span class="cplab"><b>Cyber</b><small>CISA KEV</small></span><span class="cplast">${kev[0] ? esc(kevMark(kev[0]).title) : `<span class="muted">None</span>`}</span>
    <span class="cpn">${n(d7.length)}</span><span class="cpw">${W[light]}</span></button></div>`;
}
function cpKevSheet() {
  const kev = (CM.shift && CM.shift.kev) || [];
  showDrawer(`<div class="cpsh"><div class="cpshh"><div class="cpclass">CIP</div><h2>Known exploited vulnerabilities</h2><span class="muted">${n(kev.length)} ${kev.length === 1 ? "entry" : "entries"}, 14 days</span></div>
    <div class="cprows">${kev.map(k => `<div class="cplr"><span class="cplt mono">${esc(dtg(k.ts))}</span><span class="cplb"><b><a href="https://nvd.nist.gov/vuln/detail/${esc(k.cve)}" target="_blank" rel="noopener noreferrer">${esc(k.cve)}</a> ${esc(k.vendor)} ${esc(k.product)}</b>
      <small>${esc(k.name)}${k.ransomware ? ` · <span class="up">known ransomware use</span>` : ""}${k.due ? ` · due ${esc(k.due)}` : ""}</small>${k.action ? `<small>${esc(k.action)}</small>` : ""}</span></div>`).join("") || `<p class="cpnone">None in the last 14 days.</p>`}</div></div>`);
}
function cpDeskRows() {
  const ev = CM.all.filter(m => m.kind !== "site" && m.kind !== "layer" && cpIn(m, 24) && (m.near || cpWeight(m) >= 30));
  return [...ev, ...((CM.shift && CM.shift.kev) || []).filter(k => cpIn(k, 24)).map(kevMark)].sort((a, b) => (b.ts || 0) - (a.ts || 0));
}
function cpDeskRow(m) {
  const k = (CM.shift.marks || {})[m.key] || {}, st = k.state || "";
  const main = m.kind === "cyber" ? `<div class="cplr cyber"><span class="cplt mono">${esc(dtg(m.ts))}</span><span class="cplb"><b>${esc(m.title)}</b><small>${esc(m.place)} · CISA KEV${m.kev.ransomware ? ` · <span class="up">known ransomware use</span>` : ""}</small></span></div>` : cpLogRow(m);
  return `<div class="dkrow${st ? " dk-" + st : ""}" data-dk="${esc(m.key)}" data-dkt="${esc(m.title)}"><div class="dkmain">${main}</div>
    <div class="dkact"><div class="seg" role="group" aria-label="State">${Object.entries(CM.shift.states).map(([s, l]) => `<button type="button" data-dks="${s}" class="${st === s ? "on" : ""}" aria-pressed="${st === s}">${l}</button>`).join("")}</div>
      <input type="text" class="dknote" maxlength="500" placeholder="Note" aria-label="Note" value="${esc(k.note || "")}">${k.by ? `<span class="muted small">${esc(k.by)} · ${ago(k.at)}</span>` : ""}</div>
    ${CM.sel === m.key && m.kind !== "cyber" ? `<div class="cmpop cmrowcard">${cmPop(m)}</div>` : ""}</div>`;
}
function cpDeskOpen() {
  const acting = Object.entries(CM.shift.marks || {}).filter(([, v]) => v.state === "acting").sort((a, b) => b[1].at - a[1].at);
  return acting.map(([key, v]) => `<div class="dkrow dk-acting" data-dk="${esc(key)}" data-dkt="${esc(v.title || "")}"><div class="dkoi"><b>${esc(v.title || key)}</b>
    <small>${[v.note, v.by, ago(v.at)].filter(Boolean).map(esc).join(" · ")}</small></div><button type="button" class="small" data-dks="done">Done</button></div>`).join("")
    || `<p class="cpnone">Nothing open.</p>`;
}
// The desk's lists by kind, as tabs over both lists: an event can sit under more than one; Other holds what fits none.
// Infrastructure, Kinetic and Security take the Sectors table's own layers and words.
const CP_WX = /\b(nws|noaa|weather|storms?|tornado(?:es)?|thunderstorms?|flood(?:s|ing)?|flash flood|hurricanes?|tropical|typhoons?|cyclones?|blizzards?|winter storm|ice storm|snow\w*|heat (?:wave|advisory|warning)|excessive heat|wind (?:advisory|warning)|high winds?|hail|freez\w+|frost|dense fog|red flag|avalanche)\b/;
const CP_DESK_CATS = [
  ["weather", "Weather", m => CP_WX.test(m.hay || "")],
  ["quake", "Earthquakes", m => /\b(earthquakes?|quakes?|magnitude|seismic|tsunami|volcan\w*|eruption)\b/.test(m.hay || "")],
  ["fire", "Fires", m => /\b(wild ?fires?|fires?|blaze|brush fire|burn(?:ing)?)\b/.test(m.hay || "")],
  ["infra", "Infrastructure", m => ["energy", "transport", "water", "comms", "supply"].some(id => cpSectOf(m, CP_SECTORS.find(S => S.id === id)))],
  ["kinetic", "Kinetic", m => cpSectOf(m, CP_SECTORS.find(S => S.id === "defense")) || (m.kind === "event" && /\b(military|conflict|strikes?|missiles?|drones?|attack\w*|shelling|clash\w*)\b/.test(m.hay || ""))],
  ["security", "Security", m => cpSectOf(m, CP_SECTORS.find(S => S.id === "security"))],
  ["cyber", "Cyber", m => m.kind === "cyber" || /\b(cyber\w*|ransomware|hack\w*|breach)\b/.test(m.hay || "")],
  ["news", "News events", m => m.kind === "event"],
];
function cpDeskCats(m) { const c = CP_DESK_CATS.filter(([, , f]) => f(m)).map(x => x[0]); return c.length ? c : ["other"]; }
function cpDeskTabs(rows) {
  if (CM.deskCat == null) { try { CM.deskCat = localStorage.getItem("piquet.dkcat") || "all"; } catch (_) { CM.deskCat = "all"; } }
  const by = {}; rows.forEach(m => cpDeskCats(m).forEach(c => { by[c] = (by[c] || 0) + 1; }));
  const tabs = [["all", "All", rows.length], ...CP_DESK_CATS.map(([id, l]) => [id, l, by[id] || 0]), ["other", "Other", by.other || 0]].filter((t, i) => !i || t[2]);
  if (!tabs.some(t => t[0] === CM.deskCat)) CM.deskCat = "all";
  const el = $("#dkcats"); if (el) { el.hidden = tabs.length < 3;
    el.innerHTML = tabs.map(([id, l, k]) => `<button type="button" role="tab" data-dkcat="${id}" class="${CM.deskCat === id ? "cur" : ""}" aria-selected="${CM.deskCat === id}">${esc(l)} <span class="muted">${n(k)}</span></button>`).join(""); }
  return CM.deskCat === "all" ? rows : rows.filter(m => cpDeskCats(m).includes(CM.deskCat));
}
function cpDeskLists() {
  const rows = cpDeskTabs(cpDeskRows()), since = CM.deskSince || 0, fresh = rows.filter(m => (m.ts || 0) > since), old = rows.filter(m => (m.ts || 0) <= since);
  const put = (id, list, empty) => { const el = document.getElementById(id); if (el) el.innerHTML = list.map(cpDeskRow).join("") || `<p class="cpnone">${empty}</p>`; };
  put("dknew", fresh, "Nothing new.");
  put("dkold", old, "Nothing else in the last 24 hours.");
  const o = $("#dkopen"); if (o) o.innerHTML = cpDeskOpen();
  const c = $("#dknewn"); if (c) c.textContent = since ? `since ${dtg(since)} · ${n(fresh.length)}` : `last 24 hours · ${n(fresh.length)}`;
}
async function cpDeskRender() {
  const box = $("#cipp-desk"), a = document.activeElement; if (!box) return;
  if (CM.shift && a && a.classList && a.classList.contains("dknote") && box.contains(a)) return;   // never redraw under a note being typed
  try { CM.shift = await api("/api/shift"); } catch (e) { CM.shift = CM.shift || { marks: {}, states: { seen: "Seen", acting: "Acting", done: "Done" }, kev: [], looked: 0 }; }
  if (CM.deskSince == null) { CM.deskSince = CM.shift.looked || 0; post("/api/shift/looked").catch(() => {}); }
  if (!cpShown() || !box.isConnected) return;
  const P = PROF || {}, where = [P.city, P.state].filter(Boolean).join(", ") || P.country || "";
  box.innerHTML = `${accPage("overview") ? `<section class="cppanel dkbrief" id="dkbrief"></section>` : ""}
    <div class="cpgrid">
      <section class="cppanel cpao"><div class="cpph"><h2>AO status</h2><span class="muted">${where ? `${esc(where)} · ${n(CM.d.radius)} km` : `<a href="#" class="opset">Set your AO</a>`}</span></div>${cpAo(where)}${cpKevLine()}</section>
      <section class="cppanel"><div class="cpph"><h2>Open items</h2><span class="muted">acting</span></div><div id="dkopen"></div></section>
    </div>
    <div class="tabstrip dkcats" id="dkcats" role="tablist" aria-label="Kind of event" hidden></div>
    <section class="cppanel"><div class="cpph"><h2>Since you last looked</h2><span class="muted" id="dknewn"></span><span class="spacer"></span><span id="dkhand"></span></div><div id="dknew"></div></section>
    <section class="cppanel"><div class="cpph"><h2>Earlier</h2><span class="muted">last 24 hours</span></div><div id="dkold"></div></section>`;
  cpDeskLists();
  if ($("#dkbrief")) { briefDeskDraw(); if (!BRIEF) loadBriefList().catch(() => {}); }
  if (typeof cpHandBtn === "function") cpHandBtn();
  $$("#v-cip .opset").forEach(x => x.onclick = ev => { ev.preventDefault(); openSettings(); });
}
async function cpDeskMark(row, state) {
  const inp = row.querySelector(".dknote");
  try {
    const r = await post("/api/shift/mark", { key: row.dataset.dk, state, title: row.dataset.dkt, ...(inp ? { note: inp.value } : {}) });
    CM.shift.marks = r.marks; cpDeskLists();
  } catch (e) { toast(e.message); }
}
document.addEventListener("click", e => {
  const b = e.target.closest("#v-cip [data-dks]"); if (b) { const row = b.closest("[data-dk]"), k = (CM.shift.marks || {})[row.dataset.dk] || {};
    cpDeskMark(row, k.state === b.dataset.dks ? "" : b.dataset.dks); return; }
  const ct = e.target.closest("#v-cip [data-dkcat]"); if (ct) { CM.deskCat = ct.dataset.dkcat; try { localStorage.setItem("piquet.dkcat", CM.deskCat); } catch (_) {} cpDeskLists(); return; }
  const r = e.target.closest("#v-cip .dkmain [data-cm]"); if (r) { CM.sel = CM.sel === r.dataset.cm ? null : r.dataset.cm; cpDeskLists(); return; }
  if (e.target.closest("#v-cip .dkrow [data-popx]")) { CM.sel = null; cpDeskLists(); }
});
document.addEventListener("change", e => { if (e.target.matches("#v-cip .dknote")) { const row = e.target.closest("[data-dk]"); cpDeskMark(row, ((CM.shift.marks || {})[row.dataset.dk] || {}).state || ""); } });
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.matches && e.target.matches("#v-cip .dknote")) e.target.blur(); });

// ---- Sectors: the picture by sector. Hand-kept: each sector takes S2's layers by S2's own names, and an
// incident or hazard whose own type or title names that kind of place. An S2 layer no sector names goes under "S2, other",
// so a new layer never drops out. Labels and items stay as S2 publishes them; only the grouping is Piquet's.
const CP_SECTORS = [
  { id: "energy", label: "Energy", layers: ["Power outages", "Persian Gulf Critical Infrastructure"],
    words: /\b(power (?:plant|station|line|grid)|substations?|electric(?:al|ity)? grid|transformers?|pipelines?|refiner(?:y|ies)|natural gas|gas line|oil (?:field|terminal|depot|facility)|nuclear plant|wind farm|solar farm)\b/i },
  { id: "transport", label: "Transportation", layers: ["FAA TFRs", "NOAA Special Marine Warnings"],
    words: /\b(airports?|airfields?|railways?|railroads?|rail lines?|trains?|seaports?|ports?|harbou?rs?|bridges?|highways?|interstates?|tunnels?|shipping lanes?)\b/i },
  { id: "water", label: "Water", layers: [], words: /\b(water (?:plant|supply|main|treatment|system)|wastewater|dams?|reservoirs?|levees?)\b/i },
  { id: "comms", label: "Communications", layers: [], words: /\b(cell (?:tower|site)s?|telecom\w*|fiber(?: optic)? (?:line|cable)s?|undersea cables?|radio towers?|broadcast towers?|internet outage)\b/i },
  { id: "cyber", label: "Information technology", kev: true },
  { id: "emergency", label: "Emergency services and hazards", layers: ["NWS alerts", "Current Incidents", "Events by Magnitude", "NOAA Flash Flood Warnings", "NOAA Tornado Warnings", "NOAA Severe Thunderstorm Warnings"],
    words: /\b(hospitals?|fire stations?|police stations?|911)\b/i },
  { id: "security", label: "Homeland security", layers: ["Border Crisis Incident Tracker", "Domestic Terrorist Organization Tracker", "Drone Reports", "Tipline Reports", "Cultural Crime Tracker"] },
  { id: "supply", label: "Supply chain", layers: ["Logistical Shortages and Concerns"], words: /\b(shortages?|supply chain|food supply)\b/i },
  { id: "defense", label: "Defense and kinetic", layers: ["Kinetic Activity Tracker OCONUS", "Kinetic Activity Tracker Europe", "Kinetic Activity Tracker (Total Database)", "Iran Kinetic Events",
    "Iran Common Intelligence Picture", "China PLA Centers of Gravity", "Russia Centers of Gravity", "Saudi Arabia Centers of Gravity"], words: /\b(military bases?|air bases?|naval bases?|armou?ry|armories)\b/i },
];
// The sectors with "S2, other" holding every S2 layer the table doesn't name.
function cpSectList() {
  const named = new Set(CP_SECTORS.flatMap(s => s.layers || []));
  const other = (CM.d.layers || []).map(L => L.title).filter(t => !named.has(t));
  return other.length ? [...CP_SECTORS, { id: "other", label: "S2, other", layers: other }] : CP_SECTORS;
}
function cpSectOf(m, S) {
  if (m.kind === "event" || S.kev) return false;
  const lay = (m.item && m.item.layer) || "";
  if ((S.layers || []).includes(lay)) return true;
  return !!S.words && (m.kind === "incident" || m.kind === "hazard") && S.words.test(`${(m.item && m.item.type) || ""} ${m.title || ""}`);
}
function cpSectCard(S) {
  const W = { alert: "Alert", watch: "Watch", clear: "Clear" };
  if (S.kev) {
    const kev = (CM.shift && CM.shift.kev) || [], d1 = kev.filter(k => cpIn(k, 24)), t = cpTempo(kev);
    const light = d1.some(k => k.ransomware) ? "alert" : d1.length ? "watch" : "clear";
    return `<button type="button" class="cpcard cpsector ${light}" data-cpopen="kev"><span class="cpct"><span class="cplight" aria-hidden="true"></span>${esc(S.label)}<span class="spacer"></span><span class="cpw">${W[light]}</span></span>
      <span class="cpcn"><b>${n(t.d24)}</b><small>24h</small>${cpX(t)}<span class="spacer"></span>${spark(cpDays(kev), 84, 26)}</span>
      <span class="cpcm">${n(kev.filter(k => cpIn(k, 168)).length)} in 7 days · CISA KEV${d1.some(k => k.ransomware) ? ` · <span class="up">known ransomware use</span>` : ""}</span>
      ${kev.slice(0, 2).map(k => `<span class="cpcl"><i>${esc(dtg(k.ts))}</i>${esc(kevMark(k).title)}</span>`).join("")}</button>`;
  }
  const rows = CM.all.filter(m => cpSectOf(m, S)), dated = rows.filter(m => m.ts && m.kind !== "site"), t = cpTempo(dated);
  const sites = rows.filter(m => m.kind === "site").length, standing = rows.filter(m => m.kind === "hazard" || m.kind === "layer").length;
  const d1 = dated.filter(m => cpIn(m, 24)), ao = rows.filter(m => m.near && m.kind !== "site" && (m.kind === "hazard" || cpIn(m, 168))).length;
  const light = d1.some(m => cpWeight(m) >= 30) || (t.x != null && t.x >= 1.5 && t.d24 >= 3) ? "alert" : d1.length || standing ? "watch" : "clear";
  const k7 = dated.filter(m => cpIn(m, 168)).reduce((a, m) => a + ((m.item && m.item.killed) || 0), 0);
  const latest = dated.slice().sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 2);
  return `<button type="button" class="cpcard cpsector ${light}" data-cpopen="sector:${esc(S.id)}"><span class="cpct"><span class="cplight" aria-hidden="true"></span>${esc(S.label)}<span class="spacer"></span><span class="cpw">${W[light]}</span></span>
    <span class="cpcn"><b>${n(t.d24)}</b><small>24h</small>${cpX(t)}<span class="spacer"></span>${spark(cpDays(dated), 84, 26)}</span>
    <span class="cpcm">${[`${n(dated.filter(m => cpIn(m, 168)).length)} in 7 days`, standing && `${n(standing)} in force`, ao && `<span class="cmf you">${n(ao)} in your AO</span>`, k7 && `<span class="up">${n(k7)} killed</span>`, sites && plural(sites, "mapped site")].filter(Boolean).join(" · ")}</span>
    ${latest.map(m => `<span class="cpcl"><i>${esc(dtg(m.ts))}</i>${esc(m.title)}</span>`).join("")}</button>`;
}
async function cpSectRender() {
  if (!CM.shift) { try { CM.shift = await api("/api/shift"); } catch (_) { CM.shift = { marks: {}, states: { seen: "Seen", acting: "Acting", done: "Done" }, kev: [], looked: 0 }; } }
  const S = $("#cipp-sectors"); if (!cpShown() || !S) return;
  S.innerHTML = `<section class="cppanel" id="cpsectors"><div class="cpph"><span class="muted">24h against the usual day · 7 days by day</span></div>
    <div class="cpcards cpsectgrid">${cpSectList().map(cpSectCard).join("")}</div></section>`;
}

// The handover: one page from what the desk shows, as a PDF or sent to dossiers (none ticked to start).
function cpHandBtn() { const h = $("#dkhand"); if (h) h.innerHTML = `<button type="button" class="small" data-dkhand>Handover</button>`; }
function cpHandData(note) {
  const P = PROF || {}, where = [P.city, P.state].filter(Boolean).join(", ") || P.country || "";
  const W = { alert: "alert", watch: "watch", clear: "clear" }, marks = CM.shift.marks || {}, rows = cpDeskRows(), since = CM.deskSince || 0;
  const what = m => m.kind === "cyber" ? `${m.place} · CISA KEV` : [m.kind === "event" ? m.level : (m.item && m.item.layer) || CM_KIND[m.kind], m.place].filter(Boolean).join(" · ");
  const kev = (CM.shift.kev || []), kd7 = kev.filter(k => cpIn(k, 168));
  return { ao: where ? `${where} · ${CM.d.radius} km` : "", since, note,
    lines: [...cpLines().filter(L => L.light).map(L => ({ label: L.label, light: W[L.light] || "", n: L.rows.length, last: (L.extra || [])[0] || ((L.rows.slice().sort((a, b) => (b.ts || 0) - (a.ts || 0))[0] || {}).title) || "" })),
      { label: "Cyber", light: kev.filter(k => cpIn(k, 24)).some(k => k.ransomware) ? "alert" : kd7.length ? "watch" : "clear", n: kd7.length, last: kev[0] ? kevMark(kev[0]).title : "" }],
    open: Object.values(marks).filter(v => v.state === "acting").sort((a, b) => b.at - a.at).map(v => ({ title: v.title, note: v.note, by: v.by, at: v.at })),
    fresh: rows.filter(m => (m.ts || 0) > since).map(m => ({ ts: m.ts, title: m.title, what: what(m), state: (marks[m.key] || {}).state || "", note: (marks[m.key] || {}).note || "" })),
    earlier: rows.filter(m => (m.ts || 0) <= since).length };
}
function cpHandOpen() {
  const D = CM.shift.dossiers;
  showDrawer(`<div class="cpsh"><div class="cpshh"><div class="cpclass">Shift Desk</div><h2>Handover</h2><span class="muted">one page</span></div>
    <label class="dkhl">Handover note<textarea id="dkhnote" rows="5" maxlength="1200"></textarea></label>
    <div class="row"><button type="button" class="primary" data-dkh="pdf">PDF</button></div>
    ${D ? `<h3>Send to dossiers</h3>${D.length ? `<div class="checks">${D.map(d => `<label><input type="checkbox" name="dkhd" value="${esc(d.id)}"><span>${esc(d.name)}</span></label>`).join("")}</div>
      <div class="row"><button type="button" data-dkh="send">Send</button></div>` : `<p class="muted">No dossiers.</p>`}` : ""}
    <p class="small muted" id="dkhmsg"></p></div>`);
}
document.addEventListener("click", async e => {
  if (e.target.closest("#v-cip [data-dkhand]")) { cpHandOpen(); return; }
  const b = e.target.closest("[data-dkh]"); if (!b) return;
  const say = t => { const m = $("#dkhmsg"); if (m) m.textContent = t; }, body = cpHandData(($("#dkhnote") || {}).value || "");
  if (b.dataset.dkh === "pdf") {
    const w = window.open("", "_blank"); say("Printing the PDF");
    try { const u = URL.createObjectURL(await fetchBlob("/api/shift/handover", body)); if (w) w.location = u; else location.href = u; say("Opened in a new tab."); }
    catch (er) { if (w) w.close(); say(er.message); }
    return;
  }
  const ids = [...document.querySelectorAll('[name="dkhd"]:checked')].map(x => x.value);
  if (!ids.length) { say("Pick a dossier"); return; }
  b.disabled = true; say("Sending…");
  try { const r = await post("/api/shift/handover", { ...body, dossiers: ids }); say([r.sent.length ? "Sent to " + r.sent.join(", ") : "", ...r.errors].filter(Boolean).join(". ") || "Not sent"); }
  catch (er) { say(er.message); }
  b.disabled = false;
});

// Live (maps.js): the board again when the news picture or the CIP has changed.
async function cipLive() {
  if (!CM.d || !$("#v-cip .cpdash") || !cpShown()) return;
  let m; try { m = await api(`/api/cipmap?v=${encodeURIComponent(CM.m.v || "")}`); } catch (_) { return; }
  if (m.same) return;
  CM.m = m; cpIndex();
  // The map page keeps its map: only the CIP's marks and the list are drawn again.
  // The map keeps its map: only the CIP's marks and the list are drawn again; the Board and Sectors are redrawn.
  if ($("#v-cip .cpsecmap")) { cpMapPaint(); cpMapList(); } else cpMapRender();
  cpFresh(); cpBoardRender(); cpSectRender(); if (CM.track) cpTrackDraw();
  if ($("#cpsh")) cpSheetDraw();
}
