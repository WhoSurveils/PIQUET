"""Close encounters between nations' aircraft and ships: intercepts (safe and unsafe), ADIZ entries, airspace and
territorial-water violations, shadowing, collisions, water cannon, lasers and flares.

One record per stated encounter, with who stated it: a government's own release is its record, the other side's
statement about the same encounter is that side's claim, and Piquet's news reports are reported encounters (in its
sample of outlets), matched to an official record when one covers the same pair and day. A count ("12 aircraft
entered") stays a count, never split into invented single events. Nothing here is downloaded: records come from what
Piquet already reads (Taiwan's daily PLA reports, Japan's Joint Staff releases, the news it crawls) and from the
official readers that pass their terms check."""
import hashlib, json, os, re, time
from datetime import datetime, timedelta
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.ecdetail import *  # noqa: F401,F403

# Kinds, most serious first: a report naming two is filed under the first.
EC_KINDS = (
    ("collision", "Collision or ramming", r"\b(?:collid\w*|collision|rammed|ramming|rams)\b"),
    ("missile", "Missiles fired near", r"(?!x)x"),
    ("seizure", "Craft seized", r"\bseiz\w+\b(?=.{0,40}\b(?:drone|glider|UUV|underwater vehicle)\b)"),
    ("water-cannon", "Water cannon", r"\bwater[- ]cannon\w*\b"),
    ("laser", "Laser aimed", r"\blaser\w*\b(?=.{0,60}\b(?:aim|point|direct|shone|fired|at)\b)|\b(?:aim|point|direct|shone)\w*\b.{0,40}\blaser"),
    ("radar", "Fire-control radar aimed", r"\b(?:fire[- ]control|targeting) radar\b|\bradar lock\w*|\block\w* (?:its |their )?radar"),
    ("flares", "Flares or chaff released", r"\b(?:flares?|chaff)\b"),
    ("unsafe", "Unsafe or unprofessional intercept", r"\b(?:unsafe|unprofessional|dangerous|reckless|aggressive|risky|coercive)\b.{0,80}\b(?:intercept\w*|manoeuvr\w*|maneuver\w*|encounter\w*|approach\w*)"
                                                    r"|\b(?:intercept\w*|manoeuvr\w*|maneuver\w*)\b.{0,60}\b(?:unsafe|unprofessional|dangerous|reckless)\b|\bnear[- ](?:miss|collision)\b|\bbuzz(?:ed|ing)\b|\bclose encounter"),
    ("airspace", "Airspace violation", r"\b(?:violat\w+|breach\w*|intru\w+|entered|incursion\w*)\b.{0,40}\bairspace\b|\bairspace (?:violation|breach|incursion)s?\b"),
    ("waters", "Territorial waters or contiguous zone entered", r"\b(?:territorial (?:waters|sea)|contiguous (?:zone|waters))\b"),
    ("adiz", "ADIZ entry", r"\bADIZ\b|\bair[- ]defen[cs]e identification zone\b"),
    ("intercept", "Intercept or scramble", r"\bintercept\w*\b|\bscrambl\w*\b"),
    ("shadowing", "Shadowed or tailed", r"\bshadow(?:ed|ing|s)\b|\btail(?:ed|ing)\b|\bblock(?:ed|ing)\b.{0,30}\b(?:ship|vessel|boat)"),
)
EC_KIND_NAME = {k: n for k, n, _ in EC_KINDS}
EC_KIND_RX = [(k, re.compile(rx, re.I)) for k, _, rx in EC_KINDS]
# Kinds the counts call "danger close": contact, weapons-adjacent acts and unsafe intercepts.
EC_DANGER = ("collision", "missile", "seizure", "water-cannon", "laser", "radar", "flares", "unsafe")

EC_AIR = re.compile(r"\b(?:aircraft|jets?|fighters?|bombers?|planes?|drones?|UAVs?|helicopters?|airspace|ADIZ|sorties?|P-8\w*|P-3\w*|RC-135|E-3|Su-\d+|J-\d+|"
                    r"H-6\w*|Tu-\d+|Il-\d+|KJ-\d+|Y-\d+|MiG-\d+|F-\d+\w*|CF-18|Typhoons?|Gripens?|Rafales?|air force|air policing|patrol plane)\b", re.I)
EC_SEA = re.compile(r"\b(?:ships?|vessels?|destroyers?|frigates?|corvettes?|cruisers?|carriers?|submarines?|coast ?guard|cutters?|boats?|navy|naval|"
                    r"territorial (?:waters|sea)|contiguous zone|fleet|flotilla|maritime militia)\b", re.I)
# A strike intercepted (a missile or drone attack shot down) is no encounter between two forces' craft.
EC_STRIKE = re.compile(r"\b(?:missiles?|rockets?|ballistic|interceptors?|air defen[cs]es?|iron dome|shot down|barrage|attack drones?|kamikaze|shahed|target(?:ing|ed|s)?|attacks?|strikes?)\b", re.I)

# The sides, each with what names it. Joint patrols of two (China and Russia) are a side of their own.
EC_SIDES = (
    ("United States", r"\bU\.S\.(?!\w)|\bUS(?=\s|[-'’,.:;]|$)|\bUnited States\b|\bAmerican\b|\bPentagon\b|\bUSS\s+\w+|\bINDOPACOM\b|\bNORAD\b|\bUSAF\b|\bU\.S\. Navy\b"),
    ("China", r"\bChin(?:a|ese)\b|\bPRC\b|\bPLA(?:N|AF)?\b|\bBeijing\b|\bXi\b"),
    ("Russia", r"\bRussian?\b|\bMoscow\b|\bKremlin\b|\bPutin\b"),
    ("Japan", r"\bJapan(?:ese)?\b|\bJASDF\b|\bJMSDF\b|\bTokyo\b"),
    ("Taiwan", r"\bTaiwan(?:ese)?\b|\bTaipei\b|\bROC\b"),
    ("Australia", r"\bAustralian?\b|\bRAAF\b|\bCanberra\b"),
    ("Canada", r"\bCanad(?:a|ian)\b|\bRCAF\b|\bOttawa\b"),
    ("South Korea", r"\bSouth Korean?\b|\bROK\b|\bSeoul\b|\bKADIZ\b"),
    ("North Korea", r"\bNorth Korean?\b|\bDPRK\b|\bPyongyang\b"),
    ("Philippines", r"\bPhilippines?\b|\bPhilippine\b|\bFilipino\b|\bManila\b"),
    ("Vietnam", r"\bVietnam(?:ese)?\b|\bHanoi\b"),
    ("United Kingdom", r"\bU\.K\.(?!\w)|\bUK(?=\s|[-'’,.:;]|$)|\bBritish\b|\bBritain\b|\bRoyal Navy\b|\bRAF\b"),
    ("NATO", r"\bNATO\b|\bAIRCOM\b|\bair policing\b"),
    ("France", r"\bFrench\b|\bFrance\b"), ("Germany", r"\bGerman(?:y)?\b"), ("Netherlands", r"\bDutch\b|\bNetherlands\b"),
    ("Norway", r"\bNorw(?:ay|egian)\b"), ("Sweden", r"\bSwed(?:en|ish)\b"), ("Finland", r"\bFin(?:land|nish)\b"),
    ("Estonia", r"\bEstonian?\b"), ("Latvia", r"\bLatvian?\b"), ("Lithuania", r"\bLithuanian?\b"), ("Poland", r"\bPol(?:and|ish)\b"),
    ("Romania", r"\bRomanian?\b"), ("Turkey", r"\bTurk(?:ey|ish|iye)\b"), ("Italy", r"\bItal(?:y|ian)\b"), ("India", r"\bIndian?\b"), ("Iran", r"\bIran(?:ian)?\b"),
)
EC_SIDE_RX = [(n, re.compile(rx)) for n, rx in EC_SIDES]
EC_PRESSURE = ("China", "Russia", "North Korea", "Iran", "China/Russia")       # the side whose craft the others answer, in most records

