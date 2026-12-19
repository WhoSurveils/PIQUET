"""Check each hand-kept close encounter (encounters-history.json) against the page it links.

The page is read once (a site that refuses a script is read from its Wayback copy instead, never retried), and the
record passes when the page holds its year and most of what it names: each craft type's designation or name, the
place. Every craft must be named on the page, and a count above one must stand beside its craft there (or on a
second source the record lists under "also"); a count that does not is left out when the record is printed, and a
title that gives it holds the record until corrected. Each record is stamped with what was found:

    "check": {"ok": true, "on": "2026-12-05", "via": "<page read>", "found": [...], "missing": [...],
              "craft": [{"type": ..., "named": true, "counted": false, "why": ...}]}

Only records that pass are printed (encounters.ec_history_rows). Run by hand when records are added or changed:

    python3 tests/ec_validate.py            # unchecked or failed records only
    python3 tests/ec_validate.py --all      # every record again
    python3 tests/ec_validate.py --archive  # give each record its dated Wayback copy and check it against that copy
    python3 tests/ec_validate.py --day=2022-08-04   # one day's records again
    python3 tests/ec_validate.py --accept=2022-09-29   # a changed page reviewed: take its new text as the record's

A record with "archive" (a web.archive.org copy) and "archived" (its date) is read from that copy, and that copy is
the link it prints, with its date and age. Each check keeps a fingerprint of the sentences that held the record's
terms; when a later check finds them changed on the same page, the record is held until reviewed.
"""
import html, json, math, os, re, sys, time, urllib.parse, urllib.request
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(HERE, "facts", "encounters-history.json")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
NEVER = ("missileer.watch",)        # flagged by the ISP: never fetched
WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 12: "twelve"}
NOUN_ALT = {"helicopter": ["helikopter"], "fighter": ["jet", "warplane"], "ship": ["vessel"]}   # the same craft in a source's language or plainer words
STOP = {"PLA", "PLAN", "U.S.", "Navy", "Air", "Force", "ship", "ships", "aircraft", "fighter", "fighters", "bombers", "from", "the", "carrier",
        "destroyer", "cruiser", "frigate", "boats", "supply", "coast", "guard", "patrol", "speedboat", "aboard", "warship", "survey",
        "as", "AFP", "reported", "border", "State", "Oceanic", "Administration", "and", "vessel", "trawler", "nuclear", "submarine", "class"}


def get_page(u):
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.8",
                                             "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=40) as r:
        raw = r.read(3_000_000)
        ctype = r.headers.get("Content-Type", "")
    if raw[:2] == b"\x1f\x8b":            # an archive copy kept as the site sent it, compressed
        import gzip, zlib
        try:
            raw = gzip.decompress(raw)
        except (OSError, EOFError, zlib.error):
            raw = zlib.decompressobj(31).decompress(raw)
    if "pdf" in ctype or raw[:4] == b"%PDF":
        return pdf_text(raw)
    return raw.decode("utf-8", "replace")


def fetch(url):
    """(text, the url read): the page, else its Wayback copy when the site refuses or fails."""
    if any(d in url for d in NEVER):
        raise RuntimeError("domain never fetched")
    get = get_page
    try:
        return get(url), url
    except Exception as e:
        first = e
    api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="")
    try:
        with urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": UA}), timeout=40) as r:
            snap = (json.load(r).get("archived_snapshots") or {}).get("closest") or {}
    except Exception:
        snap = {}
    if not snap.get("url"):
        raise RuntimeError(f"page refused ({first}) and no Wayback copy")
    time.sleep(1)
    return get(archive_raw(snap["url"])), snap["url"]


def pdf_text(raw):
    import subprocess, tempfile
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(raw)
        f.flush()
        return subprocess.run(["pdftotext", "-q", f.name, "-"], capture_output=True, text=True, timeout=60).stdout


def plain(page):
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))


def craft_terms(c):
    """The designations and names one craft type gives (its count left out)."""
    out = []
    t = c["type"]
    for n in re.findall(r"\(([^)]+)\)", t):
        if not re.search(r"as AFP|from the carrier|aboard", n):
            out.append(re.sub(r"^(?:USS|USNS|HMS|HMAS|BRP)\s+", "", n.split(",")[0]).strip())
        else:
            m = re.search(r"carrier (\w+)", n)
            if m:
                out.append(m.group(1))
    base = re.sub(r"\([^)]*\)", "", t)
    for tok in re.findall(r"[A-Z][A-Za-z]*-\d+[A-Za-z]*|\b[A-Z]{2,}\d*\b|\b[A-Z][a-z]+(?:-class)?\b", base):
        if tok not in STOP and tok.split("-")[0] not in STOP:
            out.append(tok)
    return out


def craft_noun(c):
    """The plain word a craft without a designation goes by ("fighter", "ship"), singular."""
    base = re.sub(r"\([^)]*\)", "", c["type"]).strip().lower()
    w = (base.split() or [""])[-1]
    return re.sub(r"(?<=[a-z]{3})s$", "", w)


