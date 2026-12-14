"""Thinking it over, without AI: clustering articles into events, scoring and levels, tailoring to the
reader's profile and priorities, and the hot topics.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import json, math, os, re, time
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ analysis (local ML, no AI)

STOP = set("""a about above after again against all also am an and any are as at be because been
before being below between both but by can could did do does doing down during each few for from
further had has have having he her here hers herself him himself his how i if in into is it its
itself just me more most my myself no nor not now of off on once only or other our ours out over own
same she should so some such than that the their theirs them themselves then there these they this
those through to too under until up very was we were what when where which while who whom why will
with would you your yours said says say told tells according reported report reports reporting
news new year years week weeks day days today yesterday tomorrow monday tuesday wednesday thursday
friday saturday sunday one two three first last time times people million billion also may might
could would must via amid after over back make made get got still like well even many much us
update updated latest live read watch more video photo image images getty afp reuters ap bbc cnn
share click here per cent percent mr ms mrs dr including around across since while""".split())
WORD = re.compile(r"[a-z][a-z'\-]+")


def tokens(text):
    out = []
    for w in WORD.findall(_ci(text)):
        w = w.strip("'-")
        if w.endswith("'s"):
            w = w[:-2]  # Ukraine's is Ukraine; the plural rule below would leave "ukraine'"
        if len(w) < 3 or w in STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def compile_terms(terms):
    parts = []
    for t in terms:
        t = t.lower()
        # (?!\w) rather than \b, so a term that ends in a period (Gov., Rep.) still matches before a space.
        parts.append(re.escape(t[:-1]) + r"\w*" if t.endswith("*") else re.escape(t) + r"(?!\w)")
    if not parts:
        return re.compile(r"(?!)")  # no terms match nothing; an empty alternation would match everything
    return re.compile(r"\b(?:" + "|".join(parts) + ")", re.I)


def cat_terms(k):
    """A category's words: the lexicon's, and for Religion every faith's on the Religion page, so the
    category knows the pontiff and the Southern Baptists as well as the page does."""
    terms = list(LEX["categories"][k])
    if k == "religious":
        terms += [t for x in faiths().values() for t in x.get("terms", [])]
    return list(dict.fromkeys(terms))


CATS = {k: compile_terms(cat_terms(k)) for k in LEX["categories"]}
T1 = compile_terms(LEX["triggers"]["tier1"])
T2 = compile_terms(LEX["triggers"]["tier2"])
def _ci(s):
    # re.I matches Turkish İ/ı against i, but "İ".lower() is "i̇" (i + combining dot); fold both back to i.
    return s.lower().replace("\u0307", "").replace("ı", "i")


def _ci_get(table, m):
    """Look up a re.I match in a table keyed by _ci(). re.I also pairs ſ with s, K (kelvin) with k and some
    Greek letters, which no lowercasing undoes, so fall back to asking the regex engine which key it was."""
    hit = table.get(_ci(m))
    if hit is None:
        hit = next((v for k, v in table.items() if re.fullmatch(re.escape(k), m, re.I)), None)
    return hit


_ALIAS_CS, _ALIAS_CI = {}, {}
for _region, _countries in LEX["regions"].items():
    for _name, _aliases in _countries.items():
        for _al in _aliases:
            if _al.isupper() or "." in _al:
                _ALIAS_CS[_al] = (_name, _region)
            else:
                _ALIAS_CI[_ci(_al)] = (_name, _region)


def _alt(keys, flags):
    keys = sorted(keys, key=len, reverse=True)
    return re.compile(r"(?<![\w.])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w])", flags)


RX_CS, RX_CI = _alt(_ALIAS_CS, 0), _alt(_ALIAS_CI, re.I)
# Other names of the theaters' countries' large towns, from GeoNames (piquet/signals.py), set once they are downloaded.
_GEO = {"ci": {}, "maxw": 0}
NAME_TOKEN = re.compile(r"[^\W_][\w'’.-]*")


def name_keys(name, fold=False):
    """A name as name_scan looks it up: its words joined by one space (casefolded with fold)."""
    k = " ".join(NAME_TOKEN.findall(name))
    return k.casefold() if fold else k


def name_scan(text, table, maxw, fold=False, every=False):
    """The names of table found in text by its words, leftmost and longest first: a lookup of each run of up to maxw
    words, so a table of tens of thousands of names costs no more than a few. The first (key, value), or every one."""
    words = [w[:-2] if w.endswith(("'s", "’s")) else w.rstrip(".'’") for w in NAME_TOKEN.findall(text or "")]
    if fold:
        words = [w.casefold() for w in words]
    out = []
    i = 0
    while i < len(words):
        for k in range(min(maxw, len(words) - i), 0, -1):
            key = " ".join(words[i:i + k])
            v = table.get(key)
            if v is not None:
                if not every:
                    return key, v
                out.append((key, v))
                i += k - 1
                break
        i += 1
    return out if every else None


def geo_aliases_set(names):
    """{name: country} to count as naming that country in a story."""
    region = {c: r for r, cs in LEX["regions"].items() for c in cs}
    ci = {name_keys(k, True): (c, region.get(c, "")) for k, c in names.items() if c in region}
    _GEO.update(ci=ci, maxw=max((k.count(" ") + 1 for k in ci), default=0))
RX_NOT = _alt(LEX["region_exclude"], re.I) if LEX.get("region_exclude") else None


_NUM = r"(\d{1,3}(?:,\d{3})+|\d+|dozens|hundreds|thousands|scores)"
CAS = re.compile(
    r"\b" + _NUM + r"\s+(?:(?:more|other|people|persons|civilians|soldiers|troops|children|"
    r"migrants|workers|officers|residents|militants|fighters|others|palestinians|israelis|"
    r"ukrainians|russians)\s+){0,2}(?:were\s+|have\s+been\s+|had\s+been\s+|are\s+|been\s+)?"
    r"(killed|dead|died|deaths|wounded|injured|missing|hurt|arrested|detained|displaced|"
    r"evacuated|hostages|casualties)\b", re.I)
CAS2 = re.compile(
    r"\b(?:kill(?:s|ed|ing)?|wound(?:s|ed|ing)?|injur(?:es|ed|ing))\s+"
    r"(?:at\s+least\s+|more\s+than\s+|over\s+|nearly\s+|some\s+)?" + _NUM
    # "killed 6-year-old", "injured 3 weeks ago": an age or a time, not a count.
    + r"\b(?![-\s]?(?:year|month|week|day|hour|minute)s?\b|-)", re.I)
CAS3 = re.compile(r"\bdeath toll\s+(?:\w+\s+){0,7}?(?:to|of|at|reaches|reached|hit|hits|tops|topped|passes|passed|surpasses|surpassed|"
                  r"exceeds|exceeded|nears|neared)\s+(?:at\s+least\s+|more\s+than\s+)?" + _NUM + r"\b", re.I)
MONEY = re.compile(r"(?:US)?[$€£¥]\s?\d[\d,.]*\s?(?:trillion|billion|million|bn|mn|m|k)?\b", re.I)
# A share has at most four whole digits: "3020240%" is digits run together (a date, a code), never a share.
PCT = re.compile(r"(?<![\d.,])\b\d{1,4}(?:\.\d+)?\s?(?:%|percent|per cent|basis points|bps)", re.I)
FIG_JUNK = re.compile(r"\d{5,}(?:\.\d+)?\s?(?:%|percent|per cent)", re.I)
MAG = re.compile(r"\bmagnitude[- ]\d(?:\.\d)?|\b\d\.\d[- ]magnitude", re.I)
WORDNUM = {"dozens": 24, "scores": 40, "hundreds": 200, "thousands": 2000}
ENT = re.compile(r"\b[A-Z][\w'’.\-]*[a-zA-Z](?:\s+(?:of|the|al|el|de|bin|von|van|and)?\s*"
                 r"[A-Z][\w'’.\-]*[a-zA-Z])*")
ENT_STOP = set("""The A An In On At He She It They We I But And Or If As After Before When While
This That These Those What Why How Who Where Here There His Her Its Their Our Your My Mr Ms Mrs Dr
Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July
August September October November December Photo Video Read Watch More Live Update Updated Breaking
Getty Images AP Reuters AFP BBC CNN Sign Subscribe Advertisement Share Follow Click Also Some Many
Most One Two Three Four Five New Last First According Officials Police Authorities Government
Several Following During Despite Since Over Under From With Without For To Of By Overnight Local
Within Around Otherwise Whatever Various Nothing""".split())


# "No tsunami warning was issued", "denied a coup": a trigger said not to have happened is no trigger.
NEGATED = re.compile(r"(?:\bno|\bnot|n't|\bwithout|\bnor|\bden(?:y|ies|ied)|\bruled? out|\brules out|\bfalse|\bhoax|\brumou?rs? of|"
                     r"\bfears? of|\bunfounded)\W+(?:\w+\W+){0,3}$", re.I)
# Tier 1 in context (t1_why). A possessive, "the", a year or "since/after/during" right before the trigger names a war or a
# coup already known; a fresh verb next to it makes it news again.
T1_PAST = re.compile(r"(?:[’']s|\bthe|\bits|\btheir|\bthis|\bthat|\bsince(?: the)?|\bafter(?: the)?|\bbefore(?: the)?|\bduring(?: the)?|"
                     r"\bamid(?: the)?|\bover(?: the)?|\bagainst(?: the)?|\bof(?: the)?|\b(?:19|20)\d\d|\blast year[’']s|\bongoing|\bcontinuing)"
                     r"\s+(?:(?:full-scale|all-out|ongoing|illegal|brutal|unprovoked|failed|attempted|military|\d{4})\s+){0,2}$", re.I)
T1_FRESH = re.compile(r"\b(?:launch(?:es|ed|ing)?|begins?|began|start(?:s|ed)?|new|fresh|imminent|second|another|announces?|announced|orders?|ordered)\s+(?:an?\s+|the\s+)?(?:\w+\s+)?$", re.I)
T1_FRESH_AFTER = re.compile(r"^\W*(?:\w+\W+){0,3}?(?:begins|began|begun|has begun|is under ?way|under ?way|starts|started|launched|crossed|"
                            r"rolled|entered|roll into|push(?:es|ed)? into|under way)\b", re.I)
T1_LEGAL_WORDS = re.compile(r"invasion|invaded", re.I)
T1_LEGAL_CTX = re.compile(r"\b(?:asylum|migrants?|immigra\w*|border|proclamation|alien enem\w*|deport\w*|court|justices?|judges?|ruling|lawsuit|"
                          r"tourists?|tourism|pests?|species|insects?|locusts?|weeds?|privacy|home invasion)\b", re.I)
T1_COMMENT = re.compile(r"\b(?:response to|reaction to|respond(?:s|ed|ing)? to|anniversary of|years? (?:of|since|after)|lessons? (?:of|from)|cost of|"
                        r"toll of|history of|memory of|end (?:to|of)|aftermath of|wake of|victims of|refugees? from|survivors? of|criticism of|"
                        r"condemn(?:s|ed|ing)?|defends?|defended)\s+(?:\w+[’']s\s+|the\s+)?(?:(?:full-scale|ongoing|\w+)\s+)?$", re.I)
# A Tier 1 term about armed force rates Flash only in a report about armed force: the military or conflict category.
WARLIKE_CATS = {"military", "conflict / terror"}
T1_WAR = {"invasion", "invaded", "shot down", "blockade", "declares war", "declared war", "declaration of war", "no-fly zone",
          "general mobilization", "mobilization order"}
LIFTED = re.compile(r"^\W*(?:(?:was|has been|had been|is|were)\s+)?(?:lifted|cancell?ed|withdrawn|called off|not issued|ended)\b", re.I)


WORDNUM_RX = re.compile(r"\b(?:dozens|scores|hundreds|thousands)\b", re.I)
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec"
CUMULATIVE = re.compile(r"\b(?:this year|last year|so far|since (?:the )?(?:start|beginning|war|conflict|invasion|\w+ \d{4}|\d{4})|"
                        r"since (?:\d{1,2} )?(?:" + _MONTHS + r")\.?(?: \d{1,2})?(?:,? \d{4})?\b|"
                        r"since (?:the |its |their )?\W?\w+(?: \w+)?\W? (?:began|started|took effect|was signed)|in (?:" + _MONTHS + r") \d{4}|"
                        r"(?:ended|ending|throughout|during|over|for|in) (?:the month of )?(?:" + _MONTHS + r")\b(?! \d{1,2}\b)|"
                        r"(?:this|last|past|previous) (?:month|week|quarter)|monthly|weekly|per (?:day|month|week)|"
                        r"in \d{4}|to date|total|cumulative|overall|over the (?:past|last) (?:years?|months?|decades?)|annual|a year|"
                        r"per year|toll (?:tops|topping|topped|passes|passed|nears)|over the years|between [\d,]+ and [\d,]+|"
                        r"from (?:January|February|March|April|May|June|July|August|September|October|November|December|\d{4})\b[^.]{0,40}\bto\b|"
                        r"(?:war|conflict) that (?:has )?(?:left|killed)|during the (?:\w+ )?(?:war|conflict)|"
                        r"over (?:the )?(?:past|last) (?:\w+ )?(?:days|weeks|months)|during (?:operation|the operation|the campaign)\b)", re.I)


def t1_why(text, m):
    """Why a Tier 1 trigger at match m is not a new act: "past" (a war already under way named by its trigger: "Russia's
    invasion of Ukraine", "since the invasion", "the 2021 coup"), "legal" (a word used for something else: "an
    'invasion' at the border", an asylum proclamation), "comment" (a reaction to it: "response to", "anniversary of"),
    or "" when it reads as one. A fresh verb beside it ("launches", "began", "troops crossed") keeps it."""
    t, a, b = text, m.start(), m.end()
    before, after = t[max(0, a - 50):a], t[b:b + 60]
    sent = t[max(0, t.rfind(".", 0, a) + 1):(t.find(".", b) if t.find(".", b) > 0 else len(t))]
    if T1_FRESH.search(before[-25:]) or T1_FRESH_AFTER.search(after):
        return ""
    if a and t[a - 1] in "'\"“‘" and t[b:b + 1] in "'\"”’":
        return "legal"
    if T1_LEGAL_WORDS.search(m.group(0)) and T1_LEGAL_CTX.search(sent):
        return "legal"
    if T1_COMMENT.search(before):
        return "comment"
    if T1_PAST.search(before):
        return "past"
    return ""


def t1_terms(text, why=None):
    """The Tier 1 triggers a text carries, leaving out the ones it says did not happen or were lifted, and those used
    for a past war, in a legal sense or in comment on one (t1_why). why, a dict, collects the left-out terms by reason."""
    out = set()
    for m in T1.finditer(text or ""):
        if NEGATED.search(text[max(0, m.start() - 40):m.start()]) or LIFTED.search(text[m.end():m.end() + 30]):
            continue
        r = t1_why(text, m)
        if r:
            if why is not None:
                why.setdefault(r, set()).add(m.group(0).lower())
            continue
        out.add(m.group(0).lower())
    return out


def entities(text):
    out = []
    for m in ENT.finditer(text):
        words = m.group(0).split()
        while words and words[0] in ENT_STOP:
            words.pop(0)
        while words and words[-1] in ENT_STOP:
            words.pop()
        e = " ".join(words)
        if len(e) >= 3 and e not in ENT_STOP and not e.isdigit():
            out.append(e)
    return out


def countries_in(text, title=""):
    hits = Counter()
    for src, w in ((text, 1), (title, 2)):
        if not src:
            continue
        if RX_NOT:
            src = RX_NOT.sub(" ", src)
        for m in RX_CS.findall(src):
            hits[_ALIAS_CS[m]] += w
        for m in RX_CI.findall(src):
            if (c := _ci_get(_ALIAS_CI, m)):
                hits[c] += w
        if _GEO["ci"]:
            for _, c in name_scan(src, _GEO["ci"], _GEO["maxw"], fold=True, every=True):
                hits[c] += w
    return hits


YEAR_NUM = re.compile(r"(?:19|20)\d\d")
CAS_NOT_HURT = ("arrested", "detained", "displaced", "evacuated")


def fig_sentences(text, title=""):
    """(sentence, is the headline) for a report's headline and text, one sentence at a time."""
    return ([(title, True)] if title else []) + [(x, False) for x in SENT.split(text or "") if x.strip()]


def cas_count(m, head):
    """The count a casualty match gives, or None: a year (2023 deaths of two) is no count, and
    "dozens", "hundreds" or "thousands" are a rough one only in a headline."""
    n = m.group(1).replace(",", "")
    if YEAR_NUM.fullmatch(m.group(1)):
        return None
    if not n.isdigit():
        return _ci_get(WORDNUM, n) if head else None
    return int(n)


def fig_norm(f):
    """One way to write a figure, so the same one in two spellings shows once: $800M is $800 million."""
    m = re.fullmatch(r"(?:US)?([$€£¥])\s?([\d,.]*\d)\s?(trillion|billion|million|bn|mn|m|k)?", f.strip(), re.I)
    if m:
        unit = (m.group(3) or "").lower()
        unit = {"bn": "billion", "mn": "million", "m": "million", "k": "thousand"}.get(unit, unit)
        return f"{m.group(1)}{m.group(2)}" + (f" {unit}" if unit else "")
    p = re.fullmatch(r"(\d+(?:\.\d+)?)\s?(?:%|percent|per cent)", f.strip(), re.I)
    if p:
        return p.group(1) + "%"
    return f[:1].lower() + f[1:] if f[:1].isupper() and not f[:2].isupper() else f  # "Death toll in Congo" -> "death toll in Congo"


FIG_KINDS = (("dead", r"kill|dead|died|death|toll|fatal"), ("casu", r"casualt"), ("hurt", r"wound|injur|hurt"), ("missing", r"missing"),
             ("held", r"arrest|detain|hostage"), ("moved", r"displac|evacuat"))


def fig_key(f):
    """What a figure says, to tell repeats: its kind (money, a share, the dead, the hurt...) and its
    number. "4,000 deaths" and "killed nearly 4,000" are one; "7 injured" and "7 dead" are two."""
    f = fig_norm(f)
    kind = "$" if f[:1] in "$€£¥" or f.startswith("US") else "%" if f.endswith("%") else \
        next((k for k, rx in FIG_KINDS if re.search(rx, f, re.I)), "n")
    return kind + (re.sub(r"[^\d.]", "", f).strip(".") or f.lower())


def fig_text(d):
    """A report's summary and opening, each ending a sentence, so neither runs into the other."""
    return " ".join(x if x.rstrip()[-1:] in ".!?\"”'’" else x.rstrip() + "." for x in (d["descr"] or "", d["lede"] or "") if x.strip())


def figures(text, title=""):
    """The figures a report gives, casualties first. A casualty figure in a sentence about a running
    total or a statistic (this year, since the war began, from 2022 to 2025) is background, not this
    event's, and is left out unless it is the headline's own (death toll tops 4,000)."""
    out = []
    for sent, head in fig_sentences(text, title):
        back = not head and CUMULATIVE.search(sent)
        for rx in (CAS, CAS2, CAS3):
            for m in rx.finditer(sent):
                f = fig_norm(clean(m.group(0)))
                if not back and cas_count(m, head) is not None and f not in out:
                    out.append(f)
    for sent, head in fig_sentences(text, title):
        for rx in (MONEY, PCT, MAG):
            for m in rx.finditer(sent):
                f = fig_norm(clean(m.group(0)))
                if f not in out:
                    out.append(f)
    return out[:5]


def magnitude(text):
    vals = [float(a or b) for a, b in re.findall(r"(\d\.\d)[- ]magnitude|magnitude[- ](\d(?:\.\d)?)", text.lower())]
    return max((v for v in vals if v < 10), default=0)


def casualty_max(text, title=""):
    """The largest number killed, hurt or missing a report gives for this event: not the arrested or
    displaced, not a year, not a running total or a statistic, and words like "hundreds" only in a
    headline."""
    best = 0
    for sent, head in fig_sentences(text, title):
        if CUMULATIVE.search(sent):
            continue
        for rx in (CAS, CAS2, CAS3):
            for m in rx.finditer(sent):
                if rx is CAS and m.group(2).lower() in CAS_NOT_HURT:
                    continue
                best = max(best, cas_count(m, head) or 0)
    return best


MEMBER_LINK = 0.9  # how like one of the event's reports a new one must be, as a share of the joining threshold
SEED_LINK = 0.6  # and how like one of its first three


def cosine_cluster(docs, thresh, common, title_thresh=0.4):
    """Single pass, time ordered. Candidates come from each doc's strongest terms,
    limited to the most recent clusters that used them, so big stories still group."""
    clusters, index = [], defaultdict(list)
    for d in docs:
        keys = [t for t, _ in sorted(d["vec"].items(), key=lambda x: -x[1]) if t not in common][:5]
        cands = set()
        for t in keys:
            cands.update(index[t][-150:])
        best, bs = None, 0.0
        anchor = set(keys)
        need = title_thresh if d["title_only"] else thresh
        scored = []
        for ci in cands:
            c = clusters[ci]
            if d["published"] - c["last"] > 48 * 3600 or not anchor & c["core"]:
                continue
            s = sum(w * c["vec"].get(t, 0.0) for t, w in d["vec"].items()) / (c["norm"] or 1)
            if s >= need:
                scored.append((s, ci))
        # Close to the event's centre is not enough: a big event's centre drifts to its theater's words
        # (Gaza, Israeli, killed), and any story with them would join. A report must also be like one
        # of the event's own reports, so a new story starts its own event.
        # Nor may a chain of reports, each like the last, wander off: it must stay somewhat like the reports
        # the event began with.
        dot = lambda m: sum(w * m["vec"].get(t, 0.0) for t, w in d["vec"].items())
        for s, ci in sorted(scored, reverse=True):
            ms = clusters[ci]["members"]
            if any(dot(m) >= need * MEMBER_LINK for m in ms[-60:]) and max(dot(m) for m in ms[:3]) >= need * SEED_LINK:
                best, bs = ci, s
                break
        if best is not None:
            c = clusters[best]
            c["members"].append(d)
            c["last"] = max(c["last"], d["published"])
            for t, w in d["vec"].items():
                if t not in c["vec"]:
                    index[t].append(best)
                c["vec"][t] = c["vec"].get(t, 0.0) + w
            if len(c["members"]) % 5 == 0 or len(c["members"]) < 5:
                c["norm"] = math.sqrt(sum(v * v for v in c["vec"].values()))
                c["core"] = {t for t, _ in sorted(c["vec"].items(), key=lambda x: -x[1])[:25]}
        else:
            clusters.append({"members": [d], "vec": dict(d["vec"]), "norm": 1.0,
                             "last": d["published"], "core": set(d["vec"])})
            for t in d["vec"]:
                index[t].append(len(clusters) - 1)
    return clusters


FEAT = {}  # article id -> (fetched, features). An article's text does not change once stored.


def doc_features(d, body):
    low = d["text"] + " " + (body or "")[:1500]
    return {
        "toks": tokens(" ".join([d["title"], d["title"], d["descr"] or "", d["lede"] or "",
                                 (body or "")[:800]])),
        "cats": {k: len(rx.findall(low)) + 2 * len(rx.findall(d["title"])) for k, rx in CATS.items()},
        "t1": t1_terms(d["text"], t1x := {}),
        "t1x": sorted({t for v in t1x.values() for t in v}),
        "t2": {m.lower() for m in T2.findall(d["text"])},
        "ctry": countries_in(d["text"], d["title"]),
        "figs": figures(fig_text(d), d["title"]),
        "cas": casualty_max(fig_text(d), d["title"]),
        "ents": entities(d["title"] + ". " + (d["descr"] or "") + " " + (d["lede"] or "")),
    }


# Index and listing pages that slip through as articles: "More about Chad | Africanews",
# "Today's Gallery", "2026 Press Releases". They are not news and only clutter the picture.
JUNK_TITLE = re.compile(r"^(more (about|from|on) \S|today'?s gallery\b|world news quick take$|the \w+ \d{1,2} edition$|"
                        r"today in [\w' ]+ history$|press tv'?s news headlines|(\d{4} )?(fomc )?press releases$|"
                        r"rules and regulations library$|[\w ]{2,30} news, weather\b|[\w ]{2,30}: latest news, top stories\b|"
                        r"news in the [\w ]{2,30} category$|qatar news agency$|.{0,30}\b\d{1,2} ?[ap]m news\b|"
                        # Horoscopes, puzzle answers and lottery draws: daily features, not news.
                        r".{0,60}\bhoroscopes?\b|.{0,40}\btarot\b|.{0,40}\b(?:wordle|connections|strands|sudoku|crossword|jumble)\b.{0,40}"
                        r"\b(?:hints?|answers?|clues?|solutions?)\b|.{0,60}\b(?:winning (?:lottery )?numbers|lottery results)\b)", re.I)


# A desk's label before a headline ("Live updates:", "Analysis-", "EXCLUSIVE |") is not part of the story.
TITLE_LABEL = re.compile(r"^(?:live(?:\s+updates?|\s+blog)?|breaking(?:\s+news)?|exclusive|analysis|opinion|explainer|factbox|"
                         r"insight|focus|watch|video|update[ds]?|just\s+in|developing|wrapup|fact\s+check)\s*[-:|\u2013\u2014]\s*", re.I)


def norm_title(t):
    """A headline reduced to its words, so case, quotes, a desk's label before it and an outlet
    suffix do not make it new."""
    t = re.split(r"\s+[|\u2013\u2014-]\s+[^|\u2013\u2014-]{2,40}$", t.strip())[0]
    return " ".join(WORD.findall(TITLE_LABEL.sub("", t).lower()))


def vec_cos(a, b):
    """Cosine between two term vectors (dicts)."""
    if len(a) > len(b):
        a, b = b, a
    dot = sum(w * b.get(t, 0.0) for t, w in a.items())
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def new_cluster(members):
    c = {"members": sorted(members, key=lambda m: m["published"]), "vec": defaultdict(float),
         "last": max(m["published"] for m in members)}
    for m in members:
        for t, w in m["vec"].items():
            c["vec"][t] += w
    c["vec"] = dict(c["vec"])
    c["norm"] = math.sqrt(sum(v * v for v in c["vec"].values()))
    c["core"] = {t for t, _ in sorted(c["vec"].items(), key=lambda x: -x[1])[:25]}
    return c


# One outlet's unrelated articles can group into one event: its own wording (its name, its region, a
# line in every lede) makes them look alike. When an outlet has three or more reports in an event, one
# of them whose headline shares no two words with any other headline there is a passenger, and stands
# as its own event. Reports from different outlets are left as the clustering matched them.
def prune_strays(clusters):
    from piquet.briefs import head_words  # imported when called: defined later
    out = []
    for c in clusters:
        ms = c["members"]
        per = Counter(m["source"] for m in ms)
        if len(ms) < 3 or per.most_common(1)[0][1] < 3:
            out.append(c)
            continue
        words = [head_words(m["title"]) for m in ms]
        keep, stray = [], []
        for i, m in enumerate(ms):
            alone = per[m["source"]] >= 3 and not any(len(words[i] & words[j]) >= 2 for j in range(len(ms)) if j != i)
            (stray if alone else keep).append(m)
        if not stray:
            out.append(c)
            continue
        out += ([new_cluster(keep)] if keep else []) + [new_cluster([m]) for m in stray]
    return out


# Two events that share a headline join only when they are also about the same thing as a whole
# (an event of one or two reports is its headline, so it joins on that alone).
# One stray report with a shared headline used to join two unrelated events, and a chain of those
# made one event of a thousand reports on twenty subjects.
SAME_HEAD_COS = 0.25


def merge_same_headline(clusters):
    """Two events carrying the very same headline are one story the clustering split in two.
    Fold them together. So are two whose headlines open with the same eight words and go on
    differently ("... after the election" and "... after the election or sooner"). Short
    headlines are left alone, they repeat by chance. Each join is checked against everything
    already joined, so a chain cannot wander from one subject to the next."""
    owner, parent = {}, list(range(len(clusters)))
    vecs = {i: dict(c["vec"]) for i, c in enumerate(clusters)}
    size = {i: len(c["members"]) for i, c in enumerate(clusters)}
    keys = []
    for c in clusters:
        n = Counter()
        for m in c["members"]:
            words = norm_title(m["title"]).split()
            n.update({" ".join(words), "8:" + " ".join(words[:8])} if len(words) >= 8 else {" ".join(words)})
        keys.append(n)

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, c in enumerate(clusters):
        for m in c["members"]:
            k = norm_title(m["title"])
            words = k.split()
            if len(words) < 5:
                continue
            for key in (k, "8:" + " ".join(words[:8])) if len(words) >= 8 else (k,):
                if key in owner:
                    a, b = root(owner[key]), root(i)
                    # A report or two is little more than its headline, so the headline settles it; so does a
                    # headline that two in five reports of both events carry. A lone stray carrying it does not.
                    small = min(size[a], size[b]) <= 2
                    shared = min(keys[owner[key]][key] / len(clusters[owner[key]]["members"]),
                                 keys[i][key] / len(c["members"])) >= 0.4
                    if a != b and (small or shared or vec_cos(vecs[a], vecs[b]) >= SAME_HEAD_COS):
                        size[a] += size.pop(b)
                        parent[b] = a
                        for t, w in vecs.pop(b).items():
                            vecs[a][t] = vecs[a].get(t, 0.0) + w
                owner.setdefault(key, i)
    groups = defaultdict(list)
    for i in range(len(clusters)):
        groups[root(i)].append(clusters[i])
    return [g[0] if len(g) == 1 else new_cluster([m for x in g for m in x["members"]]) for g in groups.values()]


def merge_same_cve(clusters):
    """Reports naming the same CVE number in their headline or lede are one story: the NVD or CISA
    entry and the news about it. A report naming three or more (a Patch Tuesday roundup) joins nothing."""
    from piquet.cip import CVE_ID  # imported when called: defined later
    owner, parent = {}, list(range(len(clusters)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, c in enumerate(clusters):
        for m in c["members"]:
            ids = set(m["extra"].get("cves") or []) if m["extra"].get("kind") == "cve" else \
                {x.upper() for x in CVE_ID.findall(m["title"] + " " + (m.get("lede") or m.get("descr") or ""))}
            if not ids or (len(ids) > 2 and m["extra"].get("kind") != "cve"):
                continue
            for k in ids:
                if k in owner and root(owner[k]) != root(i):
                    parent[root(i)] = root(owner[k])
                owner.setdefault(k, i)
    groups = defaultdict(list)
    for i in range(len(clusters)):
        groups[root(i)].append(clusters[i])
    return [g[0] if len(g) == 1 else new_cluster([m for x in g for m in x["members"]]) for g in groups.values()]


def cluster_reports(docs):
    """Group articles into events and score each one: TF-IDF over these articles, cosine clustering,
    then precedence, figures, coverage and the bottom line. analyze() runs it on the shared picture's
    articles, and again, apart, on the articles pulled only for a dossier's own focus."""
    from piquet.briefs import fmt_local  # imported when called: defined later
    N = len(docs) or 1
    df = Counter()
    for d in docs:
        df.update(set(d["toks"]))
    common = {t for t, n in df.items() if n > max(200, 0.15 * N)}
    for d in docs:
        tf = Counter(d["toks"])
        vec = {t: (1 + math.log(n)) * (math.log((N + 1) / (df[t] + 1)) + 1) for t, n in tf.items()}
        top = sorted(vec.items(), key=lambda x: -x[1])[:40]
        norm = math.sqrt(sum(w * w for _, w in top)) or 1
        d["vec"] = {t: w / norm for t, w in top}

    # CVE entries all read alike ("Critical vulnerability ... CVSS 9.8"), so they never group by wording:
    # each stands alone and joins others only by its CVE number.
    cves = [d for d in docs if d["extra"].get("kind") == "cve"]
    words = [d for d in docs if d["extra"].get("kind") != "cve"]
    raw = merge_same_cve(merge_same_headline(prune_strays(cosine_cluster(words, CFG.get("cluster_threshold", 0.28), common,
                                                                         CFG.get("title_only_threshold", 0.4))))
                         + [new_cluster([d]) for d in cves])
    now = time.time()
    lv = CFG["levels"]
    reports = []
    for c in raw:
        ms = c["members"]
        srcs = sorted({m["source"] for m in ms})
        n_src = len(srcs)
        tiers = {s: REG.meta(s).get("tier", 3) for s in srcs}
        # A tier 3 outlet whose headlines all match one already counted is running a
        # syndicated copy. It is listed but adds no corroboration weight.
        by_src = defaultdict(set)
        for m in ms:
            by_src[m["source"]].add(" ".join(WORD.findall(m["title"].lower())))
        counted, weighted, synd = set(), 0.0, 0
        for s in sorted(srcs, key=lambda s: tiers[s]):
            if tiers[s] == 3 and by_src[s] <= counted:
                synd += 1
                continue
            counted |= by_src[s]
            weighted += TIER_W.get(tiers[s], 0.5)
        cn = c["norm"] or 1
        full = [m for m in ms if not m["title_only"] and m["source"] != WIRE] \
            or [m for m in ms if not m["title_only"]] or ms
        rep = max(full, key=lambda m: sum(w * c["vec"].get(t, 0) for t, w in m["vec"].items()) / cn
                  + (0.2 if tiers.get(m["source"]) == 1 else 0))
        cats = Counter()
        for m in ms:
            cats.update(m["cats"])
        cats = {k: round(v / len(ms), 2) for k, v in cats.items() if v / len(ms) >= 1.0}
        ctry = Counter()
        for m in ms:
            ctry.update(m["ctry"])
        lead = ctry.most_common(1)[0][1] if ctry else 0
        top_c = [k for k, n in ctry.most_common(4) if n >= 0.3 * lead]
        regions = list(dict.fromkeys(rg for _, rg in top_c)) or ["Global / Unspecified"]
        t1c, t2c = Counter(), Counter()
        for m in ms:
            t1c.update(m["t1"])
            t2c.update(m["t2"])
        def stems(terms):
            out = {}
            for t in sorted(terms, key=len):
                out.setdefault(t[:6], t)
            return sorted(out.values())
        # A term counts when a headline carries it, or when a real share of the reports do.
        # A word that shows up once in background text does not set precedence.
        tcount = Counter()
        for m in ms:
            tl, live = m["title"].lower(), t1_terms(m["title"])
            tcount.update({t for t in t1c if t in tl and t in live} | {t for t in t2c if t in tl})
        need = max(2, math.ceil(0.3 * len(ms)))
        t1 = stems(t for t, n in t1c.items() if tcount[t] >= min(2, len(ms)) or n >= need)
        t2 = stems(t for t, n in t2c.items() if tcount[t] >= 1 or n >= min(need, len(ms)))
        # A Tier 1 term about armed force counts only in a report about armed force (a court's "invasion" is a legal word).
        if not WARLIKE_CATS & set(cats):
            t1 = [t for t in t1 if t not in T1_WAR]
        # A trigger that makes a Flash is in the headlines of a real share of the event, not two of thirty headlines a
        # loose grouping pulled in: two at least, and one in seven of its different headlines.
        heads_n = len({" ".join(WORD.findall(m["title"].lower())) for m in ms})
        t1_heads = sum(1 for t in t1 if tcount[t] >= max(min(2, len(ms)), math.ceil(heads_n / 7)))
        t1_off = sorted({t for m in ms for t in m.get("t1x") or ()} - set(t1))
        # One report quoting a cumulative toll, or a story the grouping wrongly joined, should not set the
        # figure for the whole event: with 3 or more reports giving one, use the highest that a third of
        # them (two at least) reach.
        vals = sorted((m["cas"] for m in ms if m["cas"]), reverse=True)
        cas = 0 if not vals else vals[max(2, math.ceil(len(vals) / 3)) - 1] if len(vals) >= 3 else vals[0]
        # A toll that makes a Flash is one the headlines carry for this event, not a running total for a year or a war.
        # One headline is enough, in figures ("hundreds" is not a count).
        head_cas = max((casualty_max("", WORDNUM_RX.sub("", m["title"])) for m in ms), default=0)
        if cas < 5:
            # "Mass casualty event" is also a hospital's alert level: with no one reported killed or hurt, it is not one.
            t1 = [t for t in t1 if not t.startswith("mass casualt")]
            t1_heads = sum(1 for t in t1 if tcount[t] >= max(min(2, len(ms)), math.ceil(heads_n / 7)))
        recent = len({" ".join(WORD.findall(m["title"].lower())) for m in ms
                      if now - m["published"] < 6 * 3600})
        wire_prec = [m["extra"].get("precedence") for m in ms if m["source"] == WIRE]
        score, why = 0.0, []
        if t1:
            score += min(30, 10 * len(t1))
            why.append("Tier 1 terms: " + ", ".join(t1))
        if t1_off and not t1:
            why.append("Not counted, a past war or a legal or quoted use: " + ", ".join(stems(t1_off)[:4]))
        if t2:
            score += min(15, 3 * len(t2))
            why.append("Tier 2 terms: " + ", ".join(t2[:8]))
        if n_src > 1:
            score += min(24, 6 * math.log2(weighted)) if weighted > 1 else 0
            core = sum(1 for t in tiers.values() if t == 1)
            why.append(f"{n_src} sources ({core} core)"
                       + (f", {synd} syndicated copies not counted" if synd else ""))
        if cas:
            score += min(20, 2 * math.log2(cas + 1))
            why.append(f"Casualty figure (killed, injured or missing) reported up to {cas:,}")
        mag = max(magnitude(m["text"]) for m in ms)
        if mag >= 6:
            score += 15 if mag >= 7 else 6
            why.append(f"Magnitude {mag} reported")
        cb = CFG.get("category_bonus", {})
        bonus = max((cb.get(k, 0) for k in cats), default=0)
        if bonus:
            score += bonus
            why.append("High-impact category: " + max((k for k in cats if k in cb), key=lambda k: cb[k]))
        if recent >= 3:
            score += 5
            why.append(f"{recent} reports in the last 6 hours")
        if wire_prec:
            best = min(wire_prec, key=lambda p: LEVELS.index(p) if p in LEVELS else 3)
            score += 15 if best != "ROUTINE" else 4
            why.append(f"Carried by The Wire ({best})")
        rel = sum(cats.values()) + 2 * len(t1) + len(t2) + (1 if top_c else 0) + (3 if wire_prec else 0)
        # Flash is urgency, not size: a trigger in the headlines, a heavy toll or a strong quake. Wide
        # coverage of a vote or a trigger word deep in the text makes Immediate at most.
        if (t1_heads and weighted >= 2.5 and score >= lv["IMMEDIATE"]) or \
                (score >= lv["FLASH"] and (t1_heads or min(cas, head_cas) >= 50 or mag >= 7)):
            level = "FLASH"
        elif score >= lv["IMMEDIATE"]:
            level = "IMMEDIATE"
        elif score >= lv["PRIORITY"]:
            level = "PRIORITY"
        else:
            level = "ROUTINE"
        # Caps. Coverage volume alone is not urgency, and one outlet is not corroboration.
        substance = bool(t1 or t2 or cas or mag >= 6 or wire_prec)
        cap = None
        if not substance:
            cap = "PRIORITY"
        elif weighted < 1.5 and not wire_prec and not t1_heads:
            cap = "PRIORITY"
        # A Flash stands on two outlets reporting it themselves, or a core outlet with The Wire: copies are not two.
        if level == "FLASH" and n_src - synd < 2 and not (wire_prec and any(t == 1 for t in tiers.values())):
            level = "IMMEDIATE"
            why.append("Held at Immediate: one outlet reporting it itself, the rest copies")
        if cap and LEVELS.index(level) < LEVELS.index(cap):
            level = cap
            why.append("Held at Priority: " + ("no trigger terms or figures" if not substance
                                               else "single source, not yet corroborated"))
        # A CVE sets a floor: exploited (CISA KEV) is Immediate at least, critical (NVD, CVSS 9+) Priority.
        floors = [m["extra"].get("floor") for m in ms if m["extra"].get("kind") == "cve" and m["extra"].get("floor") in LEVELS]
        if floors:
            floor = min(floors, key=LEVELS.index)
            if LEVELS.index(level) > LEVELS.index(floor):
                level = floor
            why.append("Exploited vulnerability (CISA KEV)" if floor == "IMMEDIATE" else
                       "Critical vulnerability (NVD, CVSS " + f"{max(m['extra'].get('cvss') or 0 for m in ms):g})")
        ents = Counter()
        for m in ms:
            ents.update(set(m["ents"]))
        first = min(ms, key=lambda m: m["published"])
        members = []
        for m in sorted(ms, key=lambda m: m["published"]):
            s = REG.meta(m["source"])
            members.append({
                "id": m["id"], "source": m["source"], "country": s.get("country", ""),
                "owner": s.get("owner", "unlisted"), "tier": s.get("tier", 3),
                "title": m["title"], "url": m["url"], "published": m["published"], "est": m["est"],
                "lede": unboiler(m["lede"] or m["descr"] or "")[:420], "figures": m["figs"],
                "title_only": m["title_only"], "analyst": m["extra"].get("analyst", ""),
                "wire_precedence": m["extra"].get("precedence") if m["source"] == WIRE else None})
        figs, fkeys = [], set()
        for m in members:
            # A running total in a report's headline (30 killed since the start of the year) is that report's
            # story; it stands for this event only when that report is the event's headline.
            total = m["id"] != rep["id"] and CUMULATIVE.search(m["title"])
            for f in m["figures"]:
                if total and re.sub(r"[^\d]", "", f) and re.sub(r"[^\d]", "", f) in re.sub(r"[^\d ]", "", m["title"]).split():
                    continue
                k = (m["source"], fig_key(f))
                if k not in fkeys:
                    fkeys.add(k)
                    figs.append({"source": m["source"], "figure": f})
        # The headline report's own figures first, then those the most outlets give, each value once.
        agree = Counter(fig_key(f["figure"]) for f in figs)
        figs.sort(key=lambda f: (f["source"] != rep["source"], -agree[fig_key(f["figure"])]))
        shown = set()
        figs = [f for f in figs if not (fig_key(f["figure"]) in shown or shown.add(fig_key(f["figure"])))]
        own = Counter(REG.meta(s).get("owner", "unlisted") for s in srcs)
        cty = Counter(REG.meta(s).get("country", "") or "?" for s in srcs)
        bluf = (f"{rep['title']} ({rep['source']}). {n_src} source{'s' if n_src != 1 else ''} in "
                f"{len(cty)} countr{'ies' if len(cty) != 1 else 'y'}. First report "
                f"{fmt_local(first['published'])} by {first['source']}.")
        if figs:
            bluf += " Figures reported: " + ", ".join(f"{f['figure']} ({f['source']})"
                                                      for f in figs[:4]) + "."
        # Speech heard by a machine, with nothing written beside it, never sounds an alarm: a misheard
        # word on one station must not wake anyone. Reporting from any other outlet lifts this.
        if LEVELS.index(level) < LEVELS.index("PRIORITY") and all(m["extra"].get("kind") == "show" for m in ms):
            level = "PRIORITY"
            why.append("Held at Priority: machine-transcribed speech with no other report")
        reports.append({
            "id": first["id"], "headline": rep["title"], "headline_source": rep["source"],
            "headline_url": rep["url"], "level": level, "score": round(score, 1),
            "relevance": rel, "why": why, "categories": cats,
            "primary": max(cats, key=cats.get) if cats else "uncategorized",
            "regions": regions, "countries": [k[0] for k in top_c],
            "first_seen": first["published"], "last_seen": c["last"],
            "n_sources": n_src, "n_reports": len(ms), "sources": srcs,
            # The outlets counted: syndicated copies (a tier 3 outlet running a headline already counted) left out.
            "n_indep": n_src - synd, "n_copies": synd,
            # outlets Piquet read only a headline from (every report of theirs title-only): counted, but thinner.
            "n_heads": sum(1 for s_ in srcs if all(m["title_only"] for m in ms if m["source"] == s_)),
            # Heavy coverage: a story everyone is running. Attention, not urgency, so it is marked as such
            # rather than raised to Flash. A Flash keeps its own mark.
            "heavy": n_src >= CFG.get("heavy_sources", 30) and level != "FLASH",
            "members": members, "figures": figs, "wire": bool(wire_prec),
            "entities": [e for e, _ in ents.most_common(12)],
            "terms": [t for t, _ in sorted(c["vec"].items(), key=lambda x: -x[1])[:8]],
            "coverage": {"owner": dict(own), "country": dict(cty),
                         "tier": dict(Counter(str(t) for t in tiers.values()))},
            "bluf": bluf, "related": []})
    return reports


def doc_dossiers(d):
    """The dossiers an article was pulled for alone: by a dossier's own search, or from an outlet only a
    dossier's focus reads. Empty for everything in the shared picture."""
    own = set((d.get("extra") or {}).get("dossiers") or [])
    s = REG.by_name.get(d.get("source") or "")
    if s and s.get("dossier_only"):
        own |= set(s["dossier_only"])
    return own


def analyze(hours=None):
    from piquet.briefs import module_fresh  # imported when called: defined later
    from piquet.pages import module_topics  # imported when called: defined later
    from piquet.warroom import event_groups, group_summary, incidents_record, load_groups, war_room  # imported when called: defined later
    REG.load()
    hours = hours or CFG.get("analysis_window_hours", 36)
    since = time.time() - hours * 3600
    cols = [k for k in ART_COLS if k != "body"]
    c = db()
    rows = c.execute(f"SELECT {','.join(cols)} FROM articles WHERE published>=? ORDER BY published",
                     (since,)).fetchall()
    docs, todo = [], []
    for r in rows:
        d = dict(zip(cols, r))
        d["extra"] = json.loads(d["extra"]) if d["extra"] else {}
        d["title"] = clean(d["title"])
        if JUNK_TITLE.search(d["title"]):
            continue
        d["title_only"] = not d["fetched"]
        d["text"] = " ".join([d["title"], d["descr"] or "", d["lede"] or ""])
        hit = FEAT.get(d["id"])
        if hit and hit[0] == d["fetched"]:
            d.update(hit[1])
        else:
            todo.append(d)
        docs.append(d)
    # Only new or re-fetched articles are read in full and scored. The body is loaded for them alone.
    bad = set()
    for k in range(0, len(todo), 500):
        part = todo[k:k + 500]
        bodies = dict(c.execute(f"SELECT id, body FROM articles WHERE id IN ({','.join('?' * len(part))})",
                                [d["id"] for d in part]).fetchall())
        for d in part:
            try:
                f = doc_features(d, bodies.get(d["id"]))
            except Exception as e:
                # One odd article must not take every brief down with it. Leave it out and say which.
                log(f"analyze: skipped article {d['id']} ({d['title'][:60]!r}): {e!r}")
                bad.add(d["id"])
                continue
            FEAT[d["id"]] = (d["fetched"], f)
            d.update(f)
    if bad:
        docs = [d for d in docs if d["id"] not in bad]
    live = {d["id"] for d in docs}
    for k in [k for k in FEAT if k not in live]:
        del FEAT[k]
    # Articles pulled only for a dossier's own focus are clustered apart, so they never join, split or
    # raise an event in the shared picture, the briefs, the pages or any other dossier.
    owners = {d["id"]: doc_dossiers(d) for d in docs}
    private = [d for d in docs if owners[d["id"]]]
    docs = [d for d in docs if not owners[d["id"]]]
    reports = cluster_reports(docs)
    preports = cluster_reports(private) if private else []
    for r in preports:
        r["only_for"] = sorted({x for m in r["members"] for x in owners.get(m["id"]) or ()})
    # Tag events with every watched or recently crawled topic that a member headline or lede names.
    tags = all_topics()
    tags.update(module_topics())
    for k, run in kv_get("topic_runs", {}).items():
        # A dossier's own searches never tag the shared picture's events.
        if run.get("terms") and time.time() - run["at"] < hours * 3600 and not run.get("private"):
            tags.setdefault(k, run["terms"])
    trx = {k: PickMatch(v) for k, v in tags.items() if v}
    groups = load_groups()
    for r in reports + preports:
        hay = " ".join(m["title"] + " " + m["lede"] for m in r["members"])
        outlets = " ".join(m["source"] for m in r["members"])
        # A Religion or Sports pick also counts its outlets' names: Catholic Standard, Baptist Press.
        r["topics"] = [k for k, rx in trx.items() if rx.search(hay) or (k.startswith(("Religion: ", "Sports: ")) and rx.own
                                                                          and rx.any.search(hay) and rx.own.search(outlets))]
        if any(k.startswith("Religion: ") for k in r["topics"]):
            from piquet.cip import is_sports  # imported when called: defined later
            if is_sports(r):
                # A faith named in a sports story (a Catholic school's game, "Christian Pulisic") is not the faith's news.
                r["topics"] = [k for k in r["topics"] if not k.startswith("Religion: ")]
        r["groups"] = event_groups(r, hay, groups)
    crossref(reports)
    reports.sort(key=lambda r: (LEVELS.index(r["level"]), -r["score"], -r["last_seen"]))
    # Build the whole new picture aside, then swap it in with one update, so a page request
    # never sees new events beside the old index (an event that "aged out" a moment ago).
    new = {"hot": hot_topics(reports, hours), "war": war_room(reports),
           "generated": time.time(), "window_hours": hours,
           "clusters": [r for r in reports if r["topics"] or (
                            (r["relevance"] > 0 or r["n_sources"] >= 2)
                            and not (r["n_sources"] == 1 and r["coverage"]["tier"] == {"3": 1}
                                     and r["level"] in ("ROUTINE", "PRIORITY")))]}
    new["groups"] = group_summary(new["clusters"], groups)
    new["private"] = sorted(preports, key=lambda r: (LEVELS.index(r["level"]), -r["score"], -r["last_seen"]))
    new.update(index_picture(new))
    PICTURE.update(new)
    with open(os.path.join(DATA, "picture.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in PICTURE.items() if k not in ("index", "slim", "hay", "pindex", "phay")}, f,
                  separators=(",", ":"))
    log(f"analysis: {len(docs)} articles -> {len(reports)} events ({len(PICTURE['clusters'])} kept)")
    try:
        incidents_record()
    except Exception as e:
        log(f"incidents: {e}")
    try:
        from piquet.signals import sig_record  # imported when called: defined later
        sig_record()
    except Exception as e:
        log(f"signals: {e}")
    module_fresh()
    return PICTURE


SLIM_KEYS = ("id", "headline", "headline_source", "headline_url", "level", "score", "regions",
             "countries", "primary", "first_seen", "last_seen", "n_sources", "n_reports", "sources",
             "wire", "topics", "groups", "n_indep", "n_copies", "n_heads")


def spark(members, now, buckets=12, width=2 * 3600):
    """Reports per 2-hour bucket over the last 24 hours, oldest first."""
    out = [0] * buckets
    for m in members:
        b = int((now - m["published"]) // width)
        if 0 <= b < buckets:
            out[buckets - 1 - b] += 1
    return out


def index_picture(pic):
    """The card grid needs one small record per event. Full detail is served per event on open.
    Returns the lookup tables for `pic` without touching it; the caller swaps them in together."""
    now = pic.get("generated") or time.time()
    priv = pic.get("private") or []
    return {"pindex": {r["id"]: r for r in priv},
            "phay": {r["id"]: " ".join(m["title"] + " " + (m["lede"] or "") for m in r["members"][:30]) for r in priv},
            "index": {r["id"]: r for r in pic["clusters"]},
            "hay": {r["id"]: " ".join(m["title"] + " " + (m["lede"] or "") for m in r["members"][:30])
                    for r in pic["clusters"]},
            "slim": [dict({k: r.get(k) for k in SLIM_KEYS},
                            categories=list(r["categories"]), entities=r["entities"][:6],
                            titles=list(dict.fromkeys(m["title"] for m in r["members"]))[:8],
                            n_countries=len(r["coverage"]["country"]),
                            n_core=r["coverage"]["tier"].get("1", 0),
                            recent=sum(1 for m in r["members"] if now - m["published"] < 6 * 3600),
                            spark=spark(r["members"], now))
                     for r in pic["clusters"]]}


def crossref(reports):
    idx = defaultdict(set)
    for i, r in enumerate(reports):
        for e in r["entities"]:
            idx[e].add(i)
    n = len(reports) or 1
    idf = {e: math.log(n / len(s)) for e, s in idx.items()}
    minw = CFG.get("xref_min_weight", 4.0)
    for i, r in enumerate(reports):
        shared = defaultdict(list)
        for e in r["entities"]:
            if len(idx[e]) > 50:
                continue
            for j in idx[e]:
                if j != i:
                    shared[j].append(e)
        links = sorted(((sum(idf[e] for e in es), j, es) for j, es in shared.items()
                        if len(es) >= 2), reverse=True)
        r["related"] = [{"id": reports[j]["id"], "headline": reports[j]["headline"],
                         "shared": es[:5]} for w, j, es in links[:6] if w >= minw]


# ================================================================ profile (tailoring to the reader)

US_STATES = {
    "Alabama": (32.8, -86.8), "Alaska": (64.2, -152.5), "Arizona": (34.3, -111.7), "Arkansas": (34.9, -92.4),
    "California": (37.2, -119.5), "Colorado": (39.0, -105.5), "Connecticut": (41.6, -72.7),
    "Delaware": (39.0, -75.5), "District of Columbia": (38.9, -77.0), "Florida": (28.6, -82.4),
    "Georgia": (32.7, -83.4), "Hawaii": (20.8, -156.3), "Idaho": (44.4, -114.6), "Illinois": (40.0, -89.2),
    "Indiana": (39.9, -86.3), "Iowa": (42.1, -93.5), "Kansas": (38.5, -98.4), "Kentucky": (37.5, -85.3),
    "Louisiana": (31.1, -92.0), "Maine": (45.4, -69.2), "Maryland": (39.0, -76.8),
    "Massachusetts": (42.3, -71.8), "Michigan": (44.3, -85.4), "Minnesota": (46.3, -94.3),
    "Mississippi": (32.7, -89.7), "Missouri": (38.4, -92.5), "Montana": (47.0, -109.6),
    "Nebraska": (41.5, -99.8), "Nevada": (39.3, -116.6), "New Hampshire": (43.7, -71.6),
    "New Jersey": (40.2, -74.7), "New Mexico": (34.4, -106.1), "New York": (42.9, -75.5),
    "North Carolina": (35.6, -79.4), "North Dakota": (47.5, -100.5), "Ohio": (40.3, -82.8),
    "Oklahoma": (35.6, -97.5), "Oregon": (43.9, -120.6), "Pennsylvania": (40.9, -77.8),
    "Rhode Island": (41.7, -71.5), "South Carolina": (33.9, -80.9), "South Dakota": (44.4, -100.2),
    "Tennessee": (35.9, -86.4), "Texas": (31.5, -99.3), "Utah": (39.3, -111.7), "Vermont": (44.1, -72.7),
    "Virginia": (37.5, -78.9), "Washington": (47.4, -120.5), "West Virginia": (38.6, -80.6),
    "Wisconsin": (44.6, -89.9), "Wyoming": (43.0, -107.6), "Puerto Rico": (18.2, -66.5)}
US_ABBR = dict(zip("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
                   "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR".split(), US_STATES))
# Rough country centres. Used only to name the country of a CIP map point.
COUNTRY_PTS = {
    "Canada": (56, -100), "Mexico": (23.6, -102.5), "Cuba": (21.5, -79.5), "Haiti": (19, -72.4),
    "Colombia": (4.6, -74.1), "Venezuela": (7, -66), "Brazil": (-10, -52), "Peru": (-9.2, -75),
    "Ecuador": (-1.5, -78.4), "Argentina": (-34, -64), "Chile": (-33, -71), "Guatemala": (15.6, -90.3),
    "Honduras": (14.8, -86.6), "El Salvador": (13.8, -88.9), "Nicaragua": (12.9, -85.2), "Panama": (8.5, -80),
    "United Kingdom": (54, -2.5), "Ireland": (53.3, -8), "France": (46.6, 2.4), "Germany": (51.1, 10.4),
    "Italy": (42.8, 12.6), "Spain": (40.2, -3.6), "Portugal": (39.6, -8), "Netherlands": (52.2, 5.5),
    "Belgium": (50.6, 4.6), "Poland": (52, 19.4), "Ukraine": (49, 31.4), "Belarus": (53.7, 28),
    "Moldova": (47.2, 28.5), "Romania": (45.9, 25), "Hungary": (47.2, 19.4), "Czech Republic": (49.8, 15.5),
    "Austria": (47.6, 14.1), "Switzerland": (46.8, 8.2), "Sweden": (62, 15), "Norway": (61, 9),
    "Finland": (64, 26), "Denmark": (56, 10), "Estonia": (58.7, 25.5), "Latvia": (56.9, 24.6),
    "Lithuania": (55.3, 23.9), "Greece": (39.1, 22), "Serbia": (44, 20.8), "Bulgaria": (42.7, 25.5),
    "Georgia (country)": (42.3, 43.4), "Armenia": (40.1, 45), "Azerbaijan": (40.3, 47.6),
    "Russia": (56, 45), "Kazakhstan": (48, 67), "Turkey": (39, 35.2), "Israel": (31.4, 34.9),
    "Palestinian Territories": (31.6, 34.6), "Lebanon": (33.9, 35.8), "Syria": (35, 38.5), "Iraq": (33, 43.7),
    "Iran": (32.4, 53.7), "Saudi Arabia": (23.9, 45), "Yemen": (15.6, 48), "United Arab Emirates": (24, 54),
    "Qatar": (25.3, 51.2), "Kuwait": (29.3, 47.6), "Bahrain": (26, 50.6), "Oman": (21.5, 56),
    "Jordan": (31.2, 36.5), "Egypt": (26.8, 30.8), "Libya": (27, 17), "Tunisia": (34, 9.5),
    "Algeria": (28, 2.6), "Morocco": (31.8, -7), "Sudan": (15.5, 30), "South Sudan": (7, 30.5),
    "Ethiopia": (9.1, 40.5), "Eritrea": (15.2, 39.8), "Somalia": (5.2, 46.2), "Kenya": (0, 37.9),
    "Uganda": (1.4, 32.3), "Rwanda": (-2, 30), "DR Congo": (-2.9, 23.6), "Nigeria": (9.1, 8.7),
    "Niger": (17.6, 8.1), "Mali": (17.6, -4), "Burkina Faso": (12.2, -1.6), "Chad": (15.5, 18.7),
    "Cameroon": (5.7, 12.4), "Central African Republic": (6.6, 20.9), "South Africa": (-30.6, 22.9),
    "Mozambique": (-18.7, 35.5), "China": (35.9, 104.2), "Taiwan": (23.7, 121), "Japan": (36.2, 138.3),
    "South Korea": (36.5, 127.9), "North Korea": (40.3, 127.5), "India": (21, 78.9), "Pakistan": (30.4, 69.3),
    "Afghanistan": (33.9, 67.7), "Bangladesh": (23.7, 90.4), "Myanmar": (21.9, 95.9), "Thailand": (15.9, 101),
    "Vietnam": (14.1, 108.3), "Cambodia": (12.6, 105), "Malaysia": (4.2, 102), "Indonesia": (-2.5, 118),
    "Philippines": (12.9, 121.8), "Australia": (-25.3, 133.8), "South China Sea": (12, 114)}

PRIORITIES = [
    ("political", "Politics and government"), ("financial", "Economy and markets"),
    ("military", "Military and defense"), ("conflict / terror", "Conflict and terrorism"),
    ("crime", "Crime and public safety"), ("cyber", "Cyber"), ("disaster", "Disasters and weather"),
    ("health", "Health and outbreaks"), ("energy / infrastructure", "Energy and infrastructure"),
    ("border", "Border and immigration"), ("religious", "Religion")]
BORDER_RX = compile_terms(LEX.get("topics", {}).get("border", []))
PROFILE_DEFAULT = {"country": CFG.get("homefront_country", "United States"), "state": "", "city": "",
                   "lat": None, "lon": None, "radius_km": 300, "priorities": [], "regions": [], "modules": [],
                   "local_sources": [], "ao_places": [], "groups": ["nuclear9", "nato", "un"]}


def profile():
    p = dict(PROFILE_DEFAULT)
    p.update(kv_get("profile", {}) or {})
    return p


def profile_point(p):
    if p.get("lat") not in (None, "") and p.get("lon") not in (None, ""):
        try:
            return float(p["lat"]), float(p["lon"])
        except ValueError:
            pass
    return US_STATES.get(p.get("state") or "") or COUNTRY_PTS.get(p.get("country") or "")


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


_TAILOR = {}


def ao_places(p):
    """Places the reader added to their AO: counties, towns, bases, roads. Three letters or more."""
    return [x.strip() for x in p.get("ao_places") or [] if len(x.strip()) >= 3][:20]


def ao_label(p):
    return ", ".join(x for x in (p.get("city"), p.get("state")) if x) or ", ".join(ao_places(p)[:2])


def tailor_rx(p):
    """Regexes for the reader's city and state. 'Georgia' and 'Washington' are ambiguous,
    so they need the state form ('Georgia's governor' still matches, the country does not)."""
    key = (p.get("city"), p.get("state"), tuple(ao_places(p)))
    if key not in _TAILOR:
        city = p.get("city") or ""
        st = p.get("state") or ""
        crx = re.compile(r"\b" + re.escape(city) + r"\b", re.I) if len(city) >= 3 else None
        prx = re.compile(r"\b(?:" + "|".join(re.escape(x) for x in ao_places(p)) + r")\b", re.I) if ao_places(p) else None
        if st == "Washington":
            srx = re.compile(r"\bWashington state\b|\bWash\.\s", re.I)
        elif st:
            srx = re.compile(r"\b" + re.escape(st) + r"\b")
        else:
            srx = None
        _TAILOR.clear()
        _TAILOR[key] = (crx, srx, prx)
    return _TAILOR[key]


# The country of Georgia, by the words around it, so its news never reads as the state's.
GEORGIA_NATION = re.compile(r"\b(?:Tbilisi|Georgian (?:Dream|government|parliament|foreign|prime|president|opposition|authorities|"
                            r"police|lawmakers|ministry|Orthodox|capital|army|troops)|Georgia['’]s (?:ruling|government|prime minister|"
                            r"president|parliament|foreign|opposition)|Kobakhidze|Ivanishvili|Zourabichvili|Kavelashvili|Abkhazia|"
                            r"South Ossetia|Batumi|Caucasus|EU (?:candidacy|accession))", re.I)
STATE_NAMES = re.compile(r"\b(?:" + "|".join(re.escape(x) for x in sorted(US_STATES, key=len, reverse=True)) + r")\b")


def state_named(rx, r):
    """True when an event is about the reader's state, not passing through it: a headline names it,
    or a lede does that is not listing it among other states ("Texas, Georgia and Ohio"), twice
    over when the event has two reports or more."""
    ms = r["members"][:30]
    if any(rx.search(m["title"]) for m in ms):
        return True
    ledes = [m.get("lede") or "" for m in ms]
    hits = sum(1 for x in ledes if rx.search(x) and len(set(STATE_NAMES.findall(x))) <= 2)
    return hits >= min(2, len(ms))


def tailor(r, p, hay):
    """Why this event matters to this reader: local mention, chosen priorities, chosen regions."""
    crx, srx, prx = tailor_rx(p)
    local = None
    # Georgia has its Berlin, Rome, Vienna and Athens: a town's name in a story set abroad is that
    # place, not the reader's, unless the story names their state too.
    home_c = p.get("country") or "United States"
    abroad = bool(r["countries"]) and r["countries"][0] != home_c and not (srx and srx.search(hay))
    if crx and not abroad and crx.search(hay):
        local = "city"
    elif prx and not abroad and prx.search(hay):
        local = "area"
    elif srx and state_named(srx, r) and not (p.get("state") == "Georgia" and (
            "Georgia (country)" in r["countries"] or GEORGIA_NATION.search(hay))):
        local = "state"
    # A priority counts when it is one of the event's two strongest categories, not a passing mention.
    top2 = sorted(r["categories"], key=lambda k: -r["categories"][k])[:2]
    heads = " ".join(m["title"] for m in r["members"][:10])
    pri = [k for k in p.get("priorities", []) if k in top2
           or (k == "border" and BORDER_RX.search(heads))]
    reg = [x for x in p.get("regions", []) if x in r["regions"]]
    home = p.get("country") and r["countries"][:1] == [p["country"]]
    boost = (18 if local == "city" else 15 if local == "area" else 12 if local == "state" else 0) + 6 * min(2, len(pri)) \
        + (4 if reg else 0) + (3 if home else 0)
    return {"local": local, "pri": pri, "reg": reg, "boost": boost}


# ================================================================ the reader's priorities
# Settings, Priorities: how much each topic, each zone (HOMEFRONT is the reader's own area, CONUS the
# rest of the country, OCONUS everywhere else), each region and each of the reader's own words
# counts, or Off to keep it out of briefs, pushes and alerts. Precedence (Flash to Routine) is never
# changed. The rank only orders a brief, so its bottom line leads with what this reader ranks
# highest and a local Routine story never sits above a Flash abroad that outranks it.

RANK_LEVELS = {"off": None, "low": -15, "normal": 0, "high": 15, "top": 30}
LEVEL_RANK = {"FLASH": 60, "IMMEDIATE": 40, "PRIORITY": 20, "ROUTINE": 0}
_IRX = {"key": None, "rx": {}}


def interest_rxs():
    """The patterns that make an event about each ranked interest (Sports, Entertainment and the rest):
    the lexicon's words, every sport's on the Sports page, and the reader's own words on the Sports
    page, so a team you follow counts as sports wherever it plays. Rebuilt when any of them changes."""
    words = clean(str(interest_cfg("sports").get("words") or ""))
    key = (words, id(LEX), _INT["at"])
    if _IRX["key"] != key:
        out = {k: list(v) for k, v in LEX.get("interests", {}).items()}
        if "sports" in out:
            out["sports"] += [t for x in sports_list().values() for sc in ("national", "international")
                              for t in x.get(sc, [])]
            out["sports"] += [w.strip() for w in words.split(",") if len(w.strip()) >= 2]
        _IRX.update(key=key, rx={k: compile_terms(list(dict.fromkeys(v))) for k, v in out.items()})
    return _IRX["rx"]
RANK_TOPICS = PRIORITIES + [("sports", "Sports"), ("entertainment", "Entertainment and celebrity"),
                            ("science / tech", "Science and technology"), ("lifestyle", "Lifestyle and human interest")]
ZONES = [("homefront", "HOMEFRONT", "Your city, state and AO places"),
         ("conus", "CONUS", "The rest of your country"), ("oconus", "OCONUS", "Everywhere else")]
WORD_KINDS = [("name", "Name (person)"), ("org", "Organization"), ("place", "Place or country"),
              ("headline", "In a headline"), ("phrase", "Anywhere in the story"), ("date", "Date")]
RANK_DEFAULT_TOPICS = {"sports": "low", "entertainment": "low", "lifestyle": "low"}
_WORD_RX = {}


def rank_prefs(p=None):
    """The reader's priorities with defaults filled in. Before Priorities had levels, a checked
    priority meant High, so an old profile keeps what it chose."""
    p = p or profile()
    r = p.get("rank") or {}
    topics = dict(RANK_DEFAULT_TOPICS)
    if not r.get("topics"):
        topics.update({k: "high" for k in p.get("priorities") or []})
    out = {"topics": topics, "zones": {}, "regions": {}, "words": [],
           "country": p.get("country") or CFG.get("homefront_country", "United States")}
    for k in ("topics", "zones", "regions"):
        out[k].update({a: v for a, v in (r.get(k) or {}).items() if v in RANK_LEVELS})
    out["words"] = [w for w in r.get("words") or [] if (w.get("text") or "").strip() and w.get("level") in RANK_LEVELS]
    return out


def rank_clean(b):
    """A Priorities page save, checked: known topics, zones and regions, levels from the list,
    and at most 60 words of 80 characters each with a known kind (a date as YYYY-MM-DD)."""
    lv = lambda v: v if v in RANK_LEVELS else "normal"
    words = []
    for w in (b.get("words") or [])[:60]:
        text, kind = clean(str(w.get("text") or ""))[:80], w.get("kind")
        if kind not in dict(WORD_KINDS) or len(text) < 2:
            continue
        if kind == "date" and not re.fullmatch(r"\d{4}-\d\d-\d\d", text):
            continue
        words.append({"text": text, "kind": kind, "level": lv(w.get("level"))})
    return {"topics": {k: lv((b.get("topics") or {}).get(k)) for k, _ in RANK_TOPICS},
            "zones": {k: lv((b.get("zones") or {}).get(k)) for k, _, _ in ZONES},
            "regions": {k: lv(v) for k, v in (b.get("regions") or {}).items() if k in LEX["regions"] and lv(v) != "normal"},
            "words": words}


def event_topics(r):
    """What an event is about, for ranking: its two strongest categories, border, and each
    interest (sports and the like) its headline names, or two of its reports name."""
    out = set(sorted(r["categories"], key=lambda k: -r["categories"][k])[:2])
    heads = [m["title"] for m in r["members"][:10]]
    if BORDER_RX.search(" ".join([r["headline"]] + heads)):
        out.add("border")
    for k, rx in interest_rxs().items():
        if rx.search(r["headline"]) or sum(1 for h in heads if rx.search(h)) >= 2:
            out.add(k)
    return out


def event_zone(r, t, country):
    """HOMEFRONT when it names the reader's area, CONUS when it happens in the reader's country
    (its first country, or no country and mostly home outlets), else OCONUS. A story abroad that
    only mentions the United States stays OCONUS."""
    if t.get("local"):
        return "homefront"
    if r["countries"][:1] == [country]:
        return "conus"
    cov = (r.get("coverage") or {}).get("country") or {}
    if not r["countries"] and country == "United States" and sum(cov.values()) and cov.get("US", 0) / sum(cov.values()) >= 0.5:
        return "conus"
    return "oconus"


def word_rx(kind, text):
    """The pattern for one of the reader's words. A date matches the ways a story writes it:
    October 11, Oct. 11, 11 October, 10/11 and 2026-10-11."""
    key = (kind, text)
    if key not in _WORD_RX:
        if len(_WORD_RX) > 500:
            _WORD_RX.clear()
        rx = None
        if kind == "date":
            try:
                d = datetime.strptime(text[:10], "%Y-%m-%d")
                sept = r"|Sept\.?" if d.month == 9 else ""
                mon = rf"(?:{d:%B}|{d:%b}\.?{sept})"
                rx = re.compile(rf"\b{mon}\s+{d.day}\b|\b{d.day}\s+{mon}|\b{d:%Y-%m-%d}\b"
                                rf"|\b0?{d.month}/0?{d.day}(?:/(?:{d.year}|{d.year % 100}))?\b", re.I)
            except ValueError:
                pass
        else:
            rx = re.compile(r"\b" + re.escape(text) + r"\b", re.I)
        _WORD_RX[key] = rx
    return _WORD_RX[key]


def word_hit(w, r, hay):
    rx = word_rx(w.get("kind") or "phrase", w["text"].strip())
    if not rx:
        return False
    heads = [r["headline"]] + [m["title"] for m in r["members"][:10]]
    kind = w.get("kind")
    if kind == "headline":
        return any(rx.search(h) for h in heads)
    text = hay or " ".join(m["title"] + " " + (m.get("lede") or "") for m in r["members"][:30])
    if kind == "place" and any(rx.fullmatch(x) for x in (r.get("countries") or []) + (r.get("regions") or [])):
        return True
    if kind in ("name", "org") and any(rx.search(e) for e in r.get("entities") or []):
        return True
    return bool(rx.search(text))


def rank_event(r, t, prefs, hay=""):
    """An event's rank for this reader: precedence and score, plus the reader's topic, zone,
    region and word levels (the strongest raise and the strongest cut each count once, so many
    matching topics do not stack). Off leaves it out, unless something the event matches is
    High or Top, or it is Flash or Immediate. An Off category only counts when it is the event's
    main one and the event is not also about conflict, terror or the military, so muting
    Religion still keeps a bomb threat at a shrine."""
    zone = event_zone(r, t, prefs["country"])
    topics = event_topics(r)
    security = any(r["categories"].get(k, 0) >= 3 for k in ("conflict / terror", "military"))
    hits = []
    for k in topics:
        lv = prefs["topics"].get(k, "normal")
        if lv == "off" and k in r["categories"] and (k != r.get("primary") or security):
            lv = "normal"
        hits.append((f"topic {k}", lv))
    hits.append((zone.upper(), prefs["zones"].get(zone, "normal")))
    hits += [(f"region {g}", prefs["regions"][g]) for g in r.get("regions") or [] if g in prefs["regions"]]
    hits += [(f"\"{w['text']}\"", w["level"]) for w in prefs["words"] if word_hit(w, r, hay)]
    vals = [RANK_LEVELS[lv] for _, lv in hits if lv != "off"]
    adj = max([v for v in vals if v > 0], default=0) + min([v for v in vals if v < 0], default=0)
    offs = [why for why, lv in hits if lv == "off"]
    keep = any(lv in ("high", "top") for _, lv in hits) or r["level"] in ("FLASH", "IMMEDIATE")
    return {"rank": round(LEVEL_RANK[r["level"]] + r["score"] + adj, 1), "zone": zone,
            "off": bool(offs) and not keep, "why": [why for why, lv in hits if lv not in ("normal", "off")] + offs}


# ================================================================ hot topics

HOT_STOP = {"GMT", "UTC", "EST", "EDT", "PST", "PDT", "D.C", "Washington", "Associated Press", "Reuters",
            "Copyright", "All Rights Reserved", "World", "Global", "Image", "Photo", "File", "Getty Images", "AFP"}


def hot_topics(reports, hours):
    """Names that recur across the most events and sources right now. Each count is a
    plain tally of reports, so nothing here is inferred."""
    from piquet.pages import MODULES  # imported when called: defined later
    now = time.time()
    src_names = {n.lower() for n in REG.by_name}
    bag = defaultdict(lambda: {"events": set(), "sources": set(), "recent": 0, "prior": 0, "top": 3})
    watched = all_topics()
    mod_names = {MODULES[m]["name"] for m in MODULES}
    home = CFG.get("homefront_country", "United States")
    for r in reports:
        if r["n_sources"] < 2 and not r["wire"]:
            continue
        keys = set(r["countries"][:2]) | (set(r.get("topics", [])) - mod_names)
        for e in r["entities"][:6]:
            c = countries_in(e) or countries_in(e + ".")
            # "Israeli" and "U.S" name a country already counted. Months and home country are noise.
            keys.add(c.most_common(1)[0][0][0] if c else e)
        for k in keys:
            if not k or k.lower() in src_names or k in ENT_STOP or len(k) < 3 or k == "Global / Unspecified" \
                    or k[:3].lower() in MONTHS and len(k) <= 9 or k == home or k in HOT_STOP:
                continue
            b = bag[k]
            b["events"].add(r["id"])
            b["sources"].update(r["sources"])
            b["top"] = min(b["top"], LEVELS.index(r["level"]))
            for m in r["members"]:
                age = now - m["published"]
                if age < 6 * 3600:
                    b["recent"] += 1
                elif age < 24 * 3600:
                    b["prior"] += 1
    # Fold "Trump" into "Donald Trump" when they cover nearly the same events. Only the
    # strongest candidates are compared, which keeps this fast on a full day of events.
    top_keys = sorted(bag, key=lambda k: -len(bag[k]["sources"]))[:250]
    for k in sorted(top_keys, key=len, reverse=True):
        if k not in bag:
            continue
        for j in top_keys:
            if j != k and j in bag and len(j) < len(k) and re.search(r"\b" + re.escape(j) + r"\b", k) \
                    and len(bag[k]["events"] & bag[j]["events"]) >= 0.5 * len(bag[k]["events"]):
                bag[j]["events"] |= bag[k]["events"]
                bag[j]["sources"] |= bag[k]["sources"]
                bag[j]["recent"] = max(bag[j]["recent"], bag[k]["recent"])
                bag.pop(k)
                break
    bag = {k: bag[k] for k in top_keys if k in bag} | {k: v for k, v in bag.items() if k in watched}
    out = []
    for k, b in bag.items():
        if len(b["events"]) < 2 and k not in watched:
            continue
        rate_now, rate_before = b["recent"] / 6, b["prior"] / 18
        out.append({"name": k, "events": len(b["events"]), "sources": len(b["sources"]),
                    "recent": b["recent"], "prior": b["prior"],
                    "trend": round(rate_now / rate_before, 1) if rate_before else None,
                    "level": LEVELS[b["top"]], "watched": k in watched,
                    "ids": sorted(b["events"], key=lambda i: 0)[:40],
                    "score": len(b["sources"]) + 2 * b["recent"] + 4 * len(b["events"])})
    out.sort(key=lambda x: -x["score"])
    top = out[:24] + [x for x in out[24:] if x["watched"]]
    # Keep an hourly tally per topic so the page can show how coverage moved.
    hist = kv_get("hot_hist", {})
    last = hist.get("_at", 0)
    if now - last > 50 * 60:
        for x in top:
            hist.setdefault(x["name"], []).append([round(now), x["recent"], x["sources"]])
            hist[x["name"]] = hist[x["name"]][-48:]
        hist = {k: v for k, v in hist.items() if k == "_at" or (v and now - v[-1][0] < 3 * 86400)}
        hist["_at"] = now
        kv_set("hot_hist", hist)
    for x in top:
        x["hist"] = [p[1] for p in hist.get(x["name"], [])][-24:]
    return top


# What this file adds, for `from piquet.analysis import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
