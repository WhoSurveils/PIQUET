"""Article fingerprints: what identifies each article Piquet reads, kept in a store of its own until the reader
purges it, to find the same article republished, near copies, borrowed sentences, credits and separate
reporting of one story.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import hashlib, json, os, queue, random, re, sqlite3, threading, time
from array import array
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

_SHARED = set(globals())


# ================================================================ article fingerprints
# Each article entering the cache gets a fingerprint in data/fingerprints.db, a store apart from intel.db that
# the purge, the size cap, compaction and the clean sweep leave alone. Its key is the SHA-256 of its address,
# source and first-seen time; a re-read with changed text is a new version under the same key. It holds who
# and when (source, authors, times, address, the headline made plain), each sentence that carries a figure,
# a date, a quote or a name (made plain and hashed, its text kept), the figures with what they count, the
# dates, quotes and speakers, credits, names and themes, a MinHash likeness sketch in bands, and the picture's
# fingerprints. Never word counts or word frequencies, and filler sentences are left out. A headline-only
# article (GDELT, a feed) gets its key, who and when and headline; the rest is added when its text is read.
# Under the sentences, a layer of passages: winnowing (as plagiarism checkers do) keeps the smallest hash in each
# window of FP_WIN_W runs of FP_WIN_K content words, so any run of 13 content words two articles share (about one
# long sentence) gives them a shared hash, wherever it sits and whether or not it carries a figure or a name;
# each hash keeps the sentence it starts in, which says where in each article the borrowed passage is.
# Made from what Piquet already fetched, on a background queue, so a pull never waits and nothing downloads.
FP_TEXT_MIN = 300        # characters of text before an article counts as read rather than headline-only
FP_MIN_WORDS = 4         # content words a sentence needs to be kept
FP_PERM, FP_BANDS = 64, 16   # MinHash values and the bands they are cut into (4 rows a band: like at about 0.5)
FP_SHINGLE = 3           # content words a run
FP_QUEUE_MAX = 5000
FP_CATCHUP_EVERY = 3600  # seconds between sweeps for articles the queue missed
FP_WIN_K, FP_WIN_W = 6, 8    # winnowing: content words a run, runs a window
FP_FORMAT = 2            # the fingerprint's make; one made by an older make is made again (or matched) by the catch-up
FP_CANDIDATES = 300      # articles compared in full with a new one, the best evidenced first
M64 = (1 << 64) - 1
_RNG = random.Random(0x5EED_F1)
FP_COEF = [(_RNG.getrandbits(64) | 1, _RNG.getrandbits(64)) for _ in range(FP_PERM)]
FP_Q = queue.Queue(maxsize=FP_QUEUE_MAX)
FP_LOCK = threading.RLock()
_FP_SCHEMA = set()
_FP_RUN = {"thread": None, "catchup": 0.0}


def fp_db():
    c = db_connect(FP_PATH, timeout=60)
    if FP_PATH not in _FP_SCHEMA:
        with FP_LOCK:
            if FP_PATH not in _FP_SCHEMA:
                fp_schema(c)
                _FP_SCHEMA.add(FP_PATH)
    return c


def fp_schema(c):
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS fp_articles(
      id INTEGER PRIMARY KEY, key TEXT UNIQUE, art_id TEXT, url TEXT UNIQUE, source TEXT, domain TEXT, authors TEXT, title TEXT,
      title_norm TEXT, published REAL, modified REAL, first_seen REAL, est INT, themes TEXT, content_hash TEXT,
      versions INT DEFAULT 0, has_text INT DEFAULT 0, sentences INT DEFAULT 0, updated REAL, minhash BLOB, picture TEXT,
      fpv INT DEFAULT 1, winnow BLOB, matched INT DEFAULT 0);
    CREATE INDEX IF NOT EXISTS ix_fpa_art ON fp_articles(art_id);
    CREATE INDEX IF NOT EXISTS ix_fpa_pub ON fp_articles(published);
    CREATE INDEX IF NOT EXISTS ix_fpa_src ON fp_articles(source);
    CREATE INDEX IF NOT EXISTS ix_fpa_hash ON fp_articles(content_hash);
    CREATE INDEX IF NOT EXISTS ix_fpa_title ON fp_articles(title_norm);
    CREATE TABLE IF NOT EXISTS fp_versions(aid INT, n INT, at REAL, content_hash TEXT, title TEXT, sents BLOB,
      PRIMARY KEY(aid, n)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS fp_keys(aid INT, kind TEXT, h BLOB, text TEXT, PRIMARY KEY(aid, kind, h)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS ix_fpk_h ON fp_keys(kind, h);
    CREATE TABLE IF NOT EXISTS fp_bands(band INT, h INT, aid INT, PRIMARY KEY(band, h, aid)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS ix_fpb_aid ON fp_bands(aid);
    CREATE TABLE IF NOT EXISTS fp_win(h INT, aid INT, pos INT, PRIMARY KEY(h, aid)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS fp_matches(a INT, b INT, level INT, kind TEXT, likeness REAL, first INT, shared TEXT, found REAL,
      PRIMARY KEY(a, b)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS ix_fpm_b ON fp_matches(b);
    CREATE TABLE IF NOT EXISTS fp_meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    cols = {r[1] for r in c.execute("PRAGMA table_info(fp_articles)")}
    for col, typ in (("fpv", "INT DEFAULT 1"), ("winnow", "BLOB"), ("matched", "INT DEFAULT 0")):
        if col not in cols:
            c.execute(f"ALTER TABLE fp_articles ADD COLUMN {col} {typ}")


# Kinds of part a fingerprint holds, as stored in fp_keys.kind. Each part is stored by its hash (16 bytes) and text.
FP_KINDS = {"s": "sentence", "f": "figure", "d": "date", "q": "quote", "n": "name", "c": "credit", "a": "author",
            "t": "theme", "h": "headline", "p": "picture"}


def fp_key(url, source, first_seen):
    """An article's key: 256 bits from its address, source and first-seen time. Two articles never share one."""
    return hashlib.sha256(f"{url}\n{source}\n{float(first_seen):.6f}".encode()).hexdigest()


def fp_hash(s):
    """A part's hash: 128 bits of SHA-256, ample against collisions among a store's few million parts."""
    return hashlib.sha256(s.encode()).digest()[:16]


# ---- making text plain: case, punctuation and stop words out, numbers one way
NUM_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                         "fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUM_WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
                  "dozen": 12, "hundred": 100})
NUM_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12, "bn": 1e9, "mn": 1e6, "mln": 1e6, "bln": 1e9}
NUM_SCALE_SHORT = {"k": 1e3, "m": 1e6, "b": 1e9}   # only after a currency sign: "$5m", never "5 m" of rope
CUR_SIGN = {"$": "usd", "€": "eur", "£": "gbp", "¥": "jpy"}
CUR_WORD = {"dollar": "usd", "dollars": "usd", "usd": "usd", "euro": "eur", "euros": "eur", "eur": "eur", "pound": "gbp",
            "pounds": "gbp", "gbp": "gbp", "yen": "jpy", "yuan": "cny", "rupees": "inr", "roubles": "rub", "rubles": "rub"}
FP_TOK = re.compile(r"[$€£¥%]|\d[\d,]*(?:\.\d+)?|[a-z]+(?:['’][a-z]+)*")
FP_FOLD = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


def num_text(v):
    """A number one way: 1200, 4200000000, 4.5."""
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:.6f}".rstrip("0").rstrip(".")


