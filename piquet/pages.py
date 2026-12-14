"""The opt-in pages (surveillance, prices, traffic and the rest) and the reader's own AO.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import hashlib, html, json, os, re, time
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

_SHARED = set(globals())


# ================================================================ opt-in modules

# News modules are topic crawls with a fixed term list. "local" ones also need the reader's
# city or state in the text. Term lists can be overridden in config.json under "modules".
MODULES = {
    "surveillance": {"name": "Surveillance tech", "local": False, "terms": [
        "Flock Safety", "Flock camera*", "Flock license", "Axon Enterprise", "Axon body camera*", "Axon Fusus",
        "Fusus", "Motorola Solutions", "Genetec", "license plate reader*", "license-plate reader*",
        "automated license plate*", "ALPR", "LPR camera*", "facial recognition", "face recognition",
        "real-time crime center*", "real time crime center*", "video integration center*", "ShotSpotter",
        "SoundThinking", "Clearview AI", "drone as first responder", "drones as first responders",
        "surveillance camera*", "police surveillance", "Ring cameras police", "Peregrine Technologies"]},
    "datacenters": {"name": "Data centers", "local": False, "terms": [
        "data center*", "data centre*", "hyperscale*", "server farm*", "AI campus", "AI data center*",
        "Stargate", "Equinix", "Digital Realty", "CyrusOne", "QTS Data", "Vantage Data Centers",
        "Aligned Data Centers", "Switch data", "data center rezoning", "data center moratorium"]},
    "survival": {"name": "Survival and supply", "local": False, "terms": [
        "shortage*", "panic buying", "rationing", "price spike*", "food prices", "grocery prices",
        "egg prices", "beef prices", "ammunition shortage", "ammo prices", "ammunition prices",
        "gas prices", "fuel prices", "diesel prices", "fuel shortage*", "power outage*", "rolling blackout*",
        "boil water", "water shortage", "food recall*", "supply chain", "port strike", "rail strike",
        "emergency declaration", "state of emergency"]},
    "crime": {"name": "Crime and arrests", "local": True, "terms": [
        "arrest*", "charged with", "indicted", "booked into", "mugshot*", "shooting", "stabbing",
        "homicide", "murder*", "robbery", "carjacking", "burglary", "manhunt", "police chase",
        "sentenced", "wanted by police", "most wanted", "sheriff's office", "police said"]},
    "cyber": {"name": "Cyber security", "local": False, "terms": [
        "ransomware", "data breach", "cyberattack*", "cyber attack*", "zero-day", "zero day", "CVE-20*",
        "vulnerabilit*", "malware", "hacker*", "hacking group", "threat actor*", "APT*", "DDoS", "phishing",
        "infostealer*", "botnet*", "exploited in the wild", "Known Exploited Vulnerabilities", "CISA",
        "spyware", "supply chain attack", "data leak", "extortion gang", "patch Tuesday", "backdoor*"]},
    "simplycyber": {"name": "SC Daily Brief", "local": False, "terms": []},
    "politics": {"name": "Politics", "local": False, "terms": []},
    "religion": {"name": "Religion", "local": False, "terms": []},
    "sports": {"name": "Sports", "local": False, "terms": []},
    "traffic": {"name": "Traffic", "local": True, "terms": [
        "road closure*", "road closed", "lanes closed", "lane closure*", "lanes blocked", "interstate closed",
        "highway closed", "closed in both directions", "traffic crash", "multi-vehicle crash", "pileup",
        "road work", "roadwork", "construction closure*", "detour*", "bridge closure*", "DOT says"]},
}
MODULE_IDS = list(MODULES)


def module_def(mid):
    m = dict(MODULES[mid])
    over = CFG.get("modules", {}).get(mid, {})
    m.update({k: v for k, v in over.items() if k in ("terms", "name", "local")})
    return m


def enabled_modules(p=None):
    p = p or profile()
    return [m for m in p.get("modules", []) if m in MODULES]


def module_topics(p=None):
    """Topic names and terms for the news modules the reader turned on, with each Religion, Sports
    and Politics pick under its own name."""
    out = {module_def(m)["name"]: module_def(m)["terms"] for m in enabled_modules(p) if module_def(m)["terms"]}
    out.update(interest_topics(p))
    return out


def module_tags(mid, p=None):
    """The event tags that mean an event is on this page: its own name, or for Religion and Sports
    every pick's tag, and for Politics each flag set to alert."""
    if mid in ("religion", "sports"):
        pre = "Religion: " if mid == "religion" else "Sports: "
        return {k for k in interest_topics(p) if k.startswith(pre)}
    if mid == "politics":
        return {"Flag: " + f["text"].strip() for f in pol_cfg(p)["flags"] if f.get("alert")}
    return {module_def(mid)["name"]}


def local_terms(p):
    out = [x for x in (p.get("city"), p.get("state")) if x]
    return out


def modules_cycle(only=None):
    """Crawl each enabled news module. Local modules add the reader's city or state to the search.
    only: the pages picked to refresh by hand, the rest left as they are."""
    from piquet.editions import build_sc  # imported when called: defined later
    p = profile()
    errs = []
    on = [m for m in enabled_modules(p) if only is None or m in only]

    def guarded(label, fn, *a, **k):
        # One page that fails (a site down, a changed API) must not skip the pages after it.
        try:
            fn(*a, **k)
        except Exception as e:
            errs.append(f"{label}: {e}")
            log(f"modules: {label}: {e}")
    for mid in on:
        m = module_def(mid)
        if not m["terms"]:
            continue
        must = local_terms(p) if m["local"] else None
        if m["local"] and not must:
            continue
        guarded(m["name"], topic_crawl, m["name"], m["terms"], must=must, gov=True)
    if "survival" in on:
        guarded("prices", prices_cycle)
    if "traffic" in on:
        guarded("traffic", traffic_cycle)
    if "politics" in on:
        try:
            politics_cycle()
            kv_set("pol_docs_at", time.time())
        except Exception as e:
            log(f"politics: {e}")
        guarded("elections", elex_cycle)
        flags = [f["text"].strip() for f in pol_cfg(p)["flags"]]
        if flags:
            guarded("politics flags", topic_crawl, "Politics flags", [t for f in flags for t in flag_terms(f)][:24],
                    fetch_max=INTEREST_FETCH)
    for kind in ("religion", "sports"):
        if kind in on:
            guarded(kind, interest_cycle, kind, p)
    if only is not None and "simplycyber" in on:
        guarded("SC Daily Brief", build_sc)
    if errs and len(errs) >= len(on):
        raise RuntimeError("; ".join(errs)[:300])  # every one failed: let the pull show as failed


def interest_cycle(kind, p=None):
    """One run of the Religion or Sports page: a GDELT search per pick for its wide scopes (global;
    national and international), and for a local scope one Bing News search per pick naming the
    reader's city or state. The picks' outlets are crawled with the core sites."""
    p = p or profile()
    c = interest_cfg(kind, p)
    label = "Religion" if kind == "religion" else "Sports"
    tags = interest_topics(p)
    n, errs = 0, []
    where = [x for x in (p.get("city"), p.get("state")) if x]
    for k, x in interest_picks(kind, p):
        terms = tags.get(f"{label}: {x['name']}")
        if terms:
            try:
                n += topic_crawl(f"{label}: {x['name']}", terms, fetch_max=INTEREST_FETCH) or 0
            except Exception as e:
                errs.append(f"{x['name']}: {e}")
        if "local" in c["scope"] and where and x.get("local"):
            q = "(" + " OR ".join(f'"{w}"' if " " in w else w for w in x["local"]) + ") (" + \
                " OR ".join(f'"{w}"' for w in where) + ")"
            try:
                arts = gnews_items(q, time.time() - 36 * 3600)
                for a in arts:
                    a["extra"] = {"via": kind, "topic": f"{label}: {x['name']} (local)"}
                with db() as cn:
                    save_articles(cn, arts)
                n += len(arts)
            except Exception as e:
                errs.append(f"{x['name']} near you: {e}")
            time.sleep(2)
    if errs:
        log(f"{kind}: " + "; ".join(errs)[:300])
    kv_set(f"{kind}_at", time.time())
    return n


