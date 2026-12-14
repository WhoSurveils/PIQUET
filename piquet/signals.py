"""Signals: what changed in each theater in the last 24 hours, measured against its usual day, from what Piquet already
holds (the battle records, incidents, NASA FIRMS heat spots, tracker posts, S2's CIP reports), and the sources added to
feed it later. Downloads nothing of its own.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, csv, html, io, json, math, os, re, threading, time, zipfile, zlib
from datetime import timezone
from urllib.parse import quote, urlencode, urljoin
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.cip import *  # noqa: F401,F403
from piquet.pages import *  # noqa: F401,F403
from piquet.reports import *  # noqa: F401,F403
from piquet.notify import *  # noqa: F401,F403
from piquet.settings import *  # noqa: F401,F403
from piquet.briefs import *  # noqa: F401,F403
from piquet.editions import *  # noqa: F401,F403
from piquet.traces import *  # noqa: F401,F403
from piquet.fingerprints import *  # noqa: F401,F403
from piquet.profiles import *  # noqa: F401,F403
from piquet.balance import *  # noqa: F401,F403

_SHARED = set(globals())

# ================================================================ ground each week (ISW)
# ISW and AEI's Critical Threats Project's assessed Russian-held ground, read once a day (piquet/warroom.py), kept copy
# by copy as a grid of cells TERR_STEP degrees across (about 0.8 km² at the front), so each copy can be set against the
# one before with no geometry library. Russian ground is ISW's Assessed Russian-Controlled Terrain, what Russia held before
# 24 February 2022 and its Assessed Russian Advances (ISW's own weekly figures count advances too; control is redrawn only
# now and then, advances daily). Gained is ground added to it since the copy before, lost is ground taken off it (a move on
# the ground or a reassessment), with the net, by copy and by week, the ground held and advanced into apart, and a map
# layer shading only what changed. ISW's map has no dates of its own, so the record starts with the first copy kept.
TERR_STEP = 0.01
TERR_BOX = ISW_BOX
TERR_NC = int(round((TERR_BOX[2] - TERR_BOX[0]) / TERR_STEP))
TERR_NR = int(round((TERR_BOX[3] - TERR_BOX[1]) / TERR_STEP))
TERR_KEEP = 400            # copies kept
TERR_GAIN, TERR_LOSS = "#C0392B", "#1F6FB2"
TERR_PAGE = "https://understandingwar.org/"


def terr_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS terr(pub TEXT PRIMARY KEY, at REAL, held REAL, adv REAL, gain REAL, loss REAL, prev TEXT, cells TEXT, advc TEXT)")
    return c


def terr_ring_area(flat):
    return sum(flat[i] * flat[(i + 3) % len(flat)] - flat[(i + 2) % len(flat)] * flat[i + 1] for i in range(0, len(flat), 2)) / 2


def terr_fill(rings):
    """The grid cells inside these rings, as a set of row * TERR_NC + col: each ring filled by scanning row by row
    through each cell's middle, outer rings added and holes (ArcGIS winds them the other way) taken away."""
    lon0, lat0 = TERR_BOX[0], TERR_BOX[1]
    outer, holes = set(), set()
    for flat in rings:
        if len(flat) < 6:
            continue
        rows = defaultdict(list)
        n = len(flat) // 2
        for i in range(n):
            x1, y1 = flat[2 * i], flat[2 * i + 1]
            x2, y2 = flat[2 * ((i + 1) % n)], flat[2 * ((i + 1) % n) + 1]
            if y1 == y2:
                continue
            ya, yb = min(y1, y2), max(y1, y2)
            r0 = max(0, math.ceil((ya - lat0) / TERR_STEP - 0.5))
            r1 = min(TERR_NR - 1, math.ceil((yb - lat0) / TERR_STEP - 0.5) - 1)
            for r in range(r0, r1 + 1):
                y = lat0 + (r + 0.5) * TERR_STEP
                rows[r].append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        mine = set()
        for r, xs in rows.items():
            xs.sort()
            for a, b in zip(xs[0::2], xs[1::2]):
                c0 = max(0, math.ceil((a - lon0) / TERR_STEP - 0.5))
                c1 = min(TERR_NC - 1, math.floor((b - lon0) / TERR_STEP - 0.5))
                mine.update(range(r * TERR_NC + c0, r * TERR_NC + c1 + 1))
        (holes if terr_ring_area(flat) > 0 else outer).update(mine)
    return outer - holes


def terr_km2(cells):
    """The area of a set of cells, each its width shrunk by the cosine of its latitude."""
    per = {}
    tot = 0.0
    side = TERR_STEP * 111.32
    for i in cells:
        r = i // TERR_NC
        if r not in per:
            per[r] = side * side * math.cos(math.radians(TERR_BOX[1] + (r + 0.5) * TERR_STEP))
        tot += per[r]
    return tot


def terr_pack(cells):
    """A set of cells as runs, compressed: [[row, col0, col1, ...], ...]."""
    runs, by = [], defaultdict(list)
    for i in sorted(cells):
        by[i // TERR_NC].append(i % TERR_NC)
    for r, cs in by.items():
        row, start, last = [r], cs[0], cs[0]
        for c_ in cs[1:]:
            if c_ != last + 1:
                row += [start, last]
                start = c_
            last = c_
        runs.append(row + [start, last])
    return base64.b64encode(zlib.compress(json.dumps(runs, separators=(",", ":")).encode(), 9)).decode()


def terr_unpack(s):
    out = set()
    if not s:
        return out
    for row in json.loads(zlib.decompress(base64.b64decode(s))):
        r = row[0]
        for a, b in zip(row[1::2], row[2::2]):
            out.update(range(r * TERR_NC + a, r * TERR_NC + b + 1))
    return out


def terr_record(pub, layers):
    """Keep one ISW copy as cells and set it against the copy before. Returns its row, or None when already kept."""
    if not pub or not layers:
        return None
    c = terr_db()
    if c.execute("SELECT 1 FROM terr WHERE pub=?", (pub,)).fetchone():
        return None
    held = terr_fill((layers.get("control") or []) + (layers.get("pre2022") or []))
    adv = terr_fill(layers.get("advance") or []) - held
    prev = c.execute("SELECT pub, cells, advc FROM terr WHERE pub < ? ORDER BY pub DESC LIMIT 1", (pub,)).fetchone()
    gain = loss = None
    ground = held | adv
    if prev:
        old = terr_unpack(prev[1]) | terr_unpack(prev[2])
        gain, loss = round(terr_km2(ground - old), 1), round(terr_km2(old - ground), 1)
    row = (pub, time.time(), round(terr_km2(held), 1), round(terr_km2(adv), 1), gain, loss, prev[0] if prev else "", terr_pack(held), terr_pack(adv))
    with c:
        c.execute("INSERT OR REPLACE INTO terr VALUES(?,?,?,?,?,?,?,?,?)", row)
        c.execute("DELETE FROM terr WHERE pub NOT IN (SELECT pub FROM terr ORDER BY pub DESC LIMIT ?)", (TERR_KEEP,))
    # A copy older than one kept later (kept out of order): the later one is set against it again.
    nxt = c.execute("SELECT pub, cells, advc FROM terr WHERE pub > ? ORDER BY pub LIMIT 1", (pub,)).fetchone()
    if nxt:
        new = terr_unpack(nxt[1]) | terr_unpack(nxt[2])
        with c:
            c.execute("UPDATE terr SET gain=?, loss=?, prev=? WHERE pub=?", (round(terr_km2(new - ground), 1), round(terr_km2(ground - new), 1), pub, nxt[0]))
    return {"pub": pub, "held": row[2], "adv": row[3], "gain": gain, "loss": loss, "prev": row[6]}


def terr_seed():
    """The copy on disk, kept if it is not yet (the first time, and whenever a read was missed)."""
    d = isw_data()
    if d and d.get("pub_date"):
        try:
            return terr_record(d["pub_date"], d.get("layers") or {})
        except Exception as e:
            log(f"ground: {e}")
    return None


def terr_view():
    """Ground by copy and by week: what Russia gained, what it lost, the net, and the ground held and advanced into at the
    end of each week, with the latest copy's date."""
    rows = terr_db().execute("SELECT pub, held, adv, gain, loss, prev FROM terr ORDER BY pub").fetchall()
    if not rows:
        return {"copies": [], "weeks": [], "first": "", "latest": None, "page": TERR_PAGE}
    copies = [{"pub": p, "held": h, "adv": a, "gain": g_, "loss": l_, "prev": pv, "net": None if g_ is None else round(g_ - l_, 1)} for p, h, a, g_, l_, pv in rows]
    weeks = {}
    for x in copies:
        d = datetime.strptime(x["pub"], "%Y-%m-%d").date()
        mon = d - timedelta(days=d.weekday())
        w = weeks.setdefault(mon.isoformat(), {"week": mon.isoformat(), "to": (mon + timedelta(days=6)).isoformat(), "gain": 0.0, "loss": 0.0,
                                                "copies": 0, "held": None, "adv": None, "compared": 0})
        w["copies"] += 1
        w["held"], w["adv"] = x["held"], x["adv"]
        if x["gain"] is not None:
            w["gain"] += x["gain"]
            w["loss"] += x["loss"]
            w["compared"] += 1
    ws = sorted(weeks.values(), key=lambda w: w["week"], reverse=True)
    for w in ws:
        w.update(gain=round(w["gain"], 1), loss=round(w["loss"], 1), net=round(w["gain"] - w["loss"], 1))
    return {"copies": copies[::-1][:60], "weeks": ws[:26], "first": copies[0]["pub"], "latest": copies[-1], "page": TERR_PAGE}


def terr_change(days=7):
    """(gained, lost, from, to): the cells added to and taken off Russian ground between the latest copy and the newest copy at
    least `days` before it (or the first copy kept)."""
    c = terr_db()
    last = c.execute("SELECT pub, cells, advc FROM terr ORDER BY pub DESC LIMIT 1").fetchone()
    if not last:
        return set(), set(), "", ""
    cut = (datetime.strptime(last[0], "%Y-%m-%d").date() - timedelta(days=days)).isoformat()
    base = c.execute("SELECT pub, cells, advc FROM terr WHERE pub <= ? ORDER BY pub DESC LIMIT 1", (cut,)).fetchone() or \
        c.execute("SELECT pub, cells, advc FROM terr WHERE pub < ? ORDER BY pub LIMIT 1", (last[0],)).fetchone()
    if not base:
        return set(), set(), "", last[0]
    new, old = terr_unpack(last[1]) | terr_unpack(last[2]), terr_unpack(base[1]) | terr_unpack(base[2])
    return new - old, old - new, base[0], last[0]


def terr_layer(box, proj):
    """The Ground changed layer of a map reaching Ukraine: ground Russia gained in red, lost in blue, between
    the latest ISW copy and the one a week before. ("", [], "") when there is nothing to show."""
    if not (box[0] < TERR_BOX[2] and box[2] > TERR_BOX[0] and box[1] < TERR_BOX[3] and box[3] > TERR_BOX[1]):
        return "", [], ""
    gained, lost, a, b = terr_change()
    if not a or not (gained or lost):
        return "", [], ""
    lon0, lat0 = TERR_BOX[0], TERR_BOX[1]
    marks = []
    for cells, col, what in ((gained, TERR_GAIN, "Gained by Russia"), (lost, TERR_LOSS, "Lost by Russia")):
        by = defaultdict(list)
        for i in cells:
            by[i // TERR_NC].append(i % TERR_NC)
        j = mark_data(k=f"Ground changed (ISW), {what.lower()}", h=f"{terr_km2(cells):,.0f} km² {what.lower()}", d=f"{a} to {b}",
                      x="From ISW and AEI's Critical Threats Project's assessed control of terrain, the copies Piquet kept; "
                        "a change can be a reassessment as well as a move on the ground.", s="ISW", u=TERR_PAGE)
        rects = []
        for r, cs in by.items():
            cs.sort()
            start = last = cs[0]
            for c_ in cs[1:] + [None]:
                if c_ is not None and c_ == last + 1:
                    last = c_
                    continue
                x0, y0 = proj(lat0 + (r + 1) * TERR_STEP, lon0 + start * TERR_STEP)
                x1, y1 = proj(lat0 + r * TERR_STEP, lon0 + (last + 1) * TERR_STEP)
                rects.append(f"M{x0:.1f} {y0:.1f}H{x1:.1f}V{y1:.1f}H{x0:.1f}Z")
                if c_ is not None:
                    start = last = c_
        if rects:
            marks.append(f'<path d="{"".join(rects)}" fill="{col}" fill-opacity=".8" stroke="{col}" stroke-width=".3" data-mk="ground"{j}/>')
    leg = [map_swatch(TERR_GAIN, f"Ground Russia gained, {a} to {b}: {terr_km2(gained):,.0f} km²", shape="area", key="ground"),
           map_swatch(TERR_LOSS, f"Ground Russia lost: {terr_km2(lost):,.0f} km²", shape="area", key="ground")]
    return map_layer("ground", marks), leg, f"Ground changed: ISW copies of {a} and {b}"


# ================================================================ PLA activity around Taiwan and Japan
# Taiwan's Ministry of National Defense posts a report each morning of the PLA aircraft, navy ships and official ships
# detected around Taiwan in the 24 hours to 6 a.m., how many aircraft crossed the median line and entered which parts of
# its ADIZ, and balloons, with a track map. Japan's Joint Staff lists each release on Chinese and Russian aircraft and
# ships near Japan (their types and route are in its title; the release itself is a PDF with a map). Both are read once a
# day with the official feeds: Japan's press index (about 95 KB, every release since it began). Taiwan's site refuses
# automated reads (robots.txt: Disallow /, checked 2026-11-29), so its reports come only from pages the reader saves in a
# browser and imports (pla_import); its figures may be reused with credit (OGDL-Taiwan 1.0).
# Figures are the governments' own; Japan's titles are put into English from Piquet's word list, the Japanese kept.
MND_LIST = "https://www.mnd.gov.tw/en/news/plaactlist"
MND_BASE = "https://www.mnd.gov.tw"
JS_INDEX = "https://www.mod.go.jp/js/press/index.html"
JS_BASE = "https://www.mod.go.jp"
JS_INDEX_MB = 0.1
PLA_FILL_DAYS = 90
PLA_EVERY = 20 * 3600
PLA_FILL = {"run": False, "stop": False}
JS_WHO = [("推定中国", "Presumed Chinese"), ("中国", "Chinese"), ("ロシア", "Russian"), ("北朝鮮", "North Korean")]
JS_KIND = [("無人機", "drone"), ("海警", "coast guard"), ("艦艇", "navy ships"), ("機", "aircraft")]
JS_WORDS = {
    "ルーヤンⅢ": "Luyang III destroyer", "ルーヤンⅡ": "Luyang II destroyer", "ルーヤン": "Luyang destroyer", "レンハイ": "Renhai destroyer",
    "ジャンカイⅡ": "Jiangkai II frigate", "ジャンカイ": "Jiangkai frigate", "ジャンダオ": "Jiangdao corvette", "フユ": "Fuyu supply ship",
    "フチ": "Fuchi supply ship", "ドンディアオ": "Dongdiao intelligence ship", "ユージャオ": "Yuzhao landing ship", "ユーティンⅡ": "Yuting II landing ship",
    "ユーティン": "Yuting landing ship", "シャン": "Shang submarine", "ソン": "Song submarine", "遼寧": "aircraft carrier Liaoning",
    "山東": "aircraft carrier Shandong", "福建": "aircraft carrier Fujian", "海警船": "China Coast Guard ship", "推定中国無人機": "presumed Chinese drone",
    "無人機": "drone", "キロ": "Kilo submarine", "スラバ": "Slava cruiser", "ウダロイⅠ": "Udaloy I destroyer", "ウダロイ": "Udaloy destroyer",
    "ステレグシチー": "Steregushchiy frigate", "ヴィシニャ": "Vishnya intelligence ship", "アリゲーターⅣ": "Alligator IV landing ship",
    "アリゲーター": "Alligator landing ship", "ロプーチャ": "Ropucha landing ship", "ドゥブナ": "Dubna supply ship", "バクラザン": "Baklazhan rescue tug",
    "グリシャⅤ": "Grisha V corvette", "ソブレメンヌイ": "Sovremenny destroyer", "沖縄本島－宮古島間": "between Okinawa and Miyako",
    "沖縄本島－宮古島": "Okinawa–Miyako", "沖宮": "Okinawa–Miyako", "宗谷海峡": "Soya Strait", "対馬海峡": "Tsushima Strait",
    "津軽海峡": "Tsugaru Strait", "大隅海峡": "Osumi Strait", "奄美大島－横当島間": "between Amami Oshima and Yokoate", "与那国島－台湾間": "between Yonaguni and Taiwan",
    "東シナ": "East China Sea", "東シナ海": "East China Sea", "日本海": "Sea of Japan", "太平洋": "Pacific", "オホーツク海": "Sea of Okhotsk",
    "北西進": "heading northwest", "北東進": "heading northeast", "南東進": "heading southeast", "南西進": "heading southwest",
    "与那国島－西表島": "between Yonaguni and Iriomote", "与那国島～西表島": "between Yonaguni and Iriomote", "与那国島": "Yonaguni",
    "西表島": "Iriomote", "宮古島": "Miyako", "石垣島": "Ishigaki", "沖縄本島": "Okinawa", "奄美大島": "Amami Oshima", "横当島": "Yokoate",
    "尖閣諸島": "Senkaku Islands", "対馬": "Tsushima", "台湾": "Taiwan",
    "北進": "heading north", "南進": "heading south", "東進": "heading east", "西進": "heading west", "間": "",
}


def pla_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS pla_tw(day TEXT PRIMARY KEY, aircraft INT, ships INT, official INT, entered INT, crossed INT, balloons INT, "
              "zones TEXT, win TEXT, text TEXT, url TEXT, map TEXT, read REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS pla_js(id TEXT PRIMARY KEY, day TEXT, who TEXT, kind TEXT, types TEXT, route TEXT, title TEXT, en TEXT, url TEXT)")
    return c


def mnd_text(page):
    """A report page's own words, between its issuing line and its keywords, one line each."""
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", t))
    t = re.sub(r"[ \t　]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    a, b = t.find("Issuing Authority"), t.find("Keywords")
    return t[a:b if b > a else None].strip() if a >= 0 else ""


def mnd_num(rx, text):
    m = re.search(rx, text, re.I)
    return int(m.group(1)) if m else 0


def mnd_read(page, url):
    """One of Taiwan's daily reports as a row: its date, counts and zones, its words as published, its map's address."""
    body = mnd_text(page)
    d = re.search(r"\n(20\d\d)\.(\d\d)\.(\d\d)\n", "\n" + page.replace("<", "\n<")) or re.search(r"(20\d\d)\.(\d\d)\.(\d\d)", body + page)
    if not body or not d:
        return None
    day = f"{d.group(1)}-{d.group(2)}-{d.group(3)}"
    flat = re.sub(r"\s+", " ", body)
    win = (re.search(r"Date\s*[:：]\s*(.*?)\s*(?:二、|2\.)", flat) or [None, ""])[1].strip(" .")
    act = (re.search(r"PLA activities\s*[:：]\s*(.*?)(?:Keywords|$)", flat) or [None, flat])[1].strip()
    if not re.search(r"PLA aircraft|PLAN (?:ships|vessels)|official ship", act, re.I):
        return None
    aircraft = mnd_num(r"(\d+)\s+(?:sorties? of\s+)?PLA aircraft", act)
    ships = mnd_num(r"(\d+)\s+PLAN\s+(?:ships?|vessels?)", act)
    official = mnd_num(r"(\d+)\s+official ships?", act)
    m = re.search(r"(\d+)\s+(?:out\s+)?of\s+(?:the\s+)?(?:\d+\s+)?(?:sorties?|aircraft)\s+((?:crossed the median line[^.]*?and\s+)?entered)", act, re.I) \
        or re.search(r"(\d+)\s+(?:out\s+)?of\s+(?:the\s+)?(?:\d+\s+)?(?:sorties?|aircraft)\s+(crossed the median line)", act, re.I)
    entered = int(m.group(1)) if m and "entered" in m.group(2) else 0
    crossed = int(m.group(1)) if m and "median" in m.group(2) else 0
    zones = (re.search(r"entered Taiwan.s\s+(.*?)\s+ADIZ", act) or [None, ""])[1]
    balloons = mnd_num(r"(\d+)\s+PRC balloons?", act)
    mp = re.findall(r'(/NewUpload/[^"\']+?\.(?:jpg|png))', page, re.I)
    return {"day": day, "aircraft": aircraft, "ships": ships, "official": official, "entered": entered, "crossed": crossed, "balloons": balloons,
            "zones": zones, "win": win, "text": act[:1500], "url": url, "map": MND_BASE + quote(mp[-1], safe="/%") if mp else ""}


def mnd_save(rows):
    if rows:
        c = pla_db()
        with c:
            c.executemany("INSERT OR REPLACE INTO pla_tw VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          [(r["day"], r["aircraft"], r["ships"], r["official"], r["entered"], r["crossed"], r["balloons"], r["zones"], r["win"],
                            r["text"], r["url"], r["map"], time.time()) for r in rows])


def js_title(title):
    """A Joint Staff release title in parts: who, what kind, the types and the route, in Piquet's English."""
    who = next((en for ja, en in JS_WHO if ja in title), "")
    kind = next((en for ja, en in JS_KIND if ja in title.split("について")[0]), "")
    inner = re.findall(r"[（(](.*?)[）)]", title)
    types, route = [], []
    for part in inner:
        bits = re.split(r"[／/]", part)
        types += [x.strip() for x in re.split(r"[、・,]", bits[0]) if x.strip()]
        route += [x.strip() for x in bits[1:] if x.strip()]
    tr = lambda s: next((JS_WORDS[k] for k in sorted(JS_WORDS, key=len, reverse=True) if s == k), None) or js_words(s)
    head = f"{who} {kind}".strip()
    en = head[:1].upper() + head[1:] + (": " + ", ".join(tr(t) for t in types) if types else "") + ("; " + "; ".join(tr(r) for r in route) if route else "")
    return who, kind, types, route, en


def js_words(s):
    """Japanese words to English from the word list, longest first; words not on it stay as they are."""
    for k in sorted(JS_WORDS, key=len, reverse=True):
        if k in s:
            s = s.replace(k, (" " + JS_WORDS[k] + " ") if JS_WORDS[k] else " ")
    return re.sub(r"\s+", " ", s).strip()


def js_read(page):
    """Every release on the press index about Chinese, Russian or North Korean aircraft and ships."""
    rows = []
    for href, inner in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', page, re.S):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
        m = re.match(r"(20\d\d)年(\d\d?)月(\d\d?)日\s*(?:公表)?\s*(.*)", text)
        if not m or "動向" not in m.group(4):
            continue
        title = m.group(4).strip()
        who, kind, types, route, en = js_title(title)
        if not who:
            continue
        rows.append({"id": href.rsplit("/", 1)[-1], "day": f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}", "who": who, "kind": kind,
                     "types": types, "route": route, "title": title, "en": en, "url": urljoin(JS_BASE, href)})
    return rows


