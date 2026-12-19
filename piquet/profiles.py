"""Profiles: what Piquet keeps about one person, company, group or agency, from records, searches and what it
already holds, with the cork board and notes.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, csv, gzip, hashlib, html, io, json, math, os, re, secrets, shutil, socket, sqlite3, subprocess, tempfile, threading, time, traceback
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
from piquet.traces import *  # noqa: F401,F403
from piquet.fingerprints import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ profiles
# A profile is what Piquet keeps about one person, company, group or agency the reader looks up: the
# details that tell it from others of the same name, a time frame, and what Piquet already holds
# that names it. (A dossier is something else: a subscription that sends briefs to a phone.)
# Plain rules only: word runs and word lists, no AI.

ENTITY_KINDS = {
    "group": ["nonprofit", "political committee", "union", "party", "armed group", "government body", "movement", "other"],
    "agency": ["sheriff's office", "police", "county commission", "school board", "state agency", "federal agency", "other"],
}
# key, label, shape (text, list, year, pick), and what is shown for it. "detail": used to tell it from others.
ENTITY_FORMS = {
    "person": {"label": "Person", "fields": [
        ("name", "Name", "text", False), ("aliases", "Other names", "list", False), ("role", "Role or title", "text", True),
        ("org", "Organization", "text", True), ("place", "Place", "text", True), ("born", "Birth year", "year", False),
        ("linked", "Linked people", "list", True), ("website", "Website", "text", False)]},
    "company": {"label": "Company", "fields": [
        ("name", "Name", "text", False), ("aliases", "Former names", "list", False), ("brands", "Brands", "list", True),
        ("ticker", "Ticker", "text", False), ("website", "Website", "text", True), ("parent", "Parent", "text", True),
        ("industry", "Industry", "text", True), ("hq", "Headquarters", "text", True), ("people", "Executives", "list", True)]},
    "group": {"label": "Group", "fields": [
        ("name", "Name", "text", False), ("aliases", "Other names", "list", False), ("abbrevs", "Abbreviations", "list", False),
        ("kind", "Kind", "pick", False), ("region", "Country or region", "text", True), ("people", "Leaders or members", "list", True),
        ("linked", "Linked groups", "list", True), ("website", "Website", "text", False)]},
    "agency": {"label": "Agency", "fields": [
        ("name", "Name", "text", False), ("aliases", "Other names", "list", False), ("kind", "Kind", "pick", False),
        ("county", "County", "text", True), ("state", "State", "text", True), ("leader", "Led by", "text", True),
        ("website", "Website", "text", False)]},
}
FRAME_PRESETS = (7, 30, 90, 365, 730)


def entity_get(eid):
    r = db().execute("SELECT data FROM entities WHERE id=?", (eid,)).fetchone()
    return json.loads(r[0]) if r else None


def entity_put(e):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO entities VALUES(?,?,?)", (e["id"], e["created"], json.dumps(e)))


def frame_clean(b, cur=None):
    """A time frame: all time, a preset number of days back, or a custom range of two dates."""
    b = b if isinstance(b, dict) else {}
    cur = cur or {"mode": "all"}
    mode = b.get("mode", cur.get("mode"))
    if mode == "preset":
        days = as_int(b.get("days", cur.get("days")), 0)
        if days not in FRAME_PRESETS:
            raise ValueError("Pick one of the presets, or a custom range.")
        return {"mode": "preset", "days": days}
    if mode == "custom":
        out = {}
        for k in ("from", "to"):
            v = str(b.get(k, cur.get(k)) or "")
            try:
                out[k] = datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d")
            except ValueError:
                raise ValueError("A custom range needs two dates, like 2024-05-10 to 2025-05-10.")
        if out["from"] > out["to"]:
            raise ValueError("The range ends before it starts.")
        return {"mode": "custom", **out}
    return {"mode": "all"}


def frame_range(f, now=None):
    """The frame as (from, to) timestamps."""
    now = now or time.time()
    if f.get("mode") == "preset":
        return now - f["days"] * 86400, now
    if f.get("mode") == "custom":
        a = datetime.strptime(f["from"], "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
        z = datetime.strptime(f["to"], "%Y-%m-%d").replace(tzinfo=TZ).timestamp() + 86399
        return a, z
    return 0.0, now + 86400


def frame_label(f):
    return {"preset": lambda: {365: "Last year", 730: "Last 2 years"}.get(f.get("days"), f"Last {f.get('days')} days"),
            "custom": lambda: f"{f.get('from')} to {f.get('to')}"}.get(f.get("mode"), lambda: "All time")()


def _lines(v, n=12):
    if isinstance(v, str):
        v = re.split(r"[\n;]+|,\s+(?=[A-Z])", v) if "\n" in v or ";" in v else v.split(",")
    return [x for x in dict.fromkeys(clean(str(i))[:80] for i in (v or [])) if x][:n]


def entity_clean(b, cur=None):
    """A profile from the form: the type's fields, the 'not this one' marks and the time frame."""
    cur = cur or {}
    typ = b.get("type", cur.get("type"))
    if typ not in ENTITY_FORMS:
        raise ValueError("Pick person, company, group or agency.")
    d = {}
    for key, label, shape, _ in ENTITY_FORMS[typ]["fields"]:
        v = b.get(key, (cur.get("d") or {}).get(key) if cur.get("type") == typ else None)
        if shape == "list":
            d[key] = _lines(v)
        elif shape == "year":
            y = as_int(v, 0)
            d[key] = y if 1000 <= y <= datetime.now().year else 0
        elif shape == "pick":
            d[key] = v if v in ENTITY_KINDS.get(typ, []) else ""
        else:
            d[key] = clean(str(v or ""))[:120]
    if not d["name"]:
        raise ValueError("A profile needs a name.")
    marks = _lines(b.get("not_this", cur.get("not_this")), 30)
    wd = b.get("wikidata", cur.get("wikidata"))
    wd = {k: clean(str(wd.get(k) or ""))[:200] for k in ("id", "label", "description")} if isinstance(wd, dict) and re.fullmatch(r"Q\d+", str(wd.get("id") or "")) else None
    return {"type": typ, "d": d, "not_this": marks, "wikidata": wd,
            "frame": frame_clean(b.get("frame"), cur.get("frame")) if "frame" in b or cur.get("frame") else {"mode": "all"}}


def entity_save(b):
    cur = entity_get(b["id"]) if b.get("id") else None
    if b.get("id") and not cur:
        raise LookupError("No such profile")
    if cur and set(b) <= {"id", "frame", "keep"}:
        if "frame" in b:
            cur["frame"] = frame_clean(b.get("frame"), cur.get("frame"))
        if "keep" in b:
            cur["keep"] = keep_clean(b["keep"], cur.get("keep"))
        cur["updated"] = time.time()
        entity_put(cur)
        return cur
    new = entity_clean(b, cur)
    e = dict(cur or {"id": "p" + secrets.token_hex(5), "created": time.time()}, **new, updated=time.time())
    if "keep" in b:
        e["keep"] = keep_clean(b["keep"], e.get("keep"))
    if cur and entity_query(cur) != entity_query(e):
        # Other words find other articles: the frame is searched afresh.
        e["covered"] = []
    entity_put(e)
    record("profile", e["d"]["name"][:60], "info", f"Profile {'changed' if cur else 'started'}: {e['d']['name']}")
    return e


def keep_clean(k, cur=None):
    """Keep updated: on or off, and the dossiers its new reports go to."""
    k = k if isinstance(k, dict) else {}
    cur = dict(cur or {})
    ids = {d["id"] for d in dossiers()}
    cur["on"] = bool(k.get("on", cur.get("on")))
    cur["dossiers"] = [x for x in (k.get("dossiers") if isinstance(k.get("dossiers"), list) else cur.get("dossiers") or []) if x in ids][:20]
    if cur["on"] and not cur.get("last"):
        cur["last"] = time.time()
    return cur


def entity_names(e):
    """Every name the news might use for it. Abbreviations are matched as written, the rest in any case."""
    d = e["d"]
    loose = [d["name"]] + list(d.get("aliases") or []) + list(d.get("brands") or [])
    return [x for x in dict.fromkeys(loose) if len(x) >= 3], [x for x in d.get("abbrevs") or [] if len(x) >= 2]


def entity_details(e):
    """The words that set this one apart from others of the name: role, organization, place and the like."""
    d, out = e["d"], []
    for key, label, shape, detail in ENTITY_FORMS[e["type"]]["fields"]:
        if not detail:
            continue
        for v in (d.get(key) if shape == "list" else [d.get(key)]):
            v = str(v or "")
            if key == "website":
                v = re.sub(r"^(?:https?://)?(?:www\.)?", "", v).split("/")[0]
            names = [n.lower() for n in [d["name"]] + list(d.get("aliases") or [])]
            if len(v) >= 3 and not any(v.lower() in n for n in names):
                out.append((label, v))
    return out


def _near(text, spans, term, win=300):
    """Whether the term, as a whole word or phrase, stands within win characters of a name. 'Reno' is
    not in 'renovation'."""
    for m in re.finditer(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I):
        if any(a - win <= m.start() <= z + win for a, z in spans):
            return True
    return False


def entity_rule(e, title, text, searched=False):
    """One article against one profile. Returns None when it is not about it, else a dict: group 'about'
    (the name in the headline or opening), 'mentions', or 'maybe' (the name alone, when details were given
    and none shows near it), the score and why. A 'not this one' mark near the name rules it out."""
    loose, abbr = entity_names(e)
    whole = title + " . " + text
    spans = []
    for n in loose:
        spans += [m.span() for m in re.finditer(r"(?<!\w)" + re.escape(n) + r"(?!\w)", whole, re.I)]
    for n in abbr:
        spans += [m.span() for m in re.finditer(r"(?<![\w])" + re.escape(n) + r"(?![\w])", whole)]
    if not spans:
        return None
    for mark in e.get("not_this") or []:
        if len(mark) >= 3 and not any(mark.lower() in n.lower() for n in loose) and _near(whole, spans, mark, 120):
            return None
    tlen = len(title) + 3
    in_head = any(a < tlen for a, _ in spans)
    in_open = any(tlen <= a < tlen + 240 for a, _ in spans)
    details = entity_details(e)
    near = [lab + ": " + v for lab, v in details if _near(whole, spans, v)]
    far = [v for lab, v in details if (lab + ": " + v) not in near and re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", whole, re.I)]
    multi = any(" " in whole[a:z].strip() for a, z in spans)
    if searched and not near:
        # The search asked for one of its details in the article, so one is there even when the headline lacks it.
        near = ["a detail, in the article"]
    sure = bool(near) or not details or (multi and e["type"] != "person")
    kind = ("about" if in_head or in_open else "mentions") if sure else "maybe"
    why = ["the name in the headline"] if in_head else ["the name in the opening"] if in_open else ["the name in the text"]
    why += ["with " + ", ".join(near[:3])] if near else (["no detail near the name"] if details and kind == "maybe" else [])
    return {"kind": kind, "score": round(3 * in_head + 2 * in_open + len(near) + 0.3 * len(far) + min(len(spans), 5) * 0.2, 1),
            "why": " ".join(why), "near": near}


def entity_held(e, limit=200):
    """What names the profile in its time frame: what Piquet already holds (downloads nothing), and what
    the profile's own searches found, each placed About them, Mentions them or Maybe. Articles marked
    Not them are left out."""
    lo, hi = frame_range(e.get("frame") or {})
    loose, abbr = entity_names(e)
    out = {"about": [], "mentions": [], "maybe": []}
    gone = set(e.get("excluded") or [])
    seen_u, seen_t = set(), set()

    def put(item, r):
        tk = (item["source"].lower(), re.sub(r"\W+", " ", item["title"].lower()).strip())
        if item["url"] in gone or item["url"] in seen_u or tk in seen_t:
            return
        seen_u.add(item["url"])
        seen_t.add(tk)
        out[r["kind"]].append(dict(item, score=r["score"], why=r["why"]))

    # SQLite's lower() folds ASCII letters only, so the terms are folded the same way.
    fold = lambda x: "".join(c.lower() if c.isascii() else c for c in x)
    terms = list(dict.fromkeys(fold(n) for n in loose + abbr))[:10]
    rows = []
    if terms:
        blob = "lower(title||' '||coalesce(descr,'')||' '||coalesce(lede,'')||' '||coalesce(body,''))"
        rows = db().execute(f"SELECT url, source, title, descr, lede, body, published FROM articles WHERE published BETWEEN ? AND ? AND ("
                            + " OR ".join(f"instr({blob}, ?)>0" for _ in terms) + ") ORDER BY published DESC LIMIT 4000",
                            [lo, hi] + terms).fetchall()
    for url, source, title, descr, lede, body, pub in rows:
        text = clean(" ".join(x for x in (lede, descr, (body or "")[:6000]) if x))
        r = entity_rule(e, clean(title or ""), text)
        if r:
            put({"url": url, "source": source, "title": clean(title or ""), "published": pub, "via": "held"}, r)
    found = 0
    if e.get("id"):
        for (d,) in db().execute("SELECT data FROM entity_docs WHERE entity=? AND published BETWEEN ? AND ? ORDER BY published DESC LIMIT 4000",
                                 (e["id"], lo, hi)):
            x = json.loads(d)
            found += 1
            r = entity_rule(e, x["title"], "", searched=x.get("must", False))
            if r is None:
                # The search matched its text; the headline does not carry the name.
                if any(m.lower() in x["title"].lower() for m in e.get("not_this") or [] if len(m) >= 3):
                    continue
                sure = x.get("must") or not entity_details(e)
                r = {"kind": "mentions" if sure else "maybe", "score": 0.5 if sure else 0.2,
                     "why": "the name in the article, not the headline" + ("" if sure else ", no detail found")}
            put({"url": x["url"], "source": x["source"], "title": x["title"], "published": x["published"], "via": x.get("via", "search")}, r)
    for k in out:
        out[k].sort(key=lambda x: (-x["score"], -x["published"]))
        out[k] = out[k][:limit]
    return dict(out, scanned=len(rows), found=found)


# ---------------------------------------------------------------- news searches
# A profile's news beyond what Piquet holds: GDELT's article search and Bing News, over the profile's
# time frame, split into windows so each search returns what it holds. What was searched is kept, so a
# wider frame searches only the part not yet covered. GDELT's search reaches back to 2017; before that
# only what Piquet holds counts.
GDELT_START = datetime(2017, 1, 1, tzinfo=TZ).timestamp()
ENT_GDELT_MB, ENT_GN_MB = 0.25 + REQ_MB, 0.15 + REQ_MB
ENT_MAX_SEARCHES = 24     # windows a run searches, newest first; the rest wait for the next Refresh
ENT_MAX_DOCS = 3000
ENT_PUSH_MAX = 5


def spans_merge(sp):
    out = []
    for a, z in sorted(sp):
        if out and a <= out[-1][1] + 60:
            out[-1][1] = max(out[-1][1], z)
        else:
            out.append([a, z])
    return out


def entity_gaps(e, now=None):
    """The parts of the time frame no search has covered yet, newest first, from 2017 on."""
    now = now or time.time()
    lo, hi = frame_range(e.get("frame") or {}, now)
    return list(reversed(spans_gaps(max(lo, GDELT_START), min(hi, now), e.get("covered") or [])))


def spans_gaps(lo, hi, covered):
    """The parts of lo..hi the covered spans leave out, oldest first, skipping slivers under 10 minutes."""
    if hi <= lo:
        return []
    gaps, at = [], lo
    for a, z in spans_merge(covered):
        if z <= at or a >= hi:
            continue
        if a > at:
            gaps.append([at, min(a, hi)])
        at = max(at, z)
    if at < hi:
        gaps.append([at, hi])
    return [g for g in gaps if g[1] - g[0] > 600]


def entity_windows(gaps):
    """The searches the gaps take: windows of a month across a year or less, a quarter beyond, newest first."""
    total = sum(z - a for a, z in gaps)
    step = (31 if total <= 370 * 86400 else 92) * 86400
    out = []
    for a, z in gaps:
        t = z
        while t > a:
            out.append([max(a, t - step), t])
            t -= step
    return out


def entity_plan(e, now=None):
    """What a Refresh would search: the windows this run takes, how many wait, and the megabytes."""
    w = entity_windows(entity_gaps(e, now))
    run = w[:ENT_MAX_SEARCHES]
    local = e["type"] == "agency" or bool(entity_local(e))
    return {"windows": run, "waiting": len(w) - len(run), "gdelt": len(run), "gnews": len(run),
            "mb": round(len(run) * (ENT_GDELT_MB + ENT_GN_MB) * FRAMING, 2), "local": local,
            "before_2017": frame_range(e.get("frame") or {}, now)[0] < GDELT_START}


def entity_local(e):
    """Where an agency or an AO place is, for a local search: its county and state."""
    d = e["d"]
    return " ".join(f'"{x}"' for x in (d.get("county"), d.get("state")) if x) if e["type"] == "agency" else ""


def entity_query(e):
    """The search words: its names, a detail the article must carry when the name alone is common, and its
    Not this one marks left out."""
    loose, abbr = entity_names(e)
    names = list(dict.fromkeys(loose + abbr))[:6]
    det = [v for _, v in entity_details(e)][:4]
    # A person's name is shared by many: the article must name one of their details too.
    must = det if e["type"] == "person" and det else []
    nots = [m for m in e.get("not_this") or [] if len(m) >= 3][:4]
    return names, must, nots


def gdelt_range_url(names, must, nots, a, z, n=250):
    q = " OR ".join(f'"{w}"' for w in names)
    q = f"({q})" if len(names) > 1 else q
    if must:
        q += " (" + " OR ".join(f'"{w}"' for w in must) + ")" if len(must) > 1 else f' "{must[0]}"'
    q += "".join(f' -"{w}"' for w in nots) + " sourcelang:english"
    f = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{GDOC}?query={quote(q)}&mode=artlist&format=json&sort=datedesc&maxrecords={n}&startdatetime={f(a)}&enddatetime={f(z)}"


def gnews_range_q(names, must, nots, a, z, local=""):
    q = " OR ".join(f'"{w}"' for w in names)
    if must:
        q = f"({q}) ({' OR '.join(chr(34) + w + chr(34) for w in must)})"
    q += "".join(f' -"{w}"' for w in nots) + (f" {local}" if local else "")
    d = lambda t: datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d")
    # Read back by gnews_items, which applies the window to Bing's results (before: leaves out its day).
    return q + f" after:{d(a - 86400)} before:{d(z + 86400)}"


def entity_docs_put(eid, docs):
    with db() as c:
        for x in docs:
            c.execute("INSERT OR IGNORE INTO entity_docs VALUES(?,?,?,?)", (eid, x["url"], x["published"], json.dumps(x)))
        n = c.execute("SELECT COUNT(*) FROM entity_docs WHERE entity=?", (eid,)).fetchone()[0]
        if n > ENT_MAX_DOCS:
            c.execute("DELETE FROM entity_docs WHERE entity=? AND url IN (SELECT url FROM entity_docs WHERE entity=? ORDER BY published LIMIT ?)",
                      (eid, eid, n - ENT_MAX_DOCS))


def entity_search(eid, windows=None):
    """Search GDELT and Bing News over the windows a Refresh takes (or the ones given), keep what they
    find, and mark those windows covered. Returns how many new articles came in."""
    e = entity_get(eid)
    if not e:
        return 0
    names, must, nots = entity_query(e)
    if not names:
        return 0
    windows = windows if windows is not None else entity_plan(e)["windows"]
    local = entity_local(e)
    have = {u for (u,) in db().execute("SELECT url FROM entity_docs WHERE entity=?", (eid,))}
    new, done = [], []
    for a, z in windows:
        got, ok = [], False
        try:
            for x in gdoc_get(gdelt_range_url(names, must, nots, a, z)) or []:
                try:
                    ts = datetime.strptime(x.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
                except ValueError:
                    continue
                got.append({"url": x.get("url"), "source": x.get("domain") or host_of(x.get("url") or ""), "title": clean(x.get("title") or ""),
                            "published": ts, "via": "gdelt", "country": x.get("sourcecountry") or "", "must": bool(must), "found": time.time()})
            ok = True
        except (PullStopped, DataCapReached):
            raise
        except Exception as ex:
            log(f"profile {e['d']['name']}: GDELT search failed: {ex}")
        try:
            for x in gnews_items(gnews_range_q(names, must, nots, a, z, local), 0, days=None):
                got.append({"url": x["url"], "source": x["source"], "title": x["title"], "published": x["published"], "via": "gnews",
                            "must": bool(must), "found": time.time()})
            ok = True
        except (PullStopped, DataCapReached):
            raise
        except Exception as ex:
            log(f"profile {e['d']['name']}: Bing News search failed: {ex}")
        fresh = [x for x in got if x["url"] and x["title"] and x["url"] not in have and a - 86400 <= x["published"] <= z + 86400]
        have |= {x["url"] for x in fresh}
        new += fresh
        if ok:
            done.append([a, z])
    entity_docs_put(eid, new)
    e = entity_get(eid) or e
    e["covered"] = spans_merge((e.get("covered") or []) + done)
    e["searched"] = time.time()
    entity_put(e)
    record("profile", e["d"]["name"][:60], "ok", f"Profile searched: {e['d']['name']}, {len(new)} new article{'s' if len(new) != 1 else ''}"
           + f" over {len(done)} window{'s' if len(done) != 1 else ''}")
    return len(new)


def entity_not_them(eid, url, marks=None):
    """Not them: the article leaves the profile, and its marks join Not this one, so the next look leaves out
    the others like it."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    e["excluded"] = list(dict.fromkeys((e.get("excluded") or []) + [url]))[-2000:]
    names = [n.lower() for n in entity_names(e)[0]]
    add = [clean(str(m))[:80] for m in marks or [] if len(clean(str(m))) >= 3 and clean(str(m)).lower() not in names]
    e["not_this"] = list(dict.fromkeys((e.get("not_this") or []) + add))[:30]
    entity_put(e)
    return e


def not_them_marks(e, title):
    """What sets another one apart in a headline: the run of capitalized words the name sits in (Delta
    Electronics, for Delta), and the capitalized words just beside it."""
    out = []
    for n in entity_names(e)[0] + entity_names(e)[1]:
        for m in re.finditer(r"(?<!\w)" + re.escape(n) + r"(?!\w)", title, re.I):
            run = re.search(r"((?:[A-Z][\w&'.-]*\s+){0,3})" + re.escape(title[m.start():m.end()]) + r"((?:\s+[A-Z][\w&'.-]*){0,3})", title)
            if run and (run.group(1).strip() or run.group(2).strip()):
                out.append(clean(run.group(0)))
    names = {n.lower() for n in entity_names(e)[0]}
    return [x for x in dict.fromkeys(out) if x.lower() not in names][:4]


def entity_keep_mb(e):
    """What one Keep updated check costs: one GDELT and one Bing News search over the time since the last,
    its own feeds and its accounts."""
    return round((ENT_GDELT_MB + ENT_GN_MB + len((e.get("own") or {}).get("feeds") or []) * ENT_FEED_MB
                  + len(e.get("accounts") or []) * ENT_ACCT_MB) * FRAMING, 2)


def entities_cycle(only=None):
    """Keep updated: each profile set to keep up is searched for what came out since its last search, and
    what is new and about them goes to the dossiers it names."""
    if not family_on("profiles"):
        return
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM entities")]
    for e in rows:
        k = e.get("keep") or {}
        if not k.get("on") or (only and e["id"] != only):
            continue
        now = time.time()
        last = max((z for _, z in spans_merge(e.get("covered") or [])), default=now - 86400)
        entity_search(e["id"], [[max(last - 3600, now - 7 * 86400), now]])
        e = entity_get(e["id"])
        k = e.get("keep") or {}
        since = k.get("last") or e.get("created") or now
        sent = set(k.get("sent") or [])
        own = []
        try:
            if (e.get("own") or {}).get("feeds"):
                own = [dict(x, source=f"{x['source']}, its own site") for x in own_read(e)]
            social_read(e)
            entity_put(e)
        except (PullStopped, DataCapReached):
            raise
        except Exception as ex:
            log(f"profile {e['d']['name']}: own words and accounts: {ex}")
        try:
            own += rec_keep(e)
            e = dict(entity_get(e["id"]) or e, keep=e.get("keep"))
        except (PullStopped, DataCapReached):
            raise
        except Exception as ex:
            log(f"profile {e['d']['name']}: records: {ex}")
        fresh = [x for x in entity_held(e)["about"] + own if (x.get("fresh") or x["published"] >= since - 3600) and x["url"] not in sent][:ENT_PUSH_MAX]
        if fresh:
            entity_push(e, fresh)
        k.update(last=now, sent=list(dict.fromkeys(list(sent) + [x["url"] for x in fresh]))[-500:])
        e["keep"] = k
        entity_put(e)


def entity_push(e, items):
    """New reports about a profile, to the dossiers its Keep updated names: one push, the newest first."""
    ids = set((e.get("keep") or {}).get("dossiers") or [])
    targets = [d for d in dossiers() if d["id"] in ids and d["active"] and d["topic"]]
    if not targets:
        return
    name = e["d"]["name"]
    title = f"{name}: {len(items)} new report{'s' if len(items) != 1 else ''}" if len(items) > 1 else f"{name}: {items[0]['title']}"[:200]
    body = "\n".join(f"{x['title']} ({x['source']}, {when_text(x['published'])})\n{x['url']}" for x in items)
    for d in targets:
        try:
            deliver(d, "profile", title, body, items[0]["url"], pkey="other")
        except Exception as ex:
            record("push", d["name"], "fail", f"Profile news for {name} not sent to {d['name']}: {ex}")


def entity_view(eid):
    e = entity_get(eid)
    if not e:
        return None
    every = entity_held(e, 4000)
    held = dict(every, **{k: every[k][:200] for k in ("about", "mentions", "maybe")})
    return dict(e, held=held, timeline=entity_timeline(e, every), connections=conn_view(e), frame_text=frame_label(e["frame"]), form=ENTITY_FORMS[e["type"]]["label"],
                plan={k: v for k, v in entity_plan(e).items() if k != "windows"}, keep=e.get("keep") or {"on": False, "dossiers": []},
                dossier_list=[{"id": d["id"], "name": d["name"]} for d in dossiers() if d["active"]], busy=_ENT_BUSY.get(eid, False),
                notes=notes_list("p:" + eid), mine=own_view(e), records=rec_view(e), background=bg_view(e))


_ENT_BUSY = {}


# ---------------------------------------------------------------- own words, social and usernames
# What a profile says itself: the newsroom and feeds on its own website, and its public accounts on the
# free networks Piquet reads (Bluesky, Mastodon, Reddit, YouTube, Telegram). An account joins a profile only
# when Wikidata lists it or the reader confirms it; everything else found (on its website, by a Bluesky
# search, or by Sherlock and Maigret from a username it uses publicly) waits as a possible account.
# theHarvester lists a company's or group's hosts and public addresses from its domain, never a person's.
ENT_FEED_MB, ENT_PAGE_MB, ENT_ACCT_MB = 0.08 + REQ_MB, SEED_MB * 3, 0.08 + REQ_MB
ENT_YT_MB = 0.9          # a YouTube channel page, read once to find its feed
ENT_WD_MB, ENT_BSKY_MB = 0.02 + REQ_MB, 0.02 + REQ_MB
UN_MB = {"sherlock": 10.0, "maigret": 15.0, "harvester": 3.0}   # what one run moves, measured by the machine's counters
UN_SECS = {"sherlock": 600, "maigret": 900, "harvester": 600}
UN_LABEL = {"sherlock": "Sherlock", "maigret": "Maigret", "harvester": "theHarvester"}
ENT_SOCIAL = ("Bluesky", "Mastodon", "Reddit", "YouTube", "Telegram")
ENT_POSTS_MAX = 1500
HARVEST_SOURCES = "crtsh,duckduckgo,hackertarget,rapiddns,urlscan,otx"
NEWSROOM_RX = re.compile(r"(?<![a-z])(news ?room|news|press(?:[ -]?(?:releases?|room|center|centre))?|media[ -]?(?:center|centre|room)|"
                         r"announcements|statements|latest|blog|updates)(?![a-z])", re.I)
USERNAME_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,38}")
DOMAIN_RX = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")
# Wikidata's properties for an official website and the accounts it lists.
WD_PROPS = {"P856": "website", "P12361": "Bluesky", "P4033": "Mastodon", "P2397": "YouTube", "P3789": "Telegram",
            "P3984": "subreddit", "P4265": "Reddit", "P2002": "X", "P2003": "Instagram", "P2037": "GitHub", "P2013": "Facebook"}
_ENT_JOBS = {}           # (profile, kind) -> {"state", "at", "msg"}


def ent_job(eid, kind):
    return _ENT_JOBS.get((eid, kind)) or {}


def ent_site(e):
    """The profile's own website as https://host/, from its form or from Wikidata, or ''."""
    w = (e["d"].get("website") or (e.get("wd_links") or {}).get("website") or "").strip()
    if not w:
        return ""
    if not w.startswith("http"):
        w = "https://" + w
    h = host_of(w)
    if not h or "." not in h or private_host(h) or blocked(h):
        return ""
    return f"https://{h}/"


def ent_posts_put(eid, kind, items):
    """Keep posts from its own site or its accounts. Returns the ones not held before."""
    new = []
    with db() as c:
        for x in items:
            if not str(x.get("url") or "").lower().startswith(("http://", "https://")) or not x.get("title"):
                continue
            r = c.execute("INSERT OR IGNORE INTO entity_posts VALUES(?,?,?,?,?)", (eid, x["url"], x["published"], kind, json.dumps(x)))
            if r.rowcount:
                new.append(x)
        n = c.execute("SELECT COUNT(*) FROM entity_posts WHERE entity=?", (eid,)).fetchone()[0]
        if n > ENT_POSTS_MAX:
            c.execute("DELETE FROM entity_posts WHERE entity=? AND url IN (SELECT url FROM entity_posts WHERE entity=? ORDER BY published LIMIT ?)",
                      (eid, eid, n - ENT_POSTS_MAX))
    return new


def ent_posts(e, kind, limit=60):
    lo, hi = frame_range(e.get("frame") or {})
    return [json.loads(d) for (d,) in db().execute(
        "SELECT data FROM entity_posts WHERE entity=? AND kind=? AND published BETWEEN ? AND ? ORDER BY published DESC LIMIT ?",
        (e["id"], kind, lo, hi, limit))]


def wd_account_url(kind, v):
    """A link to the account Wikidata names, or '' for networks Piquet does not read."""
    v = str(v or "").strip().lstrip("@")
    if kind in ("subreddit", "Reddit"):
        v = re.sub(r"^/?(?:r|u|user)/", "", v)
    if not v or len(v) > 120 or re.search(r"[\s/?#]", v.replace("@", "", 1) if kind == "Mastodon" else v):
        return ""
    if kind == "Bluesky":
        return f"https://bsky.app/profile/{v}"
    if kind == "Mastodon" and "@" in v:
        user, server = v.split("@", 1)
        return f"https://{server}/@{user}" if DOMAIN_RX.fullmatch(server.lower()) else ""
    if kind == "YouTube" and re.fullmatch(r"UC[\w-]{20,}", v):
        return f"https://www.youtube.com/channel/{v}"
    if kind == "Telegram":
        return f"https://t.me/{v}"
    if kind == "subreddit":
        return f"https://www.reddit.com/r/{v}"
    if kind == "Reddit":
        return f"https://www.reddit.com/user/{v}"
    return ""


def ent_account(url):
    """An account link as {platform, handle, feed, url}, on the free networks only. Raises ValueError saying why not."""
    u = url.strip()
    if not u.startswith("http"):
        u = "https://" + u
    m = re.fullmatch(r"https://@?([\w.]+)@([\w.-]+\.[a-z]{2,})/?", u, re.I)
    if m:
        # A fediverse address, user@server.
        u = f"https://{m.group(2)}/@{m.group(1)}"
    h = host_of(u)
    for d in list(SOCIAL_CHROME) + list(SOCIAL_CLOSED):
        if h == d or h.endswith("." + d):
            raise ValueError("Profiles read only Bluesky, Mastodon, Reddit, YouTube and Telegram.")
    r = social_feed(u)
    if not r or r[0] not in ENT_SOCIAL:
        raise ValueError("That is not a Bluesky, Mastodon, Reddit, YouTube or Telegram account.")
    return {"platform": r[0], "handle": r[1], "feed": r[2], "url": u}


def wd_links(qid):
    """The official website and accounts Wikidata lists for an entry: one small query."""
    vals = " ".join(f"wdt:{p}" for p in WD_PROPS)
    q = f"SELECT ?p ?v WHERE {{ VALUES ?p {{ {vals} }} wd:{qid} ?p ?v . }}"
    _, raw, _ = fetch_bytes("https://query.wikidata.org/sparql?format=json&query=" + quote(q), 400_000,
                            extra={"Accept": "application/sparql-results+json"})
    out = {"website": "", "accounts": {}, "at": time.time()}
    for b in json.loads(raw.decode("utf-8", "replace")).get("results", {}).get("bindings", []):
        p = b.get("p", {}).get("value", "").rsplit("/", 1)[-1]
        v = clean(b.get("v", {}).get("value", ""))[:200]
        kind = WD_PROPS.get(p)
        if not kind or not v:
            continue
        if kind == "website":
            out["website"] = out["website"] or v
        else:
            out["accounts"].setdefault(kind, [])
            if v not in out["accounts"][kind]:
                out["accounts"][kind].append(v)
    return out


def site_social_links(base, text):
    """Account links on a page of its own site, as possible accounts."""
    out = []
    for m in re.finditer(r"""href=["']([^"'#]+)["']""", text[:600000], re.I):
        u = html.unescape(join(base, m.group(1))).split("?")[0].rstrip("/")
        h = host_of(u)
        if not h or base_domain(h) == base_domain(host_of(base)):
            continue
        if re.match(r"https?://(?:www\.)?(?:bsky\.app/profile/|youtube\.com/(?:@|channel/|c/|user/)|t\.me/|reddit\.com/(?:r|u|user)/)", u) or \
                (re.match(r"https?://[^/]+/@[\w.]+$", u) and not re.search(r"youtube|medium|tiktok|threads|substack|instagram", h)):
            out.append(u)
    return list(dict.fromkeys(out))[:12]


def own_find(e):
    """Its newsroom and feeds: the feeds its home page advertises, then the news or press pages it links
    to and theirs. Account links on those pages become possible accounts."""
    site = ent_site(e)
    if not site:
        raise ValueError("No website: add one to the profile, or find its Wikidata entry.")
    dom = base_domain(host_of(site))
    feeds, pages, social = [], [], []
    final, text = fetch(site)
    if is_challenge(text):
        raise ValueError("Its site serves a bot check to plain requests.")

    def feeds_on(base, t):
        for tag in FEED_LINK.findall(t[:300000]):
            hm = re.search(r"href=[\"']([^\"']+)", tag, re.I)
            if hm and not re.search(r"comment", tag, re.I):
                feeds.append(join(base, html.unescape(hm.group(1))))
    feeds_on(final, text)
    social += site_social_links(final, text)
    for href, label in parse(text).links:
        u = canon(join(final, href))
        path = urlparse(u).path.strip("/")
        if base_domain(host_of(u)) != dom or not path or path.count("/") > 2:
            continue
        if NEWSROOM_RX.search(label or "") and len(label or "") <= 40 or NEWSROOM_RX.fullmatch(path.split("/")[-1].replace("-", " ")):
            pages.append(u)
    pages = list(dict.fromkeys(pages))[:2]
    for pu in pages:
        try:
            f2, t2 = fetch(pu)
            feeds_on(f2, t2)
            social += site_social_links(f2, t2)
        except Exception:
            continue
    if not feeds:
        for path in ("/feed/", "/rss.xml", "/news/feed/", "/feed.xml"):
            try:
                _, raw, _ = fetch_bytes(f"https://{host_of(site)}{path}", 3_000_000)
                if len(parse_feed(raw)) >= 3:
                    feeds.append(f"https://{host_of(site)}{path}")
                    break
            except Exception:
                continue
    e["own"] = {"site": host_of(site), "feeds": list(dict.fromkeys(feeds))[:3], "pages": pages, "checked": time.time(), "error": ""}
    for u in dict.fromkeys(social):
        try:
            a = ent_account(u)
        except Exception:
            continue
        ent_cand(e, {"url": a["url"], "site": a["platform"], "handle": a["handle"], "from": "its website",
                     "why": f"linked from {host_of(site)}"})
    return e


def own_read(e):
    """New items from its own feeds, or the headlines on its news pages when it has no feed."""
    own = e.get("own") or {}
    got = []
    for fu in own.get("feeds") or []:
        try:
            _, raw, _ = fetch_bytes(fu, 4_000_000)
            for x in parse_feed(raw)[:40]:
                if x["ts"]:
                    got.append({"url": x["url"], "title": clean(x["title"])[:300], "text": clean(x["descr"] or "")[:600],
                                "published": min(x["ts"], time.time()), "source": own.get("site", ""), "via": "feed"})
        except Exception as ex:
            own["error"] = f"Feed {fu}: {ex}"[:200]
    if not own.get("feeds"):
        dom = base_domain(own.get("site") or "")
        for pu in own.get("pages") or []:
            try:
                final, text = fetch(pu)
            except Exception as ex:
                own["error"] = f"{pu}: {ex}"[:200]
                continue
            for href, label in parse(text).links:
                u = canon(join(final, href))
                label = clean(label or "")
                if base_domain(host_of(u)) == dom and len(label) >= 25 and urlparse(u).path.count("/") >= 1 and u.rstrip("/") != pu.rstrip("/") \
                        and (re.search(r"\d", urlparse(u).path) or urlparse(u).path.count("-") >= 3):
                    # A news page gives no dates: each headline is dated when Piquet first saw it.
                    got.append({"url": u, "title": label[:300], "text": "", "published": time.time(), "source": own.get("site", ""),
                                "via": "page", "undated": True})
    own["read"] = time.time()
    e["own"] = own
    return ent_posts_put(e["id"], "own", list({x["url"]: x for x in reversed(got)}.values()))


def social_read(e):
    """New posts from its accounts."""
    new, state = [], e.setdefault("acct_state", {})
    for a in e.get("accounts") or []:
        try:
            items = social_items(a)
            state[a["url"]] = {"at": time.time(), "error": ""}
        except HTTPError as ex:
            state[a["url"]] = {"at": time.time(), "error": f"HTTP {ex.code}"}
            continue
        except (DataCapReached, PullStopped):
            raise
        except Exception as ex:
            state[a["url"]] = {"at": time.time(), "error": str(ex)[:120]}
            continue
        new += ent_posts_put(e["id"], "social", [{"url": x["url"], "title": clean(x["title"])[:300], "text": clean(x.get("descr") or x.get("body") or "")[:1500],
                                                  "published": min(x["ts"], time.time()), "source": a["handle"], "platform": a["platform"]}
                                                 for x in items[:30] if x.get("ts")])
    return new


def ent_cand(e, c):
    """A possible account or profile, waiting for the reader. Ones already attached or left out are skipped."""
    u = c["url"].rstrip("/")
    known = {a["url"].rstrip("/") for a in e.get("accounts") or []} | {x["url"].rstrip("/") for x in e.get("links") or []} \
        | {x.rstrip("/") for x in e.get("dismissed") or []}
    if u in known:
        return False
    cands = e.setdefault("cands", [])
    for x in cands:
        if x["url"].rstrip("/") == u:
            if c["from"] not in x["from"]:
                x["from"] += ", " + c["from"]
                x["why"] += "; " + c["why"]
            return False
    cands.append(dict(c, id=hashlib.sha1(u.encode()).hexdigest()[:10], found=time.time()))
    del cands[:-300]
    return True


def bsky_search(e):
    """Bluesky's public account search for the profile's name. Matches whose name carries the profile's are kept."""
    name = e["d"]["name"]
    _, raw, _ = fetch_bytes("https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors?limit=10&q=" + quote(name), 300_000)
    site = host_of(ent_site(e)) if ent_site(e) else ""
    n = 0
    for a in json.loads(raw.decode("utf-8", "replace")).get("actors") or []:
        handle, dn = str(a.get("handle") or ""), clean(a.get("displayName") or "")
        on_site = bool(site) and (handle == base_domain(site) or handle.endswith("." + base_domain(site)))
        named = any(_lk(x) and f" {_lk(x)} " in f" {_lk(dn)} " for x in [name] + list(e["d"].get("aliases") or []))
        if not (on_site or named) or not re.fullmatch(r"[\w.-]+", handle):
            continue
        why = (f"its handle is its website, {handle}" if on_site else f"named {dn}") + (f": {clean(a.get('description') or '')[:120]}" if a.get("description") else "")
        n += ent_cand(e, {"url": f"https://bsky.app/profile/{handle}", "site": "Bluesky", "handle": "@" + handle, "from": "Bluesky search", "why": why})
    return n


def ent_find(eid):
    """Find accounts: Wikidata's listed accounts join at once; its website's links and a Bluesky search wait as possible ones."""
    e = entity_get(eid)
    msgs = []
    if e.get("wikidata"):
        try:
            e["wd_links"] = wd_links(e["wikidata"]["id"])
            for kind, vals in e["wd_links"]["accounts"].items():
                for v in vals:
                    u = wd_account_url(kind, v)
                    if u:
                        try:
                            ent_attach(e, ent_account(u), "Wikidata")
                        except ValueError:
                            pass
        except (DataCapReached, PullStopped):
            raise
        except Exception as ex:
            msgs.append(f"Wikidata: {ex}"[:120])
    if ent_site(e):
        try:
            own_find(e)
        except (DataCapReached, PullStopped):
            raise
        except Exception as ex:
            e.setdefault("own", {})["error"] = str(ex)[:200]
            msgs.append(f"Its website: {ex}"[:120])
    try:
        bsky_search(e)
    except (DataCapReached, PullStopped):
        raise
    except Exception as ex:
        msgs.append(f"Bluesky: {ex}"[:120])
    e["found_at"] = time.time()
    entity_put(e)
    return "; ".join(msgs)


def ent_attach(e, a, via):
    accts = e.setdefault("accounts", [])
    if any(x["url"].rstrip("/") == a["url"].rstrip("/") or x["feed"] == a["feed"] for x in accts):
        return False
    accts.append(dict(a, via=via, added=time.time()))
    e["cands"] = [x for x in e.get("cands") or [] if x["url"].rstrip("/") != a["url"].rstrip("/")]
    return True


def ent_account_add(eid, url):
    """An account the reader names: it joins the profile, and its posts are read now."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    a = ent_account(url)
    if not ent_attach(e, a, "you"):
        raise ValueError("That account is on the profile already.")
    entity_put(e)
    return a


def ent_confirm(eid, cid, yes):
    """Confirm a possible account (it joins the profile; other sites go under Linked profiles) or leave it out."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    c = next((x for x in e.get("cands") or [] if x["id"] == cid), None)
    if not c:
        raise LookupError("That one is gone. Reload the profile.")
    e["cands"] = [x for x in e["cands"] if x["id"] != cid]
    if not yes:
        e["dismissed"] = list(dict.fromkeys((e.get("dismissed") or []) + [c["url"]]))[-1000:]
    else:
        try:
            ent_attach(e, ent_account(c["url"]), "you")
        except Exception:
            links = e.setdefault("links", [])
            if not any(x["url"] == c["url"] for x in links):
                links.append({"url": c["url"], "site": c["site"], "handle": c.get("handle", ""), "from": c["from"], "added": time.time()})
    entity_put(e)
    return e


def ent_unlink(eid, url):
    """Take an account or linked profile off. Its posts go with it."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    a = next((x for x in e.get("accounts") or [] if x["url"] == url), None)
    e["accounts"] = [x for x in e.get("accounts") or [] if x["url"] != url]
    e["links"] = [x for x in e.get("links") or [] if x["url"] != url]
    e["dismissed"] = list(dict.fromkeys((e.get("dismissed") or []) + [url]))[-1000:]
    if a:
        with db() as c:
            c.execute("DELETE FROM entity_posts WHERE entity=? AND kind='social' AND json_extract(data, '$.source')=?", (eid, a["handle"]))
    entity_put(e)
    return e


def un_handles(e):
    """Usernames the profile uses publicly, each with where it comes from: Wikidata's listed accounts and
    the accounts on the profile. Sherlock and Maigret start only from these."""
    out = {}

    def add(v, src):
        v = str(v or "").strip().lstrip("@")
        if USERNAME_RX.fullmatch(v) and v.lower() not in {k.lower() for k in out}:
            out[v] = src
    for kind, vals in ((e.get("wd_links") or {}).get("accounts") or {}).items():
        for v in vals:
            if kind == "Mastodon":
                v = v.lstrip("@").split("@")[0]
            elif kind == "Bluesky":
                v = v[:-12] if v.endswith(".bsky.social") else ""
            elif kind in ("YouTube",):
                continue
            add(re.sub(r"^[ru]/", "", v), f"Wikidata ({kind})")
    for a in e.get("accounts") or []:
        h = a["handle"]
        if a["platform"] == "Mastodon":
            h = h.lstrip("@").split("@")[0]
        elif a["platform"] == "Bluesky":
            h = h[1:-12] if h.endswith(".bsky.social") else ""
        elif a["platform"] == "Reddit":
            h = h[2:] if h.startswith("u/") else ""
        elif a["platform"] == "YouTube":
            h = h[1:] if h.startswith("@") else ""
        add(h, f"its {a['platform']} account")
    return [{"name": k, "from": v, "runs": (e.get("un_runs") or {}).get(k.lower(), {})} for k, v in out.items()]


def tool_bin(tool):
    """The program for Sherlock, Maigret or theHarvester, on the PATH or where pipx puts it, or None."""
    names = {"sherlock": ["sherlock"], "maigret": ["maigret"], "harvester": ["theHarvester", "theharvester"]}[tool]
    # Where pipx puts programs: PIPX_BIN_DIR when set, else ~/.local/bin on every system (with .exe on Windows).
    dirs = [d for d in (os.environ.get("PIPX_BIN_DIR"), os.path.expanduser("~/.local/bin")) if d]
    for n in names:
        p = shutil.which(n) or next((x for d in dirs for x in ((os.path.join(d, n + ".exe"),) if WINDOWS else (os.path.join(d, n),))
                                     if os.path.isfile(x) and os.access(x, os.X_OK)), None)
        if p:
            return p
    return None


class tool_counted:
    """What an outside program moved, read from the machine's counters like Chrome's pages."""

    def __init__(self, tool):
        self.tool = tool

    def __enter__(self):
        self.n0, self.m0, self.l0 = net_bytes(), METER["bytes"], METER["lan"]

    def __exit__(self, *a):
        n1 = net_bytes()
        if self.n0 is not None and n1 is not None and n1 >= self.n0:
            used = (n1 - self.n0) - (METER["bytes"] - self.m0) - int((METER["lan"] - self.l0) * FRAMING)
        else:
            used = UN_MB[self.tool] * 1e6
        self.used = max(0, int(used))
        meter(self.used, "", label=UN_LABEL[self.tool])


def tool_run(tool, args):
    """Run an outside program in a folder of its own, ended at once by a strict cap or its time limit.
    Returns its output without colour codes."""
    path = tool_bin(tool)
    if not path:
        raise ValueError(f"{UN_LABEL[tool]} is not installed. Install it from the System page.")
    tmp = tempfile.mkdtemp(prefix="piquet-" + tool + "-")
    t0 = time.time()
    tc = tool_counted(tool)
    try:
        with tc:
            p = subprocess.Popen([path] + args, cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 env=dict(os.environ, NO_COLOR="1", PYTHONIOENCODING="utf-8"), **NEW_GROUP)
            end = t0 + UN_SECS[tool]
            while True:
                try:
                    out, _ = p.communicate(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    if BW["block"] or time.time() >= end:
                        kill_tree(p)
                        out, _ = p.communicate()
                        if BW["block"]:
                            raise DataCapReached(f"Data cap reached: {BW['why']}")
                        break
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    traffic_add({"kind": "tool", "method": UN_LABEL[tool].upper(), "url": f"{tool} {' '.join(args)}"[:300], "during": "", "ok": True,
                 "site": tool, "bytes": getattr(tc, "used", 0), "fields": "",
                 "ms": round((time.time() - t0) * 1000), "thread": threading.current_thread().name})
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", out.decode("utf-8", "replace"))


def un_found(out):
    """(site, link) for each '[+] Site: link' line Sherlock and Maigret print."""
    return [(clean(s)[:60], u.rstrip(".,;")) for s, u in re.findall(r"^\s*\[\+\]\s*([^:\n]{1,80}?):\s*(https?://\S+)", out, re.M)]


def un_search(eid, name, tool):
    """Sherlock or Maigret (its recursive search off) for one username the profile uses. Each find is a possible profile."""
    e = entity_get(eid)
    seeds = {h["name"].lower(): h for h in un_handles(e)}
    h = seeds.get(name.lower())
    if not h:
        raise ValueError("Search only from a username the profile uses publicly.")
    if tool == "sherlock":
        args = ["--print-found", "--no-color", "--timeout", "10", h["name"]]
    else:
        args = [h["name"], "--no-recursion", "--no-extracting", "--no-color", "--no-progressbar", "--timeout", "10"]
    out = tool_run(tool, args)
    found = un_found(out)
    e = entity_get(eid)
    n = 0
    for site, url in found:
        n += ent_cand(e, {"url": url, "site": site, "handle": h["name"], "from": UN_LABEL[tool],
                          "why": f"the username {h['name']}, from {h['from']}"})
    e.setdefault("un_runs", {})[h["name"].lower()] = dict((e.get("un_runs") or {}).get(h["name"].lower(), {}),
                                                           **{tool: {"at": time.time(), "found": len(found), "new": n}})
    entity_put(e)
    return n


def harvest_parse(out):
    hosts, emails, part = [], [], None
    for line in out.splitlines():
        s = line.strip()
        if re.match(r"\[\*\].*hosts found", s, re.I):
            part = hosts
            continue
        if re.match(r"\[\*\].*emails found", s, re.I):
            part = emails
            continue
        if s.startswith("[*]") or s.startswith("[!]"):
            part = None
            continue
        if part is None or not s or set(s) <= set("-="):
            continue
        v = s.split(":")[0].strip().lower() if part is hosts else s.lower()
        if (part is hosts and DOMAIN_RX.fullmatch(v)) or (part is emails and re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", v)):
            part.append(v)
    return list(dict.fromkeys(hosts))[:500], list(dict.fromkeys(emails))[:200]


def harvest_run(eid):
    """theHarvester over a company's or group's own domain, from sources that need no key."""
    e = entity_get(eid)
    if e["type"] not in ("company", "group"):
        raise ValueError("theHarvester is for a company's or group's domain, not a person's.")
    site = ent_site(e)
    dom = base_domain(host_of(site)) if site else ""
    if not dom or not DOMAIN_RX.fullmatch(dom):
        raise ValueError("No website: add one to the profile, or find its Wikidata entry.")
    hosts, emails = harvest_parse(tool_run("harvester", ["-d", dom, "-b", HARVEST_SOURCES, "-l", "200"]))
    e = entity_get(eid)
    e["harvest"] = {"domain": dom, "hosts": hosts, "emails": emails, "at": time.time()}
    entity_put(e)
    return len(hosts) + len(emails)


ENT_JOB_RUN = {
    "own": lambda eid, b: ent_own_refresh(eid),
    "social": lambda eid, b: len(ent_social_refresh(eid)),
    "find": lambda eid, b: ent_find(eid),
    "sherlock": lambda eid, b: un_search(eid, str(b.get("name") or ""), "sherlock"),
    "maigret": lambda eid, b: un_search(eid, str(b.get("name") or ""), "maigret"),
    "harvest": lambda eid, b: harvest_run(eid),
    "records": lambda eid, b: rec_run(eid, str(b.get("src") or "") or None)[0],
    "background": lambda eid, b: bg_run(eid, str(b.get("src") or "") or None),
    "connections": lambda eid, b: conn_run(eid),
}
ENT_JOB_DONE = {
    "own": lambda r: f"{r} new item{'s' if r != 1 else ''} from its site",
    "social": lambda r: f"{r} new post{'s' if r != 1 else ''}",
    "find": lambda r: r or "Done",
    "sherlock": lambda r: f"{r} new possible profile{'s' if r != 1 else ''}",
    "maigret": lambda r: f"{r} new possible profile{'s' if r != 1 else ''}",
    "harvest": lambda r: f"{r} host{'s' if r != 1 else ''} and address{'es' if r != 1 else ''}",
    "records": lambda r: r,
    "background": lambda r: r,
    "connections": lambda r: r,
}


def ent_own_refresh(eid):
    e = entity_get(eid)
    if not (e.get("own") or {}).get("checked") or time.time() - e["own"]["checked"] > 30 * 86400 or e["own"].get("site") != host_of(ent_site(e) or "x://"):
        own_find(e)
    new = own_read(e)
    entity_put(e)
    return len(new)


def ent_social_refresh(eid):
    e = entity_get(eid)
    new = social_read(e)
    entity_put(e)
    return new


def ent_job_start(eid, kind, b=None):
    """One of a profile's own-words, social or username jobs, in the background. One of each kind at a time."""
    if not family_on("profiles"):
        raise ValueError(FAMILY_OFF)
    b = b or {}
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    if kind not in ENT_JOB_RUN:
        raise ValueError("Unknown job")
    if ent_job(eid, kind).get("state") == "running":
        raise ValueError("Already running.")
    if kind in ("sherlock", "maigret", "harvest") and not tool_bin("harvester" if kind == "harvest" else kind):
        raise ValueError(f"{UN_LABEL['harvester' if kind == 'harvest' else kind]} is not installed. Install it from the System page.")
    if kind in ("sherlock", "maigret") and str(b.get("name") or "").lower() not in {h["name"].lower() for h in un_handles(e)}:
        raise ValueError("Search only from a username the profile uses publicly.")
    if kind == "harvest" and e["type"] not in ("company", "group"):
        raise ValueError("theHarvester is for a company's or group's domain, not a person's.")
    why = budget_blocks()
    if why:
        raise ValueError(why)
    _ENT_JOBS[(eid, kind)] = {"state": "running", "at": time.time(), "msg": ""}

    def go():
        _WHO.kind = "app"
        try:
            r = ENT_JOB_RUN[kind](eid, b)
            _ENT_JOBS[(eid, kind)] = {"state": "done", "at": time.time(), "msg": ENT_JOB_DONE[kind](r)}
        except Exception as ex:
            _ENT_JOBS[(eid, kind)] = {"state": "failed", "at": time.time(), "msg": str(ex)[:200]}
            record("profile", eid, "fail", f"Profile {kind} failed: {ex}", traceback.format_exc())
    threading.Thread(target=go, daemon=True, name="profile " + kind).start()


def ent_tools():
    return {t: bool(tool_bin(t)) for t in UN_LABEL}


def own_view(e):
    """The own-words, social and username parts of a profile's page."""
    jobs = {k: v for (i, k), v in _ENT_JOBS.items() if i == e["id"]}
    st = e.get("acct_state") or {}
    return {"site": host_of(ent_site(e)) if ent_site(e) else "", "own": e.get("own") or {}, "own_posts": ent_posts(e, "own", 40),
            "accounts": [dict(a, **{k: (st.get(a["url"]) or {}).get(k) for k in ("at", "error")}) for a in e.get("accounts") or []],
            "social_posts": ent_posts(e, "social", 60), "cands": sorted(e.get("cands") or [], key=lambda x: -x["found"])[:100],
            "links": e.get("links") or [], "handles": un_handles(e), "tools": ent_tools(), "harvest": e.get("harvest"),
            "found_at": e.get("found_at", 0), "jobs": jobs}


# ---------------------------------------------------------------- records
# Public records from free sources, by type. A record found by an identifier the profile holds (an SEC CIK,
# an LEI, an EIN, an FEC ID, a bioguide ID, a UK company number, an FBI ORI, a Legistar site) is its own.
# Identifiers Wikidata lists join at once; those a name search turns up wait for the reader as possible
# identifiers. A record found by the name alone is possible unless one of the profile's details stands in
# it, and a Not this one mark in it leaves it out. Each record keeps its source and date.
REC_IDS = {
    "cik": ("SEC CIK", r"\d{1,10}"),
    "lei": ("LEI", r"[A-Z0-9]{20}"),
    "ein": ("EIN", r"\d{9}"),
    "fec": ("FEC ID", r"[CHSP][0-9A-Z]{8}"),
    "bioguide": ("Bioguide ID", r"[A-Z]\d{6}"),
    "ch": ("UK company number", r"[A-Z0-9]{8}"),
    "ori": ("FBI ORI", r"[A-Z]{2}[A-Z0-9]{7}"),
    "legistar": ("Legistar site", r"[a-z0-9-]{2,40}"),
}
REC_ID_TYPES = {"person": ("cik", "fec", "bioguide", "ein"), "company": ("cik", "lei", "ch", "ein"),
                "group": ("ein", "fec", "lei"), "agency": ("ori", "legistar")}
REC_WD_IDS = {"P5531": "cik", "P1278": "lei", "P1297": "ein", "P1839": "fec", "P1157": "bioguide", "P2622": "ch"}
REC_WD_FACTS = {"P569": "Born", "P570": "Died", "P27": "Citizenship", "P106": "Occupation", "P39": "Position held", "P102": "Party",
                "P108": "Employer", "P69": "Educated at", "P571": "Founded", "P576": "Dissolved", "P159": "Headquarters",
                "P452": "Industry", "P169": "Chief executive", "P488": "Chair", "P1037": "Director", "P749": "Parent",
                "P355": "Subsidiary", "P1128": "Employees", "P2139": "Revenue", "P414": "Stock exchange", "P1142": "Ideology",
                "P17": "Country", "P131": "Located in", "P31": "Instance of"}
# id: label, types, the free key it needs (None: no key), MB a run, what the popup says it downloads.
REC_SRC = {
    "wikidata": ("Wikidata", ("person", "company", "group", "agency"), None, 0.03, "Its identifiers and facts on Wikidata"),
    "edgar": ("SEC EDGAR", ("person", "company"), "edgar", 0.2, "Its SEC filings"),
    "gleif": ("GLEIF", ("company",), None, 0.04, "Its LEI record, parents and subsidiaries"),
    "propublica": ("ProPublica Nonprofit Explorer", ("person", "group"), None, 0.05, "Nonprofit filings"),
    "fec": ("FEC", ("person", "group"), "apidata", 0.2, "Donations and committee totals"),
    "congress": ("Congress", ("person",), None, 0.0, "Members of Congress"),
    "companies_house": ("UK Companies House", ("company",), "companies_house", 0.08, "Its UK company record, officers and filings"),
    "opensanctions": ("OpenSanctions", ("person", "company", "group"), "opensanctions", 0.05, "Sanctions lists and politically exposed people"),
    "usaspending": ("USASpending", ("company", "agency"), None, 0.06, "Federal awards"),
    "lda": ("Senate lobbying disclosures", ("company",), None, 0.3, "Lobbying filings"),
    "courtlistener": ("CourtListener", ("person", "agency"), "courtlistener", 0.15, "Federal court dockets"),
    "fbi": ("FBI Crime Data", ("agency",), "apidata", 0.25, "Crime and arrest figures over the time frame"),
    "legistar": ("Legistar", ("agency",), None, 0.12, "County agenda items and meetings"),
    "socrata": ("Open-data portals", ("agency",), None, 0.06, "Datasets on county and state open-data portals"),
    "groups": ("Groups and War Room", ("group",), None, 0.0, ""),
    "surveillance": ("Surveillance page", ("agency",), None, 0.0, ""),
}
REC_KEY_WORDS = {"apidata": "an api.data.gov key", "courtlistener": "a CourtListener token", "edgar": "an SEC EDGAR contact",
                 "companies_house": "a Companies House key", "opensanctions": "an OpenSanctions key"}
REC_KEEP_DAYS = 7          # Keep updated looks again for records once a week
REC_MAX = 2000
CONGRESS_URL = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
CONGRESS_MB, CONGRESS_DAYS = 1.5, 30
FBI_CDE = "https://cde.ucr.cjis.gov/LATEST/webapp/#/pages/explorer/crime/crime-trend"


def rec_id_norm(key, v):
    """An identifier as each service writes it, or '' when it is not one."""
    v = re.sub(r"\s+", "", str(v or ""))
    if key == "cik":
        v = v.lstrip("0") or ""
        v = v.zfill(10) if v.isdigit() and len(v) <= 10 else ""
    elif key == "ein":
        v = v.replace("-", "")
    elif key == "legistar":
        v = re.sub(r"^https?://|\.legistar\.com.*$", "", v.lower())
    elif key == "ch":
        v = v.upper()
        v = v.zfill(8) if v.isdigit() else v
    else:
        v = v.upper()
    return v if key in REC_IDS and re.fullmatch(REC_IDS[key][1], v) else ""


def rec_id_link(key, v):
    return {"cik": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={v}",
            "lei": f"https://search.gleif.org/#/record/{v}",
            "ein": f"https://projects.propublica.org/nonprofits/organizations/{v}",
            "fec": f"https://www.fec.gov/data/{'committee' if v[:1] == 'C' else 'candidate'}/{v}/",
            "bioguide": f"https://bioguide.congress.gov/search/bio/{v}",
            "ch": f"https://find-and-update.company-information.service.gov.uk/company/{v}",
            "ori": FBI_CDE, "legistar": f"https://{v}.legistar.com/"}.get(key, "")


def rec_id(e, key):
    return ((e.get("ids") or {}).get(key) or {}).get("v", "")


def rec_id_add(e, key, v, name="", via="you"):
    """An identifier joins the profile, unless it holds one of that kind already. Returns whether it joined."""
    v = rec_id_norm(key, v)
    if not v or rec_id(e, key):
        return False
    e.setdefault("ids", {})[key] = {"v": v, "name": clean(name)[:160], "via": via, "added": time.time()}
    e["id_cands"] = [c for c in e.get("id_cands") or [] if c["key"] != key]
    return True


def rec_id_cand(e, key, v, name, src, why, sub=""):
    """A possible identifier, waiting for the reader. One the profile holds or one left out is skipped."""
    v = rec_id_norm(key, v)
    if not v or rec_id(e, key) or f"{key}:{v}" in (e.get("id_dismissed") or []):
        return False
    cands = e.setdefault("id_cands", [])
    if any(c["key"] == key and c["v"] == v for c in cands):
        return False
    cands.append({"id": hashlib.sha1(f"{key}:{v}".encode()).hexdigest()[:10], "key": key, "v": v, "name": clean(name)[:160],
                  "sub": clean(sub)[:160], "src": src, "why": clean(why)[:200], "found": time.time()})
    del cands[:-60]
    return True


_CORP = re.compile(r"\b(?:the|inc|incorporated|corp|corporation|co|company|llc|ltd|limited|plc|lp|llp|na|sa|ag|nv|se|group|holdings?)\b")


def _nm(s, corp=True):
    s = re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower().replace("&", " and "))
    if corp:
        s = _CORP.sub(" ", s)
    return " ".join(s.split())


def rec_name_ok(e, other):
    """Whether a name a service gives is the profile's. A person's first and last names must both stand in it,
    in any order (the SEC and the FEC write 'BUFFETT WARREN E'); anything else must carry the whole name.
    Returns '', 'same' or 'near'."""
    o = _nm(other)
    if not o:
        return ""
    names = [e["d"]["name"]] + list(e["d"].get("aliases") or [])
    if e["type"] == "person":
        toks = set(o.split())
        for n in names:
            w = _nm(n, False).split()
            if len(w) >= 2 and w[0] in toks and w[-1] in toks:
                return "same" if len(toks) <= len(w) + 1 else "near"
        return ""
    for n in names + list(e["d"].get("abbrevs") or []):
        m = _nm(n)
        if m and m == o:
            return "same"
        if m and len(m) >= 4 and f" {m} " in f" {o} ":
            return "near"
    return ""


def rec_fit(e, text, by=""):
    """('sure' or 'possible', why) for a record, or None when a Not this one mark stands in it."""
    if by:
        # Found by an identifier it holds: its own, whatever else it names.
        return "sure", by
    low = " " + str(text or "") + " "
    for mark in e.get("not_this") or []:
        if len(mark) >= 3 and re.search(r"(?<!\w)" + re.escape(mark) + r"(?!\w)", low, re.I):
            return None
    hits = [f"{lab.lower()}: {v}" for lab, v in entity_details(e) if re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", low, re.I)]
    born = e["d"].get("born")
    if born and re.search(rf"\b{born}\b", low):
        hits.append(f"born {born}")
    if hits:
        return "sure", "the name, with " + ", ".join(hits[:2])
    return "possible", "the name only"


def _ts(v):
    """A date or time a service gives, as a timestamp, or 0."""
    s = str(v or "").strip()
    for f, n in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d", 10), ("%m/%d/%Y", 10), ("%Y%m", 6), ("%Y", 4)):
        try:
            return datetime.strptime(s[:n], f).replace(tzinfo=TZ).timestamp()
        except ValueError:
            continue
    return 0.0


def _usd(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return ""
    return f"${x:,.0f}" if abs(x) >= 1 else f"${x:,.2f}"


def rec_make(e, src, key, title, at=0.0, url="", sub="", amount=None, kind="", ref="", text="", standing=False, by=""):
    """One record, or None when a Not this one mark stands in it. ref is the identifier it came by ("cik:...")."""
    if ref and not by:
        k, v = ref.split(":", 1)
        by = f"by its {REC_IDS[k][0]}"
    f = rec_fit(e, " ".join(filter(None, [title, sub, text])), by)
    if f is None:
        return None
    return {"rid": f"{src}:{key}"[:200], "src": src, "kind": kind, "title": clean(title)[:400], "sub": clean(sub)[:300],
            "at": float(at or 0), "url": url if str(url).startswith(("http://", "https://")) else "", "amount": _usd(amount) if amount is not None else "",
            "ref": ref, "fit": f[0], "why": f[1], "standing": bool(standing), "verdict": ""}


def rec_get(url, limit=2_000_000, extra=None):
    # Asked for JSON: given a browser's Accept, Legistar answers in XML and the lobbying API in HTML.
    _, raw, _ = fetch_bytes(url, limit, extra={"Accept": "application/json", **(extra or {})})
    return json.loads(raw.decode("utf-8", "replace"))


def rec_post(url, payload, limit=2_000_000):
    """A JSON POST, counted and stopped by a strict cap like every download."""
    pull_check()
    if BW["block"]:
        raise DataCapReached(f"Data cap reached: {BW['why']}")
    body = json.dumps(payload).encode()
    req = Request(url, data=body, headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": CFG["user_agent"]})
    net_pace()
    with NET_SLOTS:
        with OPENER.open(req, timeout=CFG.get("timeout", 20) + 10) as r:
            return json.loads(read_body(r, limit).decode("utf-8", "replace"))


def _frame_days(lo, hi, floor="1990-01-01"):
    """The time frame as two dates, the start no earlier than floor, the end no later than today."""
    a = max(lo, _ts(floor))
    z = min(hi, time.time())
    return datetime.fromtimestamp(a, TZ).strftime("%Y-%m-%d"), datetime.fromtimestamp(z, TZ).strftime("%Y-%m-%d")


def _in(lo, hi, at):
    return not at or lo <= at <= hi


# ---- each source

def rec_wikidata(e, lo, hi):
    qid = (e.get("wikidata") or {}).get("id")
    if not qid:
        return []
    props = " ".join(f"wdt:{p}" for p in list(REC_WD_IDS) + list(REC_WD_FACTS))
    q = (f"SELECT ?p ?v ?vLabel WHERE {{ VALUES ?p {{ {props} }} wd:{qid} ?p ?v . "
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 300')
    d = rec_get("https://query.wikidata.org/sparql?format=json&query=" + quote(q), 600_000, {"Accept": "application/sparql-results+json"})
    out = []
    for b in d.get("results", {}).get("bindings", []):
        p = b.get("p", {}).get("value", "").rsplit("/", 1)[-1]
        v = b.get("v", {}).get("value", "")
        lab = clean(b.get("vLabel", {}).get("value", "") or v)[:200]
        if p in REC_WD_IDS:
            rec_id_add(e, REC_WD_IDS[p], v, e["d"]["name"], "Wikidata")
            continue
        if p not in REC_WD_FACTS or not lab or re.fullmatch(r"(?:Q\d+|_:\w+|https?://\S+/\.well-known/genid/\S+)", lab):
            continue
        if re.match(r"[+-]?\d{4}-\d\d-\d\dT", lab):
            lab = lab.lstrip("+")[:10]
            lab = lab[:4] if lab.endswith("-01-01") else lab
        elif re.fullmatch(r"[+-]?\d+(?:\.\d+)?", lab):
            lab = f"{float(lab):,.0f}"
        out.append(rec_make(e, "wikidata", f"{p}:{lab}", f"{REC_WD_FACTS[p]}: {lab}", kind="fact", standing=True,
                            url=f"https://www.wikidata.org/wiki/{qid}", by="listed on Wikidata"))
    return out


def edgar_head():
    v = free_key("edgar")
    return {"User-Agent": f"{v['name']} {v['email']}"}


def rec_edgar(e, lo, hi):
    H = edgar_head()
    if not rec_id(e, "cik"):
        tick = (e["d"].get("ticker") or "").upper().strip()
        d = rec_get("https://efts.sec.gov/LATEST/search-index?keysTyped=" + quote(tick or e["d"]["name"]), 300_000, H)
        for h in (d.get("hits") or {}).get("hits") or []:
            ent = str((h.get("_source") or {}).get("entity") or "")
            ticks = str((h.get("_source") or {}).get("tickers") or "").upper().split(", ")
            name = re.sub(r"\s*\([^)]*\)\s*$", "", ent)
            if tick and tick in ticks:
                rec_id_add(e, "cik", h.get("_id"), name, f"SEC EDGAR, by its ticker {tick}")
                break
            fit = rec_name_ok(e, name)
            if fit:
                rec_id_cand(e, "cik", h.get("_id"), name, "SEC EDGAR", "the same name" if fit == "same" else "carries the name",
                            ", ".join(t for t in ticks if t))
    cik = rec_id(e, "cik")
    if not cik:
        return []
    d = rec_get(f"https://data.sec.gov/submissions/CIK{cik}.json", 3_000_000, H)
    for k in ("ein", "lei"):
        if d.get(k) and str(d[k]).strip("0"):
            rec_id_add(e, k, d[k], d.get("name") or "", "SEC EDGAR")
    ref, out = f"cik:{cik}", []
    for x in d.get("formerNames") or []:
        out.append(rec_make(e, "edgar", f"former:{x.get('name')}", f"Former name: {x.get('name')}", kind="fact", ref=ref, standing=True,
                            sub=f"until {str(x.get('to') or '')[:10]}", url=rec_id_link("cik", cik)))
    r = (d.get("filings") or {}).get("recent") or {}
    forms = r.get("form") or []
    for i in range(len(forms)):
        at = _ts(r["filingDate"][i])
        if not _in(lo, hi, at):
            continue
        acc = r["accessionNumber"][i]
        doc = (r.get("primaryDocument") or [""] * len(forms))[i]
        desc = clean((r.get("primaryDocDescription") or [""] * len(forms))[i])
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}" if doc else \
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
        plain = desc.upper() in (forms[i].upper(), "FORM " + forms[i].upper())
        out.append(rec_make(e, "edgar", acc, f"Form {forms[i]}" + (f": {desc}" if desc and not plain else ""),
                            at, url, sub=d.get("name") or "", kind="filing", ref=ref))
        if len(out) >= 60:
            break
    return out


def rec_gleif(e, lo, hi):
    if not rec_id(e, "lei"):
        d = rec_get("https://api.gleif.org/api/v1/fuzzycompletions?field=entity.legalName&q=" + quote(e["d"]["name"]), 200_000)
        for x in d.get("data") or []:
            name = (x.get("attributes") or {}).get("value") or ""
            lei = (((x.get("relationships") or {}).get("lei-records") or {}).get("data") or {}).get("id")
            fit = rec_name_ok(e, name)
            if lei and fit:
                rec_id_cand(e, "lei", lei, name, "GLEIF", "the same name" if fit == "same" else "carries the name")
    lei = rec_id(e, "lei")
    if not lei:
        return []
    ref, out, base = f"lei:{lei}", [], "https://api.gleif.org/api/v1/lei-records/"
    a = (rec_get(base + lei, 200_000).get("data") or {}).get("attributes") or {}
    ent = a.get("entity") or {}
    addr = ent.get("legalAddress") or {}
    where = ", ".join(x for x in [", ".join(addr.get("addressLines") or []), addr.get("city"), addr.get("region"), addr.get("country")] if x)
    out.append(rec_make(e, "gleif", lei, f"Legal name: {(ent.get('legalName') or {}).get('name', '')}", kind="fact", ref=ref, standing=True,
                        sub=" · ".join(x for x in [where, ent.get("jurisdiction"), (ent.get("status") or "").title()] if x), url=rec_id_link("lei", lei)))

    def rel(path, label, many=False):
        try:
            d = rec_get(base + lei + path, 400_000).get("data")
        except HTTPError as ex:
            if ex.code == 404:
                return
            raise
        for x in (d if isinstance(d, list) else [d] if d else [])[:25]:
            ea = ((x.get("attributes") or {}).get("entity") or {})
            n = (ea.get("legalName") or {}).get("name", "")
            if n:
                out.append(rec_make(e, "gleif", f"{label}:{x.get('id')}", f"{label}: {n}", kind="ownership", ref=ref, standing=True,
                                    sub=" · ".join(filter(None, [x.get("id"), ea.get("jurisdiction")])), url=rec_id_link("lei", x.get("id"))))
    rel("/direct-parent", "Direct parent")
    rel("/ultimate-parent", "Ultimate parent")
    rel("/direct-children?page[size]=25", "Subsidiary", True)
    return out


def rec_propublica(e, lo, hi):
    """Nonprofit filings. For a group, its own; for a person, those of the organization on their profile."""
    q = e["d"]["name"] if e["type"] != "person" else e["d"].get("org") or ""
    if not rec_id(e, "ein") and q:
        d = rec_get("https://projects.propublica.org/nonprofits/api/v2/search.json?q=" + quote(q), 300_000)
        for x in (d.get("organizations") or [])[:10]:
            name = x.get("name") or ""
            same = _nm(name) == _nm(q)
            if same or (len(_nm(q)) >= 4 and f" {_nm(q)} " in f" {_nm(name)} "):
                rec_id_cand(e, "ein", str(x.get("ein") or "").zfill(9), name, "ProPublica Nonprofit Explorer",
                            ("the same name" if same else "carries the name") + (f" as {q}, their organization" if e["type"] == "person" else ""),
                            ", ".join(filter(None, [x.get("city"), x.get("state")])))
    ein = rec_id(e, "ein")
    if not ein:
        return []
    d = rec_get(f"https://projects.propublica.org/nonprofits/api/v2/organizations/{int(ein)}.json", 1_500_000)
    o, ref, out = d.get("organization") or {}, f"ein:{ein}", []
    page = rec_id_link("ein", ein)
    out.append(rec_make(e, "propublica", ein, f"Nonprofit: {o.get('name', '')}", kind="fact", ref=ref, standing=True, url=page,
                        sub=" · ".join(filter(None, [", ".join(filter(None, [o.get("city"), o.get("state")])),
                                                     f"tax-exempt since {o['ruling_date'][:4]}" if o.get("ruling_date") else ""]))))
    for f in d.get("filings_with_data") or []:
        at = _ts(f.get("tax_prd")) or _ts(f.get("tax_prd_yr"))
        if not _in(lo, hi, at):
            continue
        out.append(rec_make(e, "propublica", f"{ein}:{f.get('tax_prd')}", f"Tax filing for {f.get('tax_prd_yr')}: revenue {_usd(f.get('totrevenue'))}, "
                            f"expenses {_usd(f.get('totfuncexpns'))}", at, f.get("pdf_url") or page, sub=o.get("name", ""), kind="filing", ref=ref,
                            amount=f.get("totrevenue")))
    return out


def rec_fec(e, lo, hi):
    key, out = free_key("apidata")["key"], []
    api = "https://api.open.fec.gov/v1"
    a, z = _frame_days(lo, hi, "1979-01-01")
    if e["type"] == "group" and not rec_id(e, "fec"):
        d = rec_get(f"{api}/committees/?per_page=20&q={quote(e['d']['name'])}&api_key={key}", 400_000)
        for x in d.get("results") or []:
            fit = rec_name_ok(e, x.get("name") or "")
            if fit:
                rec_id_cand(e, "fec", x.get("committee_id"), x.get("name") or "", "FEC", "the same name" if fit == "same" else "carries the name",
                            " · ".join(filter(None, [x.get("committee_type_full"), x.get("state")])))
    fid = rec_id(e, "fec")
    if fid:
        ref = f"fec:{fid}"
        path = f"committee/{fid}/totals/" if fid[0] == "C" else f"candidate/{fid}/totals/"
        for x in rec_get(f"{api}/{path}?per_page=20&api_key={key}", 400_000).get("results") or []:
            at = _ts(x.get("coverage_end_date"))
            if _in(lo, hi, at):
                out.append(rec_make(e, "fec", f"{fid}:{x.get('cycle')}", f"{x.get('cycle')} cycle: {_usd(x.get('receipts'))} raised, {_usd(x.get('disbursements'))} spent",
                                    at, rec_id_link("fec", fid), kind="totals", ref=ref, amount=x.get("receipts")))
    if e["type"] == "person":
        u = f"{api}/schedules/schedule_a/?per_page=60&sort=-contribution_receipt_date&contributor_name={quote(e['d']['name'])}&api_key={key}"
        if lo > 0:
            u += f"&min_date={a}&max_date={z}"
        for x in rec_get(u, 1_500_000).get("results") or []:
            if not rec_name_ok(e, x.get("contributor_name") or ""):
                continue
            who = ", ".join(filter(None, [x.get("contributor_occupation"), x.get("contributor_employer") and "at " + x["contributor_employer"],
                                          x.get("contributor_city"), x.get("contributor_state")]))
            cmte = (x.get("committee") or {}).get("name") or x.get("committee_id") or ""
            # An amended report repeats a donation under a new number: one a committee, day and amount.
            out.append(rec_make(e, "fec", f"sa:{x.get('committee_id')}:{x.get('contribution_receipt_date')}:{x.get('contribution_receipt_amount')}", f"{_usd(x.get('contribution_receipt_amount'))} to {cmte}",
                                _ts(x.get("contribution_receipt_date")), x.get("pdf_url") or "https://www.fec.gov/data/receipts/individual-contributions/?contributor_name="
                                + quote(e["d"]["name"]), sub=f"{x.get('contributor_name', '')}: {who}", kind="donation", amount=x.get("contribution_receipt_amount")))
    return out


def congress_list():
    """Members of Congress now, from the congress-legislators project, kept a month."""
    path = os.path.join(DATA, "legislators-current.json")
    try:
        if time.time() - os.path.getmtime(path) < CONGRESS_DAYS * 86400:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    _, raw, _ = fetch_bytes(CONGRESS_URL, 8_000_000)
    rows = json.loads(raw.decode("utf-8", "replace"))
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rows, f)
    os.replace(path + ".tmp", path)
    return rows


def congress_fresh():
    try:
        return time.time() - os.path.getmtime(os.path.join(DATA, "legislators-current.json")) < CONGRESS_DAYS * 86400
    except OSError:
        return False


def rec_congress(e, lo, hi):
    rows, bio = congress_list(), rec_id(e, "bioguide")
    if not bio:
        for m in rows:
            n = m.get("name") or {}
            full = n.get("official_full") or f"{n.get('first', '')} {n.get('last', '')}"
            if rec_name_ok(e, full) == "same" or rec_name_ok(e, f"{n.get('first', '')} {n.get('last', '')}") == "same":
                t = (m.get("terms") or [{}])[-1]
                rec_id_cand(e, "bioguide", (m.get("id") or {}).get("bioguide"), full, "Congress", "the same name",
                            f"{'Senator' if t.get('type') == 'sen' else 'Representative'} for {t.get('state', '')}, {t.get('party', '')}")
        return []
    m = next((x for x in rows if (x.get("id") or {}).get("bioguide") == bio), None)
    if not m:
        return []
    ref, out = f"bioguide:{bio}", []
    for t in m.get("terms") or []:
        office = "Senator" if t.get("type") == "sen" else "Representative"
        where = t.get("state", "") + (f", district {t['district']}" if t.get("type") == "rep" and t.get("district") not in (None, 0) else "")
        out.append(rec_make(e, "congress", f"{bio}:{t.get('start')}", f"{office} for {where}, {t.get('party', '')}", _ts(t.get("start")),
                            rec_id_link("bioguide", bio), sub=f"{t.get('start', '')} to {t.get('end', '')}", kind="office", ref=ref, standing=True))
    return out


def ch_head():
    return {"Authorization": "Basic " + base64.b64encode((free_key("companies_house")["key"] + ":").encode()).decode()}


def rec_companies_house(e, lo, hi):
    H, api = ch_head(), "https://api.company-information.service.gov.uk"
    if not rec_id(e, "ch"):
        for x in (rec_get(f"{api}/search/companies?items_per_page=10&q={quote(e['d']['name'])}", 300_000, H).get("items") or []):
            fit = rec_name_ok(e, x.get("title") or "")
            if fit:
                rec_id_cand(e, "ch", x.get("company_number"), x.get("title") or "", "UK Companies House", "the same name" if fit == "same" else "carries the name",
                            " · ".join(filter(None, [x.get("company_status"), x.get("address_snippet")])))
    n = rec_id(e, "ch")
    if not n:
        return []
    ref, out, page = f"ch:{n}", [], rec_id_link("ch", n)
    c = rec_get(f"{api}/company/{n}", 300_000, H)
    out.append(rec_make(e, "companies_house", n, f"UK company: {c.get('company_name', '')}", _ts(c.get("date_of_creation")), page, kind="fact", ref=ref,
                        standing=True, sub=" · ".join(filter(None, [(c.get("company_status") or "").title(), c.get("date_of_creation") and "incorporated " + c["date_of_creation"],
                                                                     ", ".join((c.get("registered_office_address") or {}).get(k, "") for k in ("locality", "country") if (c.get("registered_office_address") or {}).get(k))]))))
    for x in rec_get(f"{api}/company/{n}/officers?items_per_page=50", 600_000, H).get("items") or []:
        out.append(rec_make(e, "companies_house", f"{n}:off:{x.get('name')}:{x.get('appointed_on')}", f"{x.get('name', '')}, {(x.get('officer_role') or '').replace('-', ' ')}",
                            _ts(x.get("appointed_on")), page + "/officers", kind="officer", ref=ref, standing=True,
                            sub=f"appointed {x.get('appointed_on', '?')}" + (f", resigned {x['resigned_on']}" if x.get("resigned_on") else "")))
    for x in rec_get(f"{api}/company/{n}/filing-history?items_per_page=30", 600_000, H).get("items") or []:
        at = _ts(x.get("date"))
        if _in(lo, hi, at):
            out.append(rec_make(e, "companies_house", f"{n}:f:{x.get('transaction_id')}", (x.get("description") or x.get("type") or "Filing").replace("-", " ").capitalize(),
                                at, page + "/filing-history", kind="filing", ref=ref, sub=x.get("category") or ""))
    return out


OS_SCHEMAS = {"person": ("Person",), "company": ("Company", "Organization", "LegalEntity"), "group": ("Organization", "LegalEntity", "PublicBody")}
OS_TOPICS = {"sanction": "sanctioned", "sanction.linked": "linked to a sanctioned party", "debarment": "debarred", "role.pep": "politically exposed",
             "role.rca": "close to a politically exposed person", "crime": "crime", "crime.fin": "financial crime", "crime.terror": "terrorism",
             "wanted": "wanted", "poi": "person of interest", "export.control": "export controls", "corp.disqual": "disqualified director"}


def rec_opensanctions(e, lo, hi):
    H = {"Authorization": "ApiKey " + free_key("opensanctions")["key"]}
    d = rec_get("https://api.opensanctions.org/search/default?limit=15&q=" + quote(e["d"]["name"]), 600_000, H)
    out = []
    for x in d.get("results") or []:
        if x.get("schema") not in OS_SCHEMAS[e["type"]] or not rec_name_ok(e, x.get("caption") or ""):
            continue
        p = x.get("properties") or {}
        topics = [OS_TOPICS.get(t, t) for t in p.get("topics") or []]
        text = " ".join(str(v) for k in ("country", "nationality", "birthDate", "position", "jurisdiction", "address", "notes") for v in p.get(k) or [])
        out.append(rec_make(e, "opensanctions", x.get("id"), x.get("caption") or "", _ts(x.get("first_seen")),
                            f"https://www.opensanctions.org/entities/{x.get('id')}/", kind="listing", standing=True, text=text,
                            sub=" · ".join(filter(None, [", ".join(topics), f"{len(x.get('datasets') or [])} list{'s' if len(x.get('datasets') or []) != 1 else ''}",
                                                         ", ".join((p.get("country") or [])[:3]).upper()]))))
    return out


def rec_core(e):
    """An agency's own word, the one its records carry: Sheriff, Police, School and the like."""
    name = e["d"]["name"]
    for w in ("Sheriff", "Police", "School", "Fire", "Jail", "Patrol", "Court", "Commission", "Board", "Water", "Transit", "Health", "Election"):
        if re.search(w, name, re.I):
            return w
    gone = {"county", "city", "of", "the", "office", "department", "dept", "state", "s", "and", "agency"}
    gone |= set(_nm(e["d"].get("county") or "", False).split()) | set(_nm(e["d"].get("state") or "", False).split())
    words = [w for w in re.findall(r"[A-Za-z]+", name) if w.lower() not in gone]
    return words[0] if words else name


def rec_usaspending(e, lo, hi):
    a, z = _frame_days(lo, hi, "2007-10-01")
    grants = e["type"] == "agency"
    names = list(dict.fromkeys([e["d"]["name"]] + list(e["d"].get("aliases") or [])))[:3]
    d = rec_post("https://api.usaspending.gov/api/v2/search/spending_by_award/", {
        "filters": {"recipient_search_text": names, "award_type_codes": ["02", "03", "04", "05"] if grants else ["A", "B", "C", "D"],
                    "time_period": [{"start_date": a, "end_date": z}]},
        "fields": ["Award ID", "Recipient Name", "Award Amount", "Description", "Start Date", "Awarding Agency", "generated_internal_id"],
        "limit": 30, "sort": "Award Amount", "order": "desc"}, 1_000_000)
    out = []
    for x in d.get("results") or []:
        who = x.get("Recipient Name") or ""
        same = rec_name_ok(e, who)
        r = rec_make(e, "usaspending", x.get("generated_internal_id") or x.get("Award ID"), (x.get("Description") or "Award")[:200].capitalize(),
                     _ts(x.get("Start Date")), f"https://www.usaspending.gov/award/{x.get('generated_internal_id')}",
                     sub=" · ".join(filter(None, [who.title(), x.get("Awarding Agency"), x.get("Award ID")])), amount=x.get("Award Amount"),
                     kind="grant" if grants else "contract", by="the recipient's name matches" if same else "")
        out.append(r)
    return out


def rec_lda(e, lo, hi):
    a, z = _frame_days(lo, hi, "1999-01-01")
    u = f"https://lda.gov/api/v1/filings/?ordering=-dt_posted&page_size=25&client_name={quote(e['d']['name'])}"
    if lo > 0:
        u += f"&filing_dt_posted_after={a}&filing_dt_posted_before={z}"
    out = []
    for x in rec_get(u, 3_000_000).get("results") or []:
        if "no activity" in (x.get("filing_type_display") or "").lower():
            continue
        client, reg = (x.get("client") or {}).get("name") or "", (x.get("registrant") or {}).get("name") or ""
        issues = list(dict.fromkeys(a_.get("general_issue_code_display") or "" for a_ in x.get("lobbying_activities") or []))
        fit = rec_name_ok(e, client)
        out.append(rec_make(e, "lda", x.get("filing_uuid"), f"{reg.title()} lobbying for {client.title()}: {x.get('filing_period_display', '')} {x.get('filing_year', '')}",
                            _ts(x.get("dt_posted")), x.get("filing_document_url") or "", sub=", ".join(i for i in issues if i)[:200],
                            amount=x.get("income") if x.get("income") is not None else x.get("expenses"), kind="lobbying",
                            by="the client's name matches" if fit == "same" else ""))
    return out


def rec_courtlistener(e, lo, hi):
    H = {"Authorization": "Token " + free_key("courtlistener")["key"]}
    q = f'"{e["d"]["name"]}"'
    u = f"https://www.courtlistener.com/api/rest/v4/search/?type=r&order_by={quote('dateFiled desc')}&q={quote(q)}"
    if lo > 0:
        a, z = _frame_days(lo, hi)
        fmt = lambda s: f"{s[5:7]}/{s[8:10]}/{s[:4]}"
        u += f"&filed_after={quote(fmt(a))}&filed_before={quote(fmt(z))}"
    out = []
    for x in (rec_get(u, 1_500_000, H).get("results") or [])[:25]:
        link = x.get("docket_absolute_url") or x.get("absolute_url") or ""
        out.append(rec_make(e, "courtlistener", x.get("docket_id") or link, x.get("caseName") or x.get("case_name") or "Case", _ts(x.get("dateFiled")),
                            "https://www.courtlistener.com" + link if link.startswith("/") else link,
                            sub=" · ".join(filter(None, [x.get("court"), x.get("docketNumber"), x.get("suitNature") or x.get("cause")])), kind="case",
                            text=" ".join(str(p) for p in (x.get("party") or [])[:20])))
    return out


def state_abbr(s):
    s = (s or "").strip()
    return s.upper() if len(s) == 2 else US_POSTAL.get(s.title(), "") if s else ""


def rec_fbi(e, lo, hi):
    key = free_key("apidata")["key"]
    api = "https://api.usa.gov/crime/fbi/cde"
    if not rec_id(e, "ori"):
        st = state_abbr(e["d"].get("state"))
        if not st:
            return []
        d = rec_get(f"{api}/agency/byStateAbbr/{st}?API_KEY={quote(key)}", 2_000_000)
        county = re.sub(r"\s+(county|parish|borough)$", "", (e["d"].get("county") or "").strip(), flags=re.I).upper()
        pool = d.get(county, []) if county and county in d else [a for v in d.values() for a in v]
        same = [a for a in pool if _nm(a.get("agency_name"), False) == _nm(e["d"]["name"], False)]
        if len(same) == 1:
            rec_id_add(e, "ori", same[0]["ori"], same[0]["agency_name"], "FBI Crime Data, by its name and state")
        else:
            core = rec_core(e).lower()
            for a in [a for a in pool if core in (a.get("agency_name") or "").lower()][:8]:
                rec_id_cand(e, "ori", a.get("ori"), a.get("agency_name") or "", "FBI Crime Data", f"in {a.get('counties', '').title()}, {st}",
                            a.get("agency_type_name") or "")
    ori = rec_id(e, "ori")
    if not ori:
        return []
    z = min(hi, time.time() - 35 * 86400)
    a = max(lo, z - 365 * 86400) if lo <= 0 else max(lo, z - 10 * 365 * 86400)
    if a >= z:
        return []
    fm, tm = datetime.fromtimestamp(a, TZ).strftime("%m-%Y"), datetime.fromtimestamp(z, TZ).strftime("%m-%Y")
    span = f"{datetime.fromtimestamp(a, TZ).strftime('%b %Y')} to {datetime.fromtimestamp(z, TZ).strftime('%b %Y')}"
    ref, out = f"ori:{ori}", []

    def total(block, end):
        return sum(v for k, s in (block or {}).items() if k.endswith(end) and k[:-len(end)] not in ("United States", *US_POSTAL)
                   for v in (s or {}).values() if isinstance(v, (int, float)) and v >= 0)
    for code, label in (("V", "Violent crimes"), ("P", "Property crimes")):
        d = rec_get(f"{api}/summarized/agency/{ori}/{code}?from={fm}&to={tm}&API_KEY={quote(key)}", 400_000)
        act = (d.get("offenses") or {}).get("actuals") or {}
        n, c = total(act, " Offenses"), total(act, " Clearances")
        out.append(rec_make(e, "fbi", f"{ori}:{code}:{fm}:{tm}", f"{label} reported: {int(n):,}, {int(c):,} cleared", z, FBI_CDE, sub=span, kind="figures", ref=ref))
    d = rec_get(f"{api}/arrest/agency/{ori}/all?from={fm}&to={tm}&type=counts&API_KEY={quote(key)}", 400_000)
    n = total(d.get("actuals") or {}, " Arrests")
    out.append(rec_make(e, "fbi", f"{ori}:A:{fm}:{tm}", f"Arrests: {int(n):,}", z, FBI_CDE, sub=span, kind="figures", ref=ref))
    return out


def legistar_guesses(e):
    c = re.sub(r"[^a-z]", "", re.sub(r"\s+(county|parish|borough)$", "", (e["d"].get("county") or "").strip(), flags=re.I).lower())
    st = state_abbr(e["d"].get("state")).lower()
    return list(dict.fromkeys(x for x in ([c, f"{c}county{st}", f"{c}county", f"{c}{st}"] if c else []) if len(x) >= 3))[:4]


def _odata(s):
    return s.replace("'", "''")


def rec_legistar(e, lo, hi):
    api = "https://webapi.legistar.com/v1/"
    if not rec_id(e, "legistar"):
        for slug in legistar_guesses(e):
            try:
                rec_get(f"{api}{slug}/bodies?$top=1", 50_000)
            except HTTPError:
                continue
            rec_id_cand(e, "legistar", slug, f"{slug}.legistar.com", "Legistar", f"a Legistar site named for {e['d'].get('county')}",
                        f"https://{slug}.legistar.com")
            break
        return []
    slug = rec_id(e, "legistar")
    a, z = _frame_days(lo, hi, "2000-01-01")
    when = lambda f: f"{f} ge datetime'{a}' and {f} le datetime'{z}T23:59:59'"
    ref, out, core = f"legistar:{slug}", [], rec_core(e)
    flt = f"substringof('{_odata(core)}',MatterTitle) and {when('MatterIntroDate')}"
    for x in rec_get(f"{api}{slug}/matters?$top=30&$orderby=MatterIntroDate%20desc&$filter=" + quote(flt), 1_500_000):
        out.append(rec_make(e, "legistar", f"{slug}:m:{x.get('MatterId')}", (x.get("MatterTitle") or x.get("MatterName") or "Agenda item")[:300],
                            _ts(x.get("MatterIntroDate")), f"https://{slug}.legistar.com/LegislationDetail.aspx?ID={x.get('MatterId')}&GUID={x.get('MatterGuid')}",
                            sub=" · ".join(filter(None, [x.get("MatterFile"), x.get("MatterTypeName"), x.get("MatterStatusName")])), kind="agenda item",
                            ref=ref, by=f"on {slug}.legistar.com, naming {core}"))
    body = {"county commission": "Commission", "school board": "Education"}.get(e["d"].get("kind"))
    if body:
        flt = f"substringof('{body}',EventBodyName) and {when('EventDate')}"
        for x in rec_get(f"{api}{slug}/events?$top=30&$orderby=EventDate%20desc&$filter=" + quote(flt), 1_000_000):
            out.append(rec_make(e, "legistar", f"{slug}:e:{x.get('EventId')}", f"{x.get('EventBodyName', '')} meeting", _ts(x.get("EventDate")),
                                x.get("EventMinutesFile") or x.get("EventAgendaFile") or x.get("EventInSiteURL") or f"https://{slug}.legistar.com/Calendar.aspx",
                                sub=" · ".join(filter(None, ["minutes" if x.get("EventMinutesFile") else "", "agenda" if x.get("EventAgendaFile") else "",
                                                             x.get("EventLocation")])), kind="meeting", ref=ref, by=f"on {slug}.legistar.com"))
    return out


def rec_socrata(e, lo, hi):
    d = rec_get("https://api.us.socrata.com/api/catalog/v1?only=dataset&limit=20&q=" + quote(e["d"]["name"]), 800_000)
    place = [x for x in (e["d"].get("county"), e["d"].get("state")) if x]
    out = []
    for x in d.get("results") or []:
        r, m = x.get("resource") or {}, x.get("metadata") or {}
        text = " ".join(filter(None, [m.get("domain"), r.get("attribution"), r.get("description"), r.get("name")]))
        here = next((p for p in place if re.search(r"(?<!\w)" + re.escape(re.sub(r"\s+county$", "", p, flags=re.I)) + r"(?!\w)", text, re.I)), "")
        if not here:
            # A dataset that names neither its county nor its state is another place's.
            continue
        out.append(rec_make(e, "socrata", r.get("id"), r.get("name") or "Dataset", _ts(r.get("updatedAt")), x.get("link") or x.get("permalink") or "",
                            sub=" · ".join(filter(None, [m.get("domain"), r.get("attribution")])), kind="dataset", standing=True,
                            by=f"names {here}", text=(r.get("description") or "")[:400]))
    return out


def rec_groups(e, lo, hi):
    out = []
    for g in load_groups():
        names = [g.get("name", "")] + list(g.get("names") or [])
        if any(rec_name_ok(e, n) == "same" for n in names) or set(g.get("acronyms") or []) & set(e["d"].get("abbrevs") or []):
            out.append(rec_make(e, "groups", "g:" + g.get("name", ""), f"Groups page: {g.get('name', '')}", kind="listed", standing=True,
                                sub=clean(str(g.get("about") or ""))[:200], by="on the Groups page"))
    try:
        dep = dep_file()
    except Exception:
        dep = {}
    for g in dep.get("groups") or []:
        if any(rec_name_ok(e, n) for n in [g.get("name", "")] + list(g.get("terms") or [])):
            out.append(rec_make(e, "groups", "w:" + g.get("name", ""), f"War Room deployments: {g.get('name', '')}", kind="listed", standing=True,
                                sub=" · ".join(filter(None, [g.get("kind"), g.get("country") and "for " + g["country"]])), by="in the War Room's deployments"))
    return out


def rec_surveillance(e, lo, hi):
    """Articles Piquet holds that name the agency with a surveillance technology the Surveillance page follows."""
    terms = [re.escape(t).replace(r"\*", r"\w*") for t in MODULES["surveillance"]["terms"]]
    rx = re.compile(r"(?<!\w)(?:" + "|".join(terms) + r")(?!\w)", re.I)
    h = entity_held(e, 300)
    out = []
    for x in h["about"] + h["mentions"]:
        r = db().execute("SELECT coalesce(descr,''), coalesce(lede,'') FROM articles WHERE url=?", (x["url"],)).fetchone()
        m = rx.search(" ".join([x["title"], *(r or ())]))
        if m:
            out.append(rec_make(e, "surveillance", x["url"], x["title"], x["published"], x["url"], sub=f"{x['source']} · {m.group(0)}", kind="article",
                                by="names it, with " + m.group(0)))
    return out[:60]


REC_RUN = {k: globals()["rec_" + k] for k in REC_SRC}


# ---- running, keeping and showing

def rec_sources(e):
    """The sources for its type: each on, or off and why."""
    out = []
    st = e.get("rec_state") or {}
    for sid, (label, types, key, mb, what) in REC_SRC.items():
        if e["type"] not in types:
            continue
        off = ""
        if key and not free_key(key):
            off = "needs " + REC_KEY_WORDS[key]
        elif sid == "wikidata" and not e.get("wikidata"):
            off = "needs its Wikidata entry"
        elif sid == "propublica" and e["type"] == "person" and not e["d"].get("org") and not rec_id(e, "ein"):
            off = "needs an organization"
        elif sid == "fbi" and not rec_id(e, "ori") and not state_abbr(e["d"].get("state")):
            off = "needs a state"
        elif sid == "legistar" and not rec_id(e, "legistar") and not e["d"].get("county"):
            off = "needs a county"
        out.append({"id": sid, "label": label, "on": not off, "off": off, "key": key or "", "local": mb == 0 and sid != "congress",
                    **{k: (st.get(sid) or {}).get(k) for k in ("at", "n", "error")}})
    return out


def rec_mb(e, only=None):
    """What one look for records downloads, source by source: [(label, what, MB)]."""
    rows = []
    for s in rec_sources(e):
        if not s["on"] or s["local"] or (only and s["id"] != only):
            continue
        label, _, _, mb, what = REC_SRC[s["id"]]
        if s["id"] == "congress":
            mb = 0.02 if congress_fresh() else CONGRESS_MB
            what = "Members of Congress" + ("" if congress_fresh() else ": the list, kept a month")
        elif s["id"] in ("edgar", "gleif", "fec", "companies_house", "propublica", "fbi", "legistar") and not rec_id(e, REC_FIND.get(s["id"], "")):
            mb += 0.03
            what += {"fbi": ", after finding it in its state's list of agencies", "legistar": ", after looking for its county's Legistar site"}.get(s["id"], ", after a name search")
        rows.append((label, what, round(mb * FRAMING, 3)))
    return rows


REC_FIND = {"edgar": "cik", "gleif": "lei", "fec": "fec", "companies_house": "ch", "propublica": "ein", "fbi": "ori", "legistar": "legistar"}


def rec_store(eid, src, recs, table="entity_records"):
    """A source's records replace its earlier ones; those the reader confirmed or left out stay as marked.
    Returns the records not held before. Background checks keep theirs the same way in entity_checks."""
    recs = [r for r in recs if r]
    with db() as c:
        old = {rid: json.loads(d) for rid, d in c.execute(f"SELECT rid, data FROM {table} WHERE entity=? AND src=?", (eid, src))}
        c.execute(f"DELETE FROM {table} WHERE entity=? AND src=?", (eid, src))
        seen, new = set(), []
        for r in recs:
            if r["rid"] in seen:
                continue
            seen.add(r["rid"])
            o = old.get(r["rid"])
            if o and o.get("verdict"):
                r["verdict"] = o["verdict"]
            if not o:
                new.append(r)
            c.execute(f"INSERT INTO {table} VALUES(?,?,?,?,?)", (eid, r["rid"], src, r["at"], json.dumps(r)))
        for rid, o in old.items():
            if rid not in seen and o.get("verdict"):
                c.execute(f"INSERT INTO {table} VALUES(?,?,?,?,?)", (eid, rid, src, o.get("at", 0), json.dumps(o)))
        n = c.execute(f"SELECT COUNT(*) FROM {table} WHERE entity=?", (eid,)).fetchone()[0]
        if n > REC_MAX:
            c.execute(f"DELETE FROM {table} WHERE entity=? AND rid IN (SELECT rid FROM {table} WHERE entity=? "
                      "AND json_extract(data, '$.verdict')='' ORDER BY at LIMIT ?)", (eid, eid, n - REC_MAX))
    return new


def rec_run(eid, only=None):
    """Look for records at each source that is on, in order (Wikidata first: its identifiers lead the rest).
    Returns (message, new records)."""
    if not family_on("profiles"):
        raise ValueError(FAMILY_OFF)
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    lo, hi = frame_range(e.get("frame") or {})
    srcs = [s for s in rec_sources(e) if s["on"] and (not only or s["id"] == only)]
    if only and not srcs:
        raise ValueError("That source is off for this profile.")
    got, new, fails = 0, [], []
    for s in srcs:
        st = {"at": time.time(), "n": 0, "error": ""}
        try:
            recs = [r for r in REC_RUN[s["id"]](e, lo, hi) if r]
            new += rec_store(eid, s["id"], recs)
            st["n"] = len(recs)
            got += len(recs)
        except (DataCapReached, PullStopped):
            entity_put(e)
            raise
        except HTTPError as ex:
            st["error"] = "wrong key" if ex.code in (401, 403) else "asked for a pause" if ex.code == 429 else f"answered {ex.code}"
        except Exception as ex:
            st["error"] = str(ex)[:160] or type(ex).__name__
        if st["error"]:
            fails.append(f"{s['label']}: {st['error']}")
        e.setdefault("rec_state", {})[s["id"]] = st
        cur = entity_get(eid)
        if not cur:
            return "Profile deleted", []
        # What the reader changed on the page meanwhile stays; identifiers and possible ones are this run's.
        for k in ("ids", "id_cands", "rec_state"):
            if k in e:
                cur[k] = e[k]
        e = cur
        entity_put(e)
    if not only:
        e["rec_at"] = time.time()
        entity_put(e)
    msg = f"{got} record{'s' if got != 1 else ''}" + (f", {len(new)} new" if new and len(new) != got else "")
    return msg + (" · " + "; ".join(fails) if fails else ""), new


def rec_rows(e, which="shown"):
    lo, hi = frame_range(e.get("frame") or {})
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM entity_records WHERE entity=? ORDER BY at DESC", (e["id"],))]
    if which == "all":
        return rows
    return [r for r in rows if r.get("verdict") != "no" and (r.get("standing") or not r["at"] or lo <= r["at"] <= hi)]


def rec_sure(r):
    return r.get("verdict") == "yes" or (r.get("fit") == "sure" and r.get("verdict") != "no")


def rec_view(e):
    rows = rec_rows(e, "all")
    lo, hi = frame_range(e.get("frame") or {})
    shown = [r for r in rows if r.get("verdict") != "no" and (r.get("standing") or not r["at"] or lo <= r["at"] <= hi)]
    groups = []
    for s in rec_sources(e):
        xs = [r for r in shown if r["src"] == s["id"]]
        if xs:
            xs.sort(key=lambda r: (not rec_sure(r), r["kind"] != "fact", -(r["at"] or 0)))
            groups.append({"src": s["id"], "label": s["label"], "records": xs[:80], "more": max(0, len(xs) - 80),
                           "possible": sum(1 for r in xs if not rec_sure(r))})
    ids = [{"key": k, "label": REC_IDS[k][0], "link": rec_id_link(k, v["v"]), **v} for k, v in (e.get("ids") or {}).items() if k in REC_IDS]
    return {"sources": rec_sources(e), "ids": ids, "cands": [dict(c, label=REC_IDS[c["key"]][0], link=rec_id_link(c["key"], c["v"])) for c in e.get("id_cands") or []],
            "groups": groups, "left_out": sum(1 for r in rows if r.get("verdict") == "no"), "at": e.get("rec_at", 0),
            "id_keys": [{"key": k, "label": REC_IDS[k][0]} for k in REC_ID_TYPES[e["type"]]]}


def rec_verdict(eid, rid, verdict, table="entity_records"):
    """Confirm a possible record, leave one out, or ('*', '') bring back every one left out."""
    verdict = verdict if verdict in ("yes", "no") else ""
    with db() as c:
        rows = c.execute(f"SELECT rid, data FROM {table} WHERE entity=? AND (rid=? OR ?='*')", (eid, rid, rid)).fetchall()
        if not rows and rid != "*":
            raise LookupError("That record is gone. Reload the profile.")
        for r, d in rows:
            x = json.loads(d)
            if rid == "*" and x.get("verdict") != "no":
                continue
            x["verdict"] = verdict
            c.execute(f"UPDATE {table} SET data=? WHERE entity=? AND rid=?", (json.dumps(x), eid, r))


def rec_id_set(eid, b):
    """The identifiers on a profile: confirm or leave out a possible one {cid, yes}, add one {key, v}, or remove one {key, remove}.
    Removing one takes the records that came by it."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    if b.get("cid"):
        c = next((x for x in e.get("id_cands") or [] if x["id"] == b["cid"]), None)
        if not c:
            raise LookupError("That one is gone. Reload the profile.")
        e["id_cands"] = [x for x in e["id_cands"] if x["id"] != c["id"]]
        if b.get("yes"):
            rec_id_add(e, c["key"], c["v"], c["name"], "you")
        else:
            e["id_dismissed"] = list(dict.fromkeys((e.get("id_dismissed") or []) + [f"{c['key']}:{c['v']}"]))[-300:]
    elif b.get("remove"):
        key = str(b.get("key") or "")
        cur = (e.get("ids") or {}).pop(key, None)
        if cur:
            e["id_dismissed"] = list(dict.fromkeys((e.get("id_dismissed") or []) + [f"{key}:{cur['v']}"]))[-300:]
            with db() as c:
                c.execute("DELETE FROM entity_records WHERE entity=? AND json_extract(data, '$.ref')=?", (eid, f"{key}:{cur['v']}"))
    else:
        key = str(b.get("key") or "")
        if key not in REC_ID_TYPES[e["type"]]:
            raise ValueError("Pick a kind of identifier.")
        v = rec_id_norm(key, b.get("v"))
        if not v:
            raise ValueError(f"That is not a {REC_IDS[key][0]}.")
        if rec_id(e, key):
            raise ValueError(f"The profile has a {REC_IDS[key][0]} already. Remove it first.")
        e["id_dismissed"] = [x for x in e.get("id_dismissed") or [] if x != f"{key}:{v}"]
        rec_id_add(e, key, v, "", "you")
    entity_put(e)
    return e


def rec_keep(e):
    """Keep updated looks for records again once a week, when the reader has looked once. New records that
    belong to it and carry a link come back as report-like items for the push."""
    if not e.get("rec_at") or time.time() - e["rec_at"] < REC_KEEP_DAYS * 86400:
        return []
    _, new = rec_run(e["id"])
    # Records carry a day, not an hour: anything new and dated since the last weekly look goes.
    since = time.time() - (REC_KEEP_DAYS + 2) * 86400
    return [{"title": f"{REC_SRC[r['src']][0]}: {r['title']}", "source": REC_SRC[r["src"]][0], "url": r["url"], "published": r["at"], "fresh": True}
            for r in new if rec_sure(r) and r["url"] and r["at"] >= since and not r.get("standing")]


def rec_keep_mb(e):
    """Keep updated's records look, a month: a weekly look once the reader has looked once."""
    return sum(mb for _, _, mb in rec_mb(e)) * 30 / REC_KEEP_DAYS if e.get("rec_at") else 0.0


# ---------------------------------------------------------------- background checks
# Courts, enforcement, exclusions, sanctions, donations, violations, complaints and recalls for a person, a
# company or an agency. Every hit is a possible match: it shows its source, its date and what matched, a hit
# that matches on the name alone is weak, and nothing joins the profile until the reader confirms it.
# Not a consumer report (FCRA): reports that carry a Background section say so in BG_FCRA.
BG_FCRA = ("Not a consumer report: under the Fair Credit Reporting Act it can't be used for hiring, renting, "
           "credit or insurance decisions.")
# id: label, types, the free key it needs (None: no key), MB a run, what the popup says it downloads.
BG_SRC = {
    "courts": ("Federal courts", ("person", "company", "agency"), "courtlistener", 0.15, "Federal criminal, civil and bankruptcy cases naming it"),
    "doj": ("Justice Department", ("person", "company", "agency"), None, 0.02, "Press releases naming it: charges, pleas, sentences, settlements, investigations"),
    "sanctions": ("OpenSanctions", ("person", "company"), "opensanctions", 0.05, "Sanctions, terrorist lists and politically exposed people"),
    "sam": ("SAM.gov exclusions", ("person", "company"), "sam", 0.05, "Barred from federal contracts"),
    "leie": ("HHS OIG exclusions", ("person", "company"), None, 0.0, "Barred from Medicare and Medicaid"),
    "sec": ("SEC litigation releases", ("person", "company"), "edgar", 0.08, "SEC enforcement naming it"),
    "fec": ("FEC", ("person", "company"), "apidata", 0.2, "Political donations"),
    "osha": ("OSHA", ("company",), "dol", 0.1, "Workplace safety inspections"),
    "epa": ("EPA ECHO", ("company",), None, 0.15, "Environmental violations and penalties at its facilities"),
    "cfpb": ("CFPB complaints", ("company",), None, 0.05, "Consumer complaints over the time frame"),
    "nhtsa": ("NHTSA recalls", ("company",), None, 0.03, "Vehicle and equipment recalls"),
}
BG_TYPES = ("person", "company", "agency")
BG_KEY_WORDS = dict(REC_KEY_WORDS, sam="a SAM.gov key", dol="a Labor Department key")
BG_KINDS = {"criminal": "Criminal case", "civil": "Civil case", "rights": "Civil rights case", "bankruptcy": "Bankruptcy",
            "charge": "Charged", "plea": "Plea", "sentence": "Sentenced", "conviction": "Convicted", "settlement": "Settlement",
            "investigation": "Investigation", "release": "Release", "sanction": "Sanctioned", "pep": "Politically exposed",
            "listed": "Listed", "exclusion": "Excluded", "enforcement": "SEC action", "donation": "Donation", "committee": "Committee",
            "inspection": "Inspection", "violation": "Violations", "complaints": "Complaints", "recall": "Recall"}
LEIE_URL = "https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv"
LEIE_MB, LEIE_DAYS = 10.8, 30
DOJ_API = "https://www.justice.gov/api/v1/press_releases.json"
DOJ_KINDS = ((r"\bsentenced\b", "sentence"), (r"\bplead(?:s|ed)?\s+guilty\b|\bguilty\s+plea\b", "plea"),
             (r"\bconvicted\b|\bfound\s+guilty\b|\bjury\s+convicts\b", "conviction"),
             (r"\bcharged\b|\bindicted\b|\bindictment\b|\barrested\b|\bcharges\b", "charge"),
             (r"\bsettle|\bagrees?\s+to\s+pay\b|\bconsent\s+decree\b|\bresolves?\b|\bto\s+pay\b", "settlement"),
             (r"\binvestigation\b|\bfindings\b|\bpattern[\s-]+or[\s-]+practice\b", "investigation"))
ECHO_COLS = "1,3,4,6,36,37,38,56,57,62,64"


def bg_query(e, name):
    """A name as a search box takes it: a company without Inc. and the like, an agency cut to its core
    ("Cobb County Sheriff's Office" → "Cobb County Sheriff"), so press titles that say "Sheriff's Deputy" match."""
    n = re.sub(r"[,\s]+(?:inc|incorporated|corp|corporation|co|company|llc|ltd|limited|plc|lp|llp)\.?$", "", name.strip(), flags=re.I)
    if e["type"] == "agency":
        n = re.sub(r"(?:['’]s)?\s+(?:office|department|dept\.?)$", "", n, flags=re.I)
        n = re.sub(r"['’]s$", "", n)
    return n.strip() or name


def bg_names(e):
    return list(dict.fromkeys([e["d"]["name"]] + list(e["d"].get("aliases") or []) + list(e["d"].get("abbrevs") or [])))


def bg_named(e, text):
    """The name as it stands in free text (a press title, a case's parties), or ''. A person's first and last
    names in order, with up to two words between (a middle name or initial); anything else, the name or its
    core as a phrase."""
    if not text:
        return ""
    for n in bg_names(e):
        if e["type"] == "person":
            w = re.findall(r"[^\W\d_]+", n)
            if len(w) < 2:
                continue
            m = re.search(rf"(?<!\w){re.escape(w[0])}(?:\W+[\w.\"]+){{0,2}}?\W+{re.escape(w[-1])}(?!\w)", text, re.I) or \
                re.search(rf"(?<!\w){re.escape(w[-1])},\s*{re.escape(w[0])}(?!\w)", text, re.I)
            if m:
                return m.group(0)
        else:
            t = f" {_nm(text, False)} "
            for v in (n, bg_query(e, n)):
                m = _nm(v, False)
                m2 = _nm(v)
                for x in (m, m2):
                    if x and len(x) >= 4 and f" {x} " in t:
                        return v
    return ""


def bg_make(e, src, key, title, at=0.0, url="", sub="", kind="", matched="", text="", amount=None, standing=False):
    """One hit, or None when a Not this one mark stands in it. All are possible until the reader confirms one:
    'detail' when one of the profile's details stands in it, else 'weak' (the name only)."""
    r = rec_make(e, src, key, title, at, url, sub, amount, kind, text=text, standing=standing)
    if r is None:
        return None
    r["rid"] = f"bg:{r['rid']}"[:200]
    r["fit"] = "detail" if r["fit"] == "sure" else "weak"
    r["matched"] = clean(matched)[:160]
    return r


def bg_same(e, name):
    """A name a service gives that is the profile's: for a person in any order and with middle names, for
    anything else the whole name ("Tesla Coil Works" is not Tesla, Inc.)."""
    fit = rec_name_ok(e, name)
    return fit == "same" or (fit == "near" and e["type"] == "person")


def bg_kind_of(title):
    for rx, k in DOJ_KINDS:
        if re.search(rx, title or "", re.I):
            return k
    return "release"


def bg_html(url, limit=1_000_000, extra=None):
    """A page as text, counted and capped like every download."""
    _, raw, _ = fetch_bytes(url, limit, extra=extra)
    return raw.decode("utf-8", "replace")


# ---- each check

def bg_courts(e, lo, hi):
    H = {"Authorization": "Token " + free_key("courtlistener")["key"]}
    out, seen = [], set()
    for n in bg_names(e)[:2]:
        u = f"https://www.courtlistener.com/api/rest/v4/search/?type=r&order_by={quote('dateFiled desc')}&q={quote(chr(34) + bg_query(e, n) + chr(34))}"
        if lo > 0:
            a, z = _frame_days(lo, hi)
            fmt = lambda s: f"{s[5:7]}/{s[8:10]}/{s[:4]}"
            u += f"&filed_after={quote(fmt(a))}&filed_before={quote(fmt(z))}"
        for x in (rec_get(u, 1_500_000, H).get("results") or [])[:30]:
            parties = [str(p) for p in (x.get("party") or [])[:40]]
            case = x.get("caseName") or x.get("case_name") or "Case"
            hit = bg_named(e, case) or next((m for m in (bg_named(e, p) for p in parties) if m), "")
            did = x.get("docket_id") or x.get("docket_absolute_url")
            if not hit or did in seen:
                continue
            seen.add(did)
            num, court, nature = x.get("docketNumber") or "", x.get("court_id") or "", (x.get("suitNature") or x.get("cause") or "")
            kind = "bankruptcy" if "-bk-" in num or court.endswith("b") else "criminal" if "-cr-" in num or "-mj-" in num else "civil"
            if kind == "civil" and re.search(r"civil rights|prisoner|habeas", nature, re.I):
                kind = "rights"
            link = x.get("docket_absolute_url") or x.get("absolute_url") or ""
            out.append(bg_make(e, "courts", did, case, _ts(x.get("dateFiled")), "https://www.courtlistener.com" + link if link.startswith("/") else link,
                               " · ".join(filter(None, [x.get("court"), num, nature])), kind, hit, " ".join(parties)))
    return out


def bg_doj(e, lo, hi):
    out, seen = [], set()
    for n in bg_names(e)[:3]:
        q = bg_query(e, n)
        if len(q) < 4:
            continue
        d = rec_get(f"{DOJ_API}?parameters%5Btitle%5D={quote(q)}&pagesize=50&sort=date&direction=DESC&fields=title,date,url,teaser", 300_000)
        for x in d.get("results") or []:
            title, at = html.unescape(clean(x.get("title") or "")), float(x.get("date") or 0)
            hit = bg_named(e, title)
            if not hit or x.get("url") in seen or not _in(lo, hi, at):
                continue
            seen.add(x.get("url"))
            office = re.search(r"justice\.gov/([a-z0-9-]+)/", x.get("url") or "")
            out.append(bg_make(e, "doj", x.get("url"), title, at, x.get("url") or "", office.group(1).upper().replace("USAO-", "U.S. Attorney, ") if office else "",
                               bg_kind_of(title), hit, clean(html.unescape(re.sub(r"<[^>]+>", " ", x.get("teaser") or "")))[:400]))
    return out


def bg_sanctions(e, lo, hi):
    H = {"Authorization": "ApiKey " + free_key("opensanctions")["key"]}
    d = rec_get("https://api.opensanctions.org/search/default?limit=15&q=" + quote(e["d"]["name"]), 600_000, H)
    out = []
    for x in d.get("results") or []:
        p = x.get("properties") or {}
        topics = p.get("topics") or []
        if x.get("schema") not in OS_SCHEMAS[e["type"]] or not topics or not bg_same(e, x.get("caption") or ""):
            continue
        kind = "sanction" if any(t.startswith("sanction") for t in topics) else "pep" if any(t.startswith("role.") for t in topics) else "listed"
        text = " ".join(str(v) for k in ("country", "nationality", "birthDate", "position", "jurisdiction", "address", "notes") for v in p.get(k) or [])
        out.append(bg_make(e, "sanctions", x.get("id"), f"{x.get('caption')}: {', '.join(OS_TOPICS.get(t, t) for t in topics)}", _ts(x.get("first_seen")),
                           f"https://www.opensanctions.org/entities/{x.get('id')}/",
                           " · ".join(filter(None, [f"{len(x.get('datasets') or [])} list{'s' if len(x.get('datasets') or []) != 1 else ''}",
                                                    ", ".join((p.get("country") or [])[:3]).upper()])), kind, x.get("caption") or "", text, standing=True))
    return out


def bg_sam(e, lo, hi):
    cls = "Individual" if e["type"] == "person" else "Firm"
    u = (f"https://api.sam.gov/entity-information/v4/exclusions?api_key={quote(free_key('sam')['key'])}"
         f"&exclusionName={quote(bg_query(e, e['d']['name']))}&classification={cls}&size=25")
    out = []
    for x in rec_get(u, 800_000).get("excludedEntity") or []:
        idn, det = x.get("exclusionIdentification") or {}, x.get("exclusionDetails") or {}
        name = idn.get("entityName") or " ".join(filter(None, [idn.get("lastName"), idn.get("firstName"), idn.get("middleName")]))
        if not bg_same(e, name if idn.get("entityName") else f"{idn.get('firstName') or ''} {idn.get('lastName') or ''}"):
            continue
        acts = (x.get("exclusionActions") or {}).get("listOfActions") or [{}]
        act, addr = acts[0], x.get("exclusionAddress") or {}
        place = ", ".join(filter(None, [addr.get("city"), addr.get("stateOrProvinceCode")]))
        out.append(bg_make(e, "sam", f"{name}:{act.get('activateDate')}:{det.get('excludingAgencyCode')}", f"Excluded from federal contracts: {name}",
                           _ts(act.get("activateDate")), "https://sam.gov/search/?index=ex&keywords=" + quote(name),
                           " · ".join(filter(None, [det.get("exclusionType"), det.get("excludingAgencyName"), place,
                                                    act.get("terminationDate") and f"until {act['terminationDate']}"])),
                           "exclusion", name, " ".join(filter(None, [place, idn.get("ueiSAM"), idn.get("cageCode")])), standing=True))
    return out


def leie_path():
    return os.path.join(DATA, "leie.json.gz")


def leie_fresh():
    try:
        return time.time() - os.path.getmtime(leie_path()) < LEIE_DAYS * 86400
    except OSError:
        return False


def leie_list():
    """HHS OIG's list of those barred from Medicare and Medicaid, kept a month as the columns it needs."""
    if leie_fresh():
        try:
            with gzip.open(leie_path(), "rt", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    _, raw, _ = fetch_bytes(LEIE_URL, 30_000_000)
    keep = ("LASTNAME", "FIRSTNAME", "MIDNAME", "BUSNAME", "GENERAL", "SPECIALTY", "DOB", "CITY", "STATE", "EXCLTYPE", "EXCLDATE")
    rows = [[r.get(k) or "" for k in keep] for r in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace")))]
    with gzip.open(leie_path() + ".tmp", "wt", encoding="utf-8") as f:
        json.dump(rows, f)
    os.replace(leie_path() + ".tmp", leie_path())
    return rows


def _ymd(s):
    s = str(s or "")
    try:
        return datetime.strptime(s, "%Y%m%d").replace(tzinfo=TZ).timestamp() if len(s) == 8 else 0.0
    except ValueError:
        return 0.0


def bg_leie(e, lo, hi):
    out, person = [], e["type"] == "person"
    # A quick first pass on one word before the full name test: the list runs to some 80,000 rows.
    words = {(_nm(n, False).split() or [""])[-1] if person else max(_nm(n).split() or [""], key=len) for n in bg_names(e)} - {""}
    for last, first, mid, bus, gen, spec, dob, city, st, typ, day in leie_list():
        name = " ".join(filter(None, [last, first, mid])) if person else bus
        if not name or person == bool(bus and not last):
            continue
        # A person by first and last name: a middle name must not stand in for the first ("Timothy John Smith").
        if not (last.lower() in words if person else any(w in _nm(bus).split() for w in words)) or not bg_same(e, f"{first} {last}" if person else name):
            continue
        shown = bus or " ".join(filter(None, [first, mid, last])).title()
        born = f"born {dob[:4]}" if len(dob) == 8 else ""
        out.append(bg_make(e, "leie", f"{name}:{day}:{city}", f"Excluded from Medicare and Medicaid: {shown}", _ymd(day), "https://exclusions.oig.hhs.gov/",
                           " · ".join(filter(None, [gen.title(), spec.title(), ", ".join(filter(None, [city.title(), st])), f"section {typ}" if typ else ""])),
                           "exclusion", name, " ".join(filter(None, [city, st, born, gen, spec])), standing=True))
    return out[:40]


def bg_sec(e, lo, hi):
    H, out, seen = edgar_head(), [], set()
    for n in bg_names(e)[:2]:
        page = bg_html(f"https://www.sec.gov/enforcement-litigation/litigation-releases?populate={quote(bg_query(e, n))}&year=All&month=All", 600_000, H)
        for row in re.findall(r'<tr class="pr-list-page-row">(.*?)</tr>', page, re.S)[:40]:
            when = re.search(r'<time datetime="([^"]+)"', row)
            link = re.search(r"release-view__respondents'><a href='([^']+)'>([^<]+)", row) or re.search(r'release-view__respondents"><a href="([^"]+)">([^<]+)', row)
            num = re.search(r'release_number">.*?view-table_subfield_value">\s*([^<]+)', row, re.S)
            if not link:
                continue
            who, at = html.unescape(link.group(2)).strip(), _ts((when.group(1) if when else "")[:19])
            hit = bg_named(e, who)
            if not hit or link.group(1) in seen or not _in(lo, hi, at):
                continue
            seen.add(link.group(1))
            out.append(bg_make(e, "sec", link.group(1), who, at, urljoin("https://www.sec.gov/", link.group(1)),
                               f"Litigation release {num.group(1).strip()}" if num else "Litigation release", "enforcement", hit))
    return out


def bg_fec(e, lo, hi):
    key, api, out = free_key("apidata")["key"], "https://api.open.fec.gov/v1", []
    if e["type"] == "company":
        for x in rec_get(f"{api}/committees/?per_page=20&q={quote(bg_query(e, e['d']['name']))}&api_key={key}", 400_000).get("results") or []:
            if not bg_same(e, x.get("name") or ""):
                continue
            out.append(bg_make(e, "fec", x.get("committee_id"), f"Committee: {x.get('name')}", _ts(x.get("first_file_date")),
                               rec_id_link("fec", x.get("committee_id") or ""), " · ".join(filter(None, [x.get("committee_type_full"), x.get("designation_full"), x.get("state")])),
                               "committee", x.get("name") or "", " ".join(filter(None, [x.get("state"), x.get("city")])), standing=True))
        return out
    a, z = _frame_days(lo, hi, "1979-01-01")
    u = f"{api}/schedules/schedule_a/?per_page=60&sort=-contribution_receipt_date&contributor_name={quote(e['d']['name'])}&api_key={key}"
    if lo > 0:
        u += f"&min_date={a}&max_date={z}"
    for x in rec_get(u, 1_500_000).get("results") or []:
        who = x.get("contributor_name") or ""
        if not bg_same(e, who):
            continue
        about = ", ".join(filter(None, [x.get("contributor_occupation"), x.get("contributor_employer") and "at " + x["contributor_employer"],
                                         x.get("contributor_city"), x.get("contributor_state")]))
        cmte = (x.get("committee") or {}).get("name") or x.get("committee_id") or ""
        out.append(bg_make(e, "fec", f"sa:{x.get('committee_id')}:{x.get('contribution_receipt_date')}:{x.get('contribution_receipt_amount')}",
                           f"{_usd(x.get('contribution_receipt_amount'))} to {cmte}", _ts(x.get("contribution_receipt_date")),
                           x.get("pdf_url") or "https://www.fec.gov/data/receipts/individual-contributions/?contributor_name=" + quote(e["d"]["name"]),
                           about, "donation", who, about, amount=x.get("contribution_receipt_amount")))
    return out


def bg_osha(e, lo, hi):
    a, z = _frame_days(lo, hi, "1972-01-01")
    flt = {"and": [{"field": "estab_name", "operator": "like", "value": f"%{bg_query(e, e['d']['name']).upper()}%"},
                   {"field": "open_date", "operator": "gt", "value": a}, {"field": "open_date", "operator": "lt", "value": z}]}
    u = "https://apiprod.dol.gov/v4/get/OSHA/inspection/json?limit=50&sort_by=open_date&sort=desc&filter_object=" + quote(json.dumps(flt))
    d = rec_get(u, 1_000_000, {"X-API-KEY": free_key("dol")["key"]})
    out = []
    for x in d.get("data") or (d if isinstance(d, list) else []):
        name = x.get("estab_name") or ""
        if not bg_same(e, name):
            continue
        place = ", ".join(filter(None, [str(x.get("site_city") or "").title(), x.get("site_state")]))
        out.append(bg_make(e, "osha", x.get("activity_nr"), f"OSHA inspection: {name.title()}", _ts(x.get("open_date")),
                           f"https://www.osha.gov/ords/imis/establishment.inspection_detail?id={x.get('activity_nr')}",
                           " · ".join(filter(None, [place, x.get("insp_type") and f"type {x['insp_type']}", x.get("close_case_date") and "closed"])),
                           "inspection", name, place))
    return out


def bg_epa(e, lo, hi):
    q = bg_query(e, e["d"]["name"]).upper()
    first = rec_get(f"https://echodata.epa.gov/echo/echo_rest_services.get_facilities?output=JSON&p_fn={quote(q)}&responseset=100", 200_000)
    qid = (first.get("Results") or {}).get("QueryID")
    if not qid:
        return []
    d = rec_get(f"https://echodata.epa.gov/echo/echo_rest_services.get_qid?output=JSON&qid={quote(str(qid))}&pageno=1&qcolumns={ECHO_COLS}", 1_500_000)
    out = []
    num = lambda v: float(re.sub(r"[^\d.]", "", str(v or "")) or 0)
    for x in (d.get("Results") or {}).get("Facilities") or []:
        name = x.get("FacName") or ""
        acts, pen, nc = num(x.get("FacFormalActionCount")), num(x.get("FacTotalPenalties")), num(x.get("FacQtrsWithNC"))
        if not bg_same(e, name) or not (acts or pen or nc or x.get("FacSNCFlg") == "Y"):
            continue
        place = ", ".join(filter(None, [str(x.get("FacCity") or "").title(), x.get("FacState")]))
        bits = [place, x.get("FacSNCFlg") == "Y" and "significant violator", nc and f"{nc:.0f} quarters out of compliance",
                acts and f"{acts:.0f} formal action{'s' if acts != 1 else ''}", pen and f"{_usd(pen)} in penalties"]
        out.append(bg_make(e, "epa", x.get("RegistryID"), f"{name.title()}: {x.get('FacComplianceStatus') or 'violations'}",
                           _ts(x.get("FacDateLastPenalty") or x.get("FacDateLastFormalAction")),
                           f"https://echo.epa.gov/detailed-facility-report?fid={x.get('RegistryID')}", " · ".join(b for b in bits if b),
                           "violation", name, place, amount=pen or None, standing=True))
    return out[:40]


def bg_cfpb(e, lo, hi):
    a, z = _frame_days(lo, hi, "2011-12-01")
    u = (f"https://www.consumerfinance.gov/data-research/consumer-complaints/search/api/v1/?search_term={quote(bg_query(e, e['d']['name']))}"
         f"&field=company&size=0&date_received_min={a}&date_received_max={z}")
    aggs = rec_get(u, 600_000).get("aggregations") or {}
    cos = [b for b in ((aggs.get("company") or {}).get("company") or {}).get("buckets") or [] if bg_same(e, b.get("key") or "")]
    issues = [b.get("key") for b in ((aggs.get("issue") or {}).get("issue") or {}).get("buckets") or []][:3] if len(cos) == 1 else []
    return [bg_make(e, "cfpb", f"{b['key']}:{a}:{z}", f"{b.get('doc_count', 0):,} consumer complaint{'s' if b.get('doc_count') != 1 else ''} about {b['key']}", 0.0,
                    "https://www.consumerfinance.gov/data-research/consumer-complaints/search/?" + urlencode({"company": b["key"], "date_received_min": a, "date_received_max": z}),
                    " · ".join(filter(None, [f"{a} to {z}", ", ".join(issues)])), "complaints", b["key"], standing=True) for b in cos]


def bg_nhtsa(e, lo, hi):
    a, z = _frame_days(lo, hi, "1966-01-01")
    q = bg_query(e, e["d"]["name"]).upper().replace("'", "''")
    u = "https://data.transportation.gov/resource/6axg-epim.json?" + urlencode({
        "$where": f"upper(manufacturer) like '%{q}%' AND report_received_date between '{a}' and '{z}T23:59:59'",
        "$order": "report_received_date DESC", "$limit": 50,
        "$select": "nhtsa_id,manufacturer,subject,component,potentially_affected,report_received_date,recall_link"})
    out = []
    for x in rec_get(u, 600_000) or []:
        if not bg_same(e, x.get("manufacturer") or ""):
            continue
        n = x.get("potentially_affected")
        out.append(bg_make(e, "nhtsa", x.get("nhtsa_id"), x.get("subject") or "Recall", _ts(x.get("report_received_date")),
                           (x.get("recall_link") or {}).get("url") or f"https://www.nhtsa.gov/recalls?nhtsaId={x.get('nhtsa_id')}",
                           " · ".join(filter(None, [x.get("nhtsa_id"), x.get("component"), n and f"{int(float(n)):,} vehicles"])), "recall", x.get("manufacturer") or ""))
    return out


BG_RUN = {k: globals()["bg_" + k] for k in BG_SRC}


# ---- running and showing

def bg_sources(e):
    st = e.get("bg_state") or {}
    out = []
    for sid, (label, types, key, mb, what) in BG_SRC.items():
        if e["type"] not in types:
            continue
        off = "needs " + BG_KEY_WORDS[key] if key and not free_key(key) else ""
        out.append({"id": sid, "label": label, "on": not off, "off": off, "key": key or "", "what": what,
                    **{k: (st.get(sid) or {}).get(k) for k in ("at", "n", "error")}})
    return out


def bg_mb(e, only=None):
    """What one background check downloads, source by source: [(label, what, MB)]."""
    rows = []
    for s in bg_sources(e):
        if not s["on"] or (only and s["id"] != only):
            continue
        label, _, _, mb, what = BG_SRC[s["id"]]
        if s["id"] == "leie":
            mb = 0.0 if leie_fresh() else LEIE_MB
            what += "" if leie_fresh() else ": the list, kept a month"
        elif s["id"] in ("courts", "doj", "sec"):
            mb *= min(len(bg_names(e)), 2 if s["id"] != "doj" else 3)
        rows.append((label, what, round(mb * FRAMING, 3)))
    return rows


def bg_run(eid, only=None):
    """Run each check that is on. Returns a message."""
    if not family_on("profiles"):
        raise ValueError(FAMILY_OFF)
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    if e["type"] not in BG_TYPES:
        raise ValueError("Background checks are for a person, a company or an agency.")
    lo, hi = frame_range(e.get("frame") or {})
    srcs = [s for s in bg_sources(e) if s["on"] and (not only or s["id"] == only)]
    if only and not srcs:
        raise ValueError("That check is off for this profile.")
    got, new, fails, state = 0, 0, [], {}
    for s in srcs:
        st = {"at": time.time(), "n": 0, "error": ""}
        try:
            hits = [r for r in BG_RUN[s["id"]](e, lo, hi) if r]
            new += len(rec_store(eid, s["id"], hits, "entity_checks"))
            st["n"] = len(hits)
            got += len(hits)
        except (DataCapReached, PullStopped):
            raise
        except HTTPError as ex:
            st["error"] = "wrong key" if ex.code in (401, 403) else "asked for a pause" if ex.code == 429 else f"answered {ex.code}"
        except Exception as ex:
            st["error"] = str(ex)[:160] or type(ex).__name__
        if st["error"]:
            fails.append(f"{s['label']}: {st['error']}")
        state[s["id"]] = st
    cur = entity_get(eid)
    if not cur:
        return "Profile deleted"
    cur.setdefault("bg_state", {}).update(state)
    if not only:
        cur["bg_at"] = time.time()
    entity_put(cur)
    msg = f"{got} possible match{'es' if got != 1 else ''}" + (f", {new} new" if new and new != got else "")
    return msg + (" · " + "; ".join(fails) if fails else "")


def bg_rows(e, which="shown"):
    lo, hi = frame_range(e.get("frame") or {})
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM entity_checks WHERE entity=? ORDER BY at DESC", (e["id"],))]
    if which == "all":
        return rows
    rows = [r for r in rows if r.get("verdict") != "no" and (r.get("standing") or not r["at"] or lo <= r["at"] <= hi)]
    return [r for r in rows if r.get("verdict") == "yes"] if which == "confirmed" else rows


def bg_view(e):
    if e["type"] not in BG_TYPES:
        return None
    rows = bg_rows(e, "all")
    lo, hi = frame_range(e.get("frame") or {})
    shown = [r for r in rows if r.get("verdict") != "no" and (r.get("standing") or not r["at"] or lo <= r["at"] <= hi)]
    groups = []
    for s in bg_sources(e):
        xs = [r for r in shown if r["src"] == s["id"]]
        if xs:
            xs.sort(key=lambda r: (r.get("verdict") != "yes", r["fit"] != "detail", -(r["at"] or 0)))
            groups.append({"src": s["id"], "label": s["label"], "hits": xs[:80], "more": max(0, len(xs) - 80),
                           "confirmed": sum(1 for r in xs if r.get("verdict") == "yes"), "weak": sum(1 for r in xs if r["fit"] == "weak" and r.get("verdict") != "yes")})
    return {"sources": bg_sources(e), "groups": groups, "at": e.get("bg_at", 0), "kinds": BG_KINDS,
            "left_out": sum(1 for r in rows if r.get("verdict") == "no")}


def bg_md(e):
    """The confirmed hits as Markdown for a report, with the FCRA line. '' when none is confirmed."""
    rows = bg_rows(e, "confirmed") if e["type"] in BG_TYPES else []
    if not rows:
        return ""
    out = ["## Background", ""]
    for sid, (label, *_rest) in BG_SRC.items():
        xs = [r for r in rows if r["src"] == sid]
        if not xs:
            continue
        out.append(f"**{label}**")
        out += [f"- {BG_KINDS.get(r['kind'], r['kind'])}: " + (f"[{r['title']}]({r['url']})" if r["url"] else r["title"])
                + (f" {r['amount']}" if r.get("amount") else "") + (f", {datetime.fromtimestamp(r['at'], TZ).strftime('%Y-%m-%d')}" if r["at"] else "") + (f" ({r['sub']})" if r["sub"] else "")
                for r in xs]
        out.append("")
    out.append(f"_{BG_FCRA}_")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- connections and timeline
# Who a profile is tied to: officers, executives, directors, parents and subsidiaries from Wikidata, SEC
# ownership filings, nonprofit filings, UK Companies House and GLEIF; the people and groups its own form
# names; the profiles that name it; and members or leaders the reader enters. Merged by name. Each opens the
# profile Piquet keeps for it, or starts one. The timeline is built from what the profile already holds:
# first report to latest, who reported first, mentions a week, and edits the change trace caught.
# Wikidata properties: (what the other one is, read forward; read backward, or None to skip that way).
# Backward reads of party, membership and employer would list thousands for a big party or company.
CONN_WD = {
    "P169": ("Chief executive", "Chief executive there"), "P488": ("Chair", "Chair there"), "P1037": ("Director", "Director there"),
    "P3320": ("Board member", "Board member there"), "P108": ("Employer", None), "P749": ("Parent", "Subsidiary"),
    "P355": ("Subsidiary", "Parent"), "P127": ("Owned by", None), "P1830": ("Owns", "Owned by"), "P112": ("Founded by", "Founded"),
    "P102": ("Party", None), "P463": ("Member of", None),
}
# A profile's own fields that name others: field, what the other one is, its likely type ('' = guess).
CONN_FIELDS = {"person": (("org", "Organization", ""), ("linked", "Linked person", "person")),
               "company": (("people", "Executive", "person"), ("parent", "Parent", "company")),
               "group": (("people", "Leader or member", "person"), ("linked", "Linked group", "group")),
               "agency": (("leader", "Leads it", "person"),)}
CONN_SRC = {"wikidata": ("Wikidata", 0.04), "edgar": ("SEC ownership filings", 0.07), "propublica": ("Nonprofit filings", 0.4)}
CONN_MAX = 300
CONN_NOT_ORG = re.compile(r"\b(?:software|app|application|protocol|display|store|service|product|device|platform|brand|suite|assistant|"
                          r"operating system|programming|website|video game|film|album|song|vehicle|model)\b", re.I)
_CONN_SEP = re.compile(r",\s*(?=director\b|officer:|other:|10\b|ten\b)", re.I)


def wd_type(desc, human=False):
    """A Wikidata entry's likely profile type from its one-line description."""
    if human:
        return "person"
    return ("agency" if re.search(r"sheriff|police|agency|bureau|department|commission|school (?:board|district)", desc, re.I) else
            "company" if re.search(r"company|corporation|airline|manufacturer|bank|business|brand|retailer|conglomerate|subsidiary|enterprise", desc, re.I) else
            "group" if re.search(r"organi[sz]ation|party|union|group|movement|militia|alliance|committee|association|insurgent|terrorist|foundation|charity", desc, re.I) else
            "person" if re.search(r"politician|actor|singer|businessperson|journalist|footballer|athlete|born|writer|lawyer|judge|executive", desc, re.I) else "")


def conn_key(name):
    """One key for the ways sources write a name: 'Jane A Roe', 'ROE JANE' and 'Jane Roe' are one."""
    k = _nm(name)
    w = [x for x in k.split() if len(x) > 1] if len(k.split()) > 2 else k.split()
    return " ".join(w) or clean(name).lower()


def conn_person_name(s):
    """'TERNUS JOHN' or 'COOK, Timothy Donald' as 'John Ternus' or 'Timothy Donald Cook'."""
    s = clean(s)
    if "," in s:
        last, first = [x.strip() for x in s.split(",", 1)]
        s = f"{first} {last}"
    else:
        w = s.split()
        if 2 <= len(w) <= 4:
            s = " ".join(w[1:] + w[:1])
    return " ".join(x if re.search(r"[a-z]", x) else x.capitalize() if len(x) > 1 else x for x in s.split())


def conn_guess(name):
    t = lookup_guess(name)
    if t == "person" and (_CORP.search(name.lower()) or len(name.split()) > 4):
        return "company" if _CORP.search(name.lower()) else "group"
    return t


def conn_sources(e):
    """The sources the Connections refresh reads for this profile: each on, or off and why."""
    out = []
    for sid, (label, mb) in CONN_SRC.items():
        off = ""
        if sid == "wikidata" and not e.get("wikidata"):
            off = "needs its Wikidata entry"
        elif sid == "edgar":
            if e["type"] not in ("person", "company"):
                continue
            off = "needs an SEC EDGAR contact" if not free_key("edgar") else "needs its SEC CIK" if not rec_id(e, "cik") else ""
        elif sid == "propublica":
            if e["type"] != "group":
                continue
            off = "needs its EIN" if not rec_id(e, "ein") else ""
        st = (e.get("conn_state") or {}).get(sid) or {}
        out.append({"id": sid, "label": label, "on": not off, "off": off, "at": st.get("at"), "n": st.get("n"), "error": st.get("error", "")})
    return out


def conn_mb(e):
    return [(s["label"], CONN_SRC[s["id"]][1]) for s in conn_sources(e) if s["on"]]


def conn_wikidata(e):
    qid = e["wikidata"]["id"]
    vals = " ".join(f"wdt:{p}" for p in CONN_WD)
    back = " ".join(f"wdt:{p}" for p, (_, b) in CONN_WD.items() if b)
    q = (f"SELECT ?p ?dir ?o ?oLabel ?oDescription ?h WHERE {{ {{ VALUES ?p {{ {vals} }} wd:{qid} ?p ?o . BIND(\"f\" AS ?dir) }} "
         f"UNION {{ VALUES ?p {{ {back} }} ?o ?p wd:{qid} . BIND(\"b\" AS ?dir) }} "
         "OPTIONAL { ?o wdt:P31 wd:Q5 . BIND(1 AS ?h) } "
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 400')
    d = rec_get("https://query.wikidata.org/sparql?format=json&query=" + quote(q), 800_000, {"Accept": "application/sparql-results+json"})
    out = []
    for b in d.get("results", {}).get("bindings", []):
        p = b.get("p", {}).get("value", "").rsplit("/", 1)[-1]
        o = b.get("o", {}).get("value", "").rsplit("/", 1)[-1]
        name = clean(b.get("oLabel", {}).get("value", ""))[:160]
        if p not in CONN_WD or not re.fullmatch(r"Q\d+", o) or not name or re.fullmatch(r"Q\d+", name):
            continue
        back = b.get("dir", {}).get("value") != "f"
        role = CONN_WD[p][1 if back else 0]
        if not role:
            continue
        desc = clean(b.get("oDescription", {}).get("value", ""))[:200]
        typ = wd_type(desc, bool(b.get("h")))
        if back and (not typ or (typ != "person" and CONN_NOT_ORG.search(desc))):
            # What names it backward is often a product it made or a store it runs, not a body.
            continue
        out.append({"name": name, "role": role, "type": typ or "group", "src": "Wikidata", "qid": o, "desc": desc,
                    "url": f"https://www.wikidata.org/wiki/{o}", "at": 0})
    return out


_OWN_ROW = re.compile(r"<tr><td valign='top'>(.*?)</td>\s*<td><a [^>]*CIK=(\d{10})\">\d+</a></td>\s*<td>([\d-]*)</td>\s*<td>(.*?)</td>", re.S)


def conn_edgar(e):
    """Officers and directors from SEC ownership filings (Forms 3, 4 and 5): for a company, who reports holding
    it; for a person, the companies they report in."""
    cik = rec_id(e, "cik")
    who = "getissuer" if e["type"] == "company" else "getowner"
    page = f"https://www.sec.gov/cgi-bin/own-disp?action={who}&CIK={cik}"
    s = bg_html(page, 400_000, edgar_head())
    out = []
    for cell, ocik, day, kind in _OWN_ROW.findall(s)[:80]:
        if who == "getissuer":
            name, typ = conn_person_name(html.unescape(re.sub(r"<[^>]+>", "", cell))), ""
        else:
            # "APPLE INC<br />Current Name:<a ...>Apple Inc.</a>": the current name when it is given.
            cur = re.search(r"Current Name:\s*<a[^>]*>(.*?)</a>", cell, re.S)
            name, typ = clean(html.unescape(re.sub(r"<[^>]+>", " ", cur.group(1) if cur else cell))), "company"
        kind = clean(html.unescape(re.sub(r"<[^>]+>", "", kind)))
        role = "; ".join(x.split(":", 1)[1].strip() if re.match(r"(?:officer|other):", x) else "10% owner" if re.match(r"10|ten", x) else x.strip().capitalize()
                         for x in _CONN_SEP.split(kind) if x.strip()) or "Insider"
        if not name:
            continue
        if who == "getissuer" and not typ:
            typ = "person" if not re.search(r"\b(?:LLC|LP|INC|CORP|FUND|TRUST|PARTNERS|CAPITAL|HOLDINGS|GROUP|LTD)\b", name, re.I) else "company"
        out.append({"name": name, "role": role if who == "getissuer" else role + " there", "type": typ, "src": "SEC ownership filings",
                    "url": f"https://www.sec.gov/cgi-bin/own-disp?action={'getowner' if who == 'getissuer' else 'getissuer'}&CIK={ocik}",
                    "at": _ts(day), "cik": ocik})
    return out


def conn_propublica(e):
    """Key employees and officers from the latest nonprofit filing ProPublica shows."""
    ein = rec_id(e, "ein")
    page = rec_id_link("ein", ein)
    s = bg_html(page, 1_500_000)
    m = re.search(r'<table class="employees[^"]*">(.*?)</table>', s, re.S)
    if not m:
        return []
    fy = re.findall(r"Fiscal Year Ending\s+([A-Z][a-z]+)\s*(?:<[^>]+>\s*)*(\d{4})", s[:m.start()])
    at = _ts(fy[-1][1]) if fy else 0
    out = []
    for cell in re.findall(r'<tr class="employee-row[^"]*">\s*<td[^>]*>(.*?)</td>', m.group(1), re.S)[:60]:
        role = re.search(r"<span>\((.*?)\)</span>", cell, re.S)
        name = clean(html.unescape(re.sub(r"<span>.*?</span>|<[^>]+>", " ", cell, flags=re.S)))
        if name:
            out.append({"name": name, "role": clean(html.unescape(role.group(1))) if role else "Officer", "type": "person", "src": "Nonprofit filings",
                        "url": page, "at": at, "sub": f"Fiscal year {fy[-1][1]}" if fy else ""})
    return out


CONN_RUN = {"wikidata": conn_wikidata, "edgar": conn_edgar, "propublica": conn_propublica}


def conn_run(eid):
    """Read each connections source that is on. Returns a message."""
    if not family_on("profiles"):
        raise ValueError(FAMILY_OFF)
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    found, fails, got = [], [], 0
    srcs = [s for s in conn_sources(e) if s["on"]]
    if not srcs:
        raise ValueError("No source is on for this profile.")
    state = e.get("conn_state") or {}
    for s in srcs:
        st = {"at": time.time(), "n": 0, "error": ""}
        try:
            xs = CONN_RUN[s["id"]](e)
            found += [dict(x, sid=s["id"]) for x in xs]
            st["n"] = len(xs)
        except (DataCapReached, PullStopped):
            raise
        except HTTPError as ex:
            st["error"] = "wrong key" if ex.code in (401, 403) else "asked for a pause" if ex.code == 429 else f"answered {ex.code}"
        except Exception as ex:
            st["error"] = str(ex)[:160] or type(ex).__name__
        if st["error"]:
            fails.append(f"{s['label']}: {st['error']}")
            # A source that failed keeps what it found last time.
            found += [x for x in e.get("conn_found") or [] if x.get("sid") == s["id"]]
        state[s["id"]] = st
        got += st["n"]
    cur = entity_get(eid)
    if not cur:
        return "Profile deleted"
    ran = {s["id"] for s in srcs}
    cur["conn_found"] = ([x for x in cur.get("conn_found") or [] if x.get("sid") not in ran] + found)[:CONN_MAX * 2]
    cur["conn_state"], cur["conn_at"] = state, time.time()
    entity_put(cur)
    return f"{got} connection{'s' if got != 1 else ''} found" + (" · " + "; ".join(fails) if fails else "")


def conn_list(e, others=None):
    """Every connection, merged by name: its roles, where each came from, and the profile Piquet keeps for it."""
    others = others if others is not None else [json.loads(d) for (d,) in db().execute("SELECT data FROM entities")]
    others = [o for o in others if o["id"] != e["id"]]
    by_qid = {(o.get("wikidata") or {}).get("id"): o for o in others if o.get("wikidata")}
    by_name = {}
    for o in others:
        for n in [o["d"]["name"]] + list(o["d"].get("aliases") or []):
            by_name.setdefault(conn_key(n), o)
    me = {conn_key(n) for n in [e["d"]["name"]] + list(e["d"].get("aliases") or []) + list(e["d"].get("abbrevs") or [])}
    rows = []
    for x in e.get("conn_found") or []:
        rows.append(dict(x))
    for x in rec_rows(e):
        if not rec_sure(x):
            continue
        if x["src"] == "wikidata" and x["kind"] == "fact":
            k, _, v = x["title"].partition(": ")
            role = {"Chief executive": "Chief executive", "Chair": "Chair", "Director": "Director", "Employer": "Employer", "Parent": "Parent",
                    "Subsidiary": "Subsidiary", "Party": "Party"}.get(k)
            if role and v:
                rows.append({"name": v, "role": role, "type": "person" if role in ("Chief executive", "Chair", "Director") else "group" if role == "Party" else "company",
                             "src": "Wikidata", "url": x["url"], "at": 0})
        elif x["src"] == "companies_house" and x["kind"] == "officer":
            raw = x["rid"].split(":off:", 1)[-1].rsplit(":", 1)[0]
            role = x["title"][len(raw):].lstrip(", ").capitalize() or "Officer"
            rows.append({"name": conn_person_name(raw), "role": role, "type": "person", "src": "UK Companies House", "url": x["url"], "at": x["at"]})
        elif x["src"] == "gleif" and x["kind"] == "ownership":
            k, _, v = x["title"].partition(": ")
            rows.append({"name": v, "role": k, "type": "company", "src": "GLEIF", "url": x["url"], "at": 0})
    for key, label, typ in CONN_FIELDS[e["type"]]:
        v = e["d"].get(key)
        for n in (v if isinstance(v, list) else [v] if v else []):
            rows.append({"name": n, "role": label, "type": typ or conn_guess(n), "src": "Profile", "url": "", "at": 0})
    for o in others:
        for key, label, _ in CONN_FIELDS[o["type"]]:
            v = o["d"].get(key)
            if any(conn_key(n) in me for n in (v if isinstance(v, list) else [v] if v else [])):
                rows.append({"name": o["d"]["name"], "role": f"Names it: {label.lower()}", "type": o["type"], "src": "Its profile", "url": "", "at": 0})
    for x in e.get("conns") or []:
        rows.append({"name": x["name"], "role": x["role"], "type": x["type"], "src": "You", "url": "", "at": x.get("added", 0), "mine": x["id"]})
    gone = set(e.get("conn_dismissed") or [])
    merged = {}
    # A name as the reader or a profile writes it comes before a filing's "ROE JANE A".
    rows.sort(key=lambda x: x["src"] not in ("You", "Profile", "Its profile"))
    for x in rows:
        k = conn_key(x["name"])
        if not k or k in me:
            continue
        c = merged.get(k)
        if not c:
            c = merged[k] = {"key": k, "name": x["name"], "type": x.get("type") or "", "roles": [], "srcs": [], "links": [], "qid": "", "desc": "",
                             "at": 0, "mine": ""}
        if x["role"] not in c["roles"]:
            c["roles"].append(x["role"])
        if x["src"] not in c["srcs"]:
            c["srcs"].append(x["src"])
        if x.get("url") and x["url"] not in c["links"]:
            c["links"].append(x["url"])
        c["qid"] = c["qid"] or x.get("qid", "")
        c["desc"] = c["desc"] or x.get("desc", "")
        c["type"] = c["type"] or x.get("type") or ""
        c["at"] = max(c["at"], x.get("at") or 0)
        c["mine"] = c["mine"] or x.get("mine", "")
    out = []
    for c in merged.values():
        if c["key"] in gone and not c["mine"]:
            continue
        p = by_qid.get(c["qid"]) or by_name.get(c["key"])
        c["profile"] = p["id"] if p else ""
        if p:
            c["type"] = p["type"]
        c["type"] = c["type"] if c["type"] in ENTITY_FORMS else conn_guess(c["name"])
        out.append(c)
    order = {"person": 0, "company": 1, "group": 2, "agency": 3}
    out.sort(key=lambda c: (not c["profile"], -len(c["srcs"]), order.get(c["type"], 4), c["name"].lower()))
    return out[:CONN_MAX]


def conn_view(e):
    xs = conn_list(e)
    return {"list": xs, "sources": conn_sources(e), "at": e.get("conn_at", 0),
            "left_out": len(set(e.get("conn_dismissed") or [])), "types": {t: f["label"] for t, f in ENTITY_FORMS.items()}}


def conn_set(eid, b):
    """Add a connection {name, role, type}, remove one of the reader's {remove: id}, leave one out {drop: key},
    or bring back every one left out {back: true}."""
    e = entity_get(eid)
    if not e:
        raise LookupError("No such profile")
    if b.get("remove"):
        e["conns"] = [x for x in e.get("conns") or [] if x["id"] != b["remove"]]
    elif b.get("drop"):
        k = str(b["drop"])[:200]
        e["conn_dismissed"] = list(dict.fromkeys((e.get("conn_dismissed") or []) + [k]))[-500:]
        e["conns"] = [x for x in e.get("conns") or [] if conn_key(x["name"]) != k]
    elif b.get("back"):
        e["conn_dismissed"] = []
    else:
        name = clean(str(b.get("name") or ""))[:120]
        if len(name) < 2:
            raise ValueError("A connection needs a name.")
        if conn_key(name) in {conn_key(n) for n in [e["d"]["name"]] + list(e["d"].get("aliases") or [])}:
            raise ValueError("That is this profile's own name.")
        typ = b.get("type") if b.get("type") in ENTITY_FORMS else conn_guess(name)
        role = clean(str(b.get("role") or ""))[:80] or ("Member" if e["type"] == "group" else "Linked")
        conns = e.setdefault("conns", [])
        if len(conns) >= 200:
            raise ValueError("200 connections entered already.")
        conns.append({"id": "c" + secrets.token_hex(4), "name": name, "role": role, "type": typ, "added": time.time()})
        e["conn_dismissed"] = [x for x in e.get("conn_dismissed") or [] if x != conn_key(name)]
    entity_put(e)
    return e


def conn_md(e, xs=None):
    xs = conn_list(e) if xs is None else xs
    if not xs:
        return ""
    out = ["## Connections", ""]
    out += [f"- **{c['name']}** ({ENTITY_FORMS[c['type']]['label'].lower()}): {', '.join(c['roles'])}. Source: {', '.join(c['srcs'])}" for c in xs]
    return "\n".join(out) + "\n"


def entity_timeline(e, held):
    """First report to latest, who reported first, mentions a week (a month over three years), and the
    edits the change trace caught in its articles. Only what the profile already holds."""
    arts = sorted((dict(x, kind=k) for k in ("about", "mentions") for x in held[k] if x.get("published")), key=lambda x: x["published"])
    if not arts:
        return {"n": 0}
    firsts, seen = [], set()
    for a in arts:
        s = a["source"].lower()
        if s not in seen:
            seen.add(s)
            firsts.append({k: a[k] for k in ("source", "title", "url", "published", "kind")})
        if len(firsts) == 5:
            break
    t0, t1 = arts[0]["published"], arts[-1]["published"]
    d0 = datetime.fromtimestamp(t0, TZ)
    monthly = t1 - t0 > 3 * 365 * 86400
    if monthly:
        start = d0.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        key = lambda ts: (lambda d: (d.year - start.year) * 12 + d.month - start.month)(datetime.fromtimestamp(ts, TZ))
        n = key(t1) + 1
        at = [datetime(start.year + (start.month - 1 + i) // 12, (start.month - 1 + i) % 12 + 1, 1, tzinfo=TZ).timestamp() for i in range(n)]
    else:
        start = (d0 - timedelta(days=d0.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        key = lambda ts: int((ts - start) // (7 * 86400))
        n = key(t1) + 1
        at = [start + i * 7 * 86400 for i in range(n)]
    buckets = [{"at": a, "about": 0, "mentions": 0} for a in at]
    for a in arts:
        buckets[min(n - 1, max(0, key(a["published"])))][a["kind"]] += 1
    peak = max(buckets, key=lambda b: b["about"] + b["mentions"])
    changes = []
    urls = list({a["url"] for a in arts})
    for i in range(0, len(urls), 400):
        part = urls[i:i + 400]
        for tid, d in db().execute(f"SELECT trace, data FROM trace_docs WHERE url IN ({','.join('?' * len(part))})", part):
            doc = json.loads(d)
            for v in (doc.get("versions") or [])[1:]:
                changes.append({"at": v.get("at", 0), "url": doc["url"], "title": v.get("title") or doc.get("title", ""), "source": doc.get("source", ""),
                                "trace": tid, "was_title": v.get("was_title", ""), "removed": len(v.get("removed") or []), "added": len(v.get("added") or [])})
    changes.sort(key=lambda c: -c["at"])
    return {"n": len(arts), "first": {k: arts[0][k] for k in ("source", "title", "url", "published")},
            "latest": {k: arts[-1][k] for k in ("source", "title", "url", "published")}, "firsts": firsts,
            "unit": "month" if monthly else "week", "buckets": buckets, "peak": peak, "changes": changes[:100]}


def timeline_md(e, tl):
    if not tl.get("n"):
        return ""
    day = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")
    out = ["## Timeline", "", f"- First report: {day(tl['first']['published'])}, {tl['first']['source']}: [{tl['first']['title']}]({tl['first']['url']})",
           f"- Latest: {day(tl['latest']['published'])}, {tl['latest']['source']}: [{tl['latest']['title']}]({tl['latest']['url']})",
           f"- Busiest {tl['unit']}: {day(tl['peak']['at'])}, {tl['peak']['about'] + tl['peak']['mentions']} articles", "", "**Who reported first**", ""]
    out += [f"- {day(x['published'])}, {x['source']}: [{x['title']}]({x['url']})" for x in tl["firsts"]]
    if tl["changes"]:
        out += ["", "**Changes after publication**", ""]
        out += [f"- {day(c['at'])}, {c['source']}: [{c['title']}]({c['url']})" + (f", headline was “{c['was_title']}”" if c["was_title"] else "")
                + (f", {c['removed']} sentence{'s' if c['removed'] != 1 else ''} taken out" if c["removed"] else "")
                + (f", {c['added']} put in" if c["added"] else "") for c in tl["changes"]]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- notes
# Editor notes and analyst notes, kept apart, dated and editable, on a whole profile or trace (owner
# p:<id> or t:<id>) or pinned to one thing in it: an article, a record, a connection or a board item.
# A report chooses which go in: editor, analyst, both or neither.
NOTE_KINDS = {"editor": "Editor notes", "analyst": "Analyst notes"}
NOTE_PINS = ("article", "record", "connection", "board")
NOTE_PICK = ("editor", "analyst", "both", "none")


def note_owner_ok(owner):
    m = re.fullmatch(r"([pt]):([\w-]{1,40})", owner or "")
    return bool(m) and bool(entity_get(m.group(2)) if m.group(1) == "p" else trace_get(m.group(2)))


def notes_list(owner, which="both"):
    """The owner's notes, oldest first; which: editor, analyst, both or none."""
    if which == "none":
        return []
    out = [json.loads(d) for (d,) in db().execute("SELECT data FROM notes WHERE owner=? ORDER BY created", (owner,))]
    return [x for x in out if which == "both" or x["kind"] == which]


def note_save(b):
    """A new note or a changed one. Its text, its kind, and what it is pinned to, if anything."""
    cur = None
    if b.get("id"):
        r = db().execute("SELECT data FROM notes WHERE id=?", (str(b["id"]),)).fetchone()
        if not r:
            raise LookupError("No such note")
        cur = json.loads(r[0])
    owner = cur["owner"] if cur else str(b.get("owner") or "")
    if not cur and not note_owner_ok(owner):
        raise LookupError("No such profile or trace")
    text = str(b.get("text", cur["text"] if cur else "") or "").strip()[:4000]
    if not text:
        raise ValueError("A note needs some text.")
    kind = b.get("kind", cur["kind"] if cur else "editor")
    if kind not in NOTE_KINDS:
        raise ValueError("A note is an editor note or an analyst note.")
    pin = b.get("pin", cur.get("pin") if cur else None)
    if isinstance(pin, dict) and pin.get("type") in NOTE_PINS and str(pin.get("ref") or "").strip():
        pin = {"type": pin["type"], "ref": str(pin["ref"])[:500], "label": clean(str(pin.get("label") or ""))[:200]}
    else:
        pin = None
    now = time.time()
    n = dict(cur or {"id": "n" + secrets.token_hex(5), "owner": owner, "created": now}, text=text, kind=kind, pin=pin,
             updated=now if cur else 0)
    with db() as c:
        c.execute("INSERT OR REPLACE INTO notes VALUES(?,?,?,?)", (n["id"], n["owner"], n["created"], json.dumps(n)))
    return n


def note_delete(nid):
    with db() as c:
        c.execute("DELETE FROM notes WHERE id=?", (nid,))


def notes_drop(owner):
    with db() as c:
        c.execute("DELETE FROM notes WHERE owner=?", (owner,))


# ---------------------------------------------------------------- cork boards
# A board on every profile (p:<id>) and story trace (t:<id>): notes, text, shapes, arrows, pen lines,
# pictures, articles, profile cards, trace reports and frames, tied with string. Drawn by the page
# itself, offline. Kept whole, one board an owner; each save carries the version it was made on.
BOARD_KINDS = ("note", "text", "rect", "ellipse", "arrow", "pen", "image", "article", "profile", "trace", "frame", "subject", "noteref", "record")
BOARD_MAX_ITEMS, BOARD_MAX_STRINGS, BOARD_MAX_BYTES = 1500, 3000, 12_000_000
BOARD_IMG_BYTES = 2_500_000
BOARD_IMG_MB, BOARD_ART_MB = 0.6, ART_MB + 0.25


def board_get(owner):
    r = db().execute("SELECT data FROM boards WHERE owner=?", (owner,)).fetchone()
    return json.loads(r[0]) if r else {"owner": owner, "items": [], "strings": [], "style": "clean", "v": 0}


def board_num(v, lo=-1e7, hi=1e7):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return max(lo, min(hi, f)) if math.isfinite(f) else 0.0


def board_clean(b):
    """A board from the page, checked: known kinds, numbers that are numbers, colours that are colours,
    pictures that are pictures, and strings that tie two items it holds."""
    def color(c, d):
        return c if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else d
    items, ids = [], set()
    for x in (b.get("items") or [])[:BOARD_MAX_ITEMS]:
        if not isinstance(x, dict) or x.get("t") not in BOARD_KINDS:
            continue
        iid = re.sub(r"[^\w-]", "", str(x.get("id") or ""))[:40] or "i" + secrets.token_hex(5)
        if iid in ids:
            continue
        ids.add(iid)
        it = {"id": iid, "t": x["t"], "x": board_num(x.get("x")), "y": board_num(x.get("y")),
              "w": board_num(x.get("w"), 0, 20000), "h": board_num(x.get("h"), 0, 20000), "color": color(x.get("color"), "")}
        for k in ("text", "title", "source", "label", "sub", "kind", "ref", "via"):
            if x.get(k) is not None:
                it[k] = clean(str(x[k]))[:2000] if k != "text" else str(x[k])[:4000]
        for k in ("url",):
            if x.get(k) and re.match(r"https?://", str(x[k])):
                it[k] = str(x[k])[:1000]
        if x.get("published"):
            it["published"] = board_num(x.get("published"), 0, 4e9)
        if x.get("fill"):
            it["fill"] = True
        if x.get("lock") is True:
            it["lock"] = True     # kept from being moved, sized or erased by accident; the list unlocks it
        if x.get("size"):
            it["size"] = board_num(x["size"], 8, 200)
        if x["t"] in ("pen", "arrow"):
            it["pts"] = [[board_num(p[0]), board_num(p[1])] for p in (x.get("pts") or [])[:4000] if isinstance(p, list) and len(p) == 2]
            if len(it["pts"]) < 2:
                continue
        if x["t"] == "image":
            src = str(x.get("src") or "")
            if not re.fullmatch(r"data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+", src) or len(src) > BOARD_IMG_BYTES * 1.4:
                continue
            it["src"] = src
        items.append(it)
    strings, sids = [], set()
    for x in (b.get("strings") or [])[:BOARD_MAX_STRINGS]:
        if not isinstance(x, dict) or x.get("a") not in ids or x.get("b") not in ids or x["a"] == x["b"]:
            continue
        sid = re.sub(r"[^\w-]", "", str(x.get("id") or ""))[:40] or "s" + secrets.token_hex(5)
        if sid in sids:
            continue
        sids.add(sid)
        strings.append({"id": sid, "a": x["a"], "b": x["b"], "color": color(x.get("color"), "#C0392B"),
                        "style": x.get("style") if x.get("style") in ("yarn", "line", "dash") else "yarn",
                        "label": clean(str(x.get("label") or ""))[:120]})
    return {"items": items, "strings": strings, "style": "sketch" if b.get("style") == "sketch" else "clean"}


def board_save(owner, b, actor="", trust=False):
    """Save a whole board. A save made on an older version than the one stored is refused with the
    newer board, so a second open page cannot quietly undo the first. Each save is a revision and each item carries
    who added it."""
    if not note_owner_ok(owner):
        raise LookupError("No such profile or trace")
    cur = board_get(owner)
    if as_int(b.get("v"), -1) != cur.get("v", 0) and not b.get("force"):
        raise RuntimeError("newer")
    new = dict(board_clean(b), owner=owner, v=cur.get("v", 0) + 1, updated=time.time())
    given = {x.get("id"): x.get("prov") for x in (b.get("items") or []) if isinstance(x, dict)}
    for x in new["items"]:
        if given.get(x["id"]) is not None:
            x["prov"] = given[x["id"]]
    prov_items(new["items"], cur.get("items") if cur.get("v") else None, actor, "drawn", trust=trust)
    raw = json.dumps(new)
    if len(raw) > BOARD_MAX_BYTES:
        raise ValueError("The board is too large to keep. Take out some pictures.")
    with db() as c:
        c.execute("INSERT OR REPLACE INTO boards VALUES(?,?,?)", (owner, new["updated"], raw))
    rev_put("board", owner, new, actor)
    return {"v": new["v"], "updated": new["updated"], "items": [{"id": x["id"], "prov": x["prov"]} for x in new["items"]]}


REV_KINDS["board"] = {"label": "Board", "need": "ab:notes", "get": lambda o: board_get(o) if note_owner_ok(o) else (_ for _ in ()).throw(LookupError("No such board")),
                      "put": lambda o, doc, actor: dict(board_get(o), **board_save(o, dict(doc, v=board_get(o).get("v", 0)), actor, trust=True))}


def board_sources(owner):
    """What the board's Add panel offers: its subject, its articles or reports, its notes, other profiles
    and traces. All from what Piquet holds."""
    kind, oid = owner.split(":", 1)
    out = {"subject": None, "articles": [], "notes": notes_list(owner), "profiles": [], "traces": [], "records": [], "connections": []}
    if kind == "p":
        e = entity_get(oid)
        if not e:
            return None
        out["subject"] = {"t": "subject", "kind": ENTITY_FORMS[e["type"]]["label"], "title": e["d"]["name"],
                          "sub": ", ".join(x for x in [e["d"].get("role"), e["d"].get("org"), e["d"].get("industry"), e["d"].get("region"),
                                                       e["d"].get("county"), e["d"].get("state")] if x)[:120]}
        h = entity_held(e, 80)
        out["articles"] = [{"t": "article", "title": x["title"], "source": x["source"], "url": x["url"], "published": x["published"],
                            "via": {"about": "About them", "mentions": "Mentions them", "maybe": "Maybe"}[k]}
                           for k in ("about", "mentions", "maybe") for x in h[k]][:150]
        out["records"] = [{"t": "record", "title": r["title"], "source": REC_SRC.get(r["src"], (r["src"],))[0], "url": r["url"],
                           "published": r["at"] or None, "via": r["sub"][:120], "ref": r["rid"]} for r in rec_rows(e) if rec_sure(r)][:150]
        out["connections"] = [{"t": "profile", "ref": c["profile"], "kind": ENTITY_FORMS[c["type"]]["label"], "title": c["name"],
                               "sub": ", ".join(c["roles"])[:120], "via": "connection"} for c in conn_list(e)][:120]
        if e["type"] in BG_TYPES:
            # Background hits go on the board only once the reader has confirmed them.
            out["records"] += [{"t": "record", "title": r["title"], "source": BG_SRC.get(r["src"], (r["src"],))[0], "url": r["url"],
                                "published": r["at"] or None, "via": r["sub"][:120], "ref": r["rid"]} for r in bg_rows(e, "confirmed")][:100]
    else:
        t = trace_get(oid)
        if not t:
            return None
        out["subject"] = {"t": "subject", "kind": "Story trace", "title": t["title"], "sub": ", ".join(t["words"])[:120]}
        out["articles"] = [{"t": "trace", "title": d["title"], "source": d["source"], "url": d["url"], "published": d["published"],
                            "via": d.get("country") or ""} for d in trace_docs(oid)][:300]
    out["profiles"] = [{"t": "profile", "ref": p["id"], "kind": ENTITY_FORMS[p["type"]]["label"], "title": p["name"], "sub": p["sub"]}
                       for p in entities_list() if "p:" + p["id"] != owner][:100]
    out["traces"] = [{"t": "trace", "ref": x["id"], "title": x["title"], "source": "Story trace", "sub": ", ".join(x.get("words") or [])}
                     for x in traces_list() if "t:" + x["id"] != owner][:50]
    return out


def board_search(q):
    """Articles Piquet holds whose headline has the words. Downloads nothing."""
    q = clean(q)[:120]
    if len(q) < 2:
        return []
    words = [w.lower() for w in q.split()][:6]
    rows = db().execute("SELECT url, source, title, published FROM articles WHERE " + " AND ".join("instr(lower(title), ?)>0" for _ in words)
                        + " ORDER BY published DESC LIMIT 40", words).fetchall()
    return [{"t": "article", "url": u, "source": s_, "title": clean(t or ""), "published": p} for u, s_, t, p in rows]


def board_gdelt(q):
    """A new search for the board: GDELT over the last three months."""
    q = clean(q)[:120]
    if len(q) < 2:
        return []
    out = []
    for x in gdelt_doc([q], 24 * 90, max_records=40):
        try:
            ts = datetime.strptime(x.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            ts = 0
        out.append({"t": "article", "url": x.get("url"), "source": x.get("domain") or "", "title": clean(x.get("title") or ""), "published": ts})
    return [x for x in out if x["url"] and x["title"]]


def board_article(url):
    """An article from a pasted link: its headline, outlet, date and a line of it."""
    if not re.match(r"https?://", url or ""):
        raise ValueError("Paste a web address.")
    final, text = fetch(url)
    h = host_of(final)
    src = REG.for_host(h) or {"name": re.sub(r"^www\.", "", h), "tier": 3, "domains": [h]}
    a = extract(final, text, src)
    if not a:
        raise ValueError("That page has no article Piquet can read.")
    return {"t": "article", "url": a["url"], "source": a["source"], "title": a["title"], "published": a["published"],
            "text": (a.get("descr") or a.get("lede") or "")[:300]}


def board_image(url):
    """A picture from a link, as a data address the board keeps. PNG, JPEG, WebP or GIF only."""
    if not re.match(r"https?://", url or ""):
        raise ValueError("Paste a web address.")
    _, raw, ctype = fetch_bytes(url, limit=BOARD_IMG_BYTES)
    kind = next((k for k, sig in (("png", b"\x89PNG"), ("jpeg", b"\xff\xd8\xff"), ("gif", b"GIF8")) if raw.startswith(sig)), None)
    if not kind and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        kind = "webp"
    if not kind:
        raise ValueError("That link is not a PNG, JPEG, WebP or GIF picture.")
    if len(raw) >= BOARD_IMG_BYTES:
        raise ValueError("That picture is over 2.5 MB.")
    return "data:image/" + kind + ";base64," + base64.b64encode(raw).decode()


# ---- board exports and placement
# One drawing of a board for everything outside its own page: the SVG export, and the board, a frame or
# its item list placed in an editorial. Live blocks draw the board as it is at each update; a frozen
# one draws the copy kept in board_snaps when it was frozen.
BOARD_KIND_LABEL = {"note": "Note", "text": "Text", "image": "Picture", "article": "Article", "trace": "Report", "frame": "Frame", "record": "Record"}
BOARD_FONT = {"clean": "system-ui,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif", "sketch": "'Segoe Print','Bradley Hand','Comic Sans MS',cursive"}


def board_owner_name(owner):
    """Whose board it is: the profile's name or the trace's title."""
    m = re.fullmatch(r"([pt]):([\w-]{1,40})", owner or "")
    if not m:
        return ""
    if m.group(1) == "p":
        e = entity_get(m.group(2))
        return (e or {}).get("d", {}).get("name") or ""
    return (trace_get(m.group(2)) or {}).get("title") or ""


def board_day(ts, long=False):
    if not ts:
        return ""
    d = datetime.fromtimestamp(ts, TZ)
    return f"{d.day} {d:%B %Y}" if long else f"{d.day} {d:%b %Y}"


def board_rect(x):
    if x.get("pts"):
        xs, ys = [p[0] for p in x["pts"]], [p[1] for p in x["pts"]]
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    return x["x"], x["y"], x["w"], x["h"]


def board_inside(f, x):
    """Whether an item lies wholly inside a frame, as the board moves a frame's contents with it."""
    r = board_rect(x)
    return x is not f and r[0] >= f["x"] and r[1] >= f["y"] and r[0] + r[2] <= f["x"] + f["w"] and r[1] + r[3] <= f["y"] + f["h"]


def board_frames(b):
    """A board's frames in reading order, as its page steps through them."""
    return sorted((x for x in b.get("items") or [] if x["t"] == "frame"), key=lambda x: (x["y"], x["x"]))


def board_pinned(x):
    return x["t"] not in ("text", "rect", "ellipse", "arrow", "pen", "frame")


def board_wrap(text, w, px, bold=False):
    """Lines of text at about this many pixels wide; the page measures, this counts letters."""
    per = max(1, int(w / (px * (0.58 if bold else 0.53))))
    out = []
    for para in str(text or "").split("\n"):
        line = ""
        for word in para.split():
            while len(word) > per:
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:per])
                word = word[per:]
            t = f"{line} {word}" if line else word
            if len(t) > per and line:
                out.append(line)
                line = word
            else:
                line = t
        out.append(line)
    return out


def board_svg(b, frame="", uid="b"):
    """The board, or one of its frames, as an SVG picture: cork, items, strings over them, then the pins."""
    e_ = lambda s: html.escape(str(s), quote=True)
    items = b.get("items") or []
    font = BOARD_FONT["sketch" if b.get("style") == "sketch" else "clean"]
    if frame:
        f = next((x for x in items if x["id"] == frame and x["t"] == "frame"), None)
        if not f:
            return ""
        box = (f["x"] - 20, f["y"] - 34, f["w"] + 40, f["h"] + 54)
    else:
        if not items:
            return ""
        rs = [board_rect(x) for x in items]
        a, c = min(r[0] for r in rs), min(r[1] for r in rs)
        box = (a - 40, c - 50, max(r[0] + r[2] for r in rs) - a + 80, max(r[1] + r[3] for r in rs) - c + 90)
    n = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
    by = {x["id"]: x for x in items}
    out = []

    def text(t, x, y, w, h, px, color, bold=False):
        lh, rows = px * 1.25, []
        for i, line in enumerate(board_wrap(t, w, px, bold)):
            if (i + 1) * lh > h + 1:
                break
            rows.append(f"<tspan x='{n(x)}' y='{n(y + i * lh + px)}'>{e_(line)}</tspan>")
        if rows:
            wt = " font-weight='700'" if bold else ""
            out.append(f"<text font-size='{n(px)}'{wt} fill='{color}'>{''.join(rows)}</text>")

    def card(x, band, band_color, title, meta, body):
        out.append(f"<rect x='{n(x['x'])}' y='{n(x['y'])}' width='{n(x['w'])}' height='{n(x['h'])}' fill='#FFFFFF' stroke='rgba(0,0,0,.25)' filter='url(#{uid}s)'/>")
        y = x["y"] + 18
        if band:
            out.append(f"<rect x='{n(x['x'])}' y='{n(x['y'] + 14)}' width='{n(x['w'])}' height='20' fill='{band_color}'/>"
                       f"<text x='{n(x['x'] + 8)}' y='{n(x['y'] + 28)}' font-size='11' font-weight='700' fill='#fff'>{e_(band.upper()[:40])}</text>")
            y = x["y"] + 40
        if meta:
            out.append(f"<text x='{n(x['x'] + 8)}' y='{n(y + 11)}' font-size='11' fill='#5B6576'>{e_(meta[:60])}</text>")
            y += 16
        text(title, x["x"] + 8, y, x["w"] - 16, x["y"] + x["h"] - y - (30 if body else 6), 14, "#17202C", True)
        if body:
            text(body, x["x"] + 8, x["y"] + x["h"] - 30, x["w"] - 16, 26, 11, "#5B6576")

    def item(x):
        c, t = x.get("color") or "", x["t"]
        X, Y, W, H = x["x"], x["y"], x["w"], x["h"]
        if t in ("note", "noteref"):
            out.append(f"<rect x='{n(X)}' y='{n(Y)}' width='{n(W)}' height='{n(H)}' fill='{c or ('#B8E1FF' if t == 'noteref' else '#FFE97A')}' filter='url(#{uid}s)'/>")
            if t == "noteref":
                out.append(f"<text x='{n(X + 10)}' y='{n(Y + 29)}' font-size='11' font-weight='700' fill='#1F3F7A'>{e_((x.get('kind') or 'Note').upper())}</text>")
            text(x.get("text") or "", X + 10, Y + (34 if t == "noteref" else 22), W - 20, H - (40 if t == "noteref" else 28), 15, "#17202C")
        elif t == "text":
            text(x.get("text") or "Text", X, Y, W, H, x.get("size") or 20, c or "#17202C", True)
        elif t in ("rect", "ellipse", "frame"):
            stroke, sw = c or ("#17202C" if t == "frame" else "#1F3F7A"), 2 if t == "frame" else 3
            fill = "rgba(255,255,255,.12)" if t == "frame" else (c or "#1F3F7A") + "33" if x.get("fill") else "none"
            dash = " stroke-dasharray='10 6'" if t == "frame" else ""
            if t == "ellipse":
                out.append(f"<ellipse cx='{n(X + W / 2)}' cy='{n(Y + H / 2)}' rx='{n(W / 2)}' ry='{n(H / 2)}' fill='{fill}' stroke='{stroke}' stroke-width='{sw}'/>")
            else:
                out.append(f"<rect x='{n(X)}' y='{n(Y)}' width='{n(W)}' height='{n(H)}' fill='{fill}' stroke='{stroke}' stroke-width='{sw}'{dash}/>")
            if t == "frame":
                out.append(f"<text x='{n(X)}' y='{n(Y - 6)}' font-size='16' font-weight='700' fill='#17202C'>{e_(x.get('title') or 'Frame')}</text>")
        elif t in ("arrow", "pen"):
            pts = x["pts"]
            stroke = c or ("#17202C" if t == "pen" else "#C0392B")
            d = " ".join(f"{n(p[0])},{n(p[1])}" for p in pts)
            out.append(f"<polyline points='{d}' fill='none' stroke='{stroke}' stroke-width='{n(x.get('size') or 3) if t == 'pen' else 3}' stroke-linecap='round' stroke-linejoin='round'/>")
            if t == "arrow":
                (ax, ay), (bx, by_) = pts[-2], pts[-1]
                ang = math.atan2(by_ - ay, bx - ax)
                p1 = (bx - 16 * math.cos(ang - .45), by_ - 16 * math.sin(ang - .45))
                p2 = (bx - 16 * math.cos(ang + .45), by_ - 16 * math.sin(ang + .45))
                out.append(f"<polyline points='{n(p1[0])},{n(p1[1])} {n(bx)},{n(by_)} {n(p2[0])},{n(p2[1])}' fill='none' stroke='{stroke}' stroke-width='3' stroke-linecap='round'/>")
        elif t == "image":
            out.append(f"<rect x='{n(X - 6)}' y='{n(Y - 6)}' width='{n(W + 12)}' height='{n(H + 12)}' fill='#fff' filter='url(#{uid}s)'/>"
                       f"<image x='{n(X)}' y='{n(Y)}' width='{n(W)}' height='{n(H)}' preserveAspectRatio='none' href='{x.get('src') or ''}'/>")
        elif t in ("article", "trace", "record"):
            when = board_day(x.get("published"))
            card(x, "", "", x.get("title") or "", " · ".join(filter(None, [x.get("source") or "", when])), x.get("text") or x.get("via") or "")
        elif t in ("profile", "subject"):
            card(x, x.get("kind") or "Profile", "#7A1F1F" if t == "subject" else "#1F3F7A", x.get("title") or "", "", x.get("sub") or "")
            if t == "subject":
                out.append(f"<rect x='{n(X - 3)}' y='{n(Y - 3)}' width='{n(W + 6)}' height='{n(H + 6)}' fill='none' stroke='#7A1F1F' stroke-width='3'/>")

    def end(x):
        if board_pinned(x):
            return x["x"] + x["w"] / 2, x["y"] + 8
        if x.get("pts"):
            return tuple(x["pts"][0])
        return x["x"] + x["w"] / 2, x["y"] + x["h"] / 2

    for x in items:
        if x["t"] == "frame":
            item(x)
    for x in items:
        if x["t"] != "frame":
            item(x)
    for s in b.get("strings") or []:
        a, z = by.get(s["a"]), by.get(s["b"])
        if not a or not z:
            continue
        (ax, ay), (bx, by_) = end(a), end(z)
        sag = min(80, math.hypot(bx - ax, by_ - ay) * .12) if s["style"] == "yarn" else 0
        cx, cy = (ax + bx) / 2, (ay + by_) / 2 + sag
        dash = " stroke-dasharray='8 6'" if s["style"] == "dash" else ""
        out.append(f"<path d='M{n(ax)},{n(ay)} Q{n(cx)},{n(cy)} {n(bx)},{n(by_)}' fill='none' stroke='{s['color']}' stroke-width='{3 if s['style'] == 'yarn' else 2}'"
                   f" stroke-linecap='round'{dash} filter='url(#{uid}t)'/>")
        if s.get("label"):
            mx, my = .25 * ax + .5 * cx + .25 * bx, .25 * ay + .5 * cy + .25 * by_
            w = len(s["label"]) * 7.2 + 10
            out.append(f"<rect x='{n(mx - w / 2)}' y='{n(my - 10)}' width='{n(w)}' height='20' fill='#FFFFF0'/>"
                       f"<text x='{n(mx)}' y='{n(my + 4)}' font-size='12' font-weight='700' fill='#17202C' text-anchor='middle'>{e_(s['label'])}</text>")
    for x in items:
        if board_pinned(x):
            px, py = x["x"] + x["w"] / 2, x["y"] + 8
            out.append(f"<circle cx='{n(px)}' cy='{n(py)}' r='6' fill='#B3261E'/><circle cx='{n(px - 2)}' cy='{n(py - 2)}' r='2' fill='rgba(255,255,255,.6)'/>")
    # The cork: the same speckle every time, so a frozen board looks the same each time it prints.
    seed, dots = 7, []
    for _ in range(260):
        vals = []
        for _ in range(4):
            seed = seed * 16807 % 2147483647
            vals.append(seed / 2147483647)
        dots.append(f"<rect x='{n(vals[0] * 160)}' y='{n(vals[1] * 160)}' width='{n(1 + vals[2] * 2.2)}' height='{n(1 + vals[3] * 2.2)}'"
                    f" fill='{'rgba(90,55,20,.18)' if vals[2] < .5 else 'rgba(255,240,210,.14)'}'/>")
    vb = " ".join(n(v) for v in box)
    desc = html.escape(board_describe(b, frame), quote=True)
    return (f"<svg xmlns='http://www.w3.org/2000/svg' class='bdsvg' viewBox='{vb}' width='{n(box[2])}' height='{n(box[3])}' font-family=\"{font}\" role='img' aria-labelledby='{uid}T' aria-describedby='{uid}D'>"
            f"<title id='{uid}T'>Cork board</title><desc id='{uid}D'>{desc}</desc>"
            f"<defs><pattern id='{uid}c' width='160' height='160' patternUnits='userSpaceOnUse'><rect width='160' height='160' fill='#C9A26B'/>{''.join(dots)}</pattern>"
            f"<filter id='{uid}s' x='-10%' y='-10%' width='120%' height='130%'><feDropShadow dx='0' dy='3' stdDeviation='4' flood-color='#28190A' flood-opacity='.35'/></filter>"
            f"<filter id='{uid}t' x='-5%' y='-5%' width='110%' height='120%'><feDropShadow dx='0' dy='2' stdDeviation='1.5' flood-color='#000' flood-opacity='.3'/></filter>"
            f"<clipPath id='{uid}k'><rect x='{n(box[0])}' y='{n(box[1])}' width='{n(box[2])}' height='{n(box[3])}'/></clipPath></defs>"
            f"<g clip-path='url(#{uid}k)'><rect x='{n(box[0])}' y='{n(box[1])}' width='{n(box[2])}' height='{n(box[3])}' fill='url(#{uid}c)'/>{''.join(out)}</g></svg>")


def board_list(b, frame=""):
    """What a board holds, as a reader's list: each item in reading order, then the strings that tie them."""
    items = b.get("items") or []
    f = next((x for x in items if x["id"] == frame and x["t"] == "frame"), None) if frame else None
    if frame and not f:
        return [], []
    keep = [x for x in items if x["t"] not in ("rect", "ellipse", "arrow", "pen", "frame") and (not f or board_inside(f, x))]
    keep.sort(key=lambda x: (round(x["y"] / 40), x["x"]))
    name = lambda x: (x.get("title") or x.get("text") or ("Picture" if x["t"] == "image" else "")).strip()
    rows = []
    for x in keep:
        when = board_day(x.get("published"))
        kind = x.get("kind") if x["t"] in ("noteref", "profile", "subject") else "Story trace" if x["t"] == "trace" and x.get("ref") else BOARD_KIND_LABEL.get(x["t"], x["t"])
        rows.append({"id": x["id"], "kind": kind or "", "name": name(x)[:400], "sub": " · ".join(filter(None, [x.get("source") or x.get("sub") or "", when])),
                     "url": x.get("url") or ""})
    ids = {x["id"]: name(x)[:80] or BOARD_KIND_LABEL.get(x["t"], x["t"]) for x in keep}
    ties = [{"a": ids[s["a"]], "b": ids[s["b"]], "label": s.get("label") or ""} for s in b.get("strings") or [] if s["a"] in ids and s["b"] in ids]
    return rows, ties


def board_describe(b, frame=""):
    """A board in words, as its reader's list reads it: how much it holds, each item in reading order, then
    what is tied to what. Carried in the board's SVG for screen readers."""
    rows, ties = board_list(b, frame)
    if not rows:
        return "An empty cork board."
    out = [f"Cork board with {len(rows)} item{'s' if len(rows) != 1 else ''} and {len(ties)} string{'s' if len(ties) != 1 else ''}."]
    out += [f"{r['kind'] or 'Item'}: {r['name'] or 'untitled'}" + (f" ({r['sub']})" if r["sub"] else "") + "." for r in rows]
    out += [f"{t['a']} tied to {t['b']}" + (f", labelled {t['label']}" if t["label"] else "") + "." for t in ties]
    return "\n".join(out)


def board_list_html(b, frame=""):
    e_ = html.escape
    rows, ties = board_list(b, frame)
    if not rows:
        return ""
    body = "".join(f"<tr><td class=bk>{e_(r['kind'])}</td><td><b>{e_(r['name'])}</b>" + (f"<small> · {e_(r['sub'])}</small>" if r["sub"] else "")
                   + (f" <a href=\"{e_(r['url'], quote=True)}\">Link</a>" if r["url"] else "") + "</td></tr>" for r in rows)
    tie = "".join(f"<li>{e_(t['a'])} — {e_(t['label']) + ' — ' if t['label'] else ''}{e_(t['b'])}</li>" for t in ties)
    return f"<table>{body}</table>" + (f"<h3>Tied together</h3><ul>{tie}</ul>" if tie else "")


def board_freeze(owner):
    """A copy of the board as it stands, for a block that holds still."""
    if not note_owner_ok(owner):
        raise LookupError("No such profile or trace")
    b = board_get(owner)
    if not b.get("items"):
        raise ValueError("This board is empty.")
    # Frozen twice with nothing changed between: the same copy serves both.
    r = db().execute("SELECT id, made, data FROM board_snaps WHERE owner=? ORDER BY made DESC LIMIT 1", (owner,)).fetchone()
    if r and json.loads(r[2]).get("v") == b.get("v"):
        return {"id": r[0], "at": r[1]}
    sid, at = secrets.token_hex(8), time.time()
    with db() as c:
        c.execute("INSERT INTO board_snaps VALUES(?,?,?,?)", (sid, owner, at, json.dumps(dict(b, name=board_owner_name(owner)))))
    return {"id": sid, "at": at}


def board_snap(sid):
    r = db().execute("SELECT data FROM board_snaps WHERE id=?", (sid,)).fetchone() if re.fullmatch(r"[0-9a-f]{16}", sid or "") else None
    return json.loads(r[0]) if r else None


def board_block(v, title=""):
    """A board, one frame of it or its item list, for a printed page: live, or the copy frozen for it."""
    e_ = html.escape
    if v.get("snap"):
        b = board_snap(v["snap"])
        name = (b or {}).get("name") or ""
    else:
        b = board_get(v["owner"]) if note_owner_ok(v.get("owner")) else None
        name = board_owner_name(v.get("owner"))
    if not b or not b.get("items"):
        return ""
    fr = next((x for x in b["items"] if x["id"] == v.get("frame") and x["t"] == "frame"), None)
    if v.get("frame") and not fr:
        return ""
    body = board_list_html(b, v.get("frame") or "") if v.get("part") == "items" else board_svg(b, v.get("frame") or "", "bd" + secrets.token_hex(3))
    if not body:
        return ""
    head = title or " · ".join(filter(None, [name or "Cork board", fr and (fr.get("title") or "Frame")]))
    when = f"<p class=bdw>As of {e_(board_day(v['at'], True))}</p>" if v.get("snap") and v.get("at") else ""
    return f"<div class='bdx{' bdl' if v.get('part') == 'items' else ''}'><div class=sh><h2>{e_(head)}</h2></div>{body}{when}</div>"


def boards_menu():
    """Boards an editorial can place: each with something on it, its frames, newest first."""
    out = []
    for owner, upd, raw in db().execute("SELECT owner, updated, data FROM boards ORDER BY updated DESC LIMIT 200").fetchall():
        b = json.loads(raw)
        if not any(x["t"] != "subject" for x in b.get("items") or []):
            continue
        name = board_owner_name(owner)
        if not name:
            continue
        out.append({"owner": owner, "name": name, "kind": "Story trace" if owner.startswith("t:") else "Profile", "updated": upd,
                    "frames": [{"id": f["id"], "title": f.get("title") or "Frame"} for f in board_frames(b)]})
    return out


# ---- a board hosted on the home network
# One session at a time, held in memory: nothing is reachable for guests unless the host started one,
# and a restart ends it. Everyone sends changes as patches ({"i": {id: item or None}, "s": {id: string
# or None}, "order", "sorder", "style"}); the last patch to touch an item wins. Guests prove themselves
# with the cookie their join gave them, only from the home network, and reach only this board.
LIVE = {"s": None}
LIVE_COND = threading.Condition()
LIVE_COLORS = ("#C0392B", "#1F6FD1", "#2F7D4F", "#B8860B", "#8E44AD", "#D35400", "#16A085", "#C2185B", "#5D6D7E", "#6D4C41")
LIVE_ASKS = {"boardimg": "a picture from a link", "boardart": "an article from a link", "boardsearch": "a GDELT search"}
LIVE_IDLE = 45  # seconds without a poll before someone drops off the people list
LIVE_JOIN_TRIES = deque(maxlen=20)  # times of wrong session codes, to slow guessing


def live_lan_url():
    """The address guests on the same Wi-Fi open. Never public_url: a session is for the home network only."""
    port = CFG.get("port", 8787)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))
            return f"http://{sk.getsockname()[0]}:{port}"
    except OSError:
        return f"http://localhost:{port}"


def live_now():
    return LIVE["s"]


def live_label(x):
    """How the session log names an item."""
    t = (x.get("title") or x.get("text") or "").strip().replace("\n", " ")
    kind = BOARD_KIND_LABEL.get(x.get("t"), {"rect": "Box", "ellipse": "Circle", "arrow": "Arrow", "pen": "Pen line", "noteref": "Note",
                                              "profile": "Profile", "subject": "Subject"}.get(x.get("t"), "Item"))
    return f"{kind} “{t[:50]}”" if t else kind


def live_log(S, who, act, what, key):
    """One line in the session log. The same person doing the same thing to the same item within half a
    minute (a note dragged twice) stays one line."""
    now = time.time()
    last = S["log"][-1] if S["log"] else None
    if last and last["who"] == who and last["act"] == act and last["key"] == key and now - last["at"] < 30:
        last["at"] = now
        return
    S["log"].append({"at": now, "who": who, "act": act, "what": what, "key": key})


def live_start(owner):
    """Host this board. Hosting it again returns the session already running."""
    if not note_owner_ok(owner):
        raise LookupError("No such profile or trace")
    with LIVE_COND:
        S = LIVE["s"]
        if S and S["owner"] != owner:
            raise ValueError(f"{board_owner_name(S['owner']) or 'Another board'} is hosted now. End that session first.")
        if not S:
            S = LIVE["s"] = {"owner": owner, "code": f"{secrets.randbelow(10 ** 6):06d}", "started": time.time(), "view": False, "export": True,
                             "locked": set(), "seq": 0, "pv": 0, "ops": deque(maxlen=600), "people": {}, "queue": {}, "answers": defaultdict(list),
                             "log": deque(maxlen=500), "removed": set()}
            live_log(S, "Host", "started", "the session", "")
        LIVE_COND.notify_all()
    return live_host_view()


def live_end():
    with LIVE_COND:
        LIVE["s"] = None
        LIVE_COND.notify_all()


def live_host_view():
    S = LIVE["s"]
    if not S:
        return {"on": False}
    url = live_lan_url() + "/join"
    return {"on": True, "owner": S["owner"], "name": board_owner_name(S["owner"]), "code": S["code"], "url": url,
            "qr": qr_svg(f"{url}?c={S['code']}", 5), "view": S["view"], "export": S["export"], "started": S["started"]}


def live_join(code, name, ip):
    """A guest joins with the session code and a name. Only from the home network."""
    if not home_client(ip):
        raise PermissionError("Only devices on the home network can join.")
    now = time.time()
    with LIVE_COND:
        S = LIVE["s"]
        if not S:
            raise LookupError("No board is being hosted right now.")
        if sum(1 for t in LIVE_JOIN_TRIES if now - t < 60) >= 10:
            raise PermissionError("Too many wrong codes. Wait a minute and try again.")
        if not secrets.compare_digest(str(code or "").strip(), S["code"]):
            LIVE_JOIN_TRIES.append(now)
            raise ValueError("That code is not right.")
        name = clean(str(name or ""))[:30].strip()
        if not name:
            raise ValueError("Type your name.")
        pid, token = "g" + secrets.token_hex(5), secrets.token_urlsafe(24)
        used = {p["color"] for p in S["people"].values()}
        color = next((c for c in LIVE_COLORS if c not in used), LIVE_COLORS[len(S["people"]) % len(LIVE_COLORS)])
        S["people"][pid] = {"name": name, "color": color, "role": "guest", "token": token, "seen": now, "x": None, "y": None, "edit": "", "sel": []}
        live_log(S, name, "joined", "", pid)
        S["pv"] += 1
        LIVE_COND.notify_all()
    return {"pid": pid, "token": token}


def live_guest(token, ip):
    """The guest a cookie belongs to, while the session runs and the device is at home."""
    S = LIVE["s"]
    if not S or not token or not home_client(ip):
        return None
    for pid, p in list(S["people"].items()):
        if p["role"] == "guest" and secrets.compare_digest(p["token"], token):
            return pid
    return None


def live_enter():
    """The host's page (any device with full access) takes a place in the session."""
    with LIVE_COND:
        S = LIVE["s"]
        if not S:
            raise LookupError("No session is running.")
        pid = "h" + secrets.token_hex(5)
        S["people"][pid] = {"name": "Host", "color": "#17202C", "role": "host", "token": "", "seen": time.time(), "x": None, "y": None, "edit": "", "sel": []}
        S["pv"] += 1
        LIVE_COND.notify_all()
    return pid


def live_removed(token):
    S = LIVE["s"]
    return bool(S and token and hashlib.sha256(token.encode()).hexdigest() in S["removed"])


def live_person(pid):
    S = LIVE["s"]
    return S and S["people"].get(pid)


def live_apply(pid, patch):
    """Apply one person's patch to the board and pass it on. A guest's change to a locked item, or any
    change while guests only view, is refused; the reply carries the board's own copy back."""
    if not isinstance(patch, dict):
        raise ValueError("Bad change")
    with LIVE_COND:
        S = LIVE["s"]
        me = S and S["people"].get(pid)
        if not me:
            raise LookupError("You are no longer in this session.")
        guest = me["role"] == "guest"
        b = board_get(S["owner"])
        items = {x["id"]: x for x in b.get("items") or []}
        order = [x["id"] for x in b.get("items") or []]
        strs = {s["id"]: s for s in b.get("strings") or []}
        sorder = [s["id"] for s in b.get("strings") or []]
        refused_i, refused_s, logs = set(), set(), []
        pi = patch.get("i") if isinstance(patch.get("i"), dict) else {}
        ps = patch.get("s") if isinstance(patch.get("s"), dict) else {}
        for iid, x in list(pi.items())[:BOARD_MAX_ITEMS]:
            iid = str(iid)
            if guest and (S["view"] or iid in S["locked"]) or (x is None and items.get(iid, {}).get("t") == "subject"):
                refused_i.add(iid)
                continue
            if x is None:
                if iid in items:
                    logs.append(("removed", live_label(items[iid]), iid))
                    del items[iid]
            elif isinstance(x, dict):
                logs.append(("changed" if iid in items else "added", live_label(x), iid))
                if iid not in items:
                    order.append(iid)
                items[iid] = dict(x, id=iid)
        for sid, x in list(ps.items())[:BOARD_MAX_STRINGS]:
            sid = str(sid)
            if guest and S["view"]:
                refused_s.add(sid)
                continue
            if x is None:
                if sid in strs:
                    logs.append(("removed", "String" + (f" “{strs[sid].get('label')}”" if strs[sid].get("label") else ""), sid))
                    del strs[sid]
            elif isinstance(x, dict):
                logs.append(("changed" if sid in strs else "added", "String" + (f" “{x.get('label')}”" if x.get("label") else ""), sid))
                if sid not in strs:
                    sorder.append(sid)
                strs[sid] = dict(x, id=sid)
        moved = not (guest and S["view"])
        if moved and isinstance(patch.get("order"), list):
            want = [str(i) for i in patch["order"] if str(i) in items]
            order = list(dict.fromkeys(want + order))
        if moved and isinstance(patch.get("sorder"), list):
            want = [str(i) for i in patch["sorder"] if str(i) in strs]
            sorder = list(dict.fromkeys(want + sorder))
        style = b.get("style") or "clean"
        if moved and patch.get("style") in ("clean", "sketch"):
            style = patch["style"]
        new = dict(board_clean({"items": [items[i] for i in order if i in items], "strings": [strs[i] for i in sorder if i in strs], "style": style}),
                   owner=S["owner"], v=b.get("v", 0) + 1, updated=time.time())
        raw = json.dumps(new)
        if len(raw) > BOARD_MAX_BYTES:
            raise ValueError("The board is too large to keep. Take out some pictures.")
        with db() as c:
            c.execute("INSERT OR REPLACE INTO boards VALUES(?,?,?)", (S["owner"], new["updated"], raw))
        # What everyone else gets is the board's own copy of each thing touched, as checked on the way in.
        kept_i = {x["id"]: x for x in new["items"]}
        kept_s = {x["id"]: x for x in new["strings"]}
        out = {"i": {i: kept_i.get(i) for i in list(pi)[:BOARD_MAX_ITEMS] if str(i) not in refused_i},
               "s": {i: kept_s.get(i) for i in list(ps)[:BOARD_MAX_STRINGS] if str(i) not in refused_s}}
        # A string that lost an end goes with it; everyone hears.
        for sid in strs:
            if sid not in kept_s:
                out["s"][sid] = None
        if moved and isinstance(patch.get("order"), list):
            out["order"] = [x["id"] for x in new["items"]]
        if moved and isinstance(patch.get("sorder"), list):
            out["sorder"] = [x["id"] for x in new["strings"]]
        if moved and patch.get("style") in ("clean", "sketch"):
            out["style"] = new["style"]
        S["seq"] += 1
        S["ops"].append({"seq": S["seq"], "by": pid, "patch": out})
        for act, what, key in logs:
            live_log(S, me["name"], act, what, key)
        LIVE_COND.notify_all()
        # Back to the sender: anything refused, and anything the check changed.
        fix = {"i": {}, "s": {}}
        for i in refused_i:
            fix["i"][i] = kept_i.get(i)
        for i in refused_s:
            fix["s"][i] = kept_s.get(i)
        for i, x in pi.items():
            if str(i) not in refused_i and (x is None) != (kept_i.get(str(i)) is None):
                fix["i"][str(i)] = kept_i.get(str(i))
        for i, x in out["s"].items():
            if x is None and ps.get(i) is not None:
                fix["s"][i] = None
        return {"seq": S["seq"], "v": new["v"], "fix": fix if fix["i"] or fix["s"] else None}


def live_hi(pid, d):
    """Where someone's pointer is, what they have selected and what they are typing in."""
    with LIVE_COND:
        p = live_person(pid)
        if not p:
            return False
        p.update(seen=time.time(), x=board_num(d.get("x")) if d.get("x") is not None else None,
                 y=board_num(d.get("y")) if d.get("y") is not None else None,
                 edit=re.sub(r"[^\w-]", "", str(d.get("edit") or ""))[:40],
                 sel=[re.sub(r"[^\w-]", "", str(i))[:40] for i in (d.get("sel") if isinstance(d.get("sel"), list) else [])[:50]])
        LIVE["s"]["pv"] += 1
        LIVE_COND.notify_all()
        return True


def live_people(S):
    now = time.time()
    return [{"id": k, "name": p["name"], "color": p["color"], "role": p["role"], "x": p["x"], "y": p["y"], "edit": p["edit"], "sel": p["sel"]}
            for k, p in S["people"].items() if now - p["seen"] < LIVE_IDLE]


def live_poll(pid, since, pv, wait=20.0):
    """Wait until something changed since `since` (patches) or `pv` (people), then say what."""
    end = time.time() + max(0.0, min(wait, 25.0))
    with LIVE_COND:
        while True:
            S = LIVE["s"]
            me = S and S["people"].get(pid)
            if not me:
                return {"ended": True}
            me["seen"] = time.time()
            if since < 0 or S["seq"] > since or S["pv"] != pv or S["answers"].get(pid) or time.time() >= end:
                break
            LIVE_COND.wait(max(0.05, end - time.time()))
        out = {"seq": S["seq"], "pv": S["pv"], "people": live_people(S), "view": S["view"], "export": S["export"], "locked": sorted(S["locked"]),
               "answers": S["answers"].pop(pid, [])}
        # since -1: where things stand, to start from.
        if since >= 0 and S["seq"] > since:
            if S["ops"] and S["ops"][0]["seq"] > since + 1:
                out["reload"] = True
            else:
                out["ops"] = [o for o in S["ops"] if o["seq"] > since and o["by"] != pid]
        if me["role"] == "host":
            out["queue"] = [dict(q, id=k) for k, q in S["queue"].items()]
        return out


def live_ask(pid, what, body):
    """A guest's download waits for the host, who approves it through the data popup."""
    if what not in LIVE_ASKS:
        raise ValueError("Unknown request")
    with LIVE_COND:
        p = live_person(pid)
        if not p:
            raise LookupError("You are no longer in this session.")
        S = LIVE["s"]
        if S["view"]:
            raise PermissionError("The host made this board view-only.")
        if sum(1 for q in S["queue"].values() if q["by"] == pid) >= 5:
            raise ValueError("Five requests are waiting already.")
        rid = secrets.token_hex(5)
        S["queue"][rid] = {"by": pid, "name": p["name"], "what": what, "label": LIVE_ASKS[what], "at": time.time(),
                           "body": {k: str(body.get(k) or "")[:1000] for k in ("url", "q")}}
        S["pv"] += 1
        LIVE_COND.notify_all()
    return rid


def live_answer(rid, ok, result=None, error=""):
    with LIVE_COND:
        S = LIVE["s"]
        q = S and S["queue"].pop(rid, None)
        if not q:
            raise LookupError("That request is gone.")
        S["answers"][q["by"]].append({"id": rid, "ok": bool(ok), "result": result if ok else None,
                                      "error": "" if ok else (str(error)[:200] or "The host turned that down.")})
        if ok:
            live_log(S, "Host", "approved", f"{q['name']}'s {q['label']}", rid)
        S["pv"] += 1
        LIVE_COND.notify_all()


def live_set(d):
    """Host controls: view-only, export for guests, locks, removing a guest."""
    with LIVE_COND:
        S = LIVE["s"]
        if not S:
            raise LookupError("No session is running.")
        if "view" in d:
            S["view"] = bool(d["view"])
        if "export" in d:
            S["export"] = bool(d["export"])
        for k, on in (("lock", True), ("unlock", False)):
            for i in (d.get(k) if isinstance(d.get(k), list) else [])[:BOARD_MAX_ITEMS]:
                i = re.sub(r"[^\w-]", "", str(i))[:40]
                (S["locked"].add if on else S["locked"].discard)(i)
        kick = str(d.get("kick") or "")
        if kick in S["people"] and S["people"][kick]["role"] == "guest":
            live_log(S, "Host", "removed", S["people"][kick]["name"], kick)
            S["removed"].add(hashlib.sha256(S["people"][kick]["token"].encode()).hexdigest())
            del S["people"][kick]
            # A new code, so the old one does not let them straight back in. Everyone still here stays.
            S["code"] = f"{secrets.randbelow(10 ** 6):06d}"
            for k in [k for k, q in S["queue"].items() if q["by"] == kick]:
                del S["queue"][k]
        S["pv"] += 1
        LIVE_COND.notify_all()


def live_leave(pid):
    with LIVE_COND:
        S = LIVE["s"]
        p = S and S["people"].pop(pid, None)
        if p:
            if p["role"] == "guest":
                live_log(S, p["name"], "left", "", pid)
            S["pv"] += 1
            LIVE_COND.notify_all()


def live_log_view():
    S = LIVE["s"]
    return [{k: e[k] for k in ("at", "who", "act", "what")} for e in reversed(S["log"])] if S else []


# The page a guest gets: the board and nothing else from Piquet. Built from the main page's own styles,
# board dialog and board code, so the two never drift apart.
GUEST_PRELUDE = r"""
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
for (const ev of ["click", "auxclick"]) document.addEventListener(ev, e => {
  const a = e.target.closest && e.target.closest("a[href]");
  if (a && /^\s*(javascript|data|vbscript):/i.test(a.getAttribute("href"))) { e.preventDefault(); e.stopImmediatePropagation(); }
}, true);
let toastT;
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.style.display = "block"; clearTimeout(toastT); toastT = setTimeout(() => t.style.display = "none", 3600); }
async function api(path, opt = {}) {
  const r = await fetch(path, { ...opt, headers: { "X-Piquet": "1", ...(opt.headers || {}) } });
  if (!r.ok) { let e = `${r.status}`; try { e = (await r.json()).error || e; } catch (_) {} if (r.status === 401 || r.status === 410) liveGone(e); throw new Error(e); }
  return (r.headers.get("content-type") || "").includes("json") ? r.json() : r.text();
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
async function fetchBlob(path) { const r = await fetch(path, { headers: { "X-Piquet": "1" } }); if (!r.ok) { let e = `${r.status}`; try { e = (await r.json()).error || e; } catch (_) {} throw new Error(e); } return r.blob(); }
const tstamp = ts => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
const askData = async () => true;
"""


def guest_page():
    with open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8") as f:
        s = f.read()
    head = s[:s.index("</head>")].replace("<title>Piquet</title>", "<title>Cork board</title>")
    cut = lambda a: s[s.index(a):s.index("</dialog>", s.index(a)) + len("</dialog>")]
    js = lambda name: open(os.path.join(ROOT, "web", "js", name + ".js"), encoding="utf-8").read()
    board, ctl = js("board"), js("controls")
    i = ctl.index("function confirmDo(")
    confirm = ctl[i:ctl.index("\n}\n", i) + 3]
    boot = json.dumps({"owner": LIVE["s"]["owner"], "name": board_owner_name(LIVE["s"]["owner"])})
    return (head + "<style>body.guest{background:#2B2118}.gend{position:fixed;inset:0;display:grid;place-items:center;padding:16px;text-align:center;"
            "background:var(--base);color:var(--text);z-index:10}</style></head><body class=guest>"
            + cut('<dialog id="bddlg"') + cut('<dialog id="cfmdlg"') + "<div class=toast id=toast role=status></div>"
            + "<script>" + GUEST_PRELUDE + f"window.GUEST = {boot};\n" + confirm
            + "$$('dialog [data-close]').forEach(b => b.onclick = () => b.closest('dialog').close());\n" + board + "\nliveGuestBoot();\n</script></body></html>")


JOIN_PAGE = """<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Join the board</title><link rel=icon href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="manifest" href="/manifest.webmanifest">
<style>:root{color-scheme:light dark;--bg:#F4F5F7;--fg:#17202C;--mu:#5B6576;--ln:#C9CED6}
@media (prefers-color-scheme:dark){:root{--bg:#0E1116;--fg:#E6E9EE;--mu:#9AA3B2;--ln:#2A313C}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}
main{width:min(380px,100% - 32px)}h1{font-size:22px;margin:8px 0 4px}p{color:var(--mu);margin:0 0 14px}label{display:grid;gap:4px;margin-bottom:10px;font-size:14px;color:var(--mu)}
input,button{font:inherit;width:100%;box-sizing:border-box;padding:10px 12px;border-radius:8px;border:1px solid var(--ln);background:transparent;color:var(--fg)}
button{margin-top:4px;background:var(--fg);color:var(--bg);border:0;cursor:pointer}.bad{color:#E5484D;min-height:1.5em}</style></head>
<body><main><h1>{title}</h1><p>{sub}</p>{form}</main>
<script>
const f = document.getElementById("jf");
if (f) f.onsubmit = async e => { e.preventDefault(); const bad = document.getElementById("bad"); bad.textContent = "";
  const r = await fetch("/api/live/join", { method: "POST", headers: { "Content-Type": "application/json", "X-Piquet": "1" },
    body: JSON.stringify({ name: f.name.value, code: f.code.value }) });
  if (r.ok) { location.replace("/"); return; } try { bad.textContent = (await r.json()).error; } catch (_) { bad.textContent = "That did not work."; } };
</script></body></html>"""


def join_page(code=""):
    S = LIVE["s"]
    if not S:
        return JOIN_PAGE.replace("{title}", "No board right now").replace("{sub}", "Nothing is being hosted. Ask the host to start a session.").replace("{form}", "")
    form = (f"<form id=jf><label>Your name<input name=name maxlength=30 autocomplete=nickname required autofocus></label>"
            f"<label>Session code<input name=code inputmode=numeric maxlength=6 pattern='[0-9]{{6}}' value='{html.escape(re.sub(r'[^0-9]', '', code)[:6])}' required></label>"
            f"<button>Join</button><p class=bad id=bad></p></form>")
    return (JOIN_PAGE.replace("{title}", "Join the cork board").replace("{sub}", html.escape(board_owner_name(S["owner"]) or "A cork board"))
            .replace("{form}", form))


def notes_md(owner, which="both"):
    """The notes a report takes, as Markdown lines under their own headings."""
    out = []
    for k, label in NOTE_KINDS.items():
        xs = [x for x in notes_list(owner, which) if x["kind"] == k]
        if not xs:
            continue
        out += ["", f"## {label}", ""]
        for x in xs:
            on = f" (on {x['pin']['label'] or x['pin']['ref']})" if x.get("pin") else ""
            out.append(f"- {when_text(x['created'])}" + (f", edited {when_text(x['updated'])}" if x.get("updated") else "") + f"{on}: "
                       + x["text"].replace("\n", "\n  "))
    return out


# ---------------------------------------------------------------- reports
# A report on a profile or a story trace: the parts picked, over a time frame, from what Piquet already
# holds (it downloads nothing). Each is a copy kept as made: its Markdown, and the cork board frozen for
# it. It exports as Markdown, a text file or a PDF; goes to dossiers once; or goes into a dossier's
# editorial, placed by hand (block kind "rep") or as special edition pages after the cover (layout key
# "special"), which the cover names. No branding: the report is the editor's own.
REP_PARTS = {"summary": "Summary", "timeline": "Timeline", "news": "News", "records": "Records", "background": "Background",
             "connections": "Connections", "social": "Own words and social", "changes": "Changes", "board": "Cork board",
             "editor": "Editor notes", "analyst": "Analyst notes",
             # A trace's own tabs, so everything on its page can go in a report or an editorial.
             "overview": "Overview", "headlines": "Headline and figures", "citations": "Citations", "spread": "Spread"}
REP_TRACE_ONLY = ("overview", "headlines", "citations", "spread")
REP_FOR = {"p": tuple(k for k in REP_PARTS if k not in REP_TRACE_ONLY),
           "t": ("summary", "overview", "timeline", "news", "headlines", "citations", "spread", "changes", "board", "editor", "analyst")}
REP_NEWS_MAX, REP_KEEP, REP_RX = 80, 200, re.compile(r"r[0-9a-f]{10}")


def rep_owner(owner):
    """(kind 'p' or 't', the profile or trace) of an owner like p:<id>, or raises."""
    m = re.fullmatch(r"([pt]):([\w-]{1,40})", owner or "")
    x = (entity_get(m.group(2)) if m.group(1) == "p" else trace_get(m.group(2))) if m else None
    if not x:
        raise LookupError("No such profile or trace")
    return m.group(1), x


def rep_body(md):
    """A part's Markdown without the heading the profile's own functions put on it."""
    lines = md.splitlines() if isinstance(md, str) else list(md)
    while lines and (not lines[0].strip() or lines[0].startswith("## ")):
        lines.pop(0)
    return "\n".join(lines).strip()


def rep_day(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d") if ts else "undated"


def rep_link(t, u):
    t = str(t or "").replace("[", "(").replace("]", ")").strip() or u
    return f"[{t}]({u})" if u else t


def rep_profile_parts(e, want, frame):
    e2 = dict(e, frame=frame)
    lo, hi = frame_range(frame)
    held = entity_held(e2, 4000)
    tl = entity_timeline(e2, held)
    out = {}
    if "summary" in want:
        F, d = ENTITY_FORMS[e["type"]], e["d"]
        L = [f"**{F['label']}.** " + ((e.get("wikidata") or {}).get("description") or "").strip()]
        for key, label, shape, _ in F["fields"]:
            v = d.get(key)
            if key != "name" and v:
                L.append(f"- {label}: {', '.join(v) if shape == 'list' else v}")
        ids = [f"{REC_IDS[k][0]} {v['v']}" for k, v in (e.get("ids") or {}).items() if k in REC_IDS]
        if ids:
            L.append(f"- Identifiers: {', '.join(ids)}")
        L += ["", f"{len(held['about'])} articles about them and {len(held['mentions'])} that mention them, {frame_label(frame).lower()}."]
        out["summary"] = "\n".join(L)
    if "timeline" in want:
        out["timeline"] = rep_body(timeline_md(e2, dict(tl, changes=[])))
    if "news" in want:
        L = []
        for k, label in (("about", "About them"), ("mentions", "Mentions them")):
            xs = held[k][:REP_NEWS_MAX]
            if xs:
                L += [f"**{label}**", ""] + [f"- {rep_day(x['published'])}, {x['source']}: {rep_link(x['title'], x['url'])}" for x in xs]
                if len(held[k]) > len(xs):
                    L.append(f"- And {len(held[k]) - len(xs)} more")
                L.append("")
        out["news"] = "\n".join(L).strip()
    if "records" in want:
        rows = [r for r in rec_rows(e2) if rec_sure(r)]
        L = []
        for s in rec_sources(e):
            xs = [r for r in rows if r["src"] == s["id"]]
            if xs:
                L += [f"**{s['label']}**", ""]
                L += [f"- {rep_link(r['title'], r.get('url'))}" + (f" {r['amount']}" if r.get("amount") else "")
                      + (f", {rep_day(r['at'])}" if r.get("at") else "") + (f" ({r['sub']})" if r.get("sub") else "") for r in xs[:60]]
                L.append("")
        out["records"] = "\n".join(L).strip()
    if "background" in want:
        out["background"] = rep_body(bg_md(e2))
    if "connections" in want:
        out["connections"] = rep_body(conn_md(e))
    if "social" in want:
        L = []
        for kind, label in (("own", "In their own words"), ("social", "On social media")):
            xs = ent_posts(e2, kind, 60)
            if xs:
                L += [f"**{label}**", ""] + [f"- {rep_day(x.get('published'))}, {x.get('source') or host_of(x['url'])}: {rep_link(x['title'], x['url'])}" for x in xs]
                L.append("")
        accts = [a["url"] for a in e.get("accounts") or []] + [x["url"] if isinstance(x, dict) else str(x) for x in e.get("links") or []]
        if accts:
            L += ["**Accounts**", ""] + [f"- {u}" for u in dict.fromkeys(accts)]
        out["social"] = "\n".join(L).strip()
    if "changes" in want:
        out["changes"] = "\n".join(f"- {rep_day(c['at'])}, {c['source']}: {rep_link(c['title'], c['url'])}"
                                   + (f", headline was “{c['was_title']}”" if c["was_title"] else "")
                                   + (f", {c['removed']} sentence{'s' if c['removed'] != 1 else ''} taken out" if c["removed"] else "")
                                   + (f", {c['added']} put in" if c["added"] else "") for c in tl.get("changes") or [])
    return out


def rep_trace_parts(t, want, frame, opts=None):
    """A trace's parts as Markdown over the time frame; the citations graph and the spread map as SVG too, under
    the key with ":html". opts: sum (counts and the top items instead of every item), n (how many at most)."""
    opts = opts or {}
    v = trace_view(t["id"])
    lo, hi = frame_range(frame)
    docs = [d for d in v["docs"] if lo <= (d.get("published") or 0) <= hi]
    summ, cap = bool(opts.get("sum")), max(0, as_int(opts.get("n"), 0))
    out = {}
    trace_tab_parts(t, v, docs, want, frame, summ, cap, out)
    if "summary" in want:
        st = v["stats"]
        L = [f"Words: {', '.join(t['words'])}. Started {rep_day(t['created'])}. "
             + (f"Ended {rep_day(t['ended'])}: {t['end_reason']}." if t["status"] == "ended" else "Still running."), "",
             f"{len(docs)} reports from {len({d['source'] for d in docs})} outlets, {frame_label(frame).lower()}"
             + (f" ({st['reports']} in all)." if len(docs) != st["reports"] else ".")]
        if v["origin"]:
            L += ["", f"{trace_origin_label(v['origin'])}: {v['origin']['outlet']} ({v['origin']['why']})."]
        out["summary"] = "\n".join(L)
    if "timeline" in want and docs and summ:
        days = Counter(rep_day(d["published"]) for d in docs)
        L = [f"- First report: {rep_day(docs[0]['published'])}, {docs[0]['source']}: {rep_link(docs[0]['title'], docs[0]['url'])}",
             f"- Latest: {rep_day(docs[-1]['published'])}, {docs[-1]['source']}: {rep_link(docs[-1]['title'], docs[-1]['url'])}", "", "**Reports a day**", ""]
        L += [f"- {d_}: {n_}" for d_, n_ in sorted(days.items())[-(cap or 60):]]
        out["timeline"] = "\n".join(L)
    elif "timeline" in want and docs:
        firsts, seen = [], set()
        for d in docs:
            if d["source"].lower() not in seen:
                seen.add(d["source"].lower())
                firsts.append(d)
        L = [f"- First report: {rep_day(docs[0]['published'])}, {docs[0]['source']}: {rep_link(docs[0]['title'], docs[0]['url'])}",
             f"- Latest: {rep_day(docs[-1]['published'])}, {docs[-1]['source']}: {rep_link(docs[-1]['title'], docs[-1]['url'])}", "", "**Who reported first**", ""]
        L += [f"- {rep_day(d['published'])}, {d['source']}" + (f" ({d['country']})" if d.get("country") else "") + f": {rep_link(d['title'], d['url'])}" for d in firsts[:5]]
        out["timeline"] = "\n".join(L)
    if "news" in want and summ:
        outs = Counter(d["source"] for d in docs)
        L = [f"{len(docs)} reports from {len(outs)} outlets.", "", "**Most reports**", ""] + [f"- {o}: {n_}" for o, n_ in outs.most_common(cap or 15)]
        out["news"] = "\n".join(L)
    elif "news" in want:
        most = cap or REP_NEWS_MAX * 2
        L = [f"{i}. {rep_day(d['published'])}, {d['source']}" + (f" ({d['country']})" if d.get("country") else "") + f": {rep_link(d['title'], d['url'])}"
             + (f" · cites {', '.join(d['cites'])}" if d.get("cites") else "") for i, d in enumerate(docs[:most], 1)]
        if len(docs) > most:
            L.append(f"And {len(docs) - most} more")
        out["news"] = "\n".join(L)
    if "changes" in want:
        out["changes"] = "\n".join(f"- {rep_day(e['at'])}, {e['source']}: {len(e.get('removed') or [])} sentences out, {len(e.get('added') or [])} in"
                                   + (f"; headline was “{e['was_title']}”" if e.get("was_title") else "") for e in v["edits"] if lo <= (e.get("at") or 0) <= hi)
    return out


def trace_tab_parts(t, v, docs, want, frame, summ, cap, out):
    """Overview, Headline and figures, Citations and Spread, as the trace's page has them, over the frame."""
    ids = {d["n"] for d in docs}
    st = v["stats"]
    if "overview" in want and docs:
        o = v.get("origin") or {}
        od = v["docs"][o["n"]] if o.get("n") is not None and o["n"] < len(v["docs"]) else docs[0]
        outs, cs = {d["source"] for d in docs}, {d.get("country") for d in docs if d.get("country")}
        L = [f"- {len(docs)} reports from {len(outs)} outlets in {len(cs)} countries, {rep_day(docs[0]['published'])} to {rep_day(docs[-1]['published'])}"]
        if frame.get("mode") == "all":
            L += [f"- {st['read']} read in full, {st['edits']} edits caught, {st['per_day']} reports a day, {st['wire_share']}% credit AP, Reuters or AFP"]
            L += [f"- {k}: {round(x / 3600, 1)} hours" for k, x in (("To reach 5 outlets", st.get("to5")), ("To half of all reports", st.get("half"))) if x is not None]
        L += ["", f"**Likely first:** {o.get('outlet') or od['source']}, {rep_day(od['published'])}: {rep_link(od['title'], od['url'])}" + (f". {o['why']}." if o.get("why") else "")]
        cited = Counter(c for d in docs for c in d.get("cites") or [])
        if cited:
            L += ["", "**Most credited**", ""] + [f"- {k}: {n_}" for k, n_ in cited.most_common(cap or 8)]
        out["overview"] = "\n".join(L)
    if "headlines" in want:
        heads = [h for h in v["headlines"] if h["n"] in ids]
        figs = [f for f in v["figures"] if f["n"] in ids]
        if summ and heads:
            heads = [heads[0]] + ([heads[-1]] if len(heads) > 1 else [])
        L = (["**How the headline changed**", ""] + [f"- {rep_day(h['ts'])}, {h['source']}: {rep_link(h['title'], (v['docs'][h['n']] or {}).get('url'))}" for h in heads[:cap or 60]]
             + (["", f"And {len(v['headlines']) - 2} headlines between"] if summ and len(v["headlines"]) > 2 else [])) if heads else []
        if figs:
            L += ["", "**Figures as they appeared**", ""] + [f"- {f['figure']}: first in {f['source']}, {rep_day(f['ts'])}" for f in figs[:cap or 60]]
        if L:
            out["headlines"] = "\n".join(L)
    if "citations" in want and docs:
        by, of = defaultdict(Counter), defaultdict(Counter)
        for d in docs:
            for c in d.get("cites") or []:
                by[d["source"]][c] += 1
                of[c][d["source"]] += 1
        L = []
        if of:
            L += ["**Who is credited, and by whom**", ""] + [f"- {o}: by {', '.join(f'{k} ({n_})' if n_ > 1 else k for k, n_ in of[o].most_common(cap or 12))}"
                                                           for o in sorted(of, key=lambda o: -sum(of[o].values()))[:cap or 40]]
        if by and not summ:
            L += ["", "**Who each outlet credits**", ""] + [f"- {o}: {', '.join(by[o])}" for o in sorted(by)][:cap or 60]
        gs = [g_ for g_ in v.get("pictures") or [] if g_["first"] in ids]
        if gs:
            L += ["", "**Pictures**", ""] + [f"- First carried by {g_['source']}, {rep_day(v['docs'][g_['first']]['published'])}" + (f"; then {', '.join(g_['outlets'][1:8])}" if g_["n"] > 1 else "; no one else used it")
                                             for g_ in gs[:cap or 20]]
            diff = [(d["source"], c["outlet"]) for d in docs for c in (d.get("pic") or {}).get("cited") or [] if not c["same"]]
            if diff:
                L += [f"- {a} credits {b} but uses a different picture" for a, b in list(dict.fromkeys(diff))[:cap or 20]]
        if not L:
            L = ["No report in this frame credits another outlet."]
        out["citations"] = "\n".join(L)
        out["citations:html"] = [trace_cite_svg(v, docs, cap or (12 if summ else 30))]
    if "spread" in want and docs:
        cs = {}
        for d in docs:
            if d.get("country"):
                x = cs.setdefault(d["country"], {"n": 0, "first": d, "outlets": set()})
                x["n"] += 1
                x["outlets"].add(d["source"])
        rows = sorted(cs.items(), key=lambda kv: kv[1]["first"]["published"])
        if summ:
            rows = sorted(rows, key=lambda kv: -kv[1]["n"])[:cap or 8]
        L = [f"- {name}: {x['n']} report{'s' if x['n'] != 1 else ''}, first {rep_day(x['first']['published'])} by {x['first']['source']}" for name, x in rows[:cap or 80]]
        out["spread"] = "\n".join(L) if L else "No report in this frame names its country."
        svg = trace_spread_svg(cs)
        if svg:
            out["spread:html"] = [svg]


def trace_cite_svg(v, docs, lanes_max=30):
    """Who reported when, a row an outlet, and who credits whom, the likely first report marked: for a page or a PDF."""
    if not docs:
        return ""
    e_ = html.escape
    t0, t1 = docs[0]["published"], max(docs[-1]["published"], docs[0]["published"] + 60)
    lanes = list(dict.fromkeys(d["source"] for d in docs))[:lanes_max]
    W, LW, RH = 900, 150, 16
    H = len(lanes) * RH + 40
    X = lambda ts: LW + 10 + (ts - t0) / (t1 - t0) * (W - LW - 24)
    Y = lambda s_: 28 + lanes.index(s_) * RH
    ids = {d["n"]: d for d in docs if d["source"] in lanes}
    first = {}
    for d in docs:
        first.setdefault(d["source"], d)
    o = (v.get("origin") or {}).get("n")
    lines = []
    for e in v.get("edges") or []:
        a, b_ = ids.get(e["from"]), ids.get(e["to"]) if e.get("to") is not None else None
        if a and b_:
            x1, y1, x2, y2 = X(a["published"]), Y(a["source"]), X(b_["published"]), Y(b_["source"])
            lines.append(f'<path d="M{x1:.0f},{y1} C{(x1 + x2) / 2:.0f},{y1} {(x1 + x2) / 2:.0f},{y2} {x2:.0f},{y2}" fill="none" stroke="#7A5CC4" stroke-width="1" opacity=".6"/>')
    dots = "".join(f'<circle cx="{X(d["published"]):.0f}" cy="{Y(d["source"])}" r="{6 if d["n"] == o else 3.5}" fill="{"#C0392B" if d["n"] == o else "#2F5BD3"}"'
                   + (' stroke="#17202C" stroke-width="1.5"' if d["n"] == o else "") + "/>" for d in ids.values())
    tag = ""
    if o in ids:
        od = ids[o]
        tag = f'<text x="{X(od["published"]) + 9:.0f}" y="{Y(od["source"]) - 7}" font-size="10" font-weight="700" fill="#C0392B">Likely first</text>'
    labels = "".join(f'<text x="{LW - 6}" y="{Y(s_) + 4}" font-size="10" text-anchor="end" fill="#5B6576">{e_(s_[:24])}</text>' for s_ in lanes)
    ticks = "".join(f'<text x="{X(t0 + (t1 - t0) * i / 3):.0f}" y="12" font-size="9" fill="#5B6576" text-anchor="{["start", "middle", "middle", "end"][i]}">{e_(rep_day(t0 + (t1 - t0) * i / 3))}</text>' for i in range(4))
    return (f'<figure class=rbd><svg viewBox="0 0 {W} {H}" role="img" aria-label="Who reported when and who credits whom" style="width:100%;height:auto">'
            f'<rect width="{W}" height="{H}" fill="#fff"/>{ticks}{"".join(lines)}{dots}{tag}{labels}</svg>'
            f'<figcaption>A row an outlet, a dot a report; lines join a report to the earlier one it credits. Red: the likely first report.</figcaption></figure>')


def trace_spread_svg(cs):
    """Where a story was reported: each country by its count, on the world map."""
    if not cs:
        return ""
    mx = max(x["n"] for x in cs.values())
    dots = []
    for name, x in cs.items():
        pt = country_pt(name)
        if pt:
            dots.append((pt[0], pt[1], 3 + 9 * math.sqrt(x["n"] / mx), "#C0392B", "", name, mark_data(k="Reports from here", h=name, n=f"{x['n']:,} reports")))
    svg = map_svg((-170.0, -56.0, 180.0, 76.0), dots, w=900)
    return f"<figure class=rbd>{svg}<figcaption>A circle a country, sized by its reports.</figcaption></figure>" if svg else ""


def rep_make(b):
    """Build a report from the dialog's choices and keep it. Downloads nothing."""
    owner = str(b.get("owner") or "")
    if owner[:2] in ("w:", "g:", "c:"):
        return spread_make(b)
    kind, x = rep_owner(owner)
    want = [k for k in REP_FOR[kind] if k in (b.get("parts") or [])]
    if not want:
        raise ValueError("Pick at least one part.")
    frame = frame_clean(b.get("frame"), x.get("frame") if kind == "p" else None) if b.get("frame") else (x.get("frame") if kind == "p" else None) or {"mode": "all"}
    name = x["d"]["name"] if kind == "p" else x["title"]
    md = rep_profile_parts(x, want, frame) if kind == "p" else rep_trace_parts(x, want, frame, {"sum": bool(b.get("sum")), "n": as_int(b.get("n"), 0)})
    for k in ("editor", "analyst"):
        if k in want:
            md[k] = rep_body(notes_md(owner, k))
    parts = []
    for k in want:
        if k == "board":
            bd = board_get(owner)
            if not bd.get("items"):
                continue
            frames = {f["id"]: f for f in board_frames(bd)}
            pick = [f for f in (b.get("frames") or []) if f in frames] if isinstance(b.get("frames"), list) else []
            snap = board_freeze(owner)
            rows = []
            for f in pick or [""]:
                items, ties = board_list(bd, f)
                rows += ([f"**{frames[f].get('title') or 'Frame'}**", ""] if f else []) + [f"- {r['kind']}: {rep_link(r['name'], r['url'])}" + (f" · {r['sub']}" if r["sub"] else "") for r in items]
                rows += [f"- Tied: {t_['a']} — {t_['label'] + ' — ' if t_['label'] else ''}{t_['b']}" for t_ in ties] + [""]
            parts.append({"key": k, "title": REP_PARTS[k], "md": "\n".join(rows).strip(), "board": {"snap": snap["id"], "at": snap["at"], "frames": pick}})
            continue
        body = (md.get(k) or "").strip()
        if body:
            parts.append({"key": k, "title": REP_PARTS[k], "md": body, **({"html": md[k + ":html"]} if md.get(k + ":html") else {})})
    if not parts:
        raise ValueError("Nothing to report in those parts over this time frame.")
    rid = "r" + secrets.token_hex(5)
    title = clean(str(b.get("title") or ""))[:120] or f"{name}: report"
    r = {"id": rid, "owner": owner, "name": name, "title": title, "kind": ENTITY_FORMS[x["type"]]["label"] if kind == "p" else "Story trace",
         "frame": frame, "frame_text": frame_label(frame), "created": time.time(), "parts": parts}
    return rep_store(r)


def rep_store(r):
    """Keep a report made. The oldest go past the limit, unless an editorial or a dossier still names them."""
    rid = r["id"]
    keep = rep_in_use()
    with db() as c:
        c.execute("INSERT INTO reports_p VALUES(?,?,?,?)", (rid, r["owner"], r["created"], json.dumps(r)))
        old = [i for (i,) in c.execute("SELECT id FROM reports_p ORDER BY created DESC LIMIT -1 OFFSET ?", (REP_KEEP,)) if i not in keep]
        c.executemany("DELETE FROM reports_p WHERE id=?", [(i,) for i in old])
    return rep_brief(r)


def rep_in_use():
    """Reports an editorial or a dossier's attachment still places."""
    lays = [p.get("layout") or {} for p in pubs().values()] + [d["format"].get("layout") or {} for d in dossiers()]
    out = {lay.get("special") for lay in lays if lay.get("special")}
    for lay in lays:
        out |= {(x.get("v") or {}).get("rid") for x in ((lay.get("plan") or {}).get("blocks") or []) if x.get("k") == "rep"}
    return out - {None, ""}


def rep_get(rid):
    r = db().execute("SELECT data FROM reports_p WHERE id=?", (rid,)).fetchone() if REP_RX.fullmatch(str(rid or "")) else None
    return json.loads(r[0]) if r else None


def rep_brief(r):
    return ({k: r[k] for k in ("id", "owner", "name", "title", "kind", "frame_text", "created")} | {"parts": [{"key": p["key"], "title": p["title"]} for p in r["parts"]]}
            | ({"form": r["form"], "pic": bool(r.get("img"))} if r.get("form") else {}))


def rep_list(owner=""):
    rows = db().execute("SELECT data FROM reports_p" + (" WHERE owner=?" if owner else "") + " ORDER BY created DESC LIMIT 60", (owner,) if owner else ()).fetchall()
    return [rep_brief(json.loads(d)) for (d,) in rows]


def rep_delete(rid):
    if rid in rep_in_use():
        raise ValueError("An editorial or a dossier still places this report. Take it out there first.")
    # To Recently deleted, from where it can be restored.
    return trash_put("preport", rid)


def rep_options(owner):
    if str(owner or "")[:2] in ("w:", "g:", "c:"):
        return spread_options(owner)
    kind, x = rep_owner(owner)
    bd = board_get(owner)
    return {"parts": [{"key": k, "title": REP_PARTS[k]} for k in REP_FOR[kind]], "frame": (x.get("frame") if kind == "p" else None) or {"mode": "all"},
            "frames": [{"id": f["id"], "title": f.get("title") or "Frame"} for f in board_frames(bd)], "board": bool(bd.get("items")),
            "reports": rep_list(owner), "dossiers": [{"id": d["id"], "name": d["name"]} for d in dossiers() if d["active"]],
            "name": x["d"]["name"] if kind == "p" else x["title"]}


def rep_md(r, fmt="md"):
    """The whole report as Markdown, or as plain text (fmt 'text')."""
    L = [f"# {r['title']}", "", f"{r['kind']}: {r['name']}. {r['frame_text']}. Made {when_text(r['created'])}.", ""]
    for p in r["parts"]:
        L += [f"## {p['title']}", "", p["md"], ""]
    md = "\n".join(L).strip() + "\n"
    return md if fmt == "md" else md_plain(md)


def md_plain(md):
    """Markdown as plain text: headings underlined, links written out, emphasis dropped."""
    out = []
    for ln in md.splitlines():
        ln = re.sub(r"\[([^\]]*)\]\((https?://[^)\s]+)\)", lambda m: m.group(1) if m.group(1) == m.group(2) else f"{m.group(1)} ({m.group(2)})", ln)
        ln = re.sub(r"\*\*(.+?)\*\*", r"\1", ln)
        ln = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"\1", ln)
        m = re.match(r"(#{1,3}) (.*)", ln)
        if m:
            out += [m.group(2).upper() if len(m.group(1)) == 1 else m.group(2), ("=" if len(m.group(1)) == 1 else "-") * min(60, len(m.group(2)))]
        else:
            out.append(ln)
    return "\n".join(out)


def md_inline(s):
    e_ = html.escape(s, quote=False)
    e_ = re.sub(r"\[([^\]]*)\]\((https?://[^)\s]+)\)", lambda m: f"<a href=\"{html.escape(html.unescape(m.group(2)), quote=True)}\">{m.group(1)}</a>", e_)
    e_ = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e_)
    return re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"<i>\1</i>", e_)


def md_chunks(md):
    """A part's Markdown as HTML pieces, one per paragraph or list item, so a page can break between them."""
    out, para = [], []

    def close():
        if para:
            out.append(f"<p>{md_inline(' '.join(para))}</p>")
            para.clear()
    for ln in md.splitlines():
        s = ln.strip()
        m = re.match(r"(?:[-*]|(\d+)\.)\s+(.*)", s)
        if not s:
            close()
        elif m:
            close()
            out.append(f"<p class=rli><span>{m.group(1) + '.' if m.group(1) else '•'}</span>{md_inline(m.group(2))}</p>")
        elif ln.startswith("  ") and out and out[-1].startswith("<p class=rli>"):
            out[-1] = out[-1][:-4] + "<br>" + md_inline(s) + "</p>"
        elif re.fullmatch(r"\*\*[^*]+\*\*", s):
            close()
            out.append(f"<h4>{md_inline(s[2:-2])}</h4>")
        else:
            para.append(s)
    close()
    return out


def rep_board_html(p, uid="rb"):
    bd = board_snap((p.get("board") or {}).get("snap"))
    if not bd:
        return []
    return [f"<figure class=rbd>{board_svg(bd, f, uid + secrets.token_hex(3))}"
            + (f"<figcaption>{html.escape(next((x.get('title') or 'Frame' for x in bd['items'] if x['id'] == f), 'Frame'))}</figcaption>" if f else "") + "</figure>"
            for f in p["board"].get("frames") or [""]]


def rep_part_chunks(p, rest=False):
    """A part's pieces; a picture kept with it comes first. rest: a spread's lead after its opening page."""
    if p["key"] == "board":
        return rep_board_html(p)
    if rest:
        return md_chunks(p.get("rest") or "")
    if p["key"] == "map" and p.get("map"):
        return [map_figure(p["map"])]
    if p.get("html"):
        return list(p["html"]) + ([] if p.get("own") else md_chunks(p["md"]))
    pic = (f"<figure class=rpic><img src=\"{html.escape(p['img'], quote=True)}\" alt=\"\"><figcaption>{html.escape(p.get('credit') or '')}</figcaption></figure>"
           if p.get("img") else map_figure(p["map"]) if p.get("map") else "")
    return ([pic] if pic else []) + md_chunks(p["md"])


REP_CSS = (MAP_CSS + ".wfig{margin:.3em auto .6em;break-inside:avoid}.wfig img{display:block;width:100%;height:auto}.wfig figcaption{font-size:.78em;color:#5B6576;margin-top:.2em}"
           ".wfig.wleft{float:left;margin:.2em 4mm .4em 0}.wfig.wright{float:right;margin:.2em 0 .4em 4mm}.wq{margin:.5em 0 .7em;padding-left:3mm;border-left:.6mm solid #17202C;font-style:italic}"
           ".rpic{margin:0 0 .6em}.rpic img{display:block;width:100%;max-height:110mm;object-fit:cover}.rpic figcaption{font-size:.8em;color:#5B6576;text-align:right}"
           ".rli{margin:.4em 0;padding-left:1.2em;text-indent:-1.2em}.rli span{display:inline-block;width:1.2em;text-indent:0}"
           ".rbd{margin:.6em 0}.rbd svg{display:block;width:100%;height:auto;max-height:200mm}.rbd figcaption{font-size:.85em;color:#5B6576}")


def rep_html(r):
    """The report as a page of its own, for the PDF: its title, the frame and each part. No masthead."""
    e_ = html.escape
    own = r.get("form") == "own"
    lead = r["parts"][0] if own and r["parts"] else {}
    body = ((f"<figure class=rpic><img src=\"{e_(lead['img'], quote=True)}\" alt=\"\"><figcaption>{e_(lead.get('credit') or '')}</figcaption></figure>" if lead.get("img") else "")
            + (f"<p class=sub><i>{e_(lead['lead']['by'])}</i></p>" if lead.get("lead", {}).get("by") else "")
            + "".join(("" if own and p["key"] == "lead" else f"<h2>{e_(p['title'])}</h2>") + "".join(rep_part_chunks(p)) for p in r["parts"]))
    return ("<!doctype html><meta charset=utf-8><title>" + e_(r["title"]) + "</title><style>@page{size:letter;margin:16mm 15mm}"
            "body{font:10.5pt/1.45 system-ui,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:#17202C;margin:0}"
            "h1{font-size:20pt;margin:0 0 4px}h2{font-size:13pt;border-bottom:1.5px solid #17202C;padding-bottom:3px;margin:18px 0 8px;break-after:avoid}"
            "h4{margin:10px 0 4px;break-after:avoid}p{margin:.4em 0}a{color:#1D5FA8;text-decoration:none;word-break:break-word}.sub{color:#5B6576;margin:0 0 10px}"
            + REP_CSS + "</style>"
            f"<h1>{e_(r['title'])}</h1><p class=sub>{e_(r['kind'])}: {e_(r['name'])} · {e_(r['frame_text'])} · Made {e_(when_text(r['created']))}</p>{body}" + stamp_fixed())


def rep_pdf(r):
    return html_pdf(no_emoji(rep_html(r)))


def rep_file(rid, as_):
    """(code, body, type) of a report in a format."""
    r = rep_get(rid)
    if not r:
        return 404, {"error": "No such report"}, None
    if as_ == "md":
        return 200, rep_md(r), "text/markdown"
    if as_ == "text":
        return 200, rep_md(r, "text"), "text/plain"
    if as_ == "html":
        return 200, rep_html(r), "text/html"
    if not browser_bin():
        return 400, {"error": "PDFs need Chrome or Chromium on this machine. Take the text file or Markdown instead."}, None
    pdf = rep_pdf(r)
    return (200, pdf, "application/pdf") if pdf else (502, {"error": "Chrome could not print the PDF. The Log has the reason."}, None)


def rep_slug(r):
    return re.sub(r"[^\w-]+", "-", r["title"].lower()).strip("-")[:60] or "report"


def rep_send(rid, ids):
    """Send a report once to the dossiers picked: the PDF, or the text file when one is sealed or Chrome cannot print."""
    r = rep_get(rid)
    if not r:
        raise LookupError("No such report")
    pdf, sent, errs = None, [], []
    picked = [d for d in (dossier(i) for i in ids or []) if d and d["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    if any(not d["encrypt"].get("on") for d in picked) and browser_bin():
        pdf = rep_pdf(r)
    first = "\n".join(ln for ln in md_plain("\n".join(p["md"] for p in r["parts"][:1])).splitlines() if ln.strip())[:600]
    for d in picked:
        att, name = (pdf, f"{rep_slug(r)}.pdf") if pdf and not d["encrypt"].get("on") else (rep_md(r, "text"), f"{rep_slug(r)}.txt")
        try:
            deliver(d, "request", r["title"], f"{r['kind']}: {r['name']}. {r['frame_text']}.\n\n{first}\n\nSent {when_text(time.time())}", None, att, name, force_attach=True)
            sent.append(d["name"])
        except Exception as e:
            errs.append(f"{d['name']}: {e}"[:200])
    return {"sent": sent, "errors": errs}


def rep_special(rid, did, on=True):
    """Put a report into a dossier's editorial as special edition pages after its cover, or take it out.
    The attachment changes only when the editor presses Make dossier attachment, as with any editorial."""
    if on and not rep_get(rid):
        raise LookupError("No such report")
    p, _made = pub_for_dossier(did)
    lay = dict(p["layout"], special=rid if on else "")
    if on and not lay.get("cover"):
        # The cover is where the special edition is named.
        lay["cover"] = "magazine"
    p = pub_save(clean_pub({**p, "layout": lay}, p))
    return p


def rep_menu():
    """Reports an editorial can place, newest first, with their parts."""
    return rep_list()


def rep_block(v, title=""):
    """A report, or one part of it, as a block's pieces: (heading, pieces)."""
    r = rep_get(v.get("rid"))
    if not r:
        return "", []
    parts = [p for p in r["parts"] if not v.get("part") or p["key"] == v["part"]]
    if not parts:
        return "", []
    head = title or (r["title"] if not v.get("part") else f"{r['name']}: {parts[0]['title']}")
    pieces = []
    for p in parts:
        if not v.get("part"):
            pieces.append(f"<h3>{html.escape(p['title'])}</h3>")
        pieces += rep_part_chunks(p)
    return head, pieces


# ---- spreads and exposés
# Made on a War Room theater, a group or a command from one lead story. A spread opens on a left-hand page
# with the lead's picture, headline and opening, and carries on facing it with the stories tied to it, the
# card's figures and the forces around it. An exposé runs longer: the lead, the timeline of the stories there
# over the days picked, the supporting stories, figures, forces and every outlet it drew on. Both are reports
# (owner w:, g: or c:), kept as made, so they export, go to a dossier once, or go into an editorial as special
# edition pages or blocks like any report. The picture is the lead article's own, or another outlet's
# carrying the same story, as the editor picks; it is kept in the report.
SCOPE_PARTS = {"lead": "The lead", "related": "Supporting stories", "figures": "Figures", "forces": "Forces",
               "map": "Map", "timeline": "Timeline", "sources": "Sources"}
SPREAD_FORMS = {"spread": ("Spread", ("lead", "related", "figures", "forces", "map")),
                "expose": ("Exposé", ("lead", "timeline", "related", "figures", "forces", "map", "sources"))}
MAP_KEEP = ("title", "svg", "html", "legend", "sources", "asof")
SPREAD_RELATED = {"spread": 6, "expose": 30}
SPREAD_DAYS = (7, 30, 90, 180)


def scope_events(src):
    """The events in the picture now for a theater, group or command, most serious and widest first: what the
    War Room or Groups put there, and for a theater or command the fighting reported mainly in its countries."""
    kind, sid, _, th, _, places = scope_target(src)
    idx = PICTURE.get("index", {})
    if kind == "g":
        ids = scope_pic_ids("groups", sid) | {i for i, r in idx.items() if sid in (r.get("groups") or [])}
    else:
        ids = set().union(*(scope_pic_ids("war", t["id"]) for t in th)) if th else set()
        ids |= {i for i, r in idx.items() if scope_hit(kind, sid, places, r)}
    evs = [idx[i] for i in ids if i in idx]
    evs.sort(key=lambda r: (LEVELS.index(r["level"]) if r.get("level") in LEVELS else 9, -(r.get("n_sources") or 0), -(r.get("last_seen") or 0)))
    return evs


def spread_parts(kind, form):
    return [k for k in SPREAD_FORMS[form][1] if not (k in ("forces", "map") and kind == "g")]


def spread_options(owner):
    kind, sid, name, *_ = scope_target(owner)
    leads = [{"id": r["id"], "headline": r["headline"], "source": r.get("headline_source") or "", "url": r.get("headline_url") or "",
              "level": r.get("level"), "n_sources": r.get("n_sources") or 0, "last_seen": r.get("last_seen") or 0}
             for r in scope_events(owner)[:80]]
    return {"scope": kind, "name": name, "kind": SCOPE_KINDS[kind], "leads": leads, "days": list(SPREAD_DAYS), "maps": MAP_KINDS if kind != "g" else {},
            "forms": [{"key": f, "title": t, "parts": [{"key": k, "title": SCOPE_PARTS[k]} for k in spread_parts(kind, f)]}
                      for f, (t, _) in SPREAD_FORMS.items()],
            "reports": rep_list(owner), "dossiers": [{"id": d["id"], "name": d["name"]} for d in dossiers() if d["active"]]}


def spread_urls(r):
    return list(dict.fromkeys(u for u in [r.get("headline_url")] + [m.get("url") for m in r.get("members") or []]
                              if u and "news.google.com" not in u))[:40]


def spread_pictures(eid):
    """The pictures a lead can open with: its own article's first, then each other outlet's carrying the same
    story, one per picture. Only pictures Piquet already knows of; the lead's own is read once if never looked for."""
    r = PICTURE.get("index", {}).get(eid)
    if not r:
        raise LookupError("That story is no longer in the picture.")
    urls = spread_urls(r)
    rows = {u: (s, im) for u, s, im in db().execute(f"SELECT url, source, image FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls)} if urls else {}
    out, seen = [], set()
    for u in urls:
        s, im = rows.get(u, ("", None))
        own = u == r.get("headline_url")
        if (im and img_url_ok(im) and im not in seen) or (own and im is None and u in rows):
            seen.add(im)
            out.append({"u": u, "source": s or base_domain(host_of(u)), "own": own})
    return out


def spread_pic(u):
    """One article's share picture as a data: URI, or "": only for an article Piquet holds."""
    row = db().execute("SELECT image FROM articles WHERE url=?", (u,)).fetchone() if u else None
    if not row:
        return ""
    if row[0]:
        return image_data(row[0]) if img_url_ok(row[0]) else ""
    return event_image({"headline_url": u, "members": []}) if row[0] is None else ""


def spread_line(r):
    lv = (r.get("level") or "").title()
    return (f"- {rep_day(r.get('first_seen'))}, {r.get('headline_source') or ''}: {rep_link(r['headline'], r.get('headline_url'))}"
            + f" · {lv}" * bool(lv) + (f" · {r['n_sources']} outlets" if (r.get("n_sources") or 0) > 1 else ""))


def spread_lead(r):
    """The lead as fields for the opening page, and as Markdown: its opening, figures and who else ran it."""
    ms = r.get("members") or []
    own = next((m for m in ms if m.get("url") == r.get("headline_url")), ms[0] if ms else {})
    lede = (own.get("lede") or next((m.get("lede") for m in ms if m.get("lede")), "") or "").strip()
    figs = [f"{f['figure']} ({f['source']})" for f in (r.get("figures") or [])[:5] if isinstance(f, dict) and f.get("figure")]
    also, seen = [], {r.get("headline_source")}
    for m in ms:
        if m.get("source") not in seen and m.get("url"):
            seen.add(m.get("source"))
            also.append(f"- {m['source']}: {rep_link(m.get('title'), m['url'])}")
    n = r.get("n_sources") or len(seen)
    by = f"{r.get('headline_source') or ''}, {when_text(r.get('first_seen') or 0)}. {n} outlet{'s' if n != 1 else ''}, {r.get('n_reports') or len(ms) or 1} report{'s' if (r.get('n_reports') or 1) != 1 else ''}."
    rest = ([f"**Figures reported:** {'; '.join(figs)}.", ""] if figs else []) + (["**Also reported by**", ""] + also[:12] if also else [])
    head = {"id": r["id"], "head": r["headline"], "url": r.get("headline_url") or "", "source": r.get("headline_source") or "",
            "ts": r.get("first_seen") or 0, "level": r.get("level") or "", "lede": lede[:600], "by": by}
    md = "\n".join([f"**{rep_link(r['headline'], r.get('headline_url'))}**", "", by, ""] + ([lede, ""] if lede else []) + rest).strip()
    return head, md, "\n".join(rest).strip()


def spread_related(r, evs, n):
    """The stories that go with the lead: those Piquet linked to it first, then those naming the most of the
    same people and places, then the most serious."""
    linked = [x["id"] for x in r.get("related") or [] if isinstance(x, dict)]
    ents = set(r.get("entities") or [])
    rest = [e for e in evs if e["id"] != r["id"]]
    rest.sort(key=lambda e: (e["id"] not in linked, linked.index(e["id"]) if e["id"] in linked else 0, -len(ents & set(e.get("entities") or [])),
                             LEVELS.index(e["level"]) if e.get("level") in LEVELS else 9, -(e.get("n_sources") or 0)))
    return "\n".join(spread_line(e) for e in rest[:n])


def spread_figures(kind, sid, th):
    L = []
    if kind == "g":
        g = next((x for x in PICTURE.get("groups") or [] if x["id"] == sid), None)
        if g:
            lv = ", ".join(f"{v} {k.title()}" for k, v in (g.get("counts") or {}).items() if v)
            L.append(f"- {g.get('n_events', 0)} events from {g.get('n_sources', 0)} outlets" + (f" ({lv})" if lv else ""))
            if g.get("where"):
                L.append("- Where: " + ", ".join(f"{c} {n}" for c, n in g["where"]))
            if g.get("members"):
                L.append(f"- Members: {', '.join(g['members'][:40])}")
        return "\n".join(L)
    live = {t["id"]: t for t in (PICTURE.get("war") or {}).get("theaters", [])}
    uc = kv_get("ucdp") or {}
    for t in th:
        w, T = live.get(t["id"]) or {}, []
        if w.get("n_events"):
            T.append(f"- {w['n_events']} events from {w.get('n_sources', 0)} outlets, {w.get('reports', 0)} reports")
        T += [f"- {f['figure']} ({f['source']})" for f in (w.get("figures") or [])[:8 if len(th) == 1 else 3] if isinstance(f, dict)]
        try:
            T += [f"- {x}" for x in battle_lines(t["id"])]
            u = ucdp_line(ucdp_theater(t, uc))
            T += [f"- {u}"] if u else []
            T += [f"- CFR Global Conflict Tracker: {rep_link(c['name'], c.get('url'))}, {c['status'].lower() or 'unrated'}"
                  + (f", {c['impact'].lower()} impact on U.S. interests" if c.get("impact") else "") for c in cfr_match(t)]
        except Exception as e:
            log(f"spread: figures for {t['id']} left out ({e})")
        if T:
            L += ([f"**{t['name']}**" + (f", {w['level'].title()}" if w.get("level") else ""), ""] if len(th) > 1 else []) + T + [""]
    if kind == "c":
        x = next((x for x in (coms_snapshot() or {}).get("commands", []) if x["id"] == sid), None)
        if x and x.get("leader"):
            L.append(f"- Commander: {x['leader']}" + (f", since {x['since']}" if x.get("since") else ""))
        if x and x.get("newest"):
            L.append(f"- Latest from {x['short']}: {rep_link(x['newest']['title'], x['newest'].get('url'))}")
    return "\n".join(L).strip()


def spread_forces(kind, sid, th):
    if kind == "g":
        return ""
    L = []
    if kind == "c":
        x = next((x for x in (coms_snapshot() or {}).get("commands", []) if x["id"] == sid), None) or {}
        if x.get("us_active"):
            L.append(f"- United States: {x['us_active']:,} active duty" + (f", {x['us_guard']:,} Guard and Reserve" if x.get("has_guard") and x.get("us_guard") else ""))
        L += [f"- {s}" for s in (x.get("ships") or [])[:8]]
        L += [f"- {o['force']}: " + (f"{o['troops']:,} troops" if o.get("troops") else f"{o['ships']} ships" if o.get("ships") else "present") for o in x.get("others") or []]
        L += [""] if L else []
    try:
        deps = dep_all()
    except Exception as e:
        log(f"spread: forces left out ({e})")
        return "\n".join(L).strip()
    for t in th if kind == "w" else []:
        for f in theater_forces(t["id"], deps):
            refs = ", ".join(rep_link(x["label"] or x["post"], x["url"]) for x in (f.get("refs") or [])[:3])
            L.append(f"- {f['text']}" + (" (official)" if f.get("official") else "") + (f". Sources: {refs}" if refs else ""))
    return "\n".join(L).strip()


def spread_timeline(kind, sid, th, evs, days):
    """The stories there over the days picked: the War Room's or the group's lead stories in each brief kept,
    and the events in the picture now, each once, oldest first."""
    cut, tids, rows = time.time() - days * 86400, {t["id"] for t in th}, []
    key = "groups" if kind == "g" else "war"
    try:
        got = db().execute(f"SELECT created, json_extract(data, '$.{key}') FROM briefs WHERE created>=? ORDER BY created", (cut,)).fetchall()
    except sqlite3.Error:
        got = [(c_, json.dumps(json.loads(d).get(key))) for c_, d in db().execute("SELECT created, data FROM briefs WHERE created>=?", (cut,))]
    for created, raw in got:
        for x in json.loads(raw or "null") or []:
            if not isinstance(x, dict) or not (x.get("id") == sid if kind == "g" else x.get("id") in tids):
                continue
            leads = x.get("leads") if kind == "w" or kind == "c" else x.get("lead")
            for e in (leads if isinstance(leads, list) else [leads]):
                if isinstance(e, dict) and e.get("headline"):
                    rows.append({"id": e.get("id"), "head": e["headline"], "source": e.get("source") or "", "url": e.get("url") or "",
                                 "ts": e.get("posted") or e.get("last_seen") or created})
    rows += [{"id": r["id"], "head": r["headline"], "source": r.get("headline_source") or "", "url": r.get("headline_url") or "",
              "ts": r.get("first_seen") or 0} for r in evs]
    seen, out = set(), []
    for x in sorted(rows, key=lambda x: x["ts"] or 0):
        k = x["id"] or norm_title(x["head"])
        if k in seen or norm_title(x["head"]) in seen or (x["ts"] or 0) < cut:
            continue
        seen |= {k, norm_title(x["head"])}
        out.append(x)
    return "\n".join(f"- {rep_day(x['ts'])}, {x['source']}: {rep_link(x['head'], x['url'])}" for x in out[-150:])


def spread_sources(evs, forces_md):
    n, where = Counter(), {}
    for r in evs:
        for m in r.get("members") or []:
            if m.get("source"):
                n[m["source"]] += 1
                where.setdefault(m["source"], m.get("country") or "")
    L = [f"- {s}" + (f" ({where[s]})" if where.get(s) else "") + f": {k} report{'s' if k != 1 else ''}" for s, k in n.most_common(60)]
    if len(n) > 60:
        L.append(f"- And {len(n) - 60} more outlets")
    if "UCDP" in forces_md:
        L.append("- Fighting events and deaths: UCDP (Uppsala Conflict Data Program)")
    return "\n".join(L)


def spread_make(b):
    """A spread or an exposé on a theater, group or command from the lead picked, kept as a report."""
    owner = str(b.get("owner") or "")
    kind, sid, name, th, _, _ = scope_target(owner)
    form = b.get("form") if b.get("form") in SPREAD_FORMS else "spread"
    evs = scope_events(owner)
    r = next((e for e in evs if e["id"] == b.get("lead")), None) or PICTURE.get("index", {}).get(str(b.get("lead") or ""))
    if not r:
        raise LookupError("Pick a lead story. That one is no longer in the picture." if b.get("lead") else "Pick a lead story.")
    want = [k for k in spread_parts(kind, form) if k in (b.get("parts") or spread_parts(kind, form))]
    if "lead" not in want:
        want.insert(0, "lead")
    days = as_int(b.get("days"), 30) if form == "expose" else 0
    days = min(365, max(1, days)) if days else 0
    img, credit, pmap = "", "", None
    pu = str(b.get("pic") or "")
    mk = b.get("map") if b.get("map") in MAP_KINDS else "forces"
    if pu.startswith("map:"):
        # A map as the opening picture: drawn now and kept with the spread.
        if kind == "g" or pu[4:] not in MAP_KINDS:
            raise ValueError("No such map for this source.")
        pmap = {k_: v for k_, v in theater_map(owner, pu[4:]).items() if k_ in MAP_KEEP}
        if not pmap["svg"]:
            raise ValueError("That map could not be drawn. Pick another picture.")
    elif pu:
        if pu not in spread_urls(r):
            raise ValueError("That picture is not one of this story's.")
        img = spread_pic(pu)
        if not img:
            raise ValueError("That picture could not be read. Pick another, or none.")
        credit = (db().execute("SELECT source FROM articles WHERE url=?", (pu,)).fetchone() or [base_domain(host_of(pu))])[0]
    parts = []
    for k in want:
        try:
            if k == "lead":
                head, md, rest = spread_lead(r)
                p = {"key": k, "title": SCOPE_PARTS[k], "md": md, "lead": head, "rest": rest}
                if img:
                    p.update(img=img, credit=f"Picture: {credit}")
                if pmap:
                    p["map"] = pmap
                parts.append(p)
                continue
            if k == "map":
                if pu == "map:" + mk:
                    continue  # already the opening picture
                m = {k_: v for k_, v in theater_map(owner, mk).items() if k_ in MAP_KEEP}
                if m["svg"]:
                    parts.append({"key": k, "title": SCOPE_PARTS[k], "md": map_text(m), "map": m})
                continue
            md = {"related": lambda: spread_related(r, evs, SPREAD_RELATED[form]), "figures": lambda: spread_figures(kind, sid, th),
                  "forces": lambda: spread_forces(kind, sid, th), "timeline": lambda: spread_timeline(kind, sid, th, evs, days),
                  "sources": lambda: spread_sources(evs, "\n".join(p_["md"] for p_ in parts))}[k]()
        except Exception as e:
            log(f"spread: {k} left out ({e})")
            continue
        if (md or "").strip():
            parts.append({"key": k, "title": SCOPE_PARTS[k], "md": md.strip()})
    label = SPREAD_FORMS[form][0]
    frame = {"mode": "preset", "days": days} if days else {"mode": "all"}
    out = {"id": "r" + secrets.token_hex(5), "owner": owner, "name": name, "form": form, "kind": f"{label}, {SCOPE_KINDS[kind]}",
           "title": clean(str(b.get("title") or ""))[:120] or f"{name}: {r['headline']}"[:120],
           "frame": frame, "frame_text": frame_label(frame) if days else f"Lead story of {rep_day(r.get('first_seen'))}",
           "created": time.time(), "parts": parts, "lead": parts[0]["lead"], "img": bool(img or pmap)}
    return rep_store(out)



# ---------------------------------------------------------------- the spread writer
# Write a spread: the reader's own article on a lead story, written beside the stories connected to it. Started
# from an article (its event), a theater, a group or a command. First Piquet offers to crawl: what it holds (the
# lead's other outlets, the stories it linked, those naming the same people and places) and, approved, a GDELT
# search on the lead's names. The ticked stories become the writer's sources; the pages lacking their text are
# read in the background. The draft is kept as a report (form "own"), so it is placed and sent like any report.
WRITER_HELD_MAX, WRITER_WEB_MAX, WRITER_WEB_DAYS, WRITER_SRC_MAX = 40, 40, 30, 60
WRITER_TEXT_MIN = 400   # characters of text below which a source's page is read for the rest
WRITER_SAME_MAX = 12    # rows from the lead's own story (each a different headline), so linked and related ones have room


def writer_head(t):
    t = re.split(r"\s+[|\u2013\u2014-]\s+(?=[^|\u2013\u2014-]{2,40}$)", str(t or ""))[0].lower()
    return " ".join(re.findall(r"[a-z0-9']+", t))


def writer_lead(lead):
    r = PICTURE.get("index", {}).get(str(lead or ""))
    if not r:
        raise LookupError("That story is no longer in the picture. Pick another lead.")
    return r


def writer_name(owner, r):
    try:
        return scope_target(owner)[2] if owner[:2] in ("w:", "g:", "c:") else r["headline"][:60]
    except LookupError:
        return r["headline"][:60]


def writer_texts(urls):
    """{url: (characters of text held, has a picture)} for the articles Piquet holds."""
    urls = [u for u in urls if u]
    if not urls:
        return {}
    return {u: (len(b or "") + len(l or ""), bool(im)) for u, b, l, im in
            db().execute(f"SELECT url, body, lede, image FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls)}


def writer_held(owner, lead):
    """The stories connected to a lead that Piquet already holds, nearest first. Downloads nothing."""
    owner = str(owner or "")
    r = writer_lead(lead)
    out, seen, heads = [], {r.get("headline_url")}, {writer_head(r["headline"]): None}

    def add(url, title, source, ts, why):
        if not url or url in seen or "news.google.com" in url or not title:
            return False
        seen.add(url)
        # A wire story run by many outlets is one row, its first outlet's, counting the rest.
        k = writer_head(title)
        if k in heads:
            if heads[k] is not None:
                heads[k]["also"] += 1
            return False
        heads[k] = {"url": url, "title": clean(title)[:200], "source": source or base_domain(host_of(url)), "published": ts or 0, "why": why, "also": 0}
        out.append(heads[k])
        return True

    n_same = 0
    for m in r.get("members") or []:
        if n_same < WRITER_SAME_MAX:
            n_same += add(m.get("url"), m.get("title"), m.get("source"), m.get("published"), "Same story")
    idx = PICTURE.get("index", {})
    for x in r.get("related") or []:
        e = idx.get(x.get("id") if isinstance(x, dict) else x)
        if e:
            add(e.get("headline_url"), e.get("headline"), e.get("headline_source"), e.get("first_seen"), "Linked by Piquet")
    ents = set(r.get("entities") or [])
    try:
        pool = scope_events(owner) if owner[:2] in ("w:", "g:", "c:") else list(idx.values())
    except LookupError:
        pool = list(idx.values())
    near = sorted(((len(ents & set(e.get("entities") or [])), e) for e in pool if e.get("id") != r["id"]), key=lambda t: -t[0])
    for n, e in near:
        # Inside a theater, group or command one shared name is enough; across the whole picture it takes two.
        if n < (1 if owner[:2] in ("w:", "g:", "c:") else 2) or len(out) >= WRITER_HELD_MAX:
            break
        add(e.get("headline_url"), e.get("headline"), e.get("headline_source"), e.get("first_seen"),
            "Names " + ", ".join(sorted(ents & set(e.get("entities") or []))[:3]))
    out = out[:WRITER_HELD_MAX]
    tx = writer_texts([x["url"] for x in out] + [r.get("headline_url")])
    for x in out:
        x["text"] = tx.get(x["url"], (0, False))[0] >= WRITER_TEXT_MIN
    head = spread_lead(r)[0]
    head["text"] = tx.get(r.get("headline_url"), (0, False))[0] >= WRITER_TEXT_MIN
    return {"lead": head, "name": writer_name(owner, r), "items": out}


def writer_crawl(owner, lead):
    """A GDELT search on the lead's names and places over the last month: stories Piquet does not hold yet."""
    r = writer_lead(lead)
    keys = trace_keys(dict(r, terms=r.get("terms") or [], members=r.get("members") or []))
    if not keys:
        return {"items": []}
    q = trace_query({"words": keys, "need": 2 if len(keys) > 1 else 1})
    rows = gdoc_get(f"{GDOC}?query={quote(q)}&mode=artlist&format=json&sort=datedesc&maxrecords={WRITER_WEB_MAX}&timespan={WRITER_WEB_DAYS * 24}h") or []
    have = {m.get("url") for m in r.get("members") or []} | {r.get("headline_url")}
    out = []
    for x in rows:
        u, t = x.get("url"), clean(x.get("title") or "")
        if not u or not t or u in have:
            continue
        have.add(u)
        try:
            ts = datetime.strptime(x.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            ts = 0
        out.append({"url": u, "title": t[:200], "source": x.get("domain") or base_domain(host_of(u)), "published": ts, "why": "Web search"})
    tx = writer_texts([x["url"] for x in out])
    for x in out:
        x["text"] = tx.get(x["url"], (0, False))[0] >= WRITER_TEXT_MIN
    return {"items": out, "q": q}


def writer_sources(xs):
    out, seen = [], set()
    for x in xs if isinstance(xs, list) else []:
        if not isinstance(x, dict):
            continue
        u = str(x.get("url") or "").strip()
        if not re.match(r"https?://", u) or u in seen or private_target(host_of(u)):
            continue
        seen.add(u)
        out.append({"url": u, "title": clean(str(x.get("title") or ""))[:200] or u, "source": clean(str(x.get("source") or ""))[:80] or base_domain(host_of(u)),
                    "published": float(x["published"]) if isinstance(x.get("published"), (int, float)) else 0, "why": clean(str(x.get("why") or ""))[:80]})
    return out[:WRITER_SRC_MAX]


def writer_put(r):
    with db() as c:
        c.execute("UPDATE reports_p SET data=? WHERE id=?", (json.dumps(r), r["id"]))


def writer_make(b):
    """A new draft: the lead and the stories ticked as sources. read: the pages lacking text are read now."""
    owner = str(b.get("owner") or "")
    r = writer_lead(b.get("lead"))
    head = spread_lead(r)[0]
    lead_src = {"url": r.get("headline_url") or "", "title": r["headline"], "source": r.get("headline_source") or "", "published": r.get("first_seen") or 0, "why": "Lead"}
    srcs = writer_sources([lead_src] + (b.get("sources") if isinstance(b.get("sources"), list) else []))
    name = writer_name(owner, r)
    kind = SCOPE_KINDS.get(owner[:1], "Story") if owner[:2] in ("w:", "g:", "c:") else "Story"
    out = {"id": "r" + secrets.token_hex(5), "owner": owner or "e:" + r["id"], "name": name, "form": "own", "kind": f"Feature, {kind}",
           "title": clean(str(b.get("title") or ""))[:120] or r["headline"][:120], "frame": {"mode": "all"},
           "frame_text": f"Lead story of {rep_day(r.get('first_seen'))}", "created": time.time(), "updated": time.time(),
           "parts": [{"key": "own", "title": "Feature", "md": ""}], "lead": head, "img": False,
           "sources": srcs, "body": "", "notes": [], "reading": []}
    rep_store(out)
    want = writer_unread(out) if b.get("read") else []
    if want:
        out["reading"] = want
        writer_put(out)
        threading.Thread(target=writer_read, args=(out["id"], want), daemon=True, name="writer-read").start()
    return writer_get(out["id"])


def writer_unread(r):
    tx = writer_texts([x["url"] for x in r.get("sources") or []])
    return [x["url"] for x in r.get("sources") or [] if tx.get(x["url"], (0, False))[0] < WRITER_TEXT_MIN]


def writer_read(rid, urls):
    """Read each source's page once for its text and picture, and keep it as an article Piquet holds."""
    for u in urls:
        err = ""
        try:
            s = REG.for_host(host_of(u)) or {"name": base_domain(host_of(u)), "domains": [host_of(u)], "tier": 3}
            final, raw = fetch(u)
            a = extract(final, raw, s, "") if raw else None
            if a and a.get("title"):
                a["url"] = u   # kept under the address the writer lists
                a["id"] = hashlib.sha1(u.encode()).hexdigest()[:16]
                with db() as c:
                    save_articles(c, [a], replace=True)
            else:
                err = "No article text on that page."
        except Exception as e:
            err = str(e)[:120] or "Could not read that page."
        d = rep_get(rid)
        if not d:
            return
        d["reading"] = [x for x in d.get("reading") or [] if x != u]
        if err:
            for x in d.get("sources") or []:
                if x["url"] == u:
                    x["err"] = err
            log(f"writer: {u} not read ({err})")
        writer_put(d)


def writer_get(rid):
    """A draft with, for each source, whether its text and a picture are held."""
    r = rep_get(rid)
    if not r or r.get("form") != "own":
        raise LookupError("No such draft.")
    tx = writer_texts([x["url"] for x in r.get("sources") or []])
    for x in r.get("sources") or []:
        n, pic = tx.get(x["url"], (0, False))
        x["text"], x["pic"] = n >= WRITER_TEXT_MIN, pic
    return r


# What the writer's article may hold: its paragraphs, subheads, quotes and lists, bold and italic, a note's number
# (sup data-n) and, later, a picture placed. Anything else is dropped, keeping its text.
WRITER_TAGS = {"p": (), "h3": (), "blockquote": ("data-n", "data-s"), "ul": (), "ol": (), "li": (), "b": (), "strong": (), "i": (), "em": (),
               "u": (), "br": (), "sup": ("data-n", "data-s"), "figure": ("data-pic", "data-size", "data-place"), "img": ("src",), "figcaption": ()}
WRITER_VOID = ("br", "img")
WRITER_SIZES = ("s", "m", "l", "full")                              # or a width in percent, 20 to 100, dragged
WRITER_PLACES = ("opening", "top", "left", "right", "text")         # opening: the spread's left-hand page
WRITER_BODY_MAX = 200_000


class _WriterClean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.open, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "object", "template"):
            self.skip += 1
            return
        if self.skip or tag not in WRITER_TAGS:
            return
        keep = []
        for k, v in attrs:
            v = str(v or "")
            if k not in WRITER_TAGS[tag]:
                continue
            if k == "src" and not (v.startswith("/api/spread/pic?u=") or re.fullmatch(r"/api/spread/lib\?k=[0-9a-f]{24}", v)):
                continue
            if k == "data-n" and not re.fullmatch(r"\d{1,3}", v):
                continue
            if k in ("data-s", "data-pic") and not re.fullmatch(r"n[0-9a-f]{6}", v):
                continue
            if k == "data-size" and not (v in WRITER_SIZES or re.fullmatch(r"\d{2,3}", v) and 20 <= int(v) <= 100):
                continue
            if k == "data-place" and v not in WRITER_PLACES:
                continue
            keep.append(f' {k}="{html.escape(v, quote=True)}"')
        self.out.append(f"<{tag}{''.join(keep)}>")
        if tag not in WRITER_VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "iframe", "object", "template"):
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.open:
            return
        while self.open:
            t = self.open.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))


def writer_clean(body):
    p = _WriterClean()
    p.feed(str(body or "")[:WRITER_BODY_MAX])
    p.close()
    return "".join(p.out) + "".join(f"</{t}>" for t in reversed(p.open))


def writer_save(b, actor=""):
    """The writer's article as typed: its headline, the line under it and its body. Saved as it is typed. Refused
    (EditConflict) when typed on an older copy than the one kept, unless force; kept as revisions."""
    r = writer_get(str(b.get("id") or ""))
    r["v"] = edit_v(r, b)
    if "title" in b:
        r["title"] = clean(str(b.get("title") or ""))[:160] or r["title"]
    if "stand" in b:
        r["stand"] = clean(str(b.get("stand") or ""))[:400]
    if "body" in b:
        r["body"] = writer_clean(b.get("body"))
    r["updated"] = time.time()
    if r.get("sent"):
        writer_parts(r)
    writer_put(r)
    rev_put("writer", r["id"], writer_rev_doc(r), actor)
    return {"ok": True, "updated": r["updated"], "v": r["v"]}


def writer_rev_doc(r):
    """What a writer revision keeps: the article as typed."""
    return {"id": r["id"], "title": r.get("title") or "", "stand": r.get("stand") or "", "body": r.get("body") or "", "v": r.get("v") or 0}


def writer_restore_put(rid, doc, actor=""):
    r = writer_get(rid)
    return writer_save({"id": rid, "title": doc.get("title") or r.get("title"), "stand": doc.get("stand") or "", "body": doc.get("body") or "", "force": True}, actor) and writer_rev_doc(writer_get(rid))


REV_KINDS["writer"] = {"label": "Article", "need": "ab:notes", "get": lambda rid: writer_rev_doc(writer_get(rid)), "put": writer_restore_put}


def writer_paras(text, n=3):
    """Text kept as one run (paragraph breaks are not stored) set out again: a few sentences a paragraph."""
    ss = [x.strip() for x in SENT.split(text or "") if x.strip()]
    return [" ".join(ss[i:i + n]) for i in range(0, len(ss), n)]


def writer_authors(url):
    try:
        row = fp_db().execute("SELECT authors FROM fp_articles WHERE url=?", (url,)).fetchone()
        a = json.loads(row[0]) if row and row[0] else []
        return [clean(str(x))[:80] for x in a if x][:6] if isinstance(a, list) else []
    except Exception:
        return []


def writer_source(rid, url):
    """One source as the writer opens it: who wrote it, where and when, its text set out, and whether a picture."""
    r = writer_get(rid)
    x = next((s_ for s_ in r.get("sources") or [] if s_["url"] == url), None)
    if not x:
        raise LookupError("That article is not one of this draft's sources.")
    row = db().execute("SELECT title, source, published, lede, body, image FROM articles WHERE url=?", (url,)).fetchone()
    title, src, pub, lede, body, img = row if row else (x["title"], x["source"], x["published"], "", "", None)
    text = body if len(body or "") >= len(lede or "") else lede
    return {"url": url, "title": title or x["title"], "source": src or x["source"], "published": pub or x["published"],
            "authors": writer_authors(url), "paras": writer_paras(text or ""), "text": len(text or "") >= WRITER_TEXT_MIN,
            "pic": bool(img and img_url_ok(img)), "reading": url in (r.get("reading") or []), "err": x.get("err", "")}


def writer_add(b):
    """A source added to a draft (from a search of what Piquet holds, or a pasted link), or taken off it.
    read: its page is read in the background when Piquet lacks its text."""
    r = writer_get(str(b.get("id") or ""))
    u = str(b.get("url") or "").strip()
    if b.get("drop"):
        if r["sources"] and r["sources"][0]["url"] == u:
            raise ValueError("The lead stays a source.")
        r["sources"] = [x for x in r["sources"] if x["url"] != u]
        writer_put(r)
        return writer_get(r["id"])
    row = db().execute("SELECT title, source, published FROM articles WHERE url=?", (u,)).fetchone()
    new = writer_sources([{"url": u, "title": (row[0] if row else "") or b.get("title") or u, "source": (row[1] if row else "") or b.get("source") or "",
                           "published": (row[2] if row else 0) or b.get("published") or 0, "why": "Added"}])
    if not new:
        raise ValueError("Paste the article's full address, starting with http.")
    if any(x["url"] == u for x in r["sources"]):
        raise ValueError("That article is a source already.")
    if len(r["sources"]) >= WRITER_SRC_MAX:
        raise ValueError(f"A draft holds up to {WRITER_SRC_MAX} sources.")
    r["sources"].append(new[0])
    if b.get("read") and writer_unread({"sources": new}):
        r["reading"] = list(dict.fromkeys((r.get("reading") or []) + [u]))
        threading.Thread(target=writer_read, args=(r["id"], [u]), daemon=True, name="writer-read").start()
    writer_put(r)
    return writer_get(r["id"])


def writer_reread(b):
    """Read one source's page now, for a source added without it or whose read failed."""
    r = writer_get(str(b.get("id") or ""))
    u = str(b.get("url") or "")
    x = next((s_ for s_ in r["sources"] if s_["url"] == u), None)
    if not x:
        raise LookupError("That article is not one of this draft's sources.")
    x.pop("err", None)
    r["reading"] = list(dict.fromkeys((r.get("reading") or []) + [u]))
    writer_put(r)
    threading.Thread(target=writer_read, args=(r["id"], [u]), daemon=True, name="writer-read").start()
    return writer_get(r["id"])


def writer_drafts(lead):
    """The drafts written on a lead story, newest first."""
    out = []
    for (d,) in db().execute("SELECT data FROM reports_p ORDER BY created DESC LIMIT 200"):
        r = json.loads(d)
        if r.get("form") == "own" and (r.get("lead") or {}).get("id") == lead:
            out.append({"id": r["id"], "title": r["title"], "updated": r.get("updated") or r["created"], "n": len(r.get("sources") or [])})
    return out


# Citing: one note for each source cited, in Chicago style (notes and bibliography), numbered in the article by
# where each source is first cited. A quote in the article carries its note's id (data-s) and number (data-n).
def chicago_date(ts):
    d = datetime.fromtimestamp(ts, TZ)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def chicago_names(a, invert=False):
    if not a:
        return ""
    if invert:
        first = a[0].rsplit(" ", 1)
        a = [f"{first[1]}, {first[0]}" if len(first) == 2 else a[0]] + a[1:]
    if len(a) > 3 and not invert:
        return f"{a[0]} et al."
    return a[0] if len(a) == 1 else f"{', '.join(a[:-1])}{',' if len(a) > 2 or invert else ''} and {a[-1]}"


def chicago_note(x, read_at=None):
    """A source's note and bibliography entry, Chicago style. With no date of its own, the day it was read."""
    who, title, outlet, pub, url = x.get("authors") or [], x.get("title") or "", x.get("source") or "", x.get("published") or 0, x["url"]
    when = chicago_date(pub) if pub else f"accessed {chicago_date(read_at or time.time())}"
    note = ", ".join(p for p in [chicago_names(who), f"\u201c{title},\u201d" if title else "", outlet, when, url] if p)
    note = note.replace(",\u201d,", ",\u201d") + "."
    pubd = ", ".join(p for p in [outlet, when] if p)
    bib = ". ".join(p for p in [chicago_names(who, invert=True), f"\u201c{title}.\u201d" if title else "", pubd[0].upper() + pubd[1:] if pubd else "", url] if p)
    bib = bib.replace(".\u201d.", ".\u201d") + "."
    return note, bib


def writer_note(r, u, x):
    """A source's note on a draft, made the first time it is cited or its picture used."""
    row = db().execute("SELECT title, source, published FROM articles WHERE url=?", (u,)).fetchone()
    info = {"url": u, "title": (row[0] if row else "") or x["title"], "source": (row[1] if row else "") or x["source"],
            "published": (row[2] if row else 0) or x["published"], "authors": writer_authors(u)}
    n = next((n_ for n_ in r.get("notes") or [] if n_["url"] == u), None)
    if not n:
        n = {"id": "n" + secrets.token_hex(3), "url": u, "made": time.time()}
        r.setdefault("notes", []).append(n)
    n["note"], n["bib"] = chicago_note(info, n["made"])
    n["text"], n["outlet"] = n["note"], info["source"]
    return n


def writer_pic(b):
    """A source's picture used in the draft: its address on this machine, its credit and the source's note."""
    r = writer_get(str(b.get("id") or ""))
    u = str(b.get("url") or "")
    x = next((s_ for s_ in r["sources"] if s_["url"] == u), None)
    if not x:
        raise LookupError("That article is not one of this draft's sources.")
    if not x.get("pic"):
        raise ValueError("Piquet holds no picture for that article.")
    n = writer_note(r, u, x)
    n["pic"] = True
    writer_put(r)
    return {"note": n, "notes": r["notes"], "src": "/api/spread/pic?u=" + quote(u, safe=""), "credit": f"Picture: {n['outlet']}"}


def writer_cite(b):
    """A passage cited from one of a draft's sources: that source's note, made the first time it is cited."""
    r = writer_get(str(b.get("id") or ""))
    u = str(b.get("url") or "")
    x = next((s_ for s_ in r["sources"] if s_["url"] == u), None)
    if not x:
        raise LookupError("That article is not one of this draft's sources.")
    q = clean(str(b.get("quote") or ""))[:4000]
    if not q:
        raise ValueError("Highlight the passage to cite.")
    n = writer_note(r, u, x)
    n["quotes"] = (n.get("quotes") or [])[-40:] + [q[:600]]
    writer_put(r)
    return {"note": n, "notes": r["notes"]}


# Sending: the draft set as pages. Its opening picture goes on the spread's left-hand page with the headline and
# the line under it; the article faces it, its pictures sized and placed and carried in the report (so a PDF has
# them), each quote's note number in order, then the Notes and the Bibliography. Made again at each save once sent.
WRITER_PCT = {"s": 33, "m": 50, "l": 75, "full": 100}
WRITER_TOP_RX = re.compile(r"<(p|h3|blockquote|ul|ol|figure)\b[^>]*>.*?</\1>|<br>|[^<]+", re.S)


# Pictures put in from the Library (a map, a graphic) or edited in the writer (cropped, lightened, turned): kept on
# this machine under their own hash, PNG or JPEG only, so the article's address names nothing outside Piquet.
WRITER_LIB = os.path.join(DATA, "writer_pics")
WRITER_LIB_MAX = 4_000_000
WRITER_LIB_PIC = re.compile(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)")


def writer_lib_put(b):
    """A picture for the article from the Library or the picture editor: {src, credit}."""
    writer_get(str(b.get("id") or ""))                   # only for a draft that exists
    return lib_pic_put(b)


def lib_pic_put(b):
    """A picture kept on this machine by its hash, for an article, a graphic or a map: {src, credit, k}."""
    m = WRITER_LIB_PIC.fullmatch(str(b.get("data") or ""))
    if not m:
        raise ValueError("Only a PNG or JPEG picture can go in.")
    raw = base64.b64decode(m.group(2))
    if len(raw) > WRITER_LIB_MAX:
        raise ValueError("That picture is too big (4 MB at most).")
    if not (raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff")):
        raise ValueError("That is not a PNG or JPEG picture.")
    k = hashlib.sha256(raw).hexdigest()[:24]
    os.makedirs(WRITER_LIB, exist_ok=True)
    with open(os.path.join(WRITER_LIB, k + (".png" if raw[:1] == b"\x89" else ".jpg")), "wb") as f:
        f.write(raw)
    return {"src": "/api/spread/lib?k=" + k, "credit": clean(str(b.get("credit") or ""))[:120], "k": k}


def writer_lib_file(k):
    """(bytes, content type) of a kept picture; LookupError when there is none."""
    if not re.fullmatch(r"[0-9a-f]{24}", str(k or "")):
        raise LookupError("No such picture.")
    for ext, ct in ((".png", "image/png"), (".jpg", "image/jpeg")):
        f = os.path.join(WRITER_LIB, k + ext)
        if os.path.exists(f):
            with open(f, "rb") as fh:
                return fh.read(), ct
    raise LookupError("No such picture.")


def writer_pic_data(r, src):
    from urllib.parse import unquote
    lib = re.fullmatch(r"/api/spread/lib\?k=([0-9a-f]{24})", src or "")
    if lib:
        try:
            raw, ct = writer_lib_file(lib.group(1))
            return f"data:{ct};base64," + base64.b64encode(raw).decode()
        except LookupError:
            return ""
    u = unquote(src.split("u=", 1)[1]) if "u=" in src else ""
    cache = r.setdefault("pic_data", {})
    if u and u not in cache:
        cache[u] = spread_pic(u) or ""
    return cache.get(u, "")


def writer_parts(r):
    body = r.get("body") or ""
    order = list(dict.fromkeys(re.findall(r'<sup data-s="(n[0-9a-f]{6})"', body)))
    num = lambda m: f"<sup>{order.index(m.group(1)) + 1}</sup>" if m.group(1) in order else ""
    body = re.sub(r'<sup data-s="(n[0-9a-f]{6})"(?: data-n="\d+")?>.*?</sup>', num, body, flags=re.S)
    body = re.sub(r'<blockquote[^>]*>', "<blockquote class=wq>", body)
    opening, tops = None, []

    def fig(m):
        nonlocal opening
        a = dict(re.findall(r'(data-[a-z]+)="([^"]*)"', m.group(1)))
        src = (re.search(r'<img src="([^"]+)"', m.group(2)) or [None, ""])[1]
        data = writer_pic_data(r, html.unescape(src)) if src else ""
        cap = (re.search(r"<figcaption>(.*?)</figcaption>", m.group(2), re.S) or [None, ""])[1]
        if not data:
            return ""
        place, size = a.get("data-place") or "text", a.get("data-size") or "m"
        if place == "opening" and opening is None:
            opening = (data, html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<sup>.*?</sup>", "", cap))).strip())
            return ""
        pct = WRITER_PCT.get(size) or max(20, min(100, as_int(size, 50)))
        out = (f"<figure class='wfig w{place if place in WRITER_PLACES else 'text'}' style='width:{pct}%'><img src=\"{html.escape(data, quote=True)}\" alt=\"\">"
               + (f"<figcaption>{cap}</figcaption>" if cap else "") + "</figure>")
        if place in ("top", "opening"):
            tops.append(out)
            return ""
        return out
    body = re.sub(r"<figure([^>]*)>(.*?)</figure>", fig, body, flags=re.S)
    chunks = tops + [m.group(0) if m.group(0).startswith("<") else f"<p>{m.group(0)}</p>" for m in WRITER_TOP_RX.finditer(body)
                     if m.group(0) != "<br>" and re.sub(r"<[^>]+>|\s|&nbsp;", "", m.group(0))
                     or "<figure" in m.group(0)]
    text = []
    for c in chunks:
        t = html.unescape(re.sub(r"<sup>(\d+)</sup>", r"[\1]", re.sub(r"</(p|li|h3)>", "\n", c)))
        t = re.sub(r"<[^>]+>", "", t).strip()
        if not t:
            continue
        text.append(f"**{t}**" if c.startswith("<h3") else "> " + t if c.startswith("<blockquote") else t)
    notes = {n["id"]: n for n in r.get("notes") or []}
    used = [notes[k] for k in order if k in notes]
    lead = {"head": r["title"], "url": "", "by": r.get("stand") or "", "lede": "", "source": "", "ts": r.get("updated") or r["created"]}
    parts = [{"key": "lead", "title": "Feature", "own": True, "html": chunks, "md": "\n\n".join(text), "lead": lead, "rest": ""}]
    if opening:
        parts[0].update(img=opening[0], credit=opening[1])
    if used:
        parts.append({"key": "notes", "title": "Notes", "md": "\n".join(f"{i}. {n['note']}" for i, n in enumerate(used, 1))})
        parts.append({"key": "bib", "title": "Bibliography", "md": "\n".join(f"- {b}" for b in sorted({n["bib"] for n in used}, key=str.lower))})
    r["parts"], r["img"] = parts, bool(opening)
    return r


def writer_ready(rid):
    """The draft set as pages and marked sent, so its pages follow each save from now on."""
    r = writer_get(rid)
    if not re.sub(r"<[^>]+>|\s|&nbsp;", "", r.get("body") or ""):
        raise ValueError("Write the article first.")
    writer_parts(r)
    r["sent"] = time.time()
    writer_put(r)
    return r


def writer_send(b):
    """Send the feature: once to dossiers (the PDF or text file pushed), into a dossier's editorial as special
    edition pages, or into an editorial as its feature, which opens it in editorial mode."""
    rid, how = str(b.get("id") or ""), str(b.get("how") or "")
    writer_ready(rid)
    if how == "once":
        return rep_send(rid, b.get("dossiers") if isinstance(b.get("dossiers"), list) else [])
    if how == "dossier":
        return {"pub": rep_special(rid, str(b.get("dossier") or ""))}
    if how == "editorial":
        p = pubs().get(str(b.get("pub") or ""))
        if not p:
            raise LookupError("No such editorial.")
        lay = dict(p["layout"], special=rid)
        if not lay.get("cover"):
            lay["cover"] = "magazine"   # the cover is where the feature is named
        return {"pub": pub_save(clean_pub({**p, "layout": lay}, p))}
    raise ValueError("Send it to a dossier or an editorial.")

def spread_left(sp, e_=html.escape):
    """A spread's opening page: the lead's picture across the top, the theater, the lead's headline, the line
    under it and its opening. Its facing page carries the rest."""
    p = sp["parts"][0]
    L = p.get("lead") or {}
    pic = (f"<figure class=sppic><img src=\"{e_(p['img'], quote=True)}\" alt=\"\"><figcaption>{e_(p.get('credit') or '')}</figcaption></figure>"
           if p.get("img") else map_figure(p["map"], "sppic spmap") if p.get("map") else "")
    head = f"<a href=\"{e_(L['url'], quote=True)}\">{e_(L.get('head') or '')}</a>" if L.get("url") else e_(L.get("head") or "")
    return (f"<section class='sec onepage spx spl leftpage' data-toc=special><div class=spw{' data-nopic' * (not pic)}>{pic}"
            f"<p class=spk>Special edition · {e_(sp['name'])}</p><h2 class=sph>{head}</h2><p class=spb>{e_(L.get('by') or '')}</p>"
            + (f"<p class=spd>{e_(L['lede'])}</p>" if L.get("lede") else "") + "</div></section>")



# ---- profile parts in editorials
# A profile's or a trace's part, the parts a report has (the cork board places as a board block), set in an
# editorial: live, drawn from what Piquet holds at each Update editorial, or frozen at a date as a copy kept
# in table part_snaps. Drawing downloads nothing; a part never looked for asks through the popup when placed.
PROF_RX = re.compile(r"[pt]:[\w-]{1,40}")
PROF_TTL = 30
_PROF_CACHE = {}
# What fills each part of a profile the first time: the popup's kind and the job it starts.
PROF_NEED = {"news": ("entity_search", "refresh"), "timeline": ("entity_search", "refresh"), "records": ("entity_records", "records"),
             "background": ("entity_background", "background"), "connections": ("entity_connections", "connections"), "social": ("entity_own", "own")}


def prof_parts(kind, x):
    """The parts a profile or trace can place, in a report's order."""
    return [k for k in REP_FOR[kind] if k != "board" and not (k == "background" and kind == "p" and x["type"] not in BG_TYPES)]


def prof_part(owner, part, fresh=False, o=None):
    """{key, title, md, name, html} of one part as it stands now; None for a part it does not have. o: the placed
    block's frame, sum and n."""
    o = o or {}
    kind, x = rep_owner(owner)
    if part not in prof_parts(kind, x):
        return None
    name = x["d"]["name"] if kind == "p" else x["title"]
    if part in ("editor", "analyst"):
        return {"key": part, "title": REP_PARTS[part], "md": rep_body(notes_md(owner, part)), "name": name}
    # Drawn again while the editor works on the page: kept a little, and until the profile itself changes.
    found = db().execute(f"SELECT count(*), max(published) FROM {'entity_docs WHERE entity' if kind == 'p' else 'trace_docs WHERE trace'}=?", (x["id"],)).fetchone()
    ck, now, ver = (owner, part, json.dumps(o, sort_keys=True, default=str)), time.time(), hash(json.dumps([x, found], sort_keys=True, default=str))
    hit = _PROF_CACHE.get(ck)
    if hit and not fresh and hit[1] == ver and now - hit[0] < PROF_TTL:
        return hit[2]
    frame = o.get("frame") or (x.get("frame") if kind == "p" else None) or {"mode": "all"}
    got = rep_profile_parts(x, [part], frame) if kind == "p" else rep_trace_parts(x, [part], frame, o)
    out = {"key": part, "title": REP_PARTS[part], "md": (got.get(part) or "").strip(), "name": name, "html": got.get(part + ":html") or []}
    _PROF_CACHE[ck] = (now, ver, out)
    return out


def prof_freeze(owner, part, o=None):
    """A copy of one part as it stands, for a block that holds still. Frozen again with nothing changed:
    the same copy."""
    p = prof_part(owner, part, fresh=True, o=o)
    if not p:
        raise LookupError("No such part")
    if not p["md"] and not p.get("html"):
        raise ValueError("Nothing in this part to freeze.")
    r = db().execute("SELECT id, made, data FROM part_snaps WHERE owner=? AND part=? ORDER BY made DESC LIMIT 1", (owner, part)).fetchone()
    if r and json.loads(r[2]).get("md") == p["md"]:
        return {"id": r[0], "at": r[1]}
    sid, at = secrets.token_hex(8), time.time()
    with db() as c:
        c.execute("INSERT INTO part_snaps VALUES(?,?,?,?,?)", (sid, owner, part, at, json.dumps(p)))
    return {"id": sid, "at": at}


def prof_snap(sid):
    r = db().execute("SELECT data FROM part_snaps WHERE id=?", (sid,)).fetchone() if re.fullmatch(r"[0-9a-f]{16}", sid or "") else None
    return json.loads(r[0]) if r else None


def prof_block(v, title=""):
    """A placed part as a block's pieces: (heading, pieces), live or the copy frozen for it."""
    if v.get("snap"):
        p = prof_snap(v["snap"])
    else:
        try:
            p = prof_part(v.get("owner"), v.get("part"), o={k: v.get(k) for k in ("frame", "sum", "n") if v.get(k)})
        except LookupError:
            p = None
    if not p or not (p.get("md") or p.get("html")):
        return "", []
    pieces = list(p.get("html") or []) + md_chunks(p["md"])
    if v.get("frame") and not v.get("snap"):
        pieces.append(f"<p class=bdw>{html.escape(frame_label(v['frame']))}{' · summary' if v.get('sum') else ''}</p>")
    if v.get("snap") and v.get("at"):
        pieces.append(f"<p class=bdw>As of {html.escape(board_day(v['at'], True))}</p>")
    return title or f"{p['name']}: {p['title']}", pieces


def prof_need(kind, x, part):
    """The popup and job a part needs before it has anything, or None once it has been looked for."""
    if kind != "p" or part not in PROF_NEED:
        return None
    done = {"news": x.get("covered"), "timeline": x.get("covered"), "records": x.get("rec_at"), "background": x.get("bg_at"),
            "connections": x.get("conn_at"), "social": (x.get("own") or {}).get("checked")}[part]
    return None if done else {"what": PROF_NEED[part][0], "job": PROF_NEED[part][1]}


def profs_menu():
    """Profiles and traces an editorial can place parts of, newest first; each part says whether it needs
    looking for first."""
    out = []
    boards = {o for (o,) in db().execute("SELECT owner FROM boards")}
    rows = [("p", json.loads(d)) for (d,) in db().execute("SELECT data FROM entities ORDER BY created DESC LIMIT 200")]
    rows += [("t", json.loads(d)) for (d,) in db().execute("SELECT data FROM traces ORDER BY created DESC LIMIT 100")]
    for kind, x in rows:
        owner = f"{kind}:{x['id']}"
        parts = [{"key": k, "title": REP_PARTS[k], "need": prof_need(kind, x, k)} for k in prof_parts(kind, x)]
        if owner in boards and any(i["t"] != "subject" for i in board_get(owner).get("items") or []):
            parts.append({"key": "board", "title": REP_PARTS["board"], "need": None})
        out.append({"owner": owner, "name": x["d"]["name"] if kind == "p" else x["title"],
                    "kind": ENTITY_FORMS[x["type"]]["label"] if kind == "p" else "Story trace", "parts": parts})
    return out


def entities_kept():
    """Profiles set to Keep updated, the most recently searched first."""
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM entities")]
    return sorted((e for e in rows if (e.get("keep") or {}).get("on")), key=lambda e: -((e.get("keep") or {}).get("last") or 0))


def entity_refresh(eid):
    """A Refresh pressed on the page: the searches its plan takes, in the background."""
    if _ENT_BUSY.get(eid):
        raise ValueError("This profile is already being searched.")
    why = budget_blocks()
    if why:
        raise ValueError(why)
    _ENT_BUSY[eid] = True

    def go():
        _WHO.kind = "app"
        try:
            entity_search(eid)
        except Exception as ex:
            record("profile", eid, "fail", f"Profile search failed: {ex}", traceback.format_exc())
        finally:
            _ENT_BUSY.pop(eid, None)
    threading.Thread(target=go, daemon=True, name="profile search").start()


def entities_list():
    out = []
    for (d,) in db().execute("SELECT data FROM entities ORDER BY created DESC"):
        e = json.loads(d)
        out.append({"id": e["id"], "type": e["type"], "name": e["d"]["name"], "created": e["created"], "frame": frame_label(e["frame"]),
                    "sub": ", ".join(x for x in [e["d"].get("role"), e["d"].get("org"), e["d"].get("industry"), e["d"].get("region"),
                                                 e["d"].get("county"), e["d"].get("state")] if x)[:90]})
    return out


def entity_delete(eid):
    with db() as c:
        c.execute("DELETE FROM entities WHERE id=?", (eid,))
        c.execute("DELETE FROM entity_docs WHERE entity=?", (eid,))
        c.execute("DELETE FROM entity_posts WHERE entity=?", (eid,))
        c.execute("DELETE FROM entity_records WHERE entity=?", (eid,))
        c.execute("DELETE FROM entity_checks WHERE entity=?", (eid,))
        c.execute("DELETE FROM notes WHERE owner=?", ("p:" + eid,))
        c.execute("DELETE FROM boards WHERE owner=?", ("p:" + eid,))


def entity_forms():
    return {t: {"label": f["label"], "fields": [{"key": k, "label": l, "shape": s, "options": ENTITY_KINDS.get(t, []) if s == "pick" else []}
                                                for k, l, s, _ in f["fields"]]} for t, f in ENTITY_FORMS.items()} | {"presets": FRAME_PRESETS}


# ---------------------------------------------------------------- look up
TYPE_WORDS = {
    "agency": r"sheriff|police|\bcounty\b|commission|school board|school district|department of|\bagency\b|bureau|administration|city of|state patrol|office of|\bcity council\b|\bboard of\b",
    "company": r"\b(?:inc|corp|corporation|llc|ltd|plc|co|company|airlines?|bank|holdings|technolog(?:y|ies)|systems|motors|pharma\w*|electronics|energy|group inc)\b\.?",
    "group": r"\bparty\b|\bunion\b|committee|\bfront\b|brigade|militia|movement|coalition|alliance|association|foundation|\bclub\b|\barmy\b|cartel|\bgang\b|\bcouncil\b|\bleague\b|\bsociety\b",
}


def lookup_guess(q):
    """The type the name looks like. Wrong guesses cost one tap: the lookup always offers all four."""
    for t, rx in TYPE_WORDS.items():
        if re.search(rx, q, re.I):
            return t
    words = q.split()
    if len(words) == 1 and q.isupper() and 2 <= len(q) <= 6:
        return "group"
    return "person" if 2 <= len(words) <= 4 and all(w[:1].isupper() or w.lower() in ("de", "van", "von", "la", "del", "bin") for w in words) else "company" if len(words) == 1 else "person"


def _lk(s):
    return re.sub(r"[^a-z0-9 ]+", "", s.lower().replace("&", "and")).strip()


def lookup_local(q):
    """Matches among what Piquet already knows, no download: Groups page, War Room deployment groups, the
    reader's AO places, profiles and traces."""
    q = clean(q)[:120]
    k = _lk(q)
    out = []
    if len(k) < 2:
        return {"q": q, "guess": "person", "matches": []}

    def hit(*names, exact_only=False):
        for n in names:
            m = _lk(n)
            if m and (m == k or (not exact_only and len(k) >= 3 and (f" {k} " in f" {m} " or (len(m) >= 4 and f" {m} " in f" {k} ")))):
                return True
        return False

    for e in entities_list():
        if hit(e["name"]):
            out.append({"source": "Your profiles", "kind": "profile", "id": e["id"], "name": e["name"], "type": e["type"], "sub": e["sub"]})
    for g in load_groups():
        names = [g.get("name", "")] + list(g.get("names") or [])
        abbr = list(g.get("acronyms") or [])
        if hit(*names) or q in abbr:
            kind = g.get("kind") if g.get("kind") in ENTITY_KINDS["group"] else ""
            out.append({"source": "Groups page", "kind": "new", "type": "group", "name": g.get("name", ""),
                        "sub": clean(str(g.get("about") or ""))[:110],
                        "fill": {"name": g.get("name", ""), "abbrevs": abbr[:6], "kind": kind}})
    try:
        dep = dep_file()
    except Exception:
        dep = {}
    for g in dep.get("groups") or []:
        if hit(g.get("name", ""), *(g.get("terms") or []), exact_only=False):
            out.append({"source": "War Room deployments", "kind": "new", "type": "group", "name": g["name"],
                        "sub": " ".join(x for x in (g.get("kind"), g.get("country") and "for " + g["country"]) if x),
                        "fill": {"name": g["name"], "kind": "armed group" if g.get("kind") in ("mercenary", "militia", "armed") else "",
                                 "region": g.get("country") or ""}})
    p = profile()
    for place in ao_places(p) + [x for x in (p.get("city"),) if x]:
        if hit(place):
            kind = "sheriff's office" if re.search(r"sheriff", q, re.I) else "police" if re.search(r"police", q, re.I) else ""
            out.append({"source": "Your AO", "kind": "new", "type": "agency", "name": place, "sub": "A place in your AO",
                        "fill": {"name": q if kind else place, "county": place if re.search(r"county", place, re.I) else "", "state": p.get("state") or "", "kind": kind}})
    for t in traces_list():
        if hit(t["title"], *(t.get("words") or [])):
            out.append({"source": "Story traces", "kind": "trace", "id": t["id"], "name": t["title"], "sub": ", ".join(t.get("words") or [])[:90]})
    return {"q": q, "guess": lookup_guess(q), "matches": out[:12]}


WD_MB = 0.02
_WIKIDATA = {}


def lookup_wikidata(q):
    """Wikidata's name search: label and one-line description of each entry. One small request."""
    q = clean(q)[:100]
    if len(q) < 2:
        return []
    hit = _WIKIDATA.get(q.lower())
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    url = ("https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&language=en&uselang=en&type=item&limit=8&search="
           + quote(q))
    _, raw, _ = fetch_bytes(url, limit=400_000)
    out = []
    for r in (json.loads(raw.decode("utf-8", "replace")).get("search") or [])[:8]:
        desc = clean(r.get("description") or "")
        t = wd_type(desc) or ("person" if re.search(r"american|british|\d{4}", desc, re.I) else "")
        out.append({"id": r.get("id"), "name": clean(r.get("label") or ""), "description": desc, "type": t,
                    "url": "https://www.wikidata.org/wiki/" + str(r.get("id"))})
    _WIKIDATA[q.lower()] = (time.time(), out)
    return out


# ---------------------------------------------------------------- free keys
# Keys and contact details for free services. None is required; a service without one shows as off.
FREE_KEYS = [
    {"id": "apidata", "label": "api.data.gov", "unlocks": "FEC donations and committees, FBI Crime Data", "link": "https://api.data.gov/signup/",
     "how": ["Open the sign-up page and enter your first name, last name and email address.", "The key arrives by email within a minute or two."],
     "fields": [("key", "Key")]},
    {"id": "courtlistener", "label": "CourtListener token", "unlocks": "Federal court cases",
     "link": "https://www.courtlistener.com/register/", "link2": "https://www.courtlistener.com/help/api/rest/", "link2_label": "API help",
     "how": ["Make a free CourtListener account and confirm the email it sends.", "Signed in, open your profile menu, then Developer Tools (or API help, Your authorization token).",
             "Copy the token shown there."],
     "fields": [("key", "Token")]},
    {"id": "companies_house", "label": "Companies House (optional)", "unlocks": "UK companies",
     "link": "https://developer.company-information.service.gov.uk/get-started",
     "how": ["Register a Companies House developer account and confirm the email.", "Under Your applications, create an application (choose Live, any name).",
             "In the application, create a REST API key and copy it."],
     "fields": [("key", "Key")]},
    {"id": "sam", "label": "SAM.gov key", "unlocks": "Exclusions from federal contracts", "link": "https://sam.gov/",
     "link2": "https://open.gsa.gov/api/entity-api/", "link2_label": "GSA's API page",
     "how": ["Sign in to SAM.gov (it uses a free Login.gov account; make one if asked).", "Open your Workspace, then your profile, Account Details.",
             "Under Public API Key, enter your password to show the key, and copy it. It lasts 90 days; come back for a new one when Test says Wrong key."],
     "fields": [("key", "Key")]},
    {"id": "dol", "label": "Labor Department key", "unlocks": "OSHA inspections", "link": "https://dataportal.dol.gov/registration",
     "how": ["Register on the DOL data portal with your email and confirm it.", "Signed in, open API Keys and create a key, then copy it."],
     "fields": [("key", "Key")]},
    {"id": "edgar", "label": "SEC EDGAR contact", "unlocks": "SEC filings",
     "link": "https://account.proton.me/signup", "link_label": "Proton Mail sign-up", "link2": "https://www.sec.gov/os/accessing-edgar-data", "link2_label": "SEC rules",
     "how": ["No key: the SEC asks every program for a name and an email address in each request.",
             "Use an address of your own, or make a free one at Proton Mail (choose Free; it may ask for a CAPTCHA), such as name-piquet@proton.me.",
             "Enter the name and the address here. They stay on this machine and go only to the SEC."],
     "fields": [("name", "Name"), ("email", "Email address")]},
    {"id": "opensanctions", "label": "OpenSanctions", "unlocks": "Sanctions lists and politically exposed people",
     "link": "https://www.opensanctions.org/account/credentials/", "link2": "https://www.opensanctions.org/docs/commercial/exemption/", "link2_label": "Free use",
     "how": ["Sign up for an OpenSanctions account; it starts with free credits.", "For personal, non-commercial use, ask for free access on its Free use page.",
             "Under Account, Credentials, create an API key and copy it."],
     "fields": [("key", "Key")]},
    {"id": "ucdp", "label": "UCDP token", "unlocks": "Fighting events and deaths on War Room theaters (Uppsala Conflict Data Program)",
     "link": "https://ucdp.uu.se/apidocs/", "link_label": "UCDP's API page", "link2": "mailto:mertcan.yilmaz@pcr.uu.se?subject=UCDP%20API%20access%20token",
     "link2_label": "Email for a token",
     "how": ["There is no sign-up form: UCDP gives tokens by email, free.", "Email the API maintainer (the second link) with your name, affiliation (or private person), "
             "role, and a line on the use: a personal news monitor reading the monthly Candidate events.",
             "The token comes back within 3 to 5 working days. Paste it here, Save, then Test."],
     "fields": [("key", "Token")]},
    {"id": "abuseipdb", "label": "AbuseIPDB key (optional)", "unlocks": "An outside check of your address's reputation, once a day, in the IP reputation estimate",
     "link": "https://www.abuseipdb.com/register", "link2": "https://docs.abuseipdb.com/", "link2_label": "API docs",
     "how": ["Make a free AbuseIPDB account and confirm the email.", "Open your account, API, and create a key (any name).",
             "Paste it here, Save, then Test. Piquet sends AbuseIPDB your public address once a day to read its abuse confidence score."],
     "fields": [("key", "Key")]},
    {"id": "firms", "label": "NASA FIRMS map key", "unlocks": "Satellite heat spots (fires) on War Room and Commands maps",
     "link": "https://firms.modaps.eosdis.nasa.gov/api/map_key/", "link_label": "FIRMS map key page",
     "how": ["On NASA's FIRMS map key page, press Get MAP_KEY and enter your email address.", "The key arrives by email within a minute or two.",
             "Paste it here, Save, then Test. It is free; FIRMS allows 5,000 requests every ten minutes, and Piquet sends one a theater every 12 hours."],
     "fields": [("key", "Map key")]},
    {"id": "acled", "label": "ACLED account", "unlocks": "Conflict events by type on War Room, CIP and Commands maps, pop-outs, Counts and PROSE maps",
     "link": "https://acleddata.com/user/register", "link_label": "ACLED sign-up", "link2": "https://acleddata.com/api-documentation/getting-started",
     "link2_label": "ACLED's API pages",
     "how": ["Register at ACLED with your email address and confirm it. It is free for non-commercial use.",
             "API access needs a Research account, which ACLED gives to an institutional email (a university, newsroom or NGO address). "
             "A public email such as Gmail gets an Open account, which has no API access.",
             "Research account: enter the email and password here, Save, then Test. Piquet logs in for a token and reads once a week.",
             "Open account: sign in at acleddata.com, open the Data Export Tool, export your countries as CSV or Excel, then press Import file here. "
             "ACLED's terms forbid crawling its site, so Piquet only reads what you download."],
     "fields": [("email", "Email address"), ("password", "Password")]},
    {"id": "kaggle", "label": "Kaggle key", "unlocks": "The Ukrainian Air Force's daily drone and missile launches and shoot-downs, against the salvos on Strikes",
     "link": "https://www.kaggle.com/account/login", "link_label": "Kaggle sign-in", "link2": "https://www.kaggle.com/datasets/piterfm/massive-missile-attacks-on-ukraine",
     "link2_label": "The dataset",
     "how": ["Make a free Kaggle account (or sign in) and confirm the email.", "Open your profile picture, Settings, and under API press Create New Token. "
             "A legacy key comes as kaggle.json holding your username and key; a new token (it starts with KGAT_) is shown once.",
             "Enter your Kaggle username and the key or token here, Save, then Test. Piquet asks for the dataset's description once a day "
             "and downloads its daily file only when it changed."],
     "fields": [("username", "Username"), ("key", "Key or token")]},
    {"id": "dvids", "label": "DVIDS key", "unlocks": "What each combatant command publishes, on the Commands page",
     "link": "https://api.dvidshub.net/",
     "how": ["On the DVIDS API page, press Sign up and make a login.", "Create an API account, then an application (any name).", "Copy the application's key (it starts with key-)."],
     "fields": [("key", "Key")]},
]


# What each service allows, how long its key lasts, and where its data shows in Piquet (read from the services' own
# pages 2026-11-21; change a line here when a service changes its terms). "used" items are (label, page address).
KEY_USED = {
    'apidata': [('Profiles: FEC donations and committees', '#traces'), ('Agency profiles: FBI crime figures', '#traces')],
    'courtlistener': [('Profiles: federal court dockets', '#traces')],
    'companies_house': [('Company profiles: UK company record, officers, filings', '#traces')],
    'sam': [('Profiles: exclusions from federal contracts (background check)', '#traces')],
    'dol': [('Company profiles: OSHA inspections (background check)', '#traces')],
    'edgar': [('Profiles: SEC filings', '#traces')],
    'opensanctions': [('Profiles: sanctions lists and politically exposed people', '#traces')],
    'ucdp': [('War Room theaters: fighting events and deaths', '#war'), ('Counts page: deaths by month', '#counts')],
    'abuseipdb': [('IP reputation (estimate), beside the logo and on the Dashboard', '#settings')],
    'firms': [('War Room maps: heat spots', '#war'), ('Commands maps: heat spots', '#commands')],
    'acled': [('War Room maps: ACLED events layer', '#war'), ('CIP map: ACLED events layer', '#cip'), ('Commands maps: ACLED events layer', '#commands'), ('Counts page: fatalities', '#counts'), ('PROSE map pages', '#war')],
    'kaggle': [("War Room theaters: Strikes, salvos against the Ukrainian Air Force's figures", '#war')],
    'dvids': [('Commands page: what each command publishes', '#commands')],
}


def key_facts():
    """Each key's stated limits and lifetime (key-facts.json, this Piquet's own copy when it has one), with where its
    data shows on the pages (KEY_USED)."""
    try:
        with open(fact_path("key-facts.json"), encoding="utf-8") as f:
            ks = json.load(f).get("keys") or {}
    except (OSError, ValueError):
        ks = {}
    return {k: dict(ks.get(k) or {}, used=KEY_USED.get(k) or []) for k in set(ks) | set(KEY_USED)}


def free_keys_raw():
    return kv_get("free_keys", {}) or {}


def free_key(kid):
    """What the services need for one key, or None when it is not set (the source is then off)."""
    v = free_keys_raw().get(kid) or {}
    spec = next((k for k in FREE_KEYS if k["id"] == kid), None)
    return v if spec and all(v.get(f) for f, _ in spec["fields"]) else None


def free_keys_view():
    raw, tested = free_keys_raw(), kv_get("free_keys_test", {}) or {}
    out = []
    for k in FREE_KEYS:
        v, t = raw.get(k["id"]) or {}, tested.get(k["id"]) or {}
        ok = free_key(k["id"]) is not None
        out.append({"id": k["id"], "label": k["label"], "unlocks": k["unlocks"], "link": k["link"], "link2": k.get("link2", ""),
                    "link_label": k.get("link_label", "Sign up"), "link2_label": k.get("link2_label", ""), "how": k.get("how") or [],
                    "fields": [{"key": f, "label": l, "set": bool(v.get(f)),
                                "shown": (v.get(f) if f in ("name", "email", "username") else ("••••••••" if f == "password" and v.get(f) else "…" + v[f][-4:] if v.get(f) else ""))} for f, l in k["fields"]],
                    "state": "not set" if not ok else t.get("state") if t.get("state") in ("working", "wrong key", "no api") else "set",
                    "tested": t.get("at", 0), "detail": t.get("detail", "") if ok else "", **key_facts_view(k["id"], v)})
    return out


def key_facts_view(kid, v):
    """A key's limits, lifetime and the places its data shows; with an expiring key, the days it has left."""
    f = key_facts().get(kid) or {}
    out = {"limits": f.get("limits", ""), "limits_src": f.get("src", ""), "life": f.get("life", ""),
           "used": [{"label": l, "href": h} for l, h in f.get("used") or []], "left": None, "budget": svc_budget_view(kid)}
    if f.get("days") and v.get("saved"):
        out["left"] = max(0, round(f["days"] - (time.time() - v["saved"]) / 86400))
    return out


def free_keys_save(b):
    kid = b.get("id")
    spec = next((k for k in FREE_KEYS if k["id"] == kid), None)
    if not spec:
        raise LookupError("No such key")
    raw = free_keys_raw()
    cur = dict(raw.get(kid) or {})
    for f, _ in spec["fields"]:
        if f in b:
            v = str(b.get(f) or "")[:200] if f == "password" else re.sub(r"\s+", " " if f == "name" else "", str(b.get(f) or "")).strip()[:200]
            if f == "email" and v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
                raise ValueError("That is not an email address.")
            if v:
                cur[f] = v
            else:
                cur.pop(f, None)
    if not any(cur.get(f) for f, _ in spec["fields"]):
        cur = {}
    elif any(f in b and b.get(f) for f, _ in spec["fields"]):
        cur["saved"] = time.time()
    if cur:
        raw[kid] = cur
    else:
        raw.pop(kid, None)
    kv_set("free_keys", raw)
    if kid == "acled":
        kv_set("acled_auth", {})
    t = kv_get("free_keys_test", {}) or {}
    t.pop(kid, None)
    kv_set("free_keys_test", t)
    return free_keys_view()


ABUSE_CHECK = "https://api.abuseipdb.com/api/v2/check?ipAddress="
IP_TRACE = "https://1.1.1.1/cdn-cgi/trace"     # Cloudflare's trace page: "ip=" is the address the internet sees


def abuse_check():
    """Once a day with an AbuseIPDB key: this address's abuse confidence score (0-100), kept for the estimate."""
    v = free_key("abuseipdb")
    if not v:
        return 0
    _, t = fetch(IP_TRACE)
    ip = (re.search(r"^ip=(\S+)$", t or "", re.M) or [None, ""])[1]
    if not ip:
        raise ValueError("Could not read this address from Cloudflare's trace page")
    _, raw, _ = fetch_bytes(ABUSE_CHECK + quote(ip) + "&maxAgeInDays=90", limit=100_000, extra={"Key": v["key"], "Accept": "application/json"})
    d = (json.loads(raw.decode("utf-8", "replace")) or {}).get("data") or {}
    kv_set("abuseipdb_check", {"at": time.time(), "ip": ip, "score": int(d.get("abuseConfidenceScore") or 0), "reports": int(d.get("totalReports") or 0),
                               "isp": d.get("isp") or "", "usage": d.get("usageType") or "", "last": d.get("lastReportedAt") or ""})
    return 1


def free_key_test(kid):
    """Ask the service for something tiny with the key. 'working', 'wrong key', or an unreachable note."""
    v = free_key(kid)
    if not v:
        raise ValueError("Not set.")
    H = {}
    if kid == "acled":
        from piquet.acled import acled_test  # imported when called: defined later
        state, detail = acled_test()
        t = kv_get("free_keys_test", {}) or {}
        t[kid] = {"state": state, "detail": detail, "at": time.time()}
        kv_set("free_keys_test", t)
        return free_keys_view()
    if kid == "kaggle":
        from piquet.strikes import kaggle_test  # imported when called: defined later
        state, detail = kaggle_test()
        t = kv_get("free_keys_test", {}) or {}
        t[kid] = {"state": state, "detail": detail, "at": time.time()}
        kv_set("free_keys_test", t)
        return free_keys_view()
    if kid == "apidata":
        url, H = "https://api.open.fec.gov/v1/candidates/?per_page=1", {"X-Api-Key": v["key"]}
    elif kid == "courtlistener":
        url, H = "https://www.courtlistener.com/api/rest/v4/courts/?page_size=1", {"Authorization": "Token " + v["key"]}
    elif kid == "companies_house":
        url, H = "https://api.company-information.service.gov.uk/company/00000006", {"Authorization": "Basic " + base64.b64encode((v["key"] + ":").encode()).decode()}
    elif kid == "sam":
        url = "https://api.sam.gov/entity-information/v3/entities?registrationStatus=A&page=0&size=1&api_key=" + quote(v["key"])
    elif kid == "dol":
        url, H = "https://apiprod.dol.gov/v4/get/OSHA/inspection/json?limit=1", {"X-API-KEY": v["key"]}
    elif kid == "opensanctions":
        url, H = "https://api.opensanctions.org/search/default?limit=1&q=test", {"Authorization": "ApiKey " + v["key"]}
    elif kid == "dvids":
        url = f"{DVIDS_SEARCH}?max_results=1&fields=title&api_key=" + quote(v["key"])
    elif kid == "ucdp":
        url, H = f"{UCDP_API}{(kv_get('ucdp') or {}).get('newest') or UCDP_FIRST}?pagesize=1", {"x-ucdp-access-token": v["key"]}
    elif kid == "abuseipdb":
        url, H = ABUSE_CHECK + "127.0.0.1&maxAgeInDays=1", {"Key": v["key"], "Accept": "application/json"}
    elif kid == "firms":
        url = FIRMS_STATUS + quote(v["key"])
    else:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["email"]):
            raise ValueError("That is not an email address.")
        url, H = "https://data.sec.gov/submissions/CIK0000320193.json", {"User-Agent": f"{v['name']} {v['email']}"}
    state, detail = "unreachable", ""
    try:
        _, raw, _ = fetch_bytes(url, limit=200_000, extra=H)
        state = "working"
        if kid == "firms":
            # FIRMS answers a wrong key with a sentence, not an error code: a working one gets its transaction counts.
            try:
                st = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                st = {}
            if not isinstance(st, dict) or "transaction_limit" not in st:
                state, detail = "wrong key", raw.decode("utf-8", "replace").strip()[:120] or "FIRMS refused it."
            else:
                detail = f"{st.get('current_transactions', 0)} of {st['transaction_limit']} requests used in this ten minutes"
    except BudgetHeld as e:
        detail = e.msg
    except HTTPError as e:
        if e.code == 404 and kid == "companies_house":
            state = "working"
        elif e.code in (401, 403):
            state, detail = "wrong key", "The service refused it."
        elif e.code == 429:
            detail = "The service asked for a pause. Try again later."
        else:
            detail = f"The service answered {e.code}."
    except DataCapReached as e:
        detail = str(e)
    except (OSError, ValueError):
        detail = "Could not reach the service."
    t = kv_get("free_keys_test", {}) or {}
    t[kid] = {"state": state, "detail": detail, "at": time.time()}
    kv_set("free_keys_test", t)
    return free_keys_view()


def tokens_ready():
    """Every token-gated data stream at a glance: its state (not set, set, working, wrong key, no api, expiring,
    over budget), its budget use, its last request, its last pull where it has one, and where its data shows."""
    from piquet.acled import acled_status  # imported when called: defined later
    out = []
    for k in free_keys_view():
        kid, st = k["id"], k["state"]
        if st != "not set" and k.get("left") is not None and k["left"] <= 7:
            st = "expiring"
        if st != "not set" and any(b["used"] >= b["most"] for b in k.get("budget") or []):
            st = "over budget"
        with SVC_LOCK:
            ts = list(SVC_USE.get(kid) or (kv_get("svc_use", {}) or {}).get(kid) or [])
        pull = {}
        if kid == "ucdp":
            u = kv_get("ucdp", {}) or {}
            pull = {"at": u.get("at", 0), "what": f"{len(u.get('rel') or {})} monthly releases kept", "error": u.get("error", "")}
        elif kid == "acled":
            a = acled_status()
            pull = {"at": a["at"] or a["imported"], "what": f"{a['rows']:,} events kept" + (f", {a['first']} to {a['last']}" if a["rows"] else ""),
                    "error": a["error"]}
        out.append({"id": kid, "label": k["label"], "state": st, "detail": k.get("detail", ""), "unlocks": k["unlocks"], "used": k["used"],
                    "budget": k.get("budget") or [], "last": max(ts) if ts else 0, "pull": pull, "limits": k["limits"], "left": k.get("left")})
    return out


# What this file adds, for `from piquet.profiles import *`: every name defined here, underscored ones too.


# ================================================================ pop-outs
# A country, theater, command or event popped out into a window of its own over the page, to keep beside another
# one: the same tabs for each (Overview, Events, Articles, Forces, Incidents, Casualties, Data), filled from what
# Piquet holds. Downloads nothing.
POP_KINDS = ("country", "theater", "command", "event")
POP_MAX = 200
CASUALTY_RX = re.compile(r"\b(kill|killed|dead|deaths?|died|injur|wounded|casualt|missing)", re.I)


def pop_events(match):
    """A pop-out's events, sports news left out (it crowds the maps' cards and pop-outs)."""
    evs = [r for r in (PICTURE.get("index") or {}).values() if match(r) and not is_sports(r)]
    evs.sort(key=lambda r: (LEVELS.index(r["level"]) if r.get("level") in LEVELS else 9, -(r.get("n_sources") or 0), -(r.get("last_seen") or 0)))
    return evs[:POP_MAX]


def pop_lists(evs):
    """Events, their articles (one row per address) and their figures, split into casualties and the rest."""
    events = [{"id": r["id"], "headline": r["headline"], "source": r.get("headline_source") or "", "url": r.get("headline_url") or "",
               "level": r.get("level") or "", "n": r.get("n_sources") or 0, "ts": r.get("last_seen") or r.get("first_seen") or 0} for r in evs]
    arts, seen, figs = [], set(), []
    for r in evs:
        for m in r.get("members") or []:
            u = m.get("url")
            if u and u not in seen and "news.google.com" not in u:
                seen.add(u)
                arts.append({"url": u, "title": m.get("title") or "", "source": m.get("source") or "", "ts": m.get("published") or 0, "event": r["id"]})
        for f in r.get("figures") or []:
            if isinstance(f, dict) and f.get("figure"):
                figs.append({"figure": f["figure"], "source": f.get("source") or "", "event": r["id"], "headline": r["headline"], "ts": r.get("last_seen") or 0})
    arts.sort(key=lambda a: -(a["ts"] or 0))
    cas = [f for f in figs if CASUALTY_RX.search(f["figure"])]
    return events, arts[:POP_MAX * 2], cas[:POP_MAX], [f for f in figs if f not in cas][:POP_MAX]


def pop_forces(names, hi=None):
    """Forces in or from these countries: now, or for a past column the latest count dated on or before hi."""
    try:
        rows = dep_all()
        if hi:
            rows = rows + dep_hist_rows()
            day = datetime.fromtimestamp(hi, TZ).strftime("%Y-%m-%d")
            rows = [x for x in rows if str(x.get("asof") or "")[:10] and str(x.get("asof"))[:10] <= day
                    and not (x.get("until") and x["until"] < day)]
            # As of then: one count for each force, place, basis and source, the newest dated by then.
            newest = {}
            for x in rows:
                k_ = (x["force"], x["kind"], x.get("where"), dep_basis(x), x.get("src"))
                if k_ not in newest or str(x.get("asof")) > str(newest[k_].get("asof")):
                    newest[k_] = x
            rows = list(newest.values())
        rows = dep_best(rows)
    except Exception as e:
        log(f"pop-out: deployments left out ({e})")
        return []
    out = []
    for x in rows:
        side = "here" if x.get("where") in names and x.get("country") not in names else "abroad" if x.get("country") in names and x.get("where") not in names else ""
        if side:
            basis = DEP_BASIS_WORD.get(dep_basis(x), "") if x["kind"] == "troops" else ""
            out.append({"force": x["force"], "kind": x["kind"], "count": x.get("count"), "unit": (basis + " " if basis else "") + dep_unit(x), "where": x.get("where") or "",
                        "what": x.get("what") or "", "official": bool(x.get("official")), "src": x.get("src") or "", "side": side, "asof": str(x.get("asof") or "")[:10], **dep_proof(x)})
    out.sort(key=lambda x: -(x["count"] or 0))
    return out[:POP_MAX]


def pop_incidents(tids, keep=None):
    now = time.time()
    inc = [e for e in incidents_for(list(tids), now - 30 * 86400, now, ucdp=True) if not keep or keep(e)]
    return [pop_inc(e) for e in sorted(inc, key=lambda e: -e["ts"])[:POP_MAX]]


def pop_inc(e):
    """An incident for a pop-out's list, with UCDP's estimate and the reports it was matched to."""
    return {"id": e["id"], "ts": e["ts"], "kind": e["kind"], "label": INCIDENT_LABELS.get(e["kind"], e["kind"]) + (f", {e['ucdp']['violence']}" if e.get("ucdp") and e["ucdp"].get("violence") else ""),
            "place": e["place"], "headline": e["headline"], "url": e["url"], "src": e["src"] + (", via GDELT" if e.get("gdelt") else ""),
            "ucdp": e.get("ucdp"), "also": e.get("also") or [], "match": e.get("ucdp_match") or []}


def pop_inside(geo):
    """Whether a point lies in a country, as the map's outlines draw it; None when the map has no such country."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    L = geo_shapes("countries")
    f = next((f for f in L["features"] if f[0] == geo), None)
    return (lambda lat, lon: lat is not None and lon is not None and in_rings(lat, lon, f[2], L["scale"])) if f else None


def pop_past(kind, key, names, tids, lo, hi, inside=None):
    """A column set to a past month, year or span, from what Piquet kept: the briefs' leads and figures, the
    articles read then, the incidents recorded then, and the forces as last counted by then."""
    words = [w for w in names if len(w) >= 3][:24]
    hit = lambda t: any(re.search(r"\b" + re.escape(w) + r"\b", t or "", re.I) for w in words)
    evs, seen, figs = [], set(), []
    for created, d in db().execute("SELECT created, data FROM briefs WHERE created BETWEEN ? AND ? ORDER BY created DESC", (lo, hi)):
        b = json.loads(d)
        for w in b.get("war") or []:
            mine = kind == "theater" and w.get("id") == key or w.get("id") in tids
            for x in w.get("leads") or []:
                if (mine or hit(x.get("headline"))) and x.get("id") not in seen:
                    seen.add(x.get("id"))
                    evs.append({"id": x.get("id") or "", "headline": x.get("headline") or "", "source": x.get("source") or "", "url": x.get("url") or "",
                                "level": x.get("level") or "", "n": 0, "ts": x.get("posted") or created})
            if mine:
                for f in w.get("figures") or []:
                    if isinstance(f, dict) and f.get("figure") and f["figure"] not in {g["figure"] for g in figs}:
                        figs.append({"figure": f["figure"], "source": f.get("source") or "", "event": "", "headline": w.get("name") or "", "ts": created})
    arts = []
    if words:
        q = " OR ".join("title LIKE ?" for _ in words)
        for u, t, src, pub in db().execute(f"SELECT url, title, source, published FROM articles WHERE published BETWEEN ? AND ? AND ({q}) ORDER BY published DESC LIMIT ?",
                                            [lo, hi] + [f"%{w}%" for w in words] + [POP_MAX * 2]):
            if hit(t):
                arts.append({"url": u, "title": t or "", "source": src or "", "ts": pub or 0, "event": ""})
    inc = [e for e in incidents_for(list(tids), lo, hi, ucdp=True) if not inside or inside(e["lat"], e["lon"])]
    inc = [pop_inc(e) for e in sorted(inc, key=lambda e: -e["ts"])[:POP_MAX]]
    forces = pop_forces(set(names), hi) if kind != "event" else []
    figs += past_figs_for(set(names), lo, hi)
    cas = [f for f in figs if CASUALTY_RX.search(f["figure"])]
    return {"events": evs[:POP_MAX], "articles": arts, "forces": forces, "incidents": inc, "casualties": cas, "data": [f for f in figs if f not in cas]}


def pop_held():
    """From when Piquet holds each kind of record, so a column can say what it cannot show."""
    c = db()
    first = lambda sql: (c.execute(sql).fetchone() or [None])[0]
    try:
        asof = sorted(str(x.get("asof"))[:10] for x in dep_all() if x.get("asof"))
    except Exception:
        asof = []
    return {"briefs": first("SELECT min(created) FROM briefs"), "articles": first("SELECT min(published) FROM articles"),
            "incidents": first("SELECT min(ts) FROM incidents"), "forces": asof[0] if asof else ""}


def popout(kind, key, lo=None, hi=None):
    """One pop-out's contents: its title, a few overview lines and each tab's list. lo and hi: a past month, year
    or span (seconds), for a column set to compare with another time; without them, now."""
    key = str(key or "")[:120]
    if kind == "country":
        d = map_country(key, full=True)
        names = {d["geo"], d["name"]}
        evs = pop_events(lambda r: names & set((r.get("countries") or [])[:3]))
        forces = [dict(x, side="here") for x in d["forces"]] + [dict(x, side="abroad") for x in d["abroad"]]
        inc = [{**e, "label": d["incidents"]["labels"].get(e["kind"], e["kind"])} for e in d["incidents"]["recent"]]
        over = [("Theaters", ", ".join(t["name"] + (" (near)" if t["near"] else "") for t in d["theaters"]) or "None"),
                ("Command", d["command"]["short"] if d["command"] else "None"), ("Forces here", d["n_forces"]), ("Its forces abroad", d["n_abroad"]),
                ("Events now", d["n_events"]), ("Incidents, 30 days", d["incidents"]["n"])]
        title, sub = d["name"], "Country"
    elif kind == "theater":
        t = next((x for x in PICTURE.get("war", {}).get("theaters", []) if x["id"] == key), None)
        meta = next((x for x in load_theaters() if x["id"] == key), None)
        if not t and not meta:
            raise LookupError("No such theater.")
        t = {**(meta or {}), **(t or {}), "commands": com_badges(t or meta)}
        names = set(t.get("countries") or [])
        ids = set(t.get("ids") or [])
        evs = pop_events(lambda r: r["id"] in ids)
        forces, inc = pop_forces(names), pop_incidents([key])
        fires_n = firms_count([key]) if free_key("firms") else None
        over = [("Level", (t.get("level") or "").title() or "None"), ("Countries", ", ".join(sorted(names)) or "None"),
                ("Commands", ", ".join(c["short"] for c in t.get("commands") or []) or "None"), ("Events", t.get("n_events") or 0),
                ("Outlets", t.get("n_sources") or 0), ("Trend", t.get("trend") or "")] \
            + ([(f"Heat spots, last {FIRMS_SHOW_DAYS} days (NASA FIRMS)", fires_n)] if fires_n is not None else [])
        title, sub = t["name"], "Theater · " + (", ".join(sorted(names)[:4]) or "no country set")
    elif kind == "command":
        c = command_view(key)
        if not c:
            raise LookupError("No such command.")
        names = set(c.get("countries") or [])
        tids = [x["id"] for x in c.get("theaters") or []]
        evs = pop_events(lambda r: names & set((r.get("countries") or [])[:3]))
        forces, inc = pop_forces(names), pop_incidents(tids)
        over = [("Name", c["name"]), ("Headquarters", c.get("hq") or ""), ("Leader", (c.get("leader") or {}).get("name", "") if isinstance(c.get("leader"), dict) else c.get("leader") or ""),
                ("Countries", len(names)), ("Theaters", ", ".join(x["name"] for x in c.get("theaters") or []) or "None")]
        title, sub = c.get("short") or c["name"], "Command"
    elif kind == "event":
        r = PICTURE.get("index", {}).get(key)
        if not r:
            raise LookupError("That event has aged out of the window.")
        rel = {x["id"] if isinstance(x, dict) else x for x in r.get("related") or []}
        evs = [r] + pop_events(lambda e: e["id"] in rel)
        names = set((r.get("countries") or [])[:3])
        forces, inc = [], []
        over = [("Level", (r.get("level") or "").title()), ("Outlets", r.get("n_sources") or 0), ("Reports", r.get("n_reports") or 0),
                ("Countries", ", ".join(sorted(names)) or "None"), ("First seen", when_text(r.get("first_seen") or 0))]
        title, sub = r["headline"], "Event · " + (", ".join((r.get("countries") or [])[:3]) or "no country named")
    else:
        raise LookupError("Pop out a country, theater, command or event.")
    events, arts, cas, data = pop_lists(evs)
    if not (lo and hi) and kind in ("country", "theater", "command"):
        try:
            from piquet.signals import ioda_incidents  # imported when called: defined later
            inc = sorted(list(inc) + ioda_incidents(names), key=lambda e: -(e.get("ts") or 0))
        except Exception as e:
            log(f"pop-out: outages left out ({e})")
        try:
            from piquet.acled import acled_pop  # imported when called: defined later
            a_inc, a_cas, a_over = acled_pop(names)
            inc = sorted(list(inc) + a_inc, key=lambda e: -(e.get("ts") or 0))
            cas = cas + a_cas
            over = list(over) + a_over
        except Exception as e:
            log(f"pop-out: ACLED left out ({e})")
    out = {"kind": kind, "key": key, "title": title, "sub": sub, "overview": [{"label": a, "value": b} for a, b in over if b not in ("", None)],
           "own": d.get("own") if kind == "country" else None,
           "events": events, "articles": arts, "forces": forces, "incidents": inc, "casualties": cas, "data": data}
    if lo and hi:
        lo, hi = float(lo), float(hi)
        tids = ([key] if kind == "theater" else [t["id"] for t in load_theaters() if names & set(t.get("countries") or [])])
        out.update(pop_past(kind, key, names | ({title} if kind != "event" else set()), set(tids), lo, hi, pop_inside(key) if kind == "country" else None))
        out["overview"] = [{"label": "Events in the briefs", "value": len(out["events"])}, {"label": "Articles read", "value": len(out["articles"])},
                           {"label": "Incidents", "value": len(out["incidents"])}, {"label": "Forces counted by then", "value": len(out["forces"])},
                           {"label": "Troops counted", "value": sum(x["count"] or 0 for x in out["forces"] if x["kind"] == "troops")}]
        out["span"] = [lo, hi]
    else:
        out["overview"] += [{"label": "Troops counted", "value": sum(x["count"] or 0 for x in forces if x["kind"] == "troops")}]
    out["held"] = pop_held()
    out["adiz"] = adiz_pop(kind, key, names | ({title} if kind == "country" else set()), title)
    out["adiz_missing"] = [x for x in (adiz_world().get("not_found") or []) if kind == "country" and x["claimant"] in names | {title}]
    from piquet.balance import bal_pop  # imported when called: defined later
    out.update(bal_pop(kind, names, title, hi if lo and hi else None))
    if kind == "country" and not (lo and hi):
        try:
            from piquet.signals import adv_for  # imported when called: defined later
            a = (adv_for([d["name"]]) or [None])[0]
            if a:
                out["overview"].insert(0, {"label": "U.S. travel advisory", "value": f"Level {a['level']}: {a['label']}, updated {a['updated']}" + (f". {a['staff']}" if a["staff"] else "")})
        except Exception as e:
            log(f"pop-out: advisory left out ({e})")
        try:
            from piquet.signals import hum_lines  # imported when called: defined later
            out["overview"][1:1] = hum_lines(d["name"])
        except Exception as e:
            log(f"pop-out: displacement left out ({e})")
    out["signals"] = None
    if kind in ("theater", "command", "country") and not (lo and hi):
        from piquet.signals import sig_for  # imported when called: defined later
        try:
            out["signals"] = sig_for(kind, d["name"] if kind == "country" else key)
        except Exception as e:
            log(f"pop-out: signals left out ({e})")
    return out


# ---- filling the past
# A compared column set to a time Piquet holds little of can be filled, once the estimate is approved: DMDC's
# quarterly reports of U.S. personnel by country for then (official), GDELT's articles of each month then, the
# troop numbers and the dead and wounded their headlines give (news estimates, marked as such), and, with a token,
# UCDP's deaths for those months. Each figure keeps its source, address and date. It runs in the background and
# can be stopped; what it found shows in the columns at once.
PAST = {"run": False, "stop": False}
PAST_DMDC_MAX, PAST_MONTHS_MAX, PAST_DMDC_MB, PAST_UCDP_MB = 6, 12, 0.6, 1.5
PAST_TROOPS_RX = re.compile(r"(?<![\d,.])(\d{1,3}(?:,\d{3})+|\d{2,6})\s+(?:more\s+|additional\s+|extra\s+)?(U\.S\.|US|American|NATO|British|French|German|Russian|Ukrainian|Israeli|Chinese|North Korean)?\s*(?:troops|soldiers|service members|servicemembers)\b", re.I)
PAST_FORCE = {"u.s.": "United States", "us": "United States", "american": "United States", "nato": "NATO", "british": "United Kingdom", "french": "France",
              "german": "Germany", "russian": "Russia", "ukrainian": "Ukraine", "israeli": "Israel", "chinese": "China", "north korean": "North Korea"}


def past_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS dep_hist(id TEXT PRIMARY KEY, asof TEXT, src TEXT, data TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS past_figs(id TEXT PRIMARY KEY, place TEXT, ts REAL, figure TEXT, src TEXT, url TEXT, official INT, kind TEXT)")
    return c


def dep_hist_rows():
    """Past force counts the fill found, as deployment rows (DMDC's official ones, news estimates)."""
    try:
        return [json.loads(d) for (d,) in past_db().execute("SELECT data FROM dep_hist")]
    except Exception as e:
        log(f"past: {e}")
        return []


def dep_keep_official():
    """Each official count in deployment-counts.json kept in dep_hist too, by its date and source, so a past column
    still shows it after a newer count replaces it in the file. Undated counts are left out (a past column needs a
    date). Returns how many were kept."""
    from piquet.military import dep_official  # imported when called: defined later
    rows = [x for x in dep_official() if str(x.get("asof") or "")[:7]]
    try:
        with past_db() as c:
            c.executemany("INSERT OR REPLACE INTO dep_hist VALUES(?,?,?,?)",
                          [("off:" + hashlib.sha256("|".join(str(x.get(k) or "") for k in ("force", "where", "kind", "item", "basis", "src", "asof"))
                                                    .encode("utf-8")).hexdigest()[:20], str(x["asof"]), x["src"], json.dumps(x, ensure_ascii=False))
                           for x in rows])
    except Exception as e:
        log(f"past: {e}")
        return 0
    return len(rows)


def past_scope(kind, key):
    """(names to search, the countries or places figures are filed under, GW codes for UCDP) of a pop-out."""
    if kind == "country":
        names = {key, country_name(key) or key}
        places = set(names)
    elif kind == "theater":
        t = next((x for x in load_theaters() if x["id"] == key), None)
        if not t:
            raise LookupError("No such theater.")
        places = set(t.get("countries") or [])
        names = places | {t["name"]}
    elif kind == "command":
        c = command_view(key)
        if not c:
            raise LookupError("No such command.")
        places = set(c.get("countries") or [])
        names = set((c.get("names") or [])[:4]) | {c.get("short") or c["name"]}
    else:
        raise LookupError("Pick a country, theater or command to fill.")
    return sorted(n for n in names if n)[:12], places, {UCDP_GW[c] for c in places if c in UCDP_GW}


def past_dmdc_files(cached=False):
    """DMDC's quarterly reports [(file, date)], oldest first. cached: only the list kept from the last read (the
    estimate downloads nothing); None when there is none."""
    kept = kv_get("past_dmdc_list") or {}
    if cached:
        return [tuple(x) for x in kept["files"]] if kept.get("files") else None
    if kept.get("files") and time.time() - kept.get("at", 0) < 7 * 86400:
        return [tuple(x) for x in kept["files"]]
    _, t = fetch(DMDC_PAGE)
    out = {}
    for m in re.finditer(r'"fileName":\s*"(DMDC_Website_Location_Report_\d+\.xlsx)".{0,240}?"position":\s*(\d{8})', t):
        p_ = m.group(2)
        out[m.group(1)] = f"{p_[:4]}-{p_[4:6]}-{p_[6:]}"
    files = sorted(out.items(), key=lambda x: x[1])
    if files:
        kv_set("past_dmdc_list", {"at": time.time(), "files": files})
    return files


def past_months(lo, hi):
    a, z, out = datetime.fromtimestamp(lo, TZ), datetime.fromtimestamp(hi, TZ), []
    y, m = a.year, a.month
    while (y, m) <= (z.year, z.month) and len(out) < PAST_MONTHS_MAX:
        s_ = max(lo, datetime(y, m, 1, tzinfo=TZ).timestamp())
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        out.append((f"{y}-{m:02d}", s_, min(hi, datetime(ny, nm, 1, tzinfo=TZ).timestamp() - 1)))
        y, m = ny, nm
    return out


def past_plan(kind, key, lo, hi, files=None):
    """What a fill would fetch: the DMDC reports for then not yet kept, a GDELT search a month (two when the
    column is about forces), and UCDP's releases for those months when a token is set."""
    names, places, gw = past_scope(kind, key)
    # A report counts as kept only when counts were read from it, so one that read as nothing is fetched again.
    kept_days = {d for (d,) in past_db().execute("SELECT DISTINCT asof FROM dep_hist WHERE src='DMDC'")}
    kept = {f for f, d in (files or []) if d in kept_days}
    dmdc = []
    if files is not None:
        lo_day, hi_day = datetime.fromtimestamp(lo, TZ).strftime("%Y-%m-%d"), datetime.fromtimestamp(hi, TZ).strftime("%Y-%m-%d")
        inside = [f for f in files if lo_day <= f[1] <= hi_day]
        before = [f for f in files if f[1] < lo_day][-1:]
        dmdc = [f for f in (before + inside)[-PAST_DMDC_MAX:] if f[0] not in kept]
    months = past_months(lo, hi)
    ucdp = [mo for mo, _, _ in months] if free_key("ucdp") and gw else []
    return {"names": names, "places": sorted(places), "gw": sorted(gw), "dmdc": dmdc, "months": months, "ucdp": ucdp, "searches": len(months) * 2}


def past_estimate(kind, key, lo, hi):
    files = past_dmdc_files(cached=True)
    pl = past_plan(kind, key, lo, hi, files)
    lines = []
    if pl["dmdc"]:
        lines.append({"label": f"{len(pl['dmdc'])} DMDC report{'s' if len(pl['dmdc']) != 1 else ''} of U.S. personnel by country ({', '.join(d for _, d in pl['dmdc'])})",
                      "mb": round(len(pl["dmdc"]) * PAST_DMDC_MB * FRAMING, 2), "basis": "estimate"})
    elif files is None:
        q_ = min(PAST_DMDC_MAX, len(pl["months"]) // 3 + 1)   # a report a quarter, and the one before
        lines.append({"label": f"DMDC's list of reports, then up to {q_} of its quarterly reports for then", "mb": round((0.13 + q_ * PAST_DMDC_MB) * FRAMING, 2), "basis": "estimate"})
    lines.append({"label": f"{pl['searches']} GDELT searches, two for each of {len(pl['months'])} month{'s' if len(pl['months']) != 1 else ''}: articles, then troop numbers",
                  "mb": round(pl["searches"] * SEARCH_MB * FRAMING, 2), "basis": "estimate"})
    if pl["ucdp"]:
        lines.append({"label": f"{len(pl['ucdp'])} UCDP monthly release{'s' if len(pl['ucdp']) != 1 else ''} for its countries", "mb": round(len(pl["ucdp"]) * PAST_UCDP_MB * FRAMING, 2), "basis": "estimate"})
    return lines


def past_state():
    st = kv_get("past_scan") or {}
    if st.get("state") == "running" and not PAST["run"]:
        # Piquet closed while it ran: it does not carry on after a restart.
        st = dict(st, state="stopped", msg=st.get("msg") or "Stopped when Piquet closed.")
    return st


def past_figs_for(places, lo, hi):
    if not places:
        return []
    q = ",".join("?" * len(places))
    return [{"figure": f, "source": s_, "url": u, "official": bool(o), "kind": k, "ts": ts, "event": "", "headline": pl}
            for pl, ts, f, s_, u, o, k in past_db().execute(f"SELECT place, ts, figure, src, url, official, kind FROM past_figs WHERE place IN ({q}) AND ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT ?",
                                                           list(places) + [lo, hi, POP_MAX])]


def past_save_figs(rows):
    if rows:
        with past_db() as c:
            c.executemany("INSERT OR REPLACE INTO past_figs VALUES(?,?,?,?,?,?,?,?)",
                          [(hashlib.sha1(f"{r['place']}|{r['url']}|{r['figure']}".encode()).hexdigest()[:16], r["place"], r["ts"], r["figure"], r["src"], r["url"], int(r["official"]), r["kind"]) for r in rows])


def past_save_deps(rows, src):
    if rows:
        with past_db() as c:
            c.executemany("INSERT OR REPLACE INTO dep_hist VALUES(?,?,?,?)",
                          [(hashlib.sha1(f"{r['force']}|{r['where']}|{r['kind']}|{r.get('asof')}|{r.get('url')}".encode()).hexdigest()[:16], r.get("asof") or "", src, json.dumps(r)) for r in rows])


def past_headlines(items, names, places, scope_place):
    """From a month's GDELT headlines: the dead and wounded (as figures) and troop numbers (as force rows), news
    estimates each, kept with the outlet, address and day."""
    figs, deps = [], []
    for x in items:
        t, u = clean(x.get("title") or ""), x.get("url") or ""
        try:
            ts = datetime.strptime(x.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
        where = next((p_ for p_ in places if re.search(r"\b" + re.escape(p_) + r"\b", t, re.I)), scope_place)
        if not where:
            continue
        src = x.get("domain") or base_domain(host_of(u))
        for m in re.finditer(r"(?<![\d,.])(\d{1,3}(?:,\d{3})+|\d{1,5})\s+(?:people\s+|civilians\s+|soldiers\s+|troops\s+)?(killed|dead|died|injured|wounded|missing)\b", t, re.I):
            figs.append({"place": where, "ts": ts, "figure": f"{m.group(1)} {m.group(2).lower()}", "src": src, "url": u, "official": False, "kind": "news"})
        for m in PAST_TROOPS_RX.finditer(t):
            n_ = int(m.group(1).replace(",", ""))
            if n_ < 10 or n_ > 2_000_000:
                continue
            force = PAST_FORCE.get((m.group(2) or "").lower(), "") if m.group(2) else ""
            if not force:
                # The force named anywhere in the headline ("NATO deploys 500 soldiers"), the U.S. by its usual words.
                hit_ = re.search(r"\b(NATO|British|French|German|Russian|Ukrainian|Israeli|Chinese|North Korean)\b", t)
                force = PAST_FORCE.get(hit_.group(1).lower(), "") if hit_ else ""
                force = force or ("United States" if re.search(r"\b(U\.S\.|US|American|Pentagon)\b", t) else "")
            if not force or force == where:
                continue
            deps.append({"force": force, "country": force, "where": where, "kind": "troops", "count": n_, "what": t[:160], "src": src,
                         "official": False, "asof": datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d"), "url": u, "detail": "News estimate from a headline"})
    return figs, deps


def past_start(b):
    """Fill a compared column's time: in the background, with its estimate approved first."""
    from piquet.settings import budget_blocks  # imported when called: defined later
    if PAST["run"]:
        raise ValueError("A fill is already running.")
    if standby():
        raise ValueError("Piquet is on standby. Press Resume first.")
    if gdelt_cooling() > 0:
        raise ValueError(f"GDELT refused a search a little while ago. Try again in {math.ceil(gdelt_cooling() / 60)} min.")
    why = budget_blocks()
    if why:
        raise ValueError(why)
    kind, key = str(b.get("kind") or ""), str(b.get("key") or "")
    lo, hi = float(b.get("lo") or 0), float(b.get("hi") or 0)
    if not lo or not hi or lo > hi:
        raise ValueError("Pick a month, a year or dates first.")
    hi = min(hi, time.time())
    names, places, gw = past_scope(kind, key)
    st = {"state": "running", "kind": kind, "key": key, "lo": lo, "hi": hi, "at": time.time(), "done": 0, "total": 0, "found": 0, "msg": "", "steps": []}
    kv_set("past_scan", st)
    PAST.update(run=True, stop=False)

    def step(msg, found=0):
        st["done"] += 1
        st["found"] += found
        st["steps"] = (st["steps"] + [msg])[-12:]
        kv_set("past_scan", st)

    def go():
        _WHO.kind = "app"
        # Its own Stop and Piquet's Stop (standby) both end it at its next request or wait.
        STOP_CHECKS[threading.get_ident()] = lambda: "Stopped by you." if PAST["stop"] else "Stopped: Piquet went on standby." if standby() else ""
        try:
            try:
                files = past_dmdc_files()
            except PullStopped:
                raise
            except Exception as e:
                files = []
                st["steps"].append(f"DMDC's list could not be read: {str(e)[:80]}")
            pl = past_plan(kind, key, lo, hi, files)
            st["total"] = len(pl["dmdc"]) + pl["searches"] + len(pl["ucdp"])
            kv_set("past_scan", st)
            for fn, asof in pl["dmdc"]:
                if PAST["stop"]:
                    break
                _, raw, _ = fetch_bytes(DMDC_FILE.format(quote(fn)))
                rows = dmdc_read(raw, asof)
                past_save_deps(rows, "DMDC")
                step(f"DMDC, {asof}: {len(rows)} countries" if rows else f"DMDC, {asof}: nothing could be read", len(rows))
            # A headline naming none of the countries is filed under the pop-out's own name (a theater's, a command's).
            scope_place = key if kind == "country" else next((n_ for n_ in names if n_ not in places), "")
            for mo, a, z in pl["months"]:
                for troops in (False, True):
                    if PAST["stop"]:
                        break
                    why = budget_blocks()
                    if why:
                        raise RuntimeError(why)
                    # Wider spacing than the usual searches: a fill sends many wide-range searches in a row.
                    wait = _gdoc_last[0] + CFG.get("gdelt", {}).get("fill_gap_seconds", 20) - time.time()
                    if wait > 0:
                        pull_sleep(wait, "filling the past spaces its GDELT searches out")
                    # One try: at GDELT's first refusal the fill stops, rather than keep asking and be refused for longer.
                    items = gdoc_get(gdelt_range_url(names, ["troops", "soldiers"] if troops else [], [], a, z), tries=1)
                    if items is None:
                        raise RuntimeError(f"GDELT refused a search, so the fill stopped at {mo}. What it found is kept. Try again in {max(1, math.ceil(gdelt_cooling() / 60))} min."
                                           if gdelt_cooling() > 0 else f"GDELT's search failed at {mo}, so the fill stopped. What it found is kept.")
                    if not troops:
                        arts = [{"id": hashlib.sha1(x["url"].encode()).hexdigest()[:16], "url": x["url"], "source": x.get("domain") or "", "title": clean(x.get("title") or ""),
                                 "descr": "", "lede": "", "body": "", "section": "", "est": 1, "tier": 3, "fetched": time.time(),
                                 "published": datetime.strptime(x["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()}
                                for x in items if x.get("url") and x.get("title") and re.fullmatch(r"\d{8}T\d{6}Z", x.get("seendate") or "")]
                        with db() as c:
                            save_articles(c, arts)
                    figs, deps = past_headlines(items, names, places, scope_place)
                    past_save_figs(figs)
                    past_save_deps(deps, "news")
                    step(f"GDELT, {mo}{', troops' if troops else ''}: {len(items)} articles, {len(figs) + len(deps)} figures", len(figs) + len(deps))
            for mo in pl["ucdp"]:
                if PAST["stop"]:
                    break
                y, m = mo.split("-")
                try:
                    evs = ucdp_read(f"{int(y) % 100}.0.{int(m)}", set(pl["gw"]))
                except PullStopped:
                    raise
                except Exception as e:
                    step(f"UCDP, {mo}: {str(e)[:80]}")
                    continue
                by = Counter()
                for e in evs:
                    if e["date"].startswith(mo):
                        by[next((c for c, g in UCDP_GW.items() if g == e["gw"]), "")] += e["best"]
                rows = [{"place": c, "ts": datetime(int(y), int(m), 15, tzinfo=TZ).timestamp(), "figure": f"{n_:,} killed in {mo} (UCDP best estimate)", "src": "UCDP",
                         "url": "https://ucdp.uu.se/", "official": False, "kind": "ucdp"} for c, n_ in by.items() if c and n_]
                past_save_figs(rows)
                step(f"UCDP, {mo}: {sum(by.values()):,} deaths", len(rows))
            st["state"] = "stopped" if PAST["stop"] else "done"
        except PullStopped as e:
            st.update(state="stopped", msg=str(e)[:200])
        except Exception as e:
            st.update(state="failed", msg=str(e)[:200])
            record("pull", "pastscan", "fail", f"Filling the past failed: {e}")
        finally:
            STOP_CHECKS.pop(threading.get_ident(), None)
            st["at"] = time.time()
            kv_set("past_scan", st)
            PAST.update(run=False, stop=False)
            record("pull", "pastscan", "ok" if st["state"] == "done" else "info", f"Filled {kind} {key} for then: {st['found']} figures ({st['state']})")
    threading.Thread(target=go, daemon=True, name="past fill").start()
    return st


def past_stop():
    if not PAST["run"]:
        raise ValueError("Nothing is filling.")
    PAST["stop"] = True
    return past_state()


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']

