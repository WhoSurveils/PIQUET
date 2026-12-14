"""Close encounters from official statements Piquet already holds or is handed: each U.S. combatant command's own
releases (DVIDS and its feed, read by the Commands pull), and release pages a reader saves in a browser from sites
that refuse automated reads (NORAD, INDOPACOM, NATO's Allied Air Command, the Philippine Coast Guard, Australia's
Defence, Korea's Joint Chiefs). One feed is read: the UK Ministry of Defence's news on GOV.UK (its terms allow it), for
the RAF's quick-reaction intercepts and the Royal Navy's shadowing in the North Sea and beyond."""
import html, json, re, time
from datetime import datetime
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.encounters import ec_classify, ec_id, ec_save, ec_db, EC_STANCES  # noqa: F401

# Who a saved page's site is, and the side it speaks for (its record), or for the other side (that side's claim).
EC_SITES = {
    "norad.mil": ("NORAD", "United States"), "pacom.mil": ("U.S. Indo-Pacific Command", "United States"),
    "defense.gov": ("U.S. Department of Defense", "United States"), "war.gov": ("U.S. Department of War", "United States"),
    "af.mil": ("U.S. Air Force", "United States"), "navy.mil": ("U.S. Navy", "United States"),
    "ac.nato.int": ("NATO Allied Air Command", "NATO"), "nato.int": ("NATO", "NATO"), "raf.mod.uk": ("Royal Air Force", "United Kingdom"),
    "gov.uk": ("UK Ministry of Defence", "United Kingdom"), "defence.gov.au": ("Australian Defence", "Australia"),
    "coastguard.gov.ph": ("Philippine Coast Guard", "Philippines"), "afp.mil.ph": ("Armed Forces of the Philippines", "Philippines"),
    "jcs.mil.kr": ("ROK Joint Chiefs of Staff", "South Korea"), "mod.go.jp": ("Japan Ministry of Defense", "Japan"),
    "mnd.gov.tw": ("Taiwan Ministry of National Defense", "Taiwan"), "canada.ca": ("Canada's Department of National Defence", "Canada"),
    "mil.ru": ("Russian Ministry of Defence", "Russia"), "mod.gov.cn": ("China's Ministry of National Defense", "China"),
    "chinamil.com.cn": ("China Military Online (PLA)", "China"), "eng.chinamil.com.cn": ("China Military Online (PLA)", "China"),
}
EC_IMPORT_MAX = 5_000_000


def ec_site(url):
    h = host_of(url or "")
    for dom in sorted(EC_SITES, key=len, reverse=True):
        if h == dom or h.endswith("." + dom):
            return EC_SITES[dom]
    return None


def ec_stance(speaker_side, e):
    """record when the speaker is a side's own government speaking for itself, claim when it speaks for the side whose
    craft the record is about (China's or Russia's account of the same encounter)."""
    if speaker_side in (e["side_b"],) or (speaker_side in ("China", "Russia") and e["side_b"] == "China/Russia"):
        return "claim"
    return "record"


def ec_from_commands():
    """Each combatant command's releases that describe an encounter (NORAD's intercepts are NORTHCOM's area)."""
    from piquet.military import com_live, commands_all  # imported when called: defined in a sibling module
    names = {c["id"]: c.get("name") or c.get("short") or c["id"] for c in commands_all()}
    out = []
    for cid, items in ((com_live().get("items") or {}).items()):
        for x in items or []:
            e = ec_classify(f"{x.get('title') or ''}. {x.get('summary') or x.get('descr') or ''}")
            if not e:
                continue
            day = datetime.fromtimestamp(x.get("ts") or 0, TZ).date().isoformat()
            out.append(dict(e, id=ec_id("cmd", cid, x.get("url") or x.get("title")), day=day, count=None, stated_by=names.get(cid, cid),
                            stance=ec_stance("United States", e), title=x.get("title") or "", words=(x.get("summary") or "")[:600],
                            url=x.get("url") or "", source="command", theater=e["theater"] or f"c:{cid}"))
    return out


def ec_saved_url(page):
    for rx in (r"saved from url=\(\d+\)(https?://\S+?)\s*-->", r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"',
               r'<meta[^>]+property="og:url"[^>]+content="([^"]+)"'):
        m = re.search(rx, page, re.I)
        if m:
            return m.group(1)
    return ""