# Where: named waters, straits and zones, each with a point to map it at (lat, lon) and its theater.
EC_PLACES = (
    ("Taiwan Strait", 24.4, 119.6, "taiwan-scs"), ("Taiwan's ADIZ", 22.8, 120.3, "taiwan-scs"), ("Bashi Channel", 21.3, 121.0, "taiwan-scs"),
    ("Second Thomas Shoal", 9.73, 115.86, "taiwan-scs"), ("Scarborough Shoal", 15.15, 117.76, "taiwan-scs"), ("Sabina Shoal", 9.75, 116.5, "taiwan-scs"),
    ("Spratly", 10.0, 114.3, "taiwan-scs"), ("Paracel", 16.5, 111.8, "taiwan-scs"), ("South China Sea", 13.0, 114.0, "taiwan-scs"),
    ("Senkaku", 25.75, 123.5, "taiwan-scs"), ("East China Sea", 29.0, 125.0, "taiwan-scs"), ("Miyako", 24.9, 125.6, "taiwan-scs"),
    ("Okinawa", 26.5, 127.9, "taiwan-scs"), ("Yonaguni", 24.45, 123.0, "taiwan-scs"),
    ("Tsushima", 34.3, 129.5, "korea"), ("Yellow Sea", 36.0, 123.5, "korea"), ("Sea of Japan", 40.0, 134.0, "korea"), ("East Sea", 38.5, 131.0, "korea"),
    ("KADIZ", 35.5, 129.0, "korea"), ("Dokdo", 37.24, 131.87, "korea"),
    ("Soya", 45.6, 141.9, "c:indopacom"), ("Tsugaru", 41.5, 140.5, "c:indopacom"), ("Osumi", 30.9, 130.9, "c:indopacom"), ("Sea of Okhotsk", 50.0, 148.0, "c:indopacom"),
    ("Hokkaido", 43.5, 143.0, "c:indopacom"), ("Guam", 13.45, 144.8, "c:indopacom"),
    ("Alaska", 60.0, -165.0, "c:northcom"), ("Bering", 58.0, -175.0, "c:northcom"), ("Aleutian", 52.5, -175.0, "c:northcom"), ("Arctic", 75.0, -150.0, "c:northcom"),
    ("Baltic", 57.5, 19.5, "russia-ukraine"), ("Gulf of Finland", 59.8, 26.0, "russia-ukraine"), ("Kaliningrad", 54.9, 20.5, "russia-ukraine"),
    ("Black Sea", 43.5, 34.0, "russia-ukraine"), ("North Sea", 56.5, 3.0, "c:eucom"), ("Barents", 72.0, 35.0, "c:eucom"), ("Norwegian Sea", 68.0, 5.0, "c:eucom"),
    ("Mediterranean", 34.5, 25.0, "c:eucom"), ("Syria", 35.0, 38.5, "c:centcom"), ("Strait of Hormuz", 26.6, 56.4, "shipping"), ("Persian Gulf", 27.0, 51.5, "shipping"),
    ("Arabian Sea", 17.0, 63.0, "shipping"), ("Red Sea", 20.0, 38.5, "yemen-red-sea"),
)
EC_PLACE_RX = [(n, la, lo, th, re.compile(r"\b" + re.escape(n).replace(r"\ ", r"\s+").replace("'s", "(?:'s|’s)?") + r"\w*", re.I)) for n, la, lo, th in EC_PLACES]
# A side's own theater when no place is named: who it shares a sea with.
EC_SIDE_THEATER = {"Taiwan": "taiwan-scs", "Philippines": "taiwan-scs", "Vietnam": "taiwan-scs", "North Korea": "korea", "South Korea": "korea",
                   "Japan": "c:indopacom", "Australia": "c:indopacom", "Canada": "c:northcom", "Estonia": "russia-ukraine", "Latvia": "russia-ukraine",
                   "Lithuania": "russia-ukraine", "Finland": "russia-ukraine", "Poland": "russia-ukraine", "Romania": "russia-ukraine", "Sweden": "russia-ukraine",
                   "NATO": "russia-ukraine", "United Kingdom": "c:eucom", "Norway": "c:eucom", "Netherlands": "c:eucom", "Germany": "c:eucom", "France": "c:eucom",
                   "Italy": "c:eucom", "Turkey": "c:eucom", "Iran": "shipping", "India": "c:indopacom"}

EC_NEWS_DAYS = 120
# State outlets that speak for a side: an encounter they report is that side's statement of it.
EC_STATE_MEDIA = {"China": ("chinadaily.com.cn", "cgtn.com", "globaltimes.cn", "xinhuanet.com", "news.cn", "ecns.cn", "chinamil.com.cn", "people.cn"),
                  "Russia": ("rt.com", "tass.com", "tass.ru", "ria.ru", "sputnikglobe.com", "sputniknews.com"),
                  "North Korea": ("kcna.kp", "kcnawatch.org"), "Iran": ("en.irna.ir", "presstv.ir", "tehrantimes.com", "tasnimnews.com")}
EC_STANCES = {"record": "Official record", "claim": "The other side's statement", "reported": "Reported in the news"}


def ec_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS encounters(id TEXT PRIMARY KEY, day TEXT, at TEXT, domain TEXT, kind TEXT, side_a TEXT, side_b TEXT, "
              "types TEXT, place TEXT, lat REAL, lon REAL, theater TEXT, count INT, stated_by TEXT, stance TEXT, words TEXT, title TEXT, url TEXT, "
              "reports INT, matched TEXT, source TEXT, read REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_enc_day ON encounters(day)")
    have = {r[1] for r in c.execute("PRAGMA table_info(encounters)")}
    for col in ("craft", "response", "outcome", "did"):
        if col not in have:
            c.execute(f"ALTER TABLE encounters ADD COLUMN {col} TEXT")
    return c


