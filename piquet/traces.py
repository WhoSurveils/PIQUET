"""Story traces: every report of one story Piquet can find, who was first, what changed, who credits whom, and
where it spread.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, difflib, hashlib, io, json, math, os, re, secrets, threading, time, zlib, traceback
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
from piquet.editions import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ story traces
# A trace is a portfolio the reader starts on one story: every report of it Piquet can find, from the
# first to the latest, with each article's full text kept for good, re-read now and then to catch
# edits, the outlets each one cites, and where it was reported. It runs until the reader ends it or
# the story goes quiet for the days they set. Nothing is traced unless the reader asks.

TRACE_LOOKBACK = (1, 3, 7, 14, 30, 90)       # days back to search for the first report
TRACE_QUIET = (0, 1, 2, 3, 7, 14, 30)        # days without a new report before it ends on its own; 0 never
TRACE_MAX_DOCS = 600
TRACE_MAX_READ = 150
TRACE_MAX_ACTIVE = 5   # traces running at once, to spare the machine, the line and the sites   # full articles read per trace; past that, new reports keep their headline, to spare the line
# Outlets named in the text the way stories cite them, beyond the names Piquet already knows.
CITE_ALIASES = {"AP": "AP News", "Associated Press": "AP News", "the AP": "AP News", "Reuters": "Reuters", "AFP": "AFP",
                "Agence France-Presse": "AFP", "Bloomberg": "Bloomberg", "the New York Times": "New York Times",
                "The New York Times": "New York Times", "the Washington Post": "Washington Post", "CNN": "CNN",
                "the BBC": "BBC News", "BBC": "BBC News", "the Wall Street Journal": "Wall Street Journal",
                "Axios": "Axios", "Politico": "Politico", "NBC News": "NBC News", "CBS News": "CBS News", "ABC News": "ABC News",
                "Fox News": "Fox News", "Al Jazeera": "Al Jazeera", "TASS": "TASS", "Xinhua": "Xinhua", "Interfax": "Interfax",
                "the Financial Times": "Financial Times", "Financial Times": "Financial Times", "The Guardian": "The Guardian",
                "the Guardian": "The Guardian", "Yonhap": "Yonhap", "Kyodo": "Kyodo", "Anadolu": "Anadolu Agency",
                "the Times of Israel": "Times of Israel", "Haaretz": "Haaretz", "Le Monde": "Le Monde", "Der Spiegel": "Der Spiegel",
                "NPR": "NPR", "The Hill": "The Hill", "Semafor": "Semafor", "The Information": "The Information"}
CITE_VERBS = (r"(?:according to|reported by|first reported by|as reported by|citing|cited by|told|said to|in an interview with|"
              r"confirmed to|in a statement to)")
DATELINE = re.compile(r"^\s*([A-Z][A-Z .'\-]{2,40}(?:,\s*[A-Z][\w .'\-]{2,30})?)\s*(?:\((?:AP|Reuters|AFP|UPI)\))?\s*[—–-]{1,2}\s")
WIRE_TAG = re.compile(r"\((AP|Reuters|AFP|UPI|Bloomberg)\)\s*[—–-]")
# ISO country codes as Piquet names countries, for placing an outlet on the spread map.
CC_NAME = {"US": "United States", "UK": "United Kingdom", "GB": "United Kingdom", "CA": "Canada", "MX": "Mexico", "FR": "France",
           "DE": "Germany", "IT": "Italy", "ES": "Spain", "PT": "Portugal", "NL": "Netherlands", "BE": "Belgium", "IE": "Ireland",
           "PL": "Poland", "UA": "Ukraine", "RU": "Russia", "BY": "Belarus", "CZ": "Czech Republic", "AT": "Austria",
           "CH": "Switzerland", "SE": "Sweden", "NO": "Norway", "FI": "Finland", "DK": "Denmark", "GR": "Greece", "TR": "Turkey",
           "IL": "Israel", "PS": "Palestinian Territories", "LB": "Lebanon", "SY": "Syria", "IQ": "Iraq", "IR": "Iran",
           "SA": "Saudi Arabia", "AE": "United Arab Emirates", "QA": "Qatar", "KW": "Kuwait", "BH": "Bahrain", "OM": "Oman",
           "JO": "Jordan", "EG": "Egypt", "LY": "Libya", "TN": "Tunisia", "DZ": "Algeria", "MA": "Morocco", "SD": "Sudan",
           "ET": "Ethiopia", "SO": "Somalia", "KE": "Kenya", "UG": "Uganda", "RW": "Rwanda", "CD": "DR Congo", "NG": "Nigeria",
           "GH": "Ghana", "ZA": "South Africa", "ZW": "Zimbabwe", "CN": "China", "TW": "Taiwan", "HK": "Hong Kong", "JP": "Japan",
           "KR": "South Korea", "KP": "North Korea", "IN": "India", "PK": "Pakistan", "AF": "Afghanistan", "BD": "Bangladesh",
           "LK": "Sri Lanka", "MM": "Myanmar", "TH": "Thailand", "VN": "Vietnam", "KH": "Cambodia", "MY": "Malaysia",
           "SG": "Singapore", "ID": "Indonesia", "PH": "Philippines", "AU": "Australia", "NZ": "New Zealand", "BR": "Brazil",
           "AR": "Argentina", "CO": "Colombia", "VE": "Venezuela", "CL": "Chile", "PE": "Peru", "CU": "Cuba", "JM": "Jamaica",
           "KZ": "Kazakhstan", "GE": "Georgia (country)", "AM": "Armenia", "AZ": "Azerbaijan", "RO": "Romania", "HU": "Hungary",
           "RS": "Serbia", "BG": "Bulgaria", "LV": "Latvia", "LT": "Lithuania", "EE": "Estonia", "VA": "Vatican City", "UY": "Uruguay"}
EXTRA_PTS = {"United States": US_CENTER, "Hong Kong": (22.3, 114.2), "Singapore": (1.35, 103.8), "Sri Lanka": (7.9, 80.7),
             "New Zealand": (-41, 174), "Ghana": (7.9, -1), "Zimbabwe": (-19, 29.8), "Jamaica": (18.1, -77.3),
             "Vatican City": (41.9, 12.45), "Uruguay": (-32.5, -55.8), "Hungary": (47.2, 19.4)}


def country_pt(name):
    return COUNTRY_PTS.get(name) or EXTRA_PTS.get(name)


def trace_get(tid):
    r = db().execute("SELECT data FROM traces WHERE id=?", (tid,)).fetchone()
    return json.loads(r[0]) if r else None


def trace_put(t):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO traces VALUES(?,?,?)", (t["id"], t["created"], json.dumps(t)))


def trace_docs(tid):
    return [json.loads(d) for (d,) in db().execute("SELECT data FROM trace_docs WHERE trace=? ORDER BY published", (tid,))]


def trace_doc_put(c, tid, doc, fp=True):
    """Keep a trace's report; one read is fingerprinted as any article is (fp: not for an archived copy)."""
    c.execute("INSERT OR REPLACE INTO trace_docs VALUES(?,?,?,?)", (tid, doc["url"], doc["published"], json.dumps(doc)))
    if fp and core.FP["hook"] and doc.get("text"):
        try:
            core.FP["hook"]([{"url": doc["url"], "source": doc.get("source"), "title": doc.get("title"), "body": doc["text"],
                              "lede": doc.get("lede"), "published": doc.get("published"), "fetched": doc.get("found"),
                              "est": 0, "updated": doc.get("updated"), "image": doc.get("image")}])
        except Exception as e:
            log(f"fingerprints: {e}")


OUTLETISH = re.compile(r"\b(Reporter|Times|News|Post|Herald|Journal|Gazette|Telegraph|Mail|Express|Tribune|Chronicle|"
                       r"Standard|Press|Observer|Independent|Mirror|Echo|Advertiser|Courier|Daily|Network)$")


def trace_keys(r):
    """Search words for an event: the names its reports share most (people, places, groups), then the
    terms that set it apart. Generic headline words ('family', 'pays') would pull in other stories."""
    outlets = {m["source"].lower() for m in r["members"]} | {o.lower() for o in CITE_ALIASES}
    texts = [m["title"] + " " + (m.get("lede") or "") for m in r["members"][:40]]
    ents, low = Counter(), " ".join(texts)
    for e in r["entities"]:
        n = sum(1 for x in texts if e in x)
        if len(e) <= 2 or e.lower() in outlets or e in HOT_STOP or not n or e in REG.by_name or OUTLETISH.search(e):
            continue
        # A single word the reports also write in lower case ('Family', 'Employee') is an ordinary word.
        if " " not in e and re.search(r"\b" + re.escape(e.lower()) + r"\b", low):
            continue
        ents[e] = n + (2 if e in r["headline"] else 0)
    # "Massive Microsoft", "Hours-long Microsoft": a name with a word stuck before it is the name, already there.
    ranked = [e for e, _ in ents.most_common(10)]
    ranked = [e for e in ranked if not (" " in e and any(e != o and e.endswith(" " + o) for o in ranked))]
    keys = ranked[:4]
    keys += [w for w in r["terms"] if len(w) > 3 and w.lower() not in outlets and not any(w.lower() in k.lower() for k in keys)][:6 - len(keys)]
    return keys[:6] or [w for w in re.findall(r"[A-Za-z][\w'-]{4,}", r["headline"]) if w.lower() not in STOP][:4]


TRACE_MAX_WINDOWS = 4   # GDELT windows one run searches; a wide frame is covered over the next runs
TRACE_Q_MAX = 190       # GDELT refuses a search longer than about 200 characters


def trace_query(t):
    """The GDELT search for a trace, broad enough to find its reports, which trace_hit then sorts by the words:
    any one word, as (a OR b OR c); two or more, the first word (the story's main name) with any of the rest.
    A word with a space, hyphen or other mark is quoted, so "Xi-Trump-Putin" is never read as Xi without Trump;
    words under three letters, which GDELT turns away, are left to the sorting."""
    q = lambda w: f'"{w}"' if re.search(r"[^\w]", w) else w
    ws = [w.strip() for w in t["words"] if len(w.strip().replace('"', "")) >= 3]
    if not ws:
        ws = [w.strip() for w in t["words"] if w.strip()][:1]
    any_of = lambda xs: q(xs[0]) if len(xs) == 1 else "(" + " OR ".join(q(w) for w in xs) + ")"
    tail = " sourcelang:english"
    if t.get("need", 1) <= 1 or len(ws) == 1:
        rest, make = list(ws), lambda xs: any_of(xs) + tail
    else:
        rest, make = ws[1:], lambda xs: q(ws[0]) + " " + any_of(xs) + tail
    while len(make(rest)) > TRACE_Q_MAX and len(rest) > 1:
        rest.pop()
    return make(rest)


TRACE_SPANS_MAX = 40


def trace_when(v, end=False):
    """A date ("2024-05-10") or a date and time ("2024-05-10T14:30") as the reader wrote it, checked, and its timestamp:
    a date alone runs from its first minute, or to its last when it ends a span."""
    v = str(v or "").strip().replace(" ", "T")[:16]
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(v, fmt).replace(tzinfo=TZ)
            return v, dt.timestamp() + (86399 if end and fmt == "%Y-%m-%d" else 0)
        except ValueError:
            continue
    raise ValueError("A date needs a form like 2024-05-10, or 2024-05-10T14:30 with a time.")