def fp_tokens(text, stop=True):
    """The words of a text made plain, numbers written one way and marked: "1,200" and "1200" are both
    1200, "$4.2bn" and "4.2 billion dollars" both 4200000000 usd, "five" is 5, "per cent" and "%" pct.
    Stop words out unless stop is False. Each token is (word, is a number)."""
    raw = FP_TOK.findall((text or "").translate(FP_FOLD).lower())
    out, i, cur = [], 0, None
    while i < len(raw):
        w = raw[i]
        if w in CUR_SIGN:
            cur, i = CUR_SIGN[w], i + 1
            continue
        if w[0].isdigit() or w in NUM_WORDS:
            v = float(w.replace(",", "")) if w[0].isdigit() else float(NUM_WORDS[w])
            i += 1
            if i < len(raw) and raw[i] == "hundred" and v < 100:
                v, i = v * 100, i + 1
            if i < len(raw) and (raw[i] in NUM_SCALE or (cur and raw[i] in NUM_SCALE_SHORT)):
                v, i = v * (NUM_SCALE.get(raw[i]) or NUM_SCALE_SHORT[raw[i]]), i + 1
            if i < len(raw) and raw[i] in CUR_WORD:
                cur, i = CUR_WORD[raw[i]], i + 1
            out.append((num_text(v), True))
            if cur:
                out.append((cur, True))
            if i < len(raw) and raw[i] in ("%", "percent"):
                out.append(("pct", True))
                i += 1
            elif i + 1 < len(raw) and raw[i] == "per" and raw[i + 1] == "cent":
                out.append(("pct", True))
                i += 2
            cur = None
            continue
        cur = None
        i += 1
        w = w.replace("’", "'")
        if w.endswith("'s"):
            w = w[:-2]
        if w == "%" or len(w) < 2 or (stop and w in STOP):
            continue
        out.append((w, False))
    return out


def fp_plain(text, stop=True):
    """A text made plain as one string: what a sentence's hash is made from."""
    return " ".join(w for w, _ in fp_tokens(text, stop))


# ---- what in a sentence counts
FP_MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
FP_MONTHS.update({m[:3]: i for m, i in list(FP_MONTHS.items())})
FP_MONTHS["sept"] = 9
_MON = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)"
FP_DATE_RX = re.compile(r"\b" + _MON + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?|\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON
                        + r"\b(?:,?\s+(\d{4}))?|\b(\d{4})-(\d{2})-(\d{2})\b|\b" + _MON + r"\s+(\d{4})\b", re.I)
FP_WEEKDAY = re.compile(r"\b(?:on|last|this|since|until|by|late|early)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)
_WD = "monday tuesday wednesday thursday friday saturday sunday".split()
FP_QUOTE = re.compile(r'"([^"]{12,500})"')
FP_SAY = r"(?:said|says|told|added|wrote|warned|stated|explained|noted|insisted)"
_NAME = r"((?:[A-Z][\w.'-]+\s){0,3}[A-Z][\w.'-]+)"
FP_SPEAKER_AFTER = re.compile(r"^[\s,.]*" + FP_SAY + r"\s+" + _NAME + r"|^[\s,.]*" + _NAME + r"\s+" + FP_SAY)
FP_SPEAKER_BEFORE = re.compile(_NAME + r"\s+" + FP_SAY + r"[\s,:]*$")
FP_FILLER = re.compile(r"^(?:advertisement|share this|sign up|subscribe|read more|related|click here|follow us|copyright|all rights reserved)\b", re.I)


def fp_dates(sent, published):
    """The dates a sentence names, each as YYYY-MM-DD (or YYYY-MM for a month and year), the year and a
    weekday read from when the article was published."""
    pub = datetime.fromtimestamp(published or time.time(), UTC)
    out = []
    for m in FP_DATE_RX.finditer(sent):
        g = m.groups()
        try:
            if g[6]:
                d = datetime(int(g[6]), int(g[7]), int(g[8]))
                out.append(d.strftime("%Y-%m-%d"))
                continue
            if g[9]:
                out.append(f"{int(g[10]):04d}-{FP_MONTHS[g[9].lower()]:02d}")
                continue
            mon, day, yr = (g[0], g[1], g[2]) if g[0] else (g[4], g[3], g[5])
            mo = FP_MONTHS[mon.lower().rstrip(".")]
            y = int(yr) if yr else pub.year
            d = datetime(y, mo, int(day))
            if not yr and d > pub.replace(tzinfo=None) + timedelta(days=180):
                d = d.replace(year=y - 1)
            out.append(d.strftime("%Y-%m-%d"))
        except (ValueError, KeyError, TypeError):
            continue
    for m in FP_WEEKDAY.finditer(sent):
        back = (pub.weekday() - _WD.index(m.group(1).lower())) % 7
        out.append((pub - timedelta(days=back)).strftime("%Y-%m-%d"))
    return list(dict.fromkeys(out))


def fp_quotes(sent):
    """(quote, speaker) for each quote in a sentence of four words or more, the speaker when the sentence names one."""
    s = sent.translate(FP_FOLD)
    out = []
    for m in FP_QUOTE.finditer(s):
        q = m.group(1).strip(" ,.")
        if len(q.split()) < 4:
            continue
        a = FP_SPEAKER_AFTER.match(s[m.end():m.end() + 80])
        b = FP_SPEAKER_BEFORE.search(s[max(0, m.start() - 80):m.start()])
        who = (a.group(1) or a.group(2)) if a else b.group(1) if b else ""
        if who and who.split()[0] in ENT_STOP:
            who = " ".join(who.split()[1:])
        out.append((q, who.strip(" .,")))
    return out


def fp_names(sent):
    """The people, groups and places a sentence names; a lone capital word opening it is not a name."""
    out = []
    for e in entities(sent):
        if " " not in e and sent.lstrip(" \"'“‘").startswith(e) or e.lower().rstrip(".") in FP_MONTHS or e.lower() in _WD:
            continue
        out.append(e)
    return out


def fp_figures(sent, dates_rx=FP_DATE_RX):
    """Figures with what they count, made plain: "300 killed", "4200000000 usd aid", "12 pct inflation".
    Years and the days of dates are dates, not figures."""
    toks = fp_tokens(dates_rx.sub(" ", sent))
    out = []
    for i, (w, num) in enumerate(toks):
        if not num or w in CUR_WORD.values() or w == "pct":
            continue
        unit = []
        j = i + 1
        while j < len(toks) and toks[j][1] and (toks[j][0] in CUR_WORD.values() or toks[j][0] == "pct"):
            unit.append(toks[j][0])
            j += 1
        if not unit and "." not in w and (1900 <= int(w) <= 2100 or w in ("0", "1")):
            continue   # a year, or "one of the most important"
        what = toks[j][0] if j < len(toks) and not toks[j][1] else ""
        if not unit and not what:
            continue
        out.append(" ".join([w] + unit + ([what] if what else [])))
    return list(dict.fromkeys(out))


def fp_counts(sent, published, words=None):
    """What makes a sentence worth keeping: its figures, dates, quotes and names. None for filler.
    words: its content words when already counted."""
    if (words if words is not None else len(fp_tokens(sent))) < FP_MIN_WORDS:
        return None
    if FP_FILLER.search(sent) or BOILER.search(sent):
        return None
    parts = {"f": fp_figures(sent), "d": fp_dates(sent, published), "q": fp_quotes(sent), "n": fp_names(sent)}
    return parts if any(parts.values()) else None


# ---- likeness sketch
def fp_shingles(text):
    """Runs of FP_SHINGLE content words, hashed: what the MinHash is made from."""
    words = [w for w, _ in fp_tokens(text)]
    return {int.from_bytes(hashlib.blake2b(" ".join(words[i:i + FP_SHINGLE]).encode(), digest_size=8).digest(), "big")
            for i in range(max(0, len(words) - FP_SHINGLE + 1))}


def fp_minhash(shingles):
    """FP_PERM MinHash values, or None when the text is too short to sketch."""
    if len(shingles) < 8:
        return None
    hs = list(shingles)
    return [min((a * h + b) & M64 for h in hs) for a, b in FP_COEF]


def fp_band_keys(sig):
    """The sketch cut into FP_BANDS bands, each hashed to one signed 64-bit key: articles sharing a band are candidates."""
    rows = FP_PERM // FP_BANDS
    out = []
    for b in range(FP_BANDS):
        raw = array("Q", sig[b * rows:(b + 1) * rows]).tobytes()
        out.append((b, int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "big", signed=True)))
    return out


def fp_likeness(sig_a, sig_b):
    """How alike two sketches are, 0 to 1: the share of MinHash values they agree on."""
    if not sig_a or not sig_b:
        return 0.0
    return sum(1 for x, y in zip(sig_a, sig_b) if x == y) / len(sig_a)


