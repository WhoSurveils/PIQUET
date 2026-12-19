"""Where forces are and how the conflicts stand, for the War Room: U.S. deployments and ships, the Council on
Foreign Relations' conflict ratings, and the combatant commands with their areas, commanders and news.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import csv, html, io, json, math, os, re, sqlite3, threading, time, zipfile
from piquet.core import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ deployments
# Where forces are, for the War Room: U.S. personnel abroad by assigned duty station (DMDC, quarterly),
# U.S. carriers and amphibious ships (USNI News Fleet Tracker, weekly), and estimates the news gives for
# anyone else: troops, fighters, mercenaries, carriers, aircraft. Estimates are what a report said, each
# with its report; official counts are shown as published.
DMDC_PAGE = "https://dwp.dmdc.osd.mil/dwp/api/page?pageId=27"
DMDC_FILE = "https://dwp.dmdc.osd.mil/dwp/api/download?fileName={}&groupName=milRegionCountry"
USNI_FEED = "https://news.usni.org/category/fleet-tracker/feed"
# The UN's open data: the newest month's uniformed personnel, by contributing country and mission.
UN_DATA = "https://api.psdata.un.org/public/data/{}/json{}"
UN_PAGE = "https://peacekeeping.un.org/en/troop-and-police-contributors"
# NATO's Forward Land Forces page: which Allies make up each eastern-flank battlegroup. NATO publishes no counts.
NATO_FLF = "https://www.nato.int/cps/en/natohq/topics_136388.htm"
DEP_KINDS = {"troops": "Troops and personnel", "carrier": "Aircraft carriers", "amphib": "Amphibious ships", "aircraft": "Aircraft", "bombers": "Bombers",
             "tankers": "Tankers", "drones": "Drones", "ships": "Warships", "airdefense": "Air and missile defence", "interceptors": "Interceptors",
             "armor": "Tanks and armoured vehicles", "artillery": "Artillery and rocket launchers", "prepo": "Prepositioned equipment sets"}
DEP_SRC = {"official": "Official counts", "news": "News estimates"}
DEP_KEEP = 60  # days a news estimate is kept without a newer one
_DEP = {"at": 0, "data": {}, "news": (None, [])}


DEP_FILES = ("deployments.json", "deployment-counts.json")  # what the map looks for (settings); the cited figures


def dep_file():
    """deployments.json (groups, carriers, places, actors, UN missions) with deployment-counts.json (official counts
    and crew sizes) as one document, read again whenever either changes on disk."""
    paths = [fact_path(n) for n in DEP_FILES]
    mt = tuple((p, os.path.getmtime(p) if os.path.exists(p) else 0) for p in paths)
    if mt != _DEP["at"]:
        data = {}
        for p in paths:                                 # each on its own: one missing or broken file never loses the other
            try:
                with open(p, encoding="utf-8") as f:
                    data.update({k: v for k, v in json.load(f).items() if k != "_note"})
            except (OSError, ValueError) as e:
                log(f"deployments: {e}")
        _DEP["data"], _DEP["at"] = data, mt
        _DEP.pop("rx", None)
        _DEP.pop("terms", None)
    return _DEP["data"]


def xlsx_rows(raw, sheet=None):
    """The first sheet of an .xlsx file (or the one named sheet) as rows of {column letter: value}. Enough for a plain table."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    path = "xl/worksheets/sheet1.xml"
    if sheet:
        wb, rels = z.read("xl/workbook.xml").decode("utf-8"), z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        m = re.search(r'<sheet [^>]*name="' + re.escape(html.escape(sheet, quote=True)) + r'"[^>]*r:id="([^"]+)"', wb)
        t = m and re.search(r'<Relationship [^>]*Id="' + re.escape(m.group(1)) + r'"[^>]*Target="([^"]+)"', rels) or \
            m and re.search(r'<Relationship [^>]*Target="([^"]+)"[^>]*Id="' + re.escape(m.group(1)) + r'"', rels)
        if not t:
            raise LookupError(f"No sheet named {sheet}")
        path = t.group(1).lstrip("/")
        path = path if path.startswith("xl/") else "xl/" + path
    try:
        ss = [html.unescape(re.sub(r"<[^>]+>", "", m)) for m in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S)]
    except KeyError:
        ss = []
    out = []
    for r in re.findall(r"<row[^>]*>(.*?)</row>", z.read(path).decode("utf-8"), re.S):
        row = {}
        for col, attrs, inner in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', r, re.S):
            v = re.search(r"<v>(.*?)</v>", inner or "")
            if v:
                row[col] = ss[int(v.group(1))] if 't="s"' in attrs and v.group(1).isdigit() and int(v.group(1)) < len(ss) else v.group(1)
        out.append(row)
    return out


def country_name(raw):
    """A country as the War Room spells it, from DMDC's or a report's spelling, or "" when unknown."""
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    if not raw:
        return ""
    t = raw.strip()
    fix = {"KOREA, SOUTH": "South Korea", "KOREA, REPUBLIC OF": "South Korea", "KOREA, NORTH": "North Korea", "UNITED KINGDOM": "United Kingdom",
           "CONGO (KINSHASA)": "DR Congo", "DEMOCRATIC REPUBLIC OF THE CONGO": "DR Congo", "BURMA": "Myanmar", "TURKEY": "Turkey", "TURKIYE": "Turkey",
           "BAHAMAS, THE": "Bahamas", "GAMBIA, THE": "Gambia", "DIEGO GARCIA": "British Indian Ocean Territory", "UNITED ARAB EMIRATES": "United Arab Emirates"}
    if t.upper() in fix:
        return fix[t.upper()]
    title = " ".join(w if w.lower() in ("of", "and", "the") else w.capitalize() for w in t.lower().split())
    for k in COUNTRY_PTS:
        if k.lower() == t.lower():
            return k
    return dep_country_terms().get(t.lower(), title)


def dep_country_terms():
    """Every word the lexicon knows a country by (American, North Korean, Kremlin), lower case, to the country."""
    if "terms" not in _DEP:
        out = {}
        for reg, cs in LEX["regions"].items():
            for c, terms in cs.items():
                for w in [c] + list(terms):
                    if (len(w) >= 3 and w[0].isupper()) or (len(w) >= 2 and w.replace(".", "").isupper()):
                        out.setdefault(w.lower(), c)
        # Leaders and institutions stand for their country: "Trump is sending 9,000 troops".
        for w, c in (dep_file().get("actors") or {}).items():
            out.setdefault(w.lower(), c)
        _DEP["terms"] = out
    return _DEP["terms"]


def country_region(c):
    return next((reg for reg, cs in LEX["regions"].items() if c in cs), "")


def dep_point(where):
    """(lat, lon) for a country, a sea or a port, or None."""
    from piquet.briefs import WATERS  # imported when called: defined later
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    from piquet.cip import US_CENTER  # imported when called: defined later
    if not where:
        return None
    pl = dep_file().get("places") or {}
    if where in pl:
        return tuple(pl[where])
    if where in COUNTRY_PTS:
        return COUNTRY_PTS[where]
    if where == "United States":
        return US_CENTER
    for name, _, _, spots in WATERS:
        if name.lower() == where.lower() or name.lower().replace(" sea", "") == where.lower():
            return spots[0]
    return dep_shape_point(where)


def dep_shape_point(name):
    """A country's middle from the map's own outlines, by name with spelling set aside: the middle of its
    largest ring. For the small countries the War Room's list of points leaves out."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    if "shapes" not in _DEP:
        pts = {}
        try:
            L = geo_shapes("countries")
            for nm, _, rings in L["features"]:
                big = max(rings, key=len) if rings else None
                if big:
                    xs, ys = big[0::2], big[1::2]
                    pts[re.sub(r"[^a-z]", "", str(nm).lower())] = ((max(ys) + min(ys)) / 2 / L["scale"], (max(xs) + min(xs)) / 2 / L["scale"])
        except Exception as e:
            log(f"deployments: no outlines ({e})")
        _DEP["shapes"] = pts
    return _DEP["shapes"].get(re.sub(r"[^a-z]", "", name.lower()))


def dmdc_read(raw, asof):
    """U.S. personnel by country from DMDC's report, active duty by service, the Guard and Reserve, and
    civilians, overseas only. count is active duty; guard and civ are kept beside it, never added in."""
    from piquet.reports import as_int  # imported when called: defined later
    rows, out, over = xlsx_rows(raw), [], False
    cols = {"C": "Army", "D": "Navy", "E": "Marine Corps", "F": "Air Force", "G": "Space Force", "H": "Coast Guard"}
    # The National Guard and Reserve (Q is their total) and DoD civilians (W), as the sheet's own columns.
    gcols = {"J": "Army National Guard", "K": "Army Reserve", "L": "Navy Reserve", "M": "Marine Corps Reserve", "N": "Air National Guard",
             "O": "Air Force Reserve", "P": "Coast Guard Reserve"}
    tot = {"active": "I", "guard": "Q", "civ": "W", "all": "X"}
    # The columns are read from the sheet's own header when it has one: reports before Space Force (2020 and
    # earlier) have one column fewer, so every letter after Coast Guard is one earlier.
    head = next((r for r in rows[:15] if (r.get("C") or "").strip().upper() == "ARMY"), None)
    if head:
        keys = sorted((k for k in head if re.fullmatch(r"[A-Z]", k) and k >= "C"), key=lambda k: k)
        blocks, cur = [], []
        for k in keys:
            if (head[k] or "").strip().upper() == "TOTAL":
                blocks.append((cur, k))
                cur = []
            else:
                cur.append(k)
        if len(blocks) >= 3:
            title = lambda k: (head[k] or "").strip().title().replace("Dod", "DoD")
            cols = {k: title(k) for k in blocks[0][0]}
            gcols = {k: title(k) for k in blocks[1][0]}
            tot = {"active": blocks[0][1], "guard": blocks[1][1], "civ": blocks[2][1], "all": chr(ord(blocks[2][1]) + 1)}
    for r in rows:
        a = (r.get("A") or "").strip().upper()
        if a == "OVERSEAS":
            over = True
        elif a.endswith("TOTAL"):
            over = False if a == "OVERSEAS TOTAL" else over
        if not over or not r.get("B") or not (r.get(tot["active"]) or "").isdigit():
            continue
        c = country_name(r["B"])
        if c.lower().startswith("zz") or "unknown" in c.lower():
            continue
        active, total = as_int(r.get(tot["active"]), 0), as_int(r.get(tot["all"]), 0)
        if not total:
            continue
        parts = {cols[k]: as_int(r.get(k), 0) for k in cols if as_int(r.get(k), 0)}
        gparts = {gcols[k]: as_int(r.get(k), 0) for k in gcols if as_int(r.get(k), 0)}
        out.append({"force": "United States", "country": "United States", "kind": "troops", "count": active, "where": c,
                    "what": "Active duty personnel", "detail": ", ".join(f"{k} {v:,}" for k, v in parts.items())
                    + f"; with the Guard, Reserve and civilians {total:,}", "src": "DMDC", "official": True, "asof": asof,
                    "guard": as_int(r.get(tot["guard"]), 0), "guard_detail": ", ".join(f"{k} {v:,}" for k, v in gparts.items()),
                    "civ": as_int(r.get(tot["civ"]), 0),
                    "url": "https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports"})
    return out


# The U.S. at home and abroad, as DoD counts it: CONUS is the 48 contiguous states and DC; Alaska, Hawaii, the
# territories and every post abroad are OCONUS. "Armed Forces Europe/Pacific/Americas" rows are mail addresses
# (APO/FPO), kept as such.
DMDC_NOT_CONUS = {"ALASKA", "HAWAII"}
DMDC_TERR = {"GUAM", "PUERTO RICO", "VIRGIN ISLANDS", "U.S. VIRGIN ISLANDS", "AMERICAN SAMOA", "NORTHERN MARIANA ISLANDS",
             "NORTHERN MARIANAS", "WAKE ISLAND", "JOHNSTON ATOLL", "MIDWAY ISLANDS"}


def dmdc_totals(raw, asof=""):
    """The U.S. forces' own totals from DMDC's report: active duty by service, the Guard and Reserve by component,
    DoD civilians, and where they are (CONUS, Alaska and Hawaii, the territories, mail addresses, abroad), each with
    active, Guard and Reserve, civilians and all. {} when the sheet is not as expected."""
    from piquet.reports import as_int  # imported when called: defined later
    rows = xlsx_rows(raw)
    head = next((r for r in rows[:15] if (r.get("C") or "").strip().upper() == "ARMY"), None)
    if not head:
        return {}
    keys = sorted(k for k in head if re.fullmatch(r"[A-Z]", k) and k >= "C")
    blocks, cur = [], []
    for k in keys:
        if (head[k] or "").strip().upper() == "TOTAL":
            blocks.append((cur, k))
            cur = []
        else:
            cur.append(k)
    if len(blocks) < 3:
        return {}
    title = lambda k: (head[k] or "").strip().title().replace("Dod", "DoD").replace("4Th", "4th")
    tot = {"active": blocks[0][1], "guard": blocks[1][1], "civ": blocks[2][1], "all": chr(ord(blocks[2][1]) + 1)}
    num = lambda r, k: as_int(r.get(k), 0)
    four = lambda r: {k: num(r, c) for k, c in tot.items()}
    places = {p: {"active": 0, "guard": 0, "civ": 0, "all": 0} for p in ("conus", "akhi", "terr", "apo", "abroad")}
    grand, sec, at = None, "", ""
    for r in rows:
        a, b = (r.get("A") or "").strip().upper(), (r.get("B") or "").strip().upper()
        if a.startswith("AS OF"):
            at = (r.get("A") or "").strip()[6:]
        if a in ("UNITED STATES", "OVERSEAS"):
            sec = a
        if a == "GRAND TOTAL":
            grand = r
        if a.endswith("TOTAL") or not b or not (r.get(tot["active"]) or "").strip().isdigit():
            continue
        where = ("abroad" if sec == "OVERSEAS" else "apo" if b.startswith("ARMED FORCES") else "akhi" if b in DMDC_NOT_CONUS
                 else "terr" if b in DMDC_TERR else "conus") if sec else ""
        if where:
            for k, v in four(r).items():
                places[where][k] += v
    if not grand:
        return {}
    return {"asof": asof, "as_of": at, "url": "https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports",
            "active": {"total": num(grand, tot["active"]), "by": {title(k): num(grand, k) for k in blocks[0][0]}},
            "guard": {"total": num(grand, tot["guard"]), "by": {title(k): num(grand, k) for k in blocks[1][0]}},
            "civ": {"total": num(grand, tot["civ"]), "by": {title(k): num(grand, k) for k in blocks[2][0]}},
            "all": num(grand, tot["all"]), "places": places}


def own_forces(name):
    """A country's own forces, each figure with its source: for the United States DMDC's totals (active duty by
    service, the Guard and Reserve, civilians, and CONUS and OCONUS); for every country the World Bank's armed
    forces personnel while it is current; forces.json's current figures, else a current holdings edition's. None when nothing is held."""
    from piquet.balance import bal_latest, bal_meta, hold_figure, FORCES_TIER_WORDS, OLD_SERIES_YEARS  # imported when called: defined later
    out = {"name": name, "rows": [], "split": [], "total": None}
    if name == "United States":
        t = (kv_get("dep_off") or {}).get("dmdc_tot") or {}
        if t.get("active"):
            src = {"src": "DMDC, assigned duty location", "url": t["url"], "year": t.get("as_of") or t.get("asof") or ""}
            out["total"] = dict(src, value=t["active"]["total"], label="Active duty")
            out["rows"] += [dict(src, label=k, value=v, group="Active duty") for k, v in t["active"]["by"].items() if v]
            out["rows"] += [dict(src, label="National Guard and Reserve", value=t["guard"]["total"], group="Guard and Reserve")]
            out["rows"] += [dict(src, label=k, value=v, group="Guard and Reserve") for k, v in t["guard"]["by"].items() if v]
            out["rows"] += [dict(src, label="DoD civilians (appropriated fund)", value=t["civ"]["total"], group="Civilians")]
            P = t["places"]
            oc = {k: sum(P[p][k] for p in ("akhi", "terr", "apo", "abroad")) for k in ("active", "guard", "civ", "all")}
            out["split"] = [dict(src, label=l, **v) for l, v in (("CONUS (48 states and DC)", P["conus"]), ("OCONUS, all", oc), ("Alaska and Hawaii", P["akhi"]),
                                                                ("U.S. territories", P["terr"]), ("Mail addresses (APO/FPO)", P["apo"]), ("Abroad", P["abroad"])) if v["all"]]
    try:
        pe = bal_latest(name, "personnel") if bal_meta().get("on") else None
    except Exception as e:
        log(f"own forces {name}: {e}")
        pe = None
    if pe and pe.get("value") and int(pe.get("year") or 0) >= datetime.now(TZ).year - OLD_SERIES_YEARS:     # an older series figure is not current
        proof = pe.get("proof") or {}
        r = {"label": "Armed forces personnel", "value": pe["value"], "year": str(pe.get("year") or ""), "group": "All services",
             "src": pe.get("src") or "World Bank (IISS)", "url": proof.get("url") or ""}
        out["rows"].append(r)
        if not out["total"]:
            out["total"] = r
    for key in ("personnel:active", "personnel:reserve", "personnel:paramilitary", "personnel:authorized"):     # forces.json, else a current holdings edition
        f = hold_figure(name, key)
        if not f:
            continue
        c = f["cites"][0]
        src = (c["title"] if c.get("title", "").startswith(c["publisher"]) else c["publisher"] + (f", {c['title']}" if c.get("title") else "")) + (f", via {c['via']}" if c.get("via") else "")
        grp = FORCES_TIER_WORDS.get(f.get("tier"), "") if f.get("forces") else c["publisher"]
        for k in f.get("kids") or []:
            out["rows"].append({"label": k["label"], "value": k["value"], "year": k.get("as_of") or k["year"], "group": grp, "src": src, "url": k["cites"][0]["url"]})
        if f["value"] is None:
            continue
        out["rows"].append({"label": f["label"], "value": f["value"], "year": f.get("as_of") or f"{f['year']} edition", "group": grp, "src": src, "url": c["url"]})
        if key == "personnel:active" and (not out["total"] or name != "United States"):
            out["total"] = dict(out["rows"][-1], label="Active")    # forces.json's best current figure before the old series
    return out if out["rows"] else None


def region_forces(name):
    """A region of countries (as the lexicon groups them) for a map zoomed far out: each country with its own forces'
    total and its source, the largest first."""
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    reg = country_region(name) or ""
    if not reg:
        return {"region": "", "countries": []}
    out = []
    for c in sorted(set(LEX["regions"].get(reg) or {}) & set(COUNTRY_PTS)):
        o = own_forces(c)
        t = (o or {}).get("total")
        out.append({"name": c, "total": t["value"] if t else None, "label": t["label"] if t else "", "src": t["src"] if t else "", "url": t["url"] if t else "",
                    "year": t["year"] if t else ""})
    out.sort(key=lambda x: -(x["total"] or 0))
    return {"region": reg, "countries": out, "total": sum(x["total"] or 0 for x in out)}


def usni_read(text):
    """U.S. carriers and amphibious ships from the newest Fleet Tracker: each capital ship under the heading
    of where it is, with what the tracker says of it."""
    items = re.findall(r"<item>(.*?)</item>", text, re.S)
    if not items:
        return [], ""
    it = items[0]
    link = (re.search(r"<link>(.*?)</link>", it) or [None, ""])[1]
    title = html.unescape((re.search(r"<title>(.*?)</title>", it) or [None, ""])[1])
    asof = (re.search(r"<pubDate>(.*?)</pubDate>", it) or [None, ""])[1]
    try:
        asof = parsedate_to_datetime(asof).astimezone(TZ).date().isoformat()
    except (TypeError, ValueError):
        asof = ""
    c = (re.search(r"<content:encoded><!\[CDATA\[(.*?)\]\]>", it, re.S) or [None, ""])[1]
    parts = re.split(r"<h[1-6][^>]*>(.*?)</h[1-6]>", c)
    out, seen = [], set()
    for i in range(1, len(parts), 2):
        head = html.unescape(re.sub(r"<[^>]+>", "", parts[i])).strip()
        if not head.lower().startswith("in "):
            continue
        where = re.sub(r"^in (the )?", "", head, flags=re.I).strip()
        for p in re.findall(r"<p[^>]*>(.*?)</p>", parts[i + 1], re.S):
            t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", p))).strip()
            for m in re.finditer(r"USS ([A-Z][\w.'’ –-]{2,40}?) \((CVN|LHA|LHD)[- ](\d+)\)", t):
                ship = f"USS {m.group(1).strip()} ({m.group(2)}-{m.group(3)})"
                tail = t[m.end():m.end() + 220]
                if ship in seen or not re.match(r"[^.]{0,150}\b(is|are|remains?|arrived|departed|operating|transiting|returned|left|got underway)\b", tail):
                    continue
                seen.add(ship)
                sent = re.split(r"(?<=[.!?])\s", t[m.start():])[0]
                out.append({"force": "United States", "country": "United States", "kind": "carrier" if m.group(2) == "CVN" else "amphib",
                            "count": 1, "where": where, "what": ship, "detail": sent[:240], "src": "USNI News Fleet Tracker",
                            "official": True, "asof": asof, "url": link})
    return out, title


def un_read(rows, asof, missions=None):
    """UN peacekeepers and other uniformed personnel by mission, from the UN's monthly figures: one row a
    mission, placed in the country the mission serves, with every contributing country's share kept in parts.
    Missions deployments.json does not place come back by name in the second value."""
    missions = dep_file().get("un_missions") or {} if missions is None else missions
    by = {}
    for r in rows or []:
        m = str(r.get("mission_acronym") or "").strip()
        n = int(round((r.get("male_personnel") or 0) + (r.get("female_personnel") or 0)))
        if not m or n <= 0:
            continue
        b = by.setdefault(m, {"n": 0, "by": Counter(), "types": Counter()})
        b["n"] += n
        b["by"][country_name(str(r.get("contributing_country") or "")) or "Unknown"] += n
        b["types"][str(r.get("personnel_type") or "Other")] += n
    out, unplaced = [], []
    for m, b in sorted(by.items(), key=lambda kv: -kv[1]["n"]):
        if m not in missions:
            unplaced.append(m)
            continue
        where, name = missions[m][0], missions[m][1]
        top = b["by"].most_common()
        out.append({"force": "United Nations", "country": "United Nations", "kind": "troops", "count": b["n"], "where": where,
                    "what": f"{m}: {name}", "group": "peacekeeping", "mission": m,
                    "detail": ", ".join(f"{k} {v:,}" for k, v in b["types"].most_common()) + ". From "
                    + ", ".join(f"{k} {v:,}" for k, v in top[:12]) + (f" and {len(top) - 12} more countries" if len(top) > 12 else ""),
                    "parts": [{"force": k, "count": v} for k, v in top],
                    "src": "UN Peacekeeping", "official": True, "asof": asof, "url": UN_PAGE})
    return out, unplaced


def nato_read(text):
    """NATO's eastern-flank battlegroups as its Forward Land Forces page lists them: the host, the framework
    nation and the contributing nations of each, and the month the list is as of. NATO gives no headcount,
    so a row's count is empty."""
    t = html.unescape(html.unescape(text or "")).replace("\xa0", " ")
    asof = ""
    m = re.search(r"As of (\w+) (\d{4}), the \w+ battlegroups", t)
    if m:
        try:
            asof = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%B %Y").strftime("%Y-%m")
        except ValueError:
            asof = m.group(2)
    out, seen = [], {}
    for m in re.finditer(r"<u>\s*Host nation\s*</u>(.*?)</p>", t, re.S):
        s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", m.group(1))).replace("\\r\\n", " ")
        parts = [p.strip(" :|") for p in re.split(r"\|\s*(Framework nations?|Contributing nations?)\s*\|", s)]
        host = country_name(re.sub(r"[|:]", " ", parts[0]).strip())
        fw = parts[parts.index("Framework nation") + 1] if "Framework nation" in parts else ""
        co = next((parts[i + 1] for i, p in enumerate(parts) if p.startswith("Contributing")), "")
        clean_list = lambda x: [country_name(re.sub(r"^the ", "", c.strip(" |:"))) for c in re.split(r",|\band\b", re.sub(r"[|]", " ", x)) if c.strip(" |:")]
        fws, cos = clean_list(fw), clean_list(co)
        if not host or (host in seen and len(seen[host]["nations"]) >= len(set([host] + fws + cos))):
            continue
        if host in seen:
            out.remove(seen[host])
        seen[host] = row = {"force": "NATO", "country": "NATO", "kind": "troops", "count": 0, "nocount": True, "where": host,
                    "what": "NATO multinational battlegroup", "group": "military",
                    "detail": f"Host nation {host}; framework nation {', '.join(fws) or 'not listed'}; contributing nations {', '.join(cos) or 'none listed'}. NATO publishes no headcount.",
                    "nations": sorted(set([host] + fws + cos)), "framework": fws,
                    "src": "NATO", "official": True, "asof": asof, "url": NATO_FLF}
        out.append(row)
    return sorted(out, key=lambda x: x["where"])


