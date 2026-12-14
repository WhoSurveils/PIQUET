"""PROSE's machine-readable issue: every page's text with its coordinates, every claim
the page prints with its source, every map as GeoJSON and every chart as its data, so an issue can be checked
without reading its pictures. Built from the drawn SVG pages (the same drawings the PDF is printed from) and the
metadata each page carries, then written beside the PDF as issue.json and attached inside the PDF itself.

Standard library only: the Pi has no PDF library, so the attachment is a plain incremental update of the PDF Chrome
prints (classic cross-reference table, PDF 1.4).

Kept apart from the drawing code on purpose: it reads drawings and data, never Piquet's database, so the same
functions serve the build check here and an outside checker (piqb/) reading only the PDF."""
import hashlib, html, json, math, re, time, zlib

MR_VERSION = "1.0"
MR_META_ID = "piquet-mr"
MR_NUM_RX = re.compile(r"(?<![\w.])[-+−]?\$?€?£?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|(?:bn|m|k|trillion|billion|million)\b))?", re.I)
# Text that is a number but never a claim: page numbers, map scale ticks, years standing alone as axis labels.
MR_ROLE_PNO = 'data-pno="1"'
# Dates and clock times are times (keeps them apart), not figures: a day, a month and a year are never "a number
# without a claim". Day-month-year in either order, ranges ("16 to 22 November 2026", "14 NOV TO 24 NOV 2026"),
# month and year, "week 47", a clock time, and a year standing for a time (alone, after in/since/until/from/by, or in a range).
_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
MR_DATE_RX = re.compile(
    rf"\b\d{{1,2}}(?:\s+{_MON})?(?:\s*(?:to|–|-|and)\s*\d{{1,2}})?\s+{_MON}(?:\s+(?:19|20)\d\d)?\b"
    rf"|\b{_MON}\s+\d{{1,2}}(?:\s*(?:to|–|-)\s*\d{{1,2}})?(?:,?\s+(?:19|20)\d\d)?\b"
    rf"|\b{_MON}\s+(?:19|20)\d\d\b"
    r"|\bweek\s+\d{1,2}\b|\b\d{1,2}:\d{2}\b|\b(?:19|20)\d\d-\d\d-\d\d\b"
    r"|\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?\s+\d{1,2}\b"
    # an archived copy's age, counted from the date printed just before it ("22 Jul 2019, 2,694 days before today")
    r"|\b[\d,]+\s+days?\s+before(?:\s+today\b|\s*$)"          # its "today" may wrap onto the next line
    r"|(?<=\d{4}, )[\d,]+\s+d(?:a(?:ys?)?)?(?:\s+b\w*)?(?:\s+t\w*)?\s*$"    # or its "days" itself ("443 day" / "s before today")
    # a UN document's symbol (resolution 68/262 (2014), A/RES/ES-11/4, S/RES/2202 (2015)) names a document, not a figure
    r"|(?:\bresolutions?\s+|\b[A-Z]{1,2}/(?:RES/)?(?:ES-\d+/)?)\d{1,4}(?:/\d{1,4})?(?:\s*\((?:19|20)\d\d\))?"
    # a citation's locator (Article 24, Articles 24 and 25, rule 18, Chapter VII, resolution 2231, paragraph 4) is not a figure
    r"|\b(?:articles?|rules?|chapters?|resolutions?|paragraphs?|para\.?|sections?|annex|table)\s+\d+(?:\s*(?:and|,|–|-|to)\s*\d+)*\b"
    r"|\b(?:in|since|until|till|from|by|of|year)\s+(?:19|20)\d\d\b(?!\s*(?:%|bn|m\b|k\b|troops|people|soldiers|personnel))"
    r"|^\s*\(?(?:19|20)\d\d(?:\s*(?:–|-|to)\s*(?:19|20)?\d\d)?\)?(?=\s*$|\s*[,;.:)–-])"
    r"|\b(?:19|20)\d\d\s*(?:–|-|to)\s*(?:19|20)\d\d\b", re.I)


