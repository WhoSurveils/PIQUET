"""Province outlines (first-level divisions: oblasts, states, provinces, governorates) for the still maps' second
step: a click on a country shows its provinces, and a click on one fills it and fades the rest, as ACLED's monitor
does. From geoBoundaries (William & Mary's geoLab, the gbOpen release; each country's licence is kept with it and
shown): one index of every country's files, then each country's simplified outlines, simplified again here to about
a kilometre and kept in data/geo/adm1/. Downloaded once, after its estimate: the tour's step or Settings fills the
theaters' countries, and a country's card offers its own. A map without a country's file stops at the country.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import json, os, re, threading, time, unicodedata
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403

_SHARED = set(globals())

PROV_INDEX_URL = "https://www.geoboundaries.org/api/current/gbOpen/ALL/ADM1/"
PROV_DIR = os.path.join(ROOT, "data", "geo", "adm1")
PROV_INDEX_MB = 0.35
PROV_BYTES_PER_VERTEX = 6.0     # the simplified files run about this many bytes for each vertex the index counts
PROV_TOL = 0.01                 # degrees: about a kilometre
PROV_MAX_MB = 40
PROV_JOB = {"run": False, "done": 0, "total": 0, "now": "", "error": "", "at": 0}
PROV_LOCK = threading.Lock()
_PROV_MEM = {}

# Natural Earth's short names on the maps, spelled out the way geoBoundaries names countries.
PROV_WORDS = {"rep.": "republic", "dem.": "democratic", "is.": "islands", "herz.": "herzegovina", "eq.": "equatorial",
              "s.": "south", "n.": "north", "w.": "western", "st.": "saint", "cent.": "central", "fr.": "french", "u.s.": "united states"}
PROV_ALIAS = {"united states of america": "USA", "dem. rep. congo": "COD", "dr congo": "COD", "congo": "COG", "republic of the congo": "COG",
              "côte d'ivoire": "CIV", "ivory coast": "CIV", "eswatini": "SWZ", "macedonia": "MKD", "north macedonia": "MKD",
              "czechia": "CZE", "russia": "RUS", "iran": "IRN", "syria": "SYR", "laos": "LAO", "vietnam": "VNM", "south korea": "KOR",
              "north korea": "PRK", "taiwan": "TWN", "palestine": "PSE", "w. sahara": "ESH", "western sahara": "ESH", "kosovo": "XKX",
              "bolivia": "BOL", "venezuela": "VEN", "tanzania": "TZA", "moldova": "MDA", "myanmar": "MMR", "burma": "MMR",
              "s. sudan": "SSD", "south sudan": "SSD", "brunei": "BRN", "cabo verde": "CPV", "timor-leste": "TLS", "turkey": "TUR", "türkiye": "TUR"}


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = " ".join(PROV_WORDS.get(w, w) for w in s.split())
    return re.sub(r"[^a-z ]", "", re.sub(r"\b(the|of|and)\b", " ", s)).split()


def prov_index(fetch=False):
    """geoBoundaries' list of every country's province file: {ISO3: {"name", "url", "units", "vertices", "license",
    "source"}}. Kept on disk; read from the internet only when asked (fetch) and not yet held, or a year old."""
    path = os.path.join(PROV_DIR, "index.json")
    if "index" in _PROV_MEM:
        return _PROV_MEM["index"]
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not fetch or time.time() - d.get("at", 0) < 365 * 86400:
            _PROV_MEM["index"] = d["c"]
            return d["c"]
    except (OSError, ValueError, KeyError):
        if not fetch:
            return {}
    _, raw, _ = fetch_bytes(PROV_INDEX_URL, limit=8_000_000, timeout=60)
    out = {}
    for x in json.loads(raw.decode("utf-8", "replace")):
        iso, url = str(x.get("boundaryISO") or "").upper(), x.get("simplifiedGeometryGeoJSON") or ""
        if re.fullmatch(r"[A-Z]{3}", iso) and url.startswith("https://"):
            try:
                v = int(float(x.get("admUnitCount") or 0) * float(x.get("meanVertices") or 0))
            except ValueError:
                v = 0
            out[iso] = {"name": x.get("boundaryName") or iso, "url": url, "units": x.get("admUnitCount") or "", "vertices": v,
                        "license": x.get("boundaryLicense") or "", "source": x.get("boundarySource") or ""}
    os.makedirs(PROV_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"at": time.time(), "c": out}, f)
    _PROV_MEM["index"] = out
    return out


def prov_iso(country, idx=None):
    """The ISO3 code geoBoundaries files a country under, from its name as the maps write it; '' when unknown."""
    idx = prov_index() if idx is None else idx
    low = str(country or "").strip().lower()
    if low in PROV_ALIAS:
        return PROV_ALIAS[low] if not idx or PROV_ALIAS[low] in idx else ""
    want = _norm(country)
    if not want:
        return ""
    for iso, x in idx.items():
        if _norm(x["name"]) == want:
            return iso
    for iso, x in idx.items():
        have = _norm(x["name"])
        if have and (set(want) <= set(have) or set(have) <= set(want)) and len(set(want) & set(have)) >= max(1, min(len(want), len(have))):
            return iso
    return ""


def _prov_path(iso):
    return os.path.join(PROV_DIR, f"{iso}.json")


def prov_held(country):
    iso = prov_iso(country)
    return bool(iso) and os.path.exists(_prov_path(iso))


def prov_get(country):
    """A country's provinces as held: {"country", "iso", "features": [[name, [flat lon/lat rings]]], "license",
    "source"}, or None when not downloaded."""
    iso = prov_iso(country)
    if not iso:
        return None
    if iso in _PROV_MEM:
        return _PROV_MEM[iso]
    try:
        with open(_prov_path(iso), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if len(_PROV_MEM) > 40:
        _PROV_MEM.clear()
    _PROV_MEM[iso] = d
    return d


def _rings(geom):
    t, c = (geom or {}).get("type"), (geom or {}).get("coordinates") or []
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    for poly in polys:
        for ring in poly[:1]:          # outer rings only: a province's holes are other provinces, drawn on their own
            yield ring


def prov_simplify(ring, tol=PROV_TOL):
    out, last = [], None
    for p in ring:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = round(float(p[0]), 3), round(float(p[1]), 3)
        if last is None or abs(x - last[0]) + abs(y - last[1]) >= tol:
            out += [x, y]
            last = (x, y)
    return out if len(out) >= 8 else []


def prov_fetch(country):
    """Download one country's provinces (its simplified file), simplify and keep them. Returns how many."""
    idx = prov_index(fetch=True)
    iso = prov_iso(country, idx)
    if not iso:
        raise LookupError(f"geoBoundaries has no province file for {country}.")
    x = idx[iso]
    _, raw, _ = fetch_bytes(x["url"], limit=PROV_MAX_MB * 1_000_000, timeout=120)
    gj = json.loads(raw.decode("utf-8", "replace"))
    feats = []
    for f in gj.get("features") or []:
        name = clean(str((f.get("properties") or {}).get("shapeName") or ""))[:80]
        rings = [r for r in (prov_simplify(r) for r in _rings(f.get("geometry"))) if r]
        if name and rings:
            feats.append([name, rings])
    if not feats:
        raise ValueError(f"The province file for {country} had no outlines.")
    out = {"country": country, "iso": iso, "features": feats, "license": x["license"], "source": x["source"], "at": time.time()}
    os.makedirs(PROV_DIR, exist_ok=True)
    tmp = _prov_path(iso) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    os.replace(tmp, _prov_path(iso))
    _PROV_MEM[iso] = out
    return len(feats)


