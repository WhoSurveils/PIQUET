"""Data use and the settings that pace and score: how often each pull runs, the caps and the estimates, and
Settings' Words, Scoring and GDELT.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import hashlib, io, json, os, re, shutil, subprocess, sys, time, traceback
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

_SHARED = set(globals())


# ================================================================ data use

# What each scheduled pull does, and how often it ran before data use became a setting (minutes).
USAGE_ROWS = [
    ("tier1", "Core news sites", CFG.get("crawl_every_minutes", 60),
     "Section pages of every core site in scope, then their new articles, then CISA's exploited and NVD's critical CVEs"),
    ("gdelt", "GDELT headlines", 15,
     "The world's headlines in 15-minute files since the last pull, at most the last 2 hours"),
    ("chrome", "Chrome for walled sites", CFG.get("browser", {}).get("every_hours", 3) * 60,
     "Opens sites that refuse plain requests in headless Chrome. The heaviest pages there are. Runs with a core crawl."),
    ("tier2", "Discovered sites", CFG.get("tier2_every_hours", 6) * 60,
     "News sites the crawl found on its own"),
    ("topics", "Watched topics", CFG.get("topic_every_minutes", 60),
     "GDELT searches for your watched topics, then those articles"),
    ("walled", "Walled-site headlines", 180, "GDELT searches for headlines from sites that block crawlers"),
    ("wire", "The Wire", CFG.get("wire", {}).get("every_minutes", 30), "S2 Underground's Obsidian notes and YouTube"),
    ("cip", "S2 CIP map", CFG.get("cip", {}).get("every_minutes", 60),
     "S2's ArcGIS layers, NOAA warnings, wildfires and quakes"),
    ("strikes", "Strike counts", 60,
     "Once a day S2's kinetic layers, only new or changed records (all of them once a week; the first read about 2.5 MB), and with a "
     "Kaggle key the Ukrainian Air Force's daily figures when the dataset changed (about 1 MB). "
     "Every run matches the strikes again from what Piquet holds (nothing downloaded)"),
    ("trackers", "War Room trackers", 60, "UKMTO, MARAD, militaries' own channels and the Ukrainian General Staff's loss "
     "figures, read directly for the War Room (trackers in conflicts.json). X and walled pages through Chrome, every 6 hours at most"),
    ("official", "Official feeds", 30, "NWS alerts, FAA flight restrictions and power outages around your AO; once a week DMDC, the UN's peacekeeping figures (about 0.2 MB), NATO's battlegroup page and CFR's conflict tracker (about 0.3 MB); with a UCDP token, each new monthly release once (about 3 MB); with a NASA FIRMS map key, each theater's heat spots twice a day (under a quarter of a megabyte each); once a day ISW's assessed front for Russia and Ukraine, its date first and the map (about 1.8 MB) only when ISW has changed it; once filled, the military balance once a month (SIPRI's arms deliveries of the last six years and the World Bank's personnel, about 0.7 MB; SIPRI's spending file, about 0.9 MB, when a new one is out each April; NATO's page for its newest report, about 0.3 MB; Oryx's lists of Russia's and Ukraine's equipment losses, about 3.5 MB; the Federal Register's arms sale notifications, ForeignAssistance.gov's aid file every three months, about 2.5 MB, and the Kiel Institute's Ukraine tracker when a new release is out, about 13.5 MB)"),
    ("modules", "Opt-in pages", CFG.get("modules_every_minutes", 30), "Only the pages you turned on"),
    ("promote", "Testing new sites", 180, "Home pages of sites the crawl found, to see if they are news sites"),
    ("social", "Social accounts", 60, "Feeds of the Reddit, Bluesky, Mastodon, YouTube and Telegram accounts you follow"),
    ("shows", "Shows", CFG.get("shows", {}).get("every_minutes", 180),
     "Feeds of the shows you follow. Each new episode's transcript takes about 4 MB; audio, only when there is none, about 50 MB an hour"),
    ("ao", "Your AO", 30, "Bing News searches for your city, state and AO places, and your statehouse newsroom"),
    ("feeds", "Fast feeds", 0, "Between crawls, re-reads only the feeds that would roll past stories before the next one. Headlines only"),
    ("traces", "Story traces", 60, "Each story you trace: searches for new reports, reads them and re-reads a few for edits. Nothing when none is running"),
    ("profiles", "Profiles kept updated", 360, "One GDELT and one Bing News search for each profile set to Keep updated. Nothing when none is"),
    ("focus", "Dossier focus", CFG.get("modules_every_minutes", 30) * 2,
     "Searches for dossiers with their own focus, kept for those dossiers alone. Nothing when none has one"),
    ("tripwires", "Tripwires", 30,
     "Only the layers your dossiers' tripwires watch, only near you. Nothing when no dossier has a tripwire"),
    ("commands", "Combatant commands", 360,
     "DVIDS news for each command when its key is set, any command's own feed, and once a week the commanders on Wikidata and the House Armed Services posture hearings"),
    ("baseline", "Theater baselines", 0,
     "One search a War Room theater for its figures to date: death tolls and casualties as outlets report them. Off: only when you press Establish baseline"),
]
USAGE_DEFAULT = {"every": {k: m for k, _, m, _ in USAGE_ROWS}, "per_site": CFG.get("max_articles_per_source", 25),
                 "chrome_pages": CFG.get("browser", {}).get("max_pages", 120), "scope": "all",
                 "topic_scan": True, "enrich": True, "budget_gb": 0, "full_days": 7,
                 "gdelt_hours": 6, "keep_headlines": True, "brief_retry": True, "request_pull": True,
                 "day_gb": 0, "strict": False, "cycle_day": 1, "warn_pct": 80,
                 "chrome_sites": [], "chrome_groups": [], "headlines_only": False, "gdelt_via": "files", "gdelt_fallback": True, "pictures": True, "pic_light": False, "prose_pictures": True,
                 "brief_pulls": "auto", "price_gb": 0, "trace_reread": "6h"}
# Freshness settings. They stand apart from the modes, so picking a mode leaves them as set.
FRESH_KEYS = ("gdelt_hours", "keep_headlines", "brief_retry", "request_pull", "gdelt_fallback")
# Data caps, the sites picked for Chrome and pictures stand apart from the modes too: a mode never lifts a cap.
LIMIT_KEYS = ("budget_gb", "day_gb", "strict", "cycle_day", "warn_pct", "chrome_sites", "chrome_groups", "pictures", "pic_light", "prose_pictures",
              "brief_pulls", "price_gb", "trace_reread")
# Themes whose walled sites can get Chrome as a group, without picking each one.
CHROME_GROUPS = {"mine": "Your sources", "politics": "Politics", "religion": "Religion", "sports": "Sports",
                 "local": "Your city and county newsrooms"}
# How far back a GDELT pull reaches to fill the gap since the last one, in hours.
GDELT_HOURS = (2, 6, 12, 24)
# The pulls that bring in news. A brief checks these ran before it is built.
NEWS_PULLS = ("wire", "gdelt", "tier1", "ao")
USAGE_PRESETS = {
    # The least that still brings the news: headlines from feeds, GDELT by search, trackers with the briefs.
    "minimum": ("Minimum", {"every": {"tier1": "brief", "gdelt": "brief", "chrome": 0, "tier2": 0, "topics": "brief",
                                      "walled": "brief", "wire": "brief", "cip": 1440, "official": 60, "modules": "brief",
                                      "promote": 0, "social": "brief", "shows": 720, "ao": "brief", "feeds": 60, "traces": 120,
                                      "focus": "brief", "trackers": "brief", "profiles": 1440, "commands": 1440},
                            "per_site": 3, "chrome_pages": 0, "scope": "regions", "topic_scan": False, "enrich": True,
                            "full_days": 2, "headlines_only": True, "gdelt_via": "search"}),
    "slim": ("Slim", {"every": {"tier1": "brief", "gdelt": "brief", "chrome": 0, "tier2": 0, "topics": "brief",
                                "walled": 0, "wire": "brief", "cip": 720, "official": 60, "modules": "brief", "promote": 0,
                                "social": 180, "shows": 360, "ao": "brief", "feeds": 60, "traces": 120, "focus": "brief",
                                "trackers": 180, "profiles": 720, "commands": 720},
                      "per_site": 5, "chrome_pages": 0, "scope": "regions", "topic_scan": False, "enrich": False,
                      "full_days": 2, "headlines_only": False, "gdelt_via": "files"}),
    "balanced": ("Balanced", {"every": {"tier1": 180, "gdelt": 60, "chrome": 720, "tier2": 720, "topics": 180,
                                        "walled": 720, "wire": 120, "cip": 180, "official": 30, "modules": 180, "promote": 1440,
                                        "social": 60, "shows": 180, "ao": 60, "feeds": 60, "traces": 60, "focus": 180,
                                        "trackers": 60, "profiles": 360, "commands": 360},
                              "per_site": 10, "chrome_pages": 30, "scope": "all", "topic_scan": False, "enrich": True,
                              "full_days": 3, "headlines_only": False, "gdelt_via": "files"}),
    "heavy": ("Heavy", dict({k: v for k, v in USAGE_DEFAULT.items() if k not in LIMIT_KEYS + FRESH_KEYS},
                            full_days=4)),
}
FULL_DAYS = (2, 3, 4, 7, 14)
GDELT_VIA = ("files", "search")
# With headlines only, the most pages a pull opens for events above Routine.
ENRICH_HEADLINES_ONLY = 25

CC_REGION = {cc: region for region, ccs in {
    "Americas": "US CA MX BR AR CO VE CL PE EC BO CU HT NI GT HN SV PA DO PR PY UY JM TT CR BS BB",
    "Europe": "UK GB IE FR DE IT ES PT NL BE LU PL UA BY MD RO HU CZ SK AT CH SE NO FI DK IS GL EE LV LT "
              "GR CY MT SI RS XK BA HR BG GE AM AZ AL MK ME VA EU",
    "Russia / Central Asia": "RU KZ UZ KG TJ TM",
    "Middle East": "IL PS LB SY IQ IR SA YE AE QA KW BH OM JO TR EG",
    "Africa": "LY TN DZ MA SD SS ET ER SO KE UG RW CD NG NE ML BF TD SN GH CI CM CF ZA ZW MZ AO TZ MG ZM "
              "BW NA MW",
    "Asia-Pacific": "CN TW HK JP KR KP IN PK AF BD LK NP MM TH VN KH LA MY SG ID PH AU NZ MN PG FJ",
}.items() for cc in ccs.split()}
EVERY_CHOICES = [0, "brief", 15, 30, 60, 120, 180, 360, 720, 1440, 10080]


def usage_cfg():
    u = json.loads(json.dumps(USAGE_DEFAULT))
    saved = kv_get("usage")
    if saved is None:
        # Until the reader picks, start in the mode config.json names. Slim keeps the ISP bill down.
        saved = USAGE_PRESETS.get(CFG.get("default_mode", "slim"), ("", {}))[1]
    u.update({k: v for k, v in saved.items() if k != "every"})
    ev = saved.get("every", {})
    # A pull added since these settings were saved takes the value of the mode they match.
    missing = [k for k in u["every"] if k not in ev]
    if missing:
        match = next((pre for _, pre in USAGE_PRESETS.values()
                      if all(pre.get("every", {}).get(k, USAGE_DEFAULT["every"][k]) == v for k, v in ev.items()
                             if k in USAGE_DEFAULT["every"])), None)
        if match:
            u["every"].update({k: match.get("every", {}).get(k, USAGE_DEFAULT["every"][k]) for k in missing})
    u["every"].update(ev)
    return u


def usage_clean(b, cur=None):
    """Keep only valid settings from a save or a preview."""
    from piquet.briefs import BRIEF_NAMES  # imported when called: defined later
    from piquet.traces import REREAD  # imported when called: defined later
    u = json.loads(json.dumps(cur or usage_cfg()))
    for k, v in (b.get("every") or {}).items():
        if k in u["every"] and v in EVERY_CHOICES:
            u["every"][k] = v
    num = lambda v, lo, hi, d: max(lo, min(hi, int(v))) if str(v).lstrip("-").isdigit() else d
    u["per_site"] = num(b.get("per_site", u["per_site"]), 1, 50, u["per_site"])
    u["chrome_pages"] = num(b.get("chrome_pages", u["chrome_pages"]), 0, 300, u["chrome_pages"])
    if b.get("scope") in ("all", "regions"):
        u["scope"] = b["scope"]
    for k in ("topic_scan", "enrich", "keep_headlines", "brief_retry", "request_pull", "headlines_only", "pictures", "pic_light", "prose_pictures", "gdelt_fallback"):
        if k in b:
            u[k] = bool(b[k])
    if b.get("gdelt_via") in GDELT_VIA:
        u["gdelt_via"] = b["gdelt_via"]
    if b.get("brief_pulls") == "auto" or isinstance(b.get("brief_pulls"), list):
        u["brief_pulls"] = "auto" if b["brief_pulls"] == "auto" else [k for k in BRIEF_NAMES if k in b["brief_pulls"]]
    if b.get("gdelt_hours") in GDELT_HOURS:
        u["gdelt_hours"] = b["gdelt_hours"]
    if b.get("full_days") in FULL_DAYS:
        u["full_days"] = b["full_days"]
    for k in ("budget_gb", "day_gb", "price_gb"):
        try:
            u[k] = max(0.0, min(100_000.0, round(float(b.get(k, u[k]) or 0), 2)))
        except (TypeError, ValueError):
            pass
    if b.get("trace_reread") in REREAD:
        u["trace_reread"] = b["trace_reread"]
    if "strict" in b:
        u["strict"] = bool(b["strict"])
    u["cycle_day"] = num(b.get("cycle_day", u["cycle_day"]), 1, 28, u["cycle_day"])
    u["warn_pct"] = num(b.get("warn_pct", u["warn_pct"]), 0, 99, u["warn_pct"])
    if isinstance(b.get("chrome_sites"), list):
        u["chrome_sites"] = sorted({clean(str(x))[:120] for x in b["chrome_sites"] if clean(str(x))})[:200]
    if isinstance(b.get("chrome_groups"), list):
        u["chrome_groups"] = [g for g in CHROME_GROUPS if g in b["chrome_groups"]]
    return u


def usage_mode(u=None):
    """Which preset the settings match, or 'custom'."""
    u = u or usage_cfg()
    return next((k for k, (_, pre) in USAGE_PRESETS.items() if usage_clean(pre, u) == u), "custom")


def home_region(p):
    return next((r for r, names in LEX["regions"].items() if p.get("country") in names), None)


def in_scope(s, u, p):
    """All sources, or only those in the regions the reader follows plus their own country's region. Never one turned off."""
    if s.get("off"):
        return False
    if u["scope"] != "regions" or s.get("local") or s.get("special") or s.get("mine") or s.get("politics") \
            or s.get("interest") or s["name"] in (u.get("chrome_sites") or []):
        return True
    cc = (s.get("country") or "").upper()
    return cc == "INT" or CC_REGION.get(cc) in set(p.get("regions") or []) | {home_region(p)}


