// The setup's pictures and videos: opens a Piquet that is awake (a demo copy, never one with your own topics) in
// headless Chrome, takes a screenshot of each Learn page and records the short videos, into web/tour/.
// Not run by the unit tests: it needs google-chrome, ffmpeg and a Piquet. Run it again after the pages change.
// Usage: node tests/capture_tour.mjs <devtools port> <base url> <out dir> [names...]
import { spawn, spawnSync } from "node:child_process";
import { writeFileSync, mkdtempSync, mkdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import { hostname } from "node:os";
const [port, base, out, ...only] = process.argv.slice(2);
const tmp = mkdtempSync((process.env.CAPTURE_TMP || "/tmp") + "/capture-");
const chrome = spawn("google-chrome", ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${tmp}/prof`, "--no-first-run",
  "--no-default-browser-check", "--hide-scrollbars", "--force-color-profile=srgb", "about:blank"], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ws, id = 0; const wait = new Map(), frames = [];
async function connect() {
  for (let i = 0; i < 50; i++) { try { const L = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); const p = L.find(x => x.type === "page"); if (p) return p.webSocketDebuggerUrl; } catch (_) {} await sleep(200); }
  throw new Error("no chrome");
}
const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async e => (await send("Runtime.evaluate", { expression: e, returnByValue: true, awaitPromise: true })).result.value;
async function settle(cap = 30000) {
  const t0 = Date.now();
  while (Date.now() - t0 < cap) { await sleep(150); if (!await ev("typeof LOAD === 'object' ? LOAD.page : true").catch(() => true)) break; }
  await sleep(1500);   // maps and charts draw after the page is in
}
// Private bits never go in a picture: topics, keys, addresses and device names are blurred.
const HIDE = `.keyline code, [data-ccopy], .qrbox, input[type=password], .devname, .devaddr, .conaddr, .mac { filter: blur(7px) !important; }
  .toast, #jobbar, #standbypill, #standbybar, .dsmoved { display: none !important; }`;
// Addresses and this machine's name are replaced in the page's text before each picture and while recording.
const SCRUB = `(() => { const ip = /\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b/g, topic = /\\bwatch(req)?-[A-Za-z0-9_-]{4,}/g, me = new RegExp(${JSON.stringify(process.env.CAPTURE_SCRUB || hostname())}, "gi");
  const fix = root => { const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
    while ((n = w.nextNode())) { const t = n.nodeValue.replace(ip, x => x.startsWith("127.") ? x : "192.168.1.20").replace(topic, "watch-••••••••").replace(me, "piquet"); if (t !== n.nodeValue) n.nodeValue = t; } };
  fix(document.body); if (!window.__scrub) { window.__scrub = new MutationObserver(() => fix(document.body)); window.__scrub.observe(document.body, { childList: true, subtree: true, characterData: true }); } })()`;
const go = async hash => { await ev(`location.hash = ${JSON.stringify(hash)}`); await settle(); await ev(`document.querySelectorAll("dialog[open]").forEach(d => d.close())`).catch(() => {}); };
async function shot(name) {
  await ev(SCRUB);
  const r = await send("Page.captureScreenshot", { format: "webp", quality: 78 });
  writeFileSync(join(out, name + ".webp"), Buffer.from(r.data, "base64"));
  process.stderr.write(name + " ");
}
// A video: the screencast's frames, each held until the next, made into a WebM with ffmpeg, its captions beside it.
async function video(name, cues, steps) {
  frames.length = 0;
  await send("Page.startScreencast", { format: "jpeg", quality: 80, maxWidth: 1280, maxHeight: 800, everyNthFrame: 1 });
  const t0 = Date.now(), at = [];
  for (const [text, fn, hold] of steps) { at.push([(Date.now() - t0) / 1000, text]); await fn(); await sleep(hold || 2500); }
  await send("Page.stopScreencast");
  const end = (Date.now() - t0) / 1000, dir = join(tmp, name); mkdirSync(dir, { recursive: true });
  const list = frames.map((f, k) => { const file = join(dir, `${String(k).padStart(5, "0")}.jpg`); writeFileSync(file, Buffer.from(f.data, "base64")); return [file, f.t]; });
  const lines = list.map(([file, t], k) => `file '${file}'\nduration ${Math.max(0.04, ((list[k + 1] || [0, t0 / 1000 + end])[1] - t)).toFixed(3)}`);
  writeFileSync(join(dir, "list.txt"), lines.join("\n") + `\nfile '${list[list.length - 1][0]}'\n`);
  const r = spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", join(dir, "list.txt"), "-vf", "fps=12,scale=1280:-2",
    "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "40", "-row-mt", "1", "-an", join(out, name + ".webm")]);
  if (r.status) throw new Error(String(r.stderr));
  writeFileSync(join(out, name + ".webp"), Buffer.from(frames[Math.floor(frames.length / 3)].data, "base64"));   // the poster, re-encoded below
  spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-i", list[Math.floor(list.length / 3)][0], "-quality", "78", join(out, name + ".webp")]);
  const ts = s => new Date(s * 1000).toISOString().slice(11, 23);
  writeFileSync(join(out, name + ".vtt"), "WEBVTT\n\n" + at.map(([s, text], k) => `${ts(s)} --> ${ts(k + 1 < at.length ? at[k + 1][0] : end)}\n${text}`).join("\n\n") + "\n");
  rmSync(dir, { recursive: true, force: true });
  process.stderr.write(name + ".webm ");
}
const SHOTS = { screen: "#overview", hub: "#cip=board", warroom: "#war", commands: "#commands", handoffs: "#handoffs", traces: "#traces", politics: "#mod=politics",
  wire: "#wire", sources: "#sources", dossiers: "#dossiers", editorial: "#pubs", prose: "#library", devices: "#devices", tests: "#tests", settings: "#settings" };
const click = sel => ev(`(() => { const x = document.querySelector(${JSON.stringify(sel)}); if (x) x.click(); return !!x; })()`);
const scroll = (sel, y) => ev(`(() => { const x = document.querySelector(${JSON.stringify(sel)}) || document.scrollingElement; x.scrollBy({ top: ${y}, behavior: "smooth" }); })()`);
const VIDEOS = {
  "getting-around": [
    ["The menu on the left opens every page.", () => go("#overview"), 3000],
    ["The HUB: the brief and the common picture.", () => scroll(".view.cur .vbody, main", 500), 2500],
    ["The War Room: every tracked conflict.", () => go("#war"), 3000],
    ["Commands: the world as the U.S. military divides it.", () => go("#commands"), 3000],
    ["Sources: every site Piquet reads and how it is doing.", () => go("#sources"), 3000],
    ["Settings: one console for the whole machine.", () => go("#settings"), 3000]],
  dossier: [
    ["Dossiers: what Piquet sends to each phone.", () => go("#dossiers"), 3000],
    ["Each dossier's cards: Subscribe, Content, Focus, Filter, Push and more.", () => scroll(".view.cur .vbody, main", 600), 3000],
    ["The dossier tutorial walks through making one. Nothing is made until Create.", () => ev("typeof dossierTutorial === 'function' && dossierTutorial()"), 3500],
    ["Pick what it carries.", () => click("#dgnext"), 3500],
    ["How each push reads, and whether the full brief comes attached.", async () => { await click("#dgnext"); await click("#dgnext"); await click("#dgnext"); }, 3500],
    ["Sealing encrypts every push, so only your cipher can read it.", () => click("#dgnext"), 3500],
    ["", () => ev(`$("#dgdlg").close()`), 800]],
  prose: [
    ["PROSE: Piquet's reference book, drawn from the figures it holds.", () => go("#library"), 3500],
    ["The Dashboard: the issue, its PIQB score and what holds it.", () => scroll(".view.cur .vbody, main", 500), 3000],
    ["Every page lists its figures and links their sources.", () => scroll(".view.cur .vbody, main", 700), 3000],
    ["Unsigned issues carry PIQUET DRAFT. Only an editor's signature verifies one.", () => scroll(".view.cur .vbody, main", 700), 3000]],
  editorial: [
    ["Editorial lays your briefs out as a publication.", () => go("#pubs"), 3500],
    ["Stories fill its slots as briefs come in.", () => scroll(".view.cur .vbody, main", 500), 3000],
    ["Maps: draw maps of your own.", () => go("#maps"), 3500],
    ["Graphics: infographics in Piquet's own style.", () => go("#graphics"), 3500]],
};
(async () => {
  mkdirSync(out, { recursive: true });
  ws = new WebSocket(await connect());
  await new Promise(r => ws.addEventListener("open", r));
  ws.addEventListener("message", m => {
    const d = JSON.parse(m.data);
    if (d.id && wait.has(d.id)) { const w = wait.get(d.id); wait.delete(d.id); d.error ? w.rej(new Error(d.error.message)) : w.res(d.result); return; }
    if (d.method === "Page.screencastFrame") { frames.push({ data: d.params.data, t: d.params.metadata.timestamp }); send("Page.screencastFrameAck", { sessionId: d.params.sessionId }).catch(() => {}); }
  });
  await send("Page.enable"); await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await send("Page.addScriptToEvaluateOnNewDocument", { source: `try{sessionStorage.setItem("pqboot","1");localStorage.setItem("piquet-theme",JSON.stringify({name:"dispatch",mode:"dark"}))}catch(_){}
    addEventListener("DOMContentLoaded", () => { const s = document.createElement("style"); s.textContent = ${JSON.stringify(HIDE)}; document.head.appendChild(s); try { ${SCRUB} } catch (_) {} });` });
  await send("Page.navigate", { url: base + "/#overview" });
  await sleep(4000); await settle(60000);
  for (const [name, hash] of Object.entries(SHOTS)) if (!only.length || only.includes(name)) { await go(hash); await shot(name); }
  for (const [name, steps] of Object.entries(VIDEOS)) if (!only.length || only.includes(name)) await video(name, null, steps);
  process.stderr.write("\n");
  chrome.kill(); rmSync(tmp, { recursive: true, force: true }); process.exit(0);
})().catch(e => { console.error(e); chrome.kill(); process.exit(1); });
