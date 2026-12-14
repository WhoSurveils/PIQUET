"""The encyclopedia for traces and profiles (Part D): an edition built when its owner asks, from what the trace or the
profile already holds, kept, drawn, printed and sent like a theater's.

A trace's edition is the story: its numbers, its moments, how it spread, how its headline and figures changed, who and
what it names, and what its reports cite. A profile's is the person, company, group or agency: its own fields, its
dated entries, its connections, its place in the news, its records and its own words. Nothing is downloaded to build
either: every figure comes from the trace's kept reports or the profile's kept articles, records and posts.

Part of intel.py's program: imported by it, after piquet/encscopes.py."""
# stdlib
import html, json, math, os, re, shutil, sqlite3, threading, time, traceback
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from urllib.parse import quote
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.encyclopedia import *  # noqa: F401,F403
from piquet.encpages import *  # noqa: F401,F403
from piquet.encpages import _Ck  # noqa: F401
from piquet.encscopes import sc_page  # noqa: F401
from piquet.traces import sents, QUOTE, SPEAKER, CC_NAME, outlet_names, trace_get, trace_docs, trace_origin_label  # noqa: F401
from piquet.analysis import STOP, COUNTRY_PTS, countries_in  # noqa: F401
from piquet.prosetrace import wire_of, strip_boilerplate  # noqa: F401
from piquet.warroom import cities, CITY_NOT, FLAG_CC  # noqa: F401
from piquet.profiles import (entity_get, entity_names, entity_held, entity_timeline, conn_list, rec_rows, rec_id_link, ent_posts,  # noqa: F401
                             frame_range, frame_label, ENTITY_FORMS, REC_SRC, REC_IDS)

_SHARED = set(globals())


# ================================================================ owners: a trace (t:<id>) or a profile (p:<id>)
# Editions are "ed-<YYYYMMDD>": built by hand from the trace's or profile's tab, one a day (a second build the same day
# replaces the first). They join no weekly schedule, no monthly edition and no kiosk.
ES_TRACE_PAGES = [("tnumbers", "The story in numbers"), ("ttime", "Timeline"), ("tspread", "How it spread"),
                  ("thead", "Headline and figures"), ("tnamed", "Who and what is named"), ("trecord", "The record")]
ES_PROFILE_PAGES = [("pglance", "At a glance"), ("ptime", "Timeline"), ("pconn", "Connections"),
                    ("pnews", "In the news"), ("precords", "Records"), ("pwords", "Own words")]
ES_NAME_MAX = 46            # the running head carries the name: longer names are cut
ES_DOCS_READ = 400          # a trace's reports read for names and citations
ES_ARTS_READ = 300          # a profile's articles read for its quotes
ES_KINDS = [("Official statements", re.compile(r"\b(in a statement|press release|spokes(?:man|woman|person)|ministry|department of|white house|pentagon|kremlin|"
                                               r"government said|officials? said|police said|prime minister'?s office|according to (?:the )?(?:ministry|department|government|police|officials?))\b", re.I)),
            ("Courts and filings", re.compile(r"\b(court (?:documents?|filings?|records?|papers)|lawsuit|indictment|indicted|complaint filed|judge|docket|affidavit|"
                                              r"ruling|sued|filed in (?:federal|district|state) court)\b", re.I)),
            ("Studies and data", re.compile(r"\b(stud(?:y|ies)|survey|poll|researchers?|university|journal|data from|census|statistics|think tank)\b", re.I))]
ES_RUN = re.compile(r"\b(?:[A-Z][a-z’'.-]+|[A-Z]{2,6})(?:\s+(?:(?:of|for)\s+(?:the\s+)?|de\s+|al-|bin\s+)?(?:[A-Z][a-z’'.-]+|[A-Z]{2,6})){0,4}\b")
ES_NOT_NAME = set("""monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september
october november december today yesterday tomorrow mr mrs ms dr the a an in on at but and or if he she they we it its his her their
this that these those when while after before during as for from with by about read more photo video watch subscribe advertisement
getty images ap photo reuters afp file""".split())
ES_DEMONYM = re.compile(r"(?:an|ans|ese|ish|i|is|ic|ch|sh)$")
# A region's people, one word, singular or plural: never a name in the story's list.
ES_REGION_DEMONYM = re.compile(r"(?:European|African|Asian|American|Latin American|Arab|Western|Westerner|Middle Eastern|Nordic|Scandinavian|Baltic|"
                               r"Balkan|Caucasian|Pacific Islander|Caribbean|Gulf)s?$")
ES_TYPE_COL = {"person": "#1F5FBF", "company": "#B5651D", "group": "#2E7D32", "agency": "#6A1B9A"}


def es_kind(owner):
    """("trace", id), ("profile", id) or (None, owner)."""
    o = str(owner or "")
    if o.startswith("t:"):
        return "trace", o[2:]
    if o.startswith("p:"):
        return "profile", o[2:]
    return None, o


def es_short(name):
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    return name if len(name) <= ES_NAME_MAX else name[:ES_NAME_MAX - 1].rstrip(" ,;:-") + "…"


def es_label(start, end):
    a, b = datetime.fromtimestamp(start, TZ), datetime.fromtimestamp(end, TZ)
    if a.date() == b.date():
        return f"{b:%-d %b %Y}"
    return f"{a:%-d %b} to {b:%-d %b %Y}" if a.year == b.year else f"{a:%-d %b %Y} to {b:%-d %b %Y}"


def es_base(owner, name, scope, start, end, now=None):
    now = now or time.time()
    return {"id": f"ed-{datetime.fromtimestamp(now, TZ):%Y%m%d}", "kind": "ed", "scope": scope, "theater": owner, "name": es_short(name),
            "full_name": str(name or "")[:200], "label": es_label(start, end), "start": start, "end": max(end, start + 60), "at": now,
            "actors": [], "sides": {}, "errors": {}, "text": {}, "signals": {}, "pictures": enc_pictures_on()}


def es_part(ed, k, fn, empty):
    try:
        return fn()
    except Exception as e:
        ed["errors"][k] = str(e)[:200]
        log(f"encyclopedia: {ed['theater']} {k}: {e}")
        return empty


def es_day(ts, hour=False, tz=False):
    d = datetime.fromtimestamp(ts, TZ)
    return (f"{d:%-d %b %H:%M}" + (f" {d:%Z}" if tz else "")) if hour else f"{d:%-d %b %Y}"


def es_after(secs):
    """A span after the first report, in words: "40 min", "6 h", "3 days"."""
    if secs is None:
        return ""
    if secs < 3600:
        return f"{max(0, int(secs // 60))} min"
    if secs < 2 * 86400:
        return f"{secs / 3600:.0f} h"
    return f"{secs / 86400:.0f} days"