# ---------------------------------------------------------------- Chrome, site by site
# Chrome is the heaviest thing Piquet does, so besides the Chrome pull (every walled site, on its
# schedule) the reader can give Chrome to single sites, or to every walled site in a theme, in any
# mode. Those run with each core crawl, and only while the plain crawl finds them walled.
CHROME_SITES_MAX = 30


def chrome_theme(s):
    """Which Chrome theme a source belongs to: the reader's own, Politics, Religion, Sports or local."""
    return ("mine" if s.get("mine") else s.get("interest") if s.get("interest") in CHROME_GROUPS
            else "politics" if s.get("politics") or s.get("lean") else "local" if s.get("local") else None)


def chrome_picked(u=None):
    """Names of the sources that get Chrome on every crawl: picked by name, or in a picked theme."""
    u = u or usage_cfg()
    if not REG.by_name:
        REG.load()
    out = set(u.get("chrome_sites") or [])
    groups = set(u.get("chrome_groups") or [])
    if groups:
        out |= {s["name"] for s in REG.tier(1) if chrome_theme(s) in groups}
    return out


def needs_chrome(name, h=None, b=None):
    """True when the log shows plain requests are walled for this source: its last crawl was
    refused or met a bot check, or Chrome has been needed for it before."""
    h = h if h is not None else (kv_get("health", {}) or {}).get(name, {})
    b = b if b is not None else (kv_get("browser_log", {}) or {}).get(name, {})
    s = REG.by_name.get(name) or {}
    # A site Chrome got through reads as not walled afterwards, so a Chrome visit in its last crawl counts too.
    return bool(h.get("walled") or h.get("browser_pages") or "bot check" in (h.get("last_error") or "")
                or (b and not h.get("new")) or (s.get("chrome") and not h.get("new")))


def chrome_site_mb(name, blog=None):
    """Megabytes one Chrome visit to this site costs: what it measured, else pages times a typical page."""
    b = (blog if blog is not None else kv_get("browser_log", {}) or {}).get(name) or {}
    if b.get("bytes") and b.get("pages"):
        return round(b["bytes"] / 1e6, 2), "measured"
    return round((1 + CFG.get("browser", {}).get("articles_per_source", 4)) * CHROME_MB, 2), "estimate"


def crawl_runs_month(u=None):
    u = u or usage_cfg()
    ev = u["every"].get("tier1")
    return 0 if not ev else max(1, len(pull_briefs())) * 30 if ev == "brief" else 30 * 1440 / ev


def chrome_view(u=None):
    """The sites the log says need Chrome, each with what picking it costs a month, and the themes."""
    u = u or usage_cfg()
    if not REG.by_name:
        REG.load()
    health, blog = kv_get("health", {}) or {}, kv_get("browser_log", {}) or {}
    runs = crawl_runs_month(u)
    picked = chrome_picked(u)
    general = bool(u["chrome_pages"] and u["every"].get("chrome"))
    rows = []
    for s in REG.tier(1):
        name = s["name"]
        h, b = health.get(name, {}), blog.get(name, {})
        if not needs_chrome(name, h, b) and name not in (u.get("chrome_sites") or []):
            continue
        mb, basis = chrome_site_mb(name, blog)
        th = chrome_theme(s)
        rows.append({"name": name, "domain": (s.get("domains") or [""])[0], "theme": th,
                     "theme_label": CHROME_GROUPS.get(th, ""), "picked": name in (u.get("chrome_sites") or []),
                     "by_theme": th in (u.get("chrome_groups") or []), "mb": mb, "basis": basis,
                     "gb_month": round(mb * runs / 1000, 2), "tried": b.get("at"), "got": b.get("new", 0),
                     "error": b.get("error", ""), "last_error": (h.get("last_error") or "")[:160],
                     "headlines": bool(h.get("headlines")), "country": s.get("country", "")})
    rows.sort(key=lambda r: (not (r["picked"] or r["by_theme"]), r["theme"] is None, r["name"].lower()))
    groups = {k: {"label": v, "on": k in (u.get("chrome_groups") or []),
                  "sites": sum(1 for r in rows if r["theme"] == k),
                  "gb_month": round(sum(r["gb_month"] for r in rows if r["theme"] == k), 2)} for k, v in CHROME_GROUPS.items()}
    path = browser_bin()
    return {"installed": bool(path), "path": path or "", "enabled": CFG.get("browser", {}).get("enabled", True),
            "general": general, "sites": rows, "groups": groups, "runs_month": round(runs, 1),
            "picked_gb": round(sum(r["gb_month"] for r in rows if r["name"] in picked), 2),
            "install": chrome_install()[0], "can_install": bool(chrome_install()[1]) and can_sudo(),
            "cfg": {"chrome_sites": u.get("chrome_sites") or [], "chrome_groups": u.get("chrome_groups") or []}}


def chrome_need(theme, names, u=None):
    """After a choice that adds sources (a faith, a sport, a political lean): which of them the log or
    the catalog says need Chrome and are not covered yet, and what covering them would cost."""
    from piquet.system import usage_estimate  # imported when called: defined later
    u = u or usage_cfg()
    if not REG.by_name:
        REG.load()
    picked = chrome_picked(u)
    health, blog = kv_get("health", {}) or {}, kv_get("browser_log", {}) or {}
    need = [n for n in dict.fromkeys(names) if n in REG.by_name and n not in picked and needs_chrome(n, health.get(n, {}), blog.get(n, {}))]
    if not need:
        return None
    runs = crawl_runs_month(u)
    each = {n: chrome_site_mb(n, blog)[0] for n in need}
    th_names = [s["name"] for s in REG.tier(1) if chrome_theme(s) == theme and needs_chrome(s["name"], health.get(s["name"], {}), blog.get(s["name"], {}))]
    return {"theme": theme, "label": CHROME_GROUPS.get(theme, theme), "sites": need,
            "installed": bool(browser_bin()), "enabled": CFG.get("browser", {}).get("enabled", True),
            "install": chrome_install()[0], "can_install": bool(chrome_install()[1]) and can_sudo(), "general": bool(u["chrome_pages"] and u["every"].get("chrome")),
            "add_gb_sites": round(sum(each.values()) * runs / 1000, 2),
            "add_gb_theme": round(sum(chrome_site_mb(n, blog)[0] for n in th_names if n not in picked) * runs / 1000, 2),
            "theme_sites": len(th_names), "total_gb": usage_estimate(u)["total_gb"]}


