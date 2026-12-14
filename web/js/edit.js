/* Shared editor state, recovery and provenance, used by every editor instead of each doing its own:
   - One save state: Saved (with the time), Saving…, Unsaved changes, Not saved (with Retry), Changed elsewhere.
     Each change is read out once to a screen reader when it settles, never on every keystroke.
   - Leaving with unsaved changes asks first: going to another page saves once more, and if that fails asks
     Save again / Leave without saving / Keep editing. Closing or reloading the tab asks the browser's question.
   - A copy of unsaved work is kept on this device while it waits to save, so a closed tab, a browser restart or a
     server restart loses nothing: the editor offers it back when opened again.
   - A save made on an older copy (another tab or device saved since) is refused by the server; the page offers
     Keep mine, Take theirs, or Save mine as a copy where the editor can.
   - History: every save is a revision on the server; compare one with the copy now and restore it (the copy it
     replaces stays in history).
   - Deleting a map, graphic, dossier, publication or layout puts it in Recently deleted, with Undo at once.
   - Who added each mark, note or callout, when, how and from where (provLine).
   - Keys: Ctrl+S saves now in any editor; ? lists the editor's keys. */

const EDS = new Map();
const edTime = t => new Date(t).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const edWhen = t => new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const ED_BACKUP_MAX = 1_500_000;

/* ----- one editor's save state -----
   o: { label, kind, id(): string, el(): status element, save(force): Promise, snapshot(): object for the local copy,
        reload(): Promise (Take theirs), copy(): Promise (Save mine as a copy, optional), active(): bool,
        keys: [[keys, what]] } */
function edReg(key, o) {
  const old = EDS.get(key); if (old) clearTimeout(old.bt);
  const ed = { key, o, st: "saved", at: 0, msg: "", bt: 0 };
  ed.set = (st, msg = "") => { const was = ed.st; ed.st = st; ed.msg = msg; if (st === "saved") ed.at = Date.now(); edPaint(ed);
    if (was !== st && (st === "saved" || st === "failed" || st === "conflict")) announce(st === "saved" ? `${o.label}: saved` : `${o.label}: ${edText(ed)}`, st !== "saved"); };
  ed.dirty = () => { if (ed.st !== "conflict") ed.set("dirty"); clearTimeout(ed.bt); ed.bt = setTimeout(() => edBackup(ed), 1200); };
  ed.saving = () => ed.set("saving");
  ed.saved = () => { clearTimeout(ed.bt); edBackupDrop(ed); ed.set("saved"); };
  ed.failed = err => { if (err && err.status === 409 && err.body && err.body.conflict) { ed.set("conflict", err.message); edBackup(ed); edConflict(ed, err.body); return; }
    ed.set("failed", (err && err.message) || "The server did not answer"); edBackup(ed); };
  ed.busy = () => ["dirty", "saving", "failed", "conflict"].includes(ed.st);
  // Save once more and wait for it (a save already on its way is waited for, up to 15 seconds). True when saved.
  ed.flush = async () => { if (!ed.busy()) return true; if (ed.st !== "conflict") { try { await o.save(false); } catch (e) { ed.failed(e); } }
    for (let i = 0; i < 60 && ed.st === "saving"; i++) await new Promise(r => setTimeout(r, 250));
    return !ed.busy(); };
  ed.discard = () => { clearTimeout(ed.bt); edBackupDrop(ed); ed.st = "saved"; edPaint(ed); };
  ed.close = () => { clearTimeout(ed.bt); if (!ed.busy()) edBackupDrop(ed); EDS.delete(key); };
  EDS.set(key, ed); edPaint(ed);
  return ed;
}
function edText(ed) {
  return { saved: ed.at ? `Saved ${edTime(ed.at)}` : "Saved", saving: "Saving…", dirty: "Unsaved changes",
           failed: `Not saved: ${ed.msg}`, conflict: "Changed elsewhere" }[ed.st] || "";
}
function edPaint(ed) {
  const el = ed.o.el && ed.o.el(); if (!el) return;
  el.classList.add("edst"); el.dataset.st = ed.st; el.setAttribute("role", "status");
  el.innerHTML = `<span>${esc(edText(ed))}</span>${ed.st === "failed" ? ` <button type="button" class="small" data-edretry="${esc(ed.key)}">Retry</button>` : ""}${ed.st === "conflict" ? ` <button type="button" class="small" data-edresolve="${esc(ed.key)}">Resolve</button>` : ""}`;
}
document.addEventListener("click", e => {
  const r = e.target.closest("[data-edretry]"); if (r) { const ed = EDS.get(r.dataset.edretry); if (ed) { ed.saving(); Promise.resolve(ed.o.save(false)).catch(ed.failed); } return; }
  const c = e.target.closest("[data-edresolve]"); if (c) { const ed = EDS.get(c.dataset.edresolve); if (ed) edConflict(ed, {}); }
});
const edActive = () => [...EDS.values()].find(ed => ed.o.active && ed.o.active());

