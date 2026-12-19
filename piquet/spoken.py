"""What is said aloud: The Wire from S2 Underground, the podcasts and YouTube channels the reader follows turned
into articles by transcript, and radio stations around the reader's AO.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import glob, hashlib, html, json, math, os, re, select, shutil, subprocess, threading, time, queue
from piquet.core import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ The Wire (S2 Underground)

def wire_names(d):
    return f"The Wire - {d:%B} {d.day}, {d.year}", f"{d:%B %Y}"


def wire_urls(title, folder):
    w = CFG["wire"]
    pub = w["publish_base"] + quote_plus(folder) + "/" + quote_plus(title)
    acc = w["access_base"] + quote(folder) + "/" + quote(title)
    # The publish URL serves an HTML app shell. The access URL serves the raw markdown.
    return pub, [acc + ".md", pub + ".md"]


def parse_wire(text, url):
    hdr = re.search(r"//The Wire//\s*(\d{4})Z\s+([A-Za-z]+ \d{1,2}, \d{4})\s*//", text)
    if not hdr:
        return None
    try:
        ts = datetime.strptime(f"{hdr.group(2)} {hdr.group(1)}", "%B %d, %Y %H%M") \
            .replace(tzinfo=UTC).timestamp()
    except ValueError:
        return None
    prec = re.search(r"^\s*//\s*(ROUTINE|PRIORITY|IMMEDIATE|FLASH)\s*//", text, re.M)
    bluf = re.search(r"//BLUF:\s*(.+?)//", text, re.S)
    b0 = text.find("BEGIN TEARLINE")
    b1 = text.find("END TEARLINE")
    body = text[b0 + 14:b1] if b0 >= 0 and b1 > b0 else text.split("//END REPORT//")[0]
    items, section = [], ""
    for para in re.split(r"\n\s*\n", body):
        p = para.strip()
        if not p or not p.strip("-"):
            continue
        sm = re.fullmatch(r"-+\s*([^\n]+?)\s*-+", p)
        if sm:
            section = sm.group(1).strip("- ")
            continue
        ma = re.match(r"Analyst Comments?:\s*(.+)", p, re.S)
        if ma:
            if items:
                items[-1]["analyst"] = (items[-1].get("analyst", "") + " " + clean(ma.group(1))).strip()
            continue
        mi = re.match(r"([A-Z][\w.,'’()/& ]{1,48}?)(?::|\s[-–])\s+(.+)", p, re.S)
        if mi and len(mi.group(1).split()) <= 5:
            label, txt = mi.group(1).strip(), mi.group(2)
        else:
            label, txt = (items[-1]["label"] if items else section or "General"), p
        items.append({"section": section, "label": label, "text": clean(txt), "analyst": ""})
    tail = text[b1:] if b1 > 0 else ""
    mc = re.search(r"Analyst Comments?:\s*(.+?)(?:\n\s*Analyst:|//END REPORT//)", tail, re.S)
    analyst = clean(mc.group(1)) if mc else ""
    bib = [{"label": clean(m.group(1)), "url": m.group(2)} for m in
           re.finditer(r"^\s*([^\n:]{2,60}?)\s*\d*\s*:\s*(https?://\S+)\s*$", tail, re.M)
           if clean(m.group(1)).lower() not in ("research", "nomadnet", "analyst")
           and "obsidian.md" not in m.group(2)]
    links = re.findall(r"\[\[(The Wire - [^\]]+)\]\]", text)
    return {"url": url, "ts": ts, "precedence": prec.group(1) if prec else "ROUTINE",
            "bluf": clean(bluf.group(1)) if bluf else "", "items": items,
            "analyst": analyst, "bib": bib, "links": links}


def store_wire(rep, kind):
    """Keep one Wire report. Its text can come from Telegram (first, with the video) and later from
    Obsidian (with the research links): Obsidian's replaces Telegram's, and Telegram's is skipped once
    Obsidian's is in. Returns its articles, or None when skipped."""
    date = datetime.fromtimestamp(rep["ts"], UTC).strftime("%Y-%m-%d")
    same = db().execute("SELECT id, url, kind FROM wire WHERE ts BETWEEN ? AND ? AND url != ?",
                        (rep["ts"] - 120, rep["ts"] + 120, rep["url"])).fetchall()
    if kind == "telegram" and any(k == "obsidian" for _, _, k in same):
        return None
    arts = []
    for i, it in enumerate(rep["items"], 1):
        first = SENT.split(it["text"])[0]
        base = it["label"].lower()
        bibs = [b for b in rep["bib"] if base and (b["label"].lower() in base
                or base.split()[0] in b["label"].lower())]
        u = f"{rep['url']}#item-{i}"
        arts.append({
            "id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u, "source": WIRE,
            "title": f"{it['label']}: {first}"[:220], "descr": it["section"],
            "lede": it["text"][:600], "body": it["text"], "section": it["section"],
            "published": rep["ts"], "fetched": time.time(), "est": 0, "tier": 1,
            "extra": {"kind": kind, "date": date, "precedence": rep["precedence"],
                      "analyst": it["analyst"], "report": rep["url"], "bib": bibs}})
    c = db()
    with c:
        if kind in ("obsidian", "telegram"):
            gone = {u for _, u, k in same if k == "telegram"} if kind == "obsidian" else set()
            for aid, ex in c.execute("SELECT id, extra FROM articles WHERE source=?", (WIRE,)).fetchall():
                e = json.loads(ex or "{}")
                if (e.get("kind") == "youtube" and e.get("date") == date) or e.get("report") in gone:
                    c.execute("DELETE FROM articles WHERE id=?", (aid,))
            c.executemany("DELETE FROM wire WHERE url=?", [(u,) for u in gone])
        save_articles(c, arts, replace=True)
        rid = hashlib.sha1(rep["url"].encode()).hexdigest()[:16]
        slim = {k: rep[k] for k in ("url", "ts", "precedence", "bluf", "analyst", "bib")}
        slim["items"] = [{k: it[k] for k in ("section", "label", "text", "analyst")} for it in rep["items"]]
        c.execute("INSERT OR REPLACE INTO wire VALUES(?,?,?,?,?)",
                  (rid, rep["url"], rep["ts"], kind, json.dumps(slim)))
        doms = Counter(host_of(b["url"]) for b in rep["bib"])
        record_outbound(c, "The Wire", doms, bonus=3)
    return arts


def fetch_bib(urls):
    """Pull the articles S2 cited so they join the picture."""
    c = db()
    seen = {r[0] for r in c.execute("SELECT url FROM articles")}
    todo = [u for u in dict.fromkeys(canon(u) for u in urls)
            if u not in seen and not blocked(host_of(u))][:CFG["wire"].get("bib_fetch_max", 25)]

    def one(u):
        h = host_of(u)
        s = REG.for_host(h) or {"name": base_domain(h), "domains": [h], "tier": 2}
        try:
            final, text = fetch(u)
            a = extract(u, text, s)
            if a:
                a.pop("links", None)
                a["url"], a["id"] = u, hashlib.sha1(u.encode()).hexdigest()[:16]
                a["extra"] = {"via": "wire-bibliography"}
            return a
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        arts = [a for a in ex.map(one, todo) if a]
    with c:
        save_articles(c, arts)
    return len(arts)


def wire_obsidian():
    done = dict.fromkeys(kv_get("wire_done", []) or [])  # in the order seen, so the oldest are trimmed first
    now = datetime.now(UTC)
    queue = []
    for back in range(CFG["wire"].get("lookback_days", 3) + 1):
        queue.append(wire_names(now - timedelta(days=back)))
    got, bib, tries = 0, [], 0
    # The last two days' notes are read again each time: S2 can fill a note in or correct it after it first went up.
    recheck = {queue[0][0], queue[1][0]} if len(queue) > 1 else set()
    seen_hash = kv_get("wire_hash", {}) or {}
    while queue and tries < CFG["wire"].get("max_fetch", 14):
        title, folder = queue.pop(0)
        if title in done and title not in recheck:
            continue
        tries += 1
        page, cands = wire_urls(title, folder)
        text = None
        for u in cands:
            try:
                _, t = fetch(u)
                if "//The Wire//" in t:
                    text = t
                    break
            except Exception:
                continue
        if not text:
            continue
        h = hashlib.sha1(text.encode()).hexdigest()[:16]
        if title in done and seen_hash.get(title) == h:
            continue
        rep = parse_wire(text, page)
        if not rep:
            continue
        store_wire(rep, "obsidian")
        seen_hash[title] = h
        bib += [b["url"] for b in rep["bib"]]
        done[title] = None
        got += 1
        cutoff = now - timedelta(days=CFG["wire"].get("lookback_days", 3))
        for lt in rep["links"]:
            md = re.search(r"The Wire - ([A-Za-z]+ \d{1,2}, \d{4})", lt)
            if not md or lt in done:
                continue
            try:
                d = datetime.strptime(md.group(1), "%B %d, %Y").replace(tzinfo=UTC)
            except ValueError:
                continue
            if d >= cutoff - timedelta(days=1):
                queue.append((lt, f"{d:%B %Y}"))
    kv_set("wire_done", list(done)[-400:])
    kv_set("wire_hash", {k: v for k, v in seen_hash.items() if k in recheck})
    return got, bib