FOCUS_FETCH = 8  # full articles a dossier's search fetches a run


def focus_jobs(d, p=None):
    """The searches this dossier's focus needs that the general choices do not already run, and those
    they do. A faith or sport the Religion or Sports page already searches in the same scope, or words a
    watched topic or a page already searches for, come from the shared crawl and are not pulled again.
    Returns (jobs to run as (name, terms, local words), labels of what is covered)."""
    from piquet.notify import focus_picks  # imported when called: defined later
    p = p or profile()
    mods = enabled_modules(p)
    gen = {k: interest_cfg(k, p) if k in mods else None for k in ("religion", "sports")}
    have_words = {w.lower() for terms in list(all_topics().values()) + list(module_topics(p).values()) for w in terms}
    jobs, covered = [], []
    for kind, key, name, terms, loc in focus_picks(d):
        g = gen[kind]
        picked = g and key in g["faiths" if kind == "religion" else "sports"]
        near = picked and "local" in g["scope"]
        if kind == "sports" and picked and terms:
            # Search only the scopes the Sports page does not already search for this sport.
            x = sports_list()[key]
            left = (set(d["focus"]["sports"]["scope"]) - {"local"}) - set(g["scope"])
            terms = [t for sc in ("national", "international") if sc in left for t in x.get(sc, [])]
            if not terms:
                covered.append(name)
            elif left != set(d["focus"]["sports"]["scope"]) - {"local"}:
                covered.append(f"{name} ({', '.join(sorted(set(d['focus']['sports']['scope']) - {'local'} - left))})")
        elif terms and picked and "global" in g["scope"]:
            covered.append(name)
            terms = []
        if loc and near:
            covered.append(f"{name} near you")
            loc = []
        if terms or loc:
            jobs.append((f"[{d['name']}] {name}", terms, loc))
    words = [w for w in d["focus"]["words"] if w.lower() not in have_words]
    if len(words) < len(d["focus"]["words"]):
        covered.append("some of your words")
    if words:
        jobs.append((f"[{d['name']}] words", words, []))
    return jobs, list(dict.fromkeys(covered))


def _feed_blocks(url):
    _, raw, _ = fetch_bytes(url, 2_000_000)
    return [m[1] for m in re.findall(r"<(item|entry)\b[^>]*>(.*?)</\1>", raw.decode("utf-8", "replace"), re.S)]


def _feed_link(b):
    m = re.search(r"<link[^>]*href=\"([^\"]+)\"", b)
    return html.unescape(m.group(1) if m else _tag(b, "link")).strip()


def today_rss(src, day):
    """The newest item of a feed from the last 36 hours: its title, the opening of its text and its link."""
    best = None
    for b in _feed_blocks(src["url"]):
        ts = parse_dt(_tag(b, "pubDate") or _tag(b, "updated") or _tag(b, "published") or _tag(b, "dc:date"))
        if ts and time.time() - ts < 36 * 3600 and (not best or ts > best[0]):
            best = (ts, b)
    if not best:
        return None
    b = best[1]
    text = html_text(html.unescape(_tag(b, "description") or _tag(b, "summary") or _tag(b, "content")))
    return {"title": html_text(_tag(b, "title")), "lines": [text[:220].rsplit(" ", 1)[0] + "…" if len(text) > 220 else text] if text else [],
            "url": _feed_link(b)}


def today_usccb(src, day):
    """The Catholic liturgical day (a feast or memorial when there is one) and its Mass readings: each reading's
    reference, then its text from the Douay-Rheims (public domain). The Lectionary text in USCCB's feed is the
    Confraternity of Christian Doctrine's, which forbids reproducing it, so only its references are taken from it
    (the Douay-Rheims)."""
    for b in _feed_blocks(src["url"]):
        ts = parse_dt(_tag(b, "pubDate"))
        if ts and datetime.fromtimestamp(ts, TZ).date() == day:
            desc = html.unescape(_tag(b, "description"))
            refs = [(html_text(k), html_text(v).replace("\xa0", " ")) for k, v in re.findall(r"<h4>\s*(.*?)\s*<a[^>]*>(.*?)</a>", desc, re.S)]
            lines, got = [], 0
            for k, v in refs:
                if not re.search(r"\d", v):
                    continue        # no reference behind it (USCCB's feed sometimes links the Alleluia to nothing: '">')
                lines.append(f"{k}: {v}")
                if src.get("text", True):
                    try:
                        t = dra_passage(v)
                    except Exception as e:
                        t = ""
                        log(f"Mass readings, {v}: {e}")
                    if t:
                        lines.append(t)
                        got += 1
            if got:
                lines.append("Texts: Douay-Rheims Bible (public domain), via bible-api.com.")
            return {"title": html_text(_tag(b, "title")), "lines": lines, "url": _feed_link(b)}
    return None


DRA_API = "https://bible-api.com/"


def dra_psalm(n, verse=1):
    """A psalm's number in the Douay-Rheims (the Vulgate's, from the Greek), from the Lectionary's (the Hebrew)."""
    if n <= 8 or n >= 148:
        return n
    if n in (9, 10):
        return 9
    if n <= 113:
        return n - 1
    if n in (114, 115):
        return 113
    if n == 116:
        return 114 if verse <= 9 else 115
    if n <= 146:
        return n - 1
    return 146 if verse <= 11 else 147


def dra_ref(ref):
    """(book, chapter, [(first, last)]) from a Lectionary reference ("Psalm 95:1-2, 3-5, 6-7ab", "Luke 21:34-36",
    "John 1:1-18 or 1:1-5, 9-14": the first choice), or None."""
    ref = re.split(r"\s+or\s+", ref.strip())[0]
    m = re.match(r"^((?:[1-4]\s)?[A-Za-z][A-Za-z .]*?)\s+(\d+):(.+)$", ref)
    if not m:
        return None
    spans = []
    for part in re.split(r"\s*,\s*", m.group(3)):
        part = re.sub(r"(?<=\d)[a-g]+", "", part)
        if ":" in part:             # a second chapter inside one reference: kept to the first chapter
            break
        r = re.match(r"^(\d+)(?:\s*-\s*(\d+))?$", part.strip())
        if r:
            spans.append((int(r.group(1)), int(r.group(2) or r.group(1))))
    return (m.group(1).strip(), int(m.group(2)), spans) if spans else None


def dra_get(q):
    _, raw, _ = fetch_bytes(DRA_API + quote(q) + "?translation=dra", 400_000, timeout=20)
    j = json.loads(raw.decode("utf-8", "replace"))
    return j.get("verses") or []


def dra_passage(ref):
    """A reading's text from the Douay-Rheims. A psalm is printed whole when short (its numbers and verses differ
    from the Lectionary's), else its verses as numbered there, marked so."""
    p = dra_ref(ref)
    if not p:
        return ""
    book, ch, spans = p
    if book.lower().rstrip("s") in ("psalm", "ps"):
        n = dra_psalm(ch, spans[0][0])
        vs = dra_get(f"psalms {n}")
        if len(vs) <= 25:
            return f"(Psalm {n} in the Douay-Rheims) " + " ".join(v["text"].strip() for v in vs)
        want = {i for a, b in spans for i in range(a, b + 1)}
        return f"(Psalm {n}, Douay-Rheims numbering) " + " ".join(v["text"].strip() for v in vs if v.get("verse") in want)
    vs = dra_get(f"{book} {ch}:" + ",".join(f"{a}-{b}" if b > a else str(a) for a, b in spans))
    return " ".join(v["text"].strip() for v in vs)


