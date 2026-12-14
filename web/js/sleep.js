/* ================= The sleep screen =================
   After the minutes set in Settings, Display without a touch, a key, the mouse or a scroll, Piquet goes to sleep:
   the tap-to-enter screen comes over the page, which is blurred so nothing on it can be read, and background work
   carries on. A tap (or Enter) wakes it; with "Needs the access key to wake" (on unless turned off) the key is asked
   first. Waking after 30 minutes or more asleep opens the Turnover Brief (turnover.js) from when it went to sleep.
   A kiosk view never sleeps. */
const SLP = { asleep: false, last: Date.now(), at: 0 };
const slpKiosk = () => { try { return !!localStorage.getItem("pqkiosk"); } catch (_) { return false; } };
const slpOn = () => DISP && DISP.sleep && DISP.sleep.on && !slpKiosk() && !DP_FRAME;
const slpTouch = () => { if (!SLP.asleep) SLP.last = Date.now(); };
["pointerdown", "pointermove", "keydown", "wheel", "touchstart", "scroll"].forEach(ev => addEventListener(ev, slpTouch, { passive: true, capture: true }));
setInterval(() => {
  if (SLP.asleep || !slpOn() || document.getElementById("boot")) return;
  if (Date.now() - SLP.last > (DISP.sleep.mins || 15) * 60000) slpSleep();
}, 10000);

// locked: the server says this device is already asleep (the page was reloaded while locked), with when it slept.
async function slpSleep(locked) {
  if (SLP.asleep) return;
  SLP.asleep = true; SLP.at = typeof locked === "number" ? locked : Date.now() / 1000;
  SLP.reload = !!locked;
  if (locked) { const b = document.getElementById("boot"); if (b) b.remove(); }
  else {
    try { const r = await post("/api/sleep", {}); if (r && r.at) SLP.at = r.at; } catch (_) {}
  }
  const app = document.querySelector(".app"); if (app) app.inert = true;
  const touch = matchMedia("(hover: none) and (pointer: coarse)").matches;
  const el = document.createElement("div");
  el.className = "boot sleepscr"; el.id = "sleepscr"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", "Piquet is asleep");
  el.innerHTML = `<img src="/boot-still.webp" alt="Piquet"><b id="slpgo">${touch ? "Tap to enter" : "Press Enter"}</b>
    <form class="slpkey" id="slpkey" hidden><input type="password" id="slpk" autocomplete="current-password" placeholder="Access key" aria-label="Access key"><button type="submit" class="primary">Wake</button><p class="slpmsg" id="slpmsg"></p></form>`;
  document.body.appendChild(el);
  const ask = () => { const f = el.querySelector("#slpkey"); if (!f.hidden) return; el.querySelector("#slpgo").hidden = true; f.hidden = false; setTimeout(() => el.querySelector("#slpk").focus(), 30); };
  const go = async e => {
    if (e && e.target.closest && e.target.closest("#slpkey")) return;
    if (e) e.preventDefault();
    if (DISP.sleep.key) { ask(); return; }
    await slpWake("");
  };
  el.addEventListener("click", go);
  el.querySelector("#slpkey").addEventListener("submit", async e => { e.preventDefault(); await slpWake(el.querySelector("#slpk").value); });
  SLP.key = e => { if (!SLP.asleep) return; if ((e.key === "Enter" || e.key === " ") && !(e.target && e.target.id === "slpk")) { e.preventDefault(); go(); } };
  document.addEventListener("keydown", SLP.key, true);
}
async function slpWake(key) {
  const el = document.getElementById("sleepscr"), msg = el && el.querySelector("#slpmsg");
  let r; try { r = await post("/api/wake", { key }); }
  catch (e) { if (msg) { msg.textContent = e.message; const k = el.querySelector("#slpk"); if (k) k.select(); } if (el && el.querySelector("#slpkey").hidden && DISP.sleep.key) { el.querySelector("#slpgo").hidden = true; el.querySelector("#slpkey").hidden = false; } return; }
  document.removeEventListener("keydown", SLP.key, true);
  const app = document.querySelector(".app"); if (app) app.inert = false;
  if (el) { el.classList.add("out"); setTimeout(() => el.remove(), 650); }
  SLP.asleep = false; SLP.last = Date.now();
  // Woken from a lock found on loading: the page could not load behind it, so it loads now and opens the Turnover Brief.
  if (SLP.reload) { try { sessionStorage.setItem("pqwake", String(r.since || SLP.at)); sessionStorage.setItem("pqboot", "1"); } catch (_) {} location.reload(); return; }
  tbAfterSleep(r.since || SLP.at);
}
function slpAfterReload() {
  let since = 0; try { since = +sessionStorage.getItem("pqwake") || 0; sessionStorage.removeItem("pqwake"); } catch (_) {}
  if (since) tbAfterSleep(since);
  return !!since;
}
// Asleep 30 minutes or more: the Turnover Brief from when the screen went to sleep; a shorter
// sleep opens nothing, though one left unfinished still opens.
function tbAfterSleep(since) {
  if (typeof tbOpen !== "function") return;
  if (Date.now() / 1000 - since >= 30 * 60) tbOpen(since);
  else tbStart();
}
// Settings, Display: the sleep screen on or off, after how long, and whether waking needs the key.
function dispSleep() {
  const s = DISP.sleep || {};
  return `<h4 style="margin:16px 0 6px">Sleep screen</h4><div class="checks">
    <label><input type="checkbox" id="dslon"${s.on ? " checked" : ""}><span>Sleep when nothing is touched<small>The tap-to-enter screen comes over the page; background work carries on. A kiosk view never sleeps.</small></span></label>
    <label><input type="checkbox" id="dslkey"${s.key ? " checked" : ""}><span>Needs the access key to wake</span></label></div>
    <div class="form"><label>Sleep after <span class="row small"><input type="number" id="dslmin" min="1" max="240" value="${s.mins || 15}" style="width:90px"> minutes</span></label></div>`;
}
document.addEventListener("change", e => {
  const id = e.target.id; if (!["dslon", "dslkey", "dslmin"].includes(id) || typeof dispSave !== "function") return;
  dispSave({ sleep: { on: $("#dslon").checked, key: $("#dslkey").checked, mins: +$("#dslmin").value || 15 } });
});