def pla_cycle(force=False):
    """Once a day: Taiwan's newest reports and Japan's press index."""
    if not plugins().get("pla", True):
        return {}
    cur = kv_get("pla") or {}
    if not force and time.time() - cur.get("at", 0) < PLA_EVERY:
        return cur
    errs = {}
    try:
        _, page = fetch(JS_INDEX)
        rows = js_read(page)
        if not rows:
            raise ValueError("Japan's Joint Staff index no longer lists its releases the way Piquet reads them")
        c = pla_db()
        with c:
            c.executemany("INSERT OR REPLACE INTO pla_js VALUES(?,?,?,?,?,?,?,?,?)",
                          [(r["id"], r["day"], r["who"], r["kind"], json.dumps(r["types"], ensure_ascii=False), json.dumps(r["route"], ensure_ascii=False),
                            r["title"], r["en"], r["url"]) for r in rows])
    except (PullStopped, DataCapReached):
        raise
    except Exception as e:
        errs["Japan"] = str(e)[:200]
    cur = {"at": time.time(), "errors": errs}
    kv_set("pla", cur)
    for k, v in errs.items():
        log(f"PLA activity: {k}: {v}")
    return cur


def pla_fill_plan(days=PLA_FILL_DAYS):
    """Nothing to read: Taiwan's reports are imported from saved pages (its site refuses automated reads)."""
    return 0, 0


def pla_estimate():
    return [{"label": "Japan's Joint Staff press index, read once a day", "mb": round(JS_INDEX_MB * FRAMING, 2), "basis": "estimate"}]


PLA_REFUSED = "Taiwan's site refuses automated reads: save its reports in a browser and import them on the theater."
PLA_IMPORT_MAX = 5_000_000


def pla_saved_url(page):
    """The address a saved report page came from, as the browser wrote it (saved-from note, canonical link), or ""."""
    for rx in (r"saved from url=\(\d+\)(https?://\S+?)\s*-->", r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"',
               r'<meta[^>]+property="og:url"[^>]+content="([^"]+)"', r'href="(/en/news/plaact/\d+)"'):
        m = re.search(rx, page, re.I)
        if m:
            u = m.group(1)
            return MND_BASE + u if u.startswith("/") else u
    return MND_LIST


def pla_import(data, name=""):
    """One of Taiwan's daily report pages, saved in the reader's browser: read, kept, and the day it covers returned."""
    if len(data) > PLA_IMPORT_MAX:
        raise ValueError(f"That file is over {PLA_IMPORT_MAX // 1_000_000} MB.")
    page = data.decode("utf-8", "replace")
    r = mnd_read(page, pla_saved_url(page))
    if not r:
        raise ValueError(f"{name or 'That file'} is not one of Taiwan's daily PLA activity reports.")
    mnd_save([r])
    record("pull", "pla", "ok", f"Taiwan's PLA report for {r['day']} imported from a saved page")
    return {"day": r["day"], **pla_view()}


def pla_fill_start(days=PLA_FILL_DAYS):
    """Retired with Taiwan's automated reads; kept so an old button or the baseline plan gets the reason."""
    raise ValueError(PLA_REFUSED)


def pla_fill_state():
    st = kv_get("pla_fill") or {}
    return {**st, "run": PLA_FILL["run"]}


def pla_view(days=30):
    """Taiwan's reports and Japan's releases of the last days, newest first, for a theater's or command's section."""
    c = pla_db()
    since = (datetime.now(TZ).date() - timedelta(days=days)).isoformat()
    tw = [dict(zip(("day", "aircraft", "ships", "official", "entered", "crossed", "balloons", "zones", "win", "text", "url", "map"), r))
          for r in c.execute("SELECT day, aircraft, ships, official, entered, crossed, balloons, zones, win, text, url, map FROM pla_tw WHERE day >= ? ORDER BY day DESC", (since,))]
    js = [dict(zip(("day", "who", "kind", "types", "route", "title", "en", "url"), r[:5] + r[5:])) for r in
          c.execute("SELECT day, who, kind, types, route, title, en, url FROM pla_js WHERE day >= ? ORDER BY day DESC, id DESC", (since,))]
    for x in js:
        x["types"], x["route"] = json.loads(x["types"] or "[]"), json.loads(x["route"] or "[]")
    first = c.execute("SELECT MIN(day) FROM pla_tw").fetchone()[0] or ""
    n_js = c.execute("SELECT COUNT(*) FROM pla_js").fetchone()[0]
    return {"tw": tw, "js": js, "first": first, "n_js": n_js, "days": days, "fill": pla_fill_state(), "read": (kv_get("pla") or {}).get("at"),
            "errors": (kv_get("pla") or {}).get("errors") or {}, "on": plugins().get("pla", True),
            "refused": PLA_REFUSED,
            "sources": [{"name": "Taiwan Ministry of National Defense, PLA activities (OGDL-Taiwan 1.0)", "url": MND_LIST},
                        {"name": "Japan Joint Staff, press releases", "url": JS_INDEX}]}


# ================================================================ military aircraft (adsb.lol)
# adsb.lol's open API (data under the Open Database License) lists the military aircraft its volunteers' receivers hear,
# worldwide, in one small reply (about 10 KB compressed). Off until the reader picks how often to read it (every 5, 15,
# 30 or 60 minutes, its monthly data shown first). Each read keeps the aircraft with a position, 7 days, so each theater
# shows those seen inside its frame over the last day by role (tankers, surveillance, transports, fighters, helicopters),
# its map their last positions and the tracks of tankers and surveillance aircraft, and its Last 24h how many it saw.
# Only aircraft that broadcast are heard: most military aircraft over a war zone do not, so none seen is not none there.
AIR_API = "https://api.adsb.lol/v2/mil"
AIR_PAGE = "https://adsb.lol/"
AIR_GLOBE = "https://globe.adsb.lol/?icao={}"
AIR_KB = 12                # one read, compressed, before any is measured
AIR_PACES = (0, 5, 15, 30, 60)
AIR_KEEP = 7
AIR_SHOW_HOURS = 2         # last positions drawn on a map
AIR_TRACK_HOURS = 6        # tracks drawn for tankers and surveillance aircraft
AIR_SYM = {"tanker": "APMFKB--", "isr": "APMFR---", "transport": "APMFC---", "fighter": "APMFF---", "heli": "APMH----", "other": "APM-----"}
AIR_ROLES = {"tanker": ("Tankers", "#D35400"), "isr": ("Surveillance and command", "#8E44AD"), "transport": ("Transports", "#2E86C1"),
             "fighter": ("Fighters, bombers and trainers", "#C0392B"), "heli": ("Helicopters", "#16A085"), "other": ("Other or not given", "#7F8C8D")}
# ICAO type designators by role, from the ICAO list as Piquet reads it; a type not here is Other.
AIR_TYPES = {
    "tanker": "K35R K35E KC46 K46 KC10 DC10 KC30 K30 A332 MRTT A310 K767 C130T KC2 KC39 IL78",
    "isr": "E3TF E3CF E767 E6 R135 RC35 P8 P8A P3 E2 E2D E7 E737 E7WT E8 U2 Q4 RQ4 GLHK Q9 MQ9 EP3 A50 IL20",
    "transport": "C17 C5 C5M C30J C130 C30 A400 C27J C2 C295 CN35 C160 IL76 Y20 AN12 AN26 C40 B737 B738 B752 B762 A321 GLF5 GLF6 C37 C32 C560 D328 DH8B",
    "fighter": "F16 F15 F18 F18S F35 F22 EUFI TOR RFAL GRIF HAWK TEX2 T6 T38 T7 PC21 PC9 M346 L39 AJET SU27 SU30 SU35 J10 J11 MIG29 A10 B1 B2 B52 TU95 TU22 H6",
    "heli": "H60 H47 H64 UH1 B212 B412 EC35 EC45 AS32 AS65 NH90 H53 V22 EH10 LYNX A139 A169 MI8 MI17 MI24 EC25 PUMA",
}
AIR_ROLE = {t: role for role, ts in AIR_TYPES.items() for t in ts.split()}


def air_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS air(hex TEXT, ts REAL, lat REAL, lon REAL, alt INT, gs REAL, track REAL, flight TEXT, reg TEXT, type TEXT, role TEXT, sq TEXT, "
              "PRIMARY KEY(hex, ts))")
    c.execute("CREATE INDEX IF NOT EXISTS air_ts ON air(ts)")
    return c


# Live military aircraft and satellites, held off: turning both on froze the CIP's world map on every
# device. While True nothing is read, nothing is drawn and neither can be turned on; set False to bring them back.
LIVE_TRACKS_OFF = True
LIVE_OFF_MSG = "Live aircraft and satellites are turned off for now."


def air_every():
    """Minutes between reads, 0 when off."""
    if LIVE_TRACKS_OFF:
        return 0
    v = (kv_get("air") or {}).get("every", 0)
    return v if v in AIR_PACES else 0


def air_set(every):
    if LIVE_TRACKS_OFF:
        raise ValueError(LIVE_OFF_MSG)
    every = int(every)
    if every not in AIR_PACES:
        raise ValueError("Pick off, 5, 15, 30 or 60 minutes.")
    was = air_every()
    kv_set("air", {**(kv_get("air") or {}), "every": every})
    record("system", "aircraft", "info", "Military aircraft (adsb.lol): " + (f"read every {every} minutes" if every else "off"))
    if every and not was:
        # Turned on: the first read now, in the background, not at the end of the first wait.
        def first():
            try:
                air_cycle()
            except Exception as e:
                log(f"military aircraft: first read failed ({e})")
        threading.Thread(target=first, daemon=True, name="aircraft").start()
    return air_status()


def air_kb():
    """Kilobytes one read takes: the last ones measured, or AIR_KB."""
    got = (kv_get("air_state") or {}).get("kb") or []
    return (sum(got) / len(got)) if got else AIR_KB


def air_month_mb(every=None):
    every = air_every() if every is None else every
    return round(air_kb() * (30 * 24 * 60 / every) / 1000 * FRAMING, 1) if every else 0.0


def air_rows(d, now=None):
    """adsb.lol's reply as rows to keep: aircraft with a position heard in the last minute."""
    now = now or float(d.get("now") or time.time() * 1000) / 1000
    out = []
    for a in d.get("ac") or []:
        if "lat" not in a or "lon" not in a or float(a.get("seen_pos") or 0) > 60:
            continue
        t = str(a.get("t") or "").upper()
        alt = a.get("alt_baro")
        out.append((str(a.get("hex") or "")[:8], round(now - float(a.get("seen_pos") or 0)), float(a["lat"]), float(a["lon"]),
                    0 if alt == "ground" else int(alt or 0), float(a.get("gs") or 0), float(a.get("track") or 0), str(a.get("flight") or "").strip()[:10],
                    str(a.get("r") or "")[:12], t[:6], AIR_ROLE.get(t, "other"), str(a.get("squawk") or "")[:4]))
    return out