def today_hebcal(src, day):
    """The Hebrew date, and the holiday, fast or Torah portion it falls on."""
    _, raw, _ = fetch_bytes(f"https://www.hebcal.com/converter?cfg=json&date={day.isoformat()}&g2h=1", 100_000)
    j = json.loads(raw)
    return {"title": f"{j['hd']} {j['hm']} {j['hy']}", "lines": [", ".join(j.get("events") or [])] if j.get("events") else [],
            "url": f"https://www.hebcal.com/converter?gd={day.day}&gm={day.month}&gy={day.year}&g2h=1"}


def today_sefaria(src, day):
    """The week's Torah portion and haftarah, and the day's Daf Yomi."""
    _, raw, _ = fetch_bytes(f"https://www.sefaria.org/api/calendars?timezone={quote(str(TZ))}&year={day.year}&month={day.month}&day={day.day}", 200_000)
    cal = {c["title"]["en"]: c for c in json.loads(raw).get("calendar_items", [])}
    par = cal.get("Parashat Hashavua")
    lines = [f"{k}: {cal[k]['displayValue']['en']}" for k in ("Haftarah", "Daf Yomi") if k in cal]
    return {"title": f"Parashat {par['displayValue']['en']}" if par else "Daily study", "lines": lines,
            "url": "https://www.sefaria.org/" + par["url"] if par and par.get("url") else "https://www.sefaria.org/calendars"}


def today_hijri(src, day):
    """The Islamic date and any holy day it falls on."""
    _, raw, _ = fetch_bytes(f"https://api.aladhan.com/v1/gToH/{day.strftime('%d-%m-%Y')}", 100_000)
    h = json.loads(raw)["data"]["hijri"]
    return {"title": f"{int(h['day'])} {h['month']['en']} {h['year']} AH", "lines": [", ".join(h.get("holidays") or [])] if h.get("holidays") else [],
            "url": ""}


def today_rss_day(src, day):
    """A feed of the whole year with each item dated on its own day (Vatican News' saints): the items whose date, as
    the feed writes it, is today. The first is the title, the rest are listed under it, each with its link."""
    from email.utils import parsedate_to_datetime
    hits = []
    for b in _feed_blocks(src["url"]):
        try:
            dt = parsedate_to_datetime(_tag(b, "pubDate").strip())
        except (TypeError, ValueError):
            continue
        if dt and dt.date() == day:     # the day it names, not converted: a saint dated 00:00 +0100 is that day's
            text = html_text(html.unescape(_tag(b, "description")))
            m = re.search(r"<media:content[^>]*\burl=\"([^\"]+)\"", b) or re.search(r"<enclosure[^>]*\burl=\"([^\"]+)\"[^>]*image", b)
            # The saint's whole write-up (a few sentences), so the reader can read about the saint.
            hits.append((re.sub(r"\s+-\s+\d{1,2} \w+$", "", html_text(_tag(b, "title"))).strip(), _feed_link(b),
                         text[:1500].rsplit(" ", 1)[0] + "…" if len(text) > 1500 else text, html.unescape(m.group(1)) if m else ""))
    if not hits:
        return None
    out = {"title": hits[0][0], "lines": ([hits[0][2]] if hits[0][2] else []) + [f"Also: {h[0]}" for h in hits[1:]], "url": hits[0][1]}
    if hits[0][3]:
        out["img"] = hits[0][3]       # the feed's own picture of the day's saint, for a faith magazine's cover
    return out


TODAY_READERS = {"rss": today_rss, "rss_day": today_rss_day, "usccb": today_usccb, "hebcal": today_hebcal, "sefaria": today_sefaria, "hijri": today_hijri}


def faith_today(k):
    """What the day holds for a faith, from its "today" sources in interests.json: a feast and its
    readings, the Hebrew or Islamic date, a verse. [{name, title, lines, url}]. Read once a day; a
    source that failed is tried again an hour on."""
    x = faiths().get(k) or {}
    srcs = [y for y in x.get("today") or [] if y.get("kind") in TODAY_READERS]
    if not srcs:
        return []
    day = datetime.now(TZ).date()
    hit = kv_get("faithday:" + k) or {}
    if hit.get("date") == day.isoformat() and (len(hit.get("items") or []) == len(srcs) or time.time() - hit.get("at", 0) < 3600):
        return hit["items"]
    items = []
    for y in srcs:
        try:
            got = TODAY_READERS[y["kind"]](y, day)
            if got and got.get("title"):
                items.append(dict(got, name=y.get("name", "")))
        except DataCapReached:
            return hit.get("items") or []
        except Exception as e:
            log(f"{x.get('name', k)} today, {y.get('name', y['kind'])}: {e}")
    kv_set("faithday:" + k, {"date": day.isoformat(), "at": time.time(), "items": items})
    return items


def focus_cycle():
    """The pulls for dossiers with their own focus: a GDELT search for each pick and the dossier's words,
    and a Bing News search near you for picks set to local. What they find is kept for that dossier
    alone. The outlets a focus reads are crawled with the core sites."""
    from piquet.notify import dossiers, focus_on  # imported when called: defined later
    p, n, errs = profile(), 0, []
    where = [x for x in (p.get("city"), p.get("state")) if x]
    for d in dossiers():
        if not (d["active"] and d["topic"] and focus_on(d)):
            continue
        tag = {"dossiers": [d["id"]]}
        jobs, _ = focus_jobs(d, p)
        for k in d["focus"]["religion"]["faiths"]:
            faith_today(k)
        for name, terms, loc in jobs:
            if terms:
                # The revolver takes each search to whichever service is ready, GDELT or Bing News.
                try:
                    n += topic_crawl(name, terms, fetch_max=FOCUS_FETCH, extra=tag) or 0
                except DataCapReached:
                    raise
                except Exception as e:
                    errs.append(f"{name}: {e}")
            if loc and where:
                q = "(" + " OR ".join(f'"{w}"' if " " in w else w for w in loc) + ") (" + " OR ".join(f'"{w}"' for w in where) + ")"
                try:
                    arts = gnews_items(q, time.time() - 36 * 3600)
                    for a in arts:
                        a["extra"] = dict(tag, via="focus", topic=name + " (local)")
                    with db() as cn:
                        save_articles(cn, arts)
                    n += len(arts)
                except DataCapReached:
                    raise
                except Exception as e:
                    errs.append(f"{name} near you: {e}")
                time.sleep(2)
    if errs:
        log("dossier focus: " + "; ".join(errs)[:300])
    return n


def per_month_runs(ev):
    """How many times a month a pull set to this schedule runs."""
    from piquet.settings import pull_briefs  # imported when called: defined later
    return 0 if not ev else max(1, len(pull_briefs())) * 30 if ev == "brief" else 30 * 1440 / ev


def focus_estimate(d):
    """Megabytes one focus pull takes for this dossier: a search and a few articles a pick."""
    jobs, _ = focus_jobs(d)
    k = sum(bool(t) + 0.3 * bool(loc) for _, t, loc in jobs)
    return round(k * (SEARCH_MB + FOCUS_FETCH * ART_MB) * FRAMING, 1)


