"""Editions beyond the brief: weekly and monthly handoffs, publications, Wormhole (a magazine online for 24
hours), magazines, the accounts posts go out from, and the Simply Cyber report.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, pathlib, hashlib, hmac, json, math, os, re, secrets, subprocess, threading, time, traceback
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
from piquet.briefs import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ handoff reports (weekly and monthly)

# Built from the period's pre-briefs and post-briefs and kept in their own table. The purge
# never deletes them, so they stay for later review.

HANDOFF_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
HANDOFF_DEFAULT = {"day": 0, "time": "12:00", "how": "auto"}    # Monday noon: after the Monday PROSE build and its print


def handoff_time():
    """When the weekly handoff is built and sent: a day (Monday is 0) and a time. Monday at noon (after the Monday
    PROSE build, so it can carry that week's PROSE Weekly) unless changed under Settings, What to send."""
    t = dict(HANDOFF_DEFAULT)
    t.update({k: v for k, v in (kv_get("handoff_time", {}) or {}).items() if k in t})
    if not (isinstance(t["day"], int) and 0 <= t["day"] <= 6):
        t["day"] = HANDOFF_DEFAULT["day"]
    if not valid_hhmm(t["time"]):
        t["time"] = HANDOFF_DEFAULT["time"]
    if t["how"] not in ("auto", "qr"):
        t["how"] = "auto"
    return t


def handoff_slot(now=None):
    """The latest weekly handoff time at or before now."""
    d, t = datetime.fromtimestamp(now or time.time(), TZ), handoff_time()
    at = (d - timedelta(days=(d.weekday() - t["day"]) % 7)).replace(hour=int(t["time"][:2]), minute=int(t["time"][3:]),
                                                                     second=0, microsecond=0)
    return at if at <= d else at - timedelta(days=7)


def handoff_period(kind, which="last", now=None):
    """(id, start, end) in local time. A week is the seven days up to the handoff time (Monday
    noon by default); "current" is the week running since then. Months go by calendar."""
    d = datetime.fromtimestamp(now or time.time(), TZ)
    if kind == "week":
        end = handoff_slot(now)
        if which != "last":
            end += timedelta(days=7)
        start = end - timedelta(days=7)
        y, w, _ = (end - timedelta(seconds=1)).isocalendar()
        return f"{y}-W{w:02d}", start.timestamp(), end.timestamp()
    start = d.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if which == "last":
        start = (start - timedelta(days=1)).replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    return f"{start:%Y-%m}", start.timestamp(), end.timestamp()


def fold_event(keep, r):
    """Add another brief's copy of an event to the handoff's one. The headline and wording come from
    the copy with the most outlets; outlets and reports are the union of both, so none counts twice."""
    if r["n_sources"] > keep["n_sources"]:
        keep.update({k: r[k] for k in ("headline", "headline_source", "headline_url", "score", "countries", "regions",
                                       "primary", "categories", "why", "figures", "entities") if k in r})
    keep["level"] = min(keep["level"], r["level"], key=LEVELS.index)
    keep["first_seen"], keep["last_seen"] = min(keep["first_seen"], r["first_seen"]), max(keep["last_seen"], r["last_seen"])
    keep["wire"] = keep.get("wire") or r.get("wire")
    keep["sources"] += [s for s in r["sources"] if s not in keep["sources"]]
    urls = {m["url"] for m in keep["members"]}
    keep["members"] += [m for m in r["members"] if m["url"] not in urls]
    keep["n_sources"], keep["n_reports"] = len(keep["sources"]), max(len(keep["members"]), keep["n_reports"], r["n_reports"])


def _slim_event(r, seen):
    """What a handoff keeps of one event: enough to read it later without the live picture.
    `seen` is the ids of the briefs that carried it."""
    return {"id": r["id"], "headline": r["headline"], "headline_source": r["headline_source"],
            "headline_url": r["headline_url"], "level": r["level"], "score": r["score"],
            "countries": r["countries"][:4], "regions": r["regions"], "primary": r["primary"],
            "categories": list(r["categories"]) if isinstance(r["categories"], dict) else r["categories"],
            "n_sources": r["n_sources"], "n_reports": r["n_reports"], "first_seen": r["first_seen"],
            "last_seen": r["last_seen"], "why": r["why"], "figures": r["figures"][:8], "wire": r["wire"],
            "briefs": len(seen), "brief_ids": seen, "sources": r["sources"], "entities": r["entities"][:8],
            "members": [{k: m.get(k) for k in ("source", "title", "url", "published", "country", "owner", "tier")}
                        for m in sorted(r["members"], key=lambda m: m["published"])[:12]]}


def build_handoff(kind="week", which="last"):
    """Fold every brief in the period into one handoff. Counts and figures are as reported.
    'Still reporting at period end' means the event was in one of the last two briefs.
    which="rolling": the seven days up to now, for a handoff asked for from the phone."""
    if which == "rolling":
        end = time.time()
        start, hid = end - 7 * 86400, "req-" + datetime.fromtimestamp(end, TZ).strftime("%Y-%m-%d-%H%M")
    else:
        hid, start, end = handoff_period(kind, which)
    c = db()
    rows = c.execute("SELECT id, kind, created, data FROM briefs WHERE created>=? AND created<? AND kind != 'CUR' "
                     "ORDER BY created",
                     (start, end)).fetchall()
    if not rows:
        return None
    briefs = [json.loads(d) for _, _, _, d in rows]
    evs, seen_in, first_n = {}, defaultdict(list), {}
    cats, wires, wire_seen = Counter(), [], set()
    # An event is named for its earliest article, so a later brief can file the same story under a new
    # id (an earlier report joined it, or its group split or merged). Any article or headline two
    # events share makes them one event here, under the id it first had.
    alias, owner = {}, {}
    for b in briefs:
        cats.update(b.get("categories", {}))
        for w in b.get("wire", []):
            if w.get("url") not in wire_seen:
                wire_seen.add(w.get("url"))
                wires.append({k: w.get(k) for k in ("url", "ts", "precedence", "bluf", "analyst")})
        for rid, r in b["reports"].items():
            keys = {m["url"] for m in r["members"]} | {r["headline_url"], "t:" + (norm_title(r["headline"]) or rid)}
            hits = [alias.get(owner[k], owner[k]) for k in keys if k in owner]
            eid = alias.get(rid) or (min(hits, key=lambda i: evs[i]["first_seen"]) if hits else rid)
            for o in set(hits) - {eid}:
                # Two events already in the handoff turn out to be one: fold the later into the earlier.
                fold_event(evs[eid], evs.pop(o))
                seen_in[eid] += [x for x in seen_in.pop(o) if x not in seen_in[eid]]
                first_n[eid] = min(first_n[eid], first_n.pop(o))
                for k, v in list(alias.items()):
                    if v == o:
                        alias[k] = eid
                alias[o] = eid
            alias[rid] = eid
            for k in keys:
                owner.setdefault(k, eid)
            if b["id"] not in seen_in[eid]:
                seen_in[eid].append(b["id"])
            first_n.setdefault(eid, r["n_sources"])
            if eid in evs:
                fold_event(evs[eid], r)
            else:
                evs[eid] = dict(r, id=eid, sources=list(r["sources"]), members=list(r["members"]))
    allr = list(evs.values())
    rank = lambda r: (LEVELS.index(r["level"]), -r["n_sources"], -len(seen_in[r["id"]]))
    allr.sort(key=rank)
    n_top = 15 if kind == "week" else 25
    tail_ids = {b["id"] for b in briefs[-2:]}
    persistent = sorted((r for r in allr if len(seen_in[r["id"]]) >= 3), key=lambda r: -len(seen_in[r["id"]]))
    grew = sorted((r for r in allr if r["n_sources"] - first_n[r["id"]] >= 3),
                  key=lambda r: -(r["n_sources"] - first_n[r["id"]]))
    by_region = defaultdict(list)
    for r in allr:
        if len(by_region[r["regions"][0]]) < (3 if kind == "week" else 5):
            by_region[r["regions"][0]].append(r["id"])
    # Countries and names that recur across the most events in the period, weighted by outlets.
    names = Counter()
    for r in allr:
        if r["n_sources"] >= 2:
            for k in set(r["countries"][:2]) | {e for e in r["entities"][:5] if e not in HOT_STOP}:
                names[k] += r["n_sources"]
    war = war_room(allr)
    where_t = {x["id"]: x.get("countries") or [] for x in load_theaters()}
    byid = {r["id"]: r for r in allr}
    for t in war["theaters"]:
        for f in t.get("figures") or []:
            if f.get("event") in byid and not f.get("url"):
                f["url"] = fig_url(byid[f["event"]], f.get("source") or "")
    theaters = [dict({k: t[k] for k in ("id", "name", "kind", "level", "n_events", "n_sources", "reports", "figures", "lead")},
                     countries=t.get("countries") or where_t.get(t["id"], []))
                for t in war["theaters"] if t["n_events"]]
    p = profile()
    mine = []
    if p.get("city") or p.get("state") or p.get("priorities"):
        for r in allr:
            hay = " ".join(m["title"] + " " + (m.get("lede") or "") for m in r["members"][:30])
            t = tailor(r, p, hay)
            if t["local"] or t["pri"]:
                mine.append((r["score"] + t["boost"], r["id"], t))
        mine.sort(key=lambda x: -x[0])
    lvl = Counter(r["level"] for r in allr)
    keep_ids = set()
    top = [r["id"] for r in allr[:n_top]]
    keep_ids.update(top, (r["id"] for r in persistent[:12]), (r["id"] for r in grew[:10]),
                    (r["id"] for r in allr if r["level"] in ("FLASH", "IMMEDIATE")),
                    (i for ids in by_region.values() for i in ids), (x[1] for x in mine[:10]))
    prev = c.execute("SELECT data FROM handoffs WHERE kind=? AND start<? AND id NOT LIKE '%-req-%' ORDER BY start DESC LIMIT 1",
                     (kind, start)).fetchone()
    prev = json.loads(prev[0]) if prev else None
    ds = lambda ts: datetime.fromtimestamp(ts, TZ)
    title = (f"Weekly handoff, 7 days to {ds(end):%d %b %Y %H:%M}" if which == "rolling"
             else f"Weekly handoff, week of {ds(start):%d %b %Y}" if kind == "week"
             else f"Monthly handoff, {ds(start):%B %Y}")
    # S2 Underground's weekly Intel Update (YouTube, Saturdays or Sundays): every one in the period,
    # or the newest from the days before it when this week's is not up yet.
    ups = intel_updates()
    intel = [u for u in ups if start - 86400 <= u["ts"] < end + 3600] or [u for u in ups[:1] if end - u["ts"] < 9 * 86400]
    h = {"id": f"{kind}-{hid}", "kind": kind, "period": hid, "title": title,
         "start": start, "end": end, "created": time.time(), "partial": end > time.time(),
         "dtg": dtg(time.time()), "window_text": f"{dtg(start)} to {dtg(min(end, time.time()))}",
         "briefs": [{"id": b["id"], "kind": b["kind"], "created": b["created"], "precedence": b["precedence"]}
                    for b in briefs],
         "briefs_expected": round((min(end, time.time()) - start) / 86400 * len(brief_times())),
         "counts": {"events": len(allr), "flash": lvl["FLASH"], "immediate": lvl["IMMEDIATE"],
                    "priority": lvl["PRIORITY"], "reports": sum(r["n_reports"] for r in allr),
                    "outlets": len({s for r in allr for s in r["sources"]})},
         "precedence": min((r["level"] for r in allr), key=LEVELS.index, default="ROUTINE"),
         "top": top, "flash": [r["id"] for r in allr if r["level"] == "FLASH"],
         "immediate": [r["id"] for r in allr if r["level"] == "IMMEDIATE"][:30],
         "persistent": [{"id": r["id"], "briefs": len(seen_in[r["id"]])} for r in persistent[:12]],
         "carry": [r["id"] for r in persistent if set(seen_in[r["id"]]) & tail_ids][:10],
         "grew": [{"id": r["id"], "from": first_n[r["id"]], "to": r["n_sources"]} for r in grew[:10]],
         "regions": dict(by_region), "categories": dict(cats.most_common()),
         "names": [{"name": k, "weight": v} for k, v in names.most_common(15)],
         "theaters": theaters[:20], "wire": wires, "intel_updates": intel,
         "for_you": [{"id": i, "local": t["local"], "pri": t["pri"]} for _, i, t in mine[:10]],
         "events": {i: _slim_event(evs[i], seen_in[i]) for i in keep_ids},
         "previous": {"id": prev["id"], "counts": prev["counts"],
                      "theaters": {t["name"]: t["reports"] for t in prev.get("theaters", [])}} if prev else None}
    with c:
        c.execute("INSERT OR REPLACE INTO handoffs VALUES(?,?,?,?,?,?)",
                  (h["id"], kind, start, end, h["created"], json.dumps(h)))
    log(f"handoff {h['id']}: {len(briefs)} briefs, {len(allr)} events" + (" (to date)" if h["partial"] else ""))
    return h


def handoff_text(h, fmt="txt"):
    """Wire-style text with a numbered bibliography. Analyst comments stay labeled as S2's."""
    h = show_once(dict(h, top=h["top"][:6]), HANDOFF_ORDER)
    E, bib, refs = h["events"], [], {}
    hd, h2 = ("# ", "## ") if fmt == "md" else ("", "")

    def cite(url, label):
        if url not in refs:
            bib.append(f"[{len(bib) + 1}] {label}: {url}")
            refs[url] = len(bib)
        return f"[{refs[url]}]"

    bname = {b["id"]: f"{b['kind']} {datetime.fromtimestamp(b['created'], TZ):%d %b}" for b in h["briefs"]}

    def line(i, extra=""):
        # One entry per event, wherever it ran: every outlet that carried it and every brief it was in.
        r = E[i]
        fl = push_flags(r)
        out = (f"- [{r['level']}] {fl + ' ' if fl else ''}{r['headline']} ({r['n_sources']} outlets{extra}) "
               f"{cite(r['headline_url'], r['headline_source'])}")
        if r.get("sources"):
            out += "\n    Outlets: " + ", ".join(r["sources"])
        if r.get("brief_ids"):
            out += "\n    Briefs: " + ", ".join(bname.get(b, b) for b in r["brief_ids"])
        return out

    c = h["counts"]
    L = [f"{hd}//PIQUET//{h['title'].upper()}//{h['dtg']}//", f"//{h['precedence']}//", "",
         f"Period: {h['window_text']}" + (" (to date, period still open)" if h["partial"] else ""),
         f"Built from {len(h['briefs'])} of {h['briefs_expected']} expected briefs. {c['events']:,} events, "
         f"{c['flash']} Flash, {c['immediate']} Immediate, {c['priority']} Priority, from {c['outlets']:,} outlets.", ""]
    if h.get("previous"):
        pc = h["previous"]["counts"]
        L.append(f"Previous {h['kind']}: {pc['events']:,} events, {pc['flash']} Flash, {pc['immediate']} Immediate.")
        L.append("")
    L += [f"{h2}Bottom line", ""] + [line(i) for i in h["top"][:6] if i in E] + [""]
    if h["carry"]:
        L += [f"{h2}Still reporting at period end", ""]
        L += [line(i, f", in {E[i]['briefs']} briefs") for i in h["carry"] if i in E] + [""]
    if h["for_you"]:
        L += [f"{h2}For you", ""] + [line(x["id"]) for x in h["for_you"] if x["id"] in E] + [""]
    if h["flash"] or h["immediate"]:
        L += [f"{h2}Flash and Immediate", ""]
        L += [line(i, f", first {fmt_local(E[i]['first_seen'])}") for i in h["flash"] + h["immediate"] if i in E] + [""]
    if h["theaters"]:
        L += [f"{h2}War Room", ""]
        prevt = (h.get("previous") or {}).get("theaters", {})
        where_t = {x["id"]: x.get("countries") or [] for x in load_theaters()}
        for t in h["theaters"]:
            d = ""
            if t["name"] in prevt and prevt[t["name"]]:
                d = f", {t['reports'] - prevt[t['name']]:+,} reports on the previous {h['kind']}"
            fl = "".join(f for f in (flag_emoji(c) for c in (t.get("countries") or where_t.get(t["id"], []))[:4]) if f)
            L.append(f"- [{t['level']}] {fl + ' ' if fl else ''}{t['name']}: {t['n_events']} events, {t['n_sources']} outlets, {t['reports']:,} reports{d}")
            for f in t["figures"][:2]:
                L.append(f"    Figure reported: {f['figure']} ({f['source']})" + (f" {cite(f['url'], f['source'])}" if f.get("url") else ""))
        L.append("")
    xt = handoff_extras(h)
    for title, rows in (("Commands", xt["commands"]), ("Groups", xt["groups"])):
        if rows:
            L += [f"{h2}{title}", ""]
            for x in rows:
                L.append(f"- [{x['level']}] {x['name']}: {len(x['ids'])} Flash and Immediate events, {x['n_sources']} outlets")
                L += ["  " + line(i) for i in x["ids"][:3] if i in E]
            L.append("")
    if xt["un"]:
        L += [f"{h2}At the UN", ""]
        for x in xt["un"]:
            L.append(f"- {x['topic']}: " + "; ".join(f"{m['day']} {m['rec']}" + (f" ({', '.join(m['outcomes'])})" if m["outcomes"] else "") + f" {m['url']}" for m in x["meetings"]))
        L.append("")
    if h["persistent"]:
        L += [f"{h2}Longest running", ""]
        L += [line(x["id"], f", in {x['briefs']} briefs") for x in h["persistent"] if x["id"] in E] + [""]
    if h["grew"]:
        L += [f"{h2}Grew the most", ""]
        L += [line(x["id"], f", up from {x['from']}") for x in h["grew"] if x["id"] in E] + [""]
    if handoff_wire(h):
        L += [f"{h2}The Wire in this period", ""]
        for w in handoff_wire(h):
            L.append(f"- {fmt_local(w['ts'])} ({w['precedence']}): {w['bluf']} {cite(w['url'], 'The Wire')}")
        L.append("")
    if h.get("intel_updates"):
        L += [f"{h2}S2 Underground Intel Update", "", "Their weekly video briefing, as they titled and sectioned it. Their assessment, "
              "not aggregated fact.", ""]
        for u in h["intel_updates"]:
            L.append(f"- {fmt_local(u['ts'])}: {u['title']} {cite(u['url'], 'S2 Underground on YouTube')}")
            if u.get("chapters"):
                L.append("    Covers: " + ", ".join(u["chapters"]))
            if u.get("notes"):
                L.append("    " + u["notes"])
        L.append("")
    elif h["kind"] == "week":
        L += [f"{h2}S2 Underground Intel Update", "", "Not posted yet for this week. It usually goes up on Saturday or Sunday.", ""]
    L += ["Events by category: " + ", ".join(f"{k} {v}" for k, v in list(h["categories"].items())[:12]), "",
          "//END HANDOFF//", "", "Bibliography:"] + bib
    return "\n".join(L)


def handoff_cycle():
    """Build last week's and last month's handoffs once the period's final brief is in.
    If Piquet was off at the time, they are built when it starts again."""
    h, m = map(int, brief_times().get("AM", "06:00").split(":"))
    c = db()
    for kind in ("week", "month"):
        hid, start, end = handoff_period(kind, "last")
        # The weekly one goes at its own time (Monday noon by default), never in place of a brief.
        due = end if kind == "week" else end + (h * 60 + m + 30) * 60
        r = c.execute("SELECT data FROM handoffs WHERE id=?", (f"{kind}-{hid}",)).fetchone()
        if time.time() < due or (r and not json.loads(r[0]).get("partial")):
            continue
        if kind == "week" and time.time() - due > 2 * 86400 and not r:
            # Days late (Piquet was off, or the day just changed): build it for the record, quietly.
            build_handoff(kind, "last")
            continue
        if kind == "week" and not over_budget():
            try:
                wire_youtube()  # the weekend's Intel Update, if it has gone up since the last look
            except Exception as e:
                log(f"handoff: could not look for the Intel Update: {e}")
        made = build_handoff(kind, "last")
        if made:
            try:
                notify_handoff(made)
            except Exception as e:
                log(f"handoff notice: {e}")


# A handoff goes out as a magazine, one of two ways and nothing else: its magazine PDF (the magazine
# preset: cover, chapters, numbered back page, the magazine's theme) attached to the push where it fits the dossier's
# push, or put on Wormhole once and sent as a QR code picture with the link. Settings, What to send, can make every
# handoff go as the QR code. A sealed dossier gets the link inside its sealed text (it carries no picture). Should the
# magazine not print, or a PDF too large to attach not go on Wormhole, the dossier is told why in a short text and the
# handoff stays on the Handoffs page: the text file is never sent in its place.
HANDOFF_WH_KEEP = 40
HANDOFF_HOW = {"auto": "The magazine PDF attached, or a Wormhole QR code when it is too large", "qr": "Always a Wormhole QR code"}


def handoff_mag_layout(hf):
    """The magazine look for a handoff: the theme the magazine is set to and its cover, ending on the end mark."""
    try:
        theme = mag_opts({}).get("theme") or "modern"
    except Exception:
        theme = "modern"
    return clean_layout(dict(pub_seed("handoff"), detail="full", cover=MAG_COVERS.get(theme, "magazine"),
                             mast={"title": hf.get("title") or "Handoff"}, theme=theme, plan=None, back="", back_even=False,
                             fav={"end": "issue"}))


def handoff_mag_pdf(hf):
    """The handoff printed as a magazine (bytes), or raises ValueError with why."""
    if not browser_bin():
        raise ValueError("Chrome is needed to print the magazine")
    pdf = html_pdf(no_emoji(doc_html(handoff_doc(hf, handoff_mag_layout(hf), True, short_url, True))))
    if not pdf:
        raise ValueError("the magazine could not be printed")
    return pdf


def handoff_pack(hf):
    """One send of a handoff: the magazine printed once, Wormhole used at most once, for every dossier it goes to."""
    P = {"hf": hf, "pdf": None, "err": "", "wh": None, "wh_err": "", "wh_tried": False}
    try:
        P["pdf"] = handoff_mag_pdf(hf)
    except Exception as e:
        P["err"] = str(e)[:200]
        log(f"handoff {hf['id']}: magazine not printed ({e})")
        record("push", "handoff", "error", f"{hf['title']}: the magazine could not be printed ({str(e)[:160]})")
    return P


def handoff_pack_wh(P):
    """The pack's magazine on Wormhole: {url, until, mb, png}, the one kept while its link still works, or None."""
    hf = P["hf"]
    if P["wh_tried"]:
        return P["wh"]
    P["wh_tried"] = True
    kept = (kv_get("handoff_wh") or {}).get(hf["id"])
    if kept and kept.get("until", 0) > time.time() + 3600:
        P["wh"] = dict(kept, png=qr_png(kept["url"]))
        return P["wh"]
    if not P["pdf"]:
        P["wh_err"] = P["err"] or "the magazine could not be printed"
        return None
    try:
        w = wormhole_publish(P["pdf"], f"piquet-handoff-{hf['id']}.pdf")
    except Exception as e:
        P["wh_err"] = str(e)[:200]
        log(f"handoff {hf['id']}: not put on Wormhole ({e})")
        record("push", "handoff", "error", f"{hf['title']}: not put on Wormhole ({str(e)[:160]})")
        return None
    rec = {"url": w["url"], "until": w["expires"], "at": time.time(), "mb": round(w["size"] / 1048576, 1), "downloads": w.get("downloads", 0)}
    allw = kv_get("handoff_wh") or {}
    allw[hf["id"]] = rec
    kv_set("handoff_wh", dict(sorted(allw.items(), key=lambda kv: -kv[1].get("at", 0))[:HANDOFF_WH_KEEP]))
    P["wh"] = dict(rec, png=qr_png(w["url"]))
    return P["wh"]


def handoff_wormhole(hf):
    """The handoff's magazine on Wormhole: {url, until, mb, png}, or None when it could not be made."""
    return handoff_pack_wh(handoff_pack(hf))


def handoff_wh_text(hf, wh):
    """The short text that goes with the QR code."""
    until = datetime.fromtimestamp(wh["until"], TZ).strftime("%a %d %b %H:%M")
    return (handoff_lead(hf) + f"\n\nThe full handoff is a magazine ({wh['mb']} MB). Scan the code or open the link to download it; it works until {until}"
            + (f" or for {wh['downloads']} downloads" if wh.get("downloads") else "") + f".\n{wh['url']}")


def handoff_lead(hf):
    """The handoff's counts and its top five, for the text beside the magazine."""
    E = hf["events"]
    top = "\n".join(f"{i}. [{E[x]['level']}] {E[x]['headline']}" for i, x in enumerate(hf["top"][:5], 1) if x in E)
    return f"{hf.get('window_text') or hf['title']}: {hf['counts']['events']:,} events, {hf['counts']['flash']} Flash, {hf['counts']['immediate']} Immediate.\n\n" + top


def handoff_cap(d):
    """The largest attachment this dossier's push takes."""
    from piquet.gfxpush import gp_cap  # imported when called: defined later
    return gp_cap(d)


def handoff_parts(d, P, note=""):
    """(body, url, attachment, filename) of one dossier's handoff: the magazine PDF attached where it fits and the
    setting allows, else the Wormhole QR code; a sealed dossier the link in its text; when neither can be made, why."""
    hf, how = P["hf"], handoff_time()["how"]
    tail = f"\n{note}" if note else ""
    sealed = bool(d["encrypt"].get("on"))
    pdf = P["pdf"]
    if pdf and how == "auto" and not sealed and len(pdf) <= handoff_cap(d):
        return (handoff_lead(hf) + f"\n\nThe full handoff is attached as a magazine ({len(pdf) / 1048576:.1f} MB)." + tail,
                None, pdf, f"handoff-{hf['id']}.pdf")
    wh = handoff_pack_wh(P)
    if wh:
        if sealed or not wh.get("png"):
            return handoff_wh_text(hf, wh) + tail, wh["url"], None, None
        return handoff_wh_text(hf, wh) + tail, wh["url"], wh["png"], f"handoff-{hf['id']}-qr.png"
    why = P["err"] or P["wh_err"] or "Wormhole could not be reached"
    return (handoff_lead(hf) + f"\n\nThe handoff magazine could not be sent ({why}). It is kept on Piquet's Handoffs page." + tail,
            None, None, None)


def handoff_send_one(d, hf, P=None, note=""):
    """One dossier's handoff, as handoff_parts says."""
    P = P if isinstance(P, dict) and "hf" in P else handoff_pack(hf)
    body, url, att, name = handoff_parts(d, P, note)
    deliver(d, "handoff", heading(d, hf["title"], hf["precedence"]), body, url, att, name, force_attach=bool(att))
    handoff_enc_send(d, hf)


# / a dossier's PROSE pages go with its handoffs only when its own "PROSE pages with
# handoffs" is ticked (off by default). They follow the handoff as a second message, the same two ways: the PDF attached
# where it fits the dossier's push, else on Wormhole as a QR code; a sealed dossier gets the link in its text.
def handoff_enc_send(d, hf):
    """Send a dossier its PROSE pages after a handoff, when it asked for them. Returns how it went, for the Log."""
    from piquet.encpages import dossier_enc_pdf  # imported when called: defined later
    if not (d.get("sends") or {}).get("handoff_enc"):
        return "off"
    try:
        pdf, state = handoff_prose_weekly()
    except LookupError:
        record("push", "handoff", "skip", f"{d['name']}: PROSE has no pages yet, so none went with {hf['title']}")
        return "none"
    except Exception as e:
        record("push", "handoff", "error", f"{d['name']}: the PROSE Weekly could not be printed ({str(e)[:160]})")
        return "error"
    lead = (f"The PROSE Weekly, to go with {hf['title']}. " + (state["line"] + "." if state["state"] == "SIGNED"
            else f"{state['line']}: PIQUET DRAFT across every page."))
    return prose_pdf_send(d, pdf, f"{hf['title']}: PROSE Weekly ({state['state']})", hf.get("precedence") or "ROUTINE", lead,
                          f"prose-{hf['id']}", "handoff")


def handoff_prose_weekly():
    """(pdf, {state, line}) of the PROSE Weekly to go with the handoff: the signed one when the newest Weekly issue is
    signed and intact, else the newest Weekly issue (or the Weekly as it stands) printed as a draft, watermarked."""
    from piquet.encpages import lib_draft_pdf, state_line  # imported when called: defined later
    from piquet.proseissue import signed_for, builds_list, build_read, release_state  # imported when called: defined later
    try:
        st, pdf = signed_for(["weekly"], "screen")
        newer = next((b for b in builds_list(60) if (b.get("at") or 0) > (st.get("at") or 0) and b.get("status") not in ("SUPERSEDED", "REVOKED")
                      and list(build_read(b["id"]).get("tokens") or []) == ["weekly"]), None)
        if not newer:
            rs = release_state(st["id"])
            return pdf, {"state": "SIGNED", "line": state_line(rs)}
    except ValueError:
        pass
    bid = next((b["id"] for b in builds_list(60) if b.get("status") not in ("SUPERSEDED", "REVOKED")
                and list(build_read(b["id"]).get("tokens") or []) == ["weekly"]), None)
    pdf, _n, bst = lib_draft_pdf(["weekly"], "screen", bid)
    rs = bst.get("release") or {"state": "DRAFT"}
    return pdf, {"state": rs["state"], "line": state_line(rs)}


def prose_pdf_send(d, pdf, title, level, lead, slug, kind="handoff", qr=False):
    """A PROSE PDF to one dossier: attached where it fits its push, else on Wormhole as a QR code (a sealed dossier gets
    the link in its text); qr: always on Wormhole as a QR code. Returns "attached", "wormhole" or "error"."""
    title = heading(d, title, level)
    sealed = bool((d.get("encrypt") or {}).get("on"))
    if not qr and not sealed and len(pdf) <= handoff_cap(d):
        deliver(d, kind, title, lead + f" Attached ({len(pdf) / 1048576:.1f} MB).", None, pdf, f"{slug}.pdf", force_attach=True)
        return "attached"
    try:
        w = wormhole_publish(pdf, f"piquet-{slug}.pdf")
    except Exception as e:
        record("push", kind, "error", f"{d['name']}: {title} was too large to attach and not put on Wormhole ({str(e)[:160]})")
        return "error"
    until = datetime.fromtimestamp(w["expires"], TZ).strftime("%a %d %b %H:%M")
    body = lead + f" {round(w['size'] / 1048576, 1)} MB: scan the code or open the link; it works until {until}.\n{w['url']}"
    png = None if sealed else qr_png(w["url"])
    deliver(d, kind, title, body, w["url"], png, f"{slug}-qr.png" if png else None, force_attach=bool(png))
    return "wormhole"


def war_prose_ids():
    """The PROSE pages of the War Room: every command's and theater's newest edition, in the book's chapter order."""
    from piquet.encpages import lib_book, lib_entries  # imported when called: defined later
    full = {e["owner"]: e for e in lib_entries()}
    ids = []
    for ch in lib_book()["chapters"]:
        for e in ch["entries"]:
            if e["kind"] in ("commands", "theaters"):
                fe = full.get(e["owner"], e)
                ids += [f"pg:{fe['owner']}|{fe['newest']['eid']}|{p['key']}" for p in fe["newest"]["pages"]]
    return ids


def war_prose_pdf():
    from piquet.briefs import html_pdf, PDF_ERR  # imported when called: defined later
    from piquet.encpages import lib_pdf_html  # imported when called: defined later
    ids = war_prose_ids()
    if not ids:
        raise LookupError("PROSE has no theater or command pages yet.")
    if not browser_bin():
        raise ValueError("Chrome is needed to print the PDF.")
    page, n = lib_pdf_html(ids)[:2]
    pdf = html_pdf(page, timeout=max(60, 3 * n))
    if not pdf:
        raise ValueError(f"The PDF could not be printed ({PDF_ERR.get('why') or 'Chrome failed'}).")
    return pdf


def sched_slot(s, now):
    """The latest time this schedule was due at or before now, or None when none in the last week."""
    hh, mm = map(int, s["time"].split(":"))
    for back in range(8):
        at = (now - timedelta(days=back)).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if at <= now and at.weekday() in s["days"]:
            return at
    return None


def sched_send(d, what):
    """One scheduled send to one dossier: the War Room brief over the last 48 hours, or the PROSE theater report."""
    if what == "war":
        o = {"only": "war", "hours": 48}
        if PICTURE.get("clusters"):
            b = make_brief("CUR", pic=PICTURE, opts=o)
        else:
            with WORK:
                b = make_brief("CUR", opts=o)
        return "sent" if deliver_brief(d, b) is not False else "nothing passed its filter"
    # Sent when its pages changed since this dossier last had it, not again on each day the schedule names.
    import hashlib
    mark = hashlib.sha256("|".join(war_prose_ids()).encode("utf-8")).hexdigest()[:16]
    key = f"sched_prose:{d['id']}"
    if kv_get(key) == mark:
        return "unchanged since the last one sent"
    pdf = war_prose_pdf()
    kv_set(key, mark)
    return prose_pdf_send(d, pdf, "PROSE theater report (DRAFT)", "ROUTINE",
                          f"The PROSE theater report for {d['name']}: the War Room's commands and theaters, newest editions. "
                          "DRAFT, not editor approved: PIQUET DRAFT across every page; its figures are as reported, not verified by an editor.",
                          f"prose-theaters-{datetime.now(TZ):%Y%m%d}", "brief", qr=True)   # as a Wormhole QR code


def sched_cycle():
    """Each dossier's scheduled sends, once per slot, within three hours of it (as the tearlines)."""
    now = datetime.now(TZ)
    for d in dossiers():
        if not d.get("active") or not d.get("topic"):
            continue
        for i, s in enumerate(d.get("sched") or []):
            at = sched_slot(s, now)
            key = f"sched_sent:{d['id']}:{i}"
            if not at or (now - at).total_seconds() >= 3 * 3600 or (kv_get(key) or 0) >= at.timestamp():
                continue
            kv_set(key, now.timestamp())
            for what in s["what"]:
                try:
                    how = sched_send(d, what)
                    record("push", d["name"], "ok", f"{SCHED_WHAT[what]} ({at:%a %H:%M}) to {d['name']}: {how}")
                except Exception as e:
                    record("push", d["name"], "fail", f"{SCHED_WHAT[what]} ({at:%a %H:%M}) for {d['name']} could not be sent: {e}", traceback.format_exc())


def send_handoff_to(d, o=None, note=""):
    """A weekly handoff of the last 7 days, asked for from one dossier and sent to it alone. It is
    built beside the briefs and changes nothing about them or about the scheduled handoff."""
    if not (o or {}).get("cached") and not over_budget():
        try:
            wire_youtube()
        except Exception as e:
            log(f"handoff request: could not look for the Intel Update: {e}")
    hf = build_handoff("week", "rolling")
    if not hf:
        deliver(d, "request", f"{APP}: no handoff yet", "There are no briefs in the last 7 days to build one from.", priority="low")
        return
    handoff_send_one(d, hf, handoff_pack(hf), note)


def handoff_short(hf):
    E = hf["events"]
    short = "\n".join(f"{i}. [{E[x]['level']}] {(push_flags(E[x]) + ' ') if push_flags(E[x]) else ''}{E[x]['headline']}"
                      for i, x in enumerate(hf["top"][:5], 1) if x in E)
    iu = (hf.get("intel_updates") or [None])[0]
    return (f"{hf['counts']['events']:,} events, {hf['counts']['flash']} Flash, {hf['counts']['immediate']} Immediate.\n\n" + short
            + (f"\n\nS2 Intel Update: {iu['title']}" if iu else ""))


def notify_handoff(hf):
    """The handoff to email (as set) and to every dossier that takes handoffs: each its magazine attached or its QR code."""
    n = notify_cfg()
    P = handoff_pack(hf)
    parts = {}

    def part(d):
        if d["id"] not in parts:
            parts[d["id"]] = handoff_parts(d, P)
        return parts[d["id"]]
    wh = (kv_get("handoff_wh") or {}).get(hf["id"])          # the email names a link already made; the pushes decide their own
    dispatch("handoff", hf["title"], handoff_text(hf) + (f"\n\nThe magazine: {wh['url']}" if wh else ""),
             url=lambda d: part(d)[1], push_text=lambda d: part(d)[0], email=n.get("handoffs", True),
             attach_for=lambda d: part(d)[2:], force_attach=True)
    for d in dossiers():
        if wants(d, "handoff") and d["sends"].get("handoff_enc"):
            try:
                handoff_enc_send(d, hf)
            except Exception as e:
                log(f"handoff {hf['id']}: PROSE pages for {d['name']}: {e}")


# ---- The handoff's Commands, Groups and At the UN: each area command and each group with the period's
# Flash and Immediate events that are its own news, and the Security Council's topics in the period, each meeting
# linked to its record. Worked out when the handoff is set, from its own events and the UN's records, so an earlier
# handoff shows them too. Every event and figure carries the link to the report it came from.
HANDOFF_CMD_SUBJECTS = {"military", "conflict / terror"}


def fig_url(r, source):
    """The report a figure was read from: the event's article by that outlet, else the event's own link."""
    for m in r.get("members") or []:
        if m.get("source") == source and m.get("url"):
            return m["url"]
    return r.get("headline_url") or ""


def handoff_once(doc):
    """News reported once: a theater's, command's or group's lead already numbered among the events is
    named by its number on one line ("In this issue: nos. 2, 11"), its figures left to its card; a lead or figure
    told under one theater, command or group is not told again under the next."""
    num = {e["id"]: e["n"] for s_ in doc["sections"] for e in s_["items"] if e["kind"] == "event" and e.get("n")}
    told = set()
    for s_ in doc["sections"]:
        if s_["key"] not in ("h_war", "h_coms", "h_groups"):
            continue
        for st in s_["items"]:
            keep, above = [], []
            for q in st.get("refs") or []:
                ev = q.get("ev")
                key = (ev, q["text"]) if q.get("fig") else ev
                if not ev:
                    keep.append(q)
                elif ev in num:
                    if not q.get("fig") and num[ev] not in above:
                        above.append(num[ev])
                elif key not in told:
                    told.add(key)
                    keep.append(q)
            if above:
                keep.insert(0, {"label": "In this issue", "text": "no. " + ", ".join(map(str, sorted(above))) if len(above) == 1
                                else "nos. " + ", ".join(map(str, sorted(above))), "url": ""})
            st["refs"] = keep


def handoff_wire(h):
    """The Wire's reports in the period, each once (the same report could be kept twice from two briefs)."""
    seen, out = set(), []
    for w in h.get("wire") or []:
        k = (re.sub(r"\s+", " ", str(w.get("bluf") or "")).strip().upper(), int(w.get("ts") or 0) // 60)
        if w.get("bluf") and k not in seen:
            seen.add(k)
            out.append(w)
    return out


def handoff_extras(h):
    """{"commands": [...], "groups": [...], "un": [...]} for a handoff: each command and group {name, level, ids, n_sources};
    each UN topic {topic, meetings: [{day, rec, url, outcomes}]}."""
    from piquet.military import commands_all, command_of, commands_of_theater  # imported when called: defined later
    from piquet.warroom import load_groups, event_groups, load_theaters, head_in_theater  # imported when called: defined later
    E = h.get("events") or {}
    hot = sorted((r for r in E.values() if r.get("level") in ("FLASH", "IMMEDIATE")),
                 key=lambda r: (LEVELS.index(r["level"]), -int(r.get("n_sources") or 0)))
    out = {"commands": [], "groups": [], "un": []}
    try:
        ths = load_theaters()
        cmds = [c for c in commands_all() if c.get("kind") == "area"]
        rx = {c["id"]: compile_terms(c.get("names") or [c.get("short", "")]) for c in cmds}
        mine = {c["id"]: [] for c in cmds}
        for r in hot:
            # A command's own news: the story names it, or is about one of its theaters, or is a military story placed in
            # its area by the water or country its headline names (a jet down near Hormuz is CENTCOM's, not NORTHCOM's).
            got = {cid for cid, x in rx.items() if x and x.search(r["headline"])}
            if r.get("primary") in HANDOFF_CMD_SUBJECTS:
                got |= {cid for t in ths if head_in_theater(t, r["headline"]) for cid in commands_of_theater(t)[:1]}
            if not got and r.get("primary") == "military":
                got.add(command_of(r["headline"]) or (command_of(r["countries"][0]) if r.get("countries") else ""))
            for cid in got:
                if cid in mine:
                    mine[cid].append(r)
        for c in cmds:
            rs = mine[c["id"]]
            if rs:
                out["commands"].append({"id": c["id"], "name": f"{c.get('short') or c['name']}: {c['name']}", "level": rs[0]["level"],
                                        "ids": [r["id"] for r in rs], "n_sources": len({s for r in rs for s in r.get("sources") or []})})
    except Exception as e:
        log(f"handoff commands: {e}")
    try:
        gs = load_groups()
        by = {g["id"]: [] for g in gs}
        # A group's own news here: the story names the group (its name or its acronym where the story is political,
        # military or about its subjects), or carries its focus terms about its members. Members' other news is theirs.
        for r in hot:
            head, ctry = r["headline"], set(r.get("countries") or [])
            for g in gs:
                if (g["_nrx"] and g["_nrx"].search(head)) or (g["_arx"] and g["_arx"].search(head) and r.get("primary") in GROUP_SUBJECTS) \
                        or (g["_frx"] and g["_frx"].search(head) and ctry & g["_match"]):
                    by[g["id"]].append(r)
        for g in gs:
            rs = by.get(g["id"]) or []
            if rs:
                out["groups"].append({"id": g["id"], "name": g["name"], "level": rs[0]["level"], "ids": [r["id"] for r in rs],
                                      "n_sources": len({s for r in rs for s in r.get("sources") or []})})
    except Exception as e:
        log(f"handoff groups: {e}")
    try:
        from piquet.signals import unsc_db, UNSC_DOC  # imported when called: defined later
        lo = datetime.fromtimestamp(h["start"], TZ).date().isoformat()
        hi = datetime.fromtimestamp(h["end"] - 1, TZ).date().isoformat()
        topics = {}
        for rec, day, topic, press, oc in unsc_db().execute("SELECT rec, day, topic, press, outcomes FROM unsc_meet WHERE day >= ? AND day <= ? ORDER BY day", (lo, hi)):
            outs = [o.get("symbol") for o in json.loads(oc or "[]") if o.get("symbol")]
            topics.setdefault(topic, []).append({"day": day, "rec": rec, "url": press or UNSC_DOC.format(rec), "outcomes": outs})
        out["un"] = [{"topic": t, "meetings": ms} for t, ms in sorted(topics.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    except Exception as e:
        log(f"handoff UN topics: {e}")
    out["commands"].sort(key=lambda x: (LEVELS.index(x["level"]), -len(x["ids"])))
    out["groups"].sort(key=lambda x: (LEVELS.index(x["level"]), -len(x["ids"])))
    return out


def handoff_doc(h, layout=None, links=True, link=tidy_url, images=False):
    """A handoff as a document, so it can be set and printed as a brief is. Each event appears once, in
    the first section that lists it, as in the text file."""
    full = dict(layout or {})
    if full.get("preset") != "custom":
        full = {**full, "preset": "custom", "page": full.get("page") or "letter", "sections": list(HANDOFF_SECTIONS)}
    lay = doc_layout(dict(full, sections=list(HANDOFF_SECTIONS)))
    plan = lay.get("plan") or {}
    hide, notes = set(plan.get("hide") or []), plan.get("notes") or {}
    shown = show_once(dict(h, top=h["top"][:6]), HANDOFF_ORDER)
    E, ref, day = h["events"], h["created"], datetime.fromtimestamp(h["end"], TZ)

    def ev(i, extra=""):
        r = E[i]
        good = [x for x in r.get("figures") or [] if not FIG_JUNK.search(x.get("figure") or "")][:6]   # kept before the share fix
        figs = [f"{x['figure']} ({x['source']})" for x in good]
        figlinks = [(f"{x['figure']} ({x['source']})", link(fig_url(r, x["source"])) if links else "") for x in good]
        return {"kind": "event", "figlinks": figlinks, "id": i, "rank": -LEVELS.index(r["level"]) * 1000 + r["n_sources"], "tl": False, "level": r["level"],
                "headline": r["headline"], "style": "full", "meta": [" · ".join(filter(None, [", ".join(r["countries"][:2]), f"{r['n_sources']} outlets", extra]))],
                "posted": r["first_seen"], "first": None, "first_by": "", "latest": r["last_seen"], "heavy": False, "summary": "", "figures": figs, "figs": figs,
                "gist": "", "source": r["headline_source"], "url": link(r["headline_url"]) if links else "", "also": [],
                "flag": flag_uri(r["countries"][0]) if r.get("countries") else None, "outlets": r.get("sources") or [r["headline_source"]], "note": notes.get(i, "")}

    def stat(name, level="", when=None, lines=(), url="", refs=()):
        return {"kind": "stat", "level": level, "name": name, "when": when, "lines": list(lines), "refs": list(refs), "url": url if links else "", "flags": [], "parts": []}

    def lead_refs(rs, n=3, nfig=2):
        """The leads of a theater, command or group, each linked to its report, then its figures, each to the report
        it was read from."""
        out = [{"label": x["level"].title(), "text": x["headline"], "url": link(x.get("headline_url") or x.get("url") or "") if links else "",
                "source": x.get("headline_source") or x.get("source") or "", "ts": x.get("first_seen") or x.get("posted"), "ev": x.get("id")} for x in rs[:n]]
        figs = [(x, f) for x in rs for f in (x.get("figures") or []) if not FIG_JUNK.search(f.get("figure") or "")][:nfig]
        out += [{"label": "Figure reported", "text": f["figure"], "url": link(f.get("url") or fig_url(x, f["source"])) if links else "", "source": f["source"],
                 "ev": x.get("id"), "fig": True} for x, f in figs]
        return out

    def evs(ids, extra=lambda x: ""):
        return [ev(x["id"] if isinstance(x, dict) else x, extra(x)) for x in ids if (x["id"] if isinstance(x, dict) else x) in E and (x["id"] if isinstance(x, dict) else x) not in hide]

    prevt = (h.get("previous") or {}).get("theaters", {})

    def t_refs(t):
        leads = [{"id": x.get("id"), "level": x.get("level") or "", "headline": x["headline"], "url": x.get("url") or "", "source": x.get("source") or "", "posted": x.get("posted")}
                 for x in (t.get("lead") or [])[:2]]
        out = lead_refs(leads, 2, 0)
        out += [{"label": "Figure reported", "text": f["figure"], "source": f["source"], "ev": f.get("event"), "fig": True,
                 "url": link(f.get("url") or (fig_url(E[f["event"]], f["source"]) if f.get("event") in E else "")) if links else ""}
                for f in [f for f in t["figures"] if not FIG_JUNK.search(f.get("figure") or "")][:2]]
        return out
    wars = [stat(t["name"], t["level"], lines=[f"{t['n_events']} events, {t['n_sources']} outlets, {t['reports']:,} reports"
                                               + (f", {t['reports'] - prevt[t['name']]:+,} on the previous {h['kind']}" if prevt.get(t["name"]) else "")],
                 refs=t_refs(t)) for t in h["theaters"]]
    xt = handoff_extras(h)
    hot_line = lambda x: f"{len(x['ids'])} Flash and Immediate event{'s' if len(x['ids']) != 1 else ''}, {x['n_sources']} outlets"
    coms = [stat(x["name"], x["level"], lines=[hot_line(x)], refs=lead_refs([E[i] for i in x["ids"] if i in E])) for x in xt["commands"]]
    grps = [stat(x["name"], x["level"], lines=[hot_line(x)], refs=lead_refs([E[i] for i in x["ids"] if i in E])) for x in xt["groups"]]
    un = [stat(x["topic"], "", lines=[f"{len(x['meetings'])} meeting{'s' if len(x['meetings']) != 1 else ''}"],
               refs=[{"label": datetime.fromisoformat(m["day"]).strftime("%a %-d %b"), "text": m["rec"] + (f": {', '.join(m['outcomes'])}" if m["outcomes"] else ""),
                      "url": m["url"] if links else "", "source": "United Nations"} for m in x["meetings"]]) for x in xt["un"]]
    rows = [("h_top", shown["top"] and evs(shown["top"])), ("h_carry", evs(shown["carry"], lambda i: f"in {E[i]['briefs']} briefs" if i in E else "")),
            ("h_you", evs(shown["for_you"])), ("h_flash", evs(shown["flash"] + shown["immediate"])), ("h_war", wars),
            ("h_coms", coms), ("h_groups", grps), ("h_un", un),
            ("h_long", evs(shown["persistent"], lambda x: f"in {x['briefs']} briefs")), 

            ("h_wire", [stat(w["bluf"], w["precedence"], ("Posted", w["ts"]), url=link(w["url"]) if w.get("url") else "") for w in handoff_wire(h)]),
            ("h_intel", [stat(u["title"], "", ("Posted", u["ts"]), [("Covers: " + ", ".join(u["chapters"]))] if u.get("chapters") else [], url=u["url"]) for u in h.get("intel_updates") or []])]
    c = h["counts"]
    doc = {"paper": APP, "vol": day.year, "no": 1, "date": f"{day:%A, %B} {day.day}, {day.year}", "edition": "Handoff", "app": APP.upper(), "title": h["title"].upper(),
           "precedence": h["precedence"], "dtg": h["dtg"], "for": "", "ao": "", "window": h["window_text"], "built": when_text(h["created"]), "ref": ref,
           "layout": lay, "empty": [], "levels": {"FLASH": c["flash"], "IMMEDIATE": c["immediate"], "PRIORITY": c["priority"]},
           "stale": None, "warn": [], "end": [], "summary": [], "facts": [], "hidden": {k: E[k]["headline"] for k in hide if k in E},
           "bottom": [f"{c['events']:,} events, {c['flash']} Flash, {c['immediate']} Immediate, {c['priority']} Priority, from {c['outlets']:,} outlets."],
           "exact_times": True, "keep_order": True, "cols": {"h_war": 2, "h_coms": 2, "h_groups": 2, "h_un": 2},
           "stats": [(f"{c['events']:,}", "events"), (f"{c['reports']:,}", "reports"), (f"{c['outlets']:,}", "outlets"), (str(len(h["briefs"])), "briefs")]}
    doc["sections"] = [{"key": k, "title": DOC_SECTIONS[k][0].upper(), "note": "", "items": v} for k, v in rows if v]
    for s_ in doc["sections"]:
        for e in s_["items"]:
            e["note"] = e.get("note") or notes.get(item_key(e, s_["key"]), "")
        s_["items"] = [e for e in s_["items"] if e["kind"] == "event" or item_key(e, s_["key"]) not in hide]
    doc["sections"] = [s_ for s_ in doc["sections"] if s_["items"]]
    n = 0
    for s_ in doc["sections"]:
        for e in s_["items"]:
            if e["kind"] == "event":
                n += 1
                e["n"] = n
    handoff_once(doc)
    if plan:
        if plan.get("auto"):
            lay = dict(lay, plan=clean_plan(dict(plan_auto(doc, lay), notes=notes, hide=plan["hide"], by=plan.get("by"), cut=plan.get("cut"), drop=plan.get("drop"))))
            doc["layout"] = lay
        doc["outside"], doc["outside_map"] = [], {}
        plan_fill(doc, lay, E, images)
    return doc_finish(doc, lay)


def studio_post(path, b, q):
    """(code, body[, type]) of a request from the publications page or editorial mode."""
    g = lambda k: (q.get(k) or [""])[0]
    if path == "/api/layouts/save":
        return 200, {"saved": layout_save(b)}
    if path == "/api/tear/preview":
        # The tearline as it would go now, from the settings on screen, saved or not.
        d = next((x for x in dossiers() if x["id"] == b.get("id")), None) or dossier_default()
        d = dict(d, tear=clean_tear(b.get("tear"), d.get("tear")))
        page = tear_html(d, tear_brief(), d["tear"])
        if b.get("as") == "html":
            return 200, page, "text/html"
        pdf = html_pdf(page)
        return (200, pdf, "application/pdf") if pdf else (502, {"error": f"No PDF could be made ({PDF_ERR.get('why') or 'Chrome is not set up'})."})
    if path == "/api/themes/save":
        # A theme of the editor's own, saved, or brought in from a file: replaced when one of that name is there.
        t = clean_theme(b.get("theme"))
        rows = [x for x in kv_get("themes_saved") or [] if x["id"] != t["id"] and x["label"].lower() != t["label"].lower()][-29:] + [t]
        kv_set("themes_saved", rows)
        return 200, {"themes": rows}
    if path == "/api/themes/delete":
        rows = [x for x in kv_get("themes_saved") or [] if x["id"] != b.get("id")]
        kv_set("themes_saved", rows)
        return 200, {"themes": rows}
    if path == "/api/layouts/delete":
        x = next((q for q in saved_layouts() if q["id"] == b.get("id")), None)
        if x:
            trash_keep("layout", x["id"], x.get("name") or x["id"], layout=x)     # Recently deleted 
        kv_set("layouts_saved", [x for x in saved_layouts() if x["id"] != b.get("id")])
        return 200, {"saved": saved_public(), "trash": {"kind": "layout", "id": x["id"]} if x else None}
    if path == "/api/layouts/use":
        return 200, layout_use(b)
    if path == "/api/layouts/get" and str(b.get("id") or "").startswith("starter:"):
        st = starter_layouts().get(b["id"][8:])
        if not st:
            raise LookupError("No such layout")
        return 200, {"id": b["id"], "name": st["name"], "layout": clean_layout(st["layout"])}
    if path == "/api/layouts/get":
        x = next((q for q in saved_layouts() if q["id"] == b.get("id")), None)
        if not x:
            raise LookupError("No such layout")
        return 200, x
    if path == "/api/layouts/back":
        return 200, {"done": layout_back(b.get("picks"))}
    if path == "/api/pubs/save":
        old = pubs().get(b.get("id"))
        return 200, {k: v for k, v in pub_save(clean_pub(b, old)).items() if k != "layout"} if old else pub_save(clean_pub(b))
    if path == "/api/magazine/make":
        return 200, magazine_make(b)
    if path == "/api/magazine/options":
        return 200, mag_options()
    if path == "/api/magazine/wormhole/size":
        return 200, wormhole_size(str(b.get("id") or ""))
    if path == "/api/magazine/wormhole/start":
        return 200, wormhole_start(str(b.get("id") or ""), str(b.get("dossier") or ""))
    if path == "/api/magazine/wormhole/job":
        j = WH_JOBS.get(str(b.get("job") or ""))
        if not j:
            raise LookupError("No such job")
        return 200, j
    if path == "/api/magazine/estimate":
        return 200, mag_estimate(b)
    if path == "/api/magazine/stories":
        return 200, mag_stories(b)
    if path == "/api/magazine/remake":
        return 200, magazine_remake(str(b.get("id") or ""), bool(b.get("held")))
    if path == "/api/magazine/preset":
        return 200, mag_preset_delete(str(b.get("id") or "")) if b.get("delete") else mag_preset_save(b)
    if path == "/api/pubs/fordossier":
        p, made = pub_for_dossier(str(b.get("id") or ""))
        return 200, {"pub": p, "made": made, "layout": dossier(p["of"])["format"].get("layout")}
    if path == "/api/pubs/attach":
        # The publication as it stands in the editor, saved first so the two match.
        old = pubs().get(b.get("id"))
        p = pub_save(clean_pub(b, old)) if old else clean_pub(b)
        return 200, {"layout": pub_attach(p, str(b.get("dossier") or p.get("of") or ""))}
    if path == "/api/pubs/delete":
        all_ = pubs()
        gone = all_.pop(b.get("id"), None)
        if gone:
            trash_keep("pub", gone["id"], gone.get("name") or gone["id"], pub=gone)    # Recently deleted 
        kv_set("pubs", all_)
        pub_cache_drop(str(b.get("id") or ""))
        return 200, {"ok": True, "trash": {"kind": "pub", "id": gone["id"]} if gone else None}
    if path == "/api/pubs/cache":
        # The refresh schedule alone, so nothing else of the editorial changes.
        p = pubs().get(b.get("id"))
        if not p:
            raise LookupError("No such publication")
        p["cache"] = clean_pub_cache(b.get("cache"))
        pub_save(p)
        return 200, dict(pub_cache_public(p), cache=p["cache"])
    if path == "/api/pubs/refresh":
        p = pubs().get(b.get("id"))
        if not p:
            raise LookupError("No such publication")
        pub_cache_build(p)
        return 200, pub_cache_public(p)
    if path == "/api/pubs/file":
        # The publication as it stands on screen, saved or not.
        return pub_file(clean_pub(b, pubs().get(b.get("id"))), g("as"), g("src"))
    if path == "/api/pubs/send":
        p = clean_pub(b["pub"]) if isinstance(b.get("pub"), dict) else pubs().get(b.get("id"))
        if not p:
            raise LookupError("No such publication")
        return 200, pub_send(p, b.get("dossiers") or [])
    if path == "/api/people":
        rows = b.get("people")
        if not isinstance(rows, list):
            raise ValueError("No people sent")
        kept = [clean_person(x) for x in rows[:PEOPLE_MAX]]
        kept = [x for x in kept if x["name"] or x["alias"]]
        kv_set("people", kept)
        return 200, {"people": kept}
    if path == "/api/accounts":
        return 200, {"account": {k: v for k, v in account_save(b).items() if k not in ("token",)}, "accounts": accounts_public()}
    if path == "/api/accounts/delete":
        kv_set("accounts", [a for a in accounts() if a["id"] != b.get("id")])
        return 200, {"accounts": accounts_public()}
    if path == "/api/seal":
        return 200, {"c": seal_block(b.get("m"), b.get("text"), b.get("key"))}
    if path == "/api/social/draft":
        doc, name = social_source(b)
        return 200, {"text": post_text(doc), "name": name}
    if path == "/api/social/post":
        return 200, {"results": social_post(b)}
    raise LookupError("No such request")


# ================================================================ publications
# A publication stands on its own: a custom issue, a short intel update, or a handoff set by hand, each
# made in editorial mode from a brief or a handoff, kept here, and sent or posted when its editor says so.
PUBS_MAX, PUBS_BYTES = 60, 16_000_000


def pubs():
    return kv_get("pubs", {}) or {}


def pub_seed(kind):
    """How a new publication starts: one blank page. Everything on it is the editor's."""
    return {"preset": "custom", "page": "letter", "detail": "mixed", "breaks": "flow", "sources": 2, "sections": ["bluf"], "plan": {"pages": 1, "blocks": []}}


def clean_pub(x, old=None):
    """A publication as stored. Its layout is checked as a dossier's is."""
    old = old or {}
    x = x if isinstance(x, dict) else {}
    kind = old.get("kind") or (x.get("kind") if known(x.get("kind"), PUB_KINDS) else "publication")
    lay = x.get("layout") if isinstance(x.get("layout"), dict) else old.get("layout") or pub_seed(kind)
    # A dossier's own editorial sent by hand keeps its rule: stories with no place on its pages run on.
    lay = dict(lay, solo=not x.get("keep"))
    out = {"id": old.get("id") or "pub" + secrets.token_hex(4), "kind": kind, "name": str(x.get("name") or old.get("name") or PUB_KINDS[kind]).strip()[:80],
           "src": str(x.get("src", old.get("src", "")))[:20], "from": str(x.get("from", old.get("from", "latest")))[:60],
           "auto": [str(i)[:20] for i in (x.get("auto", old.get("auto", [])) or [])[:30]],
           # The dossier this is the editorial of, when it is one: Editorial mode on that dossier opens it.
           "of": str(x.get("of", old.get("of", "")) or "")[:20],
           "layout": clean_layout(dict(lay, preset="custom", plan=lay.get("plan") or {"auto": True})), "updated": time.time(), "sent": old.get("sent") or 0,
           "cache": clean_pub_cache(x.get("cache", old.get("cache")))}
    if kind == "magazine":
        # A magazine keeps the choices it was made with, for Remake, and where it was last put online.
        out["mag"] = mag_opts(x.get("mag") or old.get("mag"))
        wh = x.get("wormhole") or old.get("wormhole")
        if isinstance(wh, dict) and str(wh.get("url") or "").startswith(WH_SITE + "/"):
            out["wormhole"] = {"url": wh["url"], "until": float(wh.get("until") or 0), "at": float(wh.get("at") or 0), "to": str(wh.get("to") or "")[:80],
                               "mb": float(wh.get("mb") or 0), "downloads": as_int(wh.get("downloads"), 0)}
    return out


# ---------------------------------------------------------------- editorials from their cache
# An editorial is built from a copy of its brief (or handoff) kept on disk, refreshed on its own schedule: after each
# brief by so many minutes, every so many hours, or by hand. Reading, editing, sending and posting all use that copy,
# so an issue stays as it was until its next refresh. Its PDF is kept with it, printed again only for a changed layout.
PUB_CACHE_DIR = os.path.join(DATA, "pubcache")
PUB_CACHE_MODES = {"brief": "After each brief", "every": "Every few hours", "hand": "By hand"}


def clean_pub_cache(c):
    c = c if isinstance(c, dict) else {}
    return {"mode": c.get("mode") if known(c.get("mode"), PUB_CACHE_MODES) else "brief",
            "offset": max(0, min(720, as_int(c.get("offset"), 15))), "hours": max(1, min(168, as_int(c.get("hours"), 6)))}


def pub_cache_path(pid, ext="json"):
    safe = re.sub(r"[^\w-]", "", pid)
    return os.path.join(PUB_CACHE_DIR, f"{safe}.{ext}")


def pub_cache_get(p):
    try:
        with open(pub_cache_path(p["id"]), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def pub_cache_source_at(p):
    """When what this editorial is built on last changed: the newest scheduled brief, or handoff."""
    q = "SELECT MAX(created) FROM handoffs" if p["kind"] == "handoff" else "SELECT MAX(created) FROM briefs WHERE kind != 'CUR'"
    return db().execute(q).fetchone()[0] or 0


def pub_cache_due(p, now=None):
    """Whether this editorial's copy is due a refresh: none yet, or its schedule says so."""
    now, c, got = now or time.time(), p.get("cache") or clean_pub_cache(None), pub_cache_get(p)
    if not got:
        return True
    if c["mode"] == "hand":
        return False
    if c["mode"] == "every":
        return now - got["at"] >= c["hours"] * 3600
    src = pub_cache_source_at(p)
    return bool(src) and got.get("src_at", 0) < src and now >= src + c["offset"] * 60


def pub_layout_sig(p):
    return hashlib.sha1(json.dumps(p["layout"], sort_keys=True, default=str).encode()).hexdigest()[:16]


def pub_cache_build(p):
    """Takes a fresh copy of what this editorial is built on, and prints its PDF when Chrome is here."""
    os.makedirs(PUB_CACHE_DIR, exist_ok=True)
    src_at = pub_cache_source_at(p)
    if p["kind"] == "handoff":
        c = db()
        r = c.execute("SELECT data FROM handoffs WHERE id=?", (p["from"],)).fetchone() or c.execute("SELECT data FROM handoffs ORDER BY created DESC LIMIT 1").fetchone()
        if not r:
            raise LookupError("No handoff yet. Build one on the Handoffs page first.")
        got = {"at": time.time(), "src_at": src_at, "h": json.loads(r[0])}
    else:
        b, _ = pub_brief(p, live=True)
        got = {"at": time.time(), "src_at": src_at, "b": b}
    tmp = pub_cache_path(p["id"]) + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(got, f, default=str)
    os.replace(tmp, pub_cache_path(p["id"]))
    try:
        os.remove(pub_cache_path(p["id"], "pdf"))
    except OSError:
        pass
    if browser_bin():
        pub_pdf(p)
    return got


def pub_pdf(p):
    """The editorial's PDF from its copy: the one kept when its layout is unchanged since, else printed now and kept."""
    sig, path = pub_layout_sig(p), pub_cache_path(p["id"], "pdf")
    got = pub_cache_get(p)
    if got and got.get("pdf_sig") == sig and os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    pdf = html_pdf(no_emoji(doc_html(pub_doc(p, images=True))))
    if pdf and got:
        with open(path, "wb") as f:
            f.write(pdf)
        got["pdf_sig"] = sig
        with open(pub_cache_path(p["id"]), "w", encoding="utf-8") as f:
            json.dump(got, f, default=str)
    return pdf


def pub_cache_drop(pid):
    for ext in ("json", "pdf"):
        try:
            os.remove(pub_cache_path(pid, ext))
        except OSError:
            pass


def pub_cache_cycle():
    """The scheduler's turn: the first editorial due a refresh gets one. One a turn, so a print never holds the rest up."""
    from piquet.scheduler import BRIEF_RETRY  # imported when called: defined later
    for p in sorted(pubs().values(), key=lambda x: x["updated"]):
        if time.time() < BRIEF_RETRY.get("pub:" + p["id"], 0) or not pub_cache_due(p):
            continue
        try:
            pub_cache_build(p)
            record("editorial", "cache", "ok", f"{p['name']}: refreshed from the newest {'handoff' if p['kind'] == 'handoff' else 'brief'}")
        except LookupError:
            BRIEF_RETRY["pub:" + p["id"]] = time.time() + 900
        except Exception as e:
            BRIEF_RETRY["pub:" + p["id"]] = time.time() + 900
            record("editorial", "cache", "fail", f"{p['name']} could not be refreshed: {e}", traceback.format_exc())
        return


def pub_cache_public(p):
    """For the Editorial page: when its copy was taken, and what it waits for."""
    got = pub_cache_get(p)
    return {"cache_at": (got or {}).get("at"), "cache_waiting": bool(got) and (p.get("cache") or {}).get("mode") == "brief"
            and got.get("src_at", 0) < pub_cache_source_at(p)}


def pub_for_dossier(did):
    """(a dossier's editorial, made just now): the one Editorial mode on that dossier opens. The first time,
    it starts from the dossier's layout, and editorial pages the attachment had move into it; the attachment
    goes back to its plain layout, kept in its history."""
    d = dossier(did)
    if not d:
        raise LookupError("No such dossier")
    mine = [p for p in pubs().values() if p.get("of") == did]
    if mine:
        return max(mine, key=lambda p: p["updated"]), False
    lay = d["format"].get("layout") or {}
    seed = {k: v for k, v in doc_layout(lay).items() if k in LAYOUT_KEYS}
    p = pub_save(clean_pub({"kind": "publication", "name": f"{d['name']} editorial", "src": did, "from": "latest", "of": did, "layout": seed}))
    if lay.get("plan"):
        layout_set(did, dict(lay, plan=None))
    return p, True


def pub_attach(p, did):
    """Makes a publication a dossier's attachment, in place of the one it had (kept in its history). The
    attachment keeps a dossier's rule: a story with no place on its pages runs on after them."""
    if not dossier(did):
        raise LookupError("No such dossier")
    layout_set(did, dict(p["layout"], solo=False))
    return dossier(did)["format"]["layout"]


def pub_save(p):
    all_ = pubs()
    all_[p["id"]] = p
    if len(all_) > PUBS_MAX:
        raise ValueError(f"{PUBS_MAX} publications at most. Delete one first.")
    if len(json.dumps(all_)) > PUBS_BYTES:
        raise ValueError("Publications hold 16 MB at most. Remove a picture.")
    kv_set("pubs", all_)
    rev_put("pub", p["id"], p)
    return p


def _pub_back(pid, row):
    all_ = pubs()
    if pid in all_:
        raise ValueError("Something with that id is already there.")
    pub_save(row["pub"])


def _layout_back(lid, row):
    rows = saved_layouts()
    if any(x["id"] == lid for x in rows):
        raise ValueError("Something with that id is already there.")
    x = row["layout"]
    kv_set("layouts_saved", [q for q in rows if q["name"].lower() != str(x.get("name") or "").lower()] + [x])


def _pub_get(pid):
    p = pubs().get(pid)
    if not p:
        raise LookupError("No such publication")
    return p


TRASH_HOOKS["pub"] = {"restore": _pub_back}
TRASH_HOOKS["layout"] = {"restore": _layout_back}
REV_KINDS["pub"] = {"label": "Publication", "need": "ab:editorial", "get": _pub_get,
                    "put": lambda pid, doc, actor: pub_save(clean_pub(dict(doc, id=pid), _pub_get(pid)))}


def pub_doc(p, images="plan", links=True, link=short_url):
    """The publication's document, from the brief or handoff it is built on."""
    c = db()
    if p["kind"] == "handoff":
        got = pub_cache_get(p)
        if got and got.get("h"):
            return handoff_doc(got["h"], p["layout"], links, link, images)
        r = c.execute("SELECT data FROM handoffs WHERE id=?", (p["from"],)).fetchone() or c.execute("SELECT data FROM handoffs ORDER BY created DESC LIMIT 1").fetchone()
        if not r:
            raise LookupError("No handoff yet. Build one on the Handoffs page first.")
        return handoff_doc(json.loads(r[0]), p["layout"], links, link, images)
    b, d = pub_brief(p)
    return brief_doc(b, links, link, p["layout"], d, images)


def pub_brief(p, live=False):
    """(the brief a publication is built on, as its dossier reads it, that dossier): its kept copy, unless live."""
    if not live and p.get("id"):
        got = pub_cache_get(p)
        if got and got.get("b"):
            return got["b"], dossier(p["src"]) if p["src"] else None
    c = db()
    if p["from"] == "day":
        return mag_day(), None
    r = None if p["from"] == "current" else c.execute("SELECT data FROM briefs WHERE id=?", (p["from"],)).fetchone() or c.execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
    if not r and p["from"] != "current":
        raise LookupError("No brief yet. Build one on the Brief page first.")
    b, d = current_brief() if p["from"] == "current" else json.loads(r[0]), dossier(p["src"]) if p["src"] else None
    return (dossier_scope(d, focus_brief(d, b) if focus_on(d) else b), d) if d else (b, None)


def pub_catalog(p, src=""):
    """What a publication's sources offer, from what it is built on unless another source is named."""
    if p["kind"] == "handoff" and not src:
        r = db().execute("SELECT id FROM handoffs WHERE id=?", (p["from"],)).fetchone() or db().execute("SELECT id FROM handoffs ORDER BY created DESC LIMIT 1").fetchone()
        if not r:
            raise LookupError("No handoff yet. Build one on the Handoffs page first.")
        return brief_catalog({}, p["layout"], None, f"h:{r[0]}")
    b, d = pub_brief(p)
    return brief_catalog(b, p["layout"], d, src)


def pub_file(p, as_, src=""):
    """(code, body, type) of a publication: on screen, in the editor, as a book, the PDF or the text file."""
    if as_ == "catalog":
        return 200, pub_catalog(p, src)
    if as_ in ("html", "edit", "read"):
        return 200, no_emoji(doc_html(pub_doc(p), preview=True, edit=as_ == "edit", read=as_ == "read")), "text/html"
    if as_ == "text":
        return 200, doc_text(pub_doc(p)), "text/plain"
    if not browser_bin():
        return 400, {"error": "PDFs need Chrome or Chromium on this machine. Open the text file instead."}
    if as_ == "zine":
        # Two pages to a landscape sheet in saddle-stitch order: print two-sided, flip on the short edge, fold, staple.
        pdf = html_pdf(no_emoji(doc_html(pub_doc(p, images=True), zine=True)))
        return (200, pdf, "application/pdf") if pdf else (502, {"error": "Chrome could not print the zine. The Log has the reason."})
    pdf = pub_pdf(p) if p.get("id") in pubs() else html_pdf(no_emoji(doc_html(pub_doc(p, images=True))))
    return (200, pdf, "application/pdf") if pdf else (502, {"error": "Chrome could not print the PDF. The Log has the reason."})


def pub_send(p, ids):
    """Send a publication to the dossiers picked: its PDF, or the text file when one is sealed or Chrome cannot print."""
    doc, sent, errs = pub_doc(p, images=True), [], []
    pdf = pub_pdf(p) if p.get("id") in pubs() and browser_bin() else html_pdf(no_emoji(doc_html(doc)))
    slug = re.sub(r"[^\w-]+", "-", p["name"].lower()).strip("-") or "publication"
    for d in [dossier(i) for i in ids]:
        if not d or not d["topic"]:
            continue
        att, name = (pdf, f"{slug}.pdf") if pdf and not d["encrypt"].get("on") else (doc_text(doc), f"{slug}.txt")

        def lighter():
            # Too large for the push (a magazine with its pictures often is): the PDF without pictures, then the text file.
            bare = html_pdf(no_emoji(doc_html(pub_doc(p, images=False)))) if browser_bin() else None
            if bare:
                yield bare, f"{slug}.pdf", "\n\nThe PDF was too large to send, so it goes without its pictures."
            yield doc_text(doc), f"{slug}.txt", "\n\nThe PDF was too large to send, so the text file is attached instead."
        try:
            # The time keeps a corrected issue sent again within 2 hours from being dropped as a repeat.
            deliver(d, "request", heading(d, doc["title"], doc["precedence"]), f"{post_text(doc)}\n\nSent {when_text(time.time())}", None, att, name, force_attach=True,
                    lighter=lighter if name.endswith(".pdf") else None)
            sent.append(d["name"])
        except Exception as e:
            errs.append(f"{d['name']}: {e}"[:200])
    p["sent"] = time.time()
    if p["id"] in pubs():
        pub_save(p)
    return {"sent": sent, "errors": errs}


def post_text(doc, limit=0):
    """What a post or push says about a document: its title, its date, the bottom line and the top stories."""
    tops = [e["headline"] for s in doc.get("sections") or [] for e in s["items"] if e["kind"] == "event"][:3]
    if not tops:
        # An intel update of theaters alone: each theater and its line.
        tops = [f"{e['name']}: {e['lines'][0]}" for s in doc.get("sections") or [] for e in s["items"] if e["kind"] == "stat" and e.get("lines")][:4]
    L = [doc["title"].title(), doc.get("date") or doc["dtg"], "", " ".join(doc.get("summary") or [])] + [f"- {t}" for t in tops]
    t = re.sub(r"\n{3,}", "\n\n", "\n".join(L)).strip()
    return t[:limit - 1].rsplit(" ", 1)[0] + "…" if limit and len(t) > limit else t


# ================================================================ Wormhole (a magazine online for 24 hours)

# A publication's PDF put on wormhole.app, the free end-to-end encrypted file service, so a dossier gets a QR
# code and a link instead of a file too large to push. Wormhole has no published API; this follows the calls
# its own web page makes, as the open source wormhole-cli does. The file is encrypted here before it leaves:
# a 16-byte master key gives, by HKDF-SHA256, the reader token, the metadata key and the content key; the
# content is RFC 8188 aes128gcm in 64 KiB records; the torrent that describes it is AES-128-GCM. The key sits
# only after the # in the link, which browsers never send, so Wormhole holds nothing it can read. Files up to
# 5 GB stay on its servers 24 hours. After the upload, the room is read back and its metadata decrypted, to be
# sure the link opens. Pure Python, with the cryptography package used instead when it is installed.
WH_API = "https://wormhole.app/api"
WH_SITE = "https://wormhole.app"
WH_RECORD = 64 * 1024
WH_MAX = 500_000_000
WH_JOBS = {}


def _aes128_tables():
    te = [[0] * 256 for _ in range(4)]
    for x in range(256):
        s = SBOX[x]
        s2 = _xt(s)
        s3 = s2 ^ s
        w = (s2 << 24) | (s << 16) | (s << 8) | s3
        for i in range(4):
            te[i][x] = ((w >> (8 * i)) | (w << (32 - 8 * i))) & 0xFFFFFFFF
    return te


_TE = None


class Aes128:
    """AES-128 encryption of single blocks, table driven: what GCM's counter mode needs."""

    def __init__(self, key):
        global _TE
        if _TE is None:
            _TE = _aes128_tables()
        w = [int.from_bytes(key[i:i + 4], "big") for i in range(0, 16, 4)]
        rcon = 1
        for i in range(4, 44):
            t = w[i - 1]
            if i % 4 == 0:
                t = ((t << 8) & 0xFFFFFFFF) | (t >> 24)
                t = (SBOX[t >> 24] << 24) | (SBOX[(t >> 16) & 255] << 16) | (SBOX[(t >> 8) & 255] << 8) | SBOX[t & 255]
                t ^= rcon << 24
                rcon = _xt(rcon)
            w.append(w[i - 4] ^ t)
        self.rk = w

    def block(self, b):
        rk, (t0, t1, t2, t3) = self.rk, _TE
        s0, s1, s2, s3 = (int.from_bytes(b[0:4], "big") ^ rk[0], int.from_bytes(b[4:8], "big") ^ rk[1],
                          int.from_bytes(b[8:12], "big") ^ rk[2], int.from_bytes(b[12:16], "big") ^ rk[3])
        for r in range(1, 10):
            k = 4 * r
            s0, s1, s2, s3 = (t0[s0 >> 24] ^ t1[(s1 >> 16) & 255] ^ t2[(s2 >> 8) & 255] ^ t3[s3 & 255] ^ rk[k],
                              t0[s1 >> 24] ^ t1[(s2 >> 16) & 255] ^ t2[(s3 >> 8) & 255] ^ t3[s0 & 255] ^ rk[k + 1],
                              t0[s2 >> 24] ^ t1[(s3 >> 16) & 255] ^ t2[(s0 >> 8) & 255] ^ t3[s1 & 255] ^ rk[k + 2],
                              t0[s3 >> 24] ^ t1[(s0 >> 16) & 255] ^ t2[(s1 >> 8) & 255] ^ t3[s2 & 255] ^ rk[k + 3])
        S = SBOX
        out = []
        for a, b_, c, d in ((s0, s1, s2, s3), (s1, s2, s3, s0), (s2, s3, s0, s1), (s3, s0, s1, s2)):
            out.append((S[a >> 24] << 24) | (S[(b_ >> 16) & 255] << 16) | (S[(c >> 8) & 255] << 8) | S[d & 255])
        return b"".join((o ^ rk[40 + i]).to_bytes(4, "big") for i, o in enumerate(out))


class Gcm:
    """AES-128-GCM with a nonce of any length (Wormhole's metadata takes a 16-byte one), no extra data."""
    R = 0xE1 << 120

    def __init__(self, key, pure=False):
        self.key = bytes(key)
        try:
            if pure:
                raise ImportError("pure Python asked for")
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            self.fast = AESGCM(self.key)
            return
        except Exception:
            self.fast = None
        self.aes = Aes128(self.key)
        h = int.from_bytes(self.aes.block(bytes(16)), "big")
        p = []
        for _ in range(128):
            p.append(h)
            h = (h >> 1) ^ (self.R if h & 1 else 0)
        # 16 tables of 256: the product of H with each byte in each place, so a block is 16 lookups.
        self.t = [[0] * 256 for _ in range(16)]
        for i in range(16):
            row = self.t[i]
            for j in range(8):
                v, bit = p[8 * i + 7 - j], 1 << j
                for b in range(bit, 256, 2 * bit):
                    for c in range(b, b + bit):
                        row[c] ^= v

    def _mul(self, x):
        t, y = self.t, 0
        for i in range(16):
            y ^= t[i][(x >> (120 - 8 * i)) & 255]
        return y

    def _ghash(self, data, y=0):
        for i in range(0, len(data), 16):
            blk = data[i:i + 16]
            y = self._mul(y ^ int.from_bytes(blk + bytes(16 - len(blk)), "big"))
        return y

    def _j0(self, nonce):
        if len(nonce) == 12:
            return nonce + b"\x00\x00\x00\x01"
        y = self._ghash(nonce)
        y = self._mul(y ^ (len(nonce) * 8))
        return y.to_bytes(16, "big")

    def _ctr(self, j0, data):
        c0, pre = int.from_bytes(j0[12:], "big"), j0[:12]
        ks = b"".join(self.aes.block(pre + ((c0 + 1 + i) & 0xFFFFFFFF).to_bytes(4, "big")) for i in range((len(data) + 15) // 16))
        return (int.from_bytes(data, "big") ^ int.from_bytes(ks[:len(data)], "big")).to_bytes(len(data), "big") if data else b""

    def encrypt(self, nonce, data):
        """data encrypted, then its 16-byte tag."""
        if self.fast:
            return self.fast.encrypt(nonce, data, None)
        j0 = self._j0(nonce)
        ct = self._ctr(j0, data)
        s = self._mul(self._ghash(ct) ^ (len(ct) * 8))
        return ct + (int.from_bytes(self.aes.block(j0), "big") ^ s).to_bytes(16, "big")

    def decrypt(self, nonce, data):
        if self.fast:
            return self.fast.decrypt(nonce, data, None)
        ct, tag = data[:-16], data[-16:]
        j0 = self._j0(nonce)
        s = self._mul(self._ghash(ct) ^ (len(ct) * 8))
        if not hmac.compare_digest((int.from_bytes(self.aes.block(j0), "big") ^ s).to_bytes(16, "big"), tag):
            raise ValueError("The file does not open with this key.")
        return self._ctr(j0, ct)


def hkdf(ikm, salt, info, n):
    """HKDF-SHA256 (RFC 5869), up to 32 bytes."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:n]


def ece_encrypt(master, data, salt=None):
    """RFC 8188 aes128gcm, as Wormhole keeps a file: a header, then records with a delimiter of 1, the last of 2."""
    salt = salt or os.urandom(16)
    g = Gcm(hkdf(master, salt, b"Content-Encoding: aes128gcm\x00", 16))
    base = hkdf(master, salt, b"Content-Encoding: nonce\x00", 12)
    per, out, seq = WH_RECORD - 17, [salt + WH_RECORD.to_bytes(4, "big") + b"\x00"], 0
    chunks = [data[i:i + per] for i in range(0, len(data), per)] or [b""]
    if len(chunks[-1]) == per:
        chunks.append(b"")
    for i, c in enumerate(chunks):
        nonce = base[:8] + (int.from_bytes(base[8:], "big") ^ seq).to_bytes(4, "big")
        out.append(g.encrypt(nonce, c + (b"\x02" if i == len(chunks) - 1 else b"\x01")))
        seq += 1
    return b"".join(out)


def ece_decrypt(master, enc):
    salt, rs = enc[:16], int.from_bytes(enc[16:20], "big")
    g = Gcm(hkdf(master, salt, b"Content-Encoding: aes128gcm\x00", 16))
    base = hkdf(master, salt, b"Content-Encoding: nonce\x00", 12)
    out, pos, seq = [], 21 + enc[20], 0
    while pos < len(enc):
        nonce = base[:8] + (int.from_bytes(base[8:], "big") ^ seq).to_bytes(4, "big")
        rec = g.decrypt(nonce, enc[pos:pos + rs]).rstrip(b"\x00")
        out.append(rec[:-1])
        pos, seq = pos + rs, seq + 1
    return b"".join(out)


def bencode(v):
    if isinstance(v, int):
        return f"i{v}e".encode()
    if isinstance(v, (bytes, str)):
        v = v.encode() if isinstance(v, str) else v
        return str(len(v)).encode() + b":" + v
    if isinstance(v, list):
        return b"l" + b"".join(bencode(x) for x in v) + b"e"
    return b"d" + b"".join(bencode(k) + bencode(v[k]) for k in sorted(v, key=lambda k: k.encode() if isinstance(k, str) else k)) + b"e"


def wh_piece_length(n):
    """The torrent piece length Wormhole's client picks for a file of about n encrypted bytes."""
    base = 16384 if n < 1024 else max(16384, 1 << int(math.floor(math.log2(n / 1024) + 0.5)))
    least = -(-min(n, 5_000_000) // 16384) * 16384
    return max(base, least)


def wh_torrent(name, enc, piece):
    """(the torrent describing the encrypted file, its info hash in hex)."""
    pieces = b"".join(hashlib.sha1(enc[i:i + piece]).digest() for i in range(0, len(enc), piece)) or hashlib.sha1(b"").digest()
    info = {"length": len(enc), "name": name, "nonce": secrets.token_hex(16), "piece length": piece, "pieces": pieces, "private": 1}
    url = "wss://wormhole.app/websocket"
    t = {"announce": url, "announce-list": [[url]], "created by": "WebTorrent/0108", "creation date": int(time.time()),
         "info": info, "private": 1, "url-list": []}
    return bencode(t), hashlib.sha1(bencode(info)).hexdigest()


def wh_size_mb(n):
    """The size Wormhole shows, as its client rounds it."""
    raw, k = n / 1_000_000, 1
    q = round(raw)
    while q > 100:
        k *= 10
        q = round(raw / k)
    return q * k


def wh_call(method, url, body=None, token=None, extra=None, timeout=60):
    """One request to Wormhole or its storage, as JSON when a dict goes or comes back."""
    if BW["block"]:
        raise DataCapReached(f"Data cap reached: {BW['why']}")
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    h = {"User-Agent": CFG["user_agent"], "Accept": "application/json", "Origin": WH_SITE, "Referer": WH_SITE + "/"}
    if isinstance(body, dict):
        h["Content-Type"] = "application/json"
    if token is not None:
        h["Authorization"] = f"Bearer sync-v1 {base64.b64encode(token).decode()}"
    h.update(extra or {})
    h = {k: v for k, v in h.items() if v is not None}
    with NET_SLOTS:
        with OPENER.open(Request(url, data=data, headers=h, method=method), timeout=timeout) as r:
            raw = r.read()
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def wormhole_publish(data, name, step=lambda t: None):
    """Put a file on Wormhole, encrypted here. {url, room, expires, size}. Raises when any step fails."""
    if len(data) > WH_MAX:
        raise ValueError("Too large for Wormhole's servers.")
    master, salt = os.urandom(16), os.urandom(16)
    reader = hkdf(master, salt, b"authentication", 16)
    step("Opening a room")
    room = wh_call("POST", f"{WH_API}/room", {"readerToken": base64.b64encode(reader).decode(), "salt": base64.b64encode(salt).decode()})
    rid, writer = room.get("id"), base64.b64decode(room.get("writerToken") or "")
    if not rid or not writer or not re.fullmatch(r"[\w-]{1,40}", rid):
        raise RuntimeError("Wormhole did not open a room. Its site may have changed.")
    wh_call("PATCH", f"{WH_API}/room/{rid}/uploader-online", None, writer)
    step("Encrypting")
    enc = ece_encrypt(master, data)
    piece = wh_piece_length(len(data) + len(data) // 10)
    torrent, info_hash = wh_torrent(name, enc, piece)
    iv = os.urandom(16)
    meta = iv + Gcm(hkdf(master, salt, b"metadata", 16)).encrypt(iv, torrent)
    wh_call("PATCH", f"{WH_API}/room/{rid}", {"infoHash": info_hash, "encryptedTorrentFile": base64.b64encode(meta).decode(),
                                              "multiFile": False, "sizeMb": wh_size_mb(len(enc))}, writer)
    n = -(-len(enc) // piece)
    toks = wh_call("POST", f"{WH_API}/room/{rid}/b2/auth-upload", {"numTokens": min(n, 10)}, writer)
    toks = toks if isinstance(toks, list) else toks.get("tokens") or []
    if not toks:
        raise RuntimeError("Wormhole gave no place to upload to.")
    for i in range(n):
        step(f"Uploading {i + 1} of {n}")
        part, tok = enc[i * piece:(i + 1) * piece], toks[i % len(toks)]
        wh_call("POST", tok["uploadUrl"], part, extra={"Authorization": tok["authorizationToken"], "X-Bz-File-Name": f"{rid}/{i}",
                                                       "X-Bz-Content-Sha1": hashlib.sha1(part).hexdigest(), "Content-Type": "application/octet-stream",
                                                       "Origin": None, "Referer": None, "Accept": None}, timeout=300)
    wh_call("POST", f"{WH_API}/room/{rid}/b2/finish-upload", {"success": True}, writer)
    # Read back: the room opens with the link's key, and its metadata decrypts to what was sent.
    step("Checking the link")
    back_salt = base64.b64decode(wh_call("GET", f"{WH_API}/room/{rid}/salt").get("salt") or "")
    got = wh_call("GET", f"{WH_API}/room/{rid}", None, hkdf(master, back_salt, b"authentication", 16))
    em = base64.b64decode(got.get("encryptedTorrentFile") or "")
    if back_salt != salt or Gcm(hkdf(master, back_salt, b"metadata", 16)).decrypt(em[:16], em[16:]) != torrent:
        raise RuntimeError("The link did not open after the upload.")
    life = as_int(room.get("lifetime"), 86400) or 86400
    exp = (room.get("expiresAtTimestampMs") or 0) / 1000 or time.time() + life
    return {"url": f"{WH_SITE}/{rid}#{base64.urlsafe_b64encode(master).decode().rstrip('=')}", "room": rid, "expires": exp, "size": len(enc),
            "downloads": as_int(room.get("maxDownloads"), 0)}


def qr_png(text):
    """A QR code as PNG bytes (drawn by Chrome), or None without Chrome."""
    svg = qr_svg(text, 10)
    return html_png(f"<!doctype html><meta charset=utf-8><style>html,body{{margin:0;background:#fff}}svg{{display:block;width:560px;height:560px}}</style>{svg}", 560, 560)


def pub_wormhole(pid, did, job=None):
    """A publication's PDF on Wormhole, and its QR code and link pushed to one dossier. Kept on the publication."""
    st = WH_JOBS.setdefault(job or pid, {})
    step = lambda t: st.update(step=t)
    p = pubs().get(pid)
    d = dossier(did)
    if not p or not d or not d["topic"]:
        raise LookupError("Pick a publication and a dossier.")
    step("Printing the PDF")
    pdf = pub_pdf(p) if browser_bin() else None
    if not pdf:
        raise ValueError("The PDF could not be printed; Wormhole needs it.")
    slug = re.sub(r"[^\w-]+", "-", p["name"].lower()).strip("-") or "magazine"
    w = wormhole_publish(pdf, f"{slug}.pdf", step)
    until = datetime.fromtimestamp(w["expires"], TZ).strftime("%a %d %b %H:%M")
    step("Sending the code")
    png = qr_png(w["url"])
    body = (f"Scan the code or open the link to read {p['name']}. It works until {until}"
            + (f" or for {w['downloads']} downloads" if w.get("downloads") else "") + f".\n\n{w['url']}")
    deliver(d, "request", f"{p['name']}: read online", body, w["url"], png, f"{slug}-qr.png" if png else None, force_attach=bool(png))
    p = pubs().get(pid) or p
    p["wormhole"] = {"url": w["url"], "until": w["expires"], "at": time.time(), "to": d["name"], "mb": round(w["size"] / 1048576, 1), "downloads": w.get("downloads", 0)}
    pub_save(p)
    record("push", d["name"], "ok", f"{p['name']} put on Wormhole until {until} and its code sent to {d['name']}")
    return p["wormhole"]


def wormhole_start(pid, did):
    """Publishing runs on its own; the page asks how it is going."""
    job = "wh" + secrets.token_hex(4)
    WH_JOBS[job] = {"step": "Starting", "done": False}

    def run():
        try:
            WH_JOBS[job].update(done=True, result=pub_wormhole(pid, did, job), step="Done")
        except Exception as e:
            log(f"Wormhole: {e}")
            WH_JOBS[job].update(done=True, error=str(e)[:300])
    threading.Thread(target=run, daemon=True).start()
    return {"job": job}


def wormhole_size(pid):
    """What publishing uploads: the PDF, about a hundredth more once encrypted."""
    p = pubs().get(pid)
    if not p:
        raise LookupError("No such publication")
    pdf = pub_pdf(p) if browser_bin() else None
    if not pdf:
        raise ValueError("The PDF could not be printed; Wormhole needs it.")
    return {"mb": round(len(pdf) * 1.01 / 1048576, 2), "dossiers": [{"id": d["id"], "name": d["name"]} for d in dossiers() if d["active"] and d["topic"]]}


# ================================================================ magazines

# A full magazine from the last 24 hours, made in one press: a cover and contents, the day in brief, the lead
# stories each with its picture, the reader's focus, then the world, home, the War Room, forces and commands,
# infrastructure and cyber, voices, follow-ups and what is coming up, each chapter opened by a page of its
# own. Every page is plan blocks that pick their stories by rule, so it is an editorial like any other: the
# editor moves, swaps and changes anything, and Update editorial draws it again from the newest day.
# The builder paces the book (never three dense pages running: a map, the figures or a picture page goes
# between; a spread opens on a left-hand page) and sets how much each story shows so the issue lands near
# the pages asked for. Past the most pages, the lowest ranked Routine stories are left out, and editorial
# mode lists them under Left out: never dropped silently.
# A magazine reads in five to ten minutes: about 16 to 24 pages, covers included.
MAG_PAGES = (16, 24)
MAG_LEVEL = "PRIORITY"   # the lowest precedence a magazine takes unless its preset says otherwise: no Routine
MAG_FLASH_GROUPS = 2     # groups with a FLASH story that get a page of their own
MAG_ENC_PAGES = 2        # encyclopedia pages a trace or profile brings, its first ones
MAG_ITEMS = 60          # stories per zone and region a magazine's day keeps, instead of a brief's ten
MAG_HOURS = 24
MAG_CAPS = {"ao": 40, "conus": 60, "region": 20}
_MAG_DAY = {"b": None, "at": 0}
# Chapters: their title, the sections they hold, in the order they read.
MAG_CHAPTERS = {
    "world": ("The world", ("oconus", "developing")),
    "home": ("At home", ("homefront", "conus")),
    "war": ("War Room", ("war", "groups")),
    "forces": ("Forces and commands", ("deps", "commands")),
    "infra": ("Infrastructure and cyber", ("cip", "kev")),
    "voices": ("Voices", ("wire", "shows", "radio", "social")),
    "follow": ("Follow-ups", ("traces", "profiles", "desk")),
    "coming": ("Coming up", ()),
}
MAG_PRESETS = {
    "daily": {"name": "Piquet Daily", "about": "The lead stories, your focus, then the world, home, the War Room and the rest",
              "order": ("world", "home", "war", "forces", "infra", "voices", "follow", "coming"), "theme": "magazine", "lead": 3, "focus": "mine"},
    "security": {"name": "Security", "about": "The busiest theater as the focus, then the War Room with its theaters' and commands' pages, forces and commands",
                 "order": ("war", "forces", "world", "infra", "home", "voices", "follow", "coming"), "theme": "field", "lead": 2, "focus": "auto:war"},
    "home": {"name": "Home first", "about": "Your area, the country and politics lead; the world after",
             "order": ("home", "world", "war", "forces", "infra", "voices", "follow", "coming"), "theme": "newspaper", "lead": 3, "focus": "home"},
    "world": {"name": "World tour", "about": "Region by region, then the War Room and home",
              "order": ("world", "war", "forces", "home", "infra", "voices", "follow", "coming"), "theme": "modern", "lead": 3, "focus": "mine"},
    "long": {"name": "Long read", "about": "Priority and higher only, set roomy: fewer stories, each in full",
             "order": ("world", "home", "war", "follow"), "theme": "magazine", "lead": 5, "focus": "mine", "pages": (20, 40), "level": "PRIORITY"},
}
MAG_FOCUS = {"mine": "My priorities", "home": "Home", "auto:war": "The busiest War Room theater"}
# The cover each theme reads best with.
MAG_COVERS = {"newspaper": "broadsheet", "field": "report", "modern": "poster", "print": "title", "typewriter": "report"}
MAG_OWN_MAX = 20
MAG_PIC_MAX, MAG_PIC_BYTES = 48, 12_000_000   # a magazine's pictures, all told
# How much a story shows, densest last: each step sets the looks of the busy sections.
MAG_DENSE_MAX = 1   # the tightest density step a magazine goes to
MAG_DENSITY = (
    {"news": "long", "power": "power", "list": "news"},
    {"news": "long", "power": "power", "list": "list", "developing": "news"},
    {"news": "news", "list": "list"},
    {"news": "news", "list": "list", "conus": "list", "developing": "list"},
    {"news": "list", "list": "list"},
)


def mag_day():
    """The last 24 hours as a brief, with every zone's and region's stories, made once in ten minutes."""
    if not _MAG_DAY["b"] or time.time() - _MAG_DAY["at"] > 600:
        _MAG_DAY.update(b=make_brief("CUR", pic=PICTURE if PICTURE.get("clusters") else None,
                                     opts={"save": False, "hours": MAG_HOURS, "items": MAG_ITEMS}), at=time.time())
        _MAG_DAY["b"].update(title="The last 24 hours", edition="Daily", caps=MAG_CAPS)
    return _MAG_DAY["b"]


def mag_presets():
    """The presets that ship, then the editor's own."""
    own = {x["id"]: dict(x["opts"], name=x["name"], about="Your preset", own=True) for x in kv_get("mag_presets", []) or []}
    return {**MAG_PRESETS, **own}


def mag_focus_ok(f):
    return f in MAG_FOCUS or bool(re.fullmatch(r"[wgc]:[\w-]{1,40}", f)) or f[:2] in ("r:", "k:") and any(x["id"] == f for x in scope_menu())


def mag_theme_ok(t):
    return known(t, THEMES) or t.startswith("own:") and any(x.get("id") == t[4:] for x in kv_get("themes_saved") or [])


def mag_opts(b):
    """A magazine's choices, checked: a preset (one that ships or the editor's own), theme, focus, pages,
    chapters, leads and the lowest precedence it takes."""
    b = b if isinstance(b, dict) else {}
    all_ = mag_presets()
    pid = b.get("preset") if b.get("preset") in all_ else "daily"
    pre = all_[pid]
    lo, hi = (b.get("pages") if isinstance(b.get("pages"), list) and len(b["pages"]) == 2 else pre.get("pages") or MAG_PAGES)
    lo, hi = max(8, min(150, as_int(lo, MAG_PAGES[0]))), max(8, min(150, as_int(hi, MAG_PAGES[1])))
    focus = str(b.get("focus") or pre.get("focus") or "mine")
    if not mag_focus_ok(focus):
        focus = "mine"
    theme = str(b.get("theme") or pre["theme"])
    order = [c for c in (b.get("order") if isinstance(b.get("order"), list) else pre["order"]) if c in MAG_CHAPTERS]
    lv = b.get("level") or pre.get("level") or MAG_LEVEL
    return {"preset": pid, "name": clean(str(b.get("name") or ""))[:80] or pre["name"],
            "theme": theme if mag_theme_ok(theme) else pre["theme"] if mag_theme_ok(pre["theme"]) else "magazine", "focus": focus,
            "pages": [min(lo, hi), max(lo, hi)], "order": list(dict.fromkeys(order)) or list(pre["order"]), "lead": max(1, min(6, as_int(b.get("lead"), pre["lead"]))),
            "level": lv if lv in LEVELS else "", "pics": b.get("pics", pre.get("pics", True)) is not False, "picks": mag_picks(b.get("picks"))}


def mag_picks(x):
    """The editor's own picks: stories taken out, and the lead of the lead pages (lead0, lead1...), the focus
    and each chapter, by event id."""
    x = x if isinstance(x, dict) else {}
    ok = lambda i: isinstance(i, str) and re.fullmatch(r"[\w:.-]{1,80}", i)
    lead = x.get("lead") if isinstance(x.get("lead"), dict) else {}
    keys = {f"lead{i}" for i in range(6)} | {"focus"} | set(MAG_CHAPTERS)
    return {"out": [i for i in dict.fromkeys(x.get("out") if isinstance(x.get("out"), list) else []) if ok(i)][:400],
            "lead": {k: v for k, v in lead.items() if k in keys and ok(v)}}


def mag_focus_resolve(focus, b):
    """The busiest War Room theater for "auto:war" (my priorities when none is active); any other focus as it is."""
    if focus != "auto:war":
        return focus
    top = next((t for t in (b.get("war") or []) if t.get("events")), None)
    return "w:" + top["id"] if top else "mine"


def mag_preset_save(b):
    """Keeps a magazine's choices under a name, to make the same magazine again in one press."""
    name = clean(str(b.get("name") or ""))[:60]
    if not name:
        raise ValueError("Name this preset first")
    # A preset is made again on another day, so the day's picks are not kept with it.
    opts = {k: v for k, v in mag_opts(b.get("opts") or {}).items() if k not in ("preset", "name", "picks")}
    rows = [x for x in kv_get("mag_presets", []) or [] if x["name"].lower() != name.lower()]
    rows = (rows + [{"id": "own" + secrets.token_hex(4), "name": name, "opts": opts}])[-MAG_OWN_MAX:]
    kv_set("mag_presets", rows)
    return mag_options()


def mag_preset_delete(pid):
    kv_set("mag_presets", [x for x in kv_get("mag_presets", []) or [] if x["id"] != pid])
    return mag_options()


def mag_options():
    """What a magazine can be made with: presets, themes, focuses (every region, topic, theater, group and command), chapters."""
    return {"presets": [{"id": k, "name": v["name"], "about": v.get("about", ""), "own": bool(v.get("own")), "theme": v["theme"], "focus": v.get("focus", "mine"),
                         "pages": list(v.get("pages") or MAG_PAGES), "order": list(v["order"]), "lead": v["lead"], "level": v.get("level") or MAG_LEVEL,
                         "pics": v.get("pics", True) is not False} for k, v in mag_presets().items()],
            "themes": [{"id": k, "name": v["label"]} for k, v in THEMES.items()] + [{"id": "own:" + x["id"], "name": x["label"]} for x in kv_get("themes_saved") or []],
            "focus": [{"id": k, "name": v} for k, v in MAG_FOCUS.items()] + scope_menu(),
            "chapters": [{"id": k, "name": v[0]} for k, v in MAG_CHAPTERS.items()], "pages": list(MAG_PAGES), "levels": list(LEVELS)}


def mag_part(bid, p, x, y, w, h, s_, look, title="", src="", **rule):
    """A section spot that takes its stories by rule, skipping what pages before it placed."""
    L = SECTION_LOOKS[look]
    return {"id": bid, "k": "part", "s": s_, "p": p, "x": x, "y": y, "w": w, "h": h, "img": L["img"], "title": title, "src": src,
            "o": dict(L["set"], skip=True, rule={"on": True, "from": [{"s": s_, "src": src}], **rule})}


def mag_plan_pages(doc, lay, keys, roles, src="", loose=False):
    """A chapter's body as plan_auto sets it, its sections' stories at the looks the density step gives.
    loose: the last page keeps its true height, so a short chapter can share it."""
    secs = [s for k in keys for s in doc["sections"] if s["key"] == k and any(not e.get("alt") for e in s["items"])]
    if not secs:
        return []
    plan = plan_auto(dict(doc, sections=secs, empty=True, loose=loose), lay, roles)
    pages = [[] for _ in range(plan["pages"])]
    for x in plan["blocks"]:
        x["o"] = dict(x.get("o") or {}, skip=True)
        if src:
            x["src"] = src
        pages[x["p"]].append(x)
    return pages


def mag_dense(blocks):
    """A page with no picture, map or figures on it: only text."""
    return not any(x.get("img") or x["k"] in ("tmap", "dep", "com", "bal", "nums", "head", "map", "cal", "rep", "toc", "gfx") or (x.get("o") or {}).get("lead") for x in blocks)


def mag_total(n):
    """The pages a magazine of n plan pages prints: its cover and the plan. No back cover or Notes page: the issue
    ends on its end mark, on the last page."""
    return n + 1


def mag_end(lay):
    """A magazine's layout ending on the end mark: no back cover, no Notes page."""
    return dict(lay, back="", back_even=False, fav=dict(clean_fav(lay.get("fav")), end="issue"))


def mag_enc_pages():
    """[{name, ref}] the first drawn pages of the newest encyclopedia edition of each trace and profile kept that has
    one, as a graphic block takes them ("n:t:id|edition|page")."""
    from piquet.encpages import enc_drawn  # imported when called: defined later
    from piquet.encyclopedia import enc_list  # imported when called: defined later
    from piquet.profiles import entities_kept  # imported when called: defined later
    from piquet.traces import traces_list  # imported when called: defined later
    out = []
    owners = [("t:" + str(t.get("id")), t.get("title") or "") for t in traces_list()[:10]]
    owners += [("p:" + str(e.get("id")), (e.get("d") or {}).get("name") or "") for e in entities_kept()[:10]]
    for tid, name in owners:
        eds = [x for x in enc_list(tid) if x.get("on")]
        if not eds or not name:
            continue
        try:
            _, drawn = enc_drawn(tid, eds[0]["id"])
        except LookupError:
            continue
        out += [{"name": name, "ref": f"n:{tid}|{eds[0]['id']}|{p['key']}"} for p, _svg in drawn[:MAG_ENC_PAGES]]
    return out


# A War Room theater, command or group runs in a magazine as one of its PROSE pages, not a drawn map: the page this
# list names first that its newest edition has drawn (the map of the week, else its week in numbers, else the first).
MAG_OWNER_PAGES = {"theater": ("map", "numbers"), "command": ("map", "numbers", "cstrip"), "group": ("gmeet",)}


def mag_owner_ref(tid, prefer=None):
    """The graphic ref ("n:<owner>|<edition>|<page>") of one drawn PROSE page of an owner's newest edition that has
    one, or None. prefer: the page keys to look for first; with none of them drawn, the first drawn page (a group's
    asks for its meetings page only)."""
    from piquet.encpages import enc_drawn  # imported when called: defined later
    from piquet.encyclopedia import enc_list  # imported when called: defined later
    kind = "command" if tid.startswith("c:") else "group" if tid.startswith("g:") else "theater"
    prefer = prefer or MAG_OWNER_PAGES[kind]
    for ed in enc_list(tid):
        if not ed.get("on"):
            continue
        try:
            _, drawn = enc_drawn(tid, ed["id"])
        except LookupError:
            continue
        keys = [p["key"] for p, _svg in drawn if p.get("on", True)]
        pick = next((k for k in prefer if k in keys), None) or (keys[0] if keys and kind != "group" else None)
        if pick:
            return f"n:{tid}|{ed['id']}|{pick}"
    return None


def mag_owner_pages(theaters):
    """[(owner, ref)] the PROSE pages that break up a magazine's text: the day's busiest War Room theaters, then the
    commands they fall under, each once, those with no drawn edition left out."""
    out, seen = [], set()
    homes = {t["id"]: t.get("home") for t in com_theaters()}
    owners = [t["id"] for t in theaters[:4]]
    owners += list(dict.fromkeys(f"c:{homes[t]}" for t in owners if homes.get(t)))
    for o in owners:
        if o in seen:
            continue
        seen.add(o)
        ref = mag_owner_ref(o)
        if ref:
            out.append((o, ref))
    return out


def mag_gfx_page(bid, ref):
    return [{"id": bid, "k": "gfx", "s": "", "p": 0, "x": 0, "y": 0, "w": 12, "h": 24, "title": "", "fx": True, "v": {"g": ref}}]


def magazine_plan(b, opts, lay):
    """(plan, notes) for a magazine of this day: pages of blocks, their page types, and what was left out.
    The pages asked for count every page printed, the covers too. A story goes in once: what an earlier page
    took is not counted again where it would have shown up a second time."""
    b = dict(b, caps=b.get("caps") or MAG_CAPS)
    doc = brief_doc(b, layout=dict(lay, plan=None))
    R = b.get("reports") or {}
    n_sec = {s["key"]: len([e for e in s["items"] if not e.get("alt")]) for s in doc["sections"]}
    theaters = [t for t in (b.get("war") or []) if t.get("events")]
    focus = mag_focus_resolve(opts["focus"], b)
    picks = opts.get("picks") or {"out": [], "lead": {}}
    hide = [i for i in picks["out"] if i in R]
    pics = opts.get("pics", True)
    lead_of = {k: v for k, v in picks["lead"].items() if v in R and v not in hide}
    # Below the lowest precedence asked for nothing goes in: the issue's own filter leaves those levels out, where
    # the editor can see and change it (a list of every Routine story ran past what a plan keeps).
    cut_lv = LEVELS[LEVELS.index(opts["level"]) + 1:] if opts.get("level") else []
    gone = set(hide) | {i for i, r in R.items() if (r.get("level") or "ROUTINE") in cut_lv}
    if gone:
        for s_ in doc["sections"]:
            # The editor's own leads stand whatever their level, as a card placed by hand does.
            s_["items"] = [e for e in s_["items"] if e.get("id") in lead_of.values() or e.get("id") not in gone and not (e.get("kind") == "event" and e.get("level") in cut_lv)]
        n_sec.update({s_["key"]: len([e for e in s_["items"] if not e.get("alt")]) for s_ in doc["sections"]})
    owner_pages = mag_owner_pages(theaters)
    flash_groups = [g for g in b.get("groups") or [] if g.get("level") == "FLASH" and (g.get("lead") or [{}])[0].get("id") in R
                    and (g["lead"][0]["id"] not in gone or g["lead"][0]["id"] in lead_of.values())][:MAG_FLASH_GROUPS]
    # A trace or profile with an encyclopedia edition runs as its pages, not as a line in a summary.
    enc = mag_enc_pages() if "follow" in opts["order"] else []
    enc_off = {}   # the summary lines those pages take the place of, by section, as a block's taken-out keys
    if enc:
        names = {x["name"] for x in enc}
        for s_ in doc["sections"]:
            if s_["key"] in ("traces", "profiles"):
                enc_off[s_["key"]] = [item_key(e, s_["key"]) for e in s_["items"] if (e.get("name") or e.get("headline")) in names]
                s_["items"] = [e for e in s_["items"] if (e.get("name") or e.get("headline")) not in names]

    def home_of(i, d=None):
        """The section a story sits in, for a card that shows it."""
        return next((s_["key"] for s_ in (d or doc)["sections"] if any(e.get("id") == i for e in s_["items"])), "bluf")

    def pick_card(bid, i, h, title="", y=0, src="", d=None):
        return {"id": bid, "k": "card", "s": home_of(i, d), "p": 0, "x": 0, "y": y, "w": 12, "h": h, "title": title, "src": src, "fx": True,
                "v": {"ct": "article", "key": i, "ip": "top" if pics else "none", "is": 50, "len": "full"}}
    sdoc = None
    if focus[:2] in SCOPE_ALL:
        try:
            sdoc = brief_doc(outside_brief(focus, b)[0], layout=dict(lay, plan=None))
            for s_ in sdoc["sections"]:
                s_["items"] = [e for e in s_["items"] if e.get("id") not in hide]
        except LookupError:
            sdoc = None

    def build(level):
        roles = MAG_DENSITY[level]
        pages, kinds = [], []   # each page: its blocks (p set later), and its sheet type
        # the stories pages so far have placed, so the pages after count only the rest. A FLASH group's story is
        # kept for that group's own page (its card claims it wherever it sits), unless the editor made it a lead.
        taken = {g["lead"][0]["id"] for g in flash_groups} - set(lead_of.values())
        room = {"p": -1, "y": PLAN_ROWS}   # the last page a short chapter may share, and how far down it is filled

        def add(blocks, t="article"):
            pages.append(blocks)
            kinds.append(t)
            room.update(p=-1, y=PLAN_ROWS)

        def fresh(d):
            return dict(d, sections=[dict(s_, items=[e for e in s_["items"] if not (e.get("id") and e["id"] in taken)]) for s_ in d["sections"]])

        def take(d, keys, n=0):
            """The stories, best ranked first, a rule spot on these sections would pick next; they count as placed."""
            row = sorted((e for s_ in d["sections"] if s_["key"] in keys for e in s_["items"]
                          if e.get("kind") == "event" and not e.get("alt") and e.get("id") and e["id"] not in taken), key=lambda e: -e["rank"])
            got = list(dict.fromkeys(e["id"] for e in row))[:n] if n else list(dict.fromkeys(e["id"] for e in row))
            taken.update(got)
            return got

        def body(d, keys, src="", loose=False):
            pg = mag_plan_pages(fresh(d), lay, keys, roles, src, loose)
            take(d, keys)
            return pg

        def opener(key, title, s_, src="", d=None):
            # A chapter's own page: its name over its lead story, picture first; the editor's pick when there is one.
            if key in lead_of:
                taken.add(lead_of[key])
                lead = pick_card(f"op:{key}:lead", lead_of[key], 22, y=2, src=src, d=d)
            else:
                take(d or doc, (s_,), 1)
                lead = dict(mag_part(f"op:{key}:lead", 0, 0, 2, 12, 22, s_, "feature", src=src, n=1), fx=True)
            add([{"id": f"op:{key}", "k": "text", "s": "", "p": 0, "x": 0, "y": 0, "w": 12, "h": 2, "title": title, "text": "", "v": {"st": "head"}}, lead], "section")

        def chapter(blocks_list):
            """A chapter's pages, each section under its own heading. One short page shares the page before when
            there is room under what that page holds."""
            used = max((x["y"] + x["h"] for x in blocks_list[-1]), default=0)
            if len(blocks_list) == 1 and room["p"] >= 0 and room["y"] + used <= PLAN_ROWS:
                p_, y0 = room["p"], room["y"]
                pages[p_].extend(dict(x, y=x["y"] + y0) for x in blocks_list[0])
                room["y"] = y0 + used
                return
            for blocks in blocks_list:
                add(blocks)
            room.update(p=len(pages) - 1, y=max((x["y"] + x["h"] for x in pages[-1]), default=PLAN_ROWS))

        # The War Room's busiest theaters and their commands run as one PROSE page each, after its list, and
        # can break up a run of text before it (their pages, not drawn maps).
        breather = [mag_gfx_page(f"bm:{o}", ref) for o, ref in owner_pages if o != (focus[2:] if focus[:2] == "w:" else focus)]
        add([{"id": "toc", "k": "toc", "s": "", "p": 0, "x": 0, "y": 0, "w": 12, "h": 24, "title": "Inside", "v": {"leads": True}}], "contents")
        # The bottom line carries the day's numbers already; what changed fills the rest of its page.
        add([{"id": "head", "k": "head", "s": "", "p": 0, "x": 0, "y": 0, "w": 12, "h": 10 if n_sec.get("changes") else 24, "v": {}}]
            + ([mag_part("day:changes", 0, 0, 10, 12, 14, "changes", "briefing")] if n_sec.get("changes") else []))
        fb = [{"s": k, "src": ""} for k in ("oconus", "conus", "homefront") if n_sec.get(k)]
        fb_keys = tuple(x["s"] for x in fb)

        def lead_take(n):
            got = take(doc, ("bluf",), n)
            return got + (take(doc, fb_keys, n - len(got)) if len(got) < n else [])
        if pics:
            # The lead stories: one to a page, its picture large, with two more beside each other under it.
            for i in range(opts["lead"]):
                if f"lead{i}" in lead_of:
                    taken.add(lead_of[f"lead{i}"])
                    first = pick_card(f"lead{i}", lead_of[f"lead{i}"], 15, "The lead" if not i else "")
                else:
                    lead_take(1)
                    first = dict(mag_part(f"lead{i}", 0, 0, 0, 12, 15, "bluf", "feature", "The lead" if not i else "", n=1, fb=fb, empty="next"), fx=True)
                if not lead_take(2) and i:
                    add([dict(first, h=24)])
                    break
                cards = mag_part(f"lead{i}b", 0, 0, 15, 12, 9, "bluf", "cards", "Also leading" if not i else "", n=2, fb=fb, empty="next")
                cards["o"]["cols"] = 2
                add([first, dict(cards, fx=True)])
        else:
            # Without pictures the leads share one page: the lead in full, the rest under it.
            if "lead0" in lead_of:
                taken.add(lead_of["lead0"])
                first = pick_card("lead0", lead_of["lead0"], 7, "The lead")
            else:
                lead_take(1)
                first = mag_part("lead0", 0, 0, 0, 12, 7, "bluf", "feature", "The lead", n=1, fb=fb, empty="next")
            lead_take(opts["lead"] * 3 - 1)
            add([dict(first, fx=False),
                 mag_part("lead0b", 0, 0, 7, 12, 17, "bluf", "briefing", "Also leading", n=opts["lead"] * 3 - 1, fb=fb, empty="next")])
        # The focus: a theater, group or command with its spread and map, or the reader's own priorities, or home.
        if focus[:2] in SCOPE_ALL:
            name = scope_label(focus).split(" · ", 1)[-1]
            if name and sdoc:
                lead_s = next((k for k in ("oconus", "conus", "homefront") if any(not e.get("alt") for s in sdoc["sections"] if s["key"] == k for e in s["items"])), "")
                if lead_s and pics:
                    opener("focus", f"Focus: {name}", lead_s, focus, sdoc)
                ref = mag_owner_ref(focus[2:] if focus[0] == "w" else focus) if focus[0] in "wcg" else None
                if ref:
                    add(mag_gfx_page("focus:map", ref))
                for k in ("oconus", "conus", "war", "groups"):
                    pg = body(sdoc, (k,), focus)[:3]
                    if pg:
                        chapter(pg)
        else:
            key = "homefront" if focus == "home" else "prio" if n_sec.get("prio") else "homefront"
            if n_sec.get(key):
                if pics:
                    opener("focus", "Focus: " + MAG_FOCUS[focus], key)
                pg = body(doc, (key,))
                if pg:
                    chapter(pg)
        # Sections run on from one chapter into the next, an opener's page the only break, so no page is left
        # half empty; a page of maps comes between pages of text, the War Room's own theaters first.
        run, pace = [], {"dense": 0}

        def flush():
            if not run:
                return
            pg = body(doc, tuple(dict.fromkeys(run)), loose=True)
            run.clear()
            for blocks in pg:
                d_ = mag_dense(blocks)
                if d_ and pace["dense"] >= 2 and breather:
                    add(breather.pop(0))
                    pace["dense"] = 0
                add(blocks)
                pace["dense"] = pace["dense"] + 1 if d_ else 0

        def groups_pages():
            """The groups on one page. A group with a FLASH story first gets a page of its own: that story over the
            group's card, then the group's meetings and votes as its PROSE page draws them."""
            gsec = next((s_ for s_ in doc["sections"] if s_["key"] == "groups"), {"items": []})
            gkeys = {e.get("name"): item_key(e, "groups") for e in gsec["items"]}
            for g in flash_groups:
                lid = g["lead"][0]["id"]
                if lid in lead_of.values():
                    continue                                       # the editor's lead: set on its lead page
                card = mag_part(f"fg:{g['id']}:card", 0, 0, 13, 12, 11, "groups", "analyst", n=1)
                card["o"] = dict(card["o"], off=[k for nm, k in gkeys.items() if nm != g["name"]], map=False)
                add([dict(pick_card(f"fg:{g['id']}", lid, 13, g["name"]), fx=True), dict(card, fx=True)])
                ref = mag_owner_ref(f"g:{g['id']}")
                if ref:
                    add(mag_gfx_page(f"fg:{g['id']}:meet", ref))
            flagged = [gkeys[g["name"]] for g in flash_groups if g["name"] in gkeys]
            pg = body(doc, ("groups",))[:1]
            for blocks in pg:
                for x in blocks:
                    if x["k"] == "part":
                        x["o"] = dict(x["o"], off=list(x["o"].get("off") or []) + flagged)
                add(blocks)

        for ch in opts["order"]:
            title, keys = MAG_CHAPTERS[ch]
            if ch == "coming":
                flush()
                add([{"id": "cal", "k": "cal", "s": "", "p": 0, "x": 0, "y": 0, "w": 12, "h": 24, "title": "Coming up", "v": {"page": "all", "days": 30, "n": 30}}])
                continue
            lead_s = next((k for k in keys if k in EVENT_SECTIONS and n_sec.get(k)), None)
            fresh_n = len([e for s_ in fresh(doc)["sections"] if s_["key"] == lead_s for e in s_["items"] if not e.get("alt")]) if lead_s else 0
            if lead_s and (pics and fresh_n >= 5 or ch in lead_of):
                flush()
                opener(ch, title, lead_s)
            if ch == "war":
                mine = [b_ for t in theaters[:2] for b_ in breather if b_[0]["id"] == f"bm:{t['id']}"]
                breather[:] = mine + [b_ for b_ in breather if b_ not in mine]
                pace["dense"] = max(pace["dense"], 2)
                run.append("war")
                flush()
                while breather:
                    add(breather.pop(0))
                if n_sec.get("groups"):
                    groups_pages()
                continue
            run.extend(keys)
            if ch == "follow" and enc:
                flush()
                for i, x in enumerate(enc):
                    add([{"id": f"enc:{i}", "k": "gfx", "s": "", "p": 0, "x": 0, "y": 0, "w": 12, "h": 24, "title": "", "fx": True, "v": {"g": x["ref"]}}])
        flush()
        # Each page's last row runs to its foot, so a column ends at the margin; on the last page it stops a row
        # short, for the end mark.
        for i, blocks in enumerate(pages):
            foot = PLAN_ROWS - (i == len(pages) - 1)
            last = max((x["y"] + x["h"] for x in blocks), default=PLAN_ROWS)
            for x in blocks:
                if x["y"] + x["h"] == last and (not x.get("fx") or last > foot):
                    x["h"] = max(1, x["h"] + foot - last)
        return pages, kinds

    def size(level):
        pages, _ = build(level)
        return mag_total(len(pages))

    # A magazine stays roomy: at most one step tighter than its roomiest looks, never a page of bare headlines.
    level = 0
    while level < MAG_DENSE_MAX and size(level) > opts["pages"][1]:
        level += 1
    # Still too long: the lowest ranked stories leave, Routine first, a few at a time, and are listed. The editor's
    # own leads stay.
    keep = set(lead_of.values())
    ranked = sorted({e["id"]: e for k in ("conus", "oconus", "developing", "homefront", "prio") for s in doc["sections"] if s["key"] == k
                     for e in s["items"] if e.get("id") and e.get("kind") == "event" and not e.get("alt") and e["id"] not in keep}.values(),
                    key=lambda e: ((R.get(e["id"]) or {}).get("level") != "ROUTINE", e.get("rank") or 0))
    routine = [e["id"] for e in ranked]
    while size(level) > opts["pages"][1] and routine:
        cut, routine = routine[:6], routine[6:]
        hide += cut
        for s in doc["sections"]:
            s["items"] = [e for e in s["items"] if e.get("id") not in cut]
        n_sec.update({s["key"]: len([e for e in s["items"] if not e.get("alt")]) for s in doc["sections"]})
    pages, kinds = build(level)
    if not pics:
        for blocks_ in pages:
            for x in blocks_:
                if x["k"] == "part":
                    x["img"] = False
    for blocks_ in pages:
        for x in blocks_:
            if x["k"] == "part" and x["s"] == "war":
                # The War Room reads as a list, a theater to a row, without the world map over it.
                x["o"] = dict(x["o"], view="list", cols=1, map=False)
            if x["k"] == "part" and enc_off.get(x["s"]):
                x["o"] = dict(x["o"], off=list(x["o"].get("off") or []) + enc_off[x["s"]])
    blocks, sheets = [], []
    for i, (blocks_, t) in enumerate(zip(pages, kinds)):
        sheets.append({"id": f"mg{i}", "t": t, "n": 1, "src": [], "lay": "custom"})
        for x in blocks_:
            blocks.append({"i": 0, "img": False, "a": "", **x, "p": i})
    plan = clean_plan({"pages": len(pages), "blocks": blocks, "sheets": sheets, "hide": hide, "cut": {"lv": cut_lv}})
    return plan, {"pages": len(pages), "printed": mag_total(len(pages)), "density": level, "left_out": len(hide)}


def mag_stories(b):
    """The stories each part of a magazine would draw on today, for the editor to take out or pick a lead:
    the lead pages, the focus, then each chapter, best ranked first."""
    opts = mag_opts(b)
    day = dict(mag_day(), caps=MAG_CAPS)
    R = day.get("reports") or {}
    secs = list(dict.fromkeys(["bluf"] + [k for c in MAG_CHAPTERS for k in MAG_CHAPTERS[c][1]] + ["homefront", "conus", "oconus"]))
    lay = clean_layout(dict(pub_seed("magazine"), sections=secs, detail="full"))
    doc = brief_doc(day, layout=dict(lay, plan=None))
    one = lambda e, sec: {"id": e["id"], "headline": e.get("headline") or "", "source": e.get("source") or (R.get(e["id"]) or {}).get("headline_source") or "",
                          "level": (R.get(e["id"]) or {}).get("level") or e.get("level") or "", "n": (R.get(e["id"]) or {}).get("n_sources") or 0, "sec": sec}
    rows = lambda d, keys: [one(e, s_["key"]) for k in keys for s_ in d["sections"] if s_["key"] == k for e in s_["items"]
                            if e.get("kind") == "event" and e.get("id") and not e.get("alt")]
    seen = lambda xs: list({x["id"]: x for x in reversed(xs)}.values())[::-1]
    out = [{"key": "lead", "name": "The lead", "n": opts["lead"], "stories": seen(rows(doc, ("bluf", "oconus", "conus", "homefront")))[:40]}]
    focus = mag_focus_resolve(opts["focus"], day)
    if focus[:2] in SCOPE_ALL:
        try:
            fd = brief_doc(outside_brief(focus, day)[0], layout=dict(lay, plan=None))
            out.append({"key": "focus", "name": "Focus: " + scope_label(focus).split(" · ", 1)[-1], "n": 1, "stories": seen(rows(fd, ("oconus", "conus", "homefront")))})
        except LookupError:
            pass
    elif focus in ("mine", "home"):
        out.append({"key": "focus", "name": "Focus: " + MAG_FOCUS[focus], "n": 1, "stories": seen(rows(doc, ("homefront",) if focus == "home" else ("bluf", "homefront")))})
    for ch in opts["order"]:
        title, keys = MAG_CHAPTERS[ch]
        xs = seen(rows(doc, keys))
        if xs:
            out.append({"key": ch, "name": title, "n": 1, "stories": xs})
    return {"parts": out, "built": day.get("created")}


def magazine_remake(pid, held=False):
    """A magazine's pages built again on the newest day, with the choices and picks it was made with. Its
    comments stay; the pages it had go to its history first."""
    p = pubs().get(pid)
    if not p or p.get("kind") != "magazine":
        raise LookupError("No such magazine")
    opts = mag_opts(p.get("mag") or {})
    hist = (kv_get(f"layout_history:{pid}", []) or [])[-4:] + [{"ts": time.time(), "layout": p["layout"]}]
    kv_set(f"layout_history:{pid}", hist)
    old = p["layout"].get("plan") or {}
    plan, notes = magazine_plan(mag_day(), opts, dict(p["layout"], plan=None))
    plan = clean_plan({**plan, "notes": old.get("notes") or {}, "by": old.get("by") or {}})
    mode = ("held" if held else "all") if opts["pics"] else ""
    p = pub_save(clean_pub({**p, "layout": dict(mag_end(p["layout"]), plan=plan, mag_pics=mode, calm=True)}, p))
    return {"pub": p, **notes}


def mag_estimate(b):
    """What making this magazine downloads: the pictures its lead, opener and picture-card spots will ask for
    that are not on disk yet, and the articles read once to find one. Nothing else: the stories are held."""
    opts = mag_opts(b)
    if not opts["pics"]:
        return {"pictures": 0, "held": 0, "new": 0, "reads": 0, "mb": 0.0}
    day = mag_day()
    R = day.get("reports") or {}
    picks = [i for i in opts["picks"]["lead"].values() if i in R]
    want = opts["lead"] * 3 + len(opts["order"]) + 1
    ids = list(dict.fromkeys(picks + list(day.get("bluf") or []) + list(day.get("priority") or []) + list(R)))[:min(MAG_PIC_MAX, want)]
    c = db()
    held = new = reads = 0
    for i in ids:
        r = R[i]
        urls = [u for u in [r.get("headline_url")] + [m.get("url") for m in r.get("members") or []] if u][:12]
        imgs = dict(c.execute(f"SELECT url, image FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls).fetchall()) if urls else {}
        known_ = [imgs[u] for u in urls if imgs.get(u)]
        if any(pic_held(u) for u in known_):
            held += 1
        elif known_:
            new += 1
        elif urls and imgs.get(urls[0]) is None:
            new, reads = new + 1, reads + 1
    per = PIC_LIGHT_MB if usage_cfg().get("pic_light") else PIC_MB
    return {"pictures": len(ids), "held": held, "new": new, "reads": reads, "mb": round(new * per + reads * ART_MB, 2), "light": bool(usage_cfg().get("pic_light"))}


def magazine_make(b):
    """A new magazine publication from the choices, built on the last 24 hours. Opens in editorial mode."""
    opts = mag_opts(b)
    day = mag_day()
    secs = list(dict.fromkeys(["changes", "bluf", "prio"] + [k for c in opts["order"] for k in MAG_CHAPTERS[c][1]] + ["homefront", "conus", "oconus"]))
    own = next((x for x in kv_get("themes_saved") or [] if "own:" + x.get("id", "") == opts["theme"]), None)
    look = {"type": own["type"], "pal": own["pal"], "tones": {"*": own["tone"]} if own.get("tone") else {}} if own else {"theme": opts["theme"]}
    lay = dict(pub_seed("magazine"), sections=secs, detail="full", cover=MAG_COVERS.get(opts["theme"], "magazine"), calm=True,
               mast={"title": opts["name"]}, mag_pics=("held" if b.get("held") else "all") if opts["pics"] else "", **look)
    lay = clean_layout(mag_end(lay))
    plan, notes = magazine_plan(day, opts, lay)
    p = clean_pub({"kind": "magazine", "name": opts["name"], "from": "day", "layout": dict(lay, plan=plan)})
    p["mag"] = opts
    p = pub_save(p)
    return {"pub": p, **notes}


# ================================================================ accounts for posting
# Accounts the editor has linked, each with what its service needs. A post goes out only from the Post
# button, to the accounts ticked there. Secrets stay on this machine and never go back to the page.
SOCIAL_KINDS = {
    "mastodon": {"label": "Mastodon", "limit": 500, "fields": {"server": "Server address", "token": "Access token"}, "secret": ["token"]},
    "bluesky": {"label": "Bluesky", "limit": 300, "fields": {"handle": "Handle", "token": "App password"}, "secret": ["token"]},
    "telegram": {"label": "Telegram channel", "limit": 1024, "fields": {"chat": "Channel or chat id", "token": "Bot token"}, "secret": ["token"]},
    "discord": {"label": "Discord webhook", "limit": 2000, "fields": {"token": "Webhook address"}, "secret": ["token"]},
}


def accounts():
    return kv_get("accounts", []) or []


def accounts_public():
    return [{**{k: v for k, v in a.items() if k not in SOCIAL_KINDS[a["kind"]]["secret"]}, "linked": bool(a.get("token"))} for a in accounts()]


def account_save(x):
    """Add an account or change one. A secret left blank stays as it was."""
    rows, old = accounts(), next((a for a in accounts() if a["id"] == x.get("id")), None)
    kind = (old or x).get("kind")
    if not known(kind, SOCIAL_KINDS):
        raise ValueError("Pick a service")
    a = {"id": (old or {}).get("id") or "a" + secrets.token_hex(4), "kind": kind, "name": str(x.get("name") or SOCIAL_KINDS[kind]["label"]).strip()[:60]}
    for k in SOCIAL_KINDS[kind]["fields"]:
        a[k] = str(x.get(k) or (old or {}).get(k) or "").strip()[:400]
        if not a[k]:
            raise ValueError(f"{SOCIAL_KINDS[kind]['fields'][k]} is needed")
    if kind == "mastodon" and not a["server"].startswith("https://"):
        raise ValueError("The server address starts with https://")
    if kind == "discord" and not re.match(r"https://(\w+\.)?discord(app)?\.com/api/webhooks/", a["token"]):
        raise ValueError("That is not a Discord webhook address")
    kv_set("accounts", [r for r in rows if r["id"] != a["id"]] + [a])
    return a


def multipart(fields, files):
    """(body, content type) of a form with files: files is {field: (filename, type, bytes)}."""
    edge, out = "----" + secrets.token_hex(12), []
    for k, v in fields.items():
        out += [f"--{edge}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")]
    for k, (name, ctype, data) in files.items():
        out += [f"--{edge}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode("utf-8"), data, b"\r\n"]
    return b"".join(out) + f"--{edge}--\r\n".encode("utf-8"), f"multipart/form-data; boundary={edge}"


def social_call(url, data=None, headers=None):
    """One call to a service. Its answer, or what it refused, without the secret in the address."""
    try:
        raw, _ = logged_call(Request(url, data=data, headers={"User-Agent": APP, **(headers or {})}), 60, feat="phones")
    except HTTPError as e:
        raise RuntimeError(f"it answered {e.code}: {e.read()[:160].decode('utf-8', 'ignore')}")
    return json.loads(raw) if raw[:1] in (b"{", b"[") else {}


def post_mastodon(a, text, img, pdf, name):
    base, auth = a["server"].rstrip("/"), {"Authorization": f"Bearer {a['token']}"}
    media = []
    if img:
        body, ct = multipart({}, {"file": ("cover.png", "image/png", img)})
        media = [social_call(f"{base}/api/v2/media", body, {**auth, "Content-Type": ct})["id"]]
    body, ct = multipart({"status": text, **({"media_ids[]": media[0]} if media else {})}, {})
    return social_call(f"{base}/api/v1/statuses", body, {**auth, "Content-Type": ct}).get("url", "")


def post_bluesky(a, text, img, pdf, name):
    base, js = "https://bsky.social/xrpc", {"Content-Type": "application/json"}
    ses = social_call(f"{base}/com.atproto.server.createSession", json.dumps({"identifier": a["handle"], "password": a["token"]}).encode(), js)
    auth = {"Authorization": f"Bearer {ses['accessJwt']}"}
    rec = {"$type": "app.bsky.feed.post", "text": text, "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    if img:
        blob = social_call(f"{base}/com.atproto.repo.uploadBlob", img, {**auth, "Content-Type": "image/png"})["blob"]
        rec["embed"] = {"$type": "app.bsky.embed.images", "images": [{"alt": name, "image": blob}]}
    out = social_call(f"{base}/com.atproto.repo.createRecord", json.dumps({"repo": ses["did"], "collection": "app.bsky.feed.post", "record": rec}).encode(), {**auth, **js})
    return f"https://bsky.app/profile/{a['handle']}/post/{out.get('uri', '').rsplit('/', 1)[-1]}"


def post_telegram(a, text, img, pdf, name):
    base = f"https://api.telegram.org/bot{a['token']}"
    if pdf:
        body, ct = multipart({"chat_id": a["chat"], "caption": text}, {"document": (name + ".pdf", "application/pdf", pdf)})
        social_call(f"{base}/sendDocument", body, {"Content-Type": ct})
    elif img:
        body, ct = multipart({"chat_id": a["chat"], "caption": text}, {"photo": ("cover.png", "image/png", img)})
        social_call(f"{base}/sendPhoto", body, {"Content-Type": ct})
    else:
        social_call(f"{base}/sendMessage", json.dumps({"chat_id": a["chat"], "text": text}).encode(), {"Content-Type": "application/json"})
    return ""


def post_discord(a, text, img, pdf, name):
    files = {}
    if pdf:
        files["files[0]"] = (name + ".pdf", "application/pdf", pdf)
    if img:
        files["files[1]"] = ("cover.png", "image/png", img)
    body, ct = multipart({"payload_json": json.dumps({"content": text})}, files)
    social_call(a["token"] + "?wait=true", body, {"Content-Type": ct})
    return ""


SOCIAL_POST = {"mastodon": post_mastodon, "bluesky": post_bluesky, "telegram": post_telegram, "discord": post_discord}


def html_png(page, w, h):
    """The top of a page as PNG bytes, for the picture on a post, or None without Chrome."""
    path = browser_bin()
    if not path or host_strain():
        return None
    work = os.path.join(DATA, "pdf")
    os.makedirs(work, exist_ok=True)
    src, out = os.path.join(work, "post.html"), os.path.join(work, "post.png")
    args = [path, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars", "--disable-extensions", "--no-pings", "--virtual-time-budget=5000",
            f"--user-data-dir={os.path.join(DATA, 'chrome')}", f"--window-size={w},{h}", f"--screenshot={out}", pathlib.Path(src).resolve().as_uri()]
    with BROWSER_LOCK:
        try:
            with open(src, "w", encoding="utf-8") as f:
                f.write(page)
            subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            with open(out, "rb") as f:
                return f.read()
        except Exception as e:
            log(f"post picture: {e}")
            return None


def social_source(b):
    """(document, name) of what is being posted: a publication, or a dossier's latest brief."""
    if b.get("pub"):
        p = pubs().get(b["pub"])
        if not p:
            raise LookupError("No such publication")
        return pub_doc(p, images=True, link=tidy_url), p["name"]
    d = dossier(b.get("dossier") or "")
    if not d:
        raise LookupError("No such dossier")
    if d["encrypt"].get("on"):
        raise ValueError("A sealed dossier cannot be posted.")
    r = db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
    if not r:
        raise LookupError("No brief yet. Build one on the Brief page first.")
    b0 = json.loads(r[0])
    return brief_doc(dossier_scope(d, focus_brief(d, b0) if focus_on(d) else b0), True, tidy_url, d["format"].get("layout"), d, True), d["name"]


def social_post(b):
    """Post a document to the accounts ticked. One account failing does not stop the others."""
    picked = [a for a in accounts() if a["id"] in (b.get("ids") or [])]
    if not picked:
        raise ValueError("Tick an account to post to")
    doc, name = social_source(b)
    text, page = str(b.get("text") or post_text(doc)).strip(), no_emoji(doc_html(doc))
    _, pw, ph, _, _ = PDF_PAGES[doc["layout"]["page"]]
    img = html_png(page, round(pw * 3.78), round(ph * 3.78)) if b.get("image", True) else None
    pdf = html_pdf(page) if b.get("pdf") else None
    slug = re.sub(r"[^\w-]+", "-", name.lower()).strip("-") or "publication"
    out = []
    for a in picked:
        limit = SOCIAL_KINDS[a["kind"]]["limit"]
        try:
            url = SOCIAL_POST[a["kind"]](a, text[:limit - 1] + "…" if len(text) > limit else text, img, pdf, slug)
            record("push", a["name"], "ok", f"Posted {name}")
            out.append({"id": a["id"], "name": a["name"], "ok": True, "url": url})
        except Exception as e:
            why = str(e).replace(a.get("token", "") or "\0", "[secret]")[:200]
            record("push", a["name"], "fail", f"Could not post {name}: {why}")
            out.append({"id": a["id"], "name": a["name"], "ok": False, "error": why})
    return out


# ================================================================ Simply Cyber Daily Cyber Threat Brief

# At 11:00 each day, if that day's episode went out as a live stream, Piquet builds a short report: the episode, its
# video and a link to its show notes. Since 2026-11-29 the show notes are linked, not copied: Simply Cyber's terms forbid
# republishing them and allow only an RSS feed to be read automatically. No live stream that day, no report.
SC_CHANNEL = "https://www.youtube.com/@SimplyCyber/streams"
SC_NOTES = "https://cyberthreatbrief.simplycyber.io/episodes/"


def sc_streams():
    """Recent items on the channel's Live tab: video id, title and the status line."""
    _, t = fetch(SC_CHANNEL)
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", t, re.S)
    if not m:
        return []
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "lockupViewModel" in o:
                l = o["lockupViewModel"]
                md = l.get("metadata", {}).get("lockupMetadataViewModel", {})
                rows = [p.get("text", {}).get("content", "") for r in
                        md.get("metadata", {}).get("contentMetadataViewModel", {}).get("metadataRows", [])
                        for p in r.get("metadataParts", [])]
                out.append({"id": l.get("contentId"), "title": md.get("title", {}).get("content", ""), "rows": rows})
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(json.loads(m.group(1)))
    return out


def sc_live_today(day):
    """Today's episode if it streamed live. Checked on the video page: isLiveContent and a
    stream start time that falls on this local day."""
    tag = f"{day:%b} {day.day}'s"
    for v in sc_streams():
        if tag not in v["title"] or not any("Streamed" in r for r in v["rows"]):
            continue
        _, t = fetch(f"https://www.youtube.com/watch?v={v['id']}")
        live = re.search(r'"isLiveContent":true', t)
        st = re.search(r'"startTimestamp":"([^"]+)"', t)
        en = re.search(r'"endTimestamp":"([^"]+)"', t)
        start = parse_dt(st.group(1)) if st else None
        if live and start and datetime.fromtimestamp(start, TZ).date() == day.date():
            return {"video": v["id"], "title": v["title"], "url": f"https://www.youtube.com/watch?v={v['id']}",
                    "start": start, "end": parse_dt(en.group(1)) if en else None}
    return None


def sc_notes(day, title=""):
    """The day's show notes as a link only. Simply Cyber's terms (checked 2026-11-29) allow only its RSS feed to be read
    automatically (it has none yet) and forbid republishing full show notes, so the page is not opened: its address is
    made from the episode's date and number, the way the site names them."""
    m = re.search(r"Ep\.?\s*(\d+)", title or "")
    url = f"{SC_NOTES}{day:%Y-%m-%d}-top-cyber-news-now-ep-{m.group(1)}/" if m else SC_NOTES
    return {"url": url, "glance": "", "stories": []}


def sc_match(story, idx):
    """Events in Piquet's picture that share the story's key words."""
    words = set(tokens(story["title"] + " " + story["what"])) - {"attack", "security", "cyber", "data", "report"}
    names = {e for e in entities(story["what"]) if len(e) > 3}
    hits = []
    for r in idx.values():
        if not WARLIKE_CYBER & set(r["categories"]) and not names & set(r["entities"]):
            continue
        rt = set(r["terms"]) | set(tokens(r["headline"]))
        score = len(words & rt) + 3 * len(names & set(r["entities"]))
        if score >= 5:
            hits.append((score, r))
    hits.sort(key=lambda x: (-x[0], -x[1]["n_sources"]))
    return [{"id": r["id"], "headline": r["headline"], "source": r["headline_source"], "url": r["headline_url"],
             "level": r["level"], "n_sources": r["n_sources"]} for _, r in hits[:2]]


WARLIKE_CYBER = {"cyber"}


def build_sc(day=None, force=False):
    day = day or datetime.now(TZ)
    did = f"{day:%Y-%m-%d}"
    live = sc_live_today(day)
    if not live:
        return None
    notes = sc_notes(day, live["title"])
    idx = PICTURE.get("index", {})
    stories = []
    for s in (notes or {}).get("stories", []):
        stories.append(dict(s, watch=sc_match(s, idx)))
    rep = {"id": did, "created": time.time(), "dtg": dtg(time.time()), "episode": live["title"],
           "video": live["url"], "start": live["start"], "end": live["end"],
           "minutes": round((live["end"] - live["start"]) / 60) if live["end"] else None,
           "notes_url": (notes or {}).get("url"), "glance": (notes or {}).get("glance", ""),
           "stories": stories, "complete": True}
    with db() as c:
        c.execute("INSERT OR REPLACE INTO scbriefs VALUES(?,?,?)", (did, rep["created"], json.dumps(rep)))
    log(f"Simply Cyber {did}: episode and show notes linked")
    return rep


def sc_text(rep):
    L = [f"//PIQUET//SIMPLY CYBER DAILY THREAT BRIEF//{rep['dtg']}//", rep["episode"],
         f"Streamed live {fmt_local(rep['start'])}" + (f", {rep['minutes']} minutes" if rep.get("minutes") else "")
         + f". Watch: {rep['video']}", ""]
    if rep["glance"]:
        L += ["At a glance (Simply Cyber's summary):", rep["glance"], ""]
    for i, s in enumerate(rep["stories"], 1):
        L += [f"{i}. {s['title']}", f"   What happened: {s['what']}"]
        if s["why"]:
            L.append(f"   Why it matters (their assessment): {s['why']}")
        if s["todo"]:
            L.append(f"   What to do (their advice): {s['todo']}")
        for e in s["watch"]:
            L.append(f"   In Piquet: [{e['level']}] {e['headline']} ({e['n_sources']} outlets) {e['url']}")
        L.append("")
    if rep.get("notes_url"):
        L.append(f"Show notes (Simply Cyber's, on their site): {rep['notes_url']}")
    return "\n".join(L)


def sc_cycle():
    """Run from the scheduler. At 11:00 local, build today's report if the episode streamed
    live. If the show notes are not up yet, check again each hour until 17:00."""
    p = profile()
    if "simplycyber" not in p.get("modules", []):
        return
    now = datetime.now(TZ)
    hh, mm = map(int, CFG.get("simplycyber_time", "11:00").split(":"))
    if now < now.replace(hour=hh, minute=mm, second=0) or now.hour >= 17:
        return
    did = f"{now:%Y-%m-%d}"
    st = kv_get("sc:" + did, {}) or {}
    if st.get("done") or time.time() - st.get("tried", 0) < 3600 or over_budget():
        return  # under any data cap the show notes wait, like every other scheduled pull
    try:
        rep = build_sc(now)
    except Exception as e:
        log(f"Simply Cyber: {e}")
        rep = None
    kv_set("sc:" + did, {"tried": time.time(), "done": bool(rep and rep["complete"]), "live": bool(rep),
                         "sent": bool(st.get("sent"))})
    if rep and (rep["complete"] or now.hour >= 16) and not st.get("sent"):
        kv_set("sc:" + did, {"tried": time.time(), "done": rep["complete"], "live": True, "sent": True})
        n = notify_cfg()
        short = (rep["glance"][:600] + "\n\n" if rep["glance"] else "") + \
            "\n".join(f"{i}. {s['title']}" for i, s in enumerate(rep["stories"][:8], 1))
        dispatch("sc", f"Simply Cyber brief, {now:%b} {now.day}", sc_text(rep),
                 url=f"{lan_url()}/#mod=simplycyber", push_text=short, email="simplycyber" in n.get("modules", []))


# What this file adds, for `from piquet.editions import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
