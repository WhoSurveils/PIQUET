"""The search advisor: what went wrong on the network, the refusals, bot checks,
dropped connections, slower answers and failed searches, made into proposals for how Piquet reads, each with its
evidence, what it would cost in news and what it would save. Nothing new runs without the owner's choice, except the
low-risk ones, which apply themselves and wait in the Turnover Brief for the owner to keep or veto. Today's automatic
safety holds (a 429's pause, Chrome's 7-day hold, GDELT's 6-hour hold, ISP-flagged hosts) stay as they were.

Only the host device and Owners decide (routes are "owner"). A veto reverses whatever the decision did. The holds live
in core (adv_rules, adv_hold), so every fetch honours them.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import json, re, sqlite3, time
from collections import Counter, defaultdict
from datetime import datetime
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# ================================================================ search advisor: proposals from what went wrong
# The week's refusals, bot checks, dropped connections and slower answers, per host and per search service, made into
# proposals with their evidence, what they would cost in news and what they would save. Low-risk ones apply themselves
# and wait for the owner's review; the rest wait for the owner's choice.
ADV_EVERY = 3600                    # the advisor looks once an hour
ADV_DAYS = 7                        # the evidence: the last week
ADV_NOT_NOW_DAYS = 7                # "Not now" asks again after a week
ADV_REASK_X = 3                     # a "Never" or a veto is asked again only when the evidence has grown this many times
ADV_KINDS = {
    "routine": ("Always refuses", "Read it once a day", True),
    "new_refuser": ("Started refusing", "Pause it for a day", True),
    "service": ("Search service refusing", "Stop asking it for a week", False),
    "bing": ("Bing slowing down", "Smaller, slower Bing searches", True),
    "drop_hours": ("Connections drop at one hour", "No heavy pulls in that hour", False),
    "dead": ("Never answers", "Retire it", False),
}
# The choices a proposal takes as its value, the first the default.
ADV_VALUES = {"routine": [24, 12, 72, 168], "new_refuser": [1, 3, 7], "service": [7, 3, 14, 30],
              "bing": [{"fan": 6, "gap": 3}, {"fan": 8, "gap": 2}, {"fan": 4, "gap": 5}], "drop_hours": [None], "dead": [None]}
ADV_ROUTINE_DAYS, ADV_ROUTINE_PER_DAY = 3, 3
ADV_NEW_MIN, ADV_DROP_MIN, ADV_DEAD_DAYS = 3, 10, 5


def adv_value_label(kind, v):
    if kind == "routine":
        return {24: "once a day", 12: "twice a day", 72: "every 3 days", 168: "once a week"}.get(v, f"every {v} hours")
    if kind in ("new_refuser", "service"):
        return f"{v} day{'s' if v != 1 else ''}"
    if kind == "bing":
        return f"{v['fan']} searches, {v['gap']} s apart"
    return ""


def adv_scan(now=None):
    """The proposals the last week's evidence makes, open or not: [{id, kind, target, title, action, evidence, lost,
    saved, low_risk, values, value, n}]."""
    now = now or time.time()
    lo = now - ADV_DAYS * 86400
    day = lambda t: int(t // 86400)
    try:
        c = db()
        refs = c.execute("SELECT site, kind, t FROM refusals WHERE t >= ?", (lo - 7 * 86400,)).fetchall()
        net = c.execute("SELECT site, ok, err, t, ms FROM netlog WHERE t >= ? AND method != 'LOCAL'", (lo,)).fetchall()
        arts = c.execute("SELECT url FROM articles WHERE fetched >= ?", (lo,)).fetchall()
    except sqlite3.Error:
        refs, net, arts = [], [], []
    per_art = Counter(base_domain(host_of(u)) for (u,) in arts)
    reqs, oks, req_days = Counter(), Counter(), defaultdict(set)
    for site, ok, err, t, ms in net:
        reqs[site] += 1
        oks[site] += 1 if ok else 0
        req_days[site].add(day(t))
    ref_days, ref_n, ref_last, prior = defaultdict(set), Counter(), {}, set()
    for site, kind, t in refs:
        if t >= lo:
            ref_days[(site, kind)].add(day(t))
            ref_n[(site, kind)] += 1
            ref_last[(site, kind)] = max(ref_last.get((site, kind), 0), t)
        if t < now - 86400:
            prior.add(site)
    rules = adv_rules(True)
    held = rules.get("hosts") or {}
    out = []
    lost = lambda s: per_art.get(base_domain(s), 0)

    def add(kind, target, n, evidence, lost_, saved, extra=None):
        title, action, low = ADV_KINDS[kind]
        p = {"id": f"{kind}:{target}", "kind": kind, "target": target, "title": f"{title}: {target}", "action": action,
             "evidence": evidence, "lost": lost_, "saved": saved, "low_risk": low, "values": ADV_VALUES[kind],
             "value": ADV_VALUES[kind][0], "n": n, "at": now}
        p.update(extra or {})
        out.append(p)
    # A site that refuses as a rule, asked again and again.
    seen = set()
    for (site, kind), days in sorted(ref_days.items()):
        if kind not in ("challenge", "site_rule") or ipr_api(site) or site in held or site in seen:
            continue
        per_day = reqs[site] / ADV_DAYS
        if len(days) >= ADV_ROUTINE_DAYS and per_day >= ADV_ROUTINE_PER_DAY:
            seen.add(site)
            what = "a bot check" if kind == "challenge" else "a crawler refusal"
            add("routine", site, ref_n[(site, kind)],
                f"Showed {what} on {len(days)} of the last {ADV_DAYS} days ({ref_n[(site, kind)]} times); Piquet asks it about {per_day:.0f} times a day.",
                f"{lost(site)} articles this week came from it" if lost(site) else "No articles this week came from it",
                f"about {max(0, reqs[site] - ADV_DAYS)} requests a week")
    # A site that has started refusing today, that never did before.
    for site in sorted({s for (s, k) in ref_n}):
        if ipr_api(site) or site in held or site in seen or site in prior:
            continue
        today = sum(1 for s, k, t in refs if s == site and t >= now - 86400)
        if today >= ADV_NEW_MIN:
            add("new_refuser", site, today, f"Refused {today} times in the last day, after answering for the two weeks before.",
                f"{lost(site)} articles this week came from it" if lost(site) else "No articles this week came from it",
                "its refusals for a day, so it doesn't mark this address as a bot")
    # A search or data service refusing on several days.
    by_svc = defaultdict(set)
    svc_n = Counter()
    for (site, kind), days in ref_days.items():
        svc = ipr_api(site)
        if svc and svc not in ("bing.com", "ntfy.sh", "wormhole.app"):
            by_svc[(svc, site)] |= days
            svc_n[(svc, site)] += ref_n[(site, kind)]
    for (svc, site), days in sorted(by_svc.items()):
        if len(days) >= 3 and site not in held:
            other = " Bing News answers the searches meanwhile." if svc == "gdeltproject.org" else ""
            add("service", site, svc_n[(svc, site)], f"{svc} refused or limited Piquet on {len(days)} of the last {ADV_DAYS} days ({svc_n[(svc, site)]} times).{other}",
                "Searches it would answer go to the other service, which finds fewer old stories", "its refusals, and the waits after each")
    # Bing itself slowing down or refusing.
    bing = [r for r in refs if r[0].endswith("bing.com") and r[2] >= now - 86400]
    b_ms = [ms for site, ok, err, t, ms in net if site.endswith("bing.com") and ok and ms is not None]
    b_today = [ms for site, ok, err, t, ms in net if site.endswith("bing.com") and ok and ms is not None and t >= now - 86400]
    slow = len(b_today) >= 5 and len(b_ms) >= 10 and sorted(b_today)[len(b_today) // 2] > 2 * sorted(b_ms)[len(b_ms) // 2]
    if (len(bing) >= 2 or slow) and not (rules.get("bing") or {}).get("fan"):
        add("bing", "bing.com", len(bing) + (5 if slow else 0),
            (f"Bing asked Piquet to slow down {len(bing)} times in the last day." if bing else "") + (" Its answers took more than twice as long as usual." if slow else ""),
            "Each search finds a little less", "half the searches")
    # Dropped connections clustered at one hour on several days.
    drops = [(t, ) for site, ok, err, t, ms in net if not ok and IPR_DROP.search(str(err or "")) and not IPR_DNS.search(str(err or ""))]
    if len(drops) >= ADV_DROP_MIN:
        hrs = Counter(datetime.fromtimestamp(t, TZ).hour for (t,) in drops)
        h, k = hrs.most_common(1)[0]
        hdays = {day(t) for (t,) in drops if datetime.fromtimestamp(t, TZ).hour == h}
        if k >= 0.4 * len(drops) and len(hdays) >= 3 and h not in (rules.get("quiet_hours") or []):
            add("drop_hours", f"{h:02d}:00", k, f"{k} of {len(drops)} dropped connections this week fell between {h:02d}:00 and {h:02d}:59, on {len(hdays)} days.",
                "Heavy pulls (traces, tier 2, topics, social) wait an hour; briefs and news crawls go on", "the drops at that hour", {"hour": h})
    # A source that never answers.
    for site, n in sorted(reqs.items()):
        refused = any(s == site for (s, k) in ref_days)          # one that refuses is "always refuses" or "started refusing"
        if oks[site] == 0 and n >= 7 and len(req_days[site]) >= ADV_DEAD_DAYS and not ipr_api(site) and site not in held and not refused:
            add("dead", site, n, f"Failed all {n} reads on {len(req_days[site])} days this week.", "Nothing: it gave nothing this week",
                f"about {n} requests a week")
    return out


# ================================================================ search advisor: decisions, holds and vetoes
# The owner's choices (approve, not now, never, keep, veto) and what they put in place: holds on hosts, Bing's fan and
# gap, the hours kept clear of heavy pulls. A veto takes out whatever the decision did. Only the host and Owners decide.
def adv_decisions():
    return kv_get("adv_decisions") or {}


def adv_suppressed(p, d, now):
    """True while a decision still answers this proposal."""
    if not d:
        return False
    ch = d.get("choice")
    if ch in ("approve", "auto", "keep"):
        return True
    if ch == "not_now":
        return now < d.get("at", 0) + ADV_NOT_NOW_DAYS * 86400
    if ch in ("never", "veto"):
        return p["n"] < ADV_REASK_X * max(1, d.get("n", 1))
    return False


def adv_apply(p, value, now=None):
    """Put a proposal's change in place: a hold on a host, Bing's fan, a quiet hour."""
    now = now or time.time()
    r = dict(adv_rules(True))
    hosts = dict(r.get("hosts") or {})
    k = p["kind"]
    if k == "routine":
        hosts[p["target"]] = {"mode": "every", "hours": int(value or 24), "pid": p["id"], "at": now}
    elif k in ("new_refuser", "service"):
        hosts[p["target"]] = {"mode": "pause", "until": now + float(value or 1) * 86400, "pid": p["id"], "at": now}
    elif k == "dead":
        hosts[p["target"]] = {"mode": "retire", "pid": p["id"], "at": now}
    elif k == "bing":
        v = value if isinstance(value, dict) else ADV_VALUES["bing"][0]
        r["bing"] = {"fan": max(1, min(12, int(v.get("fan", 6)))), "gap": max(0.5, min(10.0, float(v.get("gap", 3)))), "pid": p["id"]}
    elif k == "drop_hours":
        r["quiet_hours"] = sorted(set((r.get("quiet_hours") or []) + [int(p.get("hour", 0))]))
    r["hosts"] = hosts
    adv_rules_set(r)


def adv_undo(p):
    """Take a proposal's change back out (a veto)."""
    r = dict(adv_rules(True))
    r["hosts"] = {h: v for h, v in (r.get("hosts") or {}).items() if v.get("pid") != p["id"]}
    if (r.get("bing") or {}).get("pid") == p["id"]:
        r.pop("bing", None)
    if p["kind"] == "drop_hours":
        r["quiet_hours"] = [h for h in (r.get("quiet_hours") or []) if h != int(p.get("hour", -1))]
    adv_rules_set(r)


