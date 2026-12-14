"""Strike counts: drone, missile and air strikes for each War Room theater, matched across sources so each strike is
counted once.

Sources, each kept as it came:
- S2 Underground's kinetic layers on its ArcGIS account (Iran Kinetic Events and v2, Kinetic Activity Tracker Europe,
  OCONUS and Total Database, Venezuelan Crisis Kinetic Events): every record, not just the CIP's last 30 days, read once a
  day (new or changed records only; all of it once a week, so records S2 removed go too). S2's types and names are kept
  exactly as published; the kind a record counts under (missile, drone, air...) is Piquet's, for counting only.
- The news: the theater events' battle records, their incidents (placed at a named town) and their impact places.
- ACLED's air and drone strikes and shelling, when its table is filled (kept in piquet/acled.py, never copied here).
- Official and research figures: the Ukrainian Air Force's daily launches and shoot-downs (a Kaggle dataset, with a free
  key) and tallies copied from reports the reader saved (CRS, JINSA, ISW and others).

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import base64, csv, hashlib, io, json, math, os, re, sqlite3, threading, time, zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo
from urllib.request import HTTPRedirectHandler, Request, build_opener
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.analysis import countries_in, km  # noqa: F401
from piquet.warroom import INCIDENT_DONE, SHIP_HIT, STRIKE_RX, in_box, incident_ok, incident_unreal, load_theaters, side_rxs, theater_box  # noqa: F401

_SHARED = set(globals())

# ================================================================ strikes: S2's kinetic layers in full
S2_STRIKE_EVERY = 86400          # new or changed records, once a day
S2_STRIKE_FULL = 7 * 86400       # every record, once a week (records S2 removed are dropped then)
S2_STRIKE_PAGE = 2000            # records a request
S2_STRIKE_BYTES = 700            # one record as it comes, for the estimate
S2_STRIKE_TITLE = re.compile(r"kinetic", re.I)
STRIKE_LOCK = threading.Lock()

# The kind a record counts under, read from S2's type first, then its name and notes. Piquet's own sorting, for counting:
# S2's type is always shown as S2 published it.
STRIKE_KINDS = ("drone", "missile", "air", "artillery", "sea", "strike")
STRIKE_LABELS = {"drone": "Drone strikes", "missile": "Missile strikes", "air": "Air strikes", "artillery": "Shelling and artillery",
                 "sea": "Ships hit", "strike": "Strikes, kind not given"}
STRIKE_KIND_RX = (
    ("drone", re.compile(r"drones?|UAVs?|UAS|FPV|Shaheds?|Gerans?|Gerberas?|loitering|one[- ]way attack", re.I)),
    ("missile", re.compile(r"missiles?|ballistic|cruise|rockets?|SRBMs?|MRBMs?|ICBMs?|Iskander|Kalibr|Kinzhal|Kh-\d+|Tomahawks?|ATACMS|Storm Shadow|HIMARS|MLRS|Katyushas?", re.I)),
    ("air", re.compile(r"air ?strikes?|airstrikes?|air raids?|bomb(?:s|ed|ing|ings)?|warplanes?|glide bombs?|KABs?|sorties?", re.I)),
    ("artillery", re.compile(r"artillery|shell(?:s|ed|ing)|mortars?|howitzers?", re.I)),
    ("sea", re.compile(r"(?:vessel|ship|warship|tanker|freighter|frigate|destroyer|merchant|boat|fastboat|USV)\w*\s+(?:struck|sunk|hit|attacked|damaged)|"
                       r"(?:struck|sunk|hit|attacked)\s+(?:\w+\s+){0,2}(?:vessel|ship|warship|tanker)", re.I)),
)
# An S2 type counts as a strike only when it says one (not a protest, an assault, a crash, a sighting).
S2_STRIKE_TYPE = re.compile(r"strikes?|struck|sunk|missiles?|drones?|rockets?|bomb\w*|shell\w*|artillery|air ?raids?|kinetic", re.I)
S2_NOT_STRIKE = re.compile(r"downed|crash|sighting|protest|demonstration|assault|stabbing|shooting|small arms|ramming|arson|vandal|"
                           r"trafficking|body dump|false flag|killing|kidnap|sabotage|IED|incindiary|incendiary|recon|minelaying|interdiction", re.I)


def strikes_db():
    """The strike tables, made once: S2's records, the matched strikes and salvos, the official series, report tallies."""
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS s2_strike(id TEXT PRIMARY KEY, layer TEXT, url TEXT, oid INT, ts REAL, day TEXT, type TEXT, kind TEXT,
      name TEXT, notes TEXT, lat REAL, lon REAL, country TEXT, killed INT, wounded INT, links TEXT, up REAL);
    CREATE INDEX IF NOT EXISTS ix_s2_strike_day ON s2_strike(day);
    """)
    return c


def s2_kind(typ, name="", notes=""):
    """The kind an S2 record counts under: '' for a type that is no strike. S2's type decides first; when it names no kind
    (a "USA/ISR Strike", a "Ukraine War Strike"), the name and notes may, but only where they name the weapon that struck
    ("drone strike", "Tomahawk impacts"), never what was hit (a strike on an artillery battery is no shelling); else
    'strike', kind not given."""
    t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", typ or "")
    if not S2_STRIKE_TYPE.search(t) or S2_NOT_STRIKE.search(t):
        return ""
    for k, rx in STRIKE_KIND_RX:
        if rx.search(t):
            return k
    m = S2_WEAPON.search(f"{name} {notes}")
    if m:
        return next(k for k, rx in STRIKE_KIND_RX if rx.search(m.group(0)))
    return "strike"


# The weapon that struck, as a record's name or notes say it.
S2_WEAPON = re.compile(r"\b(?:(?:FPV |kamikaze |one[- ]way )?drones?|UAVs?|Shaheds?|ballistic missiles?|cruise missiles?|missiles?|rockets?|Tomahawks?|"
                       r"ATACMS|Storm Shadow|Iskanders?|Kalibrs?)\s+(?:strikes?|attacks?|impacts?|hits?|struck|salvos?|barrages?)\b|"
                       r"\b(?:by|with|from) (?:a |an )?(?:drones?|UAVs?|ballistic missiles?|cruise missiles?|missiles?|rockets?)\b|\bTomahawks?\b", re.I)


def s2_strike_layers(force=False):
    """S2's kinetic layers: [{title, url}], one for each layer of each kinetic feature service on S2's account. Looked up
    once a week, so a layer S2 adds is read from then on."""
    from piquet.cip import arc_json, s2_catalog  # imported when called: defined later
    hit = kv_get("s2_strike_layers") or {}
    if not force and hit.get("layers") and time.time() - hit.get("at", 0) < 7 * 86400:
        return hit["layers"]
    out = []
    for it in s2_catalog():
        if it.get("type") != "Feature Service" or not S2_STRIKE_TITLE.search(it.get("title") or "") or not it.get("url"):
            continue
        base = it["url"].rstrip("/")
        try:
            d = arc_json(base + "?f=json")
        except Exception as e:
            log(f"strikes: S2 layer list {it['title']}: {e}")
            continue
        ls = [L for L in d.get("layers") or [] if L.get("geometryType") in (None, "esriGeometryPoint", "esriGeometryMultipoint")]
        for L in ls:
            out.append({"title": it["title"] + (f": {L.get('name')}" if len(ls) > 1 else ""), "url": f"{base}/{L['id']}", "item": it["id"]})
    if out:
        kv_set("s2_strike_layers", {"at": time.time(), "layers": out})
    return out or hit.get("layers") or []


def s2_strike_count(L):
    """How many records a layer holds (a few bytes to ask)."""
    from piquet.cip import arc_json  # imported when called: defined later
    return int(arc_json(f"{L['url']}/query?where=1%3D1&returnCountOnly=true&f=json").get("count") or 0)


def s2_strike_where(fields, st, full):
    """The query that asks only for what is new or changed since the last read: records past the newest object id
    held, dated within two weeks of the newest date held, or edited since the last read. All of it on a full read."""
    if full or not st.get("oid"):
        return "1=1"
    conds = [f"OBJECTID>{int(st['oid'])}"]
    dfield = next((f for f in ("Date", "DateOfEvent", "eventTime", "DateOfReport") if fields.get(f) == "esriFieldTypeDate"), None)
    if dfield and st.get("day"):
        d0 = (datetime.strptime(st["day"], "%Y-%m-%d") - timedelta(days=14)).strftime("%Y-%m-%d")
        conds.append(f"{dfield} >= DATE '{d0}'")
    if fields.get("EditDate") == "esriFieldTypeDate" and st.get("at"):
        conds.append(f"EditDate >= DATE '{datetime.fromtimestamp(st['at'] - 86400, timezone.utc).strftime('%Y-%m-%d')}'")
    return " OR ".join(conds)


def s2_strike_row(L, a, g, labels=None):
    """One S2 record as the s2_strike table keeps it (S2's type as its map labels it, name and notes exactly as published;
    the kind it counts under read from S2's own code for the type first)."""
    from piquet.cip import ARC_DATE, ARC_NOTE, ARC_TITLE, ARC_TYPE, _centroid  # imported when called: defined later
    a = {k: v for k, v in (a or {}).items() if v not in (None, "", " ")}
    pt = _centroid(g)
    tf = next((k for k in ARC_TYPE if a.get(k)), None)
    code = str(a[tf]) if tf else ""
    typ = ((labels or {}).get(tf) or {}).get(code) or code
    name = next((str(a[k]) for k in ARC_TITLE if a.get(k)), "")
    notes = " ".join(str(a[k]) for k in ARC_NOTE if a.get(k))[:600]
    dv = next((a[k] for k in ARC_DATE if isinstance(a.get(k), (int, float))), None)
    ts = dv / 1000 if dv else None
    links = [str(v).strip() for k, v in a.items() if k.lower().startswith("research") and str(v).strip().startswith("http")][:4]
    killed = sum(int(v) for k, v in a.items() if re.search(r"Killed$", k) and str(v).isdigit())
    wounded = sum(int(v) for k, v in a.items() if re.search(r"Wounded$", k) and str(v).isdigit())
    rid = hashlib.sha1(f"{L['url']}#{a.get('OBJECTID')}".encode()).hexdigest()[:12]
    day = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else ""
    kind = s2_kind(code, name, notes) if code else ""
    if code and typ != code and kind in ("", "strike"):
        kind = s2_kind(typ, name, notes) or kind
    return (rid, L["title"], L["url"], int(a.get("OBJECTID") or 0), ts, day, typ, kind, clean(name)[:200], clean(notes),
            round(pt[0], 5) if pt else None, round(pt[1], 5) if pt else None, "", killed, wounded, json.dumps(links), time.time())


def s2_labels(d):
    """{field: {code: S2's label}} from a layer's description: its feature types, its fields' coded values and its map's
    legend. A type kept as a code ("IranianBallisticMissileStrike") is shown as S2's map names it ("Iranian Strike")."""
    out = defaultdict(dict)
    for f in d.get("fields") or []:
        for cv in (f.get("domain") or {}).get("codedValues") or []:
            out[f["name"]][str(cv.get("code"))] = cv.get("name")
    if d.get("typeIdField"):
        for t_ in d.get("types") or []:
            out[d["typeIdField"]][str(t_.get("id"))] = t_.get("name")
    r = (d.get("drawingInfo") or {}).get("renderer") or {}
    if r.get("field1"):
        for v in r.get("uniqueValueInfos") or []:
            if v.get("value") not in (None, "<Null>") and v.get("label"):
                out[r["field1"]].setdefault(str(v["value"]), v["label"])
    return dict(out)


def s2_strike_read(L, full=False):
    """Read one layer: new or changed records (all of them on a full read, dropping any S2 removed). Returns how many came."""
    from piquet.cip import arc_json  # imported when called: defined later
    from piquet.encyclopedia import country_at  # imported when called: defined later
    states = kv_get("s2_strike_state") or {}
    st = states.get(L["url"]) or {}
    meta = st.get("fields") if time.time() - (st.get("fields_at") or 0) < 7 * 86400 else None
    if not meta:
        d = arc_json(L["url"] + "?f=json")
        fl = d.get("fields", [])
        meta = {f["name"]: f["type"] for f in fl}
        st.update(fields=meta, fields_at=time.time(), labels=s2_labels(d))
    where = s2_strike_where(meta, st, full)
    rows, off = [], 0
    while True:
        q = arc_json(f"{L['url']}/query?where={quote(where)}&outFields=*&returnGeometry=true&outSR=4326&geometryPrecision=5"
                     f"&orderByFields=OBJECTID%20ASC&resultOffset={off}&resultRecordCount={S2_STRIKE_PAGE}&f=json", timeout=90)
        feats = q.get("features") or []
        rows += [s2_strike_row(L, f.get("attributes"), f.get("geometry"), st.get("labels")) for f in feats]
        off += len(feats)
        if not feats or (len(feats) < S2_STRIKE_PAGE and not q.get("exceededTransferLimit")) or off >= 100_000:
            break
    # Where each lands: the country whose outline holds it (Natural Earth, as the maps draw it).
    rows = [r[:12] + (country_at(r[10], r[11]) if r[10] is not None else "",) + r[13:] for r in rows]
    with STRIKE_LOCK:
        c = strikes_db()
        with c:
            if full:
                c.execute("DELETE FROM s2_strike WHERE url=?", (L["url"],))
            c.executemany("INSERT OR REPLACE INTO s2_strike VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        oid, day = c.execute("SELECT MAX(oid), MAX(day) FROM s2_strike WHERE url=?", (L["url"],)).fetchone()
    st.update(oid=oid or 0, day=day or "", at=time.time(), full=time.time() if full else st.get("full", 0), n=len(rows), error="")
    states[L["url"]] = st
    kv_set("s2_strike_state", states)
    return len(rows)


def s2_strikes_cycle(force=False):
    """S2's kinetic layers, once a day: new or changed records, all of each layer once a week. Returns records read."""
    if not family_on("s2strikes"):
        return 0
    states = kv_get("s2_strike_state") or {}
    got = 0
    for L in s2_strike_layers():
        st = states.get(L["url"]) or {}
        if not force and time.time() - (st.get("at") or 0) < S2_STRIKE_EVERY - 900:
            continue
        try:
            got += s2_strike_read(L, full=time.time() - (st.get("full") or 0) > S2_STRIKE_FULL)
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            log(f"strikes: S2 {L['title']}: {e}")
            st = (kv_get("s2_strike_state") or {}).get(L["url"]) or {}
            st["error"] = str(e)[:160]
            states = kv_get("s2_strike_state") or {}
            states[L["url"]] = st
            kv_set("s2_strike_state", states)
    return got


def s2_strikes_estimate(ask=False):
    """[(label, MB)] of the next read: a layer never read comes whole, one read lately only its new records (a guess of a
    day's worth), one due its weekly full read whole again. ask: count each whole layer's records first (a few bytes each);
    else the layers and counts held are used, and nothing is sent."""
    states, out = kv_get("s2_strike_state") or {}, []
    layers = s2_strike_layers() if ask else (kv_get("s2_strike_layers") or {}).get("layers") or []
    if not layers:
        return [("S2's kinetic layers, every record (the first read)", 2.5)]
    for L in layers:
        st = states.get(L["url"]) or {}
        if st.get("oid") and time.time() - (st.get("full") or 0) <= S2_STRIKE_FULL:
            out.append((f"S2: {L['title']}, new or changed records", 0.02))
            continue
        n = st.get("n") or 1500
        if ask:
            try:
                n = s2_strike_count(L)
            except Exception:
                pass
        out.append((f"S2: {L['title']}, all {n:,} records", round(n * S2_STRIKE_BYTES / 1e6 + 0.01, 2)))
    return out


# ================================================================ strikes: the ledger, one record per unique strike
# Every source's reports of strikes in a theater are matched to each other: the same theater, kinds that fit (a drone
# report and a missile report are two strikes; a "strike" of no kind fits either), within a day either way (overnight
# raids cross midnight and time zones) and within 25 km (75 km where a source names only a province). Each strike is
# matched to the nearest one already made, never along a chain, and holds at most one S2 record and one ACLED row (two
# of either at one place on one day are two strikes as their compilers logged them); news reports of it can be many.
# A news report placed only at a country joins a strike whose town it names, else is taken as a report of one already
# made that day (counted no more), else is a strike of its own placed at the country.
# A night's wave ("Russia launched 120 drones and 8 missiles overnight") is a salvo: its launched and downed figures as
# each source gives them (claims, never summed into strikes); the drone and missile strikes that night link to it.
STRIKE_KM = {"town": 25, "province": 75}
STRIKE_KEEP_DAYS = 400           # the ledger reaches back this far (ACLED's rows are kept as long)
STRIKE_SALVO_MIN = {"drones": 5, "missiles": 3}   # a report of at least this many launched at once is a salvo of that kind
STRIKE_SALVO_MAX = {"drones": 1500, "missiles": 300}   # more than any one night has seen: a week's or a war's figure
STRIKE_ONE_PER = ("s2", "acled", "ucdp")
STRIKE_VIAS = ("news", "s2", "acled", "ucdp", "official")
STRIKE_VIA_LABEL = {"news": "News reports", "s2": "S2 Underground", "acled": "ACLED", "ucdp": "UCDP", "official": "Official and research figures"}
STRIKE_PREC_RANK = {"town": 0, "province": 1, "country": 2}
STRIKE_VIA_RANK = {"s2": 0, "acled": 1, "ucdp": 2, "news": 3, "official": 4}
STRIKE_FIT = {"drone": {"drone", "air"}, "missile": {"missile", "air", "artillery"}, "air": {"air", "drone", "missile"},
              "artillery": {"artillery", "missile"}, "sea": {"sea", "missile", "drone"}}
STRIKE_LEVELS = ("official", "corroborated", "single")
STRIKE_LEVEL_LABEL = {"official": "Official figure agrees", "corroborated": "Corroborated (two or more kinds of source)", "single": "One kind of source"}
# A headline that says a strike happened (not a weapon unveiled, a request for missiles, a plan or a threat).
STRIKE_DONE = re.compile(r"\b(?:strikes?|struck|attack(?:s|ed)?|raids?|barrages?|salvos?|bombard\w*|shell(?:s|ed|ing)|bomb(?:s|ed|ing)|hit|hits|"
                         r"kill(?:s|ed)|destroy(?:s|ed)|downs?|downed|shot down|intercept(?:s|ed)|launch(?:es|ed)|fired|explosions?|blasts?)\b", re.I)
STRIKE_NOT = re.compile(r"\b(?:unveil\w*|shows? off|parade|test(?:s|ed)?[- ]fire[sd]?|exercise|drills?|deliver\w*|supply|supplies|send(?:s|ing)?|"
                        r"provide[sd]?|buy(?:s|ing)?|purchase\w*|order(?:s|ed)?|factory|production|produce[sd]?|sanction\w*|price|stocks?|shares|"
                        r"dispatch|let|should|must|opinion|op-ed|editorial|column|podcast|interview)\b", re.I)
STRIKE_PERIOD = re.compile(r"\b(?:week|weeks|weekly|month|months|monthly|year|years|since|so far|in total|total|overall|to date|daily average|record)\b", re.I)
STRIKE_SALVO_HEAD = re.compile(r"\b(?:drones?|UAVs?|Shaheds?|missiles?|rockets?)\b", re.I)
STRIKE_SALVO_WORDS = re.compile(r"\b(?:overnight|night|launch(?:es|ed)?|fire[sd]|attack(?:s|ed)?|barrage|massive|combined|wave|shot down|downed|intercept(?:s|ed)?|"
                                r"blitz|onslaught|bombard\w*|pummel\w*|hammer\w*|strikes?|struck|raids?)\b", re.I)
ACLED_MISSILE = re.compile(r"\b(?:missiles?|rockets?|ballistic|cruise|Iskander|Kalibr|Kinzhal|Kh-\d+|S-300|Tochka|ATACMS|HIMARS|Grad|MLRS)\b", re.I)


def strikes_tables():
    """The ledger's tables (rebuilt for a theater on each run, so a strike that grows is updated, never counted twice)."""
    c = strikes_db()
    cols = {r[1] for r in c.execute("PRAGMA table_info(salvo)").fetchall()}
    if cols and "target" not in cols:
        c.execute("DROP TABLE salvo")                 # made before salvos kept their target: rebuilt on the next run
    c.executescript("""
    CREATE TABLE IF NOT EXISTS strike(id TEXT, theater TEXT, ts REAL, day TEXT, kinds TEXT, lat REAL, lon REAL, prec TEXT, place TEXT,
      country TEXT, level TEXT, salvo TEXT, vias TEXT, n_src INT, srcs TEXT, side TEXT, absorbed INT, PRIMARY KEY(theater, id));
    CREATE INDEX IF NOT EXISTS ix_strike_day ON strike(theater, day);
    CREATE TABLE IF NOT EXISTS salvo(id TEXT, theater TEXT, night TEXT, side TEXT, level TEXT, claims TEXT, srcs TEXT, n_strikes INT,
      lat REAL, lon REAL, place TEXT, target TEXT, prec TEXT, kinds TEXT, PRIMARY KEY(theater, id));
    CREATE TABLE IF NOT EXISTS strike_off(id TEXT PRIMARY KEY, src TEXT, theater TEXT, t0 REAL, t1 REAL, night TEXT, model TEXT, kind TEXT,
      launched INT, downed INT, data TEXT);
    CREATE TABLE IF NOT EXISTS strike_tally(id TEXT PRIMARY KEY, theater TEXT, kind TEXT, measure TEXT, value INT, d0 TEXT, d1 TEXT,
      publisher TEXT, title TEXT, url TEXT, published TEXT, says TEXT, file TEXT, at REAL);
    CREATE TABLE IF NOT EXISTS strike_tally_off(id TEXT PRIMARY KEY, by TEXT, at REAL);
    """)
    return c


def strike_fit(a, b):
    """Whether two reports' kinds can be one strike: a kind not given fits any; a drone never fits a missile."""
    if "strike" in a or "strike" in b:
        return True
    return any(j in STRIKE_FIT.get(k, {k}) for k in a for j in b)


def strike_ok(h):
    """Whether a headline reports a strike done (not planned, threatened, analysed, or a weapon shown or sent)."""
    h = h or ""
    return bool(STRIKE_DONE.search(h)) and not incident_unreal(h) and not (STRIKE_NOT.search(h) and not INCIDENT_DONE.search(h))


def strike_offset(t):
    """Hours a theater's local time is ahead of UTC, roughly: its frame's middle longitude over 15."""
    try:
        b = theater_box("w", t["id"], [t])
        return int(round((b[0] + b[2]) / 2 / 15))
    except Exception:
        return 0


def strike_day(ts, off):
    """The local day a report's time falls on."""
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(hours=off)).date()


def strike_night(ts, off):
    """The night a time belongs to, named for the morning its attacks are reported: 18:00 to 18:00 local."""
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(hours=off + 6)).date()


