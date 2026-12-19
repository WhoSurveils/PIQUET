"""The War Room: conflict reporting grouped into theaters, the word patterns rebuilt from Settings, Words,
groups such as the Nuclear 9, NATO and the UN, and each theater's maps of incidents.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import base64, csv, hashlib, html, io, json, math, os, re, secrets, threading, time, zipfile, traceback
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ War Room

def theaters_all():
    """Every theater: conflicts.json's, with the reader's edits laid over them, then the ones the reader
    added; each marked custom or retired. The reader's changes live in Piquet's settings, so an update
    to conflicts.json never undoes them."""
    base = [dict(t) for t in conflicts_doc().get("theaters") or []]
    loc = kv_get("theaters_local", {}) or {}
    edits, retired = loc.get("edit") or {}, set(loc.get("retired") or [])
    out = [dict(t, **edits.get(t["id"], {}), custom=False) for t in base]
    out += [dict(t, custom=True) for t in loc.get("add") or [] if t.get("id") not in {x["id"] for x in base}]
    for t in out:
        t["retired"] = t["id"] in retired
    return out


def load_theaters(retired=False):
    th = [dict(t) for t in theaters_all() if retired or not t["retired"]]
    for t in th:
        t["_trx"] = compile_terms(t.get("terms") or ["__none__"])
        t["_srx"] = compile_terms(t["strong"]) if t.get("strong") else None
    return th


WARLIKE = {"military", "conflict / terror"}
# A headline that says fighting, not just deaths: "killed" alone is a bus crash as often as a strike.
def war_head():
    return compile_terms([t for k in WARLIKE for t in LEX["categories"][k]
                          if t not in ("killed", "casualt*", "explosion*", "attack*", "bomb", "siege")]
                         + ["strike*", "struck", "shell*", "ceasefire", "truce", "front", "offensive", "war",
                            "peace talks", "peace deal", "peace plan", "peace proposal*", "guards", "mines", "seize*",
                            "seizure", "intercept*", "raid*", "clash*", "ambush*"])


WAR_HEAD = war_head()


def lex_apply():
    """Rebuild every pattern made from the word lists, after Settings, Words saves them."""
    from piquet.notify import _FRX  # imported when called: defined later
    # share: each file that reads these holds them, so they are set anew in all of them.
    share("LEX", lex_load())
    share("CATS", {k: compile_terms(cat_terms(k)) for k in LEX["categories"]})
    share("T1", compile_terms(LEX["triggers"]["tier1"]))
    share("T2", compile_terms(LEX["triggers"]["tier2"]))
    share("BORDER_RX", compile_terms(LEX.get("topics", {}).get("border", [])))
    share("WAR_HEAD", war_head())
    _FRX.clear()


# Accidents and disasters, which kill without a war: they join a theater only by its own names.
MISHAP = re.compile(r"\b(?:bus|coach|train|truck|lorry|car|road|traffic|boat|ferry|plane|helicopter) (?:crash|accident|collision|overturn\w*|plunge\w*)|"
                    r"\b(?:overturn\w*|derail\w*|capsiz\w*|stampede|landslide|flood\w*|earthquake|quake|cyclone|typhoon|"
                    r"hurricane|wildfire|blaze|building collapse|food poisoning|outbreak)\b|"
                    # An industrial fire or blast (a gas-complex fire in Libya's war toll).
                    r"\b(?:fire|blaze|explosion|blast|leak|collapse)\b[^.]{0,60}\b(?:gas|oil|chemical|industrial|power|fuel|fireworks?)?\s*"
                    r"(?:complex|plant|refinery|factory|facility|mine|depot|warehouse|pipeline|field|well|station|terminal)\b|"
                    r"\b(?:gas|oil|chemical|industrial|mine|mining|factory|refinery|pipeline|workplace|construction) (?:fire|blaze|explosion|blast|leak|accident|collapse)\b|"
                    r"\b(?:gas leak|gas cylinder|boiler)\b", re.I)
# A report that blames a blast on an attack: then it is the war's, whatever burned.
MISHAP_ATTACK = re.compile(r"\b(?:attack\w*|strike\w*|struck|drones?|missiles?|rockets?|shell\w*|sabotag\w*|militants?|gunmen|insurgents?|"
                           r"rebels?|bomb\w*|IED|suicide)\b", re.I)


def mishap(text):
    """Whether a headline reports an accident or disaster that no attack is blamed for."""
    return bool(MISHAP.search(text or "")) and not MISHAP_ATTACK.search(text or "")


def war_room(reports):
    """Group conflict reporting into the theaters in conflicts.json. Counts and figures only."""
    from piquet.briefs import posted_at, read_url  # imported when called: defined later
    now = time.time()
    theaters = load_theaters()
    out = {t["id"]: {"id": t["id"], "name": t["name"], "kind": t.get("kind", ""), "countries": t["countries"],
                     "events": [], "sources": set(), "reports": 0, "recent": 0, "prior": 0, "top": 3,
                     "cas": [], "spark": [0] * 12} for t in theaters}
    other = defaultdict(list)
    # Each country a theater is about, so a place-word cannot pull in a story that is mainly another theater's
    # ("gangs" put a Zamfara, Nigeria clash and its dead under Haiti).
    owned = {c for t in theaters for c in t["countries"]}
    for r in reports:
        heads = " ".join(m["title"] for m in r["members"][:12])
        # Fighting in the headlines, not a mishap and not a passing word in the text.
        ms12 = r["members"][:12]
        warlike = bool(WARLIKE & set(r["categories"])) and not mishap(r["headline"]) and (
            bool(WAR_HEAD.search(r["headline"])) or sum(1 for m in ms12 if WAR_HEAD.search(m["title"])) >= 2)
        hit, how = [], {}
        for t in theaters:
            # A theater's country counts when the event is mainly about it (one of its first two countries,
            # three for a theater of two sides), not when a report mentions it in passing.
            cs = [c for c in t["countries"] if c in r["countries"][:3 if t.get("both") else 2]]
            named = len(cs) >= 2 if t.get("both") else bool(cs)
            strong = bool(t["_srx"] and t["_srx"].search(heads))
            lead = (r.get("countries") or [""])[0]
            elsewhere = bool(lead) and lead in owned and lead not in t["countries"] and lead not in (t.get("near") or [])
            if strong or (warlike and (named or (t["_trx"].search(heads) and not elsewhere)) and (not t.get("both") or named)):
                hit.append(t["id"])
                # How plainly it belongs: its own headline names the theater's groups (3) or places (2), or less (1).
                h = r["headline"]
                how[t["id"]] = 3 if t["_srx"] and t["_srx"].search(h) else 2 if (
                    t["_trx"].search(h) or any(c in t["countries"] for c, _ in countries_in("", h))) else 1
        if not hit:
            if warlike and r["n_sources"] >= 2 and r["countries"] and r["countries"][0] != "United States":
                other[r["countries"][0]].append(r["id"])
            continue
        if any(how[x] == 3 for x in hit):
            # Named by a theater's own groups (Houthis, Hamas): the theaters it only shares a country with drop out.
            hit = [x for x in hit if how[x] == 3]
        # Two theaters at most, and the second only when it belongs as plainly as the first: a story counted in two
        # theaters is two of its dead in any sum across them.
        top = max(how[x] for x in hit)
        for tid in sorted((x for x in hit if how[x] == top), key=lambda x: -how[x])[:2]:
            o = out[tid]
            o["events"].append(r)
            o.setdefault("how", {})[r["id"]] = how[tid]
            o["sources"].update(r["sources"])
            o["reports"] += r["n_reports"]
            o["top"] = min(o["top"], LEVELS.index(r["level"]))
            for m in r["members"]:
                age = now - m["published"]
                if age < 12 * 3600:
                    o["recent"] += 1
                elif age < 36 * 3600:
                    o["prior"] += 1
                b = int(age // (3 * 3600))
                if 0 <= b < 12:
                    o["spark"][11 - b] += 1
            for f in r["figures"]:
                if CAS.search(f["figure"]) or CAS2.search(f["figure"]) or CAS3.search(f["figure"]):
                    o["cas"].append({"figure": f["figure"], "source": f["source"], "event": r["id"]})
    try:
        battle_save({tid: o["events"] for tid, o in out.items()})
    except Exception as e:
        log(f"battle tracking: {e}")
    res = []
    for o in out.values():
        # The lead is what belongs to this theater most plainly: named by its own terms first, then by precedence.
        evs = sorted(o["events"], key=lambda r: (-o.get("how", {}).get(r["id"], 1), LEVELS.index(r["level"]), -r["n_sources"]))
        rate_now, rate_before = o["recent"] / 12, o["prior"] / 24
        res.append({**{k: o[k] for k in ("id", "name", "kind", "countries", "reports", "recent", "prior", "spark")},
                    "n_events": len(evs), "n_sources": len(o["sources"]),
                    "level": LEVELS[o["top"]] if evs else None,
                    "trend": round(rate_now / rate_before, 1) if rate_before else None,
                    "lead": [{"id": r["id"], "headline": r["headline"], "source": r["headline_source"],
                              "level": r["level"], "n_sources": r["n_sources"], "last_seen": r["last_seen"],
                              "url": read_url(r), "posted": posted_at(r)} for r in evs[:4]],
                    "ids": [r["id"] for r in evs[:60]], "figures": o["cas"][:8],
                    "last_seen": max((r["last_seen"] for r in evs), default=0)})
    res.sort(key=lambda x: (x["level"] is None, LEVELS.index(x["level"]) if x["level"] else 9, -x["reports"]))
    others = sorted(({"country": k, "ids": v, "n": len(v)} for k, v in other.items()), key=lambda x: -x["n"])
    return {"theaters": res, "other": others[:20]}


# ---------------------------------------------------------------- battle tracking
# Each theater event's figures, as its reports give them, kept by event in the battle table for 45 days
# so the War Room can add them up: the killed and wounded, civilians, strikes by kind and by whom, drones
# and missiles launched and downed, equipment lost, ships hit. A record is the event's latest reading,
# so an event that grows is updated, never counted twice. All as reported: sides' claims are their own.

BATTLE_KEEP = 45 * 86400
BATTLE_NUM = r"(\d{1,3}(?:,\d{3})+|\d+)"
# A count stands alone: Ka-52, Su-57 and S-400 are models, not 52 helicopters.
BATTLE_AT = r"(?<![\w-])" + BATTLE_NUM
CIVIL = re.compile(r"\b(?:civilians?|children|kids|women|residents|residential|hospitals?|schools?|shelters?|aid workers?|"
                   r"refugees?|markets?|apartments?|homes?|houses?|journalists?|medics?|ambulances?|mosques?|churches?|camps?)\b", re.I)
STRIKE_RX = {k: re.compile(r"\b(?:" + v + r")\b", re.I) for k, v in {
    "air": r"air ?strikes?|airstrikes?|air raids?|bombing|bombed|bombs|warplanes?",
    "missile": r"missiles?|ballistic|rockets?",
    "drone": r"drones?|UAVs?|Shaheds?",
    "artillery": r"shell(?:ing|ed)|artillery|mortars?|howitzers?",
    "ground": r"offensive|assault|incursion|raids?|raided|ground (?:attack|operation)s?|clash(?:es|ed)|ambush(?:ed)?",
    "sea": r"naval|warships?",
    "other": r"strikes?|struck|attacks?|attacked"}.items()}
DRONES = re.compile(BATTLE_AT + r"\s+(?:[\w-]+\s+){0,2}?(?:drones|UAVs|Shaheds|unmanned aerial vehicles)\b", re.I)
MISSILES = re.compile(BATTLE_AT + r"\s+(?:[\w-]+\s+){0,2}?(?:missiles|rockets)\b", re.I)
DOWNED = re.compile(r"\b(?:shot down|intercepted|downed|destroyed|neutrali[sz]ed|repelled)\b", re.I)
DOWNED_N = re.compile(BATTLE_AT + r"\s+(?:of them\s+)?(?:were|was|have been|had been)\s+(?:shot down|intercepted|downed|neutrali[sz]ed)\b", re.I)
EQUIP = re.compile(BATTLE_AT + r"\s+(?:[\w-]+\s+){0,2}?(tanks?|armou?red vehicles?|armou?red personnel carriers?|APCs?|IFVs?|aircraft|"
                   r"fighter jets?|helicopters?|artillery (?:systems?|pieces?|guns?)|howitzers?|air[- ]defen[cs]e systems?|radars?|"
                   r"launchers?|military vehicles?|boats?)\b[^.]{0,40}?\b(?:destroyed|damaged|lost|hit|downed|shot down|knocked out|disabled|struck)\b", re.I)
SHIPS_N = re.compile(BATTLE_AT + r"\s+(?:[\w-]+\s+){0,2}?(?:ships|vessels|tankers|boats)\b[^.]{0,40}?\b(?:hit|struck|attacked|targeted|seized|"
                     r"boarded|hijacked|sank|sunk|damaged)\b", re.I)
SHIP_HIT = re.compile(r"\b(?:ship|vessel|tanker|freighter|cargo ship|bulk carrier|container ship|merchant ship|warship|destroyer|frigate)s?\b"
                      r"[^.]{0,60}?\b(?:hit|struck|attacked|targeted|seized|boarded|hijacked|sank|sunk|damaged|ablaze|on fire|fired (?:on|at|upon))\b|"
                      r"\b(?:attack(?:ed|s)?(?: on)?|struck|hit|seized|boarded|hijacked|targeted)\b[^.]{0,30}?\b(?:ship|vessel|tanker|freighter|warship)s?\b", re.I)
# "destroyed 3 tanks and 5 armoured vehicles": the verb first, then a list of what it hit.
EQUIP_AFTER = re.compile(r"\b(?:destroyed|damaged|hit|downed|shot down|knocked out|disabled|struck|lost)\b([^.]{0,100})", re.I)
EQUIP_ITEM = re.compile(BATTLE_AT + r"\s+(?:[\w-]+\s+){0,2}?(tanks?|armou?red vehicles?|armou?red personnel carriers?|APCs?|IFVs?|aircraft|"
                        r"fighter jets?|helicopters?|artillery (?:systems?|pieces?|guns?)|howitzers?|air[- ]defen[cs]e systems?|radars?|launchers?|"
                        r"military vehicles?|boats?)\b", re.I)
WORD_NUMS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                        "sixteen seventeen eighteen nineteen twenty".split()) if i}
# A number word before a word ("four people", "three of them"), or ending a clause right after a verb that counts
# ("strike kills four", "attacks, killing one").
WORD_NUM_RX = re.compile(r"\b(" + "|".join(WORD_NUMS) + r")\b(?=\s+(?:of them|[a-z]))", re.I)
WORD_NUM_END = re.compile(r"\b(kills|killed|killing|wounds|wounded|wounding|injures|injured|injuring) (" + "|".join(WORD_NUMS) + r")\b(?=\s*(?:[,.;:!?]|$))", re.I)
EQUIP_KIND = (("tanks", r"tank"), ("armoured vehicles", r"armou?red|APC|IFV|military vehicle"), ("aircraft", r"aircraft|jet|helicopter"),
              ("artillery", r"artillery|howitzer|launcher"), ("air defence", r"air[- ]defen|radar"), ("boats", r"boat"))
BATTLE_NUMS = ("killed", "wounded", "missing", "civ_killed", "civ_hurt", "drones", "drones_down", "missiles", "missiles_down", "ships_n") + \
    tuple("eq_" + k for k, _ in EQUIP_KIND)


def bnum(x):
    """A count in figures, or None for a year (2023 deaths)."""
    return None if YEAR_NUM.fullmatch(x) else int(x.replace(",", ""))


def battle_report(title, lede):
    """The battle figures one report gives, sentence by sentence, leaving out running totals."""
    out = dict.fromkeys(BATTLE_NUMS, 0)
    if CUMULATIVE.search(title):
        return out  # a running-total report (losses since the invasion began): its figures go to the baseline
    whole = title + " " + lede
    for sent, head in fig_sentences(lede, title):
        if CUMULATIVE.search(sent):
            continue
        sent = WORD_NUM_RX.sub(lambda m: str(WORD_NUMS[m.group(1).lower()]), sent)
        sent = WORD_NUM_END.sub(lambda m: f"{m.group(1)} {WORD_NUMS[m.group(2).lower()]}", sent)
        civ = bool(CIVIL.search(sent))
        # A war's figure to date ("400,000 Russians killed fighting in the war", "lost 1.1 million troops") or a
        # month's or year's is not one event's: it goes to the baseline, never into the sums.
        whole_war = bool(WAR_TOTAL.search(sent) or LOST_N.search(sent))
        long_period = bool(TOLL_LONG.search(sent))
        if long_period:
            continue
        for rx in (CAS, CAS2, CAS3):
            for m in rx.finditer(sent):
                n = cas_count(m, False)
                kind = fig_key(m.group(0))[:4]
                if not n or n >= WAR_SIZE or (whole_war and n >= 100):
                    continue
                k = {"dead": "killed", "hurt": "wounded", "miss": "missing"}.get(kind)
                if k:
                    out[k] = max(out[k], n)
                    if civ and k != "missing":
                        out["civ_killed" if k == "killed" else "civ_hurt"] = max(out["civ_killed" if k == "killed" else "civ_hurt"], n)
        for rx, k in ((DRONES, "drones"), (MISSILES, "missiles")):
            if WAR_SPAN.search(sent):
                continue
            for m in rx.finditer(sent):
                n = bnum(m.group(1))
                if n:
                    # "120 drones overnight, 90 of them were shot down": a verb past the next count is that count's.
                    after = re.split(r"\d", sent[m.end():m.end() + 40], maxsplit=1)[0]
                    key = k + "_down" if DOWNED.search(sent[max(0, m.start() - 30):m.start()] + after) else k
                    out[key] = max(out[key], n)
            # "95 of them were shot down": the report says what "them" were somewhere.
            if (k == "drones" and re.search(r"\b(?:drones?|UAVs?)\b", whole, re.I)) and not re.search(r"\bmissiles?\b", sent, re.I) or \
                    (k == "missiles" and re.search(r"\b(?:missiles?|rockets?)\b", sent, re.I)):
                for m in DOWNED_N.finditer(sent):
                    n = bnum(m.group(1))
                    if n:
                        out[k + "_down"] = max(out[k + "_down"], n)
        found = [(m.group(1), m.group(2)) for m in EQUIP.finditer(sent)]
        for v in EQUIP_AFTER.finditer(sent):
            found += [(m.group(1), m.group(2)) for m in EQUIP_ITEM.finditer(v.group(1))]
        for num, what in found:
            n = bnum(num)
            kind = next((k for k, rx in EQUIP_KIND if re.search(rx, what, re.I)), None)
            if n and kind:
                out["eq_" + kind] = max(out["eq_" + kind], n)
        for m in SHIPS_N.finditer(sent):
            n = bnum(m.group(1))
            if n:
                out["ships_n"] = max(out["ships_n"], n)
    return out


BASE_KINDS = {"dead": "killed", "hurt": "wounded", "casu": "casualties", "miss": "missing", "move": "displaced"}
# Not a war's dead at all: an epidemic's or a disaster's toll ("Ebola death toll rises to 5,387").
NOT_WAR_TOLL = re.compile(r"\b(?:Ebola|cholera|measles|mpox|monkeypox|malaria|dengue|Marburg|meningitis|diphtheria|polio|anthrax|"
                          r"virus|viral|epidemic|pandemic|outbreak|disease|infections?|infected|cases|COVID(?:-19)?|coronavirus|"
                          r"flu|influenza|heatwave|heat wave|drought|floods?|flooding|earthquake|quake|landslide|cyclone|hurricane|"
                          r"typhoon|road accidents?|traffic accidents?|snakebites?)\b", re.I)
# A war's total, not one strike's: a toll "since", "so far", "in total" or "during the war".
WAR_TOTAL = re.compile(r"\b(?:since|so far|to date|in total|total|overall|cumulative|during the (?:\w+ )?(?:war|conflict)|"
                       r"(?:war|conflict|fighting) (?:that )?(?:has )?(?:left|killed)|in the (?:\w+ )?war)\b", re.I)
# A part of a toll, not the toll: the journalists, aid workers or children among the dead.
TOLL_PART = re.compile(r"\b(?:identif\w+|including|among (?:them|those|the dead)|of whom|journalists?|aid workers?|medics?|doctors?|"
                       r"UN staff|employees|children|women)\b", re.I)
# "Russia has lost 1,535,870 troops": a loss count in the form armies give them.
LOST_N = re.compile(r"\blost\s+(?:around\s+|about\s+|some\s+|over\s+|more than\s+)?" + r"(\d{1,3}(?:,\d{3})+|\d+)" +
                    r"\s+(?:troops|soldiers|personnel|servicemen|fighters)\b", re.I)
ONE_INCIDENT = re.compile(r"\b(?:strike|attack|blast|bombing|explosion|crash|collapse|raid|shooting|stabbing|massacre|ambush|fire|"
                          r"earthquake|quake|floods?|flooding|storm|cyclone|hurricane|typhoon|landslide|stampede|outbreak)\b", re.I)
# A period's toll, not the war's: the past day's losses, a year's, or what a figure rose by.
TOLL_PERIOD = re.compile(r"\b(?:(?:this|last|past) (?:day|month|week|year)|(?:in|over) (?:a|one|the past|the last) day|24 hours|overnight|"
                         r"monthly|weekly|daily|annual|yearly|up by|rose by|rises by|since (?:the )?(?:ceasefire|truce))\b", re.I)
# A month's, a year's or a stretch of months' figure: never one event's, whatever its size.
TOLL_LONG = re.compile(r"\b(?:(?:this|last|past|previous) (?:month|week|year|\d+ (?:days|weeks|months))|in (?:the )?(?:first|past|last) "
                       r"(?:\w+ )?(?:months?|weeks?|years?)|monthly|weekly|annual|yearly|a month|per month|(?:in|over|within) (?:a|one|the) (?:week|month)|"
                       r"(?:in|over) (?:the )?(?:past|last) (?:\d+|two|three|four|five|six|seven|ten|few|several) days|"
                       r"(?:in|during|throughout|since) (?:January|February|March|April|May|June|July|August|September|October|November|December)\b)", re.I)
# Since the war began, so far, to date: a count over the whole war, whatever it counts (drones, missiles).
WAR_SPAN = re.compile(r"\b(?:since (?:the )?(?:start|beginning|outbreak|war|conflict|invasion|full-scale|february|\d{4})|so far|to date|"
                      r"during the (?:\w+ )?(?:war|conflict|invasion)|over the course of the war)\b", re.I)
# A death toll this large is a war's to date, even when the headline does not say "since".
WAR_SIZE = 1000
# The most one event plausibly gives, each kind: a figure past it (a war's or month's total that slipped through)
# is left out of the sums and listed with its report, so it can be checked.
EVENT_CAP = {"killed": 999, "wounded": 1999, "missing": 999, "civ_killed": 999, "civ_hurt": 1999, "drones": 2000,
             "drones_down": 2000, "missiles": 500, "missiles_down": 500, "ships_n": 30}


def not_war_toll(text):
    """An epidemic's or a disaster's toll, and no attack said: "Ebola death toll rises", not "26 killed in Mambasa amid
    Ebola crisis" by gunmen ."""
    return bool(NOT_WAR_TOLL.search(text or "")) and not re.search(r"\b(?:attack\w*|gunmen|militants?|rebels?|fighters|insurgents?|"
                                                                    r"jihadists?|massacre\w*|raids?|clash\w*|ambush\w*|strikes?|shell\w*|"
                                                                    r"bomb\w*|drones?|ADF|M23|killed by)\b", text or "", re.I)


def baseline_facts(title, lede, source="", url="", ts=0):
    """The running totals a report gives (killed to date, wounded since the war began): what the battle
    sums leave out, kept as a theater's baseline. [{kind, value, source, url, ts, text}]."""
    out = []
    if NOT_WAR_TOLL.search(title or ""):
        return out  # an epidemic's or a disaster's toll, whatever its sentences say
    for sent, head in fig_sentences(lede, title):
        if NOT_WAR_TOLL.search(sent):
            continue
        # A war's figure to date, not a period's (September's losses) or one strike's toll.
        big = any(bnum(m.group(1)) and bnum(m.group(1)) >= WAR_SIZE for m in CAS3.finditer(sent) if m.group(1)[:1].isdigit())
        if not (WAR_TOTAL.search(sent) or big) or ONE_INCIDENT.search(sent) or TOLL_PART.search(sent) or TOLL_PERIOD.search(sent):
            continue
        for m in LOST_N.finditer(sent):
            out.append({"kind": "casualties", "value": int(m.group(1).replace(",", "")), "source": source, "url": url, "ts": ts,
                        "text": clean(sent)[:240]})
        for rx in (CAS, CAS2, CAS3):
            for m in rx.finditer(sent):
                if YEAR_NUM.fullmatch(m.group(1)) or not m.group(1).replace(",", "").isdigit():
                    continue
                kind = BASE_KINDS.get(fig_key(m.group(0))[:4])
                if kind:
                    out.append({"kind": kind, "value": int(m.group(1).replace(",", "")), "source": source, "url": url, "ts": ts,
                                "text": clean(sent)[:240]})
    return out


def side_rxs(t):
    """For each side of a theater, the pattern that says it struck: Russian drones, strikes by Israel."""
    sides = t.get("sides") or {c: [c] for c in t.get("countries", [])}
    act = (r"(?:air ?strikes?|airstrikes?|strikes?|missiles?|drones?|attacks?|shelling|bombing|raids?|offensive|forces|troops|army|"
           r"military|navy|jets|warplanes|fighters|gunmen|fired|launched|struck|hit|shelled|bombed|attacked|killed|seized|targeted)")
    out = {}
    for name, words in sides.items():
        w = "|".join(re.escape(x) for x in sorted(words, key=len, reverse=True))
        out[name] = re.compile(r"\b(?:" + w + r")(?:'s|’s)?\b(?:\s+[\w-]+){0,2}?\s+" + act + r"\b|"
                               r"\b(?:strikes?|attacks?|shelling|bombing|fire|raids?)\s+by\s+(?:the\s+)?(?:" + w + r")\b")
    return out


def consensus(vals):
    """The highest count a third of the reports giving one reach (two at least, with three or more)."""
    vals = sorted((v for v in vals if v), reverse=True)
    return 0 if not vals else vals[max(2, math.ceil(len(vals) / 3)) - 1] if len(vals) >= 3 else vals[0]


# ---- One incident, one count (one Zamfara clash counted twice as 50 and 50, one Libyan gas-plant
# blast's four hurt counted twice, 44 and 49 for one wave of ADF raids added to 93). Before any sum, the events of a
# theater are matched: reports within TOLL_DAYS that name the same place or group, with tolls close enough to be one
# count told twice, are one incident, its toll the range its reports give (never their sum). A report of the same day
# with the same small toll and nothing else in common is a possible copy: it adds only to the top of the range.
TOLL_DAYS = 3
TOLL_NEAR = (0.25, 5)      # tolls are one count told twice within 25% or 5 of each other
TOLL_COPY_MAX = 10         # a same-day, same-toll report with no shared name: a possible copy up to this size
TOLL_STOP = set("""a an the and or of in on at to for from by with after as over near into amid says say said reports report reported
    reportedly killed kill kills dead die died death deaths toll wounded injured hurt people least more than some about nearly up
    attack attacks attacked strike strikes clash clashes fighting fighters gunmen armed forces troops police army military village
    town city region state province district north south east west northern southern eastern western central new latest update
    breaking live video photos monday tuesday wednesday thursday friday saturday sunday january february march april may june july
    august september october november december week day today yesterday night overnight local officials official government
    two three four five six seven eight nine ten dozen dozens hundreds""".split())


TOLL_STOP3 = set("one but its has had have was were are not who all new out how why big").union({"after", "before", "while"})


# One group under its several names, so two outlets naming it differently still name the same group
# ("ADF" and "Islamic State-linked gunmen" for one wave of raids in Ituri).
TOLL_ALIASES = [("adf", r"\bADF\b|Allied Democratic Forces|Islamic State[- ]linked|IS[- ]linked|ISCAP|Islamic State Central Africa"),
                ("iswap", r"\bISWAP\b|Islamic State West Africa|Boko Haram"),
                ("jnim", r"\bJNIM\b|Jama'?at Nusrat al-Islam"),
                ("m23", r"\bM23\b|AFC/M23|March 23 Movement"),
                ("rsf", r"\bRSF\b|Rapid Support Forces"),
                ("houthis", r"Houthis?|Ansar Allah"),
                ("viv-ansanm", r"Viv Ansanm|400 Mawozo|Gran Grif")]
TOLL_ALIAS_RX = [(k, re.compile(v, re.I)) for k, v in TOLL_ALIASES]


def toll_names(text):
    """The names a report's words give an incident by: places, groups and people (capitalised words, and pairs of them),
    leaving out countries, their people's names and common words."""
    from piquet.military import dep_country_terms  # imported when called: defined later
    terms = dep_country_terms()
    ws = re.findall(r"[A-Z][\w'’-]+", text or "")
    out = {"@" + k for k, rx in TOLL_ALIAS_RX if rx.search(text or "")}
    for w in ws:
        k = re.sub(r"['’]s$", "", w).lower()
        # A country's own name or its people's (Nigeria, Nigerian, Libyan) says little; a province the lexicon files
        # under it (Zamfara) is a place.
        own = k in terms and (k == terms[k].lower() or k[:4] == terms[k].lower()[:4])
        if len(k) >= 4 and k not in TOLL_STOP and not own and not k.isdigit():
            out.add(k)
    return out


def toll_words(text):
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in TOLL_STOP and w not in TOLL_STOP3}


def toll_near(a, b):
    """Whether two tolls of one kind can be one count told twice: both given and close, or either not given."""
    if not a or not b:
        return True
    lo, hi = min(a, b), max(a, b)
    return hi - lo <= TOLL_NEAR[1] or hi <= lo * (1 + TOLL_NEAR[0])


def toll_incidents(evs):
    """Events [{id, ts, killed, wounded, text, ...}] as incidents: [{events, killed: [lo, hi], wounded: [lo, hi],
    copies: [events that may be copies]}], oldest first. A totals' low end is the sum of each incident's low, its high
    end each incident's high plus the possible copies."""
    incs = []
    for e in sorted(evs, key=lambda e: e["ts"]):
        names, words = toll_names(e.get("text") or ""), toll_words(e.get("text") or "")
        best = None
        for inc in incs:
            if abs(e["ts"] - inc["last"]) > TOLL_DAYS * 86400:
                continue
            if not (toll_near(e["killed"], inc["killed"][0]) and toll_near(e["wounded"], inc["wounded"][0])):
                continue
            if not ((e["killed"] and inc["killed"][0]) or (e["wounded"] and inc["wounded"][0])):
                continue
            shared = names & inc["names"]
            alike = len(words & inc["words"]) / max(1, min(len(words), len(inc["words"])))
            twin = e["killed"] == inc["killed"][0] and e["wounded"] == inc["wounded"][0] and e["wounded"] > 0 and abs(e["ts"] - inc["last"]) <= 86400
            if shared or alike >= 0.5 or (twin and alike >= 0.3):
                best = inc
                break
        if best:
            best["events"].append(e)
            for k in ("killed", "wounded"):
                if e[k]:
                    best[k] = [min(best[k][0] or e[k], e[k]), max(best[k][1], e[k])]
            best["names"] |= names
            best["words"] |= words
            best["last"] = max(best["last"], e["ts"])
            continue
        # Both naming places, none shared (Kharkiv and Kherson): two incidents, not a copy.
        same = next((inc for inc in incs if abs(e["ts"] - inc["last"]) <= 86400 and 0 < e["killed"] <= TOLL_COPY_MAX
                     and inc["killed"][0] == e["killed"] and inc["wounded"][0] == e["wounded"]
                     and not (names and inc["names"] and not names & inc["names"])), None)
        if same:
            same["copies"].append(e)
            continue
        incs.append({"events": [e], "killed": [e["killed"], e["killed"]], "wounded": [e["wounded"], e["wounded"]], "copies": [],
                     "names": names, "words": words, "last": e["ts"], "ts": e["ts"]})
    for inc in incs:
        inc.pop("names"), inc.pop("words"), inc.pop("last")
    return incs


