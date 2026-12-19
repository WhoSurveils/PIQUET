"""Map studio: your own maps. Start from the full map, crop the area to map, mark it up, save it, and later send it to a
dossier or an editorial. Each map is kept as one JSON file under data/maps (its pictures beside it, later), so it opens
again to edit and survives restarts and updates. Only the host and access profiles given "Make maps" reach it.

Go to finds a place by name from what Piquet keeps (countries, US states, cities.json, GeoNames' towns when downloaded)
and, when none of those has it, from OpenStreetMap's Nominatim search (free; about 2 KB a search, one a second at most,
asked under a generic name, never yours).

Part of intel.py's program: imported by it, after the baseline plan."""
# stdlib
import json, os, re, secrets, shutil, threading, time
from datetime import datetime
from urllib.parse import quote
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.notify import dossier, dossiers, deliver  # noqa: F401
from piquet.briefs import when_text  # noqa: F401
from piquet.analysis import US_STATES as US_STATE_PTS  # warroom's US_STATES is a set of names; this one has their points

# Everything imported above is shared; only what this file defines below is its own (for __all__).
_SHARED = set(globals())

MAPS_DIR = os.path.join(DATA, "maps")
MAP_PAPERS = {"letter-p": ("Letter, portrait", 8.5, 11), "letter-l": ("Letter, landscape", 11, 8.5),
              "a4-p": ("A4, portrait", 8.27, 11.69), "a4-l": ("A4, landscape", 11.69, 8.27), "screen": ("Screen", 16, 9)}
MAP_BASES = ("street", "dark", "night", "topo", "sat")
MAP_UNITS = ("mi", "km", "mgrs")
MAP_COLOUR_PRESETS = ("piquet", "paper", "grey", "dark", "night", "desert", "arctic")
MAP_COLOUR_KEYS = ("land", "water", "border", "road", "name")
MAP_MGRS_GRIDS = (100, 1000, 10000)   # metres
MAP_MAX_KB = 4000          # one map's own file (its drawings), pictures apart
NOMINATIM = "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=8&q={}"
NOMINATIM_UA = "Piquet-map-search/1.0"
_NOM = {"at": 0.0, "lock": threading.Lock()}


def map_path(mid):
    if not re.fullmatch(r"m[0-9a-z]{6,20}", str(mid or "")):
        raise LookupError("No such map.")
    return os.path.join(MAPS_DIR, mid + ".json")


def map_clean(b, old=None):
    """A map as the page sends it, checked: title, crop [west, south, east, north], paper, base map and its items."""
    old = old or {}
    title = re.sub(r"\s+", " ", str(b.get("title") or old.get("title") or "Untitled map")).strip()[:120] or "Untitled map"
    crop = b.get("crop", old.get("crop"))
    if crop is not None:
        try:
            w, s, e, n = (float(v) for v in crop)
        except (TypeError, ValueError):
            raise ValueError("The crop is not an area.")
        if not (-180 <= w < e <= 180 and -85 <= s < n <= 85):
            raise ValueError("The crop is not an area on the map.")
        crop = [round(w, 6), round(s, 6), round(e, 6), round(n, 6)]
    paper = b.get("paper", old.get("paper") or "letter-l")
    if paper not in MAP_PAPERS:
        raise ValueError("Pick a paper size.")
    base = b.get("base", old.get("base") or "street")
    if base not in MAP_BASES:
        raise ValueError("Pick a base map.")
    items = b.get("items", old.get("items") or [])
    if not isinstance(items, list):
        raise ValueError("The map's marks are not a list.")
    note = str(b.get("note", old.get("note") or ""))[:2000]
    units = b.get("units", old.get("units") or "mi")
    if units not in MAP_UNITS:
        raise ValueError("Pick miles, kilometres or MGRS.")
    grid = b.get("grid", old.get("grid"))
    if grid in ("", 0):
        grid = None
    if grid is not None:
        try:
            grid = float(grid)
        except (TypeError, ValueError):
            raise ValueError("The grid's spacing is not a number.")
        if units == "mgrs" and grid not in MAP_MGRS_GRIDS:
            raise ValueError("An MGRS grid is every 100 m, 1 km or 10 km.")
        if units != "mgrs" and not 0.01 <= grid <= 1000:
            raise ValueError("Pick a grid spacing from 0.01 to 1,000.")
        grid = int(grid) if units == "mgrs" else round(grid, 3)
    legend = bool(b.get("legend", old.get("legend", True)))
    colors = map_colors(b["colors"] if "colors" in b else old.get("colors"))
    # The forces on this map: each a name, a side (F friendly, H hostile, N neutral, U unknown) and a country for its flag.
    actors = []
    for x in (b.get("actors", old.get("actors")) or [])[:60]:
        if isinstance(x, dict) and str(x.get("name") or "").strip():
            actors.append({"id": re.sub(r"[^\w-]", "", str(x.get("id") or ""))[:24] or "a" + secrets.token_hex(3), "name": str(x["name"]).strip()[:60],
                           "aff": x.get("aff") if x.get("aff") in ("F", "H", "N", "U") else "U", "flag": str(x.get("flag") or "")[:60]})
    out = {"title": title, "crop": crop, "paper": paper, "base": base, "items": [x for x in items if isinstance(x, dict)][:5000], "note": note,
           "units": units, "grid": grid, "legend": legend, "actors": actors}
    if colors:
        out["colors"] = colors
    # A map book's page: its book, its square's name and the book's grid origin, so its grid lines up with the book's.
    for k in ("parent", "cell", "origin", "midlat", "book"):
        if old.get(k) is not None:
            out[k] = old[k]
    return out