def trace_frame_clean(b, cur=None):
    """A trace's time frame: any number of days back from when it starts, onward; since a date (and time), onward;
    a range between two dates or times, after which it ends; or scattered spans, each a date or a range."""
    b = b if isinstance(b, dict) else {}
    cur = cur or {"mode": "preset", "days": 7}
    mode = b.get("mode", cur.get("mode"))
    if mode == "preset":
        days = as_int(b.get("days", cur.get("days")), 0)
        if not 1 <= days <= 3650:
            raise ValueError("Days back: from 1 to 3650.")
        return {"mode": "preset", "days": days}
    if mode == "since":
        v, ts = trace_when(b.get("from", cur.get("from")))
        if ts > time.time():
            raise ValueError("The start is after now.")
        return {"mode": "since", "from": v}
    if mode == "custom":
        (f, lo), (t_, hi) = trace_when(b.get("from", cur.get("from"))), trace_when(b.get("to", cur.get("to")), True)
        if lo > hi:
            raise ValueError("The range ends before it starts.")
        return {"mode": "custom", "from": f, "to": t_}
    if mode == "spans":
        out = []
        for x in (b.get("spans") if isinstance(b.get("spans"), list) else [])[:TRACE_SPANS_MAX]:
            x = x if isinstance(x, dict) else {"from": x, "to": x}
            (f, lo), (t_, hi) = trace_when(x.get("from")), trace_when(x.get("to") or x.get("from"), True)
            if lo > hi:
                raise ValueError(f"The span {f} ends before it starts.")
            out.append({"from": f, "to": t_})
        if not out:
            raise ValueError("Add at least one date or range.")
        return {"mode": "spans", "spans": sorted(out, key=lambda x: trace_when(x["from"])[1])}
    return {"mode": "preset", "days": 7}


def trace_spans(t, now=None):
    """[(from, to)] the trace looks in: its frame, as one span or its scattered spans, and any baseline run again."""
    f, created, now = trace_frame(t), t.get("created") or time.time(), now or time.time()
    if f["mode"] == "custom":
        out = [(trace_when(f["from"])[1], trace_when(f["to"], True)[1])]
    elif f["mode"] == "spans":
        out = [(trace_when(x["from"])[1], trace_when(x["to"], True)[1]) for x in f["spans"]]
    elif f["mode"] == "since":
        out = [(trace_when(f["from"])[1], float("inf"))]
    else:
        out = [(created - f["days"] * 86400, float("inf"))]
    for x in t.get("baseline") or []:
        out.append((x[0], x[1]))
    return out


def trace_in(t, ts, now=None):
    return any(a <= ts <= z for a, z in trace_spans(t, now))


def trace_frame(t):
    """The trace's frame; one started before frames keeps its lookback days."""
    return t.get("frame") or {"mode": "preset", "days": t.get("lookback") or 7}


def trace_range(t, now=None):
    """The frame as (from, to) timestamps, its spans and any baseline run again together; to is endless unless it ends."""
    sp = trace_spans(t, now)
    return min(a for a, _ in sp), max(z for _, z in sp)


def trace_frame_label(t):
    f = trace_frame(t)
    if f["mode"] == "custom":
        return f"{f['from'].replace('T', ' ')} to {f['to'].replace('T', ' ')}"
    if f["mode"] == "spans":
        sp = [x["from"].replace("T", " ") + ("" if x["to"] == x["from"] else " to " + x["to"].replace("T", " ")) for x in f["spans"]]
        return f"{len(sp)} span{'s' if len(sp) != 1 else ''}: " + "; ".join(sp[:6]) + (f" and {len(sp) - 6} more" if len(sp) > 6 else "")
    lo = trace_spans(dict(t, baseline=[]))[0][0]
    return ("From " + datetime.fromtimestamp(lo, TZ).strftime("%Y-%m-%d")
            + (f" ({f['days']} day{'s' if f['days'] != 1 else ''} back)" if f["mode"] == "preset" else "") + ", onward")


def trace_plan(t, now=None):
    """The GDELT searches a run takes: the parts of the frame not searched yet, from 2017 on, in windows,
    oldest first so the first report turns up early, always with the newest (the time since the last run).
    A window over two days is searched from both ends, as GDELT gives at most 250 a search."""
    from piquet.profiles import GDELT_START, entity_windows, spans_gaps  # imported when called: defined later
    now = now or time.time()
    w = sorted({tuple(x) for a, z in trace_spans(t, now) if min(z, now) > max(a, GDELT_START)
                for x in entity_windows(spans_gaps(max(a, GDELT_START), min(z, now), t.get("covered") or []))})
    w = w[:TRACE_MAX_WINDOWS - 1] + w[-1:] if len(w) > TRACE_MAX_WINDOWS else w
    return [(a, z, ("dateasc", "datedesc") if z - a > 2 * 86400 else ("datedesc",)) for a, z in w]


def trace_suggest(eid):
    """What the start-a-trace dialog fills in for an event: its title, search words and how far back
    its earliest report goes."""
    r = PICTURE.get("index", {}).get(eid)
    if not r:
        return None
    age = (time.time() - min(m["published"] for m in r["members"])) / 86400
    keys = trace_keys(r)
    return {"event": eid, "title": r["headline"], "words": keys, "need": 2 if any(k[:1].isupper() for k in keys) else min(3, len(keys)),
            "level": r["level"], "n_sources": r["n_sources"],
            "n_reports": r["n_reports"], "first_seen": r["first_seen"],
            "frame": {"mode": "preset", "days": next(d for d in TRACE_LOOKBACK if d >= age + 2)} if age + 2 <= TRACE_LOOKBACK[-1]
            else {"mode": "since", "from": datetime.fromtimestamp(time.time() - (age + 2) * 86400, TZ).strftime("%Y-%m-%d")},
            "lookbacks": TRACE_LOOKBACK, "quiets": TRACE_QUIET}


def trace_test(words, need, eid=None):
    """How a trace's words would do against what is already stored: how many reports they catch, a
    sample of them, and how many of the event's own reports they keep. Downloads nothing."""
    t = {"words": [w for w in words if len(w.strip()) >= 2][:8], "need": max(1, need)}
    if not t["words"]:
        return {"n": 0, "sample": [], "seed": None}
    rxs = trace_words_rx(t)
    hits = []
    for r in PICTURE.get("clusters", []):
        for m in r["members"]:
            if trace_hit(t, m["title"] + " " + (m.get("lede") or ""), rxs):
                hits.append(m)
    hits.sort(key=lambda m: m["published"])
    ev = PICTURE.get("index", {}).get(eid or "")
    seed = None
    if ev:
        seed = [sum(1 for m in ev["members"] if trace_hit(t, m["title"] + " " + (m.get("lede") or ""), rxs)), len(ev["members"])]
    return {"n": len(hits), "outlets": len({m["source"] for m in hits}), "seed": seed,
            "sample": [{"source": m["source"], "title": m["title"], "published": m["published"]} for m in hits[:6]] +
                      [{"source": m["source"], "title": m["title"], "published": m["published"]} for m in hits[-4:] if len(hits) > 6]}


def trace_estimate(t, u=None):
    """Megabytes one run of a trace takes: its searches, the articles it reads and its share of re-reads."""
    n = sum(len(x[2]) for x in trace_plan(t)) if t.get("status", "active") == "active" else 0
    pic = PIC_LIGHT_MB if usage_cfg().get("pic_light") else PIC_MB
    return round((SEARCH_MB * max(2, n) + (ART_MB + pic) * t["per_run"]) * FRAMING + (reread_run_mb(t, u) if t.get("edits", True) else 0), 1)


# ---------------------------------------------------------------- change trace: re-reads and versions
# How often a traced article is re-read to catch edits: (until this age, every) from Piquet's first read
# of it, then, for the default, weekly until two weeks pass without a change. The reader picks in Settings.
REREAD = {
    "6h": ("Every 6 hours for a day, daily for a week, then weekly until 2 weeks pass with no change",
           ((86400, 6 * 3600), (7 * 86400, 86400)), 14),
    "1h": ("Hourly for a day, then daily for a week", ((86400, 3600), (7 * 86400, 86400)), 0),
    "4h": ("Every 4 hours for a day, then daily for a week", ((86400, 4 * 3600), (7 * 86400, 86400)), 0),
    "1d": ("Daily for a week", ((7 * 86400, 86400),), 0),
    "off": ("Off (Wayback only)", (), 0),
}
TRACE_REREAD_MAX = 100   # reports a trace re-reads: the first ones it read
REREAD_SLACK = 600       # the traces pull runs on its own clock, so a re-read up to 10 minutes early counts
REREAD_MB = 0.06         # a re-read article, as the roadmap measured: about 60 KB


def reread_gap(sched, age, quiet_for):
    """Seconds between re-reads for an article this old, quiet this long since its last change; None: done."""
    _, phases, weeks = REREAD.get(sched) or REREAD["6h"]
    for until, every in phases:
        if age < until:
            return every
    return 7 * 86400 if weeks and quiet_for < weeks * 86400 else None


def doc_first(doc):
    """When Piquet first read a report."""
    v = doc.get("versions") or []
    return (v[0].get("at") if v else None) or doc.get("read") or doc.get("found") or doc["published"]


def doc_changed(doc):
    """When a report last changed, or was first read if it never has."""
    return max([doc_first(doc)] + [v.get("at", 0) for v in (doc.get("versions") or [])[1:]])


def reread_due(doc, sched, now):
    gap = reread_gap(sched, now - doc_first(doc), now - doc_changed(doc))
    return bool(gap) and now - (doc.get("read") or 0) >= gap - REREAD_SLACK


_RRPLAN = {}


def reread_plan(sched):
    """Re-reads one article gets on a schedule when it never changes, and the days they span."""
    if sched not in _RRPLAN:
        last, n, end = 0, 0, 0
        for h in range(1, 61 * 24):
            now = h * 3600
            gap = reread_gap(sched, now, now)
            if gap is None:
                break
            if now - last >= gap - REREAD_SLACK:
                n, last, end = n + 1, now, now
        _RRPLAN[sched] = (n, end / 86400)
    return _RRPLAN[sched]


def reread_choices(u=None):
    """Each schedule with its re-reads and data an article and for 50, and the cost at the reader's price per GB."""
    u = u or usage_cfg()
    price = u.get("price_gb") or 0
    out = []
    for k, (label, _, _) in REREAD.items():
        n, days = reread_plan(k)
        mb = n * REREAD_MB
        out.append({"key": k, "label": label, "reads": n, "days": round(days, 1), "mb": round(mb, 1), "mb50": round(mb * 50),
                    "cost50": round(mb * 50 / 1000 * price, 2) if price else None})
    return out


def reread_run_mb(t, u=None):
    """A trace run's share of re-reads: the reports it keeps re-reading, spread over the runs of their schedule."""
    u = u or usage_cfg()
    sched = u.get("trace_reread", "6h")
    n, days = reread_plan(sched)
    if not n:
        return 0.0
    ev = (u.get("every") or {}).get("traces") or 60
    hours = 24 / max(1, len(pull_briefs(u))) if ev == "brief" else ev / 60
    docs = min(TRACE_REREAD_MAX, max(t.get("docs") or 0, t.get("per_run") or 12))
    return round(docs * n * REREAD_MB / max(1, days * 24) * hours * FRAMING, 1)