def wire_telegram():
    """The Wire's text from S2's public Telegram channel, read through its public web page (t.me/s/...).
    S2 posts it there with the video, hours before the Obsidian notes: a header post (//The Wire//2300Z
    October 26, 2026//) and the posts after it, which together are the report."""
    ch = CFG["wire"].get("telegram", "S2undergroundWire")
    if not ch:
        return 0, []
    _, page = fetch(f"https://t.me/s/{ch}")
    posts = []
    for blk in re.split(r'(?=<div class="tgme_widget_message_wrap)', page)[1:]:
        post = re.search(r'data-post="[^"/]+/(\d+)"', blk)
        when = re.search(r'<time[^>]+datetime="([^"]+)"', blk)
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        if post and when and body:
            # Line breaks kept: the report's items are its paragraphs.
            text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>", "\n", body.group(1))))
            posts.append((int(post.group(1)), parse_dt(when.group(1)) or 0, f"https://t.me/{ch}/{post.group(1)}", text))
    posts.sort()
    done = dict.fromkeys(kv_get("tg_wire_done", []) or [])
    got, bib = 0, []
    for i, (_, ts, url, text) in enumerate(posts):
        if "//The Wire//" not in text or url in done:
            continue
        parts = [text]
        for _, ts2, _, t2 in posts[i + 1:]:
            if "//The Wire//" in t2 or ts2 - ts > 1800:
                break
            parts.append(t2)
        full = "\n\n".join(parts)
        if "//END REPORT//" not in full and time.time() - ts < 1800:
            continue  # still being posted: the next run reads it whole
        rep = parse_wire(full, url)
        done[url] = None
        if rep and rep["items"] and store_wire(rep, "telegram") is not None:
            got += 1
            bib += [b["url"] for b in rep["bib"]]
    kv_set("tg_wire_done", list(done)[-200:])
    return got, bib


def wire_youtube():
    ch = CFG["wire"].get("youtube_channel")
    if not ch:
        return 0, []
    done = dict.fromkeys(kv_get("yt_done", []) or [])  # in the order seen, so the oldest are trimmed first
    # Videos read before Intel Updates were kept are looked at once more, a few at a time.
    seen = set(kv_get("yt_seen2", []) or [])
    _, page = fetch(ch.rstrip("/") + "/videos")
    ids = list(dict.fromkeys(re.findall(r'"videoId":"([\w-]{11})"', page)))[:8]
    got, bib = 0, []
    for vid in [v for v in ids if v not in done or v not in seen][:4]:
        url = f"https://www.youtube.com/watch?v={vid}"
        try:
            _, w = fetch(url)
        except Exception:
            continue
        old = vid in done
        done[vid] = None
        seen.add(vid)
        pg = parse(w)
        title = clean(pg.meta.get("og:title") or pg.meta.get("title") or pg.title)
        m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', w)
        try:
            desc = json.loads('"' + m.group(1) + '"') if m else ""
        except ValueError:
            desc = ""
        desc = desc or pg.meta.get("og:description", "")
        pm = re.search(r'"publishDate":"([^"]+)"', w)
        pub = parse_dt(pg.meta.get("datepublished") or (pm.group(1) if pm else None)) or time.time()
        if re.match(r"\s*intel update\b", title, re.I):
            store_intel_update(vid, url, title, desc, pub)
            continue
        if "wire" not in title.lower() or old:
            continue
        rep = parse_wire(desc, url) if "//The Wire//" in desc else None
        if rep and rep["items"]:
            store_wire(rep, "youtube")
        else:
            date = datetime.fromtimestamp(pub, UTC).strftime("%Y-%m-%d")
            with db() as c:
                save_articles(c, [{
                    "id": hashlib.sha1(url.encode()).hexdigest()[:16], "url": url, "source": WIRE,
                    "title": title, "descr": "Video posted before written report",
                    "lede": desc[:600], "body": desc[:4000], "section": "", "published": pub,
                    "fetched": time.time(), "est": 0, "tier": 1,
                    "extra": {"kind": "youtube", "date": date, "precedence": "ROUTINE",
                              "analyst": "", "report": url, "bib": []}}], replace=True)
        bib += re.findall(r"https?://[^\s)\]]+", desc)
        got += 1
    kv_set("yt_done", list(done)[-300:])
    kv_set("yt_seen2", [v for v in done if v in seen][-300:])
    return got, bib