def terms(r):
    """What the page must hold: designations and names from each craft type, the place, counts above one."""
    out = []
    for c in r.get("craft") or []:
        out += craft_terms(c)
        if (c.get("n") or 0) > 1:
            out.append(str(c["n"]))
    pl = re.sub(r"^(?:the|off|southeast of|waters round|western|eastern|northern|southern)\s+", "", r.get("place") or "", flags=re.I)
    pl = re.sub(r"(?:'s ADIZ| Sea| Ocean| Shoal| Island| Islands)$", "", pl)
    if pl and pl.lower() not in ("japan's exclusive economic zone",):
        out += pl.split(" and ")
    # a record without craft is held to the designations and names its title gives
    if not r.get("craft"):
        out += [re.sub(r"(?<=\d)s$", "", t) for t in re.findall(r"\b[A-Z][A-Za-z]*-\d+[A-Za-z]*\b|\b[A-Z][a-z]+-class\b", r.get("title") or "")]
    seen, res = set(), []
    for x in out:
        if x and x.lower() not in seen:
            seen.add(x.lower())
            res.append(x)
    return res


def term_pat(term):
    # "J-11" also as "J11", "EP-3" as "EP3", "Su-27" as "SU-27"
    return r"(?<![A-Za-z0-9])" + re.escape(term).replace(r"\-", "[- ]?")


def count_pat(n):
    return rf"(?<![\d,.]){n}(?![\d,])" + (rf"|\b{WORDS[n]}\b" if n in WORDS else "")


def counted_near(text, words, n, before=120, after=60):
    """True when the count n stands close to one of the craft's own words: "two Russian Su-27 fighters", "8 F-15s",
    "F-15s, eight in all". A number elsewhere on the page (a menu, an archive's banner) is not this craft's count."""
    for w in words:
        for m in re.finditer(w, text, re.I):
            win = text[max(0, m.start() - before):m.end() + after]
            if re.search(count_pat(n), win, re.I):
                return True
    return False


def craft_check(texts, c):
    """One craft against the pages read [(text, url)]: is it named, and is its count (above one) stated beside it?
    {"type", "named", "counted", "count_url", "own_words"}. A count of one is a craft named singly. own_words (a craft
    with no designation only): the page calls it what the record does; when not, the record's word is Piquet's."""
    named_terms = craft_terms(c)
    noun = craft_noun(c)
    pats = [term_pat(t) for t in named_terms] or [rf"\b(?:{'|'.join(re.escape(w) for w in [noun] + NOUN_ALT.get(noun, []))})"]
    n = c.get("n") or 0
    out = {"type": c["type"], "named": False, "counted": n <= 1}
    for text, url in texts:
        if not out["named"] and any(re.search(p, text, re.I) for p in pats):
            out["named"] = True
        if n > 1 and not out["counted"] and counted_near(text, pats, n):
            out["counted"], out["count_url"] = True, url
    if not named_terms:
        # a craft with no designation goes by Piquet's plain word unless the page uses the record's own words for it
        words = re.sub(r"(?<=[a-z]{3})s$", "", re.sub(r"\s*\([^)]*\)", "", c["type"]).strip())
        words_rx = re.escape(words).replace(r"\ ", r"\s+") + "s?"     # "naval ships" or "naval ship"
        out["own_words"] = any(re.search(rf"(?<![A-Za-z]){words_rx}(?![a-z])", t, re.I) for t, _ in texts[:1])
    return out


def holds(text, term):
    if re.fullmatch(r"\d+", term):
        n = int(term)
        return bool(re.search(rf"\b{term}\b", text)) or (n in WORDS and re.search(rf"\b{WORDS[n]}\b", text, re.I))
    return bool(re.search(term_pat(term), text, re.I))


def title_counts(r, uncounted):
    """Counts the record's title gives for craft whose count its page does not state."""
    t = r.get("title") or ""
    return [c["type"] for c in uncounted if re.search(count_pat(c["n"]), t, re.I)]


WB = re.compile(r"^https?://web\.archive\.org/web/(\d{8,14})(?:id_)?/(.+)$")


def archive_raw(url):
    """A Wayback copy's address without the archive's own banner: the page as it was captured."""
    m = WB.match(url)
    return f"https://web.archive.org/web/{m.group(1)}id_/{m.group(2)}" if m else url


def archived_on(url):
    m = WB.match(url or "")
    return f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:8]}" if m else ""


def find_archive(r):
    """The Wayback copy nearest after the record's day, captured with a 200: (url, date) or None."""
    q = urllib.parse.urlencode({"url": r["url"], "output": "json", "filter": "statuscode:200", "from": r["day"].replace("-", ""), "limit": "1"})
    with urllib.request.urlopen(urllib.request.Request("https://web.archive.org/cdx/search/cdx?" + q, headers={"User-Agent": UA}), timeout=40) as f:
        rows = json.load(f)
    if len(rows) < 2:
        return None
    ts = rows[1][1]
    return f"https://web.archive.org/web/{ts}/{rows[1][2]}", archived_on(f"https://web.archive.org/web/{ts}/x")


