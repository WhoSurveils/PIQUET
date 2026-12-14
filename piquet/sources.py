"""Where the news comes from: the registry of every outlet Piquet reads, sitemaps and the links inside pages,
the reader's own sources, the social accounts they follow, site feeds (RSS, Atom, RDF), GDELT's files and
search, and topics the reader watches.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import csv, gzip, hashlib, html, io, json, math, os, random, re, sqlite3, threading, time, zipfile, queue
from xml.etree import ElementTree as ET
from piquet.core import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ source registry: every outlet Piquet reads
# Every outlet Piquet reads, from sources.txt and the reader's own lists, by name and by domain. The
# outlets it never reads (BLOCK) are in piquet/core.py.

def outlet_owners():
    """{outlet name: {owner, cite}} from outlets.json (this Piquet's own copy when it has one): who owns each outlet
    and the page that says so."""
    try:
        with open(fact_path("outlets.json"), encoding="utf-8") as f:
            return {o["name"]: o for o in json.load(f).get("outlets") or [] if o.get("name")}
    except (OSError, ValueError, KeyError) as e:
        log(f"outlets.json: {e}")
        return {}

class Registry:
    def __init__(self):
        self.by_name, self.by_domain = {}, {}

    def add(self, s):
        self.by_name[s["name"]] = s
        for d in s.get("domains", []):
            self.by_domain.setdefault(d, s)

    def load(self):
        from piquet.notify import focus_sources  # imported when called: defined later
        from piquet.politics import interest_sources, lean_domains, pol_sources  # imported when called: defined later
        from piquet.spoken import SHOW_TIER, radio_cfg, show_list  # imported when called: defined later
        self.by_name, self.by_domain = {}, {}
        owners = outlet_owners()
        for s in CFG["sources"]:
            if s.get("enabled", True):
                s = dict(s)
                s.setdefault("tier", 1)
                o = owners.get(s["name"]) or {}
                s.setdefault("owner", o.get("owner") or "unlisted")
                s.setdefault("owner_cite", o.get("cite") or {})
                self.add(s)
        path = os.path.join(ROOT, "sources.txt")
        if os.path.exists(path):
            for line in open(path, encoding="utf-8"):
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                p = [x.strip() for x in line.split("|")] + ["", "", ""]
                d = p[0].lower().removeprefix("https://").removeprefix("http://")
                d = d.removeprefix("www.").strip("/")
                # "site.com/english" crawls that section only, starting from that page.
                d, _, sub = d.partition("/")
                if not d or self.for_host(d):
                    continue
                s = {"name": p[1] or d, "country": p[2] or guess_cc(d),
                     "owner": p[3] or "unlisted", "domains": [d], "tier": 1,
                     "auto": True, "max_articles": CFG.get("auto_max_articles", 15)}
                if sub:
                    s["seeds"] = [f"https://{d}/{sub}"]
                    s["include"] = "/" + re.escape(sub) + "/"
                self.add(s)
        try:
            rows = db().execute("SELECT domain FROM candidates WHERE status='tier2'").fetchall()
        except sqlite3.Error:
            rows = []
        for (d,) in rows:
            if not self.for_host(d):
                self.add({"name": d, "country": guess_cc(d), "owner": "unlisted",
                          "domains": [d], "seeds": [f"https://{d}/"], "tier": 2,
                          "max_articles": CFG.get("tier2_max_articles", 10)})
        try:
            local = (kv_get("profile", {}) or {}).get("local_sources", [])
        except sqlite3.Error:
            local = []
        for u in local:
            u = u.strip()
            if not u.startswith("http"):
                u = "https://" + u
            d = host_of(u)
            if d and not self.for_host(d):
                # City, county and police newsrooms the reader added. Any link on the site counts.
                self.add({"name": d, "country": "US", "owner": "government (local)", "domains": [d],
                          "seeds": [u], "tier": 1, "max_articles": 12, "local": True})
        try:
            mine = kv_get("my_sources", []) or []
        except sqlite3.Error:
            mine = []
        for m in mine:
            s = my_source(m)
            if s and not self.for_host(s["domains"][0]):
                self.add(s)
            elif s:
                # Already a known source: keep it, and mark it as one the reader picked.
                k = self.for_host(s["domains"][0])
                k.update(mine=True, label=s["label"])
        try:
            extra, desks = pol_sources()
        except sqlite3.Error:
            extra, desks = [], {}
        for ps in extra:
            k = self.for_host(ps["domains"][0])
            if k:
                k.update(feeds=ps["feeds"], politics=ps["politics"])
            else:
                self.add(ps)
        for d, urls in desks.items():
            k = self.for_host(d)
            if k:
                k["feeds"] = urls + [u for u in k.get("feeds") or [] if u not in urls]
                k["politics"] = "national"
        try:
            picks = interest_sources()
        except sqlite3.Error:
            picks = []
        for x in picks:
            d = x["domains"][0]
            # A subdomain outlet (Pro Football Talk on nbcsports.com) is its own source, not its parent's.
            k = self.by_domain.get(d) or (self.for_host(d) if d == base_domain(d) else None)
            if k:
                k["tags"] = sorted(set(k.get("tags") or []) | set(x["tags"]))
                k.setdefault("interest", x["interest"])
                if x.get("lean"):
                    k.setdefault("lean", x["lean"])
                if x.get("feeds") and not k.get("feeds"):
                    k["feeds"] = x["feeds"]
                if x.get("chrome"):
                    k["chrome"] = True
            else:
                self.add(x)
        try:
            own = focus_sources()
        except sqlite3.Error:
            own = []
        for x in own:
            # An outlet the shared crawl already reads stays shared; only new ones are read for the dossiers alone.
            d = x["domains"][0]
            if not (self.by_domain.get(d) or (self.for_host(d) if d == base_domain(d) else None)):
                self.add(x)
        for d, ln in lean_domains().items():
            k = self.by_domain.get(d) or (self.for_host(d) if d == base_domain(d) else None)
            if k:
                k.setdefault("lean", ln)
        for d, urls in CFG.get("feeds", {}).items():
            s = self.by_domain.get(d) or self.for_host(d)
            if s and (isinstance(urls, list) or urls is False):
                s["feeds"] = urls
        self.by_name[WIRE] = {"name": WIRE, "country": "US", "owner": "independent",
                              "domains": [], "tier": 1, "special": "wire"}
        for s in [x for x in show_list() if not x.get("info")]:
            self.by_name.setdefault(s["name"], {"name": s["name"], "owner": "independent", "domains": [],
                                                "tier": SHOW_TIER, "special": "show"})
        # A station reports, so its one story stands. A show's voice only ever joins an event.
        for s in radio_cfg()["stations"]:
            self.by_name.setdefault(s["name"], {"name": s["name"], "owner": "independent", "domains": [], "tier": 2, "special": "show"})
        try:
            off = set(kv_get("sources_off", []) or [])
        except sqlite3.Error:
            off = set()
        for name in off & set(self.by_name):
            self.by_name[name]["off"] = True
        return self

    def mine(self):
        return {n for n, s in self.by_name.items() if s.get("mine")}

    def for_host(self, host):
        parts = host.split(".")
        for i in range(len(parts) - 1):
            s = self.by_domain.get(".".join(parts[i:]))
            if s:
                return s
        return None

    def meta(self, name):
        s = self.by_name.get(name)
        if s:
            return s
        return {"name": name, "country": guess_cc(name), "owner": "unlisted",
                "domains": [name], "tier": 3}

    def tier(self, t):
        return [s for s in self.by_name.values() if s.get("tier") == t and not s.get("special")]
REG = Registry()
SECTION_WORDS = set("""world news international politics us national nation business economy
markets money defense defence military security crime justice courts religion faith
middle-east europe asia africa americas latin-america asia-pacific latest breaking region
regional government conflict war local state china russia ukraine""".split())
def discover_seeds(src):
    d = src["domains"][0]
    cache = kv_get("seeds:" + d)
    if cache and time.time() - cache["ts"] < 7 * 86400:
        return cache["seeds"]
    home = f"https://{d}/"
    seeds = [home]
    try:
        final, text = fetch(home)
        seen = set()
        for href, _ in parse(text).links:
            u = canon(join(final, href))
            if host_of(u) != host_of(final) or u in seen or is_article(u, src) or BAD_PATH.search(urlparse(u).path) \
                    or re.search(r"/(contact|about)[\w-]*(/|$)", u):
                continue
            seen.add(u)
            segs = [s for s in urlparse(u).path.lower().split("/") if s]
            if 1 <= len(segs) <= 2 and any(w in SECTION_WORDS for w in segs[-1].split("-") + [segs[-1]]):
                seeds.append(u)
            if len(seeds) >= CFG.get("auto_seed_limit", 4):
                break
    except Exception:
        pass
    kv_set("seeds:" + d, {"ts": time.time(), "seeds": seeds})
    return seeds
# ================================================================ sitemaps and embedded links

def fetch_xml(url):
    _, raw, _ = fetch_bytes(url, limit=20_000_000)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def find_sitemaps(src):
    """News sitemaps the site publishes for search engines. Cached for a week."""
    d = src["domains"][0]
    cache = kv_get("sitemaps:" + d)
    if cache and time.time() - cache["ts"] < 7 * 86400:
        return cache["urls"]
    hosts = [d] if base_domain(d) != d else [f"www.{d}", d]
    found = []
    for h in hosts:
        try:
            _, txt = fetch(f"https://{h}/robots.txt")
            sm = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", txt)
            found = [u for u in sm if "news" in u.lower()] or []
            if found:
                break
        except Exception:
            continue
    if not found:
        for h in hosts[:1]:
            for p in ("/news-sitemap.xml", "/sitemap_news.xml", "/googlenews.xml", "/sitemap-news.xml"):
                try:
                    if "<loc>" in fetch_xml(f"https://{h}{p}"):
                        found = [f"https://{h}{p}"]
                        break
                except Exception:
                    continue
    kv_set("sitemaps:" + d, {"ts": time.time(), "urls": found[:3]})
    return found[:3]


def _tag(block, name):
    m = re.search(rf"<{name}[^>]*>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</{name}>", block, re.S)
    return html.unescape(m.group(1).strip()) if m else ""


def sitemap_entries(src, max_age):
    """Headline, time and link for each recent article in the site's news sitemap."""
    out, seen_u = [], set()

    def read(url, depth):
        try:
            text = fetch_xml(url)
        except Exception:
            return
        if "<sitemapindex" in text and depth < 1:
            kids = re.findall(r"<sitemap>(.*?)</sitemap>", text, re.S)
            kids.sort(key=lambda k: _tag(k, "lastmod"), reverse=True)
            for k in kids[:2]:
                read(_tag(k, "loc"), depth + 1)
            return
        for b in re.findall(r"<url>(.*?)</url>", text, re.S):
            loc = _tag(b, "loc")
            ts = parse_dt(_tag(b, "news:publication_date") or _tag(b, "lastmod"))
            if not loc or loc in seen_u or (ts and ts < max_age):
                continue
            seen_u.add(loc)
            out.append({"url": loc, "title": clean(_tag(b, "news:title")), "ts": ts})

    for sm in find_sitemaps(src):
        read(sm, 0)
    out.sort(key=lambda e: e["ts"] or 0, reverse=True)
    return out[:200]


JSON_URL = re.compile(r"""https?://[^\s"'<>\\)]+|"(?:url|href|link|path|canonical_url|permalink)"\s*:\s*"(/[^"]+)\"""")


def page_links(pg, text):
    """Anchors from the HTML. Pages that build their links in JavaScript keep them in
    embedded JSON, so add any URLs found there when the anchors are thin."""
    if len(pg.links) >= 30:
        return pg.links
    extra = []
    for m in JSON_URL.finditer(text.replace("\\/", "/")):
        extra.append((m.group(1) or m.group(0), ""))
    return pg.links + extra


# ================================================================ crawling

# ================================================================ the reader's own sources

MY_LABELS = ["Alternative", "Religious", "Political", "Sports", "Local", "Business", "Other"]
MY_SOURCES_MAX = 5000   # sites of the reader's own: a guard against a runaway import, not a limit to meet


def source_kind(url):
    """What a link is, for Add a source: a social account Piquet can follow ("social", or an "error" saying why it
    cannot be read), else a website or feed ("site")."""
    try:
        return {"kind": "social"} if social_feed(url) else {"kind": "site"}
    except ValueError as e:
        return {"kind": "social", "error": str(e)}
    except Exception:
        return {"kind": "site"}


def my_source(m):
    """A site the reader added in Settings, as a source record."""
    u = (m.get("url") or "").strip()
    if not u:
        return None
    if not u.startswith("http"):
        u = "https://" + u
    d = host_of(u)
    # The crawl's own block list is for what it finds by itself; a site the reader adds is read as asked.
    # Only the home network stays out, so no source can point Piquet at a router or a printer.
    if not d or "." not in d or private_host(d):
        return None
    s = {"name": (m.get("name") or "").strip()[:60] or d, "country": m.get("country") or guess_cc(d) or "US",
         "owner": (m.get("label") or "Other").lower(), "domains": [d], "seeds": [u], "tier": 1,
         "max_articles": 10, "mine": True, "label": m.get("label") or "Other"}
    if m.get("feed"):
        s["feeds"] = [m["feed"]]
    return s


def test_source(url, feed=""):
    """Before a site is added: find its feed and read its latest headlines, so the reader sees it works."""
    try:
        social = social_feed(url)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception:
        social = None
    if social:
        return {"ok": False, "error": f"That is a {social[0]} account. Follow it on the Social page instead."}
    s = my_source({"url": url, "feed": feed})
    if not s:
        return {"ok": False, "error": "That does not look like a public web address."}
    out = {"ok": False, "domain": s["domains"][0], "feeds": [], "headlines": [], "how": ""}
    kv_set("feeds:" + s["domains"][0], None)
    try:
        feeds = find_feeds(s)
    except Exception:
        feeds = []
    for fu in feeds:
        try:
            _, raw, _ = fetch_bytes(fu, 8_000_000)
            items = sorted(parse_feed(raw), key=lambda e: -(e["ts"] or 0))
        except Exception as e:
            out["error"] = f"Feed {fu}: {e}"[:200]
            continue
        if items:
            out.update(ok=True, how="feed", feeds=[fu], headlines=[
                {"title": e["title"], "url": e["url"], "ts": e["ts"]} for e in items[:5]])
            if items[0]["ts"] and items[0]["ts"] < time.time() - 7 * 86400:
                out["warn"] = "Its feed has nothing from the last week. Piquet will read its pages instead."
            return out
    try:
        final, text = fetch(s["seeds"][0])
        if is_challenge(text):
            raise ValueError("the site serves a bot check to plain requests")
        links = [canon(join(final, h)) for h, _ in page_links(parse(text), text)]
        arts = [u for u in dict.fromkeys(links) if is_article(u, s)]
        if arts:
            out.update(ok=True, how="pages", headlines=[{"title": "", "url": u, "ts": None} for u in arts[:5]])
            out["warn"] = "No feed found, so Piquet will read its pages. That uses more data and can be blocked."
        else:
            out["error"] = "The page loaded but has no article links Piquet can see. Try the site's news or latest page."
    except Exception as e:
        out["error"] = f"Could not open it: {e}"[:200]
    return out


# ================================================================ social accounts
# Public accounts the reader follows: Reddit, Bluesky, Mastodon, YouTube and Telegram. Their
# posts go on the Social page, not into the news picture, since a post is not reporting.
# X, Facebook, Instagram, Threads, TikTok and Truth Social give nothing without a login.

SOCIAL_CLOSED = {"instagram.com": "Instagram", "tiktok.com": "TikTok", "truthsocial.com": "Truth Social",
                 "linkedin.com": "LinkedIn"}
# Read by opening the public profile in headless Chrome, logged out. They show only part of an
# account there: X a handful of recent posts, Threads about ten, Facebook pages the newest one.
SOCIAL_CHROME = {"x.com": "X", "twitter.com": "X", "threads.net": "Threads", "threads.com": "Threads",
                 "facebook.com": "Facebook", "fb.com": "Facebook"}
REDDIT_MAX, REDDIT_GAP = 8, 3 * 3600
CHROME_SOCIAL_MAX, CHROME_SOCIAL_GAP = 10, 6 * 3600


def social_feed(url):
    """(platform, handle, feed URL) for a profile or channel link, or raises ValueError saying why not."""
    u = url.strip()
    if not u.startswith("http"):
        u = "https://" + u
    pr = urlparse(u)
    h, path = host_of(u), pr.path.rstrip("/")
    for d, name in SOCIAL_CLOSED.items():
        if h == d or h.endswith("." + d):
            raise ValueError(f"{name} shows posts only to logged-in users and blocks automated browsers, so "
                             "Piquet cannot read it. News coverage of what they post still shows up in the picture.")
    for d, name in SOCIAL_CHROME.items():
        if h == d or h.endswith("." + d):
            if not browser_bin():
                raise ValueError(f"{name} can only be read through Chrome, and Chrome is not installed here.")
            seg = [x for x in path.split("/") if x]
            if name == "Threads":
                if not seg or not seg[0].startswith("@"):
                    raise ValueError("Use a profile link, like threads.com/@zuck.")
                return name, seg[0], f"https://www.threads.com/{seg[0]}"
            if name == "X":
                if len(seg) != 1 or seg[0].lower() in ("home", "search", "explore", "i", "settings", "notifications"):
                    raise ValueError("Use a profile link, like x.com/elonmusk.")
                return name, "@" + seg[0], f"https://x.com/{seg[0]}"
            if pr.path.startswith("/profile.php"):
                pid = parse_qs(pr.query).get("id", [""])[0]
                if not pid.isdigit():
                    raise ValueError("Use the page's link, like facebook.com/FoxNews.")
                return name, pid, f"https://www.facebook.com/profile.php?id={pid}"
            if len(seg) != 1:
                raise ValueError("Use the page's link, like facebook.com/FoxNews.")
            return name, seg[0], f"https://www.facebook.com/{seg[0]}"
    if h.endswith("reddit.com"):
        m = re.match(r"/(r|u|user)/([\w-]+)", path)
        if not m:
            raise ValueError("Use a subreddit or user link, like reddit.com/r/news.")
        kind, name = m.groups()
        if kind == "r":
            return "Reddit", "r/" + name, f"https://www.reddit.com/r/{name}/.rss"
        return "Reddit", "u/" + name, f"https://www.reddit.com/user/{name}/submitted/.rss"
    if h == "bsky.app":
        m = re.match(r"/profile/([^/]+)", path)
        if not m:
            raise ValueError("Use a profile link, like bsky.app/profile/apnews.com.")
        return "Bluesky", "@" + m.group(1), f"https://bsky.app/profile/{m.group(1)}/rss"
    if h in ("youtube.com", "m.youtube.com"):
        m = re.match(r"/channel/(UC[\w-]{20,})", path)
        if m:
            return "YouTube", m.group(1), f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}"
        if not re.match(r"/(@[\w.-]+|c/[\w.-]+|user/[\w.-]+)$", path):
            raise ValueError("Use a channel link, like youtube.com/@economist.")
        try:
            _, text = fetch(f"https://www.youtube.com{path}")
        except HTTPError as e:
            if e.code == 404:
                raise ValueError(f"No YouTube channel at youtube.com{path}. Check the handle on the channel's page.")
            raise
        # The page's own feed link first: a bare channelId can belong to a channel it features.
        m = re.search(r"channel_id=(UC[\w-]{20,})", text) or re.search(r'"externalId":"(UC[\w-]{20,})"', text) \
            or re.search(r'"channelId":"(UC[\w-]{20,})"', text)
        if not m:
            raise ValueError("Could not find that channel's ID on its page.")
        return "YouTube", path.strip("/"), f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}"
    if h in ("t.me", "telegram.me"):
        m = re.match(r"/(?:s/)?([A-Za-z][\w]{3,})", path)
        if not m:
            raise ValueError("Use a public channel link, like t.me/durov.")
        return "Telegram", m.group(1), f"https://t.me/s/{m.group(1)}"
    m = re.match(r"/@([\w.]+)$", path)
    if m:
        # Mastodon and other fediverse servers publish every account's posts as RSS.
        return "Mastodon", f"@{m.group(1)}@{h}", f"https://{pr.netloc}/@{m.group(1)}.rss"
    return None