def fp_sig_blob(sig):
    return array("Q", sig).tobytes() if sig else None


def fp_sig_load(blob):
    if not blob:
        return None
    a = array("Q")
    a.frombytes(blob)
    return list(a)


def fp_winnow(text):
    """The passage layer: [(hash, sentence index)] chosen by winnowing over the text's content words, one
    entry a hash. The same run of words gives the same hash in any article, wherever it sits."""
    toks = []
    for i, s in enumerate(sents(text)):
        toks += [(w, i) for w, _ in fp_tokens(s)]
    k, w = FP_WIN_K, FP_WIN_W
    if len(toks) < k:
        return []
    hs = [(int.from_bytes(hashlib.blake2b(" ".join(t[0] for t in toks[j:j + k]).encode(), digest_size=8).digest(), "big", signed=True),
           toks[j][1]) for j in range(len(toks) - k + 1)]
    out, last = {}, -1
    for j in range(max(1, len(hs) - w + 1)):
        win = hs[j:j + w]
        m = j + min(range(len(win)), key=lambda x: (win[x][0], -x))   # the rightmost smallest
        if m != last:
            out.setdefault(hs[m][0], hs[m][1])
            last = m
    return list(out.items())


def fp_win_blob(win):
    return array("q", [h for h, _ in win]).tobytes() + array("H", [min(p, 65535) for _, p in win]).tobytes() if win else None


def fp_win_load(blob):
    if not blob:
        return []
    n = len(blob) // 10
    hs, ps = array("q"), array("H")
    hs.frombytes(blob[:n * 8])
    ps.frombytes(blob[n * 8:])
    return list(zip(hs, ps))


# ---- the fingerprint
def fp_title_norm(title, source=""):
    """The headline made plain: a desk label and the site's name dropped, case and punctuation out."""
    t = TITLE_LABEL.sub("", strip_site(clean(title or "")))
    if source:
        t = re.sub(r"\s*[-|:–—]\s*" + re.escape(source) + r"\s*$", "", t, flags=re.I)
    return fp_plain(t, stop=False)


def fp_text(a):
    """An article's read text: its body, else its opening and summary when those run long."""
    body = clean(a.get("body") or "")
    if len(body) >= FP_TEXT_MIN:
        return body
    alt = clean(" ".join(x for x in (a.get("lede"), a.get("descr")) if x))
    return alt if len(alt) >= FP_TEXT_MIN else ""


def fp_themes(title, text):
    """The article's themes: Piquet's own categories its words reach, and the reader's interests it names."""
    head = text[:1500]
    cats = Counter({k: 2 * len(rx.findall(title or "")) + len(rx.findall(head)) for k, rx in CATS.items()})
    out = [k for k, n in cats.most_common(4) if n >= 2]
    try:
        out += [k for k, rx in interest_rxs().items() if rx.search(title or "") or len(rx.findall(head)) >= 2]
    except Exception:
        pass
    return list(dict.fromkeys(out))


def fp_picture(img):
    """The picture's fingerprints, from its address and, when Piquet already holds the file, the file itself."""
    if not img:
        return None
    out = {"url": img, "name": img_key(img)}
    base = os.path.join(PIC_DIR, hashlib.sha1(img.encode()).hexdigest()[:24])
    for ext in (".jpg", ".png"):
        if os.path.exists(base + ext):
            try:
                raw = open(base + ext, "rb").read()
                out["sha"] = hashlib.sha256(raw).hexdigest()[:32]
                ah = img_ahash(raw)
                if ah:
                    out["ahash"] = ah
            except OSError:
                pass
            break
    return out


def fingerprint(a):
    """An article's fingerprint, as stored: who and when, its kept sentences and their parts, its sketch."""
    src = a.get("source") or ""
    title = clean(a.get("title") or "")
    text = fp_text(a)
    pub = a.get("published") or a.get("fetched") or time.time()
    keys = {}   # (kind, hash) -> text

    def put(kind, text_, plain=None):
        p = plain if plain is not None else fp_plain(text_, stop=False)
        if p:
            keys[(kind, fp_hash(p))] = text_

    tn = fp_title_norm(title, src)
    if tn:
        keys[("h", fp_hash(tn))] = title
    authors = [x for x in (a.get("authors") or []) if isinstance(x, str)]
    for x in authors:
        put("a", x)
    sents_kept, plain_all = [], []
    for s in (sents(text) if text else []):
        plain = fp_plain(s)
        nw = len(plain.split())
        if nw >= FP_MIN_WORDS and not FP_FILLER.search(s) and not BOILER.search(s):
            plain_all.append(plain)   # the text's hash leaves out a site's sign-off, so a syndicated copy still matches
        parts = fp_counts(s, pub, nw)
        if not parts:
            continue
        h = fp_hash(plain)
        keys[("s", h)] = s[:600]
        sents_kept.append(h)
        for f in parts["f"]:
            keys[("f", fp_hash(f))] = f
        for d in parts["d"]:
            keys[("d", fp_hash(d))] = d
        for q, who in parts["q"]:
            put("q", q + (f" ({who})" if who else ""), fp_plain(q))
        for n in parts["n"]:
            put("n", n)
    if text:
        try:
            for c in citations(text, src, a.get("links") or ()):
                put("c", c["outlet"])
        except Exception:
            pass
    themes = fp_themes(title, text)
    for t in themes:
        keys[("t", fp_hash(t))] = t
    pic = fp_picture(a.get("image"))
    if pic:
        keys[("p", fp_hash(pic["name"] or pic["url"]))] = pic["url"]
    sig = fp_minhash(fp_shingles(text)) if text else None
    win = fp_winnow(text) if text else []
    return {"source": src, "domain": host_of(a.get("url") or ""), "authors": authors, "title": title, "title_norm": tn,
            "published": pub, "modified": a.get("updated"), "est": a.get("est") or 0, "themes": themes,
            "content_hash": fp_hash("\n".join(plain_all)).hex() if plain_all else None, "has_text": 1 if text else 0,
            "sents": sents_kept, "keys": keys, "minhash": sig, "winnow": win, "picture": pic}


def fp_write_keys(c, aid, fp, old_win=None):
    """An article's parts, sketch bands and passages, in place of those it had (old_win: its stored passages)."""
    c.executemany("DELETE FROM fp_win WHERE h=? AND aid=?", [(h, aid) for h, _ in fp_win_load(old_win)])
    c.executemany("INSERT OR IGNORE INTO fp_win VALUES(?,?,?)", [(h, aid, p) for h, p in fp["winnow"]])
    c.execute("DELETE FROM fp_keys WHERE aid=?", (aid,))
    c.executemany("INSERT OR REPLACE INTO fp_keys VALUES(?,?,?,?)", [(aid, k, h, t) for (k, h), t in fp["keys"].items()])
    c.execute("DELETE FROM fp_bands WHERE aid=?", (aid,))
    if fp["minhash"]:
        c.executemany("INSERT OR IGNORE INTO fp_bands VALUES(?,?,?)", [(b, h, aid) for b, h in fp_band_keys(fp["minhash"])])