def store_intel_update(vid, url, title, desc, pub):
    """S2 Underground's weekly Intel Update: its title, when it went up, and the sections its
    description lists (00:41 - Strategic Movement). The video is theirs; this keeps the outline."""
    chapters = [clean(x) for x in re.findall(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s*[-–]\s*(.+?)\s*$", desc, re.M)]
    chapters = [x for x in chapters if x and x.lower() not in ("global overview",)][:20]
    ups = [u for u in kv_get("intel_updates", []) or [] if u["id"] != vid]
    ups.append({"id": vid, "url": url, "title": title[:200], "ts": pub, "chapters": chapters})
    kv_set("intel_updates", sorted(ups, key=lambda u: -u["ts"])[:26])
    log(f"wire: S2 Intel Update kept: {title[:80]}")


def intel_updates():
    """The Intel Updates kept, newest first."""
    return kv_get("intel_updates", []) or []


def wire_cycle():
    if not CFG.get("wire", {}).get("enabled", True):
        return 0
    REG.load()
    got, bib = 0, []
    # Telegram first: S2 posts the text there with the video; Obsidian's notes follow hours later.
    for fn in (wire_telegram, wire_youtube, wire_obsidian):
        try:
            g, b = fn()
            got, bib = got + g, bib + b
        except Exception as e:
            log(f"wire {fn.__name__}: {e}")
    n = fetch_bib(bib) if bib else 0
    merge_health({WIRE: {"source": WIRE, "tier": 1, "seeds_ok": 1, "new": got,
                         "bib_fetched": n, "at": time.time(), "errors": 0}})
    log(f"wire: {got} new reports, {n} cited articles fetched")
    return got


# ================================================================ shows (spoken news)
# Podcasts and YouTube channels the reader follows, turned into articles. YouTube's caption files
# answer empty without a token only its own player can mint, so the words come from the show's
# public podcast audio, read by a local speech engine, or from a transcript the reader pastes.

SHOW_TIER = 3  # one voice talking, unedited: it can join an event but never lift one
SHOW_LOCK = threading.Lock()
SHOW_WAKE = threading.Event()
SHOW_RETRY = 5
SHOW_TMP = os.path.join(DATA, "shows_tmp")
SHOW_MODELS = os.path.join(ROOT, "models")
SHOW_NOISE = re.compile(r"\[[^\]]*\]|\([^)]{0,40}(?:music|applause|laugh)[^)]{0,40}\)|♪|>>|(?:^|(?<=\s))-\s|\b(?:um+|uh+|erm)\b,?", re.I)
SHOW_STUTTER = re.compile(r"\b([\w']+)( \1\b)+", re.I)
SHOW_CHATTER = re.compile(r"\b(?:patreon|sponsor\w*|promo code|discount code|coupon|use code|description below|links? (?:below|down below)"
                          r"|subscribe|hit the (?:like|bell)|buy me a coffee|merch|swag|support the (?:channel|show)"
                          r"|thanks? for (?:watching|listening)|brought to you by|affiliate)\b", re.I)
SHOW_ABBR = re.compile(r"(?:^|\W)(?:Mr|Mrs|Ms|Dr|St|Sgt|Gen|Col|Lt|Capt|Sen|Rep|Gov|Pres|vs|[A-Z])\.$")
SHOW_OPENER = re.compile(r"^(?:so|and|but|well|okay|ok|yeah|yep|yup|yes|no|oh|right|like|if|now|i|i'm|you|we|they|it|this|that|he|she|there|what)\b", re.I)
SHOW_STAMP = re.compile(r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b\s*(.*)$")


def show_id(s):
    return hashlib.sha1((s.get("feed") or s.get("video_feed") or "").encode()).hexdigest()[:12]


def show_list():
    """The shows followed. The defaults stand until the reader changes the list."""
    got = kv_get("shows")
    rows = got if got is not None else CFG.get("shows", {}).get("defaults", [])
    return [dict(s, id=s.get("id") or show_id(s)) for s in rows]


def show_tool(*names):
    """A program by name: on PATH, in models/, or where winget (Windows) or Homebrew (macOS) put it, which a Piquet
    started before the install, or at sign-in, may not have on its PATH."""
    dirs = [SHOW_MODELS]
    if WINDOWS:
        la = os.environ.get("LOCALAPPDATA") or ""
        dirs += [os.path.join(la, "Microsoft", "WinGet", "Links")]
        dirs += sorted(glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin")))
    elif MAC:
        dirs += ["/opt/homebrew/bin", "/usr/local/bin"]
    for n in names:
        hit = shutil.which(n) or next((p for d in dirs for p in [os.path.join(d, n + (".exe" if WINDOWS else ""))] if os.path.isfile(p)), None)
        if hit:
            return hit
    return None


def speech_engine():
    """(whisper.cpp program, model file) once both, and ffmpeg, are on this machine."""
    cfg = CFG.get("shows", {})
    prog = cfg.get("engine") or show_tool("whisper-cli", "whisper-cpp")
    model = cfg.get("model")
    if not model and os.path.isdir(SHOW_MODELS):
        got = sorted(f for f in os.listdir(SHOW_MODELS) if f.startswith("ggml-") and f.endswith(".bin"))
        model = os.path.join(SHOW_MODELS, got[0]) if got else ""
    return (prog, model) if prog and model and os.path.exists(model) and show_tool("ffmpeg") else None


def show_seconds(s):
    """Seconds from an itunes:duration, which is 3330, 55:30 or 1:02:03."""
    try:
        return sum(int(float(p)) * 60 ** i for i, p in enumerate(reversed(str(s or "").split(":"))))
    except ValueError:
        return 0


def show_clock(t):
    t = int(t or 0)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def show_episodes(raw):
    """The episodes of a podcast feed or a YouTube channel feed, newest first."""
    out = []
    for el in feed_root(raw).iter():
        if el.tag.rsplit("}", 1)[-1].lower() not in ("item", "entry"):
            continue
        f = {}
        for ch in el.iter():
            t = ch.tag.rsplit("}", 1)[-1].lower()
            val = (ch.text or "").strip()
            if t == "title":
                f.setdefault("title", html_text(val))
            elif t == "link":
                if ch.get("rel", "alternate") == "alternate" and (ch.get("href") or val).startswith("http"):
                    f.setdefault("url", ch.get("href") or val)
            elif t in ("guid", "id") and val:
                f.setdefault("key", val)
            elif t in ("pubdate", "published"):
                f.setdefault("ts", feed_time(val))
            elif t == "enclosure" and (ch.get("url") or "").startswith("http") and (ch.get("type") or "audio").startswith("audio"):
                f["audio"] = ch.get("url")
            elif t == "duration":
                f["dur"] = show_seconds(val)
            elif t in ("description", "summary", "encoded") and val:
                f.setdefault("notes", html_text(val)[:2000])
        if f.get("title") and (f.get("url") or f.get("audio")):
            f["key"] = f.get("key") or f.get("audio") or f["url"]
            out.append(f)
    return sorted(out, key=lambda e: -(e.get("ts") or 0))


# The transcript as YouTube's own page shows it: open the video in plain Chrome and press Show
# transcript. Seconds and about 4 MB with the video stream left unloaded, against minutes and 50 MB of audio.
SHOW_PANEL_JS = """(() => {
  const rows = document.querySelectorAll('transcript-segment-view-model, ytd-transcript-segment-renderer');
  if (rows.length) return JSON.stringify([...rows].map(r => [
    (r.querySelector('.ytwTranscriptSegmentViewModelTimestamp, .segment-timestamp') || {}).textContent,
    (r.querySelector('.ytAttributedStringHost, .segment-text') || {}).textContent]));
  const b = document.querySelector('ytd-video-description-transcript-section-renderer button, button[aria-label="Show transcript"]');
  if (b) { b.click(); return ''; }
  const m = document.querySelector('#description-inline-expander #expand, tp-yt-paper-button#expand');
  if (m) m.click();
  return '';
})()"""


def show_panel(video):
    """(start second, text) from a video's transcript panel, or None when it has none or Chrome is out.
    Chrome is spoken to over its debugging pipe, descriptors 3 and 4, so no socket opens."""
    path = browser_bin()
    if WINDOWS or not path or not CFG.get("browser", {}).get("enabled", True) or BW["block"]:
        return None
    if not re.fullmatch(r"https://www\.youtube\.com/watch\?v=[\w-]{11}", video):
        return None
    if host_rest("www.youtube.com") > 0 or chrome_refused("www.youtube.com"):
        return None                                   # YouTube showed a bot check: left alone until it rests
    to_r, to_w = os.pipe()
    from_r, from_w = os.pipe()

    def wire():
        os.dup2(to_r, 100)
        os.dup2(from_w, 101)
        os.dup2(100, 3)
        os.dup2(101, 4)
    args = [path, "--headless=new", "--remote-debugging-pipe", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--mute-audio", "--blink-settings=imagesEnabled=false", "--disable-background-networking",
            "--disable-component-update", "--disable-sync", "--no-pings", f"--user-data-dir={os.path.join(DATA, 'chrome')}", "about:blank"]
    buf, ids = b"", [0]

    def talk(method, sid=None, wait=15, **params):
        """Send one command and read to its answer. Events in between are dropped; with no command, only reads them."""
        nonlocal buf
        if method:
            ids[0] += 1
            msg = {"id": ids[0], "method": method, "params": params}
            os.write(to_w, json.dumps(dict(msg, sessionId=sid) if sid else msg).encode() + b"\0")
        end = time.time() + wait
        while True:
            while b"\0" in buf:
                raw, buf = buf.split(b"\0", 1)
                m = json.loads(raw)
                if method and m.get("id") == ids[0]:
                    return m.get("result") or {}
            left = end - time.time()
            if left <= 0:
                if not method:
                    return {}
                raise TimeoutError(method)
            if select.select([from_r], [], [], left)[0]:
                piece = os.read(from_r, 1 << 20)
                if not piece:
                    raise OSError("Chrome closed")
                buf += piece

    rows, t0 = None, time.time()
    with BROWSER_LOCK, chrome_counted():
        p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=wire, pass_fds=(3, 4), **NEW_GROUP)
        for fd in (to_r, from_w):
            os.close(fd)
        try:
            tid = talk("Target.createTarget", url="about:blank")["targetId"]
            sid = talk("Target.attachToTarget", targetId=tid, flatten=True)["sessionId"]
            talk("Network.enable", sid)
            talk("Network.setBlockedURLs", sid, urls=["*googlevideo.com*", "*doubleclick.net*", "*googleads*", "*.jpg", "*.webp"])
            talk("Page.navigate", sid, url=video)
            for _ in range(25):
                talk(None, wait=1)
                got = talk("Runtime.evaluate", sid, expression=SHOW_PANEL_JS, returnByValue=True).get("result", {}).get("value")
                if got:
                    # The list fills in pieces: wait for it to stop growing.
                    if got == rows:
                        break
                    rows = got
        except (OSError, TimeoutError, ValueError, KeyError) as e:
            log(f"shows: transcript panel: {e}")
        finally:
            kill_tree(p)
            p.wait()
            for fd in (to_w, from_r):
                os.close(fd)
    segs = []
    for stamp, text in json.loads(rows or "[]"):
        m = SHOW_STAMP.match(stamp or "")
        if m and text:
            segs.append((int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)), clean(text)))
    traffic_add({"kind": "chrome", "method": "CHROME", "url": video, "during": "shows", "thread": threading.current_thread().name,
                 "ok": bool(segs), "err": "" if segs else "No transcript panel", "ms": round((time.time() - t0) * 1000)})
    return segs or None


def show_read(url):
    _, raw, _ = fetch_bytes(url, 8_000_000)
    return show_episodes(raw)


def show_tab(channel):
    """The latest uploads from a channel's Videos page: titles and rough ages, no descriptions."""
    _, text = fetch(channel.rstrip("/") + "/videos")
    out, ages = [], {"hour": 3600, "day": 86400, "week": 7 * 86400, "month": 30 * 86400}
    for blk in text.split('"lockupViewModel":')[1:]:
        vid, title = re.search(r'"contentId":"([\w-]{11})"', blk), re.search(r'"lockupMetadataViewModel":\{"title":\{"content":"((?:[^"\\]|\\.)+)"', blk)
        age = re.search(r"(\d+) (hour|day|week|month)s? ago", blk)
        if vid and title and age:
            url = f"https://www.youtube.com/watch?v={vid.group(1)}"
            out.append({"key": "yt:video:" + vid.group(1), "url": url, "title": clean(json.loads(f'"{title.group(1)}"')),
                        "ts": time.time() - int(age.group(1)) * ages[age.group(2)]})
    return out


def show_videos(s):
    """A channel's latest videos. YouTube's feed fails for hours at a time, so it gets three tries.
    Then the Videos page, fifty times the size, at most once a day."""
    for i in range(3):
        try:
            return show_read(s["video_feed"])
        except HTTPError as e:
            if e.code not in (404, 500, 502, 503):
                raise
            time.sleep(SHOW_RETRY)
    tabs = kv_get("show_tabs", {}) or {}
    if not s.get("channel") or time.time() - tabs.get(s["id"], 0) < 86400:
        raise ValueError("YouTube's feed is down")
    kv_set("show_tabs", dict(tabs, **{s["id"]: time.time()}))
    return show_tab(s["channel"])


def podcast_key(name):
    from piquet.analysis import _ci  # imported when called: defined later
    words = re.sub(r"[^a-z0-9 ]", " ", _ci(name).replace("&", " and ")).split()
    return " ".join(w for w in words if w not in ("the", "podcast", "show", "audio", "official"))


def podcast_lookup(name):
    """The feed of the live podcast that goes by this name in Apple's public directory, if there is one."""
    want = podcast_key(name)
    _, raw, _ = fetch_bytes("https://itunes.apple.com/search?" + urlencode({"term": name, "media": "podcast", "limit": 8}), 1_000_000)
    for r in json.loads(raw).get("results", []):
        key = podcast_key(r.get("collectionName"))
        if r.get("feedUrl") and (key == want or key.startswith(want + " with ")) \
                and (parse_dt(r.get("releaseDate")) or 0) > time.time() - 60 * 86400:
            return r["feedUrl"]
    return ""


def show_resolve(url, name=""):
    """A show from a YouTube channel link or a podcast feed. A channel takes its podcast's audio
    when a podcast goes by the same name; without one its videos are listed for pasting."""
    u = url.strip() if url.strip().startswith("http") else "https://" + url.strip()
    if host_of(u) in ("youtube.com", "m.youtube.com"):
        _, _, vfeed = social_feed(u)
        _, raw, _ = fetch_bytes(vfeed, 4_000_000)
        title = name or clean(next(el.text for el in feed_root(raw).iter() if el.tag.endswith("}title")))
        s = {"name": title, "feed": podcast_lookup(title), "video_feed": vfeed, "channel": u}
    else:
        _, raw, _ = fetch_bytes(u, 8_000_000)
        if not any(e.get("audio") for e in show_episodes(raw)):
            raise ValueError("No audio episodes in that feed. Use a podcast feed or a YouTube channel link.")
        s = {"name": name or clean(next(el.text for el in feed_root(raw).iter() if el.tag.rsplit("}", 1)[-1] == "title")),
             "feed": u, "video_feed": "", "channel": ""}
    return dict(s, name=s["name"][:60], id=show_id(s))


def show_wanted(s, e):
    """A show's rules for which of its episodes count: only (titles to keep) and skip (titles to leave)."""
    if s.get("skip") and re.search(s["skip"], e["title"], re.I):
        return False
    return not s.get("only") or bool(re.search(s["only"], e["title"] + " " + e.get("notes", "")[:200], re.I))


def show_times(text):
    """Local posting times typed by the reader, 07:00 or 7:00, as sorted HH:MM. Raises ValueError on anything else."""
    out = set()
    for x in re.split(r"[,\s]+", text.strip()):
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", x)
        if x and not m:
            raise ValueError(f"{x} is not a time. Use 24-hour times like 07:00.")
        if x:
            out.add(f"{int(m.group(1)):02d}:{m.group(2)}")
    return sorted(out)


# A show that posts at different times is checked every so many hours instead of at set times.
SHOW_EVERY = (1, 2, 3, 4, 6, 8, 12, 24)


def show_every(text):
    """Hours between checks for a show posted at different times: one of SHOW_EVERY, or 0 for set times."""
    try:
        h = int(str(text or "0").strip() or 0)
    except ValueError:
        raise ValueError("Pick how often to check it.")
    if h and h not in SHOW_EVERY:
        raise ValueError("Pick how often to check it.")
    return h


def show_due(now=None):
    """Shows with a posting time just passed: looked at then, and 30 and 60 minutes after, since
    uploads run late. A show posted at different times is due once its hours have passed since it was last read."""
    now = now or datetime.now(TZ)
    done = kv_get("show_slots", {}) or {}
    state = kv_get("show_state", {}) or {}
    due = set()
    for s in show_list():
        if s.get("every"):
            last = max(done.get(s["id"], 0), (state.get(s["id"]) or {}).get("at") or 0)
            if now.timestamp() - last >= s["every"] * 3600 - 60:
                due.add(s["id"])
            continue
        for hhmm in s.get("times") or []:
            for back in (0, 1):
                day = (now - timedelta(days=back)).replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
                for off in (0, 30, 60):
                    slot = (day + timedelta(minutes=off)).timestamp()
                    if slot <= now.timestamp() < slot + 1200 and slot > done.get(s["id"], 0):
                        due.add(s["id"])
    return due


def show_cycle(only=None):
    """Read each show's feed, or only those named, and queue what is new. The speech engine works on
    its own thread, so an hour of audio never holds up the news."""
    from piquet.analysis import _ci  # imported when called: defined later
    cfg = CFG.get("shows", {})
    now, new, cut, seen = time.time(), 0, time.time() - cfg.get("lookback_days", 7) * 86400, {}
    state = kv_get("show_state", {}) or {}
    every = show_list()
    shows = [s for s in every if only is None or s["id"] in only]
    for s in shows:
        got, err = {}, ""
        # Apart, so a YouTube outage never costs a show its podcast.
        for k, read in (("feed", show_read), ("video_feed", lambda u: show_videos(s))):
            try:
                got[k] = read(s[k]) if s.get(k) else []
            except Exception as e:
                got[k], err = [], str(e)[:120]
        seen[s["id"]] = got
        state[s["id"]] = {"at": now, "n": len(got["feed"]) + len(got["video_feed"]), "error": err}
    with SHOW_LOCK:
        eps = {e["id"]: e for e in kv_get("show_eps", []) or []}
        for s in shows:
            got = seen.get(s["id"], {})
            pods, videos = got.get("feed", []), got.get("video_feed", [])
            first = not any(e["show"] == s["id"] for e in eps.values())
            # An episode's notes open with its video's title, so the title rule works with YouTube down.
            fit = [x for x in pods + videos if (x.get("ts") or 0) >= cut and show_wanted(s, x)]
            pod_hay = [_ci(x["title"] + " " + x.get("notes", "")) for x in pods]
            fit = [x for x in fit if x.get("audio") or not any(_ci(x["title"]) in h for h in pod_hay)]
            for e in sorted(fit, key=lambda x: -x["ts"])[:1 if first else 6]:
                eid = hashlib.sha1(e["key"].encode()).hexdigest()[:12]
                if eid in eps:
                    continue
                hay = _ci(e["title"] + " " + e.get("notes", ""))
                v = next((x for x in videos if x.get("url") == e.get("url") or _ci(x["title"]) in hay), None)
                if e.get("audio") and v:
                    # The audio turned up after the video: the row waiting for a paste gives way.
                    eps = {k: x for k, x in eps.items() if not (x["status"] == "paste" and x.get("video") == v["url"])}
                eps[eid] = {"id": eid, "show": s["id"], "name": s["name"], "title": (v or e)["title"][:200], "ts": e.get("ts"),
                            "url": e.get("url") or (v or {}).get("url") or e.get("audio", ""), "video": (v or {}).get("url", ""), "audio": e.get("audio", ""),
                            "dur": e.get("dur", 0), "info": bool(s.get("info")), "status": "queued" if e.get("audio") else "paste", "points": []}
                new += 1
        kv_set("show_eps", sorted(eps.values(), key=lambda e: -(e["ts"] or 0))[:200])
    kv_set("show_state", state)
    SHOW_WAKE.set()
    log(f"shows: {new} new episodes from {len(shows)} shows")
    if only is None and channels_on():
        try:
            new += channels_cycle()
        except Exception as e:
            log(f"news channels: {e}")
    return new


# ---- news channels
# News outlets' YouTube channels, read as headlines: each new video becomes an article from its title and
# the description the channel gives it, from the channel's feed (about 30 KB, the latest 15 videos). No
# video, caption or audio is read. Off until the reader turns it on; the list is the reader's to change.
CHANNEL_MB = 0.03
CHANNEL_DAYS = 3        # how old a video may be to be filed
CHANNEL_TIER = 2
NEWS_CHANNELS = [
    ("Reuters", "UChqUTb7kYRX8-EiaN3XFrSQ"), ("Associated Press", "UC52X5wxOL_s5yw0dQk7NtgA"), ("BBC News", "UC16niRr50-MSBwiO3YDb3RA"),
    ("Al Jazeera English", "UCNye-wNBqNL5ZzHSJj3l8Bg"), ("DW News", "UCknLrEdhRCp1aegoMqRaCZg"), ("France 24 English", "UCQfwfsi5VrQ8yKZ-UWmAEFg"),
    ("PBS NewsHour", "UC6ZFN9Tx6xh-skXCuRHCDpQ"), ("CBS News", "UC8p1vwvWtl6T73JiExfWs1g"), ("NBC News", "UCeY0bbntWzzVIaj2z3QigXg"),
    ("ABC News", "UCBi2mrWuNuyYy4gbM6fU18Q"), ("Fox News", "UCXIJgqnII2ZOINSWNOGFThA"), ("Sky News", "UCoMdktPbSTixAyNGwb-UYkQ"),
    ("WION", "UC_gUM8rL-Lrg6O3adPW9K1g"), ("NHK World", "UCSPEjw8F2nQDtmUKPFNF7_A"), ("C-SPAN", "UCb--64Gl51jIEVE-GLDAVTg"),
]
YT_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"


def channels_on():
    return bool(kv_get("channels_on"))


def channel_list():
    """The news channels read: the starter list until the reader changes it. Each is on unless turned off."""
    got = kv_get("channels")
    return got if got is not None else [{"name": n, "id": i, "on": True} for n, i in NEWS_CHANNELS]


def channel_items(raw):
    """A channel feed's videos: link, title, time and description (YouTube keeps it under media:group)."""
    out = []
    for el in feed_root(raw).iter():
        if el.tag.rsplit("}", 1)[-1] != "entry":
            continue
        f = {"descr": ""}
        for ch in el.iter():
            t = ch.tag.rsplit("}", 1)[-1]
            if t == "link" and ch.get("rel", "alternate") == "alternate" and ch.get("href"):
                f.setdefault("url", ch.get("href"))
            elif t == "title" and ch.text:
                f.setdefault("title", clean(ch.text))
            elif t == "published" and ch.text:
                f["ts"] = feed_time(ch.text)
            elif t == "description" and ch.text:
                f["descr"] = ch.text.strip()
        if str(f.get("url", "")).startswith("https://www.youtube.com/") and f.get("title"):
            out.append(f)
    return out


def channel_article(c, v):
    """One video as an article: the title as the headline, the description's first sentence as the lede."""
    d = re.sub(r"\s+", " ", re.split(r"\n\s*(?:#|http|Subscribe|Follow|Read more|More from|Watch more|Download)", v.get("descr") or "", 1)[0]).strip()
    lede = re.split(r"(?<=[.!?])\s", d, 1)[0] if d else ""
    return {"id": hashlib.sha1(v["url"].encode()).hexdigest()[:16], "url": v["url"], "source": c["name"], "title": v["title"][:220],
            "descr": d[:600], "lede": lede[:400], "body": d[:2000], "section": "YouTube", "published": float(v.get("ts") or time.time()),
            "fetched": time.time(), "est": 0, "tier": CHANNEL_TIER, "extra": {"kind": "channel", "channel": c["id"]}}


def channels_cycle():
    """Each channel turned on: its feed once, new videos from the last few days filed as articles."""
    state, now, new = kv_get("channel_state", {}) or {}, time.time(), 0
    for c in [c for c in channel_list() if c.get("on", True)]:
        try:
            _, raw, _ = fetch_bytes(YT_FEED.format(c["id"]), 2_000_000)
            vids = [v for v in channel_items(raw) if float(v.get("ts") or 0) >= now - CHANNEL_DAYS * 86400]
            arts = [channel_article(c, v) for v in vids]
            con = db()
            with con:
                have = {r[0] for r in con.execute(f"SELECT id FROM articles WHERE id IN ({','.join('?' * len(arts))})", [a["id"] for a in arts])} if arts else set()
                save_articles(con, [a for a in arts if a["id"] not in have])
            got = len([a for a in arts if a["id"] not in have])
            new += got
            state[c["id"]] = {"at": now, "n": (state.get(c["id"]) or {}).get("n", 0) + got, "newest": max((float(v.get("ts") or 0) for v in vids), default=(state.get(c["id"]) or {}).get("newest", 0)), "error": ""}
        except HTTPError as e:
            state[c["id"]] = dict(state.get(c["id"]) or {}, at=now, error=f"YouTube answered {e.code}" + (" (its feeds fail for hours at a time)" if e.code in (404, 500, 502, 503) else ""))
        except Exception as e:
            state[c["id"]] = dict(state.get(c["id"]) or {}, at=now, error=str(e)[:120])
    kv_set("channel_state", state)
    log(f"news channels: {new} new videos")
    return new


def channels_view():
    st = kv_get("channel_state", {}) or {}
    return {"on": channels_on(), "list": [dict(c, **{k: (st.get(c["id"]) or {}).get(k) for k in ("at", "n", "error", "newest")}) for c in channel_list()]}


def channels_save(b):
    """Turn the channels on or off, one channel on or off, add one by its link, or remove one."""
    cs = [dict(c) for c in channel_list()]
    if "on" in b and not b.get("id"):
        kv_set("channels_on", bool(b["on"]))
    elif b.get("id") and b.get("remove"):
        cs = [c for c in cs if c["id"] != b["id"]]
    elif b.get("id") and "on" in b:
        cs = [dict(c, on=bool(b["on"])) if c["id"] == b["id"] else c for c in cs]
    elif b.get("url"):
        u = b["url"].strip() if b["url"].strip().startswith("http") else "https://" + b["url"].strip()
        if host_of(u) not in ("youtube.com", "m.youtube.com"):
            raise ValueError("Use a YouTube channel link, like youtube.com/@Reuters.")
        _, _, feed = social_feed(u)
        cid = parse_qs(urlparse(feed).query).get("channel_id", [""])[0]
        if not cid:
            raise ValueError("Could not find that channel.")
        if any(c["id"] == cid for c in cs):
            raise ValueError("Already on the list.")
        name = clean(b.get("name") or "")
        if not name:
            _, raw, _ = fetch_bytes(feed, 2_000_000)
            name = clean(next((el.text for el in feed_root(raw).iter() if el.tag.endswith("}title") and el.text), "")) or cid
        cs.append({"name": name[:60], "id": cid, "on": True})
    elif b.get("reset"):
        kv_set("channels", None)
        return channels_view()
    kv_set("channels", cs)
    return channels_view()


def show_update(eid, **fields):
    with SHOW_LOCK:
        eps = kv_get("show_eps", []) or []
        for e in eps:
            if e["id"] == eid:
                e.update(fields)
        kv_set("show_eps", eps)


def show_download(url, path):
    cap, got = CFG.get("shows", {}).get("max_audio_mb", 300) * 1_000_000, 0
    with open_url(url, 60) as r, open(path, "wb") as f:
        while True:
            if BW["block"]:
                raise DataCapReached(f"Data cap reached: {BW['why']}")
            if standby():
                raise PullStopped("Stopped by you")
            piece = r.read(65536)
            if not piece:
                show_spent(got)
                return got
            got += len(piece)
            if got > cap:
                raise ValueError(f"Audio is over the {cap // 1_000_000} MB limit")
            f.write(piece)


def show_audio_mb():
    """Megabytes of transcripts and audio a month: what came down in the last 30 days, or until there
    is any, what a show of about eight episodes a month costs."""
    got = sum(n for t, n in kv_get("show_audio", []) or [] if t > time.time() - 30 * 86400) / 1e6
    return got or sum(35.0 if browser_bin() and s.get("video_feed") else 175.0 if s.get("feed") else 0 for s in show_list())


def show_spent(n):
    kv_set("show_audio", [x for x in kv_get("show_audio", []) or [] if x[0] > time.time() - 30 * 86400] + [[time.time(), n]])


def show_run(cmd):
    """Run a slow program at low priority. Stop ends it within seconds."""
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         preexec_fn=None if WINDOWS else lambda: os.nice(10))
    t0 = time.time()
    while p.poll() is None:
        if standby() or time.time() - t0 > 8 * 3600:
            p.kill()
            p.wait()
            raise PullStopped("Stopped by you")
        time.sleep(2)
    if p.returncode:
        raise ValueError(f"{os.path.basename(cmd[0])} exited with code {p.returncode}")


