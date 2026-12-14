"""PIQB runner without AI: reads only the PDF (and its attached issue.json, the
machine-readable copy), never Piquet's database, and scores it with PIQB 2.0.0's own scorer (piqb.score).

Rows, by domain:
- fact / number: every claim the issue prints with its source (issue.json "claims"). External: the cited page is
  read (or its kept snapshot, read-only) and the claim checked without AI (piquet.prosetrace.entail): an exact match
  (the value and unit, a spelled-out count, one craft named singly) on a page read in full is VERIFIED (D1); any other
  match is QUALIFIED until the local LLM or an editor confirms it (D2); negated or a conflicting number FALSE, a unit mismatch QUALIFIED, anything else UNSUPPORTED. No source
  link is UNSUPPORTED. Not read at all (offline) is UNTESTED. Each external claim gets its source row too.
- map: each map of each page, VERIFIED when its checks are clean, else FALSE for the defect found.
- editorial / production: each page, VERIFIED when the lint and preflight find nothing on it, else one
  row per defect (FALSE).
- time: each claim that carries its times (prosemr.mr_claim_times: published, the day its page was drawn; occurred, a
  date the claim prints; a date ahead is scheduled, not put in order), VERIFIED when they are in order (occurred <= published <= built), FALSE
  when not; a page that prints figures as of a date with none kept is UNTESTED.
- number: every number printed with no claim behind it is a major UNSUPPORTED row. Piquet's own counts and sums
  (source "Piquet ...") are minor QUALIFIED rows: reproducible from its records, but no source can verify them.
An optional plugin (piqb.llm) may be asked about a claim the deterministic check left UNSUPPORTED; its yes still
needs the retrieved passage and only lifts the claim to QUALIFIED (a person checks it), never VERIFIED.
"""
import hashlib, json, os, re, time
from piqb.score import score, apply_result, make_row, normurl, DOMAINS, SPEC  # noqa: F401
from piquet.prosemr import pdf_attachment
from piquet.prosetrace import entail, snap_key, quantities
from piquet.prosepre import pdf_page_count
from piqb.measures import measures, report_lines as measure_lines
from piqb.pdftext import pdf_pages, page_words, page_lines, in_line  # noqa: E402  (standard library only: the same on every device)

MAP_CHECKS = {"point-outside-frame", "extent-misses-point", "label-collision", "label-over-marker", "place-mismatch",
              "disputed-without-note", "legend-missing", "map-without-features"}
CRITICAL_MAP = {"disputed-without-note"}            # sovereignty misrepresented: critical in PIQB's terms
PRODUCTION = {"text-outside-page", "clipped-title", "tiny-type", "low-contrast", "text-overlap", "broken-link", "blank-page",
              "contents-ref-out-of-range", "contents-ref-backwards", "pdf-page-count"}


def read_issue(pdf):
    """The machine-readable issue attached inside the PDF, or None."""
    raw = pdf_attachment(pdf, "issue.json")
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


# a comments box's or a player's own plea for scripts, under an article read in full: not a bot check
SHELL_ASIDE = re.compile(r"(?i)(?:please )?enable javascript to (?:view|see|load|watch|play)\b[^.]{0,80}")
SHELL_RX = re.compile(r"verify that you(?:'|’)?re not a robot|enable javascript|javascript is (?:disabled|required)|just a moment\.\.\.|"
                      r"access denied|attention required|are you a robot|checking your browser", re.I)


def is_shell(text):
    """Whether a page read is not the page: a bot check or a script-only app's empty frame (a line or two). A claim
    checked on one would read as unsupported by a page that was never seen, so it stays unread instead."""
    from piquet.prosetrace import strip_boilerplate
    t = strip_boilerplate(str(text or "")).strip()
    if t.count("\ufffd") > .02 * max(1, len(t)):
        return True                              # bytes read as text (a compressed body): not the page
    # a frame of menu words, with no sentence in it ("Document Viewer home United Nations English Français")
    # a Japanese or Chinese release ends its sentences in 。 (a ministry's one-page notice is the whole notice)
    return (len(t) < 200 and not re.search(r"\w+(?:[\s,]+\S+){4,}[.!?](?:\s|$)", t) and not re.search(r"\S{12,}[。！？]", t.replace(" ", ""))) \
        or bool(SHELL_RX.search(SHELL_ASIDE.sub(" ", str(text or ""))[:2000]))


def is_teaser(text):
    """A read of a few lines (under 400 characters once boilerplate is dropped): what a paywalled article shows a
    script. What it holds counts; what it lacks says nothing about the article."""
    from piquet.prosetrace import strip_boilerplate
    return len(strip_boilerplate(str(text or "")).strip()) < 400


def snap_text(snap_dir, url):
    """A kept snapshot's text (piquet.prosetrace's store), read-only, or None."""
    import gzip
    if not snap_dir:
        return None
    p = os.path.join(snap_dir, snap_key(url) + ".json.gz")
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            rec = json.load(f)
        if rec.get("via") == "none" or not rec.get("text") or is_shell(rec["text"]):
            return None
        t = Read(rec["text"])
        t.archived = rec.get("archived") or ""
        return t
    except (OSError, ValueError):
        return None


def snap_keep(snap_dir, url, text):
    """Keep the page text PIQB read as a snapshot, so the next assessment reads the same text (and an editor's
    verification made on it still holds). Never raises."""
    import gzip
    if not snap_dir or not text:
        return
    try:
        os.makedirs(snap_dir, exist_ok=True)
        p = os.path.join(snap_dir, snap_key(url) + ".json.gz")
        rec = {"url": url, "final": url, "retrieved": time.time(), "sha256": hashlib.sha256(str(text).encode()).hexdigest(),
               "text": str(text)[:400000], "via": "archive" if getattr(text, "archived", "") else "live",
               "archived": getattr(text, "archived", ""), "error": "", "kept_by": "piqb"}
        with gzip.open(p + ".tmp", "wt", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)
    except (OSError, ValueError):
        pass


# Sites whose pages a script may not read, though an issue may cite them (checked 2026-11-22): the UN's document
# system allows links only by its robots file, its Digital Library's terms forbid automated downloads, and un.org
# answers scripts with 403. A claim citing one stays UNTESTED, with the reason kept for the editor.
LINK_ONLY = {"docs.un.org": "its robots file allows links only", "documents.un.org": "its robots file allows links only",
             "digitallibrary.un.org": "its terms forbid automated downloads", "un.org": "it refuses scripted reads (403)",
             "main.un.org": "it refuses scripted reads (403)"}
