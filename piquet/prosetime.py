"""PROSE events in time, place and weight. General rules, no event hard-coded:

- six timestamps kept apart: occurrence, announcement, publication, discovery, update, verification;
- week membership by occurrence (an event reported in the week but occurring before it is "carried over");
- place = where it occurred (dateline, "in <city>", the issuing court or body), not a country merely named;
- weight by consequence and urgency (harm, force, state action, legal or sovereign effect, disruption, time
  pressure), never by subject: a sport, celebrity or zoo story rates high only if its consequences do;
- a gloss when the first report's words overstate what the record says.

Pure functions over Piquet's event dicts (headline, level, why, categories, countries, members[{title, lede,
published, url, source}], first_seen), so every rule has fixtures."""
import re
from datetime import datetime, timedelta

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                          "september", "october", "november", "december"])}
MONTHS.update({m[:3]: v for m, v in list(MONTHS.items())})
MONTHS["sept"] = 9

# Verbs whose act is the event itself (a ruling's date is the judgment, a sentence's the sentencing): occurrence =
# announcement.
ACT_VERBS = re.compile(r"\b(?:ruled?|rules|sentenced?|sentences|convicted?|acquitted?|ordered|orders|announced?|announces|sanction(?:ed|s)?|"
                       r"expel(?:led|s)?|indicted?|charged|pleaded|pleads|signed|signs|approved?|vetoed?|declared?|declares|recalled?|"
                       r"overturn(?:ed|s)?|imposed?|launched?|resigned?|appointed?|elected|voted)\b", re.I)
REL_DAY = re.compile(r"\b(?:on\s+)?(?P<d>monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\b(?P<y>yesterday|overnight|last night)\b|\b(?P<t>today|this morning|tonight)\b", re.I)
ABS_DAY = re.compile(r"\b(?:on\s+)?(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+(?P<mon>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
                     r"|\b(?P<mon2>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(?P<day2>\d{1,2})(?:st|nd|rd|th)?\b", re.I)


def _first_member(e):
    ms = sorted(e.get("members") or [], key=lambda m: m.get("published") or 0)
    return ms[0] if ms else {}


def occurrence(e, tz):
    """(timestamp of the day it occurred, precision, how) for an event, read from its first report's own words
    relative to that report's publication in the event's time zone. Precision "day" when a day is named, "reported"
    when nothing in the words dates it (then the publication day stands, labelled as reported)."""
    m = _first_member(e)
    pub = m.get("published") or e.get("first_seen") or 0
    if not pub:
        return None, "unknown", "no report time"
    pd = datetime.fromtimestamp(pub, tz)
    text = f"{m.get('title', '')}. {m.get('lede', '')}"
    a = ABS_DAY.search(text)
    if a:
        mon = MONTHS.get((a.group("mon") or a.group("mon2") or "").lower().rstrip("."), 0)
        day = int(a.group("day") or a.group("day2") or 0)
        if mon and 1 <= day <= 31:
            yr = pd.year - (1 if mon > pd.month + 1 else 0)
            try:
                d = pd.replace(year=yr, month=mon, day=day, hour=12, minute=0, second=0, microsecond=0)
                if d <= pd + timedelta(days=1):
                    return d.timestamp(), "day", "date named in the report"
            except ValueError:
                pass
    r = REL_DAY.search(text)
    if r:
        base = pd.replace(hour=12, minute=0, second=0, microsecond=0)
        if r.group("d"):
            back = (pd.weekday() - DAYS.index(r.group("d").lower())) % 7
            return (base - timedelta(days=back)).timestamp(), "day", f"'{r.group('d')}' in the report"
        if r.group("y"):
            return (base - timedelta(days=1)).timestamp(), "day", f"'{r.group('y')}' in the report"
        return base.timestamp(), "day", "'today' in the report"
    return datetime(pd.year, pd.month, pd.day, 12, tzinfo=tz).timestamp(), "reported", "no day in the words: the first report's day"


def times(e, tz, discovered=None, updated=None, verified=None):
    """The six timestamps of an event, each None when not known."""
    occ, prec, how = occurrence(e, tz)
    m = _first_member(e)
    ms = e.get("members") or []
    head = f"{m.get('title', '')} {m.get('lede', '')}"
    return {"occurred": occ if prec == "day" else None, "occurred_precision": prec, "occurred_how": how,
            "announced": occ if prec == "day" and ACT_VERBS.search(head) else None,
            "published": m.get("published") or e.get("first_seen"),
            "discovered": discovered if discovered is not None else e.get("first_seen"),
            "updated": updated if updated is not None else (max((x.get("published") or 0) for x in ms) if ms else e.get("last_seen")),
            "verified": verified, "event_day": occ, "tz": str(tz)}


