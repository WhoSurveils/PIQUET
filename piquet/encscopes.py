"""The encyclopedia for area commands and groups: a weekly edition each, kept, drawn and sent like a theater's.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import json, math, os, re, threading, time, traceback
from collections import Counter
from datetime import datetime, timedelta
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.encyclopedia import *  # noqa: F401,F403
from piquet.encpages import *  # noqa: F401,F403
from piquet.encpages import _Ck  # noqa: F401

_SHARED = set(globals())


# ================================================================ owners: a theater, a command (c:<id>) or a group (g:<id>)
# A command's or group's editions are kept, listed, drawn, printed and sent by the same code as a theater's, under
# an owner id that says which: "c:indopacom", "g:nato". Built every Monday after the theaters' (whose editions the
# command's pages read), from what Piquet already holds: nothing is downloaded.
# "What the command said" dropped and "Ships at sea" folded into "Forces and ships in the area" (both were
# mostly blank most weeks); the command's own word stays on its dashboard.
SC_CMD_PAGES = [("numbers", "The command this week"), ("cstrip", "Theaters at a glance"), ("cposture", "U.S. posture"),
                ("cforces", "Forces and ships in the area"), ("map", "Map of the week"), ("ccost", "Cost and support")]
# Groupings that are a kind of country, not a body with members, meetings and votes.
GRP_ANALYTIC = {"nuclear powers"}
SC_GRP_PAGES = [("gmembers", "Members"), ("gnumbers", "The group this week"), ("gcompare", "Members compared"),
                ("gwhere", "Where it was in the news"), ("gmeet", "Meetings and votes"), ("ggave", "What members gave")]
SC_STRIP_WEEKS = 8
SC_SHIP_DAYS = 120          # days of the daily ships list kept
SC_MEET_RX = re.compile(r"\b(summit|meet(?:s|ing|ings)?|talks|ministers?|council|conference|session|vote[sd]?|resolution|veto\w*|communiqu\w*|declaration)\b", re.I)
SC_NOT_MEET_RX = re.compile(r"\bmeets?\s+(?:[\w'’-]+\s+){0,3}(?:quotas?|targets?|demands?|deadlines?|expectations?|criteria|standards?|goals?)\b", re.I)
SC_SAID_KINDS = [("Exercises", re.compile(r"\b(exercise|drill|training|train|maneuver|manoeuvre|live[- ]fire)\w*", re.I)),
                 ("Port visits", re.compile(r"\b(port visit|arrives?|arrival|departs?|pulls? into|moor\w*)\b", re.I)),
                 ("Leadership", re.compile(r"\b(command(er)?|change of command|visit\w*|meets?|secretary|general|admiral|leaders?)\b", re.I)),
                 ("Humanitarian", re.compile(r"\b(humanitarian|relief|disaster|rescue|medical|aid)\b", re.I))]


def sc_kind(owner):
    """("command", id), ("group", id) or ("theater", id) for an owner id."""
    o = str(owner or "")
    if o.startswith("c:"):
        return "command", o[2:]
    if o.startswith("g:"):
        return "group", o[2:]
    return "theater", o


def sc_command(cid):
    c = next((x for x in commands_all() if x["id"] == cid), None)
    return c if c and c.get("kind") == "area" else None


def sc_group(gid):
    return next((g for g in load_groups() if g["id"] == gid), None)


def sc_owners(only=None):
    """[(owner id, name, kind, thing)] for every area command and every watched group, or for those in only."""
    out = [(f"c:{c['id']}", c.get("short") or c["name"], "command", c) for c in commands_all() if c.get("kind") == "area"]
    w = set(watched_groups())
    out += [(f"g:{g['id']}", g["name"], "group", g) for g in load_groups() if g["id"] in w or (only and f"g:{g['id']}" in only)]
    return [o for o in out if not only or o[0] in only]


def sc_base(owner, name, kind, wid, start, end):
    return {"id": f"week-{wid}", "kind": "week", "scope": kind, "theater": owner, "name": name, "label": enc_label(start, end),
            "start": start, "end": end, "at": time.time(), "actors": [], "sides": {}, "errors": {}, "text": {}, "signals": {},
            "pictures": enc_pictures_on()}


def sc_part(ed, k, fn, empty):
    try:
        return fn()
    except Exception as e:
        ed["errors"][k] = str(e)[:200]
        log(f"encyclopedia: {ed['theater']} {k}: {e}")
        return empty


def sc_page(key, title, figs, on, why):
    return {"key": key, "title": title, "on": bool(on), "why": "" if on else why, "figures": figs[:10], "drawn": False}


# ================================================================ the ships list, kept day by day
def ships_keep(now=None):
    """Once a day: where each U.S. carrier and amphibious ship is listed, by command, for the Ships at sea page."""
    now = now or time.time()
    day = datetime.fromtimestamp(now, TZ).date().isoformat()
    kept = kv_get("ships_days") or {}
    if day in kept:
        return False
    try:
        rows = [x for x in dep_best(dep_all()) if x["force"] == "United States" and x["kind"] in ("carrier", "amphib")]
    except Exception as e:
        log(f"ships list: {e}")
        return False
    kept[day] = [{"what": x["what"], "kind": x["kind"], "where": x["where"], "cmd": command_of(x["where"]) or "", "asof": x.get("asof") or "",
                  "url": x.get("url") or ""} for x in rows]
    cut = (datetime.fromtimestamp(now, TZ).date() - timedelta(days=SC_SHIP_DAYS)).isoformat()
    kv_set("ships_days", {d: v for d, v in kept.items() if d >= cut})
    return True


def sc_ships_week(cid, start, ships_now):
    """{ship: {"kind", "url", "days": [where or None] x 7}}: the daily list kept for the week, and for days not kept,
    a ship whose report is dated that day."""
    days = [(datetime.fromtimestamp(start, TZ).date() + timedelta(days=i)).isoformat() for i in range(7)]
    kept = kv_get("ships_days") or {}
    out = {}
    for i, d in enumerate(days):
        for x in kept.get(d) or []:
            if x.get("cmd") == cid:
                s = out.setdefault(x["what"], {"kind": x["kind"], "url": x.get("url") or "", "days": [None] * 7})
                s["days"][i] = x["where"]
    for x in ships_now:
        a = (x.get("asof") or "")[:10]
        if a in days and (x["what"] not in out or out[x["what"]]["days"][days.index(a)] is None):
            s = out.setdefault(x["what"], {"kind": x["kind"], "url": x.get("url") or "", "days": [None] * 7})
            s["days"][days.index(a)] = x["where"]
    return out


# ================================================================ a command's edition
def sc_week_events(tid, a, b):
    """Distinct war events in the week for one theater, or for several at once (an event two theaters share is one
    event, so a command's count is taken over its theaters together, never their counts added)."""
    tids = [tid] if isinstance(tid, str) else list(tid)
    if not tids:
        return 0
    q = ",".join("?" * len(tids))
    r = db().execute(f"SELECT COUNT(DISTINCT eid) FROM battle WHERE theater IN ({q}) AND ts >= ? AND ts < ?", (*tids, a, b)).fetchone()
    return r[0] if r else 0


def sc_strip(ths, start):
    """Each theater: its level and its war events, week by week, the last SC_STRIP_WEEKS weeks ending with this one. A
    week before Piquet's first war event was held is None, not 0: nothing was recorded because nothing was watched."""
    first = db().execute("SELECT MIN(ts) FROM battle").fetchone()[0]
    out = []
    for t in ths:
        weeks = []
        for k in range(SC_STRIP_WEEKS - 1, -1, -1):
            a = start - k * 7 * 86400
            held = k == 0 or (first is not None and first <= a)
            weeks.append((datetime.fromtimestamp(a, TZ).isocalendar()[1], sc_week_events(t["id"], a, a + 7 * 86400) if held else None))
        cross = t.get("home") and t.get("home") != t.get("_cid", t.get("home"))
        out.append({"id": t["id"], "name": t["name"] + (f" (cross-command; counted in {t['home'].upper()})" if cross else ""), "level": t.get("level") or "",
                    "weeks": weeks, "cross": bool(cross)})
    out.sort(key=lambda t: (-(t["weeks"][-1][1] or 0), t["name"]))
    return out


def sc_said(cid, start, end):
    """What the command published in the week (DVIDS, its feed), by day and by kind, and its newest posture hearing."""
    s = com_said(cid)
    items = [x for x in s.get("official") or [] if start <= (x.get("ts") or 0) < end]
    daily = [0] * 7
    kinds = Counter()
    for x in items:
        daily[min(6, max(0, int((x["ts"] - start) // 86400)))] += 1
        kinds[next((k for k, rx in SC_SAID_KINDS if rx.search(x.get("title") or "")), "Other")] += 1
    hs = [h for h in (posture_for(cid).get("hearings") or [])]
    return {"items": [{"title": x.get("title") or "", "url": x.get("url") or "", "ts": x.get("ts") or 0, "src": x.get("src") or "",
                       "thumb": x.get("thumb") or "", "by": x.get("by") or ""} for x in items][:40],
            "daily": daily, "kinds": kinds.most_common(), "dvids": sum(1 for x in items if x.get("src") == "DVIDS"),
            "leader": s.get("leader") or {}, "hearing": ({"title": hs[0].get("title") or "", "url": hs[0].get("url") or "", "date": hs[0].get("date") or "",
                                                         "chamber": hs[0].get("chamber") or ""} if hs else None)}


def sc_costs(ths, wid):
    """Each theater's cost lines from its edition of the same week: [(theater, figure, value, source, url)]."""
    out, seen = [], set()
    for t in ths:
        try:
            ted = enc_get(t["id"], f"week-{wid}")
        except LookupError:
            continue
        try:
            D = EncData(ted)
            national = {x.get("label") for x in D.parts.get("spending") or [] if x.get("label")}
            rows = [r for r in ep_sources_cost(D) if r[0] not in national][:4]
            for f, v, s, u in rows:
                if (f, v) in seen:          # the same theater cost, held by two overlapping command areas
                    continue
                seen.add((f, v))
                out.append((t["name"], f, v, s, u))
        except Exception as e:
            log(f"encyclopedia: costs of {t['id']}: {e}")
    return out


def enc_build_cmd(c, wid, start, end):
    """One area command's weekly edition, kept: its theaters added up, U.S. posture and forces, ships, what it said."""
    cid = c["id"]
    ed = sc_base(f"c:{cid}", c.get("short") or c["name"], "command", wid, start, end)
    ed["full_name"] = c["name"]
    ths = com_theaters(cid)
    # A theater across commands (the sea lanes: Gulf, Hormuz, Red Sea) is listed in each, marked, and counted only in
    # its home command, so no command's totals take another's events.
    tids = [t["id"] for t in ths if t.get("home", cid) == cid]
    ed["theaters_ids"] = tids
    ed["cross"] = [{"id": t["id"], "name": t["name"], "home": t["home"]} for t in ths if t.get("home", cid) != cid]
    ed["signals"] = sc_part(ed, "signals", lambda: enc_signals(tids, start, end) if tids else {}, {})
    if any("Taiwan" in (t.get("countries") or []) for t in ths):
        ed["pla"] = sc_part(ed, "pla", lambda: enc_pla(start, end), [])
        ed["js"] = sc_part(ed, "js", lambda: enc_js(start, end), [])
    strikes, seen = [], set()
    for t in load_theaters():
        if t["id"] in tids:
            for s in sc_part(ed, "strikes", lambda t=t: enc_strikes(t, start, end), []):
                k = (s.get("place"), s.get("day"), s.get("headline"))
                if k not in seen:
                    seen.add(k)
                    strikes.append(s)
    ed["strikes"] = strikes
    ed["n_events"] = sc_week_events(tids, start, end)
    ed["strip"] = sc_part(ed, "theaters", lambda: sc_strip([dict(t, _cid=cid) for t in ths], start), [])
    f = sc_part(ed, "forces", lambda: com_forces(cid), {"us": {}, "others": []})
    us = f.get("us") or {}
    ed["us"] = {"active": us.get("active", 0), "guard": us.get("guard", 0), "has_guard": us.get("has_guard", False),
                "rows": [{"where": r["where"], "active": r["active"]} for r in us.get("rows") or [] if r.get("active")][:30],
                "ships": [{k: s.get(k) for k in ("what", "kind", "where", "asof", "url", "crew")} for s in us.get("ships") or []],
                "news": (us.get("news") or [])[:8], "news_srcs": (us.get("news_srcs") or [])[:12], "asof": dep_asof().get("DMDC") or "",
                "total": us.get("total", 0), "posts": sc_fold_posts(us.get("posts") or []),
                "announced": [{k: a.get(k) for k in ("count", "words", "src", "url", "published", "item", "where")} for a in us.get("announced") or []][:12]}
    ed["others"] = [{k: x.get(k) for k in ("force", "country", "troops", "ships", "official", "reported", "post_srcs", "reported_srcs")} for x in f.get("others") or []][:12]
    ed["figs_asof"] = sc_figs_asof()
    ed["ships_week"] = sc_part(ed, "ships", lambda: sc_ships_week(cid, start, ed["us"]["ships"]), {})
    ed["said"] = sc_part(ed, "said", lambda: sc_said(cid, start, end), {})
    ed["costs"] = sc_part(ed, "costs", lambda: sc_costs(ths, wid), [])
    prev = enc_prev(ed["theater"], start)
    ed["prev"] = prev["id"] if prev else None
    S = ed["signals"]
    lead = [k for k in ENC_LEAD if k in S]
    P, sd = ed["us"], ed["said"]
    ed["pages"] = [
        sc_page("numbers", SC_CMD_PAGES[0][1], [_fig(k, S[k]["week"], S[k]["prev"]) for k in lead], len(lead) >= 3, "Fewer than three figures for the week."),
        sc_page("cstrip", SC_CMD_PAGES[1][1], [_fig(t["name"], t["weeks"][-1][1], t["weeks"][-2][1]) for t in ed["strip"]], bool(ed["strip"]), "No War Room theater in this command."),
        sc_page("cposture", SC_CMD_PAGES[2][1], [_fig(p["where"], p["total"], src=" + ".join(b["basis"] for b in p["bases"] if b["counted"])) for p in P["posts"][:10]],
                len(P["posts"]) >= 2, "Troop counts for fewer than two places."),
        sc_page("cforces", SC_CMD_PAGES[3][1], [_fig("United States, counted place by place", P["total"])] + [_fig(x["force"], x["troops"]) for x in ed["others"][:8] if x["troops"]]
                + [_fig(k, sum(1 for d in v["days"] if d)) for k, v in ed["ships_week"].items()],
                bool(P["total"] or ed["others"] or ed["ships_week"]), "No forces counted and no carrier or amphibious ship listed in this command."),
        sc_page("map", SC_CMD_PAGES[4][1], [_fig(s["place"], s["headline"]) for s in strikes[:10]], len(strikes) >= 3, "Fewer than three strikes at a named place."),
        sc_page("ccost", SC_CMD_PAGES[5][1], [_fig(f"{a}: {b}", v) for a, b, v, _, _ in ed["costs"][:10]], bool(ed["costs"]), "No costs, aid or spending in its theaters' editions."),
    ]
    sc_part(ed, "drawing", lambda: enc_draw(ed), 0)
    enc_keep(ed)
    return ed


# ================================================================ a group's edition
def sc_grp_rx(g):
    rxs = [r for r in (g.get("_nrx"), g.get("_arx")) if r]
    return lambda t: any(r.search(t or "") for r in rxs)


def sc_country_rx(names):
    return {c: re.compile(r"\b" + re.escape(c) + r"\b", re.I) for c in names}


def sc_grp_reports(g, start, end, bins=None):
    """The reports whose headline names the group, in the span and the same span before: by day (or by the bins given,
    a month's weeks), outlets, the members they name, the meetings they report and the newest headlines. From the
    articles Piquet keeps."""
    says = sc_grp_rx(g)
    span = end - start
    rows = [r for r in db().execute("SELECT published, source, title, url FROM articles WHERE published >= ? AND published < ? ORDER BY published",
                                    (start - span, end)).fetchall() if says(r[2])]
    wk = [r for r in rows if r[0] >= start]
    pv = [r for r in rows if r[0] < start]
    edges = bins or [start + i * 86400 for i in range(7)]
    daily = [0] * len(edges)
    for r in wk:
        daily[max([i for i, e in enumerate(edges) if r[0] >= e] or [0])] += 1
    crx = sc_country_rx(sorted(g.get("_members") or []))
    named, last = Counter(), {}
    for r in wk:
        for c, rx in crx.items():
            if rx.search(r[2]):
                named[c] += 1
                last[c] = {"title": r[2][:200], "url": r[3] or "", "source": r[1] or "", "ts": r[0]}
    # A meeting headline names the group itself (its name or acronym, not its topic words) and a meeting word; a
    # member meeting a quota is not a meeting of the group.
    own = [g.get("name") or ""] + list(g.get("acronyms") or [])
    grx = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(x) for x in own if x) + r")(?![\w-])", re.I) if any(own) else None
    meets, mseen = [], set()
    for r in wk:
        k = re.sub(r"\W+", " ", r[2].lower())[:60]
        if SC_MEET_RX.search(r[2]) and not SC_NOT_MEET_RX.search(r[2]) and (grx is None or grx.search(r[2])) and k not in mseen:
            mseen.add(k)
            meets.append({"title": r[2][:200], "url": r[3] or "", "source": r[1] or "", "ts": r[0]})
    days_held = len({datetime.fromtimestamp(r[0], TZ).date() for r in pv}) if not bins else len(bins)
    return {"week": len(wk), "prev": len(pv) if pv else None, "prev_days": days_held, "daily": daily, "outlets": len({r[1] for r in wk}),
            "named": named.most_common(12), "named_last": last, "meetings": meets[:12],
            "heads": [{"title": r[2][:200], "url": r[3] or "", "source": r[1] or "", "ts": r[0]} for r in wk[-8:]][::-1]}


def sc_compare(members):
    """Members' military spending as a share of GDP, latest year SIPRI gives, each with where to check it."""
    from piquet.balance import bal_latest, bal_recent  # imported when called: defined later
    out = []
    for c in sorted(members):
        try:
            x = bal_latest(c, "gdp_share")
        except Exception:
            x = None
        if x and x.get("value") is not None and bal_recent(x["year"]):
            out.append({"country": c, "value": round(float(x["value"]), 2), "year": x["year"], "url": (x.get("proof") or {}).get("url") or ""})
    out.sort(key=lambda r: -r["value"])
    return out


# A group whose own institutions give aid as a donor of their own: counted apart, never as a member.
GRP_OWN_BODY = {"eu": ("EU (Commission and Council)", "EU institutions (Commission and Council)")}


def sc_gave(members, gid=""):
    """Aid to Ukraine by the members (Kiel), summed over every member's row in the whole tracker before any top-N
    the total, the members with no record (never zero), the group's own institutions apart, US$ bn as Kiel's
    dollar sheet gives them, with its release and how many members it covers."""
    from piquet.balance import aid_kiel_view  # imported when called: defined later
    from piquet.proseagg import aggregate
    K = aid_kiel_view("Ukraine", limit=None)
    if not K:
        return None
    rows = [{"donor": d["donor"], "committed": round(d["committed"] / 1000, 1), "given": round(d["allocated"] / 1000, 1),
             "url": (d.get("proof") or {}).get("url", "")} for d in K["donors"]]
    agg = aggregate(rows, members, keys=("committed", "given"), name="donor", unit="US$ bn")
    if not agg["rows"]:
        return None
    out = {"to": "Ukraine", "rows": agg["rows"], "total": {k: round(v, 1) for k, v in agg["total"].items()}, "unit": "US$ bn",
           "missing": agg["missing"], "n_members": agg["n_members"], "n_counted": agg["n_counted"], "release": K.get("release", ""),
           "sheet": "Country Summary ($)", "n_donors": K.get("n", len(rows))}
    own = GRP_OWN_BODY.get(gid)
    if own:
        b = next((r for r in rows if r["donor"] == own[0]), None)
        if b:
            out["apart"] = dict(b, donor=own[1])
    return out


def sc_unsc_week(start, end):
    from piquet.signals import unsc_meetings  # imported when called: defined later
    a, b = datetime.fromtimestamp(start, TZ).date().isoformat(), datetime.fromtimestamp(end - 1, TZ).date().isoformat()
    try:
        return [m for m in unsc_meetings(None) if a <= m["day"] <= b]
    except Exception:
        return []


def enc_build_grp(g, wid, start, end):
    """One group's weekly edition, kept: its members, its week in the news, spending compared, meetings, aid given."""
    ed = sc_base(f"g:{g['id']}", g["name"], "group", wid, start, end)
    members = sorted(g.get("_members") or g.get("members") or [])
    ed["members"] = members
    ed["roster"] = grp_roster(g)
    ed["gid"] = g["id"]
    ed["analytic"] = g.get("kind") in GRP_ANALYTIC
    R = ed["reports"] = sc_part(ed, "reports", lambda: sc_grp_reports(g, start, end), {})
    ed["n_events"] = R.get("week", 0)
    ed["signals"] = {"reports": {"week": R.get("week", 0), "prev": R.get("prev"), "prev_days": R.get("prev_days", 0), "days": 7, "daily": R.get("daily") or []}} if R else {}
    ed["compare"] = sc_part(ed, "compare", lambda: sc_compare(members), [])
    ed["gave"] = sc_part(ed, "gave", lambda: sc_gave(set(members), g["id"]), None)
    ed["unsc"] = sc_part(ed, "unsc", lambda: sc_unsc_week(start, end), []) if g["id"] == "un" else []
    prev = enc_prev(ed["theater"], start)
    ed["prev"] = prev["id"] if prev else None
    named = R.get("named") or []
    ed["pages"] = [
        sc_page("gmembers", SC_GRP_PAGES[0][1], [_fig("Members", len(members))], len(members) >= 2, "Fewer than two members."),
        sc_page("gnumbers", SC_GRP_PAGES[1][1], [_fig("Reports naming it", R.get("week", 0), R.get("prev")), _fig("Outlets", R.get("outlets", 0))],
                R.get("week", 0) >= 3, "Fewer than three reports named it that week."),
        sc_page("gcompare", SC_GRP_PAGES[2][1], [_fig(r["country"], r["value"], src=f"SIPRI {r['year']}", unit="% of GDP") for r in ed["compare"][:10]],
                len(ed["compare"]) >= 3, "Spending for fewer than three members."),
        sc_page("gwhere", SC_GRP_PAGES[3][1], [_fig(c, n) for c, n in named[:10]], len(named) >= 2, "Fewer than two members named in its reports."),
        sc_page("gmeet", SC_GRP_PAGES[4][1], [_fig(datetime.fromtimestamp(m["ts"], TZ).strftime("%a %-d"), m["title"]) for m in (R.get("meetings") or [])[:8]],
                bool(R.get("meetings") or ed["unsc"]) and not ed["analytic"],
                "An analytic grouping, not an organization: no meetings or votes of its own." if ed["analytic"] else "No meeting or vote reported that week."),
        sc_page("ggave", SC_GRP_PAGES[5][1], [_fig(r["donor"], r["given"], r["committed"], "Kiel") for r in ((ed["gave"] or {}).get("rows") or [])[:10]],
                bool(ed["gave"]), "No member's aid in the Kiel tracker."),
    ]
    sc_part(ed, "drawing", lambda: enc_draw(ed), 0)
    enc_keep(ed)
    return ed


# ================================================================ a command's or group's monthly edition
def sc_month_base(owner, name, kind, ym, weeks):
    last = weeks[-1]
    m0 = datetime.strptime(ym + "-01", "%Y-%m-%d")
    ed = {"id": f"month-{ym}", "kind": "month", "scope": kind, "theater": owner, "name": name,
          "label": f"{m0:%B %Y} ({len(weeks)} week{'s' if len(weeks) != 1 else ''})", "start": weeks[0]["start"], "end": last["end"], "at": time.time(),
          "actors": [], "sides": {}, "errors": {}, "text": {},
          "weeks": [{"id": w["id"], "week": datetime.fromtimestamp(w["start"], TZ).isocalendar()[1], "start": w["start"]} for w in weeks]}
    prev = next((e for e in enc_list(owner) if e["kind"] == "month" and e["end"] <= ed["start"]), None)
    ed["prev"] = prev["id"] if prev else None
    return ed, last


def sc_figs_asof():
    """When the saved official figures were last read, and each source's own date, for the page's notice: read from
    what Piquet holds, never the network. {"at": "2026-12-07", "src": [(name, its date), ...]}."""
    off = kv_get("dep_off") or {}
    ats = [off.get(k) for k in ("dmdc_at", "un_at", "nato_at", "usni_at") if off.get(k)]
    names = (("DMDC", "dmdc_asof"), ("UN Peacekeeping", "un_asof"), ("NATO", "nato_asof"), ("USNI", "usni_asof"))
    return {"at": datetime.fromtimestamp(max(ats), TZ).date().isoformat() if ats else "",
            "src": [(n, off[k]) for n, k in names if off.get(k)]}


def sc_figs_asof_line(fa):
    """'Figures included as of 7 Dec 2026.' and, given sources, '... Published: DMDC 1 Sep 2026, ...'; "" for an
    edition built before editions kept the date."""
    if not (fa or {}).get("at"):
        return ""
    def day(v):
        return datetime.strptime(v, "%Y-%m-%d").strftime("%-d %b %Y") if len(v) == 10 else datetime.strptime(v, "%Y-%m").strftime("%b %Y")
    pub = ", ".join(f"{n} {day(v)}" for n, v in fa.get("src") or [])
    return f"Figures included as of {day(fa['at'])}." + (f" Published: {pub}." if pub else "")


def sc_un_current(cid, others):
    """The United Nations' posts as last saved from the UN's own figures (no read of the network), in place of the
    week's copy: the UN revises a month's figures after it publishes them, and the page prints the newest saved."""
    try:
        now = next((x for x in com_forces(cid).get("others") or [] if x.get("force") == "United Nations"), None)
    except Exception:
        return others
    if not now:
        return others
    now = {k: now.get(k) for k in ("force", "country", "troops", "ships", "official", "reported", "post_srcs", "reported_srcs")}
    out = [now if x.get("force") == "United Nations" else x for x in others]
    return out if any(x.get("force") == "United Nations" for x in others) else others


def sc_month_cmd(c, ym, weeks):
    """A command's month from its weeks: figures summed week by week, the newest week's posture and forces, each ship
    where it was last listed each week, everything the command published, and the newest costs."""
    owner = f"c:{c['id']}"
    ed, last = sc_month_base(owner, c.get("short") or c["name"], "command", ym, weeks)
    prev_ym = (datetime.strptime(ym + "-01", "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m")
    before = enc_weeks_of(owner, prev_ym)
    sig = {}
    for k in sorted({k for w in weeks for k in (w.get("signals") or {})}):
        daily = [((w.get("signals") or {}).get(k) or {}).get("week") for w in weeks]
        pv = [v for v in (((w.get("signals") or {}).get(k) or {}).get("week") for w in before) if v is not None]
        sig[k] = {"week": round(sum(v for v in daily if v), 1), "prev": round(sum(pv), 1) if pv else None, "prev_days": len(pv),
                  "days": sum(1 for v in daily if v is not None), "daily": daily}
    strikes, sp = [], set()
    for w in weeks:
        for s in w.get("strikes") or []:
            if (s.get("place"), s.get("day")) not in sp:
                sp.add((s.get("place"), s.get("day")))
                strikes.append(s)
    ships = {}
    for i, w in enumerate(weeks):
        for what, s in (w.get("ships_week") or {}).items():
            x = ships.setdefault(what, {"kind": s["kind"], "url": s.get("url") or "", "days": [None] * len(weeks)})
            seen_ = [d for d in s["days"] if d]
            x["days"][i] = seen_[-1] if seen_ else None
    items = [x for w in weeks for x in (w.get("said") or {}).get("items") or []]
    kinds = Counter()
    for w in weeks:
        for k, v in (w.get("said") or {}).get("kinds") or []:
            kinds[k] += v
    ed.update(signals=sig, strikes=strikes, n_events=sum(w.get("n_events") or 0 for w in weeks), strip=last.get("strip") or [],
              us=last.get("us") or {}, others=sc_un_current(c["id"], last.get("others") or []), figs_asof=sc_figs_asof(), ships_week=ships, costs=last.get("costs") or [],
              said={"items": items[:60], "daily": [len((w.get("said") or {}).get("items") or []) for w in weeks], "kinds": kinds.most_common(),
                    "dvids": sum((w.get("said") or {}).get("dvids", 0) for w in weeks), "leader": (last.get("said") or {}).get("leader") or {},
                    "hearing": (last.get("said") or {}).get("hearing")},
              pla=[], js=[])           # Taiwan's daily reports stay on the theater's month; a command's numbers are its weeks
    ed["pages"] = [dict(p, drawn=False) for p in last.get("pages") or []]
    for p in ed["pages"]:
        p["on"] = {"numbers": len(sig) >= 3, "map": len(strikes) >= 3, "cships": bool(ships), "csaid": bool(items or ed["said"]["hearing"])}.get(p["key"], p["on"])
    return ed


def sc_month_grp(g, ym, weeks):
    """A group's month, read again from the headlines over the whole month, its weeks as its bars."""
    owner = f"g:{g['id']}"
    ed, last = sc_month_base(owner, g["name"], "group", ym, weeks)
    ed["analytic"] = g.get("kind") in GRP_ANALYTIC
    bins = [w["start"] for w in weeks]
    R = ed["reports"] = sc_part(ed, "reports", lambda: sc_grp_reports(g, ed["start"], ed["end"], bins), {})
    ed.update(gid=g["id"], members=sorted(g.get("_members") or []) or last.get("members") or [], roster=grp_roster(g), compare=last.get("compare") or [], gave=last.get("gave"),
              unsc=[u for w in weeks for u in w.get("unsc") or []], n_events=R.get("week", 0),
              signals={"reports": {"week": R.get("week", 0), "prev": R.get("prev"), "prev_days": R.get("prev_days", 0), "days": len(bins), "daily": R.get("daily") or []}})
    ed["pages"] = [dict(p, drawn=False) for p in last.get("pages") or []]
    for p in ed["pages"]:
        p["on"] = {"gnumbers": R.get("week", 0) >= 3, "gwhere": len(R.get("named") or []) >= 2,
                   "gmeet": bool(R.get("meetings") or ed["unsc"]) and not last.get("analytic")}.get(p["key"], p["on"])
    return ed


def sc_build_months(ym, only=None):
    """Every area command's and watched group's monthly edition, from its weekly editions kept. Returns (made, [failed])."""
    made, fails = 0, []
    for owner, name, kind, x in sc_owners(only):
        weeks = enc_weeks_of(owner, ym)
        if not weeks:
            continue
        try:
            ed = (sc_month_cmd if kind == "command" else sc_month_grp)(x, ym, weeks)
            sc_part(ed, "drawing", lambda: enc_draw(ed), 0)
            enc_keep(ed)
            made += 1
        except Exception as e:
            fails.append(name)
            record("encyclopedia", owner, "fail", f"Monthly PROSE Reports for {name} could not be built: {e}", traceback.format_exc())
    return made, fails


def sc_build_all(wid, start, end, only=None):
    """Every area command's and watched group's edition for a week (or those in only). Returns (made, [failed])."""
    made, fails = 0, []
    for owner, name, kind, x in sc_owners(only):
        ENC["step"] = name
        try:
            (enc_build_cmd if kind == "command" else enc_build_grp)(x, wid, start, end)
            made += 1
        except Exception as e:
            fails.append(name)
            record("encyclopedia", owner, "fail", f"PROSE Reports for {name} could not be built: {e}", traceback.format_exc())
    return made, fails


# ================================================================ the command pages
def sc_nice_unit(top, marks=60):
    for u in (1, 10, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000):
        if top / u <= marks:
            return u
    return 100000


def lay_cmd_strip(D, no):
    """Theater strip: one row a theater, its level and its war events week by week."""
    rows = (D.ed.get("strip") or [])[:9]
    if not rows:
        raise EncSkip("No theaters.")
    top = max([c for t in rows for _, c in t["weeks"] if c is not None] + [1])
    lvc = {"FLASH": EP_ALERT, "IMMEDIATE": EP_ACC, "PRIORITY": "#7A869A"}

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 50, f"Each theater in {D.name}: its war events each week, the last {SC_STRIP_WEEKS} weeks, this week last."
                      + (" Outlined weeks came before Piquet held any." if any(c is None for t in rows for _, c in t["weeks"]) else ""), 18, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 70
        rh = min(104, (EP_H - 90 - y) / len(rows))
        for i, t in enumerate(rows):
            yy = y + i * rh
            o.append(f'<rect x="36" y="{yy:.1f}" width="{EP_W - 72}" height="{rh - 8:.1f}" rx="6" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}" stroke="{EP_LINE}"/>')
            g, _ = ep_fit(52, yy + 10, 250, rh - 50, t["name"], 22, 800, EP_INK, maxlines=2)
            o.append(g)
            now_, prev_ = t["weeks"][-1][1] or 0, t["weeks"][-2][1]
            o.append(ep_tx(52, yy + rh - 22, f"{now_:,} event{'' if now_ == 1 else 's'} · " + (f"{'+' if now_ >= prev_ else ''}{now_ - prev_:,} on the week before" if prev_ is not None
                                                                                       else "first week held, nothing earlier to compare"), 13, 600, EP_MUTED, font=EP_GN))
            if t["level"]:
                o.append(ep_chip(318, yy + (rh - 8) / 2 - 15, 112, 30, lvc.get(t["level"], "#A9B3C1"), t["level"], 12))
            bx, bw, bh = 450, (EP_W - 36 - 16 - 450) / SC_STRIP_WEEKS, rh - 40
            for j, (wk, c) in enumerate(t["weeks"]):
                if c is None:                   # not held: an empty outline, never a bar of nothing
                    o.append(f'<rect x="{bx + j * bw + 3:.1f}" y="{yy + 8:.1f}" width="{bw - 6:.1f}" height="{bh:.1f}" rx="2" fill="none" stroke="{EP_LINE}" stroke-dasharray="3 3"/>')
                    if i == len(rows) - 1:
                        o.append(ep_tx(bx + j * bw + bw / 2, yy + rh - 10, f"W{wk}", 11, 700, EP_MUTED, "middle", EP_GN))
                    continue
                hh = max(2, bh * c / top)
                o.append(f'<rect x="{bx + j * bw + 3:.1f}" y="{yy + 8 + bh - hh:.1f}" width="{bw - 6:.1f}" height="{hh:.1f}" rx="2" fill="{EP_ACC if j == SC_STRIP_WEEKS - 1 else "#9DB2C9"}"/>')
                if i == len(rows) - 1:
                    o.append(ep_tx(bx + j * bw + bw / 2, yy + rh - 10, f"W{wk}", 11, 700, EP_MUTED, "middle", EP_GN))
        return "".join(o)
    src = [(f"{t['name']}, war events week {wk}", f"{c:,}", "Piquet's war events (GDELT and outlets)", "") for t in rows for wk, c in t["weeks"][-2:] if c is not None]
    return ep_frame_house(D, f"{D.name}: theaters at a glance", body, "Piquet's war events for each theater, counted week by week; levels as the War Room set them.", no), src


SC_POSTS_KEPT = 30      # the places an edition keeps by name; the rest are kept as one row, so the parts add up


def sc_fold_posts(posts, n=SC_POSTS_KEPT):
    """The posts an edition keeps: the largest n - 1 by name and every other place as one row, each basis added over
    them, so the printed parts still add up to the total."""
    if len(posts) <= n:
        return posts
    rest = posts[n - 1:]
    by, asof = Counter(), {}
    for p in rest:
        for b in p["bases"]:
            if b["counted"]:
                by[b["basis"]] += b["count"]
                asof[b["basis"]] = max(asof.get(b["basis"], ""), b.get("asof") or "")
    bases = [{"basis": k, "label": DEP_BASES[k], "count": by[k], "approx": False, "who": "DMDC" if k == "assigned" else "the sources of each place",
              "asof": asof.get(k, ""), "official": True, "crew": k == "afloat", "url": DMDC_PAGE if k == "assigned" else "", "counted": True}
             for k in DEP_BASES if by[k]]
    return posts[:n - 1] + [{"force": "United States", "where": f"{len(rest)} other places", "total": sum(p.get("total") or 0 for p in rest),
                             "bases": bases, "status": "single", "check": DEP_CHECK["single"], "reason": ""}]


def sc_posts(P):
    """A kept edition's U.S. posts by place: the bases kept since A5, or for an older edition its DMDC rows as assigned only.
    An edition kept before its places were folded (the first 30 only) gets the rest back as one DMDC row when the
    places it dropped are DMDC's assigned counts, so its parts add up to its total."""
    if P.get("posts"):
        posts = P["posts"]
        gap = (P.get("total") or 0) - sum(p.get("total") or 0 for p in posts)
        asg = sum(b["count"] for p in posts for b in p["bases"] if b["counted"] and b["basis"] == "assigned")
        if gap > 0 and (P.get("active") or 0) - asg == gap:
            posts = posts + [{"force": "United States", "where": "other places DMDC counts", "total": gap, "status": "single", "check": DEP_CHECK["single"], "reason": "",
                              "bases": [{"basis": "assigned", "label": DEP_BASES["assigned"], "count": gap, "approx": False, "who": "DMDC",
                                         "asof": P.get("asof") or "", "official": True, "crew": False, "url": DMDC_PAGE, "counted": True}]}]
        return posts
    return [{"force": "United States", "where": r["where"], "total": r["active"], "status": "single", "check": DEP_CHECK["single"], "reason": "",
             "bases": [{"basis": "assigned", "label": DEP_BASES["assigned"], "count": r["active"], "approx": False, "who": "DMDC", "asof": P.get("asof") or "",
                        "official": True, "crew": False, "url": DMDC_PAGE, "counted": True}]} for r in P.get("rows") or [] if r.get("active")]


from piquet.proseforce import STATUS_WORD  # noqa: E402  (pure rules, no imports of its own)


def sc_posts_sum(posts):
    """What a command's total is made of: each basis's counted figures added over its places, so the parts add up to the total."""
    tot = Counter()
    for p in posts:
        for b in p["bases"]:
            if b["counted"]:
                tot[b["basis"]] += b["count"]
    return [(k, tot[k]) for k in DEP_BASES if tot[k]]


def sc_posts_src(posts):
    """Every basis of every place as a source line, with who gave it and where to check it."""
    return [(f"U.S. {b['label'].lower()}, {p['where']}", f"{b.get('qual', 'about ' if b['approx'] else '')}{b['count']:,}{b.get('civ', '')}" + ("" if b["counted"] else " (not added)"),
             b["who"] + (f", {b['asof']}" if b["asof"] else ""), b["url"]) for p in posts for b in p["bases"]]


SC_POSTS_FOOT = ("Assigned: DMDC personnel by country, which leaves out units on rotation; rotational, deployed and total present: "
                 "official statements, as published or reported; afloat: the class crew size of each ship listed. No troops added twice.")


def sc_presence(cid):
    """presence.json's places for a command: a known U.S. presence that no count Piquet holds covers (V5)."""
    from piquet.military import presence_places  # imported when called: defined later
    return presence_places(cid)


def sc_posture_lead(name, total, parts, P, pres):
    """The posture headline (V5): what was counted, by basis, never "troops in X"; and a note whenever a basis is
    missing (no rotational, deployed or total-present figure) or a known presence has no count."""
    word = lambda k: "assigned" if k == "assigned" else DEP_BASES[k].lower()
    made = ", ".join(f"{n:,} {word(k)}" + (f" (DMDC, {P['asof']})" if k == "assigned" and P.get("asof") else "") for k, n in parts)
    lead = (f"Counted in {name}: {made}" + (f"; {total:,} in all." if len(parts) > 1 else ".")) if made else f"{total:,} U.S. troops counted in {name}."
    if P.get("has_guard") and P.get("guard"):
        lead += f" Also {P.get('guard', 0):,} Guard and Reserve assigned."
    have = {k for k, _ in parts}
    if not have & {"rotational", "deployed", "present"}:
        lead += " No rotational or deployed count is held here, so the presence is larger than this."
    elif pres:
        lead += " Some places have a presence with no count; they are listed below."
    return lead


def lay_cmd_posture(D, no):
    """U.S. posture: a numbered pin at each country with U.S. troops counted, each place's total and every basis behind it;
    the places known to have a presence but no count, from presence.json, as "present, not counted" (V5)."""
    P = D.ed.get("us") or {}
    posts = sc_posts(P)
    rows = [(r, ep_country_point(r["where"])) for r in posts]
    rows = [(r, p) for r, p in rows if p][:10]
    if len(rows) < 2:
        raise EncSkip("Troop counts for fewer than two places on the map.")
    pts = [p for _, p in rows]
    total = P.get("total") or sum(r["total"] for r in posts)
    parts = sc_posts_sum(posts)
    pres = sc_presence(D.tid.split(":")[-1])[:3]

    def body(y):
        o = []
        g, h = ep_fit(36, y, EP_W - 72, 70, sc_posture_lead(D.name, total, parts, P, pres), 18, 700, EP_INK, maxlines=3)
        o.append(g)
        mx, my, mw, mh = 36, y + 80, EP_W - 72, 470 - 44 * len(pres)
        box = ep_fit_box(pts, mw, mh, (6.0, 4.0))
        m, proj, _ = ep_map(box, mx, my, mw, mh)
        o.append(m)
        for i, (r, p) in enumerate(rows):
            px, py = proj(*p)
            o.append(ep_pin(px, py, i + 1, EP_NAVY))
        for x in pres:
            p = ep_country_point(x["where"])
            if p:
                px, py = proj(*p)
                o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="9" fill="#FFFFFF" stroke="{EP_NAVY}" stroke-width="2" stroke-dasharray="3 2"/>')
        yy = my + mh + 22
        colw = (EP_W - 72) / 2
        for i, (r, _) in enumerate(rows):
            x = 36 + (i % 2) * colw
            ry = yy + (i // 2) * 60
            o.append(ep_pin(x + 12, ry + 10, i + 1, EP_NAVY))
            g, _ = ep_fit(x + 32, ry, colw - 44, 22, f"{r['where']}: {r['total']:,}", 15, 700, EP_INK, maxlines=1)
            o.append(g)
            g, _ = ep_fit(x + 32, ry + 22, colw - 44, 34, dep_posts_line(r), 11.5, 500, EP_MUTED, maxlines=2)
            o.append(g)
        sy = yy + ((len(rows) + 1) // 2) * 60 + 4
        for x in pres:
            o.append(f'<circle cx="48" cy="{sy + 9}" r="8" fill="#FFFFFF" stroke="{EP_NAVY}" stroke-width="2" stroke-dasharray="3 2"/>')
            g, _ = ep_fit(64, sy, EP_W - 100, 38, f"Present, not counted: {x['site']}, {x['where']}: {x['what']} ({x['source']}).", 13.5, 600, EP_INK, maxlines=2)
            o.append(g)
            sy += 44
        sh = [s for s in P.get("ships") or []][:4]
        if sh:
            g, _ = ep_fit(36, sy, EP_W - 72, 40, "At sea: " + "; ".join(f"{s['what']} ({s['where']})" for s in sh), 14, 600, EP_MUTED, maxlines=2)
            o.append(g)
        return "".join(o)
    src = sc_posts_src([r for r, _ in rows])
    src += [(f"{x['site']}, {x['where']}", "present, not counted", x["source"], x.get("url") or "") for x in pres]
    src += [(f"{s['what']}", s.get("where") or "", "Deployments (USNI and others)", s.get("url") or "") for s in P.get("ships") or []]
    return ep_frame_house(D, f"{D.name}: U.S. posture", body, SC_POSTS_FOOT + " Carrier and amphibious positions as last reported."
                          + (" Present, not counted: presence.json, hand-kept, each place with its source." if pres else ""), no), src


SC_UN_FORCE = re.compile(r"\b(?:UN|United Nations|UNIFIL|UNDOF|UNFICYP|UNMISS|UNISFA|MINUSCA|MONUSCO|MINURSO|UNTSO|UNMOGIP|UNMIK|peacekeep\w*)\b", re.I)
SC_ALLIED_FORCE = re.compile(r"\b(?:NATO|EU|EUFOR|KFOR|eFP|Multinational|coalition|forward presence)\b", re.I)


def sc_force_kind(force):
    """What a forces row counts : U.S. personnel, a UN mission's contingents (the UN has no army of
    its own), a multinational force, or one nation's forces."""
    if force == "United States":
        return "U.S. personnel: assigned, rotational, deployed, afloat"
    if SC_UN_FORCE.search(force):
        return "UN mission: member states' contingents"
    if SC_ALLIED_FORCE.search(force):
        return "multinational force"
    return "national forces"


def sc_us_kind(posts):
    """What the U.S. figure is made of: only the components actually counted, and which are missing, so a total of
    DMDC's assigned personnel alone is never labelled as everyone there (rotational and deployed forces are not in it)."""
    parts = dict(sc_posts_sum(posts))
    if not parts:
        return "U.S. personnel"
    have = ", ".join(f"{k if k != 'present' else 'total present'} {n:,}" for k, n in parts.items())
    # Rotational or deployed forces (or a total present) count those beyond the assigned; any one of them is enough.
    gone = [] if any(k in parts for k in ("rotational", "deployed", "present")) else ["rotational", "deployed"]
    return f"U.S. personnel counted: {have}" + (f"; no official {' or '.join(gone)} count held" if gone else "")


def lay_cmd_forces(D, no):
    """Forces in the area: the U.S. and other nations' forces, one square for a fixed number of troops."""
    P = D.ed.get("us") or {}
    posts = sc_posts(P)
    us_n = P.get("total") or sum(r["total"] for r in posts)
    us_off = all(b["official"] for r in posts for b in r["bases"] if b["counted"])
    rows = ([("United States", "United States", us_n, us_off)] if us_n else []) + \
        [(x["force"], x["country"], x["troops"] or 0, x.get("official")) for x in D.ed.get("others") or [] if x.get("troops")]
    rows = rows[:8]
    ships = sorted((D.ed.get("ships_week") or {}).items(), key=lambda kv: (kv[1]["kind"] != "carrier", kv[0]))[:6]
    # News estimates are never drawn as squares or added: listed under the counts, as reported.
    said = [(x["force"], r) for x in D.ed.get("others") or [] for r in (x.get("reported") or [])][:6] + \
        [("United States", r) for r in (P.get("news") or [])][:6]
    said = list(dict.fromkeys((f, str(r)) for f, r in said))[:6]      # a line two kept rows wrote alike is printed once
    if not rows and not ships:
        raise EncSkip("No troop counts and no ships listed.")
    unit = sc_nice_unit(max(r[2] for r in rows), 60) if rows else 1
    us_kind = sc_us_kind(posts)
    ship_h = (96 + 74 * len(ships)) if ships else 0

    def body(y):
        o = []
        if rows:
            g, _ = ep_fit(36, y, EP_W - 72, 46, f"Troops in {D.name}, one square for {unit:,}. Different kinds of force, counted by different bodies on different "
                          "dates: each row says which; compare with care.", 17, 700, EP_INK, maxlines=2)
            o.append(f'<g data-role="scale">{g}</g>')          # the squares' key, not a count
            y += 64
        rh = min(124, (EP_H - 90 - y - ship_h - (40 * len(said) + 34 if said else 0)) / max(1, len(rows)))
        for i, (force, country, n, off) in enumerate(rows):
            yy = y + i * rh
            o.append(ep_flag(country, 36, yy + 4, 42, 28))
            g, _ = ep_fit(90, yy, 520, 30, force, 19, 800, EP_INK, maxlines=1)
            o.append(g)
            o.append(ep_tx(EP_W - 36, yy + 24, f"{n:,}", 22, 800, EP_INK, "end", EP_GN))
            # The kind of count under the number, kept clear of the squares (they stop at 20 a row).
            g, _ = ep_fit(560, yy + 30, EP_W - 36 - 560, 30, (us_kind if force == "United States" else sc_force_kind(force)) + ("" if off else ", reported"), 12, 600, EP_MUTED, "end", maxlines=2)
            o.append(g)
            k = max(1, round(n / unit))
            col = EP_NAVY if force == "United States" else "#5B7FA6"
            per = 20
            for j in range(min(k, 60)):  # 60 at most: three rows of 20
                o.append(f'<rect x="{90 + (j % per) * 22:.1f}" y="{yy + 38 + (j // per) * 22:.1f}" width="18" height="18" rx="3" fill="{col}"/>')
        sy = y + len(rows) * rh + 8
        if said:
            o.append(ep_tx(36, sy + 16, "Reported, not counted", 15, 800, EP_INK))
            for i, (force, r) in enumerate(said):
                g, _ = ep_fit(36, sy + 26 + i * 40, EP_W - 72, 38, r if str(r).startswith(force + ":") else f"{force}: {r}", 13, 600, EP_MUTED, maxlines=2)
                o.append(g)
            sy += 34 + 40 * len(said)
        if ships:
            # The ships' week: each carrier and amphibious ship, where it was last listed each day (was its own page).
            sy += 10
            o.append(f'<line x1="36" y1="{sy}" x2="{EP_W - 36}" y2="{sy}" stroke="{EP_LINE}" stroke-width="1"/>')
            o.append(ep_tx(36, sy + 28, "SHIPS AT SEA", 16, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'))
            ua = (kv_get("dep_off") or {}).get("usni_asof") or ""
            age = (f" USNI's newest tracker: {datetime.fromisoformat(ua):%-d %b} ({(D.end.date() - datetime.fromisoformat(ua).date()).days} days before the week's end)."
                   if ua and hasattr(D, "end") else "")
            o.append(ep_tx(36, sy + 48, f"U.S. carriers and amphibious ships, where each was last listed each {'week' if D.month else 'day'}. Blank: not listed.{age}"[:150], 13, 400, EP_MUTED))
            lx, cx0 = 36, 300
            cw = (EP_W - 36 - cx0) / max(1, len(D.bar_long))
            for j, d in enumerate(D.bar_long):
                o.append(ep_tx(cx0 + j * cw + cw / 2, sy + 76, d, 13, 800, EP_MUTED, "middle", EP_GN))
            yy0 = sy + 86
            for i, (what, s) in enumerate(ships):
                yy = yy0 + i * 74
                g, _ = ep_fit(lx, yy + 6, cx0 - lx - 14, 40, what, 15, 800, EP_INK, maxlines=2)
                o.append(g)
                o.append(ep_tx(lx, yy + 62, "Aircraft carrier" if s["kind"] == "carrier" else "Amphibious ship", 11.5, 600, EP_MUTED, font=EP_GN))
                for j, where in enumerate(s["days"]):
                    x = cx0 + j * cw
                    if where:
                        o.append(f'<rect x="{x + 2:.1f}" y="{yy + 2:.1f}" width="{cw - 4:.1f}" height="66" rx="4" fill="{EP_T["sea"]}"/>')
                        g, _ = ep_fit(x + 5, yy + 6, cw - 10, 58, where, 11, 700, EP_INK, "middle", maxlines=4, valign="middle")
                        o.append(g)
                    else:
                        o.append(f'<rect x="{x + 2:.1f}" y="{yy + 2:.1f}" width="{cw - 4:.1f}" height="66" rx="4" fill="none" stroke="{EP_LINE}" stroke-dasharray="4 3"/>')
        return "".join(o)
    src = sc_posts_src(posts)
    # The total and its parts the page prints, from the same rows: sums Piquet makes of them (no troops added twice).
    first = next((b for r in posts for b in r["bases"] if b["counted"] and b.get("url")), {})
    if us_n:
        src.insert(0, (f"U.S. personnel counted in {D.name}", f"{us_n:,}", "Piquet's sum of the counted rows below", first.get("url") or ""))
    src[1:1] = [(f"U.S. {k if k != 'present' else 'total present'} personnel counted in {D.name}", f"{n:,}", "Piquet's sum of the counted rows below",
                 first.get("url") or "") for k, n in sc_posts_sum(posts)] if us_n else []
    # Every other nation's total is a sum of its counted posts: the sum is Piquet's, each post its own source's figure.
    for x in D.ed.get("others") or []:
        if not x.get("troops"):
            continue
        posts = x.get("post_srcs") or []
        src.append((f"{x['force']}, troops", f"{x['troops']:,}", "Piquet's sum of the counted posts below" if posts else "Piquet's count of its deployment records",
                    next((p_["url"] for p_ in posts if p_.get("url")), "")))
        src += [(p_["figure"], f"{p_['count']:,}", p_["src"] or "deployment record", p_["url"]) for p_ in posts]
    # Each report a 'Reported, not counted' line comes from, with its link, so the figure can be checked against it.
    rsrc = {r["line"]: r for x in D.ed.get("others") or [] for r in x.get("reported_srcs") or []}
    rsrc.update({r["line"]: r for r in P.get("news_srcs") or []})
    for force, r in said:
        q = rsrc.get(str(r))
        if q and q.get("url"):
            # the line's status ("target, not yet present") in its figure, read from the line itself, so an edition
            # kept before the figure carried it is checked as a plan too
            st = next((w for w in STATUS_WORD.values() if w and f"({w}, " in str(r)), "")
            fig = q["figure"] if not st or q["figure"].endswith(st) else f"{q['figure']}, {st}"
            src.append((fig + ", reported, not counted", f"{q['count']:,}" if q.get("count") else str(r), q["src"], q["url"]))
            src.append((f"{force}, reported, not counted: the line as printed", str(r), "Piquet's line from the report above", q["url"]))
        else:
            src.append((f"{force}, reported, not counted", str(r), "Piquet's line from a news report", ""))
    src += [(what, "; ".join(sorted({d for d in s["days"] if d})), "Deployments (USNI Fleet Tracker and others)", s.get("url") or "") for what, s in ships]
    foot = SC_POSTS_FOOT + " Other nations: NATO, UN and national figures; news estimates where no count is published." + (" Ships: Piquet's daily ships list, from USNI's Fleet and Marine Tracker and carriers named in the news (as reported)." if ships else "")
    fa = D.ed.get("figs_asof") or {}
    asof = ""
    if fa.get("at"):
        # the saved figures' date on the edition's line, so a revised count is never read as this week's; a revised
        # edition already prints a line there, so the date joins that line
        note = sc_figs_asof_line({"at": fa["at"]})[:-1]
        if getattr(D, "revised", False):
            asof = note.removeprefix("Figures included as of ")
        else:
            inner = body
            body = lambda y: ep_tx(EP_W - 36, 70, note, 11.5, 700, EP_SLATE, "end", EP_GN) + inner(y)
        src.append(("Figures included as of", note.removeprefix("Figures included as of "), "Piquet's saved official figures: " + "; ".join(f"{n} published {v}" for n, v in fa.get("src") or []), ""))
    return ep_frame_house(D, f"{D.name}: forces and ships in the area", body, foot, no, asof), src


def lay_cmd_ships(D, no):
    """Fleet board: each carrier and amphibious ship, where it was each day of the week."""
    S = D.ed.get("ships_week") or {}
    if not S:
        raise EncSkip("No carrier or amphibious ship listed.")
    rows = sorted(S.items(), key=lambda kv: (kv[1]["kind"] != "carrier", kv[0]))[:8]

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 46, f"U.S. carriers and amphibious ships in {D.name}, where each was last listed each {'week' if D.month else 'day'}. Blank: not listed.", 17, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 60
        lx, cx0 = 36, 300
        cw = (EP_W - 36 - cx0) / max(1, len(D.bar_long))
        for j, d in enumerate(D.bar_long):
            o.append(ep_tx(cx0 + j * cw + cw / 2, y + 16, d, 14, 800, EP_MUTED, "middle", EP_GN))
        y += 30
        rh = min(118, (EP_H - 90 - y) / len(rows))
        for i, (what, s) in enumerate(rows):
            yy = y + i * rh
            g, _ = ep_fit(lx, yy + 8, cx0 - lx - 14, rh - 30, what, 18, 800, EP_INK, maxlines=2)
            o.append(g)
            o.append(ep_tx(lx, yy + rh - 16, "Aircraft carrier" if s["kind"] == "carrier" else "Amphibious ship", 12, 600, EP_MUTED, font=EP_GN))
            for j, where in enumerate(s["days"]):
                x = cx0 + j * cw
                if where:
                    o.append(f'<rect x="{x + 2:.1f}" y="{yy + 4:.1f}" width="{cw - 4:.1f}" height="{rh - 12:.1f}" rx="4" fill="{EP_T["sea"]}"/>')
                    g, _ = ep_fit(x + 6, yy + 8, cw - 12, rh - 20, where, 12, 700, EP_INK, "middle", maxlines=5, valign="middle")
                    o.append(g)
                else:
                    o.append(f'<rect x="{x + 2:.1f}" y="{yy + 4:.1f}" width="{cw - 4:.1f}" height="{rh - 12:.1f}" rx="4" fill="none" stroke="{EP_LINE}" stroke-dasharray="4 3"/>')
        return "".join(o)
    src = [(what, "; ".join(sorted({d for d in s["days"] if d})), "Deployments (USNI Fleet Tracker and others)", s.get("url") or "") for what, s in rows]
    return ep_frame_house(D, f"{D.name}: ships at sea", body, "Piquet's daily ships list, from USNI's Fleet and Marine Tracker and the deployments it reads.", no), src


def lay_cmd_said(D, no):
    """Statement board: the command's own releases this week, by day and by kind, and its newest posture hearing."""
    S = D.ed.get("said") or {}
    items, hr = S.get("items") or [], S.get("hearing")
    if not items and not hr:
        raise EncSkip("Nothing published and no hearing.")
    placed = []

    def body(y):
        o = []
        if not items:
            g, _ = ep_fit(36, y, EP_W - 72, 40, f"Nothing published by {D.name} on DVIDS or its own feed {D.this}.", 18, 700, EP_MUTED, maxlines=2)
            o.append(g)
            y += 70
            o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="140" rx="8" fill="{EP_CARD}"/><rect x="36" y="{y}" width="6" height="140" rx="3" fill="{EP_ACC}"/>')
            o.append(ep_tx(58, y + 34, "NEWEST POSTURE HEARING", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            g, _ = ep_fit(58, y + 46, EP_W - 120, 56, hr["title"], 19, 700, EP_INK, maxlines=2)
            o.append(g)
            o.append(ep_tx(58, y + 124, " · ".join(x for x in (hr.get("chamber"), hr.get("date")) if x), 14, 600, EP_MUTED, font=EP_GN))
            return "".join(o)
        daily = S.get("daily") or [0] * 7
        top = max(daily + [1])
        bx, bw, bh = 36, 440 / max(1, len(daily)), 180
        for j, v in enumerate(daily):
            hh = max(2, bh * v / top)
            o.append(f'<rect x="{bx + j * bw + 4:.1f}" y="{y + 10 + bh - hh:.1f}" width="{bw - 8:.1f}" height="{hh:.1f}" rx="3" fill="{EP_NAVY}"/>')
            o.append(ep_tx(bx + j * bw + bw / 2, y + 4 + bh - hh, str(v), 13, 800, EP_INK, "middle", EP_GN))
            o.append(ep_tx(bx + j * bw + bw / 2, y + bh + 30, D.bar_short[j], 13, 700, EP_MUTED, "middle", EP_GN))
        o.append(ep_tx(520, y + 80, f"{len(items):,}", 72, 800, EP_INK, font=EP_GN))
        o.append(ep_tx(522, y + 110, f"releases {D.this}", 16, 700, EP_MUTED, font=EP_GN))
        o.append(ep_tx(522, y + 136, f"DVIDS {S.get('dvids', 0)} · own feed {len(items) - S.get('dvids', 0)}", 15, 600, EP_INK, font=EP_GN))
        y += bh + 64
        kinds = S.get("kinds") or []
        if kinds:
            o.append(ep_tx(36, y, "BY KIND", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            kt = max(v for _, v in kinds)
            for i, (k, v) in enumerate(kinds[:5]):
                yy = y + 16 + i * 34
                o.append(ep_tx(36, yy + 18, k, 15, 700, EP_INK, font=EP_GN))
                w = (EP_W - 72 - 230) * v / kt
                o.append(f'<rect x="200" y="{yy + 4}" width="{w:.1f}" height="20" rx="3" fill="{EP_NAVY}"/>' + ep_tx(208 + w, yy + 19, str(v), 14, 800, EP_INK, font=EP_GN))
            y += 16 + min(5, len(kinds)) * 34 + 20
        lead = sc_said_pic(D, items) if y + 200 < EP_H - (250 if hr else 110) else None
        if lead:
            x, ref = lead
            pic, ph = ep_pic(36, y, 260, 156, ref)
            if pic:
                placed.append(ref)
                o.append(pic)
                o.append(ep_tx(316, y + 16, f"{datetime.fromtimestamp(x['ts'], TZ):%a %-d %b}".upper() + (f" · {x['by']}"[:50].upper() if x.get("by") else ""), 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1"'))
                g, _ = ep_fit(316, y + 26, EP_W - 36 - 316, 130, x["title"], 17, 700, EP_INK, maxlines=4)
                o.append(g)
                y += ph + 18
        for x in items[:6]:
            if y > EP_H - 250:
                break
            if lead and x is lead[0] and placed:
                continue
            g, h_ = ep_fit(36, y, EP_W - 72, 40, f"{datetime.fromtimestamp(x['ts'], TZ):%a %-d}: {x['title']}", 14, 400, EP_INK, maxlines=2)
            o.append(g)
            y += h_ + 8
        if hr:
            y = max(y + 10, EP_H - 220)
            o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="120" rx="8" fill="{EP_CARD}"/><rect x="36" y="{y}" width="6" height="120" rx="3" fill="{EP_ACC}"/>')
            o.append(ep_tx(58, y + 32, "POSTURE HEARING", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            g, _ = ep_fit(58, y + 42, EP_W - 120, 50, hr["title"], 17, 700, EP_INK, maxlines=2)
            o.append(g)
            o.append(ep_tx(58, y + 108, " · ".join(x for x in (hr.get("chamber"), hr.get("date")) if x), 13, 600, EP_MUTED, font=EP_GN))
        return "".join(o)
    src = [(f"{datetime.fromtimestamp(x['ts'], TZ):%a %-d %b}", x["title"], x["src"] or D.name, x["url"]) for x in items[:30]]
    if hr:
        src.append(("Posture hearing", hr["title"], hr.get("chamber") or "Congress", hr.get("url") or ""))
    svg = ep_frame_house(D, f"What {D.name} said", body, "DVIDS and the command's own feed; House Armed Services Committee hearings.", no)
    return svg, src + ep_pic_rows(placed)


def sc_said_pic(D, items):
    """(item, picture) for the newest DVIDS story whose picture is held: a U.S. government work, credited to DVIDS and
    the unit that published it. None when pictures are off or none is held."""
    if not ep_pics_on(D):
        return None
    for x in items:
        if x.get("src") == "DVIDS" and x.get("thumb") and x.get("url") and pic_held(x["thumb"]):
            return x, {"img": x["thumb"], "url": x["url"], "credit": "DVIDS" + (f" · {x['by']}" if x.get("by") else ""), "lic": "pd"}
    return None


def lay_cmd_cost(D, no):
    """The ledger, summed: each theater's cost lines from its own edition of the week, theater by theater."""
    rows = D.ed.get("costs") or []
    if not rows:
        raise EncSkip("No cost lines in its theaters' editions.")
    rows = rows[:16]

    def body(y):
        o = [ep_tx(36, y + 14, "THEATER AND FIGURE", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'),
             ep_tx(EP_W - 36, y + 14, "AS GIVEN", 13, 800, EP_MUTED, "end", EP_GN, extra='letter-spacing="2"')]
        y += 28
        rh = min(62, (EP_H - 90 - y) / len(rows))
        for i, (th, f, v, s, _u) in enumerate(rows):
            yy = y + i * rh
            o.append(f'<rect x="36" y="{yy:.1f}" width="{EP_W - 72}" height="{rh - 4:.1f}" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}"/>')
            o.append(ep_tx(48, yy + 18, th.upper(), 11, 800, EP_MUTED, font=EP_GN))
            g, _ = ep_fit(48, yy + 22, 470, rh - 28, f, 14, 600, EP_INK, maxlines=2)
            o.append(g)
            g, _ = ep_fit(530, yy + 4, EP_W - 36 - 12 - 530, rh - 12, v, 14, 800, EP_INK, "end", maxlines=2, valign="middle")
            o.append(g)
        return "".join(o)
    src = [(f"{th}: {f}", v, s, u) for th, f, v, s, u in rows]
    return ep_frame_house(D, f"{D.name}: cost and support", body, "Each theater's own PROSE Reports page for the week: SIPRI, Kiel Institute, Oryx and Piquet's war costs.", no), src


# ================================================================ the group pages
def grp_roster(g):
    """Where a group's member list was checked and when, as the groups file keeps it. A group is never said to attend
    itself: the EU lists itself under attends so its own reports match, never as a guest ."""
    return {"source": g.get("source") or "Piquet's groups file", "url": g.get("source_url") or "", "as_of": g.get("as_of") or "",
            "attends": [x for x in g.get("attends") or [] if x != g.get("name")],
            "parts": [{"name": p_["name"], "n": len(p_.get("members") or []), "hand_kept": bool(p_.get("hand_kept"))} for p_ in g.get("parts") or []]}


def grp_day(iso):
    return f"{datetime.fromisoformat(iso):%-d %B %Y}"


def lay_grp_members(D, no):
    """Member map: the members shaded, their flags in a row under it."""
    ms = D.ed.get("members") or []
    if len(ms) < 2:
        raise EncSkip("Fewer than two members.")
    pts = [p for p in (ep_country_point(c) for c in ms) if p]
    if not pts:
        raise EncSkip("No member on the map.")

    def body(y):
        o = []
        ro = D.ed.get("roster") or {}
        att = ro.get("attends") or []
        if D.ed.get("analytic"):
            line = f"{len(ms)} states: an analytic grouping, not an organization"   # F21: no members, meetings or votes of its own
        else:
            sets = ro.get("parts") or []
            line = f"{len(ms)} members" + (f" as of {grp_day(ro['as_of'])}" if ro.get("as_of") else "") + \
                (f": {' and '.join(str(p_['n']) + ' ' + p_['name'] for p_ in sets)}" if sets else "") + \
                (f"; {' and '.join(att)} also attend{'s' if len(att) == 1 else ''}, not counted." if att else ".")   # the two sets counted apart
        g, _ = ep_fit(36, y, EP_W - 72, 46, line, 20, 800, EP_INK, maxlines=2)
        o.append(g)
        mx, my, mw, mh = 36, y + 52, EP_W - 72, 600
        box = ep_fit_box(pts, mw, mh, (4.0, 3.0)) if len(ms) < 60 else (-170.0, -56.0, 180.0, 76.0)
        m, _proj, _ = ep_map(box, mx, my, mw, mh, shade=[(c, "#4F6DB8") for c in ms])
        o.append(m)
        fy = my + mh + 24
        per, fw, fh = 14, 50, 33
        shown = ms[:per * 5]
        for i, c in enumerate(shown):
            o.append(ep_flag(c, 36 + (i % per) * 59, fy + (i // per) * 46, fw, fh))
        if len(ms) > len(shown):
            o.append(ep_tx(EP_W - 36, fy + 5 * 46 + 14, f"and {len(ms) - len(shown)} more", 14, 700, EP_MUTED, "end", EP_GN))
        return "".join(o)
    ro = D.ed.get("roster") or {}
    src = [("Members", ", ".join(ms)[:400], ro.get("source") or "Piquet's groups file", ro.get("url") or "")]
    who = ro.get("source") or "Piquet's groups file"
    return ep_frame_house(D, f"{D.name}: members", body, f"Membership: {who}" + (f", checked {grp_day(ro['as_of'])}." if ro.get("as_of") else "."), no), src


def lay_grp_numbers(D, no):
    """Big numbers: reports naming the group this week against the week before, outlets, members named, by day."""
    R = D.ed.get("reports") or {}
    if R.get("week", 0) < 3:
        raise EncSkip("Fewer than three reports.")
    placed = []

    def body(y):
        o = []
        w, p, pd = R["week"], R.get("prev"), R.get("prev_days") or 0
        o.append(ep_tx(36, y + 100, f"{w:,}", 110, 800, EP_INK, font=EP_GN))
        o.append(ep_tx(40, y + 136, f"reports naming it {D.this}, {D.span}", 18, 700, EP_MUTED, font=EP_GN))
        if p is not None and pd:
            a, b = w / max(1, len(R.get("daily") or [0] * 7)), p / pd
            col = EP_ALERT if a > b * 1.05 else EP_GREEN if a < b * .95 else EP_MUTED
            o.append(ep_chip(40, y + 152, 330, 34, col, f"{a:.1f} {D.unit} vs {b:.1f} the {D.period} before", 14))
        o.append(ep_tx(520, y + 80, f"{R.get('outlets', 0):,}", 64, 800, EP_INK, font=EP_GN) + ep_tx(522, y + 108, "outlets", 16, 700, EP_MUTED, font=EP_GN))
        o.append(ep_tx(720, y + 80, f"{len(R.get('named') or [])}", 64, 800, EP_INK, font=EP_GN) + ep_tx(722, y + 108, "members named", 16, 700, EP_MUTED, font=EP_GN))
        y += 220
        d = R.get("daily") or [0] * 7
        top = max(d + [1])
        bw, bh = (EP_W - 72) / max(1, len(d)), 220
        for j, v in enumerate(d):
            hh = max(2, bh * v / top)
            o.append(f'<rect x="{36 + j * bw + 8:.1f}" y="{y + bh - hh:.1f}" width="{bw - 16:.1f}" height="{hh:.1f}" rx="3" fill="{EP_ALERT if v == top and d.count(top) == 1 else "#8C98A8"}"/>')
            o.append(ep_tx(36 + j * bw + bw / 2, y + bh - hh - 8, str(v), 14, 800, EP_INK, "middle", EP_GN))
            o.append(ep_tx(36 + j * bw + bw / 2, y + bh + 22, D.bar_long[j], 14, 700, EP_MUTED, "middle", EP_GN))
        y += bh + 60
        o.append(ep_tx(36, y, "NEWEST HEADLINES, AS PUBLISHED", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
        y += 14
        heads = (R.get("heads") or [])[:5]
        pics = ep_pic_map([h["url"] for h in heads], n=1) if ep_pics_on(D) and y + 190 < EP_H - 130 else {}
        lead = next((h for h in heads if h["url"] in pics), None)
        if lead:
            pic, ph = ep_pic(36, y + 6, 240, 144, pics[lead["url"]])
            if pic:
                placed.append(pics[lead["url"]])
                o.append(pic)
                g, _ = ep_fit(296, y + 6, EP_W - 36 - 296, 110, lead["title"], 17, 700, EP_INK, maxlines=4)
                o.append(g)
                o.append(ep_tx(296, y + 136, lead["source"][:60], 13, 700, EP_MUTED, font=EP_GN))
                y += ph + 22
                heads = [h for h in heads if h is not lead]
        for h in heads:
            if y > EP_H - 130:
                break
            g, h_ = ep_fit(36, y, EP_W - 72, 44, f"{h['title']} ({h['source']})", 14, 400, EP_INK, maxlines=2)
            o.append(g)
            y += h_ + 10
        return "".join(o)
    src = [(f"Reports naming it, {D.this} ({D.span})", f"{R['week']:,}", "Piquet's articles (headlines)", ""), ("Outlets", f"{R.get('outlets', 0):,}", "Piquet's articles", "")]
    src += [(h["source"], h["title"], h["source"], h["url"]) for h in (R.get("heads") or [])[:5]]
    svg = ep_frame_house(D, f"{D.name}: {D.this} in numbers", body, "Headlines Piquet read that name the group, counted by day.", no)
    return svg, src + ep_pic_rows(placed)


def lay_grp_compare(D, no):
    """Actors and bars: the members' military spending as a share of GDP, NATO's 2% guideline drawn for NATO."""
    rows = (D.ed.get("compare") or [])[:14]
    if len(rows) < 3:
        raise EncSkip("Spending for fewer than three members.")
    nato = D.ed.get("gid") == "nato"
    top = max([r["value"] for r in rows] + [2.2 if nato else 0])

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 46, "Military spending, share of GDP, the latest year SIPRI gives for each.", 18, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 60
        x0, wmax = 250, EP_W - 36 - 250 - 110
        rh = min(62, (EP_H - 120 - y) / (len(rows) + (1 if gone and len(gone) <= 6 else 0)))
        for i, r in enumerate(rows):
            yy = y + i * rh
            o.append(ep_flag(r["country"], 36, yy + 6, 30, 20))
            g, _ = ep_fit(74, yy + 2, x0 - 84, rh - 6, r["country"], 15, 700, EP_INK, maxlines=1, valign="middle")
            o.append(g)
            w = wmax * r["value"] / top
            col = EP_NAVY if not nato or r["value"] >= 2 else "#A9B3C1"
            o.append(f'<rect x="{x0}" y="{yy + 6:.1f}" width="{w:.1f}" height="{rh - 16:.1f}" rx="3" fill="{col}"/>')
            o.append(ep_tx(x0 + w + 8, yy + rh / 2 + 4, f"{r['value']:.1f}% ({r['year']})", 14, 800, EP_INK, font=EP_GN))
        if nato:
            lx = x0 + wmax * 2 / top
            o.append(f'<line x1="{lx:.1f}" y1="{y - 6}" x2="{lx:.1f}" y2="{y + len(rows) * rh}" stroke="{EP_ALERT}" stroke-width="2" stroke-dasharray="6 4"/>')
            o.append(ep_tx(lx + 6, y + len(rows) * rh + 22, "2% guideline", 14, 800, EP_ALERT, font=EP_GN))
        if gone and len(gone) <= 6:
            g, _ = ep_fit(36, y + len(rows) * rh + 34, EP_W - 72, 40, f"No recent SIPRI figure: {', '.join(gone)}.", 14, 600, EP_MUTED, maxlines=2)
            o.append(g)
        return "".join(o)
    # A member with no recent figure is named, never left out silently (North Korea in the Nuclear 9).
    have = {r["country"] for r in D.ed.get("compare") or []}
    gone = [c for c in D.ed.get("members") or [] if c not in have] if len(rows) == len(D.ed.get("compare") or []) else []
    src =[(f"{r['country']}, military spending, % of GDP", f"{r['value']:.1f}% ({r['year']})", "SIPRI Military Expenditure Database", r["url"]) for r in rows]
    src += [(f"{c}, military spending, % of GDP", "no recent figure", "SIPRI Military Expenditure Database", "") for c in gone]
    return ep_frame_house(D, f"{D.name}: members compared", body, "SIPRI Military Expenditure Database, share of GDP.", no), src


def lay_grp_where(D, no):
    """Map with numbered pins: the members its reports named most, each with its newest headline."""
    R = D.ed.get("reports") or {}
    named = [(c, n, ep_country_point(c)) for c, n in R.get("named") or []]
    named = [x for x in named if x[2]][:8]
    if len(named) < 2:
        raise EncSkip("Fewer than two members named on the map.")
    last = R.get("named_last") or {}

    def body(y):
        o = []
        mx, my, mw, mh = 36, y, EP_W - 72, 520
        box = ep_fit_box([p for _, _, p in named], mw, mh, (5.0, 4.0))
        m, proj, _ = ep_map(box, mx, my, mw, mh)
        o.append(m)
        for i, (c, n, p) in enumerate(named):
            px, py = proj(*p)
            o.append(ep_pin(px, py, i + 1, EP_ALERT))
        yy = my + mh + 20
        rh = min(62, (EP_H - 90 - yy) / len(named))
        for i, (c, n, _) in enumerate(named):
            ry = yy + i * rh
            o.append(ep_pin(48, ry + 14, i + 1, EP_ALERT))
            o.append(ep_tx(68, ry + 19, f"{c} · {n} report{'s' if n != 1 else ''}", 15, 800, EP_INK, font=EP_GN))
            h = last.get(c)
            if h:
                g, _ = ep_fit(68, ry + 24, EP_W - 36 - 68, rh - 28, f"{h['title']} ({h['source']})", 12.5, 400, EP_MUTED, maxlines=2)
                o.append(g)
        return "".join(o)
    src = [(f"{c}, reports naming it and the group", str(n), (last.get(c) or {}).get("source", ""), (last.get(c) or {}).get("url", "")) for c, n, _ in named]
    return ep_frame_house(D, f"{D.name}: where it was in the news", body, "Headlines Piquet read naming the group and a member.", no), src


def lay_grp_meet(D, no):
    """Meetings and votes, two kinds kept apart : official records first (the Security
    Council's, each with its record symbol and outcome), then headlines that name a meeting of the group, which are
    news about meetings, not records of them."""
    R = D.ed.get("reports") or {}
    news = [(m["ts"], m["title"], m["source"], m["url"]) for m in R.get("meetings") or []][:8]
    off = []
    for m in D.ed.get("unsc") or []:
        ts = datetime.fromisoformat(m["day"]).replace(tzinfo=TZ).timestamp()
        oc = "; ".join(f"{o.get('kind', '')} {o.get('symbol', '')}".strip() for o in (m.get("outcomes") or [])[:2])
        sym = (m.get("rec") or "").rsplit("/", 1)[-1] if "S/PV" in (m.get("rec") or "") else ""
        off.append((ts, f"Security Council{f' ({sym})' if sym else ''}: {m.get('topic') or ''}" + (f"; {oc}" if oc else ""), "UN Dag Hammarskjöld Library",
                    m.get("press") or m.get("rec") or ""))
    off.sort()
    news.sort()
    off = off[:6]
    news = news[:max(0, 9 - len(off))]
    if not off and not news:
        raise EncSkip("No meetings or votes.")

    def block(o, y, h, items, head, col):
        o.append(ep_tx(36, y + 14, head, 13, 800, col, font=EP_GN, extra='letter-spacing="1.5"'))
        y += 26
        x = 110
        step = (h - 26) / max(1, len(items))
        o.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y + h - 26}" stroke="{EP_INK}" stroke-width="3"/>')
        for i, (ts, t, s_, _u) in enumerate(items):
            yy = y + step * i + 18
            o.append(f'<circle cx="{x}" cy="{yy}" r="10" fill="{col}" stroke="{EP_INK}" stroke-width="2"/>')
            o.append(ep_tx(x - 20, yy + 6, datetime.fromtimestamp(ts, TZ).strftime("%a %-d"), 14, 800, EP_INK, "end", EP_GN))
            g, hh = ep_fit(x + 26, yy - 12, EP_W - 36 - x - 26, max(20, step - 24), t, 15, 700, EP_INK, maxlines=3)
            o.append(g + ep_tx(x + 26, yy - 12 + hh + 14, s_, 12, 600, EP_MUTED, font=EP_GN))

    def body(y):
        o = []
        h = EP_H - 110 - y
        n = len(off) + len(news) + (1 if not off else 0)
        ho = 0
        if off:
            ho = h * (len(off) + .6) / (n + 1.2)
            block(o, y, ho, off, "OFFICIAL MEETINGS AND VOTES, WITH THEIR RECORDS", EP_NAVY)
        else:
            o.append(ep_tx(36, y + 14, "OFFICIAL MEETINGS AND VOTES", 13, 800, EP_NAVY, font=EP_GN, extra='letter-spacing="1.5"'))
            g, _ = ep_fit(36, y + 24, EP_W - 72, 40, f"No official record held for {D.name}: Piquet reads the official meeting records of the UN Security Council only.", 15, 400, EP_MUTED, maxlines=2)
            o.append(g)
            ho = 80
        if news:
            block(o, y + ho + 10, h - ho - 10, news, "IN THE NEWS: HEADLINES NAMING ITS MEETINGS, NOT RECORDS OF THEM", EP_ACC)
        return "".join(o)
    src = [(datetime.fromtimestamp(ts, TZ).strftime("%a %-d %b"), t, s_, u) for ts, t, s_, u in off + news]
    foot = "; ".join(x for x in ("the UN Security Council's meeting records" if off else "", "headlines Piquet read" if news else "") if x)
    return ep_frame_house(D, f"{D.name}: meetings and votes" if off else f"{D.name}: meetings in the news", body, foot[:1].upper() + foot[1:] + ".", no), src


def lay_grp_gave(D, no):
    """The ledger by member: aid committed and allocated (Kiel's words), bars on one scale; the total over every
    member's row and who has no record, the largest twelve drawn."""
    G = D.ed.get("gave") or {}
    rows = (G.get("rows") or [])[:12]
    if not rows:
        raise EncSkip("No member's aid.")
    com, giv, cov = gave_total(G)
    top = max(r["committed"] for r in rows) or 1
    ap = G.get("apart")

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 46, f"Aid to {G.get('to', 'Ukraine')} from the members, US$ bn: allocated, against committed (the lighter bar). "
                      f"All members: ${giv:,.1f} of ${com:,.1f} bn, covering {cov}.", 17, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 60
        if ap:
            g, _ = ep_fit(36, y - 8, EP_W - 72, 20, f"{ap['donor']}, not a member state, apart: ${ap['given']:g} of ${ap['committed']:g} bn.", 13, 600, EP_MUTED, maxlines=1)
            o.append(g)
            y += 18
        x0, wmax = 260, EP_W - 36 - 260 - 170
        rh = min(70, (EP_H - 90 - y) / len(rows))
        for i, r in enumerate(rows):
            yy = y + i * rh
            o.append(ep_flag(r["donor"], 36, yy + 8, 30, 20))
            g, _ = ep_fit(74, yy + 4, x0 - 84, rh - 10, r["donor"], 15, 700, EP_INK, maxlines=1, valign="middle")
            o.append(g)
            o.append(f'<rect x="{x0}" y="{yy + 8:.1f}" width="{wmax * r["committed"] / top:.1f}" height="{rh - 18:.1f}" rx="3" fill="#C9D3DE"/>')
            o.append(f'<rect x="{x0}" y="{yy + 8:.1f}" width="{wmax * r["given"] / top:.1f}" height="{rh - 18:.1f}" rx="3" fill="{EP_NAVY}"/>')
            o.append(ep_tx(x0 + wmax * r["committed"] / top + 8, yy + rh / 2 + 4, f"${r['given']:g} of ${r['committed']:g} bn", 14, 800, EP_INK, font=EP_GN))
        return "".join(o)
    src = [(f"Aid to {G.get('to', '')} from {r['donor']}", f"${r['given']:g} bn allocated of ${r['committed']:g} bn committed", "Kiel Institute, Ukraine Support Tracker", r["url"]) for r in G.get("rows") or []]
    rel = G.get("release")
    return ep_frame_house(D, f"{D.name}: what members gave", body, f"Kiel Institute for the World Economy, Ukraine Support Tracker{', release ' + rel if rel else ''} (dollar sheet).", no), src


EP_SETS.update({
    "cstrip": [("strip", "Theater strip", lay_cmd_strip)],
    "cposture": [("posture", "Map with numbered pins", lay_cmd_posture)],
    "cforces": [("icons", "Icon rows", lay_cmd_forces)],
    "cships": [("fleet", "Fleet board", lay_cmd_ships)],
    "csaid": [("board", "Statement board", lay_cmd_said)],
    "ccost": [("ledger", "The ledger, summed", lay_cmd_cost)],
    "gmembers": [("members", "Member map", lay_grp_members)],
    "gnumbers": [("big", "Big numbers", lay_grp_numbers)],
    "gcompare": [("bars", "Actors and bars", lay_grp_compare)],
    "gwhere": [("pins", "Map with numbered pins", lay_grp_where)],
    "gmeet": [("spine", "Era spine", lay_grp_meet)],
    "ggave": [("ledger", "The ledger by member", lay_grp_gave)],
})


# ================================================================ encyclopedia pages in editorials (I1)
# An editorial's Infographic block can show one encyclopedia page: "n:<owner>|<edition>|<page>". Fixed layouts:
# a wrong figure is put right in the data and the page drawn again, so the block has no editor.
SC_PAGE_RX = re.compile(r"n:((?:[cgtp]:)?[a-z0-9-]{2,40})\|((?:week|month|ed)-[\w-]{4,20})\|([a-z][a-z0-9-]{1,29})")


def sc_page_menu(limit=12):
    """The newest edition's drawn pages of each owner, for an editorial's picker: [{id, name, owner}]."""
    owners = [(t["id"], t["name"]) for t in load_theaters() if not t.get("retired")] + [(o, n) for o, n, _, _ in sc_owners()]
    try:
        from piquet.encstory import es_owners  # imported when called: defined later
        owners += es_owners()
    except Exception as e:
        log(f"encyclopedia picker: traces and profiles left out ({e})")
    out = []
    for oid, name in owners:
        eds = [e for e in enc_list(oid) if e["kind"] in ("week", "ed")][:1]
        for e in eds:
            try:
                ed = enc_get(oid, e["id"])
            except LookupError:
                continue
            for p in ed.get("pages") or []:
                if p.get("drawn"):
                    out.append({"id": f"n:{oid}|{ed['id']}|{p['key']}", "name": f"{name}, {ed['label']}: {p['title']}", "owner": name})
    return out[:limit * 12]


def sc_page_block(ref, w=12):
    """An editorial block showing one encyclopedia page, drawn to fill it. "" when the page is gone."""
    m = SC_PAGE_RX.fullmatch(ref or "")
    if not m:
        return ""
    try:
        svg = enc_page_svg(m.group(1), m.group(2), m.group(3))
    except LookupError:
        return ""
    svg = re.sub(r'(<svg[^>]*?) width="\d+" height="\d+"', r'\1 width="100%" height="100%" preserveAspectRatio="xMidYMid meet"', svg, count=1)
    return f"<div class=gfxb>{svg}</div>"


# What this file adds, for `from piquet.encscopes import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