def tv_put(tid, url, at, v):
    """Keep one version of a report whole, compressed: its headline, text, the outlet's updated time and where it came from."""
    blob = zlib.compress(json.dumps({k: v.get(k) for k in ("title", "text", "updated", "src", "hash")}).encode())
    with db() as c:
        c.execute("INSERT OR REPLACE INTO trace_versions VALUES(?,?,?,?)", (tid, url, at, blob))


def tv_list(tid, url):
    """Every version kept whole for a report, oldest first."""
    out = []
    for at, blob in db().execute("SELECT at, data FROM trace_versions WHERE trace=? AND url=? ORDER BY at", (tid, url)):
        try:
            out.append(dict(json.loads(zlib.decompress(blob)), at=at))
        except (zlib.error, ValueError):
            continue
    return out


def tv_ensure_base(tid, doc):
    """A report read before versions were kept whole: keep the text Piquet holds, at the time it was read."""
    if doc.get("text") and not db().execute("SELECT 1 FROM trace_versions WHERE trace=? AND url=? LIMIT 1", (tid, doc["url"])).fetchone():
        vs = doc.get("versions") or []
        tv_put(tid, doc["url"], (vs[-1].get("at") if vs else None) or doc_first(doc),
               {"title": doc["title"], "text": doc["text"], "updated": doc.get("updated"), "src": "capture", "hash": doc.get("hash")})


def trace_from_url(url):
    """What the start-a-trace dialog fills in from one article: its headline, search words drawn from it, when it
    was published (the frame starts two days before), and the article itself as the trace's anchor. Reads the page once."""
    u = canon(str(url or "").strip())
    if not u.startswith("http") or private_target(host_of(u)):
        raise ValueError("Paste the article's full address, starting with http.")
    s = REG.for_host(host_of(u)) or {"name": base_domain(host_of(u)), "domains": [host_of(u)], "tier": 3}
    final, raw = fetch(u)
    a = extract(final, raw, s, "")
    if not a or not a.get("title"):
        raise ValueError("No article on that page.")
    body = " ".join([a["title"], a.get("lede") or "", (a.get("text") or "")[:4000]])
    r = {"headline": a["title"], "members": [{"title": a["title"], "lede": a.get("lede") or (a.get("text") or "")[:400], "published": a["published"], "source": s["name"], "url": canon(final)}],
         "entities": [e for e, _ in Counter(entities(body)).most_common(12)],
         "terms": [w for w, _ in Counter(w for w in tokens(body) if w not in STOP and len(w) > 3).most_common(8)]}
    keys = trace_keys(r)
    start = datetime.fromtimestamp(a["published"] - 2 * 86400, TZ).strftime("%Y-%m-%d")
    return {"url": canon(final), "title": a["title"], "source": s["name"], "published": a["published"], "words": keys,
            "need": 2 if any(k[:1].isupper() for k in keys) and len(keys) > 1 else 1, "frame": {"mode": "since", "from": start},
            "lookbacks": TRACE_LOOKBACK, "quiets": TRACE_QUIET}


def trace_rebase(tid, b):
    """Run a trace's baseline again over a frame the reader picks (days back, from and to, or scattered spans):
    those spans are searched again on the next runs, and reports found there join the trace."""
    from piquet.profiles import GDELT_START  # imported when called: defined later
    t = trace_get(tid)
    if not t:
        raise LookupError("No such trace")
    fr = trace_frame_clean(b.get("frame"), {"mode": "preset", "days": 7})
    sp = trace_spans({"created": time.time(), "frame": fr})
    now = time.time()
    sp = [(max(a, GDELT_START), min(z, now)) for a, z in sp if min(z, now) > max(a, GDELT_START)]
    if not sp:
        raise ValueError("Nothing to search there: the frame is before 2017 or in the future.")
    # Searched again: what was covered there is forgotten, and the spans join the trace's own.
    keep = []
    for a, z in t.get("covered") or []:
        rest = [(a, z)]
        for x, y in sp:
            rest = [seg for p, q in rest for seg in ((p, min(q, x)), (max(p, y), q)) if seg[1] > seg[0]]
        keep += [list(r_) for r_ in rest]
    t["covered"] = keep
    t["baseline"] = (t.get("baseline") or []) + [[a, z] for a, z in sp]
    t["baseline"] = t["baseline"][-TRACE_SPANS_MAX:]
    if t["status"] != "active":
        t.update(status="active", ended=0, end_reason="")
    trace_put(t)
    record("trace", t["title"][:60], "info", f"Baseline to be searched again: {len(sp)} span{'s' if len(sp) != 1 else ''}")
    return {"windows": len(trace_plan(t)), "spans": len(sp)}


def trace_start(b):
    """Start a trace from an event, from one article, or from the reader's own words."""
    words = [clean(w)[:60] for w in (b.get("words") or []) if len(clean(str(w))) >= 2][:8]
    if not words:
        raise ValueError("A trace needs at least one search word.")
    if sum(1 for t in traces_list() if t["status"] == "active") >= TRACE_MAX_ACTIVE:
        raise ValueError(f"{TRACE_MAX_ACTIVE} traces are running already. End one first, to spare the machine and your line.")
    r = PICTURE.get("index", {}).get(b.get("event") or "")
    t = {"id": "t" + secrets.token_hex(5), "created": time.time(), "status": "active",
         "title": clean(str(b.get("title") or (r["headline"] if r else ", ".join(words))))[:160],
         "words": words, "need": max(1, min(len(words), as_int(b.get("need"), min(2, len(words))))),
         "frame": trace_frame_clean(b.get("frame") or ({"mode": "preset", "days": b["lookback"]} if b.get("lookback") in TRACE_LOOKBACK else None)),
         "covered": [], "quiet": b.get("quiet") if b.get("quiet") in TRACE_QUIET else 3,
         "per_run": max(3, min(40, as_int(b.get("per_run"), 12))), "edits": bool(b.get("edits", True)),
         "event": r["id"] if r else None, "seed": ([m["url"] for m in r["members"]] if r else []) + ([canon(b["url"])] if str(b.get("url") or "").startswith("http") else []),
         "anchor": canon(b["url"]) if str(b.get("url") or "").startswith("http") else "",
         "runs": 0, "last_run": 0, "last_new": time.time(), "ended": 0, "end_reason": "", "notes": clean(str(b.get("notes") or ""))[:500]}
    trace_put(t)
    record("trace", t["title"][:60], "info", f"Trace started: {t['title']}")
    return t


def trace_words_rx(t):
    return [compile_terms([w]) for w in t["words"]]


def trace_hit(t, text, rxs=None):
    """A report belongs to the story when it names enough of the trace's words."""
    rxs = rxs or trace_words_rx(t)
    return sum(1 for rx in rxs if rx.search(text)) >= t["need"]


def outlet_names():
    """Every outlet name a story might cite, longest first, mapped to the name Piquet files it under."""
    if not REG.by_name:
        REG.load()
    out = dict(CITE_ALIASES)
    for n in REG.by_name:
        if len(n) >= 4 and "." not in n:
            out.setdefault(n, n)
    return out


_CITE = {"rx": None, "n": 0}


def cite_rx():
    names = outlet_names()
    if _CITE["n"] != len(names):
        alt = "|".join(re.escape(x) for x in sorted(names, key=len, reverse=True))
        _CITE.update(rx=re.compile(r"\b" + CITE_VERBS + r"\s+(?:the\s+)?(" + alt + r")\b|\b(" + alt + r")\s+(?:first\s+)?"
                                   r"(?:reported|said|reports|confirmed|learned|revealed|broke the news)\b"), n=len(names), names=names)
    return _CITE["rx"], _CITE["names"]


def citations(text, own, links=()):
    """Outlets a report credits: named in the text ('according to Reuters', 'told the AP', a wire tag
    such as (AP)), or linked to from it. Its own name is left out."""
    rx, names = cite_rx()
    out = {}
    for m in rx.finditer(text or ""):
        name = names.get(m.group(1) or m.group(2))
        if name and name != own:
            s = max(0, m.start() - 80)
            out.setdefault(name, {"outlet": name, "how": "named", "quote": clean(text[s:m.end() + 60])[:220]})
    w = WIRE_TAG.search((text or "")[:400])
    if w:
        name = names.get(w.group(1), w.group(1))
        if name != own:
            out.setdefault(name, {"outlet": name, "how": "wire copy", "quote": clean(text[:160])})
    for href in links:
        h = host_of(href)
        s = REG.for_host(h) if h else None
        if s and s["name"] != own and s["name"] not in out and "/" in urlparse(href).path.strip("/"):
            out[s["name"]] = {"outlet": s["name"], "how": "linked", "url": href}
    return list(out.values())[:15]


# A page's navigation read as article text: menus, breadcrumbs, share and next-story links, sign-up boxes. A "sentence"
# that is one of these is dropped, and so is a breadcrumb trail.
NAV_SENT = re.compile(r"^\W*(?:skip to (?:main )?content|jump to|back to top|(?:previous|next|prev|older|newer) (?:article|story|post|page|item)s?\b|"
                      r"read (?:more|next|also)\b|related(?: (?:articles?|stories|posts|news|coverage|topics))?\s*:?$|more (?:stories|from)\b|"
                      r"(?:share|tweet|email|print)(?: this(?: article| story)?| on \w+)?\s*$|share (?:this|on)\b|follow us\b|subscribe\b|sign (?:up|in)\b|"
                      r"log ?in\s*$|newsletters?\s*:?$|advertisement\s*$|sponsored(?: content)?\s*:?$|all rights reserved|copyright (?:©|\(c\)|\d{4})|©|click here\b|tags?\s*:|"
                      r"filed under\b|you may also like|recommended(?: for you)?\s*$|most (?:read|popular)\b|trending(?: now| stories)?\s*:?$|home\s*[»›>/|])", re.I)
NAV_SEP = re.compile(r"\s*[»›>|•·]\s*")


def nav_strip(text):
    """An article's text without the page's navigation around it (see NAV_SENT): the story itself, whole."""
    out = []
    for snt in SENT.split(text or ""):
        t = snt.strip()
        if not t:
            continue
        if len(NAV_SEP.findall(t)) >= 3:                           # a breadcrumb or menu: "Home » World » Europe » ..."
            t = NAV_SEP.split(t)[-1].strip()                        # what follows its last step may be the story's first sentence
            if len(t) < 40:
                continue
        if NAV_SENT.search(t) and len(t) < 160:
            continue
        if t:
            out.append(t)
    return " ".join(out)


def trace_text(a):
    return nav_strip(clean(" ".join(x for x in (a.get("body"), a.get("lede"), a.get("descr")) if x)))


# Generic-use country domains: a .co, .io or .tv address says nothing of where the outlet is.
TLD_GENERIC = {"co", "io", "tv", "me", "fm", "ai", "ly", "cc", "ws", "to", "gg", "nu", "la"}