# ---- When it happened (six killed in Matamoros on Oct. 29 were counted on 13 Nov, the day the
# story was read). A report's own date for its dead, from a sentence that gives a toll: "killed Oct. 29", "on Tuesday",
# "yesterday". Resolved against the report's publication; none found, the publication day stands.
EV_MONTHS = {m[:3].lower(): i + 1 for i, m in enumerate(("January February March April May June July August September October "
                                                         "November December").split())}
EV_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
EV_CAS = re.compile(r"\b(?:kill\w*|dead|died|death\w*|wound\w*|injur\w*|hurt|slain|massacre\w*|attack\w*|clash\w*|strike\w*|blast|explosion)\b", re.I)
EV_NOT = r"(?:since|until|till|by|from|through|before|starting|after)\s+(?:the\s+)?$"
EV_MD = re.compile(r"\b(?P<m>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?\b(?!,?\s*\d{3})|"
                   r"\b(?P<d2>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m2>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\b")
EV_WD = re.compile(r"\b(?P<last>last\s+)?(?P<w>Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b")
EV_YDAY = re.compile(r"\byesterday\b|\blast night\b", re.I)


def event_day(text, published):
    """The day a report says its dead were killed (a date), or None. Only a sentence giving a toll or an attack counts."""
    pub = datetime.fromtimestamp(published, TZ).date()
    found = []
    from piquet.military import dep_sentences  # imported when called: defined later
    for sent in dep_sentences(text or ""):
        if not EV_CAS.search(sent):
            continue
        for m in EV_MD.finditer(sent):
            if re.search(EV_NOT, sent[:m.start()], re.I):
                continue
            mo, d = EV_MONTHS[(m.group("m") or m.group("m2"))[:3].lower()], int(m.group("d") or m.group("d2"))
            try:
                day = pub.replace(month=mo, day=d)
            except ValueError:
                continue
            if day > pub + timedelta(days=1):
                try:
                    day = day.replace(year=day.year - 1)
                except ValueError:
                    continue
            found.append(day)
        for m in EV_WD.finditer(sent):
            if re.search(EV_NOT, sent[:m.start()], re.I):
                continue
            back = (pub.weekday() - EV_DAYS.index(m.group("w").lower())) % 7
            found.append(pub - timedelta(days=back + (7 if m.group("last") and back == 0 else 0)))
        if EV_YDAY.search(sent):
            found.append(pub - timedelta(days=1))
    found = [d for d in found if pub - timedelta(days=120) <= d <= pub + timedelta(days=1)]
    return min(found) if found else None


def event_ts(texts, fallback):
    """The earliest day [(text, published)] reports give for their event, as noon that day; else fallback."""
    days = [d for t, p in texts if p for d in [event_day(t, p)] if d]
    if not days:
        return fallback
    d = min(days)
    return datetime(d.year, d.month, d.day, 12, tzinfo=TZ).timestamp()


def toll_sum(incs, k):
    """[lo, hi] of one kind over incidents: lows added, highs added with the possible copies."""
    lo = sum(i[k][0] for i in incs)
    return [lo, sum(i[k][1] for i in incs) + sum(c[k] for i in incs for c in i["copies"])]


def toll_range(lo, hi):
    """A toll as text: "53" or "53-58"."""
    return f"{lo:,}" if hi <= lo else f"{lo:,}–{hi:,}"


def battle_record(r, t, srx):
    """One event's battle figures for a theater, from its reports: counts by consensus, strikes by
    kind and by whom, and whether civilians or ships were hit."""
    ms = r["members"][:40]
    per = [battle_report(m["title"], m.get("lede") or "") for m in ms]
    rec = {k: consensus([p[k] for p in per]) for k in BATTLE_NUMS}
    titles = [m["title"] for m in ms]
    need = min(2, len(titles))
    kinds = [k for k, rx in STRIKE_RX.items() if rx.search(r["headline"]) or sum(1 for x in titles if rx.search(x)) >= need]
    if incident_unreal(r["headline"]):
        kinds = []    # weighed, threatened or planned: no strike event
    by = Counter()
    for i, text in enumerate([r["headline"]] + [m["title"] + ". " + (m.get("lede") or "")[:300] for m in ms]):
        for side, rx in srx.items():
            if rx.search(text):
                by[side] += 2 if i == 0 else 1
    heads = " ".join([r["headline"]] + titles)
    texts = heads + " " + " ".join((m.get("lede") or "")[:300] for m in ms[:10])
    rec.update(id=r["id"], ts=r["first_seen"], last=r["last_seen"], headline=r["headline"], level=r["level"],
               n_reports=r["n_reports"], n_sources=r["n_sources"], strikes=kinds,
               by=by.most_common(1)[0][0] if by and kinds else "",
               civ=bool(rec["civ_killed"] or rec["civ_hurt"] or (kinds and CIVIL.search(heads))),
               ship=bool(SHIP_HIT.search(texts) or rec["ships_n"]),
               urls=[m["url"] for m in ms[:30]],
               # the headline's own report: the story's headline is chosen anew as reports come in, and may be from
               # a report past the thirty links kept
               head_url=r.get("headline_url") or "", head_src=r.get("headline_source") or "")
    return rec


def battle_save(by_theater):
    """Keep each theater event's battle record, replacing the record of an earlier event that shared
    its reports (the same story under a new id), and dropping records past BATTLE_KEEP."""
    theaters = {t["id"]: t for t in load_theaters()}
    now = time.time()
    c = db()
    recs_by = {}
    with c:
        c.execute("DELETE FROM battle WHERE ts < ?", (now - BATTLE_KEEP,))
        for tid, evs in by_theater.items():
            if tid not in theaters or not evs:
                continue
            srx = side_rxs(theaters[tid])
            recs = [battle_record(r, theaters[tid], srx) for r in evs]
            recs_by[tid] = {x["id"]: x for x in recs}
            live = {x["id"] for x in recs}
            old = c.execute("SELECT eid, data FROM battle WHERE theater=? AND ts>=?", (tid, now - 5 * 86400)).fetchall()
            mine = {u: x["id"] for x in recs for u in x["urls"]}
            gone = [eid for eid, d in old if eid not in live and any(u in mine for u in json.loads(d).get("urls", []))]
            c.executemany("DELETE FROM battle WHERE theater=? AND eid=?", [(tid, e) for e in gone])
            c.executemany("INSERT OR REPLACE INTO battle VALUES(?,?,?,?)",
                          [(tid, x["id"], x["ts"], json.dumps(x, separators=(",", ":"))) for x in recs])
    # What each event cost, priced from the price list (piquet/balance.py).
    try:
        from piquet.balance import cost_record  # imported when called: defined later
        cost_record(by_theater, recs_by)
    except Exception as e:
        log(f"costs: {e}")
    for tid, evs in by_theater.items():
        if tid in theaters and evs:
            baseline_add(tid, [f for r in evs for m in r["members"][:40]
                               for f in baseline_facts(m["title"], m.get("lede") or "", m["source"], m["url"], m["published"])])


def baseline_add(tid, facts):
    """Add running-total figures to a theater's baseline, kept 60 days, one per outlet, kind and value."""
    if not facts:
        return
    key = "baseline:" + tid
    have = kv_get(key, {}) or {}
    seen = {(f["kind"], f["value"], f["source"]) for f in have.get("facts", [])}
    new = [f for f in facts if (f["kind"], f["value"], f["source"]) not in seen]
    if new:
        cut = time.time() - 60 * 86400
        have["facts"] = sorted([f for f in have.get("facts", []) + new if f["ts"] >= cut], key=lambda f: -f["ts"])[:300]
        kv_set(key, have)


def baseline(tid):
    """A theater's figures to date, as reported: for each kind, the latest value two outlets agree on
    within a week of each other, or else the latest one, with its outlet and date."""
    b = kv_get("baseline:" + tid, {}) or {}
    out = {}
    for kind in BASE_KINDS.values():
        # Figures kept before the epidemic and disaster tolls were turned away are left out here too.
        fs = sorted((f for f in b.get("facts", []) if f["kind"] == kind and not NOT_WAR_TOLL.search(f.get("text") or "")),
                    key=lambda f: -f["ts"])
        if not fs:
            continue
        pick = None
        for f in fs:
            near = [g for g in fs if g["source"] != f["source"] and abs(g["ts"] - f["ts"]) < 7 * 86400
                    and abs(g["value"] - f["value"]) <= 0.03 * f["value"]]
            if near:
                pick = dict(f, agree=len(near) + 1)
                break
        pick = pick or dict(fs[0], agree=1)
        out[kind] = pick
    return {"at": b.get("at"), "figures": out}


THEATER_KINDS = ("war", "insurgency", "unrest", "standoff", "maritime", "crime")


def theater_clean(b, cur=None):
    """A theater from the page, checked: a name, a kind, countries Piquet knows, and its words."""
    words = lambda v, n=40: [w.strip() for w in (v if isinstance(v, list) else str(v or "").split(",")) if w.strip()][:n]
    known = {c for cs in LEX["regions"].values() for c in cs}
    name = clean(str(b.get("name") or (cur or {}).get("name") or ""))[:60]
    if not name:
        raise ValueError("Give the theater a name.")
    countries = [c for c in words(b.get("countries", (cur or {}).get("countries", [])), 8) if c in known]
    terms, strong = words(b.get("terms", (cur or {}).get("terms", []))), words(b.get("strong", (cur or {}).get("strong", [])))
    if not (countries or terms or strong):
        raise ValueError("A theater needs a country, place words or group words to find its reporting.")
    sides = {}
    for k, v in (b.get("sides") if isinstance(b.get("sides"), dict) else (cur or {}).get("sides") or {}).items():
        if clean(k) and words(v, 12):
            sides[clean(k)[:40]] = words(v, 12)
    t = {"id": (cur or {}).get("id") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or secrets.token_hex(4),
         "name": name, "kind": b.get("kind") if b.get("kind") in THEATER_KINDS else (cur or {}).get("kind", "war"),
         "countries": countries, "terms": terms, "strong": strong,
         "near": [clean(w)[:40] for w in words(b.get("near", (cur or {}).get("near", [])), 30)]}
    if sides:
        t["sides"] = sides
    if b.get("both") is not None or (cur or {}).get("both"):
        t["both"] = bool(b.get("both", (cur or {}).get("both")))
    # The conflict's own Wikidata items, for its Key actors (their participants).
    wd = [q for q in dict.fromkeys(str(x).strip().upper() for x in words(b.get("wikidata", (cur or {}).get("wikidata", [])), 6)) if re.fullmatch(r"Q\d{1,12}", q)]
    if wd:
        t["wikidata"] = wd
    # Its own sides for the military symbols, when they differ from the rule (friendly, hostile, neutral or unknown).
    aff_in = b.get("aff") if isinstance(b.get("aff"), dict) else (cur or {}).get("aff") or {}
    aff = {clean(k)[:40]: v for k, v in aff_in.items() if clean(k) and v in ("F", "H", "N", "U")}
    if aff:
        t["aff"] = dict(list(aff.items())[:40])
    return t


def theater_save(b):
    """Add a theater, or change one (conflicts.json's too: the change is kept apart and laid over it)."""
    loc = kv_get("theaters_local", {}) or {}
    have = {t["id"]: t for t in theaters_all()}
    cur = have.get(b.get("id")) if b.get("id") else None
    t = theater_clean(b, cur)
    if not cur:
        while t["id"] in have:
            t["id"] += "-2"
        loc["add"] = (loc.get("add") or []) + [t]
    elif cur.get("custom"):
        loc["add"] = [t if x["id"] == t["id"] else x for x in loc.get("add") or []]
    else:
        loc.setdefault("edit", {})[t["id"]] = {k: v for k, v in t.items() if k != "id"}
    kv_set("theaters_local", loc)
    record("system", "war room", "ok", f"Theater {'saved' if cur else 'added'}: {t['name']}")
    return t


def theater_retire(tid, retired=True):
    """Retire a theater (it leaves the War Room and its battle totals stop growing; nothing is deleted),
    or bring it back."""
    if tid not in {t["id"] for t in theaters_all()}:
        raise LookupError("No such theater")
    loc = kv_get("theaters_local", {}) or {}
    r = set(loc.get("retired") or [])
    (r.add if retired else r.discard)(tid)
    loc["retired"] = sorted(r)
    kv_set("theaters_local", loc)


def theater_delete(tid):
    """Delete a theater the reader added, or undo the reader's edits to one of conflicts.json's."""
    loc = kv_get("theaters_local", {}) or {}
    loc["add"] = [x for x in loc.get("add") or [] if x["id"] != tid]
    (loc.get("edit") or {}).pop(tid, None)
    loc["retired"] = [x for x in loc.get("retired") or [] if x != tid]
    kv_set("theaters_local", loc)


def head_in_theater(t, head):
    """A searched headline is this theater's when it names its groups or places, or one of its countries (two for a
    theater of two sides, unless it names their groups or places): a search's word in passing is not enough."""
    if not head:
        return False
    if t.get("_srx") is None and t.get("strong"):
        t["_srx"] = compile_terms(t["strong"])
    if t.get("_srx") and t["_srx"].search(head):
        return True
    trx = t.get("_trx") or compile_terms(t.get("terms") or ["__none__"])
    named = {c for c, _ in countries_in("", head) if c in (t.get("countries") or [])}
    named |= {c for c in t.get("countries") or [] if re.search(r"\b" + re.escape(c) + r"(?:i|ian|ians|is|n|ns)?\b", head)}
    if t.get("both"):
        return len(named) >= 2 or bool(trx.search(head))
    return bool(named) or bool(trx.search(head))


def theater_baseline_crawl(tid=None):
    """Searches each theater (or one) for its figures to date: its death toll and casualties as outlets
    report them this week. Through the revolver, one search a theater; the figures join its baseline."""
    ths = [t for t in load_theaters() if tid in (None, t["id"])]
    n = 0
    for t in ths:
        # The toll words, then where: four phrases in one OR find next to nothing, and "Gaza" is a theater's term, not a country.
        place = (t.get("countries") or [])[:2] + (t.get("terms") or [])[:1] or [t["name"]]
        by, got = revolver(["death toll", "casualties", "killed since"], 7 * 24, must=place)
        facts = []
        if by == "gdelt":
            for g in got[:60]:
                try:
                    ts = datetime.strptime(g.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
                except ValueError:
                    ts = time.time()
                if head_in_theater(t, clean(g.get("title", ""))):
                    facts += baseline_facts(clean(g.get("title", "")), "", base_domain(host_of(g.get("url", ""))), g.get("url", ""), ts)
        elif by == "gnews":
            for a in got[:100]:
                if head_in_theater(t, a["title"]):
                    facts += baseline_facts(a["title"], "", a["source"], a["url"], a["published"])
        baseline_add(t["id"], facts)
        b = kv_get("baseline:" + t["id"], {}) or {}
        b["at"] = time.time()
        kv_set("baseline:" + t["id"], b)
        n += len(facts)
        time.sleep(3)
    log(f"theater baselines: {len(ths)} theater{'s' if len(ths) != 1 else ''} searched, {n} figures to date")
    return n


def battle_cap(k):
    return EVENT_CAP.get(k, 300)  # equipment: 300 of one kind in one event


def battle_ev(x, k):
    return {"id": x["id"], "headline": (x.get("headline") or "")[:200], "n": x.get(k, 0), "ts": x["ts"],
            "url": (x.get("urls") or [""])[0], "reports": x.get("n_reports", 0)}


# Figures that count events, not numbers in reports: each lists the events it counted.
BATTLE_EVENT_KEYS = {"strikes": lambda x: x["strikes"], "civ_events": lambda x: x["civ"], "ship_events": lambda x: x["ship"],
                     "events": lambda x: True}


def battle_from(tid, span, key, now=None):
    """The events behind one running total (a kind of figure over 1, 7 or 30 days), largest first, and those
    left out of it as too large for one event: what a tap on the War Room's number shows."""
    if span not in (1, 7, 30) or (key not in BATTLE_NUMS and key not in BATTLE_EVENT_KEYS and not key.startswith("by:")):
        raise ValueError("No such figure")
    now = now or time.time()
    if withheld("tolls") and key in BATTLE_NUMS:
        return {"events": [], "left_out": [], "withheld": withheld("tolls")}
    xs = [json.loads(d) for (d,) in db().execute("SELECT data FROM battle WHERE theater=? AND ts>=? ORDER BY ts",
                                                (tid, now - span * 86400)).fetchall()]
    if key.startswith("by:"):
        side = key[3:]
        return {"events": [battle_ev(x, "n_reports") for x in sorted(xs, key=lambda x: -x["ts"]) if x.get("by") == side][:60], "left_out": []}
    if key in BATTLE_EVENT_KEYS:
        return {"events": [battle_ev(x, "n_reports") for x in sorted(xs, key=lambda x: -x["ts"]) if BATTLE_EVENT_KEYS[key](x)][:60], "left_out": []}
    return {"events": sorted((battle_ev(x, key) for x in xs if 0 < x.get(key, 0) <= battle_cap(key)), key=lambda f: -f["n"])[:60],
            "left_out": [battle_ev(x, key) for x in xs if x.get(key, 0) > battle_cap(key)][:20]}


def battle_belongs(t, headline, owned=None):
    """Whether a kept record still belongs to its theater under today's rule (Q1): a headline mainly about a country
    another theater covers, naming none of this theater's own groups, countries or nearby countries, does not. Records
    kept before the rule (a Zamfara clash under Haiti) leave the sums."""
    owned = owned if owned is not None else {c for x in load_theaters() for c in x["countries"]}
    if t.get("_srx") and t["_srx"].search(headline or ""):
        return True
    cs = [c for c, _ in countries_in("", headline or "")]
    if not cs:
        return True
    mine = set(t.get("countries") or []) | set(t.get("near") or [])
    return bool(mine & set(cs[:2])) or cs[0] not in owned


def battle_texts(xs):
    """{event id: its headline and its first reports' titles and openings}, for matching incidents by what they name."""
    urls = {u for x in xs for u in (x.get("urls") or [])[:4]}
    got = {}
    if urls:
        q = ",".join("?" * len(urls))
        got = {u: (t or "") + " " + (l or "")[:400] for u, t, l in db().execute(f"SELECT url, title, lede FROM articles WHERE url IN ({q})", list(urls)).fetchall()}
    return {x["id"]: " ".join([x.get("headline") or ""] + [got.get(u, "") for u in (x.get("urls") or [])[:4]]) for x in xs}


def battle_when(xs):
    """{event id: the time its reports say it happened (event_ts), or when it was first seen}."""
    urls = {u for x in xs for u in (x.get("urls") or [])[:4]}
    got = {}
    if urls:
        q = ",".join("?" * len(urls))
        got = {u: ((t or "") + ". " + (l or "")[:600], p) for u, t, l, p in db().execute(f"SELECT url, title, lede, published FROM articles WHERE url IN ({q})", list(urls)).fetchall()}
    return {x["id"]: event_ts([got[u] for u in (x.get("urls") or [])[:4] if u in got], x["ts"]) for x in xs}


def battle_totals(tid, now=None):
    """A theater's running totals over the last day, week and 30 days, as reported, with its time in the
    news and its coverage."""
    now = now or time.time()
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM battle WHERE theater=? AND ts>=? ORDER BY ts",
                                                  (tid, now - BATTLE_KEEP)).fetchall()]
    if withheld("tolls"):
        # The dead and hurt summed from reports are withheld; the events stay listed, and the figures to date stay,
        # each one outlet's own words with its source.
        return {"since": None, "streak": 0, "windows": {}, "baseline": baseline(tid), "left_out": [],
                "withheld": withheld("tolls")}
    th_ = next((x for x in load_theaters() if x["id"] == tid), None)
    if th_:
        owned = {c for x in load_theaters() for c in x["countries"]}
        rows = [x for x in rows if battle_belongs(th_, x.get("headline"), owned)]
    if not rows:
        return {"since": None, "streak": 0, "windows": {}, "baseline": baseline(tid), "left_out": []}
    day = lambda ts: datetime.fromtimestamp(ts, TZ).date()
    days = {day(x["ts"]) for x in rows}
    today, streak = day(now), 0
    while today - timedelta(days=streak) in days:
        streak += 1
    out = {"since": rows[0]["ts"], "streak": streak, "windows": {}, "baseline": baseline(tid)}
    cap, ev = battle_cap, battle_ev
    out["left_out"] = sorted(({"kind": k, **ev(x, k)} for x in rows if x["ts"] >= now - 30 * 86400
                              for k in BATTLE_NUMS if x.get(k, 0) > battle_cap(k)), key=lambda f: -f["ts"])[:12]
    texts = battle_texts([x for x in rows if x["ts"] >= now - 30 * 86400 and (x.get("killed") or x.get("wounded"))])
    when = battle_when([x for x in rows if x["ts"] >= now - 30 * 86400 and (x.get("killed") or x.get("wounded"))])
    for label, span in (("24h", 1), ("7d", 7), ("30d", 30)):
        xs = [x for x in rows if x["ts"] >= now - span * 86400]
        w = {k: sum(x.get(k, 0) for x in xs if x.get(k, 0) <= cap(k)) for k in BATTLE_NUMS}
        # The dead and hurt: each incident once, its reports' differing counts a range.
        tolled = [{"id": x["id"], "ts": x["ts"], "killed": x.get("killed", 0) if x.get("killed", 0) <= cap("killed") else 0,
                   "wounded": x.get("wounded", 0) if x.get("wounded", 0) <= cap("wounded") else 0,
                   "civ_killed": x.get("civ_killed", 0) if x.get("civ_killed", 0) <= cap("civ_killed") else 0,
                   "civ_hurt": x.get("civ_hurt", 0) if x.get("civ_hurt", 0) <= cap("civ_hurt") else 0,
                   "text": texts.get(x["id"]) or x.get("headline") or ""} for x in xs if (x.get("killed") or x.get("wounded")) and not mishap(x.get("headline"))
                  and when.get(x["id"], x["ts"]) >= now - span * 86400 - 43200]   # dead of an earlier day, read now, are not this window's
        incs = toll_incidents(tolled)
        for k in ("killed", "wounded"):
            w[k], w[k + "_hi"] = toll_sum(incs, k)
        for k in ("civ_killed", "civ_hurt"):
            w[k] = sum(min(e[k] for e in i["events"]) for i in incs)
        w["incidents"] = len(incs)
        w.update(events=len(xs), strikes=sum(1 for x in xs if x["strikes"]),
                 kinds=dict(Counter(k for x in xs for k in x["strikes"]).most_common()),
                 by=dict(Counter(x["by"] for x in xs if x["by"]).most_common()),
                 civ_events=sum(1 for x in xs if x["civ"]), ship_events=sum(1 for x in xs if x["ship"]),
                 days=len({day(x["ts"]) for x in xs}), reports=sum(x["n_reports"] for x in xs),
                 reports_day=round(sum(x["n_reports"] for x in xs) / span, 1),
                 outlets_event=round(sum(x["n_sources"] for x in xs) / len(xs), 1) if xs else 0,
                 events_day=round(len(xs) / span, 1), span=span)
        out["windows"][label] = w
    return out


def battle_lines(tid, span="7d"):
    """A theater's running totals in two lines for a brief: the window's figures as reported, and its
    figures to date."""
    b = battle_totals(tid)
    if not b:
        return []
    out, w = ([b["withheld"]] if b.get("withheld") else []), b["windows"].get(span)
    if w and w["events"]:
        f = lambda n, word: f"{n:,} {word}" if n else ""
        r_ = lambda k, word: f"{toll_range(w[k], w.get(k + '_hi', w[k]))} {word}" if w[k] else ""
        cas = ", ".join(x for x in (r_("killed", "killed"), r_("wounded", "wounded"), f(w["missing"], "missing")) if x)
        civ = ", ".join(x for x in (f(w["civ_killed"], "killed"), f(w["civ_hurt"], "hurt")) if x)
        by = ", ".join(f"{k} {v}" for k, v in list(w["by"].items())[:3])
        eq = ", ".join(f"{w['eq_' + k]:,} {k}" for k, _ in EQUIP_KIND if w.get("eq_" + k))
        parts = [cas + (f" (civilians: {civ})" if civ else ""),
                 f"{w['strikes']} strike event{'s' if w['strikes'] != 1 else ''}" + (f" (by {by})" if by else "") if w["strikes"] else "",
                 f"{w['civ_events']} hitting civilians" if w["civ_events"] else "",
                 (f"{w['drones']:,} drones launched" if w["drones"] else "") + (f", {w['drones_down']:,} downed" if w["drones_down"] else ""),
                 (f"{w['missiles']:,} missiles" if w["missiles"] else "") + (f", {w['missiles_down']:,} intercepted" if w["missiles_down"] else ""),
                 f"equipment lost: {eq}" if eq else "", f"{w['ship_events']} ship incident{'s' if w['ship_events'] != 1 else ''}" if w["ship_events"] else ""]
        out.append(f"Last {w['span']} day{'s' if w['span'] != 1 else ''}, as reported: " + "; ".join(x.strip(", ") for x in parts if x.strip(", "))
                   + f". In the news {w['days']} of {w['span']} days, {w['reports_day']} reports a day.")
    base = b["baseline"]["figures"]
    if base:
        out.append("To date, as reported: " + "; ".join(
            f"{v['value']:,} {k} ({v['source']}, {datetime.fromtimestamp(v['ts'], TZ):%d %b}"
            + (f", {v['agree']} outlets" if v.get("agree", 1) > 1 else "") + ")" for k, v in base.items()))
    return out


# ---------------------------------------------------------------- War Room trackers
# Battle tracking that does not wait for the news: maritime security centres (UKMTO, MARAD),
# militaries' own channels and the Ukrainian General Staff's daily loss figures. Listed under
# "trackers" in conflicts.json. Each post joins the theaters it names, or the theater the tracker
# is set to. They sit beside the outlets in the War Room and the brief, never inside the events,
# and a military's own channel is marked as its claims.

TRACK_KEEP = 4 * 86400
TRACK_SHIP = re.compile(r"\b(vessel|ship|tanker|bulk carrier|container|merchant|master|crew|mariners?|boarded|hijack\w*|"
                        r"approach(?:ed)?|projectile|explosion|missile|drone|UAV|USV|skiff|incident|attack\w*|advisory|"
                        r"warning|threat|GPS|interference|jamming)\b", re.I)
TRACK_DATE = re.compile(r"\b(\d{1,2}/\d{1,2}/20\d\d|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,?\s+20\d\d|"
                        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+20\d\d|20\d\d-\d\d-\d\d)", re.I)
GENSTAFF_LABELS = {"personnel_units": "personnel", "tanks": "tanks", "armoured_fighting_vehicles": "armoured vehicles",
                   "artillery_systems": "artillery", "mlrs": "MLRS", "aa_warfare_systems": "air defence",
                   "planes": "aircraft", "helicopters": "helicopters", "uav_systems": "drones", "cruise_missiles": "cruise missiles",
                   "warships_cutters": "ships", "submarines": "submarines", "vehicles_fuel_tanks": "vehicles and fuel tanks",
                   "special_military_equip": "special equipment"}


def load_trackers():
    return [t for t in conflicts_doc().get("trackers") or [] if t.get("id") and t.get("how") and t.get("on", True)]