def ec_sides(text):
    """The sides a text names, in the order first named; China and Russia named together as joint is one side."""
    found = sorted(((m.start(), n) for n, rx in EC_SIDE_RX for m in [rx.search(text)] if m), key=lambda x: x[0])
    sides = list(dict.fromkeys(n for _, n in found))
    if "China" in sides and "Russia" in sides and re.search(r"\bjoint\b|\btogether\b|\bChina[- ]Russia\b|\bSino-Russian\b|\bRussia[- ]China\b", text, re.I):
        sides = ["China/Russia"] + [s for s in sides if s not in ("China", "Russia")]
    return sides


def ec_pair(sides, text="", at=None):
    """(a, b): the answering side first, the side whose craft it answers second (China, Russia, North Korea, Iran or a
    joint patrol), or None. Of several answering sides, the one named nearest the encounter word (at, its position):
    "bombers land in Vietnam. Japan scrambles jets" is Japan's encounter. A pair with neither of those is no encounter
    between rivals (allies' jets scrambled after an attack)."""
    press = [s for s in sides if s in EC_PRESSURE]
    other = [s for s in sides if s not in EC_PRESSURE]
    if not press:
        return None
    if not other:
        return (press[0], press[1]) if len(press) > 1 and "Iran" not in press[:2] else None
    if at is not None and len(other) > 1:
        def dist(s):
            rx = dict(EC_SIDE_RX)[s]
            return min((abs(m.start() - at) for m in rx.finditer(text)), default=10 ** 6)
        other.sort(key=dist)
    return other[0], press[0]


def ec_place(text):
    for n, la, lo, th, rx in EC_PLACE_RX:
        if rx.search(text):
            return n, la, lo, th
    return "", None, None, ""


EC_KOREAN = ("South Korea", "North Korea")


def ec_theater(place_theater, a, b):
    """The theater a record is told in: its place's, except that the Korean Peninsula's takes only pairs with a Korean
    side (Japan and China at Tsushima is told with Japan's); else the first side's own."""
    if place_theater and not (place_theater == "korea" and a not in EC_KOREAN and b not in EC_KOREAN):
        return place_theater
    for s in (a, b):
        if s in EC_SIDE_THEATER:
            return EC_SIDE_THEATER[s]
    return ""


def ec_classify(text):
    """An encounter a text describes: {kind, domain, side_a, side_b, place, lat, lon, theater}, or None when it names
    no encounter word, fewer than two sides, or neither aircraft, ships nor a zone, or when it is a strike intercepted."""
    t = re.sub(r"\s+", " ", str(text or ""))
    hit = next(((k, m) for k, rx in EC_KIND_RX for m in [rx.search(t)] if m), None)
    if not hit:
        return None
    kind, km = hit
    air, sea = bool(EC_AIR.search(t)), bool(EC_SEA.search(t))
    if not (air or sea):
        return None
    if kind in ("intercept", "flares") and EC_STRIKE.search(t) and not re.search(r"\b(?:jets?|fighters?|bombers?|patrol (?:plane|aircraft)|reconnaissance|surveillance)\b", t, re.I):
        return None
    pair = ec_pair(ec_sides(t), t, km.start())
    if not pair:
        return None
    place, la, lo, th = ec_place(t)
    domain = "air" if air and (not sea or kind in ("adiz", "airspace", "intercept", "flares")) else "sea"
    return {"kind": kind, "domain": domain, "side_a": pair[0], "side_b": pair[1], "place": place, "lat": la, "lon": lo, "theater": ec_theater(th, *pair)}


def ec_id(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def ec_save(rows):
    if not rows:
        return 0
    c = ec_db()
    for r in rows:
        ec_details(r)
    with c:
        c.executemany("INSERT OR REPLACE INTO encounters(id, day, at, domain, kind, side_a, side_b, types, place, lat, lon, theater, count, stated_by, stance, "
                      "words, title, url, reports, matched, source, read, craft, response, outcome, did) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      [(r["id"], r["day"], r.get("at", ""), r["domain"], r["kind"], r["side_a"], r["side_b"], json.dumps(r.get("types") or [], ensure_ascii=False),
                        r.get("place", ""), r.get("lat"), r.get("lon"), r.get("theater", ""), r.get("count"), r["stated_by"], r["stance"], r.get("words", "")[:600],
                        r.get("title", "")[:300], r.get("url", ""), r.get("reports") or 1, r.get("matched", ""), r["source"], time.time(),
                        json.dumps(r.get("craft") or [], ensure_ascii=False), r.get("response") or "", r.get("outcome") or "", r.get("did") or "") for r in rows])
    return len(rows)


# ---------------------------------------------------------------- what Piquet already reads
def ec_from_taiwan():
    """Taiwan's daily reports: the aircraft that entered its ADIZ (a count, Taiwan's record) and those that crossed
    the median line, each one record for the day."""
    from piquet.signals import pla_db  # imported when called: defined in a sibling module
    out = []
    for day, aircraft, ships, official, entered, crossed, zones, url, text in pla_db().execute(
            "SELECT day, aircraft, ships, official, entered, crossed, zones, url, text FROM pla_tw"):
        resp = ec_response_text(text or "")
        resp = f"Taiwan {resp}" if resp else ""
        craft = [x for x in ({"side": "China", "n": aircraft, "type": "PLA aircraft sorties" if aircraft != 1 else "PLA aircraft sortie"},
                             {"side": "China", "n": ships, "type": "PLAN ships" if ships != 1 else "PLAN ship"},
                             {"side": "China", "n": official, "type": "official ships" if official != 1 else "official ship"}) if x["n"]]
        around = ec_craft_words(craft, "China")
        base = {"day": day, "domain": "air", "side_a": "Taiwan", "side_b": "China", "stated_by": "Taiwan Ministry of National Defense", "stance": "record",
                "url": url or "", "source": "taiwan-mnd", "theater": "taiwan-scs", "words": (text or "")[:600], "craft": craft, "response": resp}
        if entered:
            out.append(dict(base, id=ec_id("tw", day, "adiz"), kind="adiz", count=entered, place="Taiwan's ADIZ", lat=22.8, lon=120.3,
                            title=f"{around} around Taiwan; {entered} of the aircraft entered Taiwan's {zones + ' ' if zones else ''}ADIZ"))
        if crossed:
            out.append(dict(base, id=ec_id("tw", day, "median"), kind="adiz", count=crossed, place="Taiwan Strait", lat=24.4, lon=119.6,
                            title=(f"All {crossed} PLA aircraft sorties crossed" if crossed == aircraft and crossed > 1 else
                                   "The one PLA aircraft sortie crossed" if crossed == aircraft else f"{crossed} of {aircraft} PLA aircraft sorties crossed")
                            + " the Taiwan Strait median line"))
    return out