def interest_view(kind, p):
    """The Religion or Sports page: the events each pick tags (local ones first when the scope is
    local), the outlets each pick reads with how they are getting through, and the outlets the
    searches keep finding that Piquet does not read yet."""
    c = interest_cfg(kind, p)
    label = "Religion" if kind == "religion" else "Sports"
    cat = faiths() if kind == "religion" else sports_list()
    idx, hay = PICTURE.get("index", {}), PICTURE.get("hay", {})
    names = {}
    for k, x in interest_picks(kind, p):
        names[f"{label}: {x['name']}"] = k
        names[f"{label}: {x['name']} (local)"] = k
    if c.get("words"):
        names[f"{label}: your words"] = "words"
    if not REG.by_name:
        REG.load()
    by_src = {s["name"]: [t.split(":", 1)[1] for t in s.get("tags") or [] if t.startswith(kind + ":")]
              for s in REG.by_name.values() if s.get("tags")}
    rows = []
    for r in idx.values():
        picks = {names[t] for t in r.get("topics", []) if t in names}
        picks |= {k for m in r["members"][:30] for k in by_src.get(m["source"], []) if k in c[("faiths" if kind == "religion" else "sports")]}
        if not picks:
            continue
        t = tailor(r, p, hay.get(r["id"], ""))
        local_tag = any(x.endswith("(local)") and x in names for x in r.get("topics", []))
        if c["scope"] == ["local"] and not t["local"]:
            continue
        if local_tag and not t["local"] and not (set(c["scope"]) - {"local"}):
            continue
        rows.append((r, t, sorted(picks)))
    rows.sort(key=lambda x: ({"city": 0, "area": 0, "state": 1}.get(x[1]["local"], 2) if "local" in c["scope"] else 0,
                             LEVELS.index(x[0]["level"]), -x[0]["n_sources"], -x[0]["last_seen"]))
    events = [dict(card(r, t), picks=[cat[k]["name"] if k in cat else "Your words" for k in pk]) for r, t, pk in rows[:150]]
    srows = {r["name"]: r for r in source_rows()}
    srcs = []
    for s in REG.by_name.values():
        tg = s.get("tags") or []
        mine = [t.split(":", 1)[1] for t in tg if t.startswith(kind + ":")]
        if not mine and kind not in tg:
            continue
        r = srows.get(s["name"], {})
        srcs.append({"name": s["name"], "domain": (s.get("domains") or [""])[0], "country": s.get("country", ""),
                     "picks": [cat[k]["name"] for k in mine if k in cat] or [f"All {label.lower()}"],
                     "state": r.get("state", "none"), "why": r.get("why", ""),
                     "day": r.get("day", 0), "chrome": r.get("chrome", False), "needs_chrome": r.get("needs_chrome", False)})
    srcs.sort(key=lambda x: (x["state"] != "failing", x["name"].lower()))
    # Outlets the pick's searches keep finding that Piquet does not read: a nudge to add them.
    runs, found = kv_get("topic_runs", {}) or {}, Counter()
    for t in names:
        found.update((runs.get(t) or {}).get("domains") or {})
    sugg = [{"domain": d, "hits": n} for d, n in found.most_common(40)
            if n >= 2 and not REG.for_host(d) and not blocked(d)][:12]
    choices = {k: {"name": v["name"], "n": sum(1 for _, _, pk in rows if k in pk)} for k, v in cat.items()}
    return {"id": kind, "name": label, "cfg": c, "choices": choices, "scopes": INTEREST_SCOPES[kind],
            "events": events, "sources": srcs, "suggest": sugg, "at": kv_get(f"{kind}_at") or 0,
            "where": [x for x in (p.get("city"), p.get("state")) if x]}


def interest_save(kind, b, p):
    """Save the Religion or Sports page's picks. Returns the page and, when a new pick adds outlets
    the log or the catalog says need Chrome, what turning Chrome on for them would take."""
    from piquet.settings import chrome_need  # imported when called: defined later
    key = "faiths" if kind == "religion" else "sports"
    cat = faiths() if kind == "religion" else sports_list()
    before = interest_cfg(kind, p)
    c = {key: [x for x in b.get(key) or [] if x in cat][:40],
         "scope": [x for x in b.get("scope") or [] if x in INTEREST_SCOPES[kind]] or before["scope"],
         "words": clean(str(b.get("words") or ""))[:300]}
    kv_set("profile", dict(p, **{kind: c}))
    REG.load()
    p = profile()
    added = set(c[key]) - set(before[key]) or (set(c[key]) if set(c["scope"]) - set(before["scope"]) else set())
    names = [s["name"] for s in REG.by_name.values() if any(t in (s.get("tags") or []) for t in (f"{kind}:{k}" for k in added))
             or (added and f"{kind}" in (s.get("tags") or []))]
    return interest_view(kind, p), chrome_need(kind, names) if names else None


OFFICIAL = re.compile(r"\.(gov|us|mil)$|(^|\.)(cityof|townof|countyof|villageof)[a-z-]*\.(org|com|net)$|"
                      r"(^|\.)[a-z-]+(county|parish)(ga|fl|tx|nc|sc|va|ca|wa|oh|pa|ny)?\.(org|com|net)$|"
                      r"civicplus|granicus|legistar|municode", re.I)


def is_official(url, mine=None):
    """A government site, or one of your own local sources. mine: those sources' hosts, worked out once by a caller
    that asks for many links (reading the profile for each link made a page with 27,000 articles take 10 seconds)."""
    h = host_of(url)
    if mine is None:
        mine = {host_of(u) for u in profile().get("local_sources", [])}
    return bool(OFFICIAL.search(h)) or ".gov." in h or h in mine


# Each app page as last built, kept until the picture or the settings it was made with change, or 10 minutes pass
# (official releases come with each crawl): opening a page reads this, not a fresh build. The cache warm after each
# new picture (module_warm) fills it, so a page is ready before it is opened.
MODULE_VIEWS = {}
MODULE_VIEW_TTL = 600


def module_view(mid, p):
    # A page's own crawl (its Refresh) brings a new build too.
    run = (kv_get("topic_runs", {}) or {}).get(module_def(mid)["name"]) if mid in MODULES else None
    key = (mid, PICTURE.get("generated"), json.dumps(p, sort_keys=True, default=str), json.dumps(run, sort_keys=True, default=str))
    got = MODULE_VIEWS.get(mid)
    if got and got[0] == key and time.time() - got[1] < MODULE_VIEW_TTL:
        return got[2]
    v = module_view_build(mid, p)
    if mid != "simplycyber":
        MODULE_VIEWS[mid] = (key, time.time(), v)
    return v


def module_view_build(mid, p):
    m = module_def(mid)
    name = m["name"]
    idx, hay = PICTURE.get("index", {}), PICTURE.get("hay", {})
    rows = []
    if mid == "politics":
        return politics_view(p)
    if mid in ("religion", "sports"):
        return interest_view(mid, p)
    if mid == "simplycyber":
        reps = [json.loads(d) for (d,) in db().execute("SELECT data FROM scbriefs ORDER BY id DESC LIMIT 60")]
        return {"id": mid, "name": name, "local": False, "terms": [], "events": [], "official": [],
                "run": kv_get("sc:" + datetime.now(TZ).strftime("%Y-%m-%d")), "sc": reps,
                "at": CFG.get("simplycyber_time", "11:00")}
    for r in idx.values():
        top2 = sorted(r["categories"], key=lambda k: -r["categories"][k])[:2]
        if name not in r.get("topics", []) and not (mid == "cyber" and "cyber" in top2):
            continue
        t = tailor(r, p, hay.get(r["id"], ""))
        if m["local"] and not t["local"]:
            continue
        rows.append((r, t))
    rows.sort(key=lambda x: ({"city": 0, "state": 1}.get(x[1]["local"], 2), LEVELS.index(x[0]["level"]),
                             -x[0]["n_sources"], -x[0]["last_seen"]))
    events = [card(r, t) for r, t in rows[:120]]
    since = time.time() - 14 * 86400
    rx = compile_terms(m["terms"]) if m["terms"] else None
    official = []
    if rx:
        mine = {host_of(u) for u in p.get("local_sources", [])}
        for u, src, title, pub, lede in db().execute(
                "SELECT url, source, title, published, lede FROM articles WHERE published>=? "
                "ORDER BY published DESC", (since,)):
            if rx.search(title + " " + (lede or "")) and is_official(u, mine) and \
                    (not m["local"] or any(t.lower() in (title + " " + (lede or "")).lower() for t in local_terms(p))):
                official.append({"url": u, "source": src, "title": title, "published": pub,
                                 "lede": unboiler(lede)[:300], "host": host_of(u)})
    out = {"id": mid, "name": name, "local": m["local"], "terms": m["terms"], "events": events,
           "official": official[:60], "run": kv_get("topic_runs", {}).get(name)}
    if mid == "survival":
        out["prices"] = kv_get("prices", {})
    if mid == "traffic":
        out["traffic"] = kv_get("traffic:" + (p.get("state") or ""), {})
        out["traffic_state"] = TRAFFIC_511.get(p.get("state") or "")
        out["traffic_live"] = (p.get("state") or "") in TRAFFIC_LIVE
    return out


