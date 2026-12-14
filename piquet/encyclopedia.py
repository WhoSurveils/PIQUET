"""The encyclopedia: each theater's infographic pages, built every week from the 7 days before and kept until the size limit (piquet/reports.py) reaches them unstarred.

A weekly edition is built Monday at 06:00 (local time) for Monday to Sunday of the week just ended, from what Piquet
already holds, so it uses no data: the theater's daily signals (signal_days), its events and placed incidents of the
week, and its figures to date (the baseline push's snapshot: costs, forces, casualties, Oryx losses, aid, spending).
A figure to date gets its change for the week from the edition before. Each edition is kept under
data/encyclopedia/<theater>/, with what it was built from, so an old edition always shows what was known then.
A page with too little data that week is left out of that edition, with the reason, never padded.

Part of intel.py's program: imported by it, after the baseline push."""
import json, math, os, re, threading, time, traceback
from datetime import datetime, timedelta
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.signals import sig_series, SIG_LABEL as _SIG_LABEL, SIGNALS  # noqa: F401
from piquet.gfxpush import gp_snapshot, gp_actors, gp_began  # noqa: F401

_SHARED = set(globals())
# V7: a toll in the book is the deaths in the reports Piquet read, never a full count, and says so wherever it prints.
SIG_LABEL = dict(_SIG_LABEL, killed=("Killed in the reports Piquet read",) + tuple(_SIG_LABEL["killed"][1:]))

# ================================================================ encyclopedia: editions and their store
ENC_DIR = os.path.join(DATA, "encyclopedia")
ENC_HOUR = 6                 # the weekly edition is built Monday at this hour, local time
ENC_EVENTS = 12              # the week's main events kept with an edition
ENC_INCIDENTS = 600          # placed incidents kept with an edition, for its map
ENC = {"run": False, "step": "", "lock": threading.Lock()}

# The pages, in order: (key, title). What each needs is in enc_pages.
ENC_PAGES = [("numbers", "This week in numbers"), ("actors", "The actors"), ("road", "The road to here"),
             ("forces", "Forces compared"), ("encounters", "Close encounters"), ("encounters2", "Close encounters: by sea and by pair"), ("equipment", "Equipment: lost, sent, used"), ("map", "The map of the week"),
             ("sites", "Sites struck"), ("twin", "The week and the last 48 hours"),
             ("toll", "The toll"), ("cost", "Cost and support"), ("watch", "Watch next week")]
# The signals the cover leads with, in this order, when the theater has them.
ENC_LEAD = ["events", "strikes", "killed", "civ", "drones", "missiles", "ground_gain", "ground_loss", "pla_air", "pla_ships",
            "pla_crossed", "ships", "fires", "ioda", "air_key", "unsc"]


def enc_week(ts=None, back=1):
    """(id, start, end) of a Monday-to-Sunday week: back=1 the week just ended before ts, 0 the week ts is in."""
    d = datetime.fromtimestamp(ts or time.time(), TZ)
    mon = (d - timedelta(days=d.weekday() + 7 * back)).replace(hour=0, minute=0, second=0, microsecond=0)
    nxt = mon + timedelta(days=7)
    y, w, _ = mon.isocalendar()
    return f"{y}-W{w:02d}", mon.timestamp(), nxt.timestamp()


def enc_label(start, end):
    a, b = datetime.fromtimestamp(start, TZ), datetime.fromtimestamp(end - 1, TZ)
    y, w, _ = a.isocalendar()
    span = f"{a:%-d} to {b:%-d %b}" if a.month == b.month else f"{a:%-d %b} to {b:%-d %b}"
    return f"Week {w}, {y} ({span})"


def enc_signals(tid, start, end):
    """{signal: {week, prev, days, daily}}: the week's daily values summed, against the 7 days before. days is how many
    of the week's days the sources hold (a day Piquet was off is missing, not quiet). tid may be a list of theaters
    (a command's), each event counted once."""
    ser = sig_series(list(tid) if isinstance(tid, (list, tuple)) else [tid], end)
    wk = [(datetime.fromtimestamp(start, TZ).date() + timedelta(days=i)).isoformat() for i in range(7)]
    pv = [(datetime.fromtimestamp(start, TZ).date() - timedelta(days=7 - i)).isoformat() for i in range(7)]
    out = {}
    for k, s in ser.items():
        held = s["days"]
        daily = [held.get(d) for d in wk]
        if not any(v is not None for v in daily):
            continue
        prev = [held.get(d) for d in pv if d in held]
        out[k] = {"week": round(sum(v for v in daily if v), 1), "prev": round(sum(prev), 1) if prev else None, "prev_days": len(prev),
                  "days": sum(1 for v in daily if v is not None), "daily": daily}
    return out


def enc_headline_url(headline, urls):
    """The report the event's headline is taken from: the link whose path shares the most of the headline's words (a
    story's first report often has another headline), else the first report."""
    words = {w for w in re.findall(r"[a-z]{4,}", (headline or "").lower())}
    best, hits = (urls or [""])[0], 0
    for u in urls or []:
        n = len(words & set(re.findall(r"[a-z]{4,}", re.sub(r"^https?://[^/]+", "", str(u).lower()))))
        if n > hits:
            best, hits = u, n
    return best


def enc_headline_pick(headline, urls):
    """(headline, link) printed for an event: the report whose own headline is the event's, when Piquet holds it; else
    the report the link guess picks, with that report's own headline when held, so the words printed are the linked
    report's own."""
    urls = [u for u in urls or [] if u]
    if not urls:
        return headline, ""
    norm = lambda t: " ".join(re.findall(r"[a-z0-9]+", (t or "").lower()))
    try:
        q = ",".join("?" * len(urls[:50]))
        titles = dict(db().execute(f"SELECT url, title FROM articles WHERE url IN ({q})", urls[:50]).fetchall())
    except Exception:
        titles = {}
    for u in urls:
        if titles.get(u) and norm(titles[u]) == norm(headline):
            return headline, u
    u = enc_headline_url(headline, urls)
    return (titles.get(u) or headline), u


def enc_events(tid, start, end):
    """The week's main events, the most reported first."""
    rows, seen = [], set()
    for eid, ts, d in db().execute("SELECT eid, ts, data FROM battle WHERE theater=? AND ts >= ? AND ts < ?", (tid, start, end)).fetchall():
        if eid in seen:
            continue
        seen.add(eid)
        x = json.loads(d)
        if x.get("head_url"):
            head, url = x.get("headline") or "", x["head_url"]
        else:
            head, url = enc_headline_pick(x.get("headline") or "", x.get("urls") or [])
        rows.append({"id": eid, "ts": ts, "headline": head[:200], "reports": x.get("n_reports", 0), "head_own": bool(x.get("head_url")),
                     "url": url, "killed": x.get("killed", 0), "strikes": bool(x.get("strikes")),
                     "civ": bool(x.get("civ")), "drones": x.get("drones", 0), "missiles": x.get("missiles", 0)})
    rows.sort(key=lambda e: (-e["reports"], -e["ts"]))
    return rows[:ENC_EVENTS], len(rows)


def enc_incidents(tid, start, end):
    """The week's placed incidents (for the map of the week) and their count by kind."""
    if withheld("attacks"):
        return [], {}
    rows = db().execute("SELECT id, kind, lat, lon, ts, headline, url, place, src FROM incidents WHERE theater=? AND ts >= ? AND ts < ? ORDER BY ts",
                        (tid, start, end)).fetchall()
    kinds = {}
    for r in rows:
        kinds[r[1]] = kinds.get(r[1], 0) + 1
    keep = [{"id": i, "kind": k, "lat": la, "lon": lo, "ts": ts, "headline": (h or "")[:200], "url": u or "", "place": p or "", "src": s or ""}
            for i, k, la, lo, ts, h, u, p, s in rows[-ENC_INCIDENTS:]]
    return keep, kinds


# ================================================================ encyclopedia: what each page needs, all from Piquet's own data
# Nothing here is written for a page by hand at build time: the history is history.json (kept by hand, every entry with
# its sources), the forces are holdings.json (copied by hand from published tables, every figure linked), the strikes
# are the week's incidents placed at a named place, their side and reach worked out by fixed rules below.
ENC_STRIKE_KINDS = ("drone", "missile", "strike", "naval", "airspace")
# A headline that reports an attack, not a story about weapons or talks that happens to name a place.
ENC_ATTACK_RX = re.compile(r"\b(strikes?|struck|attack(?:s|ed)?|hits?|kill(?:s|ed)?|injur(?:es|ed|ing)|wound(?:s|ed)|blasts?|explosions?|"
                           r"shell(?:s|ed|ing)|bomb(?:s|ed|ing)|shot down|sparks? fire|set (?:on )?fire|ablaze|downs?)\b", re.I)
ENC_WEAPON = r"(?:\w+\s+){0,2}(?:drones?|missiles?|strikes?|attacks?|shelling|rockets?|bombs?|forces?|troops?)"
# A current count drops an old one drawn with the same icon (fire support over self-propelled artillery, fighters over
# combat-capable aircraft, destroyers and frigates over "naval ships").
ENC_FORCE_KEYS = [("personnel:active", "person"), ("personnel:reserve", "person"), ("tanks", "tank"), ("firesup", "artillery"),
                  ("spa", "artillery"), ("ftr", "jet"), ("fga", "jet"), ("cbt", "jet"), ("destroyer", "ship"), ("frigate", "ship"),
                  ("ssk", "submarine"), ("sub", "submarine"), ("ships", "ship")]


def enc_history(tid):
    """history.json's eras and entries for a theater, each entry with its sources: {} when none are kept."""
    try:
        with open(fact_path("history.json"), encoding="utf-8") as f:
            H = json.load(f)
    except (OSError, ValueError):
        return {}
    return (H.get("theaters") or {}).get(tid) or {}