def fp_add(arts, c=None, force=False):
    """Fingerprint articles into the store and match each against the rest: a new key for an article not
    seen before, its text filled in when a headline-only one is read, a new version when a read article's
    text has changed, and one made by an older make made again (force: every read one). Returns counts."""
    stats = {"new": 0, "filled": 0, "versions": 0, "remade": 0}
    own = c is None
    c = c or fp_db()
    try:
        with FP_LOCK, c:
            for a in arts:
                if not a.get("url"):
                    continue
                try:
                    url = canon(a["url"])
                except Exception:
                    url = a["url"]
                row = c.execute("SELECT id, has_text, content_hash, versions, authors, fpv, winnow FROM fp_articles WHERE url=?", (url,)).fetchone()
                fp = fingerprint(a)
                now = time.time()
                common = (fp["title"], fp["title_norm"], fp["published"], fp["modified"], json.dumps(fp["themes"]),
                          fp["content_hash"], fp["has_text"], len(fp["sents"]), now, fp_sig_blob(fp["minhash"]),
                          json.dumps(fp["picture"]) if fp["picture"] else None, fp_win_blob(fp["winnow"]), FP_FORMAT)
                if not row:
                    first = a.get("fetched") or now
                    key = fp_key(url, fp["source"], first)
                    aid = c.execute("INSERT INTO fp_articles(key, art_id, url, source, domain, authors, est, first_seen, versions, title, title_norm, "
                                    "published, modified, themes, content_hash, has_text, sentences, updated, minhash, picture, winnow, fpv) "
                                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                    (key, a.get("id"), url, fp["source"], fp["domain"], json.dumps(fp["authors"]), fp["est"], first,
                                     1 if fp["has_text"] else 0) + common).lastrowid
                    fp_write_keys(c, aid, fp)
                    if fp["has_text"]:
                        fp_version(c, aid, 1, fp)
                    fp_match(c, aid)
                    stats["new"] += 1
                    continue
                aid, had_text, old_hash, nver, old_auth, fpv, old_win = row
                stale = force or (fpv or 1) < FP_FORMAT
                if not fp["has_text"] or (fp["content_hash"] == old_hash and not stale):
                    if fp["authors"] and old_auth in (None, "[]"):
                        c.execute("UPDATE fp_articles SET authors=? WHERE id=?", (json.dumps(fp["authors"]), aid))
                    continue
                if not fp["authors"]:
                    fp["authors"] = json.loads(old_auth or "[]")
                    for x in fp["authors"]:
                        fp["keys"][("a", fp_hash(fp_plain(x, stop=False)))] = x
                same = had_text and fp["content_hash"] == old_hash
                nver = (nver or 0) + (0 if same else 1)
                c.execute("UPDATE fp_articles SET title=?, title_norm=?, published=?, modified=?, themes=?, content_hash=?, has_text=?, "
                          "sentences=?, updated=?, minhash=?, picture=?, winnow=?, fpv=?, versions=?, authors=? WHERE id=?",
                          common + (nver, json.dumps(fp["authors"]), aid))
                fp_write_keys(c, aid, fp, old_win)
                if not same:
                    fp_version(c, aid, nver, fp)
                fp_match(c, aid)
                stats["remade" if same else "filled" if not had_text else "versions"] += 1
    finally:
        if own:
            c.close()
    return stats


def fp_version(c, aid, n, fp):
    """A version of a read article: when, its text's hash, its headline and its kept sentences' hashes."""
    c.execute("INSERT OR REPLACE INTO fp_versions VALUES(?,?,?,?,?,?)",
              (aid, n, time.time(), fp["content_hash"], fp["title"], b"".join(fp["sents"])))


# ---- likeness between articles
# Levels between two articles, each match kept with its level, what they share and which came first:
# 0 the same article (the same text, or a sketch and passages alike past "same text"), republished or syndicated;
# 1 a near copy (sketch past "near copy"); 2 heavy reuse (sketch past "heavy reuse", or that many shared sentences),
# cited when the later one credits the earlier's outlet, copied when not; 3 cites or borrows (1 to 3 shared
# sentences, or a shared quote or figure with a credit to the other), cited or copied the same way; 4 the same
# story (within days of each other, a shared figure or date, shared names and a theme, in its own words).
# Candidates come from the sketch's bands and the shared parts, never by comparing each pair; a part that more
# than "common" articles share (a site's sign-off, a stock phrase) is no evidence. The thresholds are under
# Settings, Scoring. Matches stay when the articles age out of the cache, until Purge fingerprints.
FP_LEVEL_NAMES = {0: "republished", 1: "near copy", 2: "heavy reuse", 3: "cites or borrows", 4: "same story"}
FP_LEVEL_KEYS = {"same": "fingerprints.same_text", "near": "fingerprints.near_copy", "heavy": "fingerprints.heavy_reuse",
                 "heavy_sents": "fingerprints.heavy_sentences", "story_days": "fingerprints.story_days",
                 "story_names": "fingerprints.story_names", "common": "fingerprints.common"}


def fp_levels():
    """The thresholds between levels, as Settings, Scoring has them."""
    return {k: cfg_path_get(CFG, path, TUNE_DEFAULTS[path]) for k, path in FP_LEVEL_KEYS.items()}


def fp_site(domain):
    """A site's own name from its host: www.x.co.uk, m.x.co.uk and x.co.uk are all x.co.uk."""
    parts = (domain or "").lower().removeprefix("www.").split(".")
    n = 3 if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org", "gov", "ac", "edu") else 2
    return ".".join(parts[-n:])


def fp_when(published, first_seen, est):
    """When an article came out, for who was first: its published time, else (a guessed one) when first seen."""
    return published if published and (est or 0) < 2 else first_seen


def fp_shared(c, kind, hs, me, cap, window=None, holders=None):
    """{other article: {hash}} for the parts of one kind an article shares, leaving out parts more than cap
    articles hold. window: (from, to) published times the other must fall in. holders: filled with
    {hash: {articles}} for the parts kept."""
    hs, by = list(hs), defaultdict(set)
    for i in range(0, len(hs), 400):
        ch = hs[i:i + 400]
        if window:
            q = (f"SELECT k.h, k.aid FROM fp_keys k JOIN fp_articles a ON a.id = k.aid AND a.published BETWEEN ? AND ? "
                 f"WHERE k.kind=? AND k.h IN ({','.join('?' * len(ch))}) AND k.aid != ?")
            rows = c.execute(q, (*window, kind, *ch, me))
        else:
            rows = c.execute(f"SELECT h, aid FROM fp_keys WHERE kind=? AND h IN ({','.join('?' * len(ch))}) AND aid != ?", (kind, *ch, me))
        for h, o in rows:
            by[h].add(o)
    out = defaultdict(set)
    for h, os_ in by.items():
        if len(os_) <= cap:
            if holders is not None:
                holders[h] = os_
            for o in os_:
                out[o].add(h)
    return out


