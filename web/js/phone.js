/* Phones only: html.phone is set by theme.js before the page draws, for a phone and never for a tablet or
   a computer, which keep their own layout.
   - Upright only: the app asks the browser to hold portrait (an installed app on Android can), and turned sideways
     the screen is covered until the phone is upright again.
   - The top bar is one slim row: the menu, the tray, the logo in the middle (it opens Live activity and turns while
     anything runs), search and the clock.
   - No ⋯ menus: the top bar's other buttons (Refresh, Reports, Arrange, Live activity, the theme, devices on now,
     force quit, power) sit in a slim bar along the foot, each with its name, and a page head's buttons sit in one row
     under its tabs (fit.js vheadTidy), every one on show. */
const IS_PHONE = document.documentElement.classList.contains("phone");
function phLand() {
  const t = screen.orientation && screen.orientation.type;
  const land = t ? t.startsWith("landscape") : Math.abs(window.orientation || 0) === 90;
  document.documentElement.classList.toggle("phland", land);
}
if (IS_PHONE) {
  phLand();
  if (screen.orientation && screen.orientation.addEventListener) screen.orientation.addEventListener("change", phLand); else addEventListener("orientationchange", phLand);
  addEventListener("resize", phLand);
  try { const p = screen.orientation && screen.orientation.lock && screen.orientation.lock("portrait"); if (p && p.catch) p.catch(() => {}); } catch (_) {}
  const rot = document.createElement("div"); rot.className = "phrot"; rot.setAttribute("role", "alert");
  rot.innerHTML = `<img src="/loader-still.png" alt=""><b>Turn your phone upright</b>`;
  document.body.appendChild(rot);
  // The foot bar: the top bar's buttons moved, not copied, so they work as before.
  const bar = document.createElement("nav"); bar.className = "phbar"; bar.id = "phbar"; bar.setAttribute("aria-label", "Controls");
  const parts = [[$("#updbtn") && $("#updbtn").parentElement, "Refresh"], [$("#repbtn"), "Reports"], [$("#arrbtn"), "Arrange"], [$("#stbtn"), "Activity"],
    [$("#modebtn"), "Theme"], [$("#whobtn"), "Devices"], [$("#killbtn"), "Quit"], [$("#powbtn") && $("#powbtn").parentElement, "Power"]];
  parts.forEach(([el, l]) => { if (!el) return; const b = el.matches("button") ? el : el.querySelector(":scope > button"); if (b) b.dataset.phl = l; bar.appendChild(el); });
  document.body.appendChild(bar);
  // The logo in the middle stays on show: still while nothing runs, turning while something does.
  const bi = $("#busyic"); if (bi) { bi.classList.add("phlogo"); if (!bi.title) { bi.title = "Live activity"; bi.setAttribute("aria-label", "Live activity"); } }
}
// The logo's picture for what is running (controls.js busyShow).
function phLogo(busy) {
  const bi = $("#busyic"), im = bi && bi.querySelector("img"); if (!IS_PHONE || !im) return;
  bi.hidden = false;
  const src = busy ? "/loader.webp" : "/loader-still.png"; if (im.getAttribute("src") !== src) im.setAttribute("src", src);
  if (!busy) { bi.title = "Live activity"; bi.setAttribute("aria-label", "Live activity"); }
}
if (IS_PHONE) phLogo(false);