HOST_GAP = 1.0                     # least seconds between two reads of one site
_HOST_LAST = {}


def _host(url):
    from urllib.parse import urlparse
    h = (urlparse(str(url or "")).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


# Sites whose terms keep Piquet to their feed (Sightline Media's): PIQB may check a claim against the Internet Archive's
# copy of a page, as for a site that refuses scripts, and never asks the site itself (user, 2026-12-06).
ARCHIVE_ONLY = ("militarytimes.com", "defensenews.com")


def fetch_refused(url, archive=False):
    """Why a source page may not be read by script, or "": a LINK_ONLY site (unless archive: its Internet Archive copy
    may be read instead, as Piquet does for a site that refuses scripts), or one Piquet itself never reads by any
    route (its terms allow search headlines or the feed only, the user's ISP flagged it, or a malware blocklist names it)."""
    from urllib.parse import urlparse
    h = _host(url)
    if h in LINK_ONLY and not archive:
        return f"{h}: {LINK_ONLY[h]}"
    if any(h == d or h.endswith("." + d) for d in ARCHIVE_ONLY):
        return "" if archive else f"{h}: its terms keep Piquet to its feed (its archive copy may be read)"
    try:
        from piquet import core
    except Exception:
        return ""
    if core.no_fetch(h):
        return f"{h}: read from search headlines only (its terms)"
    if core.no_fetch(h, urlparse(str(url)).path):
        return f"{h}: read from its feed only (its terms)"
    if core.ip_flagged(h):
        return f"{h}: {core.dns_flagged(h, lookup=False) or 'flagged by your ISP'}, never read"
    return ""


class Read(str):
    """A source page's text, with where it was read from: "" for the live page, else the archive copy's date."""
    archived = ""


def _get(url, timeout=20):
    """(content type, body) of a plain read, a second apart per site, or (None, None)."""
    from urllib.request import Request, urlopen
    h = _host(url)
    wait = _HOST_LAST.get(h, 0) + HOST_GAP - time.time()
    if wait > 0:
        time.sleep(wait)
    _HOST_LAST[h] = time.time()
    try:
        req = Request(url, headers={"User-Agent": "piqb/2.0 (PROSE issue check)"})
        with urlopen(req, timeout=timeout) as r:
            ct = r.headers.get("Content-Type") or ""
            if "pdf" in ct.lower() or url.lower().split("?")[0].endswith(".pdf") and not any(k in ct for k in ("html", "text", "json")):
                return ct, pdf_text(r.read(PDF_MAX))         # a report as a PDF: its text, read with PIQB's own reader
            if not any(k in ct for k in ("html", "text", "json")):
                return ct, None
            raw = r.read(3_000_000)
            if (r.headers.get("Content-Encoding") or "").lower() in ("br", "zstd"):
                return ct, None                      # a body kept compressed in a form not read here (the archive's replay unpacks it)
            # A body sent compressed (an archive copy keeps the site's gzip) is unpacked before it is read as text.
            if raw[:2] == b"\x1f\x8b" or "gzip" in (r.headers.get("Content-Encoding") or ""):
                import gzip
                try:
                    raw = gzip.decompress(raw)
                except (OSError, EOFError):
                    return ct, None
            return ct, raw.decode("utf-8", "replace")
    except Exception:
        return None, None


LONG_SOURCE = 60_000                # characters: a source this long is a report, where a nearby number is no contradiction
PDF_MAX = 40_000_000                # bytes of a source PDF read at most (an annual report runs to 5-20 MB)


def pdf_text(raw):
    """A source PDF's text, page after page, or None when PIQB's reader cannot open it (said as not read, never as empty).
    Returned already as text, so page_text leaves it as it is."""
    from piqb.pdftext import pdf_pages, PdfUnread
    if not raw or not raw.startswith(b"%PDF"):
        return None
    try:
        pages = pdf_pages(raw)
    except (PdfUnread, ValueError, IndexError, KeyError):
        return None
    t = "\n".join(" ".join(r["t"] for r in p) for p in pages)
    return t if t.strip() else None


def page_text(t):
    import html as H
    # An article a page draws by script after it loads is in its structured data (articleBody): read as the page's text.
    body = []
    for m in re.finditer(r'"articleBody"\s*:\s*("(?:[^"\\]|\\.)*")', t or ""):
        try:
            b = json.loads(m.group(1))
        except ValueError:
            continue
        if len(b) > 200 and b not in body:
            body.append(b)
    t = re.sub(r"(?is)<(script|style|nav|footer|header)\b.*?</\1>", " ", t or "")
    out = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t))).strip()
    for b in body:
        b = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", b))).strip()
        if b[:120] not in out:
            out += " " + b
    return out


def archive_copy(url, timeout=20):
    """(text, YYYY-MM-DD) of the Internet Archive's newest copy of a page, or (None, None). The copy is read as
    archived (id_), without the archive's own toolbar."""
    from urllib.parse import quote
    _, raw = _get("https://archive.org/wayback/available?url=" + quote(url, safe=""), timeout)
    try:
        c = (json.loads(raw or "{}").get("archived_snapshots") or {}).get("closest") or {}
    except ValueError:
        return None, None
    ts = str(c.get("timestamp") or "") if str(c.get("status")) == "200" else ""
    if len(ts) < 8:
        # The availability answer often misses copies the archive holds: its index is asked for the newest good one.
        _, raw = _get("https://web.archive.org/cdx/search/cdx?output=json&limit=-1&filter=statuscode:200&fl=timestamp&url=" + quote(url, safe=""), timeout)
        try:
            rows = json.loads(raw or "[]")
            ts = str(rows[-1][0]) if len(rows) > 1 else ""
        except (ValueError, IndexError, TypeError):
            ts = ""
    if len(ts) < 8:
        return None, None
    ct, body = _get(f"https://web.archive.org/web/{ts}id_/{url}", timeout)
    if body is None and ct is not None:
        # kept compressed as the site sent it (zstd, brotli): the archive's replay serves it unpacked
        ct, body = _get(f"https://web.archive.org/web/{ts}/{url}", timeout)
    if not body or "json" in (ct or ""):
        return None, None
    return (body if "pdf" in (ct or "").lower() else page_text(body)), f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"


_UN_DOC = re.compile(r"^https?://docs\.un\.org/(?:([a-z]{2})/)?(.+?)/?$", re.I)


