"""ACLED (Armed Conflict Location & Event Data): political violence events for the War Room's theaters.

Two ways in, by the kind of account:
- A Research account (an institutional email) has API access: Piquet logs in with OAuth (an access token lasts
  24 hours, a refresh token 14 days), reads each theater's countries with cursor paging, and applies ACLED's
  deleted list once a week. ACLED's data changes weekly, so Piquet reads once a week (Tuesday onward).
- An Open account (a public email such as Gmail) has no API access. ACLED's terms forbid crawling its site, so
  Piquet never does: the reader downloads an export from myACLED by hand and imports the file (CSV or Excel).

Rows are kept in a table of their own, never in the article store, the fingerprints or the search index: ACLED's
terms bar using its data as input to any model or knowledge base. Everything that shows it cites
ACLED_CITE with the access date. Anything sent out shows it as maps, counts and charts only, never as rows.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import csv, io, json, math, re, threading, time, zipfile
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from xml.etree import ElementTree as ET
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403

_SHARED = set(globals())

ACLED_TOKEN_URL = "https://acleddata.com/oauth/token"
ACLED_READ = "https://acleddata.com/api/acled/read"
ACLED_DELETED = "https://acleddata.com/api/deleted/read"
ACLED_EXPORT = "https://acleddata.com/data-export-tool/"
ACLED_CITE = "ACLED (Armed Conflict Location & Event Data)"
ACLED_FIELDS = ("event_id_cnty", "event_date", "disorder_type", "event_type", "sub_event_type", "actor1", "actor2",
                "civilian_targeting", "country", "admin1", "admin2", "location", "latitude", "longitude",
                "geo_precision", "source", "notes", "fatalities", "tags", "timestamp")
ACLED_LIMIT = 5000            # ACLED's own default page size
ACLED_FIRST_WEEKS = 12        # the first read goes back this far; later reads only ask for what changed
ACLED_KEEP_DAYS = 400         # rows older than this are dropped
ACLED_MAX_PAGES = 30          # a run never reads more pages than this
ACLED_ROW_KB = 0.9            # about how much one row costs on the wire, for the estimate
ACLED_LOCK = threading.Lock()

# ACLED's own map groups (the Ukraine Conflict Monitor's legend), in drawing order, with their colours.
ACLED_CATS = (("battles", "Battles", "#4FA8E8"), ("air", "Air strikes", "#8B1538"), ("drone", "Drone strikes", "#F5A623"),
              ("shelling", "Shelling attacks", "#1E8C78"), ("explosive", "Other (explosive)", "#D2645A"),
              ("civilians", "Violence against civilians", "#2C4A6E"), ("protest", "Protests and riots", "#9AA4B1"),
              ("strategic", "Strategic developments", "#C9B79C"))
ACLED_CAT_IDS = tuple(c for c, _, _ in ACLED_CATS)
ACLED_INFRA = re.compile(r"\b(energy|health|education|residential)\b", re.I)
ACLED_DRONE = re.compile(r"\b(drones?|UAVs?|Shahed|Geran|loitering)\b", re.I)


def acled_cat(event_type, sub, notes=""):
    """A row's map group, as ACLED's monitor splits them (air and drone strikes told apart by the notes)."""
    et, sub = (event_type or "").lower(), (sub or "").lower()
    if et == "battles":
        return "battles"
    if sub == "air/drone strike":
        return "drone" if ACLED_DRONE.search(notes or "") else "air"
    if sub.startswith("shelling"):
        return "shelling"
    if et.startswith("explosions"):
        return "explosive"
    if et == "violence against civilians":
        return "civilians"
    if et in ("protests", "riots"):
        return "protest"
    return "strategic"


def acled_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS acled(id TEXT PRIMARY KEY, day TEXT, ts REAL, country TEXT, admin1 TEXT, admin2 TEXT,
      location TEXT, lat REAL, lon REAL, prec INT, cat TEXT, type TEXT, sub TEXT, actor1 TEXT, actor2 TEXT, civ INT,
      fat INT, infra INT, tags TEXT, notes TEXT, source TEXT, up REAL, via TEXT);
    CREATE INDEX IF NOT EXISTS ix_acled_day ON acled(day);
    CREATE INDEX IF NOT EXISTS ix_acled_country ON acled(country, day);
    """)
    return c