def un_cycle(cur):
    """The UN's newest month when it is a week since the last look: the small by-country file gives the
    month, then that month's rows by mission are read once."""
    from piquet.reports import as_int  # imported when called: defined later
    _, t = fetch(UN_DATA.format("DPO-UCLATEST", ""))
    latest = max((as_int(r.get("last_reporting_date"), 0) for r in json.loads(t) if isinstance(r, dict)), default=0)
    if not latest:
        raise ValueError("no reporting date in the UN's file")
    month = datetime.fromtimestamp(latest / 1000, timezone.utc).date().isoformat()
    if month != cur.get("un_asof") or not cur.get("un"):
        _, t = fetch(UN_DATA.format("DPO-UCHISTORICAL", f"?filter=last_reporting_date:{month}&per_page=5000"))
        rows, unplaced = un_read(json.loads(t), month)
        if rows:
            cur.update(un=rows, un_asof=month, un_unplaced=unplaced)


def dep_cycle(force=False):
    """Reads the official counts when due: DMDC's list of reports once a week and its file when a new one
    is up; the Fleet Tracker when the last one is a week old, once a day at most."""
    dep_on = family_on("deployments")      # turned off on its acceptance pack: agencies and balance still run
    from piquet.reports import as_int  # imported when called: defined later
    cur = kv_get("dep_off") or {}
    now, errs = time.time(), {}
    old = (cur.get("dmdc") and not all("guard" in x for x in cur["dmdc"])) or not cur.get("dmdc_tot")
    if dep_on and (force or old or now - cur.get("dmdc_at", 0) > 7 * 86400):
        try:
            _, t = fetch(DMDC_PAGE)
            docs = [d for x in (json.loads(t).get("data") or {}).get("pageItemList") or [] for d in (x.get("siadDocumentList") or [])
                    if d.get("groupName") == "milRegionCountry" and str(d.get("fileName") or "").endswith(".xlsx")] if t.strip().startswith("{") else []
            if not docs:
                docs = [{"fileName": m.group(1), "position": as_int(m.group(2), 0), "displayName": ""} for m in
                        re.finditer(r'"fileName":\s*"(DMDC_Website_Location_Report_\d+\.xlsx)".{0,200}?"position":\s*(\d+)', t)]
            new = max(docs, key=lambda d: as_int(d.get("position"), 0)) if docs else None
            # Read again when new, or when the kept rows are from before the Guard and Reserve were kept.
            if new and (new["fileName"] != cur.get("dmdc_file") or not all("guard" in x for x in cur.get("dmdc") or [{}]) or not cur.get("dmdc_tot")):
                _, raw, _ = fetch_bytes(DMDC_FILE.format(quote(new["fileName"])))
                asof = str(new.get("position") or "")
                asof = f"{asof[:4]}-{asof[4:6]}-{asof[6:8]}" if re.fullmatch(r"\d{8}", asof) else ""
                rows = dmdc_read(raw, asof)
                if rows:
                    cur.update(dmdc=rows, dmdc_file=new["fileName"], dmdc_asof=asof)
                tt = dmdc_totals(raw, asof)
                if tt:
                    cur["dmdc_tot"] = tt
            cur["dmdc_at"] = now
        except Exception as e:
            errs["DMDC"] = str(e)[:200]
            log(f"deployments DMDC: {e}")
    if dep_on and (force or (now - cur.get("usni_at", 0) > 86400 and (not cur.get("usni_asof") or
                                                                    (datetime.now(TZ).date() - datetime.fromisoformat(cur["usni_asof"]).date()).days >= 6))):
        try:
            _, t = fetch(USNI_FEED)
            rows, title = usni_read(t)
            if rows:
                cur.update(usni=rows, usni_asof=rows[0]["asof"], usni_title=title)
                cur["usni_at"] = now
            else:
                cur["usni_at"] = now - 86400 + 3 * 3600    # nothing read: try again in 3 hours, not tomorrow
        except Exception as e:
            errs["USNI"] = str(e)[:200]
            log(f"deployments USNI: {e}")
    if dep_on and (force or now - cur.get("un_at", 0) > 7 * 86400):
        try:
            un_cycle(cur)
            cur["un_at"] = now
        except Exception as e:
            errs["UN"] = str(e)[:200]
            log(f"deployments UN: {e}")
    if dep_on and (force or now - cur.get("nato_at", 0) > 7 * 86400):
        try:
            _, t = fetch(NATO_FLF)
            rows = nato_read(t)
            if rows:
                cur.update(nato=rows, nato_asof=rows[0]["asof"])
            else:
                errs["NATO"] = "The page no longer lists the battlegroups the way Piquet reads them."
            cur["nato_at"] = now
        except Exception as e:
            errs["NATO"] = str(e)[:200]
            log(f"deployments NATO: {e}")
    # U.S. agencies' offices abroad, from the archive's copies of their lists, once a month (about 2 MB).
    if family_on("agencies") and (force or now - cur.get("agencies_at", 0) > 30 * 86400):
        try:
            from piquet.warroom import agencies_archive_refresh  # imported when called: defined later
            agencies_archive_refresh()
            cur["agencies_at"] = now
        except Exception as e:
            errs["Agencies"] = str(e)[:200]
            log(f"agencies: {e}")
    # The military balance (SIPRI, World Bank), once a month once the reader has filled it the first time.
    try:
        from piquet.balance import bal_due, bal_refresh  # imported when called: defined later
        if bal_due() and family_on("balance"):
            bal_refresh()
    except (PullStopped, DataCapReached):
        raise
    except Exception as e:
        errs["Balance"] = str(e)[:200]
        log(f"balance: {e}")
    cur["errors"] = errs
    kv_set("dep_off", cur)
    return sum(len(cur.get(k) or []) for k in ("dmdc", "usni", "un", "nato"))


DEP_WORDNUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "a dozen": 12, "dozen": 12}
DEP_NUM = (r"(?P<n>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|(?:a )?dozen|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
           r"(?P<mul>\s*(?:thousand|million|k)\b)?")
DEP_TROOP = (r"troops|soldiers|service ?members|servicemembers|marines|sailors|personnel|fighters|mercenaries|paratroopers|"
             r"special forces|commandos|military advisers|military advisors|peacekeepers|reservists|airmen|guardsmen")
DEP_AIR = r"fighter jets|fighters jets|warplanes|combat aircraft|aircraft|jets|F-35s|F-16s|F-15s|F-22s|helicopters|Apaches"
# Equipment the news counts, each to its kind: air defence batteries, armour, warships.
DEP_EQUIP = {"airdefense": r"(?:Patriot|THAAD|NASAMS|IRIS-T|SAMP/T|Iron Dome|Aegis Ashore|air[- ]defen[cs]e)(?: missile)? (?:batteries|battery|systems|units|sites)",
             "interceptors": r"(?:Patriot |THAAD |SM-3 |SM-6 |Standard Missile |air[- ]defen[cs]e )?interceptors|SM-3s|SM-6s|Patriot missiles",
             "bombers": r"(?:strategic |stealth |long-range )?bombers|B-52s|B-1s|B-1Bs|B-2s|B-21s",
             # Plain "tankers" in the news are mostly oil tankers (a shadow fleet seized off a coast): only refuelling ones.
             "tankers": r"(?:aerial |refueling |refuelling |air[- ]refuel(?:l)?ing |KC-135 |KC-46 |KC-46A |KC-10 |KC-30 |Stratotanker )tankers|KC-135s|KC-46s|KC-10s|Stratotankers",
             # Only named surveillance and strike types: a plain "drones" in war reporting is nearly always an attack.
             "drones": r"MQ-9s|MQ-9 Reapers|MQ-9 Reaper drones|Reaper drones|Reapers|RQ-4s|RQ-4 Global Hawks|Global Hawks|MQ-4Cs|Tritons",
             "artillery": r"(?:howitzers|artillery (?:pieces|systems|guns)|rocket launchers|MLRS|ATACMS launchers)",
             "armor": r"(?:Abrams |main battle )?tanks|armou?red vehicles|infantry fighting vehicles|Bradleys|Strykers|HIMARS(?: launchers)?",
             "ships": r"warships|destroyers|frigates|cruisers|submarines|(?:navy|naval) vessels|navy ships"}
# Words a report puts between the figure and the troops: "9,000 more US troops", "7,000 US military personnel".
DEP_FILL = r"more|additional|extra|fresh|new|military|combat|ground|elite|active-duty|allied|foreign|regular"
DEP_RX = re.compile(r"(?:about|around|some|nearly|more than|over|up to|roughly|at least|an estimated|approximately|between)?\s*\b"
                    + r"(?:(?P<lo>\d{1,3}(?:,\d{3})+|\d+)(?P<lomul>\s*(?:thousand|k)\b)?\s*(?:to|and|-|–)\s*)?" + DEP_NUM
                    + r"(?:-strong|-member|-man)?\s+(?P<adj>(?:(?:(?-i:[A-Z][\w.'-]+)|(?-i:" + DEP_FILL + r"))\s){0,4})(?P<noun>" + DEP_TROOP + "|" + DEP_AIR + "|" + "|".join(DEP_EQUIP.values()) + r")\b", re.I)
DEP_CUE_WORDS = ["deploy*", "station*", "sent", "send*", "arriv*", "based", "rotation*", "rotat*", "buildup", "build-up", "massing", "massed",
                         "amass*", "reinforce*", "dispatch*", "position*", "withdraw*", "pull out", "pulled out", "fighting alongside", "fight for",
                         "garrison*", "contingent", "presence", "surge", "redeploy*", "moved", "moving", "heading", "headed", "head to", "heads to",
                         "sail*", "bound for", "en route", "on their way", "aboard", "hosts", "hosting", "hosted", "mobiliz*", "mobilis*", "remain in",
                         "remain deployed", "assigned"]
DEP_NOT_WORDS = ["used", "launched", "fired", "attack*", "struck", "shot down", "intercept*", "downed", "destroyed", "deliver*", "purchas*", "acquir*", "buy", "buys", "buying", "bought", "deal valued", "ordered", "order of", "arms sale*", "sold", "batch", "contract*", "budget*", "produc*", "manufactur*", "killed", "wounded", "dead", "died", "casualt*", "captured", "prisoner*", "POWs", "lost", "injured", "missing", "executed",
                         "arrested", "detained", "dismissed", "recruit*", "trained", "train", "graduat*", "cut", "laid off", "layoffs", "jobs",
                         "police", "paramilitary", "cancel*", "losses", "surrender*", "media personnel", "medical personnel",
                         "interviews", "interviewed", "film", "films", "filmed", "documentary", "exercise*", "drill*", "wargam*", "decree*",
                         "expand the military", "expanding the military", "expand its military", "expanding its military",
                         "expand the army", "expanding the army", "expand its army", "expanding its army",
                         "stranded", "seafarer*", "repatriat*", "merchant", "hostage*",
                         # a figure someone denies is no figure of forces there ("denied reports that it plans to deploy 15,000")
                         "denied", "denies", "deny", "denying", "refut*", "rejected reports", "no plans", "no plan to", "rumor*", "rumour*"]
# The rules news estimates are read by: when it changes, every kept row is read again from its sentence at once
# (rows misread before a fix stayed while pulls were paused and no new picture came).
DEP_NEWS_RULES = 3       # 3: a denied figure
# U.S. carriers the news names ("the George H W Bush and the George Washington"): a name, with carrier words in the
# same sentence, is a carrier the report puts in the area, listed as reported.
US_CARRIERS = (("Nimitz", "CVN-68"), ("Dwight D. Eisenhower", "CVN-69"), ("Carl Vinson", "CVN-70"), ("Theodore Roosevelt", "CVN-71"),
               ("Abraham Lincoln", "CVN-72"), ("George Washington", "CVN-73"), ("John C. Stennis", "CVN-74"), ("Harry S. Truman", "CVN-75"),
               ("Ronald Reagan", "CVN-76"), ("George H.W. Bush", "CVN-77"), ("Gerald R. Ford", "CVN-78"))
US_CARRIER_RX = [(nm, hull, re.compile(r"\b(?:USS\s+)?" + r"\.?\s*".join(re.escape(p_) for p_ in nm.replace(".", " ").split()) + r"\b", re.I))
                 for nm, hull in US_CARRIERS]
US_CARRIER_CUE = re.compile(r"\b(?:USS|(?:super)?carriers?|strike groups?|aircraft carriers?|CVN)\b", re.I)
US_AREA_CUE = re.compile(r"\b(?:region|presence|deploy\w*|arriv\w*|sail\w*|in the area)\b", re.I)
# A country these words come next to is the one forces act against, or the one reporting, not theirs or where they go:
# "Trump vows Iran war", "strikes on Iran", "to combat the Houthis", "according to the United States".
DEP_HOSTILE_BEFORE = re.compile(r"(?:\b(?:war|wars|strikes?|attacks?|assaults?|bombing|raids?|invasion|offensive|pressure|sanctions|threats?)\s+(?:on|against|with|in)"
                                r"|\baccording to|\bagainst|\bcombat(?:ing)?|\bfight(?:ing)?|\bannihilat\w*|\binvad\w*|\bbomb(?:ing)?|\bdeter(?:ring)?|\bconfront\w*)"
                                r"\s+(?:the\s+)?[\"“”']?$", re.I)
DEP_HOSTILE_AFTER = re.compile(r"^[\"“”']?\s+(?:war|strikes?|attacks?|assault|offensive|invasion|bombing|threat)\b", re.I)


def dep_rx(k):
    """The words that say forces are there or going (cue), and those that say a figure is about something else (not)."""
    from piquet.analysis import compile_terms  # imported when called: defined later
    key = "rx_" + k
    if key not in _DEP:
        _DEP[key] = compile_terms(DEP_CUE_WORDS if k == "cue" else DEP_NOT_WORDS)
    return _DEP[key]


# "Poland currently hosts around 10,000 U.S. soldiers": the country before hosts is where they are.
DEP_HOST = re.compile(r"\b((?:[A-Z][\w.'’-]+)(?:\s[A-Z][\w.'’-]+){0,2})\s+(?:\w+ly\s+)?(?:hosts|hosted|is hosting|has hosted|hosting|is home to)\b[^.]{0,40}$")
DEP_LEAVE = re.compile(r"\b(?:withdraw\w*|pull(?:s|ed|ing)? (?:out|back)|pull\w* \d|evacuat\w*|leav\w*|exit\w*|remov\w*|draw\w* down|drawdown|redeploy\w*|brought home|bring\w* home|return\w* home)\b", re.I)
DEP_PLACE = re.compile(r"\b(?P<prep>in|to|into|across|near|at|inside|on|off|along|from|for)\s+(?:the\s+)?(?P<place>(?:[A-Z][\w'’-]+)(?:\s(?:of\s)?[A-Z][\w'’-]+){0,3})")


def dep_groups_rx():
    if "rx" not in _DEP:
        f = dep_file()
        _DEP["rx"] = ([(g, TermMatch(g["terms"])) for g in f.get("groups") or []],
                      [(c, TermMatch(c["terms"])) for c in f.get("carriers") or []])
    return _DEP["rx"]


def dep_town(text):
    """The first town a text names in a War Room theater's countries (cities.json, and GeoNames' towns when
    downloaded, in any of their names): (lat, lon, name, country), or None. "Russia sent 1,000 troops to reinforce
    its assault on Pokrovsk" puts them at Pokrovsk, in Ukraine."""
    from piquet.warroom import load_theaters, city_match  # imported when called: defined later
    world = (-180.0, -85.0, 180.0, 85.0)
    cs = sorted({c for t in load_theaters() for c in t.get("countries") or []})
    try:
        got = city_match(text, world, cs) if cs else None
        if not got:
            return None
        for c in cs:
            one = city_match(text, world, [c])
            if one and one[2] == got[2]:
                return (got[0], got[1], got[2], c)
    except Exception as e:
        log(f"troop places: {e}")
    return None


DEP_BORDER = re.compile(r"\b(?:near|along|on|at|by|toward|towards|to)\s+(?:the\s+|its\s+|their\s+)?(?:\w+\s+)?(?:border|frontier)s?\b", re.I)


def dep_where(sent, after, r, who=""):
    """Where a sentence puts a force: the first country or sea it names after the number (not the force's own),
    then any country named after it ("sent 10,000 troops to help Russia retake Kursk"), else the event's country."""
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    from piquet.warroom import load_theaters  # imported when called: defined later
    terms = dep_country_terms()
    for m in DEP_PLACE.finditer(after):
        name = m.group("place")
        if DEP_HOSTILE_BEFORE.search(after[:m.end("prep")]) or DEP_HOSTILE_BEFORE.search(after[:m.start("place")]):
            continue  # "resuming strikes on Iran"
        if m.group("prep") == "from" and not DEP_LEAVE.search(sent[:len(sent) - len(after)] + " " + after[:m.start()]):
            continue  # where they come from (bought from, sent from), not where they are; but "withdraw troops from Somalia" is
        if m.group("prep") == "for" and not re.search(r"\b(?:sail\w*|bound|head\w*|leav\w*)\s+$", after[:m.start()], re.I):
            continue  # only "sets sail for", "bound for", "heading for"
        if m.group("prep") == "near" and name in COUNTRY_PTS:
            continue  # "near Ukraine" is outside it
        for cut in range(len(name.split()), 0, -1):
            n = " ".join(name.split()[:cut])
            got = (n if n not in terms or n in COUNTRY_PTS else terms[n.lower()]) if dep_point(n) else terms.get(n.lower(), "")
            if got and got != who:
                return got
            if got:
                break
    # A country the force goes to help, join or support: "sent 10,000 troops to help Russia retake Kursk".
    ws = re.findall(r"\b(?:help|helping|join|joining|support|supporting|aid|aiding|assist|assisting|bolster|bolstering|reinforce|reinforcing)\s+(?:the\s+)?"
                    r"([A-Z][\w.'’-]*(?:\s[A-Z][\w.'’-]*){0,2})", after[:160])
    for w in ws:
        for cut in range(len(w.split()), 0, -1):
            n = " ".join(w.split()[:cut]).rstrip(".,")
            if n.lower() in terms and terms[n.lower()] in COUNTRY_PTS and terms[n.lower()] != who and n not in (dep_file().get("actors") or {}):
                return terms[n.lower()]
    # A place the sentence sends them to before the figure: "sending a strike group to the Middle East, adding 9,000 to 10,000 troops".
    before = sent[:len(sent) - len(after)] if sent.endswith(after) else ""
    for m in reversed(list(DEP_PLACE.finditer(before))):
        if m.group("prep") not in ("to", "into", "in", "inside") or DEP_HOSTILE_BEFORE.search(before[:m.start("place")]):
            continue
        n = m.group("place")
        got = (n if n not in terms or n in COUNTRY_PTS else terms[n.lower()]) if dep_point(n) else terms.get(n.lower(), "")
        if got and got != who and n not in (dep_file().get("actors") or {}):
            return got
    # A sentence that names no place is not put in a theater's country or the story's own ("Poland ...
    # sent 10,000 troops to guard critical infrastructure ... closed Russia's last consulate" was read as Poland's
    # troops in Ukraine). Only a force with no country of its own (a group) falls back, and only to a theater the
    # sentence names; and never to a place it says they are only near ("near the border with Ukraine").
    if DEP_BORDER.search(after):
        return ""
    town = dep_town(after)
    if town and town[3] != who:
        return town[3]
    if who and (who in COUNTRY_PTS or dep_point(who)):
        return ""
    # A group's sentence naming a theater's place: that place's own country, never simply the theater's first
    # ("Caracas" put a count in Colombia, first of Colombia and Venezuela).
    for th in load_theaters():
        if th["_trx"].search(" " + sent + " ") and th.get("countries"):
            if len(th["countries"]) == 1:
                return th["countries"][0]
            town = dep_town(sent)
            return town[3] if town and town[3] in th["countries"] and town[3] != who else ""
    ev = ((r.get("countries") or [""])[:1] or [""])[0]
    # The story's own country stands in only when the sentence names no place; an adversary's forces are not put in
    # the United States or an ally that way ("Russian tanks" in a story filed under the United States, or a Georgia
    # story read as the state): such a sentence names its place, or it is not about forces there.
    if ev and who and sym_aff(who) == "H" and sym_aff(ev) == "F":
        return ""
    return ev