def ec_from_japan():
    """Japan's Joint Staff releases on Chinese, Russian and North Korean aircraft and ships: one record each. Aircraft
    releases follow Japan's scrambles; ship releases name the strait or sea passed."""
    from piquet.signals import pla_db  # imported when called: defined in a sibling module
    who_of = {"Presumed Chinese": "China", "Chinese": "China", "Russian": "Russia", "North Korean": "North Korea"}
    out = []
    for rid, day, who, kind, types, route, title, en, url in pla_db().execute("SELECT id, day, who, kind, types, route, title, en, url FROM pla_js"):
        side = who_of.get(who)
        if not side:
            continue
        if "中国" in title and "ロシア" in title:
            side = "China/Russia"
        try:
            # translated again from the release's own title, so a corrected word (a class's type as Japan names it) reaches every record
            from piquet.signals import js_title  # imported when called: defined in a sibling module
            _w, _k, t2, _r, en2 = js_title(title)
            if en2:
                en, types = en2, json.dumps(t2, ensure_ascii=False)
        except Exception:
            pass
        air = kind in ("aircraft", "drone")
        place, la, lo, th = ec_place(en or "")
        out.append({"id": ec_id("js", rid), "day": day, "domain": "air" if air else "sea", "kind": "intercept" if air else "shadowing",
                    "side_a": "Japan", "side_b": side, "types": json.loads(types or "[]"), "place": place, "lat": la, "lon": lo,
                    "craft": ec_craft_japan(json.loads(types or "[]"), side if side != "China/Russia" else "China"),
                    "response": "Japan's Joint Staff reported the flight" if air else "Japan's Self-Defense Forces tracked the ships",
                    "theater": th or ("korea" if side == "North Korea" else "taiwan-scs"), "count": None, "stated_by": "Japan Joint Staff Office",
                    "stance": "record", "title": en or title, "words": title, "url": url or "", "source": "japan-js"})
    return out


def ec_flagged_host(h):
    """Whether a site is one Piquet never reads (the ISP's flags, or a malware blocklist's answer already held)."""
    from piquet import core
    h = (h or "").lower()
    return (any(h == b or h.endswith("." + b) for b in tuple(core.CFG.get("ip_guard_block") or ()) + core.IP_GUARD_BLOCK)
            or bool(core.dns_flagged(h, lookup=False)))


def ec_from_news(since=None):
    """Piquet's news reports of an encounter, by headline and summary: one record per pair, kind and day, with how
    many reports carried it and the first one's link."""
    since = since if since is not None else time.time() - EC_NEWS_DAYS * 86400
    rows = {}
    for aid, url, src, title, descr, pub in db().execute(
            "SELECT id, url, source, title, descr, published FROM articles WHERE published >= ? ORDER BY published", (since,)):
        e = ec_classify(f"{title or ''}. {descr or ''}")
        if not e:
            continue
        h = host_of(url)
        if ec_flagged_host(h):
            continue            # a site on a malware blocklist or flagged by the ISP is never a record's link
        day = datetime.fromtimestamp(pub or 0, TZ).date().isoformat()
        # A side's own state outlet reporting the encounter is that side's account: its claim, said as such.
        speaker = next((s_ for s_, hosts in EC_STATE_MEDIA.items() if any(h == x or h.endswith("." + x) for x in hosts)), None)
        claim = bool(speaker) and (speaker == e["side_b"] or (e["side_b"] == "China/Russia" and speaker in ("China", "Russia")))
        key = (day, e["kind"], e["side_a"], e["side_b"]) + (("claim",) if claim else ())
        if key in rows:
            rows[key]["reports"] += 1
            continue
        rows[key] = dict(e, id=ec_id("news", *key), day=day, count=None, stated_by=(f"{speaker}'s state media ({h})" if claim else src or h),
                         stance="claim" if claim else "reported",
                         title=title or "", words=(descr or "")[:600], url=url, reports=1, source="news")
    return list(rows.values())


def ec_match(rows):
    """A reported encounter covered by an official record of the same pair within a day is matched to it."""
    off = [r for r in rows if r["stance"] in ("record", "claim")]
    for r in rows:
        if r["stance"] != "reported":
            continue
        d = datetime.fromisoformat(r["day"]).date()
        near = [o for o in off if {o["side_a"], o["side_b"]} == {r["side_a"], r["side_b"]}
                and abs((datetime.fromisoformat(o["day"]).date() - d).days) <= 1]
        r["matched"] = near[0]["id"] if near else ""
    return rows


def ec_history_sig():
    """encounters-history.json as last written (its size and time), so a changed file is noticed."""
    try:
        st = os.stat(fact_path("encounters-history.json"))
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return ""


def ec_cycle(force=False):
    """Gather every record from what Piquet holds (nothing downloaded), match the news to the records, and keep them."""
    cur = kv_get("encounters") or {}
    sig = ec_history_sig()
    # A change to the hand-kept records (an update, a fix) is read at once, not at the next three-hourly cycle.
    if not force and time.time() - cur.get("at", 0) < 3 * 3600 and cur.get("hist") == sig:
        return cur
    rows, errs = [], {}
    for name, fn in (("Taiwan", ec_from_taiwan), ("Japan", ec_from_japan), ("news", ec_from_news), ("history", ec_history_rows)):
        try:
            rows += fn()
        except Exception as e:
            errs[name] = str(e)[:200]
    try:
        from piquet.ecreaders import ec_official_rows  # imported when called: the official readers, in their own module
        rows += ec_official_rows()
    except ImportError:
        pass
    except Exception as e:
        errs["official"] = str(e)[:200]
    # Each cycle rebuilds what it reads, so a record a better reading no longer finds is not left behind: the held
    # official sources whole, the news over the window it read (older reported records stay).
    c = ec_db()
    with c:
        for src in {r["source"] for r in rows} - {"news"}:
            c.execute("DELETE FROM encounters WHERE source = ?", (src,))
        if "news" not in errs:
            c.execute("DELETE FROM encounters WHERE source = 'news' AND day >= ?", (datetime.fromtimestamp(time.time() - EC_NEWS_DAYS * 86400, TZ).date().isoformat(),))
    n = ec_save(ec_match(rows))
    try:
        ec_notify()
    except Exception as e:
        errs["alerts"] = str(e)[:200]
    cur = {"at": time.time(), "n": n, "errors": errs, "hist": sig}
    kv_set("encounters", cur)
    for k, v in errs.items():
        log(f"encounters: {k}: {v}")
    return cur


# ---------------------------------------------------------------- reading them back
EC_COLS = ("id", "day", "at", "domain", "kind", "side_a", "side_b", "types", "place", "lat", "lon", "theater", "count", "stated_by", "stance",
           "words", "title", "url", "reports", "matched", "source", "craft", "response", "outcome", "did")


