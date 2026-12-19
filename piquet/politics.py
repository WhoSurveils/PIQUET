"""Politics, elections and the calendar: Congress, the courts, the White House, agencies and the statehouses
the reader picks; the general election's results from AP; and what is coming up on the Politics, War Room
and Groups pages.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import html, json, math, os, re, threading, time
from piquet.core import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ politics
# Congress, the courts, the White House and agencies, and the statehouses the reader picks.
# Every state has a statehouse newsroom with a feed (most are States Newsroom papers) and a
# supreme court whose opinions CourtListener publishes. Filters keep it to what the reader asked for.

POL_STATES = {
    "Alabama": ("alabamareflector.com", "Alabama Reflector", "ala"), "Alaska": ("alaskabeacon.com", "Alaska Beacon", "alaska"),
    "Arizona": ("azmirror.com", "Arizona Mirror", "ariz"), "Arkansas": ("arkansasadvocate.com", "Arkansas Advocate", "ark"),
    "California": ("calmatters.org", "CalMatters", "cal"), "Colorado": ("coloradonewsline.com", "Colorado Newsline", "colo"),
    "Connecticut": ("ctmirror.org", "CT Mirror", "conn"), "Delaware": ("spotlightdelaware.org", "Spotlight Delaware", "del"),
    "Florida": ("floridaphoenix.com", "Florida Phoenix", "fla"), "Georgia": ("georgiarecorder.com", "Georgia Recorder", "ga"),
    "Hawaii": ("civilbeat.org", "Honolulu Civil Beat", "haw"), "Idaho": ("idahocapitalsun.com", "Idaho Capital Sun", "idaho"),
    "Illinois": ("capitolnewsillinois.com", "Capitol News Illinois", "ill"),
    "Indiana": ("indianacapitalchronicle.com", "Indiana Capital Chronicle", "ind"),
    "Iowa": ("iowacapitaldispatch.com", "Iowa Capital Dispatch", "iowa"), "Kansas": ("kansasreflector.com", "Kansas Reflector", "kan"),
    "Kentucky": ("kentuckylantern.com", "Kentucky Lantern", "ky"), "Louisiana": ("lailluminator.com", "Louisiana Illuminator", "la"),
    "Maine": ("mainemorningstar.com", "Maine Morning Star", "me"), "Maryland": ("marylandmatters.org", "Maryland Matters", "md"),
    "Massachusetts": ("commonwealthbeacon.org", "CommonWealth Beacon", "mass"),
    "Michigan": ("michiganadvance.com", "Michigan Advance", "mich"), "Minnesota": ("minnesotareformer.com", "Minnesota Reformer", "minn"),
    "Mississippi": ("mississippitoday.org", "Mississippi Today", "miss"),
    "Missouri": ("missouriindependent.com", "Missouri Independent", "mo"), "Montana": ("dailymontanan.com", "Daily Montanan", "mont"),
    "Nebraska": ("nebraskaexaminer.com", "Nebraska Examiner", "neb"), "Nevada": ("nevadacurrent.com", "Nevada Current", "nev"),
    "New Hampshire": ("newhampshirebulletin.com", "New Hampshire Bulletin", "nh"),
    "New Jersey": ("newjerseymonitor.com", "New Jersey Monitor", "nj"), "New Mexico": ("sourcenm.com", "Source NM", "nm"),
    "New York": ("nysfocus.com", "New York Focus", "ny"), "North Carolina": ("ncnewsline.com", "NC Newsline", "nc"),
    "North Dakota": ("northdakotamonitor.com", "North Dakota Monitor", "nd"),
    "Ohio": ("ohiocapitaljournal.com", "Ohio Capital Journal", "ohio"), "Oklahoma": ("oklahomavoice.com", "Oklahoma Voice", "okla"),
    "Oregon": ("oregoncapitalchronicle.com", "Oregon Capital Chronicle", "or"),
    "Pennsylvania": ("penncapital-star.com", "Pennsylvania Capital-Star", "pa"),
    "Rhode Island": ("rhodeislandcurrent.com", "Rhode Island Current", "ri"),
    "South Carolina": ("scdailygazette.com", "SC Daily Gazette", "sc"),
    "South Dakota": ("southdakotasearchlight.com", "South Dakota Searchlight", "sd"),
    "Tennessee": ("tennesseelookout.com", "Tennessee Lookout", "tenn"), "Texas": ("texastribune.org", "Texas Tribune", "tex"),
    "Utah": ("utahnewsdispatch.com", "Utah News Dispatch", "utah"), "Vermont": ("vtdigger.org", "VTDigger", "vt"),
    "Virginia": ("virginiamercury.com", "Virginia Mercury", "va"),
    "Washington": ("washingtonstatestandard.com", "Washington State Standard", "wash"),
    "West Virginia": ("westvirginiawatch.com", "West Virginia Watch", "wva"),
    "Wisconsin": ("wisconsinexaminer.com", "Wisconsin Examiner", "wis"), "Wyoming": ("wyofile.com", "WyoFile", "wyo"),
}
# National political desks, by domain: the feeds read when the Politics page is on.
POL_NATIONAL = {
    "politico.com": ["https://rss.politico.com/politics-news.xml", "https://rss.politico.com/congress.xml"],
    "thehill.com": ["https://thehill.com/homenews/senate/feed/", "https://thehill.com/homenews/house/feed/",
                    "https://thehill.com/homenews/campaign/feed/", "https://thehill.com/regulation/court-battles/feed/"],
    "rollcall.com": ["https://rollcall.com/feed/", "https://rollcall.com/section/campaigns/feed/"],
    "npr.org": ["https://feeds.npr.org/1014/rss.xml", "https://feeds.npr.org/139482413/rss.xml"],
}
POL_EXTRA = [  # political outlets Piquet does not otherwise crawl
    {"name": "SCOTUSblog", "country": "US", "owner": "private", "domains": ["scotusblog.com"],
     "feeds": ["https://www.scotusblog.com/feed/"]},
    {"name": "Stateline", "country": "US", "owner": "nonprofit (States Newsroom)", "domains": ["stateline.org"],
     "feeds": ["https://stateline.org/feed/"]},
    {"name": "Ballotpedia News", "country": "US", "owner": "nonprofit (Lucy Burns Institute)", "domains": ["news.ballotpedia.org"],
     "feeds": ["https://news.ballotpedia.org/feed/"]},
]
FED_COURTS = ["scotus", "ca1", "ca2", "ca3", "ca4", "ca5", "ca6", "ca7", "ca8", "ca9", "ca10", "ca11", "cadc"]
POL_KINDS = {
    "bills": ("Bills and laws", ["bill", "bills", "legislation", "legislature", "legislative", "lawmakers", "signed into law",
                                 "signs into law", "signs bill", "signed a bill", "veto", "vetoes", "vetoed", "veto override",
                                 "General Assembly", "statehouse", "state senate", "passed the House", "passed the Senate",
                                 "House passes", "Senate passes", "House votes", "Senate votes", "floor vote", "public law",
                                 "Congress passes", "spending bill", "special session"]),
    "rulings": ("Court rulings", ["ruling", "ruled", "rules that", "judge", "justices", "Supreme Court", "appeals court",
                                  "court of appeals", "federal court", "injunction", "upheld", "upholds", "struck down",
                                  "strikes down", "overturned", "overturns", "unconstitutional", "certiorari", "lawsuit",
                                  "sued", "sues"]),
    "executive": ("Executive orders and rules", ["executive order", "executive orders", "proclamation", "presidential memorandum",
                                                 "final rule", "proposed rule", "rulemaking", "new regulation", "new regulations",
                                                 "governor signs", "governor issues", "emergency order", "executive action",
                                                 "directive", "pardon", "pardons", "pardoned"]),
    "charges": ("Indictments and charges", ["indicted", "indictment", "indictments", "charged with", "faces charges",
                                            "grand jury", "pleaded guilty", "pleads guilty", "pleaded not guilty", "arraigned",
                                            "convicted", "sentenced", "prosecutors", "charges against"]),
    "elections": ("Elections and voting", ["election", "elections", "ballot", "ballots", "voters", "voting", "primary",
                                           "primaries", "runoff", "redistricting", "candidate", "candidates", "recount",
                                           "midterm", "midterms", "gubernatorial", "Senate race", "House race", "polls show"]),
    # Races and the people in them: debates, nominations, endorsements, polls, calls and concessions.
    "campaigns": ("Campaigns and races", ["debate", "debates", "debated", "debating", "campaign", "campaigns", "campaigning",
                                          "campaign trail", "campaign ad*", "nominee", "nominees", "nomination", "incumbent*",
                                          "challenger*", "endorse*", "concede*", "conceded", "concession", "victory speech",
                                          "running mate", "Senate race", "House race", "governor's race", "gubernatorial",
                                          "congressional race", "congressional district", "race for", "race to", "swing district*",
                                          "battleground*", "toss-up", "polls show", "poll shows", "new poll", "polling", "projected winner",
                                          "wins reelection", "won reelection", "wins re-election", "defeats", "defeated", "unseat*",
                                          "flips", "flipped", "seat", "AP calls", "declared the winner", "town hall", "stump speech*"]),
}
POL_TOPICS = {
    "firearms": ("Firearms", ["gun law*", "gun control", "gun rights", "gun owners", "guns", "firearm*", "Second Amendment",
                              "2nd Amendment", "concealed carry", "permitless carry", "constitutional carry", "assault weapon*",
                              "red flag law*", "ammunition", "suppressor*", "ATF", "ghost gun*", "background check*",
                              "bump stock*", "handgun*", "AR-15"]),
    "surveillance": ("Surveillance and privacy", ["surveillance", "FISA", "Section 702", "facial recognition",
                                                  "license plate reader*", "Flock Safety", "Flock camera*", "privacy law*",
                                                  "data privacy", "data broker*", "spyware", "geofence", "wiretap*",
                                                  "encryption", "warrantless"]),
    "speech": ("Speech, online and tech", ["free speech", "First Amendment", "censorship", "Section 230", "social media",
                                           "age verification", "artificial intelligence", "AI", "TikTok", "online safety",
                                           "misinformation", "deepfake*", "Big Tech"]),
    "religion": ("Religious liberty", ["religious liberty", "religious freedom", "Ten Commandments", "school prayer",
                                       "chaplain*", "faith-based", "conscience protection*", "churches", "religious exemption*"]),
    "immigration": ("Immigration and border", ["immigration", "immigrant*", "border", "asylum", "deport*", "ICE", "visa",
                                               "visas", "migrant*", "sanctuary", "birthright citizenship", "refugee*"]),
    "abortion": ("Abortion and family", ["abortion*", "Roe", "pro-life", "pro-choice", "IVF", "Planned Parenthood",
                                         "heartbeat law", "mifepristone", "parental rights"]),
    "taxes": ("Taxes, budget and spending", ["tax cut*", "tax increase*", "taxes", "income tax", "property tax*", "budget",
                                             "spending bill", "appropriation*", "debt ceiling", "government shutdown",
                                             "deficit", "tariff*"]),
    "education": ("Education and schools", ["school board*", "schools", "public school*", "education", "teachers",
                                            "school choice", "voucher*", "curriculum", "universities", "college tuition",
                                            "student loan*"]),
    "policing": ("Policing and crime law", ["police", "policing", "law enforcement", "sheriff*", "bail reform", "cash bail",
                                            "sentencing", "prison*", "death penalty", "execution", "fentanyl"]),
    "health": ("Health care", ["health care", "healthcare", "Medicaid", "Medicare", "Affordable Care Act", "Obamacare",
                               "health insurance", "hospital*", "vaccine*", "drug prices", "prescription drug*"]),
    "energy": ("Energy, land and environment", ["energy", "oil and gas", "pipeline*", "coal", "nuclear power", "solar",
                                                "wind farm*", "EPA", "climate", "water rights", "public lands", "data center*",
                                                "electric rates", "power grid"]),
    "labor": ("Jobs, labor and business", ["union*", "minimum wage", "labor law*", "workers", "small business*", "antitrust",
                                           "layoffs", "jobs report"]),
}
NATIONAL_TERMS = ["Congress", "congressional", "Senate", "senator*", "House of Representatives", "House Speaker",
                  "Speaker", "Supreme Court", "White House", "president*", "federal", "administration",
                  "Justice Department", "Department of", "Capitol Hill", "appeals court", "U.S. House",
                  "U.S. Senate", "Pentagon", "Cabinet", "Senate race", "House race", "Senate seat", "House seat",
                  "congressional district", "for Congress", "Senate candidate*", "House candidate*", "Senate nominee", "Rep.", "Sen."]
STATE_GOV_TERMS = ["legislature", "legislat*", "lawmaker*", "General Assembly", "statehouse", "state house",
                   "state senate", "state rep*", "state sen*", "governor*", "Gov.", "attorney general",
                   "secretary of state", "state supreme court", "supreme court", "county commission*",
                   "city council", "state law", "state board"]
_POL_RX = {}


class TermMatch:
    """Words match in any case. Acronyms (ICE, ATF, AI, EPA) match only in capitals, so 'ice'
    on the roads and 'said' are not news about immigration or AI."""

    def __init__(self, terms):
        from piquet.analysis import compile_terms  # imported when called: defined later
        caps = [t for t in terms if t.isupper() and len(t) <= 6]
        rest = [t for t in terms if t not in caps]
        self.ci = compile_terms(rest) if rest else None
        self.cs = re.compile(r"\b(?:" + "|".join(map(re.escape, caps)) + r")\b") if caps else None

    def search(self, text):
        return (self.ci and self.ci.search(text)) or (self.cs and self.cs.search(text))

    def finditer(self, text):
        return [m for rx in (self.ci, self.cs) if rx for m in rx.finditer(text)]


def shared_words():
    """Words many faiths or many sports use alike (interests.json "shared"), as lower-case stems."""
    x = interests()
    return {w.lower().rstrip("*").strip() for k in ("religion", "sports") for w in (x.get(k, {}).get("shared") or [])}


class PickMatch:
    """A pick's words, some of them shared with other faiths or sports (archbishop, diocese, playoffs).
    A text is about the pick only when it names one of the pick's own words (Catholic, Vatican, Pope
    Leo): a Greek Orthodox archbishop is not Catholic news. A pick with no words of its own counts its
    shared ones. .any finds candidates by every word, shared ones too."""

    def __init__(self, terms):
        sh = shared_words()
        own = [t for t in terms if t.lower().rstrip("*").strip() not in sh]
        self.any = TermMatch(terms)
        self.own = TermMatch(own) if own and len(own) < len(terms) else None

    def search(self, text):
        return (self.own or self.any).search(text)

    def named(self, r, hay=""):
        """How plainly an event names the pick, as named_in scores it, by its own words. A shared word
        plain in the headline counts as a mention when its own words are in the reports' text."""
        from piquet.notify import named_in  # imported when called: defined later
        if self.own is None:
            return named_in(self.any, r)
        n = named_in(self.own, r)
        if n < 1 and named_in(self.any, r) == 2 and self.own.search(hay or " ".join(
                m["title"] + " " + (m.get("lede") or "") for m in r["members"])):
            n = 1
        return n