def vis_lines(h):
    """The visible text of a piece of page, one line per block, without scripts or styles."""
    # A slice cut in the middle of a tag starts with the rest of that tag. Drop it.
    i, j = h.find(">"), h.find("<")
    if i != -1 and (j == -1 or i < j):
        h = h[i + 1:]
    k = h.rfind("<")
    if k != -1 and ">" not in h[k:]:
        h = h[:k]
    h = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", h)
    return [x for x in (clean(html.unescape(t)) for t in re.split(r"<[^>]+>", h)) if x]


X_TIME = re.compile(r"^(\d+[smhd]|[A-Z][a-z]{2} \d{1,2}(, \d{4})?)$")


def tidy_post(parts):
    t = " ".join(parts)
    t = re.sub(r"\s+([:,.!?;)])", r"\1", t)
    return re.sub(r"([@#(]) ", r"\1", t).strip()


def x_posts(text, handle):
    """Posts on a logged-out X profile. The time is read from the post's ID."""
    h = handle.lstrip("@")
    ids = list(dict.fromkeys(re.findall(r'href="/' + re.escape(h) + r'/status/(\d+)"', text, re.I)))
    marks = [text.lower().find(f'/{h.lower()}/status/{i}"') for i in ids]
    out = []
    for i, (a, b) in zip(ids, zip(marks, marks[1:] + [len(text)])):
        lines = vis_lines(text[a:min(b, a + 15000)])
        t0 = next((k for k, x in enumerate(lines) if X_TIME.match(x)), None)
        if t0 is None:
            continue
        body, quoted, k = [], "", t0 + 1
        while k < len(lines):
            if k + 2 < len(lines) and lines[k + 1].startswith("@") and X_TIME.match(lines[k + 2]):
                quoted = lines[k]
                break
            if not re.fullmatch(r"[\d.,]+[KMB]?|Show more|Quote|Translate post", lines[k]):
                body.append(lines[k])
            k += 1
        txt = tidy_post(body) + (f" [quoting {quoted}]" if quoted else "")
        if txt:
            out.append({"url": f"https://x.com/{h}/status/{i}", "title": txt[:140], "descr": txt[:1500],
                        "ts": ((int(i) >> 22) + 1288834974657) / 1000, "body": ""})
    return out


def threads_posts(text, handle):
    h = handle.lstrip("@")
    ids = list(dict.fromkeys(re.findall(r'href="/@' + re.escape(h) + r'/post/([\w-]+)"', text)))
    marks = [text.find(f'/@{h}/post/{i}"') for i in ids]
    out = []
    # The last post runs into the login banner at the foot of the page, so its slice is capped.
    for i, (a, b) in zip(ids, zip(marks, marks[1:] + [len(text)])):
        seg = text[a:min(b, a + 15000)]
        when = re.search(r'<time[^>]*datetime="([^"]+)"', seg)
        lines = [x for x in vis_lines(seg) if x not in (h, "Translate", "·", "Author", "Like", "Reply", "Repost", "Share")
                 and not re.fullmatch(r"[\d.,]+[KMB]?|\d{2}/\d{2}/\d{2}|\d+[smhdw]", x)
                 and not re.match(r"Log in to see more|Log in or sign up|Continue with Instagram|Say more", x)
                 and "Continue with Instagram" not in x]
        foot = next((k for k, x in enumerate(lines) if x == "Log in" or x.startswith("©")), len(lines))
        txt = tidy_post(lines[:foot])
        if txt and when:
            out.append({"url": f"https://www.threads.com/@{h}/post/{i}", "title": txt[:140], "descr": txt[:1500],
                        "ts": parse_dt(when.group(1)), "body": ""})
    return out


def facebook_posts(text, url):
    """The post or two Facebook shows a logged-out visitor. No link or time comes with them, so
    each is keyed by its text and dated when Piquet first saw it."""
    out = []
    for m in re.finditer(r'data-ad-preview="message"', text):
        lines = vis_lines(text[m.end():m.end() + 6000])
        stop = next((k for k, x in enumerate(lines) if x in ("See more", "All reactions:", "Like")), len(lines))
        txt = tidy_post(lines[:stop]).rstrip(".… ")
        if len(txt) > 15:
            key = hashlib.sha1(txt.encode()).hexdigest()[:12]
            out.append({"url": f"{url}#post-{key}", "title": txt[:140], "descr": txt[:1500], "ts": time.time(), "body": ""})
    return out


def chrome_social(a):
    text = browser_fetch(a["feed"], 12000)
    if not text:
        raise ValueError(f"{a['platform']} blocked Chrome or did not load in time")
    if a["platform"] == "X":
        return x_posts(text, a["handle"])
    if a["platform"] == "Threads":
        return threads_posts(text, a["handle"])
    return facebook_posts(text, a["feed"])


def telegram_posts(url):
    """Posts from a public channel's web preview, t.me/s/name."""
    _, text = fetch(url)
    out = []
    for blk in re.split(r'(?=<div class="tgme_widget_message_wrap)', text)[1:]:
        post = re.search(r'data-post="([^"]+)"', blk)
        when = re.search(r'<time[^>]+datetime="([^"]+)"', blk)
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        if not post or not when:
            continue
        txt = html_text(body.group(1)) if body else "(photo or video)"
        out.append({"url": "https://t.me/" + post.group(1), "title": txt[:140], "descr": txt[:1500],
                    "ts": parse_dt(when.group(1)), "body": ""})
    return out


def social_items(a):
    """Latest posts for one account, newest first."""
    if a["platform"] in ("X", "Threads", "Facebook"):
        items = chrome_social(a)
    elif a["platform"] == "Telegram":
        items = telegram_posts(a["feed"])
    else:
        _, raw, _ = fetch_bytes(a["feed"], 4_000_000)
        items = parse_feed(raw)
    return sorted(items, key=lambda e: -(e["ts"] or 0))


def store_posts(a, items, posts, now):
    """Add an account's new posts to `posts`. Returns the ones that were new."""
    new = []
    for e in items[:30]:
        if e["url"] in posts or not e["ts"] or not str(e["url"]).lower().startswith(("http://", "https://")):
            continue
        posts[e["url"]] = {"url": e["url"], "account": a["handle"], "name": a.get("name") or a["handle"],
                           "platform": a["platform"], "ts": e["ts"], "title": e["title"],
                           "text": (e["descr"] or e["body"] or "")[:1500]}
        new.append(posts[e["url"]])
    return new


def keep_posts(posts, now):
    """Two weeks of posts, plus each account's latest 20 however old, so a quiet account still shows."""
    rows = sorted(posts.values(), key=lambda p: -p["ts"])
    per = Counter()
    out = []
    for p in rows:
        per[p["account"]] += 1
        if p["ts"] >= now - 14 * 86400 or per[p["account"]] <= 20:
            out.append(p)
    return out[:3000]


def social_cycle():
    """Read every account due for a look. Reddit is read at most every 3 hours per subreddit,
    and backs off for 6 hours when it says too many requests."""
    from piquet.notify import send_push  # imported when called: defined later
    accts = kv_get("social", []) or []
    if not accts:
        return 0
    posts = {x["url"]: x for x in kv_get("social_posts", []) or []}
    state = kv_get("social_state", {}) or {}
    now, new, alerts = time.time(), 0, []
    for a in accts:
        st = state.get(a["feed"], {})
        if a["platform"] == "Reddit" and now - st.get("at", 0) < REDDIT_GAP:
            continue
        if a["platform"] in ("X", "Threads", "Facebook") and now - st.get("at", 0) < CHROME_SOCIAL_GAP:
            continue
        if now < st.get("until", 0):
            continue
        try:
            items = social_items(a)
            st = {"at": now, "n": len(items), "error": ""}
        except HTTPError as e:
            st = {"at": now, "error": f"HTTP {e.code}", "until": now + (6 * 3600 if e.code == 429 else 3600)}
            items = []
        except Exception as e:
            chrome = a["platform"] in ("X", "Threads", "Facebook")
            st = {"at": now, "error": str(e)[:120], "until": now + (CHROME_SOCIAL_GAP if chrome else 3600)}
            items = []
        first = not any(p["account"] == a["handle"] for p in posts.values())
        got = store_posts(a, items, posts, now)
        new += len(got)
        # The first read of an account fills the page without a burst of alerts.
        if a.get("alert") and not first:
            alerts += [p for p in got if now - p["ts"] < 6 * 3600]
        state[a["feed"]] = st
        time.sleep(1)
    kv_set("social_posts", keep_posts(posts, now))
    kv_set("social_state", state)
    if alerts:
        for p in sorted(alerts, key=lambda p: p["ts"])[-5:]:
            try:
                send_push(f"{p['name']} on {p['platform']}", (p["text"] or p["title"])[:1000], p["url"], what="social")
            except Exception as e:
                log(f"social alert: {e}")
    log(f"social: {new} new posts from {len(accts)} accounts")
    return new


