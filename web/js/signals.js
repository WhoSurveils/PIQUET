/* What changed in 24h: each theater's (command's, country's) last 24 hours against its usual day, the mean of the days
   before that Piquet holds. A table for a theater, a command, a pop-out; a list of the flagged theaters for the War Room. */
const SIG_FLAG = { unusual: "Unusual", first: "First", quieter: "Quieter" };
const SIG_MIN = 7;
function sigSpark(xs, now) {
  const w = 112, h = 22, vals = xs.concat([now]), hi = Math.max(1, ...vals.filter(v => v != null)), bw = w / vals.length;
  return `<svg class="sigsp" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="Each day, then the last 24 hours">${vals.map((v, i) => v == null
    ? `<rect x="${(i * bw).toFixed(1)}" y="${h - 1}" width="${(bw - 1).toFixed(1)}" height="1" class="gap"/>`
    : `<rect x="${(i * bw).toFixed(1)}" y="${(h - 1 - (v / hi) * (h - 2)).toFixed(1)}" width="${(bw - 1).toFixed(1)}" height="${Math.max(1, (v / hi) * (h - 2)).toFixed(1)}"${i === vals.length - 1 ? ' class="now"' : ""}/>`).join("")}</svg>`;
}
const sigBadge = r => r.flag ? `<span class="sigf ${r.flag}">${SIG_FLAG[r.flag]}${r.flag === "first" ? ` in ${r.since} days` : r.most ? `, most in ${r.days} days` : ""}</span>` : "";
const sigNum = v => v == null ? "" : n(Math.round(v * 10) / 10);
function sigTable(v, head = "h3") {
  if (!v) return "";
  const rows = v.signals || [];
  const held = v.days || 0;
  const ids = (v.tids || []).join(",");
  let h = `<div class="row sigh"><${head}>Last 24h <span class="muted">against the usual day${held ? `, ${held} day${held === 1 ? "" : "s"} held` : ""}${held && held < SIG_MIN ? `, flags from ${SIG_MIN}` : ""}</span></${head}>${ids ? `<span class="spacer"></span><button type="button" class="small" data-sigpub="${esc(ids)}">Intel update</button>` : ""}</div>`;
  if (!rows.length) return h + `<p class="small muted">Nothing counted here yet.</p>`;
  let grp = "";
  h += `<div class="tscroll"><table class="utable small sigt"><thead><tr class="muted"><th></th><th class="num">Last 24h</th><th class="num">Usual day</th><th class="num">Range</th><th>Days held</th><th></th></tr></thead><tbody>`;
  for (const r of rows.slice().sort((a, b) => (SIG_GROUPS_JS.indexOf(a.group) - SIG_GROUPS_JS.indexOf(b.group)))) {
    if (r.group !== grp) { grp = r.group; h += `<tr class="sigg"><th colspan="6">${esc(grp)}</th></tr>`; }
    h += `<tr class="${r.flag ? "sig-" + r.flag : ""}"><th title="${esc(r.src)}">${esc(r.label)}</th><td class="num"><b>${sigNum(r.now)}</b></td><td class="num">${sigNum(r.mean)}</td>
      <td class="num">${r.days ? `${sigNum(r.lo)} to ${sigNum(r.hi)}` : ""}</td><td>${sigSpark(r.spark || [], r.now)} <span class="faint">${r.days}</span></td><td>${sigBadge(r)}</td></tr>`;
  }
  h += `</tbody></table></div>`;
  if ((v.lead || []).length) h += `<div class="list sigl">${v.lead.map(e => `<div class="li" data-ev="${esc(e.id)}" role="button" tabindex="0"><span class="lt">${esc(e.headline)}</span><div class="lm">${n(e.reports)} report${e.reports === 1 ? "" : "s"} · ${posted(e.ts)}${e.url ? ` · <a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">first report</a>` : ""}</div></div>`).join("")}</div>`;
  return h;
}
const SIG_GROUPS_JS = ["Reporting", "Fighting", "Incidents", "Fires", "Trackers"];
// The War Room's list: each theater with something flagged, what stood out, and a tap opens the theater.
function sigAllHtml(d) {
  if (!d) return "";
  const ts = d.theaters || [];
  const head = `<div class="row sigh"><h2>Unusual in the last 24h</h2><span class="spacer"></span><button type="button" class="small" data-sigpub="${esc(ts.map(t => t.id).join(","))}">Intel update</button></div>`;
  if (d.pending) return head + `<p class="small muted">Working out the last 24h against the usual day; it shows when the War Room next opens.</p>`;
  if (!ts.length) return head + `<p class="small muted">${d.held < SIG_MIN ? `Usual days building: ${d.held} of ${SIG_MIN} held.` : "Nothing above or below its usual day."}</p>`;
  return head + `<div class="list sigall">${ts.map(t => `<div class="li" data-wtab="${esc(t.id)}" role="button" tabindex="0">
    <div class="lt"><b>${esc(t.name)}</b> ${t.signals.map(r => `<span class="sigc ${r.flag}">${esc(r.label)} <b>${sigNum(r.now)}</b> <span class="faint">usual ${sigNum(r.mean)}</span></span>`).join(" ")}</div>
    ${(t.lead || []).length ? `<div class="lm">${esc(t.lead[0].headline)}</div>` : ""}</div>`).join("")}</div>`;
}
async function sigLoad(kind, key) {
  try { return await api(kind ? `/api/signals?kind=${encodeURIComponent(kind)}&key=${encodeURIComponent(key)}` : "/api/signals"); } catch (_) { return null; }
}
// Intel update: the Last 24h of the theaters ticked, as its own publication. Open in editorial lays it out to edit and
// send later; Send goes now to the dossiers ticked (none is ticked to start).
function sigPub(ids, names) {
  const name = ("Intel update: " + names.join(", ")).slice(0, 80);
  return { kind: "update", name, from: "current", layout: { preset: "custom", sections: ["sig"], page: "phone", detail: "full", sources: 2, breaks: "flow",
    sig: { theaters: ids }, mast: { title: name } } };
}
async function sigUpdateOpen(pre = []) {
  const dlg = $("#postdlg");
  let ths, D;
  try { [ths, D] = await Promise.all([api("/api/theaters").then(r => r.theaters.filter(t => !t.retired)), PB.d ? PB.d : api("/api/studio").then(r => (PB.d = r))]); }
  catch (e) { toast(e.message); return; }
  $("#posth").textContent = "Intel update";
  $("#postb").innerHTML = `<h3>Theaters</h3><div class="checks">${ths.map(t => `<label><input type="checkbox" name="sut" value="${esc(t.id)}"${pre.includes(t.id) ? " checked" : ""}><span>${esc(t.name)}</span></label>`).join("")}</div>
    <div class="row" style="margin:8px 0"><button type="button" id="suedit">Open in editorial</button></div>
    <h3>Send to</h3><div class="checks">${(D.dossiers || []).map(d => `<label><input type="checkbox" name="sud" value="${esc(d.id)}"><span>${esc(d.name)}</span></label>`).join("") || `<span class="small muted">No dossiers.</span>`}</div>`;
  $("#postgo").textContent = "Send"; $("#postmsg").textContent = "";
  const pick = k => [...dlg.querySelectorAll(`[name="${k}"]:checked`)].map(x => x.value);
  const chosen = () => { const ids = pick("sut"); if (!ids.length) { $("#postmsg").textContent = "Tick a theater."; return null; } return sigPub(ids, ids.map(i => (ths.find(t => t.id === i) || {}).name || i)); };
  $("#suedit").onclick = async () => { const p = chosen(); if (!p) return;
    try { const s = await post("/api/pubs/save", p); dlg.close(); edOpen(pubHost(await api(`/api/pubs/get?id=${s.id}`))); } catch (e) { $("#postmsg").textContent = e.message; } };
  $("#postgo").disabled = false;
  $("#postgo").onclick = async () => { const p = chosen(), ds = pick("sud"); if (!p) return; if (!ds.length) { $("#postmsg").textContent = "Tick a dossier."; return; }
    $("#postgo").disabled = true; $("#postmsg").textContent = "Sending…";
    try { const r = await post("/api/pubs/send", { pub: p, dossiers: ds }); $("#postmsg").textContent = [r.sent.length ? "Sent to " + r.sent.join(", ") : "", ...r.errors].filter(Boolean).join(". ") || "Nothing sent"; }
    catch (e) { $("#postmsg").textContent = e.message; }
    $("#postgo").disabled = false; };
  dlg.showModal();
}
document.addEventListener("click", e => { const b = e.target.closest("[data-sigpub]"); if (!b) return; e.preventDefault(); e.stopPropagation(); sigUpdateOpen((b.dataset.sigpub || "").split(",").filter(Boolean)); }, true);
// Around Taiwan and Japan: Taiwan's daily counts drawn day by day, its newest report in its own words, and Japan's
// Joint Staff releases on Chinese and Russian forces, each linked to its source.
function plaHtml(v) {
  if (!v || !v.on) return "";
  const tw = v.tw || [], js = v.js || [], day = d => new Date(d + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
  const last = tw[0], hi = Math.max(1, ...tw.map(r => Math.max(r.aircraft, r.ships + r.official)));
  const bars = tw.slice().reverse().map(r => `<div class="plab" title="${esc(day(r.day))}: ${r.aircraft} aircraft, ${r.ships} navy ships, ${r.official} official ships${r.crossed ? `, ${r.crossed} across the median line` : ""}${r.balloons ? `, ${r.balloons} balloons` : ""}">
    <i class="pa" style="height:${r.aircraft / hi * 100}%"></i><i class="ps" style="height:${(r.ships + r.official) / hi * 100}%"></i></div>`).join("");
  const can = !!(window.ME && (ME.host || (ME.abilities || []).includes("pull")));
  return `<h3>Around Taiwan and Japan <span class="muted">Taiwan's daily reports and Japan's Joint Staff, last ${v.days} days</span></h3>
    ${last ? `<div class="kpis"><div class="kpi"><b>${n(last.aircraft)}</b><span>PLA aircraft</span></div><div class="kpi"><b>${n(last.ships)}</b><span>PLA navy ships</span></div>
      <div class="kpi"><b>${n(last.official)}</b><span>official ships</span></div><div class="kpi${last.crossed ? " bad" : ""}"><b>${n(last.crossed)}</b><span>across the median line</span></div>
      ${last.balloons ? `<div class="kpi"><b>${n(last.balloons)}</b><span>balloons</span></div>` : ""}</div>
      <p class="small"><b>${esc(last.win || day(last.day))}:</b> ${esc(last.text)} ${a(last.url, "Report")}${last.map ? ` · ${a(last.map, "Track map")}` : ""}</p>` : `<p class="small muted">No report of Taiwan's read yet.</p>`}
    ${tw.length > 1 ? `<div class="plachart">${bars}</div><div class="small muted"><span class="plak pa"></span> aircraft <span class="plak ps"></span> navy and official ships · ${esc(day(tw[tw.length - 1].day))} to ${esc(day(tw[0].day))}</div>` : ""}
    <div class="row small"><label class="btn small">Import saved reports<input type="file" accept=".html,.htm,text/html" multiple hidden data-plaimport></label></div>
    ${js.length ? `<h4>Japan Joint Staff releases</h4><div class="list">${js.slice(0, 20).map(x => `<div class="li"><div class="lt">${a(x.url, x.en)}</div><div class="lm">${esc(day(x.day))} · <span lang="ja">${esc(x.title)}</span></div></div>`).join("")}</div>
      ${js.length > 20 ? `<p class="small muted">${n(js.length - 20)} more in these ${v.days} days.</p>` : ""}` : ""}
    ${Object.keys(v.errors || {}).length ? `<p class="small" style="color:var(--flash)">${Object.entries(v.errors).map(([k, e]) => `${esc(k)}: ${esc(e)}`).join(" · ")}</p>` : ""}
    <div class="small muted">${v.sources.map(s => a(s.url, s.name)).join(" · ")}. Japan's titles in English from Piquet's word list.</div>`;
}
document.addEventListener("change", async e => {
  const inp = e.target.closest("[data-plaimport]");
  if (!inp || !inp.files.length) return;
  let ok = 0;
  for (const f of inp.files) {
    try { await api(`/api/pla/import?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); ok++; }
    catch (err) { toast(err.message); }
  }
  inp.value = "";
  if (ok) { toast(`${ok} report${ok > 1 ? "s" : ""} imported`); if (typeof go === "function") go(location.hash); }
}, true);
// Close encounters in a theater or command: by pair against the period before, then each record with who stated it.
function encountersHtml(v) {
  if (!v) return "";
  const a = (u, t) => u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>` : esc(t);
  const day = d => new Date(d + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const kn = { collision: "collision", "water-cannon": "water cannon", laser: "laser", flares: "flares", unsafe: "unsafe", airspace: "airspace", waters: "waters", adiz: "ADIZ", intercept: "intercept", shadowing: "shadowed" };
  const recs = (v.records || []).filter(r => !r.matched);
  const can = !!(window.ME && (ME.host || (ME.abilities || []).includes("pull")));
  const imp = can ? `<div class="row small"><label class="btn small">Import saved releases<input type="file" accept=".html,.htm,text/html" multiple hidden data-ecimport></label></div>` : "";
  const areas = (v.areas || []).length ? `<div class="ecarea" data-ecarea="${esc(v.areas[0].id)}" data-ecareas="${esc(JSON.stringify(v.areas))}"></div>` : "";
  if (!recs.length) return `<h3>Close encounters <span class="muted">last ${v.days} days</span></h3><p class="small muted">None held for this area in these days.</p>${areas}${imp}`;
  const delta = v.total - v.prev_total;
  const pairs = `<div class="tbl"><table class="ectbl"><thead><tr><th>Pair</th><th class="num">Count</th><th class="num">Danger close</th><th>Kinds</th><th class="num">Days before</th></tr></thead><tbody>${v.pairs.map(p => `<tr>
    <td>${flagRow([p.a], 1)}<b>${esc(p.a)}</b> · ${flagRow(p.b.split("/"), 2)}<b>${esc(p.b)}</b></td><td class="num">${n(p.n)}</td><td class="num${p.danger ? " bad" : ""}">${n(p.danger)}</td>
    <td>${Object.entries(p.kinds).map(([k, c]) => `<span class="chip">${esc(kn[k] || k)} ${n(c)}</span>`).join(" ")}</td><td class="num">${n(p.prev)}</td></tr>`).join("")}</tbody></table></div>`;
  const list = `<div class="list">${recs.slice(0, 30).map(r => `<div class="li${r.danger ? " bad" : ""}"><div class="lt">${a(r.url, r.title || r.kind_name)}</div>
    <div class="lm">${esc(day(r.day))} · <b>${esc(r.kind_name)}</b>${r.count ? ` (${n(r.count)})` : ""} · ${esc(r.side_a)} and ${esc(r.side_b)}${r.place ? ` · ${esc(r.place)}` : ""} · ${esc(r.stance_name)}: ${esc(r.stated_by)}${r.reports > 1 ? ` · ${n(r.reports)} reports` : ""}</div></div>`).join("")}</div>
    ${recs.length > 30 ? `<p class="small muted">${n(recs.length - 30)} more in these ${v.days} days.</p>` : ""}`;
  return `<h3>Close encounters <span class="muted">last ${v.days} days</span></h3>
    <div class="kpis"><div class="kpi"><b>${n(v.total)}</b><span>encounters</span></div><div class="kpi${v.danger ? " bad" : ""}"><b>${n(v.danger)}</b><span>danger close</span></div>
      <div class="kpi"><b>${delta > 0 ? "+" : ""}${n(delta)}</b><span>against the ${v.days} days before (${n(v.prev_total)})</span></div><div class="kpi"><b>${n(v.pairs.length)}</b><span>pairs</span></div></div>
    ${pairs}${areas}<h4>Last ${v.days} days</h4>${list}${imp}
    ${v.sources.length ? `<div class="small muted">Official records: ${v.sources.map(esc).join(" · ")}</div>` : ""}`;
}
// An encounters area since 1990: its timeline (a year's bar lists that year's records), its yearly series, and its
// map, one icon per place and craft, filled with the colour of the side whose craft it was.
const ECA = {};
async function ecAreaFill(root) {
  for (const el of (root || document).querySelectorAll("[data-ecarea]")) await ecAreaDraw(el, el.dataset.ecarea);
}
async function ecAreaDraw(el, id, year) {
  let v = ECA[id];
  if (!v) { el.innerHTML = loaderHtml(); try { v = ECA[id] = await api(`/api/encounters/area?id=${encodeURIComponent(id)}`); } catch (e) { el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; } }
  const areas = JSON.parse(el.dataset.ecareas || "[]");
  const a = (u, t) => u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>` : esc(t);
  const ys = v.years, W = 760, H = 150, bw = W / ys.length, hi = Math.max(1, ...ys.map(y => y.records));
  const bars = ys.map((y, i) => {
    const x = i * bw, h = y.records / hi * (H - 34), hd = y.danger / hi * (H - 34), cur = year === y.year;
    return `<g class="ecyr${cur ? " cur" : ""}" data-ecyear="${y.year}" role="button" tabindex="0" aria-label="${y.year}: ${y.records} records">
      <rect x="${x.toFixed(1)}" y="0" width="${bw.toFixed(1)}" height="${H - 18}" fill="transparent"/>
      ${y.records ? `<rect x="${(x + 1).toFixed(1)}" y="${(H - 20 - h).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${(h - hd).toFixed(1)}" fill="#E07B00"/>
      <rect x="${(x + 1).toFixed(1)}" y="${(H - 20 - hd).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${hd.toFixed(1)}" fill="#C8102E"/>` : ""}
      ${y.year % 5 === 0 ? `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 4}" text-anchor="middle" font-size="12">${y.year}</text>` : ""}</g>`;
  }).join("");
  const tl = `<svg class="ectl" viewBox="0 0 ${W} ${H}" role="img" aria-label="Records each year since ${v.since}"><line x1="0" y1="${H - 20}" x2="${W}" y2="${H - 20}" stroke="currentColor" stroke-opacity=".35"/>${bars}</svg>
    <div class="small muted"><span class="plak" style="background:#E07B00"></span> records <span class="plak" style="background:#C8102E"></span> danger close</div>`;
  const series = v.series.map(sr => { const vals = Object.entries(sr.values).sort((p, q) => p[0] - q[0]);
    return `<div class="ecser"><b>${esc(sr.label)}</b> <span class="muted">${a(sr.url, sr.stated_by)}</span><div class="chips">${vals.map(([y, n_]) => `<span class="chip">${esc(y)}: <b>${n(n_)}</b></span>`).join(" ")}</div></div>`; }).join("");
  const sides = `<div class="eckey">${v.legend.map(l => `<span class="eck"><svg viewBox="0 0 24 24" width="20" height="20"><path d="${l.path}" fill="currentColor" fill-rule="evenodd"/></svg>${esc(l.label)}</span>`).join("")}
    <span class="eck"><i class="ring"></i>danger close</span></div>
    <div class="eckey"><b>Craft</b>${v.sides.filter(sd => sd.craft).map(sd => `<span class="eck"><i style="background:${esc(sd.color)}"></i>${flagRow(sd.name.split("/"), 2)}${esc(sd.name)}</span>`).join("")}</div>
    <div class="eckey"><b>Answered by</b>${v.sides.filter(sd => sd.answered).map(sd => `<span class="eck"><i style="background:none;border:2.5px solid ${esc(sd.color)};border-radius:50%"></i>${flagRow(sd.name.split("/"), 2)}${esc(sd.name)}</span>`).join("")}</div>`;
  const recs = v.records.filter(r => !year || r.day.startsWith(String(year)));
  const list = `<div class="list">${recs.slice(0, 40).map(r => `<div class="li${r.danger ? " bad" : ""}"><div class="lt">${a(r.url, r.title || r.kind_name)}</div>
    <div class="lm">${esc(r.day)} · <b>${esc(r.kind_name)}</b>${r.count ? ` (${n(r.count)})` : ""} · ${flagRow([r.side_a], 1)}${esc(r.side_a)} and ${flagRow(r.side_b.split("/"), 2)}${esc(r.side_b)}${r.place ? ` · ${esc(r.place)}` : ""} · ${esc(r.stance_name)}: ${esc(r.stated_by)}</div></div>`).join("") || `<p class="small muted">None kept${year ? ` for ${year}` : ""}.</p>`}</div>
    ${recs.length > 40 ? `<p class="small muted">${n(recs.length - 40)} more.</p>` : ""}`;
  el.innerHTML = `${areas.length > 1 ? `<div class="tabstrip cards nocm">${areas.map(x => `<button type="button" data-ecpick="${esc(x.id)}" class="${x.id === id ? "cur" : ""}">${esc(x.name)}</button>`).join("")}</div>` : ""}
    <h4>${esc(v.area.name)} since ${v.since}</h4>${tl}${series}
    <div class="ecmap">${v.map || ""}</div>${sides}
    <h4>${year ? `${year}` : "Every record"} <span class="muted">${n(recs.length)}</span>${year ? ` <button type="button" class="btn small" data-ecyear="">All years</button>` : ""}</h4>${list}`;
  el.dataset.ecarea = id;
}
document.addEventListener("click", e => {
  const p = e.target.closest("[data-ecpick]"); if (p) { const el = p.closest("[data-ecarea]"); ecAreaDraw(el, p.dataset.ecpick); return; }
  const y = e.target.closest("[data-ecyear]"); if (y) { const el = y.closest("[data-ecarea]"); if (el) ecAreaDraw(el, el.dataset.ecarea, y.dataset.ecyear ? +y.dataset.ecyear : 0); }
});
document.addEventListener("keydown", e => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const y = e.target.closest && e.target.closest("g[data-ecyear]"); if (!y) return; e.preventDefault(); y.dispatchEvent(new MouseEvent("click", { bubbles: true }));
});
document.addEventListener("change", async e => {
  const inp = e.target.closest("[data-ecimport]");
  if (!inp || !inp.files.length) return;
  let ok = 0;
  for (const f of inp.files) {
    try { await api(`/api/encounters/import?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); ok++; }
    catch (err) { toast(err.message); }
  }
  inp.value = "";
  if (ok) { toast(`${ok} release${ok > 1 ? "s" : ""} imported`); if (typeof go === "function") go(location.hash); }
}, true);
// Military aircraft heard over the last day inside a theater's or command's frame, by role, with the pace of reading.
function airHtml(v, can) {
  if (!v) return "";
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
  const pace = `<div class="row small"><label>Read <select data-airpace${can ? "" : " disabled"}>${v.paces.map(p => `<option value="${p}"${p === v.every ? " selected" : ""}>${p ? `every ${p} minutes (${v.month_mb[String(p)]} MB a month)` : "Off"}</option>`).join("")}</select></label>
    ${v.at ? `<span class="muted">read ${posted(v.at)}, ${n(v.all || 0)} worldwide, ${n(v.n || 0)} with a position</span>` : ""}</div>`;
  const key = (v.seen || []).filter(x => x.role === "tanker" || x.role === "isr");
  return `<h3>Military aircraft <span class="muted">heard in the last 24 hours, adsb.lol</span></h3>${pace}
    ${v.at ? `${(v.roles || []).length ? `<div class="kpis">${v.roles.map(r => `<div class="kpi"><b style="color:${esc(r.color)}">${n(r.n)}</b><span>${esc(r.label.toLowerCase())}</span></div>`).join("")}</div>` : `<p class="small muted">None heard here in the last 24 hours.</p>`}
      ${key.length ? `<div class="list">${key.slice(0, 15).map(x => `<div class="li"><div class="lt">${a(x.url, [x.flight, x.type, x.reg].filter(Boolean).join(" · ") || x.hex)}</div><div class="lm">${esc(x.role === "tanker" ? "tanker" : "surveillance or command")} · last heard ${posted(x.last)} · ${n(x.n)} position${x.n === 1 ? "" : "s"}</div></div>`).join("")}</div>` : ""}
      <p class="small faint">Only aircraft that broadcast are heard; most military aircraft over a war zone do not. ${a(v.page, "adsb.lol")}, Open Database License.</p>` : ""}`;
}
document.addEventListener("change", async e => {
  const s = e.target.closest("[data-airpace]"); if (!s) return;
  const every = +s.value;
  if (every && !await askData("air", { every }, null, "Start")) { s.value = "0"; return; }
  try { await post("/api/aircraft/set", { every }); toast(every ? `Reading military aircraft every ${every} minutes` : "Military aircraft off"); } catch (err) { toast(err.message); }
});
// Internet outages of the last 7 days in a theater's or command's countries, from IODA.
function iodaHtml(v) {
  if (!v || !v.on || !v.read) return "";
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
  const ev = v.events || [];
  return `<h3>Internet outages <span class="muted">last 7 days, IODA</span></h3>
    ${ev.length ? `<div class="kpis"><div class="kpi"><b>${n(v.n)}</b><span>outages</span></div><div class="kpi${v.going ? " bad" : ""}"><b>${n(v.going)}</b><span>still going</span></div><div class="kpi"><b>${n(v.countries)}</b><span>countries</span></div></div>
      <div class="list">${ev.slice(0, 25).map(e => `<div class="li"><div class="lt">${a(e.url, `${e.region ? e.region + ", " : ""}${e.country}`)} <span class="muted">${e.going ? `<b style="color:var(--flash)">still going</b>, ${e.hours} h so far` : `${e.hours} h`}</span></div><div class="lm">from ${esc(new Date(e.start * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))} · seen in ${esc(e.src)}</div></div>`).join("")}</div>
      ${ev.length > 25 ? `<p class="small muted">${n(ev.length - 25)} more.</p>` : ""}` : `<p class="small muted">None detected here in 7 days.</p>`}
    <div class="small muted">${a(v.page, "IODA")}, Georgia Tech, read ${posted(v.read)}</div>`;
}

// The State Department's travel advisories for a theater's or command's countries: level, risks, U.S. staff departures.
function advHtml(v) {
  if (!v || !v.on || !v.read || !(v.rows || []).length) return "";
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`, day = s => s ? new Date(s + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
  return `<h3>U.S. travel advisories <span class="muted">State Department</span></h3><div class="list">${v.rows.map(r => `<div class="li"><div class="lt"><span class="advl l${r.level}">Level ${r.level}</span> ${a(r.url, r.country)} <span class="muted">${esc(r.label)}</span>${r.change ? ` <b style="color:${r.change.level > r.change.prev ? "var(--flash)" : "var(--ok)"}">${r.change.level > r.change.prev ? "raised" : "lowered"} from ${r.change.prev}, ${esc(new Date(r.change.at * 1000).toLocaleDateString())}</b>` : ""}</div>
    <div class="lm">updated ${esc(day(r.updated))}${r.risks.length ? ` · ${esc(r.risks.join(", "))}` : ""}</div>${r.staff ? `<div class="small"><b>${esc(r.staff)}:</b> “${esc(r.words)}”</div>` : ""}</div>`).join("")}</div>
    <div class="small muted">${a(v.page, "travel.state.gov")}, read ${posted(v.read)}${v.since ? `; changes counted since ${esc(new Date(v.since * 1000).toLocaleDateString())}` : ""}</div>`;
}
function advChangesHtml(d) {
  const cs = (d && d.changes) || []; if (!cs.length) return "";
  return `<h2>U.S. travel advisories changed <span class="muted">last 30 days, State Department</span></h2><div class="chips">${cs.map(c => `<a class="chip" href="${esc(c.url)}" target="_blank" rel="noopener noreferrer" style="color:${c.up ? "var(--flash)" : "var(--ok)"}">${esc(c.country)} ${c.prev}→${c.level}${c.staff ? " · " + esc(c.staff.toLowerCase()) : ""} <span class="muted">${esc(new Date(c.at * 1000).toLocaleDateString())}</span></a>`).join("")}</div>`;
}

// Key actors: the theater's sides with their reports, the participants Wikidata records, and CFR's own section to read.
function actorsHtml(v) {
  if (!v) return "";
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
  const S = v.sides || [], W = (v.wikidata || []).filter(w => (w.parts || []).length), C = v.acd || [], F = v.fto || {}, M = v.acd_meta || {};
  if (!S.length && !W.length && !C.length && !(v.cfr || []).length) return "";
  const party = (xs, xs2) => `${xs.map(esc).join(", ")}${xs2.length ? ` <span class="muted">with ${xs2.map(esc).join(", ")} in support</span>` : ""}`;
  return `<h3>Key actors</h3>
    ${C.length ? `<h4>Parties <span class="muted">UCDP/PRIO Armed Conflict Dataset ${esc(M.version)}, ${esc(M.year)}</span></h4><div class="list">${C.map(c => `<div class="li"><div class="lt">${party(c.a, c.a2)} <b>against</b> ${party(c.b, c.b2)}</div>
      <div class="lm">${a(c.url, `UCDP conflict ${c.id}`)}${c.territory ? ` · over ${esc(c.territory)}` : ""} · ${esc(c.type)} · ${esc(c.intensity)}${c.start ? ` · since ${esc(c.start)}` : ""}</div></div>`).join("")}</div>
      <p class="small faint">${a(M.page, "UCDP")} (Uppsala University) and PRIO, CC BY 4.0, ${a(M.file, "the file read")}.</p>` : ""}
    ${(F.rows || []).length ? `<h4>U.S. designations <span class="muted">Foreign Terrorist Organizations, State Department</span></h4><div class="chips">${F.rows.map(r => `<span>${esc(r.name)} <span class="muted small">designated ${esc(r.date)}</span></span>`).join(" · ")}</div>
      <p class="small faint">${a(F.copy, `Archived copy of ${F.copy_date}`)}, ${F.days} day${F.days === 1 ? "" : "s"} before today (${a(F.page, "state.gov")} refuses automated reads).</p>` : ""}
    ${S.length ? `<div class="list">${S.map(s => `<div class="li"><div class="lt"><b>${esc(s.name)}</b> <span class="muted">named in ${n(s.named)} of ${n(v.events)} events, last ${v.days} days${s.by ? `; ${n(s.by)} strikes attributed` : ""}</span></div>
      ${s.newest ? `<div class="lm">Newest: ${s.newest.url ? a(s.newest.url, s.newest.headline) : esc(s.newest.headline)} · ${posted(s.newest.ts)}</div>` : `<div class="lm">Not named in this theater's reports in ${v.days} days</div>`}</div>`).join("")}</div>
      <p class="small faint">Sides as set for this theater (Manage theaters), counted from its reports.</p>` : ""}
    ${W.map(w => `<h4>Participants, ${a(w.url, w.label)} <span class="muted">Wikidata, community-edited${w.start ? `, from ${esc(w.start)}` : ""}${w.end ? ` to ${esc(w.end)}` : ""}</span></h4>
      <div class="chips">${w.parts.map(p => `${a("https://www.wikidata.org/wiki/" + p.qid, p.label)}${p.refs.length ? ` <span class="small">(${p.refs.map((r, i) => a(r, "ref " + (i + 1))).join(", ")})</span>` : ""}`).join(" · ")}</div>`).join("")}
    ${(v.cfr || []).length ? `<p class="small">Also: ${v.cfr.map(c => a(c.url, `CFR Global Conflict Tracker, ${c.name}: Key Actors`)).join(" · ")} (read there; CFR's terms do not allow showing its text here)</p>` : ""}`;
}

// The UN Security Council: meetings with what each decided and the vote, vetoes, and each member's vote, from the UN's
// Dag Hammarskjöld Library and Digital Library. unscHtml for a theater or command, unscGroupHtml for the UN group.
const unA = (u, t) => u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>` : esc(t);
const unDay = s => s ? new Date(s + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
function unscOutcome(o) {
  const res = o.vetoed && o.vetoed.length ? `<b style="color:var(--flash)">vetoed by ${esc(o.vetoed.join(" and "))}</b>` : o.kind === "draft" ? `<b style="color:var(--flash)">${esc(o.result || "not adopted")}</b>` : esc(o.result);
  const who = [(o.against || []).length ? `against: ${o.against.join(", ")}` : "", (o.abstained || []).length ? `abstained: ${o.abstained.join(", ")}` : ""].filter(Boolean).join("; ");
  return `<div class="small">${esc(o.label)} ${unA(o.url, o.symbol)} ${res}${o.vote ? ` <span class="muted">${esc(o.vote)}</span>` : ""}${who ? ` <span class="muted">(${esc(who)})</span>` : ""}
    ${(o.votes || []).length ? `<details><summary class="muted">Each member's vote</summary><div class="chips">${o.votes.map(v => `<span class="chip" style="color:${v.vote === "no" ? "var(--flash)" : v.vote === "yes" ? "var(--ok)" : "var(--muted)"}">${esc(v.country)}${v.perm ? " *" : ""} ${esc(v.vote)}</span>`).join("")}</div><div class="faint">* permanent member. ${unA(o.dl, "UN Digital Library voting record")}</div></details>` : ""}</div>`;
}
function unscMeeting(m) {
  return `<div class="li"><div class="lt">${unA(m.url, m.rec)} <span class="muted">${esc(unDay(m.day))}</span> ${esc(m.topic)}${m.press ? ` · ${unA(m.press, "press release")}` : ""}</div>${(m.outcomes || []).map(unscOutcome).join("")}</div>`;
}
function unscVeto(v) {
  return `<div class="li"><div class="lt"><span class="muted">${esc(unDay(v.day))}</span> ${unA(v.url, v.draft)} <b style="color:var(--flash)">vetoed by ${esc(v.members.join(" and "))}</b></div><div class="lm">${esc(v.topic)}</div></div>`;
}
function unscFoot(v) {
  return `<div class="small muted">${unA(v.page, "UN Security Council meetings and outcomes")} and ${unA(v.veto_page, "veto list")}, Dag Hammarskjöld Library; members' votes from the UN Digital Library, read ${posted(v.read)}</div>`;
}
function unscHtml(v) {
  if (!v || !v.on || !v.read) return "";
  const ms = v.meetings || [], vs = v.vetoes || [];
  return `<h3>UN Security Council <span class="muted">meetings naming ${esc((v.places || []).join(", ") || "it")}, last ${v.days} days</span></h3>
    ${ms.length ? `<div class="list">${ms.slice(0, 12).map(unscMeeting).join("")}</div>${ms.length > 12 ? `<p class="small muted">${n(ms.length - 12)} more.</p>` : ""}` : `<p class="small muted">No meeting named it in ${v.days} days.</p>`}
    ${vs.length ? `<div class="small"><b>Vetoed in the last year</b></div><div class="list">${vs.map(unscVeto).join("")}</div>` : ""}
    ${unscFoot(v)}`;
}
function unscGroupHtml(v) {
  if (!v || !v.on || !v.read) return "";
  return `<h3>Security Council <span class="muted">${v.year}</span></h3>
    <div class="kpis"><div class="kpi"><b>${n(v.n_meetings)}</b><span>meetings</span></div><div class="kpi"><b>${n(v.n_res)}</b><span>resolutions adopted</span></div>
      <div class="kpi"><b>${n(v.n_prst)}</b><span>presidential statements</span></div><div class="kpi FLASH"><b>${n(v.n_vetoed)}</b><span>drafts vetoed</span></div><div class="kpi"><b>${n(v.n_failed)}</b><span>drafts not adopted</span></div></div>
    <h3>Latest meetings</h3><div class="list">${(v.meetings || []).map(unscMeeting).join("") || '<p class="small muted">None read yet.</p>'}</div>
    ${(v.split || []).length ? `<h3>Not unanimous <span class="muted">${v.year}</span></h3><div class="list">${v.split.map(o => `<div class="li"><div class="lt"><span class="muted">${esc(unDay(o.day))}</span> ${esc(o.topic)}</div>${unscOutcome(o)}</div>`).join("")}</div>` : ""}
    <h3>Vetoes <span class="muted">last 12 months</span></h3>${(v.vetoes || []).length ? `<div class="list">${v.vetoes.map(unscVeto).join("")}</div>` : `<p class="small muted">None.</p>`}
    ${v.since ? `<div class="small">Vetoes since ${esc(unDay(v.since))}: ${v.tally.map(t => `${esc(t.country)}${t.country === "Russia" ? " (with the Soviet Union)" : ""} ${n(t.n)}`).join(" · ")} <span class="muted">(many early ones were on paragraphs or amendments)</span></div>` : ""}
    ${unscFoot(v)}`;
}

// Displacement (UNHCR, end of its newest year, the year before beside it) and food crisis (IPC's newest analyses) for a
// theater's or command's countries, each figure as published with its source and date.
function humHtml(v) {
  if (!v || !v.on || !v.read || !(v.rows || []).length) return "";
  const a = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
  const ch = (now, was) => was == null || !now && !was ? "" : now === was ? "" : ` <span class="small" style="color:${now > was ? "var(--flash)" : "var(--ok)"}">${now > was ? "▲" : "▼"} ${n(Math.abs(now - was))}</span>`;
  const fig = (r, side, k) => (r.disp && r.disp[side][k]) || 0, old = (r, side, k) => r.prev ? (r.prev[side][k] || 0) : null;
  const disp = v.rows.filter(r => r.disp);
  const food = v.rows.filter(r => r.ipc.length);
  const per = { current: "now", "first projection": "projected", "second projection": "projected later" };
  return `<h3>Displacement and food crisis <span class="muted">UNHCR, IPC</span></h3>
    ${disp.length ? `<div class="tbl"><table><thead><tr><th>End ${v.year}</th><th>Refugees from it</th><th>Asylum seekers from it</th><th>Internally displaced</th><th>Refugees it hosts</th></tr></thead><tbody>
      ${disp.map(r => `<tr><td>${esc(r.country)}</td>${[["from", "refugees"], ["from", "asylum_seekers"], ["from", "idps"], ["hosted", "refugees"]].map(([s, k]) => `<td>${n(fig(r, s, k))}${ch(fig(r, s, k), old(r, s, k))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <div class="small muted">Change against the end of ${v.year - 1}. ${a(v.unhcr, "UNHCR Refugee Data Finder")}, CC BY 4.0, read ${posted(v.unhcr_at)}</div>` : ""}
    ${food.length ? `<div class="list">${food.map(r => `<div class="li"><div class="lt">${a(r.ipc[0].url, r.country)} <span class="muted">IPC analysis of ${esc(r.ipc[0].analysis)}</span></div>
      ${r.ipc.map(x => `<div class="small">${esc(per[x.period] || x.period)} (${esc(x.from)} to ${esc(x.to)}): <b>${n(x.p3)}</b> in Phase 3 or worse, ${Math.round(x.p3_share * 100)}% of ${n(x.analysed)} analysed${x.p4 ? `; ${n(x.p4)} in Phase 4 (emergency)` : ""}${x.p5 ? `; <b style="color:var(--flash)">${n(x.p5)} in Phase 5 (catastrophe)</b>` : ""}</div>`).join("")}</div>`).join("")}</div>
      <div class="small muted">${a(v.ipc, "IPC")} national analyses as published on ${a(v.hdx, "HDX")} (public domain), read ${posted(v.ipc_at)}. Only the people analysed are counted.</div>` : ""}`;
}