/* ----- the copy kept on this device ----- */
const edBkKey = ed => `pqed:${ed.o.kind}:${(ed.o.id && ed.o.id()) || "new"}`;
function edBackup(ed) {
  if (!ed.o.snapshot) return;
  try { const raw = JSON.stringify({ at: Date.now() / 1000, doc: ed.o.snapshot() }); if (raw.length < ED_BACKUP_MAX) localStorage.setItem(edBkKey(ed), raw); } catch (_) {}
}
function edBackupDrop(ed) { try { localStorage.removeItem(edBkKey(ed)); if (ed.o.id && ed.o.id()) localStorage.removeItem(`pqed:${ed.o.kind}:new`); } catch (_) {} }
// Unsaved work kept for this kind and id, when it is newer than the copy the server has. {at, doc} or null.
function edKept(kind, id, updated) {
  try { const x = JSON.parse(localStorage.getItem(`pqed:${kind}:${id || "new"}`) || "null"); if (x && x.doc && x.at > (updated || 0) + 1) return x; } catch (_) {}
  return null;
}
async function edOfferKept(kind, id, updated, label) {
  const x = edKept(kind, id, updated); if (!x) return null;
  const go = await edAsk(`Unsaved changes to ${label}`, `<p>Changes made ${esc(edWhen(x.at))} were not saved, and were kept on this device. Put them back?</p>`,
    [["keep", "Put them back", "solid"], ["drop", "Discard them", "danger"]]);
  if (go === "keep") return x.doc;
  if (go === "drop") try { localStorage.removeItem(`pqed:${kind}:${id || "new"}`); } catch (_) {}
  return null;
}

/* ----- a dialog with buttons; resolves with the button's key, or "" when closed ----- */
function edDlg() {
  let d = document.getElementById("eddlg");
  if (!d) { d = document.createElement("dialog"); d.id = "eddlg"; d.setAttribute("aria-labelledby", "eddlgh"); document.body.appendChild(d); }
  return d;
}
function edAsk(title, html, buttons) {
  return new Promise(res => {
    const d = edDlg(); let v = "";
    d.innerHTML = `<div class="dlg-h"><h2 id="eddlgh">${esc(title)}</h2><span class="spacer"></span><button type="button" class="ghost" data-edask="" aria-label="Close">✕</button></div>
      <div class="dlg-b">${html}</div><div class="dlg-f"><span class="spacer"></span>${buttons.map(([k, t, c]) => `<button type="button" class="${c || ""}" data-edask="${esc(k)}">${esc(t)}</button>`).join("")}</div>`;
    d.onclick = e => { const b = e.target.closest("[data-edask]"); if (b) { v = b.dataset.edask; d.close(); } };
    d.onclose = () => { d.onclose = null; res(v); };
    if (d.open) d.close(); d.showModal(); const f = d.querySelector(".dlg-f button"); if (f) f.focus();
  });
}

/* ----- changed somewhere else ----- */
async function edConflict(ed, body) {
  const o = ed.o, btn = [["mine", "Keep mine", "solid"], ["theirs", "Take theirs"]];
  if (o.copy) btn.push(["copy", "Save mine as a copy"]);
  btn.push(["", "Decide later"]);
  const when = body && body.updated ? ` at ${esc(edWhen(body.updated))}` : "";
  const go = await edAsk(`${o.label} changed elsewhere`, `<p>Another tab or device saved this${when} after you opened it. Your changes are not saved yet, and a copy is kept on this device.</p>
    <ul class="small"><li><b>Keep mine</b> saves your copy over theirs. Theirs stays in History.</li><li><b>Take theirs</b> opens their copy. Yours is dropped.</li>${o.copy ? `<li><b>Save mine as a copy</b> keeps both.</li>` : ""}</ul>`, btn);
  try {
    if (go === "mine") { ed.saving(); await o.save(true); }
    else if (go === "theirs") { ed.discard(); await o.reload(); }
    else if (go === "copy") { await o.copy(); ed.discard(); }
  } catch (e) { ed.failed(e); }
}