def country_at(lat, lon, names=None):
    """The country whose outline holds the point (Natural Earth, as Piquet's maps draw it), among names if given."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    try:
        L = geo_shapes("countries")
    except Exception:
        return ""
    sc = L["scale"]
    x, y = lon * sc, lat * sc
    for fname, _, rings in L["features"]:
        if names and fname not in names:
            continue
        inside = False
        for ring in rings:
            xs, ys = ring[0::2], ring[1::2]
            if not (min(xs) <= x <= max(xs) and min(ys) <= y <= max(ys)):
                continue
            n = len(xs)
            for i in range(n):
                x1, y1, x2, y2 = xs[i], ys[i], xs[i - 1], ys[i - 1]
                if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                    inside = not inside
        if inside:
            return fname
    return ""


def enc_side(t, headline, place_country):
    """Which side struck, by fixed rules: a side's word right before the weapon ("Ukrainian drone", "Russian FPV
    drone strike"), else a side's word before a striking verb ("Moscow strikes"), else the side that is not the
    country the strike landed in. "" when none applies."""
    sides = t.get("sides") or {}
    for side, words in sides.items():
        rx = r"\b(?:" + "|".join(re.escape(w) for w in [side] + list(words or [])) + r")(?:'s)?\s+" + ENC_WEAPON + r"\b"
        if re.search(rx, headline, re.I):
            return side
    for side, words in sides.items():
        rx = r"\b(?:" + "|".join(re.escape(w) for w in [side] + list(words or [])) + r")\s+(?:strikes|attacks|hits|shells|bombs|pounds)\b"
        if re.search(rx, headline, re.I):
            return side
    # Landed in one side's country: the other side struck it.
    for side, words in sides.items():
        if place_country and place_country in [side] + list(words or []):
            others = [s for s in sides if s != side]
            return others[0] if len(others) == 1 else ""
    return ""


def enc_km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    return 6371 * math.acos(min(1, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(math.radians(b[1] - a[1]))))


def enc_strikes(t, start, end):
    """The week's strikes at a named place: kind, place, side, distance from the front, its report. From the week's
    incidents and its war events alike (a strike deep in Russia may never have been an incident), each placed again
    with today's rules from its headline and its article's opening; a story placed only at a country's middle, or one
    whose headline reports no attack, is left out; one place a day, once."""
    ref = t.get("front_ref") or {}
    box = theater_box("w", t["id"], [t])
    c = db()
    if withheld("attacks"):
        return []
    cand = [(ts, h, u, kind, place) for kind, ts, h, u, place in c.execute(
        "SELECT kind, ts, headline, url, place FROM incidents WHERE theater=? AND ts >= ? AND ts < ? ORDER BY ts", (t["id"], start, end)).fetchall()]
    for eid, ts, d in c.execute("SELECT eid, ts, data FROM battle WHERE theater=? AND ts >= ? AND ts < ? ORDER BY ts", (t["id"], start, end)).fetchall():
        x = json.loads(d)
        cand.append((ts, x.get("headline") or "", (x.get("urls") or [""])[0], incident_kind(x.get("headline") or ""), ""))
    out, seen = [], set()
    owned = {c for x in load_theaters() for c in x["countries"]}
    for ts, h, u, kind, stored in sorted(cand, key=lambda r: r[0]):
        if kind not in ENC_STRIKE_KINDS or not ENC_ATTACK_RX.search(h or "") or INCIDENT_RETRO.search(h or "") or incident_unreal(h) \
                or not battle_belongs(t, h, owned):
            continue
        art = c.execute("SELECT COALESCE(descr, ''), COALESCE(lede, '') FROM articles WHERE url=? OR title=? LIMIT 1", (u or "", h or "")).fetchone()
        r = {"headline": h or "", "members": [{"lede": " ".join(art) if art else ""}], "countries": list(t.get("countries") or [])}
        got = incident_place(r, t, box)
        if got and got[3]:
            la, lo, place = got[0], got[1], got[2]
        elif stored and not stored.endswith("*") and stored in conflicts_extra()["places"]:
            (la, lo), place = conflicts_extra()["places"][stored], stored
        else:
            continue
        day = datetime.fromtimestamp(ts, TZ).date().isoformat()
        if (place, day) in seen:
            continue
        seen.add((place, day))
        pc = country_at(la, lo, set(t.get("countries") or []) | set(t.get("near") or []))
        out.append({"kind": kind, "lat": la, "lon": lo, "ts": ts, "day": day, "place": place, "country": pc,
                    "side": enc_side(t, h or "", pc), "headline": (h or "")[:200], "url": u or "",
                    "km": round(enc_km((ref["lat"], ref["lon"]), (la, lo))) if ref.get("lat") is not None else None})
    return out


# What the theater map pages read (piquet/encpages.py: lay_theater_callouts, lay_sites_struck, lay_twin_48h): ACLED's events in the span (drawn only as
# dots and counts, its notes never printed), the infrastructure sites S2's CIP layers hold that the span's attacks hit
# (a site counts as hit when an attack within ENC_SITE_KM names its kind), and the military bases in the frame.
ENC_SITE_KM = 8
ENC_RISK_KM = 40
ENC_MAP_MAX = 1500
ENC_SITE_KINDS = (("Port/Harbor", r"\bport|harbou?r|dock|pier|terminal"), ("Petroluem Facility", r"oil|refiner|petrol|fuel|gas|depot|tank farm"),
                  ("Petroleum Facility", r"oil|refiner|petrol|fuel|gas|depot|tank farm"), ("Petroleum/Gas/Oil", r"oil|refiner|petrol|fuel|gas|depot|pipeline"),
                  ("Offshore Oil Rig", r"\brig\b|platform|offshore|oil field|oilfield"), ("Desalination Plant", r"desalin|water"),
                  ("Hydro Dam", r"\bdam\b|hydro|reservoir"), ("Telecoms Facility", r"telecom|tower|antenna|communication"),
                  ("Nuclear Facility", r"nuclear|reactor|enrich"), ("Government Facility", r"ministry|government|headquarters|parliament|palace"),
                  ("Airbase", r"air ?base|airfield|airport|air field|aerodrome"), ("Naval Base", r"naval|navy|fleet|port"))
ENC_BASE_TYPES = ("Airbase", "Military Base", "Naval Base", "Main Operating Base", "Forward Operating Base")
ENC_INTERCEPT_RX = re.compile(r"\b(intercept(?:s|ed|ion)?|shot down|downed|repel(?:led|s)?|thwart(?:ed|s)?|destroyed (?:\d+ |several |all )?(?:drones?|missiles?))\b", re.I)


def enc_mapdata(t, start, end, strikes, box=None):
    """{"acled": {"pts": [[lat, lon, day, cat, fatalities]], "counts", "lo", "hi"}, "sites": [...], "bases": [...]}
    for a theater's span. Empty parts when ACLED or the CIP layers have nothing kept for it."""
    from piquet.acled import acled_events, acled_counts  # imported when called: defined later
    from piquet.cip import cip_data
    box = box or theater_box("w", t["id"], [t])
    lo, hi = (datetime.fromtimestamp(start, TZ).date().isoformat(), datetime.fromtimestamp(end - 1, TZ).date().isoformat())
    out = {"acled": {}, "sites": [], "bases": []}
    try:
        evs = acled_events(list(t.get("countries") or []) or None, lo, hi, box=list(box), limit=20000)
    except Exception:
        evs = []
    if evs:
        out["acled"] = {"pts": [[round(e["lat"], 3), round(e["lon"], 3), e["day"], e["cat"], e["fat"] or 0] for e in evs[:ENC_MAP_MAX]],
                        "counts": acled_counts(evs), "lo": min(e["day"] for e in evs), "hi": max(e["day"] for e in evs), "n": len(evs)}
    try:
        cip = cip_data() or {}
    except Exception:
        cip = {}
    inside = lambda la, lo_: box[0] <= lo_ <= box[2] and box[1] <= la <= box[3]
    seen, sites = set(), []
    for x in cip.get("sites") or []:
        if x.get("lat") is None or not inside(x["lat"], x["lon"]) or (x["name"], x["type"]) in seen:
            continue
        seen.add((x["name"], x["type"]))
        sites.append(x)
    attacks = [(s["lat"], s["lon"], s["headline"], s["day"], s.get("url", ""), "piquet") for s in strikes]
    attacks += [(e["lat"], e["lon"], e["notes"] or "", e["day"], "", "acled") for e in evs if e["cat"] in ("air", "drone", "shelling", "explosive")]
    kinds = dict(ENC_SITE_KINDS)
    hit = {}
    for x in sites:
        rx = kinds.get(x["type"])
        if not rx:
            continue
        for la, lo_, text, day, url, via in attacks:
            if enc_km((x["lat"], x["lon"]), (la, lo_)) <= ENC_SITE_KM and re.search(rx, text or "", re.I):
                h = hit.setdefault((x["name"], x["type"]), {"name": x["name"], "type": x["type"], "layer": x["layer"], "lat": x["lat"], "lon": x["lon"],
                                                            "impact": 0, "intercepted": 0, "days": [], "reports": []})
                h["intercepted" if ENC_INTERCEPT_RX.search(text or "") else "impact"] += 1
                h["days"] = sorted(set(h["days"]) | {day})
                if via == "piquet" and len(h["reports"]) < 3:
                    h["reports"].append({"headline": text[:200], "url": url, "day": day})
    out["sites"] = sorted(hit.values(), key=lambda h: -(h["impact"] + h["intercepted"]))[:12]
    risk = []
    for x in sites:
        if (x["name"], x["type"]) in hit or x["type"] not in kinds:
            continue
        d = min((enc_km((x["lat"], x["lon"]), (h["lat"], h["lon"])) for h in out["sites"] if h["type"] == x["type"]), default=None)
        if d is not None and d <= ENC_RISK_KM:
            risk.append((d, {"name": x["name"], "type": x["type"], "layer": x["layer"], "lat": x["lat"], "lon": x["lon"], "risk": True}))
    out["sites"] += [r for _, r in sorted(risk, key=lambda r: r[0])[:6]]
    out["bases"] = [{"name": x["name"], "type": x["type"], "lat": x["lat"], "lon": x["lon"]} for x in sites if x["type"] in ENC_BASE_TYPES][:40]
    out["cip_at"] = cip.get("at")
    return out


# The map pages' kinds of event: Piquet's own incident kinds, with its colours; ACLED's events sorted into them.
ENC_CATS = (("strike", "Strikes and shelling", "#C62828"), ("missile", "Missile attacks", "#7B1FA2"), ("drone", "Drone attacks", "#F28C28"),
            ("clash", "Clashes", "#1F5FBF"), ("civ", "Hitting civilians", "#4E342E"), ("naval", "At sea", "#00838F"),
            ("airspace", "Airspace", "#5E6894"), ("other", "Other events", "#9A9A9A"))
ENC_KIND_CAT = {"drone": "drone", "missile": "missile", "strike": "strike", "clash": "clash", "naval": "naval", "airspace": "airspace", "exercise": "other"}
ENC_ACLED_CAT = {"battles": "clash", "air": "strike", "drone": "drone", "shelling": "strike", "explosive": "strike", "civilians": "civ",
                 "protest": "other", "strategic": "other"}