def sched_every(name, u=None):
    """Seconds between runs, 'brief' for the hour before each brief, or None when off."""
    ev = (u or usage_cfg())["every"].get(name)
    return "brief" if ev == "brief" else ev * 60 if ev else None


# Pulls set to run before each brief are spread over the two hours before it, one at a time in its own
# slot, so no service sees a burst. Searches and slow-changing pages go first and the freshest sources
# last, the last done 10 minutes before the brief.
PULL_LEAD = 120
FRESH_LAST = ("trackers", "cip", "official", "wire", "tier1", "gdelt")


def note_brief_read(kind):
    """The app opened this brief: noted by day, so the briefs read in the app get fresh news before them."""
    from piquet.briefs import BRIEF_NAMES  # imported when called: defined later
    if kind not in BRIEF_NAMES:
        return
    reads = kv_get("brief_reads", {}) or {}
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    if day not in reads.get(kind, []):
        reads[kind] = (reads.get(kind, []) + [day])[-14:]
        kv_set("brief_reads", reads)


def pull_briefs(u=None):
    """The briefs worth pulling fresh news before: those picked under Data use, or by default those a
    dossier gets and those opened in the app in the last 14 days. Every brief while none is known."""
    u = u or usage_cfg()
    times = set(brief_times())
    if isinstance(u.get("brief_pulls"), list):
        return set(u["brief_pulls"]) & times
    cut = (datetime.now(TZ) - timedelta(days=14)).strftime("%Y-%m-%d")
    kinds = {k for d in dossiers() if d["active"] and d["topic"] for k in d["sends"]["briefs"]}
    kinds |= {k for k, days in (kv_get("brief_reads", {}) or {}).items() if any(x >= cut for x in days)}
    return (kinds & times) or times


def pull_briefs_view(u=None):
    """Each brief, whether fresh news is pulled before it, and why: for Data use."""
    from piquet.briefs import BRIEF_NAMES  # imported when called: defined later
    u = u or usage_cfg()
    on = pull_briefs(u)
    reads = kv_get("brief_reads", {}) or {}
    out = []
    for kind, hhmm in brief_times().items():
        n = sum(1 for d in dossiers() if d["active"] and d["topic"] and kind in d["sends"]["briefs"])
        why = [f"{n} dossier{'s' if n != 1 else ''} get{'s' if n == 1 else ''} it"] if n else []
        if reads.get(kind):
            why.append(f"you read it in the app, last {reads[kind][-1]}")
        out.append({"kind": kind, "name": BRIEF_NAMES.get(kind, kind), "time": hhmm, "on": kind in on, "why": why})
    return out


def pull_slots(now=None):
    """(start, {pull: its time}) while the pulls before a wanted brief are under way, else None."""
    from piquet.scheduler import TASKS, paused_pulls  # imported when called: defined later
    now = now or time.time()
    want, today = pull_briefs(), datetime.now(TZ)
    for kind, hhmm in brief_times().items():
        if kind not in want:
            continue
        h, m = map(int, hhmm.split(":"))
        for day in (0, 1):
            t = (today.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=day)).timestamp()
            start = t - PULL_LEAD * 60
            if start <= now < t:
                held = paused_pulls()
                names = [n for n, every, _ in TASKS if every() == "brief" and n not in held]
                names.sort(key=lambda n: FRESH_LAST.index(n) + 1 if n in FRESH_LAST else 0)
                step = (PULL_LEAD - 10) * 60 / max(1, len(names))
                return start, {n: start + i * step for i, n in enumerate(names)}
    return None


def task_due(name, every, last):
    if not every:
        return False
    if every == "brief":
        w = pull_slots()
        return bool(w) and last < w[0] and time.time() >= w[1].get(name, w[0])
    return time.time() - last >= every


# Days of traffic and storage history kept, for the System page's day, week, month and year views.
USAGE_KEEP_DAYS = 400
STORE_EVERY = 3600


def store_day():
    """Today's storage, as it stands: the data folder, the database, Chrome's profile and the articles kept.
    Taken at most once an hour, so the day keeps its last reading."""
    if time.time() - (kv_get("storage_at") or 0) < STORE_EVERY:
        return
    st = storage()
    rows = kv_get("storage_days", {}) or {}
    rows[datetime.now(TZ).strftime("%Y-%m-%d")] = {k: st[k] for k in ("data", "db", "chrome", "articles")}
    kv_set("storage_days", dict(sorted(rows.items())[-USAGE_KEEP_DAYS:]))
    kv_set("storage_at", time.time())


HISTORY_SPANS = {"day": 31, "week": 26, "month": 24, "year": 10}
# Sites are kept a month, a day to a key, so a save rewrites only today's; a day keeps its heaviest.
WHERE_SITE_DAYS, WHERE_SITES_MAX = 31, 1500


def where_save():
    """Adds what moved since the last save to today's use by feature, and by feature and site."""
    with METER_LOCK:
        got = dict(USE_BY)
        USE_BY.clear()
    if not got:
        return
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    feats = kv_get("usage_feat", {}) or {}
    f = feats.setdefault(day, {})
    for (feat, _), n in got.items():
        f[feat] = f.get(feat, 0) + int(n)
    kv_set("usage_feat", dict(sorted(feats.items())[-USAGE_KEEP_DAYS:]))
    h = kv_get(f"usage_sites:{day}", {}) or {}
    for (feat, site), n in got.items():
        k = f"{feat}|{site}"
        h[k] = h.get(k, 0) + int(n)
    if len(h) > WHERE_SITES_MAX:
        keep = dict(sorted(h.items(), key=lambda x: -x[1])[:WHERE_SITES_MAX])
        for k, n in h.items():
            if k not in keep:
                rest = k.split("|", 1)[0] + "|"
                keep[rest] = keep.get(rest, 0) + n
        h = keep
    kv_set(f"usage_sites:{day}", h)
    cut = (datetime.now(TZ).date() - timedelta(days=WHERE_SITE_DAYS)).isoformat()
    with db() as c:
        c.execute("DELETE FROM kv WHERE k >= 'usage_sites:' AND k < ?", (f"usage_sites:{cut}",))


WHERE_SPANS = (1, 7, 30, 90, 365)


def usage_about():
    """Each feature's name and what it is, as Data use and the network log show them."""
    from piquet.system import USAGE_SIDE  # imported when called: defined later
    about = {name: (label, what) for name, label, _, what in USAGE_ROWS}
    about.update({k: (label, what) for k, label, what in USAGE_SIDE})
    about.update({"pull": ("Pulls", "Pulls not named"), "chrome": ("Chrome", "Pages opened in Chrome")})
    return about


def usage_where(days=30):
    """Where the data went over the last days: each feature with its share, its pace a month and what it
    is, the heaviest sites in it (a month back at most), and whether a pull is paused, so a reader can
    see what to turn down."""
    from piquet.scheduler import TASKS, paused_pulls, pull_label  # imported when called: defined later
    from piquet.system import usage_estimate  # imported when called: defined later
    days = days if days in WHERE_SPANS else 30
    today = datetime.now(TZ).date()
    span = [(today - timedelta(days=i)).isoformat() for i in range(days)]
    feats = kv_get("usage_feat", {}) or {}
    have = [d for d in span if d in feats]
    tot = Counter()
    for d in have:
        tot.update(feats[d])
    # What is not saved yet counts too, so the view is current to the moment.
    with METER_LOCK:
        live = dict(USE_BY)
    for (feat, _), n in live.items():
        tot[feat] += n
    sites = defaultdict(Counter)
    for d in span[:WHERE_SITE_DAYS]:
        for k, n in (kv_get(f"usage_sites:{d}", {}) or {}).items():
            feat, site = k.split("|", 1)
            sites[feat][site] += n
    for (feat, site), n in live.items():
        sites[feat][site] += n
    u, paused, tasks = usage_cfg(), paused_pulls(), {n for n, _, _ in TASKS}
    about = usage_about()
    est = {r["task"]: r["gb_month"] for r in usage_estimate(u)["rows"]}
    n_days = max(1, len(have))
    all_ = sum(tot.values()) or 1
    net = sum((kv_get("usage_days", {}) or {}).get(d, 0) for d in have)
    rows = []
    for feat, n in tot.most_common():
        if n <= 0:
            continue
        label, what = about.get(feat, (pull_label(feat) if feat in tasks else feat.title(), ""))
        rows.append({"key": feat, "label": label, "what": what, "bytes": n, "share": round(n / all_ * 100, 1),
                     "month_gb": round(n / n_days * 30 / 1e9, 2), "est_gb": est.get(feat), "every": u["every"].get(feat),
                     "pull": feat in tasks, "paused": feat in paused,
                     "sites": [{"site": k or "(no site)", "bytes": v} for k, v in sites[feat].most_common(8) if v]})
    return {"days": days, "spans": WHERE_SPANS, "logged": len(have), "total": sum(tot.values()), "net": net,
            "sites_days": min(days, WHERE_SITE_DAYS), "rows": rows}


def usage_history(span="day"):
    """Traffic and storage over time, newest first: each day, week (from Monday), month or year with what
    the machine sent and received, Piquet's own share by kind, and the storage at the end of it."""
    span = span if span in HISTORY_SPANS else "day"
    days, kinds, store = (kv_get(k, {}) or {} for k in ("usage_days", "usage_kinds", "storage_days"))

    def key(d):
        if span == "week":
            x = datetime.strptime(d, "%Y-%m-%d").date()
            return (x - timedelta(days=x.weekday())).isoformat()
        return d[:7] if span == "month" else d[:4] if span == "year" else d
    out = {}
    for d in sorted(set(days) | set(kinds) | set(store)):
        r = out.setdefault(key(d), {"at": key(d), "net": 0, "own": 0, "kinds": Counter(), "days": 0, "store": None})
        r["days"] += 1
        r["net"] += days.get(d, 0)
        r["kinds"].update(kinds.get(d) or {})
        r["own"] += sum((kinds.get(d) or {}).values())
        if d in store:
            r["store"] = store[d]
    rows = sorted(out.values(), key=lambda r: r["at"], reverse=True)[:HISTORY_SPANS[span]]
    for r in rows:
        r["kinds"] = dict(r["kinds"].most_common())
    return {"span": span, "rows": rows, "since": min(set(days) | set(kinds) | set(store), default=None)}