def show_transcribe(e, engine):
    """(start second, text) for each stretch of an episode's audio. The audio is deleted afterwards."""
    prog, model = engine
    os.makedirs(SHOW_TMP, exist_ok=True)
    base = os.path.join(SHOW_TMP, e["id"])
    try:
        if not e.get("file"):
            show_download(e["audio"], base + ".audio")
        # Named formats and local files only: a playlist dressed as audio could send ffmpeg to fetch anything.
        show_run([show_tool("ffmpeg") or "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-protocol_whitelist", "file", "-format_whitelist", "mp3,aac,ogg,mov,wav,flac,matroska",
                  "-i", e.get("file") or base + ".audio",
                  "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", base + ".wav"])
        show_run([prog, "-m", model, "-f", base + ".wav", "-oj", "-of", base, "-np", "-t", str(max(1, (os.cpu_count() or 2) - 1))])
        with open(base + ".json", encoding="utf-8", errors="replace") as f:
            return [(r["offsets"]["from"] / 1000, r["text"]) for r in json.load(f).get("transcription", [])]
    finally:
        for x in (".audio", ".wav", ".json"):
            if os.path.exists(base + x):
                os.remove(base + x)


def show_pasted(text):
    """(start second, text) from a pasted transcript, with or without YouTube's timestamps."""
    segs, t = [], 0
    for line in text.splitlines():
        m = SHOW_STAMP.match(line)
        if m:
            t = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            line = m.group(4)
        if line.strip():
            segs.append((t, line.strip()))
    return segs