def strike_side(srx, text):
    """The theater's side a text names as acting ("Russian drones", "strikes by Israel"), or ''."""
    for side, rx in (srx or {}).items():
        if rx.search(text or ""):
            return side
    return ""


def strike_news_kinds(kind, h, rec=None):
    """The kinds a news report's own headline names; an incident's kind adds its own; 'strike' when none is named."""
    ks = {k for k in ("air", "missile", "drone", "artillery") if STRIKE_RX[k].search(h or "")}
    if kind in ("drone", "missile"):
        ks.add(kind)
    if kind == "naval" and (SHIP_HIT.search(h or "") or (rec or {}).get("ship")):
        ks.add("sea")
    if not ks and kind == "strike":
        ks.add("strike")
    return ks


def strike_obs_news(t, lo, off, srx):
    """The news's strikes in a theater since lo, and its salvos: (observations, salvo observations)."""
    c, tid = db(), t["id"]
    recs = {eid: json.loads(d) for eid, d in c.execute("SELECT eid, data FROM battle WHERE theater=? AND ts>=?", (tid, lo)).fetchall()}
    try:   # the impact places the war costs found (their table is made when the balance is first used)
        impacts = {eid: (la, lo_, pl) for eid, la, lo_, pl in c.execute(
            "SELECT eid, lat, lon, place FROM cost_ev WHERE theater=? AND exact=1 AND role='attack' AND ts>=? AND lat IS NOT NULL", (tid, lo)).fetchall()}
    except sqlite3.OperationalError:
        impacts = {}
    obs, salvos, seen = [], [], set()
    inc_at = {iid.split(":")[0]: (la, lo_, (pl or "")) for iid, la, lo_, pl in c.execute(
        "SELECT id, lat, lon, place FROM incidents WHERE theater=? AND ts>=?", (tid, lo)).fetchall()}
    for iid, kind, la, lo_, ts, h, url, place, src in c.execute(
            "SELECT id, kind, lat, lon, ts, headline, url, place, src FROM incidents WHERE theater=? AND ts>=? AND kind IN ('drone','missile','strike','naval')",
            (tid, lo)).fetchall():
        eid = iid.split(":")[0]
        rec = recs.get(eid)
        if not strike_ok(h):
            continue
        ks = strike_news_kinds(kind, h, rec)
        if not ks:
            continue
        seen.add(eid)
        exact = not (place or "").endswith("*")
        if eid in impacts:
            la, lo_, pl = impacts[eid]
            place, exact = pl or place, True
        obs.append({"via": "news", "ref": "news:" + eid, "ts": ts, "day": strike_day(ts, off).toordinal(), "kinds": ks,
                    "lat": la if exact else None, "lon": lo_ if exact else None, "prec": "town" if exact else "country",
                    "place": (place or "").rstrip("*"), "label": h, "url": url or ((rec or {}).get("urls") or [""])[0],
                    "side": (rec or {}).get("by") or strike_side(srx, h), "outlets": (rec or {}).get("n_sources") or 1, "text": h, "src": src or ""})
    for eid, rec in recs.items():
        h = rec.get("headline") or ""
        if eid not in seen and set(rec.get("strikes") or []) & {"air", "missile", "drone", "artillery"} and strike_ok(h) and incident_ok(h):
            ks = strike_news_kinds("", h, rec)
            if ks:
                obs.append({"via": "news", "ref": "news:" + eid, "ts": rec["ts"], "day": strike_day(rec["ts"], off).toordinal(), "kinds": ks,
                            "lat": None, "lon": None, "prec": "country", "place": "", "label": h, "url": (rec.get("urls") or [""])[0],
                            "side": rec.get("by") or strike_side(srx, h), "outlets": rec.get("n_sources") or 1, "text": h, "src": ""})
        cl = {k: int(rec.get(k) or 0) for k in ("drones", "drones_down", "missiles", "missiles_down")}
        if (cl["drones"] >= STRIKE_SALVO_MIN["drones"] or cl["missiles"] >= STRIKE_SALVO_MIN["missiles"]) and cl["drones"] <= STRIKE_SALVO_MAX["drones"] \
                and cl["missiles"] <= STRIKE_SALVO_MAX["missiles"] and STRIKE_SALVO_HEAD.search(h) and STRIKE_SALVO_WORDS.search(h) \
                and not STRIKE_PERIOD.search(h) and not STRIKE_NOT.search(h) and not incident_unreal(h):
            side = rec.get("by") or strike_side(srx, h)
            salvos.append({"via": "news", "ref": "news:" + eid, "ts": rec["ts"], "night": strike_night(rec["ts"], off).isoformat(),
                           "side": side, "claims": cl, "label": h, "url": (rec.get("urls") or [""])[0], "outlets": rec.get("n_sources") or 1,
                           **strike_salvo_target(t, h, inc_at.get(eid), side)})
    return obs, salvos