def add_day(nbytes):
    days = kv_get("usage_days", {}) or {}
    k = datetime.now(TZ).strftime("%Y-%m-%d")
    days[k] = days.get(k, 0) + int(nbytes)
    kv_set("usage_days", dict(sorted(days.items())[-USAGE_KEEP_DAYS:]))


def record_run(name, nbytes, pages=0, secs=0):
    u = usage_cfg()
    runs = kv_get("usage_runs", []) or []
    # m 2: measured from Piquet's own requests at their wire cost. Earlier runs read the whole
    # machine's counter, which took in whatever else ran at the time, so the estimate passes them over.
    runs.append({"t": round(time.time()), "m": 2, "task": name, "bytes": int(nbytes), "pages": int(pages),
                 "secs": round(secs), "every": u["every"].get(name), "per_site": u["per_site"],
                 "gdelt_hours": u["gdelt_hours"], "headlines_only": u["headlines_only"], "gdelt_via": u["gdelt_via"]})
    kv_set("usage_runs", runs[-800:])
    if net_bytes() is None:
        # No system counter here, so the day's total is what the tasks counted.
        add_day(nbytes)


_NET = {"last": None, "raw": None, "acc": 0, "saved": time.time(), "by": Counter()}


def sample_net():
    """Add what this machine sent and received over the internet to today's total: everything on its
    network cards less what the app served to devices at home. Saved every 5 minutes, with Piquet's
    own share by kind. Where the system gives no counters, Piquet's own traffic is counted instead,
    so the caps still hold."""
    raw = net_bytes()
    src = "machine" if raw is not None else "piquet"
    cur = raw - int(METER["lan"] * FRAMING) if raw is not None else METER["bytes"]
    if _NET.get("src") != src:
        # The two counts are on different scales: start afresh from this reading.
        _NET["src"], _NET["last"] = src, None
    if _NET["last"] is not None and not (raw is not None and raw < _NET["raw"]):
        # A counter that went backwards (an interface restarted) adds nothing for that moment.
        _NET["acc"] += max(0, cur - _NET["last"])
    _NET["last"], _NET["raw"] = cur, raw
    if time.time() - _NET["saved"] >= 300:
        if _NET["acc"]:
            add_day(_NET["acc"])
        by = Counter(METER["by"])
        add_kinds(by - _NET["by"])
        _NET.update(acc=0, saved=time.time(), by=by)
        try:
            store_day()
            where_save()
        except Exception as e:
            log(f"usage history: {e}")


def add_kinds(delta):
    """Piquet's own traffic by kind, per day, for the estimate's measured rows."""
    if not delta:
        return
    kinds = kv_get("usage_kinds", {}) or {}
    k = datetime.now(TZ).strftime("%Y-%m-%d")
    day = kinds.setdefault(k, {})
    for kind, n in delta.items():
        day[kind] = day.get(kind, 0) + int(n)
    kv_set("usage_kinds", dict(sorted(kinds.items())[-USAGE_KEEP_DAYS:]))


def cycle_start(day=1, today=None):
    """First day of the billing cycle we are in: the cycle day this month, or last month's while
    it is still ahead. ISPs bill from the day the plan began, not always the 1st."""
    today = today or datetime.now(TZ).date()
    day = max(1, min(28, int(day or 1)))
    return today.replace(day=day) if today.day >= day else (today.replace(day=1) - timedelta(days=1)).replace(day=day)


def next_cycle(start):
    return (start.replace(day=1) + timedelta(days=32)).replace(day=start.day)


def month_used(u=None):
    """Bytes used in this billing cycle (calendar month unless a cycle day is set)."""
    start = cycle_start((u or usage_cfg())["cycle_day"]).isoformat()
    return sum(v for k, v in (kv_get("usage_days", {}) or {}).items() if k >= start) + _NET["acc"]


def budget_state(u=None):
    """Where this cycle and today stand against the caps, with the month projected from the pace so far."""
    u = u or usage_cfg()
    days = kv_get("usage_days", {}) or {}
    now = datetime.now(TZ)
    today = now.date()
    start = cycle_start(u["cycle_day"], today)
    end = next_cycle(start)
    month = sum(v for k, v in days.items() if k >= start.isoformat()) + _NET["acc"]
    day = days.get(today.isoformat(), 0) + _NET["acc"]
    mcap, dcap = u["budget_gb"] * 1e9, u["day_gb"] * 1e9
    over = "month" if mcap and month >= mcap else "day" if dcap and day >= dcap else None
    elapsed = max(0.25, (today - start).days + (now.hour * 3600 + now.minute * 60) / 86400)
    span = (end - start).days
    why = (f"{month / 1e9:.2f} GB of the {u['budget_gb']:g} GB cap this cycle" if over == "month" else
           f"{day / 1e9:.2f} GB of the {u['day_gb']:g} GB daily cap today" if over == "day" else "")
    return {"month": month, "day": day, "month_cap": mcap, "day_cap": dcap, "over": over, "why": why,
            "strict": bool(u["strict"]), "start": start.isoformat(), "end": end.isoformat(),
            "days_left": (end - today).days, "projected": month / elapsed * span, "warn_pct": u["warn_pct"]}


def over_budget():
    return bool(budget_state()["over"])


# ---------------------------------------------------------------- display: how maps, notifications and sleep look
# Marks: how visible every map's symbols, squares, circles, heat and shaded areas are (40 to 100%, default 85%); names,
# borders, front lines and the scale stay at full strength. Sleep: the tap-to-enter screen after so many minutes
# without a touch, and whether waking needs the access key (on for every device unless turned off).
DISPLAY_DEF = {"marks": 85, "textspill": False, "sleep": {"on": True, "mins": 15, "key": True}}
# The marks of every server-drawn map: each layer's own marks (towns, hour lines and theater outlines apart), the brief
# maps' dots, squares, heat and rings, the shaded countries, and ISW's ground a little stronger. A tapped mark is whole.
MARK_LAYERS = "svg [data-layer]:not([data-layer=towns]):not([data-layer=time]):not([data-layer=areas])"
MARKS_CSS = (f"{MARK_LAYERS}>*{{opacity:var(--marks,.85)}}"
             f"{MARK_LAYERS}>*:has(.mzpick,.mzsel),{MARK_LAYERS}>.mzpick,{MARK_LAYERS}>.mzsel{{opacity:1}}"
             "svg.map .dt,svg.map .sq,svg.map .ht,svg.map .ao{opacity:var(--marks,.85)}"
             "svg.map path.ld[style*='fill:']{fill-opacity:calc(.62*var(--marks,.85))!important}"
             "svg path.isw{opacity:calc(.45 + .55*var(--marks,.85))}"
             # A thin dark halo round every mark, so none is lost on land, sea or a shaded country.
             f"{MARK_LAYERS}:not([data-layer=admin1]):not([data-layer=tfr]):not([data-layer=adiz])>*:not(text){{filter:drop-shadow(0 0 .8px rgba(8,12,18,.9)) drop-shadow(0 0 .4px rgba(8,12,18,.9))}}"
             "svg.map .dt,svg.map .sq{filter:drop-shadow(0 0 .8px rgba(8,12,18,.9))}")


def display_get():
    d = kv_get("display") or {}
    sl = d.get("sleep") if isinstance(d.get("sleep"), dict) else {}
    return {"marks": int(d.get("marks", DISPLAY_DEF["marks"])), "textspill": bool(d.get("textspill", False)), "sleep": {**DISPLAY_DEF["sleep"], **{k: sl[k] for k in sl if k in DISPLAY_DEF["sleep"]}}}


def display_save(b):
    cur = display_get()
    if "marks" in b:
        try:
            cur["marks"] = max(40, min(100, int(round(float(b["marks"]) / 5) * 5)))
        except (TypeError, ValueError):
            raise ValueError("Marks is a percentage from 40 to 100.")
    if "textspill" in b:
        cur["textspill"] = bool(b["textspill"])      # off: text is clipped at its card's edge
    sl = b.get("sleep") if isinstance(b.get("sleep"), dict) else {}
    if "on" in sl:
        cur["sleep"]["on"] = bool(sl["on"])
    if "key" in sl:
        cur["sleep"]["key"] = bool(sl["key"])
    if "mins" in sl:
        try:
            cur["sleep"]["mins"] = max(1, min(240, int(sl["mins"])))
        except (TypeError, ValueError):
            raise ValueError("Sleep after a number of minutes, 1 to 240.")
    kv_set("display", cur)
    record("system", "settings", "ok", f"Display: marks {cur['marks']}%, sleep {'on after ' + str(cur['sleep']['mins']) + ' min' if cur['sleep']['on'] else 'off'}"
           + (", key to wake" if cur["sleep"]["on"] and cur["sleep"]["key"] else ""))
    return cur


# ---- the sleep screen: when each device went to sleep, and waking with the access key
_WAKE_FAILS = {}


# A device asleep with the key needed to wake is locked on the server, not only behind the screen: every request
# but these is refused until the key is given, so reloading the page lands on the sleep screen again.
SLEEP_OPEN = {"/api/wake", "/api/sleep", "/api/status", "/api/here", "/api/here/bye", "/api/me", "/api/display",
              "/api/flags", "/api/signout"}


def sleep_need_key():
    from piquet.access import key_is_set  # imported when called: defined later
    return bool(display_get()["sleep"].get("key")) and key_is_set()


def sleep_locked(dev):
    """When this device went to sleep, if it is locked until the key is given; else None."""
    if not dev:
        return None
    at = (kv_get("sleep_lock") or {}).get(dev)
    return at if at and sleep_need_key() else None


def sleep_mark(dev):
    """This device has gone to sleep: kept so its Turnover Brief starts here. Already locked, the time it first
    slept is kept."""
    dev = dev or "host"
    allp, lock = kv_get("sleep_at") or {}, kv_get("sleep_lock") or {}
    if dev in lock and sleep_need_key():
        return {"at": lock[dev], "locked": True}
    allp[dev] = time.time()
    kv_set("sleep_at", allp)
    if sleep_need_key():
        lock[dev] = allp[dev]
        kv_set("sleep_lock", lock)
    return {"at": allp[dev], "locked": dev in lock}


