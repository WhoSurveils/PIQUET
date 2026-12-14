"""Keeping and letting go: each event's picture, the purge of old data, and reports saved and exported.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import base64, hashlib, html, json, os, re, shutil, time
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

_SHARED = set(globals())


# ================================================================ article pictures: each event's picture
# Picking and keeping each event's picture. Fetching, sizing and redrawing pictures are in piquet/core.py.
def image_data(u, fetch=True):
    """A picture as a data: URI for the PDF, or "" when it is refused: not a JPEG, PNG or WebP, over
    IMG_MAX (IMG_BIG_MAX for a WebP or PNG), smaller than a thumbnail, shaped like a banner, or the same picture an outlet puts on
    three or more different stories (its logo or default card). Each is fetched once and kept in
    data/pics, a refusal too, so the PDF, the page and a restart never fetch it again."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    if u in IMG_CACHE:
        return IMG_CACHE[u]
    if not fetch and not pic_held(u):
        return ""
    os.makedirs(PIC_DIR, exist_ok=True)
    base = os.path.join(PIC_DIR, hashlib.sha1(u.encode()).hexdigest()[:24])
    for ext, mime in ((".jpg", "image/jpeg"), (".png", "image/png"), (".no", "")):
        if os.path.exists(base + ext):
            if not mime:
                return ""
            with open(base + ext, "rb") as f:
                out = f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")
            break
    else:
        raw, mime = b"", ""
        if img_url_ok(u) and db().execute("SELECT COUNT(DISTINCT title) FROM articles WHERE image=?", (u,)).fetchone()[0] < 3:
            try:
                got = fetch_image(u)
                big = got[:4] in (b"RIFF", b"\x89PNG")
                wh = img_size(got) if len(got) <= (IMG_BIG_MAX if big else IMG_MAX) else None
                if wh and (got[:4] == b"RIFF" or (big and len(got) > IMG_MAX)):
                    got = redraw_jpeg(got, "image/webp" if got[:4] == b"RIFF" else "image/png") or b""
                    wh = img_size(got) if got[:3] == b"\xff\xd8\xff" and len(got) <= IMG_MAX else None
                if wh and wh[0] >= 240 and wh[1] >= 120 and 0.5 <= wh[0] / wh[1] <= 3.2:
                    raw, mime = got, "image/png" if got[:4] == b"\x89PNG" else "image/jpeg"
                    if usage_cfg().get("pic_light") and (wh[0] > PIC_LIGHT_W or len(raw) > PIC_LIGHT_BYTES):
                        # Lighter pictures: kept at the size a PDF prints them, so every brief carries less.
                        small = redraw_jpeg(raw, mime, PIC_LIGHT_W, PIC_LIGHT_Q)
                        if small and small[:3] == b"\xff\xd8\xff" and len(small) < len(raw):
                            raw, mime = small, "image/jpeg"
            except DataCapReached:
                return ""  # not a refusal: asked again once the cap clears
            except Exception as e:
                log(f"picture {u[:80]}: {e}")
        with open(base + (".png" if mime == "image/png" else ".jpg" if mime else ".no"), "wb") as f:
            f.write(raw)
        if not mime:
            return ""
        out = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    for old in list(IMG_CACHE)[:-23]:
        IMG_CACHE.pop(old, None)
    IMG_CACHE[u] = out
    return out