def fp_match(c, aid, mark=1):
    """Find the articles this one matches, at which level, and store each match in place of the old ones.
    mark: 1 when first matched, 2 once checked again (fp_recheck)."""
    lv = fp_levels()
    c.execute("DELETE FROM fp_matches WHERE a=? OR b=?", (aid, aid))
    c.execute("UPDATE fp_articles SET matched=? WHERE id=?", (mark, aid))
    me = c.execute("SELECT source, published, first_seen, est, content_hash, minhash, winnow, has_text, title_norm, domain FROM fp_articles WHERE id=?", (aid,)).fetchone()
    if not me or not me[7]:
        return []
    src, pub, first, est, chash, sig_b, win_b, _, tnorm, dom = me
    site = fp_site(dom)
    my_head = {w for w in (tnorm or "").split() if len(w) > 3 and w not in STOP}
    sig, win = fp_sig_load(sig_b), fp_win_load(win_b)
    when = fp_when(pub, first, est)
    mine = defaultdict(dict)
    for k, h, t in c.execute("SELECT kind, h, text FROM fp_keys WHERE aid=?", (aid,)):
        mine[k][h] = t
    cap, span = int(lv["common"]), float(lv["story_days"]) * 86400
    ev = defaultdict(lambda: {"same": False, "band": 0, "s": set(), "w": {}, "q": set(), "f": set()})
    if chash:
        for (o,) in c.execute("SELECT id FROM fp_articles WHERE content_hash=? AND id != ?", (chash, aid)):
            ev[o]["same"] = True
    for b, h in fp_band_keys(sig) if sig else ():
        for (o,) in c.execute("SELECT aid FROM fp_bands WHERE band=? AND h=? AND aid != ?", (b, h, aid)):
            ev[o]["band"] += 1
    holders = {}   # shared sentence or passage -> the other articles holding it
    for kind, window in (("s", None), ("q", None), ("f", (when - span, when + span))):
        for o, hs in fp_shared(c, kind, mine[kind], aid, cap, window, holders if kind == "s" else None).items():
            ev[o][kind] = hs
    mypos = dict(win)
    hs, by = list(mypos), defaultdict(list)
    for i in range(0, len(hs), 400):
        ch = hs[i:i + 400]
        for h, o, p in c.execute(f"SELECT h, aid, pos FROM fp_win WHERE h IN ({','.join('?' * len(ch))}) AND aid != ?", (*ch, aid)):
            by[h].append((o, p))
    for h, rows in by.items():
        if len(rows) <= cap:
            holders[h] = {o for o, _ in rows}
            for o, p in rows:
                ev[o]["w"][h] = p
    hold_ids = sorted(set().union(*holders.values())) if holders else []
    whens, srcs = {}, {}
    for i in range(0, len(hold_ids), 400):
        ch = hold_ids[i:i + 400]
        for o, p_, f_, e_, s_ in c.execute(f"SELECT id, published, first_seen, est, domain FROM fp_articles WHERE id IN ({','.join('?' * len(ch))})", ch):
            whens[o], srcs[o] = fp_when(p_, f_, e_), fp_site(s_)

    def template(h, other_src):
        """A part a site repeats across its own articles (a sidebar, a bio, a footer): three of one outlet's articles hold it."""
        hs_ = holders.get(h, ())
        return sum(1 for x in hs_ if srcs.get(x) == site) >= 2 or sum(1 for x in hs_ if srcs.get(x) == other_src) >= 3

    def from_earlier(o, hs, before):
        """Whether a third article, out before both, holds every part two articles share: then each took it
        from that one, not from the other."""
        return bool(hs) and all(any(x != o and whens.get(x, before) < before for x in holders.get(h, ())) for h in hs)
    rank = lambda o: (ev[o]["same"] * 1000 + ev[o]["band"] * 10 + len(ev[o]["s"]) * 5 + len(ev[o]["w"]) * 2
                      + len(ev[o]["q"]) * 3 + len(ev[o]["f"]))
    cands = sorted(ev, key=rank, reverse=True)[:FP_CANDIDATES]
    if not cands:
        return []
    ph = ",".join("?" * len(cands))
    rows = {r[0]: r for r in c.execute(f"SELECT id, source, published, first_seen, est, content_hash, minhash, length(winnow), has_text, title_norm, domain "
                                       f"FROM fp_articles WHERE id IN ({ph})", cands)}
    name_df = {}   # how many articles in all hold each of its names: one in hundreds (a president, a country) proves no link
    nh = list(mine["n"])
    for i in range(0, len(nh), 400):
        ch = nh[i:i + 400]
        name_df.update(c.execute(f"SELECT h, COUNT(*) FROM fp_keys WHERE kind='n' AND h IN ({','.join('?' * len(ch))}) GROUP BY h", ch).fetchall())
    theirs = defaultdict(lambda: defaultdict(dict))
    for o, k, h, t in c.execute(f"SELECT aid, kind, h, text FROM fp_keys WHERE aid IN ({ph}) AND kind IN ('n', 'd', 't', 'c')", cands):
        theirs[o][k][h] = t
    out, now = [], time.time()
    for o in cands:
        r = rows.get(o)
        if not r or not r[8]:
            continue
        e, th = ev[o], theirs[o]
        o_site = fp_site(r[10])
        same_src = r[1] == src or o_site == site
        e = dict(e, s={h for h in e["s"] if not template(h, o_site)}, w={h: p for h, p in e["w"].items() if not template(h, o_site)})
        like = fp_likeness(sig, fp_sig_load(r[6]))
        owin = (r[7] or 0) // 10
        wcont = len(e["w"]) / max(1, min(len(win), owin)) if win and owin else 0.0
        here, there = {mypos[h] for h in e["w"]}, set(e["w"].values())
        n_s = max(len(e["s"]), min(len(here), len(there)) if len(e["w"]) >= 2 else 0)
        o_when = fp_when(r[2], r[3], r[4])
        me_first = (when, first) <= (o_when, r[3])
        later_credits = set(map(str.casefold, (th["c"] if me_first else mine["c"]).values()))
        earlier_src = src if me_first else r[1]
        cited = bool(earlier_src) and earlier_src.casefold() in later_credits
        via = sorted(set(mine["c"].values()) & set(th["c"].values()))
        rare = [h for h in mine["n"] if h in th["n"] and name_df.get(h, 0) <= cap * 5]
        head = len(my_head & {w for w in (r[9] or "").split() if len(w) > 3 and w not in STOP})
        dates = [h for h in mine["d"] if h in th["d"]]
        themes = [h for h in mine["t"] if h in th["t"]]
        near_in_time = abs(when - o_when) <= span
        if e["same"] or (like >= lv["same"] and wcont >= lv["same"]):
            level = 0
        elif like >= lv["near"]:
            level = 1
        elif like >= lv["heavy"] or n_s >= lv["heavy_sents"]:
            level = 2
        elif n_s >= 1 or (cited and (e["q"] or (e["f"] and near_in_time and rare))):
            level = 3
        elif near_in_time and (e["f"] or dates) and len(rare) >= lv["story_names"] and (themes or not (mine["t"] and th["t"])) \
                and (head >= 2 or (e["f"] and len(rare) > lv["story_names"])):
            level = 4   # separate reporting of one event: its headline shares words, or a figure and more names
        else:
            continue
        if same_src and level >= 2:
            continue   # an outlet's own articles share its sidebars and its follow-ups: only its copies count
        if level in (2, 3) and not cited and from_earlier(o, set(e["s"]) | set(e["w"]), min(when, o_when)):
            continue
        kind = ("cited" if cited else "copied") if level in (2, 3) else ("cited" if cited or via else "") if level < 2 else ""
        # Kept small: counts and where, each from the lower-numbered article's side first. The shared
        # sentences, quotes, figures and names are read from both fingerprints when the match is shown.
        w_lo, w_hi = (sorted(here), sorted(there)) if aid < o else (sorted(there), sorted(here))
        shared = {"n": n_s, "x": len(e["s"]), "p": len(e["w"]), "w": [w_lo[:12], w_hi[:12]]}
        if cited:
            shared["c"] = earlier_src
        if via:
            shared["v"] = via[:3]
        a_, b_ = min(aid, o), max(aid, o)
        c.execute("INSERT OR REPLACE INTO fp_matches VALUES(?,?,?,?,?,?,?,?)",
                  (a_, b_, level, kind, round(like, 3), aid if me_first else o, json.dumps(shared, separators=(",", ":")), now))
        out.append((o, level, kind))
    return out


FP_RECHECK_AFTER = 6 * 3600   # a match of borrowed text is checked once more after this, when the day's stock wording is known


def fp_recheck(pause=0.0):
    """Match once more each article holding a match of borrowed text (levels 2 and 3) found over FP_RECHECK_AFTER
    ago: a sidebar or stock phrase seen in a few articles in the morning is seen in many by evening, and is
    then no evidence. Returns how many it checked."""
    c = fp_db()
    try:
        cut = time.time() - FP_RECHECK_AFTER
        ids = [r[0] for r in c.execute(
            "SELECT id FROM fp_articles WHERE matched = 1 AND id IN (SELECT a FROM fp_matches WHERE level IN (2, 3) AND found < ? "
            "UNION SELECT b FROM fp_matches WHERE level IN (2, 3) AND found < ?)", (cut, cut))]
        for i in range(0, len(ids), 100):
            with FP_LOCK, c:
                for aid in ids[i:i + 100]:
                    fp_match(c, aid, mark=2)
            if pause:
                time.sleep(pause)
    finally:
        c.close()
    return len(ids)