def wake_try(dev, key, ip=""):
    """Wake this device: with the access key when the setting asks for it (and a key is set). Five wrong keys in a row
    make it wait a minute. Returns {ok, since} (since: when it went to sleep)."""
    from piquet.access import key_ok, key_is_set  # imported when called: defined later
    since = (kv_get("sleep_at") or {}).get(dev or "host") or 0
    need = display_get()["sleep"]["key"] and key_is_set()
    if need:
        f = _WAKE_FAILS.get(ip) or [0, 0.0]
        if f[0] >= 5 and time.time() - f[1] < 60:
            raise PermissionError("Too many wrong keys. Wait a minute.")
        if not key_ok(key):
            _WAKE_FAILS[ip] = [f[0] + 1, time.time()]
            record("system", "access", "warn", "A wrong key on the sleep screen")
            raise PermissionError("That key is not right.")
        _WAKE_FAILS.pop(ip, None)
    lock = kv_get("sleep_lock") or {}
    if lock.pop(dev or "host", None) is not None:
        kv_set("sleep_lock", lock)
    return {"ok": True, "since": since, "needed": need}


def marks_css():
    """The marks rule with this Piquet's setting, for printed maps (editorials, dossiers, PDFs)."""
    return f":root{{--marks:{display_get()['marks'] / 100:.2f}}}" + MARKS_CSS


def budget_blocks(manual=True):
    """The reason a pull may not start under the caps, or None. Scheduled pulls stop at any cap;
    buttons pressed by hand stop only when the caps are strict."""
    st = budget_state()
    if st["over"] and (st["strict"] or not manual):
        return f"Data cap reached ({st['why']}). " + ("Raise the cap or wait for it to reset." if st["strict"] else
                                                     "Scheduled pulls are paused.")
    return None


_EST = {"at": 0, "rows": {}}


def budget_room(name):
    """Why a scheduled pull would cross a strict cap (its usual size against what is left), or None."""
    from piquet.system import usage_estimate  # imported when called: defined later
    st = budget_state()
    if not st["strict"] or name == "purge" or not (st["month_cap"] or st["day_cap"]):
        return None
    if time.time() - _EST["at"] > 600:
        try:
            _EST.update(at=time.time(), rows={r["task"]: r["mb_run"] for r in usage_estimate()["rows"]})
        except Exception as e:
            # No estimate is no reason to stop every pull: they run, and the caps still stop them at the line.
            _EST["at"] = time.time()
            record("system", "scheduler", "warn", f"Data use estimate failed, pulls run without it: {e}", traceback.format_exc())
    need = (_EST["rows"].get(name) or 0) * 1e6
    left = min(x for x in (st["month_cap"] - st["month"] if st["month_cap"] else None,
                           st["day_cap"] - st["day"] if st["day_cap"] else None) if x is not None)
    if need > left:
        return f"it usually takes {need / 1e6:.0f} MB and only {max(0, left) / 1e6:.0f} MB is left under the cap"
    return None


def bw_sample():
    """One 2-second reading: what the machine received and sent, and what Piquet itself downloaded."""
    now, c, piq = time.time(), net_counters(), METER["bytes"]
    prev = BW["last"]
    BW["last"] = (now, c, piq)
    if BW["first"] is None:
        BW["first"] = (now, c, piq)
    sample_net()
    if not prev:
        return
    dt = max(0.5, now - prev[0])
    drx = dtx = 0
    if c and prev[1] and c[0] >= prev[1][0] and c[1] >= prev[1][1]:
        drx, dtx = c[0] - prev[1][0], c[1] - prev[1][1]
    dp = max(0, piq - prev[2])
    if not c:
        drx = dp  # off Linux only Piquet's own downloads are known
    t = BW["tot"]
    t["rx"], t["tx"], t["piquet"] = t["rx"] + drx, t["tx"] + dtx, t["piquet"] + dp
    rate = (drx + dtx) / dt
    BW["recent"].append((round(now), drx + dtx, dp))
    if rate > BW["peak"]:
        BW["peak"], BW["peak_at"] = rate, now
    # Five-minute buckets since start: [start, received, sent, Piquet's own].
    cur = BW["cur"]
    if not cur or now - cur[0] >= 300:
        if cur:
            BW["series"].append(cur)
        cur = BW["cur"] = [round(now - now % 300), 0, 0, 0]
    cur[1], cur[2], cur[3] = cur[1] + drx, cur[2] + dtx, cur[3] + dp


def bw_enforce():
    """Set the strict cap's switch and send the warning pushes: once at the warning share of the
    cycle's cap, once when a cap is reached, and once when Piquet is pulling again."""
    u = usage_cfg()
    st = budget_state(u)
    block = bool(st["over"]) and st["strict"]
    if block != BW["block"]:
        record("system", "data cap", "warn" if block else "ok",
               f"Strict data cap reached: {st['why']}. Every pull, Chrome page and search is stopped." if block
               else "Under the data cap again. Pulls resume.")
        log("data cap: " + (f"reached, everything stopped ({st['why']})" if block else "cleared, pulls resume"))
    BW["block"], BW["why"] = block, st["why"]
    # The updater (deploy/watch-update.sh) runs outside Piquet; this file tells it to skip its download under a strict cap.
    flag = os.path.join(DATA, "cap-reached")
    if block != os.path.exists(flag):
        try:
            if block:
                with open(flag, "w") as f:
                    f.write(st["why"] + "\n")
            else:
                os.remove(flag)
        except OSError as e:
            log(f"data cap: could not {'set' if block else 'clear'} the updater's flag: {e}")
    sent = kv_get("bw_warned") or {}
    keys = []
    if st["month_cap"] and st["warn_pct"] and st["month"] >= st["month_cap"] * st["warn_pct"] / 100:
        keys.append((f"warn:{st['start']}", f"{APP.upper()} DATA AT {st['warn_pct']}%",
                     [f"{st['month'] / 1e9:.1f} GB of the {st['month_cap'] / 1e9:g} GB cap used this cycle, "
                      f"{st['days_left']} days before it resets.",
                      f"At this pace the cycle ends near {st['projected'] / 1e9:.1f} GB."]))
    if st["over"]:
        k = f"cap:{st['start']}" if st["over"] == "month" else f"day:{datetime.now(TZ).date().isoformat()}"
        keys.append((k, f"{APP.upper()} DATA CAP REACHED",
                     [st["why"] + ".", "Everything that uses the network is stopped until it resets." if st["strict"]
                      else "Scheduled pulls are paused. Buttons you press still work.",
                      "Briefs still go out, built from what is already stored."]))
    for k, title, lines in keys:
        if k in sent:
            continue
        sent[k] = time.time()
        kv_set("bw_warned", {a: b for a, b in sent.items() if time.time() - b < 40 * 86400})
        record("system", "data cap", "warn", title.capitalize(), "\n".join(lines))
        for d in dossiers():
            if d["active"] and d["topic"] and (wants(d, "alert") or wants(d, "brief")):
                try:
                    deliver(d, "alert", title if d["format"]["heading"] == "plain" else heading(d, title, "PRIORITY"),
                            "\n".join(lines), f"{lan_url()}/#system", priority="high", pkey="notice")
                except Exception as e:
                    log(f"data cap notice to {d['name']}: {e}")


def bw_loop():
    """The bandwidth meter: a reading every 2 seconds, the caps checked with it."""
    while True:
        db_close_thread()
        try:
            bw_sample()
            bw_enforce()
        except Exception as e:
            log(f"bandwidth meter: {e}")
        time.sleep(2)


# ---------------------------------------------------------------- setup check
# What this machine needs for each part of Piquet, checked the same way the setup tour and the
# System page show it: each item says what it is for, whether it is here, and how to get it. Apps that
# Piquet can put in itself (with the passwordless sudo the Pi image sets up) get an Install button.

SETUP_JOBS = {}  # id -> {"at", "state": running|done|failed, "out"}


def os_release():
    out = {}
    try:
        with open("/etc/os-release") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                out[k] = v.strip('"')
    except OSError:
        pass
    return out


def can_sudo():
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def chrome_install():
    """(how to install Chrome or Chromium here as a command or a link, command Piquet can run itself
    or None, rough download in MB)."""
    rel = os_release()
    ids = (rel.get("ID", "") + " " + rel.get("ID_LIKE", "")).lower()
    if WINDOWS:
        return "winget install -e --id Google.Chrome", None, 120
    if MAC:
        return "brew install --cask google-chrome", None, 150
    if not sys.platform.startswith("linux"):
        return "Install Google Chrome from https://www.google.com/chrome/", None, 120
    if "ubuntu" in ids:
        return "sudo snap install chromium", ["snap", "install", "chromium"], 180
    if "debian" in ids or "raspbian" in ids:
        return "sudo apt install chromium", ["apt-get", "install", "-y", "chromium"], 120
    if "fedora" in ids or "rhel" in ids:
        return "sudo dnf install chromium", ["dnf", "install", "-y", "chromium"], 150
    if "arch" in ids:
        return "sudo pacman -S chromium", ["pacman", "-S", "--noconfirm", "chromium"], 150
    return "Install Chromium with your system's package manager", None, 150


def clock_offset(url="https://www.cloudflare.com/cdn-cgi/trace"):
    """Seconds this machine's clock is ahead (+) or behind (-) a public time source, or None when unreachable.
    The trace answers with ts=<unix time>; its Date header is the fallback."""
    try:
        t0 = time.time()
        with NET_SLOTS, open_url(url, 10) as r:
            body, date = r.read(2000).decode("ascii", "replace"), r.headers.get("Date")
        mid = (t0 + time.time()) / 2
        m = re.search(r"^ts=(\d+(?:\.\d+)?)$", body, re.M)
        if m:
            return round(mid - float(m.group(1)), 1)
        if date:
            from email.utils import parsedate_to_datetime
            return round(mid - parsedate_to_datetime(date).timestamp(), 1)
    except Exception:
        pass
    return None


def setup_optout():
    try:
        return set(kv_get("setup_optout", []) or [])
    except Exception:
        return set()


def setup_optout_set(iid, off):
    """Leave an optional part out (it is no longer asked for), or take it back."""
    cur = setup_optout()
    (cur.add if off else cur.discard)(str(iid)[:40])
    kv_set("setup_optout", sorted(cur))
    return sorted(cur)