def enc_located(ed):
    """Every located event an edition holds, each once: {lat, lon, day, cat, fat, via, place, text, url}. ACLED's
    events where kept (shown only as dots and counts), then Piquet's placed strikes and incidents."""
    out = [{"lat": p[0], "lon": p[1], "day": p[2], "cat": ENC_ACLED_CAT.get(p[3], "other"), "fat": p[4], "via": "acled", "place": "", "text": "", "url": ""}
           for p in ((ed.get("mapdata") or {}).get("acled") or {}).get("pts") or []]
    seen = set()
    for s in ed.get("strikes") or []:
        seen.add((s["headline"], s["day"]))
        out.append({"lat": s["lat"], "lon": s["lon"], "day": s["day"], "cat": ENC_KIND_CAT.get(s["kind"], "strike"), "fat": 0, "via": "piquet",
                    "place": s["place"], "text": s["headline"], "url": s.get("url", "")})
    for i in ed.get("incidents") or []:
        if i.get("lat") is None or (i.get("place") or "").endswith("*"):    # placed only roughly (a country's middle): left off the maps
            continue
        day = datetime.fromtimestamp(i["ts"], TZ).date().isoformat()
        if (i["headline"], day) in seen:
            continue
        seen.add((i["headline"], day))
        out.append({"lat": i["lat"], "lon": i["lon"], "day": day, "cat": ENC_KIND_CAT.get(i["kind"], "other"), "fat": 0, "via": "piquet",
                    "place": (i.get("place") or "").rstrip("*"), "text": i["headline"], "url": i.get("url", "")})
    return out


ENC_TWIN_KM = 150


def enc_twin_split(ed):
    """(every located event, those of the last 48 hours held, the last day held) of an edition."""
    pts = enc_located(ed)
    if not pts:
        return [], [], ""
    last = max(p["day"] for p in pts)
    cut = (datetime.fromisoformat(last) - timedelta(days=1)).date().isoformat()
    return pts, [p for p in pts if p["day"] >= cut], last


def enc_twin_differs(ed):
    """Whether the last 48 hours differ from the whole span: a different leading kind of event, or their middle more
    than ENC_TWIN_KM from the span's. Needs 3 events in the 48 hours and twice that in the span."""
    pts, last2, _ = enc_twin_split(ed)
    if len(last2) < 3 or len(pts) < 6 or len(last2) == len(pts):
        return False
    top = lambda xs: max(sorted({p["cat"] for p in xs}), key=lambda c: sum(1 for p in xs if p["cat"] == c))
    mid = lambda xs: (sum(p["lat"] for p in xs) / len(xs), sum(p["lon"] for p in xs) / len(xs))
    return top(last2) != top(pts) or enc_km(mid(last2), mid(pts)) > ENC_TWIN_KM


def enc_mapdata_merge(weeks):
    """A month's map data from its weeks': every week's ACLED points (each day once), the sites hit summed."""
    pts, days, sites, counts = [], set(), {}, {}
    for w in weeks:
        a = (w.get("mapdata") or {}).get("acled") or {}
        new = [p for p in a.get("pts") or [] if p[2] not in days]
        days |= {p[2] for p in new}
        pts += new
        for x in (w.get("mapdata") or {}).get("sites") or []:
            k = (x["name"], x["type"])
            if x.get("risk"):
                sites.setdefault(k, dict(x))
                continue
            h = sites.get(k)
            if not h or h.get("risk"):
                sites[k] = dict(x, days=list(x.get("days") or []), reports=list(x.get("reports") or []))
                continue
            h["impact"] += x.get("impact", 0)
            h["intercepted"] += x.get("intercepted", 0)
            h["days"] = sorted(set(h["days"]) | set(x.get("days") or []))
            h["reports"] = (h["reports"] + list(x.get("reports") or []))[:3]
    out = {"acled": {}, "sites": sorted(sites.values(), key=lambda h: (bool(h.get("risk")), -(h.get("impact", 0) + h.get("intercepted", 0)))),
           "bases": ((weeks[-1].get("mapdata") or {}).get("bases") or []) if weeks else []}
    if pts:
        by = {}
        for p in pts:
            by[p[3]] = by.get(p[3], 0) + 1
        out["acled"] = {"pts": pts[:ENC_MAP_MAX * 2], "counts": {"by": by, "total": len(pts), "fatalities": sum(p[4] for p in pts)},
                        "lo": min(p[2] for p in pts), "hi": max(p[2] for p in pts), "n": len(pts)}
    return out


def enc_forces(actors):
    """Each actor's holdings, as holdings.json keeps them, its personnel from forces.json while current (every figure
    with its source and where in it to look; personnel with its as-of date and tier). A personnel figure from anywhere
    else is left out."""
    from piquet.balance import hold_figure  # imported when called: defined later
    out = {}
    for c in actors:
        rows = []
        for key, icon in ENC_FORCE_KEYS:
            f = hold_figure(c, key)
            if key.startswith("personnel:") and f and not f.get("forces"):
                continue                                     # personnel only from forces.json (or a NATO member's own report)
            if f and f["value"] is not None:                 # a total no source publishes is left out
                rows.append({"key": key, "icon": icon, "label": f["label"], "value": f["value"], "text": f["text"], "year": f["year"],
                             "age": f.get("age"), "old": bool(f.get("old")), "published": f.get("published") or "",
                             "url": f["proof"]["url"], "how": f["proof"]["how"], "as_of": f.get("as_of", ""), "tier": f.get("tier", "")})
        cur = {r["icon"] for r in rows if not r["old"]}
        rows = [r for r in rows if not (r["old"] and r["icon"] in cur)]
        if rows:
            out[c] = rows
    return out


def enc_forces_dated(rows):
    """When a set of holdings counts were measured, in one sentence, old ones said so: "Counts of 2022 and 2023, 3 to 4
    years old, the newest Piquet holds." Rows kept before A6 carry only their year. Personnel from forces.json is
    dated by its as-of day instead, in a sentence after."""
    pers = sorted({r["as_of"] for r in rows if r.get("as_of")})
    tail = (f" Personnel as of {', '.join(pers[:-1])} and {pers[-1]}." if len(pers) > 1 else f" Personnel as of {pers[0]}.") if pers else ""
    yrs = sorted({int(r["year"]) for r in rows if str(r.get("year") or "").isdigit() and not r.get("as_of")})
    if not yrs:
        return tail.strip()
    return enc_forces_years(yrs) + tail


def enc_forces_years(yrs):
    from piquet.balance import HOLD_OLD, hold_age  # imported when called: defined later
    ages = sorted({hold_age(y) for y in yrs})
    when = f"{yrs[0]}" if len(yrs) == 1 else f"{', '.join(map(str, yrs[:-1]))} and {yrs[-1]}"
    if ages[-1] is not None and ages[0] > HOLD_OLD:
        old = f"{ages[0]} years old" if len(ages) == 1 else f"{ages[0]} to {ages[-1]} years old"
        return f"Counts of {when}, {old}, the newest Piquet holds; inventories, not readiness."
    if ages[-1] is not None and ages[-1] > HOLD_OLD:
        return f"Counts of {when}; those of {', '.join(str(y) for y in yrs if hold_age(y) > HOLD_OLD)} are over {HOLD_OLD} years old; inventories, not readiness."
    return f"Counts of {when}; inventories, not readiness."


def enc_pla(start, end):
    """Taiwan MND's daily reports for the week: each day's PLA counts as reported the next morning, with its link."""
    c = db()
    if not c.execute("SELECT name FROM sqlite_master WHERE name='pla_tw'").fetchone():
        return []
    out = []
    for i in range(7):
        act = datetime.fromtimestamp(start, TZ).date() + timedelta(days=i)
        rep = (act + timedelta(days=1)).isoformat()
        r = c.execute("SELECT aircraft, crossed, ships, official, url, zones FROM pla_tw WHERE day=?", (rep,)).fetchone()
        out.append({"day": act.isoformat(), "report": rep, "aircraft": r[0], "crossed": r[1], "ships": r[2], "official": r[3], "url": r[4],
                    "zones": [z for z in re.findall(r"northern|central|southwestern|eastern", (r[5] or "").lower())]} if r
                   else {"day": act.isoformat(), "report": rep})
    return out


def enc_js(start, end):
    """Japan Joint Staff's releases on Chinese forces in the week, each with its PDF."""
    c = db()
    if not c.execute("SELECT name FROM sqlite_master WHERE name='pla_js'").fetchone():
        return []
    a, b = datetime.fromtimestamp(start, TZ).date().isoformat(), datetime.fromtimestamp(end - 1, TZ).date().isoformat()
    return [{"day": d, "title": en or t, "url": u} for d, en, t, u in c.execute(
        "SELECT day, en, title, url FROM pla_js WHERE who LIKE '%Chinese%' AND day BETWEEN ? AND ? ORDER BY day", (a, b)).fetchall()]


# A headline giving a running total in the present perfect ("Russian forces have killed 120 clergy"): a tally over the
# war, not one event's dead.
ENC_PERFECT_RX = re.compile(r"\b(?:ha(?:s|ve)|had)\s+(?:now\s+)?(?:killed|lost)\b", re.I)


