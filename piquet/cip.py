"""S2 Underground's Common Intelligence Picture: its ArcGIS layers, with NOAA warnings, wildfires and quakes.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import base64, gzip, hashlib, html, io, json, os, re, threading, time, traceback
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ S2 Underground CIP (ArcGIS)

ARC_DATE = ("Date", "DateOfEvent", "eventTime", "FireDiscoveryDateTime", "UTC_ISSUE", "DateOfReport",
            "outstart", "ICS209ReportDateTime")
ARC_TYPE = ("AttackType", "IncidentType", "EventType", "CrimeType", "SupplyType", "InstallationType",
            "DroneType", "IncidentTypeCategory", "eventType", "Industry")
ARC_TITLE = ("IncidentName", "AttackMotive", "InstallationName", "place", "name", "Name", "Title")
ARC_NOTE = ("Notes", "Description", "Comments", "GeolocationNotes")
HAZARD_TITLES = ("Events by Magnitude", "Current Incidents", "NOAA Tornado Warnings",
                 "NOAA Flash Flood Warnings", "NOAA Severe Thunderstorm Warnings", "NOAA Special Marine Warnings")


def arc_json(url, timeout=60):
    _, raw, _ = fetch_bytes(url, limit=60_000_000, timeout=timeout)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8", "replace"))


def cip_layers():
    """The layers on S2's CIP web map, read once a day (the map's description is 1.8 MB), so new layers
    S2 adds show up by the next day."""
    hit = kv_get("cip_layers") or {}
    if hit.get("layers") and time.time() - hit.get("at", 0) < 86400:
        return hit["layers"]
    item = CFG.get("cip", {}).get("webmap", "204a59b01f4443cd96718796fd102c00")
    d = arc_json(f"https://www.arcgis.com/sharing/rest/content/items/{item}/data?f=json")
    out, seen_u = [], set()

    def walk(layers, path):
        for l in layers:
            url, title = l.get("url"), l.get("title") or ""
            if l.get("layerType") == "ArcGISFeatureLayer" and url and url not in seen_u:
                seen_u.add(url)
                s2 = "OeCRCKr7XFYQNdyJ" in url
                if s2 or title in HAZARD_TITLES:
                    out.append({"title": title, "url": url, "group": path[0] if path else "",
                                "s2": s2, "hazard": title in HAZARD_TITLES})
            walk(l.get("layers") or [], path + [title])
    walk(d.get("operationalLayers", []), [])
    if out:
        kv_set("cip_layers", {"at": time.time(), "layers": out})
    return out


def _centroid(g):
    if not g:
        return None
    if "x" in g:
        return g["y"], g["x"]
    pts = (g.get("rings") or g.get("paths") or [[]])[0]
    if not pts:
        return None
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def _shape(g):
    """A line or area as drawn: [["area" | "line", [[[lon, lat], ...], ...]]], to about a metre, at most
    4,000 points (an area's outline thinned evenly past that)."""
    if not g or "x" in g:
        return None
    kind, parts = ("area", g["rings"]) if g.get("rings") else ("line", g.get("paths") or [])
    total = sum(len(p) for p in parts)
    if not total:
        return None
    step = max(1, -(-total // 4000))
    out = []
    for p in parts:
        q = p[::step] if step > 1 else p
        if step > 1 and p and q[-1] != p[-1]:
            q = q + [p[-1]]
        if len(q) >= 2:
            out.append([[round(x, 5), round(y, 5)] for x, y, *_ in q])
    return [kind, out] if out else None


def place_of(pt, text):
    """Country (and US state) for a map point. Named places in the text win over geometry."""
    hits = countries_in(text)
    if pt:
        la, lo = pt
        if 24 <= la <= 50 and -125 <= lo <= -66 or 51 <= la <= 72 and -170 <= lo <= -129 or 18 <= la <= 23 and -161 <= lo <= -154:
            st = min(US_STATES, key=lambda s: km(pt, US_STATES[s]))
            if not hits or ("United States", "Americas") in hits:
                return "United States", st
        near = min(COUNTRY_PTS, key=lambda c: km(pt, COUNTRY_PTS[c]))
        if km(pt, COUNTRY_PTS[near]) < 900 and not hits:
            return near, ""
    if hits:
        return hits.most_common(1)[0][0][0], ""
    return "", ""


CIP_META = {}  # layer address -> {"at", "fields"}, kept a week: a layer's description runs to megabytes


def cip_layer(L, since, near=None):
    """One CIP layer's items as text: (kind, how many records came, items, sites, how many were recent).
    near: (lat, lon, km) reads only what lies within that distance, as a tripwire's check does."""
    if not CIP_META:
        CIP_META.update(kv_get("cip_meta") or {})
    m = CIP_META.get(L["url"])
    if not m or time.time() - m["at"] > 7 * 86400:
        m = CIP_META[L["url"]] = {"at": time.time(), "fields": {f["name"]: f["type"] for f in arc_json(L["url"] + "?f=json").get("fields", [])}}
        kv_set("cip_meta", CIP_META)
    fields = m["fields"]
    dfield = next((f for f in ARC_DATE if fields.get(f) == "esriFieldTypeDate"), None)
    order = f"{dfield} DESC" if dfield else "OBJECTID DESC"
    n = 300 if L["hazard"] else 2500
    where = ""
    if near:
        # Only what lies within the radius: a few records instead of the layer's thousands.
        lat, lon, radius = near
        where = (f"&geometry={lon},{lat}&geometryType=esriGeometryPoint&inSR=4326&spatialRel=esriSpatialRelIntersects"
                 f"&distance={radius}&units=esriSRUnit_Kilometer")
        n = 200
    q = arc_json(f"{L['url']}/query?where=1%3D1&outFields=*&returnGeometry=true&outSR=4326"
                 f"&geometryPrecision=5&maxAllowableOffset=0.0005&resultRecordCount={n}"
                 f"&orderByFields={quote(order)}{where}&f=json", timeout=90)
    items, sites = [], []
    feats = q.get("features", [])
    kind = "sites" if not dfield and any(f in fields for f in ("InstallationType", "InstallationName")) else \
        "hazard" if L["hazard"] else "incident"
    recent = 0
    for f in feats:
        a = {k: v for k, v in (f.get("attributes") or {}).items() if v not in (None, "", " ")}
        pt = _centroid(f.get("geometry"))
        typ = next((str(a[k]) for k in ARC_TYPE if a.get(k)), "")
        typ = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", typ)
        title = next((str(a[k]) for k in ARC_TITLE if a.get(k)), "") or typ or L["title"]
        notes = " ".join(str(a[k]) for k in ARC_NOTE if a.get(k))[:600]
        links = [str(v).strip() for k, v in a.items() if k.lower().startswith("research")
                 and str(v).strip().startswith("http")]
        if a.get("url") and str(a["url"]).startswith("http"):
            links.append(a["url"])
        if "mag" in a and a.get("place"):
            title = f"M{a['mag']:.1f} earthquake, {a['place']}"
        if a.get("WFILE"):
            title = f"{L['title'].replace('NOAA ', '').rstrip('s')} ({a.get('WFO', '').lstrip('K')})"
        if kind == "sites":
            if pt:
                sites.append({"layer": L["title"], "type": typ, "name": title[:80],
                              "status": a.get("OperationalStatus", ""), "lat": round(pt[0], 5),
                              "lon": round(pt[1], 5)})
            continue
        if a.get("IncidentTypeCategory") == "RX":
            continue  # prescribed burns
        if a.get("IncidentTypeCategory") == "WF":
            typ = "Wildfire"
            acres = a.get("DailyAcres") or a.get("CalculatedAcres") or a.get("DiscoveryAcres") or 0
            if acres < CFG.get("cip", {}).get("min_fire_acres", 100):
                continue
            title = f"{title.title()} fire" + (f", {acres:,.0f} acres" if acres else "") + \
                (f", {a['PercentContained']:.0f}% contained" if a.get("PercentContained") is not None else "")
        ts = a.get(dfield) / 1000 if dfield and isinstance(a.get(dfield), (int, float)) else None
        if L["hazard"] and a.get("UTC_EXPIRE") and a["UTC_EXPIRE"] / 1000 < time.time():
            continue
        if ts and ts < since and not L["hazard"]:
            continue
        if L["hazard"] and "mag" in a and (a["mag"] or 0) < 4.5:
            continue
        if L["hazard"] and ts and ts < time.time() - 7 * 86400:
            continue
        killed = sum(int(v) for k, v in a.items() if re.search(r"Killed$|^Fatalities$", k)
                     and str(v).isdigit())
        wounded = sum(int(v) for k, v in a.items() if re.search(r"Wounded$|^Injuries$", k)
                      and str(v).isdigit())
        text = " ".join([title, notes, a.get("FullStreetAddress", "") or "",
                         " ".join(urlparse(u).path.replace("-", " ") for u in links)])
        hint = countries_in(L["title"])
        country, state = place_of(pt, text)
        if hint and not countries_in(title + " " + notes):
            country = hint.most_common(1)[0][0][0]
        if a.get("POOState", "").startswith("US-"):
            country, state = "United States", US_ABBR.get(a["POOState"][3:], state)
        extra = {}
        for k in ("mag", "DailyAcres", "PercentContained", "alert", "tsunami"):
            if a.get(k) is not None:
                extra[k] = a[k]
        recent += 1
        uid = hashlib.sha1(f"{L['url']}#{a.get('OBJECTID')}".encode()).hexdigest()[:12]
        items.append({"id": uid, "layer": L["title"], "group": L["group"], "s2": L["s2"], "kind": kind,
                      "type": typ, "title": clean(title)[:160], "notes": clean(notes),
                      "ts": ts, "lat": round(pt[0], 5) if pt else None, "lon": round(pt[1], 5) if pt else None,
                      "country": country, "state": state, "killed": killed, "wounded": wounded,
                      "links": links[:4], "extra": extra})
        shp = _shape(f.get("geometry"))
        if shp:
            items[-1]["shape"] = shp
    return kind, len(feats), items, sites, recent


def cip_cycle():
    """Pull the S2 CIP layers as text: what, where, when, figures and S2's research links."""
    cfg = CFG.get("cip", {})
    if not cfg.get("enabled", True):
        return 0
    days = cfg.get("days", 30)
    since = time.time() - days * 86400
    layers = cip_layers()
    items, sites, summary = [], [], []
    for L in layers:
        try:
            kind, count, got, near_sites, recent = cip_layer(L, since)
        except Exception as e:
            log(f"cip {L['title']}: {e}")
            summary.append({**L, "count": 0, "recent": 0, "error": str(e)[:120]})
            continue
        items += got
        sites += near_sites
        summary.append({**L, "kind": kind, "count": count, "recent": recent})
    items.sort(key=lambda x: -(x["ts"] or 0))
    data = {"at": time.time(), "days": days, "layers": summary, "items": items, "sites": sites,
            "source": f"https://nexus-s2underground.hub.arcgis.com/maps/{cfg.get('webmap', '204a59b01f4443cd96718796fd102c00')}"}
    with open(os.path.join(DATA, "cip.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    CIP.clear()
    CIP.update(data)
    log(f"cip: {len(layers)} layers, {len(items)} dated items, {len(sites)} sites")
    return len(items)


CIP = {}


def cip_data():
    if not CIP:
        pj = os.path.join(DATA, "cip.json")
        if os.path.exists(pj):
            CIP.update(json.load(open(pj, encoding="utf-8")))
    return CIP


def cip_view(p):
    """The CIP from the reader's position: distance to each item, and news events that
    name the same country and share words with it."""
    from piquet.reports import as_int  # imported when called: defined later
    d = cip_data() or {}
    if not d and not official_data().get("items"):
        return {"at": None, "layers": [], "items": [], "near": [], "sites_near": []}
    here = profile_point(p)
    radius = max(1, as_int(p.get("radius_km"), 300))
    idx = PICTURE.get("index", {})
    by_country = defaultdict(list)
    for r in idx.values():
        if r["n_sources"] >= 2 or r["wire"]:
            for ctry in r["countries"][:2]:
                by_country[ctry].append(r)
    items = []
    for it in cip_items():
        it = dict(it)
        it["km"] = round(km(here, (it["lat"], it["lon"]))) if here and it["lat"] is not None else None
        words = set(tokens(it["title"] + " " + it["notes"])) - {"incident", "attack", "report"}
        links = []
        # An official item (an NWS alert, a TFR, an outage) is in the United States, like thousands of
        # events, so a news event must also name its state or county to be joined to it.
        place = [w for w in ([it.get("state")] + re.findall(r"([A-Z][a-z]+(?: [A-Z][a-z]+)?) County", it["title"])) if w] \
            if it.get("group") == "Official" else None
        if place is not None:
            words -= set(tokens(" ".join(place) + " " + it["title"].split(":", 1)[-1])) | OFFICIAL_STOP
        if words and it["country"]:
            for r in by_country.get(it["country"], []):
                if place is not None and not any(w in r["headline"] for w in place):
                    continue
                hit = words & set(r["terms"]) | words & set(tokens(r["headline"]))
                if len(hit) >= 2:
                    links.append((len(hit), r))
        links.sort(key=lambda x: (-x[0], -x[1]["n_sources"]))
        it["events"] = [{"id": r["id"], "headline": r["headline"], "level": r["level"],
                         "n_sources": r["n_sources"]} for _, r in links if not is_sports(r)][:3]
        items.append(it)
    near = [i for i in items if i["km"] is not None and i["km"] <= radius]
    if p.get("state"):
        near += [i for i in items if i["state"] == p["state"] and i not in near]
    near.sort(key=lambda i: (i["kind"] != "hazard", -(i["ts"] or 0)))
    sites_near = []
    if here:
        for s in d.get("sites", []):
            dist = km(here, (s["lat"], s["lon"]))
            if dist <= radius:
                sites_near.append(dict(s, km=round(dist)))
        sites_near.sort(key=lambda s: s["km"])
    site_types = Counter((s["layer"], s["type"]) for s in d.get("sites", []))
    off = official_data()
    layers = d.get("layers", []) + [{"title": L, "kind": "hazard", "hazard": True, "s2": False, "group": "Official",
                                     "recent": sum(1 for i in off.get("items") or [] if i["layer"] == L), "count": 0}
                                    for L in ("NWS alerts", "FAA TFRs", "Power outages")]
    return {"at": d.get("at") or off.get("at"), "days": d.get("days") or 30, "source": d.get("source"), "layers": layers,
            "items": items, "near": near[:60], "sites_near": sites_near[:40], "here": here, "radius": radius,
            "site_types": [{"layer": k[0], "type": k[1], "n": n} for k, n in site_types.most_common(30)]}


# ---------------------------------------------------------------- official feeds
# Straight from the agencies, for the states around the AO: National Weather Service alerts
# (warnings, watches and advisories), FAA temporary flight restrictions, and power outages by
# county (ORNL's ODIN feed of utility reports). They join the CIP's items as hazards, so they show
# on the map, in each brief's HOMEFRONT and, when serious, set off tripwires. CISA's catalog of
# known exploited vulnerabilities is read at most twice a day for the briefs.
OFFICIAL_FEEDS = {}
OFFICIAL_UA = {"User-Agent": f"{APP}/1.0 (self-hosted news monitor)", "Accept": "application/geo+json, application/json"}
STATE_FIPS = dict(zip("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
                      "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR".split(),
                      "01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 "
                      "34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56 72".split()))
NWS_TRIP = re.compile(r"Tornado Warning|Flash Flood (Warning|Emergency)|Severe Thunderstorm Warning|Extreme Wind Warning|"
                      r"Hurricane Warning|Storm Surge Warning|Tsunami Warning|Blizzard Warning|Ice Storm Warning|"
                      r"Fire Warning|Civil (Danger|Emergency)|Evacuation|Shelter In Place|Law Enforcement Warning|"
                      r"Hazardous Materials Warning|Nuclear Power Plant Warning|Radiological Hazard Warning|Dust Storm Warning")
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
COUNTY_PTS = {}
# Words every official item carries, which say nothing about which news story it belongs to.
OFFICIAL_STOP = set(tokens("warning watch advisory statement issued until nws national weather service customers "
                           "without power outage outages county counties utilities reported report flight restriction "
                           "restrictions temporary tfr nautical miles radius continues following effect expected"))


def county_points():
    """(state FIPS, county name) -> (lat, lon), from the map's county outlines."""
    if not COUNTY_PTS:
        g = json.loads(geo_layer("counties"))
        s = g["scale"]
        for name, st, rings in g["features"]:
            big = max(rings, key=len)
            COUNTY_PTS[(str(st), name.lower())] = (sum(big[1::2]) / len(big[1::2]) / s, sum(big[0::2]) / len(big[0::2]) / s)
    return COUNTY_PTS


def states_near(here, radius, p):
    """The AO's state and the states whose centre is within reach of the AO radius, as abbreviations."""
    names = {p.get("state")} | {s for s in US_STATES if km(here, US_STATES[s]) <= radius + 350}
    return sorted(a for a, s in US_ABBR.items() if s in names)


def iso_ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else None
    except ValueError:
        return None


def official_item(layer, uid, typ, title, notes, ts, pt, state, links, extra):
    return {"id": hashlib.sha1(f"{layer}#{uid}".encode()).hexdigest()[:12], "layer": layer, "group": "Official", "s2": False,
            "kind": "hazard", "type": typ, "title": clean(title)[:160], "notes": clean(notes)[:600], "ts": ts,
            "lat": round(pt[0], 5), "lon": round(pt[1], 5), "country": "United States", "state": state,
            "killed": 0, "wounded": 0, "links": links, "extra": extra}


def nws_items(abbrs, here):
    from piquet.briefs import first_sentence  # imported when called: defined later
    _, raw, _ = fetch_bytes("https://api.weather.gov/alerts/active?status=actual&area=" + ",".join(abbrs),
                            limit=8_000_000, timeout=40, extra=OFFICIAL_UA)
    pts, now, out = county_points(), time.time(), []
    for f in json.loads(raw).get("features", []):
        pr = f.get("properties") or {}
        exp = iso_ts(pr.get("ends") or pr.get("expires"))
        if pr.get("messageType") == "Cancel" or exp and exp < now:
            continue
        # The affected county nearest the AO, so the distance is to the closest part of the alert.
        cands = []
        for part in (pr.get("areaDesc") or "").split(";"):
            m = re.match(r"\s*(.+?),\s*([A-Z]{2})\s*$", part)
            if m and (STATE_FIPS.get(m.group(2)), m.group(1).lower()) in pts:
                cands.append((pts[(STATE_FIPS[m.group(2)], m.group(1).lower())], US_ABBR.get(m.group(2), "")))
        g = f.get("geometry") or {}
        if g.get("type") in ("Polygon", "MultiPolygon"):
            ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
            cands.append(((sum(c[1] for c in ring) / len(ring), sum(c[0] for c in ring) / len(ring)), cands[0][1] if cands else ""))
        if not cands:
            continue
        pt, st = min(cands, key=lambda c: km(here, c[0]))
        ev = pr.get("event") or "Weather alert"
        areas = (pr.get("areaDesc") or "").split(";")
        where = "; ".join(a.strip() for a in areas[:2]) + (f" and {len(areas) - 2} more" if len(areas) > 2 else "")
        out.append(official_item("NWS alerts", pr.get("id") or f.get("id"), ev, f"{ev}: {where}",
                                 (pr.get("headline") or "") + ". " + first_sentence(re.sub(r"^[\s.*]+", "", pr.get("description") or ""), 300),
                                 iso_ts(pr.get("sent") or pr.get("onset")), pt, st, [f.get("id") or ""],
                                 {"severity": pr.get("severity"), "urgency": pr.get("urgency"), "expires": exp,
                                  "tripwire": bool(NWS_TRIP.search(ev)) and pr.get("severity") in ("Severe", "Extreme", None)}))
        if g.get("type") in ("Polygon", "MultiPolygon"):
            # The warning's own area, drawn on the map.
            shp = _shape({"rings": g["coordinates"] if g["type"] == "Polygon" else [r for poly in g["coordinates"] for r in poly]})
            if shp:
                out[-1]["shape"] = shp
    return out


def tfr_dt(s):
    try:
        return datetime.strptime(s.strip(), "%B %d, %Y at %H%M UTC").replace(tzinfo=UTC).timestamp()
    except (ValueError, AttributeError):
        return None


def tfr_items(abbrs, here):
    from piquet.briefs import when_text  # imported when called: defined later
    _, raw, _ = fetch_bytes("https://tfr.faa.gov/tfrapi/exportTfrList", timeout=30, extra=OFFICIAL_UA)
    out, now = [], time.time()
    for t in [t for t in json.loads(raw) if t.get("state") in abbrs][:15]:
        nid = t.get("notam_id") or ""
        try:
            _, body, _ = fetch_bytes("https://tfr.faa.gov/tfrapi/getWebText?notamId=" + quote(nid, safe="/"), timeout=30, extra=OFFICIAL_UA)
            text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", json.loads(body)[0]["text"])))
        except Exception as e:
            log(f"official: TFR {nid}: {e}")
            continue
        ll = re.search(r"Latitude:\s*(\d+)\D+(\d+)\D+(\d+(?:\.\d+)?)\D*([NS]).{0,8}?Longitude:\s*(\d+)\D+(\d+)\D+(\d+(?:\.\d+)?)\D*([EW])", text)
        if not ll:
            continue
        dms = lambda d, m, s_, h: (int(d) + int(m) / 60 + float(s_) / 3600) * (-1 if h in "SW" else 1)
        pt = (dms(*ll.group(1, 2, 3, 4)), dms(*ll.group(5, 6, 7, 8)))
        g = lambda rx: (re.search(rx, text) or [None, ""])[1]
        start, end = tfr_dt(g(r"Beginning Date and Time\s*:\s*(.+? UTC)")), tfr_dt(g(r"Ending Date and Time\s*:\s*(.+? UTC)"))
        if end and end < now:
            continue
        radius = g(r"Radius:\s*([\d.]+) nautical miles")
        loc = g(r"Location\s*:\s*(.+?) Beginning") or t.get("description", "")
        reason = g(r"Reason for NOTAM\s*:\s*(.+?) Type")
        span = (f"from {when_text(start)}" if start else "") + (f" to {when_text(end)}" if end else "")
        out.append(official_item("FAA TFRs", nid, (t.get("type") or "TFR").title(),
                                 f"Flight restriction ({(t.get('type') or 'TFR').lower()}): {loc}",
                                 f"{reason}. {span}." + (f" Radius {radius} nautical miles." if radius else ""),
                                 tfr_dt(g(r"Issue Date\s*:\s*(.+? UTC)")) or start, pt, US_ABBR.get(t.get("state"), ""),
                                 ["https://tfr.faa.gov/tfr3/?page=detail_" + nid.replace("/", "_")],
                                 {"start": start, "end": end, "radius_nm": float(radius) if radius else None, "tripwire": False}))
    return out


def power_items(abbrs, here):
    from piquet.briefs import when_text  # imported when called: defined later
    states = [US_ABBR[a] for a in abbrs if a in US_ABBR]
    q = {"select": "communitydescriptor, county, state, sum(metersaffected) as out, count(*) as n, min(reportedstarttime) as since",
         "where": "state in (" + ",".join(f'"{s}"' for s in states) + ")", "group_by": "communitydescriptor, county, state",
         "order_by": "out desc", "limit": 100}
    _, raw, _ = fetch_bytes("https://ornl.opendatasoft.com/api/explore/v2.1/catalog/datasets/odin-real-time-outages-county/records?"
                            + urlencode(q), timeout=40, extra=OFFICIAL_UA)
    pts, out = county_points(), []
    for r in json.loads(raw).get("results", []):
        n = int(r.get("out") or 0)
        key = (str(r.get("communitydescriptor") or "")[:2], (r.get("county") or "").lower())
        if n < 50 or key not in pts:
            continue
        out.append(official_item("Power outages", r.get("communitydescriptor"), "Power outage",
                                 f"{n:,} customers without power: {r['county']} County, {r['state']}",
                                 f"{r.get('n') or 1} outage report{'s' if (r.get('n') or 1) != 1 else ''} from utilities, as gathered by ORNL's ODIN."
                                 + ("" if r.get("since") else f" Start time not given; out as of {when_text(time.time())}."),
                                 iso_ts(r.get("since")) or time.time(), pts[key], r["state"],
                                 ["https://ornl.opendatasoft.com/explore/dataset/odin-real-time-outages-county/table/?refine.state="
                                  + quote(r["state"])], {"customers": n, "tripwire": n >= 2000}))
    return out


def kev_refresh(prev, since=""):
    """CISA's known exploited vulnerabilities from the last 60 days, each with when Piquet first saw it.
    since: the Last-Modified of the copy already here. None when the list has not changed since."""
    try:
        with NET_SLOTS, open_url(KEV_URL, 60, dict(OFFICIAL_UA, **({"If-Modified-Since": since} if since else {}))) as r:
            raw, KEV_STATE["modified"] = read_body(r, 12_000_000), r.headers.get("Last-Modified") or ""
    except HTTPError as e:
        if e.code == 304:
            return None
        raise
    seen = {k["cve"]: k.get("seen") for k in (prev or [])}
    first = not seen
    cut = (datetime.now(TZ) - timedelta(days=60)).strftime("%Y-%m-%d")
    out = []
    for v in json.loads(raw).get("vulnerabilities", []):
        if (v.get("dateAdded") or "") < cut:
            continue
        added = datetime.strptime(v["dateAdded"], "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
        out.append({"cve": v["cveID"], "vendor": v.get("vendorProject", ""), "product": v.get("product", ""),
                    "name": clean(v.get("vulnerabilityName") or ""), "added": added, "due": v.get("dueDate", ""),
                    "ransomware": (v.get("knownRansomwareCampaignUse") or "").lower() == "known",
                    "action": clean(v.get("requiredAction") or "")[:200],
                    "seen": seen.get(v["cveID"]) or (added if first else time.time())})
    out.sort(key=lambda k: -k["added"])
    return out


def official_cycle():
    from piquet.reports import as_int  # imported when called: defined later
    try:
        cal_cycle()
    except Exception as e:
        log(f"calendar: {e}")
    try:
        dep_cycle()
    except Exception as e:
        log(f"deployments: {e}")
    try:
        cfr_cycle()
    except Exception as e:
        log(f"CFR tracker: {e}")
    try:
        ucdp_cycle()
    except Exception as e:
        log(f"UCDP: {e}")
    try:
        from piquet.acled import acled_cycle  # imported when called: defined later
        acled_cycle()
    except Exception as e:
        log(f"ACLED: {e}")
    try:
        isw_cycle()
    except Exception as e:
        log(f"ISW: {e}")
    try:
        adiz_cycle()
    except Exception as e:
        log(f"ADIZ: {e}")
    try:
        firms_cycle()
    except Exception as e:
        log(f"FIRMS: {e}")
    try:
        from piquet.signals import pla_cycle  # imported when called: defined later
        pla_cycle()
    except Exception as e:
        log(f"PLA activity: {e}")
    try:
        from piquet.encounters import ec_cycle  # imported when called: defined later
        ec_cycle()
    except Exception as e:
        log(f"Close encounters: {e}")
    try:
        from piquet.signals import adv_cycle  # imported when called: defined later
        adv_cycle()
    except Exception as e:
        log(f"Travel advisories: {e}")
    try:
        from piquet.signals import unsc_cycle  # imported when called: defined later
        unsc_cycle()
    except Exception as e:
        log(f"Security Council: {e}")
    try:
        from piquet.signals import hum_cycle  # imported when called: defined later
        hum_cycle()
    except Exception as e:
        log(f"Displacement and food crisis: {e}")
    try:
        from piquet.signals import actors_cycle  # imported when called: defined later
        actors_cycle()
    except Exception as e:
        log(f"Key actors: {e}")
    p = profile()
    here, radius = profile_point(p), max(100, as_int(p.get("radius_km"), 300))
    prev = official_data()
    out = {"at": time.time(), "items": [], "errors": {}, "kev": prev.get("kev") or [], "kev_at": prev.get("kev_at") or 0}
    tried = 0
    if here and (p.get("country") or "United States") == "United States":
        abbrs = states_near(here, radius, p)
        for name, fn in (("NWS alerts", nws_items), ("FAA TFRs", tfr_items), ("Power outages", power_items)):
            tried += 1
            try:
                out["items"] += fn(abbrs, here)
            except Exception as e:
                out["errors"][name] = str(e)[:160]
                log(f"official: {name}: {e}")
    # CISA KEV is read with the core crawl now (cve_pull), so it is kept here as it is.
    official_save(out)
    if tried and len(out["errors"]) == tried:
        raise RuntimeError("; ".join(f"{k}: {v}" for k, v in out["errors"].items()))
    return len(out["items"])


def official_save(out):
    with open(os.path.join(DATA, "official.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    OFFICIAL_FEEDS.clear()
    OFFICIAL_FEEDS.update(out)


def official_data():
    if not OFFICIAL_FEEDS:
        pj = os.path.join(DATA, "official.json")
        if os.path.exists(pj):
            try:
                OFFICIAL_FEEDS.update(json.load(open(pj, encoding="utf-8")))
            except ValueError:
                pass
    return OFFICIAL_FEEDS


def cip_items():
    """S2's CIP items and the official feeds together. While the NWS feed is fresh it stands in for
    the NOAA warning layers on S2's map, which carry the same warnings with less detail."""
    from piquet.notify import TRIP_ITEMS  # imported when called: defined later
    o = official_data()
    fresh = o.get("items") and time.time() - (o.get("at") or 0) < 3 * 3600 and "NWS alerts" not in (o.get("errors") or {})
    s2 = [i for i in (cip_data() or {}).get("items", []) if not (fresh and i["layer"].startswith("NOAA "))]
    out = s2 + (o.get("items") or [])
    # What the tripwires' own check found since, near home, newer than the last full pulls.
    if time.time() - TRIP_ITEMS["at"] < 3 * 3600:
        have = {i["id"] for i in out}
        out += [i for i in TRIP_ITEMS["items"] if i["id"] not in have]
    return out


def kev_snapshot(start):
    """Known exploited vulnerabilities Piquet first saw since start, newest first."""
    return [k for k in official_data().get("kev") or [] if (k.get("seen") or 0) >= start][:12] or None


# ---------------------------------------------------------------- CVEs, with the core crawl
# Every core crawl reads CISA's exploited list (only when it changed) and NVD's critical CVEs (CVSS
# 9.0 or more) published since the last read. Each becomes a report in the picture, so the news about
# it groups with it by its CVE number: exploited ones are Immediate at least, critical ones Priority.
# NVD publishes critical flaws in vendor batches (six in one router's firmware at once), so a batch
# is one report.
NVD_API = "https://services.nvd.nist.gov/rest/json/cves/2.0?"
KEV_STATE = {"modified": ""}
CVE_ID = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.I)


def nvd_score(c):
    """The highest CVSS base score NVD gives a CVE, v4 or v3."""
    m = c.get("metrics") or {}
    return max((x.get("cvssData", {}).get("baseScore") or 0 for k in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30")
                for x in m.get(k) or []), default=0)


def nvd_product(c):
    """vendor product from NVD's configurations, when it has them yet."""
    for cfg in c.get("configurations") or []:
        for n in cfg.get("nodes") or []:
            for m in n.get("cpeMatch") or []:
                parts = (m.get("criteria") or "").split(":")
                if len(parts) > 4:
                    return f"{parts[3]} {parts[4]}".replace("_", " ")
    return ""


def cve_article(ids, title, text, ts, url, source, floor, extra=None):
    return {"id": hashlib.sha1(url.encode()).hexdigest()[:16], "url": url, "source": source, "title": title[:220],
            "descr": "", "lede": text[:600], "body": text[:4000], "section": "Vulnerabilities", "published": ts,
            "fetched": time.time(), "est": 0, "tier": 1,
            "extra": dict({"kind": "cve", "cves": ids, "floor": floor}, **(extra or {}))}


def nvd_critical(since):
    """Critical CVEs NVD published since then, one report per vendor batch."""
    end = datetime.now(UTC)
    start = max(datetime.fromtimestamp(since, UTC), end - timedelta(days=3))
    f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    vulns = {}
    for sev in ("cvssV3Severity", "cvssV4Severity"):
        _, raw, _ = fetch_bytes(NVD_API + urlencode({"pubStartDate": f(start), "pubEndDate": f(end), sev: "CRITICAL",
                                                     "resultsPerPage": 200}), 4_000_000, 60)
        for v in json.loads(raw).get("vulnerabilities") or []:
            vulns[v["cve"]["id"]] = v["cve"]
        time.sleep(6)  # NVD allows 5 requests in 30 seconds without a key
    batches = defaultdict(list)
    for c in vulns.values():
        if c.get("vulnStatus") == "Rejected" or nvd_score(c) < 9:
            continue
        batches[nvd_product(c) or f"{c.get('sourceIdentifier', '')} {c['published'][:16]}"].append(c)
    out = []
    for cs in batches.values():
        cs.sort(key=lambda c: (-nvd_score(c), c["id"]))
        top = cs[0]
        desc = clean(next((d["value"] for d in top.get("descriptions") or [] if d.get("lang") == "en"), ""))
        first = SENT.split(desc)[0][:160]
        ids = [c["id"] for c in cs]
        title = (f"Critical vulnerability {ids[0]} (CVSS {nvd_score(top):g}): {first}" if len(cs) == 1 else
                 f"{len(cs)} critical vulnerabilities, {ids[0]} and {len(cs) - 1} more (CVSS up to {nvd_score(top):g}): {first}")
        text = desc + ("" if len(cs) == 1 else " Also: " + ", ".join(ids[1:12]) + ("." if len(ids) <= 12 else ", and more."))
        ts = parse_dt(top["published"] + "Z") or time.time()
        out.append(cve_article(ids, title, text, ts, f"https://nvd.nist.gov/vuln/detail/{ids[0]}", "NVD", "PRIORITY",
                               {"cvss": nvd_score(top)}))
    return out


def cve_pull():
    """CISA KEV and NVD's critical CVEs, run with each core crawl. Returns how many reports were new."""
    arts, errs = [], []
    o = official_data()
    out = dict(o) if o else {"at": time.time(), "items": [], "errors": {}, "kev": [], "kev_at": 0}
    out.setdefault("errors", {})
    try:
        kev = kev_refresh(out.get("kev") or [], out.get("kev_modified") or "")
        if kev is not None:
            out["kev"], out["kev_modified"] = kev, KEV_STATE["modified"]
        out["kev_at"] = time.time()
        out["errors"].pop("CISA KEV", None)
    except Exception as e:
        out["errors"]["CISA KEV"] = str(e)[:160]
        errs.append(f"CISA KEV: {e}")
    official_save(out)
    # CISA adds a product's flaws together (four in Plex at once): one report for each product and day.
    batches = defaultdict(list)
    for k in out.get("kev") or []:
        if time.time() - (k.get("seen") or 0) <= 7 * 86400:
            batches[(k["vendor"], k["product"], k["added"])].append(k)
    for (vendor, product, _), ks in batches.items():
        ids, k = [x["cve"] for x in ks], ks[0]
        what = f"{vendor} {product}".strip()
        title = (f"Exploited vulnerability {k['cve']}: {k['name'] or what}" if len(ks) == 1 else
                 f"{len(ks)} exploited vulnerabilities in {what}: {', '.join(ids[:4])}" + (" and more" if len(ids) > 4 else ""))
        text = (f"CISA added {', '.join(ids)} ({what}) to its known exploited vulnerabilities list"
                + (", known to be used in ransomware" if any(x.get("ransomware") for x in ks) else "")
                + f". Federal agencies must act by {k['due']}: {k['action']}")
        arts.append(cve_article(ids, title, text, max(x.get("seen") or x["added"] for x in ks),
                                f"https://nvd.nist.gov/vuln/detail/{ids[0]}#kev", "CISA KEV", "IMMEDIATE", {"due": k["due"]}))
    # The first read reaches back three days, so a critical flaw from the day before is not missed.
    since = kv_get("cve_since") or time.time() - 3 * 86400
    try:
        arts += nvd_critical(since - 3600)
        kv_set("cve_since", time.time())
    except Exception as e:
        errs.append(f"NVD: {e}")
    c = db()
    known = {r[0] for r in c.execute(f"SELECT id FROM articles WHERE id IN ({','.join('?' * len(arts))})",
                                     [a["id"] for a in arts])} if arts else set()
    with c:
        save_articles(c, arts, replace=True)
    if errs:
        record("pull", "tier1", "warn", "CVEs not all read: " + "; ".join(errs)[:300])
    new = sum(1 for a in arts if a["id"] not in known)
    log(f"cves: {new} new ({len(arts)} kept)")
    return new


def core_crawl():
    """The core crawl: the core sites, then the CVE feeds. A CVE feed failing never fails the crawl."""
    n = run_crawl(1)
    try:
        n += cve_pull()
    except Exception as e:
        record("pull", "tier1", "warn", f"CVEs not read: {e}", traceback.format_exc())
    return n


# ---------------------------------------------------------------- the CIP map
# Outlines for the map are Natural Earth's countries and states and the Census counties, fetched
# once, cut down to names and rounded points, and kept in data/geo. The page draws them itself, so
# viewing the map never calls a tile server and never tells anyone where the AO is.
NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
GEO_LAYERS = {"countries": (NE + "ne_50m_admin_0_countries.geojson", 50, ("NAME", "ADMIN", "name")),
              "states": (NE + "ne_50m_admin_1_states_provinces_lakes.geojson", 50, ("name", "NAME")),
              "counties": ("https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json", 100, ("NAME",))}
GEO_LOCK = threading.Lock()


def _rings(geom):
    if not geom:
        return []
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    if geom["type"] == "MultiPolygon":
        return [ring for poly in geom["coordinates"] for ring in poly]
    return []


def geo_layer(name):
    """One outline layer as {"scale", "features": [[name, extra, [ring as flat ints lon,lat...], ...]]},
    fetched and compacted the first time it is asked for."""
    if name not in GEO_LAYERS:
        raise ValueError("No such map layer")
    path = os.path.join(DATA, "geo", name + ".json")
    with GEO_LOCK:
        if os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()
        url, scale, keys = GEO_LAYERS[name]
        _, raw, _ = fetch_bytes(url, limit=12_000_000, timeout=90)
        src = json.loads(raw.decode("utf-8"))
        feats = []
        for ft in src.get("features", []):
            pr = ft.get("properties") or {}
            label = next((str(pr[k]) for k in keys if pr.get(k)), "")
            extra = pr.get("admin") or pr.get("STATE") or pr.get("CONTINENT") or ""
            rings = []
            for ring in _rings(ft.get("geometry")):
                flat, last = [], None
                for lon, lat, *_ in ring:
                    pt = (round(lon * scale), round(max(-85, min(85, lat)) * scale))
                    if pt != last:
                        flat += pt
                        last = pt
                if len(flat) >= 6:
                    rings.append(flat)
            if rings:
                feats.append([label, extra, rings])
        body = json.dumps({"scale": scale, "features": feats}, separators=(",", ":")).encode()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(body)
        log(f"map: {name} outlines saved, {len(feats)} shapes, {len(body) // 1000} KB")
        return body


US_STATE_RX = re.compile(r"\b(" + "|".join(re.escape(s) for s in sorted(US_STATES, key=len, reverse=True)) + r")\b")
US_CENTER = (39.5, -98.4)


GEORGIA_COUNTRY = re.compile(r"\b(?:Tbilisi|Caucasus|Abkhaz\w*|Ossetia\w*|Georgian Dream|Kobakhidze|Ivanishvili|Batumi|Kutaisi|Russia\w*|Kremlin|Moscow)\b")


def event_point(r, hay, here, t=None):
    """Where an event goes on the map: the AO when it names the reader's city, the US state it names,
    or the centre of its first country. (lat, lon), place, or None when it names no place."""
    if t and t.get("local") == "city" and here:
        return here, "your city"
    cs = r.get("countries") or []
    if cs and cs[0] == "United States":
        text = r["headline"] + " " + (hay or "")[:3000]
        m = US_STATE_RX.search(text)
        # Georgia the country shares the state's name: a story about Tbilisi, the Caucasus or Russia there is not the state's.
        while m and m.group(1) == "Georgia" and GEORGIA_COUNTRY.search(text):
            m = US_STATE_RX.search(text, m.end())
        if m:
            st = m.group(1)
            if st == "Washington" and not re.search(r"Washington (state|State)|Washington's governor|Seattle|Spokane", text):
                st = "District of Columbia"
            return US_STATES[st], st
        return US_CENTER, "United States"
    for c in cs[:2]:
        if c in COUNTRY_PTS:
            return COUNTRY_PTS[c], c
    return None


def theater_of():
    out = defaultdict(list)
    for t in (PICTURE.get("war") or {}).get("theaters", []):
        for i in t.get("ids", []):
            out[i].append(t["name"])
    return out


def map_event(r, p, hay, here, th):
    from piquet.briefs import posted_at, read_url  # imported when called: defined later
    t = tailor(r, p, hay)
    pt = event_point(r, hay, here, t)
    if not pt:
        return None
    (la, lo), place = pt
    return {"id": r["id"], "headline": r["headline"], "level": r["level"], "n": r["n_sources"], "ts": posted_at(r),
            "last": r["last_seen"], "first": r.get("first_seen"), "lat": la, "lon": lo, "place": place,
            "countries": r["countries"][:3], "regions": r.get("regions", [])[:2], "cat": r.get("primary", ""),
            "url": read_url(r), "src": r["headline_source"], "local": bool(t.get("local")), "pri": bool(t.get("pri")),
            "groups": r.get("groups", []), "theaters": th.get(r["id"], []), "wire": bool(r.get("wire"))}


# Sports news crowds the CIP map's events: left out, whether the Sports page tagged it, its
# outlet is a sports outlet, or its headline is plainly about a game. It stays on the Sports page and in the news.
SPORTS_RX = re.compile(r"\b(?:NFL|NBA|WNBA|MLB|NHL|MLS|NCAA|UEFA|FIFA|Premier League|La Liga|Serie A|Bundesliga|Ligue 1|Champions League|Europa League|"
                       r"World Cup|Super Bowl|Stanley Cup|World Series|Grand Slam|Wimbledon|Formula 1|F1|NASCAR|PGA|LPGA|UFC|WWE|Olympics?|Paralympics?|"
                       r"quarterback|touchdowns?|playoffs?|postseason|preseason|halftime|hat-trick|hat trick|striker|midfielder|goalkeeper|pitcher|"
                       r"home runs?|free agency|draft picks?|head coach|transfer window|tight end|wide receiver|point guard|slam dunk|innings?|"
                       r"(?:basketball|football|soccer|baseball|hockey|tennis|golf|cricket|rugby|boxing|volleyball|softball) (?:team|game|match|season|coach|player|star|club|league|fans?))\b")


SPORTS_URL = re.compile(r"/(?:sports?|football|soccer|nfl|nba|wnba|mlb|nhl|mls|ncaa[a-z]*|college-(?:football|basketball)|cricket|tennis|golf|rugby(?:-union|-league)?|"
                        r"f1|formula-?1|motorsports?|nascar|boxing|mma|ufc|wrestling|olympics?|athletics|cycling|horse-racing|racing|baseball|basketball|hockey|"
                        r"premier-league|champions-league|la-liga|serie-a|bundesliga|world-cup)(?:/|-|$)", re.I)
SPORTS_SCORE = re.compile(r"\b(?:beat|beats|beaten|defeat|defeats|defeated|edge|edges|rout|routs|thrash|thrashes|top|tops|down|downs|stun|stuns|win|wins|won|lose|loses|lost|draw|draws|tie|ties)\b[^.]{0,40}\b\d{1,3}\s?[-–]\s?\d{1,3}\b(?![^.]{0,12}\b(?:votes?|electoral|seats?|delegates?|margin|tally|polls?)\b)"
                          r"|\b\d{1,3}\s?[-–]\s?\d{1,3}\s+(?:win|victory|loss|defeat|draw)\b", re.I)
SPORTS_WORDS = re.compile(r"\b(?:MVP|all-stars?|rookie|Heisman|bowl game|Ryder Cup|the Masters|US Open|French Open|Australian Open|Tour de France|Grand Prix|"
                          r"Copa Am[eé]rica|Euro 20\d\d|Six Nations|IPL|Test match|ODI|T20|scored (?:a|his|her|the|twice|two|three)|goals? (?:in|for|against) |"
                          r"kick-?off|clean sheet|derby|coaches'? poll|AP poll|AP Top 25|Top 25 (?:poll|rankings?|teams?)|(?:19|20)\d\d recruiting|recruiting (?:class|rankings?|board|trail|battle|target|news)|"
                          r"(?:five|four|three)-star (?:recruit|prospect|quarterback|QB|receiver|lineman|athlete|guard|forward|commit)|commits? to [A-Z]|commitment from|decommit\w*|"
                          r"transfer portal|signing day|NIL deals?|spring game|bowl projections?|power rankings|fantasy (?:football|baseball|basketball)|betting odds|point spread|"
                          r"head coaching|coaching search|offensive coordinator|defensive coordinator|semi-?finals?|quarter-?finals?|title race|relegation|league table|"
                          r"(?:basketball|football|soccer|baseball|hockey|tennis|golf|cricket|rugby|boxing|volleyball|softball|lacrosse|swimming|athletics|gymnastics|skiing) "
                          r"(?:star|player|coach|team|club|legend|great|icon|prodigy|season|game|match|final|title|championship|tournament))\b", re.I)


# Streaks, national teams and the clubs every sports desk names ("Pochettino bows out with US victory
# ahead of Man United switch" and "Georgia Southern takes on Houston Christian on 4-game losing streak" reached a
# faith dossier).
SPORTS_TEAMS = re.compile(r"\b(?:\d{1,2}-game (?:losing |winning |win |skid|streak)\w*|USMNT|USWNT|"
                          r"men's national team|women's national team|Man(?:chester)? (?:United|City|Utd)|Arsenal FC|Chelsea FC|Tottenham Hotspur|Liverpool FC|Real Madrid|"
                          r"Barcelona FC|FC Barcelona|Bayern Munich|Juventus|Paris Saint-Germain|PSG|Inter Milan|AC Milan|Atletico Madrid|Celtic FC|"
                          r"friendly (?:against|win|loss|match)|World Cup qualif\w*|bows out with (?:a |an )?(?:\w+ )?(?:win|victory|loss|defeat))\b")


# Sports outlets and team sites: a report from one of these is sports, whatever its headline says.
SPORTS_HOSTS = ("espn.com", "espn.co.uk", "247sports.com", "on3.com", "rivals.com", "pff.com", "si.com", "cbssports.com", "bleacherreport.com",
                "foxsports.com", "nbcsports.com", "sports.yahoo.com", "sportingnews.com", "theathletic.com", "nytimes.com/athletic", "sbnation.com",
                "dawgnation.com", "actionnetwork.com", "covers.com", "vegasinsider.com", "draftkings.com", "fanduel.com", "oddsshark.com",
                "barstoolsports.com", "theringer.com", "deadspin.com", "fansided.com", "si.com/college", "maxpreps.com", "goal.com", "skysports.com",
                "talksport.com", "football365.com", "nfl.com", "nba.com", "mlb.com", "nhl.com", "mlssoccer.com", "ncaa.com", "secsports.com",
                "bigten.org", "theacc.com", "big12sports.com", "olympics.com", "fifa.com", "uefa.com", "cricbuzz.com", "espncricinfo.com",
                "tennis.com", "golfdigest.com", "pgatour.com", "ufc.com", "boxingscene.com", "motorsport.com", "autosport.com", "formula1.com",
                "saturdaydownsouth.com", "saturdaytradition.com", "footballscoop.com", "thespun.com", "awfulannouncing.com", "clutchpoints.com",
                "hoopshype.com", "pro-football-reference.com", "sports-reference.com", "sportsnaut.com", "lastwordonsports.com", "sportskeeda.com")
SPORTS_MORE = re.compile(r"\b(?:betting (?:lines?|odds|preview|picks?)|sportsbooks?|promo codes?|bonus bets?|bet \$\d+|point spread|against the spread|cover(?:s|ed)? the spread|over/under|moneyline|snap counts?|PFF(?: grades?)?|FPI|"
                         r"rout(?:s|ed)? of|beat-?down|blowout (?:win|loss)|(?:after|from|in|of) week \d{1,2}\b|week \d{1,2} (?:rankings|picks|predictions|takeaways|grades|winners|losers|recap)|"
                         r"takeaways from|player grades|depth chart|injury report|bowl (?:game|projections?|eligib\w*)|Big Ten|Big 12|Pac-12|Mountain West|Sun Belt|"
                         r"College Football Playoff|CFP (?:rankings|bracket)|game ?day|post-?game|pre-?game|press conference after|said after .{0,40}\b(?:win|loss|rout|victory|defeat)\b|"
                         r"BEST OF:|highlights:|(?:preview|prediction|picks|odds|live updates|score|highlights)\b[^.]{0,30}\bvs\.?\s|\bvs\.?\s[^.]{0,30}\b(?:preview|prediction|picks|odds|live updates|score|highlights|game)\b|"
                         r"No\. \d{1,2} (?:[A-Z][a-z]+ )+(?:beat|tops|falls|routs|edges|upsets)|upsets? No\. \d{1,2}|falls despite win|moves to No\. \d{1,2}|ranked No\. \d{1,2}|"
                         r"No\. \d{1,2} [^.]{2,40}\b(?:over|past|beats?|tops?|edges?|stuns?|downs?) No\. \d{1,2}\b|free throws?|three-pointers?|buzzer-beater|walk-off|hat-trick|touchdowns?|"
                         r"\b(?:lift|lifts|carry|carries|power|powers|propel|propels|push|pushes|help|helps)\b[^.]{0,50}\b(?:over|past)\b[^.]{0,40}\b\d{1,3}\s?[-–]\s?\d{1,3}\b)", re.I)


def is_sports(r):
    """Whether an event is sports news: a Sports tag, sports outlets or sports sections for most of its reports, or a
    headline plainly about a game (a league, a score, a sports-only word)."""
    if any(str(t).startswith("Sports:") for t in r.get("topics") or []):
        return True
    mem = (r.get("members") or [])[:8]
    srcs = [REG.by_name.get(m.get("source")) for m in mem]
    tagged = [s for s in srcs if s and any(str(t).lower().startswith("sports") for t in s.get("tags") or [])]
    if srcs and len(tagged) * 2 > len(srcs):
        return True
    urls = [m.get("url") or "" for m in mem] + [r.get("headline_url") or ""]
    urls = [u for u in urls if u]
    host = lambda u: re.sub(r"^https?://(?:www\.|m\.)?", "", u.split("?")[0].lower())
    if urls and sum(1 for u in urls if SPORTS_URL.search(u.split("?")[0]) or any(host(u).startswith(hs) or ("." + hs) in host(u).split("/")[0] for hs in SPORTS_HOSTS)) * 2 >= len(urls):
        return True
    h = r.get("headline") or ""
    return bool(SPORTS_RX.search(h) or SPORTS_SCORE.search(h) or SPORTS_WORDS.search(h) or SPORTS_MORE.search(h) or SPORTS_TEAMS.search(h))


def cip_map(p):
    """Everything the CIP map shows: CIP reports and hazards, the mapped sites, and the news events
    placed at their state or country, each flagged for whether it is near the reader."""
    cv = cip_view(p)
    here, hay, th = cv.get("here"), PICTURE.get("hay", {}), theater_of()
    radius = cv.get("radius") or 300
    evs = []
    for r in PICTURE.get("index", {}).values():
        if is_sports(r):
            continue
        t_ok = r["n_sources"] >= 2 or r["level"] != "ROUTINE" or r.get("wire")
        e = map_event(r, p, hay.get(r["id"], ""), here, th) if t_ok or (p.get("city") and p["city"] in r["headline"]) else None
        if e:
            e["km"] = round(km(here, (e["lat"], e["lon"]))) if here else None
            evs.append(e)
    evs.sort(key=lambda e: (LEVELS.index(e["level"]), -e["n"]))
    d = cip_data() or {}
    near_ids = {i["id"] for i in cv.get("near", [])}
    for i in cv["items"]:
        i["near"] = i["id"] in near_ids
    sites = [[s["lat"], s["lon"], s["layer"], s["type"], s["name"], s.get("status", "")] for s in d.get("sites", [])]
    return {"at": cv.get("at"), "source": cv.get("source"), "here": here, "radius": radius,
            "ao": {"city": p.get("city", ""), "state": p.get("state", ""), "country": p.get("country", ""),
                   "places": p.get("ao_places") or []},
            "items": [i for i in cv["items"] if i.get("lat") is not None], "events": evs[:700], "sites": sites,
            "layers": [{"title": L["title"], "kind": L.get("kind"), "recent": L.get("recent", 0)} for L in cv.get("layers", [])]}


def track_event(eid, p):
    """What an event is tied to, for drawing on the map: the places it names, CIP reports in those
    places that share its words, related events, and the other events in its theaters and groups."""
    idx, hay, th = PICTURE.get("index", {}), PICTURE.get("hay", {}), theater_of()
    r = idx.get(eid)
    if not r:
        return None
    here = profile_point(p)
    me = map_event(r, p, hay.get(eid, ""), here, th)
    places = []
    for c in r["countries"][:5]:
        if c in COUNTRY_PTS:
            places.append({"name": c, "lat": COUNTRY_PTS[c][0], "lon": COUNTRY_PTS[c][1]})
        elif c == "United States":
            la, lo = (me["lat"], me["lon"]) if me else US_CENTER
            places.append({"name": me["place"] if me else c, "lat": la, "lon": lo})
    words = set(r["terms"]) | set(tokens(r["headline"]))
    cip = []
    for it in cip_view(p)["items"]:
        if it.get("lat") is None:
            continue
        joined = any(e["id"] == eid for e in it.get("events", []))
        hit = words & set(tokens(it["title"] + " " + it["notes"]))
        if joined or it["country"] in r["countries"] and len(hit) >= 2:
            cip.append(dict(it, why="joined to this event" if joined else "same country, shares " + ", ".join(sorted(hit)[:4])))
    cip.sort(key=lambda i: -(i.get("ts") or 0))

    def linked(i, why):
        x = idx.get(i)
        e = map_event(x, p, hay.get(i, ""), here, th) if x and i != eid and not is_sports(x) else None
        return dict(e, why=why) if e else None

    rel = [linked(x["id"], "shares " + ", ".join(x.get("shared", [])[:3])) for x in r.get("related", [])[:10]]
    for t in (PICTURE.get("war") or {}).get("theaters", []):
        if eid in t.get("ids", []):
            rel += [linked(i, f"same theater: {t['name']}") for i in t["ids"][:12]]
    for g in PICTURE.get("groups", []):
        if eid in g.get("ids", []):
            rel += [linked(i, f"same group: {g['name']}") for i in g["ids"][:8]]
    seen, out = set(), []
    for e in rel:
        if e and e["id"] not in seen:
            seen.add(e["id"])
            out.append(e)
    return {"event": me, "places": places, "cip": cip[:40], "related": out[:40]}


# ================================================================ Map layers: ArcGIS layers the reader adds

# S2 Underground's ArcGIS account: its catalog is offered first under Map layers (S2 only for now).
S2_OWNER = "s2underground_2"
ML_FILE = os.path.join(DATA, "maplayers.json")
ML_DIR = os.path.join(DATA, "maplayers")
ML_MAX = 20000          # records read from one layer
ML_PT_BYTES = 450       # a point record as it comes, for the estimate
ML_SHAPE_BYTES = 6000   # a line or area
ML_COLORS = ("#e4572e", "#2e86ab", "#a23b72", "#f18f01", "#3bb273", "#7768ae", "#c73e1d", "#1b998b")
ML_LOCK = threading.Lock()


def ml_list():
    try:
        with open(ML_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def ml_save(layers):
    with open(ML_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(layers, f, indent=1)
    os.replace(ML_FILE + ".tmp", ML_FILE)


def s2_catalog():
    """S2's public map items: feature services and web maps, newest first. Read once a day."""
    hit = kv_get("s2_catalog") or {}
    if hit.get("items") and time.time() - hit.get("at", 0) < 86400:
        return hit["items"]
    out, start = [], 1
    while start > 0 and len(out) < 400:
        d = arc_json(f"https://www.arcgis.com/sharing/rest/search?q=owner:{S2_OWNER}%20AND%20(type:%22Feature%20Service%22%20OR%20type:%22Web%20Map%22)"
                     f"&sortField=modified&sortOrder=desc&num=100&start={start}&f=json")
        for r in d.get("results", []):
            if r.get("type") == "Feature Service" and "survey123_" in (r.get("url") or ""):
                continue  # S2's tip forms: what people send in, not a map
            out.append({"id": r["id"], "type": r["type"], "title": r.get("title") or "", "url": r.get("url") or "",
                        "modified": (r.get("modified") or 0) / 1000, "snippet": clean(r.get("snippet") or "")[:200]})
        start = d.get("nextStart", -1)
    kv_set("s2_catalog", {"at": time.time(), "items": out})
    return out


ARC_LAYER = re.compile(r"^(https?://[^?#]+/(?:FeatureServer|MapServer))(?:/(\d+))?/?(?:[?#].*)?$", re.I)
ARC_ITEM = re.compile(r"(?:[?&/]id=|/items/|/maps/|/datasets/|/content/)([0-9a-f]{32})(?:_(\d+))?", re.I)


def _service_layers(base, only=None, group=""):
    d = arc_json(base + "?f=json")
    out = []
    for l in d.get("layers") or []:
        if only is not None and l.get("id") != only:
            continue
        if l.get("subLayerIds"):
            continue  # a group: its members are listed themselves
        out.append({"title": l.get("name") or f"Layer {l.get('id')}", "url": f"{base}/{l['id']}", "group": group,
                    "geom": (l.get("geometryType") or "").replace("esriGeometry", "").lower()})
    return out


def ml_resolve(addr):
    """The layers an ArcGIS address holds: a layer, a service, a web map or a Hub page, or an item id."""
    addr = (addr or "").strip()
    if not addr:
        raise ValueError("Paste an ArcGIS address")
    m = ARC_LAYER.match(addr)
    if m:
        base, n = m.group(1), m.group(2)
        if n is not None:
            meta = arc_json(f"{base}/{n}?f=json")
            if meta.get("error"):
                raise ValueError(meta["error"].get("message") or "ArcGIS refused it")
            return [{"title": meta.get("name") or f"Layer {n}", "url": f"{base}/{n}", "group": "",
                     "geom": (meta.get("geometryType") or "").replace("esriGeometry", "").lower()}]
        return _service_layers(base)
    m = ARC_ITEM.search(addr) or re.fullmatch(r"([0-9a-f]{32})", addr, re.I)
    if not m:
        raise ValueError("That isn't an ArcGIS layer, service, web map or Hub address")
    item, sub = m.group(1).lower(), (m.group(2) if m.lastindex and m.lastindex >= 2 else None)
    info = arc_json(f"https://www.arcgis.com/sharing/rest/content/items/{item}?f=json")
    if info.get("error"):
        raise ValueError(info["error"].get("message") or "ArcGIS refused it")
    typ = info.get("type") or ""
    if typ == "Web Map":
        d = arc_json(f"https://www.arcgis.com/sharing/rest/content/items/{item}/data?f=json")
        out, seen = [], set()

        def walk(layers, path):
            for l in layers:
                url = l.get("url")
                if l.get("layerType") == "ArcGISFeatureLayer" and url and url not in seen:
                    seen.add(url)
                    if ARC_LAYER.match(url) and ARC_LAYER.match(url).group(2) is not None:
                        out.append({"title": l.get("title") or url.rsplit("/", 1)[-1], "url": url.rstrip("/"), "group": " / ".join(path), "geom": ""})
                    elif ARC_LAYER.match(url):
                        for x in _service_layers(ARC_LAYER.match(url).group(1), group=l.get("title") or ""):
                            if x["url"] not in seen:
                                seen.add(x["url"]); out.append(x)
                walk(l.get("layers") or [], path + [l.get("title") or ""])
        walk(d.get("operationalLayers", []), [])
        return out
    if info.get("url") and ARC_LAYER.match(info["url"]):
        base = ARC_LAYER.match(info["url"]).group(1)
        out = _service_layers(base, int(sub) if sub is not None else None, group=info.get("title") or "")
        if len(out) == 1 and info.get("title"):
            out[0]["title"], out[0]["group"] = info["title"], ""  # one layer: the item's own name reads better
        return out
    raise ValueError(f"That item is a {typ or 'kind ArcGIS'} Piquet can't draw yet")


def ml_count(url):
    try:
        return int(arc_json(f"{url}/query?where=1%3D1&returnCountOnly=true&f=json", timeout=30).get("count") or 0)
    except Exception:
        return None


def ml_estimate_mb(layers):
    """Each layer's size before it is read: its record count from ArcGIS, at a point's or a shape's size."""
    out = []
    for L in layers:
        n = ml_count(L["url"])
        per = ML_SHAPE_BYTES if L.get("geom") in ("polygon", "polyline") else ML_PT_BYTES
        out.append({"title": L.get("title") or L["url"], "count": n,
                    "mb": round(min(n if n is not None else 1000, ML_MAX) * per / 1e6 + 0.02, 2)})
    return out


def ml_add(picked):
    """Add the layers picked from a resolved address; each gets its own colour and reads once a day."""
    with ML_LOCK:
        cur = ml_list()
        have = {L["url"] for L in cur}
        added = []
        for x in picked:
            url = (x.get("url") or "").strip().rstrip("/")
            m = ARC_LAYER.match(url)
            if not m or m.group(2) is None or url in have or private_target(urlparse(url).hostname or ""):
                continue
            L = {"id": hashlib.sha1(url.encode()).hexdigest()[:10], "url": url, "title": clean(x.get("title") or "")[:80] or url.rsplit("/", 2)[-2],
                 "group": clean(x.get("group") or "")[:80], "color": ML_COLORS[len(cur) % len(ML_COLORS)], "on": True,
                 "every_h": 24, "s2": "OeCRCKr7XFYQNdyJ" in url, "added": time.time(), "at": 0, "count": 0, "error": ""}
            cur.append(L); have.add(url); added.append(L)
        ml_save(cur)
    return added


def ml_edit(lid, ch):
    with ML_LOCK:
        cur = ml_list()
        L = next((x for x in cur if x["id"] == lid), None)
        if not L:
            raise LookupError("No such layer")
        if ch.get("remove"):
            cur.remove(L)
            if L.get("src") and not any(x.get("src") == L["src"] for x in cur):
                try:
                    os.remove(os.path.join(KML_SRC, L["src"]))
                except OSError:
                    pass
            try:
                os.remove(os.path.join(ML_DIR, lid + ".json"))
            except OSError:
                pass
        else:
            if "title" in ch:
                L["title"] = clean(str(ch["title"]))[:80] or L["title"]
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(ch.get("color") or "")):
                L["color"] = ch["color"]
            if "on" in ch:
                L["on"] = bool(ch["on"])
            if "every_h" in ch:
                L["every_h"] = max(0, min(24 * 30, int(ch["every_h"] or 0)))
            if ch.get("move") in (-1, 1):  # drawing order: later in the list is drawn on top
                i = cur.index(L)
                j = max(0, min(len(cur) - 1, i + ch["move"]))
                cur[i], cur[j] = cur[j], cur[i]
        ml_save(cur)
    return L


def arc_color(c):
    """An ArcGIS symbol's [r, g, b, a] as #rrggbb, or None."""
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3]) if isinstance(c, list) and len(c) >= 3 else None


def arc_style(meta):
    """A layer's own look as its publisher drew it (S2's symbology, carried over): one colour, or a colour for each
    value of a field, and the scales it shows between. {"field", "map", "default", "minScale", "maxScale"}."""
    r = ((meta or {}).get("drawingInfo") or {}).get("renderer") or {}
    sym = lambda x: arc_color(((x or {}).get("symbol") or {}).get("color")) or arc_color(((x or {}).get("symbol") or {}).get("outline", {}).get("color"))
    out = {"field": "", "map": {}, "default": None, "minScale": float((meta or {}).get("minScale") or 0), "maxScale": float((meta or {}).get("maxScale") or 0)}
    if r.get("type") == "simple":
        out["default"] = sym(r)
    elif r.get("type") == "uniqueValue":
        out["field"] = r.get("field1") or ""
        out["map"] = {str(u.get("value")): sym(u) for u in r.get("uniqueValueInfos") or [] if sym(u)}
        out["default"] = arc_color(((r.get("defaultSymbol") or {}).get("color")))
    elif r.get("type") == "classBreaks":
        brks = r.get("classBreakInfos") or []
        out["default"] = sym(brks[len(brks) // 2]) if brks else None
    return out


def ml_pull(L):
    """Read one layer whole (page by page), at full accuracy: points to about a metre, shapes to about 50 m.
    Kept as [lat, lon, title, when, notes, shape, fields] records in data/maplayers/<id>.json."""
    meta = arc_json(L["url"] + "?f=json")
    if meta.get("error"):
        raise ValueError(meta["error"].get("message") or "ArcGIS refused it")
    fields = {f["name"]: f["type"] for f in meta.get("fields") or []}
    dfield = next((f for f in ARC_DATE if fields.get(f) == "esriFieldTypeDate"), None) or \
        next((f for f, t in fields.items() if t == "esriFieldTypeDate" and not re.search(r"edit|creat", f, re.I)), None)
    oid = meta.get("objectIdField") or next((f for f, t in fields.items() if t == "esriFieldTypeOID"), "OBJECTID")
    page = max(100, min(2000, int(meta.get("maxRecordCount") or 1000)))
    feats, off = [], 0
    while len(feats) < ML_MAX:
        q = arc_json(f"{L['url']}/query?where=1%3D1&outFields=*&returnGeometry=true&outSR=4326&geometryPrecision=5"
                     f"&maxAllowableOffset=0.0005&orderByFields={quote(oid)}&resultOffset={off}&resultRecordCount={page}&f=json", timeout=120)
        if q.get("error"):
            raise ValueError(q["error"].get("message") or "ArcGIS refused it")
        got = q.get("features") or []
        feats += got
        off += len(got)
        if not got or not (q.get("exceededTransferLimit") or len(got) >= page):
            break
    skip = {oid, "Shape__Area", "Shape__Length", "GlobalID", "CreationDate", "Creator", "EditDate", "Editor"}
    style = arc_style(meta)
    recs = []
    for f in feats[:ML_MAX]:
        a = {k: v for k, v in (f.get("attributes") or {}).items() if v not in (None, "", " ") and k not in skip}
        g = f.get("geometry")
        pt = _centroid(g)
        if not pt:
            continue
        title = next((str(a[k]) for k in ARC_TITLE if a.get(k)), "") or next((str(a[k]) for k in ARC_TYPE if a.get(k)), "") or L["title"]
        notes = " ".join(str(a[k]) for k in ARC_NOTE if a.get(k))[:600]
        ts = a.get(dfield) / 1000 if dfield and isinstance(a.get(dfield), (int, float)) else None
        flds = {k: (time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(v / 1000)) if fields.get(k) == "esriFieldTypeDate" and isinstance(v, (int, float)) else str(v)[:200])
                for k, v in list(a.items())[:14]}
        # Its colour by the publisher's own symbols (a value of the styled field), else the layer's colour.
        col = style["map"].get(str((f.get("attributes") or {}).get(style["field"]))) if style["field"] else None
        recs.append([round(pt[0], 5), round(pt[1], 5), clean(title)[:160], ts, clean(notes), _shape(g), flds, col or style["default"] or ""])
    os.makedirs(ML_DIR, exist_ok=True)
    with open(os.path.join(ML_DIR, L["id"] + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"at": time.time(), "geom": (meta.get("geometryType") or "").replace("esriGeometry", "").lower(), "style": style, "recs": recs}, fh, separators=(",", ":"))
    return len(recs)


# ---- KML and KMZ files (ATAK's overlays, S2's GhostMaps): read into the same layers, one for each top folder.
KML_MAX_MB = 60
KML_SRC = os.path.join(ML_DIR, "src")


def _kml_color(c):
    """KML's aabbggrr as #rrggbb, or None."""
    c = (c or "").strip().lstrip("#")
    return f"#{c[6:8]}{c[4:6]}{c[2:4]}".lower() if re.fullmatch(r"[0-9a-fA-F]{8}", c) else None


def kml_bytes(data):
    """A KMZ's main KML (doc.kml, or the first .kml in it), or the KML itself."""
    import zipfile
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".kml")]
            if not names:
                raise ValueError("That KMZ holds no KML")
            main = next((n for n in names if n.lower().endswith("doc.kml")), names[0])
            if z.getinfo(main).file_size > KML_MAX_MB * 4_000_000:
                raise ValueError("That KMZ's map is too large to read")
            return z.read(main)
    return data


def kml_parse(data):
    """A KML or KMZ as {"name", "folders": {top folder: [record, ...]}}, each record as the layers keep them:
    [lat, lon, name, when, description, shape, fields, colour]. Points, lines and areas (and several in one
    placemark) keep their style's colour; a description's HTML is read as text."""
    import xml.etree.ElementTree as ET
    raw = kml_bytes(data)
    if b"<!ENTITY" in raw[:4000]:
        raise ValueError("That KML declares entities; Piquet won't read it")
    root_el = ET.fromstring(raw)
    tag = lambda e: e.tag.rsplit("}", 1)[-1]
    kids = lambda e, t: [c for c in e if tag(c) == t]
    find = lambda e, t: next((c for c in e.iter() if tag(c) == t), None)
    text = lambda e, t: ((next((c for c in e if tag(c) == t), None) is not None and (next(c for c in e if tag(c) == t).text or "")) or "").strip()
    styles = {}
    for st in root_el.iter():
        if tag(st) == "Style" and st.get("id"):
            col = None
            for k in ("IconStyle", "PolyStyle", "LineStyle"):
                el = find(st, k)
                if el is not None and _kml_color(text(el, "color")):
                    col = _kml_color(text(el, "color"))
                    break
            styles["#" + st.get("id")] = col
    for sm in root_el.iter():
        if tag(sm) == "StyleMap" and sm.get("id"):
            for pair in kids(sm, "Pair"):
                if text(pair, "key") == "normal":
                    styles["#" + sm.get("id")] = styles.get(text(pair, "styleUrl"))

    def coords(el):
        out = []
        for tok in (el.text or "").split():
            parts = tok.split(",")
            try:
                out.append([round(float(parts[0]), 5), round(float(parts[1]), 5)])
            except (ValueError, IndexError):
                pass
        return out

    def geoms(pm):
        pts, shape = [], []
        for g in pm.iter():
            t = tag(g)
            if t == "Point":
                c = find(g, "coordinates")
                if c is not None and coords(c):
                    pts.append(coords(c)[0])
            elif t == "LineString":
                c = find(g, "coordinates")
                if c is not None and len(coords(c)) > 1:
                    shape.append(["line", [coords(c)]])
            elif t == "Polygon":
                rings = [coords(c) for b in g.iter() if tag(b) in ("outerBoundaryIs", "innerBoundaryIs") for c in b.iter() if tag(c) == "coordinates"]
                rings = [r for r in rings if len(r) > 2]
                if rings:
                    shape.append(["area", rings])
        return pts, shape

    out = {"name": text(find(root_el, "Document") or root_el, "name") or "", "folders": {}}

    def walk(el, path):
        for c in el:
            t = tag(c)
            if t in ("Folder", "Document"):
                walk(c, path + [text(c, "name") or "Folder"] if t == "Folder" else path)
            elif t == "Placemark":
                pts, shape = geoms(c)
                if not pts and not shape:
                    continue
                lat, lon = (pts[0][1], pts[0][0]) if pts else (
                    sum(p[1] for p in shape[0][1][0]) / len(shape[0][1][0]), sum(p[0] for p in shape[0][1][0]) / len(shape[0][1][0]))
                st = text(c, "styleUrl")
                inline = find(c, "Style")
                col = styles.get(st)
                if inline is not None:
                    for k in ("IconStyle", "PolyStyle", "LineStyle"):
                        el2 = find(inline, k)
                        if el2 is not None and _kml_color(text(el2, "color")):
                            col = _kml_color(text(el2, "color"))
                            break
                desc = clean(re.sub(r"<[^>]+>", " ", html.unescape(text(c, "description"))))[:600]
                when = text(find(c, "TimeStamp") or c, "when") if find(c, "TimeStamp") is not None else ""
                ts = None
                if when:
                    try:
                        ts = datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp()
                    except ValueError:
                        ts = None
                flds = {}
                for d in c.iter():
                    if tag(d) == "Data" and d.get("name"):
                        v = text(d, "value")
                        if v:
                            flds[d.get("name")[:40]] = v[:200]
                    elif tag(d) == "SimpleData" and d.get("name") and (d.text or "").strip():
                        flds[d.get("name")[:40]] = d.text.strip()[:200]
                    if len(flds) >= 14:
                        break
                if len(path) > 1:
                    flds["Folder"] = " / ".join(path[1:])
                top = path[0] if path else ""
                out["folders"].setdefault(top, []).append([round(lat, 5), round(lon, 5), clean(text(c, "name"))[:160] or (top or "Placemark"),
                                                           ts, desc, shape or None, flds, col or ""])
    walk(root_el, [])
    return out


def kml_source(L, cache=None):
    """A KML layer's file: kept on disk when uploaded; fetched again (once a run, for all its folders) when it came
    from an address."""
    cache = {} if cache is None else cache
    src = L.get("src")
    if src in cache:
        return cache[src]
    path = os.path.join(KML_SRC, src)
    if L.get("url", "").startswith("http"):
        data = fetch_bytes(L["url"], limit=KML_MAX_MB * 1_000_000, timeout=120)
        os.makedirs(KML_SRC, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    else:
        with open(path, "rb") as f:
            data = f.read()
    cache[src] = kml_parse(data)
    return cache[src]


def kml_pull(L, cache=None):
    d = kml_source(L, cache)
    recs = d["folders"].get(L.get("folder") or "", [])
    geom = "polygon" if any(r[5] for r in recs) else "point"
    os.makedirs(ML_DIR, exist_ok=True)
    with open(os.path.join(ML_DIR, L["id"] + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"at": time.time(), "geom": geom, "style": {}, "recs": recs[:ML_MAX]}, fh, separators=(",", ":"))
    return len(recs[:ML_MAX])


def kml_import(name, data=None, url=""):
    """Add a KML or KMZ (uploaded, or from an address) as map layers: one for each top folder that holds anything,
    named "file: folder", in the file's own colours. A file from an address is read again once a day; an uploaded
    one only when it is uploaded again."""
    url = (url or "").strip()
    if url:
        if not re.match(r"https?://", url) or private_target(urlparse(url).hostname or ""):
            raise ValueError("Give a public http or https address")
        data = fetch_bytes(url, limit=KML_MAX_MB * 1_000_000, timeout=120)
    if not data:
        raise ValueError("No file")
    if len(data) > KML_MAX_MB * 1_000_000:
        raise ValueError(f"That file is over {KML_MAX_MB} MB")
    d = kml_parse(data)
    if not any(d["folders"].values()):
        raise ValueError("Nothing in that file Piquet can draw (no points, lines or areas)")
    src = hashlib.sha1((url or "").encode() + data[:1_000_000]).hexdigest()[:12] + (".kmz" if data[:2] == b"PK" else ".kml")
    os.makedirs(KML_SRC, exist_ok=True)
    with open(os.path.join(KML_SRC, src), "wb") as f:
        f.write(data)
    base = clean(d["name"] or re.sub(r"\.km[lz]$", "", (name or url.rsplit("/", 1)[-1] or "KML"), flags=re.I))[:60]
    added = []
    with ML_LOCK:
        cur = ml_list()
        for folder, recs in d["folders"].items():
            if not recs:
                continue
            lid = hashlib.sha1((src + "|" + folder).encode()).hexdigest()[:10]
            if any(x["id"] == lid for x in cur):
                continue
            L = {"id": lid, "kind": "kml", "url": url, "src": src, "folder": folder, "title": (f"{base}: {folder}" if folder else base)[:80],
                 "group": base, "color": ML_COLORS[len(cur) % len(ML_COLORS)], "on": True, "every_h": 24 if url else 0,
                 "s2": "s2underground" in url.lower(), "added": time.time(), "at": time.time(), "count": len(recs), "error": ""}
            cur.append(L)
            added.append(L)
        ml_save(cur)
    cache = {src: d}
    for L in added:
        kml_pull(L, cache)
    return added


def ml_run(lid=None, due_only=False):
    """Read the layers: one (lid), every one due (due_only, by each layer's own hours), or all."""
    n, kcache = 0, {}
    for L in ml_list():
        if lid and L["id"] != lid:
            continue
        if due_only and (not L.get("on") or not L.get("every_h") or time.time() - (L.get("at") or 0) < L["every_h"] * 3600 - 300):
            continue
        try:
            cnt, err = (kml_pull(L, kcache) if L.get("kind") == "kml" else ml_pull(L)), ""
        except Exception as e:
            cnt, err = None, str(e)[:160]
            log(f"map layer {L['title']}: {e}")
        with ML_LOCK:
            cur = ml_list()
            for x in cur:
                if x["id"] == L["id"]:
                    x["at"] = time.time()
                    x["error"] = err
                    if cnt is not None:
                        x["count"] = cnt
            ml_save(cur)
        n += cnt or 0
    return n


def ml_cycle():
    """The scheduler's pass: each layer read when its own hours (24 by default) have gone by; none while the Map
    layers plugin is off."""
    if not plugins()["maplayers"]:
        return 0
    return ml_run(due_only=True)


def ml_data(lid):
    L = next((x for x in ml_list() if x["id"] == lid), None)
    if not L:
        raise LookupError("No such layer")
    try:
        with open(os.path.join(ML_DIR, lid + ".json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {"at": None, "recs": []}
    return {**d, "id": lid, "title": L["title"], "color": L["color"]}


# ---------------------------------------------------------------- Shift Desk
# The CIP's entries marked Seen, Acting or Done, with a note, shared by every device (kv "shift"); when each device last
# looked at the desk (kv "shift_looked"); and CISA's known exploited vulnerabilities as the desk's Cyber line.
SHIFT_STATES = {"seen": "Seen", "acting": "Acting", "done": "Done"}
SHIFT_KEEP = 14 * 86400          # a mark is kept two weeks after it was last changed
SHIFT_NOTE_MAX, SHIFT_MAX = 500, 2000


def shift_marks():
    now = time.time()
    return {k: v for k, v in ((kv_get("shift") or {}).get("marks") or {}).items() if now - (v.get("at") or 0) < SHIFT_KEEP}


def shift_view(dev):
    """The marks, when this device last looked, and the known exploited vulnerabilities of the last 14 days."""
    kev = [dict(k, ts=k.get("seen") or k.get("added")) for k in official_data().get("kev") or []
           if time.time() - (k.get("seen") or k.get("added") or 0) < 14 * 86400]
    return {"marks": shift_marks(), "looked": ((kv_get("shift_looked") or {}).get(dev or "host") or 0), "states": SHIFT_STATES,
            "kev": kev[:40], "kev_at": official_data().get("kev_at") or 0}


def shift_mark(dev, key, state, note=None, title=""):
    """Mark an entry (state "" clears its state); a note given replaces the old one. Returns the marks."""
    from piquet.access import device_label  # imported when called: defined later
    key = str(key or "").strip()[:160]
    if not key:
        raise ValueError("No entry named.")
    state = str(state or "")
    if state and state not in SHIFT_STATES:
        raise ValueError("No such state.")
    marks = shift_marks()
    old = marks.get(key) or {}
    note = old.get("note", "") if note is None else clean(str(note))[:SHIFT_NOTE_MAX]
    if not state and not note:
        marks.pop(key, None)
    else:
        marks[key] = {"state": state, "note": note, "at": time.time(), "by": device_label(dev or "host"),
                      "title": clean(str(title or old.get("title") or ""))[:200]}
    if len(marks) > SHIFT_MAX:
        marks = dict(sorted(marks.items(), key=lambda kv: -(kv[1].get("at") or 0))[:SHIFT_MAX])
    kv_set("shift", {"marks": marks})
    return marks


def shift_looked(dev):
    """This device looked at the desk now; returns when it looked before."""
    allp = kv_get("shift_looked") or {}
    before = allp.get(dev or "host") or 0
    allp[dev or "host"] = time.time()
    kv_set("shift_looked", allp)
    return before


# The handover: one page from what the desk shows (the page sends it), as a PDF to open or to send to dossiers.
HAND_ROWS, HAND_OPEN, HAND_LINES = 12, 6, 8     # one line each: what fits one Letter page at a readable size; the rest is counted
HAND_LIGHTS = {"alert": "Alert", "watch": "Watch", "clear": "Clear", "": ""}


def shift_handover_html(b, dev="host"):
    """The handover page, self-contained. b: {ao, since, lines, open, fresh, earlier, note} as the desk has them."""
    from piquet.access import device_label  # imported when called: defined later
    b = b if isinstance(b, dict) else {}
    e = lambda v, k=300: html.escape(clean(str(v or ""))[:k])
    num = lambda v: v if isinstance(v, (int, float)) and v >= 0 else 0
    lines = [x for x in (b.get("lines") or []) if isinstance(x, dict)][:HAND_LINES]
    opn = [x for x in (b.get("open") or []) if isinstance(x, dict)]
    fresh = [x for x in (b.get("fresh") or []) if isinstance(x, dict)]
    since = num(b.get("since"))
    stamp = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%d %H%M %b") if ts else ""
    try:
        with open(os.path.join(ROOT, "web", "favicon-ink.svg"), "rb") as f:
            mark = "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        mark = ""
    now = time.time()
    rows = "".join(f"<tr class='{e(x.get('light'), 10)}'><td class=lb><i></i>{e(x.get('label'), 40)}</td><td class=lt>{e(HAND_LIGHTS.get(str(x.get('light') or ''), ''), 10)}</td>"
                   f"<td class=n>{int(num(x.get('n')))}</td><td>{e(x.get('last'), 160)}</td></tr>" for x in lines)
    opens = "".join(f"<tr><td><b>{e(x.get('title'), 160)}</b></td><td class=nt>{e(x.get('note'), 300)}</td>"
                    f"<td class=by>{e(x.get('by'), 40)}{' · ' + stamp(num(x.get('at'))) if x.get('at') else ''}</td></tr>" for x in opn[:HAND_OPEN])
    news = "".join(f"<tr><td class=t>{datetime.fromtimestamp(num(x.get('ts')), TZ).strftime('%d %H%M') if x.get('ts') else ''}</td><td><b>{e(x.get('title'), 160)}</b></td><td class=w>{e(x.get('what'), 120)}</td>"
                   f"<td class=st>{e(SHIFT_STATES.get(str(x.get('state') or ''), ''), 10)}</td><td class=nt>{e(x.get('note'), 300)}</td></tr>" for x in fresh[:HAND_ROWS])
    more = len(fresh) - HAND_ROWS
    earlier = int(num(b.get("earlier")))
    note = e(b.get("note"), 600)
    return f"""<!doctype html><html><head><meta charset=utf-8><title>Shift handover</title><style>
@page {{ size: Letter; margin: .5in; }}
* {{ box-sizing: border-box; }} body {{ margin: 0; font: 10.5pt/1.35 Georgia, 'Times New Roman', serif; color: #111; }}
header {{ display: flex; gap: 12px; align-items: center; border-bottom: 2px solid #111; padding-bottom: 6px; margin-bottom: 8px; }}
header img {{ width: 34px; height: 34px; }} header h1 {{ font: 700 18pt/1 Helvetica, Arial, sans-serif; margin: 0; letter-spacing: .02em; }}
header .m {{ margin-left: auto; text-align: right; font: 9pt/1.3 Helvetica, Arial, sans-serif; color: #333; }}
h2 {{ font: 700 9.5pt/1 Helvetica, Arial, sans-serif; letter-spacing: .14em; text-transform: uppercase; margin: 9px 0 3px; border-bottom: 1px solid #999; padding-bottom: 3px; }}
h2 span {{ float: right; font-weight: 400; letter-spacing: 0; text-transform: none; color: #444; margin-left: 12px; }}
table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
td {{ padding: 2px 4px; border-bottom: 1px solid #ddd; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
td.n {{ text-align: right; width: 34px; }} td.t {{ width: 58px; font: 9pt/1.35 Helvetica, Arial, sans-serif; }}
td.lb {{ width: 120px; }} td.lt {{ width: 50px; }} td.w {{ width: 19%; color: #444; font-size: 9.5pt; }} td.st {{ width: 52px; }}
td.nt {{ width: 24%; font-style: italic; }} td.by {{ width: 120px; color: #444; font-size: 9.5pt; }}
tr i {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; background: #bbb; }}
tr.alert i {{ background: #C0392B; }} tr.watch i {{ background: #D68910; }} tr.clear i {{ background: #1E8449; }}
.note {{ border: 1px solid #999; padding: 6px 8px; white-space: pre-wrap; max-height: 6.75em; overflow: hidden; }}
.muted {{ color: #555; font-size: 9pt; }}
footer {{ margin-top: 10px; border-top: 1px solid #999; padding-top: 4px; font: 8.5pt/1.3 Helvetica, Arial, sans-serif; color: #444; }}
</style></head><body>
<header>{f'<img src="{mark}" alt="">' if mark else ''}<h1>Shift handover</h1><div class=m>{stamp(now)}<br>{e(b.get('ao'), 120) or 'AO not set'}<br>From {e(device_label(dev or 'host'), 60)}</div></header>
{f'<h2>Handover note</h2><div class=note>{note}</div>' if note else ''}
<h2>AO status</h2><table>{rows or '<tr><td>No lines.</td></tr>'}</table>
<h2>Open items{f'<span>{len(opn) - HAND_OPEN} more open</span>' if len(opn) > HAND_OPEN else ''}</h2>{f'<table>{opens}</table>' if opens else '<p class=muted>Nothing open.</p>'}
<h2>{'Since ' + stamp(since) if since else 'Last 24 hours'}{f'<span>{more} more not listed</span>' if more > 0 else ''}{f'<span>{earlier} earlier in the last 24 hours</span>' if earlier else ''}</h2>
<table>{news or '<tr><td>Nothing new.</td></tr>'}</table>
<footer>Compiled from open-source reporting (S2 Underground's CIP, NWS, FAA, ODIN, CISA). Check each report at its source before acting on it.</footer>
</body></html>"""


def shift_handover(b, dev="host", ids=None):
    """The handover as PDF bytes, or sent to the dossiers picked ({"sent", "errors"})."""
    from piquet.briefs import html_pdf, PDF_ERR  # imported when called: defined later
    from piquet.notify import dossier, deliver
    picked = [x for x in (dossier(i) for i in ids or []) if x and x.get("topic")] if ids is not None else None
    if ids is not None and not picked:
        raise ValueError("Pick a dossier.")
    pdf = html_pdf(shift_handover_html(b, dev))
    if not pdf:
        raise RuntimeError(f"No PDF: {PDF_ERR.get('why') or 'Chrome failed'}.")
    if picked is None:
        return pdf
    name = "shift-handover-" + datetime.now(TZ).strftime("%Y%m%d-%H%M") + ".pdf"
    sent, errs = [], []
    for x in picked:
        try:
            deliver(x, "request", "Shift handover", clean(str((b or {}).get("ao") or ""))[:120], None, pdf, name, force_attach=True)
            sent.append(x["name"])
        except Exception as e:
            errs.append(f"{x['name']}: {e}"[:200])
    return {"sent": sent, "errors": errs}


# What this file adds, for `from piquet.cip import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