def air_cycle():
    """One read of adsb.lol's military list, when a pace is set."""
    if not air_every():
        return 0
    _, raw, _ = fetch_bytes(AIR_API, limit=4_000_000, timeout=40)
    st = kv_get("air_state") or {}
    d = json.loads(raw.decode("utf-8", "replace"))
    rows = air_rows(d)
    c = air_db()
    with c:
        c.executemany("INSERT OR IGNORE INTO air VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.execute("DELETE FROM air WHERE ts < ?", (time.time() - AIR_KEEP * 86400,))
    # What came over the line, compressed: about a 4.5th of the reply as read (measured on 15 November 2026).
    kb = ((st.get("kb") or []) + [round(len(raw) / 4.5 / 1000, 1)])[-20:]
    kv_set("air_state", {"at": time.time(), "n": len(rows), "all": len(d.get("ac") or []), "kb": kb})
    return len(rows)


def air_status():
    st = kv_get("air_state") or {}
    return {"every": air_every(), "paces": list(AIR_PACES), "at": st.get("at"), "n": st.get("n"), "all": st.get("all"),
            "month_mb": {str(p): air_month_mb(p) for p in AIR_PACES if p}, "page": AIR_PAGE}


def air_seen(box, hours=24):
    """Aircraft heard inside a frame over the last hours: each with its newest position and how often it was heard."""
    lon0, lat0, lon1, lat1 = box
    rows = air_db().execute("SELECT hex, MAX(ts), COUNT(*), flight, reg, type, role FROM air WHERE ts >= ? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? "
                            "GROUP BY hex ORDER BY MAX(ts) DESC", (time.time() - hours * 3600, lon0, lon1, lat0, lat1)).fetchall()
    return [{"hex": h, "last": ts, "n": n_, "flight": f, "reg": r, "type": t, "role": ro, "url": AIR_GLOBE.format(h)} for h, ts, n_, f, r, t, ro in rows]


def air_view(kind, key):
    """A theater's or command's military aircraft of the last day, by role, for its section."""
    if kind == "theater":
        th = [t for t in load_theaters() if t["id"] == key]
    else:
        ids = {x["id"] for x in com_theaters(key)}
        th = [t for t in load_theaters() if t["id"] in ids]
    if not th:
        raise LookupError("No such theater or command.")
    box = theater_box("w", th[0]["id"], th) if kind == "theater" else theater_box("c", key, th)
    seen = air_seen(box)
    roles = Counter(a["role"] for a in seen)
    return {**air_status(), "seen": seen[:200], "n": len(seen), "roles": [{"role": k, "label": AIR_ROLES[k][0], "color": AIR_ROLES[k][1], "n": roles.get(k, 0)}
                                                                      for k in AIR_ROLES if roles.get(k)]}


def air_track(hx, hours=AIR_TRACK_HOURS):
    """One aircraft's positions over the last hours, oldest first, for its card's track on a map."""
    hx = re.sub(r"[^0-9a-fA-F~]", "", str(hx or ""))[:8].lower()
    if not hx:
        return {"hex": "", "pts": []}
    rows = air_db().execute("SELECT ts, lat, lon, alt FROM air WHERE hex = ? AND ts >= ? ORDER BY ts", (hx, time.time() - hours * 3600)).fetchall()
    return {"hex": hx, "hours": hours, "pts": [[round(la, 4), round(lo, 4), int(ts), alt] for ts, la, lo, alt in rows]}


def air_layer(box, proj):
    """The Military aircraft layer: each aircraft's last position in the last AIR_SHOW_HOURS, an arrow along its track
    coloured by role, and the tracks of tankers and surveillance aircraft over AIR_TRACK_HOURS."""
    if LIVE_TRACKS_OFF or (not air_every() and not (kv_get("air_state") or {}).get("at")):
        return "", [], ""
    lon0, lat0, lon1, lat1 = box
    c = air_db()
    rows = c.execute("SELECT hex, ts, lat, lon, alt, gs, track, flight, reg, type, role FROM air WHERE ts >= ? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? ORDER BY ts",
                     (time.time() - AIR_TRACK_HOURS * 3600, lon0, lon1, lat0, lat1)).fetchall()
    if not rows:
        return "", [], ""
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    marks, used = [], Counter()
    for hx, pts in by.items():
        last = pts[-1]
        role = last[10]
        col = AIR_ROLES[role][1]
        if role in ("tanker", "isr") and len(pts) > 1:
            path = " ".join(f"{x:.1f},{y:.1f}" for x, y in (proj(p[2], p[3]) for p in pts))
            marks.append(f'<polyline points="{path}" fill="none" stroke="{col}" stroke-width="1.2" stroke-opacity=".7" stroke-dasharray="3 2" data-mk="air"/>')
        if last[1] < time.time() - AIR_SHOW_HOURS * 3600:
            continue
        used[role] += 1
        x, y = proj(last[2], last[3])
        when = datetime.fromtimestamp(last[1], timezone.utc).strftime("%-d %b %H:%M UTC")
        j = mark_data(k=f"Military aircraft (adsb.lol), {AIR_ROLES[role][0].lower()}", h=" ".join(x_ for x_ in (last[7], last[9], last[8]) if x_) or hx,
                      d=when, p=f"{last[2]:.3f}, {last[3]:.3f}",
                      x=f"{last[4]:,} ft, {last[5]:.0f} kt, heading {last[6]:.0f}°. Heard by adsb.lol's volunteers' receivers; most military aircraft do not broadcast, so none heard is not none there.",
                      s="adsb.lol (ODbL)", u=AIR_GLOBE.format(hx), air=hx, t=int(last[1]))
        a = "F" if str(hx).upper().startswith(("AE", "AF", "43C")) else "U"   # U.S. and U.K. military address blocks
        marks.append(f'<path d="M0,-5 L3.5,4 L0,2 L-3.5,4 Z" transform="translate({x:.1f},{y:.1f}) rotate({last[6]:.0f})" fill="{col}" stroke="#111" stroke-width=".4" data-mk="air" data-hex="{hx}" data-ts="{int(last[1])}"{j}'
                     f'{sym_attrs("S" + a + AIR_SYM.get(role, "APM-----"), SYM_WORD[a] + " " + AIR_ROLES[role][0].lower())}/>')
    if not used:
        return "", [], ""
    leg = [map_swatch(AIR_ROLES[k][1], f"{AIR_ROLES[k][0]} (adsb.lol)", n=used[k], key="air") for k in AIR_ROLES if used.get(k)]
    st = kv_get("air_state") or {}
    return map_layer("air", marks), leg, (f"Military aircraft: adsb.lol, read {datetime.fromtimestamp(st['at'], timezone.utc).strftime('%-d %b %H:%M UTC')}" if st.get("at") else "")


# ================================================================ internet outages (IODA)
# Georgia Tech's Internet Outage Detection and Analysis (IODA) watches each country's and region's internet four ways
# (the routes its networks announce, active probing, a network telescope and Google's traffic) and lists the outages it
# detects. Read every IODA_EVERY hours: the country and region outages of the last IODA_DAYS days (about 15 KB), and
# once a month its list of regions to tell which country each is in (about 90 KB). Kept 30 days. Each outage shows on its
# country's and theater's pages, as an incident in the pop-outs, as a map layer, and in the theater's Last 24h. IODA's
# data is its own (copyright Georgia Tech Research Corporation): outages are shown with its name and links to its pages.
IODA_API = "https://api.ioda.inetintel.cc.gatech.edu/v2"
IODA_PAGE = "https://ioda.inetintel.cc.gatech.edu/"
IODA_DASH = "https://ioda.inetintel.cc.gatech.edu/{kind}/{code}?from={a}&until={b}"
IODA_EVERY = 3 * 3600
IODA_DAYS = 3
IODA_KEEP = 30
IODA_MB = 0.02
IODA_COLOR = "#5D6D7E"
IODA_SRC = {"bgp": "routes announced (BGP)", "ping-slash24": "active probing", "merit-nt": "network telescope", "gtr": "Google traffic"}


def ioda_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS ioda(id TEXT PRIMARY KEY, country TEXT, cc TEXT, region TEXT, code TEXT, kind TEXT, start REAL, dur REAL, "
              "src TEXT, score REAL, read REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS ioda_country ON ioda(country, start)")
    return c


def ioda_cc_name(cc, fallback=""):
    """IODA's two-letter country code as the War Room names the country."""
    by = {v.upper(): k for k, v in FLAG_CC.items()}
    return by.get((cc or "").upper()) or country_name(fallback) or fallback


def ioda_regions():
    """{region code: (country code, country name)}, from IODA's list, kept a month."""
    kept = kv_get("ioda_regions") or {}
    if kept.get("map") and time.time() - kept.get("at", 0) < 30 * 86400:
        return kept["map"]
    _, raw, _ = fetch_bytes(f"{IODA_API}/entities/query?entityType=region&limit=20000", limit=8_000_000, timeout=90)
    m = {}
    for e in json.loads(raw.decode("utf-8", "replace")).get("data") or []:
        a = e.get("attrs") or {}
        if a.get("country_code") and a["country_code"] != "??":
            m[str(e["code"])] = [a["country_code"], a.get("country_name") or ""]
    kv_set("ioda_regions", {"at": time.time(), "map": m})
    return m


def ioda_rows(events, regions, now=None):
    """IODA's outage events as rows to keep, each placed in its country."""
    now = now or time.time()
    out = []
    for e in events:
        kind, _, code = str(e.get("location") or "").partition("/")
        if kind == "country":
            cc, region = code, ""
            country = ioda_cc_name(code, e.get("location_name") or "")
        elif kind == "region" and code in regions:
            cc, region = regions[code][0], e.get("location_name") or ""
            country = ioda_cc_name(cc, regions[code][1])
        else:
            continue
        start, dur = float(e.get("start") or 0), float(e.get("duration") or 0)
        if not start or not country:
            continue
        out.append((f"{kind}/{code}:{int(start)}:{e.get('datasource')}", country, cc, region, code, kind, start, dur,
                    str(e.get("datasource") or ""), float(e.get("score") or 0), now))
    return out


def ioda_cycle(force=False):
    """The country and region outages of the last few days."""
    if not plugins().get("ioda", True):
        return 0
    cur = kv_get("ioda") or {}
    if not force and time.time() - cur.get("at", 0) < IODA_EVERY - 300:
        return cur.get("n", 0)
    now = int(time.time())
    regions = ioda_regions()
    events = []
    for kind in ("country", "region"):
        _, raw, _ = fetch_bytes(f"{IODA_API}/outages/events?from={now - IODA_DAYS * 86400}&until={now}&entityType={kind}&limit=5000", limit=8_000_000, timeout=90)
        events += json.loads(raw.decode("utf-8", "replace")).get("data") or []
    rows = ioda_rows(events, regions)
    c = ioda_db()
    with c:
        c.executemany("INSERT OR REPLACE INTO ioda VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.execute("DELETE FROM ioda WHERE start + dur < ?", (time.time() - IODA_KEEP * 86400,))
    kv_set("ioda", {"at": time.time(), "n": len(rows)})
    return len(rows)


def ioda_events(countries, days=7):
    """Outages in these countries that ran in the last days, newest first: where, when, how long (or still going), which of
    IODA's ways saw it, and its IODA page."""
    countries = [c_ for c_ in countries if c_]
    if not countries:
        return []
    q = ",".join("?" * len(countries))
    since = time.time() - days * 86400
    rows = ioda_db().execute(f"SELECT country, cc, region, code, kind, start, dur, src, score, read FROM ioda WHERE country IN ({q}) AND start + dur >= ? "
                             f"ORDER BY start DESC", (*countries, since)).fetchall()
    out = []
    for country, cc, region, code, kind, start, dur, src, score, read in rows:
        going = start + dur >= read - 900   # ends within 15 minutes of the read: still going
        out.append({"country": country, "region": region, "kind": kind, "start": start, "end": None if going else start + dur, "going": going,
                    "hours": round(dur / 3600, 1), "src": IODA_SRC.get(src, src), "score": round(score),
                    "url": IODA_DASH.format(kind=kind, code=code, a=int(start - 6 * 3600), b=int(min(time.time(), start + dur + 6 * 3600)))})
    return out


def ioda_view(kind, key):
    """A theater's, command's or country's outages of the last 7 days."""
    if kind == "country":
        names = [key]
    elif kind == "theater":
        names = next((t.get("countries") or [] for t in load_theaters() if t["id"] == key), [])
    else:
        c_ = command_view(key) or {}
        names = c_.get("countries") or []
    ev = ioda_events(names)
    return {"events": ev[:200], "n": len(ev), "going": sum(1 for e in ev if e["going"]), "countries": len({e["country"] for e in ev}),
            "read": (kv_get("ioda") or {}).get("at"), "on": plugins().get("ioda", True), "page": IODA_PAGE}


def ioda_incidents(names, days=30):
    """Outages as incidents for a pop-out's Incidents page."""
    return [{"id": f"ioda:{e['country']}:{int(e['start'])}:{e['src']}", "kind": "outage", "label": "Internet outages (IODA)", "ts": e["start"],
             "headline": f"Internet outage{', ' + e['region'] if e['region'] else ''}, {e['country']}: " + ("still going" if e["going"] else f"{e['hours']:g} hours")
             + f", seen in {e['src']}", "url": e["url"], "place": e["region"] or e["country"], "src": "IODA", "exact": False, "gdelt": False}
            for e in ioda_events(list(names), days)]


def ioda_layer(box, proj):
    """Internet outages of the last 3 days in the countries inside a map, a mark at each country's middle sized by how many,
    the ones still going ringed. ("", [], "") if none."""
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    lon0, lat0, lon1, lat1 = box
    inside = [c_ for c_, p in COUNTRY_PTS.items() if lon0 <= p[1] <= lon1 and lat0 <= p[0] <= lat1]
    ev = ioda_events(inside, 3)
    if not ev:
        return "", [], ""
    by = defaultdict(list)
    for e in ev:
        by[e["country"]].append(e)
    marks = []
    for country, es in by.items():
        lat, lon = COUNTRY_PTS[country][:2]
        x, y = proj(lat, lon)
        going = sum(1 for e in es if e["going"])
        places = ", ".join(dict.fromkeys(e["region"] or "the whole country" for e in es))
        j = mark_data(k="Internet outages (IODA)", h=f"{country}: {len(es)} outage{'s' if len(es) != 1 else ''} in 3 days" + (f", {going} still going" if going else ""),
                      d=datetime.fromtimestamp(es[0]["start"], timezone.utc).strftime("newest from %-d %b %H:%M UTC"), p=places[:300],
                      x="; ".join(f"{e['region'] or country}: {'still going' if e['going'] else str(e['hours']) + ' h'}, {e['src']}" for e in es[:8]),
                      s="IODA, Georgia Tech", u=es[0]["url"])
        r = 4 + min(8, 2 * math.sqrt(len(es)))
        marks.append(f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" rx="2" fill="{IODA_COLOR}" fill-opacity=".75" '
                     f'stroke="{"#C0392B" if going else "#1B2631"}" stroke-width="{2 if going else .6}" data-mk="ioda"{j}/>')
    st = kv_get("ioda") or {}
    return (map_layer("ioda", marks), [map_swatch(IODA_COLOR, "Internet outages, last 3 days (IODA); red edge: still going", n=len(ev), shape="square", key="ioda")],
            f"Internet outages: IODA, read {datetime.fromtimestamp(st['at'], timezone.utc).strftime('%-d %b %H:%M UTC')}" if st.get("at") else "")


# ================================================================ travel advisories (State Department)
# The State Department's travel advisories, every country's level (1 exercise normal precautions, 2 increased caution,
# 3 reconsider travel, 4 do not travel), the risks it names and when it was last updated, from its own open feed
# (cadataapi.state.gov, about 100 KB, read once a day with the official feeds). A level that changes is kept with its
# date, so a raised level is told as a change; an ordered or authorized departure of U.S. staff, or an embassy's
# suspended operations, is picked out in the advisory's own words. On the country pop-outs, each theater, the War Room's
# list of changes, and the theater's Last 24h.
ADV_API = "https://cadataapi.state.gov/api/TravelAdvisories"
ADV_PAGE = "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html"
ADV_MB = 0.1
ADV_EVERY = 20 * 3600
ADV_LEVELS = {1: "Exercise normal precautions", 2: "Exercise increased caution", 3: "Reconsider travel", 4: "Do not travel"}
ADV_STAFF = [(r"\bordered (?:the )?departure\b", "Ordered departure of U.S. staff"), (r"\bauthorized (?:the )?departure\b", "Authorized departure of U.S. staff"),
             (r"\b(?:embassy|consulates?)\b[^.]{0,80}\bsuspended (?:its |their )?operations\b|\bsuspended operations at\b", "Embassy or consulate operations suspended")]


def adv_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS adv(country TEXT PRIMARY KEY, level INT, title TEXT, url TEXT, updated TEXT, staff TEXT, words TEXT, risks TEXT, read REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS adv_hist(country TEXT, at REAL, level INT, prev INT, updated TEXT, url TEXT, PRIMARY KEY(country, at))")
    return c


def adv_text(h):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h or ""))).strip()


def adv_read(items):
    """The feed's advisories as rows: the country (from the title, as the War Room spells it), its level, the risks the
    advisory names in bold, whether U.S. staff were ordered or authorized to leave or an embassy suspended, in its words."""
    out = []
    for x in items:
        m = re.match(r"\s*(.+?)(?:\s+Travel Advisory)?\s+-\s+Level\s+(\d)", x.get("Title") or "")
        if not m:
            continue
        country = country_name(m.group(1)) or m.group(1)
        summ = x.get("Summary") or ""
        text = adv_text(summ)
        risks = list(dict.fromkeys(r.strip(" ,.").lower() for r in re.findall(r"<b>\s*([a-z][a-z ]{2,30}?)\s*</b>", summ) if not re.search(r"travel|leave|level|read|u\.s\.", r, re.I)))[:8]
        staff, words = "", ""
        for rx, label in ADV_STAFF:
            mm = re.search(rx, text, re.I)
            if mm:
                staff = label
                a = max(0, text.rfind(". ", 0, max(0, mm.start() - 120)) + 2) if text.rfind(". ", 0, max(0, mm.start() - 120)) >= 0 else max(0, mm.start() - 120)
                words = text[a:mm.end() + 160].strip()
                break
        out.append({"country": country, "level": int(m.group(2)), "title": x.get("Title") or "", "url": x.get("Link") or ADV_PAGE,
                    "updated": (x.get("Updated") or x.get("Published") or "")[:10], "staff": staff, "words": words[:400], "risks": risks})
    return out


def adv_cycle(force=False):
    """Once a day: every advisory, a changed level kept with its date."""
    if not plugins().get("adv", True):
        return 0
    cur = kv_get("adv") or {}
    if not force and time.time() - cur.get("at", 0) < ADV_EVERY:
        return cur.get("n", 0)
    _, raw, _ = fetch_bytes(ADV_API, limit=6_000_000, timeout=60, extra={"Accept": "application/json"})
    rows = adv_read(json.loads(raw.decode("utf-8", "replace")))
    if not rows:
        raise ValueError("The State Department's feed no longer lists its advisories the way Piquet reads them")
    c = adv_db()
    old = {k: (lv, up) for k, lv, up in c.execute("SELECT country, level, updated FROM adv")}
    now = time.time()
    with c:
        for r in rows:
            was = old.get(r["country"])
            if was and was[0] != r["level"]:
                c.execute("INSERT OR REPLACE INTO adv_hist VALUES(?,?,?,?,?,?)", (r["country"], now, r["level"], was[0], r["updated"], r["url"]))
            c.execute("INSERT OR REPLACE INTO adv VALUES(?,?,?,?,?,?,?,?,?)", (r["country"], r["level"], r["title"], r["url"], r["updated"], r["staff"], r["words"],
                                                                            json.dumps(r["risks"]), now))
    kv_set("adv", {"at": now, "n": len(rows), "first": cur.get("first") or now})
    return len(rows)


def adv_for(countries):
    """The advisories of these countries, highest level first, each with its last change Piquet saw."""
    countries = [c_ for c_ in countries if c_]
    if not countries:
        return []
    q = ",".join("?" * len(countries))
    c = adv_db()
    hist = {}
    for country, at, lv, prev in c.execute(f"SELECT country, at, level, prev FROM adv_hist WHERE country IN ({q}) ORDER BY at", countries):
        hist[country] = {"at": at, "level": lv, "prev": prev}
    out = [{"country": a, "level": b, "label": ADV_LEVELS.get(b, ""), "title": t, "url": u, "updated": up, "staff": st, "words": w, "risks": json.loads(rk or "[]"),
            "change": hist.get(a)} for a, b, t, u, up, st, w, rk in c.execute(f"SELECT country, level, title, url, updated, staff, words, risks FROM adv WHERE country IN ({q})", countries)]
    out.sort(key=lambda x: (-x["level"], x["country"]))
    return out


def adv_view(kind, key):
    if kind == "country":
        names = [key]
    elif kind == "theater":
        names = next((t.get("countries") or [] for t in load_theaters() if t["id"] == key), [])
    else:
        names = list((command_view(key) or {}).get("countries") or [])
    st = kv_get("adv") or {}
    return {"rows": adv_for(names), "read": st.get("at"), "since": st.get("first"), "page": ADV_PAGE, "on": plugins().get("adv", True)}


def adv_changes(days=30):
    """Every level changed in the last days, newest first, for the War Room."""
    rows = adv_db().execute("SELECT h.country, h.at, h.level, h.prev, h.url, a.staff FROM adv_hist h LEFT JOIN adv a ON a.country = h.country WHERE h.at >= ? ORDER BY h.at DESC",
                            (time.time() - days * 86400,)).fetchall()
    return [{"country": c_, "at": at, "level": lv, "prev": pv, "url": u, "staff": st or "", "up": lv > pv} for c_, at, lv, pv, u, st in rows]


# ================================================================ key actors
# Who is in each theater, each with where it comes from, the most authoritative first. UCDP/PRIO's Armed Conflict
# Dataset (Uppsala University and PRIO, CC BY 4.0): each armed conflict in the theater's countries in its latest year,
# its primary parties on each side and the states that took part in support, linked to UCDP's page for the conflict;
# read only when UCDP publishes a new version (about 50 KB). U.S. designations: the State Department's list of Foreign
# Terrorist Organizations, matched to the theater's sides and UCDP's parties, from the Internet Archive's copy (state.gov
# refuses automated reads), with the copy's date and how long before today it was made. Sides: the theater's own sides
# (Manage theaters) with how many of its events in the last 30 days name each, linked to the newest report naming it.
# Wikidata (community-edited, CC0): the participants on the conflict's own items. CFR: its Global Conflict Tracker has a
# Key Actors section of its own; its terms do not allow showing its text in another's product, so Piquet links to it.
# Read once a week with the official feeds.
UCDP_DL = "https://ucdp.uu.se/downloads/"
UCDP_CONFLICT = "https://ucdp.uu.se/conflict/{}"
UCDP_ACD_MB = 0.05
ACD_TYPE = {"1": "extrasystemic", "2": "interstate", "3": "internal", "4": "internationalized internal"}
ACD_INT = {"1": "minor (25 to 999 battle deaths in the year)", "2": "war (1,000 or more battle deaths in the year)"}
FTO_PAGE = "https://www.state.gov/foreign-terrorist-organizations/"
FTO_ALIAS = {"hezbollah": "hizballah", "houthi": "ansarallah", "houthis": "ansarallah", "ansar allah": "ansarallah", "al shabaab": "al-shabaab",
             "islamic state": "isis", "is": "isis", "taliban pakistan": "tehrik-e taliban pakistan", "sinaloa": "cartel de sinaloa",
             "gulf cartel": "cartel del golfo", "tren de aragua": "tren de aragua", "boko haram": "boko haram", "iswap": "isis-west africa"}
WD_SPARQL = "https://query.wikidata.org/sparql"
WD_ITEM = "https://www.wikidata.org/wiki/{}"
ACTORS_EVERY = 7 * 86400
ACTORS_DAYS = 30


def actors_cycle(force=False):
    """UCDP/PRIO's parties, the U.S. designations and every theater's Wikidata items' participants, once a week."""
    if not plugins().get("actors", True):
        return 0
    last = kv_get("actors_at") or 0
    if force or time.time() - last >= ACTORS_EVERY:
        for name, fn in (("UCDP/PRIO", acd_refresh), ("U.S. designations", fto_refresh)):
            try:
                fn()
            except (PullStopped, DataCapReached):
                raise
            except Exception as e:
                log(f"Key actors: {name}: {e}")
        kv_set("actors_at", time.time())
    cur = kv_get("actors_wd") or {}
    qids = sorted({q for t in load_theaters() for q in t.get("wikidata") or []})
    if not qids or (not force and time.time() - cur.get("at", 0) < ACTORS_EVERY and set(qids) <= set(cur.get("items") or {})):
        return len(cur.get("items") or {})
    q = ("SELECT ?war ?warLabel ?p ?pLabel ?ref ?start ?end WHERE { VALUES ?war { " + " ".join(f"wd:{x}" for x in qids) + " } "
         "OPTIONAL { ?war p:P710 ?st . ?st ps:P710 ?p . OPTIONAL { ?st prov:wasDerivedFrom/pr:P854 ?ref } } "
         "OPTIONAL { ?war wdt:P580 ?start } OPTIONAL { ?war wdt:P582 ?end } "
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
    _, raw, _ = fetch_bytes(WD_SPARQL + "?" + urlencode({"query": q, "format": "json"}), limit=3_000_000, timeout=60,
                            extra={"Accept": "application/sparql-results+json"})
    items = {}
    for b in json.loads(raw.decode("utf-8", "replace"))["results"]["bindings"]:
        w = b["war"]["value"].rsplit("/", 1)[-1]
        it = items.setdefault(w, {"label": b.get("warLabel", {}).get("value", w), "start": (b.get("start", {}).get("value") or "")[:10],
                                  "end": (b.get("end", {}).get("value") or "")[:10], "parts": {}})
        if "p" in b:
            pq = b["p"]["value"].rsplit("/", 1)[-1]
            x = it["parts"].setdefault(pq, {"qid": pq, "label": b.get("pLabel", {}).get("value", pq), "refs": []})
            if b.get("ref") and b["ref"]["value"] not in x["refs"]:
                x["refs"].append(b["ref"]["value"])
    for it in items.values():
        it["parts"] = sorted(it["parts"].values(), key=lambda x: x["label"])
    kv_set("actors_wd", {"at": time.time(), "items": items})
    return len(items)


def acd_refresh():
    """UCDP/PRIO's Armed Conflict Dataset, read again only when UCDP links a new version."""
    cur = kv_get("ucdp_acd") or {}
    _, page = fetch(UCDP_DL)
    m = re.search(r'href="([^"]*ucdp-prio-acd-(\d+)-csv\.zip)"', page)
    if not m:
        raise ValueError("UCDP's downloads page no longer links its Armed Conflict Dataset the way Piquet reads it")
    if m.group(2) == cur.get("version") and cur.get("rows"):
        return cur
    _, raw, _ = fetch_bytes(urljoin(UCDP_DL, m.group(1)), limit=10_000_000, timeout=90)
    z = zipfile.ZipFile(io.BytesIO(raw))
    name = next(n for n in z.namelist() if n.endswith(".csv"))
    rows = list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8")))
    last = max(int(r["year"]) for r in rows)
    keep = [{k: r.get(k, "") for k in ("conflict_id", "location", "side_a", "side_a_2nd", "side_b", "side_b_2nd", "territory_name", "intensity_level",
                                       "type_of_conflict", "start_date", "year")} for r in rows if int(r["year"]) == last]
    cur = {"at": time.time(), "version": m.group(2), "year": last, "rows": keep, "file": urljoin(UCDP_DL, m.group(1))}
    kv_set("ucdp_acd", cur)
    return cur


def fto_refresh():
    """The State Department's designated and delisted Foreign Terrorist Organizations, from the Internet Archive's newest
    copy, read again when a newer copy exists."""
    cur = kv_get("fto") or {}
    _, t = fetch(WB_AVAIL + quote(FTO_PAGE, safe=""))
    snap = (json.loads(t).get("archived_snapshots") or {}).get("closest") or {}
    if not snap.get("url") or snap.get("timestamp") == cur.get("ts"):
        return cur
    url = snap["url"].replace("http://", "https://", 1)
    _, page = fetch(url)
    tables = {}
    for tb in re.findall(r"<table.*?</table>", page, re.S):
        head = (re.findall(r"<h[2-4][^>]*>(.*?)</h[2-4]>", page[:page.find(tb)], re.S) or [""])[-1]
        rows = [[re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
                for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S)]
        tables[re.sub(r"<[^>]+>", "", head).strip().lower()] = [r for r in rows[1:] if len(r) >= 2]
    des = next((v for k, v in tables.items() if k.startswith("designated")), [])
    dl = next((v for k, v in tables.items() if k.startswith("delisted")), [])
    if not des:
        raise ValueError("The archived list no longer reads the way Piquet reads it")
    cur = {"ts": snap["timestamp"], "url": url, "at": time.time(), "designated": [{"date": r[0], "name": r[1]} for r in des],
           "delisted": [{"date": r[0], "name": r[1], "since": r[2] if len(r) > 2 else ""} for r in dl]}
    kv_set("fto", cur)
    return cur


def fto_key(s):
    s = re.sub(r"[’'`]", "", (s or "").lower())
    s = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 -]", " ", s)).strip()
    return FTO_ALIAS.get(s, s)