def body_hash(text, found):
    """A fingerprint of what the page says about the record: the sentences holding the terms it was found to hold.
    A menu or an advert that changes leaves it alone; an article that changes does not."""
    import hashlib
    sents = sorted({x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if any(holds(x, t) for t in found)})
    return hashlib.sha256("\n".join(sents).encode()).hexdigest()[:16]


def check(r):
    if r.get("archive"):
        # the dated copy the record cites: what was read stays what anyone following the link reads
        page, via = get_page(archive_raw(r["archive"])), r["archive"]
    else:
        page, via = fetch(r["url"])
    text = plain(page)
    texts = [(text, r["url"])]
    for a in r.get("also") or []:              # a second source the record lists, for what its first page leaves out
        try:
            texts.append((plain(fetch(a["url"])[0]), a["url"]))
        except Exception:
            pass
        time.sleep(1)
    yr = r["day"][:4]
    want = terms(r)
    found = [t for t in want if holds(text, t)]
    missing = [t for t in want if t not in found]
    year_ok = yr in text or yr in r["url"] or yr in via
    need = max(1, math.ceil(.6 * len(want))) if want else 0
    craft = [craft_check(texts, c) for c in r.get("craft") or []]
    unnamed = [c["type"] for c in craft if not c["named"]]
    uncounted = [c for c, k in zip(r.get("craft") or [], craft) if not k["counted"]]
    for c, k in zip(r.get("craft") or [], craft):
        if not k["counted"]:
            k["why"] = "its page does not give this count beside the craft, so the count is not printed"
    in_title = title_counts(r, uncounted)
    early = r.get("archive") and archived_on(r["archive"]) < r["day"]
    ok = year_ok and len(found) >= need and len(text) > 400 and not unnamed and not in_title and not early
    out = {"ok": bool(ok), "on": date.today().isoformat(), "via": via, "year": year_ok, "found": found, "missing": missing, "craft": craft,
           "hash": body_hash(text, found)}
    if early:
        out["early"] = True                 # a copy captured before the event cannot hold it
    prev = r.get("check") or {}
    if ok and prev.get("hash") and prev["hash"] != out["hash"] and prev.get("via") == via and r["day"] not in ACCEPT:
        # the page now says something else about the record than when it was last checked: held until reviewed
        out.update(ok=False, changed=prev["hash"], changed_since=prev.get("on"))
    if unnamed:
        out["unnamed"] = unnamed            # a craft its page does not name: the record is held until it says what the page says
    if in_title:
        out["title_counts"] = in_title      # the title gives a count its page does not: held until the title is corrected
    return out


ACCEPT = set()


def main():
    every = "--all" in sys.argv
    ACCEPT.update(a.split("=", 1)[1] for a in sys.argv if a.startswith("--accept="))
    archive = "--archive" in sys.argv
    days = {a.split("=", 1)[1] for a in sys.argv if a.startswith("--day=")}
    with open(PATH, encoding="utf-8") as f:
        doc = json.load(f)
    bad = 0
    for r in doc["records"]:
        if archive and not r.get("archive"):
            try:
                got = find_archive(r)
            except Exception as e:
                got = None
                print("NOARC", r["day"], str(e)[:80])
            if got:
                r["archive"], r["archived"] = got
            time.sleep(3)
        if days and r["day"] not in days:
            continue
        if not every and not days and (r.get("check") or {}).get("ok") and r["day"] not in ACCEPT and not (archive and r.get("archive") != (r.get("check") or {}).get("via")):
            continue
        try:
            r["check"] = check(r)
        except Exception as e:
            prev = r.get("check") or {}
            if prev.get("ok") and re.search(r"429|timed out|temporar", str(e)):
                # a refusal for now (too many requests, a timeout) leaves the last check standing; run again later
                print("KEEP", r["day"], r["side_a"], "|", r["side_b"], "|", str(e)[:80])
                time.sleep(5)
                continue
            r["check"] = {"ok": False, "on": date.today().isoformat(), "error": str(e)[:200]}
        c = r["check"]
        bad += not c["ok"]
        un = [k["type"] for k in c.get("craft") or [] if not k["counted"]]
        print(("OK  " if c["ok"] else "FAIL"), r["day"], r["side_a"], "|", r["side_b"], "|", c.get("error") or
              f"found {c['found']} missing {c['missing']} year {c['year']}" + (f" unnamed {c['unnamed']}" if c.get("unnamed") else "") +
              (f" uncounted {un}" if un else "") + (f" title counts {c['title_counts']}" if c.get("title_counts") else "") +
              (f" CHANGED since {c['changed_since']} (review, then --accept={r['day']})" if c.get("changed") else "") +
              (" copy older than the event" if c.get("early") else ""))
        time.sleep(4 if archive else 1.2)        # the archive answers a steady pace, refuses a quick one
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{bad} failing")


if __name__ == "__main__":
    main()
