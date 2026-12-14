"""Every outside service Piquet talks to, for the Sources page's Outside services table.

Each entry names the service, the sites it covers, how Piquet reads it, the keys or imports it takes, when it runs, the
terms verdict recorded for it, and the data-use key it is billed under. What happened last and how much it moved
come from the network log, never from this list. A site in the network log that no entry covers is listed too, as not
in the inventory yet, so nothing that goes out is hidden.

Standard library only.
"""
import time
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# Terms verdicts, as recorded. "Not recorded" means nobody has checked this service's terms for Piquet yet.
T_GOV = "Public government data (U.S. federal works are public domain)"
T_OPEN = "Open data under its licence, credited where shown"
T_KEY = "API with your own key or account; its terms were accepted when you made it"
T_FEED = "Public feed or API made for automated reads"
T_PERSONAL = "Personal reader: robots.txt is not read; per-site rules apply (headlines only, feed only, crawl delays)"
T_HEADLINES = "Search headlines only: its pages are never fetched (its terms, checked 2026-11-21)"
T_FEED_ONLY = "RSS feed only: its terms ban scraping (checked 2026-11-22)"
T_ARCHIVE = "Internet Archive copies, dated (the sites refuse automated reads; allowed 2026-11-14)"
T_FIGURES = "Figures copied since 2026-11-21: robots kept, monthly, cited, marked as analysts' estimates"
T_UN = "UN Library feed and pages per its terms (checked 2026-11-22); S/PV records are links only"
T_YOURS = "Your own account or server; only what you send"
T_NONE = "Not recorded"