def map_colors(c):
    """A map's colours: a preset (MZ_COLOURS in maps.js) and any of land, water, borders, roads and names picked by hand.
    None is the base map as drawn."""
    if not isinstance(c, dict):
        return None
    out = {"p": c.get("p") if c.get("p") in MAP_COLOUR_PRESETS else "piquet"}
    for k in MAP_COLOUR_KEYS:
        v = str(c.get(k) or "")
        if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            out[k] = v.upper()
    return out if len(out) > 1 or out["p"] != "piquet" else None


def map_save(b, actor="", trust=False):
    """A new map, or one kept changed. Returns it as kept. A save made on an older copy than the one kept is refused
    (EditConflict) unless it says force; each save is kept as a revision and each mark carries who added it."""
    os.makedirs(MAPS_DIR, exist_ok=True)
    mid = b.get("id") or ""
    old = map_get(mid) if mid else None
    v = edit_v(old, b)
    m = map_clean(b, old)
    prov_items(m["items"], (old or {}).get("items") if old else None, actor, "drawn", trust=trust)
    now = time.time()
    m.update(id=old["id"] if old else "m" + secrets.token_hex(5), created=(old or {}).get("created") or now, updated=now, v=v)
    if old and old.get("wormhole"):
        m["wormhole"] = old["wormhole"]   # where it was last put online stays with it
    raw = json.dumps(m, ensure_ascii=False)
    if len(raw) > MAP_MAX_KB * 1000:
        raise ValueError(f"This map is too large to keep (over {MAP_MAX_KB // 1000} MB of marks).")
    p = map_path(m["id"])
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(raw)
    os.replace(p + ".tmp", p)
    if b.get("thumb"):
        try:
            map_thumb_save(m["id"], b["thumb"])
        except ValueError as e:
            log(f"map {m['id']}: thumbnail left out ({e})")
    rev_put("map", m["id"], m, actor)
    return m


# The list's small picture of each map, taken from the map as drawn when it is saved (a JPEG of about 320 pixels).
MAP_THUMB_MAX = 300_000


def map_thumb_save(mid, data_url):
    import base64
    m = re.match(r"data:image/(?:jpeg|png|webp);base64,(.+)$", str(data_url or ""), re.S)
    if not m:
        raise ValueError("not a picture")
    raw = base64.b64decode(m.group(1), validate=False)
    if len(raw) > MAP_THUMB_MAX:
        raise ValueError("too large")
    d = map_pic_dir(mid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "thumb.jpg"), "wb") as f:
        f.write(raw)


def map_thumb_file(mid):
    p = os.path.join(map_pic_dir(mid), "thumb.jpg")
    if not os.path.isfile(p):
        raise LookupError("No picture of this map yet.")
    return p


def map_kb(mid):
    """A map's size on disk: its file and its pictures."""
    n = 0
    try:
        n += os.path.getsize(map_path(mid))
        d = os.path.join(MAPS_DIR, mid)
        if os.path.isdir(d):
            n += sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))
    except OSError:
        pass
    return round(n / 1000, 1)


def map_duplicate(mid):
    """A copy of a map, its pictures with it, named "Copy of" the first."""
    import shutil
    m = map_get(mid)
    new = dict(m, id="m" + secrets.token_hex(5), title=("Copy of " + m.get("title", "map"))[:120], created=time.time(), updated=time.time())
    for k in ("book", "parent", "cell", "origin", "midlat", "wormhole"):
        new.pop(k, None)   # a copy is a map of its own, not a book or one of its pages
    with open(map_path(new["id"]), "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False)
    src = os.path.join(MAPS_DIR, mid)
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(MAPS_DIR, new["id"]))
    return new