def fp_matches_of(aid, c=None):
    """The articles one matches, closest level first: each with its level, how, who came first and what they
    share (sentences, quotes, figures, dates, names and themes both fingerprints hold; where each has the
    borrowed passages; the credit given)."""
    own = c is None
    c = c or fp_db()
    try:
        rows = c.execute("SELECT m.a, m.b, m.level, m.kind, m.likeness, m.first, m.shared, f.id, f.key, f.url, f.source, f.title, f.published "
                         "FROM fp_matches m JOIN fp_articles f ON f.id = CASE WHEN m.a = ? THEN m.b ELSE m.a END "
                         "WHERE m.a = ? OR m.b = ? ORDER BY m.level, m.likeness DESC", (aid, aid, aid)).fetchall()
        mine = defaultdict(dict)
        for k, h, t in c.execute("SELECT kind, h, text FROM fp_keys WHERE aid=? AND kind IN ('s', 'q', 'f', 'd', 'n', 't')", (aid,)):
            mine[k][h] = t
        out = []
        for r in rows:
            sh = json.loads(r[6] or "{}")
            both = defaultdict(list)
            for k, h in c.execute("SELECT kind, h FROM fp_keys WHERE aid=? AND kind IN ('s', 'q', 'f', 'd', 'n', 't')", (r[7],)):
                if h in mine[k]:
                    both[k].append(mine[k][h])
            w = sh.get("w") or [[], []]
            here, there = (w[0], w[1]) if aid < r[7] else (w[1], w[0])
            out.append({"key": r[8], "url": r[9], "source": r[10], "title": r[11], "published": r[12], "level": r[2],
                        "label": FP_LEVEL_NAMES[r[2]], "kind": r[3] or "", "likeness": r[4], "first": "this" if r[5] == aid else "other",
                        "how": fp_how(r[2], r[3], sh.get("n", 0)),
                        "shared": {"sentences": sh.get("n", 0), "exact": sh.get("x", 0), "passages": sh.get("p", 0),
                                   "where": here, "where_other": there, "credit": sh.get("c"), "via": sh.get("v") or [],
                                   "sentence_text": both["s"][:10], "quotes": both["q"][:6], "figures": both["f"][:8],
                                   "dates": both["d"][:6], "names": both["n"][:12], "themes": both["t"]}})
        return out
    finally:
        if own:
            c.close()


def fp_get(key):
    """One article's fingerprint as stored: its row, its versions and its keys by kind."""
    c = fp_db()
    try:
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT * FROM fp_articles WHERE key=?", (key,)).fetchone()
        if not r:
            return None
        aid = r["id"]
        out = {k: r[k] for k in r.keys() if k not in ("minhash", "id")}
        out["authors"], out["themes"] = json.loads(r["authors"] or "[]"), json.loads(r["themes"] or "[]")
        out["picture"] = json.loads(r["picture"]) if r["picture"] else None
        out["versions"] = [dict(v) for v in c.execute("SELECT n, at, content_hash, title FROM fp_versions WHERE aid=? ORDER BY n", (aid,))]
        out["parts"] = {}
        for k, h, t in c.execute("SELECT kind, h, text FROM fp_keys WHERE aid=?", (aid,)):
            out["parts"].setdefault(FP_KINDS.get(k, k), []).append({"h": h.hex(), "text": t})
        out["passages"] = len(fp_win_load(r["winnow"]))
        out.pop("winnow", None)
        out["matches"] = fp_matches_of(aid, c)
        # The original: matched at levels 0 to 3, and first in every one of them.
        close = [m for m in out["matches"] if m["level"] <= 3]
        out["original"] = bool(close) and all(m["first"] == "this" for m in close)
        return out
    finally:
        c.close()


# ---- search, purge, and what traces read from the store
# The Fingerprints tab on Traces and profiles searches the store by headline words, author, source, address,
# a sentence pasted in, a figure, a date, a name or a theme, within a time frame and at the levels asked for.
FP_SEARCH_BY = ("any", "headline", "author", "source", "address", "sentence", "figure", "date", "name", "theme")
FP_SEARCH_MAX = 200