def reach(url, limit=4000):
    """True when a small request to this service answers; for the setup check only."""
    try:
        # A first few hundred bytes are enough to know it answers; nothing is decoded.
        with NET_SLOTS, open_url(url, 10) as r:
            r.read(512)
        return True, ""
    except Exception as e:
        return False, str(e)[:120]


def setup_check(net=True):
    """The setup checklist: each item with its state (ok, warn, missing), whether it is required,
    recommended or optional, what it is for and how to fix it."""
    from piquet.profiles import UN_LABEL, tool_bin  # imported when called: defined later
    from piquet.system import TRUST_FILE, UPDATE_TIMER, WIN_TASK, service_installed, service_state, tool_install, update_view  # imported when called: defined later
    items, out = [], setup_optout()

    def add(iid, label, ok, need, why, detail="", fix="", install=None, mb=0, warn=False):
        off = not ok and need != "required" and iid in out
        items.append({"id": iid, "label": label, "state": "off" if off else "ok" if ok else "warn" if warn or need == "optional" else "missing", "need": need,
                      "why": why, "detail": "Not used: you left it out. The features that need it stay off." if off else detail,
                      "fix": fix if not ok and not off else "", "install": bool(install) and not ok and not off,
                      "mb": mb, "job": SETUP_JOBS.get(iid), "optout": need != "required" and not ok})
    _BROWSER.clear()
    path = browser_bin()
    cmd, auto, mb = chrome_install()
    add("chromium", "Chrome, Chromium or Edge" if WINDOWS or MAC else "Chrome or Chromium", bool(path), "recommended",
        "Reads sites that refuse plain requests, prints PDF briefs, reads ammo prices and X, Threads and Facebook accounts.",
        f"Found at {path}" + ("" if CFG.get("browser", {}).get("enabled", True) else ", but turned off in config.json (browser.enabled)") if path
        else "Not found. Without it walled sites come through GDELT headlines only and PDFs go as text files.",
        cmd, auto, mb)
    speech = f"sudo bash {os.path.join(ROOT, 'deploy', 'install-whisper.sh')}"
    add("speech", "Speech engine", bool(speech_engine()), "optional",
        "Reads a show's podcast audio when its video has no transcript to open.",
        "whisper.cpp, its model and ffmpeg are ready" if speech_engine() else
        "Not found. Shows still read transcripts through Chrome, and anything else can be pasted in.",
        f"py {os.path.join(ROOT, 'deploy', 'install-whisper.py')}" if WINDOWS
        else f"python3 {os.path.join(ROOT, 'deploy', 'install-whisper.py')}" if MAC else speech,
        [sys.executable, os.path.join(ROOT, "deploy", "install-whisper.py")] if WINDOWS or MAC else ["bash", os.path.join(ROOT, "deploy", "install-whisper.sh")], 500)
    un = [UN_LABEL[t] for t in ("sherlock", "maigret") if tool_bin(t)]
    add("usernames", "Sherlock and Maigret", len(un) == 2, "optional",
        "Look for a profile's other accounts from a username it uses publicly. Possible matches wait for you to confirm.",
        ("Found: " + ", ".join(un)) if un else "Not found. Profiles still find accounts through Wikidata, their website and Bluesky.",
        ("py -m pip install --user pipx, then pipx install sherlock-project and pipx install maigret" if WINDOWS
         else "brew install pipx, then pipx install sherlock-project and pipx install maigret" if MAC
         else "pipx install sherlock-project && pipx install maigret"), bool(tool_install("usernames")), 60)
    from piquet.instance import tool_support  # imported when called: defined later
    hv_ok, hv_why = tool_support("harvester")
    add("harvester", "theHarvester", bool(tool_bin("harvester")), "optional",
        "Lists a company's or group's hosts and public addresses from its domain.",
        f"Found at {tool_bin('harvester')}" if tool_bin("harvester") else hv_why if not hv_ok else "Not found. Profiles work without it.",
        "" if not hv_ok else "brew install pipx, then pipx install git+https://github.com/laramies/theHarvester.git" if MAC
        else "sudo apt install theharvester (Kali), or pipx install git+https://github.com/laramies/theHarvester.git",
        bool(not tool_bin("harvester") and tool_install("harvester")), 80)
    py = sys.version_info
    add("python", "Python 3.10 or newer", py >= (3, 10), "required", "Runs Piquet.", f"Python {sys.version.split()[0]}",
        "winget install -e --id Python.Python.3.12" if WINDOWS else "brew install python" if MAC else "Install Python 3.10 or newer")
    if TZ_FALLBACK:
        add("tzdata", "Time zone data", False, "recommended",
            f"Lets Piquet keep the time zone in config.json ({TZ_NAME}). Windows has none for Python.",
            f"Using this computer's own time zone ({time.tzname[0]}) instead.", f'"{sys.executable}" -m pip install tzdata', warn=True)
    git_ok = bool(shutil.which("git"))
    checkout = os.path.isdir(os.path.join(ROOT, ".git"))
    add("git", "git", git_ok and checkout, "recommended", "Gets new versions of Piquet with the Update button.",
        "Found" + ("" if os.path.isdir(os.path.join(ROOT, ".git")) else ", but this copy is not a git checkout, so updates cannot be pulled")
        if git_ok else "Not found.", ("winget install -e --id Git.Git" if WINDOWS else "xcode-select --install" if MAC else "sudo apt install git")
        if not git_ok else "Install Piquet with git clone to get updates (see README)",
        ["apt-get", "install", "-y", "git"] if shutil.which("apt-get") and not git_ok else None, 10, warn=git_ok)
    if checkout:
        uv = update_view()
        held = (uv["last"] or {}).get("state") == "held"
        add("signed", "Signed updates", uv["verify"] and not held, "recommended",
            "Installs an update only when someone this copy trusts signed it, so a stolen GitHub login cannot change what runs here.",
            uv["last"]["why"] if held else
            "On. Trusted: " + ", ".join(f"{x['name']} ({x['fp'][:19]}…)" for x in uv["signers"]) if uv["verify"] else
            f"Off: {TRUST_FILE} lists no keys, so whatever reaches {uv['remote'] or 'the remote'} is installed.",
            "Ask the publisher to sign their commits, or if you publish this copy, put your own key in "
            f"{TRUST_FILE} (README, Signed updates)." if held else "README, Signed updates: about five minutes.", warn=True)
    svc, inst = service_installed(), f'{"py" if WINDOWS else "python3"} "{ENTRY}" install-service'
    if WINDOWS:
        add("service", "Starts with Windows", svc, "recommended", "Starts Piquet when you sign in, so it keeps watch without a window open.",
            f"A task named {WIN_TASK} starts it" + ("" if started_by_service() else ", but this copy was started by hand") if svc
            else "Started by hand: it stops when this window closes or Windows restarts.", inst)
    elif MAC:
        add("service", "Starts with your Mac", svc, "recommended", "Starts Piquet when you log in and brings it back if it stops.",
            "A launch agent starts it" + ("" if running_as_service() else ", but this copy was started by hand") if svc
            else "Started by hand: it stops when this terminal closes or the Mac restarts.", inst)
    else:
        add("service", "Runs as a service", svc, "recommended", "Starts Piquet when the machine boots and brings it back if it stops.",
            "watch.service is installed" + (" and running" if running_as_service() else ", but this copy was started by hand") if svc
            else "Started by hand: it stops when this terminal closes or the machine restarts.", inst)
    sv = service_state()
    items[-1].update(svc=sv, act="install" if sv["state"] == "off" else "handover" if sv["state"] == "installed" else "")
    if not (WINDOWS or MAC):
        add("timer", "Automatic updates", os.path.exists(UPDATE_TIMER), "optional", "Checks GitHub for a new Piquet at the times under Settings, Updates.",
            "Update timer installed" if os.path.exists(UPDATE_TIMER) else "No update timer: only the Update button updates.",
            "pi-setup installs it on the Pi")
    ntp = None
    try:
        if WINDOWS:
            out = subprocess.run(["w32tm", "/query", "/status"], capture_output=True, text=True, timeout=5).stdout
            ntp = None if not out else "no" if re.search(r"Source:\s*Local CMOS Clock|Free-running", out) else "yes"
        elif not MAC:
            ntp = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    zone = TZ_NAME if not (TZ_FALLBACK or TZ_NAME == "local") else f"this computer's ({time.tzname[0]})"
    add("clock", "Clock in sync", ntp != "no", "required", "Briefs go out on time and reports are aged right only with a correct clock.",
        f"Synced, time zone {zone}" if ntp == "yes" else f"Could not check here; time zone {zone}" if ntp is None
        else "Not synced with a time server.",
        "Settings, Time and language, Date and time: Set time automatically, then Sync now" if WINDOWS
        else "System Settings, General, Date and Time: Set time and date automatically" if MAC else "sudo timedatectl set-ntp true",
        # Windows says Local CMOS Clock between its syncs, about a week apart, even with Set time automatically on.
        warn=ntp is None or WINDOWS)
    hv = host_view()
    lim = hv["limits"]
    add("disk", "Free disk space", hv["disk_free"] >= lim["min_disk_mb"] * 1e6 * 2, "required",
        "Articles, briefs, traces and the database. An SSD is best on a Pi; GDELT and the crawler write constantly.",
        f"{hv['disk_free'] / 1e9:.1f} GB free", "Free up space or move Piquet to a bigger drive",
        warn=hv["disk_free"] >= lim["min_disk_mb"] * 1e6)
    if hv["mem_total"]:
        add("memory", "Memory", hv["mem_total"] >= 1.9e9, "recommended", "Chrome pages and analysis need room. 2 GB or more is comfortable.",
            f"{hv['mem_total'] / 1e9:.1f} GB in all, {hv['mem_free'] / 1e9:.1f} GB free", "Close other programs, or use a machine with 2 GB or more",
            warn=hv["mem_total"] >= 0.9e9)
    if hv["temp_c"] is not None:
        add("temp", "Cooling", hv["temp_c"] < lim["max_temp_c"] - 8, "recommended", "A Pi that runs hot slows itself down.",
            f"{hv['temp_c']:.0f} °C now", "Add a fan or heatsink case", warn=hv["temp_c"] < lim["max_temp_c"])
    key_on = bool(CFG.get("access_hash") or CFG.get("access_key"))
    add("key", "Access key", key_on or CFG.get("host") in ("127.0.0.1", "localhost"), "recommended",
        "Other devices sign in with it; without one they cannot open Piquet.",
        "Set" if key_on else "Only this computer can open Piquet" if CFG.get("host") in ("127.0.0.1", "localhost")
        else "Not set: other devices are locked out.",
        "Set one under Devices, Access key", warn=True)
    ts = bool(shutil.which("tailscale")) or (WINDOWS and os.path.exists(os.path.join(os.environ.get("ProgramFiles", ""), "Tailscale")))
    add("tailscale", "Tailscale", ts, "optional", "Opens Piquet from your phone away from home without exposing it to the internet.",
        "Installed" if ts else "Not installed. Piquet still works at home, and briefs reach your phone anywhere through ntfy.",
        "winget install -e --id Tailscale.Tailscale" if WINDOWS else "brew install --cask tailscale" if MAC
        else "curl -fsSL https://tailscale.com/install.sh | sh", warn=True)
    # On standby nothing leaves the Pi, not even these checks (a page left open repeats them); while setup waits
    # for Start they run, since checking the connection and the clock is part of setting up.
    if net and not BW["block"] and (not standby() or setup_pending()):
        off = clock_offset()
        if off is not None:
            # Measured against a time source, the clock's real error decides; the system's sync flag no longer does.
            items[:] = [x for x in items if x["id"] != "clock"]
        add("clock", "Date and time", off is not None and abs(off) < 120, "required",
            "Briefs, alerts and schedules run on this machine's clock, and secure sites refuse a clock that is far out.",
            "Could not compare it with a time source." if off is None else
            f"Right to within {abs(off):.0f} seconds ({datetime.now(TZ):%a %d %b %H:%M} {TZ_NAME})." if abs(off) < 120 else
            f"{abs(off) / 60:.0f} minutes {'ahead' if off > 0 else 'behind'}.",
            "Settings, Time and language, Date and time: turn on Set time automatically, then Sync now" if WINDOWS
            else "System Settings, General, Date and Time: turn on Set time and date automatically" if MAC
            else "sudo timedatectl set-ntp true", warn=off is None)
        for iid, label, url, why in (
                ("net_gdelt", "GDELT", "https://data.gdeltproject.org/gdeltv2/lastupdate.txt", "World headlines every 15 minutes and story searches."),
                ("net_ntfy", "ntfy.sh", NTFY + "/v1/health", "Delivers pushes to your phone."),
                ("net_gnews", "Bing News", BING + "q=test&format=rss", "Your AO's local news and the near-me searches.")):
            ok, err = reach(url)
            add(iid, f"Reaches {label}", ok, "required" if iid != "net_gnews" else "recommended", why,
                "Answers" if ok else f"No answer: {err}", "Check the internet connection, DNS and any firewall")
    order = {"missing": 0, "warn": 1, "ok": 2, "off": 3}
    need = {"required": 0, "recommended": 1, "optional": 2}
    items.sort(key=lambda x: (order[x["state"]], need[x["need"]]))
    apps = {"android": "https://play.google.com/store/apps/details?id=io.heckel.ntfy",
            "fdroid": "https://f-droid.org/en/packages/io.heckel.ntfy/",
            "ios": "https://apps.apple.com/us/app/ntfy/id1625396347"}
    osname = os_release().get("PRETTY_NAME") or ("Windows " + platform_release() if WINDOWS else "macOS " + platform_release() if MAC else sys.platform)
    return {"items": items, "sudo": can_sudo() and not (WINDOWS or MAC), "os": osname,
            "ok": all(x["state"] == "ok" for x in items if x["need"] == "required"),
            "phone": dict(apps, qr_android=qr_svg(apps["android"]), qr_ios=qr_svg(apps["ios"]), lan=lan_url(),
                          qr_lan=qr_svg(lan_url()), dossiers=sum(1 for d in dossiers() if d["active"] and d["topic"]))}