def enc_toll(t, start, end):
    """The week's dead and hurt, read again now from each event's own reports (the counts kept with an event were made
    when it was first read, and an old reading can be wrong: one story was once read as 74 dead). An event whose reports
    are no longer held, whose headline gives a running total, an epidemic's or a disaster's toll, or more than one event
    plausibly gives, is left out. {days: [{day, killed, wounded, events}], events: [the events with dead or hurt, most
    dead first], left_out: [events left out, with why]}."""
    c = db()
    days = {(datetime.fromtimestamp(start, TZ).date() + timedelta(days=i)).isoformat(): {"killed": 0, "wounded": 0, "events": []} for i in range(7)}
    if withheld("tolls"):
        return {"days": [{"day": dd, **v} for dd, v in days.items()], "events": [], "left_out": [], "withheld": withheld("tolls")}
    evs, out = [], []
    rows = [(eid, ts, json.loads(d)) for eid, ts, d in c.execute("SELECT eid, ts, data FROM battle WHERE theater=? AND ts >= ? AND ts < ? ORDER BY ts",
                                                                (t["id"], start, end)).fetchall()]
    # A placed incident no war event covers (a strike deep in Russia may never have become one) is read too, from its own report.
    seen_u = {u for _, _, x in rows for u in x.get("urls") or []}
    seen_h = {" ".join(re.findall(r"[a-z]+", enc_headline(x.get("headline") or "").lower())[:6]) for _, _, x in rows}
    for iid, ts, h, u in c.execute("SELECT id, ts, headline, url FROM incidents WHERE theater=? AND ts >= ? AND ts < ? AND COALESCE(url, '') != '' ORDER BY ts",
                                   (t["id"], start, end)).fetchall():
        key = " ".join(re.findall(r"[a-z]+", enc_headline(h or "").lower())[:6])
        if u in seen_u or key in seen_h:
            continue
        seen_u.add(u)
        seen_h.add(key)
        rows.append((f"i{iid}", ts, {"headline": h or "", "urls": [u], "n_reports": 1}))
    owned = {c for x in load_theaters() for c in x["countries"]}
    for eid, ts, x in rows:
        h = enc_headline(x.get("headline") or "")
        if not battle_belongs(t, h, owned):
            out.append({"headline": h, "url": (x.get("urls") or [""])[0], "why": "mainly another theater's: kept here before the 22 Nov rules"})
            continue
        urls = (x.get("urls") or [])[:30]
        per, said, text, dated = [], [], [h], []
        for u in urls:
            r = c.execute("SELECT title, COALESCE(lede, ''), published FROM articles WHERE url=? LIMIT 1", (u,)).fetchone()
            if r:
                per.append(battle_report(r[0] or "", r[1] or ""))
                said.append((enc_headline(r[0] or ""), u))
                dated.append(((r[0] or "") + ". " + (r[1] or ""), r[2]))
                if len(text) < 8:
                    text += [r[0] or "", (r[1] or "")[:400]]
        if not per:
            if x.get("killed") or x.get("wounded"):
                out.append({"headline": h, "url": (urls or [""])[0], "why": "its reports are no longer held, so the count cannot be read again"})
            continue
        k, w = consensus([p["killed"] for p in per]), consensus([p["wounded"] for p in per])
        if not (k or w):
            continue
        why = "a running total, not one event's" if ENC_PERFECT_RX.search(h) and max(k, w) >= 10 else \
              "an epidemic's or a disaster's toll" if not_war_toll(h) else \
              "an accident, not an attack" if mishap(h) else \
              "more than one event plausibly gives" if k > EVENT_CAP["killed"] or w > EVENT_CAP["wounded"] else ""
        # The day its reports say it happened, not the day Piquet read it (F05: Oct. 29's dead read on 13 Nov).
        when = event_ts(dated, ts)
        if not why and not (start <= when < end):
            why = f"happened on {datetime.fromtimestamp(when, TZ):%a %-d %b}, outside the {'week' if end - start <= 8 * 86400 else 'period'}"
        if why:
            out.append({"headline": h, "url": (urls or [""])[0], "killed": k, "wounded": w, "why": why})
            continue
        ts = when
        day = datetime.fromtimestamp(ts, TZ).date().isoformat()
        # The report that gives the count, by its own headline: an event's headline can be another of its stories.
        j = next((i for i, p in enumerate(per) if p["killed"] == k and p["wounded"] == w), next((i for i, p in enumerate(per) if p["killed"] == k), 0))
        e = {"id": eid, "ts": ts, "day": day, "headline": said[j][0] or h, "event": h, "killed": k, "wounded": w, "reports": x.get("n_reports", 0),
             "url": said[j][1], "read": len(per), "text": " ".join(text)}
        evs.append(e)
    # One incident, one count: events that are one incident told twice give a range, never a sum (toll_incidents).
    incs = []
    for inc in toll_incidents(evs):
        es = sorted(inc["events"], key=lambda e: (-e["reports"], e["ts"]))
        lead = es[0]
        day = datetime.fromtimestamp(inc["ts"], TZ).date().isoformat()
        i = dict({k: v for k, v in lead.items() if k != "text"}, day=day, ts=inc["ts"], killed=inc["killed"][0], killed_hi=inc["killed"][1],
                 wounded=inc["wounded"][0], wounded_hi=inc["wounded"][1], reports=sum(e["reports"] for e in es),
                 also=[{"headline": e["headline"], "url": e["url"], "killed": e["killed"], "wounded": e["wounded"]} for e in es[1:]],
                 copies=[{"headline": e["headline"], "url": e["url"], "killed": e["killed"], "wounded": e["wounded"]} for e in inc["copies"]])
        incs.append(i)
        if day in days:
            days[day]["killed"] += i["killed"]
            days[day]["wounded"] += i["wounded"]
            days[day]["killed_hi"] = days[day].get("killed_hi", 0) + i["killed_hi"] + sum(c["killed"] for c in i["copies"])
            days[day]["wounded_hi"] = days[day].get("wounded_hi", 0) + i["wounded_hi"] + sum(c["wounded"] for c in i["copies"])
            days[day]["events"].append(i["id"])
    for v in days.values():
        v.setdefault("killed_hi", v["killed"])
        v.setdefault("wounded_hi", v["wounded"])
    incs.sort(key=lambda e: (-e["killed"], -e["wounded"], -e["reports"]))
    return {"days": [{"day": dd, **v} for dd, v in days.items()], "events": incs[:40], "left_out": out[:20], "incidents": len(incs),
            "reports_read": len(evs)}


def enc_unsc(t, start, end):
    """The Security Council's meetings in the week naming the theater's countries, each with its press release, and
    (V4) the other theaters the same meeting names, so a line can say it is shared and no total counts it twice."""
    from piquet.signals import unsc_meetings  # imported when called: defined later
    a, b = datetime.fromtimestamp(start, TZ).date().isoformat(), datetime.fromtimestamp(end - 1, TZ).date().isoformat()
    try:
        ms = [m for m in unsc_meetings(None, list(t.get("countries") or []), pending=True) if a <= m["day"] <= b]
    except Exception:
        return []
    others = [(o["name"], set(o.get("countries") or [])) for o in load_theaters() if o["id"] != t["id"]]
    for m in ms:
        m["shared"] = [n for n, cs in others if cs & set(m.get("places") or [])] if not m.get("pending") else []
    return ms


# ================================================================ encyclopedia: the words, by fixed rules
# Every sentence a page carries is made here from the edition's figures: no person or model writes it at build time.
# A headline is the outlet's own, outlet names trimmed off its end; the main events are the most reported that report
# fighting or talks; the drivers axis places an event by the words it uses.
ENC_DEAL_RX = re.compile(r"\b(talks?|negotiat\w*|ceasefire|truce|peace|deal|agree\w*|exchange|prisoners?|ced(?:e|ing)|summit|diplomat\w*)\b", re.I)
ENC_ESC_RX = re.compile(r"\b(strikes?|struck|attack\w*|drones?|missiles?|kill\w*|bomb\w*|shell\w*|offensive|advance\w*|fire)\b", re.I)
ENC_OUTLET_RX = re.compile(r"\s+[-|–—]\s+[^-|–—]{2,80}$")
FRACTIONS = [(1 / 4, "a quarter"), (1 / 3, "a third"), (2 / 5, "two-fifths"), (1 / 2, "half"), (3 / 5, "three-fifths"),
             (2 / 3, "two-thirds"), (3 / 4, "three-quarters"), (4 / 5, "four-fifths"), (9 / 10, "nine-tenths")]
WORDNUM = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def enc_headline(h):
    """An outlet's headline as a page shows it: its own words, the outlet's name trimmed off the end."""
    h = re.sub(r"\s+", " ", h or "").strip()
    while ENC_OUTLET_RX.search(h) and len(ENC_OUTLET_RX.sub("", h)) > 25:
        h = ENC_OUTLET_RX.sub("", h)
    return h


def enc_pictures_on():
    """Whether an edition built now places pictures: Data use's Pictures and Pictures in PROSE pages, both on
    unless turned off. Kept on the edition, so redrawing it later places them, or not, the same way."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    u = usage_cfg()
    return bool(u.get("pictures", True)) and u.get("prose_pictures", True) is not False


def enc_pictures(ed):
    """An edition's own choice; one built before pictures takes today's setting."""
    v = (ed or {}).get("pictures")
    return enc_pictures_on() if v is None else bool(v)


def enc_brief_heads(evs, start, end):
    """{event id: (headline, link)} as the briefs of the week printed them, for events kept before an event carried its
    headline's own link: a headline with the link of the report it was taken from, so the words are that report's."""
    want = {e["id"] for e in evs if e.get("id")}
    out = {}
    if not want:
        return out
    try:
        rows = db().execute("SELECT data FROM briefs WHERE created >= ? AND created < ? ORDER BY created DESC",
                            (start - 86400, end + 7 * 86400)).fetchall()
    except Exception:
        return out

    def walk(o):
        if isinstance(o, dict):
            i = o.get("id")
            if i in want and i not in out and o.get("headline") and o.get("headline_url"):
                out[i] = (o["headline"], o["headline_url"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for (d,) in rows:
        if any(i in d for i in want - set(out)):
            try:
                walk(json.loads(d))
            except ValueError:
                continue
        if not want - set(out):
            break
    return out


def enc_main(ed, n=4):
    """The week's main events: the most reported that report fighting or talks and name one of the sides, one per story."""
    out = enc_main_pick(ed, n)
    # A headline taken from a report whose link was not kept is printed with a report it does not come from: the
    # briefs kept the headline with its own link, so that pair is printed instead.
    old = [e for e in out if not e.get("head_own")]
    if old and ed.get("start") and ed.get("end"):
        bh = enc_brief_heads(old, ed["start"], ed["end"])
        for e in old:
            if e.get("id") in bh:
                h = enc_headline(bh[e["id"]][0])
                e.update(headline=h, url=bh[e["id"]][1], pull=enc_pull(h))
    return out


def enc_main_pick(ed, n=4):
    """The week's main events: the most reported that report fighting or talks and name one of the sides, one per story."""
    sides = [w for side, ws in (ed.get("sides") or {}).items() for w in [side] + list(ws or [])]
    rx = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sides) + r")", re.I) if sides else None
    out, seen = [], set()
    for e in sorted(ed.get("events") or [], key=lambda e: (-e["reports"], e["ts"])):
        h = enc_headline(e["headline"])
        if rx and not rx.search(h):
            continue
        if not (ENC_DEAL_RX.search(h) or ENC_ESC_RX.search(h)):
            continue
        key = " ".join(re.findall(r"[a-z]+", h.lower())[:4])
        if key in seen:
            continue
        seen.add(key)
        out.append({**e, "headline": h, "day": datetime.fromtimestamp(e["ts"], TZ).strftime("%a %-d %b"),
                    "pull": enc_pull(h)})
        if len(out) >= n:
            break
    return out


def enc_pull(h):
    """Where an event sits between toward a deal (-1) and toward escalation (+1), by the words its headline uses."""
    d, x = len(ENC_DEAL_RX.findall(h or "")), len(ENC_ESC_RX.findall(h or ""))
    return 0.0 if d + x == 0 else round((x - d) / (x + d), 2)


ENC_THE = {"United States", "United Kingdom", "Netherlands", "Philippines", "United Arab Emirates", "Czech Republic", "Bahamas", "Gambia",
           "Central African Republic", "Dominican Republic", "Democratic Republic of the Congo", "Republic of the Congo", "Maldives", "Marshall Islands",
           "Solomon Islands", "Comoros", "Seychelles", "Vatican"}


