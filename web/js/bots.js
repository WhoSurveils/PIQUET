/* ----- Settings, Chat bots: the install's own Discord and Telegram bots, their channels and commands ----- */
const BOTS = { v: null, found: {} };
const BOT_EST = { telegram: "about 2 MB a day (60 MB a month): one request held open each 50 seconds", discord: "about 0.5 MB a day (15 MB a month): a heartbeat each 41 seconds" };
async function botsTab(v) {
  const box = $("#botbox"); if (!box) return;
  try { BOTS.v = v || await api("/api/chatbots"); } catch (e) { box.innerHTML = `<p class="small err">${esc(e.message)}</p>`; return; }
  const V = BOTS.v, P = V.platforms;
  const chanRow = (b, c) => `<tr><td>${esc(c.label)}</td><td class="small muted">${esc(c.id)}</td><td>${b.dossiers[c.id] ? esc(b.dossiers[c.id]) : '<span class="faint">No dossier</span>'}</td>
    <td class="row" style="justify-content:flex-end"><button type="button" class="small" data-bhello="${esc(b.id + ":" + c.id)}">Test</button><button type="button" class="small" data-bunlink="${esc(c.id)}" data-bid="${b.id}">Unlink</button></td></tr>`;
  const found = b => (BOTS.found[b.id] || []).map(c => `<div class="row small"><span>${esc(c.label)} <span class="faint">${esc(c.type)} ${esc(c.id)}</span></span>${c.linked ? '<span class="faint">Linked</span>' : `<button type="button" class="small" data-blink="${b.id}" data-chat="${esc(c.id)}">Link</button>`}</div>`).join("");
  const card = b => `<div class="card" style="margin:10px 0;padding:10px">
    <div class="row"><b>${esc(b.name)}</b><span class="small muted">${esc(P[b.platform])} · token …${esc(b.token_end)}</span>
      <span class="small ${b.health === "ok" ? "ok" : "err"}">${b.health === "ok" ? "Working" : "Failing" + (b.why ? `: ${esc(b.why)}` : "")} · checked ${ago(b.checked)}</span>
      ${b.held ? `<span class="small err">Held on this copy</span><button type="button" class="small primary" data-brelink="${b.id}">Re-link here</button>` : ""}
      <span class="spacer"></span><button type="button" class="small" data-bcheck="${b.id}">Check</button><button type="button" class="small" data-bremove="${b.id}">Remove</button></div>
    ${(b.channels || []).length ? `<table class="tbl small" style="margin-top:6px"><thead><tr><th>Channel</th><th>Id</th><th>Dossier</th><th></th></tr></thead><tbody>${b.channels.map(c => chanRow(b, c)).join("")}</tbody></table>` : ""}
    <div class="row" style="margin-top:8px">${b.platform === "discord"
      ? `<a class="btn small" href="${esc(b.invite)}" target="_blank" rel="noopener">Invite to a server</a><input type="text" placeholder="Channel ID" data-bchan="${b.id}" style="width:16em">`
      : `<button type="button" class="small" data-bfind="${b.id}">Find chats</button><input type="text" placeholder="Chat id or @channel" data-bchan="${b.id}" style="width:16em">`}
      <button type="button" class="small" data-blinkin="${b.id}">Link</button></div>
    ${b.platform === "telegram" ? `<div data-bfound="${b.id}">${found(b)}</div>` : ""}
    <div class="checks" style="margin-top:8px"><label><input type="checkbox" data-bcmd="${b.id}"${b.commands ? " checked" : ""}${b.held ? " disabled" : ""}><span>Commands ${Object.keys(V.commands).map(k => "/" + k).join(" ")}
      <small>${b.commands ? (b.commands_live ? "Listening" : "Starting") : "Off"}</small></span></label></div></div>`;
  box.innerHTML = `${V.bots.map(card).join("") || '<p class="small muted">No bots yet.</p>'}
    <h4 style="margin:14px 0 6px">Add a bot</h4>
    <div class="row"><select id="bplat">${Object.entries(P).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>
      <input type="password" id="btoken" placeholder="Bot token" autocomplete="off" style="flex:1;min-width:16em"><button type="button" class="primary" id="badd">Add</button></div>
    <p class="small muted" id="bmsg"></p>
    <p class="small"><a href="https://discord.com/developers/applications" target="_blank" rel="noopener">Discord Developer Portal</a> · <a href="https://t.me/BotFather" target="_blank" rel="noopener">Telegram @BotFather</a> · install ${esc(V.tag)}</p>`;
  const run = async (url, body, msg) => { try { const r = await post(url, body || {}); if (msg) toast(msg); botsTab(r.view); return r; } catch (e) { toast(e.message); return null; } };
  $("#badd").onclick = async () => {
    const body = { platform: $("#bplat").value, token: $("#btoken").value.trim() };
    if (!body.token) return;
    $("#bmsg").textContent = "Checking the token";
    try {
      let r = await post("/api/chatbots/add", body);
      if (r.clash) {
        if (!await confirmDo(`${r.name} belongs to another Piquet`, `<p>${esc(r.name)} carries the tag of another Piquet install (${esc(r.tag)}). Two installs on one bot post as each other.</p><p>Use it here only if that other install no longer uses it.</p>`, "Use it here")) { $("#bmsg").textContent = ""; return; }
        r = await post("/api/chatbots/add", { ...body, force: true });
      }
      toast(`${r.bot.name} added`); botsTab(r.view);
    } catch (e) { $("#bmsg").textContent = e.message; }
  };
  box.querySelectorAll("[data-bcheck]").forEach(b => b.onclick = () => run(`/api/chatbots/check?id=${b.dataset.bcheck}`, {}, "Checked"));
  box.querySelectorAll("[data-brelink]").forEach(b => b.onclick = async () => {
    if (await confirmDo("Re-link on this machine?", "<p>This install takes the bot over. If the install it was copied from still runs, its sends through this bot stop being this one's.</p>", "Re-link")) run(`/api/chatbots/relink?id=${b.dataset.brelink}`, {}, "Re-linked");
  });
  box.querySelectorAll("[data-bremove]").forEach(b => b.onclick = async () => {
    const x = V.bots.find(y => y.id === b.dataset.bremove);
    if (await confirmDo(`Remove ${x.name}?`, `<p>Its channels come off every dossier. The bot itself stays in your ${esc(P[x.platform])} account.</p>`, "Remove")) run(`/api/chatbots/remove?id=${x.id}`, {}, "Removed");
  });
  box.querySelectorAll("[data-bhello]").forEach(b => b.onclick = () => run("/api/chatbots/hello", { key: b.dataset.bhello }, "Test sent"));
  box.querySelectorAll("[data-bunlink]").forEach(b => b.onclick = () => run(`/api/chatbots/unlink?id=${b.dataset.bid}`, { chat: b.dataset.bunlink }, "Unlinked"));
  box.querySelectorAll("[data-blinkin]").forEach(b => b.onclick = () => { const i = box.querySelector(`[data-bchan="${b.dataset.blinkin}"]`); if (i.value.trim()) run(`/api/chatbots/link?id=${b.dataset.blinkin}`, { chat: i.value.trim() }, "Linked"); });
  box.querySelectorAll("[data-blink]").forEach(b => b.onclick = () => run(`/api/chatbots/link?id=${b.dataset.blink}`, { chat: b.dataset.chat }, "Linked"));
  box.querySelectorAll("[data-bfind]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    try { BOTS.found[b.dataset.bfind] = (await post(`/api/chatbots/find?id=${b.dataset.bfind}`)).chats; if (!BOTS.found[b.dataset.bfind].length) toast("No chats yet: write to the bot, or add it to the group or channel, then Find again"); botsTab(BOTS.v); }
    catch (e) { toast(e.message); b.disabled = false; }
  });
  box.querySelectorAll("[data-bcmd]").forEach(c => c.onchange = async () => {
    const x = V.bots.find(y => y.id === c.dataset.bcmd);
    if (c.checked && !await confirmDo("Turn on commands?", `<p>${esc(x.name)} answers ${Object.entries(V.commands).map(([k, l]) => `<b>/${k}</b> (${esc(l.toLowerCase())})`).join(", ")} in its linked channels only. Commands read; they never change anything.</p>
      <p><b>Data:</b> ${esc(BOT_EST[x.platform])}, counted with phones.</p>`, "Turn on")) { c.checked = false; return; }
    run(`/api/chatbots/commands?id=${x.id}`, { on: c.checked }, c.checked ? "Commands on" : "Commands off");
  });
}
