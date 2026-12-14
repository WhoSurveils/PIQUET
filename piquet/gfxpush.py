"""Baseline push: every theater's intel baseline as infographics, sent to dossiers in one PDF. For each theater
Piquet keeps a snapshot of what it holds (the war's cost by side, each actor's forces before the war and now, the
casualties to date, Oryx's equipment losses, the aid each actor gets and from whom, PURL included, and military
spending before and now), and draws one Piquet graphic per measure from it. The snapshots are kept for good under
data/baselines, one file per theater per push; a clean sweep leaves them.

The War Room's Baseline push picks the kinds, the theaters and the dossiers; the PDF goes as an attachment where it
fits the dossier's push, and on Wormhole with its QR code when it does not (or always, when asked).

Part of intel.py's program: imported by it, after the graphics."""
import json, os, re, secrets, threading, time, traceback
from datetime import datetime
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.notify import dossier, dossiers, deliver, ntfy_limits, PUSH_PER_HOUR, PUSH_PER_DAY, since_midnight  # noqa: F401
from piquet.briefs import when_text  # noqa: F401
from piquet.graphics import gfx_save, gfx_svg, gfx_get, GFX_SHADES, GFX_MAX_ITEMS, GFX_DISCLAIMER  # noqa: F401

_SHARED = set(globals())

GP_DIR = os.path.join(DATA, "baselines")
GP_KINDS = {"costs": "Cost of the war, by side", "forces": "Forces before the war and now", "casualties": "Casualties to date",
            "losses": "Equipment lost (Oryx)", "aid": "Foreign aid, and who from", "spending": "Military spending, before and now"}
# When each war began, for its "before the war" year (the year before). A theater can carry its own "began".
GP_BEGAN = {"russia-ukraine": "2022-02-24", "israel-gaza": "2023-10-07", "israel-lebanon": "2023-10-08", "iran": "2025-06-13",
            "yemen-red-sea": "2023-11-19", "shipping": "2023-11-19", "syria": "2011-03-15", "sudan": "2023-04-15", "myanmar": "2021-02-01",
            "drc": "2021-11-08", "ethiopia": "2020-11-04", "india-pakistan": "2025-05-07", "thailand-cambodia": "2025-07-24",
            "caucasus": "2020-09-27", "sahel": "2012-01-17", "nigeria": "2009-07-26", "somalia": "2006-12-20", "haiti": "2021-07-07",
            "afghanistan-pakistan": "2021-08-15", "mozambique": "2017-10-05", "south-sudan": "2013-12-15", "iraq": "2014-06-10"}
# A forces graphic shows these, in this order, the first six an actor has a count for now.
GP_FORCE_KEYS = ("personnel", "personnel_active", "tanks", "cbt", "arty", "sam", "ws", "mrl", "ifv", "acv", "helo", "uav", "mml", "spaa")
GP_TITLE = "Intel baseline"
GP_PUSH_MAX = 12 * 1048576     # the largest file a baseline push attaches, whatever the ntfy server takes (the user's figure)
GP = {"run": False, "step": "", "job": None}
GP_JOBS = {}
GP_KEEP_JOBS = 8


def gp_cap(d):
    """The largest attachment this dossier's push gets from a baseline push."""
    return min(GP_PUSH_MAX, ntfy_limits(d["server"])["file"])