def un_symbol_url(url):
    """The UN document API address a docs.un.org link stands for (docs.un.org only shows a viewer that loads it), or "".
    docs.un.org/en/A/RES/68/262 -> documents.un.org/api/symbol/access?s=A/RES/68/262&l=en&t=pdf."""
    m = _UN_DOC.match(str(url or ""))
    if not m:
        return ""
    from urllib.parse import unquote
    return f"https://documents.un.org/api/symbol/access?s={unquote(m.group(2))}&l={(m.group(1) or 'en').lower()}&t=pdf"


def un_archive_copy(url, timeout=30):
    """(text, YYYY-MM-DD) of a docs.un.org document from the Internet Archive: the archive keeps the UN document API's
    redirect, which it follows to its own copy of the PDF. Neither UN site is asked. (None, None) when no copy."""
    from urllib.parse import quote
    from urllib.request import Request, urlopen
    api = un_symbol_url(url)
    if not api:
        return None, None
    _, raw = _get("https://web.archive.org/cdx/search/cdx?url=" + quote(api, safe="") + "&output=json&limit=-5&filter=statuscode:(200|301|302)", timeout)
    try:
        snaps = [r for r in json.loads(raw or "[]")[1:] if len(r) > 1]
    except ValueError:
        return None, None
    for snap in reversed(snaps):
        ts, orig = snap[1], snap[2]
        try:
            req = Request(f"https://web.archive.org/web/{ts}id_/{orig}", headers={"User-Agent": "piqb/2.0 (PROSE issue check)"})
            with urlopen(req, timeout=timeout) as r:
                if "/error" in r.geturl() or "pdf" not in (r.headers.get("Content-Type") or "").lower():
                    continue                        # the API answered an error then: an older copy may hold the PDF
                t = pdf_text(r.read(PDF_MAX))
        except Exception:
            continue
        if t:
            m = re.search(r"/web/(\d{8})", r.geturl())
            day = m.group(1) if m else ts[:8]
            return t, f"{day[:4]}-{day[4:6]}-{day[6:8]}"
    return None, None


def default_fetch(url, timeout=20):
    """The page's text by a plain read (robots and paywalls respected by not trying harder), or None. A site Piquet
    may not read (fetch_refused) is never asked; a page that cannot be read live, or a LINK_ONLY site's, is read from
    the Internet Archive's newest copy, and the text carries that copy's date (Read.archived)."""
    if fetch_refused(url, archive=True):
        return None
    m = re.match(r"^https?://web\.archive\.org/web/(\d{8,14})(?:[a-z]{2}_)?/(.+)$", url or "")
    if m:
        # a link to an archived copy: read as archived (id_), without the archive's viewer, and dated as the copy
        ct, body = _get(f"https://web.archive.org/web/{m.group(1)}id_/{m.group(2)}", timeout)
        if body and "json" not in (ct or ""):
            t = Read(body if "pdf" in (ct or "").lower() else page_text(body))
            t.archived = f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:8]}"
            return t
        return None
    live = None
    if not fetch_refused(url):
        ct, body = _get(url, timeout)
        if body and "json" not in (ct or ""):
            t = page_text(body)
            if not is_shell(t):
                live = Read(t)
                if not is_teaser(t):
                    return live
    # Not readable live, a LINK_ONLY site, or only a teaser (a paywall's few lines): the archive's newest copy, when it
    # holds more than the teaser did. A docs.un.org link is a viewer: its document is the archived PDF behind it.
    t, day = un_archive_copy(url) if un_symbol_url(url) else (None, None)
    if not t:
        t, day = archive_copy(url, timeout)
    if not t or is_shell(t) or (live is not None and (is_teaser(t) or len(t) <= len(live))):
        return live
    r = Read(t)
    r.archived = day
    return r


def archived_note(text):
    """", read from the Internet Archive's copy of <date> (<n> days old)" for an archived read, else ""."""
    day = getattr(text, "archived", "")
    if not day:
        return ""
    try:
        age = (time.time() - time.mktime(time.strptime(day, "%Y-%m-%d"))) // 86400
        return f", read from the Internet Archive's copy of {day} ({int(age)} days old)"
    except ValueError:
        return f", read from the Internet Archive's copy of {day}"


SLUG_SMALL = {"to", "of", "a", "an", "the", "in", "on", "at", "for", "and", "as", "by", "with", "from"}


def slug_exact(value, url):
    """Whether a headline's words are its link's own address, word for word in order, the small words an address drops
    (to, of, the...) aside: "US aircraft mistakenly targeted F-16, forcing pilot to eject near Strait of Hormuz, officials
    say" at .../us-aircraft-mistakenly-targeted-f-16-forcing-pilot-eject-near-strait-hormuz-officials-say."""
    from urllib.parse import urlsplit
    vw = re.findall(r"[a-z0-9]+", str(value or "").lower().replace("’", "").replace("'", ""))
    if len(vw) < 6:
        return False
    segs = [x for x in urlsplit(str(url or "")).path.lower().split("/") if x]
    slug = max(segs, key=len, default="")
    sw = re.findall(r"[a-z0-9]+", slug)
    if len(sw) < 6:
        return False
    strip = lambda ws: [w for w in ws if w not in SLUG_SMALL]
    return strip(vw) == strip(sw)


D1_ARCHIVE_DAYS = 60     # an archived copy of a figure with no date of its own counts when no older than this


def d1_exact(det, text, c):
    """D1: an exact match (entail's "exact": the value and unit, a spelled-out count, a single named craft) on a page read
    in full stands as VERIFIED without an editor. Not on a teaser, and not on an archived copy older than the figure:
    one taken before the date the figure prints, or, for a figure with no date of its own, more than D1_ARCHIVE_DAYS old."""
    # a short PDF (a ministry's one-page release) is the whole document, not a paywall's teaser
    pdf = str(c.get("url") or "").lower().split("?")[0].endswith(".pdf")
    if not det.get("exact") or (is_teaser(text) and not pdf):
        return False
    day = getattr(text, "archived", "")
    if not day:
        return True
    occ = str(((c.get("times") or {}).get("occurred")) or "")
    if len(occ) >= 4:
        # a figure dated to its day, month or year: the copy taken on or after it (a 2015 resolution read in a 2025 copy)
        return day[:len(occ[:10])] >= occ[:10]
    try:
        return (time.time() - time.mktime(time.strptime(day, "%Y-%m-%d"))) / 86400 <= D1_ARCHIVE_DAYS
    except ValueError:
        return False