def adv_clean(r, now):
    """Pauses that have run out are dropped from the rules."""
    hosts = {h: v for h, v in (r.get("hosts") or {}).items() if not (v.get("mode") == "pause" and v.get("until", 0) <= now)}
    if hosts != (r.get("hosts") or {}):
        adv_rules_set(dict(r, hosts=hosts))


def advisor_cycle(now=None, force=False):
    """Once an hour: the open proposals from the week's evidence; the low-risk ones apply themselves and wait for review."""
    now = now or time.time()
    if not force and now - (kv_get("adv_at") or 0) < ADV_EVERY:
        return None
    kv_set("adv_at", now)
    adv_clean(adv_rules(True), now)
    dec = adv_decisions()
    props = [p for p in adv_scan(now) if not adv_suppressed(p, dec.get(p["id"]), now)]
    auto = [p for p in props if p["low_risk"]]
    for p in auto:
        adv_apply(p, p["value"], now)
        dec[p["id"]] = {"choice": "auto", "value": p["value"], "by": "Piquet", "at": now, "auto": True, "reviewed": False, "n": p["n"], "p": p}
        record("system", "search advisor", "ok", f"Applied for you: {p['action'].lower()}, {p['target']}", p["evidence"])
    if auto:
        kv_set("adv_decisions", dec)
    kv_set("adv_open", [p for p in props if not p["low_risk"]])
    return {"open": len(props) - len(auto), "auto": len(auto)}


