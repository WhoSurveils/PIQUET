"""PROSE IODA alert classes.

IODA's detectors raise alerts; an alert is not a confirmed outage. A set of alerts that start together, last the same
and score alike across unrelated places is more likely one artifact of measurement (a probing vantage point or a
telescope feed dropping) than many outages at once: it is classed "suspected artifact (correlated)" until IODA or
another source says otherwise, and printed as such or held, never as outages and never as a confirmed detector fault.

Pure functions, so every rule has fixtures; the theme page calls them."""

START_TOL = 15 * 60      # starts within 15 minutes of the set's first
DUR_TOL = 0.10           # durations within 10% of each other
SCORE_TOL = 0.10         # scores within 10% of each other
MIN_PLACES = 3           # at least three different countries


def _close(a, b, tol):
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-9)


def correlated(alerts, start_tol=START_TOL, dur_tol=DUR_TOL, score_tol=SCORE_TOL, min_places=MIN_PLACES):
    """Sets of alerts that look like one artifact: [[alert, ...], ...]. alerts: dicts with start, stop, score, country
    (and src). A set needs alerts in at least min_places different countries, each starting within start_tol of the
    set's first, lasting within dur_tol and scoring within score_tol of it. An alert belongs to one set at most."""
    used, sets = set(), []
    rows = sorted(range(len(alerts)), key=lambda i: alerts[i]["start"])
    for i in rows:
        if i in used:
            continue
        a = alerts[i]
        da = a["stop"] - a["start"]
        grp = [i]
        for j in rows:
            if j == i or j in used:
                continue
            b = alerts[j]
            if b["start"] - a["start"] > start_tol:
                break                    # sorted by start: every later one is further off
            if abs(b["start"] - a["start"]) <= start_tol and _close(b["stop"] - b["start"], da, dur_tol) and _close(b.get("score") or 0, a.get("score") or 0, score_tol):
                grp.append(j)
        if len({alerts[k]["country"] for k in grp}) >= min_places:
            used |= set(grp)
            sets.append([alerts[k] for k in grp])
    return sets


def classify(alerts, **kw):
    """Each alert with its class: 'alert' (independent) or 'suspected artifact (correlated)'. Returns (independent,
    suspected, sets)."""
    sets = correlated(alerts, **kw)
    sus = {id(a) for s in sets for a in s}
    for a in alerts:
        a["class"] = "suspected artifact (correlated)" if id(a) in sus else "alert"
    return [a for a in alerts if id(a) not in sus], [a for a in alerts if id(a) in sus], sets