# (id, name, sites, method, keys, schedule, terms, data-use key, imports). sites: domains, each covering its
# subdomains. keys: FREE_KEYS ids (Settings, Keys). schedule: a pull's name (its pace is read from Data use), or
# words. Data-use key: the feature its bytes are billed under on Data use and the network log.
SERVICES = [
    ("gdelt", "GDELT", ["gdeltproject.org"], "15-minute event files and searches", [], "gdelt", "Open data, credited (GDELT Project)", "gdelt", ""),
    ("gnews", "Bing News", ["bing.com"], "Search feeds: headlines and links", [], "ao", "Bing News feed not refused (personal, non-commercial use), checked 2026-11-29. Google News dropped 2026-11-29: its robots.txt refuses its feeds", "ao", ""),
    ("outlets", "News outlets (the table below)", [], "Section pages, feeds and articles", [], "tier1", T_PERSONAL, "tier1",
     "sources.txt: Export and Import on this page"),
    ("headlines", "ACLED, RUSI, IISS, Military Times pages", ["rusi.org", "iiss.org", "militarytimes.com"], "Never fetched", [],
     "never", T_HEADLINES, "walled", ""),
    ("feedonly", "Defense News", ["defensenews.com"], "RSS feed only", [], "tier1", T_FEED_ONLY, "tier1", ""),
    ("s2", "S2 Underground (CIP map, The Wire, kinetic layers)", ["s2underground.hub.arcgis.com", "arcgis.com", "obsidian.md", "s2underground.com"],
     "ArcGIS layers and published notes", [], "cip", T_FEED, "cip", "KML/KMZ files: Map layers"),
    ("youtube", "YouTube channel feeds", ["youtube.com", "ytimg.com", "googlevideo.com"], "Channel feeds; transcripts opened in Chrome", [], "wire", "robots.txt disallows /feeds/videos.xml and the terms need written permission (checked 2026-11-29); kept by your choice (2026-11-29), like X", "wire", ""),
    ("podcasts", "Podcast feeds (Shows)", ["podbean.com", "itunes.apple.com"], "Episode feeds and audio for local speech-to-text", [], "shows", T_FEED, "shows", "Paste a transcript"),
    ("ntfy", "ntfy.sh", ["ntfy.sh"], "Pushes and attachments up; phone requests polled", [], "with briefs, alerts and phone requests",
     "Free public push service; your topics", "phones", ""),
    ("wormhole", "Wormhole", ["wormhole.app", "backblazeb2.com", "backblaze.com"], "Encrypted upload of large files", [], "when a file is over 12 MB",
     "Free; files encrypted here before upload", "phones", ""),
    ("email", "Your email server", [], "SMTP send", [], "with briefs, when email is set", T_YOURS, "phones", ""),
    ("social_post", "Your social accounts (posting)", ["mastodon.social", "bsky.social", "api.telegram.org", "discord.com"],
     "Posts you send", [], "when you send", T_YOURS, "phones", ""),
    ("chat_bots", "Your Discord and Telegram bots", ["discord.com", "gateway.discord.gg", "api.telegram.org"],
     "Messages and files sent; commands read (Telegram long polling, Discord Gateway) when on", [], "with each dossier send; commands only when on",
     "Free bot APIs; your own bot in your own account", "phones", ""),
    ("github", "GitHub (updates)", ["github.com", "githubusercontent.com"], "git fetch; raw files", [], "daily update check",
     "Public repository", "updates", ""),
    ("wikidata", "Wikidata and Wikimedia Commons", ["wikidata.org", "wikimedia.org", "wikipedia.org"], "SPARQL and entity reads; portraits",
     [], "profiles", "CC0 data; pictures under their own open licences, credited (community-edited, marked)", "profiles", ""),
    ("archive", "Internet Archive", ["archive.org"], "Archived copies, dated", [], "agencies monthly; when a page refuses",
     T_ARCHIVE, "official", ""),
    ("nws", "National Weather Service", ["weather.gov"], "Alerts API", [], "official", T_GOV, "official", ""),
    ("faa", "FAA", ["faa.gov", "adds-faa.opendata.arcgis.com"], "Flight restrictions, airspace status", [], "every 15 minutes", T_GOV, "official", ""),
    ("firms", "NASA FIRMS", ["firms.modaps.eosdis.nasa.gov"], "Heat spots per theater", ["firms"], "twice a day with its key", T_KEY, "official", ""),
    ("ioda", "IODA (Georgia Tech)", ["inetintel.cc.gatech.edu"], "Internet outage signals", [], "every 3 hours", T_FEED, "outages", ""),
    ("celestrak", "CelesTrak", ["celestrak.org"], "Satellite elements", [], "daily while the layer is on", T_FEED, "satellites", ""),
    ("adsb", "adsb.lol", ["adsb.lol"], "Military aircraft positions", [], "off until a pace is picked", "Open data (ODbL)", "aircraft", ""),
    ("ucdp", "UCDP (Uppsala)", ["ucdp.uu.se", "pcr.uu.se"], "Events API", ["ucdp"], "each monthly release", T_KEY, "official", ""),
    ("acled", "ACLED API", ["acleddata.com"], "API only, with an account; pages never fetched", ["acled"], "with its account",
     T_KEY + "; its EULA bans crawling", "official", "ACLED exports: Import file"),
    ("kaggle", "Kaggle", ["kaggle.com", "storage.googleapis.com"], "Ukraine Air Force daily dataset", ["kaggle"], "strikes", T_KEY, "strikes", ""),
    ("dvids", "DVIDS", ["dvidshub.net"], "Command news and pictures", ["dvids"], "commands", T_KEY + " (U.S. government, public domain)", "commands", ""),
    ("dmdc", "DMDC", ["dmdc.osd.mil"], "Personnel reports", [], "weekly", T_GOV, "official", ""),
    ("usni", "USNI News Fleet Tracker", ["usni.org"], "Weekly tracker page", [], "weekly", "Checked 2026-11-29: robots.txt allows the feed (reference use, no AI training); terms page refused the check, unread. Linked and credited", "official", ""),
    ("un", "United Nations", ["un.org", "unroca.org", "ydsftksff8.execute-api.us-east-1.amazonaws.com"], "Library feed, peacekeeping figures, meetings", [], "official", T_UN, "official",
     "unsc-subjects.json bindings: Evidence store"),
    ("nato", "NATO", ["nato.int"], "Battlegroups page, spending report", [], "weekly; monthly for the balance", "Checked 2026-11-29: free use credited to NATO, no sale or advertising (Use of NATO content); robots.txt allows", "official", ""),
    ("sipri", "SIPRI", ["sipri.org"], "Arms transfers and spending files", [], "monthly once filled", "Free for non-commercial use, cited", "official", ""),
    ("worldbank", "World Bank", ["worldbank.org"], "Personnel indicator", [], "monthly once filled", "Open data (CC BY 4.0)", "official", ""),
    ("oryx", "Oryx", ["oryxspioenkop.com"], "Equipment loss lists", [], "monthly once filled", "Checked 2026-11-29: no terms posted, robots.txt allows the list pages; copyright Oryx, every count credited and linked", "official", ""),
    ("usgov_aid", "Federal Register, ForeignAssistance.gov, USAspending", ["federalregister.gov", "foreignassistance.gov", "usaspending.gov", "s3.amazonaws.com"],
     "Arms sale notices, aid and award files", [], "monthly; every three months for aid", T_GOV, "official", ""),
    ("kiel", "Kiel Institute", ["ifw-kiel.de", "kielinstitut.de"], "Ukraine support tracker", [], "each new release", "Checked 2026-11-29: data for journalistic, scientific and editorial use, credited, no resale (legal notice); a personal reader is not named", "official", ""),
    ("isw", "ISW", ["understandingwar.org"], "Assessed front for Russia and Ukraine", [], "daily, map only when changed", "Checked 2026-11-29: robots.txt allows the assessment pages, not /wp-json/; terms and map-use policy refused the check, unread", "official", ""),
    ("cfr", "CFR", ["cfr.org"], "Conflict tracker", [], "weekly", "Linked; its content is not shown (its terms)", "official", ""),
    ("unhcr", "UNHCR, HDX and IPC", ["unhcr.org", "humdata.org", "ipcinfo.org"], "Displacement and food-security figures", [], "official", T_OPEN, "official", ""),
    ("geonames", "GeoNames", ["geonames.org"], "Cities download", [], "when you press it", "Open data (CC BY 4.0)", "app", ""),
    ("ap", "AP election results", ["apelections.org"], "Open results JSON", [], "each cycle", T_FEED, "official", ""),
    ("records", "Records with keys (FEC, FBI, CourtListener, Companies House, SAM, Labor, SEC, OpenSanctions)",
     ["api.data.gov", "fec.gov", "cde.ucr.cjis.gov", "courtlistener.com", "company-information.service.gov.uk", "sam.gov", "dol.gov",
      "sec.gov", "opensanctions.org"],
     "Record searches for profiles", ["apidata", "courtlistener", "companies_house", "sam", "dol", "edgar", "opensanctions"], "profiles", T_KEY, "profiles", ""),
    ("gleif", "GLEIF", ["gleif.org"], "Company identifiers", [], "profiles", "Open data (CC0)", "profiles", ""),
    ("usgov_records", "U.S. government records (profiles, agencies, AO)",
     ["epa.gov", "osha.gov", "nhtsa.gov", "fas.usda.gov", "oig.hhs.gov", "lda.gov", "ice.gov", "justice.gov", "fbi.gov", "dea.gov",
      "state.gov", "usembassy.gov", "ncis.navy.mil", "peacecorps.gov", "atf.gov", "fas.org", "congress.gov", "house.gov", "senate.gov",
      "govinfo.gov", "loc.gov", "ecfr.gov", "uscc.gov", "war.gov", "cisa.gov", "nist.gov", "consumerfinance.gov", "transportation.gov",
      "opendatasoft.com", "usa.gov", "gsa.gov", "bls.gov", "dot.gov", "defense.gov", "mil"],
     "Agency pages, feeds and APIs", [], "profiles; official; commands", T_GOV, "official", ""),
    ("stackwatch", "Stack Watch: OSV, FIRST EPSS, endoflife.date, vendor advisory feeds",
     ["api.osv.dev", "osv-vulnerabilities.storage.googleapis.com", "epss.empiricalsecurity.com", "endoflife.date", "forum.proxmox.com", "forum.opnsense.org"],
     "Vulnerability records for the packages on the stack, exploit odds, end-of-life dates, advisories", [], "stack",
     "Open data: OSV (CC-BY 4.0), EPSS (free to use, credited to FIRST), endoflife.date (MIT); vendor feeds are their public RSS", "other", ""),
    ("abuseipdb", "AbuseIPDB", ["abuseipdb.com"], "This address's rating", ["abuseipdb"], "daily with its key", T_KEY, "other", ""),
    ("trackers", "War Room trackers (conflicts.json)", [], "Pages and feeds each tracker names; X and walled pages through Chrome", [],
     "trackers", "Checked 2026-11-29: russianwarship.rip sets no limits (credit Ukraine's General Staff); UKMTO and MARAD refused the check, unread (MARAD is U.S. federal)", "trackers", "conflicts.json trackers: Evidence store"),
    ("flags", "Country flags (flag-icons on jsDelivr)", ["cdn.jsdelivr.net"], "Flag pictures, kept once fetched", [], "once per flag",
     "Open source (MIT licence)", "other", ""),
    ("boundaries", "geoBoundaries", ["geoboundaries.org"], "Province outlines", [], "when a map first needs them", "Open data (CC BY 4.0)", "app", ""),
    ("dns", "Cloudflare DNS", ["cloudflare-dns.com"], "Blocklist check before a new site; encrypted DNS when on", [], "before a new site", T_FEED, "other", ""),
    ("shortlinks", "Short links (is.gd, TinyURL)", ["is.gd", "tinyurl.com"], "Shorten links in pushes", [], "with pushes", "Checked 2026-11-29: is.gd allows its API (5 connections, 200 an hour, results kept); TinyURL terms unread", "other", ""),
    ("social_read", "Reddit, Bluesky, Mastodon, Telegram (reading)", ["reddit.com", "bsky.app", "t.me", "telegram.org", "mastodon.social"],
     "Public feeds of accounts you follow", [], "social", T_FEED, "social", ""),
    ("chrome_social", "X, Threads, Facebook (through Chrome)", ["x.com", "threads.com", "threads.net", "facebook.com"],
     "Public pages opened in Chrome", [], "trackers, every 6 hours at most", "Terms and robots.txt refuse automated reads (checked 2026-11-29); kept by your choice (2026-11-29), every 6 hours at most", "chrome", ""),
    ("radio", "Radio Browser and stations", ["radio-browser.info"], "Station list; streams you play", [], "when you listen", T_OPEN, "radio", ""),
    ("prices", "Price pages (AAA, AmmoSeek)", ["aaa.com", "ammoseek.com"], "Opt-in price pages", [], "modules", "Checked 2026-11-29: robots.txt allows both pages (AAA asks 10 s between reads); terms pages refused the check, unread. Opt-in, daily", "modules", ""),
    ("tiles", "Map tiles (OpenFreeMap, EOX, OpenTopoMap)", ["openfreemap.org", "maps.eox.at", "opentopomap.org"],
     "Tiles kept for offline use on the Maps page; other maps load them in the viewing browser", [], "when a map opens",
     T_OPEN, "app", "Offline areas: Map Studio"),
    ("nominatim", "Nominatim (OpenStreetMap)", ["nominatim.openstreetmap.org"], "Place lookups", [], "when you search a place",
     "Its usage policy: one request a second, kept", "app", ""),
    ("elevation", "OpenTopoData", ["opentopodata.org"], "Elevation", [], "when a map asks", T_OPEN, "app", ""),
    ("faith", "Hebcal, Aladhan, Sefaria, USCCB, Vatican News saints, bible-api.com", ["hebcal.com", "aladhan.com", "sefaria.org", "usccb.org", "vaticannews.va", "bible-api.com"], "Calendars, the day's readings (Douay-Rheims text, public domain) and saint", [], "faith dossiers", T_FEED, "modules", ""),
    ("politics", "Politics feeds", ["politico.com", "rollcall.com", "thehill.com", "stateline.org", "scotusblog.com", "npr.org", "ballotpedia.org",
                                    "electionguide.org", "legistar.com", "socrata.com", "propublica.org", "unitedstates.github.io"],
     "Feeds and open data", [], "tier1", T_FEED, "tier1", ""),
    ("figures", "Figure sites (Global Firepower, Military Factory, Army Recognition, CSIS)",
     ["globalfirepower.com", "militaryfactory.com", "armyrecognition.com", "missilethreat.csis.org"], "Pages for figures", [],
     "monthly", T_FIGURES, "official", ""),
    ("militaries", "Ministries of defence (Japan and others)", ["mod.go.jp"], "Releases, through Chrome where refused", [],
     "forces fetch, when pressed", "Checked 2026-11-29: Japan's robots.txt allows /js/press/ (site policy unread). Taiwan's site is never read (robots.txt disallows all): its reports come from pages you save, credited (OGDL-Taiwan 1.0)", "official", "Saved files: Import a saved file"),
    ("govukmod", "UK Ministry of Defence (GOV.UK)", ["gov.uk"], "News feed (Atom): close encounters", [], "every 3 hours with the map layers",
     T_FEED + " (Open Government Licence v3.0)", "official", ""),
    ("cot", "Correlates of War", ["correlatesofwar.org"], "Datasets", [], "when pressed", T_OPEN, "app", ""),
    ("simplycyber", "Simply Cyber", ["simplycyber.io"], "Daily cyber threat brief", [], "daily", "Links only since 2026-11-29: its terms allow only an RSS feed (it has none) and forbid republishing show notes; the episode is found on YouTube and its show notes linked", "modules", ""),
    ("defcon", "DEFCON Warning System", ["defconlevel.com"], "Posture level", [], "official", "Checked 2026-11-29: robots.txt allows (1 s between reads), no automated-use clause; credit OpenStreetMap and ACLED/UCDP, no syndication", "official", ""),
    ("tools", "Sherlock, Maigret, theHarvester", ["sherlock", "maigret", "harvester"], "Programs run here; they reach many sites themselves",
     [], "when you press them", "Your choice per run; usernames only from public profiles", "profiles", ""),
    ("installers", "Installers (apt, pipx, whisper.cpp)", ["apt-get", "pipx", "bash"], "Packages fetched by the system's tools", [],
     "when you press Install", "Your system's package sources", "app", ""),
    ("clock", "Cloudflare time check", ["cloudflare.com"], "One small request to its trace page, for the time", [],
     "when the setup check runs", "Public diagnostic page; nothing about you is sent", "app", ""),
    ("llm", "Local LLM plugin (PIQB)", [], "Requests to the model you set, usually on this network", [], "when PROSE review runs with it", T_YOURS, "other", ""),
]