def the_name(n):
    """A country as a sentence names it: "the United States", "Germany"."""
    return ("the " + n) if n in ENC_THE else n


def frac_word(v):
    """The plain fraction nearest v: 0.668 -> two-thirds."""
    return min(FRACTIONS, key=lambda f: abs(f[0] - v))[1]


def times_word(lo, hi):
    lo_w, hi_w = WORDNUM.get(round(lo), f"{lo:.0f}"), WORDNUM.get(round(hi), f"{hi:.0f}")
    return f"{lo_w} times" if lo_w == hi_w else f"{lo_w} to {hi_w} times"


def enc_text(ed):
    """The sentences an edition's pages carry, each made from its figures: {key: sentence}. A key with too little to
    say is left out, and the page that wants it goes without."""
    T, end = {}, datetime.fromtimestamp(ed["end"] - 1, TZ)
    S = ed.get("signals") or {}
    per = "month" if ed.get("kind") == "month" else "week"          # a monthly edition's sentences say month
    unit = "a week" if per == "month" else "a day"
    pla = [d for d in ed.get("pla") or [] if d.get("aircraft") is not None]
    if pla:
        air = sum(d["aircraft"] for d in pla)
        top = max(pla, key=lambda d: d["aircraft"])
        topday = datetime.fromisoformat(top["day"]).strftime("%A %-d %B")
        prev = S.get("pla_air") or {}
        pavg = prev["prev"] / prev["prev_days"] if prev.get("prev") is not None and prev.get("prev_days") else None
        a = air / len(pla)
        ships = [d["ships"] for d in pla if d.get("ships") is not None]
        T["tw_lead"] = f"PLA aircraft came {a:.1f} a day" + (f", against {pavg:.1f} on the {prev['prev_days']} days held the week before" if pavg is not None else "") + \
                       f", and on {topday} {top['crossed']} crossed the median line."
        T["tw_peak"] = f"{topday} was the week's busiest day: {top['aircraft']} PLA aircraft around Taiwan, {top['crossed']} of them across the median line."
        T["tw_radar"] = f"Each wedge is a day. {topday} reached furthest out: {top['aircraft']} aircraft, {top['crossed']} of them across the median line."
        if ships:
            T["tw_ships"] = f"Navy ships stayed at {min(ships)} to {max(ships)} a day." if min(ships) != max(ships) else f"Navy ships held at {min(ships)} a day."
    # Strikes: how far each side reached, and where the other side's strikes landed.
    st = ed.get("strikes") or []
    if st:
        far = max((x for x in st if x.get("km") is not None), key=lambda x: x["km"], default=None)
        if far:
            pl = ("the " if re.search(r"\b(Gulf|Sea|Strait|Bay|Ocean)\b", far["place"]) else "") + far["place"]
            T["strike_lead"] = f"{far['side']} strikes reached {pl} this {per}, {far['km']:,} km from the front." if far["side"] else \
                               f"The farthest strike this {per} was at {pl}, {far['km']:,} km from the front."
            others = [x for x in st if x["side"] and x["side"] != far["side"]]
            cs = {x["country"] for x in others}
            if others and len(cs) == 1 and "" not in cs:
                T["strike_lead"] += f" {others[0]['side']} strikes landed in {cs.pop()}."
    # Arms and aid, from the figures to date.
    P = (ed.get("todate") or {}).get("parts") or {}
    A = P.get("aid") or {}
    # The arms ledger writes its own lead from the theater's pair and what each supplier's deliveries say (ep_arms_lead).
    for c, a in A.items():
        if c != "_purl" and a and a.get("donors"):
            tot = a["donors"]["total"]
            # Over every donor in the tracker, never the drawn top N; the share printed beside its word.
            n, sh = a["donors"].get("n"), tot["allocated"] / tot["committed"]
            T["aid_lead"] = (f"{frac_word(sh).capitalize()} ({sh:.0%}) of the aid committed to {c}" + (f" by all {n} donors Kiel tracks" if n else "")
                             + " has been allocated (Kiel: set for delivery, not counted as arrived).")
    sp = {x["label"].split(":")[0]: x for x in P.get("spending") or [] if x["measure"] == "gdp_share" and x.get("recent", True)}
    for c, x in sp.items():
        if x["value"] >= 15:
            T["aid_lead"] = (T.get("aid_lead", "") + f" {c} now spends {frac_word(x['value'] / 100)} of its economy on defence.").strip()
    # Losses, side by side.
    L = {c: {r["label"]: r["value"] for r in rows} for c, rows in (P.get("losses") or {}).items()}
    if len(L) == 2:
        (ca, la), (cb, lb) = list(L.items())
        if sum(la.values()) < sum(lb.values()):
            (ca, la), (cb, lb) = (cb, lb), (ca, la)
        both = [k for k in la if k in lb]
        both.sort(key=lambda k: (0 if "tank" in k.lower() else 1, -la[k]))
        more = [k for k in both if la[k] > lb[k]]
        less = [k for k in both if la[k] < lb[k]]
        if more:
            rs = [la[k] / lb[k] for k in more]
            T["loss_lead"] = f"{ca} has lost {times_word(min(rs), max(rs))} {cb}'s {' and '.join(k.lower() for k in more[:2])}" + \
                             (f"; {cb} has lost more {', '.join(k.lower() for k in less[:2])}." if less else ".")
    # Forces, as a ratio.
    F = ed.get("forces") or {}
    if len(F) == 2:
        (ca, ra), (cb, rb) = sorted(F.items(), key=lambda kv: -sum(r["value"] for r in kv[1] if r["key"] == "personnel:active"))
        rb_ = {r["key"]: r for r in rb}
        ratios = [(r["label"].lower(), 10 * rb_[r["key"]]["value"] / r["value"]) for r in ra if r["key"] in rb_ and r["value"]]
        hard = [(l, v) for l, v in ratios if not l.startswith(("active", "reserve"))]
        lead = [l for l, v in ratios if v > 10]
        if hard:
            lo, hi = min(v for _, v in hard), max(v for _, v in hard)
            used = [r for r in ra if r["key"] in rb_ and r["value"]] + [rb_[r["key"]] for r in ra if r["key"] in rb_ and r["value"]]
            T["forces_lead"] = f"For every ten {', '.join(l for l, _ in hard[:-1])} or {hard[-1][0]} {ca} fields, {cb} has {lo:.1f} to {hi:.1f}." + \
                               (f" Only in {lead[0]} personnel does {cb} field more." if lead else "") + " " + enc_forces_dated(used)
    # Watch next week: each daily signal against the week before, per day held.
    watch = []
    for k, lab in (("pla_air", "PLA aircraft"), ("pla_crossed", "Median-line crossings"), ("pla_official", "PRC official ships"), ("pla_ships", "PLA navy ships"),
                   ("strikes", "Strike events"), ("killed", "Killed in the reports Piquet read"), ("fires", "Heat spots"), ("ioda", "Internet outages")):
        x = S.get(k) or {}
        if x.get("days") and x.get("prev_days"):
            a_, b_ = x["week"] / x["days"], x["prev"] / x["prev_days"]
            if abs(a_ - b_) >= max(.5, .2 * b_):
                watch.append(f"{lab}: {a_:.1f} {unit} against {b_:.1f} on the {x['prev_days']} {unit.split()[-1]}s held the {per} before.")
    if watch:
        T["watch"] = watch[:3]
    T["un_line"] = enc_un_line(ed, (S.get("unsc_veto") or {}).get("week") or 0, (kv_get("unsc") or {}).get("at") if plugins().get("unsc", True) else None)
    T["map_deck"] = f"Strikes with a named place, {datetime.fromtimestamp(ed['start'], TZ):%-d} to {end:%-d %B %Y}. A story placed only at a country's middle is left off the map."
    return T


def enc_un_line(ed, vet=0, read_at=-1):
    """The Security Council line, dated by the edition's own days (so a book of weekly and monthly editions reads
    plainly): the meetings on the theater, and those under a heading that may cover it whose subject is not listed yet.
    read_at: when the meetings table was last read (None: never); a count read before the days ended says so, and
    with nothing read there is no count at all, since none read is not none held."""
    un = list({m.get("rec") or id(m): m for m in ed.get("unsc") or []}.values())     # each meeting once, a month's weeks included
    on = [m for m in un if not m.get("pending")]
    wait = [m for m in un if m.get("pending")]
    s, e = datetime.fromtimestamp(ed["start"], TZ), datetime.fromtimestamp(ed["end"] - 1, TZ)
    span = f"{s.day} to {e.day} {e:%B}" if s.month == e.month else f"{s.day} {s:%B} to {e.day} {e:%B}"
    if read_at is None:
        return f"At the UN, {span}: the Security Council's meetings were not read."
    line = f"At the UN, {span}: {len(on)} Security Council meeting{'' if len(on) == 1 else 's'} on it"
    sh = [m for m in on if m.get("shared")]
    if sh:
        names = list(dict.fromkeys(n for m in sh for n in m["shared"]))
        line += f" ({len(sh)} shared with {', '.join(names[:2])}{' and others' if len(names) > 2 else ''})"
    hd = [m for m in on if m.get("hand")]
    if hd:
        line += f" ({len(hd)} with its subject bound by hand until the UN Library lists it)"
    if read_at != -1 and read_at < ed["end"]:
        line += f" (read up to {datetime.fromtimestamp(read_at, TZ):%-d %B})"
    for grp, how in (([m for m in wait if not m.get("unlisted")], "has not listed yet"), ([m for m in wait if m.get("unlisted")], "did not list")):
        if grp:
            heads = list(dict.fromkeys(m["topic"].rstrip(".") for m in grp))
            line += f", and {len(grp)} more under \u201c{heads[0]}\u201d{' and other headings' if len(heads) > 1 else ''} whose subject{'s' if len(grp) > 1 else ''} the UN Library {how}"
    return line + ", " + ("no draft vetoed." if not vet else f"{vet:g} draft{'' if vet == 1 else 's'} vetoed.")


def enc_path(tid, eid):
    return os.path.join(ENC_DIR, re.sub(r"[^\w-]+", "-", tid), re.sub(r"[^\w-]+", "-", eid) + ".json")