def week_membership(t, start, end):
    """'in-week' (occurred in [start, end)), 'carried-over' (occurred before start, reported or found in the week),
    'later' (occurred after end), or 'reported-in-week' when nothing dates its occurrence."""
    day = t.get("occurred")
    if day is None:
        pub = t.get("published") or 0
        return "reported-in-week" if start <= pub < end else ("carried-over" if pub < start else "later")
    if day < start:
        return "carried-over"
    if day >= end:
        return "later"
    return "in-week"


# ---------------------------------------------------------------- place
DATELINE = re.compile(r"^\s*([A-Z][A-Za-z .'\-]{2,40}?)(?:,\s*([A-Z][\w .'\-]{2,30}))?\s*(?:\((?:AP|Reuters|AFP|UPI|AA|Anadolu)\))?\s*[—–-]{1,2}\s")
IN_PLACE = re.compile(r"\b(?:in|at|near|outside|over|off)\s+(?:the\s+)?([A-Z][a-z]+(?:[ -][A-Z][a-z]+){0,2})")
BODY = re.compile(r"\b(?P<who>(?:State Security|Supreme|High|Constitutional|District|Federal|Military|Appeals?) Court|Court of Cassation|"
                  r"Defen[cs]e Ministry|Foreign Ministry|Ministry of [A-Z][a-z]+|Council of Ministers|Parliament|Cabinet|Government)\b")


def place_of(e, gazetteer, countries):
    """(place, country, how) where the event occurred. gazetteer: {city name: country}; countries: set of country
    names. Order: the first report's dateline; a city or country after 'in/at/over'; the country of an issuing
    court or ministry; else the most-named country, marked 'named' (where it was mentioned, not where it happened)."""
    m = _first_member(e)
    lede, title = m.get("lede") or "", m.get("title") or ""
    d = DATELINE.match(lede)
    if d:
        city = d.group(1).strip().title()
        c = d.group(2).strip() if d.group(2) and d.group(2).strip() in countries else gazetteer.get(city)
        if c:
            return city, c, "dateline"
    for text in (title, lede):
        for mm in IN_PLACE.finditer(text):
            p = mm.group(1)
            if p in countries:
                return p, p, "named as the place"
            if p in gazetteer:
                return p, gazetteer[p], "city named as the place"
    b = BODY.search(f"{title} {lede}")
    if b:
        for c in sorted(countries, key=len, reverse=True):
            if re.search(rf"\b{re.escape(c)}(?:'s|n|ian|ish|i)?\b", f"{title} {lede}"):
                return c, c, f"country of the {b.group('who')}"
    cs = e.get("countries") or []
    return (cs[0], cs[0], "named") if cs else ("", "", "unplaced")


# ---------------------------------------------------------------- consequence and urgency
FORCE = re.compile(r"\b(?:strike[sd]?|airstrike|missile|drone attack|shelling|bomb(?:ing|ed)?|attack(?:ed|s)?|clash(?:es)?|offensive|invasion|"
                   r"intercept(?:ed|s)?|shot down|killed|assassinat\w*|coup|troops? (?:enter|cross)|naval blockade)\b", re.I)
STATE = re.compile(r"\b(?:president|prime minister|government|ministry|military|army|navy|air force|parliament|court|security council|"
                   r"ambassador|embassy|sanctions?|treaty|nato|united nations|un\b|eu\b|kremlin|white house|pentagon)\b", re.I)
LEGAL = re.compile(r"\b(?:ruled?|ruling|verdict|judgment|genocide|convicted|sentenced|retrial|indicted|sanction(?:s|ed)?|expel(?:led|s)?|"
                   r"recognis\w+|recogniz\w+|annex\w*|ceasefire|treaty|veto(?:ed)?|state of emergency|martial law)\b", re.I)
DISRUPT = re.compile(r"\b(?:outage|blackout|grounded|ground stop|cancel(?:led|ed|lations?)|shut(?:down| down)|closed|closure|evacuat\w+|"
                     r"border crossings?|airspace|shipping|strait|pipeline|grid|network goes down)\b", re.I)
HARM = re.compile(r"\b(?:kill(?:s|ed|ing)|dead|deaths?|died in|crush|stampede|explosion|blast|collapse[ds]?|fire kills|flood(?:s|ing)?|"
                  r"earthquake|quake|landslide|crash(?:ed)? (?:kills|leaves)|mass shooting|hostages?)\b", re.I)
