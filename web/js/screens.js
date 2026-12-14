/* ================= Show on a screen =================
   From any page (the host and Owners): its own kiosk link (a screen that opens this page without the key, revocable on
   Devices, Screens), the card to paste into a Home Assistant dashboard, or a device that is on now locked to it.
   Widget views and every kiosk link are on Devices, Screens; this is the short way there from the page itself. */
// The page a lock or kiosk link can name for the page on show: a theater or command opens its room, a module its page.
function scrPage(v = view()) {
  const [k, x] = v.split("=");
  if (k === "mod" && x) return "mod=" + x;
  if (k === "view" && x) return "view=" + x;
  return { theater: "war", command: "commands", cip: "overview", brief: "overview", trace: "traces", profile: "traces", fingerprints: "traces" }[k] || k;
}
// The card Home Assistant takes for a web page (its Webpage card): pasted in a dashboard's code editor.
const scrHaCard = url => `type: iframe\nurl: ${url}\naspect_ratio: 62%\n`;
function scrBtn(v) {
  const h = $(`#v-${v} .vhead`); if (!h || h.querySelector(".scrbtn") || !(typeof accCan === "function" && accCan("owner"))) return;
  h.insertAdjacentHTML("beforeend", `<button type="button" class="ghost small scrbtn" data-scr>Show on a screen</button>`);
}
document.addEventListener("click", e => { const b = e.target.closest("[data-scr]"); if (b && !ARR.on) scrOpen(); });
async function scrOpen() {
  const show = scrPage(), name = ((typeof TITLES === "object" && TITLES[view()]) || [])[1] || (document.querySelector("main .view.cur .vhead h1") || {}).textContent || show;
  const dlg = cardPop("Show on a screen", loaderHtml(), "scrpop");
  let K, C;
  try { [K, C] = await Promise.all([api("/api/kiosks"), api("/api/connections?hours=1").catch(() => null)]); }
  catch (e) { dlg.querySelector(".dlg-b").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  if (!K.pages.some(p => p.id === show) && !show.startsWith("view=")) { dlg.querySelector(".dlg-b").innerHTML = `<p class="muted">This page cannot be shown on its own screen. Devices, Screens can make a widget view of what it holds.</p>`; return; }
  const mine = K.kiosks.filter(k => k.show === show);
  const on = C ? (C.conns || []).filter(x => x.on && !x.host && !(C.devices[x.device] || {}).kiosk).filter((x, i, a) => a.findIndex(y => y.device === x.device) === i) : [];
  const kRow = k => `<div class="li scrk"><div class="row"><b>${esc(k.name)}</b><span class="small muted">${k.last ? `last on ${posted(k.last)}` : "not opened yet"}${k.embed ? " · Home Assistant" : ""}</span><span class="spacer"></span>
      <button type="button" class="small" data-scrcopy="${esc(k.url)}">Copy link</button>${k.embed ? `<button type="button" class="small" data-scrha="${esc(k.url)}">Copy Home Assistant card</button>` : ""}</div>
    <div class="small faint dvkurl">${esc(k.url)}</div></div>`;
  dlg.querySelector(".dlg-b").innerHTML = `<p class="scrwhat"><b>${esc(name)}</b></p>
    <h3>Kiosk links for this page</h3>
    ${mine.length ? `<div class="list">${mine.map(kRow).join("")}</div>` : ""}
    <div class="row scrnew"><input id="scrname" maxlength="40" placeholder="Name, such as Kitchen tablet" aria-label="Name of the screen">
      <label class="lc small"><input type="checkbox" id="scrha" checked> Shown inside Home Assistant</label><button type="button" class="primary" id="scrmake">Make kiosk link</button></div>
    <h3>Lock a device that is on now</h3>
    ${on.length ? `<div class="list">${on.map(x => { const d = C.devices[x.device] || {}; return `<div class="li row"><span class="lt"><b>${esc(d.name || x.device)}</b> <span class="small muted">${esc([d.words, x.ip].filter(Boolean).join(" · "))}${d.lock ? ` · locked to ${esc((C.pages.find(p => p.id === d.lock) || {}).name || d.lock)}` : ""}</span></span><span class="spacer"></span>
        ${d.lock === show ? `<button type="button" class="small" data-scrlock="${esc(x.device)}" data-scrv="">Unlock</button>` : `<button type="button" class="small" data-scrlock="${esc(x.device)}" data-scrv="${esc(show)}">Lock to this page</button>`}</div>`; }).join("")}</div>`
      : `<p class="small muted">No other device is on now.</p>`}
    <div class="row"><button type="button" class="ghost" id="scrall">Every screen and widget view</button></div>`;
  const B = dlg.querySelector(".dlg-b");
  B.onclick = async ev => {
    const t = ev.target.closest("button"); if (!t) return;
    const copy = async (txt, msg) => { try { await navigator.clipboard.writeText(txt); toast(msg); } catch (_) { cardPop("Copy this", `<textarea rows="6" style="width:100%" readonly>${esc(txt)}</textarea>`, "scrcopy"); } };
    try {
      if (t.dataset.scrcopy) return copy(t.dataset.scrcopy, "Link copied: open it on the screen");
      if (t.dataset.scrha) return copy(scrHaCard(t.dataset.scrha), "Card copied: paste it in Home Assistant's card code editor");
      if (t.id === "scrmake") {
        const r = await post("/api/kiosks/save", { name: $("#scrname").value, show, embed: $("#scrha").checked });
        toast("Kiosk link made"); await scrOpen();
        const k = r.kiosks.find(x => x.show === show); if (k) copy(k.url, "Kiosk link made and copied");
        return; }
      if (t.dataset.scrlock !== undefined && t.dataset.scrlock) {
        if (!await post("/api/devices/lock", { device: t.dataset.scrlock, view: t.dataset.scrv })) return;
        toast(t.dataset.scrv ? "Locked: that device shows only this page within seconds" : "Unlocked"); return scrOpen(); }
      if (t.id === "scrall") { dlg.close(); DV.tab = "screens"; try { localStorage.setItem("piquet.dvtab", "screens"); } catch (_) {} if (view() === "devices") dvTab("screens"); else location.hash = "#devices"; }
    } catch (err) { toast(err.message); }
  };
}