def card(r, t=None):
    """The small record a headline card needs."""
    return {**{k: r.get(k) for k in SLIM_KEYS}, "categories": list(r["categories"]),
            "n_countries": len(r["coverage"]["country"]), "n_core": r["coverage"]["tier"].get("1", 0),
            "recent": sum(1 for m in r["members"] if time.time() - m["published"] < 6 * 3600),
            "spark": spark(r["members"], time.time()), "you": t}


# ---------------------------------------------------------------- prices (survival)

def post_json(url, payload, timeout=30):
    if BW["block"]:
        raise DataCapReached(f"Data cap reached: {BW['why']}")
    req = Request(url, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "User-Agent": CFG["user_agent"]})
    with OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


BLS_FOOD = {"APU0000708111": "Eggs, grade A large, dozen", "APU0000709112": "Milk, whole, gallon",
            "APU0000702111": "Bread, white, pound", "APU0000703112": "Ground beef, pound",
            "APU0000706111": "Chicken, whole, pound", "APU0000711211": "Bananas, pound",
            "APU0000717311": "Coffee, ground, pound", "APU0000701312": "Rice, white, pound",
            "APU0000701111": "Flour, white, pound", "APU0000FF1101": "Chicken breast, boneless, pound",
            "APU000072610": "Electricity, per kWh", "APU000074714": "Gasoline, all types, gallon"}
AMMO = {"9mm Luger": "9mm-luger", "5.56 NATO": "5.56x45mm-nato", ".223 Remington": "223-remington",
        ".308 Winchester": "308-winchester", "7.62x39mm": "7.62x39mm", ".22 LR": "22-lr",
        "12 gauge": "12-gauge", ".45 ACP": "45-acp", ".380 ACP": "380-auto"}


def _money(s):
    m = re.search(r"\$?(\d+(?:\.\d+)?)", s or "")
    return float(m.group(1)) if m else None