def pol_rx(key):
    """Matchers for the politics filters, built on first use."""
    if not _POL_RX:
        _POL_RX.update({"national": TermMatch(NATIONAL_TERMS), "stategov": TermMatch(STATE_GOV_TERMS),
                        **{"k:" + k: TermMatch(v[1]) for k, v in POL_KINDS.items()},
                        **{"t:" + k: TermMatch(v[1]) for k, v in POL_TOPICS.items()}})
    return _POL_RX[key]


def pol_focus(r):
    """What an event is about: its headline and its first few reports. Searching all thirty
    reports finds a stray 'judge' or 'ballot' in nearly everything."""
    return " ".join([r["headline"]] + [m["title"] + " " + (m.get("lede") or "")[:300] for m in r["members"][:4]])


def us_event(r):
    """An American story: it names the United States, or most of its outlets are American."""
    if "United States" in (r.get("countries") or [])[:3]:
        return True
    cov = (r.get("coverage") or {}).get("country") or {}
    total = sum(cov.values())
    return not r.get("countries") and total and cov.get("US", 0) / total >= 0.5


def pol_cfg(p=None):
    """The Politics page settings: national and/or states, kinds of action, subjects, own words, the
    political leans whose outlets are read, the desks (House, Senate and the rest) and the flags.
    Empty kinds, topics or desks means all of them."""
    from piquet.analysis import profile  # imported when called: defined later
    p = p or profile()
    c = dict({"national": True, "states": [p["state"]] if p.get("state") in POL_STATES else [],
              "kinds": [], "topics": [], "words": "", "leans": [], "lean_only": False, "desks": [], "flags": []},
             **(p.get("politics") or {}))
    c["states"] = [x for x in c["states"] if x in POL_STATES]
    c["kinds"] = [x for x in c["kinds"] if x in POL_KINDS]
    c["topics"] = [x for x in c["topics"] if x in POL_TOPICS]
    c["leans"] = [x for x in c["leans"] if x in leans()]
    c["desks"] = [x for x in c["desks"] if x in desks()]
    c["flags"] = [f for f in c["flags"] if isinstance(f, dict) and (f.get("text") or "").strip()]
    return c


# ---------------------------------------------------------------- religion, sports and political leans
# The Religion and Sports pages and the Politics page's leans and desks come from interests.json:
# what each pick reads (its outlets join the crawl whatever the region setting; outlets already
# crawled are only tagged, never read twice) and the words that tag an event with it.

_INT = {"at": 0, "data": {}}
INTEREST_SCOPES = {"religion": ("global", "local"), "sports": ("national", "international", "local")}
INTEREST_FETCH = 12  # full articles a pick's search fetches a run; the rest keep their headline