def es_bins(times, start, end, most=40):
    """Counts of times in even bins from start to end: by day, or by week when the span is longer than most days.
    Returns (unit, [(bin start, count)])."""
    days = max(1, math.ceil((end - start) / 86400))
    d0 = datetime.fromtimestamp(start, TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    if days <= most:
        unit, step, n = "day", 86400, days + (1 if datetime.fromtimestamp(end, TZ).date() > (d0 + timedelta(days=days - 1)).date() else 0)
    else:
        d0 -= timedelta(days=d0.weekday())
        unit, step = "week", 7 * 86400
        n = math.ceil((end - d0.timestamp()) / step)
    n = max(1, min(n, 400))
    out = [[d0.timestamp() + i * step, 0] for i in range(n)]
    for t in times:
        i = int((t - d0.timestamp()) // step)
        if 0 <= i < n:
            out[i][1] += 1
    return unit, [tuple(x) for x in out]


ES_TITLES = re.compile(r"^(?:(?:U\.?S\.?|Former|Acting|Deputy|Vice|Then-|Russian|Ukrainian|Israeli|Chinese|French|British|German|Iranian)\s+)*"
                       r"(?:President|Prime Minister|Premier|Chancellor|Minister|Secretary|Senator|Sen\.?|Rep\.?|Representative|Governor|Gov\.?|Mayor|"
                       r"General|Gen\.?|Lt\.?|Col\.?|Colonel|Admiral|Adm\.?|Major|Maj\.?|Captain|Capt\.?|Sgt\.?|Judge|Justice|Chief|Commissioner|"
                       r"Ambassador|Spokesman|Spokeswoman|Spokesperson|Director|Chairman|Chairwoman|Chair|Pope|King|Queen|Prince|Princess|Sheikh|"
                       r"Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Sir|Dame|Lord|Lady|Rev\.?|Father|Speaker|Leader|Officer)\s+(?=[A-Z])")
ES_POSS = re.compile(r"[’']s?$")
ES_INITIAL = re.compile(r"\s+[A-Z]\.(?=\s)")
ES_SMALL = {"of", "the", "and", "for", "de", "al", "in", "on", "to"}
ES_ACR_DEF = re.compile(r"\b((?:[A-Z][\w’'.-]+\s+(?:(?:of|the|and|for|de|on)\s+)*){1,6}[A-Z][\w’'.-]+)\s+\(([A-Z]{2,6})\)")
_ES_PLACES = {"at": 0, "set": frozenset()}
# Continents, seas and regions: places, never people or groups.
ES_REGIONS = {x.lower() for x in """Asia|Europe|Africa|Americas|North America|South America|Latin America|Central America|Middle East|Near East|
Far East|East Asia|South Asia|Southeast Asia|Central Asia|West Asia|Asia-Pacific|Asia Pacific|Indo-Pacific|Pacific|Atlantic|Arctic|Antarctica|
Mediterranean|Caribbean|Balkans|Baltic|Baltics|Caucasus|Sahel|Horn of Africa|Gulf|Persian Gulf|Red Sea|Black Sea|South China Sea|East China Sea|
Taiwan Strait|Strait of Hormuz|Hormuz|Scandinavia|Nordic|Eurasia|Oceania|Levant|Maghreb|Western Europe|Eastern Europe|Sub-Saharan Africa|
West Africa|East Africa|North Africa|Southern Africa|Central Europe|the West|Global South""".replace("\n", "").split("|")}


def es_places():
    """Every place name Piquet keeps, lowercased, for telling a place from a person or a group: countries, U.S. states,
    cities.json's towns and GeoNames' towns of GEO_WORLD_POP or more. Town names that are also common surnames
    (CITY_NOT: Lincoln, Jackson, Washington) stay names. Read again every hour."""
    if time.time() - _ES_PLACES["at"] < 3600 and _ES_PLACES["set"]:
        return _ES_PLACES["set"]
    from piquet.analysis import US_STATES  # imported when called: defined later
    from piquet.signals import GEO_WORLD_POP  # imported when called: defined later
    out = {k.lower() for k in list(COUNTRY_PTS) + list(FLAG_CC) + list(US_STATES)} | ES_REGIONS
    for r in cities():
        out |= {n.lower() for n in [r["name"]] + list(r.get("alt") or []) if isinstance(n, str) and n and n not in CITY_NOT}
    try:
        c = db()
        if c.execute("SELECT name FROM sqlite_master WHERE name='geo_place'").fetchone():
            out |= {n.lower() for (n,) in c.execute("SELECT name FROM geo_place WHERE pop >= ?", (GEO_WORLD_POP,)) if n and n not in CITY_NOT}
    except sqlite3.Error as e:
        log(f"names: places: {e}")
    _ES_PLACES.update(at=time.time(), set=frozenset(out))
    return _ES_PLACES["set"]


def es_initials(name):
    """A name's initials as an acronym gives them: North Atlantic Treaty Organization -> NATO (of, the, and left out)."""
    return "".join(w[0] for w in re.split(r"[\s-]+", name) if w and w.lower() not in ES_SMALL and w[0].isupper())


def es_names(texts, skip=()):
    """The names a set of texts carries most, each counted once a text: people, groups and organisations as one list,
    countries as another. Plain rules: runs of capitalised words, a run that opens a sentence only when it is longer
    than one word; outlet names, ordinary words, places (towns, states, countries) and the skip words left out. One
    name in its forms is one row: "Roe's" is Roe, "President Jane Roe" and "Jane A. Roe" are Jane Roe, and "Roe" alone
    joins "Jane Roe"; an acronym joins its expansion ("International Atomic Energy Agency (IAEA)"), counted by the
    reports either form is in, never twice."""
    outlets = {n.lower() for n in outlet_names()}
    skip = {s.lower() for s in skip}
    places_known = es_places()
    places, seen_by = Counter(), defaultdict(set)
    acr = {}
    for i, t in enumerate(texts):
        seen_p = set()
        for m in ES_ACR_DEF.finditer(t[:8000]):
            full = re.sub(r"^(?:The|A|An)\s+", "", m.group(1).strip())
            if es_initials(full) == m.group(2):
                acr.setdefault(m.group(2), full)
        for s_ in sents(t[:8000]):
            for m in ES_RUN.finditer(s_):
                run = re.sub(r"^(?:The|A|An)\s+", "", m.group().strip(" .’'-"))
                run = ES_POSS.sub("", run).strip(" .’'-")
                titled = ES_TITLES.match(run)
                if titled:
                    run = run[titled.end():]
                run = ES_INITIAL.sub("", run)
                low = run.lower()
                if len(run) < 3 or low in skip or low in outlets or low in STOP or low in ES_NOT_NAME:
                    continue
                if " " not in run and not titled and (m.start() == 0 or run.isupper() and len(run) > 5):
                    continue
                if run.split()[0].lower() in ES_NOT_NAME:
                    continue
                if run in COUNTRY_PTS:
                    seen_p.add(run)
                elif " " not in run and ES_DEMONYM.search(run) and countries_in(run):     # never a leader ("Putin" reads as Russia too)
                    continue        # a demonym ("Russian", "American") names a country, not a person or group
                elif " " not in run and ES_REGION_DEMONYM.match(run):
                    continue        # "European", "Europeans", "Africans": a region's people, not an organisation 
                elif low in places_known:
                    continue
                else:
                    seen_by[run].add(i)
        places.update(seen_p)
    # An acronym and its expansion, or two expansions of one acronym seen spelled out, are one name.
    for a, full in acr.items():
        for k in [x for x in list(seen_by) if x != full and (x == a or (" " in x and es_initials(x) == a and x.lower() == full.lower()))]:
            seen_by[full] |= seen_by.pop(k)
    for k in [x for x in list(seen_by) if x.isupper() and 3 <= len(x) <= 6 and x not in acr]:
        full = next((f for f in seen_by if " " in f and es_initials(f) == k and len(seen_by[f]) >= 1), None)
        if full:
            acr[k] = full
            seen_by[full] |= seen_by.pop(k)
    # "Jane Roe" and "Roe" in the same texts: the shorter is the same name, its reports join the longer's. A one-word
    # name two longer names end with (two Roes) stays apart, since it cannot be told which it is.
    # A surname is matched first against the names it ends ("Donald Trump"); a name it only begins ("Trump Administration")
    # does not make it two people (Trump 38 and Donald Trump 29). A name that ends a longer one after a
    # hyphen or space is a cut-off copy of it ("Pacific Economic Cooperation" in Asia-Pacific Economic Cooperation).
    top = sorted(seen_by, key=lambda n: -len(seen_by[n]))[:80]
    for n in top:
        if n not in seen_by:
            continue
        ends = [x for x in top if x != n and x in seen_by and (x.endswith(" " + n) or x.endswith("-" + n))]
        if " " in n:
            ends = [x for x in ends if x.endswith("-" + n)]
            longer = ends
        else:
            longer = ends or [x for x in top if x != n and x in seen_by and x.startswith(n + " ")]
        if len(longer) == 1:
            seen_by[longer[0]] |= seen_by.pop(n)
    label = lambda n: f"{n} ({next(a for a, f in acr.items() if f == n)})" if n in acr.values() else n
    names = sorted(((label(n), len(v)) for n, v in seen_by.items()), key=lambda x: (-x[1], x[0]))
    return [(n, c) for n, c in names[:12] if c >= 2], [(n, c) for n, c in places.most_common(8)]


def es_snip(text, m, w=90):
    a, b = max(0, m.start() - w), min(len(text), m.end() + w)
    return ("…" if a else "") + re.sub(r"\s+", " ", text[a:b]).strip() + ("…" if b < len(text) else "")


# ================================================================ a trace's edition
def es_trace_moments(v):
    """The story's moments in time order: first report, the 5th and 10th outlet, the busiest hour, edits caught,
    the latest report."""
    st, docs = v["stats"], v["docs"]
    if not docs:
        return []
    t0 = st["first"]
    # the earliest report Piquet found, not the first anyone published (an earlier one may not have been read).
    out = [{"ts": docs[0]["published"], "title": f"Earliest found: {docs[0]['title']}", "sub": docs[0]["source"], "url": docs[0].get("url") or "", "kind": "first"}]
    seen = []
    for d in docs:
        if d["source"] not in seen:
            seen.append(d["source"])
            if len(seen) in (5, 10):
                out.append({"ts": d["published"], "title": f"{len(seen)} outlets found reporting, {es_after(d['published'] - t0)} after the earliest", "sub": d["source"],
                            "url": d.get("url") or "", "kind": "reach"})
    if st.get("peak_hour") and st.get("peak_n", 0) >= 3:
        out.append({"ts": st["peak_hour"], "title": f"Busiest hour: {st['peak_n']} reports", "sub": "", "url": "", "kind": "peak"})
    for e in sorted(v.get("edits") or [], key=lambda x: x.get("at") or 0)[:4]:
        what = f"headline was \"{e['was_title']}\"" if e.get("was_title") else f"{len(e.get('removed') or [])} passages out, {len(e.get('added') or [])} in"
        out.append({"ts": e.get("at") or 0, "title": f"Changed after publication: {e['title']} ({what})", "sub": e["source"], "url": "", "kind": "edit"})
    if len(docs) > 1:
        out.append({"ts": docs[-1]["published"], "title": f"Latest report: {docs[-1]['title']}", "sub": docs[-1]["source"], "url": docs[-1].get("url") or "", "kind": "latest"})
    out = [m for m in out if m["ts"]]
    out.sort(key=lambda m: m["ts"])
    if len(out) > 9:                       # first and latest stay; the edits give way first
        keep = [m for m in out if m["kind"] in ("first", "latest", "reach", "peak")]
        out = sorted(keep + [m for m in out if m["kind"] == "edit"][:max(0, 9 - len(keep))], key=lambda m: m["ts"])
    return out


def es_trace_spread(v):
    """Each outlet in the order it first reported, how long after the first, where, and how it got the story: the
    outlet it credits, or the report its text takes from (the fingerprints' likeness)."""
    docs, t0 = v["docs"], v["stats"]["first"]
    by_from = {}
    for e in v.get("edges") or []:
        by_from.setdefault(e["from"], []).append(e)
    rows, seen = [], set()
    for d in docs:
        if d["source"] in seen:
            continue
        seen.add(d["source"])
        how, kind = "", "own"
        es_ = by_from.get(d["n"]) or []
        fp = [e for e in es_ if e.get("fp")]
        cr = [e for e in es_ if not e.get("fp") and e.get("outlet") != d["source"]]     # a self-link is not a credit 
        w = wire_of(d.get("text") or "")
        if w:
            # Wire copy: the same text under two mastheads is the wire's, not one outlet copying the other.
            how, kind = f"carries {w} wire copy", "wire"
        elif fp:
            e = fp[0]
            how, kind = f"{e['how']} {e['outlet']}", "took"
        elif cr:
            e = cr[0]
            how, kind = f"credits {e['outlet']}" + (f" ({e['how']})" if e.get("how") and e["how"] != "named" else ""), "credits"
        rows.append({"n": d["n"], "source": d["source"], "after": d["published"] - t0, "ts": d["published"], "country": d.get("country") or "",
                     "how": how, "kind": kind, "url": d.get("url") or "", "title": d["title"][:200]})
    return rows


def es_trace_record(docs, cited):
    """What the reports cite, by kind: official statements, courts and filings, studies and data (by the words they
    use), and other outlets (the credits Piquet found). Each kind: reports, and its first example."""
    out = []
    clean = {id(d): strip_boilerplate(d.get("text") or "") for d in docs}    # boilerplate is not evidence
    for kind, rx in ES_KINDS:
        n, ex = 0, None
        for d in docs:
            m = rx.search(clean[id(d)])
            if m:
                n += 1
                if not ex:
                    ex = {"quote": es_snip(clean[id(d)], m), "source": d["source"], "url": d["url"], "ts": d["published"]}
        if n:
            out.append({"kind": kind, "reports": n, "example": ex})
    own = lambda d: [c for c in d.get("cites") or [] if c.get("outlet") != d["source"]]   # a self-link is not a credit
    cr = [d for d in docs if own(d)]
    if cr:
        c = own(cr[0])[0]
        out.append({"kind": "Other outlets", "reports": len(cr), "example": {"quote": c.get("quote") or f"Credits {c['outlet']} ({c['how']})",
                                                                            "source": cr[0]["source"], "url": cr[0]["url"], "ts": cr[0]["published"]}})
    return {"kinds": out, "cited": [list(x) for x in cited[:8]], "read": sum(1 for d in docs if d.get("text"))}


def es_pictures_on():
    """Whether this build places pictures (enc_pictures_on, kept as its own name so a test can turn one build's off)."""
    return enc_pictures_on()


def es_trace_first_pic(ed, docs):
    """The earliest found report's own picture, held, with its credit: the picture beside it on The story in numbers."""
    f = (ed.get("story") or {}).get("first") or {}
    d = next((x for x in docs if x.get("url") == f.get("url")), None)
    pic = (d or {}).get("pic") or {}
    return ep_pic_ref(pic.get("url"), f.get("url"), f.get("source"), pic.get("credit") or "") if pic.get("url") else None


def es_trace_pics(docs, urls):
    """{report url: picture} for these reports' own held pictures (with the photo credit each page gave), never the
    same picture twice."""
    by = {d.get("url"): d for d in docs}
    out, seen = {}, set()
    for u in urls:
        d = by.get(u) or {}
        pic = d.get("pic") or {}
        if not u or not pic.get("url"):
            continue
        k = pic.get("sha") or pic.get("key") or pic["url"]
        ref = ep_pic_ref(pic["url"], u, d.get("source"), pic.get("credit") or "")
        if ref and k not in seen:
            seen.add(k)
            out[u] = ref
    return out


def es_trace_shared(docs):
    """The picture most reports ran: {pic, reports, outlets, first} for the largest group of reports carrying the same
    picture (same file or name), from its first report that is held; None when no picture ran twice."""
    groups = defaultdict(list)
    for d in sorted(docs, key=lambda d: d.get("published") or 0):
        pic = d.get("pic") or {}
        k = pic.get("sha") or (pic.get("key") if len(pic.get("key") or "") >= 8 else "")
        if k:
            groups[k].append(d)
    for _k, ds in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if len(ds) < 2:
            break
        for d in ds:
            ref = ep_pic_ref(d["pic"]["url"], d.get("url"), d.get("source"), d["pic"].get("credit") or "")
            if ref:
                return {"pic": ref, "reports": len(ds), "outlets": len({x.get("source") for x in ds}), "first": d.get("source") or ""}
    return None


def enc_build_trace(tid, now=None):
    """A trace's edition, kept: the story from its first report to now, from the reports it holds."""
    from piquet.traces import trace_view  # imported when called: it reads the fingerprints, defined later
    t = trace_get(tid)
    if not t:
        raise LookupError("No such trace.")
    now = now or time.time()
    v = trace_view(tid)
    st = v["stats"]
    start = st.get("first") or t["created"]
    end = min(now, max(st.get("latest") or start, start) + 1) if st.get("latest") else now
    ed = es_base(f"t:{tid}", t["title"], "trace", start, max(end, start + 60), now)
    from piquet.traces import nav_strip  # imported when called: defined later
    keep = {d["url"] for d in v["docs"]}           # the reports in the story's burst; outliers stay out of every page
    docs = [d for d in trace_docs(tid) if d["url"] in keep]
    docs.sort(key=lambda d: d["published"])
    for d in docs:
        if d.get("text"):
            d["text"] = nav_strip(d["text"])        # reports read before navigation was stripped
    read = [d for d in docs if d.get("text")][:ES_DOCS_READ]
    unit, bins = es_bins([d["published"] for d in docs], start, ed["end"])
    ed["story"] = {"title": t["title"][:200], "words": t.get("words") or [], "status": t.get("status") or "", "ended": t.get("ended") or 0,
                   "end_reason": t.get("end_reason") or "",
                   "stats": {k: st.get(k) for k in ("reports", "outlets", "countries", "first", "latest", "read", "peak_hour", "peak_n", "to5", "to10",
                                                    "half", "per_day", "wire_share", "edits", "pictures", "pictures_shared")},
                   "cited_n": sum(n for _, n in st.get("cited") or []), "unit": unit, "bins": bins,
                   "first": ({k: v["docs"][0].get(k) for k in ("source", "title", "url", "published")} if v["docs"] else None),
                   "origin": v.get("origin"), "outliers": len(v.get("outliers") or [])}
    ed["n_events"] = st.get("reports", 0)
    ed["pictures"] = es_pictures_on()
    ed["story"]["first_pic"] = es_part(ed, "pictures", lambda: es_trace_first_pic(ed, docs), None) if ed["pictures"] else None
    ed["moments"] = es_part(ed, "moments", lambda: es_trace_moments(v), [])
    ed["spread"] = es_part(ed, "spread", lambda: es_trace_spread(v), [])
    if ed["pictures"]:
        ed["pics"] = es_part(ed, "pictures", lambda: es_trace_pics(docs, [m.get("url") for m in ed["moments"]]), {})
        ed["shared_pic"] = es_part(ed, "pictures", lambda: es_trace_shared(docs), None)
    ed["countries"] = [{k: c.get(k) for k in ("name", "n", "first")} for c in v.get("countries") or []][:16]
    ed["head_changes"] = [{"source": h["source"], "url": h.get("url") or "", "published": h.get("published"), "steps": h["steps"][:4]}
                          for h in v.get("head_changes") or []][:6]
    ed["figures"] = [{k: f.get(k) for k in ("figure", "ts", "source", "context", "attribution", "url")} for f in v.get("figures") or [] if f.get("context")][:16]
    names, places = es_part(ed, "names", lambda: es_names([d["text"] for d in read] or [d["title"] for d in docs]), ([], []))
    ed["named"] = {"names": names, "places": places, "read": len(read)}
    ed["record"] = es_part(ed, "record", lambda: es_trace_record(read, st.get("cited") or []), {"kinds": [], "cited": [], "read": 0})
    S, sp, R = ed["story"]["stats"], ed["spread"], ed["record"]
    ed["pages"] = [
        sc_page("tnumbers", ES_TRACE_PAGES[0][1], [_fig("Reports", S.get("reports") or 0), _fig("Outlets", S.get("outlets") or 0), _fig("Countries", S.get("countries") or 0),
                                                   _fig("Changed after publication", S.get("edits") or 0), _fig("Credits found", ed["story"]["cited_n"])],
                (S.get("reports") or 0) >= 2, "Fewer than two reports."),
        sc_page("ttime", ES_TRACE_PAGES[1][1], [_fig(es_day(m["ts"], True), m["title"]) for m in ed["moments"][:10]], len(ed["moments"]) >= 3, "Fewer than three moments."),
        sc_page("tspread", ES_TRACE_PAGES[2][1], [_fig(r["source"], es_after(r["after"]) or "first") for r in sp[:10]], len(sp) >= 3, "Fewer than three outlets."),
        sc_page("thead", ES_TRACE_PAGES[3][1], [_fig(h["source"], h["steps"][-1]["title"], h["steps"][0]["title"]) for h in ed["head_changes"][:5]]
                + [_fig(f["source"], f["figure"]) for f in ed["figures"][:5]],
                bool(ed["head_changes"]) or len(ed["figures"]) >= 2, "No outlet changed its headline, and fewer than two figures."),
        sc_page("tnamed", ES_TRACE_PAGES[4][1], [_fig(n, c) for n, c in names[:10]], len(names) >= 3, "Fewer than three names in two or more reports read."),
        sc_page("trecord", ES_TRACE_PAGES[5][1], [_fig(k["kind"], k["reports"]) for k in R["kinds"]], bool(R["kinds"]), "No report read cites a statement, filing, study or outlet."),
    ]
    es_part(ed, "drawing", lambda: enc_draw(ed), 0)
    enc_keep(ed)
    return ed


# ================================================================ a profile's edition
def es_profile_moments(e, tl, recs):
    """The profile's dated entries in time order: its first and latest report, the busiest week, the first outlets,
    dated records it is sure of, and edits caught in its articles."""
    out = []
    if tl.get("n"):
        f = tl["first"]
        out.append({"ts": f["published"], "title": f"First report: {f['title']}", "sub": f["source"], "url": f["url"], "kind": "first"})
        for x in (tl.get("firsts") or [])[1:3]:
            out.append({"ts": x["published"], "title": f"{x['source']} reports it: {x['title']}", "sub": x["source"], "url": x["url"], "kind": "outlet"})
        pk = tl.get("peak") or {}
        if pk and pk.get("about", 0) + pk.get("mentions", 0) >= 3:
            out.append({"ts": pk["at"], "title": f"Busiest {tl['unit']}: {pk['about'] + pk['mentions']} reports", "sub": "", "url": "", "kind": "peak"})
        if tl["latest"]["url"] != f["url"]:
            la = tl["latest"]
            out.append({"ts": la["published"], "title": f"Latest report: {la['title']}", "sub": la["source"], "url": la["url"], "kind": "latest"})
    for c in (tl.get("changes") or [])[:2]:
        out.append({"ts": c["at"], "title": f"Changed after publication: {c['title']}", "sub": c["source"], "url": c["url"], "kind": "edit"})
    dated = [r for r in recs if r.get("at") and (r.get("verdict") == "yes" or r.get("fit") == "sure")]
    dated.sort(key=lambda r: r["at"])
    for r in (dated[:2] + dated[-2:]) if len(dated) > 4 else dated:
        out.append({"ts": r["at"], "title": r["title"], "sub": REC_SRC.get(r["src"], (r["src"],))[0], "url": r.get("url") or "", "kind": "record"})
    seen, uniq = set(), []
    for m in sorted(out, key=lambda m: m["ts"]):
        k = (m["title"][:80], int(m["ts"] // 86400))
        if k not in seen and m["ts"] > 0:
            seen.add(k)
            uniq.append(m)
    if len(uniq) > 9:
        keep = [m for m in uniq if m["kind"] in ("first", "latest", "peak")]
        uniq = sorted(keep + [m for m in uniq if m["kind"] not in ("first", "latest", "peak")][:9 - len(keep)], key=lambda m: m["ts"])
    return uniq


def es_quotes(e, arts):
    """Quotes the profile's articles put in its mouth: a quoted sentence whose speaker is one of its names (for a
    person, the family name too). [{text, source, url, ts}], newest first, each said once."""
    loose, abbr = entity_names(e)
    keys = [n for n in loose + abbr if n]
    if e["type"] == "person":
        last = e["d"]["name"].split()[-1] if e["d"]["name"].split() else ""
        if len(last) >= 4:
            keys.append(last)
    keys = [k.lower() for k in keys]
    if not keys or not arts:
        return []
    urls = [a["url"] for a in arts[:ES_ARTS_READ]]
    bodies = {}
    for i in range(0, len(urls), 300):
        part = urls[i:i + 300]
        for u, b, lede in db().execute(f"SELECT url, body, lede FROM articles WHERE url IN ({','.join('?' * len(part))})", part):
            bodies[u] = clean(" ".join(x for x in (lede, b) if x))
    out, seen = [], set()
    for a in arts[:ES_ARTS_READ]:
        for s in sents((bodies.get(a["url"]) or "")[:12000]):
            q = QUOTE.search(s)
            sp = SPEAKER.search(s)
            if not q or not sp:
                continue
            who = (sp.group(1) or sp.group(2) or "").strip().lower()
            if not any(k in who or who in k for k in keys if len(who) >= 3):
                continue
            txt = re.sub(r"\s+", " ", q.group(1)).strip(" ,.")
            k = txt.lower()[:80]
            if len(txt) < 20 or k in seen:
                continue
            seen.add(k)
            out.append({"text": txt[:300], "source": a["source"], "url": a["url"], "ts": a["published"]})
            break
        if len(out) >= 8:
            break
    return out


# ---- a profile's portrait: Wikimedia Commons first, read only when its owner presses Portrait on the profile's
# PROSE Reports (one Wikidata lookup, one Commons lookup, one picture of about 50 KB, after the estimate); else the
# picture most of its "about" articles carry, from what Piquet holds. Only an open licence or public domain is kept.
ES_PORTRAITS = "prose_portraits"
ES_PORTRAIT_MB = 0.08
ES_OPEN_LIC = re.compile(r"^(?:cc0|cc[ -]by(?:[ -]sa)?(?:[ -]\d(?:\.\d)?)?(?:[ -]\w+)?|public domain|pd\b.*|gfdl.*|attribution(?:-sharealike)?\b.*|no restrictions)$", re.I)


def es_portrait_lic(name):
    """("pd" | "open", the licence's short name) for an open Commons licence, or None for anything else."""
    n = clean(str(name or ""))[:60]
    if not ES_OPEN_LIC.match(n):
        return None
    return ("pd" if re.match(r"public domain|pd\b|cc0|no restrictions", n, re.I) else "open"), n


def es_portrait_fetch(eid):
    """Find and keep a profile's portrait on Wikimedia Commons: the image its Wikidata entry lists, with its
    author and licence. Returns the picture kept, or raises LookupError / ValueError with why."""
    from piquet.reports import image_data  # imported when called: defined later
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile.")
    qid = str((e.get("wikidata") or {}).get("id") or "")
    if not re.fullmatch(r"Q\d+", qid):
        raise LookupError("This profile has no Wikidata entry to find a portrait in.")
    _, raw, _ = fetch_bytes(f"https://www.wikidata.org/w/api.php?action=wbgetclaims&format=json&property=P18&entity={qid}", 200_000)
    claims = (json.loads(raw.decode("utf-8", "replace")).get("claims") or {}).get("P18") or []
    name = next((c["mainsnak"]["datavalue"]["value"] for c in claims if c.get("rank") != "deprecated" and (c.get("mainsnak") or {}).get("datavalue")), "")
    if not name:
        raise LookupError("Its Wikidata entry lists no image.")
    _, raw, _ = fetch_bytes("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo&iiprop=url|extmetadata&iiurlwidth=600&titles="
                            + quote("File:" + name), 300_000)
    pages = (json.loads(raw.decode("utf-8", "replace")).get("query") or {}).get("pages") or {}
    ii = ((next(iter(pages.values()), {}) or {}).get("imageinfo") or [{}])[0]
    md = ii.get("extmetadata") or {}
    lic = es_portrait_lic((md.get("LicenseShortName") or {}).get("value"))
    if not lic:
        raise ValueError(f"Its licence ({clean(str((md.get('LicenseShortName') or {}).get('value') or 'not given'))[:40]}) is not an open one, so it is not kept.")
    artist = clean(html.unescape(re.sub(r"<[^>]+>", " ", str((md.get("Artist") or {}).get("value") or ""))))[:80] or "Unknown author"
    img, page = ii.get("thumburl") or ii.get("url") or "", ii.get("descriptionurl") or ""
    if not (img.startswith("https://") and page.startswith("https://")):
        raise ValueError("Commons gave no picture address.")
    if not image_data(img):
        raise ValueError("The picture could not be kept (too small, too large or the wrong shape).")
    ref = {"img": img, "url": page, "credit": f"{artist} / Wikimedia Commons", "lic": lic[0], "lic_name": lic[1], "at": time.time()}
    allp = kv_get(ES_PORTRAITS) or {}
    allp[eid] = ref
    kv_set(ES_PORTRAITS, allp)
    record("encyclopedia", f"p:{eid}", "ok", f"Portrait kept for {e['d']['name']}: {ref['credit']} ({lic[1]})")
    return ref


def es_profile_portrait(eid, about):
    """The picture At a glance shows: the Commons portrait kept for it, else the held picture most of its "about"
    articles carry (credited to the first outlet that ran it). None when neither is held."""
    ref = (kv_get(ES_PORTRAITS) or {}).get(eid)
    if ref and pic_held(ref.get("img") or ""):
        return ref
    urls = [a["url"] for a in about if a.get("url")][:300]
    if not urls:
        return None
    rows = db().execute(f"SELECT url, image, source FROM articles WHERE url IN ({','.join('?' * len(urls))}) AND image IS NOT NULL AND image != ''", urls).fetchall()
    by = Counter(im for _, im, _ in rows)
    first = {}
    for u, im, src in sorted(rows, key=lambda r: urls.index(r[0])):
        first.setdefault(im, (u, src))
    for im, _n in by.most_common(6):
        r = ep_pic_ref(im, first[im][0], first[im][1])
        if r:
            return r
    return None


def enc_build_profile(eid, now=None):
    """A profile's edition, kept: its fields, dated entries, connections, news, records and own words, in its frame."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile.")
    now = now or time.time()
    every = es_part({"errors": {}, "theater": f"p:{eid}"}, "held", lambda: entity_held(e, 4000), {"about": [], "mentions": [], "maybe": [], "scanned": 0, "found": 0})
    arts = sorted(every["about"] + every["mentions"], key=lambda a: -(a.get("published") or 0))
    lo, hi = frame_range(e.get("frame") or {})
    times = [a["published"] for a in arts if a.get("published")]
    start = min(times) if times else max(lo, e.get("created") or now)
    ed = es_base(f"p:{eid}", e["d"]["name"], "profile", start, min(now, hi), now)
    F = ENTITY_FORMS[e["type"]]
    d = e["d"]
    fields = []
    for key, label, shape, _ in F["fields"]:
        if key == "name":
            continue
        val = ", ".join(d.get(key) or []) if shape == "list" else d.get(key)
        if val:
            fields.append({"label": label, "value": str(val)[:200]})
    recs = es_part(ed, "records", lambda: rec_rows(e), [])
    tl = es_part(ed, "timeline", lambda: entity_timeline(e, every), {"n": 0})
    conns = es_part(ed, "connections", lambda: conn_list(e), [])
    ed["glance"] = {"type": e["type"], "form": F["label"], "fields": fields[:10], "wikidata": e.get("wikidata"), "frame": frame_label(e.get("frame") or {}),
                    "ids": [{"label": REC_IDS[k][0], "value": x.get("v") or "", "url": rec_id_link(k, x.get("v") or "")} for k, x in (e.get("ids") or {}).items() if k in REC_IDS][:6],
                    "counts": {"about": len(every["about"]), "mentions": len(every["mentions"]), "records": len(recs), "connections": len(conns)}}
    ed["n_events"] = len(arts)
    ed["moments"] = es_part(ed, "moments", lambda: es_profile_moments(e, tl, recs), [])
    ed["conns"] = [{"name": c["name"][:80], "type": c.get("type") or "", "role": (c.get("roles") or [""])[0][:60], "srcs": c.get("srcs") or [],
                    "url": (c.get("links") or [""])[0], "profile": bool(c.get("profile"))} for c in conns[:24]]
    outlets = Counter(a["source"] for a in arts)
    ed["news"] = {"unit": tl.get("unit") or "week", "buckets": [(b["at"], b["about"], b["mentions"]) for b in (tl.get("buckets") or [])][-30:],
                  "n": tl.get("n", 0), "peak": tl.get("peak"), "outlets": outlets.most_common(8), "about": len(every["about"]), "mentions": len(every["mentions"])}
    recs_s = sorted(recs, key=lambda r: (not (r.get("verdict") == "yes" or r.get("fit") == "sure"), -(r.get("at") or 0)))
    ed["records"] = [{"title": r["title"][:240], "src": REC_SRC.get(r["src"], (r["src"],))[0], "kind": r.get("kind") or "", "at": r.get("at") or 0,
                      "amount": r.get("amount") or "", "url": r.get("url") or "", "sure": r.get("verdict") == "yes" or r.get("fit") == "sure"} for r in recs_s[:16]]
    posts = []
    for kind in ("own", "social"):
        for x in es_part(ed, "posts", lambda kind=kind: ent_posts(e, kind, 20), []):
            posts.append({"title": clean(x.get("title") or "")[:240], "url": x.get("url") or "", "ts": x.get("published") or 0,
                          "where": x.get("platform") or x.get("site") or ("its website" if kind == "own" else "its account")})
    posts.sort(key=lambda x: -x["ts"])
    ed["words"] = {"quotes": es_part(ed, "quotes", lambda: es_quotes(e, arts), []), "posts": posts[:8]}
    if ed["pictures"]:
        ed["glance"]["portrait"] = es_part(ed, "pictures", lambda: es_profile_portrait(eid, every["about"]), None)
        ed["pics"] = es_part(ed, "pictures", lambda: ep_pic_map([m.get("url") for m in ed["moments"]] + [q.get("url") for q in ed["words"]["quotes"][:5]]), {})
    G, N, W = ed["glance"], ed["news"], ed["words"]
    ed["pages"] = [
        sc_page("pglance", ES_PROFILE_PAGES[0][1], [_fig(f["label"], f["value"]) for f in G["fields"][:8]], bool(G["fields"] or (G["wikidata"] or {}).get("description")),
                "No details on the profile beyond its name."),
        sc_page("ptime", ES_PROFILE_PAGES[1][1], [_fig(es_day(m["ts"]), m["title"]) for m in ed["moments"][:10]], len(ed["moments"]) >= 3, "Fewer than three dated entries."),
        sc_page("pconn", ES_PROFILE_PAGES[2][1], [_fig(c["name"], c["role"]) for c in ed["conns"][:10]], len(ed["conns"]) >= 2, "Fewer than two connections."),
        sc_page("pnews", ES_PROFILE_PAGES[3][1], [_fig("About it", N["about"]), _fig("Mentions it", N["mentions"])] + [_fig(o, c) for o, c in N["outlets"][:6]],
                N["n"] >= 3, "Fewer than three reports about or mentioning it."),
        sc_page("precords", ES_PROFILE_PAGES[4][1], [_fig(r["src"], r["title"]) for r in ed["records"][:10]], bool(ed["records"]), "No records found yet."),
        sc_page("pwords", ES_PROFILE_PAGES[5][1], [_fig(q["source"], q["text"]) for q in W["quotes"][:5]] + [_fig(p["where"], p["title"]) for p in W["posts"][:5]],
                bool(W["quotes"] or W["posts"]), "No quote of its own found in its articles, and no post from its website or accounts."),
    ]
    es_part(ed, "drawing", lambda: enc_draw(ed), 0)
    enc_keep(ed)
    return ed


# ================================================================ building by hand
def enc_build_story(owner, why="built by hand"):
    """Build a trace's or profile's edition now (one encyclopedia build at a time)."""
    kind, oid = es_kind(owner)
    if not kind:
        raise ValueError("Not a trace or a profile.")
    with ENC["lock"]:
        if ENC["run"]:
            raise ValueError("PROSE is already being built.")
        ENC.update(run=True, step="")
    t0 = time.time()
    try:
        ENC["step"] = "the trace" if kind == "trace" else "the profile"
        ed = (enc_build_trace if kind == "trace" else enc_build_profile)(oid)
        n = sum(1 for p in ed["pages"] if p.get("drawn"))
        record("encyclopedia", owner, "ok", f"PROSE Reports for {ed['name']} ({kind}), {ed['label']}: {n} of {len(ed['pages'])} pages drawn ({why}), in {int(time.time() - t0)} s")
        return ed
    finally:
        with ENC["lock"]:
            ENC.update(run=False, step="")


def _es_hand(owner):
    try:
        enc_build_story(owner)
    except ValueError:
        pass
    except Exception as e:
        record("encyclopedia", owner, "fail", f"PROSE Reports could not be built: {e}", traceback.format_exc())


def es_drop(owner):
    """A deleted trace's or profile's editions go with it."""
    if not es_kind(owner)[0]:
        return
    shutil.rmtree(os.path.join(ENC_DIR, re.sub(r"[^\w-]+", "-", owner)), ignore_errors=True)


def es_owners():
    """[(owner id, name)] of every trace and profile with an edition kept, for an editorial's page picker."""
    out = []
    for (d,) in db().execute("SELECT data FROM traces ORDER BY created DESC"):
        t = json.loads(d)
        out.append((f"t:{t['id']}", f"Trace: {es_short(t.get('title') or t['id'])}"))
    for (d,) in db().execute("SELECT data FROM entities ORDER BY created DESC"):
        e = json.loads(d)
        out.append((f"p:{e['id']}", f"Profile: {es_short(e['d'].get('name') or e['id'])}"))
    return [o for o in out if os.path.isdir(os.path.join(ENC_DIR, re.sub(r"[^\w-]+", "-", o[0])))]


# ================================================================ the drawing helpers both share
def es_spine(D, items, title, src_line, no):
    """Era spine: each moment on a vertical line, its date, what happened and where it came from."""
    items = items[:9]
    if len(items) < 3:
        raise EncSkip("Fewer than three moments.")
    placed = []

    def body(y):
        o = []
        x = 150
        h = EP_H - 100 - y
        o.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y + h}" stroke="{EP_INK}" stroke-width="4"/>')
        step = h / len(items)
        # A small picture at a moment whose report has one held (at most three), where the row is tall enough.
        pics = (D.ed.get("pics") or {}) if ep_pics_on(D) and step >= 100 else {}
        shown = {m.get("url") for m in items if m.get("url") in pics}
        shown = set(list(dict.fromkeys(m.get("url") for m in items if m.get("url") in shown))[:3])
        for i, m in enumerate(items):
            yy = y + step * i + 18
            tw = EP_W - 36 - x - 26
            if m.get("url") in shown:
                pw, ph_ = 132, min(76, step - 34)
                pic, _ph = ep_pic(EP_W - 36 - pw, yy - 12, pw, ph_, pics[m["url"]], 10)
                if pic:
                    placed.append(pics[m["url"]])
                    o.append(pic)
                    tw -= pw + 16
            col = {"first": EP_ALERT, "latest": EP_NAVY, "peak": EP_ACC, "edit": "#7A869A"}.get(m.get("kind"), EP_ACC)
            o.append(f'<circle cx="{x}" cy="{yy}" r="11" fill="{col}" stroke="{EP_INK}" stroke-width="2"/>')
            d = datetime.fromtimestamp(m["ts"], TZ)
            o.append(ep_tx(x - 22, yy + 2, f"{d:%-d %b}", 15, 800, EP_INK, "end", EP_GN))
            o.append(ep_tx(x - 22, yy + 20, f"{d:%Y}" if D.ed.get("scope") == "profile" else f"{d:%H:%M}", 12, 600, EP_MUTED, "end", EP_GN))
            g, th = ep_fit(x + 26, yy - 12, tw, max(24, step - 30), m["title"], 15, 700, EP_INK, maxlines=3)
            o.append(g)
            if m.get("sub"):
                o.append(ep_tx(x + 26, yy - 12 + min(th, step - 30) + 14, m["sub"], 12, 600, EP_MUTED, font=EP_GN))
        return "".join(o)
    src = [(es_day(m["ts"], True), m["title"], m.get("sub") or "Piquet", m.get("url") or "") for m in items]
    svg = ep_frame_house(D, title, body, src_line, no)
    return svg, src + ep_pic_rows(placed)


def es_bars(o, x, y, w, h, vals, labels, col=EP_NAVY, col2=None, peak=True):
    """Bars (stacked when vals are pairs) with a few labels under them, never crowding."""
    n = max(1, len(vals))
    tot = [(v[0] + v[1]) if isinstance(v, (tuple, list)) else v for v in vals]
    top = max(tot + [1])
    bw = w / n
    every = max(1, math.ceil(n / 8))
    pk = tot.index(top) if peak and tot.count(top) == 1 else -1
    for j, v in enumerate(vals):
        a, b = (v[0], v[1]) if isinstance(v, (tuple, list)) else (v, 0)
        ha, hb = h * a / top, h * b / top
        bx = x + j * bw + max(1, bw * .12)
        ww = max(1, bw * .76)
        if hb:
            o.append(f'<rect x="{bx:.1f}" y="{y + h - ha - hb:.1f}" width="{ww:.1f}" height="{hb:.1f}" fill="{col2 or "#9DB2C9"}"/>')
        if ha or not hb:
            o.append(f'<rect x="{bx:.1f}" y="{y + h - ha:.1f}" width="{ww:.1f}" height="{max(1.5, ha):.1f}" fill="{EP_ALERT if j == pk else col}"/>')
        if j % every == 0 or j == n - 1 and n - 1 - (j // every) * every >= every * .6:
            o.append(ep_tx(x + j * bw + bw / 2, y + h + 20, labels[j], 12, 700, EP_MUTED, "middle", EP_GN, extra='data-role="axis"'))
    if pk >= 0:
        o.append(ep_tx(min(max(x + pk * bw + bw / 2, x + 20), x + w - 20), y + h - h - 8, f"{top:,}", 14, 800, EP_ALERT, "middle", EP_GN))
    o.append(f'<line x1="{x}" y1="{y + h}" x2="{x + w}" y2="{y + h}" stroke="{EP_INK}" stroke-width="1.5"/>')


def es_hbars(o, x, y, w, rh, rows, col=EP_NAVY, lw=260, flags=False):
    """Horizontal bars: a label, a bar on one scale and its count, one row each."""
    top = max([c for _, c in rows] + [1])
    for i, (lab, c) in enumerate(rows):
        yy = y + i * rh
        lx = x
        if flags:
            o.append(ep_flag(lab, x, yy + (rh - 22) / 2, 32, 22))
            lx = x + 42
        g, _ = ep_fit(lx, yy + 2, lw - (lx - x) - 10, rh - 6, lab, 15, 700, EP_INK, maxlines=2, valign="middle")
        o.append(g)
        bw = (w - lw - 70) * c / top
        o.append(f'<rect x="{x + lw}" y="{yy + rh * .22:.1f}" width="{max(2, bw):.1f}" height="{rh * .56:.1f}" rx="3" fill="{col}"/>')
        o.append(ep_tx(x + lw + max(2, bw) + 8, yy + rh / 2 + 5, f"{c:,}", 14, 800, EP_INK, font=EP_GN))


# ================================================================ the trace pages
def lay_tr_numbers(D, no):
    """Big numbers: reports, outlets, countries, edits, credits, articles read; reports by day; first report and reach."""
    S = D.ed.get("story") or {}
    st = S.get("stats") or {}
    if (st.get("reports") or 0) < 2:
        raise EncSkip("Fewer than two reports.")
    placed = []

    def body(y):
        o = []
        g, th = ep_fit(36, y, EP_W - 72, 58, S.get("title") or D.name, 22, 800, EP_INK, maxlines=2)
        o.append(g)
        y += 70
        tiles = [(st.get("reports") or 0, "reports"), (st.get("outlets") or 0, "outlets"), (st.get("countries") or 0, "countries"),
                 (st.get("edits") or 0, "changed after publication"), (S.get("cited_n") or 0, "credits to other outlets"), (st.get("read") or 0, "read in full")]
        tw, tg = (EP_W - 72 - 32) / 3, 16
        for i, (v, lab) in enumerate(tiles):
            tx, ty = 36 + (i % 3) * (tw + tg), y + (i // 3) * 128
            o.append(f'<rect x="{tx:.1f}" y="{ty}" width="{tw:.1f}" height="112" rx="8" fill="{EP_CARD}"/>')
            o.append(ep_tx(tx + 18, ty + 60, f"{v:,}", 48, 800, EP_ALERT if i == 0 else EP_INK, font=EP_GN))
            o.append(ep_tx(tx + 18, ty + 94, lab, 14, 700, EP_MUTED, font=EP_GN))
        y += 272
        bins = S.get("bins") or []
        o.append(ep_tx(36, y, f"REPORTS EACH {S.get('unit', 'day').upper()}", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
        lab = (lambda t: datetime.fromtimestamp(t, TZ).strftime("%-d %b"))
        es_bars(o, 36, y + 36, EP_W - 72, 230, [c for _, c in bins], [lab(t) for t, _ in bins])
        y += 36 + 230 + 50
        f = S.get("first")
        if f:
            # The earliest report's own picture beside it, when held and the build places pictures; else the card as before.
            pic, ph = ("", 0)
            if D.ed.get("pictures") and S.get("first_pic") and y + 196 < EP_H - 150:
                pic, ph = ep_pic(52, y + 14, 250, 150, S["first_pic"])
            if pic:
                placed.append(S["first_pic"])
                o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="196" rx="8" fill="{EP_CARD}"/><rect x="36" y="{y}" width="6" height="196" rx="3" fill="{EP_ALERT}"/>')
                o.append(pic)
                tx = 322
                o.append(ep_tx(tx, y + 32, f"EARLIEST FOUND · {es_day(f['published'], True, True).upper()}"[:60], 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1"'))
                g, _ = ep_fit(tx, y + 40, EP_W - 36 - tx - 20, 26, f["source"], 15, 800, EP_INK, maxlines=1)
                o.append(g)
                g, _ = ep_fit(tx, y + 72, EP_W - 36 - tx - 20, 110, f["title"], 17, 700, EP_INK, maxlines=4)
                o.append(g)
                y += 216
            else:
                o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="116" rx="8" fill="{EP_CARD}"/><rect x="36" y="{y}" width="6" height="116" rx="3" fill="{EP_ALERT}"/>')
                o.append(ep_tx(58, y + 28, f"EARLIEST FOUND · {es_day(f['published'], True, True).upper()} · {f['source'].upper()}"[:90], 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1"'))
                g, _ = ep_fit(58, y + 40, EP_W - 120, 66, f["title"], 17, 700, EP_INK, maxlines=3)
                o.append(g)
                y += 136
        reach = [x for x in (f"5 outlets in {es_after(st['to5'])}" if st.get("to5") is not None else "",
                             f"10 in {es_after(st['to10'])}" if st.get("to10") is not None else "",
                             f"{st.get('per_day')} reports a day over {st.get('per_day_days')} days" if st.get("per_day") and st.get("per_day_days") else
                             f"{st.get('per_day')} reports a day" if st.get("per_day") else "",
                             f"{st.get('wire_share')}% credit a wire" if st.get("wire_share") else "") if x]
        if S.get("outliers"):
            reach.append(f"{S['outliers']} report{'s' if S['outliers'] != 1 else ''} set aside, outside the story's time frame or burst")
        if reach and y < EP_H - 110:
            g, _ = ep_fit(36, y, EP_W - 72, 40, "Among the reports found: " + "; ".join(reach) + ".", 16, 600, EP_INK, maxlines=2)
            o.append(g)
        return "".join(o)
    src = [("Reports", f"{st.get('reports', 0):,}", "Piquet's trace (GDELT, Bing News and the outlets read)", ""),
           ("Outlets", f"{st.get('outlets', 0):,}", "Piquet's trace", ""), ("Countries", f"{st.get('countries', 0):,}", "Outlets' countries, Piquet's source list", ""),
           ("Changed after publication", f"{st.get('edits', 0):,}", "Piquet's re-reads of each report", "")]
    # The reach and the bars the page prints, from the same trace.
    for lab_, v in (("Time to 5 outlets", es_after(st["to5"]) if st.get("to5") is not None else None),
                    ("Time to 10 outlets", es_after(st["to10"]) if st.get("to10") is not None else None),
                    ("Reports a day", st.get("per_day")), ("Days counted for reports a day", st.get("per_day_days")),
                    ("Reports crediting a wire", f"{st['wire_share']}%" if st.get("wire_share") else None),
                    ("Reports set aside", S.get("outliers"))):
        if v:
            src.append((lab_, str(v), "Piquet's trace", ""))
    lab_d = (lambda t: datetime.fromtimestamp(t, TZ).strftime("%-d %b"))
    src += [(f"Reports, {lab_d(t)}", f"{c:,}", "Piquet's trace", "") for t, c in S.get("bins") or [] if c]
    if S.get("first"):
        src.append(("Earliest found", S["first"]["title"], S["first"]["source"], S["first"].get("url") or ""))
    svg = ep_frame_house(D, "The story in numbers", body, "Piquet's trace: every report it found of the story, read and re-read.", no)
    return svg, src + ep_pic_rows(placed)


def lay_tr_time(D, no):
    return es_spine(D, D.ed.get("moments") or [], "Timeline of reports found", "Piquet's trace: the reports it found in time order (not the events' own times), re-reads that caught changes.", no)


def lay_tr_spread(D, no):
    """Spread board: each outlet in the order it reported, how long after the first, and how it got the story."""
    rows = (D.ed.get("spread") or [])[:13]
    if len(rows) < 3:
        raise EncSkip("Fewer than three outlets.")
    o0 = (D.ed.get("story") or {}).get("origin") or {}
    top = max([r["after"] for r in rows] + [3600])
    sp_ = D.ed.get("shared_pic") if ep_pics_on(D) else None
    band = 190 if sp_ else 0
    placed = []

    def body(y):
        o = []
        if o0.get("outlet"):
            o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="78" rx="8" fill="{EP_CARD}"/><rect x="36" y="{y}" width="6" height="78" rx="3" fill="{EP_ALERT}"/>')
            o.append(ep_tx(58, y + 26, f"{trace_origin_label(o0).upper()} · {o0['outlet'].upper()}"[:80], 13, 800, EP_ALERT if o0.get("kind") != "copied" else EP_ACC, font=EP_GN, extra='letter-spacing="1.5"'))
            g, _ = ep_fit(58, y + 36, EP_W - 120, 36, o0.get("why") or "", 14, 600, EP_INK, maxlines=2)
            o.append(g)
            y += 96
        ax0, ax1 = 470, EP_W - 60
        o.append(ep_tx(36, y + 14, "OUTLET, AND HOW IT GOT THE STORY", 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1.5"'))
        o.append(ep_tx(ax0, y + 14, "TIME AFTER THE EARLIEST FOUND", 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1.5"'))
        y += 28
        nonlocal band
        if band and (EP_H - 110 - y - band) / len(rows) < 40:
            band = 0                      # the rows keep their room: the picture gives way
        rh = min(70, (EP_H - 110 - y - band) / len(rows))
        sc = lambda s: ax0 + (ax1 - ax0) * math.sqrt(max(0, s) / top)
        for i, r in enumerate(rows):
            yy = y + i * rh
            o.append(f'<rect x="36" y="{yy:.1f}" width="{EP_W - 72}" height="{rh - 4:.1f}" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}"/>')
            o.append(ep_pin(52, yy + rh / 2 - 2, i + 1, EP_ALERT if i == 0 else EP_NAVY))
            g, _ = ep_fit(70, yy + 4, ax0 - 84, rh * .5 - 4, r["source"] + (f" ({r['country']})" if r["country"] else ""), 15, 800, EP_INK, maxlines=1, valign="middle")
            o.append(g)
            how = ("earliest found" + (f"; {r['how']}" if r["how"] else "")) if i == 0 else r["how"] or "no credit or copied text found (not proof of independent reporting)"
            g, _ = ep_fit(70, yy + rh * .5, ax0 - 84, rh * .5 - 6, how, 12, 600, "#7A4E00" if r["kind"] == "took" else EP_MUTED, maxlines=1, valign="middle")
            o.append(g)
            cx = sc(r["after"])
            o.append(f'<line x1="{ax0}" y1="{yy + rh / 2 - 2:.1f}" x2="{cx:.1f}" y2="{yy + rh / 2 - 2:.1f}" stroke="#9DB2C9" stroke-width="3"/>')
            o.append(f'<circle cx="{cx:.1f}" cy="{yy + rh / 2 - 2:.1f}" r="7" fill="{EP_ALERT if r["kind"] == "took" else EP_NAVY}"/>')
            lab = "first" if i == 0 else f"+{es_after(r['after'])}"
            o.append(ep_tx(min(cx + 12, ax1 - 4), yy + rh / 2 - 10 if cx + 12 > ax1 - 60 else yy + rh / 2 + 3, lab, 13, 800, EP_INK, "end" if cx + 12 > ax1 - 60 else "start", EP_GN))
        if band:
            by_ = y + rh * len(rows) + 16
            pic, _ph = ep_pic(36, by_, 260, 150, sp_["pic"])
            if pic:
                placed.append(sp_["pic"])
                o.append(pic)
                o.append(ep_tx(316, by_ + 18, "THE PICTURE OUTLETS SHARED", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
                g, _ = ep_fit(316, by_ + 30, EP_W - 36 - 316, 110,
                              f"The same picture ran in {sp_['reports']} reports from {sp_['outlets']} outlet{'s' if sp_['outlets'] != 1 else ''}, first found with {sp_['first']}.", 17, 700, EP_INK, maxlines=4)
                o.append(g)
        return "".join(o)
    src = [(f"{i + 1}. {r['source']}", ("first" if i == 0 else f"+{es_after(r['after'])}") + (f"; {r['how']}" if r["how"] else ""), r["source"], r["url"]) for i, r in enumerate(rows)]
    svg = ep_frame_house(D, "How it spread", body, "Piquet's trace; credits named or linked in each report; Piquet's article fingerprints (republished, copied, borrowed).", no)
    if placed:
        src.append(("Reports running the same picture", f"{sp_['reports']} from {sp_['outlets']} outlets", "Piquet's trace (picture fingerprints)", ""))
    return svg, src + ep_pic_rows(placed)


def lay_tr_head(D, no):
    """Headline and figures: how an outlet changed its own headline, each title at the time Piquet first saw it, then the
    figures as the reports first gave them. Headlines of different outlets are never set against each other; an edition
    kept before this (which did) shows its figures only."""
    chg, figs = (D.ed.get("head_changes") or [])[:3], [f for f in D.ed.get("figures") or [] if f.get("context")][:8]   # F17: never a figure without its words
    if not chg and len(figs) < 2:
        raise EncSkip("No outlet changed its headline, and fewer than two figures.")

    def body(y):
        o = []
        if chg:
            o.append(ep_tx(36, y + 14, "HOW AN OUTLET CHANGED ITS HEADLINE", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 30
            n = sum(len(h["steps"]) for h in chg) + len(chg)
            room = (EP_H - 110 - y) * (.55 if figs else 1)
            rh = min(70, room / max(1, n))
            for h in chg:
                o.append(ep_tx(36, y + 14, h["source"][:60], 15, 800, EP_INK, font=EP_GN))
                y += rh * .6
                top = y
                for i, st in enumerate(h["steps"]):
                    yy = y + i * rh
                    o.append(f'<circle cx="52" cy="{yy + 8:.1f}" r="6" fill="{EP_NAVY if i == len(h["steps"]) - 1 else EP_MUTED}"/>')
                    o.append(ep_tx(72, yy + 13, ("First seen " if i == 0 else "Changed, seen ") + es_day(st["ts"], True), 12, 800, EP_MUTED, font=EP_GN))
                    g, _ = ep_fit(72, yy + 18, EP_W - 108, rh - 22, st["title"], 15, 600, EP_INK, maxlines=2)
                    o.append(g)
                o.append(f'<line x1="52" y1="{top + 8:.1f}" x2="52" y2="{top + rh * (len(h["steps"]) - 1) + 8:.1f}" stroke="{EP_LINE}" stroke-width="2"/>')
                y += rh * len(h["steps"]) + 6
            y += 10
        if figs:
            o.append(ep_tx(36, y + 14, "FIGURES AS THEY FIRST APPEARED", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 28
            cw = (EP_W - 72 - 16) / 2
            rows = math.ceil(len(figs) / 2)
            ch = min(96, (EP_H - 100 - y) / rows - 10)
            for i, f in enumerate(figs):
                x, yy = 36 + (i % 2) * (cw + 16), y + (i // 2) * (ch + 10)
                o.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="6" fill="{EP_CARD}"/>')
                g, _ = ep_fit(x + 14, yy + 4, cw - 28, ch * .32, f["figure"], 18, 800, EP_INK, maxlines=1, valign="middle")
                o.append(g)
                context = ((f"Attributed claim · {f['attribution']}. ") if f.get("attribution") else "") + (f.get("context") or "")
                g, _ = ep_fit(x + 14, yy + ch * .34, cw - 28, ch * .42, context, 11.5, 400, EP_INK, maxlines=2)
                o.append(g)
                g, _ = ep_fit(x + 14, yy + ch * .78, cw - 28, ch * .2, f"{es_day(f['ts'], True)} · {f['source']}", 11, 600, EP_MUTED, maxlines=1)
                o.append(g)
        return "".join(o)
    src = [(f"Headline, {h['source']}, seen {es_day(st['ts'], True)}", st["title"], h["source"], h.get("url") or "") for h in chg for st in h["steps"]]
    src += [(f"Figure, {es_day(f['ts'], True)}", f"{f['figure']}: " + ((f"attributed to {f['attribution']}; ") if f.get("attribution") else "")
             + (f.get("context") or "")[:300], f["source"], f.get("url") or "") for f in figs]
    return ep_frame_house(D, "Headline and figures", body, "Piquet's trace: one outlet's headline as each read found it; figures read from the reports' text.", no), src


def lay_tr_named(D, no):
    """Actors and bars: the names the reports carry most, and the countries they name."""
    N = D.ed.get("named") or {}
    names, places = (N.get("names") or [])[:10], (N.get("places") or [])[:6]
    if len(names) < 3:
        raise EncSkip("Fewer than three names.")

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 44, f"Names in two or more of the {N.get('read', 0):,} reports read in full, each counted once a report.", 16, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 56
        o.append(ep_tx(36, y + 14, "PEOPLE, GROUPS AND ORGANISATIONS", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
        y += 26
        room = EP_H - 110 - y - (60 + len(places) * 52 if places else 0)
        rh = min(56, room / len(names))
        es_hbars(o, 36, y, EP_W - 72, rh, names)
        y += rh * len(names) + 24
        if places:
            o.append(ep_tx(36, y + 14, "COUNTRIES NAMED", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 26
            es_hbars(o, 36, y, EP_W - 72, min(52, (EP_H - 100 - y) / len(places)), places, "#5B7FA6", flags=True)
        return "".join(o)
    src = [("Reports read in full", f"{N.get('read', 0):,}", "Piquet's trace", "")] + \
        [(n, f"{c} reports", "Piquet's trace (reports read in full)", "") for n, c in names] + [(p, f"{c} reports", "Piquet's trace", "") for p, c in places]
    return ep_frame_house(D, "Who and what is named", body, "The trace's reports read in full; names found by capitalised word runs, no AI.", no), src


def lay_tr_record(D, no):
    """The ledger of what the reports cite: statements, filings, studies and other outlets, each with an example."""
    R = D.ed.get("record") or {}
    kinds = R.get("kinds") or []
    if not kinds:
        raise EncSkip("Nothing cited.")
    cited = (R.get("cited") or [])[:6]

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 44, f"Of the {R.get('read', 0):,} reports read in full, how many lean on each kind of source.", 16, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 56
        top = max(k["reports"] for k in kinds)
        room = EP_H - 110 - y - (50 + len(cited) * 40 if cited else 0)
        rh = min(168, room / len(kinds))
        for i, k in enumerate(kinds):
            yy = y + i * rh
            o.append(f'<rect x="36" y="{yy:.1f}" width="{EP_W - 72}" height="{rh - 10:.1f}" rx="6" fill="{EP_CARD}"/>')
            o.append(ep_tx(52, yy + 28, k["kind"], 18, 800, EP_INK, font=EP_GN))
            bw = 300 * k["reports"] / top
            o.append(f'<rect x="{EP_W - 52 - 300}" y="{yy + 14:.1f}" width="{bw:.1f}" height="20" rx="3" fill="{EP_NAVY}"/>')
            o.append(ep_tx(EP_W - 52 - 300 - 10, yy + 30, f"{k['reports']:,} report{'s' if k['reports'] != 1 else ''}", 14, 800, EP_INK, "end", EP_GN))
            ex = k.get("example") or {}
            if ex and rh > 70:
                g, th = ep_fit(52, yy + 44, EP_W - 120, rh - 82, f"“{ex.get('quote', '')}”", 13, 400, EP_INK, maxlines=4)
                o.append(g)
                o.append(ep_tx(52, yy + rh - 22, f"{ex.get('source', '')} · {es_day(ex['ts'], True) if ex.get('ts') else ''}"[:90], 12, 700, EP_MUTED, font=EP_GN))
        y += rh * len(kinds) + 14
        if cited:
            o.append(ep_tx(36, y + 14, "OUTLETS CREDITED MOST", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 26
            es_hbars(o, 36, y, EP_W - 72, min(40, (EP_H - 100 - y) / len(cited)), [(a, b) for a, b in cited], "#5B7FA6")
        return "".join(o)
    src = [("Reports read in full", f"{R.get('read', 0):,}", "Piquet's trace", "")] + \
        [(k["kind"], f"{k['reports']} reports", (k.get("example") or {}).get("source", ""), (k.get("example") or {}).get("url", "")) for k in kinds]
    src += [(f"Credited: {a}", f"{b} reports", "Piquet's trace", "") for a, b in cited]
    return ep_frame_house(D, "The record", body, "The trace's reports read in full: the words they cite by (statements, filings, studies), credits named or linked.", no), src


# ================================================================ the profile pages
def lay_pr_glance(D, no):
    """Fact card: the profile's own fields, what Wikidata says it is, its identifiers and what Piquet holds on it."""
    G = D.ed.get("glance") or {}
    fields = (G.get("fields") or [])[:10]
    wd = (G.get("wikidata") or {}).get("description") or ""
    if not fields and not wd:
        raise EncSkip("No details.")

    por = G.get("portrait") if ep_pics_on(D) else None
    placed = []

    def body(y):
        o = []
        tw = EP_W - 72
        y_pic = y
        if por:
            pic, ph = ep_pic(EP_W - 36 - 190, y, 190, 236, por)
            if pic:
                placed.append(por)
                o.append(pic)
                tw -= 210
                y_pic = y + ph + 14
        g, th = ep_fit(36, y, tw, 60, D.ed.get("full_name") or D.name, 40, 800, EP_INK, maxlines=1 if tw > 600 else 2, font=EP_HF)
        o.append(g)
        y += 70 if tw > 600 else max(70, th + 10)
        o.append(ep_chip(36, y, 150, 32, ES_TYPE_COL.get(G.get("type"), EP_NAVY), G.get("form") or "", 14))
        g, _ = ep_fit(204, y + 6, tw - 168, 22, f"Time frame: {G.get('frame', '')}", 14, 600, EP_MUTED, maxlines=1, font=EP_GN)
        o.append(g)
        y += 50
        if wd:
            g, th = ep_fit(36, y, tw, 52 if tw > 600 else 76, f"Wikidata (community-edited): {wd}", 16, 600, EP_INK, maxlines=2 if tw > 600 else 3)
            o.append(g)
            y += th + 18
        y = max(y, y_pic)
        cw = (EP_W - 72 - 16) / 2
        rows = math.ceil(len(fields) / 2) if fields else 0
        ch = min(92, (EP_H - 110 - y - 230) / max(1, rows) - 10) if rows else 0
        for i, f in enumerate(fields):
            x, yy = 36 + (i % 2) * (cw + 16), y + (i // 2) * (ch + 10)
            o.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="6" fill="{EP_CARD}"/>')
            o.append(ep_tx(x + 14, yy + 22, f["label"].upper(), 11, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1.5"'))
            g, _ = ep_fit(x + 14, yy + 30, cw - 28, ch - 36, f["value"], 16, 700, EP_INK, maxlines=3)
            o.append(g)
        y += rows * (ch + 10) + 16
        C = G.get("counts") or {}
        tiles = [(C.get("about", 0), "about it"), (C.get("mentions", 0), "mention it"), (C.get("records", 0), "records"), (C.get("connections", 0), "connections")]
        tw = (EP_W - 72 - 36) / 4
        for i, (v, lab) in enumerate(tiles):
            tx = 36 + i * (tw + 12)
            o.append(ep_tx(tx, y + 50, f"{v:,}", 44, 800, EP_INK, font=EP_GN))
            o.append(ep_tx(tx + 2, y + 76, lab, 14, 700, EP_MUTED, font=EP_GN))
        y += 100
        ids = G.get("ids") or []
        if ids and y < EP_H - 140:
            g, _ = ep_fit(36, y, EP_W - 72, EP_H - 110 - y, "Identifiers: " + "; ".join(f"{x['label']} {x['value']}" for x in ids), 14, 600, EP_INK, maxlines=3)
            o.append(g)
        return "".join(o)
    src = [(f["label"], f["value"], "The profile, as entered", "") for f in fields]
    if wd:
        src.append(("Wikidata", wd, "Wikidata (community-edited)", f"https://www.wikidata.org/wiki/{(G.get('wikidata') or {}).get('id', '')}"))
    src += [(x["label"], x["value"], x["label"], x.get("url") or "") for x in G.get("ids") or []]
    svg = ep_frame_house(D, "At a glance", body, "The profile's own fields; Wikidata (community-edited); Piquet's articles, records and connections.", no)
    return svg, src + ep_pic_rows(placed)


def lay_pr_time(D, no):
    return es_spine(D, D.ed.get("moments") or [], "Timeline", "Piquet's articles naming it; its records (dates as each source gives them); re-reads that caught changes.", no)


def lay_pr_conn(D, no):
    """Web: the profile at the middle, each connection round it, coloured by kind, its role beside it."""
    cs = (D.ed.get("conns") or [])[:12]
    if len(cs) < 2:
        raise EncSkip("Fewer than two connections.")

    def body(y):
        o = []
        cx, cy, R = EP_W / 2, y + 300, 250
        n = len(cs)
        pts = []
        for i, c in enumerate(cs):
            a = -math.pi / 2 + 2 * math.pi * i / n
            pts.append((cx + R * math.cos(a), cy + R * math.sin(a) * .95, a))
        for (px, py, _), c in zip(pts, cs):
            o.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="{EP_LINE if not c["profile"] else "#9DB2C9"}" stroke-width="{3 if c["profile"] else 2}"/>')
        o.append(f'<circle cx="{cx}" cy="{cy}" r="74" fill="{ES_TYPE_COL.get((D.ed.get("glance") or {}).get("type"), EP_NAVY)}"/>')
        g, _ = ep_fit(cx - 64, cy - 40, 128, 80, D.name, 16, 800, "#FFFFFF", "middle", maxlines=4, valign="middle")
        o.append(g)
        for (px, py, a), c in zip(pts, cs):
            col = ES_TYPE_COL.get(c["type"], EP_MUTED)
            o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="15" fill="{col}" stroke="#FFFFFF" stroke-width="3"/>')
            ca = math.cos(a)
            lw = 168
            if abs(ca) < .3:
                ax, anchor, lx = px, "middle", px - lw / 2
                ly = py - 66 if math.sin(a) < 0 else py + 22
            elif ca > 0:
                ax, anchor, lx, ly = px + 22, "start", px + 22, py - 20
            else:
                ax, anchor, lx, ly = px - 22, "end", px - 22 - lw, py - 20
            lx = min(max(lx, 8), EP_W - 8 - lw)
            g, th = ep_fit(lx, ly, lw, 40, c["name"], 14, 800, EP_INK, anchor, maxlines=2)
            o.append(g)
            g, _ = ep_fit(lx, ly + min(40, th) + 2, lw, 18, c["role"], 11.5, 600, EP_MUTED, anchor, maxlines=1)
            o.append(g)
        yy = cy + R + 80
        x = 36
        for t, col in ES_TYPE_COL.items():
            o.append(f'<circle cx="{x + 8}" cy="{yy - 5}" r="8" fill="{col}"/>' + ep_tx(x + 22, yy, t.capitalize(), 13, 700, EP_INK, font=EP_GN))
            x += 130
        o.append(ep_tx(EP_W - 36, yy, "Thicker line: Piquet keeps its profile", 12, 600, EP_MUTED, "end", EP_GN))
        # Under the web: every connection kept with the edition, its role and where it came from, as many as fit.
        allc = D.ed.get("conns") or []
        yy += 26
        cw, rh = (EP_W - 72 - 20) / 2, 44
        fit = max(0, int((EP_H - 100 - yy) // rh)) * 2
        for i, c in enumerate(allc[:fit]):
            x, ry = 36 + (i % 2) * (cw + 20), yy + (i // 2) * rh
            o.append(f'<circle cx="{x + 7}" cy="{ry + 12}" r="6" fill="{ES_TYPE_COL.get(c["type"], EP_MUTED)}"/>')
            g, _ = ep_fit(x + 20, ry, cw - 20, 20, c["name"], 13.5, 800, EP_INK, maxlines=1)
            o.append(g)
            g, _ = ep_fit(x + 20, ry + 20, cw - 20, 18, " · ".join(x_ for x_ in (c["role"], ", ".join(c["srcs"])) if x_), 11.5, 600, EP_MUTED, maxlines=1)
            o.append(g)
        more = len(allc) - min(fit, len(allc))
        if more > 0:
            o.append(ep_tx(EP_W - 36, EP_H - 84, f"And {more} more on the profile's Connections tab.", 12, 600, EP_MUTED, "end", EP_GN))
        return "".join(o)
    src = [(c["name"], c["role"], ", ".join(c["srcs"]) or "Profile", c.get("url") or "") for c in D.ed.get("conns") or []]
    return ep_frame_house(D, "Connections", body, "The profile; Wikidata (community-edited); SEC, GLEIF, Companies House and nonprofit filings; the reader's own links.", no), src


def lay_pr_news(D, no):
    """Bars: reports about it and mentioning it each week (or month), and the outlets that name it most."""
    N = D.ed.get("news") or {}
    if (N.get("n") or 0) < 3:
        raise EncSkip("Fewer than three reports.")
    bk = N.get("buckets") or []

    def body(y):
        o = []
        o.append(ep_tx(36, y + 60, f"{N.get('about', 0):,}", 60, 800, EP_INK, font=EP_GN) + ep_tx(38, y + 88, "reports about it", 15, 700, EP_MUTED, font=EP_GN))
        o.append(ep_tx(330, y + 60, f"{N.get('mentions', 0):,}", 60, 800, "#5B7FA6", font=EP_GN) + ep_tx(332, y + 88, "mention it", 15, 700, EP_MUTED, font=EP_GN))
        pk = N.get("peak") or {}
        if pk:
            g, _ = ep_fit(600, y + 20, EP_W - 36 - 600, 70, f"Busiest {N.get('unit', 'week')}: {datetime.fromtimestamp(pk['at'], TZ):%-d %b %Y}, {pk.get('about', 0) + pk.get('mentions', 0)} reports", 14, 700, EP_INK, maxlines=3)
            o.append(g)
        y += 120
        o.append(ep_tx(36, y, f"EACH {N.get('unit', 'week').upper()}: ABOUT IT (DARK), MENTIONING IT (LIGHT)", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1.5"'))
        fmt = "%b %Y" if N.get("unit") == "month" else "%-d %b"
        es_bars(o, 36, y + 34, EP_W - 72, 300, [(a, m) for _, a, m in bk], [datetime.fromtimestamp(t, TZ).strftime(fmt) for t, _, _ in bk], col2="#9DB2C9")
        y += 34 + 300 + 56
        outs = N.get("outlets") or []
        if outs:
            o.append(ep_tx(36, y, "OUTLETS THAT NAME IT MOST", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 16
            es_hbars(o, 36, y, EP_W - 72, min(48, (EP_H - 100 - y) / len(outs)), [(a, b) for a, b in outs])
        return "".join(o)
    src = [("Reports about it", f"{N.get('about', 0):,}", "Piquet's articles and the profile's searches", ""),
           ("Reports mentioning it", f"{N.get('mentions', 0):,}", "Piquet's articles and the profile's searches", "")]
    src += [(a, f"{b} reports", a, "") for a, b in N.get("outlets") or []]
    return ep_frame_house(D, "In the news", body, "What Piquet holds naming it, and the profile's GDELT and Bing News searches, in its time frame.", no), src


def lay_pr_records(D, no):
    """The ledger of records: date, source, what it is, and the amount where there is one."""
    rows = (D.ed.get("records") or [])[:13]
    if not rows:
        raise EncSkip("No records.")

    def body(y):
        o = [ep_tx(36, y + 14, "DATE", 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'),
             ep_tx(150, y + 14, "SOURCE AND RECORD", 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'),
             ep_tx(EP_W - 36, y + 14, "AMOUNT", 12, 800, EP_MUTED, "end", EP_GN, extra='letter-spacing="2"')]
        y += 28
        rh = min(76, (EP_H - 110 - y) / len(rows))
        for i, r in enumerate(rows):
            yy = y + i * rh
            o.append(f'<rect x="36" y="{yy:.1f}" width="{EP_W - 72}" height="{rh - 4:.1f}" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}"/>')
            o.append(ep_tx(46, yy + 22, es_day(r["at"]) if r["at"] else "standing", 13, 700, EP_INK, font=EP_GN))
            o.append(ep_tx(150, yy + 18, (r["src"] + ("" if r["sure"] else " · possible")).upper()[:60], 11, 800, EP_MUTED if r["sure"] else "#B5651D", font=EP_GN))
            g, _ = ep_fit(150, yy + 24, (EP_W - 36 - 150 - 140) if r["amount"] else (EP_W - 36 - 150 - 12), rh - 30, r["title"], 14, 600, EP_INK, maxlines=2)
            o.append(g)
            if r["amount"]:
                g, _ = ep_fit(EP_W - 36 - 130, yy + 4, 120, rh - 12, r["amount"], 15, 800, EP_INK, "end", maxlines=1, valign="middle")
                o.append(g)
        return "".join(o)
    src = [(es_day(r["at"]) if r["at"] else "Standing", r["title"] + (f" ({r['amount']})" if r["amount"] else ""), r["src"], r["url"]) for r in rows]
    return ep_frame_house(D, "Records", body, "Public records from free sources, each with its source and date; possible matches marked.", no), src


def lay_pr_words(D, no):
    """Own words: quotes its articles give it, then posts from its own website and accounts, dated."""
    W = D.ed.get("words") or {}
    qs, ps = (W.get("quotes") or [])[:5], (W.get("posts") or [])[:6]
    if not qs and not ps:
        raise EncSkip("No quotes or posts.")
    placed = []

    def body(y):
        o = []
        if qs:
            o.append(ep_tx(36, y + 14, "IN ITS OWN WORDS, AS QUOTED", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 28
            room = (EP_H - 110 - y) * (.62 if ps else 1)
            rh = min(150, room / len(qs))
            pics = (D.ed.get("pics") or {}) if ep_pics_on(D) and rh >= 110 else {}
            for i, q in enumerate(qs):
                yy = y + i * rh
                o.append(f'<rect x="36" y="{yy:.1f}" width="6" height="{rh - 16:.1f}" fill="{EP_ACC}"/>')
                o.append(ep_tx(56, yy + 40, "“", 52, 800, EP_ACC, font=EP_SERIF, check=False))
                qw = EP_W - 128
                if q.get("url") in pics and pics[q["url"]] not in placed:
                    pic, _ph = ep_pic(EP_W - 36 - 150, yy + 2, 150, min(88, rh - 40), pics[q["url"]], 10)
                    if pic:
                        placed.append(pics[q["url"]])
                        o.append(pic)
                        qw -= 166
                g, th = ep_fit(92, yy + 2, qw, rh - 40, q["text"], 17, 600, EP_INK, maxlines=4)
                o.append(g)
                o.append(ep_tx(92, yy + rh - 24, f"{q['source']} · {es_day(q['ts']) if q.get('ts') else ''}"[:90], 12, 700, EP_MUTED, font=EP_GN))
            y += rh * len(qs) + 10
        if ps:
            o.append(ep_tx(36, y + 14, "FROM ITS WEBSITE AND ACCOUNTS", 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"'))
            y += 28
            rh = min(70, (EP_H - 100 - y) / len(ps))
            for i, p in enumerate(ps):
                yy = y + i * rh
                o.append(ep_tx(36, yy + 18, f"{es_day(p['ts']) if p['ts'] else ''} · {p['where']}"[:60], 12, 800, EP_MUTED, font=EP_GN))
                g, _ = ep_fit(36, yy + 24, EP_W - 72, rh - 28, p["title"], 15, 600, EP_INK, maxlines=2)
                o.append(g)
        return "".join(o)
    src = [(f"Quote, {es_day(q['ts']) if q.get('ts') else ''}", q["text"], q["source"], q["url"]) for q in qs]
    src += [(f"Post, {es_day(p['ts']) if p['ts'] else ''}", p["title"], p["where"], p["url"]) for p in ps]
    svg = ep_frame_house(D, "Own words", body, "Quotes in the articles Piquet holds naming it; posts from its own website and the accounts confirmed for it.", no)
    return svg, src + ep_pic_rows(placed)


EP_SETS.update({
    "tnumbers": [("big", "Big numbers", lay_tr_numbers)],
    "ttime": [("spine", "Era spine", lay_tr_time)],
    "tspread": [("board", "Spread board", lay_tr_spread)],
    "thead": [("versions", "Headlines and figure cards", lay_tr_head)],
    "tnamed": [("bars", "Actors and bars", lay_tr_named)],
    "trecord": [("ledger", "The record", lay_tr_record)],
    "pglance": [("card", "Fact card", lay_pr_glance)],
    "ptime": [("spine", "Era spine", lay_pr_time)],
    "pconn": [("web", "Web", lay_pr_conn)],
    "pnews": [("bars", "Bars and outlets", lay_pr_news)],
    "precords": [("ledger", "The ledger", lay_pr_records)],
    "pwords": [("quotes", "Quotes and posts", lay_pr_words)],
})


# What this file adds, for `from piquet.encstory import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