def enc_list(tid):
    """A theater's editions kept, newest first: [{id, kind, label, start, end, at, on, off}]."""
    d = os.path.join(ENC_DIR, re.sub(r"[^\w-]+", "-", tid))
    out = []
    if not os.path.isdir(d):
        return out
    for f in os.listdir(d):
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                e = json.load(fh)
        except (OSError, ValueError):
            continue
        e = enc_withhold_pages(e)
        out.append({k: e.get(k) for k in ("id", "kind", "label", "start", "end", "at")}
                   | {"on": sum(1 for p in e.get("pages") or [] if p["on"]), "off": sum(1 for p in e.get("pages") or [] if not p["on"])})
    return sorted(out, key=lambda x: (-(x["end"] or 0), x["kind"] != "month"))


# The pages each quarantined kind fills (QUARANTINE, piquet/core.py): a theater's week in numbers, its map of the week,
# sites struck, the week against its last 48 hours, equipment lost and the toll; a command's week and map; the theme
# week's incidents. Drawn pages already kept are hidden while the kind is withheld, never deleted, so lifting it
# brings them back.
ENC_QUARANTINE_PAGES = {"tolls": {"toll", "numbers", "equipment"}, "attacks": {"map", "sites", "twin", "incidents", "numbers"}}


def enc_page_withheld(key):
    """Why a page of this key is withheld now, or ""."""
    return next((withheld(k) for k, keys in ENC_QUARANTINE_PAGES.items() if key in keys and withheld(k)), "")


def enc_withhold_pages(ed):
    """A copy of an edition with its quarantined pages marked off, with why; the custom pages made for it joined at its end."""
    if isinstance(ed, dict) and ed.get("theater") and ed.get("id"):
        extra = enc_custom_pages(ed["theater"], ed["id"])
        if extra:
            ed = dict(ed, pages=[p for p in ed.get("pages") or [] if not p.get("custom")] + extra)
    if not isinstance(ed, dict) or not ed.get("pages"):
        return ed
    pages = []
    for p in ed["pages"]:
        why = enc_page_withheld(p.get("key"))
        pages.append(dict(p, on=False, drawn=False, why=why, withheld=True) if why and p.get("on") else p)
    return dict(ed, pages=pages)


# ---------------------------------------------------------------- custom PROSE pages
# A page made by hand from a map (Maps, Send, Make PROSE page): never drawn by rule. Kept in custom.json with its
# drawing beside the edition it was added to (that edition's folder, so its PDF, zine, sends and the tab read it like
# any page), or in the PROSE library on its own (data/encyclopedia/custom/). Joined to the edition when it is read, so a
# rebuild of the edition never loses it.
ENC_CUSTOM_FILE = os.path.join(ENC_DIR, "custom.json")
ENC_CUSTOM_DIR = os.path.join(ENC_DIR, "custom")
ENC_CUSTOM_LOCK = threading.Lock()