def post_date(s):
    """A date written beside a security centre's post, as noon
    UTC that day. Not for news pages: it reads 16/10 day first, as UKMTO writes it."""
    m = TRACK_DATE.search(s or "")
    if not m:
        return None
    x = re.sub(r"[.,]", "", m.group(1))
    # UKMTO writes day/month/year.
    for f in ("%d/%m/%Y", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(x, f).replace(hour=12, tzinfo=UTC).timestamp()
        except ValueError:
            continue
    return None


def page_incidents(text, url):
    """Incident and advisory lines on a security centre's page (UKMTO, MARAD), each with the date
    written beside it. Those pages carry no feed, so this reads them as a person would."""
    lines, out, seen = vis_lines(text), [], set()
    # "16/10/2026 Attack:" on one line and what happened on the next (UKMTO's ticker) read as one.
    joined, skip = [], False
    for i, ln in enumerate(lines):
        if skip:
            skip = False
            continue
        if i + 1 < len(lines) and TRACK_DATE.search(ln) and len(ln) < 40 and ln.endswith(":"):
            ln, skip = f"{ln} {lines[i + 1]}", True
        joined.append(ln)
    lines = joined
    for i, ln in enumerate(lines):
        if not (25 <= len(ln) <= 600) or not TRACK_SHIP.search(ln):
            continue
        ts = post_date(ln) or next((post_date(x) for x in lines[max(0, i - 3):i][::-1] if post_date(x)), None)
        k = norm_title(ln[:160]) or ln[:160]
        if not ts or k in seen:
            continue
        seen.add(k)
        out.append({"url": url, "title": ln[:200], "descr": ln[:1200], "ts": ts})
    return out[:40]


def tracker_items(t):
    """The latest posts of one tracker, as url, title, descr and ts."""
    from piquet.pages import gnews_items  # imported when called: defined later
    how = t["how"]
    if how == "telegram":
        return telegram_posts(f"https://t.me/s/{t['channel']}")
    if how == "x":
        text = browser_fetch(f"https://x.com/{t['handle']}", 12000)
        if not text:
            raise ValueError("X blocked Chrome or did not load in time")
        return x_posts(text, t["handle"])
    if how == "page":
        text = browser_fetch(t["url"], 15000) if t.get("chrome") else fetch(t["url"])[1]
        if not text:
            raise ValueError("Chrome is off or missing, or the page did not load")
        if re.search(r"Attention Required! \| Cloudflare|<title>Access Denied</title>|Just a moment\.\.\.", text[:5000]):
            raise ValueError("the site's bot wall refused this machine; the X and relayed trackers still cover it")
        return page_incidents(text, t["url"])
    if how == "feed":
        _, raw, _ = fetch_bytes(t["url"], 4_000_000)
        return parse_feed(raw)
    if how == "gnews":
        # Searches for the centres' own notices as outlets relay them, for when their pages wall Chrome off.
        return [{"url": x["url"], "title": x["title"], "descr": "", "ts": x["published"], "via": x["source"]}
                for x in gnews_items(t["q"], time.time() - 2 * 86400)]
    raise ValueError(f"unknown tracker kind {how}")


def tracker_theaters(t, text, theaters):
    """The theaters a post belongs to: the ones it names (only among the tracker's theaters, when it
    lists some), or the tracker's one theater when it is set to one. A post naming none is left out."""
    if t.get("theater"):
        return [t["theater"]]  # a single-theater tracker (a loss count, one side's ministry) is all that theater
    hit = []
    for th in theaters:
        # Iran, Iranian; Israel, Israeli; Yemen, Yemeni.
        named = [c for c in th["countries"] if re.search(r"\b" + re.escape(c) + r"(?:i|ian|ians|is)?\b", text)]
        if (th["_srx"] and th["_srx"].search(text)) or \
                ((th["_trx"].search(text) or named) and (not th.get("both") or len(named) >= 2)):
            hit.append(th["id"])
    own = t.get("theaters")
    hit = [x for x in hit if x in own] if own else hit
    # also: a theater every post of this tracker joins as well (shipping, for the maritime centres).
    also = t.get("also")
    return [x for x in hit if x != also][:2] + ([also] if also else [])


def genstaff_stats(t):
    """The Ukrainian General Staff's running count of Russian losses, and the last day's rise."""
    _, raw, _ = fetch_bytes(t["url"], 200_000)
    d = json.loads(raw.decode("utf-8", "replace"))["data"]
    st, inc = d.get("stats") or {}, d.get("increase") or {}
    rows = [{"label": GENSTAFF_LABELS.get(k, k.replace("_", " ")), "total": v, "day": inc.get(k, 0)}
            for k, v in st.items() if isinstance(v, (int, float))]
    return {"tracker": t["id"], "name": t["name"], "theater": t.get("theater", "russia-ukraine"), "claims": True,
            "date": d.get("date"), "day": d.get("day"), "url": d.get("resource") or t["url"],
            "at": time.time(), "rows": rows}


def trackers_cycle():
    """Read every War Room tracker. A failing one waits an hour and never holds up the others."""
    from piquet.notify import no_emoji  # imported when called: defined later
    trackers, theaters = load_trackers(), load_theaters()
    if not trackers:
        return 0
    now = time.time()
    posts = {p["key"]: p for p in kv_get("war_tracks", []) or [] if now - p["ts"] < TRACK_KEEP}
    state, stats, new = kv_get("war_track_state", {}) or {}, kv_get("war_stats", {}) or {}, 0
    for t in trackers:
        st = state.get(t["id"], {})
        chrome = t["how"] == "x" or t.get("chrome")
        if now < st.get("until", 0) or (chrome and now - st.get("at", 0) < CHROME_SOCIAL_GAP):
            continue
        try:
            if t["how"] == "genstaff":
                stats[t["id"]] = genstaff_stats(t)
                state[t["id"]] = {"at": now, "n": len(stats[t["id"]]["rows"]), "error": ""}
                continue
            items = tracker_items(t)
            state[t["id"]] = {"at": now, "n": len(items), "error": ""}
        except Exception as e:
            state[t["id"]] = {"at": now, "error": str(e)[:160], "until": now + (CHROME_SOCIAL_GAP if chrome else 3600)}
            record("pull", "trackers", "warn", f"War Room tracker {t['name']} not read: {e}")
            continue
        for e in items:
            if not e.get("ts") or now - e["ts"] > TRACK_KEEP:
                continue
            text = no_emoji(clean((e.get("title") or "") + " " + (e.get("descr") or "")))
            key = hashlib.sha1(f"{t['id']}\n{e['url']}\n{norm_title(e['title'][:160])}".encode()).hexdigest()[:16]
            if key in posts:
                continue
            ths = tracker_theaters(t, text, theaters)
            if not ths:
                continue
            posts[key] = {"key": key, "tracker": t["id"], "name": t["name"], "kind": t.get("kind", ""),
                          "claims": bool(t.get("claims")), "via": e.get("via", ""), "ts": e["ts"],
                          "title": no_emoji(clean(e["title"]))[:200], "text": text[:600], "url": e["url"], "theaters": ths}
            new += 1
    kv_set("war_tracks", sorted(posts.values(), key=lambda p: -p["ts"])[:600])
    kv_set("war_track_state", state)
    kv_set("war_stats", stats)
    log(f"trackers: {new} new posts from {len(trackers)} War Room trackers")
    return new


def theater_tracks(tid, since=0, n=8):
    """A theater's tracker posts since a time, newest first, and its trackers' running figures."""
    posts = [p for p in kv_get("war_tracks", []) or [] if tid in p["theaters"] and p["ts"] >= since]
    stats = [s for s in (kv_get("war_stats", {}) or {}).values() if s.get("theater") == tid]
    return posts[:n], stats, len(posts)


def tracker_status():
    """Each tracker for the War Room page: when it was read, how many posts, and any error."""
    state = kv_get("war_track_state", {}) or {}
    return [{"id": t["id"], "name": t["name"], "kind": t.get("kind", ""), "how": t["how"],
             "claims": bool(t.get("claims")), **state.get(t["id"], {})} for t in load_trackers()]


# ================================================================ groups (Nuclear 9, NATO, the UN and others)
# Listed in groups.json. An event joins a group when it names the group (its names or acronyms) or
# when it is in enough member countries and on the group's subject, so NATO is its members'
# military news, not every story from the United States.

# ---------------------------------------------------------------- flags and group badges
# Flags are the open flag-icons set (MIT licence), fetched once each into data/flags and served from
# there, so pages and PDFs show them offline and no page ever calls a CDN. Groups carry a badge: their
# initials on their colour, the EU its flag, or a logo the reader uploads. Official emblems such as the
# UN's and NATO's are not shipped, since their owners restrict their use.
FLAG_CC = {
    "United States": "us", "Canada": "ca", "Mexico": "mx", "Brazil": "br", "Argentina": "ar", "Colombia": "co", "Venezuela": "ve",
    "Chile": "cl", "Peru": "pe", "Ecuador": "ec", "Bolivia": "bo", "Cuba": "cu", "Haiti": "ht", "Nicaragua": "ni", "Guatemala": "gt",
    "Honduras": "hn", "El Salvador": "sv", "Panama": "pa", "Dominican Republic": "do", "Puerto Rico": "pr", "Paraguay": "py",
    "Uruguay": "uy", "United Kingdom": "gb", "Ireland": "ie", "France": "fr", "Germany": "de", "Italy": "it", "Spain": "es",
    "Portugal": "pt", "Netherlands": "nl", "Belgium": "be", "Poland": "pl", "Ukraine": "ua", "Belarus": "by", "Moldova": "md",
    "Romania": "ro", "Hungary": "hu", "Czech Republic": "cz", "Slovakia": "sk", "Austria": "at", "Switzerland": "ch", "Sweden": "se",
    "Norway": "no", "Finland": "fi", "Denmark": "dk", "Greenland": "gl", "Estonia": "ee", "Latvia": "lv", "Lithuania": "lt",
    "Greece": "gr", "Serbia": "rs", "Albania": "al", "Iceland": "is", "Luxembourg": "lu", "Montenegro": "me", "North Macedonia": "mk",
    "Slovenia": "si", "Cyprus": "cy", "Malta": "mt", "Kosovo": "xk", "Bosnia": "ba", "Croatia": "hr", "Bulgaria": "bg",
    "Georgia (country)": "ge", "Armenia": "am", "Azerbaijan": "az", "European Union": "eu", "Russia": "ru", "Kazakhstan": "kz",
    "Uzbekistan": "uz", "Kyrgyzstan": "kg", "Tajikistan": "tj", "Turkmenistan": "tm", "Israel": "il", "Palestinian Territories": "ps",
    "Lebanon": "lb", "Syria": "sy", "Iraq": "iq", "Iran": "ir", "Saudi Arabia": "sa", "Yemen": "ye", "United Arab Emirates": "ae",
    "Qatar": "qa", "Kuwait": "kw", "Bahrain": "bh", "Oman": "om", "Jordan": "jo", "Turkey": "tr", "Egypt": "eg", "Libya": "ly",
    "Tunisia": "tn", "Algeria": "dz", "Morocco": "ma", "Sudan": "sd", "South Sudan": "ss", "Ethiopia": "et", "Eritrea": "er",
    "Somalia": "so", "Kenya": "ke", "Uganda": "ug", "Rwanda": "rw", "DR Congo": "cd", "Nigeria": "ng", "Niger": "ne", "Gabon": "ga",
    "Equatorial Guinea": "gq", "Mali": "ml", "Burkina Faso": "bf", "Chad": "td", "Senegal": "sn", "Ghana": "gh", "Ivory Coast": "ci",
    "Cameroon": "cm", "Central African Republic": "cf", "South Africa": "za", "Zimbabwe": "zw", "Mozambique": "mz", "Angola": "ao",
    "Tanzania": "tz", "Madagascar": "mg", "Zambia": "zm", "China": "cn", "Taiwan": "tw", "Hong Kong": "hk", "Japan": "jp",
    "South Korea": "kr", "North Korea": "kp", "India": "in", "Pakistan": "pk", "Afghanistan": "af", "Bangladesh": "bd",
    "Sri Lanka": "lk", "Nepal": "np", "Myanmar": "mm", "Thailand": "th", "Vietnam": "vn", "Brunei": "bn", "Laos": "la",
    "Cambodia": "kh", "Malaysia": "my", "Singapore": "sg", "Indonesia": "id", "Philippines": "ph", "Australia": "au",
    "New Zealand": "nz", "Mongolia": "mn", "Vanuatu": "vu", "Fiji": "fj", "Papua New Guinea": "pg", "Solomon Islands": "sb",
    "Samoa": "ws", "Tonga": "to", "Kiribati": "ki", "Micronesia": "fm", "Palau": "pw", "Marshall Islands": "mh", "Nauru": "nr",
    "Tuvalu": "tv", "New Caledonia": "nc", "French Polynesia": "pf", "Timor-Leste": "tl", "Vatican City": "va"}
FLAG_SRC = "https://cdn.jsdelivr.net/npm/flag-icons@7.2.3/flags/4x3/{}.svg"
FLAGS_DIR = os.path.join(DATA, "flags")
_FLAG_LOCK = threading.Lock()


def flag_svg(cc, fetch_missing=True):
    """A flag's SVG by its two-letter code, from the cache, fetched once when missing. None if unknown."""
    cc = (cc or "").lower()
    if cc not in set(FLAG_CC.values()):
        return None
    path = os.path.join(FLAGS_DIR, cc + ".svg")
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        pass
    if not fetch_missing or BW["block"]:
        return None
    with _FLAG_LOCK:
        try:
            _, raw, _ = fetch_bytes(FLAG_SRC.format(cc), limit=300_000, timeout=20, extra={"User-Agent": honest_headers()["User-Agent"]})
        except Exception:
            return None
        # Only a plain drawing is kept: an SVG with scripts, links out or events never is.
        if not raw.lstrip().startswith((b"<svg", b"<?xml")) or re.search(rb"<script|javascript:|\bon\w+\s*=|<foreignObject|href=\"http", raw, re.I):
            return None
        os.makedirs(FLAGS_DIR, exist_ok=True)
        with open(path + ".tmp", "wb") as f:
            f.write(raw)
        os.replace(path + ".tmp", path)
        return raw


def flags_prefetch():
    """Every flag the lexicon can name, fetched once in the background (about half a megabyte in all)."""
    for cc in sorted(set(FLAG_CC.values())):
        if BW["block"] or standby():
            return
        if not os.path.exists(os.path.join(FLAGS_DIR, cc + ".svg")):
            flag_svg(cc)
            time.sleep(0.3)


_FLAG_URI = {}


def flag_uri(country):
    """A cached flag as a data: address for a PDF, or None. Kept in memory once read."""
    if country not in _FLAG_URI:
        raw = flag_svg(FLAG_CC.get(country, ""), fetch_missing=False)
        if not raw:
            return None
        _FLAG_URI[country] = "data:image/svg+xml;base64," + base64.b64encode(raw).decode()
    return _FLAG_URI[country]


GROUP_BADGES = {"nuclear9": ("N9", "#7A1F1F"), "nato": ("NATO", "#1F3F7A"), "un": ("UN", "#1C7FC4"), "eu": ("EU", "#003399", "eu"),
                "g7": ("G7", "#4A5568"), "brics": ("BRICS", "#9A6B12"), "fiveeyes": ("5EYES", "#2F4F4F"), "quad": ("QUAD", "#1F5F8B"),
                "aukus": ("AUKUS", "#203A72"), "sco": ("SCO", "#2E7D6B"), "csto": ("CSTO", "#8B1E2D"), "gcc": ("GCC", "#1B6E3A"),
                "opec": ("OPEC", "#2A6F97"), "asean": ("ASEAN", "#0B4EA2")}


def group_badge(g):
    """{text, color, flag, logo} for a group: the reader's own badge, else Piquet's, else its initials."""
    own = (kv_get("group_badges", {}) or {}).get(g["id"]) or g.get("badge") or {}
    base = GROUP_BADGES.get(g["id"]) or ("".join(w[0] for w in re.findall(r"[A-Za-z0-9]+", g.get("name", "?")))[:5].upper(), "#4A5568")
    return {"text": own.get("text") or base[0], "color": own.get("color") or base[1],
            "flag": own.get("flag", base[2] if len(base) > 2 else ""), "logo": own.get("logo", "")}


GROUP_KEYS = ("name", "kind", "about", "members", "names", "acronyms", "focus_terms", "min_members")


def groups_custom():
    return [g for g in kv_get("groups_custom", []) or [] if isinstance(g, dict) and g.get("id")]


def group_save(b):
    """A group from the Groups page: a new or changed group of the reader's own, or only the badge of
    any group. A logo is a PNG, JPEG or WebP image of 120 KB at most."""
    from piquet.notify import slug  # imported when called: defined later
    from piquet.reports import as_int  # imported when called: defined later
    gid = clean(str(b.get("id") or ""))[:40]
    builtin = {g["id"] for g in load_groups(builtin_only=True)}
    badge = b.get("badge") if isinstance(b.get("badge"), dict) else None
    if badge is not None:
        logo = str(badge.get("logo") or "")
        if logo and not re.fullmatch(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+", logo):
            raise ValueError("A logo must be a PNG, JPEG or WebP image.")
        if len(logo) > 165_000:
            raise ValueError("Keep the logo under 120 KB.")
        color = str(badge.get("color") or "")
        badge = {"text": clean(str(badge.get("text") or ""))[:6], "color": color if re.fullmatch(r"#[0-9A-Fa-f]{6}", color) else "",
                 "flag": str(badge.get("flag") or "").lower() if str(badge.get("flag") or "").lower() in set(FLAG_CC.values()) else "",
                 "logo": logo}
    if gid in builtin and not b.get("name"):
        bs = kv_get("group_badges", {}) or {}
        bs[gid] = badge or {}
        kv_set("group_badges", bs)
        return gid
    name = clean(str(b.get("name") or ""))[:60]
    if len(name) < 2:
        raise ValueError("Give the group a name.")
    words = lambda k: [clean(str(x))[:60] for x in (b.get(k) if isinstance(b.get(k), list) else str(b.get(k) or "").split(","))
                       if len(clean(str(x))) >= 2][:60]
    members = [c for c in (b.get("members") or []) if c in FLAG_CC][:80]
    g = {"id": gid if gid and gid not in builtin else "my-" + slug(name)[:30] + "-" + secrets.token_hex(2),
         "name": name, "kind": clean(str(b.get("kind") or "custom group"))[:40], "about": clean(str(b.get("about") or ""))[:200],
         "members": members, "names": words("names"), "acronyms": words("acronyms"), "focus_terms": words("focus_terms"),
         "min_members": max(1, min(10, as_int(b.get("min_members"), 1))), "custom": True}
    if not (g["members"] or g["names"] or g["acronyms"]):
        raise ValueError("Add member countries, or words its headlines use.")
    if badge:
        g["badge"] = badge
    mine = [x for x in groups_custom() if x["id"] != g["id"]] + [g]
    kv_set("groups_custom", mine[-60:])
    return g["id"]


def group_delete(gid):
    kv_set("groups_custom", [g for g in groups_custom() if g["id"] != gid])


def load_groups(builtin_only=False):
    try:
        gs = json.load(open(fact_path("groups.json"), encoding="utf-8"))["groups"]
    except (OSError, ValueError, KeyError):
        gs = []
    if not builtin_only:
        gs += [dict(g) for g in groups_custom()]
    for g in gs:
        g["_nrx"] = compile_terms(g.get("names") or [])
        g["_arx"] = _alt(g["acronyms"], 0) if g.get("acronyms") else None
        g["_frx"] = compile_terms(g.get("focus_terms") or [])
        g["_members"] = set(g.get("members") or [])
        # Matching also takes the bodies that attend (the EU at the G7); counts take members only.
        g["_match"] = g["_members"] | set(g.get("attends") or [])
    return gs


# What a group's news is about: its members' politics, defence and security, money and energy, and
# its meetings and announcements. A group can add more (the UN's health and relief agencies). Sport,
# entertainment and lifestyle are never a group's news, nor a company's events for its staff and
# customers, unless the story is plainly political or military.
GROUP_SUBJECTS = {"political", "military", "conflict / terror", "financial", "energy / infrastructure", "cyber", "border"}
GROUP_HARD = {"political", "military", "conflict / terror"}
GROUP_PR = compile_terms(["K-pop", "fan meet*", "fan event*", "idol group*", "brand ambassador*", "sponsorship deal*",
                          "marketing campaign*", "product launch*", "store opening*", "showroom", "giveaway*",
                          "employees and customers", "customers and employees", "for employees", "employee event*",
                          "family day", "customer appreciation", "charity run", "charity golf", "volunteer day"])


def event_groups(r, hay, groups):
    """The ids of the groups this event belongs to."""
    from piquet.notify import OFF_SUBJECTS  # imported when called: defined later
    # Headlines only, and the main category only: summaries mention "the EU" or "the UN" in passing,
    # and a story's second category is loose (a shooting reads as conflict).
    cats = {r.get("primary")}
    if not cats & GROUP_HARD:
        heads = " ".join([r["headline"]] + [m["title"] for m in r["members"][:5]])
        if event_topics(r) & OFF_SUBJECTS or GROUP_PR.search(heads):
            return []
    ctry = set(r["countries"])
    titles = list(dict.fromkeys(m["title"] for m in r["members"]))
    need = max(2, len(titles) // 4)

    def says(rx):
        # The main headline, or a real share of the headlines: one stray line among a big
        # story's hundreds does not make it the group's.
        return bool(rx) and (bool(rx.search(r["headline"])) or sum(1 for t in titles if rx.search(t)) >= need)
    out = []
    for g in groups:
        rel = GROUP_SUBJECTS | set(g.get("focus") or []) | set(g.get("also") or [])
        if says(g["_nrx"]):
            out.append(g["id"])
            continue
        if says(g["_arx"]):
            # A short name alone (SCO, WHO, EU) can be something else: an exam calendar is not the SCO's.
            # Unsorted stories stay, as a group's announcements often are.
            if cats & rel or cats <= {"uncategorized", None}:
                out.append(g["id"])
            continue
        mem = g.get("_match", g["_members"])
        n = len(ctry & mem)
        # lead_member: the country the story is mainly about must be a member, so a member's moves
        # elsewhere (a US plan for Sudan) are not the group's news. not_alone: these members alone
        # do not make it the group's news (for NATO, a US-only story is home news).
        if g.get("lead_member") and r["countries"][:1] and r["countries"][0] not in mem:
            continue
        if ctry & mem and ctry & mem <= set(g.get("not_alone") or []):
            continue
        if n and n >= g.get("min_members", 1) and (not g.get("focus") and not g.get("focus_terms") and cats & rel
                                                   or cats & set(g.get("focus") or []) or says(g["_frx"])):
            out.append(g["id"])
    return out


def group_summary(clusters, groups):
    """Per group: how much reporting, how serious, where, and its lead events."""
    from piquet.briefs import posted_at, read_url  # imported when called: defined later
    now, out = time.time(), []
    for g in groups:
        evs = sorted((r for r in clusters if g["id"] in r.get("groups", [])),
                     key=lambda r: (LEVELS.index(r["level"]), -r["n_sources"], -r["last_seen"]))
        where = Counter(c for r in evs for c in r["countries"][:3] if not g["_members"] or c in g["_members"])
        out.append({"id": g["id"], "name": g["name"], "kind": g.get("kind", ""), "about": g.get("about", ""),
                    "members": g.get("members", []), "n_events": len(evs), "custom": bool(g.get("custom")),
                    "n_sources": len({s for r in evs for s in r.get("sources", [])}),
                    "level": evs[0]["level"] if evs else None,
                    "counts": {lv: sum(1 for r in evs if r["level"] == lv) for lv in LEVELS},
                    "recent": sum(1 for r in evs if now - r["last_seen"] < 12 * 3600),
                    "where": where.most_common(5),
                    "lead": [{"id": r["id"], "headline": r["headline"], "source": r["headline_source"], "level": r["level"],
                              "n_sources": r["n_sources"], "last_seen": r["last_seen"],
                              "url": read_url(r), "posted": posted_at(r)} for r in evs[:4]],
                    "ids": [r["id"] for r in evs[:150]],
                    "last_seen": max((r["last_seen"] for r in evs), default=0)})
    return out


def watched_groups(p=None):
    ids = {g["id"] for g in load_groups()}
    return [x for x in (p or profile()).get("groups", []) if x in ids]


def groups_view(p):
    w = watched_groups(p)
    defs = {g["id"]: g for g in load_groups()}
    gs = [dict(g, watched=g["id"] in w, badge=group_badge(defs.get(g["id"], g)),
               edit={k: defs[g["id"]].get(k) for k in GROUP_KEYS} if g["id"] in defs and defs[g["id"]].get("custom") else None)
          for g in PICTURE.get("groups", []) if g["id"] in defs]
    gs.sort(key=lambda g: (not g["watched"], g["level"] is None, LEVELS.index(g["level"]) if g["level"] else 9, -g["n_events"]))
    pins = card_pins("groups")
    for g in gs:
        g["pin"] = pins.get(g["id"])
    # Pins hold their places among the watched groups, as briefs list them.
    mine = pin_order([g for g in gs if g["watched"]], "groups")
    return {"generated": PICTURE.get("generated"), "groups": mine + [g for g in gs if not g["watched"]], "watched": w}


def group_events(gid, p):
    from piquet.pages import card  # imported when called: defined later
    g = next((x for x in PICTURE.get("groups", []) if x["id"] == gid), None)
    if not g:
        return None
    idx, hay = PICTURE.get("index", {}), PICTURE.get("hay", {})
    return dict(g, events=[card(idx[i], tailor(idx[i], p, hay.get(i, ""))) for i in g["ids"] if i in idx])


def groups_snapshot(pic, p):
    """The watched groups at the time of a brief, for its Groups section, pinned ones in their places."""
    w = watched_groups(p)
    return pin_order([{k: g.get(k) for k in ("id", "name", "level", "n_events", "n_sources", "recent", "where", "lead", "last_seen")}
                      for g in (pic or {}).get("groups", []) if g["id"] in w and g["n_events"]], "groups")


# ---------------------------------------------------------------- pinned cards
# A theater or group card the reader pinned keeps its place (first, third...) on the War Room or Groups page,
# in briefs and in editorials, whatever the news does; the others sort as always around it.
PIN_KINDS = ("war", "groups")


def card_pins(kind):
    from piquet.reports import as_int  # imported when called: defined later
    pins = (kv_get("card_pins") or {}).get(kind) or {}
    return {str(k)[:80]: max(0, min(99, as_int(v, 0))) for k, v in pins.items() if isinstance(pins, dict)}


def pin_order(items, kind, key="id"):
    """The list with each pinned card at its place (or last, when the list is shorter), the rest in their order."""
    pins = card_pins(kind)
    if not pins:
        return list(items)
    out = [x for x in items if x.get(key) not in pins]
    for at, x in sorted(((pins[x[key]], x) for x in items if x.get(key) in pins), key=lambda q: q[0]):
        out.insert(min(at, len(out)), x)
    return out


def pin_set(kind, cid, at):
    """Pin a card at a place (0 is first), or unpin it with at None."""
    from piquet.reports import as_int  # imported when called: defined later
    if kind not in PIN_KINDS:
        raise ValueError("No such page")
    cid = str(cid or "")[:80]
    known_ = {t["id"] for t in load_theaters()} if kind == "war" else {g["id"] for g in load_groups()}
    if cid not in known_:
        raise ValueError("No such card")
    allp = kv_get("card_pins") or {}
    mine = dict(card_pins(kind))
    if at is None:
        mine.pop(cid, None)
    else:
        at = max(0, min(99, as_int(at, 0)))
        # The card that held that place moves to where this one was, so two pins never share a place.
        old = mine.get(cid)
        for k, v in list(mine.items()):
            if v == at and k != cid:
                if old is None:
                    del mine[k]
                else:
                    mine[k] = old
        mine[cid] = at
    allp[kind] = mine
    kv_set("card_pins", allp)
    return mine


# ================================================================ theater maps

# One map for a War Room theater or an area command, framed on its area, in three kinds the editor picks: its
# forces (the countries fighting and the forces counted in and around it, its neighbours and NATO members,
# the command over it, and for Russia and Ukraine ISW's assessed front), its incidents over the last 180
# days (each a mark by kind: airspace incursions, drone and missile attacks, strikes, fighting on the ground,
# exercises, at sea, and UCDP's events when its token is set), or S2's CIP as published. Each comes with its
# legend, the sources it drew on and the dates it is as of; the War Room shows it, and spreads, exposés and
# printed pages carry it as an SVG.
# Incidents are kept 180 days whatever the articles' retention: one row per event and theater, placed at the
# first place the theater's places list names in its headline or opening (conflict-facts.json "places"), or at its
# country's middle (marked "country only"), and sorted into a kind by the Incident kinds words.
INCIDENT_DAYS = 180
INCIDENT_COLORS = {"airspace": "#2E86C1", "drone": "#D35400", "missile": "#C0392B", "strike": "#7B241C", "clash": "#7D3C98",
                   "exercise": "#1F7A8C", "naval": "#1B2F6B", "other": "#7F8C8D", "ucdp": "#5B6576"}
INCIDENT_LABELS = {"airspace": "Airspace incursions", "drone": "Drone attacks", "missile": "Missiles and rockets", "strike": "Strikes and shelling",
                   "clash": "Fighting on the ground", "exercise": "Exercises", "naval": "At sea", "other": "Other fighting", "ucdp": "UCDP events"}
MAP_KINDS = {"forces": "Forces", "incidents": "Incidents", "cip": "S2 CIP", "all": "Map"}
# The layers of a theater's one map (kind "all"), as the Layers panel names them, and which are on at first.
# Each kind of incident as a symbol (MIL-STD-2525C; who did it is not read, so unknown, yellow).
INC_SYM = {"strike": ("EUIPBC----", "Strike or explosion"), "drone": ("SUAPMFQ---", "Drone attack"), "missile": ("SUAPWM----", "Missile or rocket"),
           "clash": ("EUIPBF----", "Fighting on the ground"), "naval": ("SUSP------", "At sea"), "airspace": ("SUAPMF----", "Airspace incursion"),
           "exercise": ("SUGPU-----", "Exercise"), "other": ("EUIPB-----", "Other fighting")}
WORLD_BOX = (-180.0, -58.0, 180.0, 84.0)   # the whole world once, edge to edge, nothing drawn twice
# The CIP map's sections: one region a map, each built with only what falls in its box, so no map has to
# carry the whole world's marks. (id, name, (lon0, lat0, lon1, lat1)); they overlap a little at their edges.
MAP_SECTIONS = [("north-america", "North America", (-170.0, 7.0, -50.0, 72.0)), ("latin-america", "Latin America", (-118.0, -56.0, -32.0, 33.0)),
                ("europe", "Europe", (-25.0, 34.0, 45.0, 71.0)), ("mideast", "Middle East and North Africa", (-18.0, 12.0, 63.0, 43.0)),
                ("africa", "Africa", (-20.0, -36.0, 52.0, 20.0)), ("russia", "Russia and Central Asia", (25.0, 35.0, 180.0, 78.0)),
                ("south-asia", "South Asia", (58.0, 4.0, 98.0, 38.0)), ("east-asia", "East Asia and the Pacific", (92.0, -48.0, 180.0, 54.0))]
MAP_SECTION = {k: (n, b) for k, n, b in MAP_SECTIONS}


def map_section_box(sid):
    """A section's box, or the whole world's."""
    return MAP_SECTION[sid][1] if sid in MAP_SECTION else WORLD_BOX
MAP_LAYERS = [("areas", "Theaters and commands", True), ("admin1", "State and province colours", True), ("forces", "Forces", True), ("front", "Front lines (ISW)", True), ("fills", "Country colours", True), ("incidents", "Incidents", True),
              ("ucdp", "UCDP events", False), ("cip", "S2 CIP", False), ("arms", "Arms flows (SIPRI)", False), ("costs", "Costs (estimates)", False), ("adiz", "ADIZ zones", False), ("fires", "Fires (NASA FIRMS)", False), ("acled", "ACLED events", False), ("strikes", "Unique strikes", False), ("ground", "Ground changed (ISW)", False), ("air", "Military aircraft (adsb.lol)", False), ("encounters", "Close encounters", False), ("sats", "Satellites (CelesTrak)", False), ("ioda", "Internet outages (IODA)", False), ("tfr", "Flight restrictions and airports (FAA)", True), ("time", "Hour lines and date line", True), ("towns", "Towns", True)]
ISW_ITEM = "https://www.arcgis.com/sharing/rest/content/items/9f04944a2fe84edab9da31750c2b15eb"
ISW_PAGE = "https://understandingwar.org/"
# ISW's layers kept, each simplified to about a kilometre: what the forces map draws for Russia and Ukraine.
ISW_LAYERS = {"Assessed Russian-Controlled Terrain": "control", "Assessed Russian Advances": "advance",
              "Russian-controlled Ukrainian Territory Before Feb 24, 2022": "pre2022"}
ISW_STYLE = {"pre2022": ("#7B241C", .55, "Held by Russia before 24 Feb 2022"), "control": ("#C0392B", .45, "Assessed Russian-controlled"),
             "advance": ("#E67E22", .6, "Assessed Russian advances")}
ISW_BOX = (22.0, 44.0, 40.5, 52.5)   # Ukraine and the front, to tell whether a map reaches them
ISW_MB = 1.8
_CONFL = {"at": 0, "d": {}}
_INC_RX = {}


def conflicts_extra():
    """conflict-facts.json's places and conflicts.json's map frames, read again when either changes."""
    d = conflicts_doc()
    mt = _CONFLICTS["at"]
    if mt != _CONFL["at"]:
        places = {k: tuple(v) for k, v in (d.get("places") or {}).items() if isinstance(v, list) and len(v) == 2}
        rx = re.compile(r"(?<![\w-])(" + "|".join(re.escape(k) for k in sorted(places, key=len, reverse=True)) + r")(?![\w-])") if places else re.compile(r"(?!)")
        _CONFL.update(at=mt, d={"places": places, "rx": rx, "boxes": {k: tuple(v) for k, v in (d.get("boxes") or {}).items()}})
    return _CONFL["d"]


def in_box(pt, box):
    return pt is not None and box[0] <= pt[1] <= box[2] and box[1] <= pt[0] <= box[3]


def incident_kind(text):
    """The first Incident kind whose words the text carries, or None."""
    for kind, words in (LEX.get("incidents") or {}).items():
        key = (kind, tuple(words))
        if key not in _INC_RX:
            _INC_RX[key] = compile_terms(words)
        if _INC_RX[key].search(text or ""):
            return kind
    return None


# ---- Seasonal offensives: a war's or insurgency's fighting named by its campaign season, as commentators
# do ("the winter offensive"): winter November to February, spring March to May, summer June to August, autumn
# September and October in the northern hemisphere; six months on south of the equator. With the season's war events
# and strike events to date against the season before, a day against a day, from the theater's own events (counts of
# events only: numbers read out of reports, such as drones launched, are never summed across them).
SEASON_N = ((3, "Spring"), (6, "Summer"), (9, "Autumn"), (11, "Winter"))
SEASON_S = ((3, "Autumn"), (5, "Winter"), (9, "Spring"), (12, "Summer"))
SEASON_KINDS = ("war", "insurgency")


def campaign_seasons(ts=None, south=False):
    """[(name, start, end)] of campaign seasons around ts (local midnight on the 1st of each boundary month), oldest first."""
    ts = ts or time.time()
    y = datetime.fromtimestamp(ts, TZ).year
    b = sorted((datetime(yy, m, 1, tzinfo=TZ).timestamp(), nm) for yy in (y - 2, y - 1, y, y + 1) for m, nm in (SEASON_S if south else SEASON_N))
    return [(nm, s, b[i + 1][0]) for i, (s, nm) in enumerate(b[:-1])]


def season_label(name, start, end):
    a, z = datetime.fromtimestamp(start, TZ), datetime.fromtimestamp(end - 1, TZ)
    return f"{name} offensive {a.year}" + (f"–{z.year % 100:02d}" if z.year != a.year else "")


def theater_season(tid, ts=None):
    """The theater's campaign season now and the one before, with its war events, strikes, drones and missiles: None for
    a theater that is not a war or insurgency."""
    ts = ts or time.time()
    t = next((x for x in load_theaters() if x["id"] == tid), None)
    if not t or t.get("kind") not in SEASON_KINDS:
        return None
    try:
        b = theater_box("w", tid, [t])
        south = (b[1] + b[3]) / 2 < 0
    except Exception:
        south = False
    ss = campaign_seasons(ts, south)
    i = next(k for k, (_, s, e) in enumerate(ss) if s <= ts < e)
    held = (db().execute("SELECT MIN(ts) FROM battle WHERE theater=?", (tid,)).fetchone() or [None])[0]

    def count(s, e):
        ev, seen = {"events": 0, "strikes": 0}, set()
        for eid, d in db().execute("SELECT eid, data FROM battle WHERE theater=? AND ts >= ? AND ts < ?", (tid, s, e)).fetchall():
            if eid in seen:
                continue
            seen.add(eid)
            x = json.loads(d)
            ev["events"] += 1
            ev["strikes"] += 1 if x.get("strikes") else 0
        return ev
    name, s, e = ss[i]
    pn, ps, pe = ss[i - 1]
    days = max(1, (min(ts, e) - s) / 86400)
    pdays = max(1, (pe - max(ps, held or ps)) / 86400)
    now = count(s, ts)
    # The season before, when Piquet held any of it (a part only is said so); else none.
    prev = dict(count(ps, pe), label=season_label(pn, ps, pe), per_day=0, partial=bool(held and held > ps), held_from=held or 0) if held and held < pe else None
    if prev:
        prev["per_day"] = round(prev["events"] / pdays, 1)
    return {"name": name, "label": season_label(name, s, e), "start": s, "end": e, "day": int((ts - s) // 86400) + 1, "days": int(round((e - s) / 86400)),
            "south": south, "now": dict(now, per_day=round(now["events"] / days, 1)), "prev": prev}


def theater_box(kind, sid, th, com=None):
    """(lon0, lat0, lon1, lat1) a theater's or command's map shows."""
    from piquet.briefs import fit_box  # imported when called: defined later
    X = conflicts_extra()
    if kind == "w" and sid in (X.get("boxes") or {}):
        return X["boxes"][sid]
    if kind == "c" and com and com.get("box"):
        return tuple(com["box"])
    if kind == "x":
        return map_section_box(sid)
    pts = []
    for t in th:
        pts += [p for p in (dep_point(c) for c in t.get("countries") or []) if p]
        pts += [X["places"][n] for n in t.get("terms") or [] if n in (X.get("places") or {})]
    return fit_box(pts, pad=3.0, min_w=14.0, aspect=0.62) if pts else (-170.0, -56.0, 180.0, 76.0)


# Cities of 50,000 or more from GeoNames (cities.json), to place a report at the town it names and to write the
# largest towns on a plain map. Words that are also town names ("Nice", "Mobile", "Reading") never count alone:
# a town counts only inside the map's frame and in a country the report or the theater names.
_CITIES = {"at": 0, "rows": [], "rx": {}}
CITY_NOT = {"Nice", "Mobile", "Reading", "Bath", "Split", "Mercedes", "Victoria", "Florence", "Sale", "Rest", "Bergen", "March", "Paradise",
            "Hope", "Independence", "Liberty", "Union", "Concord", "Orange", "Lincoln", "Jackson", "Columbus", "Hamilton", "Kingston", "Washington",
            "Georgetown", "Alexandria", "Santa", "Ocean", "Marina", "Gold Coast", "Central", "Mandi", "Bar", "Gaza City"}


def cities():
    """[{name, alt, lat, lon, country, pop}] from cities.json, read again when it changes."""
    path = fact_path("cities.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return []
    if mt != _CITIES["at"]:
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError) as e:
            log(f"cities.json: {e}")
            return []
        names = {cc: n for n, cc in FLAG_CC.items()}
        _CITIES.update(at=mt, rx={}, rows=[{"name": r[0], "alt": r[1], "lat": r[2], "lon": r[3], "country": names.get(r[4].lower(), r[4]), "pop": r[5]}
                                           for r in d.get("cities") or [] if len(r) == 6])
    return _CITIES["rows"]


def city_match(text, box, countries):
    """The first town the text names that lies inside box and in one of countries: (lat, lon, name), or None."""
    key = (tuple(round(v, 2) for v in box), tuple(sorted(countries)))
    got = _CITIES["rx"].get(key)
    if got is None:
        rows = [c for c in cities() if c["country"] in countries and in_box((c["lat"], c["lon"]), box)]
        by = {}
        for c in rows:
            for n in (c["name"], c["alt"]):
                if n and len(n) >= 4 and n not in CITY_NOT and name_keys(n) not in by:
                    by[name_keys(n)] = c
        # GeoNames' towns of 1,000 or more there, under every name it knows (when downloaded), largest first.
        try:
            from piquet.signals import geo_rows  # imported when called: defined later
            for c in geo_rows(countries, box):
                for n in c["names"]:
                    by.setdefault(name_keys(n), c)
        except Exception as e:
            log(f"place names: {e}")
        by.pop("", None)
        got = _CITIES["rx"][key] = (max((k.count(" ") + 1 for k in by), default=0), by)
        if len(_CITIES["rx"]) > 400:
            _CITIES["rx"].clear()
    maxw, by = got
    for key, v in (name_scan(text, by, maxw, every=True) if by else []):
        if " " not in key and city_in_name(text, key):
            continue
        return v["lat"], v["lon"], v["name"]
    return None


# Words before a name that make it a person's: "IRGC chief Ahmad Vahidi", "President Ali", "Gen. Hasan".
CITY_TITLE = re.compile(r"(?:chief|commander|minister|president|premier|general|gen\.|spokesman|spokeswoman|spokesperson|leader|head|"
                        r"envoy|official|colonel|col\.|lt\.|major|maj\.|captain|capt\.|sheikh|imam|ayatollah|mr\.|mrs\.|ms\.|dr\.|said|says)\s+$", re.I)


CITY_AFTER_OK = set("""The On In At As And But Or Of To From For With After Before During Region Province Oblast District Governorate
    City Airport Airbase Port Harbour Harbor Bay Strait Gulf Sea River State Street Square Base Air Mosque Hospital University Camp
    Refinery Plant Station Bridge Dam Highway Road Border Crossing Valley Hills Island Islands Peninsula Front Sector County Municipality""".split())


def city_in_name(text, word):
    """Whether a one-word town name in text is part of a person's name: a title before it, or a capitalised name right
    after it (Ahmad Vahidi), every time it appears."""
    hits = list(re.finditer(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])", text or ""))
    if not hits:
        return False
    def person(m):
        after = re.match(r"\s+([A-Z][a-z][\w'’-]*)", text[m.end():])
        return bool(CITY_TITLE.search(text[max(0, m.start() - 30):m.start()])) or bool(after and after.group(1).lower() not in TOLL_STOP
                                                                                     and after.group(1) not in CITY_AFTER_OK)
    return all(person(m) for m in hits)


def city_marks(svg, box, proj, w, n=14, more=160):
    """The largest towns inside the map's frame, each a small dot and its name, written over the land and under
    nothing that can be tapped. A still copy shows n of them, one name per patch; the rest, largest first, come
    hidden (class x) for the app's zoom to show as there is room for them (maps.js)."""
    if not svg:
        return svg
    taken, out, rest = set(), [], []
    for c in sorted((c for c in cities() if in_box((c["lat"], c["lon"]), box)), key=lambda c: -c["pop"]):
        x, y = proj(c["lat"], c["lon"])
        if not (0 <= x <= w):
            continue
        cell = (int(x // (w / 9)), int(y // (w / 14)))
        shown = len(out) < n and cell not in taken
        if shown:
            taken.add(cell)
        elif len(rest) >= more:
            continue
        g = f'<g class="cty{"" if shown else " x"}"><circle cx="{x:.1f}" cy="{y:.1f}" r="1.8"/><text x="{x + 3:.1f}" y="{y - 2:.1f}">{html.escape(c["name"])}</text></g>'
        (out if shown else rest).append(g)
        if len(out) >= n and len(rest) >= more:
            break
    # Largest first in the file, shown or not: the order the app fills the map in.
    style = ("<style>.cty{pointer-events:none}.cty.x{display:none}.cty circle{fill:#0E141B}.cty text{font:600 11.5px system-ui,sans-serif;fill:#0E141B;stroke:#fff;"
             "stroke-width:3px;paint-order:stroke}</style>")
    return svg.replace("</svg>", style + '<g data-layer="towns">' + "".join(out + rest) + "</g></svg>", 1) if out else svg


# A place named as the one acting ("Moscow strikes", "Kyiv says"), not as where something happened.
INCIDENT_ACTOR_RX = re.compile(r"(?:'s)?\s+(?:strikes|attacks|hits|shells|bombs|says|said|warns|claims|launches|fires|sends|accuses|denies|vows)\b", re.I)


# A report about an attack that happened before: an award for it, its anniversary, a trial, a look back. Its publication
# day is not the attack's day, so it is no incident.
INCIDENT_RETRO = re.compile(r"\b(?:receives?|received|awarded|awards?|honou?r(?:s|ed)?|medals?|bronze star|silver star|purple heart|medal of honor|"
                            r"anniversary|remembers?|remembered|remembering|recalls?|recalled|commemorat\w*|memorial|tribute|years? (?:ago|after|since|on)|"
                            r"months? after|looks? back|lessons (?:of|from)|documentary|memoir|book|film|trial|sentenced|convicted|court-martial\w*|"
                            r"indicted|pleads? guilty|lawsuit|inquiry into|investigation into|report on)\b", re.I)


# Words that say an attack is weighed, threatened, warned of or planned, not done ("Trump weighs
# holding off on new Iran strikes" and an IRGC chief's warning were mapped as strikes). They stop a headline standing for
# an incident unless it also says something was done (INCIDENT_DONE).
INCIDENT_UNREAL = re.compile(r"\b(?:weigh(?:s|ing)?|consider(?:s|ing)?|mull(?:s|ing)?|debat(?:es?|ing)|warn(?:s|ed|ing)?|threat(?:en(?:s|ed|ing)?|s)?|"
                             r"vow(?:s|ed)?|pledg\w*|could|would|might|plans?|planning|ready to|prepared to|prepar(?:es|ing) (?:for|to)|"
                             r"hold(?:s|ing)? off|options?|possible|potential|unless|if|ultimatum|deadline|calls? for|urg(?:es|ed|ing))\b", re.I)
INCIDENT_DONE = re.compile(r"\b(?:kill(?:s|ed)|dead|died|wound(?:s|ed)|injur(?:es|ed)|hit|hits|struck|destroy(?:s|ed)|down(?:s|ed)|shot down|"
                           r"intercept(?:s|ed)|explod(?:es|ed)|exploded|blasts?|launch(?:es|ed)|fired|shell(?:s|ed)|bomb(?:s|ed)|attacked|"
                           r"targeted|raided|seized|captured|ambushed|clashed|sank|sunk)\b", re.I)


# An analysis, explainer or opinion about attacks, not a report of one ("Iran's High-Stakes Hormuz
# Strategy: Why Tanker Attacks Persist" was pinned as an attack).
INCIDENT_ANALYSIS = re.compile(r"^(?:why|how|what)\b|\b(?:why|how) (?:\w+ ){0,4}(?:persist|matter|work|happen|escalat\w*)|\bexplain\w*|\banalysis\b|"
                               r"\bstrategy\b|\bopinion\b|\bcommentary\b|\bwhat (?:we know|to know)\b|\blessons\b|\bthe case for\b", re.I)


def incident_unreal(h):
    """Whether a headline only weighs, threatens or plans an attack, or analyses attacks rather than reporting one."""
    return bool(INCIDENT_ANALYSIS.search(h or "")) or (bool(INCIDENT_UNREAL.search(h or "")) and not INCIDENT_DONE.search(h or ""))


def incident_ok(headline):
    """Whether a headline can stand for an incident: it says an attack or fighting (an incident kind or a war word in
    the headline itself, not only in other reports grouped with it), it is not a look back at one (INCIDENT_RETRO),
    and it says one was done, not weighed, threatened or planned (INCIDENT_UNREAL)."""
    h = headline or ""
    return bool(h) and not INCIDENT_RETRO.search(h) and not incident_unreal(h) and bool(incident_kind(h) or WAR_HEAD.search(h))


def incident_place(r, t, box):
    """(lat, lon, place, exact) for an event in a theater: the first place on its list the headline names, else
    the opening, inside the theater's frame; else the middle of its first country in the theater."""
    X = conflicts_extra()
    ledes = " ".join((m.get("lede") or "") for m in (r.get("members") or [])[:3])
    for text in (r.get("headline") or "", ledes):
        for m in X["rx"].finditer(text):
            # "Moscow strikes Kyiv": a capital used for its government acts, it is not where it happened.
            if INCIDENT_ACTOR_RX.match(text, m.end()):
                continue
            pt = X["places"][m.group(1)]
            if in_box(pt, box):
                return pt[0], pt[1], m.group(1), True
    mine = set(t.get("countries") or [])
    # A town the report names, inside the frame, in the theater's countries or one the report itself names: never a
    # neighbour's town the report does not name (F08: "IRGC chief Ahmad Vahidi" put a strike at Al Ahmadi, Kuwait).
    where = mine | set((r.get("countries") or [])[:3])
    for text in (r.get("headline") or "", ledes):
        hit = city_match(text, box, where)
        if hit:
            return hit[0], hit[1], hit[2], True
    # Past the frame, inside the theater's reach: a place on the list, or a town in one of the theater's own countries
    # (a strike deep in Russia: Ust-Luga, Samara), so it is placed where it happened, not at a country's middle.
    reach = t.get("reach")
    if isinstance(reach, list) and len(reach) == 4:
        for text in (r.get("headline") or "", ledes):
            for m in X["rx"].finditer(text):
                if INCIDENT_ACTOR_RX.match(text, m.end()):
                    continue
                pt = X["places"][m.group(1)]
                if in_box(pt, reach):
                    return pt[0], pt[1], m.group(1), True
            hit = city_match(text, tuple(reach), mine)
            if hit:
                return hit[0], hit[1], hit[2], True
    for c in (r.get("countries") or [])[:3]:
        pt = dep_point(c)
        if (c in mine or in_box(pt, box)) and pt and in_box(pt, box):
            return pt[0], pt[1], c, False
    return None


def incidents_record(pic=None):
    """Each theater's incidents from the picture now: its events and the fighting reported mainly in its countries,
    one row per event and theater, placed and sorted into a kind. Older than INCIDENT_DAYS go."""
    from piquet.briefs import scope_hit  # imported when called: defined later
    pic = pic or PICTURE
    idx, rows = pic.get("index", {}), []
    live = {t["id"]: set(t.get("ids") or []) for t in (pic.get("war") or {}).get("theaters", [])}
    for t in load_theaters():
        box = theater_box("w", t["id"], [t])
        places = set(t.get("countries") or [])
        for i, r in idx.items():
            if i not in live.get(t["id"], ()) and not scope_hit("w", t["id"], places, r):
                continue
            if not incident_ok(r.get("headline")):
                continue
            text = (r.get("headline") or "") + " " + " ".join((m.get("lede") or "") for m in (r.get("members") or [])[:3])
            kind = incident_kind(r.get("headline") or "") or incident_kind(text) or ("other" if WARLIKE & set(r.get("categories") or []) else None)
            # An attack its reports date two or more days before Piquet read them is no incident of now (F05).
            if kind and event_ts([((m.get("title") or "") + ". " + (m.get("lede") or ""), m.get("published")) for m in (r.get("members") or [])[:4]],
                                 r.get("first_seen") or time.time()) < (r.get("first_seen") or time.time()) - 2 * 86400:
                continue
            pt = incident_place(r, t, box) if kind else None
            if pt:
                rows.append((f"{i}:{t['id']}", t["id"], kind, pt[0], pt[1], r.get("first_seen") or time.time(), r["headline"][:300],
                             r.get("headline_url") or "", pt[2] + ("" if pt[3] else "*"), r.get("headline_source") or ""))
    with db() as c:
        c.executemany("INSERT OR REPLACE INTO incidents VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        c.execute("DELETE FROM incidents WHERE ts < ?", (time.time() - INCIDENT_DAYS * 86400,))
    return len(rows)


UCDP_MATCH_KM, UCDP_MATCH_SECS = 25, 1.5 * 86400


def ucdp_incident_text(e):
    """A UCDP event as a line: who fought, deaths (best estimate, low to high), civilians among them, where."""
    who = " and ".join(x for x in (e.get("a"), e.get("b")) if x)
    d = f"{e['best']:,} killed" + (f" (UCDP's range {e['low']:,} to {e['high']:,})" if e.get("low") != e.get("high") else "")
    return ", ".join(x for x in (f"{who}: {d}" if who else d, f"{e['civ']:,} of them civilians" if e.get("civ") else "", e.get("where") or "") if x)


def ucdp_incidents(tids, lo, hi):
    """UCDP's events in these theaters' frames between lo and hi, as incidents: kind "ucdp", deaths as UCDP
    estimates them, the conflict's UCDP page as the address. [] without a token or before the first read."""
    from piquet.profiles import free_key  # imported when called: defined later
    if not tids or not free_key("ucdp"):
        return []
    cur = kv_get("ucdp") or {}
    out, seen = [], set()
    for t in load_theaters():
        if t["id"] not in tids:
            continue
        gws = {UCDP_GW[c] for c in t.get("countries") or [] if c in UCDP_GW}
        box = theater_box("w", t["id"], [t])
        for ver, r in (cur.get("rel") or {}).items():
            for e in r.get("events") or []:
                ts = ucdp_ts(e.get("date")) + 43200
                if e["gw"] not in gws or e.get("lat") is None or not lo <= ts <= hi or e["id"] in seen or not in_box((e["lat"], e["lon"]), box):
                    continue
                seen.add(e["id"])
                out.append({"id": f"ucdp{e['id']}", "theater": t["id"], "kind": "ucdp", "lat": e["lat"], "lon": e["lon"], "ts": ts,
                            "headline": ucdp_incident_text(e), "url": f"https://ucdp.uu.se/conflict/{e['cid']}" if e.get("cid") else "https://ucdp.uu.se/",
                            "place": e.get("where") or "", "exact": not e.get("prec") or e["prec"] <= 3, "src": "UCDP", "gdelt": False,
                            "ucdp": {"best": e["best"], "low": e["low"], "high": e["high"], "civ": e.get("civ", 0), "violence": e.get("kind", ""),
                                     "date": e.get("date", ""), "release": ver}})
    return out


def ucdp_match(news, ucdp):
    """Set each UCDP event beside the reports of the same theater within a day and a half and UCDP_MATCH_KM, both
    placed exactly: the UCDP event lists them ("also"), each report carries UCDP's death estimate ("ucdp_match")."""
    for u in ucdp:
        if not u["exact"]:
            continue
        for e in news:
            if e["theater"] != u["theater"] or not e["exact"] or abs(e["ts"] - u["ts"]) > UCDP_MATCH_SECS or km((e["lat"], e["lon"]), (u["lat"], u["lon"])) > UCDP_MATCH_KM:
                continue
            u.setdefault("also", []).append({"id": e["id"], "headline": e["headline"], "url": e["url"], "src": e["src"] + (", via GDELT" if e["gdelt"] else "")})
            e.setdefault("ucdp_match", []).append({"id": u["id"], "url": u["url"], **u["ucdp"]})


def incidents_for(tids, lo, hi, ucdp=False):
    """The incidents of these theaters between lo and hi, one row an event. ucdp: UCDP's events too, each set beside
    the reports it matches (the incident lists; the map draws UCDP as its own layer, and the signals count only
    what was reported as it happened)."""
    q = ",".join("?" * len(tids))
    # Placed from news reports: withheld while the audit's fixes are made; UCDP's own events stay (a dataset).
    rows = db().execute(f"SELECT id, theater, kind, lat, lon, ts, headline, url, place, src FROM incidents WHERE theater IN ({q}) AND ts BETWEEN ? AND ? ORDER BY ts",
                        (*tids, lo, hi)).fetchall() if tids and not withheld("attacks") else []
    seen, out = set(), []
    ths = {t["id"]: t for t in load_theaters()} if rows else {}
    owned = {c for t in ths.values() for c in t["countries"]}
    for x in rows:
        eid = x[0].split(":", 1)[0]
        # Rows kept before the 22 Nov rules: a threat as an attack, or another theater's story, leave the map.
        if not eid.startswith("gd") and (incident_unreal(x[6]) or (x[1] in ths and not battle_belongs(ths[x[1]], x[6], owned))):
            continue
        if eid not in seen:
            seen.add(eid)
            out.append({"id": eid, "theater": x[1], "kind": x[2], "lat": x[3], "lon": x[4], "ts": x[5], "headline": x[6], "url": x[7],
                        "place": x[8].rstrip("*"), "exact": not x[8].endswith("*"), "src": x[9], "gdelt": eid.startswith("gd")})
    if ucdp:
        u = ucdp_incidents(tids, lo, hi)
        ucdp_match(out, u)
        out = sorted(out + u, key=lambda e: e["ts"])
    return out



# ---- Filling the last 180 days from GDELT, pressed on the Incidents map or under Settings, GDELT
# Incidents start the day they were built. The fill reaches back INCIDENT_DAYS: GDELT's search for the part it still
# holds (about three months), a week and a theater a search, and before that GDELT's daily event files (one zip a day,
# about 7 MB), keeping only fighting and force events placed inside a theater's frame. Rows found this way have ids
# that start "gd" and say "via GDELT"; a report Piquet placed itself is never replaced. It can be stopped, and picks
# up where it stopped. When GDELT refuses the search (it rate-limits a busy connection for hours), the rest of the
# fill reads the daily event files instead, which GDELT serves from another host.
GDELT_EVENTS = "https://data.gdeltproject.org/events/"
INCBF_SEARCH_DAYS = 85          # GDELT's search keeps about three months
INCBF_FILE_MB = 7.2             # one day's event file
INCBF_PER_DAY = 25              # events kept a theater a day from the files, the most covered first
INCBF = {"run": False, "stop": False}
# CAMEO event codes kept from the files, and the kind each is (a kind in the address's words wins).
CAMEO_KIND = {"183": "strike", "190": "clash", "191": "naval", "192": "clash", "193": "clash", "194": "strike",
              "195": "strike", "196": "clash", "20": "strike", "150": "exercise", "152": "exercise", "153": "exercise"}


def cameo_kind(code):
    for n in (4, 3, 2):
        if code[:n] in CAMEO_KIND:
            return CAMEO_KIND[code[:n]]
    return None


def url_title(url):
    """A headline from an article's address: its longest worded path part, ids and endings dropped. '' if none."""
    best = ""
    for part in urlparse(url or "").path.split("/"):
        part = re.sub(r"\.(s?html?|php|aspx?)$", "", part)
        words = [w for w in re.split(r"[-_+]+", part) if w and not re.search(r"\d{3,}|^[0-9a-f]{8,}$", w)]
        if len(words) >= 3 and len(" ".join(words)) > len(best):
            best = " ".join(words)
    return (best[:1].upper() + best[1:])[:200] if best else ""


def incbf_theaters(src):
    """The theaters a fill covers: one source's (w: or c:), or every theater for ''."""
    from piquet.briefs import scope_target  # imported when called: defined later
    if not src:
        return load_theaters()
    th = scope_target(src)[3]
    if not th:
        raise LookupError("That has no theaters to fill.")
    return th


def incbf_state():
    return kv_get("incbf") or {}


def incbf_own_start():
    """When Piquet's own incidents begin: the fill stops there."""
    r = db().execute("SELECT MIN(ts) FROM incidents WHERE id NOT LIKE 'gd%'").fetchone()
    return min(time.time(), r[0]) if r and r[0] else time.time()


def incbf_plan(tids, st=None):
    """(searches, days) still to do for these theaters: searches as (theater, start, end) a week each over the part
    GDELT's search holds, days as YYYYMMDD event files before it. A fill the search refused (files_only) reads the
    event files for the whole span, up to yesterday's (a day's file comes out the next morning). What a stopped fill
    did is left out."""
    st = st if st is not None else incbf_state()
    now, end = time.time(), incbf_own_start()
    lo, cut = now - INCIDENT_DAYS * 86400, now - INCBF_SEARCH_DAYS * 86400
    if st.get("files_only"):
        cut = min(end, now - 86400)
    done_w, done_d = set(st.get("weeks_done") or []), set(st.get("days_done") or [])
    searches, a = [], max(lo, cut)
    while a < end - 3600:
        z = min(end, a + 7 * 86400)
        searches += [(tid, a, z) for tid in tids if f"{tid}|{int(a // 86400)}" not in done_w]
        a = z
    days, d = [], lo
    while d < min(cut, end):
        k = datetime.fromtimestamp(d, timezone.utc).strftime("%Y%m%d")
        if k not in done_d:
            days.append(k)
        d += 86400
    return searches, days


INCBF_QUERY_MAX = 200           # GDELT refuses a longer search ("too short or too long")


# Broad words the search casts with; each headline found is then sorted by the Incident kinds words (Settings, Words).
INCBF_WORDS = ["airstrike", "drone", "missile", "shelling", "fighting", "airspace", "drills", "warship"]


def incbf_query(t):
    """The GDELT search for a theater's incidents: its countries and places and INCBF_WORDS, trimmed (places first,
    then words) to INCBF_QUERY_MAX."""
    places = list(dict.fromkeys((t.get("countries") or [])[:2] + (t.get("terms") or [])[:6]))
    words = list(INCBF_WORDS)
    q = lambda xs: "(" + " OR ".join(f'"{w}"' for w in xs) + ")" if len(xs) > 1 else f'"{xs[0]}"'
    make = lambda: f"{q(places)} {q(words)} sourcelang:english"
    while len(make()) > INCBF_QUERY_MAX and (len(places) > 1 or len(words) > 2):
        (places if len(places) > 2 or len(words) <= 2 else words).pop()
    return make()


class IncRows:
    """Rows a fill adds, skipping what is already there: the same address in a theater, or one of Piquet's own rows
    with the same theater, place, day and kind."""

    def __init__(self):
        self.urls, self.own = set(), set()
        for tid, url, place, ts, kind, iid in db().execute("SELECT theater, url, place, ts, kind, id FROM incidents"):
            self.urls.add((tid, url))
            if not iid.startswith("gd"):
                self.own.add((tid, (place or "").rstrip("*"), int(ts // 86400), kind))
        self.rows = []

    def add(self, tid, kind, lat, lon, ts, headline, url, place, exact, src):
        if not url or (tid, url) in self.urls or (tid, place, int(ts // 86400), kind) in self.own:
            return False
        self.urls.add((tid, url))
        self.rows.append((f"gd{hashlib.sha1(url.encode()).hexdigest()[:14]}:{tid}", tid, kind, lat, lon, ts, (headline or "")[:300],
                          url, place + ("" if exact else "*"), src))
        return True

    def save(self):
        n = len(self.rows)
        if self.rows:
            with db() as c:
                c.executemany("INSERT OR IGNORE INTO incidents VALUES(?,?,?,?,?,?,?,?,?,?)", self.rows)
        self.rows = []
        return n


def incbf_search(t, a, z, rows):
    """One week of a theater from GDELT's search. Returns the rows added."""
    GDOC_NOTE.text = ""
    f = lambda x: datetime.fromtimestamp(x, timezone.utc).strftime("%Y%m%d%H%M%S")
    arts = gdoc_get(f"{GDOC}?query={quote(incbf_query(t))}&mode=artlist&format=json&sort=datedesc&maxrecords=250"
                    f"&startdatetime={f(a)}&enddatetime={f(z)}")
    if arts is None:
        raise RuntimeError("GDELT refused the search; try again later.")
    if not arts and getattr(GDOC_NOTE, "text", ""):
        raise RuntimeError(f"GDELT could not run the search: {GDOC_NOTE.text}")
    box = theater_box("w", t["id"], [t])
    for x in arts:
        title = clean(x.get("title") or "")
        kind = incident_kind(title)
        pt = incident_place({"headline": title, "countries": (t.get("countries") or [])[:1]}, t, box) if kind else None
        if not pt:
            continue
        try:
            ts = datetime.strptime(x.get("seendate") or "", "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            ts = a
        rows.add(t["id"], kind, pt[0], pt[1], ts, title, x.get("url") or "", pt[2], pt[3], x.get("domain") or host_of(x.get("url") or ""))
    return rows.save()


def incbf_events(lines, day, th, rows):
    """A day's event file, its lines: the fighting and force events placed in a theater's frame, the most covered
    first, at most INCBF_PER_DAY a theater. Returns the rows added."""
    boxes = [(t, theater_box("w", t["id"], [t])) for t in th]
    d0 = datetime.strptime(day, "%Y%m%d").replace(tzinfo=timezone.utc)
    ts, early = d0.timestamp() + 43200, (d0 - timedelta(days=3)).strftime("%Y%m%d")
    picks = defaultdict(dict)
    for line in lines:
        f = line.rstrip("\n").split("\t")
        if len(f) < 58 or f[25] != "1" or f[49] not in ("3", "4", "5") or f[1] < early:
            continue
        kind = cameo_kind(f[26])
        if not kind:
            continue
        try:
            lat, lon, arts = float(f[53]), float(f[54]), int(f[33] or 0)
        except ValueError:
            continue
        url = f[57].strip()
        for t, box in boxes:
            if in_box((lat, lon), box):
                old = picks[t["id"]].get(url)
                if not old or arts > old[0]:
                    picks[t["id"]][url] = (arts, kind, lat, lon, f[50].split(",")[0].strip(), f[49] != "5")
    n = 0
    for tid, by in picks.items():
        for url, (arts, kind, lat, lon, place, exact) in sorted(by.items(), key=lambda kv: -kv[1][0])[:INCBF_PER_DAY]:
            title = url_title(url)
            kind = incident_kind(title) or kind
            rows.add(tid, kind, lat, lon, ts, title or f"{INCIDENT_LABELS[kind]}: {place}", url, place, exact, host_of(url))
    n += rows.save()
    return n


def incbf_day(day, th, rows):
    """Downloads one day's event file and keeps its incidents."""
    _, raw, _ = fetch_bytes(f"{GDELT_EVENTS}{day}.export.CSV.zip", limit=60_000_000, timeout=180)
    with zipfile.ZipFile(io.BytesIO(raw)) as z, z.open(z.namelist()[0]) as fh:
        return incbf_events(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"), day, th, rows)


def incbf_view():
    st = incbf_state()
    gd = db().execute("SELECT COUNT(*) FROM incidents WHERE id LIKE 'gd%'").fetchone()[0]
    return {"state": "running" if INCBF["run"] else st.get("state") or "", "done": st.get("done", 0), "total": st.get("total", 0),
            "found": st.get("found", 0), "msg": st.get("msg", ""), "at": st.get("at"), "src": st.get("src", ""), "rows": gd,
            "left": incbf_left(st)}


def incbf_left(st):
    """Steps a stopped fill has left, 0 for any other."""
    if st.get("state") != "stopped":
        return 0
    try:
        return sum(map(len, incbf_plan([t["id"] for t in incbf_theaters(st.get("src", ""))], st)))
    except LookupError:
        return 0


def incbf_start(src=""):
    """Starts the fill in the background. A stopped fill of the same theaters goes on where it stopped."""
    from piquet.settings import budget_blocks  # imported when called: defined later
    if INCBF["run"]:
        raise ValueError("A fill is already running.")
    why = budget_blocks()
    if why:
        raise ValueError(why)
    th = incbf_theaters(src)
    old = incbf_state()
    st = old if old.get("state") == "stopped" and old.get("src", "") == src else {"src": src, "weeks_done": [], "days_done": [], "found": 0}
    searches, days = incbf_plan([t["id"] for t in th], st)
    st.update(state="running", at=time.time(), msg="", total=len(searches) + len(days), done=0)
    kv_set("incbf", st)
    INCBF.update(run=True, stop=False)
    by_id = {t["id"]: t for t in th}

    def go():
        nonlocal days
        _WHO.kind = "app"
        rows = IncRows()
        try:
            for tid, a, z in searches:
                if INCBF["stop"]:
                    break
                why = budget_blocks()
                if why:
                    raise RuntimeError(why)
                try:
                    if _gdoc_cool["until"] - time.time() > 120:
                        raise RuntimeError("GDELT's search is cooling down after refusing")
                    st["found"] += incbf_search(by_id[tid], a, z, rows)
                except RuntimeError as ex:
                    # The search refused: the rest is read from the event files.
                    log(f"incidents fill: {ex}; reading GDELT's daily event files instead")
                    st["files_only"] = True
                    days = incbf_plan(list(by_id), st)[1]
                    st["total"] = st["done"] + len(days)
                    kv_set("incbf", st)
                    break
                st["weeks_done"].append(f"{tid}|{int(a // 86400)}")
                st["done"] += 1
                kv_set("incbf", st)
            for day in days:
                if INCBF["stop"]:
                    break
                why = budget_blocks()
                if why:
                    raise RuntimeError(why)
                t_day = time.time()
                st["found"] += incbf_day(day, th, rows)
                st["days_done"].append(day)
                # Under the baseline plan a day's file waits out its share of the plan's megabytes an hour.
                hold = INCBF_FILE_MB / PLAN_PACE["mbh"] * 3600 - (time.time() - t_day) if PLAN_PACE["mbh"] else 0
                while hold > 0 and not INCBF["stop"]:
                    time.sleep(min(2.0, hold))
                    hold -= 2.0
                st["done"] += 1
                kv_set("incbf", st)
            st.update(state="stopped" if INCBF["stop"] else "done", at=time.time())
            record("incidents", "fill", "ok", f"Incidents filled from GDELT: {st['found']} added"
                   + (f", stopped after {st['done']} of {st['total']} steps" if INCBF["stop"] else ""))
        except PullStopped:
            st.update(state="stopped", at=time.time())
        except Exception as ex:
            st.update(state="stopped", at=time.time(), msg=str(ex)[:200])
            record("incidents", "fill", "fail", f"Filling incidents from GDELT stopped: {ex}", traceback.format_exc())
        finally:
            kv_set("incbf", st)
            INCBF.update(run=False, stop=False)
    threading.Thread(target=go, daemon=True, name="incidents fill").start()
    return incbf_view()

# ---- ISW's assessed front (Russia and Ukraine)
def isw_simplify(ring, tol=0.01):
    """A ring of [lon, lat] pairs to a flat list at three decimals, dropping points within tol degrees of the last kept."""
    out, last = [], None
    for p in ring:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = round(float(p[0]), 3), round(float(p[1]), 3)
        if last is None or abs(x - last[0]) + abs(y - last[1]) >= tol:
            out += [x, y]
            last = (x, y)
    return out if len(out) >= 6 else []


def isw_read(d):
    """The layers kept from ISW's web map: {key: [flat rings]}, and its publication date."""
    out, pub = {}, ""
    for L in d.get("operationalLayers") or []:
        key = ISW_LAYERS.get(L.get("title"))
        fc = L.get("featureCollection") or {}
        if not key:
            continue
        for l in fc.get("layers") or []:
            for f in (l.get("featureSet") or {}).get("features") or []:
                pub = max(pub, str((f.get("attributes") or {}).get("pub_date") or ""))
                for ring in (f.get("geometry") or {}).get("rings") or []:
                    flat = isw_simplify(ring)
                    if flat:
                        out.setdefault(key, []).append(flat)
    return out, pub[:10]


def isw_cycle(force=False):
    """ISW's assessed control of terrain once a day: its item's date first (a couple of KB), and the map
    itself (about 1.8 MB) only when ISW has changed it."""
    cur = kv_get("isw") or {}
    path = os.path.join(DATA, "isw.json")
    if not force and time.time() - cur.get("at", 0) < 20 * 3600:
        return cur
    try:
        _, raw, _ = fetch_bytes(ISW_ITEM + "?f=json", limit=300_000)
        mod = (json.loads(raw.decode("utf-8", "replace")) or {}).get("modified") or 0
        if force or mod != cur.get("modified") or not os.path.exists(path):
            _, raw, _ = fetch_bytes(ISW_ITEM + "/data?f=json", limit=15_000_000, timeout=90)
            layers, pub = isw_read(json.loads(raw.decode("utf-8", "replace")))
            if not layers:
                raise ValueError("the map no longer carries its layers the way Piquet reads them")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"pub_date": pub, "modified": mod, "layers": layers}, f, separators=(",", ":"))
            try:
                from piquet.signals import terr_record  # imported when called: defined later
                terr_record(pub, layers)
            except Exception as e:
                log(f"ground: {e}")
            cur = {"at": time.time(), "modified": mod, "pub_date": pub, "error": ""}
        else:
            cur = dict(cur, at=time.time(), error="")
    except Exception as e:
        cur = dict(cur, at=time.time(), error=str(e)[:200])
        log(f"ISW: {e}")
    kv_set("isw", cur)
    return cur


def isw_data():
    try:
        with open(os.path.join(DATA, "isw.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---- ADIZ zones (Air Defense Identification Zones)
# The FAA's Airspace Boundary data (its open data hub, updated on the 28-day aeronautical cycle) holds the U.S. zones
# and the foreign ones it charts. Read with the official feeds: the layer's edit date each day (a few KB), the zones
# themselves (about 15 KB, simplified to about a kilometre) only when the FAA has changed them.
ADIZ_LAYER = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services/Boundary_Airspace/FeatureServer/0"
ADIZ_PAGE = "https://adds-faa.opendata.arcgis.com/datasets/faa::airspace-boundary-1"
ADIZ_CFR = "https://www.ecfr.gov/current/title-14/chapter-I/subchapter-F/part-99/subpart-B"
ADIZ_SEC_URL = "https://www.ecfr.gov/current/title-14/part-99/section-{}"
# The section of 14 CFR 99 that describes each U.S. zone's boundary.
ADIZ_SECTIONS = {"CONTIGUOUS": "99.43", "ALASKA": "99.45", "GUAM": "99.47", "HAWAII": "99.49"}
# What the rule asks of aircraft in a U.S. ADIZ: (what, the sections that say so).
ADIZ_RULES = [("A working two-way radio, with a continuous listening watch on the right frequency", ["99.9"]),
              ("A flight plan filed, activated and closed (a DVFR plan when flying visually), with the time and point of entry", ["99.9", "99.11"]),
              ("The transponder on, with altitude reporting if fitted; in the contiguous U.S. ADIZ, a coded transponder with altitude reporting is required", ["99.13"]),
              ("Position reports before entering", ["99.15"]),
              ("Who is exempt (slow flights near Hawaii, Alaska and Guam, short local flights, military and law enforcement)", ["99.1"])]
ADIZ_MB = 0.03
ADIZ_COLOR = "#6A3D9A"


def adiz_zones(features):
    """The FAA's ADIZ features as zones: the pieces of one zone joined, an inner boundary (Guam's, Hawaii's) made the
    hole in its outer one, so the zone is the band between. Rings that are a line (a seam at 180 degrees) are dropped."""
    zones = {}
    for f in features:
        a, g = f.get("attributes") or {}, f.get("geometry") or {}
        name = re.sub(r"\s+(INNER|OUTER) BOUNDARY$", "", str(a.get("NAME") or "").strip()).replace("CUBA OUTER ADIZ", "CUBA ADIZ")
        if not name:
            continue
        rings = [[(round(p[0], 3), round(p[1], 3)) for p in r] for r in g.get("rings") or []]
        rings = [r for r in rings if len(r) >= 4 and len({p[0] for p in r}) > 1 and len({p[1] for p in r}) > 1]
        z = zones.setdefault(name, {"name": name.title().replace("U.s.", "U.S.").replace("Adiz", "ADIZ"), "country": a.get("COUNTRY") or "",
                                    "outer": [], "inner": [], "alt": adiz_alt(a), "hours": adiz_hours(a)})
        z["inner" if "INNER BOUNDARY" in str(a.get("NAME")) else "outer"] += rings
    out = []
    for key, z in sorted(zones.items()):
        us = key.startswith(("ALASKA", "CONTIGUOUS", "HAWAII", "GUAM"))
        claim = "United States" if us else {"PHILIPPINE": "the Philippines"}.get(key.split(" ADIZ")[0], key.split(" ADIZ")[0].title())
        sec = next((v for k, v in ADIZ_SECTIONS.items() if key.startswith(k)), "")
        out.append({"name": z["name"], "claimant": claim, "us": us, "rings": z["outer"] + z["inner"], "holes": len(z["inner"]),
                    "law": "14 CFR Part 99, Subpart B (Security Control of Air Traffic)" + (f", § {sec}" if sec else "") if us else "",
                    "law_url": (ADIZ_SEC_URL.format(sec) if sec else ADIZ_CFR) if us else "", "section": sec,
                    "alt": z["alt"], "hours": z["hours"]})
    return out


def adiz_alt_words(alt):
    """A zone's altitudes in a line: "From the surface to unlimited", or "" when none are given."""
    if isinstance(alt, (list, tuple)):
        lo, hi = (list(alt) + ["", ""])[:2]
        return f"From {lo} to {hi}" if lo and hi else (f"From {lo}" if lo else f"Up to {hi}" if hi else "")
    return str(alt or "") if alt != "Not stated" else ""


def adiz_alt(a):
    """A zone's altitudes as the FAA's data gives them: (lower, upper) in words, or "" where it gives none."""
    def one(val, uom, code):
        code = str(code or "").upper()
        if code in ("SFC", "GND"):
            return "the surface"
        if code == "UNLTD":
            return "unlimited"
        try:
            v = float(val)
        except (TypeError, ValueError):
            return ""
        if v == -9998 or v < 0:
            return ""
        return f"FL{v:.0f}" if str(uom or "").upper() == "FL" else f"{v:,.0f} {str(uom or 'ft').lower()}"
    lo, hi = one(a.get("LOWER_VAL"), a.get("LOWER_UOM"), a.get("LOWER_CODE")), one(a.get("UPPER_VAL"), a.get("UPPER_UOM"), a.get("UPPER_CODE"))
    return [lo, hi]


def adiz_hours(a):
    c = str(a.get("WKHR_CODE") or "").upper()
    return "Continuous (H24)" if c == "H24" else str(a.get("WKHR_RMK") or c or "")


def point_in_zone(lat, lon, rings):
    """Whether a point is inside a zone, its inner boundary a hole (even-odd over every ring)."""
    inside = False
    for r in rings:
        for i in range(len(r)):
            (x1, y1), (x2, y2) = r[i - 1], r[i]
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def zone_km2(rings, holes):
    """A zone's area in square kilometres, on a sphere: its outer rings less its holes (the last rings)."""
    def ring(r):
        t = 0.0
        for i in range(len(r)):
            (x1, y1), (x2, y2) = r[i - 1], r[i]
            t += math.radians(x2 - x1) * (2 + math.sin(math.radians(y1)) + math.sin(math.radians(y2)))
        return abs(t) * 6371.0 ** 2 / 2
    n = len(rings) - holes
    return round(sum(ring(r) for r in rings[:n]) - sum(ring(r) for r in rings[n:]))


def adiz_covers(z):
    """What a zone covers, worked out from its shape: the seas, countries and largest cities whose points lie in it,
    its size and its span."""
    from piquet.briefs import WATERS  # imported when called: defined later
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    rings = z["rings"]
    seas = [w[0] for w in WATERS if any(point_in_zone(la, lo, rings) for la, lo in w[3])]
    ctys = sorted(c for c, (la, lo) in COUNTRY_PTS.items() if point_in_zone(la, lo, rings))
    big = sorted((c for c in cities() if point_in_zone(c["lat"], c["lon"], rings)), key=lambda c: -c["pop"])[:8]
    pts = [p for r in rings for p in r]
    ns = lambda v, a, b: f"{abs(v):.1f}°{a if v >= 0 else b}"
    xs = [p[0] for p in pts]
    if max(xs) - min(xs) > 180:   # across 180 degrees (Alaska's Aleutians): counted eastward from the western end
        east = [x + 360 if x < 0 else x for x in xs]
        w_, e_ = min(east), max(east)
        lon_txt = f"{ns(w_ if w_ <= 180 else w_ - 360, 'E', 'W')} to {ns(e_ - 360 if e_ > 180 else e_, 'E', 'W')}, across 180°"
    else:
        lon_txt = f"{ns(min(xs), 'E', 'W')} to {ns(max(xs), 'E', 'W')}"
    return {"seas": seas, "countries": ctys, "cities": [f"{c['name']} ({c['country']})" for c in big], "km2": zone_km2(rings, z.get("holes", 0)),
            "span": f"{ns(min(p[1] for p in pts), 'N', 'S')} to {ns(max(p[1] for p in pts), 'N', 'S')}, {lon_txt}"}


def ecfr_part99():
    """14 CFR Part 99 from eCFR's official API, each section's heading and text: {section: {title, text, url}}, with
    the date of the version read. About 5 KB compressed."""
    _, raw, _ = fetch_bytes("https://www.ecfr.gov/api/versioner/v1/titles.json", limit=2_000_000)
    day = next((t["latest_issue_date"] for t in (json.loads(raw.decode("utf-8", "replace")) or {}).get("titles") or [] if t.get("number") == 14), "")
    if not day:
        raise ValueError("eCFR gave no date for Title 14")
    _, raw, _ = fetch_bytes(f"https://www.ecfr.gov/api/versioner/v1/full/{day}/title-14.xml?part=99", limit=2_000_000)
    t = raw.decode("utf-8", "replace")
    out = {}
    for m in re.finditer(r'<DIV8 N="([^"]+)"[^>]*>\s*<HEAD>(.*?)</HEAD>(.*?)</DIV8>', t, re.S):
        txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(3)))).strip()
        txt = re.sub(r"\s*\[(?:Docket|Amdt|\d+ FR)[^\]]*\]\s*$", "", txt)
        out[m.group(1)] = {"title": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))).strip(), "text": txt,
                           "url": ADIZ_SEC_URL.format(m.group(1))}
    if "99.9" not in out:
        raise ValueError("eCFR's Part 99 no longer reads the way Piquet expects")
    return {"date": day, "sections": out}


def adiz_cycle(force=False):
    """The ADIZ zones from the FAA, with the official feeds: its layer's edit date checked once a day, the zones read
    again only when it changed (or force)."""
    cur = kv_get("adiz") or {}
    path = os.path.join(DATA, "adiz.json")
    if not force and time.time() - cur.get("at", 0) < 20 * 3600:
        return cur
    try:
        _, raw, _ = fetch_bytes(ADIZ_LAYER + "?f=json", limit=300_000)
        info = json.loads(raw.decode("utf-8", "replace")) or {}
        edited = ((info.get("editingInfo") or {}).get("dataLastEditDate") or 0) / 1000
        if force or edited != cur.get("edited") or not os.path.exists(path):
            _, raw, _ = fetch_bytes(ADIZ_LAYER + "/query?where=TYPE_CODE%3D%27ADIZ%27&outFields=OBJECTID,NAME,SECTOR,COUNTRY,UPPER_VAL,UPPER_UOM,UPPER_CODE,"
                                    "LOWER_VAL,LOWER_UOM,LOWER_CODE,WKHR_CODE,WKHR_RMK&returnGeometry=true"
                                    "&outSR=4326&maxAllowableOffset=0.01&geometryPrecision=3&f=json", limit=5_000_000, timeout=90)
            d = json.loads(raw.decode("utf-8", "replace")) or {}
            if d.get("error"):
                raise ValueError(str((d["error"] or {}).get("message") or d["error"])[:160])
            zones = adiz_zones(d.get("features") or [])
            if not zones:
                raise ValueError("the FAA's Airspace Boundary data no longer lists ADIZ zones the way Piquet reads them")
            for z in zones:
                z["covers"] = adiz_covers(z)
            try:
                law = ecfr_part99()
            except (PullStopped, DataCapReached):
                raise
            except Exception as e:
                log(f"ADIZ: eCFR: {e}")
                law = (adiz_data() or {}).get("law") or {}
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"edited": edited, "read": time.time(), "zones": zones, "law": law}, f, separators=(",", ":"))
        cur = {"at": time.time(), "edited": edited, "error": ""}
    except (PullStopped, DataCapReached):
        raise
    except Exception as e:
        cur = dict(cur, at=time.time(), error=str(e)[:200])
        log(f"ADIZ: {e}")
    kv_set("adiz", cur)
    try:
        adiz_wb_check()
    except (PullStopped, DataCapReached):
        raise
    except Exception as e:
        log(f"ADIZ: archive check: {e}")
    return cur


def adiz_data():
    try:
        with open(os.path.join(DATA, "adiz.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_ADIZW = {"at": None, "data": {}}


def adiz_world():
    """adiz-world.json, the zones copied by hand from each country's own publication, read again when it changes, each
    zone's coverage worked out once: {copied, zones, not_found}."""
    path = fact_path("adiz-world.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _ADIZW["at"]:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            for z in d.get("zones") or []:
                z["rings"] = [[tuple(p) for p in r] for r in z.get("rings") or []]
                z.update(world=True, us=False)
                z["covers"] = adiz_covers(z)
            _ADIZW.update(at=mt, data=d)
    except (OSError, ValueError):
        _ADIZW.update(at=None, data={})
    return _ADIZW["data"]


def adiz_all():
    """Every ADIZ zone Piquet holds: the FAA's (U.S. zones, and Canada's, Cuba's and the Philippines' as it charts them)
    and those copied from each country's own publication. A country's own copy replaces the FAA's chart of it."""
    d, w = adiz_data() or {}, adiz_world()
    own = {z["claimant"] for z in w.get("zones") or []}
    return [z for z in d.get("zones") or [] if z["claimant"].replace("the ", "") not in own] + list(w.get("zones") or [])


WB_AVAIL = "https://archive.org/wayback/available?url="


def adiz_defence(name):
    """Who watches a zone, from adiz-world.json's defence entries (NORAD's region pages, read from archived copies),
    with the copy's date and how far it lies before today, and a newer copy when the monthly check found one."""
    e = next((x for x in adiz_world().get("defence") or [] if name in x.get("zones") or []), None)
    if not e:
        return None
    ts = datetime.strptime(e["archived"][:8], "%Y%m%d").replace(tzinfo=timezone.utc)
    days = max(0, int((time.time() - ts.timestamp()) // 86400))
    newer = ((kv_get("adiz_wb") or {}).get("pages") or {}).get(e["page"]) or ""
    out = dict(e, archived_date=ts.strftime("%-d %b %Y"), offset_days=days,
               offset=f"Archived copy of {ts.strftime('%-d %b %Y')}, {days} day{'s' if days != 1 else ''} before today; the live page refuses automated reads")
    if newer[:8] > e["archived"][:8]:
        n_ = datetime.strptime(newer[:8], "%Y%m%d")
        out["newer"] = f"A newer archived copy exists, of {n_.strftime('%-d %b %Y')}; this text was read from the {ts.strftime('%-d %b %Y')} copy"
        out["newer_url"] = f"https://web.archive.org/web/{newer}/{e['page']}"
    return out


def adiz_wb_check(force=False):
    """Once a month: whether the Internet Archive holds a newer copy of each region page Piquet quotes (a few hundred
    bytes each). The quoted text is not changed: the pop-out says a newer copy exists, with its date."""
    cur = kv_get("adiz_wb") or {}
    if not force and time.time() - cur.get("at", 0) < 30 * 86400:
        return cur
    pages = dict(cur.get("pages") or {})
    for e in adiz_world().get("defence") or []:
        try:
            _, raw, _ = fetch_bytes(WB_AVAIL + quote(e["page"].split("://", 1)[-1], safe="/"), limit=100_000)
            snap = ((json.loads(raw.decode("utf-8", "replace")) or {}).get("archived_snapshots") or {}).get("closest") or {}
            if snap.get("available") and snap.get("timestamp"):
                pages[e["page"]] = snap["timestamp"]
        except (PullStopped, DataCapReached):
            raise
        except Exception as ex:
            log(f"ADIZ: archive check: {ex}")
    cur = {"at": time.time(), "pages": pages}
    kv_set("adiz_wb", cur)
    return cur


def adiz_touch(z, box):
    """Whether a zone reaches a map box: one of its points in the box, or the box's middle or a corner in the zone."""
    lon0, lat0, lon1, lat1 = box
    if any(lon0 <= p[0] <= lon1 and lat0 <= p[1] <= lat1 for r in z["rings"] for p in r):
        return True
    return any(point_in_zone(la, lo, z["rings"]) for lo, la in ((lon0, lat0), (lon1, lat0), (lon0, lat1), (lon1, lat1), ((lon0 + lon1) / 2, (lat0 + lat1) / 2)))


def adiz_pop(kind, key, names, title):
    """The pop-out's ADIZ page: the zones of a country (those it declared, and those its places lie in), or those
    reaching a theater's or command's map, or an event's countries; each with what it covers, its altitudes and hours,
    what the rule asks of aircraft in it, its law and its sources."""
    from piquet.briefs import scope_target  # imported when called: defined later
    d = adiz_data() or {}
    zones, law = adiz_all(), (d.get("law") or {}).get("sections") or {}
    if not zones or not plugins().get("adiz", True):
        return []
    if kind == "theater" or kind == "command":
        try:
            k, sid, _, th, _, _ = scope_target(("w:" if kind == "theater" else "c:") + key)
            com = next((c for c in commands_all() if c["id"] == sid), None) if k == "c" else None
            box = theater_box(k, sid, th, com)
        except LookupError:
            return []
        pick = [z for z in zones if adiz_touch(z, box)]
    else:
        names = set(names) | ({"United States"} if any(str(n).startswith("United States") for n in names) else set())

        def mine(z):
            claim = z["claimant"].replace("the ", "")
            return claim in names or any(c in names for c in (z.get("covers") or {}).get("countries") or []) or \
                any(c in names for c in z.get("countries") or []) or \
                (z["us"] and "United States" in names)
        pick = [z for z in zones if mine(z)]
    asof = datetime.fromtimestamp(d.get("edited") or d.get("read") or time.time(), TZ).strftime("%-d %b %Y")
    out = []
    for z in pick:
        if z.get("world"):
            out.append({"name": z["name"], "claimant": z["claimant"], "us": False, "own": True, "covers": z.get("covers") or {}, "alt": z.get("alt") or "Not stated",
                        "hours": z.get("hours") or "", "law": z.get("law") or "", "law_url": z.get("law_url") or "", "boundary": z.get("boundary") or "",
                        "boundary_title": "", "rules": z.get("rules") or [], "governs": "", "defence": z.get("authority") or "Not published in Piquet's sources",
                        "approx": z.get("approx") or [], "sources": z.get("sources") or []})
            continue
        lo, hi = (z.get("alt") or ["", ""])
        if lo or hi:
            alt = f"From {lo or 'not given'} to {hi or 'not given'}, as the FAA's data gives them"
        elif z["us"]:
            alt = "The airspace above the area, from the surface up (14 CFR 99.41); the rule and the FAA's data give no upper limit"
        else:
            alt = "Not given in the FAA's data"
        sec = law.get(z.get("section") or "")
        rules = [{"text": t, "refs": [{"sec": x, "url": ADIZ_SEC_URL.format(x)} for x in refs]} for t, refs in ADIZ_RULES] if z["us"] else []
        out.append({"name": z["name"], "claimant": z["claimant"], "us": z["us"], "covers": z.get("covers") or {}, "alt": alt,
                    "hours": z.get("hours") or "", "law": z.get("law") or "", "law_url": z.get("law_url") or "",
                    "boundary": sec["text"] if sec else "", "boundary_title": sec["title"] if sec else "",
                    "rules": rules, "governs": "" if z["us"] else f"As the FAA charts it. {z['claimant'][:1].upper() + z['claimant'][1:]}'s own aeronautical publication governs; Piquet does not hold it yet.",
                    "defence": "Not published in Piquet's sources", "defence_info": adiz_defence(z["name"]),
                    "sources": [{"name": f"FAA, Airspace Boundary (open data), data of {asof}", "url": ADIZ_PAGE}]
                    + ([{"name": f"eCFR, 14 CFR Part 99, version of {(d.get('law') or {}).get('date', '')}", "url": ADIZ_CFR}] if z["us"] and law else [])})
    return out


def adiz_layer(box, proj):
    """The ADIZ zones layer of a theater's or command's map: each zone reaching the map as a lightly shaded outline
    with a dashed edge (its inner boundary a hole), and a mark on its edge that opens its card: who declared it, the
    law, the FAA's data and its date. ("", [], "") when no zone reaches the map."""
    d, zones = adiz_data() or {}, adiz_all()
    if not zones:
        return "", [], ""
    lon0, lat0, lon1, lat1 = box
    cx, cy = (lon0 + lon1) / 2, (lat0 + lat1) / 2
    asof = datetime.fromtimestamp(d.get("edited") or d.get("read") or time.time(), TZ).strftime("%-d %b %Y")
    marks = []
    for z in zones:
        pts = [p for r in z["rings"] for p in r]
        if not pts or max(p[0] for p in pts) < lon0 or min(p[0] for p in pts) > lon1 or max(p[1] for p in pts) < lat0 or min(p[1] for p in pts) > lat1:
            continue
        dd = " ".join("M" + " ".join(f"{x:.1f},{y:.1f}" for x, y in (proj(la, lo) for lo, la in r)) + "Z" for r in z["rings"])
        # The mark sits on the zone's edge, at its point nearest the middle of the map that is on the map.
        on = [p for p in z["rings"][0] if lon0 <= p[0] <= lon1 and lat0 <= p[1] <= lat1] or z["rings"][0]
        lo, la = min(on, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        x, y = proj(la, lo)
        claimant = z.get("claimant") or ("United States" if z.get("us") else "")
        if z.get("world"):
            j = mark_data(k="ADIZ", h=z["name"], p=f"Declared by {z['claimant']}; from its own publication", x=z.get("alt") or "",
                          s=z["law"], u=z["law_url"], adz=claimant)
        else:
            who = "Declared by the United States; the FAA's data" if z["us"] else f"Declared by {z['claimant']}; as the FAA charts it (the country's own publication governs)"
            j = mark_data(k="ADIZ", h=z["name"], p=who, x=" · ".join(v for v in (adiz_alt_words(z.get("alt")), z["law"] or "") if v), d=f"FAA data of {asof}",
                          s="FAA, Airspace Boundary (open data)", u=z["law_url"] or ADIZ_PAGE, adz=claimant)
        # The outline carries the zone's card too (data-zj): a tap inside the zone at sea opens it, a country's card names it.
        marks.append(f'<path class="adiz" d="{dd}" fill="{ADIZ_COLOR}" fill-opacity=".06" fill-rule="evenodd" stroke="{ADIZ_COLOR}" '
                     f'stroke-width="2.4" stroke-linejoin="round" pointer-events="none"{j.replace(" data-j=", " data-zj=", 1)}/>')
        marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{ADIZ_COLOR}" stroke="#fff" stroke-width="1.4" data-mk="adiz"{j}>'
                     f'<title>{html.escape(z["name"])}</title></circle>')
        # Its name written beside the mark, so the outline reads as an ADIZ at a glance.
        marks.append(f'<text class="adizlab" x="{x + 8:.1f}" y="{y + 4:.1f}" style="font:700 12px system-ui,sans-serif;fill:{ADIZ_COLOR};'
                     f'paint-order:stroke;stroke:#fff;stroke-width:3px;letter-spacing:.04em">{html.escape(z["name"].upper())}</text>')
    if not marks:
        return "", [], ""
    w = adiz_world()
    return map_layer("adiz", marks), [map_swatch(ADIZ_COLOR, "ADIZ (Air Defense Identification Zone), outlined", key="adiz", shape="area")], \
        f"ADIZ zones: FAA data of {asof}" + (f"; others from each country's own publication, copied {w['copied']}" if w.get("copied") else "")


# ---- Fires (NASA FIRMS): satellite heat detections on the theaters' maps, with a free map key
# NASA's Fire Information for Resource Management System gives each heat spot a satellite saw: VIIRS on NOAA-20 by
# default, about 375 m across. One request a theater every FIRMS_EVERY seconds for the last two days (FIRMS allows 5,000
# a key every ten minutes), low-confidence spots left out, at most FIRMS_PER_DAY a theater a day (the strongest), kept
# FIRMS_KEEP days. A heat spot is not a confirmed strike: fields, forests, gas flares and industry burn too.
FIRMS_API = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{}/{}/{}/{}"
FIRMS_STATUS = "https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY="
FIRMS_PAGE = "https://firms.modaps.eosdis.nasa.gov/"
FIRMS_EVERY = 12 * 3600
FIRMS_GAP = 1.0          # seconds between theaters' requests
FIRMS_KEEP = 7
FIRMS_PER_DAY = 600
FIRMS_SHOW_DAYS = 3
FIRMS_SHOW_MAX = 400
FIRMS_MB = 0.25          # one theater's two days, before any is measured
FIRMS_COLOR = "#E8590C"


def firms_src():
    return CFG.get("firms", {}).get("source", "VIIRS_NOAA20_NRT")


def firms_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS firms(id TEXT PRIMARY KEY, tid TEXT, lat REAL, lon REAL, ts REAL, frp REAL, conf TEXT, sat TEXT, dn TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS firms_tid_ts ON firms(tid, ts)")
    return c


def firms_rows(text, tid):
    """FIRMS's CSV as rows to keep: low-confidence spots left out (VIIRS 'l', MODIS under 30), the strongest
    FIRMS_PER_DAY a day."""
    t = (text or "").lstrip("\ufeff")
    if not t.strip():
        return []
    if not t.lower().startswith("latitude"):
        raise ValueError(t.strip()[:160] or "FIRMS gave no table")
    by_day = {}
    for r in csv.DictReader(io.StringIO(t)):
        try:
            lat, lon, frp = float(r["latitude"]), float(r["longitude"]), float(r.get("frp") or 0)
            hhmm = str(r.get("acq_time") or "0").zfill(4)
            ts = datetime.strptime(f"{r['acq_date']} {hhmm}", "%Y-%m-%d %H%M").replace(tzinfo=timezone.utc).timestamp()
        except (KeyError, ValueError):
            continue
        conf = str(r.get("confidence") or "").strip().lower()
        if conf in ("l", "low") or (conf.isdigit() and int(conf) < 30):
            continue
        sat = f"{r.get('instrument') or ''} {r.get('satellite') or ''}".strip()
        key = hashlib.sha1(f"{tid}|{lat:.4f}|{lon:.4f}|{r['acq_date']}|{hhmm}|{sat}".encode()).hexdigest()[:16]
        by_day.setdefault(r["acq_date"], []).append((key, tid, lat, lon, ts, frp, conf, sat, str(r.get("daynight") or "")))
    return [x for day in by_day.values() for x in sorted(day, key=lambda x: -x[5])[:FIRMS_PER_DAY]]


def firms_cycle(force=False):
    """With a map key, each theater's heat spots of the last two days, every FIRMS_EVERY; nothing goes out without one."""
    from piquet.profiles import free_key  # imported when called: defined later
    k = free_key("firms")
    if not k or not plugins().get("firms", True):
        return 0
    cur = kv_get("firms") or {}
    if not force and time.time() - cur.get("at", 0) < FIRMS_EVERY:
        return cur.get("n", 0)
    c, n, sizes, errs = firms_db(), 0, dict(cur.get("sizes") or {}), {}
    for t in load_theaters():
        box = theater_box("w", t["id"], [t])
        area = ",".join(f"{max(-180, min(180, v)):.2f}" if i % 2 == 0 else f"{max(-90, min(90, v)):.2f}" for i, v in enumerate(box))
        try:
            _, raw, _ = fetch_bytes(FIRMS_API.format(quote(k["key"]), firms_src(), area, 2), limit=20_000_000, timeout=90)
            sizes[t["id"]] = len(raw)
            rows = firms_rows(raw.decode("utf-8", "replace"), t["id"])
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            errs[t["id"]] = str(e)[:160]
            if "invalid" in str(e).lower() and "key" in str(e).lower():
                break
            continue
        with c:
            c.executemany("INSERT OR REPLACE INTO firms VALUES(?,?,?,?,?,?,?,?,?)", rows)
        n += len(rows)
        time.sleep(FIRMS_GAP)
    with c:
        c.execute("DELETE FROM firms WHERE ts < ?", (time.time() - FIRMS_KEEP * 86400,))
    cur = {"at": time.time(), "n": n, "sizes": sizes, "src": firms_src(), "error": "; ".join(f"{k_}: {v}" for k_, v in list(errs.items())[:3])}
    kv_set("firms", cur)
    if errs:
        log(f"FIRMS: {cur['error']}")
    return n


def firms_mb():
    """Megabytes one FIRMS round takes: each theater's last measured size, or FIRMS_MB."""
    sizes = (kv_get("firms") or {}).get("sizes") or {}
    return round(sum((sizes.get(t["id"]) or FIRMS_MB * 1e6) / 1e6 for t in load_theaters()) * FRAMING, 2)


def firms_count(tids, days=FIRMS_SHOW_DAYS):
    if not tids:
        return 0
    q = ",".join("?" * len(tids))
    return firms_db().execute(f"SELECT COUNT(*) FROM firms WHERE tid IN ({q}) AND ts >= ?", (*tids, time.time() - days * 86400)).fetchone()[0]


def firms_layer(tids, box, proj, days=FIRMS_SHOW_DAYS):
    """The Fires layer of a theater's or command's map: its theaters' heat spots of the last few days inside the map,
    the strongest FIRMS_SHOW_MAX, each sized by its fire radiative power and opening a card. ("", [], "") if none."""
    from piquet.profiles import free_key  # imported when called: defined later
    if not tids or not free_key("firms"):
        return "", [], ""
    lon0, lat0, lon1, lat1 = box
    q = ",".join("?" * len(tids))
    c = firms_db()
    rows = c.execute(f"SELECT DISTINCT lat, lon, ts, frp, conf, sat, dn FROM firms WHERE tid IN ({q}) AND ts >= ? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? "
                     f"ORDER BY frp DESC", (*tids, time.time() - days * 86400, lon0, lon1, lat0, lat1)).fetchall()
    if not rows:
        return "", [], ""
    marks, now = [], time.time()
    for lat, lon, ts, frp, conf, sat, dn in rows[:FIRMS_SHOW_MAX]:
        x, y = proj(lat, lon)
        r = 1.8 + min(5.0, math.log10(1 + max(0.0, frp)) * 2)
        age = (now - ts) / 86400
        when = datetime.fromtimestamp(ts, timezone.utc).strftime("%-d %b %Y, %H:%M UTC")
        j = mark_data(k="Heat spot (NASA FIRMS)", h=f"{frp:.0f} MW fire radiative power" if frp else "Heat spot", d=when,
                      p=f"{lat:.3f}, {lon:.3f}", x=f"{sat}, {'day' if dn == 'D' else 'night' if dn == 'N' else ''} pass, confidence {conf or 'not given'}. "
                      "A satellite heat detection, not a confirmed strike: fields, forests, gas flares and industry burn too.",
                      s="NASA FIRMS", u=f"https://firms.modaps.eosdis.nasa.gov/map/#d:{datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d')};@{lon:.3f},{lat:.3f},11z")
        marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{FIRMS_COLOR}" fill-opacity="{.85 if age < 1 else .6 if age < 2 else .4}" '
                     f'stroke="#7A2E00" stroke-width=".5" data-mk="fires"{j}/>')
    shown = min(len(rows), FIRMS_SHOW_MAX)
    label = f"Heat spots, last {days} days (NASA FIRMS)" + (f": the strongest {shown} of {len(rows)}" if len(rows) > shown else "")
    newest = datetime.fromtimestamp(max(r_[2] for r_ in rows), timezone.utc).strftime("%-d %b %H:%M UTC")
    return map_layer("fires", marks), [map_swatch(FIRMS_COLOR, label, n=len(rows), key="fires")], f"Fires: NASA FIRMS ({firms_src()}), newest {newest}"


ISW_TITLE = {"advance": "Assessed Russian advance", "control": "Assessed Russian control", "pre2022": "Occupied before February 2022"}
ISW_MAP_PAGE = "https://www.arcgis.com/home/item.html?id=" + ISW_ITEM.rsplit("/", 1)[-1]
ISW_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")


def isw_assessment_url(pub):
    """ISW's daily Russian Offensive Campaign Assessment for a date (YYYY-MM-DD), by its address pattern; "" when the date is not one."""
    try:
        y, m, d = (int(x) for x in str(pub)[:10].split("-"))
        return f"https://www.understandingwar.org/backgrounder/russian-offensive-campaign-assessment-{ISW_MONTHS[m - 1]}-{d}-{y}"
    except (ValueError, IndexError):
        return ""


def isw_card(key, pub):
    """What a tap on an ISW area shows, as the data-isw attribute: t what the area is, l ISW's own label for it, pub its date,
    gain/loss the latest change Piquet kept (km2) with the copy before, a the assessment's address, m ISW's map."""
    c = {"key": key, "t": ISW_TITLE.get(key, key), "l": ISW_STYLE[key][2], "pub": pub, "a": isw_assessment_url(pub), "m": ISW_MAP_PAGE}
    try:
        from piquet.signals import terr_db
        r = terr_db().execute("SELECT gain, loss, prev FROM terr WHERE pub=?", (pub,)).fetchone()
        if r and r[0] is not None:
            c.update(gain=r[0], loss=r[1], prev=r[2])
    except Exception:
        pass
    return c


def isw_overlay(box, used):
    """ISW's polygons as SVG paths drawn under the marks, for a map reaching Ukraine."""
    d = isw_data()
    if not d or not (box[0] < ISW_BOX[2] and box[2] > ISW_BOX[0] and box[1] < ISW_BOX[3] and box[3] > ISW_BOX[1]):
        return None

    def draw(xy):
        out = []
        for key in ("control", "pre2022", "advance"):
            col, op, _ = ISW_STYLE[key]
            ps = []
            for flat in d["layers"].get(key) or []:
                pts, last = [], None
                for i in range(0, len(flat), 2):
                    x, y = xy(flat[i + 1], flat[i])
                    pt = (round(x, 1), round(y, 1))
                    if pt != last:
                        pts.append(f"{pt[0]},{pt[1]}")
                        last = pt
                if len(pts) >= 3:
                    ps.append("M" + " ".join(pts) + "Z")
            if ps:
                used.append(key)
                card = html.escape(json.dumps(isw_card(key, d.get("pub_date") or ""), ensure_ascii=False), quote=True)
                out.append(f'<path d="{"".join(ps)}" fill="{col}" fill-opacity="{op}" stroke="{col}" stroke-width=".5" fill-rule="evenodd" data-isw="{card}" class="isw"/>')
        return "".join(out)
    return draw, d.get("pub_date") or ""


# ---- time on the maps
# Every map carries the hour lines (the meridians where the nominal hours meet, every 15 degrees from 7.5), each
# labelled with its hour's offset from UTC and, on the page, the time and date there now; the International Date Line,
# as an approximate line; and a clock for each country on it, by the country's own time zone from the system's time
# zone table (zone1970.tab), so a report can be read against the time where it happened.
IDL = [(180, 90), (180, 75), (-169, 68), (-169, 65.5), (-172, 62), (167.5, 51.5), (180, 47.5), (180, 5), (-150, 5), (-150, -11),
       (-171.2, -11), (-171.2, -15.5), (-172.5, -16), (-172.5, -45), (180, -51.2), (180, -90)]
_TZTAB = {"rows": None}


def tz_table():
    """[(country code, lat, lon, zone)] from the system's time zone table, or [] where there is none."""
    if _TZTAB["rows"] is not None:
        return _TZTAB["rows"]
    rows = []
    try:
        import zoneinfo
        for base in list(zoneinfo.TZPATH) + ["/usr/share/zoneinfo"]:
            p = os.path.join(base, "zone1970.tab")
            if not os.path.exists(p):
                continue
            with open(p, encoding="utf-8") as f:
                for ln in f:
                    if ln.startswith("#") or not ln.strip():
                        continue
                    parts = ln.rstrip("\n").split("\t")
                    if len(parts) < 3:
                        continue
                    m = re.match(r"([+-])(\d{2})(\d{2})(\d{2})?([+-])(\d{3})(\d{2})(\d{2})?", parts[1])
                    if not m:
                        continue
                    lat = (int(m.group(2)) + int(m.group(3)) / 60) * (1 if m.group(1) == "+" else -1)
                    lon = (int(m.group(6)) + int(m.group(7)) / 60) * (1 if m.group(5) == "+" else -1)
                    for cc in parts[0].split(","):
                        rows.append((cc.upper(), lat, lon, parts[2]))
            break
    except Exception as e:
        log(f"time zones: {e}")
    _TZTAB["rows"] = rows
    return rows


def map_clocks(countries, box, n=6):
    """A clock for each country on a map: its time zone (the one nearest the map's middle, for a country with several),
    one per zone, up to n."""
    rows = tz_table()
    if not rows:
        return []
    by = {v.upper(): k for k, v in FLAG_CC.items()}
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    out, seen = [], set()
    for c in countries:
        cc = FLAG_CC.get(c, "").upper()
        zs = [r for r in rows if r[0] == cc]
        if not zs:
            continue
        z = min(zs, key=lambda r: (r[1] - cy) ** 2 + ((r[2] - cx) * math.cos(math.radians(cy))) ** 2)
        if z[3] in seen:
            continue
        seen.add(z[3])
        out.append({"name": by.get(cc, c) if cc else c, "tz": z[3]})
        if len(out) >= n:
            break
    return out


def time_layer(box, proj):
    """The hour lines and the International Date Line inside a map, as a layer. Each hour line's label carries its
    offset, so the page writes the time and date there now."""
    lon0, lat0, lon1, lat1 = box
    x0, y0 = proj(lat1, lon0)
    marks = []
    for k in range(-12, 13):
        lon = -172.5 + 15 * (k + 12)
        if not lon0 < lon < lon1:
            continue
        x, _ = proj(lat1, lon)
        _, yb = proj(lat0, lon)
        marks.append(f'<line x1="{x:.1f}" y1="{y0:.1f}" x2="{x:.1f}" y2="{yb:.1f}" stroke="#5DADE2" stroke-width=".6" stroke-dasharray="2 4" opacity=".7" data-mk="time"/>')
        # The hour to the east of the line.
        off = k + 1 if k < 12 else None
        if off is not None and off <= 12:
            t_ = datetime.now(timezone.utc) + timedelta(hours=off)
            marks.append(f'<text x="{x + 3:.1f}" y="{y0 + 11:.1f}" font-size="9" fill="#2E86C1" data-mk="time" data-utcoff="{off * 60}" class="tzl">UTC{off:+d} {t_:%H%M} {t_:%d}{t_.strftime("%b").upper()}{t_:%y}</text>')
    pts, cur = [], []
    for lo, la in IDL:
        if lon0 - 20 <= lo <= lon1 + 20 and lat0 - 20 <= la <= lat1 + 20:
            cur.append(proj(la, lo))
        elif cur:
            pts.append(cur)
            cur = []
    if cur:
        pts.append(cur)
    for seg in pts:
        if len(seg) > 1:
            marks.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in seg)}" fill="none" stroke="#E74C3C" stroke-width="1.1" stroke-dasharray="6 3" data-mk="time"/>')
            mx, my = seg[len(seg) // 2]
            marks.append(f'<text x="{mx + 4:.1f}" y="{my:.1f}" font-size="9" fill="#E74C3C" data-mk="time">International Date Line (approximate)</text>')
    return map_layer("time", marks)


# ---- the maps
def map_proj(box, w):
    lon0, lat0, lon1, lat1 = box
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    sx = w / ((lon1 - lon0) * kx)
    return lambda lat, lon: ((lon - lon0) * kx * sx, (lat1 - lat) * sx)


def map_swatch(col, label, n=None, shape="dot", key=""):
    """One legend entry. key: the marks it stands for carry it in data-mk, so a tap on the entry on screen hides or
    shows them (maps.js)."""
    return {"color": col, "label": label, "n": n, "shape": shape, "key": key}


def legend_html(items, sources, asof):
    """A map's legend, sources and dates as one block of HTML, the same on the page and in a PDF."""
    e_ = html.escape
    sh = {"dot": "", "sq": " sq", "dm": " dm", "ring": " ring", "area": " sq", "tf": " tf", "tfe": " tf tfe"}
    tap = lambda x: f' data-mk="{e_(x["key"], quote=True)}" role=button tabindex=0' if x.get("key") else ""
    keys = " ".join(f"<span class=tmk{tap(x)}>" + (forces_swatch(x["color"], x["shape"] == "tfe") if x["shape"] in ("tf", "tfe") else
                    f"<i class='dpk{sh.get(x['shape'], '')}' style='background:{x['color']}"
                    + (";background:none;border:1.5px solid " + x["color"] if x["shape"] == "ring" else "")
                    + (";opacity:.6" if x["shape"] == "area" else "") + "'></i>") + f"{e_(x['label'])}"
                    + (f" <b>{x['n']:,}</b>" if isinstance(x.get("n"), int) else "") + "</span>" for x in items)
    return (f"<div class=tml><p class=dpg>{keys}</p>" + (f"<p class=tms>Sources: {e_('; '.join(sources))}.</p>" if sources else "")
            + (f"<p class=tms>{e_(asof)}</p>" if asof else "") + "</div>")


def map_day(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d %b %Y") if ts else ""


def map_layer(name, marks):
    """Marks as one layer of a map: a group the Layers panel shows or hides, between markers theater_map_all reads."""
    return f'<!--L:{name}--><g data-layer="{name}">{"".join(marks)}</g><!--/L:{name}-->' if marks else ""


# Map plugins, each optional: on by default, off means it is not drawn, offered or read (Settings, Plugins).
PLUGINS = [("blast", "Blast rings", "DHS/DOJ stand-off card and FEMA nuclear zones"),
           ("maplayers", "Map layers (ArcGIS, KML/KMZ)", "Added under Sources"),
           ("front", "Front lines (ISW)", "ISW and AEI's Critical Threats Project"),
           ("ucdp", "UCDP events", "Uppsala Conflict Data Program"),
           ("cip", "S2 CIP on theater maps", "S2 Underground"),
           ("adiz", "ADIZ zones", "The FAA's airspace boundaries and each country's own publication"),
           ("firms", "Fires (NASA FIRMS)", "NASA's satellite heat detections, with a free map key"),
           ("pla", "PLA activity (Taiwan, Japan)", "Taiwan's Ministry of National Defense and Japan's Joint Staff"),
           ("ioda", "Internet outages (IODA)", "Georgia Tech's Internet Outage Detection and Analysis"),
           ("actors", "Key actors from Wikidata", "The participants Wikidata records for each theater's conflict"),
           ("adv", "U.S. travel advisories", "The State Department's travel advisories and staff departures"),
           ("tfr", "Flight restrictions and airspace (FAA)", "TFRs, airport ground stops, closures and delays, national ground stops"),
           ("hum", "Displacement and food crisis", "UNHCR's refugee statistics and IPC's food crisis phases"),
           ("unsc", "UN Security Council", "Meetings, resolutions, vetoes and votes, from the UN's Dag Hammarskjöld Library"),
           ("time", "Hour lines and date line", "The time and date at each hour line and the International Date Line, on every map")]


def plugins():
    """Which map plugins are on: {id: bool}, every one on unless turned off."""
    have = kv_get("plugins", {}) or {}
    return {k: bool(have.get(k, True)) for k, _, _ in PLUGINS}


def plugins_set(ch):
    have = plugins()
    for k, v in (ch or {}).items():
        if k in have:
            have[k] = bool(v)
    kv_set("plugins", have)
    record("system", "plugins", "info", "Map plugins: " + ", ".join(f"{k} {'on' if v else 'off'}" for k, v in have.items()))
    return plugins_view()


def plugins_view():
    on = plugins()
    return {"plugins": [{"id": k, "label": l, "about": a, "on": on[k]} for k, l, a in PLUGINS]}


ML_MAP_MAX = 1500  # marks one ArcGIS layer draws on a theater's map; the CIP map draws them all


def map_arcgis(box, w):
    """The reader's ArcGIS layers over a theater's map, each a layer of its own in list order (later on top): points
    and shapes inside the frame in the publisher's colours, each with its details for the card a tap opens. A layer
    its publisher shows only zoomed in carries its scale (data-minscale) and meters per map unit (data-mpu), so the
    map shows it from that zoom on (maps.js)."""
    from piquet.cip import ml_list, ml_data  # imported when called: defined later
    lon0, lat0, lon1, lat1 = box
    proj = map_proj(box, w)
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    mpu = (lon1 - lon0) * kx * 111320 / w
    out = {"svg": "", "legend": [], "layers": [], "sources": []}
    for L in ml_list():
        try:
            d = ml_data(L["id"])
        except LookupError:
            continue
        lid, marks, n = "ml_" + L["id"], [], 0
        st = d.get("style") or {}
        for r in d.get("recs") or []:
            lat, lon, title, ts, notes, shape, flds = r[:7]
            col = (r[7] if len(r) > 7 else "") or L["color"]
            if not shape and not (lon0 <= lon <= lon1 and lat0 <= lat <= lat1):
                continue
            if shape and not any(lon0 <= x <= lon1 and lat0 <= y <= lat1 for kind, parts in shape for part in parts for x, y in part[::max(1, len(part) // 40)]):
                continue
            if n >= ML_MAP_MAX:
                break
            n += 1
            j = mark_data(k=L["title"], h=title, d=map_day(ts) if ts else "", x=notes[:300] if notes else "", s="ArcGIS: " + (L.get("group") or L["title"]))
            if shape:
                for kind, parts in shape:
                    dd = "".join("M" + " ".join(f"{proj(y, x)[0]:.1f},{proj(y, x)[1]:.1f}" for x, y in part) + ("Z" if kind == "area" else "") for part in parts if part)
                    paint = f'fill="{col}" fill-opacity=".22" stroke="{col}" stroke-width="1"' if kind == "area" else f'fill="none" stroke="{col}" stroke-width="1.6"'
                    marks.append(f'<path d="{dd}" {paint} vector-effect="non-scaling-stroke" class="mlshape"><title>{html.escape(title)}</title></path>')
                x, y = proj(lat, lon)
                marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.4" fill="{col}" stroke="#fff" stroke-width=".6" data-mk="{lid}"{j}><title>{html.escape(title)}</title></circle>')
            else:
                x, y = proj(lat, lon)
                marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="{col}" stroke="#fff" stroke-width=".7" data-mk="{lid}"{j}><title>{html.escape(title)}</title></circle>')
        if not marks:
            continue
        ms = st.get("minScale") or 0
        out["svg"] += (f'<!--L:{lid}--><g data-layer="{lid}"' + (f' data-minscale="{ms:.0f}" data-mpu="{mpu:.2f}"' if ms else "") + f'>{"".join(marks)}</g><!--/L:{lid}-->')
        out["legend"].append({"color": L["color"], "label": L["title"], "n": n, "shape": "dot", "key": lid, "layer": lid})
        out["layers"].append({"id": lid, "label": L["title"], "on": bool(L.get("on")), "ml": L["id"], "far": bool(ms)})
        out["sources"].append(f"ArcGIS: {L['title']}" + (f" ({L['group']})" if L.get("group") else ""))
    return out


# States and provinces in soft colours, neighbours never the same, so each reads apart: the first divisions Piquet keeps
# outlines for (the United States, Canada, Brazil, Russia, China, India, Indonesia, Australia, South Africa).
ADM1_COLORS = ["#F2B544", "#6CC56B", "#D9826A", "#E07BB8", "#D6CC3F", "#A08CE8"]
_ADM1 = {}


def adm1_colours():
    """{state: colour}, each state a colour none of its neighbours has (neighbours: outlines whose frames touch)."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    if "c" in _ADM1:
        return _ADM1["c"]
    L = geo_shapes("states")
    sc = L["scale"]
    boxes = []
    for name, cty, rings in L["features"]:
        xs = [v for r in rings for v in r[0::2]]
        ys = [v for r in rings for v in r[1::2]]
        if xs:
            boxes.append((f"{cty}|{name}", min(xs) / sc, min(ys) / sc, max(xs) / sc, max(ys) / sc))
    out = {}
    for k, x0, y0, x1, y1 in sorted(boxes, key=lambda b: -((b[3] - b[1]) * (b[4] - b[2]))):
        near = {out[o[0]] for o in boxes if o[0] in out and o[1] <= x1 + .05 and x0 <= o[3] + .05 and o[2] <= y1 + .05 and y0 <= o[4] + .05}
        out[k] = next((c for c in ADM1_COLORS if c not in near), ADM1_COLORS[len(out) % len(ADM1_COLORS)])
    _ADM1["c"] = out
    return out


def admin1_layer(box, proj):
    """The map's states and provinces, each filled in its colour, under the marks, letting taps through to the country."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    try:
        L, col = geo_shapes("states"), adm1_colours()
    except Exception as e:
        log(f"map: state colours left out ({e})")
        return ""
    sc, (lon0, lat0, lon1, lat1), out = L["scale"], box, []
    for name, cty, rings in L["features"]:
        parts = []
        for r in rings:
            xs, ys = r[0::2], r[1::2]
            if max(xs) / sc < lon0 or min(xs) / sc > lon1 or max(ys) / sc < lat0 or min(ys) / sc > lat1:
                continue
            pts = list(dict.fromkeys(f"{round(x)},{round(y)}" for x, y in (proj(r[i + 1] / sc, r[i] / sc) for i in range(0, len(r), 2))))
            if len(pts) >= 3:
                parts.append("M" + " ".join(pts) + "Z")
        if parts:
            out.append(f'<path class="adm1" d="{"".join(parts)}" fill="{col.get(f"{cty}|{name}", ADM1_COLORS[0])}" fill-opacity=".32" stroke="#2B3440" stroke-width=".8" stroke-opacity=".5" vector-effect="non-scaling-stroke" pointer-events="none"><title>{html.escape(name)}</title></path>')
    return f'<g data-layer="admin1">{"".join(out)}</g>' if out else ""


MAP_LIVE_EVERY = 120        # seconds between a live map's checks
MAP_LIVE_AIR = 30 * 60      # an aircraft unheard this long leaves a live map


def map_live(src, since):
    """What a map's ground has gained since it was drawn, for its live marks (maps.js): the incidents placed since then,
    the Flash and Immediate events first seen since then (at their country, when no incident placed them), and the
    military aircraft heard in the last MAP_LIVE_AIR seconds, each with its card and symbol. Reads what Piquet holds;
    downloads nothing."""
    from piquet.briefs import scope_target  # imported when called: defined later
    k, sid, name, th, coms, places = scope_target(src)
    com = next((c for c in commands_all() if c["id"] == sid), None) if k == "c" else None
    box = theater_box(k, sid, th, com)
    now = time.time()
    since = max(now - 6 * 3600, float(since or now - MAP_LIVE_EVERY))
    tids = scope_tids(src)
    inc = []
    for e in incidents_for(tids, since, now):
        if not in_box((e["lat"], e["lon"]), box):
            continue
        sc, sl = INC_SYM.get(e["kind"], INC_SYM["other"])
        inc.append({"id": e["id"], "lat": e["lat"], "lon": e["lon"], "kind": e["kind"], "ts": e["ts"], "color": INCIDENT_COLORS.get(e["kind"], "#7F8C8D"),
                    "sym": sc, "symlab": sl, "j": {"k": INCIDENT_LABELS.get(e["kind"], e["kind"]), "h": e["headline"], "d": map_day(e["ts"]), "p": e["place"],
                                                   "s": e["src"] + (", via GDELT" if e["gdelt"] else ""), "u": e.get("url") or "", "ev": "" if e["gdelt"] else e["id"]}})
    placed = {x["id"] for x in inc}
    war = {t["id"]: set(t.get("ids") or []) for t in (PICTURE.get("war") or {}).get("theaters") or []}
    mine = set().union(*[war.get(t, set()) for t in tids]) if tids else set()
    evs = []
    for r in (PICTURE.get("index") or {}).values():
        if r.get("level") not in ("FLASH", "IMMEDIATE") or (r.get("first_seen") or 0) < since or r["id"] in placed:
            continue
        if k != "x" and r["id"] not in mine:
            continue
        pt = next((dep_point(c_) for c_ in (r.get("countries") or [])[:2] if dep_point(c_)), None)
        if not pt or not in_box(pt, box):
            continue
        try:
            from piquet.cip import is_sports  # imported when called: defined later
            if is_sports(r):
                continue
        except Exception:
            pass
        evs.append({"id": r["id"], "lat": pt[0], "lon": pt[1], "level": r["level"], "ts": r.get("first_seen") or now,
                    "j": {"k": f"{r['level'].title()} event", "h": r["headline"], "d": map_day(r.get("first_seen") or now), "p": ", ".join((r.get("countries") or [])[:2]),
                          "s": r.get("headline_source") or "", "u": r.get("headline_url") or "", "ev": r["id"]}})
    air = []
    try:
        from piquet.signals import air_db, AIR_ROLES, AIR_SYM, AIR_GLOBE, LIVE_TRACKS_OFF  # imported when called: defined later
        rows = [] if LIVE_TRACKS_OFF else air_db().execute("SELECT hex, MAX(ts), lat, lon, alt, gs, track, flight, reg, type, role FROM air WHERE ts >= ? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? GROUP BY hex",
                                (now - MAP_LIVE_AIR, box[0], box[2], box[1], box[3])).fetchall()
        for hx, ts, la, lo, alt, gs, trk, fl, reg, typ, role in rows:
            a = "F" if str(hx).upper().startswith(("AE", "AF", "43C")) else "U"
            air.append({"hex": hx, "lat": la, "lon": lo, "ts": ts, "track": trk or 0, "color": AIR_ROLES.get(role, AIR_ROLES["other"])[1],
                        "sym": "S" + a + AIR_SYM.get(role, "APM-----"), "symlab": SYM_WORD[a] + " " + AIR_ROLES.get(role, AIR_ROLES["other"])[0].lower(),
                        "j": {"k": f"Military aircraft (adsb.lol), {AIR_ROLES.get(role, AIR_ROLES['other'])[0].lower()}", "h": " ".join(x for x in (fl, typ, reg) if x) or hx,
                              "d": datetime.fromtimestamp(ts, timezone.utc).strftime("%-d %b %H:%M UTC"), "p": f"{la:.3f}, {lo:.3f}",
                              "x": f"{alt or 0:,} ft, {gs or 0:.0f} kt, heading {trk or 0:.0f}°", "s": "adsb.lol (ODbL)", "u": AIR_GLOBE.format(hx),
                              "air": hx, "t": int(ts)}})
    except Exception as e:
        log(f"live map: aircraft left out ({e})")
    return {"at": now, "every": MAP_LIVE_EVERY, "air_after": MAP_LIVE_AIR, "incidents": inc, "events": evs[:60], "aircraft": air}


def scope_tids(src):
    """The theaters a map's scope covers: one (w:), a command's (c:), or all (x:, the world)."""
    k_, _, sid = str(src or "").partition(":")
    return [sid] if k_ == "w" else [t_["id"] for t_ in com_theaters(sid)] if k_ == "c" else [t_["id"] for t_ in load_theaters()] if k_ == "x" else []


def world_areas(box, proj):
    """The world map's theaters and area commands (the CIP map): each theater a mark at its countries' middle with its
    name, each area command its frame dashed with its name, a tap opening its card with a way to its own page. Nothing
    of theirs is copied here; the card says what stands out and links on."""
    from piquet.signals import sig_words, _SIG  # imported when called: defined later
    live = {t["id"]: t for t in (PICTURE.get("war") or {}).get("theaters") or []}
    with _SIG["lock"]:
        sigs = {k[1]: v for k, v in _SIG["views"].items() if k[0] == "theater"}
    out, legend = [], []
    colours = {"FLASH": "#C0392B", "IMMEDIATE": "#E67E22", "PRIORITY": "#2E86C1", "ROUTINE": "#5B6576"}
    for c in commands_all():
        b = c.get("box")
        if c.get("kind") != "area" or not b or b[2] < box[0] or b[0] > box[2] or b[3] < box[1] or b[1] > box[3]:
            continue
        x0, y0 = proj(min(b[3], box[3]), max(b[0], box[0]))
        x1, y1 = proj(max(b[1], box[1]), min(b[2], box[2]))
        col = c.get("color") or "#4A5568"
        j = mark_data(k="Area command", h=c.get("name") or c["short"], x="Its forces, posture, commanders and news are on its page.", com=c["id"])
        out.append(f'<rect class="ao" x="{min(x0, x1):.1f}" y="{min(y0, y1):.1f}" width="{abs(x1 - x0):.1f}" height="{abs(y1 - y0):.1f}" fill="none" stroke="{col}" '
                   f'stroke-width="1.4" stroke-dasharray="6 4" vector-effect="non-scaling-stroke" opacity=".7"/>')
        out.append(f'<circle cx="{min(x0, x1) + 6:.1f}" cy="{min(y0, y1) + 6:.1f}" r="4" fill="{col}" stroke="#fff" stroke-width="1"{j}/>'
                   f'<text class="tn" x="{min(x0, x1) + 13:.1f}" y="{min(y0, y1) + 10:.1f}" style="font:800 13px system-ui,sans-serif;fill:{col};stroke:#fff;stroke-width:3.5px;paint-order:stroke">{html.escape(c["short"])}</text>')
    for t in load_theaters():
        pts = [p for p in (dep_point(c_) for c_ in t.get("countries") or []) if p and in_box(p, box)]
        if not pts and tuple(box) != WORLD_BOX:
            continue  # a section of the map shows only the theaters with a country in it
        if not pts:
            tb = theater_box("w", t["id"], [t])
            pts = [((tb[1] + tb[3]) / 2, (tb[0] + tb[2]) / 2)]
        lat, lon = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        x, y = proj(lat, lon)
        L = live.get(t["id"]) or {}
        lv = L.get("level") or ""
        v = sigs.get(t["id"])
        j = mark_data(k="War Room theater" + (f" · {lv.title()}" if lv else ""), h=t["name"], n=f"{L['n_events']:,} events in the picture" if L.get("n_events") else "",
                      x=sig_words(v) if v else "", p=", ".join(t.get("countries") or []), th=t["id"])
        col = colours.get(lv, "#5B6576")
        out.append(f'<rect x="{x - 5:.1f}" y="{y - 5:.1f}" width="10" height="10" rx="2" fill="{col}" stroke="#fff" stroke-width="1.5"{j}/>'
                   f'<text class="tn" x="{x + 8:.1f}" y="{y + 4:.1f}" style="font:800 13px system-ui,sans-serif;fill:#0E141B;stroke:#fff;stroke-width:3.5px;paint-order:stroke">{html.escape(t["name"])}</text>')
    legend += [map_swatch(colours["FLASH"], "Theater at Flash", shape="sq"), map_swatch(colours["IMMEDIATE"], "Theater at Immediate", shape="sq"),
               map_swatch(colours["ROUTINE"], "Theater, quieter", shape="sq"), map_swatch("#4A5568", "Area command (its frame dashed)", shape="ring")]
    return '<g data-layer="areas">' + "".join(out) + "</g>", legend


_WORLD_MAP = {}


def theater_map_all(src, lo=None, hi=None, w=1000, aspect=None):
    """The world map and the CIP map's sections, each built once for each shape asked (it takes a few seconds on a
    Pi) and kept until the news picture changes or 10 minutes pass; the rest as asked. The shape is kept to steps of
    0.2, so devices of about the same screen share one build."""
    if str(src or "").startswith("x:") and not lo and not hi:
        if aspect:
            aspect = max(.4, round(float(aspect) * 5) / 5)
        key = (src, aspect or 0, w)
        hit = _WORLD_MAP.get(key)
        if hit and time.time() - hit[0] < 600 and hit[2] == PICTURE.get("generated"):
            return hit[1]
        out = theater_map_all_build(src, lo, hi, w, aspect)
        if len(_WORLD_MAP) > 24:
            _WORLD_MAP.clear()
        _WORLD_MAP[key] = (time.time(), out, PICTURE.get("generated"))
        return out
    return theater_map_all_build(src, lo, hi, w, aspect)


def theater_map_all_build(src, lo=None, hi=None, w=1000, aspect=None):
    """A theater's or area command's one map, like ATAK's: the forces map (its country colours and front lines) with
    the incidents, UCDP's events and S2's CIP drawn over it as layers, every legend entry naming its layer. The
    Layers and Filters panels on screen choose what shows (warroom.js, maps.js)."""
    f = theater_map(src, "forces", w=w, aspect=aspect)
    if not f["svg"]:
        return f
    pl = plugins()
    i = theater_map(src, "incidents", lo, hi, w, aspect)
    # The world map is the CIP page's: it draws S2's CIP itself, with its own filters, so the layer is left out here.
    c = theater_map(src, "cip", w=w, aspect=aspect) if pl["cip"] and not str(src).startswith("x:") else {"svg": "", "legend": [], "sources": [], "asof": ""}
    segs = "".join(m for x in (i, c) for m in re.findall(r"<!--L:\w+-->.*?<!--/L:\w+-->", x["svg"] or "", re.S)
                   if (pl["ucdp"] or not m.startswith("<!--L:ucdp-->")) and not m.startswith("<!--L:time-->"))
    svg = f["svg"]
    at = svg.find("<style>.cty")
    svg = (svg[:at] + segs + svg[at:]) if at >= 0 else svg.replace("</svg>", segs + "</svg>", 1)
    isw = {v[2] for v in ISW_STYLE.values()}
    tag = lambda x, lay: dict(x, layer=lay)
    legend = [tag(x, "time" if x.get("key") == "time" else "front" if x["label"] in isw else "fills" if x["shape"] == "area" else "forces") for x in f["legend"]]
    legend += [tag(x, "ucdp" if x.get("key") == "ucdp" else "incidents") for x in i["legend"] if (pl["ucdp"] or x.get("key") != "ucdp") and x.get("key") != "time"] + [tag(x, "cip") for x in c["legend"] if x.get("key") != "time"]
    if not pl["front"]:
        legend = [x for x in legend if x["layer"] != "front"]
    ml = map_arcgis(f["box"], w) if pl["maplayers"] else {"svg": "", "legend": [], "layers": [], "sources": []}
    if not pl["front"]:  # ISW's ground drawn in the forces map's base: taken out, with its legend entries
        svg = re.sub(r'<path [^>]*class="isw"/>', "", svg)
    if ml["svg"]:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + ml["svg"] + svg[at:]) if at >= 0 else svg.replace("</svg>", ml["svg"] + "</svg>", 1)
        legend += ml["legend"]
    # Arms delivered into its countries (SIPRI), once the military balance is filled.
    try:
        from piquet.balance import bal_map_layer, bal_scope_countries  # imported when called: defined later
        k_, _, sid = str(src or "").partition(":")
        _, ctys = bal_scope_countries({"w": "theater", "c": "command"}.get(k_, ""), sid)
        arms, arms_leg = bal_map_layer(ctys, map_proj(f["box"], w), size=map_proj(f["box"], w)(f["box"][1], f["box"][2]))
    except LookupError:
        arms, arms_leg = "", []
    if arms:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + arms + svg[at:]) if at >= 0 else svg.replace("</svg>", arms + "</svg>", 1)
        legend += [dict(x, layer="arms") for x in arms_leg]
        ml["sources"] = ml["sources"] + ["Arms flows: SIPRI Arms Transfers Database"]
    cost_at = len(legend)  # the Costs entries go here in the legend; the layer itself is drawn last (below)
    # The ADIZ zones reaching it, from the FAA's data.
    adiz_asof = ""
    if pl.get("adiz", True):
        adz, adz_leg, adiz_asof = adiz_layer(f["box"], map_proj(f["box"], w))
        if adz:
            at = svg.find("<style>.cty")
            svg = (svg[:at] + adz + svg[at:]) if at >= 0 else svg.replace("</svg>", adz + "</svg>", 1)
            legend += [dict(x, layer="adiz") for x in adz_leg]
            ml["sources"] = ml["sources"] + ["ADIZ zones: FAA Aeronautical Information Services, Airspace Boundary; U.S. zones under 14 CFR Part 99"]
    # Heat spots from NASA FIRMS, with a map key.
    fires_asof = ""
    if pl.get("firms", True):
        try:
            k_, _, sid = str(src or "").partition(":")
            tids_ = scope_tids(src)
            fz, fz_leg, fires_asof = firms_layer(tids_, f["box"], map_proj(f["box"], w))
        except Exception as e:
            log(f"theater map: fires left out ({e})")
            fz, fz_leg = "", []
        if fz:
            at = svg.find("<style>.cty")
            svg = (svg[:at] + fz + svg[at:]) if at >= 0 else svg.replace("</svg>", fz + "</svg>", 1)
            legend += [dict(x, layer="fires") for x in fz_leg]
            ml["sources"] = ml["sources"] + ["Fires: NASA FIRMS (Fire Information for Resource Management System), satellite heat detections"]
    # ACLED's events, when an account's reads or an imported export have filled its table (piquet/acled.py).
    acled_asof = ""
    try:
        from piquet.acled import acled_layer  # imported when called: defined later
        az, az_leg, acled_asof, az_src = acled_layer(f["box"], map_proj(f["box"], w))
    except Exception as e:
        log(f"theater map: ACLED left out ({e})")
        az, az_leg, az_src = "", [], []
    if az:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + az + svg[at:]) if at >= 0 else svg.replace("</svg>", az + "</svg>", 1)
        legend += [dict(x, layer="acled") for x in az_leg]
        ml["sources"] = ml["sources"] + az_src
    # The strike ledger: each strike counted once across its sources, by level (piquet/strikes.py).
    strikes_asof = ""
    try:
        from piquet.strikes import strikes_layer  # imported when called: defined later
        skz, skz_leg, strikes_asof = strikes_layer(scope_tids(src), f["box"], map_proj(f["box"], w))
    except Exception as e:
        log(f"theater map: strikes left out ({e})")
        skz, skz_leg = "", []
    if skz:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + skz + svg[at:]) if at >= 0 else svg.replace("</svg>", skz + "</svg>", 1)
        legend += [dict(x, layer="strikes") for x in skz_leg]
        ml["sources"] = ml["sources"] + ["Unique strikes: Piquet's strike ledger (news reports, S2 Underground, ACLED, official figures)"]
    # Ground that changed hands over the last week, from the ISW copies kept (piquet/signals.py).
    ground_asof = ""
    if pl.get("front", True):
        try:
            from piquet.signals import terr_layer  # imported when called: defined later
            gz, gz_leg, ground_asof = terr_layer(f["box"], map_proj(f["box"], w))
        except Exception as e:
            log(f"theater map: ground left out ({e})")
            gz, gz_leg = "", []
        if gz:
            at = svg.find("<style>.cty")
            svg = (svg[:at] + gz + svg[at:]) if at >= 0 else svg.replace("</svg>", gz + "</svg>", 1)
            legend += [dict(x, layer="ground") for x in gz_leg]
            ml["sources"] = ml["sources"] + ["Ground changed: ISW and AEI's Critical Threats Project, assessed control of terrain, copies kept by Piquet"]
    air_asof = ""
    try:
        from piquet.signals import air_layer  # imported when called: defined later
        az, az_leg, air_asof = air_layer(f["box"], map_proj(f["box"], w))
    except Exception as e:
        log(f"theater map: aircraft left out ({e})")
        az, az_leg = "", []
    if az:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + az + svg[at:]) if at >= 0 else svg.replace("</svg>", az + "</svg>", 1)
        legend += [dict(x, layer="air") for x in az_leg]
        ml["sources"] = ml["sources"] + ["Military aircraft: adsb.lol, under the Open Database License"]
    # Close encounters between nations' aircraft and ships (piquet/encounters.py).
    enc_asof = ""
    try:
        from piquet.encounters import ec_layer  # imported when called: defined later
        ez, ez_leg, enc_asof = ec_layer(src, f["box"], map_proj(f["box"], w))
    except Exception as e:
        log(f"theater map: encounters left out ({e})")
        ez, ez_leg = "", []
    if ez:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + ez + svg[at:]) if at >= 0 else svg.replace("</svg>", ez + "</svg>", 1)
        legend += [dict(x, layer="encounters") for x in ez_leg]
        ml["sources"] = ml["sources"] + ["Close encounters: governments' own releases (each side's statement labelled), Piquet's news reports"]
    tfr_asof = ""
    if pl.get("tfr", True):
        try:
            from piquet.signals import tfr_layer  # imported when called: defined later
            tz_, tz_leg, tfr_asof = tfr_layer(f["box"], map_proj(f["box"], w))
        except Exception as e:
            log(f"theater map: flight restrictions left out ({e})")
            tz_, tz_leg = "", []
        if tz_:
            at = svg.find("<style>.cty")
            svg = (svg[:at] + tz_ + svg[at:]) if at >= 0 else svg.replace("</svg>", tz_ + "</svg>", 1)
            legend += [dict(x, layer="tfr") for x in tz_leg]
            ml["sources"] = ml["sources"] + ["Flight restrictions and airports: FAA (tfr.faa.gov, nasstatus.faa.gov)"]
    ioda_asof = ""
    if pl.get("ioda", True):
        try:
            from piquet.signals import ioda_layer  # imported when called: defined later
            oz, oz_leg, ioda_asof = ioda_layer(f["box"], map_proj(f["box"], w))
        except Exception as e:
            log(f"theater map: outages left out ({e})")
            oz, oz_leg = "", []
        if oz:
            at = svg.find("<style>.cty")
            svg = (svg[:at] + oz + svg[at:]) if at >= 0 else svg.replace("</svg>", oz + "</svg>", 1)
            legend += [dict(x, layer="ioda") for x in oz_leg]
            ml["sources"] = ml["sources"] + ["Internet outages: IODA (Internet Outage Detection and Analysis), Georgia Tech"]
    # States and provinces in their colours, over the land and under every mark.
    adm = admin1_layer(f["box"], map_proj(f["box"], w))
    if adm:
        lands = [m_.end() for m_ in re.finditer(r'<path[^>]*class="(?:ld|st)"[^>]*/>', svg)]
        at = lands[-1] if lands else svg.find(">", svg.find("<svg")) + 1
        svg = svg[:at] + adm + svg[at:]
    # What it has cost so far, by side, and where the money went (piquet/balance.py). Drawn after every other layer so
    # each side's badge can sit clear of all their marks.
    try:
        from piquet.balance import cost_map_layer  # imported when called: defined later
        k_, _, sid = str(src or "").partition(":")
        tids_ = scope_tids(src)
        costs, costs_leg = cost_map_layer(tids_, map_proj(f["box"], w), sid if k_ == "c" else None, svg)
    except Exception as e:
        log(f"theater map: costs left out ({e})")
        costs, costs_leg = "", []
    if costs:
        at = svg.find("<style>.cty")
        svg = (svg[:at] + costs + svg[at:]) if at >= 0 else svg.replace("</svg>", costs + "</svg>", 1)
        legend[cost_at:cost_at] = [dict(x, layer="costs") for x in costs_leg]
        ml["sources"] = ml["sources"] + ["Costs: Piquet's estimates from its price list (costs.json) and published damage assessments"]
    # The world map (the CIP map): each theater and area command, linking to its own page.
    if str(src or "").startswith("x:"):
        try:
            wz, wz_leg = world_areas(f["box"], map_proj(f["box"], w))
            svg = svg.replace("</svg>", wz + "</svg>", 1)
            legend += [dict(x, layer="areas") for x in wz_leg]
        except Exception as e:
            log(f"world map: theaters and commands left out ({e})")
    # A clock for each of its countries (the hour lines and the date line came with the forces map).
    k_, _, sid = str(src or "").partition(":")
    if k_ == "w":
        names = next((t_.get("countries") or [] for t_ in load_theaters() if t_["id"] == sid), [])
    elif k_ == "c":
        names = [c_ for t_ in com_theaters(sid) for c_ in t_.get("countries") or []] + list((command_view(sid) or {}).get("countries") or [])
    else:
        names = []
    clocks = map_clocks(list(dict.fromkeys(names)), f["box"])
    sources = list(dict.fromkeys(f["sources"] + i["sources"] + c["sources"] + ml["sources"]))
    asof = ". ".join(a for a in (f["asof"], "Incidents " + i["asof"] if i["asof"] else "", c["asof"], adiz_asof, fires_asof, acled_asof, strikes_asof, ground_asof, air_asof, enc_asof, ioda_asof, tfr_asof) if a)
    # Military aircraft and satellites are always offered: turning one on starts its reads, after its data estimate.
    from piquet.signals import LIVE_TRACKS_OFF  # imported when called: defined later
    have = {"forces"} | (set() if LIVE_TRACKS_OFF else {"air", "sats"}) | {x["layer"] for x in legend} | ({"areas"} if 'data-layer="areas"' in svg else set()) | ({"admin1"} if 'data-layer="admin1"' in svg else set()) | ({"tfr"} if 'data-layer="tfr"' in svg else set()) | ({"towns"} if 'class="cty' in svg else set()) | ({"front"} if 'class="isw"' in svg else set()) \
        | ({"ucdp"} if 'data-layer="ucdp"' in svg else set()) | ({"cip"} if 'data-layer="cip"' in svg else set()) | ({"arms"} if 'data-layer="arms"' in svg else set()) | ({"costs"} if 'data-layer="costs"' in svg else set()) | ({"adiz"} if 'data-layer="adiz"' in svg else set()) | ({"fires"} if 'data-layer="fires"' in svg else set()) | ({"acled"} if 'data-layer="acled"' in svg else set()) | ({"ground"} if 'data-layer="ground"' in svg else set()) | ({"air"} if 'data-layer="air"' in svg and not LIVE_TRACKS_OFF else set()) | ({"ioda"} if 'data-layer="ioda"' in svg else set()) | ({"time"} if 'data-layer="time"' in svg else set())
    return {"src": src, "kind": "all", "name": f["name"], "title": f["name"], "svg": svg, "legend": legend, "sources": sources, "asof": asof,
            "box": f["box"], "kinds": MAP_KINDS, "html": legend_html(legend, sources, asof), "empty": False,
            "layers": [{"id": k_, "label": l_, "on": on} for k_, l_, on in MAP_LAYERS if k_ in have and pl.get(k_, True)] + ml["layers"],
            "range": i.get("range"), "min": i.get("min"), "plugins": pl, "clocks": clocks, "reads": map_reads()}


def map_reads():
    """Whether the aircraft and satellite layers' reads are on, so turning a layer on asks first (its estimate) when not."""
    from piquet.signals import air_every, sat_on  # imported when called: defined later
    from piquet.signals import LIVE_TRACKS_OFF  # imported when called: defined later
    return {"air": air_every(), "sats": sat_on(), "off": LIVE_TRACKS_OFF}


def box_aspect(box, a):
    """box widened or heightened (never cut) so its map is a (width over height) on screen: a theater's map fills the
    room it is shown in, a wide laptop window or a tall phone, with more of the ground around it."""
    if not a:
        return box
    a = max(.45, min(3.2, float(a)))
    lon0, lat0, lon1, lat1 = box
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    wu, hu = (lon1 - lon0) * kx, lat1 - lat0
    if wu / hu < a:
        d = (a * hu / kx - (lon1 - lon0)) / 2
        lon0, lon1 = max(-180.0, lon0 - d), min(180.0, lon1 + d)
    else:
        d = (wu / a - hu) / 2
        lat0, lat1 = max(-80.0, lat0 - d), min(84.0, lat1 + d)
    return (round(lon0, 3), round(lat0, 3), round(lon1, 3), round(lat1, 3))


def theater_map(src, kind="forces", lo=None, hi=None, w=1000, aspect=None):
    """{svg, legend, sources, asof, html, title} of one theater's or area command's map of a kind. lo and hi
    (epoch seconds) set the incidents' range, at most INCIDENT_DAYS back."""
    from piquet.briefs import SITE_COLORS, map_svg, scope_target, when_text  # imported when called: defined later
    from piquet.cip import cip_data  # imported when called: defined later
    k, sid, name, th, coms, places = scope_target(src)
    if k == "g":
        raise LookupError("A group has no map of its own.")
    kind = kind if kind in MAP_KINDS else "forces"
    if kind == "all":
        return theater_map_all(src, lo, hi, w, aspect)
    com = next((c for c in commands_all() if c["id"] == sid), None) if k == "c" else None
    if k == "c" and (not com or com.get("kind") != "area"):
        raise LookupError("Only an area command has a map.")
    box = box_aspect(theater_box(k, sid, th, com), aspect)
    proj = map_proj(box, w)
    legend, sources, asof, marks, overlay = [], [], [], [], None
    fills = None
    if kind == "forces":
        try:
            rows = dep_best(dep_all())
        except Exception as e:
            log(f"theater map: deployments left out ({e})")
            rows = []
        tids, tnames = {t["id"] for t in th}, {t["name"] for t in th}
        mine = [x for x in rows if x.get("lat") is not None and (tids & set(x.get("theaters") or []) or tids & set(x.get("near_theaters") or []) or in_box((x["lat"], x["lon"]), box))]
        fighting = list(dict.fromkeys(c for t in th for c in t.get("countries") or [] if dep_point(c)))
        inside = list(dict.fromkeys(x["country"] for x in rows if tids & set(x.get("theaters") or []) and x["country"] not in fighting
                                    and x.get("group") not in ("mercenary", "armed group") and in_box(dep_point(x["country"]), box)))
        near = {c for t in th for c in t.get("near") or [] if in_box(dep_point(c), box)}
        nato = {c for c in next((g["_members"] for g in load_groups() if g["id"] == "nato"), set()) if in_box(dep_point(c), box)}
        # Sand and slate for the sides, so the front's reds and the NATO blue read over them.
        pal = ["#D9B65B", "#8A7A9E", "#7FA37A", "#C58B5C", "#B07A8C", "#B8A07A"]
        colour = {c: (pal[0] if k == "x" else pal[i % len(pal)]) for i, c in enumerate(fighting)}

        def fills(n):
            if n in colour:
                return colour[n]
            if n in inside:
                return "#922B21"
            if n in nato:
                return "#4F6DB8"
            return "#AEB6C2" if n in near else None
        legend += [map_swatch(pal[0], "In a War Room theater", shape="area")] if k == "x" and fighting else [map_swatch(colour[c], c, shape="area") for c in fighting]
        legend += [map_swatch("#922B21", "Forces inside: " + ", ".join(inside[:4]), shape="area")] if inside else []
        legend += [map_swatch("#4F6DB8", "NATO members", shape="area")] if nato else []
        legend += [map_swatch("#AEB6C2", "Neighbours", shape="area")] if near - nato else []
        used = []
        isw = isw_overlay(box, used) if "russia-ukraine" in tids or k in ("c", "x") else None
        overlay = isw[0] if isw else None
        # Each force with its troops counted in or around the theater, written at its country.
        labels = []
        for t in th:
            for f in theater_forces(t["id"], rows, 8):
                n_ = f["troops"] or f["troops_near"]
                pt = dep_point(f["country"]) if f["country"] else None
                if n_ and pt and in_box(pt, box) and f["force"] not in [l_[0] for l_ in labels]:
                    labels.append((f["force"], n_, pt, f["official"]))
        aff = {k_: v for t in th for k_, v in (t.get("aff") or {}).items() if v in SYM_WORD}
        svg = dep_svg(mine, w=w, box=box, fills=fills, overlay=overlay, layer="forces", aff=aff, states=k == "x")
        lab = "".join(f'<text x="{proj(pt[0], pt[1])[0]:.0f}" y="{proj(pt[0], pt[1])[1] - 9:.0f}" class="tmlab">{html.escape(f)} {n_:,}{"" if off else "*"}</text>'
                      for f, n_, pt, off in labels[:10])
        svg = svg.replace("</svg>", f"<style>.tmlab{{font:700 13px system-ui,sans-serif;fill:#0E141B;stroke:#fff;stroke-width:3.5px;paint-order:stroke;text-anchor:middle}}</style>"
                          f'<g data-layer="forces">{lab}</g></svg>') if svg else ""
        legend += [map_swatch(TROOP_FILL["F"], "Troops, official count (flag above: its country)", shape="tf"), map_swatch(TROOP_FILL["F"], "Troops, news estimate (dashed)", shape="tfe"), map_swatch("#5B6576", "Carrier or amphibious ship", shape="dm")]
        legend += [map_swatch(ISW_STYLE[u][0], ISW_STYLE[u][2], shape="area") for u in used]
        for cid in sorted(coms):
            x = next((x for x in (coms_snapshot() or {}).get("commands", []) if x["id"] == cid), None)
            if x and x.get("kind") == "area":
                bits = ([f"{x['us_active']:,} U.S. active duty"] if x.get("us_active") else []) + ([f"{len(x['ships'])} carrier or amphib" + ("s" if len(x["ships"]) != 1 else "")] if x.get("ships") else [])
                legend.append(map_swatch(next((c.get("color") or "#888" for c in commands_all() if c["id"] == cid), "#888"), f"{x['short']}" + (": " + ", ".join(bits) if bits else ""), shape="ring"))
        da = {k_: v for k_, v in dep_asof().items() if v}
        sources += ["Forces: " + ", ".join(f"{k_} ({v})" for k_, v in da.items()) + (", " if da else "") + "news estimates (*)"]
        sources += ["NATO membership: groups.json"]
        if used:
            sources.append("Front: ISW and AEI's Critical Threats Project, assessed control of terrain")
            asof.append(f"Front as of {isw[1]}" if isw[1] else "")
        if labels:
            asof.append("Troop figures as counted or reported; * a news estimate")
    elif kind == "incidents":
        now = time.time()
        hi = min(now, float(hi or now))
        lo = max(now - INCIDENT_DAYS * 86400, float(lo or now - INCIDENT_DAYS * 86400))
        lo = min(lo, hi)
        tids = [t["id"] for t in th]
        both = incidents_for(tids, lo, hi, ucdp=True)
        evs = [e for e in both if e["kind"] != "ucdp"]
        # Each UCDP dot's card names the reports of the same place and day.
        ualso = {(e["ucdp"]["date"], e["lat"], e["lon"]): e.get("also") or [] for e in both if e["kind"] == "ucdp"}
        n, spread_ = Counter(), Counter()
        uc, ucm = [], []
        for t in th:
            u = ucdp_theater(t)
            if u:
                uc += [p for p in u["points"] if lo <= ucdp_ts(p["date"]) <= hi and in_box((p["lat"], p["lon"]), box)]
        for p in uc:
            x, y = proj(p["lat"], p["lon"])
            r = 2 + min(6, math.log10(max(1, p["best"] or 1)) * 2)
            tip = html.escape(f"{p['date']} · {p['where'] or ''} · {p['best']} deaths")
            also = ualso.get((p["date"], p["lat"], p["lon"])) or []
            j = mark_data(k="UCDP event", d=p["date"], p=p.get("where") or "", n=f"{p['best']:,} deaths" if p.get("best") is not None else "",
                          x="; ".join(x_ for x_ in [p.get("kind") or "", f"also reported: {also[0]['headline']} ({also[0]['src']})" + (f" and {len(also) - 1} more" if len(also) > 1 else "") if also else ""] if x_),
                          u=also[0]["url"] if also else "", s="Uppsala Conflict Data Program, candidate events")
            ucm.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{INCIDENT_COLORS["ucdp"]}" fill-opacity=".35" data-mk="ucdp"{j}><title>{tip}</title></circle>')
        # A dot only where a report names the place. Three or more at one place make one dot with their count;
        # those placed at the country only make one badge a country ("12 in Ukraine"), never a pile at its middle.
        # A tap on either lists them (maps.js).
        groups = {}
        for e in evs:
            if not in_box((e["lat"], e["lon"]), box):
                continue
            n[e["kind"]] += 1
            x, y = proj(e["lat"], e["lon"])
            key = ("c", e["place"]) if not e["exact"] else ("p", e["place"], round(x / 4), round(y / 4))
            groups.setdefault(key, {"x": x, "y": y, "evs": []})["evs"].append(e)
        item = lambda e: {"k": INCIDENT_LABELS.get(e["kind"], e["kind"]), "h": e["headline"], "d": map_day(e["ts"]),
                          "s": e["src"] + (", via GDELT" if e["gdelt"] else ""), "u": e.get("url") or "", "ev": "" if e["gdelt"] else e["id"]}
        for key, g in groups.items():
            es, x, y = sorted(g["evs"], key=lambda e: -e["ts"]), g["x"], g["y"]
            top = Counter(e["kind"] for e in es).most_common(1)[0][0]
            col = INCIDENT_COLORS.get(top, "#7F8C8D")
            # Every one at a named place is drawn as its own mark (its symbol), fanned out around the place so none hides
            # another; stacking them is the map's own choice on screen (Layers, Stack nearby symbols).
            if key[0] == "p":
                for i, e in enumerate(es):
                    rr, aa = 4.4 * math.sqrt(i), i * 2.39996
                    ex, ey = x + rr * math.cos(aa), y + rr * math.sin(aa)
                    c_ = INCIDENT_COLORS.get(e["kind"], "#7F8C8D")
                    tip = html.escape(f"{map_day(e['ts'])} · {e['place']} · {e['headline']} ({e['src']}{', via GDELT' if e['gdelt'] else ''})")
                    j = mark_data(**{**item(e), "p": e["place"]})
                    sc, sl = INC_SYM.get(e["kind"], INC_SYM["other"])
                    marks.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.5" fill="{c_}" stroke="#fff" stroke-width="1" data-mk="{html.escape(e["kind"], quote=True)}" data-ts="{int(e["ts"])}"{j}{sym_attrs(sc, sl)}><title>{tip}</title></circle>')
                continue
            exact = key[0] == "p"
            if not exact:
                y += 18  # under the country's name, written at the same point
            label = f"{len(es)} at {es[0]['place']}" if exact else f"{len(es)} in {es[0]['place']}, place not named"
            # Hidden with its kind's legend entry when all are of one kind; a stack of mixed kinds goes with "place not named".
            kinds = {e["kind"] for e in es}
            mk = top if exact else (f"{next(iter(kinds))}|inexact" if len(kinds) == 1 else "inexact")
            marks.append(stack_mark(x, y, len(es), label, [{k_: v for k_, v in {**item(e), "c": INCIDENT_COLORS.get(e["kind"], "#7F8C8D")}.items() if v} for e in es[:40]],
                                    cls="" if exact else "mzctry", mk=mk, more=max(0, len(es) - 40), plain=not exact))
        svg = map_svg(box, [], w=w)
        svg = svg.replace("</svg>", map_layer("ucdp", ucm) + map_layer("incidents", marks) + "</svg>") if svg else ""
        legend += [map_swatch(INCIDENT_COLORS[k_], INCIDENT_LABELS[k_], n[k_], key=k_) for k_ in INCIDENT_COLORS if n.get(k_)]
        if any(not e["exact"] for e in evs):
            legend.append(map_swatch("#5B6576", "Place not named: one stack a country", shape="ring", key="inexact"))
        if uc:
            legend.append(map_swatch(INCIDENT_COLORS["ucdp"], "UCDP events, sized by deaths", len(uc), key="ucdp"))
        own = [e for e in evs if not e["gdelt"]]
        if own:
            sources.append(f"Reports from {len({e['src'] for e in own})} outlets Piquet read")
        if len(own) < len(evs):
            sources.append(f"{len(evs) - len(own)} found through GDELT (its search and daily event files)")
        if uc:
            sources.append("UCDP Candidate Events")
        asof.append(f"{map_day(lo)} to {map_day(hi)}")
        if withheld("attacks"):
            asof.append(withheld("attacks"))
        out_range = [lo, hi]
    else:
        d = cip_data() or {}
        layers = list(dict.fromkeys([x.get("layer") for x in d.get("items") or [] if x.get("layer")] + [x["layer"] for x in d.get("sites") or []]))
        col = {L: SITE_COLORS[i % len(SITE_COLORS)] for i, L in enumerate(layers)}
        n = Counter()
        for s in d.get("sites") or []:
            if s.get("lat") is not None and in_box((s["lat"], s["lon"]), box):
                x, y = proj(s["lat"], s["lon"])
                n[s["layer"]] += 1
                j = mark_data(k=s["layer"], h=s.get("name") or "", x=" · ".join(v for v in (s.get("type") or "", s.get("status") or "") if v), s="S2 Underground CIP, mapped site")
                marks.append(f'<rect x="{x - 2.3:.1f}" y="{y - 2.3:.1f}" width="4.6" height="4.6" fill="{col[s["layer"]]}" fill-opacity="1" data-mk="{html.escape(s["layer"], quote=True)}"{j}><title>{html.escape(" · ".join(v for v in (s["layer"], s.get("type") or "", s.get("name") or "", s.get("status") or "") if v))}</title></rect>')
        for i in d.get("items") or []:
            if i.get("lat") is not None and in_box((i["lat"], i["lon"]), box):
                x, y = proj(i["lat"], i["lon"])
                L = i.get("layer") or "CIP"
                n[L] += 1
                j = mark_data(k=L, h=i.get("title") or "", d=map_day(i.get("ts") or 0) if i.get("ts") else "", p=", ".join(v for v in (i.get("state") or "", i.get("country") or "") if v),
                              s="S2 Underground CIP", u=(i.get("links") or [""])[0])
                marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.3" fill="{col.get(L, "#5B7090")}" stroke="#fff" stroke-width=".8" data-mk="{html.escape(L, quote=True)}"{j}><title>{html.escape(" · ".join(v for v in (L, i.get("title") or "", map_day(i.get("ts") or 0)) if v))}</title></circle>')
        svg = map_svg(box, [], w=w)
        svg = svg.replace("</svg>", map_layer("cip", marks) + "</svg>") if svg else ""
        legend += [map_swatch(col[L], L, n[L], "sq" if any(s["layer"] == L for s in d.get("sites") or []) else "dot", key=L) for L in layers if n.get(L)]
        sources.append("S2 Underground CIP, layers and labels as S2 publishes them")
        asof.append(f"As of {when_text(d['at'])}" if d.get("at") else "")
    asof_t = ". ".join(a for a in asof if a)
    title = f"{name}: {MAP_KINDS[kind].lower() if kind != 'cip' else 'S2 CIP'}"
    svg = city_marks(svg, box, proj, w)
    if svg and cities():
        sources = list(sources) + ["Towns: GeoNames (CC BY 4.0)"]
    if svg and plugins().get("time", True):
        tz = time_layer(box, proj)
        if tz:
            at = svg.find("<style>.cty")
            svg = (svg[:at] + tz + svg[at:]) if at >= 0 else svg.replace("</svg>", tz + "</svg>", 1)
            legend = list(legend) + [map_swatch("#5DADE2", "Hour lines, each with its offset from UTC and the time there when drawn", shape="line", key="time"),
                                     map_swatch("#E74C3C", "International Date Line (approximate)", shape="line", key="time")]
            asof_t = ". ".join(a for a in (asof_t, "Times as of " + f"{datetime.now(timezone.utc):%H%M UTC %d%b%y}".upper()) if a)
    out = {"src": src, "kind": kind, "name": name, "title": title, "svg": svg, "legend": legend, "sources": sources, "asof": asof_t, "box": list(box),
           "kinds": MAP_KINDS, "html": legend_html(legend, sources, asof_t), "empty": not svg}
    if kind == "incidents":
        out["range"] = out_range
        out["min"] = time.time() - INCIDENT_DAYS * 86400
    return out


def in_rings(lat, lon, rings, sc):
    """True when (lat, lon) falls inside one of a country's outlines (flat [lon, lat, ...] rings at scale sc)."""
    x, y, inside = lon * sc, lat * sc, False
    for r in rings:
        xs, ys = r[0::2], r[1::2]
        if not (min(xs) <= x <= max(xs) and min(ys) <= y <= max(ys)):
            continue
        j = len(xs) - 1
        for i in range(len(xs)):
            if (ys[i] > y) != (ys[j] > y) and x < (xs[j] - xs[i]) * (y - ys[i]) / (ys[j] - ys[i]) + xs[i]:
                inside = not inside
            j = i
    return inside


_AGENCIES = {"at": None, "data": {}}


def agencies_file():
    """agencies.json, read again whenever it changes on disk."""
    path = fact_path("agencies.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _AGENCIES["at"]:
            with open(path, encoding="utf-8") as f:
                _AGENCIES["data"] = json.load(f)
            _AGENCIES["at"] = mt
    except (OSError, ValueError) as e:
        log(f"agencies: {e}")
    return _AGENCIES["data"]


# ---- agency offices from archive copies
# Most agencies' lists of offices abroad refuse automated reads, so they are read from the
# Internet Archive's newest copy of each official page; every agency keeps its page, the archive copy's date and
# the day it was read. Read once a month with the official counts. A page the archive lacks is named as missing.
AG_ARCHIVE = {
    "DEA": {"name": "Drug Enforcement Administration", "url": "https://www.dea.gov/foreign-offices",
            "pages": [f"https://www.dea.gov/foreign-offices/{r}" for r in ("andean", "asia-pacific", "caribbean", "europe", "middle-east", "north-and-central-america", "southern-cone")]},
    "FBI": {"name": "FBI legal attachés", "url": "https://www.fbi.gov/contact-us/international-offices"},
    "STATE": {"name": "U.S. embassies and consulates", "url": "https://www.usembassy.gov/"},
    "NCIS": {"name": "Naval Criminal Investigative Service", "url": "https://www.ncis.navy.mil/About-NCIS/Locations/"},
    "HSI": {"name": "Homeland Security Investigations (ICE)", "url": "https://www.ice.gov/contact/international-offices",
            "pages": ["https://www.ice.gov/contact/international-offices"] + [f"https://www.ice.gov/contact/international-offices?page={i}" for i in (1, 2, 3)]},
    "PC": {"name": "Peace Corps", "url": "https://www.peacecorps.gov/countries/"},
}
AG_MISSING = {"FAS": ("USDA Foreign Agricultural Service", "https://www.fas.usda.gov/"), "ATF": ("ATF", "https://www.atf.gov/")}
AG_ALIAS = {"bosnia and herzegovina": "Bosnia and Herz.", "bosnia herzegovina": "Bosnia and Herz.", "kyrgyz republic": "Kyrgyzstan", "cote d ivoire": "Côte d'Ivoire",
            "ivory coast": "Côte d'Ivoire", "czech republic": "Czechia", "burma": "Myanmar", "the gambia": "Gambia", "lao pdr": "Laos", "holy see": "Vatican",
            "korea south": "South Korea", "republic of korea": "South Korea", "korea republic of": "South Korea", "turkiye": "Turkey", "democratic republic of the congo": "Dem. Rep. Congo",
            "republic of the congo": "Congo", "the bahamas": "Bahamas", "timor leste": "Timor-Leste", "east timor": "Timor-Leste", "cabo verde": "Cabo Verde", "cape verde": "Cabo Verde"}
AG_FILE = os.path.join(DATA, "agencies_archive.json")


def ag_key(c):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(c or "")).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return " ".join(re.findall(r"[a-z]+", t))


def ag_country(raw):
    """A country as the map names it, from a page's spelling; "" when it is no country the map knows."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    raw = clean(str(raw or "")).strip(" /,")
    if not raw:
        return ""
    have = {ag_key(f[0]): f[0] for f in geo_shapes("countries")["features"]}
    for c in (raw, country_name(raw) or raw):
        k = ag_key(c)
        if k in have:
            return have[k]
        if k in AG_ALIAS:
            return AG_ALIAS[k]
        k2 = re.sub(r"^the ", "", k)
        if k2 in have:
            return have[k2]
    return ""


def ag_text(h):
    h = re.sub(r"(?s)<(script|style|noscript)\b.*?</\1>", "", h)
    h = re.sub(r"<br\s*/?>", "\n", h)
    h = re.sub(r"</(p|div|li|h\d|tr|td|dt|dd|a|option)>", "\n", h)
    return [ln.strip() for ln in html.unescape(re.sub(r"<[^>]+>", " ", h)).splitlines() if ln.strip()]


def ag_dea(h):
    """DEA's region page carries its offices as map points: title, country, city and kind."""
    t = h.replace("\\u0022", '"').replace("\\/", "/")
    out = []
    for m in re.finditer(r'"properties":\{"title":"([^"]*)","country":"([^"]*)","city":"([^"]*)".*?"type":"([^"]*)"', t):
        c = ag_country(m.group(2))
        if c:
            out.append({"country": c, "name": f"{m.group(3)} ({m.group(4)})", "city": m.group(3)})
    return out


def ag_fbi(h):
    """FBI legal attachés: "City, Country" (", Suboffice" for one), suboffices under the last, and the nations each covers."""
    out, last = [], ""
    for ln in ag_text(h):
        m = re.fullmatch(r"([A-Z][\w .'()-]+?), ([A-Z][\w .'()&-]+?)(, Suboffice)?", ln)
        if m and ag_country(m.group(2)):
            last = ag_country(m.group(2))
            out.append({"country": last, "name": f"{m.group(1)}{' (suboffice)' if m.group(3) else ' (legal attaché)'}", "city": m.group(1)})
            continue
        m = re.fullmatch(r"([A-Z][\w .'-]+?) Suboffice", ln)
        if m and last:
            out.append({"country": last, "name": f"{m.group(1)} (suboffice)", "city": m.group(1)})
            continue
        m = re.match(r"Nations? covered: (.+)", ln)
        if m and out:
            home = out[-1]
            for c in re.split(r",\s*|\s+and\s+", re.sub(r"\([^)]*\)", "", m.group(1))):
                cc = ag_country(c)
                if cc and cc != home["country"]:
                    out.append({"country": cc, "name": f"Covered from {home['city']}, {home['country']}", "city": "", "cover": True})
    return out


def ag_state(h):
    """The State Department's list of the countries and areas with a U.S. mission."""
    L = ag_text(h)
    i = next((i for i, ln in enumerate(L) if ln == "Country/Area"), -1)
    out, seen = [], set()
    for ln in L[i + 1:] if i >= 0 else []:
        if len(ln) > 40:
            break
        for part in ln.split("/"):
            c = ag_country(part)
            if c and c not in seen:
                seen.add(c)
                out.append({"country": c, "name": "U.S. embassy or mission", "city": ""})
    return out


US_STATES = {"alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho", "illinois",
             "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana",
             "nebraska", "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania",
             "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
             "district of columbia", "d c", "dc", "puerto rico", "guam"}


def ag_place(text):
    """The country a place names: the whole, its last part after a comma, or its last one or two words ("NAPLES ITALY");
    "" for a place in the United States ("Kings Bay, Georgia") or one no country is found in."""
    text = clean(str(text or "")).strip(" .")
    parts = [p_.strip() for p_ in text.split(",") if p_.strip()]
    if parts and ag_key(parts[-1]) in US_STATES:
        return ""
    words = text.replace(",", " ").split()
    for c in [text] + parts[::-1] + [" ".join(words[-2:]), " ".join(words[-1:])]:
        cc = ag_country(c)
        if cc and cc not in ("United States", "United States of America"):
            return cc
    return ""


def ag_ncis(h):
    """NCIS field offices abroad (by the country in their address) and the resident agencies and units under them."""
    out = []
    h = html.unescape(h).replace("\xa0", " ")   # each office's details sit escaped inside an attribute of the page's list
    for m in re.finditer(r"<strong>([A-Z &-]+FIELD OFFICE)</strong>(.*?)</p>(.*?)(?:Subordinate Offices:</strong>(.*?)</p>|'>)", h, re.S):
        addr = [x.strip() for x in re.sub(r"<[^>]+>", "\n", m.group(2)).splitlines() if x.strip()]
        home = next((ag_place(ln) for ln in addr[:3] if ag_place(ln)), "")
        if home:
            out.append({"country": home, "name": m.group(1).title(), "city": ""})
        for sub in re.split(r";|,?\s+and\s+", re.sub(r"<[^>]+>", "", m.group(4) or "")):
            sub = sub.strip(" .")
            w = re.sub(r"^NCIS(RA|RU)\s+", "", sub)
            if not w or w == sub:
                continue
            c = ag_place(w)
            if not c and "," not in w:
                town = next((x for x in sorted(cities(), key=lambda r: -r["pop"]) if x["name"].lower() == w.lower() and x["country"] not in ("United States", "US")), None)
                c = ag_country(town["country"]) if town else ""
            if c:
                out.append({"country": c, "name": sub, "city": w.split(",")[0].strip()})
    return out


def ag_hsi(h):
    """HSI's attaché offices: "HSI City", then the city and the country."""
    L, out = ag_text(h), []
    for i, ln in enumerate(L):
        if ln.startswith("HSI ") and i + 2 < len(L):
            c = ag_country(L[i + 2]) or ag_country(L[i + 1].split("/")[-1])
            if c:
                out.append({"country": c, "name": ln, "city": L[i + 1].strip(" /")})
    return out


def ag_pc(h):
    """The countries where Peace Corps volunteers serve."""
    L = ag_text(h)
    i = next((i for i, ln in enumerate(L) if ln == "Find a country"), -1)
    out, seen = [], set()
    for ln in L[i + 1:] if i >= 0 else []:
        if ln == "Find a country":
            continue
        c = ag_country(ln)
        if not c:
            if len(ln) > 30:
                break
            continue
        if c not in seen:
            seen.add(c)
            out.append({"country": c, "name": "Peace Corps post", "city": ""})
    return out


AG_PARSE = {"DEA": ag_dea, "FBI": ag_fbi, "STATE": ag_state, "NCIS": ag_ncis, "HSI": ag_hsi, "PC": ag_pc}


def ag_wayback(url):
    """(archive date, page) of the Internet Archive's newest copy of a page, or (None, None). The copy read is kept
    under data/evidence/agencies and hashed into the evidence store (ag_keep), so each office traces to its bytes."""
    _, t = fetch("https://archive.org/wayback/available?url=" + quote(url, safe=""))
    c = (json.loads(t).get("archived_snapshots") or {}).get("closest") or {}
    ts = c.get("timestamp")
    if not ts or str(c.get("status")) != "200":
        return None, None
    copy = f"https://web.archive.org/web/{ts}id_/{url}"
    _, page = fetch(copy)
    if page:
        ag_keep(url, copy, page)
    return f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}", page


_AG_KEPT = {}   # page address -> snapshot id of the copy read this round


def ag_keep(url, copy, page):
    """Keep an archive copy of an agency's page as a file and note its hash; returns the snapshot id."""
    from piquet.evidence import ev_keep_file  # imported when called: defined later
    try:
        d = os.path.join(DATA, "evidence", "agencies")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, hashlib.sha256(url.encode("utf-8")).hexdigest()[:16] + ".html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page if isinstance(page, str) else page.decode("utf-8", "replace"))
        _AG_KEPT[url] = ev_keep_file(path, url=copy, via="wayback")
    except OSError as e:
        log(f"agencies: could not keep the copy of {url}: {e}")
    return _AG_KEPT.get(url, "")


def agencies_archive_refresh():
    """Read each agency's list from its newest archive copy; one that cannot be read keeps what was read before."""
    if not family_on("agencies"):
        return agencies_archive()
    old = agencies_archive()
    ags, offices = dict(old.get("agencies") or {}), [o for o in old.get("offices") or []]
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    for aid, a in AG_ARCHIVE.items():
        rows, dates, err, per = [], [], "", []
        for u in a.get("pages") or [a["url"]]:
            try:
                d, page = ag_wayback(u)
            except Exception as e:
                err = str(e)[:120]
                break
            if not page:
                err = f"No archive copy of {u}"
                continue
            dates.append(d)
            got = AG_PARSE[aid](page)
            per.append(sorted((r["country"], r["name"]) for r in got))
            rows += got
        if rows and not err:
            seen, uniq = set(), []
            for r in rows:
                k = (r["country"], r["name"])
                if k not in seen:
                    seen.add(k)
                    uniq.append(dict(r, agency=aid))
            offices = [o for o in offices if o["agency"] != aid] + uniq
            # A paged list whose archive copies of the later pages hold the first again (HSI's pager is not saved) is incomplete.
            whole = not (len(per) > 1 and any(p_ == per[0] for p_ in per[1:]))
            ags[aid] = {"name": a["name"], "url": a["url"], "archived": min(dates), "checked": today, "complete": whole, "via": "archive",
                        "snapshots": [_AG_KEPT[u] for u in a.get("pages") or [a["url"]] if _AG_KEPT.get(u)]}
            if not whole:
                ags[aid]["note"] = "The archive's copies of its later pages hold the first page again, so only the first page's offices are known."
        else:
            log(f"agencies: {aid} not read from the archive ({err or 'nothing on the page'})")
            ags.setdefault(aid, {"name": a["name"], "url": a["url"], "checked": today, "complete": False, "note": f"Its archive copy could not be read ({err or 'nothing on the page'})."})
    for aid, (name, url) in AG_MISSING.items():
        ags.setdefault(aid, {"name": name, "url": url, "checked": today, "complete": False, "note": "No list of its offices abroad was found, on its site or in the archive."})
    out = {"read": time.time(), "agencies": ags, "offices": offices}
    with open(AG_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    _AGENCIES["at"] = None
    from piquet.evidence import ev_register_agencies  # imported when called: defined later
    ev_register_agencies()
    return {k: sum(1 for o in offices if o["agency"] == k) for k in ags}


def agencies_archive():
    try:
        with open(AG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def agencies_in(names):
    """U.S. agencies' offices in a country (any of its spellings): each agency with its offices there, its page and
    when it was checked; and the agencies whose list is incomplete and has none there, so the card never says "none"
    where the list was not read in full."""
    d, arc = agencies_file(), agencies_archive()
    # An agency read from the archive replaces the hand-kept entry for it (HSI's list was partial by hand).
    aa = arc.get("agencies") or {}
    ags = {**(d.get("agencies") or {}), **{k: v for k, v in aa.items() if v.get("complete") or k not in (d.get("agencies") or {})}}
    hand = set(d.get("agencies") or {})
    from_arc = {k for k, v in aa.items() if v.get("complete")}
    # An incomplete archive list never doubles a hand-kept one: the hand-kept list stands for that agency.
    d = {"offices": [o for o in d.get("offices") or [] if o.get("agency") not in from_arc]
         + [o for o in arc.get("offices") or [] if o.get("agency") in from_arc or o.get("agency") not in hand]}
    norm = lambda c: country_name(c) or c
    want = {norm(n) for n in names} | set(names)
    want |= {ag_country(n) for n in names} - {""}
    here = defaultdict(list)
    for o in d.get("offices") or []:
        if o.get("country") in want or norm(o.get("country") or "") in want:
            nm = o.get("name") or o.get("city") or ""
            if nm not in here[o["agency"]]:
                here[o["agency"]].append(nm)
    out = [{"id": k, "name": ags.get(k, {}).get("name") or k, "offices": v, "url": ags.get(k, {}).get("url") or "", "checked": ags.get(k, {}).get("checked") or "",
            "page_date": ags.get(k, {}).get("page_date") or "", "archived": ags.get(k, {}).get("archived") or "", "complete": bool(ags.get(k, {}).get("complete"))} for k, v in here.items()]
    partial = [{"id": k, "name": a.get("name") or k, "note": a.get("note") or ""} for k, a in ags.items() if not a.get("complete") and k not in here]
    return {"list": sorted(out, key=lambda a: a["name"]), "partial": partial}


# ---------------------------------------------------------------- the theaters' world map (War Room, top)
# A still world map like ACLED's Conflict Index: countries outside every theater grey, each theater's countries filled
# in a red scale by its level, with a bold outline round the whole theater. No marks: a click opens the theater's card.
TW_FILL = {"FLASH": "#A51C1C", "IMMEDIATE": "#D9573F", "PRIORITY": "#EE9A6B", "ROUTINE": "#F6C9A0", "": "#FBE3CF"}
TW_SEA, TW_LAND, TW_BOX = "#26425F", "#D5DAE0", (-180.0, -58.0, 180.0, 84.0)
_TW = {}


def tw_geo_name(country, feats):
    """The map's name for a theater's country ('Dem. Rep. Congo' for 'DR Congo'), or ''."""
    from piquet.provinces import _norm  # imported when called: defined later
    if country in feats:
        return country
    for n in map_names(country, country):
        if n in feats:
            return n
    want = _norm(country)
    for f in feats:
        if _norm(f) == want:
            return f
    for f in feats:
        have = _norm(f)
        if want and have and (set(want) <= set(have) or set(have) <= set(want)):
            return f
    return ""


def theater_world(w=1000):
    """The War Room's theaters on one still world map: {"svg", "theaters": [{id, name, level, countries, ...}]}.
    Built from what the War Room already holds; kept until the news picture changes."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    key = (w, PICTURE.get("generated"))
    if _TW.get("key") == key:
        return _TW["out"]
    L = geo_shapes("countries")
    sc, feats = L["scale"], {f[0] for f in L["features"]}
    meta = {t["id"]: t for t in load_theaters()}
    live = {t["id"]: t for t in (PICTURE.get("war") or {}).get("theaters", [])}
    by_geo, info = defaultdict(list), []
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    for tid, m in meta.items():
        t = {**m, **live.get(tid, {})}
        geos = [g for g in (tw_geo_name(c, feats) for c in t.get("countries") or []) if g]
        if not geos:
            continue
        lead = (t.get("lead") or [{}])[0] if isinstance(t.get("lead"), list) else {}
        row = {"id": tid, "name": t.get("name") or tid, "level": t.get("level") or "", "countries": t.get("countries") or [], "geo": geos,
               "n_events": t.get("n_events") or 0, "n_sources": t.get("n_sources") or 0, "reports": t.get("reports") or 0, "trend": t.get("trend") or 0,
               "headline": lead.get("headline") or "", "last": t.get("last_seen") or 0,
               "figures": [f.get("figure") for f in (t.get("figures") or [])[:3] if isinstance(f, dict) and f.get("figure")]}
        try:
            from piquet.acled import acled_window, acled_events, acled_counts, acled_cite  # imported when called: defined later
            win = acled_window()
            if win:
                c = acled_counts(acled_events(t.get("countries") or [], win[0], win[1], limit=20000))
                if c["total"]:
                    row["acled"] = {"from": win[0], "to": win[1], "events": c["total"], "fatalities": c["fatalities"], "cite": acled_cite()}
        except Exception as e:
            log(f"theater world: ACLED left out ({e})")
        info.append(row)
        for g in geos:
            by_geo[g].append(row)
    lon0, lat0, lon1, lat1 = TW_BOX
    proj = map_proj(TW_BOX, w)
    h = round(proj(lat0, lon0)[1])
    land, edge, top = [], [], []
    for fname, _, rings in L["features"]:
        d = []
        for r in rings:
            pts, last = [], None
            for i in range(0, len(r), 2):
                x, y = proj(r[i + 1] / sc, r[i] / sc)
                pt = (round(min(w, max(0, x)), 1), round(min(h, max(0, y)), 1))
                if pt != last:
                    pts.append(f"{pt[0]},{pt[1]}")
                    last = pt
            if len(pts) >= 3:
                d.append("M" + " ".join(pts) + "Z")
        if not d:
            continue
        d = "".join(d)
        ths = by_geo.get(fname)
        if not ths:
            land.append(f'<path d="{d}" fill="{TW_LAND}" stroke="#fff" stroke-width=".4" data-c="{html.escape(fname, quote=True)}"/>')
            continue
        best = min(ths, key=lambda r: rank.get(r["level"], 9))
        ids = ",".join(r["id"] for r in ths)
        edge.append(f'<path d="{d}" fill="none" stroke="#0E141B" stroke-width="3.2" stroke-linejoin="round"/>')
        top.append(f'<path d="{d}" class="twth" fill="{TW_FILL.get(best["level"], TW_FILL[""])}" stroke="#fff" stroke-width=".5" '
                   f'data-c="{html.escape(fname, quote=True)}" data-th="{html.escape(ids, quote=True)}"/>')
    svg = (f'<svg class="twmap" viewBox="0 0 {w} {h}" role="img" aria-label="Theaters of war" data-still="1">'
           f'<rect width="{w}" height="{h}" fill="{TW_SEA}"/>{"".join(land)}<g class="twedge">{"".join(edge)}</g>{"".join(top)}</svg>')
    info.sort(key=lambda r: (rank.get(r["level"], 9), -r["n_events"]))
    out = {"svg": svg, "theaters": info, "legend": [{"level": k or "QUIET", "color": v} for k, v in TW_FILL.items()]}
    _TW.update(key=key, out=out)
    return out


def map_names(geo, name):
    """Every name a country goes by in Piquet's data: the map's, the War Room's and the other spellings that point to
    it ("Georgia (country)" for Georgia), so its stories and forces are found whichever spelling they carry."""
    names = {geo, name}
    al = com_file().get("aliases") or {}
    names |= {a for a, b in al.items() if b in names}
    names |= {b for a, b in al.items() if a in names}
    return {x for x in names if x}


def map_state(at, geo, name, rows, full=False):
    """The state or province a point falls in, when its country's states are kept: its name, the forces and equipment
    standing inside it and the stories that name it. None elsewhere."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    try:
        S = geo_shapes("states")
    except Exception:
        return None
    sc = S["scale"]
    f = next((f for f in S["features"] if in_rings(at[0], at[1], f[2], sc)), None)
    if not f:
        return None
    sname, srings = f[0], f[2]
    inside = lambda la, lo: la is not None and lo is not None and in_rings(la, lo, srings, sc)
    # A force placed only at its country's middle is not in any one state: only those placed inside it.
    # By place on the map only: a row's place name can be a country of the same name ("Georgia").
    here = [x for x in rows if x.get("where") not in (name, geo, "United States") and inside(x.get("lat"), x.get("lon"))]
    from piquet.cip import is_sports  # imported when called: defined later
    rx = re.compile(r"\b" + re.escape(sname) + r"\b")
    # Georgia the state and Georgia the country share a name: a story about the country is not one about the state.
    evs = [r for r in (PICTURE.get("index") or {}).values() if "United States" in (r.get("countries") or [])[:3] and rx.search(r.get("headline") or "")
           and not is_sports(r) and not (sname == "Georgia" and set(r.get("countries") or []) & {"Georgia (country)", "Russia"})] if name in ("United States of America", "United States") else []
    evs.sort(key=lambda r: (LEVELS.index(r["level"]) if r.get("level") in LEVELS else 9, -(r.get("n_sources") or 0)))
    xs = [r[i] / sc for r in srings for i in range(0, len(r), 2)]
    ys = [r[i + 1] / sc for r in srings for i in range(0, len(r), 2)]
    return {"name": sname, "country": f[1], "box": [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)] if xs else None,
            "forces": [{"force": x["force"], "kind": x["kind"], "count": x.get("count"), "unit": dep_unit(x), "where": x.get("where") or "", "what": x.get("what") or "",
                        "official": bool(x.get("official")), "src": x.get("src") or ""} for x in sorted(here, key=lambda x: -(x.get("count") or 0))[:200 if full else 12]],
            "n_forces": len(here),
            "events": [{"id": r["id"], "headline": r["headline"], "level": r.get("level") or "", "n": r.get("n_sources") or 0} for r in evs[:8]], "n_events": len(evs)}


def map_country(geo="", at=None, full=False):
    """What a country tapped on a map holds: its theaters and area command, forces inside it and its own
    forces abroad, its events in the picture, and the incidents inside it over the last 30 days. geo: the
    country as the map's outlines name it; or at: (lat, lon), a point tapped on the street map, which also returns
    the country's outline as [[lon, lat], ...] rings to draw."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    L = geo_shapes("countries")
    if at and not geo:
        feat = next((f for f in L["features"] if in_rings(at[0], at[1], f[2], L["scale"])), None)
        if not feat:
            raise LookupError("No country there.")
        geo = feat[0]
    else:
        feat = next((f for f in L["features"] if f[0] == geo), None)
    if not feat:
        raise LookupError("No such country on the map.")
    rings, sc = feat[2], L["scale"]
    name = country_name(geo) or geo
    names = map_names(geo, name)
    inside = lambda lat, lon: lat is not None and lon is not None and in_rings(lat, lon, rings, sc)
    th = load_theaters()
    ths = ([{"id": t["id"], "name": t["name"], "kind": t.get("kind") or "", "near": False} for t in th if names & set(t.get("countries") or [])]
           + [{"id": t["id"], "name": t["name"], "kind": t.get("kind") or "", "near": True} for t in th
              if names & set(t.get("near") or []) and not names & set(t.get("countries") or [])])
    cid = command_of(name) or command_of(geo)
    com = next(({"id": c["id"], "short": c.get("short") or c["name"], "name": c["name"], "color": c.get("color") or ""} for c in commands_all() if c["id"] == cid), None)
    try:
        rows = dep_best(dep_all())
    except Exception as e:
        log(f"map country: deployments left out ({e})")
        rows = []
    dep = lambda x: {"force": x["force"], "kind": x["kind"], "count": x.get("count"), "unit": (DEP_BASIS_WORD.get(dep_basis(x), "") + " " if x["kind"] == "troops" and DEP_BASIS_WORD.get(dep_basis(x)) else "") + dep_unit(x), "where": x.get("where") or "",
                     "what": x.get("what") or "", "official": bool(x.get("official")), "src": x.get("src") or "", **dep_proof(x)}
    here = [x for x in rows if x.get("country") not in names and (x.get("where") in names or inside(x.get("lat"), x.get("lon")))]
    abroad = [x for x in rows if x.get("country") in names and x not in here and not (x.get("where") in names or inside(x.get("lat"), x.get("lon")))]
    big = lambda x: -(x.get("count") or 0)
    men = [x for x in here if x["kind"] in ("troops", "carrier", "amphib")]   # equipment has its own list
    from piquet.cip import is_sports  # imported when called: defined later
    evs = [r for r in (PICTURE.get("index") or {}).values() if names & set((r.get("countries") or [])[:3]) and not is_sports(r)]
    evs.sort(key=lambda r: (LEVELS.index(r["level"]) if r.get("level") in LEVELS else 9, -(r.get("n_sources") or 0)))
    now = time.time()
    inc = [e for e in incidents_for([t["id"] for t in ths], now - 30 * 86400, now) if inside(e["lat"], e["lon"])]
    outline = [[[r[i] / sc, r[i + 1] / sc] for i in range(0, len(r), 2)] for r in rings] if at else None
    from piquet.balance import bal_card  # imported when called: defined later
    try:
        bal = bal_card(name)
    except Exception as e:
        log(f"map country: balance left out ({e})")
        bal = None
    # A tap inside a state or province Piquet keeps the outline of (the United States, Canada and seven more): the
    # state named, with what stands in it and the stories naming it, ahead of the country's own.
    st = map_state(at, geo, name, rows, full) if at else None
    try:
        own = own_forces(name)
    except Exception as e:
        log(f"map country: own forces left out ({e})")
        own = None
    return {"geo": geo, "name": name, "state": st, "theaters": ths, "command": com, "outline": outline, "agencies": agencies_in(names), "balance": bal, "own": own,
            "forces": [dep(x) for x in sorted(men, key=big)[:200 if full else 12]], "n_forces": len(men),
            "checks": [c for c in dep_checks_for(here) if c["status"] != "single"],
            "abroad": [dep(x) for x in sorted(abroad, key=big)[:200 if full else 8]], "n_abroad": len(abroad),
            # Equipment standing here, whoever owns it: a U.S. THAAD battery in South Korea, Ukraine's own Patriots.
            "gear": dep_gear([x for x in rows if x.get("where") in names or inside(x.get("lat"), x.get("lon"))]),
            "events": [{"id": r["id"], "headline": r["headline"], "level": r.get("level") or "", "n": r.get("n_sources") or 0} for r in evs[:8]], "n_events": len(evs),
            "incidents": {"n": len(inc), "kinds": dict(Counter(e["kind"] for e in inc)), "labels": {k: INCIDENT_LABELS.get(k, k) for k in {e["kind"] for e in inc}},
                          "recent": [{"id": e["id"], "ts": e["ts"], "place": e["place"], "headline": e["headline"], "kind": e["kind"], "url": e["url"], "src": e["src"]}
                                     for e in sorted(inc, key=lambda e: -e["ts"])[:300 if full else 5]]}}


def ucdp_ts(day):
    try:
        return datetime.strptime(day[:10], "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
    except (TypeError, ValueError):
        return 0


def map_text(m):
    """A map in words, for the Markdown and text exports."""
    keys = "; ".join(x["label"] + (f" {x['n']:,}" if isinstance(x.get("n"), int) else "") for x in m["legend"])
    return f"**Map: {m['title']}.** {keys}." + (f" Sources: {'; '.join(m['sources'])}." if m["sources"] else "") + (f" {m['asof']}." if m["asof"] else "")


def map_figure(m, cls="rmap"):
    return f"<figure class={cls}>{m['svg']}<figcaption>{m['html']}</figcaption></figure>"


def tmap_block(v, title=""):
    """A theater's or area command's map for a printed page, with its legend, sources and dates."""
    try:
        m = theater_map(v.get("src"), v.get("kind"), aspect=v.get("asp") or None)
    except LookupError:
        return ""
    if not m["svg"]:
        return ""
    return f"<div class='pt tmx'><div class=sh><h2>{html.escape(title or m['title'])}</h2></div>{map_figure(m)}</div>"


MAP_CSS = (".tml{margin:.8mm 0 0}.tml .dpg{margin:0;line-height:1.5}.tmk{display:inline-block;margin:0 3mm 0 0;white-space:nowrap}"
           ".tmk .dpk{display:inline-block;width:2.4mm;height:2.4mm;border-radius:50%;margin-right:.8mm;vertical-align:-.2mm}"
           ".tmk .dpk.sq{border-radius:0}.tmk .dpk.dm{transform:rotate(45deg);border-radius:0}.tmk .dpk.ring{box-sizing:border-box}"
           ".tms{margin:.4mm 0 0;font-size:.82em;color:#5B6576}.rmap{margin:0 0 1.2mm}.rmap svg{display:block;width:100%;height:auto;max-height:150mm}"
           ".tmx .rmap svg{max-height:calc(var(--bh,200mm) - 34mm)}.rmap figcaption{font-size:7pt}.map .sea{fill:#AAD3DF}.map .wn{fill:#1F4E79}.map .ld{fill:#E3E8EF;stroke:#9AA6B6;stroke-width:.6}.map .st{fill:none;stroke:#C2CAD5;stroke-width:.45}")


# What this file adds, for `from piquet.warroom import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