URGENT = re.compile(r"\b(?:breaking|imminent|ongoing|under way|underway|now|live|escalat\w+|threat|warns?|alert|emergency|manhunt)\b", re.I)
SCALE_NUM = re.compile(r"\b(\d[\d,]*)\s+(?:people|dead|killed|injured|wounded|flights|passengers|troops|homes|customers)\b", re.I)


def consequence(e):
    """(score 0-100, reasons) from what the event's reports say happened, not what it is about."""
    heads = " ".join([e.get("headline") or ""] + [(m.get("title") or "") for m in (e.get("members") or [])[:12]])
    ledes = " ".join((m.get("lede") or "") for m in (e.get("members") or [])[:6])
    text = f"{heads} {ledes}"
    why, score = [], 0
    cas = 0
    for w in e.get("why") or []:
        mm = re.search(r"Casualty figure .*? up to ([\d,]+)", w)
        if mm:
            cas = max(cas, int(mm.group(1).replace(",", "")))
    if cas:
        score += min(35, 8 + 9 * (len(str(cas)) - 1))
        why.append(f"harm: up to {cas:,} killed, hurt or missing")
    if FORCE.search(heads):
        score += 22
        why.append("use of force in the headlines")
        if len(e.get("countries") or []) >= 2 or (e.get("countries") and STATE.search(heads)):
            score += 28
            why.append("force between or by states")
    elif HARM.search(heads):
        score += 12
        why.append("people harmed in the headlines")
    if STATE.search(heads):
        score += 10
        why.append("a state or international body acts")
    if LEGAL.search(heads):
        score += 14
        why.append("legal, diplomatic or sovereign effect")
    if DISRUPT.search(heads):
        n = max([int(x.replace(",", "")) for x in SCALE_NUM.findall(text)] or [0])
        score += 10 + (8 if n >= 1000 else 0)
        why.append("disruption" + (f" on the scale of {n:,}" if n >= 1000 else ""))
    if URGENT.search(heads):
        score += 6
        why.append("time pressure: still unfolding or threatened")
    return min(100, score), why


LEVEL_FLOOR = {"FLASH": 50, "IMMEDIATE": 28}


def prose_level(e):
    """(level for the PROSE table, reasons): Piquet's own rating, held to what the consequences support. Flash needs
    a consequence score of 50, Immediate 28; below that it prints as Priority with the reason. Subjects are never
    excluded by category."""
    lv = (e.get("level") or "ROUTINE").upper()
    score, why = consequence(e)
    if lv == "FLASH" and score < LEVEL_FLOOR["FLASH"]:
        lv = "IMMEDIATE" if score >= LEVEL_FLOOR["IMMEDIATE"] else "PRIORITY"
        why = why + [f"held at {lv.title()}: consequence score {score} under {LEVEL_FLOOR['FLASH']} for Flash"]
    elif lv == "IMMEDIATE" and score < LEVEL_FLOOR["IMMEDIATE"]:
        lv = "PRIORITY"
        why = why + [f"held at Priority: consequence score {score} under {LEVEL_FLOOR['IMMEDIATE']} for Immediate"]
    return lv, score, why


# ---------------------------------------------------------------- headline glosses
# (overstating words in a headline, words in the reports that narrow it, the gloss printed). General legal and public
# health outcomes, not stories.
GLOSSES = (
    (re.compile(r"\boverturn\w*\s+(?:the\s+)?(?:charges?|conviction)", re.I), re.compile(r"\bretrial|remand\w*|sent (?:it |the case )?back\b", re.I),
     "sentence overturned and a retrial ordered; the charges stand"),
    (re.compile(r"\bguilty of genocide\b", re.I), re.compile(r"\b(?:International Court of Justice|ICJ|top court|world court)\b", re.I),
     "a court of states found state responsibility, not a person's criminal guilt"),
    (re.compile(r"\bmeasles[- ]free\b", re.I), re.compile(r"\belimination status\b", re.I),
     "elimination status lost (sustained spread for 12 months), not a statement about case counts"),
    (re.compile(r"\b(?:will|to) send\s+[\d,]+\s+troops\b", re.I), re.compile(r"\bden(?:y|ies|ied)\b", re.I),
     "the reported deployment was denied"),
)


def gloss(e):
    """The narrowing note for a headline the reports themselves qualify, or ''."""
    head = e.get("headline") or ""
    body = " ".join(f"{m.get('title', '')} {m.get('lede', '')}" for m in (e.get("members") or [])[:15])
    for over, narrow, note in GLOSSES:
        if over.search(head) and narrow.search(body):
            return note
    return ""
