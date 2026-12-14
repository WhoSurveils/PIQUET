"""The Turnover Brief (was What's changed): what came in while a screen slept,
"From the Picket Line: while you were away". It opens full-window when a screen wakes after sleeping 30 minutes or
more, or when a device opens Piquet 30 minutes or more after it was last seen, and stays until every item is read or
cleared and, on the host and Owner devices, every decision is made.

Its own copy: every few minutes the news (Flash, Immediate and Priority events, each theater's day), Piquet's status
(briefs built, pushes sent or failed, failed pulls, IP reputation warnings, the search advisor's changes, updates) and
traces are copied into tb_items, so they can still be read after the picture (36 hours), the briefs and the log have
moved on. Each device keeps its own marks (read, cleared) in tb_marks; a cleared item can be put back for 30 days.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import json, sqlite3, time
from collections import Counter, defaultdict
from datetime import datetime
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# ================================================================ Turnover Brief: its own copy of what came in
# Captured every TB_EVERY seconds, whether or not any screen is asleep, so an absence of a month still reads in full.
# Items are kept TB_KEEP_DAYS; a device's cleared marks can be taken back for TB_UNDO_DAYS.
TB_EVERY, TB_KEEP_DAYS, TB_UNDO_DAYS = 300, 120, 30
TB_AWAY = 30 * 60               # a screen asleep this long, or a device not seen this long, has been away
TB_LEVELS = ("FLASH", "IMMEDIATE", "PRIORITY")
TB_ACK = ("FLASH", "IMMEDIATE")  # need "I've seen these" as well as being read
TB_MAX_OPEN = 3000              # items one Turnover Brief shows at most, newest kept


def tb_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS tb_items(id TEXT PRIMARY KEY, ts REAL, kind TEXT, level TEXT, data TEXT, upd REAL);
    CREATE INDEX IF NOT EXISTS ix_tb_ts ON tb_items(ts);
    CREATE TABLE IF NOT EXISTS tb_marks(dev TEXT, id TEXT, read REAL, cleared REAL, ack REAL, PRIMARY KEY(dev, id));
    """)
    return c


def tb_put(c, iid, ts, kind, level, data, now):
    """Keep an item; one already kept is updated in place (its level now, its counts), its time and first level kept."""
    old = c.execute("SELECT data FROM tb_items WHERE id=?", (iid,)).fetchone()
    if old:
        o = json.loads(old[0])
        data = dict(data, level_first=o.get("level_first", o.get("level")))
        if data == o:
            return
        c.execute("UPDATE tb_items SET data=?, level=?, upd=? WHERE id=?", (json.dumps(data), level, now, iid))
    else:
        c.execute("INSERT INTO tb_items VALUES(?,?,?,?,?,?)", (iid, ts, kind, level, json.dumps(dict(data, level_first=data.get("level"))), now))


def tb_event(r):
    where = ", ".join((r.get("countries") or [])[:2]) or ", ".join((r.get("regions") or [])[:1])
    links = [{"source": m.get("source") or "", "url": m.get("url") or ""} for m in (r.get("members") or [])[:4] if m.get("url")]
    return {"headline": r.get("headline") or "Event", "level": r.get("level"), "sources": r.get("n_sources") or 1, "where": where,
            "summary": str(r.get("bluf") or "")[:600], "href": f"#event={r['id']}", "links": links, "topic": r.get("primary") or "",
            "url": r.get("headline_url") or "", "source": r.get("headline_source") or ""}