/* ----- leaving ----- */
let ED_HASH = location.hash;
addEventListener("beforeunload", e => { if ([...EDS.values()].some(ed => ed.busy())) { e.preventDefault(); e.returnValue = ""; } });
// Called by route() before a page changes: true to go on. An editor still on screen after the change is left alone.
async function edGuard() {
  const busy = [...EDS.values()].filter(ed => ed.busy() && !(ed.o.stays && ed.o.stays(location.hash)));
  for (const ed of busy) {
    // An editor saved by its Save button asks first; one that saves as it goes saves once more and asks only if that fails.
    if (ed.o.manual) {
      const go = await edAsk(`Save ${ed.o.label.toLowerCase()}?`, `<p>${esc(ed.o.label)} has changes that are not saved. A copy is kept on this device.</p>`,
        [["save", "Save", "solid"], ["leave", "Leave without saving", "danger"], ["", "Keep editing"]]);
      if (go === "save" && await ed.flush()) continue;
      if (go === "leave") { ed.discard(); continue; }
      history.replaceState(null, "", ED_HASH || "#");
      return false;
    }
    if (await ed.flush()) continue;
    const go = await edAsk("Leave without saving?", `<p>${esc(ed.o.label)} has changes that are not saved (${esc(edText(ed))}). A copy is kept on this device.</p>`,
      [["again", "Save again", "solid"], ["leave", "Leave without saving", "danger"], ["", "Keep editing"]]);
    if (go === "again" && await ed.flush()) continue;
    if (go === "leave") { ed.discard(); continue; }
    history.replaceState(null, "", ED_HASH || "#");
    return false;
  }
  ED_HASH = location.hash;
  return true;
}

/* ----- history ----- */
async function edHistory(kind, id, label, after) {
  const d = edDlg(), cur = edActive();
  if (cur && cur.busy()) await cur.flush();
  const draw = async (msg = "") => {
    let r; try { r = await api(`/api/revs?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}`); } catch (e) { r = { revs: [], err: e.message }; }
    d.innerHTML = `<div class="dlg-h"><h2 id="eddlgh">History: ${esc(label)}</h2><span class="spacer"></span><button type="button" class="ghost" data-edhx aria-label="Close">✕</button></div>
      <div class="dlg-b">${r.err ? `<p class="err">${esc(r.err)}</p>` : ""}<p class="small muted" role="status" id="edhmsg">${esc(msg)}</p>
      ${r.revs.length ? `<ol class="edrevs" reversed>${r.revs.map((x, i) => `<li><div class="row"><span><b>${i ? `Revision ${x.rev}` : `Revision ${x.rev}, now`}</b> · ${esc(edWhen(x.at))}${x.actor ? ` · ${esc(x.actor)}` : ""}${x.note ? ` · ${esc(x.note)}` : ""}</span><span class="spacer"></span>
        ${i ? `<button type="button" class="small" data-edcmp="${x.rev}" aria-expanded="false">Compare with now</button><button type="button" class="small" data-edrestore="${x.rev}">Restore</button>` : ""}</div><div class="edcmp" id="edcmp${x.rev}" hidden></div></li>`).join("")}</ol>`
      : `<p>No revisions yet: one is kept each time this is saved.</p>`}</div>`;
  };
  d.onclick = async e => {
    if (e.target.closest("[data-edhx]")) { d.close(); return; }
    const c = e.target.closest("[data-edcmp]");
    if (c) { const box = d.querySelector("#edcmp" + c.dataset.edcmp), on = box.hidden; box.hidden = !on; c.setAttribute("aria-expanded", on);
      if (on && !box.dataset.done) { box.textContent = "Comparing…";
        try { const x = await api(`/api/revs/compare?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}&rev=${c.dataset.edcmp}`); box.dataset.done = "1";
          box.innerHTML = x.changes.length ? `<p class="small muted">Restoring it would change:</p><ul class="small">${x.changes.map(q => `<li><b>${esc(q.where || "the whole")}</b>: ${q.what === "added" ? `adds ${esc(q.to)}` : q.what === "removed" ? `removes ${esc(q.from)}` : `${esc(q.from)} → ${esc(q.to)}`}</li>`).join("")}</ul>` : `<p class="small">Same as now.</p>`;
        } catch (err) { box.innerHTML = `<p class="err">${esc(err.message)}</p>`; } }
      return; }
    const rs = e.target.closest("[data-edrestore]");
    if (rs) {
      if (rs.dataset.sure !== "1") { rs.dataset.sure = "1"; rs.textContent = "Restore: sure?"; rs.classList.add("danger"); return; }
      try { await post("/api/revs/restore", { kind, id, rev: +rs.dataset.edrestore }); if (cur) cur.discard(); await draw(`Revision ${rs.dataset.edrestore} restored. The copy it replaced is the revision before it.`); if (after) await after(); }
      catch (err) { const m = d.querySelector("#edhmsg"); if (m) m.textContent = err.message; }
    }
  };
  await draw(); if (!d.open) d.showModal();
}