def show_sentences(segs):
    """(start second, sentence) pairs. Automatic captions carry no punctuation, so without any the
    words are cut in lengths a reader can take."""
    words = [(t, w) for t, x in segs for w in SHOW_STUTTER.sub(r"\1", SHOW_NOISE.sub(" ", x)).split()]
    cap = 45 if sum(w[-1] in ".?!" for _, w in words) * 60 > len(words) else 25
    out, cur = [], []
    for t, w in words:
        cur.append((t, w))
        if len(cur) >= cap or (w[-1] in ".?!" and len(cur) >= 3 and not SHOW_ABBR.search(w)):
            out.append((cur[0][0], " ".join(x for _, x in cur)))
            cur = []
    if cur:
        out.append((cur[0][0], " ".join(x for _, x in cur)))
    return out


def show_cosine(a, b):
    n = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return sum(v * b.get(k, 0) for k, v in a.items()) / n if n else 0.0


def show_cuts(sents, block=6, reach=3):
    """Where the subject changes: the deepest dips in word overlap between the blocks on either
    side of each gap (TextTiling). Returns sentence indexes."""
    from piquet.analysis import tokens  # imported when called: defined later
    blocks = [Counter(tokens(" ".join(x for _, x in sents[i:i + block]))) for i in range(0, len(sents), block)]
    sims = [show_cosine(sum(blocks[max(0, i - reach):i], Counter()), sum(blocks[i:i + reach], Counter()))
            for i in range(1, len(blocks))]
    depth = []
    for i, s in enumerate(sims):
        left = right = s
        for x in reversed(sims[:i]):
            if x < left:
                break
            left = x
        for x in sims[i + 1:]:
            if x < right:
                break
            right = x
        depth.append((left - s + right - s, i + 1))
    if not depth:
        return []
    bar, cuts = sum(d for d, _ in depth) / len(depth), []
    for d, i in sorted(depth, reverse=True):
        if d >= bar and all(abs(i - c) >= reach for c in cuts):
            cuts.append(i)
    return sorted(c * block for c in cuts)


def show_headline(sec, whole):
    """The sentence that best names a section: its words belong here more than to the rest of the
    episode, it names people, places or numbers, and it stands on its own."""
    from piquet.analysis import tokens  # imported when called: defined later
    here = Counter(tokens(" ".join(x for _, x in sec)))

    def score(x):
        n = len(x.split())
        rare = sum(here[w] / whole[w] for w in set(tokens(x)) if whole[w])
        names = len(re.findall(r"(?<=[a-z,] )[A-Z][a-z]+|\d[\d,.]*", x))
        return (rare + 1.5 * names) / math.sqrt(n) - (3 if SHOW_OPENER.match(x) else 0) - (2 if x.endswith("?") or x[0].islower() else 0)

    fit = [x for _, x in sec if 8 <= len(x.split()) <= 30] or [x for _, x in sec]
    return max(fit, key=score)


