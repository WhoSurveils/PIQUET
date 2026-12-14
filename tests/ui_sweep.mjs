// Headless sweep (UI rework B7): every page at 390, 768 and 1280 px; reports leftover drop-downs, sideways page
// scroll and text that runs past its card. Not run by the unit tests: it needs google-chrome and a Piquet that is
// awake (a copy of the code serving on another port with config.local.json {"port": 8799} does).
// Usage: SWEEP_TMP=/some/tmp node tests/ui_sweep.mjs <devtools port> <base url> <out.json> "#cip" "#war" ...
// DEVS='[[390,844,"iphone"],[820,1180,"ipad"],[1180,820,"ipad"]]' emulates an iPhone and an iPad (touch, iOS
// browser name) instead of the plain 390, 768 and 1280 px.
import { spawn } from "node:child_process";
import { writeFileSync, mkdtempSync } from "node:fs";
const [port, base, out, ...hashes] = process.argv.slice(2);
const prof = mkdtempSync((process.env.SWEEP_TMP || "/tmp") + "/chrome-");
const chrome = spawn("google-chrome", ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "about:blank"], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ws, id = 0; const wait = new Map();
async function connect() {
  for (let i = 0; i < 50; i++) { try { const r = await fetch(`http://127.0.0.1:${port}/json/list`); const L = await r.json(); const p = L.find(x => x.type === "page"); if (p) return p.webSocketDebuggerUrl; } catch (_) {} await sleep(200); }
  throw new Error("no chrome");
}
const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });
const MEASURE = `(() => {
  const W = innerWidth, vis = e => !!(e.offsetParent || e.getClientRects().length);
  const sels = [...document.querySelectorAll("select")].filter(s => vis(s) && !s.multiple && !s.hasAttribute("data-keep")).map(s => s.id || s.name || s.getAttribute("aria-label") || s.className || "select");
  const side = document.documentElement.scrollWidth - W;
  const cards = [...document.querySelectorAll("main .view.cur :is(.dcard, .card, .panel, .sbcard), .wpop :is(.dcard, .card, .panel)")].filter(vis);
  const spill = [];
  cards.forEach(c => {
    // Text clipped inside the card, or anything poking out past the card's right edge (a scroller is fine).
    const r = c.getBoundingClientRect();
    c.querySelectorAll("p, h1, h2, h3, h4, li, td, th, label, small, .small, .meta, a, b, span, button").forEach(e => {
      if (!vis(e) || e.closest(".tbl, .tablewrap, .depwrap, .tmsvg, svg, .mzw, .pulltable, [style*='overflow']")) return;
      const er = e.getBoundingClientRect();
      if (er.width && er.right > r.right + 2) spill.push((c.querySelector(".dhead h3, .dhead h2, h3, .lt")||c).textContent.trim().slice(0, 40) + " → " + e.tagName.toLowerCase() + ":" + e.textContent.trim().slice(0, 40));
      else if (e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflow === "hidden" && e.clientWidth) spill.push("clipped " + e.tagName.toLowerCase() + ":" + e.textContent.trim().slice(0, 50));
    });
  });
  const out = [...document.querySelectorAll("main .view.cur *")].filter(e => vis(e) && !e.closest(".tbl, .tablewrap, .depwrap, .tmsvg, svg, .mzw, .pulltable, .hotstrip, .tabstrip, .edstrip") && e.getBoundingClientRect().right > W + 2).slice(0, 5).map(e => e.tagName.toLowerCase() + "." + [...e.classList].join(".") + ":" + (e.textContent || "").trim().slice(0, 30));
  return { sels: [...new Set(sels)], side, spill: [...new Set(spill)].slice(0, 12), nspill: new Set(spill).size, out, cards: cards.length };
})()`;
(async () => {
  ws = new WebSocket(await connect());
  await new Promise(r => ws.addEventListener("open", r));
  ws.addEventListener("message", m => { const d = JSON.parse(m.data); if (d.id && wait.has(d.id)) { const w = wait.get(d.id); wait.delete(d.id); d.error ? w.rej(new Error(d.error.message)) : w.res(d.result); } });
  await send("Page.enable"); await send("Runtime.enable");
  const res = {};
  const UA = { iphone: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
    ipad: "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1" };
  const DEVS = process.env.DEVS ? JSON.parse(process.env.DEVS) : [[390, 844, ""], [768, 1024, ""], [1280, 900, ""]];
  for (const [width, height, ua] of DEVS) {
    await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: ua ? 2 : 1, mobile: !!ua || width < 800 });
    if (ua) { await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 }); await send("Emulation.setUserAgentOverride", { userAgent: UA[ua] }); }
    for (const h of hashes) {
      await send("Page.navigate", { url: base + "/" + h });
      await sleep(h === hashes[0] ? 9000 : 5500);
      try { const r = await send("Runtime.evaluate", { expression: MEASURE, returnByValue: true }); res[`${width} ${h}`] = r.result.value; }
      catch (e) { res[`${width} ${h}`] = { error: e.message }; }
      process.stderr.write(".");
    }
  }
  writeFileSync(out, JSON.stringify(res, null, 1));
  ws.close(); chrome.kill(); process.exit(0);
})().catch(e => { console.error(e); chrome.kill(); process.exit(1); });