# Pulls and features that read news outlets: a site reached only by these counts under News outlets, as the crawl
# and story traces reach outlets the Sources table has not listed yet.
NEWS_FEATS = {"tier1", "tier2", "traces", "pictures", "feeds", "topics", "walled", "promote", "focus", "baseline", "ao", "chrome"}
# Addresses in the code that Piquet never requests: links shown to the person, XML namespaces, the page's allowed
# font sources. The inventory test passes over them.
INV_NOT_FETCHED = ("account.proton.me", "www.mnd.gov.tw", "apps.apple.com", "www.apple.com", "creativecommons.org", "developers.cloudflare.com", "f-droid.org",
                   "fonts.googleapis.com", "fonts.gstatic.com", "play.google.com", "schemas.microsoft.com", "schemas.openxmlformats.org",
                   "support.google.com", "tailscale.com", "www.google.com", "www.openarchives.org", "www.w3.org")
# Sites matched to no entry that are still fine to leave out of the table: this machine and the home network.
_LOCAL = ("localhost", "127.0.0.1", "::1")


def inv_sched(s):
    """A schedule as words: a pull's pace from Data use, else the words given."""
    try:
        from piquet.scheduler import TASKS  # imported when called: defined later
        every = {n: e for n, e, _ in TASKS}.get(s)
    except Exception:
        every = None
    if every is None:
        return s
    try:
        v = every()
    except Exception:
        v = None
    if v == "brief":
        return "before each brief"
    if not v:
        return "off"
    m = round(v / 60)
    return f"every {m} min" if m < 120 else f"every {round(m / 60)} h" if m < 2880 else f"every {round(m / 1440)} days"