def social_view(q):
    from piquet.analysis import _ci  # imported when called: defined later
    posts = kv_get("social_posts", []) or []
    state = kv_get("social_state", {}) or {}
    acct, words = q.get("account", [""])[0], q.get("q", [""])[0].lower().split()
    cut = time.time() - 14 * 86400
    rows = [p for p in posts if (not acct or p["account"] == acct) and (acct or p["ts"] >= cut)
            and all(_ci(w) in _ci(p["title"] + " " + p["text"] + " " + p["name"]) for w in words)]
    accts = [dict(a, n=sum(1 for p in posts if p["account"] == a["handle"]), **{
        k: state.get(a["feed"], {}).get(k) for k in ("at", "error")}) for a in kv_get("social", []) or []]
    from piquet.fingerprints import story_mark  # imported when called: defined later
    # posts telling the same story gathered (each kept), and when each account was last read or failed.
    return {"accounts": accts, "posts": story_mark(rows[:300]), "total": len(rows),
            "failing": sum(1 for a in accts if a.get("error")), "read_at": max((a.get("at") or 0 for a in accts), default=0) or None}


# ================================================================ feeds (RSS, Atom, RDF)
# A site's feed is the cheapest and least blocked way in: one small file lists its latest
# stories, often with the full text, and an unchanged feed costs a single empty reply.

FEED_TAIL = re.compile(r"\s*(The post .{0,200} appeared first on .{0,100}|Continue reading.{0,80}|Read more.{0,40})$", re.I | re.S)


def html_text(h):
    h = re.sub(r"(?is)<(script|style|figure|iframe)\b.*?</\1>", " ", h or "")
    h = re.sub(r"(?i)</p>|<br\s*/?>|</h\d>|</li>", "\n", h)
    return clean(re.sub(r"<[^>]+>", " ", html.unescape(h)) if "<" in h else h)


def feed_time(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return parsedate_to_datetime(s).timestamp()
    except (TypeError, ValueError, IndexError):
        pass
    # Drupal's long form, as Crisis Group writes it: "Friday, October 30, 2026 - 17:15" (taken as UTC).
    m = re.match(r"(?:[A-Za-z]+,\s*)?([A-Za-z]+ \d{1,2}, \d{4})(?:\s*-\s*(\d{1,2}:\d{2}))?$", s)
    if m:
        try:
            return datetime.strptime(m.group(1) + " " + (m.group(2) or "12:00"), "%B %d, %Y %H:%M").replace(tzinfo=UTC).timestamp()
        except ValueError:
            pass
    return parse_dt(s)


def feed_root(raw):
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        # Feeds in the wild carry stray control characters and bare ampersands.
        txt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw.decode("utf-8", "replace"))
        txt = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", txt)
        return ET.fromstring(txt.encode())


