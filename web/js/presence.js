/* ================= presence ================= */
// The page's heartbeat: Piquet hears where this page is every few seconds (every 30 when the tab is hidden),
// at once on a page change, and a bye when the tab closes. A device is on while it beats.
const HERE = { page: Math.random().toString(36).slice(2, 12) + Date.now().toString(36), timer: 0, host: false, count: 0, busy: false, clicks: [], soon: 0, here: [] };
async function hereBeat() {
  clearTimeout(HERE.timer);
  if (HERE.busy) return;
  HERE.busy = true;
  try {
    const clicks = HERE.clicks.splice(0, 60);
    let r;
    try { r = await post("/api/here", { page: HERE.page, view: location.hash.slice(1) || "brief", nav: view(), title: ($("#crumb")?.textContent || "").trim(), clicks }); }
    catch (e) { HERE.clicks.unshift(...clicks.slice(0, 60 - HERE.clicks.length)); throw e; }
    HERE.host = !!r.host;
    if (r.acc) accApply(r.acc);
    if (r.host) whoShow(r.count || 0);
    presShow(r.here || []);
  } catch (_) {}
  HERE.busy = false;
  HERE.timer = setTimeout(hereBeat, document.hidden ? 30000 : 5000);
}
function whoShow(n) {
  const b = $("#whobtn"); if (!b) return;
  const was = HERE.count; HERE.count = n;
  b.hidden = !n; $("#whon").textContent = n;
  b.title = `${n} other device${n === 1 ? "" : "s"} on now`;
  if (was !== n && view() === "log" && typeof loadConns === "function") loadConns();
}
// Where everyone is: a dot in each person's colour (a phone, tablet or computer; the host its own) on the sidebar
// entry of the page they are on, and beside the page's name in the top bar for those on this page.
const presDot = p => `<span class="pdot${p.me ? " me" : ""}" style="background:${esc(p.color)}" title="${esc(p.host ? "Host" : p.name)}${p.me ? " (you)" : ""}">${ICON[p.kind === "host" ? "host" : p.kind === "tablet" ? "tablet" : p.kind === "phone" ? "phone" : "computer"]}</span>`;
function presShow(list) { HERE.here = list; presRender(); }
function presRender() {
  const list = HERE.here, solo = list.length < 2;
  $$("#nav .pres").forEach(x => x.parentNode.removeChild(x));
  const by = {};
  for (const p of list) (by[p.nav] = by[p.nav] || []).push(p);
  for (const [k, ps] of Object.entries(by)) {
    const a = $(`#nav a[data-v="${CSS.escape(k)}"]`);
    if (!a || solo) continue;
    const s = document.createElement("span"); s.className = "pres"; s.innerHTML = ps.map(presDot).join("");
    a.appendChild(s);
  }
  const here = solo ? [] : (by[view()] || []);
  const c = $("#prescrumb"); if (c) { c.innerHTML = here.map(presDot).join(""); c.hidden = !here.length; }
}
// The sidebar is rebuilt now and then (counts, picks): the dots go back on each time.
const buildNavPlain = buildNav;
buildNav = function () { buildNavPlain.apply(this, arguments); presRender(); };
addEventListener("hashchange", () => setTimeout(presRender, 0));
$("#whoic").innerHTML = ICON.people;
$("#whobtn").onclick = () => { if (view() !== "devices") location.hash = "#devices"; setTimeout(() => $("#lgconn")?.scrollIntoView({ behavior: "smooth", block: "start" }), 300); };
// Each button, link or switch pressed goes with the next beat (within 2 seconds), by its label and the page it was on.
function hereLabel(el) {
  const t = el.getAttribute("aria-label") || el.getAttribute("title") || (el.innerText || el.value || "").replace(/\s+/g, " ").trim();
  return t.slice(0, 120);
}
function hereNote(label) {
  if (!label) return;
  HERE.clicks.push({ t: Date.now() / 1000, label, view: location.hash.slice(1) || "brief" });
  if (HERE.clicks.length > 200) HERE.clicks.splice(0, HERE.clicks.length - 200);
  clearTimeout(HERE.soon); HERE.soon = setTimeout(hereBeat, 2000);
}
document.addEventListener("click", e => {
  const el = e.target.closest("button, a, summary, [role=button], [data-act], [data-v]");
  if (!el || el.closest("#boot") || el.matches("input")) return;
  hereNote(hereLabel(el));
}, true);
document.addEventListener("change", e => {
  const el = e.target;
  if (!el.matches("input[type=checkbox], input[type=radio], select")) return;
  const lab = el.closest("label");
  const name = el.getAttribute("aria-label") || (lab ? (el.matches("select") ? (lab.childNodes[0]?.textContent || "").trim() : hereLabel(lab)) : "") || el.name || "";
  hereNote(el.matches("select") ? `${name}: ${el.options[el.selectedIndex]?.text || el.value}` : `${name}: ${el.type === "radio" ? "picked" : el.checked ? "on" : "off"}`);
}, true);
addEventListener("hashchange", () => setTimeout(hereBeat, 0));
document.addEventListener("visibilitychange", () => { if (!document.hidden) hereBeat(); });
addEventListener("pagehide", () => { try { fetch("/api/here/bye", { method: "POST", keepalive: true, headers: { "X-Piquet": "1", "Content-Type": "application/json" }, body: JSON.stringify({ page: HERE.page }) }); } catch (_) {} });
hereBeat();