SALVO_AT = re.compile(r"\b(?:at|on|toward|towards|against|into|over|targeting|targets?)\s+(?:the\s+)?(.{2,60})", re.I)


def strike_side_country(t, side, country):
    """Whether a country is the acting side's own (Iran for "Iranian", Russia for "Russian")."""
    words = [side] + list((t.get("sides") or {}).get(side) or []) if side else []
    return any(w and (w.lower() == country.lower() or w.lower() in country.lower().split()) for w in words)


def strike_salvo_target(t, h, inc=None, side=""):
    """Where a salvo was aimed: {lat, lon, place, target (country), prec}. The town a report's incident was placed at, else a
    town its headline names, else a country it names that is not the attacker's own (the one after "at", "on" or "against"
    first), else the theater's country that is not the attacker's."""
    from piquet.encyclopedia import country_at  # imported when called: defined later
    from piquet.military import dep_point  # imported when called: defined later
    from piquet.warroom import incident_place  # imported when called: defined later
    try:
        box = theater_box("w", t["id"], [t])
    except Exception:
        box = (-180.0, -90.0, 180.0, 90.0)
    pt = None
    if inc and inc[0] is not None and not inc[2].endswith("*"):
        pt = (inc[0], inc[1], inc[2])
    else:
        try:
            got = incident_place({"headline": h, "members": [], "countries": []}, t, box)
        except Exception:
            got = None
        if got and got[3]:
            pt = got[:3]
    if pt:
        # The country holding it: its outline, else the country its name belongs to, else the theater's nearest.
        cty = country_at(pt[0], pt[1]) or next((c for (c, _), _n in countries_in(pt[2]).most_common()), "") or \
            min((c for c in t.get("countries") or [] if dep_point(c)), key=lambda c: km(pt[:2], dep_point(c)), default="")
        if not (cty and side and strike_side_country(t, side, cty)):
            return {"lat": pt[0], "lon": pt[1], "place": pt[2], "target": cty, "prec": "town"}
    # Countries the theater holds or borders first: "launches drones at Russia as US-led talks..." aims at Russia.
    mine = set(t.get("countries") or []) | set(t.get("near") or [])
    named = sorted((c for (c, _), _n in countries_in(h).most_common() if not strike_side_country(t, side, c)), key=lambda c: c not in mine)
    m = SALVO_AT.search(h or "")
    tail = re.split(r"\s(?:as|after|amid|while|during|despite|before|since|ahead of|with|and says|says)\s|[,;:(]|\s[-–—]\s", m.group(1))[0] if m else ""
    after = [c for c in named if c in {x for (x, _), _n in countries_in(tail).most_common()}] if tail else []
    pick = (after or named or [c for c in t.get("countries") or [] if not strike_side_country(t, side, c)] or [""])[0]
    p_ = dep_point(pick) if pick else None
    return {"lat": p_[0], "lon": p_[1], "place": pick, "target": pick, "prec": "country"} if p_ else {"lat": None, "lon": None, "place": "", "target": "", "prec": ""}