DEP_REGION_AM = re.compile(r"\b(?:Latin|South|Central|North|Pan|Meso)[ -]Americans?\b")


def dep_force(adj, sent, before="", noun=""):
    """Whose forces a sentence counts: a group the news names with them, the country the words before
    the noun name (North Korean troops), else the last country the sentence names before the number
    (The Pentagon is sending 2,000 Marines)."""
    for g, rx in dep_groups_rx()[0]:
        if rx.search(" " + (adj or "") + noun + " "):
            return g["name"], g.get("country") or "", g.get("kind") or "armed group"
    terms = dep_country_terms()
    # "the Latin American leader deployed 2,500 troops" is not the United States (Salvadoran troops
    # in Haiti were read as U.S.). Blanked to the same length, so positions in the text stay where they were.
    blank = lambda t: DEP_REGION_AM.sub(lambda m: " " * len(m.group(0)), t or "")
    adj, before = blank(adj), blank(before)

    def named(text):
        """The countries a text names, with where each ends, leaving out one it names as a target."""
        ws = list(re.finditer(r"[A-Za-z][\w.'’-]*", text))
        hits, i = [], 0
        while i < len(ws):
            for n in (3, 2, 1):
                if i + n > len(ws):
                    continue
                w = text[ws[i].start():ws[i + n - 1].end()].rstrip(",")
                if w.lower() not in terms:
                    w = w.rstrip(".")   # "U.S." keeps its period; "Poland." loses it
                if w.lower() not in terms and re.search(r"['’]s$", w):
                    w = w[:-2]   # "El Salvador’s hardline president"
                if w.lower() in terms and w[0].isupper():
                    end = ws[i].start() + len(w)
                    if not (DEP_HOSTILE_BEFORE.search(text[:ws[i].start()]) or DEP_HOSTILE_AFTER.search(text[end:])):
                        hits.append((terms[w.lower()], end))
                    i += n - 1
                    break
            i += 1
        return hits
    a = named(adj or "")
    if a:
        return a[0][0], a[0][0], "military"
    # The later of a group and a country named before the number: "Pakistan dispatched ... to combat the Houthis" is Pakistan's.
    tail = before[-80:]
    best = (named(before)[-1:] or [("", -1)])[0]
    best = (best[0], best[1] - (len(before) - len(tail)), None)
    for g, rx in dep_groups_rx()[0]:
        for gm in rx.finditer(tail):
            if gm.end() > best[1] and not DEP_HOSTILE_BEFORE.search(tail[:gm.start() + (1 if tail[gm.start():gm.start() + 1] == " " else 0)]):
                best = (g["name"], gm.end(), g)
    if best[2]:
        return best[0], best[2].get("country") or "", best[2].get("kind") or "armed group"
    return (best[0], best[0], "military") if best[0] else ("", "", "")


DEP_ABBR = {"u.s", "u.k", "u.n", "e.u", "gen", "lt", "col", "maj", "sgt", "adm", "capt", "cmdr", "mr", "mrs", "ms", "dr", "st", "no", "gov", "sen",
            "rep", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "approx", "est", "inc", "corp", "vs"}


def dep_sentences(text):
    """A report's sentences, not cut after U.S., Gen. or a single initial: "The U.S. military is sending 9,000 troops" stays one."""
    out, cur = [], ""
    for part in re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”’)])|(?<=[.!?]\[\d\])|(?<=[.!?]\[\d\d\]))\s+", text or ""):
        cur = cur + " " + part if cur else part
        last = (re.search(r"([\w.]+)[.!?]$", cur) or [None, ""])[1].lower().rstrip(".")
        if part and not (last in DEP_ABBR or (len(last) == 1 and last.isalpha())):
            out.append(cur)
            cur = ""
    return out + ([cur] if cur else [])


def dep_bodies(urls):
    """The stored text of these reports, by url: the news says where most forces are well past the lede."""
    urls = [u for u in urls if u]
    if not urls:
        return {}
    try:
        q = "SELECT url, body FROM articles WHERE url IN (%s)" % ",".join("?" * len(urls))
        return {u: (b or "")[:DEP_BODY] for u, b in db().execute(q, urls).fetchall()}
    except sqlite3.Error:
        return {}


DEP_SAME_PLACE = {"Mideast": "Middle East"}   # headline names for a place, kept as one row
DEP_BODY = 6000   # characters of each report's text read for figures