def adv_view(now=None):
    """What the Turnover Brief's Decisions tab shows: proposals to decide, changes applied for review, the history and
    the holds in place."""
    now = now or time.time()
    dec = adv_decisions()
    open_ = [p for p in (kv_get("adv_open") or []) if not adv_suppressed(p, dec.get(p["id"]), now)]
    review = [dict(d["p"], decided=d) for pid, d in dec.items() if d.get("auto") and not d.get("reviewed") and d.get("p")]
    hist = sorted(({"id": pid, **{k: v for k, v in d.items() if k != "p"}, "title": (d.get("p") or {}).get("title", pid),
                    "action": (d.get("p") or {}).get("action", ""), "kind": (d.get("p") or {}).get("kind", pid.split(":")[0])}
                   for pid, d in dec.items()), key=lambda x: -x.get("at", 0))[:60]
    for x in open_ + review:
        x["value_labels"] = [adv_value_label(x["kind"], v) for v in x["values"]]
    r = adv_rules()
    holds = [{"host": h, **v, "why": adv_hold(h, now) if v.get("mode") != "every" else f"read once every {v.get('hours')} hours"}
             for h, v in sorted((r.get("hosts") or {}).items())]
    return {"open": open_, "review": review, "history": hist, "holds": holds, "bing": r.get("bing"), "quiet_hours": r.get("quiet_hours") or [],
            "kinds": {k: {"title": v[0], "action": v[1], "low_risk": v[2]} for k, v in ADV_KINDS.items()}}


