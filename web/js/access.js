/* ================= device access ================= */
// What this device may do, as the host set it (GET /api/me, and again with every heartbeat). The menu lists
// only the pages it may open, and the buttons for what it may not do are hidden: piquet.css hides them by the
// body's no-<ability> classes. The server refuses those requests whatever the page shows.
let ACC = null;
const ACC_ABILITIES = ["work", "notes", "pull", "arrange", "dossiers", "editorial", "sources", "settings", "system", "log", "maps", "prose_edit", "prose_sign"];
const accPage = v => !ACC || ACC.owner || ACC.pages.includes(String(v || "").startsWith("mod=") ? "mod" : String(v || "").split(/[=:]/)[0]);
const accCan = a => !ACC || ACC.owner || ACC.abilities.includes(a);
// Takes this device's access; true when it changed. After the first, the menu and buttons update in place.
function accApply(a) {
  if (!a || !Array.isArray(a.pages)) return false;
  // Only /api/me says what kiosk link this is; the presence poll leaves it as it was (it once came first and the
  // kiosk's theme, map and pixel shift were never applied).
  if (a.kiosk === undefined) a = { ...a, kiosk: ACC ? ACC.kiosk : undefined };
  if (a.screen === undefined && ACC) a = { ...a, screen: ACC.screen };
  const key = JSON.stringify([a.profile, a.owner, a.pages, a.abilities, a.lock, a.kiosk || null, a.screen || null]);
  if (ACC && ACC.key === key) return false;
  const first = !ACC, sized = ACC && JSON.stringify(ACC.screen || null) !== JSON.stringify(a.screen || null);
  ACC = { ...a, key };
  for (const x of ACC_ABILITIES) document.body.classList.toggle("no-" + x, !accCan(x));
  document.body.classList.toggle("no-owner", !ACC.owner);
  document.body.classList.toggle("locked", !!ACC.lock);
  kioskApply(ACC.kiosk);
  if (ACC.lock && location.hash.slice(1) !== ACC.lock) location.replace("#" + ACC.lock);
  // Sign out sits in Settings; a device without Settings has it at the foot of the menu.
  const so = $("#sideout"); if (so) so.hidden = !!ACC.host;
  const tb = $("#sidetour"); if (tb) tb.hidden = ACC.host;
  if (!accCan("arrange") && typeof ARR !== "undefined" && ARR.on && typeof arrToggle === "function") arrToggle(false);
  // A new screen size for this device (Devices, Screens): the Display lays itself out again at once.
  if (sized && typeof loadBriefShow === "function" && location.hash.startsWith("#briefshow")) loadBriefShow();
  if (!first) { buildNav(); if (!accPage(view()) || $("#v-noaccess").classList.contains("cur")) showView(view()); }
  return true;
}
async function accLoad() { try { accApply(await api("/api/me")); } catch (_) {} }
// A page this device may not open, from a link or a typed address: one plain line in its place.
function accBlocked(v) {
  $$(".view").forEach(s => s.classList.toggle("cur", s.id === "v-noaccess"));
  $$("#nav a").forEach(a => a.classList.remove("cur"));
  const t = TITLES[v] || ["", "No access"];
  $("#crumbg").textContent = t[0]; $("#crumb").textContent = t[1]; document.title = `${t[1]} · Piquet`;
  $("#v-noaccess").innerHTML = `<div class="empty">The host hasn't given this device access to this page.</div>`;
}
$("#sideout").onclick = async () => { try { await post("/api/signout"); } catch (_) {} location.reload(); };
// First start: other devices sign in with the default key until the host sets its own. Asked each time the page opens while it is in use.
async function accDefaultAsk() {
  for (;;) {
    const ok = await confirmDo("Set your own access key", `<p>Other devices sign in with the default key, <b>lahire</b>, until you set your own.</p>
      <div class="form"><label>Key<input type="password" id="adk1" autocomplete="new-password" maxlength="200"></label>
      <label>Type it again<input type="password" id="adk2" autocomplete="new-password" maxlength="200"></label></div>`, "Set key");
    if (!ok) return;
    const a = ($("#adk1") || {}).value || "", b = ($("#adk2") || {}).value || "";
    if (a.trim().length < 4) { toast("At least 4 characters"); continue; }
    if (a !== b) { toast("The two keys differ"); continue; }
    try { await post("/api/access", { key: a }); toast("Key set"); if (ACC) ACC.default_key = false; return; } catch (e) { toast(e.message); }
  }
}

// A kiosk link's screen: its theme, and a slow shift of a few pixels every minute so a screen left on never burns in.
let KIOSK_T = 0;
function kioskApply(k) {
  document.body.classList.toggle("kiosk", !!k);
  clearInterval(KIOSK_T);
  if (!k) return;
  if (k.theme === "dark" || k.theme === "light") document.documentElement.dataset.theme = k.theme;
  // Its maps' base, as set on Devices: the plain map, or a street map's base.
  try { if (k.base && k.base !== "plain") { localStorage.setItem("piquet.mapbase", k.base); localStorage.setItem("piquet.mapstreet", "1"); } else if (k.base === "plain") localStorage.setItem("piquet.mapstreet", "0"); } catch (_) {}
  if (k.shift) { let i = 0; const path = [[0, 0], [2, 1], [3, 3], [1, 4], [-1, 3], [-2, 1]];
    // On the Display only its own screen moves: a shifted page body would take the full-screen Display with it.
    KIOSK_T = setInterval(() => { i = (i + 1) % path.length; const t = `translate(${path[i][0]}px, ${path[i][1]}px)`, d = document.querySelector("#v-briefshow.cur .dsp");
      document.body.style.transform = d ? "" : t; if (d) d.style.transform = t; }, 60000); }
}