def show_sections(segs, ads="", fine=False):
    """An episode's sentences, cut by subject, the ad reads left out. ads: a show's own sponsors and
    causes, as a pattern. fine: a newscast, which changes subject every minute or so. Each: start
    second, headline, lede, body."""
    from piquet.analysis import tokens  # imported when called: defined later
    sents = show_sentences(segs)
    whole = Counter(tokens(" ".join(x for _, x in sents)))
    cuts, out = show_cuts(sents, 3, 2) if fine else show_cuts(sents), []
    for a, b in zip([0] + cuts, cuts + [len(sents)]):
        sec = sents[a:b]
        # A newscast is kept as it aired, ads and all: dropping a mixed section could lose its story.
        talk = sec if fine else [s for s in sec if not SHOW_CHATTER.search(s[1]) and not (ads and re.search(ads, s[1], re.I))]
        if sum(len(x.split()) for _, x in talk) < (30 if fine else 60) or len(talk) < len(sec) * 0.8:
            continue
        head = show_headline(talk, whole)
        out.append({"t": int(talk[0][0]), "title": head, "lede": " ".join(x for _, x in talk[:3])[:600],
                    "body": " ".join(x for _, x in talk)})
    return out


def show_link(e, t):
    """The exact moment: in the video when there is one, otherwise on the episode's page."""
    if e.get("radio"):
        return f"{e['url']}#{e['id']}-{t}"  # live radio has no moment to go back to: its station's page
    return f"{e['video']}&t={t}s" if e.get("video") else f"{e['url']}#t={t}"


def radio_relevant(text):
    """A stretch of a newscast worth a reader's time: it scores on the same terms as any report, or
    it names the reader's own area. Ads and chatter score nothing."""
    from piquet.analysis import US_ABBR, _ci, profile  # imported when called: defined later
    p = profile()
    places = [US_ABBR.get(p.get("state") or "", p.get("state")), p.get("city")] + list(p.get("ao_places") or [])
    low = _ci(text)
    return title_relevance(text) >= 3 or any(_ci(x) in low for x in places if x)


def show_finish(eid, segs, how):
    """File a transcript as articles, one for each subject, replacing any from an earlier reading."""
    e = next(x for x in kv_get("show_eps", []) or [] if x["id"] == eid)
    show = next((s for s in show_list() if s["id"] == e.get("show")), {})
    secs = show_sections(segs, show.get("ads", ""), e.get("fine", False))
    if not secs:
        show_update(eid, status="failed", error="No news found in the transcript")
        return 0
    date = datetime.fromtimestamp(e["ts"] or time.time(), UTC).strftime("%Y-%m-%d")
    arts = [{"id": hashlib.sha1(show_link(e, s["t"]).encode()).hexdigest()[:16], "url": show_link(e, s["t"]), "source": e["name"],
             "title": s["title"][:220], "descr": f"Machine-transcribed: {e['title']}", "lede": s["lede"], "body": s["body"], "section": e["name"],
             "published": e["ts"] or time.time(), "fetched": time.time(), "est": 0, "tier": e.get("tier", SHOW_TIER),
             "extra": {"kind": "show", "episode": eid, "date": date, "at": s["t"], "how": how}} for s in secs]
    news = [bool(e.get("radio") and radio_relevant(s["body"])) for s in secs]
    if e.get("radio"):
        arts = [a for a, keep in zip(arts, news) if keep]
    c = db()
    with c:
        for aid, ex in c.execute("SELECT id, extra FROM articles WHERE source=?", (e["name"],)).fetchall():
            if json.loads(ex or "{}").get("episode") == eid:
                c.execute("DELETE FROM articles WHERE id=?", (aid,))
        # Information sharing, not reporting: it stays out of the news picture and reaches the briefs as Shows.
        if not e.get("info"):
            save_articles(c, arts, replace=True)
    show_update(eid, status="done", how=how, at=time.time(), error="",
                points=[{"t": s["t"], "title": s["title"][:220], "lede": s["lede"], "url": show_link(e, s["t"]), "news": k} for s, k in zip(secs, news)])
    log(f"shows: {e['name']}: {len(arts)} articles from {e['title'][:60]}")
    return len(arts)


def show_next():
    """Read the newest episode waiting: its transcript panel first, then its audio. False when there
    is nothing to do or now is not the time. A new video's captions take hours, so the panel gets three tries, six hours apart."""
    from piquet.scheduler import pulls_paused  # imported when called: defined later
    from piquet.settings import budget_blocks  # imported when called: defined later
    if standby() or pulls_paused() or BW["block"] or host_strain() or budget_blocks(manual=False):
        return False
    engine, now = speech_engine(), time.time()
    panel = lambda x: x.get("video") and browser_bin() and x.get("panel_tries", 0) < 3 and now - x.get("panel_at", 0) >= 6 * 3600
    # Only what is still current: a backlog built up with no engine must not all come down at once.
    cut = now - CFG.get("shows", {}).get("lookback_days", 7) * 86400
    e = next((x for x in kv_get("show_eps", []) or [] if x["status"] in ("queued", "paste") and (x.get("ts") or 0) >= cut
              and (panel(x) or (engine and (x.get("audio") or x.get("file"))))), None)
    if not e:
        return False
    was, how, segs = e["status"], "speech", None
    try:
        show_update(e["id"], status="reading")
        if panel(e):
            show_update(e["id"], panel_tries=e.get("panel_tries", 0) + 1, panel_at=now)
            segs, how = show_panel(e["video"]), "captions"
            show_spent(4_400_000)
        if not segs and engine and (e.get("audio") or e.get("file")):
            segs, how = show_transcribe(e, engine), "speech"
        if segs:
            show_finish(e["id"], segs, how)
        else:
            show_update(e["id"], status=was)
    except (PullStopped, DataCapReached):
        show_update(e["id"], status=was)
        return False
    except Exception as x:
        show_update(e["id"], status="failed", error=str(x)[:160])
        log(f"shows: {e['title'][:60]}: {x}")
    if e.get("file") and os.path.exists(e["file"]):
        os.remove(e["file"])
    return True


def show_worker():
    """A reading left unfinished by a restart goes back in the queue."""
    from piquet.scheduler import paused_pulls, pulls_paused  # imported when called: defined later
    from piquet.settings import budget_blocks  # imported when called: defined later
    shutil.rmtree(SHOW_TMP, ignore_errors=True)
    for e in kv_get("show_eps", []) or []:
        if e.get("file") and e["status"] in ("queued", "reading"):
            show_update(e["id"], status="failed", error="Piquet restarted before this was read")
        elif e["status"] == "reading":
            show_update(e["id"], status="queued" if e.get("audio") else "paste")
    while True:
        db_close_thread()
        SHOW_WAKE.wait(300)
        SHOW_WAKE.clear()
        try:
            due = show_due()
            if due and not (standby() or pulls_paused() or "shows" in paused_pulls() or budget_blocks(manual=False)):
                kv_set("show_slots", dict(kv_get("show_slots", {}) or {}, **{i: time.time() for i in due}))
                show_cycle(due)
            while show_next():
                pass
        except Exception as e:
            log(f"shows: {e}")


def show_recent(start):
    """Episodes read since a brief's window opened, for its Shows section."""
    keep = ("name", "title", "ts", "url", "video", "points")
    return [{k: e.get(k) for k in keep} for e in kv_get("show_eps", []) or [] if e["status"] == "done" and (e.get("at") or 0) >= start and not e.get("radio")]


def radio_recent(start):
    """Stories heard on the radio since a brief's window opened, your own area first. A network newscast
    airs on many stations, so a story told twice is kept once."""
    from piquet.analysis import US_ABBR, _ci, profile, tokens  # imported when called: defined later
    p = profile()
    places = [_ci(x) for x in [US_ABBR.get(p.get("state") or "", p.get("state")), p.get("city")] + list(p.get("ao_places") or []) if x]
    rows, seen = [], []
    for e in kv_get("show_eps", []) or []:
        if e.get("radio") and e["status"] == "done" and (e.get("at") or 0) >= start:
            for x in e.get("points") or []:
                if x.get("news"):
                    rows.append({"station": e["name"], "title": x["title"], "lede": x.get("lede", ""), "url": x["url"], "ts": e["ts"],
                                 "local": any(k in _ci(x["title"] + " " + x.get("lede", "")) for k in places)})
    out = []
    for r in sorted(rows, key=lambda r: (not r["local"], -r["ts"])):
        words = set(tokens(r["title"] + " " + r["lede"]))
        if not any(len(words & w) / max(1, len(words | w)) >= 0.4 for w in seen):
            seen.append(words)
            out.append(r)
    return out[:12]


def radio_scope(stories, words):
    """The stories a dossier's word filter lets through."""
    from piquet.analysis import _ci  # imported when called: defined later
    keys = [_ci(w) for w in words or []]
    return [x for x in stories or [] if any(k in _ci(x["title"] + " " + x["lede"]) for k in keys)]


def show_scope(shows, words):
    """What a dossier's word filter lets through: each episode with only the subjects that name its
    words. With no words to go by, none."""
    from piquet.analysis import _ci  # imported when called: defined later
    keys, out = [_ci(w) for w in words or []], []
    for e in shows or []:
        pts = [x for x in e.get("points") or [] if any(k in _ci(x["title"] + " " + x.get("lede", "")) for k in keys)]
        if pts:
            out.append(dict(e, points=pts))
    return out


# S2 Underground's own pages, linked from The Wire.
S2_PAGES = (("The Wire and reports", "https://publish.obsidian.md/s2underground"), ("YouTube", "https://www.youtube.com/@s2underground"),
            ("Telegram", "https://t.me/S2undergroundWire"), ("CIP map hub", "https://nexus-s2underground.hub.arcgis.com/"))


