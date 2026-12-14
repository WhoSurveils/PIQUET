/* ================= Counts: a country's forces laid out like a Military Balance entry ================= */
// War Room, Counts (#counts=Country): personnel, land, artillery, air defence, air, sea, missiles and spending, each
// figure linked to its source. A figure from more than one source carries [1][2]: each opens that figure's
// bibliography, everything that went into it (the count, other counts, imports delivered, deliveries, losses, arms
// given away), each with where to look and what it says. A theater's Counts section puts its countries side by side.
const CNT = { figs: new Map(), seq: 0, list: null, d: null, cmp: null };
const CNT_ROLE = { count: "The figure", "other count": "Another count", "imports delivered": "Imports delivered", delivery: "Delivery", ordered: "Ordered",
  delivered: "Delivered", adds: "A later shipment", uncounted: "A shipment with no count", expected: "Expected", framework: "Framework", "given away": "Given away",
  lost: "Lost", context: "Context" };
const CNT_TIER = { official: "official", government: "government estimate", research: "research", analyst: "analyst estimate", old: "old series" };
// When a figure was measured: a forces.json figure's as-of date and its tier, else its year.
const cntOld = r => r.old ? `<div class="cnttier cntold">${n(r.age)} years old</div>` : "";
const cntWhen = r => r.as_of ? `${esc(r.as_of)}${r.tier ? `<div class="cnttier">${esc(CNT_TIER[r.tier] || r.tier)}</div>` : ""}` : esc(r.year || "") + cntOld(r);
const cntKey = () => { try { return localStorage.getItem("piquet.counts") || ""; } catch (_) { return ""; } };
const cntSave = c => { try { localStorage.setItem("piquet.counts", c); } catch (_) {} };

