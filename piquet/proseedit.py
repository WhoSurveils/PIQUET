"""PROSE terminology, structure and editorial coherence (and).

one lexicon of the words PROSE must not use for what it counts (an IODA alert is not an outage; a report placed is
not a confirmed incident; a partnership is not an alliance), a lint over the drawn text, and structure rules (no
"1 entries", no "0 pages", no empty dividers, no promise of a section the book does not hold).
the bottom line leads with material developments independently reported (two outlets reporting it themselves,
or an official record), ranked by consequence, each with its source; collection counts follow under their own label;
a week with none says so.

Pure functions, so every rule has fixtures; the book and the machine-readable issue call them."""
import re

# (pattern, what to say instead, why). Matched on drawn text, case-insensitive.
LEXICON = [
    (re.compile(r"\boutage alerts?\b", re.I), "alerts", "IODA raises alerts; an outage is not confirmed by an alert"),
    (re.compile(r"\b(?:confirmed )?outages? (?:in|across) \d", re.I), "alerts in", "a count of IODA alerts, not of outages"),
    (re.compile(r"\b\d[\d,]* incidents\b", re.I), "reported events", "Piquet counts reports placed, not confirmed incidents"),
    (re.compile(r"\b(?:Quad|Five Eyes|AUKUS|BRICS|Nuclear 9|OPEC\+)\b[^.]{0,30}\balliance\b", re.I), "partnership or grouping",
     "an informal grouping or partnership, not a treaty alliance"),
    (re.compile(r"\bNuclear 9\b[^.]{0,20}\bmembers?\b", re.I), "nuclear-armed states", "an analytic grouping has no members"),
    (re.compile(r"\bfirst report(?:ed)? by\b|\boriginal report\b|\boriginated (?:at|with)\b", re.I), "earliest found",
     "the earliest report Piquet found is not shown to be the first published"),
    (re.compile(r"\bvetoe?s? (?:a |the )?procedural\b|\bprocedural (?:vote|motion)s? (?:was |were )?vetoed\b", re.I), "procedural votes cannot be vetoed",
     "UN Charter Art. 27(2): procedural matters pass with nine votes, no veto"),
]

PLURAL_NOUNS = ("entry", "page", "meeting", "report", "alert", "country", "event", "outlet", "member", "strike", "state")
_ONE_PL = re.compile(r"(?<![\d.,])\b1 (" + "|".join(n[:-1] + "ies" if n.endswith("y") else n + "s" for n in PLURAL_NOUNS) + r")\b")
_MANY_SG = re.compile(r"(?<![\d.,])\b(?:0|[2-9]|\d{2,}|\d{1,3}(?:,\d{3})+) (" + "|".join(PLURAL_NOUNS) + r")\b(?!-)")
_ZERO_PAGES = re.compile(r"\b0 pages?\b")
PROMISES = [(re.compile(r"data page for each country", re.I), "country"), (re.compile(r"\bcompanion\b", re.I), "companion")]


def lint(text):
    """[(rule, found, instead, why)] for one drawn text."""
    out = []
    for rx, instead, why in LEXICON:
        for m in rx.finditer(text or ""):
            out.append(("terminology", m.group(0), instead, why))
    for m in _ONE_PL.finditer(text or ""):
        out.append(("plural", m.group(0), "1 " + m.group(1)[:-3] + "y" if m.group(1).endswith("ies") else "1 " + m.group(1)[:-1], "one takes the singular"))
    for m in _MANY_SG.finditer(text or ""):
        out.append(("plural", m.group(0), None, "more than one (or none) takes the plural"))
    for m in _ZERO_PAGES.finditer(text or ""):
        out.append(("structure", m.group(0), "shared page", "an entry on a shared page has no page of its own, not zero"))
    return out


def structure_checks(pages, holds=()):
    """Problems across the issue's pages: a near-empty divider (a page of under twelve words and no map), a promise of
    a section the book does not hold (holds: the kinds of section present, such as 'country' or 'companion'), and each
    text the lint flags. pages: the issue's pages ({no, kind, texts, maps})."""
    out = []
    for p in pages:
        if p.get("kind") != "page":
            continue
        words = sum(len(t["t"].split()) for t in p.get("texts") or [])
        if words < 12 and not p.get("maps"):
            out.append({"page": p["no"], "check": "empty-divider", "words": words})
        for t in p.get("texts") or []:
            for rule, found, instead, why in lint(t["t"]):
                out.append({"page": p["no"], "check": f"lint-{rule}", "text": found, "instead": instead, "why": why})
            for rx, kind in PROMISES:
                if rx.search(t["t"]) and kind not in holds:
                    out.append({"page": p["no"], "check": "promise-absent", "text": t["t"][:120], "section": kind})
    return out


# ---------------------------------------------------------------- the bottom line from developments
def developments(events, min_indep=2, top=5):
    """The week's material developments for the bottom line: events in the week (not carried over) reported by at least
    min_indep outlets reporting it themselves, or by an official source, ranked by consequence then by how many
    reported it. events: [{headline, consequence, indep, official, member, source, url, place}]. Returns the lines'
    data, most consequential first; an empty list when none qualify (the bottom line then says so)."""
    ok = [e for e in events if e.get("member") != "carried-over" and ((e.get("indep") or 0) >= min_indep or e.get("official"))]
    ok.sort(key=lambda e: (-(e.get("consequence") or 0), -(e.get("indep") or 0)))
    return ok[:top]


def development_line(e):
    """'Headline (Place): reported independently by 5 outlets; Reuters.' with the source named."""
    how = "an official record" if e.get("official") else f"reported independently by {e.get('indep')} outlets"
    where = f" ({e['place']})" if e.get("place") else ""
    return f"{e['headline'].rstrip('.')}{where}: {how}; {e.get('source') or 'source in the events table'}."


NONE_LINE = ("No development this week was reported by two outlets independently or by an official record; "
             "the counts below are collection metrics only.")