def prices_cycle():
    """Fuel from AAA, food from BLS average prices, ammo from AmmoSeek (through Chrome).
    Each figure keeps its source and the date it was read."""
    p = profile()
    old = kv_get("prices", {})
    if not old.get("force") and old.get("at") and time.time() - old["at"] < CFG.get("prices_every_hours", 12) * 3600:
        return 0
    out = {"at": time.time(), "fuel": {}, "food": [], "ammo": [], "errors": []}

    def text_of(x):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", x)))

    # Fuel. AAA's page lists the current, yesterday, week, month and year-ago averages.
    for label, url in [("National", "https://gasprices.aaa.com/"),
                       (p.get("state") or "", "https://gasprices.aaa.com/?state=" +
                        next((a for a, s in US_ABBR.items() if s == p.get("state")), ""))]:
        if not label or url.endswith("="):
            continue
        try:
            t = text_of(fetch(url)[1])
            rows = {}
            for k in ("Current Avg.", "Yesterday Avg.", "Week Ago Avg.", "Month Ago Avg.", "Year Ago Avg."):
                m = re.search(re.escape(k) + r"\s+(\$[\d.]+)\s+(\$[\d.]+)\s+(\$[\d.]+)\s+(\$[\d.]+)", t)
                if m:
                    rows[k.replace(" Avg.", "").lower()] = [_money(x) for x in m.groups()]
            if rows:
                out["fuel"][label] = {"grades": ["Regular", "Mid-Grade", "Premium", "Diesel"], "rows": rows,
                                      "source": "AAA", "url": url}
        except Exception as e:
            out["errors"].append(f"AAA {label}: {e}"[:160])
    # Food. BLS average retail prices, national, monthly.
    try:
        j = post_json("https://api.bls.gov/publicAPI/v1/timeseries/data/", {"seriesid": list(BLS_FOOD)})
        for s in j.get("Results", {}).get("series", []):
            d = s.get("data", [])
            if not d:
                continue
            cur, prev = d[0], d[1] if len(d) > 1 else None
            yr = next((x for x in d if x["year"] == str(int(cur["year"]) - 1) and x["period"] == cur["period"]), None)
            out["food"].append({"item": BLS_FOOD.get(s["seriesID"], s["seriesID"]), "price": float(cur["value"]),
                                "month": f"{cur['periodName']} {cur['year']}",
                                "prev": float(prev["value"]) if prev else None,
                                "year_ago": float(yr["value"]) if yr else None,
                                "series": s["seriesID"], "source": "US Bureau of Labor Statistics"})
    except Exception as e:
        out["errors"].append(f"BLS: {e}"[:160])
    # Ammo. AmmoSeek builds its results in JavaScript, so this needs Chrome.
    if browser_bin():
        for cal, slug in AMMO.items():
            url = f"https://ammoseek.com/ammo/{slug}"
            t = browser_fetch(url, walled=False)
            if not t:
                out["errors"].append(f"AmmoSeek {cal}: no page")
                continue
            cpr = sorted(float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*¢\s*/\s*rd", text_of(t)))
            cpr = [x for x in cpr if x > 0]
            if cpr:
                out["ammo"].append({"caliber": cal, "low": cpr[0], "median": cpr[len(cpr) // 2],
                                    "listings": len(cpr), "url": url, "source": "AmmoSeek"})
    else:
        out["errors"].append("Ammo prices need Chrome or Chromium installed.")
    hist = old.get("hist", {})
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    for lab, f in out["fuel"].items():
        cur = f["rows"].get("current")
        if cur:
            hist.setdefault("fuel:" + lab, {})[day] = cur[0]
    for a in out["ammo"]:
        hist.setdefault("ammo:" + a["caliber"], {})[day] = a["median"]
    out["hist"] = {k: dict(sorted(v.items())[-90:]) for k, v in hist.items()}
    kv_set("prices", out)
    log(f"prices: fuel {len(out['fuel'])}, food {len(out['food'])}, ammo {len(out['ammo'])}")
    return 1


# ---------------------------------------------------------------- traffic (state 511 systems)

# States on the shared 511 platform whose list pages read from /List/GetData. Others link out.
TRAFFIC_511 = {"Georgia": "511ga.org", "Florida": "fl511.com", "Arizona": "az511.com", "Louisiana": "511la.org",
               "Wisconsin": "511wi.gov", "Pennsylvania": "511pa.com", "Connecticut": "ctroads.org",
               "Idaho": "511.idaho.gov", "Utah": "udottraffic.utah.gov", "Nevada": "nvroads.com",
               "New York": "511ny.org", "Virginia": "511virginia.org", "Minnesota": "511mn.org",
               "Indiana": "511in.org", "Ohio": "ohgo.com", "California": "quickmap.dot.ca.gov",
               "Texas": "drivetexas.org", "Alaska": "511.alaska.gov", "Maine": "newengland511.org",
               "New Hampshire": "newengland511.org", "Vermont": "newengland511.org",
               "Massachusetts": "mass511.com", "New Jersey": "511nj.org", "Maryland": "md511.maryland.gov",
               "North Carolina": "drivenc.gov", "South Carolina": "511sc.org", "Tennessee": "smartway.tn.gov",
               "Kentucky": "goky.ky.gov", "Alabama": "algotraffic.com", "Mississippi": "mdottraffic.com",
               "Arkansas": "idrivearkansas.com", "Missouri": "traveler.modot.org", "Iowa": "511ia.org",
               "Illinois": "gettingaroundillinois.com", "Michigan": "mdotjboss.state.mi.us/MiDrive/map",
               "Colorado": "cotrip.org", "New Mexico": "nmroads.com", "Oklahoma": "oktraffic.org",
               "Kansas": "kandrive.gov", "Nebraska": "511.nebraska.gov", "South Dakota": "sd511.org",
               "North Dakota": "travel.dot.nd.gov", "Montana": "mdt.mt.gov/travinfo", "Wyoming": "wyoroad.info",
               "Washington": "wsdot.com/travel/real-time", "Oregon": "tripcheck.com", "Hawaii": "goakamai.org",
               "West Virginia": "wv511.org", "Delaware": "deldot.gov/map", "Rhode Island": "dot.ri.gov/travel",
               "District of Columbia": "md511.maryland.gov", "Puerto Rico": "dtop.pr.gov"}
# Verified 2 Oct 2026: these answer the list data call. The rest are linked and covered by news.
TRAFFIC_LIVE = {"Alaska", "Arizona", "Connecticut", "Florida", "Georgia", "Idaho", "Louisiana", "Maine", "Nevada",
                "New Hampshire", "North Carolina", "Pennsylvania", "Utah", "Vermont", "Wisconsin"}
LIST_TYPES = [("traffic", "Incidents and closures"), ("construction", "Road work and construction"),
              ("specialevents", "Special events")]
ROAD_CLASS = [(re.compile(r"\bI-?\s?\d+\b|\bInterstate\b"), "Interstate"),
              (re.compile(r"\bUS[- ]?\d+\b|\bU\.S\. ?\d+\b"), "US highway"),
              (re.compile(r"\b(?:SR|S\.R\.|State Route|State Road|SH|HWY|Hwy|Highway|Route|RT|"
                          r"GA|FL|AZ|LA|WI|PA|CT|ID|UT|NV|NY|VA|MN|IN|OH|TX|CA|WIS)[- ]?\d+\b"), "State route")]


def ibi_rows(host, typ, cap=1500):
    f, x = fetch(f"https://{host}/list/events/{typ}")
    ty = re.search(r'data-typeidfriendlyurl="([^"]+)"', x)
    cols = re.findall(r'\{\s*data:\s*"(\w+)",\s*name:\s*"(\w+)"', x)
    if not cols:
        return None
    rows, start = [], 0
    while start < cap:
        q = {"columns": [{"data": None, "name": ""}] + [{"name": n, "s": True} for _, n in cols],
             "order": [{"column": 1, "dir": "asc"}], "start": start, "length": 100}
        _, y = fetch(f"https://{host}/List/GetData/{ty.group(1) if ty else typ}?query={quote(json.dumps(q))}&lang=en-US")
        j = json.loads(y)
        rows += j.get("data", [])
        start += 100
        if start >= (j.get("recordsFiltered") or 0):
            break
        time.sleep(0.5)
    return rows


def _ms(v):
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e11 else v
    m = re.search(r"/Date\((\d+)", str(v or ""))
    if m:
        return int(m.group(1)) / 1000
    return parse_dt(v) if isinstance(v, str) else None


def traffic_cycle():
    p = profile()
    st = p.get("state")
    host = TRAFFIC_511.get(st or "")
    if not host or st not in TRAFFIC_LIVE:
        return 0
    old = kv_get("traffic:" + st, {})
    if not old.get("force") and old.get("at") and time.time() - old["at"] < CFG.get("traffic_every_minutes", 15) * 60:
        return 0
    out = {"at": time.time(), "state": st, "host": host, "groups": {}, "error": ""}
    abbr = next((a for a, n in US_ABBR.items() if n == st), "")
    items, seen_ids = [], set()
    for typ, label in LIST_TYPES:
        try:
            rows = ibi_rows(host, typ)
        except Exception as e:
            out["error"] = f"{host} {typ}: {e}"[:200]
            continue
        if rows is None:
            continue
        for r in rows:
            rid = r.get("DT_RowId") or r.get("id")
            rs = str(r.get("state") or "").strip()
            if rid in seen_ids or (host == "newengland511.org" and rs and rs not in (st, abbr)):
                continue  # duplicates across lists, and the other two states on New England 511
            seen_ids.add(rid)
            road = clean(re.sub(r"<[^>]+>", " ", r.get("roadwayName") or ""))
            desc = clean(re.sub(r"<[^>]+>", " ", r.get("description") or ""))
            kind = clean(r.get("type") or r.get("eventSubType") or label)
            cls = next((c for rx, c in ROAD_CLASS if rx.search(road or desc[:60])), "Local road")
            text = f"{kind} {r.get('eventSubType') or ''} {desc[:120]}".lower()
            grp = "specialevents" if re.search(r"special event|\bevent\b", kind.lower()) else \
                "construction" if re.search(r"construct|work zone|road ?work|maintenance|paving|bridge work|"
                                            r"planned|scheduled", text) else "traffic"
            items.append({"id": rid, "group": grp, "road": road[:80], "class": cls, "type": kind,
                          "desc": desc[:400], "dir": r.get("direction") or "",
                          "county": r.get("county") or r.get("region") or "",
                          "closed": bool(r.get("isFullClosure")), "severity": r.get("severity") or "",
                          "start": _ms(r.get("startDate")), "end": _ms(r.get("endDate")),
                          "updated": _ms(r.get("lastUpdated")), "lanes": clean(r.get("laneDescription") or "")[:160],
                          "detour": clean(r.get("detourDescription") or "")[:200],
                          "url": f"https://{host}/map#{r.get('layerName', '')}-{r.get('DT_RowId', '')}"})
    order = {"Interstate": 0, "US highway": 1, "State route": 2, "Local road": 3}
    items.sort(key=lambda i: (not i["closed"], order[i["class"]], -(i["updated"] or 0)))
    for typ, label in LIST_TYPES:
        g = [i for i in items if i["group"] == typ]
        out["groups"][typ] = {"label": label, "items": g, "n": len(g), "closed": sum(1 for i in g if i["closed"])}
    kv_set("traffic:" + st, out)
    log(f"traffic {st}: " + ", ".join(f"{k} {v['n']}" for k, v in out["groups"].items()))
    return 1


# ================================================================ your AO
# Local outlets rarely reach the core list, and their stories rarely reach a second outlet.
# A news search lists the local TV stations, papers and public radio covering the reader's
# city, state and AO places: headline, outlet, time and link. The reader's statehouse newsroom
# is read too. Every AO event goes in the brief's AO section, whatever the bar.
# The search is Bing News since 2026-11-29: Bing News's robots.txt refuses its feeds (/rss), and Google's terms
# bar automated reads against robots.txt. Bing's feed is not refused (personal, non-commercial use).


def ao_queries(p):
    """Up to four searches: the city and AO places, six to a search, then the state."""
    near = [x for x in [(p.get("city") or "").strip()] + ao_places(p) if x]
    q = [" OR ".join(f'"{x}"' for x in near[k:k + 6]) for k in range(0, len(near), 6)][:3]
    st = p.get("state")
    if st:
        # A plain "Georgia" search brings the country's news too.
        q.append('"Washington state"' if st == "Washington" else
                 '"Georgia" -Tbilisi -Georgian -Kobakhidze -Caucasus' if st == "Georgia" else f'"{st}"')
    return q


def _day_ts(d):
    return datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=TZ).timestamp()


def gnews_items(q, max_age, days=1):
    """Reports from one news search (Bing News), each under its own outlet's name and linked to the outlet's page.
    Bing takes no date words: when:Nd is left to max_age, and a window's after:/before: are applied to what comes
    back (Bing lists recent stories, so an old window finds little; GDELT covers those). days is kept for callers.
    Bing's feed has no OR (it answers nothing for one) and gives 14 reports a search, so a search with ORs goes as
    one plain search for each choice, merged (bing_queries)."""
    lo = hi = None
    m = re.search(r"\s*after:(\d{4}-\d{2}-\d{2})", q)
    if m:
        lo, q = _day_ts(m.group(1)), q.replace(m.group(0), "")
    m = re.search(r"\s*before:(\d{4}-\d{2}-\d{2})", q)
    if m:
        hi, q = _day_ts(m.group(1)), q.replace(m.group(0), "")
    q = re.sub(r"\s*when:\d+d", "", q).strip()
    bg = adv_rules().get("bing") or {}       # the search advisor may make the fan smaller or slower (owner's choice)
    qs, checks, nots = bing_queries(q, int(bg.get("fan") or BING_FAN))
    out, seen = [], set()
    for k, one in enumerate(qs):
        if k:
            time.sleep(float(bg.get("gap") or BING_GAP))
        try:
            got = bing_items(one, max_age or 0)
        except Exception:
            if not k:
                raise           # the first search failing is the service failing: the revolver cools it
            break               # a later one: keep what the earlier searches found
        for a in got:
            hay = f"{a.get('title') or ''} {a.get('descr') or ''}".lower()
            if a["url"] in seen or any(not any(w in hay for w in g) for g in checks) or any(w in hay for w in nots):
                continue
            if (lo and a["published"] < lo) or (hi and a["published"] >= hi):
                continue
            seen.add(a["url"])
            h = urlparse(a["url"])
            a["extra"] = {"via": "ao", "outlet_url": f"{h.scheme}://{h.netloc}/" if h.netloc else ""}
            out.append(a)
    out.sort(key=lambda a: -a["published"])
    return out


BING_FAN, BING_GAP = 12, 1.0    # plain searches one OR search may become, and the seconds between them


def bing_queries(q, fan=BING_FAN):
    """(searches, checks, nots): a search written with ORs and brackets, as Piquet writes them for every service,
    made into plain searches Bing answers (2026-12-01: its feed answers nothing for OR, and | or a lower-case or
    reads as AND). One search for each choice of the OR group with the most choices, or for each combination when
    there are no more than fan of them; the words outside any OR go in every one. checks: the other OR groups, one
    of whose words a report's headline or summary must carry; nots: words (from -word) none may carry."""
    toks = re.findall(r'-?"[^"]*"|[()]|[^\s()]+', q)
    items, depth, cur = [], 0, []
    for t in toks:              # top-level items: a bracketed group (its tokens) or a single token
        if t == "(":
            depth += 1
            if depth == 1:
                cur = []
                continue
        elif t == ")" and depth:
            depth -= 1
            if not depth:
                items.append(cur)
                continue
        if depth:
            if t not in "()":
                cur.append(t)
        elif t not in "()":
            items.append(t)
    if depth and cur:
        items.append(cur)

    def alts(toks_):
        out, one = [], []
        for t in toks_:
            if t == "OR":
                out.append(" ".join(one))
                one = []
            else:
                one.append(t)
        out.append(" ".join(one))
        return [x for x in out if x]
    groups, k = [], 0
    while k < len(items):       # a top-level run "a OR b OR c" is one group, as a bracketed one is
        it = items[k]
        g = alts(it) if isinstance(it, list) else [it]
        while k + 2 < len(items) and items[k + 1] == "OR":
            nxt = items[k + 2]
            g += alts(nxt) if isinstance(nxt, list) else [nxt]
            k += 2
        if g and g != ["OR"]:
            groups.append(g)
        k += 1
    fixed = [g[0] for g in groups if len(g) == 1]
    nots = [w.lstrip("-").strip('"').lower() for w in fixed if w.startswith("-") and len(w) > 1]
    ors = [g for g in groups if len(g) > 1]
    if not ors:
        return [" ".join(fixed) or q], [], nots
    n = 1
    for g in ors:
        n *= len(g)
    if n <= fan:
        combos = [[]]
        for g in ors:
            combos = [c + [x] for c in combos for x in g]
        return [" ".join(c + fixed) for c in combos], [], nots
    big = max(ors, key=len)
    word = lambda x: x.strip('"').rstrip("*").lower()
    checks = [[word(x) for x in g] for g in ors if g is not big]
    return [" ".join([x] + fixed) for x in big[:fan]], checks, nots


def gnews_resolve(u):
    """The outlet's own address behind a search link. Bing's links are the outlet's own; an old Bing News link
    kept from before 2026-11-29 is not followed (its robots.txt refuses), so it gives ""."""
    return "" if "news.google.com" in (u or "") else u


BING = "https://www.bing.com/news/search?"


def bing_items(q, max_age):
    """Reports from one Bing News search. Fewer than Google's, but each links to the outlet's own
    page and carries a summary, so the AO events they join get a real link and a few sentences."""
    _, raw, _ = fetch_bytes(BING + urlencode({"q": q, "format": "rss", "count": 100}), 3_000_000)
    out = []
    for b in re.findall(r"<item>(.*?)</item>", raw.decode("utf-8", "replace"), re.S):
        link, title, ts = _tag(b, "link"), html_text(_tag(b, "title")), parse_dt(_tag(b, "pubDate"))
        url = parse_qs(urlparse(link).query).get("url", [link])[0]
        outlet = re.sub(r"\s+on MSN$", "", _tag(b, "News:Source")).strip()
        if not (url.startswith("http") and title and ts and outlet) or ts < max_age:
            continue
        descr = html_text(_tag(b, "description"))
        out.append({"id": hashlib.sha1(url.encode()).hexdigest()[:16], "url": url, "source": outlet,
                    "title": title, "descr": descr, "lede": descr or title, "body": "", "section": "",
                    "published": ts, "fetched": 0, "est": 0, "tier": 2, "extra": {"via": "ao"}})
    return out


# Think tanks and conflict monitors whose new reports the brief's Analysis section lists. Those whose pages Piquet may
# not read (NO_FETCH_HOSTS) are found by search headline only: title, date and link.
ANALYSIS_SEARCH = (("acleddata.com", "ACLED"), ("rusi.org", "RUSI"), ("iiss.org", "IISS"))
ANALYSIS_DOMAINS = {"acleddata.com": "ACLED", "rusi.org": "RUSI", "iiss.org": "IISS", "understandingwar.org": "ISW",
                    "criticalthreats.org": "Critical Threats", "crisisgroup.org": "Crisis Group", "csis.org": "CSIS", "bellingcat.com": "Bellingcat",
                    "longwarjournal.org": "Long War Journal", "warontherocks.com": "War on the Rocks", "insightcrime.org": "InSight Crime",
                    "ctc.westpoint.edu": "CTC Sentinel", "smallwarsjournal.com": "Small Wars Journal", "uscc.gov": "USCC"}


_OFFICIAL = {"at": None, "data": {}}


def official_file():
    """official-reports.json: official assessments copied by hand, each chapter's key findings with its page, read again
    whenever it changes on disk; {} if none."""
    path = fact_path("official-reports.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _OFFICIAL["at"]:
            with open(path, encoding="utf-8") as f:
                _OFFICIAL.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _OFFICIAL.update(at=None, data={})
    return _OFFICIAL["data"]


def official_for(theater="", command=""):
    """The chapters of each official report that cover a theater or a command (or every chapter with neither named),
    newest report first: [{report fields, "chapters": [...]}], each chapter with a link straight to its page."""
    out = []
    for r in sorted(official_file().get("reports") or [], key=lambda r: r.get("published", ""), reverse=True):
        chs = [dict(c, url=f"{r['url']}#page={c['page']}") for c in r.get("chapters") or []
               if (not theater and not command) or (theater and theater in (c.get("theaters") or [])) or (command and command in (c.get("commands") or []))]
        if chs:
            out.append({k: v for k, v in r.items() if k != "chapters"} | {"chapters": chs})
    return out


def official_view(theater="", command=""):
    """What a theater's or command's Official assessments section shows: the reports' chapters that cover it, and for a
    theater the USCC research items that name its countries."""
    more = []
    if theater:
        from piquet.warroom import theaters_all  # imported when called: defined later
        t = next((x for x in theaters_all() if x.get("id") == theater), None)
        if t:
            more = uscc_for(t.get("countries") or [])
    return {"reports": official_for(theater, command), "more": more, "budget": budget_for(command)}


def budget_for(command=""):
    """A command's share of the newest budget request (the Pacific Deterrence Initiative for INDOPACOM): each category
    by year, linked to its table page and the dated archive copy; None for other commands."""
    from piquet.balance import budget_latest  # imported when called: defined later
    b = budget_latest()
    p = (b or {}).get("pdi")
    if not command or not p or command not in p.get("commands", []):
        return None
    d = b["docs"]["pdi"]
    return {"fy": b["fy"], "title": d["title"], "url": f"{d['url']}#page={p['pdf']}", "archive": f"{d['archive']}#page={p['pdf']}",
            "archived": d["archived"], "where": p["where"], "years": p["years"], "categories": p["categories"], "total": p["total"],
            "components": p["components"], "comp_url": f"{d['archive']}#page={p['comp_pdf']}", "note": b.get("note", "")}


# The U.S.-China Economic and Security Review Commission's research list (official, a legislative branch commission;
# robots.txt allows it): its first two pages read once a week, 3 s apart. Each item is kept as an analysis article
# (the brief's Analysis section) and shown under Official assessments on the theaters whose countries it names.
USCC_RESEARCH = "https://www.uscc.gov/research"
USCC_EVERY = 7 * 86400
USCC_KEEP = 120


def uscc_parse(page):
    """[{url, title, ts, type, excerpt, tags}] from a page of USCC's research list."""
    out = []
    for blk in re.split(r'<div class="views-row">', page)[1:]:
        a = re.search(r'<div class="views-field-title">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            continue
        d = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})', blk)
        ty = re.search(r'<div class="views-field-type[^"]*">\s*(.*?)\s*</div>', blk, re.S)
        ex = re.search(r'<div class="views-field-search-api-excerpt">(.*?)</div>', blk, re.S)
        tags = re.findall(r"<li>(.*?)</li>", (re.search(r'<div class="views-field-field-tags">(.*?)</div>', blk, re.S) or [None, ""])[1] or "")
        clean = lambda x: html.unescape(re.sub(r"<[^>]+>|\s+", " ", x or "")).strip()
        try:
            ts = datetime.fromisoformat(d.group(1)).replace(hour=12, tzinfo=TZ).timestamp() if d else 0
        except ValueError:
            ts = 0
        url = a.group(1) if a.group(1).startswith("http") else "https://www.uscc.gov" + a.group(1)
        out.append({"url": url, "title": clean(a.group(2)), "ts": ts, "type": clean(ty.group(1)) if ty else "",
                    "excerpt": clean(ex.group(1))[:600] if ex else "", "tags": [clean(t) for t in tags]})
    return out


def uscc_research(force=False):
    """Read USCC's research list when a week has passed (or when forced); returns how many items are new."""
    st = kv_get("uscc_research") or {}
    if not force and time.time() - (st.get("at") or 0) < USCC_EVERY:
        return 0
    items = []
    for i in range(2):
        _, raw, _ = fetch_bytes(USCC_RESEARCH + (f"?page={i}" if i else ""), limit=2_000_000)
        items += uscc_parse(raw.decode("utf-8", "replace"))
        if i == 0:
            time.sleep(3)
    if not items:
        raise ValueError("USCC's research list was not found on the page.")
    known = {x["url"] for x in st.get("items") or []}
    new = list({x["url"]: x for x in items if x["url"] not in known}.values())
    keep = {x["url"]: x for x in (st.get("items") or []) + items}
    kv_set("uscc_research", {"at": time.time(), "items": sorted(keep.values(), key=lambda x: -(x["ts"] or 0))[:USCC_KEEP]})
    arts = [{"id": hashlib.sha1(x["url"].encode()).hexdigest()[:16], "url": x["url"], "source": "USCC", "title": x["title"], "descr": x["excerpt"],
             "lede": x["excerpt"] or x["title"], "body": "", "section": "", "published": x["ts"] or time.time(), "fetched": 0, "est": 0, "tier": 1,
             "extra": {"via": "analysis", "outlet_url": "https://www.uscc.gov/", "kind": x["type"]}} for x in new]
    if arts:
        with db() as c:
            save_articles(c, arts)
    return len(new)


def uscc_for(words):
    """USCC research items whose title or summary names one of the words (a theater's countries), newest first."""
    rx = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words if len(w) > 2) + r")\b") if any(len(w) > 2 for w in words) else None
    if not rx:
        return []
    return [x for x in (kv_get("uscc_research") or {}).get("items") or [] if rx.search(x["title"] + " " + x["excerpt"])][:8]