def ec_read(r):
    """A stored row as a record: its lists read back, and its story told."""
    x = dict(zip(EC_COLS, r))
    x["types"] = json.loads(x["types"] or "[]")
    try:
        x["craft"] = json.loads(x.get("craft") or "[]")
    except ValueError:
        x["craft"] = []
    x["outcome"] = x.get("outcome") or ec_outcome_of(x)
    x["story"] = ec_story(x)
    if x.get("theater") == "korea" and x.get("side_a") not in EC_KOREAN and x.get("side_b") not in EC_KOREAN:
        x["theater"] = ec_theater("", x.get("side_a"), x.get("side_b"))   # kept before the Korean rule
    return x


def ec_rows(days=30, theater=None, pair=None, end=None):
    """Records of the last days (to end, a date), newest first: only one theater's (a theater id or a command c:...),
    or one pair's ("Japan|China")."""
    end = end or datetime.now(TZ).date()
    since = (end - timedelta(days=days - 1)).isoformat()
    out = []
    for r in ec_db().execute(f"SELECT {', '.join(EC_COLS)} FROM encounters WHERE day >= ? AND day <= ? ORDER BY day DESC, stance", (since, end.isoformat())):
        x = ec_read(r)
        if theater and not ec_in_theater(x, theater):
            continue
        if pair and {x["side_a"], x["side_b"]} != set(pair.split("|")):
            continue
        x["kind_name"], x["stance_name"] = EC_KIND_NAME.get(x["kind"], x["kind"]), EC_STANCES.get(x["stance"], x["stance"])
        x["danger"] = x["kind"] in EC_DANGER
        out.append(x)
    return out


EC_COMMAND_OF = {"taiwan-scs": "c:indopacom", "korea": "c:indopacom", "russia-ukraine": "c:eucom", "shipping": "c:centcom", "yemen-red-sea": "c:centcom"}


def ec_in_theater(x, theater):
    t = x.get("theater") or ""
    return t == theater or (theater.startswith("c:") and EC_COMMAND_OF.get(t) == theater)


def ec_summary(days=7, theater=None, end=None, prose=False):
    """{pairs: [{a, b, n, danger, prev, kinds}], total, danger, prev_total, days}: this period's records by pair against
    the period before; a count record adds its count (Taiwan's aircraft), a reported one counts once."""
    end = end or datetime.now(TZ).date()
    cur = ec_rows(days, theater, end=end)
    prev = ec_rows(days, theater, end=end - timedelta(days=days))
    if prose:
        cfg = ec_prose_cfg()
        cur, prev = [r for r in cur if ec_prose_ok(r, cfg)], [r for r in prev if ec_prose_ok(r, cfg)]

    def weight(r):
        return r["count"] or 1
    # Reported encounters matched to a record are the same encounter: counted once, under the record.
    cur_u = [r for r in cur if not r.get("matched")]
    prev_u = [r for r in prev if not r.get("matched")]
    pairs = {}
    for r in cur_u:
        p = pairs.setdefault((r["side_a"], r["side_b"]), {"a": r["side_a"], "b": r["side_b"], "n": 0, "records": 0, "danger": 0, "kinds": {}, "prev": 0})
        p["n"] += weight(r)
        p["records"] += 1
        p["danger"] += r["danger"]
        p["kinds"][r["kind"]] = p["kinds"].get(r["kind"], 0) + weight(r)
    # A pair seen only the week before is listed too, with none this period, so its pairs add up to the totals.
    for r in prev_u:
        k = (r["side_a"], r["side_b"])
        p = pairs.setdefault(k, {"a": r["side_a"], "b": r["side_b"], "n": 0, "records": 0, "danger": 0, "kinds": {}, "prev": 0})
        p["prev"] += weight(r)
    ps = sorted(pairs.values(), key=lambda p: (-p["danger"], -p["n"], -p["prev"]))
    return {"pairs": ps, "total": sum(p["n"] for p in ps), "danger": sum(p["danger"] for p in ps),
            "prev_total": sum(weight(r) for r in prev_u), "days": days, "end": end.isoformat(),
            "records": cur, "sources": sorted({r["stated_by"] for r in cur if r["stance"] != "reported"}), "areas": ec_areas_for(theater) if theater else []}


# ---------------------------------------------------------------- the map layer
EC_COL = {"danger": "#C8102E", "air": "#E07B00", "sea": "#1F5FA8"}


def ec_layer(src, box, proj, days=30):
    """The last days' encounters in a theater's or command's frame, one mark per place (a square at sea, a diamond in
    the air, red when any there came danger close), sized by how many, with a legend. (svg, legend, as of)."""
    from piquet.warroom import map_layer, map_swatch  # imported when called: defined in a sibling module
    k_, _, sid = str(src or "").partition(":")
    scope = sid if k_ == "w" else f"c:{sid}" if k_ == "c" else None
    if not scope:
        return "", [], ""
    lon0, lat0, lon1, lat1 = box
    rows = [r for r in ec_rows(days, scope) if r["lat"] is not None and not r.get("matched") and lat0 <= r["lat"] <= lat1 and lon0 <= r["lon"] <= lon1]
    if not rows:
        return "", [], ""
    spots = {}
    for r in rows:
        s = spots.setdefault((r["place"], r["domain"]), {"lat": r["lat"], "lon": r["lon"], "n": 0, "danger": 0, "domain": r["domain"]})
        s["n"] += r["count"] or 1
        s["danger"] += r["danger"]
    marks = []
    for (place, dom), s in sorted(spots.items(), key=lambda x: x[1]["n"]):
        x, y = proj(s["lat"], s["lon"])
        r = min(16, 5 + 2.2 * (s["n"] ** .5))
        col = EC_COL["danger"] if s["danger"] else EC_COL[dom]
        key = "ec-danger" if s["danger"] else f"ec-{dom}"
        shape = (f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" rx="2"' if dom == "sea" else
                 f'<path d="M{x:.1f} {y - r * 1.2:.1f}L{x + r * 1.2:.1f} {y:.1f}L{x:.1f} {y + r * 1.2:.1f}L{x - r * 1.2:.1f} {y:.1f}Z"')
        marks.append(f'<g data-mk="{key}">{shape} fill="{col}" fill-opacity=".85" stroke="#FFFFFF" stroke-width="1.4"/>'
                     f'<text x="{x:.1f}" y="{y + 3.5:.1f}" text-anchor="middle" font-size="10" font-weight="800" fill="#FFFFFF">{s["n"]}</text></g>')
    n_air = sum(s["n"] for s in spots.values() if s["domain"] == "air" and not s["danger"])
    n_sea = sum(s["n"] for s in spots.values() if s["domain"] == "sea" and not s["danger"])
    n_dg = sum(s["n"] for s in spots.values() if s["danger"])
    leg = ([map_swatch(EC_COL["air"], f"Air encounters, last {days} days", n_air, "dm", "ec-air")] if n_air else []) + \
          ([map_swatch(EC_COL["sea"], f"Sea encounters, last {days} days", n_sea, "sq", "ec-sea")] if n_sea else []) + \
          ([map_swatch(EC_COL["danger"], "Danger close (unsafe, collision, water cannon, laser, flares)", n_dg, "sq", "ec-danger")] if n_dg else [])
    return map_layer("encounters", marks), leg, f"Close encounters to {max(r['day'] for r in rows)}"