DEP_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def dep_old(sent, year):
    """Whether a sentence is history: it names a year two or more back that isn't "since" one (Bush sent 150,000 soldiers in 2003)."""
    if any(int(y) < year - 1 and not re.search(r"since\s+(?:\w+\s+)?$", sent[:m.start()], re.I)
           for m in re.finditer(r"\b(19\d\d|20\d\d)\b", sent) for y in [m.group(1)]):
        return True
    # An earlier month of this year, two or more back ("After the June earthquakes ... 2,000 US troops were deployed",
    # read in November): that deployment, not today's. "since June" and "by January" are not history.
    now = datetime.now(TZ)
    if now.year == year:
        for m in re.finditer(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\b", sent):
            mo = DEP_MONTHS.index(m.group(1)) + 1
            if mo <= now.month - 2 and not re.search(r"\b(?:since|by|until|before|next|from|through|till|starting)\s+(?:\w+\s+)?$", sent[:m.start()], re.I) \
                    and not (m.group(1) == "May" and not re.search(r"\b(?:in|after|during|on|of|late|early|mid)\s+(?:the\s+)?$", sent[:m.start()], re.I)):
                return True
    # Dated in an earlier year outright ("In November 2025, Poland ... sent 10,000 troops"; "in late 2025"), not "since".
    return any(int(m.group(1)) < year for m in re.finditer(r"(?<!since )(?<!Since )\b(?:in|In|by|By|during|During)\s+(?:(?:early|late|mid|mid-)\s*)?(?:(?:January|February|March|April|May|June|July|August|"
               r"September|October|November|December)\s+)?(?:\d{1,2},?\s+)?(20\d\d)\b", sent))


def dep_from_sentence(sent, r, m, asof):
    """The estimates one sentence gives: (force, kind, count, place) with what it says, each as dep_news_scan keeps it."""
    out = []
    for dm in DEP_RX.finditer(sent):
        mul = lambda g: 1000 if g in ("thousand", "k") else 1_000_000 if g == "million" else 1
        nw = dm.group("n").lower()
        num = (DEP_WORDNUM[nw] if nw in DEP_WORDNUM else float(nw.replace(",", ""))) * mul((dm.group("mul") or "").strip().lower())
        lo = float(dm.group("lo").replace(",", "")) * mul((dm.group("lomul") or dm.group("mul") or "").strip().lower()) if dm.group("lo") else num
        lo = lo if lo <= num else num
        noun = dm.group("noun").lower()
        kind = ("aircraft" if re.fullmatch(DEP_AIR, noun, re.I) else
                next((k_ for k_, rx_ in DEP_EQUIP.items() if re.fullmatch(rx_, noun, re.I)), "troops"))
        if nw in DEP_WORDNUM and kind in ("troops", "aircraft", "drones", "interceptors"):
            continue  # "two soldiers", "three jets": a scene, not a count
        if num < 2 or num > 2_000_000 or (kind == "troops" and num < 20) or (1900 <= num <= 2100 and not dm.group("mul") and "," not in dm.group("n")):
            continue
        st = dm.start("lo") if dm.group("lo") else dm.start("n")
        if st and (sent[st - 1] in "-–/$£€" or sent[st - 1].isalpha()):
            continue  # a designation (B-52, F-16) or money, not a count
        who, home, gk = dep_force(dm.group("adj") or "", sent, sent[:dm.start()], dm.group("noun"))
        if not who:
            continue
        host = DEP_HOST.search(sent[:dm.start()])
        if host and dep_country_terms().get(host.group(1).lower()) == who:
            continue   # "Poland hosts 10,000 soldiers" with no owner named: the host is not whose they are
        where = dep_country_terms().get(host.group(1).lower()) if host else dep_where(sent, sent[dm.end():], r, who)
        where = DEP_SAME_PLACE.get(where, where)
        if not where or where == who or where == home:
            continue
        town = dep_town(sent[dm.end():])
        at = [round(town[0], 4), round(town[1], 4), town[2]] if town and town[3] == where else None
        out.append({"force": who, "country": home, "kind": kind, "count": int(num), "lo": int(lo), "where": where, "at": at,
                    "what": f"{dm.group('lo') + ' to ' if dm.group('lo') else ''}{dm.group('n')}{dm.group('mul') or ''} {noun}",
                    "detail": sent[:280], "src": m.get("source") or "News", "official": False, "url": m.get("url") or "",
                    "ev": r["id"], "asof": asof, "group": gk, "basis": dep_basis_text(sent) if kind == "troops" else "deployed",
                    "said_by": dep_said_by(sent), "item": noun if kind not in ("troops",) else ""})
    return out


def dep_proof(x):
    """What a count's card shows so its reading can be checked: the sentence it was read from, its address, and
    whether the report named a place inside the country (a news estimate that did not is drawn at the country's
    middle and said to be "place not named", so the outlet's name is never taken for the place)."""
    places = dep_file().get("places") or {}
    return {"detail": (x.get("detail") or "")[:280] if not x.get("official") else "", "url": x.get("url") or "",
            "wide": bool(not x.get("official") and x.get("kind") != "carrier" and x.get("where") and x.get("where") not in places and not x.get("at")),
            "town": (x.get("at") or [None, None, ""])[2] if isinstance(x.get("at"), list) else ""}


def dep_still_reads(x):
    """Whether a kept news estimate still reads the same from its own sentence under today's rules, so a misreading
    fixed later ("Poland hosts 10,000 U.S. soldiers" once read as Poland's) leaves the kept rows too."""
    if x.get("kind") == "carrier" or not x.get("detail"):
        return True
    sent = x["detail"]
    if not dep_rx("cue").search(sent) or dep_rx("not").search(sent) or dep_old(sent, datetime.now(TZ).year):
        return False
    got = dep_from_sentence(sent, {"id": x.get("ev") or "", "countries": [x["where"]]}, {"url": x.get("url") or "", "source": x.get("src") or ""}, x.get("asof") or "")
    return any(g["force"] == x["force"] and g["where"] == x["where"] and g["kind"] == x["kind"] for g in got)


def dep_news_scan():
    """Estimates in this picture's reports: a number of troops, fighters or aircraft, whose, and where,
    from a sentence that says they are there or going. Carriers of other navies where the news puts them.
    Reads each report's title, lede and stored text."""
    gen = PICTURE.get("generated")
    if _DEP["news"][0] == gen:
        return _DEP["news"][1]
    out, seen = [], set()
    year = datetime.now(TZ).year
    for r in PICTURE.get("clusters") or []:
        cats = r.get("categories") or {}
        if not (set(cats) & {"military", "conflict / terror", "political", "border"}):
            continue
        bodies = dep_bodies([m.get("url") for m in r["members"][:8]])
        for m in r["members"][:8]:
            text = (m.get("title") or "") + ". " + (m.get("lede") or "")[:700] + " " + bodies.get(m.get("url") or "", "")
            for sent in dep_sentences(text):
                sent = sent.strip()
                if not dep_rx("cue").search(sent) or dep_rx("not").search(sent) or dep_old(sent, year):
                    continue
                asof = datetime.fromtimestamp(m.get("published") or r["last_seen"], TZ).date().isoformat()
                for x in dep_from_sentence(sent, r, m, asof):
                    key = (x["force"], x["kind"], x["count"], x["where"], x["url"])
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(x)
                low = " " + sent + " "
                for cv, rx in dep_groups_rx()[1]:
                    if rx.search(low) and re.search(r"\b(sail|sailed|sailing|enter|entered|deploy|deployed|arriv|operat|transit|patrol|near|off|in the)\w*", low, re.I):
                        where = dep_where(sent, sent[rx.search(low).end():] if rx.search(sent) else sent, r)
                        key = (cv["country"], "carrier", cv["name"], where, m.get("url") or "")
                        if where and dep_point(where) and key not in seen:
                            seen.add(key)
                            out.append({"force": cv["country"], "country": cv["country"], "kind": "carrier", "count": 1, "where": where, "what": cv["name"],
                                        "detail": sent[:280], "src": m.get("source") or "News", "official": False, "url": m.get("url") or "", "ev": r["id"],
                                        "asof": asof, "group": "military"})
                if US_CARRIER_CUE.search(sent):
                    for nm, hull, rx in US_CARRIER_RX:
                        hit = rx.search(sent)
                        if not hit:
                            continue
                        where = dep_where(sent, sent[hit.end():], r, who="United States")
                        if not where and US_AREA_CUE.search(sent):
                            where = ((r.get("countries") or [""])[:1] or [""])[0]   # the story's area: the sentence names no sea
                        what = f"USS {nm} ({hull})"
                        key = ("United States", "carrier", what, where, m.get("url") or "")
                        if where and dep_point(where) and key not in seen:
                            seen.add(key)
                            out.append({"force": "United States", "country": "United States", "kind": "carrier", "count": 1, "where": where,
                                        "what": what, "detail": sent[:280], "src": m.get("source") or "News", "official": False,
                                        "url": m.get("url") or "", "ev": r["id"], "asof": asof, "group": "military", "said_by": m.get("source") or "News"})
    _DEP["news"] = (gen, out)
    return out


def dep_news_key(x):
    return "|".join((x["force"], x["kind"], x["where"], x["what"] if x["kind"] == "carrier" else "", dep_basis(x), x.get("said_by") or "", x.get("item") or ""))


DEP_NEWS_KEY_PARTS = 7


def dep_news_old_key(k):
    """A key of an older form (fewer parts than today's), stored before the key took said_by and item."""
    return "|" in k and len(k.split("|")) != DEP_NEWS_KEY_PARTS


def dep_news_unkeyed(rows):
    return any(dep_news_old_key(k) for k in rows)


def dep_news_rekey(rows):
    """The kept rows, any under an older key moved to today's, and one report read twice (the same link and count for the same force, kind
    and place) kept once: a row stored under an older key would otherwise stand beside its own copy."""
    out, by_link = {}, {}
    for k0, v in sorted(rows.items(), key=lambda kv: (bool(kv[1].get("said_by")), bool(kv[1].get("basis")), kv[1].get("asof") or "")):
        same = (v["force"], v["kind"], v["where"], v.get("what") if v["kind"] == "carrier" else "", v.get("url") or id(v), v.get("count"))
        if same in by_link:
            out.pop(by_link[same], None)       # the later and fuller reading of the same report stands
        k = dep_news_key(v) if dep_news_old_key(k0) else k0
        was = out.get(k)
        if was and was.get("asof", "") > v.get("asof", ""):
            continue
        out[k] = v
        by_link[same] = k
    return out


def dep_news():
    """News estimates kept from picture to picture: the newest for each force, kind and place, for 60 days,
    with how many reports gave a figure and the range they gave."""
    got = dep_news_scan()
    gen = PICTURE.get("generated")
    store = kv_get("dep_news") or {"gen": None, "rows": {}}
    if store.get("rules") != DEP_NEWS_RULES:
        store = {"gen": store.get("gen"), "rules": DEP_NEWS_RULES, "rows": {k: v for k, v in (store.get("rows") or {}).items() if dep_still_reads(v)}}
        kv_set("dep_news", store)
    if store.get("gen") != gen or dep_news_unkeyed(store.get("rows") or {}):
        rows = dep_news_rekey(store.get("rows") or {})
        for x in got:
            k = dep_news_key(x)
            was = rows.get(k)
            seen = sorted(set((was or {}).get("urls", []) + [x["url"]]))[-20:]
            lo, hi = min(x.get("lo", x["count"]), (was or x).get("lo", x["count"])), max(x["count"], (was or x).get("hi", x["count"]))
            rows[k] = dict(x if not was or x["asof"] >= was["asof"] else was, urls=seen, lo=lo, hi=hi)
        cut = (datetime.now(TZ).date() - timedelta(days=DEP_KEEP)).isoformat()
        rows = {k: v for k, v in rows.items() if v["asof"] >= cut and dep_still_reads(v)}
        store = {"gen": gen, "rules": DEP_NEWS_RULES, "rows": rows}
        kv_set("dep_news", store)
    return list((store.get("rows") or {}).values())


def dep_official(region=False):
    """Counts an official body published, from deployments.json's official list (entered by hand from the page,
    each with its exact words): country counts as rows like any other official count, or with region=True the
    totals for a whole area, which are shown with their command and never added to the countries. A count past
    its until date (a rotation that went home) is left out."""
    today = datetime.now(TZ).date().isoformat()
    out = []
    for o in dep_file().get("official") or []:
        if bool(o.get("scope") == "region") != region or (o.get("until") and o["until"] < today):
            continue
        out.append({"force": o["force"], "country": o.get("country") or o["force"], "kind": o.get("kind") or "troops", "count": o.get("count"),
                    "where": o["where"], "basis": o.get("basis") or "present", "approx": bool(o.get("approx")), "what": o.get("report") or "",
                    "item": o.get("item") or "",
                    "detail": o.get("words") or "", "words": o.get("words") or "", "note": o.get("note") or "", "official": True,
                    "src": o.get("publisher") or "", "report": o.get("report") or "", "url": o.get("url") or "", "read_at": o.get("read_at") or "",
                    "asof": o.get("asof") or o.get("published") or "", "published": o.get("published") or "", "checked": o.get("checked") or "",
                    "command": o.get("command") or "", "announced": True, "nocount": bool(o.get("nocount")),
                    "supplied_by": o.get("supplied_by") or "", "owner_unstated": bool(o.get("owner_unstated")), "until": o.get("until") or "",
                    "civilians": bool(o.get("civilians"))})
    return out


def dep_all():
    """Every deployment known: official counts first, then news estimates, each placed on the map."""
    from piquet.warroom import load_theaters  # imported when called: defined later
    off = kv_get("dep_off") or {}
    rows = ([dict(x) for k in ("dmdc", "usni", "un", "nato") for x in (off.get(k) or [])] + dep_official()
            + [dict(x) for x in dep_news()])
    rows += dep_crews(rows)
    groups = {g["name"]: g for g in dep_file().get("groups") or []}
    ths = load_theaters()
    # Which theaters a place is in or near, worked out once a place while the theaters stay the same: a world map
    # asks for every deployment dozens of times, and this was most of its build.
    sig = tuple((t["id"], tuple(t.get("countries") or []), json.dumps(t.get("near"), sort_keys=True)) for t in ths)
    if _DEP_PLACE.get("sig") != sig:
        _DEP_PLACE.clear()
        _DEP_PLACE["sig"] = sig
    for x in rows:
        at = x.get("at") if isinstance(x.get("at"), list) and len(x.get("at")) == 3 else None
        pt = (at[0], at[1]) if at else dep_point(x["where"])
        x["lat"], x["lon"] = (pt or (None, None))
        x["region"] = country_region(x["where"]) or country_region(x["country"])
        x["group"] = x.get("group") or (groups[x["force"]]["kind"] if x["force"] in groups else "military")
        pl = _DEP_PLACE.get(("w", x["where"]))
        if pl is None:
            inn = [t["id"] for t in ths if x["where"] in (t.get("countries") or [])]
            pl = _DEP_PLACE[("w", x["where"])] = (inn, [t["id"] for t in ths if t["id"] not in inn and dep_near(x["where"], t.get("near"))])
        x["theaters"], x["near_theaters"] = list(pl[0]), list(pl[1])
        x["src_kind"] = "official" if x.get("official") else "news"
    return rows


_DEP_PLACE = {}


# A Marine unit aboard, as the Fleet Tracker says it: "with the 22nd Marine Expeditionary Unit embarked".
DEP_MARINES = re.compile(r"Marine Expeditionary Unit|\bMEU\b|Marines? (?:are |is )?embarked|embarked Marines", re.I)


def presence_covered(x):
    """The official count (deployment-counts.json) that now covers a presence.json place: U.S. troops counted there as
    rotational, deployed or total present. None when no count covers it."""
    return next((o for o in dep_official() if o["force"] == "United States" and o["kind"] == "troops" and o["where"] == x.get("where")
                 and o["basis"] in ("rotational", "deployed", "present") and o.get("count")), None)


def presence_places(cid):
    """presence.json's places for a command: a known U.S. presence (rotational forces, a base) that no current count
    covers, each with its source, shown as "present, not counted". A place an official count now covers is left out
    (the Evidence store lists it to be taken out of the file)."""
    try:
        with open(fact_path("presence.json"), encoding="utf-8") as f:
            return [x for x in json.load(f).get("places") or [] if x.get("command") == cid and not presence_covered(x)]
    except (OSError, ValueError):
        return []


def dep_crew_class(what):
    """The crew class (deployments.json, crews) of a ship named "USS Name (CVN-73)", by its type and hull number."""
    m = re.search(r"\((CVN|LHA|LHD)[- ](\d+)\)", what or "")
    if not m:
        return None, None
    hull = int(m.group(2))
    for c in (dep_file().get("crews") or {}).get("classes") or []:
        if c.get("type") == m.group(1) and c["hulls"][0] <= hull <= c["hulls"][1]:
            return c, hull
    return None, hull


def dep_crews(rows):
    """The people aboard each U.S. carrier and amphibious ship the Fleet Tracker places, as troops afloat where the
    ship is: the most its class carries as the Navy's fact file prints it (deployments.json, crews), and an amphib's
    full troop load with surge only when the tracker says a Marine unit is embarked. Each is marked as the class's
    capacity, not a count of who is aboard today."""
    out = []
    for x in rows:
        if x["kind"] not in ("carrier", "amphib") or x["force"] != "United States":
            continue
        c, hull = dep_crew_class(x.get("what"))
        if not c:
            continue
        ship = int((c.get("ship_by_hull") or {}).get(str(hull)) or c.get("ship") or 0)
        parts = [(ship, c.get("item") or "crew", c.get("ship_words") or "")]
        if x["kind"] == "amphib" and c.get("troops") and DEP_MARINES.search(x.get("detail") or ""):
            parts.append((int(c["troops"]), "embarked Marines (full load with surge)", c.get("troops_words") or ""))
        for n, item, words in parts:
            if not n:
                continue
            out.append({"force": x["force"], "country": x["country"], "kind": "troops", "basis": "afloat", "count": n, "approx": True,
                        "where": x["where"], "what": x["what"], "item": item, "crew": True, "official": False,
                        "detail": f"{x['what']}: {words} ({c.get('publisher') or 'U.S. Navy'}, {c.get('report') or 'fact file'}, {c['class']}). "
                                  "The most the class carries, not a count of who is aboard today.",
                        "src": f"{c.get('publisher') or 'U.S. Navy'} crew size", "report": c.get("report") or "", "url": c.get("url") or "",
                        "read_at": c.get("archive") or "", "checked": c.get("checked") or "", "asof": x.get("asof") or "", "ship_url": x.get("url") or ""})
    return out


def dep_filter(rows, f):
    """Narrowed by force, the force's country, kind of force, group of countries, region, theater and source."""
    from piquet.warroom import load_groups  # imported when called: defined later
    f = f or {}
    gs = {g["id"]: g for g in load_groups()}
    out = []
    for x in rows:
        if f.get("force") and x["force"] != f["force"]:
            continue
        if f.get("country") and f["country"] not in (x["country"], x["where"]):
            continue
        if f.get("kind") and x["kind"] != f["kind"]:
            continue
        if f.get("group") and f["group"] in gs and not ({x["country"], x["where"]} & gs[f["group"]]["_members"]):
            continue
        if f.get("gkind") and x["group"] != f["gkind"]:
            continue
        if f.get("region") and x["region"] != f["region"]:
            continue
        if f.get("theater") and f["theater"] not in x["theaters"] + x.get("near_theaters", []):
            continue
        if f.get("src") and x["src_kind"] != f["src"]:
            continue
        out.append(x)
    out.sort(key=lambda x: (not x["official"], x["kind"] != "carrier", -(x["count"] or 0)))
    return out


DEP_COLORS = {"United Nations": "#4B92DB", "NATO": "#1B2F6B", "United States": "#2F5BD3", "Russia": "#C0392B", "China": "#D35400", "Iran": "#7D3C98", "United Kingdom": "#1F7A8C",
              "France": "#2E86C1", "Turkey": "#B03A2E", "India": "#CA6F1E", "North Korea": "#922B21", "Israel": "#2874A6"}


def dep_color(x):
    if x["group"] in ("mercenary", "armed group"):
        return "#6E2C00" if x["group"] == "mercenary" else "#7B7D7D"
    return DEP_COLORS.get(x["country"], "#5B7090")


# ---- Military symbols (NATO / MIL-STD-2525, drawn in the browser by milsymbol): whose side each force is on, from the
# The rule: the United States and its treaty allies friendly, the states the U.S. names as adversaries and
# the groups on the State Department's FTO list hostile, other states neutral, other armed groups unknown; a theater can
# set its own under Manage theaters (aff: {name: F, H, N or U}).
SYM_ALLIES = {"United States", "Japan", "South Korea", "Australia", "New Zealand", "Philippines", "Thailand"}
SYM_ADVERSARIES = {"Russia", "China", "Iran", "North Korea"}
SYM_WORD = {"F": "Friendly", "H": "Hostile", "N": "Neutral", "U": "Unknown"}
SYM_KIND = {"troops": ("GPUCI---", "troops"), "carrier": ("SPCLCV--", "carrier"), "amphib": ("SPCLLL--", "amphibious ship"), "aircraft": ("APMF----", "aircraft"),
            "drones": ("APMFQ---", "drones"), "airdefense": ("GPUCD---", "air defense"), "interceptors": ("GPUCD---", "air defense"), "bombers": ("APMFB---", "bombers"),
            "tankers": ("APMFKB--", "tankers"), "artillery": ("GPUCF---", "artillery"), "armor": ("GPUCA---", "armor"), "ships": ("SPC-----", "warships")}


def sym_aff(name, group="", over=None):
    """F, H, N or U for a force's owner (a country or a group), a theater's own setting first."""
    from piquet.warroom import load_groups  # imported when called: defined later
    if over and name in over:
        return over[name]
    if name in SYM_ALLIES or name in next((g["_members"] for g in load_groups() if g["id"] == "nato"), set()):
        return "F"
    if name in SYM_ADVERSARIES:
        return "H"
    try:
        from piquet.signals import fto_match  # imported when called: defined later
        if fto_match([name]):
            return "H"
    except Exception:
        pass
    return "U" if group in ("armed group", "mercenary") else "N"


def sym_attrs(code, label):
    """A mark's symbol code and what it stands for, for the browser to draw (maps.js)."""
    return f' data-sym="{code}" data-symlab="{html.escape(label, quote=True)}"'


def sym_dep(x, over=None):
    a = sym_aff(x.get("country") or x["force"], x.get("group") or "", over)
    fn, word = SYM_KIND.get(x.get("kind") or "troops", SYM_KIND["troops"])
    return sym_attrs(f"S{a}{fn}", f"{SYM_WORD[a]} {word}")


# Forces on a map: a group of three soldiers in the side's colour, a white edge round each, the force's flag small
# above. Friendly blue, hostile red, neutral green, unknown amber, strong enough to read on any base map.
TROOP_FILL = {"F": "#2E6FD8", "H": "#D0312D", "N": "#2E9E5B", "U": "#C99A06"}


def forces_paths(cx, cy, k, fill, est=False, cls="tfs"):
    """The group-of-soldiers mark centred on (cx, cy), k map units to one unit of its 40-wide drawing (32 wide, 28
    tall): three figures, the middle one taller with a rifle. Each part a path of its own, so each keeps its white
    edge. An estimate is paler with a dashed edge."""
    X = lambda x: cx + (x - 20) * k
    Y = lambda y: cy + (y - 24.85) * k
    f = lambda v: f"{v:.2f}"

    def head(x, y, r):
        return f"M{f(X(x) - r * k)},{f(Y(y))}a{f(r * k)},{f(r * k)} 0 1 0 {f(2 * r * k)},0a{f(r * k)},{f(r * k)} 0 1 0 {f(-2 * r * k)},0Z"

    def body(x0, top, w):
        return f"M{f(X(x0))},{f(Y(39))}V{f(Y(top))}a{f(w / 2 * k)},{f(w / 2 * k)} 0 0 1 {f(w * k)},0V{f(Y(39))}Z"
    rifle = f"M{f(X(25.5))},{f(Y(20))}L{f(X(31.5))},{f(Y(11))}L{f(X(32.8))},{f(Y(11.9))}L{f(X(26.8))},{f(Y(20.9))}Z"
    paint = (f' fill="{fill}" fill-opacity="{".6" if est else ".95"}" stroke="#FFFFFF" stroke-width="{f(max(.5, 1.6 * k))}" paint-order="stroke"'
             f' stroke-linejoin="round"' + (f' stroke-dasharray="{f(2.4 * k)} {f(1.4 * k)}"' if est else ""))
    return "".join(f'<path class="{cls}" d="{d}"{paint}/>' for d in (head(9, 17, 3.3), body(4, 29.5, 10), head(31, 17, 3.3), body(26, 29.5, 10),
                                                                     head(20, 14.5, 3.8), body(14, 26.5, 12), rifle))


def forces_swatch(col, est=False, px=15):
    """The forces mark as a legend's key: a small svg of its own, the same drawing as on the map."""
    return f"<svg class='dpk tf' width='{px}' height='{px}' viewBox='2 9 36 32' aria-hidden='true'>{forces_paths(20, 24.85, 1, col, est)}</svg>"


def troop_mark(cx, cy, x, j, aff=None):
    """A troop count as a group of soldiers in its side's colour (sym_aff: friendly, hostile, neutral, unknown) with
    a small flag of the force's country just above it. Small, growing a little with the count; an estimate is paler
    with a dashed edge. One group (data-j and the symbol code on it, so the Military symbols chip can still draw the
    NATO symbol in its place); an invisible copy of the flag's room below keeps the group's centre on the soldiers,
    where the browser's symbol and the street map's marker sit."""
    from piquet.warroom import FLAG_CC, flag_uri  # imported when called: defined later
    a = sym_aff(x.get("country") or x["force"], x.get("group") or "", aff)
    w = 9 + min(5.0, math.log10(max(1, x.get("count") or 1)))
    k = w * 1.35 / 32
    half = 14.15 * k  # half the soldiers' height
    body = forces_paths(cx, cy, k, TROOP_FILL.get(a, TROOP_FILL["U"]), est=not x.get("official"))
    fw, fh = 7.2, 5.4
    fy = cy - half - 1.2 - fh  # the flag's top edge
    uri = flag_uri(x["country"]) if x.get("country") in FLAG_CC and x.get("group") not in ("mercenary", "armed group") else None
    flag = pad = ""
    if uri:
        flag = (f'<image class="tff" href="{uri}" x="{cx - fw / 2:.1f}" y="{fy:.1f}" width="{fw}" height="{fh}" preserveAspectRatio="none" stroke="none"/>'
                f'<path class="tff" d="M{cx - fw / 2:.1f},{fy:.1f}h{fw}v{fh}h{-fw}Z" fill="none" style="stroke-width:.8"/>')
        pad = f'<path class="tfp" d="M{cx - fw / 2:.1f},{cy + half + 1.2:.1f}h{fw}v{fh}h{-fw}Z" fill="none" stroke="none" pointer-events="none"/>'
    return f'<g class="dpm tfm" data-i="{j[0]}"{j[1]}{sym_dep(x, aff)}>{body}{flag}{pad}</g>'


def dep_svg(rows, w=1000, box=(-170.0, -56.0, 180.0, 76.0), fills=None, dots=(), overlay=None, layer="", aff=None, states=False):
    """The world with a mark for each place forces are: sized by how many, a square for official counts,
    a circle for estimates, a diamond for a carrier. fills and dots go to map_svg (countries shaded, and
    rings drawn under the marks)."""
    from piquet.briefs import map_svg  # imported when called: defined later
    base = map_svg(box, list(dots), w=w, fills=fills, overlay=overlay, states=states)
    if not base:
        return ""
    lon0, lat0, lon1, lat1 = box
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    sx = w / ((lon1 - lon0) * kx)
    xy = lambda lat, lon: ((lon - lon0) * kx * sx, (lat1 - lat) * sx)
    # Forces at one place (the country or sea named): two or more make one badge with how many posts, in the colour most of them share;
    # a tap lists them (maps.js). One alone keeps its own mark.
    marks, spots = [], {}
    for i, x in enumerate(rows):
        if x.get("crew"):
            continue  # a ship's crew is drawn as the ship's own diamond
        if x["lat"] is None or not (lon0 <= x["lon"] <= lon1 and lat0 <= x["lat"] <= lat1):
            continue
        cx, cy = xy(x["lat"], x["lon"])
        key = x.get("where") or (round(cx / 6), round(cy / 6))
        spots.setdefault(key, {"x": cx, "y": cy, "rows": []})["rows"].append((i, x))
    det = lambda x: {"k": ("Official count" if x.get("official") else f"Official statement ({x['said_by']}), as reported" if x.get("said_by") else "News estimate")
                     + (f", {DEP_BASES[dep_basis(x)].lower()}" if x["kind"] == "troops" else ""), "h": x["force"] + (f", {x['what']}" if x.get("what") else ""),
                     "n": (f"{x['count']:,} " if x.get("count") else "") + dep_unit(x), "p": x.get("where") or "", "x": (x.get("detail") or "")[:240],
                     "s": (x.get("src") or "") + (f", as of {x['asof']}" if x.get("asof") else ""), "u": x.get("url") or ""}
    for sp in spots.values():
        xs = sp["rows"]
        if len(xs) >= 2:
            cx, cy = sp["x"], sp["y"] + 18  # just under the country's name, which is written at the same point
            where = Counter(x.get("where") or "" for _, x in xs).most_common(1)[0][0]
            label = f"{len(xs)} posts" + (f" in {where}" if where else "")
            items = [{k: v for k, v in {**det(x), "c": dep_color(x)}.items() if v} for _, x in sorted(xs, key=lambda t: -(t[1].get("count") or 0))[:40]]
            marks.append(stack_mark(cx, cy, len(xs), label, items, cls="dpb", more=max(0, len(xs) - 40)))
            continue
        for n, (i, x) in enumerate(xs):
            cx, cy = sp["x"] + n * 7, sp["y"]
            col = dep_color(x)
            j = mark_data(**det(x))
            r = 3.2 + min(9, math.log10(max(1, x["count"] or 1)) * 1.9) if x["kind"] in ("troops", "aircraft") else 4.6
            if x["kind"] in ("carrier", "amphib"):
                marks.append(f'<path d="M{cx:.1f},{cy - r:.1f}L{cx + r:.1f},{cy:.1f}L{cx:.1f},{cy + r:.1f}L{cx - r:.1f},{cy:.1f}Z" fill="{col}" class="dpm" data-i="{i}"{j}{sym_dep(x, aff)}/>')
            elif x["kind"] == "troops":
                marks.append(troop_mark(cx, cy, x, (i, j), aff))
            elif x["official"]:
                marks.append(f'<rect x="{cx - r:.1f}" y="{cy - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" fill="{col}" fill-opacity=".8" class="dpm" data-i="{i}"{j}{sym_dep(x, aff)}/>')
            else:
                marks.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{col}" fill-opacity=".75" class="dpm" data-i="{i}"{j}{sym_dep(x, aff)}/>')
    style = "<style>.dpm{stroke:#10151B;stroke-width:1.2;cursor:pointer}.tfm .tff{stroke:#10151B}</style>"
    body = "".join(marks)
    if layer:  # one layer of a map with several (a theater's): its marks in a group the Layers panel shows or hides
        body = f'<!--L:{layer}--><g data-layer="{layer}">{body}</g><!--/L:{layer}-->'
    return base.replace("</svg>", style + body + "</svg>")


def dep_legend(rows):
    e_ = html.escape
    seen = list(dict.fromkeys(x["country"] if x["group"] not in ("mercenary", "armed group") else x["group"] for x in rows))[:10]
    sw = lambda c, shape="dot": f"<i class='dpk {shape}' style='background:{c}'></i>"
    names = {"mercenary": "Mercenary groups", "armed group": "Armed groups"}
    return ("<p class=dpg>" + " ".join(f"{sw(DEP_COLORS.get(k, '#6E2C00' if k == 'mercenary' else '#7B7D7D' if k == 'armed group' else '#5B7090'))}{e_(names.get(k, k))}" for k in seen)
            + f" · {forces_swatch(TROOP_FILL['F'])}Troops, official count (flag above: its country) {forces_swatch(TROOP_FILL['F'], True)}Troops, news estimate (dashed) {sw('#5B6576', 'dm')}Carrier or amphibious ship</p>")


def dep_asof(off=None):
    """When each official source's figures date from."""
    off = kv_get("dep_off") or {} if off is None else off
    return {"DMDC": off.get("dmdc_asof"), "USNI": off.get("usni_asof"), "UN": off.get("un_asof"), "NATO": off.get("nato_asof")}


def dep_count(x):
    if x["kind"] in ("carrier", "amphib"):
        return x["what"]
    if x.get("nocount"):
        return "No count published"
    n = f"{x['count']:,}" if x.get("count") else "?"
    if not x["official"] and x.get("lo") is not None and x.get("hi") is not None and x["lo"] != x["hi"]:
        n += f" (reports: {x['lo']:,}–{x['hi']:,})"
    return n


def dep_near(where, near):
    """Whether a place is in a theater's area: a country by its name only (Niger is not Nigeria), a water
    or region by any place that holds its name (the Eastern Mediterranean is in the Mediterranean)."""
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    from piquet.warroom import FLAG_CC  # imported when called: defined later
    w = (where or "").lower()
    if not w:
        return False
    for n in near or []:
        k = n.lower()
        if w == k or (len(k) >= 4 and n not in COUNTRY_PTS and n not in FLAG_CC and re.search(r"\b" + re.escape(k) + r"\b", w)):
            return True
    return False


DEP_UNITS = {"troops": "troops", "aircraft": "aircraft", "ships": "warships", "airdefense": "air defence batteries", "armor": "tanks and armoured vehicles",
             "prepo": "prepositioned equipment sets", "bombers": "bombers", "tankers": "tankers", "drones": "drones", "interceptors": "interceptors",
             "artillery": "artillery and rocket launchers"}
# What a count counts. DMDC counts people assigned to a country (permanent); a rotational unit stays assigned to its
# home station, so it is never in that country's DMDC figure. A total present ("about 10,000 U.S. troops in Poland")
# covers both. Counts of different bases are never added together or used to hide one another.
DEP_BASES = {"assigned": "Assigned (permanent)", "rotational": "Rotational", "deployed": "Deployed", "afloat": "Afloat (ships' crews)", "present": "Total present"}
DEP_BASIS_WORD = {"assigned": "assigned", "rotational": "rotational", "deployed": "deployed", "afloat": "afloat", "present": ""}
DEP_BASIS_RX = [("rotational", re.compile(r"\brotat(?:ion|ional|ionally|ing|ed|es|e)\b|\bheel-to-toe\b", re.I)),
                ("assigned", re.compile(r"\bpermanent(?:ly)?\b|\bgarrison(?:ed|s)?\b|\bforward[- ]stationed\b|\bhome[- ]ported\b", re.I)),
                ("deployed", re.compile(r"\bdeploy(?:s|ed|ing|ment|ments)?\b|\bsen[dt]\b|\bsending\b|\barriv(?:e|ed|es|ing|al)\b|\bsurg(?:e|ed|ing)\b"
                                        r"|\breinforc\w*|\bdispatch\w*|\bon (?:temporary|short-term) (?:duty|orders)\b", re.I))]


# Official bodies a news figure can be attributed to, by the names reports use, each to the name shown.
DEP_BODIES = [(r"EUCOM|U\.?S\.? European Command", "EUCOM"), (r"CENTCOM|U\.?S\.? Central Command", "CENTCOM"),
              (r"INDOPACOM|U\.?S\.? Indo-Pacific Command", "INDOPACOM"), (r"AFRICOM|U\.?S\.? Africa Command", "AFRICOM"),
              (r"SOUTHCOM|U\.?S\.? Southern Command", "SOUTHCOM"), (r"NORTHCOM|U\.?S\.? Northern Command", "NORTHCOM"),
              (r"USFK|U\.?S\.? Forces Korea", "U.S. Forces Korea"), (r"USFJ|U\.?S\.? Forces Japan", "U.S. Forces Japan"),
              (r"U\.?S\.? Army Europe(?: and Africa)?", "U.S. Army Europe and Africa"),
              (r"(?:the )?Pentagon|Department of (?:Defen[cs]e|War)|(?:Defen[cs]e|War) Department|\bDoD\b|\bDoW\b", "Pentagon"),
              (r"(?:U\.?S\.? )?(?:Defen[cs]e|War) Secretary|Secretary of (?:Defen[cs]e|War)", "U.S. Secretary of Defense"),
              (r"the White House", "White House"), (r"the State Department|Department of State", "State Department"),
              (r"U\.?S\.? Embassy(?: in [A-Z][a-z]+)?", "U.S. Embassy"), (r"\bNATO\b|\bSHAPE\b", "NATO"),
              (r"(?:Polish|German|British|French|Japanese|South Korean|Romanian|Lithuanian|Estonian|Latvian|Norwegian|Australian|Philippine)"
               r" (?:Ministry of (?:National )?Defen[cs]e|(?:defen[cs]e|armed forces) ministry|defen[cs]e minister)", None),
              (r"Ministry of (?:National )?Defen[cs]e|(?:Defen[cs]e|Armed Forces) Ministry|\bMoD\b", "Defence ministry"),
              (r"U\.?S\.? (?:Army|Navy|Air Force|Marine Corps|Space Force)", None)]
DEP_SAY = r"(?:said|says|announced|announces|confirmed|confirms|stated|states|reported|reports|told|tells|wrote|writes)"
DEP_ANON = re.compile(r"\banonymity\b|\bnot authori[sz]ed\b|\bunnamed\b|\bwho (?:asked|requested) not to be named\b|\bspeaking on (?:the )?condition\b|\bsources? (?:said|say|told)\b", re.I)


def dep_said_by(sent):
    """The official body a figure is attributed to in its sentence ("EUCOM said", "according to the Pentagon",
    "a Polish defence ministry spokesperson"), or "" when none is named. Anonymous officials never count."""
    if not sent or DEP_ANON.search(sent):
        return ""
    for pat, name in DEP_BODIES:
        pat = pat if name in ("Pentagon", "White House", "State Department", "Defence ministry", None) else f"(?-i:{pat})"
        rx = re.compile(rf"(?:according to (?:the |a |an )?(?:[\w.]+ )?(?P<a>{pat})|(?P<b>{pat})(?:'s?| officials?| spokes(?:person|man|woman))*(?-i:(?: [A-Z][\w.'-]+){{0,3}}),? {DEP_SAY}"
                        rf"|(?P<c>{pat})(?:'s?)? spokes(?:person|man|woman)|{DEP_SAY} (?:the |a )?(?P<d>{pat})\b)", re.I)
        m = rx.search(sent)
        if m:
            got = next(g for g in m.groups() if g)
            return name or re.sub(r"\s+", " ", got).strip()
    return ""


def dep_basis_text(sent):
    """A news figure's basis from its sentence: rotational, assigned (only when it says permanent), deployed, or
    else a total present ("10,000 U.S. troops are stationed in Poland" counts everyone there)."""
    for b, rx in DEP_BASIS_RX:
        if rx.search(sent or ""):
            return b
    return "present"


def dep_basis(x):
    if x.get("basis") in DEP_BASES:
        return x["basis"]
    if x.get("src") == "DMDC":
        return "assigned"
    if x["kind"] in ("carrier", "amphib") or x.get("src") in ("UN Peacekeeping", "USNI News Fleet Tracker", "NATO"):
        return "deployed"
    return dep_basis_text(x.get("detail") or "")


DEP_ABOARD = re.compile(r"\bsailors\b|\baboard\b|\bcarrier\b|\bstrike group\b|\bamphibious\b|\bMarine Expeditionary Unit\b", re.I)


def dep_by_basis(xs):
    """Troop figures by force and place, then by basis, with the figures a total never takes left out: sailors aboard
    a ship whose crew is counted, an older official figure of the same basis, journalists' estimates beside an official
    body's figure as reported. {(force, where): {basis: [rows]}}."""
    by = defaultdict(lambda: defaultdict(list))
    for x in xs:
        if x["kind"] == "troops":
            by[(x["force"], x["where"])][dep_basis(x)].append(x)
    for b in by.values():
        # Where a ship's crew is counted, a report's sailors aboard it there are the same people.
        if b.get("afloat"):
            for k in ("present", "deployed", "rotational"):
                b[k] = [r for r in b.get(k, []) if r.get("official") or not DEP_ABOARD.search(r.get("detail") or "")]
        # Two official figures of one basis for one place are two takes on the same troops: the newest stands.
        # An official body's figure as a report gave it stands over journalists' estimates of the same basis, the newest first.
        for k, rs in b.items():
            off = [r for r in rs if r.get("official")]
            said = [r for r in rs if not r.get("official") and r.get("said_by")]
            if len(off) > 1:
                b[k] = [max(off, key=lambda r: r.get("asof") or "")] + [r for r in rs if not r.get("official")]
            elif not off and said:
                b[k] = [max(said, key=lambda r: r.get("asof") or "")]
    return by


def dep_countable(x):
    """Whether a row may enter a total: an official count, or a ship's crew from the Navy's fact file."""
    return bool(x.get("official") or x.get("crew"))


def dep_counted(xs):
    """The troop counts a total adds up, place by place: figures of one basis are added; assigned plus the larger of
    rotational and deployed (a rotation is a deployment, so the two may be the same troops); and a total present
    instead when it is larger, since it already holds the rest. Returns the ids of the rows counted.
    Only official counts and the Navy's crew sizes are ever counted: a figure read from a news sentence is listed as
    reported, never added (Salvadoran troops in Haiti and a June deployment to Venezuela were read
    as U.S. troops and added to SOUTHCOM's total)."""
    by = dep_by_basis([x for x in xs if dep_countable(x)])
    out = set()
    tot = lambda rs: sum(r.get("count") or 0 for r in rs)
    for b in by.values():
        moving = max((b.get("rotational", []), b.get("deployed", [])), key=tot)
        parts = b.get("assigned", []) + moving
        whole = b.get("present", [])
        out |= {id(r) for r in (whole if tot(whole) >= tot(parts) and whole else parts)}
        # Crews afloat at sea are never in a count ashore, so they add. In a country's port where DMDC counts those
        # assigned there, a ship homeported there is already in that count, so its crew stays out of the total.
        if not any(r.get("src") == "DMDC" for r in b.get("assigned", [])):
            out |= {id(r) for r in b.get("afloat", [])}
    return out


def dep_short(x):
    """One deployment in a few words: 10,000 rotational troops in Poland, USS Gerald R. Ford (CVN-78) in the
    Mediterranean. A troop count says its basis (assigned, rotational, deployed; none for a total present)."""
    if x.get("nocount") and x.get("item"):
        what = f"{x['item']} (no count published)"
    elif x["kind"] in ("carrier", "amphib") or x.get("nocount"):
        what = x["what"]
    else:
        word = DEP_BASIS_WORD.get(dep_basis(x), "") if x["kind"] == "troops" and x.get("src") != "UN Peacekeeping" else ""
        what = dep_qual(x) + (f"{x['count']:,}{dep_civ(x)} " if x.get("count") else "") + (word + " " if word else "") + dep_unit(x)
        if x.get("mission"):
            what += f" ({x['mission']})"
    if x.get("crew"):
        return f"{dep_qual(x)}{x['count']:,} aboard {x['what']} in {x['where']} (Navy crew size: {x.get('item') or 'crew'})"
    return f"{what} in {x['where']}" + ("" if x["official"] else f" ({x['said_by']}, as reported)" if x.get("said_by") else " (reported)")


def dep_best(rows):
    """Official counts over the news: a news estimate for a force, kind, place and basis that an official count
    already covers is left out, so the two are never added together. A figure of another basis stays (DMDC's
    assigned count never hides a rotation)."""
    key = lambda x: (x["force"], x["kind"], x["where"], dep_basis(x))
    have = {key(x) for x in rows if x.get("official")}
    return [x for x in rows if x.get("official") or key(x) not in have]


DEP_CHECK = {"confirmed": "Confirmed", "differs": "Differs, explained", "conflict": "Conflict", "single": "Single source"}
DEP_AGREE = 0.10   # two figures agree when within 10% of the larger


def dep_day(s):
    """A date from "2026-07-02" or "2026-03" (the month's first day), or None."""
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", s or "")
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)) if m else None
    except ValueError:
        return None