def fto_match(names):
    """The designated organizations a set of names (a side's words, UCDP's parties) names exactly: the same name, its
    acronym, or an alias on FTO_ALIAS; never a part of a longer name (Islamic Jihad is not the Islamic Jihad Union)."""
    F = kv_get("fto") or {}
    out, seen = [], set()
    keys = {fto_key(n) for n in names if len(n) > 1}
    for d in F.get("designated") or []:
        full = d["name"].split("—")[0].split(" aka ")[0].strip(" ,")
        acr = [fto_key(a) for a in re.findall(r"\(([A-Z][A-Za-z/-]{1,10})\)", full)]
        dk = fto_key(re.sub(r"\(.*?\)", "", full))
        if (dk in keys or any(a in keys for a in acr)) and full not in seen:
            seen.add(full)
            out.append({"name": full, "date": d["date"]})
    return out


def actors_view(tid):
    """A theater's key actors: its sides with their reports, Wikidata's participants, and CFR's page to read."""
    t = next((x for x in load_theaters() if x["id"] == tid), None)
    if not t:
        raise LookupError("No such theater.")
    rows = [json.loads(d) for (d,) in db().execute("SELECT data FROM battle WHERE theater=? AND ts>=? ORDER BY ts DESC",
                                                   (tid, time.time() - ACTORS_DAYS * 86400)).fetchall()]
    sides = []
    for name, ws in (t.get("sides") or {}).items():
        rx = compile_terms(ws)
        named = [x for x in rows if rx.search(x.get("headline") or "")]
        newest = named[0] if named else None
        sides.append({"name": name, "words": ws, "named": len(named), "by": sum(1 for x in rows if x.get("by") == name),
                      "newest": {"headline": newest.get("headline", "")[:200], "url": (newest.get("urls") or [""])[0], "ts": newest["ts"], "id": newest["id"]} if newest else None})
    sides.sort(key=lambda s: -s["named"])
    W = (kv_get("actors_wd") or {})
    wd = [{"qid": q, "url": WD_ITEM.format(q), **(W.get("items") or {}).get(q, {"label": q, "parts": []})} for q in t.get("wikidata") or []]
    cfr = [{"name": c["name"], "url": c["url"]} for c in cfr_match(t)]
    # UCDP/PRIO: the conflicts in the theater's countries (by location or contested territory) in its latest year.
    A = kv_get("ucdp_acd") or {}
    places = {c_.lower() for c_ in t.get("countries") or []}
    norm = lambda s: re.sub(r"\s*\(.*?\)", "", s).strip().lower()
    acd = []
    for r in A.get("rows") or []:
        locs = {norm(x) for x in r["location"].split(",")}
        if places & locs or any(p in (r["territory_name"] or "").lower() for p in places):
            split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
            acd.append({"id": r["conflict_id"], "url": UCDP_CONFLICT.format(r["conflict_id"]), "where": r["location"], "territory": r["territory_name"],
                        "type": ACD_TYPE.get(r["type_of_conflict"], ""), "intensity": ACD_INT.get(r["intensity_level"], ""), "start": r["start_date"],
                        "a": split(r["side_a"]), "a2": split(r["side_a_2nd"]), "b": split(r["side_b"]), "b2": split(r["side_b_2nd"])})
    acd.sort(key=lambda x: (x["intensity"][:3] != "war", x["id"]))
    # U.S. designations of the sides and UCDP's parties.
    F = kv_get("fto") or {}
    names = [w for s in sides for w in s["words"]] + [s["name"] for s in sides] + [p for c_ in acd for p in c_["a"] + c_["b"] + c_["a2"] + c_["b2"]]
    days_old = (time.time() - datetime.strptime(F["ts"][:8], "%Y%m%d").replace(tzinfo=timezone.utc).timestamp()) // 86400 if F.get("ts") else None
    fto = {"rows": fto_match(names), "copy": F.get("url"), "copy_date": f"{F['ts'][:4]}-{F['ts'][4:6]}-{F['ts'][6:8]}" if F.get("ts") else "",
           "days": int(days_old) if days_old is not None else None, "page": FTO_PAGE}
    return {"sides": sides, "days": ACTORS_DAYS, "events": len(rows), "wikidata": wd, "wd_read": W.get("at"), "cfr": cfr,
            "acd": acd, "acd_meta": {"version": A.get("version", ""), "year": A.get("year"), "file": A.get("file", ""), "page": UCDP_DL}, "fto": fto}


# ================================================================ UN Security Council
# The Security Council's meetings, what each decided (resolutions adopted, presidential statements, drafts vetoed or not
# adopted, with the vote) and every veto since 1946, from the UN Dag Hammarskjöld Library's own tables (the year's
# meetings, about 0.3 MB, read once a day; the veto list, about 0.2 MB, once a week), and each member's vote on each
# resolution from the UN Digital Library's voting records (about 0.2 MB a day; they come a week or two after the vote).
# A meeting is put on the theaters whose countries its topic, or its resolution's title, names, with the UN's own
# spellings and its missions' names (UNIFIL for Lebanon). On the UN group, each theater and command, and in Last 24h.
# A topic that names no place ("The situation in the Middle East", where Yemen, Syria and Iran all fall) is read from
# the meeting record's subjects in the Digital Library (YEMEN, Houthis), which come a week or so after the meeting;
# until then the meeting is "subject not yet listed" for the theaters its heading may cover, never counted as none.
# The Digital Library is read only through its OAI-PMH feed (/oai2d): its robots forbid /search and its terms forbid
# other automated downloads. The feed serves its sanctions records only (about 80 a month: sanctions meetings, their
# resolutions and voting records), so other meetings keep the meetings table's yes-no-abstain count, and a broad
# heading the feed never lists is "subject not listed by the Library" after UNSC_SUBJ_DAYS, never counted as none.
UNSC_MEET = "https://ydsftksff8.execute-api.us-east-1.amazonaws.com/dev/render_meeting/scmeetings_{}/EN"
UNSC_MEET_PAGE = "https://research.un.org/en/docs/sc/quick/meetings/{}"
UNSC_VETO = "https://ydsftksff8.execute-api.us-east-1.amazonaws.com/dev/render_meeting_veto/sc_veto_list/EN"
UNSC_VETO_PAGE = "https://research.un.org/en/docs/sc/quick/veto"
UNSC_OAI = "https://digitallibrary.un.org/oai2d"
UNSC_OAI_GAP = 5               # seconds between pages, the robots Crawl-Delay
UNSC_OAI_PAGES = 30            # pages a run at most; the next run goes on from the last datestamp
UNSC_OAI_FIRST = 400           # days back the first time
UNSC_VOTE_PAGE = "https://digitallibrary.un.org/record/{}"
UNSC_DOC = "https://docs.un.org/{}"
UNSC_SUBJ_DAYS = 60            # a record not listed after this long is given up on
# Headings that name no place, and the countries each may cover.
UNSC_BROAD = {"the situation in the middle east": ["Israel", "Palestinian Territories", "Lebanon", "Syria", "Yemen", "Iran", "Iraq", "Jordan"],
              "the situation in the middle east, including the palestinian question": ["Israel", "Palestinian Territories", "Lebanon"]}
UNSC_MB = 0.3 + 0.05           # the year's meetings and a day of the Library's feed, each day
UNSC_VETO_MB = 0.2             # the veto list, each week
UNSC_EVERY = 20 * 3600
UNSC_VETO_EVERY = 7 * 86400
UNSC_DAYS = 90
UNSC_PERM = ("China", "France", "Russia", "United Kingdom", "United States")
# The UN's names for countries and the names of its missions, as the theaters spell their countries.
UNSC_ALIAS = {"russian federation": ["Russia"], "syrian arab republic": ["Syria"], "golan": ["Syria"], "undof": ["Syria"],
              "democratic republic of the congo": ["DR Congo"], "monusco": ["DR Congo"], "great lakes": ["DR Congo"],
              "democratic people's republic of korea": ["North Korea"], "dprk": ["North Korea"],
              "iran (islamic republic of)": ["Iran"], "islamic republic of iran": ["Iran"],
              "palestinian question": ["Palestinian Territories", "Israel"], "gaza": ["Palestinian Territories", "Israel"],
              "west bank": ["Palestinian Territories"], "occupied palestinian": ["Palestinian Territories"], "state of palestine": ["Palestinian Territories"],
              "unifil": ["Lebanon"], "unmiss": ["South Sudan"], "abyei": ["Sudan", "South Sudan"], "unisfa": ["Sudan", "South Sudan"],
              "darfur": ["Sudan"], "minusca": ["Central African Republic"], "unsmil": ["Libya"], "unama": ["Afghanistan"], "unami": ["Iraq"],
              "unmha": ["Yemen"], "hudaydah": ["Yemen"], "hodeidah": ["Yemen"], "binuh": ["Haiti"], "unsom": ["Somalia"], "untmis": ["Somalia"],
              "aussom": ["Somalia"], "al-shabaab": ["Somalia"], "venezuela (bolivarian republic of)": ["Venezuela"], "türkiye": ["Turkey"],
              "republic of korea": ["South Korea"], "united kingdom of great britain and northern ireland": ["United Kingdom"],
              "united states of america": ["United States"], "south china sea": ["South China Sea"]}
UNSC_NAME = {"RUSSIAN FEDERATION": "Russia", "UNITED KINGDOM": "United Kingdom", "UNITED STATES": "United States", "REPUBLIC OF KOREA": "South Korea",
             "DEMOCRATIC REPUBLIC OF THE CONGO": "DR Congo", "IRAN (ISLAMIC REPUBLIC OF)": "Iran", "SYRIAN ARAB REPUBLIC": "Syria",
             "USSR": "Soviet Union", "UNION OF SOVIET SOCIALIST REPUBLICS": "Soviet Union"}


def unsc_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS unsc_meet(rec TEXT PRIMARY KEY, day TEXT, topic TEXT, press TEXT, outcomes TEXT, read REAL)")
    try:
        c.execute("ALTER TABLE unsc_meet ADD COLUMN subjects TEXT")     # NULL: not looked up yet; JSON list once read
    except Exception:
        pass
    c.execute("CREATE TABLE IF NOT EXISTS unsc_veto(draft TEXT PRIMARY KEY, day TEXT, rec TEXT, topic TEXT, members TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS unsc_vote(symbol TEXT PRIMARY KEY, day TEXT, title TEXT, rec TEXT, dl TEXT, yes INT, no INT, abst INT, nv INT, votes TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS unsc_dl(rec TEXT PRIMARY KEY, subjects TEXT)")         # meeting records' subjects as the feed lists them
    return c


def unsc_txt(h):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h or ""))).strip()


def unsc_date(s):
    try:
        return datetime.strptime(unsc_txt(s), "%d %B %Y").date().isoformat()
    except ValueError:
        return ""


def unsc_sym(s):
    return re.sub(r"\s+", "", s or "")


def unsc_country(name):
    n = (name or "").strip()
    return UNSC_NAME.get(n.upper()) or country_name(n) or n.title()


def unsc_outcomes(cell):
    """A meeting's outcome cell to [{kind, symbol, url, result, vote, vetoed}]: each document linked, what came of it
    and the vote (yes-no-abstain), as the Library writes them."""
    parts = re.split(r'(<a\s[^>]*href="[^"]*"[^>]*>.*?</a>)', cell or "", flags=re.S)
    out = []
    for i in range(1, len(parts), 2):
        sym = unsc_sym(unsc_txt(parts[i]))
        after = unsc_txt(parts[i + 1]) if i + 1 < len(parts) else ""
        before = unsc_txt(parts[i - 1])
        before = re.split(r"\d+-\d+-\d+", before)[-1].strip()
        vote = re.search(r"\b(\d+)-(\d+)-(\d+)\b", after)
        result = re.split(r"\b\d+-\d+-\d+\b", after)[0].strip(" .")
        kind = "res" if sym.startswith("S/RES/") else "prst" if sym.startswith("S/PRST/") else "draft" if re.match(r"S/\d{4}/\d+", sym) else "doc"
        vetoed = [unsc_country(x) for x in re.split(r",|\band\b", result[len("vetoed by"):]) if x.strip()] if result.lower().startswith("vetoed by") else []
        if kind == "res":
            result = result or "adopted"
        elif kind == "prst":
            result = result or "presidential statement"
        out.append({"kind": kind, "symbol": sym, "url": UNSC_DOC.format(sym), "label": before or {"res": "Resolution", "prst": "Presidential statement", "draft": "Draft resolution"}.get(kind, "Document"),
                    "result": result, "vote": vote.group(0) if vote else "", "vetoed": vetoed})
    return out


def unsc_meet_read(text):
    """The Library's table of a year's meetings to rows: the record, its date, press release, topic and outcomes."""
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", text, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) != 5:
            continue
        rec = unsc_txt(tds[0])
        day = unsc_date(tds[1])
        if not rec.startswith("S/PV") or not day:
            continue
        press = re.search(r'href="([^"]+)"', tds[2])
        rows.append({"rec": unsc_sym(rec), "day": day, "press": press.group(1) if press else "", "topic": unsc_txt(tds[3])[:400],
                     "outcomes": unsc_outcomes(tds[4])})
    return rows


def unsc_veto_read(text):
    rows, seen = [], Counter()
    for tr in re.findall(r"<tr.*?</tr>", text, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) != 5:
            continue
        day = unsc_date(tds[0])
        if not day:
            continue
        members = [unsc_country(unsc_txt(x)) for x in re.split(r"<br\s*/?>", tds[4]) if unsc_txt(x)]
        key = unsc_sym(unsc_txt(tds[1])) or f"{day}:{unsc_txt(tds[3])[:40]}"
        seen[key] += 1
        rows.append({"draft": key if seen[key] == 1 else f"{key}#{seen[key]}", "day": day, "rec": unsc_sym(unsc_txt(tds[2])),
                     "topic": unsc_txt(tds[3])[:400], "members": members})
    return rows


def unsc_votes_read(xml_text):
    """The Digital Library's voting records (MARC XML) to rows: each resolution with every member's vote."""
    import xml.etree.ElementTree as ET
    ns = {"m": "http://www.loc.gov/MARC21/slim"}
    out = []
    for rec in ET.fromstring(xml_text).iter("{http://www.loc.gov/MARC21/slim}record"):
        def sub(tag, code="a"):
            for df in rec.findall(f"m:datafield[@tag='{tag}']", ns):
                for sf in df.findall(f"m:subfield[@code='{code}']", ns):
                    return (sf.text or "").strip()
            return ""
        sym = unsc_sym(sub("791"))
        if not sym.startswith("S/") or rec.find("m:datafield[@tag='967']", ns) is None:     # voting records only, not meeting records
            continue
        cid = (rec.findtext("m:controlfield[@tag='001']", default="", namespaces=ns) or "").strip()
        votes = []
        for df in rec.findall("m:datafield[@tag='967']", ns):
            f = {sf.get("code"): (sf.text or "").strip() for sf in df.findall("m:subfield", ns)}
            votes.append({"country": unsc_country(f.get("e", "")), "perm": f.get("b") == "P",
                          "vote": {"Y": "yes", "N": "no", "A": "abstained"}.get(f.get("d", ""), "did not vote")})
        n = lambda c: int(sub("996", c) or 0)
        out.append({"symbol": sym, "day": sub("992")[:10], "title": sub("245"), "rec": unsc_sym(sub("952")), "dl": cid,
                    "yes": n("b"), "no": n("c"), "abst": n("d"), "nv": n("e"), "votes": votes})
    return out


def unsc_subjects_read(xml_text):
    """Digital Library meeting records (MARC XML) to {record symbol: [subjects]}: its subject headings (650), the bodies
    and groups it names (610) and its agenda sub-items (991 d), as the Library catalogues them."""
    import xml.etree.ElementTree as ET
    ns = {"m": "http://www.loc.gov/MARC21/slim"}
    out = {}
    for rec in ET.fromstring(xml_text).iter("{http://www.loc.gov/MARC21/slim}record"):
        def subs(tag, code):
            return [(sf.text or "").strip() for df in rec.findall(f"m:datafield[@tag='{tag}']", ns) for sf in df.findall(f"m:subfield[@code='{code}']", ns)]
        for sym in subs("191", "a"):
            if sym.startswith("S/PV."):
                out[unsc_sym(sym)] = list(dict.fromkeys(x for x in subs("650", "a") + subs("610", "a") + subs("991", "d") if x))
    return out