def _num(v, cast=float, d=0):
    try:
        return cast(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return d


def acled_row(r, via):
    """One ACLED record (API JSON or a file's row) as the table keeps it; None when it has no id or place."""
    rid, day = str(r.get("event_id_cnty") or "").strip(), str(r.get("event_date") or "").strip()[:10]
    lat, lon = _num(r.get("latitude"), float, None), _num(r.get("longitude"), float, None)
    if not rid or not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or lat is None or lon is None:
        return None
    notes, tags = clean(str(r.get("notes") or ""))[:1200], str(r.get("tags") or "")[:300]
    try:
        ts = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    civ = str(r.get("civilian_targeting") or "").strip().lower()
    return (rid, day, ts, str(r.get("country") or "")[:80], str(r.get("admin1") or "")[:80], str(r.get("admin2") or "")[:80],
            str(r.get("location") or "")[:120], lat, lon, _num(r.get("geo_precision"), int, 0),
            acled_cat(r.get("event_type"), r.get("sub_event_type"), notes), str(r.get("event_type") or "")[:60],
            str(r.get("sub_event_type") or "")[:80], str(r.get("actor1") or "")[:160], str(r.get("actor2") or "")[:160],
            1 if civ and civ not in ("0", "false", "no") else 0, _num(r.get("fatalities"), int, 0),
            1 if ACLED_INFRA.search(tags) else 0, tags, notes, str(r.get("source") or "")[:300],
            _num(r.get("timestamp"), float, 0), via)


def acled_store(rows, via):
    """Keep rows (replacing any with the same id); returns how many were kept."""
    out = [x for x in (acled_row(r, via) for r in rows) if x]
    if not out:
        return 0
    with ACLED_LOCK, acled_db() as c:
        c.executemany("INSERT OR REPLACE INTO acled VALUES(" + ",".join("?" * 23) + ")", out)
    return len(out)


def acled_trim():
    cut = (datetime.now(timezone.utc) - timedelta(days=ACLED_KEEP_DAYS)).strftime("%Y-%m-%d")
    with ACLED_LOCK, acled_db() as c:
        c.execute("DELETE FROM acled WHERE day < ?", (cut,))


# ---------------------------------------------------------------- the API (Research accounts)
def _acled_send(url, data=None, headers=None, limit=60_000_000, timeout=60):
    """One request to ACLED, kept to its budget and the network pacing. Its body is never put in the activity
    log (a login's answer holds tokens); the log gets the address and the outcome only."""
    if BW["block"]:
        raise DataCapReached(f"Data cap reached: {BW['why']}")
    svc_budget_take(url)
    net_pace()
    req = Request(url, data=data, headers={"User-Agent": CFG["user_agent"], "Accept": "application/json", **(headers or {})})
    e = {"kind": "http", "method": "POST" if data else "GET", "url": masked_url(url), "during": STATE.get("busy", ""),
         "thread": threading.current_thread().name, "t": time.time()}
    t0 = time.time()
    try:
        with NET_SLOTS, build_opener().open(req, timeout=timeout) as r:
            body = read_body(r, limit)
            e.update(status=r.status, ok=True, bytes=len(body), ms=round((time.time() - t0) * 1000))
            meter(len(body) + len(data or b"") + 600, url=url)
            return body, r.headers
    except HTTPError as x:
        e.update(status=x.code, ok=False, err=str(x.reason)[:120])
        if x.code in (429, 503):
            HOST_COOL["acleddata.com"] = time.time() + cool_for(x)
        raise
    finally:
        try:
            traffic_add(e)
        except Exception:
            pass


def _acled_tokens(form):
    body, _ = _acled_send(ACLED_TOKEN_URL, urlencode(form).encode(), {"Content-Type": "application/x-www-form-urlencoded"}, limit=200_000)
    d = json.loads(body.decode("utf-8", "replace"))
    if not d.get("access_token"):
        raise ValueError("ACLED did not return a token.")
    now = time.time()
    st = {"access": d["access_token"], "exp": now + float(d.get("expires_in") or 86400), "refresh": d.get("refresh_token") or "",
          "rexp": now + 14 * 86400}
    return st


def acled_token(force=False):
    """A working access token: the kept one while it lasts, else the refresh token, else a fresh login."""
    from piquet.profiles import free_key  # imported when called: defined later
    v = free_key("acled")
    if not v:
        raise ValueError("No ACLED account set.")
    st, now = kv_get("acled_auth", {}) or {}, time.time()
    if st.get("who") != v["email"]:
        st = {}
    if not force and st.get("access") and st.get("exp", 0) > now + 120:
        return st["access"]
    new = None
    if st.get("refresh") and st.get("rexp", 0) > now + 120:
        try:
            new = _acled_tokens({"refresh_token": st["refresh"], "grant_type": "refresh_token", "client_id": "acled"})
        except (HTTPError, ValueError):
            new = None
    if not new:
        new = _acled_tokens({"username": v["email"], "password": v["password"], "grant_type": "password",
                             "client_id": "acled", "scope": "authenticated"})
    new["who"] = v["email"]
    kv_set("acled_auth", new)
    return new["access"]


def acled_get(params, token=None):
    """One page of ACLED's read endpoint as JSON."""
    url = ACLED_READ + "?" + urlencode({"_format": "json", **params}, safe="|:")
    tok = token or acled_token()
    try:
        body, _ = _acled_send(url, headers={"Authorization": "Bearer " + tok})
    except HTTPError as e:
        if e.code != 401:
            raise
        body, _ = _acled_send(url, headers={"Authorization": "Bearer " + acled_token(force=True)})
    d = json.loads(body.decode("utf-8", "replace"))
    if isinstance(d, dict) and d.get("status") not in (None, 200, "200") and not d.get("data"):
        raise ValueError(str(d.get("messages") or d.get("error") or "ACLED refused the request")[:200])
    return d


def acled_test():
    """Log in and ask for one row: ('working' | 'wrong key' | 'no api' | 'unreachable', detail)."""
    try:
        tok = acled_token(force=True)
    except HTTPError as e:
        if e.code in (400, 401):
            return "wrong key", "ACLED refused the email or password."
        return "unreachable", f"ACLED answered {e.code}."
    except BudgetHeld as e:
        return "unreachable", e.msg
    except (OSError, ValueError) as e:
        return "unreachable", str(e)[:120] or "Could not reach ACLED."
    try:
        d = acled_get({"limit": 1, "fields": "event_id_cnty|event_date"}, tok)
    except HTTPError as e:
        if e.code == 403:
            return "no api", ("Signed in, but this account has no API access. API access needs a Research account "
                              "(an institutional email). With an Open account, download an export from myACLED and use Import file.")
        return "unreachable", f"ACLED answered {e.code}."
    except BudgetHeld as e:
        return "unreachable", e.msg
    except (OSError, ValueError) as e:
        return "unreachable", str(e)[:120]
    lim = d.get("data_query_restrictions") if isinstance(d, dict) else None
    note = ""
    if isinstance(lim, dict) and lim:
        rec = lim.get("date_recency") or lim.get("data_recency")
        note = f" Your tier limits recency: {json.dumps(rec)[:80]}." if rec else ""
    return "working", "Signed in and read a row." + note


def acled_countries():
    """Every country in the War Room's theaters, once each."""
    from piquet.warroom import theaters_all  # imported when called: defined later
    out = []
    for t in theaters_all():
        if t.get("retired"):
            continue
        for c in t.get("countries") or []:
            if c and c not in out:
                out.append(c)
    return out


def acled_estimate():
    """MB the next weekly read is likely to cost: rows like last week's (or a first read's 12 weeks)."""
    cur = kv_get("acled", {}) or {}
    rows = cur.get("last_rows") or 0
    if not cur.get("since"):
        rows = max(rows, 900 * len(acled_countries()) * ACLED_FIRST_WEEKS // 12)
    return round(max(0.05, rows * ACLED_ROW_KB / 1024), 2)


def acled_cycle(force=False):
    """Once a week with a Research account: the theaters' countries since the last read (by ACLED's upload
    time), then the deleted list. Without an account, nothing goes out. Returns rows kept this run."""
    if not family_on("acled"):
        return 0
    from piquet.profiles import free_key  # imported when called: defined later
    if not free_key("acled"):
        return 0
    cur = kv_get("acled", {}) or {}
    now = time.time()
    if not force and (now - cur.get("at", 0) < 6.5 * 86400 or datetime.now().weekday() == 0):
        return 0
    if cur.get("no_api") and not force:
        return 0
    countries = acled_countries()
    if not countries:
        return 0
    kept, pages, newest = 0, 0, cur.get("since") or 0
    try:
        tok = acled_token()
        params = {"country": "|".join(countries), "fields": "|".join(ACLED_FIELDS), "limit": ACLED_LIMIT}
        if cur.get("since"):
            params.update(timestamp=int(cur["since"]), timestamp_where=">")
        else:
            d0 = (datetime.now(timezone.utc) - timedelta(weeks=ACLED_FIRST_WEEKS)).strftime("%Y-%m-%d")
            params.update(event_date=f"{d0}|{datetime.now(timezone.utc):%Y-%m-%d}", event_date_where="BETWEEN")
        cursor = 0
        while pages < ACLED_MAX_PAGES:
            d = acled_get(dict(params, cursor=cursor), tok)
            rows = d.get("data") or []
            kept += acled_store(rows, "api")
            newest = max([newest] + [_num(r.get("timestamp"), float, 0) for r in rows])
            pages += 1
            cursor = d.get("next_cursor")
            if not rows or cursor in (None, "", 0, "0"):
                break
        acled_deleted(tok, cur.get("del_at") or (now - 7 * 86400))
        acled_trim()
        cur = dict(cur, at=now, since=newest, last_rows=kept, pages=pages, error="", no_api=False, del_at=now,
                   accessed=datetime.now().strftime("%-d %B %Y"))
    except HTTPError as e:
        cur = dict(cur, at=now, error=f"ACLED answered {e.code}", no_api=e.code == 403)
        log(f"ACLED: {e}")
    except Exception as e:
        cur = dict(cur, at=now, error=str(e)[:200])
        log(f"ACLED: {e}")
    kv_set("acled", cur)
    return kept


def acled_deleted(tok, since):
    """Drop the events ACLED has deleted since the last check."""
    url = ACLED_DELETED + "?" + urlencode({"_format": "json", "deleted_timestamp": int(since), "deleted_timestamp_where": ">="})
    try:
        body, _ = _acled_send(url, headers={"Authorization": "Bearer " + tok}, limit=10_000_000)
        ids = [str(r.get("event_id_cnty")) for r in (json.loads(body.decode("utf-8", "replace")).get("data") or []) if r.get("event_id_cnty")]
    except (HTTPError, ValueError, OSError) as e:
        log(f"ACLED deleted list: {e}")
        return 0
    if ids:
        with ACLED_LOCK, acled_db() as c:
            c.executemany("DELETE FROM acled WHERE id=?", [(i,) for i in ids])
    return len(ids)


# ---------------------------------------------------------------- an export file (Open accounts)
def _xlsx_rows(raw):
    """The first sheet of an .xlsx as a list of dicts by its header row (standard library only)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
        sheet = next((n for n in sorted(z.namelist()) if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), None)
        if not sheet:
            raise ValueError("No sheet in that file.")
        rows = []
        for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % ns["m"]):
            vals = {}
            for c in row.findall("m:c", ns):
                col = re.sub(r"\d", "", c.get("r") or "")
                v = c.find("m:v", ns)
                is_ = c.find("m:is", ns)
                txt = (v.text if v is not None else "".join(t.text or "" for t in is_.iter("{%s}t" % ns["m"])) if is_ is not None else "") or ""
                if c.get("t") == "s" and txt.isdigit():
                    txt = shared[int(txt)] if int(txt) < len(shared) else ""
                vals[col] = txt
            rows.append(vals)
    if not rows:
        return []
    head = {k: str(v).strip().lower() for k, v in rows[0].items()}
    return [{head[k]: v for k, v in r.items() if k in head} for r in rows[1:]]


def _xl_date(v):
    """An Excel serial day number as yyyy-mm-dd; other text as it is."""
    s = str(v or "").strip()
    if re.fullmatch(r"\d{4,5}(\.0+)?", s):
        return (datetime(1899, 12, 30) + timedelta(days=int(float(s)))).strftime("%Y-%m-%d")
    m = re.fullmatch(r"(\d{1,2}) (\w+) (\d{4})", s)
    if m:
        try:
            return datetime.strptime(s, "%d %B %Y").strftime("%Y-%m-%d")
        except ValueError:
            pass
    return s[:10]


def acled_import(raw, name=""):
    """An export downloaded from myACLED (CSV or Excel), kept as API rows are. Returns {"kept", "skipped", "days"}."""
    if not raw:
        raise ValueError("The file is empty.")
    if raw[:2] == b"PK" or name.lower().endswith(".xlsx"):
        rows = _xlsx_rows(raw)
    else:
        text = raw.decode("utf-8-sig", "replace")
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t") if text.strip() else csv.excel
        rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(text), dialect=dialect)]
    if rows and "event_id_cnty" not in rows[0]:
        raise ValueError("That does not look like an ACLED export (no event_id_cnty column).")
    for r in rows:
        r["event_date"] = _xl_date(r.get("event_date"))
    kept = acled_store(rows, "file")
    days = sorted(r["event_date"] for r in rows if re.fullmatch(r"\d{4}-\d\d-\d\d", r.get("event_date") or ""))
    cur = kv_get("acled", {}) or {}
    kv_set("acled", dict(cur, imported=time.time(), imported_rows=kept, imported_name=name[:120],
                         accessed=cur.get("accessed") or datetime.now().strftime("%-d %B %Y"),
                         file_accessed=datetime.now().strftime("%-d %B %Y")))
    return {"kept": kept, "skipped": len(rows) - kept, "days": [days[0], days[-1]] if days else []}


# ---------------------------------------------------------------- reading what is kept
def acled_cite():
    """The attribution line ACLED asks for, with the access date."""
    cur = kv_get("acled", {}) or {}
    at = cur.get("accessed") or cur.get("file_accessed")
    return f"{ACLED_CITE}, accessed on {at}. www.acleddata.com" if at else f"{ACLED_CITE}. www.acleddata.com"


def acled_events(countries=None, lo=None, hi=None, box=None, limit=20000):
    """Kept rows as dicts, newest first: by country, between yyyy-mm-dd days, and inside a [w, s, e, n] box."""
    q, a = "SELECT id, day, country, admin1, admin2, location, lat, lon, prec, cat, type, sub, actor1, actor2, civ, fat, infra, notes, source FROM acled WHERE 1", []
    if countries:
        q += " AND country IN (" + ",".join("?" * len(countries)) + ")"
        a += list(countries)
    if lo:
        q += " AND day >= ?"
        a.append(lo)
    if hi:
        q += " AND day <= ?"
        a.append(hi)
    if box:
        q += " AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ?"
        a += [box[0], box[2], box[1], box[3]]
    q += " ORDER BY day DESC LIMIT ?"
    a.append(int(limit))
    keys = ("id", "day", "country", "admin1", "admin2", "location", "lat", "lon", "prec", "cat", "type", "sub", "actor1",
            "actor2", "civ", "fat", "infra", "notes", "source")
    with ACLED_LOCK:
        return [dict(zip(keys, r)) for r in acled_db().execute(q, a).fetchall()]


def acled_counts(evs):
    """Counts by map group, the total, fatalities and civilian fatalities (ACLED's 'most conservative' figures)."""
    by = {c: 0 for c in ACLED_CAT_IDS}
    fat = civ = 0
    for e in evs:
        by[e["cat"]] = by.get(e["cat"], 0) + 1
        fat += e["fat"] or 0
        civ += (e["fat"] or 0) if e["civ"] or e["cat"] == "civilians" else 0
    return {"by": by, "total": len(evs), "fatalities": fat, "civilian_fatalities": civ}


ACLED_SHOW_DAYS = 30          # a map's ACLED layer shows the last 30 days kept (ACLED's newest week can lag)
ACLED_SHOW_MAX = 1500


def acled_window(box=None, days=ACLED_SHOW_DAYS):
    """The days a map shows: the 30 days up to the newest event kept inside the box (ACLED publishes weekly,
    and a Research account's newest data can be lagged), as (lo, hi) yyyy-mm-dd, or None when none is kept."""
    q, a = "SELECT MAX(day) FROM acled", []
    if box:
        q += " WHERE lon BETWEEN ? AND ? AND lat BETWEEN ? AND ?"
        a = [box[0], box[2], box[1], box[3]]
    with ACLED_LOCK:
        hi = acled_db().execute(q, a).fetchone()[0]
    if not hi:
        return None
    lo = (datetime.strptime(hi, "%Y-%m-%d") - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    return lo, hi


def acled_layer(box, proj):
    """The ACLED events layer of a map: the window's events inside the box, a small dot each, coloured by ACLED's
    map groups and sized a little by fatalities; each opens a card. ("", [], "", []) when none is kept."""
    from piquet.warroom import map_layer, map_swatch  # imported when called: defined later
    win = acled_window(box)
    if not win:
        return "", [], "", []
    evs = acled_events(lo=win[0], hi=win[1], box=box, limit=ACLED_SHOW_MAX)
    if not evs:
        return "", [], "", []
    col = {c: k for c, _, k in ACLED_CATS}
    marks = []
    for e in sorted(evs, key=lambda e: ACLED_CAT_IDS.index(e["cat"]) if e["cat"] in ACLED_CAT_IDS else 9):
        x, y = proj(e["lat"], e["lon"])
        r = 1.6 + min(2.4, math.log2(1 + (e["fat"] or 0)) * .6)
        place = ", ".join(v for v in (e["location"], e["admin1"], e["country"]) if v)
        j = mark_data(k=f"ACLED: {e['sub'] or e['type']}", h=(e["notes"] or e["type"])[:280], d=e["day"], p=place,
                      n=f"{e['fat']} fatalities (ACLED's most conservative figure)" if e["fat"] else "",
                      x=" vs ".join(v for v in (e["actor1"], e["actor2"]) if v), s=ACLED_CITE, u="https://acleddata.com/")
        marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{col.get(e["cat"], "#888")}" fill-opacity=".85" '
                     f'stroke="#1B2430" stroke-width=".4" data-mk="acled-{e["cat"]}" data-d="{e["day"]}" data-f="{e["fat"] or 0}"'
                     f'{" data-cv=1" if e["civ"] or e["cat"] == "civilians" else ""}{" data-inf=1" if e["infra"] else ""}{j}/>')
    n = acled_counts(evs)
    legend = [map_swatch(k, f"ACLED: {lab}", n=n["by"].get(c, 0), key="acled-" + c) for c, lab, k in ACLED_CATS if n["by"].get(c)]
    d0, d1 = (datetime.strptime(d, "%Y-%m-%d").strftime("%-d %b") for d in win)
    asof = f"ACLED {d0} to {d1} {win[1][:4]}: {n['total']:,} events, {n['fatalities']:,} fatalities ({n['civilian_fatalities']:,} civilian)"
    return map_layer("acled", marks), legend, asof, [acled_cite()]


def acled_pop(names, n=200):
    """A pop-out's ACLED part for these countries over the map's window: incidents (newest first), the events with
    fatalities as casualty figures, and an overview line. Empty when nothing is kept."""
    names = [x for x in names if x]
    win = acled_window()
    if not names or not win:
        return [], [], []
    evs = acled_events(names, win[0], win[1], limit=5000)
    if not evs:
        return [], [], []
    labels = {c: lab for c, lab, _ in ACLED_CATS}
    inc, cas = [], []
    for e in evs[:n]:
        ts = datetime.strptime(e["day"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() + 43200
        place = ", ".join(v for v in (e["location"], e["admin1"], e["country"]) if v)
        head = (e["notes"] or e["sub"] or e["type"])[:240]
        inc.append({"id": "acled:" + e["id"], "ts": ts, "kind": "acled", "label": "ACLED: " + labels.get(e["cat"], e["type"]), "place": place,
                    "headline": head, "url": "https://acleddata.com/", "src": ACLED_CITE, "ucdp": None, "also": [], "match": []})
        if e["fat"]:
            cas.append({"figure": f"{e['fat']} killed{' (civilians)' if e['civ'] or e['cat'] == 'civilians' else ''}, {place}",
                        "source": ACLED_CITE, "event": "", "headline": head, "ts": ts})
    c = acled_counts(evs)
    over = [(f"ACLED, {win[0]} to {win[1]}", f"{c['total']:,} events, {c['fatalities']:,} fatalities ({c['civilian_fatalities']:,} civilian)"),
            ("ACLED source", acled_cite())]
    return inc, cas, over


def acled_status():
    """What the readiness view and the Free keys card show."""
    from piquet.profiles import free_key  # imported when called: defined later
    cur = kv_get("acled", {}) or {}
    with ACLED_LOCK:
        n, d0, d1 = acled_db().execute("SELECT COUNT(*), MIN(day), MAX(day) FROM acled").fetchone()
    return {"set": bool(free_key("acled")), "rows": n or 0, "first": d0, "last": d1, "at": cur.get("at", 0),
            "error": cur.get("error", ""), "no_api": bool(cur.get("no_api")), "imported": cur.get("imported", 0),
            "imported_rows": cur.get("imported_rows", 0), "cite": acled_cite(), "estimate_mb": acled_estimate()}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