# Feeds Piquet imports and reads directly (2026-11-27: "the map imports can just have a citation back to the plugin,
# like IODA and S2, and that by itself will make it credible"). A figure cited to one is Piquet's reading of that feed's own
# record: the citation is its source, so it is not searched for in the feed's landing page, which never prints it.
FEEDS = (("dwp.dmdc.osd.mil", "DMDC personnel reports"), ("armstransfers.sipri.org", "SIPRI Arms Transfers Database"),
         ("sipri.org/databases/milex", "SIPRI Military Expenditure Database"), ("ioda.inetintel.cc.gatech.edu", "IODA (Georgia Tech)"),
         ("research.un.org/en/docs/sc/quick/meetings", "UN Security Council meetings (Dag Hammarskjöld Library)"),
         ("understandingwar.org", "ISW assessments and map layers"), ("ifw-kiel.de", "Kiel Institute Ukraine Support Tracker"),
         ("acleddata.com", "ACLED"), ("ucdp.uu.se", "UCDP"), ("s2underground", "S2 Underground (GhostMaps)"),
         ("peacekeeping.un.org/en/troop-and-police-contributors", "UN Peacekeeping uniformed personnel (open data)"),
         ("api.psdata.un.org", "UN Peacekeeping uniformed personnel (open data)"))


# Feeds whose printed value is the record's figure followed by Piquet's own notes after a semicolon.
RECORD_LEAD_FEEDS = ("SIPRI Arms Transfers Database",)


def feed_of(url):
    """The imported feed a link names, or ""."""
    u = re.sub(r"^https?://(www\.)?", "", str(url or "").lower())
    return next((name for key, name in FEEDS if u.startswith(key) or ("/" not in key and key in u.split("/")[0])), "")


VERDICT = {"entailed": "VERIFIED", "negated": "FALSE", "conflict": "FALSE", "unit-mismatch": "QUALIFIED", "not-found": "UNSUPPORTED"}


CARRY_DAYS = 90                    # Q7: an editor's decision carried from an earlier issue lapses after this many days
_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")