// Keep a figure's sources so a tap on one of its numbers can open them; returns its id.
function cntFig(f) { const id = "f" + (++CNT.seq); CNT.figs.set(id, f); return id; }
// The distinct sources of a figure, numbered as the server numbered them (or in order).
function cntDistinct(cites) {
  const seen = new Map();
  (cites || []).forEach((c, i) => { const n_ = c.n || i + 1; if (!seen.has(n_)) seen.set(n_, { ...c, n: n_ }); });
  return [...seen.values()];
}
// The figure itself: a link to its main source; with more than one source, its numbers after it.
function cntNum(f, text) {
  const cs = cntDistinct(f.cites), main = cs.find(c => c.role === "count") || cs[0];
  const body = main && main.url ? `<a href="${esc(main.url)}" target="_blank" rel="noopener noreferrer" title="${esc([main.publisher, main.title, main.where].filter(Boolean).join(" · "))}">${esc(text)}</a>` : esc(text);
  return body + cntSup(f);
}
function cntSup(f) {
  const cs = cntDistinct(f.cites); if (cs.length < 2) return "";
  const id = cntFig(f);
  return `<sup class="bcite">${cs.map(c => `<a href="#" data-cbib="${id}" data-n="${c.n}" title="${esc([c.publisher, CNT_ROLE[c.role] || c.role].filter(Boolean).join(" · "))}">[${c.n}]</a>`).join("")}</sup>`;
}
// The bibliography of one figure: how it was reached, then each source with its words, where to look, its date and links.
function cntBib(id, n_) {
  const f = CNT.figs.get(id); if (!f) return;
  let dlg = document.getElementById("bibdlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "bibdlg"; dlg.className = "bibdlg"; dlg.setAttribute("aria-label", "Sources of this figure"); document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); }); }
  const days = c => c.archived ? ` <a href="${esc(c.archive)}" target="_blank" rel="noopener noreferrer">archived copy, ${esc(c.archived)}${c.archived_days != null ? `, ${n(c.archived_days)} days before today` : ""}</a>` : "";
  const li = c => `<li id="bib${c.n}" class="${String(c.n) === String(n_) ? "on" : ""}"><span class="bibn">[${c.n}]</span><div>
      <div><span class="bibrole r-${esc((c.role || "").replace(/\s+/g, "-"))}">${esc(CNT_ROLE[c.role] || c.role || "Source")}</span> <b>${esc(c.publisher || "")}</b>${c.tier ? ` <span class="small cnttier">${esc(CNT_TIER[c.tier] || c.tier)}</span>` : c.kind ? ` <span class="faint small">${esc(c.kind)}</span>` : ""}${c.paywall ? ` <span class="faint small">subscription</span>` : ""}</div>
      <div>${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.title || c.url)}</a>` : esc(c.title || "")}${c.date || c.published ? ` <span class="muted small">${esc(c.date || c.published)}</span>` : ""}</div>
      ${c.says ? `<div class="bibsays">“${esc(c.says)}”${c.en ? ` <span class="muted">(${esc(c.en)})</span>` : ""}</div>` : ""}
      ${c.where ? `<div class="small muted">Where to look: ${esc(c.where)}</div>` : ""}
      <div class="small">${days(c)}${c.copy ? ` <a href="${balCopy(c.copy)}" target="_blank" rel="noopener noreferrer">Piquet's copy</a>` : ""}${c.pic ? ` <a href="${esc(c.pic)}" target="_blank" rel="noopener noreferrer">picture</a>` : ""}</div></div></li>`;
  dlg.innerHTML = `<div class="dlg-h"><h2>${esc(f.label || "Figure")}: ${esc(f.text || "")}</h2><span class="spacer"></span><button class="ghost" data-close aria-label="Close">✕</button></div>
    <div class="dlg-b">${f.where ? `<p class="small muted">${esc(f.where)}</p>` : ""}${f.how ? `<p class="bibhow"><b>How it was reached:</b> ${esc(f.how)}</p>` : ""}
      <ol class="biblist">${cntDistinct(f.cites).map(li).join("")}</ol></div>`;
  if (!dlg.open) dlg.showModal();
  const on = dlg.querySelector("li.on"); if (on) on.scrollIntoView({ block: "nearest" });
}
document.addEventListener("click", e => { const a = e.target.closest && e.target.closest("[data-cbib]"); if (!a) return; e.preventDefault(); e.stopPropagation(); cntBib(a.dataset.cbib, a.dataset.n); }, true);

// ---------------- a type's specs (Military Factory, Army Recognition): looked up on demand, the data shown first
const CNT_SPEC = ["Land", "Artillery", "Air defence", "Missiles", "Air", "Sea"];
async function cntSpecs(country, type, group) {
  let d;
  try {
    const q = `country=${encodeURIComponent(country)}&type=${encodeURIComponent(type)}&group=${encodeURIComponent(group)}`;
    d = await api(`/api/specs?${q}`);
    if ((d.need || []).length) {
      if (!(await askData("specs", { country, type, group }, null, "Look up"))) { if (!d.found.length) return; }
      else d = await post("/api/specs", { country, type, group });
    }
  } catch (e) { toast(e.message); return; }
  let dlg = document.getElementById("specdlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "specdlg"; dlg.className = "bibdlg"; dlg.setAttribute("aria-label", "Specs"); document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); }); }
  const one = f => `<section class="specsite"><h3>${esc(f.site)} <span class="faint small">analyst estimate</span></h3>
      <p><a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.name || f.url)}</a>${f.role ? ` · ${esc(f.role)}` : ""}${f.origin ? ` · ${esc(f.origin)}${f.year ? ` ${esc(f.year)}` : ""}` : ""}
        <span class="muted small">read ${esc(new Date(f.read * 1000).toLocaleDateString())}${f.edited ? `, page last edited ${esc(f.edited)}` : ""}</span></p>
      ${f.exact ? "" : `<p class="small muted">No page for this exact variant: the nearest family page.</p>`}
      <div class="tbl"><table class="small"><tbody>${(f.specs || []).map(([a, b]) => `<tr><th scope="row">${esc(a)}</th><td>${esc(b)}</td></tr>`).join("")}
        ${f.production ? `<tr><th scope="row">Total production</th><td>${esc(f.production)}</td></tr>` : ""}
        ${(f.armament || []).length ? `<tr><th scope="row">Armament</th><td>${f.armament.map(esc).join("<br>")}</td></tr>` : ""}
        ${(f.operators || []).length ? `<tr><th scope="row">Operators</th><td>${esc(f.operators.join(", "))}</td></tr>` : ""}</tbody></table></div></section>`;
  dlg.innerHTML = `<div class="dlg-h"><h2>${esc(type)}</h2><span class="spacer"></span><button class="ghost" data-close aria-label="Close">✕</button></div>
    <div class="dlg-b"><p class="small muted">${esc(country)}, ${esc(group)}</p>${d.found.map(one).join("") || `<p class="small muted">No page found for ${esc(type)}.</p>`}
      ${(d.missing || []).length ? `<p class="small faint">Not found on: ${esc(d.missing.join(", "))}</p>` : ""}</div>`;
  if (!dlg.open) dlg.showModal();
}
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest("[data-spec]"); if (!b) return; e.preventDefault(); e.stopPropagation(); cntSpecs(b.dataset.sc, b.dataset.spec, b.dataset.sg); }, true);

// ---------------- one country
const cntBox = () => `<div class="cntpage" id="cntbox">${loaderHtml()}</div>`;
async function cntLoad(country) {
  const box = document.getElementById("cntbox"); if (!box) return;
  try { CNT.list = CNT.list || await api("/api/counts/countries"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  country = country || cntKey() || CNT.list.first[0] || "Poland";
  const cy = box.dataset.cmp || "";
  let d, c = null;
  try { [d, c] = await Promise.all([api(`/api/counts?country=${encodeURIComponent(country)}`), cy ? api(`/api/counts?country=${encodeURIComponent(country)}&upto=${cy}`) : null]); }
  catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  cntSave(country); CNT.d = d; CNT.cmp = c; CNT.figs.clear();
  box.innerHTML = cntSheet(d, c, cy);
  cntWire(box);
}
function cntSheet(d, c, cy) {
  const old = new Map(); (c ? c.groups : []).forEach(g => g.rows.forEach(r => old.set(r.key, r)));
  const opt = x => `<option value="${esc(x)}">`;
  const pick = `<div class="row cntpick"><label class="small">Country <input id="cntc" list="cntlist" value="${esc(d.country)}" autocomplete="off" spellcheck="false"></label>
    <datalist id="cntlist">${CNT.list.first.map(opt).join("")}${CNT.list.all.filter(x => !CNT.list.first.includes(x)).map(opt).join("")}</datalist>
    <label class="small">Compare with <select id="cntcmp"><option value="">–</option>${d.years.map(y => `<option${String(y) === cy ? " selected" : ""}>${y}</option>`).join("")}</select></label></div>`;
  const all = d.groups.flatMap(g => g.rows), get = k => all.find(r => r.key === k);
  const kp = (r, label) => r ? `<div class="kpi"><b>${cntNum(r, r.text)}</b><span>${esc(label)}${r.as_of ? `, as of ${esc(r.as_of)}${r.tier ? ` (${esc(CNT_TIER[r.tier] || r.tier)})` : ""}` : r.year ? `, ${r.year}${r.old ? `, ${n(r.age)} years old` : ""}` : ""}</span></div>` : "";
  const kpis = [kp(get("personnel_active") || get("personnel"), get("personnel_active") ? "active personnel" : "armed forces personnel"), kp(get("tanks"), "main battle tanks"),
    kp(get("cbt"), "combat aircraft"), kp(get("usd_const"), "military spending")].join("");
  const ch = (r, o) => { if (!o || o.value == null || r.value == null || o.value === r.value) return o ? `<td class="num muted">${o.value === r.value && o.value != null ? "=" : ""}</td>` : "";
    const dv = r.value - o.value, pct = o.value ? Math.round(dv / o.value * 1000) / 10 : null;
    return `<td class="num"><span class="pcd ${dv > 0 ? "up" : "down"}">${dv > 0 ? "+" : "−"}${r.group === "Spending" || r.group === "Finances" ? (pct != null ? Math.abs(pct) + "%" : "") : n(Math.abs(dv))}</span></td>`; };
  const ctx = r => [r.received ? `received ${n(r.received.n)} since ${r.received.since} (imports)` : "", r.lost ? `lost ${n(r.lost)} (Oryx)` : "", r.given ? `given to Ukraine ${r.given} (Oryx)` : ""].filter(Boolean).join(" · ");
  const row = r => { const o = old.get(r.key), types = r.types || [];
    return `<tr class="cntrow${types.length ? " hastypes" : ""}" ${types.length ? `data-cfold="${esc(r.key)}"` : ""}><th scope="row">${types.length ? `<button type="button" class="cntfold" aria-expanded="false" aria-label="Types">▸</button>` : ""}${esc(r.label)}${ctx(r) ? `<div class="cntctx">${esc(ctx(r))}</div>` : ""}</th>
      <td class="num cntv${r.value == null ? " none" : ""}">${r.value == null ? (r.cites.length ? `–${cntSup({ ...r, text: "no open count" })}` : "–") : cntNum(r, r.text)}</td><td class="cnty">${cntWhen(r)}</td>
      ${c ? `<td class="num cnto">${o ? (o.value == null ? "–" : esc(o.text)) : ""}</td>${ch(r, o)}` : ""}</tr>` +
      types.map(t => `<tr class="cnttype" data-cof="${esc(r.key)}" hidden><th scope="row">${esc(t.label)}${CNT_SPEC.includes(r.group) && t.label ? ` <button type="button" class="ghost cntspec" data-spec="${esc(t.label)}" data-sg="${esc(r.group)}" data-sc="${esc(d.country)}">Specs</button>` : ""}${(t.notes || []).length ? `<div class="cntctx">${t.notes.map(esc).join("<br>")}</div>` : ""}</th>
        <td class="num">${cntNum({ ...t, where: `${d.country}, ${r.label}` }, t.text)}</td><td class="cnty">${esc(t.year || "")}${cntOld(t)}</td>${c ? `<td></td><td></td>` : ""}</tr>`).join(""); };
  d.groups.forEach(g => g.rows.forEach(r => { r.group = r.group || g.group; }));
  const card = g => `<section class="cntcard"><h4>${esc(g.group)}</h4><table class="cnttab"><thead><tr><th></th><th class="num">Count</th><th>Year</th>${c ? `<th class="num">${esc(cy)}</th><th class="num">Change</th>` : ""}</tr></thead>
    <tbody>${g.rows.map(r => { r.where = `${d.country}, ${g.group}`; return row(r); }).join("")}</tbody></table></section>`;
  const src = d.sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.publisher)}</a>`);
  // Each section opens in its own popout (cntWire), drawn from here.
  CNT.cards = d.groups.map(g => ({ title: `${d.country}: ${g.group}`, html: card(g) }));
  return `${pick}<div class="cntsheet">
    <div class="cnttitle">${flagRow([d.country], 1)}<h3 class="cntname">${esc(d.country)}</h3></div>
    ${kpis ? `<div class="kpis cntkpis">${kpis}</div>` : ""}
    ${(d.new_editions || []).map(e => `<p class="small cntnew">New edition may be out: <a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.publisher)}, ${esc(e.title)}</a>${e.archived ? ` <span class="faint">(archived copy of ${esc(e.archived)})</span>` : ""} <span class="muted">“${esc(e.words)}”</span></p>`).join("")}
    ${d.groups.length ? `<nav class="ccards cntcards" aria-label="Sections">${d.groups.map((g, i) => { const f = g.rows.find(r => r.value != null);
      return `<button type="button" class="ccard" data-cntg="${i}"><b>${esc(g.group)}</b><span>${f ? `${esc(f.label)}: ${esc(f.text)}` : "–"}</span></button>`; }).join("")}</nav>` : `<p class="small muted">No counts for ${esc(d.country)}.</p>`}
    ${!d.filled ? `<div class="small muted">${balUnfilled()}</div>` : ""}
    ${src.length ? `<p class="small faint cntsrc">Sources: ${[...new Set(src)].join(" · ")}</p>` : ""}</div>`;
}
function cntWire(box) {
  const inp = box.querySelector("#cntc");
  if (inp) inp.addEventListener("change", () => { const v = inp.value.trim(); if (v) location.hash = "#counts=" + encodeURIComponent(v); });
  const cmp = box.querySelector("#cntcmp");
  if (cmp) cmp.onchange = () => { box.dataset.cmp = cmp.value; cntLoad(CNT.d && CNT.d.country); };
  box.querySelectorAll("[data-cntg]").forEach(b => b.onclick = () => { const C = (CNT.cards || [])[+b.dataset.cntg]; if (!C) return;
    const dlg = cardPop(C.title, C.html, "cntpop"); cntWire(dlg.querySelector(".dlg-b")); });
  box.querySelectorAll("[data-cfold]").forEach(tr => tr.onclick = e => { if (e.target.closest("a")) return;
    const open = tr.querySelector(".cntfold").getAttribute("aria-expanded") !== "true";
    tr.querySelector(".cntfold").setAttribute("aria-expanded", open); tr.querySelector(".cntfold").textContent = open ? "▾" : "▸";
    box.querySelectorAll(`[data-cof="${CSS.escape(tr.dataset.cfold)}"]`).forEach(x => { x.hidden = !open; }); });
}