# ---------------------------------------------------------------- areas: since 1990, a timeline and an icon map
EC_SINCE = 1990
# (id, name, box lon0 lat0 lon1 lat1, the theaters and commands it shows on)
EC_AREAS = (
    ("taiwan", "Taiwan", (116.0, 20.0, 125.0, 27.5), ("taiwan-scs", "c:indopacom")),
    ("scs", "South China Sea", (104.0, 2.0, 122.5, 23.0), ("taiwan-scs", "c:indopacom")),
    ("japan", "Japan and the East China Sea", (122.0, 23.5, 150.0, 47.0), ("taiwan-scs", "c:indopacom")),   # not Korea: Japan and China is no Korean pair
    ("korea", "Korea", (123.0, 32.0, 133.5, 40.5), ("korea", "c:indopacom")),
    ("alaska", "Alaska and North America", (-180.0, 48.0, -125.0, 75.0), ("c:northcom",)),
    ("baltic", "Baltic and the North", (8.0, 53.0, 32.0, 66.0), ("russia-ukraine", "c:eucom")),
    ("blacksea", "Black Sea", (27.0, 40.5, 42.0, 47.5), ("russia-ukraine", "c:eucom")),
)
EC_AREA = {a[0]: a for a in EC_AREAS}
# Each side's colour on the icons: the fill is the side whose craft it was, the outline the side that answered.
EC_SIDE_COL = {"China": "#D7261E", "Russia": "#2A4F9E", "China/Russia": "#7B3FA0", "North Korea": "#3B3B3B", "Iran": "#1E8A3E",
               "United States": "#0B2E6B", "Japan": "#F2F2F2", "Taiwan": "#1B6FD1", "Australia": "#F5B700", "Canada": "#E4002B",
               "South Korea": "#5C9BD5", "Philippines": "#0038A8", "NATO": "#004990", "United Kingdom": "#C8102E", "Vietnam": "#DA251D"}
EC_FALLBACK_COL = "#8A94A3"


def ec_copy_note(day):
    """"archived copy of 21 Oct 2022, 1,507 days before today" for a record read from its Wayback copy."""
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        return "archived copy"
    n = (datetime.now().date() - d).days
    return f"archived copy of {d.day} {d:%b %Y}, {n:,} day{'s' if n != 1 else ''} before today"


def ec_checked_craft(x):
    """A hand-kept record's craft as its check found them: a count its page does not state beside the craft is left
    out (the craft still named, as more than one), and a count read from a second source carries that source."""
    seen = (x.get("check") or {}).get("craft") or []
    out = []
    for i, c in enumerate(x.get("craft") or []):
        k = seen[i] if i < len(seen) and seen[i].get("type") == c.get("type") else None
        c = dict(c)
        if k and not k.get("counted"):
            c["many"] = (c.get("n") or 0) > 1
            c["n"] = None
        if k and k.get("own_words") is False:
            c["summary"] = True     # the record's word for the craft, not its page's: printed as Piquet's summary
        if k and k.get("counted") and k.get("count_url") and k["count_url"] != x.get("url"):
            also = next((a for a in x.get("also") or [] if a.get("url") == k["count_url"]), {})
            c["count_url"], c["count_by"] = k["count_url"], also.get("stated_by", "")
        out.append(c)
    return out