def map_get(mid):
    try:
        with open(map_path(mid), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        raise LookupError("No such map.")


def map_trash(mid):
    """A map to Recently deleted, its pictures with it; a book takes its pages along, and they come back together."""
    p = map_path(mid)
    if not os.path.exists(p):
        raise LookupError("No such map.")
    m = map_get(mid)
    files = [p, os.path.join(MAPS_DIR, mid)]
    for pid in ((m.get("book") or {}).get("pages") or []):
        try:
            files += [map_path(pid), os.path.join(MAPS_DIR, pid)]
        except LookupError:
            pass
    title = trash_keep("map", mid, m.get("title") or "Untitled map", files)
    return {"ok": True, "title": title, "trash": {"kind": "map", "id": mid}}


def map_delete(mid):
    """A map gone for good (a book's pages when the book is remade). Pages call map_trash."""
    import shutil
    p = map_path(mid)
    if not os.path.exists(p):
        raise LookupError("No such map.")
    # A book takes its pages with it.
    for pid in ((map_get(mid).get("book") or {}).get("pages") or []):
        try:
            map_delete(pid)
        except LookupError:
            pass
    os.remove(p)
    shutil.rmtree(os.path.join(MAPS_DIR, mid), ignore_errors=True)   # its pictures
    return {"ok": True}


def maps_list():
    """Every kept map, newest first: its title, crop, paper, size and how many marks it holds."""
    out = []
    try:
        names = os.listdir(MAPS_DIR)
    except OSError:
        names = []
    for f in names:
        if not f.endswith(".json"):
            continue
        p = os.path.join(MAPS_DIR, f)
        try:
            with open(p, encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if m.get("parent"):
            continue   # a book's pages are listed with their book
        out.append({"pages": len((m.get("book") or {}).get("pages") or []), "id": m.get("id"), "title": m.get("title"), "crop": m.get("crop"), "paper": m.get("paper"), "base": m.get("base"),
                    "n": len(m.get("items") or []), "updated": m.get("updated"), "kb": map_kb(m.get("id")),
                    "thumb": os.path.isfile(os.path.join(MAPS_DIR, str(m.get("id")), "thumb.jpg"))})
    out.sort(key=lambda m: -(m.get("updated") or 0))
    return {"maps": out, "papers": {k: v[0] for k, v in MAP_PAPERS.items()}, "bases": list(MAP_BASES)}


def place_local(q):
    """Places Piquet keeps that match a name: countries, US states, cities.json's cities and GeoNames' towns."""
    from piquet.signals import geo_db  # imported when called: defined later
    k = q.strip().lower()
    if len(k) < 2:
        return []
    out, seen = [], set()

    def add(name, kind, lat, lon, pop=0):
        key = (name.lower(), round(lat, 2), round(lon, 2))
        if key not in seen:
            seen.add(key)
            out.append({"name": name, "kind": kind, "lat": round(lat, 5), "lon": round(lon, 5), "pop": pop})
    for c, pt in COUNTRY_PTS.items():
        if c.lower().startswith(k):
            add(c, "country", pt[0], pt[1], 10 ** 9)
    for s, pt in US_STATE_PTS.items():
        if s.lower().startswith(k):
            add(f"{s}, United States", "state", pt[0], pt[1], 10 ** 8)
    for c in cities():
        if c["name"].lower().startswith(k) or (c.get("alt") or "").lower().startswith(k):
            add(f"{c['name']}, {c['country']}", "city", c["lat"], c["lon"], c.get("pop") or 0)
    try:
        if (kv_get("geo") or {}).get("n"):
            for n, la, lo, cty, pop in geo_db().execute("SELECT name, lat, lon, country, pop FROM geo_place WHERE name LIKE ? ORDER BY pop DESC LIMIT 20", (q.strip() + "%",)):
                add(f"{n}, {cty}", "town", la, lo, pop or 0)
    except Exception as e:
        log(f"map search: towns left out ({e})")
    out.sort(key=lambda x: (not x["name"].lower().startswith(k), -x["pop"]))
    return out[:12]


def place_search(q, web=False):
    """Go to by name: what Piquet keeps first; with web, also OpenStreetMap's Nominatim (a few KB, one a second)."""
    q = re.sub(r"\s+", " ", str(q or "")).strip()[:120]
    if len(q) < 2:
        return {"q": q, "places": [], "web": False}
    got = place_local(q)
    if not web:
        return {"q": q, "places": got, "web": False}
    with _NOM["lock"]:
        wait = 1.1 - (time.time() - _NOM["at"])
        if wait > 0:
            time.sleep(wait)
        _NOM["at"] = time.time()
        try:
            _, raw, _ = fetch_bytes(NOMINATIM.format(quote(q)), limit=200_000, timeout=15, extra={"User-Agent": NOMINATIM_UA, "Accept-Language": "en"})
            rows = json.loads(raw.decode("utf-8", "replace"))
        except Exception as e:
            return {"q": q, "places": got, "web": True, "err": f"OpenStreetMap's search did not answer ({str(e)[:80]})"}
    for r in rows if isinstance(rows, list) else []:
        try:
            bb = [float(v) for v in r.get("boundingbox") or []]
            got.append({"name": str(r.get("display_name") or "")[:160], "kind": str(r.get("type") or r.get("category") or "place")[:30],
                        "lat": round(float(r["lat"]), 5), "lon": round(float(r["lon"]), 5),
                        "box": [bb[2], bb[0], bb[3], bb[1]] if len(bb) == 4 else None, "osm": True})
        except (KeyError, TypeError, ValueError):
            continue
    return {"q": q, "places": got, "web": True, "credit": "Search by OpenStreetMap Nominatim, data © OpenStreetMap contributors (ODbL)"}



# ---- pictures placed on a map: kept beside it under data/maps/<map id>/, served back to the page
MAP_PIC_MAX = 4_000_000   # a request carries at most 6 MB, the picture in base64
MAP_PIC_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def map_pic_dir(mid):
    map_path(mid)   # a real map id or LookupError
    return os.path.join(MAPS_DIR, mid)


def map_pic_save(mid, data_url):
    """A picture sent as a data: address, kept with its map. Returns its file name."""
    import base64, hashlib
    map_get(mid)
    m = re.match(r"data:(image/(?:jpeg|png|webp));base64,(.+)$", str(data_url or ""), re.S)
    if not m:
        raise ValueError("Send a JPEG, PNG or WebP picture.")
    raw = base64.b64decode(m.group(2), validate=False)
    if len(raw) > MAP_PIC_MAX:
        raise ValueError(f"That picture is over {MAP_PIC_MAX // 1_000_000} MB.")
    name = hashlib.sha256(raw).hexdigest()[:20] + "." + MAP_PIC_TYPES[m.group(1)]
    d = map_pic_dir(mid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "wb") as f:
        f.write(raw)
    return {"f": name, "kb": round(len(raw) / 1000, 1)}


def map_pic_file(mid, name):
    """(path, content type) of one kept picture."""
    if not re.fullmatch(r"[0-9a-f]{20}\.(jpg|png|webp)", str(name or "")):
        raise LookupError("No such picture.")
    p = os.path.join(map_pic_dir(mid), name)
    if not os.path.isfile(p):
        raise LookupError("No such picture.")
    return p, {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[name.rsplit(".", 1)[1]]


# ---- elevation along a route: OpenTopoData's free public API (SRTM 30 m, ASTER 30 m where SRTM has none), 100 points
# a request and one request a second at most. Each answer is kept with the route on the map, so it is read only once.
ELEV_API = "https://api.opentopodata.org/v1/srtm30m,aster30m?locations={}"
ELEV_UA = "Piquet-map-elevation/1.0"
ELEV_MAX = 300             # points along one route
ELEV_KB = 5                # one request of 100 points, compressed, about
_ELEV = {"at": 0.0, "lock": threading.Lock()}


def elev_kb(n):
    return max(1, -(-int(n) // 100)) * ELEV_KB


def map_elev(pts):
    """Heights in metres for [[lat, lon], ...] (at most ELEV_MAX), from OpenTopoData; None where it has none."""
    pts = [(round(float(a), 5), round(float(b), 5)) for a, b in (pts or [])[:ELEV_MAX] if -90 <= float(a) <= 90 and -180 <= float(b) <= 180]
    if not pts:
        raise ValueError("No points along the route.")
    out = []
    for i in range(0, len(pts), 100):
        part = pts[i:i + 100]
        with _ELEV["lock"]:
            wait = 1.1 - (time.time() - _ELEV["at"])
            if wait > 0:
                time.sleep(wait)
            _ELEV["at"] = time.time()
            _, raw, _ = fetch_bytes(ELEV_API.format("|".join(f"{a},{b}" for a, b in part)), limit=500_000, timeout=30, extra={"User-Agent": ELEV_UA})
        d = json.loads(raw.decode("utf-8", "replace"))
        if d.get("status") != "OK":
            raise ValueError(f"OpenTopoData said: {str(d.get('error') or d.get('status'))[:100]}")
        out += [r.get("elevation") for r in d.get("results") or []]
    return {"m": out, "src": "OpenTopoData (SRTM 30 m, ASTER 30 m)", "at": time.time()}



# ---- sending a map: its print (the 300 dpi page made on the device) kept with it, pushed to dossiers or placed in
# editorials as a page of its own after the cover (the dossier's attachment changes when its editor makes it, as ever).
MAP_PRINT_MAX = 5_500_000
MAP_ID_RX = re.compile(r"m[0-9a-z]{6,20}")


def map_print_save(mid, data_url):
    import base64
    map_get(mid)
    m = re.match(r"data:image/jpeg;base64,(.+)$", str(data_url or ""), re.S)
    if not m:
        raise ValueError("Send the map's print as a JPEG.")
    raw = base64.b64decode(m.group(1), validate=False)
    if len(raw) > MAP_PRINT_MAX:
        raise ValueError("The map's print is too large.")
    d = map_pic_dir(mid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "print.jpg"), "wb") as f:
        f.write(raw)
    return {"kb": round(len(raw) / 1000, 1)}


def map_print_file(mid):
    p = os.path.join(map_pic_dir(mid), "print.jpg")
    if not os.path.isfile(p):
        raise LookupError("This map has no print yet: open it and send it again.")
    return p


def map_page_html(mid):
    """A map as an editorial page: its print, the whole page, with its title for the contents."""
    import base64, html as _h
    try:
        m, p = map_get(mid), map_print_file(mid)
    except LookupError:
        return ""
    with open(p, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return (f"<section class='sec newpage mapx' data-toc=map-{mid}><div class=sh><p class=spk>Map</p><h2>{_h.escape(m.get('title') or 'Map')}</h2></div>"
            f"<figure class=mapfig><img src='data:image/jpeg;base64,{b64}' alt=''></figure></section>")


def map_send(mid, ids, pdf_b64="", gpx=""):
    """The map once to the dossiers picked: its PDF, or for a sealed dossier its GPX (a text file, sealed like any)."""
    import base64
    m = map_get(mid)
    picked = [d for d in (dossier(i) for i in ids or []) if d and d["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    pdf = base64.b64decode(pdf_b64, validate=False) if pdf_b64 else b""
    if pdf and not pdf.startswith(b"%PDF"):
        raise ValueError("That is not a PDF.")
    slug = re.sub(r"[^\w-]+", "-", m.get("title") or "map").strip("-")[:60] or "map"
    body = (m.get("note") or "").strip()
    body = (body + "\n\n" if body else "") + f"{len(m.get('items') or [])} marks. Sent {when_text(time.time())}"
    sent, errs = [], []
    for d in picked:
        sealed = bool(d["encrypt"].get("on"))
        att, name = ((gpx or None), f"{slug}.gpx") if sealed or not pdf else (pdf, f"{slug}.pdf")
        if att is None:
            errs.append(f"{d['name']}: nothing to attach")
            continue
        try:
            deliver(d, "request", f"Map: {m.get('title') or 'Map'}", body, None, att, name, force_attach=True,
                    lighter=(lambda: iter([(gpx, f"{slug}.gpx", "\n\nThe PDF was too large to send, so the map's GPX is attached instead.")]) if gpx else None))
            sent.append(d["name"])
        except Exception as e:
            errs.append(f"{d['name']}: {e}"[:200])
    return {"sent": sent, "errors": errs}


def map_targets():
    """Where a map can go: the dossiers (sealed ones marked) and the editorials (a dossier's own named for it)."""
    from piquet.editions import pubs  # imported when called: defined later
    names = {d["id"]: d["name"] for d in dossiers()}
    return {"dossiers": [{"id": d["id"], "name": d["name"], "sealed": bool(d["encrypt"].get("on"))} for d in dossiers() if d["topic"]],
            "pubs": sorted(({"id": p["id"], "name": p.get("name") or "Editorial", "of": names.get(p.get("of") or "", ""), "maps": (p.get("layout") or {}).get("maps") or []}
                            for p in pubs().values()), key=lambda x: x["name"].lower())}


def map_to_pub(mid, pid="", did="", on=True):
    """Put a map in an editorial as a page of its own (after the cover), or take it out. did: a dossier's own editorial."""
    from piquet.editions import pubs, pub_for_dossier, pub_save, clean_pub  # imported when called: defined later
    if on:
        map_print_file(mid)
    if did:
        p, _made = pub_for_dossier(did)
    else:
        p = pubs().get(pid)
        if not p:
            raise LookupError("No such editorial.")
    lay = p.get("layout") or {}
    have = [x for x in (lay.get("maps") or []) if x != mid]
    p = pub_save(clean_pub({**p, "layout": dict(lay, maps=(have + [mid]) if on else have)}, p))
    return {"pub": {"id": p["id"], "name": p.get("name"), "maps": (p.get("layout") or {}).get("maps") or []}}



# ---- Wormhole: the map's PDF put online, encrypted here, for 24 hours (as the full magazine does), and its QR code and
# link pushed to the dossier picked. Kept on the map so the editor sees where and until when.
MAP_WH_JOBS = {}


def map_wormhole(mid, did, pdf_b64, job):
    import base64
    from piquet.editions import wormhole_publish, qr_png  # imported when called: defined later
    st = MAP_WH_JOBS[job]
    m, d = map_get(mid), dossier(did)
    if not d or not d["topic"]:
        raise LookupError("Pick a dossier.")
    pdf = base64.b64decode(pdf_b64 or "", validate=False)
    if not pdf.startswith(b"%PDF"):
        raise ValueError("That is not a PDF.")
    slug = re.sub(r"[^\w-]+", "-", (m.get("title") or "map").lower()).strip("-")[:60] or "map"
    w = wormhole_publish(pdf, f"{slug}.pdf", lambda t: st.update(step=t))
    until = datetime.fromtimestamp(w["expires"], TZ).strftime("%a %d %b %H:%M")
    st.update(step="Sending the code")
    png = qr_png(w["url"])
    body = (f"Scan the code or open the link to get the map {m.get('title') or ''}. It works until {until}"
            + (f" or for {w['downloads']} downloads" if w.get("downloads") else "") + f".\n\n{w['url']}")
    deliver(d, "request", f"Map: {m.get('title') or 'Map'}: online", body, w["url"], png, f"{slug}-qr.png" if png else None, force_attach=bool(png))
    info = {"url": w["url"], "until": w["expires"], "at": time.time(), "to": d["name"], "mb": round(w["size"] / 1048576, 2)}
    m = map_get(mid)
    m["wormhole"] = info
    with open(map_path(mid), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False)
    record("push", d["name"], "ok", f"Map {m.get('title')} put on Wormhole until {until} and its code sent to {d['name']}")
    return info


def map_wormhole_start(mid, did, pdf_b64):
    map_get(mid)
    job = "mw" + secrets.token_hex(4)
    MAP_WH_JOBS[job] = {"step": "Starting", "done": False}

    def run():
        try:
            MAP_WH_JOBS[job].update(done=True, result=map_wormhole(mid, did, pdf_b64, job), step="Done")
        except Exception as e:
            log(f"map Wormhole: {e}")
            MAP_WH_JOBS[job].update(done=True, error=str(e)[:300])
    threading.Thread(target=run, daemon=True, name="map-wormhole").start()
    return {"job": job}


def map_wormhole_job(job):
    j = MAP_WH_JOBS.get(str(job or ""))
    if not j:
        raise LookupError("No such job.")
    return j



# ---- map books: one map cut into pages by its grid. Each page is a map of its own (marked up on its own) holding its
# book, its square's name and the book's grid origin; what is drawn on the book shows on every page, read-only.
BOOK_MAX = 80


def map_book_make(mid, cells, per=1):
    """Pages for a cropped map, one per square or block of squares: [{cell, crop}]. A page whose square comes again keeps
    what was drawn on it; pages no longer wanted go."""
    m = map_get(mid)
    if m.get("parent"):
        raise ValueError("A page cannot have pages of its own.")
    if not m.get("crop") or not m.get("grid"):
        raise ValueError("Crop the map and set its grid first.")
    cells = [c for c in (cells or []) if isinstance(c, dict)][:BOOK_MAX + 1]
    if not cells:
        raise ValueError("No squares to make pages of.")
    if len(cells) > BOOK_MAX:
        raise ValueError(f"That is more than {BOOK_MAX} pages: pick more squares per page or a larger grid.")
    w, s, e, n = m["crop"]
    have = {}
    for pid in (m.get("book") or {}).get("pages") or []:
        try:
            pg = map_get(pid)
            have[pg.get("cell")] = pg
        except LookupError:
            pass
    keep, ids = set(), []
    for c in cells:
        name = re.sub(r"[^\w ./×-]", "", str(c.get("cell") or ""))[:24] or "Page"
        crop = c.get("crop")
        old = have.get(name)
        base = {"title": f"{m.get('title') or 'Map'}: {name}", "crop": crop, "paper": m["paper"], "base": m["base"], "units": m.get("units") or "mi",
                "grid": m.get("grid"), "legend": m.get("legend", True), "actors": m.get("actors") or [], "colors": m.get("colors")}
        if old:
            pg = map_save(dict(base, id=old["id"], items=old.get("items") or []))
        else:
            pg = map_save(dict(base, items=[]))
        pg.update(parent=mid, cell=name, origin=[w, n], midlat=(s + n) / 2)
        with open(map_path(pg["id"]), "w", encoding="utf-8") as f:
            json.dump(pg, f, ensure_ascii=False)
        keep.add(pg["id"])
        ids.append(pg["id"])
    for pg in have.values():
        if pg["id"] not in keep:
            try:
                map_delete(pg["id"])
            except LookupError:
                pass
    m = map_get(mid)
    m["book"] = {"pages": ids, "per": max(1, min(4, int(per or 1))), "at": time.time()}
    with open(map_path(mid), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False)
    return map_book(mid)


def map_book(mid):
    """A book's pages, in order: each page's id, square, crop and how many marks are on it; and its book's own marks for a page."""
    m = map_get(mid)
    if m.get("parent"):
        b = map_get(m["parent"])
        return {"book": b["id"], "title": b.get("title"), "items": b.get("items") or [], "pages": map_book(b["id"])["pages"]}
    out = []
    for pid in (m.get("book") or {}).get("pages") or []:
        try:
            pg = map_get(pid)
        except LookupError:
            continue
        out.append({"id": pid, "cell": pg.get("cell"), "crop": pg.get("crop"), "n": len(pg.get("items") or [])})
    return {"book": mid, "title": m.get("title"), "items": [], "pages": out}


def map_book_drop(mid):
    """The book undone: its pages to Recently deleted (they come back as the book, while the map has no other), the
    map as it was."""
    m = map_get(mid)
    book = m.get("book") or {}
    files = []
    for pid in book.get("pages") or []:
        try:
            files += [map_path(pid), os.path.join(MAPS_DIR, pid)]
        except LookupError:
            pass
    if files:
        trash_keep("mapbook", f"{mid}.{int(time.time())}", f"{m.get('title') or 'Map'}: {len(book.get('pages') or [])} book pages", files, map=mid, book=book)
    m = map_get(mid)
    m.pop("book", None)
    with open(map_path(mid), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False)
    return {"ok": True}



# ---- offline: the map pages ask Piquet for their tiles (and the styles, fonts and icons they need). Piquet serves its
# kept copy, or reads it once from its maker and keeps it, so a map seen once opens again without the internet.
# Offline areas (a U.S. state, or a map's area) are read ahead at the zooms picked, after their estimate, paced and
# under the data cap; Remove frees what no other area uses. OpenTopoMap forbids bulk downloads: its tiles are kept only
# as they are viewed, never read ahead.
TILES_DB = os.path.join(DATA, "tiles.db")
TILE_HOSTS = re.compile(r"^https://(tiles\.openfreemap\.org|tiles\.maps\.eox\.at|[abc]\.tile\.opentopomap\.org)/")
OFM_PLANET = "https://tiles.openfreemap.org/planet"
EOX_TILE = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg"
TILE_KB = {"street": 45, "sat": 28}       # one tile, before any is measured
TILE_ZMAX = {"street": 14, "sat": 15}     # the deepest each maker draws (street tiles are drawn larger from 14)
TILE_KEEP_DAYS = 45                       # tiles seen but in no area, kept this long since last served
OFF_MAX_TILES = 250_000
OFF_JOBS = {}
_TDB = {"lock": threading.Lock()}


def tiles_db():
    import sqlite3
    c = db_connect(TILES_DB, timeout=30, check_same_thread=False)
    c.execute("PRAGMA auto_vacuum=INCREMENTAL")   # takes hold only on a new, empty database (db_incremental)
    c.execute("CREATE TABLE IF NOT EXISTS tiles(k TEXT PRIMARY KEY, data BLOB, ct TEXT, at REAL, seen REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS packs(id TEXT PRIMARY KEY, data TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS pack_tiles(pack TEXT, k TEXT, PRIMARY KEY(pack, k))")
    c.execute("CREATE INDEX IF NOT EXISTS pack_tiles_k ON pack_tiles(k)")
    return c


def tile_key(url):
    """One key a tile is kept under, whichever subdomain or weekly version of the street tiles it came from."""
    m = re.match(r"https://tiles\.openfreemap\.org/planet/[^/]+/(\d+)/(\d+)/(\d+)\.pbf", url)
    if m:
        return "ofm/{}/{}/{}".format(*m.groups())
    m = re.match(r"https://[abc]\.tile\.opentopomap\.org/(\d+)/(\d+)/(\d+)\.png", url)
    if m:
        return "otm/{}/{}/{}".format(*m.groups())
    m = re.match(r"https://tiles\.maps\.eox\.at/wmts/1\.0\.0/s2cloudless-2024_3857/default/g/(\d+)/(\d+)/(\d+)\.jpg", url)
    if m:
        z, y, x = m.groups()
        return f"eox/{z}/{x}/{y}"
    return "url:" + url


def tile_ct(url, ct=""):
    if ct and "html" not in ct:
        return ct.split(";")[0]
    return ("application/x-protobuf" if url.endswith(".pbf") else "image/png" if url.endswith(".png") else "image/jpeg" if url.endswith(".jpg")
            else "application/json")


def tile_get(url, online=True):
    """(bytes, content type) of one tile or style file: Piquet's copy, else read from its maker and kept."""
    if not TILE_HOSTS.match(str(url or "")):
        raise ValueError("Not a map tile Piquet keeps.")
    k, now = tile_key(url), time.time()
    with _TDB["lock"]:
        c = tiles_db()
        row = c.execute("SELECT data, ct, at FROM tiles WHERE k=?", (k,)).fetchone()
        # The street tiles' index and the styles change: read again once a day while online, the copy otherwise.
        fresh = row and not (k.startswith("url:") and now - row[2] > 86400 and online)
        if row:
            c.execute("UPDATE tiles SET seen=? WHERE k=?", (now, k))
            c.commit()
        c.close()
    if fresh:
        return row[0], row[1]
    try:
        _, raw, ct = fetch_bytes(url, limit=8_000_000, timeout=25)
    except Exception:
        if row:
            return row[0], row[1]
        raise
    ct = tile_ct(url, ct)
    with _TDB["lock"]:
        c = tiles_db()
        c.execute("INSERT OR REPLACE INTO tiles VALUES(?,?,?,?,?)", (k, raw, ct, now, now))
        c.commit()
        c.close()
    return raw, ct


# Which tiles an area needs: those at each zoom whose square touches its outline.
def tile_xy(lon, lat, z):
    import math
    n = 2 ** z
    lat = max(-85.0511, min(85.0511, lat))
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n)
    return max(0, min(n - 1, x)), max(0, min(n - 1, y))


def tile_lonlat(x, y, z):
    import math
    n = 2 ** z
    return x / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))


def in_poly(lon, lat, rings):
    inside = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
                inside = not inside
            j = i
    return inside


def area_tiles(box, rings, z0, z1):
    """[(z, x, y)] for an area: its frame (w, s, e, n) and, for a state, its outline's rings of [lon, lat]."""
    w, s, e, n = box
    out = []
    for z in range(z0, z1 + 1):
        x0, y0 = tile_xy(w, n, z)
        x1, y1 = tile_xy(e, s, z)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                if rings and z > 4:
                    a, b = tile_lonlat(x, y, z), tile_lonlat(x + 1, y + 1, z)
                    pts = [a, b, (a[0], b[1]), (b[0], a[1]), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)]
                    if not any(in_poly(px, py, rings) for px, py in pts) and not any(a[0] <= rx <= b[0] and b[1] <= ry <= a[1] for r in rings for rx, ry in r[::25]):
                        continue
                out.append((z, x, y))
                if len(out) > OFF_MAX_TILES:
                    return out
    return out


def state_area(name):
    """A U.S. state's frame and outline, from the outlines Piquet keeps."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    S = geo_shapes("states")
    sc = S["scale"]
    for nm, cty, rings in S["features"]:
        if nm == name and "United States" in str(cty):
            R = [[(r[i] / sc, r[i + 1] / sc) for i in range(0, len(r), 2)] for r in rings]
            xs, ys = [p[0] for r in R for p in r], [p[1] for r in R for p in r]
            return (min(xs), min(ys), max(xs), max(ys)), R
    raise LookupError("No such state.")


def off_states():
    from piquet.briefs import geo_shapes  # imported when called: defined later
    try:
        return sorted(nm for nm, cty, _ in geo_shapes("states")["features"] if "United States" in str(cty))
    except Exception:
        return []


def tile_kb(base):
    """Kilobytes a tile of this base takes: the average of those kept, or the first guess."""
    pre = "ofm/" if base == "street" else "eox/"
    with _TDB["lock"]:
        c = tiles_db()
        n, total = c.execute("SELECT COUNT(*), SUM(LENGTH(data)) FROM (SELECT data FROM tiles WHERE k LIKE ? LIMIT 400)", (pre + "%",)).fetchone()
        c.close()
    return (total / n / 1000) if n and n >= 20 else TILE_KB[base]


def off_plan(b):
    """What an offline area takes: its tiles, how many are kept already, the megabytes still to read, the free disk."""
    base = b.get("base") if b.get("base") in TILE_KB else "street"
    zmax = max(2, min(TILE_ZMAX[base], int(b.get("zmax") or 12)))
    zmin = max(0, min(zmax, int(b.get("zmin") if b.get("zmin") is not None else 2)))
    if b.get("state"):
        box, rings = state_area(str(b["state"]))
        name = f"{b['state']}, {zmin}–{zmax}"
    else:
        box = [float(v) for v in (b.get("box") or [])]
        if len(box) != 4 or not (-180 <= box[0] < box[2] <= 180 and -85 <= box[1] < box[3] <= 85):
            raise ValueError("Pick an area.")
        rings, name = None, str(b.get("name") or "Area")[:80]
    t = area_tiles(box, rings, zmin, zmax)
    if len(t) > OFF_MAX_TILES:
        raise ValueError(f"That is over {OFF_MAX_TILES:,} tiles: pick a lower top zoom or a smaller area.")
    pre = "ofm" if base == "street" else "eox"
    with _TDB["lock"]:
        c = tiles_db()
        have = sum(1 for z, x, y in t if c.execute("SELECT 1 FROM tiles WHERE k=?", (f"{pre}/{z}/{x}/{y}",)).fetchone()) if len(t) < 60000 else 0
        c.close()
    mb = (len(t) - have) * tile_kb(base) / 1000
    try:
        free = shutil.disk_usage(DATA).free / 1e6
    except Exception:
        free = None
    return {"name": name, "base": base, "zmin": zmin, "zmax": zmax, "box": list(box), "state": b.get("state") or "", "map": b.get("map") or "",
            "tiles": len(t), "have": have, "mb": round(mb, 1), "free_mb": round(free) if free is not None else None, "_t": t}


def off_start(b):
    """Read an offline area ahead in the background: paced, stoppable, under the data cap; kept as a pack of tiles."""
    P = off_plan(b)
    if P["free_mb"] is not None and P["mb"] * 1.2 + 500 > P["free_mb"]:
        raise ValueError(f"Not enough room: it needs about {P['mb']:,.0f} MB and {P['free_mb']:,} MB is free.")
    pid = b.get("id") or ("map-" + P["map"] if P["map"] else "o" + secrets.token_hex(4))
    tiles = P.pop("_t")
    pack = {**P, "id": pid, "at": time.time(), "done": 0, "status": "reading", "bytes": 0}
    with _TDB["lock"]:
        c = tiles_db()
        c.execute("INSERT OR REPLACE INTO packs VALUES(?,?)", (pid, json.dumps(pack)))
        c.commit()
        c.close()
    job = OFF_JOBS[pid] = {"stop": False}

    def url_of(z, x, y):
        return (OFF_TPL["ofm"] or "").replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y)) if P["base"] == "street" else EOX_TILE.format(z=z, x=x, y=y)

    def run():
        done, err = 0, ""
        try:
            if P["base"] == "street":
                off_street_extras()
            for z, x, y in tiles:
                if job["stop"]:
                    break
                k = ("ofm" if P["base"] == "street" else "eox") + f"/{z}/{x}/{y}"
                with _TDB["lock"]:
                    c = tiles_db()
                    has = c.execute("SELECT 1 FROM tiles WHERE k=?", (k,)).fetchone()
                    c.execute("INSERT OR IGNORE INTO pack_tiles VALUES(?,?)", (pid, k))
                    c.commit()
                    c.close()
                if not has:
                    try:
                        tile_get(url_of(z, x, y))
                    except DataCapReached as e:
                        err = str(e)
                        break
                    except Exception as e:
                        err = f"some tiles did not come ({str(e)[:80]})"
                    time.sleep(.12)   # paced, so the makers' servers are never pressed
                done += 1
                if done % 50 == 0:
                    off_update(pid, done=done)
        finally:
            off_update(pid, done=done, status="stopped" if job["stop"] else ("done" if done >= len(tiles) else "stopped"), err=err)
            OFF_JOBS.pop(pid, None)
    threading.Thread(target=run, daemon=True, name="offline-" + pid).start()
    return off_list()


OFF_TPL = {"ofm": ""}


def off_street_extras():
    """The street maps' index, styles, icons and the fonts' Latin ranges, kept so a street map draws offline."""
    raw, _ = tile_get(OFM_PLANET)
    try:
        OFF_TPL["ofm"] = json.loads(raw.decode("utf-8", "replace"))["tiles"][0]
    except Exception:
        raise RuntimeError("OpenFreeMap's tile index could not be read")
    for name in ("liberty", "dark"):
        try:
            st = json.loads(tile_get(f"https://tiles.openfreemap.org/styles/{name}")[0].decode("utf-8", "replace"))
        except Exception:
            continue
        sp = st.get("sprite")
        for sfx in ("", "@2x"):
            for ext in (".json", ".png"):
                try:
                    tile_get(f"{sp}{sfx}{ext}")
                except Exception:
                    pass
        fonts = {f for l in st.get("layers") or [] for f in ((l.get("layout") or {}).get("text-font") or []) if isinstance(f, str)}
        for f in fonts:
            for rng in ("0-255", "256-511", "8192-8447"):
                try:
                    tile_get(st["glyphs"].replace("{fontstack}", quote(f)).replace("{range}", rng))
                except Exception:
                    pass


def off_update(pid, **kw):
    with _TDB["lock"]:
        c = tiles_db()
        row = c.execute("SELECT data FROM packs WHERE id=?", (pid,)).fetchone()
        if row:
            d = json.loads(row[0])
            d.update(kw)
            n_, b_ = c.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(t.data)), 0) FROM pack_tiles p JOIN tiles t ON t.k=p.k WHERE p.pack=?", (pid,)).fetchone()
            d.update(kept=n_, bytes=b_)
            c.execute("UPDATE packs SET data=? WHERE id=?", (json.dumps(d), pid))
            c.commit()
        c.close()


def off_list():
    """The offline areas kept, with what each holds, and the whole cache's size."""
    with _TDB["lock"]:
        c = tiles_db()
        rows = [json.loads(d) for (d,) in c.execute("SELECT data FROM packs").fetchall()]
        total = c.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(data)), 0) FROM tiles").fetchone()
        c.close()
    for r in rows:
        r["running"] = r["id"] in OFF_JOBS
    rows.sort(key=lambda r: -r.get("at", 0))
    return {"packs": rows, "tiles": total[0], "mb": round(total[1] / 1e6, 1), "states": off_states(), "zmax": TILE_ZMAX}


def off_stop(pid):
    if pid in OFF_JOBS:
        OFF_JOBS[pid]["stop"] = True
    return off_list()


def off_remove(pid):
    """An offline area taken off: its tiles go unless another area holds them (tiles still being viewed stay a while)."""
    off_stop(pid)
    with _TDB["lock"]:
        c = tiles_db()
        c.execute("DELETE FROM packs WHERE id=?", (pid,))
        c.execute("DELETE FROM pack_tiles WHERE pack=?", (pid,))
        c.execute("DELETE FROM tiles WHERE k NOT LIKE 'url:%' AND k NOT IN (SELECT k FROM pack_tiles) AND seen < ?", (time.time() - 86400,))
        db_compact(c)
        c.close()
    return off_list()


def tiles_purge():
    """Tiles in no offline area and not served for TILE_KEEP_DAYS go (run with the daily clean-up)."""
    if not os.path.exists(TILES_DB):
        return 0
    with _TDB["lock"]:
        c = tiles_db()
        n_ = c.execute("DELETE FROM tiles WHERE k NOT IN (SELECT k FROM pack_tiles) AND seen < ?", (time.time() - TILE_KEEP_DAYS * 86400,)).rowcount
        c.commit()
        c.close()
    return n_


# ---- revisions and Recently deleted for maps and map books.
def _mapbook_check(rid, row):
    try:
        m = map_get(row.get("map"))
    except LookupError:
        raise ValueError("Its map is gone: restore the map first.")
    if (m.get("book") or {}).get("pages"):
        raise ValueError("That map has a newer book. Undo the book first to put these pages back.")


def _mapbook_restore(rid, row):
    m = map_get(row["map"])
    m["book"] = row.get("book") or {}
    with open(map_path(m["id"]), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False)


TRASH_HOOKS["map"] = {}
TRASH_HOOKS["mapbook"] = {"check": _mapbook_check, "restore": _mapbook_restore}
REV_KINDS["map"] = {"label": "Map", "need": "ab:maps", "get": map_get, "fold": False,
                    "put": lambda mid, doc, actor: map_save(dict(doc, id=mid, force=True), actor, trust=True)}


# What this file adds, for `from piquet.mapstudio import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