def wire_updates():
    """The Wire page's other half: S2 Underground's Intel Updates as Shows kept them (newest first, each with its points),
    and S2's own pages."""
    shows = {s["id"]: s for s in show_list()}
    s2 = lambda e: "s2 underground" in (shows.get(e.get("show"), {}).get("name") or e.get("name") or "").lower() or (e.get("title") or "").lower().startswith("intel update")
    eps = [e for e in kv_get("show_eps", []) or [] if not e.get("radio") and s2(e)]
    yt = CFG.get("wire", {}).get("youtube_channel") or S2_PAGES[1][1]
    tg = "https://t.me/" + (CFG.get("wire", {}).get("telegram") or "S2undergroundWire")
    pages = [(n, yt if n == "YouTube" else tg if n == "Telegram" else u) for n, u in S2_PAGES]
    return {"updates": [{"id": e["id"], "title": e.get("title") or "", "ts": e.get("ts"), "url": e.get("video") or e.get("url") or "", "status": e.get("status") or "",
                         "points": [{"t": p.get("t"), "title": p.get("title") or "", "url": p.get("url") or ""} for p in e.get("points") or []]} for e in eps],
            "pages": [{"name": n, "url": u} for n, u in pages]}


def shows_view():
    state, eps = kv_get("show_state", {}) or {}, kv_get("show_eps", []) or []
    return {"engine": bool(speech_engine()),
            "shows": [dict(s, **{k: state.get(s["id"], {}).get(k) for k in ("at", "error")},
                           n=sum(e["show"] == s["id"] for e in eps)) for s in show_list()],
            "episodes": spoken_marks([e for e in eps if not e.get("radio")]), "channels": channels_view()}


def wire_marks(reports):
    """each Wire item, with the other reports that carry the same story ("also": when and under which label), so a
    story the Wire follows for days reads as one thread; every report keeps its own items, BLUF and sources."""
    from piquet.fingerprints import same_story  # imported when called: defined later
    flat = [(i, j, it, w) for i, w in enumerate(reports) for j, it in enumerate(w.get("items") or [])]
    g = same_story([{"title": f"{it.get('label', '')} {(it.get('text') or '')[:240]}", "ts": w.get("ts")} for _, _, it, w in flat], window=7 * 86400)
    groups = defaultdict(list)
    for k in range(len(flat)):
        groups[g[k]].append(k)
    out = [dict(w, items=[dict(it) for it in w.get("items") or []]) for w in reports]
    for k, (i, j, it, w) in enumerate(flat):
        out[i]["items"][j]["also"] = [{"ts": flat[o][3].get("ts"), "label": flat[o][2].get("label"), "url": flat[o][3].get("url")}
                                      for o in groups[g[k]] if flat[o][0] != i][:6]
    return out


def spoken_marks(eps):
    """each point a show or station made, with the news event it joined (when others carried it too) and the other
    episodes' points that tell the same story ("also"), so a story heard twice reads once without losing either."""
    from piquet.fingerprints import events_by_url, same_story  # imported when called: defined later
    ev = events_by_url()
    flat = [(i, j, p, e) for i, e in enumerate(eps) for j, p in enumerate(e.get("points") or [])]
    g = same_story([{"title": p.get("title"), "ts": e.get("ts")} for _, _, p, e in flat])
    groups = defaultdict(list)
    for k, (i, j, p, e) in enumerate(flat):
        groups[g[k]].append(k)
    out = [dict(e, points=[dict(p) for p in e.get("points") or []]) for e in eps]
    for k, (i, j, p, e) in enumerate(flat):
        q = out[i]["points"][j]
        hit = ev.get(p.get("url") or "")
        if hit and hit["n"] > 1:
            q["event"] = hit
        q["also"] = [{"name": flat[o][3].get("name"), "title": flat[o][3].get("title"), "url": flat[o][2].get("url"), "t": flat[o][2].get("t")}
                     for o in groups[g[k]] if o != k and flat[o][0] != i][:6]
    return out


# ================================================================ radio
# Stations around the reader's AO, from the public Radio Browser directory. Radio is live, so it is
# listened to for a few minutes at the times the reader picks, when the station reads its news. Piquet
# reads the stream itself and counts each byte; decoding and speech happen after, with no network.

RADIO_DIR = "https://all.api.radio-browser.info/json"
RADIO_NEWS = re.compile(r"\b(news|talk|public|npr|pbs|information)\b", re.I)
RADIO_FM = re.compile(r"(?<![\d.])(8[89]|9\d|10[0-7])\.(\d)(?!\d)")
RADIO_AM = re.compile(r"(?<![\d.])(5[3-9]0|[6-9]\d0|1[0-6]\d0|1700)\s*(?:AM|kHz)?(?![\d.])", re.I)
RADIO_CODECS = ("MP3", "AAC", "AAC+", "OGG")
RADIO_LOCK = threading.Lock()
RADIO_LIVE = {}  # station id -> when its listen began
RADIO_MAX_AT_ONCE = 4
# Measured on live streams: each connection dumps about 12 s of buffered audio at once, a stream runs
# about 30 s behind the clock, and kernel packet counts put the wire 7 to 11% over the audio.
RADIO_BURST, RADIO_LEAD, RADIO_WIRE = 12, 30, 1.11


def radio_cfg():
    return dict({"stations": [], "month_mb": 500, "day_minutes": 30}, **(kv_get("radio", {}) or {}))


def radio_freq(name):
    """(band, dial position) read from a station's name, or ("NET", None) when it gives none."""
    m = RADIO_FM.search(name or "")
    if m:
        return "FM", float(f"{m.group(1)}.{m.group(2)}")
    m = RADIO_AM.search(name or "")
    return ("AM", int(m.group(1))) if m else ("NET", None)


def radio_rows(raw, lat=None, lon=None):
    """Directory rows that can be listened to and metered, cheapest stream of each station. An HLS
    stream comes in pieces with no steady rate, so it is left out."""
    from piquet.analysis import _ci, km  # imported when called: defined later
    best = {}
    for s in raw:
        if s.get("hls") or s.get("codec") not in RADIO_CODECS or not (s.get("url_resolved") or "").startswith("http"):
            continue
        if "english" not in (s.get("language") or "english").lower():
            continue
        name = clean(s.get("name"))
        band, freq = radio_freq(name)
        at = (s.get("geo_lat"), s.get("geo_long"))
        dist = round(km((lat, lon), at)) if lat is not None and None not in at else None
        tags = clean(s.get("tags"))[:120]
        home = s.get("homepage") or ""
        row = {"id": s["stationuuid"], "name": name[:60], "band": band, "freq": freq, "url": s["url_resolved"], "kbps": int(s.get("bitrate") or 0),
               "codec": s["codec"], "homepage": home if home.startswith("http") else "", "state": clean(s.get("state"))[:40], "tags": tags, "km": dist,
               "news": bool(RADIO_NEWS.search(name + " " + tags))}
        key = re.sub(r"[^a-z0-9]", "", _ci(name))[:18]
        if key not in best or 0 < row["kbps"] < best[key]["kbps"] or (dist is not None and best[key]["km"] is None):
            best[key] = row
    return sorted(best.values(), key=lambda r: (not r["news"], 9999 if r["km"] is None else r["km"], r["name"]))


def radio_find(force=False):
    """Stations for this reader's AO, kept a week: by distance where the directory knows a place,
    by state and subject where it does not."""
    from piquet.analysis import US_ABBR, profile  # imported when called: defined later
    p = profile()
    lat, lon, km = p.get("lat"), p.get("lon"), p.get("radius_km") or 300
    state = US_ABBR.get(p.get("state") or "", p.get("state") or "")
    key = f"{lat}|{lon}|{km}|{state}"
    kept = kv_get("radio_found") or {}
    if not force and kept.get("key") == key and time.time() - kept.get("at", 0) < 7 * 86400:
        return kept
    base = {"hidebroken": "true", "order": "clickcount", "reverse": "true"}
    # The directory is told a half-degree square, not the reader's address; distances are worked out here.
    asks = [dict(base, geo_lat=round(lat * 2) / 2, geo_long=round(lon * 2) / 2, geo_distance=(km + 60) * 1000, limit=300)] if lat is not None else []
    if state:
        asks += [dict(base, state=state, tag=t, limit=60) for t in ("news", "talk", "public radio")]
    raw = {}
    for q in asks:
        _, body, _ = fetch_bytes(f"{RADIO_DIR}/stations/search?" + urlencode(q), 3_000_000)
        raw.update({s["stationuuid"]: s for s in json.loads(body)})
    out = {"key": key, "at": time.time(), "rows": radio_rows(list(raw.values()), lat, lon), "place": ", ".join(x for x in (p.get("city"), p.get("state")) if x), "km": km}
    kv_set("radio_found", out)
    return out


def radio_log_add(sid, wire, secs, kind, ok=True, err=""):
    with RADIO_LOCK:
        cut = time.time() - 40 * 86400
        kv_set("radio_log", [x for x in kv_get("radio_log", []) or [] if x["t"] > cut]
               + [{"t": time.time(), "id": sid, "wire": int(wire), "secs": round(secs, 1), "kind": kind, "ok": ok, "err": err[:120]}])


def radio_kbps(s):
    """(rate, basis) for a station's cost: what its own listens measured, then a short test, then the directory."""
    log = [x for x in kv_get("radio_log", []) or [] if x["id"] == s["id"] and x["ok"] and x["kind"] == "listen" and x["secs"] >= 30][-5:]
    if log:
        return round(sum(x["wire"] for x in log) / RADIO_WIRE * 8 / sum(x["secs"] + RADIO_BURST for x in log) / 1000, 1), "measured"
    if s.get("tested"):
        return s["tested"], "tested"
    return (s["kbps"], "listed") if s.get("kbps") else (64, "guess")