def ec_history_rows():
    """The hand-kept records since 1990 (encounters-history.json), as records of the store."""
    try:
        with open(fact_path("encounters-history.json"), encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for x in doc.get("records") or []:
        if not (x.get("check") or {}).get("ok"):
            continue            # printed only once its linked page was read and held what the record says (tests/ec_validate.py)
        x = dict(x, craft=ec_checked_craft(x))
        if x.get("archive") and (x.get("check") or {}).get("via") == x["archive"]:
            x["url"], x["stated_by"] = x["archive"], f"{x.get('stated_by') or ''} ({ec_copy_note(x.get('archived') or '')})".strip()
        out.append(dict(x, id=ec_id("hist", x["day"], x["side_a"], x["side_b"], x.get("title", "")[:40]), count=x.get("count"),
                        theater=x.get("theater") or ec_theater(ec_place(x.get("place") or "")[3], x["side_a"], x["side_b"]),
                        words=x.get("words", ""), source="history"))
    return out


def ec_drills():
    """The PLA's named drills round Taiwan, kept by hand with their source: [{name, start, end, stated_by, url}]."""
    try:
        with open(fact_path("encounters-history.json"), encoding="utf-8") as f:
            return [d for d in json.load(f).get("drills") or [] if d.get("name") and d.get("start") and d.get("url")]
    except (OSError, ValueError):
        return []


def ec_series_doc():
    try:
        with open(fact_path("encounters-history.json"), encoding="utf-8") as f:
            return json.load(f).get("series") or []
    except (OSError, ValueError):
        return []


def ec_area_of(r):
    """The areas a record falls in: by its point, else by its place's point."""
    la, lo = r.get("lat"), r.get("lon")
    if la is None and r.get("place"):
        _, la, lo, _ = ec_place(r["place"])
    if la is None:
        return []
    return [a[0] for a in EC_AREAS if a[2][0] <= lo <= a[2][2] and a[2][1] <= la <= a[2][3]]


def ec_areas_for(scope):
    """The areas a theater's or command's dashboard shows."""
    return [{"id": a[0], "name": a[1]} for a in EC_AREAS if scope in a[3]]


def ec_all_rows(area):
    """Every record of an area since 1990, oldest first, matched news left out (its record stands for it); Korea's
    only with a Korean side in the pair."""
    cols = ", ".join(EC_COLS)
    out = []
    for r in ec_db().execute(f"SELECT {cols} FROM encounters WHERE day >= ? ORDER BY day", (f"{EC_SINCE}-01-01",)):
        x = ec_read(r)
        if x.get("matched") or area not in ec_area_of(x):
            continue
        if area == "korea" and x.get("side_a") not in EC_KOREAN and x.get("side_b") not in EC_KOREAN:
            continue        # as with the theater: Japan and China at Tsushima is not a Korean encounter
        x["kind_name"], x["stance_name"], x["danger"] = EC_KIND_NAME.get(x["kind"], x["kind"]), EC_STANCES.get(x["stance"], x["stance"]), x["kind"] in EC_DANGER
        out.append(x)
    return out


def ec_series(area):
    """The area's yearly series: the hand-kept ones, and for Taiwan the aircraft its daily reports held add up to,
    a year counted only when its reports cover most of it."""
    out = [dict(s, values={int(k): v for k, v in (s.get("values") or {}).items()}) for s in ec_series_doc() if s.get("area") == area]
    if area == "taiwan":
        from piquet.signals import pla_db  # imported when called: defined in a sibling module
        held = {}
        for y, n, days in pla_db().execute("SELECT substr(day, 1, 4), SUM(entered), COUNT(*) FROM pla_tw GROUP BY substr(day, 1, 4)"):
            if days >= 300 and n:
                held[int(y)] = n
        if held:
            out.append({"area": "taiwan", "label": "PLA aircraft in Taiwan's ADIZ, from the daily reports Piquet holds", "side_a": "Taiwan", "side_b": "China",
                        "kind": "adiz", "stated_by": "Taiwan Ministry of National Defense", "url": "https://www.mnd.gov.tw/en/news/plaactlist", "values": held})
    return out


def ec_area(area):
    """An area since 1990: {area, years: [{year, records, danger, kinds}], series, records (newest first), sides, map}."""
    if area not in EC_AREA:
        raise LookupError("No such area.")
    rows = ec_all_rows(area)
    now = datetime.now(TZ).year
    years = []
    for y in range(EC_SINCE, now + 1):
        ys = [r for r in rows if r["day"][:4] == str(y)]
        kinds = {}
        for r in ys:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        years.append({"year": y, "records": len(ys), "danger": sum(r["danger"] for r in ys), "kinds": kinds})
    craft, answered = {r["side_b"] for r in rows if r["side_b"]}, {r["side_a"] for r in rows if r["side_a"]}
    sides = sorted(craft | answered)
    svg, legend = ec_area_map(area, rows)
    return {"area": {"id": area, "name": EC_AREA[area][1]}, "since": EC_SINCE, "years": years, "series": ec_series(area),
            "records": list(reversed(rows)), "sides": [{"name": s, "color": EC_SIDE_COL.get(s, EC_FALLBACK_COL), "craft": s in craft, "answered": s in answered} for s in sides],
            "kinds": EC_KIND_NAME, "map": svg, "legend": legend}


def ec_icon(r):
    """The picture for a record: the craft it names (drone, helicopter, submarine, carrier), else a jet or a ship."""
    t = " ".join([r.get("title") or "", " ".join(r.get("types") or [])]).lower()
    if r["domain"] == "air":
        return "drone" if re.search(r"\b(?:drone|uav|mq-\d|predator|reaper)", t) else "helicopter" if re.search(r"helicopter|cyclone|seahawk", t) else "jet"
    return "submarine" if "submarine" in t else "carrier" if re.search(r"\bcarrier\b|liaoning|shandong|fujian", t) else "ship"


def ec_area_map(area, rows, w=900, counts=None, min_name=0):
    """The area's map since 1990: one icon per place and kind of craft (the newest record's picture), filled with the
    colour of the side whose craft it was, outlined in the colour of the side that answered, ringed red when any came
    danger close, with its count. (svg, legend). counts, a list, gets (place, kind, n) for each count printed. min_name:
    the least size of its country and sea names, in its own units (a page that prints it smaller sets it larger)."""
    from piquet.briefs import map_svg, WATERS_SEA_LANES  # imported when called: defined in a sibling module
    from piquet.warroom import map_proj  # imported when called: defined in a sibling module
    from piquet.graphics import GFX_PICTS  # imported when called: defined in a sibling module
    box = EC_AREA[area][2]
    base = map_svg(box, [], w=w, min_name=min_name, waters=WATERS_SEA_LANES)
    proj = map_proj(box, w)
    if not base:
        # No outlines held yet (a fresh install offline): the sea alone, the icons still placed on it.
        h = proj(box[1], box[0])[1]
        base = f'<svg class=map viewBox="0 0 {w} {h:.0f}"><rect width="{w}" height="{h:.0f}" fill="#AAD3DF"/></svg>'
    spots = {}
    for r in rows:
        la, lo = r.get("lat"), r.get("lon")
        if la is None:
            _, la, lo, _ = ec_place(r.get("place") or "")
        if la is None:
            continue
        k = (round(la, 1), round(lo, 1), r["domain"])
        s = spots.setdefault(k, {"lat": la, "lon": lo, "n": 0, "danger": 0, "rows": []})
        s["n"] += 1
        s["danger"] += r["danger"]
        s["rows"].append(r)
    marks = []
    for s in sorted(spots.values(), key=lambda s: s["n"]):
        last = s["rows"][-1]
        x, y = proj(s["lat"], s["lon"])
        if counts is not None and s["n"] > 1:
            counts.append((last.get("place") or f"{s['lat']:.1f}, {s['lon']:.1f}", last["domain"], s["n"]))
        size = min(30, 16 + 3 * (s["n"] ** .5))
        fill = EC_SIDE_COL.get(last["side_b"], EC_FALLBACK_COL)
        edge = EC_SIDE_COL.get(last["side_a"], EC_FALLBACK_COL)
        pic = GFX_PICTS.get(ec_icon(last), GFX_PICTS["jet"])[1]
        ring = (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size * .78:.1f}" fill="none" stroke="#C8102E" stroke-width="2.6" stroke-dasharray="4 2"/>'
                if s["danger"] else "")
        marks.append(f'<g class="ecm" data-ec="{html_e(last["id"])}">{ring}<circle cx="{x:.1f}" cy="{y:.1f}" r="{size * .62:.1f}" fill="#FFFFFF" fill-opacity=".9" stroke="{edge}" stroke-width="2.4"/>'
                     f'<g transform="translate({x - size / 2:.1f} {y - size / 2:.1f}) scale({size / 24:.3f})"><path d="{pic}" fill="{fill}" fill-rule="evenodd"/></g>'
                     + (f'<text x="{x + size * .55:.1f}" y="{y - size * .45:.1f}" font-size="11" font-weight="800" fill="#16191D" stroke="#FFFFFF" stroke-width="2.5" paint-order="stroke">{s["n"]}</text>' if s["n"] > 1 else "")
                     + "</g>")
    svg = base.replace("</svg>", "".join(marks) + "</svg>", 1)
    shown = {ec_icon(r) for s in spots.values() for r in s["rows"][-1:]}
    names = {"jet": "Aircraft", "helicopter": "Helicopter", "drone": "Drone", "ship": "Ship", "submarine": "Submarine", "carrier": "Carrier"}
    legend = [{"icon": k, "label": names[k], "path": GFX_PICTS[k][1]} for k in names if k in shown]
    return svg, legend


def html_e(s):
    import html as _h
    return _h.escape(str(s or ""), quote=True)



# ---------------------------------------------------------------- alerts
EC_ALERT_KINDS = EC_DANGER + ("airspace", "waters")
EC_ALERT_DAYS = 2


