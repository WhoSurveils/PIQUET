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
const HIDE = `.keyline code, [data-ccopy], #v-devices .note pre, .qrbox, input[type=password], .devname, .devaddr, .conaddr, .mac { filter: blur(7px) !important; }
  .toast, #jobbar, #standbypill, #standbybar, .dsmoved { display: none !important; }`;
// Addresses and this machine's name are replaced in the page's text before each picture and while recording.
const SCRUB = `(() => { const ip = /\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b/g, topic = /\\bwatch(req)?-[A-Za-z0-9_-]{4,}/g, me = new RegExp(${JSON.stringify(process.env.CAPTURE_SCRUB || hostname())}, "gi"),
    dir = /\\/(?:tmp|home|Users)\\/[^\\s'"]*?\\/demo\\b|\\/(?:home|Users)\\/[^\\/\\s'"]+/g;
  const fix = root => { const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
    while ((n = w.nextNode())) { const t = n.nodeValue.replace(ip, x => x.startsWith("127.") ? x : "192.168.1.20").replace(topic, "watch-••••••••").replace(me, "piquet").replace(dir, x => x.endsWith("/demo") ? "/home/piquet/PIQUET" : "/home/piquet"); if (t !== n.nodeValue) n.nodeValue = t; } };
  fix(document.body); if (!window.__scrub) { window.__scrub = new MutationObserver(() => fix(document.body)); window.__scrub.observe(document.body, { childList: true, subtree: true, characterData: true }); } })()`;
const go = async hash => { await ev(`location.hash = ${JSON.stringify(hash)}`); await settle(); await ev(`document.querySelectorAll("dialog[open]").forEach(d => d.close())`).catch(() => {}); };
async function shot(name) {
  await ev(SCRUB);
  const r = await send("Page.captureScreenshot", { format: "webp", quality: 78 });
  writeFileSync(join(out, name + ".webp"), Buffer.from(r.data, "base64"));
  process.stderr.write(name + " ");
}
// A video: the screencast's frames, each held until the next, made into a WebM with ffmpeg, its captions beside it.
async function video(name, opts, steps) {
  for (let n = 0; n < 5 && await ev("typeof LOAD").catch(() => "undefined") === "undefined"; n++) {   // an error page in place of Piquet: load it again
    await send("Page.navigate", { url: base + "/#overview" }); await sleep(5000); await settle(60000); }
  await go("#overview"); await sleep(2500); await esc_().catch(() => {});   // no popup left over from the last one
  await ev(`try { if (typeof SB !== "undefined" && !SB.col.R) { SB.col.R = true; sbStore(); sbDraw(); } } catch (_) {}`).catch(() => {});   // nor the right bar
  frames.length = 0;
  await send("Page.startScreencast", { format: "jpeg", quality: 80, maxWidth: 1280, maxHeight: 800, everyNthFrame: 1 });
  const t0 = Date.now(), at = [];
  for (const [text, fn, hold] of steps) { at.push([(Date.now() - t0) / 1000, text]); try { await fn(); } catch (e) { await lost(name, text, e); } await sleep(hold || 2500); }
  await ev(`document.getElementById("pqcur")?.remove()`).catch(() => {});
  await send("Page.stopScreencast");
  const real = (Date.now() - t0) / 1000, k = opts && opts.fit ? Math.min(1, opts.fit / real) : 1, end = real * k, dir = join(tmp, name); mkdirSync(dir, { recursive: true });
  const list = frames.map((f, k) => { const file = join(dir, `${String(k).padStart(5, "0")}.jpg`); writeFileSync(file, Buffer.from(f.data, "base64")); return [file, f.t]; });
  const lines = list.map(([file, t], j) => `file '${file}'\nduration ${Math.max(0.04, ((list[j + 1] || [0, t0 / 1000 + real])[1] - t)).toFixed(3)}`);
  writeFileSync(join(dir, "list.txt"), lines.join("\n") + `\nfile '${list[list.length - 1][0]}'\n`);
  const r = spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", join(dir, "list.txt"), "-vf", `setpts=${k.toFixed(4)}*PTS,fps=${k < 1 ? 24 : 12},scale=1280:-2`,
    "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "40", "-row-mt", "1", "-an", join(out, name + ".webm")]);
  if (r.status) throw new Error(String(r.stderr));
  writeFileSync(join(out, name + ".webp"), Buffer.from(frames[Math.floor(frames.length / 3)].data, "base64"));   // the poster, re-encoded below
  spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-i", list[Math.floor(list.length / 3)][0], "-quality", "78", join(out, name + ".webp")]);
  const ts = s => new Date(s * 1000).toISOString().slice(11, 23);
  writeFileSync(join(out, name + ".vtt"), "WEBVTT\n\n" + at.filter(([, text]) => text).map(([s, text], j, A) => `${ts(s * k)} --> ${ts(j + 1 < A.length ? A[j + 1][0] * k : end)}\n${text}`).join("\n\n") + "\n");
  rmSync(dir, { recursive: true, force: true });
  process.stderr.write(name + ".webm ");
}
const SHOTS = { screen: "#overview", hub: "#cip=board", warroom: "#war", commands: "#commands", handoffs: "#handoffs", traces: "#traces", politics: "#mod=politics",
  wire: "#wire", sources: "#sources", dossiers: "#dossiers", editorial: "#pubs", prose: "#library", devices: "#devices", tests: "#tests", settings: "#settings" };