def platform_release():
    try:
        import platform
        return platform.mac_ver()[0] if MAC else platform.release()
    except Exception:
        return ""


def autostart_windows():
    """True when a scheduled task named Piquet exists on this Windows machine."""
    from piquet.system import WIN_TASK  # imported when called: defined later
    try:
        return subprocess.run(["schtasks", "/Query", "/TN", WIN_TASK], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ================================================================ Settings: Words, Scoring, GDELT
# The word lists and the numbers that score and pace, set from the page. Words go to
# data/lexicon.local.json and numbers to config.local.json; both are the reader's and survive updates.
LEX_LABELS = {
    "categories": ("Categories", "What an event is about. Each word found adds to its category; the strongest two are what it is mainly about."),
    "triggers": ("Alert words", "Words that raise precedence on their own."),
    "interests": ("Ranked interests", "Topics you can rank or turn off under Priorities. They never change precedence."),
    "topics": ("Other priority topics", "Priority topics with no category of their own."),
    "incidents": ("Incident kinds", "How a theater's map sorts its incidents: the first kind whose words a story carries."),
}
TRIGGER_LABELS = {"tier1": "Flash words: the gravest events, such as a coup or a declaration of war",
                  "tier2": "Raise words: lift an event toward Immediate, such as killed or airstrike"}
# (key in config.json, label, low, high, step) for each number on the Scoring and GDELT tabs.
TUNE_SCORING = [
    ("levels.FLASH", "Points for Flash", 10, 200, 1), ("levels.IMMEDIATE", "Points for Immediate", 5, 150, 1),
    ("levels.PRIORITY", "Points for Priority", 1, 100, 1),
    ("cluster_threshold", "How alike reports must be to group as one event (0 to 1)", 0.1, 0.8, 0.01),
    ("title_only_threshold", "The same for headline-only reports (0 to 1)", 0.1, 0.9, 0.01),
    ("xref_min_weight", "How strongly two events must share names to be linked", 1, 20, 0.5),
    ("brief_min_sources", "Outlets a Routine event needs to make a brief", 1, 10, 1),
    ("bluf_items", "Events in the BLUF", 1, 15, 1), ("region_items", "Events per region in a brief", 1, 30, 1),
    ("analysis_window_hours", "Hours of news grouped into events", 6, 168, 1),
    ("fingerprints.same_text", "Fingerprints: likeness for the same article republished (0 to 1)", 0.8, 1, 0.01),
    ("fingerprints.near_copy", "Fingerprints: likeness for a near copy (0 to 1)", 0.5, 0.99, 0.01),
    ("fingerprints.heavy_reuse", "Fingerprints: likeness for heavy reuse (0 to 1)", 0.2, 0.9, 0.01),
    ("fingerprints.heavy_sentences", "Fingerprints: shared sentences for heavy reuse", 2, 20, 1),
    ("fingerprints.story_days", "Fingerprints: days apart two reports of the same story may be", 1, 14, 1),
    ("fingerprints.story_names", "Fingerprints: shared names for the same story", 1, 10, 1),
    ("fingerprints.common", "Fingerprints: articles a passage may appear in before it counts as stock wording", 5, 500, 1),
]
TUNE_GDELT = [
    ("gdelt.search_gap_seconds", "Seconds between searches", 6, 60, 1),
    ("gdelt.search_gap_after_refusal", "Seconds between searches after a refusal, easing back over the hour", 5, 120, 1),
    ("gdelt.search_cache_minutes", "Minutes a search's answer is reused", 0, 360, 5),
    ("gdelt.max_per_domain", "Headlines kept per outlet from each file or pull", 1, 20, 1),
    ("gdelt.max_per_file", "Headlines kept per file", 20, 1000, 10),
    ("gdelt.enrich_budget", "Full pages opened for headline-only reports, per pull", 0, 500, 5),
    ("topic_gdelt_max", "Results per topic search", 10, 250, 10), ("topic_hours", "Hours a topic search reaches back", 6, 168, 6),
    ("gdelt.terms_per_search", "Words in one search", 1, 16, 1),
    ("gdelt.refusal_cooldown_seconds", "Seconds of rest after a refusal, doubling each time", 30, 900, 30),
    ("gdelt.file_gap_seconds", "Seconds between catch-up files", 0, 120, 5),
]
# Network pacing (System, Configuration): how hard Piquet uses the line, all of it at once.
TUNE_NET = [
    ("requests_per_second", "Requests a second, at most", 0.5, 30, 0.5),
    ("max_kbps", "Download speed cap, KB/s (0 is no cap)", 0, 50000, 100),
    ("max_connections", "Connections open at once", 2, 48, 1),
    ("workers", "Sites read at once", 1, 32, 1),
    ("per_site_parallel", "Pages at once from one site", 1, 4, 1),
    ("timeout", "Seconds before a request gives up", 5, 60, 1),
]
TUNE_DEFAULTS = {"requests_per_second": 4, "max_kbps": 1000, "max_connections": 6, "workers": 4, "per_site_parallel": 1, "timeout": 15,
                 "gdelt.terms_per_search": 1, "gdelt.refusal_cooldown_seconds": 300, "gdelt.file_gap_seconds": 10,
                 "gdelt.search_gap_seconds": 8, "gdelt.search_gap_after_refusal": 20, "gdelt.search_cache_minutes": 60,
                 "gdelt.max_per_domain": 3, "gdelt.max_per_file": 250, "gdelt.enrich_budget": 150, "topic_gdelt_max": 100,
                 "topic_hours": 48, "cluster_threshold": 0.28, "title_only_threshold": 0.4, "xref_min_weight": 4.0,
                 "brief_min_sources": 2, "bluf_items": 6, "region_items": 10, "analysis_window_hours": 36,
                 "fingerprints.same_text": 0.95, "fingerprints.near_copy": 0.85, "fingerprints.heavy_reuse": 0.5,
                 "fingerprints.heavy_sentences": 4, "fingerprints.story_days": 3, "fingerprints.story_names": 2, "fingerprints.common": 30}
_CFG_SHIPPED = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))


def cfg_path_get(cfg, key, default=None):
    a, _, b = key.partition(".")
    return (cfg.get(a) or {}).get(b, default) if b else cfg.get(a, default)


def lexicon_view():
    own = {}
    try:
        with open(LEX_LOCAL, encoding="utf-8") as f:
            own = json.load(f)
    except (OSError, ValueError):
        pass
    names = dict(RANK_TOPICS)
    out = []
    for g in LEX_EDITABLE:
        label, about = LEX_LABELS[g]
        lists = [{"name": k, "label": TRIGGER_LABELS.get(k) if g == "triggers" else INCIDENT_LABELS.get(k, k) if g == "incidents" else names.get(k, k.capitalize()),
                  "terms": LEX[g][k], "own": k in (own.get(g) or {}),
                  "extra": len(cat_terms(k)) - len(LEX[g][k]) if g == "categories" else 0}
                 for k in LEX_BASE.get(g, {})]
        out.append({"group": g, "label": label, "about": about, "lists": lists})
    return {"groups": out, "note": LEX_BASE.get("_note", "")}