def trace_country(d):
    """Where an outlet is: Piquet's source list first, then a country domain (.de, .co.uk), then the country a report
    found in the picture was kept with. GDELT's guess is never used, since it puts some outlets in the wrong country (a
    U.S. space news site in Iraq). "" when not known."""
    h = host_of(d.get("url") or "")
    s = REG.for_host(h) if h else None
    cc = (s or {}).get("country") or ""
    if not cc and h:
        tld = h.rsplit(".", 1)[-1].lower()
        cc = guess_cc(h) if tld not in TLD_GENERIC else ""
    if not cc and d.get("via") != "gdelt":
        cc = d.get("country") or ""
    return CC_NAME.get(cc.upper(), cc if len(cc) != 2 else "")


TRACE_COMMEM = re.compile(r"\b(?:anniversary|commemorat\w*|memorial (?:service|day|ceremony)|marks? \d+ years|\d+ years (?:since|after|ago)|"
                          r"birthday of|tribute to|remember(?:s|ed|ing)? the|in memory of)\b", re.I)


def trace_subject(t, docs):
    """V2: the reports that are about the story. The story's core names are those its seed reports carry and others
    repeat, or, with no seed read, the names three in ten of its reports carry (two reports at least). A report stays
    when it names two of them (or the one, when there is one) and the trace's words; a commemoration stays only when
    the story is one. A seed report, or one with no text to judge, always stays. Returns (kept, out), out each with why."""
    txt = {d["url"]: ((d.get("title") or "") + " " + trace_text(d)[:2000]).strip() for d in docs}
    judged = [d for d in docs if txt[d["url"]]]
    if len(judged) < 5:
        return list(docs), []
    seed = set(t.get("seed") or [])
    outl = {(d.get("source") or "").lower() for d in docs}
    has = {d["url"]: {n for n in set(entities(txt[d["url"]])) if len(n) > 2 and n not in HOT_STOP and n.lower() not in outl} for d in judged}
    df = Counter(n for d in judged for n in has[d["url"]])
    seeds = [d for d in judged if d["url"] in seed]
    if seeds:
        core = [n for n, _ in Counter(n for d in seeds for n in has[d["url"]] if df[n] >= 2).most_common(6)]
    else:
        need = max(2, math.ceil(.3 * len(judged)))
        core = [n for n, k in df.most_common(6) if k >= need]
    want = min(2, len(core))
    rxs = trace_words_rx(t) if t.get("words") else []
    words_need = min(t.get("need", 1), len(rxs))
    commem = sum(1 for d in judged if TRACE_COMMEM.search(txt[d["url"]])) * 2 > len(judged)
    kept, out = [], []
    for d in docs:
        x = txt[d["url"]]
        if d["url"] in seed or not x:
            kept.append(d)
            continue
        named = [n for n in core if n in x]
        if want and len(named) < want:
            out.append(dict(d, why=f"names {'none' if not named else 'only one'} of the story's main names ({', '.join(core[:4])})"))
        elif rxs and sum(1 for rx in rxs if rx.search(x)) < words_need:
            out.append(dict(d, why="lacks the trace's words"))
        elif not commem and TRACE_COMMEM.search(d.get("title") or ""):
            out.append(dict(d, why="a commemoration, not the story's event"))
        else:
            kept.append(d)
    return kept, out


TRACE_GAP_DAYS = 14   # reports this far from the rest, few of them, stand outside the story's burst


