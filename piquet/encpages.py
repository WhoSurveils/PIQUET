"""The encyclopedia's pages, drawn: each page set's layouts (picked by the user from the review deck), drawn from one
weekly edition and nothing else, every text block fitted to its box, and a layout check that refuses a page with text
on text or text past the page.

An edition draws one layout per page set, the sets' layouts taking turns from edition to edition (by week number); a
layout with too little data that week passes its turn to the set's next one. Layouts are fixed: a wrong figure is put
right in the data (history.json, holdings.json, the edition), and the page is drawn again. Drawn pages are kept beside
their edition, under data/encyclopedia/<theater>/<edition>/<page>.svg.

Part of intel.py's program: imported by it, after the encyclopedia."""
import base64, hashlib, html, json, math, os, re, shutil, threading, time
from collections import Counter
import sqlite3
from datetime import datetime, timedelta
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.graphics import piquet_mark, GFX_PICTS, GFX_THEMES, gfx_map, gfx_locator, gfx_clean, gfx_svg, GFX_MAX_CALLOUTS, GFX_DISCLAIMER, gfx_symbol_shape  # noqa: F401
from piquet.military import forces_paths, TROOP_FILL  # noqa: F401
from urllib.parse import urlparse, quote
from piquet.encyclopedia import *  # noqa: F401,F403
from piquet.prosemr import MapLog, mr_eq_proj, mr_with_meta, mr_page, mr_issue, pdf_attach  # noqa: F401

_SHARED = set(globals())

# ================================================================ encyclopedia pages: the drawing kit
EP_W, EP_H = 900, 1200
EP_T = GFX_THEMES["agency"]
EP_INK, EP_MUTED, EP_RULE, EP_PANEL = "#16191D", "#545B66", "#1B1F24", "#EDEFF2"
EP_ACC, EP_ALERT, EP_GREEN = "#E33A2C", "#B3121F", "#1E8449"
EP_NAVY, EP_LINE, EP_CARD = "#17202C", "#D3D8DE", "#F5F6F8"
# Piquet's own look, from its mark: graphite heads and covers, the mark's red as the one accent, cool grey panels and
# white paper, one sans-serif throughout. Kept apart from the reference yearbooks and conflict trackers it was first
# modelled on (navy, orange, beige, a book serif), so no page reads as theirs. (EP_NAVY keeps its name: it is the heading colour.)
EP_PAPER, EP_SLATE, EP_SUB = "#F4F5F7", "#4A5361", "#2B3442"
EP_BOOK = "PROSE"                                   # the book's name
EP_BOOK_FULL = "Piquet Reference of Open-Source Events"
EP_BOOK_TAG = "From the Picket Line"
EP_HF = "'Archivo Narrow','Roboto Condensed','Arial Narrow',sans-serif"
EP_BF = "Inter,'Segoe UI',Roboto,Arial,sans-serif"
EP_GN = "Arial, Helvetica, 'Liberation Sans', sans-serif"
EP_SERIF = "Inter,'Segoe UI',Roboto,Arial,sans-serif"        # reading text: the same sans as the rest, no book serif
EP_MIN_SHRINK = .66          # a fitted block never shrinks below two-thirds of its size
EP_MIN_PX = 8.7              # nor below what prints at 6.5 pt (0.75 pt a pixel, prosepre.MIN_PT): it is cut short instead
EP_SIDE_COLORS = ("#C62828", "#1F5FBF")
EP_EXTRA_PICTS = {
    "news": "M4 2.5h11.5l4.5 4.5v14.5H4zM7 9h10v1.8H7zM7 12.6h10v1.8H7zM7 16.2h7v1.8H7z",
    "signal": "M1.6 8.6a14.6 14.6 0 0 1 20.8 0l-1.7 1.7a12.2 12.2 0 0 0-17.4 0zM5.2 12.2a9.5 9.5 0 0 1 13.6 0l-1.7 1.7a7.1 7.1 0 0 0-10.2 0zM8.8 15.8a4.4 4.4 0 0 1 6.4 0L12 19z",
    "truck": "M1 8.5h12.5v8H1zM13.5 10.5h5l3.5 3.2v2.8h-8.5zM3 18.5a2 2 0 1 0 4 0 2 2 0 1 0-4 0M15 18.5a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "apc": "M1.5 14.5l3-5.5h12.5l3.5 3.5H22v4H1.5zM3.5 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0M10 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0M16.5 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "ifv": "M2 15.5h20v2.6a2.4 2.4 0 0 1-2.4 2.4H4.4A2.4 2.4 0 0 1 2 18.1zM3.5 10.5h15l2 5h-18zM8.5 7.5h5.5v3H8.5zM14 8.3h6v1.2h-6z",
    "spg": "M2 15.5h20v2.6a2.4 2.4 0 0 1-2.4 2.4H4.4A2.4 2.4 0 0 1 2 18.1zM3.5 9h11.5v6.5H3.5zM13 10.5l10.2-4.3.6 1.4L13.6 12z",
}
EP_MAPCSS = ("<style>.gmap .sea{fill:#AAD3DF}.gmap .ld{fill:#F3EEE4;stroke:#A99E8D;stroke-width:.5}.gmap .st{fill:none;stroke:#A99E8D;stroke-width:.3}"
             ".gmap .cn{font-weight:800;fill:#3A3F47;letter-spacing:.08em;paint-order:stroke;stroke:#F3EEE4;stroke-width:2px}.gmap .sn{fill:#3A3F47}"
             ".gmap .wn{font-style:italic;font-weight:700;fill:#1F4E79}.gmap .tn{fill:#3A3F47}.gmap .cty circle{fill:#FFFFFF;stroke:#16191D;stroke-width:1.1}"
             ".gmap .cty text{font:600 7px Inter,Arial,sans-serif;fill:#16191D;stroke:#F3EEE4;stroke-width:2px;paint-order:stroke}.gmap .cty.x{display:none}"
             ".gmap .isw{stroke-width:.4;opacity:.91}</style>")


class EncSkip(Exception):
    """A layout with too little data this week: the set's next layout takes its turn."""


class _Ck:
    """The text drawn on the page being made, with its box as estimated, for the layout check; and the page's own
    prefix for ids, so pages shown side by side never share one."""
    boxes = []
    pics = []          # the picture slots drawn (x0, y0, x1, y1): no text may lie on one 
    ids = 0
    pre = "e"
    foot = ""          # a line the page's source foot adds (V7: a command's counts are not added to its theaters')


def ep_e(s):
    return html.escape(str(s), quote=True)


def ep_nice(v):
    return f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)


def ep_tiv(v):
    """A TIV figure as printed beside a ratio: one decimal under 10, so the ratio can be worked from the figures shown
    (1.4 printed as "1" beside 3,501 read 1 : 2,500)."""
    return f"{v:,.1f}".rstrip("0").rstrip(".") if v < 10 else f"{v:,.0f}"


def ep_wrap(text, size, width, em=.53):
    per = max(4, int(width / (size * em)))
    words, lines, cur = str(text).split(), [], ""
    for w_ in words:
        if len(cur) + len(w_) + 1 > per and cur:
            lines.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_).strip()
    if cur:
        lines.append(cur)
    return lines


def ep_note(x, y, s, size, weight, anchor, em=None, font="", w=None):
    """Keep a text's estimated box for the layout check: (x0, y0, x1, y1, text). Narrow faces run narrower."""
    em = em or ((.46 if weight >= 700 else .42) if "Narrow" in font else (.56 if weight >= 700 else .52))
    w = len(str(s)) * size * em if w is None else w
    x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
    _Ck.boxes.append((x0, y - size * .78, x0 + w, y + size * .2, str(s)))


def ep_tx(x, y, s, size=16, weight=400, fill=EP_INK, anchor="start", font=EP_BF, style="", extra="", check=True):
    if check and "rotate(" not in extra:
        ep_note(x, y, s, size, weight, anchor, font=font)
    st = f' font-style="{style}"' if style else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:g}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" font-family="{font}"{st} {extra}>{ep_e(s)}</text>'


def ep_para(x, y, text, size, width, lh=None, **k):
    lh = lh or size * 1.3
    ls = ep_wrap(text, size, width)
    return "".join(ep_tx(x, y + i * lh, l_, size, **k) for i, l_ in enumerate(ls)), len(ls) * lh


def ep_fit(x, y, w, h, text, size=14, weight=400, fill=EP_INK, anchor="start", maxlines=6, lh=1.25, valign="top", font=EP_GN, shrink=EP_MIN_SHRINK):
    """Text wrapped to w and shrunk until it fits the box (x, y, w, h), never below two-thirds of its size nor below
    printable type (EP_MIN_PX); past maxlines it is cut at its last line with an ellipsis. y is the box's top. Returns (svg, height used)."""
    size = max(size, EP_MIN_PX)
    em, floor = (.6 if weight >= 600 else .55), max(size * shrink, EP_MIN_PX)
    while True:
        lines = ep_wrap(text, size, w, em)
        if (len(lines) <= maxlines and len(lines) * size * lh <= h) or size - .5 < floor:
            break
        size -= .5
    room = max(1, maxlines)
    if len(lines) > room:
        lines = lines[:room]
        last = lines[-1].rstrip(" ,;:")
        while last and len(last) * size * em > w - size * em:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    th = len(lines) * size * lh
    y0 = y + (h - th) / 2 if valign == "middle" else y
    ax = x + w / 2 if anchor == "middle" else x + w if anchor == "end" else x
    body = "".join(ep_tx(ax, y0 + size * .95 + i * size * lh, l_, size, weight, fill, anchor, font) for i, l_ in enumerate(lines))
    return f'<g data-fit="{x:.1f} {y:.1f} {w:.1f} {h:.1f}">{body}</g>', th


def ep_chip(x, y, w, h, fill, text, size=13, weight=700, color="#FFFFFF", rx=4):
    g, _ = ep_fit(x + 8, y + 4, w - 16, h - 8, text, size, weight, color, "middle", maxlines=2, valign="middle")
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}"/>' + g


def ep_sil(key, x, y, s, fill):
    p = EP_EXTRA_PICTS.get(key) or GFX_PICTS[key][1]
    return f'<g transform="translate({x:.1f} {y:.1f}) scale({s / 24:.3f})"><path d="{p}" fill="{fill}" fill-rule="evenodd"/></g>'


def ep_flag(country, x, y, w=36, h=24):
    """A country's flag in a thin frame: the cached flag, or its letters on grey when none is held (never under 9 px,
    which prints above the preflight's smallest type)."""
    uri = flag_uri(country)
    face = (f'<image href="{uri}" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" preserveAspectRatio="none"/>' if uri else
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#8A94A3"/><text x="{x + w / 2:.1f}" y="{y + h * .66:.1f}" text-anchor="middle" '
            f'font-size="{max(9, h * .45):.0f}" font-weight="800" fill="#FFFFFF" font-family="{EP_GN}">{ep_e((FLAG_CC.get(country) or "".join(w[0] for w in re.findall(r"[A-Z][a-z]*", country)[:2])).upper())}</text>')
    return f'<rect x="{x - 1.5:.1f}" y="{y - 1.5:.1f}" width="{w + 3:.1f}" height="{h + 3:.1f}" fill="#9AA3AE"/>' + face


def ep_rflag(country, cx, cy, r):
    """A round flag."""
    _Ck.ids += 1
    cid = f"{_Ck.pre}rf{_Ck.ids}"
    return (f'<clipPath id="{cid}"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"/></clipPath><g clip-path="url(#{cid})">{ep_flag(country, cx - r * 1.6, cy - r, r * 3.2, r * 2)}</g>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="#D0D4DA" stroke-width="1.2"/>')


EP_BASE_LABEL = re.compile(r"\b(?:cn|sn|wn|tn|cty)\b")


def ep_declutter(svg, snap, marker_r=7.0):
    """The page with base-map names (country, sea, water, town) taken off where they would mislead or not print: on the
    page's own marks (a pin, its number, its label or a note is the finding, and the finding wins; a mark's own label
    names its place), on another base name (the smaller goes), or under printable type. Returns the svg."""
    from piquet.prosemr import mr_texts  # imported when called: prosemr is imported above for the rest
    svg = pq_stamp(svg)
    ts = [t for t in mr_texts(svg, with_class=True) if (t.get("attrs") or {}).get("data-pq")]
    base = [t for t in ts if EP_BASE_LABEL.search(t.get("cls") or "")]
    if not base:
        return svg
    fg = [t for t in ts if t not in base]
    pts = [(px, py) for m in (snap or {}).get("maps") or [] for _la, _lo, px, py in m.get("points") or []]

    def hit(a, b, pad=0.5):
        return a[0] < b[2] - pad and b[0] < a[2] - pad and a[1] < b[3] - pad and b[1] < a[3] - pad
    frames = [m.get("frame") for m in (snap or {}).get("maps") or [] if m.get("frame")]
    inside = lambda bb: any(fx - 1 <= bb[0] and bb[2] <= fx + fw + 1 and fy - 1 <= bb[1] and bb[3] <= fy + fh + 1 for fx, fy, fw, fh in frames)
    # The marks as drawn: a pin sized by its count is wider than marker_r. Circles on the page (not inside the base
    # map's own svg, whose towns are small and in its own units) of a mark's size, over a map.
    page_svg = re.sub(r'<svg\b[^>]*class="gmap".*?</svg>', "", svg, flags=re.S)
    discs = [(float(m_.group(1)), float(m_.group(2)), float(m_.group(3)))
             for m_ in re.finditer(r'<circle\b[^>]*?\scx="([\d.-]+)"[^>]*?\scy="([\d.-]+)"[^>]*?\sr="([\d.]+)"', page_svg)
             if 4 <= float(m_.group(3)) <= 120]
    discs = [(cx, cy, r) for cx, cy, r in discs if not frames or inside((cx, cy, cx, cy))]
    gone = set()
    for b in base:
        if b.get("size", 99) < EP_MIN_PX or (frames and not inside(b["bbox"])) or any(hit(b["bbox"], f["bbox"]) for f in fg) or \
                any(hit(b["bbox"], (px - marker_r, py - marker_r, px + marker_r, py + marker_r), 0) for px, py in pts) or \
                any(hit(b["bbox"], (cx - r, cy - r, cx + r, cy + r), 0) for cx, cy, r in discs):
            gone.add(b["attrs"]["data-pq"])
    kept = sorted((b for b in base if b["attrs"]["data-pq"] not in gone), key=lambda t: -t.get("size", 0))
    for i, a_ in enumerate(kept):
        if a_["attrs"]["data-pq"] in gone:
            continue
        for b in kept[i + 1:]:
            if b["attrs"]["data-pq"] not in gone and a_["t"] != b["t"] and hit(a_["bbox"], b["bbox"], -0.5):
                gone.add(b["attrs"]["data-pq"])
    for pq in gone:
        svg = re.sub(rf'<text\b[^>]*\sdata-pq="{pq}"[^>]*>.*?</text>', "", svg, count=1, flags=re.S)
    return svg


def ep_map(box, x, y, w, h, shade=(), front=False, towns=True, keyed=(), names=None):
    """Piquet's base map in a panel, and its projection worked out from the map as drawn (the panel is covered by the
    map, scaled and centred), so a pin lands where the map puts the place. A map with a key (a de facto unit, disputed
    land) gives the key its own strip at the panel's foot and draws the map above it, so no pin or label can fall on
    the key. keyed: disputed territories the caller states itself (an encounter map's own strip). names: {"px": the least
    size country and sea names print at, "waters": more seas to name} (the encounter maps')."""
    svg, proj, b, keys = ep_map_draw(box, x, y, w, h, shade, front, towns, keyed, names)
    key, mh = "", h
    if keys:
        t = "* " + "; ".join(keys) + ". Natural Earth's map units, which draw de facto control."
        n_box = len(_Ck.boxes)
        _, hh = ep_fit(x + 10, 0, min(w - 20, 560), 60, t, 11.5, 600, EP_INK, maxlines=4, font=EP_GN)
        del _Ck.boxes[n_box:]                   # only measured: the key is drawn below, where it goes
        strip, least = hh + 12, 120
        if h - strip < least:
            # A small map (an encounter page's) keeps its strip with the short key: the territories' names on one
            # line, their status said once for all of them.
            short = [re.sub(r"\s*\([^)]*\)", "", k.split(":")[0]).strip() for k in keys]   # "(occupied parts)" said by the status
            t = "* " + ", ".join(short) + ": de facto control (Natural Earth)"
            _, hh = ep_fit(x + 10, 0, w - 20, 40, t, 11, 600, EP_INK, maxlines=2, font=EP_GN)
            del _Ck.boxes[n_box:]
            strip, least = hh + 10, 56
        if h - strip >= least:
            MapLog.maps.pop()                   # drawn again above the strip: the map logged is the one printed
            svg, proj, b, _k = ep_map_draw(box, x, y, w, h - strip, shade, front, towns, keyed, names)
            mh = h - strip                      # the map's own panel: the Studio finds and redraws it by this frame
            ky = y + mh
            g, hh = ep_fit(x + 10, ky + 5, w - 20, hh + 2, t, 11.5 if least == 120 else 11, 600, EP_INK, maxlines=4, font=EP_GN)
            key = (f'<rect x="{x}" y="{ky:.1f}" width="{w}" height="{strip:.1f}" fill="#FFFFFF"/>' + g
                   + f'<rect x="{x}" y="{ky:.1f}" width="{w}" height="{strip:.1f}" fill="none" stroke="{EP_RULE}" stroke-width="1"/>')
        else:                                   # a map too small to give up the strip keeps the key over its foot
            ky = y + h - hh - 14
            g, hh = ep_fit(x + 10, ky + 4, min(w - 20, 560), hh + 2, t, 11.5, 600, EP_INK, maxlines=4, font=EP_GN)
            key = f'<rect x="{x + 4}" y="{ky:.1f}" width="{min(w - 8, 572)}" height="{hh + 10:.1f}" fill="#FFFFFF" opacity=".88"/>' + g
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{mh:g}" fill="{EP_T["sea"]}"/><g>{svg}</g>{key}'
            f'<rect x="{x}" y="{y}" width="{w}" height="{mh:g}" fill="none" stroke="{EP_RULE}" stroke-width="1"/>'), proj, b


def ep_map_h(h):
    """The height of the map last drawn: less than its panel's h when a key took the panel's foot."""
    return min(h, MapLog.maps[-1]["frame"][3]) if MapLog.maps else h


def ep_map_draw(box, x, y, w, h, shade, front, towns, keyed=(), names=None):
    """The base map drawn and logged, with the de facto units starred: (svg, proj, bounds, keys)."""
    doc = {"map": {"box": list(box), "shade": [{"country": c, "color": col} for c, col in shade], "front": front, "towns": towns, "marks": 85}}
    if names:
        doc["map"].update(names_px=names.get("px") or 0, waters=names.get("waters") or ())
    svg, _proj, b = gfx_map(doc, EP_T, x, y, w, h, [])
    m_ = re.search(r'viewBox="0 0 520 ([\d.]+)"', svg)
    vbh = float(m_.group(1)) if m_ else h * 520 / w
    # The projection as plain parameters too, and every point placed through it logged, so the page's machine-readable
    # copy carries the map as GeoJSON (checks never need to read the picture).
    params, plain = mr_eq_proj((x, y, w, h), b, vbh)
    proj = MapLog.add((x, y, w, h), b, params, plain)
    # how it was drawn, so the PROSE Editor can draw it again with new bounds or layers
    MapLog.maps[-1]["draw"] = {"shade": doc["map"]["shade"], "front": front, "towns": towns}
    if names:                                   # an encounter map's larger names and its sea lanes, kept when redrawn
        MapLog.maps[-1]["draw"].update(names_px=doc["map"]["names_px"], sea_lanes=bool(doc["map"]["waters"]))
    # A de facto unit Natural Earth draws as a country is starred and keyed, never erased.
    keys = []
    for lab, why in EP_DEFACTO:
        if f">{lab}</text>" in svg:
            svg = svg.replace(f">{lab}</text>", f">{lab}*</text>")
            keys.append(why)
    # A disputed territory the map takes in (disputed.json) carries its status in the key, so a mark on it never reads
    # as a statement of whose it is (Crimea on a map of Black Sea encounters).
    keyed_ = " ".join(keys + list(keyed)).lower()
    # A front-line map says it in its foot instead (ep_map_foot), where its scale and towns leave room.
    for t in ([] if front else ep_disputed_in(b)):
        if t["name"].split(" ")[0].lower() not in keyed_:
            keys.append(f"{t['name']}: {t['status'].split(';')[0]}")
    return svg, proj, b, keys


def ep_disputed_in(bounds):
    """The disputed territories (disputed.json) at least half inside a map's bounds (lon0, lat0, lon1, lat1)."""
    from piquet.prosecarto import disputed  # imported when called: prosecarto reads the same list for its checks
    lon0, lat0, lon1, lat1 = bounds
    out = []
    for t in disputed():
        a0, b0, a1, b1 = t["box"]
        iw, ih = min(a1, lon1) - max(a0, lon0), min(b1, lat1) - max(b0, lat0)
        if iw > 0 and ih > 0 and iw * ih >= .5 * (a1 - a0) * (b1 - b0):
            out.append(t)
    return out


EP_DEFACTO = (("SOMALILAND", "Somaliland: self-declared, its statehood not recognized by the African Union, which holds to Somalia's territorial integrity"),
              ("N. CYPRUS", "Northern Cyprus: recognized by Turkey alone"),
              ("W. SAHARA", "Western Sahara: a non-self-governing territory, its status disputed"))


def ep_leader(x0, y0, x1, y1, col=EP_RULE):
    return (f'<polyline points="{x0:.1f},{y0:.1f} {x1:.1f},{y0:.1f} {x1:.1f},{y1:.1f}" fill="none" stroke="{col}" stroke-width="1.6"/>'
            f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="4.5" fill="{col}" stroke="#FFFFFF" stroke-width="1.5"/>')


def ep_tint(hexc, k):
    """A colour mixed with white: k=1 the colour itself, k=0 white."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % tuple(int(255 - (255 - c) * k) for c in (r, g, b))


def ep_svg_open(font=EP_BF):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {EP_W} {EP_H}" width="{EP_W}" height="{EP_H}" font-family="{font}">' + EP_MAPCSS


# ---------------------------------------------------------------- the frames the picked layouts sit in
def ep_book_head(D, no=None, figs_asof=""):
    """The Piquet Encyclopedia's head on every page: the page number in a navy chip, the book's name and the page's
    subject, the edition's date at the right, an orange rule under it."""
    day = D.end if getattr(D, "end", None) else datetime.now(TZ)
    o, x = [], 36
    if no is not None:
        w = 14 + 8.5 * len(str(no))
        o.append(f'<rect x="36" y="14" width="{w:.1f}" height="24" rx="3" fill="{EP_NAVY}"/>'
                 + ep_tx(36 + w / 2, 31, str(no), 13, 800, "#FFFFFF", "middle", EP_GN, extra='data-pno="1"'))
        x += w + 10
    o.append(piquet_mark("favicon-ink.svg", x - 4, 12, 28))
    x += 28
    nm = str(D.name)
    nm = nm if len(nm) <= 44 else nm[:43] + "…"
    # One line of text, so the subject always follows the book's name however wide the letters run.
    ep_note(x, 31, f"{EP_BOOK}   · {nm}", 12, 700, "start", font=EP_GN)
    o.append(f'<text x="{x:.1f}" y="31" font-size="12" font-family="{EP_GN}"><tspan font-weight="800" fill="{EP_NAVY}" letter-spacing="1.2">{EP_BOOK}</tspan>'
             f'<tspan font-weight="600" fill="{EP_MUTED}" dx="10">· {ep_e(nm)}</tspan></text>')
    o.append(ep_tx(EP_W - 36, 31, f"{day.day} {day:%b %Y}", 12, 600, EP_MUTED, "end", EP_GN))
    o.append(f'<line x1="36" y1="46" x2="{EP_W - 36}" y2="46" stroke="{EP_ACC}" stroke-width="2"/>')
    if getattr(D, "revised", False):
        r = D.figs_asof
        # a page that prints its saved figures' date carries it here, on the one line, never on a line of its own beside it
        fig = f"figures included as of {figs_asof}" if figs_asof else "figures to date as of then"
        o.append(ep_tx(EP_W - 36, 60, f"Revised {r.day} {r:%b %Y}; {fig}, events within the period", 10.5, 700, EP_ACC, "end", EP_GN))
    return "".join(o)


def ep_book_foot(sources, y=None, w=None, mark=True):
    """The foot every page carries: a fine rule, the source line, the disclaimer and the book's mark."""
    y = EP_H - 64 if y is None else y
    # Piquet's counts are what its sample of outlets reported, never every real incident.
    sources = re.sub(r"Piquet's (events|incidents)(?! \(in its sample)", r"Piquet's \1 (in its sample of outlets, not every incident)", sources, count=1)
    g, _ = ep_fit(36, y + 6, (w or EP_W - 200), 30, "Sources: " + sources + (f" {_Ck.foot}" if _Ck.foot else ""), 12, 400, EP_MUTED, maxlines=2)
    return (f'<line x1="36" y1="{y}" x2="{EP_W - 36}" y2="{y}" stroke="#C9C2B4" stroke-width="1"/>' + g
            + ep_tx(36, EP_H - 14, GFX_DISCLAIMER, 12, 700, EP_INK, font=EP_GN)
            + (ep_tx(EP_W - 36, EP_H - 30, "PIQUET", 12, 800, EP_NAVY, "end", EP_GN, extra='letter-spacing="1.2"') + piquet_mark("favicon-ink.svg", EP_W - 120, EP_H - 50, 28) if mark else ""))


def ep_frame_house(D, title, body, sources, no, figs_asof=""):
    """Piquet's house frame: the running head, the title in navy over a fine rule, the body, the foot."""
    o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(D, no, figs_asof),
         ep_tx(36, 70, D.week_label.upper(), 11.5, 700, EP_SLATE, font=EP_GN, extra='letter-spacing="1.5"')]
    g, _ = ep_fit(36, 76, EP_W - 96, 42, title, 32, 800, EP_NAVY, maxlines=1)
    o += [g, f'<line x1="36" y1="120" x2="{EP_W - 60}" y2="120" stroke="{EP_NAVY}" stroke-width="1.2"/>', body(132), ep_book_foot(sources), "</svg>"]
    return "".join(o)


def ep_frame_agency(D, title, deck, body, sources, no):
    """The chapter frame: running head, the chapter-style headline in navy, the deck in the book serif, body, foot."""
    t_lines = ep_wrap(title, 46, EP_W - 96, .52)[:2]
    o = [ep_svg_open(), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(D, no),
         ep_tx(36, 66, D.week_label, 17, 400, EP_SLATE, font=EP_GN)]
    y = 122
    for l_ in t_lines:
        o.append(ep_tx(36, y, l_, 46, 800, EP_INK, font=EP_GN))
        y += 50
    d, dh = ep_para(36, y + 4, deck, 19, EP_W - 96, 26, weight=400, fill=EP_INK, font=EP_SERIF)
    o += [d, body(y + dh + 18), ep_book_foot(sources, EP_H - 72, EP_W - 160), "</svg>"]
    return "".join(o)


def ep_frame_panel(D, title, intro, body, sources):
    """The strategic-geography frame: running head, headline, the intro in a beige panel in the book serif, body, foot."""
    o = [ep_svg_open(), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(D),
         ep_tx(36, 94, title, 32, 800, EP_NAVY, font=EP_GN)]
    ls = ep_wrap(intro, 16, EP_W - 132, .5)
    o.append(f'<rect x="36" y="112" width="{EP_W - 96}" height="{len(ls) * 22 + 28}" fill="{EP_PANEL}"/>')
    o += [ep_tx(54, 138 + i * 22, l_, 16, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(ls)]
    o += [body(112 + len(ls) * 22 + 46), ep_book_foot(sources), "</svg>"]
    return "".join(o)


# ================================================================ encyclopedia pages: one edition, read for drawing
def _confl_raw():
    return conflicts_doc()


def enc_quarantine(ed):
    """An edition as it may be drawn now: the kinds QUARANTINE withholds taken out of it, so a stored edition built before
    the 2026-11-22 audit never prints them again. The dead and hurt summed from reports (its toll), and the attacks placed
    from reports (strikes, incidents, Piquet's points on the map data). ACLED, UCDP, FIRMS and the S2 sites stay."""
    if not isinstance(ed, dict):
        return ed
    ed = dict(ed)
    if withheld("tolls"):
        T_ = ed.get("toll") or {}
        ed["toll"] = {"days": [dict(d, killed=0, wounded=0, events=[]) for d in T_.get("days") or []], "events": [], "left_out": [],
                      "withheld": withheld("tolls")}
        ed["events"] = [dict(e, killed=0, drones=0, missiles=0) for e in ed.get("events") or []]
        for w in ed.get("weeks") or []:
            if isinstance(w, dict) and w.get("toll"):
                w["toll"] = {"days": [], "events": [], "left_out": []}
    if withheld("attacks"):
        ed["strikes"], ed["incidents"], ed["incident_kinds"] = [], [], {}
        md = dict(ed.get("mapdata") or {})
        md["sites"] = []   # sites hit are counted from the placed attacks
        for k in ("piquet", "incidents", "strikes", "pts"):
            md.pop(k, None)
        ed["mapdata"] = md
        for w in ed.get("weeks") or []:
            if isinstance(w, dict):
                w["strikes"], w["incidents"] = [], []
    return ed


class EncData:
    """What the pages read from one edition, worked out once: every figure, place and sentence a page shows."""

    def __init__(self, ed):
        ed = enc_quarantine(ed)
        self.ed = ed
        self.tid, self.name = ed["theater"], ed.get("name") or ed["theater"]
        # A command's or group's edition (piquet/encscopes.py): the theater-only pages stand aside.
        self.scoped = ed.get("scope") in ("command", "group", "trace", "profile")
        s, e = datetime.fromtimestamp(ed["start"], TZ), datetime.fromtimestamp(ed["end"] - 1, TZ)
        self.start, self.end, self.week = s, e, s.isocalendar()[1]
        # V3: the figures to date (losses, forces, deployments, memberships) are read when an edition is built. Built more
        # than two days after its period (a rebuild), they are as of that day, and every page says so; events stay inside the period.
        fa = ed.get("figs_at") or ed.get("at") or ed["end"]
        self.revised = fa > ed["end"] + 2 * 86400
        self.figs_asof = datetime.fromtimestamp(fa, TZ) if self.revised else e
        self.span = f"{s.day} to {e.day} {e:%B %Y}" if s.month == e.month else f"{s.day} {s:%B} to {e.day} {e:%B %Y}"
        self.week_label = f"Week {self.week}, {s.day} to {e.day} {e:%b %Y}" if s.month == e.month else f"Week {self.week}, {s.day} {s:%b} to {e.day} {e:%b %Y}"
        self.text = ed.get("text") or {}
        self.sig = ed.get("signals") or {}
        self.days = [(s.date() + timedelta(days=i)) for i in range(7)]
        # A monthly edition: its bars are its weeks, each figure a week against a week, and its words say "month".
        self.month = ed.get("kind") == "month"
        self.period, self.unit = ("month", "a week") if self.month else ("week", "a day")
        self.this = f"this {self.period}"
        wks = ed.get("weeks") or []
        self.bar_short = [f"W{w['week']}" for w in wks] if self.month else list("MTWTFSS")
        self.bar_long = [f"Wk {w['week']}" for w in wks] if self.month else ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        if self.month or ed.get("kind") == "ed":     # a trace's or profile's edition (piquet/encstory.py) names its own span
            self.week_label = ed.get("label") or self.week_label
            self.span = ed.get("label") or self.span
        self.pla = [d for d in ed.get("pla") or []]
        self.pla_ok = [d for d in self.pla if d.get("aircraft") is not None]
        self.js = ed.get("js") or []
        self.main = ed.get("main") or []
        self.strikes = ed.get("strikes") or []
        C = _confl_raw()
        self.zones = {k: tuple(v) for k, v in (C.get("pla_zones") or {}).items()}
        self.median = [tuple(p) for p in ((C.get("lines") or {}).get("taiwan-median") or {}).get("pts", [])]
        parts = (ed.get("todate") or {}).get("parts") or {}
        self.parts = parts
        aid = parts.get("aid") or {}
        # Arms delivered to each actor, as SIPRI's database gives them: {country: {"from", "to", "items": [(supplier, TIV m, url)]}}.
        self.arms = {}
        for c, a in aid.items():
            if c == "_purl" or not a or not (a.get("arms") or {}).get("items"):
                continue
            self.arms[c] = {"from": a["arms"].get("from"), "to": a["arms"].get("to"), "recipient": a["arms"].get("recipient") or c, "kind": a["arms"].get("kind") or "state",
                            "items": [(x["label"], x["value"], ((x.get("cites") or [{}])[0]).get("url", "")) for x in a["arms"]["items"]],
                            "meta": {x["label"]: {"years": x.get("years") or [], "what": x.get("what") or []} for x in a["arms"]["items"]}}
        # The theater's own pair for the ledger (its opposing states) and the year its war began, hand-kept in conflicts.json.
        tdef = next((t for t in C.get("theaters") or [] if t.get("id") == self.tid), {})
        self.war_start, self.arms_pair = tdef.get("war_start"), list(tdef.get("arms_pair") or [])
        self.tdef = tdef
        # Aid given against committed, the Kiel tracker's way: (country, [(donor, committed bn, given bn, url)], (committed bn, given bn)).
        self.donors = None
        for c, a in aid.items():
            if c != "_purl" and a and a.get("donors"):
                rows = []
                for x in a["donors"]["items"]:
                    g = re.match(r"\$([\d.,]+) bn (?:given|allocated) of \$([\d.,]+) bn", x.get("text") or "")
                    if g:
                        rows.append((x["label"], float(g.group(2).replace(",", "")), float(g.group(1).replace(",", "")), ((x.get("cites") or [{}])[0]).get("url", "")))
                tot = a["donors"]["total"]
                self.donors = (c, rows, (round(tot["committed"] / 1000, 1), round(tot["allocated"] / 1000, 1)))
                self.donors_n = a["donors"].get("n")
                break
        self.hist = ed.get("history") or {}
        self.forces = ed.get("forces") or {}
        hl = {a["country"]: a for a in self.hist.get("actors") or []}
        self.actors = [(c, hl.get(c)) for c in (ed.get("actors") or [])]

    def side_of(self, country):
        """The index of the side a country is on (0 or 1), from the theater's sides and their words; -1 when on neither."""
        for i, (side, words) in enumerate((self.ed.get("sides") or {}).items()):
            if country in [side] + list(words or []):
                return i
        return -1

    def color(self, country):
        i = self.side_of(country)
        return EP_SIDE_COLORS[i] if i in (0, 1) else EP_MUTED

    def lab(self, iso):
        """A day as a bar or a line names it; in a monthly edition, the week it starts."""
        d = datetime.fromisoformat(iso)
        return f"Wk {d.isocalendar()[1]}" if self.month else f"{d:%a %-d}"

    def wk(self, k):
        """(this week, the week before, days of the week before held) of a signal."""
        s = self.sig.get(k) or {}
        return s.get("week"), s.get("prev"), s.get("prev_days") or 0

    def per_day(self, k):
        """(this week a day, week before a day, days held of the week before): never raw week totals."""
        s = self.sig.get(k) or {}
        w, p, d = s.get("week"), s.get("prev"), s.get("prev_days") or 0
        return ((w / (s.get("days") or 7)) if w is not None else None), (p / d if p is not None and d else None), d

    def pla_series(self, key):
        return [d.get(key) for d in self.pla]

    def topday(self):
        return max(self.pla_ok, key=lambda d: d["aircraft"]) if self.pla_ok else None


# The signals a numbers page can lead with when the theater has no Taiwan MND reports, each with its picture.
EP_LEAD_ICONS = {"strikes": "missile", "killed": "person", "civ": "person", "drones": "drone", "missiles": "missile", "pla_air": "jet",
                 "pla_ships": "ship", "pla_crossed": "jet", "pla_official": "ship", "ships": "ship", "fires": "missile", "ioda": "signal",
                 "air_key": "jet", "events": "news", "unsc": "person", "ground_gain": "tank", "ground_loss": "tank"}


# Held off the numbers pages until the death counts are read right (the toll's fixes): one misread story put 74
# deaths in a day.
EP_LEAD_HELD = {"killed", "civ"}


def ep_sig_name(D, k, lab):
    """A signal's name on a page, said for where it counts: new events are those first reported that day in the
    theater (a command: in its theaters; a group: naming its members)."""
    if k != "events":
        return lab
    sc = D.ed.get("scope") or "theater"
    return {"command": "New events in its theaters", "group": "New events naming its members"}.get(sc, "New events in the theater")


def ep_lead_rows(D, n=4):
    """[(label, this week, week before, days of week before held, daily values, icon, source)]: Taiwan MND's four daily
    counts where the theater has them, else its lead signals with a value this week."""
    if D.pla_ok:
        out = []
        for lab, key, sk, ic in (("PLA aircraft around Taiwan", "aircraft", "pla_air", "jet"), ("Crossed the median line", "crossed", "pla_crossed", "jet"),
                                 ("PLA navy ships", "ships", "pla_ships", "ship"), ("PRC official ships", "official", "pla_official", "ship")):
            d = D.pla_series(key)
            if not any(v is not None for v in d):
                continue
            _, p, pdays = D.wk(sk)
            out.append((lab, sum(v for v in d if v), p, pdays, d, ic, "Taiwan MND"))
        return out[:n]
    out = []
    for k in ENC_LEAD:
        if k in EP_LEAD_HELD:
            continue
        s = D.sig.get(k)
        if not s or not s.get("week") or not any(v is not None for v in s.get("daily") or []):
            continue
        lab = SIG_LABEL.get(k, (k, "", ""))
        out.append((ep_sig_name(D, k, lab[0]), s["week"], s.get("prev"), s.get("prev_days") or 0, s["daily"], EP_LEAD_ICONS.get(k, "missile"), lab[2]))
    return out[:n]


def ep_sources_pla(D):
    rows = [(f"PLA activity, {d['day']}", f"{d['aircraft']} aircraft, {d['crossed']} across the median line, {d['ships']} navy ships, {d['official']} official ships",
             "Taiwan Ministry of National Defense", d.get("url", "")) for d in D.pla_ok]
    rows += [(f"Japan Joint Staff release, {j['day']}", j["title"], "Japan Joint Staff Office", j["url"]) for j in D.js]
    return rows


def ep_sources_lead(D, rows):
    if D.pla_ok:
        return ep_sources_pla(D)
    # The period named as the edition's own: a monthly edition's figure is "this month" (F0's machine copy found the
    # monthly source rows still said "this week").
    per = getattr(D, "period", "week")
    return [(lab, f"{ep_nice(v)} this {per}" + (f"; {ep_nice(p)} over the {pdays} days held the {per} before" if p is not None else ""), src, "")
            for lab, v, p, pdays, d, ic, src in rows]


# ================================================================ set 1: the week in numbers
def lay_cards(D, no):
    """Briefing cards: one card per figure, its change a day against the week before, and its seven days as bars."""
    rows = ep_lead_rows(D, 4)
    if len(rows) < 3:
        raise EncSkip("Fewer than three daily figures.")
    cards = [(lab, v, p, pdays, d, ic) for lab, v, p, pdays, d, ic, _ in rows]
    js = D.sig.get("js_china") or {}
    if D.pla_ok and js.get("daily"):
        cards.append(("Japan Joint Staff releases on Chinese forces", js.get("week"), js.get("prev"), js.get("prev_days") or 0, js["daily"], "jet"))
    ev = D.sig.get("events") or {}
    if ev.get("daily") and len(cards) < 6 and not any(c[0] == SIG_LABEL["events"][0] for c in cards):
        cards.append(("War events first reported", ev.get("week"), ev.get("prev"), ev.get("prev_days") or 0, ev["daily"], None))
    lead = D.text.get("tw_lead") or D.text.get("strike_lead") or f"The {D.period} of {D.span}, each figure {D.unit} against the {D.period} before."
    placed = []

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 64, lead, 21, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 84
        cw, chh, gap = (EP_W - 72 - 20) / 2, 286, 20
        for i, (lab, v, p, pdays, d, ic) in enumerate(cards[:6]):
            held = sum(1 for x_ in d if x_ is not None) or 1
            x = 36 + (i % 2) * (cw + gap)
            yy = y + (i // 2) * (chh + gap)
            a_now, a_prev = (v / held, p / pdays) if p is not None and pdays and v is not None else (None, None)
            up = a_now is not None and a_now > a_prev + .05
            col = EP_ALERT if up else EP_GREEN if a_now is not None and a_now < a_prev - .05 else EP_MUTED
            o.append(f'<rect x="{x:.1f}" y="{yy}" width="{cw:.1f}" height="{chh}" rx="8" fill="{EP_CARD}"/><rect x="{x:.1f}" y="{yy}" width="6" height="{chh}" rx="3" fill="{col}"/>')
            if ic:
                o.append(ep_sil(ic, x + cw - 52, yy + 16, 34, "#C3CAD4"))
            g, _ = ep_fit(x + 22, yy + 16, cw - 90, 40, lab.upper(), 13, 800, EP_MUTED, maxlines=2)
            o.append(g)
            vs = ep_nice(v)
            o.append(ep_tx(x + 22, yy + 122, vs, 74, 800, EP_INK, font=EP_GN))
            if a_now is not None:
                arrow = "▲" if up else "▼" if col == EP_GREEN else "="
                cx_ = x + 26 + len(vs) * 42
                o.append(ep_chip(cx_, yy + 74, min(170, x + cw - 12 - cx_), 32, col, f"{arrow} {a_now:.1f} {D.unit} vs {a_prev:.1f}", 14))
                u_ = D.unit.split()[-1]
                g, _ = ep_fit(cx_ + 4, yy + 112, x + cw - 16 - cx_, 18, f"last {D.period}: {ep_nice(p)} in {pdays} {u_}{'s' if pdays != 1 else ''} held", 13, 600, EP_MUTED, maxlines=1)
                o.append(g)
            bx, bw, bh = x + 22, (cw - 44) / max(1, len(d)), 86
            top = max([x_ for x_ in d if x_ is not None] + [1])
            for j, dv in enumerate(d):
                cx = bx + j * bw
                if dv is None:
                    o.append(f'<rect x="{cx + 4:.1f}" y="{yy + 160:.1f}" width="{bw - 8:.1f}" height="{bh}" fill="none" stroke="{EP_LINE}" stroke-dasharray="3 3"/>')
                else:
                    hh = max(3, bh * dv / top)
                    o.append(f'<rect x="{cx + 4:.1f}" y="{yy + 160 + bh - hh:.1f}" width="{bw - 8:.1f}" height="{hh:.1f}" rx="2" fill="{EP_ALERT if dv == top and d.count(top) == 1 else "#8C98A8"}"/>')
                    o.append(ep_tx(cx + bw / 2, yy + 156 + bh - hh, ep_nice(dv), 11.5, 700, EP_INK, "middle", EP_GN))
                o.append(ep_tx(cx + bw / 2, yy + 266, D.bar_short[j] if j < len(D.bar_short) else "", 12, 700, EP_MUTED, "middle", EP_GN))
        y += math.ceil(len(cards[:6]) / 2) * (chh + gap)
        strip, _h, got = ep_event_strip(D, y + 6, EP_H - 100, D.main, "THE WEEK'S MOST REPORTED")
        if strip:
            o.append(strip)
            placed.extend(got)
        return "".join(o)
    src = ("Taiwan Ministry of National Defense, daily PLA activity; Japan Joint Staff Office; Piquet's events." if D.pla_ok
           else "Piquet's events and the theater's daily signals, each named with its source in the table.") + f" Dashed: {D.unit} Piquet was not running."
    title = "Taiwan Strait: the week in numbers" if D.pla_ok and not D.scoped else f"{D.name}: the {D.period} in numbers"
    svg = ep_frame_house(D, title, body, src, no)
    return svg, ep_sources_lead(D, rows) + ep_pic_rows(placed)


def lay_big(D, no):
    """Big numbers: each figure huge, its change a day against the week before, its seven days as bars beside it."""
    rows = ep_lead_rows(D, 4)
    if len(rows) < 3:
        raise EncSkip("Fewer than three daily figures.")
    small = []
    for k in (["js_china", "events", "pla_balloons"] if D.pla_ok else ["unsc", "fires", "ioda"]):
        s = D.sig.get(k)
        if s and s.get("week") is not None:
            small.append((ep_sig_name(D, k, SIG_LABEL.get(k, (k,))[0]), s["week"], s.get("prev")))
    intro = " ".join(x for x in (D.text.get("tw_lead"), D.text.get("tw_ships")) if x) or D.text.get("strike_lead") or \
        f"The {D.period} of {D.span}: each figure against the {D.period} before, {D.unit} against {D.unit}."
    if D.month and D.text.get("since"):
        intro += " " + D.text["since"]
    days = D.bar_long
    placed = []

    def body(y):
        o = [f'<rect x="36" y="{y}" width="{EP_W - 72}" height="118" fill="{EP_PANEL}"/>']
        g, _ = ep_fit(54, y + 12, EP_W - 108, 96, intro, 17, 400, EP_INK, maxlines=4, valign="middle", font=EP_BF)
        o.append(g)
        y += 140
        for i, (lab, v, p, pdays, d, ic, _) in enumerate(rows):
            yy = y + i * 150
            held = sum(1 for x_ in d if x_ is not None) or 1
            o.append(ep_sil(ic, 36, yy + 4, 40, EP_INK))
            g, _ = ep_fit(90, yy + 8, 360, 20, lab.upper(), 15, 800, EP_INK, maxlines=1, font=EP_HF)
            o.append(g)
            vs = ep_nice(v)
            o.append(ep_tx(90, yy + 96, vs, 68, 800, EP_ALERT, font=EP_HF))
            if p is not None and pdays:
                a_, b_ = v / held, p / pdays
                cx_ = 90 + len(vs) * 33 + 14
                o.append(ep_tx(cx_, yy + 70, f"{'▲' if a_ > b_ + .05 else '▼' if a_ < b_ - .05 else '='} {a_:.1f} {D.unit}", 20, 800, EP_ALERT if a_ > b_ + .05 else EP_GREEN))
                g, _ = ep_fit(cx_, yy + 80, 460 - cx_, 18, f"{D.period} before: {b_:.1f} {D.unit} ({pdays} {D.unit.split()[-1]}s held)", 13, 400, EP_MUTED, maxlines=1, font=EP_BF)
                o.append(g)
            bx, bh = 470, 80
            bw = 364 / max(1, len(d))
            top = max([x_ for x_ in d if x_ is not None] + [1])
            for j, dv in enumerate(d):
                o.append(ep_tx(bx + j * bw + (bw - 10) / 2, yy + 118, days[j], 12, 600, EP_MUTED, "middle"))
                if dv is None:
                    o.append(f'<rect x="{bx + j * bw:.1f}" y="{yy + 20}" width="{bw - 10}" height="80" fill="none" stroke="{EP_LINE}" stroke-dasharray="3 3"/>')
                    continue
                hh = max(2, bh * dv / top)
                o.append(f'<rect x="{bx + j * bw:.1f}" y="{yy + 100 - hh:.1f}" width="{bw - 10}" height="{hh:.1f}" fill="{EP_ALERT if dv == top and dv > 0 and d.count(top) == 1 else EP_ACC}"/>')
                o.append(ep_tx(bx + j * bw + (bw - 10) / 2, yy + 94 - hh, ep_nice(dv), 12, 700, EP_INK, "middle"))
            o.append(f'<line x1="36" y1="{yy + 136}" x2="{EP_W - 36}" y2="{yy + 136}" stroke="#D5DAE1"/>')
        y += len(rows) * 150 + 4
        for i, (lab, v, p) in enumerate(small[:3]):
            x = 36 + i * (EP_W - 72) / 3
            o.append(ep_tx(x, y + 40, ep_nice(v), 40, 800, EP_INK, font=EP_HF))
            if p is not None and p != v:
                o.append(ep_tx(x + 14 + len(ep_nice(v)) * 20, y + 30, f"{'▲' if v > p else '▼'} {ep_nice(abs(v - p))}", 15, 800, EP_ALERT if v > p else EP_GREEN))
            g, _ = ep_fit(x, y + 52, (EP_W - 72) / 3 - 20, 40, lab, 14, 400, EP_MUTED, maxlines=2, font=EP_BF)
            o.append(g)
        y += 104 if small else 0
        strip, _h, got = ep_event_strip(D, y + 10, EP_H - 100, D.main, "THE WEEK'S MOST REPORTED")
        if strip:
            o.append(strip)
            placed.extend(got)
        return "".join(o)
    top = D.topday()
    deck = (f"Every figure against the week before. {datetime.fromisoformat(top['day']):%A %-d %B} was the busiest day of the week in the air." if top
            else f"Every figure against the {D.period} before, {D.unit} against {D.unit}.")
    title = "Taiwan Strait: this week in numbers" if D.pla_ok and not D.scoped else f"{D.name}: {D.this} in numbers"
    src = ("Taiwan Ministry of National Defense, daily PLA activity reports; Japan Joint Staff Office press releases; Piquet's events. Each figure is in the table."
           if D.pla_ok else "Piquet's events and daily signals, each named with its source in the table.")
    svg = ep_frame_agency(D, title, deck, body, src, no)
    return svg, ep_sources_lead(D, rows) + ep_pic_rows(placed)


def lay_strait(D, no):
    """Map and numbers (the Taiwan Strait): the week in numbers, the strait with each area Taiwan MND named, the median
    line, the busiest day called out, and the aircraft by day."""
    top = D.topday()
    if D.scoped:
        raise EncSkip("The strait's own map is drawn on the Taiwan Strait theater's pages.")
    if not top or not D.zones or len(D.median) < 2:
        raise EncSkip("No Taiwan MND reports for the week.")
    air = [d.get("aircraft") for d in D.pla]
    cross = [d.get("crossed") or 0 for d in D.pla_ok]
    ships = [d["ships"] for d in D.pla_ok if d.get("ships") is not None]
    offi = [d.get("official") or 0 for d in D.pla_ok]
    held = len(D.pla_ok)
    _, ap, ad = D.wk("pla_air")
    _, op_, od = D.wk("pla_official")
    zone_days = {z: sum(1 for d in D.pla_ok if z in (d.get("zones") or [])) for z in D.zones}
    td = datetime.fromisoformat(top["day"])
    nums = [(f"{sum(v for v in air if v)}", f"PLA aircraft around Taiwan ({sum(v for v in air if v) / held:.1f} a day" + (f"; {ap / ad:.1f} the week before)" if ap is not None and ad else ")")),
            (f"{sum(cross)}", "of them crossed the median line")]
    if ships:
        nums.append((f"{sum(ships)}", f"PLA navy ship sightings, {min(ships)} to {max(ships)} a day"))
    nums.append((f"{sum(offi)}", f"PRC official ships ({sum(offi) / held:.1f} a day" + (f"; {op_ / od:.1f} the week before)" if op_ is not None and od else ")")))
    if D.sig.get("js_china"):
        nums.append((f"{D.wk('js_china')[0]:g}", "Japan Joint Staff releases on Chinese forces"))
    nums.append((f"{top['aircraft']}", f"aircraft on {td:%A %-d %B} alone"))
    intro = " ".join(x for x in (D.text.get("tw_lead"), D.text.get("tw_ships"), D.text.get("tw_peak")) if x)
    CN = EP_ALERT

    def body(y):
        o = [ep_tx(36, y + 4, "The week in numbers", 19, 800, EP_INK)]
        for i, (v, lab) in enumerate(nums[:6]):
            x, yy = 36, y + 34 + i * 22
            ep_note(x, yy, v + " – " + lab, 19, 500, "start", w=len(v) * 19 * .58 + len(" – " + lab) * 15 * .5)
            o.append(f'<text x="{x}" y="{yy}" font-size="19" font-weight="800" fill="{EP_INK}">{ep_e(v)}<tspan font-size="15" font-weight="500"> – {ep_e(lab)}</tspan></text>')
        y += 150
        mx, my, mw, mh = 36, y, EP_W - 72, 520
        m, proj, box = ep_map((116.0, 21.0, 126.5, 28.0), mx, my, mw, mh, shade=[("Taiwan", "#BFD3F2"), ("China", "#F4C7B8")])
        o.append(m)
        a, b = proj(*D.median[0]), proj(*D.median[1])
        o.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{EP_INK}" stroke-width="2.5" stroke-dasharray="7 5"/>')
        ang = math.degrees(math.atan2(a[1] - b[1], a[0] - b[0]))
        mxp, myp = a[0] + (b[0] - a[0]) * .44, a[1] + (b[1] - a[1]) * .44
        nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
        if nx > 0:
            nx, ny = -nx, -ny
        lx_, ly_ = mxp + nx * 30, myp + ny * 30
        o.append(ep_tx(lx_, ly_, "Median line", 15, 800, EP_INK, "middle", extra=f'transform="rotate({ang:.1f} {lx_:.1f} {ly_:.1f})" dominant-baseline="hanging" stroke="#FFFFFF" stroke-width="4" paint-order="stroke"'))
        for z, (lat, lon) in D.zones.items():
            px, py = proj(lat, lon)
            for j in range(min(zone_days.get(z, 0), 12)):
                an = j * 2.4
                rr = 6 + 3.2 * math.sqrt(j)
                o.append(ep_sil("jet", px + rr * math.cos(an) - 7, py + rr * math.sin(an) - 7, 14, CN))
        busiest = max(D.zones, key=lambda z: (z in (top.get("zones") or []), zone_days.get(z, 0)))
        p = proj(*D.zones[busiest])
        o.append(ep_leader(mx + 30, my + 380, p[0], p[1]))
        o.append(f'<rect x="{mx + 14}" y="{my + 330}" width="250" height="92" fill="#FFFFFF" stroke="{EP_RULE}"/>')
        o.append(ep_tx(mx + 26, my + 354, f"{td:%a %-d %b}", 15, 800, CN))
        g, _ = ep_fit(mx + 26, my + 362, 226, 54, f"{top['aircraft']} aircraft in one day, {top['crossed']} of them across the median line", 14, 400, EP_INK, maxlines=3)
        o.append(g)
        if D.text.get("tw_ships") and "eastern" in D.zones:
            p = proj(*D.zones["eastern"])
            o.append(f'<rect x="{mx + mw - 254}" y="{my + 380}" width="240" height="70" fill="#FFFFFF" stroke="{EP_RULE}"/>')
            g, _ = ep_fit(mx + mw - 244, my + 388, 222, 56, D.text["tw_ships"], 14, 400, EP_INK, maxlines=3, valign="middle")
            o.append(g + ep_leader(mx + mw - 254, my + 415, p[0], p[1]))
        lx, ly = mx + mw - 236, my + 14
        o.append(f'<rect x="{lx}" y="{ly}" width="222" height="84" fill="#FFFFFF" stroke="{EP_RULE}"/>')
        o.append(ep_sil("jet", lx + 12, ly + 12, 20, CN) + ep_tx(lx + 40, ly + 28, "One per day the area was named", 12.5, 600, EP_INK))
        o.append(f'<line x1="{lx + 12}" y1="{ly + 52}" x2="{lx + 34}" y2="{ly + 52}" stroke="{EP_INK}" stroke-width="2.5" stroke-dasharray="6 4"/>' + ep_tx(lx + 40, ly + 56, "Median line (approx.)", 13.5, 600, EP_INK))
        o.append(ep_tx(lx + 12, ly + 76, "Areas as Taiwan's MND reports them", 11.5, 400, EP_MUTED))
        o.append(ep_edge_ticks(box, proj, mx, my, mw, mh, avoid=[(lx, ly, lx + 222, ly + 84), (mx + 14, my + 330, mx + 264, my + 422), (mx + mw - 254, my + 380, mx + mw - 14, my + 450)]))
        y = my + mh + 22
        per = max(1, math.ceil(max(v or 0 for v in air) / 15))
        o.append(ep_tx(36, y + 8, "Aircraft by day", 17, 800, EP_INK) + ep_tx(EP_W - 36, y + 8, f"✈ = {per} aircraft", 13, 600, EP_MUTED, "end"))
        cw = (EP_W - 72) / 7
        for i, (dd, v) in enumerate(zip(D.days, air)):
            x = 36 + i * cw
            for j in range(math.ceil((v or 0) / per)):
                r_, c_ = divmod(j, 5)
                o.append(ep_sil("jet", x + 6 + c_ * 20, y + 22 + r_ * 20, 18, CN if v == max(a_ or 0 for a_ in air) else EP_INK))
            o.append(ep_tx(x + 6, y + 22 + 3 * 20 + 26, f"{dd:%a %-d}: {v if v is not None else '–'}", 14, 700, EP_INK))
        return "".join(o)
    return ep_frame_panel(D, "The Taiwan Strait this week", intro, body,
                         "Taiwan Ministry of National Defense daily reports; Japan Joint Staff Office; map: Natural Earth."), ep_sources_pla(D)


# ================================================================ set 2: who arms whom
_EP_PT = {}


def ep_country_point(name):
    """(lat, lon) of a country's middle, for a pin: the middle of its largest outline as Piquet's maps draw it. None when
    no outlines are held."""
    if name in _EP_PT:
        return _EP_PT[name]
    from piquet.briefs import geo_shapes  # imported when called: defined later
    pt = None
    try:
        from piquet.warroom import tw_geo_name  # imported when called: defined later
        L = geo_shapes("countries")
        sc = L["scale"]
        want = tw_geo_name(name, {f[0] for f in L["features"]}) or name   # the map's own name ('S. Sudan')
        for fname, _, rings in L["features"]:
            if fname != want or not rings:
                continue
            big = max(rings, key=lambda r: (max(r[0::2]) - min(r[0::2])) * (max(r[1::2]) - min(r[1::2])))
            xs, ys = big[0::2], big[1::2]
            pt = (round((min(ys) + max(ys)) / 2 / sc, 2), round((min(xs) + max(xs)) / 2 / sc, 2))
    except Exception:
        pt = None
    _EP_PT[name] = pt
    return pt


EP_SHORT = {"EU (Commission and Council)": "EU institutions"}
EP_ABBR = {"EU institutions": "EU inst.", "United States": "U.S.", "United Kingdom": "UK", "Netherlands": "Neth."}


def ep_arms_pair(D):
    """The ledger's two sides: the theater's parties (conflict-facts.json 'parties', a non-state armed group by SIPRI's own
    name for it), else its arms_pair, else its first two actors; never the two best supplied, and never a state that is
    not a party (Lebanon's army in Israel's war with Hezbollah). A side with no deliveries recorded stays, its list empty
    (ep_arms_items). EncSkip when neither side has any."""
    from piquet.prosearms import ledger_sides  # imported when called: defined later
    tdef = getattr(D, "tdef", None) or {}
    pair = ledger_sides(tdef, D.arms)[0] if tdef.get("parties") else []
    pair = pair or [c for c in D.arms_pair if c] or [c for c, _ in D.actors[:2]]
    pair = pair[:2] if len(pair) >= 2 else sorted(D.arms, key=lambda c: -sum(v for _, v, _ in D.arms[c]["items"]))[:2]
    if len(pair) < 2 or not any(D.arms.get(c, {}).get("items") for c in pair):
        raise EncSkip("Arms deliveries for neither side.")
    return pair


EP_ARMS_PARTS = re.compile(r"\b(?:engines?|turbofans?|turbojets?|transmissions?|components?|parts?)\b", re.I)
EP_ARMS_TAG_WORD = {"war": "all since the war began", "span": "delivered before and since the war began", "years": "delivered",
                    "before": "before the war", "other": "arms the other side", "parts": "parts", "minor": "minor"}


def ep_arms_tag(D, side, other, supplier, value):
    """What a supplier's deliveries to a side say, as (code, words): "war" (delivered since the war began, or no start
    is kept), "before" (every delivery before the war began), "other" (it sent the other side ten times as much: a
    remnant or a contract, not support), "parts" (engines and components only), "minor" (under 1% of the side's
    total). The years and the items follow the words: "before the war, 2020 to 2021: vehicle engine"."""
    m = (D.arms.get(side) or {}).get("meta", {}).get(supplier) or {}
    ys, what = m.get("years") or [], m.get("what") or []
    tot = sum(v for _, v, _ in (D.arms.get(side) or {}).get("items") or []) or 1
    to_other = next((v for n, v, _ in (D.arms.get(other) or {}).get("items") or [] if n == supplier), 0)
    if D.war_start and ys and max(ys) < D.war_start:
        code = "before"
    elif to_other >= 10 * value:
        code = "other"
    elif what and all(EP_ARMS_PARTS.search(w) for w in what):
        code = "parts"
    elif value < 0.01 * tot:
        code = "minor"
    elif D.war_start and ys and min(ys) >= D.war_start:
        code = "war"
    else:
        # Deliveries that began before the war, or a war with no start kept: the years only, never "in the war"
        # (2021-2025 deliveries were labelled as the war's).
        code = "span" if D.war_start and ys else "years"
    span = (f"{ys[0]}" if len(ys) == 1 else f"{ys[0]} to {ys[-1]}") if ys else ""
    words = EP_ARMS_TAG_WORD[code] + (f" ({other})" if code == "other" else f" in {D.war_start}" if code in ("war", "span") else "")
    detail = ", ".join(x for x in (span, "; ".join(what[:2])) if x)
    return code, words + (f", {detail}" if detail else "")


def ep_arms_items(D, side, other):
    """A side's suppliers as (name, TIV, url, code, words), the main ones first. A supplier that arms the other side
    far more is left out of this side's list and bars (the United States under "Arming Russia");
    the sources table still lists it with its tag."""
    out = [(n, v, u) + ep_arms_tag(D, side, other, n, v) for n, v, u in (D.arms.get(side) or {}).get("items") or []]
    return sorted((r for r in out if r[3] != "other"), key=lambda r: (r[3] not in EP_ARMS_MAIN, -r[1]))


EP_ARMS_MAIN = ("war", "span", "years")   # the suppliers a side's lead, pins and bars name


def ep_sources_arms(D):
    from piquet.prosearms import relevance, KIND_WORD  # imported when called: defined later
    try:
        pair = ep_arms_pair(D)
    except EncSkip:
        pair = list(D.arms_pair or [])
    pr = {c: o for c, o in zip(pair, list(reversed(pair)))}
    tdef = getattr(D, "tdef", None) or {}

    def who(c, a):
        # The recipient as SIPRI records it, its kind, and whether it is a party, so no row reads as arms to a side it is not.
        rel = relevance(c, tdef) if tdef.get("parties") else ""
        rec = a.get("recipient") or c
        return f"{c}" + (f" (SIPRI: {rec})" if rec != c else "") + f", {KIND_WORD.get(a.get('kind') or 'state', 'state')}" + (f", {rel}" if rel else "")
    rows = [(f"Arms to {who(c, a)} from {n}, {a['from']} to {a['to']}", f"{ep_tiv(v)} TIV m; {ep_arms_tag(D, c, pr.get(c, ''), n, v)[1]}", "SIPRI Arms Transfers Database", u)
            for c, a in D.arms.items() for n, v, u in a["items"]]
    if D.donors:
        c, items, tot = D.donors
        rows += [(f"Aid to {c} from {EP_SHORT.get(n, n)}", f"${g:g} bn allocated of ${cm:g} bn committed", "Kiel Institute, Ukraine Support Tracker", u) for n, cm, g, u in items]
        if tot:
            u0 = items[0][3] if items else ""
            rows.append((f"Aid to {c}, all donors", f"${tot[1]:g} bn allocated of ${tot[0]:g} bn committed", "Kiel Institute, Ukraine Support Tracker", u0))
            if tot[0]:
                rows.append((f"Share of the aid committed to {c} that is allocated", f"{tot[1] / tot[0]:.0%}", "Piquet's division of Kiel's totals", u0))
            if getattr(D, "donors_n", None):
                rows.append((f"Donors to {c} the Kiel Institute's tracker counts", f"{D.donors_n}", "Kiel Institute, Ukraine Support Tracker", u0))
    return rows


def ep_label_box(x, y, w, country, name, value, col, num=None):
    """A supplier's label: its number (the pin on the map), round flag, name and value in a white box."""
    h = 46
    o = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" fill="#FFFFFF" stroke="{EP_RULE}" stroke-width="1.2"/>'
    fx = x + 22
    if num is not None:
        o += f'<circle cx="{x + 16:.1f}" cy="{y + h / 2:.1f}" r="11" fill="{col}"/>' + ep_tx(x + 16, y + h / 2 + 5, str(num), 13, 800, "#FFFFFF", "middle", EP_GN)
        fx = x + 46
    g, _ = ep_fit(fx + 20, y + 5, x + w - fx - 26, 18, name, 13.5, 700, EP_INK, maxlines=1)
    return o + ep_rflag(country, fx, y + h / 2, 12) + g + ep_tx(fx + 20, y + 38, value, 17, 800, col, font=EP_GN)


def ep_pin(px, py, num, col):
    return (f'<circle cx="{px:.1f}" cy="{py:.1f}" r="9.5" fill="{col}" stroke="#FFFFFF" stroke-width="2"/>'
            + ep_tx(px, py + 4, str(num), 11.5, 800, "#FFFFFF", "middle", EP_GN, extra='data-role="label"', check=False))


def ep_ctext(cx, y, lines, size, lh, fill=EP_INK, weight=400, font=EP_GN):
    return "".join(ep_tx(cx, y + i * lh, l_, size, weight, fill, "middle", font) for i, l_ in enumerate(lines))


def lay_arms_pins(D, no):
    """Map with numbered pins: each supplier pinned on a world map with a numbered box beside it, the two ranked
    lists under it, and who pays, given against committed."""
    a, b = ep_arms_pair(D)
    box_ = (-75.0, -22.0, 142.0, 80.0)
    on = lambda n: (lambda p: p is not None and box_[0] < p[1] < box_[2] and box_[1] < p[0] < box_[3])(ep_country_point(n))
    ca, cb = D.color(a), D.color(b)
    la, lb = ep_arms_items(D, a, b), ep_arms_items(D, b, a)
    # The map pins and the lead are the suppliers arming a side in the war; the rest stay in the lists with their tag.
    ia, ib = [(n, v, u) for n, v, u, k, _ in la if k in EP_ARMS_MAIN], [(n, v, u) for n, v, u, k, _ in lb if k in EP_ARMS_MAIN]
    a_on = [(n, v) for n, v, _ in ia if on(n)][:5]
    a_off = [(n, v) for n, v, _ in ia if not on(n)][:max(0, 6 - len(a_on))]
    b_off = [(n, v) for n, v, _ in ib if not on(n)][:2]
    b_on = [(n, v) for n, v, _ in ib if on(n)][:4 - len(b_off)]
    span = next((D.arms[c] for c in (a, b) if c in D.arms), {})
    yrs = f"{span.get('from')} TO {span.get('to')}"
    # An edition kept before said "pledged ... has arrived"; Kiel's measure is allocated, not arrived.
    aid = re.sub(r"aid pledged to (.+?) has arrived", r"aid committed to \1 has been allocated", (D.text.get("aid_lead") or "").split(". ")[0].rstrip("."))
    lead = " ".join(x for x in (ep_arms_lead(a, ia, b, ib, span, la, lb), aid + "." if aid else "") if x)

    def body(y):
        o = [ep_tx(36, y + 16, f"MAJOR ARMS DELIVERED, {yrs}", 17, 800, EP_INK, font=EP_GN),
             ep_tx(36, y + 38, "SIPRI trend-indicator values, millions: a measure of how much, not what it cost", 14, 400, EP_INK, font=EP_GN, style="italic"),
             f'<rect x="{EP_W - 250}" y="{y + 4}" width="16" height="16" fill="{ca}"/>' + ep_tx(EP_W - 228, y + 18, f"Arming {a}", 15, 800, EP_INK, font=EP_GN),
             f'<rect x="{EP_W - 250}" y="{y + 26}" width="16" height="16" fill="{cb}"/>' + ep_tx(EP_W - 228, y + 40, f"Arming {b}", 15, 800, EP_INK, font=EP_GN)]
        # The map gives up height so the lists and the ledger under it end above the foot's rule.
        under = 24 + 18 + 28 + 4 * 40 + 8 + (50 + 92 + 46 if D.donors else 0)
        mx, my, mw = 36, y + 56, EP_W - 72
        mh = max(340, min(470, EP_H - 60 - 10 - under - my))
        shade = [(a, ep_tint(ca, .6)), (b, ep_tint(cb, .6))] + [(n, ep_tint(ca, .3)) for n, _ in a_on] + [(n, ep_tint(cb, .3)) for n, _ in b_on]
        m, proj, _ = ep_map(box_, mx, my, mw, mh, shade=shade, towns=False)
        o.append(m)
        kh = ep_map_h(mh)                   # the boxes at the map's foot sit above its key
        bw = 196
        k = 0
        placed = []

        def pin_at(n, num, col):
            # A country that supplies both sides gets its second pin set beside the first.
            px, py = proj(*ep_country_point(n))
            while any(abs(px - qx) < 18 and abs(py - qy) < 18 for qx, qy in placed):
                px += 19
            placed.append((px, py))
            return ep_pin(px, py, num, col)
        for n, v in a_off:
            o.append(ep_label_box(mx + 10, my + 12 + k * 54, bw, n, n, ep_tiv(v), ca, "◀"))
            k += 1
        for i, (n, v) in enumerate(a_on):
            o.append(ep_label_box(mx + 10, my + 12 + k * 54, bw, n, n, ep_tiv(v), ca, i + 1))
            o.append(pin_at(n, i + 1, ca))
            k += 1
        rb = [(n, v, "◀") for n, v in b_off] + [(n, v, len(a_on) + i + 1) for i, (n, v) in enumerate(b_on)]
        for i, (n, v, num) in enumerate(rb):
            o.append(ep_label_box(mx + mw - bw - 10, my + kh - 66 - (len(rb) - 1 - i) * 54, bw, n, n, ep_tiv(v), cb, num))
            if num != "◀":
                o.append(pin_at(n, num, cb))
        y2 = my + mh + 24
        o.append(f'<rect x="36" y="{y2}" width="{EP_W - 72}" height="2" fill="{EP_RULE}"/>')
        y2 += 18
        cw = (EP_W - 72 - 40) / 2
        top_ = max([v for _, v, *_ in la + lb] or [1])
        for k2, (head, rows, col) in enumerate(((f"TO {a.upper()}", la[:4], ca), (f"TO {b.upper()}", lb[:4], cb))):
            x = 36 + k2 * (cw + 40)
            o.append(ep_tx(x, y2 + 14, head, 15, 800, col, font=EP_GN))
            if not rows:
                g, _ = ep_fit(x, y2 + 26, cw, 40, f"No major arms deliveries recorded by SIPRI, {span.get('from')} to {span.get('to')}.", 13.5, 400, EP_MUTED, maxlines=2)
                o.append(g)
            for i, (n, v, _, k, words) in enumerate(rows):
                yy = y2 + 28 + i * 40
                g, _ = ep_fit(x + 30, yy, 124, 16, n, 14, 600, EP_INK, maxlines=1)
                o.append(ep_rflag(n, x + 12, yy + 9, 11) + g)
                # The country and the line under it kept apart ("United States" touched "2021 to 2025").
                g, _ = ep_fit(x + 30, yy + 22, cw - 30, 13, words, 10.5, 400, EP_MUTED if k not in EP_ARMS_MAIN else EP_INK, maxlines=1)
                o.append(g)
                bwid = max(3, (cw - 230) * v / top_)
                o.append(f'<rect x="{x + 160}" y="{yy + 1}" width="{bwid:.1f}" height="14" fill="{col}" opacity="{1 if k in EP_ARMS_MAIN else .35}"/>'
                         + ep_tx(x + 168 + bwid, yy + 13, ep_tiv(v), 13, 800, EP_INK, font=EP_GN))
        y3 = y2 + 28 + 4 * 40 + 8
        if D.donors:
            c, items, tot = D.donors
            o.append(f'<rect x="36" y="{y3}" width="{EP_W - 72}" height="2" fill="{EP_RULE}"/>')
            head = f"FINANCIAL LEDGER: AID TO {c.upper()}"
            o.append(ep_tx(36, y3 + 30, head, 17, 800, EP_INK, font=EP_GN))
            # The note takes the room right of the heading, on two lines when it needs them, never over it.
            nx = 36 + len(head) * 17 * .6 + 24
            g, _ = ep_fit(nx, y3 + 12, EP_W - 36 - nx, 34, f"largest {min(6, len(items))} donors, allocated of committed, US$ bn (Kiel); all donors ${tot[1]:g} of ${tot[0]:g}",
                          13, 400, EP_INK, "end", maxlines=2, valign="middle")
            o.append(g.replace("<text ", '<text font-style="italic" ', ))
            aid = [(n, EP_ABBR.get(EP_SHORT.get(n, n), EP_SHORT.get(n, n)), g, cm) for n, cm, g, _ in items[:6]]
            amax = max(cm for *_, cm in aid) or 1
            cw2 = (EP_W - 72) / max(1, len(aid))
            rmax = 46
            base = y3 + 50 + 2 * rmax
            for i, (n, short, g, cm) in enumerate(aid):
                cx = 36 + cw2 * (i + .5)
                r0 = 16 + (rmax - 16) * math.sqrt(cm / amax)
                r1 = 16 + (rmax - 16) * math.sqrt(g / amax)
                o.append(f'<circle cx="{cx:.1f}" cy="{base - r0:.1f}" r="{r0:.1f}" fill="{ca}" opacity=".25"/><circle cx="{cx:.1f}" cy="{base - r1:.1f}" r="{r1:.1f}" fill="{ca}"/>')
                o.append(ep_rflag(n, cx, base - r1, min(12, r1 - 4)))
                o.append(ep_ctext(cx, base + 22, [short], 14, 16, EP_INK, 800) + ep_ctext(cx, base + 40, [f"${g:g} of ${cm:g}"], 13, 16))
        return "".join(o)
    src = ("SIPRI Arms Transfers Database (TIV: volume of major arms, not their price; tags: during the war, before the war, arms the other side, "
           "parts, minor)" + ("; Kiel Institute, Ukraine Support Tracker (committed: promised; allocated: set for delivery)" if D.donors else "") + "; Natural Earth")
    from piquet.prosearms import ledger_title  # imported when called: defined later
    return ep_frame_wide(D, ledger_title(a, b, bool(D.donors)), lead, body, src), ep_sources_arms(D)


def ep_arms_lead(a, ia, b, ib, span, la=None, lb=None):
    """The ledger's lead: where each side's major arms came from in the years SIPRI covers, a side with none said so.
    Never "in the war": the years may begin before it (F13). A side whose suppliers are all tagged off the main list
    (before the war, parts, minor) is said with them and their tag, never "no major arms" (2026-11-22 QA Q25-Q27:
    Russia's deliveries to Iran, 2023-24, were left out and the lead said SIPRI records none, 2021 to 2025)."""
    yrs = f"{span.get('from')} to {span.get('to')}"
    def one(c, rows, every):
        if not rows:
            rest = [r for r in every or [] if len(r) >= 5]
            if not rest:
                return f"SIPRI records no major arms delivered to {c}, {yrs}"
            tags = {r[3] for r in rest[:3]}
            names = [the_name(r[0]) + ("" if len(tags) == 1 else f" ({EP_ARMS_TAG_WORD[r[3]]})") for r in rest[:3]]
            who = ', '.join(names[:-1]) + ' and ' + names[-1] if len(names) > 1 else names[0]
            return f"major arms delivered to {c}, {yrs}, came from {who}" + (f", {EP_ARMS_TAG_WORD[rest[0][3]]}" if len(tags) == 1 else "")
        names = [the_name(n) for n, _, _ in rows[:3]]
        return f"major arms delivered to {c}, {yrs}, came mostly from {', '.join(names[:-1]) + ' and ' + names[-1] if len(names) > 1 else names[0]}"
    s = f"{one(a, ia, la)}; {one(b, ib, lb)}."
    return s[0].upper() + s[1:]


def ep_frame_wide(D, title, deck, body, sources):
    """The trends frame: running head, centred navy headline over a double rule, the deck, the body, the foot."""
    o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(D),
         f'<rect x="36" y="54" width="{EP_W - 96}" height="1.5" fill="{EP_NAVY}"/>']
    # Two lines when it needs them, in the room above the deck (a long recipients' title was drawn there anyway).
    g, th = ep_fit(36, 62, EP_W - 96, 66, title, 40, 800, EP_NAVY, "middle", maxlines=2)
    o.append(g)
    # The deck starts under the title as drawn (a two-line title pushed it down) and is set smaller rather than cut;
    # headroom: a deck line never reaches the margins.
    top = max(114, 62 + (66 + th) / 2 + 2)
    g, dh = ep_fit(66, top, EP_W - 132 - 24, 76, deck, 18, 400, EP_INK, "middle", maxlines=3, lh=1.3, font=EP_SERIF)
    o.append(g)
    o += [body(top + max(dh, 24) + 8), ep_book_foot(sources, EP_H - 60, EP_W - 280), "</svg>"]
    return "".join(o)


def lay_actors_bars(D, no):
    """Actors and bars: each party with its leader, who arms each side as flagged bars, who pays, and the UN line."""
    if not D.arms:
        raise EncSkip("No arms deliveries for this theater's actors.")
    from piquet.prosearms import side_word  # imported when called: defined later
    pair = ep_arms_pair(D)
    # The panels are the ledger's sides: the parties, never a state standing in for an armed group on its soil.
    hl = dict(D.actors)
    actors = [(c, hl.get(c)) for c in pair]
    tdef = getattr(D, "tdef", None) or {}

    def body(y):
        o = []
        cw = (EP_W - 72 - 30) / 2
        for k, (c, lead) in enumerate(actors):
            x = 36 + k * (cw + 30)
            col = D.color(c)
            o.append(f'<rect x="{x}" y="{y}" width="{cw}" height="92" fill="{EP_PANEL}"/><rect x="{x}" y="{y}" width="6" height="92" fill="{col}"/>')
            kind = side_word(c, tdef)
            fx = x + 98 if kind == "state" else x + 22   # a flag only for a state: an armed group is not its country
            if kind == "state":
                o.append(ep_flag(c, x + 22, y + 20, 60, 40))
            g, _ = ep_fit(fx, y + 12, x + cw - fx - 12, 36, c, 30, 800, EP_INK, maxlines=1, font=EP_HF)
            o.append(g)
            sub = f"{lead['leader']}, {lead['role']}" if lead else ("" if kind == "state" else kind)
            if lead and kind != "state":
                sub = f"{kind}; {sub}"
            if sub:
                g, _ = ep_fit(fx, y + 52, x + cw - fx - 12, 20, sub, 15, 500, EP_MUTED, maxlines=1, font=EP_BF)
                o.append(g)
        y += 120
        yrs = next(iter(D.arms.values()))
        o.append(ep_tx(36, y + 10, "ARMS TRANSFER LEDGER", 18, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'))
        g, _ = ep_fit(36, y + 18, EP_W - 72, 20, f"Major arms delivered, {yrs['from']} to {yrs['to']}, SIPRI trend-indicator values (millions): volume, not price. Each with its years, items and what it says.", 14, 400, EP_MUTED, maxlines=1, font=EP_BF)
        o.append(g)
        y += 52
        lists = [ep_arms_items(D, c, pair[1 - k]) for k, c in enumerate(pair)]
        top = max([v for l_ in lists for _, v, *_ in l_] or [1])
        for k, c in enumerate(pair):
            x = 36 + k * (cw + 30)
            col = D.color(c)
            o.append(ep_tx(x, y + 8, f"To {c}", 15, 700, col))
            if not lists[k]:
                g, _ = ep_fit(x, y + 20, cw, 40, f"No major arms deliveries recorded by SIPRI, {yrs['from']} to {yrs['to']}.", 13.5, 400, EP_MUTED, maxlines=2, font=EP_BF)
                o.append(g)
            for i, (n, v, _, kd, words) in enumerate(lists[k][:6]):
                yy = y + 22 + i * 44
                o.append(ep_flag(n, x, yy + 3, 30, 20))
                g, _ = ep_fit(x + 40, yy, 104, 16, n, 14, 600, EP_INK, maxlines=1, font=EP_BF)
                o.append(g)
                g, _ = ep_fit(x + 40, yy + 23, cw - 44, 14, words, 11, 400, EP_MUTED if kd not in EP_ARMS_MAIN else EP_INK, maxlines=1, font=EP_BF)
                o.append(g)
                bw = max(3, (cw - 210) * v / top)
                o.append(f'<rect x="{x + 150}" y="{yy + 2}" width="{bw:.1f}" height="14" fill="{col}" opacity="{1 if kd in EP_ARMS_MAIN else .35}"/>' + ep_tx(x + 156 + bw, yy + 14, ep_tiv(v), 13, 800, EP_INK))
        y += 22 + 6 * 44 + 6
        if D.donors:
            c, items, tot = D.donors
            o.append(ep_tx(36, y + 10, f"FINANCIAL LEDGER: AID TO {c.upper()}", 18, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'))
            g, _ = ep_fit(36, y + 18, EP_W - 72, 20, f"Committed (pale) and of it allocated (solid), US$ bn. All donors: ${tot[0]:g} bn committed, ${tot[1]:g} bn allocated.", 14, 400, EP_MUTED, maxlines=1, font=EP_BF)
            o.append(g)
            y += 50
            amax = max(cm for _, cm, _, _ in items[:6]) or 1
            for i, (n, cm, g_, _) in enumerate(items[:6]):
                yy = y + i * 46
                o.append(ep_flag(n, 36, yy + 4, 30, 20))
                g, _ = ep_fit(76, yy + 6, 146, 18, EP_SHORT.get(n, n), 14, 600, EP_INK, maxlines=1, font=EP_BF)
                o.append(g)
                sc = (EP_W - 72 - 400) / amax
                o.append(f'<rect x="230" y="{yy + 4}" width="{cm * sc:.1f}" height="22" fill="{D.color(c)}" opacity=".25"/><rect x="230" y="{yy + 4}" width="{g_ * sc:.1f}" height="22" fill="{D.color(c)}"/>')
                o.append(ep_tx(238 + cm * sc, yy + 21, f"${g_:.1f} bn of ${cm:.1f} bn", 14, 800, EP_INK))
            y += len(items[:6]) * 46 + 16
        if D.text.get("un_line") and y + 58 < EP_H - 80:
            o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="58" fill="{EP_PANEL}"/>')
            g, _ = ep_fit(52, y + 8, EP_W - 104, 42, D.text["un_line"], 15, 400, EP_INK, maxlines=2, valign="middle", font=EP_BF)
            o.append(g)
        return "".join(o)
    names = " and ".join(c for c, _ in actors)
    src = "SIPRI Arms Transfers Database" + ("; Kiel Institute, Ukraine Support Tracker" if D.donors else "") + "; UN Dag Hammarskjöld Library, Security Council meetings."
    rows = ep_sources_arms(D) + [(f"{l['leader']}, {l['role']} of {c}", "", l["source"]["publisher"], l["source"]["url"]) for c, l in actors if l]
    sub = "Who fights and the arms transferred to each side" + (", and the aid committed and allocated," if D.donors else "") + " as their trackers publish them."
    return ep_frame_agency(D, f"{names}: the actors", sub, body, src, no), rows


# ================================================================ set 3: the road to war
def ep_hist(D):
    H = D.hist
    if len(H.get("entries") or []) < 4:
        raise EncSkip("Fewer than four history entries kept for this theater.")
    return H


def ep_sources_hist(D):
    rows = []
    for e in D.hist.get("entries") or []:
        srcs = e.get("sources") or []
        if e.get("facts"):
            # one claim a fact, each with the source that states it, so each can be checked on its own
            rows += [(f"{e['label']}: {e['title']}", f["text"], srcs[f["src"]]["publisher"], srcs[f["src"]]["url"])
                     for f in e["facts"] if isinstance(f.get("src"), int) and f["src"] < len(srcs)]
        else:
            rows += [(f"{e['label']}: {e['title']}", e["text"], s_["publisher"], s_["url"]) for s_ in srcs]
    # The headline is the report's own words, checked against it; how many reports told it is Piquet's count.
    for m in D.main:
        rows += [(f"{m['day']}: most reported event", f"“{m['headline']}”", "the report it is headlined from", m.get("url", "")),
                 (f"{m['day']}: reports of the most reported event", f"{m['reports']} reports", "Piquet's count of the reports it read", m.get("url", ""))]
    return rows


EP_ERA_COLS = ("#8C98A8", EP_ACC, "#E07A2E", EP_ALERT)


# The road to war: Piquet's own page, no longer an atlas's. The opening of the war on a map (each axis an
# arrow, its strikes, airborne landings, places taken and battles as symbols, the map's time frame written across its
# top), then the history as a timeline read left to right under it. The opening is kept by hand in history.json
# ("opening": frame, moves, marks, sources), each mark and move from a published account.
EP_OPEN_KINDS = {"strike": "Missile or air strike", "airborne": "Airborne or air assault", "taken": "Taken by the attacker", "battle": "Battle", "amphibious": "Landing from the sea"}


def ep_open_glyph(kind, cx, cy, col):
    """A mark's symbol on the opening map: a star for a strike, a parachute for an airborne assault, a filled square for
    a place taken, crossed blades for a battle, an anchor-like hook for a landing."""
    if kind == "strike":
        return ep_star(cx, cy, 9)
    if kind == "airborne":
        return (f'<path d="M{cx - 10:.1f},{cy - 2:.1f}a10,9 0 0 1 20,0z" fill="{col}" stroke="#FFFFFF" stroke-width="1.5"/>'
                f'<path d="M{cx - 9:.1f},{cy - 2:.1f}L{cx:.1f},{cy + 9:.1f}L{cx + 9:.1f},{cy - 2:.1f}M{cx:.1f},{cy - 2:.1f}V{cy + 9:.1f}" stroke="{col}" stroke-width="1.6" fill="none"/>'
                f'<circle cx="{cx:.1f}" cy="{cy + 10:.1f}" r="2.6" fill="{col}"/>')
    if kind == "taken":
        return f'<rect x="{cx - 7:.1f}" y="{cy - 7:.1f}" width="14" height="14" fill="{col}" stroke="#FFFFFF" stroke-width="2"/>'
    if kind == "battle":
        return (f'<path d="M{cx - 8:.1f},{cy - 8:.1f}L{cx + 8:.1f},{cy + 8:.1f}M{cx + 8:.1f},{cy - 8:.1f}L{cx - 8:.1f},{cy + 8:.1f}" stroke="#FFFFFF" stroke-width="6" stroke-linecap="round"/>'
                f'<path d="M{cx - 8:.1f},{cy - 8:.1f}L{cx + 8:.1f},{cy + 8:.1f}M{cx + 8:.1f},{cy - 8:.1f}L{cx - 8:.1f},{cy + 8:.1f}" stroke="{col}" stroke-width="3" stroke-linecap="round"/>')
    return (f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="8" fill="#FFFFFF" stroke="{col}" stroke-width="2.5"/>'
            f'<path d="M{cx:.1f},{cy - 5:.1f}V{cy + 5:.1f}M{cx - 4:.1f},{cy + 2:.1f}q4,5 8,0" stroke="{col}" stroke-width="2" fill="none"/>')


def ep_opening(D):
    # The opening is read as history.json keeps it now (hand-kept, so a fix shows on the next draw), else the edition's copy.
    O = enc_history(D.tid).get("opening") or (D.hist or {}).get("opening") or {}
    if not O.get("moves") and not O.get("marks"):
        raise EncSkip("No opening of the war kept for this theater (history.json, opening).")
    return O


def lay_road_opening(D, no):
    """The opening map and the timeline: the war's first days on a map (arrows for each axis, symbols for strikes,
    landings, places taken and battles, the time frame across the top), and the history left to right under it."""
    H, O = ep_hist(D), ep_opening(D)
    entries = sorted(H["entries"], key=lambda e: e["date"])
    if len(entries) > 12:   # twelve at most, the first and the last kept, the rest evenly
        entries = [entries[round(i * (len(entries) - 1) / 11)] for i in range(12)]
    eras = H.get("eras") or []
    moves, marks = O.get("moves") or [], O.get("marks") or []
    pts = [tuple(p) for m in moves for p in [m["from"], *(m.get("via") or []), m["to"]]] + [tuple(k["at"]) for k in marks]
    mx, my, mw, mh = 36, 132, EP_W - 72, 520
    box = ep_fit_box(pts, mw, mh, (1.6, 1.0))
    att = O.get("attacker") or (D.actors[0][0] if D.actors else "")
    dfn = O.get("defender") or (D.actors[1][0] if len(D.actors) > 1 else "")
    shade = [(c, col) for c, col in ((dfn, "#F2E3B6"), (att, "#EBC9C0")) if c]
    red = "#C0261C"
    first = entries[0]["label"] if entries else ""

    def body(y):
        o = []
        mp, proj, _b = ep_map(box, mx, my, mw, mh, shade=shade, front=False, towns=True)
        o.append(mp)
        foot = my + ep_map_h(mh) - 4        # names stay above the map's key
        # Heads sized for the thick axis lines (a marker scales with its line's width).
        o.append(f'<defs><marker id="{_Ck.pre}opn" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="3.2" markerHeight="3.2" orient="auto"><path d="M0,0 L10,5 L0,10z" fill="{red}"/></marker></defs>')
        # Each axis: a thick arrow along its points, its name at the middle, the attacker's frame at its start.
        for m in moves:
            ps = [proj(*p) for p in [m["from"], *(m.get("via") or []), m["to"]]]
            d_ = "M" + " L".join(f"{x:.1f},{y_:.1f}" for x, y_ in ps)
            o.append(f'<path d="{d_}" fill="none" stroke="#FFFFFF" stroke-width="9" stroke-linecap="round" stroke-linejoin="round" opacity=".85"/>')
            o.append(f'<path d="{d_}" fill="none" stroke="{red}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" marker-end="url(#{_Ck.pre}opn)"/>')
            fx, fy = ps[0]
            o.append(forces_paths(fx, fy, .36, TROOP_FILL["H"]))
        # The marks, then each axis's and mark's name, kept off each other.
        for k in marks:
            x, y_ = proj(*k["at"])
            o.append(ep_open_glyph(k["kind"], x, y_, red if k["kind"] != "strike" else EP_INK))
        # Every marker's own square is taken before any label is placed, so no label covers another place's mark.
        taken = [(px - 7.5, py - 7.5, px + 7.5, py + 7.5) for px, py in
                 [proj(*k["at"]) for k in marks] + [proj(*p) for m in moves for p in [m["from"], *(m.get("via") or []), m["to"]]]]
        lab = lambda x, y_, t, size=11.5, w=800: f'<text x="{x:.1f}" y="{y_:.1f}" font-size="{size}" font-weight="{w}" fill="{EP_INK}" font-family="{EP_GN}" {EP_HALO}>{ep_e(t)}</text>'
        for m in moves:
            ps = [proj(*p) for p in [m["from"], *(m.get("via") or []), m["to"]]]
            t = f'{m["label"]}{", " + m["date"] if m.get("date") else ""}'
            tw = len(t) * 11.5 * .62                                          # the width the checks measure (prosemr _em)
            # Along the arrow (its middle first, then between its points), each side of it, clear of every mark.
            spots = [ps[len(ps) // 2]] + [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(ps, ps[1:])]
            for (x, y_), (dx, dy) in ((s_, d_) for s_ in spots for d_ in ((8, 0), (8, -14), (-8 - tw, 0), (8, 14), (-8 - tw, -14), (-8 - tw, 14))):
                bb = (x + dx, y_ + dy - 12, x + dx + tw, y_ + dy + 3)
                if not ep_hit(bb, taken) and mx < bb[0] and bb[2] < mx + mw - 4 and my + 40 < bb[1] and bb[3] < foot:
                    taken.append(bb)
                    o.append(lab(x + dx, y_ + dy, t))
                    break
        for k in marks:
            x, y_ = proj(*k["at"])
            t = k.get("label") or ""
            tw = len(t) * 10.5 * .62
            for dx, dy in ((12, 4), (12, -10), (-12 - tw, 4), (12, 16), (-12 - tw, -10), (-12 - tw, 16), (12, 28), (12, -22), (-12 - tw, 28), (-12 - tw, -22)):
                bb = (x + dx, y_ + dy - 11, x + dx + tw, y_ + dy + 3)
                if not ep_hit(bb, taken) and mx < bb[0] and bb[2] < mx + mw - 4 and my + 40 < bb[1] and bb[3] < foot:
                    taken.append(bb)
                    o.append(lab(x + dx, y_ + dy, t, 10.5, 700))
                    break
        # The time frame across the top of the map.
        o.append(f'<rect x="{mx}" y="{my}" width="{mw}" height="34" fill="#FFFFFF" opacity=".92"/>')
        g, _ = ep_fit(mx + 12, my + 6, mw - 24, 24, O.get("frame") or "", 15, 800, EP_INK, maxlines=1)
        o.append(g)
        # The key under the map: what each symbol stands for.
        ky = my + mh + 22
        kx = mx
        key = [("arrow", f"{att} advance" if att else "Advance"), ("frame", f"{att} forces at the start of an axis" if att else "Attacking forces")]
        key += [(k_, EP_OPEN_KINDS[k_]) for k_ in EP_OPEN_KINDS if any(m_["kind"] == k_ for m_ in marks)]
        for kind, text in key:
            if kind == "arrow":
                o.append(f'<path d="M{kx},{ky - 4} H{kx + 26}" stroke="{red}" stroke-width="5" marker-end="url(#{_Ck.pre}opn)"/>')
            elif kind == "frame":
                o.append(forces_paths(kx + 12, ky - 4, .32, TROOP_FILL["H"]))
            else:
                o.append(ep_open_glyph(kind, kx + 12, ky - 4, red if kind != "strike" else EP_INK))
            o.append(ep_tx(kx + 32, ky, text, 12, 600, EP_INK, font=EP_GN))
            kx += 40 + len(text) * 6.4
            if kx > EP_W - 200:
                kx, ky = mx, ky + 22
        # The timeline: read left to right, entries taking turns above and below the line so each has room.
        n = len(entries)
        if not n:
            return "".join(o)
        ty0 = ky + 26
        axis = ty0 + (EP_H - 100 - ty0) / 2
        band = axis - ty0 - 14
        gap, m_ = 10, (n + 1) // 2
        bw = (mw - (m_ - 1) * gap - gap / 2) / (m_ + .5)
        o.append(f'<line x1="{mx}" y1="{axis:.1f}" x2="{mx + mw}" y2="{axis:.1f}" stroke="{EP_NAVY}" stroke-width="3"/>')
        era_of = lambda e: next((i for i, r in enumerate(eras) if r["from"][:10] <= e["date"] and (not r.get("to") or e["date"] < r["to"])), len(eras) - 1)
        for i, e in enumerate(entries):
            up = i % 2 == 0
            k = i // 2
            x0 = mx + k * (bw + gap) + (0 if up else (bw + gap) / 2)
            cx = x0 + bw / 2
            col = EP_ERA_COLS[min(era_of(e), len(EP_ERA_COLS) - 1)] if eras else EP_ACC
            o.append(f'<circle cx="{cx:.1f}" cy="{axis:.1f}" r="7" fill="#FFFFFF" stroke="{col}" stroke-width="3"/>')
            by = ty0 if up else axis + 14
            o.append(f'<line x1="{cx:.1f}" y1="{(by + band) if up else by:.1f}" x2="{cx:.1f}" y2="{axis - 7 if up else axis + 7:.1f}" stroke="{col}" stroke-width="1.5"/>')
            o.append(f'<rect x="{x0:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{band:.1f}" fill="{EP_CARD}"/><rect x="{x0:.1f}" y="{by:.1f}" width="{bw:.1f}" height="4" fill="{col}"/>')
            o.append(ep_tx(x0 + 8, by + 22, e["label"], 14, 800, col, font=EP_GN))
            g, th = ep_fit(x0 + 8, by + 28, bw - 16, 34, e["title"], 13, 800, EP_INK, maxlines=2)
            o.append(g)
            g, _ = ep_fit(x0 + 8, by + 32 + th, bw - 16, band - 40 - th, e["text"], 11.5, 400, EP_INK, maxlines=9, lh=1.22, font=EP_BF)
            o.append(g)
        return "".join(o)
    src = "history.json's entries, each with its own sources; the opening: " + "; ".join(sorted({x["publisher"] for x in O.get("sources") or []})) + "; positions approximate."
    return ep_frame_house(D, f"{D.name}: the road to war", body, src, no), ep_sources_hist(D) + [
        (f"Opening: {k.get('label') or EP_OPEN_KINDS.get(k['kind'], '')}", k.get("date") or "", "; ".join(x["publisher"] for x in O.get("sources") or []), (O.get("sources") or [{}])[0].get("url", "")) for k in marks]


# ================================================================ set 4: forces compared
EP_FORCE_UNIT = {"person": 100000, "tank": 200, "artillery": 200, "jet": 100, "submarine": 5, "ship": 5, "helicopter": 50}


def ep_force_rows(D):
    """[(label, icon, larger side's figure, other side's figure)] for the two actors with holdings, and the two names."""
    if len(D.forces) < 2:
        raise EncSkip("Force counts for fewer than two actors.")
    (ca, ra), (cb, rb) = sorted(D.forces.items(), key=lambda kv: -sum(r["value"] for r in kv[1] if r["key"] == "personnel:active"))[:2]
    rb_ = {r["key"]: r for r in rb}
    rows = []
    for r in ra:
        if r["key"] in rb_:
            lab = ("Active personnel" if r["key"].endswith("active") else "Reserve personnel") if r["key"].startswith("personnel") else r["label"]
            ys = sorted({str(x.get("as_of") or x.get("year") or "") for x in (r, rb_[r["key"]])} - {""})    # personnel: its as-of date
            rows.append((lab + (f" ({'/'.join(ys)})" if ys else ""), r["icon"], r["value"], rb_[r["key"]]["value"]))
    if len(rows) < 3:
        raise EncSkip("Fewer than three counts both actors share.")
    return ca, cb, rows


def ep_sources_forces(D):
    """Each holdings count with its measurement year, its source's publication date, and "N years old" when old;
    personnel with its as-of date and tier."""
    from piquet.balance import FORCES_TIER_WORDS  # imported when called: defined later
    return [(f"{c}: {r['label']}" + (" personnel" if r["key"].startswith("personnel") else ""),
             (f"{r['text']} (as of {r['as_of']}" + (f", {FORCES_TIER_WORDS.get(r['tier'], r['tier'])}" if r.get("tier") else "") if r.get("as_of")
              else f"{r['text']} ({r['year']}" + (f", {r['age']} years old" if r.get("old") else "")) + ")",
             r["how"].split(":")[0] + (f", published {r['published']}" if r.get("published") else ""), r["url"])
            for c, rows in D.forces.items() for r in rows]


def ep_forces_dated(D):
    """The measurement years of the counts on a forces page, as a sentence (see enc_forces_dated)."""
    return enc_forces_dated([r for rows in D.forces.values() for r in rows])


def ep_force_pubs(D):
    pubs = []
    for rows in D.forces.values():
        for r in rows:
            h = (r.get("how") or "").split(":")[0].split(" (")[0].strip()
            if h and h not in pubs:
                pubs.append(h)
    return "; ".join(pubs)


def lay_waffles(D, no):
    """Waffles: each count as a hundred squares split between the two forces."""
    ca, cb, rows = ep_force_rows(D)
    cola, colb = D.color(ca), D.color(cb)
    shares = [round(100 * a / (a + b)) for lab, _, a, b in rows if "personnel" not in lab.lower()]
    fl = re.sub(r"\s*Counts of [^.]*\.$", "", D.text.get("forces_lead", "")).strip()
    lead = (f"Of every hundred tanks, guns, aircraft or warships in the two forces, {ca} fields between {min(shares)} and {max(shares)}. " if shares else "") + \
        (fl.split(". ")[-1] if ". " in fl else "") + " " + ep_forces_dated(D)

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 76, lead.strip(), 18, 700, EP_INK, maxlines=3)
        o.append(g)
        y += 86
        cw, chh = (EP_W - 72) / 3, 296
        sq, gap = 18, 3
        for i, (lab, _, a, b) in enumerate(rows[:7]):
            x, yy = 36 + (i % 3) * cw, y + (i // 3) * chh
            nc = round(100 * a / (a + b))
            wx = x + (cw - (10 * sq + 9 * gap)) / 2
            o.append(f'<rect x="{x + 6:.1f}" y="{yy:.1f}" width="{cw - 12:.1f}" height="{chh - 14}" rx="8" fill="{EP_CARD}"/>')
            g, _ = ep_fit(x + 16, yy + 10, cw - 32, 20, lab, 14.5, 800, EP_INK, "middle", maxlines=1)
            o.append(g)
            for k in range(100):
                r_, c_ = divmod(k, 10)
                o.append(f'<rect x="{wx + c_ * (sq + gap):.1f}" y="{yy + 40 + r_ * (sq + gap):.1f}" width="{sq}" height="{sq}" rx="2" fill="{cola if k < nc else colb}"/>')
            o.append(ep_tx(x + cw / 2 - 10, yy + 270, f"{nc}", 22, 800, cola, "end", EP_GN) + ep_tx(x + cw / 2, yy + 270, ":", 22, 800, EP_MUTED, "middle", EP_GN)
                     + ep_tx(x + cw / 2 + 10, yy + 270, f"{100 - nc}", 22, 800, colb, font=EP_GN))
        n = len(rows[:7])
        kx, ky = 36 + (n % 3) * cw, y + (n // 3) * chh
        kw = (3 - n % 3) * cw if n % 3 else 3 * cw
        if ky + chh - 14 <= EP_H - 72:
            o.append(f'<rect x="{kx + 6:.1f}" y="{ky}" width="{kw - 12:.1f}" height="{chh - 14}" rx="8" fill="{EP_NAVY}"/>')
            o.append(ep_rflag(ca, kx + 50, ky + 60, 20) + ep_tx(kx + 80, ky + 67, ca, 20, 800, "#FFFFFF", font=EP_GN) + ep_rflag(cb, kx + 50, ky + 116, 20)
                     + ep_tx(kx + 80, ky + 123, cb, 20, 800, "#FFFFFF", font=EP_GN))
            # The note sits beside the flags when the key is wide, under them when it has one column; near-white so it
            # reads on the navy.
            note = "Each square is one in a hundred of the two sides' combined count. Counts as Piquet's holdings file keeps them, each with its source."
            if kw - 270 >= 160:
                g, _ = ep_fit(kx + 230, ky + 36, kw - 270, 200, note, 14, 400, "#F8F9FB", maxlines=7)
            else:
                g, _ = ep_fit(kx + 26, ky + 150, kw - 52, chh - 14 - 165, note, 14, 400, "#F8F9FB", maxlines=6)
            o.append(g)
        return "".join(o)
    # Each share the page prints, both sides', worked out from the two counts its row cites.
    shares_src = [(f"{who}'s share of the two forces' {lab}", f"{s_}", "Piquet's share worked out from the two counts below", "")
                  for lab, _, a, b in rows[:7] for who, s_ in ((ca, round(100 * a / (a + b))), (cb, 100 - round(100 * a / (a + b))))]
    return ep_frame_house(D, f"{D.name}: shares of the force", body, ep_force_pubs(D) + ".", no), ep_sources_forces(D) + shares_src


def lay_icon_rows(D, no):
    """Icon rows with map: the two flags and claims either side of a map, then each count as rows of icons (one icon = N)."""
    ca, cb, rows = ep_force_rows(D)
    cola, colb = D.color(ca), D.color(cb)
    box = theater_box("w", D.tid, [t for t in load_theaters() if t["id"] == D.tid]) if any(t["id"] == D.tid for t in load_theaters()) else None
    if D.tid == "taiwan-scs":
        box = (116.5, 21.5, 123.0, 27.5)
    rows = [(lab.upper(), ic, a, b, EP_FORCE_UNIT.get(ic, 100)) for lab, ic, a, b in rows[:7]]

    def body(y):
        o = []
        bw = 210
        o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="200" fill="#E8F1F8"/>')
        o.append(ep_flag(ca, 36, y, bw, 120) + ep_flag(cb, EP_W - 36 - bw, y, bw, 120))
        g, _ = ep_fit(44, y + 130, bw - 12, 64, ca.upper(), 22, 800, cola, maxlines=1)
        o.append(g)
        g, _ = ep_fit(EP_W - 36 - bw + 8, y + 130, bw - 12, 64, cb.upper(), 22, 800, colb, maxlines=1)
        o.append(g)
        mx, mw = 36 + bw + 8, EP_W - 72 - 2 * bw - 16
        if box:
            m, proj, b = ep_map(box, mx, y, mw, 200, shade=[(cb, "#FFFFFF"), (ca, "#EDE6DA")], towns=True)
            o.append(m)
            if len(D.median) >= 2 and D.tid == "taiwan-scs":
                a_, b_ = proj(*D.median[0]), proj(*D.median[1])
                o.append(f'<line x1="{a_[0]:.1f}" y1="{a_[1]:.1f}" x2="{b_[0]:.1f}" y2="{b_[1]:.1f}" stroke="{EP_INK}" stroke-width="2.2" stroke-dasharray="3 5"/>')
            o.append(ep_edge_ticks(b, proj, mx, y, mw, 200))
        y += 210
        rh = (EP_H - 96 - y) / len(rows)
        mid = EP_W / 2
        for i, (lab, ic, a, b, unit) in enumerate(rows):
            yy = y + i * rh
            o.append(f'<rect x="36" y="{yy}" width="{EP_W - 72}" height="24" fill="{EP_RULE}"/>' + ep_tx(46, yy + 18, lab, 15, 800, "#FFFFFF", font=EP_GN, extra='letter-spacing="2"'))
            o.append(ep_sil(ic, EP_W - 170, yy + 3, 18, "#FFFFFF") + ep_tx(EP_W - 46, yy + 18, f"= {unit:,}", 14, 800, "#FFFFFF", "end", EP_GN))
            o.append(f'<rect x="36" y="{yy + 24}" width="{mid - 36}" height="{rh - 28:.1f}" fill="#FBE4E6"/><rect x="{mid}" y="{yy + 24}" width="{mid - 36}" height="{rh - 28:.1f}" fill="#E1ECF8"/>')
            for side, v, colr in ((0, a, cola), (1, b, colb)):
                n_ = v / unit
                cnt = min(math.ceil(n_), 400)
                part = n_ - int(n_)
                room = mid - 36 - 140
                s = 22
                pr = max(1, int(room // (s + 1)))
                while math.ceil(cnt / pr) * (s + 2) > rh - 34 and s > 6:
                    s -= 1
                    pr = max(1, int(room // (s + 1)))
                for j in range(cnt):
                    r_, c_ = divmod(j, pr)
                    x = 44 + c_ * (s + 1) if side == 0 else EP_W - 44 - (c_ + 1) * (s + 1)
                    yy2 = yy + 30 + r_ * (s + 2)
                    frac = part if j == cnt - 1 and part > 0 else 1
                    if frac < 1:
                        _Ck.ids += 1
                        cid = f"{_Ck.pre}q{_Ck.ids}"
                        cx0 = x if side == 0 else x + s * (1 - frac)
                        o.append(f'<clipPath id="{cid}"><rect x="{cx0:.1f}" y="{yy2:.1f}" width="{s * frac:.1f}" height="{s}"/></clipPath><g clip-path="url(#{cid})">{ep_sil(ic, x, yy2, s, colr)}</g>')
                    else:
                        o.append(ep_sil(ic, x, yy2, s, colr))
            o.append(ep_tx(mid - 10, yy + rh / 2 + 18, ep_nice(a), 26, 800, EP_INK, "end", EP_GN))
            o.append(ep_tx(mid + 10, yy + rh / 2 + 18, ep_nice(b), 26, 800, EP_INK, "start", EP_GN))
        return "".join(o)
    sub = D.text.get("forces_lead") or f"{ca} and {cb}: each count as rows of icons."
    if "Counts of" not in sub:              # an edition kept before its counts were dated
        sub = f"{sub} {ep_forces_dated(D)}".strip()
    return ep_frame_wide(D, f"{ca}-{cb} military strength compared", sub, body, ep_force_pubs(D)), ep_sources_forces(D)


# ================================================================ set 5: equipment lost
EP_SIL_EXT = {"tank": (2, 22, 20.5), "ifv": (2, 22, 20.5), "apc": (1.5, 22, 20), "truck": (1, 22, 20.5), "spg": (2, 24, 20.5), "jet": (2, 22, 23), "ship": (1, 23, 20.5),
              "submarine": (1.5, 22.5, 16.7), "person": (6.2, 17.8, 23), "artillery": (1, 23, 22.5), "helicopter": (1, 23, 20), "drone": (1, 23, 15.5), "missile": (7.4, 16.6, 21.5)}
EP_LOSS_ICON = {"tanks": "tank", "infantry fighting vehicles": "ifv", "armoured personnel carriers": "apc", "trucks and similar vehicles": "truck",
                "self-propelled artillery": "spg", "infantry mobility vehicles": "truck", "armoured fighting vehicles": "apc", "helicopters": "helicopter",
                "aircraft": "jet", "naval ships": "ship", "mine-resistant ambush protected (mrap) vehicles": "apc"}


def ep_centred_sil(key, cx, base, s, fill):
    """A silhouette of width s, its own middle on cx and its lowest point on base (each path's extent, on its 24 grid)."""
    x0, x1, yb = EP_SIL_EXT.get(key, (0, 24, 24))
    k = s / 24
    p = EP_EXTRA_PICTS.get(key) or GFX_PICTS[key][1]
    return f'<g transform="translate({cx - (x0 + x1) / 2 * k:.1f} {base - yb * k:.1f}) scale({k:.3f})"><path d="{p}" fill="{fill}" fill-rule="evenodd"/></g>'


def ep_losses(D):
    """{country: {kind: (count, url)}} as Oryx counts them, from the edition's figures to date."""
    out = {}
    for c, rows in (D.parts.get("losses") or {}).items():
        out[c] = {r["label"]: (r["value"], ((r.get("cites") or [{}])[0]).get("url", "")) for r in rows or []}
    return out


def lay_drawn_to_size(D, no):
    """Drawn to size: each kind of equipment lost, each side's silhouette with its area matching the count."""
    L = ep_losses(D)
    if len(L) < 2:
        raise EncSkip("Equipment losses for fewer than two actors.")
    (ca, la), (cb, lb) = sorted(L.items(), key=lambda kv: -sum(v for v, _ in kv[1].values()))[:2]
    both = sorted((k for k in la if k in lb), key=lambda k: -(la[k][0] + lb[k][0]))[:4]
    if len(both) < 2:
        raise EncSkip("Fewer than two kinds of loss counted for both sides.")
    rows = [(k[0] + k[1:].lower(), EP_LOSS_ICON.get(k.lower(), "apc"), la[k][0], lb[k][0]) for k in both]
    vmax = max(max(r[2], r[3]) for r in rows)
    cola, colb = D.color(ca), D.color(cb)
    at = datetime.fromtimestamp(D.ed.get("at") or D.ed["end"], TZ)

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 56, "Each silhouette's area matches the number lost. " + D.text.get("loss_lead", ""), 17, 700, EP_INK, maxlines=2)
        o.append(g)
        y += 74
        cw, chh = (EP_W - 72 - 20) / 2, 340
        for i, (lab, ic, r, u) in enumerate(rows):
            x, yy = 36 + (i % 2) * (cw + 20), y + (i // 2) * (chh + 20)
            o.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="{cw:.1f}" height="{chh}" rx="10" fill="{EP_CARD}"/>')
            g, _ = ep_fit(x + 16, yy + 14, cw - 32, 22, lab, 16, 800, EP_INK, "middle", maxlines=1)
            o.append(g)
            ratio = r / u if u else 0
            if ratio:
                o.append(ep_chip(x + cw / 2 - 66, yy + 46, 132, 30, cola if ratio > 1 else colb, f"×{max(ratio, 1 / ratio):.1f} {ca if ratio > 1 else cb}", 13, 800))
            base = yy + 214
            for k, (v, col, c) in enumerate(((r, cola, ca), (u, colb, cb))):
                cx = x + cw * (.27 if k == 0 else .73)
                s = 205 * math.sqrt(v / vmax)
                o.append(ep_centred_sil(ic, cx, base, s, col))
                o.append(ep_rflag(c, cx, base + 30, 13) + ep_tx(cx, base + 78, f"{v:,}", 26, 800, EP_INK, "middle", EP_GN))
            o.append(f'<line x1="{x + 20:.1f}" y1="{base + 4}" x2="{x + cw - 20:.1f}" y2="{base + 4}" stroke="{EP_LINE}" stroke-width="2"/>')
        ty = y + math.ceil(len(rows) / 2) * (chh + 20) + 4
        tr, tu = sum(r[2] for r in rows), sum(r[3] for r in rows)
        if EP_H - 84 - ty > 130:
            o.append(f'<rect x="36" y="{ty}" width="{EP_W - 72}" height="{EP_H - 84 - ty}" rx="10" fill="{EP_NAVY}"/>')
            o.append(ep_tx(56, ty + 32, f"THESE {len(rows)} KINDS TOGETHER", 13, 800, EP_ACC, font=EP_GN, extra='letter-spacing="2"'))
            o.append(ep_rflag(ca, 76, ty + 80, 18) + ep_tx(104, ty + 92, f"{tr:,}", 38, 800, "#FFFFFF", font=EP_GN) + ep_rflag(cb, EP_W / 2 + 40, ty + 80, 18)
                     + ep_tx(EP_W / 2 + 68, ty + 92, f"{tu:,}", 38, 800, "#FFFFFF", font=EP_GN))
            bw = EP_W - 72 - 40
            o.append(f'<rect x="56" y="{ty + 116}" width="{bw * tr / (tr + tu):.1f}" height="14" fill="{cola}"/><rect x="{56 + bw * tr / (tr + tu):.1f}" y="{ty + 116}" width="{bw * tu / (tr + tu):.1f}" height="14" fill="{colb}"/>')
        return "".join(o)
    src = [(f"{c}: {k}, lost to date", f"{v:,}", "Oryx (each loss confirmed by photo or video)", u) for c, ls in ((ca, la), (cb, lb)) for k, (v, u) in ls.items()]
    return ep_frame_house(D, "Equipment lost, drawn to size", body, f"Oryx: losses confirmed by a photo or video, so each a lower bound, to {at:%-d %B %Y}.", no), src


# ================================================================ set 6: the map of the week
def ep_fit_box(pts, w, h, pad=(3.0, 2.5)):
    """A map frame (lon0, lat0, lon1, lat1) round the points, widened to the panel's shape so the map, which covers its
    panel, crops nothing the points need."""
    las, los = [p[0] for p in pts], [p[1] for p in pts]
    lon0, lon1, lat0, lat1 = min(los) - pad[0], max(los) + pad[0], min(las) - pad[1], max(las) + pad[1]
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    pw, ph = (lon1 - lon0) * kx, lat1 - lat0
    if pw / ph < w / h:
        extra = (ph * w / h - pw) / kx / 2
        lon0, lon1 = lon0 - extra, lon1 + extra
    else:
        extra = (pw * h / w - ph) / 2
        lat0, lat1 = lat0 - extra, lat1 + extra
    return (round(lon0, 2), round(lat0, 2), round(lon1, 2), round(lat1, 2))


def ep_star(cx, cy, r, fill="#FFB000", ring="#D7263D"):
    pts = []
    for i in range(16):
        rr = r if i % 2 == 0 else r * .5
        a = math.pi * i / 8
        pts.append(f"{cx + rr * math.cos(a):.1f},{cy + rr * math.sin(a):.1f}")
    return f'<polygon points="{" ".join(pts)}" fill="{fill}" stroke="{ring}" stroke-width="2"/>'


def ep_sources_strikes(D):
    return [(f"{s['place']}, {datetime.fromisoformat(s['day']):%a %-d}: {s['side'] or 'unattributed'} {s['kind']} strike" + (f", {s['km']:,} km from the front" if s.get("km") is not None else ""),
             f"“{s['headline']}”", urlparse(s["url"]).netloc.replace("www.", "") or "report", s["url"]) for s in D.strikes]


EP_STAR = ("#FFB000", "#FF6A00")
EP_LONG_KM = 800


def lay_strike_arrows(D, no):
    """Strikes and arrows: every strike at its named place on a big map, the long ones drawn as arrows from the front."""
    if len(D.strikes) < 3:
        raise EncSkip("Fewer than three strikes at a named place.")
    front = D.ed.get("front_ref") or None
    sides = list((D.ed.get("sides") or {}).keys())
    lead = " ".join(x for x in (D.text.get("strike_lead"), D.text.get("map_deck")) if x)

    def body(y):
        o = [ep_svg_open(EP_SERIF), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(D, no)]
        o.append(ep_tx(60, 84, f"{D.name}: the {D.period} of {D.span}" if not D.month else f"{D.name}: {D.span}", 27, 800, EP_NAVY, font=EP_GN))
        t, h_ = ep_para(60, 118, lead, 17, EP_W - 120, 24, font=EP_SERIF)
        o.append(t)
        mx, my, mw, mh = 40, 130 + h_, EP_W - 80, min(760, EP_H - 110 - (130 + h_))
        pts = [(s["lat"], s["lon"]) for s in D.strikes] + ([(front["lat"], front["lon"])] if front else [])
        box = ep_fit_box(pts, mw, mh)
        shade = [(c, ("#F5E7A1", "#B9D7A8")[max(0, D.side_of(c))]) for c, _ in D.actors[:2]]
        m, proj, b = ep_map(box, mx, my, mw, mh, shade=shade, front=True, towns=True)
        o.append(m)
        arrow_pts = []
        if front:
            f0 = proj(front["lat"], front["lon"])
            for k, side in enumerate(sides[:2]):
                o.append(f'<defs><marker id="{_Ck.pre}ah{k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,0 L10,5 L0,10z" fill="{EP_SIDE_COLORS[k]}"/></marker></defs>')
            for s in D.strikes:
                k = sides.index(s["side"]) if s["side"] in sides[:2] else -1
                if k < 0 or (s.get("km") or 0) <= EP_LONG_KM:
                    continue
                b_ = proj(s["lat"], s["lon"])
                mx_, my_ = (f0[0] + b_[0]) / 2, (f0[1] + b_[1]) / 2
                for k_ in range(41):
                    u_ = k_ / 40
                    arrow_pts.append(((1 - u_) ** 2 * f0[0] + 2 * u_ * (1 - u_) * (mx_ - 40) + u_ ** 2 * b_[0],
                                      (1 - u_) ** 2 * f0[1] + 2 * u_ * (1 - u_) * my_ + u_ ** 2 * (b_[1] + 12)))
                o.append(f'<path d="M{f0[0]:.1f},{f0[1]:.1f} Q{mx_ - 40:.1f},{my_:.1f} {b_[0]:.1f},{b_[1] + 12:.1f}" fill="none" stroke="{EP_SIDE_COLORS[k]}" stroke-width="5" marker-end="url(#{_Ck.pre}ah{k})" opacity=".75"/>')
        pins = [proj(s["lat"], s["lon"]) for s in D.strikes]
        boxes_ = [(px - 14, py - 14, px + 14, py + 14) for px, py in pins] + [(ax_ - 4, ay_ - 4, ax_ + 4, ay_ + 4) for ax_, ay_ in arrow_pts]
        lx, ly = mx + 14, my + mh - 150
        keyed = bool(sides[:2]) or bool(arrow_pts)      # a command's map has no sides: no key to draw
        if keyed:
            boxes_.append((lx, ly, lx + 300, ly + 106))
        for s, (px, py) in zip(D.strikes, pins):
            k = sides.index(s["side"]) if s["side"] in sides[:2] else 0
            o.append(ep_star(px, py, 13, EP_STAR[k], "#C62828"))
        seen = set()
        for s, (px, py) in zip(D.strikes, pins):
            if s["place"] in seen:
                continue
            seen.add(s["place"])
            lab = f"{s['place']}, {datetime.fromisoformat(s['day']):%a %-d}"
            w_ = len(lab) * 7.6
            for dx, dy, anc in ((16, 5, "start"), (-16, 5, "end"), (0, -18, "middle"), (0, 28, "middle"), (16, -14, "start"), (-16, -14, "end"), (16, 24, "start"), (-16, 24, "end"),
                                (24, 36, "start"), (-24, 36, "end"), (24, -26, "start"), (-24, -26, "end")):
                x0 = px + dx if anc == "start" else px + dx - w_ if anc == "end" else px - w_ / 2
                bb = (x0, py + dy - 13, x0 + w_, py + dy + 4)
                if bb[0] > mx + 4 and bb[2] < mx + mw - 4 and not any(bb[0] < c[2] and c[0] < bb[2] and bb[1] < c[3] and c[1] < bb[3] for c in boxes_):
                    break
            boxes_.append(bb)
            o.append(ep_tx(px + dx, py + dy, lab, 14, 700, EP_INK, anc, EP_SERIF, extra='stroke="#FFFFFF" stroke-width="3.5" paint-order="stroke"'))
        if keyed:
            o.append(f'<rect x="{lx}" y="{ly}" width="300" height="106" fill="#FFFFFF" stroke="{EP_INK}"/>')
        for k, side in enumerate(sides[:2]):
            o.append(ep_star(lx + 22, ly + 24 + 30 * k, 10, EP_STAR[k]) + ep_tx(lx + 44, ly + 30 + 30 * k, f"{side} strikes reported", 15, 400, EP_INK, font=EP_SERIF))
        if arrow_pts:
            o.append(f'<line x1="{lx + 8}" y1="{ly + 84}" x2="{lx + 36}" y2="{ly + 84}" stroke="{EP_INK}" stroke-width="6"/>'
                     + ep_tx(lx + 44, ly + 90, f"Strikes past {EP_LONG_KM} km from the front", 15, 400, EP_INK, font=EP_SERIF))
        o.append(ep_edge_ticks(b, proj, mx, my, mw, mh, avoid=[(lx, ly, lx + 300, ly + 106)] if keyed else ()))
        o.append(f'<line x1="36" y1="{EP_H - 82}" x2="{EP_W - 36}" y2="{EP_H - 82}" stroke="#C9C2B4" stroke-width="1"/>')
        o.append(ep_tx(60, EP_H - 18, GFX_DISCLAIMER, 13.5, 700, EP_INK, font=EP_SERIF))
        g, _ = ep_fit(60, EP_H - 74, EP_W - 120, 36, f"Sources: Piquet's events (Week {D.week}, each strike at its named place, linked in the table); ISW and AEI's Critical Threats Project; Natural Earth.",
                      13.5, 400, EP_INK, maxlines=2, font=EP_SERIF)
        o += [g, "</svg>"]
        return "".join(o)
    return body(0), ep_sources_strikes(D)


def lay_callout_map(D, no):
    """Callout map: Piquet's graphics engine, each strike a callout with its headline as published; places close together
    get numbered pins with matching numbered boxes."""
    if len(D.strikes) < 3:
        raise EncSkip("Fewer than three strikes at a named place.")
    st = sorted(D.strikes, key=lambda s: s["ts"])[:GFX_MAX_CALLOUTS]
    pts = [(s["lat"], s["lon"]) for s in st]
    box = ep_fit_box(pts, 820, 860, (2.5, 2.0))
    lon0, lat0, lon1, lat1 = box
    # The locator globe goes in the corner with the fewest places near it.
    corners = {"tl": (lon0, lat1), "tr": (lon1, lat1), "bl": (lon0, lat0), "br": (lon1, lat0)}
    near = lambda c: sum(1 for la, lo in pts if abs(lo - c[0]) < (lon1 - lon0) * .25 and abs(la - c[1]) < (lat1 - lat0) * .25)
    corner = min(("tl", "bl", "br"), key=lambda k: (near(corners[k]), ["tl", "bl", "br"].index(k)))   # the key takes the top right
    sides = list((D.ed.get("sides") or {}).keys())
    src = [{"publisher": "Piquet's events (GDELT and outlets)", "url": "", "title": f"Week {D.week} strikes with a named place"}]
    kinds = {}
    for s in D.strikes:
        kinds[s["kind"]] = kinds.get(s["kind"], 0) + 1
    doc = gfx_clean({"title": f"{D.name}: the map of the {D.period}", "deck": D.text.get("map_deck") or f"Strikes with a named place, {D.span}.", "size": "portrait", "theme": "agency",
                     "map": {"on": True, "box": list(box), "towns": True, "front": True, "scale": True, "theater": D.tid},
                     "locator": {"on": False, "corner": corner},
                     "callouts": [{"lat": s["lat"], "lon": s["lon"], "place": s["place"], "title": f"{s['place']}, {datetime.fromisoformat(s['day']):%a %-d}", "text": s["headline"],
                                   "style": "alert" if sides and s["side"] == sides[0] else "accent",
                                   "cites": [{"publisher": urlparse(s["url"]).netloc.replace("www.", ""), "url": s["url"]}]} for s in st],
                     "stats": {"kind": "bars", "title": D.this.capitalize(), "note": "Strikes with a named place, by kind",
                               "items": [{"label": f"{k.capitalize()} strikes", "value": v, "cites": src} for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])]},
                     "style": {"panel_size": .2, "pins": "auto"}})
    return gfx_svg(doc), ep_sources_strikes(D)


# ================================================================ theater map pages
# The Piquet Encyclopedia's map pages. A sentence for a title, a grey date line, one map in a thin frame, boxed legends and an
# italic footnote saying what is drawn and up to when. ACLED's events are drawn only as dots and counts, never its words.
EP_DAY_COLS = ("#D7263D", "#F28C28", "#E8C21A")      # the last three days held, newest first; earlier days grey
EP_OLD = "#9A9A9A"
EP_HOT_COLS = ("#7B3FA0", "#0E7C86")
EP_PANEL_LINE = "#8A9099"


def ep_frame_theater(D, no, title, sub, panel, foot, sources):
    """The running head, a big black title (a sentence), the grey date line, the Piquet mark top right, the map
    panel (panel(x, y, w, h) draws it), the italic footnote and the house foot."""
    o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(D, no),
]
    ts = 33
    while len(ep_wrap(title, ts, EP_W - 110, .55)) > 2 and ts > 24:
        ts -= 1
    tl = ep_wrap(title, ts, EP_W - 110, .55)[:2]
    y = 104
    for l_ in tl:
        o.append(ep_tx(36, y, l_, ts, 800, EP_NAVY, font=EP_GN))
        y += ts + 6
    # The date line stays on one line inside the page: a long one is set smaller, never below two-thirds of its size.
    ss = 17
    while len(str(sub)) * ss * .56 > EP_W - 72 and ss > 17 * EP_MIN_SHRINK:
        ss -= .5
    o.append(ep_tx(36, y - 6, sub, ss, 400, EP_SLATE, font=EP_GN))
    top = y + 10
    fl = ep_wrap(foot, 12.5, EP_W - 72, .5)[:4]
    bottom = EP_H - 82 - len(fl) * 16 - 10
    o.append(panel(36, top, EP_W - 72, bottom - top))        # each panel frames its own map; the key and notes under it stay open
    o += [ep_tx(36, bottom + 20 + i * 16, l_, 12.5, 400, EP_MUTED, font=EP_GN, style="italic") for i, l_ in enumerate(fl)]
    o += [ep_book_foot(sources), "</svg>"]
    return "".join(o)


def ep_day(iso):
    return f"{datetime.fromisoformat(iso):%-d %b}."


def ep_span_days(days):
    a, b = min(days), max(days)
    da, db_ = datetime.fromisoformat(a), datetime.fromisoformat(b)
    return ep_day(a) if a == b else (f"{da.day}-{db_.day} {db_:%b}." if da.month == db_.month else f"{ep_day(a)[:-1]}-{ep_day(b)}")


def ep_wide_box(pts, w, h, side):
    """A frame round the points for a panel w x h whose side columns (side px each) hold callouts: the points sit in
    the middle part, the map still covers the whole panel."""
    b = ep_fit_box(pts, w - 2 * side, h, (1.2, 1.0))
    c, half = (b[0] + b[2]) / 2, (b[2] - b[0]) / 2 * w / (w - 2 * side)
    return (round(c - half, 2), b[1], round(c + half, 2), b[3])


def ep_count_r(n):
    return 3 + 2.4 * math.sqrt(max(1, n))


def ep_grid(pts, proj, cell=26):
    """Located events gathered into cells of the drawn map (cell px), each cell's count at its events' middle."""
    g = {}
    for p in pts:
        x, y = proj(p["lat"], p["lon"])
        k = (int(x // cell), int(y // cell))
        a = g.setdefault(k, [0, 0.0, 0.0])
        a[0] += 1
        a[1] += x
        a[2] += y
    return [(n, sx / n, sy / n) for n, sx, sy in g.values()]


def ep_count_legend(x, y, label="Number of events"):
    o = [ep_tx(x, y, label, 13, 700, EP_INK, font=EP_GN)]
    cx = x + 10
    for n in (1, 5, 15):
        r = ep_count_r(n)
        o.append(f'<circle cx="{cx + r:.1f}" cy="{y + 30 - r:.1f}" r="{r:.1f}" fill="#B9B9B9" fill-opacity=".75" stroke="#6E6E6E" stroke-width=".8"/>')
        o.append(ep_tx(cx + r, y + 46, str(n), 12, 400, EP_INK, "middle", EP_GN))
        cx += 2 * r + 22
    return "".join(o)


def ep_box(x, y, w, h, title):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#FFFFFF" fill-opacity=".94" stroke="{EP_PANEL_LINE}" stroke-width="1"/>'
            + ep_tx(x + 10, y + 19, title, 13, 800, EP_INK, font=EP_GN))


def ep_hotspots(pts, proj, n_max=2):
    """Up to n_max dense clusters of located events (5 or more, and a tenth of all, within 60 px): (points, cx, cy, r)."""
    xy = [(proj(p["lat"], p["lon"]), p) for p in pts]
    left, out = list(xy), []
    need = max(5, len(pts) // 10)
    while left and len(out) < n_max:
        best = max(left, key=lambda a: sum(1 for b in left if math.dist(a[0], b[0]) <= 60))
        grp = [b for b in left if math.dist(best[0], b[0]) <= 60]
        if len(grp) < need:
            break
        cx, cy = sum(b[0][0] for b in grp) / len(grp), sum(b[0][1] for b in grp) / len(grp)
        r = max(22, max(math.dist((cx, cy), b[0]) for b in grp) + 10)
        out.append(([b[1] for b in grp], cx, cy, r))
        left = [b for b in left if b not in grp]
    return out


def ep_arrow_defs(col, key):
    return (f'<defs><marker id="{_Ck.pre}{key}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
            f'<path d="M0,1 L10,5 L0,9z" fill="{col}"/></marker></defs>')


def ep_cats():
    return ENC_CATS


def ep_map_foot(D, mon, through, extra=""):
    a = (mon or {}).get("acled") or {}
    parts = [extra] if extra else []
    if a:
        parts.append(f"Grey circles: ACLED events in {D.name}'s frame, {a['lo']} to {a['hi']} ({a['n']:,} events), shown as counts only.")
    # The status of disputed land the page's front-line map takes in (disputed.json), in the map's own words.
    seen = {t["name"]: t for m in MapLog.maps if (m.get("draw") or {}).get("front") for t in ep_disputed_in(m["bounds"])}
    parts.append("Territory hatching: ISW and AEI's Critical Threats Project."
                 + "".join(f" {n}: {t['status'].split(';')[0]}." for n, t in seen.items()))
    parts.append(f"Data through {ep_day(through)[:-1]} {through[:4]}.")
    return " ".join(parts)


def ep_map_sources(D, mon):
    s = "Piquet's events (each report linked in the table)"
    if (mon or {}).get("acled"):
        s += f"; {ACLED_CITE_SHORT}"
    if any(x for x in (mon or {}).get("sites") or []):
        s += "; S2 Underground CIP layers"
    return s + "; ISW and AEI's Critical Threats Project; Natural Earth."


ACLED_CITE_SHORT = "ACLED (Armed Conflict Location & Event Data), acleddata.com"


# Piquet's own map forms: the map at full width, numbered pins with their notes listed under it, a key
# as one line under the map, latitude and longitude on the frame's edges in place of a locator globe, a plain scale bar.
EP_PIN_NEW, EP_PIN_OLD = EP_ACC, EP_NAVY        # numbered pins: the last three days in the mark's red, earlier in graphite
EP_DOT_GREY = "#8A9099"
EP_HALO = 'stroke="#FFFFFF" stroke-width="3.5" paint-order="stroke"'


def ep_hit(bb, avoid=()):
    """Whether a box (x0, y0, x1, y1) crosses any text already on the page or any of the boxes to avoid."""
    return any(bb[0] < c[2] and c[0] < bb[2] and bb[1] < c[3] and c[1] < bb[3] for c in list(avoid) + [b[:4] for b in _Ck.boxes if b[4].strip()])


def ep_deg(v, pos, neg):
    a = abs(v)
    return (f"{a:g}" if a == int(a) else f"{a:.1f}") + "°" + (pos if v >= 0 else neg)


def ep_edge_ticks(b, proj, x, y, w, h, avoid=(), taken=None):
    """Latitude and longitude on the map frame's top and left edges, in place of a locator globe: two to five of each,
    at a round step, each left out where it would cross text already drawn or a box to avoid. taken (a list) gets each
    label's box, so labels placed later keep clear of them."""
    lon0, lat0, lon1, lat1 = b
    o = []

    def step(span):
        return next((s for s in (.5, 1, 2, 5, 10, 15, 20, 30) if span / s <= 5), 30)

    def put(tx, ty, lab, tick):
        bb = (tx - 1, ty - 10, tx + len(lab) * 11 * .56 + 1, ty + 3)
        if ep_hit(bb, avoid):
            return
        o.append(tick + ep_tx(tx, ty, lab, 11, 600, EP_SLATE, font=EP_GN, extra=EP_HALO))
        if taken is not None:
            taken.append(bb)
    s = step(lon1 - lon0)
    v = math.ceil(lon0 / s) * s
    while v <= lon1 + 1e-9:
        px = proj((lat0 + lat1) / 2, v)[0]
        if x + 40 < px < x + w - 60:
            put(px + 4, y + 21, ep_deg(round(v, 1), "E", "W"), f'<line x1="{px:.1f}" y1="{y}" x2="{px:.1f}" y2="{y + 9}" stroke="{EP_INK}" stroke-width="1"/>')
        v += s
    s = step(lat1 - lat0)
    v = math.ceil(lat0 / s) * s
    while v <= lat1 + 1e-9:
        py = proj(v, (lon0 + lon1) / 2)[1]
        if y + 40 < py < y + h - 50:
            put(x + 13, py + 4, ep_deg(round(v, 1), "N", "S"), f'<line x1="{x}" y1="{py:.1f}" x2="{x + 9}" y2="{py:.1f}" stroke="{EP_INK}" stroke-width="1"/>')
        v += s
    return "".join(o)


def ep_scale_bar(proj, b, x, y):
    """A plain scale bar with its bottom left at (x, y): a round number of km near 100 px, no box. Returns (svg, box)."""
    lat = (b[1] + b[3]) / 2
    lon = (b[0] + b[2]) / 2
    px_km = abs(proj(lat, lon + 1)[0] - proj(lat, lon)[0]) / (111.32 * math.cos(math.radians(lat)) or 1)
    if px_km <= 0:
        return "", (x, y, x, y)
    km_ = next((v for v in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000) if v * px_km >= 70), 2000)
    L = km_ * px_km
    o = (f'<g stroke="{EP_INK}" stroke-width="2"><line x1="{x:.1f}" y1="{y:.1f}" x2="{x + L:.1f}" y2="{y:.1f}"/>'
         f'<line x1="{x:.1f}" y1="{y - 6:.1f}" x2="{x:.1f}" y2="{y + 6:.1f}"/><line x1="{x + L:.1f}" y1="{y - 6:.1f}" x2="{x + L:.1f}" y2="{y + 6:.1f}"/></g>'
         + ep_tx(x, y - 10, f"{km_:,} km", 11, 700, EP_INK, font=EP_GN, extra=EP_HALO))
    return o, (x - 4, y - 24, x + L + 4, y + 8)


def ep_keyline(x, y, w, items, draw=True):
    """The key as one line (wrapping when full) under a map: items are (glyph(cx, cy) -> svg, label). Returns (svg,
    height); draw=False only measures."""
    o, cx, row = [], x, 0
    for glyph, lab in items:
        iw = 22 + len(lab) * 13 * .52 + 22
        if cx > x and cx + iw - 22 > x + w:
            cx, row = x, row + 1
        cy = y + 10 + row * 24
        if draw:
            o.append(glyph(cx + 8, cy) + ep_tx(cx + 22, cy + 5, lab, 13, 400, EP_INK, font=EP_GN))
        cx += iw
    return "".join(o), (row + 1) * 24


def ep_pin_num(cx, cy, n, col, r=11):
    """A numbered pin: a filled disc with a white rim and its number."""
    return (f'<g data-pin="{n}"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{col}" stroke="#FFFFFF" stroke-width="2"/>'
            + ep_tx(cx, cy + 4, str(n), 12, 800, "#FFFFFF", "middle", EP_GN, extra='data-role="label"', check=False) + "</g>")


def ep_note_lines(n, w):
    return ep_wrap(n["text"], 12.5, w - (30 if n.get("n") else 0), .52)[:2]


def ep_notes(x, y, w, notes, draw=True):
    """The numbered notes under a map, in two columns filled top to bottom: each a pin (or none), a bold head and up to
    two lines of the report. Returns (svg, height); draw=False only measures."""
    cw = (w - 30) / 2
    half = (len(notes) + 1) // 2
    o, hs = [], [0, 0]
    for i, n in enumerate(notes):
        c = 0 if i < half else 1
        nx, ny = x + c * (cw + 30), y + hs[c]
        ls = ep_note_lines(n, cw)
        tx = nx + (30 if n.get("n") else 0)
        if draw:
            if n.get("n"):
                o.append(ep_pin_num(nx + 11, ny + 9, n["n"], n["col"]))
            g, _ = ep_fit(tx, ny, nx + cw - tx, 18, n["head"], 13, 800, EP_INK, maxlines=1)
            o.append(g)
            o += [ep_tx(tx, ny + 34 + k * 16, l_, 12.5, 400, EP_INK, font=EP_GN) for k, l_ in enumerate(ls)]
        hs[c] += 26 + len(ls) * 16 + 12
    return "".join(o), max(hs)


def ep_dot(col, r=6, ring=False):
    return lambda cx, cy: (f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="none" stroke="{col}" stroke-width="1.4"/>' if ring
                           else f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{col}" stroke="#FFFFFF" stroke-width="1.2"/>')


def ep_patch_glyph(cx, cy):
    return f'<rect x="{cx - 10:.1f}" y="{cy - 7:.1f}" width="20" height="14" rx="7" fill="{EP_ACC}" fill-opacity=".1" stroke="{EP_ACC}" stroke-opacity=".55"/>'


def ep_count_glyph(cx, cy):
    return (f'<circle cx="{cx - 6:.1f}" cy="{cy + 2:.1f}" r="3.5" fill="{EP_DOT_GREY}" fill-opacity=".5"/>'
            f'<circle cx="{cx + 3:.1f}" cy="{cy:.1f}" r="6" fill="{EP_DOT_GREY}" fill-opacity=".5"/>')


def lay_theater_callouts(D, no):
    """The attack map: the span's attacks at a named place as numbered pins (red for the last three days,
    graphite earlier), every located event as grey dots sized by count, the densest cluster as a light red patch;
    the notes under the map, one per pin, the key as one line, latitude and longitude on the frame's edges."""
    st = [s for s in D.strikes if s.get("headline")]
    if len(st) < 3:
        raise EncSkip("Fewer than three attacks at a named place with a report.")
    mon = D.ed.get("mapdata") or {}
    allp = enc_located(D.ed)
    through = max(p["day"] for p in allp)
    days = sorted({p["day"] for p in allp}, reverse=True)[:3]
    recent = lambda d: d in days
    n_recent = sum(1 for s in st if recent(s["day"]))
    # Attacks and places are counted apart: "6 attacks at 3 named places", never "3 places, 6 of them".
    npl = len({s['place'] for s in st})
    # A place outside the theater's own countries is named in the title's scope (F08: a Kuwaiti place on "Iran").
    own = set((next((t for t in theaters_all() if t["id"] == D.ed.get("theater")), {}) or {}).get("countries") or [])
    abroad = sorted({s.get("country") for s in st if s.get("country") and own and s.get("country") not in own})
    scope = D.name + (f" and {', '.join(abroad)}" if abroad else "")
    # Dates, never "this month" or "the last three days": a book revised later must not read as current (F16).
    title = (f"{len(st)} attack{'s' if len(st) != 1 else ''} reported at {npl} named place{'s' if npl != 1 else ''}, {scope}, {D.span}"
             + (f"; {n_recent} on {ep_span_days(days)[:-1]}" if n_recent and n_recent < len(st) else ""))
    sub = f"{D.span}" + (" · subset: attacks with a named place" if mon.get("acled") else "")
    srcs = ep_sources_strikes(D)
    # The pins: the newest attacks at distinct places, up to six.
    pins, seen = [], set()
    for s in sorted(st, key=lambda s: -s["ts"]):
        if len(pins) >= 6:
            break
        if s["place"] in seen:
            continue
        seen.add(s["place"])
        pins.append(s)
    pins.sort(key=lambda s: (s["day"], s["ts"]), reverse=True)
    notes = [{"n": i + 1, "col": EP_PIN_NEW if recent(s["day"]) else EP_PIN_OLD, "head": f"{s['place']} · {ep_day(s['day'])}",
              "text": s["headline"], "s": s} for i, s in enumerate(pins)]
    earlier = any(not recent(s["day"]) for s in st)

    def panel(x, y, w, h):
        hot_guess = {"head": "Densest area, around a place · 1-14 Nov.", "text": f"00 located events in the shaded area, the {D.period}'s densest."}
        _, nh = ep_notes(x, 0, w, [hot_guess] + notes, draw=False)
        kitems = [(ep_dot(EP_PIN_NEW, 7), f"Attack, last three days ({ep_span_days(days)[:-1]})")]
        if earlier:
            kitems.append((ep_dot(EP_PIN_OLD, 7), "Attack, earlier"))
        kitems += [(ep_count_glyph, "Located events, size = count"), (ep_patch_glyph, "Densest area")]
        _, kh = ep_keyline(x, 0, w, kitems, draw=False)
        mh = h - nh - kh - 34
        box = ep_fit_box([(s["lat"], s["lon"]) for s in st], w, mh, (1.2, 1.0))
        m, proj, b = ep_map(box, x, y, w, mh, front=True, towns=False)
        o, taken = [m], [(x - 40, y - 60, x + w + 40, y), (x - 40, y + mh, x + w + 40, y + mh + 60)]
        inside = [p for p in allp if box[0] <= p["lon"] <= box[2] and box[1] <= p["lat"] <= box[3]]
        for n, cx, cy in ep_grid(inside, proj):
            o.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{ep_count_r(n):.1f}" fill="{EP_DOT_GREY}" fill-opacity=".45" stroke="#6E7682" stroke-width=".6"/>')
        hots = ep_hotspots(inside, proj, 1)
        for g, cx, cy, r in hots:
            o.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{EP_ACC}" fill-opacity=".09" stroke="{EP_ACC}" stroke-opacity=".55" stroke-width="1.2"/>')
        for s in sorted(st, key=lambda s: s["day"]):
            px, py = proj(s["lat"], s["lon"])
            o.append(ep_dot(EP_PIN_NEW if recent(s["day"]) else EP_PIN_OLD, 5)(px, py))
        o.append(ep_edge_ticks(b, proj, x, y, w, mh, taken=taken))
        sb, sbb = ep_scale_bar(proj, b, x + 16, y + mh - 16)
        o.append(sb)
        taken.append(sbb)
        xy = []
        for n in reversed(notes):
            px, py = proj(n["s"]["lat"], n["s"]["lon"])
            o.append(ep_pin_num(px, py, n["n"], n["col"]))
            xy.append((n, px, py))
            taken.append((px - 12, py - 12, px + 12, py + 12))
        for n, px, py in reversed(xy):
            ep_place_label(o, taken, px, py, n["s"]["place"][:30], x + 4, x + w - 4)
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{mh}" fill="none" stroke="{EP_PANEL_LINE}" stroke-width="1"/>')
        if not hots:
            kitems.pop()
        k, _ = ep_keyline(x, y + mh + 12, w, kitems)
        o.append(k)
        ly = y + mh + 12 + kh + 4
        o.append(f'<line x1="{x}" y1="{ly}" x2="{x + w}" y2="{ly}" stroke="{EP_LINE}"/>')
        lst = list(notes)
        for g, cx, cy, r in hots:
            named = [p for p in g if p["place"]]
            near = min(named, key=lambda p: math.dist(proj(p["lat"], p["lon"]), (cx, cy)))["place"] if named else "this area"
            lst.append({"head": f"Densest area, around {near} · {ep_span_days([p['day'] for p in g])}",
                        "text": f"{len(g)} located events in the shaded area, the {D.period}'s densest."})
        t, _ = ep_notes(x, ly + 14, w, lst)
        o.append(t)
        return "".join(o)

    foot = ep_map_foot(D, mon, through, "* Numbered pins: attacks Piquet placed at a named place, red for the last three days, graphite earlier; "
                                        "each number matches a note under the map. Shaded patch: the densest cluster of located events.")
    return ep_frame_theater(D, no, title, sub, panel, foot, ep_map_sources(D, mon)), srcs


EP_SITE_GLYPH = {"Port/Harbor": "P", "Petroluem Facility": "O", "Petroleum Facility": "O", "Petroleum/Gas/Oil": "O", "Offshore Oil Rig": "R",
                 "Desalination Plant": "W", "Hydro Dam": "D", "Telecoms Facility": "T", "Nuclear Facility": "N", "Government Facility": "G",
                 "Airbase": "A", "Naval Base": "B"}


def ep_place_label(o, boxes_, px, py, lab, x0, x1, size=13):
    """A label beside its point, in the first spot that crosses no box already used, inside x0..x1."""
    w_ = len(lab) * size * .56
    for dx, dy, anc in ((18, 5, "start"), (-18, 5, "end"), (0, -20, "middle"), (0, 30, "middle"), (18, -16, "start"), (-18, -16, "end"),
                        (18, 26, "start"), (-18, 26, "end"), (26, 40, "start"), (-26, 40, "end"), (26, -30, "start"), (-26, -30, "end")):
        l0 = px + dx if anc == "start" else px + dx - w_ if anc == "end" else px - w_ / 2
        bb = (l0, py + dy - size, l0 + w_, py + dy + 4)
        if bb[0] > x0 and bb[2] < x1 and not any(bb[0] < c[2] and c[0] < bb[2] and bb[1] < c[3] and c[1] < bb[3] for c in boxes_):
            boxes_.append(bb)
            o.append(ep_tx(px + dx, py + dy, lab, size, 700, EP_INK, anc, EP_GN, extra='stroke="#FFFFFF" stroke-width="3.5" paint-order="stroke"'))
            return True
    return False


def ep_pie(cx, cy, r, a, b, ca="#C62828", cb="#1F5FBF"):
    """A two-part pie: a (impact) from twelve o'clock clockwise, then b (intercepted)."""
    tot = a + b
    if not b or not a:
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{ca if a else cb}" stroke="#FFFFFF" stroke-width="1.5"/>'
    t = 2 * math.pi * a / tot
    x1, y1 = cx + r * math.sin(t), cy - r * math.cos(t)
    big = 1 if t > math.pi else 0
    return (f'<path d="M{cx:.1f},{cy:.1f} L{cx:.1f},{cy - r:.1f} A{r:.1f},{r:.1f} 0 {big} 1 {x1:.1f},{y1:.1f} Z" fill="{ca}"/>'
            f'<path d="M{cx:.1f},{cy:.1f} L{x1:.1f},{y1:.1f} A{r:.1f},{r:.1f} 0 {1 - big} 1 {cx:.1f},{cy - r:.1f} Z" fill="{cb}"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="#FFFFFF" stroke-width="1.5"/>')


def lay_sites_struck(D, no):
    """The site strikes map: the infrastructure sites S2's CIP layers hold that the span's attacks hit, each with
    its type's letter and a pie of impacts against interceptions sized by attacks; nearby sites of the same kind in a
    dashed ring; the key as one line and a table of the sites hit under the map (no globe, no boxed key)."""
    mon = D.ed.get("mapdata") or {}
    sites = mon.get("sites") or []
    hit = [x for x in sites if not x.get("risk")]
    if len(hit) < 2:
        raise EncSkip("Fewer than two infrastructure sites hit.")
    allp = enc_located(D.ed)
    through = max([p["day"] for p in allp] + [d for x in hit for d in x.get("days") or []])
    n_att = sum(x["impact"] + x["intercepted"] for x in hit)
    n_int = sum(x["intercepted"] for x in hit)
    title = f"{len(hit)} infrastructure sites hit in {D.name} this {D.period}" + (f", {n_int} of {n_att} attacks on them reported intercepted" if n_int else "")
    sub = f"{D.span} · subset: sites in S2's CIP layers"
    rows = hit[:6]

    def glyph_of(t):
        g = EP_SITE_GLYPH.get(t, "•")
        return lambda cx, cy: (f'<rect x="{cx - 8:.1f}" y="{cy - 8:.1f}" width="16" height="16" rx="3" fill="#2B2F36"/>'
                               f'<text x="{cx:.1f}" y="{cy + 4.5:.1f}" font-size="11" font-weight="800" fill="#FFFFFF" text-anchor="middle" font-family="{EP_GN}">{g}</text>')

    def panel(x, y, w, h):
        kitems = [(lambda cx, cy: ep_pie(cx, cy, 8, 1, 0), "Impact reported"), (lambda cx, cy: ep_pie(cx, cy, 8, 0, 1), "Intercepted"),
                  (lambda cx, cy: f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="none" stroke="#C62828" stroke-width="1.6" stroke-dasharray="4 3"/>', f"Same kind, within {ENC_RISK_KM} km")]
        kitems += [(glyph_of(t), t[:28]) for t in sorted({s["type"] for s in sites})[:5]]
        kitems.append((ep_count_glyph, "Pie size = attacks"))
        _, kh = ep_keyline(x, 0, w, kitems, draw=False)
        th_ = 34 + 22 * len(rows)
        mh = h - th_ - kh - 30
        pts = [(s["lat"], s["lon"]) for s in sites]
        box = ep_fit_box(pts, w, mh, (1.8, 1.4))
        m, proj, b = ep_map(box, x, y, w, mh, front=True, towns=True)
        o, boxes_ = [m], [(x - 40, y - 60, x + w + 40, y), (x - 40, y + mh, x + w + 40, y + mh + 60)]
        for s in sites:
            px, py = proj(s["lat"], s["lon"])
            if s.get("risk"):
                o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="14" fill="none" stroke="#C62828" stroke-width="1.6" stroke-dasharray="4 3"/>')
            o.append(glyph_of(s["type"])(px, py))
            boxes_.append((px - 9, py - 9, px + 9, py + 9))
        for s in hit:
            px, py = proj(s["lat"], s["lon"])
            r = ep_count_r(s["impact"] + s["intercepted"]) + 4
            o.append(ep_pie(px + 14, py - 14, r, s["impact"], s["intercepted"]))
            boxes_.append((px + 14 - r, py - 14 - r, px + 14 + r, py - 14 + r))
        o.append(ep_edge_ticks(b, proj, x, y, w, mh, avoid=boxes_[2:], taken=boxes_))
        sb, sbb = ep_scale_bar(proj, b, x + 16, y + mh - 16)
        o.append(sb)
        boxes_.append(sbb)
        for s in hit:
            px, py = proj(s["lat"], s["lon"])
            ep_place_label(o, boxes_, px, py, s["name"][:34], x + 4, x + w - 4)
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{mh}" fill="none" stroke="{EP_PANEL_LINE}" stroke-width="1"/>')
        k, _ = ep_keyline(x, y + mh + 12, w, kitems)
        o.append(k)
        # The table of sites hit.
        ty = y + mh + 12 + kh + 6
        o.append(f'<line x1="{x}" y1="{ty}" x2="{x + w}" y2="{ty}" stroke="{EP_LINE}"/>')
        cols = ((x + 4, "Site (as S2 names it)", "start"), (x + 352, "Type", "start"), (x + 552, "Impact", "end"), (x + 652, "Intercepted", "end"), (x + w - 4, "Days", "end"))
        o += [ep_tx(cx, ty + 20, t, 12.5, 800, EP_INK, a, EP_GN) for cx, t, a in cols]
        for i, s in enumerate(rows):
            yy = ty + 42 + i * 22
            vals = (s["name"][:44], s["type"][:26], str(s["impact"]), str(s["intercepted"]), ep_span_days(s["days"]) if s.get("days") else "")
            o += [ep_tx(cx, yy, v, 12.5, 400, EP_INK, a, EP_GN) for (cx, _t, a), v in zip(cols, vals)]
        return "".join(o)

    srcs = [(f"{s['name']} ({s['type']}): {s['impact']} impact, {s['intercepted']} intercepted", f"“{r['headline']}” ({r['day']})",
             urlparse(r["url"]).netloc.replace("www.", "") or "report", r["url"]) for s in hit for r in s.get("reports") or []]
    srcs += [(f"{s['name']} ({s['type']})", f"S2 CIP layer “{s['layer']}”", "S2 Underground", "https://nexus-s2underground.hub.arcgis.com/") for s in hit]
    foot = ep_map_foot(D, mon, through, f"* {n_att} attacks placed at {len(hit)} sites: a site counts as hit when an attack placed within {ENC_SITE_KM} km of it names "
                                        "its kind (port, oil, airbase...); interceptions are those whose report says intercepted or shot down. Sites and their types as S2's CIP layers publish them.")
    return ep_frame_theater(D, no, title, sub, panel, foot, ep_map_sources(D, mon)), srcs


EP_COMPASS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")


def ep_compass(a, b):
    """The direction from point a to point b, (lat, lon) each, in eight words."""
    dx = (b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    dy = b[0] - a[0]
    return EP_COMPASS[round((math.degrees(math.atan2(dx, dy)) % 360) / 45) % 8]


def lay_twin_48h(D, no):
    """One map, the span's earlier events as hollow rings and the last 48 hours in red; when the middle of
    the events moved, an arrow from the span's middle to the 48 hours' with the distance; the events per day as a strip
    and each kind's share of the span against the 48 hours."""
    if not enc_twin_differs(D.ed):
        raise EncSkip("The last 48 hours look like the rest of the span, or too few events.")
    mon = D.ed.get("mapdata") or {}
    pts, last2, through = enc_twin_split(D.ed)
    cats = [c for c in ep_cats() if any(p["cat"] == c[0] for p in pts)]
    d48 = sorted({p["day"] for p in last2})
    cut = d48[0]
    early = [p for p in pts if p["day"] < cut]
    title = f"{len(last2)} events on {ep_span_days(d48)[:-1]} in {D.name}, against {len(pts)} across {D.span}"
    sub = f"{D.span} · the last two days held: {ep_span_days(d48)}"
    bases = mon.get("bases") or []
    mid = lambda xs: (sum(p["lat"] for p in xs) / len(xs), sum(p["lon"] for p in xs) / len(xs))
    m_all, m_48 = mid(pts), mid(last2)
    km = enc_km(m_48, m_all)
    # The arrow joins the average places of reports, never a force's move; too few reports and it says nothing (F18).
    moved = km > ENC_TWIN_KM and len(early) >= 10 and len(last2) >= 10

    def panel(x, y, w, h):
        kitems = [(ep_dot(EP_SLATE, 6, ring=True), f"Earlier, {len(early):,} events"), (ep_dot(EP_ACC, 6), f"{ep_span_days(d48)[:-1]}, {len(last2):,} events")]
        if moved:
            kitems += [(lambda cx, cy: f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="#FFFFFF" stroke="{EP_INK}" stroke-width="2.4"/>', f"Average place, {D.span}"),
                       (lambda cx, cy: f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="{EP_INK}"/>', f"Average place, {ep_span_days(d48)[:-1]}")]
        if bases:
            kitems.append((lambda cx, cy: f'<rect x="{cx - 5:.1f}" y="{cy - 5:.1f}" width="10" height="10" fill="#111111"/>', "Base"))
        _, kh = ep_keyline(x, 0, w, kitems, draw=False)
        strip_h, tb = 96, 34 + 24 * len(cats)
        mh = h - kh - strip_h - tb - 40
        box = ep_fit_box([(p["lat"], p["lon"]) for p in pts], w, mh, (1.0, .8))
        m, proj, b = ep_map(box, x, y, w, mh, front=True, towns=False)
        o = [m]
        for bs in bases:
            bx_, by_ = proj(bs["lat"], bs["lon"])
            if x < bx_ < x + w and y < by_ < y + mh:
                o.append(f'<rect x="{bx_ - 3:.1f}" y="{by_ - 3:.1f}" width="6" height="6" fill="#111111"/>')
        for grp, filled in ((early, False), (last2, True)):
            spots = {}
            for p in grp:
                qx, qy = proj(p["lat"], p["lon"])
                if x < qx < x + w and y < qy < y + mh:
                    spots.setdefault((round(qx / 6), round(qy / 6)), [qx, qy, 0])[2] += 1
            for qx, qy, n in sorted(spots.values(), key=lambda v: -v[2]):
                r = min(24, 3 + 2.2 * math.sqrt(n))
                o.append(f'<circle cx="{qx:.1f}" cy="{qy:.1f}" r="{r:.1f}" fill="{EP_ACC}" fill-opacity=".85" stroke="#FFFFFF" stroke-width="1.1"/>' if filled
                         else f'<circle cx="{qx:.1f}" cy="{qy:.1f}" r="{r:.1f}" fill="none" stroke="{EP_SLATE}" stroke-width="1.3"/>')
        if moved:
            (ax, ay), (bx, by) = proj(*m_all), proj(*m_48)
            d = math.dist((ax, ay), (bx, by)) or 1
            ux, uy = (bx - ax) / d, (by - ay) / d
            o.append(ep_arrow_defs(EP_INK, "twin"))
            o.append(f'<line x1="{ax + ux * 9:.1f}" y1="{ay + uy * 9:.1f}" x2="{bx - ux * 10:.1f}" y2="{by - uy * 10:.1f}" stroke="{EP_INK}" stroke-width="2.4" marker-end="url(#{_Ck.pre}twin)"/>')
            o.append(f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="6" fill="#FFFFFF" stroke="{EP_INK}" stroke-width="2.4"/><circle cx="{bx:.1f}" cy="{by:.1f}" r="6" fill="{EP_INK}"/>')
            lab = f"average place of reports {round(km, -1):,.0f} km {ep_compass(m_all, m_48)}"
            lw_ = len(lab) * 15 * .56
            lx_ = min(max((ax + bx) / 2 + 10, x + 8), x + w - lw_ - 8)
            ly_ = min(max((ay + by) / 2 - 10, y + 40), y + mh - 40)
            o.append(ep_tx(lx_, ly_, lab, 15, 800, EP_INK, font=EP_GN, extra=EP_HALO))
        o.append(ep_edge_ticks(b, proj, x, y, w, mh))
        o.append(ep_scale_bar(proj, b, x + 16, y + mh - 16)[0])
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{mh}" fill="none" stroke="{EP_PANEL_LINE}" stroke-width="1"/>')
        k, _ = ep_keyline(x, y + mh + 12, w, kitems)
        o.append(k)
        # The strip: events per day across the span, the last 48 hours in red.
        sy = y + mh + 12 + kh + 14
        o.append(ep_tx(x, sy + 14, "Events per day", 13, 800, EP_INK, font=EP_GN))
        d0 = datetime.fromisoformat(min(p["day"] for p in pts)).date()
        nd = (datetime.fromisoformat(through).date() - d0).days + 1
        per = {}
        for p in pts:
            per[p["day"]] = per.get(p["day"], 0) + 1
        top = max(per.values())
        bw = w / nd
        base = sy + 74
        for i in range(nd):
            dd = (d0 + timedelta(days=i)).isoformat()
            hh = 50 * per.get(dd, 0) / top
            if hh:
                o.append(f'<rect x="{x + i * bw + 1:.1f}" y="{base - hh:.1f}" width="{max(1.0, bw - 3):.1f}" height="{hh:.1f}" fill="{EP_ACC if dd >= cut else EP_DOT_GREY}"/>')
        o.append(f'<line x1="{x}" y1="{base}" x2="{x + w}" y2="{base}" stroke="{EP_INK}"/>')
        o.append(ep_tx(x, base + 16, ep_day(d0.isoformat())[:-1], 11.5, 400, EP_MUTED, font=EP_GN))
        o.append(ep_tx(x + w, base + 16, ep_day(through)[:-1], 11.5, 700, EP_ACC, "end", EP_GN))
        # The kinds: counts and each kind's share, the span against the 48 hours.
        ty = sy + strip_h + 10
        per_ = f"Whole {D.period}"
        o += [ep_tx(x, ty + 14, "Kind", 12.5, 800, EP_INK, font=EP_GN), ep_tx(x + 380, ty + 14, per_, 12.5, 800, EP_INK, "end", EP_GN),
              ep_tx(x + 520, ty + 14, "Last two days", 12.5, 800, EP_INK, "end", EP_GN), ep_tx(x + w, ty + 14, "Share, then and in the last two days", 12.5, 800, EP_INK, "end", EP_GN),
              f'<line x1="{x}" y1="{ty + 22}" x2="{x + w}" y2="{ty + 22}" stroke="{EP_LINE}"/>']
        for i, (c, lab, _k) in enumerate(cats):
            yy = ty + 44 + i * 24
            a, b2 = sum(1 for p in pts if p["cat"] == c), sum(1 for p in last2 if p["cat"] == c)
            sa, sb2 = round(100 * a / len(pts)), round(100 * b2 / len(last2))
            o += [ep_tx(x, yy, lab, 12.5, 400, EP_INK, font=EP_GN), ep_tx(x + 380, yy, f"{a:,}", 12.5, 400, EP_INK, "end", EP_GN),
                  ep_tx(x + 520, yy, f"{b2:,}", 12.5, 400, EP_INK, "end", EP_GN)]
            up = sb2 - sa >= 10
            o.append(f'<text x="{x + w:.1f}" y="{yy:.1f}" font-size="12.5" text-anchor="end" font-family="{EP_GN}" fill="{EP_INK}">{sa}% → '
                     f'<tspan font-weight="{800 if up else 400}" fill="{EP_ACC if up else EP_INK}">{sb2}%</tspan></text>')
            ep_note(x + w, yy, f"{sa}% → {sb2}%", 12.5, 400, "end", font=EP_GN)
        return "".join(o)

    srcs = [(f"{p['place'] or 'Placed event'}, {p['day']}", f"“{p['text'][:160]}”", urlparse(p["url"]).netloc.replace("www.", "") or "report", p["url"])
            for p in last2 if p["via"] == "piquet"][:20]
    foot = ep_map_foot(D, mon, through, f"* Hollow rings: located events before {ep_span_days(d48)[:-1]}; red: {ep_span_days(d48)[:-1]}, the last two days held; size, events at one spot. "
                                        + ("The arrow joins the average place of the span's reports to that of the last two days' (not a front or force moving). " if moved else "")
                                        + "Kinds: Piquet's incident kinds (ACLED's events, where kept, sorted into them)." + (" Black squares: military bases in S2's CIP layers." if bases else ""))
    return ep_frame_theater(D, no, title, sub, panel, foot, ep_map_sources(D, mon)), srcs


# ================================================================ set 8: the toll
def ep_casualties(D):
    """The casualty figures to date, each once: a party's own running count kept, an outlet's report of the same count
    dropped (the General Staff's figure, once as published by Ukraine and once as reported by a newspaper)."""
    rows = [x for x in D.parts.get("casualties") or [] if x.get("value")]
    own = [x for x in rows if "claim" in (x.get("label") or "").lower()]
    out = []
    for x in rows:
        says = " ".join(str(c.get("title", "")) + " " + str(c.get("says", "")) for c in x.get("cites") or [])
        if x not in own and own and re.search(r"General Staff", says) and any(abs(x["value"] - o["value"]) <= .01 * o["value"] for o in own):
            continue
        out.append(x)
    return out


def lay_toll(D, no):
    """Pinned line and bubbles: the dead each day as reported, the worst events numbered on the line and in boxes above,
    the figures to date as bubbles."""
    T_ = D.ed.get("toll") or {}
    days = T_.get("days") or []
    evs = [e for e in T_.get("events") or [] if e["killed"]]
    if len(days) < 2 or not evs or sum(d["killed"] for d in days) < 1:
        raise EncSkip(f"No deaths read {D.this}.")
    running = ((D.sig.get("events") or {}).get("daily") or [1] * len(days)) if not D.month else [1] * len(days)
    seen_h = set()
    evs = [e for e in evs if not (e["headline"] in seen_h or seen_h.add(e["headline"]))]
    top4 = sorted(evs[:4], key=lambda e: e["ts"])
    cas = ep_casualties(D)
    tot_k, tot_w = sum(d["killed"] for d in days), sum(d["wounded"] for d in days)
    # The range a toll's reports give: one incident told with two counts, or a report that may be another's copy.
    hi_k, hi_w = sum(d.get("killed_hi", d["killed"]) for d in days), sum(d.get("wounded_hi", d["wounded"]) for d in days)
    rk, rw = toll_range(tot_k, hi_k), toll_range(tot_w, hi_w)
    er = lambda e, k: toll_range(e[k], e.get(k + "_hi", e[k]) + sum(c[k] for c in e.get("copies") or []))

    def body(y):
        o = []
        bw = (EP_W - 72 - 24) / 2
        for i, e in enumerate(top4):
            x = 36 + (i % 2) * (bw + 24)
            yy = y + (i // 2) * 150
            head = f"{i + 1}. {datetime.fromisoformat(e['day']):%a %-d %b}: {er(e, 'killed')} killed" + (f", {er(e, 'wounded')} hurt" if e["wounded"] else "")   # the event's own day
            o.append(f'<rect x="{x}" y="{yy}" width="{bw:.1f}" height="26" fill="#1F4E9A"/>')
            g, _ = ep_fit(x + 8, yy + 3, bw - 16, 20, head, 16, 800, "#FFFFFF", maxlines=1)
            o.append(g)
            g, _ = ep_fit(x + 4, yy + 34, bw - 10, 100, e["headline"], 16, 400, EP_INK, maxlines=4)
            o.append(g)
        cx, cy, cw, ch = 60, y + 300, EP_W - 300, 400
        top = max(3, max(d["killed"] for d in days))
        o.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" fill="#F3F4F6"/>')
        step = cw / (len(days) - 1)
        pts = []
        for i, d in enumerate(days):
            x = cx + i * step
            o.append(f'<line x1="{x:.1f}" y1="{cy}" x2="{x:.1f}" y2="{cy + ch}" stroke="#FFFFFF" stroke-width="2"/>' + ep_tx(x, cy + ch + 24, D.lab(d["day"]), 14, 700, EP_INK, "middle", EP_GN))
            if i < len(running) and running[i] is None and not d["events"]:
                o.append(f'<rect x="{max(cx, x - step / 2):.1f}" y="{cy}" width="{step if 0 < i < len(days) - 1 else step / 2:.1f}" height="{ch}" fill="#D9DCE1"/>')
                continue
            pts.append((x, cy + ch - ch * .9 * d["killed"] / top, d))
        idle = [i for i, r in enumerate(running[:len(days)]) if r is None and not days[i]["events"]]
        if idle:
            first = idle[0]
            o.append(ep_tx(cx + first * step + 4, cy + 20, "not running", 13, 700, EP_MUTED, font=EP_GN))
        if len(pts) > 1:
            pl = " ".join(f"{x:.1f},{y_:.1f}" for x, y_, _ in pts)
            o.append(f'<polyline points="{pl}" fill="none" stroke="#B71C1C" stroke-width="12" stroke-linejoin="round" stroke-linecap="round"/>'
                     f'<polyline points="{pl}" fill="none" stroke="#E53935" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"/>')
        for x, y_, d in pts:
            o.append(ep_tx(x + 10, y_ - 16, toll_range(d["killed"], d.get("killed_hi", d["killed"])), 17, 800, EP_INK, font=EP_GN))
        for i, e in enumerate(top4):
            k = next((j for j, d in enumerate(days) if d["day"] == e["day"]), None)
            p = next((p for p in pts if p[2]["day"] == e["day"]), None)
            if k is None or not p:
                continue
            same = sum(1 for e2 in top4[:i] if e2["day"] == e["day"])
            o.append(f'<circle cx="{p[0]:.1f}" cy="{p[1] + 30 + 34 * same:.1f}" r="15" fill="#E53935" stroke="#FFFFFF" stroke-width="3"/>'
                     + ep_tx(p[0], p[1] + 35 + 34 * same, str(i + 1), 15, 800, "#FFFFFF", "middle", EP_GN))
        o.append(ep_tx(cx, cy - 12, f"KILLED, AS REPORTED, BY {'WEEK' if D.month else 'DAY'}", 15, 800, EP_INK, font=EP_GN))
        bx = EP_W - 120
        bub = []
        for x in cas[:1]:
            claim = "claim" in (x.get("label") or "").lower()
            bub.append((f"{x['value']:,}", x["label"] + ("" if claim else f" ({((x.get('cites') or [{}])[0]).get('publisher', '')})"), "#00897B", 80))
        bub.append((rk, f"killed {D.this}, as reported, each incident once", "#F9A825", 66))
        if tot_w:
            bub.append((rw, f"hurt {D.this}, as reported, each incident once", "#1E88E5", 60))
        for k, (v, lab, col, r) in enumerate(bub[:3]):
            by = cy + [80, 250, 380][k]
            vs = 20 if len(v) > 4 else 30
            ls_ = ep_wrap(lab, 12, r * 1.45, .52)[:3]
            top_ = by - (vs + len(ls_) * 14) / 2 + vs * .8
            o.append(f'<circle cx="{bx}" cy="{by}" r="{r}" fill="{col}"/>' + ep_tx(bx, top_, v, vs, 800, "#FFFFFF", "middle", EP_GN))
            o.append("".join(ep_tx(bx, top_ + 18 + j * 14, l_, 12, 600, "#FFFFFF", "middle", EP_GN) for j, l_ in enumerate(ls_)))
        g, _ = ep_fit(cx, cy + ch + 40, EP_W - 72 - 24, 40, "Each count read again from its own reports when the edition was built. Reports of one incident are counted once, "
                      "their differing counts shown as a range; a report that may copy another adds only to the top of the range. A running total is left out.",
                      13, 400, EP_MUTED, maxlines=2)
        o.append(g)
        return "".join(o)
    src = []
    for e in T_.get("events") or []:
        src.append((f"{datetime.fromisoformat(e['day']):%a %-d %b}", f"{er(e, 'killed')} killed, {er(e, 'wounded')} hurt: “{e['headline']}” ({e['read']} reports read)",
                    urlparse(e["url"]).netloc.replace("www.", "") or "report", e["url"]))
        src += [(f"  same incident", f"{a['killed']} killed, {a['wounded']} hurt: “{a['headline']}”", urlparse(a["url"]).netloc.replace("www.", "") or "report", a["url"])
                for a in e.get("also") or []]
        src += [(f"  possible copy", f"{a['killed']} killed, {a['wounded']} hurt: “{a['headline']}” (top of range only)", urlparse(a["url"]).netloc.replace("www.", "") or "report", a["url"])
                for a in e.get("copies") or []]
    src += [(x["label"], f"{x['value']:,}", ((x.get("cites") or [{}])[0]).get("publisher", ""), ((x.get("cites") or [{}])[0]).get("url", "")) for x in cas]
    src += [(f"Left out: {x['headline'][:80]}", x["why"], urlparse(x.get("url") or "").netloc.replace("www.", ""), x.get("url", "")) for x in T_.get("left_out") or []]
    deck = f"{rk} killed and {rw} hurt in the {D.period}'s reports Piquet read, {D.span}, each incident counted once"
    return ep_frame_wide(D, f"{D.name}: the toll {D.this}", deck, body, "Piquet's events, each linked in the table" + ("; " + "; ".join(
        ((x.get("cites") or [{}])[0]).get("publisher", "") for x in cas[:1]) if cas else "")), src


# ================================================================ set 7: cost and support
def ep_money(s):
    """[US$ bn] in a figure's text: "$16.8 bn to $18.7 bn" -> [16.8, 18.7]; "$900 m" -> [0.9]."""
    out = []
    for v, u in re.findall(r"\$([\d.,]+)\s*(bn|m|million|billion)?", s or ""):
        x = float(v.replace(",", ""))
        out.append(x / 1000 if u in ("m", "million") else x)
    return out


def ep_recent(x):
    """A spending item still recent enough to stand for now: as it was kept, or by its year for an older snapshot."""
    if "recent" in x:
        return bool(x["recent"])
    try:
        return int(x.get("sub") or 0) >= datetime.now(TZ).year - 3
    except ValueError:
        return False


def ep_cost_rows(D):
    """{side: {"cost": (low, high) bn, "spend": (before bn, now bn, year, before year, basis) in constant dollars,
    "cur": (bn, year) in current dollars, "gdp": (before text, now text, value, before year, year), "tiv": TIV m}} for the
    two actors. A spending figure older than three years is left out: it is history, not what a side spends now."""
    P = D.parts
    out = {}
    for s in (P.get("costs") or {}).get("sides") or []:
        v = ep_money(s.get("text"))
        if v:
            out.setdefault(s["label"], {})["cost"] = (v[0], v[-1])
    for x in P.get("spending") or []:
        c, _, kind = x["label"].partition(": ")
        inner = x.get("inner") or {}
        if not ep_recent(x):
            out.setdefault(c, {}).setdefault("stale", {})[x["measure"]] = x.get("sub", "")
            continue
        if x["measure"] == "usd_const":
            out.setdefault(c, {})["spend"] = (inner.get("value", 0) / 1000 if inner else None, x["value"] / 1000, x.get("sub", ""), inner.get("label", ""),
                                              x.get("basis") or "constant")
        elif x["measure"] == "usd_cur":
            out.setdefault(c, {})["cur"] = (x["value"] / 1000, x.get("sub", ""))
        elif x["measure"] == "gdp_share":
            out.setdefault(c, {})["gdp"] = (inner.get("text", ""), x["text"], x["value"], inner.get("label", ""), x.get("sub", ""))
    for c, a in D.arms.items():
        out.setdefault(c, {})["tiv"] = sum(v for _, v, _ in a["items"])
    actors = [c for c, _ in D.actors if c in out] or list(out)
    return {c: out[c] for c in actors[:2]}


def ep_sources_cost(D):
    P = D.parts
    rows = []
    # A priced total is Piquet's own estimate (Oryx's confirmed losses, each priced from its list), never corroborated by
    # the sources of a unit price; those are listed as what they are.
    for s in (P.get("costs") or {}).get("sides") or []:
        rows.append((f"Equipment lost, priced: {s['label']}", f"{s['text']} (Piquet estimate: Oryx losses priced item by item; each item in the War Room's cost log)",
                     "Piquet's war costs", ""))
        for ci in [c for c in s.get("cites") or [] if c.get("title") == "Price list source"][:2]:
            # The row carries the price itself (the item and what one costs, as the list gives it), never the source's
            # name in its place; a source with no price held is left out.
            if not ci.get("says"):
                continue
            rows.append((f"A unit price used, {s['label']} (one item's price, not the total)", ci["says"], ci.get("publisher", ""), ci.get("url", "")))
    for x in P.get("spending") or []:
        if not ep_recent(x):
            continue
        ci = (x.get("cites") or [{}])[0]
        rows.append((x["label"], x["text"] + (f" ({x['sub']})" if x.get("sub") else ""), ci.get("publisher", ""), ci.get("url", "")))
    for d in (P.get("costs") or {}).get("damage") or []:
        ci = (d.get("cites") or [{}])[0]
        rows.append((d["label"], f"{d['text']}, {d.get('sub', '')}", ci.get("publisher", ""), ci.get("url", "")))
    if D.donors:
        c, items, tot = D.donors
        rows.append((f"Aid to {c}, all donors", f"${tot[0]:g} bn committed, ${tot[1]:g} bn allocated", "Kiel Institute, Ukraine Support Tracker", items[0][3] if items else ""))
    return rows


def ep_money_row(label, a, b, a_old=None, b_old=None):
    """One ledger row from two sides' (value, text, year): the year in the label when both share it, beside each figure
    when they differ, "no figure since" a side whose last figure is history. None when neither side has a recent one."""
    if not a and not b:
        return None
    if a and b and a[2] == b[2]:
        head = label.replace(" (", f" {a[2]} (", 1) if " (" in label else f"{label}, {a[2]}"
        return head, a[0], b[0], a[1], b[1]

    def one(x, old):
        if x:
            return x[0], f"{x[1]} ({x[2]})" if x[2] else x[1]
        return 0, f"no figure since {old}" if old else "no recent figure"
    (va, ta), (vb, tb) = one(a, a_old), one(b, b_old)
    return label, va, vb, ta, tb


def ep_ratio(a, b):
    """One row's two figures as a ratio, the larger side first in its own column: "3.6 : 1" or "1 : 4.8"; a dash
    when either side has no figure."""
    if not a or not b:
        return "–"
    r = a / b if a >= b else b / a
    t = f"{r:.1f}" if r < 10 else f"{r:,.0f}"
    return f"{t} : 1" if a >= b else f"1 : {t}"


def lay_ledger(D, no):
    """The two sides figure by figure: one table, a row per figure with both sides, a ratio, and the
    source and its date; the larger figure bold. No flags, no bars meeting at a centre."""
    C = ep_cost_rows(D)
    if len(C) < 2:
        raise EncSkip("Costs or spending for fewer than two actors.")
    ca, cb = list(C)
    A, B = C[ca], C[cb]
    L = ep_losses(D)
    la, lb = L.get(ca) or {}, L.get(cb) or {}
    asof = f"{D.figs_asof.day} {D.figs_asof:%b %Y}"
    both = sorted((k for k in la if k in lb), key=lambda k: -(la[k][0] + lb[k][0]))[:4]
    loss = [(k[0] + k[1:].lower(), la[k][0], lb[k][0], f"{la[k][0]:,}", f"{lb[k][0]:,}", f"Oryx, to {asof}") for k in both]
    money = []
    if "cost" in A and "cost" in B:
        money.append(("Equipment lost, priced (US$ bn, high estimate)", A["cost"][1], B["cost"][1], f"${A['cost'][1]:.1f} bn", f"${B['cost'][1]:.1f} bn", f"Piquet war costs, to {asof}"))

    def spent(S):
        # (value, text, year): current dollars as SIPRI publishes them; an older snapshot's constant dollars otherwise
        if "cur" in S:
            return S["cur"][0], f"${S['cur'][0]:.1f} bn", S["cur"][1]
        if "spend" in S:
            return S["spend"][1], f"${S['spend'][1]:.1f} bn", S["spend"][2]
        return None
    basis = "current" if "cur" in A or "cur" in B else (A.get("spend") or B.get("spend") or ("",) * 4 + ("constant",))[4]
    row = ep_money_row(f"Military expenditure ({basis} US$ bn, SIPRI)", spent(A), spent(B), A.get("stale", {}).get("usd_cur") or A.get("stale", {}).get("usd_const"),
                       B.get("stale", {}).get("usd_cur") or B.get("stale", {}).get("usd_const"))
    if row:
        money.append(row + ("SIPRI Military Expenditure Database",))
    gd = lambda S: (S["gdp"][2], S["gdp"][1], S["gdp"][4]) if "gdp" in S else None
    row = ep_money_row("Military expenditure, share of GDP", gd(A), gd(B), A.get("stale", {}).get("gdp_share"), B.get("stale", {}).get("gdp_share"))
    if row:
        money.append(row + ("SIPRI Military Expenditure Database",))
    if "tiv" in A and "tiv" in B:
        money.append(("Major arms received (TIV m)", A["tiv"], B["tiv"], ep_tiv(A["tiv"]), ep_tiv(B["tiv"]), "SIPRI Arms Transfers Database"))
    if len(loss) + len(money) < 2:
        raise EncSkip("Fewer than two figures both sides share.")
    XA, XB, XR, XS = 500, 612, 700, 718           # right edges of the two sides and the ratio; the source column's left

    def body(y):
        o = []
        g, _ = ep_fit(36, y + 2, EP_W - 72, 22, "Each row is one figure for both sides, with its source and date.", 15, 400, EP_MUTED, maxlines=1)
        o.append(g)
        hy = y + 56
        o.append(ep_tx(36, hy, "FIGURE", 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing=".8"'))
        for right, name in ((XA, ca), (XB, cb)):
            g, _ = ep_fit(right - 104, hy - 11.4, 104, 18, name.upper(), 12, 800, EP_MUTED, "end", maxlines=1)
            o.append(g)
        o += [ep_tx(XR, hy, "RATIO", 12, 800, EP_MUTED, "end", EP_GN, extra='letter-spacing=".8"'),
              ep_tx(XS, hy, "SOURCE, AS OF", 12, 800, EP_MUTED, font=EP_GN, extra='letter-spacing=".8"'),
              f'<line x1="36" y1="{hy + 10}" x2="{EP_W - 36}" y2="{hy + 10}" stroke="{EP_INK}" stroke-width="1.5"/>']
        yy = hy + 12
        for head, rows in (("LOST, CONFIRMED BY PHOTO OR VIDEO", loss), ("MONEY AND ARMS", money)):
            if not rows:
                continue
            o.append(ep_tx(36, yy + 26, head, 12, 800, EP_ACC, font=EP_GN, extra='letter-spacing="1"'))
            yy += 36
            for lab, a, b, ta, tb, src in rows:
                g, _ = ep_fit(36, yy + 8, XA - 110 - 36 - 12, 40, lab, 15, 400, EP_INK, maxlines=2)
                o.append(g)
                # Each value kept inside its own column, wrapped onto two lines and smaller when long ("no figure
                # since 2021" ran into the next column, 2026-11-22); a missing figure in grey, never a zero.
                for right, t_, v_, big in ((XA, ta, a, a and a >= b), (XB, tb, b, b and b > a)):
                    g, _ = ep_fit(right - 104, yy + 8, 100, 40, t_, 16, 800 if big else 400, EP_INK if v_ else EP_MUTED, "end", maxlines=2, font=EP_GN, valign="middle")
                    o.append(g)
                o.append(ep_tx(XR, yy + 27, ep_ratio(a, b), 15, 400, EP_INK, "end", EP_GN))
                g, _ = ep_fit(XS, yy + 10, EP_W - 36 - XS, 34, src, 12, 400, EP_MUTED, maxlines=2)
                o += [g, f'<line x1="36" y1="{yy + 54}" x2="{EP_W - 36}" y2="{yy + 54}" stroke="{EP_LINE}"/>']
                yy += 56
        o.append(f'<line x1="36" y1="{yy}" x2="{EP_W - 36}" y2="{yy}" stroke="{EP_INK}" stroke-width="1.5"/>')
        g, _ = ep_fit(36, yy + 12, EP_W - 72, 60, "The larger figure in each row is bold. A ratio compares one row only."
                      + (" Oryx counts only losses confirmed by a photo or video, so its totals are a floor." if loss else ""), 13, 400, EP_MUTED, maxlines=3)
        o.append(g)
        return "".join(o)
    src = ep_sources_cost(D) + [(f"{c}: {k}, lost to date", f"{v:,}", "Oryx", u) for c, ls in ((ca, la), (cb, lb)) for k, (v, u) in ls.items() if k in both]
    return ep_frame_house(D, f"{ca} and {cb}, figure by figure", body, "Oryx; Piquet's war costs (priced losses); SIPRI Military Expenditure and Arms Transfers databases.", no), src


def lay_cost_bars(D, no):
    """Bars and big figure: what the war has cost each side in equipment, the damage figure large, spending before the
    war and now, and the aid given."""
    C = ep_cost_rows(D)
    sides = [(c, x["cost"]) for c, x in C.items() if "cost" in x]
    spend = [(c, x["spend"], x.get("gdp")) for c, x in C.items() if "spend" in x and x["spend"][0] is not None]
    dmg = ((D.parts.get("costs") or {}).get("damage") or [None])[0]
    if not sides and len(spend) < 2:
        raise EncSkip("No costs, and spending for fewer than two actors.")

    def body(y):
        o = []
        if sides:
            o += [ep_tx(36, y + 12, "WHAT THE WAR HAS COST EACH SIDE IN EQUIPMENT", 18, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'),
                  ep_tx(36, y + 34, "Losses and munitions priced from Piquet's price list, low to high estimate.", 14, 400, EP_MUTED)]
            y += 56
            hmax = max(hi for _, (lo, hi) in sides) or 1
            for i, (c, (lo, hi)) in enumerate(sides[:2]):
                yy = y + i * 56
                sc = (EP_W - 72 - 330) / hmax
                col = D.color(c)
                o.append(ep_flag(c, 36, yy + 6, 33, 22) + ep_tx(80, yy + 24, c, 16, 700, EP_INK))
                o.append(f'<rect x="200" y="{yy + 4}" width="{lo * sc:.1f}" height="28" fill="{col}"/><rect x="{200 + lo * sc:.1f}" y="{yy + 4}" width="{(hi - lo) * sc:.1f}" height="28" fill="{col}" opacity=".35"/>')
                o.append(ep_tx(210 + hi * sc, yy + 24, f"${lo:.1f} bn to ${hi:.1f} bn", 17, 800, EP_INK))
            y += len(sides[:2]) * 56 + 18
        if dmg:
            o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="118" fill="{EP_PANEL}"/>')
            o.append(ep_tx(56, y + 74, dmg["text"], 62, 800, EP_ALERT, font=EP_HF))
            pub = ((dmg.get("cites") or [{}])[0]).get("publisher", "").split(",")[0]
            g, _ = ep_fit(370, y + 16, EP_W - 430, 90, f"{dmg['label'].replace(': ', ', ')}, {dmg.get('sub', '')}: {pub}.", 16, 400, EP_INK, maxlines=4, valign="middle", font=EP_BF)
            o.append(g)
            y += 150
        if spend:
            o += [ep_tx(36, y + 12, "MILITARY SPENDING, BEFORE THE WAR AND NOW", 18, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'),
                  ep_tx(36, y + 34, f"SIPRI, {spend[0][1][4] if len(spend[0][1]) > 4 else 'constant'} US$, so the years compare; share of GDP beside it", 14, 400, EP_MUTED)]
            y += 56
            smax = max(s[1] for _, s, _ in spend) or 1
            for i, (c, (b, a, yr, yr0, *_), gdp) in enumerate(spend[:2]):
                yy = y + i * 92
                sc = (EP_W - 72 - 470) / smax
                col = D.color(c)
                o.append(ep_flag(c, 36, yy + 10, 33, 22) + ep_tx(80, yy + 28, c, 16, 700, EP_INK))
                o.append(f'<rect x="200" y="{yy}" width="{b * sc:.1f}" height="20" fill="{EP_MUTED}" opacity=".35"/>' + ep_tx(208 + b * sc, yy + 15, f"{yr0}: ${b:.1f} bn", 13, 400, EP_MUTED))
                o.append(f'<rect x="200" y="{yy + 26}" width="{a * sc:.1f}" height="26" fill="{col}"/>' + ep_tx(208 + a * sc, yy + 46, f"{yr}: ${a:.1f} bn", 17, 800, EP_INK))
                if gdp:
                    o.append(ep_tx(EP_W - 36, yy + 30, gdp[1], 34, 800, EP_ALERT if gdp[2] > 20 else EP_INK, "end", EP_HF))
                    o.append(ep_tx(EP_W - 36, yy + 50, f"of GDP ({gdp[3]}: {gdp[0]})", 12.5, 400, EP_MUTED, "end"))
            y += len(spend[:2]) * 92 + 26
        if D.donors and y + 110 < EP_H - 80:
            c, items, tot = D.donors
            o.append(ep_tx(36, y + 12, f"AID TO {c.upper()}", 18, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'))
            col = D.color(c)
            o.append(f'<rect x="36" y="{y + 30}" width="{EP_W - 72}" height="40" fill="{col}" opacity=".25"/><rect x="36" y="{y + 30}" width="{(EP_W - 72) * tot[1] / tot[0]:.1f}" height="40" fill="{col}"/>')
            o.append(ep_tx(50, y + 57, f"${tot[1]:g} bn allocated", 18, 800, "#FFFFFF"))
            o.append(ep_tx(EP_W - 50, y + 57, f"of ${tot[0]:g} bn committed", 16, 700, EP_INK, "end"))
            g, _ = ep_fit(36, y + 80, EP_W - 72, 36, "All donors, Kiel Institute. The weekly edition shows what changed this week; the monthly one, the month's new pledges and deliveries.", 13.5, 400, EP_MUTED, maxlines=2, font=EP_BF)
            o.append(g)
        return "".join(o)
    names = " and ".join(c for c in C) or D.name
    return ep_frame_agency(D, f"{names}: cost and support", "What the war has cost, what each side spends on its forces, and what it has been given.", body,
                           "Piquet's war costs (Oryx losses and reported strikes, priced); World Bank; SIPRI Military Expenditure Database; Kiel Institute, Ukraine Support Tracker.", no), ep_sources_cost(D)


# ---------------------------------------------------------------- close encounters
def ec_page_on(D, key):
    """Whether the editor keeps this encounter page in PROSE (the Close encounters card on the PROSE page)."""
    from piquet.encounters import ec_prose_page  # imported when called: defined later
    return ec_prose_page("taiwan" if D.tid == "taiwan-scs" and key in ("week", "bysea") else key)


def lay_encounters(D, no):
    """Close encounters, the week: every encounter numbered on a large map and told in full in the dated log (Taiwan's
    theater: the strait's map, the log beside it and the year of days). Drawn by piquet/ecpages.py."""
    if not ec_page_on(D, "week"):
        raise EncSkip("Left out of PROSE on the PROSE page (Close encounters).")
    from piquet.ecpages import lay_ec_week, lay_tw_week  # imported when called: defined later
    return (lay_tw_week if D.tid == "taiwan-scs" else lay_ec_week)(D, no)


def lay_encounters_by(D, no):
    """Close encounters, the second page: by sea and by pair with the log's overflow (Taiwan's theater: every day since
    the daily reports began)."""
    if not ec_page_on(D, "bysea"):
        raise EncSkip("Left out of PROSE on the PROSE page (Close encounters).")
    from piquet.ecpages import lay_ec_by, lay_tw_days  # imported when called: defined later
    return (lay_tw_days if D.tid == "taiwan-scs" else lay_ec_by)(D, no)


# ================================================================ encyclopedia pages: the sets, rotation, the check, the store
# Each page key (ENC_PAGES) and the layouts picked for it, in the order they take turns.
EP_SETS = {
    "numbers": [("cards", "Briefing cards", lay_cards), ("strait", "Map and numbers", lay_strait), ("big", "Big numbers", lay_big)],
    "actors": [("pins", "Map with numbered pins", lay_arms_pins), ("bars", "Actors and bars", lay_actors_bars)],
    "road": [("opening", "Opening map and timeline", lay_road_opening)],
    "forces": [("waffles", "Waffles", lay_waffles), ("icons", "Icon rows with map", lay_icon_rows)],
    "encounters": [("ecweek", "The week, told in full", lay_encounters)],
    "encounters2": [("ecby", "By sea and by pair", lay_encounters_by)],
    "equipment": [("size", "Drawn to size", lay_drawn_to_size)],
    "map": [("callmap", "Theater callout map", lay_theater_callouts), ("arrows", "Strikes and arrows", lay_strike_arrows), ("callouts", "Callout map", lay_callout_map)],
    "sites": [("sitemap", "Sites struck", lay_sites_struck)],
    "twin": [("twinmap", "The week and the last 48 hours", lay_twin_48h)],
    "toll": [("line", "Pinned line and bubbles", lay_toll)],
    "cost": [("ledger", "Figure by figure", lay_ledger), ("bars", "Bars and big figure", lay_cost_bars)],
}


EP_LEADS = ("callmap",)


# ---------------------------------------------------------------- pictures
# A story's own picture beside the story a page names, never as decoration. Held pictures only: nothing is downloaded
# when an edition is built or drawn. Each one carries its credit (the outlet and the photo credit the page gave), its
# source (the article) and its licence status; a picture missing any of the three is not placed, and the layout check
# fails a page that carries one. With no picture, or with pictures off for the build, the slot is not there and the page
# draws as it did before. Text never gives way to a picture (text-never-tiny): the slot is left out first.
EP_PIC_W = 600                       # px wide a picture is scaled to before it goes into a page
EP_PIC_Q = 0.74
EP_PIC_LIC = {"news": "© the publisher; shown for personal use",
              "open": "Openly licensed (Wikimedia Commons)",
              "pd": "Public domain (U.S. government work)"}
EP_PIC_ATTRS = ("data-pic-credit", "data-pic-src", "data-pic-lic")
EP_PIC_CREDIT_RX = re.compile(r"photo|credit|courtesy|getty|reuters|afp|\bap\b|\bepa\b|images|shutterstock|pool|/", re.I)


def ep_pic_ref(img, page_url, outlet, credit="", lic="news"):
    """A picture as a page takes it: {img, url, credit, lic}, or None when it is not held, has no source or no credit.
    The credit is the outlet, with the photo credit its page gave when Piquet kept one."""
    outlet, credit = clean(str(outlet or ""))[:60], clean(str(credit or ""))[:90]
    credit = credit.strip(" ()[]")
    if not EP_PIC_CREDIT_RX.search(credit):
        credit = ""                  # a caption fragment caught as a credit (e.g. "(APEC)") is not one: the outlet alone
    if not (img and page_url and outlet) or lic not in EP_PIC_LIC or not pic_held(img):
        return None
    full = outlet if not credit or credit.lower() in outlet.lower() else f"{outlet} · {credit}"
    return {"img": img, "url": page_url, "credit": full, "lic": lic}


def ep_pic_map(urls, credits=None, n=99):
    """{article url: picture} for the held pictures of these articles, in their order, one each and never the same
    picture twice, at most n. credits: {article url: photo credit} where the page gave one (a trace keeps them)."""
    from piquet.reports import image_data  # imported when called: defined later
    urls = [u for u in dict.fromkeys(urls or []) if u][:80]
    if not urls or n <= 0:
        return {}
    rows = {u: (im, src) for u, im, src in db().execute(f"SELECT url, image, source FROM articles WHERE url IN ({','.join('?' * len(urls))})", urls)}
    out, seen = {}, set()
    for u in urls:
        im, src = rows.get(u) or (None, None)
        ref = ep_pic_ref(im, u, src, (credits or {}).get(u, ""))
        d = image_data(im, fetch=False) if ref else ""
        if not d:
            continue
        h = hashlib.sha1(d.encode()).hexdigest()[:16]
        if h in seen:
            continue
        seen.add(h)
        out[u] = ref
        if len(out) >= n:
            break
    return out


def ep_pics_for(urls, n=1, credits=None):
    """Up to n held pictures for these article addresses, best (first) first."""
    return list(ep_pic_map(urls, credits, n).values())


def ep_pics_on(D):
    """Whether this page places pictures: the edition's own choice (enc_pictures)."""
    return enc_pictures(getattr(D, "ed", None) or {})


def ep_event_strip(D, y, bottom, events, label="MOST REPORTED"):
    """Up to three of the week's stories side by side, each with its own held picture, its day and its headline.
    events: [{url, headline, day}]. Only stories with a picture; with none, or without room (bottom - y < 250), it is
    not drawn. Returns (svg, height, pictures placed)."""
    if not ep_pics_on(D) or bottom - y < 250:
        return "", 0, []
    pics = ep_pic_map([e.get("url") for e in events or []], n=3)
    evs = [e for e in events or [] if e.get("url") in pics][:3]
    if not evs:
        return "", 0, []
    n = len(evs)
    gap = 18
    cw = (EP_W - 72 - gap * (n - 1)) / n
    ph = min(150, cw * .58)
    o = [ep_tx(36, y + 14, label, 13, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="2"')]
    y0 = y + 28
    placed = []
    for i, e in enumerate(evs):
        x = 36 + i * (cw + gap)
        svg, h = ep_pic(x, y0, cw, ph, pics[e["url"]])
        if not svg:
            continue
        placed.append(pics[e["url"]])
        o.append(svg)
        if e.get("day"):
            o.append(ep_tx(x, y0 + h + 14, str(e["day"]).upper(), 11.5, 800, EP_MUTED, font=EP_GN, extra='letter-spacing="1"'))
        g, _ = ep_fit(x, y0 + h + 20, cw, min(60, bottom - (y0 + h + 20)), e.get("headline") or "", 14, 700, EP_INK, maxlines=3)
        o.append(g)
    if not placed:
        return "", 0, []
    return "".join(o), min(bottom - y, 28 + ph + 18 + 20 + 60), placed


def ep_pic_uri(ref):
    """The picture as a data: URI, scaled to EP_PIC_W (kept beside the original so it is scaled once), or ""."""
    from piquet.reports import image_data  # imported when called: defined later
    d = image_data(ref["img"], fetch=False)
    if not d:
        return ""
    small = os.path.join(PIC_DIR, hashlib.sha1(ref["img"].encode()).hexdigest()[:24] + f"-w{EP_PIC_W}.jpg")
    if os.path.exists(small):
        with open(small, "rb") as f:
            return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode("ascii")
    head, b64 = d.split(",", 1)
    raw = base64.b64decode(b64)
    wh = img_size(raw)
    if wh and wh[0] > EP_PIC_W:
        got = redraw_jpeg(raw, head[5:].split(";")[0], EP_PIC_W, EP_PIC_Q)
        if got and got[:3] == b"\xff\xd8\xff" and len(got) < len(raw):
            try:
                with open(small, "wb") as f:
                    f.write(got)
            except OSError:
                pass
            return "data:image/jpeg;base64," + base64.b64encode(got).decode("ascii")
    return d


def ep_pic(x, y, w, h, ref, credit_size=11):
    """A picture slot: the picture cropped to fill (x, y, w, h), its credit under it. Returns (svg, height used with the
    credit), or ("", 0) when the picture cannot be placed: not held any more, or missing its credit, source or licence."""
    if not ref or not all(ref.get(k) for k in ("img", "url", "credit", "lic")) or ref["lic"] not in EP_PIC_LIC:
        return "", 0
    uri = ep_pic_uri(ref)
    if not uri:
        return "", 0
    _Ck.ids += 1
    cid = f"{_Ck.pre}pc{_Ck.ids}"
    _Ck.pics.append((x, y, x + w, y + h))
    attrs = f'data-pic-credit="{ep_e(ref["credit"])}" data-pic-src="{ep_e(ref["url"])}" data-pic-lic="{ep_e(ep_pic_lic(ref))}"'
    o = (f'<clipPath id="{cid}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="4"/></clipPath>'
         f'<image class="pic" href="{uri}" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" preserveAspectRatio="xMidYMid slice" '
         f'clip-path="url(#{cid})" {attrs}><title>{ep_e("Picture: " + ref["credit"])}</title></image>')
    cap = f"Picture: {ref['credit']}"
    per = max(8, int(w / (credit_size * .6)))
    o += ep_tx(x, y + h + credit_size + 3, cap if len(cap) <= per else cap[:per - 1] + "…", credit_size, 600, EP_MUTED, font=EP_GN)
    return o, h + credit_size + 7


def ep_pic_lic(ref):
    """The licence a picture is shown under, in words: its own (a Commons file's) or the kind's."""
    return (f"{ref['lic_name']} ({EP_PIC_LIC[ref['lic']].split(' (')[0]})" if ref.get("lic_name") else EP_PIC_LIC[ref["lic"]])


def ep_pic_rows(refs):
    """The figures-and-sources rows for the pictures a page placed."""
    return [("Picture", f"{r['credit']} ({ep_pic_lic(r)})", r["credit"].split(" · ")[0], r["url"]) for r in refs or []]


def ep_check_pics(svg):
    """Pictures without their credit, source or licence, and text drawn over a picture. [] when clean."""
    bad = []
    for m in re.finditer(r'<image\b[^>]*\bclass="pic"[^>]*>', svg):
        tag = m.group(0)
        for a in EP_PIC_ATTRS:
            v = re.search(a + r'="([^"]*)"', tag)
            if not v or not v.group(1).strip():
                bad.append(f"a picture has no {a[9:]}")
    for px0, py0, px1, py1 in _Ck.pics:
        for x0, y0, x1, y1, s in _Ck.boxes:
            if s.strip() and min(x1, px1) - max(x0, px0) > 3 and min(y1, py1) - max(y0, py0) > 3:
                bad.append(f'"{s[:30]}" lies on a picture')
                break
    return bad


def ep_check(svg):
    """The layout check: text on text, or text past the page, from each text's estimated box; and pictures without
    their credit, source or licence, or under text. [] when clean."""
    bad = ep_check_pics(svg)
    bs = [b for b in _Ck.boxes if b[4].strip()]
    for x0, y0, x1, y1, s in bs:
        if x0 < -2 or y0 < -2 or x1 > EP_W + 2 or y1 > EP_H + 2:
            bad.append(f'"{s[:40]}" runs off the page')
    for i in range(len(bs)):
        a = bs[i]
        for j in range(i + 1, len(bs)):
            c = bs[j]
            ix, iy = min(a[2], c[2]) - max(a[0], c[0]), min(a[3], c[3]) - max(a[1], c[1])
            if ix > 3 and iy > 3 and ix * iy > .3 * min((a[2] - a[0]) * (a[3] - a[1]), (c[2] - c[0]) * (c[3] - c[1])):
                bad.append(f'"{a[4][:30]}" lies on "{c[4][:30]}"')
    return bad[:6]


def ep_order(key, week):
    """A set's layouts in the order they take their turn this week."""
    opts = EP_SETS.get(key) or []
    if not opts:
        return []
    lead = [o for o in opts if o[0] in EP_LEADS]     # the theater map layouts go first whenever their data is there
    rest = [o for o in opts if o[0] not in EP_LEADS]
    if not rest:
        return lead
    k = week % len(rest)
    return lead + rest[k:] + rest[:k]


def ep_draw_page(D, key, no):
    """(layout id, layout name, svg, sources, why): the first layout in this week's turn that has its data and passes
    the layout check; svg is None, with why, when none does. A sparse week's cost or toll page is folded into the actors
    or numbers page drawn before it, when it fits there (EP_GUESTS), and then is not drawn on its own."""
    whys = []
    absorbed = D.__dict__.setdefault("absorbed", {})
    if key in absorbed:
        return "", "", None, [], f"Shown on {absorbed[key]} this week."
    _Ck.foot = EP_NOT_ADDITIVE if D.ed.get("scope") == "command" and key in EP_COUNT_PAGES else ""
    try:
        out = ep_draw_first(D, key, no, whys)
        for guest, (host, title, sparse, draw) in EP_GUESTS.items():
            if host == key and out[2] and D.ed.get("scope") != "command" and not D.ed.get("scope") and sparse(D):
                svg, src = ep_fold_in(out[2], draw, D)
                if svg:
                    absorbed[guest] = title
                    out = (out[0], out[1], svg, list(out[3]) + list(src), out[4])
        return out
    finally:
        _Ck.foot = ""


# ---------------------------------------------------------------- a sparse page folded into another
# In a week with only spending figures, the cost page's spending bars go at the foot of the actors
# page; in a week with fewer than three deadly incidents, the toll goes at the foot of the numbers page. Only when the
# section fits in the room the host page leaves; otherwise the page is drawn on its own as before.
def ep_free_top(svg):
    """The lowest point the drawn body reaches (text boxes, and boxes, lines and images with plain coordinates), so a
    section can go under it."""
    low = max([b[3] for b in _Ck.boxes if b[1] < EP_H - 90] + [140])
    for m in re.finditer(r'<(rect|image)\b([^>]*)>', svg):
        a = m.group(2)
        y, h = re.search(r'\by="(-?[\d.]+)"', a), re.search(r'\bheight="([\d.]+)"', a)
        if y and h and float(h.group(1)) < EP_H - 20 and float(y.group(1)) < EP_H - 90:
            low = max(low, float(y.group(1)) + float(h.group(1)))
    for m in re.finditer(r'<line\b[^>]*\by1="([\d.]+)"[^>]*\by2="([\d.]+)"', svg):
        if max(float(m.group(1)), float(m.group(2))) < EP_H - 90:
            low = max(low, float(m.group(1)), float(m.group(2)))
    return low


def ep_fold_in(svg, draw, D):
    """(svg, sources) with the section drawn under the host's body when it fits and passes the layout check, else ("", [])."""
    top = ep_free_top(svg) + 26
    keep = list(_Ck.boxes)
    part, h, src = draw(D, top)
    if not part or top + h > EP_H - 84:
        _Ck.boxes[:] = keep
        return "", []
    # Before the page's own closing tag: the page holds small svgs of its own (the flags), each with its own.
    at = svg.rfind("</svg>")
    out = (svg[:at] + f'<line x1="36" y1="{top - 12:.1f}" x2="{EP_W - 36}" y2="{top - 12:.1f}" stroke="{EP_LINE}" stroke-width="1"/>' + part + svg[at:]) if at > 0 else ""
    if not out or ep_check(out):
        _Ck.boxes[:] = keep
        return "", []
    return out, src


def ep_cost_sparse(D):
    C = ep_cost_rows(D)
    sides = [c for c, x in C.items() if "cost" in x]
    spend = [c for c, x in C.items() if "spend" in x and x["spend"][0] is not None]
    dmg = ((D.parts.get("costs") or {}).get("damage") or [None])[0]
    return bool(spend) and not sides and not dmg and not D.donors


def ep_spend_part(D, y):
    """The spending bars, before the war and now, with the share of GDP: the cost page's section, for the actors page."""
    C = ep_cost_rows(D)
    spend = [(c, x["spend"], x.get("gdp")) for c, x in C.items() if "spend" in x and x["spend"][0] is not None][:2]
    if not spend:
        return "", 0, []
    o = [ep_tx(36, y + 12, "MILITARY SPENDING, BEFORE THE WAR AND NOW", 16, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'),
         ep_tx(36, y + 32, f"SIPRI, {spend[0][1][4] if len(spend[0][1]) > 4 else 'constant'} US$; share of GDP beside it", 13, 400, EP_MUTED)]
    yy0 = y + 48
    smax = max(s[1] for _, s, _ in spend) or 1
    src = []
    for i, (c, (b, a, yr, yr0, *_), gdp) in enumerate(spend):
        yy = yy0 + i * 70
        sc = (EP_W - 72 - 470) / smax
        o.append(ep_flag(c, 36, yy + 8, 30, 20) + ep_tx(76, yy + 24, c, 15, 700, EP_INK))
        o.append(f'<rect x="200" y="{yy}" width="{b * sc:.1f}" height="16" fill="{EP_MUTED}" opacity=".35"/>' + ep_tx(208 + b * sc, yy + 13, f"{yr0}: ${b:.1f} bn", 12, 400, EP_MUTED))
        o.append(f'<rect x="200" y="{yy + 21}" width="{a * sc:.1f}" height="22" fill="{D.color(c)}"/>' + ep_tx(208 + a * sc, yy + 38, f"{yr}: ${a:.1f} bn", 15, 800, EP_INK))
        if gdp:
            o.append(ep_tx(EP_W - 36, yy + 26, gdp[1], 26, 800, EP_ALERT if gdp[2] > 20 else EP_INK, "end", EP_HF))
            o.append(ep_tx(EP_W - 36, yy + 44, f"of GDP ({gdp[3]}: {gdp[0]})", 12, 400, EP_MUTED, "end"))
        src += ep_spend_src(c, b, a, yr, yr0, gdp)
    return "".join(o), 48 + 70 * len(spend), src


SIPRI_MILEX = "https://www.sipri.org/databases/milex"


def ep_spend_src(c, b, a, yr, yr0, gdp):
    """Every figure a spending row prints, before the war and now, and the share of GDP with its earlier year."""
    out = [(f"{c}: military spending, {yr}", f"${a:.1f} bn", "SIPRI Military Expenditure Database", SIPRI_MILEX),
           (f"{c}: military spending, {yr0}", f"${b:.1f} bn", "SIPRI Military Expenditure Database", SIPRI_MILEX)]
    if gdp:
        out += [(f"{c}: military spending, share of GDP, {yr}", str(gdp[1]), "SIPRI Military Expenditure Database", SIPRI_MILEX),
                (f"{c}: military spending, share of GDP, {gdp[3]}", str(gdp[0]), "SIPRI Military Expenditure Database", SIPRI_MILEX)]
    return out


def ep_toll_events(D):
    T_ = D.ed.get("toll") or {}
    seen = set()
    return [e for e in T_.get("events") or [] if e["killed"] and not (e["headline"] in seen or seen.add(e["headline"]))]


def ep_toll_sparse(D):
    days = (D.ed.get("toll") or {}).get("days") or []
    return sum(d["killed"] for d in days) >= 1 and 0 < len(ep_toll_events(D)) < 3


def ep_toll_part(D, y):
    """The toll, for a week of one or two deadly incidents: the totals and each incident, for the numbers page."""
    days = (D.ed.get("toll") or {}).get("days") or []
    evs = sorted(ep_toll_events(D), key=lambda e: e["ts"])
    if not evs:
        return "", 0, []
    tk, tw = sum(d["killed"] for d in days), sum(d["wounded"] for d in days)
    hk, hw = sum(d.get("killed_hi", d["killed"]) for d in days), sum(d.get("wounded_hi", d["wounded"]) for d in days)
    o = [ep_tx(36, y + 12, "THE TOLL THIS WEEK", 16, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"')]
    g, _ = ep_fit(36, y + 20, EP_W - 72, 22, f"{toll_range(tk, hk)} killed and {toll_range(tw, hw)} hurt in the week's reports Piquet read, each incident counted once", 13.5, 400, EP_MUTED, maxlines=1)
    o.append(g)
    src = []
    for i, e in enumerate(evs):
        yy = y + 52 + i * 46
        day = datetime.fromtimestamp(e["ts"], TZ)
        o.append(f'<rect x="36" y="{yy}" width="6" height="36" fill="{EP_ALERT}"/>')
        o.append(ep_tx(52, yy + 15, f"{day:%a} {day.day} {day:%b}: {toll_range(e['killed'], e.get('killed_hi', e['killed']))} killed", 14, 800, EP_INK))
        g, _ = ep_fit(52, yy + 20, EP_W - 100, 18, e["headline"], 13, 400, EP_INK, maxlines=1)
        o.append(g)
        src.append((f"Killed, {day:%a} {day.day} {day:%b}", str(e["killed"]), e.get("src") or "Piquet's events, read again", e.get("url") or ""))
    return "".join(o), 52 + 46 * len(evs), src


EP_GUESTS = {"cost": ("actors", "The actors page", ep_cost_sparse, ep_spend_part),
             "toll": ("numbers", "This week in numbers", ep_toll_sparse, ep_toll_part)}


EP_NOT_ADDITIVE = "Not additive: these counts repeat those on its theaters' pages; never add the two together."
EP_COUNT_PAGES = {"numbers", "map", "toll", "cstrip"}


def ep_draw_first(D, key, no, whys):
    for lid, lname, fn in ep_order(key, D.week):
        _Ck.boxes, _Ck.pics, _Ck.ids, _Ck.pre = [], [], 0, f"e{key}"
        MapLog.reset()
        try:
            svg, src = fn(D, no)
        except EncSkip as e:
            whys.append(f"{lname}: {e}")
            continue
        bad = ep_check(svg)
        if bad:
            whys.append(f"{lname}: layout check: {'; '.join(bad)}")
            continue
        return lid, lname, svg, src, ""
    return "", "", None, [], " ".join(whys)


def ep_dir(tid, eid):
    return os.path.join(ENC_DIR, re.sub(r"[^\w-]+", "-", tid), re.sub(r"[^\w-]+", "-", eid))


def enc_draw(ed):
    """Draw each page the edition has that has picked layouts, keep the drawings beside the edition, and mark each page
    with its layout, its figure-to-source table, or why it could not be drawn. Returns the pages drawn."""
    D = EncData(ed)
    d = ep_dir(ed["theater"], ed["id"])
    made = 0
    for i, p in enumerate(ed.get("pages") or []):
        p.pop("why_drawn", None)
        if not p.get("on") or p["key"] not in EP_SETS:
            continue
        try:
            lid, lname, svg, src, why = ep_draw_page(D, p["key"], i + 1)
        except Exception as e:
            log(f"encyclopedia: {ed['theater']} {p['key']}: drawing failed: {e}")
            lid, lname, svg, src, why = "", "", None, [], f"Drawing failed: {str(e)[:160]}"
        if svg is None:
            p.update(drawn=False, why_drawn=why)
            continue
        os.makedirs(d, exist_ok=True)
        snap = MapLog.snapshot()
        svg = mr_with_meta(ep_declutter(svg, {"maps": snap}), {"layout": lid, "maps": snap,
                                 "sources": [{"figure": a, "value": b, "source": c, "url": u} for a, b, c, u in src]})
        with open(os.path.join(d, p["key"] + ".svg.tmp"), "w", encoding="utf-8") as f:
            f.write(svg)
        os.replace(os.path.join(d, p["key"] + ".svg.tmp"), os.path.join(d, p["key"] + ".svg"))
        p.update(drawn=True, layout=lid, layout_name=lname, sources=[{"figure": a, "value": b, "source": c, "url": u} for a, b, c, u in src])
        made += 1
    ed["rules"], ed["drawn_with"], ed["drawn_at"] = ENC_RULES, VERSION.get("commit") or "", time.time()
    try:
        ed["preprint"] = enc_preprint(ed)
    except Exception as e:
        log(f"encyclopedia: {ed['theater']}: pre-print check: {e}")
    return made


# The drawing rules' version: raised when a change makes kept pages wrong (a fix to figures, counts or wording), so the
# Encyclopedia page can say which entries were drawn before it and need Rebuild. 2: the 22 Nov 2026 accuracy fixes. 3: the ledger plan (D2 forms, V2-V7, PROSE).
ENC_RULES = 16   # 16: each printed figure its source states: an encounter's craft count only where its page gives it beside the craft, hand-kept encounters cite their dated archive copy, a craft word that is not its page's is Piquet's summary, timeline entries one claim per fact with the source that states it, a unit price row carries the price. 15: every source row checkable: each encounter in its source's own words, its craft counts and Piquet's account of it; Taiwan's daily reports one by one under the week's sums; each nation's troop total over its posts, each post and each reported line with its own link; both sides' shares. 14: no text over other text (a two-line title over its deck, a chapter title over its numeral, the aid ledger over the foot), country names measured as drawn so none is cut by the frame, the forces key readable. 13: the issue's own checks cleared: every figure a page prints has its claim (theme, brief and folded cost lines kept their tables; forces totals, aid totals and shares, spending before and now, trace statistics), base-map names give way to the page's marks, fitted type never under 6.5 pt, headings fit the page. 12: sourced official UN 193-member roster. 11: sourced Minsk I history entry. 10: mission ownership, separate event/strike comparisons, cost-source and command-cost scope, and named figure attribution. 9: the road to war as an opening map and timeline, events named for where they count. 8: the sparse pages: What the command said dropped, ships folded into forces, a sparse cost or toll folded into actors or numbers. 7: forces F5 (personnel only from forces.json, as-of dates). 4: the 2026-11-22 audit's rules (one incident one count, event dates, actuality, accidents, labels). 5: the QA package (arms leads, TIV decimals, names, EU roster). 6: QA D and B (ledger cells, meetings, forces, figures, origins, priced losses, keys)


def enc_add_mapdata(ed):
    """An edition kept before the theater map pages: its map data read now (ACLED and the CIP layers as kept today, for
    its own span) and its Sites struck and last-48-hours pages added after the map, each on only if its data supports it."""
    if ed.get("scope") or ed.get("kind") not in ("week", "month") or "mapdata" in ed:
        return
    try:
        t = next((x for x in theaters_all() if x.get("id") == ed["theater"]), None)
        if not t:
            return
        if ed["kind"] == "month":
            ed["mapdata"] = enc_mapdata_merge([dict(w, mapdata=enc_mapdata(t, w["start"], w["start"] + 7 * 86400, [s for s in ed.get("strikes") or []
                                                                                                                 if w["start"] <= s["ts"] < w["start"] + 7 * 86400]))
                                               for w in ed.get("weeks") or []])
        else:
            ed["mapdata"] = enc_mapdata(t, ed["start"], ed["end"], ed.get("strikes") or [])
        have = {p["key"] for p in ed.get("pages") or []}
        new = [p for p in enc_pages(ed) if p["key"] in ("sites", "twin") and p["key"] not in have]
        at = next((i + 1 for i, p in enumerate(ed.get("pages") or []) if p["key"] == "map"), len(ed.get("pages") or []))
        ed["pages"] = (ed.get("pages") or [])[:at] + new + (ed.get("pages") or [])[at:]
    except Exception as e:
        log(f"encyclopedia: {ed.get('theater')} map data: {e}")


def enc_redraw(tid, eid):
    """Draw a kept edition's pages again with today's layouts (its data stays as it was built)."""
    ed = enc_get(tid, eid)
    enc_add_mapdata(ed)
    n = enc_draw(ed)
    enc_keep(ed)
    return {"drawn": n, "pages": sum(1 for p in ed.get("pages") or [] if p.get("on"))}


EP_KEY_RX = r"[a-z][a-z0-9-]{1,29}"      # ecact-china-1 as much as cforces


def enc_page_svg(tid, eid, key):
    """A drawn page's SVG, or LookupError."""
    if not re.fullmatch(EP_KEY_RX, key or ""):       # a page's key, also its file name: letters, digits and hyphens
        raise LookupError("No such page.")
    enc_get(tid, eid)   # the edition must be kept, its id well formed (a custom page sits in its folder like any other)
    if enc_page_withheld(key):
        raise LookupError(enc_page_withheld(key))
    try:
        with open(os.path.join(ep_dir(tid, eid), key + ".svg"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        raise LookupError("That page is not drawn.")


# ================================================================ encyclopedia pages: the PDF, sends, editorials, the kiosk
ENC_SEND = {"run": False, "last": None}


def enc_drawn(tid, eid, keys=None):
    """(edition, [(page, svg)]) for a kept edition's drawn pages, in page order; only those in keys when given."""
    ed = enc_withhold_pages(enc_get(tid, eid))
    out = []
    for p in ed.get("pages") or []:
        if p.get("drawn") and (not keys or p["key"] in keys):
            try:
                out.append((p, enc_page_svg(tid, eid, p["key"])))
            except LookupError:
                pass
    return ed, out


# V6: a checkable PDF. Each figure gets an evidence level, and after each entry's pages a sources section in plain
# HTML lists every figure with its value, source, level and a link that works in the PDF.
EP_EVIDENCE = (("official", "Official", "a government, military or intergovernmental body's own figure"),
               ("dataset", "Dataset", "an academic or research body's published data (SIPRI, Kiel, Oryx, UCDP, ACLED and the like)"),
               ("corroborated", "Corroborated", "two or more outlets state the same number for the same thing in their own reports (a reprint, a related topic or a unit price is not a second report)"),
               ("single", "Single source", "one outlet's report, not yet matched by another"),
               ("estimate", "Estimate", "an approximate figure, or an analyst's or Piquet's own estimate"))
EP_EV_NAME = {k: n for k, n, _ in EP_EVIDENCE}
EP_OFFICIAL_HOST = re.compile(r"(?:\.gov(?:\.[a-z]{2})?|\.mil|\.int|(?:^|\.)un\.org|\.europa\.eu|\.gouv\.[a-z]{2}|\.gc\.ca|\.go\.[a-z]{2})$")
EP_OFFICIAL_NAME = re.compile(r"\b(?:DMDC|Ministry|Department of|MND|U\.S\. Navy|United Nations|NATO|Security Council|Pentagon|Commander, Navy|Navy Installations)\b")
EP_DATASET_NAME = re.compile(r"\b(?:SIPRI|Kiel|Oryx|UCDP|ACLED|IISS|World Bank|ISW|Critical Threats|S2 Underground|S2 CIP|Natural Earth|IODA|UNHCR|IPC|GeoNames)\b", re.I)
EP_EST_RX = re.compile(r"\b(?:about|approx\w*|estimated?|estimates|est\.|Global Firepower|Military Factory|Army Recognition|Piquet's war costs)\b|~", re.I)


def ep_evidence(row, rows):
    """A figure's evidence level from its source row {figure, value, source, url} and the other rows of its page."""
    host = urlparse(row.get("url") or "").netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    src = str(row.get("source") or "")
    if EP_EST_RX.search(f"{row.get('value', '')} {src}"):
        return "estimate"
    if EP_OFFICIAL_HOST.search(host) or EP_OFFICIAL_NAME.search(src):
        return "official"
    if EP_DATASET_NAME.search(src):
        return "dataset"
    # Corroborated: the same figure with the same value from two or more outlets in their own words; a day label shared
    # by two different events, or one wire story reprinted, is not.
    bare = lambda r: re.sub(r"“[^”]*”|\"[^\"]*\"", "", str(r.get("value") or "")).strip()
    said = lambda r: " ".join(re.findall(r"“([^”]*)”", str(r.get("value") or ""))).lower()
    same = [r for r in rows if r.get("figure") == row.get("figure") and bare(r) == bare(row) and r.get("url")]
    hosts = {urlparse(r.get("url") or "").netloc.lower().removeprefix("www.") for r in same}
    words = {said(r) for r in same}
    return "corroborated" if len(hosts) >= 2 and (len(words) >= 2 or words == {""}) else "single"


EP_SRC_CSS = (".srcs{padding:56px 60px;font-family:'P Inter',Inter,Arial,sans-serif;color:#16191D;font-size:12px;page-break-before:always;break-before:page}"
              ".srcs h2{font-size:26px;margin:0 0 4px;color:#17202C}.srcs .as{color:#545B66;margin:0 0 14px}.srcs table{width:100%;border-collapse:collapse}"
              ".srcs thead{display:table-header-group}.srcs th{text-align:left;font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:#545B66;border-bottom:1.5px solid #16191D;padding:4px 6px}"
              ".srcs td{border-bottom:1px solid #D3D8DE;padding:4px 6px;vertical-align:top}.srcs tr{break-inside:avoid}.srcs a{color:#17202C;word-break:break-all}"
              ".srcs .pgh td{font-weight:800;color:#E33A2C;padding-top:12px;border-bottom:none}.srcs .lv{white-space:nowrap}")


def ep_sources_html(title, pages, asof=""):
    """One entry's sources section: for each drawn page, its figures with value, source (linked) and evidence level.
    A page given as (title, rows, owner, key) adds each figure's claim id and review status."""
    body, st = [], any(len(p) > 2 for p in pages)
    for pg in pages:
        ptitle, rows = pg[0], pg[1]
        rows = [r for r in rows or [] if r.get("figure") or r.get("value")]
        if not rows:
            continue
        body.append(f"<tr class=pgh><td colspan={5 if st else 4}>{ep_e(ptitle)}</td></tr>")
        for r in rows:
            src = ep_e(r.get("source") or "")
            if r.get("url"):
                src += f"<br><a href=\"{ep_e(r['url'])}\">{ep_e(r['url'])}</a>"
            cell = ""
            if st and len(pg) > 2:
                cid = claim_id(pg[2], pg[3], r)
                state, rec = claim_state(cid, r)
                cell = f"<td class=lv>{ep_e(CLAIM_NAME[state])}<br><small>{cid}</small>" + (f"<br><small>{ep_e(rec.get('by', ''))}, {ep_e(rec.get('day', ''))}</small>" if rec and state not in CLAIM_AUTO else "") + "</td>"
            body.append(f"<tr><td>{ep_e(r.get('figure') or '')}</td><td>{ep_e(r.get('value') or '')}</td><td>{src}</td>"
                        f"<td class=lv>{EP_EV_NAME[ep_evidence(r, rows)]}</td>{cell}</tr>")
    if not body:
        return ""
    return (f"<section class=srcs><h2>Sources: {ep_e(title)}</h2><p class=as>Every figure on the pages above, with its source and evidence level."
            + (" Evidence level names the kind of source; the status says whether the figure has been checked against it." if st else "")
            + (f" Figures as read on {ep_e(asof)}." if asof else "") + "</p><table><thead><tr><th>Figure</th><th>Value</th><th>Source</th><th>Evidence</th>"
            + ("<th>Status</th>" if st else "") + f"</tr></thead><tbody>{''.join(body)}</tbody></table></section>")


# ================================================================ claim review
# Every figure in a source table is a claim with a stable id (its entry, page and figure). Three states are set by
# Piquet: no link (citation incomplete), a link not yet checked (source match pending), or a figure that changed since
# it was reviewed (unreviewed). The rest are set by a person on the Tests page; Verified needs the evidence link (an
# archived copy or the data file), a note of how the figure was matched or recomputed, and records who and when. A
# source cited is never a figure verified.
CLAIM_STATES = (("UNREVIEWED", "Unreviewed", "reviewed before, the figure has changed since"),
                ("CITATION_INCOMPLETE", "Citation incomplete", "no link to its source"),
                ("SOURCE_MATCH_PENDING", "Source match pending", "linked, not yet checked against the source"),
                ("VERIFIED", "Verified", "matched against the source, evidence kept"),
                ("CONTRADICTED", "Contradicted", "the source says otherwise"),
                ("MISLEADING", "Misleading", "right figure, wrong relationship or framing"),
                ("NOT_REPRODUCIBLE", "Not reproducible", "the figure cannot be worked out from what is cited"),
                ("EDITORIAL_FIX_PENDING", "Fix pending", "wrong as printed, a fix is due"),
                # set by the trace run from the kept snapshot of the source, never by hand.
                ("SOURCE_MATCHED", "Source matched", "the value was found in the kept copy of its source beside its words (automatic; a person still verifies)"),
                ("SOURCE_CONFLICT", "Source disagrees", "the kept copy of its source gives another value, another unit or a negation (automatic)"),
                ("SOURCE_UNREACHABLE", "Source unreachable", "neither the source nor an archived copy could be read (automatic)"))
CLAIM_NAME = {k: n for k, n, _ in CLAIM_STATES}
CLAIM_AUTO = ("UNREVIEWED", "CITATION_INCOMPLETE", "SOURCE_MATCH_PENDING", "SOURCE_MATCHED", "SOURCE_CONFLICT", "SOURCE_UNREACHABLE")
CLAIM_BAD = ("CONTRADICTED", "MISLEADING", "NOT_REPRODUCIBLE")
CLAIM_LOCK = threading.Lock()


def claim_id(owner, key, row):
    import hashlib
    return "c" + hashlib.sha1(f"{owner}|{key}|{row.get('figure') or ''}".encode()).hexdigest()[:10]


def claims_kept():
    return kv_get("claims", {}) or {}


def claim_state(cid, row, kept=None):
    """(state, record or None) for a source row: the review kept for it while its value is the one reviewed."""
    rec = (claims_kept() if kept is None else kept).get(cid)
    if rec and rec.get("state") not in CLAIM_AUTO:
        if str(rec.get("value", "")) == str(row.get("value") or ""):
            return rec["state"], rec
        return "UNREVIEWED", rec
    if not row.get("url"):
        return "CITATION_INCOMPLETE", rec
    auto = claims_auto().get(cid)
    if auto and str(auto.get("value", "")) == str(row.get("value") or ""):
        return CLAIM_AUTO_STATE.get(auto.get("verdict"), "SOURCE_MATCH_PENDING"), rec
    return "SOURCE_MATCH_PENDING", rec


# ---------------------------------------------------------------- tracing each claim to a kept copy of its source
# The trace run (pressed on the Tests page, after its estimate) reads each linked source once, keeps a dated snapshot
# under data/evidence/, and checks the printed value against it without AI (piquet/prosetrace.py). A local LLM, when
# one is attached in config ("llm"), may only lift "not found" to "paraphrase" for a person to look at.
CLAIM_AUTO_STATE = {"entailed": "SOURCE_MATCHED", "conflict": "SOURCE_CONFLICT", "negated": "SOURCE_CONFLICT",
                    "unit-mismatch": "SOURCE_CONFLICT", "unreachable": "SOURCE_UNREACHABLE"}
CLAIMS_TRACE_MB = 0.4          # a source page read once, as text (measured news and data pages run 0.1-0.8 MB)
CLAIMS_TRACE_RUN = {"run": False, "last": None}


def claims_auto():
    return kv_get("claims_auto", {}) or {}


def claims_trace_archive(url):
    """(archived url, its date, its text) of the newest Wayback copy of a page, or raises."""
    from piquet.sources import html_text  # imported when called: defined in a sibling module
    _, t = fetch("https://archive.org/wayback/available?url=" + quote(url, safe=""))
    snap = ((json.loads(t) or {}).get("archived_snapshots") or {}).get("closest") or {}
    if not snap.get("available") or not snap.get("url"):
        raise LookupError("no archived copy")
    final, body = fetch(snap["url"])
    return final, snap.get("timestamp", "")[:8], html_text(body)


def claims_trace_estimate():
    """{sources, cached, mb}: what a trace run would read (a source kept in the last 30 days is not read again)."""
    from piquet.prosetrace import snap_get
    urls = sorted({r["url"] for r in claims_rows() if r.get("url")})
    fresh = [u for u in urls if (snap_get(DATA, u) or {}).get("retrieved", 0) > time.time() - 30 * 86400]
    return {"sources": len(urls), "cached": len(fresh), "mb": round((len(urls) - len(fresh)) * CLAIMS_TRACE_MB, 1)}


def claims_trace_run(step=lambda t: None, rows=None, fetch_text=None, archive=None, llm=None):
    """Trace every linked claim in the book: snapshot, deterministic entailment, optional plugin answer. Returns
    counts by verdict. Each source is read once however many claims cite it."""
    from piquet.prosetrace import snapshot, entail, LLM, verdict_for
    from piquet.sources import html_text  # imported when called: defined in a sibling module
    rows = claims_rows() if rows is None else rows
    fetch_text = fetch_text or (lambda u: (lambda r: (r[0], html_text(r[1])))(fetch(u)))
    archive = archive if archive is not None else claims_trace_archive
    llm = llm or LLM(CFG.get("llm") or {})
    auto, snaps, n = claims_auto(), {}, Counter()
    urls = sorted({r["url"] for r in rows if r.get("url")})
    for i, u in enumerate(urls):
        step(f"Reading sources: {i + 1} of {len(urls)}")
        if ip_flagged(host_of(u)):
            snaps[u] = {"via": "none", "error": "flagged host: never fetched", "text": "", "sha256": "", "retrieved": time.time()}
            continue
        snaps[u] = snapshot(DATA, u, fetch_text, archive)
        time.sleep(0.3 if snaps[u].get("via") == "live" else 0)
    for r in rows:
        if not r.get("url"):
            continue
        sn = snaps.get(r["url"]) or {}
        if not sn.get("text"):
            det = {"verdict": "unreachable", "span": "", "why": sn.get("error") or "nothing read"}
        else:
            det = entail(r["figure"], r["value"], sn["text"])
        ans = llm.entail(f"{r['figure']}: {r['value']}", det["span"] or sn.get("text", "")[:3000]) if det["verdict"] == "not-found" and sn.get("text") else None
        v = verdict_for(det, ans)
        auto[r["id"]] = {"verdict": v, "value": r["value"], "why": det["why"][:200], "span": det["span"][:400], "snapshot": sn.get("sha256", ""),
                         "via": sn.get("via", ""), "retrieved": sn.get("retrieved"), "archived": sn.get("archived", ""), "url": r["url"],
                         "llm": ans or "", "at": time.time()}
        n[v] += 1
    kv_set("claims_auto", auto)
    return dict(n)


def claims_trace_start():
    """claims_trace_run in the background (pressed by the user after its estimate); claims_trace_status() is its line."""
    if CLAIMS_TRACE_RUN["run"]:
        raise ValueError("Already tracing the claims.")
    CLAIMS_TRACE_RUN.update(run=True, last={"state": "running", "step": "Starting", "at": time.time()})

    def go():
        def step(t):
            CLAIMS_TRACE_RUN["last"]["step"] = t
            job_step(t)
        jid = job_start("Tracing PROSE claims to their sources")
        try:
            out = claims_trace_run(step)
            CLAIMS_TRACE_RUN["last"].update(state="done", counts=out, end=time.time())
            record("pull", "claims trace", "ok", "Traced " + ", ".join(f"{v} {k}" for k, v in out.items()))
            job_end(jid, True)
        except Exception as e:
            CLAIMS_TRACE_RUN["last"].update(state="failed", error=str(e)[:200], end=time.time())
            job_end(jid, False, str(e))
        finally:
            CLAIMS_TRACE_RUN["run"] = False
    threading.Thread(target=go, name="claims-trace", daemon=True).start()
    return claims_trace_status()


def claims_trace_status():
    return {"running": CLAIMS_TRACE_RUN["run"], "last": CLAIMS_TRACE_RUN["last"], "estimate": None}


def claim_set(cid, state, evidence="", note="", by="", value=None, owner="", key=""):
    """Set a claim's review by hand. Verified needs an evidence link and a note; any hand state needs a note."""
    if state not in CLAIM_NAME:
        raise ValueError("No such status.")
    if not re.fullmatch(r"c[0-9a-f]{10}", cid or ""):
        raise ValueError("No such claim.")
    with CLAIM_LOCK:
        kept = claims_kept()
        if state in CLAIM_AUTO:
            kept.pop(cid, None)
        else:
            if not note.strip():
                raise ValueError("Say how it was checked.")
            if state == "VERIFIED" and not re.match(r"https?://", evidence or ""):
                raise ValueError("Verified needs the evidence link: an archived copy or the data file.")
            kept[cid] = {"state": state, "evidence": evidence.strip()[:500], "note": note.strip()[:1000], "by": by[:80], "at": time.time(),
                         "day": f"{datetime.now(TZ):%-d %b %Y}", "value": "" if value is None else str(value), "owner": owner, "key": key}
        kv_set("claims", kept)
    log(f"claim {cid}: {state}" + (f" by {by}" if by else ""))
    return kept.get(cid) or {"state": state}


def claims_rows(page=None, q=""):
    """The book's claims: one row per source-table figure on its drawn pages, with its book page and status."""
    b = lib_book()
    kept, out, eds = claims_kept(), [], {}
    q = (q or "").lower().strip()
    for no, sh in enumerate(b["sheets"], 1):
        if not sh["id"].startswith("pg:") or (page and no != page):
            continue
        owner, eid, key = sh["id"][3:].split("|", 2)
        if (owner, eid) not in eds:
            try:
                eds[(owner, eid)] = {p["key"]: p for p in enc_get(owner, eid).get("pages") or []}
            except (LookupError, OSError, ValueError):
                eds[(owner, eid)] = {}
        for r in (eds[(owner, eid)].get(key) or {}).get("sources") or []:
            if not (r.get("figure") or r.get("value")):
                continue
            if q and q not in f"{r.get('figure', '')} {r.get('value', '')} {r.get('source', '')} {sh['title']}".lower():
                continue
            cid = claim_id(owner, key, r)
            state, rec = claim_state(cid, r, kept)
            out.append({"id": cid, "page": no, "title": sh["title"], "owner": owner, "key": key, "figure": r.get("figure") or "", "value": r.get("value") or "",
                        "source": r.get("source") or "", "url": r.get("url") or "", "state": state, **({k: rec.get(k) for k in ("by", "day", "evidence", "note")} if rec else {})})
    return out


def claim_review(cid, page, state, evidence="", note="", by=""):
    """A review from the Tests page: the claim found on its book page, so the value reviewed is the one printed."""
    r = next((x for x in claims_rows(page) if x["id"] == cid), None)
    if not r:
        raise LookupError("That figure is not on that page of the book now.")
    claim_set(cid, state, evidence, note, by, r["value"], r["owner"], r["key"])
    return claims_view(page)


def claims_view(page=None, q="", state=""):
    rows = claims_rows(page, q)
    n = Counter(r["state"] for r in rows)
    return {"states": [{"id": k, "name": nm, "about": a, "n": n.get(k, 0)} for k, nm, a in CLAIM_STATES],
            "rows": [r for r in rows if not state or r["state"] == state][:300], "total": len(rows)}


def claims_flagged(b=None):
    """Claims in the book marked contradicted, misleading or not reproducible, from the reviews kept (cheap: no edition read)."""
    b = b or lib_book()
    on = {tuple(s["id"][3:].split("|", 2)[::2]) for s in b["sheets"] if s["id"].startswith("pg:")}
    return sum(1 for r in claims_kept().values() if r.get("state") in CLAIM_BAD and (r.get("owner"), r.get("key")) in on)


def ep_evidence_note():
    return "Evidence levels: " + "; ".join(f"{n}, {d}" for _, n, d in EP_EVIDENCE) + "."


def ep_ed_asof(ed):
    fa = ed.get("figs_at") or ed.get("at") or 0
    return f"{datetime.fromtimestamp(fa, TZ):%-d %B %Y}" if fa else ""


def enc_command_lead(tid, eid):
    """(edition, [(page, svg)]) of a theater's home command's edition for the same week or month, drawn pages only,
    to run before the theater's own; (None, []) for a command, group, trace or profile, or with none drawn."""
    from piquet.encscopes import sc_kind  # imported when called: defined later
    from piquet.military import com_theaters  # imported when called: defined later
    if sc_kind(tid)[0] != "theater" or tid.startswith(("t:", "p:")):
        return None, []
    home = next((t.get("home") for t in com_theaters() if t["id"] == tid), "")
    if not home:
        return None, []
    try:
        return enc_drawn(f"c:{home}", eid)
    except (LookupError, OSError, ValueError):
        return None, []


def enc_pdf_html(tid, eid, keys=None):
    """One edition as a printable page: a cover naming its pages (and those left out, with why), then each drawn page;
    only the pages in keys when given."""
    from piquet.gfxpush import gp_thin  # imported when called: defined later
    ed, pages = enc_drawn(tid, eid, keys)
    if not pages:
        raise LookupError("This edition has no drawn pages yet: draw them first.")
    # A theater's report opens on its command's pages for the same week: CENTCOM before the US-Iran war.
    ced, cpages = enc_command_lead(tid, eid) if not keys else (None, [])
    left = [] if keys else [p for p in ed.get("pages") or [] if p.get("on") and not p.get("drawn")] + [p for p in ed.get("pages") or [] if not p.get("on")]
    from piquet.briefs import font_face   # imported when called: defined later
    why = "; ".join(f"{p['title']} ({p.get('why_drawn') or p.get('why') or ''})" for p in left)
    # The cover and title page, an annual yearbook's: navy cover with the two-weight title, then the contents on paper.
    # The pages in the order they print, facing pages side by side (the cover and contents are pages 1 and 2).
    seq = spread_order([(ced.get("theater") or "cmd", p, svg) for p, svg in cpages] + [(tid, p, svg) for p, svg in pages],
                       lambda x: spread_family(f"pg:{x[0]}|e|{x[1]['key']}") if x[1] else "", filler=lambda k, x: (None, None, None), first=3)
    toc = "".join(f"<li><span>{ep_e(ced['name']) + ': ' if ced and own == (ced.get('theater') or 'cmd') else ''}{ep_e(p['title'])}</span><i></i><b>{i + 1}</b></li>"
                  for i, (own, p, _) in enumerate(seq) if p)
    day = datetime.fromtimestamp(ed.get("at") or time.time(), TZ)
    logo = piquet_mark("logo.svg", 0, 0, 220)
    cover = (f"<section class='pg cv'><div class=lg>{logo}</div><i class=bar></i><h1>{EP_BOOK}</h1><p class=full>{EP_BOOK_FULL}</p><p class=tag>{EP_BOOK_TAG}</p>"
             f"<p class=sub>{ep_e(ed['name'])}<br>{ep_e(ed['label'])}</p><p class=ed>Edition of {day.day} {day:%B %Y}</p>"
             f"<p class=im>Drawn by Piquet from open sources</p></section>"
             f"<section class='pg tp'><h2>Contents</h2><ol class=toc>{toc}</ol>"
             + (f"<p class=lo>Left out: {ep_e(why)}</p>" if left else "")
             + "<p class=lo>Every figure's source is listed at the foot of its page, in the sources section after the pages, with a link, and on the PROSE Reports tab it came from.</p>"
             + f"<p class=lo>{ep_e(ep_evidence_note())}</p>"
             + f"<p class=dis>{ep_e(GFX_DISCLAIMER)}</p></section>")
    size = re.compile(r'(<svg[^>]*?) width="\d+" height="\d+"')
    notes = "<section class='pg nts'><h2>Notes</h2>" + "<i></i>" * 30 + "</section>"
    body = "".join(("<section class=pg>" + gp_thin(size.sub(r'\1 width="900" height="1200"', draft_svg(svg), count=1)) + "</section>") if p else notes
                   for _own, p, svg in seq)
    if cpages:
        body += ep_sources_html(f"{ced['name']}, {ced.get('label', '')}", [(p["title"], p.get("sources")) for p, _ in cpages], ep_ed_asof(ced))
    body += ep_sources_html(f"{ed['name']}, {ed.get('label', '')}", [(p["title"], p.get("sources")) for p, _ in pages], ep_ed_asof(ed))
    css = (font_face("serif") + font_face("sans") + font_face("narrow")
           + "@page{size:900px 1200px;margin:0}html,body{margin:0;background:#fff;font-family:'P Inter',Inter,Arial,sans-serif;color:#16191D}"
           ".pg{width:900px;height:1200px;overflow:hidden;page-break-after:always;break-after:page;box-sizing:border-box}.pg svg{display:block}"
           f".cv{{background:{EP_NAVY};color:#fff;padding:250px 90px 80px;position:relative}}.bar{{display:block;width:90px;height:9px;background:{EP_ACC}}}.lg{{position:absolute;left:84px;top:60px}}"
           ".cv h1{font-weight:800;font-size:120px;line-height:1;margin:26px 0 0;letter-spacing:.02em;max-width:640px}.full{font-size:26px;font-weight:700;margin:12px 0 0}"
           ".tag{font-size:22px;font-style:italic;opacity:.8;margin:8px 0 0}"
           ".sub{font-size:22px;line-height:1.5;margin:34px 0 0;max-width:640px}"
           f".ed{{font-size:20px;font-weight:700;color:{EP_ACC};margin-top:18px}}.im{{position:absolute;left:90px;bottom:60px;font-size:15px;opacity:.8}}"
           f".tp{{background:{EP_PAPER};padding:100px 90px}}.tp h2{{font-size:46px;color:{EP_NAVY};margin:0 0 30px}}"
           ".toc{list-style:none;padding:0;margin:0;font-size:17px}.toc li{display:flex;align-items:baseline;gap:6px;margin:0 0 9px}"
           f".toc span{{color:{EP_NAVY};font-weight:700}}.toc i{{flex:1;border-bottom:1.5px dotted #8A8578;transform:translateY(-4px)}}.toc b{{font-weight:700}}"
           + EP_SRC_CSS +
           f".nts{{background:{EP_PAPER};padding:90px 60px}}.nts h2{{font-size:40px;color:{EP_NAVY};margin:0 0 40px}}.nts i{{display:block;border-bottom:1px solid #B8B0A0;height:33px}}"
           ".dis{font-size:15px;font-weight:700;margin-top:28px}.lo{font-family:'P Source Serif',Georgia,serif;font-size:15px;color:#3E434B;margin-top:22px}")
    return f"<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body>{cover}{body}</body></html>", ed, len(cpages) + len(pages)


def enc_pdf(tid, eid, keys=None):
    """One edition as a PDF (Chrome prints it); only the pages in keys when given."""
    from piquet.briefs import html_pdf  # imported when called: defined later
    if not browser_bin():
        raise ValueError("Chrome is needed to print the PDF.")
    page, ed, n = enc_pdf_html(tid, eid, keys)
    pdf = html_pdf(page, timeout=max(120, 10 * n))
    if not pdf:
        from piquet.briefs import PDF_ERR  # imported when called: defined later
        raise ValueError(f"The PDF could not be printed ({PDF_ERR.get('why') or 'Chrome failed'}).")
    return pdf


# A report as a zine: its pages (the command's first, for a theater) shrunk two to a landscape US Letter
# sheet in saddle-stitch order, to print two-sided (flip on the short edge), fold down the middle and staple. Sheet
# one is back cover | front cover, then inside front | inside back; filler pages go inside, before the back cover,
# each lined for notes.
# The sources section is cut into pages of the report's own size first, so every sheet folds the same.
ZINE_SHEET = (1056, 816)       # US Letter landscape, CSS px


def enc_zine_back(ed):
    """The zine's back cover: the book's mark and name, the edition, and the disclaimer."""
    logo = piquet_mark("logo.svg", 0, 0, 160)
    return (f"<section class='pg zbk'><div class=lg>{logo}</div><i class=bar></i><p class=nm>{EP_BOOK}</p><p class=full>{EP_BOOK_FULL}</p>"
            f"<p class=tag>{EP_BOOK_TAG}</p><p class=sub>{ep_e(ed['name'])}<br>{ep_e(ed.get('label', ''))}</p>"
            f"<p class=dis>{ep_e(GFX_DISCLAIMER)}</p></section>")


ZINE_CSS = (f"@page{{size:{ZINE_SHEET[0]}px {ZINE_SHEET[1]}px;margin:0}}"
            f".zbk{{background:{EP_NAVY};color:#fff;padding:300px 90px 80px;position:relative}}.zbk .lg{{position:absolute;left:84px;top:60px}}"
            ".zbk .nm{font-weight:800;font-size:72px;margin:22px 0 0}.zbk .full{font-size:22px;font-weight:700;margin:10px 0 0}"
            ".zbk .tag{font-size:20px;font-style:italic;opacity:.8}.zbk .sub{font-size:20px;line-height:1.5;margin-top:30px}"
            ".zbk .dis{position:absolute;left:90px;right:90px;bottom:70px;font-size:15px;opacity:.85}"
            ".srcs.pg{break-before:auto;page-break-before:auto;font-size:16px}.srcs.pg th{font-size:13px}.srcs.pg h2{font-size:30px}"
            f".znotes{{background:#fff;padding:100px 90px 90px;display:flex;flex-direction:column}}.znotes h2{{font-size:46px;color:{EP_NAVY};margin:0 0 20px}}"
            ".zl{flex:1 1 auto;display:flex;flex-direction:column}.zl i{flex:1 1 0;border-bottom:1.5px solid #B9C0C9}"   # shrunk to 59%: set larger
            f".zsheet{{width:{ZINE_SHEET[0]}px;height:{ZINE_SHEET[1]}px;display:flex;overflow:hidden;break-after:page;page-break-after:always}}"
            ".zsheet:last-child{break-after:auto;page-break-after:auto}"
            ".zslot{flex:1 1 50%;display:flex;align-items:center;justify-content:center;overflow:hidden}"
            ".zslot>.pg{flex:none;transform-origin:center center;page-break-after:auto;break-after:auto}")

# Cut each sources section into report-sized pages (its heading on the first, the column heads on each), then impose.
ZINE_JS = ("(function(){var d=document,W=900,H=1200,SW=" + str(ZINE_SHEET[0]) + ",SH=" + str(ZINE_SHEET[1]) + ";"
           "Array.prototype.slice.call(d.querySelectorAll('section.srcs')).forEach(function(s){var t=s.querySelector('table');if(!t)return;"
           "var head=t.tHead?t.tHead.cloneNode(true):null,rows=Array.prototype.slice.call(t.tBodies[0].rows),first=true,pg,tb;"
           "function fresh(){pg=d.createElement('section');pg.className='srcs pg';if(first){Array.prototype.slice.call(s.children).forEach(function(c){if(c!==t)pg.appendChild(c.cloneNode(true));});first=false;}"
           "var tt=d.createElement('table');if(head)tt.appendChild(head.cloneNode(true));tb=d.createElement('tbody');tt.appendChild(tb);pg.appendChild(tt);s.parentNode.insertBefore(pg,s);}"
           "fresh();rows.forEach(function(r){tb.appendChild(r);if(pg.scrollHeight>H&&tb.rows.length>1){tb.removeChild(r);fresh();tb.appendChild(r);}});"
           "s.parentNode.removeChild(s);});"
           "var pages=Array.prototype.slice.call(d.querySelectorAll('body>section.pg')),bk=pages.pop(),body=d.body;"
           "while((pages.length+1)%4){var b=d.createElement('section');b.className='pg znotes';b.innerHTML='<h2>Notes</h2><div class=zl>'+new Array(31).join('<i></i>')+'</div>';body.appendChild(b);pages.push(b);}pages.push(bk);"
           "var N=pages.length,sc=Math.min(SW/2/W,SH/H),order=[];for(var i=0;i<N/4;i++)order.push([N-1-2*i,2*i],[2*i+1,N-2-2*i]);"
           "order.forEach(function(pr){var sh=d.createElement('div');sh.className='zsheet';pr.forEach(function(k){var sl=d.createElement('div');sl.className='zslot';"
           "pages[k].style.transform='scale('+sc+')';sl.appendChild(pages[k]);sh.appendChild(sl);});body.appendChild(sh);});})();")


def enc_zine_html(tid, eid):
    """A report's printable zine page: the report's own pages and a back cover, imposed for saddle stitching."""
    page, ed, n = enc_pdf_html(tid, eid)
    page = page.replace("</style>", ZINE_CSS + "</style>", 1).replace("</body>", enc_zine_back(ed) + f"<script>{ZINE_JS}</script></body>", 1)
    return page, ed, n + 1


def enc_zine(tid, eid):
    """A report as a zine PDF (Chrome prints it)."""
    from piquet.briefs import html_pdf  # imported when called: defined later
    if not browser_bin():
        raise ValueError("Chrome is needed to print the zine.")
    page, ed, n = enc_zine_html(tid, eid)
    pdf = html_pdf(page, timeout=max(120, 10 * n))
    if not pdf:
        from piquet.briefs import PDF_ERR  # imported when called: defined later
        raise ValueError(f"The zine could not be printed ({PDF_ERR.get('why') or 'Chrome failed'}).")
    return pdf


def enc_send(tid, eid, ids, wormhole="auto", keys=None):
    """An edition's PDF to the dossiers picked, by hand only: attached where it fits the dossier's push, else put on
    Wormhole once with its QR code sent (wormhole "always", or "auto" for those it is too large for; "off" never)."""
    from piquet.editions import wormhole_publish, qr_png  # imported when called: defined later
    from piquet.gfxpush import gp_cap  # imported when called: defined later
    from piquet.notify import dossier, deliver  # imported when called: defined later
    picked = [d for d in (dossier(i) for i in ids or []) if d and d["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    pdf = enc_pdf(tid, eid, keys)
    ed = enc_get(tid, eid)
    slug = re.sub(r"[^\w-]+", "-", f"piquet-prose-{tid}-{eid}").strip("-")
    title = f"PROSE Reports: {ed['name']}, {ed['label']}"
    sent_pages = [p["title"] for p in ed.get("pages") or [] if p.get("drawn") and (not keys or p["key"] in keys)]
    ced, cpages = enc_command_lead(tid, eid) if not keys else (None, [])     # in the PDF before the theater's own
    sent_pages = [f"{ced['name']}: {p['title']}" for p, _ in cpages] + sent_pages
    text = f"{len(sent_pages)} page{'s' if len(sent_pages) != 1 else ''}: " + ", ".join(sent_pages) + ".\nEvery figure's source is on the PROSE Reports tab it came from."
    wormhole = wormhole if wormhole in ("auto", "always", "off") else "auto"
    fits = {d["id"]: len(pdf) <= gp_cap(d) and not d["encrypt"].get("on") for d in picked}
    wh = None
    if wormhole == "always" or (wormhole == "auto" and not all(fits.values())):
        w = wormhole_publish(pdf, slug + ".pdf")
        wh = {"url": w["url"], "until": w["expires"], "mb": round(w["size"] / 1048576, 1), "png": qr_png(w["url"])}
    sent, errs = [], []
    for d in picked:
        try:
            if fits[d["id"]] and wormhole != "always":
                deliver(d, "request", title, text, None, pdf, slug + ".pdf", force_attach=True)
            elif wh:
                until = datetime.fromtimestamp(wh["until"], TZ).strftime("%a %d %b %H:%M")
                sealed = bool(d["encrypt"].get("on"))
                deliver(d, "request", title, text + f"\n\nThe PDF ({wh['mb']} MB) is on Wormhole: scan the code or open the link. It works until {until}.\n{wh['url']}",
                        wh["url"], None if sealed else wh["png"], None if sealed else slug + "-qr.png", force_attach=not sealed)
            else:
                raise ValueError("the PDF is too large for its push and Wormhole is off")
            sent.append(d["name"])
        except Exception as e:
            errs.append(f"{d['name']}: {e}"[:200])
        time.sleep(3)
    record("push", "encyclopedia", "ok" if sent else "fail", f"{title} sent to {', '.join(sent) or 'no dossier'}" + (f"; {'; '.join(errs)[:200]}" if errs else ""))
    return {"sent": sent, "errors": errs, "wormhole": {k: wh[k] for k in ("url", "until", "mb")} if wh else None}


def enc_send_start(tid, eid, ids, wormhole="auto", keys=None):
    """Send in the background (printing takes a while); the outcome goes to the log and the tab shows it."""
    enc_get(tid, eid)
    if ENC_SEND["run"]:
        raise ValueError("An edition is already being sent.")
    ENC_SEND.update(run=True, last={"theater": tid, "id": eid, "state": "sending", "at": time.time()})

    def go():
        try:
            ENC_SEND["last"].update(state="sent", **enc_send(tid, eid, ids, wormhole, keys))
        except Exception as e:
            ENC_SEND["last"].update(state="failed", error=str(e)[:300])
            record("push", "encyclopedia", "fail", f"PROSE Reports not sent: {e}"[:300])
        finally:
            ENC_SEND["run"] = False
    threading.Thread(target=go, daemon=True, name="encyclopedia-send").start()
    return dict(ENC_SEND["last"])


EP_REF_RX = re.compile(r"(?:[cgtp]:)?[a-z0-9-]{2,40}\|(?:week|month|ed)-[\w-]{4,20}(?:\|[a-z,]{2,240})?"
                       r"|lib\|(?:all|weekly|monthly|(?:ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40})(?:,(?:ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40})){0,40})")


def enc_to_pub(tid, eid, pid="", did="", on=True, keys=None):
    """Put an edition in an editorial, each drawn page a page of its own after the graphics, or take it out. did: a
    dossier's own editorial. keys: only those pages (the edition's other entry in that editorial is replaced)."""
    from piquet.editions import pubs, pub_for_dossier, pub_save, clean_pub  # imported when called: defined later
    ed = enc_get(tid, eid)
    keys = [k for k in (keys or []) if any(p["key"] == k and p.get("drawn") for p in ed.get("pages") or [])]
    base = f"{tid}|{eid}"
    ref = base + (f"|{','.join(keys)}" if keys else "")
    if did:
        p, _made = pub_for_dossier(did)
    else:
        p = pubs().get(pid)
        if not p:
            raise LookupError("No such editorial.")
    lay = p.get("layout") or {}
    have = [x for x in (lay.get("enc") or []) if x != base and not x.startswith(base + "|")]
    p = pub_save(clean_pub({**p, "layout": dict(lay, enc=(have + [ref]) if on else have)}, p))
    return {"pub": {"id": p["id"], "name": p.get("name"), "enc": (p.get("layout") or {}).get("enc") or []}}


def enc_pub_html(ref):
    """An edition's drawn pages as editorial pages, each with its title for the contents ("owner|edition", or
    "owner|edition|page,page" for some of them; "lib|..." a pick of the Piquet Encyclopedia). [] when it is gone."""
    if str(ref).startswith("lib|"):
        return lib_pub_html(ref)
    tid, _, rest = ref.partition("|")
    eid, _, ks = rest.partition("|")
    try:
        ed, pages = enc_drawn(tid, eid, [k for k in ks.split(",") if k] or None)
    except LookupError:
        return []
    # The whole edition of a theater runs its command's pages for the week first, as its PDF does.
    ced, cpages = enc_command_lead(tid, eid) if not ks else (None, [])
    pair = lambda own, k: (f" data-pair='{ep_e(spread_family(f'pg:{own}|e|{k}'))}'" if spread_family(f"pg:{own}|e|{k}") else "")
    return [f"<section class='sec newpage gfxx' data-toc=enc-cmd-{ep_e(p['key'])}{pair(ced.get('theater') or 'cmd', p['key'])}><div class=sh><p class=spk>PROSE Reports · {ep_e(ced['name'])} · {ep_e(ced['label'])}</p><h2>{ep_e(p['title'])}</h2></div>"
            f"<figure class=gfxfig>{draft_svg(svg)}</figure></section>" for p, svg in cpages] + \
           [f"<section class='sec newpage gfxx' data-toc=enc-{ep_e(p['key'])}{pair(tid, p['key'])}><div class=sh><p class=spk>PROSE Reports · {ep_e(ed['label'])}</p><h2>{ep_e(p['title'])}</h2></div>"
            f"<figure class=gfxfig>{draft_svg(svg)}</figure></section>" for p, svg in pages]


def enc_toc_rows(refs):
    """[(name, first page key)] for an editorial's contents: each edition it holds (all or some pages), by its name and span."""
    out = []
    for ref in refs or []:
        if str(ref).startswith("lib|"):
            if lib_pub_html(ref):
                day = datetime.fromtimestamp(lib_book()["asof"] or time.time(), TZ)
                out.append((f"{EP_BOOK}, edition of {day.day} {day:%B %Y}: {lib_pick_name(ref[4:].split(','))}", "lib-0"))
            continue
        tid, _, rest = str(ref).partition("|")
        eid, _, ks = rest.partition("|")
        try:
            ed, pages = enc_drawn(tid, eid, [k for k in ks.split(",") if k] or None)
        except LookupError:
            continue
        if pages:
            ced, cpages = enc_command_lead(tid, eid) if not ks else (None, [])
            out.append((f"{ed.get('full_name') or ed['name']}, {ed['label']}", f"cmd-{cpages[0][0]['key']}" if cpages else pages[0][0]["key"]))
    return out


def enc_kiosk(tids=None):
    """The newest edition's drawn pages, theater by theater (then each area command and watched group), for the kiosk's
    Infographics widget: rows like gp_list's, ids "e:<owner>:<edition>:<page>"."""
    names = {t["id"]: t["name"] for t in load_theaters()}
    try:
        from piquet.encscopes import sc_owners  # imported when called: defined later
        names.update({o: n for o, n, _, _ in sc_owners()})
    except Exception as e:
        log(f"encyclopedia kiosk: commands and groups left out ({e})")
    rows = []
    for tid in names:
        if tids and tid not in tids:
            continue
        eds = [e for e in enc_list(tid) if e["kind"] == "week"]
        if not eds:
            continue
        try:
            ed = enc_get(tid, eds[0]["id"])
        except LookupError:
            continue
        for p in ed.get("pages") or []:
            if p.get("drawn"):
                rows.append({"id": f"e:{tid}:{ed['id']}:{p['key']}", "title": p["title"], "theater": tid, "theater_name": names[tid], "kind": "encyclopedia",
                             "updated": ed.get("at") or 0})
    return rows


# ================================================================ the Piquet Encyclopedia
# Every page this instance has drawn, from every kind of edition, read as one book in the house style: cover,
# title page, imprint, contents, an index of figures and maps, an editor's introduction and a trends page; Part One
# a chapter per region (theaters, then a data page for each of their countries, from Counts), then commands, groups,
# profiles, themes and events; Part Two reference (notes, abbreviations, an A-Z index). The newest edition
# of each entry is in the book, older ones listed under it. Nothing is downloaded: it gathers pages already drawn.
LIB_PARTS = (("theaters", "Theaters"), ("commands", "Commands"), ("groups", "Organizations and alliances"), ("stories", "Profiles"), ("themes", "Events"))
LIB_REGIONS = (("eucom", "Europe and Russia"), ("centcom", "Middle East and Central Asia"), ("indopacom", "Asia-Pacific"), ("africom", "Africa"),
               ("northcom", "North America"), ("southcom", "Latin America and the Caribbean"))
LIB_ABBR = (("ACLED", "Armed Conflict Location & Event Data"), ("AOR", "Area of responsibility"), ("CIP", "Common intelligence picture (S2 Underground's map layers)"),
            ("FY", "Fiscal year"), ("GDELT", "Global Database of Events, Language and Tone"), ("GFP", "Global Firepower"), ("IFV", "Infantry fighting vehicle"),
            ("ISW", "Institute for the Study of War"), ("MBT", "Main battle tank"), ("MND", "Ministry of National Defense (Taiwan)"), ("NATO", "North Atlantic Treaty Organization"),
            ("PDI", "Pacific Deterrence Initiative"), ("PLA", "People's Liberation Army"), ("RDT&E", "Research, development, test and evaluation"),
            ("SIPRI", "Stockholm International Peace Research Institute"), ("TIV", "Trend-indicator value (SIPRI's measure of arms transfers)"),
            ("UCDP", "Uppsala Conflict Data Program"), ("UNSC", "United Nations Security Council"), ("USCC", "U.S.-China Economic and Security Review Commission"))
LIB_NOTES = ("Every page in this book was drawn by this Piquet instance from data it had already gathered; building the book downloads nothing.",
             "Each entry shows its newest edition. Earlier editions are listed under it in the contents and can be opened from the PROSE page.",
             "Every figure carries its source at the foot of its page, and on the PROSE Reports tab of the page it came from: the publisher, the page or table, and the day it was read.",
             "Sources are ranked: official figures first, then academic datasets, then analyst estimates (Global Firepower, Military Factory, Army Recognition), then community-edited ones, each marked.",
             "The source tables are a companion PDF built with the book: every figure with its value, its source, a link that works in the PDF, and its evidence level, under the book page it is printed on.",
             ep_evidence_note(),
             "ACLED's events appear only as dots and counts, as its terms allow; its notes are never printed.",
             "Maps place an event at the town its report names; a report placed only at a country's middle is left off the maps.",
             GFX_DISCLAIMER)
LIB_SIGNALS = ("strikes", "killed", "civ", "drones", "missiles", "pla_air", "pla_crossed", "pla_ships", "ships", "fires", "ioda", "unsc")
LIB_TOC_ROWS = 38
LIB_TOC_FIT = 46        # up to this many rows the Contents stay on one page, set closer, never run on for a few rows


def lib_toc_pages(n_rows):
    """How many Contents pages n_rows take."""
    return 1 if n_rows <= LIB_TOC_FIT else math.ceil(n_rows / LIB_TOC_ROWS)


def lib_toc_part(rows, k):
    """The rows Contents page k prints."""
    return rows if lib_toc_pages(len(rows)) == 1 else rows[(k - 1) * LIB_TOC_ROWS:k * LIB_TOC_ROWS]
LIB_PANEL = "#E2DBCD"            # a panel on the paper pages, a shade darker than the paper
LIB_INDEX_ROWS = 46
_LIB = {"key": None, "book": None}


def lib_kind(owner):
    o = str(owner or "")
    return "commands" if o.startswith("c:") else "groups" if o.startswith("g:") else "stories" if o[:2] in ("t:", "p:") else "themes" if o.startswith("w:") else "theaters"


def lib_files():
    out = []
    if os.path.isdir(ENC_DIR):
        for dn in sorted(os.listdir(ENC_DIR)):
            d = os.path.join(ENC_DIR, dn)
            if os.path.isdir(d):
                out += [(os.path.join(d, f), os.path.getmtime(os.path.join(d, f))) for f in os.listdir(d) if f.endswith(".json")]
    return out


def lib_entries():
    """Every entry with drawn pages: {owner, name, kind, actors, countries, newest: {eid, label, end, at, pages}, earlier}."""
    by = {}
    for path, _mt in lib_files():
        try:
            with open(path, encoding="utf-8") as f:
                e = enc_withhold_pages(json.load(f))
        except (OSError, ValueError):
            continue
        pages = [{"key": p["key"], "title": p.get("title", ""), "layout": p.get("layout_name", ""), "countries": p.get("countries") or [],
                  "sources": sorted({(x.get("source") or "", x.get("url") or "") for x in p.get("sources") or [] if x.get("source")})}
                 for p in e.get("pages") or [] if p.get("on") and p.get("drawn")]
        # The brief trial and story traces are not part of the book.
        if not pages or not e.get("theater") or str(e["theater"]).startswith(("b:", "t:")):
            continue
        by.setdefault(e["theater"], []).append({"eid": e["id"], "label": e.get("label", ""), "kind": e.get("kind", ""), "end": e.get("end") or 0, "at": e.get("at") or 0,
                                                "pages": pages, "name": e.get("name") or e["theater"], "actors": e.get("actors") or [], "text": e.get("text") or {},
                                                "signals": e.get("signals") or {} if e.get("kind") == "week" else {}, "rules": e.get("rules") or 0})
    out = []
    for owner, eds in by.items():
        eds.sort(key=lambda x: (x["end"], x["kind"] == "month", x["at"]), reverse=True)
        n = eds[0]
        wk = next((x for x in eds if x["kind"] == "week"), n)     # the trends read a week against the week before
        out.append({"owner": owner, "name": TH_NAME if owner == TH_OWNER else n["name"], "kind": lib_kind(owner), "actors": n["actors"], "text": n["text"] or wk["text"], "signals": wk["signals"],
                    "newest": {k: n[k] for k in ("eid", "label", "kind", "end", "at", "pages", "rules")},
                    "earlier": [{"eid": x["eid"], "label": x["label"], "kind": x["kind"], "pages": [p["key"] for p in x["pages"]]} for x in eds[1:]]})
    return sorted(out, key=lambda x: x["name"].lower())


def lib_aor():
    try:
        with open(fact_path("commands.json"), encoding="utf-8") as f:
            return {c["id"]: set(c.get("countries") or []) for c in json.load(f).get("commands") or [] if c.get("kind") == "area"}
    except (OSError, ValueError):
        return {}


# Pages the book leaves out of some entries (the editions keep them): the actors page only for a theater at war
# (the insurgencies', tensions' and sea lanes' actors pages read as more certain than their sources).
LIB_ACTORS_KINDS = ("war",)


# The book is kept short: the week's events as a handoff table in place of a page
# per event; each command's chapter page carries its globe and theaters at a glance, its forces page its cost ledger;
# a theater's cost lines are on its command's ledger; the groups open on one "What members gave" page and then two to
# a page, each with its globe. Pages the book drops stay in the editions and on the app's own pages.
LIB_DROP = {"themes": {"flash", "eventa", "eventb", "eventc", "eventd", "evente", "eventf"},
            "commands": {"cstrip", "cposture", "ccost"}, "theaters": {"cost"}}
LIB_GROUPS_PER_PAGE = 2
LIB_COUNTRY_PAGES = False   # the countries' "counts, current to" pages are left out of the book; on Counts
LIB_HANDOFF_ROWS = 38       # rows on a handoff table page (the first holds the bottom line and 6 fewer)


def lib_trim(ents):
    """The entries as the book prints them: pages it leaves out taken away, the book's own pages put in (a page dict
    with "sid"), and an entry left with none dropped."""
    kind = {t.get("id"): t.get("kind") for t in theaters_all()}
    out, groups = [], []
    for e in ents:
        pages = [p for p in e["newest"]["pages"] if p["key"] not in LIB_DROP.get(e["kind"], set())]
        if e["kind"] == "theaters" and kind.get(e["owner"]) not in LIB_ACTORS_KINDS:
            pages = [p for p in pages if p["key"] != "actors"]
        if e["kind"] == "themes":
            n = lib_handoff_pages(e)
            pages = [{"key": f"ho{k}", "title": "The week's Flash and Immediate events" + ("" if k == 1 else ", continued"),
                      "sid": f"ho:{e['owner']}|{e['newest']['eid']}|{k}"} for k in range(1, n + 1)] + pages
        if e["kind"] == "groups":
            groups.append(e)
            continue
        if not pages:
            continue
        out.append({**e, "newest": {**e["newest"], "pages": pages}})
    # The groups: one combined page of what members gave, then the groups two to a page.
    for i, e in enumerate(groups):
        k = i // LIB_GROUPS_PER_PAGE
        pg = [{"key": "gpair", "title": "Groups: " + ", ".join(x["name"] for x in groups[k * LIB_GROUPS_PER_PAGE:(k + 1) * LIB_GROUPS_PER_PAGE]),
               "sid": f"gp:{k}"}] if i % LIB_GROUPS_PER_PAGE == 0 else []
        if i == 0 and any(lib_gave_rows(g) for g in groups):
            pg = [{"key": "ggaveall", "title": "What members gave, every group", "sid": "gx:gave"}] + pg
        out.append({**e, "newest": {**e["newest"], "pages": pg, "sid0": f"gp:{k}"}})
    return out


def lib_cmd_chapter(ch, cmd, o, no, asof):
    """A command's chapter page: the bottom line, its globe (its area's countries filled), the entries, and each of its
    theaters at a glance: war events week by week, this week last (was a page of its own)."""
    cid = cmd["owner"].split(":", 1)[1]
    try:
        ed = enc_get(cmd["owner"], cmd["newest"]["eid"])
    except Exception:
        ed = {}
    o.append(ep_globe(735, 470, 118, lib_aor().get(cid, set()), EP_ACC, f"c{cid}"))
    o.append(ep_tx(735, 610, f"{cid.upper()}'s area of responsibility", 12.5, 700, EP_MUTED, "middle", EP_GN))
    o.append(ep_tx(60, 380, "Bottom line", 18, 800, EP_NAVY, font=EP_GN))
    yy = 404
    for e in ch["entries"]:
        t = e.get("text") or {}
        sg = e.get("signals") or {}
        got = [(sg.get(k) or {}).get("week") for k in ("events", "strikes", "killed")]
        sig = (", ".join(f"{ep_nice(v)} {w}" for v, w in zip(got, ("events", "strike events", "killed in the reports Piquet read")) if v) + " in the week") if any(got) else ""
        line_ = t.get("strike_lead") or t.get("loss_lead") or sig or f"{lib_n(len(e['newest']['pages']), 'page')}, {e['newest']['label']}."
        ls = ep_wrap(line_, 13.5, 440, .52)[:3]
        h = 24 + len(ls) * 18
        if yy + h > 640:
            break
        o.append(f'<rect x="60" y="{yy}" width="510" height="{h}" rx="4" fill="{EP_CARD}"/><rect x="60" y="{yy}" width="4" height="{h}" fill="{EP_ACC}"/>'
                 + ep_tx(76, yy + 18, e["name"], 13, 800, EP_NAVY, font=EP_GN))
        o += [ep_tx(76, yy + 36 + i * 18, l_, 13.5, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(ls)]
        yy += h + 8
    ey = 640
    o.append(ep_tx(620, ey, "Entries", 15, 800, EP_NAVY, font=EP_GN))
    ey += 24
    for nm, pg in [(e["name"], e["start"]) for e in ch["entries"]] + [(f"{c_}: data", p_) for c_, p_ in ch["country_pages"].items()]:
        if ey > 760:
            break
        w = 14 + 8.5 * len(str(pg))
        o += [ep_tx(620, ey, (nm if len(nm) <= 22 else nm[:21] + "…"), 13, 400, EP_INK, font=EP_GN),
              f'<rect x="{EP_W - 60 - w:.1f}" y="{ey - 15}" width="{w:.1f}" height="20" rx="3" fill="{EP_NAVY}"/>',
              ep_tx(EP_W - 60 - w / 2, ey, str(pg), 12, 800, "#FFFFFF", "middle", EP_GN)]
        ey += 24
    rows = (ed.get("strip") or [])[:8]
    y0 = max(yy, ey) + 26
    if rows and EP_H - 110 - y0 > 120:
        o.append(f'<line x1="60" y1="{y0 - 12}" x2="{EP_W - 60}" y2="{y0 - 12}" stroke="{EP_LINE}" stroke-width="1"/>')
        o.append(ep_tx(60, y0 + 10, "Theaters at a glance", 16, 800, EP_NAVY, font=EP_GN))
        o.append(ep_tx(EP_W - 60, y0 + 10, "war events each week, this week last; the week's count and change", 12, 400, EP_MUTED, "end", EP_GN, "italic"))
        y = y0 + 24
        top = max([c for t in rows for _, c in t["weeks"] if c is not None] + [1])
        rows = rows[:max(1, int((EP_H - 124 - y) // 30))]
        rh = min(44, (EP_H - 124 - y) / len(rows))
        for i, t in enumerate(rows):
            r0 = y + i * rh
            now_, prev_ = t["weeks"][-1][1] or 0, t["weeks"][-2][1]
            o.append(f'<rect x="60" y="{r0:.1f}" width="{EP_W - 120}" height="{rh - 4:.1f}" rx="4" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}"/>')
            o.append(ep_tx(72, r0 + rh / 2 + 3, t["name"] if len(t["name"]) <= 24 else t["name"][:23] + "…", 13.5, 800, EP_INK, font=EP_GN))
            o.append(ep_tx(390, r0 + rh / 2 + 3, f"{now_:,}" + (f" ({'+' if now_ >= prev_ else ''}{now_ - prev_:,})" if prev_ is not None else ""), 12, 700, EP_MUTED, "end", EP_GN))
            bx, bw, bh = 410, (EP_W - 70 - 410) / max(1, len(t["weeks"])), rh - 14
            for j, (wk, c) in enumerate(t["weeks"]):
                if c is None:
                    o.append(f'<rect x="{bx + j * bw + 2:.1f}" y="{r0 + 5:.1f}" width="{bw - 4:.1f}" height="{bh:.1f}" fill="none" stroke="{EP_LINE}" stroke-dasharray="3 3"/>')
                    continue
                hh = max(2, bh * c / top)
                o.append(f'<rect x="{bx + j * bw + 2:.1f}" y="{r0 + 5 + bh - hh:.1f}" width="{bw - 4:.1f}" height="{hh:.1f}" fill="{EP_ACC if j == len(t["weeks"]) - 1 else "#9DB2C9"}"/>')
        last = rows[-1]["weeks"]
        for j, (wk, _c) in enumerate(last):
            o.append(ep_tx(410 + j * (EP_W - 70 - 410) / len(last) + (EP_W - 70 - 410) / len(last) / 2, y + len(rows) * rh + 12, f"W{wk}", 10.5, 700, EP_MUTED, "middle", EP_GN))
    o += [ep_book_foot("the section's entries, each page's own sources at its foot; theaters at a glance from Piquet's war events, week by week."), "</svg>"]
    return "".join(o)


def lib_sid(e, p):
    return p.get("sid") or f"pg:{e['owner']}|{e['newest']['eid']}|{p['key']}"


def lib_groups():
    """The group entries in the book's order, as lib_trim placed them (kept with the book, not read again a page)."""
    return [e for ch in lib_book()["chapters"] for e in ch["entries"] if e["kind"] == "groups"]


# ---- the globe: the same drawing for every command and group, turned to face its countries, those filled, the rest grey
def ep_ortho(lat, lon, lat0, lon0):
    la, lo, la0, lo0 = map(math.radians, (lat, lon, lat0, lon0))
    cosc = math.sin(la0) * math.sin(la) + math.cos(la0) * math.cos(la) * math.cos(lo - lo0)
    x = math.cos(la) * math.sin(lo - lo0)
    y = -(math.cos(la0) * math.sin(la) - math.sin(la0) * math.cos(la) * math.cos(lo - lo0))
    if cosc < 0:                       # the far side: held to the rim, so a country over the edge still closes cleanly
        d = math.hypot(x, y) or 1.0
        return x / d, y / d
    return x, y


def ep_globe_centre(countries):
    pts = [p for p in (ep_country_point(c) for c in countries) if p]
    if not pts:
        return 20.0, 10.0
    vx = sum(math.cos(math.radians(a)) * math.cos(math.radians(b)) for a, b in pts)
    vy = sum(math.cos(math.radians(a)) * math.sin(math.radians(b)) for a, b in pts)
    vz = sum(math.sin(math.radians(a)) for a, b in pts)
    return math.degrees(math.atan2(vz, math.hypot(vx, vy))), math.degrees(math.atan2(vy, vx))


def ep_globe(cx, cy, r, hi, fill=None, uid="g"):
    """A globe at (cx, cy), radius r, facing the countries in hi; they are filled, every other country grey."""
    hi, fill = set(hi or ()), fill or EP_ACC
    lat0, lon0 = ep_globe_centre(hi)
    from piquet.briefs import geo_shapes  # imported when called: defined later
    try:
        L = geo_shapes("countries")
    except (OSError, ValueError, KeyError) as e:
        log(f"globe: no country shapes: {e}")
        L = {"features": [], "scale": 1}
    sc = L["scale"]
    on, off = [], []
    for name, _cont, rings in L["features"]:
        for ring in rings:
            n = len(ring) // 2
            if n < 3:
                continue
            step = max(1, n // 120) * 2
            pts = [ep_ortho(ring[i + 1] / sc, ring[i] / sc, lat0, lon0) for i in range(0, len(ring) - 1, step)]
            far = sum(1 for i in range(0, len(ring) - 1, step)
                      if math.sin(math.radians(lat0)) * math.sin(math.radians(ring[i + 1] / sc)) + math.cos(math.radians(lat0)) * math.cos(math.radians(ring[i + 1] / sc)) * math.cos(math.radians(ring[i] / sc - lon0)) < 0)
            if far == len(pts):
                continue
            d = "M" + " ".join(f"{cx + x * r:.1f},{cy + y * r:.1f}" for x, y in pts) + "Z"
            (on if name in hi else off).append(d)
    return (f'<g class="globe"><clipPath id="glb{uid}"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"/></clipPath>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#EEF1F4" stroke="#9AA5B1" stroke-width="1.2"/>'
            f'<path d="{"".join(off)}" fill="#C9CCD1" stroke="#FFFFFF" stroke-width=".4" clip-path="url(#glb{uid})"/>'
            f'<path d="{"".join(on)}" fill="{fill}" stroke="#FFFFFF" stroke-width=".5" clip-path="url(#glb{uid})"/></g>')


# ---- the week's events as a handoff table
_GAZ = {}


def ev_gazetteer():
    """({city: country}, {country names}) from cities.json and Piquet's country names, read once."""
    if not _GAZ:
        from piquet.traces import CC_NAME  # imported when called: defined in a sibling module
        try:
            with open(fact_path("cities.json"), encoding="utf-8") as f:
                rows = json.load(f).get("cities") or []
        except (OSError, ValueError):
            rows = []
        g = {}
        for r in sorted(rows, key=lambda r: -(r[5] or 0)):         # the biggest city keeps a shared name
            c = CC_NAME.get(r[4])
            if c:
                g.setdefault(r[0], c)
                if r[1]:
                    g.setdefault(r[1], c)
        _GAZ.update(cities=g, countries=set(CC_NAME.values()))
    return _GAZ["cities"], _GAZ["countries"]


def ev_annotate(ev, start, end):
    """An event with 's reading added: its six times, week membership, place, PROSE level and gloss."""
    from piquet.prosetime import times, week_membership, place_of, prose_level, gloss
    t = times(ev, TZ)
    g, cs = ev_gazetteer()
    place, country, how = place_of(ev, g, cs)
    lv, score, why = prose_level(ev)
    return dict(ev, r1={"times": t, "member": week_membership(t, start, end), "place": place, "country": country, "place_how": how,
                        "level": lv, "consequence": score, "consequence_why": why, "gloss": gloss(ev)})


def lib_handoff_rows(e):
    """(bluf, rows) for the events entry: Flash and Immediate events as the consequence rules hold them, the
    week's own first (by day, then outlets), then those carried over from before the week; the rest are counted in
    the bottom line, never silently dropped."""
    try:
        ed = enc_get(e["owner"], e["newest"]["eid"])
    except Exception:
        return "", []
    th, _ = th_flash(ed["start"], ed["end"])
    h = th_handoff(ed["start"]) or {}
    E = h.get("events") or {}
    evs = [ev_annotate(E[i], ed["start"], ed["end"]) for i in (h.get("flash") or []) + (h.get("immediate") or []) if i in E]
    held = [x for x in evs if x["r1"]["level"] not in ("FLASH", "IMMEDIATE")]
    grp = lambda x: 2 if x["r1"]["level"] not in ("FLASH", "IMMEDIATE") else 1 if x["r1"]["member"] == "carried-over" else 0
    evs.sort(key=lambda x: (grp(x), x["r1"]["level"] != "FLASH", -th_indep(x)[0], -(x.get("first_seen") or 0)))
    bluf = (th or {}).get("bluf", "")
    carried = sum(1 for x in evs if x["r1"]["member"] == "carried-over")
    if held or carried:
        bluf += (f" {len(held)} rated events are held at Priority because their reported consequences do not reach the level; they are listed last." if held else "") + \
                (f" {carried} occurred before the week and are listed as carried over." if carried else "")
    return bluf.strip(), evs


def lib_handoff_pages(e):
    _, evs = lib_handoff_rows(e)
    return 0 if not evs else min(2, 1 if len(evs) <= LIB_HANDOFF_ROWS - 6 else 2)


def lib_handoff_svg(owner, eid, k, no, asof):
    e = next((x for ch in lib_book()["chapters"] for x in ch["entries"] if x["owner"] == owner and x["newest"]["eid"] == eid), None)
    if not e:
        raise LookupError("No such entry.")
    bluf, evs = lib_handoff_rows(e)
    o = lib_paper(no, EP_BOOK, asof, "The week's Flash and Immediate events" + ("" if k == 1 else ", continued"))
    y = 180
    first = LIB_HANDOFF_ROWS - 6
    if k == 1:
        bl = ep_wrap(bluf, 14.5, EP_W - 160, .5)[:5]
        bh = 30 + len(bl) * 20
        o += [f'<rect x="60" y="{y}" width="{EP_W - 120}" height="{bh}" rx="4" fill="{EP_CARD}"/><rect x="60" y="{y}" width="5" height="{bh}" fill="{EP_ACC}"/>',
              ep_tx(80, y + 20, "Bottom line, from the weekly handoff", 13, 800, EP_NAVY, font=EP_GN)]
        o += [ep_tx(80, y + 40 + i * 20, l_, 14.5, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(bl)]
        y += bh + 20
        part = evs[:first]
    else:
        part = evs[first:first + LIB_HANDOFF_ROWS]
    o += [ep_tx(60, y, "DAY", 11, 800, EP_MUTED, font=EP_GN), ep_tx(120, y, "LEVEL", 11, 800, EP_MUTED, font=EP_GN),
          ep_tx(200, y, "EVENT, AS FIRST REPORTED", 11, 800, EP_MUTED, font=EP_GN), ep_tx(EP_W - 60, y, "WHERE · OUTLETS", 11, 800, EP_MUTED, "end", EP_GN)]
    y += 10
    shown = set()
    for i, x in enumerate(part):
        if y > EP_H - 130:
            break
        r1 = x.get("r1") or {}
        held = r1.get("level", "FLASH") not in ("FLASH", "IMMEDIATE")
        grp = "held" if held else "carried" if r1.get("member") == "carried-over" else ""
        if grp and grp not in shown:
            shown.add(grp)
            o.append(ep_tx(60, y + 18, "HELD AT PRIORITY: rated Flash or Immediate, the reported consequences do not reach it" if grp == "held"
                           else "CARRIED OVER: occurred before the week, reported or found in it", 11, 800, EP_SLATE, font=EP_GN))
            y += 26
        gl = r1.get("gloss") or ""
        rh = 36 if gl else 24
        o.append(f'<rect x="60" y="{y}" width="{EP_W - 120}" height="{rh}" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}"/>')
        fl = r1.get("level", x.get("level")) == "FLASH"
        head = x.get("headline") or ""
        room = 62
        t = r1.get("times") or {}
        day = datetime.fromtimestamp(t.get("event_day") or x.get("first_seen") or 0, TZ).strftime("%a %-d") + ("" if t.get("occurred") else "†")
        where = r1.get("country") or "–"
        where = where if r1.get("place_how") != "named" else f"named: {where}"
        o += [ep_tx(66, y + 17, day, 12, 700, EP_SLATE, font=EP_GN),
              ep_chip(118, y + 4, 66, 16, "#7A869A" if held else EP_ALERT if fl else EP_ACC, "PRIOR." if held else "FLASH" if fl else "IMMED.", 10),
              ep_tx(200, y + 17, head if len(head) <= room else head[:room - 1] + "…", 12.5, 400, EP_INK, font=EP_GN),
              ep_tx(EP_W - 66, y + 17, f"{where[:28]} · {th_indep(x)[0]}", 11.5, 600, EP_MUTED, "end", EP_GN)]
        if gl:
            o.append(ep_tx(200, y + 31, "Note: " + gl, 11, 400, EP_SLATE, font=EP_GN, style="italic"))
        y += rh
    left = len(evs) - first - (LIB_HANDOFF_ROWS if k > 1 else 0)
    if left > 0 and k == lib_handoff_pages(e):
        o.append(ep_tx(60, y + 22, f"and {left} more Immediate events in the weekly handoff.", 12.5, 400, EP_MUTED, font=EP_GN, style="italic"))
    o.append(ep_book_foot("Piquet's weekly handoff. Day it occurred († day first reported). Where it occurred ('named': only mentioned). "
                          "Levels held to reported consequences."))
    o.append("</svg>")
    return "".join(o)


# ---- the groups: what members gave, every group on one page; then two groups to a page, each with its globe
def lib_gave_rows(e):
    try:
        g = (enc_get(e["owner"], e["newest"]["eid"]).get("gave") or {})
    except Exception:
        return None
    return g if g.get("rows") else None


def gave_total(G):
    """A group's aid total and the line saying what it covers. Editions built since carry the total over every
    member's row; an older edition's rows were cut to the largest donors, so its sum is printed as those donors only."""
    from piquet.proseagg import coverage_line  # imported when called: defined later
    rows = G.get("rows") or []
    if G.get("total"):
        t = G["total"]
        cov = coverage_line({"complete": not G.get("missing"), "missing": G.get("missing") or [], "n_members": G.get("n_members") or len(rows),
                             "n_counted": G.get("n_counted") or len(rows)})
        return t["committed"], t["given"], cov
    return sum(r["committed"] for r in rows), sum(r["given"] for r in rows), f"the {len(rows)} largest donors among its members only"


def lib_gave_svg(no, asof):
    o = lib_paper(no, EP_BOOK, asof, "What members gave, every group")
    gs = [(e, lib_gave_rows(e)) for e in lib_groups()]
    gs = [(e, g) for e, g in gs if g]
    rel = next((g.get("release") for _, g in gs if g.get("release")), "")
    g, _ = ep_fit(60, 166, EP_W - 120, 48, f"Aid to Ukraine from each group's members, US$ bn (Kiel{', release ' + rel if rel else ''}, dollar sheet): allocated, against committed "
                  "(the lighter bar). Every member's row is added before the largest are named. Groups share members: never add these totals together.",
                  14, 400, EP_INK, maxlines=3, font=EP_SERIF)
    o.append(g)
    tots = [(e, g) + gave_total(g) for e, g in gs]
    top = max((t[2] for t in tots), default=1) or 1
    y, rh = 220, min(84, (EP_H - 130 - 220) / max(1, len(gs)))
    for e, g, com, giv, cov in tots:
        w = EP_W - 60 - 300 - 200
        o += [ep_tx(60, y + 20, e["name"], 17, 800, EP_NAVY, font=EP_GN),
              f'<rect x="300" y="{y + 6}" width="{w * com / top:.1f}" height="20" rx="3" fill="#C9D3DE"/><rect x="300" y="{y + 6}" width="{w * giv / top:.1f}" height="20" rx="3" fill="{EP_NAVY}"/>',
              ep_tx(EP_W - 60, y + 22, f"${giv:,.1f} of ${com:,.1f} bn", 14, 800, EP_INK, "end", EP_GN)]
        best = sorted(g["rows"], key=lambda r: -r["given"])[:3]
        line = "Most allocated: " + "; ".join(f"{r['donor']} ${r['given']:g}" for r in best) + f". Covers {cov}."
        ap = g.get("apart")
        if ap:
            line += f" {ap['donor']}: ${ap['given']:g} of ${ap['committed']:g} bn, not in the total."
        g_, _ = ep_fit(60, y + 32, EP_W - 120, max(18, rh - 36), line, 12.5, 400, EP_MUTED, maxlines=2, font=EP_GN)
        o.append(g_)
        y += rh
    o.append(ep_book_foot("Kiel Institute for the World Economy, Ukraine Support Tracker (sheet \"Country Summary ($)\"), through each group's own page."))
    o.append("</svg>")
    return "".join(o)


def lib_group_half(e, x, y, w, h, uid):
    """One group in half a page: its globe, its members, and its week in numbers."""
    try:
        ed = enc_get(e["owner"], e["newest"]["eid"])
    except Exception:
        ed = {}
    ms = ed.get("members") or []
    R = ed.get("reports") or {}
    r = min(h / 2 - 20, 150)
    # no globe without a roster: an empty globe would say the group has no members.
    o = [ep_globe(x + r + 10, y + h / 2, r, ms, "#4F6DB8", uid)] if ms else [ep_tx(x + r + 10, y + h / 2, "No member roster held", 14, 700, EP_MUTED, "middle", EP_GN)]
    tx = x + 2 * r + 40
    o.append(ep_tx(tx, y + 34, e["name"], 26, 800, EP_NAVY, font=EP_GN))
    ro = ed.get("roster") or {}
    from piquet.encscopes import grp_day  # imported when called: defined later
    line = (f"{len(ms)} states, an analytic grouping" if ed.get("analytic") else f"{len(ms)} members") + (f" as of {grp_day(ro['as_of'])}" if ro.get("as_of") else "")
    o.append(ep_tx(tx, y + 60, line, 14, 600, EP_MUTED, font=EP_GN))
    ls = ep_wrap(", ".join(ms), 12.5, x + w - tx, .55)[:6]
    o += [ep_tx(tx, y + 88 + i * 17, l_, 12.5, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(ls)]
    yy = y + 88 + len(ls) * 17 + 26
    if R.get("week") is not None:
        o += [ep_tx(tx, yy + 30, f"{R['week']:,}", 40, 800, EP_INK, font=EP_GN), ep_tx(tx, yy + 50, "reports naming it this week", 12.5, 700, EP_MUTED, font=EP_GN),
              ep_tx(tx + 220, yy + 30, f"{R.get('outlets', 0):,}", 40, 800, EP_INK, font=EP_GN), ep_tx(tx + 220, yy + 50, "outlets", 12.5, 700, EP_MUTED, font=EP_GN)]
        yy += 70
    for hd in (R.get("heads") or [])[:2]:
        if yy > y + h - 24:
            break
        t = f"{hd['title']} ({hd['source']})"
        ls = ep_wrap(t, 12.5, x + w - tx, .6)[:2]
        o += [ep_tx(tx, yy + 14 + i * 16, l_, 12.5, 400, EP_INK, font=EP_GN) for i, l_ in enumerate(ls)]
        yy += 16 * len(ls) + 8
    return "".join(o)


def lib_groups_svg(k, no, asof):
    gs = lib_groups()[k * LIB_GROUPS_PER_PAGE:(k + 1) * LIB_GROUPS_PER_PAGE]
    if not gs:
        raise LookupError("No such page.")
    o = lib_paper(no, EP_BOOK, asof, "Groups: " + " and ".join(e["name"] for e in gs))
    top, h = 170, (EP_H - 110 - 170) / LIB_GROUPS_PER_PAGE
    for i, e in enumerate(gs):
        if i:
            o.append(f'<line x1="60" y1="{top + i * h - 6:.1f}" x2="{EP_W - 60}" y2="{top + i * h - 6:.1f}" stroke="{EP_LINE}" stroke-width="1"/>')
        o.append(lib_group_half(e, 50, top + i * h, EP_W - 110, h - 16, f"{k}{i}"))
    o.append(ep_book_foot("Each group's members as its groups file lists them; reports are headlines Piquet read that name it."))
    o.append("</svg>")
    return "".join(o)


# ---- a command's forces page carries its cost ledger underneath, as many lines as fit
def lib_low(svg):
    low = 140.0
    for m in re.finditer(r'<(?:rect|image)\b[^>]*?\by="(-?[\d.]+)"[^>]*?\bheight="([\d.]+)"', svg):
        y, h = float(m.group(1)), float(m.group(2))
        if h < EP_H - 20 and y < EP_H - 100:
            low = max(low, y + h)
    for m in re.finditer(r'<text\b[^>]*?\by="([\d.]+)"', svg):
        y = float(m.group(1))
        if 130 < y < EP_H - 100:
            low = max(low, y + 6)
    return low


def lib_fold_cost(svg, owner, eid):
    try:
        rows = (enc_get(owner, eid).get("costs") or [])
    except Exception:
        rows = []
    if not rows:
        return svg
    top = lib_low(svg) + 30
    room = EP_H - 100 - top - 40
    n = int(room // 30)
    if n < 2:
        return svg
    o = [f'<line x1="36" y1="{top - 10:.1f}" x2="{EP_W - 36}" y2="{top - 10:.1f}" stroke="{EP_LINE}" stroke-width="1"/>',
         ep_tx(36, top + 16, "COST AND SUPPORT", 16, 800, EP_INK, font=EP_HF, extra='letter-spacing="1"'),
         ep_tx(EP_W - 36, top + 16, "AS GIVEN", 12, 800, EP_MUTED, "end", EP_GN, extra='letter-spacing="2"')]
    y = top + 30
    for i, (th, f, v, _s, _u) in enumerate(rows[:n]):
        o.append(f'<rect x="36" y="{y:.1f}" width="{EP_W - 72}" height="27" fill="{EP_CARD if i % 2 == 0 else "#FFFFFF"}"/>')
        lab = f"{th}: {f}"
        o.append(ep_tx(46, y + 18, lab if len(lab) <= 78 else lab[:77] + "…", 12.5, 600, EP_INK, font=EP_GN))
        o.append(ep_tx(EP_W - 46, y + 18, v if len(v) <= 30 else v[:29] + "…", 12.5, 800, EP_INK, "end", EP_GN))
        y += 30
    if len(rows) > n:
        o.append(ep_tx(36, y + 16, f"and {len(rows) - n} more lines in the source table.", 12, 400, EP_MUTED, font=EP_GN, style="italic"))
    at = svg.rfind("</svg>")
    out = svg[:at] + "".join(o) + svg[at:]
    # The lines it adds are claims of this page too, with their sources (F0): kept in the page's own metadata.
    from piquet.prosemr import mr_read_meta  # imported when called: the module is imported above for the others
    meta = mr_read_meta(svg) or {}
    meta["sources"] = list(meta.get("sources") or []) + [{"figure": f"{th}: {f}", "value": v, "source": s_, "url": u_} for th, f, v, s_, u_ in rows]
    return mr_with_meta(out, meta)


# Each actor's close-encounter pages sit in its own command's chapter, right after the theater they are about (Taiwan
# and China after Taiwan and the South China Sea, Russia and NATO after Russia and Ukraine), not in Events. The United
# States' pages stay in Events with the tally: its records span every command.
EC_CHAPTERS = (("china", "indopacom", "Taiwan", "China: close encounters"), ("taiwan", "indopacom", "Taiwan", "Taiwan: close encounters"),
               ("russia", "eucom", "Russia", "Russia: close encounters"), ("nato", "eucom", "Russia", "Russia and NATO: close encounters"))
EC_PAGE_ACTOR = {"ecnato": "nato", "ecallies": "nato"}


def ec_page_actor(key):
    """The actor an encounter page belongs to (ecact-china-2 -> china, ecnato -> nato), or ""."""
    m = re.fullmatch(r"ecact-([a-z]+)(?:-\d+)?", key or "")
    return m.group(1) if m else EC_PAGE_ACTOR.get(key or "", "")


def lib_place_encounters(plan):
    """The book's plan with each actor's encounter pages moved out of Events into its command's chapter (EC_CHAPTERS),
    as an entry of their own after the theater they are about (or at the chapter's end). The pages keep their ids, so
    they print and are edited exactly as before."""
    ev = next((i for i, (t, es, _w) in enumerate(plan) if any(e["kind"] == "themes" for e in es)), None)
    if ev is None:
        return plan
    title, es, wc = plan[ev]
    th = next(e for e in es if e["kind"] == "themes")
    pages = th["newest"]["pages"]
    plan = list(plan)
    moved = set()
    for actor, cid, anchor, name in EC_CHAPTERS:
        mine = [p for p in pages if ec_page_actor(p.get("key")) == actor]
        at = next((i for i, (t, _es, _w) in enumerate(plan) if t.startswith(f"{cid.upper()}: ")), None)
        if not mine or at is None:
            continue
        ct, ces, cwc = plan[at]
        sub = dict(th, name=name, actors=[], earlier=[], text={}, signals={}, encounters=actor,
                   newest={k: v for k, v in th["newest"].items() if k != "sid0"} | {"pages": mine})
        ces = list(ces)
        after = max((i for i, e in enumerate(ces) if e["kind"] == "theaters" and anchor in (e.get("actors") or [])), default=None)
        last = max((i for i, e in enumerate(ces) if e.get("encounters")), default=None)      # beside the ones placed before it
        pos = (last + 1) if last is not None and (after is None or last >= after) else (after + 1) if after is not None else len(ces)
        ces.insert(pos, sub)
        plan[at] = (ct, ces, cwc)
        moved |= {p.get("key") for p in mine}
    if moved:
        rest = [p for p in pages if p.get("key") not in moved]
        th2 = dict(th, newest=dict(th["newest"], pages=rest))
        es2 = [th2 if e is th else e for e in es if not (e is th and not rest)]
        plan[ev] = (title, es2, wc)
    return plan


def lib_book():
    """The book: {asof, sheets: [{id, title, chapter, entry}], parts: [{title, chapters: [{n, title, start, entries}]}]},
    page numbers the sheets' places. Kept until an edition file changes."""
    key = tuple(lib_files())
    if _LIB["key"] == key and _LIB["book"]:
        return _LIB["book"]
    if th_refresh_newest():
        key = tuple(lib_files())
    from piquet.balance import counts_country  # imported when called: defined later
    ents = lib_trim(lib_entries())
    aor = lib_aor()
    sheets, chapters = [], []
    front = [("fm:cover", "Cover"), ("fm:title", "Title page"), ("fm:imprint", "About this edition")]
    n_pg = sum(len(e["newest"]["pages"]) for e in ents)
    # Chapters first (the contents need their page numbers), then the front matter is counted ahead of them.
    # Command-led: Events first, then each combatant command with its theaters under it (the
    # command whose area holds most of a theater's countries, or the theater's own "command" in conflicts.json for one
    # with none, such as the sea lanes), then organizations and the profiles.
    home = {}
    for e in ents:
        if e["kind"] == "theaters":
            t = next((x for x in theaters_all() if x.get("id") == e["owner"]), None) or {}
            cs = set(t.get("countries") or [])
            cid = max((r[0] for r in LIB_REGIONS), key=lambda r: len(aor.get(r, set()) & cs))
            home.setdefault(t.get("command") or (cid if aor.get(cid, set()) & cs else ""), []).append(e)
    plan = [(title, [e for e in ents if e["kind"] == k], False) for k, title in LIB_PARTS if k == "themes"]
    used = set()
    for cid, name in LIB_REGIONS:
        cmd = [e for e in ents if e["kind"] == "commands" and e["owner"] == f"c:{cid}"]
        ths = sorted(home.get(cid, []), key=lambda e: e["name"].lower())
        used |= {e["owner"] for e in cmd}
        if cmd or ths:
            plan.append((f"{cid.upper()}: {name}", cmd + ths, True))
    if home.get(""):
        plan.append(("Other theaters", home[""], True))
    rest = [e for e in ents if e["kind"] == "commands" and e["owner"] not in used]
    if rest:
        plan.append(("Other commands", rest, False))
    plan += [(title, [e for e in ents if e["kind"] == k], False) for k, title in LIB_PARTS if k in ("groups", "stories")]
    plan = lib_place_encounters(plan)
    # Each country once: in its own region's chapter when the book has one, else the first chapter that names it.
    region_of = {}
    for title, es, with_countries in plan:
        if with_countries:
            for e in es:
                for c in e["actors"]:
                    own = next((f"{cid.upper()}: {nm}" for cid, nm in LIB_REGIONS if c in aor.get(cid, set())), None)
                    region_of.setdefault(c, own if own in {t_ for t_, _, _ in plan} else title)
    body = []
    for title, es, with_countries in plan:
        if not es:
            continue
        ch = {"n": len(chapters) + 1, "title": title, "entries": [], "countries": []}
        body.append((f"ch:{ch['n']}", f"Chapter {ch['n']}: {title}", ch["n"], ""))
        for e in es:
            body += [(lib_sid(e, p), p["title"], ch["n"], e["owner"]) for p in e["newest"]["pages"]]
            ch["entries"].append(e)
        if with_countries and LIB_COUNTRY_PAGES:
            seen = []
            for e in es:
                for c in e["actors"]:
                    if c not in seen:
                        seen.append(c)
            for c in [c for c in seen if region_of.get(c) == title]:
                try:
                    if lib_current(counts_country(c), datetime.now(TZ).year):
                        ch["countries"].append(c)
                        body.append((f"cd:{c}", f"{c}: data", ch["n"], ""))
                except LookupError:
                    pass
        chapters.append(ch)
    # Contents: each row says what its pages hold (what was the Reference guide: one list, not a contents
    # page and a guide facing it row for row). No figures list, no rear index.
    n_toc = lib_toc_pages(sum(1 + len(c["entries"]) + len(c["countries"]) for c in chapters) + 1 + 4)
    front += [(f"fm:toc:{i + 1}", "Contents") for i in range(n_toc)]
    bluf = lib_bluf(ents, n_pg, datetime.fromtimestamp(max([e["newest"]["at"] for e in ents] or [time.time()]), TZ))
    front += [("fm:intro" if i == 0 else f"fm:intro:{i + 1}", "Bottom line up front") for i in range(len(bluf))] + [("fm:trends", "Signals this week")]
    back = [("ref:notes", "How this book is made"), ("ref:abbr", "Abbreviations"), ("ref:lined", "Notes")]    # the ruled page last
    sheets = [{"id": i, "title": t, "chapter": 0, "entry": ""} for i, t in front]
    sheets += [{"id": i, "title": t, "chapter": c, "entry": o} for i, t, c, o in body]
    sheets += [{"id": i, "title": t, "chapter": -1, "entry": ""} for i, t in back]
    sheets = spread_order(sheets, lambda s_: spread_family(s_["id"]), zone=lambda s_: s_["chapter"],
                          fixed=lambda s_: s_["id"] == "fm:cover" or s_["id"].startswith(("ch:", "ref:")),
                          filler=lambda k, s_: {"id": f"fm:notes~{k}", "title": "Notes", "chapter": s_["chapter"], "entry": ""})
    no = {s["id"]: k + 1 for k, s in enumerate(sheets)}
    for ch in chapters:
        ch["start"] = no[f"ch:{ch['n']}"]
        for e in ch["entries"]:
            e["start"] = no[e["newest"]["sid0"]] if e["newest"].get("sid0") else no[lib_sid(e, e["newest"]["pages"][0])]
        ch["country_pages"] = {c: no[f"cd:{c}"] for c in ch["countries"]}
    asof = max([e["newest"]["at"] for e in ents] or [0])
    book = {"asof": asof, "n_pages": len(sheets), "n_entries": len(ents), "n_drawn": n_pg, "sheets": sheets, "chapters": chapters,
            "parts": [{"title": "Entries", "chapters": [c["n"] for c in chapters]}, {"title": "Reference", "chapters": []}],
            "back_start": no["ref:notes"], "bluf": bluf}
    book["stale"] = sorted(e["name"] for e in ents if (e["newest"].get("rules") or 0) < ENC_RULES)   # drawn before the current rules
    _LIB.update(key=key, book=book)
    return book


def lib_prefs(svg, b):
    """A page reference (data-pref="owner|key", "see Korean Peninsula") as the page the book puts that entry's page on:
    "p. 23". One the book does not have keeps its words."""
    if "data-pref=" not in svg:
        return svg
    at = {}
    for k, s_ in enumerate(b["sheets"]):
        if s_["id"].startswith("pg:"):
            owner, _eid, key = s_["id"][3:].split("|")
            at.setdefault(f"{owner}|{key}", k + 1)
    return re.sub(r'(<text [^>]*data-pref="([^"]+)"[^>]*>)([^<]*)(</text>)',
                  lambda m: f"{m.group(1)}p. {at[html.unescape(m.group(2))]}{m.group(4)}" if html.unescape(m.group(2)) in at else m.group(0), svg)


def lib_view():
    """The Encyclopedia page: the book's contents, each sheet's place, and earlier editions under each entry."""
    b = lib_book()
    chs = [{"n": c["n"], "title": c["title"], "start": c["start"],
            "entries": [{"owner": e["owner"], "name": e["name"], "kind": e["kind"], "start": e["start"], "label": e["newest"]["label"],
                         "pages": len(e["newest"]["pages"]), "earlier": e["earlier"]} for e in c["entries"]],
            "countries": [{"name": k, "start": v} for k, v in c["country_pages"].items()]} for c in b["chapters"]]
    return {"asof": b["asof"], "n_pages": b["n_pages"], "n_entries": b["n_entries"], "n_drawn": b["n_drawn"], "chapters": chs,
            "sheets": [{"id": s["id"], "title": s["title"], "chapter": s["chapter"], "entry": s["entry"]} for s in b["sheets"]], "back_start": b["back_start"],
            "rebuild": dict(ENC_REBUILD), "stale": b.get("stale", []), "editions": lib_editions(),
            "weekly": lib_weekly_view(), "monthly": {"label": lib_month_label(b), "last": (kv_get(LIB_MONTHLY_KEY) or {}).get("label") or ""}}


def lib_weekly_view():
    try:
        w = lib_weekly()
    except (LookupError, ValueError):
        return None
    return {"label": w["label"], "pages": len(w["ids"]), "changed": w["n_changed"], "same": len(w["same"])}


class _LibD:
    def __init__(self, name, asof):
        self.name, self.end = name, datetime.fromtimestamp(asof or time.time(), TZ)


def lib_paper(no, name, asof, title=None):
    o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="{EP_PAPER}"/>', ep_book_head(_LibD(name, asof), no)]
    if title:
        # One line inside the margins: a long heading (two groups' names) is set smaller, down to half, never off the page.
        g, _ = ep_fit(60, 82, EP_W - 120, 50, title, 40, 800, EP_NAVY, maxlines=1, shrink=.5)
        o += [g, f'<line x1="60" y1="138" x2="{EP_W - 60}" y2="138" stroke="{EP_NAVY}" stroke-width="1.2"/>']
    return o


def lib_page_svg(sid):
    """One sheet of the book as an SVG page; LookupError for one the book does not have."""
    b = lib_book()
    full = sid
    sid, ed = lib_base(sid), (sid.split("~", 1)[1] if "~" in sid and str(sid).startswith("fm:") else "")
    no = next((k + 1 for k, s in enumerate(b["sheets"]) if s["id"] == full), None) or next((k + 1 for k, s in enumerate(b["sheets"]) if s["id"] == sid), None)
    if sid == "fm:notes" and not no:
        no = 0                          # a pick's own Notes page: lined, unnumbered
    if sid.startswith("fm:changed:") and sid[11:].isdigit():
        no = 3 + int(sid[11:])          # after the cover, title page and About page, as the Weekly prints them
    if no is None:
        raise LookupError("No such page in the book.")
    _Ck.boxes, _Ck.pics, _Ck.ids, _Ck.pre = [], [], 0, "lib"
    asof = b["asof"]
    day = datetime.fromtimestamp(asof or time.time(), TZ)
    yr = day.year
    if sid.startswith("ho:"):
        owner, eid, k = sid[3:].split("|")
        return lib_handoff_svg(owner, eid, int(k), no, asof)
    if sid == "gx:gave":
        return lib_gave_svg(no, asof)
    if sid.startswith("gp:"):
        return lib_groups_svg(int(sid[3:]), no, asof)
    if sid.startswith("pg:"):
        owner, eid, key = sid[3:].split("|")
        svg = enc_page_svg(owner, eid, key)
        if key == "cforces":
            svg = lib_fold_cost(svg, owner, eid)
        # The edition's own page number becomes the book's, and a reference to another entry's page its number.
        svg = re.sub(r'(<text [^>]*data-pno="1"[^>]*>)(\d+)(</text>)', lambda m: f"{m.group(1)}{no}{m.group(3)}", svg, count=1)
        return lib_prefs(svg, b)
    if sid == "fm:cover":
        # The name at the top, Piquet's mark large in the space under it, the sections at the foot: nothing else.
        o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="{EP_NAVY}"/>']
        o += [f'<rect x="90" y="110" width="90" height="9" fill="{EP_ACC}"/>',
              ep_tx(90, 230, EP_BOOK, 120, 800, "#FFFFFF", font=EP_GN, extra='letter-spacing="2"'),
              ep_tx(90, 278, EP_BOOK_FULL, 26, 700, "#FFFFFF", font=EP_GN),
              ep_tx(90, 312, EP_BOOK_TAG, 22, 400, "#FFFFFF", font=EP_GN, style="italic", extra='opacity=".8"'),
              ep_tx(90, 368, f"Weekly, {lib_weekly()['label']}" if ed == "weekly" else f"Monthly, {lib_month_label(b)}" if ed == "monthly" else f"Edition of {day.day} {day:%B %Y}", 22, 700, "#FFFFFF", font=EP_GN),
              ep_tx(90, 400, (f"{lib_n(len(lib_weekly()['ids']), 'page')} · {lib_n(lib_weekly()['n_changed'], 'entry')} changed · the rest listed inside" if ed == "weekly" else
                              f"{lib_n(b['n_entries'], 'entry')} · {lib_n(b['n_pages'], 'numbered page')} · source tables in the companion"), 20, 400, "#FFFFFF", font=EP_GN, extra='opacity=".75"'),
              piquet_mark("logo.svg", (EP_W - 500) // 2, 450, 500)]
        x, y = 90, 1040      # the book's sections as tags, wrapping
        for ch in b["chapters"]:
            w = 30 + len(ch["title"]) * 8.4
            if x + w > EP_W - 90:
                x, y = 90, y + 38
            if y > 1100:
                break
            o.append(f'<rect x="{x}" y="{y - 20}" width="{w:.1f}" height="28" rx="14" fill="none" stroke="#FFFFFF" stroke-opacity=".55"/>'
                     + ep_tx(x + 12, y - 1, ch["title"], 14, 600, "#FFFFFF", font=EP_GN))
            x += w + 10
        bad = claims_flagged(b)
        if bad:     # acceptance test 8: a layout proof until the figures marked wrong are fixed and checked again
            o.append(f'<rect x="90" y="930" width="{EP_W - 180}" height="54" fill="{EP_ALERT}"/>'
                     + ep_tx(110, 965, f"LAYOUT PROOF: {bad} figure{'' if bad == 1 else 's'} marked contradicted, misleading or not reproducible", 18, 800, "#FFFFFF", font=EP_GN))
        o += [ep_tx(90, 1160, "Drawn by Piquet from open sources", 15, 400, "#FFFFFF", font=EP_GN, extra='opacity=".8"'), "</svg>"]
        return "".join(o)
    if sid == "fm:title":
        o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="{EP_PAPER}"/>', f'<rect x="90" y="380" width="70" height="7" fill="{EP_ACC}"/>',
             ep_tx(90, 470, EP_BOOK, 96, 800, EP_NAVY, font=EP_GN, extra='letter-spacing="2"'),
             ep_tx(90, 512, EP_BOOK_FULL, 24, 700, EP_NAVY, font=EP_GN),
             ep_tx(90, 544, EP_BOOK_TAG, 20, 400, EP_SLATE, font=EP_GN, style="italic"),
             ep_tx(90, 586, f"Edition of {day.day} {day:%B %Y}", 22, 700, EP_SLATE, font=EP_GN),
             ep_para(90, 636, "Every page this Piquet instance has drawn, gathered into one book: its theaters, commands, groups and profiles"
                              + (", with a data page for each country it holds counts for." if lib_has_cd(b) else "."), 18, EP_W - 200, 26, font=EP_SERIF)[0], "</svg>"]
        return "".join(o)
    if sid == "fm:imprint":
        o = lib_paper(no, EP_BOOK, asof, "About this edition")
        o.append(ep_para(60, 190, (f"This Weekly of {EP_BOOK}, the {EP_BOOK_FULL}, holds the week's events and every page whose figures changed since its entry's "
                                   f"edition before, as of {day.day} {day:%B %Y}. Page numbers are the full book's; What changed names each entry left out and its page"
                                   if ed == "weekly" else
                                   f"This {'Monthly' if ed == 'monthly' else 'edition'} of {EP_BOOK}, the {EP_BOOK_FULL}, gathers every page this Piquet instance has drawn from its own editions, "
                                   f"as of {day.day} {day:%B %Y}: {lib_n(b['n_entries'], 'entry')}, {lib_n(b['n_drawn'], 'drawn page')}")
                                  + (", and a data page for each country with counts." if lib_has_cd(b) and ed != "weekly" else ".")
                                  + (f" {len(b.get('stale') or [])} entr{'ies were' if len(b.get('stale') or []) != 1 else 'y was'} drawn before the current drawing rules and may"
                                     f" carry figures since corrected: {lib_more(b.get('stale') or [], 6)}." if b.get("stale") else ""),
                         17, EP_W - 120, 25, font=EP_SERIF)[0])
        # The sources this book's pages cite, by name, counted by pages: nothing listed that no page cites. Piquet's
        # own summaries of a record count for the record's source; its own counts and sums are one line.
        cnt = {}
        held = set(lib_weekly()["ids"]) if ed == "weekly" else None
        for ch in b["chapters"]:
            for e in ch["entries"]:
                for p_ in e["newest"]["pages"]:
                    if held is not None and lib_sid(e, p_) not in held:
                        continue
                    for nm in {lib_src_name(nm) for nm, _u in p_.get("sources") or []} - {""}:
                        cnt[nm] = cnt.get(nm, 0) + 1
        named = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0].lower()))
        o.append(ep_tx(60, 330, "SOURCES THE PAGES CITE", 13, 800, EP_NAVY, font=EP_GN, extra='letter-spacing="1.5"'))
        o.append(ep_para(60, 352, "Each source with the number of pages citing it. Country data pages cite the Counts page's sources at their foot.", 12.5, EP_W - 120, 17, fill=EP_MUTED, font=EP_GN)[0])
        # two columns down to the foot's room; a long name set smaller, then on two lines, never cut
        y0, step, bottom, cw = 400, 19, EP_H - 190, 370
        cols, col, yy, shown = [[], []], 0, y0, 0
        for k, v in named:
            size = 12.5
            while len(k) * size * .53 > cw and size > 11:
                size -= .5
            lines = [k] if len(k) * size * .53 <= cw else lib_wrap2(k, int(cw / (size * .53)))
            h = step * len(lines)
            if yy + h - step > bottom:
                if col == 1:
                    break
                col, yy = 1, y0
            cols[col].append((yy, lines, size, v))
            yy += h
            shown += 1
        for c, items in enumerate(cols):
            x = 60 + c * 410
            for yy, lines, size, v in items:
                for j, ln in enumerate(lines):
                    o.append(ep_tx(x, yy + j * step, ln, size, 400, EP_INK, font=EP_GN))
                o.append(ep_tx(x + 380, yy, str(v), 12.5, 700, EP_MUTED, "end", EP_GN))
        y = max([it[0] + step * len(it[1]) for c_ in cols for it in c_] + [y0]) + 6
        if len(named) > shown:
            o.append(ep_tx(60, y, f"and {len(named) - shown} more, each in its page's source table.", 12.5, 400, EP_MUTED, font=EP_GN, style="italic"))
            y += 20
        o.append(ep_para(60, y + 30, GFX_DISCLAIMER + " Built by Piquet; no figure in it was written by hand at build time.", 15, EP_W - 120, 21, weight=700, font=EP_GN)[0])
        o.append("</svg>")
        return "".join(o)
    if sid.startswith("fm:changed:"):
        # What changed: each entry this Weekly prints, at its page; then each left out, the week its figures last
        # changed and its page in the Monthly (or the full book before any Monthly is printed).
        k, w = int(sid.rsplit(":", 1)[1]), lib_weekly()
        part = lib_weekly_rows(w)[(k - 1) * LIB_TOC_ROWS:k * LIB_TOC_ROWS]
        o = lib_paper(no, EP_BOOK, asof, "What changed this week" + ("" if k == 1 else " (continued)"))
        y = 190
        for kind, _txt, pg, line in part:
            if kind == "part":
                y += 8
                o.append(ep_tx(60, y, _txt.upper(), 14, 800, EP_SLATE, font=EP_GN, extra='letter-spacing="1.5"'))
            else:
                size, x = 14, 84
                room = int((EP_W - 140 - x) / (size * .53))
                while len(line) > room and size > 12.5:
                    size -= .5
                    room = int((EP_W - 140 - x) / (size * .53))
                lab = line if len(line) <= room else line[:room - 1] + "…"
                o.append(ep_tx(x, y, lab, size, 400, EP_INK, font=EP_GN))
                if pg:
                    x1 = x + len(lab) * size * .6 + 10
                    if x1 < EP_W - 120:
                        o.append(f'<line x1="{x1:.1f}" y1="{y - 3}" x2="{EP_W - 110}" y2="{y - 3}" stroke="#8A8578" stroke-width="1.5" stroke-dasharray="1.5 4"/>')
                    o.append(ep_tx(EP_W - 60, y, str(pg), size, 700, EP_INK, "end", EP_GN))
            y += 23
        o.append("</svg>")
        return "".join(o)
    if sid.startswith("fm:toc:"):
        # Contents: each chapter with its count of entries, each entry with what its pages hold (its edition, how many
        # pages, its maps and ledgers), so a reader finds a map or a ledger without a separate index.
        k, ref = int(sid.rsplit(":", 1)[1]), True
        part = lib_toc_part(lib_toc_rows(b), k)
        o = lib_paper(no, EP_BOOK, asof, "Contents" + ("" if k == 1 else " (continued)"))
        # each row's lines first (a long one set smaller, then on two lines, never cut), then the spacing closed up
        # just enough for the page to hold them all
        laid = []
        for kind, txt, pg, what in part:
            if kind == "part":
                laid.append((kind, [txt.upper()], 14, 800, EP_SLATE, 60, pg, 31))
                continue
            size, wt, col, x = (17, 800, EP_NAVY, 60) if kind == "ch" else (14, 400, EP_MUTED, 84)
            lab = (what if ref else txt) or ""
            if ref and kind == "ch":
                lab = txt.split("  ", 1)[-1] + (f" - {what}" if what else "")
            room = int((EP_W - 140 - x) / (size * .53))
            while len(lab) > room and size > 12:          # a long label is set smaller before it ever takes two lines
                size -= 1
                room = int((EP_W - 140 - x) / (size * .53))
            laid.append((kind, lib_wrap2(lab, room), size, wt, col if not ref or kind == "ch" else EP_INK, x, pg, 27 if kind == "ch" else 23))
        natural = sum(st * (1 + .8 * (len(ls) - 1)) for _k, ls, _s, _w, _c, _x, _p, st in laid)
        f = min(1.0, (EP_H - 100 - 190) / natural) if natural else 1.0
        y = 190
        for kind, lines, size, wt, col, x, pg, st in laid:
            if kind == "part":
                y += 8 * f
            size = size if f >= .9 else max(12, round(size * (f + .1) * 2) / 2)
            for j, ln in enumerate(lines):
                o.append(ep_tx(x, y + j * st * .8 * f, ln, size, wt, col, font=EP_GN))
            if pg:
                last = lines[-1]
                ly = y + (len(lines) - 1) * st * .8 * f
                x1 = x + len(last) * size * (.7 if last.isupper() else .56 if wt >= 700 else .52) + 8
                if x1 < EP_W - 120:
                    o.append(f'<line x1="{x1:.1f}" y1="{ly - 3:.1f}" x2="{EP_W - 110}" y2="{ly - 3:.1f}" stroke="#8A8578" stroke-width="1.5" stroke-dasharray="1.5 4"/>')
                o.append(ep_tx(EP_W - 60, ly, str(pg), size, 700, EP_INK, "end", EP_GN))
            y += (st - (8 if kind == "part" else 0)) * f * (1 + .8 * (len(lines) - 1))
        o.append("</svg>")
        return "".join(o)
    if sid == "fm:intro" or sid.startswith("fm:intro:"):
        k = 0 if sid == "fm:intro" else int(sid.rsplit(":", 1)[1]) - 1
        o = lib_paper(no, EP_BOOK, asof, "Bottom line up front" if k == 0 else "Bottom line up front, continued")
        o.append(lib_flow((b.get("bluf") or [[]])[k], 190, EP_H - 90, 15, 21))
        o.append("</svg>")
        return "".join(o)
    if sid == "fm:trends":
        o = lib_paper(no, EP_BOOK, asof, "Signals this week")
        ents = sorted([e for ch in b["chapters"] for e in ch["entries"] if e.get("signals")], key=lambda e: e["kind"] != "theaters")
        cards = []
        for k in LIB_SIGNALS:
            items = []
            for e in ents:
                sg = (e["signals"] or {}).get(k) or {}
                if sg.get("week"):
                    items.append((e["name"], ep_nice(sg["week"]), f"{ep_nice(sg['prev'])} the week before" if sg.get("prev") is not None else ""))
            if items:
                lab = (SIG_LABEL.get(k) or (k,))[0]
                cards.append((lab[:1].upper() + lab[1:], items[:6]))
        if not cards:
            o.append(ep_tx(60, 200, "No weekly signals held yet.", 16, 400, EP_MUTED, font=EP_SERIF))
        cw, y_col = (EP_W - 150) / 2, [176, 176]
        for title, items in cards:
            col = 0 if y_col[0] <= y_col[1] else 1
            x, y = 60 + col * (cw + 30), y_col[col]
            h = 44 + 24 * len(items) + 8
            if y + h > EP_H - 90:
                continue
            o.append(f'<rect x="{x}" y="{y}" width="{cw:.1f}" height="{h}" rx="4" fill="#FFFFFF" stroke="{EP_LINE}"/>'
                     f'<rect x="{x}" y="{y}" width="5" height="{h}" rx="2" fill="{EP_ACC}"/>' + ep_tx(x + 18, y + 27, title, 16, 800, EP_NAVY, font=EP_GN))
            for i, (nm, v, pv) in enumerate(items):
                yy = y + 54 + i * 24
                nm = nm if len(nm) <= 30 else nm[:29] + "…"
                o += [ep_tx(x + 18, yy, nm, 13, 400, EP_INK, font=EP_GN), ep_tx(x + cw - 120, yy, v, 14, 800, EP_INK, "end", EP_GN)]
                if pv:
                    o.append(ep_tx(x + cw - 14, yy, pv.replace(" the week before", " before"), 11.5, 400, EP_MUTED, "end", EP_GN))
            y_col[col] = y + h + 18
        o.append("</svg>")
        return "".join(o)
    if sid.startswith("ch:"):
        n_ = int(sid[3:])
        ch = next(c_ for c_ in b["chapters"] if c_["n"] == n_)
        kind = "Theaters" if ch["countries"] or any(e["kind"] == "theaters" for e in ch["entries"]) else ch["title"]
        o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(_LibD(ch["title"], asof), no),
             f'<rect x="0" y="70" width="{EP_W}" height="250" fill="{EP_NAVY}"/>',
             ep_tx(EP_W - 60, 290, f"{n_:02d}", 170, 800, EP_ACC, "end", EP_GN, extra='opacity=".9"'),
             ep_tx(60, 140, kind.upper(), 14, 800, EP_ACC, font=EP_GN, extra='letter-spacing="2"'),
             # The title keeps clear of the chapter's numeral: fitted to the room left of it, two lines if it must.
             ep_fit(60, 150, EP_W - 60 - 220 - 60, 84, ch["title"], 44, 800, "#FFFFFF", valign="middle", maxlines=2)[0],
             ep_tx(60, 262, lib_n(len(ch['entries']), 'entry') + (f" · {lib_n(len(ch['countries']), 'country data page')}" if ch["countries"] else ""), 17, 400, "#FFFFFF", font=EP_GN)]
        cmd = next((e for e in ch["entries"] if e["kind"] == "commands"), None)
        if cmd:
            return lib_cmd_chapter(ch, cmd, o, no, asof)
        o.append(ep_tx(60, 380, "Bottom line", 18, 800, EP_NAVY, font=EP_GN))
        yy = 404
        for e in ch["entries"]:
            t = e.get("text") or {}
            sg = e.get("signals") or {}
            got = [(sg.get(k) or {}).get("week") for k in ("events", "strikes", "killed")]
            sig = (", ".join(f"{ep_nice(v)} {w}" for v, w in zip(got, ("events", "strike events", "killed in the reports Piquet read")) if v) + " in the week") if any(got) else ""
            line_ = t.get("strike_lead") or t.get("loss_lead") or sig or f"{lib_n(len(e['newest']['pages']), 'page')}, {e['newest']['label']}."
            if e.get("owner") == TH_OWNER:      # weekly snapshots: what was known at the week's end, not today's state
                line_ += " Each page is what Piquet knew at the week's end; an event page adds what it has read since."
            ls = ep_wrap(line_, 14, 470, .52)[:3]
            h = 26 + len(ls) * 19
            if yy + h > EP_H - 110:
                break
            o.append(f'<rect x="60" y="{yy}" width="520" height="{h}" rx="4" fill="{EP_CARD}"/><rect x="60" y="{yy}" width="4" height="{h}" fill="{EP_ACC}"/>'
                     + ep_tx(76, yy + 19, e["name"], 13.5, 800, EP_NAVY, font=EP_GN))
            o += [ep_tx(76, yy + 38 + i * 19, l_, 14, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(ls)]
            yy += h + 10
        o.append(ep_tx(620, 380, "Entries", 18, 800, EP_NAVY, font=EP_GN))
        yy = 410
        for nm, pg in [(e["name"], e["start"]) for e in ch["entries"]] + [(f"{c_}: data", p_) for c_, p_ in ch["country_pages"].items()]:
            if yy > EP_H - 110:
                break
            w = 14 + 8.5 * len(str(pg))
            o += [ep_tx(620, yy, (nm if len(nm) <= 22 else nm[:21] + "…"), 13.5, 400, EP_INK, font=EP_GN),
                  f'<rect x="{EP_W - 60 - w:.1f}" y="{yy - 15}" width="{w:.1f}" height="20" rx="3" fill="{EP_NAVY}"/>',
                  ep_tx(EP_W - 60 - w / 2, yy, str(pg), 12, 800, "#FFFFFF", "middle", EP_GN)]
            yy += 25
        o += [ep_book_foot("the section's entries, each page's own sources at its foot."), "</svg>"]
        return "".join(o)
    if sid.startswith("cd:"):
        ch = next((c for c in b["chapters"] if sid[3:] in c["country_pages"]), None)
        return lay_country_data(sid[3:], no, ch["title"] if ch else EP_BOOK, asof)
    if sid == "ref:notes":
        o = lib_paper(no, EP_BOOK, asof, "How this book is made")
        o.append(lib_flow(list(LIB_NOTES), 190, EP_H - 90, 15, 21, cols=1))     # across the page, not a left column
        o.append("</svg>")
        return "".join(o)
    if sid == "ref:abbr":
        o = lib_paper(no, EP_BOOK, asof, "Abbreviations")
        y = 190
        for a, t in LIB_ABBR:
            o += [ep_tx(60, y, a, 15, 800, EP_NAVY, font=EP_GN), ep_tx(190, y, t, 15, 400, EP_INK, font=EP_SERIF)]
            y += 26
        o.append("</svg>")
        return "".join(o)
    if sid in ("ref:lined", "fm:notes"):
        o = lib_paper(no or None, EP_BOOK, asof, "Notes")
        o += [f'<line x1="60" y1="{y}" x2="{EP_W - 60}" y2="{y}" stroke="#B8B0A0" stroke-width="1"/>' for y in range(210, EP_H - 80, 34)]
        o.append("</svg>")
        return "".join(o)
    raise LookupError("No such page in the book.")


LIB_MAP_RX = re.compile(r"\bmaps?\b|sites|48 hours", re.I)
LIB_LEDGER_RX = re.compile(r"ledger|figure by figure|compared|costs?\b|spending|aid\b", re.I)


def lib_ref_text(e):
    """What an entry's pages hold, for the Contents: its edition, how many pages, and its maps and ledgers."""
    ts = [p["title"] for p in e["newest"]["pages"] if p.get("key") not in ("gpair", "ggaveall")]
    if e["kind"] == "groups":
        return f"{e['newest']['label']}: its globe, members and week, on a page shared with another group"
    maps = sum(1 for t in ts if LIB_MAP_RX.search(t))
    ledg = sum(1 for t in ts if LIB_LEDGER_RX.search(t) and not LIB_MAP_RX.search(t))
    bits = [f"{len(ts)} page{'' if len(ts) == 1 else 's'}"] + ([f"{maps} map{'' if maps == 1 else 's'}"] if maps else []) + \
        ([f"{ledg} ledger{'' if ledg == 1 else 's'}"] if ledg else [])
    return f"{e['newest']['label']}: " + ", ".join(bits)


def lib_more(names, n):
    """'A, B, C, and 4 more': the first n names and how many others, never cut off mid-list."""
    return ", ".join(names[:n]) + (f", and {len(names) - n} more" if len(names) > n else "")


def lib_src_name(nm):
    """A source as the imprint lists it: what it is, without the page's working notes. Piquet's summary or account of
    a record is the record's source; an archive copy, an outlet that relayed it or a date in brackets is the page's
    detail; Piquet's own counts, sums and lines are one entry."""
    nm = str(nm or "").strip()
    m = re.match(r"Piquet's (?:account|summary) of the record \((.+)\)$", nm)
    if m:
        nm = m.group(1)
    elif nm.startswith("Piquet") or nm.lower().startswith("piquet's"):
        return "Piquet's own counts and sums"
    elif nm == "the report it is headlined from":
        return "News reports, each at its headline"
    nm = nm.split(" (", 1)[0]
    return re.sub(r",\s*(?:as of\s*)?\d{4}(?:-\d{2}){0,2}$", "", nm).strip(" ,")


def lib_wrap2(text, room):
    """A label on at most two lines of room characters, broken between words; the second line takes the rest."""
    if len(text) <= room:
        return [text]
    cut = text.rfind(" ", 0, room + 1)
    cut = cut if cut > room // 3 else room
    return [text[:cut].rstrip(), text[cut:].strip()]


def lib_toc_rows(b):
    """The Contents rows: (kind, short text, page, the line shown: what the pages hold)."""
    rows = [("part", "Entries", None, "")]
    for ch in b["chapters"]:
        n = len(ch["entries"]) + len(ch["countries"])
        rows.append(("ch", f"{ch['n']}  {ch['title']}", ch["start"], f"{n} entr{'y' if n == 1 else 'ies'}"))
        # In the order they print: the facing-pages rule can move a single page past the pages after it.
        rows += [("en", e["name"], e["start"], f"{e['name']}, {lib_ref_text(e)}") for e in sorted(ch["entries"], key=lambda e: e["start"] or 0)]
        rows += [("en", f"{c}: data", p, f"{c}: country data, the newest year of each count, with sources") for c, p in ch["country_pages"].items()]
    bs = b["back_start"]
    rows += [("part", "Reference", None, ""), ("ch", "How this book is made", bs, "methods and evidence levels"),
             ("ch", "Abbreviations", bs + 1, "terms and acronyms"), ("ch", "Notes", bs + 2, "a ruled page for your notes")]
    return rows


def lib_words(n):
    w = ("One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve")
    return w[n - 1] if 1 <= n <= len(w) else str(n)


LIB_BLUF_UN = re.compile(r": [1-9]\d* Security Council meetings? on it")
LIB_BLUF_WAIT = re.compile(r", and \d+ more under \u201c[^\u201d]*\u201d(?: and other headings)? whose subjects? the UN Library (?:has not listed yet|did not list)")


def lib_n(n, noun):
    """'1 entry', '3 entries', '1 drawn page', '2 drawn pages' (number agrees with its noun)."""
    pl = noun[:-1] + "ies" if noun.endswith("y") and noun[-2:-1] not in "aeiou" else noun + "s"
    return f"{n:,} {noun if n == 1 else pl}"


def lib_has_cd(b):
    """Whether the book holds any country data page (never promise a section it does not hold)."""
    return any(ch.get("countries") for ch in b.get("chapters") or [])


def lib_bluf(ents, n_drawn, day):
    """The whole book's bottom line, broken up by part (it was each theater's UN meeting count,
    zeros and all): the week's events, each command, the theaters, the groups, the profiles, and the limits
    of what the counts are. Headings start with "§". Returns the items as pages, each page a list lib_flow sets."""
    by = {k: [e for e in ents if e["kind"] == k] for k, _ in LIB_PARTS}
    sig = lambda e, k: (e.get("signals") or {}).get(k) or {}
    old = [e["name"] for e in ents if (e["newest"].get("rules") or 0) < ENC_RULES]
    items = [f"This edition gathers {n_drawn} pages from {len(ents)} entr{'y' if len(ents) == 1 else 'ies'}, drawn by this instance up to {day.day} {day:%B %Y}. "
             "Material developments first, then the collection counts part by part; each part's pages follow in the order of the contents."]
    th = by.get("themes") or []
    # the bottom line leads with the week's developments reported independently (two outlets reporting it
    # themselves, or an official record), most consequential first, each with its source; counts follow, labelled.
    from piquet.proseedit import developments, development_line, NONE_LINE  # imported when called: defined later
    from piquet.prosetrace import OFFICIAL_HOST  # imported when called: defined later
    off = lambda x: any(OFFICIAL_HOST.search(urlparse(m.get("url") or "").netloc.lower().removeprefix("www.")) for m in x.get("members") or [])
    first_src = lambda x: ((x.get("members") or [{}])[0].get("source") or "") + (f" and {th_indep(x)[0] - 1} more" if th_indep(x)[0] > 1 else "")
    evs_all = []
    for e in th:
        evs_all += [{"headline": x.get("headline") or x.get("title") or "", "consequence": x["r1"]["consequence"], "indep": th_indep(x)[0],
                     "official": off(x), "member": x["r1"]["member"], "place": x["r1"].get("place") or "",
                     "source": first_src(x) or th_srcs(x), "url": x.get("url") or ""} for x in lib_handoff_rows(e)[1]]
    dev = developments(evs_all)
    items.append("§Material developments")
    items += [development_line(d) for d in dev] or [NONE_LINE]
    items.append("§Collection metrics")
    items.append("What follows counts reports, alerts and meetings Piquet collected and placed: a measure of coverage, not of events confirmed.")
    if th:
        heads = [p["title"] for e in th for p in e["newest"]["pages"]]
        ev = [re.sub(r"^[^|]{2,30}\|\s*", "", h[len("Event: "):]).strip() for h in heads if h.startswith("Event: ")]   # "Arab News | ..." 
        rest = [h for h in heads if not h.startswith("Event: ")]
        items.append("§Events")
        if rest:
            items.append(". ".join(r[:1].upper() + r[1:] for r in rest[:5]) + ".")
        if ev:
            items.append("The most reported events: " + "; ".join(f"\u201c{h}\u201d" for h in ev[:4]) + ".")
    # Each command with its own theaters under it (a theater in the command whose area holds most of its countries; one
    # in none, such as the sea lanes, under "Other theaters"), then any theater's own lead in a line of its own.
    aor = lib_aor()
    tdef = {x.get("id"): set(x.get("countries") or []) for x in theaters_all()}
    tcmd = {x.get("id"): x.get("command") for x in theaters_all()}
    home = {}
    for e in by.get("theaters") or []:
        cs = tdef.get(e["owner"], set())
        cid = max((r[0] for r in LIB_REGIONS), key=lambda r: len(aor.get(r, set()) & cs))
        home.setdefault(tcmd.get(e["owner"]) or (cid if aor.get(cid, set()) & cs else ""), []).append(e)
    evs = lambda e: sig(e, "events").get("week") or 0
    plural = lambda n, w: f"{ep_nice(n)} {w}{'' if n == 1 else 's'}"

    def leads(es):
        out = []
        for e in es:
            t = e.get("text") or {}
            un = t.get("un_line") or ""
            un = LIB_BLUF_WAIT.sub("", un) if LIB_BLUF_UN.search(un) else ""   # a meeting held, never a count of none
            line = " ".join(x for x in (t.get("strike_lead"), t.get("loss_lead"), t.get("aid_lead"), un) if x)
            if line:
                out.append(f"{e['name']}. {line}")
        return out
    cm = by.get("commands") or []
    if cm or home:
        items.append("§Commands and their theaters")
        done = set()
        for e in cm:
            cid = e["owner"][2:]
            # Each count with its own week before, beside it (the events' week before was printed after the strikes).
            fresh = (e["newest"].get("rules") or 0) >= ENC_RULES
            parts_ = []
            for k, w in (("events", "event"), ("strikes", "strike event")):
                v, pv = sig(e, k).get("week"), sig(e, k).get("prev")
                if v:
                    parts_.append(plural(v, w) + (f" ({ep_nice(pv)} the week before)" if pv is not None and fresh else ""))
            line = ", ".join(parts_)
            own = sorted(home.get(cid, []), key=lambda x: -evs(x))
            done |= {x["owner"] for x in own}
            ths = "; ".join(f"{x['name']}, {ep_nice(evs(x))}" for x in own if evs(x))
            # theaters can share an event; the command counts each once, so its theaters may add to more (said so).
            over = sum(evs(x) for x in own) > (sig(e, "events").get("week") or 0)
            items.append(f"{e['name']}. " + (line + " in the week" if line else "No events placed in its area in the week")
                         + (f". By theater: {ths}" + ("; theaters can share an event, which the command counts once." if over else ".") if ths else "."))
            items += leads(own)
        rest = [x for xs in home.values() for x in xs if x["owner"] not in done]
        if rest:
            items.append("Other theaters. " + "; ".join(f"{x['name']}, {plural(evs(x), 'event')}" for x in rest) + ", across more than one command's area.")
            items += leads(rest)
    gp = by.get("groups") or []
    if gp:
        named = sorted(((sig(e, "reports").get("week") or 0, e["name"]) for e in gp), reverse=True)
        named = [(n, nm) for n, nm in named if n]
        items.append("§Groups")
        items.append((("Most in the news: " + "; ".join(f"{nm}, {ep_nice(n)} reports" for n, nm in named[:6]) + ". ") if named else "")
                     + "Reports name a group; a meeting or vote is one only with its record.")
    st = by.get("stories") or []
    if st:
        items.append("§Profiles")
        items.append("; ".join(e["name"] for e in st[:6]) + ".")
    items.append("§Limits")
    items.append("Counts are of reports and events Piquet read and placed, not of confirmed incidents; a figure is as of the date beside it, "
                 "and a week with nothing held is shown empty, never as zero."
                 + (f" Drawn under earlier rules, until rebuilt: {', '.join(old[:8])}{' and others' if len(old) > 8 else ''}." if old else ""))
    # Pages: what one page of two columns holds, a heading counting as a line and a half.
    cw, per = (EP_W - 150) / 2, int((EP_H - 90 - 190) / 21) * 2
    pages, cur, n = [], [], 0
    for it in items:
        h = 2 if it.startswith("§") else len(ep_wrap(it, 15, cw, .5)) + .6
        if n + h + (3 if it.startswith("§") else 0) > per - 1 and cur:     # a heading never last on its page
            pages.append(cur)
            cur, n = [], 0
        cur.append(it)
        n += h
    return pages + [cur] if cur else pages or [[]]


def lib_flow(paras, y0, y1, size, lh, cols=2):
    """Paragraphs set in two justified-looking columns of the book serif (or one across the page), top to bottom then
    across; what does not fit is left off (the last line says so)."""
    cw, x0 = ((EP_W - 150) / 2, (60, 60 + (EP_W - 150) / 2 + 30)) if cols == 2 else (EP_W - 160, (80, 80))
    o, c, y = [], 0, y0
    for p in paras:
        if p.startswith("§"):           # a part's heading: navy sans, kept with the paragraph under it
            if y + lh * 3 > y1:
                c, y = c + 1, y0
                if c >= cols:
                    return "".join(o)
            o.append(ep_tx(x0[c], y + 4, p[1:].upper(), size - 2, 800, EP_NAVY, font=EP_GN, extra='letter-spacing="1.5"'))
            y += lh * 1.4
            continue
        ls = ep_wrap(p, size, cw, .5)
        for l_ in ls:
            if y > y1:
                c, y = c + 1, y0
                if c >= cols:
                    o.append(ep_tx(x0[1], y1 + lh, "…", size, 400, EP_MUTED, font=EP_SERIF))
                    return "".join(o)
            o.append(ep_tx(x0[c], y, l_, size, 400, EP_INK, font=EP_SERIF))
            y += lh
        y += lh * .6
    return "".join(o)


def lib_year(r):
    """A Counts row's year as a number (a fiscal year's request counts as its year), or None."""
    m = re.match(r"(\d{4})", str(r.get("year") or ""))
    return int(m.group(1)) if m else None


def lib_current(d, now):
    """A Counts page's current figures, [(group, row, year)]: each with an open value, a source, and a year of now or
    later (a budget year ahead counts). Older figures are left out of the book."""
    out = []
    for g in d["groups"]:
        for r in g["rows"]:
            y = lib_year(r)
            if r.get("value") is not None and r.get("cites") and y is not None and y >= now:
                out.append((g["group"], r, y))
    return out


def lay_country_data(country, no, chapter, asof):
    """A country data page in Piquet's Counts style: the flag and name on a navy band, the current figures as tiles,
    each group of Counts a card. Only current, sourced figures (lib_current) are shown."""
    from piquet.balance import counts_country  # imported when called: defined later
    d = counts_country(country)
    now = datetime.fromtimestamp(asof or time.time(), TZ).year
    cur = lib_current(d, now)
    o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>', ep_book_head(_LibD(chapter, asof), no),
         f'<rect x="0" y="60" width="{EP_W}" height="96" fill="{EP_NAVY}"/>', ep_flag(country, 60, 84, 66, 44),
         ep_tx(144, 116, country, 34 if len(country) < 22 else 26, 800, "#FFFFFF", font=EP_GN),
         ep_tx(144, 140, f"COUNTS, CURRENT TO {now}", 12, 800, EP_ACC, font=EP_GN, extra='letter-spacing="1.5"')]
    y = 178
    # Tiles: the first current figure of up to four groups.
    tiles, seen = [], set()
    for g, r, yy in cur:
        if g not in seen and len(tiles) < 4 and len(r.get("text") or "") <= 14:
            seen.add(g)
            tiles.append((g, r))
    tw = (EP_W - 120 - 3 * 14) / 4
    for i, (g, r) in enumerate(tiles):
        x = 60 + i * (tw + 14)
        o += [f'<rect x="{x:.1f}" y="{y}" width="{tw:.1f}" height="78" rx="4" fill="#FFFFFF" stroke="{EP_LINE}"/>',
              ep_tx(x + 12, y + 22, g, 11.5, 700, EP_SLATE, font=EP_GN)]
        g_, _ = ep_fit(x + 12, y + 30, tw - 24, 28, r["text"], 22, 800, EP_INK, maxlines=1)
        o.append(g_)
        lab = r["label"] if len(r["label"]) <= 26 else r["label"][:25] + "…"
        o.append(ep_tx(x + 12, y + 70, lab, 11, 400, EP_MUTED, font=EP_GN))
    if tiles:
        y += 96
    if not cur:
        o.append(ep_tx(60, y + 20, f"No figures for {now} held yet.", 15, 400, EP_MUTED, font=EP_SERIF))
        y += 44
    # Cards: each group's current rows, then one time-delayed card; two columns, filled top to bottom.
    cw, cols, y1 = (EP_W - 150) / 2, [60, 60 + (EP_W - 150) / 2 + 30], EP_H - 96
    ycol = [y, y]
    groups = []
    for g, r, yy in cur:
        if not groups or groups[-1][0] != g:
            groups.append((g, []))
        groups[-1][1].append(r)
    cards = groups
    cut = 0
    for title, rows in cards:
        lines = []
        for r in rows:
            lines.append(("row", r))
            ts = [t for t in r.get("types") or [] if t.get("label")][:8]
            if ts:
                txt = " · ".join(f"{t['label']} {t.get('text') or ''}".strip() for t in ts) + (" …" if len(r.get("types") or []) > 8 else "")
                tl = ep_wrap(txt, 11, cw - 34, .58)
                lines += [("type", l_) for l_ in (tl[:3] if len(tl) <= 3 else tl[:2] + [tl[2] + " …"])]
        h = 38 + sum(18 if k == "row" else 14 for k, _ in lines) + 8
        col = 0 if ycol[0] <= ycol[1] else 1
        if ycol[col] + h > y1:
            col = 1 - col
            if ycol[col] + h > y1:
                cut += len(rows)
                continue
        x, yy = cols[col], ycol[col]
        o += [f'<rect x="{x:.1f}" y="{yy}" width="{cw:.1f}" height="{h}" rx="4" fill="#FFFFFF" stroke="{EP_LINE}"/>',
              f'<rect x="{x:.1f}" y="{yy}" width="{cw:.1f}" height="28" rx="4" fill="{EP_CARD}"/>',
              ep_tx(x + 12, yy + 19, title, 13.5, 800, EP_NAVY, font=EP_GN)]
        ly = yy + 48
        for k, v in lines:
            if k == "row":
                val = (v.get("text") or "–")[:22]
                extra = ""
                room = max(10, int((cw - 30 - (len(val) + len(extra)) * 12.5 * .58) / (12.5 * .53)))
                lab = v["label"] if len(v["label"]) <= room else v["label"][:room - 1] + "…"
                o += [ep_tx(x + 12, ly, lab, 12.5, 400, EP_INK, font=EP_GN), ep_tx(x + cw - 12, ly, val + extra, 12.5, 700, EP_INK, "end", EP_GN)]
                ly += 18
            else:
                o.append(ep_tx(x + 20, ly - 2, v, 11, 400, EP_MUTED, font=EP_GN))
                ly += 14
        ycol[col] = yy + h + 14
    if cut:
        o.append(ep_tx(EP_W - 60, y1 + 16, f"{cut} more figures on the Counts page.", 12, 400, EP_MUTED, "end", EP_GN, style="italic"))
    src = "; ".join(dict.fromkeys(s_["publisher"] for s_ in d["sources"]))[:400] or "Counts"
    o += [ep_book_foot(f"{src}. Each figure linked on Piquet's Counts page."), "</svg>"]
    return "".join(o)


# ---------------------------------------------------------------- Sending the Piquet Encyclopedia
# The whole book, some of its sections, or some of its entries: as a PDF to download, on Wormhole with its QR code,
# to dossiers (attached where it fits, else on Wormhole), or into an editorial as pages of their own. A pick is a
# list of tokens: "all", "ch3" (a section) or "e~<owner>" (an entry, the owner's ":" written "~"). Built in the
# background with a progress line; the size shown before it starts.
LIB_TOKEN_RX = re.compile(r"all|weekly|monthly|ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40}")
LIB_REF_RX = re.compile(r"lib\|(?:all|weekly|monthly|(?:ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40})(?:,(?:ch\d{1,2}|e~(?:[cgtp]~)?[a-z0-9-]{2,40})){0,40})")
LIB_PDF_KB = 55               # a printed page: the whole book measured 44 KB a page (149 pages, 6.4 MB), with room to spare
LIB_SEND = {"run": False, "last": None}
LIB_PDF = os.path.join(DATA, "pdf", "piquet-encyclopedia.pdf")


# ---- Facing pages: pages that belong together read side by side when the issue is read as a book. The
# book opens on the right (page 1 alone), so spreads are pages 2-3, 4-5 and on; a run of connected pages starts on a
# left-hand (even) page, its first two facing each other, and a longer run goes on spread by spread. Where a run would
# start on a right-hand page, the next single page of the same chapter is moved in front of it; with none, a lined
# Notes page goes in. The same rule sets briefs, handoffs and editorials (doc_html), PROSE issues and PROSE Reports.
SPREAD_ALIAS = {"eccards": "ectally", "ecallies": "ecnato"}      # a page that faces another of a different key


def spread_family(sid):
    """The run a sheet belongs to ("" for a page that stands alone): a page and its continuations share one."""
    s = str(sid or "")
    if s.startswith("fm:toc:"):
        return "toc"
    if s == "fm:intro" or s.startswith("fm:intro:"):
        return "intro"
    if s.startswith("fm:changed:"):
        return "changed"
    if s.startswith("ho:"):
        return "ho:" + s[3:].split("|")[0]
    if s.startswith("pg:"):
        owner, _eid, key = (s[3:].split("|") + ["", ""])[:3]
        key = SPREAD_ALIAS.get(key, key)
        base = re.sub(r"-\d+$", "", key)
        return f"{owner}|{base}"
    return ""


def spread_order(items, fam, zone=lambda x: 0, fixed=lambda x: False, filler=None, first=1):
    """items in reading order, as they will print from page `first` on; fam(x): the run x belongs to ("" alone),
    consecutive items of one run being one unit; zone(x): a single page is moved only within its zone (a chapter);
    fixed(x): never moved (covers, chapter openers, back matter); filler(k): the k-th Notes page to put in when no
    single page can be moved. Returns the items reordered (and filled) so every run of two or more starts on an even page."""
    units = []
    for x in items:
        f = fam(x)
        if f and units and units[-1][0] == f:
            units[-1][1].append(x)
        else:
            units.append([f, [x]])
    out, alone, k, j = [], [], 0, 0          # alone: whether each page placed stood alone (and so may move again)
    while j < len(units):
        f, u = units[j]
        if len(u) > 1 and (first + len(out)) % 2 == 1:
            m = next((t for t in range(j + 1, len(units)) if len(units[t][1]) == 1 and not fixed(units[t][1][0])
                      and zone(units[t][1][0]) == zone(u[0])), None)
            if m is not None:                                   # the next single page of the chapter comes first
                out.append(units.pop(m)[1][0])
                alone.append(True)
            elif out and alone[-1] and not fixed(out[-1]) and zone(out[-1]) == zone(u[0]):
                units.insert(j + 1, ["", [out.pop()]])          # else the single page before it goes after it
                alone.pop()
            elif filler:                                        # else a lined Notes page
                k += 1
                out.append(filler(k, u[0]))
                alone.append(False)
        out += u
        alone += [len(u) == 1] * len(u)
        j += 1
    return out


def lib_pick(tokens):
    """The book's sheet ids for a pick, in book order: everything for "all"; else the cover, title page and About
    page, then each section picked (its opener, entries and country pages) and each entry picked (its pages)."""
    toks = [t for t in (tokens or []) if isinstance(t, str) and LIB_TOKEN_RX.fullmatch(t)]
    if not toks:
        raise ValueError("Pick the whole book, a section or an entry.")
    b = lib_book()
    if "all" in toks:
        return [s["id"] for s in b["sheets"]]
    if "monthly" in toks:
        return [lib_ed_sid(s["id"], "monthly") for s in b["sheets"]]
    if "weekly" in toks:
        return lib_spread_ids(lib_weekly()["ids"], b)
    chs = {int(t[2:]) for t in toks if t.startswith("ch")}
    owners = {t[2:].replace("~", ":") for t in toks if t.startswith("e~")}
    out = [s["id"] for s in b["sheets"] if s["id"] in ("fm:cover", "fm:title", "fm:imprint")]
    out += [s["id"] for s in b["sheets"] if ((s["chapter"] in chs and s["chapter"] > 0) or (s["entry"] and s["entry"] in owners)) and not s["id"].startswith("fm:notes~")]
    if len(out) <= 3:
        raise LookupError("Nothing in the book matches that pick.")
    return lib_spread_ids(out, b)


def lib_spread_ids(ids, b=None):
    """A pick's sheets in the order they print, with the facing-pages rule applied to that order (its own Notes pages
    named fm:notes~pN). The book's own Notes pages are left to the book."""
    b = b or lib_book()
    ch = {s["id"]: s["chapter"] for s in b["sheets"]}
    ids = [i for i in ids if not str(i).startswith("fm:notes~")]
    return spread_order(ids, spread_family, zone=lambda i: ch.get(lib_base(i), 0),
                        fixed=lambda i: lib_base(i) in ("fm:cover", "fm:title", "fm:imprint") or str(i).startswith(("ch:", "ref:")),
                        filler=lambda k, i: f"fm:notes~p{k}")


def lib_pick_for(heads):
    """The book's entries for a page's stories: each theater a headline belongs to (as its tracker reads it), when the
    book has an entry for it. {pick, name}; LookupError when none does."""
    from piquet.warroom import load_theaters, head_in_theater  # imported when called
    heads = [str(h)[:300] for h in (heads or []) if h][:60]
    b = lib_book()
    have = {e["owner"] for ch in b["chapters"] for e in ch["entries"]}
    owners = []
    for t in load_theaters():
        tid = t.get("id") or ""
        own = tid if tid in have else "w:" + tid if "w:" + tid in have else ""
        if own and own not in owners and any(head_in_theater(t, h) for h in heads):
            owners.append(own)
    if not owners:
        raise LookupError("None of this page's stories belongs to a theater in the book.")
    pick = ["e~" + o.replace(":", "~") for o in owners]
    pick = [x for x in pick if LIB_TOKEN_RX.fullmatch(x)]
    if not pick:
        raise LookupError("None of this page's stories belongs to a theater in the book.")
    return {"pick": pick, "name": lib_pick_name(pick)}


def lib_pick_name(tokens):
    b = lib_book()
    if "all" in tokens:
        return "The whole book"
    if "monthly" in tokens:
        return f"{EP_BOOK} Monthly, {lib_month_label(b)}"
    if "weekly" in tokens:
        return f"{EP_BOOK} Weekly, {lib_weekly()['label']}"
    names = {e["owner"]: e["name"] for ch in b["chapters"] for e in ch["entries"]}
    parts = [next((c["title"] for c in b["chapters"] if c["n"] == int(t[2:])), t) for t in tokens if t.startswith("ch")]
    parts += [names.get(t[2:].replace("~", ":"), t[2:]) for t in tokens if t.startswith("e~")]
    return ", ".join(parts)[:160]


# ---- PROSE Weekly and PROSE Monthly: two issues of the same book. The Monthly is the whole book (the reference volume,
# printed with the first build of each month); the Weekly holds the Events chapter, only the entry pages whose figures
# changed since the entry's edition before, and a "What changed" index naming every entry left out, with the week its
# figures last changed and its page in the Monthly. Both keep the book's page numbers, so a reference reads the same.
LIB_EDITIONS_KEY = "prose:editions"             # {weekly: bool, monthly: bool}: printed after the Monday build
LIB_MONTHLY_KEY = "prose:monthly"               # the last Monthly printed: {ym, label, at, pages: {"owner|key": page}}
LIB_SINCE_BACK = 12                             # editions read back for "unchanged since"
LIB_ED_SIDS = ("fm:cover", "fm:imprint")        # the front pages that name the issue (the title page keeps the marks)


def lib_editions():
    """What follows the Monday build: the Weekly, the Monthly (each on unless turned off) and an online PIQB of the
    issue printed (off unless turned on: it reads source pages from this address)."""
    v = kv_get(LIB_EDITIONS_KEY) or {}
    return {"weekly": v.get("weekly", True) is not False, "monthly": v.get("monthly", True) is not False, "online": v.get("online") is True}


def lib_editions_set(b):
    """Turn the Weekly or the Monthly printed after the Monday build on or off: {weekly?: bool, monthly?: bool}."""
    cur = lib_editions()
    cur.update({k: bool(b[k]) for k in ("weekly", "monthly", "online") if k in (b or {})})
    kv_set(LIB_EDITIONS_KEY, cur)
    return cur


def lib_base(sid):
    """A sheet id without its issue's mark: fm:cover~weekly is the book's fm:cover."""
    return sid.split("~", 1)[0] if str(sid).startswith("fm:") else sid


def lib_ed_sid(sid, ed):
    return f"{sid}~{ed}" if sid in LIB_ED_SIDS else sid


def lib_month_label(b=None):
    b = b or lib_book()
    return f"{datetime.fromtimestamp(b['asof'] or time.time(), TZ):%B %Y}"


def lib_figs(ed):
    """An edition's printed figures, page by page: {key: frozenset((figure, value))}."""
    return {p["key"]: frozenset((str(x.get("figure") or ""), str(x.get("value") or "")) for x in p.get("sources") or [])
            for p in ed.get("pages") or [] if p.get("on") and p.get("drawn")}


def lib_entry_changes(e, keys=None):
    """One entry's change against its edition before of the same kind: {changed: keys whose figures differ or are new,
    since: start of the oldest edition back whose figures all read as the newest's (None when the newest is the first)}."""
    try:
        cur = enc_get(e["owner"], e["newest"]["eid"])
    except (LookupError, OSError, ValueError):
        return {"changed": set(), "since": None}
    new, since, kind = lib_figs(cur), cur.get("start"), e["newest"].get("kind")
    if keys:
        new = {k: v for k, v in new.items() if k in keys}
    prior = [x for x in e.get("earlier") or [] if not kind or x.get("kind") in (None, kind)][:LIB_SINCE_BACK]
    changed = set(new)
    for i, x in enumerate(prior):
        try:
            ed = enc_get(e["owner"], x["eid"])
        except (LookupError, OSError, ValueError):
            break
        old = lib_figs(ed)
        if i == 0:
            changed = {k for k, v in new.items() if old.get(k) != v}
        if any(old.get(k) != v for k, v in new.items()):
            break
        since = ed.get("start") or since
    return {"changed": changed, "since": since if prior else None}


def lib_weekly():
    """The Weekly's sheets and its index: {ids, label, changed: [{owner, name, pages, first}], same: [{owner, name, since,
    page, monthly}], n_changed}. Kept with the book."""
    b = lib_book()
    if _LIB.get("wk") and _LIB["wk"][0] is b:
        return _LIB["wk"][1]
    mon = kv_get(LIB_MONTHLY_KEY) or {}
    no = {s["id"]: k + 1 for k, s in enumerate(b["sheets"])}
    body, changed, same = [], [], []
    # An actor's encounter pages, placed in its command's chapter, are read against the Events entry's editions before.
    earlier = {e["owner"]: e["earlier"] for ch in b["chapters"] for e in ch["entries"] if e.get("earlier")}
    for ch in b["chapters"]:
        part = []
        for e in ch["entries"]:
            sids = [lib_sid(e, p_) for p_ in e["newest"]["pages"]]
            if e["kind"] == "themes" and not e.get("encounters"):
                part += sids
                changed.append({"owner": e["owner"], "name": "Events", "pages": len(sids), "first": no.get(sids[0]) if sids else None, "all": True})
                continue
            printed = {p_["key"] for p_ in e["newest"]["pages"] if not p_.get("sid")}
            c = lib_entry_changes(dict(e, earlier=e.get("earlier") or earlier.get(e["owner"]) or []), printed or None)
            if e["kind"] == "groups":
                # The groups share their pages two to a page: a group whose figures changed brings its pair's page.
                gs = [g["owner"] for g in lib_groups()]
                k = gs.index(e["owner"]) // LIB_GROUPS_PER_PAGE if e["owner"] in gs else -1
                pick = [f"gp:{k}"] + (["gx:gave"] if "gx:gave" in no else []) if c["changed"] and f"gp:{k}" in no else []
                sids = pick or sids
            else:
                pick = [s for s in sids if s.startswith("pg:") and s.rsplit("|", 1)[1] in c["changed"]]
            if pick:
                part += [s for s in pick if s not in part]
                changed.append({"owner": e["owner"], "name": e["name"], "pages": len(pick), "first": no.get(pick[0]),
                                "titles": [s_["title"].removeprefix(e["name"].split(":")[0] + ": ") for s_ in b["sheets"] if s_["id"] in pick][:4], "all": len(pick) == len(sids)})
            else:
                first = e["newest"]["pages"][0] if e["newest"]["pages"] else {}
                at = mon.get("pages", {}).get(f"{e['owner']}|{first.get('key', '')}")
                same.append({"owner": e["owner"], "name": e["name"], "since": c["since"], "page": at or e.get("start"), "monthly": mon.get("label") if at else ""})
        if part:
            body += [f"ch:{ch['n']}"] + sorted(part, key=lambda x: no.get(x, 0))
    n_idx = max(1, math.ceil((1 + len(changed) + len(same) + (1 if same else 0)) / LIB_TOC_ROWS))
    th = next((e for ch in b["chapters"] for e in ch["entries"] if e["kind"] == "themes"), None)
    label = (th or {}).get("newest", {}).get("label") or f"edition of {datetime.fromtimestamp(b['asof'] or time.time(), TZ):%-d %B %Y}"
    ids = [lib_ed_sid("fm:cover", "weekly"), "fm:title", lib_ed_sid("fm:imprint", "weekly")] + [f"fm:changed:{k + 1}" for k in range(n_idx)] + body + ["ref:abbr"]
    out = {"ids": ids, "label": label, "changed": changed, "same": same, "n_changed": sum(1 for c in changed if c["name"] != "Events")}
    _LIB["wk"] = (b, out)
    return out


def lib_weekly_rows(w):
    """The index rows: (kind, text, page, line), pages the book's numbers."""
    rows = [("part", "Changed this week", None, "")]
    for c in w["changed"]:
        if c["name"] == "Events":
            line = "Events: Flash and Immediate events, outages, the Security Council, close encounters"
        else:
            line = f"{c['name']}: " + ("every page" if c.get("all") else ", ".join(c.get("titles") or []) + ("…" if c["pages"] > len(c.get("titles") or []) else ""))
        rows.append(("en", c["name"], c.get("first"), line))
    if w["same"]:
        rows.append(("part", "Unchanged, in the Monthly", None, ""))
        for x in w["same"]:
            since = f"unchanged since the week of {datetime.fromtimestamp(x['since'], TZ):%-d %b}" if x.get("since") else "unchanged"
            where = f"{x['monthly']} Monthly" if x.get("monthly") else "the full book"
            rows.append(("en", x["name"], x.get("page"), f"{x['name']}: {since}, {where} p." if x.get("page") else f"{x['name']}: {since}"))
    return rows


def lib_monthly_keep(b=None):
    """After a Monthly is printed: where each entry's pages sit in it, for the Weeklies after it."""
    b = b or lib_book()
    at = {}
    for k, s in enumerate(b["sheets"]):
        if s["id"].startswith("pg:"):
            owner, _eid, key = s["id"][3:].split("|")
            at.setdefault(f"{owner}|{key}", k + 1)
    kv_set(LIB_MONTHLY_KEY, {"ym": datetime.now(TZ).strftime("%Y-%m"), "label": lib_month_label(b), "at": time.time(), "pages": at})
    _LIB.pop("wk", None)


LIB_ONLINE_KEY = "prose:online_done"          # the build the online PIQB last read for
LIB_ONLINE_AT = (6, 30)                         # Monday, after the 06:00 build and its print
LIB_ONLINE_MAX = 60                             # pages read from the web in one run; the rest stay unread until the next


def lib_online_cycle(now=None):
    """From the scheduler: once on a Monday after 06:30, PIQB online on the newest issue the Monday build printed, when
    the owner turned it on. Pages kept from earlier runs are read from the copies kept; only new ones are read from the
    web, at most LIB_ONLINE_MAX, 20 s apart. Not while Piquet is stopped, pulls are paused or over the data budget.
    Returns the build started for, or None."""
    from piquet.proseissue import builds_list, REASSESS  # imported when called: defined later
    d = datetime.fromtimestamp(now or time.time(), TZ)
    if not lib_editions()["online"] or d.weekday() != 0 or (d.hour, d.minute) < LIB_ONLINE_AT:
        return None
    if standby() or kv_get("pulls_paused") or REASSESS["run"] or LIB_SEND["run"] or ENC["run"]:
        return None
    from piquet.settings import over_budget  # imported when called: defined later
    if over_budget():
        return None
    mon = d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    b = next((x for x in builds_list(40) if (x.get("at") or 0) >= mon and x.get("status") not in ("SUPERSEDED", "REVOKED")), None)
    if not b or kv_get(LIB_ONLINE_KEY) == b["id"]:
        return None
    from piquet.proseissue import build_read  # imported when called: defined later
    if not set(build_read(b["id"]).get("tokens") or []) & {"weekly", "monthly"}:
        return None
    kv_set(LIB_ONLINE_KEY, b["id"])
    from piquet.proseissue import issue_online_start  # imported when called: defined later
    try:
        issue_online_start(b["id"], {"device": "host", "owner": True})
    except (ValueError, LookupError) as e:
        record("prose", "online", "warn", f"Online PIQB not started: {e}"[:300])
        return None
    return b["id"]


def prose_context(head):
    """A brief story's line into PROSE: "Context: PROSE Weekly, Week 49, 2026 (30 Nov to 6 Dec), p. 37 (Taiwan Strait
    and South China Sea)" for a story about a theater the book holds; the Weekly when it prints that theater this week,
    else the Monthly's page, else the full book's. "" when the story is about none, or the book has no pages."""
    try:
        b = lib_book()
        if _LIB.get("ctx", (None,))[0] is not b:
            th = {t.get("id"): t for t in theaters_all()}
            _LIB["ctx"] = (b, [(th[e["owner"]], e) for ch in b["chapters"] for e in ch["entries"] if e["kind"] == "theaters" and e["owner"] in th])
        hit = next(((t, e) for t, e in _LIB["ctx"][1] if head_in_theater(t, head or "")), None)
        if not hit:
            return ""
        _t, e = hit
        w = lib_weekly()
        if any(c["owner"] == e["owner"] for c in w["changed"]):
            return f"Context: {EP_BOOK} Weekly, {w['label']}, p. {e.get('start')} ({e['name']})"
        mon = kv_get(LIB_MONTHLY_KEY) or {}
        first = (e["newest"]["pages"] or [{}])[0].get("key", "")
        at = (mon.get("pages") or {}).get(f"{e['owner']}|{first}")
        if at:
            return f"Context: {EP_BOOK} {mon.get('label', '')} Monthly, p. {at} ({e['name']})"
        return f"Context: {EP_BOOK}, p. {e.get('start')} ({e['name']})"
    except Exception:
        return ""


def lib_issue_after_build():
    """From the Monday build: the Monthly when this month has none yet, else the Weekly, each as its owner set it,
    printed and scored as a new issue. Returns the tokens started, or None."""
    on = lib_editions()
    ym = datetime.now(TZ).strftime("%Y-%m")
    toks = ["monthly"] if on["monthly"] and (kv_get(LIB_MONTHLY_KEY) or {}).get("ym") != ym else ["weekly"] if on["weekly"] else None
    if not toks or LIB_SEND["run"] or not browser_bin():
        return None
    try:
        lib_send_start(toks, "pdf")
    except (ValueError, LookupError) as e:
        record("encyclopedia", "issue", "warn", f"{lib_pick_name(toks)} not printed: {e}"[:300])
        return None
    return toks


def lib_estimate(tokens):
    """{pages, mb, fits_push}: the PDF's size before it is built (fits_push: under ntfy's 12 MB attachment cap)."""
    ids = lib_pick(tokens)
    mb = round((len(ids) * LIB_PDF_KB + 200) / 1024, 1)
    from piquet.gfxpush import GP_PUSH_MAX  # imported when called: defined later
    return {"pages": len(ids), "mb": mb, "fits_push": mb * 1048576 <= GP_PUSH_MAX, "name": lib_pick_name(tokens)}


LIB_PDF_SRC = os.path.join(DATA, "pdf", "piquet-prose-sources.pdf")
LIB_PDF_MR = os.path.join(DATA, "pdf", "piquet-encyclopedia.issue.json")   # the machine-readable copy (F0)
# Print layouts: "screen" the drawn page as it is; "bound" US Letter with a mirrored inner gutter
# (~76 pt inside, ~42 pt outside); "punch" US Letter with ~76 pt on the left of every page for a three-hole punch. The
# drawn pages are scaled into the safe box, never redrawn, so the preflight names pages whose smallest type prints small.
LIB_LAYOUTS = {"screen": "As drawn", "bound": "US Letter, bound (mirrored gutter)", "punch": "US Letter, three-hole punch"}
LIB_LETTER = (816, 1056)                  # US Letter at 96 px an inch (612 x 792 pt)
LIB_GUTTER, LIB_OUTER, LIB_SAFE_W = 101, 56, 659    # px: ~76 pt, ~42 pt, what is left across
LIB_MIN_PT = 6.5                          # printed type under this is listed by the preflight
LIB_FS_RX = re.compile(r'font-size="([\d.]+)"')


def lib_scale(layout):
    """How a drawn page's pixels print, in points: 0.75 pt a pixel as drawn, less when scaled to Letter."""
    return .75 * (LIB_SAFE_W / EP_W if layout in ("bound", "punch") else 1)


def lib_preflight(svgs, layout):
    """[(page, smallest printed pt)] for the pages whose smallest type prints under LIB_MIN_PT."""
    k, out = lib_scale(layout), []
    for no, svg in svgs:
        fs = [float(x) for x in LIB_FS_RX.findall(svg)]
        if fs and min(fs) * k < LIB_MIN_PT:
            out.append((no, round(min(fs) * k, 1)))
    return out


def lib_page_box(i, layout):
    """The page section and the drawn page's place in it: (section style, svg width, svg height)."""
    if layout not in ("bound", "punch"):
        return "", EP_W, EP_H
    w, h = LIB_LETTER
    sh = round(LIB_SAFE_W * EP_H / EP_W)
    left = LIB_GUTTER if layout == "punch" or i % 2 == 0 else LIB_OUTER     # page i+1: odd pages are right-hand, gutter on the left
    return f' style="width:{w}px;height:{h}px;position:relative"><div style="position:absolute;left:{left}px;top:{(h - sh) // 2}px"', LIB_SAFE_W, sh


PQ_TAGS = ("svg", "g", "a", "text", "tspan", "rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "image", "use")
_PQ_RX = re.compile(r"<(" + "|".join(PQ_TAGS) + r")(?=[\s/>])(?![^>]*\sdata-pq=)")
_PQ_SKIP = re.compile(r"(<metadata\b.*?</metadata>|<style\b.*?</style>|<defs\b.*?</defs>)", re.S)


def pq_stamp(svg):
    """Every drawn element of a page numbered data-pq="N" in document order: the editor and PIQB's findings name an
    element by it. Metadata, styles and defs are left alone; an element already numbered keeps its number."""
    n = [max([int(x) for x in re.findall(r'data-pq="(\d+)"', svg or "")] or [0])]

    def tag(m):
        n[0] += 1
        return f'<{m.group(1)} data-pq="{n[0]}"'
    return "".join(part if k % 2 else _PQ_RX.sub(tag, part) for k, part in enumerate(_PQ_SKIP.split(svg or "")))


TITLE_MARK_Y = 740       # under the title page's own words (which end near 666), above nothing
DRAFT_LINES = [("DRAFT — NOT EDITOR APPROVED", 22, 700, "#b3261e")]


def mark_title(pages, lines):
    """The pages with the title page's mark replaced by these lines: the draft mark on every issue not signed, the
    editor's sign-off on a signed candidate. Marks are footers to the checks (data-role) and carry data-pxmark so the next
    mark replaces them; the page is numbered again so the editor can reach them too."""
    out = [dict(p) for p in pages]
    i = next((k for k, p in enumerate(out) if p.get("sid") == "fm:title"), 0 if out else None)
    if i is None:
        return out
    svg = re.sub(r'<text\b[^>]*\sdata-pxmark="1"[^>]*>.*?</text>', "", out[i]["svg"], flags=re.S)
    add, y = [], TITLE_MARK_Y
    for text, size, weight, fill in lines:
        add.append(f'<text x="90" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" data-role="foot" data-pxmark="1">{ep_e(text)}</text>')
        y += round(size * 1.5)
    k = svg.rfind("</svg>")
    out[i]["svg"] = pq_stamp(svg[:k] + "".join(add) + svg[k:]) if k >= 0 else svg
    return out


# The issue's state on its cover: a band over the top of the cover, replaced whenever the issue is marked again.
STATE_COLORS = {"DRAFT": "#b3261e", "CHECKED": "#8a5a00", "SIGNED": "#1f6b3a"}


def state_line(rs):
    """The words for an issue's state (proseissue.release_state), on its cover and in its push."""
    s, sc = rs.get("state") or "DRAFT", rs.get("score")
    if s == "SIGNED":
        day = datetime.fromtimestamp(rs["signed"], TZ) if rs.get("signed") else None
        return f"SIGNED · Editor Sign-off: {rs.get('editor') or ''}" + (f", {day.day} {day:%B %Y}" if day else "") + (f" · PIQB {sc}" if sc is not None else "")
    if s == "CHECKED":
        return f"CHECKED · PIQB {sc} · every finding answered · not yet signed"
    return "DRAFT · not editor approved" + (f" · PIQB {sc}" if sc is not None else "")


def mark_cover(pages, rs):
    out = [dict(p) for p in pages]
    i = next((k for k, p in enumerate(out) if str(p.get("sid") or "").startswith("fm:cover")), None)
    if i is None:
        return out
    svg = re.sub(r'<(rect|text)\b[^>]*\sdata-pxstate="1"[^>]*?(?:/>|>.*?</text>)', "", out[i]["svg"], flags=re.S)
    band = (f'<rect x="90" y="36" width="{EP_W - 180}" height="52" fill="{STATE_COLORS.get(rs.get("state"), STATE_COLORS["DRAFT"])}" data-pxstate="1"/>'
            f'<text x="110" y="70" font-size="20" font-weight="800" fill="#FFFFFF" font-family="{EP_HF}" data-role="foot" data-pxstate="1">{ep_e(state_line(rs))}</text>')
    k = svg.rfind("</svg>")
    out[i]["svg"] = pq_stamp(svg[:k] + band + svg[k:]) if k >= 0 else svg
    return out


DRAFT_WATERMARK = "PIQUET DRAFT"


def draft_svg(svg):
    """One page with PIQUET DRAFT across it: every PROSE page that leaves Piquet unsigned carries it (a PDF, a send, a
    page in an editorial). Drawn last, over everything, left out of the editor's numbering and of the machine-readable
    text. Sized to the page: the rotated line, its height included, stays inside the frame with a margin, so no letter
    is cut off; a page marked before is marked again at this size."""
    if not svg:
        return svg
    svg = draft_unmark(svg)
    cx, cy = EP_W // 2, EP_H // 2
    ang, fs, edge = 35, 110, 0.9
    c, s_ = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    half = min((cx * edge - fs / 2 * s_) / c, (cy * edge - fs / 2 * c) / s_)
    mark = (f'<text x="{cx}" y="{cy}" transform="rotate(-{ang} {cx} {cy})" text-anchor="middle" dominant-baseline="middle" '
            f'textLength="{int(half * 2)}" lengthAdjust="spacingAndGlyphs" '
            f'font-family="{EP_HF}" font-size="{fs}" font-weight="800" fill="#111111" fill-opacity="0.2" '
            f'stroke="#111111" stroke-opacity="0.35" stroke-width="2" pointer-events="none" data-role="watermark" data-pxwm="1">{DRAFT_WATERMARK}</text>')
    k = svg.rfind("</svg>")
    return svg[:k] + mark + svg[k:] if k >= 0 else svg


def draft_unmark(svg):
    """A page without the draft watermark (a signed issue prints none)."""
    return re.sub(r'<text\b[^>]*\sdata-pxwm="1"[^>]*>.*?</text>', "", svg or "", flags=re.S)


def draft_watermark(pages):
    """The pages with PIQUET DRAFT across each one (draft_svg)."""
    return [dict(p, svg=draft_svg(p["svg"])) for p in pages]


def lib_draft_pdf(tokens, layout="screen", bid=None, step=lambda t: None):
    """(pdf, pages, build status or {}) of an unsigned issue to send as a draft: the build's own pages with its applied
    edits when bid is given, else the pick as drawn now; the draft mark on the title page and DRAFT across every page.
    Printed beside the newest copy, never over it, and never kept as a build: a draft is not a release."""
    if not browser_bin():
        raise ValueError("Chrome is needed to print the PDF.")
    from piquet.proseissue import build_read, pages_edited  # imported when called: defined later
    from piquet.proseissue import release_state  # imported when called: defined later
    if bid:
        st = build_read(bid)
        pages, meta, comp = pages_edited(bid, printed=True)
        layout = meta.get("layout") or st.get("layout") or layout
        rs = release_state(bid)
    else:
        st, rs = {}, {"state": "DRAFT"}
    if not bid:
        pages, comp, meta = lib_pages(lib_pick(tokens), step, layout)
    # Unsigned: PIQUET DRAFT on every page; the cover says DRAFT or CHECKED (PIQB at the gate, every finding answered).
    st = dict(st, release=rs)
    pages = draft_watermark(mark_cover(mark_title(pages, DRAFT_LINES), rs))
    pdf, _, _, n = lib_print(pages, "", dict(meta, layout=layout), layout, step, newest=False,
                             extra={"draft": True, "watermark": DRAFT_WATERMARK, "from_build": bid or ""})
    return pdf, n, st


def lib_pages(ids, step=lambda t: None, layout="screen"):
    """The book's pages as drawn now, each numbered for the editor: ([{no, sid, title, kind, svg}], companion html,
    the machine-readable issue's meta and holds)."""
    from piquet.briefs import font_face  # imported when called: defined later
    book = lib_book()
    pno = {s["id"]: k + 1 for k, s in enumerate(book["sheets"])}
    pages, comp, cur = [], [], {"k": None, "keys": []}

    def flush():
        if not cur["k"]:
            return
        owner, eid = cur["k"]
        try:
            ed = enc_get(owner, eid)
            pg = {p["key"]: p for p in ed.get("pages") or []}
            comp.append(ep_sources_html(f"{ed['name']}, {ed.get('label', '')}", [(f"p. {n_} · {pg[k]['title']}", pg[k].get("sources"), owner, k) for k, n_ in cur["keys"] if k in pg], ep_ed_asof(ed)))
        except (LookupError, OSError, ValueError, KeyError):
            pass
        cur.update(k=None, keys=[])
    for i, sid in enumerate(ids):
        if i % 10 == 0:
            step(f"Gathering pages: {i} of {len(ids)}")
        k = tuple(sid[3:].split("|")[:2]) if sid.startswith("pg:") else None
        if k != cur["k"]:
            flush()
            if k:
                cur["k"] = k
        try:
            svg = lib_page_svg(sid)
        except LookupError:
            continue
        no = pno.get(sid) or pno.get(lib_base(sid)) or (3 + int(sid[11:]) if sid.startswith("fm:changed:") else len(pages) + 1)
        sh = next((x for x in book["sheets"] if x["id"] in (sid, lib_base(sid))), {"title": "What changed this week"} if sid.startswith("fm:changed:")
                  else {"title": "Notes"} if sid.startswith("fm:notes") else {})
        pages.append({"no": no, "sid": sid, "title": sh.get("title", ""), "kind": "page" if sid.startswith("pg:") else "sheet", "svg": pq_stamp(svg)})
        if k:
            cur["keys"].append((sid.rsplit("|", 1)[1], no))
    flush()
    letter = layout in ("bound", "punch")
    # The companion: the same tables as before, on Letter with the same gutter when the book is printed.
    cm = ("@page{size:8.5in 11in;margin:.6in .6in .6in 1.06in}" + ("@page :left{margin:.6in 1.06in .6in .6in}" if layout == "bound" else "")) if letter else "@page{size:900px 1200px;margin:48px}"
    head = (f"<section class=srcs><h1>{EP_BOOK}: source tables</h1><p class=as>Every figure on the book's pages, with its value, source, link and "
            f"evidence level, under the book page it is printed on. Built with the book of {datetime.fromtimestamp(book['asof'] or time.time(), TZ):%-d %B %Y}.</p>"
            f"<p class=as>{ep_e(ep_evidence_note())}</p></section>")
    comp_html = (f"<!doctype html><html><head><meta charset=utf-8><title>{EP_BOOK}: source tables</title><style>{font_face('sans')}html,body{{margin:0;background:#fff}}"
                 f"{cm}{EP_SRC_CSS}</style></head><body>{head}{''.join(comp)}</body></html>")
    meta = {"title": f"{EP_BOOK}: {EP_BOOK_FULL}", "edition": datetime.fromtimestamp(book['asof'] or time.time(), TZ).strftime("%Y-%m-%d"),
            "layout": layout, "commit": VERSION.get("commit") or "", "rules": ENC_RULES,
            "holds": ["companion"] + (["country"] if lib_has_cd(book) else [])}
    return pages, comp_html, meta


def lib_claim_times(page, sid):
    """The times of a page's claims (piqb's time domain): published, the day the page was drawn (the book's own
    sheets: today); occurred, a date the claim prints, read against its edition's period."""
    from piquet.prosemr import mr_claim_times  # imported when called: prosemr is imported above for the rest
    span, drawn = None, time.time()
    if str(sid).startswith("pg:"):
        try:
            owner, eid, _k = sid[3:].split("|")
            ed = enc_get(owner, eid)
            day = lambda x: datetime.fromtimestamp(x, TZ).date()
            if ed.get("start") and ed.get("end"):
                span = (day(ed["start"]), day(ed["end"] - 1))
            drawn = ed.get("drawn_at") or ed.get("at") or drawn
        except (LookupError, ValueError, OSError, TypeError):
            pass
    mr_claim_times(page.get("claims") or [], span, drawn)
    from piquet.recount import attach_recounts  # imported when called: reads the encounters store
    attach_recounts(page.get("claims") or [], span[1] if span else None)
    return page


def lib_render(pages, layout, meta):
    """Pages (as lib_pages gives them, or a revision's edited ones) as the printable book: (html, page count,
    machine-readable issue, preflight). The issue is read from these very drawings, so it says what the PDF prints."""
    from piquet.briefs import font_face  # imported when called: defined later
    from piquet.gfxpush import gp_thin  # imported when called: defined later
    size = re.compile(r'(<svg[^>]*?) width="\d+" height="\d+"')
    body, svgs, mr = [], [], []
    # Only an issue an editor signs prints without PIQUET DRAFT; every other print carries it on every page.
    signed = bool((meta or {}).get("signoff"))
    pages = [dict(p, svg=draft_unmark(p["svg"])) for p in pages] if signed else draft_watermark(pages)
    for i, p in enumerate(pages):
        box, w, h = lib_page_box(i, layout)
        svgs.append((p["no"], p["svg"]))
        mr.append(mr_page(p["no"], p["sid"], p.get("title", ""), p["svg"], kind=p.get("kind", "page")))
        lib_claim_times(mr[-1], p["sid"])
        inner = gp_thin(size.sub(rf'\1 width="{w}" height="{h}"', p["svg"], count=1))
        body.append(f"<section class=pg{box}>{inner}</div></section>" if box else f"<section class=pg>{inner}</section>")
    letter = layout in ("bound", "punch")
    page_css = ("@page{size:8.5in 11in;margin:0}.pg{overflow:hidden;page-break-after:always;break-after:page}.pg svg{display:block}" if letter else
                "@page{size:900px 1200px;margin:0}.pg{width:900px;height:1200px;overflow:hidden;page-break-after:always;break-after:page}.pg svg{display:block}")
    css = font_face("serif") + font_face("sans") + font_face("narrow") + "html,body{margin:0;background:#fff}" + page_css
    html_ = f"<!doctype html><html><head><meta charset=utf-8><title>{EP_BOOK}</title><style>{css}</style></head><body>{''.join(body)}</body></html>"
    m = {k: v for k, v in meta.items() if k != "holds"}
    from piquet.feedrec import attach_records  # imported when called: reads the feeds' stores
    attach_records([c for p_ in mr for c in p_["claims"]])
    issue = mr_issue(mr, dict(m, page_count=len(body)), holds=tuple(meta.get("holds") or ("companion",)))
    return html_, len(body), issue, lib_preflight(svgs, layout)


def lib_pdf_html(ids, step=lambda t: None, layout="screen"):
    """The book's pages, and a companion of every page's source table under its book page number (the
    tables no longer sit between the stories). Returns (book html, pages, companion html, preflight, issue)."""
    pages, comp_html, meta = lib_pages(ids, step, layout)
    html_, n, issue, pre = lib_render(pages, layout, meta)
    return html_, n, comp_html, pre, issue


def lib_pdf(tokens, step=lambda t: None, layout="screen"):
    """The pick as a PDF (Chrome prints it), kept as the newest copy to download, with its source-table companion."""
    if not browser_bin():
        raise ValueError("Chrome is needed to print the PDF.")
    pages, comp, meta = lib_pages(lib_pick(tokens), step, layout)
    pages = mark_cover(mark_title(pages, DRAFT_LINES), {"state": "DRAFT"})   # a draft until its signed candidate is signed
    pdf, cpdf, issue, n = lib_print(pages, comp, meta, layout, step)
    step("Scoring with PIQB (no sources read)")
    LIB_PRE["build"] = lib_build_keep(pdf, cpdf, pages=pages, issue=issue, meta=dict(meta, tokens=list(tokens)), companion=comp)
    if "monthly" in tokens:
        lib_monthly_keep()
    return pdf, n


def lib_print(pages, comp, meta, layout, step=lambda t: None, newest=True, extra=None):
    """Print pages and their companion: (pdf with issue.json attached, companion pdf or None, issue, page count). Kept as
    the newest copy to download unless newest is False (an editor's revision prints beside it, never over it). extra:
    fields the machine-readable copy carries (edits, verifications, sign-off), set before it is attached to the PDF so
    the copy PIQB reads and the one kept beside it are the same."""
    from piquet.briefs import html_pdf, PDF_ERR  # imported when called: defined later
    page, n, issue, pre = lib_render(pages, layout, meta)
    issue.update(extra or {})
    # Editors' verifications of the same claims on earlier issues ride along; PIQB honours each only on the same page text.
    from piquet.proseverify import ver_merge  # imported when called: defined later
    ver_merge(issue)
    step(f"Printing {n} pages")
    pdf = html_pdf(page, timeout=max(120, 3 * n))
    if not pdf:
        raise ValueError(f"The PDF could not be printed ({PDF_ERR.get('why') or 'Chrome failed'}).")
    # the preflight on the printed issue (its pages' text boxes, sizes, colours and links, and the PDF's own page
    # count), kept in the machine-readable copy for PIQB and the Tests page.
    from piquet.prosepre import preflight  # imported when called: defined later
    issue["preflight"] = preflight(issue, EP_W, EP_H, lib_scale(layout), pdf)
    # The machine-readable copy rides inside the PDF and beside it.
    mr_json = json.dumps(issue, ensure_ascii=False)
    pdf = pdf_attach(pdf, "issue.json", mr_json)
    cpdf = None
    if comp:
        step("Printing the source tables")
        cpdf = html_pdf(comp, timeout=max(120, 2 * n))
    if newest:
        os.makedirs(os.path.dirname(LIB_PDF_MR), exist_ok=True)
        with open(LIB_PDF_MR + ".tmp", "w", encoding="utf-8") as f:
            f.write(mr_json)
        os.replace(LIB_PDF_MR + ".tmp", LIB_PDF_MR)
        for path, data in ((LIB_PDF, pdf), (LIB_PDF_SRC, cpdf)):
            if data:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path + ".tmp", "wb") as f:
                    f.write(data)
                os.replace(path + ".tmp", path)
        LIB_PRE.update(layout=layout, pages=pre, at=time.time(), checks=issue["preflight"])
    return pdf, cpdf, issue, n


LIB_PRE = {"layout": None, "pages": [], "at": None}
LIB_BUILDS = os.path.join(DATA, "encyclopedia", "builds")
LIB_GATE = 9.5          # PIQB's release minimum (benchmark.json); a build is approved only at or above it, with a person's sign-off


# PIQB as it runs: each check's result the moment it is decided and the benchmark's running score, so a run (local or
# online) can be watched from the Issue panel. Kept for the last run only; events numbered so a reader asks for the new.
PIQB_LIVE = {"run": False, "kind": "", "bid": "", "parent": "", "at": 0, "end": 0, "seq": 0, "events": [], "score": None, "final": None,
             "pages": 0}
PIQB_LIVE_MAX = 6000             # events kept from one run (an issue has some 700-1,500 rows)
_PIQB_LOCK = threading.Lock()


def piqb_live_begin(kind, bid, parent="", pages=0):
    with _PIQB_LOCK:
        PIQB_LIVE.update(run=True, kind=kind, bid=bid, parent=parent or "", at=time.time(), end=0, seq=0, events=[], score=None, final=None,
                         pages=pages, _rows=[], _scored=0)


def piqb_live_note(text, kind="note", url=""):
    """A line that is not a check: a source being read, a step."""
    with _PIQB_LOCK:
        PIQB_LIVE["seq"] += 1
        PIQB_LIVE["events"].append({"n": PIQB_LIVE["seq"], "at": time.time(), "kind": kind, "text": str(text)[:300], "url": url})
        del PIQB_LIVE["events"][:-PIQB_LIVE_MAX]


def piqb_live_rows(new):
    """Each row PIQB has just decided, and the running score of every row so far (worked out at most twice a second)."""
    from piqb.score import score  # imported when called: the benchmark lives in piqb/
    with _PIQB_LOCK:
        rows = PIQB_LIVE.setdefault("_rows", [])
        for r in new:
            rows.append(r)
            PIQB_LIVE["seq"] += 1
            PIQB_LIVE["events"].append({"n": PIQB_LIVE["seq"], "at": time.time(), "kind": "row", "id": r.get("id", ""), "page": r.get("page"),
                                        "domain": r.get("domain", ""), "risk": r.get("risk", ""), "verdict": r.get("verdict", ""),
                                        "claim": str(r.get("claim") or "")[:200], "evidence": str(r.get("evidence") or "")[:240],
                                        "url": (r.get("urls") or [""])[0] if r.get("urls") else ""})
        del PIQB_LIVE["events"][:-PIQB_LIVE_MAX]
        if time.time() - PIQB_LIVE.get("_scored", 0) >= 0.5:
            PIQB_LIVE["_scored"] = time.time()
            PIQB_LIVE["score"] = _piqb_live_score(score, rows)


def _piqb_live_score(score, rows):
    try:
        sc = score(rows, PIQB_LIVE.get("pages") or 1, [], False)
    except Exception:
        return None
    return {k: sc.get(k) for k in ("score", "raw_score", "domain_scores", "status_counts", "caps", "material_open", "items", "decision")}


def piqb_live_end(sc=None, error=""):
    from piqb.score import score  # imported when called
    with _PIQB_LOCK:
        if PIQB_LIVE.get("_rows"):
            PIQB_LIVE["score"] = _piqb_live_score(score, PIQB_LIVE["_rows"])
        PIQB_LIVE.update(run=False, end=time.time(), _rows=[])
        if sc:
            PIQB_LIVE["final"] = {k: sc.get(k) for k in ("score", "raw_score", "domain_scores", "status_counts", "caps", "material_open", "items", "decision",
                                                          "pages_reviewed", "pages_total")}
        if error:
            PIQB_LIVE["error"] = str(error)[:300]


def piqb_live_view(after=0):
    """The run's state and the events after number after."""
    from piqb.score import SPEC  # imported when called
    with _PIQB_LOCK:
        ev = [e for e in PIQB_LIVE["events"] if e["n"] > after]
        return {"run": PIQB_LIVE["run"], "kind": PIQB_LIVE["kind"], "bid": PIQB_LIVE["bid"], "parent": PIQB_LIVE["parent"], "at": PIQB_LIVE["at"],
                "end": PIQB_LIVE["end"], "seq": PIQB_LIVE["seq"], "events": ev[-1500:], "score": PIQB_LIVE["score"], "final": PIQB_LIVE["final"],
                "error": PIQB_LIVE.get("error", ""), "weights": SPEC.get("weights") or {}, "gate": SPEC.get("release_minimum") or 9.5,
                "domain_min": SPEC.get("domain_minimum") or 8.5}


def lib_build_keep(pdf, cpdf=None, fetch=None, pages=None, issue=None, meta=None, companion=None, parent=None, bid=None, keep=False):
    """Keep a build: data/encyclopedia/builds/<id>/ with the PDF, its companion, its machine-readable copy, the
    numbered page drawings it was printed from, the hashes of each, and its score from PIQB (piqb/, reading only the PDF
    and its attached issue.json; no source read unless fetch is given). A build PIQB holds goes to EDITOR REVIEW with its
    findings, one it would release to READY FOR SIGN-OFF; it is APPROVED only after the signing editor signs a candidate.
    A revision names its parent and shares its issue's root. Never raises."""
    try:
        import hashlib
        from piqb.engine import assess, write, SPEC
        from piquet.prosetrace import snap_dir
        bid = bid or (datetime.now(TZ).strftime("%Y%m%d-%H%M%S") + "-" + hashlib.sha256(pdf).hexdigest()[:8])
        base, k = bid, 1
        while os.path.exists(os.path.join(LIB_BUILDS, bid)):        # the same bytes twice in one second: a numbered sibling
            k += 1
            bid = f"{base}-r{k}"
        d = os.path.join(LIB_BUILDS, bid)
        os.makedirs(d, exist_ok=False)
        files = {"prose.pdf": pdf, "prose-sources.pdf": cpdf}
        if issue is not None:
            files["issue.json"] = json.dumps(issue, ensure_ascii=False).encode("utf-8")
        if pages is not None:
            files["pages.json"] = json.dumps({"pages": pages, "meta": meta or {}, "companion": companion or ""}, ensure_ascii=False).encode("utf-8")
        hashes = {}
        for name, data in files.items():
            if data:
                with open(os.path.join(d, name), "wb") as f:
                    f.write(data)
                hashes[{"prose.pdf": "pdf", "prose-sources.pdf": "sources", "issue.json": "issue", "pages.json": "pages"}[name]] = hashlib.sha256(data).hexdigest()
        par = None
        if parent:
            with open(os.path.join(LIB_BUILDS, parent, "status.json"), encoding="utf-8") as f:
                par = json.load(f)
        # Offline it reads only the pages kept; online it reads those first and keeps each new page it reads (keep).
        piqb_live_begin("online" if fetch else "local", bid, parent or "", pages=len(pages) if isinstance(pages, list) else 0)
        try:
            sc, rows = assess(pdf, fetch, snap_dir(DATA) if fetch is None or keep else None, keep=keep, progress=piqb_live_rows)
        except Exception as e:
            piqb_live_end(error=e)
            raise
        piqb_live_end(sc)
        sc = write(d, sc, rows, {"issue": "prose.pdf", "sha256": hashes["pdf"], "benchmark": SPEC["version"],
                                 "engine": "none", "offline": fetch is None, "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        ready = sc["decision"].startswith("RECOMMEND") and sc["score"] >= LIB_GATE
        # PIQB's own outputs and the code that made them are hashed with the publication, so the signed record
        # covers the assessment as well as the issue.
        for name, role in (("score.json", "score"), ("claims.json", "claims"), ("claims.csv", "claims_csv"), ("report.md", "report")):
            fp_ = os.path.join(d, name)
            if os.path.exists(fp_):
                with open(fp_, "rb") as f:
                    hashes[role] = hashlib.sha256(f.read()).hexdigest()
        eng = hashlib.sha256()
        for name in ("engine.py", "score.py", "benchmark.json"):
            try:
                with open(os.path.join(ROOT, "piqb", name), "rb") as f:
                    eng.update(f.read())
            except OSError:
                pass
        st = {"id": bid, "root": (par or {}).get("root") or parent or bid, "parent": parent, "rev": ((par or {}).get("rev") or 0) + 1,
              "score": sc["score"], "decision": sc["decision"], "assessment": sc["assessment_status"],
              "benchmark": SPEC["version"], "engine": "none", "offline": fetch is None, "engine_sha256": eng.hexdigest(),
              "status": "READY FOR SIGN-OFF" if ready else "EDITOR REVIEW", "at": time.time(), "hashes": hashes,
              "pages": (issue or {}).get("page_count") or len(pages or []), "layout": (meta or {}).get("layout"), "tokens": (meta or {}).get("tokens")}
        with open(os.path.join(d, "status.json"), "w", encoding="utf-8") as f:
            json.dump(st, f)
        with open(os.path.join(d, "audit.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), "kind": "assessed", "who": {}, "score": sc["score"], "decision": sc["decision"],
                                "state": st["status"], "parent": parent, "hashes": hashes}) + "\n")
        return st
    except Exception as e:
        log(f"PROSE build: PIQB could not score it: {e}")
        st = {"id": "", "score": None, "decision": "HOLD", "status": "EDITOR REVIEW", "error": str(e)[:200]}
        # The build stays, held, for debugging: its files are written before PIQB reads them.
        d = os.path.join(LIB_BUILDS, bid) if bid else ""
        if d and os.path.isdir(d) and not os.path.exists(os.path.join(d, "status.json")):
            st.update(id=bid, root=parent or bid, parent=parent, rev=1, at=time.time(), hashes=locals().get("hashes") or {},
                      pages=(issue or {}).get("page_count") or len(pages or []), layout=(meta or {}).get("layout"), tokens=(meta or {}).get("tokens"))
            with open(os.path.join(d, "status.json"), "w", encoding="utf-8") as f:
                json.dump(st, f)
        return st


def lib_build_status(bid=None):
    """A kept build's status (the newest when bid is None), or None."""
    try:
        ids = os.listdir(LIB_BUILDS)
    except OSError:
        return None
    if not bid and ids:
        # The newest by when it was kept (two builds can share a second, and an id sorts by its hash after that).
        bid = max(ids, key=lambda i: (os.path.getmtime(os.path.join(LIB_BUILDS, i, "status.json")) if os.path.exists(os.path.join(LIB_BUILDS, i, "status.json")) else 0, i))
    try:
        with open(os.path.join(LIB_BUILDS, bid, "status.json"), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError, TypeError):
        return None
    # 's states as names them (piquet/proseissue.py).
    st["status"] = {"FAILED": "EDITOR REVIEW", "AWAITING SIGN-OFF": "READY FOR SIGN-OFF", "APPROVED": "APPROVED / SIGNED"}.get(st.get("status"), st.get("status"))
    return st


def lib_send(tokens, mode, ids=None, wormhole="auto", step=lambda t: None, layout="screen", sender=None, draft=False, bid=None):
    """Do with the pick what was asked: "pdf" (build a draft to open or download here), "wormhole" (put the signed issue
    on Wormhole, its link and QR code shown here), "dossier" (send the signed issue to the dossiers picked: attached where
    it fits their push, else put on Wormhole once and its QR code sent). only the exact signed revision of the same
    pick and layout leaves this machine, its files checked against the hashes signed; a draft is never sent."""
    from piquet.editions import wormhole_publish, qr_png  # imported when called: defined later
    from piquet.gfxpush import gp_cap  # imported when called: defined later
    from piquet.notify import dossier, deliver  # imported when called: defined later
    picked = [d for d in (dossier(i) for i in ids or []) if d and d["topic"]] if mode == "dossier" else []
    if mode == "dossier" and not picked:
        raise ValueError("Pick a dossier.")
    from piquet.proseissue import signed_for, send_record, draft_record  # imported when called: defined later
    if mode == "pdf":
        pdf, n = lib_pdf(tokens, step, layout)
        bst = LIB_PRE.get("build") or {}
    elif draft:
        # Sent as a draft, by the editor's choice: DRAFT across every page, never recorded as a release.
        pdf, n, bst = lib_draft_pdf(tokens, layout, bid, step)
        bst = dict(bst, draft=True)
    else:
        bst, pdf = signed_for(tokens, layout)      # raises when no signed revision of this pick and layout is intact
        n = bst.get("pages") or 0
    day = datetime.fromtimestamp(lib_book()["asof"] or time.time(), TZ)
    name = lib_pick_name(tokens)
    slug = f"piquet-prose-{day:%Y%m%d}" + ("-DRAFT" if draft and mode != "pdf" else "")
    out = {"pages": n, "mb": round(len(pdf) / 1048576, 1), "name": name, "layout": layout, "small": LIB_PRE["pages"][:40] if mode == "pdf" else []}
    wh = None
    fits = {d["id"]: len(pdf) <= gp_cap(d) and not d["encrypt"].get("on") for d in picked}
    out["build"] = bst
    want_wh = mode == "wormhole" or (mode == "dossier" and (wormhole == "always" or (wormhole == "auto" and not all(fits.values()))))
    if want_wh:
        w = wormhole_publish(pdf, slug + ".pdf", step)
        png = qr_png(w["url"])
        wh = {"url": w["url"], "until": w["expires"], "mb": round(w["size"] / 1048576, 1), "png": png}
        out["wormhole"] = {"url": w["url"], "until": w["expires"], "mb": wh["mb"], "qr": base64.b64encode(png).decode() if png else ""}
        (draft_record if bst.get("draft") else send_record)(bst.get("id"), sender, "Wormhole", w["url"])
    if mode == "dossier":
        rs = bst.get("release") or ({"state": "DRAFT", "score": bst.get("score")} if bst.get("draft") else
                                    {"state": "SIGNED", "score": bst.get("score"), "editor": (bst.get("editor") or {}).get("name", ""), "signed": bst.get("signed")})
        title = f"{EP_BOOK}, edition of {day.day} {day:%B %Y}: {name} ({rs['state']})"
        text = f"{n} pages. {state_line(rs)}." + (" PIQUET DRAFT across every page. " if rs["state"] != "SIGNED" else " ") + \
            "Every figure's source is at the foot of its page; the full source tables are the companion PDF on PROSE."
        sent, errs = [], []
        for d in picked:
            step(f"Sending to {d['name']}")
            try:
                if fits[d["id"]] and wormhole != "always":
                    deliver(d, "request", title, text, None, pdf, slug + ".pdf", force_attach=True)
                elif wh:
                    until = datetime.fromtimestamp(wh["until"], TZ).strftime("%a %d %b %H:%M")
                    sealed = bool(d["encrypt"].get("on"))
                    deliver(d, "request", title, text + f"\n\nThe PDF ({wh['mb']} MB) is on Wormhole: scan the code or open the link. It works until {until}.\n{wh['url']}",
                            wh["url"], None if sealed else wh["png"], None if sealed else slug + "-qr.png", force_attach=not sealed)
                else:
                    raise ValueError("the PDF is too large for its push and Wormhole is off")
                sent.append(d["name"])
                (draft_record if bst.get("draft") else send_record)(bst.get("id"), sender, "dossier", d["name"])
            except Exception as e:
                errs.append(f"{d['name']}: {e}"[:200])
            time.sleep(3)
        out.update(sent=sent, errors=errs)
        record("push", "encyclopedia", "ok" if sent else "fail", f"{title} sent to {', '.join(sent) or 'no dossier'}" + (f"; {'; '.join(errs)[:200]}" if errs else ""))
    return out


def lib_send_start(tokens, mode, ids=None, wormhole="auto", layout="screen", sender=None, draft=False, bid=None):
    """lib_send in the background; lib_send_status() is its progress line and outcome."""
    if mode not in ("pdf", "wormhole", "dossier"):
        raise ValueError("Download, Wormhole or a dossier?")
    if layout not in LIB_LAYOUTS:
        raise ValueError("Which layout?")
    est = lib_estimate(tokens)
    if LIB_SEND["run"]:
        raise ValueError("PROSE is already being built.")
    LIB_SEND.update(run=True, last={"state": "building", "step": "Starting", "mode": mode, "at": time.time(), "pages": est["pages"], "name": est["name"]})

    def go():
        def step(t):
            LIB_SEND["last"].update(step=t)
            job_step(t)
        try:
            LIB_SEND["last"].update(state="done", step="", **lib_send(tokens, mode, ids, wormhole, step, layout, sender, draft, bid))
        except Exception as e:
            LIB_SEND["last"].update(state="failed", step="", error=str(e)[:300])
            record("push", "encyclopedia", "fail", f"{EP_BOOK} not built: {e}"[:300])
            raise
        finally:
            LIB_SEND["run"] = False
        return f"{EP_BOOK} built: {LIB_SEND['last'].get('pages') or est['pages']} pages"
    job_thread(f"Building {EP_BOOK}" + (" as a draft" if draft and mode != "pdf" else "") + {"pdf": "", "wormhole": " for Wormhole", "dossier": " for the dossiers"}[mode], go)
    return dict(LIB_SEND["last"])


def lib_send_status():
    return {"run": LIB_SEND["run"], "last": LIB_SEND["last"], "pdf": os.path.exists(LIB_PDF),
            "pdf_at": os.path.getmtime(LIB_PDF) if os.path.exists(LIB_PDF) else None, "sources": os.path.exists(LIB_PDF_SRC), "layouts": LIB_LAYOUTS}


def lib_to_pub(tokens, pid="", did="", on=True):
    """Put a pick of the book in an editorial, each sheet a page of its own after the graphics (or take it out)."""
    from piquet.editions import pubs, pub_for_dossier, pub_save, clean_pub  # imported when called: defined later
    lib_pick(tokens)
    whole = next((t for t in ("all", "monthly", "weekly") if t in tokens), None)
    toks = [whole] if whole else [t for t in tokens if LIB_TOKEN_RX.fullmatch(t)]
    ref = "lib|" + ",".join(toks)
    if not LIB_REF_RX.fullmatch(ref):
        raise ValueError("Too many entries picked for one editorial.")
    if did:
        p, _made = pub_for_dossier(did)
    else:
        p = pubs().get(pid)
        if not p:
            raise LookupError("No such editorial.")
    lay = p.get("layout") or {}
    have = [x for x in (lay.get("enc") or []) if not x.startswith("lib|")]
    p = pub_save(clean_pub({**p, "layout": dict(lay, enc=(have + [ref]) if on else have)}, p))
    return {"pub": {"id": p["id"], "name": p.get("name"), "enc": (p.get("layout") or {}).get("enc") or []}}


def lib_pub_html(ref):
    """A pick of the book as editorial pages, each with its title for the contents."""
    try:
        ids = lib_pick(ref[4:].split(","))
    except (LookupError, ValueError):
        return []
    b = lib_book()
    titles = {s["id"]: s["title"] for s in b["sheets"]}
    day = datetime.fromtimestamp(b["asof"] or time.time(), TZ)
    out = []
    for k, sid in enumerate(ids):
        try:
            svg = lib_page_svg(sid)
        except LookupError:
            continue
        fam = spread_family(sid)
        out.append(f"<section class='sec newpage gfxx' data-toc=lib-{k}{f' data-pair={chr(39)}{ep_e(fam)}{chr(39)}' if fam else ''}><div class=sh><p class=spk>{EP_BOOK} · edition of {day.day} {day:%B %Y}</p>"
                   f"<h2>{ep_e(titles.get(sid, ''))}</h2></div><figure class=gfxfig>{draft_svg(svg)}</figure></section>")
    return out


# ---------------------------------------------------------------- Theme and event pages, by week
# Each week's pages on themes across every theater, from what Piquet already holds: its Flash and Immediate events
# (the weekly handoff), the incidents it placed, internet outages (IODA), UN Security Council meetings; and a page
# for each Flash event of the week. Every figure is counted from those records and every item links to its source;
# the bottom line is written from the counts and headlines alone. Kept as editions of the owner "w:themes", so the
# Piquet Encyclopedia files them under Themes and events, newest week first.
TH_OWNER = "w:themes"
TH_NAME = "Events"   # was "Themes and events"; kept editions are renamed as the book reads them
TH_EVENT_KEYS = ("eventa", "eventb", "eventc", "eventd", "evente", "eventf")
TH_IODA = "https://ioda.inetintel.cc.gatech.edu/country/{}"


class _ThD:
    def __init__(self, start, end):
        self.name, self.end = TH_NAME, datetime.fromtimestamp(end - 1, TZ)


def th_handoff(start):
    """The weekly handoff for the ISO week starting at start (the handoff names its week; its own hours differ), or None."""
    wid = datetime.fromtimestamp(start + 43200, TZ).strftime("%G-W%V")
    row = db().execute("SELECT data FROM handoffs WHERE id=?", (f"week-{wid}",)).fetchone()
    return json.loads(row[0]) if row else None


def th_span(start, end):
    s, e = datetime.fromtimestamp(start, TZ), datetime.fromtimestamp(end - 1, TZ)
    return f"{s.day} to {e.day} {e:%B %Y}" if s.month == e.month else f"{s.day} {s:%B} to {e.day} {e:%B %Y}"


def th_against(n, prev, unit):
    if prev is None:
        return f"{n:,} {unit}"
    return f"{n:,} {unit}, against {prev:,} the week before"


def th_prev(sql, col_min, start, args=()):
    """The week before's count, or None when Piquet did not hold that whole week (its first record is later than the
    week's start), so a part-week is never compared with a full one."""
    first = db().execute(col_min).fetchone()[0]
    if first is None or (first > start - 7 * 86400 if isinstance(first, (int, float)) else str(first) > datetime.fromtimestamp(start - 7 * 86400, TZ).date().isoformat()):
        return None
    return db().execute(sql, args).fetchone()[0]


def th_indep(e):
    """(outlets that reported it themselves, syndicated copies) of an event: its own count, or for an event kept before
    the count was kept, read from its reasons ("110 sources (1 core), 102 syndicated copies not counted")."""
    if e.get("n_indep") is not None:
        return e["n_indep"], e.get("n_copies") or 0
    n = e.get("n_sources") or 0
    for w in e.get("why") or []:
        m_ = re.match(r"(\d+) sources \(\d+ core\)(?:, (\d+) syndicated copies not counted)?", w)
        if m_:
            return int(m_.group(1)) - int(m_.group(2) or 0), int(m_.group(2) or 0)
    return n, 0


def th_srcs(e):
    """"8 own sources, 102 copies" or "36 sources": the count a reader can weigh, copies beside it."""
    n, c = th_indep(e)
    return f"{n} source{'s' if n != 1 else ''}" + (f", {c} cop{'ies' if c != 1 else 'y'}" if c else "")


def th_flash_now(e):
    """Whether a kept Flash would still be Flash under the current rules (V2): (True, "") or (False, why). A Flash whose
    Tier 1 terms the current rules all leave out (a war word in a report with no military or conflict category; a term
    every headline carrying it uses for a past war, in a legal sense or in comment) and that had no toll of 50 or a
    magnitude 7 to stand on is not one now. A Flash rated on a toll, a quake or the wire alone stands."""
    from piquet.analysis import T1_WAR, WARLIKE_CATS, t1_terms  # imported when called: defined later
    if (e.get("level") or "").upper() != "FLASH":
        return True, ""
    why = e.get("why") or []
    t1 = next((w.split(": ", 1)[1].split(", ") for w in why if w.startswith("Tier 1 terms: ")), [])
    if not t1:
        return True, ""
    num = lambda rx: max([float(m.group(1).replace(",", "")) for w in why for m in [re.search(rx, w)] if m] or [0])
    if num(r"^Casualty figure .*? up to ([\d,]+)") >= 50 or num(r"^Magnitude (\d+(?:\.\d+)?)") >= 7:
        return True, ""
    cats = set(e.get("categories") or [])
    heads = [e.get("headline") or ""] + [m.get("title") or "" for m in e.get("members") or []]
    keep, dropped = [], []
    for t in t1:
        if t in T1_WAR and not WARLIKE_CATS & cats:
            dropped.append(f"“{t}” in a report with no military or conflict category")
            continue
        carrying = [h for h in heads if t in h.lower()]
        if carrying and not any(x[:6] == t[:6] for h in carrying for x in t1_terms(h)):
            dropped.append(f"“{t}” used for a past war, in a legal sense or in comment")
            continue
        keep.append(t)
    return (True, "") if keep else (False, "; ".join(dropped))


def th_flash(start, end):
    """The week's Flash and Immediate events from its handoff: (theme, events) or None. A kept Flash the current rules
    would not rate Flash (th_flash_now) is listed as "rated Flash at the time; not under the current rules" and gets
    no event page of its own."""
    h = th_handoff(start)
    if not h:
        return None, []
    E = h.get("events") or {}
    evs = [E[i] for i in (h.get("flash") or []) + (h.get("immediate") or []) if i in E]
    if not evs:
        return None, []
    stale = {e["id"]: why for e in evs for ok, why in [th_flash_now(e)] if not ok}
    ph = th_handoff(start - 7 * 86400) or {}
    # The week before is compared only when its handoff held events: an empty one is a week not covered, not a quiet one.
    c, pv = h.get("counts") or {}, ((ph.get("counts") or {}) if ph.get("events") else {})
    nf, ni = c.get("flash", 0), c.get("immediate", 0)
    by = Counter(x for e in evs for x in e.get("countries") or [])
    top = sorted(evs, key=lambda e: (e["id"] in stale, -th_indep(e)[0], -(e.get("first_seen") or 0)))
    lead = top[0]
    bluf = (f"Piquet rated {nf} event{'s' if nf != 1 else ''} Flash and {ni} Immediate in the week"
            + (f", against {pv.get('flash', 0)} and {pv.get('immediate', 0)} the week before" if pv else "") + ". "
            + (f"{len(stale)} of the Flash ratings would not be Flash under the current rules. " if stale else "")
            + (f"Most were in {', '.join(c_ for c_, _ in by.most_common(3))}. " if by else "")
            + f"The most reported: “{lead['headline']}” ({th_srcs(lead)}).")
    lvl = lambda e: "Rated Flash at the time; not under the current rules" if e["id"] in stale else (e.get("level") or "").title()
    rows = [(datetime.fromtimestamp(e["first_seen"], TZ).strftime("%a %-d"), e["headline"], e.get("headline_source") or "", e.get("headline_url") or "",
             f"{lvl(e)} · {th_srcs(e)}") for e in top[:8]]
    pts = [(ep_country_point(c_), c_, n) for c_, n in by.most_common(12)]
    return {"key": "flash", "title": f"{nf + ni} Flash and Immediate events this week", "count": nf + ni,
            "prev": (pv.get("flash", 0) + pv.get("immediate", 0)) if pv else None, "unit": "events", "bluf": bluf, "rows": rows,
            "pins": [(p[0], p[1], c_, n) for p, c_, n in pts if p], "countries": sorted(by), "how": f"Piquet's weekly handoff, {h.get('title', '')}: every event rated Flash or Immediate, by first report.",
            "src": "Piquet's events (each linked below)", "stale": stale}, [e for e in evs if e.get("level") == "FLASH" and e["id"] not in stale]


def th_incidents(start, end):
    if withheld("attacks"):
        return None
    rows = db().execute("SELECT theater, kind, lat, lon, ts, headline, url, place, src FROM incidents WHERE ts >= ? AND ts < ? ORDER BY ts", (start, end)).fetchall()
    rows = [r for r in rows if incident_ok(r[5])]     # rows kept before the rule: a look back, or no attack in the headline
    if len(rows) < 3:
        return None
    prev = th_prev("SELECT COUNT(*) FROM incidents WHERE ts >= ? AND ts < ?", "SELECT MIN(ts) FROM incidents", start, (start - 7 * 86400, start))
    names = {t["id"]: t["name"] for t in theaters_all()}
    by_t, by_k = Counter(r[0] for r in rows), Counter(r[1] for r in rows)
    unk = by_k.pop("other", 0)          # "other" is no kind: fighting reported, its kind not told by the words
    exact = [r for r in rows if r[2] is not None and not (r[7] or "").endswith("*")]
    bluf = (f"Piquet placed {len(rows):,} news reports of attacks across {len(by_t)} theaters (reports, not confirmed distinct incidents)" + (f", against {prev:,} the week before. " if prev is not None else ". ")
            + 
            f"Most were in {', '.join(names.get(t, t) for t, _ in by_t.most_common(3))}"
            + (f"; the commonest kind told: {by_k.most_common(1)[0][0]} ({by_k.most_common(1)[0][1]:,})" if by_k else "")
            + (f"; {unk:,} ({round(100 * unk / len(rows))}%) unclassified, their kind not in the words." if unk else "."))
    seen, top = set(), []
    for r in sorted(rows, key=lambda r: -r[4]):
        if r[5] in seen or not r[6]:
            continue
        seen.add(r[5])
        top.append((datetime.fromtimestamp(r[4], TZ).strftime("%a %-d"), r[5], r[8] or urlparse(r[6]).netloc.replace("www.", ""), r[6],
                    f"{'unclassified' if r[1] == 'other' else r[1]} · {names.get(r[0], r[0])}"))
        if len(top) >= 8:
            break
    tm = {t["id"]: t for t in theaters_all()}
    return {"key": "incidents", "title": f"{len(rows):,} news reports of attacks placed across {len(by_t)} theaters", "count": len(rows), "prev": prev, "unit": "reports placed", "unclassified": unk,
            "countries": sorted({c for tid in by_t for c in (tm.get(tid) or {}).get("countries") or []}),
            "bluf": bluf, "rows": top, "dots": [(r[2], r[3], r[1]) for r in exact][:900],
            "how": "Piquet's incidents placed at a named place in the week (a report placed only at a country's middle is left off the map).", "src": "Piquet's incidents (each linked below)"}


def th_ioda(start, end):
    """The outages that began in [start, end): one per place, IODA's datasources (BGP, active probing, telescope) that saw
    an overlapping outage there joined into one. Each: {country, cc, region, kind, start, stop, score, srcs, running,
    read}, stop the last time it was seen out (start + duration as last read), running when it was still out then."""
    rows = db().execute("SELECT country, cc, region, kind, start, dur, score, src, read FROM ioda WHERE start >= ? AND start < ? ORDER BY start", (start, end)).fetchall()
    out = []
    for country, cc, region, kind, st, dur, score, src, read in rows:
        stop = st + (dur or 0)
        o = next((x for x in out if (x["cc"], x["region"], x["kind"]) == (cc, region, kind) and st <= x["stop"] and stop >= x["start"]), None)
        if o:
            o.update(start=min(o["start"], st), stop=max(o["stop"], stop), score=max(o["score"], score or 0), read=max(o["read"], read or 0))
            o["srcs"] |= {src}
        else:
            out.append({"country": country, "cc": cc, "region": region, "kind": kind, "start": st, "stop": stop, "score": score or 0,
                        "srcs": {src}, "read": read or 0})
    for o in out:   # still out when last read: IODA's duration then runs to the read
        o["running"] = bool(o["read"]) and o["stop"] >= o["read"] - 2 * 3600
    return sorted(out, key=lambda o: -o["score"])


def th_hm(sec):
    return f"{int(sec // 3600)} h {int(sec % 3600 // 60)} min"


def th_outage_line(o, end):
    """"Bioko Norte, Equatorial Guinea: 92 h in the week, alert still open when read on 21 Nov": the alert's time inside
    the week, and how it went on after (an alert, not a confirmed outage)."""
    where = f"{o['region'] + ', ' if o['region'] and o['kind'] == 'region' else ''}{o['country']}"
    if o["stop"] <= end:
        return f"{where}: {th_hm(o['stop'] - o['start'])}" + (" so far" if o["running"] else "")
    tail = f"alert still open when read on {datetime.fromtimestamp(o['read'], TZ):%-d %b}" if o["running"] else f"alert closed {datetime.fromtimestamp(o['stop'], TZ):%-d %b}"
    return f"{where}: {th_hm(end - o['start'])} in the week, {tail}"


def th_outages(start, end):
    """The week's IODA alerts: independent alerts on the map and in the bottom line, from the same rows; alerts
    that start, last and score alike across unrelated countries counted apart as suspected artifacts (correlated),
    never drawn as outages; the window's end and the time IODA was read kept apart."""
    from piquet.proseioda import classify  # imported when called: defined later
    outs = th_ioda(start, end)
    if not outs:
        return None
    ind, sus, sets = classify(outs)
    # The week before is compared only when Piquet was reading IODA from its start: IODA hands back outages that began
    # days before the first read, so the oldest outage is no sign the week was covered.
    first = db().execute("SELECT MIN(read) FROM ioda").fetchone()[0]
    prev = len(classify(th_ioda(start - 7 * 86400, start))[0]) if first and first <= start - 7 * 86400 else None
    by = Counter(o["country"] for o in ind)
    nreg = sum(1 for o in ind if o["kind"] == "region")
    pins = by.most_common(14)
    read = max((o["read"] for o in outs), default=0)
    bluf = (f"IODA's detectors raised {len(ind):,} alert{'' if len(ind) == 1 else 's'} (signals below the expected, not confirmed outages) in {len(by)} countr{'y' if len(by) == 1 else 'ies'}"
            + (f", {nreg:,} of them for a region rather than a whole country" if nreg else "")
            + (f", against {prev:,} the week before. " if prev is not None else ". ")
            + (f"Most were in {', '.join(c_ for c_, _ in pins[:3])}." if pins else "")
            + (f" Another {len(sus):,} alerts in {len(sets)} set{'s' if len(sets) != 1 else ''} began together, lasted and scored alike across "
               f"{len({o['country'] for o in sus})} countries: suspected artifacts (correlated), left off the map." if sus else ""))
    top = [(datetime.fromtimestamp(o["start"], TZ).strftime("%a %-d"), th_outage_line(o, end), "IODA", TH_IODA.format(o["cc"]) if o["cc"] else "https://ioda.inetintel.cc.gatech.edu/",
            f"{o['kind']} · score {int(o['score']):,}") for o in ind[:8]]
    pts = [(ep_country_point(c_), c_, n) for c_, n in pins]
    sub = (f"{th_span(start, end)} · {th_against(len(ind), prev, 'alerts')} · window to {datetime.fromtimestamp(end - 1, TZ):%-d %b}"
           + (f", IODA read {datetime.fromtimestamp(read, TZ):%-d %b %H:%M}" if read else ""))
    return {"key": "outages", "title": f"{len(ind):,} IODA alert{'' if len(ind) == 1 else 's'} in {len(by)} countr{'y' if len(by) == 1 else 'ies'}", "count": len(ind), "prev": prev, "unit": "alerts", "bluf": bluf,
            "rows": top, "pins": [(p[0], p[1], c_, n) for p, c_, n in pts if p], "countries": sorted(by), "suspected": len(sus), "sub": sub,
            "how": "IODA (Internet Outage Detection and Analysis, Georgia Tech): every alert that began in the week, country and region, one per place "
                   "however many of IODA's signals raised it; time counted inside the week. A score is how far the signals fell below the expected, not people cut off. "
                   "Alerts that start within 15 minutes, last and score within a tenth of each other in three or more countries are counted apart as suspected artifacts.",
            "src": "IODA, Georgia Tech", "src_url": "https://ioda.inetintel.cc.gatech.edu/",
            # Every other figure the page prints, cited to IODA as imported (the feed is the citation).
            "figures": [(f"Alerts for a region, not a whole country", f"{nreg:,}")] * bool(nreg)
                       + ([("Suspected artifacts: alerts", f"{len(sus):,}"), ("Suspected artifacts: sets", f"{len(sets):,}"),
                           ("Suspected artifacts: countries", f"{len({o['country'] for o in sus}):,}")] if sus else [])
                       + [(f"{d}, {t[:60]}: IODA score", n.split("score ", 1)[1]) for d, t, _s, _u, n in top if "score " in n]}


def th_unsc(start, end):
    lo, hi = datetime.fromtimestamp(start, TZ).date().isoformat(), datetime.fromtimestamp(end - 1, TZ).date().isoformat()
    rows = db().execute("SELECT rec, day, topic, press FROM unsc_meet WHERE day >= ? AND day <= ? ORDER BY day", (lo, hi)).fetchall()
    if not rows:
        return None
    p0 = (datetime.fromtimestamp(start, TZ) - timedelta(days=7)).date().isoformat()
    prev = th_prev("SELECT COUNT(*) FROM unsc_meet WHERE day >= ? AND day < ?", "SELECT MIN(day) FROM unsc_meet", start, (p0, lo))
    by = Counter(r[2] for r in rows)
    bluf = (f"The Security Council met {len(rows)} time{'s' if len(rows) != 1 else ''}" + (f", against {prev} the week before. " if prev is not None else ". ")
            + 
            f"Most often on: {', '.join(t for t, _ in by.most_common(3))}.")
    # Each meeting cited to the list Piquet reads it from (the Dag Hammarskjöld Library's meetings page, an imported feed):
    # its day, topic and record are that list's.
    from piquet.signals import UNSC_MEET_PAGE  # imported when called: defined in a sibling module
    top = [(datetime.fromisoformat(r[1]).strftime("%a %-d"), r[2], "UN", UNSC_MEET_PAGE.format(r[1][:4]), r[0]) for r in rows[:10]]
    return {"key": "unsc", "title": f"The Security Council met {len(rows)} time{'s' if len(rows) != 1 else ''} this week", "count": len(rows), "prev": prev,
            "unit": "meetings", "bluf": bluf, "rows": top, "how": "The UN Security Council's meetings in the week, each with its record and press release.", "src": "United Nations",
            "src_url": f"https://research.un.org/en/docs/sc/quick/meetings/{datetime.fromtimestamp(end - 1, TZ).year}"}


def lay_theme(th, start, end, no, head=None):
    """A theme page: the week's count against the week before as the title, a map of where (pins sized by count, or
    dots), the bottom line, and the week's top items, each linked to its source."""
    def panel(x, y, w, h):
        o = []
        mh = int(h * .5) if th.get("pins") or th.get("dots") else 0
        if mh:
            pts = [(p[0], p[1]) for p in th.get("pins") or []] + [(d[0], d[1]) for d in th.get("dots") or []]
            # places spread across the world get the whole world, so no pin is pushed off its place to fit a frame.
            span = (max(p[1] for p in pts) - min(p[1] for p in pts)) if pts else 0
            box = ep_fit_box(pts, w, mh, (6, 4)) if len(pts) > 1 and span < 120 else (-170.0, -56.0, 180.0, 76.0)
            m, proj, _b = ep_map(box, x, y, w, mh, towns=False)
            o.append(m)
            col = {c: k for c, _, k in ENC_CATS}
            for la, lo_, kind in th.get("dots") or []:
                px, py = proj(la, lo_)
                o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="{col.get(ENC_KIND_CAT.get(kind, "other"), "#9A9A9A")}" fill-opacity=".8" stroke="#1B2430" stroke-width=".4"/>')
            shown = []
            for la, lo_, nm, n in th.get("pins") or []:
                px, py = proj(la, lo_)
                r = min(6 + 3 * math.sqrt(n), mh / 4)
                if not (x <= px <= x + w and y <= py <= y + ep_map_h(mh)):
                    continue        # a pin is drawn on its place or not at all, never moved to the frame's edge
                o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" fill="{EP_ACC}" fill-opacity=".85" stroke="{EP_NAVY}" stroke-width="1.2"/>')
                shown.append((px, py, n))
            # Each pin's count on it; counts too close to read apart are spread, each with a line back to its pin.
            from piquet.ecpages import ec_spread  # imported when called: ecpages imports this module
            spots = ec_spread([(px, py) for px, py, _n in shown], (x + 12, y + 10, x + w - 12, y + ep_map_h(mh) - 6), 24)
            for (px, py, n), (lx, ly) in zip(shown, spots):
                if math.hypot(lx - px, ly - py) > 3:
                    o.append(f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{lx:.1f}" y2="{ly:.1f}" stroke="{EP_NAVY}" stroke-width=".9"/>'
                             f'<rect x="{lx - 3.6 * len(str(n)) - 3:.1f}" y="{ly - 7:.1f}" width="{7.2 * len(str(n)) + 6:.1f}" height="14" rx="3" fill="#FFFFFF" stroke="{EP_NAVY}" stroke-width=".8"/>')
                o.append(ep_tx(lx, ly + 4.5, str(n), 12, 800, EP_NAVY, "middle", EP_GN))
        yy = y + mh + 16
        bl = ep_wrap(th["bluf"], 15, w - 52, .5)[:5]
        bh = 36 + len(bl) * 21
        o += [f'<rect x="{x + 10}" y="{yy}" width="{w - 20}" height="{bh}" rx="4" fill="{EP_CARD}"/><rect x="{x + 10}" y="{yy}" width="5" height="{bh}" fill="{EP_ACC}"/>',
              ep_tx(x + 28, yy + 22, "Bottom line", 13, 800, EP_NAVY, font=EP_GN)]
        o += [ep_tx(x + 28, yy + 44 + i * 21, l_, 15, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(bl)]
        yy += bh + 22
        for day, text, src, _url, note in th["rows"]:
            if yy > y + h - 30:
                break
            ls = ep_wrap(text, 13.5, w - 210, .52)[:2]
            o += [ep_tx(x + 14, yy, day, 12.5, 700, EP_SLATE, font=EP_GN)] + [ep_tx(x + 80, yy + i * 17, l_, 13.5, 400, EP_INK, font=EP_GN) for i, l_ in enumerate(ls)]
            o.append(ep_tx(x + w - 14, yy, (src or "")[:22], 11.5, 600, EP_MUTED, "end", EP_GN))
            o.append(ep_tx(x + w - 14, yy + 15, (note or "")[:26], 11, 400, EP_MUTED, "end", EP_GN))
            yy += max(2, len(ls)) * 17 + 10
        if th.get("key") == "unsc":
            o.append(th_unsc_more(x, yy + 8, w, y + h - yy - 8, end))
        return "".join(o)
    sub = th.get("sub") or f"{th_span(start, end)} · {th_against(th['count'], th['prev'], th['unit'])} · as known on {datetime.fromtimestamp(end - 1, TZ):%-d %b}"
    srcs = [(day, text, src, url) for day, text, src, url, _n in th["rows"] if url]
    # The figures the page prints from the same records: its count, last week's, and each place's pin.
    base = th.get("src_url") or ""
    if base:
        srcs.append((f"{th['title']}: count", f"{th['count']:,}", th["src"], base))
        if th.get("prev") is not None:
            srcs.append((f"{th['unit'].capitalize()} the week before", f"{th['prev']:,}", th["src"], base))
        if th.get("countries"):
            srcs.append(("Countries", f"{len(th['countries']):,}", th["src"], base))
        srcs += [(f"{nm}: {th['unit']}", f"{n:,}", th["src"], base) for _la, _lo, nm, n in th.get("pins") or []]
        srcs += [(lab, val, th["src"], base) for lab, val in th.get("figures") or []]
    if th.get("key") == "unsc":
        srcs += [(f"Meetings, week of {d:%-d %b %Y}", f"{c:,}", "United Nations", f"https://research.un.org/en/docs/sc/quick/meetings/{d.year}")
                 for d, c in th_unsc_weeks(end)]
        srcs += [("", t, "United Nations", u) for t, u in UNSC_ABOUT_SRC]
    return ep_frame_theater(head or _ThD(start, end), no, th["title"], sub, panel, f"* {th['how']} Each item above is linked to its source in the page's table.", th["src"]), srcs


# The Security Council page's lower half: its meetings week by week, and what the Council is, from the UN Charter and
# the Council's own rules of procedure (each line names its article or rule). Drawn when the page is drawn, so kept
# editions get it too.
UNSC_ABOUT = (
    ("What it is", "The Security Council has primary responsibility for the maintenance of international peace and security, "
                   "and every UN member agrees to accept and carry out its decisions (UN Charter, Articles 24 and 25)."),
    ("Who sits on it", "Fifteen members: five permanent (China, France, Russia, the United Kingdom and the United States) and ten "
                       "elected by the General Assembly for two-year terms (Article 23). The presidency rotates each month in the "
                       "English alphabetical order of the members' names (Rules of procedure, rule 18)."),
    ("Why it meets", "Any UN member may bring a dispute or a situation to its attention (Article 35), and so may the "
                     "Secretary-General (Article 99). Many meetings are set in advance: a briefing on a report the Council asked "
                     "for, or the renewal of a peacekeeping or sanctions mandate."),
    ("What a meeting can lead to", "A call on the parties to settle by peaceful means (Chapter VI), or, on a threat to the peace, "
                                   "sanctions (Article 41) or the use of force (Article 42). A decision needs nine votes and no "
                                   "veto from a permanent member (Article 27)."),
    ("Reading the list", "S/PV is the verbatim record of a meeting. \u201c(closed)\u201d marks a private meeting, which publishes a "
                         "communiqu\u00e9 in place of a verbatim record (rules 48 and 55)."),
)
UNSC_ABOUT_SRC = (("Charter of the United Nations", "https://www.un.org/en/about-us/un-charter/full-text"),
                  ("Security Council, provisional rules of procedure (S/96/Rev.7)", "https://docs.un.org/en/S/96/Rev.7"))


def th_unsc_weeks(end, n=12):
    """Security Council meetings in each of the n weeks to end, oldest first: [(week's first day, count)]."""
    out = []
    for k in range(n, 0, -1):
        # By calendar days: a week of seconds across a clock change ran Monday to the next Monday, counting that day twice.
        d0 = datetime.fromtimestamp(end - 1, TZ).date() - timedelta(days=7 * k - 1)
        a = datetime(d0.year, d0.month, d0.day, tzinfo=TZ).timestamp()
        lo, hi = d0.isoformat(), (d0 + timedelta(days=6)).isoformat()
        try:
            c = db().execute("SELECT COUNT(*) FROM unsc_meet WHERE day >= ? AND day <= ?", (lo, hi)).fetchone()[0]
        except sqlite3.Error:
            c = 0
        out.append((datetime.fromtimestamp(a, TZ), c))
    try:
        first = db().execute("SELECT MIN(day) FROM unsc_meet").fetchone()[0]
    except sqlite3.Error:
        first = None
    # Weeks before Piquet's first record are left out rather than drawn as no meetings.
    return [(d, c) for d, c in out if first and d.date().isoformat() >= first[:10] or c]


def th_unsc_more(x, y, w, room, end):
    """The meetings by week as bars, then what the Council is, as far as the room goes."""
    o, yy = [], y
    wk = th_unsc_weeks(end)
    if len(wk) >= 3 and room > 150:
        o.append(ep_tx(x + 14, yy + 14, f"Meetings each week, last {len(wk)} weeks", 13, 800, EP_NAVY, font=EP_GN))
        top, bh, gap = max(c for _, c in wk) or 1, 70, 6
        bw = (w - 28 - gap * (len(wk) - 1)) / len(wk)
        base = yy + 30 + bh
        for i, (d, c) in enumerate(wk):
            bx, hh = x + 14 + i * (bw + gap), bh * c / top
            last = i == len(wk) - 1
            o.append(f'<rect x="{bx:.1f}" y="{base - hh:.1f}" width="{bw:.1f}" height="{hh:.1f}" fill="{EP_ACC if last else EP_SLATE}" fill-opacity="{1 if last else .55}"/>')
            o.append(ep_tx(bx + bw / 2, base - hh - 4, str(c), 11, 700, EP_INK, "middle", EP_GN))
            if i % 2 == len(wk) % 2 or last:
                o.append(ep_tx(bx + bw / 2, base + 14, f"{d:%-d %b}", 10, 400, EP_MUTED, "middle", EP_GN))
        yy = base + 34
    if y + room - yy < 90:
        return "".join(o)
    o.append(ep_tx(x + 14, yy, "About the Security Council", 15, 800, EP_NAVY, font=EP_GN))
    yy += 22
    for head, text in UNSC_ABOUT:
        ls = ep_wrap(text, 13, w - 40, .5)
        if yy + 18 + len(ls) * 17 > y + room:
            break
        o.append(ep_tx(x + 14, yy, head, 12.5, 700, EP_SLATE, font=EP_GN))
        o += [ep_tx(x + 14, yy + 17 + i * 17, l_, 13, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(ls)]
        yy += 17 + len(ls) * 17 + 10
    return "".join(o)


def th_since(e, end, now=None):
    """The latest Piquet holds of an event after its week: the same event read later, or a later event of the same
    kind (its main category) in its countries whose headline shares three or more of its key words, one of them a name
    the event carries (a person, place or group). (day, headline, source, url) or None. Read from the briefs kept
    since the week's end; nothing is downloaded."""
    from piquet.analysis import STOP  # imported when called: defined later
    words = lambda h: {w for w in re.findall(r"[a-z]{4,}", (h or "").lower()) if w not in STOP}
    kw, cs = words(e.get("headline")), set(e.get("countries") or [])
    names = {w for n in e.get("entities") or [] for w in words(n)}
    best = None
    for (d,) in db().execute("SELECT data FROM briefs WHERE created > ? ORDER BY created DESC LIMIT 60", (end,)).fetchall():
        try:
            R = (json.loads(d).get("reports") or {}).values()
        except ValueError:
            continue
        for r in R:
            last = r.get("last_seen") or r.get("first_seen") or 0
            if last <= max(end, e.get("last_seen") or 0):
                continue
            same = r.get("id") == e.get("id")
            if not same:
                shared = kw & words(r.get("headline")) if cs & set(r.get("countries") or []) else set()
                if len(shared) < 3 or not shared & names or (e.get("primary") and r.get("primary") != e.get("primary")):
                    continue
            k = (same, last)
            if not best or k > best[0]:
                best = (k, (datetime.fromtimestamp(last, TZ).strftime("%-d %b"), r.get("headline") or "", r.get("headline_source") or "", r.get("headline_url") or ""))
    return best[1] if best else None


def lay_event(e, start, end, no):
    """An event page: what, where, when, who reported it and why Piquet rated it, each from the event's record."""
    fs, ls_ = datetime.fromtimestamp(e["first_seen"], TZ), datetime.fromtimestamp(e.get("last_seen") or e["first_seen"], TZ)
    cs = e.get("countries") or []
    since = th_since(e, end)

    def panel(x, y, w, h):
        o = []
        mh = int(h * .56)
        pts = [p for p in (ep_country_point(c_) for c_ in cs) if p]
        box = ep_fit_box(pts, w, mh, (8, 6)) if pts else (-170.0, -56.0, 180.0, 76.0)
        m, proj, _b = ep_map(box, x, y, w, mh, shade=[(c_, "#F5D49A") for c_ in cs], towns=False)
        o.append(m)
        for p in pts:
            px, py = proj(*p)
            o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="9" fill="{EP_ALERT}" stroke="#FFFFFF" stroke-width="2"/>')
        yy = y + mh + 34
        facts = [("What", "; ".join(e.get("categories") or []) or (e.get("primary") or "")),
                 ("Where", ", ".join(cs) or "No country named"),
                 ("When", f"First reported {fs:%a %-d %b %H:%M}, last {ls_:%a %-d %b %H:%M}"),
                 *([("Since then (as Piquet holds it)", f"{since[0]}: {since[1]}" + (f" ({since[2]})" if since[2] else ""))] if since else []),
                 ("Reported by", f"{th_srcs(e)}: " + ", ".join((e.get("sources") or [])[:8])),
                 ("Why Piquet rated it " + (e.get("level") or "").title(), "; ".join(e.get("why") or []))]
        for lab, txt in facts:          # each label over its text, so a long label never meets it
            tl = ep_wrap(txt, 14, w - 40, .52)[:3]
            if yy + 20 + len(tl) * 19 > y + h - 10:
                break
            o.append(ep_tx(x + 14, yy, lab, 13, 800, EP_NAVY, font=EP_GN))
            o += [ep_tx(x + 14, yy + 20 + i * 19, l_, 14, 400, EP_INK, font=EP_GN) for i, l_ in enumerate(tl)]
            yy += 20 + max(1, len(tl)) * 19 + 12
        return "".join(o)
    sub = f"{(e.get('level') or '').title()} · {fs:%-d %B %Y} · {th_srcs(e)} · as known on {datetime.fromtimestamp(end - 1, TZ):%-d %b}"
    src = [("The event's first report", f"“{e['headline']}”", e.get("headline_source") or "report", e.get("headline_url") or "")]
    if since and since[3]:
        src.append(("Since then", f"“{since[1]}”", since[2] or "report", since[3]))
    return ep_frame_theater(_ThD(start, end), no, e["headline"], sub, panel,
                            "* From the event's record in Piquet: its countries, first and last report, its sources and the reasons for its rating.",
                            f"{e.get('headline_source') or 'the first report'}; Piquet's events."), src


def th_countries(key, themes, fevents, src):
    """The countries a theme or event page touches: its pins, its event's countries, the countries of the theaters
    its incidents are in, and any country its items name."""
    names = {c for r in (LEX.get("regions") or {}).values() for c in r}
    out = set()
    if key.startswith("event"):
        i = TH_EVENT_KEYS.index(key)
        evs = sorted(fevents, key=lambda e: -th_indep(e)[0])
        out |= set(evs[i].get("countries") or []) if i < len(evs) else set()
    else:
        t = next((x for x in themes if x["key"] == key), {})
        out |= {p[2] for p in t.get("pins") or []} | set(t.get("countries") or [])
    text = " ".join(f"{a} {b}" for a, b, _c, _u in src)
    out |= {c for c in names if len(c) > 3 and c in text}
    return sorted(out)


def th_build_week(start, end):
    """Build and keep the theme edition for a week (Monday to Sunday). Returns the edition, or None with no themes."""
    wid = datetime.fromtimestamp(start, TZ).strftime("%G-W%V")
    def safe(fn):     # a theme whose records were never read (its table not made yet) is left out
        try:
            return fn(start, end)
        except sqlite3.OperationalError:
            return None
    flash, fevents = safe(th_flash) or (None, [])
    themes = [t for t in (flash, safe(th_incidents), safe(th_outages), safe(th_unsc)) if t]
    # Close encounters across every theater: the tally and Russia and NATO since 1990, each page the
    # editor keeps in PROSE (the PROSE page's Close encounters card).
    from piquet.ecpages import EC_EVENT_PAGES  # imported when called: defined later
    from piquet.encounters import ec_prose_page  # imported when called: defined later
    ec_jobs = [(k, t, lambda no, f=f: f(start, end, no)) for k, t, pk, f in EC_EVENT_PAGES if ec_prose_page(pk)]
    from piquet.ecactors import ec_actor_jobs  # imported when called: defined later
    ec_jobs += ec_actor_jobs(start, end)       # China, Russia, NATO, the United States and Taiwan since 1990
    if not themes and not ec_jobs:
        return None
    ed = {"id": f"week-{wid}", "kind": "week", "theater": TH_OWNER, "name": TH_NAME, "label": enc_label(start, end), "start": start, "end": end,
          "at": time.time(), "actors": [], "pages": [], "errors": {}}
    d = ep_dir(TH_OWNER, ed["id"])
    os.makedirs(d, exist_ok=True)
    jobs = [(t["key"], t["title"], lambda no, t=t: lay_theme(t, start, end, no)) for t in themes]
    jobs += ec_jobs
    jobs += [(k, f"Event: {e['headline'][:80]}", lambda no, e=e: lay_event(e, start, end, no)) for k, e in zip(TH_EVENT_KEYS, sorted(fevents, key=lambda e: -th_indep(e)[0]))]
    for i, (key, title, fn) in enumerate(jobs):
        _Ck.boxes, _Ck.pics, _Ck.ids, _Ck.pre = [], [], 0, f"th{key}"
        MapLog.reset()
        try:
            svg, src = fn(i + 1)
            # Its maps and figure-to-source table ride in the page, as every other page's do (F0): without them the
            # machine-readable issue said the page claimed nothing.
            snap = MapLog.snapshot()
            svg = mr_with_meta(ep_declutter(svg, {"maps": snap}), {"layout": "encounters" if key.startswith("ec") else "theme" if not key.startswith("event") else "event", "maps": snap,
                                     "sources": [{"figure": a, "value": b, "source": c, "url": u} for a, b, c, u in src]})
            bad = ep_check(svg)
            if bad:
                log(f"theme pages: {key}: layout check: {'; '.join(bad)}")
        except Exception as e:
            log(f"theme pages: {key}: {e}")
            ed["pages"].append({"key": key, "title": title, "on": False, "drawn": False, "why": str(e)[:160]})
            continue
        with open(os.path.join(d, key + ".svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        ed["pages"].append({"key": key, "title": title, "on": True, "drawn": True,
                            "layout_name": "Encounter page" if key.startswith("ec") else "Theme page" if not key.startswith("event") else "Event page",
                            "countries": th_countries(key, themes, fevents, src),
                            "sources": [{"figure": a, "value": b, "source": c, "url": u} for a, b, c, u in src]})
    ed["themes"] = {t["key"]: {"count": t.get("count"), "prev": t.get("prev"), "unclassified": t.get("unclassified", 0)} for t in themes}
    ed["rules"], ed["drawn_with"], ed["drawn_at"], ed["th_rules"] = ENC_RULES, VERSION.get("commit") or "", time.time(), TH_RULES
    ed["preprint"] = enc_preprint(ed)
    enc_keep(ed)
    return ed


# The theme pages' own drawing rules: when they change (IODA pins kept on the map, the Security Council
# page filled), the newest theme week is drawn again from Piquet's own records the next time the book is put together.
TH_RULES = 6      # 6: the encounter pages' sources row by row. 5: the close-encounter pages (the tally, Russia and NATO since 1990). 4: the date line fits the page and country names stay inside the map. 3: theme pages carry their maps and figure tables in the page


def th_refresh_newest():
    try:
        eds = [e for e in enc_list(TH_OWNER) if e.get("kind") == "week"]
    except Exception:
        return False
    if not eds:
        return False
    top = max(eds, key=lambda e: e.get("end") or 0)
    try:
        ed = enc_get(TH_OWNER, top["id"])
    except Exception:
        return False
    if ed.get("th_rules") == TH_RULES:
        return False
    try:
        th_build_week(ed["start"], ed["end"])
        log(f"theme pages: {top['id']} drawn again under the current rules")
        return True
    except Exception as e:
        log(f"theme pages: {top['id']}: {e}")
        return False


def th_build_missing(limit=8, force=False):
    """Theme editions for the weekly handoffs kept that have none yet, newest first (nothing is downloaded); with force,
    every kept week is built again from what Piquet holds now, the ones already made too."""
    have = set() if force else {e["id"] for e in enc_list(TH_OWNER)}
    made = []
    rows = db().execute("SELECT id FROM handoffs WHERE kind='week' AND id LIKE 'week-____-W__' ORDER BY start DESC LIMIT ?", (limit,)).fetchall()
    for n, (hid,) in enumerate(rows):
        wid = hid[5:]
        job_step(f"week {wid}", n, len(rows))
        mon = datetime.strptime(wid + "-1", "%G-W%V-%u").replace(tzinfo=TZ)
        start, end = mon.timestamp(), (mon + timedelta(days=7)).timestamp()
        if f"week-{wid}" in have or end > time.time():
            continue
        if th_build_week(start, end):
            made.append(wid)
    return {"made": made}


# ---------------------------------------------------------------- Encyclopedia pages in a dossier (a preview)
# What a dossier's next issue would carry if it took encyclopedia pages: the entries for its subject (the theaters
# in its regions or named by its words, the groups it watches), this week's theme pages that touch its countries,
# and the data pages of its countries; each page with why it was picked. Shown on the dossier's Preview tab, opened
# as a PDF, or added to the dossier's editorial by hand; nothing is sent from here.
def dossier_countries(d):
    """The countries a dossier's filter names: those of its regions, and any its words name."""
    regs = LEX.get("regions") or {}
    cs = {c for r in (d.get("filter") or {}).get("regions") or [] for c in (regs.get(r) or {})}
    allc = {c.lower(): c for r in regs.values() for c in r}
    cs |= {allc[w.lower()] for w in (d.get("filter") or {}).get("words") or [] if w.lower() in allc}
    return cs


def dossier_enc(d):
    """{"subject", "pages": [{id, owner, eid, key, title, entry, why}]} for a dossier, in the order they would run."""
    f = d.get("filter") or {}
    words = [w.lower() for w in f.get("words") or [] if len(w) >= 3]
    groups = set(f.get("groups") or [])
    cs = dossier_countries(d)
    scoped = bool(cs or groups or words)
    b = lib_book()
    tmap = {t["id"]: t for t in theaters_all()}
    out, seen = [], set()

    def add(sid, title, entry, why):
        if sid not in seen:
            seen.add(sid)
            owner = eid = key = ""
            if sid.startswith("pg:"):
                owner, eid, key = sid[3:].split("|")
            out.append({"id": sid, "owner": owner, "eid": eid, "key": key, "title": title, "entry": entry, "why": why})
    # A dossier picks from each edition's own pages, not the shortened book's (lib_trim).
    full = {e["owner"]: e for e in lib_entries()}
    th = full.get(TH_OWNER)
    if th:
        for p in th["newest"]["pages"]:
            pc = set(p.get("countries") or [])
            if not scoped or pc & cs:
                add(f"pg:{TH_OWNER}|{th['newest']['eid']}|{p['key']}", p["title"], TH_NAME,
                    "this week's theme" if not scoped else f"this week's theme, touching {', '.join(sorted(pc & cs)[:3])}")
    for ch in b["chapters"]:
        for e in ch["entries"]:
            why = ""
            if e["kind"] == "groups" and e["owner"][2:] in groups:
                why = "a group it watches"
            elif e["kind"] == "theaters":
                tc = set((tmap.get(e["owner"]) or {}).get("countries") or [])
                hit = sorted(tc & cs)
                if hit:
                    why = f"its countries: {', '.join(hit[:3])}"
                elif any(w in e["name"].lower() for w in words):
                    why = "named by a word it watches"
            if why:
                fe = full.get(e["owner"], e)
                for p in fe["newest"]["pages"]:
                    add(f"pg:{fe['owner']}|{fe['newest']['eid']}|{p['key']}", p["title"], e["name"], why)
        for c, _pg in ch["country_pages"].items():
            if c in cs:
                add(f"cd:{c}", f"{c}: data", c, "one of its countries")
    parts = [x for x in (("regions " + ", ".join(f.get("regions"))) if f.get("regions") else "", ("groups " + ", ".join(sorted(groups))) if groups else "",
                         ("words " + ", ".join(f.get("words"))) if f.get("words") else "") if x]
    subject = ("Its " + "; ".join(parts)) if parts else "No regions, groups or words picked: this week's theme pages only"
    return {"subject": subject, "pages": out, "asof": b["asof"]}


def dossier_enc_pdf(d):
    """The pages picked for a dossier as one PDF, to look at before deciding."""
    from piquet.briefs import html_pdf, PDF_ERR  # imported when called: defined later
    v = dossier_enc(d)
    if not v["pages"]:
        raise LookupError("No PROSE pages match this dossier.")
    if not browser_bin():
        raise ValueError("Chrome is needed to print the PDF.")
    page, n = lib_pdf_html([p["id"] for p in v["pages"]])[:2]
    pdf = html_pdf(page, timeout=max(60, 3 * n))
    if not pdf:
        raise ValueError(f"The PDF could not be printed ({PDF_ERR.get('why') or 'Chrome failed'}).")
    return pdf


def dossier_enc_add(d):
    """Add the picked edition pages to the dossier's own editorial, each edition with just those pages (country data
    pages go in the PDF only). Returns the editorial."""
    v = dossier_enc(d)
    by = {}
    for p in v["pages"]:
        if p["owner"]:
            by.setdefault((p["owner"], p["eid"]), []).append(p["key"])
    if not by:
        raise LookupError("No PROSE pages match this dossier.")
    r = None
    for (owner, eid), keys in by.items():
        r = enc_to_pub(owner, eid, did=d["id"], keys=keys)
    return {**r, "added": sum(len(k) for k in by.values())}


# ---------------------------------------------------------------- The PROSE brief
# Each brief also drawn as a few encyclopedia pages from the very same stories: its bottom line, a page for each of
# its two busiest regions, where its stories are, and what changed since the brief before. Kept beside the brief
# (owner "b:brief", edition "ed-<brief id>", the last EB_KEEP), never pushed: it goes anywhere only when sent by hand.
EB_OWNER = "b:brief"
EB_NAME = "PROSE brief"
EB_KEEP = 42


def eb_rows(R, ids, n=8):
    out = []
    for i in ids:
        r = R.get(i)
        if r:
            out.append((datetime.fromtimestamp(r.get("first_seen") or 0, TZ).strftime("%a %H:%M"), r["headline"], r.get("headline_source") or "",
                        r.get("headline_url") or "", f"{(r.get('level') or '').title()} · {th_srcs(r)}"))
        if len(out) >= n:
            break
    return out


def eb_pins(R, ids, top=14):
    by = Counter(c for i in ids if i in R for c in R[i].get("countries") or [])
    return [(p[0], p[1], c, n) for (c, n), p in ((cn, ep_country_point(cn[0])) for cn in by.most_common(top)) if p], sorted(by)


def eb_themes(b):
    """The trial's pages as theme records, each counted from the brief's own stories and linked to their reports."""
    R, rank = b.get("reports") or {}, b.get("rank") or {}
    pri = [i for i in b.get("priority") or [] if i in R]
    allids = sorted(R, key=lambda i: -rank.get(i, 0))
    lv = Counter(R[i].get("level") for i in allids)
    sub = f"{b.get('title', 'Brief')} · {b.get('window_text', '')}"
    pins, cs = eb_pins(R, b.get("bluf") or pri[:8])
    out = [{"key": "bluf", "title": f"{b.get('title', 'Brief')}: {lv.get('FLASH', 0)} Flash and {lv.get('IMMEDIATE', 0)} Immediate events", "sub": sub,
            "count": len(allids), "prev": None, "unit": "events", "bluf": " ".join(b.get("summary") or []) or "No summary for this brief.",
            "rows": eb_rows(R, b.get("bluf") or pri), "pins": pins, "countries": cs,
            "how": "The brief's BLUF, its own summary and stories, each linked to its first report.", "src": "Piquet's events (each linked below)"}]
    regs = sorted(((r, [i for i in ids if i in R]) for r, ids in (b.get("regions") or {}).items()), key=lambda x: -len(x[1]))
    for k, (reg, ids) in zip(("regiona", "regionb"), [x for x in regs if x[1]][:2]):
        ids = sorted(ids, key=lambda i: -rank.get(i, 0))
        hi = sum(1 for i in ids if R[i].get("level") in ("FLASH", "IMMEDIATE"))
        lead = R[ids[0]]
        pins, cs = eb_pins(R, ids)
        out.append({"key": k, "title": f"{reg}: {len(ids)} of the brief's events", "sub": sub, "count": len(ids), "prev": None, "unit": "events",
                    "bluf": f"{len(ids)} of the brief's events are in {reg}, {hi} rated Flash or Immediate. The most reported: “{lead['headline']}” ({th_srcs(lead)}).",
                    "rows": eb_rows(R, ids), "pins": pins, "countries": cs, "how": f"The brief's stories filed under {reg}, highest ranked first.", "src": "Piquet's events (each linked below)"})
    pins, cs = eb_pins(R, allids, 30)
    by = Counter(c for i in allids for c in R[i].get("countries") or [])
    out.append({"key": "where", "title": f"Where the brief's {len(allids)} stories are", "sub": sub, "count": len(allids), "prev": None, "unit": "events",
                "bluf": (f"The brief's stories name {len(by)} countries; most often {', '.join(f'{c} ({n})' for c, n in by.most_common(4))}." if by else "No countries named."),
                "rows": [("", f"{c}: {n} events", "Piquet's events", "", "") for c, n in by.most_common(8)], "pins": pins, "countries": cs,
                "how": "Every story in the brief, counted once for each country it names.", "src": "Piquet's events"})
    ch = b.get("changes") or {}
    if ch.get("prev"):
        new, esc_, rising = [i for i in ch.get("new") or [] if i in R], ch.get("escalated") or [], ch.get("rising") or []
        lead = R.get(rising[0]["id"]) if rising and rising[0]["id"] in R else None
        rows = [("Higher", R[e["id"]]["headline"], R[e["id"]].get("headline_source") or "", R[e["id"]].get("headline_url") or "", f"{e['from'].title()} → {e['to'].title()}")
                for e in esc_ if e["id"] in R][:4] + eb_rows(R, sorted(new, key=lambda i: -rank.get(i, 0)), 5)
        pins, cs = eb_pins(R, new)
        out.append({"key": "changed", "title": f"What changed since the {ch['prev'].lower()}", "sub": sub, "count": len(new), "prev": None, "unit": "new events",
                    "bluf": f"Since the {ch['prev'].lower()}: {len(new)} new events, {len(esc_)} rated higher, {ch.get('n_faded', 0)} faded."
                            + (f" Rising most: “{lead['headline']}”." if lead else ""),
                    "rows": rows, "pins": pins, "countries": cs, "how": "The brief's changes against the brief before it: new events, those rated higher, those gaining outlets.",
                    "src": "Piquet's events (each linked below)"})
    return out


class _EbD:
    def __init__(self, b):
        self.name, self.end = EB_NAME, datetime.fromtimestamp(b.get("created") or time.time(), TZ)


def eb_build(b):
    """Draw and keep the PROSE brief for a brief. Returns the edition, or None for an empty brief."""
    if not (b.get("reports") or {}):
        return None
    ed = {"id": "ed-" + re.sub(r"[^\w-]+", "-", b["id"])[:20], "kind": "ed", "theater": EB_OWNER, "name": EB_NAME, "label": f"{b.get('title', 'Brief')}, {b.get('dtg', '')}",
          "start": b["window"][0], "end": b["window"][1], "at": time.time(), "brief": b["id"], "actors": [], "pages": [], "errors": {}}
    d = ep_dir(EB_OWNER, ed["id"])
    os.makedirs(d, exist_ok=True)
    for i, th in enumerate(eb_themes(b)):
        _Ck.boxes, _Ck.pics, _Ck.ids, _Ck.pre = [], [], 0, f"eb{th['key']}"
        MapLog.reset()
        try:
            svg, src = lay_theme(th, ed["start"], ed["end"], i + 1, head=_EbD(b))
            snap = MapLog.snapshot()
            svg = mr_with_meta(ep_declutter(svg, {"maps": snap}), {"layout": "brief", "maps": snap,
                                     "sources": [{"figure": a, "value": v, "source": c, "url": u} for a, v, c, u in src]})
        except Exception as e:
            log(f"encyclopedia brief: {th['key']}: {e}")
            continue
        bad = ep_check(svg)
        if bad:
            log(f"encyclopedia brief: {th['key']}: layout check: {'; '.join(bad)}")
        with open(os.path.join(d, th["key"] + ".svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        ed["pages"].append({"key": th["key"], "title": th["title"], "on": True, "drawn": True, "layout_name": "Brief page", "countries": th.get("countries") or [],
                            "sources": [{"figure": a, "value": v, "source": c, "url": u} for a, v, c, u in src]})
    enc_keep(ed)
    keep = sorted(enc_list(EB_OWNER), key=lambda e: -(e.get("at") or 0))[EB_KEEP:]
    for e in keep:
        shutil.rmtree(ep_dir(EB_OWNER, e["id"]), ignore_errors=True)
        try:
            os.remove(enc_path(EB_OWNER, e["id"]))
        except OSError:
            pass
    return ed


def eb_build_later(b):
    """After a brief is saved: its trial pages drawn in the background, so the brief itself is never held up."""
    def go():
        try:
            eb_build(b)
        except Exception as e:
            log(f"encyclopedia brief: {e}")
    threading.Thread(target=go, daemon=True, name="encyclopedia-brief").start()


def eb_view(bid):
    """The trial pages kept for a brief: {"edition", "pages"} or LookupError."""
    eid = "ed-" + re.sub(r"[^\w-]+", "-", str(bid or ""))[:20]
    ed = enc_get(EB_OWNER, eid)
    return {"owner": EB_OWNER, "id": ed["id"], "label": ed["label"], "pages": [{"key": p["key"], "title": p["title"]} for p in ed["pages"] if p.get("drawn")]}



# ================================================================ custom PROSE pages: made from a map
def enc_custom_where():
    """Where a custom page can go: each theater's and area command's newest edition, or the PROSE library on its own."""
    from piquet.military import commands_all  # imported when called: defined later
    out = []
    for t in load_theaters():
        eds = enc_list(t["id"])
        if eds:
            out.append({"owner": t["id"], "name": t["name"], "eid": eds[0]["id"], "label": eds[0].get("label") or ""})
    for c in commands_all():
        if c.get("kind") != "area":
            continue
        eds = enc_list("c:" + c["id"])
        if eds:
            out.append({"owner": "c:" + c["id"], "name": c.get("short") or c["name"], "eid": eds[0]["id"], "label": eds[0].get("label") or ""})
    return {"where": out}


class _CustD:
    def __init__(self, name):
        self.name, self.end, self.revised = name, datetime.now(TZ), False
        self.week_label = f"Custom page, {self.end.day} {self.end:%B %Y}"


def enc_custom_make(mid, title, caption, owner, source=""):
    """A custom PROSE page from a saved map's print: the book's head, the title, the map as large as it fits, the
    caption under it, the sources line and the disclaimer. owner: a theater's or area command's id (added to its newest
    edition) or "library" (kept on its own). Only made when asked."""
    from piquet.mapstudio import map_get, map_print_file  # imported when called: defined later
    m = map_get(mid)
    with open(map_print_file(mid), "rb") as f:
        jpg = f.read()
    title = (str(title or "").strip() or m.get("title") or "Map")[:120]
    caption = str(caption or "").strip()[:1200]
    if owner == "library":
        eid, name = "", "Your pages"
    else:
        w = next((x for x in enc_custom_where()["where"] if x["owner"] == owner), None)
        if not w:
            raise LookupError("That theater or command has no PROSE edition yet.")
        eid, name = w["eid"], w["name"]
    # The map's own shape, fitted into the page's room under the title and over the caption.
    try:
        from PIL import Image  # noqa: F401
        import io
        iw, ih = Image.open(io.BytesIO(jpg)).size
    except Exception:
        iw, ih = 1100, 850
    cap_lines = ep_wrap(caption, 16, EP_W - 96, .5)[:8] if caption else []
    top, bottom = 132, EP_H - 80 - (len(cap_lines) * 22 + 20 if cap_lines else 0)
    room_w, room_h = EP_W - 72, bottom - top
    k = min(room_w / iw, room_h / ih)
    w_, h_ = iw * k, ih * k
    x_ = (EP_W - w_) / 2
    href = "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")

    def body(y0):
        o = [f'<image x="{x_:.1f}" y="{top:.1f}" width="{w_:.1f}" height="{h_:.1f}" href="{href}" preserveAspectRatio="xMidYMid meet"/>',
             f'<rect x="{x_:.1f}" y="{top:.1f}" width="{w_:.1f}" height="{h_:.1f}" fill="none" stroke="#C9C2B4" stroke-width="1"/>']
        yy = top + h_ + 26
        o += [ep_tx(36, yy + i * 22, l_, 16, 400, EP_INK, font=EP_SERIF) for i, l_ in enumerate(cap_lines)]
        return "".join(o)
    _Ck.boxes, _Ck.pics, _Ck.ids, _Ck.pre = [], [], 0, "cust"
    src = source or f"Made by hand in Piquet's Maps from the map \"{m.get('title') or 'Map'}\"; base map and layers as credited on the map"
    svg = ep_frame_house(_CustD(name), title, body, src, None)
    import secrets, string
    cid = "cu" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    row = {"id": cid, "owner": owner, "eid": eid, "title": title, "caption": caption, "map": mid, "source": src, "at": time.time(), "name": name}
    with ENC_CUSTOM_LOCK:
        p = enc_custom_file(row)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            f.write(svg)
        os.replace(p + ".tmp", p)
        enc_custom_save(enc_custom_all() + [row])
    return {"id": cid, "owner": owner, "eid": eid, "name": name, "title": title}


def enc_custom_list():
    """Every custom page made, newest first, with where it went."""
    return {"pages": sorted(enc_custom_all(), key=lambda x: -(x.get("at") or 0))}


# What this file adds, for `from piquet.encpages import *`: every name defined here, underscored ones too.

# ================================================================ rebuild and draw every edition, by hand
# Every kept weekly edition of every theater (and last week's) built again from what Piquet holds now, drawn as it is
# built, then every month with a kept week, then last week for every area command and watched group. Started from the
# Tests page or the Encyclopedia page only; an update never starts it. It reads nothing from the network.
ENC_REBUILD = {"run": False, "at": 0, "msg": ""}


def dp_rebuild_all():
    """Every kept week built again from today's data, then the months. Returns (weeks, months) built."""
    try:
        # today's data includes the encounter records read again with today's code (its three-hourly guard aside)
        from piquet.encounters import ec_cycle  # imported when called: defined in a sibling module
        ec_cycle(force=True)
    except Exception as e:
        log(f"rebuild: close encounters not refreshed: {e}")
    ths = load_theaters()
    tids = [t["id"] for t in ths]
    weeks, months = {enc_week()[0]}, set()
    for t in ths:
        for e in enc_list(t["id"]):
            if e["kind"] == "week" and (e.get("id") or "").startswith("week-"):
                weeks.add(e["id"][5:])
            elif e["kind"] == "month" and (e.get("id") or "").startswith("month-"):
                months.add(e["id"][6:])
    nw = nm = 0
    # Each week, each month, then commands and groups, profiles, theme pages and the new issue: one part of the bar each.
    total = len(weeks) + len(months) + 4
    for i, wid in enumerate(sorted(weeks)):
        job_part(f"Week {wid}", i, total)
        try:
            nw += 1 if enc_build(wid, tids, why="built again from the current baseline")["made"] else 0
        except Exception as ex:
            log(f"rebuild: week {wid}: {ex}")
        y, w = map(int, wid.split("-W"))
        months.add(datetime.fromisocalendar(y, w, 1).strftime("%Y-%m"))
    total = len(weeks) + len(months) + 4
    try:
        from piquet.encscopes import sc_owners  # imported when called: defined later
        scoped = [o for o, *_ in sc_owners()]
    except Exception:
        scoped = []
    for i, ym in enumerate(sorted(months)):
        job_part(f"Month {ym}", len(weeks) + i, total)
        try:
            # the commands' and groups' months too: left out, they kept the copy built before (a revised UN count stayed old)
            nm += 1 if enc_build_month(ym, tids + scoped, why="built again from the current baseline")["made"] else 0
        except Exception as ex:
            log(f"rebuild: month {ym}: {ex}")
    k = len(weeks) + len(months)
    # Last week's editions for the area commands and watched groups, their first.
    job_part("Commands and groups", k, total)
    try:
        from piquet.encscopes import sc_owners  # imported when called: defined later
        enc_build(enc_week()[0], [o for o, *_ in sc_owners()], why="first editions, from the current baseline")
    except Exception as ex:
        log(f"rebuild: commands and groups: {ex}")
    # Each profile's newest edition, from what it holds now.
    job_part("Profiles", k + 1, total)
    try:
        from piquet.encstory import enc_build_story  # imported when called: defined later
        owners = [e["owner"] for e in lib_entries() if str(e["owner"]).startswith("p:")]
        for n, o in enumerate(owners):
            job_step(str(o)[2:], n, len(owners))
            try:
                enc_build_story(o, why="built again by Rebuild")
            except Exception as ex:
                log(f"rebuild: {o}: {ex}")
    except Exception as ex:
        log(f"rebuild: profiles: {ex}")
    # The theme and event pages of every kept week, the ones already made too.
    job_part("Theme pages", k + 2, total)
    try:
        nt = len(th_build_missing(limit=60, force=True)["made"])
    except Exception as ex:
        nt = 0
        log(f"rebuild: themes: {ex}")
    # Then the whole book printed as a new issue from what was just built, scored by PIQB (no sources read), so the
    # PROSE page's Issue shows the rebuild and not the last issue printed by hand.
    job_part("Printing the new issue", k + 3, total)
    issue = ""
    try:
        if LIB_SEND["run"]:
            log("rebuild: the issue was not printed: PROSE is being built already")
        elif not browser_bin():
            log("rebuild: the issue was not printed: Chrome is needed to print it")
        else:
            lib_pdf(["all"], job_step, "screen")
            issue = (LIB_PRE.get("build") or {}).get("id") or ""
    except Exception as ex:
        log(f"rebuild: issue: {ex}")
    return nw, nm, nt, issue


def enc_rebuild_start(who=""):
    """Start the rebuild of every edition in the background, unless one is running. Returns its state."""
    from piquet.baseplan import BP  # imported when called: defined later
    if ENC_REBUILD["run"] or ENC["run"]:
        raise ValueError("Editions are being built already.")
    if BP["run"]:
        raise ValueError("A baseline plan is running; rebuild once it is done.")
    ENC_REBUILD.update(run=True, at=time.time(), msg="Rebuilding")

    def go():
        t0 = time.time()
        try:
            nw, nm, nt, issue = dp_rebuild_all()
            ENC_REBUILD["msg"] = (f"{nw} weeks, {nm} months and {nt} theme weeks built again and drawn"
                                  + (", and a new issue printed and scored" if issue else ", no new issue printed (see the Log)")
                                  + f", in {int(time.time() - t0)} s")
            record("encyclopedia", "rebuild", "ok", f"PROSE built again from the current data{' by ' + who if who else ''}: {ENC_REBUILD['msg']}")
        except Exception as e:
            ENC_REBUILD["msg"] = f"Stopped: {str(e)[:160]}"
            record("encyclopedia", "rebuild", "error", f"PROSE rebuild stopped: {e}")
        finally:
            ENC_REBUILD["run"] = False
    job_thread(f"Rebuilding every {EP_BOOK} edition", go)
    return dict(ENC_REBUILD)


# ================================================================ the pre-print check
# What a careful reader would catch in an edition before it is printed or sent, kept with the edition when it is drawn
# and listed on the Tests page: a group roster that does not match the groups file or counts a body that only attends;
# figures of different years side by side; a rise or fall against a week that was never held; sources too old to stand
# for now. A flag never stops a drawing: the edition is built again, or the data fixed, and checked again.
PP_KIND = {"roster": "Roster", "years": "Mixed years", "firstweek": "First week", "old": "Old source", "stale": "Drawn before the rules",
           "unclassified": "Mostly unclassified", "copies": "Copies counted", "window": "Longer than its window",
           "unreal": "Threat mapped as attack", "abroad": "Place outside the theater", "accident": "Accident in a war toll",
           "summed": "Toll summed by event"}
PP_YEAR = re.compile(r"(?<![\d,.])(19[5-9]\d|20[0-4]\d)(?![\d,])")
PP_MONEY_PAGES = {"cost", "ccost", "gcompare"}
PP_OLD = 3            # a yearly figure more than this many years before the edition's year is old


def enc_preprint(ed):
    """The edition's flags: [{kind, label, page, text}], empty when it reads clean."""
    out = []

    def add(k, page, text):
        if not any(x["kind"] == k and x["text"] == text for x in out):
            out.append({"kind": k, "label": PP_KIND[k], "page": page, "text": text})
    yr = datetime.fromtimestamp(ed.get("end") or time.time(), TZ).year
    if any(p.get("drawn") for p in ed.get("pages") or []) and (ed.get("rules") or 0) < ENC_RULES:
        add("stale", "", "Drawn before the current drawing rules: press Rebuild PROSE.")
    # A theme week: incidents mostly unclassified, an event counted with its copies, a time longer than the week.
    for p in ed.get("pages") or [] if ed.get("theater") == TH_OWNER else []:
        for f in p.get("sources") or []:
            txt = f"{f.get('figure', '')} {f.get('value', '')}"
            hm = re.search(r": (\d+) h \d+ min(?! in the week)", txt)
            if p["key"] == "outages" and hm and int(hm.group(1)) > 7 * 24:
                add("window", "outages", f"{f.get('value') or f.get('figure')}: longer than the week it is shown for.")
    # The audit's checks, run on every kept edition: an attack only weighed or threatened, a pin outside the
    # theater's countries and the ones near it, an accident in the toll, a toll summed event by event (built before
    # one incident, one count).
    tm = next((t for t in theaters_all() if t["id"] == ed.get("theater")), None) or {}
    reach = set(tm.get("countries") or []) | set(tm.get("near") or [])
    for s_ in ed.get("strikes") or []:
        if incident_unreal(s_.get("headline")):
            add("unreal", "map", f"“{s_['headline'][:90]}” is mapped as an attack but only weighs, threatens or plans one.")
        if reach and s_.get("country") and s_["country"] not in reach:
            add("abroad", "map", f"{s_.get('place')} ({s_['country']}) is outside {ed.get('name')} and the countries near it.")
    T_ = ed.get("toll") or {}
    for e in T_.get("events") or []:
        if mishap(e.get("headline")):
            add("accident", "toll", f"“{e['headline'][:90]}” is an accident, not an attack.")
    if T_.get("events") and not any("killed_hi" in d for d in T_.get("days") or []):
        add("summed", "toll", "The toll was added event by event, before one incident was counted once: build it again.")
    th = ed.get("themes") or {}
    inc = th.get("incidents") or {}
    if inc.get("count") and inc.get("unclassified", 0) * 2 > inc["count"]:
        add("unclassified", "incidents", f"{inc['unclassified']:,} of {inc['count']:,} incidents unclassified: their kind is not in the words.")

    # Rosters: the group's members as the groups file lists them now, never itself, never a body that only attends.
    if ed.get("scope") == "group" or ed.get("members") is not None and ed.get("gid"):
        ms = list(ed.get("members") or [])
        if ed.get("name") in ms:
            add("roster", "gmembers", f"{ed['name']} is listed among its own members.")
        for x in (ed.get("roster") or {}).get("attends") or []:
            if x in ms:
                add("roster", "gmembers", f"{x} attends but is counted as a member.")
        g = next((g for g in load_groups() if g["id"] == ed.get("gid")), None)
        if g and set(g.get("members") or []) != set(ms):
            add("roster", "gmembers", f"Kept with {len(ms)} members; the groups file now lists {len(g.get('members') or [])}. Build it again.")
        for p in ed.get("pages") or []:
            for f in p.get("figures") or []:
                if p["key"] == "gmembers" and f.get("label") == "Members" and f.get("value") != len(ms):
                    add("roster", "gmembers", f"Prints {f.get('value')} members; the roster has {len(ms)}.")
    # A rise or fall against a week that was never held.
    for k, s_ in (ed.get("signals") or {}).items():
        if isinstance(s_, dict) and s_.get("prev") not in (None, 0) and s_.get("prev_days") == 0:
            add("firstweek", "numbers", f"{k}: compared with {s_['prev']} from a week with no days held.")
    for t in ed.get("strip") or []:
        w = t.get("weeks") or []
        if len(w) >= 2 and w[-2][1] is None and w[-1][1] is not None and ed.get("pages"):
            p = next((p for p in ed["pages"] if p["key"] == "cstrip"), None)
            for f in (p or {}).get("figures") or []:
                if f.get("label") == t.get("name") and f.get("prev") is not None:
                    add("firstweek", "cstrip", f"{t['name']}: compared with a week not held.")
    # Holdings compared across different years, and old ones.
    F = ed.get("forces") or {}
    if len(F) >= 2:
        sides = list(F.items())[:2]
        b_ = {r["key"]: r for r in sides[1][1]}
        for r in sides[0][1]:
            o = b_.get(r["key"])
            if o and r.get("year") and o.get("year") and r["year"] != o["year"]:
                add("years", "forces", f"{r['label']}: {sides[0][0]} {r['year']} against {sides[1][0]} {o['year']}.")
    for c, rows in F.items():
        olds = sorted({int(r["year"]) for r in rows if str(r.get("year") or "").isdigit() and yr - int(r["year"]) > PP_OLD - 1})
        if olds:
            add("old", "forces", f"{c}: {sum(1 for r in rows if str(r.get('year') or '').isdigit() and int(r['year']) in olds)} counts from "
                                 f"{'-'.join(map(str, sorted({olds[0], olds[-1]})))}, {yr - olds[-1]}{'-' + str(yr - olds[0]) if olds[0] != olds[-1] else ''} years before the edition.")
    # Every drawn page's figure-to-source rows: two years in one row; money figures too old to stand for now.
    for p in ed.get("pages") or []:
        for s_ in p.get("sources") or []:
            row = f"{s_.get('figure', '')} {s_.get('value', '')}"
            ys = sorted({int(y) for y in PP_YEAR.findall(row)})
            if len(ys) >= 2 and ys[-1] - ys[0] > 1:
                add("years", p["key"], f"{s_.get('figure', '')}: {s_.get('value', '')} ({ys[0]} and {ys[-1]} in one row).")
            if p["key"] in PP_MONEY_PAGES and ys and yr - ys[-1] > PP_OLD:
                add("old", p["key"], f"{s_.get('figure', '')}: {s_.get('value', '')}, from {ys[-1]}.")
    return out


def enc_preprint_list():
    """Each owner's newest weekly and monthly editions with their flags, flagged first: [{owner, name, id, label, kind,
    checked, flags}]. Read from the kept editions; nothing is built."""
    owners = [(t["id"], t["name"]) for t in load_theaters() if not t.get("retired")]
    try:
        from piquet.encscopes import sc_owners  # imported when called: defined later
        owners += [(o, n) for o, n, _, _ in sc_owners()]
    except Exception as e:
        log(f"pre-print: owners: {e}")
    owners += [(TH_OWNER, TH_NAME)] + [(e["owner"], e["name"]) for e in lib_entries() if str(e["owner"]).startswith("p:")]
    out = []
    for o, name in owners:
        es = enc_list(o)
        for kind in ("week", "month", "ed"):
            e = next((x for x in es if x.get("kind") == kind), None)
            if not e:
                continue
            try:
                ed = enc_get(o, e["id"])
            except LookupError:
                continue
            out.append({"owner": o, "name": name, "id": e["id"], "label": ed.get("label") or e["id"], "kind": kind,
                        "drawn": any(p.get("drawn") for p in ed.get("pages") or []), "flags": enc_preprint(ed)})
    out.sort(key=lambda x: (not x["flags"], x["name"], x["kind"]))
    return {"editions": out, "flagged": sum(1 for x in out if x["flags"]), "rebuild": dict(ENC_REBUILD)}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