def dep_who(x):
    """Who a figure is from, in a few words: the publisher, the body as reported, or the outlet."""
    if x.get("crew"):
        return x.get("src") or "crew size"
    if x.get("official"):
        return x.get("src") or "official"
    return f"{x['said_by']}, as reported by {x.get('src') or 'the news'}" if x.get("said_by") else f"{x.get('src') or 'the news'}, estimate"


def dep_check(xs):
    """Every troop figure for a force in a place, checked against the rest, place by place:
    conflict: the same basis, independent figures more than 10% apart (both shown, the newer first);
    differs: figures of different bases, each right for what it counts, with the reason in words;
    confirmed: two independent figures of one basis within 10% (two outlets, or an official count and a statement);
    single: one figure only. Returns [{force, where, status, label, reason, counts}], the places with conflicts first."""
    by = defaultdict(list)
    for x in xs:
        if x["kind"] not in ("carrier", "amphib") and x.get("count") and not x.get("crew"):
            by[(x["force"], x["where"], x["kind"], dep_item(x))].append(x)
    counted = dep_counted(dep_best(xs)) | {id(x) for x in dep_best(xs) if x["kind"] != "troops"}
    near = lambda a, b: abs(a - b) <= DEP_AGREE * max(a, b)
    out = []
    for (force, where, kind, item), rs in by.items():
        rs = sorted(rs, key=lambda r: (r.get("asof") or ""), reverse=True)
        counts = [{"basis": dep_basis(r), "bases": DEP_BASES[dep_basis(r)], "count": r["count"], "approx": bool(r.get("approx")), "qual": dep_qual(r), "civ": dep_civ(r), "who": dep_who(r),
                   "asof": r.get("asof") or "", "official": bool(r.get("official")), "url": r.get("url") or "", "counted": id(r) in counted} for r in rs]
        bases = list(dict.fromkeys(dep_basis(r) for r in rs))
        reasons, status = [], "single"
        conflicts, agree, spans = [], False, []
        for b in bases:
            same = [r for r in rs if dep_basis(r) == b]
            # One news row can carry several reports' figures (lo to hi): they agree when within 10%.
            for r in same:
                if not r.get("official") and len(r.get("urls") or []) >= 2 and r.get("lo") and r.get("hi"):
                    if near(r["lo"], r["hi"]):
                        agree = True
                    else:
                        conflicts.append(f"reports gave {r['lo']:,} to {r['hi']:,} {DEP_BASIS_WORD[b] or 'in all'} ({dep_who(r)})")
                        spans.append((b, r["lo"], r["hi"]))
            for i, a in enumerate(same):
                for c in same[i + 1:]:
                    if dep_who(a) == dep_who(c):
                        continue
                    if near(a["count"], c["count"]):
                        agree = True
                    else:
                        da, dc = dep_day(a.get("asof")), dep_day(c.get("asof"))
                        days = abs((da - dc).days) if da and dc else 0
                        gap = f"; they are {days // 30} months apart, so troops may have moved in between" if days >= 90 else ""
                        conflicts.append(f"{DEP_BASES[b].lower()}: {a['count']:,} ({dep_who(a)}, {a.get('asof') or 'undated'}) against "
                                         f"{c['count']:,} ({dep_who(c)}, {c.get('asof') or 'undated'}){gap}")
                        spans.append((b, min(a["count"], c["count"]), max(a["count"], c["count"])))
        if conflicts:
            status = "conflict"
            reasons.append("The same thing counted, more than 10% apart: " + "; ".join(conflicts[:3]) + ". The newer figure is listed first.")
        if len(bases) > 1:
            status = "differs" if status != "conflict" else status
            if "assigned" in bases:
                reasons.append(f"DMDC and other assigned counts take only personnel assigned to {where}. Rotational and deployed units stay "
                               "assigned to their home station, so they are never in that figure.")
            if "rotational" in bases and "deployed" in bases:
                reasons.append("A rotation is a deployment, so the rotational and deployed figures may be the same troops; only the larger is in the total.")
            if "present" in bases:
                reasons.append("A total present counts everyone there, assigned and rotating, so it stands instead of its parts when it is larger.")
        elif status == "single" and (agree or len(rs) > 1):
            status = "confirmed" if agree else "single"
        # Sources that disagree read as the range they give: "7,000 to 10,000 total present, by source".
        rng = None
        if status == "conflict" and spans:
            b0 = spans[0][0]
            lo, hi = min(s[1] for s in spans if s[0] == b0), max(s[2] for s in spans if s[0] == b0)
            rng = [lo, hi]
            label = f"{lo:,} to {hi:,} {(DEP_BASIS_WORD.get(b0) or 'in all') if b0 != 'present' else 'total present'}, by source"
        else:
            label = DEP_CHECK[status]
        out.append({"force": force, "where": where, "kind": kind, "what": DEP_KINDS.get(kind, kind) if kind != "troops" else "", "status": status,
                    "label": label, "range": rng, "reason": " ".join(reasons), "counts": counts})
    order = ["conflict", "differs", "confirmed", "single"]
    return sorted(out, key=lambda c: (order.index(c["status"]), c["force"], c["where"]))


def dep_checks_for(rows, every=None):
    """The checks for the places these rows are at, made from every figure known there, the news estimates an
    official count leaves out of the total included, so a figure that disagrees still shows."""
    keys = {(x["force"], x["where"]) for x in rows if x["kind"] not in ("carrier", "amphib")}
    if not keys:
        return []
    every = dep_all() if every is None else every
    return dep_check([x for x in every if (x["force"], x["where"]) in keys])


def dep_item(x):
    """What a figure counts, made comparable: troops are troops; equipment by its item, plural folded."""
    if x["kind"] == "troops":
        return ""
    it = (x.get("item") or DEP_UNITS.get(x["kind"], x["kind"])).lower()
    it = re.sub(r"ies$", "y", it.strip())
    return re.sub(r"(?<![s])s$", "", it)


DEP_QUAL_RX = r"(more than|over|nearly|almost|about|around|roughly|approximately|some|at least|up to|an estimated)\s+"


def dep_qual(x):
    """How a count is qualified, in its source's own words: "more than " for "more than 800 soldiers", "over " for
    "Over 5,000"; "about " for any other approximate count; "" for an exact one. Counts that include civilians say so."""
    q = ""
    n = x.get("count")
    if n and x.get("words"):
        m = re.search(DEP_QUAL_RX + rf"{n:,}(?!\d)|" + DEP_QUAL_RX + rf"{n}(?!\d)", x["words"], re.I)
        if m:
            q = (m.group(1) or m.group(2)).lower() + " "
    return q or ("about " if x.get("approx") else "")


def dep_civ(x):
    return " military and civilian" if x.get("civilians") else ""


def dep_check_text(c):
    """A check in one line, for print and the text exports."""
    figs = "; ".join(f"{k.get('qual', 'about ' if k['approx'] else '')}{k['count']:,}{k.get('civ', '')} {k['bases'].lower()} ({k['who']}{', ' + k['asof'] if k['asof'] else ''})" for k in c["counts"][:4])
    return f"{c['where']}{', ' + c['what'].lower() if c.get('what') else ''}: {c['label']}. {figs}." + (f" {c['reason']}" if c["reason"] else "")


def dep_announced(x):
    """An official count with everything needed to check it: the exact words, who published it, where, when."""
    return {"where": x["where"], "count": x.get("count"), "approx": x.get("approx"), "basis": dep_basis(x), "bases": DEP_BASES[dep_basis(x)],
            "kind": x["kind"], "item": x.get("item") or (DEP_UNITS.get(x["kind"], x["kind"]) if x["kind"] != "troops" else ""),
            "words": x.get("words") or x.get("detail") or "", "note": x.get("note") or "",
            "src": f"{x['said_by']}, as reported by {x.get('src') or 'the news'}" if x.get("said_by") else x.get("src") or "", "report": x.get("report") or "",
            "url": x.get("url") or "", "read_at": x.get("read_at") or "", "published": x.get("published") or "", "checked": x.get("checked") or "",
            "asof": x.get("asof") or ""}


def dep_unit(x):
    """What a count counts: DMDC's figures are active duty personnel, the news gives troops; equipment names its item
    ("Navy vessels", "Patriot batteries") when the source does."""
    if x.get("item"):
        return x["item"]
    if x.get("src") == "UN Peacekeeping":
        return "UN personnel"
    return "active duty" if x.get("src") == "DMDC" and x["kind"] == "troops" else DEP_UNITS.get(x["kind"], x["kind"])


def dep_posts(xs, checks=None):
    """Each place's troops for a printed posture: the total the place adds up to and every basis behind it (assigned as
    DMDC counts it, rotational, deployed, afloat, a total present), each with who gave it, its date, whether it is in
    the total, and the place's check (Confirmed, Differs, Conflict, Single source) with its reason. Largest first."""
    counted = dep_counted(xs)
    chk = {(c["force"], c["where"]): c for c in checks or [] if c.get("kind") == "troops"}
    out = []
    for (force, where), b in dep_by_basis(xs).items():
        bases = []
        for k in DEP_BASES:
            rs = b.get(k) or []
            # One report read twice (the same link and count) is one figure.
            seen = set()
            rs = [r for r in rs if not ((r.get("url") or id(r), r.get("count")) in seen or seen.add((r.get("url") or id(r), r.get("count"))))]
            if not rs:
                continue
            r0 = max(rs, key=lambda r: r.get("count") or 0)
            # Counted figures of one basis add up (different places' official counts); figures not added to the total
            # are each a report's take on the same troops, so the basis shows the largest, never their sum.
            cnt = [r for r in rs if id(r) in counted]
            n = sum(r.get("count") or 0 for r in cnt) if cnt else (r0.get("count") or 0)
            bases.append({"basis": k, "label": DEP_BASES[k], "count": n, "approx": any(r.get("approx") for r in rs),
                          "qual": dep_qual(r0) if len(rs) == 1 else ("about " if any(r.get("approx") for r in rs) else ""),
                          "civ": dep_civ(r0) if len(rs) == 1 or all(r.get("civilians") for r in rs) else "",
                          "who": dep_who(r0) + (f" and {len(rs) - 1} more" if len(rs) > 1 else ""), "asof": max((r.get("asof") or "" for r in rs)),
                          "official": all(r.get("official") for r in rs), "crew": any(r.get("crew") for r in rs),
                          "url": DMDC_PAGE if r0.get("src") == "DMDC" and not r0.get("url") else r0.get("url") or next(iter(r0.get("urls") or []), ""),
                          "counted": any(id(r) in counted for r in rs)})
        if not bases:
            continue
        c = chk.get((force, where)) or {}
        out.append({"force": force, "where": where, "total": sum(r.get("count") or 0 for rs in b.values() for r in rs if id(r) in counted),
                    "bases": bases, "status": c.get("status") or "single", "check": c.get("label") or DEP_CHECK["single"], "reason": c.get("reason") or ""})
    return sorted(out, key=lambda p: (-p["total"], p["where"]))


def dep_posts_line(p):
    """A place's bases in one line: "assigned 1,180 (DMDC, 2026-06) · rotational about 10,000 (EUCOM, as reported) · Differs, explained"."""
    parts = [f"{b['basis'] if b['basis'] != 'present' else 'total present'} {b.get('qual', 'about ' if b['approx'] else '')}{b['count']:,}{b.get('civ', '')}"
             f" ({b['who']}{', ' + b['asof'] if b['asof'] else ''})" + ("" if b["counted"] else ", not added") for b in p["bases"]]
    return " · ".join(parts + [p["check"]])


def dep_troops(xs):
    c = dep_counted(xs)
    return sum((x.get("count") or 0) for x in xs if id(x) in c)


