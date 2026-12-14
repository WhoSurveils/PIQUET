/* ================= fingerprints: search, the card, purge ================= */
const FP = { q: "", by: "any", from: "", to: "", lv: [], res: null, stats: null };
const FPL = ["Republished", "Near copy", "Heavy reuse", "Cites or borrows", "Same story"];
const FPBY = { any: "Anything", headline: "Headline", author: "Author", source: "Source", address: "Address", sentence: "Sentence",
  figure: "Figure", date: "Date", name: "Name", theme: "Theme" };
const fpDay = s => s ? new Date(s + "T00:00:00").getTime() / 1000 : "";

async function fpTab() {
  const box = $("#fpbox"); if (!box) return;
  box.innerHTML = dashGrid([dashCard({ key: "fp-search", title: "Search", body: `<div class="fpq">
      <input type="search" id="fpq" placeholder="Search fingerprints" aria-label="Search fingerprints" autocomplete="off" maxlength="500" value="${esc(FP.q)}">
      <select id="fpby" aria-label="Search by">${Object.entries(FPBY).map(([k, l]) => `<option value="${k}"${k === FP.by ? " selected" : ""}>${l}</option>`).join("")}</select>
      <label class="small muted">From <input type="date" id="fpfrom" value="${esc(FP.from)}"></label>
      <label class="small muted">To <input type="date" id="fpto" value="${esc(FP.to)}"></label></div>
    <div class="fplv">${FPL.map((l, i) => `<button type="button" class="small${FP.lv.includes(i) ? " primary" : ""}" data-fplv="${i}" aria-pressed="${FP.lv.includes(i)}">${l}</button>`).join("")}
      <span class="spacer"></span><span class="small muted" id="fpstat"></span><button type="button" class="small danger" id="fppurge">Purge fingerprints</button></div>
`}), dashCard({ key: "fp-results", title: "Results", body: `<div id="fpres">${loaderHtml()}</div>` })]);
  let t; const go = () => { clearTimeout(t); t = setTimeout(fpSearch, 250); };
  $("#fpq").oninput = e => { FP.q = e.target.value; go(); };
  $("#fpq").onkeydown = e => { if (e.key === "Enter") { clearTimeout(t); fpSearch(); } };
  $("#fpby").onchange = e => { FP.by = e.target.value; fpSearch(); };
  $("#fpfrom").onchange = e => { FP.from = e.target.value; fpSearch(); };
  $("#fpto").onchange = e => { FP.to = e.target.value; fpSearch(); };
  $$("#fpbox [data-fplv]").forEach(b => b.onclick = () => { const i = +b.dataset.fplv; FP.lv = FP.lv.includes(i) ? FP.lv.filter(x => x !== i) : [...FP.lv, i];
    b.classList.toggle("primary", FP.lv.includes(i)); b.setAttribute("aria-pressed", FP.lv.includes(i)); fpSearch(); });
  $("#fppurge").onclick = fpPurge;
  fpSearch();
}