@counted_as("pictures")
def event_image(r, fetch=True):
    """The event's picture as a data: URI, or "". The headline article's share image comes first, then
    its other articles'. A headline article never read in full (a headline from GDELT or a sitemap) is
    read once for it. Nothing when pictures are off under Data use. fetch False: only pictures on disk."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    if not usage_cfg()["pictures"]:
        return ""
    urls = list(dict.fromkeys(u for u in [r.get("headline_url")] + [m.get("url") for m in r.get("members") or []]
                              if u and "news.google.com" not in u))[:12]
    if not urls:
        return ""
    c = db()
    imgs = dict(c.execute(f"SELECT url, image FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls).fetchall())
    for u in urls:
        if imgs.get(u):
            got = image_data(imgs[u], fetch)
            if got:
                return got
    hu = urls[0]
    if fetch and imgs.get(hu) is None and hu not in IMG_TRIED and not standby():
        IMG_TRIED.add(hu)
        try:
            final, text = core.fetch(hu)  # the fetch argument above is a yes or no, not the function
            pg = parse(text)
            img = page_image(final, pg.meta, ld_article(pg.jsonld))
        except Exception as e:
            log(f"picture for {hu[:80]}: {e}")
            img = ""
        with c:
            c.execute("UPDATE articles SET image=? WHERE url=?", (img, hu))
        if img:
            return image_data(img)
    return ""
def pic_for(iid, u="", fetch=True):
    """(type, bytes) of the picture the page shows for an event: a Flash or Immediate one in the live
    picture, or else the article at u, or the event's first article, when Piquet holds it (an aged-out
    brief or handoff event, a trace's report). None when there is none. fetch False: only a picture
    already on disk (the editorial's Photos panel lists many at once and must not download any)."""
    r = PICTURE.get("index", {}).get(iid) or PICTURE.get("pindex", {}).get(iid)
    if r:
        if r["level"] not in IMG_LEVELS:
            return None
    else:
        # An event is named after its earliest article, so an aged-out one is still found by its id.
        first = db().execute("SELECT url FROM articles WHERE id=?", (iid,)).fetchone() if iid else None
        held = u and db().execute("SELECT 1 FROM articles WHERE url=? UNION SELECT 1 FROM trace_docs WHERE url=?", (u, u)).fetchone()
        urls = [x for x in (u if held else "", first[0] if first else "") if x]
        if not urls:
            return None
        r = {"headline_url": urls[0], "members": [{"url": x} for x in urls[1:]]}
    d = event_image(r, fetch)
    if not d:
        return None
    head, b64 = d.split(",", 1)
    return head[5:].split(";")[0], base64.b64decode(b64)


# ================================================================ purge

def dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


_DISK = {"at": 0, "mb": 0}


def disk_mb():
    """The data folder's size on disk in MB, measured at most every 5 minutes for the top bar."""
    if time.time() - _DISK["at"] > 300:
        _DISK.update(at=time.time(), mb=round(dir_size(DATA) / 1e6))
    return _DISK["mb"]


def storage():
    return {"db": sum(os.path.getsize(DB_PATH + s) for s in ("", "-wal", "-shm") if os.path.exists(DB_PATH + s)),
            "chrome": dir_size(os.path.join(DATA, "chrome")), "data": dir_size(DATA),
            "articles": db().execute("SELECT COUNT(*) FROM articles").fetchone()[0],
            "handoffs": db().execute("SELECT COUNT(*) FROM handoffs").fetchone()[0],
            "fingerprints": fp_bytes(),
            "last_purge": kv_get("last_purge")}


CHROME_CACHE = ("Cache", "Code Cache", "GPUCache", "GraphiteDawnCache", "GrShaderCache", "ShaderCache",
                "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache", "Service Worker", "OptimizationGuideModelsManifest",
                "optimization_guide_model_store", "component_crx_cache", "extensions_crx_cache",
                "Crashpad", "Crash Reports", "BrowserMetrics", "blob_storage", "Safe Browsing",
                "segmentation_platform", "GrShaderCache", "Download Service")


def as_int(v, default):
    """A stored setting as a whole number, or the default when it is missing or not a number."""
    try:
        return int(float(v)) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def keep_days(p):
    """Days of headline references to keep. A stored value outside 3 to 365 is not trusted: it
    falls back to the default instead of purging (a negative one once meant deleting everything)."""
    d = as_int(p.get("retention_days"), 0)
    return d if 3 <= d <= 365 else as_int(CFG.get("retention_days"), 30)


def purge(days=None, deep=False):
    """Delete old articles, briefs and crawl history, clear Chrome's caches (cookies stay,
    so passed bot checks are kept) and compact the database. Handoff reports are never deleted."""
    from piquet.settings import usage_cfg  # imported when called: defined later
    p = profile()
    days = max(3, days or keep_days(p))
    before = storage()
    cut = time.time() - days * 86400
    trash_expire()     # what has sat in Recently deleted past TRASH_DAYS (its own connection, before this one writes)
    c = db()
    stars_tables(c)
    keep = "url NOT IN (SELECT url FROM star_urls)"
    with c:
        c.execute(f"DELETE FROM articles WHERE published < ? AND {keep}", (cut,))
        c.execute("DELETE FROM seen WHERE ts < ?", (cut,))
        c.execute("DELETE FROM wire WHERE ts < ?", (cut,))
        c.execute("DELETE FROM briefs WHERE created < ? AND id NOT IN (SELECT id FROM stars WHERE kind='brief')", (time.time() - max(days, 60) * 86400,))
        c.execute("DELETE FROM briefs WHERE kind='CUR' AND created < ? AND id NOT IN (SELECT id FROM stars WHERE kind='brief')", (time.time() - 7 * 86400,))
        c.execute("DELETE FROM candidates WHERE status='rejected' AND checked < ?", (cut,))
        c.execute("DELETE FROM reports WHERE created < ? AND id NOT IN (SELECT id FROM stars WHERE kind='report')", (time.time() - max(days, 90) * 86400,))
        c.execute("DELETE FROM events WHERE ts < ?", (time.time() - 14 * 86400,))
        # Incidents keep their own 180 days for the theater maps, whatever the articles' retention.
        c.execute("DELETE FROM incidents WHERE ts < ?", (time.time() - INCIDENT_DAYS * 86400,))
        c.execute("DELETE FROM shortlinks WHERE ts < ?", (time.time() - 90 * 86400,))
        # Article text is the bulk. Past a few days only a reference stays: headline, link, outlet and time.
        c.execute("UPDATE articles SET body = '', descr = '', lede = substr(lede, 1, 200) "
                  f"WHERE published < ? AND (length(body) > 0 OR length(descr) > 0 OR length(lede) > 200) AND {keep}",
                  (time.time() - usage_cfg()["full_days"] * 86400,))
    for k in [r[0] for r in c.execute("SELECT k FROM kv WHERE k LIKE 'seeds:%' OR k LIKE 'sitemaps:%' "
                                       "OR k LIKE 'feeds:%' OR k LIKE 'feedhttp:%'")]:
        v = kv_get(k)
        # A source check can leave null here (feeds: is cleared before a fresh look). Old or empty both go.
        if not isinstance(v, dict) or time.time() - v.get("ts", 0) > 14 * 86400:
            with c:
                c.execute("DELETE FROM kv WHERE k=?", (k,))
    for root, dirs, _ in os.walk(os.path.join(DATA, "chrome")):
        for d in list(dirs):
            if d in CHROME_CACHE:
                shutil.rmtree(os.path.join(root, d), ignore_errors=True)
                dirs.remove(d)
    # Pictures (and refusals) older than a Flash or Immediate event lives.
    for f in os.listdir(PIC_DIR) if os.path.isdir(PIC_DIR) else []:
        fp = os.path.join(PIC_DIR, f)
        if time.time() - os.path.getmtime(fp) > PIC_DAYS * 86400:
            os.remove(fp)
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.execute("VACUUM")
    # VACUUM in WAL mode writes the whole database into the log. Fold it back and empty the log.
    busy = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    c.close()
    if busy:
        wal = os.path.getsize(DB_PATH + "-wal") if os.path.exists(DB_PATH + "-wal") else 0
        record("purge", "purge", "warn", f"The database log could not be emptied, another reader had it open. "
               f"{wal / 1e6:.0f} MB stays on disk until the next purge.")
    FEAT.clear()
    after = storage()
    kv_set("last_purge", {"at": time.time(), "freed": max(0, before["data"] - after["data"]), "days": days})
    log(f"purge: kept {days} days, freed {(before['data'] - after['data']) / 1e6:.0f} MB")
    record("purge", "purge", "ok", f"Kept {days} days, freed {(before['data'] - after['data']) / 1e6:.0f} MB. "
           f"Data folder now {after['data'] / 1e6:.0f} MB, database {after['db'] / 1e6:.0f} MB")
    return {"before": before, "after": storage()}


def fp_bytes():
    """The fingerprint store's size on disk: kept apart from the size cap, which the purge cannot shrink it to meet."""
    return sum(os.path.getsize(FP_PATH + s) for s in ("", "-wal", "-shm") if os.path.exists(FP_PATH + s))


# ---------------------------------------------------------------- stars and the size limits
# Whatever is starred is never purged, by retention or by a size limit. Past its limit the data folder loses its
# oldest items first, whatever their kind; the fingerprints have a limit of their own. A starred event keeps the
# articles it held when it was starred, and those articles keep their fingerprints.
STAR_KINDS = {"article": "Article", "event": "Event", "brief": "Brief", "report": "Report", "handoff": "Handoff",
              "trace": "Trace or profile", "prose": "PROSE edition", "issue": "PROSE issue", "graphic": "Infographic",
              "map": "Map"}
SIZE_CAP_MB = 1500
FP_CAP_MB = 1500


def stars_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS stars(kind TEXT, id TEXT, label TEXT, at REAL, PRIMARY KEY(kind, id))")
    c.execute("CREATE TABLE IF NOT EXISTS star_urls(kind TEXT, id TEXT, url TEXT, PRIMARY KEY(kind, id, url))")
    c.execute("CREATE INDEX IF NOT EXISTS ix_star_url ON star_urls(url)")


def size_cap():
    return max(200, as_int(profile().get("max_data_mb"), CFG.get("max_data_mb", SIZE_CAP_MB))) * 1e6


def fp_cap():
    return max(100, as_int(profile().get("fp_max_mb"), CFG.get("fp_max_mb", FP_CAP_MB))) * 1e6


def star_set(kind, sid, on=True, label="", urls=None):
    """Star or unstar one thing. An event keeps the articles it holds now; an article is starred by its link."""
    if kind not in STAR_KINDS:
        raise ValueError("That can't be starred.")
    sid = str(sid or "")[:400]
    if not sid:
        raise ValueError("Nothing to star.")
    if kind == "event" and urls is None:
        ev = PICTURE.get("index", {}).get(sid) or PICTURE.get("pindex", {}).get(sid) or {}
        urls = [m.get("url") for m in ev.get("members") or [] if m.get("url")]
        label = label or ev.get("headline") or ""
    urls = [sid] if kind == "article" else [u for u in (urls or []) if u][:2000]
    c = db()
    try:
        with c:
            stars_tables(c)
            c.execute("DELETE FROM star_urls WHERE kind=? AND id=?", (kind, sid))
            if on:
                c.execute("INSERT OR REPLACE INTO stars VALUES(?,?,?,?)", (kind, sid, str(label or "")[:200], time.time()))
                c.executemany("INSERT OR IGNORE INTO star_urls VALUES(?,?,?)", [(kind, sid, u) for u in urls])
            else:
                c.execute("DELETE FROM stars WHERE kind=? AND id=?", (kind, sid))
    finally:
        c.close()
    return stars_view()


def stars_of(kind=None):
    c = db()
    try:
        stars_tables(c)
        rows = c.execute("SELECT kind, id, label, at FROM stars" + (" WHERE kind=?" if kind else "") + " ORDER BY at DESC",
                         (kind,) if kind else ()).fetchall()
    finally:
        c.close()
    return [{"kind": k, "id": i, "label": l, "at": a, "what": STAR_KINDS.get(k, k)} for k, i, l, a in rows]


def star_urls():
    c = db()
    try:
        stars_tables(c)
        return {r[0] for r in c.execute("SELECT url FROM star_urls")}
    finally:
        c.close()


def stars_view():
    """Every star, the limits, and whether the starred things alone pass the limit (they are never deleted)."""
    st = stars_of()
    sb = starred_bytes()
    return {"stars": st, "kinds": STAR_KINDS, "cap": size_cap(), "fp_cap": fp_cap(), "used": capped_size(), "fp_used": fp_bytes(),
            "starred_bytes": sb, "over": sb > size_cap(), "last": kv_get("cap_purge")}


def _files_under(root, keep=()):
    """(time, bytes, path) of each top-level entry under root: a file, or a folder and its .json twin together."""
    out = []
    if not os.path.isdir(root):
        return out
    names = os.listdir(root)
    for n in names:
        fp = os.path.join(root, n)
        stem = n[:-5] if n.endswith(".json") else n
        if n.endswith(".json") and stem in names and os.path.isdir(os.path.join(root, stem)):
            continue                       # counted with its folder
        if stem in keep:
            continue
        paths = [fp] + ([os.path.join(root, stem + ".json")] if os.path.isdir(fp) and stem + ".json" in names else [])
        try:
            t = os.path.getmtime(paths[-1]) if not os.path.isdir(paths[-1]) else _newest(paths[-1])
            b = sum(dir_size(x) if os.path.isdir(x) else os.path.getsize(x) for x in paths)
        except OSError:
            continue
        out.append((t, b, stem, paths))
    return out


def _newest(folder):
    """When a folder's contents were last written: its own time changes only when a file is added or removed."""
    t = 0
    for dp, _, files in os.walk(folder):
        for f in files:
            try:
                t = max(t, os.path.getmtime(os.path.join(dp, f)))
            except OSError:
                pass
    return t or os.path.getmtime(folder)


def _rm(paths):
    for x in paths:
        if os.path.isdir(x):
            shutil.rmtree(x, ignore_errors=True)
        else:
            try:
                os.remove(x)
            except OSError:
                pass


def purge_units():
    """Everything the size limit may delete, unstarred, as (time, bytes, kind, id, delete): article days, briefs,
    reports, handoffs, traces, PROSE editions and issues, infographics, maps, and the caches and logs on disk."""
    stars = {}
    for x in stars_of():
        stars.setdefault(x["kind"], set()).add(x["id"])
    out = []
    c = db()
    try:
        stars_tables(c)
        for d, b in c.execute("SELECT CAST(published / 86400 AS INT), SUM(length(coalesce(title,'')) + length(coalesce(descr,'')) + "
                              "length(coalesce(lede,'')) + length(coalesce(body,'')) + length(url) + 160) FROM articles "
                              "WHERE url NOT IN (SELECT url FROM star_urls) GROUP BY 1"):
            if d is not None:
                out.append((d * 86400.0, b or 0, "articles", d, lambda d=d: _sql(
                    "DELETE FROM articles WHERE CAST(published / 86400 AS INT) = ? AND url NOT IN (SELECT url FROM star_urls)", (d,))))
        for tbl, kind, col in (("briefs", "brief", "created"), ("reports", "report", "created"), ("handoffs", "handoff", "created"),
                               ("traces", "trace", "created")):
            for i, t, b in c.execute(f"SELECT id, {col}, length(data) FROM {tbl}"):
                if i in stars.get(kind, ()):
                    continue
                if kind == "trace":
                    b = (b or 0) + (c.execute("SELECT SUM(length(data)) FROM trace_docs WHERE trace=?", (i,)).fetchone()[0] or 0)
                    fn = lambda i=i: (_sql("DELETE FROM trace_docs WHERE trace=?", (i,)), _sql("DELETE FROM traces WHERE id=?", (i,)))
                else:
                    fn = lambda tbl=tbl, i=i: _sql(f"DELETE FROM {tbl} WHERE id=?", (i,))
                out.append((t or 0, b or 0, kind, i, fn))
    finally:
        c.close()
    enc = os.path.join(DATA, "encyclopedia")
    if os.path.isdir(enc):
        for sub in os.listdir(enc):
            root = os.path.join(enc, sub)
            if not os.path.isdir(root):
                continue
            kind = "issue" if sub == "builds" else "prose"
            keep = {k.split("/", 1)[1] for k in stars.get(kind, ()) if k.startswith(sub + "/")}
            for t, b, stem, paths in _files_under(root, keep):
                out.append((t, b, kind, f"{sub}/{stem}", lambda paths=paths: _rm(paths)))
    for folder, kind in (("graphics", "graphic"), ("maps", "map")):
        for t, b, stem, paths in _files_under(os.path.join(DATA, folder), stars.get(kind, set())):
            out.append((t, b, kind, stem, lambda paths=paths: _rm(paths)))
    # Caches and logs Piquet can do without: copies of editorials, PDFs, pictures, saved network replies, snapshots.
    for folder in ("pubcache", "pics", "baselines", "traffic"):
        root = os.path.join(DATA, folder)
        for dp, _, files in os.walk(root) if os.path.isdir(root) else []:
            for f in files:
                fp = os.path.join(dp, f)
                if fp.endswith(("index.jsonl", ".lock")):
                    continue
                try:
                    out.append((os.path.getmtime(fp), os.path.getsize(fp), folder, os.path.relpath(fp, DATA), lambda fp=fp: _rm([fp])))
                except OSError:
                    pass
    return sorted(out, key=lambda x: x[0])


def _sql(q, a=()):
    c = db()
    try:
        with c:
            c.execute(q, a)
    finally:
        c.close()


def starred_bytes():
    """What the starred things take up, roughly: their rows and their files."""
    total = 0
    c = db()
    try:
        stars_tables(c)
        total += c.execute("SELECT SUM(length(coalesce(title,'')) + length(coalesce(body,'')) + length(coalesce(lede,'')) + length(url) + 160) "
                           "FROM articles WHERE url IN (SELECT url FROM star_urls)").fetchone()[0] or 0
        for tbl, kind in (("briefs", "brief"), ("reports", "report"), ("handoffs", "handoff"), ("traces", "trace")):
            total += c.execute(f"SELECT SUM(length(data)) FROM {tbl} WHERE id IN (SELECT id FROM stars WHERE kind=?)", (kind,)).fetchone()[0] or 0
        files = [(r[0], r[1]) for r in c.execute("SELECT kind, id FROM stars WHERE kind IN ('prose', 'issue', 'graphic', 'map')")]
    finally:
        c.close()
    for kind, sid in files:
        root = os.path.join(DATA, "encyclopedia") if kind in ("prose", "issue") else os.path.join(DATA, "graphics" if kind == "graphic" else "maps")
        base = os.path.join(root, sid)
        for x in (base, base + ".json"):
            if os.path.isdir(x):
                total += dir_size(x)
            elif os.path.isfile(x):
                total += os.path.getsize(x)
    return total


def cap_purge(cap=None):
    """Bring the data folder under its limit: its oldest unstarred items go first, whatever their kind, then the
    database is compacted. Starred things never go; when they alone pass the limit, that is said."""
    cap = cap or size_cap()
    removed, freed, rounds = {}, 0, 0
    while capped_size() > cap and rounds < 3:
        rounds += 1
        need = capped_size() - cap * 0.95
        got = 0
        for t, b, kind, iid, fn in purge_units():
            if got >= need:
                break
            try:
                fn()
            except Exception as e:
                log(f"size limit: {kind} {iid} left ({e})")
                continue
            got += b
            removed[kind] = removed.get(kind, 0) + 1
        if not got:
            break
        freed += got
        c = db()
        try:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            c.execute("VACUUM")
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            c.close()
    sb = starred_bytes()
    st = {"at": time.time(), "removed": removed, "freed": freed, "size": capped_size(), "cap": cap, "starred": sb, "over": sb > cap}
    kv_set("cap_purge", st)
    if removed:
        record("purge", "size limit", "ok", f"Over the {cap / 1e6:.0f} MB limit: deleted the oldest " +
               ", ".join(f"{n} {k}" for k, n in removed.items()) + f". Data folder now {st['size'] / 1e6:.0f} MB.")
    if st["size"] > cap:
        record("purge", "size limit", "warn", f"Still over the {cap / 1e6:.0f} MB limit at {st['size'] / 1e6:.0f} MB: "
               + (f"starred things alone take {sb / 1e6:.0f} MB and are never deleted. Unstar some, or raise the limit."
                  if sb > cap else "what is left is starred, or data Piquet needs to run (maps, place names, baselines). Raise the limit."))
    return st


def fp_cap_purge(cap=None):
    """Bring the fingerprints under their own limit: the oldest first, a starred article's kept."""
    from piquet.fingerprints import fp_db, fp_purge  # imported when called: defined later
    cap = cap or fp_cap()
    size = fp_bytes()
    if size <= cap:
        return {"removed": 0}
    keep = star_urls()
    c = fp_db()
    try:
        n = c.execute("SELECT COUNT(*) FROM fp_articles").fetchone()[0] or 1
        want = int((size - cap * 0.95) / max(1, size / n)) + 1
        ids = []
        for i, url in c.execute("SELECT id, url FROM fp_articles ORDER BY first_seen"):
            if url not in keep:
                ids.append(i)
                if len(ids) >= want:
                    break
    finally:
        c.close()
    return fp_purge("ids", ids=ids) if ids else {"removed": 0}


def capped_size():
    """The data folder as the size cap counts it: all of it but the fingerprints."""
    return dir_size(DATA) - fp_bytes()


def purge_cycle():
    """Daily purge, then the size limits: past its limit the data folder loses its oldest unstarred items, and the
    fingerprints theirs; on a disk running short, retention is halved first."""
    p = profile()
    cap = size_cap()
    last = (kv_get("last_purge") or {}).get("at", 0)
    hv = host_view()
    low = hv["disk_free"] < hv["limits"]["min_disk_mb"] * 1e6
    if time.time() - last > 86400 or capped_size() > cap or low:
        try:
            from piquet.mapstudio import tiles_purge  # imported when called: defined later
            tiles_purge()   # map tiles seen long ago and kept for no offline area
        except Exception as e:
            log(f"purge: map tiles left ({e})")
        purge()
        if low:
            purge(days=max(3, keep_days(p) // 2))
    if capped_size() > cap:
        cap_purge(cap)
    if fp_bytes() > fp_cap():
        fp_cap_purge()


# ================================================================ reports (save and export)

REPORT_SECTIONS = [("foryou", "For you"), ("bluf", "Bottom line"), ("priority", "Priority events"),
                   ("hot", "Hot topics"), ("war", "War Room"), ("cip", "CIP near you"),
                   ("modules", "Your pages"), ("wire", "The Wire")]


def build_report(opts, p):
    """A report from the reader's choices. Every line keeps its outlet and link."""
    from piquet.briefs import dtg  # imported when called: defined later
    sections = opts.get("sections") or [k for k, _ in REPORT_SECTIONS]
    hours = float(opts.get("hours") or 24)
    mine = opts.get("scope", "mine") == "mine"
    cut = time.time() - hours * 3600
    idx, hay = PICTURE.get("index", {}), PICTURE.get("hay", {})
    evs = [r for r in PICTURE.get("clusters", []) if r["last_seen"] >= cut]
    scored = [(r, tailor(r, p, hay.get(r["id"], ""))) for r in evs]
    if mine:
        scored.sort(key=lambda x: (-(x[0]["score"] + x[1]["boost"])))
    out = {"title": opts.get("title") or f"Piquet report {datetime.now(TZ):%d %b %Y %H%M}",
           "created": time.time(), "dtg": dtg(time.time()), "hours": hours, "scope": "mine" if mine else "all",
           "profile": {k: p.get(k) for k in ("city", "state", "country", "priorities")}, "sections": []}

    shown = set()

    def fresh(pairs, cap):
        """The first `cap` events not already listed in an earlier section."""
        out = []
        for r, t in pairs:
            if r["id"] not in shown and len(out) < cap:
                shown.add(r["id"])
                out.append(ev_line(r, t))
        return out

    def ev_line(r, t=None):
        return {"id": r["id"], "level": r["level"], "headline": r["headline"], "source": r["headline_source"],
                "url": r["headline_url"], "n_sources": r["n_sources"], "n_reports": r["n_reports"],
                "where": ", ".join(r["countries"][:3]) or ", ".join(r["regions"]), "bluf": r["bluf"],
                "why": (t or {}).get("local") and f"Mentions your {t['local']}" or
                       ((t or {}).get("pri") and "Matches " + ", ".join(t["pri"])) or ""}

    for s in sections:
        if s == "foryou":
            items = fresh(((r, t) for r, t in scored if t["local"] or t["pri"]), 12)
            out["sections"].append({"id": s, "title": "For you", "events": items})
        elif s == "bluf":
            items = fresh(((r, t) for r, t in scored if r["n_sources"] >= 2), 8)
            out["sections"].append({"id": s, "title": "Bottom line", "events": items})
        elif s == "priority":
            items = fresh(((r, t) for r, t in scored if r["level"] in ("FLASH", "IMMEDIATE")), 20)
            out["sections"].append({"id": s, "title": "Flash and Immediate events", "events": items})
        elif s == "hot":
            out["sections"].append({"id": s, "title": "Hot topics", "topics": [
                {k: h[k] for k in ("name", "events", "sources", "recent", "trend", "level")}
                for h in PICTURE.get("hot", [])[:15]]})
        elif s == "war":
            out["sections"].append({"id": s, "title": "War Room", "theaters": [
                {k: t[k] for k in ("name", "level", "n_events", "n_sources", "reports", "trend", "figures", "lead")}
                for t in PICTURE.get("war", {}).get("theaters", []) if t["n_events"]][:20]})
        elif s == "cip":
            cv = cip_view(p)
            out["sections"].append({"id": s, "title": "CIP near you", "items": [
                {k: i.get(k) for k in ("layer", "type", "title", "notes", "ts", "km", "country", "state", "links")}
                for i in cv.get("near", [])[:20]]})
        elif s == "modules":
            for mid in enabled_modules(p):
                mv = module_view(mid, p)
                out["sections"].append({"id": "mod:" + mid, "title": mv["name"],
                                        "events": fresh(((idx[e["id"]], e.get("you")) for e in mv["events"]
                                                         if e["id"] in idx), 10),
                                        "official": mv["official"][:10]})
        elif s == "wire":
            rows = db().execute("SELECT data FROM wire WHERE ts>=? ORDER BY ts DESC LIMIT 3", (cut - 6 * 3600,)).fetchall()
            out["sections"].append({"id": s, "title": "The Wire", "wire": [
                {k: json.loads(d).get(k) for k in ("url", "ts", "precedence", "bluf", "analyst")} for (d,) in rows]})
    return out


def report_text(rep, fmt="md"):
    """Plain text or Markdown. Analyst comments stay labeled as S2's assessment."""
    from piquet.briefs import fmt_local  # imported when called: defined later
    h = "# " if fmt == "md" else ""
    h2 = "## " if fmt == "md" else ""
    L = [f"{h}{rep['title']}", f"{rep['dtg']}. Last {rep['hours']:g} hours. "
         + ("Tailored to " + ", ".join(x for x in (rep["profile"].get("city"), rep["profile"].get("state")) if x)
            if rep["scope"] == "mine" and (rep["profile"].get("city") or rep["profile"].get("state")) else "All events") + ".", ""]
    for s in rep["sections"]:
        L += [f"{h2}{s['title']}", ""]
        for e in s.get("events", []):
            line = f"- [{e['level']}] {e['headline']} ({e['n_sources']} sources). {e['source']}: {e['url']}"
            L.append(line + (f" {e['why']}." if e.get("why") else ""))
        for o in s.get("official", []):
            L.append(f"- Official release, {o['host']}: {o['title']} {o['url']}")
        for t in s.get("topics", []):
            L.append(f"- {t['name']}: {t['events']} events, {t['sources']} sources, {t['recent']} reports in 6 hours")
        for t in s.get("theaters", []):
            L.append(f"- [{t['level']}] {t['name']}: {t['n_events']} events, {t['n_sources']} sources, {t['reports']} reports")
            for e in t["lead"][:2]:
                L.append(f"    {e['headline']} ({e['source']})")
            for f in t["figures"][:3]:
                L.append(f"    Figure reported: {f['figure']} ({f['source']})")
        for i in s.get("items", []):
            when = fmt_local(i["ts"]) if i.get("ts") else "undated"
            L.append(f"- {i['layer']}: {i['title']} ({when}"
                     + (f", {i['km']} km away" if i.get("km") is not None else "") + ")"
                     + (f". {i['notes']}" if i.get("notes") else "") + (" " + i["links"][0] if i.get("links") else ""))
        for w in s.get("wire", []):
            L.append(f"- The Wire ({w['precedence']}): {w['bluf']} {w['url']}")
            if w.get("analyst"):
                L.append(f"    S2 analyst comment (their assessment, not aggregated fact): {w['analyst']}")
        L.append("")
    L.append("Built by Piquet from the outlets named on each line.")
    return "\n".join(L)


def report_html(rep, text=None):
    from piquet.briefs import stamp_fixed  # imported when called: defined later
    body = html.escape(text if text is not None else report_text(rep, "txt"))
    body = re.sub(r"(https?://\S+)", r'<a href="\1">\1</a>', body)
    return (f"<!doctype html><meta charset=utf-8><title>{html.escape(rep['title'])}</title>"
            "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#17202C}"
            "pre{white-space:pre-wrap;font:inherit}a{color:#1D5FA8}header{display:flex;gap:10px;align-items:center;"
            "border-bottom:2px solid #17202C;padding-bottom:10px;margin-bottom:16px}header b{letter-spacing:.2em}"
            "header small{display:block;color:#5B6576;letter-spacing:.06em}.pic{float:right;width:60mm;max-height:40mm;"
            "object-fit:cover;margin:0 0 8px 12px;border-radius:4px}</style>"
            f"<header><img src=/logo.svg width=36 height=36 alt=''><div><b>{APP.upper()}</b><small>{TAGLINE.upper()}</small></div></header>"
            + (f"<img class=pic src='{rep['img']}' alt=''>" if rep.get("img") else "") + f"<pre>{body}</pre>" + stamp_fixed())


# What this file adds, for `from piquet.reports import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