def parse_feed(raw):
    """Items of an RSS 2.0, Atom or RDF feed: url, title, ts, descr and body (full text when the feed carries it)."""
    out = []
    for el in feed_root(raw).iter():
        if el.tag.rsplit("}", 1)[-1].lower() not in ("item", "entry"):
            continue
        f = {}
        for ch in el:
            t = ch.tag.rsplit("}", 1)[-1].lower()
            val = "".join(ch.itertext()).strip()
            if t == "link":
                href = ch.get("href")
                if href and ch.get("rel", "alternate") == "alternate":
                    f.setdefault("link", href)
                elif val.startswith("http"):
                    f.setdefault("link", val)
            elif t == "guid" and ch.get("isPermaLink", "true") != "false" and val.startswith("http"):
                f.setdefault("guid", val)
            elif t == "title":
                f["title"] = html_text(val)
            elif t in ("pubdate", "published", "date", "issued", "updated", "modified"):
                f.setdefault("date" if t != "updated" else "updated", val)
            elif t in ("description", "summary"):
                f["descr"] = html_text(val)
            elif t in ("encoded", "content"):
                f["content"] = html_text(val)
        url = (f.get("link") or f.get("guid") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            # A javascript: or data: link would run as Piquet's own page when tapped.
            url = f["guid"] if f.get("guid", "").lower().startswith(("http://", "https://")) else ""
        if not f.get("title") and f.get("descr"):
            # Bluesky and Mastodon posts have no title. The start of the post stands in.
            f["title"] = f["descr"][:140].rsplit(" ", 1)[0] + ("..." if len(f["descr"]) > 140 else "")
        if not url or not f.get("title"):
            continue
        body = f.get("content") or ""
        descr = FEED_TAIL.sub("", f.get("descr") or "")
        if len(body) < 600 and len(descr) >= 600:
            body = descr
        out.append({"url": url.strip(), "title": f["title"][:300], "ts": feed_time(f.get("date") or f.get("updated")),
                     "descr": descr[:600], "body": FEED_TAIL.sub("", body)[:6000] if len(body) >= 600 else ""})
    return out


def fetch_feed(url):
    """(items, changed). Sends the ETag and date from last time, so a feed with nothing new
    answers 304 with no body."""
    ck = kv_get("feedhttp:" + url) or {}
    head = {k: v for k, v in (("If-None-Match", ck.get("etag")), ("If-Modified-Since", ck.get("lm"))) if v}
    try:
        with open_url(url, CFG.get("timeout", 20), head) as r:
            raw = read_body(r, 8_000_000)
            et, lm = r.headers.get("ETag"), r.headers.get("Last-Modified")
    except HTTPError as e:
        if e.code == 304:
            kv_set("feedhttp:" + url, dict(ck, ts=time.time()))
            return [], False
        raise
    items = parse_feed(raw)
    # How many hours the feed reaches back. A feed that spans less than the gap between crawls
    # drops stories before the next one reads it; the fast-feed pull re-reads those in between.
    stamps = [e["ts"] for e in items if e.get("ts")]
    span = (time.time() - min(stamps)) / 3600 if len(stamps) >= 5 else ck.get("span")
    kv_set("feedhttp:" + url, {"etag": et, "lm": lm, "ts": time.time(), "span": span})
    return items, True


FEED_LINK = re.compile(r"<link\b[^>]*type=[\"']application/(?:rss|atom|rdf)\+xml[^>]*>", re.I)


def find_feeds(src):
    """The feeds a source names in config, or the ones its home page advertises, or a feed at
    a usual address. Cached for a week. 'feeds': false in config turns feeds off for a source."""
    if src.get("feeds") is False:
        return []
    if src.get("feeds"):
        return src["feeds"]
    if not src.get("domains"):
        return []
    d = src["domains"][0]
    cache = kv_get("feeds:" + d)
    if cache and time.time() - cache.get("ts", 0) < 7 * 86400:
        return cache["urls"]
    found = []
    try:
        final, text = fetch((src.get("seeds") or [f"https://{d}/"])[0])
        for tag in FEED_LINK.findall(text[:300000]):
            h = re.search(r"href=[\"']([^\"']+)", tag, re.I)
            if h and not re.search(r"comment", tag, re.I):
                u = join(final, html.unescape(h.group(1)))
                if base_domain(host_of(u)) == base_domain(d) or "feed" in host_of(u):
                    found.append(u)
    except Exception:
        pass
    if not found:
        for path in ("/feed/", "/rss.xml", "/feed.xml", "/rss"):
            try:
                _, raw, _ = fetch_bytes(f"https://{d}{path}", 3_000_000)
                if len(parse_feed(raw)) >= 3:
                    found.append(f"https://{d}{path}")
                    break
            except Exception:
                continue
    found = list(dict.fromkeys(found))[:2]
    kv_set("feeds:" + d, {"ts": time.time(), "urls": found})
    return found


def feed_article(e, src, full=True):
    """An article straight from a feed item. full: the feed carried the text, so no page fetch is needed."""
    u = e["url"]
    body = e["body"] if full else ""
    lede = " ".join(SENT.split(body)[:3])[:600] if body else (e["descr"] or e["title"])
    return {"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u, "source": src["name"],
            "title": e["title"], "descr": e["descr"], "lede": lede, "body": body, "section": "",
            "published": min(e["ts"], time.time()), "fetched": time.time() if body else 0, "est": 0,
            "tier": src.get("tier", 1), "extra": {"via": "feed"}}


def crawl_source(src, seen):
    stats = {"source": src["name"], "tier": src.get("tier", 1), "seeds_ok": 0, "links": 0,
             "fetched": 0, "new": 0, "old": 0, "undated": 0, "errors": 0, "last_error": ""}
    delay = src.get("delay", CFG.get("delay_seconds", 1.0))
    limit = src.get("max_articles", CFG.get("max_articles_per_source", 25))
    par = max(1, CFG.get("per_site_parallel", 2))
    deadline = time.time() + CFG.get("source_budget_seconds", 120)
    max_age = time.time() - CFG.get("max_age_hours", 72) * 3600
    kq = src.get("keep_query", False)
    follow = CFG.get("follow_links", True) and not src.get("auto")
    # Feeds first. Stories the feed carries in full need no page fetch. The section pages are
    # crawled only when the feed did not fill this run's quota.
    feed, feed_ok, unchanged = [], 0, 0
    for fu in find_feeds(src):
        try:
            items, changed = fetch_feed(fu)
            feed += items
            feed_ok += 1
            unchanged += not changed
        except Exception as e:
            stats["feed_error"] = f"feed {fu}: {e}"[:200]
    ondom = [e for e in feed if any(host_of(e["url"]) == d or host_of(e["url"]).endswith("." + d) for d in src["domains"])]
    if src.get("feed_skip"):
        ondom = [e for e in ondom if not re.search(src["feed_skip"], e["url"])]
    feed = [e for e in (ondom or feed) if e["ts"] and e["ts"] >= max_age]
    feed = sorted({canon(e["url"], kq): dict(e, url=canon(e["url"], kq)) for e in feed}.values(), key=lambda e: -e["ts"])
    # The feed is already downloaded, so every new item in it is kept when the reader allows.
    # The per-site limit then caps only the article pages fetched.
    fresh_feed = [e for e in feed if e["url"] not in seen]
    if not src.get("keep_headlines"):
        fresh_feed = fresh_feed[:limit]
    stats["feeds"], stats["feed_items"] = feed_ok, len(fresh_feed)
    # Skip the pages when the feed filled the quota, has not changed, or is current with
    # nothing new. A feed with nothing recent has gone stale, so crawl the pages instead.
    current = feed_ok and (unchanged == feed_ok or len(fresh_feed) >= min(limit, 3) or bool(feed) or src.get("feed_only"))
    if feed_ok and not current:
        stats["feed_error"] = "feed has nothing from the last few days"
        feed_ok = 0
    # No usable feed: a news sitemap lists every recent story with its headline and time, so it
    # stands in for the feed and the section pages are skipped.
    by_sitemap = False
    if not current and (src.get("keep_headlines") or src.get("headlines_only")):
        sm_feed = [e for e in sitemap_entries(src, max_age) if e["title"] and e["ts"]
                   and any(host_of(e["url"]) == d or host_of(e["url"]).endswith("." + d) for d in src["domains"])]
        if len(sm_feed) >= 3:
            by_sitemap = current = True
            stats["sitemap"] = len(sm_feed)
            fresh_feed = [{"url": u, "title": e["title"], "ts": e["ts"], "descr": "", "body": ""}
                          for e in sm_feed if (u := canon(e["url"], kq)) not in seen]
    # A feed-only source (its pages refuse automated readers) is never crawled.
    seeds = [] if current or src.get("feed_only") else (src.get("seeds") or discover_seeds(src))
    stats["seeds"] = len(seeds) + feed_ok + by_sitemap
    stats["seeds_ok"] = feed_ok + by_sitemap
    queue, queued, outbound = [], set(), Counter()

    def enqueue(links, base, collect_out=False, add=True):
        https = base.startswith("https:")
        for href, atext in links:
            raw = fetch_form(join(base, href))
            if https and raw.startswith("http://"):
                raw = "https://" + raw[7:]
            u = canon(raw, kq)
            if collect_out:
                h = host_of(u)
                if h and not any(h == d or h.endswith("." + d) for d in src["domains"]):
                    outbound[h] += 1
            if not add or u in queued or not is_article(u, src):
                continue
            stats["found"] = stats.get("found", 0) + 1
            if u not in seen:
                queued.add(u)
                ud = url_date(u)
                if ud and ud < max_age - 86400:
                    # The URL itself says it is old. Skip the fetch.
                    stats["old"] += 1
                    continue
                queue.append((u, atext, raw))

    def get_seed(seed):
        try:
            final, text = fetch(seed)
        except Exception as e:
            return None, f"seed {seed}: {e}"[:200]
        if is_challenge(text):
            # A bot check served as an ordinary page. Count it as refused, not as an empty site.
            return None, f"seed {seed}: bot check page ({clean(parse(text[:20000]).title)[:60] or 'no title'})"
        return (final, text), None

    def get_article(item):
        u, atext, raw = item
        try:
            try:
                final, text = fetch(raw)
            except HTTPError as e:
                if e.code != 404 or raw == u:
                    raise
                final, text = fetch(u)
            if is_challenge(text):
                return u, None, None, f"{u}: bot check page"[:200]
            return u, final, extract(canon(final, kq), text, src, atext, orig=u), None
        except Exception as e:
            return u, None, None, f"{u}: {e}"[:200]

    arts, done, i, sm, refused, sm_ts = [], [], 0, [], False, {}
    taken, by_url = 0, {}
    for e in fresh_feed:
        queued.add(e["url"])
        if e["body"]:
            arts.append(feed_article(e, src))
            done.append((e["url"], 1))
            taken += 1
        elif src.get("headlines_only"):
            # Headlines only: the feed's headline, summary and time are kept and the page is not opened.
            arts.append(feed_article(e, src, full=False))
            done.append((e["url"], 1))
        else:
            by_url[e["url"]] = e
            sm_ts[e["url"]] = e["ts"]
            queue.append((e["url"], e["title"], e["url"]))
    with ThreadPoolExecutor(max_workers=par) as ex:
        dead = []
        for seed, (res, err) in zip(seeds, ex.map(get_seed, seeds)):
            if err:
                stats["errors"] += 1
                stats["last_error"] = err
                if "Error 404" in err or "Error 410" in err:
                    dead.append(seed)
                continue
            stats["seeds_ok"] += 1
            final, text = res
            h = host_of(final)
            if h and not any(h == d or h.endswith("." + d) for d in src["domains"]):
                # The site moved to a new domain. Follow it for this and later crawls.
                src["domains"] = src["domains"] + [base_domain(h)]
                stats["moved_to"] = base_domain(h)
            enqueue(page_links(parse(text), text), final)
        if dead and not src.get("seeds") and len(dead) < len(seeds):
            # A section page found on the home page has since gone. Drop it from the cache.
            kv_set("seeds:" + src["domains"][0], {"ts": time.time(), "seeds": [x for x in seeds if x not in dead]})
        # Seed pages blocked or built in JavaScript: read the site's news sitemap instead.
        if stats.get("found", 0) < 3 and not feed_ok and not by_sitemap:
            sm = [e for e in sitemap_entries(src, max_age)
                  if any(host_of(e["url"]) == d or host_of(e["url"]).endswith("." + d)
                         for d in src["domains"])]
            stats["sitemap"] = len(sm)
            sm_ts.update((canon(e["url"], kq), e["ts"]) for e in sm if e["ts"])
            for e in sm:
                u = canon(e["url"], kq)
                if u not in queued and u not in seen and not BAD_PATH.search(urlparse(u).path):
                    queued.add(u)
                    queue.append((u, e["title"], fetch_form(e["url"])))
        stats["links"] = len(queue)
        # Newest first: feed items by their time, the rest by the date in the URL, then by
        # the article number (sites count up).
        def age_key(x):
            nums = re.findall(r"\d{5,}", urlparse(x[0]).path)
            return (sm_ts.get(x[0]) or url_date(x[0]) or 0, max(map(int, nums)) if nums else 0)
        queue.sort(key=age_key, reverse=True)
        # Fetch a few pages at a time per site, newest links first, until the limit or the budget.
        while i < len(queue) and stats["fetched"] + taken < limit and time.time() < deadline:
            if stats["errors"] >= 6 and not stats["fetched"]:
                stats["last_error"] = "stopped early, every page refused: " + stats["last_error"]
                refused = True
                break
            batch = queue[i:i + max(1, min(par, limit - stats["fetched"] - taken))]
            i += len(batch)
            for u, final, a, err in ex.map(get_article, batch):
                if err:
                    stats["errors"] += 1
                    stats["last_error"] = err
                    if u in by_url:
                        # The page is walled but the feed gave its headline, time and summary.
                        arts.append(feed_article(by_url.pop(u), src, full=False))
                        done.append((u, 1))
                    else:
                        done.append((u, 0))
                    continue
                stats["fetched"] += 1
                done.append((u, 1))
                if not a:
                    if u in by_url:
                        arts.append(feed_article(by_url.pop(u), src, full=False))
                    continue
                by_url.pop(u, None)
                enqueue(a["links"], final, collect_out=True, add=follow)
                a.pop("links", None)
                if a["est"] == 2 and sm_ts.get(u):
                    a["published"], a["est"] = sm_ts[u], 0
                if a["est"] == 2:
                    stats["undated"] += 1
                elif a["published"] < max_age:
                    stats["old"] += 1
                else:
                    arts.append(a)
            time.sleep(delay)
    if not arts and sm and (refused or (stats["errors"] and not stats["fetched"])):
        # Article pages are walled too. Keep the sitemap's headline, time and link, so the
        # event still shows and the link still goes to the outlet.
        for e in sm[:CFG.get("headline_max_per_source", 40)]:
            u = canon(e["url"], kq)
            if e["title"] and e["ts"] and u not in seen:
                arts.append({"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u,
                             "source": src["name"], "title": e["title"], "descr": "",
                             "lede": e["title"], "body": "", "section": "", "published": e["ts"],
                             "fetched": 0, "est": 0, "tier": src.get("tier", 1),
                             "extra": {"via": "sitemap"}})
                done.append((u, 1))
        stats["headlines"] = len(arts)
    stats["new"] = len(arts)
    # Nothing reachable: no seeds, every article refused, or a challenge page with no links.
    if by_url and (src.get("keep_headlines") or not arts):
        # The quota or the time ran out before these were fetched. Keep what the feed said:
        # headline, summary, time and link.
        left = list(by_url.values()) if src.get("keep_headlines") else list(by_url.values())[:limit]
        arts += [feed_article(e, src, full=False) for e in left]
        done += [(e["url"], 1) for e in left]
        stats["headlines_kept"] = len(left)
    stats["walled"] = not arts and not feed_ok and (not stats["seeds_ok"] or refused
                                                    or (not stats.get("found") and not sm))
    stats["queue_left"] = max(0, len(queue) - i)
    stats["secs"] = round(CFG.get("source_budget_seconds", 120) - (deadline - time.time()), 1)
    return stats, arts, done, outbound


def browser_pass(walled, seen, budget=None):
    """Open walled sources in headless Chrome, one page at a time, within a page budget.
    Sources least recently tried go first, so every walled site gets a turn over a few passes.
    Returns {source name: (stats, articles, done)} for the sources it reached."""
    cfg = CFG.get("browser", {})
    if not walled or not cfg.get("enabled", True) or not browser_bin():
        return {}
    budget = cfg.get("max_pages", 120) if budget is None else budget
    per = cfg.get("articles_per_source", 4)
    max_age = time.time() - CFG.get("max_age_hours", 72) * 3600
    blog = kv_get("browser_log", {})
    out = {}

    def order(s):
        b = blog.get(s["name"], {})
        # Never tried first, then the ones Chrome got through last time, then the rest by age.
        return (bool(b), not b.get("new"), b.get("at", 0), bool(s.get("auto")))

    for src in sorted(walled, key=order):
        if budget <= 0 or BW["block"]:
            break
        stats = {"browser_pages": 0, "browser_new": 0}
        arts, done, links = [], [], []
        kq = src.get("keep_query", False)
        m0 = METER["bytes"]
        for seed in (src.get("seeds") or [f"https://{src['domains'][0]}/"])[:1]:
            budget -= 1
            stats["browser_pages"] += 1
            text = browser_fetch(seed)
            if not text:
                stats["browser_error"] = "Chrome did not get past the bot check"
                continue
            have = set()
            for href, atext in page_links(parse(text), text):
                raw = fetch_form(join(seed, href))
                u = canon(raw, kq)
                if u not in seen and u not in have and is_article(u, src):
                    have.add(u)
                    links.append((u, atext, raw))
            if not links:
                stats["browser_error"] = "Chrome loaded the page but found no article links"
        links.sort(key=lambda x: (url_date(x[0]) or 0), reverse=True)
        for u, atext, raw in links[:per]:
            if budget <= 0:
                break
            budget -= 1
            stats["browser_pages"] += 1
            text = browser_fetch(raw)
            done.append((u, 1 if text else 0))
            a = extract(u, text, src, atext) if text else None
            if a:
                a.pop("links", None)
                if a["est"] < 2 and a["published"] >= max_age:
                    a["extra"] = {"via": "browser"}
                    arts.append(a)
        stats["browser_new"] = len(arts)
        stats["browser_links"] = len(links)
        out[src["name"]] = (stats, arts, done)
        # What this site cost in Chrome, so Settings can price picking it.
        used = METER["bytes"] - m0
        blog[src["name"]] = {"at": time.time(), "new": len(arts), "links": len(links),
                             "error": stats.get("browser_error", ""), "bytes": int(used), "pages": stats["browser_pages"]}
        log(f"browser: {src['name']}: {len(links)} links, {len(arts)} new")
    kv_set("browser_log", blog)
    return out


def source_rows():
    """One row per source with a plain status. Shared by the Sources tab and `status`.
    ok: new items. quiet: reachable, nothing new. covered: walled, but Chrome or GDELT still
    brings its headlines. failing: nothing from it at all. none: not crawled yet.
    off: outside the regions this mode crawls, so not failing, just not asked."""
    from piquet.settings import chrome_picked, in_scope, needs_chrome, sched_every, usage_cfg  # imported when called: defined later
    from piquet.analysis import profile  # imported when called: defined later
    from piquet.politics import lean_domains, leans  # imported when called: defined later
    health, blog = kv_get("health", {}), kv_get("browser_log", {})
    u, prof = usage_cfg(), profile()
    general_off = not u["chrome_pages"] or not u["every"].get("chrome")
    picked = chrome_picked(u)
    recent = dict(db().execute("SELECT source, COUNT(*) FROM articles WHERE published>=? GROUP BY source",
                               (time.time() - 86400,)).fetchall())
    week = dict(db().execute("SELECT source, COUNT(*) FROM articles WHERE published>=? GROUP BY source",
                             (time.time() - 7 * 86400,)).fetchall())
    lean_name, lean_d = {k: v["name"] for k, v in leans().items()}, lean_domains()
    ev = sched_every("chrome", usage_cfg())
    fresh = 2 * (ev if isinstance(ev, (int, float)) and ev else 12 * 3600)
    rows = []
    names = [s["name"] for s in REG.by_name.values()] + [n for n in health if n not in REG.by_name]
    for name in names:
        s, h = REG.meta(name), health.get(name, {})
        b = blog.get(name, {})
        chrome_off = general_off and name not in picked
        r = {"name": name, "tier": h.get("tier", s.get("tier")), "country": s.get("country", ""),
             "owner": s.get("owner", ""), "owner_cite": (s.get("owner_cite") or {}).get("url", ""), **{k: h.get(k) for k in (
                 "new", "fetched", "errors", "at", "seeds", "seeds_ok", "found", "walled",
                 "headlines", "moved_to", "last_error", "sitemap", "ok_at")}, "day": recent.get(name, 0)}
        chrome = b.get("new") and time.time() - b.get("at", 0) < fresh
        d0 = (s.get("domains") or [""])[0]
        runs = h.get("runs", "")
        r.update(url=f"https://{d0}/" if d0 else "", week=week.get(name, 0), off=bool(s.get("off")),
                 rate=round(runs.count("1") / len(runs) * 100) if runs else None, runs=len(runs),
                 lean=lean_name.get(s.get("lean"), s.get("lean") or ""),
                 lean_from=("Your politics picks (interests.json)" if s.get("politics") or s.get("interest") else
                            f"interests.json, the {lean_name.get(s['lean'], s['lean'])} list" if lean_d.get(d0) == s.get("lean") else "interests.json") if s.get("lean") else "",
                 listed=("Settings, Your sources" if s.get("mine") else "Your area" if s.get("local") else "config.json" if not s.get("auto") and s.get("tier") == 1 and not s.get("special")
                         else "sources.txt" if s.get("auto") else "Found by the crawl" if s.get("tier") == 2 else "Built in"))
        if s.get("off"):
            st, why = "off", "Turned off here: not read until turned on again."
        elif s.get("tier") in (1, 2) and name in REG.by_name and not in_scope(s, u, prof):
            st, why = "off", "Outside the regions this mode crawls. Settings, Data use, Scope."
        elif not h:
            st, why = "none", ""
        elif h.get("new") or h.get("headlines"):
            st, why = "ok", ("Pages walled. Headlines come from the site's news sitemap."
                             if h.get("headlines") else "")
        elif chrome:
            st, why = "covered", f"Walled to plain requests. Chrome got {b['new']} articles {ago_text(b['at'])}."
        elif h.get("seeds_ok") and (h.get("found") or h.get("fetched") or not h.get("errors")) and not h.get("walled"):
            st, why = "quiet", "Reachable. Nothing new since the last crawl."
        elif b.get("links") and time.time() - b.get("at", 0) < fresh:
            st, why = "quiet", f"Walled to plain requests. Chrome reaches it ({b['links']} links {ago_text(b['at'])}), nothing new."
        elif r["day"]:
            st, why = "covered", f"Walled. {r['day']} headlines in the last 24 hours came through GDELT."
        else:
            st = "failing"
            why = b.get("error") and f"Walled. {b['error']}." or \
                ("Walled. Chrome is off for it: tap Use Chrome to read it in Chrome on each crawl." if chrome_off
                 else "Walled. No way in yet.")
            if h.get("last_error") and "bot check" in h["last_error"]:
                why = "Serves a bot check page. " + (b.get("error", "") + "." if b.get("error") else
                                                     "Chrome is off for it." if chrome_off else
                                                     "Waiting for a Chrome pass.")
        if h.get("moved_to"):
            why = (why + f" Site moved to {h['moved_to']}.").strip()
        r["state"], r["why"] = st, why
        r["chrome"] = name in picked
        r["needs_chrome"] = s.get("tier") == 1 and name in REG.by_name and needs_chrome(name, h, b)
        rows.append(r)
    return rows


def source_off(name, off):
    """Turns one source off or on again. An off source is never read, by any pull or Chrome pass."""
    if name not in REG.by_name:
        raise LookupError("No such source")
    cur = set(kv_get("sources_off", []) or [])
    cur = cur | {name} if off else cur - {name}
    kv_set("sources_off", sorted(cur))
    REG.load()
    return {"name": name, "off": off}


def sources_export():
    """Every outlet Piquet reads or can read, as a sources.txt: one per line, a ! before those turned off."""
    rows = [s for s in REG.by_name.values() if s.get("domains") and not s.get("special") and s.get("tier") in (1, 2)]
    out = [f"# {APP} sources, {datetime.now(TZ):%Y-%m-%d}. One per line:  domain | Name | Country | Owner",
           "# A line starting with ! is a source turned off. Import this file on the Sources page of any Piquet.", ""]
    for s in sorted(rows, key=lambda x: x["name"].lower()):
        out.append(f"{'!' if s.get('off') else ''}{s['domains'][0]} | {s['name']} | {s.get('country') or ''} | {s.get('owner') or ''}")
    return "\n".join(out) + "\n"


def sources_import(text):
    """A sources.txt read in: outlets not known yet join Your sources, a ! line turns that source off, and a
    plain line for one turned off turns it on again. Nothing else changes."""
    mine, off = kv_get("my_sources", []) or [], set(kv_get("sources_off", []) or [])
    added = turned_off = turned_on = 0
    for line in text.splitlines()[:3000]:
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        neg = line.startswith("!")
        p = [x.strip() for x in line.lstrip("!").split("|")] + ["", "", ""]
        d = p[0].lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").strip("/").split("/")[0]
        if not d or "." not in d:
            continue
        k = REG.for_host(d)
        if not k:
            m = {"url": f"https://{d}/", "name": p[1][:60] or d, "label": "Other", "feed": "", "country": p[2][:3].upper()}
            if not neg and len(mine) < MY_SOURCES_MAX and my_source(m) and all(host_of(x.get("url") or "") != d for x in mine):
                mine.append(m)
                added += 1
            continue
        if neg and k["name"] not in off:
            off.add(k["name"])
            turned_off += 1
        elif not neg and k["name"] in off:
            off.discard(k["name"])
            turned_on += 1
    kv_set("my_sources", mine)
    kv_set("sources_off", sorted(off))
    REG.load()
    return {"added": added, "off": turned_off, "on": turned_on}


def ago_text(ts):
    m = int((time.time() - ts) / 60)
    return "just now" if m < 1 else f"{m}m ago" if m < 60 else f"{m // 60}h ago" if m < 1440 else f"{m // 1440}d ago"


def record_outbound(c, source_name, counter, bonus=0):
    now = time.time()
    for h, n in counter.items():
        if not h or blocked(h) or REG.for_host(h) or "." not in h:
            continue
        r = c.execute("SELECT hits, sources FROM candidates WHERE domain=?", (h,)).fetchone()
        if r:
            srcs = set(json.loads(r[1]))
            srcs.add(source_name)
            c.execute("UPDATE candidates SET hits=?, sources=? WHERE domain=?",
                      (r[0] + n + bonus, json.dumps(sorted(srcs)[:50]), h))
        else:
            c.execute("INSERT INTO candidates VALUES(?,?,?,?,?,?)",
                      (h, n + bonus, json.dumps([source_name]), now, "candidate", None))


def brief_gap_hours():
    """The longest stretch between two briefs in a day, overnight usually."""
    from piquet.notify import brief_times  # imported when called: defined later
    mins = sorted(int(t[:2]) * 60 + int(t[3:]) for t in brief_times().values())
    return max(((b - a) % 1440 or 1440) for a, b in zip(mins, mins[1:] + mins[:1])) / 60


def feeds_cycle():
    """Re-read the feeds of crawled sites that roll past stories faster than the crawl comes back:
    each one once 60% of its span has passed. Only the feed is read, never article pages, and an
    unchanged feed costs one empty reply."""
    from piquet.settings import in_scope, usage_cfg  # imported when called: defined later
    from piquet.analysis import profile  # imported when called: defined later
    REG.load()
    u, prof = usage_cfg(), profile()
    gap = brief_gap_hours() if u["every"]["tier1"] == "brief" else (u["every"]["tier1"] or 1440) / 60
    c = db()
    seen = {r[0] for r in c.execute("SELECT url FROM seen WHERE ts>=?", (time.time() - 4 * 86400,))}
    max_age = time.time() - CFG.get("max_age_hours", 72) * 3600
    read = kept = 0
    for src in [s for s in REG.tier(1) if in_scope(s, u, prof)]:
        for fu in find_feeds(src):
            ck = kv_get("feedhttp:" + fu) or {}
            span = ck.get("span")
            if not span or span >= gap * 1.2 or time.time() - ck.get("ts", 0) < 0.6 * span * 3600:
                continue
            try:
                items, changed = fetch_feed(fu)
            except Exception as e:
                log(f"feeds: {src['name']}: {e}"[:160])
                continue
            read += 1
            arts = []
            for e in items:
                url = canon(e["url"], src.get("keep_query", False))
                if url in seen or not e["ts"] or e["ts"] < max_age or not any(
                        host_of(url) == d or host_of(url).endswith("." + d) for d in src["domains"]):
                    continue
                seen.add(url)
                arts.append(feed_article(dict(e, url=url), src, full=bool(e["body"])))
            with c:
                save_articles(c, arts)
                c.executemany("INSERT OR REPLACE INTO seen VALUES(?,?,?)", [(a["url"], time.time(), 1) for a in arts])
            kept += len(arts)
    log(f"feeds: read {read} fast feeds, {kept} new headlines")
    return kept


def run_crawl(tier=1):
    from piquet.settings import CHROME_SITES_MAX, chrome_picked, in_scope, record_run, sched_every, task_due, usage_cfg  # imported when called: defined later
    from piquet.analysis import profile  # imported when called: defined later
    REG.load()
    u, prof = usage_cfg(), profile()
    # Only the regions the reader follows, if they chose that, and never more articles per site than they allow.
    sources = [dict(s, max_articles=min(s.get("max_articles", CFG.get("max_articles_per_source", 25)), u["per_site"]),
                    keep_headlines=u["keep_headlines"], headlines_only=u["headlines_only"] or bool(s.get("feed_only")))
               for s in REG.tier(tier) if in_scope(s, u, prof)]
    if not sources:
        return 0
    t0 = time.time()
    c = db()
    retry = time.time() - CFG.get("retry_failed_hours", 6) * 3600
    seen = {r[0] for r in c.execute("SELECT url FROM seen WHERE ok=1 OR ts>=?", (retry,))}
    # A site whose seed pages all failed last time is skipped until its backoff runs out.
    prev = kv_get("health", {})
    back = CFG.get("failed_backoff_hours", 6) * 3600
    skipped = [s for s in sources if (h := prev.get(s["name"])) and h.get("seeds") and
               not h.get("seeds_ok") and not h.get("new") and time.time() - h.get("at", 0) < back]
    sources = [s for s in sources if s not in skipped]
    health, total = {}, 0
    with ThreadPoolExecutor(max_workers=CFG.get("workers", 4)) as ex:
        futs = {ex.submit(crawl_source, s, seen): s for s in sources}
        for n, f in enumerate(as_completed(futs), 1):
            s = futs[f]
            try:
                stats, arts, done, outbound = f.result()
            except Exception as e:
                stats, arts, done, outbound = ({"source": s["name"], "tier": tier, "errors": 1,
                                                "last_error": str(e)[:200]}, [], [], Counter())
            if BW["block"] and "Data cap reached" in (stats.get("last_error") or "") + (stats.get("feed_error") or ""):
                # Cut off by the strict data cap. What it got is kept, but its health stays as it was,
                # so a site the cap stopped is not taken for a failing one and backed off.
                stats = dict(prev.get(s["name"], {"source": s["name"], "tier": tier}), capped=True)
                done = [(x, ok) for x, ok in done if ok]
            with c:
                c.executemany("INSERT OR REPLACE INTO seen VALUES(?,?,?)",
                              [(u, time.time(), ok) for u, ok in done])
                save_articles(c, arts)
                record_outbound(c, s["name"], outbound)
            stats["at"] = time.time()
            health[s["name"]] = stats
            total += len(arts)
            STATE["busy"] = f"tier {tier}: {n}/{len(sources)} sources, {total} new"
            if n % 25 == 0:
                merge_health(health)
    # Walled sources, plus ones skipped after a recent failure, get a turn in headless Chrome: every
    # walled site on the Chrome pull's schedule, and the sites the reader picked (by name or by theme)
    # on every crawl, in any mode, Slim included.
    walled = [s for s in sources if health.get(s["name"], {}).get("walled")] + skipped
    passes = []
    if tier == 1 and u["chrome_pages"] > 0 and task_due("chrome", sched_every("chrome", u), kv_get("browser_last", 0) or 0):
        passes.append(("chrome", walled, u["chrome_pages"]))
        kv_set("browser_last", time.time())
    picked = chrome_picked(u)
    mine = [s for s in walled if s["name"] in picked]
    if tier == 1 and mine:
        per = CFG.get("browser", {}).get("articles_per_source", 4)
        passes.append(("chrome_sites", mine, min(CHROME_SITES_MAX, len(mine)) * (1 + per)))
    reached = set()
    for kind, todo, budget in passes:
        todo = [s for s in todo if s["name"] not in reached]
        if not todo or not browser_bin() or BW["block"]:
            continue
        STATE["busy"] = f"tier {tier}: opening {len(todo)} walled sources in Chrome"
        m0, p0 = METER["by"]["pull"], METER["chrome"]
        passed = browser_pass(todo, seen, budget)
        reached |= set(passed)
        used = METER["by"]["pull"] - m0
        record_run(kind, used, METER["chrome"] - p0)
        STATE["sub_bytes"] = STATE.get("sub_bytes", 0) + used
        for name, (bst, arts, done) in passed.items():
            h = health.setdefault(name, dict(prev.get(name, {})))
            h.update(bst)
            if arts:
                h["walled"] = False
                h["new"] = h.get("new", 0) + len(arts)
            with c:
                c.executemany("INSERT OR REPLACE INTO seen VALUES(?,?,?)",
                              [(x, time.time(), ok) for x, ok in done])
                save_articles(c, arts)
            total += len(arts)
    keep = time.time() - CFG.get("retention_days", 30) * 86400
    with c:
        c.execute("DELETE FROM articles WHERE published < ?", (keep,))
        c.execute("DELETE FROM seen WHERE ts < ?", (keep,))
    merge_health(health)
    log(f"tier {tier} crawl: {total} new from {len(sources)} sources in {time.time() - t0:.0f}s"
        + (f" ({len(skipped)} skipped after recent failure)" if skipped else ""))
    return total


def promote():
    """Check discovered domains. Promote real news sites to tier 2."""
    REG.load()
    c = db()
    minh = CFG.get("promote_min_hits", 3)
    week = time.time() - 7 * 86400
    rows = c.execute("SELECT domain, hits, sources, checked FROM candidates WHERE status='candidate' "
                     "ORDER BY hits DESC LIMIT 400").fetchall()
    todo = []
    for d, hits, srcs, checked in rows:
        srcs = json.loads(srcs)
        wire = "The Wire" in srcs
        if (hits >= minh and len(srcs) >= 2 or wire) and (not checked or checked < week):
            todo.append(d)
        if len(todo) >= CFG.get("promote_per_cycle", 20):
            break
    promoted = 0
    for d in todo:
        status = "rejected"
        try:
            final, text = fetch(f"https://{d}/")
            src = {"name": d, "domains": [host_of(final) or d]}
            n = len({canon(join(final, h)) for h, _ in parse(text).links
                     if is_article(canon(join(final, h)), src)})
            if n >= CFG.get("promote_min_articles", 8):
                status, promoted = "tier2", promoted + 1
        except Exception:
            # The site did not answer this time (a timeout, a blip on the line). That is no
            # verdict on it: it stays a candidate and is looked at again in a week.
            status = "candidate"
        with c:
            c.execute("UPDATE candidates SET status=?, checked=? WHERE domain=?",
                      (status, time.time(), d))
    log(f"promotion: checked {len(todo)}, promoted {promoted}")
    return promoted


# ================================================================ GDELT (tier 3)

GDELT = "https://data.gdeltproject.org/gdeltv2/"


def title_relevance(title):
    from piquet.analysis import CATS, T1, T2, countries_in  # imported when called: defined later
    cats = sum(len(rx.findall(title)) for rx in CATS.values())
    t1, t2 = len(T1.findall(title)), len(T2.findall(title))
    ctry = bool(countries_in(title))
    if cats and (ctry or t1 or t2):
        return cats + 3 * t1 + t2 + (1 if ctry else 0)
    return 0


def gdelt_file(stamp):
    url = f"{GDELT}{stamp}.gkg.csv.zip"
    _, raw, _ = fetch_bytes(url, limit=200_000_000, timeout=120)
    z = zipfile.ZipFile(io.BytesIO(raw))
    text = z.read(z.namelist()[0]).decode("utf-8", "replace")
    csv.field_size_limit(1 << 30)
    picks, per_dom = [], Counter()
    # Core sources we cannot reach directly. Keep every headline GDELT saw from them.
    walled = {n for n, h in kv_get("health", {}).items() if h.get("walled")}
    direct, per_walled = [], Counter()
    for row in csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
        if len(row) < 27 or row[2] != "1":
            continue
        m = re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", row[26])
        if not m:
            continue
        title = clean(html.unescape(m.group(1)))
        if len(title) < 20:
            continue
        u = canon(row[4])
        h = host_of(u)
        if blocked(h):
            continue
        s = REG.for_host(h)
        rel = title_relevance(title)
        if s and s["name"] in walled and per_walled[s["name"]] < CFG["gdelt"].get("walled_per_file", 15):
            try:
                ts = datetime.strptime(row[1], "%Y%m%d%H%M%S").replace(tzinfo=UTC).timestamp()
            except ValueError:
                continue
            per_walled[s["name"]] += 1
            direct.append({"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u,
                           "source": s["name"], "title": strip_site(title), "descr": "",
                           "lede": title, "body": "", "section": "", "published": ts, "fetched": 0,
                           "est": 0, "tier": s.get("tier", 1), "extra": {"via": "gdelt-walled"}})
            continue
        if not rel:
            continue
        try:
            ts = datetime.strptime(row[1], "%Y%m%d%H%M%S").replace(tzinfo=UTC).timestamp()
        except ValueError:
            continue
        # Station and affiliate networks publish one story on many subdomains.
        # Name unknown hosts by base domain so syndicated copies count as one outlet.
        name = s["name"] if s else base_domain(h)
        picks.append((rel, {
            "id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u,
            "source": name, "title": title, "descr": "", "lede": title,
            "body": "", "section": "", "published": ts, "fetched": 0, "est": 0,
            "tier": s.get("tier", 1) if s else 3, "extra": {"via": "gdelt"}}))
    picks.sort(key=lambda x: -x[0])
    out, cap = [], CFG["gdelt"].get("max_per_domain", 3)
    for _, a in picks:
        per_dom[a["source"]] += 1
        if per_dom[a["source"]] <= cap:
            out.append(a)
    return out[:CFG["gdelt"].get("max_per_file", 250)] + direct


def _gdelt_checkpoint_valid(checkpoint, terms, max_hours, now):
    """Whether a saved search cycle is complete enough and safe to resume."""
    if not isinstance(checkpoint, dict) or checkpoint.get("terms") != terms:
        return False
    start, last, hours, next_term, phase = (checkpoint.get(k) for k in ("start", "last", "hours", "next", "phase"))
    if isinstance(start, bool) or not isinstance(start, (int, float)) or not math.isfinite(start) or not 0 < start <= now:
        return False
    if isinstance(last, bool) or not isinstance(last, (int, float)) or not math.isfinite(last) or not 0 <= last <= start:
        return False
    expected_hours = max(1, min(max_hours, math.ceil((start - last) / 3600) if last else 2))
    if isinstance(hours, bool) or not isinstance(hours, int) or hours != expected_hours:
        return False
    if isinstance(next_term, bool) or not isinstance(next_term, int) or not 0 <= next_term <= len(terms):
        return False
    if phase not in ("collecting", "complete") or (phase == "complete") != (next_term == len(terms)):
        return False
    candidates = checkpoint.get("candidates")
    required = {"id", "url", "source", "title", "descr", "lede", "body", "section",
                "published", "fetched", "est", "tier", "extra"}
    if not isinstance(candidates, list):
        return False
    for article in candidates:
        if not isinstance(article, dict) or not required <= article.keys():
            return False
        if not article["id"] or not isinstance(article["id"], str) or not isinstance(article["url"], str) or \
                not article["url"].startswith("http") or not article["source"] or not article["title"] or \
                any(not isinstance(article[k], str) for k in ("source", "title", "descr", "lede", "body", "section")):
            return False
        if any(isinstance(article[k], bool) or not isinstance(article[k], (int, float)) or
               not math.isfinite(article[k]) or article[k] < 0 for k in ("published", "fetched", "est")):
            return False
        if isinstance(article["tier"], bool) or not isinstance(article["tier"], int) or article["tier"] < 1:
            return False
        if not isinstance(article["extra"], dict) or article["extra"].get("via") != "gdelt":
            return False
    return True


def gdelt_search_cycle():
    """GDELT by search, one attempt per request. Completed terms and their candidates are
    checkpointed so a stopped, failed or refused pull resumes without repeating them."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    held = gdelt_not_before()
    if time.time() < held:
        # Held here, not in the scheduler, so Refresh everything, a phone request and the command line wait too.
        raise RuntimeError("GDELT refused a search; held until "
                           + datetime.fromtimestamp(held, TZ).strftime("%d%H%M %b").upper())
    REG.load()
    terms, now = gdelt_search_terms(), time.time()
    max_hours = max(1, int(usage_cfg()["gdelt_hours"]))
    checkpoint = kv_get("gdelt_search_checkpoint") or {}
    if not _gdelt_checkpoint_valid(checkpoint, terms, max_hours, now):
        start, last = now, kv_get("gdelt_search_last") or 0
        if isinstance(last, bool) or not isinstance(last, (int, float)) or not math.isfinite(last) or not 0 <= last <= start:
            last = 0
        checkpoint = {"start": start, "last": last,
                      "hours": max(1, min(max_hours, math.ceil((start - last) / 3600) if last else 2)),
                      "terms": terms, "next": 0, "phase": "collecting", "candidates": []}
        kv_set("gdelt_search_checkpoint", checkpoint)
    start, hours = checkpoint["start"], checkpoint["hours"]
    candidates = checkpoint["candidates"]
    got = {a["url"] for a in candidates}
    # one run holds every other pull and the briefs (they share the scheduler), and before a search run took
    # up to 4.5 hours, long enough to let a brief's three-hour window pass. Past its budget the run stops at a term
    # boundary, keeps its checkpoint and asks to run again in 10 minutes, so what waited goes first.
    budget, t0, first = float(CFG.get("gdelt", {}).get("search_budget_minutes", 45)) * 60, time.time(), checkpoint["next"]
    for n in range(checkpoint["next"], len(terms)):
        if budget > 0 and n > first and time.time() - t0 >= budget:
            from piquet.settings import sched_every  # imported when called: defined later
            ev = sched_every("gdelt")
            if isinstance(ev, (int, float)):
                STATE["stamp:gdelt"] = time.time() - ev + 600
            why = f"GDELT search paused after {int((time.time() - t0) // 60)} min at term {n} of {len(terms)} (its time budget); it resumes from there"
            log(f"gdelt: {why}")
            record("pull", "gdelt", "info", why)
            return 0
        pull_check()
        result = gdelt_doc(terms[n], hours, max_records=250, tries=1, typed=True, family=CFG.get("gdelt", {}).get("families", True))
        if not isinstance(result, GDELTResult):
            raise RuntimeError("GDELT search returned no typed outcome")
        if not result.successful:
            if result.outcome == GDOC_REFUSED:
                defer_seconds = float(CFG.get("gdelt", {}).get("refusal_defer_seconds", 6 * 3600))
                not_before = max(gdelt_not_before(), result.not_before, time.time() + defer_seconds)
                kv_set("gdelt_not_before", not_before)
                deferred = datetime.fromtimestamp(not_before, TZ).strftime("%d%H%M %b").upper()
                if gdelt_fallback_on():
                    # The searches wait; the news does not: the files, which GDELT serves apart, this run and until then.
                    return gdelt_files_cycle(f"GDELT refused a search ({result.detail[:60]}); searches held until {deferred}")
                raise RuntimeError(f"GDELT refused the search; deferred until {deferred}")
            raise RuntimeError(f"GDELT search {result.outcome.replace('_', ' ')}: {result.detail or 'no usable reply'}")
        rows = list(result)
        if result.outcome == GDOC_SATURATED:
            more, part = gdelt_split(terms[n], start - hours * 3600, start)
            rows = more or rows
            if part:
                checkpoint.setdefault("partial", []).append({"terms": terms[n][:3], "windows": part})
        for g in rows:
            u = canon(g.get("url", ""))
            h = host_of(u)
            title = clean(g.get("title", ""))
            if not u.startswith("http") or u in got or blocked(h) or len(title) < 20:
                continue
            rel = title_relevance(title)
            if not rel:
                continue
            try:
                ts = datetime.strptime(g.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
            except ValueError:
                continue
            got.add(u)
            s = REG.for_host(h)
            candidates.append({"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u,
                               "source": s["name"] if s else base_domain(h), "title": title, "descr": "",
                               "lede": title, "body": "", "section": "", "published": ts, "fetched": 0, "est": 0,
                               "tier": s.get("tier", 1) if s else 3, "extra": {"via": "gdelt"}})
        checkpoint.update(next=n + 1, phase="complete" if n + 1 == len(terms) else "collecting",
                          candidates=candidates)
        kv_set("gdelt_search_checkpoint", checkpoint)
    candidates.sort(key=lambda a: -title_relevance(a["title"]))
    out, per_dom, cap = [], Counter(), CFG["gdelt"].get("max_per_domain", 3)
    for a in candidates:
        per_dom[a["source"]] += 1
        if per_dom[a["source"]] <= cap:
            out.append(a)
    with db() as c:
        save_articles(c, out)
    kv_set("gdelt_search_last", start)
    kv_set("gdelt_search_checkpoint", None)
    merge_health({"GDELT": {"source": "GDELT", "tier": 3, "seeds_ok": 1, "new": len(out),
                            "searches": len(terms), "at": time.time(), "errors": 0}})
    log(f"gdelt: {len(terms)} searches over {hours}h, {len(out)} relevant titles")
    return len(out)


GDELT_Q_MAX = 230        # characters of one search's OR block: longer queries GDELT refuses or cannot explain
GDELT_FAMILY_MAX = 12    # words in one search at most, so a family stays readable and its hits explainable


def gdelt_term_ok(t):
    """(ok, why) for one lexicon term as a GDELT search word: GDELT rejects words under 3 letters, and a quote or a
    bracket in a term would break the flat OR block."""
    core = t.rstrip("*").strip()
    if len(re.sub(r"\W", "", core)) < 3:
        return False, "shorter than GDELT's 3 letters"
    if re.search(r"[()\"]", core):
        return False, "a bracket or quote in it"
    return True, ""


def gdelt_families(terms):
    """The terms packed into searches: one flat OR block each, in lexicon order, until the block would pass
    GDELT_Q_MAX characters or GDELT_FAMILY_MAX words, so 66 single-word searches become a handful."""
    fams, cur, size = [], [], 0
    for t in terms:
        forms = gdelt_forms(t)
        add = sum(len(f) + (2 if " " in f else 0) + 4 for f in forms)
        if cur and (size + add > GDELT_Q_MAX or sum(len(gdelt_forms(x)) for x in cur) + len(forms) > GDELT_FAMILY_MAX):
            fams.append(cur)
            cur, size = [], 0
        cur.append(t)
        size += add
    return fams + ([cur] if cur else [])


def gdelt_search_terms():
    """The trigger words as searches: packed into families by default (gdelt.families), else in groups of
    gdelt_per_search(); a word GDELT would reject is left out and logged, never sent."""
    terms = []
    for t in dict.fromkeys(LEX["triggers"]["tier1"] + LEX["triggers"]["tier2"]):
        ok, why = gdelt_term_ok(t)
        if ok:
            terms.append(t)
        elif t not in _GDELT_SKIPPED:
            _GDELT_SKIPPED.add(t)
            log(f"gdelt: '{t}' left out of the searches: {why}")
    if CFG.get("gdelt", {}).get("families", True):
        return gdelt_families(terms)
    n = gdelt_per_search()
    return [terms[k:k + n] for k in range(0, len(terms), n)]


_GDELT_SKIPPED = set()


def gdelt_per_search():
    """Words one GDELT search may ask for at once (gdelt.terms_per_search, 1 to 16). Fewer words make
    more, smaller searches, each spaced search_gap_seconds apart."""
    return max(1, min(16, int(CFG.get("gdelt", {}).get("terms_per_search", 1))))


def gdelt_chunks(words):
    n = gdelt_per_search()
    return [words[k:k + n] for k in range(0, len(words), n)] or [[]]


def gdelt_merge(lists):
    """Several searches' articles as one list, each article once. Typed inputs produce a
    typed result, retaining refusal and other failure outcomes instead of looking empty."""
    out, seen, typed, outcomes = [], set(), False, []
    for got in lists:
        if isinstance(got, GDELTResult):
            typed = True
            outcomes.append(got)
        for a in got or []:
            if a.get("url") not in seen:
                seen.add(a.get("url"))
                out.append(a)
    if not typed:
        return out
    failed = next((r for kind in (GDOC_REFUSED, GDOC_HELD, GDOC_TRANSPORT_FAILED, GDOC_INVALID)
                   for r in outcomes if r.outcome == kind), None)
    # "is not None": a refusal carries no articles, and an empty GDELTResult is falsy (it is a list). Tested on truth, every
    # refusal read as an empty success, so the 6-hour hold never opened and refused searches were marked done.
    if failed is not None:
        return GDELTResult(failed.outcome, out, failed.detail, failed.not_before, failed.legacy_none)
    outcome = GDOC_SATURATED if any(r.outcome == GDOC_SATURATED for r in outcomes) else \
              GDOC_SUCCESS if out else GDOC_EMPTY
    return GDELTResult(outcome, out)


def gdelt_fallback_on():
    from piquet.settings import usage_cfg  # imported when called: defined later
    return bool(usage_cfg().get("gdelt_fallback", True))


def gdelt_cycle():
    from piquet.settings import usage_cfg  # imported when called: defined later
    g = CFG.get("gdelt", {})
    if not g.get("enabled", True):
        return 0
    if usage_cfg()["gdelt_via"] == "search":
        if time.time() < gdelt_not_before() and gdelt_fallback_on():
            # GDELT refused a search and holds them: its 15-minute files keep the news coming meanwhile.
            return gdelt_files_cycle(f"searches held until {datetime.fromtimestamp(gdelt_not_before(), TZ):%H%M} after a refusal")
        return gdelt_search_cycle()
    return gdelt_files_cycle()


def gdelt_files_cycle(why=""):
    """GDELT's 15-minute GKG files since the last read (as far back as the catch-up allows); why: read in place of
    refused searches, said on the Log."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    g = CFG.get("gdelt", {})
    if why:
        record("pull", "gdelt", "info", f"GDELT read from its 15-minute files: {why}")
    REG.load()
    _, txt = fetch(GDELT + "lastupdate.txt")
    m = re.search(r"(\d{14})\.gkg\.csv\.zip", txt)
    if not m:
        return 0
    latest = datetime.strptime(m.group(1), "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    last = kv_get("gdelt_last")
    stamps = []
    if last:
        t = datetime.strptime(last, "%Y%m%d%H%M%S").replace(tzinfo=UTC) + timedelta(minutes=15)
        while t <= latest:
            stamps.append(t)
            t += timedelta(minutes=15)
        # Fill the whole gap since the last pull, back as far as the reader allows.
        keep = usage_cfg()["gdelt_hours"] * 4
        if len(stamps) > keep:
            log(f"gdelt: {len(stamps) - keep} files older than the {keep // 4}-hour catch-up skipped")
        stamps = stamps[-keep:]
    else:
        stamps = [latest]
    total = 0
    c = db()
    for n, t in enumerate(stamps):
        st = t.strftime("%Y%m%d%H%M%S")
        if n:
            # A catch-up is spread out, not 70 MB in a minute, so the line never sees one long burst.
            pull_sleep(g.get("file_gap_seconds", 10), "GDELT catch-up files are spaced out")
        try:
            arts = gdelt_file(st)
            with c:
                save_articles(c, arts)
            total += len(arts)
        except Exception as e:
            log(f"gdelt {st}: {e}")
        kv_set("gdelt_last", st)
    merge_health({"GDELT": {"source": "GDELT", "tier": 3, "seeds_ok": 1, "new": total,
                            "files": len(stamps), "at": time.time(), "errors": 0}})
    log(f"gdelt: {len(stamps)} files, {total} relevant titles")
    return total


def enrich(pic):
    """Fetch full text for title-only items inside events that matter."""
    from piquet.settings import ENRICH_HEADLINES_ONLY, usage_cfg  # imported when called: defined later
    budget = CFG.get("gdelt", {}).get("enrich_budget", 150)
    slim = usage_cfg()["headlines_only"]
    if slim:
        budget = min(budget, ENRICH_HEADLINES_ONLY)
    targets = []
    for r in pic["clusters"]:
        if r["level"] == "ROUTINE" and (slim or r["n_sources"] < 3):
            continue
        targets += [m for m in r["members"] if m.get("title_only")]
    targets = targets[:budget]
    if not targets:
        return 0
    with ThreadPoolExecutor(max_workers=CFG.get("workers", 4)) as ex:
        arts = list(ex.map(full_text, targets))
    with db() as c:
        save_articles(c, arts, replace=True)
    log(f"enrich: fetched {len(arts)} full articles")
    return len(arts)


def full_text(m):
    """Fetch the article behind a headline-only report. Keeps the headline if the page will not load."""
    h = host_of(m["url"])
    src = {"name": m["source"], "domains": [h], "tier": m["tier"]}
    try:
        final, text = fetch(m["url"])
        a = extract(m["url"], text, src)
    except Exception:
        a = None
    if not a:
        # Keep the summary the feed gave; a page that will not load must not erase it.
        a = {"descr": m.get("lede") or "", "lede": m.get("lede") or m["title"], "body": "", "section": "", "est": 0}
        a["title"] = m["title"]
    a.pop("links", None)
    a.update({"id": m["id"], "url": m["url"], "source": m["source"], "tier": m["tier"],
              "published": m["published"], "fetched": time.time(),
              "extra": {"via": "gdelt", "enriched": 1}})
    return a


# ================================================================ topics

GDOC = "https://api.gdeltproject.org/api/v2/doc/doc"
GDOC_REFUSED = "refused"
GDOC_TRANSPORT_FAILED = "transport_failed"
GDOC_INVALID = "malformed_or_query_invalid"
GDOC_HELD = "locally_held"
GDOC_SATURATED = "saturated"
GDOC_EMPTY = "empty_success"
GDOC_SUCCESS = "success_with_results"


class GDELTResult(list):
    """A typed DOC outcome that remains a normal article list for compatible consumers."""
    def __init__(self, outcome, articles=(), detail="", not_before=0.0, legacy_none=False):
        super().__init__(articles or ())
        self.outcome = outcome
        self.detail = detail
        self.not_before = not_before or 0
        self.legacy_none = legacy_none

    @property
    def successful(self):
        return self.outcome in (GDOC_SATURATED, GDOC_EMPTY, GDOC_SUCCESS)

    def legacy(self):
        return None if self.legacy_none else list(self)


# More explicit public spelling while retaining the short class name used by local callers.
GDELTDocResult = GDELTResult
GDOC_LOCK = threading.Lock()
_gdoc_last = [0.0]
_gdoc_cool = {"until": 0.0, "step": 0.0, "refused": 0.0}
GDOC_LOG = deque(maxlen=1000)  # (time, ok) of every GDELT search, for the System page's rate limits
# Answers kept by search address, so a topic, a page and a dossier asking the same thing within the
# hour send one search: {url: (time, articles)}.
GDOC_CACHE = {}
# While the baseline plan runs: the gap it keeps between GDELT searches, and the megabytes an hour a long fill
# (GDELT's daily event files) is held to; 0 is no hold.
PLAN_PACE = {"gap": 0.0, "mbh": 0.0}
GDOC_NOTE = threading.local()   # the line of text GDELT sent instead of an answer, for this thread's last search


def gdoc_gap():
    """Seconds between GDELT searches: the usual gap, raised after a refusal and easing back to it
    over the next hour, so searches slow down before GDELT refuses again."""
    g = CFG.get("gdelt", {})
    base, high = g.get("search_gap_seconds", 8), g.get("search_gap_after_refusal", 20)
    since = time.time() - _gdoc_cool["refused"]
    return max(PLAN_PACE["gap"], round(base + max(0.0, high - base) * max(0.0, 1 - since / 3600), 1))


def gdelt_not_before():
    """Persisted earliest time for another GDELT search, from any feature, after a refusal."""
    return float(kv_get("gdelt_not_before") or 0)


def gdelt_cooling():
    """Seconds GDELT has asked ad-hoc callers to wait before the next search, or 0."""
    return max(0.0, _gdoc_cool["until"] - time.time())


def gdoc_q(url):
    """A GDELT search address's words and span, for the log."""
    q = parse_qs(urlparse(url).query)
    span = q.get("timespan", [""])[0] or ("from " + q.get("startdatetime", [""])[0][:8] if q.get("startdatetime") else "")
    return q.get("query", [""])[0].replace(" sourcelang:english", "")[:200] + (f", {span}" if span else "")


def gdoc_note(status, what, url, secs=None, n=None):
    """One GDELT search on the Log page as it happens (kind GDELT searches, shown by default), and in the console."""
    q = gdoc_q(url)
    print(datetime.now(TZ).strftime("%H:%M:%S"), f"gdelt search: {what} (searched: {q})", flush=True)
    record("gdelt", "search", status, f"{what}: {q}", url, secs=secs, **({"articles": n} if n is not None else {}))


def gdoc_get(url, tries=3, typed=False):
    """One GDELT search. By default returns the established list/None contract; ``typed``
    returns GDELTResult so refusal, transport, invalid, saturated and empty replies stay distinct."""
    finish = lambda r: r if typed else r.legacy()
    ttl = CFG.get("gdelt", {}).get("search_cache_minutes", 60) * 60
    hit = GDOC_CACHE.get(url)
    if hit and time.time() - hit[0] < ttl:
        cached = hit[1] if isinstance(hit[1], GDELTResult) else GDELTResult(GDOC_SUCCESS if hit[1] else GDOC_EMPTY, hit[1])
        gdoc_note("info", f"{len(cached)} articles, the reply from {int((time.time() - hit[0]) // 60)} min ago reused", url, n=len(cached))
        return finish(GDELTResult(cached.outcome, cached, cached.detail, cached.not_before, cached.legacy_none))
    held = gdelt_not_before()
    if time.time() < held:
        # GDELT refuses an address that keeps asking. While the hold lasts no search goes out, from
        # any feature (a dossier's focus, walled sites, pages, topics); GDELT's files, a service apart, still come.
        gdoc_note("info", f"not sent: GDELT searches held until {datetime.fromtimestamp(held, TZ):%H:%M} after a refusal", url)
        return finish(GDELTResult(GDOC_HELD, detail="GDELT searches are held after a refusal", not_before=held, legacy_none=True))
    for attempt in range(tries):
        gap = gdoc_gap() * (1 + random.random() * .2)        # a little jitter: callers never line up on the second
        with GDOC_LOCK:
            hit = GDOC_CACHE.get(url)                           # asked meanwhile by a caller ahead in line: one request
            if hit and time.time() - hit[0] < ttl:
                cached = hit[1] if isinstance(hit[1], GDELTResult) else GDELTResult(GDOC_SUCCESS if hit[1] else GDOC_EMPTY, hit[1])
                return finish(GDELTResult(cached.outcome, cached, cached.detail, cached.not_before, cached.legacy_none))
            wait = max(_gdoc_last[0] + gap, _gdoc_cool["until"]) - time.time()
            if wait > 0:
                pull_sleep(wait, "GDELT's cooldown after a refusal" if _gdoc_cool["until"] > _gdoc_last[0] + gap
                           else f"GDELT searches are spaced {gap}s apart")
            _gdoc_last[0] = time.time()
            try:
                t0_ = time.time()
                try:
                    _, text = fetch(url)
                finally:
                    _gdoc_last[0] = time.time()
                if not text.lstrip().startswith("{"):
                    if re.search(r"limit requests to one every", text, re.I):
                        raise RuntimeError("429 GDELT asked for searches to be spaced out")
                    detail = text.strip()[:200]
                    GDOC_LOG.append((time.time(), False))
                    gdoc_note("warn", f"GDELT could not run it: {detail}", url, secs=time.time() - t0_)
                    GDOC_NOTE.text = detail
                    return finish(GDELTResult(GDOC_INVALID, detail=detail))
                try:
                    body = json.loads(text)
                    arts = body.get("articles", []) if isinstance(body, dict) else None
                    if not isinstance(arts, list):
                        raise ValueError("JSON reply has no article list")
                except (TypeError, ValueError, json.JSONDecodeError) as e:
                    GDOC_LOG.append((time.time(), False))
                    gdoc_note("warn", f"GDELT sent malformed JSON: {str(e)[:160]}", url, secs=time.time() - t0_)
                    return finish(GDELTResult(GDOC_INVALID, detail=str(e)[:200], legacy_none=True))
                GDOC_LOG.append((time.time(), True))
                _gdoc_cool["step"] = 0.0
                maximum = int((parse_qs(urlparse(url).query).get("maxrecords") or [0])[0] or 0)
                outcome = GDOC_SATURATED if maximum and len(arts) >= maximum else GDOC_SUCCESS if arts else GDOC_EMPTY
                result = GDELTResult(outcome, arts)
                if len(GDOC_CACHE) > 300:
                    for k in [k for k, (t, _) in GDOC_CACHE.items() if time.time() - t >= ttl] or list(GDOC_CACHE)[:100]:
                        GDOC_CACHE.pop(k, None)
                GDOC_CACHE[url] = (time.time(), result)
                gdoc_note("ok", f"{len(arts)} article{'s' if len(arts) != 1 else ''}", url, secs=time.time() - t0_, n=len(arts))
                return finish(result)
            except PullStopped:
                raise
            except Exception as e:
                err = str(e)
                host = urlparse(GDOC).netloc
                if isinstance(e, HTTPError) and e.code == 429 and err.startswith("HTTP Error 429: Cooling down"):
                    _gdoc_cool["until"] = max(_gdoc_cool["until"], HOST_COOL.get(host, 0))
                    result = GDELTResult(GDOC_HELD, detail=err[:200], not_before=_gdoc_cool["until"], legacy_none=True)
                    if attempt == tries - 1:
                        return finish(result)
                    continue
                GDOC_LOG.append((time.time(), False))
                if "429" in err:
                    g = CFG.get("gdelt", {})
                    _gdoc_cool["step"] = min(float(g.get("refusal_cooldown_max", 900)),
                                             _gdoc_cool["step"] * 2 or float(g.get("refusal_cooldown_seconds", 300)))
                    _gdoc_cool["refused"] = time.time()
                    _gdoc_cool["until"] = time.time() + _gdoc_cool["step"]
                    ra = (getattr(e, "headers", None) or {}).get("Retry-After") if isinstance(e, HTTPError) else None
                    if ra and str(ra).strip().isdigit():        # GDELT's own wait, kept between 30 s and 6 h
                        _gdoc_cool["until"] = max(_gdoc_cool["until"], time.time() + min(6 * 3600, max(30, int(ra))))
                    HOST_COOL.pop(host, None)
                    # Any feature's refusal holds every search, as the scheduled pull's does.
                    kv_set("gdelt_not_before", max(gdelt_not_before(), _gdoc_cool["until"], time.time() + float(g.get("refusal_defer_seconds", 6 * 3600))))
                    result = GDELTResult(GDOC_REFUSED, detail=err[:200], not_before=_gdoc_cool["until"], legacy_none=True)
                    gdoc_note("fail", f"refused ({err[:80]}), waiting {_gdoc_cool['step']:.0f}s before the next search", url)
                else:
                    result = GDELTResult(GDOC_TRANSPORT_FAILED, detail=err[:200], legacy_none=True)
                    if isinstance(e, HTTPError) and e.code in (400, 404, 422):
                        result = GDELTResult(GDOC_INVALID, detail=err[:200], legacy_none=True)
                    if result.outcome == GDOC_INVALID or not re.search(r"timed out|reset|Temporary|50[234]", err, re.I):
                        gdoc_note("fail", err[:200], url)
                        return finish(result)
                if attempt == tries - 1:
                    log(f"gdelt search: {err}" + (f", waiting {_gdoc_cool['step']:.0f}s before the next search"
                                                    if result.outcome == GDOC_REFUSED else ""))
                    return finish(result)
                if result.outcome != GDOC_REFUSED:
                    pull_sleep(10 * (attempt + 1), f"GDELT search try {attempt + 2} of {tries} after: {err[:80]}")


def topic_terms(q):
    """'Taiwan, PLA*, Taiwan Strait' -> ['Taiwan', 'PLA*', 'Taiwan Strait']"""
    parts = re.split(r"\s*,\s*|\s+OR\s+", q.strip())
    return list(dict.fromkeys(p.strip(" \"'") for p in parts if len(p.strip(" \"'")) >= 2))


def all_topics():
    """Watched topics: config.json 'topics' plus ones added from the UI or CLI."""
    out = {k: list(v) for k, v in CFG.get("topics", {}).items()}
    for k, v in kv_get("topics", {}).items():
        out.setdefault(k, v)
    return out


# GDELT matches whole words and has no wildcards, so a stem is sent as the words it most often ends:
# assassinat* as assassination and assassinated, vulnerabilit* as vulnerability and vulnerabilities,
# and any other as itself and its plural.
STEM_ENDS = {"at": ("ion", "ed"), "it": ("y", "ies"), "en": ("t", "cy"), "ra": ("tion", "nts"), "an": ("o", "ic")}


def gdelt_forms(t):
    """The words GDELT is asked for in place of one lexicon term."""
    if not t.endswith("*"):
        return [t]
    s = t[:-1].rstrip()
    end = next((e for e in STEM_ENDS if s.lower().endswith(e)), None)
    return [s + x for x in STEM_ENDS[end]] if end else [s, s + "s"]


def gdelt_doc(terms, hours, must=None, max_records=None, tries=3, typed=False, family=False, window=None):
    """GDELT's article search. The default remains a list; ``typed`` preserves each DOC
    outcome and stops a multi-request query at its first unsuccessful request. ``family``: the terms are one packed
    search (gdelt_families), sent as one request; ``window``: (start, end) timestamps in place of the last hours."""
    words = list(dict.fromkeys(w for t in terms for w in gdelt_forms(t)))
    chunks, replies = ([words] if family else gdelt_chunks(words)), []
    for c in chunks:
        got = gdoc_get(gdelt_url(c, hours, must, max_records, window), tries=tries, typed=typed)
        replies.append(got)
        if typed and not got.successful:
            break
    return gdelt_merge(replies)


def gdelt_url(words, hours, must=None, max_records=None, window=None):
    q = " OR ".join(f'"{w}"' if " " in w else w for w in words)
    q = (f"({q})" if len(words) > 1 else q)
    if must:
        must = list(dict.fromkeys(w for t in must for w in gdelt_forms(t)))
        mq = " OR ".join(f'"{w}"' if " " in w else w for w in must)
        q += f" ({mq})" if len(must) > 1 else f" {mq}"
    q += " sourcelang:english"
    span = (f"&startdatetime={datetime.fromtimestamp(window[0], UTC):%Y%m%d%H%M%S}&enddatetime={datetime.fromtimestamp(window[1], UTC):%Y%m%d%H%M%S}"
            if window else f"&timespan={int(hours)}h")
    return (f"{GDOC}?query={quote(q)}&mode=artlist&format=json&sort=datedesc"
            f"&maxrecords={max_records or CFG.get('topic_gdelt_max', 100)}{span}")


def gdelt_split(terms, start, end, depth=0, max_depth=3, partial=None):
    """A saturated window: GDELT returned its record cap, so more articles exist than it gave. The window is halved
    and each half asked again, down to max_depth (8 requests at most); a window still saturated at the smallest is
    kept as partial coverage, named, never taken as complete. Returns (articles, partial windows)."""
    partial = [] if partial is None else partial
    out = []
    mid = (start + end) / 2
    for a, b in ((start, mid), (mid, end)):
        r = gdelt_doc(terms, 0, max_records=250, tries=1, typed=True, family=True, window=(a, b))
        if not r.successful:
            raise RuntimeError(f"GDELT search {r.outcome.replace('_', ' ')}: {r.detail or 'no usable reply'}")
        if r.outcome == GDOC_SATURATED and depth + 1 < max_depth and b - a > 3600:
            more, _ = gdelt_split(terms, a, b, depth + 1, max_depth, partial)
            out += more
        else:
            if r.outcome == GDOC_SATURATED:
                partial.append([round(a), round(b)])
            out += list(r)
    return out, partial


# ---------------------------------------------------------------- the search revolver
# Searches take turns across the services that answer them, like a revolver's chambers: each search
# goes to the next service in turn, so no one service is asked twice running and each stays far
# under its rate limit. A service cooling down after a refusal, or failing half its recent searches,
# is passed over; a search it fails goes on to the next at once, so the search is still answered.
# GDELT returns every outlet's own article, which Piquet then reads; Bing News returns headlines.
REVOLVER = {"next": 0, "seen": {"gdelt": deque(maxlen=20), "gnews": deque(maxlen=20)}, "cool": {"gdelt": 0.0, "gnews": 0.0},
            "used": Counter()}


def _search_gdelt(terms, hours, must, sites=None, every=False):
    if every:
        # A word with a space, hyphen or other mark is quoted: unquoted, GDELT reads "Xi-Trump" as Xi without Trump.
        q = " ".join(f'"{w}"' if re.search(r"[^\w*]", w) else w for w in terms) + " sourcelang:english"
        got = gdoc_get(f"{GDOC}?query={quote(q)}&mode=artlist&format=json&sort=datedesc&maxrecords=75&timespan={int(hours)}h",
                       tries=1)
    else:
        # gdelt_per_search() words or sites a search; every search must answer, or the service failed.
        def site_url(ds):
            q = " OR ".join(f"domain:{d}" for d in ds)
            return (f"{GDOC}?query={quote(f'({q})' if len(ds) > 1 else q)}&mode=artlist&format=json&sort=datedesc"
                    f"&maxrecords=250&timespan={int(hours)}h")
        words = sites or list(dict.fromkeys(w for t in terms for w in gdelt_forms(t)))[:16]
        lists = []
        for c in gdelt_chunks(words):
            got = gdoc_get(site_url(c) if sites else gdelt_url(c, hours, must), tries=1)
            if got is None:
                break
            lists.append(got)
        got = gdelt_merge(lists) if len(lists) == len(gdelt_chunks(words)) else None
    if got is None:
        REVOLVER["cool"]["gdelt"] = max(REVOLVER["cool"]["gdelt"], _gdoc_cool["until"])
    return got


def _search_gnews(terms, hours, must, sites=None, every=False):
    from piquet.pages import gnews_items  # imported when called: defined later
    words = list(dict.fromkeys(t.rstrip("*").strip() for t in terms if t.rstrip("*").strip()))
    q = (" " if every else " OR ").join([f'"{w}"' if " " in w else w for w in words] + [f"site:{d}" for d in sites or []])
    q = f"({q})" if len(words) + len(sites or []) > 1 and not every else q
    if must:
        mw = list(dict.fromkeys(t.rstrip("*").strip() for t in must))
        q += " (" + " OR ".join(f'"{w}"' if " " in w else w for w in mw) + ")"
    try:
        return gnews_items(q, time.time() - hours * 3600, days=max(1, round(hours / 24)))
    except HTTPError as e:
        if e.code in (429, 503):
            REVOLVER["cool"]["gnews"] = time.time() + 1800
        raise


CHAMBERS = {"gdelt": _search_gdelt, "gnews": _search_gnews}


def chamber_ready(c):
    seen = REVOLVER["seen"][c]
    return time.time() >= REVOLVER["cool"][c] and (len(seen) < 6 or sum(seen) / len(seen) >= 0.5)


def revolver(terms, hours, must=None, sites=None, every=False):
    """One search, by the next service in turn that is ready. ("gdelt", GDELT's article list) or
    ("gnews", headline reports); (None, []) when every service failed. sites: search these sites'
    own reports instead of words. every: reports naming every word, not any."""
    names = list(CHAMBERS)
    start = REVOLVER["next"] % len(names)
    REVOLVER["next"] += 1
    order = names[start:] + names[:start]
    ready = [c for c in order if chamber_ready(c)]
    for c in ready or order:
        pull_check()
        try:
            got = CHAMBERS[c](terms, hours, must, sites, every)
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            log(f"search by {c}: {e}")
            got = None
        REVOLVER["seen"][c].append(got is not None)
        if got is not None:
            REVOLVER["used"][c] += 1
            return c, got
    return None, []


GN_READ_MAX = 6  # Search headlines a search reads to settle what they are about


def topic_crawl(name, terms, must=None, gov=False, fetch_max=None, extra=None, found=None):
    """Find and fetch articles on one topic: GDELT search plus a scan of every core
    source's section pages for links whose headline matches. 'must' requires a place name
    as well. Long term lists are searched in chunks, since GDELT caps query length.
    fetch_max: fetch at most that many full articles, newest first; the rest keep GDELT's headline.
    extra: added to every article it saves; {"dossiers": [id]} keeps them to that dossier's focus.
    found: GDELT's answer already searched for it with other topics; no search of its own then."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    from piquet.analysis import compile_terms  # imported when called: defined later
    from piquet.pages import gnews_resolve  # imported when called: defined later
    from piquet.politics import PickMatch  # imported when called: defined later
    REG.load()
    rx = PickMatch(terms)
    mrx = compile_terms(must) if must else None
    hours = CFG.get("topic_hours", 48)
    t0, cands = time.time(), {}
    if threading.get_ident() == PULL["thread"]:
        PULL["topic"] = name  # what Skip this topic skips
    STATE["busy"] = f"topic {name}: searching"
    heads = []
    if found is None:
        found = []
        for k in range(0, len(terms), 8):
            by, got = revolver(terms[k:k + 8], hours, must)
            if by == "gdelt":
                found += got
            elif by == "gnews":
                heads += [dict(a, extra=dict({"via": "topic", "topic": name, "outlet_url": a["extra"].get("outlet_url", "")}, **(extra or {})))
                          for a in got if rx.any.search(a["title"]) and (not mrx or mrx.search(a["title"]))]
    for g in found:
        u = canon(g.get("url", ""))
        h = host_of(u)
        if not u.startswith("http") or blocked(h):
            continue
        s = REG.for_host(h) or {"name": base_domain(h), "domains": [h], "tier": 3}
        try:
            ts = datetime.strptime(g.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
        except ValueError:
            ts = time.time()
        cands.setdefault(u, (s, clean(g.get("title", "")), ts))

    per_src = CFG.get("topic_per_source", 6)

    def scan(src):
        found = []
        for seed in (src.get("seeds") or discover_seeds(src))[:3]:
            try:
                final, text = fetch(seed)
            except Exception:
                continue
            for href, atext in page_links(parse(text), text):
                u = canon(join(final, href), src.get("keep_query", False))
                slug = urlparse(u).path.replace("-", " ").replace("_", " ")
                if (rx.any.search(atext) or rx.any.search(slug)) and (not mrx or mrx.search(atext + " " + slug)) \
                        and is_article(u, src):
                    found.append((u, src, atext))
            if len(found) >= per_src:
                break
        return found[:per_src]

    # Reading every core site's section pages costs as much as a crawl, so it can be turned off.
    pull_check()
    if usage_cfg()["topic_scan"]:
        STATE["busy"] = f"topic {name}: scanning core source pages"
        with ThreadPoolExecutor(max_workers=CFG.get("workers", 4)) as ex:
            for found in ex.map(scan, REG.tier(1)):
                for u, s, atext in found:
                    cands.setdefault(u, (s, atext, None))
    c = db()
    have = {r[0] for r in c.execute("SELECT url FROM articles WHERE published>=?",
                                    (time.time() - hours * 3600,))}
    todo = [(u, v) for u, v in cands.items() if u not in have]
    max_age = time.time() - hours * 3600
    later = []
    if fetch_max is not None and len(todo) > fetch_max:
        todo.sort(key=lambda x: -(x[1][2] or time.time()))
        todo, later = todo[:fetch_max], todo[fetch_max:]

    def one(item):
        u, (s, title, ts) = item
        try:
            final, text = fetch(u)
            a = extract(canon(final, s.get("keep_query", False)), text, s, title)
        except Exception:
            a = None
        if a:
            a.pop("links", None)
            if a["est"] == 2 and ts:
                a["published"], a["est"] = ts, 0
            if a["est"] == 2 or a["published"] < max_age:
                return None
            full = " ".join([a["title"], a["descr"], a["body"][:3000]])
            if not rx.search(full) or (mrx and not mrx.search(full)):
                return None
        elif ts and rx.any.search(title):
            # The page would not load. Keep GDELT's headline as a title-only item.
            a = {"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u, "source": s["name"],
                 "title": title, "descr": "", "lede": title, "body": "", "section": "",
                 "published": ts, "fetched": 0, "est": 0, "tier": s.get("tier", 3)}
        else:
            return None
        a["extra"] = dict({"via": "topic", "topic": name}, **(extra or {}))
        return a

    pull_check()
    STATE["busy"] = f"topic {name}: fetching {len(todo)} articles"
    with ThreadPoolExecutor(max_workers=CFG.get("topic_fetch_workers", 8)) as ex:
        arts = [a for a in ex.map(one, todo) if a]
    pull_check()
    for u, (s, title, ts) in later:
        if ts and ts >= max_age and rx.any.search(title) and (not mrx or mrx.search(title)):
            arts.append({"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u, "source": s["name"],
                         "title": title, "descr": "", "lede": title, "body": "", "section": "", "published": ts,
                         "fetched": 0, "est": 0, "tier": s.get("tier", 3), "extra": dict({"via": "topic", "topic": name}, **(extra or {}))})
    # A Google headline that names only words shared with other picks (an archbishop, a diocese) is read,
    # so its text can say which faith or sport it is: a few a search, each costing about three pages.
    unsure = [a for a in heads if rx.own and not rx.own.search(a["title"]) and a["url"] not in have]
    # Those past the few read now are left unsaved, so the next search finds and reads them.
    heads = [a for a in heads if a not in unsure]
    for a in unsure[:GN_READ_MAX]:
        pull_check()
        real = gnews_resolve(a["url"])
        if not real:
            continue
        try:
            final, text = fetch(real)
            h = host_of(final)
            src = REG.for_host(h) or {"name": a["source"], "domains": [h], "tier": a.get("tier", 2)}
            x = extract(canon(final, src.get("keep_query", False)), text, src, a["title"])
        except (PullStopped, DataCapReached):
            raise
        except Exception:
            x = None
        if x and rx.search(" ".join([x["title"], x["descr"], x["body"][:3000]])):
            x.pop("links", None)
            x["source"], x["extra"] = src["name"], a["extra"]
            arts.append(x)
    arts += [a for a in heads if a["url"] not in have]
    head_doms = [base_domain(host_of(a["extra"]["outlet_url"])) for a in heads if a["extra"]["outlet_url"]]
    with c:
        save_articles(c, arts)
    runs = kv_get("topic_runs", {})
    # The outlets the search turned up, so a page can suggest the ones Piquet does not read yet.
    doms = Counter(base_domain(host_of(u)) for u in cands) + Counter(head_doms)
    runs[name] = {"at": time.time(), "terms": terms, "found": len(cands) + len(heads), "new": len(arts),
                  "secs": round(time.time() - t0), "domains": dict(doms.most_common(25)), "private": bool(extra)}
    kv_set("topic_runs", runs)
    log(f"topic '{name}': {len(cands) + len(heads)} matching links, {len(arts)} new articles in {time.time() - t0:.0f}s")
    return len(arts)


def walled_cycle():
    """Core sources whose pages and sitemaps are both walled. Pull their recent headlines
    from GDELT's index by domain. Each item links to the outlet's own article."""
    REG.load()
    health = kv_get("health", {})
    walled = [s for s in REG.tier(1) if (h := health.get(s["name"])) and h.get("walled")]
    if not walled:
        return 0
    hours = CFG.get("walled_hours", 24)
    by_dom = {d: s for s in walled for d in s["domains"][:1]}
    doms, total, c = list(by_dom), 0, db()
    for k in range(0, len(doms), 8):
        group = doms[k:k + 8]
        by, items = revolver([], hours, sites=group)
        if by is None:
            # Every service refused. Stop here instead of hammering them, and run again in
            # 30 minutes rather than the usual 3 hours.
            left = len(doms) - k
            log(f"walled lookup: every search service refused, {left} domains wait for the retry in 30 minutes")
            STATE["stamp:walled"] = time.time() - 3 * 3600 + 1800
            break
        arts = []
        if by == "gnews":
            # Google's headlines, each under the walled site it came from.
            for a in items:
                s = REG.for_host(host_of(a["extra"].get("outlet_url") or ""))
                if s and s in walled and len(a["title"]) >= 15:
                    arts.append(dict(a, source=s["name"], tier=s.get("tier", 1), extra={"via": "gnews-site"}))
            items = []
        for g in items:
            u = canon(g.get("url", ""))
            s = REG.for_host(host_of(u))
            title = clean(g.get("title", ""))
            if not s or s not in walled or len(title) < 15:
                continue
            try:
                ts = datetime.strptime(g["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
            except (KeyError, ValueError):
                continue
            arts.append({"id": hashlib.sha1(u.encode()).hexdigest()[:16], "url": u,
                         "source": s["name"], "title": title, "descr": "", "lede": title,
                         "body": "", "section": "", "published": ts, "fetched": 0, "est": 0,
                         "tier": s.get("tier", 1), "extra": {"via": "gdelt-domain"}})
        with c:
            save_articles(c, arts)
        total += len(arts)
    log(f"walled sources: {len(walled)} checked by search, {total} headlines")
    return total



def topics_presearch(tops):
    """Small watched topics searched together, as many as fit in eight words, instead of one search
    each. Each topic gets the results whose headline or link names its words, plus those naming no
    topic's (GDELT matched them in the text); each article it fetches is checked for its words again.
    Returns {topic: results} for the topics searched this way."""
    from piquet.analysis import compile_terms  # imported when called: defined later
    groups, cur = [], []
    for name, terms in tops.items():
        if len(terms) > 4:
            continue
        if sum(len(t) for _, t in cur) + len(terms) > 8:
            groups.append(cur)
            cur = []
        cur.append((name, terms))
    groups.append(cur)
    out, hours = {}, CFG.get("topic_hours", 48)
    for g in [g for g in groups if len(g) > 1]:
        pull_check()
        STATE["busy"] = f"topics: searching GDELT for {', '.join(n for n, _ in g)}"
        found = gdelt_doc([t for _, terms in g for t in terms], hours, max_records=250)
        rxs = {n: compile_terms(terms) for n, terms in g}
        hay = lambda x: x.get("title", "") + " " + urlparse(x.get("url", "")).path.replace("-", " ").replace("_", " ")
        hits = {n: [x for x in found if rx.search(hay(x))] for n, rx in rxs.items()}
        rest = [x for x in found if not any(rx.search(hay(x)) for rx in rxs.values())]
        out.update({n: hits[n] + rest for n in rxs})
    return out


def topics_cycle():
    tops = all_topics()
    pre = topics_presearch(tops)
    for name, terms in tops.items():
        try:
            topic_crawl(name, terms, found=pre.get(name))
        except TopicSkipped:
            record("pull", "topics", "skip", f"Topic {name} skipped by you")
            log(f"topics: {name} skipped by you, going on to the next topic")
        finally:
            PULL.update(topic="", skip="")


def watch_topic(q, on=True):
    t = kv_get("topics", {})
    if on:
        t[q] = topic_terms(q)
    else:
        t.pop(q, None)
    kv_set("topics", t)


# What this file adds, for `from piquet.sources import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