def enc_custom_all():
    try:
        with open(ENC_CUSTOM_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return [x for x in d if isinstance(x, dict) and re.fullmatch(r"cu[a-z]{6,12}", str(x.get("id") or ""))] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def enc_custom_save(rows):
    os.makedirs(ENC_DIR, exist_ok=True)
    with open(ENC_CUSTOM_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    os.replace(ENC_CUSTOM_FILE + ".tmp", ENC_CUSTOM_FILE)


def enc_custom_pages(tid, eid):
    """The custom pages added to this edition, as its page entries (drawn, on, marked custom)."""
    return [{"key": x["id"], "title": x.get("title") or "Custom page", "on": True, "drawn": True, "custom": True, "layout": "custom", "layout_name": "Custom page",
             "sources": [{"figure": "Map", "value": x.get("title") or "", "source": x.get("source") or "Made by hand in Maps", "url": ""}]}
            for x in enc_custom_all() if x.get("owner") == tid and x.get("eid") == eid]


def enc_custom_file(row):
    d = ENC_CUSTOM_DIR if row.get("owner") == "library" else os.path.join(ENC_DIR, re.sub(r"[^\w-]+", "-", row["owner"]), re.sub(r"[^\w-]+", "-", row["eid"]))
    return os.path.join(d, row["id"] + ".svg")


def enc_custom_svg(cid):
    """A library custom page's drawing, or LookupError."""
    row = next((x for x in enc_custom_all() if x["id"] == cid), None)
    if not row:
        raise LookupError("No such page.")
    try:
        with open(enc_custom_file(row), encoding="utf-8") as f:
            return f.read()
    except OSError:
        raise LookupError("That page's drawing is gone.")


def enc_custom_drop(cid):
    with ENC_CUSTOM_LOCK:
        rows = enc_custom_all()
        row = next((x for x in rows if x["id"] == cid), None)
        if not row:
            raise LookupError("No such page.")
        try:
            os.remove(enc_custom_file(row))
        except OSError:
            pass
        enc_custom_save([x for x in rows if x["id"] != cid])
    return {"ok": True}


def enc_get(tid, eid):
    if not re.fullmatch(r"(week|month|ed)-[\w-]{4,20}", eid or ""):
        raise LookupError("No such edition.")
    try:
        with open(enc_path(tid, eid), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        raise LookupError("That edition is not kept.")


def enc_keep(ed):
    p = enc_path(ed["theater"], ed["id"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(ed, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)
    return p


def enc_prev(tid, start):
    """The newest weekly edition before this one, for the week's change in figures to date."""
    for e in enc_list(tid):
        if e["kind"] == "week" and (e["end"] or 0) <= start:
            try:
                return enc_get(tid, e["id"])
            except LookupError:
                return None
    return None


def _losses_total(snap):
    return {c: sum(x["value"] for x in rows or []) for c, rows in ((snap or {}).get("parts", {}).get("losses") or {}).items()}


# ================================================================ encyclopedia: which pages an edition has

def _fig(label, value, prev=None, src="", unit=""):
    r = lambda v: round(v, 1) if isinstance(v, float) else v
    return {"label": label, "value": r(value), "prev": r(prev), "src": src, "unit": unit}


def enc_pages(ed):
    """Each page with whether this edition has it (on) and, if not, why; and the figures it is drawn from."""
    S, P = ed["signals"], ed["todate"].get("parts", {})
    actors = ed["actors"]
    pages = []

    def page(key, figs, need, why):
        title = dict(ENC_PAGES)[key]
        pages.append({"key": key, "title": title, "on": bool(need), "why": "" if need else why, "figures": figs if need else figs[:6], "drawn": False})

    # 1. This week in numbers: the lead signals the theater has, each against the week before.
    lead = [_fig(SIG_LABEL[k][0], S[k]["week"], S[k]["prev"], SIG_LABEL[k][2]) for k in ENC_LEAD if k in S and (S[k]["week"] or S[k]["prev"])]
    lead += [_fig(SIG_LABEL[k][0], s["week"], s["prev"], SIG_LABEL[k][2]) for k, s in S.items() if k.startswith("inc:") and s["week"]][:4]
    page("numbers", lead[:10], len(lead) >= 3, "Fewer than three figures for the week.")
    # 2. The actors: the parties, by side.
    sides = list((ed.get("sides") or {}).keys())
    page("actors", [_fig("Actors", ", ".join(actors)), _fig("Sides", ", ".join(sides))] if actors or sides else [],
         len(actors) + len(sides) >= 2, "Fewer than two actors named for this theater.")
    # 3. The road to here: the history (history.json) and the week's main events.
    ev = ed["events"]
    page("road", [_fig(datetime.fromtimestamp(e["ts"], TZ).strftime("%a %-d %b"), e["headline"], src=f"{e['reports']} reports") for e in ev[:8]],
         bool(ev), "No events this week.")
    # 4. Forces compared: at least two actors with counts.
    F = {c: rows for c, rows in (P.get("forces") or {}).items() if rows}
    page("forces", [_fig(f"{c}: {r['label']}", r["now"], r.get("before"), str(r.get("now_year") or "")) for c, rows in F.items() for r in rows[:3]],
         len(F) >= 2, "Counts for fewer than two actors.")
    # 4b. Close encounters: the week's by pair against the week before, and the theater's main area since 1990.
    E = ed.get("encounters") or {}
    ef = [_fig(f"{p_['a']} and {p_['b']}", p_["n"], p_["prev"], "Piquet's count of the records it holds") for p_ in E.get("pairs") or []]
    page("encounters", ef[:10], bool(E.get("pairs")) or len(E.get("history") or []) >= 3, "No close encounters held for this theater.")
    page("encounters2", ef[:10], len(E.get("week") or []) >= 2 or len(E.get("tw_days") or []) >= 60, "Fewer than two encounters this week.")
    # 5. Equipment: Oryx's losses and their change since the last edition, arms and aid delivered.
    now_l, prev_l = _losses_total(ed["todate"]), _losses_total((ed.get("_prev") or {}).get("todate"))
    eq = [_fig(f"{c}: equipment lost, to date", v, prev_l.get(c), "Oryx") for c, v in now_l.items() if v]
    eq += [_fig(f"{c}: arms delivered, {a['arms']['from']} to {a['arms']['to']}", sum(x["value"] for x in a["arms"]["items"]), src="SIPRI, TIV m")
           for c, a in (P.get("aid") or {}).items() if c != "_purl" and a and a.get("arms")]
    page("equipment", eq[:10], bool(eq), "No equipment counts for this theater's actors.")
    # 6. The map of the week: at least three placed incidents, or heat spots.
    ninc = sum(ed["incident_kinds"].values())
    mp = [_fig(INCIDENT_LABELS.get(k, k), v, src="Incidents placed on the map") for k, v in sorted(ed["incident_kinds"].items(), key=lambda x: -x[1])]
    if S.get("fires", {}).get("week"):
        mp.append(_fig("Heat spots", S["fires"]["week"], S["fires"]["prev"], "NASA FIRMS"))
    mon = ed.get("mapdata") or {}
    hit = [x for x in mon.get("sites") or [] if not x.get("risk")]
    _tw = enc_twin_split(ed)
    mp_sites = [_fig(f"{x['name']} ({x['type']})", x["impact"] + x["intercepted"], src="S2 CIP sites; attacks placed by Piquet" + (" and ACLED" if mon.get("acled") else "")) for x in hit[:10]]
    mp_twin = [_fig("Events, whole span", len(_tw[0])), _fig("Events, last 48 hours", len(_tw[1]))]
    page("map", mp[:10], ninc >= 3 or bool(S.get("fires", {}).get("week")), "Fewer than three incidents placed this week.")
    # 6b. Sites struck and the week against its last 48 hours (the theater map pages): only when the data supports them.
    page("sites", mp_sites, len(hit) >= 2, "Fewer than two infrastructure sites hit.")
    page("twin", mp_twin, enc_twin_differs(ed), "The last 48 hours look like the rest of the span, or too few events.")
    # 7. The toll: killed this week as its reports read when the edition is built (enc_toll), or casualties to date.
    tk = sum(d["killed"] for d in (ed.get("toll") or {}).get("days") or [])
    toll = [_fig("Killed this week, as reported, each incident once (low end)", tk, src="Piquet's events, read again")] if tk else []
    toll += [_fig(c["label"], c["value"], src=(c.get("cites") or [{}])[0].get("publisher", "")) for c in P.get("casualties") or []]
    page("toll", toll[:10], bool(toll), "No casualty figures, this week or to date.")
    # 8. Cost and support: war costs, aid, spending.
    co = [_fig(f"Cost to {x['label']}", x["value"], src="Priced by Piquet", unit="US$ m") for x in (P.get("costs") or {}).get("sides") or []]
    for c, a in (P.get("aid") or {}).items():
        if c != "_purl" and a and a.get("donors"):
            co.append(_fig(f"Aid given to {c}", a["donors"]["total"]["allocated"], src="Kiel Institute", unit="US$ m"))
    sp = P.get("spending") or []
    co += [_fig(x["label"], x["value"], None, "SIPRI", "US$ m") for x in sp if x["measure"] == "usd_cur" and x.get("recent", True)] or \
        [_fig(x["label"], x["value"], (x.get("inner") or {}).get("value"), "SIPRI", "US$ m") for x in sp if x["measure"] == "usd_const" and x.get("recent", True)]
    page("cost", co[:10], bool(co), "No costs, aid or spending for this theater.")
    # 9. Watch next week: comes with the history.
    page("watch", [], False, "No layout picked for it.")
    return pages


# ================================================================ encyclopedia: building

def enc_build_one(t, wid, start, end):
    """One theater's weekly edition, kept. Each part on its own, so one that fails leaves the others."""
    ed = {"id": f"week-{wid}", "kind": "week", "theater": t["id"], "name": t["name"], "label": enc_label(start, end),
          "start": start, "end": end, "at": time.time(), "actors": gp_actors(t), "sides": t.get("sides") or {},
          "began": gp_began(t)[0], "errors": {}}

    def part(k, fn, empty):
        try:
            return fn()
        except Exception as e:
            ed["errors"][k] = str(e)[:200]
            log(f"encyclopedia: {t['id']} {k}: {e}")
            return empty
    ed["signals"] = part("signals", lambda: enc_signals(t["id"], start, end), {})
    ed["events"], ed["n_events"] = part("events", lambda: enc_events(t["id"], start, end), ([], 0))
    ed["incidents"], ed["incident_kinds"] = part("incidents", lambda: enc_incidents(t["id"], start, end), ([], {}))
    ed["todate"] = part("todate", lambda: gp_snapshot(t), {"parts": {}, "errors": {}})
    ed["strikes"] = part("strikes", lambda: enc_strikes(t, start, end), [])
    ed["mapdata"] = part("mapdata", lambda: enc_mapdata(t, start, end, ed["strikes"]), {})
    ed["forces"] = part("forces", lambda: enc_forces(ed["actors"]), {})
    ed["history"] = part("history", lambda: enc_history(t["id"]), {})
    ed["front_ref"] = t.get("front_ref") or None
    if "pla_air" in ed["signals"] or t["id"] == "taiwan-scs":
        ed["pla"] = part("pla", lambda: enc_pla(start, end), [])
        ed["js"] = part("js", lambda: enc_js(start, end), [])
    ed["unsc"] = part("unsc", lambda: enc_unsc(t, start, end), [])
    ed["encounters"] = part("encounters", lambda: enc_encounters(t["id"], start, end), {})
    ed["toll"] = part("toll", lambda: enc_toll(t, start, end), {})
    ed["main"] = part("main", lambda: enc_main(ed), [])
    ed["pictures"] = enc_pictures_on()
    ed["text"] = part("text", lambda: enc_text(ed), {})
    prev = enc_prev(t["id"], start)
    ed["prev"] = prev["id"] if prev else None
    ed["_prev"] = prev
    ed["pages"] = part("pages", lambda: enc_pages(ed), [])
    ed.pop("_prev", None)
    from piquet.encpages import enc_draw  # imported when called: defined later
    part("drawing", lambda: enc_draw(ed), 0)
    enc_keep(ed)
    return ed


# What an encounter page draws and cites of each record.
EC_PAGE_KEEP = ("id", "day", "domain", "kind", "side_a", "side_b", "place", "lat", "lon", "title", "stated_by", "stance", "url", "danger", "types", "count",
                "craft", "response", "outcome", "story", "theater")


def enc_encounters(tid, start, end):
    """The week's close encounters in a theater (by pair against the week before), and its main area since 1990 (the
    area with most records): its years, and its records slimmed to what the page draws and cites."""
    from piquet.encounters import ec_summary, ec_areas_for, ec_all_rows, ec_area, ec_prose_cfg, ec_prose_ok  # imported when called: defined later
    last = datetime.fromtimestamp(end - 1, TZ).date()
    s = ec_summary(7, tid, end=last, prose=True)
    cfg = ec_prose_cfg()
    areas = ec_areas_for(tid)
    if not areas and not s["pairs"]:
        return {}
    # The theater's own area first (Taiwan for the Taiwan Strait), the next when it holds too little.
    best = next((a for a in areas if len(ec_all_rows(a["id"])) >= 3), areas[0] if areas else None)
    out = {"pairs": [{k: p[k] for k in ("a", "b", "n", "prev", "danger", "kinds")} for p in s["pairs"]], "total": s["total"], "prev_total": s["prev_total"],
           "danger": s["danger"], "sources": s["sources"],
           "week": [{k: r.get(k) for k in EC_PAGE_KEEP} for r in s["records"] if not r.get("matched") and ec_prose_ok(r, cfg)][:80]}
    if best:
        A = ec_area(best["id"])
        keep = EC_PAGE_KEEP
        rows = [r for r in A["records"] if r["day"] <= last.isoformat() and ec_prose_ok(r, cfg)]
        if tid == "taiwan-scs":
            # Taiwan's own pages: every daily report held to the period's end, and the named drills kept by hand.
            from piquet.signals import pla_db  # imported when called: defined in a sibling module
            from piquet.encounters import ec_drills  # imported when called: defined later
            out["tw_days"] = [list(r) for r in pla_db().execute(
                "SELECT day, COALESCE(aircraft, 0), COALESCE(entered, 0), COALESCE(crossed, 0), COALESCE(ships, 0), COALESCE(url, '') FROM pla_tw WHERE day <= ? ORDER BY day",
                (last.isoformat(),))]
            out["drills"] = ec_drills()
        out.update(area=A["area"], years=[y for y in A["years"] if y["year"] <= last.year], series=A["series"],
                   history=[{k: r.get(k) for k in keep} for r in rows][:400])
    return out


def enc_weeks_of(tid, ym):
    """A theater's weekly editions whose Monday falls in a month (YYYY-MM), oldest first."""
    out = []
    for e in enc_list(tid):
        if e["kind"] == "week" and datetime.fromtimestamp(e["start"], TZ).strftime("%Y-%m") == ym:
            try:
                out.append(enc_get(tid, e["id"]))
            except LookupError:
                pass
    return sorted(out, key=lambda e: e["start"])


def enc_month_ed(t, ym, weeks):
    """A monthly edition from the month's weekly editions: each figure summed, its weeks as its bars (each week against
    the month before's weeks, a week against a week), the strikes, the toll and the main events of the month, the
    figures to date as the newest week has them, and running totals since the first edition kept."""
    last = weeks[-1]
    m0 = datetime.strptime(ym + "-01", "%Y-%m-%d")
    prev_ym = (m0 - timedelta(days=1)).strftime("%Y-%m")
    before = enc_weeks_of(t["id"], prev_ym)
    keys = sorted({k for w in weeks for k in (w.get("signals") or {})})
    sig = {}
    for k in keys:
        daily = [((w.get("signals") or {}).get(k) or {}).get("week") for w in weeks]
        pv = [((w.get("signals") or {}).get(k) or {}).get("week") for w in before]
        pv = [v for v in pv if v is not None]
        sig[k] = {"week": round(sum(v for v in daily if v), 1), "prev": round(sum(pv), 1) if pv else None, "prev_days": len(pv),
                  "days": sum(1 for v in daily if v is not None), "daily": daily}
    evs, seen = [], set()
    for w in weeks:
        for e in w.get("events") or []:
            if e["id"] not in seen:
                seen.add(e["id"])
                evs.append(e)
    evs.sort(key=lambda e: (-e["reports"], -e["ts"]))
    kinds = {}
    for w in weeks:
        for k, v in (w.get("incident_kinds") or {}).items():
            kinds[k] = kinds.get(k, 0) + v
    strikes, sp = [], set()
    for w in weeks:
        for s in w.get("strikes") or []:
            if (s["place"], s["day"]) not in sp:
                sp.add((s["place"], s["day"]))
                strikes.append(s)
    tdays, tev, tout = [], [], []
    for w in weeks:
        T = w.get("toll") or {}
        tdays.append({"day": datetime.fromtimestamp(w["start"], TZ).date().isoformat(), "killed": sum(d["killed"] for d in T.get("days") or []),
                      "wounded": sum(d["wounded"] for d in T.get("days") or []), "events": [i for d in T.get("days") or [] for i in d["events"]],
                      "killed_hi": sum(d.get("killed_hi", d["killed"]) for d in T.get("days") or []),
                      "wounded_hi": sum(d.get("wounded_hi", d["wounded"]) for d in T.get("days") or [])})
        tev += T.get("events") or []
        tout += T.get("left_out") or []
    tev.sort(key=lambda e: (-e["killed"], -e["wounded"], -e.get("reports", 0)))
    seen_h = set()
    tev = [e for e in tev if not (e["headline"] in seen_h or seen_h.add(e["headline"]))]   # one story told in two weeks, once
    n_weeks = len(weeks)
    ed = {"id": f"month-{ym}", "kind": "month", "theater": t["id"], "name": t["name"], "label": f"{m0:%B %Y} ({n_weeks} week{'s' if n_weeks != 1 else ''})",
          "start": weeks[0]["start"], "end": last["end"], "at": time.time(), "figs_at": last.get("figs_at") or last.get("at"),
          "actors": last.get("actors") or [], "sides": last.get("sides") or {},
          "began": last.get("began"), "errors": {}, "weeks": [{"id": w["id"], "week": datetime.fromtimestamp(w["start"], TZ).isocalendar()[1], "start": w["start"]} for w in weeks],
          "signals": sig, "events": evs[:ENC_EVENTS * 2], "n_events": sum(w.get("n_events") or 0 for w in weeks), "incidents": [], "incident_kinds": kinds,
          "todate": last.get("todate") or {"parts": {}}, "strikes": strikes, "forces": last.get("forces") or {}, "history": last.get("history") or {},
          "front_ref": last.get("front_ref"), "unsc": list({u.get("rec") or id(u): u for w in weeks for u in w.get("unsc") or []}.values()), "js": [j for w in weeks for j in w.get("js") or []],
          "toll": {"days": tdays, "events": tev[:40], "left_out": tout[:20]}, "mapdata": enc_mapdata_merge(weeks)}
    ed["main"] = enc_main(ed)
    ed["pictures"] = enc_pictures_on()
    ed["text"] = enc_text(ed)
    # Since the first edition kept: the lead figures summed over every weekly edition.
    allw = [e for e in enc_list(t["id"]) if e["kind"] == "week" and e["end"] <= last["end"]]
    if allw:
        tot = {}
        for e in allw:
            try:
                s_ = enc_get(t["id"], e["id"]).get("signals") or {}
            except LookupError:
                continue
            for k in ENC_LEAD:
                if k in s_ and s_[k].get("week"):
                    tot[k] = tot.get(k, 0) + s_[k]["week"]
        first = min(allw, key=lambda e: e["start"])
        top = [k for k in ENC_LEAD if tot.get(k) and k not in ("killed", "civ")][:3]
        if top:
            ed["text"]["since"] = f"Since the first edition ({first['label']}): " + ", ".join(f"{tot[k]:,.0f} {SIG_LABEL[k][0] if SIG_LABEL[k][0][1:2].isupper() else SIG_LABEL[k][0][0].lower() + SIG_LABEL[k][0][1:]}" for k in top) + "."
        ed["running"] = tot
    prev = next((e for e in enc_list(t["id"]) if e["kind"] == "month" and e["end"] <= ed["start"]), None)
    ed["prev"] = prev["id"] if prev else None
    ed["pages"] = enc_pages(ed)
    ed["pages"] = [p for p in ed["pages"] if p["key"] != "watch"]
    return ed


def enc_build_month(ym, tids=None, why="scheduled"):
    """Every theater's monthly edition for a month, from its weekly editions kept, drawn and kept."""
    from piquet.encpages import enc_draw  # imported when called: defined later
    made, fails = 0, []
    for t in load_theaters():
        if tids and t["id"] not in tids:
            continue
        weeks = enc_weeks_of(t["id"], ym)
        if not weeks:
            continue
        try:
            ed = enc_month_ed(t, ym, weeks)
            try:
                enc_draw(ed)
            except Exception as e:
                ed["errors"]["drawing"] = str(e)[:200]
            enc_keep(ed)
            made += 1
        except Exception as e:
            fails.append(t["name"])
            record("encyclopedia", t["id"], "fail", f"Monthly PROSE Reports for {t['name']} could not be built: {e}", traceback.format_exc())
    scoped = [x for x in tids or [] if str(x).startswith(("c:", "g:"))]
    if not tids or scoped:
        from piquet.encscopes import sc_build_months  # imported when called: defined later
        m2, f2 = sc_build_months(ym, scoped or None)
        made += m2
        fails += f2
    if not tids:
        kv_set("enc:month", ym)
    record("encyclopedia", "month", "fail" if fails and not made else "warn" if fails else "ok",
           f"PROSE, {ym}: {made} monthly edition{'s' if made != 1 else ''} built ({why})" + (f"; not built: {', '.join(fails)}" if fails else ""))
    return {"month": ym, "made": made, "failed": fails}


def enc_build(wid=None, tids=None, why="scheduled"):
    """Every theater's weekly edition for a week (the week just ended by default). One build at a time."""
    with ENC["lock"]:
        if ENC["run"]:
            raise ValueError("PROSE is already being built.")
        ENC.update(run=True, step="")
    t0, made, fails = time.time(), 0, []
    try:
        if wid:
            y, w = map(int, re.fullmatch(r"(\d{4})-W(\d{2})", wid).groups())
            mon = datetime.fromisocalendar(y, w, 1).replace(tzinfo=TZ)
            start, end = mon.timestamp(), (mon + timedelta(days=7)).timestamp()
        else:
            wid, start, end = enc_week()
        try:
            from piquet.encounters import ec_cycle  # imported when called: defined in a sibling module
            ec_cycle()          # the encounters as held now (hand-kept records changed since the last cycle read again)
        except Exception as e:
            log(f"PROSE: close encounters not refreshed: {e}")
        todo = [t for t in load_theaters() if not tids or t["id"] in tids]
        for n, t in enumerate(todo):
            ENC["step"] = t["name"]
            job_step(f"PROSE Reports: {t['name']}", n, len(todo))
            try:
                enc_build_one(t, wid, start, end)
                made += 1
            except Exception as e:
                fails.append(t["name"])
                record("encyclopedia", t["id"], "fail", f"PROSE Reports for {t['name']} could not be built: {e}", traceback.format_exc())
        # Then the area commands and watched groups, whose pages read the theaters' editions just built.
        scoped = [x for x in tids or [] if str(x).startswith(("c:", "g:"))]
        if not tids or scoped:
            from piquet.encscopes import sc_build_all  # imported when called: defined later
            scoped_made, f2 = sc_build_all(wid, start, end, scoped or None)
            fails += f2
        else:
            scoped_made = 0
        if not tids:
            ENC["step"] = "the theme and event pages"
            try:
                from piquet.encpages import th_build_week  # imported when called: defined later
                th_build_week(start, end)
            except Exception as e:
                record("encyclopedia", "themes", "fail", f"Theme pages could not be built: {e}", traceback.format_exc())
            kv_set("enc:week", wid)
            ym = datetime.fromtimestamp(start, TZ).strftime("%Y-%m")
            if datetime.fromtimestamp(end, TZ).strftime("%Y-%m") != ym and kv_get("enc:month") != ym:
                ENC["step"] = "the monthly editions"
                try:
                    enc_build_month(ym)
                except Exception as e:
                    record("encyclopedia", "month", "fail", f"Monthly PROSE Reports could not be built: {e}", traceback.format_exc())
        record("encyclopedia", "week", "fail" if fails and not made and not scoped_made else "warn" if fails else "ok",
               f"PROSE, {enc_label(start, end)}: {made} theater{'s' if made != 1 else ''} built" + (f", {scoped_made} commands and groups" if scoped_made else "") + f" ({why})"
               + (f"; not built: {', '.join(fails)}" if fails else "") + f", in {int(time.time() - t0)} s")
        return {"week": wid, "made": made + scoped_made, "failed": fails}
    finally:
        with ENC["lock"]:
            ENC.update(run=False, step="")


def enc_cycle(now=None, wait=False):
    """From the scheduler: once it is Monday 06:00 or later, build the week just ended if it is not built yet.
    If Piquet was off then, it is built when it starts again (from what the daily counts still hold).
    Returns the week started, or None."""
    now = now or time.time()
    wid, start, end = enc_week(now)
    if kv_get("enc:week") == wid or ENC["run"]:
        return None
    if now < datetime.fromtimestamp(end, TZ).replace(hour=ENC_HOUR).timestamp():
        return None
    th = threading.Thread(target=lambda: _enc_safe(wid), daemon=True, name="encyclopedia")
    th.start()
    if wait:
        th.join()
    return wid


def _enc_safe(wid):
    try:
        enc_build(wid)
    except ValueError:
        return
    except Exception as e:
        record("encyclopedia", "week", "fail", f"PROSE Reports could not be built: {e}", traceback.format_exc())
        return
    # Then the week's issue: the Monthly with the first build of a month, else the Weekly.
    try:
        from piquet.encpages import lib_issue_after_build  # imported when called: defined later
        lib_issue_after_build()
    except Exception as e:
        record("encyclopedia", "issue", "fail", f"The PROSE issue could not be started: {e}", traceback.format_exc())


def _enc_hand(tid):
    try:
        enc_build(tids=[tid] if tid else None, why="built by hand")
    except ValueError:
        pass
    except Exception as e:
        record("encyclopedia", "week", "fail", f"PROSE Reports could not be built: {e}", traceback.format_exc())


def enc_view(tid, eid=""):
    """A theater's encyclopedia for its tab: the editions kept and one of them (the newest by default)."""
    eds = enc_list(tid)
    pick = eid or (eds[0]["id"] if eds else "")
    ed = None
    if pick:
        ed = enc_withhold_pages(enc_get(tid, pick))
        ed = {k: v for k, v in ed.items() if k not in ("todate", "incidents")}
    wid, start, end = enc_week()
    from piquet.encpages import EP_SETS  # imported when called: defined later
    if str(tid).startswith(("t:", "p:")):
        # A trace's or profile's edition is built by hand, from everything it holds now (piquet/encstory.py).
        out = {"editions": eds, "edition": ed, "building": ENC["run"], "step": ENC["step"], "last_week": "", "drawable": sorted(EP_SETS),
               "last_label": "an edition now", "has_last": False, "story": True}
        if str(tid).startswith("p:"):
            from piquet.encstory import ES_PORTRAITS  # imported when called: defined later
            from piquet.profiles import entity_get  # imported when called: defined later
            e = entity_get(str(tid)[2:]) or {}
            held = (kv_get(ES_PORTRAITS) or {}).get(str(tid)[2:])
            out["portrait"] = {"can": bool((e.get("wikidata") or {}).get("id")) and enc_pictures_on(), "held": (held or {}).get("credit") or ""}
        return out
    return {"editions": eds, "edition": ed, "building": ENC["run"], "step": ENC["step"], "last_week": wid, "drawable": sorted(EP_SETS),
            "last_label": enc_label(start, end), "has_last": any(e["id"] == f"week-{wid}" for e in eds), "lead": enc_lead_view(tid, pick)}


def enc_lead_view(tid, eid):
    """A theater's home command's drawn pages for the same edition, shown before its own on the tab (as in its PDF,
    zine and sends): {owner, id, name, label, pages: [{key, title, sources}]}, or None."""
    from piquet.encscopes import sc_kind  # imported when called: defined later
    from piquet.military import com_theaters  # imported when called: defined later
    if not eid or sc_kind(tid)[0] != "theater" or str(tid).startswith(("t:", "p:")):
        return None
    home = next((t.get("home") for t in com_theaters() if t["id"] == tid), "")
    if not home:
        return None
    try:
        ced = enc_withhold_pages(enc_get(f"c:{home}", eid))
    except LookupError:
        return None
    pages = [{"key": p["key"], "title": p["title"], "sources": p.get("sources") or []} for p in ced.get("pages") or [] if p.get("on") and p.get("drawn")]
    return {"owner": f"c:{home}", "id": eid, "name": ced.get("name", ""), "label": ced.get("label", ""), "pages": pages} if pages else None


# What this file adds, for `from piquet.encyclopedia import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