/* ----- Recently deleted ----- */
let ED_UNDO_T;
// After a delete: a bar with Undo for a few seconds. trash: {kind, id} from the server.
function edDeleted(title, trash, after) {
  if (!trash) { toast(`Deleted ${title}`); return; }
  let bar = document.getElementById("edundo");
  if (!bar) { bar = document.createElement("div"); bar.id = "edundo"; bar.className = "edundo"; bar.setAttribute("role", "status"); document.body.appendChild(bar); }
  bar.innerHTML = `<span>Moved “${esc(title)}” to Recently deleted.</span> <button type="button" class="small">Undo</button>`; bar.hidden = false;
  announce(`Moved ${title} to Recently deleted. Undo is on screen.`);
  bar.querySelector("button").onclick = async () => { try { await post("/api/trash/restore", trash); bar.hidden = true; toast(`Restored ${title}`); if (after) await after(); } catch (e) { toast(e.message); } };
  clearTimeout(ED_UNDO_T); ED_UNDO_T = setTimeout(() => { bar.hidden = true; }, 12000);
}
// A Recently deleted list for some kinds, into el; after() runs when one comes back.
async function edTrash(el, kinds, after) {
  if (!el) return;
  let rows = []; try { rows = await api(`/api/trash?kind=${kinds.join(",")}`); } catch (_) { el.innerHTML = ""; return; }
  el.innerHTML = rows.length ? `<details class="small edtrash"><summary>Recently deleted <span class="muted">${rows.length}</span></summary><div class="list">${rows.map(t =>
    `<div class="li row"><span class="lt">${esc(t.title)}</span><span class="lm">${esc(t.label)}, deleted ${ago(t.deleted)}, kept until ${new Date(t.until * 1000).toLocaleDateString()}</span><span class="spacer"></span><button type="button" class="small" data-edtr="${esc(t.kind)}" data-edtrid="${esc(t.id)}">Restore</button></div>`).join("")}</div></details>` : "";
  el.onclick = async e => { const b = e.target.closest("[data-edtr]"); if (!b) return;
    try { const r = await post("/api/trash/restore", { kind: b.dataset.edtr, id: b.dataset.edtrid }); toast(`Restored ${r.title}`); if (after) await after(); else edTrash(el, kinds, after); } catch (err) { toast(err.message); } };
}

/* ----- provenance ----- */
const ED_HOW = { drawn: "drawn", typed: "typed", imported: "imported", source: "from a source", generated: "made by Piquet", copied: "copied", restored: "restored", earlier: "" };
function provLine(p) {
  if (!p) return "";
  const who = p.how === "earlier" && !p.by ? "Added before Piquet kept who added what" : `Added${p.by ? ` by ${esc(p.by)}` : " by Piquet"}${p.at ? `, ${esc(edWhen(p.at))}` : ""}${ED_HOW[p.how] ? `, ${esc(ED_HOW[p.how])}` : ""}`;
  const src = p.src ? ` · Source: ${p.src.url ? `<a href="${esc(p.src.url)}" target="_blank" rel="noopener">${esc(p.src.name || p.src.publisher || p.src.url)}</a>` : esc(p.src.name || p.src.file || "")}` : "";
  const ed = p.eby !== undefined && p.eat ? ` · Changed${p.eby ? ` by ${esc(p.eby)}` : ""}, ${esc(edWhen(p.eat))}` : "";
  return `<p class="small muted edprov">${who}${src}${ed}</p>`;
}

/* ----- keys ----- */
const ED_KEYS_BASE = [["Ctrl+S", "Save now"], ["Ctrl+Z", "Undo"], ["Ctrl+Shift+Z or Ctrl+Y", "Redo"], ["?", "These keys"], ["Escape", "Close a dialog or menu"]];
function edKeys(ed) {
  ed = ed || edActive(); if (!ed) return;
  const rows = [...ED_KEYS_BASE.filter(([k]) => !(ed.o.nokeys || []).includes(k)), ...(ed.o.keys || [])];
  edAsk(`Keys: ${ed.o.label}`, `<table class="edkeys"><tbody>${rows.map(([k, w]) => `<tr><th scope="row"><kbd>${esc(k)}</kbd></th><td>${esc(w)}</td></tr>`).join("")}</tbody></table>`, [["", "Close", "solid"]]);
}
document.addEventListener("keydown", e => {
  const ed = edActive(); if (!ed) return;
  const t = e.target, typing = t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable);
  if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "s") { e.preventDefault(); ed.saving(); Promise.resolve(ed.o.save(false)).catch(ed.failed); return; }
  if (e.key === "?" && !typing && !e.ctrlKey && !e.metaKey && !document.querySelector("dialog#eddlg[open]")) { e.preventDefault(); edKeys(ed); }
});
document.addEventListener("click", e => { if (e.target.closest("[data-edkeys]")) edKeys(); });
