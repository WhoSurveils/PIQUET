"""The briefs: each edition's document from the picture, its layouts, sections, maps and pictures, as a page,
a PDF and the text that goes to phones and email.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, pathlib, hashlib, html, json, math, os, re, secrets, subprocess, threading, time, zlib
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.cip import *  # noqa: F401,F403
from piquet.pages import *  # noqa: F401,F403
from piquet.reports import *  # noqa: F401,F403
from piquet.notify import *  # noqa: F401,F403
from piquet.settings import *  # noqa: F401,F403
from piquet.ink import ink_clean, ink_layer  # noqa: F401

_SHARED = set(globals())


# ================================================================ briefs

def fmt_local(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d%H%M %b").upper()


def dtg(ts):
    d = datetime.fromtimestamp(ts, TZ)
    return f"{d:%d%H%M} {d.tzname() or ''} {d:%b %y}".upper()


# The three briefs of the day, by the key used in brief_times and in each brief's id.
BRIEF_NAMES = {"AM": "Pre-brief", "MD": "Mid-day brief", "PM": "Post-brief"}


def make_brief(kind, pic=None, opts=None, due=None):
    """kind: AM, MD or PM for the scheduled briefs, or CUR for a current brief built on demand.
    A current brief gets its own id, is never pushed on its own and covers at least the last
    12 hours. It is left out of the scheduled briefs' windows and of the handoffs.
    due: the scheduled time this brief is for, which sets its id and window (yesterday's,
    when a late-evening brief is caught up after midnight)."""
    kind = kind.upper()
    cur = kind == "CUR"
    now = time.time()
    c = db()
    if cur:
        bid = datetime.fromtimestamp(now, TZ).strftime("%Y-%m-%d-%H%M-CUR")
    else:
        bid = brief_id(kind, due or datetime.fromtimestamp(now, TZ))
    prev = c.execute("SELECT id, created, data FROM briefs WHERE id != ? AND kind != 'CUR' ORDER BY created DESC LIMIT 1",
                     (bid,)).fetchone()
    start = prev[1] if prev and now - prev[1] < 36 * 3600 else now - 12 * 3600
    opts = opts or {}
    if "prev" in opts:
        # A dossier's own brief compares itself with its own last one, not the general brief.
        pv = opts["prev"]
        prev = (pv["id"], pv["created"], json.dumps(pv)) if pv else None
    if not cur and kind in brief_times():
        # A scheduled brief covers at least back to the previous brief's set time, so a brief
        # built off schedule (after an update, or by hand) does not shrink the next one.
        d = due or datetime.fromtimestamp(now, TZ)
        slot = lambda day, t: (d - timedelta(days=day)).replace(hour=int(t[:2]), minute=int(t[3:]), second=0, microsecond=0)
        mine_at = slot(0, brief_times()[kind])
        earlier = [slot(day, t).timestamp() for day in (0, 1) for t in brief_times().values() if slot(day, t) < mine_at]
        if earlier:
            start = min(start, max(earlier))
    if cur:
        start = min(start, now - 12 * 3600)
        if opts.get("hours"):
            start = now - opts["hours"] * 3600
    if opts.get("window"):
        start = opts["window"][0]
    pic = pic or analyze()
    evs = [r for r in pic["clusters"] if r["last_seen"] >= start]
    if opts.get("words"):
        rx = compile_terms(opts["words"])
        hay = pic.get("hay") or PICTURE.get("hay", {})
        evs = [r for r in evs if rx.search(r["headline"] + " " + hay.get(r["id"], ""))]
    if opts.get("flash"):
        evs = [r for r in evs if r["level"] in ("FLASH", "IMMEDIATE")]
    if opts.get("pri"):
        evs = [r for r in evs if r["level"] != "ROUTINE"]
    if opts.get("match"):
        evs = request_filter(evs, opts, pic.get("hay") or PICTURE.get("hay", {}))
    p, hay = profile(), pic.get("hay") or PICTURE.get("hay", {})
    tl = {r["id"]: tailor(r, p, hay.get(r["id"], "")) for r in evs}
    if opts.get("mine"):
        evs = [r for r in evs if tl[r["id"]]["local"] or tl[r["id"]]["pri"]]
    # The reader's priorities: Off topics leave, and the rest go in rank order, so every list
    # below (the bottom line, each zone, each region) leads with what this reader ranks highest.
    prefs = opts.get("prefs") or rank_prefs(p)
    rk = {r["id"]: rank_event(r, tl[r["id"]], prefs, hay.get(r["id"], "")) for r in evs}
    muted = sum(1 for r in evs if rk[r["id"]]["off"])
    evs = sorted((r for r in evs if not rk[r["id"]]["off"]), key=lambda r: (-rk[r["id"]]["rank"], -r["last_seen"]))
    prev_counts, prevb = {}, json.loads(prev[2]) if prev else {}
    old = prevb.get("reports") or {}
    for nid, oid in (match_prev(old, evs) if old else {}).items():
        prev_counts[nid] = old[oid]["n_sources"]
    developing = [{"id": r["id"], "delta": r["n_sources"] - prev_counts[r["id"]]}
                  for r in evs if r["id"] in prev_counts and r["n_sources"] > prev_counts[r["id"]]]
    minsrc = CFG.get("brief_min_sources", 2)
    # The bar for a brief: two outlets, Priority or The Wire by default. "all" (a request with
    # the word all, or Settings) lists every event in the window.
    every_event = opts.get("all") or notify_cfg().get("brief_bar") == "all"
    notable = evs if every_event else \
        [r for r in evs if r["n_sources"] >= minsrc or r["level"] != "ROUTINE" or r["wire"]]
    # HOMEFRONT (the "ao" list): every event that names the reader's city, state or AO places,
    # whatever the bar. CONUS ("homefront", its older name) and OCONUS ("regions") take the rest.
    ao = [r for r in evs if rk[r["id"]]["zone"] == "homefront"][:max(CFG.get("ao_items", 12), as_int(opts.get("items"), 0))]
    homefront = [r["id"] for r in notable if rk[r["id"]]["zone"] == "conus"]
    regions = defaultdict(list)
    for r in notable:
        if rk[r["id"]]["zone"] == "oconus":
            regions[(r.get("regions") or ["Global"])[0]].append(r["id"])
    changes = brief_changes(prevb, notable + ao, evs, start, now)
    wires = [json.loads(d) for (d,) in c.execute(
        "SELECT data FROM wire WHERE ts>=? ORDER BY ts", (start - 6 * 3600,)).fetchall()]
    wire_new = bool(wires)
    if not wires:
        # Every brief carries The Wire: the newest report, however old, when none fell in the window.
        wires = [json.loads(d) for (d,) in c.execute("SELECT data FROM wire ORDER BY ts DESC LIMIT 1").fetchall()]
    health = kv_get("health", {})
    d = datetime.fromtimestamp(now, TZ)
    top = min((LEVELS.index(r["level"]) for r in notable), default=3)
    n_items = as_int(opts.get("items"), 0) or CFG.get("region_items", 10)
    brief = {
        "id": bid, "kind": kind,
        "title": (ONLY_TITLES.get(opts.get("only"), "Current brief") + (f": {opts['label']}" if opts.get("label") else ""))
                 if cur else BRIEF_NAMES.get(kind, "Brief"),
        "only": opts.get("only") if cur and opts.get("only") in ONLY_TITLES else None,
        "created": now, "dtg": dtg(now), "window": [start, now], "precedence": LEVELS[top],
        "window_text": f"{dtg(start)} to {dtg(now)}",
        "counts": {"reports": sum(r["n_reports"] for r in evs), "events": len(evs),
                   "notable": len(notable),
                   "sources_up": sum(1 for h in health.values() if h.get("seeds_ok")),
                   "sources_total": len(REG.by_name)},
        "ao": [r["id"] for r in ao], "ao_label": ao_label(p), "ao_hazards": ao_hazards(p, start),
        "bluf": [r["id"] for r in notable[:CFG.get("bluf_items", 6)]],
        "priority": [r["id"] for r in notable if r["level"] != "ROUTINE"],
        "homefront": homefront[:n_items],
        "developing": developing,
        "regions": {k: v[:n_items] for k, v in regions.items()},
        "categories": dict(Counter(r["primary"] for r in evs).most_common()),
        "wire": wires, "wire_new": wire_new, "analysis": analysis_recent(c, start, now, evs), "shows": show_recent(start), "radio": radio_recent(start), "reports": {r["id"]: r for r in notable + ao},
        "rank": {r["id"]: rk[r["id"]]["rank"] for r in notable + ao},
        "zones": {r["id"]: rk[r["id"]]["zone"] for r in notable + ao}, "muted": muted,
        "prev": {"id": prev[0], "created": prev[1], "title": json.loads(prev[2]).get("title", "last brief")} if prev else None,
        "war": snapshot("War Room", war_snapshot, pic, start), "sig": snapshot("Last 24h", sig_snapshot), "cip": snapshot("CIP", cip_snapshot, start, p),
        "deps": snapshot("Deployments", deps_snapshot), "commands": snapshot("Combatant commands", coms_snapshot),
        "groups": snapshot("Groups", groups_snapshot, pic, p), "changes": changes, "kev": snapshot("KEV", kev_snapshot, start),
        "health": dict(brief_health(start, len(evs) - len(notable), every_event),
                       filtered=bool(opts.get("words") or opts.get("mine") or opts.get("flash") or opts.get("pri") or opts.get("match"))),
        "request": {k: opts[k] for k in REQ_KEEP if k in opts} if cur else None,
    }
    brief["summary"] = brief_summary(brief)
    if opts.get("save") is False:
        return brief
    with c:
        c.execute("INSERT OR REPLACE INTO briefs VALUES(?,?,?,?)",
                  (brief["id"], kind, now, json.dumps(brief)))
    log(f"brief {brief['id']}: {len(notable)} notable, {len(brief['priority'])} priority")
    try:
        from piquet.encpages import eb_build_later  # imported when called: defined later
        eb_build_later(brief)       # the encyclopedia brief (a trial), drawn beside it, never pushed
    except Exception as e:
        log(f"encyclopedia brief: {e}")
    h = brief["health"]
    record("brief", kind, "warn" if h["warn"] or not brief["reports"] else "ok",
           f"{brief['title']} built: {len(notable)} notable, {len(brief['priority'])} at Priority or above, "
           f"{len(ao)} in the AO, {h['articles']} reports in the window"
           + (", nothing new" if not brief["reports"] else ""),
           "\n".join(h["warn"]), secs=time.time() - now, brief=brief["id"], below=h["below"])
    return brief


ANALYSIS_MAX = 5


def analysis_recent(c, start, now, evs=()):
    """Up to five new reports from think tanks and conflict monitors in the window, each tied to the event it explains
    when it is one of that event's reports."""
    from piquet.pages import ANALYSIS_DOMAINS  # imported when called: defined later
    member = {}
    for r in evs:
        for m in r.get("members") or []:
            if m.get("url"):
                member[m["url"]] = r["headline"]
    out, seen = [], set()
    rows = c.execute("SELECT url, source, title, published FROM articles WHERE published>=? AND published<=? ORDER BY published DESC LIMIT 4000",
                     (start, now)).fetchall()
    for url, src, title, ts in rows:
        host = (urlparse(url).hostname or "").lower()
        name = next((n for d, n in ANALYSIS_DOMAINS.items() if host == d or host.endswith("." + d)), None)
        if not name and src in ANALYSIS_DOMAINS.values():
            name = src
        if not name or not title or title.lower() in seen:
            continue
        seen.add(title.lower())
        out.append({"source": name, "title": title, "url": url, "ts": ts, "event": member.get(url, "")})
        if len(out) >= ANALYSIS_MAX:
            break
    return out


def head_words(t):
    return {w for w in norm_title(t or "").split() if len(w) > 2 and w not in STOP}


def match_prev(old, evs):
    """{event id: the last brief's id for it}. Regrouping gives an event a new id, so the same story
    is found again by a report the two share, or failing that by a headline that says the same thing."""
    out = {r["id"]: r["id"] for r in evs if r["id"] in old}
    by_url = {m["url"]: o["id"] for o in old.values() for m in o.get("members") or [] if m.get("url")}
    by_url.update({o["headline_url"]: o["id"] for o in old.values() if o.get("headline_url")})
    taken = set(out.values())
    rest = []
    for r in evs:
        if r["id"] in out:
            continue
        hit = next((by_url[m["url"]] for m in r["members"] if m.get("url") in by_url and by_url[m["url"]] not in taken), None)
        if hit:
            out[r["id"]] = hit
            taken.add(hit)
        else:
            rest.append(r)
    words, index = {}, defaultdict(set)
    for o in old.values():
        if o["id"] not in taken:
            words[o["id"]] = head_words(o.get("headline"))
            for w in words[o["id"]]:
                index[w].add(o["id"])
    for r in rest:
        mine = head_words(r["headline"])
        best, score = None, 0.0
        for oid in {x for w in mine for x in index.get(w, ())} - taken:
            both = len(mine & words[oid])
            sc = both / max(1, min(len(mine), len(words[oid])))
            if both >= 4 and sc >= 0.6 and sc > score:
                best, score = oid, sc
        if best:
            out[r["id"]] = best
            taken.add(best)
    return out


def brief_changes(prevb, listed, evs, start, now):
    """What changed since the last brief: events new to this one, events whose precedence rose,
    events the last one listed above Routine that have had no report since, and the events
    gaining reports fastest in the last 6 hours. The same story regrouped under a new id is neither
    new nor faded."""
    old = prevb.get("reports") or {}
    if not old:
        return None
    ids = {r["id"] for r in listed}
    was = match_prev(old, evs)
    new = [r["id"] for r in listed if r["id"] not in was]
    up = [{"id": r["id"], "from": old[was[r["id"]]]["level"], "to": r["level"]} for r in listed
          if r["id"] in was and LEVELS.index(r["level"]) < LEVELS.index(old[was[r["id"]]]["level"])]
    live = set(was.values())
    faded = sorted((r for r in old.values() if r["id"] not in live and r["id"] not in ids and r["level"] != "ROUTINE"),
                   key=lambda r: (LEVELS.index(r["level"]), -r["n_sources"]))
    rising = []
    for r in listed:
        recent = sum(1 for m in r["members"] if now - (m.get("published") or 0) < 6 * 3600)
        if recent >= 3:
            rising.append({"id": r["id"], "recent": recent, "share": round(recent / max(1, r["n_reports"]), 2)})
    rising.sort(key=lambda x: (-x["recent"], -x["share"]))
    return {"prev": prevb.get("title", "last brief"), "prev_at": prevb.get("created"), "new": new, "escalated": up,
            "faded": [{"id": r["id"], "headline": r["headline"], "level": r["level"], "source": r["headline_source"],
                       "url": read_url(r), "last_seen": r["last_seen"], "posted": posted_at(r)} for r in faded[:8]],
            "n_faded": len(faded), "rising": rising[:5]}


def changes_line(b):
    """Since the last brief, in one line, or "" when there is no last brief to compare with."""
    ch = b.get("changes")
    if not ch:
        return ""
    parts = [f"{len(ch['new'])} new", f"{len(ch['escalated'])} escalated", f"{ch['n_faded']} faded"]
    if ch["rising"]:
        parts.append(f"{len(ch['rising'])} rising fast")
    return f"Since the {ch['prev'].lower()}: " + ", ".join(parts) + "."


# ---------------------------------------------------------------- news watchdog
# Between briefs, if most of the news pulls have stopped working, every dossier that takes alerts
# or briefs hears once (and again every 12 hours while it lasts), and once more when news is back,
# so silence on the phone is never mistaken for a quiet world. Piquet stopped altogether cannot say
# so itself: a scheduled brief that never arrives is the sign of that.
NEWS_WATCH = {"at": 0}


def news_down():
    """News pulls that have not worked for far longer than their schedule: (label, last worked, last error)."""
    from piquet.scheduler import paused_pulls, pull_label  # imported when called: defined later
    now, out = time.time(), []
    held = paused_pulls()
    for name in NEWS_PULLS:
        ev = sched_every(name)
        if not ev or name in held:
            continue
        ok = kv_get("ok:" + name) or 0
        if now - ok > (15 * 3600 if ev == "brief" else max(6 * 3600, 3 * ev)):
            out.append((pull_label(name), ok, (kv_get("fail:" + name) or {}).get("error", "")))
    return out


def news_watch():
    from piquet.scheduler import paused_pulls, pulls_paused  # imported when called: defined later
    from piquet.system import STARTED  # imported when called: defined later
    now = time.time()
    if now - NEWS_WATCH["at"] < 300 or now - STARTED < 1800:
        return
    NEWS_WATCH["at"] = now
    if pulls_paused():
        return  # paused by hand: no news is expected, so no warning
    on = [n for n in NEWS_PULLS if sched_every(n) and n not in paused_pulls()]
    down = news_down()
    is_down = bool(on) and (len(down) >= max(1, (len(on) + 1) // 2) or over_budget())
    st = kv_get("newswatch") or {}
    if is_down and (not st.get("down") or now - st.get("sent", 0) > 12 * 3600):
        title = f"{APP.upper()} IS NOT GETTING NEWS"
        lines = ["Briefs and alerts may be missing news until this clears."]
        if over_budget():
            lines.append(f"A data cap is reached ({budget_state()['why']}), so pulls are paused (System, Bandwidth).")
        lines += [f"{label}: last worked {stamp(ok) if ok else 'never'}" + (f". Last error: {err[:120]}" if err else "")
                  for label, ok, err in down]
        kv_set("newswatch", {"down": st.get("down") or now, "sent": now})
        record("pull", "watchdog", "warn", title.capitalize(), "\n".join(lines))
    elif not is_down and st.get("down"):
        title = f"{APP.upper()} IS GETTING NEWS AGAIN"
        lines = [f"News pulls are working again after {round((now - st['down']) / 3600, 1)} hours without them.",
                 "Anything from that time comes in with the next pulls and briefs."]
        kv_set("newswatch", {})
        record("pull", "watchdog", "ok", title.capitalize())
    else:
        return
    for d in dossiers():
        # A dossier with its own focus (a faith, a sport, a lean) is someone's reading, not the one running Piquet: it
        # gets no notices about Piquet itself; its briefs still say when news may be missing.
        if d["active"] and d["topic"] and (wants(d, "alert") or wants(d, "brief")) and not focus_on(d):
            try:
                deliver(d, "alert", title if d["format"]["heading"] == "plain" else heading(d, title, "PRIORITY"),
                        "\n".join(lines), f"{lan_url()}/#log", priority="high" if is_down else "default", pkey="notice")
            except Exception as e:
                log(f"news watchdog to {d['name']}: {e}")


def last_prebrief_start(lead_minutes=60):
    """When the most recent pre-brief hour began: the hour before the latest brief time that
    is no longer in the future, today or yesterday."""
    now = datetime.now(TZ)
    starts = [now.replace(hour=int(t[:2]), minute=int(t[3:]), second=0, microsecond=0) - timedelta(days=day, minutes=lead_minutes)
              for day in (0, 1) for t in brief_times().values()]
    return max(x for x in starts if x <= now).timestamp()


def brief_health(start, below, every_event, pulls=None):
    """What a brief was built from: how many reports came in during its window, how many events
    stayed under the bar, when the news was last pulled, and a warning for each news pull that
    failed or is overdue, or a data cap that paused them. An empty brief says why."""
    from piquet.scheduler import TASKS, pull_needed_since  # imported when called: defined later
    labels = {k: label for k, label, _, _ in USAGE_ROWS}
    warn, oks = [], []
    if over_budget():
        warn.append("The monthly data cap is reached, so scheduled updates are paused. "
                    "Raise it under Settings, Mode and data use.")
    for name, every, _ in TASKS:
        ev = every()
        # pulls: the ones this brief is built from (a dossier with its own focus names its own); else the news pulls.
        if name not in (pulls if pulls is not None else NEWS_PULLS) or not ev:
            continue
        fail = kv_get("fail:" + name) or {}
        # Before successes were recorded apart, the run stamp is the best guess.
        ok = kv_get("ok:" + name) or (0 if fail else kv_get("task:" + name) or 0)
        label = labels.get(name, name)
        oks.append(ok)
        if fail.get("at", 0) > ok and fail["at"] >= start - 3600:
            warn.append(f"{label} failed at {datetime.fromtimestamp(fail['at'], TZ):%H:%M}: {fail.get('error', '')[:120]}")
        elif ok < pull_needed_since(ev, last_prebrief_start()):
            warn.append(f"{label} is overdue, last updated " + (ago_text(ok) if ok else "never"))
    n, newest = db().execute("SELECT COUNT(*), (SELECT MAX(published) FROM articles) FROM articles WHERE published>=?",
                             (start,)).fetchone()
    return {"warn": warn, "below": below, "articles": n, "all": bool(every_event), "newest": newest,
            "news_at": min(oks) if oks and all(oks) else None}


def show_once(d, order):
    """Each event in one section only: the first one in `order` that lists it. Items are ids
    or dicts with an id. 'regions' is a dict of lists. Returns a copy."""
    d, seen = dict(d), set()

    def keep(items):
        out = []
        for x in items or []:
            i = x["id"] if isinstance(x, dict) else x
            if i not in seen:
                seen.add(i)
                out.append(x)
        return out
    for k in order:
        if k == "regions":
            d[k] = {rg: keep(v) for rg, v in sorted((d.get(k) or {}).items())}
            d[k] = {rg: v for rg, v in d[k].items() if v}
        elif k in d:
            d[k] = keep(d[k])
    return d


BRIEF_ORDER = ("bluf", "ao", "for_you", "homefront", "regions", "priority", "developing")
HANDOFF_ORDER = ("top", "carry", "for_you", "flash", "immediate", "persistent", "grew", "regions")


def unique_members(members, cap=None):
    """Reports with the same headline (a wire story run by many outlets) as one line,
    the first to run it, with the rest named in 'also'."""
    out, at = [], {}
    for m in members:
        k = norm_title(m["title"]) or m["url"]
        if k in at:
            if m["source"] not in at[k]["also"] and m["source"] != at[k]["source"]:
                at[k]["also"].append(m["source"])
            continue
        at[k] = dict(m, also=[])
        out.append(at[k])
    return out[:cap] if cap else out


def first_sentence(text, cap=300):
    t = SENT.split(clean(text))[0]
    return t if len(t) <= cap else t[:cap].rsplit(" ", 1)[0] + "..."


# Military message precedence, as prosigns: Z Flash, O Immediate, P Priority, R Routine.
PROSIGN = {"FLASH": "Z", "IMMEDIATE": "O", "PRIORITY": "P", "ROUTINE": "R"}
RULE = "=" * 34


def read_url(r):
    """The link to read an event at: its main article, or the first outlet's own page when the main
    one is a Google News redirect."""
    if "news.google.com" not in r["headline_url"]:
        return r["headline_url"]
    return next((m["url"] for m in r["members"] if "news.google.com" not in m["url"]), r["headline_url"])


def posted_at(r):
    """When the article an event links to was posted, or its latest report when that article is
    not among the members kept."""
    u = read_url(r)
    m = next((m for m in r.get("members") or [] if m.get("url") == u), None)
    return (m or {}).get("published") or r.get("last_seen") or 0


def first_by(r):
    """The outlet that reported an event first."""
    ms = [m for m in r.get("members") or [] if m.get("published")]
    return min(ms, key=lambda m: m["published"])["source"] if ms else ""


def when_text(ts):
    """A posting time to the minute in local time: 12 Oct 14:05 EDT."""
    if not ts:
        return "time unknown"
    d = datetime.fromtimestamp(ts, TZ)
    return f"{d:%d %b %H:%M} {d.tzname() or ''}".strip()


def age_text(ts, ref=None):
    """How old something was at ref (a brief's build time), in hours: the measure of how current
    a report is."""
    if not ts:
        return ""
    h = max(0.0, ((ref or time.time()) - ts) / 3600)
    return "<1h old" if h < 1 else f"{h:.0f}h old"


def ages_text(posted, latest, ref=None):
    """'31h old, latest <1h': how old the linked report is, and the newest one when it is much fresher,
    so an old headline on a story still being reported is not read as stale."""
    a = age_text(posted, ref)
    if a and latest and latest - posted >= 3 * 3600:
        a += ", latest " + age_text(latest, ref).replace(" old", "")
    return a


def stamp(ts, ref=None):
    """12 Oct 14:05 EDT: the posting's date and time, never how many hours old."""
    return when_text(ts)


# Lede clutter that is not the story: photo credits, file-photo tags, newsletter pitches.
PHOTO_CREDIT = re.compile(r"\((?:photo|image|picture|file photo|video)[^)]{0,120}\)|\b(?:Photo|Image)s?:\s[^.]{0,80}?(?:/|via )[^.]{0,60}\.?", re.I)
GIST_JUNK = re.compile(r"\s*(?:sign up|subscribe|get insights|read more|click here|follow us|download the)\b", re.I)


def gist_clean(text):
    text = ZERO_WIDTH.sub("", text)
    text = PHOTO_CREDIT.sub(" ", text)
    text = re.sub(r"^\s*FILE\s*[-—–:]\s*", "", text)
    text = re.sub(r"^\s*(?:Sign up now|Subscribe)[^A-Z]*(?:[A-Z][^.]*?developments\s+)?", "", text)
    return clean(text)


def gist(r, cap=340):
    """A few sentences on the event from its main report, or the fullest one. Empty when the
    reports carry only headlines."""
    ms = r["members"]
    main = next((m for m in ms if m["url"] == r["headline_url"] and not m["title_only"]), None) \
        or max(ms, key=lambda m: len(m["lede"] or ""))
    text = gist_clean(main["lede"] or "")
    if len(text) < 60 or norm_title(text[:len(main["title"])]) == norm_title(main["title"]) and len(text) < len(main["title"]) + 40:
        return ""
    out = ""
    for sent in SENT.split(text):
        if GIST_JUNK.match(sent):
            continue
        if out and len(out) + len(sent) > cap:
            break
        out = (out + " " + sent).strip()
    return out if len(out) <= cap + 80 else out[:cap].rsplit(" ", 1)[0] + "..."


def outlets_text(r):
    n = r["n_sources"]
    return r["headline_source"] + (f" +{n - 1} outlet{'s' if n > 2 else ''}" if n > 1 else "")


# ---------------------------------------------------------------- short links
# Links in briefs are the article's own address, tidied of tracking parameters, so they never pass
# through another site. With Markdown on, a push shows each one as "Read at <outlet>" (tappable on
# Android and the ntfy web app). short_links: true in config.local.json sends them through is.gd
# (TinyURL when is.gd is failing) instead, once per article.
SHORTENERS = (("is.gd", "https://is.gd/create.php?format=simple&url={}", r"https://is\.gd/\w+"),
              ("TinyURL", "https://tinyurl.com/api-create.php?url={}", r"https://tinyurl\.com/\w+"))
SHORT = {"off": {}, "times": []}
SHORT_PER_HOUR = 150
TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid|cmpid|ocid|smid|taid|ref|src|traffic_source|at_\w+)$", re.I)


def tidy_url(u):
    """The link without tracking parameters or a plain #anchor. Everything else is kept as written,
    so ?12345 ids, ; separators and #/hash/routes still open the same page."""
    try:
        x = urlparse(u)
    except ValueError:
        return u
    q = "&".join(part for part in x.query.split("&") if part and not TRACKING.match(part.split("=", 1)[0]))
    frag = x.fragment if x.fragment.startswith(("/", "!")) else ""
    return x._replace(query=q, fragment=frag).geturl()


def md_link(text, u):
    """A Markdown link whose text and address cannot break out of the brackets."""
    text = text.replace("[", "(").replace("]", ")")
    return f"[{text}]({u.replace(' ', '%20').replace('(', '%28').replace(')', '%29')})"


def short_url(u):
    if not u or not CFG.get("short_links", False):
        return u and tidy_url(u)
    c = db()
    row = c.execute("SELECT short FROM shortlinks WHERE url=?", (u,)).fetchone()
    if row:
        return row[0]
    now = time.time()
    SHORT["times"] = [t for t in SHORT["times"] if now - t < 3600]
    if len(SHORT["times"]) >= SHORT_PER_HOUR or BW["block"]:
        return tidy_url(u)
    for name, api, ok in SHORTENERS:
        if now < SHORT["off"].get(name, 0):
            continue
        SHORT["times"].append(now)
        try:
            req = Request(api.format(quote(tidy_url(u), safe="")), headers={"User-Agent": f"{APP}/{VERSION['commit']}"})
            with OPENER.open(req, timeout=6) as r:
                short = r.read(200).decode("utf-8", "replace").strip()
            if not re.fullmatch(ok, short):
                raise ValueError(short[:80])
        except Exception as e:
            SHORT["off"][name] = now + 600
            log(f"short links: {name} did not answer ({e}); skipped for 10 minutes")
            continue
        with c:
            c.execute("INSERT OR REPLACE INTO shortlinks VALUES(?,?,?)", (u, short, now))
        return short
    return tidy_url(u)


# ---------------------------------------------------------------- War Room and CIP in a brief

def snapshot(name, fn, *a):
    """A brief's War Room or CIP section. Odd data there costs the section, never the brief."""
    try:
        return fn(*a)
    except Exception as e:
        log(f"brief: {name} section left out: {e!r}")
        return None


SIG_FLAGS = {"unusual": "unusual", "first": "first", "quieter": "quieter"}


def sig_snapshot():
    """Every theater's last 24 hours against its usual day, for a brief's Last 24h section."""
    from piquet.signals import sig_brief  # imported when called: defined later
    return sig_brief()


def brief_sig(tid):
    from piquet.signals import sig_line  # imported when called: defined later
    return sig_line(tid)


def war_snapshot(pic, start=None):
    """The active theaters at the time of the brief, for its War Room section: the outlets' reporting,
    and what the trackers (UKMTO, MARAD, militaries' channels, loss counts) posted in the window."""
    out = []
    since = min(start or time.time() - 86400, time.time() - 12 * 3600)
    try:
        deps = dep_all()
    except Exception as e:
        log(f"brief: deployments left out of the War Room ({e})")
        deps = []
    uc = kv_get("ucdp") or {}
    for t in ((pic or {}).get("war") or {}).get("theaters", []):
        tracks, stats, n_tracks = theater_tracks(t["id"], since, 10)
        if not t.get("n_events") and not n_tracks:
            continue
        out.append({"id": t["id"], "name": t["name"], "level": t["level"], "events": t["n_events"], "outlets": t["n_sources"],
                    "trend": t.get("trend"), "recent": t.get("recent", 0),
                    "figures": list(dict.fromkeys(f["figure"] for f in t.get("figures", [])))[:3],
                    "lead": (t.get("lead") or [{}])[0].get("headline", ""), "last_seen": max(t.get("last_seen") or 0, *(p["ts"] for p in tracks[:1]), 0),
                    "leads": [{k: x.get(k) for k in ("id", "headline", "source", "level", "url", "posted", "last_seen")}
                              for x in (t.get("lead") or [])[:3]],
                    "n_tracks": n_tracks, "battle": battle_lines(t["id"]), "changes": brief_sig(t["id"]), "forces": theater_forces(t["id"], deps),
                    "ucdp": ucdp_line(ucdp_theater(next((x for x in load_theaters() if x["id"] == t["id"]), t), uc)),
                    "encounters": ec_brief_line(t["id"]),
                    "tracks": [{k: x[k] for k in ("name", "claims", "via", "ts", "title", "url")} for x in tracks],
                    "stats": [{"name": x["name"], "date": x.get("date"), "url": x.get("url"),
                               "rows": [r for r in x["rows"] if r["day"]][:6] or x["rows"][:4]} for x in stats]})
    # Theaters with outlets' reporting lead; one the trackers alone saw follows.
    out.sort(key=lambda x: (not x["events"], LEVELS.index(x["level"]) if x["level"] else 9, -x["events"], -x["n_tracks"]))
    out = pin_order(out, "war")
    return out[:8]


def ec_brief_line(tid):
    """A theater's close encounters over the last two days, for its brief lines: by pair, danger close said; "" when none."""
    try:
        from piquet.encounters import ec_summary  # imported when called: defined later
        s = ec_summary(2, tid)
    except Exception as e:
        log(f"brief: encounters left out ({e})")
        return ""
    ps = [p for p in s["pairs"] if p["n"]]
    if not ps:
        return ""
    return ("Close encounters, two days: " + "; ".join(f"{p['a']} and {p['b']} {p['n']:,}" + (f" ({p['danger']} danger close)" if p["danger"] else "") for p in ps[:4]))


def cip_snapshot(start, p):
    """S2's CIP over the brief's window (at least the last day): counts, what is near, what is new."""
    d = cip_data()
    if not d or not d.get("items"):
        return None
    since = min(start, time.time() - 86400)
    items = [i for i in d["items"] if (i.get("ts") or 0) >= since]
    here, radius = profile_point(p), max(1, as_int(p.get("radius_km"), 300))
    near = []
    if here:
        for i in items:
            if i.get("lat") is not None:
                dist = km(here, (i["lat"], i["lon"]))
                if dist <= radius:
                    near.append((round(dist), i))
    near.sort(key=lambda x: x[0])
    first_link = lambda i: (i.get("links") or [""])[0]
    new = sorted((i for i in items if i["kind"] == "incident" and (i.get("title") or "").strip().lower() not in ("", "unknown")),
                 key=lambda i: -(i.get("ts") or 0))
    # The AO is drawn to a tenth of a degree (about 10 km), no closer, since the PDF goes through ntfy.
    pts = [[round(i["lat"], 2), round(i["lon"], 2), "i" if i["kind"] == "incident" else "h"]
           for i in sorted(items, key=lambda i: i["kind"] != "incident") if i.get("lat") is not None][:600]
    # S2's mapped sites, as S2 publishes them: every one on the map by its layer, and the ones in the
    # reader's area listed with S2's own type, name and status, word for word.
    site_layers = list(dict.fromkeys(x["layer"] for x in d.get("sites") or []))
    sites = [[round(x["lat"], 2), round(x["lon"], 2), site_layers.index(x["layer"])] for x in d.get("sites") or []
             if x.get("lat") is not None]
    sites_near = sorted(([round(km(here, (x["lat"], x["lon"]))), x] for x in d.get("sites") or []
                         if here and x.get("lat") is not None and km(here, (x["lat"], x["lon"])) <= radius), key=lambda t: t[0])
    return {"at": d.get("at"), "hours": round((time.time() - since) / 3600),
            "points": pts, "here": [round(here[0], 1), round(here[1], 1)] if here else None, "radius": radius,
            "sites": sites, "site_layers": [[n, sum(1 for x in sites if x[2] == k)] for k, n in enumerate(site_layers)],
            "sites_near": [{"km": k, "layer": x["layer"], "type": x.get("type", ""), "name": x.get("name", ""),
                            "status": x.get("status", "")} for k, x in sites_near[:8]], "n_sites_near": len(sites_near),
            "incidents": sum(1 for i in items if i["kind"] == "incident"),
            "hazards": sum(1 for i in items if i["kind"] == "hazard"),
            "killed": sum(i.get("killed") or 0 for i in items), "wounded": sum(i.get("wounded") or 0 for i in items),
            "layers": Counter(i["layer"] for i in items).most_common(4),
            "near": len(near), "source": d.get("source", ""),
            "nearest": [{"km": k, "title": i["title"], "ts": i.get("ts"), "url": first_link(i)} for k, i in near[:2]],
            "latest": [{"title": i["title"], "country": i.get("country") or "", "layer": i["layer"], "ts": i.get("ts"),
                        "url": first_link(i)} for i in new[:3]]}


# ---------------------------------------------------------------- the brief as a document for the phone
# One builder lays the brief out as sections of entries, and two renderers turn that into the text
# file or the PDF attached to a push. Each event, each headline and each article link appears once:
# an event in the bottom line is not repeated under its precedence, and a War Room or Groups lead
# already in the document points to its entry instead. Every entry carries when it was posted, how
# many hours old it was when the brief was built, and its link, so it can be weighed at a glance
# and checked at the source.
#
# A layout picks the sections, their order, how much each event shows, how many other outlets'
# links it carries, the page size and how sections meet page breaks. Each dossier picks one of the
# presets or its own.

DOC_SECTIONS = {
    "bluf": ("BLUF", "Your highest ranked events"),
    "homefront": ("HOMEFRONT", "Your AO: its events and hazards"),
    "conus": ("CONUS", "The rest of the country"),
    "oconus": ("OCONUS", "Everywhere else, by region"),
    "changes": ("What changed", "New, escalated and faded since the last brief, and what is rising fastest"),
    "developing": ("Developing", "Events gaining outlets since the last brief"),
    "timeline": ("Timeline", "Every event not listed in an earlier section, newest first"),
    "war": ("War Room", "Active theaters, their lead reports and figures"),
    "sig": ("Last 24h", "Each theater's last 24 hours against its usual day: what stood out and what led it. The theaters it covers are picked in the layout; none picked, those with something unusual"),
    "groups": ("Groups", "The groups you watch, such as NATO and the UN"),
    "deps": ("Deployments", "Each nation's forces abroad and the theaters they are in or near: official counts and the news' estimates"),
    "commands": ("Combatant commands", "Each U.S. combatant command: its theaters, U.S. forces and carriers in its area, its commander and its newest release"),
    "cip": ("S2 CIP", "S2's Common Intelligence Picture: counts, what is near you, the latest"),
    "wire": ("The Wire", "S2 Underground's Wire reports and the sources they cite"),
    "shows": ("Shows", "Podcasts and channels you follow: each new episode and what it covers, with a link to the moment"),
    "radio": ("Radio", "Relevant stories heard on the stations you listen to, your area first"),
    "analysis": ("Analysis", "New reports from think tanks and conflict monitors (ISW, Crisis Group, ACLED, RUSI, IISS and others), up to five"),
    "kev": ("Exploited vulnerabilities", "CISA's newly listed known exploited vulnerabilities, with fix dates"),
    "social": ("Social", "The newest posts from the accounts you follow"),
    "traces": ("Story traces", "The stories you are tracing and how far each has spread"),
    "profiles": ("Profiles you follow", "Each profile kept updated, with the newest reports about them"),
    "front": ("Front page", "One page at a glance: the bottom line, the counts and the three top events"),
    "prio": ("Your priorities", "Your area and what you rank High or Top, on one page"),
    "articles": ("Articles by rank", "Every other event in columns, each with the outlets reporting it"),
    "picks": ("Its picks", "A dossier with its own focus: a heading for each faith, sport, lean, topic and its words"),
    "today": ("Today", "A dossier following a faith: the day's feast and readings, the Hebrew or Islamic date, a verse"),
    "desk": ("From the editor", "Articles you wrote"),
    "tearline": ("Beyond the tear line", "Always last: Priority and higher, heavy coverage, your area, your priorities and growing stories that no section above has room for"),
}
# A handoff's own sections, which only a handoff has.
HANDOFF_SECTIONS = {
    "h_top": ("Bottom line", "The period's top events"), "h_carry": ("Still reporting", "Running at the end of the period"),
    "h_you": ("For you", "Your area and priorities"), "h_flash": ("Flash and Immediate", "The period's highest precedence"),
    "h_war": ("Theaters", "Each theater over the period"),
    "h_coms": ("Commands", "Each area command's Flash and Immediate events"), "h_groups": ("Groups", "Each group's Flash and Immediate events"),
    "h_un": ("At the UN", "The Security Council's topics in the period"),
    "h_long": ("Longest running", "In the most briefs"),
    "h_wire": ("The Wire in this period", "S2 Underground's Wire reports"),
    "h_intel": ("S2 Intel Update", "Their weekly video briefing"),
}
DOC_SECTIONS.update(HANDOFF_SECTIONS)
EVENT_SECTIONS = ("bluf", "homefront", "conus", "oconus", "developing", "timeline", "front", "prio", "articles", "picks")
# The general picture's own sections, which a dossier with its own focus has nothing for.
GENERAL_SECTIONS = ("war", "sig", "groups", "cip", "wire", "shows", "radio", "kev", "social", "traces", "profiles")
# Page sizes: name, width and height in mm, body type in pt, and the margins (top, sides, bottom) in mm.
PDF_PAGES = {"phone": ("Phone (narrow)", 110, 196, 9.4, (8, 7, 6)), "a5": ("A5", 148, 210, 9.6, (10, 10, 7)),
             "a4": ("A4", 210, 297, 10, (13, 14, 9)), "letter": ("US Letter", 215.9, 279.4, 10, (13, 14, 9))}
DOC_DETAILS = {"mixed": "Full for Flash, Immediate and the top of each section; compact for the rest",
               "full": "Every event in full: summary, figures and other outlets",
               "compact": "Headline, where, times and links",
               "headline": "One line each: headline, age and link"}
DOC_BREAKS = {"flow": "Sections run on; one that reaches the foot of a page carries on under its heading on the next. "
                      "An entry that nearly fits the space left is set a little smaller to fill it, never split",
              "section": "Every section starts on a new page, so short ones leave the rest of their page blank",
              "fit": "A section is kept whole where it fits, or moved whole to the next page when little room is left "
                     "(shrunk to 75% if need be); a longer one starts where it is and carries on under its heading"}
DOC_ORDERS = {"rank": "Your rank order", "newest": "Newest first, by posting time"}
DOC_LAYOUTS = {
    # The default. One page each, in order, as many pages as the brief holds (a layout may still set pages_max):
    # what a page lists, the pages after it leave out.
    "piquet": {"label": "Piquet", "about": "A front page at a glance, then one page each for your priorities, the War Room "
                                          "with its map and S2's CIP with its map, then The Wire, Shows, exploited vulnerabilities and the articles by rank in columns.",
               "sections": ["front", "prio", "war", "cip", "wire", "shows", "radio", "kev", "analysis", "articles"], "page": "phone", "detail": "mixed", "sources": 0,
               "breaks": "fit", "order": "rank", "paged": True},
    "smart": {"label": "Smart", "about": "Set for you from each brief: the front page and what changed, then home, CONUS and OCONUS, then Groups, the War Room and CIP, then the feeds, "
                                         "each sized to what it holds, at one comfortable type size. US Letter.",
              "sections": ["today", "front", "changes", "picks", "prio", "homefront", "conus", "oconus", "developing", "groups", "war", "sig", "deps", "cip", "wire", "social", "traces", "shows", "radio", "kev", "analysis", "articles"],
              "page": "letter", "detail": "mixed", "sources": 2, "breaks": "fit", "order": "rank", "smart": True},
    "standard": {"label": "Standard", "about": "The bottom line, your area, CONUS and OCONUS, then the War Room, Groups, CIP and The Wire.",
                 "sections": ["bluf", "changes", "homefront", "conus", "oconus", "developing", "war", "groups", "cip", "wire", "shows", "radio", "kev", "analysis"],
                 "page": "phone", "detail": "mixed", "sources": 2, "breaks": "fit", "order": "rank"},
    "chronological": {"label": "Chronological", "about": "Every event in one list, newest first, then the War Room, Groups, CIP and The Wire.",
                      "sections": ["changes", "timeline", "war", "groups", "cip", "wire", "shows", "radio", "kev", "analysis"],
                      "page": "phone", "detail": "compact", "sources": 1, "breaks": "flow", "order": "newest"},
    "theaters": {"label": "Theaters first", "about": "The War Room, Groups and CIP lead, then the events.",
                 "sections": ["sig", "war", "deps", "groups", "cip", "bluf", "changes", "homefront", "conus", "oconus", "wire", "shows", "radio", "kev", "analysis"],
                 "page": "phone", "detail": "mixed", "sources": 2, "breaks": "fit", "order": "rank"},
    "flash": {"label": "Flash card", "about": "A page or two: the BLUF, your area, the War Room, The Wire and exploited vulnerabilities, one line each with its age and link.",
              "sections": ["bluf", "changes", "homefront", "war", "wire", "shows", "radio", "kev", "analysis"], "page": "phone", "detail": "headline", "sources": 0,
              "breaks": "fit", "order": "rank"},
    "analyst": {"label": "Analyst", "about": "Everything in full on A4, up to 5 other outlets an event.",
                "sections": ["bluf", "changes", "homefront", "conus", "oconus", "developing", "timeline", "war", "groups", "cip", "wire", "shows", "radio", "kev", "analysis"],
                "page": "a4", "detail": "full", "sources": 5, "breaks": "flow", "order": "rank"},
    "publication": {"label": "Publication", "about": "Set for paper: a nameplate with its volume and issue, columns, serif type, marks that "
                                                     "read in black and white with little ink, and web addresses printed under the stories. US Letter, or A4 outside the US.",
                    "sections": ["bluf", "changes", "homefront", "conus", "oconus", "developing", "war", "groups", "cip", "wire", "shows", "radio", "kev", "analysis"],
                    "page": "letter", "detail": "mixed", "sources": 1, "breaks": "flow", "order": "rank", "print": True,
                    "views": {"conus": "columns", "oconus": "columns", "developing": "columns", "shows": "columns", "radio": "columns"}},
}
# What goes with any layout, preset or custom: the covers, the tones and the editorial plan.
LAYOUT_FINISH = ("sig", "cover", "back", "cover_toc", "cover_about", "back_even", "calm", "mag_pics", "blurb", "tones", "tear", "tear_off", "plan",
                 "foot", "articles", "desk", "mast", "sign", "affs", "logo", "fav", "solo", "extra", "special", "maps", "graphics", "enc", "type", "pal", "theme", "fsz",
                 "feature")
LAYOUT_KEYS = ("sections", "page", "detail", "sources", "breaks", "order", "modes", "sizes", "views", "joins", "alone") + LAYOUT_FINISH
# The front and back of a printed brief, chosen apart so any cover goes with any back. "map" is the
# cover every brief had before there was a choice, and a stored True still means it.
DOC_COVERS = {"map": "Situation map", "magazine": "Magazine", "contents": "Contents", "title": "Title page",
              "broadsheet": "Broadsheet", "report": "Report", "poster": "Poster"}
DOC_BACKS = {"end": "End mark", "colophon": "Colophon",
             "notes": "Notes page", "map": "World map"}
# A tone for the whole brief ("*"), the cover, the back, a section or one block on an editorial page.
DOC_TONES = {"bw": "Black and white", "inv": "White on black"}
# An editorial plan: pages of a 12 by 24 grid, each block placed by hand. A story block is a slot,
# the nth entry of a section, so the arrangement holds from one brief to the next with new stories in
# it. What a story's reader wrote, or that it is left out, goes by the story's own key and stays with
# it. Whatever no block holds runs on after the plan's pages, so nothing is lost to the plan.
# Pages and blocks an editorial can hold: room for a magazine of a hundred pages, kept only as a guard against a runaway file.
PLAN_COLS, PLAN_ROWS, PLAN_PAGES, PLAN_BLOCKS, PLAN_AUTO_PAGES = 12, 24, 200, 6000, 200
# Besides slots, a block can be a whole section ("part"), read through its look; an open spot waiting to
# be filled ("slot"); or a piece of furniture: a picture, contents, the numbers, a sealed message, the
# sign-off, the affiliates, or the people behind the issue.
PLAN_KINDS = ("head", "sec", "item", "map", "text", "art", "part", "slot", "pic", "toc", "nums", "seal", "sign", "aff", "who", "card", "mast", "heat", "track", "vote", "cal", "dep", "board", "rep", "prof", "info", "rel", "com", "tmap", "bal", "gfx", "ink")
# One piece of a cover or a page's furniture, live for each issue: what it shows is picked from these.
INFO_KINDS = {"name": "Publication name", "tag": "Tagline", "kicker": "Brief name", "strip": "Issue line", "date": "Date",
              "dtg": "Precedence and time", "window": "Period covered", "lead": "Lead headline", "lines": "Top stories",
              "stories": "Top stories with summaries", "summary": "Bottom line", "pic": "Lead picture", "table": "Issue details",
              "special": "Special edition line", "logo": "Logo", "disclaimer": "Disclaimer"}
# The cover templates as arrangements of blocks on the 12 by 24 grid, for editing a cover piece by piece.
_ib = lambda what, x, y, w, h, **v: {"k": "info", "x": x, "y": y, "w": w, "h": h, "v": {"what": what, **v}}
COVER_PLANS = {
    "magazine": [_ib("strip", 0, 0, 12, 1), _ib("name", 0, 1, 12, 3), _ib("pic", 0, 4, 12, 11), _ib("kicker", 0, 15, 12, 1),
                 _ib("lead", 0, 16, 12, 4), _ib("lines", 0, 20, 12, 4, n=3)],
    "broadsheet": [_ib("name", 0, 0, 12, 3), _ib("strip", 0, 3, 12, 1), _ib("lead", 0, 4, 12, 3), _ib("summary", 0, 7, 12, 4),
                   _ib("stories", 0, 11, 12, 13, n=4)],
    "title": [_ib("logo", 4, 3, 4, 5), _ib("name", 0, 8, 12, 4), _ib("kicker", 0, 13, 12, 2), _ib("date", 0, 15, 12, 1)],
    "contents": [_ib("name", 0, 0, 12, 3), _ib("tag", 0, 3, 12, 1), _ib("strip", 0, 4, 12, 1), {"k": "toc", "x": 0, "y": 6, "w": 12, "h": 15, "title": "In this issue"},
                 _ib("window", 0, 22, 12, 1)],
    "poster": [_ib("name", 0, 0, 12, 6), _ib("tag", 0, 6, 12, 2), _ib("kicker", 0, 13, 12, 2), _ib("lead", 0, 15, 12, 9)],
    "report": [_ib("logo", 0, 0, 2, 3), _ib("name", 2, 0, 10, 2), _ib("tag", 2, 2, 10, 1), _ib("dtg", 0, 3, 12, 2), _ib("table", 0, 5, 12, 5),
               _ib("lines", 0, 10, 12, 6, n=3, lead=True), {"k": "toc", "x": 0, "y": 16, "w": 12, "h": 6, "title": "Contents"}, _ib("disclaimer", 0, 22, 12, 2)],
    "map": [_ib("logo", 0, 0, 2, 3), _ib("name", 2, 0, 10, 2), _ib("tag", 2, 2, 10, 1), _ib("dtg", 0, 3, 12, 2), _ib("table", 0, 5, 12, 4),
            {"k": "heat", "x": 0, "y": 9, "w": 12, "h": 8}, _ib("lines", 0, 17, 12, 5, n=3, lead=True), _ib("disclaimer", 0, 22, 12, 2)],
}
# A card shows one thing, or part of one: a story, a theater or the editor's own words. One story can
# have as many cards as the editor likes, a headline here, its picture there, its text on another page.
CARD_TYPES = {"article": "Article with image", "headline": "Headline", "text": "Text", "image": "Image", "link": "Link", "stats": "Stats", "quote": "Quote", "meta": "Time and place"}
# How an article card is set: where its picture goes and how much of the width or height it takes, how
# much of the story it tells, and which of its parts are left off. A look is a ready-made set of these.
CARD_IMG_SPOTS = {"top": "On top", "left": "Left", "right": "Right", "bottom": "Below", "none": "No image"}
CARD_IMG_SIZES = {25: "¼", 33: "⅓", 50: "½", 66: "⅔"}
CARD_LENGTHS = {"none": "Headline only", "line": "One line", "short": "Short summary", "long": "Long summary", "full": "Everything"}
CARD_PARTS = {"mark": "Precedence", "head": "Headline", "by": "Source", "meta": "Time and place", "text": "Summary", "stats": "Stats", "link": "Link"}
CARD_LOOKS = {
    "hero": {"label": "Image on top", "set": {"ip": "top", "is": 50, "len": "short", "off": []}},
    "side": {"label": "Image left", "set": {"ip": "left", "is": 33, "len": "short", "off": []}},
    "sider": {"label": "Image right", "set": {"ip": "right", "is": 33, "len": "short", "off": []}},
    "foot": {"label": "Image below", "set": {"ip": "bottom", "is": 50, "len": "short", "off": []}},
    "story": {"label": "Text only", "set": {"ip": "none", "is": 33, "len": "long", "off": []}},
    "brief": {"label": "Brief", "set": {"ip": "none", "is": 33, "len": "line", "off": ["by", "meta", "stats", "link"]}},
    "head": {"label": "Headline", "set": {"ip": "none", "is": 33, "len": "none", "off": ["by", "meta", "stats", "link"]}},
    "long": {"label": "Long read", "set": {"ip": "top", "is": 33, "len": "full", "off": []}},
}
# A text box as the editor types it: plain, or set as a heading, a subheading or a caption.
TEXT_STYLES = {"": "Note", "body": "Body", "head": "Heading", "sub": "Subheading", "cap": "Caption"}
TEXT_ALIGN = {"": "Left", "center": "Centre", "right": "Right"}
# A text box's own type: the family over its style's, bold, italic, a colour and a fill behind it.
TEXT_FONTS = {"": "Style's own", "serif": "Serif", "sans": "Sans", "mono": "Mono"}
TEXT_FONT_CSS = {"serif": "'Liberation Serif','DejaVu Serif',Georgia,serif", "sans": "'Liberation Sans','DejaVu Sans',Arial,sans-serif", "mono": "'DejaVu Sans Mono','Liberation Mono',monospace"}
# Where a cropped picture keeps its middle, and how a story's link shows.
IMG_FOCUS = {"": "Centre", "top": "Top", "bottom": "Bottom", "left": "Left", "right": "Right"}
LINK_LOOKS = {"": "Underlined", "button": "Button", "qr": "QR code", "none": "No link"}
# Type that ships with Piquet (web/fonts, SIL Open Font License), so a PDF looks the same on every machine:
# each family with its weights. "" for a role keeps the type the layout was drawn with.
FONTS = {"serif": ("Source Serif", "source-serif-4", ("400-normal", "700-normal", "400-italic")),
         "sans": ("Inter", "inter", ("400-normal", "700-normal")),
         "narrow": ("Archivo Narrow", "archivo-narrow", ("400-normal", "700-normal")),
         "slab": ("Zilla Slab", "zilla-slab", ("400-normal", "700-normal")),
         "display": ("Playfair Display", "playfair-display", ("400-normal", "700-normal")),
         "mono": ("IBM Plex Mono", "ibm-plex-mono", ("400-normal", "700-normal")),
         "type": ("Courier Prime", "courier-prime", ("400-normal", "700-normal"))}
FONT_ROLES = {"title": "Titles", "head": "Headlines", "body": "Body", "label": "Labels and figures"}
PAL_KEYS = {"ink": "Ink", "paper": "Paper", "accent": "Accent"}
HEX_RX = re.compile(r"#[0-9a-fA-F]{6}")
PAGE_MARGINS = {"": "As set", "narrow": "Narrow", "wide": "Wide", "none": "None"}
FIG_LOOKS = {"": "Tiles", "row": "One row", "bar": "Bar only"}
# Ready-made looks: type for each role, the palette, and a tone for the whole issue.
THEMES = {
    "briefing": {"label": "Briefing", "type": {}, "pal": {}, "tone": ""},
    "newspaper": {"label": "Newspaper", "type": {"title": "display", "head": "serif", "body": "serif", "label": "sans"}, "pal": {"ink": "#111111", "accent": "#111111"}, "tone": ""},
    "magazine": {"label": "Magazine", "type": {"title": "display", "head": "display", "body": "sans", "label": "sans"}, "pal": {"accent": "#B3261E"}, "tone": ""},
    "modern": {"label": "Modern", "type": {"title": "sans", "head": "sans", "body": "sans", "label": "narrow"}, "pal": {"accent": "#1D5FA8"}, "tone": ""},
    "field": {"label": "Field report", "type": {"title": "slab", "head": "slab", "body": "serif", "label": "mono"}, "pal": {"ink": "#1E2A1E", "paper": "#F7F5EE", "accent": "#4B5D2E"}, "tone": ""},
    "night": {"label": "Night", "type": {}, "pal": {"ink": "#E8ECF2", "paper": "#10161F", "accent": "#7FB2FF"}, "tone": ""},
    "print": {"label": "Print saver", "type": {}, "pal": {"ink": "#000000", "paper": "#FFFFFF", "accent": "#000000"}, "tone": "bw"},
    "typewriter": {"label": "Typewriter", "type": {"title": "type", "head": "type", "body": "type", "label": "type"}, "pal": {"ink": "#1A1A1A"}, "tone": ""},
}




def text_box_css(v):
    """A text block's own settings as inline style: alignment, family, weight, slant, colour and fill."""
    out = [f"text-align:{v['al']}" if v.get("al") else "", f"--tf:{TEXT_FONT_CSS[v['ff']]}" if v.get("ff") in TEXT_FONT_CSS else "",
           "--tw:700" if v.get("b") else "", "--ts:italic" if v.get("it") else "", f"color:{v['c']}" if v.get("c") else "",
           f"background:{v['f']}" if v.get("f") else ""]
    return ";".join(x for x in out if x)
def clean_type(t):
    t = t if isinstance(t, dict) else {}
    return {k: t[k] for k in FONT_ROLES if t.get(k) in FONTS}


# Text sizes by role, as a percentage of each one's drawn size: the editor's to set in Design, Style, for editorials
# and dossier attachments alike. A role's text scales with it; a block that fits its text to its space keeps it
# fitted, the sized role taking more or less of it.
FSZ_ROLES = {"toc": ("Contents", ".toc"), "sec": ("Section headings", ".sh h2"),
             "head": ("Headlines", ".sty h3,.cd h3,.art h3,.cil1"), "body": ("Body text", ".edt p,.sty p,.cd p,.art p"),
             "label": ("Labels and bylines", ".meta,.by,.st,.cik,.cit,.cid")}
FSZ_MIN, FSZ_MAX = 70, 160


def clean_fsz(s):
    s = s if isinstance(s, dict) else {}
    out = {}
    for k in FSZ_ROLES:
        v = as_int(s.get(k), 100)
        v = max(FSZ_MIN, min(FSZ_MAX, v))
        if v != 100:
            out[k] = v
    return out


def clean_pal(p):
    p = p if isinstance(p, dict) else {}
    out = {k: p[k].upper() for k in PAL_KEYS if isinstance(p.get(k), str) and HEX_RX.fullmatch(p[k])}
    lv = p.get("lv") if isinstance(p.get("lv"), dict) else {}
    lv = {k: v.upper() for k, v in lv.items() if k in LEVELS and isinstance(v, str) and HEX_RX.fullmatch(v)}
    return {**out, **({"lv": lv} if lv else {})}


def clean_theme(x, cur=None):
    """A theme as saved or imported: a name, type for each role, a palette and a tone."""
    x = x if isinstance(x, dict) else {}
    return {"id": re.sub(r"[^\w-]", "", str(x.get("id") or (cur or {}).get("id") or "")) [:30] or "t" + secrets.token_hex(4),
            "label": clean(str(x.get("label") or x.get("name") or "My theme"))[:60], "type": clean_type(x.get("type")), "pal": clean_pal(x.get("pal")),
            "tone": x.get("tone") if known(x.get("tone"), DOC_TONES) else ""}


_FONT_DATA = {}


def font_face(key):
    """@font-face rules for one family, its files set inline so the page stands on its own."""
    if key not in _FONT_DATA:
        fam, stem, files = FONTS[key]
        rules = []
        for f in files:
            w, st = f.split("-")
            try:
                with open(os.path.join(ROOT, "web", "fonts", f"{stem}-{f}.woff2"), "rb") as fh:
                    data = base64.b64encode(fh.read()).decode()
            except OSError:
                continue
            rules.append(f"@font-face{{font-family:'P {fam}';font-style:{st};font-weight:{w};font-display:block;src:url(data:font/woff2;base64,{data}) format('woff2')}}")
        _FONT_DATA[key] = "".join(rules)
    return _FONT_DATA[key]


def font_stack(key):
    fam = FONTS[key][0]
    back = {"serif": SERIF, "display": SERIF, "slab": SERIF, "mono": "monospace", "type": "'Courier New',monospace"}.get(key, "sans-serif")
    return f"'P {fam}',{back}"


def look_css(lay, blocks=(), edit_=False):
    """The type, the palette and each block's own font and colours, over the layout's CSS."""
    t, p = lay.get("type") or {}, lay.get("pal") or {}
    used = set(t.values()) | {b.get("fn") for b in blocks if b.get("fn") in FONTS}
    css = "".join(font_face(k) for k in sorted(used))
    sel = {"body": "body,.edt p,.sty p,.cd p,.art p",
           "title": ".cxn,.cin,.cvn,.np h1,.mst .cxn,.edt[data-st=head] p",
           "head": "h1,h2,h3,.cil1,.cili li,.cist b,.sty h3,.cd h3,.art h3,.edt[data-st=sub] p",
           "label": ".cik,.cit,.cid,.cxr,.lv span,.badge,.mk,.meta,.by,small,.st,.cidtg span,.sh h2"}
    for role, key in t.items():
        css += f"{sel[role]}{{font-family:{font_stack(key)}!important;font-stretch:normal}}"
    for role, pct in clean_fsz(lay.get("fsz")).items():
        css += f"{FSZ_ROLES[role][1]}{{zoom:{pct / 100:g}}}"
    if p.get("ink"):
        css += f"body,h1,h2,h3,h4,.cil1,.cin,.cxn,.cd h3,.sty h3{{color:{p['ink']}}}.cxr,.citb th{{border-color:{p['ink']}}}"
    if p.get("paper"):
        # In the editor a block's pale wash would hide light ink on dark paper, so it takes the paper's colour.
        dark = sum(int(p["paper"][i:i + 2], 16) * w for i, w in ((1, .299), (3, .587), (5, .114))) < 110 if re.fullmatch(r"#[0-9A-Fa-f]{6}", p["paper"]) else False
        # The logo and the favicon are dark ink; on dark paper they turn light, their red kept.
        css += "img.lg,.fend,.fendx img,.fendp img,.fmk{filter:invert(1) hue-rotate(180deg)}" if dark else ""
        css += (f".page{{background:{p['paper']}!important}}.cidtg{{background:transparent}}"
                + (f".edb:not(.empty):not(.pend){{background:{p['paper']}}}" if edit_ else f"body{{background:{p['paper']}}}"))
    if p.get("accent"):
        css += f"a{{color:{p['accent']}}}.cbtn{{background:{p['accent']}}}"
    for b in blocks:
        rule = (f"font-family:{font_stack(b['fn'])};" if b.get("fn") in FONTS else "") + (f"color:{b['col']};" if b.get("col") else "") \
            + (f"background:{b['bgc']}!important;" if b.get("bgc") else "")
        if rule:
            css += f".edb[data-id=\"{b['id']}\"]{{{rule}}}" + (f".edb[data-id=\"{b['id']}\"] *{{color:inherit}}" if b.get("col") else "")
    return css


def run_after_fonts(js, keys):
    """The page's scripts, set to run once the bundled type has loaded, so every measure is taken in it."""
    if not keys:
        return js
    want = json.dumps([f"{f.split('-')[1]} {f.split('-')[0]} 16px 'P {FONTS[k][0]}'" for k in sorted(keys) for f in FONTS[k][2]])
    return ("(function(){var go=function(){" + js + "};if(!document.fonts||!document.fonts.load){go();return;}"
            "Promise.all(" + want + ".map(function(f){return document.fonts.load(f).catch(function(){});})).then(go,go);})();")


def pal_levels(html_, lay):
    """The palette's colour for each precedence, everywhere the page sets one."""
    lv = (lay.get("pal") or {}).get("lv") or {}
    for k, v in lv.items():
        if LEVEL_COLOR.get(k) and v != LEVEL_COLOR[k]:
            html_ = html_.replace(LEVEL_COLOR[k], v)
    return html_
LOOK_SORTS = {"": "As ranked", "new": "Newest first", "old": "Oldest first", "az": "A to Z"}
# What a page is. Its type sets its first layouts and what it starts with; nothing about it is fixed.
PAGE_TYPES = {"cover": "Cover page", "contents": "Contents page", "article": "Article page", "expose": "Exposé", "section": "Section page",
              "people": "People page", "affiliates": "Affiliates page", "infographic": "Infographic page", "back": "Back cover"}
PAGE_SPAN = 4
# How wide a story sits in a section block, in the block's columns; "full" takes the whole row.
STORY_SIZES = {"": "Fit", "2": "Wide", "3": "Wider", "full": "Whole row"}
# A source a page can draw on that is not a section of a brief.
SOURCE_EXTRA = {"summary": "Bottom line", "desk": "My articles", "elex": "Election results", "cal": "Coming up", "dep": "Deployments", "com": "Commands", "bal": "Military balance", "board": "Cork board", "rep": "Report", "prof": "Profile"}
PLAN_TILT = 45
LOOK_TEXTS = {"auto": "With the detail", "none": "No text", "line": "One line", "short": "A line or two", "full": "Whole summary"}
LOOK_FRAMES = {"": "Plain", "rule": "Rule above", "box": "Box", "shade": "Shaded"}
# Where a block's stories sit in it: filling it card by card, or at its top, middle or foot with the room left around them.
LOOK_ALIGNS = {"": "Fill", "top": "Top", "middle": "Middle", "bottom": "Bottom"}
# The order an issue reads best in: the opening, home and abroad together, the major powers together, then the feeds.
SECTION_FLOW = ("today", "front", "changes", "bluf", "picks", "prio", "homefront", "conus", "oconus", "developing", "groups", "war", "cip", "timeline",
                "wire", "social", "traces", "profiles", "shows", "radio", "kev", "analysis", "articles", "desk", "tearline", "h_top", "h_you", "h_flash", "h_carry", "h_grew", "h_long", "h_regions", "h_names", "h_war", "h_coms", "h_groups", "h_un", "h_wire", "h_intel")
# How each kind of section is set by Auto: the news in summaries, the powers with their figures, the feeds as tight lists.
SECTION_ROLE = {**dict.fromkeys(("front", "bluf", "prio", "picks", "homefront", "conus", "oconus", "developing", "h_top", "h_you", "h_flash", "h_carry", "h_grew", "h_long", "h_regions"), "news"),
                **dict.fromkeys(("groups", "war", "cip", "changes", "today", "h_war", "h_names", "h_coms", "h_groups", "h_un"), "power")}
# Sections whose entries say nothing without their lines: Auto never sets them as bare headlines.
SECTION_FACTS = ("kev",)
# Sections that read as a pair, and sit side by side when both are short.
SECTION_PAIRS = (("conus", "oconus"), ("groups", "war"), ("wire", "social"), ("shows", "radio"), ("front", "changes"))
LOOK_DEFAULT = {"mode": "regular", "view": "auto", "cols": 0, "n": 0, "text": "auto", "links": True, "stats": True, "meta": True,
                "marks": True, "head": True, "map": True, "lead": False, "frame": "", "align": "", "cont": False, "skip": False, "fit": False,
                # "ro": what does not fit runs on without the editor asking each time.
                "ro": False}
# What a section can look like, ready made. "for" says which sections each suits: events, or the
# theaters, groups and other entries that are not events.
SECTION_LOOKS = {
    "headlines": {"label": "Headlines", "for": "any", "img": False, "set": {"mode": "slim", "text": "none", "view": "list", "cols": 1, "stats": False, "lead": False}},
    "briefing": {"label": "Briefing", "for": "any", "img": False, "set": {"mode": "regular", "text": "short", "view": "auto", "cols": 0, "stats": True, "lead": False}},
    "feature": {"label": "Lead story", "for": "event", "img": True, "set": {"mode": "half", "text": "full", "view": "columns", "cols": 0, "stats": True, "lead": True}},
    "cards": {"label": "Picture cards", "for": "event", "img": True, "set": {"mode": "regular", "text": "short", "view": "columns", "cols": 0, "stats": False, "lead": False}},
    "links": {"label": "Link list", "for": "any", "img": False, "set": {"mode": "slim", "text": "none", "view": "list", "cols": 1, "stats": False, "links": True, "meta": False, "marks": False, "lead": False}},
    "figures": {"label": "Figures", "for": "stat", "img": False, "set": {"mode": "regular", "text": "none", "view": "columns", "cols": 0, "stats": True, "links": False, "lead": False}},
    "analyst": {"label": "Analyst", "for": "any", "img": False, "set": {"mode": "analyst", "text": "full", "view": "list", "cols": 1, "stats": True, "links": True, "meta": True, "marks": True, "lead": False}},
}
# A page's ready-made layouts: each a list of (column, row, wide, tall) on the grid, filled in reading order.
PAGE_PRESETS = {
    "full": ("Whole page", [(0, 0, 12, 24)]),
    "stack2": ("Two rows", [(0, 0, 12, 12), (0, 12, 12, 12)]),
    "lead2": ("Lead and foot", [(0, 0, 12, 16), (0, 16, 12, 8)]),
    "cols2": ("Two columns", [(0, 0, 6, 24), (6, 0, 6, 24)]),
    "side": ("Sidebar right", [(0, 0, 8, 24), (8, 0, 4, 24)]),
    "sidel": ("Sidebar left", [(0, 0, 4, 24), (4, 0, 8, 24)]),
    "cols3": ("Three columns", [(0, 0, 4, 24), (4, 0, 4, 24), (8, 0, 4, 24)]),
    "stack3": ("Three rows", [(0, 0, 12, 8), (0, 8, 12, 8), (0, 16, 12, 8)]),
    "lead12": ("Lead over two", [(0, 0, 12, 13), (0, 13, 6, 11), (6, 13, 6, 11)]),
    "two1": ("Two over one", [(0, 0, 6, 11), (6, 0, 6, 11), (0, 11, 12, 13)]),
    "mside": ("Main and two side", [(0, 0, 8, 24), (8, 0, 4, 12), (8, 12, 4, 12)]),
    "grid4": ("Four squares", [(0, 0, 6, 12), (6, 0, 6, 12), (0, 12, 6, 12), (6, 12, 6, 12)]),
    "lead3": ("Lead over three", [(0, 0, 12, 13), (0, 13, 4, 11), (4, 13, 4, 11), (8, 13, 4, 11)]),
    "feat3": ("Main and three side", [(0, 0, 8, 24), (8, 0, 4, 8), (8, 8, 4, 8), (8, 16, 4, 8)]),
    "grid6": ("Six squares", [(0, 0, 6, 8), (6, 0, 6, 8), (0, 8, 6, 8), (6, 8, 6, 8), (0, 16, 6, 8), (6, 16, 6, 8)]),
    "front": ("Front page", [(0, 0, 12, 9), (0, 9, 8, 15), (8, 9, 4, 8), (8, 17, 4, 7)]),
    "grid9": ("Nine squares", [(x, y, 4, 8) for y in (0, 8, 16) for x in (0, 4, 8)]),
}
# Who wrote a comment or a block, and what kind of remark it is.
NOTE_VERBS = ("Note", "Comment", "Assessment", "Correction", "Update")
PERSON_ROLES = ("Author", "Editor", "Analyst", "Team", "Contributor")
PEOPLE_MAX, PERSON_IMG_MAX = 60, 170_000
LOGO_DEFAULT = "piquet"
LOGOS = {"piquet": "Piquet"}  # the one logo (web/logo.svg); a layout picks it or None
PUB_KINDS = {"publication": "Publication", "update": "Intel update", "handoff": "Handoff", "magazine": "Magazine", "blank": "Blank"}
PLAN_DETAILS = {"": "Fit", "headline": "Headline", "summary": "With summary", "full": "Everything"}
PLAN_SIZES = {0: "Fit to card", 40: "40%", 50: "50%", 60: "60%", 70: "70%", 85: "85%", 100: "100%", 120: "120%", 150: "150%", 200: "200%"}
TEAR_REST = "rest"  # in tear_off: the stories no section took
# The favicon (or the logo) on the cover, placed by hand, and the favicon as an end mark.
FAV_COVER = {"": "None", "mark": "P mark", "logo": "Wordmark"}   # what each places, by name
FAV_SIZES = {6: "Small", 10: "Medium", 16: "Large", 24: "Extra large"}
FAV_END = {"": "None", "issue": "End of the issue", "articles": "End of each article"}


def clean_fav(v):
    """The cover mark and the end mark: what, where (0 to 1 across and down the page, inside its margins) and how big."""
    v = v if isinstance(v, dict) else {}
    num = lambda k, d: min(1.0, max(0.0, float(v[k]))) if isinstance(v.get(k), (int, float)) else d
    return {"cover": v.get("cover") if v.get("cover") in FAV_COVER else "", "x": round(num("x", 0.0), 4), "y": round(num("y", 0.0), 4),
            "s": v.get("s") if v.get("s") in FAV_SIZES else 10, "end": v.get("end") if v.get("end") in FAV_END else ""}
# The foot of each page: the standard one, none, or three places and a second line written with these.
FOOT_MODES = {"": "Standard", "custom": "Custom", "none": "None"}
FOOT_DEFAULT = {"left": "{title} · {dtg}", "centre": "", "right": "page {page} of {pages}", "line": "{end}"}
# Articles the reader writes: each goes in every brief, or until its last day, under a section of the
# layout or under its own heading. A picture is kept inline, so it is held to a size.
ART_MAX, ART_IMG_MAX, ART_IMG_ALL = 30, 350_000, 2_000_000
PLAN_IMG_ALL = 8_000_000
ART_IMG = re.compile(r"data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+")
# How much each section of a custom layout shows. Regular reads at the layout's detail. Slim: one line
# an event, no other outlets, one lead report. Half analyst: every event in full with two other
# outlets and two leads. Analyst: every event in full, five other outlets and four leads.
SECTION_MODES = {"slim": "Slim", "regular": "Regular", "half": "½ Analyst", "analyst": "Analyst"}
# How much of the PDF a custom layout's section takes. Auto follows the layout's page breaks. A
# quarter, half or full page is that share of a page and no more: two halves share a page, four
# quarters do, and a full page is a page of its own. Up to 2, 3 or 4 pages runs on for at most that
# many. A size is the most a section takes: what it leaves unused goes to what follows. Sections set
# to the same page as the one above share that page. A section too long for its room is set smaller
# (to 70%) to fit; what still has no room is left out, and the tear line can pick it up. A section
# set on pages of its own starts on a fresh page, and what follows starts on the next.
SECTION_SIZES = {"auto": "Auto size", "quarter": "Quarter page", "half": "Half page", "full": "Full page",
                 "p2": "Up to 2 pages", "p3": "Up to 3 pages", "p4": "Up to 4 pages"}
# Its events and entries one under another, or side by side in columns. Auto: columns for two
# events or more, a list otherwise.
SECTION_VIEWS = {"auto": "Auto view", "list": "List", "columns": "Columns"}
# The most the tear line carries, highest ranked first: it is a catch-all, not a second brief.
TEAR_MAX = 10
TEAR_NOTE = "Priority and higher, heavy coverage, your area, your priorities and stories still growing, that the sections above had no room for."


def doc_layout(lay=None):
    """The layout to build with: a preset by name, or the dossier's own, checked field by field."""
    lay = lay or {}
    if lay.get("preset") != "custom":
        name = lay.get("preset") if lay.get("preset") in DOC_LAYOUTS else "piquet"
        # Presets have no per-section choices. A cover page goes with any layout.
        out = dict(DOC_LAYOUTS[name], preset=name, modes={}, sizes={}, joins=[], alone=[], **layout_finish(lay))
        if out.get("smart") and not out["plan"]:
            # Worked out afresh for each brief, so the pages suit what is in it. Editing them in editorial mode fixes them.
            out["plan"] = clean_plan({"auto": True})
        out.setdefault("views", {})
        if out.get("print") and (profile().get("country") or "US") not in ("US", "United States"):
            out["page"] = "a4"
        return tear_choice(out)
    base = DOC_LAYOUTS["standard"]
    secs = [k for k in dict.fromkeys(lay.get("sections") or []) if k in DOC_SECTIONS]
    # The tear line catches what the sections above left out, so it is always last.
    secs = [k for k in secs if k != "tearline"] + (["tearline"] if "tearline" in secs else [])
    alone = [k for k in secs if k in (lay.get("alone") or [])]
    return tear_choice({"preset": "custom", "label": "Custom", "about": "", "sections": secs or list(base["sections"]),
            "page": lay.get("page") if lay.get("page") in PDF_PAGES else base["page"],
            "detail": lay.get("detail") if lay.get("detail") in DOC_DETAILS else base["detail"],
            "sources": max(0, min(8, as_int(lay.get("sources"), base["sources"]))),
            "breaks": lay.get("breaks") if lay.get("breaks") in DOC_BREAKS else base["breaks"],
            "order": lay.get("order") if lay.get("order") in DOC_ORDERS else base["order"],
            "modes": {k: v for k, v in (lay.get("modes") or {}).items() if k in secs and v in SECTION_MODES and v != "regular"},
            "sizes": {k: v for k, v in (lay.get("sizes") or {}).items() if k in secs and v in SECTION_SIZES and v != "auto"},
            "views": {k: v for k, v in (lay.get("views") or {}).items() if k in secs and v in SECTION_VIEWS and v != "auto"},
            # A section on pages of its own shares them with nothing: it joins no page above, and none joins it.
            "joins": [k for i, k in enumerate(secs) if i and k in (lay.get("joins") or [])
                      and k not in alone and secs[i - 1] not in alone],
            "alone": alone, **layout_finish(lay)})


def known(v, allowed):
    """Whether a value from a page is one of those allowed. It may be anything, a list included."""
    return isinstance(v, (str, int)) and not isinstance(v, bool) and v in allowed


def layout_finish(lay):
    """The covers, tones and editorial plan of a layout, checked field by field."""
    from piquet.profiles import REP_RX  # imported when called: defined later
    cover = "map" if lay.get("cover") is True else lay.get("cover")
    text = lambda k, n: str(lay.get(k) or "").strip()[:n]
    # A back cover that told readers how to reach this copy is gone; such a layout ends on the end mark.
    back = "end" if lay.get("back") == "access" else lay.get("back")
    # The theaters a Last 24h section covers, in order; none: those with something unusual.
    sig_ids = [str(x)[:60] for x in dict.fromkeys(x for x in ((lay.get("sig") or {}).get("theaters") if isinstance(lay.get("sig"), dict) else []) or [] if isinstance(x, str))][:40]
    return {"sig": {"theaters": sig_ids}, "cover": cover if known(cover, DOC_COVERS) else "", "back": back if known(back, DOC_BACKS) else "",
            "cover_toc": bool(lay.get("cover_toc")), "cover_about": bool(lay.get("cover_about")), "back_even": bool(lay.get("back_even")), "calm": bool(lay.get("calm")),
            # A magazine's pictures: "all" downloads what its blocks ask for, "held" uses only pictures already on disk.
            "mag_pics": lay.get("mag_pics") if lay.get("mag_pics") in ("all", "held") else "",
            "blurb": text("blurb", 1500),
            "tones": {k: v for k, v in (lay.get("tones") if isinstance(lay.get("tones"), dict) else {}).items()
                      if known(v, DOC_TONES) and (k in DOC_SECTIONS or k in ("*", "cover", "back"))},
            "tear": lay["tear"] if isinstance(lay.get("tear"), bool) else None,
            "tear_off": [k for k in dict.fromkeys(x for x in (lay.get("tear_off") if isinstance(lay.get("tear_off"), list) else []) if isinstance(x, str))
                         if k in DOC_SECTIONS and k != "tearline" or k == TEAR_REST],
            "plan": clean_plan(lay.get("plan")), "foot": clean_foot(lay.get("foot")), "articles": clean_articles(lay.get("articles")),
            "desk": text("desk", 60), "mast": clean_mast(lay.get("mast")), "sign": clean_sign(lay.get("sign")), "affs": clean_affs(lay.get("affs")),
            "fav": clean_fav(lay.get("fav")),
            "feature": clean_feature(lay.get("feature")),
            "logo": lay.get("logo") if known(lay.get("logo"), LOGOS) or lay.get("logo") == "none" else "", "solo": bool(lay.get("solo")),
            "extra": [str(x)[:80] for x in (lay.get("extra") if isinstance(lay.get("extra"), list) else [])[:20]],
            # A report set as special edition pages after the cover, which the cover names.
            "special": lay["special"] if REP_RX.fullmatch(str(lay.get("special") or "")) else "",
            # Maps from the Maps page, each a page of its own after the cover (and after the special edition).
            "maps": list(dict.fromkeys(str(x) for x in (lay.get("maps") if isinstance(lay.get("maps"), list) else [])[:20] if re.fullmatch(r"m[0-9a-z]{6,20}", str(x)))),
            # Graphics, each a page of its own after the maps.
            "graphics": list(dict.fromkeys(str(x) for x in (lay.get("graphics") if isinstance(lay.get("graphics"), list) else [])[:20] if re.fullmatch(r"g[0-9a-f]{8,20}", str(x)))),
            # Encyclopedia editions, each drawn page a page of its own after the graphics ("owner|edition", or
            # "owner|edition|page,page" for some of its pages; the owner a theater, c:<command> or g:<group>).
            "enc": list(dict.fromkeys(str(x) for x in (lay.get("enc") if isinstance(lay.get("enc"), list) else [])[:12]
                                      if re.fullmatch(r"(?:[cgtp]:)?[a-z0-9-]{2,40}\|(?:week|month|ed)-[\w-]{4,20}(?:\|[a-z,]{2,240})?"
                                                      r"|lib\|(?:all|(?:ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40})(?:,(?:ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40})){0,40})", str(x)))),
            # Type, colours and the theme they came from.
            "type": clean_type(lay.get("type")), "pal": clean_pal(lay.get("pal")), "theme": lay.get("theme") if known(lay.get("theme"), THEMES) else "",
            "fsz": clean_fsz(lay.get("fsz"))}


def clean_mast(m):
    """The masthead of a publication: its name, title and tagline, and a precedence set by hand."""
    m = m if isinstance(m, dict) else {}
    t = lambda k, n: str(m.get(k) or "").strip()[:n]
    return {"name": t("name", 60), "title": t("title", 120), "tag": t("tag", 80), "level": m.get("level") if known(m.get("level"), LEVELS) else ""}


def clean_sign(x):
    """Who prepared a publication and who signed it off: each a person's id or a name as typed."""
    x = x if isinstance(x, dict) else {}
    return {k: str(x.get(k) or "").strip()[n[0]:n[1]] for k, n in {"by": (0, 80), "ok": (0, 80), "on": (0, 40), "note": (0, 300)}.items()}


def clean_affs(rows):
    """The affiliates who sign a publication. A logo is kept inline, so it is held to a size."""
    out = []
    for x in (rows if isinstance(rows, list) else [])[:12]:
        if isinstance(x, dict) and any(str(x.get(k) or "").strip() for k in ("name", "org")):
            img = str(x.get("logo") or "")
            out.append({"name": str(x.get("name") or "").strip()[:80], "org": str(x.get("org") or "").strip()[:100], "line": str(x.get("line") or "").strip()[:160],
                        "logo": img if len(img) <= PERSON_IMG_MAX and ART_IMG.fullmatch(img) else ""})
    return out


def clean_person(x):
    """One person of the roster: an author, editor, analyst or team, with a picture of a set size."""
    x = x if isinstance(x, dict) else {}
    img = str(x.get("img") or "")
    pid = re.sub(r"[^\w-]", "", str(x.get("id") or ""))[:30] or "p" + secrets.token_hex(4)
    return {"id": pid, "name": str(x.get("name") or "").strip()[:80], "alias": str(x.get("alias") or "").strip()[:60],
            "role": str(x.get("role") or "Analyst").strip()[:40], "bio": str(x.get("bio") or "").strip()[:800],
            "img": img if len(img) <= PERSON_IMG_MAX and ART_IMG.fullmatch(img) else ""}


def people():
    """The roster, by id."""
    return {x["id"]: x for x in kv_get("people", []) or []}


def person_name(ref, ppl):
    """A name as printed: a person's alias or name with their role, or what was typed."""
    p = ppl.get(ref)
    return f"{p['role']} {p['alias'] or p['name']}".strip() if p else ref


def note_label(by, ppl):
    """What heads a comment: "Comment by Analyst Reyes", or the old heading when nobody is named."""
    who = person_name((by or {}).get("who") or "", ppl)
    return f"{(by or {}).get('verb') or 'Note'} by {who}" if who else "Editor's note"


def clean_look(o):
    """How a section block shows, every field checked."""
    o = o if isinstance(o, dict) else {}
    out = dict(LOOK_DEFAULT)
    for k, d in LOOK_DEFAULT.items():
        if isinstance(d, bool) and isinstance(o.get(k), bool):
            out[k] = o[k]
    out["mode"] = o.get("mode") if known(o.get("mode"), SECTION_MODES) else "regular"
    out["view"] = o.get("view") if known(o.get("view"), SECTION_VIEWS) else "auto"
    out["text"] = o.get("text") if known(o.get("text"), LOOK_TEXTS) else "auto"
    out["frame"] = o.get("frame") if known(o.get("frame"), LOOK_FRAMES) else ""
    out["align"] = o.get("align") if known(o.get("align"), LOOK_ALIGNS) else ""
    out["cols"], out["n"] = max(0, min(4, as_int(o.get("cols"), 0))), max(0, min(60, as_int(o.get("n"), 0)))
    out["ip"] = o.get("ip") if known(o.get("ip"), CARD_IMG_SPOTS) else ""
    out["sort"] = o.get("sort") if known(o.get("sort"), LOOK_SORTS) else ""
    out["f"] = clean_filter(o.get("f"))
    out["rule"] = clean_rule(o.get("rule"))
    keys = lambda f: [str(k)[:160] for k in dict.fromkeys(x for x in (o.get(f) if isinstance(o.get(f), list) else [])[:300] if isinstance(x, str))]
    out["off"], out["order"], out["top"] = keys("off"), keys("order"), str(o.get("top") or "")[:160]
    # Only these entries, every issue (a theater's own block holds that theater and nothing else).
    out["only"] = keys("only")[:20]
    # A headliner for one issue only: the issue it was set on. Another issue has no headliner from it.
    out["topi"] = str(o.get("topi") or "")[:40] if out["top"] else ""
    out["each"] = {}
    for k, v in list((o.get("each") if isinstance(o.get("each"), dict) else {}).items())[:120]:
        if isinstance(v, dict):
            pic_ = str(v.get("pic") or "")
            one = {"size": v.get("size") if known(v.get("size"), STORY_SIZES) else "", "img": v.get("img") if isinstance(v.get("img"), bool) else None,
                   "pic": pic_ if len(pic_) <= ART_IMG_MAX and ART_IMG.fullmatch(pic_) else "",
                   "ip": v.get("ip") if known(v.get("ip"), CARD_IMG_SPOTS) else "", "len": v.get("len") if known(v.get("len"), LOOK_TEXTS) else "",
                   "cont": max(-1, min(PLAN_PAGES - 1, as_int(v.get("cont"), -1)))}
            if one["size"] or one["img"] is not None or one["pic"] or one["ip"] or one["len"] or one["cont"] >= 0:
                out["each"][str(k)[:160]] = one
    return out


# A spot's rule: which stories it takes on every new issue, from which of the sources editorial mode offers,
# so a layout copies from one issue to the next without being fixed up by hand. How they look stays with
# the block's own look; a rule only picks.
RULE_EMPTY = {"fill": "Let Smart fill close it", "keep": "Keep the space", "next": "Try the fallback sources"}
RULE_SORTS = {"": "As ranked", "new": "Newest first"}
RULE_FROM_MAX = 6


def clean_rule(r):
    r = r if isinstance(r, dict) else {}
    def froms(k):
        out = []
        for x in (r.get(k) if isinstance(r.get(k), list) else [])[:RULE_FROM_MAX]:
            if isinstance(x, dict) and known(x.get("s"), DOC_SECTIONS) and x.get("s") != "tearline":
                one = {"s": x["s"], "src": str(x.get("src") or "")[:SRC_MAX]}
                if one not in out:
                    out.append(one)
        return out
    return {"on": bool(r.get("on")), "from": froms("from"), "fb": froms("fb"), "lv": r.get("lv") if r.get("lv") in LEVELS else "",
            "n": max(0, min(60, as_int(r.get("n"), 0))), "sort": r.get("sort") if known(r.get("sort"), RULE_SORTS) else "",
            "has": str(r.get("has") or "").strip()[:200], "no": str(r.get("no") or "").strip()[:200], "hours": max(0, min(720, as_int(r.get("hours"), 0))),
            "pic": bool(r.get("pic")), "min_src": max(0, min(50, as_int(r.get("min_src"), 0))),
            "empty": r.get("empty") if known(r.get("empty"), RULE_EMPTY) else "fill", "dupes": bool(r.get("dupes", True))}


def rule_pick(x, doc, outside, R, used, ref, cut, froms, tally=None):
    """What a spot's rule takes from these sources this issue: their entries merged, each story once,
    held to the rule's level, words, age, outlets and picture, highest ranked or newest first.
    tally: counts what was looked at ("n"), what the rule's own terms let through ("match") and what of that
    was placed already ("placed"), for the editor to say why a spot came up empty."""
    tally = tally if tally is not None else {}
    for k in ("n", "match", "placed"):
        tally.setdefault(k, 0)
    r, key = x["o"]["rule"], lambda e: e.get("id") or item_key(e, x["s"])
    f = {"lv": [k for k in LEVELS if not r["lv"] or LEVELS.index(k) <= LEVELS.index(r["lv"])], "has": r["has"], "no": r["no"], "hours": r["hours"]}
    # A story set in several sections is one story: placed anywhere already, it is placed.
    placed = {e.get("id") for t in doc["sections"] for e in t["items"] if id(e) in used and e.get("id")} if r["dupes"] else set()
    seen, rows = set(), []
    for fr in froms:
        sec = outside.get((fr["src"], fr["s"])) if fr["src"] else next((t for t in doc["sections"] if t["key"] == fr["s"]), None)
        for e in (sec or {}).get("items") or []:
            k = key(e)
            if e.get("alt") or e.get("article") or k in seen or item_key(e, fr["s"]) in x["o"]["off"]:
                continue
            tally["n"] += 1
            if plan_cut(e, cut, ref) or not plan_match(e, f, ref):
                continue
            rr = R.get(e.get("id")) if e.get("id") else None
            if r["min_src"] and (rr or {}).get("n_sources", 0) < r["min_src"]:
                continue
            if r["pic"]:
                if not e.get("img") and rr:
                    e["img"] = event_image(rr)
                if not e.get("img"):
                    continue
            tally["match"] += 1
            if r["dupes"] and (id(e) in used or e.get("id") in placed):
                tally["placed"] += 1
                continue
            seen.add(k)
            rows.append(e)
    age = lambda e: e.get("posted") or (e.get("when") or (0, 0))[1] or 0
    rows.sort(key=(lambda e: -age(e)) if r["sort"] == "new" else (lambda e: -(e.get("rank") or 0)))
    return rows[:r["n"]] if r["n"] else rows


def rule_why(r, tally):
    """Why a rule found nothing this issue, for the editor only: "Rule found nothing: no Priority or higher with a picture"."""
    if not tally.get("n"):
        return "Rule found nothing: its sources have no stories this issue"
    if tally.get("match") and tally.get("match") == tally.get("placed"):
        return f"Rule found nothing: {'the one match is' if tally['match'] == 1 else 'all ' + str(tally['match']) + ' matches are'} placed already"
    lv = f"{r['lv'].title()} or higher " if r["lv"] and r["lv"] != LEVELS[-1] else ""
    terms = ([f"with “{r['has']}”"] if r["has"] else []) + ([f"without “{r['no']}”"] if r["no"] else []) \
        + ([f"from the last {r['hours']} hours"] if r["hours"] else []) + ([f"from {r['min_src']}+ outlets"] if r["min_src"] else []) \
        + (["with a picture"] if r["pic"] else [])
    return f"Rule found nothing: no {lv}story " + (" ".join(terms) if terms else "passes this issue's filter") + f" ({tally['n']} looked at)"


def clean_filter(f):
    """A filter as stored: the levels it names, words to look for and words to keep away, and an age in hours."""
    f = f if isinstance(f, dict) else {}
    lv = f.get("lv") if isinstance(f.get("lv"), list) else []
    return {"lv": [x for x in dict.fromkeys(x for x in lv if isinstance(x, str)) if x in LEVELS], "has": str(f.get("has") or "").strip()[:200],
            "no": str(f.get("no") or "").strip()[:200], "hours": max(0, min(720, as_int(f.get("hours"), 0)))}


def plan_words(t):
    """The words or phrases of a filter, split at commas."""
    return [x.strip().lower() for x in t.split(",") if x.strip()]


def plan_hay(e):
    """What a filter's words are looked for in."""
    return " ".join(str(x) for x in [e.get("headline"), e.get("name"), e.get("gist"), e.get("summary"), e.get("source"), *(e.get("meta") or []), *(e.get("lines") or [])] if x).lower()


def plan_match(e, f, ref=None):
    """Whether an entry passes a block's filter. An entry with no level, a note or a tally, passes on level."""
    if f["lv"] and e.get("level") and e["level"] not in f["lv"]:
        return False
    if f["hours"] and e.get("posted") and (ref or time.time()) - e["posted"] > f["hours"] * 3600:
        return False
    hay = plan_hay(e) if f["has"] or f["no"] else ""
    return not (f["has"] and not any(w in hay for w in plan_words(f["has"]))) and not any(w in hay for w in plan_words(f["no"]))


def plan_cut(e, cut, ref=None):
    """Whether the issue's own filter leaves an entry out: its levels and words name what goes."""
    if e.get("article") or not cut or not (cut["lv"] or cut["has"] or cut["hours"]):
        return False
    return e.get("level") in cut["lv"] or bool(cut["has"] and any(w in plan_hay(e) for w in plan_words(cut["has"]))) \
        or bool(cut["hours"] and e.get("posted") and (ref or time.time()) - e["posted"] > cut["hours"] * 3600)


def clean_v(k, v):
    """What a block of this kind keeps besides its place: a sealed message holds only its ciphertext, and
    the key only when it is to be printed."""
    from piquet.profiles import PROF_RX, REP_PARTS, REP_RX, board_num, frame_clean  # imported when called: defined later
    v = v if isinstance(v, dict) else {}
    t = lambda f, n: str(v.get(f) or "").strip()[:n]
    if k == "seal":
        return {"m": v.get("m") if known(v.get("m"), SEAL_METHODS) else "aes", "c": str(v.get("c") or "")[:8000], "hint": t("hint", 400),
                "key": t("key", 200), "qr": bool(v.get("qr")), "named": bool(v.get("named", True))}
    if k == "ink":
        # Pen and highlighter strokes over the whole page.
        return {"s": ink_clean(v.get("s"))}
    if k == "pic":
        src = str(v.get("src") or "")
        return {"src": src if len(src) <= ART_IMG_MAX and ART_IMG.fullmatch(src) else "", "cap": t("cap", 240), "fit": "contain" if v.get("fit") == "contain" else "cover",
                "fp": v.get("fp") if known(v.get("fp"), IMG_FOCUS) else "", "cr": t("cr", 120), "bd": bool(v.get("bd"))}
    if k == "who":
        return {"ids": [str(x)[:30] for x in (v.get("ids") if isinstance(v.get("ids"), list) else [])[:PEOPLE_MAX]]}
    if k == "text":
        return {"who": t("who", 80), "verb": v.get("verb") if v.get("verb") in NOTE_VERBS else "Note",
                "st": v.get("st") if known(v.get("st"), TEXT_STYLES) else "", "al": v.get("al") if known(v.get("al"), TEXT_ALIGN) else "",
                "ff": v.get("ff") if known(v.get("ff"), TEXT_FONTS) else "", "b": bool(v.get("b")), "it": bool(v.get("it")),
                "c": v["c"] if HEX_RX.fullmatch(str(v.get("c") or "")) else "", "f": v["f"] if HEX_RX.fullmatch(str(v.get("f") or "")) else ""}
    if k == "card":
        src, snap = str(v.get("src") or ""), v.get("snap") if isinstance(v.get("snap"), dict) else {}
        return {"ct": v.get("ct") if known(v.get("ct"), CARD_TYPES) else "text", "key": t("key", 160), "h": t("h", 300), "t": t("t", 8000), "u": url_ok(v.get("u")),
                "src": src if len(src) <= ART_IMG_MAX and ART_IMG.fullmatch(src) else "", "cap": t("cap", 240), "fit": "contain" if v.get("fit") == "contain" else "cover",
                "ip": v.get("ip") if known(v.get("ip"), CARD_IMG_SPOTS) else "", "is": v.get("is") if known(v.get("is"), CARD_IMG_SIZES) else 0,
                "len": v.get("len") if known(v.get("len"), CARD_LENGTHS) else "", "hf": bool(v.get("hf")),
                "fp": v.get("fp") if known(v.get("fp"), IMG_FOCUS) else "", "cr": t("cr", 120), "bd": bool(v.get("bd")),
                "lk": v.get("lk") if known(v.get("lk"), LINK_LOOKS) else "",
                # A teaser's spread, and a spread's teaser: the plan page each is on, -1 for none.
                "cont": max(-1, min(PLAN_PAGES - 1, as_int(v.get("cont"), -1))), "from": max(-1, min(PLAN_PAGES - 1, as_int(v.get("from"), -1))),
                "off": [x for x in dict.fromkeys(x for x in (v.get("off") if isinstance(v.get("off"), list) else []) if isinstance(x, str)) if x in CARD_PARTS],
                # The story as it was picked, for a publication that outlives the brief it came from.
                "snap": {"h": str(snap.get("h") or "")[:300], "t": str(snap.get("t") or "")[:1500], "u": url_ok(snap.get("u")), "by": str(snap.get("by") or "")[:100],
                         "lv": snap.get("lv") if known(snap.get("lv"), LEVELS) else "", "m": str(snap.get("m") or "")[:200]}}
    if k == "rel":
        return {"key": t("key", 160), "n": max(1, min(12, as_int(v.get("n"), 6)))}
    if k == "toc":
        return {"leads": bool(v.get("leads"))}
    if k in ("head", "nums"):
        return {"fl": v.get("fl") if known(v.get("fl"), FIG_LOOKS) else ""}
    if k == "info":
        return {"what": v.get("what") if known(v.get("what"), INFO_KINDS) else "strip", "al": v.get("al") if known(v.get("al"), TEXT_ALIGN) else "",
                "n": max(1, min(8, as_int(v.get("n"), 3))), "lead": bool(v.get("lead"))}
    if k == "track":
        return {"off": [str(x)[:160] for x in (v.get("off") if isinstance(v.get("off"), list) else [])[:200]]}
    if k == "dep":
        return {"show": v.get("show") if v.get("show") in ("map", "table", "both") else "both", "n": max(1, min(80, as_int(v.get("n"), 20))),
                **{f: t(f, 80) for f in ("force", "country", "group", "gkind", "region", "theater")},
                "kind": v.get("kind") if known(v.get("kind"), DEP_KINDS) else "", "src": v.get("src") if known(v.get("src"), DEP_SRC) else ""}
    if k == "gfx":
        # A saved graphic, or one encyclopedia page ("n:owner|edition|page").
        g = str(v.get("g") or "")
        return {"g": g if re.fullmatch(r"g[0-9a-f]{8,20}", g) or re.fullmatch(r"n:(?:[cgtp]:)?[a-z0-9-]{2,40}\|(?:week|month|ed)-[\w-]{4,20}\|[a-z][a-z0-9-]{1,29}", g) else ""}
    if k == "tmap":
        src = str(v.get("src") or "")
        try:
            asp = round(max(0.0, min(3.2, float(v.get("asp") or 0))), 2)
        except (TypeError, ValueError):
            asp = 0.0
        # asp: the width over height the map is drawn at, widened or heightened to fill its block (0, as it comes).
        return {"src": src if re.fullmatch(r"[wc]:[\w-]{1,40}", src) else "", "kind": v.get("kind") if known(v.get("kind"), MAP_KINDS) else "forces", "asp": asp}
    if k == "com":
        return {"id": t("id", 20), "show": v.get("show") if v.get("show") in COM_SHOWS else "all", "n": max(1, min(40, as_int(v.get("n"), 12)))}
    if k == "bal":
        from piquet.balance import BAL_SHOWS  # imported when called: defined later
        src = str(v.get("src") or "")
        return {"src": src if re.fullmatch(r"[wc]:[\w-]{1,40}|k:[\w .,'()-]{1,60}", src) else "", "show": v.get("show") if v.get("show") in BAL_SHOWS else "all",
                "mode": "gdp" if v.get("mode") == "gdp" else "usd"}
    if k == "board":
        own, snap = str(v.get("owner") or ""), str(v.get("snap") or "")
        snap = snap if re.fullmatch(r"[0-9a-f]{16}", snap) else ""
        return {"owner": own if re.fullmatch(r"[pt]:[\w-]{1,40}", own) else "", "part": "items" if v.get("part") == "items" else "board",
                "frame": re.sub(r"[^\w-]", "", str(v.get("frame") or ""))[:40], "snap": snap,
                "at": board_num(v.get("at"), 0, 4e9) if snap else 0}
    if k == "prof":
        own, part, snap = str(v.get("owner") or ""), str(v.get("part") or ""), str(v.get("snap") or "")
        snap = snap if re.fullmatch(r"[0-9a-f]{16}", snap) else ""
        try:
            fr = frame_clean(v["frame"]) if isinstance(v.get("frame"), dict) and v["frame"].get("mode") in ("preset", "custom") else None
        except ValueError:
            fr = None
        return {"owner": own if PROF_RX.fullmatch(own) else "", "part": part if part in REP_PARTS and part != "board" else "summary",
                "snap": snap, "at": board_num(v.get("at"), 0, 4e9) if snap else 0,
                # Its own time frame (none: the profile's or the whole trace), counts and top items only, how many at most.
                "frame": fr, "sum": bool(v.get("sum")), "n": max(0, min(500, as_int(v.get("n"), 0)))}
    if k == "rep":
        rid, part = str(v.get("rid") or ""), str(v.get("part") or "")
        return {"rid": rid if REP_RX.fullmatch(rid) else "", "part": part if part in REP_PARTS else ""}
    if k == "cal":
        return {"page": v.get("page") if known(v.get("page"), CAL_PAGES) or v.get("page") == "all" else "politics", "days": v.get("days") if v.get("days") in CAL_DAYS else 30,
                "kinds": [x for x in dict.fromkeys(v.get("kinds") if isinstance(v.get("kinds"), list) else []) if x in CAL_KINDS],
                "tag": t("tag", 80), "n": max(1, min(60, as_int(v.get("n"), 12)))}
    if k == "vote":
        sts = set(US_POSTAL.values())
        return {"o": v.get("o") if known(v.get("o"), ELEX_OFFICES) else "S", "view": v.get("view") if known(v.get("view"), ELEX_VIEWS) else "seats",
                "show": v.get("show") if known(v.get("show"), ELEX_SHOW) else "map",
                "st": list(dict.fromkeys(x for x in (v.get("st") if isinstance(v.get("st"), list) else []) if isinstance(x, str) and x in sts))[:60]}
    return {}


def url_ok(u):
    """A web address as given, or nothing, since it goes into the page."""
    u = str(u or "").strip()[:500]
    return u if re.match(r"https?://", u) else ""


def clean_foot(f):
    f = f if isinstance(f, dict) else {}
    return {"mode": f.get("mode") if known(f.get("mode"), FOOT_MODES) else "",
            **{k: str(f[k] if f.get(k) is not None else FOOT_DEFAULT[k])[:200] for k in FOOT_DEFAULT}}


def clean_articles(arts):
    """The reader's own articles as stored. A link must be a web address and a picture a real image, as
    both go into the page."""
    out, ids, left = [], set(), ART_IMG_ALL
    for x in (arts if isinstance(arts, list) else [])[:ART_MAX]:
        if not isinstance(x, dict) or not isinstance(x.get("id"), str) or not x["id"].strip() or x["id"] in ids:
            continue
        ids.add(x["id"])
        url, img = str(x.get("url") or "").strip()[:500], str(x.get("img") or "")
        left -= len(img)
        until = str(x.get("until") or "")
        out.append({"id": "art-" + re.sub(r"[^\w-]", "", str(x["id"]).removeprefix("art-"))[:30],
                    "headline": str(x.get("headline") or "").strip()[:200], "byline": str(x.get("byline") or "").strip()[:100],
                    "body": str(x.get("body") or "").strip()[:8000], "url": url if re.match(r"https?://", url) else "",
                    "img": img if len(img) <= ART_IMG_MAX and left >= 0 and ART_IMG.fullmatch(img) else "",
                    "s": x.get("s") if known(x.get("s"), DOC_SECTIONS) and x.get("s") != "tearline" else "desk",
                    "until": until if re.fullmatch(r"\d{4}-\d{2}-\d{2}", until) else "", "ts": as_int(x.get("ts"), 0),
                    # On an app page: a plain text box, the event a story was picked from, and where its picture sits.
                    "k": "text" if x.get("k") == "text" else "", "ev": str(x.get("ev") or "")[:80], "ip": x.get("ip") if known(x.get("ip"), CARD_IMG_SPOTS) else ""})
    return out


def tear_choice(lay):
    """The layout with the tear line as editorial mode set it: on, always last, or off."""
    if lay["tear"] is not None:
        secs = [k for k in lay["sections"] if k != "tearline"]
        lay["sections"] = secs + (["tearline"] if lay["tear"] else [])
    return lay


def clean_plan(p):
    """An editorial plan as stored, or None. Every block is held to the grid and every text to a length."""
    if not isinstance(p, dict):
        return None
    notes = p.get("notes") if isinstance(p.get("notes"), dict) else {}
    # The oldest go first, past these limits: a story long gone holds no comment worth keeping.
    notes = {str(k)[:160]: str(v).strip()[:1500] for k, v in list(notes.items())[-300:] if str(v).strip()}
    hide = [str(k)[:160] for k in (p.get("hide") if isinstance(p.get("hide"), list) else [])[-300:]]
    by = {str(k)[:160]: {"who": str(v.get("who") or "")[:80], "verb": v.get("verb") if v.get("verb") in NOTE_VERBS else "Note"}
          for k, v in list((p.get("by") if isinstance(p.get("by"), dict) else {}).items())[-300:] if isinstance(v, dict)}
    # Sections whose leftovers no longer run on after the pages: the editor removed their pages.
    drop = list(dict.fromkeys(k for k in (p.get("drop") if isinstance(p.get("drop"), list) else []) if known(k, DOC_SECTIONS)))
    if p.get("auto"):
        return {"auto": True, "pages": 1, "blocks": [], "notes": notes, "hide": hide, "by": by, "cut": clean_filter(p.get("cut")), "drop": drop}
    blocks, ids = [], set()
    for x in (p.get("blocks") if isinstance(p.get("blocks"), list) else [])[:PLAN_BLOCKS]:
        if not isinstance(x, dict) or not known(x.get("k"), PLAN_KINDS) or not isinstance(x.get("id"), str) or x["id"] in ids:
            continue
        if x["k"] in ("sec", "item", "map", "part") and (not known(x.get("s"), DOC_SECTIONS) or x.get("s") == "tearline"):
            continue
        w = max(1, min(PLAN_COLS, as_int(x.get("w"), PLAN_COLS)))
        # The bottom line carries the warning that news may be missing, so it is never set too small to read.
        h = max(4 if x["k"] == "head" else 1, min(PLAN_ROWS, as_int(x.get("h"), 4)))
        ids.add(x["id"])
        z = as_int(x.get("z"), 0)
        blocks.append({"id": x["id"][:60], "k": x["k"], "s": x.get("s") if known(x.get("s"), DOC_SECTIONS) else "", "i": max(0, min(999, as_int(x.get("i"), 0))),
                       "p": max(0, min(PLAN_PAGES - 1, as_int(x.get("p"), 0))),
                       "x": max(0, min(PLAN_COLS - w, as_int(x.get("x"), 0))), "y": max(0, min(PLAN_ROWS - h, as_int(x.get("y"), 0))),
                       "w": w, "h": h, "img": bool(x.get("img")), "d": x.get("d") if known(x.get("d"), PLAN_DETAILS) else "",
                       "z": z if z in PLAN_SIZES else 0, "tone": x.get("tone") if known(x.get("tone"), DOC_TONES) else "",
                       "title": str(x.get("title") or "")[:160], "text": str(x.get("text") or "")[:3000], "a": str(x.get("a") or "")[:40],
                       "o": clean_look(x.get("o")), "v": clean_v(x["k"], x.get("v")), "src": str(x.get("src") or "")[:SRC_MAX],
                       "r": max(-PLAN_TILT, min(PLAN_TILT, as_int(x.get("r"), 0))),
                       # Fixed size: Smart fill leaves this block exactly as drawn.
                       "fx": bool(x.get("fx")),
                       # Its own type and colours, over the theme's.
                       "fn": x.get("fn") if x.get("fn") in FONTS else "",
                       **{k: x[k].upper() if isinstance(x.get(k), str) and HEX_RX.fullmatch(x[k]) else "" for k in ("col", "bgc")}})
        if x["k"] == "ink":
            # A page's drawing always covers the page, and takes no room from the blocks under it.
            blocks[-1].update(x=0, y=0, w=PLAN_COLS, h=PLAN_ROWS)
    # Pictures live in the plan, so all of them together have a limit, as an article's do.
    left = PLAN_IMG_ALL
    for x in blocks:
        left -= len(x["v"].get("src") or "")
        if left < 0:
            x["v"]["src"] = ""
        for one in x["o"]["each"].values():
            left -= len(one["pic"])
            if left < 0:
                one["pic"] = ""
    pages = max(1, min(PLAN_PAGES, as_int(p.get("pages"), 1)), max((x["p"] + 1 for x in blocks), default=1))
    return {"pages": pages, "blocks": blocks, "notes": notes, "hide": hide, "by": by, "sheets": clean_sheets(p.get("sheets"), pages), "cut": clean_filter(p.get("cut")), "drop": drop}


def clean_sheets(rows, pages):
    """What the editor said each page is: its type, how many pages it spans, its sources and its layout.
    They must add up to the plan's pages; anything else is an old plan, and has none."""
    out, ids, n = [], set(), 0
    for x in (rows if isinstance(rows, list) else [])[:PLAN_PAGES]:
        if not isinstance(x, dict) or not isinstance(x.get("id"), str) or x["id"] in ids:
            continue
        ids.add(x["id"])
        span = max(1, min(PAGE_SPAN, as_int(x.get("n"), 1)))
        n += span
        srcs = []
        for r in (x.get("src") if isinstance(x.get("src"), list) else [])[:12]:
            if isinstance(r, dict) and (known(r.get("s"), {**DOC_SECTIONS, **SOURCE_EXTRA}) or re.fullmatch(r"(?:bd|pf):[pt]:[\w-]{1,40}|rp:r[0-9a-f]{10}", str(r.get("s") or ""))):
                srcs.append({"s": r["s"], "from": str(r.get("from") or "")[:SRC_MAX]})
        out.append({"id": x["id"][:40], "t": x.get("t") if known(x.get("t"), PAGE_TYPES) else "", "n": span, "src": srcs,
                    "lay": x.get("lay") if known(x.get("lay"), PAGE_PRESETS) or x.get("lay") == "custom" else "", "fx": bool(x.get("fx")),
                    "bg": x["bg"].upper() if isinstance(x.get("bg"), str) and HEX_RX.fullmatch(x["bg"]) else "",
                    "mg": x.get("mg") if known(x.get("mg"), PAGE_MARGINS) else ""})
    return out if n == pages else []


def item_key(e, sec):
    """What a comment or a left-out mark goes by: an event's id, or the entry's section and name."""
    return e.get("id") or f"{sec}:{e.get('name') or ''}"


def plan_entry_mm(e, role, width):
    """About how tall an entry stands in a column this many mm wide, at the plan's type size. The type
    settles the rest: a block's type moves a little either way to meet what this estimate left."""
    # Measured against printed pages: a story's headline, its line of age, place and outlets, its
    # summary, its figures and its other outlets each take their own lines. The old guess left out the last three
    # and came in near two thirds of the height, so sections ran on past the pages asked for.
    per = max(14, width * 1.4)
    lines = lambda t, n=per: math.ceil(len(t) / n) if t else 0
    head = e.get("headline") or e.get("name") or ""
    if e.get("kind") == "event":
        text = "" if role == "list" else (e.get("gist") or e.get("summary") or "")[:600 if role == "long" else 150]
        mm = lines(head, per * .42) * 4.5 + 5 + lines(text) * 5.5 + (4 if e.get("figures") and role != "list" else 0) + (4 if e.get("also") and role != "list" else 0) + 4
        # Headlines alone stand in narrow columns, under the region they are in: about a quarter taller again.
        # The first of a region's stories carries the region's name and starts a row of its own across the columns.
        if e.get("sub"):
            mm = mm * 1.6 + 8
        return mm * (1.3 if role == "list" else 1.2)
    body = sum(1 + lines(x.get("text") or "", per * .5) for x in e.get("parts") or []) * 3.3 or lines(" ".join(e.get("lines") or [])[:300], per * .6) * 3.5
    mm = lines(head, per * .42) * 4.5 + body + len(e.get("refs") or []) * 3.2 + 2.2
    # A theater's or group's card sets each of its leads on lines of their own, so it stands about twice as tall.
    return mm * (2.7 if role == "power" else 1.1)


def plan_look(key, n, roles=None):
    """How Auto sets a section of n entries: as much as its kind deserves, in columns that suit it. roles: a
    magazine's density, a section's key or its kind to the kind it is set as."""
    role = SECTION_ROLE.get(key, "list")
    if roles:
        role = roles.get(key) or roles.get(role, role)
    # "long", a magazine's roomiest: whole summaries in two columns under a lead story. A section whose entries are
    # their facts (a vulnerability's name, when it was listed and its fix date) keeps them even as a list.
    text = {"news": "short", "power": "short", "list": "none", "long": "full"}[role]
    if key in SECTION_FACTS and text == "none":
        text = "full"
    return role, {"view": "columns", "text": text,
                  "lead": role in ("news", "long") and n >= 3, "fit": True, "head": True}


def plan_auto(doc, lay, roles=None):
    """An arrangement of the brief, worked out from what is in it: the bottom line, then each section in
    the order an issue reads best, sized to its stories at one type size. Related short sections share a
    row, a long one carries on over the pages it needs, and each page is filled to its foot."""
    _, pw, ph, _fs, (mt, ms, mb) = PDF_PAGES[lay["page"]]
    wide, row_mm = pw - 2 * ms, (ph - mt - mb - 9) / PLAN_ROWS
    many = 3 if pw >= 180 else 2
    blocks, p, y = [], 0, 0
    at = {k: i for i, k in enumerate(SECTION_FLOW)}
    # A section the editor removed stays out, whatever Auto would make of it.
    gone = set((lay.get("plan") or {}).get("drop") or [])
    secs = sorted([s for s in doc["sections"] if s["key"] != "tearline" and s["key"] not in gone and any(not e.get("alt") for e in s["items"])], key=lambda s: at.get(s["key"], len(at)))

    def block(bid, k, x, w, h, **kw):
        blocks.append(dict({"id": bid, "k": k, "s": "", "i": 0, "p": p, "x": x, "y": y, "w": w, "h": h, "img": False, "a": ""}, **kw))

    def pics_for(s):
        """With magazine pictures on, a story section's block carries them (the long list by rank stays text); where
        a page runs short of room the pictures give way, never the words."""
        return bool(lay.get("mag_pics")) and s["key"] in EVENT_SECTIONS and s["key"] != "articles"

    def need(s, w):
        """(rows the section wants at this width, its columns, its look)."""
        items = [e for e in s["items"] if not e.get("alt")]
        role, o = plan_look(s["key"], len(items), roles)
        cols = 1 if w < 6 or len(items) < 2 else min(2 if role == "long" else many if w == PLAN_COLS else 2, len(items), max(1, w // 4))
        tall = sorted((plan_entry_mm(e, role, (wide * w / PLAN_COLS - (cols - 1) * 3) / cols) for e in items), reverse=True)
        # Columns fill unevenly, so a row runs to its tallest: the lead takes a row of its own, and the rest stand in rows.
        lead = plan_entry_mm(items[0], role, wide * w / PLAN_COLS) if o["lead"] and cols > 1 else 0
        rest = tall[1:] if lead else tall
        mm = lead + sum(max(rest[i:i + cols]) for i in range(0, len(rest), cols)) + 8 + (wide * w / PLAN_COLS * .42 if doc.get(s["key"] + "_map") else 0)
        return max(4, math.ceil(mm / row_mm)), cols, dict(o, cols=cols)

    def stretch():
        """What is left at the foot of a page goes to its last row, so a column ends at the margin."""
        last = max((b["y"] + b["h"] for b in blocks if b["p"] == p), default=0)
        for b in blocks:
            if b["p"] == p and b["y"] + b["h"] == last:
                b["h"] += PLAN_ROWS - last

    def turn():
        nonlocal p, y
        stretch()
        p, y = p + 1, 0

    if not doc.get("empty"):
        h = max(6, min(10, 4 + len(doc.get("bottom") or []) + len(doc.get("warn") or [])))
        block("head", "head", 0, PLAN_COLS, h)
        y = h
    i = 0
    while i < len(secs) and p < PLAN_AUTO_PAGES:
        s = secs[i]
        two = secs[i + 1] if i + 1 < len(secs) else None
        if two and (s["key"], two["key"]) in SECTION_PAIRS or two and SECTION_ROLE.get(s["key"], "list") == SECTION_ROLE.get(two["key"], "list") == "list":
            a_, b_ = need(s, 6), need(two, 6)
            h = max(a_[0], b_[0])
            if h <= 11:
                if PLAN_ROWS - y < min(h, 6):
                    turn()
                    if p >= PLAN_AUTO_PAGES:
                        break
                h = min(h, PLAN_ROWS - y)
                block(f"part:{s['key']}", "part", 0, 6, h, s=s["key"], o=a_[2], img=pics_for(s))
                block(f"part:{two['key']}", "part", 6, 6, h, s=two["key"], o=b_[2], img=pics_for(two))
                y, i = y + h, i + 2
                continue
        h, _, o = need(s, PLAN_COLS)
        # A section that will not finish here starts here only if it can make a decent showing, and carries on.
        if PLAN_ROWS - y < min(h, 7):
            turn()
            if p >= PLAN_AUTO_PAGES:
                break
        n, left = 0, h
        while left > 0 and p < PLAN_AUTO_PAGES:
            take = min(left, PLAN_ROWS - y)
            block(f"part:{s['key']}" + (f":{n}" if n else ""), "part", 0, PLAN_COLS, take, s=s["key"], o=dict(o, head=not n, map=not n, lead=o["lead"] and not n, cont=bool(n)),
                  img=pics_for(s) and not n)
            left, n, y = left - take, n + 1, y + take
            if left > 0:
                turn()
        i += 1
    # Loose: the last page keeps its true height, for a magazine to set more under it.
    if p < PLAN_AUTO_PAGES and not doc.get("loose"):
        stretch()
    blocks = [b for b in blocks if b["p"] < PLAN_AUTO_PAGES]
    return {"pages": max((b["p"] + 1 for b in blocks), default=1), "blocks": blocks, "notes": {}, "hide": []}


def plan_absorb(doc):
    """For editorial mode: the layout with what would run on after the plan's pages set out on pages of
    its own, as the plan's own section blocks, so every page the editor sees can be edited or removed.
    None when nothing runs on. The tear line still runs on: it is built after the pages are."""
    lay, plan = doc.get("layout") or {}, doc.get("plan")
    if not plan or lay.get("solo"):
        return None
    raw, used = lay.get("plan") or {}, plan["used"]
    gone = set(doc.get("ghost") or []) | set(raw.get("drop") or []) | {"tearline"}
    left = [dict(t, items=[e for e in t["items"] if id(e) not in used and not e.get("alt")]) for t in doc["sections"] if t["key"] not in gone]
    left = [t for t in left if t["items"]]
    room = PLAN_PAGES - raw["pages"]
    if not left or room <= 0:
        return None
    more = plan_auto(dict(doc, sections=left, empty=True), lay)
    ids, added, blocks = {x["id"] for x in raw["blocks"]}, [], []
    for x in more["blocks"]:
        if x["p"] >= room:
            continue
        bid, n = "run:" + x["id"], 1
        while bid in ids:
            bid, n = f"run{n}:{x['id']}", n + 1
        ids.add(bid)
        added.append(bid)
        blocks.append(dict(x, id=bid, p=x["p"] + raw["pages"]))
    if not blocks:
        return None
    pages = max(b["p"] + 1 for b in blocks)
    sheets = (raw.get("sheets") or [{"id": f"sh{i}", "t": "", "n": 1, "src": [], "lay": ""} for i in range(raw["pages"])])
    sheets = sheets + [{"id": f"run{secrets.token_hex(3)}", "t": "section", "n": 1, "src": [], "lay": "custom"} for _ in range(pages - raw["pages"])]
    return dict(lay, plan=clean_plan({**raw, "auto": False, "pages": pages, "blocks": raw["blocks"] + blocks, "sheets": sheets})), added


def plan_card(doc, x, secs, used, solo, story):
    """The entry a card shows: its story wherever it now sits, or, in a dossier's plan where the news has
    moved on, the entry now in its place. A publication's card keeps the story as it was picked instead."""
    key, src = x["v"].get("key"), x["src"]
    if not key:
        return None
    pool = (doc.get("outside_docs", {}).get(src) or {}).get("sections") or [] if src else doc["sections"]
    for t in sorted(pool, key=lambda t: t["key"] != x["s"]):
        for e in t["items"]:
            if not e.get("alt") and key in (e.get("id"), item_key(e, t["key"])):
                return e
    e = story(key) if story and not src else None
    if e or solo or src:
        return e
    row = secs.get(x["s"]) or []
    return next((q for q in row[x["i"]:] + row if id(q) not in used), None)


def plan_rows(x, sec, used, solo, ref=None, cut=None, placed=()):
    """The entries of a section block, in the editor's order: what was taken out or its filter turns away
    goes, the headliner goes first. In a publication a section can stand on any number of pages, each
    showing what it likes, unless a block is set to skip what is already placed; a dossier's carries on
    instead, and what a filter turned away runs on after the pages."""
    o, key = x["o"], lambda e: item_key(e, x["s"])
    # A story set in several sections is one story: a block that skips what is placed skips it wherever it was placed.
    row = [e for e in sec["items"] if not e.get("alt") and key(e) not in o["off"] and (solo and not o["skip"] or id(e) not in used)
           and not (o["skip"] and e.get("id") and e["id"] in placed) and plan_match(e, o["f"], ref) and not plan_cut(e, cut, ref)]
    if o["sort"]:
        age = lambda e: e.get("posted") or (e.get("when") or (0, 0))[1] or 0
        row = sorted(row, key={"new": lambda e: -age(e), "old": age, "az": lambda e: (e.get("headline") or e.get("name") or "").lower()}[o["sort"]])
    at = {k: i for i, k in enumerate(o["order"])}
    row = sorted(row, key=lambda e: at.get(key(e), len(at)))
    row = sorted(row, key=lambda e: key(e) != o["top"])
    if o.get("only"):
        row = [e for e in row if key(e) in o["only"]]
    return row[:o["n"]] if o["n"] else row


def plan_fill(doc, lay, R, images, story=None):
    """Each block of the plan with what it holds in this brief. A slot past the end of its section, or
    one whose entry another took, takes the next entry of that section not yet placed. With the tear
    line on, an unplaced Priority-or-higher story of a section that may carry over goes to the tear
    line in place of running on; every other unplaced entry runs on after the plan's pages."""
    from piquet.editions import MAG_PIC_BYTES, MAG_PIC_MAX  # imported when called: defined later
    plan, solo = lay["plan"], bool(lay.get("solo"))
    mp, got = lay.get("mag_pics") or "", {"n": 0, "b": 0}

    def pic(r):
        """An event's picture: a magazine's within its own budget, downloading only when allowed."""
        if mp and (got["n"] >= MAG_PIC_MAX or got["b"] >= MAG_PIC_BYTES):
            return ""
        d_ = event_image(r, fetch=False) if mp == "held" else event_image(r)
        got["n"] += bool(d_)
        got["b"] += len(d_) * 3 // 4
        return d_
    # What the issue itself leaves out goes from everything, the tear line and the text file included. A
    # card placed by hand still stands: placing one story is a plainer word than a filter on all of them.
    cut, ref, n_cut = plan.get("cut"), doc.get("ref"), 0
    for s in doc["sections"]:
        kept = [e for e in s["items"] if not plan_cut(e, cut, ref)]
        n_cut += len(s["items"]) - len(kept)
        s["items"] = kept
    secs = {s["key"]: [e for e in s["items"] if not e.get("alt") and not e.get("article")] for s in doc["sections"] if s["key"] != "tearline"}
    arts = {e["id"]: (s["key"], e) for s in doc["sections"] for e in s["items"] if e.get("article")}
    used, out, spare = set(), [], []
    for x in plan["blocks"]:
        x = dict(x, e=None)
        if x["k"] == "art" and x["a"] in arts:
            # An article is placed by name, not by slot: it keeps its block however the news moves.
            x["s"], x["e"] = arts[x["a"]]
            used.add(id(x["e"]))
        if x["k"] == "item":
            row = secs.get(x["s"]) or []
            if x["i"] < len(row) and id(row[x["i"]]) not in used:
                x["e"] = row[x["i"]]
                used.add(id(x["e"]))
            else:
                spare.append(x)
        out.append(x)
    for x in spare:
        x["e"] = next((e for e in secs.get(x["s"]) or [] if id(e) not in used), None)
        if x["e"]:
            used.add(id(x["e"]))
    outside = {(k[0], k[1]): v for k, v in (doc.get("outside_map") or {}).items()}
    for x in out:
        if x["k"] == "card":
            rule = x["o"].get("rule") or {}
            if rule.get("on"):
                # A card with a rule shows the first story its rule finds this issue that is not placed already.
                froms = rule["from"] or ([{"s": x["s"], "src": x["src"]}] if x["s"] else [])
                tally = {}
                es = rule_pick(x, doc, outside, R, used, ref, cut, froms, tally)
                if not es and rule["empty"] == "next" and rule["fb"]:
                    es = rule_pick(x, doc, outside, R, used, ref, cut, rule["fb"], tally)
                x["e"] = es[0] if es else None
                x["why"] = "" if es else rule_why(rule, tally)
            else:
                x["e"] = plan_card(doc, x, secs, used, solo, story)
            if x["e"]:
                used.add(id(x["e"]))
    for x in out:
        if x["k"] == "rel":
            # The other reports of the story it stands beside, oldest first, its own headline report left out.
            x["e"] = plan_card(doc, x, secs, used, solo, story)
            e, r_ = x["e"], R.get((x["e"] or {}).get("id"))
            ms = [m for m in sorted((r_ or {}).get("members") or [], key=lambda m: m.get("published") or 0) if m.get("url") != (e or {}).get("url")] if r_ else []
            x["rel"] = ([{"source": m["source"], "title": m["title"], "url": m["url"], "ts": m.get("published")} for m in ms]
                        or [{"source": q["source"], "title": q.get("title") or "", "url": q.get("url") or "", "ts": q.get("ts")} for q in (e or {}).get("also") or []])[:x["v"]["n"]]
    for x in out:
        e = x["e"]
        if e and (x["img"] or x["v"].get("ct") in ("article", "image")) and images and not e.get("img") and e.get("id") in R:
            e["img"] = pic(R[e["id"]])
    # A section block takes its section's entries no slot took, so a second block of the same section
    # carries on where the first stopped. A section from outside is only ever there, in its block. A
    # block that continues one starts empty: the page sends it what the block before had no room for.
    for x in out:
        if x["k"] != "part":
            continue
        if x["o"].get("topi") and x["o"]["topi"] != doc.get("issue"):
            x["o"] = dict(x["o"], top="")
        sec = outside.get((x["src"], x["s"])) if x["src"] else next((t for t in doc["sections"] if t["key"] == x["s"]), None)
        x["sec"], x["es"] = sec, []
        rule = x["o"].get("rule") or {}
        if rule.get("on") and not x["o"]["cont"]:
            # A rule picks on its own sources; it never takes a story from anywhere else, and what it leaves
            # runs on as before.
            froms, tally = rule["from"] or [{"s": x["s"], "src": x["src"]}], {}
            x["es"] = rule_pick(x, doc, outside, R, used, ref, cut, froms, tally)
            if not x["es"] and rule["empty"] == "next" and rule["fb"]:
                x["es"] = rule_pick(x, doc, outside, R, used, ref, cut, rule["fb"], tally)
            x["keep"] = not x["es"] and rule["empty"] == "keep"
            x["why"] = rule_why(rule, tally) if not x["es"] else ""
            base = sec or {"key": x["s"], "title": DOC_SECTIONS[x["s"]][0].upper(), "items": []}
            x["sec"] = dict(base, items=x["es"])
            used |= {id(e) for e in x["es"]}
            # A magazine's rule spots carry their pictures too, as a section block's do.
            if mp and images and x["img"]:
                for e in x["es"][:IMG_PER_DOC]:
                    if not e.get("img") and e.get("id") in R:
                        e["img"] = pic(R[e["id"]])
        elif sec and not x["o"]["cont"]:
            placed = {e.get("id") for t in list(doc["sections"]) + [v for v in outside.values() if v] for e in t["items"] if id(e) in used and e.get("id")} if x["o"]["skip"] else ()
            x["es"] = plan_rows(x, sec, used, solo, ref, cut, placed)
            used |= {id(e) for e in x["es"]}
            pics = 0
            for e in x["es"] if images else []:
                one = x["o"]["each"].get(item_key(e, x["s"])) or {}
                want = x["img"] if one.get("img") is None else one["img"]
                if want and pics < IMG_PER_DOC and not e.get("img") and e.get("id") in R:
                    e["img"] = pic(R[e["id"]])
                pics += bool(want)
    tear = next((s for s in doc["sections"] if s["key"] == "tearline"), None)
    carried = []
    if not tear and "tearline" in lay["sections"]:
        # No section left it anything; what the plan has no slot for may still go there.
        tear = {"key": "tearline", "title": "BEYOND THE TEAR LINE", "items": [], "note": TEAR_NOTE}
        doc["sections"].append(tear)
    if tear:
        room = TEAR_MAX - sum(1 for e in tear["items"] if not e.get("alt"))
        for k, row in secs.items():
            if k not in lay["tear_off"]:
                carried += [e for e in row if e["kind"] == "event" and e["tl"] and id(e) not in used]
        carried = sorted(carried, key=lambda e: -e["rank"])[:max(0, room)]
        tear["items"] = sorted(tear["items"] + [dict(e, carried=True, sub=None) for e in carried], key=lambda e: -e["rank"])
        used |= {id(e) for e in carried}
    doc["plan"] = {"pages": plan["pages"], "blocks": out, "used": used, "head": any(x["k"] == "head" for x in out), "cut": n_cut, "drop": plan.get("drop") or [],
                   "sheets": plan.get("sheets") or []}


def plan_outside(b, lay, links, link, images, R):
    """What the plan's section blocks ask for from outside this dossier: the whole picture, or another
    dossier's view of it. Each source is built on its own, so a dossier's filter and focus stay its own."""
    from piquet.editions import handoff_doc  # imported when called: defined later
    want = defaultdict(list)
    for x in lay["plan"].get("blocks") or []:
        if x["k"] in ("part", "card", "map", "track") and x["src"] and x["s"]:
            want[x["src"]].append(x["s"])
        rule = (x.get("o") or {}).get("rule") or {}
        if x["k"] in ("part", "card") and rule.get("on"):
            for fr in rule.get("from", []) + rule.get("fb", []):
                if fr.get("src"):
                    want[fr["src"]].append(fr["s"])
    out, docs = {}, {}
    for src, keys in want.items():
        sub_lay = {"preset": "custom", "sections": list(dict.fromkeys(keys)), "page": lay["page"], "detail": "full", "sources": 3, "plan": {"blocks": [], "pages": 1}, "solo": True}
        label = ""
        if src.startswith("h:"):
            r = db().execute("SELECT data FROM handoffs WHERE id=?", (src[2:],)).fetchone()
            if not r:
                continue
            h = json.loads(r[0])
            sub, label = handoff_doc(h, sub_lay, links, link, images), h["title"]
            R.update({k: v for k, v in h["events"].items() if k not in R})
        else:
            other, dx = outside_brief(src, b)
            sub = brief_doc(other, links, link, sub_lay, dx, images)
            R.update({k: v for k, v in other["reports"].items() if k not in R})
            label = (f"{other['kind']} {datetime.fromtimestamp(other['created'], TZ):%d %b}" if src.startswith("b:")
                     else src_label(src) if src.startswith("m:") else scope_label(src).split(" · ", 1)[-1] if src[:2] in SCOPE_ALL else "")
        docs[src] = sub
        out.update({(src, t["key"]): dict(t, title=f"{t['title']} · {label}".upper() if label else t["title"]) for t in sub["sections"]})
    return out, docs


def doc_catalog(doc):
    """What each section of a document offers a page, tab by tab, for the panel beside the pages. Every
    entry carries enough of itself to stay on a card after the brief it came from has gone."""
    def row(e, s):
        return {"key": item_key(e, s), "label": e.get("headline") or e.get("name") or s, "level": e.get("level") or "", "sub": e.get("sub") or "",
                "t": (e.get("more") or e.get("gist") or e.get("summary") or " ".join(e.get("lines") or []))[:1500], "u": e.get("url") or "", "by": e.get("source") or "", "m": " · ".join(e.get("meta") or []),
                "ts": e.get("posted") or 0, "id": e.get("id") or "", "rank": e.get("rank") or 0}
    out = []
    for t in doc["sections"]:
        if t["key"] == "tearline":
            continue
        items = [row(e, t["key"]) for e in t["items"] if not e.get("alt")]
        tabs = [{"key": "part", "label": {"war": "Theater cards", "groups": "Groups"}.get(t["key"], "Stories" if t["key"] in EVENT_SECTIONS else "Entries"), "items": items}]
        if t["key"] == "war" and doc.get("war_tracks"):
            tabs.append({"key": "track", "label": "Trackers", "items": [{"key": p["key"], "label": p["title"], "level": "", "sub": p["theater"], "t": "", "u": p["url"], "by": p["name"], "m": ""} for p in doc["war_tracks"]]})
        if t["key"] in ("war", "cip") and doc.get(t["key"] + "_map"):
            tabs.append({"key": "map", "label": "Map", "items": []})
        if t["key"] == "war":
            tabs.append({"key": "heat", "label": "Heat map", "items": []})
        out.append({"key": t["key"], "label": DOC_SECTIONS[t["key"]][0], "tabs": tabs})
    # The stories a cover leads with, highest ranked first, for a cover made into a page of its own.
    top = sorted(((t["key"], e) for t in doc["sections"] if t["key"] != "tearline" for e in t["items"] if e.get("kind") == "event" and not e.get("alt")),
                 key=lambda x: -x[1].get("rank", 0))
    seen, lead = set(), []
    for k, e in top:
        if e.get("id") not in seen:
            seen.add(e.get("id"))
            lead.append({"s": k, "key": item_key(e, k)})
        if len(lead) >= 6:
            break
    return {"sections": out, "top": lead}


def catalog_lay(lay, keys):
    return {"preset": "custom", "sections": keys, "page": (lay or {}).get("page") or "letter", "detail": "full", "sources": 2, "solo": True, "plan": {"pages": 1, "blocks": []}}


def brief_catalog(b, lay, d, src, links=True, link=short_url):
    """The catalogue of a source: the brief or handoff under an issue, or anything else named by src."""
    from piquet.editions import handoff_doc  # imported when called: defined later
    keys = [k for k in DOC_SECTIONS if k not in HANDOFF_SECTIONS and k not in ("tearline", "desk")]
    if src.startswith("h:"):
        r = db().execute("SELECT data FROM handoffs WHERE id=?", (src[2:],)).fetchone()
        if not r:
            raise LookupError("No such handoff")
        return doc_catalog(handoff_doc(json.loads(r[0]), catalog_lay(lay, list(HANDOFF_SECTIONS)), links, link))
    other, dx = outside_brief(src, b) if src else (b, d)
    return doc_catalog(brief_doc(other, links, link, catalog_lay(lay, keys), dx))


def outside_brief(src, b):
    """(the brief source src names, its dossier): the current brief, a brief by id, the whole picture, an
    app page ("m:" and its id), or another dossier's view. The dossier being printed holds a narrowed copy,
    so the whole comes from the store."""
    if src == "current":
        return current_brief(), None
    if src.startswith("m:"):
        mid, flt = pol_from(src)
        return module_brief(mid, flt), None
    if src[:2] in ("w:", "g:", "c:"):
        return scope_brief(src, b), None
    if src[:2] in ("r:", "k:"):
        return filter_brief(src, b), None
    row = db().execute("SELECT data FROM briefs WHERE id=?", (src[2:] if src.startswith("b:") else b.get("id"),)).fetchone()
    whole = json.loads(row[0]) if row else b
    x = dossier(src) if src != "all" and not src.startswith("b:") else None
    return (dossier_scope(x, focus_brief(x, whole) if focus_on(x) else whole), x) if x else (whole, None)


CURRENT = {"at": 0, "b": None}
# App pages a page can draw on, as the editor lists them. SC Daily Brief is its reports, not events.
MODULE_SOURCES = tuple(k for k in MODULES if k != "simplycyber")
# The app pages as sources, kept ready: the week's brief and each page's events, made once for each
# picture, so picking one in editorial mode or drawing a page from one never waits on the build.
MODULE_DAYS = 7
MODULE_CACHE = {"gen": None, "b": None, "ids": {}, "busy": False}
MODULE_LOCK = threading.Lock()


def module_ids(mid, p=None, flt=None):
    """The events an app page shows now, by id. For Politics, flt narrows it to a desk, a place, a kind
    or a subject, whatever the page itself is set to show."""
    p = p or profile()
    if mid == "politics" and flt:
        return {e["id"] for e in pol_narrow(p, flt) if e.get("id")}
    v = module_view(mid, p) if mid in MODULES else {}
    return {e["id"] for e in v.get("events") or [] if e.get("id")}


# A source drawn from the Politics page, narrowed: "m:politics?d=house&w=Ohio&k=campaigns&t=firearms".
# d: a desk, w: national, oconus or a state, k: a kind of action, t: a subject. Each is one pick.
SRC_MAX = 160
POL_WHERE = {"national": "National", "oconus": "OCONUS"}


def pol_from(src):
    """(app page id, Politics filter or None) from a source's name."""
    mid, _, q = src[2:].partition("?")
    if mid != "politics" or not q:
        return mid, None
    got = {k: v[0] for k, v in parse_qs(q).items() if v}
    flt = {}
    if got.get("d") in desks():
        flt["d"] = got["d"]
    if got.get("w") in POL_WHERE or got.get("w") in POL_STATES:
        flt["w"] = got["w"]
    if got.get("k") in POL_KINDS:
        flt["k"] = got["k"]
    if got.get("t") in POL_TOPICS:
        flt["t"] = got["t"]
    return mid, flt or None


def pol_flt_label(flt):
    names = {"d": lambda v: desks()[v]["name"], "w": lambda v: POL_WHERE.get(v, v), "k": lambda v: POL_KINDS[v][0], "t": lambda v: POL_TOPICS[v][0]}
    return " · ".join(names[k](flt[k]) for k in "dwkt" if k in flt)


def src_label(src):
    """What an app-page source is called: the page's name, and for Politics what it is narrowed to."""
    mid, flt = pol_from(src)
    if mid not in MODULES:
        return ""
    return module_def(mid)["name"] + (" · " + pol_flt_label(flt) if flt else "")


def pol_narrow(p, flt):
    """The Politics page's events narrowed by a filter. A state not on the page is read for this alone,
    from what the picture has; desks, kinds and subjects stand in for the page's own picks."""
    c = pol_cfg(p)
    w = flt.get("w")
    c = dict(c, national=c["national"] or w in (None, "national"),
             states=c["states"] + ([w] if w in POL_STATES and w not in c["states"] else []),
             desks=[flt["d"]] if flt.get("d") else c["desks"], kinds=[flt["k"]] if flt.get("k") else c["kinds"],
             topics=[flt["t"]] if flt.get("t") else c["topics"], words="" if flt.get("t") else c["words"])
    v = politics_view(dict(p, politics=c))
    out = []
    for e in v["events"]:
        m = e.get("pol") or {}
        if w == "oconus" and "oconus" not in m.get("scopes", []):
            continue
        if w and w != "oconus" and w not in m.get("scopes", []):
            continue
        if flt.get("d") and flt["d"] not in m.get("desks", []) and not m.get("flags"):
            continue
        out.append(e)
    return out


def module_warm():
    """Builds the cache for the picture now in: the brief, and the events of each app page that is on."""
    with MODULE_LOCK:
        gen, p = PICTURE.get("generated"), profile()
        b = make_brief("CUR", pic=PICTURE if PICTURE.get("reports") else None, opts={"save": False, "hours": MODULE_DAYS * 24})
        ids = {m: module_ids(m, p) for m in MODULE_SOURCES if m in enabled_modules(p)}
        MODULE_CACHE.update(gen=gen, b=b, ids=ids)


def module_warm_soon():
    """Brings the cache up to the newest picture in the background, once at a time."""
    if MODULE_CACHE["busy"]:
        return
    MODULE_CACHE["busy"] = True

    def go():
        try:
            module_warm()
        except Exception as e:
            log(f"app page sources: {e}")
        finally:
            MODULE_CACHE["busy"] = False
    threading.Thread(target=go, daemon=True, name="module-cache").start()


def module_sources_used():
    """True when any dossier or publication draws a page from an app page."""
    from piquet.editions import pubs  # imported when called: defined later
    lays = [d["format"].get("layout") or {} for d in dossiers()] + [x.get("layout") or {} for x in pubs().values()]
    return any(str(b.get("src") or "").startswith("m:") for x in lays for b in ((x.get("plan") or {}).get("blocks") or []) if isinstance(b, dict))


def module_views_warm():
    """Each app page that is on, built for the new picture in the background, so opening one reads it ready-made."""
    def go():
        p = profile()
        for m in MODULES:
            if m in enabled_modules(p) and m != "simplycyber":
                try:
                    module_view(m, p)
                except Exception as e:
                    log(f"app page {m}: {e}")
    threading.Thread(target=go, daemon=True, name="module-views").start()


def module_fresh():
    """After a new picture: the cache follows it, when the cache is in use; the app pages are built ahead either way."""
    try:
        if MODULE_CACHE["b"] is not None or module_sources_used():
            module_warm_soon()
        else:
            module_views_warm()
    except Exception as e:
        log(f"app page sources: {e}")


def module_brief(mid, flt=None):
    """A brief of what an app page (Politics, Religion, Cyber and the rest) shows: the picture over the
    past week, narrowed to that page's events. It comes from the cache, which a newer picture refreshes
    behind it; only the very first pick waits for the build."""
    if MODULE_CACHE["b"] is None:
        module_warm()
    elif MODULE_CACHE["gen"] != PICTURE.get("generated"):
        module_warm_soon()
    key = mid + ("?" + urlencode(sorted(flt.items())) if flt else "")
    ids = MODULE_CACHE["ids"].get(key)
    if ids is None:
        ids = MODULE_CACHE["ids"][key] = module_ids(mid, flt=flt)
    whole = MODULE_CACHE["b"]
    # Only the page's events: the general picture's own sections have nothing to do with it.
    return dict(whole, reports={i: r for i, r in whole["reports"].items() if i in ids},
                war=[], groups=[], cip=None, kev=None, wire=None, shows=None, radio=None)


# One theater, group or command as a source: the issue's brief narrowed to it. Its card, its stories, the forces
# in and around it and its place on the map, for a page or a spot rule to draw on like any other source.
SCOPE_KINDS = {"w": "War Room", "g": "Group", "c": "Command"}
# A region or a topic as a source too: the issue's stories in that region, or on that topic.
SCOPE_ALL = ("w:", "g:", "c:", "r:", "k:")


def scope_menu():
    """Every theater, group and area command, as the editor lists them among the sources."""
    return ([{"id": "w:" + t["id"], "name": f"War Room · {t['name']}"} for t in load_theaters()]
            + [{"id": "g:" + g["id"], "name": f"Group · {g['name']}"} for g in load_groups()]
            + [{"id": "c:" + c["id"], "name": f"Command · {c['short']}"} for c in commands_all() if c.get("kind") == "area"]
            + [{"id": "r:" + r, "name": f"Region · {r}"} for r in LEX.get("regions") or {}]
            + [{"id": "k:" + k, "name": f"Topic · {label}"} for k, label in RANK_TOPICS])


def scope_label(src):
    return next((x["name"] for x in scope_menu() if x["id"] == src), "")


def scope_target(src):
    """(kind, id, name, theaters, commands, countries) of a w:, g: or c: source; LookupError for none."""
    kind, _, sid = str(src or "").partition(":")
    if kind == "g":
        g = next((x for x in load_groups() if x["id"] == sid), None)
        if not g:
            raise LookupError("No such group")
        return kind, sid, g["name"], [], set(), set()
    if kind == "w":
        th = [t for t in load_theaters() if t["id"] == sid]
        if not th:
            raise LookupError("No such theater")
        coms, name = set(commands_of_theater(th[0])), th[0]["name"]
    elif kind == "c":
        c = next((x for x in commands_all() if x["id"] == sid), None)
        if not c:
            raise LookupError("No such command")
        th, coms, name = [t for t in load_theaters() if sid in commands_of_theater(t)], {sid}, c["short"]
    elif kind == "x":
        # The whole world (the CIP map): every theater and every area command.
        th, coms, name = load_theaters(), {c["id"] for c in commands_all() if c.get("kind") == "area"}, "The world"
        if sid in MAP_SECTION:
            # A section of the CIP map: the theaters with a country in it, the area commands whose frame reaches it.
            name, b = MAP_SECTION[sid]
            th = [t for t in th if any(in_box(dep_point(c), b) for c in t.get("countries") or [])]
            hit = lambda cb: cb and not (cb[2] < b[0] or cb[0] > b[2] or cb[3] < b[1] or cb[1] > b[3])
            coms = {c["id"] for c in commands_all() if c.get("kind") == "area" and hit(c.get("box"))}
    else:
        raise LookupError("No such theater, group or command")
    return kind, sid, name, th, coms, {c for t in th for c in t.get("countries") or []}


def scope_hit(kind, sid, places, r):
    """Fighting reported mainly in a theater's or command's countries."""
    return bool(WARLIKE & set(r.get("categories") or [])) and bool(
        set((r.get("countries") or [])[:2]) & places or kind == "c" and command_of((r.get("countries") or [""])[0]) == sid)


def scope_pic_ids(key, i):
    rows = (PICTURE.get("war") or {}).get("theaters", []) if key == "war" else PICTURE.get("groups") or []
    return set(next((x.get("ids") or [] for x in rows if x["id"] == i), []))


def scope_brief(src, b):
    """The brief (the whole issue, not a dossier's narrowed copy) as far as one theater, group or command reaches:
    the events the War Room or Groups put there, and for a theater or command the fighting reported mainly in
    its countries; its own entry in the War Room or Groups; the forces listed around it; its command."""
    kind, sid, _, th, coms, places = scope_target(src)
    row = db().execute("SELECT data FROM briefs WHERE id=?", (b.get("id"),)).fetchone() if b else None
    whole = json.loads(row[0]) if row else (b or current_brief())
    R = whole.get("reports") or {}
    out = dict(whole, cip=None, kev=None, wire=None, shows=None, radio=None)
    if kind == "g":
        ids = scope_pic_ids("groups", sid) | {e.get("id") for x in whole.get("groups") or [] if x.get("id") == sid
                                              for e in (x.get("lead") if isinstance(x.get("lead"), list) else [x.get("lead")]) if isinstance(e, dict)}
        out.update(war=[], groups=[x for x in whole.get("groups") or [] if x.get("id") == sid], deps=None, commands=None)
    else:
        tids, names = {t["id"] for t in th}, {t["name"] for t in th}
        ids = set().union(*(scope_pic_ids("war", t) for t in tids)) if tids else set()
        ids |= {i for i, r in R.items() if scope_hit(kind, sid, places, r)}
        dp, cm = whole.get("deps"), whole.get("commands")
        out.update(war=[x for x in whole.get("war") or [] if x.get("id") in tids], groups=[],
                   deps=dict(dp, forces=[f for f in dp.get("forces") or [] if names & set(f.get("theaters") or [])]) if dp else None,
                   commands=dict(cm, commands=[x for x in cm.get("commands") or [] if x.get("id") in coms]) if cm else None)
    out["reports"] = {i: r for i, r in R.items() if i in ids}
    return out


def filter_brief(src, b):
    """The brief narrowed to one region (r:) or one topic (k:): its stories there or on it, and none of the
    War Room, groups, deployments or feeds."""
    kind, _, key = str(src).partition(":")
    if kind == "r" and key not in (LEX.get("regions") or {}) or kind == "k" and key not in dict(RANK_TOPICS):
        raise LookupError("No such region or topic")
    row = db().execute("SELECT data FROM briefs WHERE id=?", (b.get("id"),)).fetchone() if b else None
    whole = json.loads(row[0]) if row else (b or current_brief())
    R = whole.get("reports") or {}

    def on(r):
        if kind == "r":
            return key in (r.get("regions") or [])
        try:
            return key in event_topics(r)
        except (KeyError, TypeError, AttributeError):
            return key in (r.get("categories") or {})
    return dict(whole, reports={i: r for i, r in R.items() if on(r)}, war=[], groups=[], deps=None, commands=None,
                cip=None, kev=None, wire=None, shows=None, radio=None)


def current_brief():
    """A brief of the picture as it stands, made once in ten minutes however often a page redraws."""
    if not CURRENT["b"] or time.time() - CURRENT["at"] > 600:
        CURRENT.update(b=make_brief("CUR", pic=PICTURE if PICTURE.get("reports") else None), at=time.time())
    return CURRENT["b"]


def doc_finish(doc, lay):
    """What a publication sets for itself, on any document: its masthead, who wrote each comment, and who
    signs it. A precedence set by hand is the editor's own call, so it replaces the computed one."""
    m, ppl = lay.get("mast") or {}, people()
    doc["app"] = m.get("name") or doc["app"]
    doc["name"] = m.get("name") or ""
    doc["paper"] = m.get("name") or doc.get("paper")
    doc["title"] = m.get("title") or doc["title"]
    doc["tag"] = m.get("tag") or TAGLINE
    doc["precedence"] = m.get("level") or doc["precedence"]
    doc["people"] = ppl
    by = (lay.get("plan") or {}).get("by") or {}
    for s in list(doc.get("sections") or []) + list(doc.get("outside") or []):
        for e in s["items"]:
            e["note_by"] = note_label(by.get(e.get("id") or item_key(e, s["key"])), ppl)
    return doc


def focus_layout(lay, d):
    """The layout as a dossier with its own focus reads it: without the general picture's sections, and,
    on a preset, with its picks right after the opening section. Custom layouts keep what was picked."""
    if not (d and focus_on(d)):
        return lay
    # Shows are the reader's own choice, so a custom layout that names them keeps them.
    secs = [k for k in lay["sections"] if k not in GENERAL_SECTIONS or (k in ("shows", "radio") and lay["preset"] == "custom")]
    if lay["preset"] != "custom" and "picks" not in secs:
        secs.insert(1 if secs and secs[0] in ("front", "bluf") else 0, "picks")
    if lay["preset"] != "custom" and "today" not in secs and d["focus"]["religion"]["faiths"]:
        secs.insert(secs.index("picks") if "picks" in secs else 0, "today")
    return dict(lay, sections=secs)


def clean_layout(lay):
    """A layout from the Dossiers page, as stored: the preset's name, and the fields when custom."""
    lay = doc_layout(lay if isinstance(lay, dict) else {})
    return {"preset": lay["preset"], **{k: lay[k] for k in LAYOUT_FINISH}, **({k: lay[k] for k in LAYOUT_KEYS} if lay["preset"] == "custom" else {})}


def layouts_meta():
    return {"theaters": [{"id": t["id"], "name": t["name"]} for t in load_theaters()], "presets": {k: {**v} for k, v in DOC_LAYOUTS.items()},
            "sections": {k: {"label": a, "about": b} for k, (a, b) in DOC_SECTIONS.items() if k not in HANDOFF_SECTIONS},
            "handoff_sections": {k: v[0] for k, v in HANDOFF_SECTIONS.items()},
            "pages": {k: v[0] for k, v in PDF_PAGES.items()}, "details": DOC_DETAILS, "breaks": DOC_BREAKS,
            "orders": DOC_ORDERS, "modes": SECTION_MODES, "sizes": SECTION_SIZES, "views": SECTION_VIEWS,
            "covers": DOC_COVERS, "backs": DOC_BACKS, "tones": DOC_TONES, "plan_details": PLAN_DETAILS,
            "plan_sizes": {str(k): v for k, v in PLAN_SIZES.items()}, "plan_pages": PLAN_PAGES, "tear_rest": TEAR_REST,
            "foot_modes": FOOT_MODES, "foot_default": FOOT_DEFAULT, "art_img_all": ART_IMG_ALL, "desk": DOC_SECTIONS["desk"][0],
            "looks": SECTION_LOOKS, "cover_plans": COVER_PLANS, "info_kinds": INFO_KINDS, "img_focus": IMG_FOCUS, "link_looks": LINK_LOOKS, "rule_empty": RULE_EMPTY, "rule_sorts": RULE_SORTS, "fsz_roles": {k: v[0] for k, v in FSZ_ROLES.items()}, "fsz_range": [FSZ_MIN, FSZ_MAX], "fonts": {k: v[0] for k, v in FONTS.items()}, "font_roles": FONT_ROLES, "pal_keys": PAL_KEYS, "themes": THEMES, "margins": PAGE_MARGINS, "fig_looks": FIG_LOOKS, "level_colors": LEVEL_COLOR, "page_presets": {k: {"label": a, "rects": b} for k, (a, b) in PAGE_PRESETS.items()},
            "look_fields": {"modes": SECTION_MODES, "views": SECTION_VIEWS, "texts": LOOK_TEXTS, "frames": LOOK_FRAMES, "aligns": LOOK_ALIGNS},
            "seal_methods": {k: v[0] for k, v in SEAL_METHODS.items()}, "note_verbs": NOTE_VERBS, "logos": LOGOS,
            "fav_cover": FAV_COVER, "fav_sizes": FAV_SIZES, "fav_end": FAV_END,
            "card_types": CARD_TYPES, "page_types": PAGE_TYPES, "page_span": PAGE_SPAN, "story_sizes": STORY_SIZES, "source_extra": SOURCE_EXTRA, "plan_img_all": PLAN_IMG_ALL,
            "card_looks": CARD_LOOKS, "card_spots": CARD_IMG_SPOTS, "card_sizes": {str(k): v for k, v in CARD_IMG_SIZES.items()}, "card_lengths": CARD_LENGTHS, "card_parts": CARD_PARTS,
            "text_styles": TEXT_STYLES, "text_align": TEXT_ALIGN, "text_fonts": TEXT_FONTS, "look_sorts": LOOK_SORTS, "levels": list(LEVELS)}


# How each page of the app is arranged, by page name: its blocks' order, width, tone and the rest, its
# title and foot, and articles of the reader's own. Shared by every browser that opens this Piquet.
PAGE_WIDTHS = (2, 3, 4, 5, 6, 7, 8, 9, 10, 12)
PAGE_ZOOMS = (0, 80, 90, 110, 125, 150)
PAGE_HEIGHTS = (0, 240, 360, 520, 720)
PAGES_MAX, PAGE_STORIES = 4_000_000, 100
PAGE_CARD_LENGTHS = {"head": "Headline only", "short": "With source", "full": "Everything"}


def clean_card_look(x):
    """How a page's story cards are set, or one story's: its picture's place, how much it says, its width."""
    x = x if isinstance(x, dict) else {}
    return {"ip": x.get("ip") if known(x.get("ip"), CARD_IMG_SPOTS) else "", "len": x.get("len") if known(x.get("len"), PAGE_CARD_LENGTHS) else "",
            "cols": max(0, min(6, as_int(x.get("cols"), 0))), "w": max(0, min(4, as_int(x.get("w"), 0)))}


def clean_page(p):
    """One page's arrangement, each field checked, or None when there is nothing to keep."""
    if not isinstance(p, dict):
        return None
    keep = lambda v, ok, d=0: v if known(v, ok) else d
    each = {str(k)[:80]: clean_card_look(v) for k, v in list((p.get("ev") if isinstance(p.get("ev"), dict) else {}).items())[-PAGE_STORIES:]}
    blocks = {}
    for k, x in list((p.get("b") if isinstance(p.get("b"), dict) else {}).items())[:150]:
        if isinstance(x, dict):
            blocks[str(k)[:80]] = {"w": keep(x.get("w"), PAGE_WIDTHS), "z": keep(x.get("z"), PAGE_ZOOMS), "h": keep(x.get("h"), PAGE_HEIGHTS),
                                   "tone": keep(x.get("tone"), DOC_TONES, ""), "hide": bool(x.get("hide")), "noimg": bool(x.get("noimg")),
                                   "note": str(x.get("note") or "").strip()[:1500]}
    return {"order": [str(k)[:80] for k in (p.get("order") if isinstance(p.get("order"), list) else [])[:150]], "b": blocks,
            "title": str(p.get("title") or "").strip()[:80], "foot": str(p.get("foot") or "").strip()[:400],
            "tone": keep(p.get("tone"), DOC_TONES, ""), "articles": clean_articles(p.get("articles")),
            "pin": clean_stories(p.get("pin")), "hide": clean_stories(p.get("hide")), "card": clean_card_look(p.get("card")), "f": clean_filter(p.get("f")),
            "sort": [str(k)[:80] for k in (p.get("sort") if isinstance(p.get("sort"), list) else [])[-PAGE_STORIES * 4:]], "ev": {k: v for k, v in each.items() if any(v.values())}}


def clean_stories(rows):
    """Stories pinned or hidden on a page: each event's id and its headline, for the list that undoes it.
    The newest are kept, past the limit; an event gone from Piquet stays listed until it is cleared."""
    out = {}
    for x in (rows if isinstance(rows, list) else [])[-PAGE_STORIES:]:
        if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"].strip():
            out[x["id"][:80]] = {"id": x["id"][:80], "title": str(x.get("title") or "")[:200]}
    return list(out.values())


# The outlets whose stories may lead a Catholic magazine's cover (Catholic News Agency).
COVER_AGENCY = {"catholic": ("catholic news agency", "ewtn news", "ewtnnews.com", "catholicnewsagency.com")}


FEATURE_HOLD = 24 * 3600   # a starred front-page story leads the issues built within a day of the star


def clean_feature(f):
    """The story the editor starred for the front page: its event id and when it was starred, or {}."""
    if not isinstance(f, dict) or not isinstance(f.get("key"), str) or not f["key"].strip():
        return {}
    try:
        at = float(f.get("at") or 0)
    except (TypeError, ValueError):
        return {}
    return {"key": f["key"].strip()[:120], "at": at} if at > 0 else {}


def feature_cover(doc, R, lay, ref):
    """(picture or None, headline, credit) for the story starred as the front-page feature, when it is in this
    issue and was starred within FEATURE_HOLD of it; else None, and the cover goes by its rules."""
    f = lay.get("feature") or {}
    k = f.get("key")
    if not k or k not in R or not 0 <= ref - (f.get("at") or 0) < FEATURE_HOLD:
        return None
    e = next((e for s in doc["sections"] for e in s["items"] if e.get("kind") == "event" and e.get("id") == k), None) or {}
    head = e.get("headline") or R[k].get("headline") or ""
    if not head:
        return None
    img = e.get("img") or event_image(R[k])
    src = e.get("source") or R[k].get("headline_source") or ""
    return img or None, head, f"Picture: {src}".strip() if img else ""


def faith_cover(doc, R, d):
    """(picture, headline, credit) for a faith dossier's magazine cover, or None: the faith's own agency's story at
    Priority or above when it has a picture; else the day's saint from its "today" sources; else the agency's
    best-ranked story with a picture. None lets the cover take the top story's picture, as any magazine does."""
    from piquet.pages import faith_today  # imported when called: defined later
    faiths = d["focus"]["religion"]["faiths"]
    names = {n for k in faiths for n in COVER_AGENCY.get(k, ())}
    evs = sorted((e for s in doc["sections"] for e in s["items"] if e["kind"] == "event" and e.get("id") in R), key=lambda e: -e["rank"])
    seen, agency = set(), []
    for e in evs:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        ms = R[e["id"]].get("members") or []
        if any((m.get("source") or "").lower() in names or base_domain(host_of(m.get("url") or "")) in names for m in ms):
            agency.append(e)

    def story(e):
        img = e.get("img") or event_image(R[e["id"]])
        return (img, e["headline"], f"Picture: {e.get('source') or R[e['id']].get('headline_source') or ''}".strip()) if img else None
    for e in agency[:6]:
        if e["level"] in ("FLASH", "IMMEDIATE", "PRIORITY"):
            got = story(e)
            if got:
                return got
    for k in faiths:
        for it in faith_today(k):
            if it.get("img"):
                img = image_data(it["img"])
                if img:
                    who = "Vatican News" if "vaticannews.va" in it["img"] else base_domain(host_of(it["img"]))
                    doc["cover_text"] = " ".join(x for x in it.get("lines") or [] if not x.startswith("Also:"))[:1500]
                    # The write-up is on the cover now, so the TODAY section's card for the same saint keeps only its
                    # title, link and the day's other saints (it ran twice, on the cover and in TODAY).
                    for sec in doc["sections"]:
                        for x in sec["items"] if sec.get("key") == "today" else ():
                            if x.get("kind") == "stat" and (x.get("name") or "").endswith(it["title"]):
                                x["lines"] = [y for y in x["lines"] if y.startswith("Also:")]
                    return img, f"{it.get('name') or 'Today'}: {it['title']}", f"Picture: {who}"
    for e in agency[:6]:
        got = story(e)
        if got:
            return got
    return None


MAG_FLOW_PICS, MAG_FLOW_BYTES = 24, 6_000_000     # a flowing magazine's pictures, all told (the push takes 12 MB)


def brief_prose_context(r):
    """A story's "Context: PROSE …, p. N" line when it is about a theater the book holds (piquet/encpages.py), else ""."""
    from piquet.encpages import prose_context  # imported when called: defined later
    return prose_context(r.get("headline") or "")


def brief_doc(b, links=True, link=tidy_url, layout=None, d=None, images=False):
    """The brief as a document. d: the dossier it goes to, whose own priorities rank it.
    images: Flash and Immediate entries carry their article's picture (for the PDF). "plan": only the
    pictures an editorial plan's blocks ask for, for the page on screen."""
    from piquet.profiles import ENTITY_FORMS, entities_kept, entity_held, frame_label  # imported when called: defined later
    from piquet.traces import traces_list  # imported when called: defined later
    lay = focus_layout(doc_layout(layout), d if b.get("focus") else None)
    plan = lay.get("plan") or {}
    hide, notes = set(plan.get("hide") or []), plan.get("notes") or {}
    parts = [x for x in plan.get("blocks") or [] if x["k"] == "part"]
    R, ref, detail, n_also = b["reports"], b["created"], lay["detail"], lay["sources"]
    dev = {x["id"]: x["delta"] for x in b.get("developing", [])}
    seen_ids, seen_heads, seen_urls, quoted = set(), set(), set(), set()
    by_id, by_head, near = {}, {}, []
    index = PICTURE.get("index", {})
    pics = [0, 0]
    # Magazine pictures on a layout that flows (no plan): any story may carry one, not only Flash and Immediate, up to a
    # magazine's own budget, so a quiet feed (a faith dossier's) still reads lively and runs on with no gaps.
    mag_flow = bool(lay.get("mag_pics")) and not (lay.get("plan") or {}).get("auto") and not (lay.get("plan") or {}).get("blocks")
    pic_cap = (MAG_FLOW_PICS, MAG_FLOW_BYTES) if mag_flow else (IMG_PER_DOC, IMG_DOC_BYTES)

    def head_key(t):
        return norm_title(t or "") or (t or "").strip().lower()

    def take(r, prominent=True):
        """An event's entry, or None when the event, its headline or its article is already in.
        An event whose headline is all but the same as one already in is the same story the
        clustering split: its outlets join that entry's instead of a second entry."""
        url = link(read_url(r))
        if r["id"] in hide or r["id"] in seen_ids or head_key(r["headline"]) in seen_heads or url in seen_urls:
            return None
        tk = {w for w in head_key(r["headline"]).split() if len(w) > 2}
        for t2, e2 in near:
            if len(tk) >= 4 and len(tk & t2) / len(tk | t2) >= 0.75:
                seen_ids.add(r["id"])
                e2["outlets"] += [x for x in r.get("sources") or [r["headline_source"]] if x not in e2["outlets"]]
                return None
        seen_ids.add(r["id"])
        seen_heads.add(head_key(r["headline"]))
        seen_urls.add(url)
        style = ("full" if prominent else "compact") if detail == "mixed" else detail
        meta = [where_text(r), f"{r['n_sources']} outlet{'s' if r['n_sources'] != 1 else ''}"]
        if r["id"] in dev:
            meta.append(f"+{dev[r['id']]} since the last brief")
        ctx = brief_prose_context(r)
        if ctx:
            meta.append(ctx)          # the figure lives in PROSE; the brief stays short
        e = {"kind": "event", "id": r["id"], "rank": brief_rank(b, r["id"]),
             "tl": r["level"] in ("FLASH", "IMMEDIATE", "PRIORITY") or bool(r.get("heavy")), "level": r["level"], "headline": TITLE_LABEL.sub("", r["headline"].strip()) or r["headline"].strip(),
             "style": style, "meta": meta,
             "posted": posted_at(r), "first": r.get("first_seen"), "first_by": first_by(r), "latest": r.get("last_seen"),
             "heavy": bool(r.get("heavy")),
             "summary": gist(r, 300) if style == "full" else "", "figures": push_figures(r) if style == "full" else [],
             "source": r["headline_source"], "url": url if links else "", "also": [],
             "flag": flag_uri(r["countries"][0]) if r.get("countries") else None,
             "outlets": [r["headline_source"]] + [x for x in r.get("sources") or [] if x != r["headline_source"]]}
        if plan:
            # A block can ask for more of an event than the layout's detail gives it.
            e.update(gist=gist(r, 300) if r.get("members") else "", more=gist(r, 1400) if r.get("members") else "", figs=push_figures(r), note=notes.get(r["id"], ""))
        if images is True and (r["level"] in IMG_LEVELS or mag_flow) and pics[0] < pic_cap[0] and pics[1] < pic_cap[1]:
            e["img"] = event_image(r)
            pics[0] += bool(e["img"])
            pics[1] += len(e["img"]) * 3 // 4
        if style != "headline" and n_also and links:
            outs = {r["headline_source"]}
            for m in sorted(r["members"], key=lambda m: -(m.get("published") or 0)):
                if len(e["also"]) >= n_also:
                    break
                if m["source"] in outs or not m.get("url") or "news.google.com" in m["url"]:
                    continue
                mu = link(m["url"])
                if mu == url:
                    continue
                outs.add(m["source"])
                e["also"].append({"source": m["source"], "title": m["title"], "ts": m.get("published"), "url": mu})
        by_id[r["id"]] = e
        by_head[head_key(r["headline"])] = e
        near.append((tk, e))
        return e

    def mention(label, text, source="", ts=None, url="", rid=None):
        """A report quoted under a theater, group, the CIP or The Wire. One the document lists as an
        event points to that entry; one quoted already is left out; the rest carry outlet, time and link."""
        k = head_key(text)
        if not k:
            return None
        see = by_id.get(rid) or by_head.get(k)
        if see:
            # It keeps a link of its own, so a lead is followable where it is quoted.
            return {"label": label, "text": text.strip(), "see": see, "ts": see["posted"],
                    "url": see.get("url") or (link(url) if url and links else "")}
        if k in quoted:
            return None
        quoted.add(k)
        url = link(url) if url and links else ""
        if rid in R:
            # The event is quoted here, so a section built after this one does not list it again.
            seen_ids.add(rid)
            seen_heads.add(k)
            seen_urls.add(url)
        return {"label": label, "text": text.strip(), "source": source, "ts": ts, "url": url}

    def story_of(i):
        """An event a card asks for that no section here lists: its entry, built for the card alone."""
        if i in by_id or i not in R:
            return by_id.get(i)
        seen_ids.discard(i)
        seen_heads.discard(head_key(R[i]["headline"]))
        seen_urls.discard(link(read_url(R[i])))
        near.clear()
        return take(R[i], True)

    def lead_of(x, label="Lead"):
        """A theater's or group's lead event. Briefs from before leads kept their link and time
        find them from the event."""
        x = x if isinstance(x, dict) else {"headline": x}
        r = R.get(x.get("id")) or index.get(x.get("id"))
        url = x.get("url") or (read_url(r) if r else "")
        ts = x.get("posted") or (posted_at(r) if r else x.get("last_seen"))
        return mention(label, x.get("headline") or "", x.get("source") or (r or {}).get("headline_source", ""), ts, url, x.get("id"))

    def newest_first(entries):
        if lay["order"] != "newest":
            return entries
        return sorted(entries, key=lambda e: -(e.get("posted") or e.get("ts") or 0))

    def ranked(ids):
        return sorted((i for i in ids if i in R), key=lambda i: -brief_rank(b, i))

    # A magazine's day lifts how many stories each zone and region shows.
    caps = b.get("caps") if isinstance(b.get("caps"), dict) else {}

    def zone_events(ids, cap):
        """Up to cap events, picked in rank order. Flash and Immediate events and the top two get
        full entries in the mixed detail."""
        out = []
        for i in ranked(ids):
            if len(out) >= cap:
                break
            e = take(R[i], R[i]["level"] in ("FLASH", "IMMEDIATE") or len(out) < 2)
            if e:
                out.append(e)
        return newest_first(out)

    c = b["counts"]
    built = datetime.fromtimestamp(ref, TZ)
    began = datetime.fromtimestamp((d or {}).get("created") or datetime(datetime.fromtimestamp(ref, TZ).year, 1, 1, tzinfo=TZ).timestamp(), TZ).date()
    day = datetime.fromtimestamp(ref, TZ).date()
    doc = {"issue": b.get("id") or "", "paper": (d["name"] if d else APP), "vol": day.year - began.year + 1, "no": (day - began).days + 1, "date": f"{day:%A, %B} {day.day}, {day.year}",
           "edition": b.get("edition") or {"AM": "Morning", "MD": "Midday", "PM": "Evening"}.get(b.get("kind"), "Special"),
           "app": APP.upper(), "title": b["title"].upper(), "precedence": b["precedence"], "dtg": b["dtg"],
           "for": d["name"] if d else "", "ao": b.get("ao_label") or "",
           "window": b["window_text"], "built": f"{built:%a %d %b %Y %H:%M} {built.tzname() or ''}".strip(),
           "ref": ref, "layout": lay, "empty": nothing_new(b, links=links and not d), "bottom": [], "levels": {}, "stale": brief_stale(b),
           "exact_times": True,         # Every posting's date and time, as the handoffs print them, never "hours old"
           "warn": [w for w in warn_lines(b) if not w.startswith("MAY BE MISSING NEWS")],
           "sections": [], "end": []}
    # A quiet window still carries The Wire, the War Room and the trackers when there are any.
    # A faith dossier's day (its feast, readings, the date) goes out even when no news came in.
    faith_day = bool(d and b.get("focus") and focus_on(d) and d["focus"]["religion"]["faiths"] and "today" in lay["sections"])
    written = [x for x in lay.get("articles") or [] if x["headline"] and (not x["until"] or x["until"] >= day.isoformat())]
    if doc["empty"] and not (b.get("wire") or b.get("shows") or b.get("radio") or b.get("war") or faith_day or written or plan.get("blocks")):
        return doc_finish(doc, lay)

    lv = Counter(r["level"] for r in R.values())
    regs = Counter(r["regions"][0] for r in R.values() if r.get("regions"))
    cats = Counter(r["primary"] for r in R.values() if r.get("primary"))
    doc["levels"] = {k: lv[k] for k in LEVELS}
    doc["summary"] = brief_summary(b, [r for r in R.values() if r["id"] not in hide]) if R else []
    doc["bottom"] = [f"{c['notable']} notable event{'s' if c['notable'] != 1 else ''}: "
                     + ", ".join(f"{lv[k]} {k.title()}" for k in LEVELS if lv[k]) + "."]
    if regs:
        doc["bottom"].append("Most active: " + ", ".join(f"{k} ({v})" for k, v in regs.most_common(3)) + ".")
    if cats:
        doc["bottom"].append(f"Leading theme: {cats.most_common(1)[0][0]}.")
    if dev:
        doc["bottom"].append(f"{len(dev)} event{'s' if len(dev) != 1 else ''} growing since the last brief.")
    doc["bottom"].append(f"Sources reporting: {c['sources_up']} of {c['sources_total']}.")
    if changes_line(b):
        doc["bottom"].append(changes_line(b))
    newest = max((posted_at(r) for r in R.values()), default=0)
    if newest:
        doc["bottom"].append(f"Newest report: {stamp(newest, ref)}.")
    # The same bottom line laid out for the PDF: the counts by precedence in their colours, the figures
    # in one row, and each fact under its own label.
    outlets = {x for r in R.values() for x in r.get("sources") or [r["headline_source"]]}
    doc["stats"] = [(f"{len(R):,}", "events"), (f"{c['reports']:,}", "reports"), (f"{len(outlets):,}", "outlets"),
                    (f"{c['sources_up']}/{c['sources_total']}", "sources up"),
                    (age_text(newest, ref) if newest else "none", "newest report")]
    doc["facts"] = ([("Most active", ", ".join(f"{k} ({v})" for k, v in regs.most_common(3)))] if regs else []) \
        + ([("Leading theme", cats.most_common(1)[0][0].capitalize())] if cats else []) \
        + ([("Growing", f"{len(dev)} event{'s' if len(dev) != 1 else ''} gaining outlets since the last brief")] if dev else []) \
        + ([("Changes", changes_line(b).rstrip("."))] if changes_line(b) else [])

    built_secs = {}

    def add(key, title, items, note=""):
        if items:
            built_secs[key] = {"key": key, "title": title, "note": note, "items": items}

    def count_ref(r, label=""):
        """A troop count's source as a lead: the post and its figure, linked to the count's page or the report."""
        return {"label": label or r["post"], "text": (f"{r['post']}: " if label else "") + (r["label"] or "source") + ("" if r["official"] else " (reported)"),
                "source": "", "ts": None, "url": link(r["url"])}

    def stat(name, level="", when=None, lines=(), refs=(), url="", flags=(), parts=()):
        """A theater, group, hazard, CIP or Wire entry. url is already in its final form. parts: the lines
        again, each under its kind, for the PDF to set in the same coloured rows in every card."""
        return {"kind": "stat", "level": level or "", "name": name, "when": when, "lines": list(lines),
                "refs": [x for x in refs if x], "url": url if links else "", "flags": [f for f in flags if f][:4],
                "parts": list(parts)}

    # Event sections first, in the layout's order, so each event lands in the first one listing it.
    # The rest come after, so their leads can point to an event's entry wherever it sits.
    def sec_bluf():
        add("bluf", "BLUF", newest_first([e for e in (take(R[i]) for i in ranked(b.get("bluf", []))[:5]) if e]))

    def sec_homefront():
        items = []
        for h in b.get("ao_hazards", [])[:3]:
            if head_key(h["title"]) in quoted:
                continue
            quoted.add(head_key(h["title"]))
            hu = link(h["url"]) if h.get("url") else ""
            items.append(stat("Hazard: " + h["title"], when=("Reported" if h.get("layer") == "Power outages" else "Issued", h.get("ts")),
                              lines=[f"{h['km']} km away"] if h.get("km") is not None else [], url=hu))
        add("homefront", f"HOMEFRONT: {b.get('ao_label', '').upper()}".rstrip(": "), items + zone_events(b.get("ao", []), caps.get("ao", 6)))

    def sec_conus():
        add("conus", "CONUS", zone_events(b.get("homefront", []), caps.get("conus", 8)))

    def sec_oconus():
        out, rg = [], b.get("regions", {})
        for reg in sorted(rg, key=lambda g: -max((brief_rank(b, i) for i in rg[g] if i in R), default=-999)):
            got = zone_events(rg[reg], caps.get("region", 3))
            if got:
                got[0]["sub"] = reg.upper()
                out += got
        add("oconus", "OCONUS", out)

    def sec_developing():
        out = [e for e in (take(R[d["id"]], False) for d in b.get("developing", []) if d["id"] in R) if e][:5]
        add("developing", "DEVELOPING", newest_first(out), "Gaining outlets since the last brief.")

    def sec_timeline():
        ids = sorted((i for i in R if i not in seen_ids), key=lambda i: -posted_at(R[i]))
        out = []
        for i in ids:
            if len(out) >= 60:
                break
            e = take(R[i], R[i]["level"] in ("FLASH", "IMMEDIATE"))
            if e:
                out.append(e)
        add("timeline", "TIMELINE", out, "Newest first, by when each was posted."
            + (" Events listed above are not repeated." if any(k in built_secs for k in EVENT_SECTIONS) else ""))

    paged = bool(lay.get("paged"))
    n_leads = 1 if detail == "headline" or paged else 3 if detail == "full" else 2

    def sec_front():
        """The front page's three top events. Its counts and contents are set on the document."""
        add("front", "AT A GLANCE", [e for e in (take(R[i]) for i in ranked(b.get("bluf", []))[:3]) if e])

    def sec_prio():
        """The reader's own priorities on one page: hazards and events in their area, then each
        topic, region and word ranked High or Top, its best events under it."""
        prefs = dossier_prefs(d) if d else rank_prefs()
        hay = PICTURE.get("hay", {})
        groups = []
        if b.get("ao"):
            groups.append((f"YOUR AREA: {b.get('ao_label', '')}".rstrip(": "), list(b["ao"])))
        for k, v in sorted(((k, v) for k, v in prefs["topics"].items() if v in ("high", "top")), key=lambda kv: kv[1] != "top"):
            # Under a topic's own heading, only events mainly about it.
            groups.append((f"{k} ({v})".upper(), [i for i in R if mainly_about(R[i], k)]))
        for g, v in prefs["regions"].items():
            if v in ("high", "top"):
                groups.append((f"{g} ({v})".upper(), [i for i in R if g in (R[i].get("regions") or [])]))
        for w in prefs["words"]:
            if w.get("level") in ("high", "top"):
                groups.append((f"\"{w['text']}\" ({w['level']})".upper(), [i for i in R if word_hit(w, R[i], hay.get(i, ""))]))
        items, room = [], 10
        for h in b.get("ao_hazards", [])[:2]:
            if head_key(h["title"]) in quoted:
                continue
            quoted.add(head_key(h["title"]))
            hu = link(h["url"]) if h.get("url") else ""
            items.append(stat("Hazard: " + h["title"], when=("Issued", h.get("ts")),
                              lines=[f"{h['km']} km away"] if h.get("km") is not None else [], url=hu))
        for label, ids in groups:
            got = []
            for i in ranked(ids):
                if len(got) >= 3 or room <= 0:
                    break
                e = take(R[i], False)
                if e:
                    got.append(e)
                    room -= 1
            if got:
                got[0]["sub"] = label
                items += got
        add("prio", "YOUR PRIORITIES", items, "Your area, and what you rank High or Top.")

    def sec_picks():
        """A focus dossier's own sections: a heading for each of its picks, its best events under it."""
        if not (d and b.get("focus") and focus_on(d)):
            return
        hay, groups, items = dict(PICTURE.get("hay", {}), **PICTURE.get("phay", {})), {}, []
        for i in ranked(list(R)):
            for w in focus_match(d, R[i], hay.get(i, "")):
                groups.setdefault(w, []).append(i)
        for label, ids in groups.items():
            got = [e for e in (take(R[i], False) for i in ids[:15]) if e][:5]
            if got:
                got[0]["sub"] = label.upper()
                items += got
        add("picks", (d["name"] or "Its picks").upper(), items)

    def sec_today():
        """A faith dossier's day, from each faith's "today" sources: the feast and its readings, the
        Hebrew or Islamic date and what falls on it, a verse or a devotion."""
        if not (d and b.get("focus") and focus_on(d)):
            return
        ks = d["focus"]["religion"]["faiths"]
        out = []
        for k in ks:
            fname = (faiths().get(k) or {}).get("name", k)
            for x in faith_today(k):
                label = " · ".join(y for y in ((fname if len(ks) > 1 else ""), x.get("name", "")) if y)
                e = stat(f"{label}: {x['title']}" if label else x["title"], lines=[y for y in x["lines"] if y],
                         url=link(x["url"]) if x.get("url") and links else "")
                e["long"] = True        # the readings and the saint run their full length, one column
                out.append(e)
        add("today", "TODAY", out)

    def sec_articles():
        """Every event not already in, highest ranked first. The page lays them in columns and
        stops at the layout's last page, saying how many more are in Piquet."""
        out = []
        for i in ranked(list(R)):
            if len(out) >= 90:
                break
            e = take(R[i], len(out) < 2)
            if e:
                out.append(e)
        add("articles", "ARTICLES BY RANK", out, "Highest ranked first. Each lists the outlets reporting it.")

    def sec_war():
        out = []
        where_t = {x["id"]: x.get("countries") or [] for x in load_theaters()}
        for t in b.get("war") or []:
            tr = t.get("trend")
            trend = "new" if tr is None else f"rising ({tr}x)" if tr >= 1.3 else f"falling ({tr}x)" if tr <= 0.7 else "steady"
            lines = [f"{t['events']} events, {t['outlets']} outlets, {trend}"]
            parts = [{"k": "act", "label": "Activity", "text": f"{t['events']} events, {t['outlets']} outlets",
                      "trend": trend.split(" ")[0], "tag": trend}]
            if t.get("figures") and detail != "headline":
                lines.append("Reported: " + "; ".join(t["figures"]))
                parts.append({"k": "fig", "label": "Reported", "text": "; ".join(t["figures"])})
            if detail != "headline":
                lines += t.get("battle") or []
                parts += [{"k": "front", "label": "Front", "text": x} for x in t.get("battle") or []]
                if t.get("changes"):
                    lines.append(t["changes"])
                    parts.append({"k": "front", "label": "24h", "text": t["changes"]})
            leads = t.get("leads") or ([t["lead"]] if t.get("lead") else [])
            ts = t.get("last_seen") or max((x.get("last_seen") or 0 for x in leads if isinstance(x, dict)), default=0)
            if not t["events"]:
                lines = [f"No outlets' reporting in the window; {t.get('n_tracks', 0)} tracker posts"]
                parts = [{"k": "act", "label": "Activity", "text": lines[0], "trend": "quiet", "tag": "quiet"}]
            if t.get("ucdp") and detail != "headline":
                lines.append(t["ucdp"])
                parts.append({"k": "front", "label": "UCDP", "text": t["ucdp"]})
            if t.get("encounters") and detail != "headline":
                lines.append(t["encounters"])
                parts.append({"k": "front", "label": "Encounters", "text": t["encounters"]})
            forces = t.get("forces") or []
            if forces and detail != "headline":
                txt = "; ".join(f["text"] for f in forces[:4 if detail == "full" else 3])
                lines.append("Forces in and around: " + txt)
                parts.append({"k": "dep", "label": "Forces", "text": txt})
            for s in t.get("stats") or []:
                if detail != "headline" and s["rows"]:
                    lines.append(f"{s['name']} ({s.get('date') or 'latest'}, their claim): "
                                 + "; ".join(f"{r['label']} {r['total']:,}" + (f" (+{r['day']:,})" if r["day"] else "") for r in s["rows"]))
                    parts.append({"k": "claim", "label": "Tally", "text": f"{s['name']}, {s.get('date') or 'latest'} (their claim)",
                                  "rows": [(r["label"], f"{r['total']:,}", f"+{r['day']:,}" if r["day"] else "") for r in s["rows"]]})
            refs = [lead_of(x) for x in leads[:n_leads]]
            # Tracker posts another theater already quoted are skipped, so each theater shows its own.
            trk = (mention(p["name"] + (" (their claim)" if p["claims"] else "") + (f" via {p['via']}" if p.get("via") else ""),
                           p["title"], p["name"], p["ts"], p["url"]) for p in t.get("tracks") or [])
            refs += [x for x in trk if x][:max(2, n_leads)]
            if forces and links and detail != "headline":
                refs += [count_ref(r, "Count") for f in forces[:4 if detail == "full" else 3] for r in (f.get("refs") or [])[:1]]
            out.append(stat(t["name"], t["level"], ("Latest report", ts), lines, refs,
                            flags=[flag_uri(c) for c in where_t.get(t.get("id"), t.get("countries") or [])], parts=parts))
        add("war", "WAR ROOM", out, "Active theaters. Trend compares the last 12 hours with the 24 before. "
            "Tracker posts come straight from UKMTO, MARAD, militaries' channels and loss counts, not from outlets.")
        if (paged or plan) and out:
            # Each theater on the map at the middle of its countries, numbered as listed.
            where = {t["id"]: t.get("countries") or [] for t in load_theaters()}
            pts = []
            for n, t in enumerate(b.get("war") or [], 1):
                ll = [COUNTRY_PTS.get(c) or (US_CENTER if c == "United States" else None) for c in where.get(t.get("id"), [])]
                ll = [x for x in ll if x]
                if ll:
                    pts.append({"n": n, "lat": sum(x[0] for x in ll) / len(ll), "lon": sum(x[1] for x in ll) / len(ll),
                                "level": t["level"] or "ROUTINE", "events": t["events"], "name": t["name"]})
            doc["war_map"] = pts
            posts = {}
            for t in b.get("war") or []:
                for p in t.get("tracks") or []:
                    posts.setdefault(p["title"], {"key": f"{p['ts']}:{p['name']}"[:160], "theater": t["name"], "name": p["name"], "claims": p["claims"], "via": p.get("via") or "",
                                                  "ts": p["ts"], "title": p["title"], "url": link(p["url"]) if p.get("url") and links else ""})
            doc["war_tracks"] = sorted(posts.values(), key=lambda p: -p["ts"])

    def sec_groups():
        out = []
        for gr in b.get("groups") or []:
            lines = [f"{gr['n_events']} events, {gr['n_sources']} outlets, {gr['recent']} in the last 12 hours"]
            if gr.get("where") and detail != "headline":
                lines.append("Most in: " + ", ".join(f"{p} ({n})" for p, n in gr["where"][:3]))
            leads = gr.get("lead") or []
            ts = gr.get("last_seen") or max((x.get("last_seen") or 0 for x in leads), default=0)
            out.append(stat(gr["name"], gr["level"], ("Latest report", ts), lines, [lead_of(x) for x in leads[:n_leads]]))
        add("groups", "GROUPS", out)

    def sec_cip():
        cip = b.get("cip")
        if not cip or not (cip["incidents"] or cip["hazards"]):
            return
        lines = [f"{cip['incidents']} incidents, {cip['hazards']} hazards"
                 + (f", {cip['killed']} killed, {cip['wounded']} wounded" if cip["killed"] or cip["wounded"] else "")]
        if cip["layers"]:
            lines.append("Busiest: " + ", ".join(f"{k} ({v})" for k, v in cip["layers"][:3]))
        if cip["near"]:
            lines.append(f"Near your area: {cip['near']}.")
        refs = [mention(f"Near you, {x['km']} km", x["title"], "S2 CIP", x.get("ts"), x.get("url") or "")
                for x in cip.get("nearest") or []]
        refs += [mention("Latest", x["title"] + (f" ({x['country']})" if x.get("country") else ""), x.get("layer") or "S2 CIP",
                       x.get("ts"), x.get("url") or "") for x in cip.get("latest") or []]
        if cip.get("sites_near"):
            lines.append(f"S2 mapped sites within {cip.get('radius')} km of your area: {cip.get('n_sites_near', len(cip['sites_near']))}"
                         + (f", the nearest {len(cip['sites_near'])}:" if cip.get("n_sites_near", 0) > len(cip["sites_near"]) else ":"))
            lines += [f"{x['km']} km: {x['type']}, {x['name']}" + (f" ({x['status']})" if x["status"] else "") + f". {x['layer']}"
                      for x in cip["sites_near"]]
        cu = link(cip["source"]) if cip.get("source") else ""
        add("cip", f"S2 CIP: LAST {cip['hours']} HOURS",
            [stat("Common Intelligence Picture", when=("Read", cip.get("at")), lines=lines, refs=refs, url=cu)])
        if (paged or plan) and (cip.get("points") or cip.get("sites")):
            doc["cip_map"] = {k: cip.get(k) for k in ("points", "here", "radius", "sites", "site_layers")}

    def sec_wire():
        out = []
        for w in reversed((b.get("wire") or [])[-2:]):
            u = link(w["url"]) if w.get("url") else ""
            if not w.get("bluf") or head_key(w["bluf"]) in quoted or u in seen_urls:
                continue
            quoted.add(head_key(w["bluf"]))
            seen_urls.add(u)
            bib = []
            for x in (w.get("bib") or [])[:n_also] if links else []:
                bu = link(x["url"])
                bib.append({"label": "Cites", "text": x["label"], "source": "", "ts": None, "url": bu})
            out.append(stat(w["bluf"], w.get("precedence", "ROUTINE"), ("Posted", w.get("ts")), refs=bib, url=u))
        old = out and not b.get("wire_new", True)
        add("wire", "S2 UNDERGROUND: THE WIRE", out,
            f"No new Wire in this window. The latest, from {fmt_local(b['wire'][-1]['ts'])}." if old else "")

    def sec_shows():
        out = []
        for e in b.get("shows") or []:
            refs = [{"label": show_clock(x["t"]), "text": x["title"], "source": "", "ts": None, "url": link(x["url"])}
                    for x in (e.get("points") or [])[:max(n_leads, 4)]] if links else []
            out.append(stat(f"{e['name']}: {e['title']}", "ROUTINE", ("Posted", e["ts"]), refs=refs, url=link(e["video"] or e["url"])))
        add("shows", "SHOWS", out, "Machine-transcribed speech. Names and figures may be misheard, so check the source.")

    def sec_analysis():
        out = [stat(f"{x['source']}: {x['title']}", "ROUTINE", ("Posted", x["ts"]), url=link(x["url"]),
                    lines=[f"About: {x['event']}"] if x.get("event") else []) for x in (b.get("analysis") or [])]
        add("analysis", "ANALYSIS", out, "")

    def sec_radio():
        out = [stat(x["station"], "", ("Heard", x["ts"]), lines=[x["title"]] + ([x["lede"][:240]] if x.get("lede") else []), url=link(x["url"]),
                    flags=["Your area"] if x.get("local") else []) for x in b.get("radio") or []]
        add("radio", "RADIO", out, "Machine-transcribed speech. Names and figures may be misheard, so check the source.")

    def sec_social():
        cut = ref - 2 * 86400
        posts = sorted((p for p in kv_get("social_posts", []) or [] if p["ts"] >= cut), key=lambda p: -p["ts"])[:12]
        add("social", "SOCIAL", [stat(f"{p['name']} on {p['platform']}", "", ("Posted", p["ts"]), lines=[(p["text"] or p["title"])[:280]], url=link(p["url"]) if p.get("url") else "") for p in posts])

    def sec_deps():
        d = b.get("deps")
        if not d or not d.get("forces"):
            return
        out = []
        for f in d["forces"][:12 if detail == "full" else 8]:
            lines = [f"{f['troops']:,} troops" + (f" across {f['n']} posts" if f["n"] > 1 else "") if f["troops"] else f"{f['n']} post" + ("s" if f["n"] != 1 else "")]
            if detail != "headline":
                k = 6 if detail == "full" else 4
                more = f["n"] - min(k, len(f["posts"]))
                pt = f.get("post_troops")
                rest = f["troops"] - sum(pt[:k]) if pt else 0
                lines.append("; ".join(f["posts"][:k]) + (f"; and {more} more post{'s' if more != 1 else ''}" + (f" with {rest:,} troops" if rest > 0 else "") if more > 0 else ""))
                if f["theaters"]:
                    lines.append("In or near: " + ", ".join(f["theaters"]))
                lines.append("Source: " + ", ".join(f["src"]) + (f", as of {f['asof']}" if f["asof"] else ""))
                lines += ["Check: " + c for c in (f.get("checks") or [])[:6 if detail == "full" else 3]]
            # Each post's figure links to where it came from, so a printed count can be checked like a tap on the page.
            refs = [count_ref(r) for r in (f.get("refs") or [])[:6 if detail == "full" else 4]] if links and detail != "headline" else []
            out.append(stat(f["force"], "", None, lines, refs, flags=[flag_uri(f["country"])] if f.get("country") else []))
        add("deps", "DEPLOYMENTS", out, "Forces posted abroad: official counts (DMDC personnel, USNI's Fleet Tracker, UN peacekeeping figures, NATO's battlegroups, which carry no count), official statements as reported, and estimates the news gives, marked reported. Each place with more than one figure is checked: Confirmed, Differs (explained) or Conflict.")

    def sec_commands():
        d = b.get("commands")
        if not d or not d.get("commands"):
            return
        out = []
        for x in d["commands"]:
            if x["kind"] != "area" and detail == "headline":
                continue
            lines = com_lines(x, detail != "headline")
            refs = [mention(x["short"], x["newest"]["title"], x["short"], x["newest"]["ts"], x["newest"]["url"])] if x.get("newest") and detail != "headline" else []
            if lines or refs:
                out.append(stat(f"{x['short']} · {x['name']}", "", None, lines if not refs else [l for l in lines if not l.startswith("Latest from")], refs))
        asof = ", ".join(f"{k} {v}" for k, v in (d.get("asof") or {}).items() if v)
        add("commands", "COMBATANT COMMANDS", out, "U.S. forces as DMDC and USNI's Fleet Tracker count them" + (f" (as of {asof})" if asof else "") + "; commanders as Wikidata lists them unless set by the editor.")

    def sec_traces():
        add("traces", "STORY TRACES", [stat(t["title"], "", ("Started", t["created"]), lines=[f"{t['docs']} reports" + (", finished" if t["status"] == "ended" else ", still running")])
                                       for t in traces_list()[:10]])

    def sec_profiles():
        out = []
        for e in entities_kept()[:10]:
            held = entity_held(e)
            more = lambda n: f"{n}+" if n >= 200 else str(n)
            lines = [f"{ENTITY_FORMS[e['type']]['label']}. {more(len(held['about']))} about them, {more(len(held['mentions']))} mention them, "
                     f"{frame_label(e.get('frame') or {}).lower()}"]
            newest = sorted(held["about"], key=lambda x: -(x.get("published") or 0))[:n_leads + 1]
            refs = [mention("About them", x["title"], x["source"], x["published"], x["url"]) for x in newest]
            last = (e.get("keep") or {}).get("last")
            out.append(stat(e["d"]["name"], "", ("Searched", last) if last else None, lines, refs))
        add("profiles", "PROFILES YOU FOLLOW", out)

    def sec_changes():
        ch = b.get("changes")
        if not ch:
            return
        since = f" since the {ch['prev'].lower()}" + (f" at {when_text(ch['prev_at'])}" if ch.get("prev_at") else "")
        out = []

        def ev_ref(i, label):
            r = R.get(i)
            return lead_of({"id": i, "headline": r["headline"], "source": r["headline_source"]}, label) if r else None

        if ch["escalated"]:
            out.append(stat(f"Escalated ({len(ch['escalated'])})", min((x["to"] for x in ch["escalated"]), key=LEVELS.index),
                            lines=["Precedence rose" + since + "."],
                            refs=[ev_ref(x["id"], f"{x['from'].title()} to {x['to'].title()}") for x in ch["escalated"][:n_leads + 2]]))
        if ch["rising"]:
            out.append(stat(f"Rising fastest ({len(ch['rising'])})", lines=["Most reports in the last 6 hours."],
                            refs=[ev_ref(x["id"], f"+{x['recent']} in 6h") for x in ch["rising"][:n_leads + 1]]))
        if ch["new"]:
            new = sorted((i for i in ch["new"] if i in R), key=lambda i: -brief_rank(b, i))
            out.append(stat(f"New ({len(new)})", lines=["Events this brief lists that the last did not."],
                            refs=[ev_ref(i, "New") for i in new[:n_leads + 1]]))
        if ch["n_faded"]:
            out.append(stat(f"Faded ({ch['n_faded']})", lines=["Listed above Routine last time, no reports since."],
                            refs=[mention(x["level"].title(), x["headline"], x["source"], x.get("posted") or x["last_seen"], x["url"])
                                  for x in ch["faded"][:n_leads + 1]]))
        add("changes", "WHAT CHANGED", out)

    def sec_kev():
        # CISA adds a product's flaws together (four in Plex at once): one entry for each product and day,
        # each CVE in it once, as the picture's reports have them.
        batches = defaultdict(list)
        for k in {k["cve"]: k for k in b.get("kev") or []}.values():
            batches[(k["vendor"], k["product"], k["added"])].append(k)
        out = []
        for (vendor, product, added_ts), ks in batches.items():
            k, what = ks[0], f"{vendor} {product}".strip()
            nvd = lambda c: link(f"https://nvd.nist.gov/vuln/detail/{c}")
            added = datetime.fromtimestamp(added_ts, TZ)
            lines = [k["name"]] if detail != "headline" and len(ks) == 1 else []
            lines.append(f"Added {added:%d %b %Y} ({age_text(added_ts, ref)}), fix due {k['due']}"
                         + (". Used in ransomware campaigns" if any(x["ransomware"] for x in ks) else ""))
            refs = [] if len(ks) == 1 else [{"label": x["cve"], "text": x["name"] or x["cve"], "url": nvd(x["cve"]) if links else ""}
                                            for x in ks]
            # Exploited is Immediate, as its event in the picture is.
            out.append(stat(f"{k['cve']}: {what}" if len(ks) == 1 else f"{what}: {len(ks)} exploited vulnerabilities",
                            "IMMEDIATE", None, lines, refs, url=nvd(k["cve"]) if len(ks) == 1 else ""))
        add("kev", "EXPLOITED VULNERABILITIES (CISA KEV)", out, "Newly listed since the last brief. Federal agencies must fix by the due date.")

    def sec_sig():
        rows = b.get("sig") or []
        pick = ((lay.get("sig") or {}).get("theaters")) or []
        if pick:
            by = {t["id"]: t for t in rows}
            rows = [by[x] for x in pick if x in by]
        else:
            rows = [t for t in rows if t.get("flags") or t.get("quieter")]
        out = []
        for t in rows:
            sg = t.get("signals") or []
            shown = sg if pick or detail == "full" else [r for r in sg if r.get("flag")]
            if detail == "headline":
                shown = [r for r in sg if r.get("flag")][:3]
            held = t.get("days", 0)
            lines = [t["line"]] if t.get("line") else [f"Usual day building: {held} of 7 days held." if held < 7 else f"Nothing above or below its usual day ({held} days held)."]
            parts = [{"k": "act", "label": "24h", "text": lines[0]}]
            if shown:
                lines.append("Last 24h, against the usual day: " + "; ".join(
                    f"{r['label']} {r['now']:,}" + (f" (usual {r['mean']:g})" if r.get("mean") is not None else "") for r in shown) + ".")
                parts.append({"k": "claim", "label": "24h", "text": f"Last 24h against the usual day, {t.get('days', 0)} days held",
                              "rows": [(r["label"] + (f" ({SIG_FLAGS[r['flag']]})" if r.get("flag") else ""), f"{r['now']:,}",
                                        f"usual {r['mean']:g}" if r.get("mean") is not None else "") for r in shown]})
            refs = [{"label": f"{e['reports']} report{'s' if e['reports'] != 1 else ''}", "text": e["headline"], "source": "", "ts": e["ts"],
                     "url": link(e["url"]) if links and e.get("url") else ""} for e in (t.get("lead") or [])[:2 if detail != "full" else 5]]
            lvl = "IMMEDIATE" if t.get("flags") else ""
            out.append(stat(t["name"], lvl, ("Measured", t.get("at")), lines, refs, parts=parts,
                            flags=[flag_uri(c) for c in t.get("countries") or []]))
        add("sig", "LAST 24H", out, "Each theater's last 24 hours against its usual day: the mean of the days before that Piquet holds (up to 28). "
            "Unusual is well above it, Quieter well below, First where the days before had none. Figures as reported.")

    builders = {"sig": sec_sig, "kev": sec_kev, "changes": sec_changes, "bluf": sec_bluf, "homefront": sec_homefront, "conus": sec_conus, "oconus": sec_oconus,
                "developing": sec_developing, "timeline": sec_timeline, "war": sec_war, "groups": sec_groups, "deps": sec_deps, "commands": sec_commands,
                "cip": sec_cip, "wire": sec_wire, "shows": sec_shows, "analysis": sec_analysis, "radio": sec_radio, "front": sec_front, "prio": sec_prio, "articles": sec_articles, "picks": sec_picks, "today": sec_today, "social": sec_social, "traces": sec_traces, "profiles": sec_profiles}
    # A section block can name a section the layout does not have, and sets that section's detail. A card
    # or a map can too, but only what it shows of that section goes in: the rest does not run on.
    order = lay["sections"] + [k for k in dict.fromkeys(x["s"] for x in parts if not x["src"]) if k in builders and k not in lay["sections"]]
    doc["ghost"] = [k for k in dict.fromkeys(x["s"] for x in plan.get("blocks") or [] if x["k"] in ("card", "map", "track") and x["s"] and not x["src"])
                    if k in builders and k not in order]
    order = order + doc["ghost"]
    modes = {**(lay.get("modes") or {}), **{x["s"]: x["o"]["mode"] for x in parts if not x["src"] and x["o"]["mode"] != "regular"}}
    base = (detail, n_also, n_leads)
    for k in (order if paged else [k for k in order if k in EVENT_SECTIONS] + [k for k in order if k not in EVENT_SECTIONS]):
        # Paged, in order: whatever a page claims, the pages after it leave out. Each section reads at its
        # own detail (slim, half analyst, analyst); the builders read these as they run.
        detail, n_also, n_leads = {"slim": ("headline", 0, 1), "half": ("full", max(base[1], 2), max(base[2], 2)),
                                   "analyst": ("full", max(base[1], 5), max(base[2], 4))}.get(modes.get(k), base)
        if lay.get("solo"):
            # A publication is what its editor put in, so a story can stand in every section it belongs to.
            for held in (seen_ids, seen_heads, seen_urls, near, quoted, by_id, by_head):
                held.clear()
        builders.get(k, lambda: None)()
    detail, n_also, n_leads = base
    doc["sections"] = [built_secs[k] for k in order if k in built_secs]
    for x in written:
        # Set as an entry, so every page, the text file and the plan take it as they take the rest. It
        # goes after the news of its section; a section this brief does not have sends it to its own heading.
        paras = [p.strip() for p in re.split(r"\n\s*\n", x["body"]) if p.strip()]
        e = dict(stat(x["headline"], when=("Written", x["ts"]) if x["ts"] else None, lines=([f"By {x['byline']}"] if x["byline"] else []) + paras, url=x["url"]),
                 id=x["id"], article=True, byline=x["byline"], paras=paras, img=x["img"] if images else "", ts=x["ts"])
        home = next((s for s in doc["sections"] if s["key"] == x["s"]), None) or next((s for s in doc["sections"] if s["key"] == "desk"), None)
        if not home:
            home = {"key": "desk", "title": (lay.get("desk") or DOC_SECTIONS["desk"][0]).upper(), "note": "", "items": []}
            doc["sections"].insert(1 if doc["sections"] and doc["sections"][0]["key"] in ("front", "bluf") else 0, home)
        home["items"].append(e)
    for s in doc["sections"]:
        # Entries that are not events go by section and name for a comment or being left out.
        for e in s["items"]:
            if e["kind"] != "event":
                e["note"] = notes.get(item_key(e, s["key"]), "")
        s["items"] = [e for e in s["items"] if e["kind"] == "event" or item_key(e, s["key"]) not in hide]
    doc["sections"] = [s for s in doc["sections"] if s["items"]]
    if set(lay["sections"]) == {"sig"} and built_secs.get("sig"):
        # An intel update of theaters alone: its bottom line is theirs, not the whole brief's.
        its = built_secs["sig"]["items"]
        doc["summary"] = [f"{e['name']}: {e['lines'][0]}" for e in its if e.get("lines")]
        up = sum(1 for e in its if e["level"])
        doc["bottom"] = [f"{len(its)} theater{'s' if len(its) != 1 else ''}, {up} with something unusual in the last 24 hours."]
    doc["hidden"] = {k: R[k]["headline"] for k in hide if k in R}

    n = 0
    for s in doc["sections"]:
        for e in s["items"]:
            if e["kind"] == "event":
                n += 1
                e["n"] = n
    if "tearline" in order:
        # Beyond the tear line: Priority and higher events and heavy coverage no section took, and a
        # copy of each one a sized section holds, should the page cut it there. The PDF keeps only
        # the copies of events it did cut; the text file has room for everything, so it drops them.
        sized = lay.get("sizes") or {}
        tear_off = lay.get("tear_off") or []
        alts = [dict(e, alt=True, sub=None) for s in doc["sections"] if s["key"] in sized and s["key"] not in tear_off
                for e in s["items"] if e["kind"] == "event" and e["tl"]]
        # What else matters to this reader, said on each entry: their area, what they rank High or Top,
        # and stories still growing. A Routine story with none of these stays in Piquet.
        prefs, hay = dossier_prefs(d) if d else rank_prefs(), PICTURE.get("hay", {})
        hi = lambda m: [k for k, v in m.items() if v in ("high", "top")]
        ao_ids = set(b.get("ao") or [])

        def why(r):
            if r["id"] in ao_ids:
                return "Your area"
            if any(mainly_about(r, k) for k in hi(prefs["topics"])) or set(hi(prefs["regions"])) & set(r.get("regions") or []) \
                    or any(w.get("level") in ("high", "top") and word_hit(w, r, hay.get(r["id"], "")) for w in prefs["words"]):
                return "Your priorities"
            if dev.get(r["id"], 0) >= 2:
                return "Growing"
            if r.get("heavy"):
                return "Heavy coverage"
            return r["level"].title() if r["level"] in ("FLASH", "IMMEDIATE", "PRIORITY") else ""
        missed = []
        for i in [] if TEAR_REST in tear_off else ranked([i for i in R if i not in seen_ids]):
            if len(missed) >= 12:
                break
            r, w = R[i], why(R[i])
            if w:
                e = take(r, r["level"] in ("FLASH", "IMMEDIATE"))
                if e:
                    n += 1
                    e["n"] = n
                    if w not in (r["level"].title(), "Heavy coverage"):
                        e["meta"].append(w)
                    missed.append(e)
        items = sorted(alts + missed, key=lambda e: -e["rank"])
        if items:
            doc["sections"].append({"key": "tearline", "title": "BEYOND THE TEAR LINE", "items": items,
                                    "note": TEAR_NOTE})
    heat_block = any(x["k"] == "heat" for x in plan.get("blocks") or [])
    if lay.get("cover") == "map" or lay.get("back") == "map" or heat_block:
        # Where the brief's events are, for the cover's heat map: each country at its middle, heavier for
        # each event set there (half for one it only names too), coloured by the highest of them. A heat
        # map block is the whole brief's, whatever else the pages hold.
        where = {}
        for e in ([R[i] for i in R if i not in hide] if heat_block else
                  {e["id"]: e for s in doc["sections"] for e in s["items"] if e["kind"] == "event" and e.get("id") in R}.values()):
            for i, c in enumerate((R[e["id"]].get("countries") or [])[:4]):
                ll = COUNTRY_PTS.get(c) or (US_CENTER if c == "United States" else None)
                if not ll:
                    continue
                w = where.setdefault(c, {"name": c, "lat": ll[0], "lon": ll[1], "n": 0, "heat": 0, "level": "ROUTINE"})
                w["heat"] += 1 if i == 0 else .5
                w["n"] += i == 0
                if LEVELS.index(e["level"]) < LEVELS.index(w["level"]):
                    w["level"] = e["level"]
        doc["cover_map"] = sorted(where.values(), key=lambda w: (-w["heat"], -w["n"]))
    if plan:
        if plan.get("auto"):
            lay = dict(lay, plan=clean_plan(dict(plan_auto(doc, lay), notes=notes, hide=plan["hide"], by=plan.get("by"), cut=plan.get("cut"), drop=plan.get("drop"))))
            doc["layout"] = lay
        R = dict(R)
        doc["outside_map"], doc["outside_docs"] = plan_outside(b, lay, links, link, images, R)
        doc["outside"] = list(doc["outside_map"].values())
        plan_fill(doc, lay, R, images, story_of)
    # A story starred for the front page leads the cover (its picture too, when there is one); else the rules.
    feat = feature_cover(doc, R, lay, ref)
    faith_pick = None if feat else faith_cover(doc, R, d) if lay.get("cover") == "magazine" and images and d and b.get("focus") and focus_on(d) else None
    if feat:
        doc["cover_lead"] = feat[1]
        if feat[0] and images:
            doc["cover_img"], doc["cover_credit"] = feat[0], feat[2]
    elif faith_pick:
        doc["cover_img"], doc["cover_lead"], doc["cover_credit"] = faith_pick
    elif (lay.get("cover") == "magazine" or any(x["k"] == "info" and x["v"].get("what") == "pic" for x in (lay.get("plan") or {}).get("blocks") or [])) and images:
        # The magazine cover's picture: the first of the top stories that has one.
        for e in sorted((e for s in doc["sections"] for e in s["items"] if e["kind"] == "event" and e.get("id") in R), key=lambda e: -e["rank"])[:6]:
            doc["cover_img"] = e.get("img") or event_image(R[e["id"]])
            if doc["cover_img"]:
                break
    left = len(R) - len(seen_ids)
    doc["end"] = [] if paged or left <= 0 or lay.get("solo") else [(f"{left} more event{'s' if left != 1 else ''} not listed", "")]
    doc_finish(doc, lay)
    if paged:
        # What the pages after the front page hold.
        doc["inside"] = [(DOC_SECTIONS[s["key"]][0], len(s["items"])) for s in doc["sections"] if s["key"] != "front"]
    return doc


def brief_phone_text(b, links=True, link=tidy_url, layout=None, d=None):
    """The brief as a plain text file, laid out to read straight down on a phone."""
    return doc_text(brief_doc(b, links, link, layout, d))


def event_times(e, ref):
    """Posted, first report and latest report, leaving out the ones that repeat a time already given."""
    out = [f"Posted {stamp(e['posted'], ref)}"]
    if e.get("first") and abs(e["first"] - e["posted"]) > 300:
        out.append(f"first report {stamp(e['first'], ref)}" + (f" by {e['first_by']}" if e.get("first_by") else ""))
    if e.get("latest") and e["latest"] - max(e["posted"], e.get("first") or 0) > 300:
        out.append(f"latest {stamp(e['latest'], ref)}")
    return out


NOTE_PLAIN = "Editor's note"


def plan_text(doc):
    """What a publication adds that has no place in a section, as text: its written blocks, what is
    sealed in it, the people behind it and who signed it."""
    L, ppl, lay = [], doc.get("people") or {}, doc.get("layout") or {}
    rule = lambda t: ["", "", t, "=" * min(len(t), 40), ""]
    for x in (doc.get("plan") or {}).get("blocks") or []:
        v = x.get("v") or {}
        if x["k"] == "text" and (x["title"] or x["text"]):
            L += rule(x["title"] or "Note") + [x["text"]] + ([note_label(v, ppl)] if v.get("who") else [])
        elif x["k"] == "card":
            e, q = x.get("e") or {}, v.get("snap") or {}
            head_ = v.get("h") or e.get("headline") or e.get("name") or q.get("h")
            body_ = v.get("t") or e.get("gist") or e.get("summary") or q.get("t")
            L += [t for t in ("", head_, body_, v.get("u") or e.get("url") or q.get("u")) if t or t == ""] if head_ or body_ else []
        elif x["k"] == "seal" and v.get("c"):
            L += rule(x["title"] or "Sealed") + ([v["hint"]] if v["hint"] else []) + ([f"Cipher: {SEAL_METHODS[v['m']][0]}"] if v["named"] else [])
            L += ["", v["c"]] + (["", f"Key: {v['key']}"] if v["key"] else [])
        elif x["k"] == "who":
            L += rule(x["title"] or "Contributors")
            for p in [ppl[i] for i in v.get("ids") or ppl if i in ppl]:
                L += [" ".join(filter(None, [p["name"], f"({p['alias']})" if p["alias"] and p["name"] else p["alias"]])) + f", {p['role']}"] + ([p["bio"]] if p["bio"] else []) + [""]
    sg = lay.get("sign") or {}
    if sg.get("by") or sg.get("ok"):
        L += rule("Sign-off") + ([f"Prepared by: {person_name(sg['by'], ppl)}"] if sg["by"] else []) + ([f"Signed off by: {person_name(sg['ok'], ppl)}"] if sg["ok"] else [])
        L += ([f"Date: {sg['on']}"] if sg["on"] else []) + ([sg["note"]] if sg["note"] else [])
    for x in lay.get("affs") or []:
        L += [""] + [" · ".join(filter(None, [x["name"], x["org"], x["line"]]))]
    return L


def doc_text(doc):
    from piquet.profiles import md_plain, rep_get  # imported when called: defined later
    ref = doc.get("ref")

    def rule(t):
        return ["", "", t, "=" * min(len(t), 40), ""]

    def see(x):
        return f"no. {x['see'].get('n', '?')}"

    def refs(x, ind):
        out = []
        for q in x.get("refs") or []:
            if q.get("see"):
                out.append(f"{ind}{q['label']}: see {see(q)}, {age_text(q['ts'], ref) or 'time unknown'}: {q['text']}")
                out += [f"{ind}  {q['url']}"] if q.get("url") else []
                continue
            by = " · ".join(filter(None, [q.get("source"), stamp(q["ts"], ref) if q.get("ts") else ""]))
            out.append(f"{ind}{q['label']}: {q['text']}")
            out += [f"{ind}  {x}" for x in (by, q.get("url")) if x]
        return out

    if doc.get("kind") == "controls":
        return controls_text(doc)
    L = [f"{doc['app']} // {doc['title']}",
         f"Precedence: {PROSIGN[doc['precedence']]} {doc['precedence']}",
         f"Date-time group: {doc['dtg']}",
         f"Covers: {doc['window']}",
         f"Built: {doc['built']}. Ages below are hours old at that time."]
    if doc.get("stale"):
        L += ["", f"!! MAY BE MISSING NEWS: {doc['stale']}. Do not read a quiet brief as all clear. !!"]
    if doc["empty"]:
        L += [""] + doc["empty"]
    else:
        L += rule("BOTTOM LINE UP FRONT") + ([" ".join(doc["summary"]), ""] if doc.get("summary") else []) + doc["bottom"]
        if doc["warn"]:
            L += [""] + doc["warn"]
    sp = rep_get((doc.get("layout") or {}).get("special")) if (doc.get("layout") or {}).get("special") else None
    if sp:
        L += rule(f"SPECIAL EDITION: {sp['title']}") + [f"{sp['kind']}: {sp['name']}. {sp['frame_text']}.", ""]
        for p in sp["parts"]:
            L += [p["title"], "-" * min(40, len(p["title"])), md_plain(p["md"]), ""]
    plan, solo = doc.get("plan"), (doc.get("layout") or {}).get("solo")
    placed = sorted((plan or {}).get("blocks") or [], key=lambda x: (x["p"], x["y"], x["x"]))
    held = [dict(x["sec"], items=x["es"], title=x["title"] or x["sec"]["title"]) for x in placed if x["k"] == "part" and x.get("sec") and x["es"]] if solo and plan else None
    for s in doc["sections"] + (doc.get("outside") or []) if held is None else held:
        # Nothing is cut from the text file, so the tear line's copies of events above are left out.
        items = [e for e in s["items"] if not e.get("alt") and not e.get("carried")]
        if not items:
            continue
        L += rule(s["title"])
        if s["note"]:
            L += [s["note"], ""]
        for e in items:
            if e.get("sub"):
                L += [f"-- {e['sub']} --", ""]
            if e["kind"] == "event":
                if e["style"] == "headline":
                    L += [f"{e['n']}. ({PROSIGN[e['level']]}){' HEAVY COVERAGE:' if e.get('heavy') else ''} {e['headline']} [{ages_text(e['posted'], e.get('latest'), ref)}]",
                          f"   {e['source']}, {when_text(e['posted'])}" + (f": {e['url']}" if e["url"] else "")]
                    L += ([f"   {e.get('note_by') or NOTE_PLAIN}: {e['note']}"] if e.get("note") else []) + [""]
                    continue
                L += [f"{e['n']}. {e['headline']}", "   " + " | ".join([e["level"].title()] + (["Heavy coverage"] if e.get("heavy") else []) + e["meta"])]
                L += ["   " + x for x in event_times(e, ref)]
                if e["summary"]:
                    L.append("   " + e["summary"])
                if e["figures"]:
                    L.append("   Figures: " + "; ".join(e["figures"]))
                if e["url"]:
                    L.append(f"   Read at {e['source']}: {e['url']}")
                for a in e["also"]:
                    L.append(f"   Also {a['source']}, {stamp(a['ts'], ref)}: {a['url']}")
                if e.get("note"):
                    L.append(f"   {e.get('note_by') or NOTE_PLAIN}: {e['note']}")
                L.append("")
            else:
                name = e["name"] + (f" ({e['level'].title()})" if e["level"] else "")
                ind = "   " if name else ""
                L += [name] if name else []
                if e.get("when") and e["when"][1]:
                    L.append(f"{ind}{e['when'][0]}: {stamp(e['when'][1], ref)}")
                L += [ind + x for x in e["lines"]] + refs(e, ind)
                if e["url"]:
                    L.append(ind + e["url"])
                if e.get("note"):
                    L.append(f"{ind}{e.get('note_by') or NOTE_PLAIN}: {e['note']}")
                L.append("")
    L += plan_text(doc)
    L += rule("END OF BRIEF") + [f"{t}: {u}" if u else t for t, u in doc["end"]] + [f"Built {doc['built']}"]
    L += controls_lines(doc)
    return re.sub(r"\n{4,}", "\n\n\n", "\n".join(L)).strip() + "\n"


def controls_lines(doc):
    """A document's commands and the dossiers it offers, as text."""
    L, ctl = [], doc.get("controls")
    if ctl:
        L += ["", "", f"COMMANDS: {ctl['dossier'].upper()}", "=" * 40, "",
              "Open a link, or send its command to this dossier's request topic.", ""]
        for g, items in ctl["groups"]:
            L += [f"-- {g} --", ""]
            for label, cmd, u in items:
                L += [label, f"  {cmd}", f"  {u}", ""]
    if doc.get("subscribe"):
        L += ["", "", "SUBSCRIBE TO OTHER DOSSIERS", "=" * 40, "",
              "Open a link on Android to subscribe. On iPhone, tap + in the app and type the topic without the spaces.", ""]
        for x in doc["subscribe"]:
            L += [x["name"], f"  {x['carries']}", f"  {x['link']}"]
            L += [] if x["default"] else [f"  Server (Use another server): {x['server']}"]
            L += [f"  Topic: {x['typed']}", ""]
    return L


def controls_text(doc):
    """The control page as a plain text file."""
    L = [f"{doc['app']} // CONTROL PAGE: {doc['window'].upper()}", f"Built: {doc['built']}"] + controls_lines(doc)
    return re.sub(r"\n{4,}", "\n\n\n", "\n".join(L)).strip() + "\n"


# ---------------------------------------------------------------- the brief as a PDF
# The same document as HTML, printed to PDF by headless Chrome or Chromium (the one Piquet already
# uses for walled sites). Links in it are real links. Without Chrome, or when printing fails, the
# dossier gets the text file instead.
#
# The page lays itself out before it prints: a short script measures each block and fills fixed
# size pages one entry at a time, so an entry never splits across a page, a section heading never
# sits alone at the foot of a page, and a section that carries on starts the next page under its
# heading marked (continued). The end of the brief (what is left in Piquet, its links and when it
# was built) is every page's footer, with the page number, so no page holds only a footer and none
# is left blank. A faint watermark crosses the middle of each page. In the fit layout each section is kept on one page, shrunk to as little
# as 75% to stay there; one longer than that carries on the same way.
PDF_CACHE = {}
# The watermark: the Piquet logo as a stamp, one faint ink over the page, angled across its middle from bottom
# left to top right (every page but the cover; publications for paper leave it off). It is carried in
# the file itself, so the page prints the same offline.
_STAMP = {}


def stamp_mark():
    if "uri" not in _STAMP:
        try:
            with open(os.path.join(ROOT, "web", "stamp.png"), "rb") as fh:
                _STAMP["uri"] = "data:image/png;base64," + base64.b64encode(fh.read()).decode()
        except OSError:
            _STAMP["uri"] = ""
    return f"<img id=wm src='{_STAMP['uri']}' alt=''>" if _STAMP["uri"] else ""


def stamp_fixed():
    """The same stamp for a page that flows instead of laying out fixed pages (reports, tearlines): held
    fixed, so a printed copy carries it on every page."""
    m = stamp_mark()
    return m.replace("<img id=wm ", "<img class=wmx style='position:fixed;left:50%;top:50%;width:150mm;max-width:none;height:auto;"
                     "transform:translate(-50%,-50%) rotate(-32deg);opacity:.08;mix-blend-mode:multiply;pointer-events:none;z-index:3' ") if m else ""
PDF_ERR = {}  # why the last PDF could not be printed, for the push that carries the text file instead
LEVEL_COLOR = {"FLASH": "#C8323A", "IMMEDIATE": "#D2691E", "PRIORITY": "#B8960C", "ROUTINE": "#5B7090"}
# The bottom line's facts, each under a label in its own colour.
FACT_COLORS = {"Most active": "#1D5FA8", "Leading theme": "#2E7D5B", "Growing": "#D2691E", "Changes": "#7A4FB0"}
# The control page colors each group of commands, in order.
CTL_COLORS = ("#17202C", "#1D5FA8", "#2E7D5B", "#7A4FB0", "#B8960C", "#0E7C86", "#A3466B", "#5B7090")

# A publication prints on paper, likely black and white: no filled blocks, no watermark, and every
# mark that leans on colour carries a word instead.
PRINT_CSS = ("body{font-family:'Liberation Serif','DejaVu Serif','Times New Roman',Times,serif;font-stretch:normal;color:#000}"
             ".wm{display:none}.pf{color:#333;border-top:1px solid #000;font-size:7.5pt}.pf p+p{display:none}"
             ".sum,.warn,.as,.am,.mt,.note,.more,h3,h4,.ah a{color:#000!important}.warn{font-weight:400;font-style:italic}"
             ".np{text-align:center;margin:0 0 1.5mm}.np h1{margin:0;padding:.5mm 0 1mm;font-size:38pt;line-height:1.05;font-weight:700;letter-spacing:.01em;text-transform:none;border:0}"
             ".npe{margin:0;font-size:8pt;letter-spacing:.2em;text-transform:uppercase}"
             ".npl{display:flex;justify-content:space-between;margin:0;padding:.9mm 0;border-top:1px solid #000;border-bottom:3px double #000;font-size:8.5pt}"
             ".pu{display:block;font:6.4pt/1.2 'DejaVu Sans Mono','Liberation Mono',monospace;color:#333;font-weight:400;overflow-wrap:anywhere}"
             "a{color:#000!important;text-decoration:none}"
             ".built{color:#333;justify-content:space-between}"
             ".pb{background:#fff!important;color:#000;box-shadow:inset 0 0 0 .7px #000;border-radius:0}"
             ".age{border-radius:0;font-weight:400}.age.fresh,.age.day,.age.old{background:none;color:#000;padding:0}"
             ".bl{background:none;border-left:0;border-bottom:1px solid #000;padding:0 0 2mm;margin:0 0 3mm}"
             ".bl h2{letter-spacing:.14em}.bl .sum{font-size:1.12em;line-height:1.32}.bar{display:none}"
             ".lv div{border:1px solid #000;border-radius:0}.lv b{color:#000}.fx div{border-left:1px solid #000}.fx span{color:#000}"
             ".stale{background:none;color:#000;border:1.5px solid #000;border-radius:0}"
             "h2{background:none;color:#000;border:0;border-bottom:1.5px solid #000;border-radius:0;padding:0 0 .6mm;font-size:12pt}h2 .cont{color:#333}"
             "h4{color:#000;border-bottom:.5px solid #000}.n{color:#000}.fig{color:#000}"
             ".pk>.cc{background:none;border:0;border-left:.5px solid #000;border-radius:0}"
             ".ln .lb{background:none;color:#000;box-shadow:inset 0 0 0 .5px #000}.tr{background:none!important;color:#000;box-shadow:inset 0 0 0 .5px #000}")


# A sheet of Letter is filled to its margins: the sections, rows, columns and cards all take up what is left.
# The bottom line's figures as one row of numbers, or as the share bar alone.
FIG_CSS = (".edb[data-fl=row] .lv{display:flex;flex-wrap:wrap;gap:1mm 4mm}.edb[data-fl=row] .lv>div{border:0;padding:0;background:none;display:flex;gap:1mm;align-items:baseline}"
           ".edb[data-fl=row] .lv b{font-size:1.1em}.edb[data-fl=bar] .lv{display:none}.edb[data-fl=bar] .bar{height:5mm}")
FILL_CSS = (".fillbox.full{display:flex;flex-direction:column;overflow:hidden}.fillbox.full>*{flex:1 1 auto;min-height:0;margin-bottom:0}"
            ".fillbox.full>.sec{display:flex;flex-direction:column}.fillbox.full>.sec>.it,.fillbox.full>.sec>.zb,.fillbox.full>.sec>.colrow{flex:1 1 auto}"
            ".fillbox.full .colrow{display:flex;gap:inherit;align-items:stretch}.fillbox.full .col{flex:1 1 0;min-width:0;display:flex;flex-direction:column}"
            ".fillbox.full .col>*{flex:1 1 auto}.fillbox.full .zb{display:flex;flex-direction:column}.fillbox.full .zb>*{flex:1 1 auto}"
            # A card's frame and rule stretch with it, so the room reads as the card's own.
            ".fillbox.full .it:not(.cr){display:flex;flex-direction:column}.fillbox.full .it:not(.cr)>:last-child{flex:1 1 auto}"
            # A heading never stretches: the room is the stories', not the space under a name.
            ".fillbox.full .ith,.fillbox.full>.sec>.it.ith,.fillbox.full .sh,.fillbox.full h2,.fillbox.full h4{flex:none!important}")


PAGINATE_JS = r"""(function(){
var d=document,B=d.body,src=d.getElementById("doc");if(!src)return;
var mode=B.getAttribute("data-breaks")||"flow",tp=d.querySelector("template").content,ft=tp.getElementById("foot"),
wm=tp.getElementById("wm"),pages=[],box=null,SQ=0.86,ROOM=0.3;
function page(){var p=d.createElement("div");p.className="page";box=d.createElement("div");box.className="pbox";
var f=ft.cloneNode(true);f.removeAttribute("id");p.appendChild(box);p.appendChild(f);
if(wm){var w=wm.cloneNode(true);w.removeAttribute("id");w.className="wm";p.appendChild(w);}B.insertBefore(p,src.parentNode?src:null);pages.push(p);}
function fits(){return box.scrollHeight<=box.clientHeight+1;}
function blank(){return !box.firstChild;}
function used(){var l=box.lastElementChild;if(!l)return 0;var m=parseFloat(getComputedStyle(l).marginBottom)||0;
return (l.getBoundingClientRect().bottom+m-box.getBoundingClientRect().top)/box.clientHeight;}
function shrink(el,floor){var z=1;while(!fits()&&z>floor){z=Math.round((z-0.02)*100)/100;el.style.zoom=z;}return fits();}
function squeeze(el,parent,floor){(parent||box).appendChild(el);if(fits()||shrink(el,floor))return true;
el.style.zoom="";el.parentNode.removeChild(el);return false;}
function shell(sec,cont){var s=d.createElement("section");s.className="sec";["data-toc","data-tone","data-sx","data-pair"].forEach(function(a){
if(sec.hasAttribute(a))s.setAttribute(a,sec.getAttribute(a));});var h=sec.querySelector(":scope > .sh");
if(h){h=h.cloneNode(true);if(cont){var t=h.querySelector("h2");if(t){var c=d.createElement("span");c.className="cont";
c.textContent=" (continued)";t.appendChild(c);}var n=h.querySelector(".note");if(n)n.parentNode.removeChild(n);}s.appendChild(h);}return s;}
function lead(x){return !x.hasAttribute("data-k")||!!x.querySelector("h4");}
function tooBig(n){var H=box.clientHeight,lf=left();
if(lf>=H*0.5)return false;var c=n.cloneNode(true);c.style.visibility="hidden";box.appendChild(c);var h=c.getBoundingClientRect().height;box.removeChild(c);
var k=+n.getAttribute("data-cols")||(n.classList.contains("pack")?2:1);return h/k>lf;}
// A row that would leave more than GAP of the page empty is tried short first (no summary or picture),
// so the story stays on this page instead of the rest of it going blank.
var GAP=0.2;
function tight(el,parent){if(box.clientHeight*(1-used())<GAP*box.clientHeight||!el.querySelector(".as,.pic"))return false;
el.classList.add("tight");if(squeeze(el,parent,SQ))return true;el.classList.remove("tight");return false;}
function unpage(){var pg=pages.pop();pg.parentNode.removeChild(pg);box=pages[pages.length-1].querySelector(".pbox");}
function backfill(list,i,put){if(lead(list[i]))return i;
for(var t=i+1;t<list.length&&!lead(list[t]);t++){var x=list[t];if(put(x)){list.splice(t,1);list.splice(i,0,x);i++;}}return i;}
function flow(n){var items=Array.prototype.slice.call(n.querySelectorAll(":scope > .it")),cur=shell(n,false),count=0;
box.appendChild(cur);if(!fits()&&!blank()){box.removeChild(cur);page();box.appendChild(cur);}
for(var i=0;i<items.length;i++){var it=items[i];
if(squeeze(it,cur,SQ)||tight(it,cur)){count++;continue;}
if(count===0&&box.firstChild===cur){cur.appendChild(it);shrink(it,0.4);count++;continue;}
if(count){var c0=cur;i=backfill(items,i,function(x){return squeeze(x,c0,SQ);});}
if(count===0){box.removeChild(cur);page();box.appendChild(cur);}else{page();cur=shell(n,true);box.appendChild(cur);}
cur.appendChild(it);count++;if(!fits())shrink(it,0.4);}}
var cut={};
function mark(x){(x.getAttribute("data-tl")||"").split(" ").forEach(function(i){if(i)cut[i]=1;});}
var gleft={},FLOOR=0.7;
function left(){return box.clientHeight*(1-used());}
function cutRest(n,zb,ok,rest){var k=0;rest.forEach(function(x){k+=+(x.getAttribute("data-k")||0);mark(x);if(x.parentNode===zb)zb.removeChild(x);});
function alone(){return zb.querySelectorAll(":scope > .it[data-k]").length<2;}
while(!ok()&&!alone()){var l=zb.lastElementChild;if(!l)break;zb.removeChild(l);k+=+(l.getAttribute("data-k")||0);mark(l);}
var only=zb.querySelector(":scope > .it[data-k]"),z=1;while(!ok()&&only&&z>0.4){z=Math.round((z-0.05)*100)/100;only.style.zoom=z;}
if(k){var p=d.createElement("p"),t=n.getAttribute("data-more")||"{n} more";p.className="more";p.textContent=t.replace("{n}",k);zb.appendChild(p);
while(!ok()){var l2=p.previousElementSibling;if(!l2||!l2.hasAttribute("data-k")||alone()){zb.removeChild(p);break;}
zb.removeChild(l2);k+=+(l2.getAttribute("data-k")||0);mark(l2);p.textContent=t.replace("{n}",k);}}}
function orphans(zb){Array.prototype.slice.call(zb.querySelectorAll(":scope > .ih")).forEach(function(h){var x=h.nextElementSibling;
while(x&&!x.hasAttribute("data-k"))x=x.nextElementSibling;if(!x)zb.removeChild(h);});}
function slot(n){var items=Array.prototype.slice.call(n.querySelectorAll(":scope > .it")),g=n.getAttribute("data-grp"),
P=+n.getAttribute("data-pages")||1,F=+n.getAttribute("data-frac")||1,H=box.clientHeight;
if(g===null&&P>1){multi(n,items,P);return;}
var cur=shell(n,false),zb=d.createElement("div");cur.classList.add("slot");zb.className="zb";cur.appendChild(zb);
items.forEach(function(it){zb.appendChild(it);});
var cap;
if(g!==null){if(n.hasAttribute("data-gfirst")){if(!blank())page();gleft[g]=0;
Array.prototype.slice.call(src.querySelectorAll(':scope > [data-grp="'+g+'"]')).forEach(function(x){gleft[g]+=+x.getAttribute("data-gw")||1;});}
var w=+n.getAttribute("data-gw")||1,L=left();box.appendChild(cur);cap=L*w/Math.max(w,gleft[g]);gleft[g]-=w;}
else{if(F>=1&&!blank())page();var was=blank(),L0=left();box.appendChild(cur);cap=F*H;
var nat=cur.getBoundingClientRect().height;
if(!was&&Math.min(cap,nat*FLOOR)>L0){page();box.appendChild(cur);L0=box.clientHeight;}
cap=Math.min(cap,L0);}
function ok(){return cur.scrollHeight<=cur.clientHeight+1;}
cur.style.height=Math.floor(cap)+"px";
var z=1;while(!ok()&&z>FLOOR){z=Math.round((z-0.03)*100)/100;zb.style.zoom=z;}
if(!ok())cutRest(n,zb,ok,[]);
orphans(zb);cur.style.height="";}
function multi(n,items,P){if(!blank()&&1-used()<ROOM)page();var p0=pages.length,b0=box;
for(var z=1;;z=Math.max(FLOOR,Math.round((z-0.1)*100)/100)){var secs=[],j=0,np=P,cur,zb,list=items.slice();
function ok(){return cur.scrollHeight<=cur.clientHeight+1;}
function open(c){cur=shell(n,c);cur.classList.add("slot");zb=d.createElement("div");zb.className="zb";zb.style.zoom=z;cur.appendChild(zb);
box.appendChild(cur);secs.push(cur);cur.style.height=Math.floor(box.getBoundingClientRect().bottom-cur.getBoundingClientRect().top)+"px";}
open(false);
for(;j<list.length;j++){var it=list[j];zb.appendChild(it);if(ok())continue;
if(zb.children.length===1&&box.firstElementChild!==cur){zb.removeChild(it);secs.pop();box.removeChild(cur);page();open(false);j--;continue;}
if(zb.children.length===1){var iz=1;while(!ok()&&iz>0.4){iz=Math.round((iz-0.05)*100)/100;it.style.zoom=iz;}continue;}
zb.removeChild(it);j=backfill(list,j,function(x){zb.appendChild(x);if(ok())return true;zb.removeChild(x);return false;});
if(--np>0){page();open(true);j--;continue;}break;}
if(j>=list.length||z<=FLOOR){if(j<list.length)cutRest(n,zb,ok,list.slice(j));orphans(zb);cur.style.height="";return;}
items.forEach(function(x){x.style.zoom="";n.appendChild(x);});secs.forEach(function(x){x.parentNode.removeChild(x);});
while(pages.length>p0){var pg=pages.pop();pg.parentNode.removeChild(pg);}box=b0;}}
function tear(n){var k=+n.getAttribute("data-cols")||0,max=+n.getAttribute("data-max")||0,kept=0;
Array.prototype.slice.call(n.querySelectorAll(":scope > .tlp")).forEach(function(w){var a=w.getAttribute("data-alt");
if((!a||cut[a])&&(!max||kept<max)){n.insertBefore(w.firstElementChild,w);kept++;}n.removeChild(w);});
if(k){Array.prototype.slice.call(n.querySelectorAll(":scope > .cc")).forEach(function(c){var w=d.createElement("div");
w.className="it pk";w.setAttribute("data-k","1");n.insertBefore(w,c);w.appendChild(c);});n.classList.add("pack");}
return !!n.querySelector(":scope > .it");}
function pack(n){var k=+n.getAttribute("data-cols")||2,items=Array.prototype.slice.call(n.querySelectorAll(":scope > .it")),
g=n.getAttribute("data-grp"),sized=n.classList.contains("slot"),F=+n.getAttribute("data-frac")||1,H=box.clientHeight,cap=0,regions=0,
secs,rows,q,hs,cs,lim,cur,z=1,p0;
if(g!==null){if(n.hasAttribute("data-gfirst")){if(!blank())page();gleft[g]=0;
Array.prototype.slice.call(src.querySelectorAll(':scope > [data-grp="'+g+'"]')).forEach(function(x){gleft[g]+=+x.getAttribute("data-gw")||1;});}
var w=+n.getAttribute("data-gw")||1;cap=left()*w/Math.max(w,gleft[g]);gleft[g]-=w;regions=1;}
else if(sized&&F<1){if(!blank()&&left()<Math.min(F,ROOM)*H)page();cap=Math.min(F*H,left());regions=1;}
else if(sized){if(!blank()&&1-used()<ROOM)page();regions=+n.getAttribute("data-pages")||1;}
else if(!blank()&&(mode==="section"||n.classList.contains("newpage")||1-used()<ROOM))page();
p0=pages.length;
function ok(c){return c.scrollHeight<=c.clientHeight+1;}
function top(){return box.firstElementChild===cur;}
function open(cont,c){cur=shell(n,cont);cur.classList.add("slot");var r=d.createElement("div");r.className="colrow";cur.appendChild(r);
box.appendChild(cur);secs.push(cur);var bot=box.getBoundingClientRect().bottom;if(c)bot=Math.min(bot,cur.getBoundingClientRect().top+c);
lim=Math.max(0,Math.floor(bot-r.getBoundingClientRect().top-1));r.style.height=lim+"px";cs=[];hs=[];
for(var i=0;i<k;i++){var x=d.createElement("div");x.className="col";r.appendChild(x);cs.push(x);hs.push(0);}rows.push(cs);}
function shut(){var x=secs.pop();rows.pop();x.parentNode.removeChild(x);}
function fill(){var put=0;for(;;){if(!q.length)break;var m=0;for(var i=1;i<k;i++)if(hs[i]<hs[m])m=i;
var j=-1;for(var t=0;t<q.length;t++)if(hs[m]+q[t].h<=lim){j=t;break;}
if(j<0&&q[0]&&lim-hs[m]>GAP*lim&&q[0].el.querySelector(".as,.pic")){var x0=q[0];x0.el.classList.add("tight");cs[m].appendChild(x0.el);
var h2=x0.el.getBoundingClientRect().height;cs[m].removeChild(x0.el);if(hs[m]+h2<=lim){x0.h=h2;j=0;}else x0.el.classList.remove("tight");}
if(j<0){if(hs[m]===0&&put===0&&top()){var x=q.shift();x.el.style.zoom=Math.max(0.4,z*lim/x.h);cs[m].appendChild(x.el);hs[m]=lim;put++;}break;}
var y=q.splice(j,1)[0];cs[m].appendChild(y.el);hs[m]+=y.h;put++;}
cs.forEach(function(c){while(!ok(c)&&c.children.length>1){var l=c.lastElementChild;c.removeChild(l);put--;
q.push(items.indexOf(l)>=0?{el:l,i:items.indexOf(l),h:l.getBoundingClientRect().height}:null);}});
q=q.filter(Boolean).sort(function(a,b){return a.i-b.i;});return put;}
for(;;){secs=[];rows=[];open(false,cap);
q=items.map(function(it,i){it.style.zoom=z<1?z:"";it.classList.remove("tight");cs[0].appendChild(it);var h=it.getBoundingClientRect().height;cs[0].removeChild(it);return {el:it,i:i,h:h};});
if(!fill()&&!top()&&g===null){shut();page();open(false,cap);fill();}
while(q.length&&(!regions||secs.length<regions)){page();open(true,0);if(!fill()&&!regions)break;}
if(!q.length||!regions||z<=FLOOR)break;
items.forEach(function(x){x.style.zoom="";n.appendChild(x);});secs.forEach(function(x){x.parentNode.removeChild(x);});
while(pages.length>p0){var pg=pages.pop();pg.parentNode.removeChild(pg);}box=pages[pages.length-1].querySelector(".pbox");
z=Math.max(FLOOR,Math.round((z-0.1)*100)/100);}
if(q.length){var left_=0;q.forEach(function(x){left_+=+(x.el.getAttribute("data-k")||1);mark(x.el);});
var m=0;for(var i=1;i<k;i++)if(hs[i]<hs[m])m=i;var c=cs[m],p=d.createElement("p"),t=n.getAttribute("data-more")||"{n} more";
p.className="more";p.textContent=t.replace("{n}",left_);c.appendChild(p);
while(!ok(c)&&c.children.length>2){var l=p.previousElementSibling;c.removeChild(l);left_+=+(l.getAttribute("data-k")||1);mark(l);
p.textContent=t.replace("{n}",left_);}}
rows.forEach(function(r){var tp=r[0].getBoundingClientRect().top,b=0;r.forEach(function(c){var l=c.lastElementChild;
if(l)b=Math.max(b,l.getBoundingClientRect().bottom-tp);});r[0].parentNode.style.height=Math.ceil(b)+"px";});
secs.forEach(function(x){if(!x.querySelector(".col > *"))x.parentNode.removeChild(x);});}
function cols(n){var k=+n.getAttribute("data-cols")||2,max=+B.getAttribute("data-maxpages")||0,
items=Array.prototype.slice.call(n.querySelectorAll(":scope > .it")),cs=[],ci=0,first=true;
function ok(c){return c.scrollHeight<=c.clientHeight+1;}
function grid(){var s=shell(n,!first);first=false;box.appendChild(s);var g=d.createElement("div");g.className="colrow";s.appendChild(g);
g.style.height=(box.getBoundingClientRect().bottom-g.getBoundingClientRect().top-1)+"px";cs=[];ci=0;
for(var i=0;i<k;i++){var c=d.createElement("div");c.className="col";g.appendChild(c);cs.push(c);}}
function more(left){var c=cs[k-1],p=d.createElement("p"),t=n.getAttribute("data-more")||"{n} more";p.className="more";
p.textContent=t.replace("{n}",left);c.appendChild(p);
while(!ok(c)&&c.childNodes.length>1){c.removeChild(p);c.removeChild(c.lastChild);left++;p.textContent=t.replace("{n}",left);c.appendChild(p);}}
if(!blank()&&1-used()<0.35)page();grid();
for(var j=0;j<items.length;j++){var it=items[j];
for(;;){var c=cs[ci];c.appendChild(it);if(ok(c))break;
if(c.firstChild===it){var z=1;while(!ok(c)&&z>0.5){z=Math.round((z-0.05)*100)/100;it.style.zoom=z;}break;}
c.removeChild(it);ci++;
if(ci>=k){if(max&&pages.length>=max){more(items.length-j);return;}page();grid();}}}}
// Smart fill, in a printed page only: a section that ends early gives its spare rows to the blocks below
// it in the same columns, which move up; a section with more than it holds takes freed rows first; what is
// left goes to the blocks' type. A block only ever takes rows some block held as drawn, so a space the
// editor left open stays open; columns, order and sections never change. Fixed blocks and pages stay put.
function smart(n){var g=n.firstElementChild,all=Array.prototype.filter.call(g.children,function(x){return x.classList.contains("edb")&&x.hasAttribute("data-g");});
var gone=all.filter(function(x){return x.classList.contains("gone");});
function drop(){gone.forEach(function(x){x.parentNode.removeChild(x);});}
if(n.hasAttribute("data-fixed")||!all.length){drop();return;}
var H=g.clientHeight,gap=parseFloat(getComputedStyle(g).rowGap)||0,u=(H+gap)/24,R=24,C=12;
var it=all.map(function(x){var q=x.getAttribute("data-g").split(",").map(Number),o={el:x,x:q[0],y:q[1],w:q[2],h:q[3],fix:x.hasAttribute("data-fixed"),
gone:x.classList.contains("gone"),part:x.hasAttribute("data-part")};
o.need=o.h;o.cap=o.h;
if(o.part&&!o.fix){var e=x.firstElementChild;e.style.zoom=1;var hh=e.getBoundingClientRect().height;e.style.zoom="";
o.need=Math.max(2,Math.ceil((hh+gap)/u-0.05));o.cap=Math.max(o.need,Math.ceil((hh*1.2+gap)/u-0.05));}
else if(!o.fix&&!o.gone)o.cap=Math.min(R,Math.ceil(o.h*1.5));
return o;});
it.sort(function(a,b){return a.y-b.y||a.x-b.x;});
var occ=[];for(var c=0;c<C;c++){occ.push([]);for(var r=0;r<R;r++)occ[c].push(false);}
it.forEach(function(o){for(var c=o.x;c<o.x+o.w;c++)for(var r=o.y;r<o.y+o.h;r++)occ[c][r]=true;});
// Where each block lands for a set of heights: just under the blocks above it in its columns, with the gap
// left between them; a block with none above keeps its row. null when it breaks a rule.
function place(hs){var ny=[],use=[];for(var c=0;c<C;c++){use.push([]);for(var r=0;r<R;r++)use[c].push(false);}
for(var i=0;i<it.length;i++){var o=it[i],y=o.y;
// Column by column, the nearest block above sets it: the block keeps the gap left under that one.
// A column with nothing above keeps the block where it was, so it never rises into space left open.
if(!o.fix){y=0;for(var c=o.x;c<o.x+o.w;c++){var nb=-1,bot=-1;for(var j=0;j<i;j++){var a=it[j];if(a.y<o.y&&a.x<=c&&c<a.x+a.w&&a.y+a.h>bot){bot=a.y+a.h;nb=j;}}
y=Math.max(y,nb<0?o.y:ny[nb]+hs[nb]+(o.y-bot));}}
ny.push(y);if(y<0||y+hs[i]>R)return null;
for(var c2=o.x;c2<o.x+o.w;c2++)for(var r2=y;r2<y+hs[i];r2++){if(use[c2][r2]||!occ[c2][r2])return null;use[c2][r2]=true;}}
return ny;}
// A spot that came out empty beside a section on the same rows widens that section across it, and its
// columns follow the width as drawn (one for every four grid columns).
it.slice().forEach(function(gn){if(!gn.gone)return;var a=it.filter(function(o){return o.part&&!o.fix&&!o.gone&&o.y===gn.y&&o.h===gn.h&&(o.x+o.w===gn.x||gn.x+gn.w===o.x);})[0];
if(!a)return;a.x=Math.min(a.x,gn.x);a.w+=gn.w;it.splice(it.indexOf(gn),1);
a.el.style.gridColumn=(a.x+1)+"/span "+a.w;var pg=a.el.querySelector(".pg[data-kmax]");if(pg)pg.style.setProperty("--k",Math.max(1,Math.min(+pg.getAttribute("data-kmax"),Math.floor(a.w/4))));
var e=a.el.firstElementChild;e.style.zoom=1;var hh=e.getBoundingClientRect().height;e.style.zoom="";
a.need=Math.max(2,Math.ceil((hh+gap)/u-0.05));a.cap=Math.max(a.need,Math.ceil((hh*1.2+gap)/u-0.05));});
var hs=it.map(function(o){return o.gone?0:o.fix?o.h:o.part?Math.min(o.h,o.need):o.h;}),ny=place(hs);
if(!ny){drop();return;}
function grow(i,to){var best=null;for(var k=to;k>hs[i];k--){var t=hs.slice();t[i]=k;var p=place(t);if(p){best=[t,p];break;}}if(best){hs=best[0];ny=best[1];return true;}return false;}
// Sections that run over take freed rows first, in reading order.
it.forEach(function(o,i){if(o.part&&!o.fix&&o.need>hs[i])grow(i,o.need);});
// Then a row at a time round the sections, then the rest, while the type has room to grow into it.
[function(o){return o.part;},function(o){return !o.part;}].forEach(function(f){var more=true;while(more){more=false;
it.forEach(function(o,i){if(!o.fix&&!o.gone&&f(o)&&hs[i]<o.cap&&grow(i,hs[i]+1))more=true;});}});
// Last, an empty band at the foot of a column, under its lowest block, goes to the blocks above it, the lowest
// first: past their caps, since the band would only stay blank. A column nothing was drawn in stays empty.
var foot=[];for(var c3=0;c3<C;c3++){var lo=-1;it.forEach(function(o,i){if(!o.gone&&o.x<=c3&&c3<o.x+o.w)lo=Math.max(lo,ny[i]+hs[i]);});foot.push(lo);
if(lo>0)for(var r3=lo;r3<R;r3++)occ[c3][r3]=true;}
it.map(function(o,i){return i;}).filter(function(i){var o=it[i];return !o.fix&&!o.gone;}).sort(function(a,b){return ny[b]+hs[b]-(ny[a]+hs[a]);})
.forEach(function(i){var o=it[i];for(var c4=o.x;c4<o.x+o.w;c4++)if(foot[c4]!==ny[i]+hs[i])return;grow(i,R-ny[i]);});
it.forEach(function(o,i){if(o.gone||o.fix)return;if(ny[i]!==o.y||hs[i]!==o.h)o.el.style.gridRow=(ny[i]+1)+"/span "+hs[i];});
drop();}
// A section block keeps what fits at a size still comfortable to read; what does not runs on after the
// plan's pages under the section's name, so no story is lost to a block being small.
function spill(n){var hold=d.getElementById("spill"),ed=B.hasAttribute("data-edit");
Array.prototype.forEach.call(n.querySelectorAll(".edb[data-part]"),function(x){var m=x.firstElementChild,run=[],
k=x.getAttribute("data-flow")||x.getAttribute("data-cont")||"",next=Array.prototype.filter.call(src.querySelectorAll(".edb[data-cont]"),function(c){return c.getAttribute("data-cont")===k;})[0];
if(!next&&(ed||!hold||x.hasAttribute("data-nospill")))return;var es=Array.prototype.slice.call(x.querySelectorAll(".pe"));m.style.zoom=x.hasAttribute("data-fit")?0.92:0.72;
while(es.length>1&&x.scrollHeight>x.clientHeight+1){var l=es.pop();l.parentNode.removeChild(l);run.unshift(l);}
m.style.zoom="";if(!run.length)return;
// A section set over several pages carries on in its next block; only what no block takes runs on.
if(next){var to=next.querySelector(".pg");run.reverse().forEach(function(e){to.insertBefore(e,to.firstChild);});return;}
var h=d.createElement("div"),t=d.createElement("h4");h.className="it ith";
t.textContent=x.getAttribute("data-part");h.appendChild(t);hold.appendChild(h);
run.forEach(function(e){e.classList.add("it");hold.appendChild(e);});});}
// Each section numbered, so the pages it runs onto can be told apart for the facing-pages rule below.
Array.prototype.forEach.call(src.children,function(n,i){n.setAttribute("data-sx",i);});
page();var lone=false;
Array.prototype.slice.call(src.children).forEach(function(n){
if((lone||n.classList.contains("alone"))&&!blank())page();lone=n.classList.contains("alone");
if(!n.classList.contains("sec")){if(squeeze(n,null,SQ))return;if(!blank())page();box.appendChild(n);if(!fits())shrink(n,0.4);return;}
if(n.classList.contains("edp")){if(!B.hasAttribute("data-edit")){Array.prototype.slice.call(n.querySelectorAll(".edb[data-cont]")).forEach(function(c){if(!c.querySelector(".pe"))c.parentNode.removeChild(c);});
if(!n.querySelector(".edb"))return;}
if(!blank())page();var pe_=box.closest(".page");if(n.hasAttribute("data-bg"))pe_.style.background=n.getAttribute("data-bg");
var mg_=n.getAttribute("data-mg");if(mg_){var cs_=getComputedStyle(pe_),k_={narrow:0.55,wide:1.5,none:0}[mg_];if(k_!=null)pe_.style.padding=["paddingTop","paddingRight","paddingBottom","paddingLeft"].map(function(q){return parseFloat(cs_[q])*k_+"px";}).join(" ");}
box.appendChild(n);n.firstElementChild.style.height=box.clientHeight+"px";if(!B.hasAttribute("data-edit"))smart(n);spill(n);page();return;}
if(n.id==="spill"&&!n.querySelector(":scope > .it"))return;
// A section that will not fit in what is left of the page starts on the next one when under half the page is left, so
// it never opens with a sliver at a page's foot and runs on: it runs on only from the top of a page.
if(n.classList.contains("sec")&&!n.classList.contains("onepage")&&!n.classList.contains("cover")&&!n.hasAttribute("data-grp")&&!n.hasAttribute("data-frac")&&!n.hasAttribute("data-pages")&&!blank()&&tooBig(n))page();
if(n.classList.contains("onepage")){if(!blank())page();
// A spread opens on a left-hand (even) page; an odd one before it becomes a Notes page.
if(n.classList.contains("leftpage")&&pages.length%2){var np2=d.createElement("section");np2.className="sec onepage cover";np2.innerHTML="<div class=cx><h5>Notes</h5><div class=bnt>"+new Array(29).join("<i></i>")+"</div></div>";box.appendChild(np2);page();}
box.appendChild(n);if(!fits())shrink(n,0.45);page();return;}
if(n.classList.contains("cols")){cols(n);return;}
if(n.classList.contains("tear")&&!tear(n))return;
if(n.classList.contains("pack")){pack(n);return;}
if(n.classList.contains("slot")){slot(n);return;}
if((mode==="section"||n.classList.contains("newpage"))&&!blank())page();
if(mode==="fit"){if(squeeze(n,null,SQ))return;
if(!blank()&&1-used()<ROOM){page();if(squeeze(n,null,0.75))return;unpage();}}
flow(n);
});
src.parentNode.removeChild(src);
pages=pages.filter(function(p){if(p.firstChild.firstChild)return true;p.parentNode.removeChild(p);return false;});
// Facing pages: read as a book (page 1 alone on the right), pages that belong together sit side by side. A section that
// runs onto the next page, or sections marked with one data-pair, make a run; a run of two or more starts on a left-hand
// (even) page and goes on spread by spread. Where it would start on the right, the next page standing alone is moved in
// front of it, else the one before it goes after it, else a lined Notes page goes in. Covers stay where they are.
if(!B.hasAttribute("data-edit")&&pages.length>2)(function(){
// keep: a document that keeps its sections in order (a handoff) moves no page: it first takes an "In this issue" contents
// page after its cover, which turns every page after it, and only then a Notes page where a run is still on the right.
var keep=B.hasAttribute("data-keeporder"),spare=tp.getElementById("sparepad");
function keys(p){var s={};Array.prototype.forEach.call(p.querySelectorAll(".pbox [data-sx],.pbox [data-pair]"),function(x){
if(x.hasAttribute("data-pair"))s["p"+x.getAttribute("data-pair")]=1;else s["s"+x.getAttribute("data-sx")]=1;});return s;}
function fixed(p){return p===pages[0]||!!p.querySelector(".cover,.back");}
function shell_(inner){var np=d.createElement("div");np.className="page";var nb=d.createElement("div");nb.className="pbox";
if(typeof inner==="string")nb.innerHTML=inner;else nb.appendChild(inner);np.appendChild(nb);var nf=ft.cloneNode(true);nf.removeAttribute("id");np.appendChild(nf);
if(wm){var nw=wm.cloneNode(true);nw.removeAttribute("id");nw.className="wm";np.appendChild(nw);}return np;}
function plan(list,move,fill){var ks=list.map(keys),units=[[list[0]]],out=[],alone=[],j=0,bad=0;
for(var i=1;i<list.length;i++){var link=false;for(var k in ks[i])if(ks[i-1][k]){link=true;break;}
if(link)units[units.length-1].push(list[i]);else units.push([list[i]]);}
while(j<units.length){var u=units[j];
if(u.length>1&&(out.length+1)%2===1){var m=-1;bad++;
if(move)for(var t=j+1;t<units.length;t++)if(units[t].length===1&&!fixed(units[t][0])){m=t;break;}
if(m>=0){out.push(units.splice(m,1)[0][0]);alone.push(true);}
else if(move&&out.length&&alone[alone.length-1]&&!fixed(out[out.length-1])){units.splice(j+1,0,[out.pop()]);alone.pop();}
else if(fill){out.push(shell_("<section class='sec onepage cover'><div class=cx><h5>Notes</h5><div class=bnt>"+new Array(29).join("<i></i>")+"</div></div></section>"));alone.push(false);}}
u.forEach(function(p){out.push(p);alone.push(u.length===1);});j++;}
return {out:out,bad:bad};}
var list=pages.slice();
if(keep&&spare&&plan(list,false,false).bad){var sp=spare.cloneNode(true);sp.removeAttribute("id");list.splice(1,0,shell_(sp));}
var out=plan(list,!keep,true).out;
var host=pages[0].parentNode,at=pages[pages.length-1].nextSibling;
out.forEach(function(p){host.insertBefore(p,at);});pages=out;})();
// A back cover printed two-sided belongs on the back of a sheet, so it never lands on an odd page.
if(B.hasAttribute("data-even")&&pages.length%2&&pages[pages.length-1].querySelector(".back")){page();
var np_=tp.getElementById("notespad");if(np_){var s_=np_.cloneNode(true);s_.removeAttribute("id");box.appendChild(s_);}
var bk=pages.splice(pages.length-2,1)[0];bk.parentNode.appendChild(bk);pages.push(bk);}
pages.forEach(function(p,i){var n=p.querySelector(".pn");if(n)n.textContent="page "+(i+1)+" of "+pages.length;
Array.prototype.forEach.call(p.querySelectorAll(".fpg"),function(x){x.textContent=i+1;});
Array.prototype.forEach.call(p.querySelectorAll(".fpgs"),function(x){x.textContent=pages.length;});});
// The contents: each section's first page, and no line for a section the pages left out.
var firstp={};pages.forEach(function(p,i){Array.prototype.forEach.call(p.querySelectorAll("[data-toc]"),function(x){
var k=x.getAttribute("data-toc");if(!firstp[k])firstp[k]=i+1;});});
Array.prototype.slice.call(d.querySelectorAll("[data-pg]")).forEach(function(x){var k=x.getAttribute("data-pg");
if(firstp[k])x.textContent=firstp[k];else x.parentNode.parentNode.removeChild(x.parentNode);});
// Each section's first place gets an anchor for the contents' link; each jump line gets the page its spread
// or teaser ended up on.
var anch={};pages.forEach(function(p){Array.prototype.forEach.call(p.querySelectorAll("[data-toc]"),function(x){var k=x.getAttribute("data-toc");if(!anch[k]&&!x.id){x.id="toc-"+k;anch[k]=1;}});});
Array.prototype.forEach.call(d.querySelectorAll("[data-jump]"),function(x){var t=d.getElementById("edp-"+x.getAttribute("data-jump")),pg=t&&t.closest(".page");
var n=pg?pages.indexOf(pg)+1:0;if(n)x.textContent=n;else{var j=x.closest(".jump,li");if(j)j.parentNode.removeChild(j);}});
// An editorial block sets its type to fill the block, or at the size picked for it.
var FITMIN=0.15,READMIN=0.66;
// Whether this browser gives places inside a zoomed element in that element's own units (Safari, Chrome before
// 128) or the page's (Chrome since): a 10px box in one zoomed 2x measures 10 in the first, 20 in the second.
var ZQ=(function(){var a=d.createElement("div"),b=d.createElement("div");a.style.cssText="position:absolute;left:0;top:0;zoom:2;visibility:hidden";b.style.cssText="width:10px;height:10px";
a.appendChild(b);d.body.appendChild(a);var w=b.getBoundingClientRect().width;d.body.removeChild(a);return {old:w>0&&w<15};})();
// Each article in a block is its own card: once the block fits, its rows stretch to the block's foot and each
// story's text grows until it fills its own card, so cards side by side can end up different sizes. A picture
// beside the text takes the card's full height. CELLMAX is the most a story's type grows to (2.4 times as drawn).
// A calm layout (a magazine) keeps one type size through the issue: a story's type grows only a little, and the
// block's room goes to its pictures and to the blocks around it instead (a short section set alone
// on a page came out at two and a half times the size of the rest).
var CALM=B.hasAttribute("data-calm"),CELLMAX=CALM?1.1:2.4;
function cellsOf(n){return Array.prototype.slice.call(n.querySelectorAll(".pg>.pe,.cd.art:not(.cdg),.cd.cdg>.cdb,.edi>.sty"));}
// Back to the block as drawn, before it is fitted again (editorial mode fits a block over and over).
function unfill(x){x.classList.remove("efl");Array.prototype.forEach.call(x.querySelectorAll(".pz"),function(z){var c=z.parentNode;while(z.firstChild)c.insertBefore(z.firstChild,z);c.removeChild(z);});
Array.prototype.forEach.call(x.querySelectorAll("[data-cell]"),function(c){c.removeAttribute("data-cell");c.style.height="";c.style.overflow="";c.style.boxSizing="";c.style.flex="";});
Array.prototype.forEach.call(x.querySelectorAll(".cdg"),function(g){g.style.gridTemplateRows="";});}
function fill(x,n,ok){var cs=cellsOf(n);if(!cs.length)return;var nz=parseFloat(n.style.zoom)||1;
// Rows stretch: the block's content runs the block's full height, a section's rows share what is left, and a
// card's picture beside its text runs the card's height.
x.classList.add("efl");Array.prototype.forEach.call(n.querySelectorAll(".cd.cdg"),function(g){var sp=g.getAttribute("data-ip")||"top",t=0;
Array.prototype.forEach.call(g.children,function(c){if(c.matches("h3,.by"))t++;});var a=[];for(var k=0;k<t;k++)a.push("auto");
g.style.gridTemplateRows=a.concat(sp==="top"?["auto","minmax(0,1fr)"]:sp==="bottom"?["minmax(0,1fr)","auto"]:["minmax(0,1fr)"]).join(" ");});
if(!ok()){unfill(x);return;}
// Each card's height, held as it is now, in its own units. offsetHeight gives those in every browser; a box's
// place on screen also carries the zoom the page is shown at (a phone shows it at a third or so), which cut
// every card to a fraction of its height there.
var hs=cs.map(function(c){var h=c.offsetHeight;if(!h){h=c.getBoundingClientRect().height;if(!ZQ.old){var k=nz;for(var e=c.parentElement;e&&e!==n;e=e.parentElement)k*=parseFloat(getComputedStyle(e).zoom)||1;h/=k;}}return h;});
cs.forEach(function(c,i){c.setAttribute("data-cell","");c.style.boxSizing="border-box";c.style.height=hs[i]+"px";c.style.flex="none";c.style.overflow="hidden";});
cs.forEach(function(c){var z=d.createElement("div");z.className="pz";while(c.firstChild)z.appendChild(c.firstChild);c.appendChild(z);
function fits(){return c.scrollHeight<=c.clientHeight+1&&c.scrollWidth<=c.clientWidth+1;}
var a=1,b=CELLMAX/nz;if(b<=1.02||!fits())return;z.style.zoom=b;if(fits())return;
for(var k=0;k<9;k++){var m=(a+b)/2;z.style.zoom=m;if(fits())a=m;else b=m;}z.style.zoom=a;});
if(!ok())unfill(x);}
window.edfit=function(x){unfill(x);var n=x.firstElementChild,f=+x.getAttribute("data-z")||0,pt=x.hasAttribute("data-part"),sm=x.hasAttribute("data-fit"),lo=sm?0.92:pt?0.72:0.5,hi=sm?(x.hasAttribute("data-cont")||CALM?1.04:1.2):pt?(CALM?1.08:1.25):x.hasAttribute("data-big")?4:x.hasAttribute("data-flat")?1:CALM?1.15:1.6,i;
x.style.setProperty("--bh",x.clientHeight+"px");
// What is measured, found once a block: every line of text and picture, the zoom between each and the block's
// content (a Text size role zooms its text too), and every box of text inside it that clips what runs past it (a picture's crop or a one-line ellipsis clips on purpose).
var es=Array.prototype.slice.call(n.querySelectorAll("p,li,h1,h2,h3,h4,h5,h6,td,th,dt,dd,figcaption,blockquote,cite,img")),zin=es.map(function(e){var k=1;for(;e&&e!==n;e=e.parentElement)k*=parseFloat(getComputedStyle(e).zoom)||1;return k;}),
cl=Array.prototype.filter.call(n.querySelectorAll("*"),function(e){var c=getComputedStyle(e);return /hidden|clip|auto|scroll/.test(c.overflowX+c.overflowY)&&c.textOverflow!=="ellipsis"&&!!e.querySelector("p,li,h1,h2,h3,h4,h5,h6,td,dd,blockquote");});
// It fits when nothing spills from the block or from a box inside it that clips, and every line of text and
// every picture lies inside the block's edges: a column inside a section clips what runs past it, so the block
// alone cannot say. Safari (and Chrome before 128) gives a zoomed element's place in its own zoomed units, not
// the page's: there each one is scaled back by its zoom, or a block set larger than as drawn looked as if it fitted.
function ok(){if(x.scrollHeight>x.clientHeight+1||x.scrollWidth>x.clientWidth+1)return false;
for(var k=0;k<cl.length;k++){var c=cl[k];if(c.isConnected&&c.clientHeight&&(c.scrollHeight>c.clientHeight+1||c.scrollWidth>c.clientWidth+1))return false;}
var r=x.getBoundingClientRect(),nz=parseFloat(n.style.zoom)||1;
for(k=0;k<es.length;k++){var q=es[k].getBoundingClientRect(),s=ZQ.old?nz*zin[k]:1;if(q.width&&q.height&&(q.bottom*s>r.bottom+1.5||q.right*s>r.right+1.5))return false;}return true;}
// The largest size from a to b at which it fits (a itself when even a is too big).
function down(a,b){n.style.zoom=a;if(!ok())return;for(var k=0;k<9;k++){var z=(a+b)/2;n.style.zoom=z;if(ok())a=z;else b=z;}n.style.zoom=a;}
// A size the editor picked is the most it will be: past what fits, it comes down with the rest. Fit to card
// fills the block, then goes on down as far as it must, so all of it stays inside the card.
// The words never go below READMIN of their size (a block of pictured stories was set at a seventh of
// it, as the pictures beside the text do not shrink with it). Past what fits at that size, the pictures give way:
// smaller, then left out from the last story up; then, in a brief nobody is watching, whole stories from the end (a
// written article its paragraphs, below). Editorial mode shows what is left over as cut off, at a readable size.
var floor=f?Math.min(READMIN,f/100):READMIN;
if(f){n.style.zoom=f/100;if(!ok())down(Math.min(floor,f/100),f/100);}else{n.style.zoom=hi;if(!ok()){down(lo,hi);if(!ok())down(floor,lo);}}
var pics=Array.prototype.slice.call(n.querySelectorAll(".pic"));
if(!ok()&&pics.length){var top_=parseFloat(n.style.zoom)||1;[0.75,0.55,0.4].some(function(k){x.style.setProperty("--pk",k);down(floor,Math.max(floor,top_));return ok();});
for(i=pics.length-1;i>=0&&!ok();i--){pics[i].classList.add("pgone");down(floor,Math.max(floor,top_));}}
if(!ok()&&!B.hasAttribute("data-edit")){var ents=Array.prototype.slice.call(n.querySelectorAll(".pe")),dropped=0;
for(i=ents.length-1;i>0&&!ok();i--){ents[i].parentNode.removeChild(ents[i]);dropped++;}
if(dropped){x.setAttribute("data-dropped",dropped);}}
x.toggleAttribute("data-small",(parseFloat(n.style.zoom)||1)<READMIN-0.005);
// Nobody is watching a brief built on its schedule, so what will not fit goes a whole paragraph at a
// time from the end, and a written article says it was cut. Editorial mode shows the block as cut off.
if(!ok()&&!B.hasAttribute("data-edit")){var ps=n.querySelectorAll(".sty>p:not(.meta):not(.edn),.art>p:not(.by),.edt>p,.cd p:not(.by):not(.cdm)"),j=ps.length-1,cut=false;
for(;j>0&&!ok();j--){ps[j].parentNode.removeChild(ps[j]);cut=true;}
// One paragraph left and still too long: it ends a whole sentence early, then a word, never half way through a line.
var lp=ps[j];if(!ok()&&lp&&lp.parentNode){var ss=lp.textContent.match(/[^.!?]+[.!?]+["\u201d\u2019)]*\s*|[^.!?]+$/g)||[];
while(ss.length>1&&!ok()){ss.pop();lp.textContent=ss.join("").trim()+" \u2026";cut=true;}
var ws=lp.textContent.replace(/ \u2026$/,"").split(/\s+/);while(ws.length>3&&!ok()){ws.pop();lp.textContent=ws.join(" ")+" \u2026";cut=true;}}
if(cut&&ps[j]&&ps[j].closest(".art")&&!/\u2026$/.test(ps[j].textContent))ps[j].textContent+=" [\u2026]";}
// A size the editor picked stays as picked, and a map's or a headline's block fills itself already.
// A block set to sit at its top, middle or foot keeps its stories as they are and leaves the room around them.
if(!f&&!x.hasAttribute("data-flat")&&!x.hasAttribute("data-big")&&!x.hasAttribute("data-al")&&ok())fill(x,n,ok);
x.classList.toggle("over",!ok());};
Array.prototype.forEach.call(d.querySelectorAll(".edb"),window.edfit);
// Shown smaller (a phone fits the page to its screen), text sets a little wider and a card sized at full scale
// can gain a line and clip it: once a view has set its zoom, a block with a card that runs over is fitted again.
window.edrefit=function(){Array.prototype.forEach.call(d.querySelectorAll(".edb.efl"),function(x){
for(var cs=x.querySelectorAll("[data-cell]"),k=0;k<cs.length;k++)if(cs[k].scrollHeight>cs[k].clientHeight+1){window.edfit(x);return;}});};
// A full sheet: columns nobody uses go so their neighbours widen, each page's content is set larger until
// it meets the foot, and what room is left goes to the cards, so a column ends at the margin.
if(B.hasAttribute("data-fill"))pages.forEach(function(p){var b=p.querySelector(".pbox");if(b.querySelector(".cover,.edp")||!b.firstChild)return;box=b;
Array.prototype.slice.call(b.querySelectorAll(".colrow")).forEach(function(r){r.style.height="";
Array.prototype.slice.call(r.querySelectorAll(":scope > .col")).forEach(function(c){if(!c.firstElementChild)r.removeChild(c);});});
Array.prototype.slice.call(b.querySelectorAll(".cr")).forEach(function(r){var cc=r.querySelectorAll(":scope > .cc"),n=cc.length,
k=getComputedStyle(r).gridTemplateColumns.split(" ").length;if(!n)return;
if(n<k)r.style.gridTemplateColumns="repeat("+n+",minmax(0,1fr))";else if(n%k)cc[n-1].style.gridColumn="span "+(k-n%k+1);});
var w=d.createElement("div");w.className="fillbox";while(b.firstChild)w.appendChild(b.firstChild);b.appendChild(w);
var lo=1,hi=1.5,i;for(i=0;i<8;i++){var z=(lo+hi)/2;w.style.zoom=z;if(fits())lo=z;else hi=z;}
function set(z){w.style.zoom=z;w.style.height=Math.floor(b.clientHeight/z)+"px";}
function spills(){var R=b.getBoundingClientRect().bottom;return Array.prototype.some.call(b.querySelectorAll(".it,p,h3,li"),function(x){return x.getBoundingClientRect().bottom>R+1;});}
// A page well short of full even at the largest type (the end of a run) stays as it is: stretched, its
// cards would stand tall and empty, and its type would be blown up.
w.style.zoom=lo;if(lo>1.45&&w.getBoundingClientRect().height<b.getBoundingClientRect().height*0.8){w.style.zoom="";return;}
set(lo);w.classList.add("full");while(spills()&&lo>0.9){lo=Math.round((lo-0.01)*100)/100;set(lo);}});
Array.prototype.slice.call(d.querySelectorAll(".cvp")).forEach(function(x){x.textContent=pages.length+" including this cover";});
if(pages.length)pages[pages.length-1].style.breakAfter="auto";
Array.prototype.forEach.call(d.querySelectorAll(".fmk"),function(x){var b=x.closest(".page");b=b&&b.querySelector(".pbox");if(b&&x.parentNode!==b)b.appendChild(x);});
// A zine: the pages shrunk two to a landscape sheet and set in saddle-stitch order, so the sheets printed two-sided
// (flip on the short edge), stacked, folded and stapled down the middle read in order. Blank pages make the count a
// multiple of four.
if(B.hasAttribute("data-zine")&&pages.length){var host=pages[0].parentNode,pw=pages[0].offsetWidth,ph=pages[0].offsetHeight,
bk=pages.length>1&&pages[pages.length-1].querySelector(".back")?pages.pop():null;
while((pages.length+(bk?1:0))%4){var bl=d.createElement("div");bl.className="page znotes";     // a filler page is lined for notes, never wasted
bl.innerHTML="<div class=pbox><div class=cx style='height:100%'><h5>Notes</h5><div class=bnt>"+new Array(29).join("<i></i>")+"</div></div></div>";host.appendChild(bl);pages.push(bl);}
if(bk){host.appendChild(bk);pages.push(bk);}     // blanks go inside, before the back cover, which stays the outside of the last fold
var N=pages.length,sc=Math.min(ph/2/pw,pw/ph),order=[];
for(var zi=0;zi<N/4;zi++)order.push([N-1-2*zi,2*zi],[2*zi+1,N-2-2*zi]);
order.forEach(function(pr){var sh=d.createElement("div");sh.className="zsheet";sh.style.width=ph+"px";sh.style.height=pw+"px";
pr.forEach(function(k){var sl=d.createElement("div");sl.className="zslot";var pg=pages[k];pg.style.transform="scale("+sc+")";pg.style.breakAfter="auto";
sl.appendChild(pg);sh.appendChild(sl);});host.appendChild(sh);});
B.style.width=ph+"px";}

})();"""


# A tone leans on no colour and rasterizes nothing: text, links and rules stay real in the PDF, every
# fill goes, and each mark takes the one ink. Only pictures are filtered.
def tone_css(sel, ink, paper, land):
    return (f"{sel} *{{color:{ink}!important;border-color:{ink}!important;background:transparent!important;text-shadow:none}}"
            f"{sel} .pb{{box-shadow:inset 0 0 0 .7px {ink}}}{sel} .bar{{display:none}}{sel} .wm{{display:none}}"
            f"{sel} .map .sea{{fill:{paper}}}{sel} .map .ld{{fill:{land};stroke:{ink}}}{sel} .map .st{{stroke:{ink}}}"
            f"{sel} .map .dt,{sel} .map .sq,{sel} .map .ht{{fill:{ink}}}{sel} .map .ht{{opacity:.3}}{sel} .map .dl{{fill:{paper}}}"
            f"{sel} .map .ao{{stroke:{ink}}}{sel} .map text.cn,{sel} .map text.sn,{sel} .map text.wn,{sel} .map text.tn{{fill:{ink};stroke:{paper}}}"
            f"{sel} img:not(.lg){{filter:grayscale(1)}}{sel} .mk i{{background:{ink}!important}}")


TONE_CSS = (tone_css("[data-tone=bw]", "#000", "#fff", "#eee") + "[data-tone=bw]{background:#fff!important;color:#000}"
            + tone_css("[data-tone=inv]", "#fff", "#000", "#222") + "[data-tone=inv]{background:#000!important;color:#fff}"
            + tone_css("[data-tone=inv] [data-tone=bw]", "#000", "#fff", "#eee") + "[data-tone=inv] [data-tone=bw]{background:#fff!important}"
            + "[data-tone=inv] img.lg,[data-tone=inv] .fend,[data-tone=inv] .fendx img,[data-tone=inv] .fendp img,[data-tone=inv] .fmk{filter:invert(1) hue-rotate(180deg)}body[data-tone=inv] .page{background:#000}")
SERIF = "'Liberation Serif','DejaVu Serif','Times New Roman',Times,serif"
# Covers, back covers and the editorial grid. @H: a page's height inside its margins, @F: the whole
# page, @M: the margins, and @N: the size of a name set across the page.
COVER_CSS = (".cx{min-height:@Hmm;display:flex;flex-direction:column;gap:2.4mm}.page:has(.bleed){padding:0}"
             ".bleed .cx{min-height:@Fmm;padding:@M}.cx h5{margin:0;font-size:6.8pt;letter-spacing:.18em;text-transform:uppercase;border-bottom:1px solid currentColor;padding-bottom:.6mm}"
             ".cxn{font:700 @Npt/1 " + SERIF + ";letter-spacing:.01em;text-align:center}.cxr{display:flex;justify-content:space-between;gap:3mm;font-size:8pt;border-top:1px solid #17202C;border-bottom:3px double #17202C;padding:1mm 0}"
             ".cxp{margin:0;font-size:9pt;line-height:1.42}.cxs{margin:auto 0 0;font-size:6.6pt;text-align:center;opacity:.75}.cx .lv b{font-size:18pt}"
             ".toc{margin:0;padding:0;list-style:none;font-size:10pt}.toc li{display:flex;align-items:baseline;gap:1.5mm;padding:.9mm 0}"
             ".toc i{flex:1 1 auto;border-bottom:1px dotted currentColor}.toc b{font:600 9.5pt " + SERIF + "}"
             ".cxa{display:grid;gap:1mm}.cxa p{margin:0 0 1.2mm;font-size:8.2pt;line-height:1.38;overflow-wrap:anywhere}"
             ".cm h1{font:700 21pt/1.08 " + SERIF + ";margin:0;color:#0F2440}.cmk{font-size:7.6pt;font-weight:700;letter-spacing:.2em;text-transform:uppercase}"
             ".cmi{flex:1 1 30mm;min-height:30mm;margin:0 calc(var(--ms)*-1);background:#17202C;display:flex;align-items:center;justify-content:center;overflow:hidden}"
             ".cmi img{width:100%;height:100%;object-fit:cover;display:block}.cmi img.lg{width:30%;height:auto;object-fit:contain}.cmi img.lgm{width:22%}.cmi img.lgw{width:58%}"
             ".cml{margin:0;padding:0;list-style:none;display:grid;gap:1mm;font-size:8.8pt;line-height:1.25;font-weight:600}.cml li{border-top:1px solid #C9CFD8;padding-top:1mm}"
             ".ct{justify-content:center;align-items:center;text-align:center;gap:3mm}.ct img{width:32%;height:auto}.ct img.lgm{width:22%}.ct .cxp{letter-spacing:.14em}.ct hr{width:30%;border:0;border-top:1px solid currentColor;margin:1mm 0}"
             ".ct>.cxa,.ct>.cxc{width:100%;text-align:left}"
             ".cn h1{font:700 18pt/1.1 " + SERIF + ";margin:0}.cn .lead{font:10.5pt/1.36 " + SERIF + ";margin:0}"
             ".cnc{display:grid;flex:1 1 auto;grid-template-columns:repeat(2,minmax(0,1fr));gap:3mm 4mm;border-top:1px solid #17202C;padding-top:2mm;align-content:start}"
             ".cnc div{font:9pt/1.32 " + SERIF + "}.cnc b{display:block;font-size:10pt;line-height:1.2}.cnc small{font-size:7pt;opacity:.8}.cnc p{margin:.8mm 0 0}"
             ".cp{background:#0E1218;color:#fff;justify-content:space-between}.cp .cxn{font-size:calc(@Npt*1.6);letter-spacing:-.01em;text-align:left}"
             ".cp h1{font:700 22pt/1.08 " + SERIF + ";margin:0}.cp .cpb{height:2.4mm;background:var(--p);margin:2mm 0}.cp .cxr{border-color:#fff}.cp .cxp{color:#D5DBE3}"
             ".cvx2{margin:0;font-size:6.4pt;opacity:.75}"
             ".bk{justify-content:center;text-align:center;align-items:center}.bk img{width:22%;height:auto}.bk img.lgm{width:20%}.bl2{text-align:left;width:100%}"
             ".bqr{width:58%;max-width:80mm}.bqr svg{display:block;width:100%;height:auto}.bqa{font:600 10pt 'DejaVu Sans Mono',monospace;overflow-wrap:anywhere}"
             ".bnt{flex:1 1 auto;display:flex;flex-direction:column}.bnt i{flex:1 1 0;border-bottom:1px solid #C9CFD8}"
             )
# A spread's opening page (spreads and exposés, under reports).
SPREAD_CSS = (".sppic svg{display:block;width:100%;height:auto;max-height:140mm}.spmap figcaption{text-align:left;font-size:7pt}.sppic{margin:0 0 4mm;flex:0 1 auto}.sppic img{display:block;width:100%;max-height:150mm;object-fit:cover;border-radius:1mm}"
              ".sppic figcaption{font-size:6.6pt;color:#5B6576;margin-top:.8mm;text-align:right}"
              ".spl .spw{display:flex;flex-direction:column;height:100%}.spl h2.sph{font-size:24pt;line-height:1.08;margin:1mm 0 3mm;background:none!important;color:inherit!important;"
              "border:0!important;padding:0!important;letter-spacing:normal!important;text-transform:none!important;text-decoration:none}"
              ".spl .sph a{color:inherit;text-decoration:none}.spl .spb{font-size:8pt;color:#5B6576;margin:0 0 3mm}"
              ".spl .spd{font-size:11pt;line-height:1.45;margin:0}.spl .spw[data-nopic] h2.sph{font-size:32pt;margin-top:30mm}")
GRID_CSS = (".pfg{display:grid;grid-template-columns:1fr auto 1fr;gap:3mm;align-items:baseline}.pfc{text-align:center}.pfr{text-align:right}"
            ".art h3{font:700 12pt/1.2 " + SERIF + ";margin:0 0 .8mm;color:#0F2440}.art h3 a{color:inherit}.art .by{margin:0 0 1mm;font-size:.84em;color:#5B6576;letter-spacing:.02em}"
            ".art p{margin:0 0 1.2mm;line-height:1.42;overflow-wrap:anywhere}.art .pic{float:none;display:block;width:100%;height:auto;max-height:calc(var(--bh,160mm)*.5*var(--pk,1));object-fit:cover;margin:0 0 1.4mm}.ap{padding-bottom:0}"
            ".edn{margin:1mm 0 0;padding:.6mm 1.6mm;border-left:.7mm solid #7A4FB0;font-size:.92em;white-space:pre-wrap;overflow-wrap:anywhere}"
             ".edn b{display:block;font-size:.8em;letter-spacing:.08em;text-transform:uppercase;color:#7A4FB0}"
             ".edp{height:100%}.edg{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));grid-template-rows:repeat(24,minmax(0,1fr));gap:1mm}"
             ".edink{grid-column:1/-1;grid-row:1/-1;z-index:4;pointer-events:none;position:relative}.edink svg,.inksvg{display:block;width:100%;height:100%;overflow:visible}"
             # Cover pieces as blocks: each fills its block; names and headlines are set to fill it by the type.
             ".bd{border:.5mm solid #17202C}.pcr{display:block;font-size:6.4pt;color:#5B6576;text-align:right;margin-top:.4mm}"
             ".cbtn{display:inline-block;padding:.8mm 2.4mm;border-radius:1mm;background:#1D5FA8;color:#fff!important;text-decoration:none}"
             ".cqr{display:inline-block;vertical-align:middle;margin-left:2mm}.cqr svg{width:16mm;height:16mm;display:block}"
             ".jump{margin:1mm 0 0;font-size:8pt;font-weight:700;font-style:italic}.jump a{color:inherit}"
             ".rel h5{margin:0 0 1.4mm;font:700 9pt sans-serif;letter-spacing:.1em;text-transform:uppercase;border-bottom:.4mm solid currentColor}"
             ".rel ol{margin:0;padding-left:4mm;font-size:8.6pt}.rel li{margin:0 0 1.4mm}.rel small{display:block;color:#5B6576;font-size:7pt}"
             ".toc li{flex-wrap:wrap}.toc li small{display:block;flex-basis:100%;font-size:.86em;color:#5B6576;margin:-.4mm 0 .8mm}.toc li a{color:inherit;text-decoration:none}"
             ".ci{margin:0}.cin{font:700 22pt/1 " + SERIF + ";letter-spacing:.01em;text-align:center}.cit{font-size:7.6pt;letter-spacing:.14em;text-transform:uppercase;text-align:center}"
             ".cik{font-size:7.6pt;font-weight:700;letter-spacing:.2em;text-transform:uppercase}.cid{font-size:9pt;text-align:center}"
             ".cil1{font:700 21pt/1.08 " + SERIF + ";color:#0F2440}.cili{list-style:none;padding:0;margin:0;display:grid;gap:1.2mm}"
             ".cili li{border-left:1.2mm solid var(--c,#9AA6B6);padding-left:2mm;font-weight:600}.cist{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:2mm 4mm}"
             ".cist b{display:block}.cist small{color:#5B6576}.cist p{margin:.6mm 0 0;font-size:8.6pt}.cisum{font-size:10.5pt;line-height:1.4}"
             ".cipic{height:var(--bh,60mm);margin:0}.cipic img{width:100%;height:100%;object-fit:cover;display:block}.cilg{height:var(--bh,30mm);display:flex;align-items:center;justify-content:center}"
             ".cilg img{max-width:100%;max-height:100%}.cidtg{display:flex;gap:3mm;align-items:center;border-left:2mm solid var(--p);padding:1mm 2mm;background:#F3F5F8}"
             ".cidtg span{font:700 8pt sans-serif;letter-spacing:.08em}.cidtg b{flex:1;font-size:12pt}.cix{font-size:7pt;color:#5B6576}.cisp{font-weight:700;color:#7A1F1F}"
             ".citb{border-collapse:collapse;width:100%;font-size:9pt}.citb th{text-align:left;width:28%;color:#5B6576;font-weight:600;padding:.8mm 0}.citb td{padding:.8mm 0}"
             ".edb{min-width:0;min-height:0;overflow:hidden;position:relative;--bh:40mm}.edb[data-noh] .sh,.edb[data-noh] .bl>h2,.edb[data-noh] .cxc>h5,.edb[data-noh] .pt>h2{display:none}.edi{display:flow-root}.edb h2{margin:0}.edb .bl{margin:0}"
             ".sty{border-left:2.4px solid var(--c,#C9CFD8);padding-left:2mm;display:flow-root}.sty h3{font-size:10pt;line-height:1.22;margin:0 0 .6mm;color:#0F2440}.sty h3 a{color:#0F2440}"
             ".sty p{margin:.5mm 0}.sty .pic{float:none;display:block;width:100%;height:calc(var(--bh)*.42*var(--pk,1));max-height:none;margin:0 0 1mm}"
             ".gfxb{width:100%;height:100%;display:flex;align-items:center;justify-content:center}.gfxb>svg{display:block;max-width:100%;max-height:100%}.pg{display:grid;grid-template-columns:repeat(var(--k,1),minmax(0,1fr));gap:1.6mm 3mm}.pe{min-width:0;break-inside:avoid;display:flow-root;border-left:2px solid var(--c,#C9CFD8);padding:0 0 .6mm 1.6mm}"
             ".pe.lead{grid-column:1/-1}.pe.lead h3{font-size:13pt}.pe h3{font-size:9.6pt;line-height:1.22;margin:0 0 .5mm;color:#0F2440}.pe h3 a{color:#0F2440}.pe p{margin:.4mm 0;font-size:8.4pt;line-height:1.32}"
             ".pe .meta{font-size:7pt}.pe .pic{float:none;display:block;width:100%;height:auto;max-height:calc(var(--bh)*.4*var(--pk,1));object-fit:cover;margin:0 0 .8mm}.pe.bare{border:0;padding-left:0}"
             ".edb[data-fr=box]{border:.3mm solid currentColor;padding:1.4mm}.edb[data-fr=rule]{border-top:.6mm solid currentColor;padding-top:1mm}.edb[data-fr=shade]{background:#F1F3F6;padding:1.4mm}"
             ".bpic{display:flex;flex-direction:column;height:var(--bh,100%);margin:0}.bpic img{flex:1 1 0;min-height:0;width:100%;object-fit:cover}.bpic img.ct{object-fit:contain}.bpic figcaption{font-size:7pt;color:#5B6576;padding-top:.6mm}"
             ".seal{height:100%;border:.5mm double currentColor;padding:2mm 3mm;display:flex;flex-direction:column;gap:1mm}.seal h3{margin:0;font:700 11pt/1.2 " + SERIF + "}.seal p{margin:0;font-size:8pt}"
             ".seal .cph{font:8.4pt/1.45 'DejaVu Sans Mono','Liberation Mono',monospace;overflow-wrap:anywhere;white-space:pre-wrap}.seal .sq{flex:none;width:30mm;margin:0 auto}.seal .sq svg{display:block;width:100%;height:auto}"
             ".sgn{display:grid;grid-template-columns:repeat(auto-fit,minmax(38mm,1fr));gap:3mm 6mm;padding-top:1mm}.sgc small{display:block;font-size:6.6pt;letter-spacing:.1em;text-transform:uppercase;color:#5B6576}"
             ".sgc b{display:block;font-size:10pt;line-height:1.25}.sgc span{display:block;font-size:8pt}.sgc i{display:block;border-bottom:1px solid currentColor;height:9mm;margin-bottom:.6mm}.sgc img{height:9mm;max-width:100%;object-fit:contain;display:block}"
             ".sgnote{margin:2mm 0 0;font-size:8pt}.pp{display:grid;grid-template-columns:repeat(var(--k,2),minmax(0,1fr));gap:3mm 4mm}.ppc{display:flex;gap:2.4mm;align-items:flex-start;min-width:0}"
             ".ppc img{flex:none;width:18mm;height:18mm;object-fit:cover;border-radius:50%}.ppc b{display:block;font:700 11pt/1.2 " + SERIF + "}.ppc small{display:block;font-size:7pt;letter-spacing:.08em;text-transform:uppercase;color:#5B6576}.ppc p{margin:.8mm 0 0;font-size:8.4pt;line-height:1.34}"
             ".cd{height:100%;display:flow-root}.cd h3{margin:0 0 .8mm;font:700 12pt/1.16 " + SERIF + ";color:#0F2440}.cd h3 a{color:inherit}.cd p{margin:0 0 1.2mm;line-height:1.4;overflow-wrap:anywhere}"
             ".cd .pic{display:block;width:100%;height:calc(var(--bh)*.46*var(--pk,1));object-fit:cover;margin:0 0 1.2mm}.cd .pic.ct{object-fit:contain}.cd .by{font-size:.84em;color:#5B6576}"
             ".cdh{display:flex;align-items:center}.cdh h3{font-size:15pt;margin:0}.cdl{display:flex;flex-direction:column;gap:.5mm;justify-content:center}.cdl small{font-size:.8em;color:#5B6576}.cdl span{font:.84em 'DejaVu Sans Mono',monospace;overflow-wrap:anywhere}"
             ".cdq{height:100%;margin:0;padding:1mm 3mm;border-left:1mm solid #17202C;display:flex;flex-direction:column;justify-content:center}.cdq p{margin:0;font:italic 13pt/1.26 " + SERIF + "}.cdq cite{font-size:.78em;font-style:normal;color:#5B6576;margin-top:1mm}"
             ".cdm{display:flex;flex-wrap:wrap;gap:1mm 2mm;align-items:center;font-size:.9em;color:#5B6576}.mst{text-align:center;display:flex;flex-direction:column;gap:1.4mm;align-items:center;height:100%;justify-content:center}.mst img{height:14mm;width:auto}.mst .cxr{width:100%}.mst .cxr span{white-space:nowrap}.mstt{margin:0;font-size:7.6pt;letter-spacing:.14em;text-transform:uppercase}"
             ".bpic img.pc{flex:1 1 0;min-height:0;width:100%;object-fit:cover}.bpic img.pc.ct{object-fit:contain}"
             ".cdg{display:grid;gap:1.4mm 2.4mm;align-content:start}.cdg[data-ip=left]{grid-template-columns:calc(var(--is)*1%) minmax(0,1fr)}.cdg[data-ip=right]{grid-template-columns:minmax(0,1fr) calc(var(--is)*1%)}"
             ".cdg[data-ip=right]>.pic{order:2}.cdg[data-ip=bottom]>.pic{order:2}.cdg>h3,.cdg>.by{grid-column:1/-1;margin:0}.cd.cdg .pic{margin:0;width:100%}"
             ".cd.cdg[data-ip=top] .pic,.cd.cdg[data-ip=bottom] .pic{height:calc(var(--bh)*var(--is)/100*var(--pk,1))}.cd.cdg[data-ip=left] .pic,.cd.cdg[data-ip=right] .pic{height:auto;aspect-ratio:4/3;max-height:calc(var(--bh)*.96)}.cdb{min-width:0}"
             # A block filled card by card (fill() in PAGINATE_JS): its content runs the block's height, a section's rows
             # share the room left, and a picture beside a card's text runs the card's height.
             ".edb[data-al]>.edi{height:100%;display:flex;flex-direction:column}.edb[data-al=top]>.edi{justify-content:flex-start}.edb[data-al=middle]>.edi{justify-content:center}.edb[data-al=bottom]>.edi{justify-content:flex-end}"
             ".edb.efl>.edi{height:100%;display:flex;flex-direction:column}.edb.efl>.edi>*{flex:none}.edb.efl>.edi>.pt,.edb.efl>.edi>.cd,.edb.efl>.edi>.sty{flex:1 0 auto;height:auto}"
             ".edb.efl .pt{display:flex;flex-direction:column}.edb.efl .pt>*{flex:none}.edb.efl .pt>.pg{flex:1 0 auto}.edb.efl .cd.cdg{align-content:stretch}"
             ".edb.efl .cd.cdg[data-ip=left] .pic,.edb.efl .cd.cdg[data-ip=right] .pic{height:100%;max-height:none;aspect-ratio:auto;min-height:0}.pz{display:flow-root}"
             ".pic.ph{display:block;background:repeating-linear-gradient(45deg,#DCE1E8 0 6px,#EEF1F5 6px 12px)}"
             ".pg[data-ip=left] .pic,.pe[data-ip=left] .pic{float:left;width:calc(38%*var(--pk,1));height:auto;margin:.4mm 2mm 1mm 0}.pg[data-ip=right] .pic,.pe[data-ip=right] .pic{float:right;width:calc(38%*var(--pk,1));height:auto;margin:.4mm 0 1mm 2mm}.edb .pic.pgone{display:none}.pe[data-ip=none] .pic,.pg[data-ip=none] .pic{display:none}.pe[data-ip=top] .pic{float:none;width:100%}"
             ".edt.plain{border:0;padding:0}.edt[data-st=head] p{font:700 20pt/1.12 " + SERIF + "}.edt[data-st=sub] p{font:600 12.5pt/1.2 " + SERIF + "}.edt[data-st=cap] p{font-size:7.4pt;color:#5B6576}.edt[data-st=body] p{font:10pt/1.42 " + SERIF + "}"
             ".edt{height:100%;padding:1mm 2mm;border:.3mm solid currentColor}.edt .by{margin:1mm 0 0;font-size:.84em;font-style:italic;white-space:normal}.edt h3{margin:0 0 .8mm;font:700 11pt/1.2 " + SERIF + "}.edt p{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}"
             ".edt[style*='--tf'] p,.edt[style*='--tf'] h3{font-family:var(--tf)}.edt[style*='--tw'] p{font-weight:var(--tw)}.edt[style*='--ts'] p,.edt[style*='--ts'] h3{font-style:var(--ts)}.edt[style*=background]{padding:1.5mm 2.5mm}.edt[style*='color:'] p{color:inherit}"
             # Election results: the map, its key, and each race's table.
             ".elx .elmap{display:block;width:100%;height:auto;max-height:calc(var(--bh,200mm) - 16mm)}.elc{margin:0 0 1mm;font-size:7pt;color:#5B6576}"
             ".elg{margin:.6mm 0 1.2mm;font-size:6.6pt}.elk{display:inline-block;width:2.4mm;height:2.4mm;vertical-align:-.3mm;margin-right:.3mm}.elk.dot{border-radius:50%}"
             ".elk.hx{background:repeating-linear-gradient(45deg,#2F5BD3 0 .5mm,#fff .5mm 1mm)}"
             ".elr{display:grid;grid-template-columns:repeat(var(--k),1fr);gap:1.6mm 3mm}.elt{break-inside:avoid}.elt h4{margin:0;font:700 8pt/1.2 " + SERIF + "}"
             ".elt table{width:100%;border-collapse:collapse;font-size:7pt}.elt th{text-align:left;font-weight:600;border-bottom:.2mm solid currentColor}"
             ".elt td,.elt th{padding:.3mm .6mm}.elt td+td,.elt th+th{text-align:right;white-space:nowrap}.elt tr.w td{font-weight:700}"
             ".elt td i{display:inline-block;width:1.2mm;height:2.6mm;margin-right:.8mm;vertical-align:-.4mm}"
             # Coming up: date, what, kind.
             ".cal table{width:100%;border-collapse:collapse;font-size:8pt}.cal td{padding:.7mm .8mm;border-top:.2mm solid #D5DAE1;vertical-align:top}"
             ".cal td.cd{white-space:nowrap;font-weight:600;width:1%}.cal td.ck{white-space:nowrap;text-align:right;color:#5B6576;width:1%}.cal small{color:#5B6576}"
             # Deployments: the map, its key and the rows.
             ".dpx .map{display:block;width:100%;height:auto;max-height:calc(var(--bh,200mm) - 20mm)}.dpg{margin:.6mm 0 1.2mm;font-size:6.6pt}"
             ".dpk{display:inline-block;width:2.2mm;height:2.2mm;margin:0 .4mm 0 1.2mm;vertical-align:-.2mm;border-radius:50%}.dpk.sq{border-radius:0}.dpk.dm{border-radius:0;transform:rotate(45deg) scale(.8)}"
             ".dpt{width:100%;border-collapse:collapse;font-size:7.4pt}.dpt th{text-align:left;font-weight:600;border-bottom:.3mm solid currentColor;padding:.4mm .6mm}"
             ".dpn{font-size:6.6pt;color:#5B6576;margin:.6mm 0 1.4mm}.dpt td{padding:.5mm .6mm;border-top:.2mm solid #D5DAE1;vertical-align:top}.dpt td.dn{text-align:right;white-space:nowrap}.dpt td.da,.dpt td.ds{white-space:nowrap;color:#5B6576}"
             # A combatant command: its line, figures, theaters, ships and releases.
             ".cmx p{margin:.6mm 0;font-size:8pt}.cmx .cmh{color:#5B6576}.cmx .cmk{display:flex;flex-wrap:wrap;gap:1mm 4mm;margin:1mm 0}"
             ".cmx .cmk b{display:block;font-size:12pt;line-height:1.1}.cmx .cmk span{font-size:6.4pt;color:#5B6576;text-transform:uppercase}.cmx small{color:#5B6576}"
             # The military balance: its chart, axis and names; tables, figures and map borrow the deployments' and commands'.
             ".blx .bch{display:block;width:100%;height:auto;max-height:70mm}.blx .bax{font:6pt sans-serif;fill:#5B6576}.blx .blb{font:600 6.4pt sans-serif;fill:#17202C}"
             ".blx .dpt th[colspan]{padding-top:1.4mm;text-transform:uppercase;font-size:6.4pt;color:#5B6576;border-bottom:.2mm solid #D5DAE1}.blx a{color:inherit}"
             ".blx .cmk{display:flex;flex-wrap:wrap;gap:1mm 4mm;margin:1mm 0}.blx .cmk b{display:block;font-size:12pt;line-height:1.1}.blx .cmk span{font-size:6.4pt;color:#5B6576;text-transform:uppercase}"
             # A cork board, a frame of one, or its item list.
             ".bdx .bdsvg{display:block;width:100%;height:auto;max-height:calc(var(--bh,200mm) - 16mm)}"
             # A report: placed as a block, or as special edition pages after the cover.
             ".rli{margin:.3em 0;padding-left:1.2em;text-indent:-1.2em}.rli span{display:inline-block;width:1.2em;text-indent:0}.rbd{margin:.6em 0}"
             ".rbd svg{display:block;width:100%;height:auto;max-height:calc(var(--bh,200mm) - 20mm)}.rbd figcaption{font-size:.85em;color:#5B6576}"
             ".rpx .pe h3{margin:1.2mm 0 .6mm}.rpx .pe h4{margin:1mm 0 .4mm}.rpx .pe p{margin:.3em 0}.spx .it{padding:0 0 .8mm}.spx .wfig{margin:.6mm auto 1.4mm;break-inside:avoid}.spx .wfig img{display:block;width:100%;height:auto}.spx .wfig figcaption{font-size:.78em;color:#5B6576}"
             ".spx .wfig.wleft{float:left;margin:.4mm 3mm 1mm 0}.spx .wfig.wright{float:right;margin:.4mm 0 1mm 3mm}.spx .wq{margin:1mm 0 1.4mm;padding-left:2.4mm;border-left:.6mm solid #17202C;font-style:italic}.spx sup{font-size:.68em;line-height:0}"
             ".spx .it h3{margin:2.4mm 0 .6mm}.spx .it h4{margin:1.6mm 0 .4mm}.spx .it p{margin:0}"
             ".mapx .mapfig{margin:0}.mapx .mapfig img{display:block;width:100%;height:auto;max-height:calc(var(--bh,250mm) - 24mm);object-fit:contain}"
             ".gfxx .gfxfig{margin:0;display:flex;justify-content:center}.gfxx .gfxfig svg{display:block;width:100%;height:auto;max-height:calc(var(--bh,250mm) - 24mm)}"
             ".spk{font-size:8pt;letter-spacing:.14em;text-transform:uppercase;color:#7A1F1F;font-weight:700;margin:0 0 1mm}.cxsp{font-weight:700}"
             ".rpic{margin:0 0 1.2mm}.rpic img{display:block;width:100%;max-height:calc(var(--bh,200mm) * .45);object-fit:cover}.rpic figcaption{font-size:6.4pt;color:#5B6576;text-align:right}"
             + SPREAD_CSS + MAP_CSS +
             ".bdw{margin:.8mm 0 0;font-size:6.6pt;color:#5B6576}"
             ".bdl table{width:100%;border-collapse:collapse;font-size:8pt}.bdl td{padding:.6mm .8mm;border-top:.2mm solid #D5DAE1;vertical-align:top}"
             ".bdl td.bk{white-space:nowrap;color:#5B6576;width:1%}.bdl small{color:#5B6576}.bdl h3{font-size:8.5pt;margin:2mm 0 .8mm}.bdl ul{margin:0;padding-left:4mm;font-size:8pt}")
# In editorial mode only: blocks that take a drag, a corner that resizes one, the cell it would land on.
EDIT_CSS = (".pe.sel{position:relative}.edsh{position:absolute;right:-5px;top:0;bottom:0;width:8px;cursor:ew-resize;background:#1D5FA8;opacity:.75;border-radius:3px;z-index:3}"
            ".edih{position:absolute;z-index:4;background:#1D5FA8;opacity:.8;border-radius:3px}.edih.v{width:8px;cursor:ew-resize}.edih.h{height:8px;cursor:ns-resize}"
            ".edih[data-is]::after{content:attr(data-is);position:absolute;left:10px;top:-14px;background:#1D5FA8;color:#fff;font:700 9px sans-serif;padding:1px 3px;border-radius:2px}"
            ".edb[data-rule]::before{content:'Rule';position:absolute;left:0;bottom:0;z-index:2;background:#1D5FA8;color:#fff;font:700 8px sans-serif;padding:1px 4px;letter-spacing:.06em}"
            "html{user-select:none;background:#6B7685;overflow:hidden;touch-action:none}body{margin:0 auto;padding:0;width:auto}.edg{outline:1px dashed #9AA6B6;background-image:linear-gradient(to right,rgba(29,95,168,.07) 1px,transparent 1px);background-size:calc(100%/12) 100%}"
            "#spread{display:flex;justify-content:center;align-items:center;gap:2px;padding:8px;box-sizing:border-box}html.edallv,html.edallv *{touch-action:pan-y pinch-zoom!important}#spread.edall{flex-wrap:wrap;justify-content:flex-start;align-items:flex-start;gap:28px;padding:20px;margin:0 auto}#spread.edall .page{cursor:pointer;outline:3px solid transparent;outline-offset:3px}#spread.edall .page.act{outline-color:#2F6FDE}#hold{position:absolute;left:-99999px;top:0}.page{background:#fff;box-shadow:0 1px 8px rgba(0,0,0,.4);margin:0;flex:none}"
            ".page.act{box-shadow:0 0 0 2px #1D5FA8,0 1px 8px rgba(0,0,0,.4)}.page.ghost{background:none;box-shadow:none}.page.ghost.add{outline:3px dashed rgba(255,255,255,.65);outline-offset:-8px;cursor:pointer;display:flex;align-items:center;justify-content:center;color:#fff;font:700 96px sans-serif;padding:0}"
            ".edb{cursor:grab;outline:1px solid rgba(29,95,168,.28);background:rgba(255,255,255,.72)}.edb:hover{outline-color:#1D5FA8}"
            ".edb.sel{outline:2px solid #1D5FA8;z-index:3}.edb.over{outline:2px solid #C8323A}.edb.over::after{content:'Cut off';position:absolute;right:0;top:0;background:#C8323A;color:#fff;font:700 8px sans-serif;padding:1px 3px}"
            ".edb.empty,.edb.pend{background:repeating-linear-gradient(45deg,#F1F3F6 0 6px,#fff 6px 12px)}.edb.empty .edi,.edb.pend .edi{font:9px sans-serif;color:#5B6576;padding:2px}.edb[data-part].over::after{content:'Runs on'}"
            ".edb[data-cont] .pg:empty::before{content:'Continues here';font:9px sans-serif;color:#5B6576}.pe[data-key]{cursor:pointer}.pe.sel{outline:2px solid #C8323A;outline-offset:1px}"
            ".edhold{outline:3px solid #1D5FA8!important;outline-offset:2px;box-shadow:0 6px 18px rgba(0,0,0,.28)}"
            ".edr{position:absolute;width:11px;height:11px;margin:-6px;background:#fff;border:2px solid #1D5FA8;border-radius:50%;box-sizing:border-box;touch-action:none;display:none;font-style:normal;z-index:5}"
            ".edr[data-d=nw]{left:0;top:0;cursor:nwse-resize}.edr[data-d=n]{left:50%;top:0;cursor:ns-resize}.edr[data-d=ne]{left:100%;top:0;cursor:nesw-resize}.edr[data-d=e]{left:100%;top:50%;cursor:ew-resize}"
            ".edr[data-d=se]{left:100%;top:100%;cursor:nwse-resize}.edr[data-d=s]{left:50%;top:100%;cursor:ns-resize}.edr[data-d=sw]{left:0;top:100%;cursor:nesw-resize}.edr[data-d=w]{left:0;top:50%;cursor:ew-resize}"
            ".edm{position:absolute;left:50%;top:0;transform:translate(-50%,-100%);min-width:34px;height:16px;padding:0 6px;background:#1D5FA8;color:#fff;border-radius:6px 6px 0 0;font:700 10px/16px sans-serif;text-align:center;cursor:grab;touch-action:none;display:none;font-style:normal;z-index:5}"
            ".edov{position:relative;pointer-events:none;z-index:6;outline:2px solid #1D5FA8}.edov .edr,.edov .edm{display:block;pointer-events:auto}.edgh{background:rgba(29,95,168,.22);outline:2px solid #1D5FA8;z-index:4;pointer-events:none}.edo{opacity:.55;outline:2px dashed #1D5FA8}"
            ".edg{touch-action:none}.edg.tool{cursor:crosshair}.edg.tool .edb{cursor:crosshair}.edb.to{outline:3px solid #C8323A;outline-offset:-1px}.pe.to{outline:2px solid #C8323A}.pe.drag{opacity:.4}"
            ".edfly{position:fixed;z-index:9;pointer-events:none;background:#1D5FA8;color:#fff;font:600 11px/1.2 sans-serif;padding:3px 7px;border-radius:5px;max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}"
            ".edb.pend.card,.edb.pend.txt{background:rgba(255,255,255,.92)}.edb.pend.card .edi,.edb.pend.txt .edi{font:inherit;color:inherit;padding:0}.edchg{position:absolute;right:0;top:0;background:#7A4FB0;color:#fff;font:700 8px sans-serif;padding:1px 3px}"
            ".edta{display:block;width:100%;height:100%;border:0;outline:2px solid #1D5FA8;resize:none;background:#fff;color:#17202C;font:inherit;padding:1mm 2mm;box-sizing:border-box;user-select:text}")
EDIT_JS = r"""(function(){var d=document,m=JSON.parse(d.getElementById("edmeta").textContent);
function post(o){o.ed=1;parent.postMessage(o,"*");}
// The cover mark: dragged anywhere inside the page's margins.
(function(){var fd=null;function at(v){var r=fd.b.getBoundingClientRect(),w=fd.r.width,h=fd.r.height,cl=function(q){return Math.min(1,Math.max(0,q));},
x=r.width>w?cl((v.clientX-fd.ox-r.left)/(r.width-w)):0,y=r.height>h?cl((v.clientY-fd.oy-r.top)/(r.height-h)):0;
fd.e.style.left=x*100+"%";fd.e.style.top=y*100+"%";fd.e.style.transform="translate(-"+x*100+"%,-"+y*100+"%)";fd.x=x;fd.y=y;}
Array.prototype.forEach.call(d.querySelectorAll(".fmk"),function(e){e.style.pointerEvents="auto";e.style.cursor="grab";e.title="Drag to place";});
d.addEventListener("pointerdown",function(v){var e=v.target.closest&&v.target.closest(".fmk");if(!e)return;v.stopPropagation();v.preventDefault();
var r=e.getBoundingClientRect();fd={e:e,b:e.parentNode,r:r,ox:v.clientX-r.left,oy:v.clientY-r.top,x:null,y:null};try{e.setPointerCapture(v.pointerId);}catch(_){}},true);
d.addEventListener("pointermove",function(v){if(!fd)return;v.stopPropagation();at(v);},true);
function up(v){if(!fd)return;v.stopPropagation();var z=fd;fd=null;if(z.x!=null)post({t:"fav",x:Math.round(z.x*1e4)/1e4,y:Math.round(z.y*1e4)/1e4});}
d.addEventListener("pointerup",up,true);d.addEventListener("pointercancel",up,true);})();
if(!m.plan){post({t:"ready",meta:m});return;}
var C=12,R=24,B={},sel=null,dr=null,down=null,last=null,wait=0,sw=null,holdT=0,HOLD=380,uz=1,tp={},pz=null,pan=null,gh=d.createElement("div"),Rt=d.documentElement,
ps=Array.prototype.slice.call(d.querySelectorAll(".page")),at=0,view="focus",sp=d.createElement("div"),hold=d.createElement("div"),
mode="swap",tool="",fly=d.createElement("div"),ov=d.createElement("div"),zoom=1;gh.className="edgh";fly.className="edfly";ov.className="edov";
sp.id="spread";hold.id="hold";d.body.appendChild(sp);d.body.appendChild(hold);ps.forEach(function(p){hold.appendChild(p);});
m.plan.blocks.forEach(function(b){if(b.k!=="ink")B[b.id]=b;});
function all(){return Object.keys(B).map(function(k){return B[k];});}
function el(id){return Array.prototype.filter.call(d.querySelectorAll(".edb"),function(x){return x.getAttribute("data-id")===id;})[0];}
function put(e,b){e.style.gridColumn=(b.x+1)+"/span "+b.w;e.style.gridRow=(b.y+1)+"/span "+b.h;}
function pno(p){var e=p&&p.querySelector&&p.querySelector(".edp");return e?+e.getAttribute("data-p"):null;}
// A page after the plan's: the sections that run on there.
function runOf(p){var k=[];if(p&&p.querySelectorAll&&pno(p)==null)Array.prototype.forEach.call(p.querySelectorAll("[data-toc]"),function(x){var t=x.getAttribute("data-toc");if(k.indexOf(t)<0)k.push(t);});return k;}
function geo(){return all().map(function(b){return {id:b.id,p:b.p,x:b.x,y:b.y,w:b.w,h:b.h};});}
// The spreads as a book has them: the cover alone on the right, then pages in pairs. Focus is one page at a time.
function rows(){var r=[],n;if(view==="all")return [ps.slice()];if(view==="focus"||innerWidth<520){ps.forEach(function(p){r.push([p]);});return r;}
r.push([null,ps[0]]);for(n=1;n<ps.length;n+=2)r.push([ps[n],ps[n+1]||null]);return r;}
function fit(){var c=rows()[at]||[],p=ps[0],z;Rt.style.zoom=1;sp.classList.toggle("edall",view==="all");Rt.classList.toggle("edallv",view==="all");if(view==="all"){var cols=Math.max(1,Math.min(ps.length,Math.round(innerWidth/230))),pw=p.offsetWidth+28;sp.style.width=(cols*pw+12)+"px";z=(innerWidth-16)/(cols*pw+12);Rt.style.zoom=z;zoom=z;sp.style.minHeight="";Rt.style.overflow="auto";if(window.edrefit)window.edrefit();return;}sp.style.width="";z=Math.min((innerWidth-20)/(c.length*p.offsetWidth+4),(innerHeight-20)/p.offsetHeight)*uz;Rt.style.zoom=z;zoom=z;sp.style.minHeight=Math.floor(innerHeight/z)+"px";Rt.style.overflow=uz>1?"auto":"";if(uz<=1)scrollTo(0,0);if(window.edrefit)window.edrefit();}
// Closer: the editor's own zoom on top of the fit (1 is the page fitted to the window, up to 4), kept from page to
// page. The point under the fingers or the pointer stays where it is; zoomed in, the page scrolls and pans.
function scrollPx(dx,dy){var a=sp.getBoundingClientRect();scrollBy(dx,dy);var b=sp.getBoundingClientRect(),mx=a.left-b.left,my=a.top-b.top;
if(Math.abs(mx)>0.5&&Math.abs(dx-mx)>0.5)scrollBy((dx-mx)*dx/mx,0);if(Math.abs(my)>0.5&&Math.abs(dy-my)>0.5)scrollBy(0,(dy-my)*dy/my);}
function setUz(nz,cx,cy){nz=Math.round(clampv(nz,1,4)*100)/100;if(nz===uz)return;if(cx==null){cx=innerWidth/2;cy=innerHeight/2;}
var a=sp.getBoundingClientRect(),fx=(cx-a.left)/a.width,fy=(cy-a.top)/a.height;uz=nz;fit();
if(uz>1){var b=sp.getBoundingClientRect();scrollPx(b.left+fx*b.width-cx,b.top+fy*b.height-cy);}post({t:"uz",v:uz});}
function ghost(add){var g=d.createElement("div");g.className="page ghost"+(add?" add":"");g.style.width=ps[0].offsetWidth+"px";g.style.height=ps[0].offsetHeight+"px";if(add)g.textContent="+";return g;}
function show(k){var r=rows();at=Math.max(0,Math.min(r.length-1,k));while(sp.firstChild){if(sp.firstChild.classList.contains("ghost"))sp.removeChild(sp.firstChild);else hold.appendChild(sp.firstChild);}
ps.forEach(function(p){p.classList.remove("cur");});r[at].forEach(function(p,j){if(p){p.classList.add("cur");sp.appendChild(p);}else sp.appendChild(ghost(j===1));});fit();
var c=r[at].filter(Boolean);post({t:"page",at:ps.indexOf(c[0]),end:ps.indexOf(c[c.length-1]),n:ps.length,view:view,back:at>0,on:at<r.length-1,p:pno(c[0]),q:pno(c[c.length-1]),run:runOf(c[0]),map:ps.map(function(x){var n=pno(x);return n!=null?n:runOf(x).indexOf("special")>=0?"s":null;})});}
function goTo(i){var r=rows();for(var k=0;k<r.length;k++)if(r[k].indexOf(ps[i])>=0)return show(k);show(0);}
function act(p){Array.prototype.forEach.call(d.querySelectorAll(".page.act"),function(x){x.classList.remove("act");});if(!p||p.classList.contains("ghost"))return;p.classList.add("act");var n=pno(p);if(n!=null)post({t:"act",p:n});else if(runOf(p).length)post({t:"act",run:runOf(p)});}
function grid(x,y){var gs=d.querySelectorAll(".page.cur .edg"),best=null,bd=1e12;for(var i=0;i<gs.length;i++){var r=gs[i].getBoundingClientRect(),
a=x<r.left?r.left-x:x>r.right?x-r.right:0,b=y<r.top?r.top-y:y>r.bottom?y-r.bottom:0;if(a+b<bd){bd=a+b;best=gs[i];}}return best;}
function cell(g,x,y){var r=g.getBoundingClientRect();return {c:(x-r.left)/r.width*C,r:(y-r.top)/r.height*R};}
function hit(a,b){return a.x<b.x+b.w&&b.x<a.x+a.w&&a.y<b.y+b.h&&b.y<a.y+a.h;}
function clampv(v,a,z){return Math.max(a,Math.min(z,v));}
function gridOf(p){return Array.prototype.filter.call(d.querySelectorAll(".edp"),function(x){return +x.getAttribute("data-p")===p;}).map(function(x){return x.firstElementChild;})[0];}
// Pen, highlighter and eraser: strokes in 0-1000 across and down the page, drawn over everything on it.
// While one is in hand, a press on the page draws and nothing under it moves.
var INK={},ik=null,inkSt={c:"#C8323A",w:3},SVGN="http://www.w3.org/2000/svg";
function inkOn(){return tool==="pen"||tool==="hl"||tool==="erase";}
function inkLay(p,make){var g=gridOf(p);if(!g)return null;var e=null;Array.prototype.forEach.call(g.children,function(x){if(x.classList.contains("edink"))e=x;});
if(!e&&make){e=d.createElement("div");e.className="edink";var sv=d.createElementNS(SVGN,"svg");sv.setAttribute("class","inksvg");sv.setAttribute("viewBox","0 0 1000 1000");sv.setAttribute("preserveAspectRatio","none");e.appendChild(sv);g.appendChild(e);}return e;}
function inkPath(s){var p=d.createElementNS(SVGN,"path");p.setAttribute("d",s.d);p.setAttribute("fill","none");p.setAttribute("stroke",s.c);p.setAttribute("stroke-width",s.w);p.setAttribute("stroke-linecap",s.hl?"butt":"round");
p.setAttribute("stroke-linejoin","round");if(s.hl)p.setAttribute("stroke-opacity",".4");p.setAttribute("vector-effect","non-scaling-stroke");return p;}
function inkDraw(p){var e=inkLay(p,!!INK[p]);if(!e)return;var sv=e.firstChild;while(sv.firstChild)sv.removeChild(sv.firstChild);(INK[p]?INK[p].s:[]).forEach(function(s){sv.appendChild(inkPath(s));});}
function inkSync(list){var was=Object.keys(INK);INK={};list.forEach(function(b){INK[b.p]={id:b.id,s:(b.v&&b.v.s)||b.s||[]};});was.concat(Object.keys(INK)).forEach(function(p){inkDraw(+p);});}
function inkXY(g,v){var r=g.getBoundingClientRect(),cl=function(q){return Math.round(Math.max(0,Math.min(1,q))*1000);};return [cl((v.clientX-r.left)/r.width),cl((v.clientY-r.top)/r.height)];}
function inkD(pts){var o="M"+pts[0][0]+" "+pts[0][1];if(pts.length===1)o+="L"+pts[0][0]+" "+pts[0][1];for(var i=1;i<pts.length&&o.length<7900;i++)o+="L"+pts[i][0]+" "+pts[i][1];return o;}
function inkSeg(px,py,ax,ay,bx,by,sx,sy){px*=sx;py*=sy;ax*=sx;ay*=sy;bx*=sx;by*=sy;var dx=bx-ax,dy=by-ay,l=dx*dx+dy*dy,t=l?Math.max(0,Math.min(1,((px-ax)*dx+(py-ay)*dy)/l)):0,x=ax+t*dx-px,y=ay+t*dy-py;return x*x+y*y;}
function inkErase(q){var L=INK[ik.p];if(!L)return;var r=ik.g.getBoundingClientRect(),sx=r.width/1000,sy=r.height/1000,e=inkLay(ik.p,false);
L.s.forEach(function(s,i){if(ik.gone.indexOf(i)>=0)return;var n=s.d.match(/\d+/g).map(Number),R2=Math.pow(8+s.w/2,2),hit=false;
for(var j=0;j+1<n.length&&!hit;j+=2)hit=inkSeg(q[0],q[1],n[j],n[j+1],n[j+2]!=null?n[j+2]:n[j],n[j+3]!=null?n[j+3]:n[j+1],sx,sy)<R2;
if(hit){ik.gone.push(i);var pe=e&&e.firstChild.childNodes[i];if(pe)pe.style.display="none";}});}
function inkMove(v){var q=inkXY(ik.g,v),L=ik.pts[ik.pts.length-1];
if(tool==="erase"){var n=Math.max(1,Math.ceil((Math.abs(q[0]-L[0])+Math.abs(q[1]-L[1]))/6));for(var k=1;k<=n;k++)inkErase([L[0]+(q[0]-L[0])*k/n,L[1]+(q[1]-L[1])*k/n]);ik.pts.push(q);return;}
if(Math.abs(q[0]-L[0])+Math.abs(q[1]-L[1])<3)return;ik.pts.push(q);ik.el.setAttribute("d",inkD(ik.pts));}
d.addEventListener("pointerdown",function(v){if(!inkOn()||view==="all"||ik)return;if(v.pointerType==="mouse"&&v.button!==0)return;var g=v.target.closest&&v.target.closest(".edg");if(!g)return;
v.stopPropagation();v.preventDefault();var p=+g.parentNode.getAttribute("data-p");act(g.closest(".page"));try{Rt.setPointerCapture(v.pointerId);}catch(_){}
ik={g:g,p:p,id:v.pointerId,pts:[inkXY(g,v)],gone:[]};
if(tool==="erase"){inkErase(ik.pts[0]);return;}var e=inkLay(p,true);ik.el=inkPath({d:inkD(ik.pts),c:inkSt.c,w:inkSt.w,hl:tool==="hl"});e.firstChild.appendChild(ik.el);},true);
d.addEventListener("pointermove",function(v){if(!ik||v.pointerId!==ik.id)return;v.stopPropagation();inkMove(v);},true);
function inkUp(v){if(!ik||v.pointerId!==ik.id)return;v.stopPropagation();var z=ik;ik=null;
if(tool==="erase"){if(z.gone.length)post({t:"inkdel",p:z.p,i:z.gone});return;}
var s={d:inkD(z.pts),c:inkSt.c,w:inkSt.w,hl:tool==="hl"};(INK[z.p]=INK[z.p]||{id:"",s:[]}).s.push(s);post({t:"ink",p:z.p,s:s});}
d.addEventListener("pointerup",inkUp,true);d.addEventListener("pointercancel",inkUp,true);
inkSync(m.plan.blocks.filter(function(b){return b.k==="ink";}));
function place(b){var e=el(b.id),g=gridOf(b.p);if(!e||!g)return;if(e.parentNode!==g)g.appendChild(e);put(e,b);}
function spot(b,p){for(var y=0;y+b.h<=R;y++)for(var x=0;x+b.w<=C;x++){var t={x:x,y:y,w:b.w,h:b.h};
if(!all().some(function(o){return o!==b&&o.p===p&&hit(t,o);}))return {p:p,x:x,y:y};}return null;}
// The next space that holds it: on this page, then the pages after. With none, the editor's page gets one more.
function room(b){var n=Object.keys(B).reduce(function(z,k){return Math.max(z,B[k].p+1);},ps.filter(function(x){return pno(x)!=null;}).length);
for(var p=b.p;p<n;p++){var t=spot(b,p);if(t)return t;}return null;}
function settle(me){var q=[me],over=[];while(q.length){var a=q.shift();all().forEach(function(b){
if(b===a||b===me||b.p!==a.p||!hit(a,b)||over.indexOf(b.id)>=0)return;b.y=a.y+a.h;if(b.y+b.h<=R){q.push(b);return;}
var t=room(b);if(t){b.p=t.p;b.x=t.x;b.y=t.y;return;}b.y=Math.max(0,R-b.h);over.push(b.id);});}return over;}
// Everything that moves slides there, so the editor sees what made room.
function flip(fn){var a={},list=function(){return Array.prototype.slice.call(d.querySelectorAll(".page.cur .edb"));};list().forEach(function(e){a[e.getAttribute("data-id")]=e.getBoundingClientRect();});fn();
var k=parseFloat(Rt.style.zoom)||1;list().forEach(function(e){var r=a[e.getAttribute("data-id")];if(!r||e.classList.contains("edo"))return;var q=e.getBoundingClientRect(),x=r.left-q.left,y=r.top-q.top;if(Math.abs(x)+Math.abs(y)<2)return;
if(e.animate)e.animate([{transform:"translate("+x/k+"px,"+y/k+"px)"},{transform:"none"}],{duration:150,easing:"ease-out"});});}
function ring(b){if(!b){if(ov.parentNode)ov.parentNode.removeChild(ov);return;}var g=gridOf(b.p);if(g){g.appendChild(ov);put(ov,b);}}
function choose(b){if(sel){var o=el(sel);if(o)o.classList.remove("sel");}sel=b?b.id:null;if(b)el(b.id).classList.add("sel");ring(b);addIH(b);post({t:"sel",id:sel});}
// Handles in place: a selected story's right edge sets how many of its section's columns it spans; a
// card's picture edge sets how much of the card the picture takes.
var rz=null;
function addSH(k){Array.prototype.forEach.call(d.querySelectorAll(".edsh"),function(x){x.remove();});var h=d.createElement("i");h.className="edsh";h.title="Drag to widen";k.appendChild(h);}
function addIH(b){Array.prototype.forEach.call(d.querySelectorAll(".edih"),function(x){x.remove();});if(!b||b.k!=="card")return;var e=el(b.id),im=e&&e.querySelector("img.pic");if(!im)return;
var er=e.getBoundingClientRect(),ir=im.getBoundingClientRect(),z=zoomof(),side=ir.width<er.width*0.9,h=d.createElement("i");h.className="edih "+(side?"v":"h");
var left=ir.left-er.left,top=ir.top-er.top;h.style.left=(side?(ir.left+ir.width/2<er.left+er.width/2?left+ir.width:left)-4:left)/z+"px";h.style.top=(side?top:(ir.top+ir.height/2<er.top+er.height/2?top+ir.height:top)-4)/z+"px";
if(side)h.style.height=ir.height/z+"px";else h.style.width=ir.width/z+"px";h.title="Drag to size the picture";e.appendChild(h);}
d.addEventListener("pointerdown",function(v){var h=v.target.closest&&v.target.closest(".edsh,.edih");if(!h)return;v.stopPropagation();v.preventDefault();
var e=h.closest(".edb");if(h.classList.contains("edsh")){var k=h.closest(".pe"),pg=k.parentNode,n=getComputedStyle(pg).gridTemplateColumns.split(" ").length;rz={k:k,e:e,pg:pg,n:n,span:1};}
else{var im=e.querySelector("img.pic");rz={im:im,e:e,v:!h.classList.contains("h"),h:h,is:0};}try{h.setPointerCapture(v.pointerId);}catch(_){}},true);
d.addEventListener("pointermove",function(v){if(!rz)return;v.stopPropagation();
if(rz.k){var kr=rz.k.getBoundingClientRect(),cw=rz.pg.getBoundingClientRect().width/rz.n;rz.span=clampv(Math.round((v.clientX-kr.left)/cw),1,rz.n);rz.k.style.gridColumn=rz.span>=rz.n?"1/-1":"span "+rz.span;return;}
var er=rz.e.getBoundingClientRect(),ir=rz.im.getBoundingClientRect(),r=rz.v?Math.abs(v.clientX-(ir.left<er.left+4?er.left:er.right))/er.width:Math.abs(v.clientY-(ir.top<er.top+4?er.top:er.bottom))/er.height;
rz.is=[25,33,50,66].reduce(function(a,q){return Math.abs(q-r*100)<Math.abs(a-r*100)?q:a;},33);rz.h.setAttribute("data-is",rz.is+"%");},true);
d.addEventListener("pointerup",function(v){if(!rz)return;v.stopPropagation();var z=rz;rz=null;
if(z.k){post({t:"ssize",id:z.e.getAttribute("data-id"),key:z.k.getAttribute("data-key"),size:z.span>=z.n?"full":z.span>=3?"3":z.span===2?"2":""});return;}
if(z.is)post({t:"cis",id:z.e.getAttribute("data-id"),is:z.is});},true);
function grips(){var h=d.createElement("i");h.className="edm";h.textContent="Move";ov.appendChild(h);["nw","n","ne","e","se","s","sw","w"].forEach(function(k){var r=d.createElement("i");r.className="edr";r.setAttribute("data-d",k);ov.appendChild(r);});}
grips();
// What changed since the page was drawn: blocks move, and a block with something new shows a stand-in the
// editor sends, until Update editorial draws it for real. Pages come and go here too.
function stage(e,b){var q=e.firstElementChild;if(b.mini!=null){if(!e.classList.contains("pend")&&e._was==null)e._was=q.innerHTML;if(!e.classList.contains("pend")||e._mini!==b.mini){e._mini=b.mini;q.innerHTML=b.mini;}
e.classList.add("pend");e.classList.toggle("card",b.k==="card"||b.k==="pic");e.classList.toggle("txt",b.k==="text");window.edfit(e);}
else if(e.classList.contains("pend")&&e._was!=null){q.innerHTML=e._was;e._was=null;e._mini=null;e.classList.remove("pend","card","txt");window.edfit(e);}}
function sync(s){var plain=ps.filter(function(x){return pno(x)!=null;}),i;
plain.forEach(function(x){if(pno(x)>=s.pages){ps.splice(ps.indexOf(x),1);x.parentNode.removeChild(x);}});
for(i=0;i<s.pages;i++)if(!gridOf(i)){var t=ps.filter(function(x){return pno(x)!=null;}),o=t[t.length-1],n=o.cloneNode(true),g=n.querySelector(".edg");g.innerHTML="";n.classList.remove("cur","act");
n.querySelector(".edp").setAttribute("data-p",i);ps.splice(ps.indexOf(o)+1,0,n);hold.appendChild(n);}
var want={};s.blocks.forEach(function(b){want[b.id]=b;});
all().forEach(function(b){if(!want[b.id]){var x=el(b.id);if(x)x.parentNode.removeChild(x);delete B[b.id];if(sel===b.id){sel=null;ring(null);}}});
s.blocks.forEach(function(b){var e=el(b.id);if(!e){e=d.createElement("div");e.className="edb pend";e.setAttribute("data-id",b.id);var q=d.createElement("div");q.className="edi";e.appendChild(q);}
var g=gridOf(b.p);if(g&&e.parentNode!==g)g.appendChild(e);B[b.id]=Object.assign(B[b.id]||{},b);put(e,B[b.id]);stage(e,b);});
if(s.ink)inkSync(s.ink);if(s.view)view=s.view;if(s.at!=null)goTo(s.at);else show(at);
Array.prototype.forEach.call(d.querySelectorAll(".edb:not(.pend)"),window.edfit);if(sel&&B[sel])ring(B[sel]);}
// A text box takes its words on the page itself.
function typeIn(id){var e=el(id),b=B[id];if(!e||!b||e.querySelector(".edta"))return;var t=d.createElement("textarea");t.className="edta";t.value=b.text||"";t.setAttribute("aria-label","Text");
e.firstElementChild.style.display="none";e.appendChild(t);t.focus();t.addEventListener("blur",function(){var v=t.value;t.parentNode.removeChild(t);e.firstElementChild.style.display="";b.text=v;post({t:"text",id:id,text:v});});
t.addEventListener("keydown",function(v){v.stopPropagation();if(v.key==="Escape")t.blur();});}
function rect(k){var s=dr.snap[k];return {p:s.p,x:s.x,y:s.y,w:s.w,h:s.h};}
function unmove(){Object.keys(dr.snap).forEach(function(k){if(B[k])Object.assign(B[k],rect(k));});}
function swapTo(t){var a=rect(dr.b.id),z=rect(t.id);Object.assign(t,a);Object.assign(dr.b,z);}
// Move along: each block between the two takes the next one's space, as in a list.
function shiftTo(t){var a=dr.snap[dr.b.id].p,z=dr.snap[t.id].p,ids=Object.keys(dr.snap).filter(function(k){return dr.snap[k].p===a||dr.snap[k].p===z;}).sort(function(u,w){var p=dr.snap[u],q=dr.snap[w];return p.p-q.p||p.y-q.y||p.x-q.x;}),
spots=ids.map(rect),to=ids.indexOf(t.id);ids.splice(ids.indexOf(dr.b.id),1);ids.splice(to,0,dr.b.id);ids.forEach(function(k,i){Object.assign(B[k],spots[i]);});}
function under(p,c,r){var s=dr.snap,hitb=null;Object.keys(s).forEach(function(k){if(k!==dr.b.id&&s[k].p===p&&c>=s[k].x&&c<s[k].x+s[k].w&&r>=s[k].y&&r<s[k].y+s[k].h)hitb=B[k];});return hitb;}
function storyEnd(z,v){if(z.to){var a=z.k,b=z.to;a.classList.remove("drag");b.classList.remove("to");if(!z.on)return;
if(mode==="swap"){var n=d.createElement("i");a.parentNode.insertBefore(n,a);b.parentNode.insertBefore(a,b);n.parentNode.insertBefore(b,n);n.parentNode.removeChild(n);}else b.parentNode.insertBefore(a,b);
post({t:"sorder",id:z.b.id,key:a.getAttribute("data-key"),to:b.getAttribute("data-key"),mode:mode});return;}
z.k.classList.remove("drag");if(!z.on)return;var g=grid(v.clientX,v.clientY),c=cell(g,v.clientX,v.clientY),o=d.elementFromPoint(v.clientX,v.clientY),e=o&&o.closest&&o.closest(".edb");
if(e===z.e)return;z.k.parentNode.removeChild(z.k);post({t:"spull",id:z.b.id,key:z.k.getAttribute("data-key"),p:+g.parentNode.getAttribute("data-p"),c:Math.floor(c.c),r:Math.floor(c.r),on:e?e.getAttribute("data-id"):""});}
d.addEventListener("click",function(v){v.preventDefault();},true);
// Two fingers pinch; one finger slides the page around when zoomed in (held still a moment, it picks a block up instead).
function tps(){return Object.keys(tp).map(function(k){return tp[k];});}
function gap2(){var q=tps();return Math.hypot(q[0].x-q[1].x,q[0].y-q[1].y)||1;}
function mid(){var q=tps();return {x:(q[0].x+q[1].x)/2,y:(q[0].y+q[1].y)/2};}
function drop0(){clearTimeout(holdT);if(dr&&dr.e)dr.e.classList.remove("edo");dr=null;down=null;sw=null;Array.prototype.forEach.call(d.querySelectorAll(".edhold"),function(x){x.classList.remove("edhold");});}
d.addEventListener("pointerdown",function(v){if(v.pointerType!=="touch")return;tp[v.pointerId]={x:v.clientX,y:v.clientY,x0:v.clientX,y0:v.clientY,t:Date.now()};
if(tps().length===2){drop0();pan=null;var m0=mid();pz={d:gap2(),uz:uz,x:m0.x,y:m0.y};v.stopPropagation();v.preventDefault();}},true);
d.addEventListener("pointermove",function(v){var q=tp[v.pointerId];if(!q)return;q.x=v.clientX;q.y=v.clientY;
if(pz){v.stopPropagation();v.preventDefault();if(tps().length<2)return;var m1=mid();setUz(pz.uz*gap2()/pz.d,m1.x,m1.y);scrollPx(pz.x-m1.x,pz.y-m1.y);pz.x=m1.x;pz.y=m1.y;return;}
if(uz>1&&tps().length===1){if(!pan){if(dr&&(dr.held||dr.on||dr.rs))return;if(Math.abs(q.x-q.x0)+Math.abs(q.y-q.y0)<=10||Date.now()-q.t>HOLD&&dr)return;drop0();pan={x:q.x,y:q.y};}
v.stopPropagation();v.preventDefault();scrollPx(pan.x-q.x,pan.y-q.y);pan.x=q.x;pan.y=q.y;}},true);
function tup(v){if(!tp[v.pointerId])return;delete tp[v.pointerId];if(pz||pan){v.stopPropagation();if(!tps().length){pz=null;pan=null;}else if(pz&&tps().length<2){pz=null;pan=null;}}}
d.addEventListener("pointerup",tup,true);d.addEventListener("pointercancel",tup,true);
var uzT=0;addEventListener("scroll",function(){if(uz<=1)return;clearTimeout(uzT);uzT=setTimeout(function(){var W=Rt.scrollWidth-Rt.clientWidth,H=Rt.scrollHeight-Rt.clientHeight;post({t:"uz",v:uz,sx:W>0?Rt.scrollLeft/W:0,sy:H>0?Rt.scrollTop/H:0});},150);});
addEventListener("wheel",function(v){if(!v.ctrlKey)return;v.preventDefault();setUz(uz*Math.exp(-v.deltaY*0.01),v.clientX,v.clientY);},{passive:false});
d.addEventListener("pointerdown",function(v){if(v.pointerType==="mouse"&&v.button!==0){down=null;return;}if(v.target.closest(".edta"))return;down={t:v.target,x:v.clientX,y:v.clientY};var pg=v.target.closest(".page");if(pg)act(pg);
if(view==="all"){sw=null;return;}
var tch=v.pointerType==="touch";sw=tch?{x:v.clientX,y:v.clientY,t:Date.now()}:null;
var hd=v.target.closest(".edr"),mv=v.target.closest(".edm"),e=hd||mv?el(sel):v.target.closest(".edb"),snap={};
all().forEach(function(b){snap[b.id]={p:b.p,x:b.x,y:b.y,w:b.w,h:b.h};});
if(!e){if(!v.target.closest(".edg"))return;choose(null);var g0=v.target.closest(".edg"),c0=cell(g0,v.clientX,v.clientY);
dr={draw:true,g:g0,c0:clampv(Math.floor(c0.c),0,C-1),r0:clampv(Math.floor(c0.r),0,R-1),x:0,y:0,w:1,h:1,on:false,sx:v.clientX,sy:v.clientY,snap:snap};Rt.setPointerCapture(v.pointerId);v.preventDefault();return;}
var b=B[e.getAttribute("data-id")];if(!b)return;v.preventDefault();if(sel!==b.id)choose(b);var k=!hd&&!mv&&v.target.closest(".pe[data-key]"),g=e.parentNode,c=cell(g,v.clientX,v.clientY);
if(k)dr={st:true,k:k,e:e,b:b,on:false,sx:v.clientX,sy:v.clientY,to:null,snap:snap};
else dr={b:b,e:e,rs:hd?hd.getAttribute("data-d"):"",g:g,ox:c.c-b.x,oy:c.r-b.y,x:b.x,y:b.y,w:b.w,h:b.h,on:false,sx:v.clientX,sy:v.clientY,snap:snap,key:"",over:[]};
try{Rt.setPointerCapture(v.pointerId);}catch(_){}
// On a touch screen a block or a new space is picked up by holding it a moment; a quick touch selects, a swipe turns the page.
if(tch&&dr&&!dr.rs&&!(mv&&dr.b)){dr.tch=true;clearTimeout(holdT);var me0=dr;holdT=setTimeout(function(){if(dr===me0&&!dr.on){dr.held=true;var he=dr.e||dr.k||dr.g;if(he)he.classList.add("edhold");try{navigator.vibrate&&navigator.vibrate(12);}catch(_){}}},HOLD);}});
d.addEventListener("pointermove",function(v){if(!dr)return;
if(dr.tch&&!dr.held&&!dr.on){if(Math.abs(v.clientX-dr.sx)+Math.abs(v.clientY-dr.sy)>10){clearTimeout(holdT);dr=null;}return;}
if(!dr.on){if(Math.abs(v.clientX-dr.sx)+Math.abs(v.clientY-dr.sy)<4)return;dr.on=true;if(dr.st){dr.k.classList.add("drag");fly.textContent=(dr.k.querySelector("h3")||dr.k).textContent;d.body.appendChild(fly);}else if(!dr.draw){dr.e.classList.add("edo");ring(null);}}
if(dr.st){fly.style.left=(v.clientX+10)/zoomof()+"px";fly.style.top=(v.clientY+10)/zoomof()+"px";var o=d.elementFromPoint(v.clientX,v.clientY),q=o&&o.closest&&o.closest(".pe[data-key]");if(q&&(q===dr.k||q.closest(".edb")!==dr.e))q=null;
if(dr.to&&dr.to!==q)dr.to.classList.remove("to");if(q)q.classList.add("to");dr.to=q;return;}
if(dr.draw){var c0=cell(dr.g,v.clientX,v.clientY),c=clampv(Math.floor(c0.c),0,C-1),r=clampv(Math.floor(c0.r),0,R-1);dr.x=Math.min(c,dr.c0);dr.y=Math.min(r,dr.r0);dr.w=Math.abs(c-dr.c0)+1;dr.h=Math.abs(r-dr.r0)+1;dr.g.appendChild(gh);put(gh,dr);return;}
if(dr.rs){var q2=cell(dr.g,v.clientX,v.clientY),s=dr.snap[dr.b.id],l=s.x,t=s.y,z=s.x+s.w,w=s.y+s.h,D=dr.rs;
if(D.indexOf("w")>=0)l=clampv(Math.round(q2.c),0,z-1);if(D.indexOf("e")>=0)z=clampv(Math.round(q2.c),l+1,C);if(D.indexOf("n")>=0)t=clampv(Math.round(q2.r),0,w-1);if(D.indexOf("s")>=0)w=clampv(Math.round(q2.r),t+1,R);
dr.x=l;dr.y=t;dr.w=z-l;dr.h=w-t;dr.g.appendChild(gh);put(gh,dr);return;}
var g=grid(v.clientX,v.clientY),p=+g.parentNode.getAttribute("data-p"),q3=cell(g,v.clientX,v.clientY),me=dr.b,T=under(p,q3.c,q3.r),nx=clampv(Math.round(q3.c-dr.ox),0,C-me.w),ny=clampv(Math.round(q3.r-dr.oy),0,R-me.h),key=T?"t"+T.id+mode:"c"+p+":"+nx+":"+ny;
if(key===dr.key)return;dr.key=key;flip(function(){unmove();dr.over=[];if(T){if(mode==="swap")swapTo(T);else shiftTo(T);}else{me.p=p;me.x=nx;me.y=ny;dr.over=settle(me);}all().forEach(place);});});
function zoomof(){return parseFloat(Rt.style.zoom)||1;}
var ctxT=0;d.addEventListener("contextmenu",function(v){var pg=v.target.closest&&v.target.closest(".page");if(!pg||v.target.closest(".edta")||v.shiftKey)return;v.preventDefault();ctxT=Date.now();clearTimeout(wait);var e=v.target.closest(".edb"),id=e&&e.getAttribute("data-id"),g=pg.querySelector(".edg"),c=g?cell(g,v.clientX,v.clientY):null;
post({t:"ctx",id:id||"",p:pno(pg),c:c?clampv(Math.floor(c.c),0,C-1):0,r:c?clampv(Math.floor(c.r),0,R-1):0,fx:v.clientX/innerWidth,fy:v.clientY/innerHeight});});
function tapped(t,v){if(Date.now()-ctxT<400)return;var pg=t.closest&&t.closest(".page");if(!pg)return;if(pg.classList.contains("add")){post({t:"addpage"});return;}
if(t.closest(".pf")){post({t:"foot"});return;}if(t.closest("header,.np")&&!t.closest(".edb")){post({t:"mast"});return;}
var now=Date.now(),twice=last&&last.p===pg&&now-last.at<340;last={p:pg,at:now};clearTimeout(wait);var e=t.closest(".edb"),id=e&&e.getAttribute("data-id"),b=id&&B[id];
if(twice){if(b&&b.k==="text"){typeIn(id);return;}if(view==="book"){view="focus";goTo(ps.indexOf(pg));}return;}
var k=t.closest(".pe[data-key]");if(k&&e){Array.prototype.forEach.call(d.querySelectorAll(".pe.sel"),function(x){x.classList.remove("sel");});k.classList.add("sel");addSH(k);post({t:"story",id:id,key:k.getAttribute("data-key")});var bt={t:"btap",id:id,p:pno(pg),fx:v.clientX/innerWidth,fy:v.clientY/innerHeight};wait=setTimeout(function(){post(bt);},280);return;}
var g=pg.querySelector(".edg");if(!g){post({t:"cover"});return;}if(b&&b.k!=="slot"){var bt={t:"btap",id:id,p:pno(pg),fx:v.clientX/innerWidth,fy:v.clientY/innerHeight};wait=setTimeout(function(){post(bt);},280);return;}
// A moment later, so a second tap can still make it a focus.
var c=cell(g,v.clientX,v.clientY),tap={t:"tap",p:pno(pg),c:clampv(Math.floor(c.c),0,C-1),r:clampv(Math.floor(c.r),0,R-1),id:b&&b.k==="slot"?id:"",fx:v.clientX/innerWidth,fy:v.clientY/innerHeight,z:zoomof()};
wait=setTimeout(function(){post(tap);},view==="book"?300:0);}
function end(v){if(view==="all"){var dn=down;down=null;if(dn&&Math.abs(v.clientX-dn.x)+Math.abs(v.clientY-dn.y)<9){var pq=dn.t.closest&&dn.t.closest(".page");if(pq){view="focus";goTo(ps.indexOf(pq));}}return;}var z=dr;dr=null;clearTimeout(holdT);if(fly.parentNode)fly.parentNode.removeChild(fly);if(gh.parentNode)gh.parentNode.removeChild(gh);
Array.prototype.forEach.call(d.querySelectorAll(".edhold"),function(x){x.classList.remove("edhold");});
var s0=sw;sw=null;if(s0&&uz<=1&&(!z||!z.on)){var sdx=v.clientX-s0.x,sdy=v.clientY-s0.y;if(Math.abs(sdx)>60&&Math.abs(sdx)>1.5*Math.abs(sdy)&&Date.now()-s0.t<800){down=null;if(z&&z.e)z.e.classList.remove("edo");show(at+(sdx<0?1:-1));return;}}
if(z&&z.st){storyEnd(z,v);if(!z.on&&down)tapped(down.t,v);down=null;return;}
if(z&&z.draw&&z.on){post({t:"tap",p:+z.g.parentNode.getAttribute("data-p"),rect:{x:z.x,y:z.y,w:z.w,h:z.h},fx:v.clientX/innerWidth,fy:v.clientY/innerHeight,z:zoomof()});down=null;return;}
if(down&&(!z||!z.on)&&Math.abs(v.clientX-down.x)+Math.abs(v.clientY-down.y)<9)tapped(down.t,v);down=null;if(!z||z.draw)return;z.e.classList.remove("edo");if(!z.on)return;
var b=z.b,over=z.over||[];if(z.rs){b.x=z.x;b.y=z.y;b.w=z.w;b.h=z.h;over=settle(b);}all().forEach(place);ring(sel&&B[sel]);
Array.prototype.forEach.call(d.querySelectorAll(".edb:not(.pend)"),window.edfit);post({t:"plan",blocks:geo(),over:over});post({t:"cut",list:cuts()});}
d.addEventListener("pointerup",end);d.addEventListener("pointercancel",end);
addEventListener("resize",function(){var c=sp.querySelector(".page.cur");goTo(Math.max(0,ps.indexOf(c)));});
addEventListener("keydown",function(e){if(e.target.closest&&e.target.closest(".edta"))return;if(view==="all"){var cu=d.querySelector(".page.act"),ci=Math.max(0,ps.indexOf(cu));if(e.key==="Enter"&&cu){view="focus";goTo(ci);return;}var dk=e.key==="ArrowRight"?1:e.key==="ArrowLeft"?-1:0;if(dk){var nx=ps[Math.max(0,Math.min(ps.length-1,ci+dk))];act(nx);nx.scrollIntoView({block:"nearest"});return;}}var nav=e.key==="PageDown"?1:e.key==="PageUp"?-1:sel?0:e.key==="ArrowRight"?1:e.key==="ArrowLeft"?-1:0;if(nav){show(at+nav);return;}
post({t:"key",k:e.key,ctrl:e.ctrlKey||e.metaKey,sh:e.shiftKey});if(sel&&/^Arrow|^Delete$|^Backspace$/.test(e.key))e.preventDefault();});
addEventListener("message",function(v){if(v.source!==parent||!v.data||!v.data.ed)return;var q=v.data;
if(q.sync)sync(q.sync);if(q.step)show(at+q.step);if(q.view){var was=ps.indexOf((rows()[at]||[]).filter(Boolean)[0]);view=q.view;goTo(q.go==null?Math.max(0,was):q.go);}
else if(q.go!=null)goTo(q.go);if(q.p!=null){var g=gridOf(q.p);if(g){goTo(ps.indexOf(g.closest(".page")));act(g.closest(".page"));}}
if(q.drop){var dx=q.drop.fx*innerWidth,dy=q.drop.fy*innerHeight,dg=grid(dx,dy);if(dg){var dc=cell(dg,dx,dy),dp=+dg.parentNode.getAttribute("data-p"),de=d.elementFromPoint(dx,dy),db=de&&de.closest&&de.closest(".edb");post({t:"dropat",p:dp,c:clampv(Math.floor(dc.c),0,C-1),r:clampv(Math.floor(dc.r),0,R-1),on:db?db.getAttribute("data-id"):""});}}
if(q.uz!=null){setUz(q.uz==="in"?uz*1.25:q.uz==="out"?uz/1.25:+q.uz||1);if(q.sx!=null&&uz>1){Rt.scrollLeft=q.sx*(Rt.scrollWidth-Rt.clientWidth);Rt.scrollTop=q.sy*(Rt.scrollHeight-Rt.clientHeight);}}
if(q.ink)inkSt=q.ink;if(q.mode)mode=q.mode;if(q.tool!=null){tool=q.tool;Array.prototype.forEach.call(d.querySelectorAll(".edg"),function(x){x.classList.toggle("tool",!!tool);});}
if(q.sel!==undefined&&(q.sel===null||B[q.sel]))choose(q.sel?B[q.sel]:null);if(q.edit)typeIn(q.edit);
if(q.settle&&B[q.settle]){var over=settle(B[q.settle]);all().forEach(place);post({t:"plan",blocks:geo(),over:over});}});
// What does not fit its spot as drawn: the stories of a section past its foot, or a card or text cut off,
// with the rows the spot would need to hold it all at the smallest type it is set in.
function cuts(){var out=[];Array.prototype.forEach.call(d.querySelectorAll(".edb.over[data-id]"),function(x){var r=x.getBoundingClientRect(),g=x.parentNode,gr=g.getBoundingClientRect(),
gap=parseFloat(getComputedStyle(g).rowGap)||0,u=(gr.height+gap)/24,z=x.getBoundingClientRect().height/(x.offsetHeight||1)||1,e=x.firstElementChild,need=Math.ceil((e.getBoundingClientRect().height+gap*z)/(u||1)-0.05);
var lost=Array.prototype.filter.call(x.querySelectorAll(".pe[data-key]"),function(p){return p.getBoundingClientRect().bottom>r.bottom+1;}).map(function(p){
var h=p.querySelector("h3,h4,b,a");return {key:p.getAttribute("data-key"),title:((h||p).textContent||"").replace(/\s+/g," ").trim().replace(/^[ZOPR] (Flash|Immediate|Priority|Routine) /i,"").slice(0,140)};});
out.push({id:x.getAttribute("data-id"),part:x.hasAttribute("data-part"),stories:lost,need:need});});return out;}
show(0);post({t:"ready",meta:m});post({t:"cut",list:cuts()});
})();"""


# On screen in the layout studio: the pages one under another on grey, scaled down to fit the frame.
PREVIEW_CSS = ("html{background:#6B7685;overflow:hidden}body{margin:0 auto;padding:0}"
               ".page{background:#fff;margin:8px auto;box-shadow:0 1px 8px rgba(0,0,0,.4)}.one .page:not(.cur){position:absolute;left:-99999px}")
PREVIEW_JS = r"""(function(){var d=document,B=d.body;if(!B.hasAttribute("data-preview"))return;
var ps=Array.prototype.slice.call(d.querySelectorAll(".page")),i=0,R=d.documentElement;if(!ps.length)return;B.classList.add("one");
function fit(){R.style.zoom=1;var p=ps[i];R.style.zoom=Math.min((innerWidth-16)/p.offsetWidth,(innerHeight-20)/p.offsetHeight);if(window.edrefit)window.edrefit();}
function show(k){i=Math.max(0,Math.min(ps.length-1,k));ps.forEach(function(p,j){p.classList.toggle("cur",j===i);});fit();
var e=ps[i].querySelector(".edp");parent.postMessage({ed:1,t:"page",i:i,n:ps.length,p:e?+e.getAttribute("data-p"):null,cover:!!ps[i].querySelector(".cover")},"*");}
addEventListener("resize",fit);
addEventListener("keydown",function(e){if(e.key==="ArrowRight"||e.key==="PageDown")show(i+1);if(e.key==="ArrowLeft"||e.key==="PageUp")show(i-1);});
addEventListener("message",function(v){if(v.source!==parent||!v.data||!v.data.ed)return;var m=v.data;if(m.step)show(i+m.step);if(m.at!=null)show(m.at);
if(m.go!=null){var g=d.querySelector('.edp[data-p="'+m.go+'"]');if(g)show(ps.indexOf(g.closest(".page")));}});
show(0);})();"""


# Read mode: the finished issue as an open book, the cover alone, then pages side by side, the back cover last.
READ_CSS = ("html,body{height:100%}html{background:#2B2F36}body{width:auto;padding:0;overflow:hidden}.page{margin:0;box-shadow:none;flex:none;background:#fff}"
            ".spr{display:none;position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);flex-direction:row}.spr.on{display:flex}"
            ".spr .page+.page{box-shadow:inset 12px 0 16px -12px rgba(0,0,0,.35)}.pv{visibility:hidden}"
            "#rb{position:fixed;left:0;right:0;bottom:0;height:44px;display:flex;align-items:center;justify-content:center;gap:14px;color:#fff;font:13px system-ui,sans-serif;z-index:9}"
            "#rb button{all:unset;cursor:pointer;width:34px;height:30px;text-align:center;font-size:20px;border-radius:6px;background:#454B55}#rb button:disabled{opacity:.3;cursor:default}")
READ_JS = r"""(function(){var d=document,B=d.body,ps=Array.prototype.slice.call(d.querySelectorAll(".page")),sp=[],i=0;if(!ps.length)return;
var w=ps[0].offsetWidth,h=ps[0].offsetHeight;function row(a){var s=d.createElement("div");s.className="spr";a.forEach(function(p){if(p)s.appendChild(p);else{var v=d.createElement("div");v.className="page pv";s.appendChild(v);}});B.appendChild(s);sp.push(s);}
row([null,ps[0]]);for(var n=1;n<ps.length;n+=2)row([ps[n],ps[n+1]||null]);
var b=d.createElement("div");b.id="rb";b.innerHTML="<button aria-label=Back>\u2039</button><span></span><button aria-label=Next>\u203a</button>";B.appendChild(b);
var bs=b.querySelectorAll("button"),t=b.querySelector("span");
function fit(){var z=Math.min((innerWidth-24)/(2*w),(innerHeight-60)/h);sp.forEach(function(s){s.style.zoom=z;s.style.top=((innerHeight-44)/2/z)+"px";s.style.left=(innerWidth/2/z)+"px";});if(window.edrefit)window.edrefit();}
function go(k){i=Math.max(0,Math.min(sp.length-1,k));sp.forEach(function(s,j){s.classList.toggle("on",j===i);});
var a=i?2*i:1,z=Math.min(a+1,ps.length);t.textContent=i?"Pages "+a+(z>a?" and "+z:""):"Cover";bs[0].disabled=!i;bs[1].disabled=i===sp.length-1;}
bs[0].onclick=function(){go(i-1);};bs[1].onclick=function(){go(i+1);};
addEventListener("keydown",function(e){if(e.key==="ArrowRight"||e.key==="PageDown"||e.key===" ")go(i+1);if(e.key==="ArrowLeft"||e.key==="PageUp")go(i-1);if(e.key==="Home")go(0);if(e.key==="End")go(sp.length-1);});
addEventListener("resize",fit);fit();go(0);})();"""


def short_link_text(u):
    """An address as printed under a link, so a paper copy can still be followed: host and path, cut short."""
    t = re.sub(r"^https?://(www\.)?", "", u or "")
    return t if len(t) <= 64 else t[:61] + "..."


# Maps in the PDF are drawn here from the outlines the CIP map already keeps (data/geo), so a brief
# never calls a tile server. Without the outlines (not fetched yet, or a strict cap) there is no map.
GEO_MEM = {}
SITE_COLORS = ("#1D5FA8", "#2E7D5B", "#7A4FB0", "#0E7C86", "#A3466B", "#5B7090")
CONUS_BOX = (-125.0, 24.0, -66.5, 49.5)


def geo_shapes(name):
    if name not in GEO_MEM:
        GEO_MEM[name] = json.loads(geo_layer(name))
    return GEO_MEM[name]


def fit_box(pts, pad=6.0, min_w=40.0, aspect=0.55):
    """(lon0, lat0, lon1, lat1) around the points, padded, at least min_w degrees wide, and shaped to
    the map's height over width (in degrees, before the cosine squeeze)."""
    lons, lats = [p[1] for p in pts], [p[0] for p in pts]
    lon0, lon1, lat0, lat1 = min(lons) - pad, max(lons) + pad, min(lats) - pad, max(lats) + pad
    w = max(min_w, lon1 - lon0)
    k = math.cos(math.radians(max(-60.0, min(60.0, (lat0 + lat1) / 2))))
    h = max(lat1 - lat0, w * k * aspect)
    w = max(w, h / aspect / k)
    cx, cy = (lon0 + lon1) / 2, max(-60 + h / 2, min(78 - h / 2, (lat0 + lat1) / 2))
    return (max(-180.0, cx - w / 2), cy - h / 2, min(180.0, cx + w / 2), cy + h / 2)


# Names on the PDF maps. Water is named from this list: (name, size, widest map it shows on in degrees
# of longitude, [(lat, lon), ...]). An ocean is named once, at the first of its points the map shows;
# small seas and straits only once the map is close enough in for them to read.
WATERS = [
    ("Pacific Ocean", 10, 400, [(15, -140), (0, 170), (-25, -120), (30, 160), (33, -122), (8, -95)]),
    ("Atlantic Ocean", 10, 400, [(30, -45), (-15, -20), (50, -30), (32, -72), (45, -12)]),
    ("Indian Ocean", 10, 400, [(-15, 80), (-30, 70), (-5, 65)]),
    ("Arctic Ocean", 10, 400, [(77, -150), (77, 80)]),
    ("Mediterranean Sea", 7.5, 200, [(34.3, 18)]), ("Black Sea", 7.5, 200, [(43.2, 34.5)]),
    ("Caspian Sea", 6.5, 120, [(42, 50.8)]), ("Red Sea", 7, 200, [(20.5, 38.4)]),
    ("Persian Gulf", 6.5, 120, [(27.2, 51.3)]), ("Gulf of Oman", 6, 70, [(24.6, 58.6)]),
    ("Arabian Sea", 7.5, 200, [(15, 63)]), ("Gulf of Aden", 6.5, 120, [(12.6, 48)]),
    ("Bay of Bengal", 7.5, 200, [(15, 88)]), ("Andaman Sea", 6.5, 120, [(11, 96.5)]),
    ("South China Sea", 7.5, 200, [(13, 114)]), ("East China Sea", 7, 160, [(29, 125.5)]),
    ("Yellow Sea", 6.5, 120, [(35.5, 123.5)]), ("Sea of Japan", 7, 160, [(40, 134.5)]),
    ("Philippine Sea", 7.5, 200, [(20, 131)]), ("Sea of Okhotsk", 7, 200, [(53, 148)]),
    ("Bering Sea", 7, 200, [(58, -177)]), ("Gulf of Alaska", 7, 200, [(56.5, -145)]),
    ("Java Sea", 6.5, 120, [(-5, 111)]), ("Celebes Sea", 6, 90, [(3.5, 122)]), ("Banda Sea", 6, 90, [(-6, 127)]),
    ("Arafura Sea", 6.5, 120, [(-9.5, 135)]), ("Coral Sea", 7.5, 200, [(-17, 155)]), ("Tasman Sea", 7.5, 200, [(-38, 160)]),
    ("Gulf of Thailand", 6, 90, [(9.5, 102)]), ("Gulf of Tonkin", 5.5, 60, [(20, 108)]),
    ("Baltic Sea", 7, 160, [(56.3, 19)]), ("North Sea", 7, 160, [(56, 3)]), ("Norwegian Sea", 7, 200, [(68, 3)]),
    ("Barents Sea", 7, 200, [(73, 40)]), ("Gulf of Bothnia", 5.5, 60, [(62, 20)]), ("Gulf of Finland", 5, 40, [(59.8, 25.5)]),
    ("Adriatic Sea", 6, 90, [(43, 15.5)]), ("Aegean Sea", 6, 90, [(38.7, 25)]), ("Ionian Sea", 6, 90, [(37.5, 18.5)]),
    ("Tyrrhenian Sea", 6, 90, [(40, 12)]), ("Bay of Biscay", 6, 90, [(45.5, -4.5)]), ("English Channel", 5, 40, [(50, -2)]),
    ("Sea of Azov", 5.5, 60, [(46, 36.6)]), ("Gulf of Guinea", 7, 200, [(2, 3)]), ("Mozambique Channel", 6.5, 120, [(-18, 41)]),
    ("Gulf of Mexico", 7.5, 200, [(25, -90)]), ("Caribbean Sea", 7.5, 200, [(15, -75)]), ("Gulf of California", 5.5, 60, [(27.5, -111.2)]),
    ("Hudson Bay", 7, 200, [(60, -86)]), ("Labrador Sea", 7, 200, [(58, -55)]),
    ("Strait of Hormuz", 5, 45, [(26.2, 57.2)]), ("Bab-el-Mandeb", 5, 45, [(12.3, 43.6)]), ("Taiwan Strait", 5.5, 60, [(24, 119.5)]),
    ("Strait of Malacca", 5, 45, [(4.2, 99.6)]), ("Kerch Strait", 4.5, 25, [(45.2, 36.4)]), ("Strait of Gibraltar", 4.5, 25, [(35.9, -5.6)]),
]
# The straits and seas close encounters happen in that WATERS leaves out, named on the encounter maps.
WATERS_SEA_LANES = [
    ("Korea Strait", 5, 45, [(34.4, 129.1)]), ("Luzon Strait", 5.5, 60, [(20.6, 121.1)]), ("Miyako Strait", 4.5, 30, [(25.6, 126.6)]),
    ("Bohai Sea", 5.5, 60, [(38.8, 120.2)]), ("Sulu Sea", 6, 90, [(8.6, 120.2)]), ("Greenland Sea", 7, 200, [(75, -5)]),
    ("Kara Sea", 7, 200, [(75, 70)]), ("White Sea", 5.5, 60, [(65.8, 37.5)]), ("Chukchi Sea", 7, 200, [(69.5, -170)]),
    ("Beaufort Sea", 7, 200, [(72, -142)]), ("Irish Sea", 5.5, 60, [(53.8, -5.2)]), ("Skagerrak", 4.5, 30, [(57.8, 9.0)]),
    ("Levantine Sea", 6, 90, [(33.6, 31.0)]), ("Sea of Marmara", 4.5, 25, [(40.7, 28.2)]),
]
US_POSTAL = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO", "Connecticut": "CT",
    "Delaware": "DE", "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL",
    "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
    "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT",
    "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY"}


def label_spot(pts, w, h, m=6, every=False):
    """Where a name goes inside a shape (projected points): its centre when that is inside and on the
    map, else the middle of its widest stretch across that is. (x, y, width there) or None. every: every spot found,
    widest first ([] when none), for a name the first spot has no room for."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        c = x0 * y1 - x1 * y0
        a, cx, cy = a + c, cx + (x0 + x1) * c, cy + (y0 + y1) * c
    if abs(a) < 1e-6:
        return None
    cx, cy = cx / (3 * a), cy / (3 * a)
    alts = []
    ys = [p[1] for p in pts]
    top, bot = max(m, min(ys)), min(h - m, max(ys))
    if top >= bot:
        return None
    best = None
    for y in [min(bot, max(top, cy))] + [top + (bot - top) * f for f in (.5, .3, .7, .15, .85)]:
        xs = sorted(x0 + (y - y0) * (x1 - x0) / (y1 - y0) for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])
                    if (y0 <= y < y1) or (y1 <= y < y0))
        for i in range(0, len(xs) - 1, 2):
            l, r = max(m, xs[i]), min(w - m, xs[i + 1])
            if r - l <= 0:
                continue
            if l <= cx <= r and y == cy:
                if not every:
                    return cx, cy, min(cx - l, r - cx) * 2
                alts.append((cx, cy, min(cx - l, r - cx) * 2))
            alts.append(((l + r) / 2, y, r - l))
            if not best or r - l > best[2]:
                best = ((l + r) / 2, y, r - l)
    return sorted(alts, key=lambda a: -a[2]) if every else best


def map_labels(layers, box, xy, w, h, dots, view=None, min_size=0, waters=()):
    """Names beside the dots (the War Room's theaters), then country names (US state codes on a
    states map) and the seas, as SVG text, placed largest first and never over a dot or another name.
    dots: (x, y, radius, name or ""). view: (x0, y0, x1, y1), the part of the map its frame shows when it
    crops the map's edges; names are kept inside it. min_size: the least size a country or sea name is set at, in the
    map's own units (a map scaled down small keeps its names printable). waters: more seas and straits to name."""
    lon0, lat0, lon1, lat1 = box
    vx0, vy0, vx1, vy1 = view or (0, 0, w, h)
    taken = [(x - r, y - r, x + r, y + r) for x, y, r, _ in dots]
    out = []

    def place(x, y, text, size, cls, track=.06, em=.62):
        if cls != "tn":
            size = round(max(size, min_size), 2)
        tw, th = len(text) * size * (em + track), size * .8
        r = (x - tw / 2 - 1.5, y - th - 1, x + tw / 2 + 1.5, y + 1.5)
        if r[0] < vx0 + 1 or r[2] > vx1 - 1 or r[1] < vy0 + 1 or r[3] > vy1 - 1:
            return False
        if any(r[0] < q[2] and q[0] < r[2] and r[1] < q[3] and q[1] < r[3] for q in taken):
            return False
        taken.append(r)
        # Centred on the attribute itself: placed as centred, so every style that draws it (PROSE and graphics set no
        # text-anchor in theirs) and the issue's reader of the page see it where it was placed.
        out.append(f'<text x="{x:.0f}" y="{y:.0f}" class="{cls}" font-size="{size}" text-anchor="middle">{html.escape(text)}</text>')
        return True

    for x, y, r, name in dots:
        if name:
            tw = len(name) * 8 * .68
            # Beside the dot: right, left, below, above. A name with no room leaves the number alone.
            for dx, dy in ((r + 3 + tw / 2, 3), (-r - 3 - tw / 2, 3), (0, r + 9), (0, -r - 3)):
                if place(x + dx, y + dy, name, 8, "tn", 0, .68):
                    break
    names = []
    for n, L in enumerate(layers):
        sc = L["scale"]
        for name, extra, rings in L["features"]:
            if n and extra != "United States of America":
                continue
            text = US_POSTAL.get(name) if n else name
            if not text or (len(layers) > 1 and not n and name == "United States of America"):
                continue
            best = None
            for ring_ in rings:
                xs, ys = ring_[0::2], ring_[1::2]
                if max(xs) / sc < lon0 or min(xs) / sc > lon1 or max(ys) / sc < lat0 or min(ys) / sc > lat1:
                    continue
                pts = [xy(ring_[i + 1] / sc, ring_[i] / sc) for i in range(0, len(ring_), 2)]
                spot = label_spot(pts, w, h)
                if spot and (not best or spot[2] > best[2]):
                    best, best_pts = spot, pts
            if best and best[2] >= 8:
                names.append((best[2], best, text, n, best_pts))
    for span, (x, y, _), text, n, pts in sorted(names, key=lambda t: -t[0]):
        if n:
            place(x, y + 2.5, text, 6.5, "sn", 0)
        else:
            size = 8.5 if span > 140 else 7.5 if span > 70 else 6.5
            # Measured as the widest style draws it (PROSE and graphics: weight 800, .08em tracking), so a name
            # near the frame is never cut by it. With no room at its best spot (a coast along the frame's edge),
            # it tries the shape's other stretches.
            if not place(x, y + 3, text.upper(), size, "cn", track=.08, em=.74):
                for ax, ay, aw in label_spot(pts, w, h, every=True):
                    if aw >= 8 and place(ax, ay + 3, text.upper(), size, "cn", track=.08, em=.74):
                        break
    span = lon1 - lon0
    for name, size, widest, spots in list(WATERS) + list(waters):
        if span > widest or (size >= 10 and span < 25):
            continue
        for lat, lon in spots:
            if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
                x, y = xy(lat, lon)
                if place(x, y + size * .35, name, size, "wn", .08):
                    break
    return out


def map_svg(box, dots, states=False, ring=None, w=600, squares=(), heat=(), fills=None, overlay=None, view=None, min_name=0, waters=()):
    """An SVG map of box (lon0, lat0, lon1, lat1): land and borders, US states when asked, the reader's
    area as a ring of radius km, heat: (lat, lon, radius px, colour) as glows fading out from the middle,
    squares: (lat, lon, colour) drawn under the dots, and dots:
    (lat, lon, radius px, colour, label or "", and optionally a name written beside it). fills: a country's
    name to a colour to shade it, or None to leave it as land."""
    try:
        layers = [geo_shapes("countries")]
    except Exception as e:
        log(f"brief map: no outlines ({e})")
        return ""
    if states:
        try:
            layers.append(geo_shapes("states"))
        except Exception as e:
            log(f"brief map: no state lines ({e})")   # the map is drawn without them
    lon0, lat0, lon1, lat1 = box
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    sx = w / ((lon1 - lon0) * kx)
    h = round((lat1 - lat0) * sx)
    xy = lambda lat, lon: ((lon - lon0) * kx * sx, (lat1 - lat) * sx)
    paths = []
    for n, L in enumerate(layers):
        sc, out = L["scale"], []
        for fname, _, rings in L["features"]:
            fc = fills(fname) if fills and not n else None
            # A country is its own path, named in data-c, so a map on screen can pick it out (maps.js).
            mine = [] if not n else None
            for ring_ in rings:
                xs, ys = ring_[0::2], ring_[1::2]
                if max(xs) / sc < lon0 or min(xs) / sc > lon1 or max(ys) / sc < lat0 or min(ys) / sc > lat1:
                    continue
                pts, last = [], None
                for i in range(0, len(ring_), 2):
                    x, y = xy(ring_[i + 1] / sc, ring_[i] / sc)
                    # Held at the frame's edge: a country reaching far off it (Russia) stays a small path.
                    pt = (round(min(w, max(0, x))), round(min(h, max(0, y))))
                    if pt != last:
                        pts.append(f"{pt[0]},{pt[1]}")
                        last = pt
                if len(pts) >= 3:
                    (mine if mine is not None else out).append("M" + " ".join(pts) + "Z")
            if mine:
                style = f' style="fill:{fc};fill-opacity:.45"' if fc else ""
                paths.append(f'<path d="{"".join(mine)}" class="ld" data-c="{html.escape(fname, quote=True)}"{style}/>')
        if out:
            paths.append(f'<path d="{"".join(out)}" class="st"/>')
    if overlay:
        # Areas drawn over the land and under the names and marks (a front line's ground, for one).
        paths.append(overlay(xy))
    marks, grads = [], {}
    for lat, lon, r, col in heat:
        if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
            x, y = xy(lat, lon)
            g = grads.setdefault(col, f"h{len(grads)}")
            marks.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" fill="url(#{g})" class="ht"/>')
    defs = "".join(f'<radialGradient id="{g}"><stop offset="0" stop-color="{c}" stop-opacity=".85"/>'
                   f'<stop offset=".45" stop-color="{c}" stop-opacity=".4"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>'
                   for c, g in grads.items())
    if ring and ring[0] is not None:
        x, y = xy(ring[0], ring[1])
        r = (ring[2] or 300) / 111.0 * sx
        marks.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.0f}" class="ao"/>')
    for lat, lon, col in squares:
        if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
            x, y = xy(lat, lon)
            marks.append(f'<rect x="{x - 1.6:.0f}" y="{y - 1.6:.0f}" width="3.2" height="3.2" fill="{col}" class="sq"/>')
    shown = []
    for lat, lon, r, col, label, *name in dots:
        if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
            x, y = xy(lat, lon)
            shown.append((x, y, r, name[0] if name else ""))
            # A dot's own details (mark_data), after its name, for the card a tap opens.
            extra = name[1] if len(name) > 1 else ""
            marks.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" fill="{col}" class="dt"{extra}/>'
                         + (f'<text x="{x:.0f}" y="{y + 3:.0f}" class="dl">{html.escape(str(label))}</text>' if label else ""))
    names = map_labels(layers, box, xy, w, h, shown, view, min_name, waters)
    # data-box: the area in degrees, so a map on screen can open the same ground as a street map (maps.js).
    return (f'<svg class=map viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMid meet" role="img" data-box="{lon0:g},{lat0:g},{lon1:g},{lat1:g}">'
            f'{f"<defs>{defs}</defs>" if defs else ""}<rect width="{w}" height="{h}" class="sea"/>{"".join(paths)}{"".join(names)}{"".join(marks)}</svg>')


def doc_html(doc, preview=False, edit=False, read=False, zine=False):
    """The document as the HTML page that prints to PDF. preview: shown on screen instead, its pages
    set apart on grey and scaled to the window, the way the layout studio shows it. edit: with an
    editorial plan's blocks live, to drag and resize in editorial mode. read: as an open book."""
    from piquet.profiles import board_block, prof_block, rep_block, rep_get, rep_part_chunks, spread_left  # imported when called: defined later
    e_ = html.escape
    ref, lay = doc.get("ref"), doc.get("layout") or doc_layout()
    zine = zine and not (preview or edit or read)
    if zine and not lay.get("back"):
        lay = dict(lay, back="end")          # a zine folds to a booklet: it always has a back cover
    _, pw, ph, fs, (mt, ms, mb) = PDF_PAGES[lay["page"]]
    printed = bool(lay.get("print"))
    filled = printed or lay["page"] == "letter"
    if printed:
        # Wide enough at the side for a binder's holes and a printer's unprintable edge.
        fs, mt, ms, mb = 10.5, 14, 19, 13
    paged = bool(lay.get("paged"))
    tones = {} if doc.get("kind") == "controls" else lay.get("tones") or {}
    tone = lambda k: f" data-tone={tones[k]}" if k in tones else ""
    logo = ""
    fav = clean_fav(lay.get("fav"))
    fav_src = ""
    if fav["cover"] == "mark" or fav["end"]:
        try:
            with open(os.path.join(ROOT, "web", "favicon-ink.svg"), "rb") as f:
                fav_src = "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode("ascii")
        except OSError:
            pass
    # An article's last paragraph ends on the favicon, when picked.
    end_mark = f"<img class=fend src='{fav_src}' alt=''>" if fav["end"] == "articles" and fav_src else ""
    ended = [False]   # the end mark already set on the last plan page
    paras = lambda e: "".join(f"<p>{e_(x)}{end_mark if i == len(e['paras']) - 1 else ''}</p>" for i, x in enumerate(e["paras"]))
    try:
        if lay.get("logo") != "none":
            with open(logo_file(lay.get("logo")), "rb") as f:
                logo = "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        pass
    # The app's mark (the P) wherever a document shows the logo: each page's corner, the nameplate, the front and
    # back covers. The full logo stays in the watermark, and where Issue, Covers picks Wordmark for the cover's mark.
    # A layout set to no logo shows neither.
    mark = ""
    if logo:
        try:
            with open(os.path.join(ROOT, "web", "favicon-ink.svg"), "rb") as f:
                mark = "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode("ascii")
        except OSError:
            mark = logo

    def badge(lv):
        return f'<span class="pb" style="background:{LEVEL_COLOR.get(lv, "#5B7090")}">{e_(PROSIGN.get(lv, "R"))} {e_(lv.title())}</span>' if lv else ""

    def hv(e):
        return '<span class="pb hv">Heavy coverage</span>' if e.get("heavy") else ""

    def a(text, u):
        if printed and u:
            # Paper cannot be tapped, so the address is there to type.
            return f'<a href="{e_(u, quote=True)}">{e_(text)}</a> <span class=pu>{e_(re.sub(r"^https?://(www[.])?", "", tidy_url(u)))}</span>'
        return f'<a href="{e_(u, quote=True)}">{e_(text)}</a>' if u else e_(text)

    def nt(e):
        return f"<p class=edn><b>{e_(e.get('note_by') or NOTE_PLAIN)}</b>{e_(e['note'])}</p>" if e.get("note") else ""

    def art_head(e, img=True):
        """A written article's top: its picture, headline as its link, byline and date."""
        by = " · ".join(filter(None, [f"By {e['byline']}" if e["byline"] else "", when_text(e["ts"]) if e["ts"] else ""]))
        return (f"<div class=art>" + (f"<img class=pic src='{e['img']}' alt=''>" if img and e.get("img") else "")
                + f"<h3>{a(e['name'], e['url'])}</h3>" + (f"<p class=by>{e_(by)}</p>" if by else ""))

    exact = bool(doc.get("exact_times"))      # a handoff: each posting's date and time, never "hours old"

    def age(ts):
        if not ts:
            return ""
        if exact:
            return f'<span class="age at">{e_(when_text(ts))}</span>'
        h = ((ref or time.time()) - ts) / 3600
        cls = "fresh" if h < 6 else "day" if h < 24 else "old"
        return f'<span class="age {cls}">{e_(age_text(ts, ref))}</span>'

    def ages(e):
        """The linked report's age, and the latest report's when it is much fresher."""
        late = e.get("latest")
        if exact:
            return (f"<span class=mt>Posted {e_(when_text(e['posted']))}</span>" if e.get("posted") else "") + (
                f" <span class=mt>· latest {e_(when_text(late))}</span>" if late and e.get("posted") and late - e["posted"] >= 3 * 3600 else "")
        return age(e["posted"]) + (f" <span class=mt>latest {e_(age_text(late, ref).replace(' old', ''))}</span>"
                                   if late and e["posted"] and late - e["posted"] >= 3 * 3600 else "")

    def when(ts, label=""):
        return (f"<b>{e_(label)}</b> " if label else "") + ((f"{e_(when_text(ts))}" + ("" if exact else f" {age(ts)}")) if ts else "time unknown")

    def figs_html(e, n=6, cls="as"):
        """An event's figures, each linked to the report it was read from when known."""
        fl_ = (e.get("figlinks") or [])[:n]
        if fl_:
            return f"<p class={cls}>Figures: " + "; ".join(a(t, u) for t, u in fl_) + "</p>"
        return f"<p class={cls}>Figures: {e_('; '.join(e['figures'][:n]))}</p>" if e.get("figures") else ""

    def url_line(u):
        return f'<span class=u>{e_(short_link_text(u))}</span>' if u else ""

    def refs_html(x):
        # Each lead's text is its link, so its address is not printed under it.
        out = []
        for q in x.get("refs") or []:
            if q.get("see") and q["see"].get("n") is None:
                # The event it points to has no number in this issue: its headline and link instead.
                q = dict(q, see=None)
            if q.get("see") and paged:
                # Paged, an event is printed once: elsewhere only its number points to it.
                out.append(f"<li><b>{e_(q['label'])}:</b> {a('see no. ' + str(q['see'].get('n', '?')), q.get('url'))}</li>")
            elif q.get("see"):
                out.append(f"<li><b>{e_(q['label'])}:</b> see no. {q['see'].get('n', '?')} {age(q['ts'])} "
                           f"<span class=mt>{a(q['text'], q.get('url'))}</span></li>")
            else:
                by = " · ".join(filter(None, [e_(q.get("source") or ""), when(q.get("ts")) if q.get("ts") else ""]))
                out.append(f"<li><b>{e_(q['label'])}:</b> {a(q['text'], q.get('url'))}"
                           + (f" <span class=mt>{by}</span>" if by else "") + "</li>")
        return f"<ul class=refs>{''.join(out)}</ul>" if out else ""

    def article(e):
        """An event in the article columns: number, precedence, headline as its link, age and place,
        then every outlet reporting it, and for the top few a line of what happened."""
        outs = e.get("outlets") or [e["source"]]
        who = ", ".join(outs[:4]) + (f" +{len(outs) - 4}" if len(outs) > 4 else "")
        sub = f"<h4>{e_(e['sub'])}</h4>" if e.get("sub") else ""
        return (f"<div class='it ar'{tl([e])} style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>{sub}"
                f"{pic(e)}<p class=ah><span class=n>{e['n']}</span>{badge(e['level'])}{hv(e)} {fl(e)}{a(e['headline'], e['url'])}</p>"
                f"<p class=am>{ages(e)} {e_(e['meta'][0])} · <b>{len(outs)} report{'s' if len(outs) != 1 else ''}:</b> {e_(who)}</p>"
                + (f"<p class=as>{e_(clip(e['summary'], 180))}</p>" if e.get("summary") else "") + nt(e) + "</div>")

    def fl(e):
        return f"<img class=fl src='{e['flag']}' alt=''>" if e.get("flag") else ""

    def pic(e):
        return f"<img class=pic src='{e['img']}' alt=''>" if e.get("img") else ""

    def tl(es):
        """How many entries a block holds, and the events in it that the tear line takes up when a
        sized section cuts the block."""
        ids = " ".join(e_(x["id"]) for x in es if x.get("tl") and x.get("id"))
        return f" data-k={len(es)}" + (f' data-tl="{ids}"' if ids else "")

    def entry(e, cls="it"):
        if paged and e["kind"] == "event":
            return article(e)
        if e.get("article"):
            # In a flowing section each paragraph is its own entry, so a long article carries over a page.
            ps = [f"<p>{e_(x)}{end_mark if i == len(e['paras']) - 1 else ''}</p>" for i, x in enumerate(e["paras"])]
            if cls != "it":
                return f"<div class={cls}>{art_head(e)}{''.join(ps)}</div>{nt(e)}</div>"
            return (f"<div class=it>{art_head(e)}{''.join(ps[:1])}</div></div>"
                    + "".join(f"<div class='it art ap'>{x}</div>" for x in ps[1:]) + (f"<div class=it>{nt(e)}</div>" if e.get("note") else ""))
        sub = f"<h4>{e_(e['sub'])}</h4>" if e.get("sub") else ""
        if e["kind"] == "event" and e["style"] == "headline":
            body = (f"<div class='ev hl' style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>{pic(e)}<p><span class=n>{e['n']}</span>{badge(e['level'])}{hv(e)} {a(e['headline'], e['url'])} {ages(e)}"
                    f" <span class=mt>{e_(e['source'])} · {e_(when_text(e['posted']))} · {e_(e['meta'][0])}</span></p></div>")
        elif e["kind"] == "event":
            tm = [when(e["posted"], "Posted")]
            if e.get("first") and abs(e["first"] - e["posted"]) > 300:
                tm.append(when(e["first"], "First") + (f" {e_(e['first_by'])}" if e.get("first_by") else ""))
            if e.get("latest") and e["latest"] - max(e["posted"], e.get("first") or 0) > 300:
                tm.append(when(e["latest"], "Latest"))
            also = "".join(f"<li>{a(x['source'], x['url'])} <span class=mt>{e_(when_text(x['ts']))}</span> {age(x['ts'])}</li>" for x in e["also"])
            body = (f"<div class=ev style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>{pic(e)}<h3><span class=n>{e['n']}</span>{fl(e)}{a(e['headline'], e['url'])}</h3>"
                    f"<p class=meta>{badge(e['level'])}{hv(e)} {e_(' · '.join(e['meta']))}</p>"
                    f"<p class=tm>{' · '.join(tm)}</p>"
                    + (f"<p>{e_(e['summary'])}</p>" if e["summary"] else "")
                    + (figs_html(e, 6, "fig") if e["figures"] else "")
                    + (f"<p class=rd>{a('Read at ' + e['source'], e['url'])}</p>" if e["url"] else "")
                    + (f"<ul class=also><li class=lh>Also reporting</li>{also}</ul>" if also else "") + "</div>")
        else:
            body = ("<div class=ev>" + (f"<h3>{''.join(f'<img class=fl src={x!r} alt=>' for x in e.get('flags') or [])}"
                                        f"{a(e['name'], e['url'])} {badge(e['level'])}{hv(e)}</h3>" if e["name"] else "")
                    + (f"<p class=tm>{when(e['when'][1], e['when'][0])}</p>" if e.get("when") and e["when"][1] else "")
                    + (parts_html(e) or "".join(f"<p class=meta>{e_(x)}</p>" for x in e["lines"])) + refs_html(e)
                    + (f"<p class=rd>{url_line(e['url'])}</p>" if e["url"] and not e["name"] else "") + "</div>")
        return f"<div class={cls}{tl([e]) if cls == 'it' else ''}>{sub}{body}{nt(e)}</div>"

    def parts_html(e):
        """A theater's lines in the same order and colours in every card: activity with its trend, what
        outlets report, the front, then each tracker's tally as a tile per figure."""
        out = []
        for x in e.get("parts") or []:
            tag = f" <span class='tr {e_(x['trend'])}'>{e_(x['tag'])}</span>" if x.get("tag") else ""
            tiles = "".join(f"<span class=tc><b>{e_(v)}</b>{f'<i>{e_(dv)}</i>' if dv else ''}<small>{e_(k)}</small></span>"
                            for k, v, dv in x.get("rows") or [])
            out.append(f"<div class='ln {x['k']}'><span class=lb>{e_(x['label'])}</span><div>{e_(x['text'])}{tag}"
                       + (f"<div class=tk>{tiles}</div>" if tiles else "") + "</div></div>")
        return f"<div class=lns>{''.join(out)}</div>" if out else ""

    def clip(t, n):
        return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"

    def card(e):
        """An event as one cell of a column row: number, precedence, headline as its link, age and
        place, what happened when the detail has it, and the other outlets' links."""
        also = " · ".join(a(x["source"], x["url"]) for x in e["also"])
        return (f"<div class=cc style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>{pic(e)}<p class=ah><span class=n>{e['n']}</span>{badge(e['level'])}{hv(e)} {fl(e)}{a(e['headline'], e['url'])}</p>"
                f"<p class=am>{ages(e)} {e_(' · '.join(e['meta']))}</p>"
                + (f"<p class=as>{e_(clip(e['summary'], 190))}</p>" if e.get("summary") else "")
                + (figs_html(e, 3, "am") if e.get("figures") else "")
                + (f"<p class=al>Also: {also}</p>" if also else "") + nt(e) + "</div>")

    def stat_card(e):
        """A theater, group or the like as a card, laid out as an event's is: flags and name where the
        headline goes, its time where the age goes, its figures where the summary goes, its leads below."""
        if e.get("article"):
            return f"<div class=cc>{art_head(e)}{paras(e)}</div>{nt(e)}</div>"
        flags = "".join(f"<img class=fl src='{x}' alt=''>" for x in e.get("flags") or [])
        name = a(e["name"], e["url"]) if e["name"] else url_line(e["url"])
        # A faith's day (its readings, its saint): one column, as long as its text runs, a page or more, never cut
        # short nor set in columns.
        long_ = ";column-count:1" if e.get("long") else ""
        return (f"<div class=cc style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}{long_}'><p class=ah>{badge(e['level'])}{hv(e)} {flags}{name}</p>"
                + (f"<p class=am>{when(e['when'][1], e['when'][0])}</p>" if e.get("when") and e["when"][1] else "")
                + (parts_html(e) or "".join(f"<p class=as>{e_(x)}</p>" for x in e["lines"])) + refs_html(e) + nt(e) + "</div>")

    def pack(items):
        """Each entry its own card, for the page to pack into columns: a card goes to the shortest
        column, and when the next in rank order is too tall for any, a later one that fits fills the gap."""
        return "".join(f"<div class='it pk'{tl([e])}>" + (card(e) if e["kind"] == "event" else stat_card(e)) + "</div>"
                       for e in items)

    def colrows(items, stats=False, ncols=None):
        """A section of more than 3 events in columns: a row at a time in rank order, each row
        kept whole on its page. A subheading (an OCONUS region) starts a new row and leads it.
        stats: theaters, groups and the like take cells in the rows too."""
        out, run, head_ = [], [], [""]
        # Paged layouts keep their compact article cells; the others carry a line of what happened.
        ev_cell = (lambda e: article(dict(e, sub=None))) if paged else card
        cell = lambda e: ev_cell(e) if e["kind"] == "event" else entry(e, "cc")

        k_ = ncols or cols

        def flush():
            for i in range(0, len(run), k_):
                h4 = f"<h4>{e_(head_[0])}</h4>" if head_[0] and i == 0 else ""
                out.append(f"<div class='it cr'{tl(run[i:i + k_])} style='grid-template-columns:repeat({k_},minmax(0,1fr))'>{h4}"
                           + "".join(cell(e) for e in run[i:i + k_]) + "</div>")
            run.clear()
            head_[0] = ""

        for e in items:
            if (e["kind"] != "event" and not stats) or e.get("sub"):
                flush()
            if e["kind"] != "event" and not stats:
                out.append(entry(e))
                continue
            if e.get("sub"):
                head_[0] = e["sub"]
            run.append(e)
        flush()
        return "".join(out)

    head = [f"<header>{f'<img class=lg src={chr(34)}{mark}{chr(34)} alt={chr(34)}{chr(34)}>' if mark else ''}"
            f"<div><b>{e_(doc['app'])}</b><small>{e_(doc.get('tag', TAGLINE).upper())}</small></div>"
            f"<div class=hr><b>{e_(doc['title'])}</b><small>{e_(doc['dtg'])}</small></div></header>",
            f"<p class=sub>{badge(doc['precedence'])} <span>Covers {e_(doc['window'])}</span></p>",
            f"<p class=built><span>Built {e_(doc['built'])}</span>" + ("" if exact else "<span>Age when built: "
            "<span class='age fresh'>under 6h</span> <span class='age day'>6 to 24h</span> <span class='age old'>over 24h</span></span>") + "</p>"]
    plan = doc.get("plan")
    used = plan["used"] if plan else ()
    if lay.get("cover") and doc.get("kind") != "controls":
        # The cover carries the name, title, time and period, so the front page opens on the age key.
        head = [] if exact else [f"<p class=built><span></span><span>Age when built: "
                                 f"<span class='age fresh'>under 6h</span> <span class='age day'>6 to 24h</span> <span class='age old'>over 24h</span></span></p>"]
    if printed:
        head = [f"<div class=np><p class=npe>{e_(doc['edition'])} Edition</p><h1>{e_(doc['paper'])}</h1>"
                f"<p class=npl><span>Vol. {doc['vol']}, No. {doc['no']}</span><span>{e_(doc['date'])}</span><span>{e_(doc['precedence'].title())}</span></p></div>",
                f"<p class=built><span>Covers {e_(doc['window'])}</span><span>Built {e_(doc['built'])}</span></p>"]
    if doc.get("stale"):
        head.append(f"<p class=stale><b>May be missing news:</b> {e_(doc['stale'])}. Do not read a quiet brief as all clear.</p>")
    if doc.get("kind") == "controls":
        head = [head[0], f"<p class=built>For <b>{e_(doc['window'])}</b>. Built {e_(doc['built'])}. "
                         f"Every tap is a request: it counts against the hourly limit all dossiers share.</p>"]
    elif doc["empty"]:
        head.append("<section class=bl>" + "".join(f"<p>{e_(x)}</p>" for x in doc["empty"] if x) + "</section>")
    else:
        # The bottom line at a glance: a tile per precedence in its colour, their share as one bar, the
        # figures in a row, then each fact under its own coloured label.
        lv = doc["levels"]
        tiles = "".join(f'<div style="--c:{LEVEL_COLOR[k]}"><b>{lv.get(k, 0):,}</b><span>{e_(k.title())}</span></div>' for k in LEVELS)
        bar = "".join(f'<i style="flex:{lv[k]};background:{LEVEL_COLOR[k]}"></i>' for k in LEVELS if lv.get(k))
        stats = "".join(f"<span><b>{e_(v)}</b> {e_(k)}</span>" for v, k in doc.get("stats") or [])
        facts = "".join(f'<div style="--c:{FACT_COLORS.get(k, "#5B6576")}"><span>{e_(k)}</span><p>{e_(v)}</p></div>'
                        for k, v in doc.get("facts") or [])
        big = f"<p class=sum>{e_(' '.join(doc['summary']))}</p>" if doc.get("summary") else ""
        head.append(f"<section class=bl><h2>Bottom line up front</h2>{big}<div class=lv>{tiles}</div>"
                    + (f"<div class=bar>{bar}</div>" if bar else "") + (f"<div class=st>{stats}</div>" if stats else "")
                    + (f"<div class=fx>{facts}</div>" if facts else "")
                    + "".join(f"<p class=warn>{e_(x)}</p>" for x in doc["warn"]) + "</section>")
    def maps(key, doc=doc):
        if key == "war" and doc.get("war_map"):
            pts = doc["war_map"]
            dots = [(t["lat"], t["lon"], 6 + min(10, math.sqrt(t["events"]) * 1.4), LEVEL_COLOR.get(t["level"], "#5B7090"), t["n"],
                     re.sub(r"\s*\(.*?\)", "", t.get("name") or "")) for t in pts]
            return map_svg(fit_box([(t["lat"], t["lon"]) for t in pts], pad=8, min_w=70), dots)
        if key == "cip" and doc.get("cip_map"):
            m = doc["cip_map"]
            pts = [(la, lo) for la, lo, _ in m.get("points") or []]
            us = sum(1 for la, lo in pts if CONUS_BOX[0] <= lo <= CONUS_BOX[2] and CONUS_BOX[1] <= la <= CONUS_BOX[3])
            box = CONUS_BOX if pts and us >= 0.6 * len(pts) else (-170.0, -56.0, 180.0, 76.0)
            dots = [(la, lo, 2.6, "#C8323A" if k == "i" else "#D2691E", "") for la, lo, k in m.get("points") or []]
            sq = [(la, lo, SITE_COLORS[k % len(SITE_COLORS)]) for la, lo, k in m.get("sites") or []]
            here = m.get("here") or [None, None]
            key_ = "".join(f" <i class=sk style='background:{SITE_COLORS[k % len(SITE_COLORS)]}'></i>{e_(n)} ({c:,})"
                           for k, (n, c) in enumerate(m.get("site_layers") or []))
            return (map_svg(box, dots, states=box == CONUS_BOX, ring=(here[0], here[1], m.get("radius")), squares=sq)
                    + "<p class=mk><i style='background:#C8323A'></i>Incident <i style='background:#D2691E'></i>Hazard"
                    + (" <i class=ak></i>Your area" if here[0] is not None else "")
                    + (f"<br><b>S2 mapped sites:</b>{key_}" if key_ else "") + "</p>")
        return ""

    def top_events(n):
        # A story in several sections is listed once.
        evs = sorted((e for s in doc["sections"] for e in s["items"] if e["kind"] == "event" and not e.get("alt")), key=lambda e: -e["rank"])
        seen = set()
        return [e for e in evs if not ((e.get("id") or e["headline"]) in seen or seen.add(e.get("id") or e["headline"]))][:n]

    def mark_img():
        return f'<img class="lg lgm" src="{mark}" alt="">' if mark else ""

    def light_logo():
        """The whole logo in its light colours, for the cover's dark panel (the ink mark was lost on it)."""
        if not mark:
            return ""
        try:
            with open(os.path.join(ROOT, "web", "logo.svg"), "rb") as f:
                return f'<img class="lg lgw" src="data:image/svg+xml;base64,{base64.b64encode(f.read()).decode("ascii")}" alt="Piquet">'
        except OSError:
            return mark_img()

    def toc(leads=False):
        """The contents: each section, linked to where it starts, with its lead headline when asked; a special
        edition and each spread after them."""
        rows = []
        for s_ in doc["sections"]:
            if s_["key"] not in DOC_SECTIONS:
                continue
            name = (lay.get('desk') if s_['key'] == 'desk' else '') or DOC_SECTIONS[s_['key']][0]
            lead = next((e["headline"] for e in s_["items"] if e.get("kind") == "event" and not e.get("alt")), "") if leads else ""
            rows.append(f"<li><a href='#toc-{s_['key']}'>{e_(name)}</a><i></i><b data-pg={s_['key']}></b>" + (f"<small>{e_(lead)}</small>" if lead else "") + "</li>")
        sp = rep_get(lay.get("special")) if lay.get("special") else None
        if sp:
            rows.append(f"<li><a href='#toc-special'>Special edition: {e_(sp['title'])}</a><i></i><b data-pg=special></b></li>")
        if doc.get("kind") != "controls":
            # Encyclopedia editions put in the editorial: each one line, to its first page.
            from piquet.encpages import enc_toc_rows  # imported when called: defined later
            for name, key in enc_toc_rows(lay.get("enc") or []):
                rows.append(f"<li><a href='#toc-enc-{e_(key)}'>PROSE: {e_(name)}</a><i></i><b data-pg=enc-{e_(key)}></b></li>")
        for x in (doc.get("plan") or {}).get("blocks") or []:
            if x["k"] == "card" and x["v"].get("from", -1) >= 0 and x["v"].get("ct") == "headline":
                h = (card_bits(x) or {}).get("h") if x.get("e") or x["v"].get("snap") else ""
                if h:
                    rows.append(f"<li><a href='#edp-{x['p']}'>Spread: {e_(h)}</a><i></i><b data-jump={x['p']}></b></li>")
        return "".join(rows)

    def toc_block(title="Contents", leads=False):
        t_ = toc(leads)
        return f"<div class=cxc><h5>{e_(title)}</h5><ol class=toc>{t_}</ol></div>" if t_ else ""

    def about_block():
        return f"<div class=cxa><h5>About</h5><p>{e_(lay['blurb'])}</p></div>" if lay.get("blurb") else ""

    def world():
        """The world map of where the brief's events are, its key and where the most are."""
        pts = doc.get("cover_map") or []
        heat = [(w["lat"], w["lon"], 9 + min(30, math.sqrt(w["heat"]) * 9), LEVEL_COLOR.get(w["level"], "#5B7090")) for w in pts]
        svg = map_svg((-170.0, -56.0, 180.0, 76.0), [], heat=heat) if heat else ""
        key = "".join(f" <i style='background:{LEVEL_COLOR[k]}'></i>{e_(k.title())}" for k in LEVELS)
        here = ", ".join(f"{w['name']} ({w['n']})" for w in [w for w in pts if w["n"]][:6])
        return (f"<h5>Where the brief's events are</h5>{svg}<p class=mk>Highest there:{key}"
                + (f"<br>Most: {e_(here)}" if here else "") + "</p>") if svg else ""

    def cover():
        """The front of a printed brief, in the style picked. Each takes the contents and the blurb when asked."""
        style = lay["cover"]
        mark_ = LEVEL_COLOR.get(doc["precedence"], "#5B7090")
        issue = f"Vol. {doc['vol']}, No. {doc['no']}"
        strip = (f"<div class=cxr><span>{e_(issue)}</span><span>{e_(doc['date'])}</span><span>{e_(doc['edition'])} edition</span></div>")
        evs = top_events(5)
        extras = ((toc_block() if lay.get("cover_toc") and style not in ("map", "contents", "report") else "")
                  + (about_block() if lay.get("cover_about") and style != "contents" else ""))
        # A special edition takes the place of the last story the cover lists.
        sp = rep_get(lay.get("special")) if lay.get("special") else None
        sp_line = f"Special edition inside: {sp['title']}" if sp else ""
        if sp and style not in ("magazine", "broadsheet", "map", "report"):
            extras = f"<p class='cxp cxsp'>{e_(sp_line)}</p>" + extras
        lead = doc.get("cover_lead") or (evs[0]["headline"] if evs else doc["title"].title())
        sect = lambda cls, body: f"<section class='sec onepage cover{cls}'{tone('cover')}>{body}</section>"
        if style == "magazine":
            pic_ = (f"<div class=cmi><img src='{doc['cover_img']}' alt=''></div>" if doc.get("cover_img")
                    else f"<div class=cmi>{light_logo()}</div>")
            if doc.get("cover_img") and doc.get("cover_credit"):
                pic_ += f"<p class=cxs style='text-align:right;margin:2px 0 0;font-size:7pt'>{e_(doc['cover_credit'])}</p>"
            # Led by its own picture (a faith magazine's saint), the cover lists the top stories from the first.
            k0 = 0 if doc.get("cover_lead") and not (evs and evs[0]["headline"] == doc["cover_lead"]) else 1
            lines = "".join(f"<li>{e_(e['headline'])}</li>" for e in evs[k0:k0 + (2 if sp else 3)]) + (f"<li class=cxsp>{e_(sp_line)}</li>" if sp else "")
            return sect(" bleed", f"<div class='cx cm' style='--ms:{ms}mm'>{strip}<div class=cxn>{e_(doc.get('name') or doc['app'].title())}</div>{pic_}"
                                  f"<div class=cmk>{e_(doc['title'])}</div><h1>{e_(lead)}</h1>"
                                  + (f"<p class=cmt style='margin:4px 0 8px;font-size:10.5pt;line-height:1.4'>{e_(doc['cover_text'])}</p>" if doc.get("cover_text") else "")
                                  + (f"<ul class=cml>{lines}</ul>" if lines else "") + extras + "</div>")
        if style == "contents":
            return sect("", f"<div class=cx><div class=cxn>{e_(doc.get('name') or doc['app'].title())}</div><p class=cxp style='text-align:center'>{e_(doc.get('tag', TAGLINE))}</p>"
                            f"{strip}{toc_block('In this issue')}{about_block()}<p class=cxs>{e_(doc['window'])}</p></div>")
        if style == "title":
            return sect("", f"<div class='cx ct'>{mark_img()}<div class=cxn>{e_(doc.get('name') or doc['app'].title())}</div><hr>"
                            f"<p class=cxp><b>{e_(doc['title'])}</b></p><p class=cxp>{e_(doc['date'])}</p>"
                            + (f"<p class=cxp>{e_(doc['for'])}</p>" if doc.get("for") else "") + extras + "</div>")
        if style == "broadsheet":
            more = "".join(f"<div><b>{e_(e['headline'])}</b><small>{e_(e['meta'][0])}</small>"
                           + (f"<p>{e_(clip(e['summary'], 240))}</p>" if e.get("summary") else "") + "</div>" for e in evs[1:4 if sp else 5])
            more += f"<div class=cxsp><b>{e_(sp_line)}</b><small>{e_(sp['kind'])}: {e_(sp['name'])}</small></div>" if sp else ""
            big = " ".join(doc.get("summary") or [])
            return sect("", f"<div class='cx cn'><p class=npe style='text-align:center;margin:0'>{e_(doc['edition'])} Edition</p>"
                            f"<div class=cxn>{e_(doc['paper'])}</div>{strip}<h1>{e_(lead)}</h1>"
                            + (f"<p class=lead>{e_(big)}</p>" if big else "") + (f"<div class=cnc>{more}</div>" if more else "")
                            + extras + "</div>")
        if style == "poster":
            return sect(" bleed", f"<div class='cx cp' style='--p:{mark_}'><div><div class=cxn>{e_(doc['app'])}</div><div class=cpb></div>"
                                  f"<p class=cxp>{e_(doc.get('tag', TAGLINE))}</p></div>{extras}<div><p class=cxp>{e_(doc['title'])} · {e_(doc['date'])}</p>"
                                  f"<h1>{e_(lead)}</h1></div></div>")
        info = [("Period", doc["window"]), ("Prepared", doc["built"]), ("For", doc.get("for")), ("Area", doc.get("ao")),
                ("Pages", "<span class=cvp></span>")]
        rows = "".join(f"<tr><th>{e_(k)}</th><td>{v if k == 'Pages' else e_(v)}</td></tr>" for k, v in info if v)
        war = next((s["items"] for s in doc["sections"] if s["key"] == "war"), [])
        top = "".join(f"<li style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>{badge(e['level'])} {fl(e)}{e_(e['headline'])}"
                      f"<small>{e_(e['meta'][0])}</small></li>" for e in evs[:2 if sp else 3]) + (
            f"<li class=cxsp style='--c:#7A1F1F'>{e_(sp_line)}<small>{e_(sp['kind'])}: {e_(sp['name'])} · {e_(sp['frame_text'])}</small></li>" if sp else "")
        trend = lambda t: next((x.get("tag") for x in t.get("parts") or [] if x.get("tag")), "")
        th = "".join(f"<span class=cvw style='--c:{LEVEL_COLOR.get(t['level'], '#5B7090')}'><b>{e_(t['name'])}</b>"
                     f"{f'<i>{e_(trend(t))}</i>' if trend(t) else ''}</span>" for t in war[:8])
        band = "<div class=cvb>Unclassified // Open source</div>"
        return sect("", f"<div class=cv style='--p:{mark_}'>{band}"
                        f"<div class=cvm>{mark_img()}"
                        f"<div class=cvn>{e_(doc['app'])}</div><div class=cvt>{e_(doc.get('tag', TAGLINE).upper())}</div></div>"
                        f"<div class=cvh><span class=cvk>{e_(PROSIGN.get(doc['precedence'], 'R'))} {e_(doc['precedence'])}</span>"
                        f"<b>{e_(doc['title'])}</b><span class=cvd>{e_(doc['dtg'])}</span></div>"
                        f"<table class=cvi>{rows}</table>" + (world() if style == "map" else "")
                        + (f"<h5>Top of the brief</h5><ol class=cvtop>{top}</ol>" if top else "")
                        + (f"<h5>Active theaters</h5><div class=cvth>{th}</div>" if th else "")
                        + (f"<h5>Contents</h5><ol class=toc>{toc()}</ol>" if toc() else "") + extras
                        + f"<p class=cvx>Compiled from open-source reporting. Check each report at its source before acting on it.</p>{band}</div>")

    def back():
        """The last page of a printed brief, in the style picked."""
        style = lay["back"]
        sect = lambda body: f"<section class='sec onepage cover back'{tone('back')}>{body}</section>"
        disclaimer = "<p class=cvx2>Compiled from open-source reporting. Check each report at its source before acting on it.</p>"
        if style == "colophon":
            stats = " · ".join(f"{v} {k}" for v, k in doc.get("stats") or [])
            return sect(f"<div class=cx style='justify-content:flex-end'><div class=cxn>{e_(doc.get('name') or doc['app'].title())}</div>"
                        + (f"<h5>Colophon</h5><p class=cxp>{e_(lay['blurb'])}</p>" if lay.get("blurb") else "") + "<h5>This issue</h5>"
                        f"<p class=cxp>Vol. {doc['vol']}, No. {doc['no']}, {e_(doc['edition'])} edition, {e_(doc['date'])}.<br>"
                        f"Covers {e_(doc['window'])}.<br>Built {e_(doc['built'])}." + (f"<br>{e_(stats)}." if stats else "")
                        + f"</p>{disclaimer}</div>")
        if style == "notes":
            return sect(f"<div class=cx><h5>Notes</h5><div class=bnt>{'<i></i>' * 28}</div></div>")
        if style == "map" and world():
            return sect(f"<div class=cx>{world()}{disclaimer}</div>")
        return sect(f"<div class='cx bk'>{mark_img()}</div>")          # the end mark: the P favicon alone

    def story(x):
        """An entry in an editorial block: as much of it as the block has room for, or as picked for it."""
        e = x["e"]
        if e.get("article"):
            return f"{art_head(e, x['img'])}{paras(e)}</div>{nt(e)}"
        if e["kind"] != "event":
            return (f"<h4>{e_(e['sub'])}</h4>" if e.get("sub") else "") + stat_card(e)
        area = x["w"] * x["h"]
        show = x["d"] or ("full" if area >= 70 else "summary" if area >= 18 else "headline")
        also = " · ".join(a(q["source"], q["url"]) for q in e["also"])
        return (f"<div class=sty style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>" + (f"<h4>{e_(e['sub'])}</h4>" if e.get("sub") else "")
                + (f"<img class=pic src='{e['img']}' alt=''>" if x["img"] and e.get("img") else "")
                + f"<h3><span class=n>{e['n']}</span>{badge(e['level'])}{hv(e)} {fl(e)}{a(e['headline'], e['url'])}</h3>"
                  f"<p class=meta>{ages(e)} {e_(' · '.join(e['meta']))}</p>"
                + (f"<p>{e_(e['gist'])}</p>" if show != "headline" and e.get("gist") else "")
                + (f"<p class=fig>Figures: {e_('; '.join(e['figs']))}</p>" if show == "full" and e.get("figs") else "")
                + (f"<p class=al>Also: {also}</p>" if show == "full" and also else "") + nt(e) + "</div>")

    def card_bits(x):
        """What a card can show: its story now, or as it was picked, under whatever the editor wrote over it."""
        v, e, q = x["v"], x["e"], x["v"].get("snap") or {}
        bits = {"h": q.get("h", ""), "t": q.get("t", ""), "u": q.get("u", ""), "by": q.get("by", ""), "lv": q.get("lv", ""), "m": q.get("m", ""), "img": ""}
        if e:
            whole = "\n\n".join(e.get("paras") or e.get("lines") or [])
            bits = {"h": e.get("headline") or e.get("name") or "", "t": (e.get("more") if v["len"] in ("long", "full") else e.get("gist")) or e.get("gist") or e.get("summary") or whole, "u": e.get("url") or "",
                    "by": e.get("byline") or e.get("source") or "", "lv": e.get("level") or "", "m": " · ".join(e.get("meta") or []), "img": e.get("img") or ""}
        # What the editor typed stands as typed; a story's own text is cut to the length picked.
        cut_ = {"none": "", "line": first_sentence(bits["t"], 140), "short": clip(bits["t"], 190), "long": clip(bits["t"], 520)}.get(v["len"], bits["t"]) if bits["t"] else ""
        return {**bits, "h": v["h"] or bits["h"], "t": v["t"] or cut_, "u": v["u"] or bits["u"], "img": v["src"] or bits["img"]}

    def lnk(t, u, look=""):
        """A story's link as the editor picked: underlined, a button, with a QR code beside it, or plain text."""
        if not u or look == "none":
            return e_(t)
        if look == "button":
            return f"<a class=cbtn href='{e_(u, quote=True)}'>{e_(t)}</a>"
        if look == "qr":
            return a(t, u) + f"<span class=cqr>{qr_svg(u, scale=2, border=1)}</span>"
        return a(t, u)

    def jump(c, back=False):
        """A teaser's line to its spread, or a spread's back to its teaser, linked, the page filled in once laid out."""
        return (f"<p class=jump><a href='#edp-{c}'>{'From' if back else 'Continued on'} page <b data-jump={c}></b></a></p>") if c is not None and c >= 0 else ""

    def card_html(x):
        out = card_html_(x)
        return out + jump(x["v"].get("cont")) + jump(x["v"].get("from"), True) if out else out

    def card_html_(x):
        """One card: a story, or part of one, in the type picked for it. An empty card shows nothing in print."""
        b_, ct, e = card_bits(x), x["v"]["ct"], x["e"]
        paras = "".join(f"<p>{e_(p_)}</p>" for p_ in re.split(r"\n\s*\n", b_["t"]) if p_.strip())
        v_ = x["v"]
        fp = f" style='object-position:{v_['fp']}'" if v_.get("fp") else ""
        pic_ = (f"<img class='pic{' ct' if v_['fit'] == 'contain' else ''}{' bd' if v_.get('bd') else ''}'{fp} src='{b_['img']}' alt=''>"
                + (f"<small class=pcr>{e_(v_['cr'])}</small>" if v_.get("cr") else "")) if b_["img"] else ""
        title = f"<h3>{badge(b_['lv'])} {lnk(b_['h'], b_['u'], v_.get('lk'))}</h3>" if b_["h"] else ""
        note = nt(e) if e else ""
        if ct == "headline":
            return f"<div class='cd cdh'>{title}</div>" if title else ""
        if ct == "text":
            return f"<div class='cd cdt'>{paras}{note}</div>" if paras or note else ""
        if ct == "image":
            return (f"<figure class=bpic>{pic_.replace('class=' + chr(39) + 'pic', 'class=' + chr(39) + 'pc')}"
                    + (f"<figcaption>{e_(x['v']['cap'])}</figcaption>" if x["v"]["cap"] else "") + "</figure>") if pic_ else ""
        if ct == "link":
            return (f"<div class='cd cdl'><b>{lnk(b_['h'] or 'Read more', b_['u'], v_.get('lk'))}</b><small>{e_(b_['by'])}</small><span>{e_(short_link_text(b_['u']))}</span></div>") if b_["u"] else ""
        if ct == "quote":
            line = first_sentence(b_["t"] or b_["h"])
            return f"<blockquote class=cdq><p>{e_(line)}</p><cite>{e_(b_['by'])}</cite></blockquote>" if line else ""
        if ct == "meta":
            return f"<div class='cd cdm'><span>{badge(b_['lv'])} {ages(e) if e and e.get('kind') == 'event' else ''}</span> <span>{e_(b_['m'])}</span></div>" if b_["m"] or b_["lv"] else ""
        if ct == "stats":
            if not e:
                return nums_html()
            if e["kind"] != "event":
                return f"<div class='cd cds'>{title}{parts_html(e) or paras}</div>"
            return f"<div class='cd cds'>{title}" + (f"<p class=fig>Figures: {e_('; '.join(e.get('figs') or e['figures']))}</p>" if e.get("figs") or e["figures"] else "") + f"<p class=meta>{e_(b_['m'])}</p></div>"
        return article_card(x, b_, pic_, paras, note)

    def article_card(x, b_, pic_, paras, note):
        """An article card, set as the editor picked: its picture's place and size, and the parts it keeps."""
        v, e = x["v"], x["e"]
        off, spot = set(v["off"]), v["ip"] or "top"
        pic_ = "" if spot == "none" else pic_
        head_ = "" if "head" in off else f"<h3>{'' if 'mark' in off else badge(b_['lv'])} {lnk(b_['h'], '' if 'link' in off else b_['u'], v.get('lk'))}</h3>" if b_["h"] else ""
        by = [x_ for x_, k in ((b_["by"], "by"), (b_["m"], "meta")) if x_ and k not in off]
        if len(by) == 2 and by[1].startswith(by[0]):
            by = by[1:]
        byl = f"<p class=by>{e_(' · '.join(by))}</p>" if by else ""
        figs = (e or {}).get("figs") or (e or {}).get("figures") or []
        stats = "" if "stats" in off or not e else parts_html(e) if e.get("kind") != "event" else f"<p class=fig>Figures: {e_('; '.join(figs))}</p>" if figs else ""
        text = ("" if "text" in off else paras) + stats + note
        if not (head_ or byl or text or pic_):
            return ""
        if not (v["ip"] or v["is"] or v["hf"]):
            return f"<div class='cd art'>{pic_}{head_}{byl}{text}</div>"
        body = f"<div class=cdb>{'' if v['hf'] else head_ + byl}{text}</div>"
        top = head_ + byl if v["hf"] else ""
        return f"<div class='cd art cdg' data-ip={spot} style='--is:{v['is'] or 33}'>{top}{pic_}{body}</div>" if pic_ else f"<div class='cd art'>{top}{body}</div>"

    def mast_html(x):
        """The nameplate: the logo, the publication's name, and the issue's line."""
        name = x["title"] or doc.get("name") or doc["app"].title()
        return (f"<div class=mst>{mark_img()}<div class=cxn>{e_(name)}</div><p class=mstt>{e_(doc.get('tag', TAGLINE))}</p>"
                f"<div class=cxr><span>Vol. {doc['vol']}, No. {doc['no']}</span><span>{e_(doc['date'])}</span><span>{e_(doc['edition'])} edition</span></div></div>")

    def info_html(x):
        """A piece of the cover or of a page's furniture, filled in from this issue."""
        v = x["v"]
        w, al = v["what"], (f" style='text-align:{v['al']}'" if v.get("al") else "")
        # A story set in more than one section is still one story.
        evs = list({(e.get("id") or e["headline"]): e for e in reversed(top_events(40))}.values())[::-1][:9]
        sp = rep_get(lay.get("special")) if lay.get("special") else None
        sp_line = f"Special edition inside: {sp['title']}" if sp else ""
        one = lambda cls, t: f"<div class='ci {cls}'{al}>{e_(t)}</div>" if t else ""
        if w == "name":
            return one("cin", x["title"] or doc.get("name") or doc["app"].title())
        if w == "tag":
            return one("cit", doc.get("tag", TAGLINE))
        if w == "kicker":
            return one("cik", doc["title"])
        if w == "date":
            return one("cid", doc["date"])
        if w == "window":
            return one("cid", doc["window"])
        if w == "strip":
            return (f"<div class='ci cxr'><span>Vol. {doc['vol']}, No. {doc['no']}</span><span>{e_(doc['date'])}</span>"
                    f"<span>{e_(doc['edition'])} edition</span></div>")
        if w == "dtg":
            return (f"<div class='ci cidtg' style='--p:{LEVEL_COLOR.get(doc['precedence'], '#5B7090')}'><span>{e_(PROSIGN.get(doc['precedence'], 'R'))} {e_(doc['precedence'])}</span>"
                    f"<b>{e_(doc['title'])}</b><span>{e_(doc['dtg'])}</span></div>")
        if w == "lead":
            return one("cil1", evs[0]["headline"] if evs else doc["title"].title())
        if w in ("lines", "stories"):
            pick = evs[(0 if v.get("lead") else 1):][:v["n"] - (1 if sp else 0)]
            if w == "lines":
                rows = "".join(f"<li style='--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}'>{e_(e['headline'])}</li>" for e in pick)
                rows += f"<li class=cxsp>{e_(sp_line)}</li>" if sp else ""
                return f"<ul class='ci cili'{al}>{rows}</ul>" if rows else ""
            rows = "".join(f"<div><b>{e_(e['headline'])}</b><small>{e_(e['meta'][0])}</small>"
                           + (f"<p>{e_(clip(e['summary'], 240))}</p>" if e.get("summary") else "") + "</div>" for e in pick)
            rows += f"<div class=cxsp><b>{e_(sp_line)}</b></div>" if sp else ""
            return f"<div class='ci cist'>{rows}</div>" if rows else ""
        if w == "summary":
            return one("cisum", " ".join(doc.get("summary") or []))
        if w == "pic":
            return f"<figure class='ci cipic'><img src='{doc['cover_img']}' alt=''></figure>" if doc.get("cover_img") else ""
        if w == "logo":
            return f"<div class='ci cilg'>{mark_img()}</div>" if mark else ""
        if w == "special":
            return one("cisp", sp_line)
        if w == "disclaimer":
            return one("cix", "Compiled from open-source reporting. Check each report at its source before acting on it.")
        if w == "table":
            info = [("Period", doc["window"]), ("Prepared", doc["built"]), ("For", doc.get("for")), ("Area", doc.get("ao"))]
            return "<table class='ci citb'>" + "".join(f"<tr><th>{e_(k)}</th><td>{e_(v_)}</td></tr>" for k, v_ in info if v_) + "</table>"
        return ""

    def track_html(x):
        """Tracker posts: what militaries, UKMTO, MARAD and loss counts put out themselves, not outlets' reports."""
        posts = [p for p in ((doc.get("outside_docs", {}).get(x["src"]) or {}) if x["src"] else doc).get("war_tracks") or [] if p["key"] not in x["v"].get("off", [])]
        rows = "".join(f"<div class='pe bare'><h3>{a(p['title'], p['url'])}</h3><p class=meta>{when(p['ts'], '')} {e_(p['name'])}{' (their claim)' if p['claims'] else ''}"
                       f"{' via ' + e_(p['via']) if p['via'] else ''} · {e_(p['theater'])}</p></div>" for p in posts[:40])
        # List view (the block's look) is one column, as a section block's is; otherwise columns by its width.
        n_ = 1 if (x.get("o") or {}).get("view") == "list" else max(1, min(3, x["w"] // 4))
        return f"<div class=pt><div class=sh><h2>{e_(x['title'] or 'Trackers')}</h2></div><div class=pg style='--k:{n_}'>{rows}</div></div>" if rows else ""

    def entry_view(e, o, text, lead=False, sec=""):
        """One entry of a section block, through the block's look: only the parts it keeps."""
        link_ = (lambda t, u: a(t, u)) if o["links"] else (lambda t, u: e_(t))
        key = item_key(e, sec)
        one = o["each"].get(key) or {}
        place = f" data-key=\"{e_(key, quote=True)}\"" + (f" data-size={one['size']}" if one.get("size") else "")
        wide = {"2": "grid-column:span min(2,var(--k))", "3": "grid-column:span min(3,var(--k))", "full": "grid-column:1/-1"}.get(one.get("size"), "")
        e = dict(e, img=one["pic"]) if one.get("pic") else dict(e, img="") if one.get("img") is False or (one.get("img") is None and not o.get("pics")) else e
        text = one.get("len") or text
        if one.get("ip"):
            place += f" data-ip={one['ip']}"
        if e.get("article"):
            return f"<div class='pe bare'{place} style='{wide}'>{art_head(e)}{paras(e)}</div>{nt(e)}</div>"
        sub = f"<h4>{e_(e['sub'])}</h4>" if e.get("sub") else ""
        lv = f"--c:{LEVEL_COLOR.get(e['level'], '#9AA6B6')}" if o["marks"] else "--c:transparent"
        pic_ = pic(e) if e.get("img") else ""
        if e["kind"] != "event":
            flags = "".join(f"<img class=fl src='{x}' alt=''>" for x in e.get("flags") or [] if str(x).startswith("data:") or str(x).startswith("/"))
            head_ = f"<h3>{badge(e['level']) if o['marks'] else ''} {flags}{link_(e['name'], e['url']) if e['name'] else ''}</h3>"
            when_ = f"<p class=meta>{when(e['when'][1], e['when'][0])}</p>" if o["meta"] and e.get("when") and e["when"][1] else ""
            body = (parts_html(e) if o["stats"] else "") or ("" if text == "none" else "".join(f"<p>{e_(x)}</p>" for x in e["lines"][:1 if text in ("short", "line") else None]))
            return f"<div class=pe{place} style='{lv};{wide}'>{sub}{head_}{when_}{body}{refs_html(e) if o['links'] else ''}{nt(e)}</div>"
        word = e.get("gist") or e.get("summary") or ""
        also = " · ".join(a(q["source"], q["url"]) for q in e["also"])
        return (f"<div class='pe{' lead' if lead else ''}'{place} style='{lv};{wide}'>{sub}{pic_}<h3>{(badge(e['level']) + hv(e) + ' ') if o['marks'] else ''}{fl(e)}{link_(e['headline'], e['url'])}</h3>"
                + (f"<p class=meta>{ages(e)} {e_(' · '.join(e['meta']))}</p>" if o["meta"] else "")
                + ("" if text == "none" or not word else f"<p>{e_(clip(word, 80) if text == 'line' else clip(word, 150) if text == 'short' else word)}</p>")
                + (f"<p class=fig>Figures: {e_('; '.join(e.get('figs') or e['figures']))}</p>" if o["stats"] and (e.get("figs") or e["figures"]) else "")
                + (f"<p class=al>Also: {also}</p>" if o["links"] and also else "") + jump(one.get("cont")) + nt(e) + "</div>")

    def part_html(x):
        """A whole section as one block: its heading, its map, its entries in the columns the block suits."""
        o, sec_ = dict(x["o"], pics=x["img"]), x["sec"]
        if not sec_ or not (x["es"] or o["cont"]):
            return ""
        text = o["text"] if o["text"] != "auto" else {"slim": "none", "half": "full", "analyst": "full"}.get(o["mode"], "short")
        n_ = o["cols"] or (1 if o["view"] == "list" else max(1, min(3 if pw >= 180 else 2, x["w"] // 4)))
        title, spot = x["title"] or sec_["title"], f" data-ip={o['ip']}" if o["ip"] else ""
        return (f"<div class=pt>" + (f"<div class=sh><h2>{e_(title)}</h2></div>" if o["head"] and not o["cont"] else "") + (maps(x["s"]) if o["map"] and not x["src"] and not o["cont"] else "")
                + f"<div class=pg{spot} style='--k:{n_}'" + (f" data-kmax={3 if pw >= 180 else 2}" if not o["cols"] and o["view"] != "list" else "") + f">{''.join(entry_view(e, o, text, i == 0 and (o['lead'] or bool(o['top'])), x['s']) for i, e in enumerate(x['es']))}</div></div>")

    def seal_html(x):
        """A sealed message: only its ciphertext, what the editor chose to say about it, and a code to scan."""
        v = x["v"]
        if not v.get("c"):
            return ""
        qr = ""
        if v["qr"]:
            try:
                qr = "<div class=sq>" + re.sub(r'width="\d+" height="\d+"', "", qr_svg(v["c"])) + "</div>"
            except Exception:
                pass
        return (f"<div class=seal><h3>{e_(x['title'] or 'Sealed')}</h3>" + (f"<p>{e_(v['hint'])}</p>" if v["hint"] else "")
                + (f"<p><b>Cipher:</b> {e_(SEAL_METHODS[v['m']][0])}</p>" if v["named"] else "") + f"<div class=cph>{e_(v['c'])}</div>{qr}"
                + (f"<p><b>Key:</b> {e_(v['key'])}</p>" if v["key"] else "") + "</div>")

    def sign_html():
        sg, ppl = lay.get("sign") or {}, doc.get("people") or {}
        cell = lambda t, r: (f"<div class=sgc><i></i><small>{e_(t)}</small><b>{e_(((ppl.get(r) or {}).get('alias') or (ppl.get(r) or {}).get('name')) or r)}</b>"
                             + (f"<span>{e_(ppl[r]['role'])}</span>" if r in ppl else "") + "</div>")
        cells = (cell("Prepared by", sg["by"]) if sg.get("by") else "") + (cell("Signed off by", sg["ok"]) if sg.get("ok") else "")
        return (f"<div class=sgn>{cells}</div>" + (f"<p class=sgnote>{e_(' · '.join(filter(None, [sg['on'], sg['note']])))}</p>" if sg["on"] or sg["note"] else "")) if cells else ""

    def aff_html():
        rows = "".join("<div class=sgc>" + (f"<img src='{x['logo']}' alt=''>" if x["logo"] else "<i></i>")
                       + f"<small>{e_(x['line'] or 'Affiliate')}</small><b>{e_(x['name'] or x['org'])}</b>" + (f"<span>{e_(x['org'])}</span>" if x["name"] and x["org"] else "") + "</div>"
                       for x in lay.get("affs") or [])
        return f"<div class=sgn>{rows}</div>" if rows else ""

    def who_html(x):
        """The people behind the issue: all of the roster, or those picked for this block."""
        ppl = doc.get("people") or {}
        rows = [ppl[i] for i in (x["v"].get("ids") or ppl) if i in ppl]
        cells = "".join("<div class=ppc>" + (f"<img src='{p['img']}' alt=''>" if p["img"] else "")
                        + f"<div><b>{e_(p['name'] or p['alias'])}</b><small>{e_(' · '.join(filter(None, [p['role'], p['alias'] if p['name'] else ''])))}</small>"
                        + (f"<p>{e_(p['bio'])}</p>" if p["bio"] else "") + "</div></div>" for p in rows)
        return (f"<div class=pt><div class=sh><h2>{e_(x['title'] or 'Contributors')}</h2></div><div class=pp style='--k:{2 if x['w'] >= 8 else 1}'>{cells}</div></div>") if cells else ""

    def nums_html():
        lv = doc.get("levels") or {}
        tiles = "".join(f'<div style="--c:{LEVEL_COLOR[k]}"><b>{lv.get(k, 0):,}</b><span>{e_(k.title())}</span></div>' for k in LEVELS)
        stats = "".join(f"<span><b>{e_(v)}</b> {e_(k)}</span>" for v, k in doc.get("stats") or [])
        return f"<div class=lv>{tiles}</div><div class=st>{stats}</div>"

    def plan_pages():
        """The plan's pages, each its grid of blocks. A block with nothing in it this brief is left blank
        (shown as empty in editorial mode); a page with nothing on it prints only in editorial mode."""
        titles = {s["key"]: s for s in doc["sections"]}
        pages = {}
        for x in plan["blocks"]:
            k, body = x["k"], ""
            if k == "ink":
                # Drawn over everything on its page; in editorial mode the frame draws it, live.
                svg = "" if edit else ink_layer(x["v"].get("s"))
                if svg:
                    pages.setdefault(x["p"], []).append(f"<div class=edink>{svg}</div>")
                continue
            if k == "head":
                body = "".join(head)
            elif k == "sec" and x["s"] in titles:
                s_ = titles[x["s"]]
                body = f"<div class=sh><h2>{e_(s_['title'])}</h2></div>"
            elif k == "map":
                body = maps(x["s"], (doc.get("outside_docs", {}).get(x["src"]) or {}) if x["src"] else doc)
            elif k == "card":
                body = card_html(x)
            elif k == "mast":
                body = mast_html(x)
            elif k == "info":
                body = info_html(x)
            elif k == "heat":
                body = world()
            elif k == "track":
                body = track_html(x)
            elif k == "vote":
                body = elex_block(x["v"], x["w"])
            elif k == "cal":
                body = cal_block(dict(x["v"], title=x["title"]))
            elif k == "dep":
                body = dep_block(dict(x["v"], title=x["title"]), x["w"])
            elif k == "com":
                body = com_block(x["v"], x["title"])
            elif k == "tmap":
                body = tmap_block(x["v"], x["title"])
            elif k == "gfx":
                from piquet.graphics import gfx_block  # imported when called: defined later
                body = gfx_block(x["v"], x["w"])
            elif k == "bal":
                from piquet.balance import bal_block  # imported when called: defined later
                body = bal_block(x["v"], x["title"])
            elif k == "board":
                body = board_block(x["v"], x["title"])
            elif k in ("rep", "prof"):
                rh, pieces = (rep_block if k == "rep" else prof_block)(x["v"], x["title"])
                body = (f"<div class='pt rpx'><div class=sh><h2>{e_(rh)}</h2></div><div class=pg style='--k:1'>"
                        + "".join(f"<div class=pe>{q}</div>" for q in pieces) + "</div></div>") if pieces else ""
            elif k == "text":
                who, st = x["v"].get("who"), x["v"].get("st")
                body = (f"<div class='edt{' plain' if st else ''}'" + (f" data-st={st}" if st else "") + f" style=\"{text_box_css(x['v'])}\">"
                        + (f"<h3>{e_(x['title'])}</h3>" if x["title"] else "") + f"<p>{e_(x['text'])}</p>"
                        + (f"<p class=by>{e_(note_label(x['v'], doc.get('people') or {}))}</p>" if who else "") + "</div>") if x["title"] or x["text"] else ""
            elif k in ("item", "art") and x["e"]:
                body = story(x)
            elif k == "part":
                body = part_html(x)
            elif k == "pic" and x["v"].get("src"):
                pv = x["v"]
                body = (f"<figure class=bpic><img class='{'ct' if pv['fit'] == 'contain' else ''}{' bd' if pv.get('bd') else ''}'"
                        + (f" style='object-position:{pv['fp']}'" if pv.get("fp") else "") + f" src='{pv['src']}' alt=''>"
                        + (f"<small class=pcr>{e_(pv['cr'])}</small>" if pv.get("cr") else "")
                        + (f"<figcaption>{e_(pv['cap'])}</figcaption>" if pv["cap"] else "") + "</figure>")
            elif k == "toc":
                body = toc_block(x["title"] or "Contents", x["v"].get("leads"))
            elif k == "rel":
                rows = "".join(f"<li>{a(q['title'] or q['source'], q['url'])}<small>{e_(q['source'])}{' · ' + when(q['ts'], '') if q.get('ts') else ''}</small></li>" for q in x.get("rel") or [])
                body = f"<div class=rel><h5>{e_(x['title'] or 'Related')}</h5><ol>{rows}</ol></div>" if rows else ""
            elif k == "nums":
                body = nums_html()
            elif k == "seal":
                body = seal_html(x)
            elif k == "sign":
                body = sign_html()
            elif k == "aff":
                body = aff_html()
            elif k == "who":
                body = who_html(x)
            if not body and not edit and x.get("keep"):
                # A rule told to keep its space when it finds nothing: the space stays, as drawn.
                pages.setdefault(x["p"], []).append(f"<div class=edb data-fixed data-g={x['x']},{x['y']},{x['w']},{x['h']}"
                                                    f" style='grid-column:{x['x'] + 1}/span {x['w']};grid-row:{x['y'] + 1}/span {x['h']}'><div class=edi></div></div>")
                continue
            if not body and not edit:
                # Its room is kept as a placeholder so Smart fill knows it is free, then it goes.
                pages.setdefault(x["p"], []).append(f"<div class='edb gone' data-g={x['x']},{x['y']},{x['w']},{x['h']}"
                                                    f" style='grid-column:{x['x'] + 1}/span {x['w']};grid-row:{x['y'] + 1}/span {x['h']}'></div>")
                continue
            t = x["tone"] or tones.get(x["s"], "")
            pages.setdefault(x["p"], []).append(
                f"<div class='edb{'' if body else ' empty'}' data-id=\"{e_(x['id'], quote=True)}\""
                + (f" data-toc={x['s']}" if x["s"] and body else "") + (f" data-z={x['z']}" if x["z"] else "") + (f" data-tone={t}" if t else "")
                + (f" data-part=\"{e_(x['title'] or (x['sec'] or {}).get('title') or '', quote=True)}\"" if k == "part" and body else "")
                # A report runs on after the pages, under its name, past what its block holds.
                + (f" data-part=\"{e_(rh, quote=True)}\" data-flow=\"rep:{x['v']['rid']}|{x['v']['part']}|{e_(x['id'], quote=True)}\"" if k == "rep" and body else "")
                + (f" data-part=\"{e_(rh, quote=True)}\" data-flow=\"prof:{e_(x['v']['owner'], quote=True)}|{x['v']['part']}|{e_(x['id'], quote=True)}\"" if k == "prof" and body else "")
                + (f" data-{'cont' if x['o']['cont'] else 'flow'}=\"{e_(x['src'] + '|' + x['s'], quote=True)}\"" if k == "part" and body else "")
                + (" data-nospill" if k == "part" and body and x["s"] in (plan.get("drop") or []) else "")
                # Heading off: a source's or a block's own heading goes (a section block leaves its out itself).
                + (" data-noh" if k != "part" and not x["o"].get("head", True) else "")
                + (" data-big" if k == "mast" or k == "card" and x["v"]["ct"] in ("headline", "quote") or k == "info" and x["v"]["what"] in ("name", "lead", "kicker", "tag", "date") else "")
                # A map fills its block by itself, so its words are never blown up to fill it.
                + (" data-flat" if k in ("vote", "cal", "dep", "board", "com", "tmap", "bal", "gfx") or k == "info" and x["v"]["what"] in ("pic", "logo") else "")
                + (f" data-fr={x['o']['frame']}" if x["o"]["frame"] else "") + (f" data-al={x['o']['align']}" if x["o"].get("align") else "") + (" data-fit" if x["o"]["fit"] else "")
                + f" data-g={x['x']},{x['y']},{x['w']},{x['h']}" + (" data-fixed" if x.get("fx") or x["r"] else "")
                + (" data-rule" if edit and k in ("part", "card") and (x["o"].get("rule") or {}).get("on") else "")
                + (f" data-fl={x['v']['fl']}" if k in ("head", "nums") and x["v"].get("fl") else "")
                + f" style='grid-column:{x['x'] + 1}/span {x['w']};grid-row:{x['y'] + 1}/span {x['h']}" + (f";transform:rotate({x['r']}deg)" if x["r"] else "")
                + f"'><div class=edi>{body or ('Pick what goes here' if k == 'slot' else (x.get('why') or 'Nothing from this source in this issue') if k == 'part' else x['why'] if k == 'card' and x.get('why') else 'No picture yet' if k == 'pic' or x['v'].get('ct') == 'image' else 'Empty')}</div></div>")
        # A page the editor made the cover or the back cover prints as one: no page foot, the back cover last.
        kind, fixed, dress, at = {}, set(), {}, 0
        for sh in plan.get("sheets") or []:
            for j in range(sh["n"]):
                kind[at + j] = sh["t"]
                if sh.get("fx"):
                    fixed.add(at + j)
                dress[at + j] = (f" data-bg={sh['bg']}" if sh.get("bg") else "") + (f" data-mg={sh['mg']}" if sh.get("mg") else "")
            at += sh["n"]
        cls = lambda i: " cover" if kind.get(i) == "cover" and i == 0 else " cover back" if kind.get(i) == "back" and i == plan["pages"] - 1 else ""
        out = [f"<section id=edp-{i} class='sec onepage edp{cls(i)}' data-p={i}{' data-fixed' if i in fixed else ''}{dress.get(i, '')}><div class=edg>{''.join(pages.get(i, []))}</div></section>"
               for i in range(plan["pages"]) if edit or any("edb gone" not in q for q in pages.get(i, []))]
        if fav["end"] == "issue" and fav_src and out and doc.get("kind") != "controls" and (not lay.get("back") or zine) and "cover back" not in out[-1][:120]:
            # The issue ends on the mark at the foot of its last page, not on a page of its own.
            out[-1] = out[-1][:-len("</section>")] + f"<p class=fendp><img src='{fav_src}' alt=''></p></section>"
            ended[0] = True
        return out

    def inside():
        txt = " · ".join(f"{e_(t)} ({n})" for t, n in doc.get("inside") or [])
        return f"<p class=ins><b>Inside:</b> {txt}</p>" if txt else ""

    cols = 2 if pw < 180 else 3
    sizes, views, alone = lay.get("sizes") or {}, lay.get("views") or {}, set(lay.get("alone") or [])
    # Which sections the page fits to a room of their own: each sized one, and each set on the same
    # page as the one above with those it shares. A shared page is split by the sizes set, the rest
    # evenly; a size of more than one page counts as one there.
    size_fr = {"quarter": (.25, 1), "half": (.5, 1), "full": (1, 1), "p2": (1, 2), "p3": (1, 3), "p4": (1, 4)}
    runs, joins = [], set(lay.get("joins") or [])
    # What the plan's blocks hold is on its pages, so only the rest runs on after them.
    # A dossier's brief never loses a story to its plan. A publication is its editor's, and holds only what was placed.
    solo = lay.get("solo") and plan
    # A section whose run-on pages the editor removed runs on no more.
    gone = set(doc.get("ghost") or []) | set((plan or {}).get("drop") or [])
    run_on = [] if solo else [s for s in (dict(s, items=[e for e in s["items"] if id(e) not in used]) for s in doc["sections"]) if s["items"] and s["key"] not in gone]
    head_on = "" if plan and (plan["head"] or solo) else "".join(head)
    for s in [] if paged else run_on:
        if runs and s["key"] in joins:
            runs[-1].append(s["key"])
        else:
            runs.append([s["key"]])
    slot_at = {}
    for gi, run in enumerate(runs):
        if len(run) > 1:
            fr = {k: size_fr[sizes[k]][0] for k in run if k in sizes}
            free, n_auto = 1 - sum(fr.values()), len(run) - len(fr)
            for k in run:
                w = fr.get(k) or (free / n_auto if free > .05 else .25)
                slot_at[k] = f" data-grp={gi} data-gw={w:.3f}" + (" data-gfirst" if k == run[0] else "")
        elif run[0] in sizes:
            slot_at[run[0]] = " data-frac={} data-pages={}".format(*size_fr[sizes[run[0]]])
    # A custom layout that opens with the front page carries the bottom line on it, so sizing the
    # front page sizes the page the brief opens with.
    front_first = not paged and head_on and run_on and run_on[0]["key"] == "front"
    H = [] if paged or front_first or not head_on else [f"<div class=blk>{head_on}</div>"]
    for s in run_on:
        sh = (f"<div class=sh><h2>{e_(s['title'])}</h2>" + (f"<p class=note>{e_(s['note'])}</p>" if s["note"] else "") + "</div>")
        body = "".join(entry(e) for e in s["items"])
        view = views.get(s["key"], "auto")
        # Every list of events is set in columns, the BLUF, your priorities and the top of the brief included,
        # unless the layout asks this section for a list. Asked for columns, a section's every entry takes a cell.
        ncols = (doc.get("cols") or {}).get(s["key"])
        grid = (colrows(s["items"], stats=True, ncols=ncols) if ncols else body if view == "list" else colrows(s["items"], stats=True) if view == "columns"
                else colrows(s["items"]) if sum(1 for e in s["items"] if e["kind"] == "event") >= 2 else body)
        if not paged:
            # A sized section: the page gives it that share and cuts what does not fit, saying how many.
            iso = " alone" if s["key"] in alone else ""
            sz = (slot_at[s["key"]] + " data-more=\"{n} more not shown"
                  + (" (Priority and higher are beyond the tear line)." if "tearline" in lay["sections"] and s["key"] != "tearline" else ".")
                  + "\"") if s["key"] in slot_at else ""
            if s["key"] == "tearline":
                # Every candidate, each in a wrapper the page unwraps when it keeps it: those no section
                # took, and the copies of events a sized section held, kept only where the page cut them.
                cand = "".join(f"<div class=tlp{' data-alt=' + chr(34) + e_(e['id']) + chr(34) if e.get('alt') else ''}>"
                               + (entry(e) if view == "list" else card(e)) + "</div>" for e in s["items"])
                H.append(f"<section class='sec tear{iso}{' slot' if sz else ''}'{sz} data-max={TEAR_MAX}"
                         + ("" if view == "list" else f" data-cols={cols}") + f">{sh}{cand}</section>")
            elif front_first and s is run_on[0]:
                H.append(f"<section class='sec{iso}{' slot' if sz else ''}'{sz}><div class='it blk'>{head_on}</div>"
                         f"<div class='it ih'><div class=sh><h2>Top of the brief</h2></div></div>{grid}</section>")
            elif view != "list" and not any(e.get("sub") for e in s["items"]) and (
                    view == "columns" or len(s["items"]) >= 2 and all(e["kind"] == "event" for e in s["items"])):
                # Cards packed into columns, so a short card never sits beside a tall one's blank space.
                H.append(f"<section class='sec pack{iso}{' slot' if sz else ''}'{sz} data-cols={cols}>{sh}{pack(s['items'])}</section>")
            else:
                H.append(f"<section class='sec{iso}{' slot' if sz else ''}'{sz}>{sh}{grid}</section>")
        elif s["key"] == "front":
            H.append(f"<section class='sec onepage'><div class=blk>{head_on}</div>{inside()}"
                     f"<div class=sh><h2>Top of the brief</h2></div>{grid}</section>")
        elif s["key"] in ("wire", "shows", "radio", "kev", "analysis"):
            # Short: they head the articles' page rather than taking a page of their own.
            H.append(f"<section class=sec>{sh}{body}</section>")
        elif s["key"] == "articles":
            H.append(f"<section class='sec cols' data-cols={cols} data-more=\"{{n}} more events not shown.\">{sh}{body}</section>")
        else:
            H.append(f"<section class='sec onepage'>{sh}{maps(s['key']) if not any(x['k'] == 'map' and x['s'] == s['key'] for x in (plan or {}).get('blocks', [])) else ''}{grid}</section>")
        H[-1] = H[-1].replace("<section", f"<section data-toc={s['key']}{tone(s['key'])}", 1)
    if paged and head_on and not any(s["key"] == "front" for s in run_on):
        H.insert(0, f"<section class='sec onepage'><div class=blk>{head_on}</div>{inside()}</section>")
    if plan:
        H[:0] = plan_pages() + ["<section class='sec' id=spill><div class=sh><h2>Continued</h2></div></section>"]
    sp = rep_get(lay.get("special")) if lay.get("special") and doc.get("kind") != "controls" else None
    if sp:
        # Special edition pages: the report after the cover (or the editor's cover page), as many pages as it needs.
        at = 1 if plan and (plan.get("sheets") or [{}])[0].get("t") == "cover" and not lay.get("cover") else 0
        # A feature written in the writer opens the same way; its article is all of its first part, not a remainder.
        own = sp.get("form") == "own"
        spread = sp.get("form") in ("spread", "own") and sp["parts"] and sp["parts"][0]["key"] == "lead"
        its = "".join(("" if spread and i == 0 and (own or not p.get("rest")) else f"<div class=it><h3>{e_(p['title'] if not (spread and i == 0) else 'More on the lead')}</h3></div>")
                      + "".join(f"<div class=it>{q}</div>" for q in rep_part_chunks(p, rest=spread and i == 0 and not own)) for i, p in enumerate(sp["parts"]))
        # A spread opens on a left-hand page with its lead; the rest faces it.
        H[at:at] = ([spread_left(sp)] if spread else []) + [
            f"<section class='sec spx{'' if spread else ' newpage'}'{'' if spread else ' data-toc=special'}><div class=sh><p class=spk>Special edition</p><h2>{e_(sp['title'])}</h2>"
            f"<p class=note>{e_(sp['kind'])}: {e_(sp['name'])} · {e_(sp['frame_text'])}</p></div>{its}</section>"]
    if lay.get("maps") and doc.get("kind") != "controls":
        # Maps: each its print as a page of its own, after the cover page (or the editor's cover) and the special edition.
        from piquet.mapstudio import map_page_html  # imported when called: defined later
        at = (1 if plan and (plan.get("sheets") or [{}])[0].get("t") == "cover" and not lay.get("cover") else 0) + (1 + (1 if sp and sp.get("form") in ("spread", "own") and sp["parts"] and sp["parts"][0]["key"] == "lead" else 0) if sp else 0)
        H[at:at] = [x for x in (map_page_html(m) for m in lay["maps"]) if x]
    if lay.get("graphics") and doc.get("kind") != "controls":
        # Graphics: each drawn on a page of its own, after the cover, the special edition and the maps.
        from piquet.graphics import gfx_page_html  # imported when called: defined later
        at = (1 if plan and (plan.get("sheets") or [{}])[0].get("t") == "cover" and not lay.get("cover") else 0) + (1 + (1 if sp and sp.get("form") in ("spread", "own") and sp["parts"] and sp["parts"][0]["key"] == "lead" else 0) if sp else 0) + len([m for m in lay.get("maps") or []])
        H[at:at] = [x for x in (gfx_page_html(g_) for g_ in lay["graphics"]) if x]
    if lay.get("enc") and doc.get("kind") != "controls":
        # Encyclopedia editions: each drawn page a page of its own, after the graphics.
        from piquet.encpages import enc_pub_html  # imported when called: defined later
        at = (1 if plan and (plan.get("sheets") or [{}])[0].get("t") == "cover" and not lay.get("cover") else 0) + (1 + (1 if sp and sp.get("form") in ("spread", "own") and sp["parts"] and sp["parts"][0]["key"] == "lead" else 0) if sp else 0) \
            + len(lay.get("maps") or []) + len(lay.get("graphics") or [])
        H[at:at] = [x for ref in lay["enc"] for x in enc_pub_html(ref)]
    if lay.get("cover") and doc.get("kind") != "controls":
        H.insert(0, cover())
    ctl = doc.get("controls")
    if ctl:
        # The commands: each one tappable cell in a grid that fills one page, its group named and colored
        # in the cell, its command printed under its name. The request topic's address is printed once,
        # so a paper copy can still send any command.
        intro = (f"<div class=sh><h2>Commands: {e_(ctl['dossier'])}</h2><p class=note>Tap a cell to send its command. "
                 f"Answers come back on this dossier only. Keep these private: anyone with them can ask for briefs on it.</p></div>")
        cells = [(g, label, cmd, u) for g, rows in ctl["groups"] for label, cmd, u in rows]
        ccols = max(3, min(8, int((pw - 2 * ms) // 23)))
        tint = {g: CTL_COLORS[i % len(CTL_COLORS)] for i, (g, _) in enumerate(ctl["groups"])}
        td = [f'<td style="--g:{tint[g]}"><a href="{e_(u, quote=True)}"><small>{e_(g)}</small>'
              f'<b>{e_(label)}</b><code>{e_(cmd)}</code></a></td>' for g, label, cmd, u in cells]
        td += ["<td class=em></td>"] * (-len(td) % ccols)
        grid = "".join(f"<tr>{''.join(td[i:i + ccols])}</tr>" for i in range(0, len(td), ccols))
        # A brief's commands start a page of their own; the control page opens with them.
        H.append(f"<section class='sec ctl{'' if doc.get('kind') == 'controls' else ' newpage'}'>{intro}<div class=it><table class=cg>{grid}</table>"
                 f"<p class=ca>Or send a command as a message to <b>{e_(ctl['address'])}</b></p></div></section>")
    subs = doc.get("subscribe") or []
    if subs:
        # The dossiers on offer: a QR code to scan with another phone, a link that subscribes the ntfy
        # app on this one, and the topic in fours to type (ntfy will not take a pasted one).
        cards = []
        for x in subs:
            qr = re.sub(r'width="\d+" height="\d+"', "", x["qr"])
            server = "" if x["default"] else f"Server (Use another server): <b>{e_(x['server'])}</b><br>"
            cards.append(f"<div class='it sb'><div class=qr>{qr}</div><div class=sd><h3>{a(x['name'], x['link'])}</h3>"
                         f"<p class=meta>{e_(x['carries'])}</p><p class=rd>{a('Subscribe', x['link'])}</p>"
                         f"<p class=ty>{server}Topic: <code>{e_(x['typed'])}</code></p></div></div>")
        H.append(f"<section class='sec newpage'><div class=sh><h2>Subscribe to other dossiers</h2><p class=note>Scan a code "
                 f"with another phone, or tap a name on this one, to subscribe. On iPhone, tap + in the app and type "
                 f"the topic without the spaces.</p></div>{''.join(cards)}</section>")
    if doc.get("kind") != "controls" and not any(x["k"] in ("sign", "aff") for x in (plan or {}).get("blocks") or []):
        # With no place set for them, the sign-off and the affiliates close the document.
        closing = sign_html() + aff_html()
        if closing:
            H.append(f"<section class=sec><div class=it>{closing}</div></section>")
    if fav["end"] == "issue" and fav_src and doc.get("kind") != "controls" and not ended[0]:
        H.append(f"<section class=sec><p class=fendx><img src='{fav_src}' alt=''></p></section>")
    if fav["cover"] and doc.get("kind") != "controls" and H and (lay.get("cover") or plan and (plan.get("sheets") or [{}])[0].get("t") == "cover"):
        # On the cover, where the editor put it: x and y run 0 to 1 across the room inside the margins.
        src = fav_src if fav["cover"] == "mark" else logo
        if src:
            H[0] = re.sub(r"<section[^>]*>", lambda m_: m_.group(0) + f"<img class=fmk src='{src}' alt='' style='left:{fav['x'] * 100:.2f}%;top:{fav['y'] * 100:.2f}%;"
                          f"width:{fav['s']}%;transform:translate(-{fav['x'] * 100:.2f}%,-{fav['y'] * 100:.2f}%)'>", H[0], count=1)
    if lay.get("back") and doc.get("kind") != "controls":
        H.append(back())
    built_at = datetime.fromtimestamp(ref, TZ).strftime("%H:%M %Z") if ref else doc["built"]
    ends = ' · '.join([a(t, u) for t, u in doc['end']] + [f'Built {e_(built_at)}'])
    foot = (f"<div id=foot class=pf><p><b>{e_(doc['title'])} · {e_(doc['dtg'])}</b><span class=pn></span></p>"
            f"<p>{ends}</p></div>")
    fo = {} if doc.get("kind") == "controls" else lay.get("foot") or {}
    if fo.get("mode") == "none":
        foot = "<div id=foot class=pf style='display:none'></div>"
    elif fo.get("mode") == "custom":
        # Each place is its text with the {tokens} filled in; {page} and {pages} once the page has been laid out.
        vals = {"app": e_(doc["app"]), "title": e_(doc["title"]), "dtg": e_(doc["dtg"]), "date": e_(doc.get("date") or ""),
                "edition": e_(doc.get("edition") or ""), "vol": str(doc.get("vol") or ""), "no": str(doc.get("no") or ""),
                "dossier": e_(doc.get("paper") or ""), "built": e_(built_at), "end": ends,
                "page": "<span class=fpg></span>", "pages": "<span class=fpgs></span>"}
        fill = lambda t: "".join(vals.get(x[1:-1], e_(x)) if re.fullmatch(r"\{\w+\}", x) else e_(x) for x in re.split(r"(\{\w+\})", t))
        foot = (f"<div id=foot class=pf><div class=pfg><span>{fill(fo['left'])}</span><span class=pfc>{fill(fo['centre'])}</span>"
                f"<span class=pfr>{fill(fo['right'])}</span></div>" + (f"<p>{fill(fo['line'])}</p>" if fo["line"].strip() else "") + "</div>")
    mark = stamp_mark()
    css = (f"@page{{size:{pw}mm {ph}mm;margin:0}}"
           f"*{{box-sizing:border-box}}html,body{{margin:0;padding:0}}"
           f"body{{width:{pw}mm;font:{fs}pt/1.34 'DejaVu Sans Condensed','Liberation Sans Narrow','Arial Narrow','Nimbus Sans Narrow',sans-serif;"
           f"font-stretch:condensed;color:#17202C;-webkit-print-color-adjust:exact;print-color-adjust:exact}}"
           f"#doc{{padding:{mt}mm {ms}mm {mb}mm}}"
           f".page{{position:relative;width:{pw}mm;height:{ph - 0.4}mm;padding:{mt}mm {ms}mm {mb}mm;display:flex;flex-direction:column;overflow:hidden;break-after:page}}"
           f".wm{{position:absolute;left:50%;top:50%;width:{round(pw * 0.78)}mm;height:auto;max-width:none;transform:translate(-50%,-50%) rotate(-32deg);"
           f"pointer-events:none;opacity:.08;mix-blend-mode:multiply;z-index:3}}"
           ".pbox,.pf{position:relative;z-index:1}"
           ".fmk{position:absolute;z-index:5;height:auto;max-width:none;pointer-events:none}"
           ".fend{height:1em;width:auto;vertical-align:-.12em;margin-left:.35em}.fendx{text-align:center;margin:6mm 0 0}.fendx img{width:9mm;height:auto}.edp{position:relative}.fendp{position:absolute;right:0;bottom:0;margin:0;line-height:0}.fendp img{width:6mm;height:auto}"
           ".pbox{flex:1 1 auto;min-height:0;overflow:hidden;display:flow-root}"
           ".pf{flex:none;margin-top:2mm;padding-top:1.2mm;border-top:1px solid #C9CFD8;font-size:6.6pt;color:#8A94A3;line-height:1.35}"
           ".pf p{margin:0;display:flex;gap:0 6px;flex-wrap:wrap}.pf b{font-weight:600;letter-spacing:.06em}.pf .pn{margin-left:auto;letter-spacing:.06em}"
           "header{display:flex;gap:8px;align-items:center;border-bottom:2px solid #17202C;padding-bottom:6px}"
           "header img{width:30px;height:30px}header b{display:block;font-size:11pt;letter-spacing:.16em}"
           "header small{display:block;color:#5B6576;font-size:6.8pt;letter-spacing:.08em}"
           "header .hr{margin-left:auto;text-align:right}header .hr b{font-size:9pt;letter-spacing:.08em}"
           ".sub{margin:6px 0 2px;color:#5B6576;font-size:8pt;display:flex;gap:6px;align-items:center;flex-wrap:wrap}"
           ".built{margin:0 0 8px;color:#5B6576;font-size:7.2pt;display:flex;flex-wrap:wrap;gap:.6mm 3mm}.built>span{white-space:nowrap}"
           ".pb{display:inline-block;color:#fff;font-weight:700;font-size:6.8pt;line-height:1;letter-spacing:.06em;padding:.36em .6em;border-radius:3px;"
           "text-transform:uppercase;text-box:trim-both cap alphabetic;vertical-align:.1em}.pb.hv{background:#fff;color:#17202C;box-shadow:inset 0 0 0 1px #17202C;margin-left:3px}"
           ".age{display:inline-block;font-size:6.8pt;font-weight:700;padding:0 4px;border-radius:3px;white-space:nowrap;vertical-align:1px}"
           ".age.fresh{background:#17202C;color:#fff}.age.day{background:#DCE1E8;color:#17202C}.age.old{background:#F1F3F6;color:#8A94A3}"
           ".stale{margin:0 0 8px;padding:6px 9px;background:#B42318;color:#fff;font-size:8.4pt;border-radius:3px}"
           ".bl{background:#F1F3F6;border-left:3px solid #17202C;padding:6px 9px;margin:0 0 4px}"
           ".bl h2{margin:0 0 4px;border:0}.bl p{margin:2px 0}.bl .sum{margin:0 0 6px;font-size:1.05em;line-height:1.35}.warn{color:#B42318;font-weight:600}"
           ".bar{display:flex;height:3px;border-radius:2px;overflow:hidden;margin:1.4mm 0}.bar i{display:block}"
           ".lv{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1.4mm;margin:1mm 0 0}"
           ".lv div{background:#fff;border:1px solid #DCE1E8;border-top:2.6px solid var(--c);border-radius:2px;padding:1mm 1.6mm}"
           ".lv b{display:block;font-size:13pt;line-height:1.05;color:var(--c)}"
           ".lv span{display:block;font-size:6.2pt;letter-spacing:.08em;text-transform:uppercase;color:#5B6576}"
           ".st{display:flex;flex-wrap:wrap;gap:.6mm 3.2mm;font-size:7.4pt;color:#5B6576;margin:0 0 1.6mm}.st b{color:#17202C}"
           ".fx{display:grid;gap:1mm}.fx div{display:grid;grid-template-columns:21mm minmax(0,1fr);gap:2mm;align-items:baseline;"
           "border-left:2.4px solid var(--c);padding-left:2mm}"
           ".fx span{font-size:6.4pt;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--c)}"
           ".fx p{margin:0;font-size:8pt;line-height:1.3}"
           "h2{font-size:8.4pt;letter-spacing:.13em;text-transform:uppercase;border-bottom:1px solid #C9CFD8;padding-bottom:2px;margin:12px 0 6px}"
           ".pbox>.sec:first-child h2{margin-top:0}.cont{color:#8A94A3;letter-spacing:.06em}"
           "h4{font-size:7.6pt;letter-spacing:.1em;color:#5B6576;margin:8px 0 4px}"
           ".note{color:#5B6576;font-size:7.8pt;margin:-2px 0 6px}"
           ".it{padding:0 0 8px;break-inside:avoid}.ev p,.ci p{margin:2px 0}"
           ".ev h3{font-size:9.8pt;line-height:1.3;margin:0 0 2px}.n{color:#8A94A3;font-weight:600;margin-right:5px}"
           ".meta,.mt{color:#5B6576;font-size:7.8pt}.tm{font-size:7.6pt;color:#3A4556}.tm b{font-weight:600;color:#5B6576}"
           ".fig{font-size:8.2pt}.rd{font-size:8.2pt}.u{color:#8A94A3;font-size:6.8pt;overflow-wrap:anywhere}"
           ".hl p{margin:0;line-height:1.35}.hl a{font-weight:600;color:#17202C}"
           ".also,.refs{margin:3px 0 0;padding:0 0 0 9px;border-left:2px solid #DCE1E8;list-style:none;font-size:7.8pt}"
           ".also li,.refs li{margin:1px 0}.also .lh{color:#8A94A3;font-size:6.8pt;letter-spacing:.08em;text-transform:uppercase}"
           ".ev h3 a{color:#17202C}"
           ".cr{display:grid;gap:3mm;padding-bottom:2.6mm}.cr h4{grid-column:1/-1;margin:1mm 0 0}.cc{min-width:0}.cc p{margin:0}"
           ".cc .ah{font-size:8.2pt;line-height:1.25;font-weight:700}.cc .ah a{color:#17202C}.cc .ah .pb{font-size:5.6pt;padding:.36em 3px}"
           ".cc .am{margin-top:.5mm;font-size:6.8pt;color:#5B6576;line-height:1.3}.cc .am .age{font-size:6pt}"
           ".cc .as{margin-top:.8mm;font-size:7.4pt;line-height:1.3}.cc .al{margin-top:.6mm;font-size:6.8pt;line-height:1.3}"
           ".sb{display:flex;gap:3mm;align-items:flex-start;padding:0 0 3mm;margin:0 0 3mm;border-bottom:1px solid #DCE1E8}"
           ".sb .qr{flex:none;width:30mm;height:30mm}.sb .qr svg{display:block;width:100%;height:100%}"
           ".sb .sd{flex:1 1 auto;min-width:0}.sb h3{font-size:10pt;margin:0 0 1mm}.sb p{margin:.6mm 0}"
           ".ty{font-size:7.6pt;color:#5B6576}.ty code{font:8.6pt/1.45 'DejaVu Sans Mono','Liberation Mono',monospace;"
           "color:#17202C;letter-spacing:.04em;overflow-wrap:anywhere}"
           "a{color:#1D5FA8;text-decoration:none}"
           ".ins{font-size:7.4pt;color:#3A4556;margin:0 0 3mm}"
           ".map{display:block;width:100%;height:auto;margin:1mm 0 1.5mm;border:1px solid #C9CFD8;border-radius:2px}"
           ".map .sea{fill:#AAD3DF}.map .wn{fill:#1F4E79}.map .ld{fill:#E3E8EF;stroke:#9AA6B6;stroke-width:.6}.map .st{fill:none;stroke:#C2CAD5;stroke-width:.45}"
           ".map .dt{fill-opacity:.72;stroke:#fff;stroke-width:.6}.map .dl{font:700 9px sans-serif;fill:#fff;text-anchor:middle}"
           ".map .ao{fill:none;stroke:#17202C;stroke-width:1.2;stroke-dasharray:4 3}"
           ".map text.cn,.map text.sn,.map text.wn,.map text.tn{text-anchor:middle;paint-order:stroke;stroke-linejoin:round}"
           ".map .tn{font-family:sans-serif;font-weight:700;fill:#17202C;stroke:#fff;stroke-width:2.6px}"
           ".map .cn{font-family:sans-serif;font-weight:700;letter-spacing:.06em;fill:#5B6576;stroke:#E3E8EF;stroke-width:2px}"
           ".map .sn{font-family:sans-serif;font-weight:700;fill:#8792A2;stroke:#E3E8EF;stroke-width:1.6px}"
           ".map .wn{font-family:sans-serif;font-style:italic;letter-spacing:.08em;fill:#4F7CAC;stroke:#F4F7FB;stroke-width:2px}"
           ".mk{font-size:6.6pt;color:#5B6576;margin:0 0 2mm}.mk i{display:inline-block;width:7px;height:7px;border-radius:50%;margin:0 3px 0 6px;vertical-align:0}"
           ".mk i.ak{border:1px dashed #17202C;border-radius:50%}.mk i.sk{border-radius:0;width:6px;height:6px}"
           # Easier to take in: each entry marked down its side by its precedence, sections set off by a
           # dark band, and a little more air between lines and rows. The columns stay as they are.
           "body{line-height:1.4}"
           "h2{background:#17202C;color:#fff;border:0;padding:1.1mm 2.2mm;border-radius:2px;letter-spacing:.14em}"
           "h2 .cont{color:#C9CFD8}.bl h2{background:none;color:#17202C;padding:0}"
           "h4{color:#1D5FA8;border-bottom:1px solid #DCE6F2;padding-bottom:.6mm}"
           ".ev{border-left:2.4px solid var(--c,#C9CFD8);padding-left:2.2mm}.ev.hl{border-left-width:2px;padding-left:1.8mm}"
           ".ev h3{color:#0F2440}.ev h3 a,.hl a,.cc .ah a{color:#0F2440}.ev p{color:#26303D}"
           ".cc,.ar{border-left:2px solid var(--c,#C9CFD8);padding-left:1.6mm}"
           ".ev,.cc,.ar{display:flow-root}.pic{float:right;width:34mm;height:20mm;object-fit:cover;margin:.6mm 0 1mm 2.4mm;"
           "border-radius:1mm;box-shadow:0 0 0 .3pt #9AA6B6}.cc .pic,.ar .pic,.hl .pic{width:22mm;height:13mm}"
           ".cr{padding-bottom:2.2mm;margin-bottom:2.2mm;border-bottom:1px solid #EEF1F5}"
           ".cc .as{color:#26303D;line-height:1.38}.cc .al{color:#5B6576}"
           ".n{color:#1D5FA8}.fig{color:#7A4B00}"
           ".fl{height:.78em;width:auto;vertical-align:-.04em;margin-right:1.2mm;border-radius:1px;box-shadow:0 0 0 .3pt #9AA6B6}"
           ".bl{background:linear-gradient(135deg,#EEF3FA,#F6F3FB);border-left-color:#1D5FA8}"
           ".bl .sum{color:#0F2440;font-size:1.08em}"
           ".map .sq{fill-opacity:.6}"
           ".colrow{display:flex;gap:3mm}.colrow .col{flex:1 1 0;min-width:0;overflow:hidden}"
           # A packed card: the same places in every one, set off as a card, its space below inside it so
           # the page measures card and gap as one.
           # The cover: a framed page, the mark large, the banner top and foot.
           f".cv{{min-height:{ph - mt - mb - 0.6}mm;display:flex;flex-direction:column;gap:2.2mm;border:.7mm solid #17202C;"
           "outline:.25mm solid #17202C;outline-offset:-1.6mm;padding:3mm 5mm}"
           ".cvb{background:#17202C;color:#fff;text-align:center;font-weight:700;font-size:7.4pt;letter-spacing:.32em;text-transform:uppercase;"
           "padding:1.1mm 0;margin:0 -2mm}.cvb:last-child{margin-top:auto}"
           ".cvm{text-align:center;margin-top:2mm}"
           f".cvm img{{width:{round(pw * 0.36)}mm;height:auto;display:block;margin:0 auto 2mm}}.cvm img.lgm{{width:{round(pw * 0.24)}mm}}"
           f".cvn{{font-size:{round(pw * 0.15)}pt;font-weight:800;letter-spacing:.34em;line-height:1;margin-left:.34em;color:#17202C}}"
           ".cvt{font-size:8pt;letter-spacing:.3em;color:#5B6576;margin-top:1mm}"
           ".cvh{display:flex;flex-direction:column;align-items:center;gap:.8mm;border-top:.5mm solid #17202C;border-bottom:.5mm solid #17202C;padding:2mm 0}"
           ".cvh b{font-size:15pt;letter-spacing:.2em;text-align:center}.cvd{font:600 10pt 'DejaVu Sans Mono',monospace;letter-spacing:.08em}"
           ".cvk{background:var(--p);color:#fff;font-weight:800;font-size:8pt;letter-spacing:.24em;padding:.8mm 3mm;border-radius:1mm}"
           ".cvi{border-collapse:collapse;width:100%;font-size:8pt}.cvi th{text-align:left;width:22mm;font-size:6.4pt;letter-spacing:.14em;"
           "text-transform:uppercase;color:#5B6576;padding:.7mm 0;vertical-align:baseline}"
           ".cvi td{font-family:'DejaVu Sans Mono',monospace;font-size:7.6pt;padding:.7mm 0;border-bottom:1px dotted #C9CFD8}"
           ".cvs{margin:0;font-size:9pt;line-height:1.35;color:#0F2440;border-left:.8mm solid var(--p);padding-left:2mm}"
           ".cv h5{margin:0;font-size:6.6pt;letter-spacing:.18em;text-transform:uppercase;color:#5B6576;border-bottom:1px solid #C9CFD8;padding-bottom:.5mm}"
           ".cvtop{margin:0;padding:0;list-style:none;display:grid;gap:1.2mm;font-size:8.2pt;font-weight:700;line-height:1.3}"
           ".cvtop li{border-left:.6mm solid var(--c);padding-left:1.8mm}.cvtop small{display:block;font-weight:400;color:#5B6576;font-size:6.8pt}"
           ".cvth{display:flex;flex-wrap:wrap;gap:1mm}.cvw{border:1px solid #DCE1E8;border-left:.8mm solid var(--c);border-radius:1px;padding:.4mm 1.4mm;font-size:7pt}"
           ".cvw i{font-style:normal;color:#5B6576;margin-left:1.2mm;font-size:6pt;text-transform:uppercase;letter-spacing:.06em}"
           ".cvc{margin:0;padding:0;list-style:none;columns:2;column-gap:5mm;font-size:7.4pt}.cvc li{display:flex;gap:2mm;break-inside:avoid;"
           "border-bottom:1px dotted #DCE1E8;padding:.4mm 0}.cvc b{margin-left:auto;font-family:'DejaVu Sans Mono',monospace}"
           ".cvx{margin:0;font-size:6.4pt;color:#5B6576;text-align:center}"
           ".page:has(.cover) .pf,.page:has(.cover) .wm{display:none}"
           # A row set short so a page is not left half empty: headline, times and links, no summary or picture.
           ".tight .as,.tight .pic{display:none}"
           + re.sub(r"([\d.]+)pt", lambda m: f"{float(m[1]) * max(1, min(1.45, pw / 150)):.1f}pt", COVER_CSS)
           .replace("@H", f"{ph - mt - mb - 0.6}").replace("@F", f"{ph - 0.4}").replace("@M", f"{mt}mm {ms}mm {mb}mm").replace("@N", f"{round(pw * 0.2)}") + GRID_CSS + marks_css() +
           ".pk{padding:0 0 2mm}.pk>.cc{background:#F8FAFC;border:1px solid #E6EAF0;border-left:2.4px solid var(--c,#C9CFD8);"
           "border-radius:2px;padding:1.2mm 1.8mm 1.4mm}.pk .refs{margin-top:1mm;font-size:6.8pt;line-height:1.3}"
           ".pk .cc .as+.as{margin-top:.3mm}"
           # A theater's rows: each kind under its own coloured label, the same in every card.
           ".lns{display:grid;gap:.7mm;margin:.9mm 0 .4mm}.ln{display:grid;grid-template-columns:14mm minmax(0,1fr);gap:1.4mm;"
           "align-items:baseline;font-size:7pt;line-height:1.3;color:#26303D}"
           ".ln .lb{font-size:5.4pt;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:#fff;background:var(--k);"
           "border-radius:2px;padding:.3mm 1mm;text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}"
           ".ln.act{--k:#1D5FA8}.ln.fig{--k:#B42318}.ln.front{--k:#D2691E}.ln.claim{--k:#7A4FB0}.ln.dep{--k:#2F5B3A}"
           ".ln.fig>div{color:#7A1A12;font-weight:600}"
           ".tr{display:inline-block;font-size:5.6pt;font-weight:700;text-transform:uppercase;letter-spacing:.06em;padding:0 1mm;"
           "border-radius:2px;color:#fff;background:#5B7090}.tr.rising{background:#C8323A}.tr.falling{background:#2E7D5B}"
           ".tr.new{background:#7A4FB0}.tr.quiet{background:#9AA6B6}"
           ".tk{display:flex;flex-wrap:wrap;gap:.8mm;margin-top:.6mm}.tc{display:grid;grid-template-columns:auto auto;column-gap:.8mm;"
           "align-items:baseline;background:#F3EFFA;border:1px solid #E1D8F0;border-radius:2px;padding:.3mm 1.1mm}"
           ".tc b{font-size:7.6pt;color:#3E2470}.tc i{font-style:normal;font-size:6pt;font-weight:700;color:#C8323A}"
           ".tc small{grid-column:1/-1;font-size:5.2pt;letter-spacing:.05em;text-transform:uppercase;color:#6B5A8A}"
           ".ar{padding:0 0 1.8mm;break-inside:avoid}.ar h4{margin:1mm 0 1mm}"
           ".ar .ah{margin:0;font-size:6.8pt;line-height:1.22;font-weight:700}.ar .ah a{color:#17202C}"
           ".ar .ah .pb{font-size:5pt;padding:.36em 2px}.ar .am{margin:.3mm 0 0;font-size:5.7pt;color:#5B6576;line-height:1.25}"
           ".ar .am .age{font-size:5.2pt}.ar .as{margin:.5mm 0 0;font-size:6.1pt;line-height:1.25}"
           ".more{font-size:7pt;font-weight:700;color:#1D5FA8;margin:1mm 0 0}"
           ".sec.slot{overflow:hidden}.zb{display:flow-root}"
           ".cg{width:100%;table-layout:fixed;border-collapse:separate;border-spacing:1.2mm}"
           ".cg td{vertical-align:top;padding:0;border:1px solid #C9CFD8;border-top:2.4mm solid var(--g);border-radius:2px;background:#fff}"
           ".cg td.em{border:0;background:none}"
           ".cg a{display:block;min-height:13mm;padding:1mm 1.2mm 1.2mm;color:#17202C}"
           ".cg small{display:block;font-size:5.6pt;letter-spacing:.08em;text-transform:uppercase;color:var(--g);font-weight:700}"
           ".cg b{display:block;font-size:7.4pt;line-height:1.2;margin:.6mm 0 .8mm;color:#1D5FA8}"
           ".cg code{display:block;font:5.8pt/1.25 'DejaVu Sans Mono','Liberation Mono',monospace;color:#5B6576;overflow-wrap:anywhere}"
           ".ca{margin:2mm 1.2mm 0;font-size:7.2pt;color:#5B6576}.ca b{font-family:'DejaVu Sans Mono',monospace;color:#17202C;overflow-wrap:anywhere}"
           )
    meta = ""
    if edit:
        # What editorial mode's panel lists. The data goes in a script tag, so nothing in it may close the tag.
        raw = lay.get("plan") or {}
        items = [{"key": e["id"], "s": s_["key"], "a": e["id"], "label": e["name"], "on": id(e) in used, "carried": False}
                 for s_ in doc["sections"] for e in s_["items"] if e.get("article")]
        items += [{"key": item_key(e, s_["key"]), "s": s_["key"], "i": n_, "label": e.get("headline") or e.get("name") or s_["title"],
                  "on": id(e) in used, "carried": any(c.get("carried") and c.get("id") == e.get("id") for c in (next((t["items"] for t in doc["sections"] if t["key"] == "tearline"), [])))}
                 for s_ in doc["sections"] if s_["key"] != "tearline" for n_, e in enumerate(x_ for x_ in s_["items"] if not x_.get("alt") and not x_.get("article"))]
        blocks = [{**{k: v for k, v in x.items() if k not in ("e", "es", "sec")}, "label": (x["e"].get("headline") or x["e"].get("name") or "") if x["e"]
                   else DOC_SECTIONS[x["s"]][0] if x["k"] == "part" else "", "count": len(x.get("es") or []), "event": x["s"] in EVENT_SECTIONS,
                   "key": item_key(x["e"], x["s"]) if x["e"] else "", "has_img": bool(x["e"] and x["e"].get("img")),
                   "stories": [{"key": item_key(q, x["s"]), "label": q.get("headline") or q.get("name") or ""} for q in x.get("es") or []]} for x in plan["blocks"]] if plan else []
        pieces = [{"id": "head", "k": "head", "s": "", "label": "Bottom line"}]
        pieces += [{"id": f"map:{k}", "k": "map", "s": k, "label": f"{DOC_SECTIONS[k][0]} map"} for k in ("war", "cip") if doc.get(k + "_map")]
        hidden = [{"key": k, "label": (doc.get("hidden") or {}).get(k, k)} for k in raw.get("hide") or []]
        body = {"plan": {"pages": plan["pages"], "blocks": blocks, "notes": raw.get("notes") or {}, "hide": raw.get("hide") or [], "by": raw.get("by") or {}, "cut": raw.get("cut") or {}, "drop": raw.get("drop") or []} if plan else None, "added": doc.get("absorbed") or [],
                "cut": (plan or {}).get("cut") or 0, "issue": doc.get("issue") or "", "items": items, "pieces": pieces, "hidden": hidden, "tear": "tearline" in lay["sections"],
                "secs": [{"key": t["key"], "label": DOC_SECTIONS[t["key"]][0]} for t in doc["sections"] if t["key"] != "tearline"],
                # Every section a block can hold: here, or only from outside this dossier.
                "all": [{"key": k, "label": DOC_SECTIONS[k][0], "here": any(t["key"] == k for t in doc["sections"]), "event": k in EVENT_SECTIONS}
                        for k in ([t["key"] for t in doc["sections"] if t["key"] in HANDOFF_SECTIONS] or [k for k in DOC_SECTIONS if k not in HANDOFF_SECTIONS and k not in ("tearline", "desk")])]}
        meta = f"<script id=edmeta type=application/json>{json.dumps(body).replace('<', chr(92) + 'u003c')}</script>"
    max_pages = (lay.get("pages_max") or 0) and lay["pages_max"] + (plan["pages"] if plan else 0)
    fonts_used = set((lay.get("type") or {}).values()) | {b["fn"] for b in (plan or {}).get("blocks") or [] if b.get("fn") in FONTS}
    # Two-sided, the page that puts the back cover on the back of a sheet is a notes page, never a blank one.
    pad = f"<section id=notespad class='sec onepage cover'><div class=cx><h5>Notes</h5><div class=bnt>{'<i></i>' * 28}</div></div></section>" if lay.get("back_even") else ""
    # A document that keeps its order (a handoff) turns its pages with a contents page when the facing-pages rule needs one.
    spare = f"<section id=sparepad class='sec onepage cover'><div class=cx>{toc_block('In this issue', leads=True)}</div></section>" if doc.get("keep_order") else ""
    return pal_levels(f"<!doctype html><html lang=en><meta charset=utf-8><title>{e_(doc['app'])} {e_(doc['title'])} {e_(doc['dtg'])}</title>"
            f"<style>{css}{FILL_CSS if filled else ''}{PRINT_CSS if printed else ''}{TONE_CSS}{FIG_CSS}{look_css(lay, (plan or {}).get('blocks') or [], edit or preview)}{PREVIEW_CSS if preview and not edit else ''}{EDIT_CSS if edit else ''}{READ_CSS if read else ''}{zine_css(pw, ph) if zine and not (preview or edit or read) else ''}</style><body data-breaks=\"{e_(lay['breaks'])}\" data-maxpages=\"{max_pages}\""
            + (" data-preview" if preview else "") + (" data-edit" if edit else "") + (" data-fill" if filled else "") + (" data-even" if lay.get("back_even") else "") + (" data-keeporder" if doc.get("keep_order") else "") + (" data-calm" if lay.get("calm") else "") + (" data-zine" if zine and not (preview or edit or read) else "") + tone("*") + ">"
            f"<div id=doc>{''.join(H)}</div><template>{foot}{mark}{pad}{spare}</template>{meta}<script>{run_after_fonts(PAGINATE_JS + (PREVIEW_JS if preview and not read and not edit else '') + (EDIT_JS if edit else '') + (READ_JS if read else ''), fonts_used)}</script></body></html>", lay)


def zine_css(pw, ph):
    """A zine's sheet: the page size turned landscape, two shrunk pages side by side, each centred in its half."""
    return (f"@page{{size:{ph}mm {pw}mm;margin:0}}.zsheet{{display:flex;overflow:hidden;break-after:page;background:#fff}}.zsheet:last-child{{break-after:auto}}"
            ".zslot{flex:1 1 50%;display:flex;align-items:center;justify-content:center;overflow:hidden;position:relative}"
            ".zslot>.page{flex:none;transform-origin:center center;margin:0;box-shadow:none}.znotes{background:#fff}")


def html_pdf(page, timeout=None):
    """Print an HTML page to PDF bytes with headless Chrome, or None without Chrome or on failure.
    The page is self-contained, and Chrome runs under the browser lock, never beside a page fetch."""
    path = browser_bin()
    if not path:
        PDF_ERR["why"] = "Chrome or Chromium is not installed"
        return None
    hard = host_hard_strain()
    if hard:
        # Busy alone is no reason: pulls keep the CPU busy around every brief, and the PDF is the brief people read.
        log(f"brief PDF: the machine is {hard}, so the text file goes instead")
        PDF_ERR["why"] = f"the machine is {hard}"
        return None
    work = os.path.join(DATA, "pdf")
    os.makedirs(work, exist_ok=True)
    src, out = os.path.join(work, "brief.html"), os.path.join(work, "brief.pdf")
    args = [path, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--mute-audio", "--disable-background-networking", "--disable-component-update",
            "--disable-sync", "--disable-breakpad", "--no-pings", "--no-pdf-header-footer",
            f"--user-data-dir={os.path.join(DATA, 'chrome')}", f"--print-to-pdf={out}", pathlib.Path(src).resolve().as_uri()]
    with BROWSER_LOCK:
        try:
            with open(src, "w", encoding="utf-8") as f:
                f.write(page)
            if os.path.exists(out):
                os.remove(out)
            p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NEW_GROUP)
            try:
                p.wait(timeout=timeout or CFG.get("browser", {}).get("timeout", 30) + 30)
            except subprocess.TimeoutExpired:
                kill_tree(p)
                p.wait()
                raise RuntimeError("Chrome took too long")
            with open(out, "rb") as f:
                data = f.read()
            if not data.startswith(b"%PDF"):
                raise RuntimeError("Chrome did not write a PDF")
            return data
        except Exception as e:
            log(f"brief PDF: {e}; sending the text file instead")
            PDF_ERR["why"] = str(e)[:120]
            return None


def brief_pdf(b, links=True, layout=None, d=None, images=True):
    """The brief as PDF bytes, made once per brief, layout and dossier (it ranks by that dossier's
    priorities), so a retry or a second look reuses it. images=False leaves out the pictures."""
    lay = doc_layout(layout)
    # What it holds is in the key too: a dossier's filter narrows a brief without changing its id.
    held = zlib.crc32(json.dumps([sorted(b["reports"]), bool(b.get("war")), bool(b.get("wire")), len(b.get("shows") or []), len(b.get("radio") or []), bool(b.get("cip"))]).encode())
    # Hashed, as an article's picture would otherwise sit in the key.
    k = (b["id"], links, hashlib.sha256(json.dumps({x: lay[x] for x in LAYOUT_KEYS}, sort_keys=True).encode()).hexdigest(), d["id"] if d else "", held, images, lan_url())
    if not PDF_CACHE.get(k):
        # A failed print is not kept, so asking again tries again.
        for old in list(PDF_CACHE)[:-12]:
            PDF_CACHE.pop(old, None)
        pdf = html_pdf(no_emoji(doc_html(brief_doc(b, links, short_url, lay, d, images=images))))
        if not pdf:
            return None
        PDF_CACHE[k] = pdf
    return PDF_CACHE[k]


def brief_file(b, layout, as_="pdf", links=True, d=None):
    """(code, body, type) of a brief's attachment in a layout, for the page to open: the PDF, or the
    text file when asked or when Chrome cannot print, or the pages on screen (html) for the layout
    studio, which needs no Chrome at all. d: the dossier it is for, whose priorities rank it."""
    if as_ in ("html", "read"):
        return 200, no_emoji(doc_html(brief_doc(b, links, short_url, layout, d, images="plan"), preview=True, read=as_ == "read")), "text/html"
    if as_ == "edit":
        # Editorial mode: the pages with their handles. A dossier with no plan yet starts from a first arrangement.
        lay = layout if (layout or {}).get("plan") else dict(layout or {}, plan={"auto": True})
        doc = brief_doc(b, links, short_url, lay, d, images="plan")
        # What would run on is set out on pages of the plan's own, to edit or remove like any other.
        more = plan_absorb(doc)
        if more:
            doc = dict(brief_doc(b, links, short_url, more[0], d, images="plan"), absorbed=more[1])
        return 200, no_emoji(doc_html(doc, preview=True, edit=True)), "text/html"
    if as_ != "text":
        if not browser_bin():
            return 400, {"error": "PDFs need Chrome or Chromium on this machine. Open the text file instead."}
        pdf = brief_pdf(b, links, layout, d)
        if pdf:
            return 200, pdf, "application/pdf"
        return 502, {"error": "Chrome could not print the PDF. The Log has the reason."}
    return 200, brief_phone_text(b, links, short_url, layout, d), "text/plain"


def show_lines(b):
    """The Shows of a text brief, which a quiet window still carries."""
    L = []
    for e in b.get("shows") or []:
        L += ["", f"{e['name']}, {e['title']} {e['video'] or e['url']} (posted {stamp(e.get('ts'), b['created'])}):"]
        L += [f"- {show_clock(x['t'])} {x['title']} {x['url']}" for x in (e.get("points") or [])[:6]]
    if b.get("analysis"):
        L += ["", "Analysis:"] + [f"- {x['source']}: {x['title']} {x['url']}" for x in b["analysis"]]
    if b.get("radio"):
        L += ["", "Radio (machine-transcribed, check the source):"] + [f"- {x['station']}: {x['title']}" for x in b["radio"]]
    return L


def brief_text(b):
    # The BLUF line is only a header here, so its events keep their full entries below. HOMEFRONT,
    # CONUS and OCONUS list every event in rank order, and the priority detail follows them.
    zb = b
    b = show_once(b, ("priority", "developing"))
    if nothing_new(b):
        return "\n".join([f"//PIQUET//{b['title'].upper()}//{b['dtg']}//", f"Window: {b['window_text']}", ""] + nothing_new(b) + show_lines(b))
    R = b["reports"]

    def cite(url, label):
        # Each link sits beside what it supports, so no list of sources closes the brief.
        return url or ""

    def line(r):
        return (f"{r['headline']} ({r['n_sources']} src, posted {stamp(posted_at(r), b['created'])}) "
                f"{cite(read_url(r), r['headline_source'])}")

    heads = ". ".join(R[i]["headline"].rstrip(".") for i in b["bluf"][:4]).upper() \
        or "NO NOTABLE EVENTS IN THIS WINDOW"
    L = [f"//PIQUET//{b['title'].upper()}//{b['dtg']}//", f"//{b['precedence']}//",
         f"//BLUF: {heads}.//", *([f"Big picture: {' '.join(brief_summary(zb))}"] if brief_summary(zb) else []), "",
         f"Window: {b['window_text']}", f"Built: {when_text(b['created'])}. Ages are hours old at that time.",
         *warn_lines(b),
         f"{b['counts']['reports']} reports, {b['counts']['events']} events, "
         f"{b['counts']['sources_up']} of {b['counts']['sources_total']} sources reporting", "",
         "-----BEGIN TEARLINE-----"]
    ranked = lambda ids: sorted((i for i in ids if i in R), key=lambda i: -brief_rank(zb, i))
    if zb.get("ao") or zb.get("ao_hazards"):
        L += ["", f"-HOMEFRONT: {zb.get('ao_label', '')}-"]
        L += [f"- HAZARD: {h['title']}" + (f" ({h['km']} km)" if h.get("km") is not None else "")
              + (f", issued {stamp(h['ts'], b['created'])}" if h.get("ts") else "")
              + (f" {cite(h['url'], 'S2 CIP')}" if h.get("url") else "") for h in zb.get("ao_hazards", [])]
        L += [f"- [{R[i]['level']}] {line(R[i])}" for i in ranked(zb.get("ao", []))]
    if zb["homefront"]:
        L += ["", "-CONUS-"]
        L += [f"- [{R[i]['level']}] {line(R[i])}" for i in ranked(zb["homefront"])]
    if zb["regions"]:
        L += ["", "-OCONUS-"]
        for reg in sorted(zb["regions"], key=lambda g: -max((brief_rank(zb, i) for i in zb["regions"][g] if i in R), default=-999)):
            L += ["", f"{reg}:"]
            L += [f"- [{R[i]['level']}] {line(R[i])}" for i in ranked(zb["regions"][reg])]
    if b["priority"]:
        L += ["", "-Priority Reports-"]
        for rid in b["priority"]:
            r = R[rid]
            L += ["", f"[{r['level']}] {r['headline']}",
                  f"Where: {', '.join(r['countries']) or ', '.join(r['regions'])}",
                  "Basis: " + ", ".join(r["why"]), *([brief_prose_context(r)] if brief_prose_context(r) else []), "As reported:"]
            for m in unique_members(r["members"], 8):
                also = f" (also {', '.join(m['also'][:4])}{' and others' if len(m['also']) > 4 else ''})" if m["also"] else ""
                L.append(f"  {stamp(m['published'], b['created'])} {m['source']}{also}: "
                         f"{first_sentence(m['lede'] or m['title'])} {cite(m['url'], m['source'])}")
            if r["figures"]:
                L.append("Figures: " + ", ".join(f"{f['figure']} ({f['source']})"
                                                 for f in r["figures"][:6]))
    if b["developing"]:
        L += ["", "-Developing Since Last Brief-"]
        L += [f"- {R[d['id']]['headline']} (+{d['delta']} sources, now {R[d['id']]['n_sources']})"
              for d in b["developing"]]
    L += ["", "-----END TEARLINE-----"]
    for w in b.get("wire", []):
        L += ["", f"S2 Underground, The Wire {cite(w['url'], 'The Wire')} "
                  f"({w['precedence']}, posted {stamp(w.get('ts'), b['created'])}): {w['bluf']}"]
        if w.get("analyst"):
            L.append(f"S2 analyst comment (their assessment, not aggregated fact): {w['analyst']}")
    L += show_lines(b)
    L += ["", "Events by category: " + ", ".join(f"{k} {v}" for k, v in b["categories"].items()),
          "", "//END BRIEF//"]
    return "\n".join(L)


# ================================================================ the Brief display
# A screen that shows the brief: the newest brief's pages in turn, refreshed when a
# new one is built, and a crawl along the bottom of the headlines at Priority and above, newest added as they come in.
# The pages are built once a brief (BRIEFSHOW cache); the screen asks every minute with the brief it has.
BRIEFSHOW = {"id": "", "html": ""}
BRIEFSHOW_HEADS, BRIEFSHOW_HOURS = 60, 24


def briefshow_view(have=""):
    """{id, title, created, html (only when the screen's brief is not the newest), heads}."""
    r = db().execute("SELECT data FROM briefs WHERE kind IN ('AM', 'MD', 'PM') ORDER BY created DESC LIMIT 1").fetchone() \
        or db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
    b = json.loads(r[0]) if r else None
    out = {"id": b["id"] if b else "", "title": b.get("title", "") if b else "", "created": b.get("created") if b else None, "html": None}
    if b and have != b["id"]:
        if BRIEFSHOW["id"] != b["id"]:
            code, body, _ = brief_file(b, {"preset": "piquet"}, "html")
            BRIEFSHOW.update(id=b["id"], html=body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body) if code == 200 else "")
        out["html"] = BRIEFSHOW["html"]
    cut = time.time() - BRIEFSHOW_HOURS * 3600
    hs = sorted((c for c in PICTURE.get("clusters") or [] if c.get("level") in ("FLASH", "IMMEDIATE", "PRIORITY")
                 and (c.get("first_seen") or 0) >= cut and not c.get("is_sports")), key=lambda c: -(c.get("first_seen") or 0))[:BRIEFSHOW_HEADS]
    out["heads"] = [{"id": c["id"], "level": c["level"], "headline": c.get("headline") or "", "source": c.get("headline_source") or "",
                     "ts": c.get("first_seen")} for c in hs]
    return out


# ================================================================ the Display
# What a screen on a wall shows (#briefshow, the Display): the newest brief as slides of whole stories (each its headline
# and one line), its bottom line, the CIP map, the War Room's theaters, the dates ahead and danger near you, with the
# same crawl of headlines. Built once a brief (DISPLAY cache); the danger list and the dates are read fresh each time.
DISPLAY = {"id": "", "d": None}
DISPLAY_STORIES, DISPLAY_LINE = 40, 150
DISPLAY_LEVELS = ("FLASH", "IMMEDIATE", "PRIORITY")


def display_line(r):
    """A story's one line: the first sentence of its gist, at most DISPLAY_LINE characters, not its headline again."""
    g = gist(r, 400) or next((m.get("lede") for m in r.get("members") or [] if (m.get("lede") or "").strip()), "") or ""
    head = (r.get("headline") or "").strip().lower()
    if g.strip().lower().startswith(head[:40]) and head:
        g = g[len(r["headline"]):].lstrip(" .:-\u2013\u2014")
    m = re.match(r"(.{20,}?[.!?])(?:\s|$)", g)
    g = (m.group(1) if m else g).strip()
    return g if len(g) <= DISPLAY_LINE else g[:DISPLAY_LINE].rsplit(" ", 1)[0].rstrip(",;:") + "\u2026"


def display_brief(b):
    """The parts of a brief the Display shows, built once a brief."""
    from piquet.cip import is_sports
    R = b.get("reports") or {}
    seen, stories = set(), []
    rk = b.get("rank") or {}
    for i in (sorted(rk, key=lambda k: -(rk[k] or 0)) if isinstance(rk, dict) else list(rk)) or list(R):
        r = R.get(i)
        if not r or r.get("level") not in DISPLAY_LEVELS or is_sports(r):
            continue
        hk = norm_title(r.get("headline") or "")
        if hk in seen:
            continue
        seen.add(hk)
        stories.append({"id": r["id"], "level": r["level"], "headline": TITLE_LABEL.sub("", (r.get("headline") or "").strip()) or r.get("headline") or "",
                        "line": display_line(r), "where": where_text(r), "region": (r.get("regions") or ["Global / Unspecified"])[0],
                        "outlets": r.get("n_sources") or 0, "posted": posted_at(r), "source": r.get("headline_source") or ""})
        if len(stories) >= DISPLAY_STORIES:
            break
    lv = {k: sum(1 for r in R.values() if r.get("level") == k) for k in ("FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE")}
    cip = b.get("cip") or {}
    cm = ""
    pts = [(p[0], p[1], p[2]) for p in cip.get("points") or [] if isinstance(p, (list, tuple)) and len(p) >= 3]
    if pts:
        us = sum(1 for la, lo, _ in pts if CONUS_BOX[0] <= lo <= CONUS_BOX[2] and CONUS_BOX[1] <= la <= CONUS_BOX[3])
        box = CONUS_BOX if us >= 0.6 * len(pts) else (-170.0, -56.0, 180.0, 76.0)
        here = cip.get("here") or [None, None]
        cm = map_svg(box, [(la, lo, 3.2, "#E5484D" if k == "i" else "#F0913A", "") for la, lo, k in pts], states=box == CONUS_BOX,
                     ring=(here[0], here[1], cip.get("radius")) if here and here[0] is not None else None, w=1200)
    war = [{"name": re.sub(r"\s*\(.*?\)", "", t.get("name") or ""), "level": t.get("level") or "ROUTINE", "events": t.get("events") or 0,
            "outlets": t.get("outlets") or 0, "figures": (t.get("figures") or [])[:3], "lead": t.get("lead") or ""} for t in (b.get("war") or [])[:8]]
    return {"id": b["id"], "title": b.get("title", ""), "created": b.get("created"), "dtg": b.get("dtg", ""), "window": b.get("window_text", ""),
            "precedence": b.get("precedence", ""), "summary": list(b.get("summary") or []), "levels": lv,
            "warn": [w for w in (b.get("health") or {}).get("warn") or []][:2], "stories": stories,
            "cip": {"svg": cm, "incidents": cip.get("incidents") or 0, "hazards": cip.get("hazards") or 0, "killed": cip.get("killed") or 0,
                    "wounded": cip.get("wounded") or 0, "hours": cip.get("hours") or 0} if (cm or cip.get("incidents") or cip.get("hazards")) else None,
            "war": war}


def display_view(have=""):
    """{id, brief (only when the screen's brief is not the newest), heads, danger, dates}."""
    from piquet.analysis import profile
    r = db().execute("SELECT data FROM briefs WHERE kind IN ('AM', 'MD', 'PM') ORDER BY created DESC LIMIT 1").fetchone() \
        or db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
    b = json.loads(r[0]) if r else None
    out = {"id": b["id"] if b else "", "brief": None}
    if b and have != b["id"]:
        if DISPLAY["id"] != b["id"]:
            DISPLAY.update(id=b["id"], d=display_brief(b))
        out["brief"] = DISPLAY["d"]
    out["heads"] = briefshow_view(b["id"] if b else "")["heads"]
    p = profile()
    try:
        out["danger"] = {"place": ao_label(p), "km": (cip_view(p) or {}).get("radius"), "set": bool(p.get("city") or p.get("state") or p.get("lat")),
                         "items": ao_hazards(p, time.time() - 24 * 3600)}
    except Exception as e:
        log(f"display: danger near you not read ({e})")
        out["danger"] = None
    try:
        from piquet.stack import sw_display
        out["stack"] = sw_display()
    except Exception as e:
        log(f"display: Stack Watch not read ({e})")
        out["stack"] = None
    try:
        out["dates"] = [{"day": x.get("day"), "days": x.get("days"), "name": x.get("name"), "kind": x.get("kind"), "about": x.get("about") or ""}
                        for x in cal_view("all", "7").get("items") or []][:12]
    except Exception as e:
        log(f"display: dates ahead not read ({e})")
        out["dates"] = []
    return out


# What this file adds, for `from piquet.briefs import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