# ---------------------------------------------------------------- the metadata a drawn page carries
def mr_meta_tag(meta):
    """The page's machine-readable metadata as an SVG <metadata> element (ignored by browsers and Chrome's print)."""
    return f'<metadata id="{MR_META_ID}">{html.escape(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), quote=False)}</metadata>'


def mr_with_meta(svg, meta):
    """The SVG with its metadata put before its last </svg> (pages hold nested map <svg>s; the outer one closes last).
    An older metadata block is replaced."""
    svg = re.sub(rf'<metadata id="{MR_META_ID}">.*?</metadata>', "", svg, flags=re.S)
    head, sep, tail = svg.rpartition("</svg>")
    return (head + mr_meta_tag(meta) + sep + tail) if sep else svg


def mr_read_meta(svg):
    m = re.search(rf'<metadata id="{MR_META_ID}">(.*?)</metadata>', svg or "", re.S)
    if not m:
        return {}
    try:
        return json.loads(html.unescape(m.group(1)))
    except ValueError:
        return {}


# ---------------------------------------------------------------- the map registry a page fills while drawn
class MapLog:
    """Maps drawn on the page being made: each frame, its bounds and projection, and each point the page placed
    through the map's projection. Reset per page; read into the page's metadata after drawing."""
    maps = []

    @classmethod
    def reset(cls):
        cls.maps = []

    @classmethod
    def add(cls, frame, bounds, params, proj):
        """Register a map frame; returns a projection that records every point it places."""
        entry = {"frame": [round(v, 1) for v in frame], "bounds": [round(v, 4) for v in bounds],
                 "projection": params, "points": []}
        cls.maps.append(entry)

        def rec(lat, lon):
            px, py = proj(lat, lon)
            entry["points"].append([round(lat, 4), round(lon, 4), round(px, 1), round(py, 1)])
            return px, py
        return rec

    @classmethod
    def snapshot(cls):
        out = []
        for m in cls.maps:
            seen, pts = set(), []
            for p in m["points"]:
                k = tuple(p)
                if k not in seen:
                    seen.add(k)
                    pts.append(p)
            out.append(dict(m, points=pts[:2000]))
        return out


def mr_eq_proj(frame, bounds, vbh):
    """The projection ep_map draws with, as plain parameters, so a reader can invert it: an equirectangular map
    scaled by cos(mid-latitude), covering the frame, centred."""
    x, y, w, h = frame
    lon0, lat0, lon1, lat1 = bounds
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    sx = 520 / ((lon1 - lon0) * kx)
    k = max(w / 520, h / vbh)
    ox, oy = x + (w - 520 * k) / 2, y + (h - vbh * k) / 2
    params = {"type": "equirectangular-cosmid", "lon0": lon0, "lat1": lat1, "kx": round(kx, 6), "scale": round(sx * k, 6),
              "ox": round(ox, 3), "oy": round(oy, 3)}
    return params, (lambda lat, lon: (ox + (lon - lon0) * kx * sx * k, oy + (lat1 - lat) * sx * k))


def mr_unproject(params, px, py):
    """(lat, lon) of a page point on a map, from its projection parameters."""
    s = params["scale"]
    lon = params["lon0"] + (px - params["ox"]) / (params["kx"] * s)
    lat = params["lat1"] - (py - params["oy"]) / s
    return lat, lon


# ---------------------------------------------------------------- reading a drawn page
_TAG_RX = re.compile(r"<(/?)([a-zA-Z][\w:-]*)([^>]*?)(/?)>|([^<]+)", re.S)
_ATTR_RX = re.compile(r'([\w:-]+)\s*=\s*"([^"]*)"')


def _attrs(s):
    return {k: html.unescape(v) for k, v in _ATTR_RX.findall(s or "")}


def _num(v, d=0.0):
    try:
        return float(str(v).split()[0])
    except (TypeError, ValueError, IndexError):
        return d