def interests():
    """interests.json, read again whenever it changes on disk."""
    path = os.path.join(FACTS, "interests.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    if mt != _INT["at"]:
        try:
            with open(path, encoding="utf-8") as f:
                _INT["data"] = json.load(f)
        except ValueError as e:
            log(f"interests.json could not be read, keeping the last good copy: {e}")
        _INT["at"] = mt
    return _INT["data"]


def faiths():
    return interests().get("religion", {}).get("faiths", {})


def sports_list():
    return interests().get("sports", {}).get("sports", {})


def leans():
    return interests().get("politics", {}).get("leans", {})


def desks():
    return interests().get("politics", {}).get("desks", {})


def interest_cfg(kind, p=None):
    """The Religion or Sports page settings: the picks, the scopes (global and local; national,
    international and local) and the reader's own words."""
    from piquet.analysis import profile  # imported when called: defined later
    p = p or profile()
    key, cat, default = ("faiths", faiths(), ["global"]) if kind == "religion" else ("sports", sports_list(), ["national"])
    c = dict({key: [], "scope": default, "words": ""}, **(p.get(kind) or {}))
    c[key] = [x for x in c[key] if x in cat]
    c["scope"] = [x for x in c["scope"] if x in INTEREST_SCOPES[kind]] or default
    return c


def interest_picks(kind, p=None):
    """(key, catalog entry) for each pick on the Religion or Sports page."""
    c = interest_cfg(kind, p)
    cat = faiths() if kind == "religion" else sports_list()
    return [(k, cat[k]) for k in c["faiths" if kind == "religion" else "sports"]]


def interest_src(x, **tags):
    """A catalog entry as a source record."""
    d = x["domain"].lower().removeprefix("www.")
    s = {"name": x["name"], "country": x.get("country") or guess_cc(d), "owner": x.get("owner") or "unlisted",
         "domains": [d], "seeds": [f"https://{d}/"], "tier": 1, "max_articles": 10, **tags}
    if x.get("feed"):
        s["feeds"] = [x["feed"]]
    if x.get("chrome"):
        s["chrome"] = True
    return s


def interest_sources(p=None):
    """Sources the Religion and Sports picks and the Politics leans add to the crawl. A scope of
    local only adds none: those searches go through Bing News for the reader's AO."""
    from piquet.analysis import profile  # imported when called: defined later
    from piquet.pages import enabled_modules  # imported when called: defined later
    p = p or profile()
    mods, out = enabled_modules(p), []
    if "religion" in mods:
        c = interest_cfg("religion", p)
        if c["faiths"] and "global" in c["scope"]:
            out += [interest_src(x, interest="religion", tags=["religion"]) for x in interests()["religion"].get("general", [])]
            for k, f in interest_picks("religion", p):
                out += [interest_src(x, interest="religion", tags=["religion:" + k]) for x in f.get("sources", [])]
    if "sports" in mods:
        c = interest_cfg("sports", p)
        sc = set(c["scope"]) - {"local"}
        if c["sports"] and sc:
            out += [interest_src(x, interest="sports", tags=["sports"]) for x in interests()["sports"].get("general", [])
                    if sc & set(x.get("scope") or ["national"])]
            for k, sp in interest_picks("sports", p):
                out += [interest_src(x, interest="sports", tags=["sports:" + k]) for x in sp.get("sources", [])
                        if sc & set(x.get("scope") or ["national"])]
    if "politics" in mods:
        for k in pol_cfg(p)["leans"]:
            out += [interest_src(x, interest="politics", lean=k, tags=["lean:" + k]) for x in leans()[k].get("sources", [])]
    return out


def lean_domains():
    """Every outlet in a lean list, by domain, so any event's coverage can be read by lean whether or
    not the reader picked that lean. An outlet in two lists counts for the first."""
    out = {}
    for k, v in leans().items():
        for x in v.get("sources", []):
            out.setdefault(x["domain"].lower().removeprefix("www."), k)
    return out


BILL_RX = re.compile(r"^\s*(h\.?\s*r|s|h\.?\s*res|s\.?\s*res|h\.?\s*j\.?\s*res|s\.?\s*j\.?\s*res|h\.?\s*con\.?\s*res|"
                     r"s\.?\s*con\.?\s*res)\.?\s*(\d{1,5})\s*$", re.I)


def flag_terms(text):
    """The ways a story writes a flag. A bill number is written H.R. 1234, HR 1234 or H.R.1234."""
    m = BILL_RX.match(text)
    if not m:
        return [text.strip()]
    parts = re.findall(r"res|con|[a-z]", m.group(1).lower())
    up = [x.upper() if len(x) == 1 else x.title() for x in parts]
    num = m.group(2)
    return list(dict.fromkeys([".".join(up) + ". " + num, ".".join(up) + "." + num, "".join(up) + " " + num,
                               ". ".join(up) + ". " + num]))


def interest_topics(p=None):
    """Event tags for the picks: 'Religion: Catholic', 'Sports: Soccer', the local searches, and each
    legislation flag. analyze() tags every event whose headline or lede names one."""
    from piquet.analysis import profile  # imported when called: defined later
    from piquet.pages import enabled_modules  # imported when called: defined later
    p = p or profile()
    mods, out = enabled_modules(p), {}
    for kind in ("religion", "sports"):
        if kind not in mods:
            continue
        c = interest_cfg(kind, p)
        for k, x in interest_picks(kind, p):
            label = "Religion" if kind == "religion" else "Sports"
            if kind == "religion":
                terms = x.get("terms", []) if "global" in c["scope"] else []
            else:
                terms = (x.get("national", []) if "national" in c["scope"] else []) + \
                        (x.get("international", []) if "international" in c["scope"] else [])
            if terms:
                out[f"{label}: {x['name']}"] = terms
            if "local" in c["scope"]:
                out[f"{label}: {x['name']} (local)"] = list(x.get("local", [])) + list(x.get("terms", x.get("national", [])))
        words = [w.strip() for w in (c.get("words") or "").split(",") if w.strip()]
        if words:
            out[f"{'Religion' if kind == 'religion' else 'Sports'}: your words"] = words
    if "politics" in mods:
        for f in pol_cfg(p)["flags"]:
            out["Flag: " + f["text"].strip()] = flag_terms(f["text"])
    return out


def pol_sources(p=None):
    """Sources the Politics page adds to the crawl: a newsroom for each state picked, and the
    national desks' politics feeds. Always crawled, whatever the region setting."""
    from piquet.pages import enabled_modules  # imported when called: defined later
    if "politics" not in enabled_modules(p):
        return [], {}
    c = pol_cfg(p)
    out = []
    for st in c["states"]:
        d, name, _ = POL_STATES[st]
        out.append({"name": name, "country": "US", "owner": "nonprofit (statehouse)", "domains": [d],
                    "seeds": [f"https://{d}/"], "feeds": [f"https://{d}/feed/"], "tier": 1, "max_articles": 10,
                    "politics": st})
    if c["national"]:
        out += [dict(x, tier=1, seeds=[f"https://{x['domains'][0]}/"], max_articles=10, politics="national") for x in POL_EXTRA]
    nat = {d: list(v) for d, v in POL_NATIONAL.items()} if c["national"] else {}
    # A desk the reader picked (House, Senate, White House) adds its outlets' desk feeds. Congress.gov's
    # floor feeds are official records, read by politics_cycle instead.
    for k in c["desks"]:
        for fu in desks()[k].get("feeds", []):
            h = host_of(fu)
            if not h.endswith("congress.gov") and fu not in nat.setdefault(base_domain(h), []):
                nat[base_domain(h)].append(fu)
    return out, nat


def politics_cycle():
    """Official records for the Politics page: court opinions (Supreme Court, federal appeals
    courts, and each picked state's supreme court), presidential documents and significant rules
    from the Federal Register, new public laws and bills sent to the President. Kept 60 days."""
    from piquet.briefs import first_sentence  # imported when called: defined later
    c = pol_cfg()
    jobs = []
    if c["national"]:
        jobs += [(f"https://www.courtlistener.com/feed/court/{ct}/", "rulings", "national",
                  "Supreme Court" if ct == "scotus" else "Federal appeals court") for ct in FED_COURTS]
        jobs += [("https://www.govinfo.gov/rss/plaw.xml", "bills", "national", "Public law"),
                 ("https://www.congress.gov/rss/presented-to-president.xml", "bills", "national", "Sent to the President")]
        for k in c["desks"]:
            jobs += [(fu, "bills", "national", f"{desks()[k]['name']} floor", k)
                     for fu in desks()[k].get("feeds", []) if host_of(fu).endswith("congress.gov")]
    for st in c["states"]:
        jobs.append((f"https://www.courtlistener.com/feed/court/{POL_STATES[st][2]}/", "rulings", st, f"{st} Supreme Court"))
    docs = {d["url"]: d for d in kv_get("pol_docs", []) or []}
    # Courts publish in batches and some states lag by weeks, so records are kept 60 days.
    cut = time.time() - 60 * 86400

    def one(job):
        url, kind, scope, label, desk = (job + (None,))[:5]
        try:
            items, _ = fetch_feed(url)
        except Exception as e:
            log(f"politics {label}: {e}")
            return []
        return [dict({"url": e["url"], "title": e["title"], "ts": e["ts"] or time.time(), "kind": kind, "scope": scope,
                      "source": label, "summary": first_sentence(e["descr"] or e["body"] or "", 400)},
                     **({"desk": desk} if desk else {})) for e in items]
    with ThreadPoolExecutor(max_workers=6) as ex:
        for got in ex.map(one, jobs):
            for d in got:
                docs.setdefault(d["url"], d)
    if c["national"]:
        q = ("https://www.federalregister.gov/api/v1/documents.json?per_page=60&order=newest"
             "&conditions%5Btype%5D%5B%5D=PRESDOCU&conditions%5Btype%5D%5B%5D=RULE&conditions%5Btype%5D%5B%5D=PRORULE"
             "&conditions%5Bsignificant%5D=1&fields%5B%5D=title&fields%5B%5D=html_url&fields%5B%5D=publication_date"
             "&fields%5B%5D=abstract&fields%5B%5D=type&fields%5B%5D=subtype&fields%5B%5D=agencies")
        for q2 in (q, q.replace("&conditions%5Bsignificant%5D=1", "").replace(
                "&conditions%5Btype%5D%5B%5D=RULE&conditions%5Btype%5D%5B%5D=PRORULE", "")):
            try:
                _, txt = fetch(q2)
                for r in json.loads(txt).get("results", []):
                    ag = ", ".join(a.get("name", "") for a in (r.get("agencies") or [])[:2] if a.get("name"))
                    docs.setdefault(r["html_url"], {
                        "url": r["html_url"], "title": r["title"], "kind": "executive", "scope": "national",
                        "ts": datetime.fromisoformat(r["publication_date"]).replace(hour=12, tzinfo=TZ).timestamp(),
                        "source": "Federal Register: " + (r.get("subtype") or r.get("type") or "") + (f" ({ag})" if ag else ""),
                        "summary": first_sentence(r.get("abstract") or "", 400)})
            except Exception as e:
                log(f"politics Federal Register: {e}")
    keep = sorted((d for d in docs.values() if d["ts"] >= cut), key=lambda d: -d["ts"])[:1500]
    kv_set("pol_docs", keep)
    log(f"politics: {len(keep)} official records from {len(jobs) + 2 * c['national']} feeds")
    return len(keep)


def pol_subject(low, c):
    """Subjects the text names, or None when the reader picked subjects or words and it names none."""
    from piquet.analysis import compile_terms  # imported when called: defined later
    topics = [k for k in POL_TOPICS if pol_rx("t:" + k).search(low)]
    words = [w.strip() for w in (c.get("words") or "").split(",") if w.strip()]
    hit_words = bool(words) and bool(compile_terms(words).search(low))
    if c["topics"] or words:
        if not (set(topics) & set(c["topics"]) or hit_words):
            return None
    return topics


def pol_match(text, c, scope_hint=None, us=True):
    """Which picked scopes, kinds and subjects a piece of text matches, or None when it misses
    a filter the reader set. scope_hint: 'national' or a state, when the source already says.
    us: the story is American, which a national or state match needs."""
    low = " " + text + " "
    scopes = []
    if scope_hint == "national" and c["national"]:
        scopes.append(scope_hint)
    elif scope_hint in c["states"] and re.search(r"\b" + re.escape(scope_hint) + r"\b", low):
        # Statehouse papers also run national stories. Those count for the state only when they name it.
        scopes.append(scope_hint)
    elif us:
        if c["national"] and pol_rx("national").search(low):
            scopes.append("national")
        for st in c["states"]:
            if re.search(r"\b" + re.escape(st) + r"\b", low) and (pol_rx("stategov").search(low) or pol_rx("k:campaigns").search(low)
                                                                      or pol_rx("k:elections").search(low)):
                scopes.append(st)
    # A candidate on this year's ballot is the race's news: national, as the results map is, and the
    # state's too when the reader follows it.
    for st_, o in elex_named(text) if us else []:
        name = elex_state_name(st_)
        if c["national"] and "national" not in scopes:
            scopes.append("national")
        if name in c["states"] and name not in scopes:
            scopes.append(name)
    if not scopes:
        return None
    kinds = [k for k in (c["kinds"] or POL_KINDS) if pol_rx("k:" + k).search(low)]
    if elex_named(text) and "campaigns" not in kinds and (not c["kinds"] or "campaigns" in c["kinds"]):
        kinds.append("campaigns")
    if not kinds:
        return None
    topics = pol_subject(low, c)
    if topics is None:
        return None
    return {"scopes": scopes, "kinds": kinds, "topics": topics}


_DESK_RX = {}
# Which desks an official record belongs to, by what it is, when its feed does not say.
DOC_DESKS = {"rulings": ["scotus", "courts"], "bills": ["house", "senate", "statehouse"], "executive": ["white_house", "agencies"]}


def desk_rx(k):
    key = (k, json.dumps(desks().get(k, {}).get("terms", [])))
    if key not in _DESK_RX:
        _DESK_RX[key] = TermMatch(desks()[k]["terms"])
    return _DESK_RX[key]


def event_leans(r):
    """How many outlets of each political lean carry this event."""
    by = {}
    for m in r["members"]:
        ln = (REG.by_name.get(m["source"]) or {}).get("lean")
        if ln:
            by.setdefault(ln, set()).add(m["source"])
    return {k: len(v) for k, v in by.items()}


def politics_view(p):
    from piquet.analysis import compile_terms, tailor  # imported when called: defined later
    from piquet.pages import card  # imported when called: defined later
    c = pol_cfg(p)
    idx, hay = PICTURE.get("index", {}), PICTURE.get("hay", {})
    srcs, _ = pol_sources(p)
    by_src = {s["name"]: s["politics"] for s in srcs}
    for d in POL_NATIONAL:
        s = REG.for_host(d)
        if s and c["national"]:
            by_src[s["name"]] = "national"
    frx = {f["text"].strip(): compile_terms(flag_terms(f["text"])) for f in c["flags"]}
    rows = []
    for r in idx.values():
        cats = r.get("categories") or {}
        focus = pol_focus(r)
        # A flag counts wherever it turns up, in politics or not: a flagged bill named in a business story still shows.
        flags = [f for f, rx in frx.items() if "Flag: " + f in r.get("topics", []) or rx.search(focus)]
        hint = next((by_src[x] for x in r["sources"] if x in by_src), None)
        if not hint and "political" not in cats and "crime" not in cats and not flags and not elex_named(focus):
            continue
        us = us_event(r)
        m = pol_match(focus, c, hint, us)
        if not m and not us and "political" in sorted(cats, key=lambda k: -cats[k])[:2]:
            # OCONUS: another country's politics, held to the same kinds and subjects.
            low = " " + focus + " "
            kinds, topics = [k for k in (c["kinds"] or POL_KINDS) if pol_rx("k:" + k).search(low)], pol_subject(low, c)
            if (kinds or not c["kinds"]) and topics is not None:
                m = {"scopes": ["oconus"], "kinds": kinds, "topics": topics}
        if not m and not flags:
            continue
        m = m or {"scopes": [], "kinds": [], "topics": []}
        m["desks"] = [k for k in desks() if desk_rx(k).search(" " + focus + " ")]
        for _, o in elex_named(focus):
            m["desks"] += [k for k in ("campaigns", {"S": "senate", "H": "house", "G": "governors"}[o]) if k in desks() and k not in m["desks"]]
        m["leans"], m["flags"], m["us"] = event_leans(r), flags, us
        if not flags and c["desks"] and not set(m["desks"]) & set(c["desks"]):
            continue
        if not flags and c["lean_only"] and c["leans"] and not set(m["leans"]) & set(c["leans"]):
            continue
        rows.append((r, m))
    rows.sort(key=lambda x: (not x[1]["flags"], LEVELS.index(x[0]["level"]),
                             -x[0]["n_sources"] * (1 if x[0]["n_sources"] > 1 else 0), -x[0]["last_seen"]))
    # CONUS and OCONUS each keep their own share, so one never crowds the other off the page.
    rows = [x for x in rows if x[1]["us"]][:100] + [x for x in rows if not x[1]["us"]][:100]
    rows.sort(key=lambda x: -x[0]["last_seen"])
    events = [dict(card(r, tailor(r, p, hay.get(r["id"], ""))), pol=m) for r, m in rows]
    docs = []
    for d in kv_get("pol_docs", []) or []:
        if d["scope"] != "national" and d["scope"] not in c["states"]:
            continue
        if d["scope"] == "national" and not c["national"]:
            continue
        text = " " + d["title"] + " " + d["summary"] + " "
        flags = [f for f, rx in frx.items() if rx.search(text)]
        # An opinion is a ruling and a public law is a law by what it is, so only scope,
        # kind, desk and subject decide here.
        if c["kinds"] and d["kind"] not in c["kinds"] and not flags:
            continue
        dd = [d["desk"]] if d.get("desk") else DOC_DESKS.get(d["kind"], [])
        if c["desks"] and not set(dd) & set(c["desks"]) and not flags:
            continue
        topics = pol_subject(text, c)
        if topics is None and not flags:
            continue
        docs.append(dict(d, pol={"scopes": [d["scope"]], "kinds": [d["kind"]], "topics": topics or [], "desks": dd,
                                 "flags": flags}))
    docs.sort(key=lambda d: (not d["pol"]["flags"], -d["ts"]))
    counts = {"kinds": Counter(k for e in events for k in e["pol"]["kinds"]),
              "topics": Counter(k for e in events for k in e["pol"]["topics"]),
              "scopes": Counter(k for e in events for k in e["pol"]["scopes"]),
              "desks": Counter(k for e in events for k in e["pol"]["desks"]),
              "leans": Counter(k for e in events for k in e["pol"]["leans"]),
              "flags": Counter(k for e in events for k in e["pol"]["flags"]) + Counter(k for d in docs for k in d["pol"]["flags"])}
    lean_n = Counter(s.get("lean") for s in REG.by_name.values() if s.get("lean"))
    return {"id": "politics", "name": "Politics", "cfg": c, "events": events, "docs": docs[:120],
            "kinds": {k: v[0] for k, v in POL_KINDS.items()}, "topics": {k: v[0] for k, v in POL_TOPICS.items()},
            "states": list(POL_STATES), "counts": {k: dict(v) for k, v in counts.items()},
            "leans": {k: {"name": v["name"], "about": v.get("about", ""), "outlets": len(v.get("sources", [])),
                          "known": lean_n.get(k, 0)} for k, v in leans().items()},
            "desks": {k: v["name"] for k, v in desks().items()},
            "docs_at": kv_get("pol_docs_at") or 0}


# ================================================================ elections
# The general election's results from AP's public results files, the same ones news sites' maps read:
# every Senate, House and governor's race, its candidates, votes, share counted, calls and flips. The
# map's outlines are AP's too. Seats not up this cycle come from elections.json, as AP's maps list them.
ELEX_BASE = "https://interactives.apelections.org/election-results/data-live/"
ELEX_OFFICES = {"S": "Senate", "H": "House", "G": "Governor"}
ELEX_VIEWS = {"seats": "Seats", "geo": "Geographic"}
ELEX_SHOW = {"map": "Map", "results": "Results", "both": "Map and results"}
# Around election day results move by the minute: read on each Politics pull, and when the page is open
# at most every five minutes. Otherwise twice a day is plenty.
ELEX_LIVE = (-2, 14)
ELEX_PARTY = {"Dem": "Dem", "GOP": "GOP"}
ELEX_COLOR = {"Dem": ("#2F5BD3", "#97ABE8"), "GOP": ("#D2281E", "#EA9690"), "Ind": ("#7B6A9E", "#C2B7D6"), "": ("#7C8594", "#C5CAD3")}
ELEX_RUNOFF = "#8E44C4"
_ELEX = {"at": 0, "data": {}, "busy": False}


def elex_general(y):
    """The general election of year y: the Tuesday after the first Monday in November."""
    d = datetime(y, 11, 1)
    return (d + timedelta(days=(7 - d.weekday()) % 7 + 1)).date()


def elex_date(now=None):
    """The general election the map shows: this cycle's from 120 days before it, the last one before that."""
    d = (now or datetime.now(TZ)).date()
    g = elex_general(d.year - d.year % 2)
    return g if (g - d).days <= 120 else elex_general(d.year - d.year % 2 - 2)


def elex_live(now=None):
    n = ((now or datetime.now(TZ)).date() - elex_date(now)).days
    return ELEX_LIVE[0] <= n <= ELEX_LIVE[1]


def elex_file():
    """elections.json, read again whenever it changes on disk."""
    path = fact_path("elections.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _ELEX["at"]:
            with open(path, encoding="utf-8") as f:
                _ELEX["data"] = json.load(f)
            _ELEX["at"] = mt
    except (OSError, ValueError) as e:
        log(f"elections.json: {e}")
    return _ELEX["data"]


def elex_name(c):
    return " ".join(x for x in (c.get("nickname") or c.get("first"), c.get("last"), c.get("suffix")) if x).strip()


def elex_party(p):
    """A party as the map colours it: Democrats, Republicans, and the rest as independents and others."""
    return p if p in ELEX_PARTY else "Ind" if p else ""


def elex_races(meta, prog):
    """AP's two files as one compact list of the Senate, House and governors' races."""
    from piquet.reports import as_int  # imported when called: defined later
    out = []
    for rid, m in meta.items():
        o = m.get("officeID")
        if o not in ELEX_OFFICES:
            continue
        pr = prog.get(rid) or {}
        mc = m.get("candidates") or {}
        rows = []
        for c in pr.get("candidates") or []:
            x = mc.get(c.get("candidateID")) or {}
            if not x or x.get("last") == "Total Write-ins" and not c.get("voteCount"):
                continue
            rows.append({"n": elex_name(x), "p": x.get("party") or "", "v": as_int(c.get("voteCount"), 0), "pct": c.get("votePct") or 0,
                         "w": c.get("winner") == "X", "r": c.get("winner") == "R", "inc": bool(x.get("incumbent")), "ed": bool(x.get("editorialCandidate"))})
        if not rows:
            rows = [{"n": elex_name(x), "p": x.get("party") or "", "v": 0, "pct": 0, "w": False, "r": False, "inc": bool(x.get("incumbent")),
                     "ed": bool(x.get("editorialCandidate"))} for x in sorted(mc.values(), key=lambda x: x.get("ballotOrder") or 99)
                    if x.get("last") != "Total Write-ins"]
        rows.sort(key=lambda c: (-c["w"], -c["v"]))
        out.append({"id": rid, "st": m.get("statePostal") or "", "sn": pr.get("stateName") or "", "o": o,
                    "seat": m.get("seatName") or "", "dist": m.get("seatNum") or "", "call": m.get("raceCallStatus") or "",
                    "eevp": pr.get("eevp") or 0, "flip": bool(pr.get("flippedSeat")), "held": m.get("currentParty") or "",
                    "runoff": m.get("raceCallStatus") == "Runoff" or any(c["r"] for c in rows),
                    "upd": pr.get("lastUpdated") or "", "c": rows})
    out.sort(key=lambda r: (r["o"], r["st"], as_int(r["dist"], 0) if r["dist"].isdigit() else 0, r["id"]))
    return out


def elex_cycle(force=False):
    """Reads AP's results for the general election shown, when they are due. Returns the races kept."""
    g = elex_date()
    cur = kv_get("elex") or {}
    due = 300 if elex_live() else 12 * 3600
    if not force and cur.get("date") == g.isoformat() and time.time() - cur.get("at", 0) < due:
        return len(cur.get("races") or [])
    base = f"{ELEX_BASE}{g.isoformat()}/results/national/"
    _, a = fetch(base + "metadata.json")
    _, b = fetch(base + "progress.json")
    races = elex_races(json.loads(a), json.loads(b))
    upd = max((r["upd"] for r in races), default="")
    kv_set("elex", {"date": g.isoformat(), "at": time.time(), "updated": upd, "races": races})
    ELEX_NAMES.clear()
    ELEX_SEEN.clear()
    if not kv_get(f"elex_geo2:{g.year}"):
        try:
            kv_set(f"elex_geo2:{g.year}", elex_geo(json.loads(fetch(f"{ELEX_BASE}cycle-{g.year}/maps/US/state/geo.json")[1])))
        except Exception as e:
            log(f"elections map: {e}")
    log(f"elections: {len(races)} races for {g.isoformat()}")
    return len(races)


def elex_soon():
    """When the Politics page or an editorial asks for results on election week: fresh ones, behind it."""
    if _ELEX["busy"] or not elex_live() or time.time() - (kv_get("elex") or {}).get("at", 0) < 300:
        return
    _ELEX["busy"] = True

    def go():
        try:
            elex_cycle()
        except Exception as e:
            log(f"elections: {e}")
        finally:
            _ELEX["busy"] = False
    threading.Thread(target=go, daemon=True, name="elections").start()


def elex_geo(t):
    """AP's state outlines (TopoJSON, already projected, Alaska and Hawaii set in) as SVG paths and label spots."""
    (sx, sy), (tx, ty) = t["transform"]["scale"], t["transform"]["translate"]
    arcs = []
    for a in t["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in a:
            x, y = x + dx, y + dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(r):
        pts = []
        for i in r:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            pts.extend(a if not pts else a[1:])
        # Whole units and relative steps: a tenth of the size, and finer than print shows on a page.
        out, last = [], None
        for x, y in pts:
            q = (round(x), round(y))
            if q != last:
                out.append(f"M{q[0]},{q[1]}" if last is None else f"{q[0] - last[0]},{q[1] - last[1]}")
                last = q
        return (out[0] + "l" + " ".join(out[1:]) + "z") if len(out) > 2 else ""
    out = {}
    for g in t["objects"]["state"]["geometries"]:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]] if g["type"] == "Polygon" else []
        out[g["properties"]["id"]] = {"d": "".join(ring(r) for poly in polys for r in poly)}
    for g in t["objects"].get("labels", {}).get("geometries", []):
        k = g["properties"].get("id")
        if k in out and g.get("coordinates"):
            out[k]["l"] = [round(g["coordinates"][0] * sx + tx, 1), round(g["coordinates"][1] * sy + ty, 1)]
            if g["properties"].get("line"):
                out[k]["line"] = g["properties"]["line"]
    return {"w": 1040, "h": 600, "states": out}


def elex_data():
    """The results as kept, or None before the first read."""
    x = kv_get("elex")
    return x if x and x.get("races") is not None else None


def elex_state_name(st):
    from piquet.briefs import US_POSTAL  # imported when called: defined later
    return next((k for k, v in US_POSTAL.items() if v == st), st)


def elex_lead(r):
    """(the party ahead or that won, won) for a race, or ("", False) before any vote."""
    if r["runoff"]:
        return "runoff", False
    c = r["c"][0] if r["c"] else None
    if not c or not (c["w"] or c["v"]):
        return "", False
    return elex_party(c["p"]), c["w"]


def elex_fill(r):
    p, won = elex_lead(r)
    if p == "runoff":
        return ELEX_RUNOFF
    return ELEX_COLOR[p][0 if won else 1] if p else "#FFFFFF"


def elex_not_up(year, o):
    return ((elex_file().get("not_up") or {}).get(str(year)) or {}).get(o) or {}


def elex_totals(races, o, year):
    """Seats each side holds after this election, as far as it is called: won now plus seats not up; and
    what is still leading or not yet in."""
    won, lead = Counter(), Counter()
    for r in races:
        if r["o"] != o:
            continue
        p, w = elex_lead(r)
        (won if w else lead)[p or "none"] += 1
    up = Counter((elex_not_up(year, o).get("count") or {}))
    return {"won": dict(won), "lead": dict(lead), "not_up": dict(up),
            "seats": {k: won.get(k, 0) + up.get(k, 0) for k in ("Dem", "GOP", "Ind")},
            "total": {"S": 100, "H": 435, "G": 50}[o], "needed": {"S": 51, "H": 218, "G": 26}[o]}


ELEX_CSS = ".es{stroke:#A3ABB8;stroke-width:.8}.el{stroke:#7C8594;stroke-width:.8}.en{font:600 11px sans-serif;fill:#3A4150;text-anchor:middle}"


def elex_layers(data, o, view="seats", only=()):
    """What one office's map draws over the outlines: each state's fill, and in Seats a mark per seat:
    squares for races this year, dots for seats not up, hatched where a seat flipped. only: the states
    to show, the rest left pale. None when the outlines are not in yet."""
    year = int(data["date"][:4])
    geo = kv_get(f"elex_geo2:{year}")
    if not geo:
        return None
    by = defaultdict(list)
    for r in data["races"]:
        if r["o"] == o:
            by[r["st"]].append(r)
    nu = elex_not_up(year, o).get("states") or {}
    only = set(only or ())
    pats, fills, marks, names = {}, {}, [], []

    def hatch(col):
        k = "x" + col[1:]
        pats.setdefault(k, f'<pattern id="{k}" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                           f'<rect width="4" height="4" fill="#fff"/><rect width="2.4" height="4" fill="{col}"/></pattern>')
        return f"url(#{k})"
    for st in geo["states"]:
        dim = bool(only) and st not in only
        fill = "#F4F5F7" if dim else "#FFFFFF"
        rs = by.get(st) or []
        if view == "geo" and not dim:
            if o == "H" and rs:
                n = Counter(elex_lead(r)[0] for r in rs if elex_lead(r)[0])
                if n:
                    top = n.most_common(1)[0][0]
                    fill = ELEX_RUNOFF if top == "runoff" else ELEX_COLOR[top][0 if len(n) == 1 and all(elex_lead(r)[1] for r in rs) else 1]
            elif rs:
                p, won = elex_lead(rs[0])
                fill = hatch(ELEX_COLOR[p][0]) if rs[0]["flip"] and won and p in ELEX_COLOR else elex_fill(rs[0])
            elif st in nu:
                fill = "#ECEEF2"
        fills[st] = fill
    for st, s in geo["states"].items():
        if not s.get("l") or (only and st not in only):
            continue
        x, y = s["l"]
        if s.get("line"):
            (x0, y0), (x1, y1) = s["line"]
            marks.append(f'<line x1="{x0:.0f}" y1="{y0:.0f}" x2="{x1:.0f}" y2="{y1:.0f}" class="el"/>')
        items = []
        if view == "seats":
            for p, ns in sorted((nu.get(st) or {}).items(), key=lambda kv: ("Dem", "GOP").index(kv[0]) if kv[0] in ("Dem", "GOP") else 2):
                items += [("dot", ELEX_COLOR[elex_party(p)][0], None)] * len(ns)
            for r in by.get(st) or []:
                p, won = elex_lead(r)
                items.append(("sq", hatch(ELEX_COLOR[p][0]) if r["flip"] and won and p in ELEX_COLOR else elex_fill(r), r))
        n = len(items)
        cols, sz, gap = (max(1, min(7, math.ceil(math.sqrt(n * 1.2)))), 9.0, 1.4) if o == "H" else (max(1, n), 11.0, 2.6)
        rows = math.ceil(n / cols) if n else 0
        wid = cols * sz + (cols - 1) * gap
        top = y - (rows * (sz + gap) - gap) / 2 + (6 if n else 0)
        for i, (kind, col, r) in enumerate(items):
            cx, cy = x - wid / 2 + (i % cols) * (sz + gap), top + (i // cols) * (sz + gap)
            if kind == "dot":
                marks.append(f'<circle cx="{cx + sz / 2:.1f}" cy="{cy + sz / 2:.1f}" r="{sz * .42:.1f}" fill="{col}" data-st="{st}"/>')
            else:
                marks.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{sz:.0f}" height="{sz:.0f}" fill="{col}"'
                             + (' stroke="#9AA3B0" stroke-width=".8"' if col == "#FFFFFF" else "") + f' data-st="{st}" data-r="{r["id"]}"/>')
        names.append(f'<text x="{x:.0f}" y="{(top - 5) if n else y + 4:.0f}" class="en">{st}</text>')
    return {"defs": "".join(pats.values()), "fills": fills, "marks": "".join(marks) + "".join(names)}


def elex_frame(geo):
    return f'viewBox="80 -10 {geo["w"] - 40} {geo["h"] + 20}"'


def elex_svg(data, o, view="seats", only=(), w=None, legend=True):
    """The map for one office as one SVG, for a printed page. Empty when the outlines are not in yet."""
    L = elex_layers(data, o, view, only)
    if not L:
        return ""
    geo = kv_get(f"elex_geo2:{int(data['date'][:4])}")
    paths = "".join(f'<path d="{s["d"]}" fill="{L["fills"].get(st, "#fff")}" class="es"/>' for st, s in geo["states"].items())
    svg = (f'<svg class="elmap" {elex_frame(geo)} role="img" aria-label="{ELEX_OFFICES[o]} results map"' + (f' width="{w}"' if w else "")
           + f'><defs>{L["defs"]}</defs><style>{ELEX_CSS}</style>{paths}{L["marks"]}</svg>')
    return svg + (elex_legend(o, view) if legend else "")


def elex_legend(o, view="seats"):
    sw = lambda c, shape="sq": (f"<i class='elk {shape}' style='background:{c}'></i>")
    lead = f"{sw(ELEX_COLOR['Dem'][1])}{sw(ELEX_COLOR['Dem'][0])} Dem {sw(ELEX_COLOR['GOP'][1])}{sw(ELEX_COLOR['GOP'][0])} GOP"
    extra = ((f" {sw(ELEX_RUNOFF)} Runoff" if o == "H" else "")
             + (f" {sw(ELEX_COLOR['Dem'][0], 'dot')}{sw(ELEX_COLOR['GOP'][0], 'dot')} No election this year" if view == "seats" and o != "H" else "")
             + " <i class='elk sq hx'></i> Flipped seat")
    return f"<p class=elg><b>Lead / win</b> {lead}{extra}</p>"


def elex_call(r):
    """How far a race has got, as AP says it."""
    if r["runoff"]:
        return "Runoff"
    if any(c["w"] for c in r["c"]):
        return "Called" + (f", {r['eevp']:.0f}% of votes counted" if r["eevp"] else "")
    if r["eevp"]:
        return f"{r['eevp']:.0f}% of votes counted"
    return r["call"] or "No results yet"


def elex_title(r):
    from piquet.reports import as_int  # imported when called: defined later
    office = ELEX_OFFICES[r["o"]]
    name = (r["sn"] or elex_state_name(r["st"])).upper()
    if r["o"] == "H":
        return f"{name} {'AT LARGE' if r['dist'] in ('', '0', '00', None) or r['seat'] == 'At Large' else 'DISTRICT ' + str(as_int(r['dist'], 0))}"
    return f"{name} {office.upper()}" + (f" ({r['seat'].upper()})" if r["o"] == "S" and "special" in r["seat"].lower() else "")


def elex_table(r, n=5):
    """One race as a small results table: each candidate, party, votes and share, the winner ticked."""
    e_ = html.escape
    rows = "".join(f"<tr class='{'w' if c['w'] else ''}'><td><i style='background:{ELEX_COLOR[elex_party(c['p'])][0]}'></i>"
                   f"{'✓ ' if c['w'] else ''}{e_(c['n'])}{' (i)' if c['inc'] else ''} <small>{e_(c['p'])}</small></td>"
                   f"<td>{c['v']:,}</td><td>{c['pct']:.1f}%</td></tr>" for c in r["c"][:n])
    flip = f" · Flipped from {e_(r['held'])}" if r["flip"] and r["held"] else ""
    return (f"<div class=elt><h4>{e_(elex_title(r))}</h4><p class=elc>{e_(elex_call(r))}{flip}</p>"
            f"<table><tr><th>Candidate</th><th>Votes</th><th>Pct</th></tr>{rows}</table></div>")


def elex_pick(data, o, states):
    """The races of an office in the states named, House districts in order; with no states, those
    closest on the margin first, called or not."""
    rs = [r for r in data["races"] if r["o"] == o]
    if states:
        return [r for r in rs if r["st"] in states]

    def margin(r):
        c = r["c"]
        return (c[0]["pct"] - c[1]["pct"]) if len(c) > 1 and c[0]["v"] else 999
    return sorted(rs, key=margin)[:12]


def elex_summary(data, o):
    t = elex_totals(data["races"], o, int(data["date"][:4]))
    if o == "G":
        return f"Governors: Dem {t['seats']['Dem']} · GOP {t['seats']['GOP']}" + (f" · Others {t['seats']['Ind']}" if t["seats"]["Ind"] else "")
    rest = sum(t["lead"].values())
    return (f"{ELEX_OFFICES[o]}: Dem {t['seats']['Dem']} · GOP {t['seats']['GOP']}" + (f" · Others {t['seats']['Ind']}" if t["seats"]["Ind"] else "")
            + f" · {rest} not called · {t['needed']} for control")


def elex_block(v, w_cols=12):
    """An election block for a page: the map, the results, or both, for one office and the states picked."""
    data = elex_data()
    if not data:
        return ""
    e_ = html.escape
    o, states = v.get("o") or "S", v.get("st") or []
    show = v.get("show") or "map"
    head = (f"<div class=sh><h2>{e_(ELEX_OFFICES[o])} results</h2></div>"
            f"<p class=elc>{e_(elex_summary(data, o))}. AP, updated {e_(elex_when(data))}.</p>")
    body = ""
    if show in ("map", "both"):
        body += elex_svg(data, o, v.get("view") or "seats", states)
    if show in ("results", "both"):
        rs = elex_pick(data, o, states)
        body += f"<div class=elr style='--k:{3 if w_cols >= 9 else 2 if w_cols >= 5 else 1}'>{''.join(elex_table(r) for r in rs)}</div>"
    return f"<div class=elx>{head}{body}</div>"


def elex_when(data):
    try:
        return datetime.fromisoformat(data["updated"].replace("Z", "+00:00")).astimezone(TZ).strftime("%d %b %H:%M")
    except (ValueError, KeyError, AttributeError):
        return datetime.fromtimestamp(data.get("at") or time.time(), TZ).strftime("%d %b %H:%M")


ELEX_NAMES, ELEX_SEEN = {}, {}


ELEX_WORD = re.compile(r"[a-z][a-z'.-]*[a-z]|[a-z]")


def elex_words(text):
    return ELEX_WORD.findall(text.lower().replace("\u2019", "'"))


def elex_names():
    """Candidates on the ballot this cycle by the words of their full names, each with its state and
    office: a story that names one is campaign news. Only those AP features. Also each race's
    surnames, since a story about a race often names its candidates by surname alone."""
    if not ELEX_NAMES:
        full, pairs = {}, []
        for r in (elex_data() or {}).get("races") or []:
            last = []
            for c in r["c"]:
                w = elex_words(c["n"])
                if not c["ed"] or len(w) < 2 or len(c["n"]) < 7:
                    continue
                full.setdefault(tuple(w), (r["st"], r["o"]))
                sur = w[-2] if w[-1].strip(".") in ("jr", "sr", "ii", "iii", "iv") and len(w) > 2 else w[-1]
                if len(sur) >= 4:
                    last.append(sur)
            if len(set(last)) >= 2:
                pairs.append((sorted(set(last)), (r["st"], r["o"])))
        ELEX_NAMES.update(full=full, lens=sorted({len(k) for k in full}), pairs=pairs,
                          sur={x: [i for i, (p, _) in enumerate(pairs) if x in p] for p, _ in pairs for x in p})
    return ELEX_NAMES


def elex_named(text):
    """(state, office) of each race a text names: a candidate by full name, or two of a race's
    candidates by surname."""
    names = elex_names()
    if not names.get("full"):
        return []
    hit = ELEX_SEEN.get(text)
    if hit is None:
        if len(ELEX_SEEN) > 20000:
            ELEX_SEEN.clear()
        ELEX_SEEN[text] = hit = elex_find(names, text)
    return hit


def elex_find(names, text):
    w = elex_words(text)
    full, out = names["full"], []
    for n in names["lens"]:
        for i in range(len(w) - n + 1):
            r = full.get(tuple(w[i:i + n]))
            if r:
                out.append(r)
    seen = Counter()
    for x in set(w) & names["sur"].keys():
        for i in names["sur"][x]:
            seen[i] += 1
    out += [names["pairs"][i][1] for i, k in seen.items() if k >= 2]
    return list(dict.fromkeys(out))


def elex_menu():
    """What editorial mode offers from the election results: the three maps, and each state with races."""
    data = elex_data()
    if not data:
        return None
    by = defaultdict(list)
    for r in data["races"]:
        by[r["st"]].append(r)
    return {"date": data["date"], "when": elex_when(data), "offices": ELEX_OFFICES, "views": ELEX_VIEWS, "show": ELEX_SHOW,
            "states": [{"st": st, "name": elex_state_name(st), "races": [{"o": r["o"], "t": elex_title(r).title(), "call": elex_call(r),
                                                                        "lead": (r["c"][0]["n"] + " (" + r["c"][0]["p"] + ")") if r["c"] and r["c"][0]["v"] else ""}
                                                                       for r in rs]} for st, rs in sorted(by.items())]}


def elex_view():
    """What the Politics page draws: each office's map in both views, the races, and the seats."""
    data = elex_data()
    if not data:
        return None
    elex_soon()
    year = int(data["date"][:4])
    return {"date": data["date"], "updated": data.get("updated"), "when": elex_when(data), "live": elex_live(),
            "offices": {o: {"name": n, "totals": elex_totals(data["races"], o, year), "summary": elex_summary(data, o),
                            "layers": {k: elex_layers(data, o, k) for k in ELEX_VIEWS}, "legend": {k: elex_legend(o, k) for k in ELEX_VIEWS}}
                        for o, n in ELEX_OFFICES.items()},
            # The outlines once; each office and view only fills them and marks its seats.
            "base": (lambda g: {"frame": elex_frame(g), "css": ELEX_CSS, "paths": {st: s["d"] for st, s in g["states"].items()}} if g else None)(
                kv_get(f"elex_geo2:{year}")),
            "races": data["races"], "not_up": {o: elex_not_up(year, o).get("states") or {} for o in ("S", "G")},
            "states": {st: elex_state_name(st) for st in sorted({r["st"] for r in data["races"]})}}


# ================================================================ calendar
# What is coming up, for the Politics, War Room and Groups pages: the dates in calendar.json (holidays,
# remembrances, anniversaries), elections from AP's US calendar and IFES ElectionGuide, rules taking
# effect and comment deadlines from the Federal Register, the UN's international days, and dates the
# news names for a summit, a vote, a hearing or a deadline. Read once a day, with the official pull.
CAL_KINDS = {"election": "Elections", "meeting": "Summits and meetings", "session": "Sessions, votes and hearings",
             "rule": "Rules taking effect", "deadline": "Deadlines", "anniversary": "Anniversaries",
             "remembrance": "Remembrances", "holiday": "Holidays", "observance": "Observances"}
CAL_PAGES = {"politics": "Politics", "war": "War Room", "groups": "Groups"}
CAL_KIND_ONE = {"election": "Election", "meeting": "Meeting", "session": "Session", "rule": "Rule", "deadline": "Deadline",
                "anniversary": "Anniversary", "remembrance": "Remembrance", "holiday": "Holiday", "observance": "Observance"}
CAL_DAYS = (7, 30, 90, 365)
# The calendars by name; any other source of a date is a news outlet.
CAL_SOURCES = ("Piquet's dates", "AP", "IFES ElectionGuide", "Federal Register", "United Nations")


def cal_known():
    """Every country the lexicon knows, by the name it files them under."""
    if "known" not in _CAL:
        _CAL["known"] = {c for cs in LEX["regions"].values() for c in cs}
    return _CAL["known"]


def cal_countries(tags, ths_c):
    """The countries a date is about, for its flags: countries it names, a theater's countries, and the
    United States for a state's election."""
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    out = []
    for t in tags:
        for c in ths_c.get(t) or ([t] if t in COUNTRY_PTS or t in cal_known() else ["United States"] if t in POL_STATES else []):
            if c not in out:
                out.append(c)
    return out[:4]
CAL_DOW = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
CAL_MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_CAL = {"at": 0, "data": {}, "news": (None, [])}
EG_URL = "https://www.electionguide.org/elections/"
UN_DAYS_URL = "https://www.un.org/en/observances/list-days-weeks"


def cal_file():
    """calendar.json, read again whenever it changes on disk."""
    path = os.path.join(FACTS, "calendar.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _CAL["at"]:
            with open(path, encoding="utf-8") as f:
                _CAL["data"] = json.load(f)
            _CAL["at"] = mt
    except (OSError, ValueError) as e:
        log(f"calendar.json: {e}")
    return _CAL["data"]


def cal_rule(rule, y):
    """The date a rule gives in year y: MM-DD, nth:N:DOW:MM or last:DOW:MM. None when it has none."""
    try:
        if rule.startswith("nth:"):
            _, n, dow, m = rule.split(":")
            d = datetime(y, int(m), 1)
            d += timedelta(days=(CAL_DOW[dow] - d.weekday()) % 7 + 7 * (int(n) - 1))
            return d.date() if d.month == int(m) else None
        if rule.startswith("last:"):
            _, dow, m = rule.split(":")
            d = datetime(y + (int(m) == 12), int(m) % 12 + 1, 1) - timedelta(days=1)
            return (d - timedelta(days=(d.weekday() - CAL_DOW[dow]) % 7)).date()
        m, d = rule.split("-")
        return datetime(y, int(m), int(d)).date()
    except (ValueError, KeyError):
        return None


def cal_ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def cal_fixed(start, end):
    """The dates in calendar.json and the UN's days that fall between start and end."""
    out = []
    rows = [dict(x, src="Piquet's dates") for x in cal_file().get("dates") or []]
    rows += [{"name": x["name"], "date": x["date"], "kind": "observance", "pages": ["groups"], "tags": ["un"], "url": x.get("url") or "",
              "src": "United Nations"} for x in (kv_get("cal_un") or {}).get("days") or []]
    for x in rows:
        for y in range(start.year, end.year + 1):
            if x.get("every") and y % x["every"] != x.get("offset", 0):
                continue
            d = cal_rule(str(x.get("date") or ""), y)
            if not d or not start <= d <= end:
                continue
            since = x.get("since")
            years = y - since if isinstance(since, int) and y > since else 0
            out.append({"date": d.isoformat(), "name": x["name"], "kind": x.get("kind") or "observance", "pages": x.get("pages") or [],
                        "tags": x.get("tags") or [], "about": f"{cal_ordinal(years)} anniversary" if years else "", "url": x.get("url") or "",
                        "src": x["src"]})
    return out


def cal_cycle(force=False):
    """Reads the live calendars once a day: AP's US elections, ElectionGuide, the Federal Register's
    rules and deadlines; the UN's days once a month. Each that fails keeps what it had."""
    cur = kv_get("cal_live") or {}
    if not force and time.time() - cur.get("at", 0) < 20 * 3600:
        return len(cur.get("items") or [])
    today = datetime.now(TZ).date()
    items, errs = [], {}
    keep = {}
    for it in cur.get("items") or []:
        keep.setdefault(it["src"], []).append(it)

    def got(src, fn):
        try:
            items.extend(fn())
        except Exception as e:
            errs[src] = str(e)[:200]
            items.extend(keep.get(src, []))
            log(f"calendar {src}: {e}")

    def ap():
        out = []
        for y in sorted({today.year, today.year + 1}):
            try:
                _, t = fetch(f"{ELEX_BASE}cycle-{y}/primary-calendar/election-calendar.json")
            except HTTPError as e:
                if e.code in (403, 404) and y > today.year:
                    continue  # next year's calendar is not up yet
                raise
            for x in (json.loads(t).get(f"ElectionCalendar{y}") or {}).get("EventInformation") or []:
                if (x.get("eventDate") or "") < today.isoformat():
                    continue
                st = (x.get("state") or "").title()
                out.append({"date": x["eventDate"], "name": f"{st}: {x.get('calendarEvent') or 'Election'}", "kind": "election", "pages": ["politics"],
                            "tags": ["United States", st], "about": x.get("additionalEventDetails") or "", "url": "", "src": "AP"})
        return out

    def eg():
        _, t = fetch(EG_URL)
        out = []
        for blk in re.findall(r"mapJson\.push\(\{(.*?)\}\);", t, re.S):
            f = dict(re.findall(r'"(\w+)":\s*"([^"]*)"', blk))
            u = re.search(r'thisurl = "(/countries/id/)" \+ (\d+)', t[:t.find(blk)][-200:])
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", f.get("electiondate") or "") or f["electiondate"] < today.isoformat():
                continue
            out.append({"date": f["electiondate"], "name": f"{html.unescape(f.get('electionname') or '')}: {eg_inst(f.get('institution'))}",
                        "kind": "election", "pages": ["politics"], "tags": [cal_country(html.unescape(f.get("electionname") or ""))],
                        "about": " · ".join(x for x in (f.get("electionstatus"), f.get("electoralsystem")) if x and x.strip().upper() not in ("N/A", "NA", "-")),
                        "url": "https://www.electionguide.org" + u.group(1) + u.group(2) + "/" if u else EG_URL, "src": "IFES ElectionGuide"})
        return out

    def fr():
        out, end = [], (today + timedelta(days=365)).isoformat()
        base = "https://www.federalregister.gov/api/v1/documents.json?per_page=100&order=newest&conditions%5Bsignificant%5D=1"
        f = "&fields%5B%5D=title&fields%5B%5D=html_url&fields%5B%5D=agencies&fields%5B%5D="
        for cond, field, kind, what in (("effective_date", "effective_on", "rule", "Takes effect"), ("comment_date", "comments_close_on", "deadline", "Comments close")):
            _, t = fetch(f"{base}&conditions%5B{cond}%5D%5Bgte%5D={today.isoformat()}&conditions%5B{cond}%5D%5Blte%5D={end}{f}{field}")
            for r in json.loads(t).get("results") or []:
                if not r.get(field):
                    continue
                ag = ", ".join(a.get("name", "") for a in (r.get("agencies") or [])[:2] if a.get("name"))
                out.append({"date": r[field], "name": f"{what}: {r['title']}", "kind": kind, "pages": ["politics"], "tags": ["United States"],
                            "about": ag, "url": r.get("html_url") or "", "src": "Federal Register"})
        return out
    got("AP", ap)
    got("IFES ElectionGuide", eg)
    got("Federal Register", fr)
    un = kv_get("cal_un") or {}
    if force or time.time() - un.get("at", 0) > 30 * 86400:
        try:
            _, t = fetch(UN_DAYS_URL)
            days = []
            for url, name, iso in re.findall(r'<span class="field-content"><a href="([^"]+)">([^<]+)</a></span>.*?content="(\d{4}-\d{2}-\d{2})T', t, re.S):
                days.append({"name": html.unescape(name).strip(), "date": iso[5:], "url": url})
            if days:
                kv_set("cal_un", {"at": time.time(), "days": days})
        except Exception as e:
            errs["United Nations"] = str(e)[:200]
            log(f"calendar United Nations: {e}")
    kv_set("cal_live", {"at": time.time(), "items": items, "errors": errs})
    log(f"calendar: {len(items)} dates ahead" + (f", {len(errs)} sources failed" if errs else ""))
    return len(items)


def cal_soon():
    """The page asked and the calendars are a day old: read them again, behind it."""
    if _CAL.get("busy") or time.time() - (kv_get("cal_live") or {}).get("at", 0) < 24 * 3600:
        return
    _CAL["busy"] = True

    def go():
        try:
            cal_cycle()
        except Exception as e:
            log(f"calendar: {e}")
        finally:
            _CAL["busy"] = False
    threading.Thread(target=go, daemon=True, name="calendar").start()


def eg_inst(x):
    """What is voted on, as ElectionGuide names it; it leaves a referendum's as N/A."""
    x = html.unescape(x or "").strip()
    return "Vote" if not x or x.upper() in ("N/A", "NA") else x


def cal_country(name):
    """A country's name as the theaters and groups spell it."""
    return {"Democratic Republic of the Congo": "DR Congo", "Congo (Kinshasa)": "DR Congo", "Palestine": "Palestinian Territories",
            "United States of America": "United States", "Korea, Republic of": "South Korea", "Republic of Korea": "South Korea"}.get(name, name)


# A date the news names counts when its sentence says what happens on it.
CAL_CUES = {"election": ["election*", "vote", "voters", "polls open", "referendum", "runoff", "ballot", "primary"],
            "meeting": ["summit", "talks", "meet", "meets", "meeting", "visit*", "conference", "forum", "negotiat*", "G7", "G20", "NATO summit", "state visit"],
            "session": ["hearing", "trial", "sentencing", "testify", "vote on", "session", "debate", "parade", "drill*", "exercise*", "inaugurat*", "sworn in", "ruling", "verdict", "arraign*"],
            "deadline": ["deadline", "expire*", "takes effect", "take effect", "due by", "ultimatum", "ceasefire ends", "truce ends", "shutdown"]}
CAL_FUTURE = re.compile(r"\b(will|would|set to|is due|are due|scheduled|expected to|plans? to|due to|upcoming|next|ahead of|before|by)\b", re.I)
CAL_DATE = re.compile(r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(20\d\d))?")
_CAL_RX = {}


def cal_cue(kind):
    if kind not in _CAL_RX:
        _CAL_RX[kind] = TermMatch(CAL_CUES[kind])
    return _CAL_RX[kind]


def cal_news():
    """Dates ahead that this week's events name for a summit, a vote, a hearing or a deadline, each
    with the sentence that names it and the event it came from. Worked out once for each picture."""
    from piquet.warroom import load_groups, load_theaters  # imported when called: defined later
    gen = PICTURE.get("generated")
    if _CAL["news"][0] == gen:
        return _CAL["news"][1]
    now = datetime.now(TZ)
    today, out, seen = now.date(), [], set()
    th = load_theaters()
    gs = load_groups()
    for r in PICTURE.get("clusters") or []:
        if time.time() - r.get("last_seen", 0) > 7 * 86400:
            continue
        for m in r["members"][:6]:
            text = (m.get("title") or "") + ". " + (m.get("lede") or "")[:600]
            ref = datetime.fromtimestamp(m.get("published") or r["last_seen"], TZ).date()
            for sent in re.split(r"(?<=[.!?])\s+", text):
                for dm in CAL_DATE.finditer(sent):
                    mon = CAL_MONTHS.get(dm.group(1)[:3].lower())
                    try:
                        y = int(dm.group(3)) if dm.group(3) else ref.year
                        d = datetime(y, mon, int(dm.group(2))).date()
                        if not dm.group(3) and d < ref - timedelta(days=1):
                            # "Jan 10" in a November story is next January; "May 3" in it is past.
                            if (ref - d).days < 200:
                                continue
                            d = datetime(y + 1, mon, int(dm.group(2))).date()
                    except ValueError:
                        continue
                    if not today <= d <= today + timedelta(days=180) or (r["id"], d) in seen:
                        continue
                    kind = next((k for k in CAL_CUES if cal_cue(k).search(sent)), None)
                    if not kind or not (CAL_FUTURE.search(sent) or d > ref + timedelta(days=1)):
                        continue
                    seen.add((r["id"], d))
                    low = " " + sent + " " + r["headline"] + " "
                    cats = r.get("categories") or {}
                    tags = [t["id"] for t in th if t["_trx"].search(low) or set(t.get("countries") or []) & set((r.get("countries") or [])[:2])]
                    tags += [g["id"] for g in gs if g["_nrx"].search(low) or (g["_arx"] and g["_arx"].search(low))]
                    pages = (["politics"] if "political" in cats or kind == "election" else []) + (["war"] if any(x in tags for x in (t["id"] for t in th)) else []) \
                        + (["groups"] if any(x in tags for x in (g["id"] for g in gs)) else [])
                    if not pages:
                        continue
                    out.append({"date": d.isoformat(), "name": r["headline"], "kind": kind, "pages": pages, "tags": tags + (r.get("countries") or [])[:2],
                                "about": sent.strip()[:260], "url": m.get("url") or "", "ev": r["id"], "src": m.get("source") or "News"})
    _CAL["news"] = (gen, out)
    return out


def cal_view(page, days=30, tag="", kinds=None):
    """What is coming up for a page within days: every source's dates, nearest first."""
    from piquet.reports import as_int  # imported when called: defined later
    from piquet.warroom import load_groups, load_theaters  # imported when called: defined later
    from piquet.military import command_of  # imported when called: defined later
    cal_soon()
    today = datetime.now(TZ).date()
    end = today + timedelta(days=max(1, min(400, as_int(days, 30))))
    live = kv_get("cal_live") or {}
    rows = cal_fixed(today, end) + [x for x in live.get("items") or [] if today.isoformat() <= x["date"] <= end.isoformat()] \
        + [x for x in cal_news() if x["date"] <= end.isoformat()]
    if page == "war":
        # Elections where the War Room's theaters are, and in no other country.
        ths = load_theaters()
        for x in rows:
            if x["kind"] == "election" and "war" not in x["pages"]:
                hit = [t["id"] for t in ths if set(x["tags"]) & set(t.get("countries") or [])]
                if hit:
                    x["pages"] = x["pages"] + ["war"]
                    x["tags"] = x["tags"] + hit
    if page == "groups":
        for x in rows:
            if x["kind"] == "election" and x["src"] == "IFES ElectionGuide" and "groups" not in x["pages"]:
                hit = [g["id"] for g in load_groups() if set(x["tags"]) & g.get("_match", g["_members"])]
                if hit:
                    x["pages"] = x["pages"] + ["groups"]
                    x["tags"] = x["tags"] + hit
    ths_c = {t["id"]: t.get("countries") or [] for t in load_theaters()}
    # "com:<id>": dates in a combatant command's area, by the countries each date is about.
    com = tag[4:] if tag.startswith("com:") else ""
    in_tag = (lambda x: any(command_of(c) == com for c in cal_countries(x["tags"], ths_c))) if com else (lambda x: not tag or tag in x["tags"])
    rows = [x for x in rows if (page == "all" or page in x["pages"]) and in_tag(x) and (not kinds or x["kind"] in kinds)]
    rows.sort(key=lambda x: (x["date"], x["kind"] != "election", x["name"]))
    seen, out = set(), []
    for x in rows:
        k = (x["date"], x["name"].lower())
        if k in seen:
            continue
        seen.add(k)
        d = datetime.fromisoformat(x["date"]).date()
        out.append(dict(x, days=(d - today).days, day=d.strftime("%a %d %b %Y"), countries=cal_countries(x["tags"], ths_c)))
    names = {**{t["id"]: t["name"] for t in load_theaters()}, **{g["id"]: g["name"] for g in load_groups()}}
    tags = Counter(t for x in out for t in x["tags"])
    return {"page": page, "days": days, "items": out[:600], "kinds": CAL_KINDS, "kind_one": CAL_KIND_ONE, "ranges": CAL_DAYS, "pages": CAL_PAGES,
            "srcs": sorted({x["src"] for x in out if x["src"] in CAL_SOURCES} | ({"News"} if any(x["src"] not in CAL_SOURCES for x in out) else set())),
            "country_list": sorted({c for x in out for c in x["countries"]}),
            "tags": {t: names.get(t, t) for t, _ in tags.most_common(60)}, "at": live.get("at"), "errors": live.get("errors") or {}}


def cal_block(v):
    """Upcoming dates for a printed page: a page's list, narrowed as the block is set."""
    from piquet.reports import as_int  # imported when called: defined later
    e_ = html.escape
    view = cal_view(v.get("page") or "politics", v.get("days") or 30, v.get("tag") or "", v.get("kinds") or None)
    rows = view["items"][:max(1, min(60, as_int(v.get("n"), 12)))]
    if not rows:
        return ""
    body = "".join(f"<tr><td class=cd>{e_(x['day'][:-5])}</td><td><b>{e_(x['name'])}</b>" + (f"<small> · {e_(x['about'])}</small>" if x["about"] and x["src"] != x["about"] else "")
                   + f"</td><td class=ck>{e_(CAL_KIND_ONE.get(x['kind'], x['kind']))}</td></tr>" for x in rows)
    title = v.get("title") or ("Coming up" + (f" · {CAL_PAGES[view['page']]}" if view["page"] in CAL_PAGES else ""))
    return f"<div class=cal><div class=sh><h2>{e_(title)}</h2></div><table>{body}</table></div>"


# What this file adds, for `from piquet.politics import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