// ---------------- a theater's countries side by side
const cntSideHtml = (kind, id) => `<h3>Counts</h3><div class="cntside" data-cntscope="${esc(kind)}|${esc(id)}">${loaderHtml()}</div>`;
async function cntSides(root) {
  for (const el of (root || document).querySelectorAll("[data-cntscope]")) {
    const [kind, id] = el.dataset.cntscope.split("|");
    let d; try { d = await api(`/api/counts/scope?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}`); } catch (e) { el.innerHTML = `<p class="small err">${esc(e.message)}</p>`; continue; }
    if (!d.rows.length) { el.innerHTML = `<p class="small muted">No counts for its countries.</p>`; continue; }
    const cols = d.cols.filter(c => d.rows.some(r => r.cells[c.key]));
    const cell = (r, c) => { const f = r.cells[c.key]; if (!f) return `<td class="num muted">–</td>`;
      return `<td class="num${f.value == null ? " none" : ""}">${f.value == null ? `–${cntSup({ ...f, label: `${r.country}, ${c.label}`, text: "no open count" })}` : cntNum({ ...f, label: `${r.country}, ${c.label}` }, f.text)}${f.year || f.as_of ? `<div class="cnty">${cntWhen(f)}</div>` : ""}</td>`; };
    el.innerHTML = `<div class="tscroll"><table class="cnttab cntsidetab"><thead><tr><th></th>${cols.map(c => `<th class="num">${esc(c.label)}</th>`).join("")}</tr></thead>
      <tbody>${d.rows.map(r => `<tr><th scope="row"><a href="#counts=${encodeURIComponent(r.country)}">${flagRow([r.country], 1)}${esc(r.country)}</a></th>${cols.map(c => cell(r, c)).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
}
// The pop-outs' Balance tab: a figure from several sources opens the same bibliography.
function cntRowSup(x) { return (x.cites || []).length > 1 ? cntSup({ label: x.label, text: x.text, how: x.how, cites: x.cites.map((c, i) => ({ ...c, n: c.n || i + 1, role: c.role || "count", date: c.date || c.published || "" })) }) : ""; }
