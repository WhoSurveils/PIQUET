// Page speed sweep: opens Piquet once, then goes to each page by its link the way a tap in the menu does, and times
// it until the page's loader is done (LOAD.page false) and the network is quiet. Lists each page's requests, slowest
// first. Not run by the unit tests: it needs google-chrome and a Piquet that is awake.
// Usage: SWEEP_TMP=/some/tmp node tests/speed_sweep.mjs <devtools port> <base url> <out.json> "#overview" "#war" ...
// WIDTH=390 emulates a phone (touch, iOS browser name); CPU=4 slows the page's processor that many times.
import { spawn } from "node:child_process";
import { writeFileSync, mkdtempSync } from "node:fs";
const [port, base, out, ...hashes] = process.argv.slice(2);
const prof = mkdtempSync((process.env.SWEEP_TMP || "/tmp") + "/chrome-");
const chrome = spawn("google-chrome", ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "about:blank"], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ws, id = 0; const wait = new Map(), reqs = new Map();
async function connect() {
  for (let i = 0; i < 50; i++) { try { const r = await fetch(`http://127.0.0.1:${port}/json/list`); const L = await r.json(); const p = L.find(x => x.type === "page"); if (p) return p.webSocketDebuggerUrl; } catch (_) {} await sleep(200); }
  throw new Error("no chrome");
}
const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async e => (await send("Runtime.evaluate", { expression: e, returnByValue: true })).result.value;
let inflight = 0, lastNet = 0;
async function settle(t0, cap = 60000) {
  // Done: the loader says the page is in, and nothing has been asked of the server for 600 ms.
  let seenBusy = false;
  while (performance.now() - t0 < cap) {
    await sleep(50);
    const busy = await ev("typeof LOAD === 'object' ? LOAD.page : true").catch(() => true);
    if (busy) seenBusy = true;
    if (!busy && inflight <= 0 && performance.now() - lastNet > 600 && (seenBusy || performance.now() - t0 > 800)) return performance.now() - t0 - 600;
  }
  return -1;
}
(async () => {
  ws = new WebSocket(await connect());
  await new Promise(r => ws.addEventListener("open", r));
  ws.addEventListener("message", m => {
    const d = JSON.parse(m.data);
    if (d.id && wait.has(d.id)) { const w = wait.get(d.id); wait.delete(d.id); d.error ? w.rej(new Error(d.error.message)) : w.res(d.result); return; }
    const p = d.params || {};
    if (d.method === "Network.requestWillBeSent") { if (/\/api\//.test(p.request.url) && /\/api\/(status|here|activity)\b/.test(p.request.url)) return; reqs.set(p.requestId, { url: p.request.url.replace(base, ""), t0: p.timestamp }); inflight++; lastNet = performance.now(); }
    if (d.method === "Network.loadingFinished" || d.method === "Network.loadingFailed") { const r = reqs.get(p.requestId); if (r && r.ms == null) { r.ms = Math.round((p.timestamp - r.t0) * 1000); r.kb = Math.round((p.encodedDataLength || 0) / 1024); r.fail = d.method === "Network.loadingFailed"; inflight--; lastNet = performance.now(); } }
  });
  await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable"); await send("Page.addScriptToEvaluateOnNewDocument", { source: "try{sessionStorage.setItem(\"pqboot\",\"1\")}catch(_){}" }); await send("Network.setCacheDisabled", { cacheDisabled: false });
  const width = +(process.env.WIDTH || 1280);
  await send("Emulation.setDeviceMetricsOverride", { width, height: width < 800 ? 844 : 900, deviceScaleFactor: width < 800 ? 2 : 1, mobile: width < 800 });
  if (width < 800) { await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 }); await send("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1" }); }
  if (process.env.CPU) await send("Emulation.setCPUThrottlingRate", { rate: +process.env.CPU });
  const res = {};
  // The first open: the whole app from nothing.
  reqs.clear(); let t0 = performance.now();
  await send("Page.navigate", { url: base + "/" + hashes[0] });
  res["boot " + hashes[0]] = { ms: Math.round(await settle(t0, 90000)), reqs: [...reqs.values()].sort((a, b) => (b.ms || 0) - (a.ms || 0)).slice(0, 12) };
  process.stderr.write("boot ");
  for (const h of hashes) {
    for (const pass of ["first", "again"]) {
      await ev(`location.hash = "#__blank__"`).catch(() => {}); await sleep(400);
      reqs.clear(); t0 = performance.now();
      await ev(`location.hash = ${JSON.stringify(h)}`);
      const ms = Math.round(await settle(t0));
      const R = [...reqs.values()].filter(r => !/^\/(flags|fonts|vendor)\//.test(r.url));
      const longTasks = await ev("document.querySelectorAll('main .view.cur *').length").catch(() => 0);
      res[`${pass} ${h}`] = { ms, n: R.length, kb: R.reduce((s, r) => s + (r.kb || 0), 0), nodes: longTasks, reqs: R.sort((a, b) => (b.ms || 0) - (a.ms || 0)).slice(0, 8) };
      process.stderr.write(`${h}:${ms} `);
    }
  }
  writeFileSync(out, JSON.stringify(res, null, 1));
  ws.close(); chrome.kill(); process.exit(0);
})().catch(e => { console.error(e); chrome.kill(); process.exit(1); });
