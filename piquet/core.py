"""Piquet's core: the settings and shared state every other part reads (CFG, the word lists, the time
zone, PICTURE, the database, the locks), what Piquet is doing now and has done (live activity, the
activity log, the network log), and how it reads the web: fetching with its limits and Chrome,
parsing pages into articles, the outlets it will not read, article pictures and the host machine.

intel.py is still the program; this file is imported by it and by the rest of piquet/. Everything
here is shared, never copied: a name imported from here is the same object everywhere."""
import base64, csv, difflib, pathlib, gzip, hashlib, hmac, html, io, ipaddress, json, math, os, re, secrets, select, shutil, signal, socket, sqlite3, ssl, subprocess, sys, tempfile, threading, time, zipfile, zlib
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone, tzinfo
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, quote_plus, urlencode, urljoin, urlparse, urlunparse
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener, urlopen
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import atexit, queue, traceback, weakref

# ================================================================ settings and shared state
# Where Piquet lives and which version runs, config.json with its local overrides, the word lists, the time
# zone and standby. Every other part reads these.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def mac_certs():
    """Python from python.org on a Mac comes with no root certificates until its Install Certificates script is
    run, and every https read fails. macOS keeps its own bundle at /etc/ssl/cert.pem: use it when Python has
    none, before any connection is made. SSL_CERT_FILE set by hand is left alone."""
    if sys.platform != "darwin" or os.environ.get("SSL_CERT_FILE") or not os.path.exists("/etc/ssl/cert.pem"):
        return
    paths = ssl.get_default_verify_paths()
    if not any(p and os.path.exists(p) and (os.path.isfile(p) or os.listdir(p)) for p in (paths.cafile, paths.capath)):
        os.environ["SSL_CERT_FILE"] = "/etc/ssl/cert.pem"


mac_certs()
# The program's name. The install folder, the service and the topic format keep "watch".
APP = "Piquet"
# The program itself: what the services, the Windows task and a restart run.
ENTRY = os.path.join(ROOT, "intel.py")
TAGLINE = "Keep watch."


def code_files():
    """The program as it sits on disk: intel.py and each file of the piquet package, relative to ROOT."""
    return ["intel.py"] + sorted(f"piquet/{f}" for f in os.listdir(os.path.join(ROOT, "piquet")) if f.endswith(".py"))


# Fingerprint of the running code. Open pages compare it on each status poll and reload
# themselves after an update, so the kiosk never sits on an old page.
def web_files():
    """The page as it sits on disk: web/index.html, its stylesheets and its scripts, relative to ROOT."""
    return ["web/index.html"] + [f"web/{d}/{f}" for d in ("css", "js") if os.path.isdir(os.path.join(ROOT, "web", d))
                                 for f in sorted(os.listdir(os.path.join(ROOT, "web", d))) if f.endswith("." + d)]


BUILD = hashlib.sha1(b"".join(open(os.path.join(ROOT, f), "rb").read()
                              for f in code_files() + web_files())).hexdigest()[:12]


def git(*args, timeout=60):
    """git in this install. Without git (a copy unpacked from a zip, or git not installed yet) it fails like any git
    error, with code 127, so pages show "not a git checkout" rather than an error."""
    try:
        return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, timeout=timeout)
    except OSError as e:
        return subprocess.CompletedProcess(["git", *args], 127, "", f"git is not installed ({e.strerror})")


def code_version():
    """Short commit and its date, shown next to the Update button."""
    try:
        r = git("log", "-1", "--format=%h %cs", timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            h, d = r.stdout.split()
            return {"commit": h, "date": d}
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {"commit": BUILD[:7], "date": ""}


VERSION = code_version()


CGROUP = "/proc/self/cgroup"   # a name, so the tests can stand in for a copy started by hand


def running_as_service():
    """True when exiting brings this process back on new code: watch.service under systemd (the system's or
    the user's), or the launch agent on a Mac, whose KeepAlive starts it again. A Windows task does not
    start it again, so there Piquet starts its own fresh copy instead (restart_self)."""
    if sys.platform == "darwin":
        return os.environ.get("PIQUET_SERVICE") == "launchd"
    try:
        with open(CGROUP) as f:
            return "/watch.service" in f.read()
    except OSError:
        return False


def started_by_service():
    """True when an installed service or task started this copy, on any system."""
    return running_as_service() or "--service" in sys.argv[2:]
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
# Personal overrides (access key, ports, intervals) go in config.local.json, which git ignores.
if os.path.exists(os.path.join(ROOT, "config.local.json")):
    for _k, _v in json.load(open(os.path.join(ROOT, "config.local.json"), encoding="utf-8")).items():
        CFG[_k] = {**CFG[_k], **_v} if isinstance(_v, dict) and isinstance(CFG.get(_k), dict) else _v
LEX_BASE = json.load(open(os.path.join(ROOT, "facts", "lexicon.json"), encoding="utf-8"))
DATA = os.path.join(ROOT, "data")
FACTS = os.path.join(ROOT, "facts")   # the shipped fact files and word lists


def fact_path(name):
    """The copy of a shipped fact file the pages read: this instance's own build under data/views (the shipped file
    with the person's layers, or a file rebuilt from its open source; piquet/evidence.py) when there is one, else
    the shipped file."""
    v = os.path.join(DATA, "views", name)
    return v if os.path.exists(v) else os.path.join(ROOT, "facts", name)
# The reader's own word lists (Settings, Words) live beside the data, so an update never touches them.
# Each list there replaces the shipped one of the same name; names Piquet does not ship are ignored.
LEX_LOCAL = os.path.join(DATA, "lexicon.local.json")
LEX_EDITABLE = ("categories", "triggers", "interests", "topics", "incidents")


CONFLICT_FACT_KEYS = ("parties", "war_start", "front_ref", "wikidata")   # per theater, kept in conflict-facts.json
_CONFLICTS = {"at": None, "doc": {}}


def conflicts_doc():
    """conflicts.json (theaters, trackers, map frames: settings) with conflict-facts.json (places, PLA zones, lines,
    and each theater's parties, war start, front point and Wikidata ids) laid over it, as one document; each read on
    its own, so a missing or broken facts file never loses the theaters. Read again when either changes."""
    paths = [fact_path("conflicts.json"), fact_path("conflict-facts.json")]
    mt = tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in paths)
    if mt == _CONFLICTS["at"]:
        return _CONFLICTS["doc"]
    docs = []
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                docs.append(json.load(f))
        except (OSError, ValueError) as e:
            log(f"conflicts: {e}")
            docs.append({})
    base, facts = docs
    doc = dict(base)
    tf = facts.get("theaters") or {}
    doc["theaters"] = [dict(t, **{k: v for k, v in (tf.get(t.get("id")) or {}).items() if k in CONFLICT_FACT_KEYS}) for t in base.get("theaters") or []]
    for k in ("places", "pla_zones", "lines"):
        doc[k] = facts.get(k) or {}
    _CONFLICTS.update(at=mt, doc=doc)
    return doc


def lex_load():
    lex = json.loads(json.dumps(LEX_BASE))
    try:
        with open(LEX_LOCAL, encoding="utf-8") as f:
            own = json.load(f)
    except (OSError, ValueError):
        own = {}
    for k in LEX_EDITABLE:
        for name, terms in (own.get(k) or {}).items() if isinstance(own.get(k), dict) else ():
            if name in lex.get(k, {}) and isinstance(terms, list):
                lex[k][name] = [str(t) for t in terms if str(t).strip()]
    return lex


LEX = lex_load()


def share(name, value):
    """Set a shared name anew in every file of Piquet that holds it: the word lists and the patterns made
    from them, when Settings, Words saves. Each file that imports a name holds it itself, so assigning it
    in one file would leave the others on the old one."""
    mods = [m for k, m in list(sys.modules.items()) if k.startswith("piquet.") or k in ("intel", "__main__")]
    olds = [m.__dict__[name] for m in mods if name in getattr(m, "__dict__", {})]
    for m in mods:
        d = getattr(m, "__dict__", {})
        if name in d and any(d[name] is o for o in olds):
            setattr(m, name, value)
# Stop puts Piquet on standby: the page stays up, nothing is pulled or pushed until Resume. A file,
# so a restart (an update, a reboot, systemd bringing it back) comes up on standby too.
STANDBY_FLAG = os.path.join(DATA, "stopped")


def standby():
    return os.path.exists(STANDBY_FLAG)


def setup_pending():
    """A fresh install waits on standby until its setup is finished and Start is pressed."""
    try:
        with open(STANDBY_FLAG, encoding="utf-8") as f:
            return f.read().startswith("setup")
    except OSError:
        return False
DB_PATH = os.path.join(DATA, "intel.db")
# Article fingerprints keep a database of their own, apart from intel.db: the daily purge, the size cap,
# compaction and the clean sweep never touch it; only Purge fingerprints does (piquet/fingerprints.py).
FP_PATH = os.path.join(DATA, "fingerprints.db")
FP = {"hook": None}  # set by fp_start(): each saved article is handed on to be fingerprinted, off the pull's thread
class LocalZone(tzinfo):
    """This computer's own time zone, daylight saving included, read from the operating system. Used
    when Python has no time zone database (Windows without the tzdata package)."""

    def _dst(self, dt):
        try:
            stamp = time.mktime((dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second, dt.weekday(), 0, -1))
            return time.localtime(stamp).tm_isdst > 0
        except (OverflowError, ValueError):
            return False

    def utcoffset(self, dt):
        return timedelta(seconds=-(time.altzone if self._dst(dt) and time.daylight else time.timezone))

    def dst(self, dt):
        return timedelta(seconds=time.timezone - time.altzone) if self._dst(dt) and time.daylight else timedelta(0)

    def tzname(self, dt):
        return time.tzname[1 if self._dst(dt) and time.daylight else 0]

    def fromutc(self, dt):
        local = datetime.fromtimestamp(dt.replace(tzinfo=timezone.utc).timestamp())
        return local.replace(tzinfo=self)


class EuZone(tzinfo):
    """A zone on the EU's daylight saving dates (last Sunday of March to last Sunday of October, 01:00 UTC), for
    places named in code when Python has no time zone database (Windows without tzdata). std is hours from UTC."""

    def __init__(self, std, names):
        self.std, self.names = timedelta(hours=std), names

    @staticmethod
    def _last_sunday(y, m):
        d = datetime(y, m, 31 if m in (3, 10) else 30)
        return d - timedelta(days=(d.weekday() + 1) % 7)

    def _summer_utc(self, u):
        return self._last_sunday(u.year, 3).replace(hour=1) <= u < self._last_sunday(u.year, 10).replace(hour=1)

    def utcoffset(self, dt):
        return self.std + self.dst(dt)

    def dst(self, dt):
        if dt is None:
            return timedelta(0)
        u = dt.replace(tzinfo=None) - self.std   # local wall time less standard time; the hour repeated in October
        y = u.year                                # reads as summer time, as zoneinfo's first reading does
        return timedelta(hours=1) if self._last_sunday(y, 3).replace(hour=1) <= u < self._last_sunday(y, 10).replace(hour=2) else timedelta(0)

    def tzname(self, dt):
        return self.names[1] if self.dst(dt) else self.names[0]

    def fromutc(self, dt):
        u = dt.replace(tzinfo=None)
        return (u + self.std + (timedelta(hours=1) if self._summer_utc(u) else timedelta(0))).replace(tzinfo=self)


def zone(name, fallback=None):
    """ZoneInfo(name), or fallback (UTC when none) when Python has no time zone database."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return fallback or timezone.utc


def system_zone_name():
    """This computer's time zone by name (America/Chicago), or "" where the system gives none by name (Windows)."""
    tz = os.environ.get("TZ", "").lstrip(":")
    if "/" in tz and not tz.startswith("/"):
        return tz
    try:
        with open("/etc/timezone", encoding="utf-8") as f:
            name = f.read().strip()
        if name:
            return name
    except OSError:
        pass
    p = os.path.realpath("/etc/localtime") if os.path.exists("/etc/localtime") else ""
    return p.split("zoneinfo/", 1)[1] if "zoneinfo/" in p else ""


def pin_zone():
    """The first time a server starts, keep its time zone in config.local.json. A new install takes this computer's
    own zone ("local" where the system has no name for it); one that already holds data keeps the zone it ran on
    before (config.json's), so its brief times never move."""
    path = os.path.join(ROOT, "config.local.json")
    try:
        with open(path, encoding="utf-8") as f:
            local = json.load(f)
    except FileNotFoundError:
        local = {}
    except (OSError, ValueError):
        return
    if local.get("timezone"):
        return
    name = CFG.get("timezone", "UTC") if os.path.exists(DB_PATH) else (system_zone_name() or "local")
    local["timezone"] = CFG["timezone"] = name
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(local, f, indent=2, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


if sys.argv[1:2] in (["run"], ["serve"]):
    pin_zone()
TZ_NAME = CFG.get("timezone", "UTC")
try:
    if TZ_NAME == "local":
        raise ZoneInfoNotFoundError(TZ_NAME)
    TZ = ZoneInfo(TZ_NAME)
    TZ_FALLBACK = False
except (ZoneInfoNotFoundError, ValueError):
    # Windows ships no time zone database for Python. Piquet stays standard library only and uses the
    # computer's own zone; installing tzdata (py -m pip install tzdata) makes it follow config.json's.
    TZ, TZ_FALLBACK = LocalZone(), TZ_NAME != "local"
UTC = timezone.utc
LEVELS = ["FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE"]
TIER_W = {1: 1.0, 2: 0.7, 3: 0.5}
WIRE = "S2 Underground (The Wire)"

os.makedirs(DATA, exist_ok=True)
WORK = threading.Lock()


# ================================================================ live activity
# Every request Piquet sends with the reply it got, every step a pull takes and every console line,
# for the activity panel behind the status at the top of the page. Replies are kept gzipped under
# data/traffic: the newest `keep` entries, and apart from them the newest `keep_failed` failures,
# so a busy crawl cannot push out last night's refusals. The index survives restarts.
TRAFFIC_CFG = {"keep": 1500, "keep_failed": 1000, "body_kb": 1024, **CFG.get("traffic", {})}
TRAFFIC_DIR = os.path.join(DATA, "traffic")
TRAFFIC_INDEX = os.path.join(TRAFFIC_DIR, "index.jsonl")
TRAFFIC = deque(maxlen=TRAFFIC_CFG["keep"])
TRAFFIC_FAILED = deque(maxlen=TRAFFIC_CFG["keep_failed"])
TRAFFIC_LOCK = threading.Lock()
_TRAFFIC = {"n": 0, "lines": 0, "disk": False}  # disk: only the server writes data/traffic, never a CLI command beside it


def traffic_failed(e):
    return e.get("kind") in ("http", "chrome") and not e.get("ok") or e.get("kind") == "log" and e.get("fail")


def traffic_add(e, body=None):
    """Note one entry. body: the reply's bytes as they came, kept in its own file."""
    if isinstance(e.get("url"), str):
        # A key or token carried in the address (FEC's and SAM.gov's api_key and the like) never sits in the log.
        e["url"] = re.sub(r"(/bot)\d+:[\w-]+", r"\1hidden", e["url"])  # a Telegram bot's token sits in its address
        e["url"] = re.sub(r"(?i)([?&](?:api_?key|apikey|key|token|access_?token|access_?key|secret|password|auth)=)[^&#\s]+", r"\1hidden", e["url"])
    if e.get("kind") in ("http", "chrome", "tool") and not str(e.get("err") or "").startswith("Not sent"):
        net_note(e)
    with TRAFFIC_LOCK:
        _TRAFFIC["n"] += 1
        e["id"] = _TRAFFIC["n"]
        e.setdefault("t", time.time())
        e["body"] = bool(body)
        (TRAFFIC_FAILED if traffic_failed(e) else TRAFFIC).append(e)
        if not _TRAFFIC["disk"]:
            return e
        try:
            os.makedirs(TRAFFIC_DIR, exist_ok=True)
            if body:
                with open(os.path.join(TRAFFIC_DIR, f"{e['id']}.gz"), "wb") as f:
                    f.write(gzip.compress(body, 3))
            with open(TRAFFIC_INDEX, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, default=str) + "\n")
            _TRAFFIC["lines"] += 1
            if _TRAFFIC["lines"] > 3 * (TRAFFIC_CFG["keep"] + TRAFFIC_CFG["keep_failed"]):
                traffic_compact()
        except OSError:
            pass
    return e


def traffic_compact():
    """Rewrite the index with only what is kept, and delete the replies nothing points to. Under TRAFFIC_LOCK."""
    rows = sorted([*TRAFFIC, *TRAFFIC_FAILED], key=lambda x: x["id"])
    with open(TRAFFIC_INDEX + ".new", "w", encoding="utf-8") as f:
        for e in rows:
            f.write(json.dumps(e, default=str) + "\n")
    os.replace(TRAFFIC_INDEX + ".new", TRAFFIC_INDEX)
    _TRAFFIC["lines"] = len(rows)
    keep = {f"{e['id']}.gz" for e in rows}
    for name in os.listdir(TRAFFIC_DIR):
        if name.endswith(".gz") and name not in keep:
            try:
                os.remove(os.path.join(TRAFFIC_DIR, name))
            except OSError:
                pass


def traffic_load():
    """At start: what the last run noted, so a restart does not lose the night's failures."""
    with TRAFFIC_LOCK:
        early = sorted([*TRAFFIC, *TRAFFIC_FAILED], key=lambda x: x["id"])  # noted while starting: numbered after
        TRAFFIC.clear()
        TRAFFIC_FAILED.clear()
        _TRAFFIC.update(n=0, disk=True)
        try:
            with open(TRAFFIC_INDEX, encoding="utf-8") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    (TRAFFIC_FAILED if traffic_failed(e) else TRAFFIC).append(e)
                    _TRAFFIC["n"] = max(_TRAFFIC["n"], e.get("id", 0))
        except OSError:
            pass
        for e in early:
            _TRAFFIC["n"] += 1
            e["id"], e["body"] = _TRAFFIC["n"], False  # their replies were not saved
            (TRAFFIC_FAILED if traffic_failed(e) else TRAFFIC).append(e)
        try:
            os.makedirs(TRAFFIC_DIR, exist_ok=True)
            traffic_compact()
        except OSError:
            pass


def traffic_note(kind, text, **more):
    """A step, a wait or a console line, between the requests."""
    traffic_add({"kind": kind, "text": str(text)[:2000], "during": STATE.get("busy", ""), **more})


class _State(dict):
    """STATE, noting each new step of a pull in the activity panel as it is set."""
    def __setitem__(self, k, v):
        if k == "busy" and v and v != self.get("busy"):
            traffic_note("step", v)
        super().__setitem__(k, v)


STATE = _State(busy="", last={})
PICTURE = {"generated": None, "clusters": []}


for _st in (sys.stdout, sys.stderr):
    try:
        # A Windows console or a redirected log in a legacy code page cannot print every character
        # (arrows, degrees); write a stand-in for those rather than fail mid-pull.
        _st.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass


def log(*a):
    print(datetime.now(TZ).strftime("%H:%M:%S"), *a, flush=True)
    # Every console line also goes to the Log page, as kind "console". A line that reads like a
    # failure is marked as one, so it shows under Failures too.
    line = " ".join(str(x) for x in a)
    m = re.match(r"([\w ]{2,24}?):\s", line)
    fail = bool(LINE_FAIL.search(line))
    record("console", (m.group(1) if m else "watch").strip().lower(), "fail" if fail else "info", line)
    traffic_note("log", line, fail=fail)


# ================================================================ activity log
# Every action Piquet takes and how it went: pulls, briefs, pushes, emails, phone requests and the
# replies to them, updates, purges, restarts, and every error with its message and traceback.
# Rows wait in a queue and a writer thread saves them every two seconds, so recording never holds
# up the work or waits on a busy database. The same message again within 10 minutes adds to the
# earlier row's count instead of a new row. Kept 14 days, shown on the Log page.


EV_Q = queue.Queue()
EV_KINDS = {"pull": "Pulls", "brief": "Briefs", "push": "Pushes", "email": "Email and text", "request": "Phone requests",
            "update": "Updates", "trace": "Story traces", "purge": "Purges", "server": "Web page errors", "system": "Piquet itself",
            "gdelt": "GDELT searches", "test": "Tests", "encyclopedia": "PROSE", "console": "Console lines"}
LINE_FAIL = re.compile(r"\b(error|errors|failed|fails|refused|traceback|exception|could not|timed out|unreachable)\b", re.I)


def record(kind, name, status, summary, detail="", secs=None, nbytes=None, **meta):
    """Note one action on the Log page. status: ok, fail, warn, skip or info."""
    EV_Q.put((time.time(), kind, str(name)[:60], status, str(summary)[:600], str(detail or "")[:6000],
              None if secs is None else round(secs, 1), nbytes, json.dumps(meta, default=str) if meta else None))


def flush_events():
    rows = []
    while True:
        try:
            rows.append(EV_Q.get_nowait())
        except queue.Empty:
            break
    if not rows:
        return
    try:
        c = db()
        with c:
            for ts, kind, name, status, summary, detail, secs, nbytes, meta in rows:
                prev = c.execute("SELECT id FROM events WHERE kind=? AND name=? AND status=? AND summary=? AND ts>=? "
                                 "ORDER BY id DESC LIMIT 1", (kind, name, status, summary, ts - 600)).fetchone()
                if prev:
                    c.execute("UPDATE events SET n=n+1, ts=?, detail=?, secs=?, bytes=?, meta=? WHERE id=?",
                              (ts, detail, secs, nbytes, meta, prev[0]))
                else:
                    c.execute("INSERT INTO events(ts, kind, name, status, summary, detail, secs, bytes, meta, n) "
                              "VALUES(?,?,?,?,?,?,?,?,?,1)", (ts, kind, name, status, summary, detail, secs, nbytes, meta))
        c.close()
    except Exception as e:
        print("activity log: could not save:", e, flush=True)
        for r in rows[-500:]:
            EV_Q.put(r)


def error_key(text):
    """The shape of an error message, so the same failure with different numbers, links or
    quotes groups together: 'gdelt 20261008: timed out' and 'gdelt 20261009: timed out' match."""
    t = re.sub(r"https?://\S+", "<link>", text)
    t = re.sub(r"(['\"]).*?\1", "<text>", t)
    t = re.sub(r"\b[0-9a-f]{7,}\b|\d+(\.\d+)?", "#", t)
    return re.sub(r"\s+", " ", t).strip()[:160]