def lexicon_save(b):
    """One list from Settings, Words: its words, or null to put back the shipped ones."""
    g, name = b.get("group"), b.get("name")
    if g not in LEX_EDITABLE or name not in LEX_BASE.get(g, {}):
        raise ValueError("No such word list.")
    try:
        with open(LEX_LOCAL, encoding="utf-8") as f:
            own = json.load(f)
    except (OSError, ValueError):
        own = {}
    if b.get("terms") is None:
        (own.get(g) or {}).pop(name, None)
    else:
        terms = b["terms"].split(",") if isinstance(b["terms"], str) else b["terms"]
        terms = list(dict.fromkeys(clean(str(t))[:80] for t in terms if len(clean(str(t)).rstrip("*")) >= 2))[:400]
        if not terms:
            raise ValueError("A list needs at least one word. Reset it to put back the shipped words.")
        own.setdefault(g, {})[name] = terms
    os.makedirs(DATA, exist_ok=True)
    tmp = LEX_LOCAL + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(own, f, indent=2, ensure_ascii=False)
    os.replace(tmp, LEX_LOCAL)
    lex_apply()
    record("system", "words", "ok", f"Word list {name} {'reset' if b.get('terms') is None else 'saved'}")
    return lexicon_view()


def tune_view():
    row = lambda key, label, lo, hi, step: {"key": key, "label": label, "min": lo, "max": hi, "step": step,
                                            "value": cfg_path_get(CFG, key, TUNE_DEFAULTS.get(key)),
                                            "shipped": cfg_path_get(_CFG_SHIPPED, key, TUNE_DEFAULTS.get(key))}
    bonus = CFG.get("category_bonus", {})
    return {"scoring": [row(*x) for x in TUNE_SCORING], "gdelt": [row(*x) for x in TUNE_GDELT], "net": [row(*x) for x in TUNE_NET],
            "bonus": [{"key": k, "label": v, "value": bonus.get(k, 0), "shipped": _CFG_SHIPPED.get("category_bonus", {}).get(k, 0)}
                      for k, v in PRIORITIES if k in LEX["categories"]]}


def tune_save(b):
    """Numbers from Settings, Scoring or GDELT, checked against their ranges, written to
    config.local.json and used at once. reset: true puts back the shipped numbers for those keys."""
    allowed = {x[0]: x for x in TUNE_SCORING + TUNE_GDELT + TUNE_NET}
    path = os.path.join(ROOT, "config.local.json")
    try:
        with open(path, encoding="utf-8") as f:
            local = json.load(f)
    except (OSError, ValueError):
        local = {}
    vals = b.get("values") or {}
    if b.get("reset"):
        vals = {k: cfg_path_get(_CFG_SHIPPED, k, TUNE_DEFAULTS.get(k)) for k in vals if k in allowed}
        if "bonus" in b:
            b["bonus"] = dict(_CFG_SHIPPED.get("category_bonus", {}))
    changes = []
    for key, v in vals.items():
        if key not in allowed:
            continue
        _, _, lo, hi, step = allowed[key]
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{allowed[key][1]}: a number, please.")
        v = max(lo, min(hi, v))
        changes.append((key, int(round(v)) if float(step).is_integer() else round(v, 3)))
    lv = dict(CFG.get("levels", {}), **{k.split(".")[1]: v for k, v in changes if k.startswith("levels.")})
    if not lv.get("FLASH", 45) > lv.get("IMMEDIATE", 28) > lv.get("PRIORITY", 12):
        raise ValueError("Flash needs more points than Immediate, and Immediate more than Priority.")
    for key, v in changes:
        a, _, sub = key.partition(".")
        for cfg in (local, CFG):
            if sub:
                cfg[a] = dict(cfg.get(a) or {}, **{sub: v})
            else:
                cfg[a] = v
    if isinstance(b.get("bonus"), dict):
        # Zeros are kept: config.local.json merges over config.json, so a missing one would bring Piquet's back.
        bonus = dict(CFG.get("category_bonus") or {}, **{k: max(0, min(20, as_int(v, 0))) for k, v in b["bonus"].items()
                                                         if k in LEX["categories"]})
        local["category_bonus"], CFG["category_bonus"] = dict(bonus), bonus
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(local, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    record("system", "tuning", "ok", "Scoring and GDELT numbers saved")
    return tune_view()


def usage_view(u=None):
    """usage_view with each setting read once (kv_memo)."""
    with kv_memo():
        return _usage_view_raw(u)


def _usage_view_raw(u=None):
    from piquet.system import usage_estimate, usage_pace  # imported when called: defined later
    from piquet.traces import reread_choices  # imported when called: defined later
    u = u or usage_cfg()
    p = profile()
    est = usage_estimate(u, p)
    since = time.time() - 30 * 86400
    measured = Counter()
    for r in kv_get("usage_runs", []) or []:
        if r["t"] >= since and r.get("m") == 2:
            measured[r["task"]] += r["bytes"]
    for k, v in (kv_get("usage_kinds", {}) or {}).items():
        if k >= datetime.fromtimestamp(since, TZ).strftime("%Y-%m-%d"):
            for kind, n in v.items():
                if kind != "pull":
                    measured[kind] += n
    days = kv_get("usage_days", {}) or {}
    today = datetime.now(TZ).date()
    last30 = [{"day": d, "gb": round(days.get(d, 0) / 1e9, 3)}
              for d in ((today - timedelta(days=i)).isoformat() for i in range(29, -1, -1))]
    presets, mode = {}, usage_mode(u)
    for k, (label, pre) in USAGE_PRESETS.items():
        pu = usage_clean(pre, u)
        presets[k] = {"label": label, "gb": usage_estimate(pu, p)["total_gb"], "cfg": pu}
    return {"cfg": u, **est, "mode": mode, "full_days_choices": FULL_DAYS, "gdelt_hours_choices": GDELT_HOURS, "measured_gb": {k: round(v / 1e9, 2) for k, v in measured.items()},
            "days": last30, "month_gb": round(month_used() / 1e9, 2), "over": over_budget(), "pace": usage_pace(),
            "pull_briefs": pull_briefs_view(u),
            "whole_machine": net_bytes() is not None, "brief_times": brief_times(),
            "regions": sorted(set(p.get("regions") or []) | ({home_region(p)} - {None})),
            "choices": EVERY_CHOICES, "presets": presets, "reread": reread_choices(u)}


def event_payload(r, p):
    out = dict(r, you=tailor(r, p, PICTURE.get("hay", {}).get(r["id"], "")),
               spark=spark(r["members"], time.time(), 18, 2 * 3600))
    # Related events: those whose reports match this one's in the fingerprint store first, closest level first,
    # then the shared-names links analysis makes, never twice. Each report says what it is to the others.
    try:
        from piquet.fingerprints import fp_event_view
        fv = fp_event_view(r, (PICTURE.get("index"), PICTURE.get("pindex")))
    except Exception as e:
        log(f"fingerprints for event {r.get('id')}: {e}")
        fv = {"roles": {}, "related": []}
    seen = {x["id"] for x in fv["related"]}
    out["related"] = fv["related"] + [x for x in r.get("related") or [] if x["id"] not in seen]
    out["members"] = [dict(m, fp=fv["roles"][m["id"]]) if m.get("id") in fv["roles"] else m for m in r["members"]]
    return out


def event_check(eid, what):
    """On demand for one event. 'who': one GDELT search for other outlets covering it.
    'reports': the full text of its headline-only reports. Returns (status, body)."""
    r = PICTURE.get("index", {}).get(eid)
    if not r:
        return 404, {"error": "That event has aged out of the window."}
    ids = {m["id"] for m in r["members"]}
    b0 = METER["bytes"]
    if what == "who":
        # Search words come from the headline. Entities can be an outlet's own name or ad text.
        hl = r["headline"].lower()
        outlets = {m["source"].lower() for m in r["members"]}
        keys = [w for w in dict.fromkeys(r["entities"] + r["terms"])
                if len(w) > 2 and w.lower() in hl and w.lower() not in outlets]
        if len(keys) < 2:
            keys += [w for w in re.findall(r"[A-Za-z][\w'-]{4,}", r["headline"]) if w not in keys]
        words = keys[:3]
        if not words:
            return 400, {"error": "This headline has no words to search for."}
        keys = [w.lower() for w in keys[:8]]
        by, found = revolver(words, 72, every=True)
        if by is None:
            return 429, {"error": "No search service answered. Try again in a few minutes."}
        arts = []
        if by == "gnews":
            arts = [dict(a, extra={"via": "event"}) for a in found if sum(k in a["title"].lower() for k in keys) >= min(2, len(keys))]
            found = []
        for g in found:
            u = canon(g.get("url", ""))
            h, title = host_of(u), clean(g.get("title", ""))
            # Keep only headlines that share at least two of this event's key words.
            if not u.startswith("http") or blocked(h) or sum(k in title.lower() for k in keys) < min(2, len(keys)):
                continue
            try:
                ts = datetime.strptime(g.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
            except ValueError:
                continue
            s = REG.for_host(h) or {"name": base_domain(h), "tier": 3}
            arts.append({"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u, "source": s["name"],
                         "title": title, "descr": "", "lede": title, "body": "", "section": "",
                         "published": ts, "fetched": 0, "est": 0, "tier": s.get("tier", 3),
                         "extra": {"via": "event"}})
    elif what == "reports":
        todo = [m for m in r["members"] if m.get("title_only")][:CFG.get("event_fetch_max", 25)]
        with ThreadPoolExecutor(max_workers=8) as ex:
            arts = list(ex.map(full_text, todo))
    else:
        return 400, {"error": "what is who or reports"}
    with db() as c:
        before = c.total_changes
        save_articles(c, arts, replace=what == "reports")
        added = c.total_changes - before
    used = METER["bytes"] - b0
    if not WORK.acquire(timeout=10):
        return 409, {"error": f"Saved {added} reports. They show once the current update finishes ({STATE['busy']})."}
    try:
        analyze()
    finally:
        WORK.release()
    new = next((x for x in PICTURE["clusters"] if ids & {m["id"] for m in x["members"]}), None)
    if not new:
        return 404, {"error": "The event changed shape after the update. Open it again from the list."}
    return 200, dict(event_payload(new, profile()), checked=what, added=added, mb=round(used / 1e6, 2))


# What this file adds, for `from piquet.settings import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