def fp_like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def fp_search(q="", by="any", frm=None, to=None, levels=None, limit=FP_SEARCH_MAX):
    """Fingerprinted articles matching a search, newest first: each with its outlet, authors, times and how many
    matches it has at each level. levels: only articles with a match at one of them."""
    q, by = clean(q or "")[:500], by if by in FP_SEARCH_BY else "any"
    where, args = [], []
    if q:
        like, plain = fp_like(q), fp_plain(q, stop=False)
        part = lambda kind, h=None: (f"a.id IN (SELECT aid FROM fp_keys WHERE kind='{kind}' AND " + ("h=?)" if h is not None else "text LIKE ? ESCAPE '\\')"),
                                     [h if h is not None else like])
        ors = []
        if by in ("any", "headline"):
            ors.append(("a.title LIKE ? ESCAPE '\\'", [like]))
        if by in ("any", "source"):
            ors.append(("(a.source LIKE ? ESCAPE '\\' OR a.domain LIKE ? ESCAPE '\\')", [like, like]))
        if by in ("any", "address"):
            ors.append(("a.url LIKE ? ESCAPE '\\'", [like]))
        if by in ("any", "author"):
            ors.append(part("a"))
        if by in ("any", "name"):
            ors.append(part("n"))
        if by in ("any", "theme"):
            ors.append(part("t"))
        if by in ("any", "sentence"):
            # A sentence pasted in matches its hash whole, made plain as stored; part of one matches its words.
            ors.append(part("s", fp_hash(fp_plain(q))))
            ors.append(part("s"))
            ors.append(part("q"))
        if by in ("any", "figure"):
            for f in fp_figures(q) or ([plain] if by == "figure" else []):
                ors.append(part("f", fp_hash(f)))
            if by == "figure":
                ors.append(part("f"))
        if by in ("any", "date"):
            for d in fp_dates(q, time.time()) or ([q] if re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", q) else []):
                ors.append(part("d", fp_hash(d)))
        if ors:
            where.append("(" + " OR ".join(x for x, _ in ors) + ")")
            args += [a for _, xs in ors for a in xs]
    if frm:
        where.append("a.published >= ?")
        args.append(float(frm))
    if to:
        where.append("a.published <= ?")
        args.append(float(to))
    lv = sorted({int(x) for x in (levels or []) if str(x).isdigit() and 0 <= int(x) <= 4})
    if lv:
        ph = ",".join("?" * len(lv))
        where.append(f"a.id IN (SELECT a FROM fp_matches WHERE level IN ({ph}) UNION SELECT b FROM fp_matches WHERE level IN ({ph}))")
        args += lv + lv
    sql = ("SELECT a.id, a.key, a.title, a.source, a.url, a.published, a.authors, a.has_text, a.versions FROM fp_articles a"
           + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY a.published DESC LIMIT ?")
    c = fp_db()
    try:
        rows = c.execute(sql, args + [max(1, min(int(limit), FP_SEARCH_MAX))]).fetchall()
        ids = [r[0] for r in rows]
        counts = defaultdict(lambda: [0] * 5)
        for i in range(0, len(ids), 400):
            ch = ids[i:i + 400]
            ph = ",".join("?" * len(ch))
            for x, lvl, n in c.execute(f"SELECT x, level, COUNT(*) FROM (SELECT a AS x, level FROM fp_matches WHERE a IN ({ph}) "
                                       f"UNION ALL SELECT b AS x, level FROM fp_matches WHERE b IN ({ph})) GROUP BY x, level", ch + ch):
                counts[x][lvl] = n
    finally:
        c.close()
    return [{"key": r[1], "title": r[2], "source": r[3], "url": r[4], "published": r[5], "authors": json.loads(r[6] or "[]"),
             "read": bool(r[7]), "versions": r[8] or 0, "levels": counts[r[0]]} for r in rows]


def fp_by_url(url):
    """The key of the article at an address, or None."""
    c = fp_db()
    try:
        try:
            u = canon(url)
        except Exception:
            u = url
        r = c.execute("SELECT key FROM fp_articles WHERE url=? OR url=?", (u, url)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def fp_purge(mode="all", before=None, source=None, ids=None):
    """Purge fingerprints: all of them, those first seen before a time, or one outlet's. Their matches go with
    them. Returns how many articles were removed and the bytes freed."""
    size0 = fp_bytes()
    c = fp_db()
    try:
        with FP_LOCK, c:
            if mode == "all":
                n = c.execute("SELECT COUNT(*) FROM fp_articles").fetchone()[0]
                for t in ("fp_articles", "fp_versions", "fp_keys", "fp_bands", "fp_win", "fp_matches"):
                    c.execute(f"DELETE FROM {t}")
            else:
                if mode == "before" and before:
                    ids = [r[0] for r in c.execute("SELECT id FROM fp_articles WHERE first_seen < ?", (float(before),))]
                elif mode == "ids" and ids is not None:
                    ids = [int(x) for x in ids]
                elif mode == "source" and source:
                    ids = [r[0] for r in c.execute("SELECT id FROM fp_articles WHERE source = ?", (source,))]
                else:
                    raise ValueError("Purge all, those before a date, or one source.")
                n = len(ids)
                for i in range(0, len(ids), 400):
                    ch = ids[i:i + 400]
                    ph = ",".join("?" * len(ch))
                    for t, col in (("fp_versions", "aid"), ("fp_keys", "aid"), ("fp_bands", "aid"), ("fp_win", "aid"), ("fp_matches", "a"), ("fp_matches", "b")):
                        c.execute(f"DELETE FROM {t} WHERE {col} IN ({ph})", ch)
                    c.execute(f"DELETE FROM fp_articles WHERE id IN ({ph})", ch)
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("VACUUM")
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        c.close()
    record("purge", "fingerprints", "ok", f"Purged {n} fingerprints ({'all' if mode == 'all' else 'before ' + stamp(float(before)) if mode == 'before' else 'the oldest, over their limit' if mode == 'ids' else source}).")
    return {"removed": n, "freed": max(0, size0 - fp_bytes()), "stats": fp_stats()}


def fp_sources():
    """The outlets in the store, with how many articles each, most first: for Purge fingerprints, one source."""
    c = fp_db()
    try:
        return [{"source": s_, "n": n} for s_, n in c.execute("SELECT source, COUNT(*) FROM fp_articles GROUP BY source ORDER BY 2 DESC LIMIT 400")]
    finally:
        c.close()


def fp_trace_links(urls):
    """For a story trace: the matches the store holds between its reports, at levels 0 to 3, as
    [(later url, earlier url, level, kind, shared sentences)]."""
    if not urls:
        return []
    c = fp_db()
    try:
        ids = {}
        for i in range(0, len(urls), 400):
            ch = urls[i:i + 400]
            for aid, u in c.execute(f"SELECT id, url FROM fp_articles WHERE url IN ({','.join('?' * len(ch))})", ch):
                ids[aid] = u
        if len(ids) < 2:
            return []
        ph = ",".join("?" * len(ids))
        out = []
        for a, b, lvl, kind, first, sh in c.execute(f"SELECT a, b, level, kind, first, shared FROM fp_matches WHERE level <= 3 AND a IN ({ph}) AND b IN ({ph})",
                                                    list(ids) + list(ids)):
            later = b if first == a else a
            out.append((ids[later], ids[first], lvl, kind or "", json.loads(sh or "{}").get("n", 0)))
        return out
    finally:
        c.close()


def fp_how(level, kind, n=0):
    """A match said plainly: republished, a near copy, reuses 5 sentences (copied), cites, the same story."""
    if level == 0:
        return "republished"
    if level == 1:
        return "near copy"
    if level == 2:
        return f"reuses {n} sentences" + (" (credited)" if kind == "cited" else " (uncredited)") if n else ("heavy reuse, credited" if kind == "cited" else "heavy reuse, uncredited")
    if level == 3:
        return "cites" if kind == "cited" else f"borrows {n} sentence{'s' if n != 1 else ''} uncredited" if n else "borrows, uncredited"
    return "same story"


# ---- the article focus: an event's page reads its reports' matches from the store
FP_EVENT_RELATED = 8
_FP_EVMAP = {"src": (), "map": {}}


def fp_event_map(events):
    """{article id: event id} for the events on hand, made again only when the picture is swapped."""
    events = [e for e in events if e]
    if len(events) != len(_FP_EVMAP["src"]) or any(a is not b for a, b in zip(events, _FP_EVMAP["src"])):
        m = {}
        for idx in events:
            for eid, ev in idx.items():
                for x in ev.get("members") or []:
                    m.setdefault(x.get("id"), eid)
        _FP_EVMAP.update(src=tuple(events), map=m)
    return _FP_EVMAP["map"]


def fp_role(level, kind, other):
    """What a later report is to an earlier one, in a few words."""
    if level == 0:
        return f"republished from {other}"
    if level == 1:
        return f"a near copy of {other}"
    return f"cites {other}" if kind == "cited" else f"copied from {other}"


def fp_event_view(ev, events=()):
    """For an event's page. roles: {report id: {key, role}}, each report's fingerprint key and what it is to
    the others the store holds (the original, republished from X, a near copy of X, copied from X, cites X, or
    its own report). related: the other events whose reports match this one's, closest level first, each with how,
    who came first and the two outlets. events: the {event id: event} lookups to find the others in."""
    ids = [m["id"] for m in ev.get("members") or [] if m.get("id")]
    if not ids:
        return {"roles": {}, "related": []}
    c = fp_db()
    try:
        mine = {}
        for i in range(0, len(ids), 400):
            ch = ids[i:i + 400]
            for aid, art, key, src, has in c.execute(f"SELECT id, art_id, key, source, has_text FROM fp_articles WHERE art_id IN ({','.join('?' * len(ch))})", ch):
                mine[aid] = (art, key, src, has)
        if not mine:
            return {"roles": {}, "related": []}
        rows = []
        aids = list(mine)
        for i in range(0, len(aids), 400):
            ch = aids[i:i + 400]
            p = ",".join("?" * len(ch))
            rows += c.execute(f"SELECT a, b, level, kind, likeness, first, shared FROM fp_matches WHERE a IN ({p}) OR b IN ({p})", ch + ch).fetchall()
        rows = list({(r[0], r[1]): r for r in rows}.values())
        others = {x for r in rows for x in r[:2]} - set(mine)
        info = {}
        ol = list(others)
        for i in range(0, len(ol), 400):
            ch = ol[i:i + 400]
            for aid, art, src, title in c.execute(f"SELECT id, art_id, source, title FROM fp_articles WHERE id IN ({','.join('?' * len(ch))})", ch):
                info[aid] = (art, src, title)
        info.update({aid: (v[0], v[2], "") for aid, v in mine.items()})
    finally:
        c.close()
    # Each report's role: the closest match it came after, else the original when it came first in all of them.
    near = defaultdict(list)
    for a, b, lvl, kind, like, first, sh in rows:
        if lvl > 3:
            continue
        for me, other in ((a, b), (b, a)):
            if me in mine and other in info:
                near[me].append((lvl, -(like or 0), first == me, kind or "", info[other][1]))
    roles = {}
    for aid, (art, key, src, has) in mine.items():
        ms = sorted(near.get(aid, []))
        later = [m for m in ms if not m[2]]
        role = (fp_role(later[0][0], later[0][3], later[0][4]) if later else "the original" if ms
                else "its own report" if has else "")
        roles[art] = {"key": key, "role": role}
    # Related events: each other event once, at its closest match.
    emap, own_id = fp_event_map(events), ev.get("id")
    best = {}
    for a, b, lvl, kind, like, first, sh in rows:
        for me, other in ((a, b), (b, a)):
            if me not in mine or other in mine or other not in info:
                continue
            eid = emap.get(info[other][0])
            if not eid or eid == own_id:
                continue
            k = (lvl, -(like or 0))
            if eid not in best or k < best[eid][0]:
                best[eid] = (k, {"id": eid, "level": lvl, "label": FP_LEVEL_NAMES[lvl],
                                 "how": fp_how(lvl, kind, json.loads(sh or "{}").get("n", 0)),
                                 "first": "this" if first == me else "other", "mine": mine[me][2], "theirs": info[other][1]})
    lookup = {}
    for idx in events:
        lookup.update(idx or {})
    related = []
    for k, x in sorted(best.values(), key=lambda t: t[0]):
        e = lookup.get(x["id"])
        if e:
            related.append(dict(x, headline=e.get("headline", "")))
        if len(related) >= FP_EVENT_RELATED:
            break
    return {"roles": roles, "related": related}


def fp_stats():
    """The store's size and counts."""
    c = fp_db()
    try:
        n, read = c.execute("SELECT COUNT(*), COALESCE(SUM(has_text), 0) FROM fp_articles").fetchone()
    finally:
        c.close()
    return {"articles": n, "read": read, "bytes": fp_bytes(), "catchup": fp_meta_get("catchup")}


def fp_meta_get(k, default=None):
    c = fp_db()
    try:
        r = c.execute("SELECT v FROM fp_meta WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default
    finally:
        c.close()


def fp_meta_set(k, v):
    c = fp_db()
    try:
        with c:
            c.execute("INSERT OR REPLACE INTO fp_meta VALUES(?,?)", (k, json.dumps(v)))
    finally:
        c.close()


# ---- the background queue and the catch-up
FP_FIELDS = ("id", "url", "source", "title", "descr", "lede", "body", "published", "fetched", "est", "updated", "authors", "links", "image")


def fp_enqueue(arts):
    """Hand saved articles to the fingerprint worker. A full queue drops them; the catch-up finds them later."""
    for a in arts:
        try:
            FP_Q.put_nowait({k: a.get(k) for k in FP_FIELDS})
        except queue.Full:
            break


def fp_catchup(limit=None, pause=0.0):
    """Fingerprint each cached article the store lacks, and fill in those it holds headline-only whose text
    has been read since. Returns how many it fingerprinted."""
    have = {}
    c = fp_db()
    try:
        for art, has in c.execute("SELECT art_id, has_text FROM fp_articles"):
            have[art] = has
    finally:
        c.close()
    need = [i for i, n in db().execute("SELECT id, length(body) FROM articles")
            if i not in have or (not have[i] and (n or 0) >= FP_TEXT_MIN)]
    if limit:
        need = need[:limit]
    done = 0
    cols = "id, url, source, title, descr, lede, body, published, fetched, est, image"
    for i in range(0, len(need), 200):
        chunk = need[i:i + 200]
        rows = db().execute(f"SELECT {cols} FROM articles WHERE id IN ({','.join('?' * len(chunk))})", chunk).fetchall()
        arts = [dict(zip(cols.split(", "), r)) for r in rows]
        for a in arts:
            b = BYLINE.match(a.get("body") or "")
            if b:
                a["authors"] = page_authors({}, {}, a["body"])
        st = fp_add(arts)
        done += st["new"] + st["filled"] + st["versions"] + st["remade"]
        if pause:
            time.sleep(pause)
    # Fingerprints of an older make: made again from the cache while it holds their text, else matched on what
    # the store keeps of them.
    c = fp_db()
    try:
        stale = c.execute("SELECT id, art_id FROM fp_articles WHERE COALESCE(fpv, 1) < ? AND has_text = 1", (FP_FORMAT,)).fetchall()
    finally:
        c.close()
    for i in range(0, len(stale), 200):
        chunk = dict(stale[i:i + 200])
        ids = list(chunk.values())
        rows = db().execute(f"SELECT {cols} FROM articles WHERE id IN ({','.join('?' * len(ids))}) AND length(body) >= ?", (*ids, FP_TEXT_MIN)).fetchall()
        arts = [dict(zip(cols.split(", "), r)) for r in rows]
        done += fp_add(arts)["remade"] if arts else 0
        held = {a["id"] for a in arts}
        c = fp_db()
        try:
            with FP_LOCK, c:
                for aid, art in chunk.items():
                    if art not in held:
                        fp_match(c, aid)
                        c.execute("UPDATE fp_articles SET fpv=? WHERE id=?", (FP_FORMAT, aid))
                        done += 1
        finally:
            c.close()
        if pause:
            time.sleep(pause)
    fp_recheck(pause)
    fp_meta_set("catchup", {"at": time.time(), "done": done})
    return done


def fp_worker():
    """Fingerprint what the pulls save, a batch at a time, and sweep the cache for anything missed: once
    a minute after starting (every article already cached), then each hour."""
    _FP_RUN["catchup"] = time.time() - FP_CATCHUP_EVERY + 60
    while True:
        db_close_thread()
        batch = []
        try:
            batch.append(FP_Q.get(timeout=30))
            while len(batch) < 200:
                batch.append(FP_Q.get_nowait())
        except queue.Empty:
            pass
        try:
            if batch:
                fp_add(batch)
            if time.time() - _FP_RUN["catchup"] >= FP_CATCHUP_EVERY:
                _FP_RUN["catchup"] = time.time()
                n = fp_catchup(pause=0.05)
                if n:
                    log(f"fingerprints: {n} cached articles fingerprinted")
        except Exception as e:
            log(f"fingerprints: {e}")
            time.sleep(5)


def fp_start():
    """Start fingerprinting: each article saved from now on, and the cache as it stands."""
    if _FP_RUN["thread"] and _FP_RUN["thread"].is_alive():
        return
    core.FP["hook"] = fp_enqueue
    _FP_RUN["thread"] = threading.Thread(target=fp_worker, daemon=True, name="fingerprints")
    _FP_RUN["thread"].start()



# ================================================================ same story 
# Social, Shows, Radio and The Wire show one story once, with every post, point or report that tells it kept beneath:
# nothing is dropped, only gathered. Two items tell the same story when they link the same page, their headlines read
# the same made plain, or their headlines share most of their words (SAME_JACCARD of them, SAME_MIN_WORDS at least),
# within SAME_WINDOW of each other.
SAME_MIN_WORDS, SAME_JACCARD, SAME_WINDOW = 3, 0.5, 3 * 86400


def same_story(items, title=lambda x: x.get("title") or "", link=lambda x: x.get("url") or "", when=lambda x: x.get("ts") or 0,
               window=SAME_WINDOW):
    """One group number per item, the index of the first item in its group (items[i] alone: i). Order is kept."""
    n_ = len(items)
    up = list(range(n_))

    def find(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    def join(a, b):
        a, b = find(a), find(b)
        if a != b:
            up[max(a, b)] = min(a, b)

    words, ts, by_link, by_head, index = [], [], {}, {}, defaultdict(list)
    for i, it in enumerate(items):
        t = title(it) or ""
        ws = {w for w, num in fp_tokens(t) if not num or len(w) > 1}
        words.append(ws)
        ts.append(when(it) or 0)
        u = re.sub(r"^https?://(www\.)?|[#?].*$|/$", "", (link(it) or "").strip().lower())
        if u:
            by_link.setdefault(u, []).append(i)
        h = fp_title_norm(t)
        if len(h.split()) >= SAME_MIN_WORDS:
            by_head.setdefault(h, []).append(i)
        for w in ws:
            index[w].append(i)
    near = lambda a, b: not window or not ts[a] or not ts[b] or abs(ts[a] - ts[b]) <= window
    for group in list(by_link.values()) + list(by_head.values()):
        for j in group[1:]:
            if near(group[0], j):
                join(group[0], j)
    # A word in a fifth of the items (fifty at least) tells no stories apart, and would make this slow on a Pi.
    common = {w for w, at in index.items() if len(at) > max(50, n_ // 5)}
    for i in range(n_):
        if len(words[i]) < SAME_MIN_WORDS:
            continue
        shared = Counter(j for w in words[i] - common for j in index[w] if j > i)
        for j, k in shared.items():
            if k >= SAME_MIN_WORDS and k / len(words[i] | words[j]) >= SAME_JACCARD and near(i, j):
                join(i, j)
    return [find(i) for i in range(n_)]


def story_mark(items, **kw):
    """The items with "story" (the group's first item's position) and "story_n" (how many tell it) on each."""
    g = same_story(items, **kw)
    size = Counter(g)
    return [dict(it, story=g[i], story_n=size[g[i]]) for i, it in enumerate(items)]


def events_by_url():
    """Each report's address in the current picture, to the event it joined: id, headline, level and counted outlets."""
    out = {}
    for r in PICTURE.get("clusters") or []:
        e = {"id": r["id"], "headline": r["headline"], "level": r["level"], "n": r.get("n_indep", r["n_sources"]), "n_reports": r["n_reports"]}
        for m in r.get("members") or []:
            if m.get("url"):
                out[m["url"]] = e
    return out


# What this file adds, for `from piquet.fingerprints import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