def log_query(q):
    """Events for the Log page, newest first, filtered by window, kind, status, name and words.
    'err' picks one error group from the summary. Pages back with 'before' (a time)."""
    g = lambda k, d="": q.get(k, [d])[0]
    flush_events()
    since = time.time() - float(g("hours", "24") or 24) * 3600
    sql, args = "SELECT id, ts, kind, name, status, summary, detail, secs, bytes, meta, n FROM events WHERE ts>=?", [since]
    kinds = [k for k in g("kind").split(",") if k in EV_KINDS]
    if kinds:
        sql += f" AND kind IN ({','.join('?' * len(kinds))})"
        args += kinds
    elif g("console") != "1":
        sql += " AND kind != 'console'"
    st = [x for x in g("status").split(",") if x in ("ok", "fail", "warn", "skip", "info")]
    if st:
        sql += f" AND status IN ({','.join('?' * len(st))})"
        args += st
    if g("name"):
        sql += " AND name=?"
        args.append(g("name"))
    for w in g("q").lower().split()[:6]:
        sql += " AND (lower(summary) LIKE ? OR lower(detail) LIKE ? OR lower(name) LIKE ?)"
        args += [f"%{w}%"] * 3
    if g("before"):
        sql += " AND ts<?"
        args.append(float(g("before")))
    lim = max(1, min(500, int(g("limit", "150") or 150)))
    rows = db().execute(sql + " ORDER BY ts DESC LIMIT ?", args + [lim * (4 if g("err") else 1)]).fetchall()
    out = [{"id": r[0], "ts": r[1], "kind": r[2], "name": r[3], "status": r[4], "summary": r[5], "detail": r[6],
            "secs": r[7], "bytes": r[8], "meta": json.loads(r[9]) if r[9] else {}, "n": r[10]} for r in rows]
    if g("err"):
        out = [x for x in out if error_key(x["summary"]) == g("err")]
    return {"events": out[:lim], "more": len(rows) >= lim}




def event_writer():
    while True:
        time.sleep(2)
        flush_events()
        net_flush()
        db_close_thread()



atexit.register(flush_events)
atexit.register(lambda: net_flush())


# ================================================================ storage

ART_COLS = ["id", "url", "source", "title", "descr", "lede", "body", "section",
            "published", "fetched", "est", "tier", "extra", "image"]


_SCHEMA_OK = set()
_SCHEMA_LOCK = threading.Lock()


# Connections are closed by the request or pull that opened them (db_close_thread), and a full collection every few
# minutes frees any left. Python 3.13 (the Pi's) frees an unclosed connection only in a full collection, which a large
# heap seldom runs: a Pi once reached its limit of 1,024 open files in half an hour and pages stopped loading.
class _Conn(sqlite3.Connection):
    pass


_DBS = threading.local()


def db_connect(path, **kw):
    c = sqlite3.connect(path, factory=_Conn, **kw)
    if not hasattr(_DBS, "open"):
        _DBS.open = weakref.WeakSet()
    _DBS.open.add(c)
    return c


def db_close_thread():
    """Close every connection this thread opened: called when a request, a pull or a job ends, never mid-way."""
    for c in list(getattr(_DBS, "open", ()) or ()):
        try:
            c.close()
        except Exception:
            pass
    if hasattr(_DBS, "open"):
        _DBS.open.clear()


def db_open_files():
    """How many files this process has open, or -1 where the system doesn't say (only Linux does, under /proc)."""
    try:
        return len(os.listdir("/proc/self/fd"))
    except OSError:
        return -1


def db_raise_file_limit(want=8192):
    """Raise this process's limit of open files towards want, within what the system allows (the Pi's is 1,024 soft,
    524,288 hard). A margin, not the fix: connections are still closed when their work ends."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        top = want if hard == resource.RLIM_INFINITY else min(want, hard)
        if soft != resource.RLIM_INFINITY and soft < top:
            resource.setrlimit(resource.RLIMIT_NOFILE, (top, hard))
    except Exception:
        pass


def db_sweeper(every=180, check=15, high=400):
    """The backstop: a full collection every few minutes, which frees connections a thread left behind, and sooner
    when the open files pass high (checked every 15 seconds)."""
    import gc

    def go():
        last = time.time()
        while True:
            time.sleep(check)
            try:
                n = db_open_files()
                if time.time() - last >= every or n > high:
                    gc.collect()
                    last = time.time()
                    if n > high:
                        after = db_open_files()
                        if after > high:
                            log(f"open files: {n} before a collection, {after} after (limit raised at start)")
            except Exception:
                pass
    threading.Thread(target=go, daemon=True, name="db sweeper").start()


# Every thread closes the connections it opened when it ends, whatever started it (the request handler and the pull
# runner close theirs sooner). Loops that never end close theirs each time round (db_close_thread).
_THREAD_RUN = threading.Thread.run


def _thread_run(self):
    try:
        _THREAD_RUN(self)
    finally:
        db_close_thread()


threading.Thread.run = _thread_run


def db_compact(c, chunk=1000, pause=0.05):
    """Give the pages a purge freed back to the disk a chunk at a time, each chunk its own short write, so pages and
    pulls get in between. A VACUUM keeps the write lock till it ends, and on a Pi that passed the 60 s other
    connections wait ("database is locked"). True when the log could be emptied after."""
    c.commit()
    if c.execute("PRAGMA auto_vacuum").fetchone()[0] != 2:
        # Not set at start (db_incremental failed, or a database opened only now): set it with the one VACUUM.
        c.execute("PRAGMA auto_vacuum=INCREMENTAL")
        c.execute("VACUUM")
    else:
        left = c.execute("PRAGMA freelist_count").fetchone()[0]
        while left:
            c.execute(f"PRAGMA incremental_vacuum({chunk})").fetchall()
            c.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
            n = c.execute("PRAGMA freelist_count").fetchone()[0]
            if n >= left:
                break
            left = n
            time.sleep(pause)
    # TRUNCATE holds writers off while it waits for readers: wait 2 s at most, the next purge empties it.
    c.execute("PRAGMA busy_timeout=2000")
    try:
        return not c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    finally:
        c.execute("PRAGMA busy_timeout=60000")


def db_incremental(path):
    """Set a database to give freed pages back in chunks (db_compact). A new one is set when made; one made before
    takes a single VACUUM, run at start before anything else opens it."""
    if not os.path.exists(path):
        return
    c = db_connect(path, timeout=60)
    try:
        if c.execute("PRAGMA auto_vacuum").fetchone()[0] == 2:
            return
        log(f"Compacting {os.path.basename(path)} once ({os.path.getsize(path) / 1e6:.0f} MB) so its daily clean-up "
            "no longer holds up other work. On a Pi this can take a few minutes.")
        c.execute("PRAGMA auto_vacuum=INCREMENTAL")
        c.execute("VACUUM")
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error as e:
        log(f"{os.path.basename(path)}: compacting left for the next start ({e})")
    finally:
        c.close()


def db():
    c = db_connect(DB_PATH, timeout=60)
    if DB_PATH in _SCHEMA_OK:
        return c
    with _SCHEMA_LOCK:
        if DB_PATH not in _SCHEMA_OK:
            db_schema(c)
            _SCHEMA_OK.add(DB_PATH)
    return c


def db_schema(c):
    """The tables, made once a database. Under a lock, and marked made only once they are: on a fresh
    install the first threads open the database together, and one must not read a table not made yet."""
    c.execute("PRAGMA auto_vacuum=INCREMENTAL")   # takes hold only on a new, empty database (db_incremental)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS seen(url TEXT PRIMARY KEY, ts REAL, ok INT);
    CREATE TABLE IF NOT EXISTS articles(
      id TEXT PRIMARY KEY, url TEXT UNIQUE, source TEXT, title TEXT, descr TEXT,
      lede TEXT, body TEXT, section TEXT, published REAL, fetched REAL, est INT);
    CREATE INDEX IF NOT EXISTS ix_pub ON articles(published);
    CREATE TABLE IF NOT EXISTS briefs(id TEXT PRIMARY KEY, kind TEXT, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS candidates(domain TEXT PRIMARY KEY, hits INT, sources TEXT,
      first REAL, status TEXT, checked REAL);
    CREATE TABLE IF NOT EXISTS wire(id TEXT PRIMARY KEY, url TEXT, ts REAL, kind TEXT, data TEXT);
    CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, title TEXT, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS scbriefs(id TEXT PRIMARY KEY, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS shortlinks(url TEXT PRIMARY KEY, short TEXT, ts REAL);
    CREATE TABLE IF NOT EXISTS handoffs(id TEXT PRIMARY KEY, kind TEXT, start REAL, end REAL, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS traces(id TEXT PRIMARY KEY, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS boards(owner TEXT PRIMARY KEY, updated REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS board_snaps(id TEXT PRIMARY KEY, owner TEXT, made REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS part_snaps(id TEXT PRIMARY KEY, owner TEXT, part TEXT, made REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, owner TEXT, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS reports_p(id TEXT PRIMARY KEY, owner TEXT, created REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY, theater TEXT, kind TEXT, lat REAL, lon REAL, ts REAL, headline TEXT, url TEXT, place TEXT, src TEXT);
    CREATE INDEX IF NOT EXISTS ix_inc ON incidents(theater, ts);
    CREATE TABLE IF NOT EXISTS entity_docs(entity TEXT, url TEXT, published REAL, data TEXT, PRIMARY KEY(entity, url));
    CREATE TABLE IF NOT EXISTS entity_posts(entity TEXT, url TEXT, published REAL, kind TEXT, data TEXT, PRIMARY KEY(entity, url));
    CREATE TABLE IF NOT EXISTS entity_records(entity TEXT, rid TEXT, src TEXT, at REAL, data TEXT, PRIMARY KEY(entity, rid));
    CREATE TABLE IF NOT EXISTS entity_checks(entity TEXT, rid TEXT, src TEXT, at REAL, data TEXT, PRIMARY KEY(entity, rid));
    CREATE TABLE IF NOT EXISTS trace_docs(trace TEXT, url TEXT, published REAL, data TEXT, PRIMARY KEY(trace, url));
    CREATE TABLE IF NOT EXISTS trace_versions(trace TEXT, url TEXT, at REAL, data BLOB, PRIMARY KEY(trace, url, at));
    CREATE TABLE IF NOT EXISTS battle(theater TEXT, eid TEXT, ts REAL, data TEXT, PRIMARY KEY(theater, eid));
    CREATE INDEX IF NOT EXISTS ix_battle_ts ON battle(ts);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, name TEXT, status TEXT,
      summary TEXT, detail TEXT, secs REAL, bytes INT, meta TEXT, n INT DEFAULT 1);
    CREATE INDEX IF NOT EXISTS ix_ev_ts ON events(ts);
    CREATE TABLE IF NOT EXISTS netlog(t REAL, feat TEXT, site TEXT, method TEXT, status INT, ok INT, down INT, up INT,
      url TEXT, fields TEXT, err TEXT, ms INT);
    CREATE INDEX IF NOT EXISTS ix_net_t ON netlog(t);
    CREATE TABLE IF NOT EXISTS refusals(t REAL, site TEXT, kind TEXT, vendor TEXT, code TEXT, via TEXT);
    CREATE INDEX IF NOT EXISTS ix_ref_t ON refusals(t);
    CREATE TABLE IF NOT EXISTS conns(id TEXT PRIMARY KEY, device TEXT, host INT, ip TEXT, mac TEXT, rdns TEXT, ua TEXT,
      start REAL, last REAL, end REAL, why TEXT, pages INT DEFAULT 0, actions INT DEFAULT 0, buttons INT DEFAULT 0);
    CREATE INDEX IF NOT EXISTS ix_conns_start ON conns(start);
    CREATE TABLE IF NOT EXISTS conn_events(id INTEGER PRIMARY KEY, conn TEXT, ts REAL, kind TEXT, what TEXT, detail TEXT);
    CREATE INDEX IF NOT EXISTS ix_conn_ev ON conn_events(conn, ts);
    """)
    cols = {r[1] for r in c.execute("PRAGMA table_info(articles)")}
    if "tier" not in cols:
        c.execute("ALTER TABLE articles ADD COLUMN tier INT DEFAULT 1")
    if "extra" not in cols:
        c.execute("ALTER TABLE articles ADD COLUMN extra TEXT")
    if "image" not in cols:
        c.execute("ALTER TABLE articles ADD COLUMN image TEXT")
    if "ms" not in {r[1] for r in c.execute("PRAGMA table_info(netlog)")}:
        c.execute("ALTER TABLE netlog ADD COLUMN ms INT")      # how long each request took, for slowdowns
    return c


# A view that reads the same settings hundreds of times (Data use: 1,100 reads, half its time) wraps itself in
# kv_memo(): within it, each setting is read from the database once on this thread. A write clears it.
_KV_MEMO = threading.local()


class kv_memo:
    def __enter__(self):
        self.outer = getattr(_KV_MEMO, "d", None)
        if self.outer is None:
            _KV_MEMO.d = {}
        return self

    def __exit__(self, *a):
        if self.outer is None:
            _KV_MEMO.d = None
        return False


def kv_set(k, v):
    if getattr(_KV_MEMO, "d", None):
        _KV_MEMO.d.clear()
    c = db()
    try:
        with c:
            c.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))
    finally:
        c.close()   # settings are read and written everywhere, often in loops: never left for the collector


def kv_get(k, default=None):
    memo = getattr(_KV_MEMO, "d", None)
    if memo is not None and k in memo:
        r = memo[k]
    else:
        c = db()
        try:
            r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        finally:
            c.close()
        if memo is not None:
            memo[k] = r
    return json.loads(r[0]) if r else default


# ---- Source families (acceptance packs): each can be turned off on its pack (Tests page), and then nothing of
# it is read, on schedule or pressed, until it is turned on again. What was read before stays.
FAMILY_OFF = "Turned off on its acceptance pack (Tests page, Acceptance). Turn it on there to read it again."


def family_on(fid):
    return fid not in set(kv_get("families_off", []) or [])


# ---- Quarantine. Figures read out of news text by word patterns were summed and
# mapped like a dataset: one clash counted twice, Nigeria's dead under Haiti, a threat mapped as a strike. Until each
# kind passes the audit's checks again, it is withheld everywhere it would be shown: the place says so, and the event
# lists with their reports stay. The kinds lifted are kept under the "quarantine_lifted" setting.
QUARANTINE = {
    "tolls": "Dead, hurt and other figures read from news reports are withheld while the 22 Nov audit's fixes are made: "
             "the same incident was counted more than once.",
    "attacks": "Attack markers placed from news reports are withheld while the 22 Nov audit's fixes are made: threats "
               "and warnings were mapped as strikes, and places outside the country were drawn on its map.",
}


QUARANTINE_LIFT = set()   # kinds lifted in code (the tests lift both to test the readings themselves)


def withheld(kind):
    """Why a kind of figure is withheld now, or "" when it is shown."""
    if kind not in QUARANTINE or kind in QUARANTINE_LIFT:
        return ""
    try:
        lifted = kv_get("quarantine_lifted", []) or []
    except Exception:
        lifted = []
    return "" if kind in lifted else QUARANTINE[kind]


def quarantine_view():
    """{kinds: [{kind, why, withheld}]} for the Tests page."""
    return {"kinds": [{"kind": k, "why": v, "withheld": bool(withheld(k))} for k, v in QUARANTINE.items()]}


def quarantine_set(kind, lift):
    """Lift a kind of figure out of the quarantine, or withhold it again."""
    if kind not in QUARANTINE:
        raise ValueError("No such kind.")
    have = set(kv_get("quarantine_lifted", []) or [])
    have = have | {kind} if lift else have - {kind}
    kv_set("quarantine_lifted", sorted(have))
    log(f"quarantine: {kind} {'lifted' if lift else 'withheld again'}")
    return quarantine_view()


def save_articles(c, arts, replace=False):
    rows = []
    for a in arts:
        a.setdefault("tier", 1)
        a.setdefault("extra", None)
        if isinstance(a["extra"], dict):
            a["extra"] = json.dumps(a["extra"])
        rows.append(tuple(a.get(k) for k in ART_COLS))
    verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
    c.executemany(f"{verb} INTO articles({','.join(ART_COLS)}) VALUES({','.join('?' * len(ART_COLS))})",
                  rows)
    if FP["hook"] and arts:
        try:
            FP["hook"](arts)
        except Exception as e:
            log(f"fingerprints: {e}")


SRC_RUNS = 30   # the last runs each source's success rate counts


def merge_health(updates):
    """Each source's last run, and a mark for it among its last SRC_RUNS ("1" reached, "0" not). A run is
    counted once, by when it ran, however often the crawl saves the runs so far."""
    h = kv_get("health", {})
    for name, u in updates.items():
        old = h.get(name) or {}
        runs, at, ok_at = old.get("runs", ""), old.get("runs_at"), old.get("ok_at")
        if u.get("at") and u.get("at") != at and not u.get("capped"):
            reached = bool(u.get("new") or u.get("headlines") or u.get("found") or u.get("fetched") or (u.get("seeds_ok") and not u.get("walled")))
            runs, at = (runs + ("1" if reached else "0"))[-SRC_RUNS:], u["at"]
            if reached:
                ok_at = u["at"]    # the last run that reached it, kept apart from the last one tried
        h[name] = dict(u, runs=runs, runs_at=at, ok_at=ok_at)
    kv_set("health", h)


# ================================================================ network log
# Every request Piquet sends: when, to which site, for which feature, its status and the bytes each way, kept
# NET_KEEP_DAYS and at most NET_MAX_ROWS rows. A request that carries something out (a body, a key, a login)
# is an upload and lists the fields it sent, never their values. Mail goes out past urllib and is noted by hand.
NET_KEEP_DAYS, NET_MAX_ROWS = 7, 200_000
NET_BUF, NET_LOCK, _NET_PRUNE = [], threading.Lock(), {"at": 0.0}
NET_PLAIN_HEADERS = {"user-agent", "accept", "accept-encoding", "accept-language", "content-type", "content-length", "connection",
                     "host", "referer", "origin", "cache-control", "pragma", "if-none-match", "if-modified-since", "range", "dnt",
                     "upgrade-insecure-requests", "x-piquet"}
NET_KEY_PARAMS = re.compile(r"(?i)^(api_?key|key|token|access_token|apikey|auth|password|secret)$")


def upload_fields(sent, sent_n, headers, url, method="GET"):
    """What a request carries out besides asking for a page, as names only: "Title, Priority; body 2.1 KB";
    "" for a plain request."""
    out, hidden = [], []
    for k in (headers or {}):
        if k.lower() in SECRET_HEADERS:
            hidden.append(k)
        elif k.lower() not in NET_PLAIN_HEADERS:
            out.append(k)
    q = parse_qs(urlparse(url).query, keep_blank_values=True)
    keys = [k for k in q if NET_KEY_PARAMS.match(k)]
    body = []
    if sent:
        try:
            j = json.loads(sent)
            body = list(j)[:20] if isinstance(j, dict) else []
        except ValueError:
            if re.fullmatch(r"[\w.%+\-\[\]]+=[^&]*(?:&[\w.%+\-\[\]]+=[^&]*)*", sent.strip()):
                body = list(parse_qs(sent, keep_blank_values=True))[:20]
    if not (out or hidden or keys or sent_n or method not in ("GET", "HEAD")):
        return ""
    parts = [", ".join(out + body + [f"{k} (hidden)" for k in hidden + keys])] if out or body or hidden or keys else []
    if sent_n:
        parts.append(f"body {sent_n / 1024:.1f} KB" if sent_n >= 1024 else f"body {sent_n} bytes")
    return "; ".join(p for p in parts if p) or method


def net_note(e, feat=None):
    """One request, as the network log keeps it."""
    url = e.get("final") or e.get("url") or ""
    try:
        k = feat or who()
        f = (PULL["name"] or "pull") if k == "pull" else k
    except Exception:
        f = feat or "other"
    row = (e.get("t") or time.time(), f, e.get("site") or host_of(url) or "", e.get("method") or "GET", e.get("status"),
           1 if e.get("ok") else 0, int(e.get("bytes") or 0), int(e.get("up") or 0), str(url)[:500],
           e.get("fields") if "fields" in e else upload_fields(e.get("sent"), e.get("sent_n") or 0, e.get("req"), url, e.get("method") or "GET"),
           str(e.get("err") or "")[:200], int(e["ms"]) if isinstance(e.get("ms"), (int, float)) else None)
    with NET_LOCK:
        NET_BUF.append(row)


def net_flush():
    """Writes what was noted since the last flush, and once an hour drops what is past keeping."""
    with NET_LOCK:
        rows = NET_BUF[:]
        NET_BUF.clear()
    try:
        c = db()
        with c:
            if rows:
                c.executemany("INSERT INTO netlog VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            if time.time() - _NET_PRUNE["at"] > 3600:
                _NET_PRUNE["at"] = time.time()
                c.execute("DELETE FROM netlog WHERE t < ?", (time.time() - NET_KEEP_DAYS * 86400,))
                n = c.execute("SELECT COUNT(*) FROM netlog").fetchone()[0]
                if n > NET_MAX_ROWS:
                    c.execute("DELETE FROM netlog WHERE rowid IN (SELECT rowid FROM netlog ORDER BY t LIMIT ?)", (n - NET_MAX_ROWS,))
    except sqlite3.Error:
        with NET_LOCK:
            NET_BUF[:0] = rows[-5000:]


NET_COLS = ("t", "feat", "site", "method", "status", "ok", "down", "up", "url", "fields", "err", "ms")


def net_query(feat="", site="", show="", q="", before=None, limit=200, days=NET_KEEP_DAYS):
    """Rows of the network log, newest first. show: "up" for uploads, "fail" for failures."""
    net_flush()
    w, a = ["t >= ?"], [time.time() - max(1, min(NET_KEEP_DAYS, days)) * 86400]
    if before:
        w.append("t < ?")
        a.append(float(before))
    if feat:
        w.append("feat = ?")
        a.append(feat)
    if site:
        w.append("site LIKE ?")
        a.append(f"%{site.lower()}%")
    if show == "up":
        w.append("fields != ''")
    elif show == "fail":
        w.append("ok = 0")
    if q:
        w.append("(url LIKE ? OR fields LIKE ? OR err LIKE ?)")
        a += [f"%{q}%"] * 3
    sql = "SELECT * FROM netlog WHERE " + " AND ".join(w) + " ORDER BY t DESC"
    rows = db().execute(sql + (" LIMIT ?" if limit else ""), (*a, limit + 1) if limit else a).fetchall()
    out = [dict(zip(NET_COLS, r)) for r in rows]
    return out[:limit] if limit else out, bool(limit) and len(out) > limit




def net_csv(feat="", site="", show="", q=""):
    rows, _ = net_query(feat, site, show, q, limit=0)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "feature", "site", "method", "status", "ok", "bytes down", "bytes up", "address", "sent", "error"])
    for r in rows:
        w.writerow([datetime.fromtimestamp(r["t"], TZ).isoformat(timespec="seconds"), r["feat"], r["site"], r["method"], r["status"] or "",
                    "yes" if r["ok"] else "no", r["down"], r["up"], r["url"], r["fields"], r["err"]])
    return buf.getvalue()


# ================================================================ fetching

def private_host(host):
    """True for localhost and private, loopback or link-local IP literals: the router, this
    machine and the rest of the home network. The crawler never fetches those."""
    host = host.strip("[]").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    # 100.64.0.0/10 is carrier-grade NAT and Tailscale's own range: the host's other devices, not the open web.
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified or ip in CGNAT