def adv_decide(items, by="owner", now=None):
    """The owner's choices: [{id, choice: approve | not_now | never | keep | veto, value}]. A veto reverses what the
    decision did, whoever made it. Returns the view."""
    now = now or time.time()
    dec = adv_decisions()
    open_ = {p["id"]: p for p in kv_get("adv_open") or []}
    for it in items or []:
        pid, ch = str(it.get("id") or ""), str(it.get("choice") or "")
        if ch not in ("approve", "not_now", "never", "keep", "veto"):
            raise ValueError(f"Unknown choice {ch}")
        cur = dec.get(pid) or {}
        p = open_.get(pid) or cur.get("p")
        if not p:
            raise ValueError("That proposal is no longer open.")
        if ch == "approve":
            v = it.get("value", p["value"])
            if v not in p["values"]:
                v = p["value"]
            adv_apply(p, v, now)
            dec[pid] = {"choice": "approve", "value": v, "by": by, "at": now, "auto": False, "n": p["n"], "p": p}
            record("system", "search advisor", "ok", f"{by} approved: {p['action'].lower()}, {p['target']}")
        elif ch == "keep":
            dec[pid] = dict(cur, choice="keep", reviewed=True, by_review=by, reviewed_at=now)
        elif ch == "veto":
            if cur.get("choice") in ("approve", "auto", "keep"):
                adv_undo(p)
            dec[pid] = {"choice": "veto", "by": by, "at": now, "auto": False, "n": p["n"], "p": p, "reviewed": True,
                        "was": cur.get("choice")}
            record("system", "search advisor", "ok", f"{by} vetoed: {p['action'].lower()}, {p['target']}; reversed")
        else:
            dec[pid] = {"choice": ch, "by": by, "at": now, "auto": False, "n": p["n"], "p": p}
    kv_set("adv_decisions", dec)
    return adv_view(now)


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