def analysis_search(hours=48):
    """New reports from the sites read by headline only, through Bing News (site: searches). Kept as headline-only
    articles under the outlet's name, marked as analysis. Returns how many."""
    try:
        uscc_research()
    except DataCapReached:
        raise
    except Exception as e:
        log(f"analysis: USCC research list: {e}")
    arts = []
    for dom, name in ANALYSIS_SEARCH:
        try:
            for a in gnews_items(f"site:{dom}", time.time() - hours * 3600, days=max(1, round(hours / 24))):
                a["source"] = name
                a["extra"] = {"via": "analysis", "outlet_url": f"https://{dom}/"}
                arts.append(a)
        except DataCapReached:
            raise
        except Exception as e:
            log(f"analysis search {name}: {e}")
        time.sleep(2)
    if arts:
        with db() as c:
            save_articles(c, arts)
    return len(arts)


def ao_cycle():
    """Searches for the reader's AO, plus their statehouse newsroom. Fails only when every search did."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    p = profile()
    try:
        n_an = analysis_search()
    except DataCapReached:
        raise
    except Exception as e:
        n_an = 0
        log(f"analysis search: {e}")
    qs = ao_queries(p)
    if not qs:
        return n_an
    max_age = time.time() - 36 * 3600
    arts, errs = [], []
    for q in qs:
        for fn in (gnews_items, bing_items):
            try:
                arts += fn(q, max_age)
            except Exception as e:
                errs.append(f"{fn.__name__.split('_')[0]}: {e}"[:120])
            time.sleep(2)
    if errs and len(errs) == 2 * len(qs):
        raise RuntimeError("every AO search failed: " + errs[0])
    room = POL_STATES.get(p.get("state") or "")
    if room:
        u = usage_cfg()
        c = db()
        seen = {r[0] for r in c.execute("SELECT url FROM seen WHERE ts>=?", (time.time() - 7 * 86400,))}
        try:
            stats, got, done, _ = crawl_source({"name": room[1], "domains": [room[0]], "seeds": [f"https://{room[0]}/"],
                                                "tier": 1, "country": "US", "max_articles": u["per_site"],
                                                "keep_headlines": u["keep_headlines"],
                                                "headlines_only": u["headlines_only"]}, seen)
            with c:
                c.executemany("INSERT OR REPLACE INTO seen VALUES(?,?,?)", [(x, time.time(), ok) for x, ok in done])
            arts += got
        except Exception as e:
            errs.append(f"{room[1]}: {e}"[:120])
    with db() as c:
        save_articles(c, arts)
    log(f"ao: {len(arts)} reports from {len({a['source'] for a in arts})} outlets"
        + (f", {len(errs)} errors: {errs[0]}" if errs else ""))
    return len(arts)


def ao_hazards(p, start):
    """NOAA warnings, wildfires, quakes and incidents from the CIP inside the reader's radius,
    newest first, that are in this window or still current."""
    out = []
    for i in cip_view(p).get("near", []):
        ts = float(i.get("ts") or 0)
        if ts and ts < start - 24 * 3600:
            continue
        name = i["title"] if (i.get("title") or "").strip().lower() not in ("", "unknown") else (i.get("type") or i["layer"])
        out.append({"title": name, "kind": i.get("type") or i["kind"], "km": i.get("km"), "ts": ts, "layer": i.get("layer", ""),
                    "url": (i.get("links") or [""])[0] if isinstance(i.get("links"), list) else ""})
    return out[:6]


# What this file adds, for `from piquet.pages import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