def strike_obs_acled(t, lo, off, srx):
    """ACLED's air and drone strikes and shelling in a theater's countries since lo (ACLED's own rows stay in its table;
    only what is needed to match them is used here)."""
    try:
        from piquet.acled import acled_events  # imported when called: defined later
        evs = acled_events(countries=t.get("countries") or [], lo=datetime.fromtimestamp(lo, timezone.utc).strftime("%Y-%m-%d"), limit=300000)
    except Exception as e:
        log(f"strikes: ACLED left out ({e})")
        return []
    out = []
    for e in evs:
        if e["cat"] not in ("air", "drone", "shelling") or e["lat"] is None:
            continue
        ks = {"air"} if e["cat"] == "air" else {"drone"} if e["cat"] == "drone" else \
            {"missile"} if ACLED_MISSILE.search(f"{e['sub']} {e['notes'] or ''}") else {"artillery"}
        d = datetime.strptime(e["day"], "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
        place = ", ".join(v for v in (e["location"], e["admin1"]) if v)
        out.append({"via": "acled", "ref": "acled:" + e["id"], "ts": d.timestamp() - off * 3600, "day": d.date().toordinal(), "kinds": ks,
                    "lat": e["lat"], "lon": e["lon"], "prec": "town" if (e["prec"] or 1) == 1 else "province", "place": place,
                    "country": e["country"], "label": f"ACLED: {e['sub'] or e['type']}, {place}", "url": "https://acleddata.com/",
                    "side": strike_side(srx, e["actor1"] or ""), "outlets": 1, "text": place})
    return out


# A UCDP event counts as a strike only when the report it came from names one: an air strike, a drone, a missile or
# rocket, shelling, a bombing. Fighting on the ground and killings are not strikes. Its date must be a single day
# (date_prec 1) and its place a town or near one (where_prec 1 or 2), or a province (3, matched within 75 km).
UCDP_STRIKE_WORDS = re.compile(r"\b(?:air ?strikes?|airstrikes?|air raids?|bomb(?:s|ed|ing|ings|ardment)?|warplanes?|drones?|UAVs?|Shaheds?|"
                               r"missiles?|rockets?|shell(?:s|ed|ing)|artillery|mortars?)\b", re.I)


def strike_side_named(t, name):
    """The theater's side an actor's name belongs to ("Government of Russia (Soviet Union)" is Russian), or ''."""
    for side, words in (t.get("sides") or {}).items():
        if any(re.search(r"\b" + re.escape(w) + r"\b", name or "") for w in [side] + list(words or []) if w):
            return side
    return ""


def strike_obs_ucdp(t, box, lo, off, srx):
    """UCDP's Candidate events in a theater since lo whose report names a strike (with a token, the months held)."""
    from piquet.military import UCDP_GW  # imported when called: defined later
    from piquet.profiles import free_key  # imported when called: defined later
    if not free_key("ucdp"):
        return []
    gws = {UCDP_GW[c] for c in t.get("countries") or [] if c in UCDP_GW}
    out, seen = [], set()
    for ver, r in ((kv_get("ucdp") or {}).get("rel") or {}).items():
        for e in r.get("events") or []:
            if e.get("gw") not in gws or e.get("lat") is None or e["id"] in seen or not e.get("date") or (e.get("dprec") or 1) > 1 \
                    or (e.get("prec") or 9) > 3 or not in_box((e["lat"], e["lon"]), box):
                continue
            words = e.get("src") or ""
            if not UCDP_STRIKE_WORDS.search(words):
                continue
            d = datetime.strptime(e["date"], "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
            if d.timestamp() < lo:
                continue
            seen.add(e["id"])
            ks = {k for k, rx in STRIKE_KIND_RX if k != "sea" and rx.search(words)} or {"strike"}
            who = " and ".join(x for x in (e.get("a"), e.get("b")) if x)
            out.append({"via": "ucdp", "ref": "ucdp:" + e["id"], "ts": d.timestamp() - off * 3600, "day": d.date().toordinal(), "kinds": ks,
                        "lat": e["lat"], "lon": e["lon"], "prec": "town" if e["prec"] in (1, 2) else "province", "place": e.get("where") or "",
                        "label": f"UCDP: {who}, {e['best']:,} killed" + (f" ({words[:120]})" if words else ""),
                        "url": f"https://ucdp.uu.se/conflict/{e['cid']}" if e.get("cid") else "https://ucdp.uu.se/",
                        "side": strike_side_named(t, e.get("a") or ""), "outlets": 1, "text": e.get("where") or "", "release": ver})
    return out


def strike_obs_s2(t, box, lo, off, srx):
    """S2's strike records in a theater since lo: inside its map's frame, or inside its reach in one of its countries. A
    record S2 keeps on two layers (Iran v1 and v2, a tracker and the total database) is one: the same day, type and place
    to about a kilometre."""
    reach = t.get("reach") if isinstance(t.get("reach"), list) and len(t["reach"]) == 4 else box
    w, s_, e, n = (min(box[0], reach[0]), min(box[1], reach[1]), max(box[2], reach[2]), max(box[3], reach[3]))
    mine = set(t.get("countries") or [])
    d0 = datetime.fromtimestamp(lo, timezone.utc).strftime("%Y-%m-%d")
    with STRIKE_LOCK:
        rows = strikes_db().execute("SELECT id, layer, ts, day, type, kind, name, notes, lat, lon, country, links, killed, wounded FROM s2_strike "
                                    "WHERE kind!='' AND day!='' AND day>=? AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? ORDER BY oid",
                                    (d0, s_, n, w, e)).fetchall()
    one = {}
    for rid, layer, ts, day, typ, kind, name, notes, la, lo_, country, links, killed, wounded in rows:
        if not (in_box((la, lo_), box) or country in mine):
            continue
        key = (day, round(la, 2), round(lo_, 2), typ.lower())
        if key in one:
            one[key]["layers"].append(layer)
            continue
        d = datetime.strptime(day, "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
        lk = json.loads(links or "[]")
        one[key] = {"via": "s2", "ref": "s2:" + rid, "ts": d.timestamp() - off * 3600, "day": d.date().toordinal(), "kinds": {kind},
                    "lat": la, "lon": lo_, "prec": "town", "place": name, "country": country, "label": f"{typ}: {name}" if name else typ,
                    "type": typ, "notes": notes, "url": lk[0] if lk else "", "links": lk, "layers": [layer],
                    "side": strike_side(srx, f"{typ} {name} {notes}"), "outlets": 1, "text": name, "killed": killed, "wounded": wounded}
    return list(one.values())


def strike_match(obs):
    """The observations matched into unique strikes: [{"anchor", "src": [...], "vias": set, "absorbed": [...]}]. Placed
    reports first, the most exact and the compilers' (ACLED) before the news; each joins the nearest strike already
    made whose first report it fits (kinds, a day either way, the distance its place allows), so matches never chain."""
    placed = sorted((o for o in obs if o["prec"] != "country" and o.get("lat") is not None),
                    key=lambda o: (STRIKE_PREC_RANK[o["prec"]], STRIKE_VIA_RANK[o["via"]], o["ts"], o["ref"]))
    loose = sorted((o for o in obs if o["prec"] == "country" or o.get("lat") is None), key=lambda o: (o["ts"], o["ref"]))
    out, byday = [], defaultdict(list)
    for o in placed:
        best = None
        for d in (o["day"] - 1, o["day"], o["day"] + 1):
            for c in byday[d]:
                a = c["anchor"]
                if not strike_fit(a["kinds"], o["kinds"]) or (o["via"] in STRIKE_ONE_PER and o["via"] in c["vias"]):
                    continue
                dist = km((a["lat"], a["lon"]), (o["lat"], o["lon"]))
                if dist > max(STRIKE_KM[a["prec"]], STRIKE_KM[o["prec"]]):
                    continue
                score = (dist, abs(d - o["day"]))
                if best is None or score < best[0]:
                    best = (score, c)
        if best:
            best[1]["src"].append(o)
            best[1]["vias"].add(o["via"])
        else:
            c = {"anchor": o, "src": [o], "vias": {o["via"]}, "absorbed": []}
            out.append(c)
            byday[o["day"]].append(c)
    for o in loose:
        near = [c for d in (o["day"] - 1, o["day"], o["day"] + 1) for c in byday[d] if strike_fit(c["anchor"]["kinds"], o["kinds"])]
        text = (o.get("text") or "").lower()
        named = [c for c in near if c["anchor"].get("place") and len(c["anchor"]["place"]) > 2
                 and re.search(r"\b" + re.escape(c["anchor"]["place"].split(",")[0].lower()) + r"\b", text)]
        if named:
            c = min(named, key=lambda c: abs(c["anchor"]["day"] - o["day"]))
            c["src"].append(o)
            c["vias"].add(o["via"])
        elif near:
            min(near, key=lambda c: (abs(c["anchor"]["day"] - o["day"]), c["anchor"]["ts"]))["absorbed"].append(o)
        else:
            c = {"anchor": o, "src": [o], "vias": {o["via"]}, "absorbed": []}
            out.append(c)
            byday[o["day"]].append(c)
    return out


def strike_level(vias):
    """official when an official or research figure agrees, corroborated with two kinds of source, else single."""
    return "official" if "official" in vias else "corroborated" if len(set(vias)) >= 2 else "single"


def strike_salvos(sobs):
    """Salvo observations grouped by night, the country aimed at and side: a report naming no side joins that night's
    salvo at the same country with a side (its largest). Each salvo's claims are kept by source: the news's lowest and
    highest figure for each count, the official series' sum for the night. Its place is the most exact any report gives
    (the town named most), and its kinds those launched at least STRIKE_SALVO_MIN of."""
    by_night = defaultdict(list)
    for o in sobs:
        by_night[(o["night"], o.get("target") or "")].append(o)
    out = []
    for (night, target), xs in sorted(by_night.items()):
        sides = sorted({o["side"] for o in xs if o["side"]})
        groups = {s_: [o for o in xs if o["side"] == s_] for s_ in sides} or {"": []}
        for o in xs:
            if not o["side"]:
                tgt = max(groups, key=lambda s_: sum(sum(v for v in x["claims"].values()) for x in groups[s_])) if sides else ""
                groups[tgt].append(o)
        for side, os_ in groups.items():
            if not os_:
                continue
            claims = {}
            for via in ("news", "official"):
                vs = [o for o in os_ if o["via"] == via]
                if not vs:
                    continue
                if via == "official":
                    claims[via] = {k: sum(o["claims"].get(k, 0) for o in vs) for k in ("drones", "drones_down", "missiles", "missiles_down")}
                else:
                    claims[via] = {k: [min(x), max(x), len(x)] for k in ("drones", "drones_down", "missiles", "missiles_down")
                                   for x in [[o["claims"].get(k, 0) for o in vs if o["claims"].get(k)]] if x}
            outlets = sum(o.get("outlets") or 1 for o in os_ if o["via"] == "news")
            level = "official" if "official" in claims else "corroborated" if outlets >= 2 else "single"
            towns = Counter((o["place"], o["lat"], o["lon"]) for o in os_ if o.get("prec") == "town" and o.get("lat") is not None)
            at = towns.most_common(1)[0][0] if towns else next(((o.get("place", ""), o.get("lat"), o.get("lon")) for o in os_ if o.get("lat") is not None), ("", None, None))
            hi = lambda k: max([o["claims"].get(k, 0) for o in os_] or [0])
            kinds = [k for k, f in (("drone", "drones"), ("missile", "missiles")) if hi(f) >= STRIKE_SALVO_MIN[f]]
            out.append({"night": night, "side": side, "claims": claims, "level": level, "src": os_, "target": target, "place": at[0],
                        "lat": at[1], "lon": at[2], "prec": "town" if towns else ("country" if at[1] is not None else ""), "kinds": kinds})
    return out


def strike_place_country(o, t):
    """The country a strike landed in: the source's own, else the outline that holds its point."""
    if o.get("country"):
        return o["country"]
    if o.get("lat") is None:
        return o.get("place") if o.get("place") in (t.get("countries") or []) else ""
    from piquet.encyclopedia import country_at  # imported when called: defined later
    return country_at(o["lat"], o["lon"], set(t.get("countries") or []) | set(t.get("near") or [])) or country_at(o["lat"], o["lon"])


def strike_src(o):
    """A source as a strike keeps it."""
    return {k: v for k, v in {"via": o["via"], "ref": o["ref"], "label": o.get("label", "")[:300], "url": o.get("url", ""),
                               "day": datetime.fromordinal(o["day"]).strftime("%Y-%m-%d"), "place": o.get("place", ""),
                               "kinds": sorted(o["kinds"]), "side": o.get("side", ""), "outlets": o.get("outlets", 1),
                               "type": o.get("type", ""), "layers": o.get("layers"), "links": o.get("links"), "src": o.get("src", ""),
                               "killed": o.get("killed"), "wounded": o.get("wounded")}.items() if v not in (None, "", [])}


def strike_rebuild_theater(t, now=None):
    """Match one theater's strikes again from everything held and replace its ledger. Returns (strikes, salvos)."""
    now = now or time.time()
    lo = now - STRIKE_KEEP_DAYS * 86400
    off, srx = strike_offset(t), side_rxs(t)
    try:
        box = theater_box("w", t["id"], [t])
    except Exception:
        box = (-180.0, -90.0, 180.0, 90.0)
    news, sal = strike_obs_news(t, lo, off, srx)
    obs = news + strike_obs_s2(t, box, lo, off, srx) + strike_obs_acled(t, lo, off, srx) + strike_obs_ucdp(t, box, lo, off, srx)
    sal += strike_obs_official(t, lo, off)
    clusters, salvos = strike_match(obs), strike_salvos(sal)
    sv_ids = {}
    for sv in salvos:
        sv["id"] = hashlib.sha1(f"{t['id']}#{sv['night']}#{sv['side']}#{sv['target']}".encode()).hexdigest()[:12]
        sv["n"] = 0
        sv_ids.setdefault(sv["night"], []).append(sv)
    rows = []
    for c in clusters:
        a = c["anchor"]
        ks = set().union(*(o["kinds"] for o in c["src"]))
        if len(ks) > 1:
            ks.discard("strike")
        side = next((o["side"] for o in sorted(c["src"], key=lambda o: STRIKE_VIA_RANK[o["via"]] * -1) if o.get("side")), "")
        night = datetime.fromordinal(a["day"]).strftime("%Y-%m-%d") if a["via"] in ("s2", "acled") else strike_night(a["ts"], off).isoformat()
        sv = None
        if ks & {"drone", "missile"}:
            cand = [x for x in sv_ids.get(night, []) if not x["side"] or not side or x["side"] == side]
            sv = cand[0] if cand else None
            if sv:
                sv["n"] += 1
        rid = hashlib.sha1(f"{t['id']}#{a['ref']}".encode()).hexdigest()[:12]
        country = strike_place_country(a, t)
        if sv and sv["target"] and country and country != sv["target"]:
            sv["n"] -= 1
            sv = next((x for x in sv_ids.get(night, []) if x["target"] == country and (not x["side"] or not side or x["side"] == side)), None)
            if sv:
                sv["n"] += 1
        rows.append((rid, t["id"], a["ts"], datetime.fromordinal(a["day"]).strftime("%Y-%m-%d"), json.dumps(sorted(ks)), a.get("lat"), a.get("lon"),
                     a["prec"], a.get("place", ""), country, strike_level(c["vias"]), sv["id"] if sv else "",
                     json.dumps(sorted(c["vias"])), len(c["src"]), json.dumps([strike_src(o) for o in c["src"]]), side, len(c["absorbed"])))
    srows = [(sv["id"], t["id"], sv["night"], sv["side"], sv["level"], json.dumps(sv["claims"]), json.dumps([strike_src(dict(o, kinds=set(), day=date_ord(o["night"]))) for o in sv["src"]]), sv["n"],
              sv["lat"], sv["lon"], sv["place"], sv["target"], sv["prec"], json.dumps(sv["kinds"])) for sv in salvos]
    with STRIKE_LOCK:
        c = strikes_tables()
        with c:
            c.execute("DELETE FROM strike WHERE theater=?", (t["id"],))
            c.execute("DELETE FROM salvo WHERE theater=?", (t["id"],))
            c.executemany("INSERT OR REPLACE INTO strike VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            c.executemany("INSERT OR REPLACE INTO salvo VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", srows)
    return len(rows), len(srows)


def date_ord(day):
    return datetime.strptime(day, "%Y-%m-%d").date().toordinal()


def strike_obs_official(t, lo, off):
    """The official series' rows for a theater as salvo observations, a night each (K4 fills the series)."""
    with STRIKE_LOCK:
        rows = strikes_tables().execute("SELECT night, src, kind, SUM(launched), SUM(downed), MIN(t0), COUNT(*) FROM strike_off WHERE theater=? AND t1>=? "
                                        "GROUP BY night, src, kind", (t["id"], lo)).fetchall()
    by = defaultdict(lambda: {"drones": 0, "drones_down": 0, "missiles": 0, "missiles_down": 0})
    meta = {}
    for night, src, kind, launched, downed, t0, n in rows:
        k = "drones" if kind == "drone" else "missiles"
        by[(night, src)][k] += launched or 0
        by[(night, src)][k + "_down"] += downed or 0
        meta[(night, src)] = t0
    # The same series read from Kaggle and saved by hand: Kaggle's copy wins for any night both hold.
    have = {night for (night, src) in by if src == "kaggle"}
    for key in [k for k in by if k[1] == "kaggle-file" and k[0] in have]:
        del by[key]
    sides = list((t.get("sides") or {}).keys())
    side = next((s_ for s_ in sides if s_.lower().startswith("russia")), "") if t["id"] == "russia-ukraine" else ""
    from piquet.military import dep_point  # imported when called: defined later
    at = dep_point("Ukraine") or (None, None)
    return [{"via": "official", "ref": f"official:{src}:{night}", "ts": meta[(night, src)], "night": night, "side": side, "claims": cl,
             "label": STRIKE_OFFICIAL.get(src, {}).get("label", src), "url": STRIKE_OFFICIAL.get(src, {}).get("url", ""), "outlets": 1,
             "target": "Ukraine", "place": "Ukraine", "lat": at[0], "lon": at[1], "prec": "country"}
            for (night, src), cl in by.items()]


STRIKE_OFFICIAL = {}             # the official series by id: {"label", "url"} (K4)


def strikes_rebuild(only=None):
    """Match every theater's strikes again (or only one). Returns {theater: (strikes, salvos)}."""
    out = {}
    for t in load_theaters():
        if only and t["id"] != only:
            continue
        try:
            out[t["id"]] = strike_rebuild_theater(t)
        except Exception as e:
            log(f"strikes: {t['id']}: {e}")
    kv_set("strikes_built", {"at": time.time(), "n": {k: v[0] for k, v in out.items()}})
    return out


# ================================================================ strikes: counts, salvos and the check between sources
STRIKE_LIST_MAX = 400


def strike_row(r):
    """A ledger row as the pages read it."""
    keys = ("id", "theater", "ts", "day", "kinds", "lat", "lon", "prec", "place", "country", "level", "salvo", "vias", "n_src", "srcs", "side", "absorbed")
    d = dict(zip(keys, r))
    for k in ("kinds", "vias", "srcs"):
        d[k] = json.loads(d[k] or "[]")
    return d


def strike_rows(tid, d0=None, d1=None):
    q, a = "SELECT * FROM strike WHERE theater=?", [tid]
    if d0:
        q += " AND day>=?"
        a.append(d0)
    if d1:
        q += " AND day<=?"
        a.append(d1)
    with STRIKE_LOCK:
        return [strike_row(r) for r in strikes_tables().execute(q + " ORDER BY day DESC, ts DESC", a).fetchall()]


def strike_tally_counts(rows):
    """Unique strikes: all reported, corroborated (or official), and by kind (a strike of two kinds counts in each)."""
    corr = lambda x: x["level"] in ("official", "corroborated")
    by = {k: {"all": 0, "corr": 0} for k in STRIKE_KINDS}
    for x in rows:
        for k in x["kinds"]:
            by.setdefault(k, {"all": 0, "corr": 0})
            by[k]["all"] += 1
            by[k]["corr"] += 1 if corr(x) else 0
    return {"all": len(rows), "corr": sum(1 for x in rows if corr(x)), "single": sum(1 for x in rows if x["level"] == "single"),
            "by_kind": {k: v for k, v in by.items() if v["all"]}}


def strike_buckets(d0, d1, bucket, south=False):
    """[(label, first day, last day)] covering d0..d1 (dates), by day, week (Monday on), month or campaign season."""
    out = []
    if bucket == "season":
        from piquet.warroom import campaign_seasons, season_label  # imported when called: defined later
        ts0 = datetime.combine(d0, datetime.min.time(), TZ).timestamp()
        ts1 = datetime.combine(d1, datetime.min.time(), TZ).timestamp()
        seen = set()
        for ts in (ts0, ts1) + tuple(range(int(ts0), int(ts1), 60 * 86400)):
            for nm, s_, e in campaign_seasons(ts, south):
                if e > ts0 and s_ <= ts1 and (s_, e) not in seen:
                    seen.add((s_, e))
                    out.append((season_label(nm, s_, e), datetime.fromtimestamp(s_, TZ).date(), datetime.fromtimestamp(e - 1, TZ).date()))
        return sorted(out, key=lambda x: x[1])
    d = d0
    if bucket == "week":
        d -= timedelta(days=d.weekday())
    if bucket == "month":
        d = d.replace(day=1)
    while d <= d1:
        if bucket == "day":
            e = d
        elif bucket == "week":
            e = d + timedelta(days=6)
        else:
            e = (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        out.append((d.strftime("%-d %b") if bucket != "month" else d.strftime("%b %Y"), d, e))
        d = e + timedelta(days=1)
    return out


def strike_held(tid):
    """What each kind of source covers for a theater: {via: [first day, last day]} of the strikes it gave, and the news's
    reach (its incidents are kept 180 days, its battle records 45)."""
    out = {}
    with STRIKE_LOCK:
        for (vias, d0, d1) in strikes_tables().execute("SELECT vias, MIN(day), MAX(day) FROM strike WHERE theater=? GROUP BY vias", (tid,)).fetchall():
            for v in json.loads(vias):
                a = out.setdefault(v, [d0, d1])
                a[0], a[1] = min(a[0], d0), max(a[1], d1)
        r = strikes_tables().execute("SELECT MIN(night), MAX(night) FROM salvo WHERE theater=? AND claims LIKE '%official%'", (tid,)).fetchone()
    if r and r[0]:
        out["official"] = [min(r[0], (out.get("official") or [r[0]])[0]), max(r[1], (out.get("official") or [r[1]])[1])]
    return out


def strike_check(rows, held):
    """Each kind of source against the others, over the days all of them cover: strikes it logged, strikes only it
    logged, and the pairs; with the gaps listed (what S2 or ACLED logged and no one else did, and the news's alone)."""
    have = [v for v in ("news", "s2", "acled", "ucdp") if v in held]
    if len(have) < 2:
        return {"vias": have, "from": "", "to": "", "rows": [], "pairs": [], "gaps": {}}
    d0 = max(held[v][0] for v in have)
    d1 = min(held[v][1] for v in have)
    xs = [x for x in rows if d0 <= x["day"] <= d1]
    out = []
    for v in have:
        mine = [x for x in xs if v in x["vias"]]
        out.append({"via": v, "label": STRIKE_VIA_LABEL[v], "logged": len(mine), "only": sum(1 for x in mine if x["vias"] == [v]),
                    "held": held[v]})
    pairs = [{"a": STRIKE_VIA_LABEL[a], "b": STRIKE_VIA_LABEL[b], "both": sum(1 for x in xs if a in x["vias"] and b in x["vias"])}
             for i, a in enumerate(have) for b in have[i + 1:]]
    gaps = {v: [strike_brief(x) for x in xs if x["vias"] == [v]][:30] for v in have}
    return {"vias": have, "from": d0, "to": d1, "rows": out, "pairs": pairs, "gaps": gaps, "n": len(xs)}


def strike_brief(x):
    """A strike for a list: when, where, kinds, level, and its sources with links."""
    return {"id": x["id"], "day": x["day"], "place": x["place"], "country": x["country"], "kinds": x["kinds"], "level": x["level"], "side": x["side"],
            "prec": x["prec"], "salvo": x["salvo"], "absorbed": x["absorbed"], "lat": x["lat"], "lon": x["lon"],
            "srcs": [{k: s_.get(k) for k in ("via", "label", "url", "day", "place", "outlets", "type", "layers", "links") if s_.get(k)} for s_ in x["srcs"]]}


def salvo_rows(tid, d0=None):
    with STRIKE_LOCK:
        rs = strikes_tables().execute("SELECT id, night, side, level, claims, srcs, n_strikes, lat, lon, place, target, prec, kinds FROM salvo WHERE theater=?"
                                      + (" AND night>=?" if d0 else "") + " ORDER BY night DESC", (tid, d0) if d0 else (tid,)).fetchall()
    return [{"id": i, "night": nt, "side": sd, "level": lv, "claims": json.loads(cl), "srcs": json.loads(sr), "n": n, "lat": la, "lon": lo_, "place": pl or "",
             "target": tg or "", "prec": pr or "", "kinds": json.loads(ks or "[]")} for i, nt, sd, lv, cl, sr, n, la, lo_, pl, tg, pr, ks in rs]


def salvo_sums(svs):
    """Launched and downed over the salvos: the official series' sum where it covers a night, and the news's lowest and
    highest sums (each night's lowest and highest claim added up). Claims, as each side gave them."""
    out = {"official": {}, "news": {}, "nights": len(svs), "nights_official": 0}
    for sv in svs:
        o = sv["claims"].get("official")
        if o:
            out["nights_official"] += 1
            for k, v in o.items():
                out["official"][k] = out["official"].get(k, 0) + v
        for k, v in (sv["claims"].get("news") or {}).items():
            a = out["news"].setdefault(k, [0, 0])
            a[0] += v[0]
            a[1] += v[1]
    return out


def strikes_view(tid, days=30, bucket=None, level=None, kind=None, limit=STRIKE_LIST_MAX):
    """A theater's Strikes page: unique strikes over the last 7 and 30 days (and the window asked for), by kind and by
    level; their count by day, week, month or season; the salvos with each source's claims; the check between sources;
    the strikes themselves with every source; and how fresh each source is."""
    t = next((x for x in load_theaters() if x["id"] == tid), None)
    if not t:
        raise LookupError("No such theater")
    days = max(1, min(STRIKE_KEEP_DAYS, int(days or 30)))
    today = strike_day(time.time(), strike_offset(t))
    d0 = (today - timedelta(days=days - 1)).isoformat()
    rows = strike_rows(tid)
    win = lambda n: [x for x in rows if x["day"] >= (today - timedelta(days=n - 1)).isoformat()]
    inwin = win(days)
    bucket = bucket if bucket in ("day", "week", "month", "season") else "day" if days <= 45 else "week" if days <= 200 else "month"
    try:
        b = theater_box("w", tid, [t])
        south = (b[1] + b[3]) / 2 < 0
    except Exception:
        south = False
    series = []
    for label, a, z in strike_buckets(today - timedelta(days=days - 1), today, bucket, south):
        xs = [x for x in inwin if a.isoformat() <= x["day"] <= z.isoformat()]
        series.append({"label": label, "from": a.isoformat(), "to": z.isoformat(), "all": len(xs),
                       "corr": sum(1 for x in xs if x["level"] in ("official", "corroborated"))})
    svs = salvo_rows(tid, d0)
    held = strike_held(tid)
    listed = [x for x in inwin if (not level or x["level"] == level) and (not kind or kind in x["kinds"])]
    built = kv_get("strikes_built") or {}
    return {"theater": tid, "name": t["name"], "today": today.isoformat(), "days": days, "bucket": bucket, "from": d0,
            "w7": strike_tally_counts(win(7)), "w30": strike_tally_counts(win(30)), "win": strike_tally_counts(inwin),
            "series": series, "salvos": svs[:120], "salvo_sums": salvo_sums(svs), "held": held, "check": strike_check(inwin, held),
            "list": [strike_brief(x) for x in listed[:limit]], "listed": len(listed), "kinds": STRIKE_LABELS, "levels": STRIKE_LEVEL_LABEL,
            "vias": STRIKE_VIA_LABEL, "built": built.get("at", 0), "s2": s2_strikes_status(), "official": strike_official_status(),
            "tallies": strike_tallies_view(tid)}


# ================================================================ strikes: official and research figures
# The Ukrainian Air Force's daily launched and shot-down figures, compiled from its statements by Petro Ivaniuk as a
# Kaggle dataset (Massive Missile Attacks on Ukraine). Kaggle's API wants a free account's key; Piquet asks for the
# dataset's description once a day and downloads the daily file only when Kaggle says it changed. Each row is one
# attack and model, with its start and end time (Kyiv time); a night's rows add up to that night's official figures.
KAGGLE_DATASET = "piterfm/massive-missile-attacks-on-ukraine"
KAGGLE_PAGE = "https://www.kaggle.com/datasets/" + KAGGLE_DATASET
KAGGLE_API = "https://www.kaggle.com/api/v1"
KAGGLE_FILE = "missile_attacks_daily.csv"
KAGGLE_EVERY = 86400
KAGGLE_MB = 1.2                  # the daily file, about (for the estimate until Kaggle has said its size)
STRIKE_OFFICIAL.update({
    "kaggle": {"label": "Ukrainian Air Force daily figures (compiled by Petro Ivaniuk, Kaggle)", "url": KAGGLE_PAGE},
    "kaggle-file": {"label": "Ukrainian Air Force daily figures (compiled by Petro Ivaniuk, Kaggle; a file saved by hand)", "url": KAGGLE_PAGE}})
OFF_DRONE = re.compile(r"drones?|UAVs?|Shahed|Geran|Gerber|Lancet|Orlan|Zala|Supercam|Merlin|Italmas|Harpy|Parodi|decoy|БпЛА|шахед", re.I)
OFF_MISSILE = re.compile(r"missiles?|ракет|\b[XKХ]h?-\d+|Iskander|Kalibr|Kinzhal|KAB|S-300|S-400|Oniks|Zircon|P-800|Tochka|KN-23|Grad|Tornado|"
                         r"ballistic|cruise|aeroballistic|Kh-\d+", re.I)
KYIV = zone("Europe/Kyiv", EuZone(2, ("EET", "EEST")))  # Windows without tzdata: the EU dates Kyiv keeps


class _KaggleNoRedirect(HTTPRedirectHandler):
    """Kaggle answers a download with a redirect to its file store: followed by hand, without the key."""
    def redirect_request(self, *a, **k):
        return None


def _kaggle_auth(v):
    key = v["key"]
    return "Bearer " + key if key.startswith("KGAT_") else "Basic " + base64.b64encode(f"{v['username']}:{key}".encode()).decode()


def _kaggle_send(url, limit=40_000_000, timeout=90):
    """One request to Kaggle's API with the reader's key, kept to its budget and the network pacing. The key is never
    put in the activity log; a redirect to Kaggle's file store is followed without it."""
    from piquet.profiles import free_key  # imported when called: defined later
    v = free_key("kaggle")
    if not v:
        raise ValueError("No Kaggle key set.")
    if BW["block"]:
        raise DataCapReached(f"Data cap reached: {BW['why']}")
    svc_budget_take(url)
    net_pace()
    req = Request(url, headers={"User-Agent": CFG["user_agent"], "Accept": "*/*", "Authorization": _kaggle_auth(v)})
    e = {"kind": "http", "method": "GET", "url": url, "during": STATE.get("busy", ""), "thread": threading.current_thread().name, "t": time.time()}
    t0 = time.time()
    try:
        with NET_SLOTS:
            try:
                r = build_opener(_KaggleNoRedirect).open(req, timeout=timeout)
            except HTTPError as x:
                loc = x.headers.get("Location") if x.code in (301, 302, 303, 307, 308) else None
                if not loc:
                    raise
                e["redirect"] = urlparse(loc).netloc
                r = build_opener().open(Request(loc, headers={"User-Agent": CFG["user_agent"]}), timeout=timeout)
            with r:
                body = read_body(r, limit)
        e.update(status=200, ok=True, bytes=len(body), ms=round((time.time() - t0) * 1000))
        meter(len(body) + 600, url=url)
        return body
    except HTTPError as x:
        e.update(status=x.code, ok=False, err=str(x.reason)[:120])
        if x.code in (429, 503):
            HOST_COOL["www.kaggle.com"] = time.time() + cool_for(x)
        raise
    finally:
        try:
            traffic_add(e)
        except Exception:
            pass


def kaggle_view():
    """Kaggle's description of the dataset: its last update, version, licence and title."""
    d = json.loads(_kaggle_send(f"{KAGGLE_API}/datasets/view/{KAGGLE_DATASET}", limit=2_000_000).decode("utf-8", "replace"))
    lic = d.get("licenseName") or ((d.get("licenses") or [{}])[0] or {}).get("name") or ""
    return {"updated": str(d.get("lastUpdated") or ""), "version": d.get("currentVersionNumber") or d.get("versionNumber") or "",
            "license": lic, "title": d.get("title") or "", "bytes": d.get("totalBytes") or 0}


def kaggle_test():
    """('working', detail) when the key reads the dataset's description; ('wrong key', ...) when Kaggle refuses it."""
    try:
        v = kaggle_view()
        return "working", f"{v['title'] or KAGGLE_DATASET}, updated {v['updated'][:10]}" + (f", licence: {v['license']}" if v["license"] else "")
    except HTTPError as e:
        if e.code in (401, 403):
            return "wrong key", f"Kaggle refused the key ({e.code})."
        return "unreachable", f"Kaggle answered {e.code}."
    except (OSError, ValueError) as e:
        return "unreachable", str(e)[:160]


def off_time(s_):
    """A time as the dataset writes it ("2026-11-22 18:00", "2026-11-22"), in Kyiv time; None if unreadable."""
    s_ = (s_ or "").strip()
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M", "%d.%m.%Y"):
        try:
            return datetime.strptime(s_[:19], f).replace(tzinfo=KYIV)
        except ValueError:
            continue
    return None


def off_kind(model):
    """drone, missile, or '' for a model the series names neither way."""
    m = model or ""
    return "drone" if OFF_DRONE.search(m) else "missile" if OFF_MISSILE.search(m) else ""


def off_num(v):
    try:
        return int(float(str(v).replace(",", "").strip() or 0))
    except ValueError:
        return 0


def kaggle_rows(raw, src="kaggle"):
    """The daily file's rows for the strike_off table, each one attack and model: its night (named for the morning after,
    18:00 to 18:00 Kyiv time), kind, launched and shot down. Columns are found by name; ValueError when the file has
    none of them."""
    text = raw.decode("utf-8-sig", "replace")
    rd = csv.DictReader(io.StringIO(text))
    cols = {(c or "").strip().lower(): c for c in rd.fieldnames or []}
    if not ({"time_start", "time_end"} & set(cols) and "launched" in cols and "model" in cols):
        raise ValueError("That file has none of the columns the daily series uses (time_start, time_end, model, launched, destroyed).")
    out, skipped = [], Counter()
    for r in rd:
        g = lambda k: (r.get(cols.get(k, ""), "") or "").strip()
        t1 = off_time(g("time_end")) or off_time(g("time_start"))
        t0 = off_time(g("time_start")) or t1
        if not t1:
            continue
        model, kind = g("model"), off_kind(g("model"))
        if not kind:
            skipped[model] += 1
            continue
        launched, downed = off_num(g("launched")), off_num(g("destroyed"))
        night = (t1 + timedelta(hours=6)).date().isoformat()
        rid = hashlib.sha1(f"{src}#{g('time_start')}#{g('time_end')}#{model}#{launched}#{downed}".encode()).hexdigest()[:16]
        out.append((rid, src, "russia-ukraine", t0.timestamp(), t1.timestamp(), night, model[:120], kind, launched, downed,
                    json.dumps({k: g(k) for k in ("target", "launch_place", "carrier", "not_reach_goal", "still_attacking", "source") if g(k)})))
    return out, dict(skipped.most_common(20))


def off_store(rows, src):
    """Replace one series' rows."""
    with STRIKE_LOCK:
        c = strikes_tables()
        with c:
            c.execute("DELETE FROM strike_off WHERE src=?", (src,))
            c.executemany("INSERT OR REPLACE INTO strike_off VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)


def kaggle_cycle(force=False):
    """With a Kaggle key: the dataset's description once a day, and its daily file when Kaggle says it changed."""
    if not family_on("kaggle"):
        return 0
    from piquet.profiles import free_key  # imported when called: defined later
    if not free_key("kaggle"):
        return 0
    cur = kv_get("kaggle") or {}
    if not force and time.time() - (cur.get("checked") or 0) < KAGGLE_EVERY - 900:
        return 0
    try:
        v = kaggle_view()
        cur.update(checked=time.time(), license=v["license"], title=v["title"], bytes=v["bytes"], error="")
        if not force and v["updated"] and v["updated"] == cur.get("updated") and cur.get("rows"):
            kv_set("kaggle", cur)
            return 0
        raw = _kaggle_send(f"{KAGGLE_API}/datasets/download/{KAGGLE_DATASET}/{KAGGLE_FILE}")
        if raw[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                name = next((n for n in z.namelist() if n.endswith(".csv")), None)
                if not name:
                    raise ValueError("Kaggle's download held no CSV file.")
                raw = z.read(name)
        rows, skipped = kaggle_rows(raw, "kaggle")
        off_store(rows, "kaggle")
        cur.update(updated=v["updated"], read=time.time(), rows=len(rows), skipped=skipped, mb=round(len(raw) / 1e6, 2))
        kv_set("kaggle", cur)
        return len(rows)
    except (PullStopped, DataCapReached):
        raise
    except Exception as e:
        cur.update(checked=time.time(), error=str(e)[:200])
        kv_set("kaggle", cur)
        log(f"strikes: Kaggle: {e}")
        return 0


def strike_official_status():
    """The official series held: its key, last read, rows, nights, licence and any error, and a line to show."""
    from piquet.profiles import free_key  # imported when called: defined later
    cur = kv_get("kaggle") or {}
    with STRIKE_LOCK:
        n, d0, d1 = strikes_tables().execute("SELECT COUNT(*), MIN(night), MAX(night) FROM strike_off").fetchone()
    line = ""
    if n:
        line = f"Ukrainian Air Force daily figures: {n:,} rows, nights {d0} to {d1}" + (f", read {datetime.fromtimestamp(cur['read'], TZ).strftime('%-d %b')}" if cur.get("read") else "") + \
            (f", licence {cur['license']}" if cur.get("license") else "")
    elif free_key("kaggle"):
        line = "Ukrainian Air Force daily figures: not read yet" + (f" ({cur['error']})" if cur.get("error") else "")
    return {"set": bool(free_key("kaggle")), "rows": n or 0, "first": d0, "last": d1, "read": cur.get("read", 0), "license": cur.get("license", ""),
            "error": cur.get("error", ""), "skipped": cur.get("skipped") or {}, "page": KAGGLE_PAGE, "line": line}


def kaggle_estimate():
    """[(label, MB)] for Kaggle's part of the next read."""
    from piquet.profiles import free_key  # imported when called: defined later
    if not free_key("kaggle"):
        return []
    cur = kv_get("kaggle") or {}
    return [("Kaggle: the dataset's description", 0.01), ("Kaggle: the Ukrainian Air Force's daily file, when it changed", cur.get("mb") or KAGGLE_MB)]


# Tallies copied from reports the reader saved (CRS, JINSA, ISW, CSIS and others): CRS refuses scripted reads, so its
# reports come in only as files saved in the reader's own browser. Each number near words for strikes, launches or
# interceptions is listed with its sentence; the reader says what each one counts, for which theater and days, and
# only the ticked ones are kept, with the report, its date and address.
STRIKE_IMPORT_MAX = 60_000_000
STRIKE_IMPORT_DIR = os.path.join(DATA, "strikes", "import")
TALLY_MEASURES = {"strikes": "Strikes", "launched": "Launched", "downed": "Shot down or intercepted"}
TALLY_KINDS = {"drone": "Drones", "missile": "Missiles", "air": "Air strikes", "strike": "Strikes of any kind"}
TALLY_WORDS = re.compile(r"\b(?:drones?|UAVs?|Shaheds?|missiles?|rockets?|projectiles?|strikes?|attacks?|air ?strikes?|sorties?|launch\w*|"
                         r"intercept\w*|shot down|downed|salvos?|barrages?)\b", re.I)
TALLY_NUM = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*(?:thousand|million)|\d{1,7})(?![\d])", re.I)


def tally_num(s_):
    m = re.match(r"([\d.]+)\s*(thousand|million)", s_, re.I)
    if m:
        return round(float(m.group(1)) * (1000 if m.group(2).lower() == "thousand" else 1_000_000))
    return int(s_.replace(",", ""))


def tally_candidates(pages, limit=120):
    """Each number on the pages in a sentence with words for strikes, launches or interceptions: its value, page, the
    kind and measure its nearest words point to, and its sentence. Years, percentages and money are left out."""
    out, seen = [], set()
    for pi, text in enumerate(pages):
        for m in TALLY_NUM.finditer(text):
            s_ = m.group(1)
            v = tally_num(s_)
            if v < 2 or v > 5_000_000 or (re.fullmatch(r"(?:19|20)\d\d", s_)):
                continue
            after, before = text[m.end():m.end() + 12], text[max(0, m.start() - 3):m.start()]
            if re.match(r"\s*(?:%|percent|per cent|km|miles|kg|tons?|dollars|billion|USD)", after, re.I) or re.search(r"[$€£]\s*$", before):
                continue
            lo = max(0, m.start() - 160)
            brk = [b.end() for b in re.finditer(r"[.!?;]\s", text[lo:m.start()])]
            lo += brk[-1] if brk else 0
            hi = re.search(r"[.!?;](\s|$)", text[m.end():m.end() + 160])
            sent = text[lo:m.end() + (hi.start() if hi else 160)]
            if not TALLY_WORDS.search(sent) or (pi, v, sent[:60]) in seen:
                continue
            seen.add((pi, v, sent[:60]))
            # The words right after the figure (up to the next figure) say what it counts; else the words before it.
            nxt = re.split(r"\d", text[m.end():m.end() + 80], maxsplit=1)[0]
            pre = text[lo:m.start()][-60:]
            near = nxt + " " + sent
            kind = "drone" if re.search(r"drones?|UAVs?|Shaheds?", near, re.I) else "missile" if re.search(r"missiles?|rockets?|ballistic|cruise", near, re.I) \
                else "air" if re.search(r"air ?strikes?|sorties?|bomb", near, re.I) else "strike"
            measure = next((m_ for txt in (nxt, pre) for m_, rx in (("downed", r"intercept|shot down|downed|destroyed"), ("launched", r"launch|fired"))
                            if re.search(rx, txt, re.I)), "strikes")
            out.append({"value": v, "text": s_, "page": pi + 1, "kind": kind, "measure": measure, "says": re.sub(r"\s+", " ", sent).strip()[:400]})
    return out[:limit]


def strike_import(raw, name):
    """Keep a saved report (or the daily series' CSV) under data/strikes/import/. The series' CSV goes straight into the
    official figures; any other file has its tallies listed for the reader to sort (strike_imported)."""
    from piquet.balance import forces_import_text, forces_pages  # imported when called: defined later
    if not raw:
        raise ValueError("That file is empty")
    if len(raw) > STRIKE_IMPORT_MAX:
        raise ValueError(f"That file is over {STRIKE_IMPORT_MAX // 1_000_000} MB")
    base = re.sub(r"[^\w.-]+", "-", os.path.basename(name or "saved"))[-80:].strip("-.") or "saved"
    os.makedirs(STRIKE_IMPORT_DIR, exist_ok=True)
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    head = raw[:4000].decode("utf-8-sig", "replace").lower()
    if base.lower().endswith(".csv") or ("time_start" in head and "launched" in head):
        rows, skipped = kaggle_rows(raw, "kaggle-file")
        off_store(rows, "kaggle-file")
        path = os.path.join(STRIKE_IMPORT_DIR, f"{day}-{base}")
        with open(path, "wb") as fh:
            fh.write(raw)
        strikes_rebuild("russia-ukraine")
        rec = {"at": time.time(), "name": name, "file": path, "kind": "series", "rows": len(rows), "skipped": skipped, "candidates": []}
        kv_set("strike_import", rec)
        return rec
    kind, pages = forces_import_text(raw, base)
    ext = ".pdf" if kind == "pdf" else os.path.splitext(base)[1] or (".html" if kind == "html" else ".txt")
    path = os.path.join(STRIKE_IMPORT_DIR, f"{day}-{os.path.splitext(base)[0]}{ext}")
    with open(path, "wb") as fh:
        fh.write(raw)
    if kind == "pdf":
        pages = forces_pages(path)
    rec = {"at": time.time(), "name": name, "file": path, "kind": kind, "pages": len(pages), "candidates": tally_candidates(pages)}
    kv_set("strike_import", rec)
    return rec


def strike_import_confirm(meta, picks):
    """Keep the tallies the reader ticked from the imported report, with the report's publisher, title, address, date
    and the days it covers."""
    rec = kv_get("strike_import") or {}
    if not rec.get("candidates"):
        raise ValueError("Import a saved report first")
    tid = str(meta.get("theater") or "")
    if tid not in {t["id"] for t in load_theaters()}:
        raise ValueError("Pick the theater these figures are for")
    pub, title, url = (str(meta.get(k) or "").strip() for k in ("publisher", "title", "url"))
    if not pub or not title:
        raise ValueError("Name the report's publisher and title")
    if url and not re.match(r"https?://", url):
        raise ValueError("The report's address should start with http:// or https://")
    d0, d1 = str(meta.get("d0") or "")[:10], str(meta.get("d1") or "")[:10]
    if not (re.fullmatch(r"\d{4}-\d\d-\d\d", d0) and re.fullmatch(r"\d{4}-\d\d-\d\d", d1)) or d0 > d1:
        raise ValueError("Give the first and last day the figures cover")
    rows = []
    for p_ in picks:
        try:
            c = rec["candidates"][int(p_.get("i"))]
        except (TypeError, ValueError, IndexError):
            continue
        kind = p_.get("kind") if p_.get("kind") in TALLY_KINDS else c["kind"]
        measure = p_.get("measure") if p_.get("measure") in TALLY_MEASURES else c["measure"]
        rid = hashlib.sha1(f"{tid}#{pub}#{title}#{c['value']}#{kind}#{measure}#{d0}#{d1}".encode()).hexdigest()[:16]
        rows.append((rid, tid, kind, measure, c["value"], d0, d1, pub[:200], title[:300], url[:500], str(meta.get("published") or "")[:10],
                     c["says"][:400], os.path.relpath(rec["file"], DATA), time.time()))
    if not rows:
        raise ValueError("Tick at least one figure")
    with STRIKE_LOCK:
        c = strikes_tables()
        with c:
            c.executemany("INSERT OR REPLACE INTO strike_tally VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            c.executemany("DELETE FROM strike_tally_off WHERE id=?", [(r[0],) for r in rows])   # ticked again: back in
    return {"n": len(rows)}


def strike_tally_delete(rid, by="you"):
    """Take a kept tally back (import rollback): it leaves the tables and counts, and the row stays as evidence
    with who took it back and when. Importing the same figure again brings it back."""
    with STRIKE_LOCK:
        c = strikes_tables()
        if not c.execute("SELECT 1 FROM strike_tally WHERE id=?", (str(rid),)).fetchone():
            raise ValueError("No such tally")
        with c:
            c.execute("INSERT OR REPLACE INTO strike_tally_off VALUES(?,?,?)", (str(rid), str(by or "you")[:80], time.time()))
    return {"ok": True}


def strike_tallies_view(tid=None):
    """Report tallies, each beside what Piquet holds for the same theater, kind and days: unique strikes (all reported),
    or launched and downed from the salvos (the official series where it covers a night, else the news's highest claim).
    Noted where Piquet's sources do not reach back to the first day."""
    q, a = "SELECT id, theater, kind, measure, value, d0, d1, publisher, title, url, published, says, file FROM strike_tally " \
           "WHERE id NOT IN (SELECT id FROM strike_tally_off)", []
    if tid:
        q += " AND theater=?"
        a.append(tid)
    with STRIKE_LOCK:
        rs = strikes_tables().execute(q + " ORDER BY d1 DESC", a).fetchall()
    out = []
    for rid, th, kind, measure, value, d0, d1, pub, title, url, published, says, f in rs:
        held = strike_held(th)
        first = min((v[0] for v in held.values()), default="")
        ours = None
        if measure == "strikes":
            ours = sum(1 for x in strike_rows(th, d0, d1) if kind == "strike" or kind in x["kinds"])
        elif kind in ("drone", "missile"):
            k = ("drones" if kind == "drone" else "missiles") + ("_down" if measure == "downed" else "")
            ours = 0
            for sv in salvo_rows(th, d0):
                if sv["night"] > d1:
                    continue
                o, nw = sv["claims"].get("official"), sv["claims"].get("news") or {}
                ours += (o or {}).get(k, 0) if o else (nw.get(k) or [0, 0])[1]
        out.append({"id": rid, "theater": th, "kind": kind, "measure": measure, "label": f"{TALLY_KINDS.get(kind, kind)}: {TALLY_MEASURES.get(measure, measure).lower()}",
                    "value": value, "d0": d0, "d1": d1, "publisher": pub, "title": title, "url": url, "published": published, "says": says, "file": f,
                    "ours": ours, "ours_note": f"Piquet holds from {first}" if first and first > d0 else ""})
    return out


def strike_import_state():
    """The Tests page's strike report import: the last file read, the theaters, kinds and measures to sort into, the tallies kept."""
    return {"imported": kv_get("strike_import"), "theaters": [{"id": t["id"], "name": t["name"]} for t in load_theaters()],
            "kinds": TALLY_KINDS, "measures": TALLY_MEASURES, "tallies": strike_tallies_view(), "official": strike_official_status()}


# ================================================================ strikes: on Counts, on the maps, and the ledger's own check
STRIKE_LEVEL_COLORS = {"official": "#1B5E20", "corroborated": "#C0392B", "single": "#E67E22"}
STRIKE_MAP_DAYS = 180
STRIKE_MAP_MAX = 2000
S2_HUB = "https://nexus-s2underground.hub.arcgis.com/"


def strike_cites(t, xs, svs=()):
    """The sources behind a set of strikes (and salvos), as the Counts page numbers them: the ledger first, then each kind
    of source that gave any of them."""
    from piquet.balance import cnt_cite  # imported when called: defined later
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    vias = Counter(v for x in xs for v in x["vias"])
    out = [cnt_cite("Piquet", f"Strike ledger, {t['name']}: each strike counted once across its sources", f"#theater={t['id']}", "count",
                    f"{len(xs):,} unique strikes", "the theater's Strikes card", today)]
    if vias["news"]:
        out.append(cnt_cite("News reports", f"The theater's events and the places they name ({vias['news']:,} of these strikes)", f"#theater={t['id']}",
                            "also", f"{vias['news']:,} strikes", "Strikes card, each strike's sources", today, kind="press"))
    if vias["s2"]:
        out.append(cnt_cite("S2 Underground", "Kinetic layers on S2's ArcGIS account (Iran Kinetic Events, Kinetic Activity Trackers, Venezuelan Crisis)",
                            S2_HUB, "also", f"{vias['s2']:,} strikes", "", today, kind="analysts"))
    if vias["ucdp"]:
        out.append(cnt_cite("UCDP", "Uppsala Conflict Data Program, Candidate Events (monthly releases)", "https://ucdp.uu.se/apidocs/", "also",
                            f"{vias['ucdp']:,} strikes", "", today, kind="academic"))
    if vias["acled"]:
        from piquet.acled import acled_cite  # imported when called: defined later
        out.append(cnt_cite("ACLED", acled_cite(), "https://acleddata.com/", "also", f"{vias['acled']:,} strikes", "", today, kind="academic"))
    if any(sv["claims"].get("official") for sv in svs):
        out.append(cnt_cite("Ukrainian Air Force", STRIKE_OFFICIAL["kaggle"]["label"], KAGGLE_PAGE, "also", "launched and shot down, by night", "", today, kind="official"))
    return out


def strike_counts_country(country):
    """A country's Strikes rows on Counts: for each theater it is in, the unique strikes that landed in it over the last 30
    days (corroborated beside all reported, by kind), and the drones and missiles launched at that theater's other side as
    claimed. Current figures only."""
    from piquet.balance import cnt_number, cnt_text  # imported when called: defined later
    rows = []
    for t in load_theaters():
        if country not in (t.get("countries") or []):
            continue
        today = strike_day(time.time(), strike_offset(t))
        d0 = (today - timedelta(days=29)).isoformat()
        xs = [x for x in strike_rows(t["id"], d0) if x["country"] == country]
        svs = [sv for sv in salvo_rows(t["id"], d0) if sv["side"] and not strike_side({sv["side"]: re.compile(r"\b" + re.escape(country) + r"\b", re.I)}, " ".join(
            (t.get("sides") or {}).get(sv["side"]) or [sv["side"]]))]
        if not xs and not svs:
            continue
        cites = cnt_number(strike_cites(t, xs, svs))
        c = strike_tally_counts(xs)
        types = [{"label": STRIKE_LABELS.get(k, k), "text": f"{v['corr']:,} corroborated of {v['all']:,}", "notes": [], "cites": cites}
                 for k, v in c["by_kind"].items()]
        span = f"{d0} to {today.isoformat()}"
        if xs:
            rows.append({"key": f"strikes_{t['id']}", "group": "Strikes", "label": f"Unique strikes in {country}, last 30 days ({t['name']})", "value": c["all"],
                         "q": "", "text": f"{c['corr']:,} corroborated of {cnt_text(c['all'])}", "year": today.isoformat()[:4], "types": types,
                         "cites": cites, "n_main": 1, "as_of": today.isoformat(),
                         "how": f"Each strike counted once across the news, S2, ACLED, UCDP and official figures, {span}: the same kind, a day either way and "
                                f"25 km (75 km for a province). Corroborated: two or more kinds of source, or an official figure."})
        ss = salvo_sums(svs)
        for k, lab in (("drones", "Drones launched"), ("missiles", "Missiles launched")):
            o, nw = ss["official"].get(k), (ss["news"].get(k) or [0, 0])
            v = o if o is not None and ss["nights_official"] else nw[1]
            if not v:
                continue
            down = ss["official"].get(k + "_down") if o is not None else (ss["news"].get(k + "_down") or [0, 0])[1]
            rows.append({"key": f"salvo_{k}_{t['id']}", "group": "Strikes", "label": f"{lab} at {country}, last 30 days, as claimed", "value": v, "q": "",
                         "text": cnt_text(v) + (f" ({down:,} shot down)" if down else ""), "year": today.isoformat()[:4], "types": [], "cites": cites,
                         "n_main": 1, "as_of": today.isoformat(),
                         "how": (f"The Ukrainian Air Force's figures on {ss['nights_official']} of {ss['nights']} nights" if o is not None and ss["nights_official"]
                                 else f"The highest figure news reports gave each night, added over {ss['nights']} nights") + f", {span}. Claims, as that side gave them."})
    return rows


def strikes_layer(tids, box, proj):
    """The Unique strikes layer of a map, over the last 180 days: each ledger strike inside the box as its kind's symbol
    (drone, missile, air or shelling, ship hit, kind not given), filled in its kind's colour, ringed white and haloed
    when corroborated or official; and each salvo as a larger symbol of its kind at the place it was aimed at (the town a
    report names, else the country), circled, with the number launched (the official figure where held, else the news's
    highest). A combined wave is two salvos side by side, its drones and its missiles. A strike or salvo two theaters
    share is drawn once. ("", [], "") when none is held."""
    from piquet.military import sym_attrs  # imported when called: defined later
    from piquet.warroom import INC_SYM, INCIDENT_COLORS, map_layer, map_swatch  # imported when called: defined later
    d0 = (datetime.now(TZ) - timedelta(days=STRIKE_MAP_DAYS)).strftime("%Y-%m-%d")
    seen, xs, svs = set(), [], []
    for tid in tids:
        for x in strike_rows(tid, d0):
            if x["lat"] is None or not in_box((x["lat"], x["lon"]), box):
                continue
            key = (x["day"], round(x["lat"], 2), round(x["lon"], 2), tuple(x["kinds"]))
            if key not in seen:
                seen.add(key)
                xs.append(dict(x, tid=tid))
        for sv in salvo_rows(tid, d0):
            if sv["lat"] is None or not in_box((sv["lat"], sv["lon"]), box):
                continue
            key = ("salvo", sv["night"], sv["side"], sv["target"])
            if key not in seen:
                seen.add(key)
                svs.append(dict(sv, tid=tid))
    if not xs and not svs:
        return "", [], ""
    xs = xs[:STRIKE_MAP_MAX]
    marks, nk = [], Counter()
    order = {"single": 0, "corroborated": 1, "official": 2}
    for x in sorted(xs, key=lambda x: order.get(x["level"], 0)):
        px, py = proj(x["lat"], x["lon"])
        k = strike_map_kind(x["kinds"])
        nk[k] += 1
        first = x["srcs"][0] if x["srcs"] else {}
        sc, sl = STRIKE_SYM[k]
        j = mark_data(k=STRIKE_SYM[k][1] + (", kind not given" if k == "strike" else ""), h=first.get("label", "")[:280], d=x["day"],
                      p=", ".join(v for v in (x["place"], x["country"]) if v), n=STRIKE_LEVEL_LABEL.get(x["level"], x["level"]),
                      x="Sources: " + ", ".join(sorted({STRIKE_VIA_LABEL[s_["via"]] for s_ in x["srcs"]})), s="Piquet's strike ledger", u=first.get("url", ""), th=x["tid"])
        strong = x["level"] != "single"
        halo = 'filter="drop-shadow(0 0 1.2px #000)" ' if strong else ""
        marks.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{3.6 if strong else 3.0}" fill="{STRIKE_COLORS[k]}" fill-opacity=".85" '
                     f'stroke="{"#fff" if strong else "#111"}" stroke-width="{1.4 if strong else .9}" paint-order="stroke" '
                     f'{halo}data-mk="strikes-{k}" data-d="{x["day"]}" data-lv="{x["level"]}"{j}{sym_attrs(sc, sl)}/>')
    ns = Counter()
    for sv in svs:
        px, py = proj(sv["lat"], sv["lon"])
        ks = [k for k in ("drone", "missile") if k in sv["kinds"]]
        for i, k in enumerate(ks):
            n_ = salvo_launched(sv, k)
            ns[k] += 1
            ox = (i - (len(ks) - 1) / 2) * 16
            src = ", ".join(sorted({STRIKE_VIA_LABEL[s_["via"]] for s_ in sv["srcs"]}))
            down = salvo_launched(sv, k, down=True)
            j = mark_data(k=f"{'Drone' if k == 'drone' else 'Missile'} salvo", h=next((s_.get("label", "") for s_ in sv["srcs"] if s_.get("via") == "news"), "")[:280]
                          or next((s_.get("label", "") for s_ in sv["srcs"]), ""), d=f"Night to {sv['night']}",
                          p=sv["place"] + (" (country only)" if sv["prec"] == "country" else ""), n=f"{n_:,} launched" + (f", {down:,} shot down" if down else "") + ", as claimed",
                          x=f"By {sv['side']}" if sv["side"] else "", s=src, u=next((s_.get("url", "") for s_ in sv["srcs"] if s_.get("url")), ""), th=sv["tid"])
            sc, sl = SALVO_SYM[k]
            col = SALVO_COLORS[k]
            marks.append(f'<g class="sksalvo" data-mk="salvo-{k}" data-d="{sv["night"]}"><circle cx="{px + ox:.1f}" cy="{py:.1f}" r="9" fill="none" stroke="{col}" '
                         f'stroke-width="2.2" stroke-dasharray="{"3 2" if sv["prec"] == "country" else "none"}"/>'
                         f'<circle cx="{px + ox:.1f}" cy="{py:.1f}" r="5.2" fill="{col}" stroke="#111" stroke-width="1"{j}{sym_attrs(sc, sl)}/>'
                         f'<text x="{px + ox:.1f}" y="{py + 19:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#111" stroke="#fff" stroke-width="2.6" '
                         f'paint-order="stroke">{n_:,}</text></g>')
    legend = [map_swatch(SALVO_COLORS[k], f"{'Drone' if k == 'drone' else 'Missile'} salvos, at their target", n=ns[k], shape="ring", key="salvo-" + k)
              for k in ("drone", "missile") if ns[k]]
    legend += [map_swatch(STRIKE_COLORS[k], STRIKE_LABELS[k], n=nk[k], key="strikes-" + k) for k in STRIKE_KINDS if nk[k]]
    return map_layer("strikes", marks), legend, f"Unique strikes {d0} to now: {len(xs):,}, salvos {len(svs):,}"


def strike_map_kind(kinds):
    """The one kind a strike is drawn as: a drone before a missile before an air strike, shelling, a ship, none given."""
    return next((k for k in ("drone", "missile", "air", "artillery", "sea") if k in kinds), "strike")


def salvo_launched(sv, k, down=False):
    """A salvo's launched (or shot down) count of one kind: the official figure where held, else the news's highest."""
    f = ("drones" if k == "drone" else "missiles") + ("_down" if down else "")
    o = sv["claims"].get("official")
    if o and o.get(f.replace("_down", "")):
        return o.get(f, 0)
    return ((sv["claims"].get("news") or {}).get(f) or [0, 0])[1]


# Each kind's symbol (MIL-STD-2525C, who did it not read, so unknown) and colour, as the incidents use; a salvo's symbol
# is its kind's, drawn larger and circled with its count.
STRIKE_SYM = {"drone": ("SUAPMFQ---", "Drone strike"), "missile": ("SUAPWM----", "Missile strike"), "air": ("EUIPBC----", "Air strike"),
              "artillery": ("EUIPBC----", "Shelling"), "sea": ("SUSP------", "Ship hit"), "strike": ("EUIPBC----", "Strike")}
STRIKE_COLORS = {"drone": "#D35400", "missile": "#C0392B", "air": "#7B241C", "artillery": "#6E2C00", "sea": "#1B2F6B", "strike": "#5D6D7E"}
SALVO_SYM = {"drone": ("SUAPMFQ---", "Drone salvo"), "missile": ("SUAPWM----", "Missile salvo")}
SALVO_COLORS = {"drone": "#E67E22", "missile": "#922B21"}


def strike_audit(only=None):
    """The ledger's own check, from the Tests page: each theater matched again in memory and compared with what is kept;
    any S2 record or ACLED row that went to two strikes (it never should); and pairs of kept strikes that sit within a day
    and the distance their places allow, with kinds that fit, as possible double counts, with why they stayed apart."""
    out = []
    for t in load_theaters():
        if only and t["id"] != only:
            continue
        rows = strike_rows(t["id"])
        if not rows:
            continue
        used = Counter(s_["ref"] for x in rows for s_ in x["srcs"] if s_["via"] in STRIKE_ONE_PER)
        twice = [r for r, k in used.items() if k > 1]
        byday = defaultdict(list)
        for x in rows:
            if x["lat"] is not None:
                byday[x["day"]].append(x)
        near = []
        days = sorted(byday)
        for d in days:
            dd = datetime.strptime(d, "%Y-%m-%d").date()
            cand = byday[d] + byday.get((dd + timedelta(days=1)).isoformat(), [])
            for i, a in enumerate(byday[d]):
                for b in cand[i + 1:] if cand is byday[d] else [y for y in cand if y is not a]:
                    if b["id"] <= a["id"] and b["day"] == a["day"]:
                        continue
                    if not strike_fit(set(a["kinds"]), set(b["kinds"])):
                        continue
                    dist = km((a["lat"], a["lon"]), (b["lat"], b["lon"]))
                    if dist > max(STRIKE_KM.get(a["prec"], 25), STRIKE_KM.get(b["prec"], 25)):
                        continue
                    va, vb = set(a["vias"]), set(b["vias"])
                    why = "each holds its own " + " and ".join(sorted(STRIKE_VIA_LABEL[v] for v in (va & vb) & set(STRIKE_ONE_PER))) + " record" \
                        if (va & vb) & set(STRIKE_ONE_PER) else "matched to different first reports"
                    near.append({"a": strike_brief(a), "b": strike_brief(b), "km": round(dist, 1), "why": why})
        # Pairs no rule keeps apart come first: those are the ones to look at.
        near.sort(key=lambda p: not p["why"].startswith("matched"))
        sus = sum(1 for p in near if p["why"].startswith("matched"))
        out.append({"theater": t["id"], "name": t["name"], "kept": len(rows), "twice": twice, "near": near[:40], "n_near": len(near), "n_suspect": sus})
    return {"at": time.time(), "theaters": out, "twice": sum(len(x["twice"]) for x in out), "near": sum(x["n_near"] for x in out),
            "suspect": sum(x["n_suspect"] for x in out)}


def strikes_cycle(force=False):
    """The strikes task: S2's kinetic layers and, with a Kaggle key, the Ukrainian Air Force's daily figures when a day has
    gone by, then every theater's strikes matched again (nothing downloaded for that). Returns records read."""
    got = s2_strikes_cycle(force)
    got += kaggle_cycle(force)
    strikes_rebuild()
    return got


def strikes_mb():
    """MB the next strikes read takes, for the estimates."""
    return round(sum(mb for _, mb in s2_strikes_estimate() + kaggle_estimate()) * FRAMING, 2)


def s2_strikes_status():
    """Each layer's last read, records held, and any error."""
    states = kv_get("s2_strike_state") or {}
    with STRIKE_LOCK:
        held = dict(strikes_db().execute("SELECT url, COUNT(*) FROM s2_strike GROUP BY url").fetchall())
        n_strike = dict(strikes_db().execute("SELECT url, COUNT(*) FROM s2_strike WHERE kind!='' GROUP BY url").fetchall())
    return [{"title": L["title"], "url": L["url"], "at": (states.get(L["url"]) or {}).get("at", 0), "held": held.get(L["url"], 0),
             "strikes": n_strike.get(L["url"], 0), "error": (states.get(L["url"]) or {}).get("error", "")} for L in (kv_get("s2_strike_layers") or {}).get("layers") or []]


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