def ec_saved_day(page, text):
    for rx in (r'<meta[^>]+(?:article:published_time|datePublished|dc\.date)[^>]+content="(20\d\d-\d\d-\d\d)', r'"datePublished"\s*:\s*"(20\d\d-\d\d-\d\d)',
               r"<time[^>]+datetime=\"(20\d\d-\d\d-\d\d)"):
        m = re.search(rx, page, re.I)
        if m:
            return m.group(1)
    from piquet.prosemr import mr_printed_date  # imported when called: defined in a sibling module
    d = mr_printed_date(text[:1500])
    return d if len(d) == 10 else ""


def ec_import(data, name=""):
    """A release page saved in the reader's browser from an official site: read, classified, kept as that side's
    record (or the other side's claim). Returns the record."""
    from piquet.sources import html_text  # imported when called: defined in a sibling module
    if len(data) > EC_IMPORT_MAX:
        raise ValueError(f"That file is over {EC_IMPORT_MAX // 1_000_000} MB.")
    page = data.decode("utf-8", "replace")
    url = ec_saved_url(page)
    site = ec_site(url)
    if not site:
        raise ValueError(f"{name or 'That file'} was not saved from an official site Piquet reads encounters from"
                         + (f" ({host_of(url)})" if url else " (no address in the file: save it as a complete web page)") + ".")
    text = html_text(page)
    title = html.unescape((re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I) or [None, ""])[1]).strip()
    e = ec_classify(f"{title}. {text[:4000]}")
    if not e:
        raise ValueError(f"{name or 'That page'} describes no encounter between two sides' aircraft or ships that Piquet can read.")
    day = ec_saved_day(page, text) or datetime.now(TZ).date().isoformat()
    who, side = site
    rec = dict(e, id=ec_id("saved", url or title), day=day, count=None, stated_by=who, stance=ec_stance(side, e), title=title[:300],
               words=text[:600], url=url, source="saved")
    ec_save([rec])
    record("pull", "encounters", "ok", f"Encounter imported from a page saved from {host_of(url)}: {title[:80]}")
    return rec


EC_GOVUK_FEED = "https://www.gov.uk/government/organisations/ministry-of-defence.atom"
EC_GOVUK_KEEP = 1500


def ec_from_govuk(fetch=True):
    """The UK Ministry of Defence's GOV.UK news: each release that describes an encounter is the UK's record. The
    feed holds only its latest releases, so each one read is kept (by its address) and the older ones stay."""
    from piquet.sources import parse_feed  # imported when called: defined in a sibling module
    held = kv_get("ec_govuk") or {}
    if fetch:
        try:
            _, raw, _ = fetch_bytes(EC_GOVUK_FEED, 2_000_000)
            for x in parse_feed(raw):
                held.setdefault(x["url"], {"title": x["title"], "descr": x.get("descr") or "", "ts": x.get("ts") or time.time()})
            if len(held) > EC_GOVUK_KEEP:
                held = dict(sorted(held.items(), key=lambda kv: kv[1]["ts"])[-EC_GOVUK_KEEP:])
            kv_set("ec_govuk", held)
        except Exception as e:
            log(f"encounters: GOV.UK MoD feed: {str(e)[:160]}")
    out = []
    for url, x in held.items():
        e = ec_classify(f"{x['title']}. {x['descr']}")
        if not e:
            continue
        out.append(dict(e, id=ec_id("govuk", url), day=datetime.fromtimestamp(x["ts"], TZ).date().isoformat(), count=None,
                        stated_by="UK Ministry of Defence", stance=ec_stance("United Kingdom", e), title=x["title"][:300],
                        words=x["descr"][:600], url=url, source="govuk"))
    return out


def ec_official_rows():
    """Every official record Piquet holds beyond Taiwan's and Japan's (encounters.ec_cycle adds these)."""
    rows = ec_from_commands() + ec_from_govuk()
    # Imported pages are kept as they were imported: carried over so the cycle's rebuild does not drop them.
    cols = ("id", "day", "at", "domain", "kind", "side_a", "side_b", "types", "place", "lat", "lon", "theater", "count", "stated_by", "stance",
            "words", "title", "url", "reports", "matched", "source")
    for r in ec_db().execute(f"SELECT {', '.join(cols)} FROM encounters WHERE source = 'saved'"):
        x = dict(zip(cols, r))
        x["types"] = json.loads(x["types"] or "[]")
        rows.append(x)
    return rows