def unsc_oai_page(xml_text):
    """One page of the feed to (voting rows, {meeting record: subjects}, resumption token, newest datestamp)."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text)
    o = "{http://www.openarchives.org/OAI/2.0/}"
    err = root.find(o + "error")
    if err is not None and err.get("code") != "noRecordsMatch":
        raise ValueError(f"The Library's feed answered {err.get('code')}: {(err.text or '').strip()[:120]}")
    stamps = [d.text or "" for d in root.iter(o + "datestamp")]
    tok = root.find(f"{o}ListRecords/{o}resumptionToken")
    return unsc_votes_read(xml_text), unsc_subjects_read(xml_text), (tok.text or "").strip() if tok is not None else "", max(stamps, default="")


def unsc_oai(c, cur):
    """The Library's feed from where the last run ended: voting records into unsc_vote, meeting records' subjects into
    unsc_dl, each page UNSC_OAI_GAP seconds after the last. Returns the state to keep (from: the next run's start)."""
    start = cur.get("oai_from") or (datetime.now(timezone.utc) - timedelta(days=UNSC_OAI_FIRST)).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = f"{UNSC_OAI}?verb=ListRecords&metadataPrefix=marcxml&from={start}"
    newest, pages = start, 0
    while url and pages < UNSC_OAI_PAGES:
        if pages:
            time.sleep(UNSC_OAI_GAP)
        _, raw, _ = fetch_bytes(url, limit=6_000_000, timeout=90, extra={"Accept": "application/xml"})
        votes, subj, tok, stamp = unsc_oai_page(raw.decode("utf-8", "replace"))
        with c:
            c.executemany("INSERT OR REPLACE INTO unsc_vote VALUES(?,?,?,?,?,?,?,?,?,?)",
                          [(r["symbol"], r["day"], r["title"], r["rec"], r["dl"], r["yes"], r["no"], r["abst"], r["nv"], json.dumps(r["votes"])) for r in votes])
            c.executemany("INSERT OR REPLACE INTO unsc_dl VALUES(?,?)", [(k, json.dumps(v)) for k, v in subj.items()])
        newest = max(newest, stamp)
        pages += 1
        url = f"{UNSC_OAI}?verb=ListRecords&resumptionToken={quote(tok)}" if tok else ""
    return {"oai_from": newest, "oai_more": bool(url)}                     # a record at that second is read again: harmless


def unsc_resolve(c):
    """Meetings whose subjects are not set yet take them from the feed's records (an adjourned meeting's resumptions
    share its record); a meeting older than UNSC_SUBJ_DAYS that the feed never listed is given up on ([])."""
    lo = (datetime.now(TZ).date() - timedelta(days=UNSC_SUBJ_DAYS)).isoformat()
    got = dict(c.execute("SELECT rec, subjects FROM unsc_dl"))
    with c:
        for rec, in c.execute("SELECT rec FROM unsc_meet WHERE subjects IS NULL").fetchall():
            base = re.sub(r"\(.*", "", rec)                              # S/PV.10254(Resumption1): one record
            if base in got:
                c.execute("UPDATE unsc_meet SET subjects=? WHERE rec=?", (got[base], rec))
        c.execute("UPDATE unsc_meet SET subjects='[]' WHERE subjects IS NULL AND day < ?", (lo,))
    _UNSC.clear()


def unsc_hand():
    """unsc-subjects.json: {record symbol: {subject, places, source}} for meetings the Library has not listed yet."""
    try:
        with open(fact_path("unsc-subjects.json"), encoding="utf-8") as f:
            return json.load(f).get("meetings") or {}
    except (OSError, ValueError):
        return {}


def unsc_broad(topic):
    """The countries a heading that names no place may cover, or []."""
    return UNSC_BROAD.get((topic or "").strip().rstrip(".").lower(), [])


def unsc_cycle(force=False):
    """Once a day the year's meetings and voting records (and the year before, the first time); once a week the vetoes."""
    if not family_on("unsc"):
        return 0
    if not plugins().get("unsc", True):
        return 0
    cur = kv_get("unsc") or {}
    now = time.time()
    if not force and now - cur.get("at", 0) < UNSC_EVERY:
        return cur.get("n", 0)
    year = datetime.now(TZ).year
    years = [year] + ([year - 1] if not cur.get("prev") else [])
    c = unsc_db()
    n, errs = 0, {}
    for y in years:
        try:
            _, raw, _ = fetch_bytes(UNSC_MEET.format(y), limit=4_000_000, timeout=60)
            rows = unsc_meet_read(raw.decode("utf-8", "replace"))
            if not rows and y == year:
                raise ValueError("The Library's table of meetings no longer reads the way Piquet expects")
            with c:
                c.executemany("INSERT INTO unsc_meet(rec, day, topic, press, outcomes, read) VALUES(?,?,?,?,?,?) ON CONFLICT(rec) DO UPDATE SET "
                              "day=excluded.day, topic=excluded.topic, press=excluded.press, outcomes=excluded.outcomes, read=excluded.read",
                              [(r["rec"], r["day"], r["topic"], r["press"], json.dumps(r["outcomes"]), now) for r in rows])
            n += len(rows)
        except Exception as e:
            errs[f"meetings {y}"] = str(e)[:200]
            log(f"Security Council meetings {y}: {e}")
    try:
        cur.update(unsc_oai(c, cur))
    except Exception as e:
        errs["library"] = str(e)[:200]
        log(f"Security Council, the Library's feed: {e}")
    try:
        unsc_resolve(c)
    except Exception as e:
        errs["subjects"] = str(e)[:200]
        log(f"Security Council subjects: {e}")
    if force or now - cur.get("veto_at", 0) > UNSC_VETO_EVERY:
        try:
            _, raw, _ = fetch_bytes(UNSC_VETO, limit=4_000_000, timeout=60)
            rows = unsc_veto_read(raw.decode("utf-8", "replace"))
            if rows:
                with c:
                    c.executemany("INSERT OR REPLACE INTO unsc_veto VALUES(?,?,?,?,?)", [(r["draft"], r["day"], r["rec"], r["topic"], json.dumps(r["members"])) for r in rows])
                cur["veto_at"] = now
        except Exception as e:
            errs["vetoes"] = str(e)[:200]
            log(f"Security Council vetoes: {e}")
    kv_set("unsc", {**cur, "at": now, "n": n, "prev": cur.get("prev") or not any(k.startswith(f"meetings {year - 1}") for k in errs),
                    "first": cur.get("first") or now, "errors": errs})
    _UNSC.clear()
    return n


_UNSC = {}


def unsc_places_rx():
    """One pattern a place: every theater's countries and the UN's names for them, longest first."""
    if "rx" not in _UNSC:
        names = {c_: [c_] for t in load_theaters() for c_ in t.get("countries") or []}
        names.update(UNSC_ALIAS)
        keys = sorted(names, key=len, reverse=True)
        _UNSC["rx"] = (re.compile(r"(?<![\w-])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w-])", re.I), {k.lower(): v for k, v in names.items()})
    return _UNSC["rx"]


def unsc_places(text):
    rx, names = unsc_places_rx()
    out = []
    for m in rx.finditer(text or ""):
        for c_ in names.get(m.group(1).lower(), []):
            if c_ not in out:
                out.append(c_)
    return out


def unsc_meetings(days=None, places=None, pending=False):
    """The meetings held, newest first, each with its outcomes, the members' votes when the Library has them, and the
    places it or its record's subjects name; only those naming one of `places` when given. pending: also those under
    a heading that names no place and may cover one of `places` whose subjects are not listed yet, marked pending."""
    c = unsc_db()
    lo = (datetime.now(TZ).date() - timedelta(days=days)).isoformat() if days else ""
    votes = {s_: {"title": t, "dl": d, "yes": y, "no": n_, "abst": a, "nv": v, "votes": json.loads(vs or "[]")}
             for s_, t, d, y, n_, a, v, vs in c.execute("SELECT symbol, title, dl, yes, no, abst, nv, votes FROM unsc_vote")}
    out = []
    for rec, day, topic, press, oc, subj in c.execute("SELECT rec, day, topic, press, outcomes, subjects FROM unsc_meet WHERE day >= ? ORDER BY day DESC, rec DESC", (lo,)):
        outs = json.loads(oc or "[]")
        for o in outs:
            v = votes.get(o["symbol"])
            if v:
                o.update(title=v["title"], dl=UNSC_VOTE_PAGE.format(v["dl"]) if v["dl"] else "",
                         against=[x["country"] for x in v["votes"] if x["vote"] == "no"], abstained=[x["country"] for x in v["votes"] if x["vote"] == "abstained"],
                         votes=v["votes"])
        subjects = json.loads(subj) if subj else None
        hand = None if subjects else unsc_hand().get(rec)
        if hand:        # the Library has not listed it: the subject bound by hand, said as such
            subjects = [hand.get("subject") or ""]
        where = unsc_places(" ".join([topic] + [o.get("title", "") for o in outs] + (subjects or [])))
        if hand:
            where = list(dict.fromkeys(where + list(hand.get("places") or [])))
        wait = not where and not subjects and unsc_broad(topic)        # not listed yet (None), or never listed ([])
        if places is not None and not set(where) & set(places):
            if not (pending and wait and set(wait) & set(places)):
                continue
        out.append({"rec": rec, "day": day, "topic": topic, "press": press, "url": UNSC_DOC.format(rec), "outcomes": outs, "places": where,
                    "subjects": subjects or [], **({"hand": hand.get("source") or "unsc-subjects.json"} if hand else {}), **({"pending": True, **({"unlisted": True} if subjects == [] else {})} if wait and not set(where) & set(places or ()) else {})})
    return out


def unsc_vetoes(days=365):
    lo = (datetime.now(TZ).date() - timedelta(days=days)).isoformat() if days else ""
    return [{"draft": d.split("#")[0], "day": day, "rec": r, "topic": t, "members": json.loads(m or "[]"), "url": UNSC_DOC.format(d) if d.startswith("S/") else UNSC_VETO_PAGE,
             "places": unsc_places(t)}
            for d, day, r, t, m in unsc_db().execute("SELECT draft, day, rec, topic, members FROM unsc_veto WHERE day >= ? ORDER BY day DESC", (lo,))]


def unsc_view(kind="", key=""):
    """The Council for a theater, command or country (the meetings naming its countries in UNSC_DAYS days and its vetoes
    in a year), or, with no key, for the UN group: the newest meetings, the year's resolutions and votes, every veto in a
    year and each permanent member's vetoes since 1946."""
    st = kv_get("unsc") or {}
    year = datetime.now(TZ).year
    base = {"read": st.get("at"), "veto_read": st.get("veto_at"), "on": plugins().get("unsc", True), "page": UNSC_MEET_PAGE.format(year),
            "veto_page": UNSC_VETO_PAGE, "errors": st.get("errors") or {}}
    if key:
        if kind == "country":
            names = [key]
        elif kind == "theater":
            names = next((t.get("countries") or [] for t in load_theaters() if t["id"] == key), [])
        else:
            names = list((command_view(key) or {}).get("countries") or [])
        meets = unsc_meetings(UNSC_DAYS, names)
        return {**base, "meetings": meets, "vetoes": [v for v in unsc_vetoes(365) if set(v["places"]) & set(names)], "days": UNSC_DAYS, "places": names}
    meets = unsc_meetings(None)
    this = [m for m in meets if m["day"].startswith(str(year))]
    outs = [o for m in this for o in m["outcomes"]]
    split = [dict(o, day=m["day"], topic=m["topic"]) for m in this for o in m["outcomes"] if o["kind"] in ("res", "draft") and o.get("vote") and o["vote"] != "15-0-0"]
    allv = unsc_vetoes(None)
    tally = Counter("Russia" if x == "Soviet Union" else x for v in allv for x in v["members"])
    return {**base, "meetings": meets[:15], "year": year, "n_meetings": len(this), "n_res": sum(1 for o in outs if o["kind"] == "res"),
            "n_prst": sum(1 for o in outs if o["kind"] == "prst"), "n_vetoed": sum(1 for o in outs if o["vetoed"]),
            "n_failed": sum(1 for o in outs if o["kind"] == "draft" and not o["vetoed"]), "split": split[:20],
            "vetoes": unsc_vetoes(365), "tally": [{"country": k, "n": tally.get(k, 0)} for k in UNSC_PERM],
            "since": min((v["day"] for v in allv), default="")}


# ================================================================ displacement and food crisis (UNHCR, IPC)
# UNHCR's refugee statistics (CC BY 4.0) from its open API: for each country, the refugees, asylum seekers and others
# from it, the internally displaced in it and those who went home, and the refugees and asylum seekers it hosts, at the
# end of the newest year UNHCR has published, with the year before beside it. IPC's newest national analyses (public
# domain, as published on HDX by the IPC): the people in each phase of acute food insecurity, 3 (crisis) or worse and 5
# (catastrophe), for the current period and each projection, with the date of the analysis. Both read once a week
# with the official feeds, about 0.3 MB in all. On each theater and command, and in a country's pop-out.
HUM_API = "https://api.unhcr.org/population/v1/population/?limit=1000&year={year}&{side}_all=true"
HUM_PAGE = "https://www.unhcr.org/refugee-statistics/"
IPC_CSV = "https://data.humdata.org/dataset/7a7e7428-b8d7-4d2e-91d3-19100500e016/resource/6926dff7-658a-49e1-8d61-0ed8a983fbe1/download/ipc_global_national_long_latest.csv"
IPC_HDX = "https://data.humdata.org/dataset/global-acute-food-insecurity-country-data"
IPC_PAGE = "https://www.ipcinfo.org/ipc-country-analysis/en/"
HUM_MB = 0.25 + 0.05
HUM_EVERY = 7 * 86400
HUM_FIX = {"dem. rep. of the congo": "DR Congo", "syrian arab rep.": "Syria", "palestinian": "Palestinian Territories", "state of palestine": "Palestinian Territories",
           "iran (islamic rep. of)": "Iran", "russian federation": "Russia", "dem. people's rep. of korea": "North Korea", "rep. of korea": "South Korea",
           "venezuela (bolivarian republic of)": "Venezuela", "türkiye": "Turkey", "central african rep.": "Central African Republic",
           "united rep. of tanzania": "Tanzania", "viet nam": "Vietnam", "lao people's dem. rep.": "Laos", "bolivia (plurinational state of)": "Bolivia",
           "rep. of moldova": "Moldova", "serbia and kosovo: s/res/1244 (1999)": "Serbia", "china, hong kong sar": "Hong Kong", "congo": "Republic of the Congo",
           "united kingdom of great britain and northern ireland": "United Kingdom", "united states of america": "United States", "côte d'ivoire": "Ivory Coast"}
HUM_KEYS = ("refugees", "asylum_seekers", "returned_refugees", "idps", "returned_idps", "stateless", "ooc")


def hum_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS hum_disp(country TEXT, year INT, iso TEXT, origin TEXT, hosted TEXT, PRIMARY KEY(country, year))")
    c.execute("CREATE TABLE IF NOT EXISTS hum_ipc(country TEXT, iso TEXT, analysis TEXT, period TEXT, frm TEXT, upto TEXT, pop INT, phases TEXT, PRIMARY KEY(country, period))")
    return c


def hum_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def hum_name(name, iso=""):
    """A country as the theaters spell it, from UNHCR's name or an ISO3 code."""
    from piquet.military import CFR_ISO3  # imported when called: defined later
    if iso and iso.lower() in CFR_ISO3:
        return CFR_ISO3[iso.lower()]
    n = (name or "").strip()
    if n.lower() in HUM_FIX:
        return HUM_FIX[n.lower()]
    return country_name(n) or n


def hum_read(items, side):
    """UNHCR's rows for one side (coo: from a country; coa: hosted by it) to {country: (iso, {figure: n})}."""
    out = {}
    for x in items:
        iso = x.get(f"{side}_iso") or ""
        if not iso or iso == "-":
            continue
        out[hum_name(x.get(f"{side}_name"), iso)] = (iso, {k: hum_int(x.get(k)) for k in HUM_KEYS})
    return out


def ipc_read(text):
    """IPC's national file to {country: (iso, [{analysis, period, from, to, pop, phases: {phase: (n, share)}}])}."""
    rows = defaultdict(dict)
    for r in csv.DictReader(io.StringIO(text)):
        iso = (r.get("Country") or "").strip()
        per = (r.get("Validity period") or "").strip()
        if not iso or not per:
            continue
        k = (iso, per)
        d = rows[iso].setdefault(per, {"analysis": (r.get("Date of analysis") or "").strip(), "period": per, "from": r.get("From") or "", "to": r.get("To") or "",
                                       "pop": hum_int(r.get("Total country population")), "phases": {}})
        try:
            share = float(r.get("Percentage") or 0)
        except ValueError:
            share = 0.0
        d["phases"][(r.get("Phase") or "").strip()] = (hum_int(r.get("Number")), round(share, 3))
    names = {}
    for x in hum_db().execute("SELECT DISTINCT iso, country FROM hum_disp"):
        names[x[0]] = x[1]
    return {names.get(iso) or hum_name("", iso) or iso: (iso, list(v.values())) for iso, v in rows.items()}


def hum_cycle(force=False):
    """Once a week: UNHCR's newest year and the one before, and IPC's newest national analyses."""
    if not plugins().get("hum", True):
        return 0
    cur = kv_get("hum") or {}
    now = time.time()
    if not force and now - cur.get("at", 0) < HUM_EVERY:
        return cur.get("n", 0)
    errs, n, c = {}, 0, hum_db()
    try:
        year = None
        for y in range(datetime.now(TZ).year, datetime.now(TZ).year - 4, -1):
            _, raw, _ = fetch_bytes(HUM_API.format(year=y, side="coo"), limit=8_000_000, timeout=60, extra={"Accept": "application/json"})
            items = json.loads(raw.decode("utf-8", "replace")).get("items") or []
            if items:
                year = y
                break
        if not year:
            raise ValueError("UNHCR's API has no year with figures")
        for y in (year, year - 1):
            if y != year:
                if c.execute("SELECT 1 FROM hum_disp WHERE year=? LIMIT 1", (y,)).fetchone() and cur.get("year") == year:
                    continue
                _, raw, _ = fetch_bytes(HUM_API.format(year=y, side="coo"), limit=8_000_000, timeout=60, extra={"Accept": "application/json"})
                items = json.loads(raw.decode("utf-8", "replace")).get("items") or []
            origin = hum_read(items, "coo")
            _, raw, _ = fetch_bytes(HUM_API.format(year=y, side="coa"), limit=8_000_000, timeout=60, extra={"Accept": "application/json"})
            hosted = hum_read(json.loads(raw.decode("utf-8", "replace")).get("items") or [], "coa")
            with c:
                for k in set(origin) | set(hosted):
                    iso = (origin.get(k) or hosted.get(k))[0]
                    c.execute("INSERT OR REPLACE INTO hum_disp VALUES(?,?,?,?,?)", (k, y, iso, json.dumps((origin.get(k) or ("", {}))[1]), json.dumps((hosted.get(k) or ("", {}))[1])))
            n += len(origin)
        cur["year"] = year
        cur["unhcr_at"] = now
    except Exception as e:
        errs["UNHCR"] = str(e)[:200]
        log(f"UNHCR: {e}")
    try:
        _, raw, _ = fetch_bytes(IPC_CSV, limit=4_000_000, timeout=60)
        got = ipc_read(raw.decode("utf-8-sig", "replace"))
        if not got:
            raise ValueError("IPC's national file no longer reads the way Piquet expects")
        with c:
            c.execute("DELETE FROM hum_ipc")
            for k, (iso, pers) in got.items():
                for p_ in pers:
                    c.execute("INSERT OR REPLACE INTO hum_ipc VALUES(?,?,?,?,?,?,?,?)", (k, iso, p_["analysis"], p_["period"], p_["from"], p_["to"], p_["pop"], json.dumps(p_["phases"])))
        cur["ipc_at"] = now
    except Exception as e:
        errs["IPC"] = str(e)[:200]
        log(f"IPC: {e}")
    kv_set("hum", {**cur, "at": now, "n": n, "errors": errs})
    return n


def hum_for(countries):
    """Each country's displacement (its newest year, the year before beside it) and food crisis (each IPC period)."""
    countries = [x for x in countries if x]
    if not countries:
        return []
    st = kv_get("hum") or {}
    year = st.get("year")
    c = hum_db()
    q = ",".join("?" * len(countries))
    disp = defaultdict(dict)
    for k, y, o, h in c.execute(f"SELECT country, year, origin, hosted FROM hum_disp WHERE country IN ({q})", countries):
        disp[k][y] = {"from": json.loads(o or "{}"), "hosted": json.loads(h or "{}")}
    ipc = defaultdict(list)
    order = {"current": 0, "first projection": 1, "second projection": 2}
    for k, iso, an, per, f, t, pop, ph in c.execute(f"SELECT country, iso, analysis, period, frm, upto, pop, phases FROM hum_ipc WHERE country IN ({q})", countries):
        ph = json.loads(ph or "{}")
        g = lambda p_: (ph.get(p_) or [0, 0])
        ipc[k].append({"analysis": an, "period": per, "from": f, "to": t, "pop": pop, "analysed": g("all")[0], "p3": g("3+")[0], "p3_share": g("3+")[1],
                       "p4": g("4")[0], "p5": g("5")[0], "phases": {p_: g(p_)[0] for p_ in ("1", "2", "3", "4", "5")}, "iso": iso,
                       "url": IPC_PAGE + "?country=" + iso})
    out = []
    for k in countries:
        d = disp.get(k, {})
        now_, prev = d.get(year), d.get(year - 1) if year else None
        rows = sorted(ipc.get(k, []), key=lambda r: order.get(r["period"], 9))
        if not now_ and not rows:
            continue
        out.append({"country": k, "year": year, "disp": now_, "prev": prev, "ipc": rows})
    return out


def hum_view(kind, key):
    if kind == "country":
        names = [key]
    elif kind == "theater":
        names = next((t.get("countries") or [] for t in load_theaters() if t["id"] == key), [])
    else:
        names = list((command_view(key) or {}).get("countries") or [])
    st = kv_get("hum") or {}
    return {"rows": hum_for(names), "year": st.get("year"), "read": st.get("at"), "unhcr_at": st.get("unhcr_at"), "ipc_at": st.get("ipc_at"),
            "on": plugins().get("hum", True), "unhcr": HUM_PAGE, "hdx": IPC_HDX, "ipc": IPC_PAGE, "errors": st.get("errors") or {}}


def hum_lines(country):
    """A country's pop-out overview lines: its displacement and its food crisis, each with its source and date."""
    r = (hum_for([country]) or [None])[0]
    if not r:
        return []
    out = []
    d = r.get("disp")
    if d:
        f, h = d["from"], d["hosted"]
        bits = [f"{f.get('refugees', 0):,} refugees and {f.get('asylum_seekers', 0):,} asylum seekers from it" if f.get("refugees") or f.get("asylum_seekers") else "",
                f"{f.get('idps', 0):,} internally displaced" if f.get("idps") else "", f"hosts {h.get('refugees', 0):,} refugees" if h.get("refugees") else ""]
        if any(bits):
            out.append({"label": f"Displaced (UNHCR, end {r['year']})", "value": "; ".join(b for b in bits if b)})
    cur = next((x for x in r["ipc"] if x["period"] == "current"), (r["ipc"] or [None])[0])
    if cur:
        out.append({"label": f"Food crisis (IPC, {cur['analysis']})", "value": f"{cur['p3']:,} ({round(cur['p3_share'] * 100)}% of those analysed) in Phase 3 or worse"
                    + (f", {cur['p5']:,} in Phase 5 (catastrophe)" if cur["p5"] else "") + f", {cur['period']} {cur['from']} to {cur['to']}"})
    return out


# ================================================================ place names (GeoNames)
# GeoNames' towns of 1,000 people or more (cities1000, CC BY 4.0), each with every other name GeoNames knows for it,
# in any spelling or script ("Kiev", "Kharkov", "Харків", "El Fasher", "Al-Fashir"). Downloaded once, on approval
# (about 11 MB), and the file kept, so a change of theaters sorts it again without downloading anything. Kept from it:
# every town in the theaters' countries, and every town of GEO_WORLD_POP or more elsewhere.
# An incident is placed at a town it names in any of its names, among those inside the theater's frame and in a country
# it or the theater names, as with cities.json; and a story names a theater's country when it names one of that
# country's towns of GEO_STORY_POP or more by another name, when that name is no other place's.
GEO_URL = "https://download.geonames.org/export/dump/cities1000.zip"
GEO_PAGE = "https://www.geonames.org/"
GEO_MB = 11.1
GEO_WORLD_POP = 15000
GEO_STORY_POP = 100000
GEO_RUN = {"run": False, "stop": False}
GEO_MAX_ALTS = 60


def geo_path():
    return os.path.join(DATA, "geonames", "cities1000.zip")


def geo_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS geo_place(id INTEGER PRIMARY KEY, name TEXT, lat REAL, lon REAL, country TEXT, pop INT, names TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS geo_place_country ON geo_place(country)")
    return c


def geo_countries():
    """The countries whose every town is kept: the theaters' own."""
    return {c_ for t in load_theaters() for c_ in t.get("countries") or []}


def geo_names(name, ascii_, alts):
    """A town's names worth matching: its own, its ASCII form, and its other names that are words, not codes or links."""
    out = []
    for n in [name, ascii_] + (alts or "").split(","):
        n = n.strip()
        if not n or n in out or re.search(r"\d|https?:|www\.|[/()]", n):
            continue
        latin = all(ord(ch) < 0x250 for ch in n)
        if (latin and len(n) < 4) or len(n) < 2 or (latin and n.isupper() and len(n) <= 5) or (latin and not n[0].isupper()) or n in CITY_NOT:
            continue
        out.append(n)
        if len(out) >= GEO_MAX_ALTS:
            break
    return out


def geo_index(raw=None):
    """Sort the kept file into geo_place: every town in the theaters' countries, the larger ones elsewhere. Returns how
    many were kept."""
    if raw is None:
        with open(geo_path(), "rb") as f:
            raw = f.read()
    names = {cc: n for n, cc in FLAG_CC.items()}
    keep_c = geo_countries()
    rows = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        member = next(n for n in z.namelist() if n.endswith(".txt"))
        with z.open(member) as f:
            for line in io.TextIOWrapper(f, encoding="utf-8"):
                x = line.rstrip("\n").split("\t")
                if len(x) < 15:
                    continue
                country = names.get(x[8].lower(), x[8])
                pop = as_int(x[14], 0)
                if country not in keep_c and pop < GEO_WORLD_POP:
                    continue
                try:
                    lat, lon = float(x[4]), float(x[5])
                except ValueError:
                    continue
                rows.append((as_int(x[0], 0), x[1], lat, lon, country, pop, json.dumps(geo_names(x[1], x[2], x[3]), ensure_ascii=False)))
    c = geo_db()
    with c:
        c.execute("DELETE FROM geo_place")
        c.executemany("INSERT OR REPLACE INTO geo_place VALUES(?,?,?,?,?,?,?)", rows)
    st = kv_get("geo") or {}
    kv_set("geo", {**st, "n": len(rows), "sorted": time.time(), "countries": sorted(keep_c)})
    geo_apply()
    return len(rows)


def geo_rows(countries, box):
    """The kept towns in these countries inside box, largest first: [{name, names, lat, lon, country, pop}]."""
    countries = [x for x in countries if x]
    if not countries or not (kv_get("geo") or {}).get("n"):
        return []
    q = ",".join("?" * len(countries))
    return [{"name": n, "names": json.loads(ns or "[]"), "lat": la, "lon": lo, "country": c_, "pop": p_}
            for n, la, lo, c_, p_, ns in geo_db().execute(
                f"SELECT name, lat, lon, country, pop, names FROM geo_place WHERE country IN ({q}) AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? ORDER BY pop DESC",
                (*countries, box[0], box[2], box[1], box[3]))]


def geo_story_names():
    """{other name: country} for the theaters' countries' towns of GEO_STORY_POP or more: Latin-letter names of five
    letters or more, spelled close to the town's own name (Kharkov for Kharkiv, so not a word or a person's name that
    happens to be an old name), not a town's name in any other country, not a country's name, not already a name the
    lexicon gives a country."""
    from difflib import SequenceMatcher
    from piquet.analysis import COUNTRY_PTS  # imported when called: defined later
    keep_c = {c_ for t in load_theaters() for c_ in t.get("countries") or []}
    c = geo_db()
    taken = defaultdict(set)
    for n, c_, ns in c.execute("SELECT name, country, names FROM geo_place WHERE pop >= ?", (GEO_WORLD_POP,)):
        for x in [n] + json.loads(ns or "[]"):
            taken[x.lower()].add(c_)
    lex = {a.lower() for cs in LEX["regions"].values() for al in cs.values() for a in al} | {k.lower() for k in COUNTRY_PTS} | {k.lower() for k in FLAG_CC}
    try:
        with open(fact_path("geo-not.json"), encoding="utf-8") as f:
            nd = json.load(f)
        lex |= set(nd.get("words") or []) | {x.lower() for x in nd.get("names") or []}
    except (OSError, ValueError) as e:
        log(f"geo-not.json: {e}")
    out = {}
    for n, c_, ns in c.execute("SELECT name, country, names FROM geo_place WHERE pop >= ?", (GEO_STORY_POP,)):
        if c_ not in keep_c:
            continue
        own = n.lower()
        for x in json.loads(ns or "[]"):
            k = x.lower()
            if len(x) < 5 or not all(ord(ch) < 0x250 for ch in x) or taken.get(k, set()) - {c_} or k in lex or x in CITY_NOT:
                continue
            if k != own and SequenceMatcher(None, k, own).ratio() < 0.6:
                continue
            out[x] = c_
    return out


def geo_apply():
    """Hand the story names to the country matcher and drop the town matcher's patterns, so both use the newest."""
    from piquet.analysis import geo_aliases_set  # imported when called: defined later
    try:
        geo_aliases_set(geo_story_names() if (kv_get("geo") or {}).get("n") else {})
    except Exception as e:
        log(f"place names: {e}")
    _CITIES["rx"].clear()


def geo_check():
    """At start: the story names in use, and the file sorted again in the background when the theaters' countries changed."""
    st = kv_get("geo") or {}
    if not st.get("n"):
        return
    if sorted(geo_countries()) != st.get("countries") and os.path.exists(geo_path()):
        threading.Thread(target=geo_index, daemon=True, name="geo-index").start()
    else:
        geo_apply()


def geo_start():
    """Download the file once (or sort the kept one again), in the background."""
    if GEO_RUN["run"]:
        raise ValueError("Already reading the place names.")
    if standby():
        raise ValueError("Piquet is on standby. Press Resume first.")
    GEO_RUN.update(run=True, stop=False)
    st = {**(kv_get("geo") or {}), "state": "running", "at": time.time(), "msg": ""}
    kv_set("geo", st)

    def go():
        _WHO.kind = "app"
        STOP_CHECKS[threading.get_ident()] = lambda: "Stopped by you." if GEO_RUN["stop"] else "Stopped: Piquet went on standby." if standby() else ""
        try:
            if os.path.exists(geo_path()):
                n = geo_index()
            else:
                _, raw, _ = fetch_bytes(GEO_URL, limit=40_000_000, timeout=600)
                os.makedirs(os.path.dirname(geo_path()), exist_ok=True)
                with open(geo_path() + ".part", "wb") as f:
                    f.write(raw)
                n = geo_index(raw)
                os.replace(geo_path() + ".part", geo_path())
            st.update(kv_get("geo") or {})
            st.update(state="done", n=n, downloaded=st.get("downloaded") or time.time())
        except PullStopped as e:
            st.update(state="stopped", msg=str(e)[:200])
        except Exception as e:
            st.update(state="failed", msg=str(e)[:200])
        finally:
            STOP_CHECKS.pop(threading.get_ident(), None)
            st["at"] = time.time()
            kv_set("geo", st)
            GEO_RUN.update(run=False, stop=False)
            record("pull", "geonames", "ok" if st["state"] == "done" else "info", f"Place names (GeoNames): {st['state']}" + (f", {st.get('n', 0):,} towns kept" if st["state"] == "done" else f" ({st['msg']})"))
    threading.Thread(target=go, daemon=True, name="geonames").start()
    return geo_state()


def geo_state():
    st = kv_get("geo") or {}
    return {"state": "running" if GEO_RUN["run"] else st.get("state", ""), "n": st.get("n", 0), "downloaded": st.get("downloaded"), "sorted": st.get("sorted"),
            "msg": st.get("msg", ""), "kept": os.path.exists(geo_path()), "mb": GEO_MB, "page": GEO_PAGE, "countries": len(st.get("countries") or []),
            "story": len(geo_story_names()) if st.get("n") else 0}


# ---- Files rebuilt from GeoNames (step 2): cities.json and geo-not.json are this instance's own, built from the
# GeoNames file it keeps (downloaded once, on approval, above) and the system word list, not copied from the shipped
# ones. The shipped files stay as the seed a new copy starts from. Shown and built from the Tests page.
WORD_LISTS = ("/usr/share/dict/words", "/usr/share/dict/american-english")
CITIES_MIN_POP = 50000


def geo_lines(raw=None):
    """GeoNames' rows from the kept file: lists of its tab-separated fields."""
    if raw is None:
        if not os.path.exists(geo_path()):
            raise ValueError("Download GeoNames' place names first (Settings → Place names); the shipped file stays until then.")
        with open(geo_path(), "rb") as f:
            raw = f.read()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        member = next(n for n in z.namelist() if n.endswith(".txt"))
        with z.open(member) as f:
            for line in io.TextIOWrapper(f, encoding="utf-8"):
                x = line.rstrip("\n").split("\t")
                if len(x) >= 15:
                    yield x


def cities_build(raw=None, today=None):
    """cities.json as GeoNames gives it: every place of CITIES_MIN_POP or more, largest first."""
    rows = []
    for x in geo_lines(raw):
        pop = as_int(x[14], 0)
        if pop < CITIES_MIN_POP:
            continue
        try:
            lat, lon = round(float(x[4]), 3), round(float(x[5]), 3)
        except ValueError:
            continue
        rows.append([x[1], x[2] if x[2] != x[1] else "", lat, lon, x[8], pop])
    rows.sort(key=lambda r: -r[5])
    return {"_note": f"Cities of {CITIES_MIN_POP:,} people or more, from GeoNames ({GEO_URL}), licensed CC BY 4.0 "
                     "(https://creativecommons.org/licenses/by/4.0/). Each row: name, ASCII name if different, latitude, longitude, "
                     "ISO country code, population. Built by this Piquet from its kept GeoNames file.",
            "built": (today or datetime.now(TZ).date()).isoformat(), "source": GEO_URL, "cities": rows}


def word_list():
    for p_ in WORD_LISTS:
        if os.path.exists(p_):
            with open(p_, encoding="utf-8", errors="ignore") as f:
                return p_, {w.strip() for w in f if w.strip().isalpha() and w.strip().islower() and len(w.strip()) >= 4}
    raise ValueError("No system word list on this device (" + ", ".join(WORD_LISTS) + "); the shipped geo-not.json stays.")


def geo_not_build(raw=None, today=None, names=None):
    """geo-not.json: the word list's ordinary words (lower case, four letters or more) that are some town's name or other
    name in GeoNames, as a capitalised name. The people's names list is kept by hand and carried over."""
    src, words = word_list()
    seen = set()
    for x in geo_lines(raw):
        for n in [x[1], x[2]] + x[3].split(","):
            n = n.strip()
            if n and n[0].isupper() and not (n.isupper() and len(n) <= 5) and not re.search(r"\d|https?:|www\.|[/()]", n):
                seen.add(n.lower())
    if names is None:
        try:
            with open(fact_path("geo-not.json"), encoding="utf-8") as f:
                names = json.load(f).get("names") or []
        except (OSError, ValueError):
            names = []
    return {"_note": "Ordinary English words that GeoNames also gives as some town's name or other name (from the system word "
                     f"list {src}, words in lower case of four letters or more). A story naming one of these is not taken to name a "
                     "town's country. Built by this Piquet from its kept GeoNames file. names: people's names that are also some "
                     "town's other name, added by hand.",
            "built": (today or datetime.now(TZ).date()).isoformat(), "words": sorted(words & seen), "names": names}


EV_DERIVE = {"cities": cities_build, "geo_not": geo_not_build}


def ev_derive_preview(collection):
    doc = EV_DERIVE[EV_COLLECTIONS[collection]["derive"]]()
    return {**ev_preview(collection, doc), "derived": True}


def ev_derive_build(collection):
    doc = EV_DERIVE[EV_COLLECTIONS[collection]["derive"]]()
    r = ev_build(collection, by="you", doc=doc, kind="derived")
    if collection == "cities.json":
        _CITIES["rx"].clear()
    if collection == "geo-not.json":
        geo_apply()
    return r


# ================================================================ flight restrictions and airspace status (FAA)
# As S2 Underground's TFR-TAK does, from the FAA's public sites and nothing else: every Temporary Flight Restriction
# (tfr.faa.gov: the list, then each one's detail file with its areas' outlines as the FAA computes them, their altitudes
# as published and the times, which are UTC), and national airspace status: each airport's ground stop, ground delay
# program, closure and delays (nasstatus.faa.gov) and the Command Center's national advisories (fly.faa.gov: a
# nationwide ground stop or ATC zero is only there). Read every TFR_EVERY seconds; a list that comes back empty or
# halved while many are held is not believed until the next read; a TFR missing from one read is kept, marked possibly
# cancelled, and dropped at the next. The NOTAM's text is the authority; the map is a depiction.
TFR_LIST = "https://tfr.faa.gov/tfrapi/exportTfrList"
TFR_DETAIL = "https://tfr.faa.gov/download/detail_{}.xml"
TFR_PAGE = "https://tfr.faa.gov/tfr3/?page=detail_{}"
NAS_AIRPORTS = "https://nasstatus.faa.gov/api/airport-events"
NAS_ADV = ("https://www.fly.faa.gov/adv/adv_list?whichAdvisories=ATCSCC&advisoryCategory=All&airflow=true&ctop=true&gStop=true&gDelay=true"
           "&route=true&other=true&date={}")
NAS_ADV_TEXT = "https://www.fly.faa.gov/adv/adv_otherdis?adv_date={}&advn={}"
NAS_PAGE = "https://nasstatus.faa.gov/"
TFR_EVERY = 15 * 60
TFR_MB = 0.01 + 0.012 + 0.04          # the list, the airports, today's advisories, each read
TFR_DETAIL_MB = 0.03
TFR_CATS = {"security": ("Security or VIP", "#C0392B"), "hazard": ("Hazard or disaster", "#E67E22"), "show": ("Air show or sports", "#D4AC0D"),
            "space": ("Space operations", "#2E86C1"), "uas": ("Drones over a gathering", "#8E44AD"), "other": ("Other", "#566573")}


def tfr_cat(reg, typ):
    r, t = (reg or "").lower(), (typ or "").upper()
    if r.startswith("99.7") or r.startswith("91.141") or t in ("SECURITY", "VIP"):
        return "security"
    if r.startswith("91.137") or r.startswith("91.138") or t == "HAZARDS":
        return "hazard"
    if r.startswith("91.145") or "SPORT" in t or "AIR SHOW" in t:
        return "show"
    if r.startswith("91.143") or "SPACE" in t:
        return "space"
    if "44812" in r or "UAS" in t:
        return "uas"
    return "other"


def tfr_deg(s):
    m = re.fullmatch(r"\s*([\d.]+)([NSEW])\s*", s or "")
    return None if not m else float(m.group(1)) * (-1 if m.group(2) in "SW" else 1)


def tfr_read(xml_text, nid):
    """One TFR's detail file to {name, reg, eff, exp, text, areas: [{name, lo, hi, rings}]}; areas with no outline kept
    without rings (text-only, never guessed)."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text)
    f = lambda el, tag: (el.findtext(".//" + tag) or "").strip()
    nots = root.findall(".//Not")
    if not nots:
        raise ValueError("no NOTAM in the file")
    n = nots[0]
    seq = f(n, "noSeqNo")
    if seq and seq.lstrip("0") != nid.split("/")[-1].lstrip("0"):
        raise ValueError(f"the file is for NOTAM {seq}, not {nid}")
    shapes = {}
    for ma in n.iter("abdMergedArea"):
        cid = f(ma, "codeId")
        ring = []
        for v in ma.findall("Avx"):
            la, lo = tfr_deg(v.findtext("geoLat")), tfr_deg(v.findtext("geoLong"))
            if la is not None and lo is not None:
                ring.append([round(lo, 5), round(la, 5)])
        if len(ring) >= 3:
            shapes[cid] = ring
    areas = []
    for g in n.iter("TFRAreaGroup"):
        a = g.find("aseTFRArea")
        if a is None:
            continue
        alt = lambda which: " ".join(x for x in (f(a, f"valDistVer{which}"), f(a, f"uomDistVer{which}"), {"HEI": "AGL", "ALT": "MSL"}.get(f(a, f"codeDistVer{which}"), f(a, f"codeDistVer{which}"))) if x)
        cid = f(g, "codeId") or f(a, "codeId")
        ring = shapes.get(cid) or next((v for k, v in shapes.items() if k and k in ET.tostring(g, encoding="unicode")), None)
        areas.append({"name": f(a, "txtName") or "Area", "lo": alt("Lower"), "hi": alt("Upper"), "rings": [ring] if ring else []})
    if not areas and shapes:
        areas = [{"name": "Area", "lo": "", "hi": "", "rings": [r]} for r in shapes.values()]
    text = re.sub(r"\s+", " ", f(n, "txtDescrUSNS"))
    return {"name": f(n, "txtLocalName") or nid, "reg": f(n.find(".//TfrNot") if n.find(".//TfrNot") is not None else n, "codeType"),
            "eff": f(n, "dateEffective"), "exp": f(n, "dateExpire"), "text": text[:2400], "areas": areas}


def tfr_ts(s):
    try:
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (ValueError, TypeError):
        return None


def tfr_cycle(force=False):
    """Every TFR_EVERY seconds: the TFR list (and the detail of each new one, the rest again hourly), the airports'
    status and today's national advisories. Each that fails keeps what it had."""
    if not plugins().get("tfr", True):
        return 0
    cur = kv_get("tfr") or {"items": {}, "at": 0}
    now = time.time()
    if not force and now - cur.get("at", 0) < TFR_EVERY - 30:
        return len(cur.get("items") or {})
    items, errs = dict(cur.get("items") or {}), {}
    try:
        _, raw, _ = fetch_bytes(TFR_LIST, limit=2_000_000, timeout=30, extra={"Accept": "application/json"})
        lst = json.loads(raw.decode("utf-8", "replace"))
        if not isinstance(lst, list):
            raise ValueError("the FAA's list is not a list")
        held = [k for k, v in items.items() if not v.get("gone")]
        if (not lst and len(held) >= 3) or (len(held) >= 10 and len(lst) < len(held) / 2 and not cur.get("dip")):
            cur["dip"] = now   # an empty or halved list is believed only when it comes again
            raise ValueError(f"the FAA's list came back with {len(lst)} of {len(held)}; held until the next read confirms it")
        cur.pop("dip", None)
        ids = set()
        reads = 0
        for x in lst:
            nid = str(x.get("notam_id") or "")
            if not re.fullmatch(r"\d/\d{1,5}", nid):
                continue
            ids.add(nid)
            it = items.get(nid) or {}
            it.update(id=nid, type=x.get("type") or "", facility=x.get("facility") or "", state=x.get("state") or "", desc=x.get("description") or "", gone=False)
            if (not it.get("read") or now - it["read"] > 3600) and reads < 25:
                try:
                    _, body, _ = fetch_bytes(TFR_DETAIL.format(nid.replace("/", "_")), limit=3_000_000, timeout=30)
                    it.update(tfr_read(body.decode("utf-8", "replace"), nid), read=now, bad="")
                    reads += 1
                except Exception as e:
                    it["bad"] = str(e)[:160]
            it["cat"] = tfr_cat(it.get("reg"), it.get("type"))
            items[nid] = it
        for k, v in list(items.items()):
            if k not in ids:
                if v.get("gone"):
                    items.pop(k)
                else:
                    v["gone"] = True    # missing from one read: possibly cancelled, dropped at the next
        cur["list_at"] = now
    except Exception as e:
        errs["TFRs"] = str(e)[:200]
        log(f"TFRs: {e}")
    try:
        _, raw, _ = fetch_bytes(NAS_AIRPORTS, limit=3_000_000, timeout=30, extra={"Accept": "application/json"})
        cur["airports"] = [nas_airport(x) for x in json.loads(raw.decode("utf-8", "replace")) if isinstance(x, dict)]
        cur["airports"] = [x for x in cur["airports"] if x]
        cur["nas_at"] = now
    except Exception as e:
        errs["Airports"] = str(e)[:200]
        log(f"NAS airports: {e}")
    try:
        cur["national"] = nas_national(cur.get("national") or [])
        cur["adv_at"] = now
    except Exception as e:
        errs["Advisories"] = str(e)[:200]
        log(f"NAS advisories: {e}")
    cur.update(items=items, at=now, errors=errs)
    kv_set("tfr", cur)
    return len(items)


def nas_airport(x):
    """An airport's status: its ground stop, ground delay program, closure or delays, with where it is."""
    try:
        la, lo = float(x.get("latitude")), float(x.get("longitude"))
    except (TypeError, ValueError):
        la = lo = None
    parts = []
    if x.get("groundStop"):
        g = x["groundStop"]
        parts.append(("stop", f"Ground stop{', ' + g.get('impactingCondition') if g.get('impactingCondition') else ''}{', until ' + g['endTime'][11:16] + 'Z' if g.get('endTime') else ''}"))
    if x.get("airportClosure") or x.get("freeForm"):
        c = x.get("airportClosure") or x.get("freeForm")
        ct = " ".join(str(c.get("text") or c.get("notamText") or "").split())[:160] if isinstance(c, dict) else ""
        parts.append(("closed", "Closed" + (f": {ct}" if ct else "")))
    if x.get("groundDelay"):
        g = x["groundDelay"]
        parts.append(("delay", f"Ground delay program, average {g.get('avgDelay') or 0:.0f} min{', ' + g['impactingCondition'] if g.get('impactingCondition') else ''}"))
    for k, w in (("departureDelay", "Departure delays"), ("arrivalDelay", "Arrival delays")):
        if x.get(k):
            d = x[k]
            parts.append(("delay", f"{w} {d.get('minDelay') or ''}{'-' + str(d.get('maxDelay')) if d.get('maxDelay') else ''} min{', ' + d['reason'] if d.get('reason') else ''}".replace("  ", " ")))
    if not parts:
        return None
    worst = "stop" if any(k == "stop" for k, _ in parts) else "closed" if any(k == "closed" for k, _ in parts) else "delay"
    return {"id": x.get("airportId") or "", "lat": la, "lon": lo, "kind": worst, "lines": [t for _, t in parts]}


NAS_NATIONAL = re.compile(r"\bnation(?:al|wide| wide)\b|\ball airports\b|\batc zero\b", re.I)


def nas_national(prev):
    """Today's and yesterday's national Command Center advisories (control element DCC or ALL with a national title):
    a nationwide ground stop or ATC zero, airborne holding and the like; a cancellation ends its kind. The site often
    answers with no advisories at random, so an empty answer is tried again and never taken as none."""
    out = {x["key"]: x for x in prev}
    for back in (1, 0):
        day = (datetime.now(timezone.utc).date() - timedelta(days=back))
        t = ""
        for _ in range(4):
            _, raw, _ = fetch_bytes(NAS_ADV.format(day.isoformat()), limit=2_000_000, timeout=30)
            t = raw.decode("utf-8", "replace")
            if "advn=" in t:
                break
            time.sleep(1.2)
        for tr in re.findall(r"<tr.*?</tr>", t, re.S):
            cells = [html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            cells = [re.sub(r"\s+", " ", c) for c in cells if c.strip()]
            if len(cells) < 5 or not cells[0].isdigit():
                continue
            num, elem, _, title, sent = cells[0], cells[1], cells[2], cells[3], cells[-1]
            if elem.split("/")[0] not in ("DCC", "ALL") or not NAS_NATIONAL.search(title):
                continue
            kind = "atc zero" if "ATC ZERO" in title.upper() else "ground stop" if "GROUND STOP" in title.upper() else "other"
            key = f"{day.isoformat()}:{num}"
            out[key] = {"key": key, "num": num, "title": title, "sent": sent, "kind": kind, "cancel": bool(re.search(r"\bCNX\b|\bCANCEL", title, re.I)),
                        "url": NAS_ADV_TEXT.format(day.strftime("%m%d%Y"), int(num))}
    keep = sorted(out.values(), key=lambda x: x["key"])[-20:]
    return keep


def nas_now():
    """The national events in force now: per kind the newest advisory decides, a cancellation ends it."""
    st = kv_get("tfr") or {}
    last = {}
    for a in sorted(st.get("national") or [], key=lambda x: x["key"]):
        last[a["kind"]] = a
    return [a for a in last.values() if not a["cancel"]]


def tfr_view():
    """Every TFR now, active first, each with its status (in effect, upcoming, possibly cancelled, text only)."""
    st = kv_get("tfr") or {}
    now = time.time()
    out = []
    for it in (st.get("items") or {}).values():
        eff, exp = tfr_ts(it.get("eff")), tfr_ts(it.get("exp"))
        status = "gone" if it.get("gone") else "upcoming" if eff and eff > now else "ended" if exp and exp < now else "active"
        out.append({**{k: it.get(k) for k in ("id", "type", "facility", "state", "desc", "name", "reg", "eff", "exp", "text", "cat")},
                    "status": status, "areas": it.get("areas") or [], "textonly": not any(a.get("rings") for a in it.get("areas") or []),
                    "url": TFR_PAGE.format(it["id"].replace("/", "_")), "label": TFR_CATS.get(it.get("cat") or "other", TFR_CATS["other"])[0]})
    order = {"active": 0, "upcoming": 1, "gone": 2, "ended": 3}
    out.sort(key=lambda x: (order[x["status"]], x.get("eff") or ""))
    return {"tfrs": out, "airports": st.get("airports") or [], "national": nas_now(), "at": st.get("at"), "errors": st.get("errors") or {},
            "on": plugins().get("tfr", True), "page": "https://tfr.faa.gov/", "nas_page": NAS_PAGE}


def tfr_layer(box, proj):
    """The Flight restrictions layer: each TFR area as its outline in its type's colour (solid in effect, dashed upcoming,
    dotted possibly cancelled), its card on the outline (a tap inside opens it) and a mark at its middle; and the
    airports with a ground stop, closure or delays."""
    v = tfr_view()
    lon0, lat0, lon1, lat1 = box
    out, legend, used = [], [], Counter()
    for t in v["tfrs"]:
        if t["status"] == "ended":
            continue
        name, col = TFR_CATS.get(t["cat"] or "other", TFR_CATS["other"])
        when = f"{(t.get('eff') or '')[:16].replace('T', ' ')}Z to {(t.get('exp') or 'further notice')[:16].replace('T', ' ')}{'Z' if t.get('exp') else ''}"
        state = {"active": "In effect", "upcoming": "Not in effect yet", "gone": "Dropped from the FAA's list: possibly cancelled"}[t["status"]]
        dash = "" if t["status"] == "active" else ' stroke-dasharray="6 4"' if t["status"] == "upcoming" else ' stroke-dasharray="1.5 3"'
        for a in t["areas"]:
            for ring in a.get("rings") or []:
                if max(p[0] for p in ring) < lon0 or min(p[0] for p in ring) > lon1 or max(p[1] for p in ring) < lat0 or min(p[1] for p in ring) > lat1:
                    continue
                used[t["cat"]] += 1
                j = mark_data(k=f"TFR {t['id']}, {name.lower()}", h=t.get("desc") or t.get("name") or t["id"], d=when,
                              p=f"{state}. {a['name']}: {a.get('lo') or 'surface'} to {a.get('hi') or '?'}", x=(t.get("text") or "")[:600],
                              s=f"FAA, tfr.faa.gov ({t.get('reg') or t.get('type')})", u=t["url"])
                d = "M" + " ".join(f"{x:.1f},{y:.1f}" for x, y in (proj(la, lo) for lo, la in ring)) + "Z"
                out.append(f'<path class="tfr" d="{d}" fill="{col}" fill-opacity=".18" stroke="{col}" stroke-width="2.2"{dash} vector-effect="non-scaling-stroke" pointer-events="none"'
                           f'{j.replace(" data-j=", " data-zj=", 1)}/>')
                cx, cy = proj(sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring))
                out.append(f'<rect x="{cx - 4:.1f}" y="{cy - 4:.1f}" width="8" height="8" fill="{col}" stroke="#10151B" stroke-width="1.2" data-mk="tfr"{j}/>')
    acol = {"stop": "#C0392B", "closed": "#10151B", "delay": "#E67E22"}
    aw = {"stop": "Airport ground stop", "closed": "Airport closed", "delay": "Airport delays"}
    for ap in v["airports"]:
        if ap.get("lat") is None or not (lon0 <= ap["lon"] <= lon1 and lat0 <= ap["lat"] <= lat1):
            continue
        used["ap:" + ap["kind"]] += 1
        x, y = proj(ap["lat"], ap["lon"])
        j = mark_data(k=aw[ap["kind"]], h=ap["id"], x="; ".join(ap["lines"]), s="FAA, National Airspace System status", u=NAS_PAGE)
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{acol[ap["kind"]]}" stroke="#fff" stroke-width="1.6" data-mk="nas"{j}/>'
                   f'<text x="{x + 7:.1f}" y="{y + 4:.1f}" style="font:800 12px system-ui,sans-serif;fill:{acol[ap["kind"]]};stroke:#fff;stroke-width:3px;paint-order:stroke">{html.escape(ap["id"])}</text>')
    if not out:
        return "", [], ""
    legend = [map_swatch(TFR_CATS[c][1], f"TFR: {TFR_CATS[c][0]}", n=used[c], key="tfr", shape="area") for c in TFR_CATS if used.get(c)]
    legend += [map_swatch(acol[k], aw[k], n=used["ap:" + k], key="nas") for k in acol if used.get("ap:" + k)]
    return map_layer("tfr", out), legend, (f"Flight restrictions and airports: FAA, read {datetime.fromtimestamp(v['at'], timezone.utc).strftime('%-d %b %H:%M UTC')}" if v.get("at") else "")


# ================================================================ what changed in 24h
# Each theater's last 24 hours against its usual day: the mean and spread of the SIG_DAYS calendar days before today,
# as many of them as Piquet holds. A day's counts are kept in signal_days, so the usual day outlives each source's own
# keep (FIRMS 7 days, trackers 4). Unusual: well above the usual day; Quieter: well below a busy one; First: something
# where there had been none. Fewer than SIG_MIN_DAYS days held: no flag yet. A command adds up its theaters, each event
# once; a country takes the theaters it is in.
SIG_DAYS = 28
SIG_MIN_DAYS = 7
SIG_Z = 2.0
SIG_MIN_UNUSUAL = 3          # an Unusual count is at least this
SIG_MIN_QUIET = 4            # a Quieter day is only told for a usual day of at least this
SIG_CACHE = 600
_SIG = {"at": 0, "lock": threading.Lock(), "views": {}}

# key, label, group, source line. The group orders them on the page.
SIGNALS = [
    ("events", "Events first seen", "Reporting", "Piquet's events"),
    ("reports", "Reports on them", "Reporting", "Piquet's events"),
    ("strikes", "Strike events", "Fighting", "As reported"),
    ("killed", "Killed", "Fighting", "As reported"),
    ("civ", "Events hitting civilians", "Fighting", "As reported"),
    ("drones", "Drones launched", "Fighting", "As reported"),
    ("missiles", "Missiles launched", "Fighting", "As reported"),
    ("ships", "Ship incidents", "Fighting", "As reported"),
    *[(f"inc:{k}", v, "Incidents", "Incidents placed on the map") for k, v in INCIDENT_LABELS.items()],
    ("ground_gain", "Ground Russia gained, km²", "Fighting", "ISW"),
    ("ground_loss", "Ground Russia lost, km²", "Fighting", "ISW"),
    ("pla_air", "PLA aircraft around Taiwan", "Fighting", "Taiwan MND"),
    ("pla_ships", "PLA navy ships around Taiwan", "Fighting", "Taiwan MND"),
    ("pla_official", "PRC official ships around Taiwan", "Fighting", "Taiwan MND"),
    ("pla_crossed", "PLA aircraft across the median line", "Fighting", "Taiwan MND"),
    ("pla_balloons", "PRC balloons", "Fighting", "Taiwan MND"),
    ("js_china", "Japan Joint Staff releases on Chinese forces", "Fighting", "Japan Joint Staff"),
    ("air_all", "Military aircraft heard", "Fighting", "adsb.lol"),
    ("air_key", "Tankers and surveillance aircraft heard", "Fighting", "adsb.lol"),
    ("ioda", "Internet outages", "Trackers", "IODA"),
    ("adv", "U.S. travel advisory levels changed", "Trackers", "State Department"),
    ("unsc", "UN Security Council meetings on it", "Trackers", "UN Dag Hammarskjöld Library"),
    ("unsc_veto", "UN Security Council drafts vetoed on it", "Trackers", "UN Dag Hammarskjöld Library"),
    ("fires", "Heat spots", "Fires", "NASA FIRMS"),
    ("tracks", "Tracker posts", "Trackers", "The trackers"),
    ("cip", "S2 CIP reports", "Trackers", "S2 Underground"),
]
SIG_LABEL = {k: (lab, grp, src) for k, lab, grp, src in SIGNALS}
SIG_GROUPS = ["Reporting", "Fighting", "Incidents", "Fires", "Trackers"]


def sig_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS signal_days(tid TEXT, sig TEXT, day TEXT, val REAL, PRIMARY KEY(tid, sig, day))")
    return c


def sig_day(ts):
    return datetime.fromtimestamp(ts, TZ).date().isoformat()


def sig_runs(days):
    """The days of a set that are whole: the first day of each unbroken run is left out, since Piquet started (or came
    back) part way through it."""
    have = set(days)
    return {d for d in have if (datetime.fromisoformat(d) - timedelta(days=1)).date().isoformat() in have}


def sig_held(c, sql, lo):
    """The whole days a table holds anything for, from the hours it has rows in, and the days Piquet marked as run."""
    days = {sig_day(h * 3600) for (h,) in c.execute(sql, (lo,)).fetchall()}
    try:
        days |= {d for (d,) in sig_db().execute("SELECT day FROM signal_days WHERE tid='*' AND sig='ran'")}
    except Exception:
        pass
    return sig_runs(days)


def sig_points(tids, lo):
    """{source: (days held, [(ts, id, {signal: value})])} for these theaters since lo. The days held are those the source
    has anything for in any theater (Piquet ran), so a day it was off is missing, not quiet."""
    tids = list(tids)
    q = ",".join("?" * len(tids))
    c, out = db(), {}
    # The battle records: one per event and theater, each event's figures as most of its reports give them.
    held = sig_held(c, "SELECT DISTINCT CAST(ts / 3600 AS INT) FROM battle WHERE ts >= ?", lo)
    rows = c.execute(f"SELECT eid, ts, data FROM battle WHERE theater IN ({q}) AND ts >= ?", (*tids, lo)).fetchall() if tids else []
    pts = []
    for eid, ts, d in rows:
        x = json.loads(d)
        off = bool(withheld("tolls"))
        cap = lambda k: 0 if off else x.get(k, 0) if x.get(k, 0) <= battle_cap(k) else 0
        pts.append((ts, eid, {"events": 1, "reports": x.get("n_reports", 0), "strikes": 1 if x.get("strikes") else 0,
                              "killed": cap("killed"), "civ": 1 if x.get("civ") else 0, "drones": cap("drones"),
                              "missiles": cap("missiles"), "ships": 1 if x.get("ship") else 0}))
    out["battle"] = (held, pts)
    # Incidents: one a placed event (GDELT's filled days too).
    held = sig_held(c, "SELECT DISTINCT CAST(ts / 3600 AS INT) FROM incidents WHERE ts >= ?", lo)
    rows = c.execute(f"SELECT id, kind, ts FROM incidents WHERE theater IN ({q}) AND ts >= ?", (*tids, lo)).fetchall() if tids and not withheld("attacks") else []
    out["incidents"] = (held, [(ts, i.split(":", 1)[0], {f"inc:{k}": 1}) for i, k, ts in rows])
    # NASA FIRMS, with a key only.
    if kv_get("firms"):
        try:
            fc = firms_db()
            held = sig_held(fc, "SELECT DISTINCT CAST(ts / 3600 AS INT) FROM firms WHERE ts >= ?", lo)
            rows = fc.execute(f"SELECT id, ts FROM firms WHERE tid IN ({q}) AND ts >= ?", (*tids, lo)).fetchall() if tids else []
            if held:
                out["firms"] = (held, [(ts, i, {"fires": 1}) for i, ts in rows])
        except Exception as e:
            log(f"signals: FIRMS left out ({e})")
    # Tracker posts, as kept (4 days).
    posts = kv_get("war_tracks", []) or []
    if posts:
        held = sig_runs({sig_day(p["ts"]) for p in posts if p.get("ts")})
        out["tracks"] = (held, [(p["ts"], p.get("url") or p.get("title"), {"tracks": 1}) for p in posts
                          if p.get("ts", 0) >= lo and set(p.get("theaters") or []) & set(tids)])
    # ISW's ground, a copy a day, for a theater in Ukraine: each copy against the one before, at midday of its date.
    if any("Ukraine" in (t.get("countries") or []) for t in load_theaters() if t["id"] in tids):
        try:
            rows = terr_db().execute("SELECT pub, gain, loss FROM terr WHERE gain IS NOT NULL").fetchall()
            if rows:
                noon = lambda p: datetime.strptime(p, "%Y-%m-%d").replace(hour=12, tzinfo=TZ).timestamp()
                out["ground"] = (sig_runs({p for p, _, _ in rows}) | {p for p, _, _ in rows},
                                 [(noon(p), p, {"ground_gain": g_, "ground_loss": l_}) for p, g_, l_ in rows if noon(p) >= lo])
        except Exception as e:
            log(f"signals: ground left out ({e})")
    # Taiwan's daily reports (the 24 hours to 6 a.m. Taipei time, set at that hour) and Japan's releases on Chinese forces.
    if any("Taiwan" in (t.get("countries") or []) for t in load_theaters() if t["id"] in tids):
        try:
            c6 = lambda d: datetime.strptime(d, "%Y-%m-%d").replace(hour=6, tzinfo=timezone(timedelta(hours=8))).timestamp()
            rows = pla_db().execute("SELECT day, aircraft, ships, official, crossed, balloons FROM pla_tw").fetchall()
            if rows:
                out["pla"] = ({sig_day(c6(d) - 1) for d, *_ in rows},
                              [(c6(d) - 1, d, {"pla_air": a, "pla_ships": s_, "pla_official": o, "pla_crossed": x, "pla_balloons": b_})
                               for d, a, s_, o, x, b_ in rows if c6(d) >= lo])
            js_days = [d for (d,) in pla_db().execute("SELECT day FROM pla_js WHERE who LIKE '%Chinese%'")]
            if (kv_get("pla") or {}).get("at"):
                noon = lambda d: datetime.strptime(d, "%Y-%m-%d").replace(hour=12, tzinfo=TZ).timestamp()
                first = pla_db().execute("SELECT MIN(day) FROM pla_js").fetchone()[0] or sig_day(time.time())
                held = {sig_day(lo + i * 86400) for i in range(int((time.time() - lo) // 86400) + 1)}
                out["js"] = ({d for d in held if d >= first}, [(noon(d), f"{d}:{i}", {"js_china": 1}) for i, d in enumerate(js_days) if noon(d) >= lo])
        except Exception as e:
            log(f"signals: PLA activity left out ({e})")
    # Military aircraft heard inside the theaters' frames: each aircraft once a day it was heard.
    if (kv_get("air_state") or {}).get("at"):
        try:
            ths = [t for t in load_theaters() if t["id"] in tids]
            boxes = [theater_box("w", t["id"], [t]) for t in ths]
            ac = air_db()
            rows, held = [], set()
            for (b0, b1, b2, b3) in boxes:
                rows += ac.execute("SELECT hex, MIN(ts), role, CAST(ts / 86400 AS INT) FROM air WHERE ts >= ? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? "
                                   "GROUP BY hex, CAST(ts / 86400 AS INT)", (lo, b0, b2, b1, b3)).fetchall()
            held = sig_runs({sig_day(h * 3600) for (h,) in ac.execute("SELECT DISTINCT CAST(ts / 3600 AS INT) FROM air WHERE ts >= ?", (lo,))})
            pts = [(ts, f"{hx}:{d}", {"air_all": 1, "air_key": 1 if role in ("tanker", "isr") else 0}) for hx, ts, role, d in rows]
            # The last 24 hours count each aircraft once, not once a calendar day.
            last = {hx for hx, ts, _, _ in rows if ts >= time.time() - 86400}
            out["air"] = (held, pts)
            out["_air_now"] = {"air_all": len(last), "air_key": len({hx for hx, ts, role, _ in rows if ts >= time.time() - 86400 and role in ("tanker", "isr")})}
        except Exception as e:
            log(f"signals: aircraft left out ({e})")
    # Internet outages that began in the theaters' countries, from IODA.
    if (kv_get("ioda") or {}).get("at"):
        try:
            places = sorted({cc for t in load_theaters() if t["id"] in tids for cc in t.get("countries") or []})
            qq = ",".join("?" * len(places))
            ic = ioda_db()
            rows = ic.execute(f"SELECT id, start FROM ioda WHERE country IN ({qq}) AND start >= ?", (*places, lo)).fetchall() if places else []
            held = sig_runs({sig_day(r_) for (r_,) in ic.execute("SELECT read FROM ioda WHERE read >= ?", (lo,))} | {sig_day(time.time())})
            out["ioda"] = (held, [(st_, i, {"ioda": 1}) for i, st_ in rows])
        except Exception as e:
            log(f"signals: outages left out ({e})")
    # Travel advisory levels changed in the theaters' countries (counted from Piquet's first read).
    st_adv = kv_get("adv") or {}
    if st_adv.get("first"):
        try:
            places = sorted({cc for t in load_theaters() if t["id"] in tids for cc in t.get("countries") or []})
            qq = ",".join("?" * len(places))
            rows = adv_db().execute(f"SELECT country, at FROM adv_hist WHERE country IN ({qq}) AND at >= ?", (*places, lo)).fetchall() if places else []
            days_adv = {sig_day(st_adv["first"] + i * 86400) for i in range(int((time.time() - st_adv["first"]) // 86400) + 1)}
            out["adv"] = (sig_runs(days_adv), [(at, f"{c_}:{at}", {"adv": 1}) for c_, at in rows])
        except Exception as e:
            log(f"signals: advisories left out ({e})")
    # The Security Council's meetings naming the theaters' countries, at midday of the day held, and the drafts vetoed.
    st_un = kv_get("unsc") or {}
    if st_un.get("at"):
        try:
            places = sorted({cc for t in load_theaters() if t["id"] in tids for cc in t.get("countries") or []})
            noon = lambda d: datetime.strptime(d, "%Y-%m-%d").replace(hour=12, tzinfo=TZ).timestamp()
            pts = [(noon(m["day"]), m["rec"], {"unsc": 1, "unsc_veto": sum(1 for o in m["outcomes"] if o["vetoed"])})
                   for m in unsc_meetings(SIG_DAYS + 2, places)] if places else []
            first = unsc_db().execute("SELECT MIN(day) FROM unsc_meet").fetchone()[0] or sig_day(time.time())
            held = {sig_day(lo + i * 86400) for i in range(int((time.time() - lo) // 86400) + 1)}
            out["unsc"] = ({d for d in held if d >= first}, [p for p in pts if p[0] >= lo])
        except Exception as e:
            log(f"signals: Security Council left out ({e})")
    # S2's own CIP reports in the theaters' countries.
    cv = cip_data()
    if cv.get("at"):
        places = {cc for t in load_theaters() if t["id"] in tids for cc in t.get("countries") or []}
        a = cv["at"] - (cv.get("days") or 7) * 86400
        out["cip"] = (sig_runs({sig_day(a + i * 86400) for i in range(int((cv["at"] - a) // 86400) + 1)}),
                      [(i["ts"], i["id"], {"cip": 1}) for i in cv.get("items", []) if i.get("s2") and i.get("ts") and i["ts"] >= lo
                       and i.get("country") in places])
    return out


SIG_SOURCE = {"battle": ["events", "reports", "strikes", "killed", "civ", "drones", "missiles", "ships"],
              "incidents": [f"inc:{k}" for k in INCIDENT_LABELS], "firms": ["fires"], "tracks": ["tracks"], "cip": ["cip"],
              "ground": ["ground_gain", "ground_loss"], "pla": ["pla_air", "pla_ships", "pla_official", "pla_crossed", "pla_balloons"],
              "js": ["js_china"], "air": ["air_all", "air_key"], "ioda": ["ioda"], "adv": ["adv"], "unsc": ["unsc", "unsc_veto"]}


def sig_series(tids, now=None):
    """{signal: {"now": last 24h, "days": {day: value}}} for these theaters, each event counted once, and the days
    the sources hold from Piquet's own tables, the rest from signal_days."""
    now = now or time.time()
    today = datetime.fromtimestamp(now, TZ).date()
    start = datetime.combine(today - timedelta(days=SIG_DAYS), datetime.min.time(), TZ).timestamp()
    days = [(today - timedelta(days=i)).isoformat() for i in range(1, SIG_DAYS + 1)]
    out = {}
    got = sig_points(tids, min(start, now - 86400))
    fix = got.pop("_air_now", None)
    for src, (held, pts) in got.items():
        seen, cur, by = set(), Counter(), defaultdict(Counter)
        for ts, pid, vals in pts:
            if (pid, tuple(vals)) in seen:
                continue
            seen.add((pid, tuple(vals)))
            if ts >= now - 86400:
                cur.update(vals)
            d = sig_day(ts)
            by[d].update(vals)
        for k in SIG_SOURCE[src]:
            out[k] = {"now": cur.get(k, 0), "days": {d: by[d].get(k, 0) for d in days if d in held}}
    if fix:
        for k, v in fix.items():
            if k in out:
                out[k]["now"] = v
    # Days past what the sources hold, from the counts kept each day.
    if tids and out:
        try:
            q = ",".join("?" * len(tids))
            kept = defaultdict(float)
            for sig, day, val in sig_db().execute(f"SELECT sig, day, val FROM signal_days WHERE tid IN ({q}) AND day >= ?", (*tids, days[-1])):
                kept[(sig, day)] += val
            for (sig, day), val in kept.items():
                if sig in out and day in days and day not in out[sig]["days"]:
                    out[sig]["days"][day] = val
        except Exception as e:
            log(f"signals: kept days left out ({e})")
    return out


def sig_judge(now_v, vals):
    """The usual day of these daily values and how today's 24 hours stands against it."""
    n = len(vals)
    if not n:
        return {"days": 0, "flag": "", "mean": None}
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / n)
    spread = max(sd, math.sqrt(mean) if mean > 0 else 0, 1.0)
    z = (now_v - mean) / spread
    flag, since = "", None
    if n >= SIG_MIN_DAYS:
        if now_v > 0 and not any(vals):
            flag, since = "first", n
        elif now_v >= SIG_MIN_UNUSUAL and z >= SIG_Z:
            flag = "unusual"
        elif mean >= SIG_MIN_QUIET and now_v <= mean - SIG_Z * spread:
            flag = "quieter"
    return {"days": n, "mean": round(mean, 1), "sd": round(sd, 1), "lo": min(vals), "hi": max(vals), "z": round(z, 1),
            "flag": flag, "since": since, "most": n >= SIG_MIN_DAYS and now_v > max(vals) and now_v > 0}


def sig_view(tids, now=None):
    """These theaters' signals: each with the last 24 hours, the usual day and a flag, those flagged first, and the
    events that led the last 24 hours."""
    now = now or time.time()
    tids = [t for t in tids if t]
    rows = []
    for k, s in sig_series(tids, now).items():
        days = s["days"]
        j = sig_judge(s["now"], list(days.values()))
        if not s["now"] and not j.get("hi"):
            continue
        lab, grp, src = SIG_LABEL[k]
        rows.append({"key": k, "label": lab, "group": grp, "src": src, "now": s["now"], **j,
                     "spark": [days.get((datetime.fromtimestamp(now, TZ).date() - timedelta(days=i)).isoformat()) for i in range(SIG_DAYS, 0, -1)]})
    order = {"unusual": 0, "first": 1, "quieter": 2, "": 3}
    rows.sort(key=lambda r: (order[r["flag"]], SIG_GROUPS.index(r["group"]), [x[0] for x in SIGNALS].index(r["key"])))
    lead = []
    if tids:
        q = ",".join("?" * len(tids))
        seen = set()
        for eid, d in db().execute(f"SELECT eid, data FROM battle WHERE theater IN ({q}) AND ts >= ?", (*tids, now - 86400)).fetchall():
            if eid in seen:
                continue
            seen.add(eid)
            x = json.loads(d)
            lead.append({"id": eid, "headline": (x.get("headline") or "")[:200], "reports": x.get("n_reports", 0),
                         "url": (x.get("urls") or [""])[0], "ts": x["ts"]})
        lead.sort(key=lambda e: -e["reports"])
    return {"signals": rows, "flags": sum(1 for r in rows if r["flag"] in ("unusual", "first")),
            "quieter": sum(1 for r in rows if r["flag"] == "quieter"), "lead": lead[:5], "at": now,
            "days": next((r["days"] for r in rows if r["key"] == "events"), max((r["days"] for r in rows), default=0))}


def sig_record():
    """Each theater's days as its sources hold them, kept in signal_days so the usual day outlives the sources'
    keep, and every theater's view worked out once for the pages. Run after each analysis."""
    now = time.time()
    terr_seed()
    views, keep = {}, []
    for t in load_theaters():
        try:
            for k, s in sig_series([t["id"]], now).items():
                keep += [(t["id"], k, d, v) for d, v in s["days"].items()]
            views[t["id"]] = {"id": t["id"], "name": t["name"], "tids": [t["id"]], **sig_view([t["id"]], now)}
        except Exception as e:
            log(f"signals: {t['id']} left out ({e})")
    c = sig_db()
    with c:
        c.executemany("INSERT OR REPLACE INTO signal_days VALUES(?,?,?,?)", keep + [("*", "ran", sig_day(now), 1)])
        c.execute("DELETE FROM signal_days WHERE day < ?", ((datetime.fromtimestamp(now, TZ).date() - timedelta(days=SIG_DAYS + 7)).isoformat(),))
    with _SIG["lock"]:
        _SIG.update(at=now, views={("theater", k): v for k, v in views.items()})
    return len(views)


def sig_for(kind, key, wait=False):
    """A theater's, command's or country's signals, worked out at most every SIG_CACHE seconds. An older copy is
    answered at once and worked out again in the background (wait=True works it out first)."""
    with _SIG["lock"]:
        v = _SIG["views"].get((kind, key))
        if v and time.time() - v["at"] < SIG_CACHE:
            return v
    if v and not wait:
        with _SIG["lock"]:
            busy = (kind, key) in _SIG_ONE
            _SIG_ONE.add((kind, key))
        if not busy:
            threading.Thread(target=lambda: _sig_try(kind, key), daemon=True, name="signals-one").start()
        return v
    if kind == "theater":
        t = next((x for x in load_theaters() if x["id"] == key), None)
        if not t:
            raise LookupError("No such theater.")
        tids, name = [key], t["name"]
    elif kind == "command":
        ths = com_theaters(key)
        tids, name = [x["id"] for x in ths], next((c.get("short") or c["name"] for c in commands_all() if c["id"] == key), key)
    elif kind == "country":
        tids, name = [t["id"] for t in load_theaters() if key in (t.get("countries") or [])], key
    else:
        raise LookupError("Signals are kept for a theater, command or country.")
    v = {"id": key, "name": name, "theaters": [t["name"] for t in load_theaters() if t["id"] in tids], "tids": tids, **sig_view(tids)}
    with _SIG["lock"]:
        _SIG["views"][(kind, key)] = v
    return v


_SIG_ONE = set()


def _sig_try(kind, key):
    try:
        sig_for(kind, key, wait=True)
    except Exception as e:
        log(f"signals: {kind} {key} not worked out ({e})")
    finally:
        with _SIG["lock"]:
            _SIG_ONE.discard((kind, key))


_SIG_BG = {"on": False}


def sig_record_soon():
    """sig_record in a thread of its own, one at a time."""
    with _SIG["lock"]:
        if _SIG_BG["on"]:
            return
        _SIG_BG["on"] = True

    def run():
        try:
            sig_record()
        except Exception as e:
            log(f"signals: background refresh failed ({e})")
        finally:
            _SIG_BG["on"] = False
    threading.Thread(target=run, daemon=True, name="signals-refresh").start()


def sig_all(wait=False):
    """The War Room's Unusual in the last 24h: every theater with something flagged, the most flags first. With
    nothing worked out yet (just started), the page gets an empty list marked pending while it is worked out in the
    background; a brief (wait=True) waits for it."""
    with _SIG["lock"]:
        fresh = _SIG["at"] and time.time() - _SIG["at"] < 2 * 3600
        views = [v for (k, _), v in _SIG["views"].items() if k == "theater"]
    # Stale (no analysis ran: Piquet stopped or paused) or not yet worked out since a start: the page gets what is
    # held at once and the views are worked out again in the background (done in the request, it held
    # the War Room 11 s on average on a Pi, 48 s at worst). A first start with nothing held waits for it once.
    if not fresh:
        if views or not wait:
            sig_record_soon()
            if not views:
                return {"at": 0, "theaters": [], "held": 0, "pending": True}
        else:
            sig_record()
            with _SIG["lock"]:
                views = [v for (k, _), v in _SIG["views"].items() if k == "theater"]
    out = []
    for v in views:
        hits = [r for r in v["signals"] if r["flag"]]
        if hits:
            out.append({"id": v["id"], "name": v["name"], "flags": v["flags"], "quieter": v["quieter"], "days": v["days"],
                        "signals": hits, "lead": v["lead"][:2]})
    out.sort(key=lambda x: (-x["flags"], -x["quieter"], x["name"]))
    return {"at": _SIG["at"], "theaters": out, "held": max((v["days"] for v in views), default=0)}


def sig_brief():
    """Every theater's signals for a brief, kept with it: those flagged first, each with its line in words."""
    sig_all(wait=True)
    with _SIG["lock"]:
        views = [v for (k, _), v in _SIG["views"].items() if k == "theater"]
    where = {t["id"]: t.get("countries") or [] for t in load_theaters()}
    out = [{"id": v["id"], "name": v["name"], "countries": where.get(v["id"], []), "flags": v["flags"], "quieter": v["quieter"],
            "days": v["days"], "at": v["at"], "line": sig_words(v), "lead": v["lead"],
            "signals": [{k: r.get(k) for k in ("key", "label", "group", "now", "mean", "lo", "hi", "days", "flag", "since", "most")} for r in v["signals"]]}
           for v in views]
    out.sort(key=lambda x: (-x["flags"], -x["quieter"], x["name"]))
    return out


def sig_words(v):
    """A theater's signals in a line: what stood out above and below its usual day, or nothing."""
    up = [sig_text(r) for r in v["signals"] if r["flag"] in ("unusual", "first")]
    down = [sig_text(r) for r in v["signals"] if r["flag"] == "quieter"]
    parts = ([("Above its usual day: " + "; ".join(up[:4]))] if up else []) + ([("Below it: " + "; ".join(down[:3]))] if down else [])
    return ". ".join(parts) + "." if parts else ""


def sig_text(r):
    """One flagged signal in words: "Strike events 9 (usual 2.1)"."""
    usual = f"usual {r['mean']:g}" if r.get("mean") is not None else ""
    if r["flag"] == "first":
        return f"{r['label']} {r['now']:,} (first in {r['since']} days)"
    return f"{r['label']} {r['now']:,} ({usual}{', most in ' + str(r['days']) + ' days' if r.get('most') else ''})"


def sig_line(tid):
    """A brief's line for a theater: what stood out in the last 24 hours against its usual day, or nothing."""
    try:
        v = sig_for("theater", tid)
    except Exception as e:
        log(f"signals: brief line left out ({e})")
        return ""
    w = sig_words(v)
    return ("Last 24h: " + w) if w else ""



# ================================================================ satellites (CelesTrak)
# CelesTrak's public orbital elements (GP data, two-line element sets) for its military group and its navigation group
# (GPS, GLONASS, Galileo, BeiDou and the regional systems), with each object's catalogue record for its owner, launch and
# orbit: about 20 KB a read, read once a day while the Satellites layer is on (it is off until turned on, after its data
# estimate). Positions are worked out on the device from these elements (satellite.js, SGP4), so the layer moves live
# without any further download. Only objects with public elements are listed: the most secret ones have none.
SAT_GROUPS = {"military": "Military", "gnss": "Navigation (GPS, GLONASS, Galileo, BeiDou)"}
SAT_GP = "https://celestrak.org/NORAD/elements/gp.php?GROUP={}&FORMAT=tle"
SAT_CAT = "https://celestrak.org/satcat/records.php?GROUP={}"
SAT_PAGE = "https://celestrak.org/"
SAT_EVERY = 86400
SAT_KB = 22                # one day's read, compressed, before any is measured
# CelesTrak's owner codes, as named here; an owner not listed shows its code.
SAT_OWNERS = {"US": "United States", "CIS": "Russia", "PRC": "China", "GER": "Germany", "FR": "France", "UK": "United Kingdom", "CA": "Canada",
              "IT": "Italy", "SPN": "Spain", "JPN": "Japan", "IND": "India", "ISRA": "Israel", "IRAN": "Iran", "NKOR": "North Korea", "KOR": "South Korea",
              "AUS": "Australia", "TURK": "Turkey", "NATO": "NATO", "ESA": "European Space Agency", "EUTE": "Eutelsat (Europe)", "EUME": "EUMETSAT (Europe)",
              "SES": "SES (Luxembourg)", "IM": "Inmarsat (United Kingdom)", "ITSO": "Intelsat", "UAE": "United Arab Emirates", "SAUD": "Saudi Arabia",
              "BRAZ": "Brazil", "PAKI": "Pakistan", "NOR": "Norway", "SWED": "Sweden", "NETH": "Netherlands", "POL": "Poland", "LUXE": "Luxembourg"}
# European bodies count with their members (allies of the United States) for the symbol's colour.
SAT_ALLIED = {"ESA", "EUTE", "EUME", "SES", "IM", "NATO"}
SAT_STATUS = {"+": "operational", "-": "not operational", "P": "partly operational", "B": "backup or standby", "S": "spare", "X": "extended mission", "D": "decayed", "?": "unknown"}


def sat_on():
    if LIVE_TRACKS_OFF:
        return False
    return bool((kv_get("sats") or {}).get("on"))


def sat_kb():
    got = (kv_get("sat_state") or {}).get("kb") or []
    return (sum(got) / len(got)) if got else SAT_KB


def sat_month_mb():
    return round(sat_kb() * 30 / 1000 * FRAMING, 2)


def sat_tle(text):
    """CelesTrak's three-line sets (name, line 1, line 2) as {norad: (name, l1, l2)}."""
    lines = [x.rstrip() for x in text.splitlines() if x.strip()]
    out = {}
    for i in range(len(lines) - 2):
        a, b, c = lines[i], lines[i + 1], lines[i + 2]
        if b.startswith("1 ") and c.startswith("2 ") and not a.startswith(("1 ", "2 ")) and len(b) >= 69 and len(c) >= 69:
            try:
                out[int(b[2:7])] = (a.strip()[:40], b[:69], c[:69])
            except ValueError:
                continue
    return out


def sat_aff(owner):
    """The symbol's affiliation for an owner: the United States, its allies and European bodies friendly."""
    if owner in SAT_ALLIED:
        return "F"
    return sym_aff(SAT_OWNERS.get(owner, owner))


def sat_orbit(per, apo, peri):
    """LEO, MEO, GEO or HEO from the period (minutes) and the heights (km)."""
    if not per:
        return ""
    if apo and peri and apo - peri > 10000:
        return "HEO (highly elliptical)"
    if 1400 <= per <= 1480:
        return "GEO (geosynchronous)"
    if per < 128:
        return "LEO (low Earth orbit)"
    return "MEO (medium Earth orbit)"


def sat_rows(tles, cats, group):
    """The satellites of one group: elements, name, owner and orbit, newest elements only."""
    cat = {int(c.get("NORAD_CAT_ID") or 0): c for c in cats if isinstance(c, dict)}
    out = []
    for no, (name, l1, l2) in sorted(tles.items()):
        c = cat.get(no) or {}
        own = str(c.get("OWNER") or "")
        out.append({"n": no, "name": name, "l1": l1, "l2": l2, "g": group, "owner": own, "own": SAT_OWNERS.get(own, own or "not given"), "aff": sat_aff(own) if own else "U",
                    "id": c.get("OBJECT_ID") or "", "launch": c.get("LAUNCH_DATE") or "", "per": c.get("PERIOD"), "inc": c.get("INCLINATION"),
                    "apo": c.get("APOGEE"), "peri": c.get("PERIGEE"), "orbit": sat_orbit(c.get("PERIOD"), c.get("APOGEE"), c.get("PERIGEE")),
                    "status": SAT_STATUS.get(str(c.get("OPS_STATUS_CODE") or ""), "")})
    return out


def sat_cycle(force=False):
    """One read of CelesTrak's military and navigation groups, once a day while the layer is on."""
    if LIVE_TRACKS_OFF or (not sat_on() and not force):
        return 0
    st = kv_get("sat_state") or {}
    sats, raw_n, errs = [], 0, []
    for g in SAT_GROUPS:
        try:
            _, raw, _ = fetch_bytes(SAT_GP.format(g), limit=2_000_000, timeout=40)
            _, rawc, _ = fetch_bytes(SAT_CAT.format(g), limit=2_000_000, timeout=40)
        except (OSError, ValueError, HTTPError) as e:
            errs.append(f"{g}: {str(e)[:80]}")
            continue
        raw_n += len(raw) + len(rawc)
        tles = sat_tle(raw.decode("utf-8", "replace"))
        try:
            cats = json.loads(rawc.decode("utf-8", "replace"))
        except ValueError:
            cats = []
        sats += sat_rows(tles, cats if isinstance(cats, list) else [], g)
    if not sats:
        # Nothing came: what was kept stays, and the reason is shown.
        kv_set("sat_state", {**st, "err": "; ".join(errs) or "CelesTrak sent no elements", "tried": time.time()})
        return 0
    seen = {}
    for x in sats:
        seen.setdefault(x["n"], x)
    # What came over the line, compressed: about a third of the text as read.
    kb = ((st.get("kb") or []) + [round(raw_n / 3 / 1000, 1)])[-10:]
    kv_set("sat_data", {"at": time.time(), "sats": list(seen.values())})
    kv_set("sat_state", {"at": time.time(), "n": len(seen), "kb": kb, "err": "; ".join(errs)})
    return len(seen)


def sat_set(on):
    """The Satellites layer's reads on or off; on reads at once, in the background."""
    if LIVE_TRACKS_OFF and on:
        raise ValueError(LIVE_OFF_MSG)
    kv_set("sats", {**(kv_get("sats") or {}), "on": bool(on)})
    record("system", "satellites", "info", "Satellites (CelesTrak): " + ("read once a day" if on else "off"))
    if on and not (kv_get("sat_state") or {}).get("at"):
        def first():
            try:
                sat_cycle(True)
            except Exception as e:
                log(f"satellites: first read failed ({e})")
        threading.Thread(target=first, daemon=True, name="sats").start()
    return sat_status()


def sat_status():
    st = kv_get("sat_state") or {}
    return {"on": sat_on(), "at": st.get("at"), "n": st.get("n"), "err": st.get("err") or "", "month_mb": sat_month_mb(),
            "groups": SAT_GROUPS, "page": SAT_PAGE}


def sat_view():
    """The satellites as kept, for the browser to place: elements, names, owners and orbits."""
    d = kv_get("sat_data") or {}
    return {**sat_status(), "sats": d.get("sats") or []}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