const click = sel => ev(`(() => { const x = document.querySelector(${JSON.stringify(sel)}); if (x) x.click(); return !!x; })()`);
const scroll = (sel, y) => ev(`(() => { const x = document.querySelector(${JSON.stringify(sel)}) || document.scrollingElement; x.scrollBy({ top: ${y}, behavior: "smooth" }); })()`);
// A tutorial's hand: a pointer that moves to what it presses, a ring where it clicks, and typing a key at a time.
// A target is a CSS selector, or "text:Label" (a visible button, tab, link or label whose own text is or starts with
// Label), either one optionally "in:SCOPE|" first to look only inside SCOPE.
const FIND = `(q => { let scope = document; const m = q.match(/^in:([^|]+)\\|(.*)$/); if (m) { scope = [...document.querySelectorAll(m[1])].find(x => x.getClientRects().length) || document; q = m[2]; }
  const vis = x => x && x.getClientRects().length && getComputedStyle(x).visibility !== "hidden";
  let el = null;
  if (q.startsWith("text:")) { const t = q.slice(5).toLowerCase();
    const all = [...scope.querySelectorAll("button, a, [role=tab], summary, label, .chip, .tab, [data-cgo], [data-stmode], [tabindex]")].filter(vis);
    const own = x => (x.textContent || x.getAttribute("aria-label") || x.title || "").trim().replace(/\\s+/g, " ").toLowerCase();
    el = all.find(x => own(x) === t) || all.find(x => own(x).startsWith(t)); }
  else el = [...scope.querySelectorAll(q)].find(vis) || null;
  if (!el) return null;
  el.scrollIntoView({ block: "nearest", inline: "nearest" });
  const r = el.getBoundingClientRect(); return { x: Math.round(r.left + Math.min(r.width / 2, 60)), y: Math.round(r.top + r.height / 2), w: r.width, h: r.height, l: r.left, t: r.top };
})`;
const CURSOR = `(() => { if (document.getElementById("pqcur")) return; const c = document.createElement("div"); c.id = "pqcur";
  c.style.cssText = "position:fixed;left:640px;top:400px;width:22px;height:22px;z-index:2147483647;pointer-events:none;transition:left .55s ease,top .55s ease";
  c.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24"><path d="M4 2l15 10-7 1.5 4 7-3 1.5-4-7L4 20z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  document.body.appendChild(c); })()`;
// "A || B" tries A, then B.
// A page that is still loading gets up to ten seconds for the target to show.
const where = async q => { for (const t0 = Date.now(); Date.now() - t0 < 10000; await sleep(250))
  for (const one of q.split(" || ")) { const p = await ev(`${FIND}(${JSON.stringify(one)})`).catch(() => null); if (p) return p; }
  throw new Error("not found: " + q); };
const point = async (x, y) => { await ev(CURSOR); await ev(`(() => { const c = document.getElementById("pqcur"); c.style.left = "${x - 3}px"; c.style.top = "${y - 2}px"; })()`); await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y }); await sleep(650); };
const ring = (x, y) => ev(`(() => { const r = document.createElement("div"); r.style.cssText = "position:fixed;left:${x - 18}px;top:${y - 18}px;width:36px;height:36px;border-radius:50%;border:3px solid #ffcc33;z-index:2147483646;pointer-events:none;transition:transform .5s,opacity .5s";
  document.body.appendChild(r); requestAnimationFrame(() => { r.style.transform = "scale(1.6)"; r.style.opacity = "0"; }); setTimeout(() => r.remove(), 600); })()`);
