// The page starts once every file before this one has loaded: the profile, the flags, the first view, the
// status poll, and the tour on a first start. Before them, as they were first in the single file: the back
// button for the address the page opened at, and each page's own arrangement.
setTimeout(navBack, 0);
api("/api/pages").then(p => { ARR.pages = p || {}; arrApply(); }).catch(() => {});
starsLoad();
// The boot screen: the logo comes into focus over the page, held out of focus behind it, until Enter (or a tap).
// Shown once a session: a reload or a page that opens the app again (an iPhone can reload it) goes straight in.
const BOOTED = new Promise(done => {
  const b = $("#boot"), app = document.querySelector(".app");
  if (matchMedia("(hover: none) and (pointer: coarse)").matches) $("#bootgo").textContent = "Tap to enter";
  // Just signed in on the boot screen's key field: that was the boot screen, so it is not shown twice.
  let signedIn = false; try { signedIn = sessionStorage.getItem("pqin") === "1"; sessionStorage.removeItem("pqin"); } catch (_) {}
  let seen = false; try { seen = sessionStorage.getItem("pqboot") === "1"; sessionStorage.setItem("pqboot", "1"); } catch (_) {}
  // A kiosk link's screen goes straight in, every time.
  let kiosk = false; try { kiosk = !!localStorage.getItem("pqkiosk"); } catch (_) {}
  if (signedIn || seen || kiosk) { b.remove(); done(); return; }
  app.inert = true;
  let gone = false;
  const go = e => { if (e) e.preventDefault(); if (gone) return; gone = true; document.removeEventListener("keydown", key, true);
    app.inert = false; b.classList.add("out"); setTimeout(() => b.remove(), 650); done(); };
  const key = e => { if (e.key === "Enter" || e.key === " " || e.key === "Escape") { e.preventDefault(); e.stopPropagation(); go(); } };
  document.addEventListener("keydown", key, true);
  b.addEventListener("pointerup", go); b.addEventListener("touchend", go); b.addEventListener("click", go);
  try { b.focus({ preventScroll: true }); } catch (_) {}
});
(async () => {
  await accLoad();
  try { await loadProfile(); } catch (_) { buildNav(); }
  try { FLAGS = await api("/api/flags"); } catch (_) {}
  try { DISP = await api("/api/display"); } catch (_) {}
  marksApply();
  // Guest access: a device let in with a start page opens there when no page was asked for.
  if (ACC && ACC.start && !location.hash.slice(1)) location.replace("#" + ACC.start);
  await route(); poll(); if (DP_FRAME) return;      // a preview on the Display tab: the slides only
  if (!slpAfterReload() && typeof tbStart === "function") tbStart();
  // A joined device's first sign-in opens its own tour, once (the host remembers). The host computer gets the setup
  // while it is not done (its own step sets the access key), else the default-key ask, then What's new once.
  try {
    if (ACC && !ACC.host) { if (!ACC.toured) { await BOOTED; openTour(true); } }
    else { const st = await api("/api/status");
      if (st.welcome || st.setup) { await BOOTED; openTour(); }
      else { if (ACC && ACC.host && ACC.default_key) { await BOOTED; await accDefaultAsk(); }
        if (st.learn_new) { await BOOTED; openTour(false, { learn: true }); } } }
  } catch (_) {}
})();