def radio_bytes(kbps, minutes):
    """Bytes on the wire for one listen."""
    return int(kbps * 125 * (minutes * 60 + RADIO_LEAD + RADIO_BURST) * RADIO_WIRE) + TCP_BYTES + TLS_BYTES


def radio_listens(s):
    """Listens a month."""
    return len(s.get("times") or []) * (21.7 if s.get("days") == "week" else 30.4)


def radio_month_mb(cfg=None):
    return sum(radio_bytes(radio_kbps(s)[0], s.get("minutes", 5)) * radio_listens(s) for s in (cfg or radio_cfg())["stations"]) / 1e6


def radio_used():
    """(megabytes this month, minutes of listening today), from what was really moved."""
    now = datetime.now(TZ)
    month, today = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp(), now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    log = kv_get("radio_log", []) or []
    return sum(x["wire"] for x in log if x["t"] >= month) / 1e6, sum(x["secs"] for x in log if x["t"] >= today and x["kind"] == "listen") / 60


def radio_block(s, minutes):
    """Why a listen may not start, or None. It counts its own cost, so no listen ends past a limit."""
    from piquet.scheduler import pulls_paused  # imported when called: defined later
    from piquet.settings import budget_blocks  # imported when called: defined later
    if standby() or pulls_paused() or BW["block"] or host_strain():
        return "Paused"
    why = budget_blocks(manual=False)
    if why:
        return why
    if not speech_engine():
        return "No speech engine"
    cfg, (month, today) = radio_cfg(), radio_used()
    # What is being listened to now counts too, or two at once could both pass.
    busy = [x for x in cfg["stations"] if x["id"] in RADIO_LIVE and x["id"] != s["id"]]
    month += sum(radio_bytes(radio_kbps(x)[0], x.get("minutes", 5)) for x in busy) / 1e6
    today += sum(x.get("minutes", 5) for x in busy)
    if month + radio_bytes(radio_kbps(s)[0], minutes) / 1e6 > cfg["month_mb"]:
        return f"Monthly radio limit: {month:.0f} of {cfg['month_mb']} MB used"
    if today + minutes > cfg["day_minutes"]:
        return f"Daily radio limit: {today:.0f} of {cfg['day_minutes']} minutes used"
    return None


def radio_read(url, secs, cap, path=None):
    """Read a stream for secs or cap bytes, stopping at once for a data cap or Stop. (bytes, seconds)."""
    t0, got = time.time(), 0
    f = open(path, "wb") if path else None
    try:
        with counted_as("radio"), open_url(url, 20) as r:
            if (r.headers.get("Content-Type") or "").startswith(("text/", "application/json")):
                raise ValueError("Not an audio stream")
            while time.time() - t0 < secs and got < cap:
                if BW["block"]:
                    raise DataCapReached(f"Data cap reached: {BW['why']}")
                if standby():
                    raise PullStopped("Stopped by you")
                piece = r.read(8192)
                if not piece:
                    break
                got += len(piece)
                if f:
                    f.write(piece)
    finally:
        if f:
            f.close()
        with counted_as("radio"):
            # The meter's framing is for pages. A slow stream sends many small packets.
            meter(int(got * (RADIO_WIRE - FRAMING)), None)
    return got, time.time() - t0


def radio_test(s):
    """Measure a station's true rate: 15 seconds, the opening burst left out. About 200 KB."""
    t0, got, marks = time.time(), 0, {}
    with counted_as("radio"), open_url(s["url"], 20) as r:
        while time.time() - t0 < 15:
            piece = r.read(4096)
            if not piece:
                break
            got += len(piece)
            if "a" not in marks and time.time() - t0 >= 6:
                marks["a"] = (got, time.time())
    if "a" not in marks or got <= marks["a"][0]:
        raise ValueError("The stream stopped")
    kbps = round((got - marks["a"][0]) * 8 / (time.time() - marks["a"][1]) / 1000, 1)
    radio_log_add(s["id"], got * RADIO_WIRE, time.time() - t0, "test")
    return kbps


def radio_listen(s, minutes=None):
    """One listen: read the stream, note what it cost, and queue the audio for the speech engine."""
    minutes = minutes or s.get("minutes", 5)
    with RADIO_LOCK:
        if s["id"] in RADIO_LIVE or len(RADIO_LIVE) >= RADIO_MAX_AT_ONCE:
            return "Already listening"
        RADIO_LIVE[s["id"]] = time.time()
    why = radio_block(s, minutes)
    if why:
        RADIO_LIVE.pop(s["id"], None)
        radio_log_add(s["id"], 0, 0, "skip", False, why)
        return why
    eid = hashlib.sha1(f"{s['id']}{time.time()}".encode()).hexdigest()[:12]
    os.makedirs(SHOW_TMP, exist_ok=True)
    path = os.path.join(SHOW_TMP, eid + ".radio")
    kbps = max(radio_kbps(s)[0], 16)
    # A station whose rate rose never takes more than half again what its cost said.
    cap = radio_bytes(kbps, minutes) / RADIO_WIRE * 1.5
    try:
        got, secs = radio_read(s["url"], minutes * 60 + RADIO_LEAD, cap, path)
    except Exception as e:
        if os.path.exists(path):
            got = os.path.getsize(path)
            os.remove(path)
        else:
            got = 0
        radio_log_add(s["id"], got * RADIO_WIRE, 0, "listen", False, str(e))
        return str(e)[:120]
    finally:
        RADIO_LIVE.pop(s["id"], None)
    radio_log_add(s["id"], got * RADIO_WIRE + TCP_BYTES + TLS_BYTES, secs, "listen")
    now = datetime.now(TZ)
    with SHOW_LOCK:
        eps = kv_get("show_eps", []) or []
        kv_set("show_eps", [{"id": eid, "show": s["id"], "name": s["name"], "title": f"{s['name']}, {now:%d %b %H:%M}", "ts": time.time(),
                             "url": s.get("homepage") or "https://www.radio-browser.info/", "video": "", "audio": "", "file": path, "dur": int(secs),
                             "tier": 2, "fine": True, "radio": True, "status": "queued", "points": []}] + eps)
    SHOW_WAKE.set()
    return None


def radio_due(now=None):
    """Stations whose listening time has come. Each starts ahead of the clock, since a stream runs behind it."""
    now = now or datetime.now(TZ)
    done = kv_get("radio_slots", {}) or {}
    out = []
    for s in radio_cfg()["stations"]:
        if s.get("days") == "week" and now.weekday() > 4:
            continue
        for hhmm in s.get("times") or []:
            slot = now.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0).timestamp() - RADIO_LEAD
            if slot <= now.timestamp() < slot + 90 and slot > done.get(s["id"], 0):
                out.append((s, slot))
    return out


def radio_worker():
    while True:
        db_close_thread()
        time.sleep(10)
        try:
            for s, slot in radio_due():
                kv_set("radio_slots", dict(kv_get("radio_slots", {}) or {}, **{s["id"]: slot}))
                threading.Thread(target=radio_listen, args=(s,), daemon=True, name="radio").start()
        except Exception as e:
            log(f"radio: {e}")


def radio_save(b):
    """Keep the reader's stations and limits. Only rows from the directory can be picked, so a station's
    address never comes from the page."""
    from piquet.reports import as_int  # imported when called: defined later
    found = {r["id"]: r for r in (kv_get("radio_found") or {}).get("rows", [])}
    cur = radio_cfg()
    old = {s["id"]: s for s in cur["stations"]}
    out = []
    for x in b.get("stations") or []:
        base = found.get(x.get("id")) or old.get(x.get("id"))
        if not base:
            continue
        out.append(dict(base, tested=(old.get(base["id"]) or {}).get("tested"), times=show_times(",".join(x.get("times") or [])) or ["07:00"],
                        minutes=max(1, min(30, as_int(x.get("minutes"), 5))), days="week" if x.get("days") == "week" else "all"))
    cfg = {"stations": out, "month_mb": max(0, min(100000, as_int(b.get("month_mb"), cur["month_mb"]))),
           "day_minutes": max(0, min(1440, as_int(b.get("day_minutes"), cur["day_minutes"])))}
    kv_set("radio", cfg)
    REG.load()
    return cfg


def radio_view():
    cfg, (month, today) = radio_cfg(), radio_used()
    found = kv_get("radio_found") or {}
    log_ = kv_get("radio_log", []) or []
    picks = []
    for s in cfg["stations"]:
        kbps, basis = radio_kbps(s)
        one = radio_bytes(kbps, s.get("minutes", 5))
        mine = [x for x in log_ if x["id"] == s["id"]]
        picks.append(dict(s, rate=kbps, basis=basis, listen_mb=round(one / 1e6, 2), month_mb=round(one * radio_listens(s) / 1e6, 1), live=s["id"] in RADIO_LIVE,
                          used_mb=round(sum(x["wire"] for x in mine) / 1e6, 1), last=mine[-1] if mine else None))
    return {"engine": bool(speech_engine()), "rows": found.get("rows", []), "at": found.get("at"), "place": found.get("place", ""), "km": found.get("km"),
            "stations": picks, "month_mb": cfg["month_mb"], "day_minutes": cfg["day_minutes"], "plan_mb": round(radio_month_mb(cfg), 1),
            "used_mb": round(month, 1), "used_minutes": round(today, 1), "wire": RADIO_WIRE, "lead": RADIO_LEAD, "burst": RADIO_BURST,
            "listens": spoken_marks([{k: e.get(k) for k in ("name", "title", "ts", "status", "error", "points")} for e in (kv_get("show_eps", []) or []) if e.get("radio")][:12])}


# What this file adds, for `from piquet.spoken import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