async function press(x, y, count = 1) {
  await point(x, y); await ring(x, y);
  for (let n = 1; n <= count; n++) { await send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: n }); await send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: n }); }
  await sleep(300);
}
const tap = async (q, count) => { const p = await where(q); await press(p.x, p.y, count); };
// A point inside a target, as fractions of its width and height (a map, a page).
const tapIn = async (q, fx, fy, count) => { const p = await where(q); await press(Math.round(p.l + p.w * fx), Math.round(p.t + p.h * fy), count); };
async function typeIn(q, text) { await tap(q); for (const ch of text) { await send("Input.insertText", { text: ch }); await sleep(55); } }
async function drag(q, dx, dy) { const p = await where(q); await point(p.x, p.y); await send("Input.dispatchMouseEvent", { type: "mousePressed", x: p.x, y: p.y, button: "left", clickCount: 1 });
  for (let i = 1; i <= 14; i++) { const x = Math.round(p.x + dx * i / 14), y = Math.round(p.y + dy * i / 14); await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y, button: "left", buttons: 1 }); await ev(`(() => { const c = document.getElementById("pqcur"); if (c) { c.style.transition = "none"; c.style.left = "${x - 3}px"; c.style.top = "${y - 2}px"; } })()`); await sleep(45); }
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: p.x + dx, y: p.y + dy, button: "left", clickCount: 1 }); await ev(`document.getElementById("pqcur").style.transition = "left .55s ease,top .55s ease"`); }
// A drag from a point inside a target (fractions of its size), by dx, dy.
async function dragAt(q, fx, fy, dx, dy) { const p = await where(q), x = Math.round(p.l + p.w * fx), y = Math.round(p.t + p.h * fy);
  await point(x, y); await send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
  for (let i = 1; i <= 14; i++) { const X = Math.round(x + dx * i / 14), Y = Math.round(y + dy * i / 14); await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: X, y: Y, button: "left", buttons: 1 }); await ev(`(() => { const c = document.getElementById("pqcur"); if (c) { c.style.transition = "none"; c.style.left = "${X - 3}px"; c.style.top = "${Y - 2}px"; } })()`); await sleep(45); }
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: x + dx, y: y + dy, button: "left", clickCount: 1 }); await ev(`document.getElementById("pqcur").style.transition = "left .55s ease,top .55s ease"`); }
const typeHere = async text => { for (const ch of text) { await send("Input.insertText", { text: ch }); await sleep(60); } };
// Escape, as a person presses it: closes a Settings window, which a scripted click on its ✕ does not.
const escKey = async () => { for (let n = 0; n < 2; n++) { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }); await sleep(300); } };
const esc_ = () => ev(`(() => { if (typeof SLP !== "undefined") { if (SLP.asleep || document.getElementById("sleepscr")) slpWake(${JSON.stringify(process.env.CAPTURE_KEY || "lahire")}); SLP.last = Date.now() + 864e5; } document.querySelectorAll("dialog[open]").forEach(d => d.close()); document.querySelectorAll("[data-wpclose]").forEach(b => b.click()); const p = document.getElementById("tbpop"); if (!p) return;
  const d = [...p.querySelectorAll("button")].find(b => b.textContent.trim() === "Done" && !b.disabled); if (d) d.click(); else p.remove(); })()`);