def _transform(t):
    """(a, d, e, f) of translate()/scale() transforms (no rotation: rotated text is flagged, not placed)."""
    a = d = 1.0
    e = f = 0.0
    rot = False
    for name, args in re.findall(r"(\w+)\(([^)]*)\)", t or ""):
        v = [float(x) for x in re.split(r"[ ,]+", args.strip()) if x]
        if name == "translate" and v:
            e += a * v[0]
            f += d * (v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            a *= v[0]
            d *= v[1] if len(v) > 1 else v[0]
        elif name in ("rotate", "matrix", "skewX", "skewY"):
            rot = True
    return a, d, e, f, rot


def _em(weight, font):
    narrow = "Narrow" in (font or "")
    bold = _num(weight, 400) >= 700
    return (.46 if bold else .42) if narrow else (.56 if bold else .52)


def mr_texts(svg, with_class=False):
    """Every text element of a drawn page in page coordinates: [{t, x, y, size, weight, anchor, bbox, fill, rot,
    attrs}]. Follows nested <svg viewBox> scaling and translate/scale transforms, joins tspans."""
    svg = re.sub(rf'<metadata id="{MR_META_ID}">.*?</metadata>', "", svg or "", flags=re.S)
    svg = re.sub(r"<style>.*?</style>", "", svg, flags=re.S)
    stack = [(1.0, 1.0, 0.0, 0.0, False, {}, None)]      # a, d, e, f, rotated, inherited text attrs, visible box
    out, cur = [], None
    for m in _TAG_RX.finditer(svg):
        close, tag, rest, selfclose, text = m.groups()
        if text is not None:
            if cur is not None:
                cur["parts"].append(html.unescape(text))
            continue
        tag = tag.lower()
        a, d, e, f, rot, inh, clip = stack[-1]
        if close:
            if tag == "text" and cur is not None:
                t = re.sub(r"\s+", " ", "".join(cur["parts"])).strip()
                if t:
                    cur["t"] = t
                    cur.pop("parts")
                    out.append(cur)
                cur = None
            elif tag in ("g", "svg", "a") and len(stack) > 1:
                stack.pop()
            continue
        at = _attrs(rest)
        if tag in ("g", "a", "svg"):
            na, nd, ne, nf, r2 = _transform(at.get("transform"))
            nclip = clip
            if tag == "svg" and len(stack) > 1 and "viewBox" in at:
                # A nested drawing shows only its own box: text placed outside it is not printed (a world map cropped
                # to a region keeps names it cannot show), so the machine-readable copy must not list it.
                bx0, by0 = e + a * _num(at.get("x")), f + d * _num(at.get("y"))
                bx1, by1 = bx0 + a * _num(at.get("width"), 0), by0 + d * _num(at.get("height"), 0)
                if bx1 > bx0 and by1 > by0:
                    nclip = (bx0, by0, bx1, by1) if clip is None else (max(clip[0], bx0), max(clip[1], by0), min(clip[2], bx1), min(clip[3], by1))
                vb = [_num(v) for v in at["viewBox"].split()]
                x0, y0 = _num(at.get("x")), _num(at.get("y"))
                w, h = _num(at.get("width"), vb[2] if len(vb) > 2 else 1), _num(at.get("height"), vb[3] if len(vb) > 3 else 1)
                if len(vb) == 4 and vb[2] and vb[3]:
                    par = at.get("preserveAspectRatio", "")
                    # "slice" fills the box and crops (the larger scale); the default "meet" fits inside it (the smaller).
                    s = None if par == "none" else (max if "slice" in par else min)(w / vb[2], h / vb[3])
                    sx, sy = (s, s) if s else (w / vb[2], h / vb[3])
                    ox = x0 + (w - vb[2] * sx) / 2 if s else x0
                    oy = y0 + (h - vb[3] * sy) / 2 if s else y0
                    na, nd, ne, nf = sx, sy, ox - vb[0] * sx, oy - vb[1] * sy
            ninh = dict(inh)
            for k in ("font-size", "font-weight", "font-family", "text-anchor", "fill", "class", "data-role"):
                if k in at:
                    ninh[k] = at[k]
            stack.append((a * na, d * nd, e + a * ne, f + d * nf, rot or r2, ninh, nclip))
            if selfclose:
                stack.pop()
            continue
        if tag == "text":
            ta = dict(inh, **at)
            ra, rd, re_, rf, rr = _transform(at.get("transform"))
            x, y = _num(ta.get("x")) * ra + re_, _num(ta.get("y")) * rd + rf
            size = _num(ta.get("font-size"), 16)
            px_, py_ = e + a * x, f + d * y
            if clip is not None and not (clip[0] - 1 <= px_ <= clip[2] + 1 and clip[1] - 1 <= py_ <= clip[3] + 1):
                cur = None                              # outside its drawing's box: not printed
                continue
            cur = {"x": round(px_, 1), "y": round(py_, 1), "size": round(size * d, 2),
                   "weight": int(_num(ta.get("font-weight"), 400)), "anchor": ta.get("text-anchor", "start"),
                   "fill": ta.get("fill", ""), "font": ta.get("font-family", ""), "rot": rot or rr,
                   "attrs": dict({"data-role": inh["data-role"]} if inh.get("data-role") else {}, **{k: v for k, v in at.items() if k.startswith("data-")}), "parts": []}
            if with_class:
                cur["cls"] = " ".join(x for x in (inh.get("class", ""), at.get("class", "")) if x)
            if selfclose:
                cur = None
    for t in out:
        w = len(t["t"]) * t["size"] * _em(t["weight"], t["font"])
        x0 = t["x"] - w / 2 if t["anchor"] == "middle" else t["x"] - w if t["anchor"] == "end" else t["x"]
        t["bbox"] = [round(x0, 1), round(t["y"] - t["size"] * .78, 1), round(x0 + w, 1), round(t["y"] + t["size"] * .2, 1)]
        t.pop("font", None)
    return out


def mr_links(svg):
    return sorted(set(html.unescape(u) for u in re.findall(r'<a\b[^>]*(?:xlink:)?href="([^"]+)"', svg or "")))


def mr_numbers(text):
    """The numeric spans a text prints (figures, percentages, money), for coverage against the page's claims."""
    return [m.group(0).strip() for m in MR_NUM_RX.finditer(text or "") if re.search(r"\d", m.group(0))]


def mr_norm(s):
    return re.sub(r"[\s,]+", "", str(s or "")).replace("−", "-").lower()


# ---------------------------------------------------------------- the issue
def mr_claim_on_page(value, printed):
    """Whether a claim's value is printed on its page: every number it carries is (its qualifiers, "TIV m; all since the
    war began", stay in the source table), or, for a value with no number, its opening words are (wrapped or cut short)."""
    nums = [mr_norm(n) for n in mr_numbers(MR_DATE_RX.sub(" ", str(value or "")))]
    if nums:
        return all(n.lstrip("+-") in printed for n in nums)
    v = mr_norm(re.sub(r"[“”\"'‘’…]", "", str(value or "")))
    return len(v) < 2 or v[:24] in re.sub(r"[“”\"'‘’…]", "", printed)


# ---------------------------------------------------------------- claim times
_MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_TD_DMY = re.compile(rf"\b(\d{{1,2}})(?:\s*(?:to|–|-|and)\s*\d{{1,2}})?\s+({_MON})(?:\s+((?:19|20)\d\d))?\b", re.I)
_TD_MDY = re.compile(rf"\b({_MON})\s+(\d{{1,2}})(?:\s*(?:to|–|-)\s*\d{{1,2}})?(?:,?\s+((?:19|20)\d\d))?\b", re.I)
_TD_MY = re.compile(rf"\b({_MON})\s+((?:19|20)\d\d)\b", re.I)
_TD_ISO = re.compile(r"\b((?:19|20)\d\d)-(\d\d)-(\d\d)\b")
_TD_WD = re.compile(r"\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?\s+(\d{1,2})\b", re.I)
_TD_YEAR = re.compile(r"^\s*\(?((?:19|20)\d\d)(?:\s*(?:–|-|to)\s*(?:19|20)?\d\d)?\)?(?=\s*$|\s*[,;.:)–-])")


def mr_printed_date(text, span=None):
    """The first date a claim prints, as ISO text at the precision printed ("2022-02-24", "2026-11", "2014"), or "".
    span (first day, last day: its edition's period) supplies a year or month the text leaves out, and only then:
    a day and month with no year counts when it falls in the span (a map of 2022's "24 Feb" on a 2026 page is
    left undated, never given 2026), a weekday and day only when that day of the span is that weekday."""
    import datetime as _d
    t = str(text or "")
    a, b = span or (None, None)
    inside = (lambda dt: a - _d.timedelta(days=1) <= dt <= b + _d.timedelta(days=1)) if a and b else (lambda dt: False)

    def mon(m):
        return _MONTHS.get(m.lower()[:3])

    def ymd(y, m, d):
        try:
            return _d.date(y, m, d)
        except ValueError:
            return None
    best = []
    m = _TD_ISO.search(t)
    if m and ymd(int(m.group(1)), int(m.group(2)), int(m.group(3))):
        best.append((m.start(), f"{m.group(1)}-{m.group(2)}-{m.group(3)}"))
    for rx, order in ((_TD_DMY, "dmy"), (_TD_MDY, "mdy")):
        m = rx.search(t)
        if not m:
            continue
        d_, mo, y = (m.group(1), m.group(2), m.group(3)) if order == "dmy" else (m.group(2), m.group(1), m.group(3))
        mo = mon(mo)
        if not mo:
            continue
        if y:
            dt = ymd(int(y), mo, int(d_))
        else:
            dt = next((x for x in {ymd(yy, mo, int(d_)) for yy in {a.year, b.year}} if x and inside(x)), None) if a and b else None
        if dt:
            best.append((m.start(), dt.isoformat()))
    m = _TD_MY.search(t)
    if m and mon(m.group(1)):
        best.append((m.start() + .5, f"{m.group(2)}-{mon(m.group(1)):02d}"))
    m = _TD_WD.search(t)
    if m and a and b:
        wd = ("mon", "tue", "wed", "thu", "fri", "sat", "sun").index(m.group(0)[:3].lower())
        days = [a + _d.timedelta(days=k) for k in range(-1, (b - a).days + 2)]
        hit = [x for x in days if x.day == int(m.group(1)) and x.weekday() == wd]
        if len(hit) == 1:
            best.append((m.start(), hit[0].isoformat()))
    m = _TD_YEAR.search(t)
    if m:
        best.append((m.start() + .7, m.group(1)))
    return min(best)[1] if best else ""


def mr_claim_times(claims, span=None, drawn=None):
    """Fill each claim's times where it has none: published, the day its page was drawn (Piquet's page is where the
    figure was published); occurred, the first date the claim itself prints (figure, then value), read against its
    edition's span.
    A printed date after the drawing is a scheduled one (a calendar's date ahead), kept as scheduled and not put in
    order. Claims that carry times keep them. Returns the claims."""
    import datetime as _d
    pub = _d.date.fromtimestamp(drawn).isoformat() if drawn else ""
    for c in claims:
        if c.get("times"):
            continue
        t = {}
        occ = mr_printed_date(c.get("figure"), span) or mr_printed_date(c.get("value"), span)
        if occ:
            t["scheduled" if pub and occ[:len(pub)] > pub[:len(occ)] else "occurred"] = occ
        if pub:
            t["published"] = pub
        c["times"] = t
    return claims


def mr_place_claims(claims, texts):
    """Mark each claim with where it is printed: "page" when its page prints it, else "companion" (every claim of a page
    is a row of the companion's source tables, so a figure the page does not draw, such as a breakdown behind a
    graphic, is printed there and nowhere else). The machine-readable copy then says what each page shows."""
    printed = " ".join(mr_norm(t["t"]) for t in texts)
    for c in claims:
        if c.get("printed") == "page":
            continue        # its page must print it (a headline figure): mr_check lists it when the page does not
        c["printed"] = "companion" if c.get("value") and not mr_claim_on_page(c["value"], printed) else "page"
        # The elements that print it: the texts carrying its numbers, or its opening words; the editor opens these.
        if c["printed"] == "page" and c.get("value"):
            nums = [mr_norm(n).lstrip("+-") for n in mr_numbers(MR_DATE_RX.sub(" ", str(c["value"])))]
            head = mr_norm(str(c["value"]))[:24]
            c["el"] = [t["attrs"]["data-pq"] for t in texts if (t.get("attrs") or {}).get("data-pq")
                       and ((nums and any(n and n in mr_norm(t["t"]) for n in nums)) or (not nums and head[:12] and head[:12] in mr_norm(t["t"])))][:6]
    return claims


def mr_page(no, sid, title, svg, sources=None, kind="page"):
    """One page of the machine-readable issue."""
    meta = mr_read_meta(svg)
    # The draft watermark is a mark over the page, not its text: kept out of what the page says, and noted.
    texts = [t for t in mr_texts(svg) if (t.get("attrs") or {}).get("data-role") != "watermark"]
    maps = meta.get("maps") or []
    claims = []
    for k, s in enumerate(sources if sources is not None else meta.get("sources") or []):
        s = s if isinstance(s, dict) else {"figure": s[0], "value": s[1], "source": s[2], "url": s[3] if len(s) > 3 else ""}
        claims.append({"id": f"p{no}-s{k + 1}", "page": no, "figure": str(s.get("figure", "")), "value": str(s.get("value", "")),
                       **({"printed": "page"} if s.get("printed") == "page" else {}),
                       "source": str(s.get("source", "")), "url": str(s.get("url", "")),
                       "level": str(s.get("level", "")), "status": str(s.get("status", "")),
                       "times": s.get("times") or {}, "scope": s.get("scope") or {},
                       **({"override": s["override"]} if isinstance(s.get("override"), dict) else {})})
    for c in meta.get("claims") or []:
        claims.append(dict(c, id=c.get("id") or f"p{no}-c{len(claims) + 1}", page=no))
    mr_place_claims(claims, texts)
    return {"no": no, "sheet": sid, "title": title, "kind": kind, "texts": texts, "links": mr_links(svg),
            "maps": [mr_geojson(m, texts) for m in maps], "series": meta.get("series") or [], "claims": claims,
            "sha256": hashlib.sha256((svg or "").encode("utf-8")).hexdigest(), **({"watermark": "PIQUET DRAFT"} if 'data-pxwm="1"' in (svg or "") else {})}


def mr_geojson(m, texts):
    """A map as GeoJSON: each placed point a feature, with the text drawn nearest it inside the frame as its label."""
    x, y, w, h = m["frame"]
    inside = [t for t in texts if x <= t["x"] <= x + w and y <= t["y"] <= y + h]
    feats = []
    for lat, lon, px, py in m.get("points") or []:
        near = sorted(inside, key=lambda t: (t["x"] - px) ** 2 + (t["y"] - py) ** 2)
        lab = near[0]["t"] if near and (near[0]["x"] - px) ** 2 + (near[0]["y"] - py) ** 2 < 60 ** 2 else ""
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                      "properties": {"px": px, "py": py, "label": lab, "in_frame": x - 1 <= px <= x + w + 1 and y - 1 <= py <= y + h + 1}})
    labels = []
    for t in inside:
        try:
            lat, lon = mr_unproject(m["projection"], t["x"], t["y"])
        except (KeyError, ZeroDivisionError, TypeError):
            continue
        labels.append({"text": t["t"], "lat": round(lat, 3), "lon": round(lon, 3), "bbox": t["bbox"], "el": (t.get("attrs") or {}).get("data-pq")})
    return {"type": "FeatureCollection", "frame": m["frame"], "bounds": m["bounds"], "projection": m.get("projection"),
            "features": feats, "labels": labels, "legend": m.get("legend") or []}