def inv_match(site, sites):
    s = (site or "").lower()
    s = s[4:] if s.startswith("www.") else s
    return any(s == d or s.endswith("." + d) for d in sites)


def inv_outlet_hosts():
    """The hosts of the news outlets on the Sources table, so their traffic counts under one row."""
    try:
        from piquet.sources import REG, source_rows  # imported when called: defined later
        REG.load()
        return {host_of(r["url"]) for r in source_rows() if r.get("url")}
    except Exception:
        return set()


def inv_tracker_hosts():
    """The sites the War Room's trackers read, from conflicts.json."""
    try:
        return sorted({host_of(t["url"]) for t in conflicts_doc().get("trackers") or [] if t.get("url")} - {""})
    except Exception:
        return []


def source_inventory(days=None):
    """The Outside services table: each service with its method, keys and imports, schedule, terms verdict, last outcome
    and data use over the network log's window; then each site in the log that no service covers."""
    from piquet.profiles import free_key, FREE_KEYS  # imported when called: defined later
    days = days or NET_KEEP_DAYS
    since = time.time() - days * 86400
    net_flush()
    c = db()
    sites = {}
    for site, n, down, up, fails, last, feats in c.execute(
            "SELECT site, COUNT(*), SUM(down), SUM(up), SUM(ok = 0), MAX(t), GROUP_CONCAT(DISTINCT feat) FROM netlog WHERE t >= ? GROUP BY site", (since,)):
        sites[site or ""] = {"n": n, "down": down or 0, "up": up or 0, "fails": fails or 0, "last": last,
                             "feats": set((feats or "").split(",")) - {""}}
    lastrow = {}
    for site, t, ok, status, err, method in c.execute(
            "SELECT n.site, n.t, n.ok, n.status, n.err, n.method FROM netlog n JOIN (SELECT site, MAX(t) mt FROM netlog WHERE t >= ? GROUP BY site) m "
            "ON n.site = m.site AND n.t = m.mt", (since,)):
        lastrow[site or ""] = {"t": t, "ok": bool(ok), "status": status, "err": err or "", "method": method}
    smtp = {s for s in sites if lastrow.get(s, {}).get("method") == "SMTP"}
    outlets = inv_outlet_hosts()
    klabel = {k["id"]: k["label"] for k in FREE_KEYS}
    taken, rows = set(), []
    for sid, name, doms, method, keys, sched, terms, use, imports in SERVICES:
        if sid == "trackers":
            doms = inv_tracker_hosts()
        mine = [s for s in sites if s not in taken and (inv_match(s, doms) or (sid == "email" and s in smtp)
                                                         or (sid == "outlets" and ((s[4:] if s.startswith("www.") else s) in outlets
                                                                                   or (sites[s]["feats"] and sites[s]["feats"] <= NEWS_FEATS))))]
        taken.update(mine)
        agg = {"n": sum(sites[s]["n"] for s in mine), "down": sum(sites[s]["down"] for s in mine), "up": sum(sites[s]["up"] for s in mine),
               "fails": sum(sites[s]["fails"] for s in mine)}
        last = max((lastrow[s] for s in mine if s in lastrow), key=lambda r: r["t"], default=None)
        rows.append({"id": sid, "name": name, "sites": doms, "method": method,
                     "keys": [{"id": k, "label": klabel.get(k, k), "set": bool(free_key(k))} for k in keys],
                     "imports": imports, "schedule": inv_sched(sched), "terms": terms, "use": use, "listed": True,
                     "seen": sorted(mine)[:12], "last": last, **agg})
    for s in sorted(set(sites) - taken):
        if not s or s in _LOCAL or private_host(s):
            continue
        rows.append({"id": "site:" + s, "name": s, "sites": [s], "method": "", "keys": [], "imports": "", "schedule": "", "terms": "Not in the inventory yet",
                     "use": "", "listed": False, "seen": [s], "last": lastrow.get(s), **{k: sites[s][k] for k in ("n", "down", "up", "fails")}})
    return {"days": days, "rows": rows, "unlisted": sum(1 for r in rows if not r["listed"])}


# What this file adds, for `from piquet.inventory import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