def prov_theater_countries():
    from piquet.warroom import theaters_all  # imported when called: defined later
    out = []
    for t in theaters_all():
        if not t.get("retired"):
            out += [c for c in t.get("countries") or [] if c not in out]
    return out


def prov_estimate(countries):
    """(MB, [countries not yet held]) for downloading these countries' provinces."""
    idx = prov_index()
    want = [c for c in countries if not prov_held(c)]
    mb = 0.0 if idx else PROV_INDEX_MB
    for c in want:
        iso = prov_iso(c, idx) if idx else ""
        mb += (idx[iso]["vertices"] * PROV_BYTES_PER_VERTEX / 1e6) if iso else 0.6
    return round(mb, 2), want


def prov_fill(countries):
    """Download the countries' provinces one after another, in the background; PROV_JOB says how far it has got."""
    with PROV_LOCK:
        if PROV_JOB["run"]:
            return dict(PROV_JOB)
        want = [c for c in countries if not prov_held(c)]
        PROV_JOB.update(run=True, done=0, total=len(want), now="", error="", at=time.time(), stop=False)

    def run():
        errs = []
        try:
            for c in want:
                if PROV_JOB.get("stop"):
                    break
                PROV_JOB["now"] = c
                try:
                    prov_fetch(c)
                except (LookupError, ValueError) as e:
                    errs.append(str(e))
                except (OSError, HTTPError, DataCapReached) as e:
                    errs.append(f"{c}: {e}")
                    if isinstance(e, DataCapReached):
                        break
                PROV_JOB["done"] += 1
        finally:
            PROV_JOB.update(run=False, now="", error="; ".join(errs)[:400], at=time.time())
    threading.Thread(target=run, name="provinces", daemon=True).start()
    return dict(PROV_JOB)


def prov_view(country):
    """What a map needs for a country's second step: its provinces (lon/lat rings) when held, else an offer."""
    d = prov_get(country)
    if d:
        return {"country": country, "held": True, "features": d["features"],
                "source": f"geoBoundaries (gbOpen, William & Mary geoLab), from {d.get('source') or 'its sources'}; {d.get('license') or ''}".strip("; ")}
    mb, _ = prov_estimate([country])
    return {"country": country, "held": False, "features": [], "mb": mb, "known": bool(prov_iso(country)) or not prov_index()}


def prov_status():
    held = sorted(f[:-5] for f in (os.listdir(PROV_DIR) if os.path.isdir(PROV_DIR) else []) if re.fullmatch(r"[A-Z]{3}\.json", f))
    th = prov_theater_countries()
    mb, missing = prov_estimate(th)
    return {"held": held, "theaters": len(th), "missing": missing, "mb": mb, "job": dict(PROV_JOB)}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