def _built_ts(issue):
    import datetime as _dt
    try:
        return _dt.datetime.fromisoformat(str(issue.get("built_utc") or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


OWN_DOMAIN = "own"     # Piquet's own wording: listed in the report, outside the weighted domains
SENT_REACH = 80        # the furthest a sentence is read either side of its number
BASE_YEAR_RX = re.compile(r"\b(?:from|since|than(?: in)?|compared (?:with|to)(?: in)?|versus|vs\.?|up from|down from)\s+"
                          r"(?:the end of |early |late |mid-?|in )?(?:19[5-9]\d|20[0-4]\d)\b", re.I)
PLAN_FIG_RX = re.compile(r"\b(?:target|planned|plans?|not yet present)\b", re.I)
SYMBOL_RX = re.compile(r"\b[A-Z]{1,6}(?:/[A-Za-z0-9.]+){2,}")


def symbol_exact(value, url, text):
    """Whether a citation names a document by its symbol (S/96/Rev.7), read at that symbol's own address, and the
    document read there prints the symbol: the document is the one cited."""
    from urllib.parse import unquote
    syms = SYMBOL_RX.findall(str(value or ""))
    if not syms or quantities(re.sub(SYMBOL_RX, " ", str(value or ""))):
        return False
    path = unquote(str(url or "")).split("?")[0].rstrip("/")
    flat = re.sub(r"\s+", "", str(text or ""))
    return any(path.endswith("/" + s_) and s_ in flat for s_ in syms)


def other_year(span, c):
    """Q6: the year the source's own sentence gives the matched value, when it is none the claim allows (its occurred
    year, else the published year or the one before, and any year the figure or value names); "" when it fits."""
    val = str(c.get("value") or "")
    # a number inside a document's symbol (S/96/Rev.7, A/RES/77/1) names the document, not a figure to date
    nums = [m.group() for m in re.finditer(r"\d[\d,.]*", val) if "/" not in val[max(0, m.start() - 1):m.end() + 1]]
    lead = next((x for x in nums if not _YEAR.fullmatch(x)), "")
    # A count of one digit ("Su-27: 1") stands everywhere on a page: no sentence of its own to date it by.
    if len(re.sub(r"\D", "", lead)) < 2:
        return ""
    # The number as a whole number (never the "1" inside "2014"), at the match: entail's span puts it about 100 in.
    hits = [m.start() for m in re.finditer(rf"(?<![\d,.]){re.escape(lead)}(?![\d]|[,.]\d)", span)]
    if not hits:
        return ""
    k = min(hits, key=lambda i: abs(i - 100))
    # Its own sentence, and no further than a sentence runs: a page's menus and links have no full stops to end them.
    lo = max(span.rfind(". ", 0, k), span.rfind("\n", 0, k), k - SENT_REACH) + 1
    ends = [x for x in (span.find(". ", k), span.find("\n", k)) if x >= 0]
    hi = min(ends + [len(span), k + len(lead) + SENT_REACH])
    sent = span[lo:hi].replace(lead, " ")
    # the year a figure is set against ("up by about 10,000 from 2021", "than in 2019") is its baseline, not its time
    sent = BASE_YEAR_RX.sub(" ", sent)
    years = set(_YEAR.findall(sent))
    if not years:
        return ""
    t = c.get("times") or {}
    occ, pub = str(t.get("occurred") or "")[:4], str(t.get("published") or "")[:4]
    allowed = set(_YEAR.findall(str(c.get("figure") or "") + " " + val))
    if occ.isdigit():
        allowed.add(occ)
    elif pub.isdigit():
        allowed |= {pub, str(int(pub) - 1)}
    else:
        return ""
    if PLAN_FIG_RX.search(str(c.get("figure") or "") + " " + val):
        # a plan or target is dated by the year it is due: a year after the figure's own fits it
        base = max(int(y) for y in allowed if y.isdigit())
        allowed |= {y for y in years if int(y) >= base}
    return "" if years & allowed else sorted(years)[-1]


class _Live(list):
    """A row list that hands each row to progress as it is added, so a run can be watched check by check."""
    def __init__(self, progress):
        super().__init__()
        self.progress = progress

    def append(self, r):
        super().append(r)
        if self.progress:
            try:
                self.progress([r])
            except Exception:
                pass


def claim_rows(issue, fetch=None, snap_dir=None, plugin=None, keep=False, progress=None):
    """Rows for the issue's claims, with their source rows. fetch=None and no snapshot: UNTESTED (not read)."""
    rows, n = _Live(progress), 0
    read = {}                      # each source page is read once, however many claims cite it
    # Editors' sourced verifications the issue carries (dispositions "verified", printed into issue.json).
    # A verification carried from an earlier issue names the page text it was made on (snap): it counts only on that text.
    built = _built_ts(issue)
    vers = {v.get("claim_id"): v for v in issue.get("verifications") or [] if v.get("claim_id") and v.get("source")
            and not (v.get("carried") and built and v.get("at") and built - float(v["at"]) > CARRY_DAYS * 86400)}
    verified_by = {k: v.get("editor") or "an editor" for k, v in vers.items()}
    for c in issue.get("claims") or []:
        n += 1
        val = str(c.get("value") or "")
        dom = "number" if quantities(val) else "fact"
        risk = "critical" if re.search(r"\b(?:troops?|deploy|annex|occup|sovereign|killed)\b", (c.get("figure") or "") + " " + val, re.I) else "major"
        r = make_row(f"C{n:04}", c.get("page"), {"claim": f"{c.get('figure', '')}: {val}".strip(": "), "anchor": c.get("id", ""), "domain": dom,
                                                  "risk": risk, "external": True, "printed_source": c.get("source") or "NONE"})
        r["target"] = {"page": c.get("page"), "check": "", "elements": [e for e in (c.get("el") or []) if e], "claim_id": c.get("id", ""),
                       "printed": c.get("printed", "")}
        url = c.get("url") or ""
        if str(c.get("source") or "").startswith("Piquet"):
            # Piquet's own count or sum, from its records: reproducible, but not a source's figure, so never searched
            # for in the page it was measured from (the trace's "5 outlets, 43 h after" read as a conflict there).
            # Minor: no source can verify it, so it neither blocks release nor caps the score as an open material claim.
            # Piquet's own wording (a record summed up in a line) is scored outside the fact domain: the source's own
            # words for the same record are claims of their own, checked beside it. Its own counts stay numbers.
            rc = c.get("recount") if isinstance(c.get("recount"), dict) else {}
            got = re.search(r"\d[\d,]*(?:\.\d+)?", val)
            got = float(got.group().replace(",", "")) if got else None
            if "n" in rc and got is not None and abs(got - float(rc["n"])) < 1e-9:
                # counted again from the records Piquet holds, or worked out again from the rows the page prints
                verdict, ev = "VERIFIED", f"Piquet's own figure ({c.get('source')}), recounted: {rc.get('how') or 'counted again'} gives {rc['n']:,g}"
            elif "n" in rc:
                verdict, ev = "QUALIFIED", f"Piquet's own figure ({c.get('source')}): recounted, {rc.get('how') or 'counted again'} gives {rc['n']:,g}, the page prints {val}"
            else:
                verdict, ev = "QUALIFIED", f"Piquet's own figure ({c.get('source')}): counted from its records, not a source's statement"
            r.update(external=False, verdict=verdict, risk="minor", evidence=ev,
                     **({"domain": OWN_DOMAIN} if dom == "fact" else {}),
                     urls=[url] if url else [])
            rows.append(r)
            continue
        feed = feed_of(url)
        if feed:
            rec = str(c.get("record") or "")
            if rec:
                # Q5: the stored record the figure was read from rides in issue.json; the value must stand in it.
                # A value that leads with the feed's figure and then Piquet's own notes ("6,095 TIV m; all since the war
                # began in 2022, ... GMLRS"): the lead is the record's, so it alone is checked, and the notes are named.
                lead, notes = (val.split(";", 1) + [""])[:2] if feed in RECORD_LEAD_FEEDS else (val, "")
                det = entail(c.get("figure") or "", lead.strip(), rec)
                if det["verdict"] == "entailed" and not det.get("exact") and quantities(lead):
                    # the feed's own row, printed with the page's own rounding: near is not the same number
                    det = dict(det, verdict="conflict", why="the stored record gives another number: " + det.get("why", ""))
                v = "VERIFIED" if det["verdict"] == "entailed" else VERDICT.get(det["verdict"], "UNSUPPORTED")
                why = det.get('why') or det['verdict']
                why += f"; Piquet's notes after it not checked: {notes.strip()[:160]}" if notes.strip() else ""
                res = {"id": r["id"], "verdict": v, "evidence": f"checked against the stored {feed} record: {why}",
                       "urls": [url], "provenance_verdict": "VERIFIED", "provenance_evidence": f"cited to the imported feed {feed}"}
            else:
                res = {"id": r["id"], "verdict": "VERIFIED", "evidence": f"imported from {feed}: Piquet's reading of the feed's own record, cited to it (record not attached: citation only)",
                       "urls": [url], "provenance_verdict": "VERIFIED", "provenance_evidence": f"cited to the imported feed {feed}"}
                r["cite_only"] = True
            src = apply_result(r, res, {normurl(url)}, 1, "imported feed")
            rows.append(r)
            if src:
                rows.append(src)
            continue
        text, refused = None, ""
        if url.startswith(("http://", "https://")):
            text = snap_text(snap_dir, url)
            if text is not None and fetch and is_teaser(text) and url not in read:
                # a kept teaser is no reason not to try again: the page or its archive copy may now give the article
                kept, text = text, None
                refused = fetch_refused(url, archive=fetch is default_fetch or bool(getattr(fetch, "archive", False)))
                if not refused:
                    read[url] = fetch(url)
                    if read[url] and not is_shell(read[url]) and len(read[url]) > len(kept):
                        if keep:
                            snap_keep(snap_dir, url, read[url])
                    else:
                        read[url] = kept
                text = read.get(url) or kept
            if text is None and fetch:
                refused = fetch_refused(url, archive=fetch is default_fetch or bool(getattr(fetch, "archive", False)))
                if not refused:
                    if url not in read:
                        read[url] = fetch(url)
                        if keep and read[url] and not is_shell(read[url]):
                            snap_keep(snap_dir, url, read[url])
                    text = read[url]
        if not url:
            res = {"id": r["id"], "verdict": "UNSUPPORTED", "evidence": "no source link printed", "urls": [],
                   "provenance_verdict": "UNSUPPORTED", "provenance_evidence": "no link to the record"}
            src = apply_result(r, res, set(), 0, "deterministic")
        elif text is None and (c.get("id") or "") in vers and not vers[c["id"]].get("snap"):
            # The page cannot be read by script, but an editor read it and recorded where: a person's sourced check.
            res = {"id": r["id"], "verdict": "VERIFIED", "evidence": f"verified by {verified_by[c['id']]} from {vers[c['id']]['source']} (the page could not be read by script)",
                   "urls": [url], "provenance_verdict": "VERIFIED", "provenance_evidence": f"read by {verified_by[c['id']]}"}
            src = apply_result(r, res, {normurl(url)}, 1, "editor")
        elif text is not None and is_shell(text):
            # The read gave a bot check or a teaser, not the page: not read, kept for the editor with why.
            r.update(urls=[url], evidence="not read: the page answered with a bot check or a few lines, not its text (link kept for the editor)")
            rows.append(r)
            rows.append(dict(r, id=r["id"] + "-S", domain="source", claim="Provenance of: " + r["claim"], verdict="UNTESTED"))
            continue
        elif text is None:
            # Not read: stays UNTESTED, its source row too, with the printed link and why it was not read kept for the editor.
            capped = getattr(fetch, "capped", None) if fetch else None
            why = ("not read: no kept snapshot of this page and sources were not fetched (offline)" if not fetch
                   else f"not read: no kept snapshot, and {refused} (link kept for the editor)" if refused
                   else f"not read this run: its cap of {capped} new pages was reached (the next Online PIQB reads it)" if capped and url in read and read[url] is None and getattr(fetch, "skipped", None) and url in fetch.skipped
                   else "not read: no kept snapshot, and the page could not be fetched")
            r.update(urls=[url], evidence=why)
            rows.append(r)
            rows.append(dict(r, id=r["id"] + "-S", domain="source", claim="Provenance of: " + r["claim"], verdict="UNTESTED"))
            continue
        else:
            det = entail(c.get("figure") or "", val, text)
            if det["verdict"] == "not-found" and c.get("listing"):
                # A release whose types are in its title on the issuer's own list, not in its text (the Japan Joint
                # Staff Office names them beside the link; the PDF shows them on a map): that title, as Piquet saved it.
                alt = entail(c.get("figure") or "", val, str(c["listing"]))
                if alt["verdict"] == "entailed":
                    det = dict(alt, why=f"in the release's own title on its issuer's list, as saved: {str(c['listing'])[:160]}")
            if det["verdict"] == "conflict" and len(text) > LONG_SOURCE:
                # A long report (an annual report read as a PDF) uses the same words in many places, beside many numbers,
                # and its tables are often images whose figures never reach the text: another number beside the words is
                # not the report contradicting the claim. Not found, left for the editor.
                det = dict(det, verdict="not-found", why=f"the value is not in the report's text ({len(text) // 1000}k characters; its tables may be images), "
                           f"and the words appear elsewhere beside other numbers")
            v = VERDICT.get(det["verdict"], "UNSUPPORTED")
            # D2 (2026-11-27): a value-and-words match is a candidate, not a verification. It is VERIFIED only when the
            # local LLM agrees on the same retrieved text or an editor recorded a sourced verification of this claim;
            # otherwise QUALIFIED. A plugin's yes without the match lifts UNSUPPORTED to QUALIFIED, never further.
            ask = None
            if plugin is not None and v in ("VERIFIED", "UNSUPPORTED"):
                try:
                    ask = plugin.entails(c.get("figure") or "", val, text) == "yes"
                except Exception:
                    ask = None
            r["engine_verdict"] = v
            ver = vers.get(c.get("id") or "")
            text_fp = hashlib.sha256(text.encode()).hexdigest()[:16]
            confirmed = bool(ver) and (not ver.get("snap") or ver["snap"] == text_fp)
            if confirmed and v in ("UNSUPPORTED", "QUALIFIED"):
                # An editor read this page and recorded the claim as verified: a person's sourced check stands where the
                # automatic match could not find the value (a paraphrase, a figure in a table).
                v = "VERIFIED"
                det = dict(det, verdict="entailed", why=f"verified by {verified_by[c['id']]}" + (" (carried from an earlier issue, same page text)" if ver.get("carried") else ""))
            elif v in ("VERIFIED", "QUALIFIED") and not (ask or confirmed) and symbol_exact(val, url, text):
                # a document cited by its symbol, read at the symbol's own address and printing it: the citation stands
                v = "VERIFIED"
                det = dict(det, verdict="entailed", span=url, why="the document cited by its symbol, read at that symbol's own address, prints the symbol (exact match, confirmed without an editor, D1)")
            elif not det.get("exact") and not (ask or confirmed) and slug_exact(val, url):
                # A headline whose words are the report's own address (the outlet published it there; its page may since
                # carry a newer headline): exact.
                v = "VERIFIED"
                det = dict(det, verdict="entailed", span=url, why="the headline's words are the report's own address (exact match, confirmed without an editor, D1)")
            elif v == "VERIFIED" and not confirmed and (yr := other_year(det.get("span") or "", c)):
                v = "QUALIFIED"
                det["why"] = (det.get("why") or "") + f" (the source's sentence dates it to {yr}, not the figure's time)"
            elif v == "VERIFIED" and not (ask or confirmed) and d1_exact(det, text, c):
                # D1 (relaxing D2 for exact matches only): the exact value and unit, the
                # count spelled out, or the one craft named singly, beside the figure's words on a page read in full.
                det["why"] = (det.get("why") or "") + " (exact match on the page read in full: confirmed without an editor, D1)"
            elif v == "VERIFIED" and not (ask or confirmed):
                v = "QUALIFIED"
                det["why"] = (det.get("why") or "") + " (value and words found; awaiting the LLM check or an editor's sourced verification)"
            elif v == "VERIFIED":
                det["why"] = (det.get("why") or "") + (" (confirmed by the local LLM)" if ask else f" (verified by {verified_by[c['id']]})")
            elif v == "UNSUPPORTED" and ask:
                v = "QUALIFIED"          # a plugin's yes, on the retrieved text, is checked by a person
            if v == "UNSUPPORTED" and is_teaser(text) and not str(url).lower().split("?")[0].endswith(".pdf"):
                r.update(urls=[url], evidence="not read: the page gave only a few lines (a teaser), not the article" + archived_note(text) + " (link kept for the editor)")
                rows.append(r)
                rows.append(dict(r, id=r["id"] + "-S", domain="source", claim="Provenance of: " + r["claim"], verdict="UNTESTED"))
                continue
            res = {"id": r["id"], "verdict": v, "evidence": (det.get("why") or "") + archived_note(text) + (f": {det['span'][:300]}" if det.get("span") else ""),
                   # Provenance is its own question (P3): the printed link was read and holds the claim's value and words.
                   "urls": [url], "provenance_verdict": "VERIFIED" if v in ("VERIFIED", "QUALIFIED") and det["verdict"] == "entailed" else "UNSUPPORTED" if v != "FALSE" else "FALSE",
                   "provenance_evidence": f"the printed link was read ({hashlib.sha256(text.encode()).hexdigest()[:16]}){archived_note(text)}"}
            src = apply_result(r, res, {normurl(url)}, 1, "deterministic")
        rows.append(r)
        if src:
            rows.append(src)
    return list(rows)


def check_rows(issue):
    """Rows from the issue's own checks: maps, lint and structure, preflight, numbers without claims."""
    rows, k = [], 0
    checks = list(issue.get("checks") or []) + list(issue.get("preflight") or [])
    pages = issue.get("pages") or []

    def add(dom, risk, claim, page, verdict, evidence, c=None):
        nonlocal k
        k += 1
        r = make_row(f"K{k:04}", page, {"claim": claim, "anchor": "issue check", "domain": dom, "risk": risk, "external": False, "printed_source": "issue"})
        r.update(verdict=verdict, evidence=evidence)
        # The exact thing to open (P1): the check, the page's numbered elements it names, the claim it reads.
        c = c or {}
        r["target"] = {"page": page, "check": c.get("check", ""), "elements": [e for e in (c.get("el") or []) if e], "claim_id": c.get("claim", "")}
        rows.append(r)
    by_page = {}
    for c in checks:
        by_page.setdefault(c.get("page"), []).append(c)
    for c in checks:
        ck = c.get("check", "")
        if ck in MAP_CHECKS:
            add("map", "critical" if ck in CRITICAL_MAP else "major", f"Map check: {ck}", c.get("page"), "FALSE", json.dumps(c, ensure_ascii=False)[:300], c)
        elif ck in PRODUCTION:
            add("production", "major" if ck in ("broken-link", "contents-ref-out-of-range", "pdf-page-count") else "minor",
                f"Production check: {ck}", c.get("page"), "FALSE", json.dumps(c, ensure_ascii=False)[:300], c)
        elif ck.startswith("lint-") or ck in ("empty-divider", "promise-absent"):
            add("editorial", "major" if ck in ("promise-absent", "lint-terminology") else "minor", f"Editorial check: {ck}", c.get("page"), "FALSE",
                json.dumps(c, ensure_ascii=False)[:300], c)
        elif ck == "number-without-claim":
            add("number", "major", f"Printed number without a claim record: {c.get('number')}", c.get("page"), "UNSUPPORTED", c.get("text", "")[:200], c)
        elif ck == "claim-not-printed":
            # The machine-readable copy and the page disagree: production (PIQB 2.0.0 keeps "source" for claims' own source rows).
            add("production", "minor", f"Claim value not printed on its page: {c.get('value')}", c.get("page"), "FALSE", c.get("claim", ""), c)
    for p in pages:
        if p.get("kind") != "page":
            continue
        bad = {c.get("check") for c in by_page.get(p["no"], [])}
        if not bad & PRODUCTION:
            # A test that ran and found nothing, named (P3): the preflight measured every text on the page.
            add("production", "minor", f"Page {p['no']} prints cleanly", p["no"], "VERIFIED",
                "preflight ran on every text of the page: bounds, clipped titles, type size, contrast, overlaps, links; none failed")
        if not any(b and (b.startswith("lint-") or b in ("empty-divider", "promise-absent")) for b in bad):
            add("editorial", "minor", f"Page {p['no']} wording and structure", p["no"], "VERIFIED",
                "lint ran on every text of the page: terms, plurals, promised sections, structure; none failed")
        for i, m in enumerate(p.get("maps") or []):
            if not bad & MAP_CHECKS:
                add("map", "major", f"Page {p['no']} map {i + 1}: frame, extent, labels, places, status", p["no"], "VERIFIED", f"{len(m.get('features') or [])} features checked")
    return rows


def time_rows(issue):
    """Rows for the times the issue's claims carry: in order, or not; figures 'as of' a date need the date."""
    rows, k = [], 0
    built = issue.get("built_utc") or ""
    for c in issue.get("claims") or []:
        t = c.get("times") or {}
        if not t:
            continue
        k += 1
        seq = [t.get(x) for x in ("occurred", "announced", "published") if t.get(x)]
        ok = all(str(a) <= str(b) for a, b in zip(seq, seq[1:])) and (not built or not seq or str(seq[-1])[:10] <= built[:10])
        r = make_row(f"T{k:04}", c.get("page"), {"claim": f"Times of {c.get('figure', '')}", "anchor": c.get("id", ""), "domain": "time", "risk": "major",
                                                  "external": False, "printed_source": "issue"})
        r.update(verdict="VERIFIED" if ok else "FALSE", evidence=json.dumps(t)[:200])
        rows.append(r)
    return rows


def _flat(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def inventory_rows(issue, printed):
    """The PDF read on its own (P7) against the machine-readable issue, both ways, page by page: every issue text is in
    the printed page, every printed run is in the issue. Returns (rows, pages the reading covered)."""
    rows, k = [], 0

    def add(page, verdict, risk, claim, evidence):
        nonlocal k
        k += 1
        r = make_row(f"I{k:04}", page, {"claim": claim, "anchor": "independent inventory", "domain": "production", "risk": risk,
                                        "external": False, "printed_source": "the printed PDF"})
        r.update(verdict=verdict, evidence=evidence)
        r["target"] = {"page": page, "check": "inventory", "elements": [], "claim_id": ""}
        rows.append(r)
    pages = issue.get("pages") or []
    if len(printed) != len(pages):
        add("all", "FALSE", "major", "The printed PDF has the issue's pages", f"{len(printed)} printed pages, {len(pages)} in issue.json")
    covered = []
    for p in pages:
        no = p.get("no")
        runs = printed[no - 1] if isinstance(no, int) and 0 < no <= len(printed) else None
        if runs is None:
            add(no, "UNTESTED", "major", f"Page {no} read from the printed PDF", "no printed page of that number")
            continue
        pdf_flat = _flat(page_words(runs))
        lines = [_flat(x) for x in page_lines(runs)]
        issue_flat = _flat(" ".join(t.get("t", "") for t in p.get("texts") or []))
        # A text the PDF's reading splits into runs set apart ("(U.S. " and "Air Fo…" on a wrapped line) is printed
        # when each of its words is on the page.
        words = lambda x: [w for w in (_flat(w) for w in str(x or "").split()) if len(w) >= 2]
        missing = [t["t"] for t in p.get("texts") or [] if len(_flat(t.get("t"))) >= 2 and _flat(t.get("t")) not in pdf_flat
                   and not any(in_line(_flat(t["t"]), ln) for ln in lines) and not (words(t["t"]) and all(w in pdf_flat for w in words(t["t"])))]
        # The draft watermark is a mark over the page that issue.json notes as the page's "watermark", not its text.
        wm = _flat(p.get("watermark") or "")
        extra = [r["t"] for r in runs if len(_flat(r["t"])) >= 3 and _flat(r["t"]) not in issue_flat and not (wm and _flat(r["t"]) in wm)]
        covered.append(no)
        if missing or extra:
            add(no, "FALSE", "major", f"Page {no}: the printed page and issue.json say the same",
                ("in issue.json, not printed: " + "; ".join(x[:60] for x in missing[:4]) if missing else "")
                + (" | printed, not in issue.json: " + "; ".join(x[:60] for x in extra[:4]) if extra else ""))
        else:
            add(no, "VERIFIED", "minor", f"Page {no}: the printed page and issue.json say the same",
                f"read from the PDF on its own: {len(runs)} text runs; all {len(p.get('texts') or [])} issue texts printed, every printed run in issue.json")
    return rows, covered


def legacy_rows(printed):
    """An issue with no issue.json (P7 legacy baseline): its printed figures read from the PDF itself, each an item that
    no machine-readable claim backs, so an older issue still has an inventory to compare a regenerated one with."""
    rows, k = [], 0
    for no, runs in enumerate(printed, 1):
        for line in sorted({page_words([r]) for r in runs if re.search(r"\d[\d,.]*\s?(?:%|bn|m|million|billion)?", r["t"])}):
            if len(re.sub(r"\D", "", line)) < 2:
                continue
            k += 1
            r = make_row(f"L{k:04}", no, {"claim": f"Printed figure: {line[:120]}", "anchor": "legacy inventory", "domain": "number", "risk": "major",
                                          "external": False, "printed_source": "the printed PDF"})
            r.update(verdict="UNTESTED", evidence="read from the printed PDF; the issue carries no claim record to check it against")
            r["target"] = {"page": no, "check": "legacy", "elements": [], "claim_id": ""}
            rows.append(r)
    return rows


def _told(progress, rows):
    if progress and rows:
        try:
            progress(rows)
        except Exception:
            pass
    return rows


def assess(pdf, fetch=None, snap_dir=None, plugin=None, keep=False, progress=None):
    """Score one PROSE PDF: (score dict, rows). The PDF is read on its own as well (P7): a page counts as reviewed only when
    both its machine-readable copy and its printed text were read. Without issue.json the printed figures are inventoried
    from the PDF (legacy) under a PROVISIONAL HOLD."""
    issue = read_issue(pdf)
    n = pdf_page_count(pdf)
    try:
        printed, why = pdf_pages(pdf), ""
    except Exception as e:                       # an unread PDF is said, never taken as empty
        printed, why = None, str(e)[:200]
    if not issue:
        rows = [dict(id="P-ERROR", page="all", anchor="", claim="Machine-readable issue (issue.json) attached to the PDF", domain="production",
                     risk="major", external=False, printed_source="", verdict="UNTESTED", evidence="no issue.json attachment", urls=[], correction="", audit_log="")]
        if printed:
            rows += legacy_rows(printed)
        return score(rows, n, list(range(1, len(printed) + 1)) if printed else [], False), rows
    # progress(new_rows) hears each row as it is decided: the claims one by one, then the checks, dates and inventory.
    rows = claim_rows(issue, fetch, snap_dir, plugin, keep, progress) + _told(progress, check_rows(issue)) + _told(progress, time_rows(issue))
    pages = [p for p in issue.get("pages") or []]
    if printed is None:
        r = make_row("I0000", "all", {"claim": "The printed PDF read on its own", "anchor": "independent inventory", "domain": "production",
                                      "risk": "major", "external": False, "printed_source": "the printed PDF"})
        r.update(verdict="UNTESTED", evidence=f"could not read the PDF's text: {why}")
        rows.append(r)
        covered = []
    else:
        inv, covered = inventory_rows(issue, printed)
        rows += _told(progress, inv)
    reviewed = [p["no"] for p in pages if p.get("texts") is not None and p["no"] in covered]
    cross = bool(issue.get("checks") is not None) and n == (issue.get("page_count") or len(pages))
    s = score(rows, n or len(pages), reviewed, cross)
    s["measures"] = measures(rows, issue)
    return s, rows


def write(out, s, rows, identity):
    """score.json, claims.json, claims.csv, report.md under out."""
    import csv
    os.makedirs(out, exist_ok=True)
    s = dict(s, **identity)
    with open(os.path.join(out, "score.json"), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "claims.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    fields = ["id", "page", "anchor", "domain", "risk", "claim", "printed_source", "external", "verdict", "evidence", "urls", "correction", "target"]
    with open(os.path.join(out, "claims.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in r.items()})
    rep = [f"# PROSE issue assessment — {s['score']:.2f}/10.00", f"**{s['decision']}** — {s['assessment_status']}",
           f"Benchmark {SPEC['version']}; engine {identity.get('engine')}; SHA-256 `{identity.get('sha256')}`",
           f"Raw score {s['raw_score']:.2f}; pages {s['pages_reviewed']}/{s['pages_total']}; items {s['items']}; material open {s['material_open']}.",
           "## Domain scores"] + [f"- {d}: {v:.2f}/10.00 (weight {DOMAINS[d]}%)" for d, v in s["domain_scores"].items()] + \
          ["## Caps and verdicts", str(s["caps"]), str(s["status_counts"]), "## Material findings"]
    for r in rows:
        if r["risk"] != "minor" and r["verdict"] != "VERIFIED":
            rep.append(f"- {r['id']} | p. {r['page']} | {r['verdict']} | {r['claim']}\n  - Evidence: {r.get('evidence', '')}")
    if s.get("measures"):
        rep += measure_lines(s["measures"])
    rep += ["## Limitations", "Deterministic engine: entailment by value, unit and nearby words in the retrieved page; no vision. "
            "An automated PASS is a recommendation for human editorial sign-off, never proof of exhaustive correctness."]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(rep))
    return s