def trace_burst(t, docs):
    """The reports that belong to the story, and those that stand outside it: published outside the trace's time frame
    (an old article a search turned up, dated by its own page), or a few reports more than TRACE_GAP_DAYS from all the
    rest. A seed report always stays. Returns (kept, outliers), outliers each with why."""
    seed = set(t.get("seed") or [])
    kept, out = [], []
    for d in docs:
        if d["url"] not in seed and d.get("published") and not trace_in(t, d["published"]):
            out.append(dict(d, why=f"published {datetime.fromtimestamp(d['published'], TZ):%-d %b %Y}, outside the trace's time frame"))
        else:
            kept.append(d)
    kept, off = trace_subject(t, kept)
    out += off
    kept.sort(key=lambda d: d["published"])
    if len(kept) >= 5:
        groups, cur = [], [kept[0]]
        for a, b in zip(kept, kept[1:]):
            if b["published"] - a["published"] > TRACE_GAP_DAYS * 86400:
                groups.append(cur)
                cur = []
            cur.append(b)
        groups.append(cur)
        if len(groups) > 1:
            few = max(2, len(kept) // 20)
            main = max(range(len(groups)), key=lambda i: (len(groups[i]), i))
            mt0, mt1 = groups[main][0]["published"], groups[main][-1]["published"]
            keep2 = []
            for i, g in enumerate(groups):
                if i != main and len(g) <= few and not any(d["url"] in seed for d in g):
                    for d in g:
                        gap = (mt0 - d["published"]) if d["published"] < mt0 else (d["published"] - mt1)
                        out.append(dict(d, why=f"{gap / 86400:.0f} days {'before' if d['published'] < mt0 else 'after'} the rest of the reports"))
                else:
                    keep2 += g
            kept = keep2
    return kept, sorted(out, key=lambda d: d.get("published") or 0)


# A traced report's picture: its share image, the photo credit the page gives, and fingerprints to match the same
# picture across reports: the file's own hash, a 64-bit average hash (with Pillow, when it is installed) that
# survives resizing and re-encoding, and the picture's name in its address (wire photo numbers among it).
PHOTO_CREDIT_RX = re.compile(r"\((?:AP Photo|AP|Reuters|AFP|EPA|Getty Images|Bloomberg|Xinhua|Anadolu)[^()<>]{0,60}\)"
                             r"|(?:Photo(?:graph)?|Image|Credit|Picture)\s*(?:by|:)\s*([A-Z][\w.&'/ -]{2,60}?)(?=[<\n\"|,.;)]|$)", re.M)
IMG_ID_RX = re.compile(r"[0-9a-f]{12,}|\d{6,}", re.I)


def photo_credit(raw):
    """The first photo credit a page carries, as it wrote it, or ""."""
    m = PHOTO_CREDIT_RX.search(raw[:400_000] if isinstance(raw, str) else "")
    return clean(m.group(0))[:90] if m else ""


def img_key(u):
    """A picture's name from its address, without sizes, crops and versions: two outlets carrying the same wire
    photo usually keep its number or file name."""
    path = re.sub(r"[?#].*", "", str(u or "").lower())
    base = path.rsplit("/", 1)[-1]
    base = re.sub(r"\.(jpe?g|png|webp|gif|avif)$", "", base)
    base = re.sub(r"(?:[-_@](?:\d{2,4}x\d{0,4}|w\d{2,4}|h\d{2,4}|\d{2,4}w|\d+x|scaled|thumb|large|medium|small|crop\w*|resize\w*|v\d+))+$", "", base)
    ids = IMG_ID_RX.findall(path)
    return (max(ids, key=len) if ids else base)[:60]


def img_ahash(raw):
    """A 64-bit average hash of a picture, or None without Pillow or for a file it cannot open."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw)).convert("L").resize((8, 8))
        px = list(im.getdata())
        avg = sum(px) / 64
        return sum(1 << i for i, p in enumerate(px) if p > avg)
    except Exception:
        return None


def trace_picture(page_url, img_url):
    """{url, key, sha, ah} of a report's picture, read once (it is kept for the page and the PDF too)."""
    if not img_url:
        return {}
    out = {"url": img_url, "key": img_key(img_url)}
    try:
        d = image_data(img_url)
    except Exception:
        d = ""
    if d:
        raw = base64.b64decode(d.split(",", 1)[1])
        out["sha"] = hashlib.sha1(raw).hexdigest()[:16]
        ah = img_ahash(raw)
        if ah is not None:
            out["ah"] = format(ah, "016x")
    return out


def trace_pictures(docs):
    """The pictures across a trace's reports: groups of the same picture (same file, same name, or an average hash
    within 6 bits), each with the first report that carried it; and for each report that credits another outlet,
    whether it uses that outlet's picture or a different one. Returns ({n: {...}}, [groups])."""
    pics = {d["n"]: d.get("pic") or {} for d in docs if (d.get("pic") or {}).get("url")}
    parent = {n: n for n in pics}

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    ns = sorted(pics)
    for i, a in enumerate(ns):
        for b in ns[i + 1:]:
            pa, pb = pics[a], pics[b]
            same = (pa.get("sha") and pa.get("sha") == pb.get("sha")) or (len(pa.get("key") or "") >= 8 and pa.get("key") == pb.get("key"))
            if not same and pa.get("ah") and pb.get("ah"):
                same = bin(int(pa["ah"], 16) ^ int(pb["ah"], 16)).count("1") <= 6
            if same:
                parent[root(b)] = root(a)
    by_n = {d["n"]: d for d in docs}
    groups = defaultdict(list)
    for n in ns:
        groups[root(n)].append(n)
    out, glist = {}, []
    for g, members in groups.items():
        members.sort(key=lambda n: by_n[n]["published"])
        first = by_n[members[0]]
        glist.append({"first": first["n"], "source": first["source"], "url": pics[first["n"]]["url"], "n": len(members), "docs": members,
                      "outlets": list(dict.fromkeys(by_n[n]["source"] for n in members))})
        for n in members:
            out[n] = {"group": members[0], "first": first["n"], "first_source": first["source"], "shared": len(members) > 1,
                      "own": n == first["n"], "credit": (by_n[n].get("pic") or {}).get("credit", "")}
    # A report that credits an outlet: the same picture as that outlet's first report, or a different one.
    first_by = {}
    for d in sorted(docs, key=lambda d: d["published"]):
        first_by.setdefault(d["source"], d["n"])
    for d in docs:
        notes = []
        for c in d.get("cites") or []:
            o = c["outlet"] if isinstance(c, dict) else c
            j = first_by.get(o)
            if j is None or j == d["n"] or j not in out or d["n"] not in out:
                continue
            notes.append({"outlet": o, "same": out[j]["group"] == out[d["n"]]["group"]})
        if notes and d["n"] in out:
            out[d["n"]]["cited"] = notes
    glist.sort(key=lambda g: (-g["n"], by_n[g["first"]]["published"]))
    return out, glist


def trace_fetch(doc):
    """Read a report's page: its full text, dateline, citations and the version kept for comparing edits."""
    s = REG.for_host(host_of(doc["url"])) or {"name": doc["source"], "domains": [host_of(doc["url"])], "tier": 3}
    final, raw = fetch(doc["url"])
    if is_challenge(raw):
        raise ValueError("bot check page")
    a = extract(doc["url"], raw, s, doc["title"])
    if not a:
        raise ValueError("no article on the page")
    text = trace_text(a)
    m = DATELINE.match(text)
    pic = trace_picture(doc["url"], a.get("image") or "")
    if pic:
        pic["credit"] = photo_credit(raw)
    return {"title": a["title"], "text": text[:20000], "dateline": m.group(1).strip().title() if m else "",
            "published": a["published"] if a["est"] < 2 else doc["published"], "cites": citations(text, doc["source"], [h for h, _ in a.get("links") or []]),
            "figures": figures(text[:6000]), "hash": hashlib.sha1(text.encode()).hexdigest()[:16], "updated": a.get("updated"), "pic": pic}


def text_changes(old, new):
    """What an edit changed, sentence by sentence: what was taken out and what was put in."""
    a, b = SENT.split(old or ""), SENT.split(new or "")
    gone, added = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            gone += a[i1:i2]
        if op in ("insert", "replace"):
            added += b[j1:j2]
    return {"removed": [x[:400] for x in gone[:12]], "added": [x[:400] for x in added[:12]]}


def trace_cycle(only=None):
    """One run of every active trace (or one): gather its reports from the picture and GDELT, read the
    new ones, re-read those due to catch edits, and end it once the story has gone quiet. A trace that
    ended on its own keeps re-reading its reports until their schedule is done; one you ended does not."""
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM traces")]
    total = 0
    for t in rows:
        if only and t["id"] != only:
            continue
        if t["status"] != "active":
            if t["status"] == "ended" and t.get("end_reason") != "Ended by you" and t.get("edits", True):
                try:
                    trace_reread_only(t)
                except DataCapReached:
                    raise
                except Exception as e:
                    record("trace", t["title"][:60], "fail", f"Trace re-read failed: {e}", traceback.format_exc())
            continue
        try:
            total += trace_run(t)
        except DataCapReached:
            raise
        except Exception as e:
            record("trace", t["title"][:60], "fail", f"Trace run failed: {e}", traceback.format_exc())
            # Kept on the trace, so its page says why it has no reports rather than "Last run never".
            try:
                cur = trace_get(t["id"])
                if cur:
                    trace_put(dict(cur, fail=str(e)[:200], fail_at=time.time()))
            except Exception as e2:
                log(f"trace fail note: {e2}")
    return total


def trace_waiting(t):
    """Why an active trace has not searched yet, and when it will: {"why": words, "at": time or None}, or None
    once it has run. Its first search starts at once only from a device allowed to pull, under the caps,
    with no other pull holding on; otherwise it waits for the next scheduled trace run."""
    if t.get("status") != "active" or t.get("last_run"):
        return None
    from piquet.scheduler import pulls_paused, paused_pulls  # imported when called: defined later
    if t.get("fail"):
        return {"why": f"The last search failed: {t['fail']}. It tries again on the next run.", "at": None}
    if standby():
        return {"why": f"{APP} is stopped. It searches once you resume it on the System page.", "at": None}
    if pulls_paused():
        return {"why": "Pulls are paused. It searches once you resume them on the System page.", "at": None}
    if "traces" in paused_pulls():
        return {"why": "Trace runs are paused on the System page.", "at": None}
    why = budget_blocks(manual=False)
    if why:
        return {"why": why, "at": None}
    busy = STATE.get("busy") or ""
    if busy == "traces":
        return {"why": "Searching now.", "at": None}
    ev = sched_every("traces")
    if not ev:
        return {"why": "Trace runs are set to by hand only (Settings, Data use). Press Run baseline again to search now.", "at": None}
    if ev == "brief":
        return {"why": "First search in the hour before the next brief.", "at": None}
    at = max(time.time(), (kv_get("task:traces", 0) or 0) + ev)
    return {"why": (f"Waiting for {busy} to finish; then " if busy else "") + "first search on the next scheduled trace run.", "at": at}


def trace_run(t):
    from piquet.profiles import GDELT_START, spans_merge  # imported when called: defined later
    now, rxs = time.time(), trace_words_rx(t)
    have = {d["url"]: d for d in trace_docs(t["id"])}
    new = {}
    if "covered" not in t:  # started before frames: its look back was searched once the first run got through
        t["covered"] = [[t["created"] - trace_frame(t)["days"] * 86400, t.get("last_run") or t["created"]]] if t.get("searched") else []
    lo, hi = trace_range(t, now)

    def add(url, source, title, ts, tier, country="", via="picture", lede=""):
        u = canon(url)
        if not u.startswith("http") or u in have or u in new or blocked(host_of(u)) or not (u in (t.get("seed") or []) or trace_in(t, ts, now)):
            return
        new[u] = {"url": u, "source": source, "title": title, "published": ts, "tier": tier, "country": country,
                  "via": via, "lede": lede[:600], "found": now, "text": "", "versions": [], "cites": []}
    # The picture: the seed event's reports and any report naming the story's words.
    seed = set(t.get("seed") or [])
    for r in PICTURE.get("clusters", []):
        mem = r["members"]
        if seed & {m["url"] for m in mem} or trace_hit(t, r["headline"], rxs):
            for m in mem:
                if m["url"] in seed or trace_hit(t, m["title"] + " " + (m.get("lede") or ""), rxs):
                    add(m["url"], m["source"], m["title"], m["published"], m.get("tier", 3),
                        (REG.meta(m["source"]).get("country") or ""), "picture", m.get("lede") or "")
    # GDELT over the parts of the frame not searched yet: the first run reaches back to find the first report,
    # later runs cover the time since the last one, and a frame widened back fills in what it added.
    q = trace_query(t)
    # While GDELT has asked for a pause, this run keeps to the picture rather than queue more searches.
    wanted = trace_plan(t, now)
    plan = [] if gdelt_cooling() > 60 else wanted
    if gdelt_cooling() > 60:
        log(f"trace '{t['title'][:40]}': GDELT is cooling down, searching again next run")
    f = lambda x: datetime.fromtimestamp(x, timezone.utc).strftime("%Y%m%d%H%M%S")
    done = []
    for a, z, sorts in plan:
        # GDELT lists an article a little after it is seen, so the newest window starts two hours early.
        a0 = max(lo, a - 7200) if z >= now - 60 else a
        ok = False
        for sort in sorts:
            found = gdoc_get(f"{GDOC}?query={quote(q)}&mode=artlist&format=json&sort={sort}&maxrecords=250"
                             f"&startdatetime={f(max(a0, GDELT_START))}&enddatetime={f(z)}", tries=2)
            ok = ok or found is not None
            for g in found or []:
                title = clean(g.get("title", ""))
                if not trace_hit(t, title, rxs):
                    continue
                try:
                    ts = datetime.strptime(g.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
                except ValueError:
                    continue
                h = host_of(g.get("url", ""))
                s = REG.for_host(h)
                add(g.get("url", ""), s["name"] if s else base_domain(h), title, ts, s.get("tier", 1) if s else 3,
                    (s or {}).get("country") or g.get("sourcecountry") or "", "gdelt")
        if ok:
            done.append([a, z])
    if done:
        t["covered"], t["searched"] = spans_merge(t["covered"] + done), True
    # GDELT refused some of what this run meant to search (a 429 or a cooldown): the page says so, and the
    # next run searches it again, so a trace that was turned away never reads as one that found nothing.
    t["gdelt_held"] = now if len(done) < len(wanted) else 0
    # Read the new ones, oldest first: the first reports matter most for finding the origin.
    todo = sorted(new.values(), key=lambda d: d["published"])
    read, room = 0, max(0, TRACE_MAX_READ - sum(1 for d in have.values() if d.get("text")))
    for doc in todo:
        if read < min(t["per_run"], room):
            read += 1
            try:
                doc.update(trace_fetch(doc))
                doc["versions"] = [{"at": now, "hash": doc["hash"], "title": doc["title"], "updated": doc.get("updated")}]
                doc["read"] = now
                tv_put(t["id"], doc["url"], now, dict(doc, src="capture"))
            except DataCapReached:
                raise
            except Exception as e:
                doc["error"] = str(e)[:120]
    # Re-read the reports due on the reader's schedule, to catch edits.
    edits = 0
    if t["edits"] and t["runs"] and not host_strain():
        edits = trace_reread(t, have, new, now)
    fresh = [d for u, d in new.items() if u not in have][:max(0, TRACE_MAX_DOCS - len(have))]
    with db() as c:
        for doc in fresh + [d for u, d in new.items() if u in have]:
            trace_doc_put(c, t["id"], doc)
    added = len(fresh)
    t.update(runs=t["runs"] + 1, last_run=now, docs=len(have) + added)
    t.pop("fail", None); t.pop("fail_at", None)
    if added:
        t["last_new"] = now
    if now > hi and not trace_plan(t, now):
        t.update(status="ended", ended=now, end_reason="Its time frame is over")
        record("trace", t["title"][:60], "info", f"Trace ended on its own: {t['end_reason']}")
    elif t["quiet"] and now - t["last_new"] > t["quiet"] * 86400:
        t.update(status="ended", ended=now, end_reason=f"No new report for {t['quiet']} day{'s' if t['quiet'] != 1 else ''}")
        record("trace", t["title"][:60], "info", f"Trace ended on its own: {t['end_reason']}")
    trace_put(t)
    log(f"trace '{t['title'][:50]}': {added} new reports, {read} read, {edits} edited")
    return added


def trace_reread(t, have, new, now, sched=None):
    """Re-read the reports due on the schedule, the first TRACE_REREAD_MAX read; keep each change whole.
    The reports re-read go into new, to be saved. Returns how many changed."""
    sched = sched or usage_cfg().get("trace_reread", "6h")
    if sched == "off":
        return 0
    keep = sorted((d for d in have.values() if d.get("text")), key=doc_first)[:TRACE_REREAD_MAX]
    due = sorted((d for d in keep if reread_due(d, sched, now)), key=lambda d: d.get("read") or 0)
    edits = 0
    for doc in due:
        if PULL.get("stop"):
            break
        try:
            got = trace_fetch(doc)
        except DataCapReached:
            raise
        except Exception as e:
            # A page that fails waits for its next turn rather than being tried every run.
            doc.update(read=now, reread_error=str(e)[:120])
            new[doc["url"]] = doc
            continue
        doc["read"], doc["reads"] = now, doc.get("reads", 0) + 1
        doc.pop("reread_error", None)
        if got["hash"] != doc.get("hash"):
            ch = text_changes(doc["text"], got["text"])
            if ch["removed"] or ch["added"] or got["title"] != doc["title"]:
                tv_ensure_base(t["id"], doc)
                doc["versions"].append({"at": now, "hash": got["hash"], "title": got["title"], "updated": got.get("updated"), **ch,
                                        "was_title": doc["title"] if got["title"] != doc["title"] else ""})
                tv_put(t["id"], doc["url"], now, dict(got, src="capture"))
                edits += 1
            doc.update(text=got["text"], hash=got["hash"], title=got["title"], cites=got["cites"], figures=got["figures"],
                       updated=got.get("updated") or doc.get("updated"))
        # A picture swapped on a later read is noted; one never caught before is kept now.
        if got.get("pic") and (got["pic"].get("sha") or got["pic"].get("url")) != ((doc.get("pic") or {}).get("sha") or (doc.get("pic") or {}).get("url")):
            if doc.get("pic"):
                doc.setdefault("pic_was", []).append(dict(doc["pic"], until=now))
            doc["pic"] = got["pic"]
        new[doc["url"]] = doc
    return edits


def trace_reread_only(t):
    """Re-reads alone, for a trace that ended on its own while its reports are still on their schedule."""
    now = time.time()
    have = {d["url"]: d for d in trace_docs(t["id"])}
    sched = usage_cfg().get("trace_reread", "6h")
    if sched == "off" or host_strain() or not any(reread_due(d, sched, now) for d in have.values() if d.get("text")):
        return 0
    new = {}
    edits = trace_reread(t, have, new, now, sched)
    with db() as c:
        for doc in new.values():
            trace_doc_put(c, t["id"], doc)
    if new:
        log(f"trace '{t['title'][:50]}' (ended): {len(new)} re-read, {edits} edited")
    return edits


# ---------------------------------------------------------------- change trace: the Wayback Machine
# Earlier versions of a report, from before Piquet first read it, come from the Internet Archive's
# Wayback Machine, which is free. Only when the reader opens that report's changes, and approves.
WAYBACK_MAX = 6
CDX_MB = 0.02 + REQ_MB
WB_MB = 0.12 + REQ_MB   # an archived article page, the outlet's page as it was, without the archive's toolbar
_WB = {}                # (trace, url) -> running since


def wayback_mb(n=WAYBACK_MAX):
    return round((CDX_MB + n * WB_MB) * FRAMING, 2)


def wayback_pick(snaps, n=WAYBACK_MAX):
    """Up to n snapshots spread over the span, the first and the last always among them."""
    if len(snaps) <= n:
        return snaps
    idx = sorted({round(i * (len(snaps) - 1) / (n - 1)) for i in range(n)})
    return [snaps[i] for i in idx]


def trace_wayback(tid, url):
    """Look a report up in the Wayback Machine: the copies archived before Piquet first read it, each kept
    as an earlier version when its text differs. Notes when it looked on the report."""
    doc = trace_doc(tid, url)
    if not doc:
        raise LookupError("No such report in this trace")
    first, now, kept, found, err = doc_first(doc), time.time(), 0, 0, ""
    try:
        with counted_as("app"):
            tv_ensure_base(tid, doc)
            _, raw, _ = fetch_bytes("https://web.archive.org/cdx/search/cdx?url=" + quote(url, safe="")
                                    + "&output=json&fl=timestamp,digest,statuscode&collapse=digest&limit=200", limit=2_000_000)
            rows = json.loads(raw.decode("utf-8", "replace") or "[]")[1:]
            snaps = []
            for r in rows:
                if len(r) < 3 or r[2] not in ("200", "-"):
                    continue
                try:
                    at = datetime.strptime(r[0], "%Y%m%d%H%M%S").replace(tzinfo=UTC).timestamp()
                except ValueError:
                    continue
                if at < first - 60:
                    snaps.append((at, r[0]))
            found = len(snaps)
            hashes = {v.get("hash") for v in tv_list(tid, url)}
            s = REG.for_host(host_of(url)) or {"name": doc["source"], "domains": [host_of(url)], "tier": 3}
            for at, ts in wayback_pick(snaps):
                try:
                    _, page = fetch(f"https://web.archive.org/web/{ts}id_/{url}")
                    a = extract(url, page, s, doc["title"])
                except DataCapReached:
                    raise
                except Exception:
                    continue
                text = trace_text(a)[:20000] if a else ""
                h = hashlib.sha1(text.encode()).hexdigest()[:16]
                if len(text) < 200 or h in hashes:
                    continue
                hashes.add(h)
                tv_put(tid, url, at, {"title": a["title"], "text": text, "updated": a.get("updated"), "src": "wayback", "hash": h})
                kept += 1
    except DataCapReached:
        raise
    except Exception as e:
        err = str(e)[:160]
    doc = trace_doc(tid, url) or doc
    doc["wayback"] = {"at": now, "found": found, "kept": kept, "error": err}
    with db() as c:
        trace_doc_put(c, tid, doc, fp=False)
    log(f"trace wayback {host_of(url)}: {found} archived before the first read, {kept} kept" + (f" ({err})" if err else ""))
    return doc["wayback"]


def trace_wayback_start(tid, url):
    """Start a Wayback lookup in the background. None, or why it cannot start."""
    if not trace_doc(tid, url):
        return "No such report in this trace"
    why = budget_blocks()
    if why:
        return why
    key = (tid, url)
    if time.time() - _WB.get(key, 0) < 300:
        return None

    def go():
        try:
            trace_wayback(tid, url)
        except Exception as e:
            log(f"trace wayback: {e}")
        finally:
            _WB.pop(key, None)
    _WB[key] = time.time()
    threading.Thread(target=go, daemon=True, name="wayback").start()
    return None


# ---------------------------------------------------------------- change trace: the redline document
# The original story, then each later version laid over it sentence by sentence, with what the outlets
# that credited it took from it. Plain rules throughout: difflib, shared word runs and word lists. No AI.
ABBR_END = re.compile(r"(?:\b(?:Rep|Reps|Sen|Sens|Gov|Lt|Gen|Col|Sgt|Capt|Cmdr|Adm|Maj|Cpl|Pvt|Mr|Mrs|Ms|Dr|St|Jr|Sr|Prof|Rev|Hon|Pres|"
                      r"No|Nos|Inc|Corp|Co|Ltd|vs|Jan|Feb|Aug|Sept|Sep|Oct|Nov|Dec|U\.S|U\.N|U\.K|D\.C|N\.Y)|\b[A-Z])\.[\"'”’]?$")


def sents(text):
    """Sentences, with a split after an abbreviation or an initial ('Rep.', 'U.S.', 'J.') joined back."""
    out = []
    for x in SENT.split(text or ""):
        x = x.strip()
        if not x:
            continue
        if out and ABBR_END.search(out[-1]):
            out[-1] += " " + x
        else:
            out.append(x)
    return out


def word_ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower().split(), b.lower().split(), autojunk=False).ratio()


def word_marks(old, new):
    """Both sentences as words, each marked when the other does not have it: what an edit swapped."""
    a, b = old.split(), new.split()
    ma, mb = [[w, 0] for w in a], [[w, 0] for w in b]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [w.lower() for w in a], [w.lower() for w in b], autojunk=False).get_opcodes():
        if op != "equal":
            for i in range(i1, i2):
                ma[i][1] = 1
            for j in range(j1, j2):
                mb[j][1] = 1
    return ma, mb