def dep_refs(xs, n=40):
    """Where each post's figure came from, for a printed brief to link: the official count's page, or the
    report a news estimate was read in, each with its outlet or the report's title."""
    xs = [x for x in xs[:n] if x.get("url") or x.get("urls")]
    urls = sorted({u for x in xs if not x.get("official") and not x.get("crew") for u in (x.get("urls") or [x.get("url")]) if u})
    titles = {}
    if urls:
        try:
            titles = dict(db().execute(f"SELECT url, title FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls).fetchall())
        except sqlite3.Error:
            titles = {}
    out = []
    for x in xs:
        # A ship's crew size links the Navy's fact file it came from, as an official page.
        off = x.get("official") or x.get("crew")
        u = x.get("url") if off else next((q for q in (x.get("urls") or [x.get("url")]) if q), "")
        if u:
            label = ((x.get("report") or x.get("src") or "") if x.get("crew") else (x.get("src") or "")) if off else (clean(titles.get(u) or "") or base_domain(host_of(u)))
            out.append({"post": dep_short(x), "url": u, "label": label[:160], "official": bool(off)})
    return out


def dep_ships(xs):
    return sum((x.get("count") or 1) for x in xs if x["kind"] in ("carrier", "amphib", "ships"))


def theater_forces(t, rows=None, n=10):
    """Which nations have forces in a theater or around it, from the deployment counts and the news'
    estimates: each nation with every post, in the theater and nearby kept apart, and each total added
    up from exactly the posts listed under it. Nations with posts inside come first, then by how many
    posts they hold, so a small contingent is not pushed off by one large count."""
    tid = t["id"] if isinstance(t, dict) else t
    every = dep_all() if rows is None else rows
    rows = dep_best(every)
    by = {}
    for x in rows:
        inside, near = tid in x["theaters"], tid in (x.get("near_theaters") or [])
        if inside or near:
            f = by.setdefault(x["force"], {"force": x["force"], "country": x["country"], "in": [], "near": []})
            f["in" if inside else "near"].append(x)
    order = lambda f: (not f["in"], -len(f["in"]), -dep_troops(f["in"]), -len(f["near"]), -dep_troops(f["near"]), f["force"])
    out = []
    for f in sorted(by.values(), key=order)[:n]:
        ins = sorted(f["in"], key=lambda x: -(x.get("count") or 0))
        near = sorted(f["near"], key=lambda x: -(x.get("count") or 0))
        out.append({"force": f["force"], "country": f["country"],
                    "troops": dep_troops(ins), "ships": dep_ships(ins), "troops_near": dep_troops(near), "ships_near": dep_ships(near),
                    "official": all(x.get("official") or x.get("crew") for x in ins + near), "refs": dep_refs(ins + near, 6),
                    "in": [dep_short(x) for x in ins], "near": [dep_short(x) for x in near], "grid": dep_grid(ins + near, tid), "gear": dep_gear(ins + near, tid),
                    "gear_in": [dep_short(x) for x in ins if x["kind"] in ("carrier", "amphib")], "gear_near": [dep_short(x) for x in near if x["kind"] in ("carrier", "amphib")],
                    "checks": [c for c in dep_checks_for(ins + near, every) if c["status"] != "single"],
                    "text": f"{f['force']}: " + ", ".join(dep_short(x) for x in (ins + near)[:4]) + (f" and {len(ins + near) - 4} more" if len(ins + near) > 4 else "")})
    return out


def dep_sources(force="", theater="", scope="all", command="", src=""):
    """The rows behind a count, for checking it: each post with its figure, the range the reports gave,
    when it dates from, whether it is official, and every link it came from. scope is "in" (inside the
    theater), "near" or "all"; command narrows to a combatant command's area, src to "official" or "news"."""
    from piquet.warroom import load_theaters  # imported when called: defined later
    rows = dep_best(dep_all())
    if force:
        rows = [x for x in rows if x["force"] == force]
    if command:
        rows = [x for x in rows if command_of(x["where"]) == command]
    if src:
        rows = [x for x in rows if bool(x.get("official")) == (src == "official")]
    if theater:
        rows = [x for x in rows if (scope in ("in", "all") and theater in x["theaters"])
                or (scope in ("near", "all") and theater in (x.get("near_theaters") or []))]
    urls = sorted({u for x in rows for u in (x.get("urls") or [x.get("url")]) if u and not x.get("official")})
    titles = {}
    if urls:
        titles = dict(db().execute(f"SELECT url, title FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls).fetchall())
    out, counted = [], dep_counted(rows)
    for x in sorted(rows, key=lambda x: (x["kind"] != "troops", -(x.get("count") or 0))):
        links = [{"url": x["url"], "label": x.get("report") or x["src"]}] + ([{"url": x["read_at"], "label": "Read at"}] if x.get("read_at") else []) if x.get("crew") and x.get("url") else \
            [{"url": x["url"], "label": x["src"]}] if x.get("official") and x.get("url") else \
            [{"url": u, "label": clean(titles.get(u) or "") or base_domain(host_of(u))} for u in (x.get("urls") or [x.get("url")]) if u]
        out.append({"force": x["force"], "kind": x["kind"], "kinds": DEP_KINDS.get(x["kind"], x["kind"]), "where": x["where"],
                    "count": x.get("count"), "lo": x.get("lo"), "hi": x.get("hi"), "unit": dep_unit(x), "what": x.get("what") or "",
                    "basis": dep_basis(x), "bases": DEP_BASES[dep_basis(x)], "counted": id(x) in counted, "said_by": x.get("said_by") or "",
                    "detail": x.get("detail") or "", "asof": x.get("asof") or "", "official": bool(x.get("official")), "src": x.get("src") or "",
                    "near": bool(theater) and theater not in x["theaters"], "links": links[:20],
                    "parts": x.get("parts") or [], "nations": x.get("nations") or [], "nocount": bool(x.get("nocount")), "crew": bool(x.get("crew"))})
    return {"rows": out, "grid": dep_grid(rows, theater), "bases": DEP_BASES, "troops": dep_troops(rows), "ships": dep_ships(rows), "force": force, "checks": dep_checks_for(rows),
            "theater": next((t["name"] for t in load_theaters() if t["id"] == theater), "") if theater else "", "scope": scope,
            "command": next((c["short"] for c in commands_all() if c["id"] == command), "") if command else ""}


def deps_snapshot():
    """Deployments at the time of a brief: each nation's forces abroad, largest first, and the theaters each
    is in or near. Every post is kept with its own figure, so a total always matches what is listed with it."""
    from piquet.warroom import load_theaters  # imported when called: defined later
    every = dep_all()
    rows = dep_best(every)
    if not rows:
        return None
    names = {t["id"]: t["name"] for t in load_theaters()}
    by = {}
    for x in rows:
        f = by.setdefault(x["force"], {"force": x["force"], "country": x["country"], "posts": [], "theaters": []})
        f["posts"].append(x)
        f["theaters"] += [names[i] for i in x["theaters"] + (x.get("near_theaters") or []) if i in names and names[i] not in f["theaters"]]
    off = kv_get("dep_off") or {}
    out = []
    for f in sorted(by.values(), key=lambda f: (-dep_troops(f["posts"]), -len(f["posts"])))[:12]:
        posts = sorted(f["posts"], key=lambda x: (x["kind"] not in ("carrier", "amphib"), -(x.get("count") or 0)))
        out.append({"force": f["force"], "country": f["country"], "troops": dep_troops(posts), "n": len(posts),
                    "posts": [dep_short(x) for x in posts[:40]],
                    "post_troops": [(x.get("count") or 0) if id(x) in dep_counted(posts) else 0 for x in posts[:40]],
                    "refs": dep_refs(posts, 40),
                    "theaters": f["theaters"][:6],
                    "checks": [dep_check_text(c) for c in dep_checks_for(posts, every) if c["status"] != "single"][:8],
                    "src": sorted({x["src"] for x in posts})[:3], "asof": max((x.get("asof") or "" for x in posts), default="")})
    return {"forces": out, "rows": len(rows), "asof": dep_asof(off)}


def dep_grid(rows, theater=""):
    """Troops by what each figure counts, for a table that reads at a glance: one row a force in a place, a cell for
    each basis (assigned, rotational, deployed, afloat, total present) and the total counted from them. Each cell holds
    every figure of its basis with who gave it and whether it is in the total; a cell whose figures are all left out
    shows the largest of them, marked so. News estimates an official count covers are left out first (dep_best)."""
    rows = dep_best([x for x in rows if x["kind"] == "troops" and x.get("count")])
    counted = dep_counted(rows)
    by = {}
    for x in rows:
        g = by.setdefault((x["force"], x["where"]), {"force": x["force"], "country": x["country"], "where": x["where"], "region": country_region(x["where"]),
                                                     "cells": {}, "total": 0,
                                                     "near": bool(theater) and theater not in (x.get("theaters") or []), "asof": "", "official": True})
        c = g["cells"].setdefault(dep_basis(x), {"n": 0, "approx": False, "counted": False, "figs": []})
        c["figs"].append({"n": x["count"], "approx": bool(x.get("approx")), "who": dep_who(x), "asof": x.get("asof") or "", "counted": id(x) in counted,
                          "official": bool(x.get("official")), "crew": bool(x.get("crew")), "url": x.get("url") or next(iter(x.get("urls") or []), "")})
        g["asof"] = max(g["asof"], x.get("asof") or "")
        g["official"] = g["official"] and bool(x.get("official") or x.get("crew"))
    for g in by.values():
        for c in g["cells"].values():
            inn = [f for f in c["figs"] if f["counted"]]
            c["counted"] = bool(inn)
            c["n"] = sum(f["n"] for f in inn) if inn else max(f["n"] for f in c["figs"])
            c["approx"] = any(f["approx"] for f in (inn or c["figs"]))
        g["total"] = sum(c["n"] for c in g["cells"].values() if c["counted"])
    return sorted(by.values(), key=lambda g: (g["near"], -g["total"], g["force"], g["where"]))


def dep_gear(rows, theater=""):
    """Equipment for a table beside the troops: a row an item a force holds in a place (a THAAD battery in South Korea,
    Patriot batteries in Ukraine), counted at the place it stands and under its owner, never added across items.
    Ships are listed with their crews elsewhere, so carriers and amphibs are left out."""
    out = []
    for x in dep_best(rows):
        if x["kind"] in ("troops", "carrier", "amphib"):
            continue
        out.append({"force": x["force"], "country": x["country"], "kind": x["kind"], "kinds": DEP_KINDS.get(x["kind"], x["kind"]), "item": dep_unit(x),
                    "count": x.get("count"), "approx": bool(x.get("approx")), "nocount": bool(x.get("nocount")), "where": x["where"],
                    "near": bool(theater) and theater not in (x.get("theaters") or []), "official": bool(x.get("official")), "who": dep_who(x),
                    "url": x.get("url") or next(iter(x.get("urls") or []), ""), "asof": x.get("asof") or "", "words": x.get("words") or "",
                    "note": x.get("note") or "", "supplied_by": x.get("supplied_by") or "", "owner_unstated": bool(x.get("owner_unstated"))})
    return sorted(out, key=lambda g: (g["near"], not g["official"], g["force"], g["where"], g["item"]))


def dep_table(rows, n=40):
    """Deployments for print: troops a row a force in a place, a column for each basis and the total counted (a figure
    left out of the total in brackets), then ships and equipment a row each."""
    e_ = html.escape
    num = lambda c: "–" if not c else (f"({'about ' if c['approx'] else ''}{c['n']:,})" if not c["counted"] else f"{'about ' if c['approx'] else ''}{c['n']:,}")
    grid = dep_grid(rows)[:n]
    troops = ("<table class=dpt><tr><th>Force</th><th>Where</th>" + "".join(f"<th>{e_(l)}</th>" for l in DEP_BASES.values()) + "<th>Total</th></tr>"
              + "".join(f"<tr><td><b>{e_(g['force'])}</b></td><td>{e_(g['where'])}</td>" + "".join(f"<td class=dn>{e_(num(g['cells'].get(k)))}</td>" for k in DEP_BASES)
                        + f"<td class=dn><b>{g['total']:,}</b></td></tr>" for g in grid) + "</table>"
              + "<p class=dpn>Figures in brackets are not in the total: news estimates are listed, never added.</p>") if grid else ""
    gear = [x for x in rows if x["kind"] != "troops"][:n]
    body = "".join(f"<tr><td><b>{e_(x['force'])}</b></td><td>{e_(DEP_KINDS.get(x['kind'], x['kind']))}</td><td class=dn>{e_(dep_count(x))}</td>"
                   f"<td>{e_(x['where'])}</td><td class=da>{e_(x['asof'])}</td><td class=ds>{e_(x['src'])}{'' if x['official'] else ' (estimate)'}</td></tr>"
                   for x in gear)
    return troops + ((f"<table class=dpt><tr><th>Force</th><th>What</th><th>How many</th><th>Where</th><th>As of</th><th>Source</th></tr>{body}</table>") if body else "")


def dep_view(f=None):
    """The War Room's deployments: the map, every row, and what each filter can pick from."""
    from piquet.warroom import load_groups, load_theaters  # imported when called: defined later
    try:
        dep_soon()
    except Exception:
        pass
    every = dep_all()
    rows = dep_filter(every, f)
    off = kv_get("dep_off") or {}
    opts = lambda k: sorted({x[k] for x in every if x.get(k)})
    return {"rows": rows, "grid": dep_grid(rows, (f or {}).get("theater") or ""), "bases": DEP_BASES, "svg": dep_svg(rows), "legend": dep_legend(rows), "kinds": DEP_KINDS, "srcs": DEP_SRC,
            "forces": opts("force"), "countries": opts("country"), "regions": list(LEX["regions"]),
            "groups": {g["id"]: g["name"] for g in load_groups()}, "gkinds": {"military": "Militaries", "mercenary": "Mercenary groups",
                                                                               "armed group": "Armed groups", "peacekeeping": "Peacekeepers"},
            "theaters": {t["id"]: t["name"] for t in load_theaters()},
            "asof": dep_asof(off), "errors": off.get("errors") or {}}


def dep_soon():
    """The page asked and an official count is due: read it behind the page."""
    off = kv_get("dep_off") or {}
    if _DEP.get("busy") or time.time() - min(off.get("dmdc_at", 0), off.get("usni_at", 0)) < 86400:
        return
    _DEP["busy"] = True

    def go():
        try:
            dep_cycle()
        except Exception as e:
            log(f"deployments: {e}")
        finally:
            _DEP["busy"] = False
    threading.Thread(target=go, daemon=True, name="deployments").start()


def dep_block(v, w_cols=12):
    """Deployments for a printed page: the map, the rows, or both, narrowed as the block is set."""
    e_ = html.escape
    rows = dep_filter(dep_all(), v)
    if not rows:
        return ""
    show = v.get("show") or "both"
    title = v.get("title") or "Deployments"
    body = (dep_svg(rows) + dep_legend(rows) if show in ("map", "both") else "") + (dep_table(rows, v.get("n") or 20) if show in ("table", "both") else "")
    return f"<div class=dpx><div class=sh><h2>{e_(title)}</h2></div>{body}</div>"


def dep_csv(rows):
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["force", "force_country", "kind", "count", "what", "where", "region", "lat", "lon", "as_of", "source", "official", "url", "detail"])
    for x in rows:
        wr.writerow([x["force"], x["country"], x["kind"], x.get("count") or "", x["what"], x["where"], x["region"], x["lat"] if x["lat"] is not None else "",
                     x["lon"] if x["lon"] is not None else "", x["asof"], x["src"], "yes" if x["official"] else "no (estimate)", x.get("url") or "", x.get("detail") or ""])
    return buf.getvalue()


# ================================================================ conflict assessments
# How the Council on Foreign Relations' Global Conflict Tracker rates each conflict: worsening, unchanging,
# improving or developing, and its impact on U.S. interests, shown on the War Room theater it matches with
# a link to CFR's page. Read once a week with the official pull. DEFCON Level's map cites this tracker,
# ACLED (an account is needed) and UCDP (a token is needed); its own readiness level is its estimate,
# so Piquet links to it as a lead and shows none of its figures.
CFR_GCT = "https://www.cfr.org/global-conflict-tracker"
DEFCON_MAP = "https://www.defconlevel.com/global-conflict-map"
CFR_ISO3 = {
    "afg": "Afghanistan", "ago": "Angola", "are": "United Arab Emirates", "arm": "Armenia", "aze": "Azerbaijan", "bdi": "Burundi",
    "bfa": "Burkina Faso", "bgd": "Bangladesh", "blr": "Belarus", "bra": "Brazil", "brn": "Brunei", "caf": "Central African Republic",
    "chn": "China", "cmr": "Cameroon", "cod": "DR Congo", "cog": "Republic of the Congo", "col": "Colombia", "cub": "Cuba",
    "dza": "Algeria", "ecu": "Ecuador", "egy": "Egypt", "eri": "Eritrea", "esh": "Western Sahara", "eth": "Ethiopia",
    "geo": "Georgia", "gtm": "Guatemala", "hnd": "Honduras", "hti": "Haiti", "idn": "Indonesia", "ind": "India", "irn": "Iran",
    "irq": "Iraq", "isr": "Israel", "jor": "Jordan", "jpn": "Japan", "ken": "Kenya", "khm": "Cambodia", "kor": "South Korea",
    "lbn": "Lebanon", "lby": "Libya", "mex": "Mexico", "mli": "Mali", "mmr": "Myanmar", "moz": "Mozambique", "mys": "Malaysia",
    "ner": "Niger", "nga": "Nigeria", "nic": "Nicaragua", "pak": "Pakistan", "phl": "Philippines", "prk": "North Korea",
    "pse": "Palestinian Territories", "rus": "Russia", "sau": "Saudi Arabia", "sdn": "Sudan", "slv": "El Salvador", "som": "Somalia",
    "ssd": "South Sudan", "syr": "Syria", "tcd": "Chad", "tha": "Thailand", "tun": "Tunisia", "tur": "Turkey", "twn": "Taiwan",
    "ukr": "Ukraine", "usa": "United States", "ven": "Venezuela", "vnm": "Vietnam", "yem": "Yemen", "zaf": "South Africa",
    # CFR's map gives the West Bank and Gaza by number.
    "118": "Palestinian Territories", "129": "Palestinian Territories",
}


def cfr_read(text):
    """Every conflict on CFR's tracker page, from the data the page carries for its map: name, link, status,
    impact on U.S. interests, kinds, region, the countries and waters it covers, and CFR's summary."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', text or "", re.S)
    big = ""
    for c in chunks:
        try:
            big += json.loads('"' + c + '"')
        except ValueError:
            continue
    dec, out, seen = json.JSONDecoder(), [], set()
    for m in re.finditer(r'\{"id":\d+,"slug":"[^"]+","title":\{"rendered"', big):
        try:
            o, _ = dec.raw_decode(big, m.start())
        except ValueError:
            continue
        if o.get("slug") in seen or not isinstance(o.get("conflict_status"), dict):
            continue
        seen.add(o["slug"])
        uids = o.get("map_uids") or []
        out.append({"slug": o["slug"], "name": clean(html.unescape((o.get("title") or {}).get("rendered") or "")),
                    "status": (o.get("conflict_status") or {}).get("name") or "",
                    "impact": (o.get("impact_on_us_interests") or {}).get("name") or "",
                    "kinds": [k.get("name") for k in o.get("conflict_types") or [] if k.get("name")],
                    "region": (o.get("region") or {}).get("name") or "",
                    "countries": sorted({CFR_ISO3[u.split(":", 1)[1]] for u in uids if u.startswith("admin0:") and u.split(":", 1)[1] in CFR_ISO3}),
                    "waters": [u.split(":", 1)[1].replace("_", " ") for u in uids if u.startswith("water_region:")],
                    "summary": clean(o.get("description") or "")[:600],
                    "url": f"{CFR_GCT}/conflict/{o['slug']}"})
    return out


def cfr_match(t, items=None):
    """The CFR conflicts a theater is: those that cover most of its countries (and its seas, by their first two
    words), best first, at most two; a second only when it covers all of them and the theater is a fair part of it."""
    items = (kv_get("cfr") or {}).get("items") or [] if items is None else items
    mine = [c for c in t.get("countries") or []]
    if not mine:
        return []
    def covers(c, name):
        if name in c["countries"]:
            return True
        w = name.lower().split()[:2]
        return len(w) == 2 and any(x.lower().split()[:2] == w for x in c["waters"])
    scored = []
    for c in items:
        hit = sum(1 for n in mine if covers(c, n))
        if hit:
            scored.append((hit / len(mine), hit / max(1, len(c["countries"]) + len(c["waters"])), c))
    scored.sort(key=lambda s: (-s[0], -s[1]))
    out = []
    for i, (a, b, c) in enumerate(scored[:2]):
        if i == 0 or (a == 1 and b >= 1 / 3):
            out.append({k: c[k] for k in ("slug", "name", "status", "impact", "url")})
    return out


def cfr_cycle(force=False):
    """CFR's tracker once a week."""
    cur = kv_get("cfr") or {}
    if not force and time.time() - cur.get("at", 0) < 7 * 86400:
        return len(cur.get("items") or [])
    try:
        _, t = fetch(CFR_GCT)
        items = cfr_read(t)
        if not items:
            raise ValueError("the page no longer carries its conflicts the way Piquet reads them")
        cur = {"at": time.time(), "items": items, "error": ""}
    except Exception as e:
        cur = dict(cur, at=time.time(), error=str(e)[:200])
        log(f"CFR tracker: {e}")
    kv_set("cfr", cur)
    return len(cur.get("items") or [])


# ---------------------------------------------------------------- UCDP (optional token)
# The Uppsala Conflict Data Program's Candidate Events: each month's organized violence, event by event, with
# its deaths (best estimate, low and high) and who fought. A token is free but asked for by email; without one
# nothing is read. Each monthly release is fixed once published, so each is read once: the newest three are
# kept, as counts for each theater and the events themselves (place, date, deaths) for its map.
UCDP_API = "https://ucdpapi.pcr.uu.se/api/gedevents/"
UCDP_FIRST = "26.0.9"  # the newest monthly release when this was written; later ones are found by asking
UCDP_KEEP, UCDP_PAGE, UCDP_EVENTS = 3, 1000, 400
UCDP_KINDS = {1: "state-based", 2: "non-state", 3: "one-sided"}
UCDP_FORM = 2   # events kept with their report's words and date precision; a release kept before is read again once
# Gleditsch and Ward country codes, which is how UCDP names a country. UCDP files Gaza and the West Bank under Israel.
UCDP_GW = {"Afghanistan": 700, "Algeria": 615, "Angola": 540, "Armenia": 371, "Azerbaijan": 373, "Bangladesh": 771, "Belarus": 370, "Benin": 434,
           "Brazil": 140, "Burkina Faso": 439, "Burundi": 516, "Cambodia": 811, "Cameroon": 471, "Central African Republic": 482, "Chad": 483,
           "China": 710, "Colombia": 100, "DR Congo": 490, "Ecuador": 130, "Egypt": 651, "El Salvador": 92, "Eritrea": 531, "Ethiopia": 530,
           "Georgia": 372, "Ghana": 452, "Guatemala": 90, "Guinea": 438, "Haiti": 41, "Honduras": 91, "India": 750, "Indonesia": 850, "Iran": 630,
           "Iraq": 645, "Israel": 666, "Palestinian Territories": 666, "Ivory Coast": 437, "Jordan": 663, "Kenya": 501, "Kyrgyzstan": 703,
           "Lebanon": 660, "Libya": 620, "Mali": 432, "Mauritania": 435, "Mexico": 70, "Moldova": 359, "Morocco": 600, "Mozambique": 541,
           "Myanmar": 775, "Niger": 436, "Nigeria": 475, "North Korea": 731, "Pakistan": 770, "Peru": 135, "Philippines": 840, "Russia": 365,
           "Rwanda": 517, "Saudi Arabia": 670, "Senegal": 433, "Somalia": 520, "South Korea": 732, "South Sudan": 626, "Sudan": 625, "Syria": 652,
           "Taiwan": 713, "Tajikistan": 702, "Thailand": 800, "Togo": 461, "Tunisia": 616, "Turkey": 640, "Uganda": 500, "Ukraine": 369,
           "Uzbekistan": 704, "Venezuela": 101, "Yemen": 678}


def ucdp_next(v):
    """The releases that could follow one: the next month this year, then January of the next."""
    try:
        y, _, m = (int(x) for x in v.split("."))
    except ValueError:
        return []
    return ([f"{y}.0.{m + 1}"] if m < 12 else []) + ([f"{y + 1}.0.1"] if m >= 9 else [])


def ucdp_prev(v):
    y, _, m = (int(x) for x in v.split("."))
    return f"{y}.0.{m - 1}" if m > 1 else f"{y - 1}.0.12"


def ucdp_get(ver, codes, page=1, size=UCDP_PAGE):
    from piquet.profiles import free_key  # imported when called: defined later
    key = (free_key("ucdp") or {}).get("key")
    if not key:
        raise ValueError("no UCDP token")
    u = f"{UCDP_API}{ver}?pagesize={size}&page={page}" + (f"&Country={','.join(str(c) for c in sorted(codes))}" if codes else "")
    _, body, _ = fetch_bytes(u, limit=40_000_000, timeout=60, extra={"x-ucdp-access-token": key})
    return json.loads(body)


def ucdp_codes():
    from piquet.warroom import load_theaters  # imported when called: defined later
    return {UCDP_GW[c] for t in load_theaters() for c in t.get("countries") or [] if c in UCDP_GW}


def ucdp_event(x):
    """One event as kept: what the map and the counts need, nothing more."""
    from piquet.reports import as_int  # imported when called: defined later
    num = lambda k: max(0, as_int(x.get(k), 0))
    try:
        lat, lon = round(float(x.get("latitude")), 3), round(float(x.get("longitude")), 3)
    except (TypeError, ValueError):
        lat = lon = None
    return {"id": str(x.get("id") or "")[:20], "gw": as_int(x.get("country_id"), 0), "date": str(x.get("date_start") or "")[:10],
            "kind": UCDP_KINDS.get(as_int(x.get("type_of_violence"), 0), ""), "best": num("best"), "low": num("low"), "high": num("high"),
            "civ": num("deaths_civilians"), "a": clean(str(x.get("side_a") or ""))[:80], "b": clean(str(x.get("side_b") or ""))[:80],
            "where": clean(str(x.get("where_description") or x.get("adm_1") or ""))[:120], "lat": lat, "lon": lon,
            "cid": as_int(x.get("conflict_new_id"), 0), "prec": as_int(x.get("where_prec"), 0), "dprec": as_int(x.get("date_prec"), 0),
            "src": clean(" ".join(str(x.get(k) or "") for k in ("source_headline", "source_article")))[:300]}


def ucdp_read(ver, codes):
    """Every event of one release in these countries, page by page (UCDP gives the number of pages)."""
    from piquet.reports import as_int  # imported when called: defined later
    first = ucdp_get(ver, codes)
    rows = list(first.get("Result") or [])
    pages = min(40, max(1, as_int(first.get("TotalPages"), 1)))
    for pg in range(2, pages + 1):
        rows += ucdp_get(ver, codes, pg).get("Result") or []
    return [ucdp_event(x) for x in rows if isinstance(x, dict)]


def ucdp_month(evs):
    """The month a release covers, from its events: "2026-09"."""
    c = Counter(e["date"][:7] for e in evs if e["date"])
    return c.most_common(1)[0][0] if c else ""


def ucdp_cycle(force=False):
    """Once a month with a token: ask for the release after the newest kept, and read the newest three
    not yet held. Without a token, nothing goes out."""
    if not family_on("ucdp"):
        return 0
    from piquet.profiles import free_key  # imported when called: defined later
    from piquet.reports import as_int  # imported when called: defined later
    if not free_key("ucdp"):
        return 0
    cur = kv_get("ucdp") or {}
    if not force and time.time() - cur.get("at", 0) < 7 * 86400:
        return len(cur.get("rel") or {})
    rel, codes = dict(cur.get("rel") or {}), ucdp_codes()
    newest = cur.get("newest") or UCDP_FIRST
    try:
        # A newer release, if UCDP has one: a release that does not exist yet is refused or empty.
        for _ in range(3):
            nxt = None
            for v in ucdp_next(newest):
                try:
                    if as_int(ucdp_get(v, codes, 1, 1).get("TotalCount"), 0) > 0:
                        nxt = v
                        break
                except HTTPError as e:
                    if e.code in (401, 403):
                        raise
                except ValueError:
                    continue
            if not nxt:
                break
            newest = nxt
        want, v = [], newest
        for _ in range(UCDP_KEEP):
            want.append(v)
            v = ucdp_prev(v)
        sig = sorted(codes)
        for v in want:
            if v in rel and rel[v].get("codes") == sig and rel[v].get("form") == UCDP_FORM:
                continue
            evs = ucdp_read(v, codes)
            rel[v] = {"month": ucdp_month(evs), "codes": sig, "events": evs, "form": UCDP_FORM}
        rel = {v: rel[v] for v in want if v in rel}
        cur = {"at": time.time(), "newest": newest, "rel": rel, "error": ""}
    except Exception as e:
        cur = dict(cur, at=time.time(), error=str(e)[:200])
        log(f"UCDP: {e}")
    kv_set("ucdp", cur)
    return len(cur.get("rel") or {})


def ucdp_theater(t, cur=None):
    """A theater's fighting as UCDP counts it, over the months held: events, deaths (best, low and high),
    civilians among them, each kind of violence, the deadliest events and every event with a place, for the map.
    None without a token or before the first read."""
    from piquet.profiles import free_key  # imported when called: defined later
    if not free_key("ucdp"):
        return None
    cur = kv_get("ucdp") or {} if cur is None else cur
    rel = cur.get("rel") or {}
    gws = {UCDP_GW[c] for c in t.get("countries") or [] if c in UCDP_GW}
    if not rel or not gws:
        return None
    evs = [e for r in rel.values() for e in r.get("events") or [] if e["gw"] in gws]
    months = sorted(r["month"] for r in rel.values() if r.get("month"))
    kinds = Counter(e["kind"] for e in evs if e["kind"])
    by_month = {m: {"events": 0, "best": 0} for m in months}
    for e in evs:
        m = by_month.get(e["date"][:7])
        if m is not None:
            m["events"] += 1
            m["best"] += e["best"]
    return {"events": len(evs), "best": sum(e["best"] for e in evs), "low": sum(e["low"] for e in evs), "high": sum(e["high"] for e in evs),
            "civ": sum(e["civ"] for e in evs), "kinds": dict(kinds), "from": months[0] if months else "", "to": months[-1] if months else "",
            "months": by_month, "top": sorted(evs, key=lambda e: -e["best"])[:5],
            "points": [{k: e[k] for k in ("date", "kind", "best", "lat", "lon", "where")} for e in sorted(evs, key=lambda e: -e["best"])[:UCDP_EVENTS] if e["lat"] is not None],
            "url": "https://ucdp.uu.se/", "asof": cur.get("newest") or ""}


def ucdp_line(u):
    """A theater's UCDP figures in one line: "UCDP, Jul to Sep 2026: 412 events, 1,920 deaths (1,700 to 2,400), 310 civilians"."""
    if not u or not u["events"]:
        return ""
    mon = lambda m: datetime.strptime(m, "%Y-%m").strftime("%b %Y") if m else ""
    span = mon(u["from"]) if u["from"] == u["to"] else f"{mon(u['from']).split()[0]} to {mon(u['to'])}"
    rng = f" ({u['low']:,} to {u['high']:,})" if u["low"] != u["high"] else ""
    return (f"UCDP, {span}: {u['events']:,} event{'s' if u['events'] != 1 else ''}, {u['best']:,} deaths{rng}"
            + (f", {u['civ']:,} civilians" if u["civ"] else ""))


# ================================================================ combatant commands
# The world as the U.S. military divides it: six commands with an area (commands.json, after the Unified
# Command Plan map) and five without one. Each area command gathers the War Room theaters inside it, the
# deployments in its countries and waters, dates ahead there and the groups active there, from what Piquet
# already holds. The reader's edits (a country moved, waters added, a name) live in Piquet's settings and are
# laid over the file, so an update to commands.json never undoes them.
_COM = {"at": 0, "data": {}, "idx": None}
COM_FIELDS = ("name", "short", "hq", "countries", "seas", "feed", "leader", "leader_since")


def com_file():
    """commands.json, read again whenever it changes on disk."""
    path = fact_path("commands.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _COM["at"]:
            with open(path, encoding="utf-8") as f:
                _COM["data"] = json.load(f)
            _COM["at"], _COM["idx"] = mt, None
    except (OSError, ValueError) as e:
        log(f"commands.json: {e}")
    return _COM["data"]


def com_key(s):
    """A place's name with case, accents and punctuation set aside: "Côte d'Ivoire" = "cotedivoire"."""
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def commands_all():
    """Every command: the file's, with the reader's edits laid over them, each marked edited or not."""
    base = com_file().get("commands") or []
    edits = (kv_get("commands_local", {}) or {}).get("edit") or {}
    out = []
    for c in base:
        e = {k: v for k, v in (edits.get(c["id"]) or {}).items() if k in COM_FIELDS}
        out.append(dict(c, **e, edited=bool(e)))
    return out


def com_index():
    """Lookups for command_of: a country's key (and each alias's) to its command, and every water with its
    command, longest name first so "East China Sea" is matched before "China"."""
    if _COM["idx"] is None or _COM["idx"][0] != _COM["at"]:
        com_file()
        cs = commands_all()
        alias = {com_key(a): b for a, b in (com_file().get("aliases") or {}).items()}
        land, names = {}, []
        for c in cs:
            for n in c.get("countries") or []:
                land[com_key(n)] = c["id"]
                names.append((n, c["id"]))
        for a, b in alias.items():
            if com_key(b) in land:
                land.setdefault(a, land[com_key(b)])
        seas = sorted(((s, c["id"]) for c in cs for s in c.get("seas") or []), key=lambda x: -len(x[0]))
        inside = [(re.compile(r"\b" + re.escape(n) + r"\b", re.I), cid) for n, cid in sorted(names, key=lambda x: -len(x[0])) if len(n) >= 4]
        _COM["idx"] = (_COM["at"], land, [(re.compile(r"\b" + re.escape(s) + r"\b", re.I), cid) for s, cid in seas], inside)
    return _COM["idx"]


def com_drop():
    _COM["idx"] = None


def command_of(place):
    """Which area command a country, water or place falls in, by id, or "" when none: a country or one of its
    other spellings exactly, then a water named in the place ("off Yemen in the Red Sea"), then a country
    named in it ("southern Lebanon")."""
    if not place:
        return ""
    _, land, seas, inside = com_index()
    k = com_key(place)
    if k in land:
        return land[k]
    for rx, cid in seas:
        if rx.search(place):
            return cid
    for rx, cid in inside:
        if rx.search(place):
            return cid
    return ""


def commands_of_theater(t):
    """The commands a theater falls under, most of its countries first; a theater of waters only (shipping)
    goes by its waters around it."""
    got = Counter(command_of(c) for c in t.get("countries") or [])
    got.pop("", None)
    if not got:
        got = Counter(command_of(c) for c in t.get("near") or [])
        got.pop("", None)
    return [k for k, _ in got.most_common()]


def com_rows(cid, rows=None):
    """Every deployment in a command's area, official counts over the news as everywhere else."""
    return [x for x in dep_best(dep_all() if rows is None else rows) if command_of(x["where"]) == cid]


def dep_wars():
    """The theaters at war, for 's rule that a figure read from news for a party to the war is a unit, not its strength."""
    try:
        from piquet.warroom import theaters_all  # imported when called: defined later
        return [t for t in theaters_all() if t.get("kind") == "war"]
    except Exception:
        return []


def dep_reported(ps, rows, wars=None):
    """The 'Reported, not counted' lines for one force: each news figure classed by its sentence (denied,
    planned, target, proposed, exercise, partial or reported), duplicates collapsed, a figure far from the force's
    official count for the place held for review (not printed, counted). Returns (lines, held, duplicates)."""
    from piquet.proseforce import classify, dedupe, status_line
    wars = dep_wars() if wars is None else wars
    news = [x for x in ps if x["kind"] == "troops" and not dep_countable(x)]
    news, dup = dedupe(news)
    lines, held = [], 0
    for x in sorted(news, key=lambda x: -(x.get("count") or 0)):
        base = sum(r.get("count") or 0 for r in rows if r.get("official") and r["force"] == x["force"] and r["where"] == x["where"] and r["kind"] == "troops")
        c = classify(x, wars, base or None)
        x["r2"] = c
        if c["status"] == "review":
            held += 1
            continue
        lines.append(status_line(dict(x, noun=dep_unit(x)), c))
        # where the line was read, kept beside it so its figure can be checked (the report's link and outlet)
        x["_line"] = lines[-1]
    return lines, held, len(dup)


def dep_line_srcs(ps):
    """[{line, figure, count, src, url}] for the 'Reported, not counted' lines dep_reported wrote from these posts."""
    out = []
    for x in ps:
        if x.get("_line"):
            u = x.get("url") or next((q for q in (x.get("urls") or []) if q), "")
            # the line's status rides in its figure ("target, not yet present"): a plan is never checked as troops there
            word = ((x.get("r2") or {}).get("word") or "")
            out.append({"line": x["_line"], "figure": f"{x['force']} troops in {x['where']}" + (f", {word}" if word else ""), "count": x.get("count"),
                        "src": x.get("said_by") or x.get("src") or base_domain(host_of(u)) or "news report", "url": u})
    return out


def dep_post_srcs(ps):
    """[{figure, count, src, url}] for each post a force's total adds up (the counted posts), with its own source."""
    c = dep_counted(ps)
    return [{"figure": f"{x['force']} troops in {x['where']}" + (f" ({x['mission']})" if x.get("mission") else ""), "count": x.get("count") or 0,
             "src": x.get("src") or x.get("said_by") or "", "url": x.get("url") or next((q for q in (x.get("urls") or []) if q), "")}
            for x in ps if id(x) in c and x.get("count")]


def com_forces(cid, rows=None):
    """A command's forces: the United States by country (active duty, the Guard and Reserve, and civilians as
    DMDC counts them), its carriers and amphibious ships, the news' estimates of U.S. forces, and every other
    nation's posts, each total added up from the posts listed under it."""
    rows = com_rows(cid, rows)
    us = [x for x in rows if x["force"] == "United States"]
    dm = sorted((x for x in us if x.get("src") == "DMDC"), key=lambda x: -(x.get("count") or 0))
    ships = [x for x in us if x["kind"] in ("carrier", "amphib")]
    said = [x for x in us if x.get("announced") or x.get("said_by")]
    crews = [x for x in us if x.get("crew")]
    news = [x for x in us if x not in dm and x not in ships and x not in said and x not in crews]
    checks = dep_checks_for(us)
    by = {}
    for x in rows:
        if x["force"] != "United States":
            f = by.setdefault(x["force"], {"force": x["force"], "country": x["country"], "posts": []})
            f["posts"].append(x)
    others, wars = [], dep_wars()
    for f in sorted(by.values(), key=lambda f: (-dep_troops(f["posts"]), -len(f["posts"]), f["force"])):
        ps = sorted(f["posts"], key=lambda x: -(x.get("count") or 0))
        rep, held, dup = dep_reported(ps, rows, wars)
        others.append({"force": f["force"], "country": f["country"], "troops": dep_troops(ps), "ships": dep_ships(ps),
                       "official": all(x.get("official") for x in ps), "posts": [dep_short(x) for x in ps],
                       "reported": rep, "reported_held": held, "reported_dup": dup,
                       "post_srcs": dep_post_srcs(ps), "reported_srcs": dep_line_srcs(ps)})
    return {"us": {"active": sum(x.get("count") or 0 for x in dm), "guard": sum(x.get("guard") or 0 for x in dm),
                   "civ": sum(x.get("civ") or 0 for x in dm), "has_guard": any("guard" in x for x in dm),
                   "rows": [{"where": x["where"], "active": x.get("count") or 0, "guard": x.get("guard"), "civ": x.get("civ"),
                             "detail": x.get("detail") or "", "guard_detail": x.get("guard_detail") or ""} for x in dm],
                   "ships": [{"what": x["what"], "kind": x["kind"], "where": x["where"], "detail": x.get("detail") or "", "asof": x.get("asof") or "",
                              "url": x.get("url") or "", "crew": sum(c["count"] for c in crews if c["what"] == x["what"])} for x in ships],
                   "afloat": sum(c["count"] for c in crews), "grid": dep_grid(us),
                   "gear": dep_gear(rows), "uncounted": presence_places(cid),
                   "news": dep_reported(news, rows, wars)[0] + [dep_short(x) for x in news if x["kind"] != "troops"], "news_troops": 0, "bases": {},
                   "news_srcs": dep_line_srcs(news),
                   "announced": [dep_announced(x) for x in said] + [dep_announced(x) for x in dep_official(region=True) if x["command"] == cid],
                   "base_names": DEP_BASES,
                   "checks": [c for c in checks if c["status"] != "single"],
                   "posts": dep_posts([x for x in us if x["kind"] == "troops"], checks),
                   "total": dep_troops([x for x in us if x["kind"] == "troops"])},
            "others": others, "rows": rows}


def com_countries(c):
    """A command's countries as the map outlines and the War Room know them."""
    return set(c.get("countries") or [])


def com_svg(cs, box=(-170.0, -56.0, 180.0, 76.0), w=1000, rows=(), theaters=()):
    """The world or one area with each command's countries shaded its colour, deployments marked as on the
    War Room's map, and theaters as rings in their level's colour."""
    colour = {c["id"]: c.get("color") or "#888" for c in cs}
    fills = lambda name: colour.get(command_of(name))
    lv = {"FLASH": "#C0392B", "IMMEDIATE": "#D35400", "PRIORITY": "#B7950B", "ROUTINE": "#5B7090"}
    rings = []
    for t in theaters:
        pt = next((p for p in (dep_point(c) for c in t.get("countries") or []) if p), None)
        if pt:
            rings.append((pt[0], pt[1], 5.5, lv.get(t.get("level") or "", "#5B7090"), "", t.get("name") or "",
                          mark_data(k="War Room theater", h=t.get("name") or "", x=(t.get("level") or "").title(), th=t.get("id") or "")))
    return dep_svg(list(rows), w=w, box=tuple(box), fills=fills, dots=rings)


def com_theaters(cid=None):
    """The War Room's theaters with their level and the commands they fall under."""
    from piquet.warroom import load_theaters  # imported when called: defined later
    lv = {t["id"]: t for t in (PICTURE.get("war") or {}).get("theaters") or []}
    out = []
    for t in load_theaters():
        ids = commands_of_theater(t)
        if cid is None or cid in ids:
            w = lv.get(t["id"]) or {}
            out.append({"id": t["id"], "name": t["name"], "countries": t.get("countries") or [], "level": w.get("level") or "",
                        "commands": ids, "active": bool(w.get("n_events")), "home": t.get("command") or (ids[0] if ids else "")})
    return out


def com_groups(c):
    """Groups page entries with members in a command's area, most members there first."""
    from piquet.warroom import load_groups  # imported when called: defined later
    area = com_countries(c)
    out = []
    for g in load_groups():
        n = sorted(g["_members"] & area)
        if n:
            out.append({"id": g["id"], "name": g["name"], "n": len(n), "of": len(g["_members"]), "members": n[:12]})
    out.sort(key=lambda g: (-g["n"], g["name"]))
    return out[:24]


def commands_view():
    """commands_view with each setting read once (kv_memo)."""
    with kv_memo():
        return _commands_view_raw()


def _commands_view_raw():
    """The Commands page's first tab: the world shaded by command, and a card for each command."""
    cs = commands_all()
    try:
        every = dep_all()
    except Exception as e:
        log(f"Commands: deployments left out ({e})")
        every = []
    ths = com_theaters()
    cards = []
    for c in cs:
        card = {k: c.get(k) for k in ("id", "name", "short", "kind", "hq", "color", "edited")}
        said = com_said(c["id"])
        top = (said["official"] or [None])[0]
        news = com_news(c, n=1)
        card.update(leader=said["leader"].get("leader", ""), since=said["leader"].get("since", ""),
                    newest={"title": top["title"], "url": top["url"], "ts": top["ts"], "src": "DVIDS" if top["src"] == "DVIDS" else c["short"]} if top
                    else {"title": news[0]["title"], "url": news[0]["url"], "ts": news[0]["published"], "src": news[0]["source"]} if news else None)
        if c["kind"] == "area":
            f = com_forces(c["id"], every)
            mine = [t for t in ths if c["id"] in t["commands"]]
            card.update(theaters=[{"id": t["id"], "name": t["name"], "level": t["level"], "shared": len(t["commands"]) > 1} for t in mine],
                        us_active=f["us"]["active"], us_guard=f["us"]["guard"], has_guard=f["us"]["has_guard"], ships=len(f["us"]["ships"]),
                        others=len(f["others"]), n_countries=len(c.get("countries") or []))
        cards.append(card)
    off = kv_get("dep_off") or {}
    return {"commands": cards, "svg": com_svg(cs, rows=[x for x in dep_best(every) if x["force"] == "United States"],
                                              theaters=[t for t in ths if t["active"]]),
            "asof": dep_asof(off)}


def command_view(cid):
    """One command's tab: its area map, theaters, forces, groups; dates ahead come from the calendar."""
    c = next((x for x in commands_all() if x["id"] == cid), None)
    if not c:
        return None
    out = {k: c.get(k) for k in ("id", "name", "short", "kind", "hq", "color", "edited", "names", "feed")}
    out.update(com_said(cid), news=com_news(c), terms=com_terms(c), posture=posture_for(cid))
    if c["kind"] != "area":
        return out
    f = com_forces(cid)
    ths = com_theaters(cid)
    off = kv_get("dep_off") or {}
    out.update(countries=sorted(c.get("countries") or []), seas=c.get("seas") or [],
               theaters=[dict(t, shared=[x for x in t["commands"] if x != cid]) for t in ths],
               us={k: v for k, v in f["us"].items()}, others=f["others"], groups=com_groups(c),
               svg=com_svg([c], box=c.get("box") or (-170.0, -56.0, 180.0, 76.0), rows=f["rows"], theaters=ths),
               legend=dep_legend(f["rows"]) if f["rows"] else "",
               asof=dep_asof(off))
    return out


# ---- what the commands say, who leads them, and the news about them
# DVIDS (the military's own media hub) by command when its free key is set, a command's own feed where one
# answers, and the commander and headquarters as Wikidata lists them, once a week. The command web pages
# refuse automated readers and are never read. News about a command comes from what Piquet already holds.
DVIDS_SEARCH = "https://api.dvidshub.net/search"
COM_KEEP = 60        # days an item from a command is kept
COM_ITEMS = 30       # items kept per command
COM_DVIDS_MB = 0.11  # one DVIDS search of 15 news items, short descriptions, and its newest two pictures 
COM_FEED_MB = 0.02
COM_WD_EVERY = 7 * 86400
COM_STALE = 30       # days without a new item before a feed is marked stale
COM_RECENT_LEADER = 4 * 365 * 86400  # a commander's name is looked for in the news only when Wikidata's entry is this recent


def com_dvids(c, key):
    """A command's newest DVIDS news stories: title, link, date, the unit and where."""
    q = urlencode({"api_key": key, "cocom": c["dvids"], "type[]": "news", "sort": "publishdate", "sortdir": "desc", "max_results": 15,
                   "short_description_length": 300, "fields": "title,url,publishdate,date,short_description,unit_name,country,city,thumbnail"})
    _, raw, _ = fetch_bytes(f"{DVIDS_SEARCH}?{q}", limit=400_000)
    out = []
    for x in (json.loads(raw.decode("utf-8", "replace")) or {}).get("results") or []:
        url, title = str(x.get("url") or ""), clean(str(x.get("title") or ""))
        if not url.startswith("https://") or not title:
            continue
        ts = com_ts(x.get("publishdate") or x.get("date"))
        out.append({"title": title[:300], "url": url, "ts": ts, "descr": clean(str(x.get("short_description") or ""))[:400],
                    "by": clean(str(x.get("unit_name") or ""))[:120], "where": ", ".join(clean(str(x.get(k) or "")) for k in ("city", "country") if x.get(k))[:120],
                    "src": "DVIDS", "thumb": com_thumb(x.get("thumbnail"))})
    return out


def com_thumb(t):
    """A DVIDS story's picture address (its thumbnail), or "" (a U.S. government picture for the command's PROSE page)."""
    u = t.get("url") if isinstance(t, dict) else t if isinstance(t, str) else ""
    return str(u) if str(u or "").startswith("https://") and len(str(u)) <= 600 else ""


COM_PICS = 2         # a command's newest DVIDS pictures kept each read, when Pictures (Data use) and Pictures in PROSE pages are on


def com_keep_pics(xs):
    """Keep the newest DVIDS stories' pictures (COM_PICS, about 40 KB each) so the command's PROSE page can show one
    without a download when it is drawn. Nothing when pictures are off or Piquet is on standby."""
    from piquet.reports import image_data  # imported when called: defined later
    from piquet.settings import usage_cfg  # imported when called: defined later
    u = usage_cfg()
    if not (u.get("pictures", True) and u.get("prose_pictures", True) is not False) or standby():
        return 0
    n = 0
    for x in sorted((x for x in xs if x.get("thumb")), key=lambda x: -(x.get("ts") or 0))[:COM_PICS]:
        try:
            if image_data(x["thumb"]):
                n += 1
        except Exception as e:
            log(f"Commands picture {x['thumb'][:80]}: {e}")
    return n


def com_ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def com_feed(c):
    """A command's own feed: its items as published, newest first."""
    _, raw, _ = fetch_bytes(c["feed"], limit=600_000)
    out = [{"title": clean(x.get("title") or "")[:300], "url": x["url"], "ts": x.get("ts") or 0, "descr": clean(x.get("descr") or "")[:400],
            "by": c["short"], "where": "", "src": "feed"} for x in parse_feed(raw) if x.get("url") and x.get("title")]
    return sorted(out, key=lambda x: -x["ts"])


def com_wikidata(cs):
    """Each command's commander and headquarters as Wikidata lists them, in one query: of the statements
    for "commanded by" and "director / manager" not marked deprecated and with no end date, the one that
    starts last (a preferred one first when two start together)."""
    qs = {c["wikidata"]: c["id"] for c in cs if re.fullmatch(r"Q\d+", str(c.get("wikidata") or ""))}
    if not qs:
        return {}
    q = ("SELECT ?c ?v ?vLabel ?rank ?start ?end ?hqLabel WHERE { VALUES ?c { " + " ".join(f"wd:{k}" for k in qs) + " } "
         "OPTIONAL { VALUES (?prop ?ps) { (p:P4791 ps:P4791) (p:P1037 ps:P1037) (p:P488 ps:P488) } ?c ?prop ?s . ?s ?ps ?v ; wikibase:rank ?rank . "
         "OPTIONAL { ?s pq:P580 ?start } OPTIONAL { ?s pq:P582 ?end } } OPTIONAL { ?c wdt:P159 ?hq } "
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
    _, raw, _ = fetch_bytes("https://query.wikidata.org/sparql?format=json&query=" + quote(q), 400_000,
                            extra={"Accept": "application/sparql-results+json"})
    return com_wd_pick(json.loads(raw.decode("utf-8", "replace")), qs)


def com_wd_pick(d, qs):
    out, now = {}, time.time()
    for b in (d.get("results") or {}).get("bindings") or []:
        qid = b.get("c", {}).get("value", "").rsplit("/", 1)[-1]
        cid = qs.get(qid)
        if not cid:
            continue
        o = out.setdefault(cid, {"qid": qid, "hq": "", "leader": "", "since": "", "_best": None, "at": now})
        if b.get("hqLabel", {}).get("value") and not o["hq"]:
            o["hq"] = clean(b["hqLabel"]["value"])[:120]
        name = clean(b.get("vLabel", {}).get("value", ""))
        rank = b.get("rank", {}).get("value", "").rsplit("#", 1)[-1]
        if not name or re.fullmatch(r"Q\d+", name) or rank == "DeprecatedRank" or b.get("end", {}).get("value"):
            continue
        start = b.get("start", {}).get("value", "")[:10]
        key = (start, rank == "PreferredRank")
        if o["_best"] is None or key > o["_best"]:
            o.update(_best=key, leader=name[:120], since=start)
    for o in out.values():
        o.pop("_best", None)
    return out


def com_estimate(ev):
    """One Commands pull in MB: a DVIDS search a command when the key is set, each feed, and the weekly
    Wikidata query shared over the runs between."""
    from piquet.profiles import WD_MB, free_key  # imported when called: defined later
    cs = commands_all()
    gap = ev if isinstance(ev, (int, float)) and ev else 720
    return (COM_DVIDS_MB * sum(1 for c in cs if c.get("dvids")) if free_key("dvids") else 0.0) \
        + COM_FEED_MB * sum(1 for c in cs if c.get("feed")) + WD_MB * 3 * min(1.0, gap / (COM_WD_EVERY / 60)) \
        + POSTURE_MB * min(1.0, gap / (POSTURE_EVERY / 60))


def com_live():
    return kv_get("com_live", {}) or {}


def commands_cycle(force=False):
    """The Commands pull: DVIDS for each command when its key is set, each command's own feed, and Wikidata's
    commanders once a week (or when pressed). A source that fails keeps its last items and says why."""
    from piquet.profiles import free_key  # imported when called: defined later
    cs = commands_all()
    live = com_live()
    items, state = live.get("items") or {}, live.get("state") or {}
    key = (free_key("dvids") or {}).get("key")
    now, cut, n = time.time(), time.time() - COM_KEEP * 86400, 0
    for c in cs:
        st = state.setdefault(c["id"], {})
        got = []
        for src, want, fn in (("dvids", bool(key and c.get("dvids")), lambda: com_dvids(c, key)), ("feed", bool(c.get("feed")), lambda: com_feed(c))):
            if not want:
                st.pop(src, None)
                continue
            try:
                xs = fn()
                got += xs
                st[src] = {"at": now, "n": len(xs), "newest": max((x["ts"] for x in xs), default=0), "error": ""}
            except Exception as e:
                st[src] = dict(st.get(src) or {}, at=now, error=str(e)[:200])
                log(f"Commands {c['short']} {src}: {e}")
        if not key:
            items[c["id"]] = [x for x in items.get(c["id"]) or [] if x.get("src") != "DVIDS"]
        if not c.get("feed"):
            items[c["id"]] = [x for x in items.get(c["id"]) or [] if x.get("src") != "feed"]
        seen, merged = set(), []
        for x in sorted(got + list(items.get(c["id"]) or []), key=lambda x: -(x.get("ts") or 0)):
            if x["url"] in seen or (x.get("ts") or 0) < cut:
                continue
            seen.add(x["url"])
            merged.append(x)
        n += len({x["url"] for x in got} - {x["url"] for x in items.get(c["id"]) or []})
        items[c["id"]] = merged[:COM_ITEMS]
        com_keep_pics([x for x in got if x.get("src") == "DVIDS"])
    if force or now - live.get("wd_at", 0) > COM_WD_EVERY:
        try:
            live["wd"] = com_wikidata(cs)
            live["wd_at"], live["wd_error"] = now, ""
        except Exception as e:
            live["wd_error"] = str(e)[:200]
            log(f"Commands Wikidata: {e}")
    live.update(items=items, state=state, at=now)
    kv_set("com_live", live)
    _COM.pop("news", None)
    try:
        posture_cycle(force)
    except Exception as e:
        log(f"Commands posture statements: {e}")
    return n


# ---- posture statements to Congress
# Each year the commanders testify on their command's posture before the armed services committees. The House
# committee's calendar lists the hearings and its pages link each witness's written statement; Piquet reads
# the calendar once a week, then each new posture hearing's page once, and keeps the links. The statements
# themselves (PDFs) are never downloaded. The Senate committee's site refuses automated readers.
HASC_CAL = "https://armedservices.house.gov/calendar/?EventTypeID=214&Page={}"
HASC_EVENT = "https://armedservices.house.gov/calendar/eventsingle.aspx?EventID={}"
SASC_HEARINGS = "https://www.armed-services.senate.gov/hearings"
POSTURE_PAGES = 4          # calendar pages read each week (10 hearings a page; about two years)
POSTURE_EVERY = 7 * 86400
POSTURE_MB = 0.05 * POSTURE_PAGES


def posture_list(text):
    """(event id, title) for each posture hearing on a calendar page."""
    out = []
    for m in re.finditer(r'EventID=(\d+)"[^>]*>(.*?)</a>', text or "", re.S):
        t = clean(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))))
        if re.search(r"\bposture\b", t, re.I) and m.group(1) not in [x[0] for x in out]:
            out.append((m.group(1), t))
    return out


def posture_command(*texts):
    """The command a witness or a statement belongs to, from the witness's office or the file's name."""
    for c in commands_all():
        for nm in sorted(set((c.get("names") or []) + [c["name"], c["short"]]), key=len, reverse=True):
            rx = r"\b" + re.escape(nm) + r"\b" if len(nm) > 8 else r"(?<![A-Za-z])" + re.escape(nm) + r"(?![a-z])"
            if any(re.search(rx, x or "", re.I if len(nm) > 8 else 0) for x in texts):
                return c["id"]
    return ""


def posture_read(text, eid, title):
    """One hearing: its date and each witness with office, statement link and command."""
    t = text or ""
    date = ""
    m = re.search(r"webicon-cal\"></span>\s*\w+day,\s*(\w+ \d{1,2}, \d{4})", t)
    if m:
        try:
            date = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
        except ValueError:
            pass
    sec = re.split(r"<h5[^>]*>(?:<span>)?\s*Witnesses", t, 1)
    wit = []
    if len(sec) == 2:
        body = re.split(r"<h5", sec[1], 1)[0]
        cur = None
        for p in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S):
            a = re.search(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', p, re.S)
            txt = clean(html.unescape(re.sub(r"<[^>]+>", " ", p))).strip()
            if a:
                cur = {"name": clean(html.unescape(re.sub(r"<[^>]+>", " ", a.group(2)))), "pdf": urljoin(HASC_EVENT.format(eid), a.group(1)), "office": []}
                wit.append(cur)
            elif cur and txt:
                cur["office"].append(txt)
    for w in wit:
        w["office"] = ", ".join(w["office"])[:200]
        tag = re.sub(r"[_-]", " ", w["pdf"].rsplit("/", 1)[-1])
        w["command"] = posture_command(w["office"]) or posture_command(tag)
        if not w["pdf"].lower().endswith(".pdf"):
            w["pdf"] = ""
    return {"id": eid, "title": re.sub(r"^[^:]{0,60}Hearing:\s*", "", title), "date": date, "url": HASC_EVENT.format(eid),
            "chamber": "House", "witnesses": wit, "commands": sorted({w["command"] for w in wit if w["command"]})}


def posture_cycle(force=False):
    """The House calendar once a week; a posture hearing not seen yet is read once."""
    cur = kv_get("posture") or {}
    if not force and time.time() - cur.get("at", 0) < POSTURE_EVERY:
        return
    items, err = dict(cur.get("items") or {}), ""
    try:
        for page in range(1, POSTURE_PAGES + 1):
            _, t = fetch(HASC_CAL.format(page))
            for eid, title in posture_list(t):
                if eid in items and items[eid].get("witnesses"):
                    continue
                _, et = fetch(HASC_EVENT.format(eid))
                items[eid] = posture_read(et, eid, title)
    except Exception as e:
        err = str(e)[:200]
    kv_set("posture", {"at": time.time(), "items": items, "error": err})


def posture_for(cid):
    """A command's posture hearings, newest first, each with that command's witnesses first."""
    cur = kv_get("posture") or {}
    out = []
    for h in (cur.get("items") or {}).values():
        if cid not in h.get("commands", []):
            continue
        ws = sorted(h["witnesses"], key=lambda w: w.get("command") != cid)
        out.append(dict(h, witnesses=ws))
    out.sort(key=lambda h: h.get("date") or "", reverse=True)
    return {"hearings": out[:12], "at": cur.get("at", 0), "error": cur.get("error", ""), "senate": SASC_HEARINGS}


def com_terms(c, wd=None):
    """The words a command goes by in the news: its names, and its commander when Wikidata's entry is recent."""
    names = list(c.get("names") or []) + [c["name"], c["short"]]
    w = wd if wd is not None else com_leader(c)
    if w.get("leader") and w.get("since") and com_ts(w["since"] + "T00:00:00+00:00") > time.time() - COM_RECENT_LEADER:
        names.append(w["leader"])
    return list(dict.fromkeys(n for n in names if n and len(n) >= 4))


def _com_rows(days):
    """The last days' reports that name any command, read once for every command (one scan per command
    took 6 s a page on a Pi). Kept until the picture changes, or 15 minutes."""
    gen = PICTURE.get("generated")
    cache = _COM.setdefault("rows", {})
    terms = sorted({t for c in commands_all() for t in com_terms(c)}, key=len, reverse=True)
    k = (gen, days, json.dumps(terms))
    if cache.get("k") == k and time.time() - cache.get("at", 0) < 900:
        return cache["rows"]
    fold = lambda x: "".join(ch.lower() if ch.isascii() else ch for ch in x)
    blob = "lower(title||' '||coalesce(descr,'')||' '||coalesce(lede,''))"
    rows = db().execute(f"SELECT url, source, title, descr, lede, published FROM articles WHERE published > ? AND ("
                        + " OR ".join(f"instr({blob}, ?)>0" for _ in terms) + ") ORDER BY published DESC LIMIT 4000",
                        [time.time() - days * 86400] + [fold(t) for t in terms]).fetchall() if terms else []
    cache.update(k=k, at=time.time(), rows=rows)
    return rows


def com_news(c, days=14, n=20):
    """Reports Piquet already holds that name a command in their headline or opening, newest first.
    Downloads nothing; kept a few minutes for each picture."""
    gen = PICTURE.get("generated")
    cache = _COM.setdefault("news", {})
    k = (c["id"], gen, json.dumps(com_terms(c)))
    if k in cache and time.time() - cache[k][0] < 900:
        return cache[k][1]
    terms = com_terms(c)
    if not terms:
        return []
    rx = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + r")\b", re.I)
    out, seen = [], set()
    for url, source, title, descr, lede, pub in _com_rows(days):
        t = clean(title or "")
        m = rx.search(t) or rx.search(clean(" ".join(x for x in (descr, lede) if x))[:600])
        tk = re.sub(r"\W+", " ", t.lower()).strip()
        if not m or tk in seen:
            continue
        seen.add(tk)
        out.append({"title": t, "url": url, "source": source, "published": pub, "named": m.group(0)})
        if len(out) >= n:
            break
    if len(cache) > 64:
        cache.clear()
    cache[k] = (time.time(), out)
    return out


def com_leader(c):
    """Who leads a command: the reader's own entry under Manage commands, else Wikidata's."""
    if c.get("leader"):
        return {"leader": c["leader"], "since": c.get("leader_since") or "", "by": "you"}
    return dict((com_live().get("wd") or {}).get(c["id"]) or {}, by="Wikidata")


def com_said(cid):
    """What a command published itself, its sources' state, and Wikidata's commander, for the page."""
    from piquet.profiles import free_key  # imported when called: defined later
    live = com_live()
    st = (live.get("state") or {}).get(cid) or {}
    feeds = {}
    for src, s in st.items():
        stale = bool(s.get("newest")) and time.time() - s["newest"] > COM_STALE * 86400
        feeds[src] = {"at": s.get("at", 0), "n": s.get("n", 0), "newest": s.get("newest", 0), "error": s.get("error", ""), "stale": stale}
    return {"official": (live.get("items") or {}).get(cid) or [], "sources": feeds, "dvids_key": bool(free_key("dvids")),
            "leader": com_leader(next((c for c in commands_all() if c["id"] == cid), {"id": cid})),
            "wd_at": live.get("wd_at", 0), "wd_error": live.get("wd_error", "")}


# ---- commands in briefs, tearlines and editorials
COM_SHOWS = {"all": "Card, map and forces", "card": "Card", "map": "Area map", "forces": "Forces", "news": "From the command and the news"}


def com_badges(t):
    """The commands a theater falls under, for its card: id, short name and colour."""
    from piquet.warroom import load_theaters  # imported when called: defined later
    cs = {c["id"]: c for c in commands_all()}
    # The picture's copy of a theater carries its countries but not its waters; the theater itself has both.
    t = next((x for x in load_theaters() if x["id"] == t.get("id")), t) if t.get("id") else t
    return [{"id": i, "short": cs[i]["short"], "color": cs[i].get("color") or ""} for i in commands_of_theater(t) if i in cs]


def coms_snapshot():
    """The commands at the time of a brief: each area command's theaters with their level, U.S. forces and
    carriers in its area, other nations' forces, its commander and its newest release; the functional ones
    with their commander and newest release."""
    cs = commands_all()
    if not cs:
        return None
    every = dep_all()
    ths = com_theaters()
    out = []
    for c in cs:
        said = com_said(c["id"])
        top = (said["official"] or [None])[0]
        x = {"id": c["id"], "short": c["short"], "name": c["name"], "kind": c["kind"], "leader": said["leader"].get("leader", ""),
             "since": said["leader"].get("since", ""), "newest": {"title": top["title"], "url": top["url"], "ts": top["ts"]} if top else None}
        if c["kind"] == "area":
            f = com_forces(c["id"], every)
            mine = [t for t in ths if c["id"] in t["commands"]]
            x.update(theaters=[{"name": t["name"], "level": t["level"]} for t in mine], us_active=f["us"]["active"], us_guard=f["us"]["guard"],
                     has_guard=f["us"]["has_guard"], ships=[f"{s['what']} in {s['where']}" for s in f["us"]["ships"]],
                     others=[{"force": o["force"], "troops": o["troops"], "ships": o["ships"]} for o in f["others"][:6]])
        out.append(x)
    off = kv_get("dep_off") or {}
    return {"commands": out, "asof": dep_asof(off)}


def com_lines(x, full=True):
    """One command in a few lines of plain text, for a brief and the tearline."""
    lines = []
    if x["kind"] == "area":
        ths = x.get("theaters") or []
        lit = ", ".join(t["name"] + " " + t["level"].title() for t in ths if t["level"])
        bits = [f"{len(ths)} theater{'s' if len(ths) != 1 else ''}" + (f" ({lit})" if lit else "")]
        if x.get("us_active"):
            bits.append(f"{x['us_active']:,} U.S. active duty" + (f", {x['us_guard']:,} Guard and Reserve" if x.get("has_guard") and x.get("us_guard") else ""))
        if x.get("ships"):
            bits.append(f"{len(x['ships'])} carrier{'s' if len(x['ships']) != 1 else ''} or amphib{'s' if len(x['ships']) != 1 else ''}")
        lines.append("; ".join(bits))
        if full and x.get("ships"):
            lines.append("Ships: " + "; ".join(x["ships"][:4]))
        if full and x.get("others"):
            lines.append("Others: " + "; ".join(f"{o['force']}" + (f" {o['troops']:,} troops" if o["troops"] else f" {o['ships']} ships" if o["ships"] else "") for o in x["others"][:4]))
    if x.get("leader"):
        lines.append(f"Commander: {x['leader']}" + (f", since {x['since']}" if x.get("since") else ""))
    if full and x.get("newest"):
        lines.append(f"Latest from {x['short']}: {x['newest']['title']}")
    return lines


def com_block(v, title=""):
    """A command for a printed page: its card, its area map, its forces or what it published, or card, map
    and forces together."""
    from piquet.briefs import when_text  # imported when called: defined later
    from piquet.reports import as_int  # imported when called: defined later
    e_ = html.escape
    c = next((x for x in commands_all() if x["id"] == v.get("id")), None)
    if not c:
        return ""
    show = v.get("show") if v.get("show") in COM_SHOWS else "all"
    if c["kind"] != "area" and show in ("map", "forces", "all"):
        show = "card" if show != "all" else "all"
    said = com_said(c["id"])
    parts = []
    if show in ("card", "all"):
        L = said["leader"]
        head = " · ".join(x for x in (c.get("hq") or "", (L.get("leader", "") + (f", since {L['since']}" if L.get("since") else "")) if L.get("leader") else "") if x)
        kp = ""
        if c["kind"] == "area":
            f = com_forces(c["id"])
            ths = com_theaters(c["id"])
            k = [(len(ths), "theaters"), (f["us"]["active"], "U.S. active duty")] + ([(f["us"]["guard"], "Guard and Reserve")] if f["us"]["has_guard"] else []) \
                + [(len(f["us"]["ships"]), "carriers and amphibs"), (len(f["others"]), "other forces")]
            kp = "<div class=cmk>" + "".join(f"<div><b>{n:,}</b><span>{e_(l)}</span></div>" for n, l in k) + "</div>"
            lit = [t for t in ths if t["level"]]
            if ths:
                kp += "<p><b>Theaters:</b> " + e_(", ".join(t["name"] + (f" ({t['level'].title()})" if t["level"] else "") for t in (lit + [t for t in ths if not t["level"]])[:10])) + "</p>"
        top = said["official"][:2] if said["official"] else []
        news = "".join(f"<p class=cmn>{e_(x['title'])}</p>" for x in top)
        parts.append(f"<p class=cmh>{e_(head)}</p>{kp}{news}")
    if show in ("map", "all") and c["kind"] == "area":
        f = com_forces(c["id"])
        parts.append(com_svg([c], box=c.get("box") or (-170.0, -56.0, 180.0, 76.0), rows=f["rows"], theaters=com_theaters(c["id"])) + (dep_legend(f["rows"]) if f["rows"] else ""))
    if show in ("forces", "all") and c["kind"] == "area":
        f = com_forces(c["id"])
        us = f["us"]
        n = max(1, min(40, as_int(v.get("n"), 12)))
        g = us["has_guard"]
        rows = "".join(f"<tr><td>{e_(r['where'])}</td><td class=dn>{r['active']:,}</td>" + (f"<td class=dn>{(r['guard'] or 0):,}</td><td class=dn>{(r['civ'] or 0):,}</td>" if g else "") + "</tr>"
                       for r in us["rows"][:n])
        if rows:
            more = len(us["rows"]) - n
            rows += f"<tr><td><b>Total{f' ({more} more places)' if more > 0 else ''}</b></td><td class=dn><b>{us['active']:,}</b></td>" + (f"<td class=dn><b>{us['guard']:,}</b></td><td class=dn><b>{us['civ']:,}</b></td>" if g else "") + "</tr>"
            parts.append("<table class=dpt><tr><th>U.S. forces</th><th>Active duty</th>" + ("<th>Guard and Reserve</th><th>DoD civilians</th>" if g else "") + f"</tr>{rows}</table>")
        if us["ships"]:
            parts.append("<p class=cmn><b>Carriers and amphibious ships:</b> " + e_("; ".join(f"{s['what']} in {s['where']}" for s in us["ships"])) + "</p>")
        if f["others"]:
            parts.append("<p class=cmn><b>Other forces:</b> " + e_("; ".join(o["force"] + (f" {o['troops']:,} troops" if o["troops"] else f" {o['ships']} ships" if o["ships"] else "") for o in f["others"][:8])) + "</p>")
    if show == "news":
        n = max(1, min(20, as_int(v.get("n"), 6)))
        items = [(x["title"], ("DVIDS" if x["src"] == "DVIDS" else c["short"]) + (f", {when_text(x['ts'])}" if x.get("ts") else "")) for x in said["official"][:n]]
        items += [(x["title"], f"{x['source']}, {when_text(x['published'])}") for x in com_news(c, n=n)][:max(0, n - len(items))]
        if items:
            parts.append("".join(f"<p class=cmn>{e_(t)} <small>{e_(m)}</small></p>" for t, m in items))
    if not parts:
        return ""
    return f"<div class='dpx cmx'><div class=sh><h2>{e_(title or c['short'] + ' · ' + c['name'])}</h2></div>{''.join(parts)}</div>"


def com_menu():
    """The commands, for editorial mode's Sources."""
    return {"commands": [{"id": c["id"], "short": c["short"], "name": c["name"], "kind": c["kind"]} for c in commands_all()], "shows": COM_SHOWS}


def com_place_list():
    """Every country and water a command can hold, for Manage commands' pickers."""
    names = set()
    for c in commands_all():
        names |= set(c.get("countries") or [])
    names |= {c for cs in LEX["regions"].values() for c in cs}
    return sorted(n for n in names if n)


def com_save(b):
    """A command's name, short name, HQ, countries and waters as the reader set them. A country given to one
    command leaves any other."""
    cid = str(b.get("id") or "")
    cs = {c["id"]: c for c in commands_all()}
    if cid not in cs:
        raise ValueError("No such command")
    split = lambda v: [x.strip() for x in (v if isinstance(v, list) else str(v or "").split(",")) if x and x.strip()][:400]
    loc = kv_get("commands_local", {}) or {}
    edits = loc.setdefault("edit", {})
    e = dict(edits.get(cid) or {})
    for k in ("name", "short", "hq"):
        if k in b:
            v = clean(str(b.get(k) or ""))[:120]
            if not v and k != "hq":
                raise ValueError("A command needs a name and a short name")
            e[k] = v
    for k in ("countries", "seas"):
        if k in b:
            e[k] = list(dict.fromkeys(split(b[k])))
    if "leader" in b:
        e["leader"] = clean(str(b.get("leader") or ""))[:120]
        since = str(b.get("leader_since") or "").strip()
        if since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
            raise ValueError("Since is a date: year-month-day")
        e["leader_since"] = since if e["leader"] else ""
    if "feed" in b:
        f = str(b.get("feed") or "").strip()[:500]
        if f and not re.match(r"https?://[\w.-]+\.[a-z]{2,}(?:[/?#]|$)", f, re.I):
            raise ValueError("A feed is a web address starting with https://")
        e["feed"] = f or None
    if cs[cid]["kind"] != "area" and (e.get("countries") or e.get("seas")):
        raise ValueError("Only area commands hold countries")
    for n in e.get("countries") or []:
        for oid, o in cs.items():
            if oid != cid and n in (o.get("countries") or []):
                oe = dict(edits.get(oid) or {})
                oe["countries"] = [x for x in (oe.get("countries") or o.get("countries") or []) if x != n]
                edits[oid] = oe
                cs[oid] = dict(o, countries=oe["countries"])
    edits[cid] = e
    kv_set("commands_local", loc)
    com_drop()
    return next(c for c in commands_all() if c["id"] == cid)


def com_reset(cid):
    """Back to commands.json for one command."""
    loc = kv_get("commands_local", {}) or {}
    (loc.get("edit") or {}).pop(cid, None)
    kv_set("commands_local", loc)
    com_drop()


# What this file adds, for `from piquet.military import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