def ec_alert_rows():
    """Records worth a push: danger close, or an airspace or territorial-water violation, of the last two days, each
    encounter once (a reported one an official record covers is that record)."""
    return [r for r in ec_rows(EC_ALERT_DAYS) if r["kind"] in EC_ALERT_KINDS and not r.get("matched")]


def ec_notify():
    """Each new danger-close or violation record, once, to every dossier that wants alerts and watches a country on
    either side. What is held when alerts first run counts as seen. Returns how many were sent."""
    from piquet.notify import dossiers, wants, deliver, heading  # imported when called: defined in a sibling module
    from piquet.encpages import dossier_countries  # imported when called: defined in a sibling module
    seen = kv_get("ec_sent")
    rows = ec_alert_rows()
    if seen is None:
        kv_set("ec_sent", {r["id"]: time.time() for r in rows})
        return 0
    new = [r for r in rows if r["id"] not in seen]
    if not new:
        return 0
    for r in new:
        seen[r["id"]] = time.time()
    kv_set("ec_sent", {k: v for k, v in seen.items() if time.time() - v < 30 * 86400})
    sent = 0
    for d in dossiers():
        if not (d.get("active") and d.get("topic") and wants(d, "alert")):
            continue
        cs = dossier_countries(d)
        for r in new[:5]:
            sides = set(r["side_a"].split("/")) | set(r["side_b"].split("/"))
            if not cs & sides:
                continue
            title = f"{EC_KIND_NAME.get(r['kind'], r['kind']).upper()}: {r['side_a']} and {r['side_b']}"[:120]
            lines = [r.get("title") or "", f"{r['day']}" + (f" · {r['place']}" if r.get("place") else ""), f"{EC_STANCES.get(r['stance'], r['stance'])}: {r['stated_by']}"]
            try:
                deliver(d, "alert", title if d["format"]["heading"] == "plain" else heading(d, title, "IMMEDIATE" if r["kind"] in EC_DANGER else "PRIORITY"),
                        "\n".join(x for x in lines if x), r.get("url") or None, priority="high", pkey="other")
                sent += 1
            except Exception as e:
                log(f"encounter alert to {d.get('name')}: {e}")
    return sent


# ---------------------------------------------------------------- the PROSE choices card
def ec_prose_view(days=60):
    """The choices and what they choose from: the pages, every pair held (with its records this year and since 1990),
    the kinds, and the last days' records, each with its story and whether it goes in."""
    cfg = ec_prose_cfg()
    yr = str(datetime.now(TZ).year)
    pairs = {}
    for a, b, day in ec_db().execute("SELECT side_a, side_b, day FROM encounters WHERE matched = '' OR matched IS NULL"):
        p = pairs.setdefault(f"{a}|{b}", {"key": f"{a}|{b}", "name": f"{a} and {b}", "year": 0, "all": 0})
        p["all"] += 1
        p["year"] += day[:4] == yr
    recs = [{"id": r["id"], "day": r["day"], "pair": f"{r['side_a']} and {r['side_b']}", "kind": r["kind_name"], "story": r["story"],
             "stance": r["stance_name"], "on": ec_prose_ok(r, cfg)} for r in ec_rows(days) if not r.get("matched")][:400]
    return {"cfg": cfg, "pages": [{"key": k, "name": n} for k, n in EC_PROSE_PAGES],
            "pairs": sorted(pairs.values(), key=lambda p: (-p["year"], -p["all"])),
            "kinds": [{"key": k, "name": n} for k, n, _ in EC_KINDS], "records": recs, "days": days}


# ---------------------------------------------------------------- the tally and Russia and NATO (the Events chapter)
EC_NATO = ("NATO", "United States", "United Kingdom", "Canada", "France", "Germany", "Netherlands", "Norway", "Denmark", "Sweden", "Finland",
           "Estonia", "Latvia", "Lithuania", "Poland", "Romania", "Bulgaria", "Turkey", "Italy", "Greece", "Spain", "Portugal", "Belgium", "Iceland")
EC_ERAS = ((1990, 2006, "1990–2006: rare encounters"), (2007, 2013, "2007–2013: long-range patrols resume"),
           (2014, 2021, "2014–2021: after Crimea"), (2022, 9999, "2022 to now: the full invasion"))


def ec_all_since(end, cfg=None):
    """Every record since 1990 to end (a date) that goes into PROSE, matched news left out (its record stands for it)."""
    cfg = cfg or ec_prose_cfg()
    out = []
    for r in ec_db().execute(f"SELECT {', '.join(EC_COLS)} FROM encounters WHERE day >= ? AND day <= ? ORDER BY day",
                             (f"{EC_SINCE}-01-01", end.isoformat())):
        x = ec_read(r)
        if x.get("matched") or not ec_prose_ok(x, cfg):
            continue
        x["kind_name"], x["danger"] = EC_KIND_NAME.get(x["kind"], x["kind"]), x["kind"] in EC_DANGER
        out.append(x)
    return out


def ec_tally(end):
    """Every pair: records this week (the seven days to end), this year and since 1990, the most serious kind, and the
    theater whose pages tell most of them. Sorted by this year's records."""
    rows = ec_all_since(end)
    w0, yr = (end - timedelta(days=6)).isoformat(), str(end.year)
    order = {k: i for i, (k, _n, _rx) in enumerate(EC_KINDS)}
    pairs = {}
    for r in rows:
        p = pairs.setdefault((r["side_a"], r["side_b"]), {"a": r["side_a"], "b": r["side_b"], "week": 0, "year": 0, "all": 0, "worst": None, "theaters": {}, "last": ""})
        p["all"] += 1
        p["year"] += r["day"][:4] == yr
        p["week"] += r["day"] >= w0
        if p["worst"] is None or order.get(r["kind"], 99) < order.get(p["worst"], 99):
            p["worst"] = r["kind"]
        if r.get("theater"):
            p["theaters"][r["theater"]] = p["theaters"].get(r["theater"], 0) + 1
        p["last"] = max(p["last"], r["day"])
    out = []
    for p in pairs.values():
        p["theater"] = max(p["theaters"], key=p["theaters"].get) if p["theaters"] else ""
        p["worst_name"] = EC_KIND_NAME.get(p["worst"], p["worst"] or "")
        p["series"] = {}
        out.append(p)
    for r in rows:
        p = pairs[(r["side_a"], r["side_b"])]
        p["series"][int(r["day"][:4])] = p["series"].get(int(r["day"][:4]), 0) + 1
    return sorted(out, key=lambda p: (-p["year"], -p["all"], p["a"]))


def ec_nato(end):
    """Russia (and joint China–Russia patrols) against NATO's members since 1990: the records, oldest first."""
    return [r for r in ec_all_since(end) if r["side_a"] in EC_NATO and r["side_b"] in ("Russia", "China/Russia")]