def mr_issue(pages, meta, gazetteer=None, holds=("companion",)):
    """The whole issue: identity, pages, and every claim in one list."""
    claims = [c for p in pages for c in p["claims"]]
    if gazetteer is None:
        try:
            # 's place check: large cities (half a million or more, the most populous of a name), GeoNames via cities.json.
            from piquet.warroom import cities  # imported when called: defined later
            gazetteer = {}
            for c in sorted(cities(), key=lambda c: -(c.get("pop") or 0)):
                if (c.get("pop") or 0) >= 500_000:
                    gazetteer.setdefault(c["name"], (c["lat"], c["lon"]))
        except Exception:
            gazetteer = {}
    return {"format": "piquet-prose-issue", "version": MR_VERSION, "built_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **meta, "pages": pages, "claims": claims, "checks": mr_check(pages, gazetteer, holds)}


def mr_check(pages, gazetteer=None, holds=()):
    """What the machine-readable issue shows is missing: numbers printed with no claim behind them, claims whose value
    is not printed on their page, map points placed outside their frame, maps with no points. Each problem names its
    page. (A check, not a verdict: piqb/ scores; this lists.)"""
    out = []
    for p in pages:
        if p["kind"] != "page":
            continue
        vals = {mr_norm(c["value"]) for c in p["claims"] if c.get("value")}
        vals |= {mr_norm(n).lstrip("+-") for c in p["claims"] for n in mr_numbers(str(c.get("value") or "") + " " + str(c.get("figure") or ""))}
        valtxt = " ".join(mr_norm(c["value"]) for c in p["claims"])
        printed = " ".join(mr_norm(t["t"]) for t in p["texts"])
        last = ""
        for t in p["texts"]:
            if t["attrs"].get("data-pno") or t["attrs"].get("data-pref") or t["attrs"].get("data-role") in ("axis", "scale", "label", "head", "foot"):
                continue
            body = t["t"]
            if re.search(r"\b(?:articles?|rules?|chapters?|resolutions?|paragraphs?|sections?)\s*\(?$", last, re.I):
                body = re.sub(r"^\s*\d+(?:/\d+)?(?:\s*\((?:19|20)\d\d\))?(?:\s*(?:and|,)\s*\d+)*", " ", body)     # a locator wrapped onto this line
            last = t["t"]
            for n in mr_numbers(MR_DATE_RX.sub(" ", body)):
                nn = mr_norm(n)
                if len(re.sub(r"\D", "", nn)) < 2 and "%" not in nn:
                    continue        # a single digit: list numbers, ranks, keys
                if nn in vals or nn.lstrip("+-").rstrip(",") in vals or nn in valtxt:
                    continue
                out.append({"page": p["no"], "check": "number-without-claim", "text": t["t"][:120], "number": n, "el": [t["attrs"].get("data-pq")]})
        for c in p["claims"]:
            if c.get("printed") == "companion":
                continue        # its home is the companion's source table, which prints every claim (mr_place_claims)
            if c.get("value") and not mr_claim_on_page(c["value"], printed):
                out.append({"page": p["no"], "check": "claim-not-printed", "claim": c["id"], "value": c.get("value", "")[:80]})
        from piquet.prosecarto import page_checks  # imported when called: 's map checks
        out += page_checks(p, gazetteer)
    from piquet.proseedit import structure_checks  # imported when called: 's lint and structure rules
    out += structure_checks(pages, holds)
    return out


# ---------------------------------------------------------------- the PDF attachment (stdlib incremental update)
def _pdf_str(s):
    return "(" + s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def pdf_attach(pdf, name, data, mime="application/json"):
    """The PDF with `data` attached as an embedded file called `name` (and listed in the catalog's /AF), written as an
    incremental update. Returns the PDF unchanged when its catalog cannot be read (the sidecar file still carries
    the data)."""
    tail = pdf[-2048:]
    m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", tail)
    tr = list(re.finditer(rb"trailer\s*<<(.*?)>>\s*startxref", pdf[-8192:], re.S))
    if not m or not tr:
        return pdf
    prev = int(m.group(1))
    trailer = tr[-1].group(1)
    root = re.search(rb"/Root\s+(\d+)\s+0\s+R", trailer)
    size = re.search(rb"/Size\s+(\d+)", trailer)
    info = re.search(rb"/Info\s+(\d+)\s+0\s+R", trailer)
    if not root or not size:
        return pdf
    rn, n = int(root.group(1)), int(size.group(1))
    objs = list(re.finditer(rb"(?:^|[\r\n])%d\s+0\s+obj\s*<<(.*?)>>\s*endobj" % rn, pdf, re.S))
    if not objs:
        return pdf
    cat = objs[-1].group(1)
    if b"/Names" in cat or b"/AF" in cat:
        return pdf          # a catalog that already has a names tree: leave the file alone, the sidecar carries the data
    raw = data if isinstance(data, bytes) else data.encode("utf-8")
    comp = zlib.compress(raw, 9)
    ef, fs, nt = n, n + 1, n + 2
    body = []
    offs = {}
    base = len(pdf) + 1
    chunks = []

    def add(num, text):
        offs[num] = base + sum(len(c) for c in chunks)
        chunks.append(text)
    mime_n = "/" + re.sub(r"[^A-Za-z0-9]", lambda c: "#%02X" % ord(c.group(0)), mime)
    add(ef, (f"{ef} 0 obj\n<</Type /EmbeddedFile /Subtype {mime_n} /Filter /FlateDecode /Length {len(comp)} "
             f"/Params <</Size {len(raw)} /CheckSum <{hashlib.md5(raw).hexdigest()}>>>>>\nstream\n").encode("latin-1") + comp + b"\nendstream\nendobj\n")
    add(fs, (f"{fs} 0 obj\n<</Type /Filespec /F {_pdf_str(name)} /UF {_pdf_str(name)} /AFRelationship /Data "
             f"/Desc {_pdf_str('Machine-readable copy of this issue')} /EF <</F {ef} 0 R /UF {ef} 0 R>>>>\nendobj\n").encode("latin-1"))
    add(nt, f"{nt} 0 obj\n<</Names [{_pdf_str(name)} {fs} 0 R]>>\nendobj\n".encode("latin-1"))
    add(rn, b"%d 0 obj\n<<" % rn + cat.rstrip() + b" /Names <</EmbeddedFiles %d 0 R>> /AF [%d 0 R]>>\nendobj\n" % (nt, fs))
    xref_at = base + sum(len(c) for c in chunks)
    xref = [b"xref\n"]
    for num in sorted(offs):
        xref.append(b"%d 1\n%010d 00000 n \n" % (num, offs[num]))
    tr_txt = b"trailer\n<</Size %d /Root %d 0 R%s /Prev %d>>\nstartxref\n%d\n%%%%EOF\n" % (
        nt + 1, rn, (b" /Info %s 0 R" % info.group(1)) if info else b"", prev, xref_at)
    return pdf + b"\n" + b"".join(chunks) + b"".join(xref) + tr_txt


def pdf_attachment(pdf, name):
    """The bytes of an embedded file by name (as attached by pdf_attach), or None."""
    for fsm in re.finditer(rb"(\d+)\s+0\s+obj\s*<<(/Type /Filespec[^\n]*?)>>\s*endobj", pdf):
        d = fsm.group(2)
        if _pdf_str(name).encode("latin-1") not in d:
            continue
        ef = re.search(rb"/EF\s*<</F\s+(\d+)\s+0\s+R", d)
        if not ef:
            continue
        objs = list(re.finditer(rb"(?:^|[\r\n])%s\s+0\s+obj\s*<<(.*?)>>\s*stream\r?\n" % ef.group(1), pdf, re.S))
        if not objs:
            continue
        o = objs[-1]
        ln = re.search(rb"/Length\s+(\d+)", o.group(1))
        if not ln:
            continue
        start = o.end()
        blob = pdf[start:start + int(ln.group(1))]
        return zlib.decompress(blob) if b"/FlateDecode" in o.group(1) else blob
    return None