CGNAT = ipaddress.ip_network("100.64.0.0/10")


def private_target(host):
    """True when a host is private by its name or by what it resolves to, so 2130706433 and a public
    name pointing at 127.0.0.1 are caught too. A name that does not resolve fails on its own."""
    if private_host(host):
        return True
    try:
        return any(private_host(x[4][0].split("%")[0]) for x in socket.getaddrinfo(host, None))
    except (OSError, UnicodeError, ValueError):
        return False


class Redirects(HTTPRedirectHandler):
    """Python 3.10 does not follow 308. Treat it like 301. Never follow a redirect into the home network."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if private_target(urlparse(newurl).hostname or ""):
            raise HTTPError(newurl, 403, "Redirect to a private address refused", headers, fp)
        # The hop is a request of its own: its connection, headers and the short reply.
        meter(wire_bytes(req.full_url, 700, head_bytes(headers) + 300), None, req.full_url)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

    def http_error_308(self, req, fp, code, msg, headers):
        return self.http_error_301(req, fp, 301, msg, headers)


class PullStopped(Exception):
    """Stop was pressed on the running pull."""


class TopicSkipped(PullStopped):
    """Skip was pressed on the topic a Topics pull is on. The pull goes on to the next one."""


# The running pull, for the activity panel and its Stop and Skip buttons. Stop takes effect at the
# pull's next request, page, search or wait: in its own thread and the worker pools it starts.
PULL = {"name": "", "thread": None, "since": 0.0, "topic": "", "stop": False, "skip": "", "wait": None}


# Background jobs outside the pull (filling the past) stop the same way: a thread registers a check that
# returns why it should stop ("" to go on), and its next request or wait raises PullStopped with that reason.
STOP_CHECKS = {}


def pull_check():
    chk = STOP_CHECKS.get(threading.get_ident())
    if chk:
        why = chk()
        if why:
            raise PullStopped(why)
    active = PULL["name"] and PULL["name"] != "purge"
    if not (active and standby() or PULL["stop"] or PULL["skip"]):
        return
    t = threading.current_thread()
    if t.ident != PULL["thread"] and not t.name.startswith("ThreadPoolExecutor"):
        return
    if active and standby():
        raise PullStopped(f"Stopped: {APP} went on standby")
    if PULL["stop"]:
        raise PullStopped("Stopped by you")
    if PULL["skip"] and PULL["skip"] == PULL["topic"]:
        raise TopicSkipped(f"Topic {PULL['topic']} skipped by you")


def pull_sleep(secs, why=""):
    """time.sleep that a Stop ends early. With why, the activity panel shows the wait counting down."""
    end = time.time() + secs
    mine = threading.get_ident() == PULL["thread"]
    if why and secs >= 2:
        traffic_note("wait", f"Waiting {secs:.0f}s: {why}")
        if mine:
            PULL["wait"] = {"until": end, "why": why}
    try:
        while True:
            pull_check()
            left = end - time.time()
            if left <= 0:
                return
            time.sleep(min(1.0, left))
    finally:
        if mine:
            PULL["wait"] = None


SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "proxy-authorization", "x-api-key", "x-ucdp-access-token"}


def mark_data(**kw):
    """A map mark's details for the card a tap opens on screen (maps.js), as a data-j attribute: k what it is,
    h its headline or name, d date, p place, n a count, x more, s source, u address, ev an event, th a theater.
    Empty values are left out."""
    return ' data-j="' + html.escape(json.dumps({k: v for k, v in kw.items() if v not in (None, "")}, ensure_ascii=False), quote=True) + '"'


STACK_FILL, STACK_BADGE = "#2E3A4B", "#F2B705"


def stack_svg(x, y, n, plain=False):
    """The stack icon: three squares layered, the count in a badge at its top right. Centred on (x, y), drawn at
    a readable size at any zoom (piquet.css scales it by --tk round its centre). plain: a lighter front square,
    for marks placed only at their country (place not named). maps.js draws the same icon (mzStackSvg)."""
    t = f"{n:,}" if n < 10000 else f"{n // 1000}k"
    r = 4.4 + 1.5 * max(0, len(t) - 1)
    sq = lambda dx, dy, fill, stroke: (f'<rect x="{x - 4.5 + dx:.1f}" y="{y - 4.5 + dy:.1f}" width="9" height="9" rx="1.4" '
                                       f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>')
    front = sq(0, 0, "#FFFFFF", STACK_FILL) if plain else sq(0, 0, STACK_FILL, "#FFFFFF")
    return (f'<g class="stk" style="transform-origin:{x:.1f}px {y:.1f}px">' + sq(3, -3, "#7D8899", "#FFFFFF") + sq(1.5, -1.5, "#55617A", "#FFFFFF") + front
            + f'<rect x="{x + 6.2 - r:.1f}" y="{y - 11.6:.1f}" width="{2 * r:.1f}" height="8.8" rx="4.4" fill="{STACK_BADGE}" stroke="#17202C" stroke-width=".8"/>'
            + f'<text class="stkn" x="{x + 6.2:.1f}" y="{y - 5:.1f}" text-anchor="middle" style="font:700 6.6px system-ui,sans-serif;fill:#17202C">{t}</text></g>')


def stack_mark(x, y, n, label, items, cls="", mk="", more=0, plain=False):
    """Several marks at one place as one stack icon: a tap lists them all (maps.js), items being each mark's
    details as mark_data takes them. data-n carries the whole count, so a stack the screen makes adds it up."""
    jd = {"k": label, "L": items}
    if more:
        jd["x"] = f"and {more:,} more"
    j = ' data-j="' + html.escape(json.dumps(jd, ensure_ascii=False), quote=True) + '"'
    mk_ = f' data-mk="{html.escape(mk, quote=True)}"' if mk else ""
    return (f'<g class="mzbadge mzstack{" " + cls if cls else ""}" data-n="{n}"{mk_}{j}><title>{html.escape(label)}</title>'
            + stack_svg(x, y, n, plain) + '</g>')


NTFY = "https://ntfy.sh"  # ntfy's public server; the activity panel shortens its topics


def masked_url(url):
    """ntfy topics are the only key to a dossier, so the activity panel shows their start only."""
    u = urlparse(url)
    if "ntfy" not in u.netloc and u.netloc != urlparse(NTFY).netloc:
        return url
    path = re.sub(r"[\w-]{16,}", lambda m: m.group(0)[:10] + "…", u.path)
    return urlunparse(u._replace(path=path, query=re.sub(r"[\w-]{16,}", lambda m: m.group(0)[:10] + "…", u.query)))


def _headers(h):
    return {k: ("(hidden)" if k.lower() in SECRET_HEADERS else v) for k, v in (h.items() if h else [])}


class _LoggedReply:
    """A reply that notes what was read from it in the activity panel once it is closed."""

    def __init__(self, r, e, url="", out=0):
        self._r, self._e, self._parts, self._got, self._done = r, e, [], 0, False
        self._url, self._out = url, out

    def __getattr__(self, k):
        return getattr(self._r, k)

    def _keep(self, b):
        room = TRAFFIC_CFG["body_kb"] * 1024 - self._got
        if room > 0:
            self._parts.append(b[:room])
        self._got += len(b)
        return b

    def read(self, n=-1):
        return self._keep(self._r.read() if n is None or n < 0 else self._r.read(n))

    def readline(self, *a):
        return self._keep(self._r.readline(*a))

    def __iter__(self):
        return iter(self.readline, b"")

    def close(self, err=None):
        if not self._done:
            self._done = True
            meter(wire_bytes(self._url, self._out, head_bytes(self._r.headers) + self._got), url=self._url)
            e = self._e
            e.update(ms=round((time.time() - e.pop("_t0")) * 1000), bytes=self._got,
                     truncated=self._got > TRAFFIC_CFG["body_kb"] * 1024)
            if err:
                e.update(ok=False, err=err)
            traffic_add(e, b"".join(self._parts))
        self._r.close()

    def __enter__(self):
        return self

    def __exit__(self, typ, val, tb):
        self.close(f"{typ.__name__}: {val}" if typ else None)

    def __del__(self):
        # A reply dropped without close still counts what it cost.
        try:
            self.close()
        except Exception:
            pass


class LoggedOpener:
    """OPENER: every request goes out through here, so each one, with its reply, is in the activity panel."""

    def __init__(self, inner):
        self.inner = inner

    def open(self, req, data=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT):
        pull_check()
        if isinstance(req, str):
            req = Request(req)
        why = standby_refuses(req.full_url)
        if why:
            traffic_refused(req.full_url, why)
            raise PullStopped(why)
        sent = req.data if isinstance(req.data, (bytes, bytearray)) else b""
        # The request line and headers, with the few urllib adds (Host, Connection, Content-Length), and any body.
        out = len(req.get_method()) + len(req.full_url) + 140 + head_bytes(dict(req.header_items())) + len(sent)
        e = {"kind": "http", "method": req.get_method(), "url": masked_url(req.full_url), "during": STATE.get("busy", ""),
             "thread": threading.current_thread().name, "req": _headers(dict(req.header_items())),
             "sent": sent[:4000].decode("utf-8", "replace") if sent else "", "up": out, "sent_n": len(sent), "_t0": time.time()}
        try:
            r = self.inner.open(req, data, timeout)
        except HTTPError as x:
            body = b""
            try:
                body = x.read(TRAFFIC_CFG["body_kb"] * 1024)
                # Read once here, so whoever catches it can still read it.
                x.fp = x.file = io.BytesIO(body)
            except Exception:
                pass
            meter(wire_bytes(req.full_url, out, head_bytes(x.headers) + len(body)), url=req.full_url)
            e.update(status=x.code, ok=False, err=f"HTTP {x.code} {x.reason}", resp=_headers(x.headers),
                     final=masked_url(x.geturl() or req.full_url), ms=round((time.time() - e.pop("_t0")) * 1000), bytes=len(body))
            traffic_add(e, body)
            raise
        except Exception as x:
            # No reply: the connection attempt, and for a timeout the request too, still went out.
            meter(TCP_BYTES + (out if isinstance(x, (TimeoutError, socket.timeout)) else 0), None, req.full_url)
            e.update(ok=False, err=f"{type(x).__name__}: {x}", ms=round((time.time() - e.pop("_t0")) * 1000))
            traffic_add(e)
            raise
        e.update(status=r.status, ok=200 <= r.status < 400, final=masked_url(r.geturl()), resp=_headers(r.headers),
                 ctype=r.headers.get("Content-Type") or "", enc=r.headers.get("Content-Encoding") or "")
        return _LoggedReply(r, e, req.full_url, out)


def standby_refuses(url):
    """Stop means nothing leaves the Pi: on standby every outside request is held, from any thread (background
    loops, workers, pushes), not only the named pull. Allowed: what a person asks for on a page right now (the
    web server's request threads) and addresses on this machine or the home network (a local LLM, a local ntfy)."""
    if not standby():
        return ""
    if "process_request_thread" in threading.current_thread().name:
        return ""
    try:
        # By name only: no DNS lookup goes out on standby to decide it.
        if private_host(urlparse(url).hostname or ""):
            return ""
    except Exception:
        pass
    return f"Stopped: {APP} is on standby"


def traffic_refused(url, why):
    """A request Piquet held back itself (a cap, a cooldown, the home network): noted, never sent."""
    traffic_add({"kind": "http", "method": "GET", "url": masked_url(url), "ok": False, "status": None,
                 "err": f"Not sent: {why}", "during": STATE.get("busy", ""), "thread": threading.current_thread().name})


def logged_call(req, timeout=30, opener=None, limit=None, feat=None):
    """A request that cannot go through OPENER (its own opener, a HEAD before a pull, a post to the person's own
    account) still goes in the network log and the meter. (body, headers); HTTPError and the rest are raised
    as they came, the body unread, so the caller can still read an error's answer."""
    sent = req.data if isinstance(req.data, (bytes, bytearray)) else b""
    out = len(req.get_method()) + len(req.full_url) + 140 + head_bytes(dict(req.header_items())) + len(sent)
    e = {"kind": "http", "method": req.get_method(), "url": masked_url(req.full_url), "during": STATE.get("busy", ""),
         "thread": threading.current_thread().name, "req": _headers(dict(req.header_items())),
         "sent": sent[:4000].decode("utf-8", "replace") if sent else "", "up": out, "sent_n": len(sent)}
    t0 = time.time()
    try:
        with (opener or build_opener()).open(req, timeout=timeout) as r:
            body = r.read(limit) if limit else r.read()
            e.update(status=r.status, ok=200 <= r.status < 400, bytes=len(body))
            meter(wire_bytes(req.full_url, out, head_bytes(r.headers) + len(body)), url=req.full_url)
            return body, r.headers
    except HTTPError as x:
        e.update(status=x.code, ok=False, err=f"HTTP {x.code} {x.reason}")
        meter(TCP_BYTES + out, None, req.full_url)
        raise
    except Exception as x:
        e.update(ok=False, err=f"{type(x).__name__}: {x}"[:200])
        meter(TCP_BYTES, None, req.full_url)
        raise
    finally:
        e["ms"] = round((time.time() - t0) * 1000)
        if feat:
            with counted_as(feat):
                traffic_add(e)
        else:
            traffic_add(e)


OPENER = LoggedOpener(build_opener(HTTPCookieProcessor(CookieJar()), Redirects()))
HEADERS = {
    "User-Agent": CFG["user_agent"],
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Cache-Control": "no-cache",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "sec-ch-ua": '"Chromium";v="128", "Not;A=Brand";v="24", "Google Chrome";v="128"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}
# Bot walls differ by site. On 401 or 403, try the next profile and remember what worked per host.
PROFILES = [HEADERS, {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 "
                  "(KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
}, {
    "User-Agent": CFG["user_agent"],
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
}]
HOST_PROFILE = {}
# Named crawling, the default: Piquet names itself to every site and never retries a refusal as another
# browser or opens a refusing site in Chrome. "browser" (Settings, Crawling) presents itself as Chrome or
# Safari and reaches more sites. Either way robots.txt is not read: Piquet is a personal reader.
CRAWL_IDENTITIES = {"honest": "Named: Piquet names itself",
                    "browser": "As a browser: reach more sites"}


def crawl_honest():
    return CFG.get("crawl_identity", "honest") != "browser"


def honest_headers():
    return {"User-Agent": f"{APP}/{VERSION.get('commit') or '1'} (self-hosted news reader; +{CFG.get('project_url', 'https://github.com/WhoSurveils/PIQUET')})",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"}


def iri(url):
    """Percent-encode non-ASCII paths (Arabic slugs and the like) so urllib can send them."""
    if url.isascii():
        return url
    p = urlparse(url)
    host = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode()
    return urlunparse((p.scheme, host, quote(p.path, safe="/%:@!$&'()*+,;=-._~"),
                       p.params, quote(p.query, safe="=&%+"), ""))


# Network manners. A site that answers 429 (too many requests) or 503 is left alone for as long
# as its Retry-After asks (5 minutes to an hour), so no host is hammered and this address never
# lands on a block list. NET_SLOTS caps open connections across every pull, so the router's
# connection table and the line stay clear for everything else in the house.
# Your address's reputation. A host your ISP has flagged is never asked at all (ip_guard_block in config, plus the
# ones below). A host that shows Chrome a bot check is left alone by Chrome for CHROME_REFUSED_DAYS: asking again every
# few hours is what gets an address marked as a bot. Both are kept across restarts.
IP_GUARD_BLOCK = ("missileer.watch",)
CHROME_REFUSED_DAYS = 7


def ip_flagged(host):
    """True for a host the user's ISP has flagged (or one under it), or one a malware blocklist names: never fetched,
    by any route. The blocklist answer is looked up once a domain (dns_flagged) and kept."""
    h = (host or "").lower().split(":")[0]
    if any(h == b or h.endswith("." + b) for b in tuple(CFG.get("ip_guard_block") or ()) + IP_GUARD_BLOCK):
        return True
    return bool(dns_flagged(h))


# A domain on a malware blocklist is what ISPs' and routers' security filters block and flag, so Piquet never asks one.
# Before the first request to a domain, Cloudflare's malware-blocking resolver (1.1.1.2, asked over DNS-over-HTTPS) is
# asked once: a blocked name answers 0.0.0.0. The answer is kept DNS_FLAG_DAYS, and a failed lookup is not held
# against the domain. Only the name goes out, never the page. ip_guard_dns: false in config turns it off.
DNS_FLAG_DOH = "https://security.cloudflare-dns.com/dns-query"
DNS_FLAG_DAYS = 30
_DNS_FLAG = {}
DNS_FLAG_LOCK = threading.Lock()


def dns_flag_base(h):
    """The registered domain a blocklist rates (news.example.co.uk -> example.co.uk), so one lookup covers its hosts."""
    parts = h.split(".")
    return ".".join(parts[-3:]) if len(parts) > 2 and parts[-2] in SLD else ".".join(parts[-2:])


def dns_flagged(host, lookup=True):
    """'Cloudflare malware blocklist' when the domain is on it, else ''. Cached; lookup=False only reads the cache."""
    if not CFG.get("ip_guard_dns", True):
        return ""
    h = (host or "").lower().split(":")[0].strip(".")
    if not h or "." not in h or h.replace(".", "").isdigit():
        return ""
    d = dns_flag_base(h)
    now = time.time()
    with DNS_FLAG_LOCK:
        if not _DNS_FLAG:
            _DNS_FLAG.update(kv_get("dns_flags") or {})
        hit = _DNS_FLAG.get(d)
    if hit and hit.get("until", 0) > now:
        return hit.get("why", "")
    if not lookup:
        return ""
    why = ""
    if standby_refuses(DNS_FLAG_DOH):
        return ""
    try:
        req = Request(f"{DNS_FLAG_DOH}?name={quote(d)}&type=A", headers={"Accept": "application/dns-json"})
        raw, _ = logged_call(req, 5, limit=20000, feat="other")
        ans = json.loads(raw.decode("utf-8", "replace"))
        if any(a.get("data") == "0.0.0.0" for a in ans.get("Answer") or []):
            why = "Cloudflare malware blocklist"
        until = now + DNS_FLAG_DAYS * 86400
    except Exception:
        until = now + 3600                                             # not reached: ask again in an hour, never block on it
    with DNS_FLAG_LOCK:
        _DNS_FLAG[d] = {"why": why, "until": until, "at": now}
        if why or until > now + 7200:
            kv_set("dns_flags", {k: v for k, v in _DNS_FLAG.items() if v.get("until", 0) > now})
    if why:
        record("system", "ip guard", "ok", f"{d} is on {why}: Piquet never fetches it")
    return why


def chrome_refused(host):
    """The time Chrome may try this host again after it showed a bot check, or 0."""
    until = (kv_get("chrome_refused") or {}).get((host or "").lower(), {}).get("until", 0)
    return until if until > time.time() else 0


def chrome_refused_mark(host, why):
    d = {k: v for k, v in (kv_get("chrome_refused") or {}).items() if v.get("until", 0) > time.time()}
    d[(host or "").lower()] = {"until": time.time() + CHROME_REFUSED_DAYS * 86400, "why": why[:120], "at": time.time()}
    kv_set("chrome_refused", d)
    record("system", "ip guard", "ok", f"Chrome leaves {host} alone for {CHROME_REFUSED_DAYS} days: {why[:120]}")


def ip_guard_view():
    """What protects the address now: the flagged hosts and the hosts Chrome is leaving alone, with until when."""
    return {"flagged": list(tuple(CFG.get("ip_guard_block") or ()) + IP_GUARD_BLOCK) + sorted(k for k, v in (kv_get("dns_flags") or {}).items() if v.get("why") and v.get("until", 0) > time.time()),
            "chrome_refused": [{"host": h, **v} for h, v in sorted((kv_get("chrome_refused") or {}).items()) if v.get("until", 0) > time.time()],
            "days": CHROME_REFUSED_DAYS}


# An estimate of how sites and networks see this address, from Piquet's own replies (netlog) over the last day: how
# often sites answered 403, showed a bot check, asked for a pause (429/503) or dropped the connection, and how many
# different sites did it. Many sites refusing at once points at the address, not at one site's rules. It is only an
# estimate: no site or ISP publishes how it rates an address.
# Sharpened (a Pi read 77 with -20 for bot checks from 40 sites that challenge every crawler, every day):
# - a site that refused the same way on IPR_ROUTINE_DAYS different days of the IPR_HISTORY_DAYS before is its own rule
#   and weighs like one; only a site that newly refuses counts against the address;
# - the last IPR_RECENT_H hours weigh full, the rest of the day half;
# - search and data services (IPR_API) refusing are a service's limit, counted apart, unless IPR_API_MANY refuse at once;
# - dropped connections are split by cause (a failed name lookup is the local network's, weighed half) and by hour;
# - slowdowns: a site answering at more than twice its own usual time (median, the week before) and over 1.5 s;
# - a range by how much traffic there was, a two-week trend and what moved since yesterday.
IPR_HOURS = 24
IPR_MIN = 30                   # fewer requests than this: too few to judge
IPR_DROP = re.compile(r"timed out|timeout|reset by peer|connection refused|unreachable|broken pipe|eof occurred|remote end closed"
                      r"|name or service not known|temporary failure in name resolution|nodename nor servname|getaddrinfo", re.I)
IPR_DNS = re.compile(r"name or service not known|temporary failure in name resolution|nodename nor servname|getaddrinfo", re.I)
IPR_CHECK = re.compile(r"bot check|challenge|captcha|just a moment|attention required", re.I)
IPR_HISTORY_DAYS, IPR_ROUTINE_DAYS, IPR_RECENT_H = 14, 2, 6
IPR_API = ("gdeltproject.org", "bing.com", "acleddata.com", "abuseipdb.com", "ioda.inetintel.cc.gatech.edu", "opensky-network.org",
           "celestrak.org", "earthdata.nasa.gov", "firms.modaps.eosdis.nasa.gov", "api.reliefweb.int", "ntfy.sh", "wormhole.app")
IPR_API_MANY = 3
IPR_SLOW_X, IPR_SLOW_MS, IPR_SLOW_MIN = 2.0, 1500, 5
_IPR_BASE = {"at": 0.0, "routine": {}, "usual_ms": {}}


def ipr_api(site):
    s = (site or "").lower()
    return next((d for d in IPR_API if s == d or s.endswith("." + d)), "")


def ipr_baseline(now, lo):
    """({(site, kind)} that refused on IPR_ROUTINE_DAYS days or more of the fortnight before, {site: usual ms}), worked
    out once an hour: the estimate runs every minute on a Pi."""
    if now - _IPR_BASE["at"] < 3600 and _IPR_BASE.get("lo", 0) <= lo:
        return _IPR_BASE["routine"], _IPR_BASE["usual_ms"]
    routine, usual = set(), {}
    try:
        c = db()
        for site, kind, days in c.execute(
                "SELECT site, kind, COUNT(DISTINCT CAST(t / 86400 AS INT)) FROM refusals WHERE t >= ? AND t < ? GROUP BY site, kind",
                (lo - IPR_HISTORY_DAYS * 86400, lo)):
            if days >= IPR_ROUTINE_DAYS:
                routine.add((site, kind))
        by = defaultdict(list)
        for site, ms in c.execute("SELECT site, ms FROM netlog WHERE t >= ? AND t < ? AND ok = 1 AND ms IS NOT NULL AND method != 'LOCAL'",
                                  (lo - 6 * 86400, lo)):
            by[site].append(ms)
        usual = {k: sorted(v)[len(v) // 2] for k, v in by.items() if len(v) >= IPR_SLOW_MIN}
    except sqlite3.Error:
        pass
    _IPR_BASE.update(at=now, lo=lo, routine=routine, usual_ms=usual)
    return routine, usual


def ip_reputation(now=None, hours=IPR_HOURS, keep=True):
    """{score 0-100, level, tone, range, confidence, reasons, counts, trend, moved, basis}: how sites and networks likely
    see this address, an estimate. Signals weigh by what they mean, as the vendors document them: an address ban
    (Cloudflare 1006/1007/1008/1106), a network flag (Google's unusual traffic) or AbuseIPDB's abuse confidence score
    point at the address itself and weigh most; new bot checks next, judged by how many different sites showed one; then
    requests to slow down and slower answers; a site's own rule (a plain 403, Cloudflare 1020, or a site that always
    refuses) weighs least; dropped connections, which is how a router or ISP cutting traffic shows, count apart.
    keep: note today's score for the trend (the minute watch does; a test passes False)."""
    now = now or time.time()
    lo = now - hours * 3600
    try:
        c = db()
        rows = c.execute("SELECT site, status, ok, err, t, ms FROM netlog WHERE t >= ? AND method != 'LOCAL'", (lo,)).fetchall()
        refs = c.execute("SELECT site, kind, vendor, code, t FROM refusals WHERE t >= ?", (lo,)).fetchall()
    except sqlite3.Error:
        rows, refs = [], []

    def local(h):
        h = str(h).split(":")[0].lower()
        if h in ("localhost",) or h.endswith((".local", ".lan", ".localdomain", ".home.arpa")) or "." not in h:
            return True
        try:
            return not ipaddress.ip_address(h).is_global
        except ValueError:
            return False
    rows = [r for r in rows if r[0] and not local(r[0])]
    refs = [r for r in refs if r[0] and not local(r[0])]
    routine, usual = ipr_baseline(now, lo)
    n, sites = len(rows), {r[0] for r in rows}
    wt = lambda t: 1.0 if t >= now - IPR_RECENT_H * 3600 else 0.5
    drops = [r for r in rows if r[1] in (None, 0) and IPR_DROP.search(str(r[3] or ""))]
    dns = [r for r in drops if IPR_DNS.search(str(r[3] or ""))]
    # Service limits apart from the rest; the rest split into new refusals and a site's usual ones.
    api = defaultdict(int)
    by, usual_by = defaultdict(list), defaultdict(list)
    for site, kind, vendor, code, t in refs:
        if ipr_api(site) and kind in ("rate", "site_rule", "challenge"):
            api[ipr_api(site)] += 1
            continue
        (usual_by if (site, kind) in routine and kind in ("challenge", "site_rule", "rate") else by)[kind].append((site, vendor, code, t))
    ss = lambda k, src=None: {x[0] for x in (src or by)[k]}
    wsites = lambda k: sum(max(wt(x[3]) for x in by[k] if x[0] == s_) for s_ in ss(k))   # each site once, at its latest weight
    held = len([v for v in (kv_get("chrome_refused") or {}).values() if v.get("until", 0) > now])
    ab = kv_get("abuseipdb_check") or {}
    ab = ab if ab.get("at", 0) > now - 3 * 86400 and ab.get("score") is not None else {}
    pct = lambda a, b: 100.0 * a / b if b else 0.0
    # Slower than usual: each site judged against its own week, with enough answers both times.
    today_ms = defaultdict(list)
    for r in rows:
        if r[2] and r[5] is not None:
            today_ms[r[0]].append(r[5])
    judged = {k: sorted(v)[len(v) // 2] for k, v in today_ms.items() if len(v) >= IPR_SLOW_MIN and k in usual}
    slow = sorted(((k, m, usual[k]) for k, m in judged.items() if m > IPR_SLOW_MS and m > IPR_SLOW_X * usual[k]), key=lambda x: -x[1] / max(1, x[2]))
    hours_of = Counter(datetime.fromtimestamp(r[4], TZ).hour for r in drops if r[4])
    top_hour = hours_of.most_common(1)[0] if hours_of else None
    counts = {"requests": n, "sites": len(sites), "hours": hours, "drops": len(drops), "drops_dns": len(dns), "chrome_held": held,
              **{k: len(by[k]) for k in REF_KINDS}, **{"sites_" + k: len(ss(k)) for k in REF_KINDS},
              "usual_refusals": sum(len(v) for v in usual_by.values()), "sites_usual": len(set().union(*[ss(k, usual_by) for k in list(usual_by)]) if usual_by else set()),
              "api_refusals": sum(api.values()), "api_services": len(api), "slow_sites": len(slow), "judged_sites": len(judged)}
    basis = [{"label": k, "url": u} for k, u in REF_DOCS.items()]
    if n < IPR_MIN and not ab:
        return {"score": None, "level": "Too little traffic", "tone": "off", "counts": counts, "estimate": True, "basis": basis,
                "reasons": [f"Only {n} requests in the last {hours} hours and no outside check; too few to judge."], "abuseipdb": None,
                "range": None, "confidence": "none", "trend": ipr_trend(), "moved": []}
    vend = lambda k: ", ".join(sorted({f"{v} {c_}".strip() for _, v, c_, _ in by[k] if v or c_})[:4])
    pl = lambda k, w: f"{k} {w}{'s' if k != 1 else ''}"
    pen = []   # (key, minus, text, doc)
    if ss("ip_ban"):
        pen.append(("ip_ban", min(45, 15 * len(ss("ip_ban"))), f"{pl(len(ss('ip_ban')), 'site')} banned this address outright ({vend('ip_ban')}: Cloudflare's codes for an IP address banned by the site)", "Cloudflare errors"))
    if by["network_flag"]:
        pen.append(("network_flag", 25, f"Google flagged unusual traffic from this network {pl(len(by['network_flag']), 'time')}", "Google unusual traffic"))
    if ab:
        pen.append(("abuseipdb", min(50, ab["score"] * 0.5), f"AbuseIPDB rates this address {ab['score']} of 100 for abuse confidence ({ab.get('reports', 0)} reports in 90 days, checked {datetime.fromtimestamp(ab['at']).strftime('%-d %b')})", "AbuseIPDB"))
    if ss("challenge"):
        pen.append(("challenge", min(20, pct(wsites("challenge"), len(sites)) * 0.8 + wsites("challenge") * 0.5),
                    f"{len(ss('challenge'))} of {len(sites)} sites showed a bot check that don't usually ({vend('challenge') or 'challenge pages'})", "Cloudflare challenge"))
    if usual_by:
        uc = counts["sites_usual"]
        pen.append(("usual", min(4, pct(uc, len(sites)) * 0.1), f"{pl(uc, 'site')} refused as they do every day (bot checks or crawler rules of their own): weighed lightly", ""))
    if held:
        pen.append(("chrome_held", min(5, held), f"Chrome is leaving {pl(held, 'site')} alone after bot checks", ""))
    if by["rate"]:
        pen.append(("rate", min(10, pct(sum(wt(x[3]) for x in by["rate"]), n) * 2), f"{pl(len(by['rate']), 'reply')} asked Piquet to slow down (429, 503 or Cloudflare 1015) from {pl(len(ss('rate')), 'site')}", ""))
    if api:
        many = len(api) >= IPR_API_MANY
        pen.append(("api", min(12, 4 * len(api)) if many else min(2, 0.5 * len(api)),
                    f"{pl(len(api), 'search or data service')} refused or limited Piquet ({', '.join(f'{k} {v}' for k, v in sorted(api.items(), key=lambda x: -x[1])[:4])})"
                    + (": several at once points at the address" if many else ": a service's own limit, weighed lightly"), ""))
    if ss("site_rule"):
        pen.append(("site_rule", min(10, pct(len(ss("site_rule")), len(sites)) * 0.3), f"{len(ss('site_rule'))} of {len(sites)} sites newly refuse crawlers by their own rules (403 or Cloudflare 1020)", "Cloudflare errors"))
    if slow:
        eg = ", ".join(f"{k} {m / 1000:.1f} s against {u / 1000:.1f} s" for k, m, u in slow[:3])
        pen.append(("slow", min(8, pct(len(slow), len(judged)) * 0.5), f"{len(slow)} of {len(judged)} sites answered at more than twice their usual time ({eg})", ""))
    if drops:
        eff = len(drops) - len(dns) * 0.5
        hour = f"; most at {top_hour[0]:02d}:00 ({top_hour[1]})" if top_hour and len(drops) >= 6 and top_hour[1] >= len(drops) / 3 else ""
        pen.append(("drops", min(15, pct(eff, n) * 2), f"{len(drops)} of {n} connections dropped or timed out ({pct(len(drops), n):.1f}%"
                    + (f", {len(dns)} failed name lookups, the local network's" if dns else "") + f"{hour}); a router or ISP cutting traffic shows this way", ""))
    score = max(0, round(100 - sum(p for _, p, _, _ in pen)))
    if ab and ab["score"] >= 25:
        score = min(score, 64)                                         # a public abuse rating this high: never better than At risk
    if ss("ip_ban") or by["network_flag"]:
        score = min(score, 84)                                         # an address-level block: never Good
    level, tone = (("Good", "ok") if score >= 85 else ("Fair", "warn") if score >= 65 else ("At risk", "risk") if score >= 40 else ("Poor", "bad"))
    margin = 3 if n >= 1000 else 6 if n >= 200 else 10
    conf = "high" if n >= 1000 else "medium" if n >= 200 else "low"
    rng = [max(0, score - margin), min(100, score + margin)]
    reasons = [{"key": k, "text": w, "minus": round(p), "doc": REF_DOCS.get(d, "")} for k, p, w, d in sorted(pen, key=lambda x: -x[1]) if p >= 0.5]
    if not reasons:
        reasons = [{"key": "none", "text": "No address bans, network flags, new bot checks, slowdowns or dropped connections worth counting.", "minus": 0, "doc": ""}]
    parts = {r["key"]: r["minus"] for r in reasons if r["minus"]}
    trend = ipr_trend(now, score, parts) if keep else ipr_trend()
    yday = next((d for d in reversed(trend) if d["day"] < datetime.fromtimestamp(now, TZ).strftime("%Y-%m-%d")), None)
    moved = []
    if yday:
        names = {r["key"]: r["text"] for r in reasons}
        for k in set(parts) | set(yday.get("parts") or {}):
            d_ = parts.get(k, 0) - (yday.get("parts") or {}).get(k, 0)
            if abs(d_) >= 2:
                moved.append({"key": k, "change": -d_, "text": names.get(k, IPR_PART_NAMES.get(k, k))})
        moved.sort(key=lambda x: -abs(x["change"]))
    ip = ab.get("ip", "")
    return {"score": score, "level": level, "tone": tone, "counts": counts, "estimate": True, "basis": basis, "range": rng, "confidence": conf,
            "reasons": [r["text"] + (f" (\u2212{r['minus']})" if r["minus"] else "") for r in reasons], "reason_rows": reasons,
            "trend": trend, "moved": moved, "yesterday": yday["score"] if yday else None,
            "abuseipdb": {"score": ab["score"], "reports": ab.get("reports", 0), "at": ab["at"], "ip": re.sub(r"\.\d+$", ".x", ip) if ip else ""} if ab else None,
            "how": f"An estimate from Piquet's own {n:,} requests to {len(sites):,} sites in the last {hours} hours"
                   + (", with AbuseIPDB's public rating" if ab else "; add a free AbuseIPDB key for an outside check")
                   + f". Likely between {rng[0]} and {rng[1]} ({conf} confidence, from how much traffic there was). Sites that refuse every day are their own rule and weigh lightly;"
                   " refusals are sorted by the signs Cloudflare, Google and others document; no site or ISP publishes how it rates an address."}


IPR_PART_NAMES = {"ip_ban": "Address bans", "network_flag": "Network flags", "abuseipdb": "AbuseIPDB rating", "challenge": "New bot checks",
                  "usual": "Sites' usual refusals", "chrome_held": "Sites Chrome leaves alone", "rate": "Asked to slow down",
                  "api": "Search and data services' limits", "site_rule": "New crawler rules", "slow": "Slower answers", "drops": "Dropped connections"}


def ipr_trend(now=None, score=None, parts=None):
    """The last 14 days' estimate, the latest of each day: [{day, score, parts}]. With a score, today's is noted."""
    days = kv_get("ipr_days") or {}
    if score is not None:
        day = datetime.fromtimestamp(now or time.time(), TZ).strftime("%Y-%m-%d")
        if (days.get(day) or {}).get("score") != score or (days.get(day) or {}).get("parts") != parts:
            days[day] = {"score": score, "parts": parts or {}}
            days = dict(sorted(days.items())[-14:])
            kv_set("ipr_days", days)
    return [{"day": k, **v} for k, v in sorted(days.items())]


# A fast fall: the estimate taken once a minute, and what to do about it, as the user sets it (Settings, Crawling, IP
# reputation guard): warn on a fall of so many points within so many minutes, and on their own, pause pulls or stop
# Piquet (standby) on a fall of so many points or when the estimate goes below a score. 0 turns a rule off. A warning
# is kept for the screens to show; a fall inside one already shown deepens it rather than starting another.
IPR_GUARD_DEF = {"warn_points": 3, "minutes": 5, "pause_fall": 0, "pause_below": 0, "stop_fall": 0, "stop_below": 0}
IPR_FALL_SHOW = 30 * 60        # a warning still shows on a screen opened up to this long after it
IPR_ACT_AGAIN = 30 * 60        # after pausing or stopping on its own, it does not do it again for this long


def ipr_guard():
    g = kv_get("ipr_guard") or {}
    return {k: int(g.get(k, v)) if str(g.get(k, v)).lstrip("-").isdigit() else v for k, v in IPR_GUARD_DEF.items()}


def ipr_guard_save(b):
    cur = ipr_guard()
    lim = {"warn_points": (0, 50), "minutes": (1, 60), "pause_fall": (0, 50), "pause_below": (0, 99), "stop_fall": (0, 50), "stop_below": (0, 99)}
    for k, (lo, hi) in lim.items():
        if k in b:
            try:
                v = int(b[k])
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a whole number")
            if not lo <= v <= hi:
                raise ValueError(f"{k} must be from {lo} to {hi}")
            cur[k] = v
    kv_set("ipr_guard", cur)
    return cur


def ipr_act(what, why, now):
    """Pause pulls or stop Piquet because the estimate fell, once in IPR_ACT_AGAIN. True when it acted."""
    acted = kv_get("ipr_acted") or {}
    if now - acted.get(what, 0) < IPR_ACT_AGAIN:
        return False
    if what == "stop":
        if standby():
            return False
        os.makedirs(DATA, exist_ok=True)
        with open(STANDBY_FLAG, "w") as f:
            f.write(str(int(now)))
        record("system", "ip reputation", "warn", f"{APP} stopped by the IP reputation guard: {why}. On standby until Resume.")
        log(f"stopped by the IP reputation guard: {why}")
    else:
        if standby() or kv_get("pulls_paused"):
            return False
        kv_set("pulls_paused", now)
        record("system", "ip reputation", "warn", f"Pulls paused by the IP reputation guard: {why}. Resume them on the System page.")
        log(f"pulls: paused by the IP reputation guard: {why}")
    acted[what] = now
    kv_set("ipr_acted", acted)
    return True


def ipr_watch(now=None, score=None):
    """Take one sample of the estimate; warn, pause or stop as the guard is set. Returns the warning, if any."""
    now = now or time.time()
    g = ipr_guard()
    r = ip_reputation(now) if score is None else {"score": score, "reason_rows": []}
    sc = r.get("score")
    win = g["minutes"] * 60
    samples = [x for x in (kv_get("ipr_samples") or []) if now - x[0] <= win + 90]
    if sc is None:
        kv_set("ipr_samples", samples)
        return None
    samples.append([now, sc])
    kv_set("ipr_samples", samples)
    recent = [x for x in samples if now - x[0] <= win]
    top = max(recent, key=lambda x: x[1])
    fell = top[1] - sc
    why = [x["text"] for x in r.get("reason_rows") or [] if x.get("minus")][:3]
    span = f"fell {fell} points in {g['minutes']} minutes, {top[1]} to {sc}"
    if g["stop_below"] and sc < g["stop_below"]:
        ipr_act("stop", f"the estimate is {sc}, below {g['stop_below']}", now)
    elif g["stop_fall"] and fell >= g["stop_fall"]:
        ipr_act("stop", f"the estimate {span}", now)
    if g["pause_below"] and sc < g["pause_below"]:
        ipr_act("pause", f"the estimate is {sc}, below {g['pause_below']}", now)
    elif g["pause_fall"] and fell >= g["pause_fall"]:
        ipr_act("pause", f"the estimate {span}", now)
    if not g["warn_points"] or fell < g["warn_points"]:
        return None
    last = kv_get("ipr_drop") or {}
    if last and now - last.get("at", 0) <= win:
        if sc < last.get("to", 101):
            last.update(to=sc, at=now, why=why or last.get("why", []))
            kv_set("ipr_drop", last)
        return last
    drop = {"id": f"{int(now)}", "at": now, "from": top[1], "to": sc, "minutes": round((now - top[0]) / 60, 1) or 1, "why": why}
    kv_set("ipr_drop", drop)
    record("system", "ip reputation", "warn", f"IP reputation estimate {span}", "\n".join(why))
    return drop


def ipr_drop_view(now=None):
    """The latest fast-fall warning, while it is recent enough to show."""
    d = kv_get("ipr_drop") or None
    return d if d and (now or time.time()) - d.get("at", 0) <= IPR_FALL_SHOW else None

# Who refused a request and why, from what the reply itself says, by the vendors' own documented signs:
#   Cloudflare: header cf-mitigated: challenge marks a challenge page (developers.cloudflare.com/cloudflare-challenges/
#     challenge-types/challenge-pages/detect-response); errors 1006, 1007, 1008 and 1106 mean the IP address is banned,
#     1015 rate limited, 1020 a site's firewall rule (developers.cloudflare.com/support/troubleshooting/http-status-codes/
#     cloudflare-1xxx-errors).
#   Google: "unusual traffic from your computer network" (its /sorry/ page) when it sees automated traffic from a network
#     (support.google.com/websearch/answer/86640).
#   Akamai ("Access Denied ... Reference #"), Imperva (Incapsula incident), DataDome, HUMAN/PerimeterX and AWS WAF
#     (x-amzn-waf-action) by their own pages and headers.
# kind: ip_ban and network_flag point at the address; challenge at bot detection; rate at speed; site_rule at one site.
REF_KINDS = {"ip_ban": "address banned", "network_flag": "network flagged", "challenge": "bot check", "rate": "asked to slow down", "site_rule": "site rule"}
REF_DOCS = {"Cloudflare challenge": "https://developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/detect-response/",
            "Cloudflare errors": "https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/",
            "Google unusual traffic": "https://support.google.com/websearch/answer/86640",
            "AbuseIPDB": "https://docs.abuseipdb.com/"}


def refusal_classify(status, headers, body, url=""):
    """(kind, vendor, code) of a refusal, by the vendor's documented signs, or None for a normal reply."""
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    b = (body or "")[:200000]
    host = (urlparse(url).hostname or "").lower()
    if (re.search(r"(^|\.)google\.[a-z.]+$", host) and "/sorry/" in url) or re.search(r"unusual traffic from your computer network", b, re.I):
        return ("network_flag", "Google", "unusual traffic")
    if re.search(r"confirm you(?:'|\u2019|&#39;)re not a bot", b, re.I):
        return ("network_flag", "Google", "YouTube bot check")
    cf = "cloudflare" in h.get("server", "").lower() or "cf-ray" in h
    m = re.search(r"(?:error code:?|Error)\s*(10\d\d|1106)\b", b) if cf or "cloudflare" in b.lower() else None
    if m and m.group(1) in ("1006", "1007", "1008", "1106"):
        return ("ip_ban", "Cloudflare", m.group(1))
    if h.get("cf-mitigated", "").lower() == "challenge":
        return ("challenge", "Cloudflare", "cf-mitigated")
    if m and m.group(1) == "1015":
        return ("rate", "Cloudflare", "1015")
    if m and m.group(1) == "1020":
        return ("site_rule", "Cloudflare", "1020")
    waf = h.get("x-amzn-waf-action", "").lower()
    if waf in ("challenge", "captcha"):
        return ("challenge", "AWS WAF", waf)
    if "x-datadome" in h or "captcha-delivery.com" in b:
        return ("challenge", "DataDome", "captcha")
    if re.search(r"px-captcha|_pxhd|perimeterx", b, re.I):
        return ("challenge", "HUMAN", "px-captcha")
    if "x-iinfo" in h or re.search(r"Incapsula incident ID", b):
        return ("challenge", "Imperva", "incident")
    if status in (429, 503):
        return ("rate", "Cloudflare" if cf else "", str(status))
    if "akamaighost" in h.get("server", "").lower() or (re.search(r"Access Denied", b) and re.search(r"Reference\s*#", b)):
        return ("site_rule" if status in (401, 403) else "challenge", "Akamai", "Access Denied")
    if CHALLENGE.search(b[:20000]):
        return ("challenge", "Cloudflare" if cf else "", "page")
    if status in (401, 403):
        return ("site_rule", "Cloudflare" if cf else "", str(status))
    return None


def refusal_note(url, kind, vendor="", code="", via="http"):
    try:
        c = db()
        with c:
            c.execute("INSERT INTO refusals VALUES(?,?,?,?,?,?)", (time.time(), host_of(url) or "", kind, vendor, str(code), via))
    except sqlite3.Error:
        pass


def refusal_from_error(url, e):
    """Classify an HTTPError's reply (headers, and the first part of its body, put back for whoever reads it next)."""
    try:
        data = e.read(65536) if e.fp else b""
        try:
            e.fp = e.file = io.BytesIO(data)
        except AttributeError:
            pass
        got = refusal_classify(e.code, dict(e.headers or {}), data.decode("utf-8", "replace"), getattr(e, "url", "") or url)
        if got:
            refusal_note(url, *got)
        return got
    except Exception:
        return None


# The search advisor's holds on hosts (piquet/advisor.py), as the owner decided or a low-risk change applied itself:
# {"hosts": {host: {"mode": "pause", "until": t} | {"mode": "every", "hours": h} | {"mode": "retire"}}, "bing": {...},
# "quiet_hours": [h, ...]}. "every": a host read in one burst (ADV_BURST seconds) at most every so many hours.
ADV_BURST = 600
_ADV = {"at": 0.0, "rules": {}, "bursts": {}}


def adv_rules(fresh=False):
    if fresh or time.time() - _ADV["at"] > 30:
        _ADV.update(at=time.time(), rules=kv_get("adv_rules") or {})
    return _ADV["rules"]


def adv_rules_set(r):
    kv_set("adv_rules", r)
    _ADV.update(at=time.time(), rules=r)


def adv_hold(host, now=None):
    """Why the advisor holds this host now ("" when it does not): paused until, read less often, or retired."""
    now = now or time.time()
    h = (host or "").lower().split(":")[0]
    hosts = adv_rules().get("hosts") or {}
    rule = hosts.get(h) or next((v for k, v in hosts.items() if h.endswith("." + k)), None)
    if not rule:
        return ""
    if rule.get("mode") == "retire":
        return f"{h} was retired on the owner's decision"
    if rule.get("mode") == "pause":
        if rule.get("until", 0) > now:
            return f"{h} is paused until {datetime.fromtimestamp(rule['until'], TZ).strftime('%-d %b %H:%M')} (search advisor)"
        return ""
    if rule.get("mode") == "every":
        b = _ADV["bursts"].get(h, 0)
        if now - b < ADV_BURST:
            return ""
        if now - b >= float(rule.get("hours", 24)) * 3600:
            _ADV["bursts"][h] = now
            return ""
        return f"{h} is read once every {rule.get('hours', 24)} hours (search advisor)"
    return ""


HOST_COOL = {}
# Google flags the whole address, not one site: after "unusual traffic" or YouTube's "confirm you're not a bot", every
# phone and laptop on the same internet gets the check too. So all of Google's sites rest together, for hours, and
# nothing asks again until then (asking again is what keeps an address flagged).
GOOGLE_FAMILY = re.compile(r"(^|\.)(google\.[a-z.]+|youtube\.com|youtu\.be|ytimg\.com|googlevideo\.com|googleapis\.com|gstatic\.com)$")
GOOGLE_KEY, GOOGLE_REST = "google.com and youtube.com", 6 * 3600
CHALLENGE_REST = {"challenge": 6 * 3600, "network_flag": 6 * 3600, "ip_ban": 24 * 3600}


def google_family(host):
    return bool(GOOGLE_FAMILY.search((host or "").lower().split(":")[0]))


def google_flagged(url, got):
    """A Google refusal that flags the address: every Google site rests GOOGLE_REST. True when it did."""
    if got and got[0] == "network_flag" and google_family(urlparse(url).netloc):
        HOST_COOL[GOOGLE_KEY] = max(HOST_COOL.get(GOOGLE_KEY, 0), time.time() + GOOGLE_REST)
        log(f"network: {got[1]} showed a bot check ({got[2]}); its sites rest {GOOGLE_REST // 3600} h so other devices here are left alone")
        return True
    return False


def host_rest(host):
    """Seconds this host still rests, its own pause or its family's."""
    t = HOST_COOL.get(host, 0)
    if google_family(host):
        t = max(t, HOST_COOL.get(GOOGLE_KEY, 0))
    return t - time.time()
# A host that refuses every profile three times running is left alone for 10 minutes too, so a
# walled site is not asked again and again, page after page, and never sees this address as a bot.
HOST_REFUSED = {}
class NetSlots:
    """At most max_connections requests open at once, read each time so a change in Settings counts at once."""

    def __init__(self):
        self.cv, self.used = threading.Condition(), 0

    def cap(self):
        return max(2, int(CFG.get("max_connections", 6)))

    def __enter__(self):
        with self.cv:
            while self.used >= self.cap():
                self.cv.wait(1.0)
            self.used += 1

    def __exit__(self, *a):
        with self.cv:
            self.used -= 1
            self.cv.notify()


NET_SLOTS = NetSlots()
NET_SLOTS_N = NET_SLOTS.cap()

# A home router or ISP gateway can take a burst of new connections to many sites (hundreds a
# minute) for a scan or an infected device and cut the device off. So every request waits its
# turn: at most requests_per_second start each second, and downloads share max_kbps between them,
# however many threads a pull runs. 0 turns either off. Raise them a step at a time.
NET_PACE = {"next": 0.0, "bw_next": 0.0}
NET_PACE_LOCK = threading.Lock()


def net_pace():
    """Wait for this request's turn under requests_per_second."""
    rps = float(CFG.get("requests_per_second", 4) or 0)
    if rps <= 0:
        return
    with NET_PACE_LOCK:
        now = time.time()
        at = max(now, NET_PACE["next"])
        NET_PACE["next"] = at + 1 / rps
    if at > now:
        time.sleep(at - now)


def bw_pace(nbytes):
    """After a piece of a download: wait so all downloads together stay under max_kbps."""
    kbps = float(CFG.get("max_kbps", 1000) or 0)
    if kbps <= 0 or not nbytes:
        return
    with NET_PACE_LOCK:
        now = time.time()
        at = max(now, NET_PACE["bw_next"])
        NET_PACE["bw_next"] = at + nbytes / (kbps * 1024)
    if at > now:
        time.sleep(at - now)


# Each site's address is looked up once every 10 minutes, not once a request: a pull across 170
# sites otherwise sends thousands of lookups to the router in a few minutes.
_DNS, _DNS_LOCK, _real_getaddrinfo = {}, threading.Lock(), socket.getaddrinfo


# Encrypted DNS (Settings, Crawling): Piquet asks the picked service for each site's address over
# HTTPS, reached by its numeric address, so the router and the ISP never see which names Piquet looks
# up. Only Piquet's own lookups; the machine's DNS settings are not touched. Home names (no dot, .local,
# .lan and the like) still go to the router. If the service cannot be reached the lookup falls back to
# the router so pulls keep working, and the fallback is counted for Settings to show.
SECURE_DNS = {"cloudflare": ("Cloudflare", "https://1.1.1.1/dns-query"),
              "google": ("Google", "https://8.8.8.8/resolve")}
DOH_STATS = {"encrypted": 0, "fallback": 0, "error": "", "error_at": 0.0}
_DOH_OPENER = build_opener()
HOME_NAME = re.compile(r"^[^.]+$|\.(?:local|lan|home|localdomain|internal|arpa|home\.arpa)$", re.I)


def secure_dns():
    """The encrypted DNS service in use, or "" when lookups go to the router."""
    v = CFG.get("secure_dns") or ""
    return v if v in SECURE_DNS else ""


def doh_lookup(host, provider):
    """host's address from an encrypted DNS service. socket.gaierror if the name does not exist,
    OSError if the service could not be reached."""
    for rtype in (1, 28):  # an IPv4 address, else IPv6
        req = Request(SECURE_DNS[provider][1] + "?" + urlencode({"name": host, "type": rtype}),
                      headers={"Accept": "application/dns-json", "User-Agent": APP})
        try:
            with _DOH_OPENER.open(req, timeout=6) as r:
                raw = r.read(65536)
        except Exception as e:
            net_note({"method": "GET", "url": req.full_url, "ok": False, "err": str(e)[:200], "up": 300}, "other")
            raise OSError(f"{SECURE_DNS[provider][0]} encrypted DNS did not answer: {e}") from e
        meter(len(raw) + TCP_BYTES + TLS_BYTES, None, req.full_url, "Encrypted DNS")
        net_note({"method": "GET", "url": req.full_url, "ok": True, "status": 200, "bytes": len(raw), "up": 300}, "other")
        data = json.loads(raw.decode("utf-8", "replace"))
        if data.get("Status") == 3:
            raise socket.gaierror(socket.EAI_NONAME, f"{host} does not exist")
        ips = [x["data"] for x in data.get("Answer") or [] if x.get("type") == rtype]
        if ips:
            return ips[0]
    raise socket.gaierror(socket.EAI_NONAME, f"{host} has no address")


def securedns_view():
    return {"provider": secure_dns(), "providers": {k: v[0] for k, v in SECURE_DNS.items()}, **DOH_STATS}


def _cached_getaddrinfo(host, port, *a, **k):
    if not isinstance(host, str) or not host or re.fullmatch(r"[\d.]+|.*:.*", host):
        return _real_getaddrinfo(host, port, *a, **k)
    key = (host.lower(), port, a, tuple(sorted(k.items())))
    hit = _DNS.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    prov = secure_dns()
    if prov and not HOME_NAME.search(host.rstrip(".")) and host.lower() != "localhost":
        try:
            got = _real_getaddrinfo(doh_lookup(host.rstrip("."), prov), port, *a, **k)
            DOH_STATS["encrypted"] += 1
        except socket.gaierror:
            raise
        except Exception as e:
            DOH_STATS["fallback"] += 1
            DOH_STATS["error"], DOH_STATS["error_at"] = str(e)[:200], time.time()
            got = _real_getaddrinfo(host, port, *a, **k)
    else:
        got = _real_getaddrinfo(host, port, *a, **k)
    with _DNS_LOCK:
        if len(_DNS) > 4000:
            _DNS.clear()
        _DNS[key] = (time.time(), got)
    return got


socket.getaddrinfo = _cached_getaddrinfo


def cool_for(e):
    ra = (e.headers.get("Retry-After") if e.headers else None) or ""
    try:
        secs = int(ra)
    except ValueError:
        try:
            secs = int(parsedate_to_datetime(ra).timestamp() - time.time())
        except (TypeError, ValueError):
            secs = 0
    return max(300 if e.code == 429 else 120, min(3600, secs))


# Keyed services' own limits, as budgets Piquet keeps to (80% of each stated limit, so a test press or a retry never
# tips over). id: (label, [(host, path prefix)], least seconds between requests, [(window seconds, most requests)]).
# A request that would go over waits when the wait is short, otherwise it is held (not sent) and noted in the log.
# The ids match the Free keys cards (key-facts.json says the stated limits).
SVC_BUDGETS = {
    "apidata": ("api.data.gov", [("api.open.fec.gov", "/"), ("api.usa.gov", "/crime/")], 0, [(3600, 800)]),
    "courtlistener": ("CourtListener", [("www.courtlistener.com", "/api/")], 0, [(60, 4), (3600, 40), (86400, 100)]),
    "companies_house": ("Companies House", [("api.company-information.service.gov.uk", "/")], 0, [(300, 480)]),
    "sam": ("SAM.gov", [("api.sam.gov", "/")], 0, [(86400, 8)]),
    "dol": ("Labor Department", [("apiprod.dol.gov", "/")], 2, [(86400, 500)]),
    "edgar": ("SEC EDGAR", [("data.sec.gov", "/"), ("efts.sec.gov", "/"), ("www.sec.gov", "/cgi-bin/")], 0.125, []),
    "opensanctions": ("OpenSanctions", [("api.opensanctions.org", "/")], 1, [(86400, 60)]),
    "ucdp": ("UCDP", [("ucdpapi.pcr.uu.se", "/")], 0, [(86400, 4000)]),
    "abuseipdb": ("AbuseIPDB", [("api.abuseipdb.com", "/")], 0, [(86400, 20)]),
    "firms": ("NASA FIRMS", [("firms.modaps.eosdis.nasa.gov", "/api/"), ("firms.modaps.eosdis.nasa.gov", "/mapserver/")], 0, [(600, 4000)]),
    "dvids": ("DVIDS", [("api.dvidshub.net", "/")], 2, [(86400, 1000)]),
    "kaggle": ("Kaggle", [("www.kaggle.com", "/api/")], 2, [(86400, 40)]),
    "acled": ("ACLED", [("acleddata.com", "/api/"), ("acleddata.com", "/oauth/")], 3, [(86400, 60)]),
}
SVC_WAIT_MAX = 20          # seconds a request may wait for its budget before it is held instead
SVC_USE, SVC_LOCK = {}, threading.Lock()
_WINDOW_NAME = {60: "minute", 300: "five minutes", 600: "ten minutes", 3600: "hour", 86400: "day"}


# Sites whose terms or answers rule out reading their pages (checked 2026-11-21): ACLED's EULA bans crawling (its API,
# with an account, goes through piquet/acled.py), RUSI asks written permission for any reproduction, IISS refuses
# automated reads. Their new reports come from search headlines instead (analysis_search); their pages are never fetched.
# Military Times: its terms ban scraping, so not even its feed is read.
NO_FETCH_HOSTS = ("acleddata.com", "rusi.org", "iiss.org", "militarytimes.com")
# Sites read through their RSS feed only: their terms ban scraping and data mining whatever the use (Sightline Media's
# terms of service, updated 5 Nov 2025; checked 2026-11-22). Only the feed's path is ever fetched, never a page.
FEED_ONLY_HOSTS = {"defensenews.com": "/arc/outboundfeeds/"}
# Least seconds between two requests to one site, from its robots.txt Crawl-delay (checked 2026-11-21).
SITE_GAPS = {"smallwarsjournal.com": 10, "armyrecognition.com": 3, "missilethreat.csis.org": 10}
_SITE_LAST, _SITE_LOCK = {}, threading.Lock()


def no_fetch(host, path=None):
    """Whether a request may not go out by the sites' terms: a NO_FETCH_HOSTS site at all, or a FEED_ONLY_HOSTS site
    anywhere but its feed (path given)."""
    h = (host or "").lower().split(":")[0]
    if any(h == d or h.endswith("." + d) for d in NO_FETCH_HOSTS):
        return True
    feed = next((p for d, p in FEED_ONLY_HOSTS.items() if h == d or h.endswith("." + d)), None)
    return feed is not None and path is not None and not (path or "/").startswith(feed)


def site_gap(host):
    """Wait out a site's Crawl-delay since the last request to it."""
    h = (host or "").lower().split(":")[0]
    gap = next((g for d, g in SITE_GAPS.items() if h == d or h.endswith("." + d)), 0)
    if not gap:
        return
    while True:
        with _SITE_LOCK:
            now = time.time()
            wait = _SITE_LAST.get(h, 0) + gap - now
            if wait <= 0:
                _SITE_LAST[h] = now
                return
        time.sleep(min(wait, gap))


class BudgetHeld(HTTPError):
    """A request held back because its service's budget is spent; the reason says which window."""


def svc_of(url):
    p = urlparse(url)
    host, path = (p.hostname or "").lower(), p.path or "/"
    for sid, (_, rules, _, _) in SVC_BUDGETS.items():
        if any(host == h and path.startswith(pre) for h, pre in rules):
            return sid
    return None


def _svc_times(sid, now):
    """This service's request times within its longest window (kept across restarts)."""
    if sid not in SVC_USE:
        SVC_USE[sid] = [t for t in ((kv_get("svc_use", {}) or {}).get(sid) or []) if isinstance(t, (int, float))]
    span = max([w for w, _ in SVC_BUDGETS[sid][3]] + [1])
    SVC_USE[sid] = [t for t in SVC_USE[sid] if now - t < span]
    return SVC_USE[sid]


def svc_budget_take(url):
    """Count one request against its service's budget, waiting briefly when needed; BudgetHeld when it is spent."""
    sid = svc_of(url)
    if not sid:
        return
    label, _, gap, wins = SVC_BUDGETS[sid]
    while True:
        with SVC_LOCK:
            now = time.time()
            ts = _svc_times(sid, now)
            wait, why = 0.0, ""
            if gap and ts and now - ts[-1] < gap:
                wait = gap - (now - ts[-1])
            for w, most in wins:
                inside = [t for t in ts if now - t < w]
                if len(inside) >= most:
                    need = inside[-most] + w - now
                    if need > wait:
                        wait, why = need, f"{label} budget for the {_WINDOW_NAME.get(w, f'{w}s')} is spent ({len(inside)} of {most})"
            if wait <= 0:
                ts.append(now)
                if any(w >= 3600 for w, _ in wins):
                    allu = kv_get("svc_use", {}) or {}
                    allu[sid] = ts[-max(m for _, m in wins):]
                    kv_set("svc_use", allu)
                return
        if wait > SVC_WAIT_MAX:
            traffic_refused(url, "held: " + why)
            raise BudgetHeld(url, 429, "Held: " + why, {}, None)
        time.sleep(wait)


def svc_budget_view(sid):
    """Each window's use for one service: [{"window", "used", "most"}]; [] for a service with none."""
    if sid not in SVC_BUDGETS:
        return []
    with SVC_LOCK:
        now = time.time()
        ts = _svc_times(sid, now)
        return [{"window": _WINDOW_NAME.get(w, f"{w}s"), "used": sum(1 for t in ts if now - t < w), "most": most}
                for w, most in SVC_BUDGETS[sid][3]]


def open_url(url, timeout, extra=None):
    pull_check()
    if BW["block"]:
        traffic_refused(url, f"data cap reached, {BW['why']}")
        raise DataCapReached(f"Data cap reached: {BW['why']}")
    url = iri(url)
    if urlparse(url).scheme not in ("http", "https"):
        traffic_refused(url, "not a web address")
        raise HTTPError(url, 403, "Not a web address", {}, None)
    if private_target(urlparse(url).hostname or ""):
        traffic_refused(url, "a private address")
        raise HTTPError(url, 403, "Private address refused", {}, None)
    host = urlparse(url).netloc
    if ip_flagged(host):
        why = dns_flagged(host, lookup=False) or "flagged by your ISP"
        traffic_refused(url, f"{host} is {'on ' + why if why != 'flagged by your ISP' else why}: never fetched")
        raise HTTPError(url, 403, f"Flagged ({why})", {}, None)
    if no_fetch(host):
        traffic_refused(url, f"{host} is read from search headlines only (its terms)")
        raise HTTPError(url, 403, "Search headlines only", {}, None)
    if no_fetch(host, urlparse(url).path):
        traffic_refused(url, f"{host} is read from its RSS feed only (its terms)")
        raise HTTPError(url, 403, "RSS feed only", {}, None)
    held = adv_hold(host)
    if held:
        traffic_refused(url, held)
        raise HTTPError(url, 429, f"Held: {held}", {}, None)
    wait = host_rest(host)
    if wait > 0:
        traffic_refused(url, f"{host} is cooling down after it asked for a pause, {int(wait)}s left")
        raise HTTPError(url, 429, f"Cooling down, {host} asked for a pause ({int(wait)}s left)", {}, None)
    svc_budget_take(url)
    site_gap(host)
    honest = crawl_honest()
    profiles = [honest_headers()] if honest else PROFILES
    first = 0 if honest else HOST_PROFILE.get(host, 0)
    # A keyed service is asked once: a second header set would only spend its budget on the same refusal.
    order = [first] if svc_of(url) else [first] + [i for i in range(len(profiles)) if i != first]
    for n, i in enumerate(order):
        net_pace()
        try:
            r = OPENER.open(Request(url, headers={**profiles[i], **(extra or {})}), timeout=timeout)
            HOST_PROFILE[host] = i
            HOST_REFUSED.pop(host, None)
            return r
        except HTTPError as e:
            if e.code in (429, 503):
                HOST_COOL[host] = time.time() + cool_for(e)
                google_flagged(url, refusal_from_error(url, e))
                raise
            if e.code in (401, 403) and n == len(order) - 1:
                got = refusal_from_error(url, e)
                google_flagged(url, got)
                HOST_REFUSED[host] = HOST_REFUSED.get(host, 0) + 1
                if got and got[0] in CHALLENGE_REST:
                    # A bot check or a ban is about this address, and other devices here would meet it next: rest for hours.
                    HOST_COOL[host], HOST_REFUSED[host] = max(HOST_COOL.get(host, 0), time.time() + CHALLENGE_REST[got[0]]), 0
                elif HOST_REFUSED[host] >= 3:
                    HOST_COOL[host], HOST_REFUSED[host] = time.time() + 600, 0
            if e.code not in (401, 403) or n == len(order) - 1:
                raise


# Everything Piquet sends and receives over the internet, as it costs on the wire, and by whom:
# "pull" (the running pull), "pictures", "phones" (pushes, email, command checks), "app" (what is
# pressed in the app) and "other". "lan" is what the app served to devices on the home network,
# which crosses no internet line, so the day's total leaves it out.
# Jobs: something a person pressed that takes a while (building PROSE, sending to a dossier, making an editorial), with
# its step and how far along it is, for the progress line at the foot of their screen. Each is kept by the device that
# started it; a finished one stays listed for JOB_SHOW seconds so the line can say how it went.
JOBS, JOB_LOCK, JOB_TL = {}, threading.Lock(), threading.local()
JOB_SHOW = 8
JOB_SHOW_LONG = 45  # a job that ran a minute or more: its outcome stays this long once the device has seen it
JOB_KEEP = 86400  # a finished job the device has not looked at yet is kept a day, for a screen that was asleep
JOB_OF = re.compile(r"\b(\d+)\s+of\s+(\d+)\b")


def job_start(label, dev=None):
    """A job begins: its id, kept as this thread's job so job_step finds it."""
    with JOB_LOCK:
        jid = f"j{int(time.time() * 1000) % 10**10}{len(JOBS)}"
        JOBS[jid] = {"id": jid, "label": str(label)[:80], "step": "", "done": None, "total": None, "start": time.time(), "end": None,
                     "ok": None, "msg": "", "dev": dev if dev is not None else getattr(JOB_TL, "dev", "")}
        now = time.time()
        for k in [k for k, j in JOBS.items() if j["end"] and ((j.get("seen") and now - j["seen"] > 120) or now - j["end"] > JOB_KEEP)]:
            JOBS.pop(k, None)
    JOB_TL.id = jid
    return jid


def job_step(text="", done=None, total=None, jid=None):
    """The job's step, and how far along it is when known ("Gathering pages: 12 of 53" counts itself)."""
    j = JOBS.get(jid or getattr(JOB_TL, "id", None) or "")
    if not j or j["end"]:
        return
    m = JOB_OF.search(text or "") if done is None else None
    if m:
        done, total = int(m.group(1)), int(m.group(2))
    part = j.get("part")
    if part:
        # Inside a part: the step is shown under the part's name and moves the bar only within the part.
        name, i, n = part
        sub = min(1.0, max(0.0, done / total)) if done is not None and total else 0.0
        j.update(step=(f"{name} · {text}" if text else name)[:120], done=i + sub, total=n)
        return
    j.update(step=str(text or "")[:120], **({"done": done} if done is not None else {}), **({"total": total} if total is not None else {}))


def job_part(name, i, n, jid=None):
    """The job moves on to its part i of n (counted from 0); steps taken inside it count within that part."""
    j = JOBS.get(jid or getattr(JOB_TL, "id", None) or "")
    if not j or j["end"]:
        return
    j.update(part=(str(name)[:60], i, n), step=str(name)[:120], done=i, total=n)


def job_end(jid, ok=True, msg=""):
    j = JOBS.get(jid or "")
    if j and not j["end"]:
        j.update(end=time.time(), ok=bool(ok), msg=str(msg or "")[:200], step="")
    if getattr(JOB_TL, "id", None) == jid:
        JOB_TL.id = None


def job_thread(label, fn, *a, **k):
    """Run fn in the background as a job of the device that asked for it."""
    dev = getattr(JOB_TL, "dev", "")

    def go():
        JOB_TL.dev = dev
        jid = job_start(label, dev)
        try:
            out = fn(*a, **k)
            job_end(jid, True, out if isinstance(out, str) else "")
        except Exception as e:
            job_end(jid, False, str(e))
            raise
        finally:
            db_close_thread()
    t = threading.Thread(target=go, daemon=True, name=f"job: {label}"[:40])
    t.start()
    return t


def jobs_view(dev, seen=False):
    """This device's jobs: those running, and those finished that it has not yet seen end or saw only a moment ago.
    seen: the device's screen is on and showing the list, so a finished job counts as seen from now. A job that
    ends while the screen sleeps is still there to say how it went when the screen wakes."""
    now = time.time()
    out = []
    for j in list(JOBS.values()):
        if j["dev"] != dev:
            continue
        if j["end"]:
            if seen and not j.get("seen"):
                j["seen"] = now
            show = JOB_SHOW_LONG if j["end"] - j["start"] >= 60 else JOB_SHOW
            if j.get("seen") and now - j["seen"] >= show:
                continue
        out.append({k: v for k, v in j.items() if k not in ("dev", "part")})
    return out


METER = {"bytes": 0, "pages": 0, "chrome": 0, "lan": 0, "by": Counter()}
METER_LOCK = threading.Lock()
_WHO = threading.local()
USE_KINDS = ("pull", "pictures", "phones", "app", "radio", "other")


def who():
    """Whose traffic this thread's request is: an explicit counted_as, then the running pull and its
    workers, then the thread's own kind (the app's request threads), else other."""
    k = getattr(_WHO, "kind", None)
    if k:
        return k
    t = threading.current_thread()
    if PULL["name"] and (t.ident == PULL["thread"] or t.name.startswith("ThreadPoolExecutor")):
        return "pull"
    return getattr(_WHO, "base", None) or "other"


class counted_as:
    """with counted_as("pictures"): what this thread fetches inside counts as that."""

    def __init__(self, kind):
        self.kind = kind

    def __enter__(self):
        self.prev = getattr(_WHO, "kind", None)
        _WHO.kind = self.kind

    def __exit__(self, *a):
        _WHO.kind = self.prev

    def __call__(self, fn):
        def run(*a, **k):
            with counted_as(self.kind):
                return fn(*a, **k)
        run.__name__, run.__doc__ = fn.__name__, fn.__doc__
        return run


# Bytes since the last save, by feature (a pull by its name, or what runs besides) and by site.
USE_BY = Counter()


def meter(nbytes, key="pages", url="", label=""):
    """Count bytes on the wire. Pulls read the difference before and after a run."""
    k = who()
    feat = (PULL["name"] or "pull") if k == "pull" else k
    site = label or (host_of(url) if url else "Chrome pages" if key == "chrome" else "")
    with METER_LOCK:
        METER["bytes"] += nbytes
        METER["by"][k] += nbytes
        USE_BY[(feat, site)] += nbytes
        if key:
            METER[key] += 1


# What a request costs beyond its body. urllib opens a new connection for each, so each pays the TCP
# handshake and teardown and a TLS handshake (most of it the server's certificate chain), then the
# request and reply headers, and TCP/IP framing and acknowledgements on every packet.
TCP_BYTES, TLS_BYTES, FRAMING = 600, 5500, 1.06
# Typical sizes of what Piquet downloads, for the estimates and Data use.
# Measured on real sites: section pages average 87 KB and articles 54 KB gzipped, a GDELT
# file 1.6 to 5 MB. Chrome pages load scripts and styles, so they are a guess until measured.
# Typical sizes in MB, as sent compressed: a section page, an article, a GDELT 15-minute file, a Chrome
# page with everything it loads, a search reply, a share picture. Each request adds REQ_MB for its
# connection, TLS handshake and headers, and FRAMING is the packet overhead on top of it all.
REQ_MB = (TCP_BYTES + TLS_BYTES + 1500) / 1e6
PIC_LIGHT_MB = 0.05
SEED_MB, ART_MB, GKG_MB, CHROME_MB, SEARCH_MB, PIC_MB = (0.087 + REQ_MB, 0.055 + REQ_MB, 3.0 + REQ_MB, 1.5,
                                                         0.1 + REQ_MB, 0.15 + REQ_MB)


def wire_bytes(url, out_bytes, in_bytes):
    return int((out_bytes + in_bytes) * FRAMING) + TCP_BYTES + (TLS_BYTES if url.startswith("https") else 0)


def head_bytes(h):
    return 20 + sum(len(k) + len(str(v)) + 4 for k, v in (h.items() if h else []))


VIRTUAL_IFACES = ("tailscale", "tun", "tap", "wg", "docker", "veth", "br-", "virbr", "zt", "lxc", "vnet")


def net_counters():
    """(received, sent) bytes on every interface but loopback since boot, or None when the system
    gives no counters. Linux reads /proc; Windows and macOS ask netstat."""
    if os.name == "nt" or sys.platform == "darwin":
        return netstat_counters()
    try:
        rx = tx = 0
        with open("/proc/net/dev") as f:
            for line in list(f)[2:]:
                name, data = line.split(":", 1)
                # Tunnels (Tailscale, WireGuard, VPNs) and container bridges carry traffic that also
                # crosses the real interface, so counting them would bill it twice.
                if name.strip() != "lo" and not name.strip().startswith(VIRTUAL_IFACES):
                    v = data.split()
                    rx, tx = rx + int(v[0]), tx + int(v[8])
        return rx, tx
    except (OSError, ValueError, IndexError):
        return None


_NETSTAT = {"at": 0.0, "v": None}


def netstat_counters():
    """Windows: netstat -e gives the bytes received and sent. macOS: netstat -ib gives them per
    interface; loopback and tunnels are left out, as on Linux. Cached a second, since it runs a program."""
    if time.time() - _NETSTAT["at"] < 1:
        return _NETSTAT["v"]
    v = None
    try:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-e"], capture_output=True, text=True, timeout=10).stdout
            m = re.search(r"^\s*Bytes\s+(\d+)\s+(\d+)", out, re.M)
            v = (int(m.group(1)), int(m.group(2))) if m else None
        else:
            out = subprocess.run(["netstat", "-ibn"], capture_output=True, text=True, timeout=10).stdout.splitlines()
            head = out[0].split() if out else []
            ib, ob = head.index("Ibytes"), head.index("Obytes")
            rx = tx = 0
            seen = set()
            for line in out[1:]:
                f = line.split()
                # One "<Link#n>" row per interface carries its totals; address rows repeat them.
                if len(f) <= ob or not f[2].startswith("<Link") or f[0] in seen:
                    continue
                seen.add(f[0])
                if f[0].startswith(("lo", "utun", "gif", "stf", "awdl", "llw", "bridge", "anpi", "ap")):
                    continue
                shift = len(f) - len(head)  # rows without an address have one column fewer
                rx, tx = rx + int(f[ib + shift]), tx + int(f[ob + shift])
            v = (rx, tx)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        v = None
    _NETSTAT.update(at=time.time(), v=v)
    return v


def home_client(ip):
    """A device on the home network (not loopback, which no network card counts, and not Tailscale's
    100.64.0.0/10, which may be anywhere)."""
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private and not a.is_loopback and a not in ipaddress.ip_network("100.64.0.0/10")


def net_bytes():
    """Bytes in and out since boot, or None off Linux. This catches everything, Chrome included,
    so a task's real cost is the difference."""
    c = net_counters()
    return sum(c) if c else None


class DataCapReached(Exception):
    """A strict data cap is reached: no page, feed or search goes out until it clears."""


# The bandwidth meter, sampled every 2 seconds by bw_loop. "block" is the strict cap's switch:
# every request reads it, so a pull that crosses the cap stops at its next page, not at its end.
BW = {"block": False, "why": "", "first": None, "last": None, "tot": {"rx": 0, "tx": 0, "piquet": 0},
      "recent": deque(maxlen=150), "series": deque(maxlen=2016), "cur": None, "peak": 0.0, "peak_at": 0}


def read_body(r, limit):
    """The body, up to limit bytes, read in 64 KB pieces: a strict cap reached mid-download stops
    it at the next piece instead of at its end."""
    parts, got = [], 0
    while got < limit:
        if BW["block"]:
            raise DataCapReached(f"Data cap reached: {BW['why']}")
        piece = r.read(min(65536, limit - got))
        if not piece:
            break
        parts.append(piece)
        got += len(piece)
        bw_pace(len(piece))
    raw = b"".join(parts)
    enc = (r.headers.get("Content-Encoding") or "").lower()
    if enc == "gzip":
        raw = gzip.decompress(raw)
    elif enc == "deflate":
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


def fetch_bytes(url, limit=5_000_000, timeout=None, extra=None):
    with NET_SLOTS:
        with open_url(url, timeout or CFG.get("timeout", 20), extra) as r:
            return r.geturl(), read_body(r, limit), r.headers.get("Content-Type") or ""


SOFT_REDIRECT = re.compile(r"""(?:location\.(?:replace|assign)\(|location(?:\.href)?\s*=\s*)\s*["']([^"']+)["']"""
                           r"""|http-equiv=["']?refresh["']?[^>]*?url=['"]?([^"'>\s]+)""", re.I)


def fetch(url, hops=2):
    final, raw, ctype = fetch_bytes(url)
    m = re.search(r"charset=([\w-]+)", ctype)
    try:
        text = raw.decode(m.group(1) if m else "utf-8", "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    if google_family(urlparse(final).netloc):
        got = refusal_classify(200, {}, text, final)
        if got and got[0] == "network_flag":
            refusal_note(final, *got)
            google_flagged(final, got)
            raise HTTPError(final, 429, f"{got[1]} showed a bot check ({got[2]}); resting", {}, None)
    # A tiny page that only redirects in JavaScript or a meta refresh (dailywire.com -> www).
    if hops and len(text) < 4000:
        r = SOFT_REDIRECT.search(text)
        if r:
            nxt = join(final, (r.group(1) or r.group(2)).replace("\\/", "/"))
            if nxt.startswith("http") and canon(nxt) != canon(final) and not CHALLENGE.search(nxt) and \
                    base_domain(host_of(nxt)) == base_domain(host_of(final)):
                return fetch(nxt, hops - 1)
    return final, text


def host_of(url):
    h = urlparse(url).netloc.lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


BROWSER_LOCK = threading.Lock()
_BROWSER = {}


WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"


def _no_console_flags(flags, windows=None):
    """Windows: a program Piquet runs gets no console window of its own, unless it asked for one or detaches.
    Under the sign-in task Piquet runs as pythonw, with no console, so each git, schtasks or ping it ran would
    otherwise flash a terminal window open and shut."""
    if not (WINDOWS if windows is None else windows):
        return flags
    new_console, detached, no_window = 0x10, 0x8, 0x08000000
    return flags if flags & (new_console | detached) else flags | no_window


if WINDOWS:
    _popen_init = subprocess.Popen.__init__

    def _popen_quiet(self, *a, **kw):
        kw["creationflags"] = _no_console_flags(kw.get("creationflags") or 0)
        _popen_init(self, *a, **kw)
    subprocess.Popen.__init__ = _popen_quiet


# Chrome starts helper processes. It runs in its own process group so a hung page can be ended with all of them.
NEW_GROUP = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}


def kill_tree(p):
    """End a process and every process it started."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        p.kill()
    except OSError:
        pass


def browser_places():
    """Where Chrome, Chromium and Edge install on Windows and macOS, where they are not on the PATH.
    Edge is Chromium underneath and comes with Windows, so a Windows machine always has one."""
    if WINDOWS:
        roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        tails = [r"Google\Chrome\Application\chrome.exe", r"Chromium\Application\chrome.exe",
                 r"Microsoft\Edge\Application\msedge.exe"]
        return [os.path.join(r, t) for t in tails for r in roots if r]
    if MAC:
        apps = ["Google Chrome.app/Contents/MacOS/Google Chrome", "Chromium.app/Contents/MacOS/Chromium",
                "Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        return [os.path.join(base, a) for a in apps for base in ("/Applications", os.path.expanduser("~/Applications"))]
    return []


def browser_bin():
    """Installed Chrome, Chromium or Edge, or None. Set browser.path in config.json to pick one."""
    if "bin" not in _BROWSER:
        cfg = CFG.get("browser", {})
        cands = [cfg.get("path")] + ["google-chrome", "google-chrome-stable", "chromium",
                                      "chromium-browser", "chrome"]
        path = next((p for p in (shutil.which(c) for c in cands if c) if p), None) or \
            next((p for p in browser_places() if os.path.isfile(p)), None)
        ua = CFG["user_agent"]
        if path:
            try:
                v = "" if WINDOWS else subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10).stdout
                if not v:
                    # Chrome on Windows prints no version; its install folder holds one named for it.
                    v = " ".join(os.listdir(os.path.dirname(path)))
                major = re.search(r"(\d+)\.\d+\.\d+", v).group(1)
                # Match the real version so the page sees an ordinary desktop Chrome.
                ua = re.sub(r"Chrome/[\d.]+", f"Chrome/{major}.0.0.0", ua)
            except Exception:
                pass
        _BROWSER.update(bin=path, ua=ua)
    return _BROWSER["bin"]


CHALLENGE = re.compile(r"just a moment|verifying (?:you|device)|attention required|access denied|"
                       r"confirm you(?:'|\u2019)re not a bot|unusual traffic from your computer network|"
                       r"access to this page has been denied|press (?:and|&) hold|"
                       r"are you a robot|checking your browser|enable javascript and cookies|bm-verify|"
                       r"apology_objects/interstitial|_incapsula_resource|perimeterx|px-captcha", re.I)


def is_challenge(text):
    """A bot wall that answered 200 with a check page instead of the real one."""
    head = text[:3000]
    if len(text) < 6000 and CHALLENGE.search(head + parse(text[:20000]).title):
        return True
    return len(text) < 40000 and bool(CHALLENGE.search(head[:800]))


class chrome_counted:
    """Count what a Chrome page moved, which never passes Piquet's own requests: the machine's
    traffic while Chrome runs, less what Piquet itself fetched and served at home in that time.
    Without system counters (Windows, macOS), a typical page's 1.5 MB."""

    def __enter__(self):
        self.n0, self.m0, self.l0 = net_bytes(), METER["bytes"], METER["lan"]

    def __exit__(self, *a):
        n1 = net_bytes()
        if self.n0 is not None and n1 is not None and n1 >= self.n0:
            used = (n1 - self.n0) - (METER["bytes"] - self.m0) - int((METER["lan"] - self.l0) * FRAMING)
        else:
            used = CHROME_MB * 1e6
        meter(max(0, int(used)), "chrome")


def browser_fetch(url, wait_ms=None, walled=True):
    """Load one page in headless Chrome, run its scripts and return the finished HTML.
    One page at a time, with a profile kept under data/ so a passed check is remembered.
    walled: the site refuses plain requests. Named crawling never opens those, only pages that need
    their scripts run (walled=False)."""
    cfg = CFG.get("browser", {})
    path = browser_bin()
    if not path or not cfg.get("enabled", True) or BW["block"] or host_strain():
        return None
    if crawl_honest() and walled:
        traffic_refused(url, "named crawling does not open sites that refuse plain requests")
        return None
    host = urlparse(iri(url)).netloc
    if no_fetch(host) or no_fetch(host, urlparse(iri(url)).path):
        traffic_refused(url, f"{host} is never opened in Chrome (its terms)")
        return None
    if ip_flagged(host) or chrome_refused(host) or host_rest(host) > 0:
        traffic_refused(url, f"{host} is flagged by your ISP" if ip_flagged(host) else f"{host} showed a bot check; left alone for now")
        return None
    args = [path, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--mute-audio", "--hide-scrollbars",
            "--blink-settings=imagesEnabled=false", f"--user-agent={_BROWSER['ua']}",
            # No update checks, metrics, safe-browsing lists or crash dumps: only the page itself.
            "--disable-background-networking", "--disable-component-update", "--disable-sync",
            "--disable-domain-reliability", "--disable-breakpad", "--no-pings", "--metrics-recording-only",
            "--disk-cache-size=33554432",
            f"--user-data-dir={os.path.join(DATA, 'chrome')}",
            f"--virtual-time-budget={wait_ms or cfg.get('wait_ms', 8000)}", "--dump-dom", iri(url)]
    pull_check()
    e = {"kind": "chrome", "method": "CHROME", "url": url, "during": STATE.get("busy", ""), "thread": threading.current_thread().name}
    t0 = time.time()
    with BROWSER_LOCK, chrome_counted():
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **NEW_GROUP)
        # Checked every second, so a strict cap or a Stop while the page loads ends Chrome at once.
        end = time.time() + cfg.get("timeout", 30)
        while True:
            try:
                out, _ = p.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                if BW["block"] or time.time() >= end or PULL["stop"]:
                    kill_tree(p)
                    p.communicate()
                    traffic_add({**e, "ok": False, "ms": round((time.time() - t0) * 1000),
                                 "err": "Stopped by you" if PULL["stop"] else "Data cap reached" if BW["block"] else
                                 f"Chrome gave no page in {cfg.get('timeout', 30)}s"})
                    pull_check()
                    return None
    text = out.decode("utf-8", "replace")
    head = text[:3000] + parse(text[:20000]).title
    bad = "Page under 2,000 characters" if len(text) < 2000 else "A bot check or challenge page" if CHALLENGE.search(head) else ""
    traffic_add({**e, "ok": not bad, "err": bad, "status": None, "ms": round((time.time() - t0) * 1000), "bytes": len(out),
                 "ctype": "text/html; charset=utf-8"}, out[:TRAFFIC_CFG["body_kb"] * 1024])
    if bad:
        if bad.startswith("A bot check"):
            chrome_refused_mark(host, bad)
            got = refusal_classify(200, {}, text, url) or ("challenge", "", "page")
            refusal_note(url, *got, via="chrome")
            google_flagged(url, got)
        return None
    return text


SLD = {"co", "com", "net", "org", "gov", "ac", "edu", "ne", "or", "go", "gob", "nic", "mil"}


def base_domain(host):
    """kj103fm.iheart.com -> iheart.com, news.example.co.uk -> example.co.uk"""
    parts = host.split(".")
    n = 3 if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in SLD else 2
    return ".".join(parts[-n:])


# ================================================================ parsing

class Page(HTMLParser):
    SKIP = {"style", "noscript", "nav", "footer", "aside", "header", "form",
            "figure", "figcaption", "svg", "button", "select"}
    BLOCK = {"div", "br", "section", "article", "li", "td", "tr", "ul", "ol", "table",
             "h2", "h3", "h4", "blockquote", "main"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.meta, self.jsonld = [], {}, []
        self.title = self.h1 = self.canonical = ""
        self.paras, self.times, self.blocks = [], [], []
        self._skip, self._mode, self._buf, self._a, self._loose = 0, None, [], None, []

    def _flush(self):
        # Text outside <p> tags, for sites that lay out articles with <div> and <br>.
        text = " ".join("".join(self._loose).split())
        self._loose = []
        if len(text) > 80 and re.search(r"[.!?][\"'”’]?(\s|$)", text):
            self.blocks.append(text)

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self._flush()
        a = {k: (v or "") for k, v in attrs}
        if tag == "meta":
            k = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if k and a.get("content") and k not in self.meta:
                self.meta[k] = a["content"]
            return
        if tag == "link" and "canonical" in a.get("rel", "").lower():
            self.canonical = a.get("href", "")
            return
        if tag == "time" and a.get("datetime"):
            self.times.append(a["datetime"])
        if tag == "a" and a.get("href"):
            self._a = [a["href"], []]
        if tag == "script":
            self._mode = "ld" if "ld+json" in a.get("type", "") else "script"
            self._buf = []
            return
        if tag in self.SKIP:
            self._skip += 1
            return
        if tag in ("p", "h1", "title") and not self._skip and self._mode is None:
            self._mode, self._buf = tag, []

    def handle_data(self, data):
        if self._mode == "script":
            return
        if self._a is not None:
            self._a[1].append(data)
        if self._mode:
            self._buf.append(data)
        elif not self._skip:
            self._loose.append(data)

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self._flush()
        if tag == "a" and self._a is not None:
            self.links.append((self._a[0], " ".join("".join(self._a[1]).split())))
            self._a = None
        if tag == "script":
            if self._mode == "ld":
                self.jsonld.append("".join(self._buf))
            if self._mode in ("ld", "script"):
                self._mode = None
            return
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if tag == self._mode:
            text = " ".join("".join(self._buf).split())
            if tag == "p" and len(text) > 40:
                self.paras.append(text)
            elif tag == "h1" and not self.h1:
                self.h1 = text
            elif tag == "title" and not self.title:
                self.title = text
            self._mode = None


def parse(text):
    p = Page()
    try:
        p.feed(text)
    except Exception:
        pass
    p._flush()
    return p


def ld_article(blobs):
    def walk(o):
        if isinstance(o, list):
            for x in o:
                yield from walk(x)
        elif isinstance(o, dict):
            yield o
            if "@graph" in o:
                yield from walk(o["@graph"])
    for b in blobs:
        try:
            data = json.loads(b.strip())
        except Exception:
            continue
        for o in walk(data):
            t = o.get("@type")
            t = " ".join(t) if isinstance(t, list) else str(t or "")
            if "Article" in t or "Posting" in t or "Report" in t:
                return o
    return {}


def parse_dt(s):
    if not s or not isinstance(s, str):
        return None
    s = s.strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", s)
        if m:
            d = datetime.fromisoformat(m.group(1) + "T" + m.group(2))
        else:
            try:
                d = parsedate_to_datetime(s)
            except Exception:
                return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.timestamp()


MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def url_date(url):
    m = re.search(r"/(20\d\d)[/-](\d\d|[a-z]{3})[/-](\d{1,2})(?:/|-|$)", url.lower())
    if m:
        s = m.group(2)
        mo = int(s) if s.isdigit() else MONTHS.get(s)
        if mo:
            try:
                return datetime(int(m.group(1)), mo, int(m.group(3)), 12, tzinfo=UTC).timestamp()
            except ValueError:
                pass
    m = re.search(r"(20\d\d)(\d\d)(\d\d)", url)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12,
                            tzinfo=UTC).timestamp()
        except ValueError:
            pass
    return None


_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
TEXT_DATE = re.compile(
    r"(?:Published|Posted|Updated|Date|Released|Issued)\s*(?:on|at)?\s*:?\s*(?:[A-Z][a-z]+day,?\s*)?"
    r"(" + _MON + r"\s+\d{1,2},?\s+20\d\d|\d{1,2}\s+" + _MON + r",?\s+20\d\d|20\d\d-\d\d-\d\d)"
    r"(?:,?\s*(?:at\s*)?(\d{1,2}:\d\d)\s*([AaPp]\.?[Mm]\.?)?)?")


def text_date(html_text):
    """Visible dates like 'Published: Oct 02, 2026 11:49 AM' for pages with no date metadata."""
    m = TEXT_DATE.search(html_text)
    if not m:
        return None
    day = re.sub(r"[.,]", "", m.group(1)).replace("Sept", "Sep")
    day = " ".join(w[:3] if w[:1].isalpha() else w for w in day.split())
    for f in ("%b %d %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(day, f)
            break
        except ValueError:
            d = None
    if not d:
        return None
    if m.group(2):
        h, mi = map(int, m.group(2).split(":"))
        ap = (m.group(3) or "").lower().replace(".", "")
        h = h % 12 + (12 if ap == "pm" else 0) if ap else h
        if h < 24 and mi < 60:
            d = d.replace(hour=h, minute=mi)
    else:
        d = d.replace(hour=12)
    # Visible times are usually the site's local time. Without a zone, treat as UTC.
    return d.replace(tzinfo=UTC).timestamp()


def ld_any_date(blobs):
    """datePublished from any JSON-LD object, for pages typed WebPage and the like."""
    for b in blobs:
        m = re.search(r'"date(?:Published|Created)"\s*:\s*"([^"]+)"', b)
        if m:
            return m.group(1)
    return None


_VD = re.compile(
    r"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s+)?"
    r"(?:(" + _MON + r")\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)"
    r"|(\d{1,2})(?:st|nd|rd|th)?\s+(" + _MON + r"),?\s+(20\d\d)"
    r"|(\d{1,2})[./](\d{1,2})[./](20\d\d)"
    r"|(20\d\d)-(\d\d)-(\d\d))"
    r"(?:[\s,|/@\-–]*(?:at\s+)?(\d{1,2}):(\d\d)\s*([AaPp]\.?[Mm]\.?)?)?")


def visible_date(html_text):
    """First visible date after the headline. Header 'today' dates sit above the <h1>."""
    h = re.search(r"<h1[\s>]", html_text, re.I)
    if not h:
        return None, 2
    chunk = html_text[h.start():h.start() + 40000]
    chunk = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", chunk)
    chunk = html.unescape(re.sub(r"<[^>]+>", " ", chunk))[:6000]
    now = time.time()
    for m in _VD.finditer(chunk):
        g = m.groups()
        try:
            if g[0]:
                days = [datetime(int(g[2]), MONTHS[g[0][:3].lower()], int(g[1]))]
            elif g[4]:
                days = [datetime(int(g[5]), MONTHS[g[4][:3].lower()], int(g[3]))]
            elif g[6]:
                a, b, y = int(g[6]), int(g[7]), int(g[8])
                # 02/10/2026 is ambiguous. Keep the readings that are not in the future.
                days = [d for d in (_safe_dt(y, b, a), _safe_dt(y, a, b)) if d]
            else:
                days = [datetime(int(g[9]), int(g[10]), int(g[11]))]
        except (ValueError, KeyError):
            continue
        days = [d for d in days if d.replace(tzinfo=UTC).timestamp() <= now + 86400]
        if not days:
            continue
        d = max(days)
        if g[12]:
            hh, mm, ap = int(g[12]), int(g[13]), (g[14] or "").lower().replace(".", "")
            hh = hh % 12 + (12 if ap == "pm" else 0) if ap else hh
            if hh < 24 and mm < 60:
                return d.replace(hour=hh, minute=mm, tzinfo=UTC).timestamp(), 0
        return d.replace(hour=12, tzinfo=UTC).timestamp(), 1
    return None, 2


def _safe_dt(y, mo, d):
    try:
        return datetime(y, mo, d)
    except ValueError:
        return None


def join(base, href):
    """urljoin that returns '' for malformed links instead of raising."""
    try:
        return urljoin(base, href)
    except ValueError:
        return ""


ID_QUERY = re.compile(r"(?:^|&)((?:article|story|news|item|post|n)?_?id|p|nid|aid)=\d+", re.I)
SCRIPT_PATH = re.compile(r"\.(php|aspx?|cfm|jsp|html?)$", re.I)


def canon(url, keep_query=False):
    p = urlparse(url)
    q = p.query if keep_query else ""
    if not keep_query and p.query and SCRIPT_PATH.search(p.path):
        # archive.php?article_id=3071: the query is the article. Keep only the id part.
        q = "&".join(sorted(m.group(0).lstrip("&") for m in ID_QUERY.finditer(p.query)))
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", "", q, ""))


def fetch_form(url):
    """The link as the site wrote it (trailing slash kept, fragment dropped). Some servers
    404 the slashless form that canon() uses for de-duplication."""
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, p.path or "/", p.params, p.query, ""))


BAD_PATH = re.compile(
    r"/(tag|tags|topic|topics|author|authors|people|profile|category|categories|video|videos|"
    r"live|podcast|podcasts|audio|gallery|galleries|photos|pictures|newsletter|newsletters|"
    r"subscribe|subscription|account|login|signin|signup|register|search|about|about-us|"
    r"contact|privacy|terms|cookies|shop|store|weather|sport|sports|games|puzzles|crossword|"
    r"horoscope|horoscopes|recipes|food|travel|lifestyle|entertainment|celebrity|style|"
    r"fashion|arts|culture|books|tv|movies|music|obituaries|opinion|opinions|commentary|"
    r"editorial|editorials|letters|shopping|deals|coupons|jobs|careers|advertise|"
    r"do-not-sell[\w-]*|permissions|accessibility|sitemap|faq|feedback|corrections)(/|$)"
    r"|\.(jpg|jpeg|png|gif|webp|pdf|mp4|mp3|xml|rss|zip|json)$", re.I)
BAD_SUB = re.compile(r"^(support|help|shop|store|jobs|careers|account|login|subscribe|"
                     r"myaccount|ads|advertising|events|images|static|cdn)\.", re.I)


def is_article(url, src):
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    host = host_of(url)
    if not any(host == d or host.endswith("." + d) for d in src["domains"]):
        return False
    if BAD_SUB.match(host):
        return False
    if src.get("include") and not re.search(src["include"], url):
        return False
    if src.get("exclude") and re.search(src["exclude"], url):
        return False
    path = p.path
    segs = [s for s in path.split("/") if s]
    bad = BAD_PATH.search(path)
    # /category/politics/long-story-slug is an article filed under a section, not the section.
    if bad and (bad.group(1) or "").lower() in ("category", "categories"):
        i = [s.lower() for s in segs].index(bad.group(1).lower())
        rest = segs[i + 1:]
        if len(rest) >= 2 and rest[-1].count("-") >= 3 and not BAD_PATH.search("/" + "/".join(rest)):
            bad = None
    if bad:
        return False
    if not segs:
        return False
    if src.get("include"):
        return True
    if p.query and SCRIPT_PATH.search(path) and ID_QUERY.search(p.query):
        return True
    if re.search(r"/20\d\d/(\d\d|[a-z]{3})/", path.lower()):
        return True
    if re.search(r"\d{5,}", path):
        return True
    # A slug anywhere in the path (site.com/news/long-story-slug/news), or an article
    # marker followed by an ID token (ynetnews.com/article/rknp200t5fg).
    if any(sg.count("-") >= 3 and len(sg) >= 20 for sg in segs):
        return True
    return bool(re.search(r"/(article|articles|story|stories|news|a|p)/[a-z0-9_]*\d[a-z0-9_]{5,}(/|$|\.)",
                          path.lower()))


SENT = re.compile(r"(?<=[.!?])[\"'”’]?\s+(?=[A-Z\"“‘])")


def clean(s):
    # Some sites double-encode entities in meta tags (&amp;apos;), so unescape once more.
    s = str(s or "")
    if "&" in s:
        s = html.unescape(s)
    return " ".join(s.split())


def strip_site(title):
    for sep in (" | ", " - ", " – ", " — ", " :: "):
        if sep in title:
            head, tail = title.rsplit(sep, 1)
            if len(tail) < 40 and len(head) > 20:
                return head
    return title


BOILER = re.compile(r"Official websites use \.gov|A \.gov website belongs|Secure \.gov websites use HTTPS|"
                    r"An official website of the United States government|Here.s how you know|"
                    r"Share sensitive information only on official", re.I)


def unboiler(text):
    """Drop US government site banners that some pages put before the article."""
    return " ".join(s for s in SENT.split(text or "") if not BOILER.search(s)).strip()


_BYNAME = r"(?:[A-Z](?:[a-z]|['\u2019][A-Z]|\.)[\w.'\u2019-]*\s?)"
BYLINE = re.compile(r"^\s*By\s+(" + _BYNAME + r"{1,4}(?:(?:,\s*|\s*and\s+)" + _BYNAME + r"{1,4}){0,3})")


def page_authors(ld, m, body=""):
    """Who wrote the article: its JSON-LD author, the author meta tags, else the "By ..." line its text opens
    with. Names only (no profile addresses, no outlet), at most five."""
    raw = []
    a = ld.get("author") or ld.get("creator")
    for x in (a if isinstance(a, list) else [a]):
        raw.append(x.get("name") if isinstance(x, dict) else x)
    for k in ("author", "article:author", "parsely-author", "sailthru.author", "dc.creator", "byl", "twitter:creator"):
        raw.append(m.get(k))
    if not any(isinstance(x, str) and x.strip() and "/" not in x for x in raw):
        b = BYLINE.match(body or "")
        raw.append(b.group(1) if b else None)
    out = []
    for x in raw:
        if not isinstance(x, str) or "/" in x or "@" in x[:1]:
            continue
        for n in re.split(r",|\band\b|&|;|\|", re.sub(r"^\s*by\s+", "", clean(x), flags=re.I)):
            n = n.strip(" .")
            if 3 <= len(n) <= 60 and 2 <= len(n.split()) <= 5 and not re.search(r"\d|staff|news|agency|editor|desk|team|reporter", n, re.I) \
                    and n.lower() not in (o.lower() for o in out):
                out.append(n)
    return out[:5]


def extract(url, text, src, anchor="", orig=None):
    pg = parse(text)
    pg.paras = [x for x in pg.paras if not BOILER.search(x)]
    pg.blocks = [x for x in pg.blocks if not BOILER.search(x)]
    ld = ld_article(pg.jsonld)
    m = pg.meta
    title = strip_site(clean(ld.get("headline") or m.get("og:title") or m.get("twitter:title")
                             or pg.h1 or pg.title or anchor))
    site = clean(m.get("og:site_name") or src.get("name") or "").lower()
    if anchor and len(clean(anchor)) >= 25 and (title.lower() == site or len(title.split()) <= 3):
        # The page title is just the site name. The link text or sitemap headline is better.
        title = clean(anchor)
    if len(title) < 15:
        return None
    descr = clean(m.get("og:description") or m.get("description")
                  or m.get("twitter:description") or ld.get("description") or "")
    # Try every structured date in order and take the first that parses.
    raws = [ld.get("datePublished"), m.get("article:published_time"),
            m.get("og:article:published_time"), m.get("datepublished"), m.get("pubdate"),
            m.get("publishdate"), m.get("date"), m.get("dc.date"), m.get("dc.date.issued"),
            m.get("parsely-pub-date"), m.get("sailthru.date"), ld_any_date(pg.jsonld)] + pg.times[:2]
    pub, est = next((t for t in map(parse_dt, raws) if t), None), 0
    if pub is None:
        pub = text_date(text)
    if pub is None:
        pub, est = url_date(url) or (url_date(orig) if orig else None), 1
    if pub is None:
        pub, est = visible_date(text)
    if pub is None:
        pub, est = time.time(), 2
    # Some sites ship a stub articleBody or lay text out without <p>. Take the fullest.
    paras = clean(" ".join(pg.paras))
    body = max((clean(ld.get("articleBody") or ""), paras), key=len)
    if len(body) < 400:
        body = max((body, clean(" ".join(pg.blocks))), key=len)
    lede = " ".join(SENT.split(body)[:3])[:600] if body else descr
    section = ld.get("articleSection") or m.get("article:section") or ""
    if isinstance(section, list):
        section = ", ".join(map(str, section))
    authors = page_authors(ld, m, body)
    final_url = canon(join(url, pg.canonical)) if pg.canonical else url
    if not is_article(final_url, src):
        final_url = url
    return {
        "id": hashlib.sha1(final_url.encode()).hexdigest()[:16],
        "url": final_url, "source": src["name"], "title": title, "descr": descr[:600],
        "lede": lede or descr, "body": body[:6000], "section": clean(section)[:80],
        "published": min(pub, time.time()), "fetched": time.time(), "est": est, "image": page_image(final_url, m, ld),
        "tier": src.get("tier", 1), "links": pg.links, "authors": authors,
        # The outlet's own "updated" time, when the page gives one.
        "updated": next((t for t in map(parse_dt, [ld.get("dateModified"), m.get("article:modified_time"), m.get("og:updated_time"),
                                                   m.get("datemodified"), m.get("last-modified"), m.get("dc.date.modified")]) if t), None),
    }


# ================================================================ source registry

BLOCK = set("""youtube.com youtu.be x.com twitter.com t.co facebook.com fb.com instagram.com
tiktok.com linkedin.com reddit.com threads.net bsky.app telegram.org t.me whatsapp.com
google.com goo.gl news.google.com apple.com apps.apple.com play.google.com amazon.com
wikipedia.org wikimedia.org archive.org archive.ph bit.ly ow.ly tinyurl.com github.com
flickr.com pinterest.com spotify.com soundcloud.com vimeo.com dailymotion.com gettyimages.com
shutterstock.com substack.com medium.com wordpress.com blogspot.com doubleclick.net
googletagmanager.com cloudflare.com akamaihd.net mailchimp.com eventbrite.com patreon.com
paypal.com gofundme.com""".split())

TLD_CC = {"uk": "UK", "gov": "US", "mil": "US", "us": "US", "edu": "US"}


def guess_cc(host):
    tld = host.rsplit(".", 1)[-1]
    if tld in TLD_CC:
        return TLD_CC[tld]
    return tld.upper() if len(tld) == 2 else ""


def blocked(host):
    return any(host == b or host.endswith("." + b) for b in BLOCK)


# ================================================================ article pictures

# Flash and Immediate entries in a PDF carry one small picture: the publisher's own share image
# (og:image, twitter:image or the article's JSON-LD image). Pictures in the page body, where ads sit,
# are never taken, and ad hosts, logos, placeholders, icons, banners and tracking pixels are refused.
# Kept as JPEG or PNG: Chrome prints a JPEG into the PDF as it is but unpacks a WebP to raw pixels,
# 10 to 20 times its size, and keeps a PNG photo near its full size. Servers are asked for JPEG first;
# a WebP, and a PNG over IMG_MAX, are redrawn as a JPEG.
IMG_LEVELS = ("FLASH", "IMMEDIATE")
IMG_MAX = 300_000      # bytes per picture as downloaded
IMG_BIG_MAX = 600_000  # a WebP or PNG: one over IMG_MAX is redrawn as a JPEG, which shrinks it
IMG_PER_DOC = 8
# Lighter pictures (Data use): new pictures are redrawn this wide, at this JPEG quality, before they are
# kept. A PDF prints one about a third of a page wide, where 640 px is still sharp.
PIC_LIGHT_W, PIC_LIGHT_Q, PIC_LIGHT_BYTES = 640, 0.7, 80_000
IMG_DOC_BYTES = 1_500_000  # pictures per PDF, all told
IMG_AD_HOSTS = ("doubleclick.net", "googlesyndication.com", "googleadservices.com", "adservice.google.com",
                "amazon-adsystem.com", "taboola.com", "outbrain.com", "criteo.com", "criteo.net", "adnxs.com",
                "moatads.com", "pubmatic.com", "rubiconproject.com", "scorecardresearch.com", "revcontent.com",
                "mgid.com", "zemanta.com", "teads.tv", "yieldmo.com", "facebook.com", "fbcdn.net", "gravatar.com")
IMG_JUNK = re.compile(r"logo|placeholder|default|fallback|sprite|favicon|icon|avatar|blank|spacer|pixel|1x1|"
                      r"no[-_]?image|masthead|badge|banner", re.I)
IMG_CACHE = {}  # picture address -> data: URI, the newest 24; the rest wait in data/pics
PIC_DIR = os.path.join(DATA, "pics")
PIC_DAYS = 8
IMG_TRIED = set()  # headline pages read for a picture


def img_url_ok(u):
    p = urlparse(u or "")
    h = (p.hostname or "").lower()
    return (p.scheme in ("http", "https") and len(u) <= 600 and bool(h) and not private_host(h)
            and not any(h == x or h.endswith("." + x) for x in IMG_AD_HOSTS)
            and not re.search(r"\.(svg|gif|ico|avif)$", p.path, re.I) and not IMG_JUNK.search(p.path))


def page_image(url, m, ld):
    """The article's share image from its meta tags or JSON-LD, or "" when it has none worth taking."""
    im = ld.get("image")
    for _ in range(3):
        if isinstance(im, list):
            im = im[0] if im else None
        elif isinstance(im, dict):
            im = im.get("url") or im.get("contentUrl")
    for c in (m.get("og:image:secure_url"), m.get("og:image"), m.get("og:image:url"), im,
              m.get("twitter:image"), m.get("twitter:image:src")):
        u = join(url, c.strip()) if isinstance(c, str) and c.strip() else ""
        if img_url_ok(u):
            return u
    return ""


def img_size(raw):
    """(width, height) of a JPEG, PNG or WebP, or None for anything else."""
    try:
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            kind = raw[12:16]
            if kind == b"VP8 ":
                return int.from_bytes(raw[26:28], "little") & 0x3FFF, int.from_bytes(raw[28:30], "little") & 0x3FFF
            if kind == b"VP8L":
                bits = int.from_bytes(raw[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b"VP8X":
                return int.from_bytes(raw[24:27], "little") + 1, int.from_bytes(raw[27:30], "little") + 1
            return None
        if raw[:3] == b"\xff\xd8\xff":
            i = 2
            while i + 9 < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                mk = raw[i + 1]
                if mk == 0xFF or mk == 0x01 or 0xD0 <= mk <= 0xD8:
                    i += 1 if mk == 0xFF else 2
                    continue
                if 0xC0 <= mk <= 0xCF and mk not in (0xC4, 0xC8, 0xCC):
                    return int.from_bytes(raw[i + 7:i + 9], "big"), int.from_bytes(raw[i + 5:i + 7], "big")
                i += 2 + int.from_bytes(raw[i + 2:i + 4], "big")
    except (IndexError, ValueError):
        pass
    return None


def redraw_jpeg(raw, mime, width=960, quality=0.8):
    """A picture redrawn as a JPEG by headless Chrome (on a canvas, at most width px wide, at this
    quality), or None without Chrome or when it fails. Nothing goes out to the network: the picture is
    handed over in the page itself."""
    path = browser_bin()
    if not path or host_strain():
        return None
    work = os.path.join(DATA, "pdf")
    os.makedirs(work, exist_ok=True)
    src = os.path.join(work, "webp.html")
    page = ("<!doctype html><meta charset=utf-8><body><script>const i=new Image();i.onload=()=>{"
            f"const w=Math.min({int(width)},i.naturalWidth),h=Math.round(i.naturalHeight*w/i.naturalWidth),c=document.createElement('canvas');"
            "c.width=w;c.height=h;const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,w,h);x.drawImage(i,0,0,w,h);"
            f"document.body.textContent='JPEG['+c.toDataURL('image/jpeg',{float(quality)})+']'}};"
            f"i.src='data:{mime};base64,{base64.b64encode(raw).decode('ascii')}';</script>")
    args = [path, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--mute-audio", "--disable-background-networking", "--disable-component-update",
            "--disable-sync", "--disable-breakpad", "--no-pings", "--virtual-time-budget=5000",
            f"--user-data-dir={os.path.join(DATA, 'chrome')}", "--dump-dom", pathlib.Path(src).resolve().as_uri()]
    with BROWSER_LOCK:
        try:
            with open(src, "w", encoding="utf-8") as f:
                f.write(page)
            p = subprocess.run(args, capture_output=True, timeout=40, **NEW_GROUP)
        except (OSError, subprocess.TimeoutExpired) as e:
            log(f"picture: not redrawn as a JPEG: {e}")
            return None
    m = re.search(rb"JPEG\[data:image/jpeg;base64,([A-Za-z0-9+/=]+)\]", p.stdout)
    return base64.b64decode(m.group(1)) if m else None


def fetch_image(u):
    """A picture's bytes, up to one byte over its limit. The reply's stated type sets the limit and
    its stated length is checked first, so a picture plainly too big is left unread."""
    with NET_SLOTS:
        with open_url(u, 15, {"Accept": "image/jpeg,image/png;q=0.9,image/webp;q=0.8"}) as r:
            ct = (r.headers.get("Content-Type") or "").lower()
            cap = IMG_BIG_MAX if "webp" in ct or "png" in ct else IMG_MAX
            n = r.headers.get("Content-Length") or ""
            if n.isdigit() and int(n) > cap:
                return b""
            return read_body(r, cap + 1)


def pic_held(u):
    """Whether a picture is on disk already (or was refused before): reading it downloads nothing."""
    base = os.path.join(PIC_DIR, hashlib.sha1(u.encode()).hexdigest()[:24])
    return u in IMG_CACHE or any(os.path.exists(base + ext) for ext in (".jpg", ".png", ".no"))

















# ================================================================ the host machine
# Piquet shares a small machine (a Pi, often) with whatever else runs on it. Heavy work (Chrome pages,
# PDF printing, story traces and the other optional pulls) waits while the machine is hot, short of
# memory or disk, or already busy, so Piquet never pushes it over. Briefs, alerts and the core news
# pulls still run. Thresholds can be changed in config.json under "machine".
HOST_DEFAULT = {"max_load": 1.5, "max_cpu_pct": 92, "min_mem_mb": 300, "min_disk_mb": 1500, "max_temp_c": 78}
_CPU = {"last": None, "pct": None}


def os_memory():
    """{"MemTotal", "MemAvailable"} in bytes on Linux, Windows and macOS; {} when unknown."""
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("tpage", ctypes.c_ulonglong), ("apage", ctypes.c_ulonglong),
                            ("tvirt", ctypes.c_ulonglong), ("avirt", ctypes.c_ulonglong), ("aext", ctypes.c_ulonglong)]
            m = MS()
            m.len = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return {"MemTotal": m.total, "MemAvailable": m.avail}
            return {}
        if sys.platform == "darwin":
            total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout)
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
            page = int(re.search(r"page size of (\d+)", out).group(1))
            pages = lambda k: int((re.search(rf"{k}:\s+(\d+)", out) or [0, 0])[1])
            return {"MemTotal": total, "MemAvailable": page * (pages("Pages free") + pages("Pages inactive") + pages("Pages speculative"))}
        mem = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                mem[k] = int(v.split()[0]) * 1024
        return mem
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return {}


def cpu_busy():
    """Windows has no load average: the share of CPU time busy since the last look, from GetSystemTimes."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        idle, kern, user = (ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong())
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            return _CPU["pct"]
        now = (idle.value, kern.value + user.value)  # kernel time includes idle time
        last = _CPU["last"]
        _CPU["last"] = now
        if last and now[1] > last[1]:
            _CPU["pct"] = round(100 * (1 - (now[0] - last[0]) / (now[1] - last[1])), 1)
        return _CPU["pct"]
    except (OSError, AttributeError, ValueError):
        return None
HOST = {"at": 0, "view": None, "strain": None, "since": 0}


def host_view():
    """CPU load, memory, disk and temperature now, against the thresholds. Cached for 10 seconds."""
    if time.time() - HOST["at"] < 10 and HOST["view"]:
        return HOST["view"]
    lim = dict(HOST_DEFAULT, **(CFG.get("machine") or {}))
    cpus = os.cpu_count() or 1
    try:
        load = os.getloadavg()
    except (OSError, AttributeError):
        load = None
    mem = os_memory()
    du = shutil.disk_usage(DATA if os.path.isdir(DATA) else ROOT)
    temp = None
    for zone in ("/sys/class/thermal/thermal_zone0/temp",):
        try:
            with open(zone) as f:
                temp = int(f.read().strip()) / 1000
        except (OSError, ValueError):
            pass
    busy = cpu_busy() if load is None else None
    v = {"cpus": cpus, "load": [round(x, 2) for x in load] if load else None,
         "load_per_cpu": round(load[0] / cpus, 2) if load else None, "cpu_pct": busy,
         "mem_total": mem.get("MemTotal"), "mem_free": mem.get("MemAvailable"),
         "disk_total": du.total, "disk_free": du.free, "temp_c": temp, "limits": lim}
    why = []
    if v["load_per_cpu"] is not None and v["load_per_cpu"] > lim["max_load"]:
        why.append(f"busy (load {load[0]:.1f} on {cpus} cores)")
    if busy is not None and busy > lim["max_cpu_pct"]:
        why.append(f"busy (CPU {busy:.0f}%)")
    if v["mem_free"] is not None and v["mem_free"] < lim["min_mem_mb"] * 1e6:
        why.append(f"short of memory ({v['mem_free'] / 1e6:.0f} MB free)")
    if du.free < lim["min_disk_mb"] * 1e6:
        why.append(f"short of disk ({du.free / 1e9:.1f} GB free)")
    if temp is not None and temp >= lim["max_temp_c"]:
        why.append(f"hot ({temp:.0f} °C)")
    v["strain"] = ", ".join(why) or None
    if v["strain"] and not HOST["strain"]:
        HOST["since"] = time.time()
        record("system", "host", "warn", f"Machine is {v['strain']}: Chrome, PDFs, traces and optional pulls wait until it recovers")
    elif HOST["strain"] and not v["strain"]:
        record("system", "host", "ok", "Machine recovered: heavy work resumes")
    HOST.update(at=time.time(), view=v, strain=v["strain"])
    v["since"] = HOST["since"] if v["strain"] else 0
    return v


def host_strain():
    """Why heavy work should wait on this machine now, or None."""
    return host_view()["strain"]


def host_hard_strain():
    """host_strain without plain busyness: short of memory or disk, or hot. A busy CPU only slows work down; these
    can break it or the machine, so a brief's PDF still prints while pulls keep the CPU busy."""
    s = host_strain()
    hard = [x for x in (s or "").split(", ") if x and not x.startswith("busy")]
    return ", ".join(hard) or None


# Everything above is shared: `from piquet.core import *` brings every name, underscored ones too.


# ================================================================ recently deleted 
# A deleted report goes to Recently deleted for TRASH_DAYS, whole, and Restore puts it back as it was; the purge
# empties what is older. Each kind names its table and columns, so a restore writes the same row back.
TRASH_DAYS = 30
TRASH_KINDS = {"report": ("reports", ("id", "title", "created", "data")),
               "preport": ("reports_p", ("id", "owner", "created", "data"))}


def _trash_table(c):
    c.execute("CREATE TABLE IF NOT EXISTS trash(kind TEXT, id TEXT, deleted REAL, title TEXT, row TEXT, PRIMARY KEY(kind, id))")


def trash_put(kind, rid, title=""):
    """Move one row to Recently deleted. Returns its title, or raises LookupError when there is no such row."""
    table, cols = TRASH_KINDS[kind]
    c = db()
    with c:
        _trash_table(c)
        r = c.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id=?", (rid,)).fetchone()
        if not r:
            raise LookupError("Nothing with that id to delete.")
        row = dict(zip(cols, r))
        if not title:
            title = row.get("title") or ""
            if not title:
                try:
                    title = (json.loads(row.get("data") or "{}") or {}).get("title") or ""
                except (ValueError, TypeError):
                    title = ""
        c.execute("INSERT OR REPLACE INTO trash VALUES(?,?,?,?,?)", (kind, rid, time.time(), title or rid, json.dumps(row)))
        c.execute(f"DELETE FROM {table} WHERE id=?", (rid,))
    return title or rid


def trash_list(kind=None):
    c = db()
    with c:
        _trash_table(c)
        rows = c.execute("SELECT kind, id, deleted, title FROM trash" + (" WHERE kind=?" if kind else "") + " ORDER BY deleted DESC LIMIT 200",
                         (kind,) if kind else ()).fetchall()
    return [{"kind": k, "id": i, "deleted": d, "title": t, "until": d + TRASH_DAYS * 86400, "label": TRASH_LABEL.get(k, k)} for k, i, d, t in rows]


def trash_restore(kind, rid):
    """Put a deleted row (or a deleted map, graphic, dossier...) back where it was. Refuses when something has taken
    its place since."""
    if kind not in TRASH_KINDS and kind not in TRASH_HOOKS:
        raise LookupError("Nothing like that can be restored.")
    c = db()
    try:
        with c:
            _trash_table(c)
            r = c.execute("SELECT row, title FROM trash WHERE kind=? AND id=?", (kind, rid)).fetchone()
        if not r:
            raise LookupError("That is no longer in Recently deleted.")
        row = json.loads(r[0])
        if kind in TRASH_HOOKS:
            # Files go back first (refused when something is at their place), then the kind's own step.
            for orig, _ in row.get("files") or []:
                if os.path.exists(orig):
                    raise ValueError("Something with that id is already there.")
            hook = TRASH_HOOKS[kind].get("check")
            if hook:
                hook(rid, row)
            for orig, kept in row.get("files") or []:
                if os.path.exists(kept):
                    os.makedirs(os.path.dirname(orig), exist_ok=True)
                    shutil.move(kept, orig)
            hook = TRASH_HOOKS[kind].get("restore")
            if hook:
                hook(rid, row)
            with c:
                c.execute("DELETE FROM trash WHERE kind=? AND id=?", (kind, rid))
            shutil.rmtree(os.path.join(TRASH_DIR, kind, _trash_slug(rid)), ignore_errors=True)
            return r[1]
        table, cols = TRASH_KINDS[kind]
        with c:
            if c.execute(f"SELECT 1 FROM {table} WHERE id=?", (rid,)).fetchone():
                raise ValueError("Something with that id is already there.")
            c.execute(f"INSERT INTO {table}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", tuple(row.get(k) for k in cols))
            c.execute("DELETE FROM trash WHERE kind=? AND id=?", (kind, rid))
        return r[1]
    finally:
        c.close()


def trash_expire(days=None):
    """Empty what has been in Recently deleted longer than TRASH_DAYS, kept files with it. Returns how many went."""
    cut = time.time() - (days or TRASH_DAYS) * 86400
    c = db()
    try:
        with c:
            _trash_table(c)
            old = c.execute("SELECT kind, id FROM trash WHERE deleted < ?", (cut,)).fetchall()
            n = c.execute("DELETE FROM trash WHERE deleted < ?", (cut,)).rowcount
    finally:
        c.close()
    for kind, rid in old:
        if kind in TRASH_HOOKS:
            shutil.rmtree(os.path.join(TRASH_DIR, kind, _trash_slug(rid)), ignore_errors=True)
    return n


# Kinds kept as files or as entries of a list: a map and its pictures (a book with its pages), a map book's pages,
# a graphic, a dossier, a publication, a saved layout. Each registers {"check": fn(id, row), "restore": fn(id, row)}:
# check refuses before anything moves, restore puts the entry back once the files are.
TRASH_DIR = os.path.join(DATA, "trash")
TRASH_HOOKS = {}
# What a device needs to see and restore each kind in Recently deleted.
TRASH_NEED = {"report": "ab:notes", "preport": "ab:notes", "map": "ab:maps", "mapbook": "ab:maps", "graphic": "ab:maps",
              "dossier": "ab:dossiers", "pub": "ab:editorial", "layout": ("ab:editorial", "ab:dossiers")}
TRASH_LABEL = {"report": "Report", "preport": "Report", "map": "Map", "mapbook": "Map book pages", "graphic": "Graphic",
               "dossier": "Dossier", "pub": "Publication", "layout": "Saved layout"}


def _trash_slug(rid):
    return re.sub(r"[^\w.-]", "_", str(rid))[:80] or "x"


def trash_keep(kind, rid, title, files=(), **extra):
    """Move files (and keep anything else needed to put them back) into Recently deleted as one entry."""
    if kind not in TRASH_HOOKS:
        raise LookupError("Nothing like that can be deleted to Recently deleted.")
    home = os.path.join(TRASH_DIR, kind, _trash_slug(rid))
    shutil.rmtree(home, ignore_errors=True)
    moved = []
    for i, p in enumerate(f for f in files if f and os.path.exists(f)):
        os.makedirs(home, exist_ok=True)
        kept = os.path.join(home, f"{i}-{os.path.basename(p.rstrip(os.sep))}")
        shutil.move(p, kept)
        moved.append([p, kept])
    row = dict(extra, files=moved)
    c = db()
    try:
        with c:
            _trash_table(c)
            c.execute("INSERT OR REPLACE INTO trash VALUES(?,?,?,?,?)", (kind, str(rid), time.time(), title or str(rid), json.dumps(row)))
    finally:
        c.close()
    return title or str(rid)


# ================================================================ editor revisions, save conflicts, provenance 
# Every editor's save keeps a revision: a copy of the whole document as saved, compressed. Saves by the same person
# within REV_GAP of the revision they started fold into it, so typing does not make hundreds; a revision is kept
# REV_KEEP deep and REV_MAX_BYTES at most a document (the newest always). An editor saved by its Save button keeps
# every save as its own revision. Restore saves the old copy as a new
# revision, so nothing restored over is lost. The original document stays where it always was: revisions only add.
REV_GAP = 300
REV_KEEP = 60
REV_MAX_BYTES = 24_000_000
# kind: {"label", "need" (the ability to read and restore it), "get": fn(id) -> doc, "put": fn(id, doc, actor) -> doc,
#        "fold": False for editors saved by a Save button, where each save is its own revision (maps, dossiers)}
REV_KINDS = {}
# Who is saving: set by the server for each request (the device's name, "Host" on this computer); "" in Piquet's own
# background work. Saves and provenance read it when they are not told.
_ACTOR = threading.local()


def edit_actor(name=None):
    if name is not None:
        _ACTOR.name = str(name or "")[:80]
    return getattr(_ACTOR, "name", "")


class EditConflict(Exception):
    """A save made on an older copy than the one kept: someone (another tab, another device) saved since."""
    def __init__(self, cur, msg="This changed somewhere else since you opened it."):
        super().__init__(msg)
        self.cur = cur


def edit_v(old, b):
    """The save count a document gets on this save. A save that names the count it was opened at (v) and finds a
    newer one kept is refused with the kept copy, unless it says force (Keep mine). A page that names none (an older
    page still open) saves as before."""
    cur = int((old or {}).get("v") or 0)
    base = b.get("v") if isinstance(b, dict) else None
    if old and base is not None and base != "" and not b.get("force"):
        try:
            base = int(base)
        except (TypeError, ValueError):
            raise ValueError("The page's copy has no save count.")
        if base != cur:
            raise EditConflict(old)
    return cur + 1


def _rev_table(c):
    c.execute("CREATE TABLE IF NOT EXISTS revisions(kind TEXT, id TEXT, rev INTEGER, at REAL, since REAL, actor TEXT, note TEXT, size INTEGER, data BLOB, PRIMARY KEY(kind, id, rev))")


def _rev_raw(doc):
    return json.dumps({k: v for k, v in (doc or {}).items() if k not in ("updated", "v")}, sort_keys=True, ensure_ascii=False)


def rev_put(kind, oid, doc, actor="", note=""):
    """Keep this saved copy as a revision. Returns the revision's number."""
    if kind not in REV_KINDS or not oid:
        return 0
    actor = actor or edit_actor()
    raw = json.dumps(doc, ensure_ascii=False)
    now, same = time.time(), _rev_raw(doc)
    c = db()
    try:
        with c:
            _rev_table(c)
            last = c.execute("SELECT rev, since, actor, note, data FROM revisions WHERE kind=? AND id=? ORDER BY rev DESC LIMIT 1", (kind, oid)).fetchone()
            if last and _rev_raw(json.loads(zlib.decompress(last[4]))) == same and not note:
                return last[0]
            blob = zlib.compress(raw.encode("utf-8"), 6)
            fold = REV_KINDS[kind].get("fold", True)
            if fold and last and not note and not last[3] and last[2] == actor and now - (last[1] or 0) < REV_GAP:
                c.execute("UPDATE revisions SET at=?, size=?, data=? WHERE kind=? AND id=? AND rev=?", (now, len(raw), blob, kind, oid, last[0]))
                rev = last[0]
            else:
                rev = (last[0] if last else 0) + 1
                c.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?,?)", (kind, oid, rev, now, now, actor or "", note or "", len(raw), blob))
            rows = c.execute("SELECT rev, length(data) FROM revisions WHERE kind=? AND id=? ORDER BY rev DESC", (kind, oid)).fetchall()
            total, drop = 0, []
            for i, (r, n) in enumerate(rows):
                total += n
                if i and (i >= REV_KEEP or total > REV_MAX_BYTES):
                    drop.append(r)
            if drop:
                c.executemany("DELETE FROM revisions WHERE kind=? AND id=? AND rev=?", [(kind, oid, r) for r in drop])
        return rev
    finally:
        c.close()


def rev_list(kind, oid):
    c = db()
    try:
        with c:
            _rev_table(c)
            rows = c.execute("SELECT rev, at, since, actor, note, size FROM revisions WHERE kind=? AND id=? ORDER BY rev DESC", (kind, oid)).fetchall()
    finally:
        c.close()
    return [{"rev": r, "at": a, "since": s_, "actor": who, "note": nt, "size": n} for r, a, s_, who, nt, n in rows]


def rev_get(kind, oid, rev):
    c = db()
    try:
        with c:
            _rev_table(c)
            r = c.execute("SELECT data FROM revisions WHERE kind=? AND id=? AND rev=?", (kind, oid, int(rev))).fetchone()
    finally:
        c.close()
    if not r:
        raise LookupError("That revision is no longer kept.")
    return json.loads(zlib.decompress(r[0]))


def rev_drop(kind, oid):
    c = db()
    try:
        with c:
            _rev_table(c)
            c.execute("DELETE FROM revisions WHERE kind=? AND id=?", (kind, oid))
    finally:
        c.close()


DIFF_SKIP = ("updated", "created", "v", "prov", "thumb", "wormhole")


def _diff_label(x):
    if isinstance(x, dict):
        for k in ("name", "title", "label", "text", "place", "value", "t", "kind", "id"):
            if x.get(k) not in (None, ""):
                return re.sub(r"<[^>]+>", " ", str(x[k])).strip()[:60]
    return re.sub(r"<[^>]+>", " ", str(x)).strip()[:60]


def _diff_short(v):
    if isinstance(v, (dict, list)):
        return f"{len(v)} item{'s' if len(v) != 1 else ''}" if isinstance(v, list) else "settings"
    s_ = re.sub(r"<[^>]+>", " ", "" if v is None else str(v))
    s_ = re.sub(r"\s+", " ", s_).strip()
    return (s_[:80] + "…") if len(s_) > 80 else s_ or "(empty)"


def doc_diff(a, b, path="", out=None, limit=80):
    """What changed from a to b, in words: [{"where", "what": changed|added|removed, "from", "to"}]. Lists of items with
    ids are matched by id; other lists by position."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(dict.fromkeys(list(a) + list(b))):
            if k in DIFF_SKIP or len(out) >= limit:
                continue
            w = f"{path}.{k}" if path else k
            if k not in a:
                out.append({"where": w, "what": "added", "from": "", "to": _diff_short(b[k])})
            elif k not in b:
                out.append({"where": w, "what": "removed", "from": _diff_short(a[k]), "to": ""})
            elif a[k] != b[k]:
                doc_diff(a[k], b[k], w, out, limit)
        return out
    if isinstance(a, list) and isinstance(b, list):
        ida = all(isinstance(x, dict) and x.get("id") for x in a) and all(isinstance(x, dict) and x.get("id") for x in b)
        if ida and (a or b):
            A, B = {x["id"]: x for x in a}, {x["id"]: x for x in b}
            for k, x in A.items():
                if k not in B:
                    out.append({"where": path, "what": "removed", "from": _diff_label(x), "to": ""})
            for k, x in B.items():
                if k not in A:
                    out.append({"where": path, "what": "added", "from": "", "to": _diff_label(x)})
                elif {q: v for q, v in A[k].items() if q not in DIFF_SKIP} != {q: v for q, v in x.items() if q not in DIFF_SKIP}:
                    out.append({"where": path, "what": "changed", "from": _diff_label(A[k]), "to": _diff_label(x)})
            return out[:limit]
        if all(not isinstance(x, (dict, list)) for x in a + b):
            out.append({"where": path, "what": "changed", "from": _diff_short(a), "to": _diff_short(b)})
            return out
        for i in range(max(len(a), len(b))):
            if len(out) >= limit:
                break
            w = f"{path}[{i + 1}]"
            if i >= len(a):
                out.append({"where": w, "what": "added", "from": "", "to": _diff_label(b[i])})
            elif i >= len(b):
                out.append({"where": w, "what": "removed", "from": _diff_label(a[i]), "to": ""})
            elif a[i] != b[i]:
                doc_diff(a[i], b[i], w, out, limit)
        return out
    if a != b:
        out.append({"where": path, "what": "changed", "from": _diff_short(a), "to": _diff_short(b)})
    return out


def rev_compare(kind, oid, rev, against=None):
    """What restoring revision `rev` would change in the copy kept now (or in revision `against`)."""
    if kind not in REV_KINDS:
        raise LookupError("Nothing like that keeps revisions.")
    old = rev_get(kind, oid, rev)
    cur = rev_get(kind, oid, against) if against else REV_KINDS[kind]["get"](oid)
    return {"rev": int(rev), "against": int(against) if against else None, "changes": doc_diff(cur, old)}


def rev_restore(kind, oid, rev, actor=""):
    """Put revision `rev` back as the kept copy. It saves as a new revision, so the copy it replaced stays in history."""
    if kind not in REV_KINDS:
        raise LookupError("Nothing like that keeps revisions.")
    doc = rev_get(kind, oid, rev)
    REV_KINDS[kind]["get"](oid)            # LookupError when it was deleted: restore it from Recently deleted first
    out = REV_KINDS[kind]["put"](oid, doc, actor)
    rev_put(kind, oid, out, actor, f"Restored revision {int(rev)}")
    return out


# Object-level provenance: every mark, callout, note or shape on a map, graphic or board carries
# prov = {"by", "at", "how", "src"?, "eby"?, "eat"?}: who added it, when, how (drawn, typed, imported, from a source,
# made by Piquet, copied, restored, or "earlier": there before provenance was kept), where it came from when it came from
# somewhere, and who last changed it and when. The page may say how and where; who and when are the server's.
PROV_HOW = ("drawn", "typed", "imported", "source", "generated", "copied", "restored", "earlier")


def prov_src(v):
    if not isinstance(v, dict):
        return None
    out = {}
    u = str(v.get("url") or "")
    if re.match(r"https?://", u):
        out["url"] = u[:1000]
    for k, n in (("name", 160), ("file", 160), ("publisher", 120)):
        if v.get(k):
            out[k] = re.sub(r"[\x00-\x1f]", " ", str(v[k]))[:n]
    if re.fullmatch(r"[0-9a-f]{16,64}", str(v.get("sha") or "")):
        out["sha"] = str(v["sha"])
    return out or None


def prov_clean(p):
    """A provenance record as kept (from a revision being restored: trusted, but still checked)."""
    if not isinstance(p, dict):
        return None
    out = {"by": str(p.get("by") or "")[:80], "at": p.get("at") if isinstance(p.get("at"), (int, float)) else None,
           "how": p.get("how") if p.get("how") in PROV_HOW else "earlier"}
    if prov_src(p.get("src")):
        out["src"] = prov_src(p.get("src"))
    if p.get("eby") is not None and isinstance(p.get("eat"), (int, float)):
        out.update(eby=str(p["eby"])[:80], eat=p["eat"])
    return out


def prov_items(new, old, actor, how="drawn", key="id", trust=False):
    """Stamp each item of `new` with its provenance, kept from `old` for items already there (and marked edited when
    they changed). trust: the items come from Piquet's own revision (a restore), so what they say of themselves stands
    for items not there now. Returns `new`."""
    olds = {x.get(key): x for x in old or [] if isinstance(x, dict) and x.get(key)}
    now = round(time.time(), 1)
    actor = actor or edit_actor()
    for x in new or []:
        if not isinstance(x, dict):
            continue
        given = x.get("prov") if isinstance(x.get("prov"), dict) else {}
        o = olds.get(x.get(key))
        if o is not None:
            p = dict(o["prov"]) if isinstance(o.get("prov"), dict) else {"by": "", "at": None, "how": "earlier"}
            if {k: v for k, v in o.items() if k != "prov"} != {k: v for k, v in x.items() if k != "prov"}:
                p.update(eby=actor or "", eat=now)
        elif trust and prov_clean(given):
            p = prov_clean(given)
        else:
            p = {"by": actor or "", "at": now, "how": given.get("how") if given.get("how") in PROV_HOW and given.get("how") != "earlier" else how}
            src = prov_src(given.get("src"))
            if src:
                p["src"] = src
        x["prov"] = p
    return new


# ================================================================ sends that go once 
# Each send dialog carries a key of its own: a second press, a double tap or a retried request with the same key
# gets the first send's answer instead of sending again. A failed send frees its key, so Retry sends. Kept 30 minutes.
_ONCE = {}
_ONCE_LOCK = threading.Lock()
ONCE_SECS = 1800


class AlreadySending(Exception):
    pass


def send_once(key, fn):
    """Run fn() once for `key` (falsy: always run). Returns (result, again): again is True when this key already sent."""
    key = str(key or "")[:80]
    if not key:
        return fn(), False
    now = time.time()
    with _ONCE_LOCK:
        for k in [k for k, v in _ONCE.items() if now - v["at"] > ONCE_SECS]:
            _ONCE.pop(k, None)
        got = _ONCE.get(key)
        if got and got["state"] == "running":
            raise AlreadySending("That send is already going out.")
        if got and got["state"] == "done":
            return got["out"], True
        _ONCE[key] = {"state": "running", "at": now}
    try:
        out = fn()
    except BaseException:
        with _ONCE_LOCK:
            _ONCE.pop(key, None)
        raise
    with _ONCE_LOCK:
        _ONCE[key] = {"state": "done", "at": time.time(), "out": out}
    return out, False


__all__ = [k for k, v in list(globals().items()) if not k.startswith('__') and type(v).__name__ != 'module']