def gp_began(t):
    """(the day the war began or "", the year before it): the year before is 10 years back when no start is known."""
    b = str(t.get("began") or GP_BEGAN.get(t["id"]) or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", b):
        return b, int(b[:4]) - 1
    return "", datetime.now(TZ).year - 10


def gp_actors(t):
    """A theater's countries and the countries its sides name (US: United States), state actors only."""
    from piquet.balance import COST_PARTY_RX  # imported when called: defined later
    out = [c for c in t.get("countries") or [] if dep_point(c) and not re.search(r"\b(?:Sea|Ocean|Gulf|Strait)\b", c)]
    for side, words in (t.get("sides") or {}).items():
        text = " ".join([side] + list(words or []))
        for k, rx in COST_PARTY_RX:
            if rx.search(text) and k not in out and dep_point(k):
                out.append(k)
                break
    return out[:6]


def _cite(publisher, title, url, date="", where="", says=""):
    return {"publisher": publisher or "", "title": title or "", "url": url or "", "date": str(date or ""), "where": where or "", "says": says or ""}


def _cnt_cites(row):
    """A Counts row's main sources, as a graphic keeps them."""
    main = [c for c in row.get("cites") or [] if c.get("role") == "count"] or (row.get("cites") or [])[:1]
    return [_cite(c.get("publisher"), c.get("title"), c.get("url"), c.get("date"), c.get("where"), c.get("says")) for c in main[:3]]


def _money(m):
    from piquet.balance import bal_money  # imported when called: defined later
    return bal_money(m)


# ================================================================ the snapshot: what Piquet holds for a theater

def gp_price_says(ev):
    """The unit price a price-list source stands for, as the list gives it: "Ka-52 attack helicopter: $15 million to
    $16 million each (2023 dollars)"."""
    p = (ev or {}).get("price") or {}
    lo, hi = p.get("low_given", p.get("low")), p.get("high_given", p.get("high"))
    if lo is None and hi is None:
        return ""
    lo = hi if lo is None else lo
    hi = lo if hi is None else hi
    def exact(m):           # the list's own figure, not rounded: $9.53 million stays 9.53
        return f"${m / 1000:,.3f}".rstrip("0").rstrip(".") + " billion" if m >= 1000 else f"${m:,.3f}".rstrip("0").rstrip(".") + " million"
    amt = exact(lo) if lo == hi else f"{exact(lo)} to {exact(hi)}"
    return f"{ev.get('item') or 'one item'}: {amt} each" + (f" ({p['year']} dollars)" if p.get("year") else "")


def gp_costs(t):
    from piquet.balance import cost_totals  # imported when called: defined later
    c = cost_totals([t["id"]])
    items = []
    for s in c["sides"]:
        if not s["high"] or not s["side"]:
            continue
        ev = next((e for e in c["events"] if e["side"] == s["side"] and e["urls"]), None)
        src = (ev or {}).get("price", {}).get("sources") or []
        cites = ([_cite("Reports priced by Piquet", (ev or {}).get("headline") or "", ev["urls"][0], when_text(ev["ts"]), "",
                        f"{ev['item']}: {ev['n'][0]:g} to {ev['n'][1]:g}")] if ev else [])
        cites += [_cite(x.get("name") or host_of(x.get("url") or ""), "Price list source", x.get("url") or "", "", "", gp_price_says(ev))
                  for x in src[:2] if isinstance(x, dict)]
        items.append({"label": s["side"], "value": s["high"], "text": f"{_money(s['low'])} to {_money(s['high'])}",
                      "sub": "priced so far", "cites": cites})
    dmg = []
    for d in c["damage"]:
        srcs = [x for x in d.get("sources") or [] if isinstance(x, dict)]
        dmg.append({"label": f"{d.get('side') or ''}: {d.get('what') or 'damage'}".strip(": "), "value": d["usd_m"], "text": _money(d["usd_m"]),
                    "sub": d.get("period") or "", "cites": [_cite(x.get("name"), d.get("by") or "", x.get("url"), d.get("published")) for x in srcs[:2]]})
    return {"sides": items[:GFX_MAX_ITEMS], "damage": dmg[:GFX_MAX_ITEMS], "since": c.get("since"), "n_events": c.get("n_events", 0)}


def gp_forces(country, before):
    """One actor's counts before the war and now: [{key, label, now, now_year, before, before_year, cites}]."""
    from piquet.balance import counts_country  # imported when called: defined later
    rows_now = {r["key"]: r for g in counts_country(country)["groups"] for r in g["rows"]}
    rows_then = {r["key"]: r for g in counts_country(country, before)["groups"] for r in g["rows"]}
    out = []
    for k in GP_FORCE_KEYS:
        r = rows_now.get(k)
        if not r or r.get("value") is None or r["group"] == "Spending":
            continue
        if k == "personnel_active" and "personnel" in {x["key"] for x in out}:
            continue
        b = rows_then.get(k)
        same = b and b.get("year") == r.get("year")
        out.append({"key": k, "label": r["label"], "now": r["value"], "now_text": r["text"], "now_year": r.get("year"),
                    "before": None if same or not b else b.get("value"), "before_text": "" if same or not b else b.get("text") or "",
                    "before_year": None if same or not b else b.get("year"),
                    "cites": _cnt_cites(r) + ([] if same or not b else _cnt_cites(b)[:1])})
    return out


def gp_casualties(t):
    out = []
    for kind, f in ((baseline(t["id"]) or {}).get("figures") or {}).items():
        if f.get("value") is None:
            continue
        out.append({"label": f"{kind}, to date", "value": f["value"], "sub": f"as reported, {datetime.fromtimestamp(f.get('ts') or time.time(), TZ):%b %-d}",
                    "cites": [_cite(f.get("source"), f.get("text") or kind, f.get("url"), when_text(f.get("ts") or 0), "", f.get("text") or "")]})
    for st in (kv_get("war_stats") or {}).values():
        if st.get("theater") == t["id"]:
            r = next((x for x in st.get("rows") or [] if x["label"] == "personnel"), None)
            if r:
                out.append({"label": "Russian troops lost, Ukraine's claim", "value": r["total"], "sub": f"General Staff, {st.get('date') or ''}".strip(", "),
                            "cites": [_cite(st.get("name") or "Ukraine's General Staff", "Running count of Russian losses (a party's own claim)", st.get("url"), st.get("date"))]})
    u = ucdp_theater(t)
    if u and u.get("best"):
        out.append({"label": "Killed, UCDP", "value": u["best"], "sub": f"{u.get('from')} to {u.get('to')}",
                    "cites": [_cite("UCDP", "Uppsala Conflict Data Program, candidate events (best estimate)", "https://ucdp.uu.se/", u.get("asof"))]})
    return out[:GFX_MAX_ITEMS]


def gp_losses(country):
    from piquet.balance import ORYX, bal_losses  # imported when called: defined later
    if country not in ORYX:
        return []
    ls = sorted(bal_losses(country, limit=0), key=lambda L: -L["n"])
    return [{"label": L["category"], "value": L["n"], "sub": "",
             "cites": [_cite("Oryx", L["proof"]["how"], L["proof"]["url"])]} for L in ls[:GFX_MAX_ITEMS]]


def gp_purl():
    """purl.json, copied by hand: who pays for U.S. weapons for Ukraine through NATO's PURL."""
    try:
        with open(fact_path("purl.json"), encoding="utf-8") as f:
            P = json.load(f)
    except (OSError, ValueError):
        return None
    s = P.get("source") or {}
    items = [{"label": c["country"], "value": c["usd_m"], "text": _money(c["usd_m"]), "sub": "contributed",
              "cites": [_cite(s.get("publisher"), s.get("title"), s.get("url"), s.get("date"), s.get("where"), c.get("says"))]} for c in P.get("contributors") or []]
    tot = P.get("total") or {}
    return {"items": items[:GFX_MAX_ITEMS], "total": tot.get("usd_m"), "countries": tot.get("countries"), "asof": P.get("asof"),
            "note": f"{_money(tot['usd_m'])} from {tot.get('countries')} countries in all, to {P.get('asof')}; the largest named." if tot.get("usd_m") else ""}


def gp_aid(country):
    """What an actor gets and from whom: every donor (Kiel, Ukraine only), U.S. aid by stage and arms delivered by
    supplier (SIPRI, five years)."""
    from piquet.balance import aid_kiel_view, aid_us, bal_country_figs, AT_PAGE, FA_STAGE_WORD  # imported when called: defined later
    out = {}
    K = aid_kiel_view(country) if country == "Ukraine" else None
    if K:
        out["donors"] = {"release": K["release"], "total": K["total"], "n": K.get("n"), "items": [
            {"label": d["donor"][:40], "value": d["committed"], "text": f"{_money(d['allocated'])} allocated of {_money(d['committed'])}", "sub": "",
             "cites": [_cite("Kiel Institute", d["proof"]["how"], d["proof"]["url"])]} for d in K["donors"][:GFX_MAX_ITEMS]]}
    A = aid_us(country)
    if A:
        out["us"] = {"from": A["from"], "to": A["to"], "items": [
            {"label": FA_STAGE_WORD[st], "value": A["totals"][st], "text": _money(A["totals"][st]), "sub": f"FY{A['from']} to FY{A['to']}",
             "cites": [_cite("ForeignAssistance.gov", y[st]["proof"]["how"], y[st]["proof"]["url"]) for y in [y for y in A["years"] if y.get(st)][:1]]}
            for st in FA_STAGE_WORD if A["totals"].get(st)]}
    f = bal_country_figs(country)
    arms = gp_arms_items(f["imports"], country, "state")
    if arms:
        out["arms"] = arms
    return out


def gp_arms_items(imp, recipient, kind):
    """A recipient's SIPRI imports as the baseline keeps them, with the recipient as recorded, its kind and the
    total over every supplier."""
    from piquet.balance import AT_PAGE  # imported when called: defined later
    if not imp or not imp.get("by"):
        return None
    return {"from": imp["from"], "to": imp["to"], "recipient": recipient, "kind": kind, "total": imp.get("total"), "items": [
        {"label": b["country"], "value": b["tiv"], "text": f"{b['tiv']:,.0f} TIV m", "sub": "", "years": b.get("years") or [], "what": b.get("what") or [],
         "cites": [_cite("SIPRI", f"SIPRI Arms Transfers Database: {b['country']} to {recipient}, {imp['from']} to {imp['to']}", AT_PAGE)]}
        for b in imp["by"][:GFX_MAX_ITEMS]]}


def gp_party_arms(t):
    """Arms to the theater's non-state parties, read by SIPRI's own name for each: {party name: {"arms": ...}}."""
    from piquet.balance import bal_imports_named  # imported when called: defined later
    from piquet.prosearms import parties
    out = {}
    for p in parties(t):
        if p.get("kind") == "nonstate" and p.get("sipri"):
            a = gp_arms_items(bal_imports_named(p["sipri"]), p["sipri"], "nonstate")
            out[p["name"]] = {"arms": a} if a else {}
    return out


def gp_spending(country, before):
    from piquet.balance import bal_latest, bal_meta, bal_money, bal_recent  # imported when called: defined later
    base = (bal_meta().get("milex") or {}).get("base")
    out = []
    # usd_cur: what SIPRI publishes as a year's spending; usd_const: the same in one year's dollars, for before and now.
    for m, label, fmt in (("usd_cur", "spending, current US$", bal_money), ("usd_const", f"spending, constant {base} US$" if base else "spending, constant US$", bal_money),
                          ("gdp_share", "share of GDP", lambda v: f"{v:.1f}%"), ("personnel", "personnel", lambda v: f"{v:,.0f}")):
        now = bal_latest(country, m)
        then = None if m == "usd_cur" else bal_latest(country, m, before)
        if not now:
            continue
        same = then and then["year"] == now["year"]
        out.append({"measure": m, "label": f"{country}: {label}", "value": now["value"], "text": fmt(now["value"]), "sub": str(now["year"]),
                    "recent": bal_recent(now["year"]), "basis": "current" if m == "usd_cur" else f"constant {base}" if m == "usd_const" and base else "",
                    "inner": None if same or not then else {"value": then["value"], "label": str(then["year"]), "text": fmt(then["value"])},
                    "cites": [_cite(now["src"], now["proof"]["how"], now["proof"]["url"])] + ([] if same or not then else [_cite(then["src"], then["proof"]["how"], then["proof"]["url"])])})
    return out


def gp_snapshot(t, kinds=None):
    """Everything a theater's baseline graphics are drawn from, as Piquet holds it now. Each part on its own, so one
    that fails leaves the others."""
    kinds = set(kinds or GP_KINDS)
    began, before = gp_began(t)
    actors = gp_actors(t)
    snap = {"theater": t["id"], "name": t["name"], "at": time.time(), "began": began, "before": before, "actors": actors, "parts": {}, "errors": {}}

    def part(k, fn):
        if k not in kinds:
            return
        try:
            snap["parts"][k] = fn()
        except Exception as e:
            snap["errors"][k] = str(e)[:200]
            log(f"baseline push: {t['id']} {k}: {e}")
    part("costs", lambda: gp_costs(t))
    part("forces", lambda: {c: gp_forces(c, before) for c in actors})
    part("casualties", lambda: gp_casualties(t))
    part("losses", lambda: {c: gp_losses(c) for c in actors})
    part("aid", lambda: dict({c: gp_aid(c) for c in actors}, **gp_party_arms(t), **({"_purl": gp_purl()} if "Ukraine" in actors else {})))
    part("spending", lambda: [x for c in actors for x in gp_spending(c, before)])
    return snap


def gp_keep(snap):
    """Keep a snapshot for good: data/baselines/<theater>/<when>.json."""
    d = os.path.join(GP_DIR, re.sub(r"[^\w-]+", "-", snap["theater"]))
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, datetime.fromtimestamp(snap["at"], TZ).strftime("%Y%m%d-%H%M%S") + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    return path


def gp_kept(tid=None):
    """The snapshots kept: [{theater, file, at}], newest first."""
    out = []
    if not os.path.isdir(GP_DIR):
        return out
    for th in sorted(os.listdir(GP_DIR)):
        if tid and th != tid:
            continue
        for f in sorted(os.listdir(os.path.join(GP_DIR, th)), reverse=True):
            if f.endswith(".json"):
                out.append({"theater": th, "file": f, "at": os.path.getmtime(os.path.join(GP_DIR, th, f))})
    return sorted(out, key=lambda x: -x["at"])


# ================================================================ the graphics

def gp_graphic(t, snap, kind, title, deck, stat_kind, stat_title, items, note="", focus=None):
    """One baseline graphic: the theater's map with its actors shaded (the one it is about first), and the figures."""
    box = list(theater_box("w", t["id"], [t]))
    actors = snap["actors"]
    order = ([focus] if focus in actors else []) + [c for c in actors if c != focus]
    shade = [{"country": c, "label": c, "color": GFX_SHADES[i % len(GFX_SHADES)]} for i, c in enumerate(order[:6])]
    items = [dict(it, color=it.get("color") or "") for it in items if it.get("value") is not None][:GFX_MAX_ITEMS]
    if not items:
        return None
    return gfx_save({"title": title[:120], "deck": deck[:320], "size": "landscape", "theme": "agency",
                     "map": {"on": True, "box": box, "towns": False, "front": True, "shade": shade, "scale": True, "theater": t["id"]},
                     "locator": {"on": False, "corner": "tl"}, "callouts": [],
                     "stats": {"kind": stat_kind, "title": stat_title[:40], "note": note[:200], "items": items}, "style": {"panel_size": .4},
                     "src": f"bp:{t['id']}:{kind}"[:40]})


def gp_graphics(t, snap, kinds):
    """The graphics for one theater from its snapshot: [graphic id]."""
    P, name, day = snap["parts"], t["name"], datetime.fromtimestamp(snap["at"], TZ).strftime("%-d %b %Y")
    before, began = snap["before"], snap["began"]
    when = f"before the war ({before})" if began else str(before)
    out = []
    add = lambda g: g and out.append(g["id"])
    # The theater at a glance: its headline figure of each kind, the summary the dossiers' packet always carries.
    glance = []
    if "costs" in kinds and (P.get("costs") or {}).get("sides"):
        c0 = P["costs"]["sides"][0]
        glance.append(dict(c0, label=f"cost to {c0['label']}, priced so far", sub="high estimate", text=_money(c0["value"])))
    if "costs" in kinds and (P.get("costs") or {}).get("damage"):
        d0 = P["costs"]["damage"][0]
        glance.append(dict(d0, label=d0["label"][:40], sub="damage, as assessed"))
    if "casualties" in kinds and P.get("casualties"):
        glance.append(P["casualties"][0])
    if "aid" in kinds:
        for country, a in (P.get("aid") or {}).items():
            if country != "_purl" and a and a.get("donors"):
                tot = a["donors"]["total"]
                glance.append({"label": f"aid given to {country}", "value": tot["allocated"], "text": _money(tot["allocated"]), "sub": "all donors (Kiel)",
                               "cites": a["donors"]["items"][0]["cites"]})
            elif country != "_purl" and a and a.get("us"):
                u0 = next((x for x in a["us"]["items"] if x["label"] == "Disbursed"), a["us"]["items"][0])
                glance.append(dict(u0, label=f"U.S. aid to {country}, {u0['label'].lower()}"[:40], sub=f"FY{a['us']['from']} to FY{a['us']['to']}"))
    if "spending" in kinds:
        sp = P.get("spending") or []
        cur = [x for x in sp if x["measure"] == "usd_cur"] or [x for x in sp if x["measure"] == "usd_const"]
        for x in [x for x in cur if x.get("recent", True)][:2]:
            glance.append(dict(x, label=x["label"].split(": ")[0] + " spends", inner=None, sub=f"{x['sub']}, a year (SIPRI, {x.get('basis') or 'constant'} US$)"))
    if glance:
        add(gp_graphic(t, snap, "summary", f"{name}: the baseline at a glance", f"Each actor's headline figures, each linked to its source. Baseline of {day}.",
                       "numbers", "At a glance", glance[:GFX_MAX_ITEMS]))
    if "costs" in kinds and P.get("costs"):
        c = P["costs"]
        add(gp_graphic(t, snap, "costs", f"{name}: what the war has cost each side", f"Equipment lost and munitions fired, priced from Piquet's price list, "
                       f"{c['n_events']:,} priced events. Baseline of {day}.", "bars", "Cost by side", c["sides"], "Low to high estimate, US$"))
        add(gp_graphic(t, snap, "damage", f"{name}: damage, as assessed", f"Published damage assessments. Baseline of {day}.", "bars", "Damage", c["damage"]))
    if "forces" in kinds:
        for country, rows in (P.get("forces") or {}).items():
            items = [{"label": r["label"], "value": r["now"], "text": r["now_text"], "sub": str(r["now_year"] or ""),
                      "inner": {"value": r["before"], "label": str(r["before_year"]), "text": r["before_text"]} if r["before"] is not None else None,
                      "cites": r["cites"]} for r in rows]
            add(gp_graphic(t, snap, "forces", f"{country}: forces {when} and now", f"Each count from its source, the earlier year pale. Baseline of {day}.",
                           "change", f"{country}'s forces", items, "Counts as published; imports delivered are never counted as holdings.", country))
    if "casualties" in kinds and P.get("casualties"):
        add(gp_graphic(t, snap, "casualties", f"{name}: casualties to date", f"As reported, each figure with its outlet; a party's own claim is named as one. Baseline of {day}.",
                       "numbers", "Casualties", P["casualties"]))
    if "losses" in kinds:
        for country, items in (P.get("losses") or {}).items():
            add(gp_graphic(t, snap, "losses", f"{country}: equipment lost", f"Oryx's count, each loss confirmed by a photo or video (a lower bound). Baseline of {day}.",
                           "bars", f"{country}'s losses", items, "", country))
    if "aid" in kinds:
        A = P.get("aid") or {}
        for country, a in A.items():
            if country == "_purl" or not a:
                continue
            if a.get("donors"):
                d = a["donors"]
                add(gp_graphic(t, snap, "aid", f"{country}: aid from every donor", f"Committed, and of it given, by the largest donors (Kiel Institute{', release ' + d['release'] if d['release'] else ''}). Baseline of {day}.",
                               "bars", "Aid by donor", d["items"], f"All donors: {_money(d['total']['allocated'])} allocated of {_money(d['total']['committed'])} committed.", country))
            if a.get("us"):
                u = a["us"]
                add(gp_graphic(t, snap, "aid", f"{country}: U.S. aid, fiscal {u['from']} to {u['to']}", f"Requested, appropriated, obligated and disbursed. Baseline of {day}.",
                               "bars", "U.S. aid by stage", u["items"], "ForeignAssistance.gov, current dollars.", country))
            if a.get("arms"):
                r = a["arms"]
                add(gp_graphic(t, snap, "aid", f"{country}: arms delivered, by supplier", f"SIPRI trend-indicator values, {r['from']} to {r['to']} (a measure of volume, not price). Baseline of {day}.",
                               "bars", "Arms by supplier", r["items"], "", country))
        pu = A.get("_purl")
        if pu and pu.get("items"):
            add(gp_graphic(t, snap, "aid", "Ukraine: who pays for U.S. weapons (PURL)", f"NATO's Prioritised Ukraine Requirements List: allies buy U.S. weapons for Ukraine. Baseline of {day}.",
                           "bars", "PURL contributions", pu["items"], pu["note"], "Ukraine"))
    if "spending" in kinds and P.get("spending"):
        sp = P["spending"]
        money = [x for x in sp if x["measure"] == "usd_const"]
        rest = [x for x in sp if x["measure"] not in ("usd_const", "usd_cur")]
        add(gp_graphic(t, snap, "spending", f"{name}: military spending {when} and now", f"SIPRI, constant US$; the World Bank's personnel. Baseline of {day}.",
                       "change", "Spending", (money + rest)[:GFX_MAX_ITEMS], "Each figure on its own scale."))
    return out


# ================================================================ the PDF

def gp_cover(res, test=False, packet=0):
    rows = "".join(f"<li>{html_esc(x['name'])} <b>{len(x['graphics'])}</b></li>" for x in res["theaters"] if x["graphics"])
    kinds = ", ".join(GP_KINDS[k].lower() for k in res["kinds"])
    part = (f" The packet: the best {packet} a theater, its summary first. All {res.get('full_n', res['n'])} are in the full PDF on Wormhole." if packet else "")
    return (f"<section class=pg><div class=cv><p class=k>Piquet</p><h1>{GP_TITLE}: every theater</h1>"
            f"<p class=d>{html_esc(datetime.fromtimestamp(res['at'], TZ).strftime('%A %-d %B %Y, %H:%M'))}. {res['n']} infographics: {html_esc(kinds)}. Every figure links to its source.{part}</p>"
            + ("<p class=t>This is a one-time test of the baseline push.</p>" if test else "")
            + f"<ul class=th>{rows}</ul><p class=t>{html_esc(GFX_DISCLAIMER)}</p></div></section>")


def html_esc(s):
    import html as _h
    return _h.escape(str(s or ""))


GP_THIN = 0.8     # map outline points closer than this (in the base map's 520-wide units) are dropped in the PDF
_GP_TOK = re.compile(r"[MLZmlz]|-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?")


def gp_thin_path(d):
    """A map outline with points closer than GP_THIN to the last one kept left out: the print copy only, so a packet of
    many maps stays small. Each ring keeps its first and last points; relative paths are left as they are."""
    toks = _GP_TOK.findall(d)
    if len(toks) < 40 or any(t in "ml" for t in toks):
        return d
    out, ring, last, prev = [], [], None, None

    def close():
        if prev and ring and ring[-1] != prev:
            ring.append(prev)
        if ring:
            out.append(" ".join(ring))
        ring.clear()
    for t in toks:
        if t in "MZz":
            close()
            out.append("M" if t == "M" else "Z")
            last = prev = None
            continue
        if t == "L":
            continue
        x, y = (float(v) for v in t.split(","))
        prev = t
        if last is None or abs(x - last[0]) + abs(y - last[1]) >= GP_THIN:
            ring.append(t)
            last, prev = (x, y), None if not ring else t
    close()
    return "".join(out)


def gp_thin(svg):
    return re.sub(r'(<path[^>]*? d=")([^"]{2000,})(")', lambda m: m.group(1) + gp_thin_path(m.group(2)) + m.group(3), svg)


def gp_pdf_html(res, test=False, packet=0, cover=True):
    pages = [gp_cover(res, test, packet)] if cover else []
    for x in res["theaters"]:
        for gid in x["graphics"]:
            try:
                svg = gfx_svg(gfx_get(gid))
            except (LookupError, OSError, ValueError):
                continue
            svg = re.sub(r'(<svg[^>]*?) width="\d+" height="\d+"', r'\1 width="1400" height="900"', svg, count=1)
            pages.append(f"<section class=pg>{gp_thin(svg)}</section>")
    css = ("@page{size:1400px 900px;margin:0}html,body{margin:0;background:#fff;font-family:Inter,'Segoe UI',Arial,sans-serif;color:#16191D}"
           ".pg{width:1400px;height:900px;overflow:hidden;page-break-after:always;break-after:page}.pg svg{display:block}"
           ".cv{padding:90px 110px}.k{font-weight:800;letter-spacing:.2em;text-transform:uppercase;color:#D7263D;margin:0}"
           "h1{font-family:'Archivo Narrow','Arial Narrow',sans-serif;font-size:64px;margin:10px 0 18px}.d{font-size:20px;color:#545B66;max-width:1000px}"
           ".t{font-size:20px;font-weight:800;color:#D7263D}.th{columns:3;column-gap:40px;list-style:none;padding:0;margin-top:24px;font-size:15px}"
           ".th li{padding:4px 0;border-bottom:1px solid #E5E7EB;break-inside:avoid}.th b{float:right;color:#545B66}")
    return f"<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body>{''.join(pages)}</body></html>"


GP_ORDER = ("summary", "costs", "casualties", "aid", "forces", "spending", "losses", "damage", "own")


def gp_pick(res, per):
    """The packet's share of a push: each theater's best per graphics, in GP_ORDER (its summary first)."""
    def rank(gid):
        try:
            k = (gfx_get(gid).get("src") or "").split(":")[2]
        except (LookupError, OSError, ValueError, IndexError):
            k = ""
        return GP_ORDER.index(k) if k in GP_ORDER else len(GP_ORDER)
    ths = [dict(x, graphics=sorted(x["graphics"], key=rank)[:per]) for x in res["theaters"]]
    return dict(res, theaters=ths, n=sum(len(x["graphics"]) for x in ths), full_n=res["n"])


def gp_pdf(res, test=False, packet=0, cover=True):
    from piquet.briefs import html_pdf  # imported when called: defined later
    if not browser_bin():
        raise ValueError("Chrome is needed to print the PDF.")
    pdf = html_pdf(gp_pdf_html(res, test, packet, cover), timeout=max(120, 6 * res["n"]))
    if not pdf:
        from piquet.briefs import PDF_ERR  # imported when called: defined later
        raise ValueError(f"The PDF could not be printed ({PDF_ERR.get('why') or 'Chrome failed'}).")
    return pdf


# ================================================================ the infographics pages and the kiosk widget
# Each theater's graphics (the newest of each title, and any graphic drawn on that theater's map), for a kiosk's
# Infographics widget to cycle. The War Room no longer shows them or pushes them: PROSE Reports carry them.

def gp_list(tids=None, kinds=None, ids=None):
    """The graphics of these theaters (all when none), newest of each title, in the theaters' order and GP_ORDER:
    [{id, title, theater, theater_name, kind, updated}]. ids: just these graphics, in this order."""
    from piquet.graphics import GFX_DIR  # noqa: F811
    names = {t["id"]: t["name"] for t in load_theaters()}
    try:
        from piquet.encscopes import sc_owners  # imported when called: defined later
        owners = {o: n for o, n, _, _ in sc_owners()}      # area commands and watched groups: encyclopedia pages only
    except Exception:
        owners = {}
    order = list(names) + list(owners)
    tids = [x for x in (tids or []) if x in names or x in owners] or None
    ask_enc = "encyclopedia" in (kinds or [])
    want_enc = ask_enc or bool(tids and any(x in owners for x in tids))
    kinds = [k for k in (kinds or []) if k in GP_ORDER] or (["_none"] if ask_enc else None)
    rows = []
    if os.path.isdir(GFX_DIR):
        for f in os.listdir(GFX_DIR):
            if not re.fullmatch(r"g[0-9a-f]{8,20}\.json", f):
                continue
            try:
                d = gfx_get(f[:-5])
            except (LookupError, OSError, ValueError):
                continue
            src = d.get("src") or ""
            parts = src.split(":")
            tid = parts[1] if src.startswith("bp:") and len(parts) > 2 else (d.get("map") or {}).get("theater") or (src[2:] if src.startswith("w:") else "")
            if tid not in names:
                continue
            kind = parts[2] if src.startswith("bp:") and len(parts) > 2 else "own"
            rows.append({"id": d["id"], "title": d["title"], "theater": tid, "theater_name": names[tid], "kind": kind, "updated": d.get("updated") or 0})
    if want_enc or (ids and any(str(i).startswith("e:") for i in ids)):
        # The newest encyclopedia edition's drawn pages, asked for by kind (the kiosk's Infographics widget) or by id.
        from piquet.encpages import enc_kiosk  # imported when called: defined later
        # A command or group picked brings its pages; a theater's come only when Encyclopedia is ticked.
        rows += [r for r in enc_kiosk(tids) if ask_enc or ids or r["theater"] in owners]
    if ids:
        by = {r["id"]: r for r in rows}
        return [by[i] for i in ids if i in by]
    rows = [r for r in rows if (not tids or r["theater"] in tids) and (not kinds or r["kind"] in kinds or r["kind"] == "own" and "own" in kinds or r["kind"] == "encyclopedia")]
    newest = {}
    for r in sorted(rows, key=lambda r: -r["updated"]):
        newest.setdefault((r["theater"], r["title"]), r)
    rank = lambda r: (order.index(r["theater"]), GP_ORDER.index(r["kind"]) if r["kind"] in GP_ORDER else len(GP_ORDER), r["id"] if r["kind"] == "encyclopedia" else r["title"])
    return sorted(newest.values(), key=rank)


def gp_svg(gid):
    """A graphic's drawing for a page or a kiosk, its map outlines thinned as in the PDF; "e:<theater>:<edition>:<page>"
    an encyclopedia page (the owner may be c:<command> or g:<group>)."""
    if str(gid).startswith("e:"):
        from piquet.encpages import enc_page_svg  # imported when called: defined later
        head, _, key = str(gid)[2:].rpartition(":")
        tid, _, eid = head.rpartition(":")
        return gp_thin(enc_page_svg(tid, eid, key))
    return gp_thin(gfx_svg(gfx_get(gid)))


# ================================================================ making and sending

def gp_options():
    """What the War Room's Baseline push offers: the kinds, the theaters, the dossiers, and the last run."""
    return {"kinds": GP_KINDS, "theaters": [{"id": t["id"], "name": t["name"]} for t in load_theaters()],
            "dossiers": [{"id": d["id"], "name": d["name"], "sealed": bool(d["encrypt"].get("on")), "limit_mb": round(gp_cap(d) / 1048576, 1)}
                         for d in dossiers() if d["topic"]],
            "run": GP["run"], "step": GP["step"], "job": gp_job_view(GP["job"]) if GP["job"] else None, "kept": len(gp_kept())}


def gp_job_view(job):
    j = GP_JOBS.get(job)
    if not j:
        return None
    return {k: j[k] for k in ("id", "state", "step", "n", "mb", "theaters_n", "kinds", "error", "sent", "errors", "wormhole", "at", "test",
                                     "packet_per", "packet_n", "packet_mb") if k in j}


def gp_make(kinds, tids=None, job=None, test=False, packet=True):
    """Snapshots kept, graphics drawn, the PDF printed. The job holds the PDF until it is sent."""
    kinds = [k for k in GP_KINDS if k in (kinds or GP_KINDS)]
    if not kinds:
        raise ValueError("Pick at least one kind of infographic.")
    ths = [t for t in load_theaters() if not tids or t["id"] in tids]
    if not ths:
        raise ValueError("Pick at least one theater.")
    j = GP_JOBS[job]
    res = {"at": time.time(), "kinds": kinds, "theaters": [], "n": 0}
    for i, t in enumerate(ths, 1):
        j["step"] = f"{t['name']} ({i} of {len(ths)})"
        GP["step"] = j["step"]
        snap = gp_snapshot(t, kinds)
        gp_keep(snap)
        try:
            gids = gp_graphics(t, snap, kinds)
        except Exception as e:
            log(f"baseline push: {t['id']} graphics: {e}")
            gids = []
        res["theaters"].append({"id": t["id"], "name": t["name"], "graphics": gids})
        res["n"] += len(gids)
    if not res["n"]:
        raise ValueError("Piquet holds no figures for those theaters and kinds yet. Fill the balance first.")
    j["step"] = f"Printing the PDF ({res['n']} pages)"
    GP["step"] = j["step"]
    pdf = gp_pdf(res, test)
    j.update(res=res, pdf=pdf, n=res["n"], mb=round(len(pdf) / 1048576, 2), theaters_n=sum(1 for x in res["theaters"] if x["graphics"]), kinds=kinds)
    # The packet a dossier's push carries: the best three a theater (its summary first), two or one when that is
    # still larger than the smallest push of the dossiers.
    cap = min([gp_cap(d) for d in dossiers() if d["topic"] and not d["encrypt"].get("on")] or [GP_PUSH_MAX])
    if not packet:
        pass
    elif len(pdf) <= cap:
        j.update(packet=pdf, packet_per=0, packet_n=res["n"], packet_mb=j["mb"])
    else:
        for per in (3, 2, 1):
            sub = gp_pick(res, per)
            j["step"] = GP["step"] = f"Printing the dossiers' packet ({per} a theater, {sub['n']} pages)"
            small = gp_pdf(sub, test, packet=per)
            j.update(packet=small, packet_per=per, packet_n=sub["n"], packet_mb=round(len(small) / 1048576, 2), packet_res=sub)
            if len(small) <= cap:
                break
    record("push", "baseline", "ok", f"Baseline push made: {res['n']} infographics across {j['theaters_n']} theaters, PDF {j['mb']} MB")
    return j


def gp_text(j, test=False, wh=None, packet=False):
    res = j["res"]
    top = ", ".join(x["name"] for x in res["theaters"] if x["graphics"])[:600]
    t = (f"{res['n']} infographics across {j['theaters_n']} theaters: " + ", ".join(GP_KINDS[k].lower() for k in res["kinds"]) + ".\n\n"
         + f"Theaters: {top}.\nEvery figure links to its source.")
    if packet and j.get("packet_per"):
        t += (f"\n\nAttached: the packet, {j['packet_n']} of them ({j['packet_per']} a theater, its summary first, {j['packet_mb']} MB). "
              f"All {res['n']} are in the full PDF ({j['mb']} MB) on Wormhole.")
    if wh:
        until = datetime.fromtimestamp(wh["until"], TZ).strftime("%a %d %b %H:%M")
        t += f"\n\nThe PDF ({wh['mb']} MB) is on Wormhole: scan the code or open the link. It works until {until}.\n{wh['url']}"
    if test:
        t += "\n\nThis is a one-time test of the baseline push."
    return t


def gp_send(job, ids, attach=True, wormhole="auto", test=False):
    """The made PDF to the dossiers picked: attached where it fits the dossier's push (attach), and put on Wormhole once
    with its QR code sent (wormhole "always", or "auto" for the dossiers it is too large for; "off" never)."""
    from piquet.editions import wormhole_publish, qr_png  # imported when called: defined later
    j = GP_JOBS.get(job)
    if not j or not j.get("pdf"):
        raise LookupError("Make the baseline push first.")
    picked = [d for d in (dossier(i) for i in ids or []) if d and d["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    wormhole = wormhole if wormhole in ("auto", "always", "off") else "auto"
    pdf, pack = j["pdf"], j.get("packet") or j["pdf"]
    fits = {d["id"]: attach and len(pack) <= gp_cap(d) and not d["encrypt"].get("on") for d in picked}
    need_wh = wormhole == "always" or (wormhole == "auto" and (not all(fits.values()) or bool(j.get("packet_per"))))
    wh = None
    if need_wh:
        j["step"] = "Putting the PDF on Wormhole"
        try:
            w = wormhole_publish(pdf, f"piquet-baseline-{datetime.fromtimestamp(j['res']['at'], TZ):%Y%m%d}.pdf", lambda s: j.update(step=s))
            wh = {"url": w["url"], "until": w["expires"], "mb": round(w["size"] / 1048576, 1), "png": qr_png(w["url"])}
            j["wormhole"] = {k: wh[k] for k in ("url", "until", "mb")}
        except Exception as e:
            j.setdefault("errors", []).append(f"Wormhole: {e}"[:200])
            record("push", "baseline", "error", f"Baseline push not put on Wormhole: {e}"[:300])
    title = f"{GP_TITLE}: every theater" + (" (one-time test)" if test else "")
    slug = f"piquet-baseline-{datetime.fromtimestamp(j['res']['at'], TZ):%Y%m%d}"
    sent, errs = [], list(j.get("errors") or [])
    for d in picked:
        j["step"] = f"Sending to {d['name']}"
        try:
            if fits[d["id"]]:
                deliver(d, "request", title, gp_text(j, test, None, True), None, pack, slug + (".pdf" if pack is pdf else "-packet.pdf"), force_attach=True)
                if wh and wh.get("png"):
                    deliver(d, "request", title + ": QR code", gp_text(j, test, wh), wh["url"], wh["png"], slug + "-qr.png", force_attach=True)
            elif wh:
                sealed = bool(d["encrypt"].get("on"))
                deliver(d, "request", title, gp_text(j, test, wh), wh["url"], None if sealed else wh["png"], None if sealed else slug + "-qr.png", force_attach=not sealed)
            else:
                raise ValueError("the PDF is too large for its push and is not on Wormhole")
            sent.append(d["name"])
        except Exception as e:
            errs.append(f"{d['name']}: {e}"[:200])
        time.sleep(3)
    j.update(sent=sent, errors=errs, step="Done")
    record("push", "baseline", "ok" if sent else "fail", f"Baseline push sent to {', '.join(sent) or 'no dossier'}" + (f"; {len(errs)} problem(s): {'; '.join(errs)[:200]}" if errs else ""))
    return gp_job_view(job)


def gp_new_job(test=False):
    job = "bp" + secrets.token_hex(4)
    GP_JOBS[job] = {"id": job, "state": "running", "step": "Starting", "at": time.time(), "test": test}
    for k in sorted(GP_JOBS, key=lambda k: GP_JOBS[k]["at"])[:-GP_KEEP_JOBS]:
        GP_JOBS.pop(k, None)
    GP.update(job=job)
    return job


def gp_start(kinds, tids=None):
    """Make the baseline push in the background; the page asks how it goes, then sends it."""
    if GP["run"]:
        raise ValueError("A baseline push is already being made.")
    job = gp_new_job()
    GP.update(run=True)

    def go():
        _WHO.kind = "app"
        try:
            gp_make(kinds, tids, job)
            GP_JOBS[job].update(state="made", step="Ready to send")
        except Exception as e:
            GP_JOBS[job].update(state="failed", error=str(e)[:300])
            log(f"baseline push: {e}")
        finally:
            GP.update(run=False, step="")
    threading.Thread(target=go, daemon=True, name="baseline-push").start()
    return gp_job_view(job)


def gp_send_start(job, ids, attach=True, wormhole="auto"):
    j = GP_JOBS.get(job)
    if not j or j.get("state") not in ("made", "sent"):
        raise LookupError("Make the baseline push first.")
    if GP["run"]:
        raise ValueError("A baseline push is busy.")
    GP.update(run=True)
    j.update(state="sending", step="Sending")

    def go():
        try:
            gp_send(job, ids, attach, wormhole)
            j.update(state="sent")
        except Exception as e:
            j.update(state="made", error=str(e)[:300])
        finally:
            GP.update(run=False, step="")
    threading.Thread(target=go, daemon=True, name="baseline-push-send").start()
    return gp_job_view(job)


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