def redline_segments(vers):
    """Every sentence any version had, in reading order: the version that added it (0, the original)
    and the one that took it out (None, still there). A sentence that replaced a close one points to it."""
    segs, live, order = [], [], []
    for k, v in enumerate(vers):
        ss = sents(v.get("text"))
        if k == 0:
            segs = [{"id": i, "text": x, "v0": 0, "v1": None} for i, x in enumerate(ss)]
            live, order = list(range(len(segs))), list(range(len(segs)))
            continue
        nl = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [segs[i]["text"] for i in live], ss, autojunk=False).get_opcodes():
            if op == "equal":
                nl += live[i1:i2]
                continue
            gone = live[i1:i2]
            for i in gone:
                segs[i]["v1"] = k
            anchor = gone[-1] if gone else nl[-1] if nl else None
            pos = order.index(anchor) + 1 if anchor is not None else 0
            added = []
            for j in range(j1, j2):
                seg = {"id": len(segs), "text": ss[j], "v0": k, "v1": None}
                if gone:
                    r, best = max((word_ratio(segs[i]["text"], ss[j]), i) for i in gone)
                    if r >= 0.5 and "was" not in segs[best]:
                        segs[best]["was"] = -1  # taken
                        seg["was"] = best
                        segs[best]["words"], seg["words"] = word_marks(segs[best]["text"], ss[j])
                segs.append(seg)
                added.append(seg["id"])
            order[pos:pos] = added
            nl += added
        live = nl
    for sg in segs:
        if sg.get("was") == -1:
            sg.pop("was")
    return [segs[i] for i in order]


def shingles(text, n=4):
    w = re.findall(r"[a-z0-9']+", (text or "").lower())
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def took_from(seg_sh, other_sh):
    """True when another report repeats a sentence: enough of its four-word runs, quoted or restated."""
    if len(seg_sh) < 2:
        return False
    hit = len(seg_sh & other_sh)
    return hit >= 3 or hit >= max(2, 0.4 * len(seg_sh))


# ---------------------------------------------------------------- change trace: bias comments
# Found by plain rules from a lean list kept beside the lexicon (leanwords.json): loaded words added or
# swapped, a quote from one side taken out while the other side's stays, a source's attribution dropped
# so a claim reads as fact, and a headline moved toward one side while the body stays the same.
_LEAN = {"mtime": None, "terms": []}
LEANS = ("dem", "rep", "ind")
ATTRIB = re.compile(r"\b(according to|said|says|told|alleged|alleges|claimed|claims|reportedly|in a statement|officials say|sources say|"
                    r"cited|citing)\b", re.I)
QUOTE = re.compile(r"[“\"]([^”\"]{12,})[”\"]")
SPEAKER = re.compile(r"\b(?:said|says|told|added|wrote|argued|insisted|claimed)\s+((?:[A-Z][\w.'’-]+\s?){1,3})"
                     r"|((?:[A-Z][\w.'’-]+\s){1,3})(?:said|says|told|added|wrote|argued|insisted|claimed)\b")
PARTY_TAG = re.compile(r"\(([DRI])-[A-Z][\w.]*\)|\b(Democrat(?:ic)?|Republican|GOP|independent)\b")


