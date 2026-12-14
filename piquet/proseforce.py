"""PROSE personnel claims: what a troop figure read from a sentence actually claims.

A figure is classed by its sentence before it can be shown: present (reported strength), planned or target, proposed,
denied, exercise, or partial (an increment or a unit, not the force's total). Only "reported" figures may stand as a
force's reported strength; the others print with their status, never as present troops. Baseline bounds only flag a
figure for review; they never make it true or false. Duplicate rows (same force, place, figure, basis) collapse to one.

Pure functions, so every rule has fixtures; Piquet's deployment code calls them."""
import re

DENY = re.compile(r"\b(?:den(?:y|ies|ied)|reject(?:s|ed)?|dismiss(?:es|ed)?|refut(?:es|ed)|not true|false|untrue|baseless|"
                  r"no plans? to|has no intention|ruled out|rules out)\b", re.I)
PLAN = re.compile(r"\b(?:will (?:send|deploy|station|move|dispatch|base)|plans? to|planned|planning|is to (?:send|deploy)|are to be|"
                  r"to be (?:deployed|stationed|sent|based)|is expected to|are expected to|would (?:send|deploy)|could (?:send|deploy)|"
                  r"intends? to|set to (?:send|deploy|arrive)|scheduled to|prepar(?:es|ing|ed) to (?:send|deploy|station|move|base)|"
                  r"next (?:year|month|spring|summer|autumn|fall|winter))\b", re.I)
TARGET = re.compile(r"\b(?:target(?:ed)?|goal|aim(?:s|ed)? (?:for|to)|end strength|full strength|when complete|once complete|"
                    r"eventually|up to [\d,]+ by|grow(?:ing)? to|build(?:ing)? up to|reach(?:ing)? [\d,]+ by|by (?:the end of )?20\d\d|by (?:early|late|mid-?)\s*20\d\d)\b", re.I)
PROPOSE = re.compile(r"\b(?:propos(?:ed|es|al)|offer(?:ed|s)?|floated|considering|weigh(?:s|ing)|mulls?|discuss(?:ed|ing)|"
                     r"request(?:ed|s)?|asked (?:for|allies)|appeal(?:ed)? (?:for|to)|reports? (?:say|said|claim)|reportedly)\b", re.I)
EXERCISE = re.compile(r"\b(?:exercises?|drills?|war ?games|manoeuvres|maneuvers|Zapad|Vostok|Kavkaz|Tsentr|BALTOPS|Defender)\b", re.I)
PARTIAL = re.compile(r"\b(?:additional|another|more|extra|reinforcements?|fresh|new (?:contingent|batch|rotation)|first (?:batch|group|contingent|wave)|"
                     r"(?:a|one|the) (?:battalion|brigade|regiment|company|unit|contingent|division|group) of|rotation of|"
                     r"sent (?:in )?(?:a further|more)|have been (?:sent|moved) to the front)\b", re.I)

STATUS_WORD = {"reported": "", "denied": "denied", "planned": "planned", "target": "target, not yet present",
               "proposed": "proposed or reported as requested", "exercise": "exercise", "partial": "an increment or unit, not the total",
               "review": "held for review"}


def claim_status(sentence):
    """(status, why) of a troop figure from its sentence. Denial outranks everything (a report that is denied is not
    a deployment); then exercise, target, plan, proposal, partial; else 'reported'."""
    s = sentence or ""
    if DENY.search(s):
        return "denied", "the sentence denies or rejects it"
    if EXERCISE.search(s):
        return "exercise", "the figure is for an exercise"
    if TARGET.search(s):
        return "target", "a target or end strength, not who is there"
    if PLAN.search(s):
        return "planned", "a plan or expectation, not who is there"
    if PROPOSE.search(s):
        return "proposed", "a proposal, request or unconfirmed report"
    if PARTIAL.search(s):
        return "partial", "an increment, unit or reinforcement, not the force's total"
    return "reported", ""


def at_war(force, where, wars):
    """Whether the force is a party to a war in that place (its whole strength there is never read from one sentence:
    a figure from news is a unit or partial)."""
    return any(force in (w.get("countries") or []) and where in (w.get("countries") or []) for w in wars or [])


def bounds_flag(count, baseline):
    """'review' when a reported figure is under a tenth or over ten times the force's last official count for the
    place, else ''. A flag holds the figure from print until a person reviews it; it is never a verdict."""
    if not baseline or not count:
        return ""
    r = count / baseline
    return "review" if r < 0.1 or r > 10 else ""


def classify(row, wars=(), baseline=None):
    """A deployment row with its status: {status, why, word}. row: {force, where, count, detail, official}."""
    if row.get("official"):
        return {"status": "official", "why": "", "word": ""}
    st, why = claim_status(row.get("detail") or "")
    if st == "reported" and at_war(row.get("force"), row.get("where"), wars):
        st, why = "partial", "the force is at war there: a figure from news is a unit, not its strength"
    if st == "reported" and bounds_flag(row.get("count") or 0, baseline):
        st, why = "review", f"far from the last official count ({baseline:,}) for the place: held for review"
    return {"status": st, "why": why, "word": STATUS_WORD.get(st, "")}


def dedupe(rows, key=lambda r: (r.get("force"), r.get("where"), r.get("count"), r.get("kind"), r.get("basis"))):
    """One row per force, place, figure, kind and basis (the newest kept); the others are listed as duplicates."""
    best, dup = {}, []
    for r in sorted(rows, key=lambda r: str(r.get("asof") or ""), reverse=True):
        k = key(r)
        if k in best:
            dup.append(r)
        else:
            best[k] = r
    return list(best.values()), dup


def overlap(rows):
    """Pairs of rows that may count the same people twice: a national contingent and a mission row naming that nation
    in the same place with the same figure. Returned for reconciliation, never summed."""
    out = []
    for a in rows:
        for b in rows:
            if a is b or a.get("where") != b.get("where") or not a.get("count") or a.get("count") != b.get("count"):
                continue
            if a.get("mission") and b.get("force") and b["force"] in (a.get("detail") or "") and not b.get("mission"):
                out.append((a, b))
    return out


def status_line(row, cls):
    """The printed line for a reported figure: '<force>: <figure> in <place> (<status>, <source>, <date>)'."""
    tail = ", ".join(x for x in (cls.get("word") or "reported", row.get("said_by") or row.get("src") or "", str(row.get("asof") or "")[:10]) if x)
    what = f"{row['count']:,} {row.get('noun') or 'troops'}" if row.get("count") else (row.get("what") or "troops")
    return f"{row.get('force')}: {what} in {row.get('where')} ({tail})"