def tb_capture(now=None, force=False):
    """Copy what came in since the last capture into tb_items. Returns how many items were added or updated."""
    now = now or time.time()
    last = kv_get("tb_cap") or {}
    if not force and now - (last.get("at") or 0) < TB_EVERY:
        return 0
    c = tb_db()
    n = 0
    since = (last.get("at") or now - 86400) - 600
    with c:
        # The news: events at Priority and above, first seen since the last capture or changed level since.
        for r in PICTURE.get("clusters") or []:
            if r.get("level") in TB_LEVELS and (r.get("last_seen") or 0) >= since and not r.get("is_sports"):
                tb_put(c, "ev:" + r["id"], r.get("first_seen") or now, "news", r["level"], tb_event(r), now)
                n += 1
        # Each theater's day: events, killed as reported, strikes and incidents placed, kept as running counts.
        try:
            from piquet.warroom import load_theaters  # imported when called: defined later
            names = {t["id"]: t["name"] for t in load_theaters()}
        except Exception:
            names = {}
        day0 = datetime.fromtimestamp(since, TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        th = defaultdict(lambda: {"events": 0, "killed": 0, "strikes": 0})
        try:
            from piquet.warroom import withheld  # imported when called: defined later
            toll_off = bool(withheld("tolls"))
        except Exception:
            toll_off = False
        try:
            for tid, ts, d in c.execute("SELECT theater, ts, data FROM battle WHERE ts >= ? AND ts <= ?", (day0, now)):
                x = json.loads(d)
                k = (tid, datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d"))
                th[k]["events"] += 1
                th[k]["killed"] += 0 if toll_off else x.get("killed", 0) if isinstance(x.get("killed"), (int, float)) else 0
                th[k]["strikes"] += 1 if x.get("strikes") else 0
        except sqlite3.Error:
            pass
        for (tid, day), v in th.items():
            if tid in names:
                ts = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=TZ).timestamp() + 12 * 3600
                tb_put(c, f"th:{tid}:{day}", min(ts, now), "news", "THEATER",
                       {"headline": f"{names[tid]}: {v['events']} event{'s' if v['events'] != 1 else ''}"
                        + (f", {v['killed']:,} killed as reported" if v["killed"] else "") + (f", {v['strikes']} with strikes" if v["strikes"] else ""),
                        "level": "THEATER", "href": f"#theater={tid}", "theater": names[tid], **v}, now)
                n += 1
        # Piquet's status, from the log: briefs, pushes, failures, IP reputation, the search advisor, updates, traces.
        lastid = last.get("log") or 0
        rows = c.execute("SELECT id, ts, kind, name, status, summary FROM events WHERE id > ? AND kind != 'console' ORDER BY id LIMIT 5000",
                         (lastid,)).fetchall()
        for rid, ts, kind, name, status, summary in rows:
            lastid = max(lastid, rid)
            keep = (status in ("fail", "warn") or kind in ("push", "chat", "trace", "brief") or (kind == "system" and name in ("search advisor", "ip reputation", "update", "ip guard")))
            if not keep or (kind == "push" and status == "skip"):
                continue
            what = {"push": "Send", "chat": "Chat", "trace": "Trace", "brief": "Brief", "pull": "Pull", "system": "Piquet"}.get(kind, kind.title())
            href = {"push": "#dossiers", "chat": "#settings=chatbots", "trace": "#traces", "brief": "#overview"}.get(kind, "#log")
            if name == "search advisor":
                href = "#turnover=decisions"
            elif name in ("ip reputation", "ip guard"):
                href = "#settings=crawling"
            tb_put(c, f"log:{rid}", ts, "status", "STATUS", {"headline": summary[:300], "what": what, "name": name, "status": status,
                                                             "href": href, "level": "STATUS", "log": kind}, now)
            n += 1
        # Briefs built (the log has their sends; this is the brief itself, to open).
        for bid, created, k in c.execute("SELECT id, created, kind FROM briefs WHERE created >= ? ORDER BY created", (since,)):
            names_b = {"AM": "Pre-brief", "MD": "Mid-day brief", "PM": "Post-brief", "CUR": "Current brief"}
            tb_put(c, f"brief:{bid}", created, "status", "STATUS", {"headline": f"{names_b.get(k, 'Brief')} built ({bid})", "what": "Brief",
                                                                   "href": "#overview", "level": "STATUS", "status": "ok", "log": "brief"}, now)
            n += 1
        c.execute("DELETE FROM tb_items WHERE ts < ?", (now - TB_KEEP_DAYS * 86400,))
        c.execute("DELETE FROM tb_marks WHERE id NOT IN (SELECT id FROM tb_items)")
    kv_set("tb_cap", {"at": now, "log": lastid})
    return n


# ================================================================ Turnover Brief: a device's view, marks and decisions
# A device's Turnover Brief covers from when it went away (kept in tb_since until it is done) to now. The view groups
# nothing itself: the page lays items out by day, week or month from the span. Marks are per device.
def tb_since(dev):
    return (kv_get("tb_since") or {}).get(dev or "host")


def tb_open(dev, since, now=None):
    """Start (or widen) this device's Turnover Brief from since. An unfinished one is widened, never narrowed, so
    nothing waiting is lost. Returns the start used, or None when the absence was under TB_AWAY."""
    now = now or time.time()
    dev = dev or "host"
    allp = kv_get("tb_since") or {}
    cur = allp.get(dev)
    try:
        since = float(since or 0)
    except (TypeError, ValueError):
        since = 0
    if not cur and (not since or now - since < TB_AWAY):
        return None
    start = min(x for x in (cur, since) if x) if (cur or since) else now
    allp[dev] = start
    kv_set("tb_since", allp)
    return start


def tb_allowed(acc):
    """Only an Owner (the host computer included) gets the Turnover Brief; other profiles never see it open."""
    return bool(acc and acc.get("owner"))


def tb_view(dev, acc=None, now=None):
    """What this device's Turnover Brief holds: {open, since, now, items, decisions, ipr, network, owner}. Items carry
    their marks; cleared ones within TB_UNDO_DAYS come too, marked, so they can be put back."""
    now = now or time.time()
    dev = dev or "host"
    since = tb_since(dev)
    if not since:
        return {"open": False}
    try:
        tb_capture(now)
    except Exception as e:
        log(f"turnover capture: {e}")
    c = tb_db()
    marks = {r[0]: r[1:] for r in c.execute("SELECT id, read, cleared, ack FROM tb_marks WHERE dev=?", (dev,))}
    items = []
    for iid, ts, kind, level, data in c.execute("SELECT id, ts, kind, level, data FROM tb_items WHERE ts >= ? AND ts <= ? ORDER BY ts DESC LIMIT ?",
                                                (since, now + 60, TB_MAX_OPEN)):
        m = marks.get(iid) or (None, None, None)
        if m[1] and m[1] < now - TB_UNDO_DAYS * 86400:
            continue
        d = json.loads(data)
        items.append({"id": iid, "ts": ts, "kind": kind, "level": level, **d, "read": bool(m[0]), "cleared": bool(m[1]), "ack": bool(m[2])})
    owner = bool(acc and acc.get("owner"))
    dec = None
    if owner:
        try:
            from piquet.advisor import adv_view  # imported when called: defined later
            dec = adv_view(now)
        except Exception as e:
            dec = {"error": str(e), "open": [], "review": [], "history": [], "holds": []}
    try:
        r = ip_reputation(now, keep=False)
        ipr = {k: r.get(k) for k in ("score", "level", "tone", "range", "confidence", "trend", "moved", "yesterday", "reasons")}
    except Exception:
        ipr = None
    try:
        from piquet.notify import whats_changed  # imported when called: defined later
        bluf = whats_changed(since, now)["bluf"]
    except Exception:
        bluf = []
    upd = None
    if owner:
        try:
            from piquet.system import update_available, auto_update_on  # imported when called: defined later
            u = update_available()
            if u:
                upd = {**u, "auto": auto_update_on()}
        except Exception:
            upd = None
    return {"open": True, "since": since, "now": now, "items": items, "decisions": dec, "owner": owner, "ipr": ipr, "bluf": bluf, "update": upd,
            "network": tb_network(since, now), "away": TB_AWAY}


def tb_network(since, now):
    """Refusals, bot checks, drops and slower answers while away, by day: {days: {date: {...}}, hosts: [...]}."""
    days = defaultdict(lambda: {"requests": 0, "refused": 0, "checks": 0, "rate": 0, "drops": 0})
    hosts = Counter()
    try:
        c = db()
        for t, kind, site in c.execute("SELECT t, kind, site FROM refusals WHERE t >= ? AND t <= ?", (since, now)):
            d = days[datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d")]
            d["refused"] += 1
            d["checks"] += kind == "challenge"
            d["rate"] += kind == "rate"
            hosts[site] += 1
        for t, ok, err in c.execute("SELECT t, ok, err FROM netlog WHERE t >= ? AND t <= ? AND method != 'LOCAL'", (since, now)):
            d = days[datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d")]
            d["requests"] += 1
            d["drops"] += 1 if not ok and IPR_DROP.search(str(err or "")) else 0
    except sqlite3.Error:
        pass
    return {"days": dict(sorted(days.items())), "hosts": [{"host": h, "n": k} for h, k in hosts.most_common(15)],
            "answers": tb_answers(since, now)}


# Every answer other than 200 while away, by code: what it means and what can be done about it, so the owner can
# decide (leave it, fix the address, turn the source off, slow down). 304 is a feed saying nothing changed since the
# last read: healthy and cheap, unless a site answered nothing else all the time away.
TB_CODE_SAY = {
    304: ("Not modified", "The site said nothing changed since the last read, so nothing was downloaded. Healthy, and it saves data.",
          "Nothing to do. A site that answered only 304 the whole time away may have stopped posting: check it on Sources."),
    301: ("Moved for good", "The address has moved and the site points to a new one.", "Change the source's address to the new one on Sources."),
    302: ("Moved for now", "The site sent Piquet somewhere else this time.", "Usually nothing. If it goes on for days, check where it now points."),
    400: ("Bad request", "The site did not understand what Piquet asked for.", "The address or its search terms may be wrong: check the source."),
    401: ("Needs a sign-in", "The site wants a login or a key.", "Add the key under Linked services, or turn the source off."),
    403: ("Refused", "The site would not answer Piquet (a block, a bot check or paid access).", "Try Use Chrome on Sources, read it through an archived copy, or turn it off."),
    404: ("Not found", "Nothing is at that address any more.", "The feed has moved or ended: fix the address or remove the source."),
    410: ("Gone", "The site says the page was taken down for good.", "Remove the source."),
    429: ("Slow down", "The site asked Piquet to ask less often; Piquet paused it.", "Read it less often, or leave it: Piquet already waits before asking again."),
    500: ("Site error", "Something broke on the site's side.", "Usually passes. If it lasts days, turn the source off for a while."),
    502: ("Bad gateway", "A server in front of the site failed.", "Usually passes on its own."),
    503: ("Unavailable", "The site is down or too busy; Piquet paused it.", "Usually passes. Many in a row can mean a block: watch the IP estimate."),
    504: ("Timed out at the site", "A server in front of the site gave up waiting.", "Usually passes on its own."),
    0: ("No answer", "The request got no reply: a timeout, a dropped line or a name that did not resolve.", "If many sites, check the Pi's internet. If one site, it may be down or blocking."),
}


def tb_code_say(code):
    """(name, meaning, what to do) for an HTTP status, or for no answer (0)."""
    if code in TB_CODE_SAY:
        return TB_CODE_SAY[code]
    band = {3: 302, 4: 400, 5: 500}.get((code or 0) // 100)
    name, mean, do = TB_CODE_SAY[band] if band else ("Other", "An answer Piquet does not usually see.", "Look it up on the System console's network log.")
    return (f"HTTP {code}", mean, do)


def tb_answers(since, now):
    """{total, ok, codes: [{code, name, meaning, todo, n, hosts: [{host, n, ok, only}]}]}: every answer that was not
    200 while away, newest kept. A host's ok is how many 200s it gave too; only says it gave nothing but this code."""
    by = defaultdict(Counter)
    host_ok, host_all = Counter(), Counter()
    total = ok = 0
    try:
        c = db()
        for site, status, err in c.execute("SELECT site, status, err FROM netlog WHERE t >= ? AND t <= ? AND method NOT IN ('LOCAL', 'SMTP', 'GIT', 'INSTALL')",
                                           (since, now)):
            total += 1
            site = site or "?"
            host_all[site] += 1
            if status == 200:
                ok += 1
                host_ok[site] += 1
                continue
            by[int(status or 0)][site] += 1
    except sqlite3.Error:
        pass
    codes = []
    for code, hosts in by.items():
        name, mean, do = tb_code_say(code)
        codes.append({"code": code, "name": name, "meaning": mean, "todo": do, "n": sum(hosts.values()),
                      "hosts": [{"host": h, "n": k, "ok": host_ok[h], "only": k == host_all[h]} for h, k in hosts.most_common(12)],
                      "more": max(0, len(hosts) - 12)})
    codes.sort(key=lambda x: -x["n"])
    return {"total": total, "ok": ok, "codes": codes}


def tb_mark(dev, ids, what, on=True, now=None):
    """Mark items read, cleared or acknowledged (on), or take a mark back (off: Undo, or put back from cleared)."""
    if what not in ("read", "cleared", "ack"):
        raise ValueError("Unknown mark")
    now = now or time.time()
    dev = dev or "host"
    ids = [str(i) for i in (ids or [])][:TB_MAX_OPEN]
    c = tb_db()
    with c:
        for i in ids:
            c.execute("INSERT OR IGNORE INTO tb_marks(dev, id) VALUES(?, ?)", (dev, i))
            c.execute(f"UPDATE tb_marks SET {what}=? WHERE dev=? AND id=?", (now if on else None, dev, i))
            if what == "ack" and on:
                c.execute("UPDATE tb_marks SET read=COALESCE(read, ?) WHERE dev=? AND id=?", (now, dev, i))
    return len(ids)


def tb_left(dev, acc=None, now=None):
    """What still holds this device's Turnover Brief open: {unread, unacked, decisions}."""
    v = tb_view(dev, acc, now)
    if not v.get("open"):
        return {"unread": 0, "unacked": 0, "decisions": 0}
    live = [x for x in v["items"] if not x["cleared"]]
    dec = v.get("decisions") or {}
    return {"unread": sum(1 for x in live if not x["read"]), "unacked": sum(1 for x in live if x["level"] in TB_ACK and not x["ack"]),
            "decisions": len(dec.get("open") or []) + len(dec.get("review") or []) if v.get("owner") else 0}


def tb_done(dev, acc=None, now=None):
    """Finish this device's Turnover Brief when nothing holds it: every item read or cleared, Flash and Immediate
    acknowledged, and on the host and Owner devices every decision made. Raises ValueError naming what is left."""
    left = tb_left(dev, acc, now)
    if any(left.values()):
        parts = [f"{left['unread']} unread" if left["unread"] else "", f"{left['unacked']} Flash or Immediate to acknowledge" if left["unacked"] else "",
                 f"{left['decisions']} decision{'s' if left['decisions'] != 1 else ''} to make" if left["decisions"] else ""]
        raise ValueError("Still to do: " + ", ".join(p for p in parts if p) + ".")
    allp = kv_get("tb_since") or {}
    allp.pop(dev or "host", None)
    kv_set("tb_since", allp)
    return {"done": True}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