async function fpSearch() {
  const res = $("#fpres"); if (!res) return;
  const qs = new URLSearchParams({ q: FP.q, by: FP.by, levels: FP.lv.join(","), n: "150" });
  if (FP.from) qs.set("from", fpDay(FP.from));
  if (FP.to) qs.set("to", fpDay(FP.to) + 86399);
  const seq = FP.seq = (FP.seq || 0) + 1;
  let d; try { d = await api("/api/fingerprints?" + qs); } catch (e) { res.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  if (seq !== FP.seq || !$("#fpres")) return;   // a newer search was sent meanwhile
  FP.stats = d.stats;
  $("#fpstat").textContent = `${plural(d.stats.articles, "article")} · ${n(d.stats.read)} read · ${(d.stats.bytes / 1e6).toFixed(0)} MB`;
  res.innerHTML = d.results.length ? `<div class="fplist">${d.results.map(r => `<button type="button" class="fprow" data-fpkey="${esc(r.key)}">
      <span class="fpt">${esc(r.title || r.url)}</span>
      <span class="small muted">${esc(r.source)} · ${posted(r.published)}${r.authors.length ? " · " + esc(r.authors.join(", ")) : ""}${r.read ? "" : " · headline only"}${r.versions > 1 ? ` · ${r.versions} versions` : ""}</span>
      <span class="fplvs">${r.levels.map((k, i) => k ? `<span class="badge">${n(k)} ${esc(FPL[i].toLowerCase())}</span>` : "").join("")}</span></button>`).join("")}</div>`
    : `<div class="empty">${d.stats.articles ? "Nothing matches." : "No fingerprints yet."}</div>`;
  res.querySelectorAll("[data-fpkey]").forEach(b => b.onclick = () => fpCard(b.dataset.fpkey));
}

// One article's fingerprint: who and when, its parts, its versions, and its matches by level.
async function fpCard(key, url) {
  const dlg = $("#fpdlg"), b = $("#fpb");
  b.innerHTML = `${loaderHtml()}`; $("#fph").textContent = "Fingerprint";
  if (!dlg.open) dlg.showModal();
  let c; try { c = await api(key ? `/api/fingerprint?key=${encodeURIComponent(key)}` : `/api/fingerprint?url=${encodeURIComponent(url)}`); }
  catch (e) { b.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  $("#fph").textContent = c.title || "Fingerprint";
  const P = c.parts || {}, part = (k, label) => (P[k] || []).length ? `<details${k === "sentence" ? " open" : ""}><summary>${label} <span class="muted">${n(P[k].length)}</span></summary>
      <ul class="fpparts">${P[k].map(x => `<li>${esc(x.text)}</li>`).join("")}</ul></details>` : "";
  const by = [0, 1, 2, 3, 4].map(l => c.matches.filter(m => m.level === l)).map((ms, l) => ms.length ? `<h3>${FPL[l]} <span class="muted">${n(ms.length)}</span></h3>
      <div class="fpms">${ms.map(m => { const s = m.shared, bits = [m.how, m.first === "this" ? "after this" : "came first"];
        if (s.passages) bits.push(plural(s.passages, "passage"));
        if (s.credit) bits.push("credits " + s.credit);
        if (s.via.length) bits.push("both credit " + s.via.join(", "));
        const sh = [...s.figures.slice(0, 4), ...s.names.slice(0, 5)];
        return `<div class="fpm"><button type="button" class="linkish" data-fpkey="${esc(m.key)}">${esc(m.title || m.url)}</button>
          <div class="small muted">${esc(m.source)} · ${posted(m.published)} · ${esc(bits.join(" · "))}</div>
          ${sh.length ? `<div class="small faint">${esc(sh.join(" · "))}</div>` : ""}
          ${s.sentence_text.length ? `<blockquote class="small">${esc(s.sentence_text[0])}</blockquote>` : ""}</div>`; }).join("")}</div>` : "").join("");
  b.innerHTML = `<div class="fpmeta">
      ${c.original ? `<span class="badge ok">Original</span>` : ""}
      <div class="small">${esc(c.source)}${c.authors.length ? " · " + esc(c.authors.join(", ")) : ""} · ${posted(c.published)}${c.modified ? ` · updated ${posted(c.modified)}` : ""}</div>
      <div class="small muted">First seen ${posted(c.first_seen)} · ${c.has_text ? `${plural(c.sentences, "sentence")} kept · ${plural(c.passages, "passage")}` : "headline only"}${c.themes.length ? " · " + esc(c.themes.join(", ")) : ""}</div>
      <div class="small"><a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.url)}</a></div>
      <div class="small faint fpkey">${esc(c.key)}</div></div>
    ${by ? `<div class="fpmatches">${by}</div>` : `<p class="small muted">Unique.</p>`}
    <h3>Parts</h3>${part("sentence", "Sentences")}${part("figure", "Figures")}${part("date", "Dates")}${part("quote", "Quotes")}${part("name", "Names")}
    ${part("credit", "Credits")}${part("theme", "Themes")}${part("author", "Authors")}${part("picture", "Picture")}
    ${c.versions.length ? `<h3>Versions</h3><ul class="fpparts">${c.versions.map(v => `<li>${n(v.n)}. ${posted(v.at)} · ${esc(v.title)}</li>`).join("")}</ul>` : ""}`;
  b.querySelectorAll("[data-fpkey]").forEach(x => x.onclick = () => fpCard(x.dataset.fpkey));
  b.scrollTop = 0;
}
$$("#fpdlg [data-close]").forEach(x => x.onclick = () => $("#fpdlg").close());

async function fpPurge() {
  let src = []; try { src = (await api("/api/fingerprints/sources")).sources; } catch (_) {}
  const html = `<div class="form fppurge">
      <label><input type="radio" name="fpmode" value="all" checked> All of them</label>
      <label><input type="radio" name="fpmode" value="before"> First seen before <input type="date" id="fpbefore"></label>
      <label><input type="radio" name="fpmode" value="source"> One source <select id="fpsrc">${src.map(x => `<option value="${esc(x.source)}">${esc(x.source)} (${n(x.n)})</option>`).join("")}</select></label></div>`;
  if (!await confirmDo("Purge fingerprints?", html, "Purge", "REMOVE")) return;
  const mode = ($("#cfmb [name=fpmode]:checked") || {}).value || "all";
  const body = { confirm: "REMOVE", mode };
  if (mode === "before") { if (!$("#fpbefore").value) { toast("Pick a date."); return; } body.before = fpDay($("#fpbefore").value); }
  if (mode === "source") body.source = $("#fpsrc").value;
  try { const r = await post("/api/fingerprints/purge", body); toast(`Purged ${plural(r.removed, "fingerprint")}, freed ${(r.freed / 1e6).toFixed(0)} MB.`); fpSearch(); }
  catch (e) { toast(e.message); }
}