const glide = (sel, y) => ev(`(() => { const x = [...document.querySelectorAll(${JSON.stringify(sel)})].find(e => e.getClientRects().length && e.scrollHeight > e.clientHeight + 4) || document.scrollingElement; x.scrollBy({ top: ${y}, behavior: "smooth" }); })()`);
// A step that can't find its target says what was on screen, so the script can be put right; the video goes on.
async function lost(name, text, e) {
  const seen = await ev(`[...document.querySelectorAll("dialog[open] button, dialog[open] [role=tab], .view.cur button, .view.cur [role=tab]")].filter(x => x.getClientRects().length).map(x => x.textContent.trim().replace(/\\s+/g, " ").slice(0, 30)).filter(Boolean).slice(0, 70).join(" | ")`).catch(() => "");
  process.stderr.write(`\n[${name}] "${text}": ${e.message}\n  on screen: ${seen}\n`);
}
const VIDEOS = {
  // Everything in about 15 seconds: recorded at an easy pace, then sped up to fit.
  overview: { fit: 15, steps: [
    ["Piquet: the news in one place.", () => go("#overview"), 2500],
    ["The HUB", () => tap("[data-hubtab=board]"), 2200],
    ["The War Room", () => go("#war"), 2500],
    ["Each theater", () => tap("#v-war [data-theater] || #v-war [data-twgo]"), 3000],
    ["Commands", () => go("#commands"), 2500],
    ["Make maps", () => go("#maps"), 2500],
    ["Editorials", () => go("#pubs"), 2500],
    ["PROSE", () => go("#library"), 2500],
    ["Phones and dossiers", () => go("#dossiers"), 2200],
    ["Settings", () => go("#settings"), 2200]] },
  "hub-arrange": [
    ["The HUB holds the brief and the common picture.", () => go("#overview"), 2500],
    ["Press Arrange to change what's on the page.", () => tap("#arrbtn"), 2500],
    ["On this page lists its parts. Pick one.", () => tap("in:#arrpop|text:Figures || in:#arrpop|[data-pick]"), 2000],
    ["Move it up or down, or hide it.", () => tap('[data-mv="-1"]'), 1500],
    ["", () => tap('[data-mv="-1"]'), 2000],
    ["Put this page back undoes it all. Done keeps it.", () => tap("#arrdone"), 2500],
    ["The tabs pick the part of the picture you want.", () => tap("[data-hubtab=desk]"), 2500],
    ["", () => tap("[data-hubtab=board]"), 2500],
    ["", () => tap("[data-hubtab=map]"), 3500]],
  "war-theater": [
    ["The War Room: every tracked conflict.", () => go("#war"), 2500],
    ["Open a theater for its Situation Room.", () => tap("#v-war [data-theater] || #v-war [data-twgo]"), 3500],
    ["Its dashboard: the situation, strikes, forces and the map.", () => glide(".view.cur .vbody, main", 500), 3000],
    ["Every count opens the reports it adds up, each with its link.", () => tap("#v-war [data-thcount] || #v-war .kpi"), 3000],
    ["", () => esc_(), 800],
    ["The tabs across the top go through the rest.", () => glide(".view.cur .vbody, main", 700), 3000]],
  "studio-map": [
    ["Create, Studio: everything you make starts here.", () => go("#studio"), 2500],
    ["Map, then pick what to start from.", () => ev(`!!document.querySelector("[data-stmode=map]")?.closest(".stmode")?.querySelector("[data-stfrom]")`).then(open => open ? point(400, 300) : tap("[data-stmode=map]")), 2000],
    ["", () => tap('[data-stfrom="1"]'), 5000],
    ["Move the box over the area, then Use this area.", () => tap("text:Use these edges || #mscrop"), 2500],
    ["Menus up top, tools on the left, Properties and Layers on the right.", () => point(900, 120), 2000],
    ["Area: click its corners, then double-click to close it.", () => tap('[data-mdtool="area"]'), 1500],
    ["", async () => { const m = "#v-maps .maplibregl-canvas"; await tapIn(m, .40, .38); await tapIn(m, .56, .34); await tapIn(m, .60, .52); await tapIn(m, .43, .56, 2); }, 2500],
    ["Its name, colour and line are under Properties.", () => tap("[data-stdock=props]"), 2500],
    ["Symbols: NATO marks, troop marks and places.", () => tap('[data-mdtool="sym"]'), 2500],
    ["", () => tapIn("#v-maps .maplibregl-canvas", .5, .45), 2500],
    ["Text puts a label anywhere.", () => tap('[data-mdtool="text"]'), 1500],
    ["", () => tapIn("#v-maps .maplibregl-canvas", .62, .30), 1200],
    ["", () => ["W","i","c","h","i","t","a"].reduce((p, ch) => p.then(() => send("Input.insertText", { text: ch })).then(() => sleep(60)), Promise.resolve()), 2000],
    ["Save keeps it. Export and Send are beside it.", () => tap("#mssave"), 3500]],
  editorial: [
    ["An editorial is a dossier's own publication.", () => go("#studio"), 2500],
    ["Studio, Editorial, then what it starts from.", () => ev(`!!document.querySelector("[data-stmode=editorial]")?.closest(".stmode")?.querySelector("[data-stfrom]")`).then(open => open ? point(400, 300) : tap("[data-stmode=editorial]")), 2000],
    ["", () => tap('[data-stfrom="1"]'), 5500],
    ["", () => tap("text:Live: redraw as I edit"), 2000],
    ["Stories, on the left, adds a story from the briefs.", () => tap("in:#edstudio|text:Stories"), 3000],
    ["Search, tick the ones you want, then Put here.", () => typeIn("#bwq", "Ukraine"), 4000],
    ["", () => tap("#bwlist [data-bwid] || [data-pkrow] label"), 1500],
    ["", () => tap("#bwgo || #pkgo"), 3000],
    ["Drag anything to move it. Its corners resize it.", () => dragAt("#edframe", .45, .35, 70, 50), 2500],
    ["Text adds a text box. Type straight into it.", () => tap("in:#edstudio|text:Text"), 1500],
    ["", () => tapIn("#edframe", .55, .72), 1200],
    ["", () => typeHere("Wichita this week"), 2000],
    ["Nothing goes out until Update editorial.", () => tap("in:#edstudio|text:Update editorial"), 3500]],
  prose: [
    ["PROSE: Piquet's book, drawn from the figures it holds.", () => go("#library"), 2500],
    ["Findings lists what PIQB found on the issue.", () => tap("[data-pxfind]"), 3500],
    ["Each finding links its source page. Decide by source, once for all its figures.", () => glide("dialog[open] .vbody, dialog[open] .dlg-b, dialog[open]", 500), 3500],
    ["", () => ev("pfClose()"), 1000],
    ["Open the editor to change a page.", () => tap("in:#v-library|[data-pxeditor]"), 6000],
    ["Pages on the left, the page in the middle, its edits on the right.", () => point(300, 400), 2500],
    ["Pick anything on the page: a title, a figure, a map, a bar.", () => tapIn("#pxspage", .5, .2), 3000],
    ["A changed figure asks for its source. Without one the page stays DRAFT.", () => glide("#pxstudio .stprops, #pxstudio", 200), 4000]],
  piqb: [
    ["PIQB scores every PROSE issue before it goes out.", () => go("#library"), 2500],
    ["Local PIQB checks an issue against the figures Piquet holds.", () => tap("[data-pxtest]"), 3000],
    ["Pick the issue, then run it.", () => tap("#bwlist [data-bwid] || [data-pkrow] label"), 1500],
    ["", () => tap("#bwgo || #pkgo"), 2500],
    ["It says what it reads first. Run PIQB scores it.", () => tap("text:Run PIQB"), 15000],
    ["Online PIQB also reads each source page again. It shows its download first.", () => glide(".view.cur .vbody, main", 300), 3000],
    ["Watch PIQB shows it running, figure by figure.", () => tap("[data-pxlive]"), 4000],
    ["", () => esc_(), 800],
    ["A score of 9.5 or more, with nothing blocking, is ready for sign-off.", () => glide(".view.cur .vbody, main", -300), 3000]],
  keys: [
    ["Some sources need a free key. DVIDS is one.", () => go("#settings").then(esc_).then(escKey), 2500],
    ["Settings, Configuration, Tokens.", () => tap('[data-carea="cfg"]'), 1500],
    ["", () => tap('[data-cgo="tokens"]'), 3000],
    ["Each key says what it unlocks and how to sign up.", () => ev(`document.querySelector('[data-ky="dvids"]').scrollIntoView({ behavior: "smooth", block: "start" })`), 3500],
    ["Sign up, then paste the key here, Save, and Test.", () => typeIn('[data-ky="dvids"] [data-kyf]', "your-dvids-key"), 2000],
    ["", () => point(0, 0).then(() => where('[data-ky="dvids"] [data-kysave]')).then(p => point(p.x, p.y)), 3000],
    ["Keys stay on this machine and go only to their own service.", () => esc_(), 1500]],
  llm: [
    ["Piquet needs no AI. A model of your own can help PIQB.", () => go("#settings").then(esc_).then(escKey), 2500],
    ["Install Ollama, then ollama pull qwen2.5:7b on that machine.", () => tap('[data-carea="cfg"]'), 2500],
    ["Settings, Configuration, Local LLM.", () => tap('[data-cgo="llm"]'), 3000],
    ["Tick Use a local model and give its address.", () => tap("#llmon"), 2000],
    ["", () => typeIn("#llmmodel", "qwen2.5:7b"), 2000],
    ["Test lists the models it has. Save turns it on.", () => point(0, 0), 3000],
    ["It only flags a claim for you to look at, and stays on your network.", () => esc_(), 1500]],
  mcp: [
    ["AI agents you run can work in Studio through Piquet's MCP server.", () => go("#devices"), 2500],
    ["Devices, Access, Agents.", () => tap("in:#v-devices|text:Access"), 2500],
    ["", () => tap("in:#v-devices|text:Agents"), 2500],
    ["Pick the agent, what it may do, for how long and from where.", () => tap("in:#v-devices|text:Claude Code"), 1500],
    ["", () => tap("in:#v-devices|text:7 days"), 1200],
    ["", () => typeIn("#dvaname", "Claude Code on the laptop"), 1500],
    ["Make agent shows its key once, with the line that adds it to Claude Code.", () => tap("[data-dvamake]"), 4500],
    ["It drafts and proposes. It never sends, signs or changes settings.", () => tap("[data-dvahide]"), 3000]],
  bots: [
    ["A dossier can post to Discord or Telegram through your own bot.", () => go("#settings").then(esc_).then(escKey), 2500],
    ["", () => tap('[data-carea="cfg"]'), 1500],
    ["Settings, Configuration, Chat bots.", () => tap('[data-cgo="chatbots"]'), 3000],
    ["Pick Discord or Telegram and paste the bot's token.", () => typeIn("#btoken", "your-bot-token"), 2500],
    ["Add, then invite it to a server, or find its Telegram chats.", () => point(0, 0), 3000],
    ["Link a channel and pick it as a dossier's destination.", () => esc_(), 1500],
    ["", () => go("#dossiers"), 2500]],
  logs: [
    ["Log: what Piquet did and what went wrong.", () => go("#log"), 2500],
    ["At a glance, for the last day.", () => tap('[data-h="24"]'), 2500],
    ["Activity: every pull, push and change.", () => tap("[data-lgtab=rows]"), 3000],
    ["Pulls: each source, how long and how much.", () => tap("[data-lgtab=pulls]"), 3000],
    ["What went wrong: failures, grouped.", () => tap("[data-lgtab=errs]"), 3000],
    ["Slowest requests.", () => tap("[data-lgtab=slow]"), 2500]],
  updates: [
    ["Piquet checks GitHub once a day for a new version.", () => go("#settings").then(esc_).then(escKey), 2500],
    ["Settings, Configuration, Updates.", () => tap('[data-carea="cfg"]'), 1500],
    ["", () => tap('[data-cgo="updates"]'), 3000],
    ["Install new versions by themselves: on or off.", () => tap("in:dialog[open]|text:Install new versions"), 2500],
    ["", () => tap("in:dialog[open]|text:Install new versions"), 2000],
    ["Off: nothing installs until you press Update.", () => esc_(), 1200],
    ["", () => point(80, 760), 3000]],
  turnover: [
    ["Away 30 minutes or more? The Turnover Brief opens.", () => go("#overview"), 1500],
    ["", () => ev("tbOpen(Date.now() / 1000 - 8 * 3600)"), 3500],
    ["The news while you were away, by period.", () => tap("in:#tbpop|text:News"), 3000],
    ["Piquet status: stops, updates and limits.", () => tap("in:#tbpop|text:Piquet status"), 3000],
    ["Decisions waiting for you.", () => tap("in:#tbpop|text:Decisions"), 3000],
    ["Read or clear each item. Done closes it once nothing is left.", () => tap("in:#tbpop|text:Dashboard"), 2500],
    ["Keep in side bar puts it off until next time.", () => ev("document.getElementById('tbpop')?.remove()"), 1500]],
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
  for (const [name, V] of Object.entries(VIDEOS)) if (!only.length || only.includes(name)) await video(name, Array.isArray(V) ? null : V, Array.isArray(V) ? V : V.steps);
  // The README can't play a video, but it shows an animated picture: the overview, as one.
  if (!only.length || only.includes("overview"))
    spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-i", join(out, "overview.webm"), "-vf", "fps=10,scale=800:-2", "-loop", "0", "-quality", "60",
      "-compression_level", "6", join(new URL("..", import.meta.url).pathname, "docs", "screens", "overview.webp")]);
  process.stderr.write("\n");
  chrome.kill(); rmSync(tmp, { recursive: true, force: true }); process.exit(0);
})().catch(e => { console.error(e); chrome.kill(); process.exit(1); });