def lean_list():
    """The lean list: each loaded word or phrase, the side it leans to and whether it runs for or against what it names."""
    path = os.path.join(ROOT, "leanwords.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return []
    if _LEAN["mtime"] != mt:
        try:
            raw = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError) as e:
            log(f"leanwords.json: {e}")
            raw = {}
        terms = []
        for lean in LEANS:
            for x in raw.get(lean) or []:
                term, tone = (x, 0) if isinstance(x, str) else (x.get("term", ""), as_int(x.get("tone"), 0))
                if term:
                    terms.append({"term": term, "lean": lean, "tone": max(-1, min(1, tone)),
                                  "rx": re.compile(r"(?<![\w-])" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![\w-])", re.I)})
        _LEAN.update(mtime=mt, terms=terms)
    return _LEAN["terms"]


def loaded_in(text):
    """Lean-list terms in a text, with how many times each appears. A longer phrase wins over the words
    inside it: 'radical left' counts once, not again as 'radical'."""
    spans = sorted(((m.start(), m.end(), x) for x in lean_list() for m in x["rx"].finditer(text or "")),
                   key=lambda s: s[0] - s[1])
    kept, out = [], {}
    for a, b, x in spans:
        if any(a < kb and ka < b for ka, kb in kept):
            continue
        kept.append((a, b))
        out[x["term"]] = (x, out.get(x["term"], (x, 0))[1] + 1)
    return out


_PARTY = {"at": 0, "names": {}}


def party_names():
    """Senators and governors by party from elections.json, as a name to party map."""
    if time.time() - _PARTY["at"] > 3600:
        out = {}
        try:
            data = json.load(open(fact_path("elections.json"), encoding="utf-8"))
            for yr in (data.get("not_up") or {}).values():
                for office in yr.values():
                    for parties in (office.get("states") or {}).values():
                        for pty, names in parties.items():
                            for nm in names:
                                out[nm.lower()] = "dem" if pty == "Dem" else "rep" if pty == "GOP" else "ind"
        except (OSError, ValueError, AttributeError):
            pass
        _PARTY.update(at=time.time(), names=out)
    return _PARTY["names"]


def speaker_side(sentence):
    """Who a quote is from and their party, when the sentence or the list of officeholders says. (name, party or None)."""
    m = SPEAKER.search(sentence)
    name = clean((m.group(1) or m.group(2)) if m else "")
    if name.lower() in ("he", "she", "they", "it", "the", "officials"):
        name = ""
    t = PARTY_TAG.search(sentence)
    side = None
    if t:
        tag = (t.group(1) or t.group(2) or "").lower()
        side = "dem" if tag in ("d", "democrat", "democratic") else "rep" if tag in ("r", "republican", "gop") else "ind"
    if not side and name:
        names = party_names()
        side = names.get(name.lower()) or next((v for k, v in names.items() if name.lower() in k and len(name) > 5), None)
    return name, side


def stance_of(tone, text, subject_rx):
    """For or against the story's subject: the loaded word's tone, when the sentence names the subject."""
    if not tone or not subject_rx or not any(rx.search(text) for rx in subject_rx):
        return None
    return "for" if tone > 0 else "against"


def bias_comments(vers, segs, subject_rx):
    """The margin comments: each bias a version added, the rule it hit, the words before and after."""
    out = []
    by = {sg["id"]: sg for sg in segs}
    for k in range(1, len(vers)):
        at = vers[k]["at"]
        added = [sg for sg in segs if sg["v0"] == k]
        gone = [sg for sg in segs if sg["v1"] == k]
        # Loaded words added, or swapped in for plainer ones.
        for sg in added:
            old = by[sg["was"]]["text"] if "was" in sg else ""
            was = loaded_in(old)
            for term, (x, n) in loaded_in(sg["text"]).items():
                if n <= was.get(term, (None, 0))[1]:
                    continue
                before = " ".join(w for w, ch in by[sg["was"]].get("words") or [] if ch) if "was" in sg else ""
                out.append({"v": k, "at": at, "seg": sg["id"], "rule": "loaded", "before": before[:160], "after": term,
                            "lean": x["lean"], "stance": stance_of(x["tone"], sg["text"], subject_rx)})
        # A source's attribution dropped, so a claim reads as fact.
        for sg in added:
            if "was" in sg:
                old = by[sg["was"]]["text"]
                if ATTRIB.search(old) and not ATTRIB.search(sg["text"]) and word_ratio(old, sg["text"]) >= 0.5:
                    lw = loaded_in(sg["text"])
                    x = next(iter(lw.values()))[0] if lw else None
                    out.append({"v": k, "at": at, "seg": sg["id"], "rule": "attribution", "before": old[:240], "after": sg["text"][:240],
                                "lean": x["lean"] if x else "ind", "stance": stance_of(x["tone"], sg["text"], subject_rx) if x else None})
        # A quote from one side taken out while the other side's stays.
        stays = [sg for sg in segs if sg["v0"] <= k and (sg["v1"] is None or sg["v1"] > k) and QUOTE.search(sg["text"])]
        swapped = {x["was"]: x for x in added if "was" in x}
        for sg in gone:
            # A quote that was only reworded, and is still quoted, was not taken out.
            if not QUOTE.search(sg["text"]) or (sg["id"] in swapped and QUOTE.search(swapped[sg["id"]]["text"])):
                continue
            name, side = speaker_side(sg["text"])
            others = [speaker_side(x["text"]) for x in stays]
            other = next((s2 for n2, s2 in others if s2 and s2 != side), None)
            if not others or not (side or other) or any(n2 and n2 == name for n2, _ in others):
                continue
            lean = other or {"dem": "rep", "rep": "dem"}.get(side, "ind")
            out.append({"v": k, "at": at, "seg": sg["id"], "rule": "quote", "before": sg["text"][:240],
                        "after": (name + " quoted no longer" if name else "Quote taken out"), "lean": lean, "stance": None})
        # A headline moved toward one side while the body stays the same.
        t0, t1 = vers[k - 1].get("title") or "", vers[k].get("title") or ""
        if t0 != t1 and len(added) + len(gone) <= 1:
            was = loaded_in(t0)
            for term, (x, n) in loaded_in(t1).items():
                if n > was.get(term, (None, 0))[1]:
                    out.append({"v": k, "at": at, "seg": "title", "rule": "headline", "before": t0[:200], "after": t1[:200],
                                "lean": x["lean"], "stance": stance_of(x["tone"], t1, subject_rx)})
    return out


BIAS_RULES = {"loaded": "Loaded word added", "attribution": "Attribution dropped", "quote": "One side's quote taken out",
              "headline": "Headline moved, body the same"}


def trace_redline(tid, url):
    """One report's change document: its versions, every sentence with the marks it earns, the outlets
    that credited it with what they took, and the bias comments. None when there is no such report."""
    t, doc = trace_get(tid), trace_doc(tid, url)
    if not t or not doc:
        return None
    vers = tv_list(tid, url)
    legacy = False
    if not vers and doc.get("text"):
        vers = [{"at": doc_first(doc), "title": doc["title"], "text": doc["text"], "updated": doc.get("updated"), "src": "capture"}]
        legacy = len(doc.get("versions") or []) > 1
    segs = redline_segments(vers)
    # The outlets that credited this one, with the date, and what each repeated of it.
    cites, sh = [], {sg["id"]: shingles(sg["text"]) for sg in segs}
    for d in trace_docs(tid):
        if d["url"] == url or not d.get("text"):
            continue
        how = next((c for c in d.get("cites") or [] if c["outlet"] == doc["source"]), None)
        if not how:
            continue
        other = shingles(d["text"])
        took = [sg["id"] for sg in segs if took_from(sh[sg["id"]], other)]
        best = max(took, key=lambda i: len(sh[i] & other) / max(1, len(sh[i])), default=None)
        cites.append({"outlet": d["source"], "at": d["published"], "url": d["url"], "title": d["title"], "how": how["how"],
                      "segs": took, "passage": next((sg["text"] for sg in segs if sg["id"] == best), "") or how.get("quote", "")})
    cites.sort(key=lambda c: c["at"])
    n = Counter(i for c in cites for i in c["segs"])
    for sg in segs:
        sg["cites"] = n.get(sg["id"], 0)
    top = max(n.values(), default=0)
    rx = trace_words_rx(t)
    comments = bias_comments(vers, segs, rx)
    wb = doc.get("wayback") or {}
    return {"trace": {"id": t["id"], "title": t["title"]}, "url": url, "source": doc["source"], "title": doc["title"],
            "published": doc["published"], "first_read": doc_first(doc),
            "versions": [{"i": i, "at": v["at"], "updated": v.get("updated"), "src": v.get("src") or "capture", "title": v.get("title") or ""}
                         for i, v in enumerate(vers)],
            "segs": segs, "top": top, "cites": cites, "comments": comments, "rules": BIAS_RULES, "legacy": legacy,
            "edits": (doc.get("versions") or [])[1:] if legacy else [],
            "wayback": dict(wb, running=(tid, url) in _WB), "wayback_mb": wayback_mb(),
            "outlets": sorted({c["outlet"] for c in cites})}


def trace_marks(tid, url=""):
    """The original report marked up by every other report that was read in full: which of its sentences
    each copied or restated, which each reworded (with its own wording), what each added that the original
    never had, and the original's own edits. url picks the original; else the likely origin, or the first
    report read in full."""
    t = trace_get(tid)
    if not t:
        return None
    docs = trace_docs(tid)
    full = [d for d in docs if d.get("text")]
    if not full:
        return {"none": True}
    doc = next((d for d in full if d["url"] == url), None)
    if not doc:
        o = (trace_view(tid) or {}).get("origin") or {}
        doc = (docs[o["n"]] if o.get("n") is not None and docs[o["n"]].get("text") else None) or full[0]
    vers = tv_list(tid, doc["url"]) or [{"at": doc_first(doc), "title": doc["title"], "text": doc["text"], "src": "capture"}]
    segs = redline_segments(vers)
    sh = {sg["id"]: shingles(sg["text"]) for sg in segs}
    every = set().union(*sh.values()) if sh else set()
    rows = []
    for d in full:
        if d["url"] == doc["url"]:
            continue
        other, used, changed = shingles(d["text"]), [], []
        theirs = [(x, set(re.findall(r"[a-z]{4,}", x.lower()))) for x in sents(d["text"])]
        for sg in segs:
            s_ = sh[sg["id"]]
            if len(s_) < 2:
                continue
            if took_from(s_, other):
                used.append(sg["id"])
                continue
            # Reworded: a sentence of theirs sharing enough of its longer words, close enough in order.
            mine = set(re.findall(r"[a-z]{4,}", sg["text"].lower()))
            near = [x for x, w in theirs if len(mine & w) >= 3]
            best = max(near, key=lambda x: word_ratio(sg["text"], x), default="")
            if best and word_ratio(sg["text"], best) >= 0.35:
                changed.append({"id": sg["id"], "text": best[:400]})
        added = [x for x, _ in theirs if len(shingles(x)) >= 4 and len(shingles(x) & every) < 0.15 * len(shingles(x))
                 and x not in {c["text"] for c in changed}]
        if not used and not changed:
            continue
        rows.append({"source": d["source"], "url": d["url"], "title": d["title"], "published": d["published"],
                     "credited": any(c["outlet"] == doc["source"] for c in d.get("cites") or []),
                     "used": used, "changed": changed, "added_n": len(added), "added": [x[:240] for x in added[:3]]})
    rows.sort(key=lambda r: r["published"])
    n = Counter(i for r in rows for i in r["used"])
    return {"trace": {"id": t["id"], "title": t["title"]}, "url": doc["url"], "source": doc["source"], "title": doc["title"],
            "published": doc["published"], "segs": segs, "versions": [{"at": v["at"], "src": v.get("src") or "capture"} for v in vers],
            "sources": rows, "counts": dict(n), "read": len(full) - 1,
            "choices": [{"url": d["url"], "source": d["source"], "title": d["title"], "published": d["published"]} for d in full[:60]]}


def trace_origin_label(o):
    """What the origin line may claim: "Earliest found" unless lineage proves more ("Credited origin" when the
    rest credit it, "Most-copied text" when its text is the one copied); never "origin" for the earliest alone."""
    from piquet.prosetrace import earliest_label  # imported when called: defined later
    return earliest_label((o or {}).get("kind"))


def trace_fig_context(text, fig, w=70):
    """The words around a figure in its report's text ("…the fund will pay $30 billion over five years…"), or ""."""
    i = text.find(fig)
    if i < 0:
        i = text.lower().find(fig.lower())
    if i < 0:       # a figure tidied from its text ("12 hurt" from "12 people were hurt"): its number, as written
        num = re.search(r"\d[\d,.]*", fig)
        m = re.search(r"(?<![\d,.])" + re.escape(num.group().rstrip(",.")) + r"(?![\d])", text) if num else None
        if not m:
            return ""
        i = m.start()
    a, b = max(0, i - w), min(len(text), i + len(fig) + w)
    a = text.rfind(" ", 0, a + 1) + 1 if a else 0
    b = text.find(" ", b) if text.find(" ", b) > 0 else len(text)
    return ("…" if a else "") + re.sub(r"\s+", " ", text[a:b]).strip() + ("…" if b < len(text) else "")


def trace_view(tid):
    """Everything the portfolio page draws: the reports in time order with their citations, the origin,
    the spread by country, the lifecycle heat map and the changes across reports."""
    from piquet.profiles import notes_list  # imported when called: defined later
    t = trace_get(tid)
    if not t:
        return None
    docs, outliers = trace_burst(t, trace_docs(tid))
    t0 = docs[0]["published"] if docs else t["created"]
    for d in docs:
        d["country"] = trace_country(d)
    first_by = {}
    for i, d in enumerate(docs):
        d["n"] = i
        first_by.setdefault(d["source"], i)
    # Citation edges: a report to the earliest report of the outlet it credits, when that came first.
    edges, cited = [], Counter()
    for d in docs:
        for c in d.get("cites") or []:
            cited[c["outlet"]] += 1
            j = first_by.get(c["outlet"])
            edges.append({"from": d["n"], "to": j if j is not None and docs[j]["published"] <= d["published"] else None,
                          "outlet": c["outlet"], "how": c["how"]})
    # The fingerprint store's matches between these reports: a report that republishes, copies or borrows from an
    # earlier one is an edge to it, though it credits no one; the one most reports take from may be the origin.
    from piquet.fingerprints import fp_trace_links, fp_how  # imported when called: defined later
    at = {d["url"]: d["n"] for d in docs}
    took, fp_by = Counter(), defaultdict(list)
    try:
        links = fp_trace_links(list(at))
    except Exception as e:
        log(f"trace fingerprints: {e}")
        links = []
    have = {(e_["from"], e_["to"]) for e_ in edges}
    for later, earlier, lvl, kind, n in links:
        i, j = at.get(later), at.get(earlier)
        if i is None or j is None:
            continue
        took[j] += 1
        fp_by[i].append({"n": j, "level": lvl, "how": fp_how(lvl, kind, n)})
        if (i, j) not in have:
            edges.append({"from": i, "to": j, "outlet": docs[j]["source"], "how": fp_how(lvl, kind, n), "fp": lvl})
            have.add((i, j))
    outlets = list(first_by)
    # The likely origin, always one of the reports listed: the earliest, unless an outlet among the first five to
    # publish is the one the rest keep crediting. An outlet credited whose own report was not found is said, never named the origin.
    origin = None
    if docs:
        early = {docs[i]["source"] for i in range(min(len(docs), 5))}
        credited = [(n, o) for o, n in cited.most_common(5) if o in early]
        o = credited[0][1] if credited and credited[0][0] >= max(2, len(docs) // 10) else docs[0]["source"]
        j = first_by.get(o)
        if o == docs[0]["source"]:
            why, kind = "The earliest report found" + (f", and credited by {cited[o]} later reports" if cited[o] else ""), "earliest"
        else:
            why, kind = f"Credited by {cited[o]} reports and among the first five to publish", "credited"
        unseen = [(n, x) for x, n in cited.most_common(5) if x not in first_by and n >= max(2, len(docs) // 10)]
        if unseen:
            why += f"; {unseen[0][0]} reports credit {unseen[0][1]}, whose own report was not found"
        origin = {"outlet": o, "n": j, "why": why, "kind": kind}
        if took:
            k, m = max(took.items(), key=lambda x: (x[1], -x[0]))
            if m >= max(2, cited[o]) and k != j:
                # The text most copied is not shown to be the origin: an earlier report may have been copied too, so it
                # is named for what is shown, with the earliest report beside it.
                origin = {"outlet": docs[k]["source"], "n": k, "kind": "copied",
                          "why": f"{m} later reports republish, copy or borrow its text; the earliest report found is {docs[0]['source']}'s"}
            elif k == j and m >= 2:
                origin["why"] += f"; {m} later reports republish, copy or borrow its text"
    countries = {}
    for d in docs:
        cn = CC_NAME.get((d.get("country") or "").upper(), d.get("country") or "")
        pt = country_pt(cn)
        if not cn:
            continue
        x = countries.setdefault(cn, {"name": cn, "lat": pt[0] if pt else None, "lon": pt[1] if pt else None, "first": d["published"],
                                      "n": 0, "outlets": set()})
        x["n"] += 1
        x["outlets"].add(d["source"])
    for x in countries.values():
        x["outlets"] = sorted(x["outlets"])[:12]
    times = [d["published"] for d in docs]
    hours = Counter(int((x - t0) // 3600) for x in times)

    def reach(k):
        seen = set()
        for d in docs:
            seen.add(d["source"])
            if len(seen) >= k:
                return d["published"] - t0
        return None
    figs, heads, head_changes = [], [], []
    seen_f, seen_h = set(), set()
    from piquet.prosetrace import figure_attribution, story_figure, strip_boilerplate, key_terms  # imported when called: defined later
    terms = set(key_terms(" ".join([t.get("title") or ""] + list(t.get("words") or []))))
    for d in docs:
        for f in d.get("figures") or []:
            # Each figure with what it measures: the words around it in its report, and the report's link. One found
            # in no text of its own is left out, so a dollar sum never stands alone. read with
            # the boilerplate dropped, in a sentence about the story, with its own unit; a rhetorical "almost 100%" is out.
            body = d.get("text") or d.get("lede") or ""
            ok, sentence, _why = story_figure(f, body, terms)
            if not ok:
                continue
            ctx = trace_fig_context(strip_boilerplate(body), f)
            if f.lower() not in seen_f and ctx:
                seen_f.add(f.lower())
                figs.append({"figure": f, "ts": d["published"], "source": d["source"], "n": d["n"], "context": ctx,
                             "attribution": figure_attribution(sentence), "url": d.get("url") or ""})
        # The headline as first seen (its first read), not the one a later read found.
        vs = d.get("versions") or []
        first_title = (vs[0].get("title") if vs else "") or d["title"]
        k = norm_title(first_title)
        if k and k not in seen_h:
            seen_h.add(k)
            heads.append({"title": first_title, "ts": d["published"], "source": d["source"], "n": d["n"]})
        # How one outlet changed its own headline: each title with when Piquet first saw it.
        steps = []
        for v_ in vs:
            if v_.get("title") and (not steps or norm_title(v_["title"]) != norm_title(steps[-1]["title"])):
                steps.append({"title": v_["title"], "ts": v_.get("at") or d["published"]})
        if len(steps) >= 2:
            head_changes.append({"source": d["source"], "url": d["url"], "n": d["n"], "published": d["published"], "steps": steps[:6]})
    edits = [{"n": d["n"], "source": d["source"], "title": d["title"], **v} for d in docs for v in (d.get("versions") or [])[1:]]
    wires = sum(1 for d in docs if any(c["outlet"] in ("AP News", "Reuters", "AFP") for c in d.get("cites") or []))
    stats = {"reports": len(docs), "outlets": len(outlets), "countries": len(countries), "first": t0,
             "latest": times[-1] if times else None, "read": sum(1 for d in docs if d.get("text")),
             "peak_hour": (t0 + max(hours, key=hours.get) * 3600) if hours else None, "peak_n": max(hours.values()) if hours else 0,
             "to5": reach(5), "to10": reach(10), "half": (times[len(times) // 2] - t0) if times else None,
             "per_day": round(len(docs) / max(1, ((times[-1] - t0) / 86400) if times else 1), 1),
             "per_day_days": round(max(1, ((times[-1] - t0) / 86400) if times else 1), 1),
             "cited": cited.most_common(10), "wire_share": round(wires / len(docs) * 100) if docs else 0,
             "edits": len(edits), "est_mb": trace_estimate(t)}
    slim = [{k: d.get(k) for k in ("n", "url", "source", "title", "published", "tier", "via", "dateline", "error")}
            | {"country": CC_NAME.get((d.get("country") or "").upper(), d.get("country") or ""), "has_text": bool(d.get("text")),
               "cites": [c["outlet"] for c in d.get("cites") or []], "edits": len(d.get("versions") or []) - 1 if d.get("versions") else 0,
               "took": fp_by.get(d["n"], [])}
            for d in docs]
    pics, groups = trace_pictures(docs)
    for x in slim:
        if x["n"] in pics:
            x["pic"] = pics[x["n"]]
    stats["pictures"], stats["pictures_shared"] = len(groups), sum(1 for g in groups if g["n"] > 1)
    return {"trace": dict(t, frame=trace_frame(t), frame_text=trace_frame_label(t), wait=trace_waiting(t)), "docs": slim, "edges": edges, "origin": origin, "outlets": outlets, "notes": notes_list("t:" + tid),
            "countries": sorted(countries.values(), key=lambda x: x["first"]), "stats": stats, "figures": figs[:60],
            "headlines": heads[:60], "head_changes": head_changes[:30], "edits": edits[-60:], "pictures": groups[:60],
            "outliers": [{k: d.get(k) for k in ("url", "source", "title", "published", "why")} for d in outliers][:40]}


def trace_doc(tid, url):
    """One report in full: its text, citations with the words around them, and every version kept."""
    r = db().execute("SELECT data FROM trace_docs WHERE trace=? AND url=?", (tid, url)).fetchone()
    return json.loads(r[0]) if r else None


def traces_list():
    out = []
    for (d,) in db().execute("SELECT data FROM traces ORDER BY created DESC"):
        t = json.loads(d)
        out.append({k: t.get(k) for k in ("id", "title", "status", "created", "last_run", "last_new", "ended", "end_reason",
                                           "docs", "words", "quiet", "runs")} | {"frame": trace_frame(t), "frame_text": trace_frame_label(t),
                                                                                  "est_mb": trace_estimate(t), "wait": trace_waiting(t)})
    return out


def trace_export(tid, fmt="md", notes="both"):
    from piquet.profiles import NOTE_PICK, notes_md  # imported when called: defined later
    v = trace_view(tid)
    if not v:
        return None
    t, st = v["trace"], v["stats"]
    lines = [f"# Trace: {t['title']}", "", f"Words: {', '.join(t['words'])}. Started {stamp(t['created'])}. "
             + (f"Ended {stamp(t['ended'])}: {t['end_reason']}." if t["status"] == "ended" else "Still running."), "",
             f"{st['reports']} reports from {st['outlets']} outlets in {st['countries']} countries, "
             f"first {stamp(st['first'])}, latest {stamp(st['latest']) if st['latest'] else 'none'}.", ""]
    if v["origin"]:
        o = v["origin"]
        lines += [f"{trace_origin_label(o)}: {o['outlet']} ({o['why']}).", ""]
    lines += ["## Reports, first to latest", ""]
    for d in v["docs"]:
        lines.append(f"{d['n'] + 1}. {stamp(d['published'])} · {d['source']}" + (f" ({d['country']})" if d["country"] else "")
                     + f": {d['title']}" + (f" · cites {', '.join(d['cites'])}" if d["cites"] else "")
                     + (f" · edited {d['edits']}x" if d["edits"] else "") + f"\n   {d['url']}")
    if v["edits"]:
        lines += ["", "## Edits caught", ""]
        for e in v["edits"]:
            lines.append(f"- {e['source']}, {stamp(e['at'])}: {len(e.get('removed') or [])} sentences out, {len(e.get('added') or [])} in"
                         + (f"; headline was \"{e['was_title']}\"" if e.get("was_title") else ""))
    lines += notes_md("t:" + tid, notes if notes in NOTE_PICK else "both")
    return "\n".join(lines) + "\n"


# What this file adds, for `from piquet.traces import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
