"""Graphics: Piquet's own news-agency style infographics for editorials and dossiers. A headline and a one-line deck,
a map of the area (shaded countries, ISW's ground where it reaches, towns), numbered callout boxes pinned to places,
a locator globe, a scale bar, a panel of figures (sized bubbles, bars or big numbers), and a source line naming every
source, each figure linked to its own. Each graphic is one JSON file under data/graphics; the server lays it out and
draws it as one SVG, the same in the editor, an editorial page, a PDF and the picture sent to a phone.

The layout is worked out, not drawn by hand: the reader edits words, places and figures, picks a size and a style,
and drags a callout where they want it; everything else (where the headline wraps, how large the map is, where the
figures go, where an undragged callout sits) follows. A draft from a theater fills it from what Piquet holds.

Part of intel.py's program: imported by it, after the map studio."""
import base64, hashlib, html, json, math, os, re, secrets, threading, time
from datetime import datetime
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.notify import dossier, deliver  # noqa: F401
from piquet.briefs import when_text, map_svg, geo_shapes  # noqa: F401
from piquet.prosesym import ms_markup, ms_clean  # noqa: F401
from piquet.ink import ink_clean, ink_scaled  # noqa: F401

_SHARED = set(globals())

GFX_DIR = os.path.join(DATA, "graphics")
GFX_SIZES = {"portrait": ("Portrait", 900, 1200), "landscape": ("Landscape", 1400, 900), "square": ("Square", 1080, 1080)}
# Two looks: the agency's light paper and a dark one for screens. Each: paper, ink, muted ink, sea, land, borders,
# the accent (callouts, the bubbles' outer ring) and the alert (red callouts, the bubbles' inner one).
GFX_THEMES = {
    "agency": {"label": "Agency (light)", "paper": "#FFFFFF", "ink": "#16191D", "muted": "#545B66", "rule": "#1B1F24", "sea": "#AAD3DF", "land": "#F3EEE4",
               "border": "#A99E8D", "names": "#3A3F47", "water": "#1F4E79", "accent": "#F2A33A", "alert": "#D7263D", "panel": "#EEF3F7"},
    "night": {"label": "Night (dark)", "paper": "#10151D", "ink": "#EEF1F5", "muted": "#A3ADBC", "rule": "#EEF1F5", "sea": "#16283A", "land": "#2A313B",
              "border": "#56606E", "names": "#C9D1DC", "water": "#7FB3E0", "accent": "#F2A33A", "alert": "#FF4D5E", "panel": "#18202B"},
}
GFX_CALLOUT_STYLES = ("accent", "alert", "plain")
GFX_STAT_KINDS = {"bubbles": "Bubbles", "bars": "Bars", "numbers": "Big numbers", "change": "Before and now",
                  "pictogram": "Icons side by side", "timeline": "Timeline", "line": "Line with events", "flags": "Flags", "specs": "Spec cards"}
# How many figures each kind takes (the rest take GFX_MAX_ITEMS), and the kinds whose figures need no value.
GFX_KIND_MAX = {"pictogram": 8, "timeline": 14, "line": 60, "flags": 12, "specs": 4}
GFX_NO_VALUE = ("timeline", "specs", "flags", "line")
# Silhouettes for icon rows and spec cards (filled, 24 by 24): (label, path).
GFX_PICTS = {
    "person": ("Personnel", "M12 1.5a3.2 3.2 0 1 1 0 6.4 3.2 3.2 0 0 1 0-6.4zM7.5 9h9l1.3 7.5h-2.4L14.5 23h-5l-.9-6.5H6.2z"),
    "tank": ("Tank", "M2 15.5h20v2.6a2.4 2.4 0 0 1-2.4 2.4H4.4A2.4 2.4 0 0 1 2 18.1zM4.5 11.5h12v4h-12zM8 8.5h6.5v3H8zM14.5 9.3H23v1.5h-8.5z"),
    "artillery": ("Artillery", "M6 14.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7zM7.2 15.6l14.6-9.4 1 1.6-14.4 9.6zM1 21h11v1.5H1z"),
    "jet": ("Combat aircraft", "M12 1l1.6 6.5L22 13v2.2l-8.3-2.2v5.4l3 2.2V23L12 21.8 7.3 23v-2.4l3-2.2V13L2 15.2V13l8.4-5.5z"),
    "helicopter": ("Helicopter", "M1 4.5h22V6H1zM11.2 6h1.6v2.4h-1.6zM6 9h8.5a4.3 4.3 0 0 1 0 8.6H12l-1.2 2.4H7.6l1.2-2.4H7.3zM14.5 12.2H23v1.6h-8.5z"),
    "ship": ("Warship", "M1 15.5h22l-3.2 5H4.6zM5 11.5h13v4H5zM8.5 7.5h5v4h-5zM10.6 2.5h1.4v5h-1.4zM14.5 9.5h4V11h-4z"),
    "carrier": ("Aircraft carrier", "M.5 13.5h23l-2.6 6H3.6zM15.5 8.5h3.5v5h-3.5zM16.6 5.5h1.2v3h-1.2zM3 12h9v1.5H3z"),
    "submarine": ("Submarine", "M1.5 13.5A4.2 3.2 0 0 1 5.7 10.3h12.6a4.2 3.2 0 0 1 0 6.4H5.7a4.2 3.2 0 0 1-4.2-3.2zM10 6.5h4v3.8h-4zM12.4 4h1.2v2.5h-1.2z"),
    "missile": ("Missile", "M10.8 1.5h2.4l1.3 3.5v12.8l2.3 3.7h-9.6l2.3-3.7V5z"),
    "sam": ("Air defence", "M2 17h15v3.5H2zM4 13.5h11V17H4zM7.6 12.6 20 4.5l1.2 1.8-12.4 8.1z"),
    "drone": ("Drone", "M10.8 8.5h2.4v7h-2.4zM2.5 11h19v2h-19zM1 8.5h5v1.4H1zM18 8.5h5v1.4h-5zM1 14.1h5v1.4H1zM18 14.1h5v1.4h-5z"),
    "money": ("Money", "M12 1.5a10.5 10.5 0 1 1 0 21 10.5 10.5 0 0 1 0-21zM11 5v1.6c-1.7.3-2.8 1.4-2.8 2.9 0 1.7 1.2 2.4 3.3 2.9 1.6.3 2.1.7 2.1 1.3s-.6 1.1-1.6 1.1c-1.1 0-1.8-.5-1.8-1.3H8c0 1.6 1.2 2.8 3 3.1V19h2v-1.5c1.8-.3 2.9-1.4 2.9-3 0-1.7-1.2-2.5-3.4-3-1.5-.3-2-.7-2-1.2s.6-1 1.5-1 1.5.4 1.6 1.1h2.2c-.1-1.5-1.1-2.6-2.8-2.9V5z"),
}
GFX_SIDE_COLORS = ("#C8102E", "#1F5FBF")
GFX_CORNERS = ("tl", "tr", "bl", "br")
GFX_MAP_BASE = 520          # the base map is drawn this wide and scaled to the panel, so its names grow with it
GFX_MAX_CALLOUTS, GFX_MAX_ITEMS, GFX_MAX_SHADE = 8, 6, 8
GFX_MAX_MARKS = 40
GFX_PLACES = ("bottom", "top", "right", "left")      # where the figures panel sits
GFX_MARK_KINDS = ("icon", "symbol", "flag", "art")
GFX_ART_ID = re.compile(r"(?:sil|fx|lu|tb|my)-[\w-]{1,60}|[a-z][\w-]{0,40}")
# How callouts meet their places: lines from each box to its pin, numbered pins with matching numbered boxes, or (by
# default) numbers when two places sit closer than GFX_PIN_NEAR, lines otherwise.
GFX_PIN_MODES = ("auto", "lines", "numbers")
# Preset layouts (GX_LAYOUTS in graphics.js sets each one's part positions): the one last picked is kept by name.
GFX_LAYOUTS = ("sidebar", "bignum", "timeline", "sidebyside", "callout", "factsheet")
# Printed at the foot of every infographic, the encyclopedia's pages too.
GFX_DISCLAIMER = "Drawn from open-source material; review before treating as fact."
_MARKS = {}


def piquet_mark(name, x, y, w, h=None):
    """Piquet's own favicon or logo (web/favicon.svg, favicon-ink.svg, logo.svg, logo-ink.svg) placed in a drawing at
    (x, y), w wide: the file's drawing inside a nested svg, so it prints wherever the drawing goes. "" if missing."""
    if name not in _MARKS:
        try:
            with open(os.path.join(ROOT, "web", name), encoding="utf-8") as f:
                t = f.read()
            vb = re.search(r'viewBox="([^"]+)"', t).group(1)
            inner = re.sub(r"<title>.*?</title>|<!--.*?-->", "", t[t.index(">", t.index("<svg")) + 1:t.rindex("</svg>")], flags=re.S)
            _MARKS[name] = (vb, inner)
        except (OSError, ValueError, AttributeError):
            _MARKS[name] = None
    m = _MARKS[name]
    if not m:
        return ""
    vw, vh = (float(v) for v in m[0].split()[2:4])
    h = h or w * vh / vw
    return f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" viewBox="{m[0]}" aria-label="Piquet">{m[1]}</svg>'


def piquet_light(hexc):
    """Whether a colour is light (the ink favicon goes on it) or dark (the white one does)."""
    try:
        r, g, b = (int(str(hexc)[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return True
    return .299 * r + .587 * g + .114 * b > 140
GFX_PIN_NEAR = 70
GFX_MARK_SIZE = 34                                  # a marker's default size, in the graphic's own units
GFX_AFF = {"F": ("#2E6FD8", "#80E0FF"), "H": ("#D0312D", "#FF8080"), "N": ("#1E8449", "#AAFFAA"), "U": ("#C9A400", "#FFFF80")}   # MIL-STD-2525 affiliations: line, fill
GFX_ECH = {"A": "Ø", "B": "•", "C": "••", "D": "•••", "E": "I", "F": "II", "G": "III", "H": "X", "I": "XX", "J": "XXX", "K": "XXXX"}
GFX_ICONS = {  # the map studio's marker glyphs (24 by 24 grid, drawn white on a round badge), by name: (label, path)
    "checkpoint": ("Checkpoint", "M7 3v18M7 4h10l-3 4 3 4H7"),
    "camp": ("Camp", "M12 5 4 19h16zM12 5v14M9.5 19 12 14l2.5 5"),
    "food": ("Food cache", "M7 3v18M5 3v5a2 2 0 0 0 4 0V3M16 21V3c-2 1.5-3 4-3 7h3"),
    "water": ("Water", "M12 3C8 9 6 12 6 15a6 6 0 0 0 12 0c0-3-2-6-6-12z"),
    "view": ("Viewpoint", "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"),
    "shelter": ("Shelter", "M3 12 12 4l9 8M6 10v10h12V10"),
    "rally": ("Rally point", "M12 3l2.6 5.6 6.2.7-4.6 4.2 1.3 6.1L12 16.5l-5.5 3.1 1.3-6.1-4.6-4.2 6.2-.7z"),
    "hazard": ("Hazard", "M12 3 2 21h20zM12 10v5M12 17.5v.5"),
    "medical": ("Medical", "M10 4h4v6h6v4h-6v6h-4v-6H4v-4h6z"),
    "vehicle": ("Vehicle", "M4 16h16M5.5 16 7 10h10l1.5 6M7.5 19.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM16.5 19.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z"),
    "home": ("Home", "M4 11 12 4l8 7v9h-5v-6H9v6H4z"),
    "start": ("Start", "M8 5v14l11-7z"),
    "finish": ("Finish", "M6 3v18M6 4h12v8H6zM6 8h12M10 4v8M14 4v8"),
    "roadclosed": ("Road closed", "M5 5h14v14H5zM5 5l14 14"),
    "accident": ("Accident", "M4 15l3-6h6l2 6M4 15h12M7 18a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM14 18a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM17 4l1 3 3 1-3 1-1 3-1-3-3-1 3-1z"),
    "bridgeout": ("Bridge collapsed", "M3 10h7l1.5 4M13 14l1.5-4H21M5 10v8M19 10v8M3 20l3-2M21 20l-3-2"),
    "roadblock": ("Roadblock", "M3 9h18v5H3zM6 9l-2 5M11 9l-2 5M16 9l-2 5M21 9l-2 5M6 14v5M18 14v5"),
    "flood": ("Flooding", "M3 15c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 19c2-2 4-2 6 0s4 2 6 0 4-2 6 0M12 3c-2 3-3 5-3 6a3 3 0 0 0 6 0c0-1-1-3-3-6z"),
    "fire": ("Fire", "M12 3c1 3 5 5 5 10a5 5 0 0 1-10 0c0-3 2-4 2-6 1 1 2 2 2 3 0-3 0-5 1-7z"),
    "detour": ("Detour", "M5 20V9h10M12 5l4 4-4 4"),
    "works": ("Road works", "M4 20h16M7 20l5-14 5 14M9 14h6"),
    "powerdown": ("Power line down", "M13 3 7 13h5l-1 8 6-10h-5z"),
    "tree": ("Tree down", "M3 18l14-8M14 6a3 3 0 1 1 4 5M5 21h14"),
    "helipad": ("Landing zone", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 7v10M16 7v10M8 12h8"),
    "ammo": ("Supply point", "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"),
    "obs": ("Observation post", "M12 4 21 20H3zM12 11a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"),
    "mine": ("Mines", "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"),
}
FONT = "Inter, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
FONT_HEAD = "'Archivo Narrow', 'Roboto Condensed', 'Arial Narrow', Inter, 'Segoe UI', Arial, sans-serif"


def gfx_path(gid):
    if not re.fullmatch(r"g[0-9a-f]{8,20}", str(gid or "")):
        raise LookupError("No such graphic.")
    return os.path.join(GFX_DIR, gid + ".json")


def _s(v, n):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _f(v, lo, hi, d=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return d
    return d if math.isnan(x) else max(lo, min(hi, x))


def _hex(v):
    v = str(v or "").strip()
    return v if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else ""


def gfx_style(st):
    """The reader's overrides of Piquet's layout, each part's own; None or "" is Piquet's own (the layout as it was drawn
    before any style existed). Sizes are in the graphic's units, shares between 0 and 1, scales 1 = as drawn."""
    st = st if isinstance(st, dict) else {}
    i = lambda k, lo, hi: (lambda v: None if v is None else int(round(v)))(_f(st.get(k), lo, hi, None))
    wt = lambda k: (lambda v: None if v is None else int(round(v / 100) * 100))(_f(st.get(k), 400, 900, None))
    return {"title_size": i("title_size", 24, 90), "title_weight": wt("title_weight"), "deck_size": i("deck_size", 12, 40), "deck_weight": wt("deck_weight"),
            "gap": i("gap", 0, 60), "call_size": i("call_size", 10, 28),
            "panel_size": _f(st.get("panel_size"), .15, .6, None), "panel_place": st.get("panel_place") if st.get("panel_place") in GFX_PLACES else None,
            "panel_bg": _hex(st.get("panel_bg")), "key_size": _f(st.get("key_size"), .6, 2, None), "globe_size": _f(st.get("globe_size"), .5, 2, None),
            "sea": _hex(st.get("sea")), "land": _hex(st.get("land")), "border": _hex(st.get("border")),
            "pins": st.get("pins") if st.get("pins") in GFX_PIN_MODES else None,
            "figs_off": bool(st.get("figs_off")) or None, "layout": st.get("layout") if st.get("layout") in GFX_LAYOUTS else None}


def gfx_mark(x):
    """A marker on the map, apart from the callouts: an icon (the map studio's), a military symbol (its SIDC) or a
    country's flag. None when it cannot be drawn."""
    if not isinstance(x, dict):
        return None
    lat, lon = _f(x.get("lat"), -85, 85), _f(x.get("lon"), -180, 180)
    if lat is None or lon is None:
        return None
    kind = x.get("kind") if x.get("kind") in GFX_MARK_KINDS else "icon"
    val = _s(x.get("value"), 60)
    if kind == "icon":
        val = val if val in GFX_ICONS else "checkpoint"
    elif kind == "symbol":
        val = val.upper()
        if not re.fullmatch(r"[A-Z*-]{10,20}", val):
            return None
    elif kind == "art":
        # A symbol or icon from the Symbols & Icons panel: its drawing, checked here and again when drawn.
        if not GFX_ART_ID.fullmatch(val):
            return None
        try:
            body, (x0, y0, vw, vh) = ms_clean(x.get("svg"))
        except (ValueError, TypeError):
            return None
        art = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:g} {y0:g} {vw:g} {vh:g}">{body}</svg>'
    elif val not in FLAG_CC:
        return None
    out = {"id": _s(x.get("id"), 12) or secrets.token_hex(3), "lat": lat, "lon": lon, "kind": kind, "value": val,
           "size": int(round(_f(x.get("size"), 16, 120, GFX_MARK_SIZE))), "color": _hex(x.get("color")), "label": _s(x.get("label"), 60), "lock": x.get("lock") is True}
    if kind == "art":
        out.update(svg=art, name=_s(x.get("name"), 60))
    return out


GFX_MAX_SOURCES = 30       # imported sources kept on a graphic
GFX_MAX_CALL_CITES = 3     # sources one callout can carry


def gfx_cite_key(c):
    return (c.get("url") or "", c.get("publisher") or "", c.get("title") or "")


def gfx_cite(c):
    """A source as kept with a figure or callout: who, what, where, its address and date."""
    c = c if isinstance(c, dict) else {}
    url = _s(c.get("url"), 600)
    return {"publisher": _s(c.get("publisher"), 80), "title": _s(c.get("title"), 200), "url": url if url.startswith(("http://", "https://")) else "",
            "date": _s(c.get("date") or c.get("published"), 30), "where": _s(c.get("where"), 160), "says": _s(c.get("says"), 300)}


# Free text boxes: x, y and width in thousandths of the graphic, the height grown to fit the words.
# Type never smaller than 14 px, two-thirds of the graphic's body text.
GFX_MAX_BOXES, GFX_BOX_FS = 24, (14, 96)
GFX_BOX_FONTS = {"": FONT, "head": FONT_HEAD, "serif": "Georgia, 'Liberation Serif', 'DejaVu Serif', serif", "mono": "'DejaVu Sans Mono', 'Liberation Mono', monospace"}


def gfx_box(x):
    if not isinstance(x, dict) or not str(x.get("t") or "").strip():
        return None
    w = _f(x.get("w"), 40, 1000, 300)
    return {"x": round(_f(x.get("x"), 0, 1000 - w, 0)), "y": round(_f(x.get("y"), 0, 990, 0)), "w": round(w), "h": round(_f(x.get("h"), 10, 1000, 60)),
            "t": str(x.get("t"))[:1500], "fs": round(_f(x.get("fs"), *GFX_BOX_FS, 20)), "ff": x.get("ff") if x.get("ff") in GFX_BOX_FONTS else "",
            "b": bool(x.get("b")), "it": bool(x.get("it")), "al": x.get("al") if x.get("al") in ("center", "right") else "", "c": _hex(x.get("c")), "f": _hex(x.get("f"))}


# Pictures placed on a graphic: kept by their hash (lib_pic_put), placed in thousandths of the graphic, each with its
# credit printed along its foot.
GFX_MAX_PICS = 12


def gfx_pic(x):
    if not isinstance(x, dict) or not re.fullmatch(r"[0-9a-f]{24}", str(x.get("k") or "")):
        return None
    w = _f(x.get("w"), 20, 1000, 300)
    h = _f(x.get("h"), 20, 1000, 200)
    return {"k": x["k"], "x": round(_f(x.get("x"), 0, 1000 - w, 0)), "y": round(_f(x.get("y"), 0, 1000 - h, 0)), "w": round(w), "h": round(h),
            "credit": _s(x.get("credit"), 120), "fit": "contain" if x.get("fit") == "contain" else "cover"}


def gfx_pics(doc, W, H, T):
    """Each picture as an SVG image carried inside the graphic, so an export or a print needs nothing else."""
    from piquet.profiles import writer_lib_file  # imported when called: profiles loads after graphics
    out = []
    for i, p in enumerate(doc.get("pics") or []):
        try:
            raw, ct = writer_lib_file(p["k"])
        except LookupError:
            continue
        x, y, w, h = p["x"] * W / 1000, p["y"] * H / 1000, p["w"] * W / 1000, p["h"] * H / 1000
        cr = (f'<text x="{x + w - 6:.1f}" y="{y + h - 6:.1f}" text-anchor="end" font-size="11" font-weight="600" fill="#FFFFFF" stroke="#000000" stroke-opacity=".55" '
              f'stroke-width="3" paint-order="stroke">{esc(p["credit"])}</text>') if p["credit"] else ""
        out.append(f'<g data-gk="pic" data-i="{i}"><image href="data:{ct};base64,{base64.b64encode(raw).decode()}" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                   f'preserveAspectRatio="xMidYMid {"meet" if p["fit"] == "contain" else "slice"}"/>{cr}</g>')
    return "".join(out)


def gfx_boxes(doc, W, H, T):
    """Each text box as SVG: its fill, then its lines wrapped to its width, the box as tall as the words need."""
    out = []
    for i, b in enumerate(doc.get("boxes") or []):
        x, y, w, fs, pad = b["x"] * W / 1000, b["y"] * H / 1000, b["w"] * W / 1000, b["fs"], 8 if b["f"] else 2
        em = {"mono": .62, "head": .48}.get(b["ff"], .55) * (1.06 if b["b"] else 1)
        lines = [ln for para in b["t"].split("\n") for ln in (gfx_wrap(para, fs, w - 2 * pad, em) or ["\u00a0"])]
        lh = fs * 1.25
        h = max(b["h"] * H / 1000, len(lines) * lh + 2 * pad)
        tx, anchor = {"center": (x + w / 2, "middle"), "right": (x + w - pad, "end")}.get(b["al"], (x + pad, "start"))
        out.append(f'<g data-gk="box" data-i="{i}">' + (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{b["f"]}"/>' if b["f"] else
                   f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="transparent"/>')
                   + tspans(lines, tx, y + pad + fs * .9, lh, font_size=fs, font_family=esc(GFX_BOX_FONTS[b["ff"]]), font_weight=700 if b["b"] else 400,
                            font_style="italic" if b["it"] else "normal", text_anchor=anchor, fill=b["c"] or T["ink"]) + "</g>")
    return "".join(out)


def gfx_clean(b, old=None):
    """A graphic as stored: every field checked and bounded, unknown ones dropped."""
    old = old or {}
    b = b if isinstance(b, dict) else {}
    g = lambda k, d=None: b.get(k, old.get(k, d))
    m = g("map") if isinstance(g("map"), dict) else {}
    box = m.get("box") if isinstance(m.get("box"), list) and len(m.get("box")) == 4 else [14.0, 44.0, 41.0, 56.0]
    box = [_f(box[0], -180, 180, 14.0), _f(box[1], -80, 84, 44.0), _f(box[2], -180, 180, 41.0), _f(box[3], -80, 84, 56.0)]
    if box[2] - box[0] < .2:
        box[2] = box[0] + .2
    if box[3] - box[1] < .2:
        box[3] = box[1] + .2
    shade = []
    for x in (m.get("shade") if isinstance(m.get("shade"), list) else [])[:GFX_MAX_SHADE]:
        if isinstance(x, dict) and _s(x.get("country"), 60):
            col = _s(x.get("color"), 9)
            shade.append({"country": _s(x["country"], 60), "label": _s(x.get("label"), 60),
                          "color": col if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else "#E8A87C"})
    callouts = []
    for x in (g("callouts") if isinstance(g("callouts"), list) else [])[:GFX_MAX_CALLOUTS]:
        if not isinstance(x, dict):
            continue
        lat, lon = _f(x.get("lat"), -85, 85), _f(x.get("lon"), -180, 180)
        if lat is None or lon is None:
            continue
        # One source (cite, as older graphics kept) or up to three (cites); cite stays the first.
        cites = [gfx_cite(c) for c in (x["cites"] if isinstance(x.get("cites"), list) else [x.get("cite")])[:GFX_MAX_CALL_CITES]]
        cites = [c for c in cites if c["publisher"] or c["url"]]
        callouts.append({"id": _s(x.get("id"), 12) or secrets.token_hex(3), "lat": lat, "lon": lon, "place": _s(x.get("place"), 60),
                         "title": _s(x.get("title"), 60), "text": _s(x.get("text"), 260), "style": x.get("style") if x.get("style") in GFX_CALLOUT_STYLES else "accent",
                         "x": _f(x.get("x"), 0, 1), "y": _f(x.get("y"), 0, 1), "w": _f(x.get("w"), .14, .6, None), "cite": cites[0] if cites else gfx_cite(x.get("cite")), "cites": cites,
                         "color": _hex(x.get("color")), "fs": (lambda v: None if v is None else int(round(v)))(_f(x.get("fs"), 10, 28, None)), "lock": x.get("lock") is True})
    st = g("stats") if isinstance(g("stats"), dict) else {}
    kind = st.get("kind") if st.get("kind") in GFX_STAT_KINDS else "bubbles"
    items = []
    for x in (st.get("items") if isinstance(st.get("items"), list) else [])[:GFX_KIND_MAX.get(kind, GFX_MAX_ITEMS)]:
        if not isinstance(x, dict):
            continue
        v = _f(x.get("value"), 0, 1e12)
        if v is None and kind in GFX_NO_VALUE:
            v = 0.0
        if v is None:
            continue
        inner = x.get("inner") if isinstance(x.get("inner"), dict) else None
        iv = _f(inner.get("value"), 0, 1e12) if inner else None
        items.append({"label": _s(x.get("label"), 40), "value": v, "color": _hex(x.get("color")), "text": _s(x.get("text"), 20), "sub": _s(x.get("sub"), 40),
                      "inner": {"value": iv, "label": _s(inner.get("label"), 30), "text": _s(inner.get("text"), 20)} if iv is not None else None,
                      "date": _s(x.get("date"), 24), "note": _s(x.get("note"), 240), "icon": x.get("icon") if x.get("icon") in GFX_PICTS else "",
                      "flag": _s(x.get("flag"), 60) if _s(x.get("flag"), 60) in FLAG_CC else "",
                      "cites": [gfx_cite(c) for c in (x.get("cites") if isinstance(x.get("cites"), list) else [])[:6]]})
    sides = [{"label": _s(sd.get("label"), 30), "color": _hex(sd.get("color"))} for sd in (st.get("sides") if isinstance(st.get("sides"), list) else [])[:2] if isinstance(sd, dict)]
    sources, have = [], set()
    for x in (g("sources") if isinstance(g("sources"), list) else []):
        c = gfx_cite(x)
        if len(sources) >= GFX_MAX_SOURCES:
            break
        if not (c["publisher"] or c["url"]) or gfx_cite_key(c) in have:
            continue
        have.add(gfx_cite_key(c))
        sources.append(dict(c, id=_s((x or {}).get("id"), 12) or secrets.token_hex(3)))
    size = g("size") if g("size") in GFX_SIZES else "portrait"
    loc = g("locator") if isinstance(g("locator"), dict) else {}
    leg = g("legend") if isinstance(g("legend"), dict) else {}
    accent = _s(g("accent"), 9)
    return {"id": old.get("id") or "g" + secrets.token_hex(5), "title": _s(g("title"), 120) or "Untitled graphic", "deck": _s(g("deck"), 320),
            "size": size, "theme": g("theme") if g("theme") in GFX_THEMES else "agency", "accent": accent if re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else "",
            "map": {"on": bool(m.get("on", True)), "box": box, "towns": bool(m.get("towns", True)), "front": bool(m.get("front", True)), "shade": shade,
                    "scale": bool(m.get("scale", True)), "theater": _s(m.get("theater"), 40),
                    # The linked map studio drawing stays when a page saves the graphic without knowing of it.
                    "drawing": (lambda v: v if re.fullmatch(r"m[0-9a-z]{6,20}", str(v or "")) else "")(m["drawing"] if "drawing" in m else (old.get("map") or {}).get("drawing")),
                    "marks": int(_f(m.get("marks"), 40, 100, 85))},
            "locator": {"on": bool(loc.get("on", False)), "corner": loc.get("corner") if loc.get("corner") in GFX_CORNERS else "tl"},
            "legend": {"corner": leg.get("corner") if leg.get("corner") in GFX_CORNERS else "tr"},
            "callouts": callouts, "marks": [m_ for m_ in (gfx_mark(x) for x in (g("marks") if isinstance(g("marks"), list) else [])[:GFX_MAX_MARKS]) if m_],
            "style": gfx_style(g("style")),
            "stats": {"kind": kind, "title": _s(st.get("title"), 40), "note": _s(st.get("note"), 200), "items": items, "sides": sides},
            "sources": sources, "note": _s(g("note"), 300), "ink": ink_clean(g("ink")), "pics": [q for q in (gfx_pic(x) for x in (g("pics") if isinstance(g("pics"), list) else [])[:GFX_MAX_PICS]) if q], "boxes": [q for q in (gfx_box(x) for x in (g("boxes") if isinstance(g("boxes"), list) else [])[:GFX_MAX_BOXES]) if q], "src": _s(g("src"), 40), "created": old.get("created") or time.time(), "updated": time.time()}


def gfx_save(b, actor="", trust=False):
    """A graphic kept. Refused (EditConflict) when saved on an older copy than the one kept, unless force; each save is
    a revision and each callout and marker carries who added it."""
    old = None
    if b.get("id"):
        old = gfx_get(b["id"])
    v = edit_v(old, b)
    doc = gfx_clean(b, old)
    doc["v"] = v
    for k in ("callouts", "marks"):
        given = {x.get("id"): x.get("prov") for x in (b.get(k) if isinstance(b.get(k), list) else []) if isinstance(x, dict)}
        for x in doc[k]:
            if given.get(x["id"]) is not None:
                x["prov"] = given[x["id"]]
        prov_items(doc[k], [{q: w for q, w in y.items()} for y in (old or {}).get(k) or []] if old else None, actor, "typed" if k == "callouts" else "drawn", trust=trust)
    os.makedirs(GFX_DIR, exist_ok=True)
    tmp = gfx_path(doc["id"]) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    os.replace(tmp, gfx_path(doc["id"]))
    rev_put("graphic", doc["id"], doc, actor)
    return doc


def gfx_get(gid):
    p = gfx_path(gid)
    if not os.path.exists(p):
        raise LookupError("No such graphic.")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def gfx_list():
    out = []
    if os.path.isdir(GFX_DIR):
        for name in os.listdir(GFX_DIR):
            if not re.fullmatch(r"g[0-9a-f]{8,20}\.json", name):
                continue
            try:
                d = gfx_get(name[:-5])
            except (OSError, ValueError, LookupError):
                continue
            out.append({"id": d["id"], "title": d["title"], "size": d["size"], "theme": d["theme"], "updated": d.get("updated") or 0,
                        "n_callouts": len(d.get("callouts") or []), "n_items": len((d.get("stats") or {}).get("items") or [])})
    return {"graphics": sorted(out, key=lambda x: -x["updated"]), "sizes": {k: v[0] for k, v in GFX_SIZES.items()},
            "themes": {k: v["label"] for k, v in GFX_THEMES.items()}, "stats": GFX_STAT_KINDS,
            "kind_max": {k: GFX_KIND_MAX.get(k, GFX_MAX_ITEMS) for k in GFX_STAT_KINDS}, "picts": {k: v[0] for k, v in GFX_PICTS.items()},
            "flags": sorted(FLAG_CC)}


def gfx_delete(gid):
    """A graphic to Recently deleted, from where it comes back as it was for TRASH_DAYS."""
    p = gfx_path(gid)
    if not os.path.exists(p):
        return {"ok": True}
    try:
        title = gfx_get(gid).get("title") or "Untitled graphic"
    except (OSError, ValueError, LookupError):
        title = "Untitled graphic"
    trash_keep("graphic", gid, title, [p])
    return {"ok": True, "title": title, "trash": {"kind": "graphic", "id": gid}}


TRASH_HOOKS["graphic"] = {}
REV_KINDS["graphic"] = {"label": "Graphic", "need": "ab:maps", "get": gfx_get,
                        "put": lambda gid, doc, actor: gfx_save(dict(doc, id=gid, force=True), actor, trust=True)}


def gfx_delete_many(ids=None, every=False):
    """Several graphics deleted at once: the ids given, or every graphic (Delete all). Returns how many went."""
    ids = [g["id"] for g in gfx_list()["graphics"]] if every else [str(x) for x in ids or [] if re.fullmatch(r"g[0-9a-f]{8,20}", str(x))]
    n = 0
    for gid in ids:
        if os.path.exists(gfx_path(gid)):
            gfx_delete(gid)
            n += 1
    return {"deleted": n}


def gfx_duplicate(gid):
    d = gfx_get(gid)
    return gfx_save({**{k: v for k, v in d.items() if k not in ("id", "created", "v")}, "title": (d["title"] + " (copy)")[:120]}, trust=True)


# ================================================================ drawing
# Text is wrapped by an estimate of each face's width (no fonts are measured on the server); the estimates lean wide,
# so a line never runs past its box.

def gfx_wrap(text, size, width, em=.56, lines=99):
    words, out, cur = str(text or "").split(), [], ""
    per = max(4, int(width / (size * em)))
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) <= per:
            cur = (cur + " " + w).strip()
        else:
            if cur:
                out.append(cur)
            cur = w
            while len(cur) > per:
                out.append(cur[:per - 1] + "‑")
                cur = cur[per - 1:]
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1].rstrip(".,;: ") + "…"
    return out


def esc(s):
    return html.escape(str(s or ""), quote=True)


def tspans(lines, x, y, lh, **attrs):
    a = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<text x="{x:.1f}" y="{y:.1f}" {a}>' + "".join(f'<tspan x="{x:.1f}" dy="{0 if i == 0 else lh:.1f}">{esc(t)}</tspan>' for i, t in enumerate(lines)) + "</text>"


def nice_num(v):
    if v is None:
        return ""
    if v >= 1e9:
        return f"{v / 1e9:.1f}".rstrip("0").rstrip(".") + " bn"
    if v >= 1e6:
        return f"{v / 1e6:.1f}".rstrip("0").rstrip(".") + " m"
    return f"{v:,.0f}"


def gfx_sources(doc):
    """Every source of the graphic, each once, numbered: [(n, cite)]. Those tied to a figure or callout come first, in
    the order they are first used; then the imported ones tied to nothing. Also, for each figure and callout, the
    numbers of its sources."""
    seen, out = {}, []

    def num(c):
        if not (c.get("publisher") or c.get("url")):
            return None
        k = gfx_cite_key(c)
        if k not in seen:
            seen[k] = len(out) + 1
            out.append((seen[k], c))
        return seen[k]
    item_ns = [[n_ for n_ in (num(c) for c in it.get("cites") or []) if n_] for it in doc["stats"]["items"]]
    call_ns = [[n_ for n_ in (num(c) for c in (c_.get("cites") or [c_["cite"]])) if n_] for c_ in doc["callouts"]]
    for c in doc.get("sources") or []:
        num(c)
    return out, item_ns, call_ns


def gfx_source_runs(lines, text, owners):
    """The wrapped source line as SVG text with each source's own words linked: owners[i] is the address for the
    i-th character of text (or None). Wrapping adds hyphens and an ellipsis, which belong to no character."""
    p, out = 0, []
    for ln in lines:
        runs = []
        for k, ch in enumerate(ln):
            if ch == "\u2011" or (ch == "\u2026" and k == len(ln) - 1):
                u = runs[-1][0] if runs else None
            elif ch == " ":
                u = runs[-1][0] if runs else None
            else:
                while p < len(text) and text[p].isspace():
                    p += 1
                u = owners[p] if p < len(owners) else None
                p += 1
            if runs and runs[-1][0] == u:
                runs[-1][1] += ch
            else:
                runs.append([u, ch])
        out.append(runs)
    return out


def gfx_source_text(lines, runs_by_line, x, y, lh, **attrs):
    a = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    body = ""
    for i, runs in enumerate(runs_by_line):
        inner = "".join(f'<a href="{esc(u)}" target="_blank">{esc(t)}</a>' if u else esc(t) for u, t in runs)
        body += f'<tspan x="{x:.1f}" dy="{0 if i == 0 else lh:.1f}">{inner}</tspan>'
    return f'<text x="{x:.1f}" y="{y:.1f}" {a}>{body}</text>'


def gfx_box_for(doc, mw, mh):
    return box_aspect(tuple(doc["map"]["box"]), mw / mh)


def gfx_map(doc, T, x, y, mw, mh, used):
    """The map panel: the base map (shaded countries, ISW's ground, towns) scaled into the panel, and proj, the
    panel's own lat/lon to x/y."""
    box = gfx_box_for(doc, mw, mh)
    shade = {s["country"]: s["color"] for s in doc["map"]["shade"]}
    overlay = None
    if doc["map"]["front"]:
        got = isw_overlay(box, used)
        if got:
            overlay = got[0]
            used.append("isw:" + (got[1] or ""))
    # The panel covers itself with the map (slice), so a map wider or taller than the panel loses its edges: the names
    # are placed inside the part that shows.
    lon0, lat0, lon1, lat1 = box
    vbh_ = (lat1 - lat0) * GFX_MAP_BASE / ((lon1 - lon0) * math.cos(math.radians((lat0 + lat1) / 2)))
    ks = max(mw / GFX_MAP_BASE, mh / vbh_)
    vw, vh = mw / ks, mh / ks
    view = ((GFX_MAP_BASE - vw) / 2, (vbh_ - vh) / 2, (GFX_MAP_BASE + vw) / 2, (vbh_ + vh) / 2)
    # names_px: the least size a country or sea name prints at on the page (an encounter map drawn small keeps its names)
    npx = doc["map"].get("names_px") or 0
    base = map_svg(box, [], w=GFX_MAP_BASE, fills=(lambda n_: shade.get(n_)) if shade else None, overlay=overlay, view=view,
                   min_name=npx / ks if npx else 0, waters=doc["map"].get("waters") or ())
    bproj = map_proj(box, GFX_MAP_BASE)
    if not base:
        # No outlines held yet (a fresh install offline): the sea alone, with everything else still placed on it.
        k = mw / GFX_MAP_BASE
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{mw:.1f}" height="{mh:.1f}" fill="{T["sea"]}"/>',
                lambda lat, lon: (x + bproj(lat, lon)[0] * k, y + bproj(lat, lon)[1] * k), box)
    if doc["map"]["towns"]:
        base = city_marks(base, box, bproj, GFX_MAP_BASE, n=7, more=0)
    k = mw / GFX_MAP_BASE
    proj = lambda lat, lon: (x + bproj(lat, lon)[0] * k, y + bproj(lat, lon)[1] * k)
    m = re.match(r'<svg class=map viewBox="0 0 ([\d.]+) ([\d.]+)"', base)
    vb_h = float(m.group(2)) if m else mh / k
    inner = re.sub(r'^<svg class=map viewBox="[^"]*"[^>]*>', f'<svg x="{x:.1f}" y="{y:.1f}" width="{mw:.1f}" height="{mh:.1f}" viewBox="0 0 {GFX_MAP_BASE} {vb_h:.1f}" '
                   f'preserveAspectRatio="xMidYMid slice" class="gmap" overflow="hidden">', base, count=1)
    # Shaded countries at the graphic's Marks (map_svg draws them faint for the app); names and borders stay whole.
    inner = inner.replace("fill-opacity:.45", f"fill-opacity:{.9 * doc['map']['marks'] / 100:.2f}")
    return inner, proj, box


def ortho(lat, lon, lat0, lon0):
    """Orthographic projection: (x, y) on a unit disc, or None on the far side."""
    la, lo, la0, lo0 = map(math.radians, (lat, lon, lat0, lon0))
    cosc = math.sin(la0) * math.sin(la) + math.cos(la0) * math.cos(la) * math.cos(lo - lo0)
    if cosc < 0:
        return None
    return (math.cos(la) * math.sin(lo - lo0), -(math.cos(la0) * math.sin(la) - math.sin(la0) * math.cos(la) * math.cos(lo - lo0)))


def gfx_locator(box, cx, cy, r, T):
    """A small globe centred on the map's area, the area outlined on it."""
    lat0, lon0 = (box[1] + box[3]) / 2, (box[0] + box[2]) / 2
    paths = []
    try:
        L = geo_shapes("countries")
    except Exception:
        L = {"features": [], "scale": 1}
    sc = L["scale"]
    for _, _, rings in L["features"]:
        for ring in rings:
            step = max(2, (len(ring) // 2) // 60 * 2)
            pts, seg = [], []
            for i in range(0, len(ring), step):
                p = ortho(ring[i + 1] / sc, ring[i] / sc, lat0, lon0)
                if p is None:
                    if len(seg) >= 3:
                        pts.append(seg)
                    seg = []
                    continue
                seg.append(f"{cx + p[0] * r:.1f},{cy + p[1] * r:.1f}")
            if len(seg) >= 3:
                pts.append(seg)
            paths += ["M" + " ".join(s_) + "Z" for s_ in pts]
    edge = []
    for lon in [box[0] + (box[2] - box[0]) * i / 12 for i in range(13)]:
        edge.append((box[3], lon))
    for lat in [box[3] - (box[3] - box[1]) * i / 8 for i in range(9)]:
        edge.append((lat, box[2]))
    for lon in [box[2] - (box[2] - box[0]) * i / 12 for i in range(13)]:
        edge.append((box[1], lon))
    for lat in [box[1] + (box[3] - box[1]) * i / 8 for i in range(9)]:
        edge.append((lat, box[0]))
    ring = [ortho(a, b, lat0, lon0) for a, b in edge]
    ring = [f"{cx + p[0] * r:.1f},{cy + p[1] * r:.1f}" for p in ring if p]
    return (f'<g class="gloc"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r + 3:.1f}" fill="{T["paper"]}" opacity=".9"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{T["sea"]}" stroke="{T["border"]}" stroke-width="1"/>'
            f'<clipPath id="gclip"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"/></clipPath>'
            f'<path d="{"".join(paths)}" fill="{T["land"]}" stroke="{T["border"]}" stroke-width=".4" clip-path="url(#gclip)"/>'
            f'<path d="M{" ".join(ring)}Z" fill="{T["alert"]}" fill-opacity=".18" stroke="{T["alert"]}" stroke-width="2"/></g>')


def gfx_scale(box, mw, x, y, T):
    """A scale bar: a round number of kilometres about a fifth of the map's width, and the same in miles."""
    kx = math.cos(math.radians((box[1] + box[3]) / 2))
    px_km = mw / ((box[2] - box[0]) * kx * 111.32)
    want = mw * .2 / px_km
    km_ = next((v for v in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000) if v >= want * .6), 2000)
    L = km_ * px_km
    mi = km_ * .621371
    return (f'<g class="gscale"><rect x="{x - L - 12:.1f}" y="{y - 30:.1f}" width="{L + 20:.1f}" height="38" fill="{T["paper"]}" opacity=".82" rx="3"/>'
            f'<line x1="{x - L:.1f}" y1="{y - 8:.1f}" x2="{x:.1f}" y2="{y - 8:.1f}" stroke="{T["ink"]}" stroke-width="2.4"/>'
            f'<line x1="{x - L:.1f}" y1="{y - 13:.1f}" x2="{x - L:.1f}" y2="{y - 3:.1f}" stroke="{T["ink"]}" stroke-width="2"/>'
            f'<line x1="{x:.1f}" y1="{y - 13:.1f}" x2="{x:.1f}" y2="{y - 3:.1f}" stroke="{T["ink"]}" stroke-width="2"/>'
            f'<text x="{x - L / 2:.1f}" y="{y - 15:.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="{T["ink"]}">{km_:,} km</text>'
            f'<text x="{x - L / 2:.1f}" y="{y + 6:.1f}" text-anchor="middle" font-size="12" fill="{T["muted"]}">{mi:,.0f} miles</text></g>')


def gfx_ink(col):
    """Dark or white lettering, whichever reads on this colour."""
    r, g_, b = (int(col[i:i + 2], 16) for i in (1, 3, 5))
    return "#1B1F24" if (.299 * r + .587 * g_ + .114 * b) > 140 else "#FFFFFF"


def gfx_seg_hits(ax, ay, bx, by, r):
    """Does the segment (ax, ay)-(bx, by) pass through rectangle r = (x0, y0, x1, y1)?"""
    x0, y0, x1, y1 = r
    for k in range(1, 40):
        t = k / 40
        x, y = ax + (bx - ax) * t, ay + (by - ay) * t
        if x0 < x < x1 and y0 < y < y1:
            return True
    return False


def gfx_callout_place(c, ax, ay, rect, taken, bw, bh, placed=None, lines=True):
    """Where an undragged callout's box goes: around its pin, inside the map, clear of the other boxes and pins. A box
    on another box, or (with lines) a line through a box, either this box's line or one placed before it, costs far
    more than any distance, so it happens only when nothing else fits."""
    x0, y0, x1, y1 = rect
    placed = placed if placed is not None else []
    best, best_cost = None, None
    for dist in (70, 110, 160, 220, 280):
        for ang in range(0, 360, 20):
            a = math.radians(ang)
            cx, cy = ax + math.cos(a) * dist, ay + math.sin(a) * dist
            bx, by = max(x0 + 8, min(x1 - bw - 8, cx - bw / 2)), max(y0 + 8, min(y1 - bh - 8, cy - bh / 2))
            r = (bx, by, bx + bw, by + bh)
            cost = sum(5e5 + 1e3 * max(0, min(r[2], q[2]) - max(r[0], q[0])) * max(0, min(r[3], q[3]) - max(r[1], q[1]))
                       for q in list(taken) if min(r[2], q[2]) - max(r[0], q[0]) > -6 and min(r[3], q[3]) - max(r[1], q[1]) > -6)
            if r[0] - 6 < ax < r[2] + 6 and r[1] - 6 < ay < r[3] + 6:
                cost += bw * bh
            if lines:
                ex, ey = max(r[0], min(r[2], ax)), max(r[1], min(r[3], ay))
                cost += sum(5e5 for q in taken if gfx_seg_hits(ax, ay, ex, ey, q))
                cost += sum(5e5 for px, py, q in placed if gfx_seg_hits(px, py, max(q[0], min(q[2], px)), max(q[1], min(q[3], py)), r))
            cost += dist * .5
            if best_cost is None or cost < best_cost:
                best, best_cost = (bx, by), cost
    placed.append((ax, ay, (best[0], best[1], best[0] + bw, best[1] + bh)))
    return best


def gfx_callouts(doc, T, proj, rect, ns, reserved=()):
    """The callouts: each a pin at its place and a box (title, text, its source numbers) joined to it by a line.
    A dragged box keeps its place (x, y as shares of the map); an undragged one is placed clear of the others."""
    x0, y0, x1, y1 = rect
    mw = x1 - x0
    out, pins, taken, placed = [], [], list(reserved), []
    anchors = []
    for c in doc["callouts"]:
        ax, ay = proj(c["lat"], c["lon"])
        if x0 - 4 <= ax <= x1 + 4 and y0 - 4 <= ay <= y1 + 4:
            taken.append((ax - 8, ay - 8, ax + 8, ay + 8))
            anchors.append((ax, ay))
    mode = doc["style"].get("pins") or "auto"
    numbered = mode == "numbers" or (mode == "auto" and any(math.hypot(a[0] - b[0], a[1] - b[1]) < GFX_PIN_NEAR
                                                             for k, a in enumerate(anchors) for b in anchors[k + 1:]))
    for i, c in enumerate(doc["callouts"]):
        ax, ay = proj(c["lat"], c["lon"])
        inside = x0 - 4 <= ax <= x1 + 4 and y0 - 4 <= ay <= y1 + 4
        bw = (c.get("w") or (.3 if mw < 700 else .24)) * mw
        fs = c.get("fs") or doc["style"]["call_size"] or (15 if mw >= 700 else 14)
        body = (f"{c['title']}: " if c["title"] else "") + c["text"]
        lines = gfx_wrap(body, fs, bw - (42 if numbered and inside else 20), .54, 7)   # a numbered box keeps room for its number
        sup = "".join(f"[{n_}]" for n_ in ns[i]) if i < len(ns) else ""
        bh = 16 + len(lines) * fs * 1.28 + 4
        if c.get("x") is not None and c.get("y") is not None:
            bx, by = x0 + c["x"] * mw, y0 + c["y"] * (y1 - y0)
        else:
            bx, by = gfx_callout_place(c, ax, ay, rect, taken, bw, bh, placed, not numbered) if inside else (x0 + 10, y0 + 10)
        bx, by = max(x0 + 2, min(x1 - bw - 2, bx)), max(y0 + 2, min(y1 - bh - 2, by))
        taken.append((bx, by, bx + bw, by + bh))
        fill, ink = {"accent": (T["accent"], "#1B1F24"), "alert": (T["alert"], "#FFFFFF"), "plain": (T["paper"], T["ink"])}[c["style"]]
        if c.get("color"):
            fill, ink = c["color"], gfx_ink(c["color"])
        # The line from the box's nearest edge to the pin.
        lx = min(max(ax, bx), bx + bw)
        ly = min(max(ay, by), by + bh)
        if bx < ax < bx + bw and by < ay < by + bh:
            lx, ly = ax, ay
        line = f'<line x1="{lx:.1f}" y1="{ly:.1f}" x2="{ax:.1f}" y2="{ay:.1f}" stroke="{T["ink"]}" stroke-width="1.6"/>' if inside and not numbered else ""
        tx = bx + 10 + (22 if numbered and inside else 0)
        txt = []
        for j, ln in enumerate(lines):
            yy = by + 10 + fs + j * fs * 1.28
            if j == 0 and c["title"] and ln.startswith(c["title"] + ":"):
                rest = ln[len(c["title"]) + 1:]
                txt.append(f'<text x="{tx:.1f}" y="{yy:.1f}" font-size="{fs}" fill="{ink}"><tspan font-weight="800">{esc(c["title"])}:</tspan>{esc(rest)}</text>')
            else:
                txt.append(f'<text x="{tx:.1f}" y="{yy:.1f}" font-size="{fs}" fill="{ink}">{esc(ln)}</text>')
        if sup:
            txt.append(f'<text x="{bx + bw - 6:.1f}" y="{by + bh - 6:.1f}" font-size="10" text-anchor="end" fill="{ink}" opacity=".75">{sup}</text>')
        border = f' stroke="{T["border"]}" stroke-width="1"' if c["style"] == "plain" and not c.get("color") else ""
        url = (c.get("cite") or {}).get("url")
        badge = (f'<circle cx="{bx + 16:.1f}" cy="{by + 10 + fs * .65:.1f}" r="10" fill="{T["ink"]}" stroke="#FFFFFF" stroke-width="1.5"/>'
                 f'<text x="{bx + 16:.1f}" y="{by + 10 + fs * .65 + 4:.1f}" font-size="12" font-weight="800" text-anchor="middle" fill="#FFFFFF">{i + 1}</text>') if numbered and inside else ""
        boxsvg = (f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{fill}"{border} filter="url(#gsh)"/>' + badge + "".join(txt))
        out.append(f'<g class="gco" data-gk="callout" data-i="{i}">{line}' + (f'<a href="{esc(url)}" target="_blank">{boxsvg}</a>' if url else boxsvg) + "</g>")
        if inside and numbered:
            pins.append(f'<g class="gpin" data-gk="pin" data-i="{i}"><circle cx="{ax:.1f}" cy="{ay:.1f}" r="10" fill="{T["ink"]}" stroke="#FFFFFF" stroke-width="2"/>'
                        f'<text x="{ax:.1f}" y="{ay + 4:.1f}" font-size="12" font-weight="800" text-anchor="middle" fill="#FFFFFF">{i + 1}</text></g>')
        elif inside:
            pins.append(f'<g class="gpin" data-gk="pin" data-i="{i}"><circle cx="{ax:.1f}" cy="{ay:.1f}" r="8" fill="{T["paper"]}" stroke="{T["ink"]}" stroke-width="2"/>'
                        f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="3.2" fill="{T["ink"]}"/></g>')
    return "".join(out) + "".join(pins)


GFX_HALO = "#17202C"


def gfx_symbol_shape(sidc, s, col):
    """A military symbol as its plain affiliation frame, drawn about (0, 0) s tall (MIL-STD-2525 shapes and colours:
    friendly a blue rectangle, hostile a red diamond, neutral a green square, unknown a yellow quatrefoil), the battle
    dimension's letter inside and a ground unit's echelon above. The server has no milsymbol, so the full picture
    stays in the map studio; this one prints sharp and carries nothing but numbers and fixed shapes."""
    aff = {"A": "F", "H": "H", "S": "H", "J": "H", "K": "H", "N": "N", "F": "F"}.get(sidc[1], "U")
    line, fill = GFX_AFF[aff]
    fill = col or fill
    h = s / 2
    if aff == "F":
        d, top = f"M{-h * 1.5:.1f},{-h:.1f}H{h * 1.5:.1f}V{h:.1f}H{-h * 1.5:.1f}Z", h
    elif aff == "H":
        d, top = f"M0,{-h * 1.25:.1f}L{h * 1.25:.1f},0L0,{h * 1.25:.1f}L{-h * 1.25:.1f},0Z", h * 1.25
    elif aff == "N":
        d, top = f"M{-h:.1f},{-h:.1f}H{h:.1f}V{h:.1f}H{-h:.1f}Z", h
    else:
        q = h * .7
        d, top = (f"M{-q:.1f},{-q:.1f}A{q:.1f},{q:.1f} 0 0 1 {q:.1f},{-q:.1f}A{q:.1f},{q:.1f} 0 0 1 {q:.1f},{q:.1f}"
                  f"A{q:.1f},{q:.1f} 0 0 1 {-q:.1f},{q:.1f}A{q:.1f},{q:.1f} 0 0 1 {-q:.1f},{-q:.1f}Z"), h * 1.4
    out = [f'<path d="{d}" fill="none" stroke="{GFX_HALO}" stroke-width="9" stroke-linejoin="round"/>',
           f'<path d="{d}" fill="{fill}" stroke="{line}" stroke-width="4" stroke-linejoin="round"/>']
    dim = sidc[2] if len(sidc) > 2 else "-"
    if dim in ("A", "S", "U"):
        out.append(f'<text x="0" y="{s * .15:.1f}" text-anchor="middle" font-size="{s * .45:.0f}" font-weight="800" fill="{GFX_HALO}">{dim}</text>')
    ech = GFX_ECH.get(sidc[11]) if len(sidc) > 11 and dim == "G" else None
    if ech:
        out.append(f'<text x="0" y="{-top - 5:.1f}" text-anchor="middle" font-size="{max(11, s * .36):.0f}" font-weight="800" fill="#fff" stroke="{GFX_HALO}" stroke-width="3" paint-order="stroke">{ech}</text>')
        top += max(11, s * .36) + 4
    return "".join(out), top


# ================================================================ the map studio's drawing on a graphic
# A graphic's map can be drawn on in the map studio: Edit in map editor opens a map made for the graphic (its area),
# every tool of the studio works on it, and Return to infographic brings it back. The server draws that map's items
# here in the graphic's own style, so it prints sharp; the map stays linked, so editing again opens the same drawing.

def gfx_mapedit(gid):
    """The map studio map linked to this graphic, made now (its area as the crop) when it has none: {map, graphic}."""
    from piquet.mapstudio import map_get, map_save  # imported when called: defined later
    d = gfx_get(gid)
    mid = (d.get("map") or {}).get("drawing") or ""
    if mid:
        try:
            map_get(mid)
            return {"map": mid, "graphic": gid}
        except LookupError:
            mid = ""
    w, s, e, n = d["map"]["box"]
    w, e = max(-180.0, min(w, e)), min(180.0, max(w, e))
    s, n = max(-85.0, min(s, n)), min(85.0, max(s, n))
    paper = "letter-l" if d["size"] == "landscape" else "letter-p" if d["size"] == "portrait" else "screen"
    m = map_save({"title": f"{d['title']} (graphic's map)"[:120], "crop": [w, s, e, n], "paper": paper, "base": "street", "items": [], "legend": False})
    gfx_save({**d, "map": {**d["map"], "drawing": m["id"]}})
    return {"map": m["id"], "graphic": gid}


def gfx_ring_km(c, km, n=48):
    """A circle of km round c ([lon, lat]) as a ring of [lon, lat], as the map studio draws it."""
    R, r_ = 6371.0, math.pi / 180
    d, p1, l1, out = km / R, c[1] * r_, c[0] * r_, []
    for i in range(n + 1):
        b = 2 * math.pi * i / n
        p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
        l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
        out.append([l2 / r_, p2 / r_])
    return out


def gfx_drawing(doc, T, proj, rect):
    """The linked map's items drawn in the graphic: areas, no-go zones, circles, lines and arrows, fronts, markers
    (icons, military symbols, flags, numbered pins) and text, clipped to the map panel. Pictures stay in the studio."""
    from piquet.mapstudio import map_get  # imported when called: defined later
    try:
        items = map_get(doc["map"]["drawing"]).get("items") or []
    except (LookupError, OSError, ValueError):
        return ""
    x0, y0, x1, y1 = rect
    col = lambda it, d="#D0312D": it.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(it.get("color") or "")) else d
    pts = lambda cs: [proj(c[1], c[0]) for c in cs if isinstance(c, (list, tuple)) and len(c) >= 2 and all(isinstance(v, (int, float)) for v in c[:2])]
    path = lambda P, z=False: ("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in P) + ("Z" if z else "")) if len(P) >= 2 else ""
    under, lines, top = [], [], []
    for it in items[:2000]:
        t, c = it.get("t"), it.get("c")
        if t in ("area", "nogo") and isinstance(c, list):
            d = path(pts(c), True)
            if d:
                k = col(it, "#C0161F" if t == "nogo" else "#D0312D")
                under.append(f'<path d="{d}" fill="{k}" fill-opacity="{.16 if t == "nogo" else .22}" stroke="{k}" stroke-width="{3 if t == "nogo" else 2.5}"'
                             + (' stroke-dasharray="8 5"' if t == "nogo" else "") + "/>"
                             + (f'<path d="{d}" fill="url(#ghatch)" stroke="none"/>' if t == "nogo" else ""))
        elif t == "circle" and isinstance(c, list) and len(c) >= 2 and isinstance(it.get("r"), (int, float)):
            d = path(pts(gfx_ring_km(c, float(it["r"]))), True)
            k = col(it)
            under.append(f'<path d="{d}" fill="{k}" fill-opacity=".22" stroke="{k}" stroke-width="2.5"/>')
        elif t in ("line", "arrow", "front") and isinstance(c, list):
            P = pts(c)
            d = path(P)
            if not d:
                continue
            k, w = col(it), max(1.5, min(14, float(it.get("w") or (4.5 if t == "front" else 3))))
            if t == "arrow" and it.get("style") == "axis":
                lines.append(f'<path d="{d}" fill="none" stroke="{k}" stroke-width="22" stroke-opacity=".28" stroke-linejoin="round" stroke-linecap="round"/>')
            lines.append(f'<path d="{d}" fill="none" stroke="#fff" stroke-width="{w + 3:.1f}" stroke-opacity=".85" stroke-linejoin="round" stroke-linecap="round"/>'
                         f'<path d="{d}" fill="none" stroke="{k}" stroke-width="{w:.1f}" stroke-linejoin="round" stroke-linecap="round"'
                         + (' stroke-dasharray="9 7"' if it.get("dash") else "") + "/>")
            if t == "arrow" or (t == "line" and it.get("arrows")):
                (ax, ay), (bx, by) = P[-2], P[-1]
                ang, L = math.atan2(by - ay, bx - ax), 6 + w * 2.6
                hx = [(bx + L * .35 * math.cos(ang), by + L * .35 * math.sin(ang)), (bx - L * math.cos(ang - .45), by - L * math.sin(ang - .45)),
                      (bx - L * math.cos(ang + .45), by - L * math.sin(ang + .45))]
                lines.append(f'<path d="{path(hx, True)}" fill="{k}" stroke="#fff" stroke-width="1.5"/>')
            if t == "front":
                # Teeth on the front's side every 26 units, as a front line is drawn.
                acc, step = 0.0, 26.0
                for (ax, ay), (bx, by) in zip(P, P[1:]):
                    seg = math.hypot(bx - ax, by - ay)
                    ang = math.atan2(by - ay, bx - ax)
                    while acc < seg:
                        px_, py_ = ax + (bx - ax) * acc / seg, ay + (by - ay) * acc / seg
                        nx, ny = -math.sin(ang), math.cos(ang)
                        tri = [(px_ - 5 * math.cos(ang), py_ - 5 * math.sin(ang)), (px_ + 5 * math.cos(ang), py_ + 5 * math.sin(ang)), (px_ + nx * 8, py_ + ny * 8)]
                        lines.append(f'<path d="{path(tri, True)}" fill="{k}"/>')
                        acc += step
                    acc -= seg
                if it.get("name"):
                    mx_, my_ = P[len(P) // 2]
                    top.append(f'<text x="{mx_:.1f}" y="{my_ - 12:.1f}" text-anchor="middle" font-size="14" font-weight="800" fill="{k}" stroke="#fff" stroke-width="4" paint-order="stroke">{esc(it["name"])}</text>')
        elif t == "marker" and isinstance(c, list) and len(c) >= 2:
            cx, cy = proj(c[1], c[0])
            if not (x0 - 4 <= cx <= x1 + 4 and y0 - 4 <= cy <= y1 + 4):
                continue
            s_ = 30
            if it.get("sym") and re.fullmatch(r"[A-Z*-]{10,20}", str(it["sym"])):
                shape, up = gfx_symbol_shape(it["sym"], s_, "")
            elif it.get("flag") and it["flag"] in FLAG_CC:
                shape, up = gfx_mark_shape({"kind": "flag", "value": it["flag"], "size": s_ * .8, "color": ""})
            elif it.get("icon") == "pin":
                shape = (f'<path d="M0,0 C-11,-14 -11,-30 0,-30 C11,-30 11,-14 0,0Z" fill="{col(it)}" stroke="#fff" stroke-width="2.5"/>'
                         f'<text y="-16" text-anchor="middle" font-size="13" font-weight="800" fill="#fff">{esc(str(it.get("num") or ""))}</text>')
                up = 32
            else:
                shape, up = gfx_mark_shape({"kind": "icon", "value": it.get("icon") if it.get("icon") in GFX_ICONS else "checkpoint", "size": s_, "color": col(it)})
            lab = it.get("name") or it.get("label") or ""
            top.append(f'<g transform="translate({cx:.1f} {cy:.1f})">{shape}' + (f'<text y="{up + 16:.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="#fff" '
                       f'stroke="{GFX_HALO}" stroke-width="4" stroke-linejoin="round" paint-order="stroke">{esc(lab)}</text>' if lab else "") + "</g>")
        elif t == "text" and isinstance(c, list) and len(c) >= 2 and it.get("text"):
            cx, cy = proj(c[1], c[0])
            fs = max(9, min(48, float(it.get("size") or 16)))
            # Wrapped to the box width it was given on the map (in ems), on its fill and border when it has them.
            bw, fill, bd = _f(it.get("bw"), 4, 40, 14), _hex(it.get("fill")), bool(it.get("bd"))
            tl = [ln for para in str(it["text"])[:600].split("\n") for ln in (gfx_wrap(para, fs, bw * fs, .55) or ["\u00a0"])]
            lh, boxed = fs * 1.2, bool(fill or bd)
            y0 = cy - (len(tl) - 1) * lh / 2 + fs * .35
            if boxed:
                wd = max(len(ln) for ln in tl) * fs * .58 + 16
                top.append(f'<rect x="{cx - wd / 2:.1f}" y="{y0 - fs * .95 - 5:.1f}" width="{wd:.1f}" height="{len(tl) * lh + 10:.1f}" fill="{fill or "none"}"'
                           + (f' stroke="{col(it, T["ink"])}" stroke-width="2"' if bd else "") + "/>")
            halo = {} if boxed or it.get("halo") is False else {"stroke": "#fff", "stroke_width": f"{fs / 4:.1f}", "stroke_linejoin": "round", "paint_order": "stroke"}
            if len(tl) == 1:
                ha = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in halo.items())
                top.append(f'<text x="{cx:.1f}" y="{y0:.1f}" text-anchor="middle" font-size="{fs:.0f}" font-weight="800" fill="{col(it, T["ink"])}"{ha}>{esc(tl[0])}</text>')
                continue
            top.append(tspans(tl, cx, y0, lh, text_anchor="middle", font_size=f"{fs:.0f}", font_weight="800", fill=col(it, T["ink"]),
                              **({} if boxed or it.get("halo") is False else {"stroke": "#fff", "stroke_width": f"{fs / 4:.1f}", "stroke_linejoin": "round", "paint_order": "stroke"})))
    if not (under or lines or top):
        return ""
    cid = "gdc" + doc["id"][-6:]
    return (f'<defs><clipPath id="{cid}"><rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}"/></clipPath>'
            f'<pattern id="ghatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="#C0161F" stroke-width="2" stroke-opacity=".5"/></pattern></defs>'
            f'<g class="gdraw" clip-path="url(#{cid})" pointer-events="none">' + "".join(under + lines + top) + "</g>")


def gfx_mark_shape(m):
    """One marker's shape about (0, 0) and how far above it its label starts: an icon on a round badge, a flag, or a
    military symbol's frame."""
    s = m["size"]
    if m["kind"] == "icon":
        shape = (f'<circle r="{s / 2 + 3:.1f}" fill="{GFX_HALO}"/><circle r="{s / 2:.1f}" fill="{m["color"] or "#D0312D"}" stroke="#fff" stroke-width="2.5"/>'
                 f'<g transform="translate({-s * .35:.1f} {-s * .35:.1f}) scale({s * .7 / 24:.3f})"><path d="{GFX_ICONS[m["value"]][1]}" fill="none" stroke="#fff" '
                 f'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></g>')
        return shape, s / 2 + 3
    if m["kind"] == "flag":
        fw, fh = s * 1.33, s
        uri = flag_uri(m["value"])
        face = (f'<image href="{uri}" x="{-fw / 2:.1f}" y="{-fh / 2:.1f}" width="{fw:.1f}" height="{fh:.1f}" preserveAspectRatio="none"/>' if uri else
                f'<rect x="{-fw / 2:.1f}" y="{-fh / 2:.1f}" width="{fw:.1f}" height="{fh:.1f}" fill="#8A94A3"/><text y="{s * .12:.1f}" text-anchor="middle" font-size="{s * .34:.0f}" font-weight="800" fill="#fff">{esc(FLAG_CC.get(m["value"], "").upper())}</text>')
        return (f'<rect x="{-fw / 2 - 3:.1f}" y="{-fh / 2 - 3:.1f}" width="{fw + 6:.1f}" height="{fh + 6:.1f}" fill="{GFX_HALO}"/>'
                f'<rect x="{-fw / 2 - 1.5:.1f}" y="{-fh / 2 - 1.5:.1f}" width="{fw + 3:.1f}" height="{fh + 3:.1f}" fill="#fff"/>' + face), fh / 2 + 3
    if m["kind"] == "art":
        try:
            art, _w = ms_markup(m.get("svg"))
        except (ValueError, TypeError):
            art = ""
        if m["value"].startswith("fx-"):      # the forces mark carries its own white edge
            return f'<g transform="scale({s / 24:.3f})">{art}</g>', s / 2 + 2
        # A line icon or silhouette on a round white badge, so it reads on land and sea alike.
        return (f'<circle r="{s / 2 + 3:.1f}" fill="{GFX_HALO}"/><circle r="{s / 2:.1f}" fill="#fff"/>'
                f'<g transform="scale({s * .68 / 24:.3f})">{art}</g>'), s / 2 + 3
    return gfx_symbol_shape(m["value"], s, m["color"])


def gfx_marks(doc, T, proj, rect):
    """The map's own markers, each at its place, bold on a dark halo so it reads on any ground: an icon on a round badge,
    a military symbol as its affiliation frame, a flag. Each is a group the editor can pick up (its centre in data-cx/cy)."""
    x0, y0, x1, y1 = rect
    out = []
    for i, m in enumerate(doc["marks"]):
        cx, cy = proj(m["lat"], m["lon"])
        if not (x0 - 4 <= cx <= x1 + 4 and y0 - 4 <= cy <= y1 + 4):
            continue
        s = m["size"]
        shape, top = gfx_mark_shape(m)
        lab = ""
        if m["label"]:
            lfs = max(12, s * .4)
            lab = (f'<text y="{top + lfs + 2:.1f}" text-anchor="middle" font-size="{lfs:.0f}" font-weight="700" fill="#fff" stroke="{GFX_HALO}" stroke-width="4" '
                   f'stroke-linejoin="round" paint-order="stroke">{esc(m["label"])}</text>')
        out.append(f'<g class="gmk" data-gk="mark" data-i="{i}" data-cx="{cx:.1f}" data-cy="{cy:.1f}" transform="translate({cx:.1f} {cy:.1f})">{shape}{lab}</g>')
    return "".join(out)


def gfx_bubble(it, T, cx, cy, r, link):
    """One bubble: the value and its label in the outer circle, above the inner one (a part of it) when there is one."""
    if it.get("color"):
        T = dict(T, accent=it["color"])
    ink0 = gfx_ink(it["color"]) if it.get("color") else "#1B1F24"
    g = [f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{T["accent"]}" stroke="{T["paper"]}" stroke-width="2"/>']
    vt = it["text"] or nice_num(it["value"])
    vs = max(14, min(34, r * .4))
    ls = max(10, min(15, r * .2))
    iv = it.get("inner")
    if iv and iv.get("value") is not None and it["value"]:
        ir = max(18, min(r * .62, r * math.sqrt(min(1, iv["value"] / it["value"]))))
        icy = cy + r - ir - 3
        top = icy - ir
        ivs, ils = max(12, min(28, ir * .46)), max(9, min(14, ir * .24))
        g.append(f'<circle cx="{cx:.1f}" cy="{icy:.1f}" r="{ir:.1f}" fill="{T["alert"]}" stroke="{T["paper"]}" stroke-width="2"/>')
        g.append(f'<text x="{cx:.1f}" y="{icy + (ivs * .2 if iv["label"] else ivs * .35):.1f}" text-anchor="middle" font-size="{ivs:.0f}" font-weight="800" fill="#fff">{esc(iv["text"] or nice_num(iv["value"]))}</text>')
        if iv["label"]:
            g.append(f'<text x="{cx:.1f}" y="{icy + ivs * .2 + ils + 3:.1f}" text-anchor="middle" font-size="{ils:.0f}" font-weight="700" fill="#fff">{esc(iv["label"])}</text>')
        # The outer value and label share the band above the inner circle, shrunk to fit it.
        room = top - (cy - r) - 6
        k = min(1, room / (vs + (ls + 2 if it["label"] else 0) + 4)) if room > 0 else .6
        vs, ls = max(12, vs * k), max(9, ls * k)
        lab_y = top - 5
        val_y = lab_y - (ls + 3 if it["label"] else 0)
    else:
        val_y, lab_y = cy + vs * .3, cy + vs * .3 + ls + 4
    g.append(link(f'<text x="{cx:.1f}" y="{val_y:.1f}" text-anchor="middle" font-size="{vs:.0f}" font-weight="800" fill="{ink0}">{esc(vt)}</text>'))
    if it["label"]:
        g.append(f'<text x="{cx:.1f}" y="{lab_y:.1f}" text-anchor="middle" font-size="{ls:.0f}" fill="{ink0}">{esc(it["label"])}</text>')
    return "".join(g)


def gfx_stats(doc, T, x, y, w, h, ns):
    """The figures panel: its title and note, then the figures (bubbles sized by value with an inner one for a part
    of it, bars, or big numbers), each value linked to its first source and numbered. A wide panel puts the title on
    the left and the figures in a row; a tall one puts the title on top and the figures down the column."""
    st, items = doc["stats"], doc["stats"]["items"]
    if not items:
        return ""
    out = [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{doc["style"]["panel_bg"] or T["panel"]}"/>']
    tall = h > w * 1.1
    vmax = max(it["value"] for it in items) or 1
    sup = lambda i: "".join(f"[{n_}]" for n_ in ns[i]) if i < len(ns) else ""
    mklink = lambda it: (lambda s: f'<a href="{esc(it["cites"][0]["url"])}" target="_blank">{s}</a>' if it["cites"] and it["cites"][0].get("url") else s)
    head_h = 0
    if tall:
        if st["title"] or st["note"]:
            tl = gfx_wrap(st["title"].upper(), 19, w - 32, .6, 2) if st["title"] else []
            nl = gfx_wrap(st["note"], 14, w - 32, .52, 3) if st["note"] else []
            if tl:
                out.append(tspans(tl, x + 16, y + 32, 22, font_size="19", font_weight="800", fill=T["ink"], font_family=FONT_HEAD, letter_spacing=".02em"))
            if nl:
                out.append(tspans(nl, x + 16, y + 34 + len(tl) * 22, 18, font_size="14", fill=T["muted"]))
            head_h = 22 + len(tl) * 22 + len(nl) * 18 + 10
        fx, fy, fw, fh = x, y + head_h, w, h - head_h
    else:
        side = w * (.26 if st["title"] or st["note"] else 0)
        if side:
            words = st["title"].upper().split()
            ts = 19 if not words or max(len(t) for t in words) * 19 * .6 <= side - 24 else max(12, (side - 24) / (max(len(t) for t in words) * .6))
            tl = gfx_wrap(st["title"].upper(), ts, side - 24, .6, 3)
            out.append(tspans(tl, x + 16, y + 34, ts * 1.16, font_size=f"{ts:.0f}", font_weight="800", fill=T["ink"], font_family=FONT_HEAD, letter_spacing=".02em"))
            nl = gfx_wrap(st["note"], 14, side - 24, .52, 8)
            out.append(tspans(nl, x + 16, y + 40 + len(tl) * ts * 1.16, 18, font_size="14", fill=T["muted"]))
        fx, fy, fw, fh = x + side, y, w - side, h
    if st["kind"] == "bubbles":
        if tall:
            rh = fh / len(items)
            rmax = min(rh / 2 - 12, fw * .3)
            for i, it in enumerate(items):
                r = max(24, rmax * math.sqrt(it["value"] / vmax))
                cx, cy = fx + 16 + rmax, fy + rh * (i + .5) - 6
                out.append(f'<g data-gk="item" data-i="{i}">' + gfx_bubble(it, T, cx, cy, r, mklink(it))
                           + tspans(gfx_wrap(it["sub"], 15, fw - 2 * rmax - 44, .55, 3), fx + 2 * rmax + 34, cy + 5, 19, font_size="15", font_weight="800", font_style="italic", fill=T["ink"])
                           + f'<text x="{fx + 2 * rmax + 34:.1f}" y="{cy - 16:.1f}" font-size="10" fill="{T["muted"]}">{sup(i)}</text></g>')
        else:
            cw = fw / len(items)
            rmax = min(cw / 2 - 10, (fh - 64) / 2)
            for i, it in enumerate(items):
                r = max(26, rmax * math.sqrt(it["value"] / vmax))
                cx, cy = fx + cw * (i + .5), fy + 18 + rmax + (rmax - r)
                out.append(f'<g data-gk="item" data-i="{i}">' + gfx_bubble(it, T, cx, cy, r, mklink(it))
                           + f'<text x="{cx:.1f}" y="{fy + fh - 14:.1f}" text-anchor="middle" font-size="14" font-weight="800" font-style="italic" fill="{T["ink"]}">{esc(it["sub"])}'
                             f'<tspan font-size="10" font-style="normal" font-weight="400" fill="{T["muted"]}" dx="3">{sup(i)}</tspan></text></g>')
    elif st["kind"] == "bars":
        bh = max(14, min(34, (fh - 24) / len(items) - 26 if tall else (fh - 24) / len(items) - 10))
        lw = 0 if tall else fw * .3
        for i, it in enumerate(items):
            vt = it["text"] or nice_num(it["value"])
            if tall:
                by = fy + max(14, (fh - len(items) * (bh + 30)) / 2) + i * (bh + 30) + 18
                bw = max(4, (fw - 32 - len(vt) * 11) * it["value"] / vmax)
                out.append(f'<g data-gk="item" data-i="{i}"><text x="{fx + 16:.1f}" y="{by - 6:.1f}" font-size="14" font-weight="700" fill="{T["ink"]}">{esc(it["label"])}'
                           f'<tspan font-weight="400" fill="{T["muted"]}"> {esc(it["sub"])} {sup(i)}</tspan></text>'
                           f'<rect x="{fx + 16:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{it.get("color") or T["accent"]}"/>'
                           + mklink(it)(f'<text x="{fx + 22 + bw:.1f}" y="{by + bh * .72:.1f}" font-size="16" font-weight="800" fill="{T["ink"]}">{esc(vt)}</text>') + "</g>")
            else:
                by = fy + 16 + i * (bh + 10)
                bw = max(4, (fw - lw - 140) * it["value"] / vmax)
                out.append(f'<g data-gk="item" data-i="{i}"><text x="{fx + lw - 10:.1f}" y="{by + bh * .66:.1f}" text-anchor="end" font-size="15" font-weight="700" fill="{T["ink"]}">{esc(it["label"])}</text>'
                           f'<rect x="{fx + lw:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{it.get("color") or T["accent"]}"/>'
                           + mklink(it)(f'<text x="{fx + lw + bw + 8:.1f}" y="{by + bh * .66:.1f}" font-size="16" font-weight="800" fill="{T["ink"]}">{esc(vt)}'
                                        f'<tspan font-size="11" font-weight="400" fill="{T["muted"]}"> {esc(it["sub"])} {sup(i)}</tspan></text>') + "</g>")
    elif st["kind"] == "change":
        # Each figure on its own scale: the earlier value (its inner one) as a pale bar, the newest as a solid one
        # below it, with the change between them, so unlike measures (troops, tanks) sit in one panel.
        rh = (fh - 20) / len(items)
        bh = max(8, min(22, (rh - 34) / 2))
        lw = 0 if tall else fw * .3
        for i, it in enumerate(items):
            iv = it.get("inner") or {}
            b0 = iv.get("value") if iv else None
            top = max(it["value"], b0 or 0) or 1
            ry = fy + 12 + i * rh
            vt = it["text"] or nice_num(it["value"])
            ch = ""
            if b0:
                pct = (it["value"] / b0 - 1) * 100
                ch = ("+" if pct > 0 else "") + (f"{pct:.0f}%" if abs(pct) >= 1 else f"{pct:.1f}%")
            bx = fx + (lw if lw else 16)
            room = fw - (lw if lw else 16) - 170
            if lw:
                lab = f'<text x="{fx + lw - 10:.1f}" y="{ry + bh + 4:.1f}" text-anchor="end" font-size="15" font-weight="700" fill="{T["ink"]}">{esc(it["label"])}</text>'
                y0 = ry
            else:
                lab = (f'<text x="{fx + 16:.1f}" y="{ry + 14:.1f}" font-size="14" font-weight="700" fill="{T["ink"]}">{esc(it["label"])}'
                       f'<tspan font-weight="400" fill="{T["muted"]}"> {sup(i)}</tspan></text>')
                y0 = ry + 20
            g = [f'<g data-gk="item" data-i="{i}">', lab]
            if b0 is not None:
                w0 = max(3, room * b0 / top)
                g.append(f'<rect x="{bx:.1f}" y="{y0:.1f}" width="{w0:.1f}" height="{bh:.1f}" fill="{T["muted"]}" opacity=".35"/>'
                         f'<text x="{bx + w0 + 8:.1f}" y="{y0 + bh * .78:.1f}" font-size="13" fill="{T["muted"]}">{esc(iv.get("label") or "before")}: {esc(iv.get("text") or nice_num(b0))}</text>')
            w1 = max(3, room * it["value"] / top)
            y1 = y0 + (bh + 4 if b0 is not None else 0)
            g.append(f'<rect x="{bx:.1f}" y="{y1:.1f}" width="{w1:.1f}" height="{bh:.1f}" fill="{it.get("color") or T["accent"]}"/>')
            g.append(mklink(it)(f'<text x="{bx + w1 + 8:.1f}" y="{y1 + bh * .8:.1f}" font-size="15" font-weight="800" fill="{T["ink"]}">{esc(it["sub"]) + ": " if it["sub"] else ""}{esc(vt)}'
                                + (f'<tspan font-size="13" font-weight="700" fill="{T["alert"]}" dx="6">{esc(ch)}</tspan>' if ch else "")
                                + (f'<tspan font-size="10" font-weight="400" fill="{T["muted"]}" dx="4">{sup(i)}</tspan>' if lw else "") + "</text>"))
            g.append("</g>")
            out.append("".join(g))
    else:
        n_ = len(items)
        for i, it in enumerate(items):
            vt = it["text"] or nice_num(it["value"])
            if tall:
                ch = fh / n_
                cx, cy, cw = fx + fw / 2, fy + ch * i, fw
                vs = min(60, cw / max(3, len(vt)) * 1.5, ch * .45)
                vy = cy + ch * .5
            else:
                cw = fw / n_
                cx, cy, ch = fx + cw * (i + .5), fy, fh
                vs = min(64, cw / max(3, len(vt)) * 1.6, fh * .42)
                vy = fy + fh * .52
            out.append(f'<g data-gk="item" data-i="{i}">' + mklink(it)(f'<text x="{cx:.1f}" y="{vy:.1f}" text-anchor="middle" font-size="{vs:.0f}" font-weight="800" '
                       f'fill="{it.get("color") or T["alert"]}" font-family="{esc(FONT_HEAD)}">{esc(vt)}</text>')
                       + tspans(gfx_wrap(it["label"], 15, cw - 16, .55, 2), cx, vy + 24, 18, font_size="15", font_weight="700", text_anchor="middle", fill=T["ink"])
                       + f'<text x="{cx:.1f}" y="{vy + 24 + 18 * min(2, len(gfx_wrap(it["label"], 15, cw - 16, .55, 2))) + 2:.1f}" text-anchor="middle" font-size="13" font-style="italic" fill="{T["muted"]}">{esc(it["sub"])} {sup(i)}</text></g>')
    return f'<g class="gstats" data-gk="stats">' + "".join(out) + "</g>"


def gfx_legend(doc, T, rect, used, pins=()):
    """The map's key: each shaded country's label, ISW's ground where drawn. In the corner the reader picks, or the
    next corner free of the callouts' pins when one falls under it."""
    rows = [(s["color"], s["label"] or s["country"]) for s in doc["map"]["shade"] if s.get("label")]
    seen = set()
    rows = [r for r in rows if not (r[1] in seen or seen.add(r[1]))]
    if any(u == "control" for u in used):
        rows.append((ISW_STYLE["control"][0], "Held by Russia (ISW)"))
    if any(u == "advance" for u in used):
        rows.append((ISW_STYLE["advance"][0], "Russian advances claimed (ISW)"))
    if not rows:
        return "", None
    x0, y0, x1, y1 = rect
    w0 = max(len(t) for _, t in rows) * 8.2 + 50
    h0 = len(rows) * 24 + 14
    sc = doc["style"]["key_size"] or 1
    w, h = w0 * sc, h0 * sc
    pref = doc["legend"]["corner"]
    order = [pref] + [c_ for c_ in ("tr", "br", "bl", "tl") if c_ != pref and c_ != doc["locator"]["corner"]]
    for c in order:
        x = x0 + 12 if c in ("tl", "bl") else x1 - w - 12
        y = y0 + 12 if c in ("tl", "tr") else y1 - h - 52
        if not any(x - 10 <= px <= x + w + 10 and y - 10 <= py <= y + h + 10 for px, py in pins):
            break
    else:
        c = pref
        x = x0 + 12 if c in ("tl", "bl") else x1 - w - 12
        y = y0 + 12 if c in ("tl", "tr") else y1 - h - 52
    out = [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w0:.1f}" height="{h0:.1f}" fill="{T["paper"]}" stroke="{T["border"]}" rx="2"/>']
    for i, (col, t) in enumerate(rows):
        yy = y + 12 + i * 24
        out.append(f'<rect x="{x + 10:.1f}" y="{yy:.1f}" width="24" height="15" fill="{col}" fill-opacity=".85"/>'
                   f'<text x="{x + 42:.1f}" y="{yy + 12:.1f}" font-size="14" fill="{T["ink"]}">{esc(t)}</text>')
    grow = f' transform="translate({x:.1f} {y:.1f}) scale({sc:.3f}) translate({-x:.1f} {-y:.1f})"' if sc != 1 else ""
    return f'<g class="gleg" data-gk="legend"{grow}>' + "".join(out) + "</g>", (x, y, x + w, y + h)


def _gfx_ll(lat, lon):
    return f"{abs(lat):.2f}° {'S' if lat < 0 else 'N'}, {abs(lon):.2f}° {'W' if lon < 0 else 'E'}"


def gfx_describe(doc):
    """The graphic in words, part by part, as one reads it: its shape and look, the headline and deck, the map's area,
    shading, callouts (with their places and sources) and markers, the figures with their values, the sources and the
    open-source notice. One line a part, for a screen reader and for anyone sent the graphic without the picture."""
    doc = gfx_clean(doc, doc)
    L = [f'{GFX_SIZES[doc["size"]][0]} infographic, {GFX_THEMES[doc["theme"]]["label"]} look. Headline: {doc["title"]}.']
    if doc["deck"]:
        L.append(f'Deck: {doc["deck"]}')
    m = doc["map"]
    if m["on"]:
        w, s_, e, n = m["box"]
        bits = [f"Map from {_gfx_ll(n, w)} to {_gfx_ll(s_, e)}"]
        if m["shade"]:
            bits.append("shaded: " + ", ".join(x["country"] + (f' ({x["label"]})' if x["label"] else "") for x in m["shade"]))
        if m["front"]:
            bits.append("front lines where ISW maps them")
        if m["drawing"]:
            bits.append("with a drawing from the map editor")
        L.append("; ".join(bits) + ".")
        for i, c in enumerate(doc["callouts"]):
            cite = ", ".join(x["publisher"] for x in c["cites"] if x["publisher"])
            L.append(f'Callout {i + 1}' + (f': {c["title"]}' if c["title"] else "") + (f' at {c["place"]}' if c["place"] else f' at {_gfx_ll(c["lat"], c["lon"])}')
                     + (f'. {c["text"]}' if c["text"] else "") + (f' (source: {cite})' if cite else "") + ".")
        for i, k in enumerate(doc["marks"]):
            what = {"icon": (GFX_ICONS.get(k["value"]) or ("Marker",))[0], "symbol": "Military symbol", "flag": f'Flag of {k["value"]}', "art": k.get("name") or "Symbol"}[k["kind"]]
            L.append(f'Marker {i + 1}: {k["label"] or what}' + (f" ({what})" if k["label"] else "") + f' at {_gfx_ll(k["lat"], k["lon"])}.')
    st = doc["stats"]
    if st["items"]:
        L.append(f'{GFX_STAT_KINDS[st["kind"]]}' + (f': {st["title"]}' if st["title"] else "") + ". "
                 + "; ".join(" ".join(filter(None, [x["label"], x["text"] or (f'{x["value"]:,g}' if st["kind"] not in GFX_NO_VALUE else ""), x["sub"], x["date"]])) for x in st["items"]) + ".")
        if st["note"]:
            L.append(st["note"])
    srcs = [x["publisher"] for x in doc["sources"] if x["publisher"]]
    if srcs:
        L.append("Sources: " + ", ".join(srcs) + ".")
    if doc["note"]:
        L.append(doc["note"])
    L.append(GFX_DISCLAIMER)
    return "\n".join(L)


def gfx_svg(doc):
    """The whole graphic as SVG: header, map (with its callouts, key, locator and scale), figures, source line."""
    doc = gfx_clean(doc, doc)
    T = dict(GFX_THEMES[doc["theme"]])
    if doc["accent"]:
        T["accent"] = doc["accent"]
    _, W, H = GFX_SIZES[doc["size"]]
    pad = 36
    srcs, item_ns, call_ns = gfx_sources(doc)
    out = []
    # Header: the headline in condensed bold, the deck under it, a heavy rule above.
    S = doc["style"]
    TM = dict(T, **{k: S[k] for k in ("sea", "land", "border") if S[k]})     # the map's own colours
    hs = S["title_size"] or (50 if doc["size"] != "landscape" else 54)
    gh = S["gap"] if S["gap"] is not None else 8                      # between the header and the body
    gb = S["gap"] if S["gap"] is not None else (16 if doc["size"] == "landscape" else 12)   # between the map and the figures
    hl = gfx_wrap(doc["title"], hs, W - 2 * pad, .5, 2)
    y = pad
    out.append(f'<rect x="{pad}" y="{y - 14}" width="{W - 2 * pad}" height="6" fill="{T["rule"]}"/>')
    out.append(f'<g data-gk="title">' + tspans(hl, pad, y + hs * .88, hs * 1.02, font_size=hs, font_weight=S["title_weight"] or 800, fill=T["ink"], font_family=FONT_HEAD,
                                                letter_spacing="-.01em") + "</g>")
    y += hs * 1.02 * len(hl) + 6
    if doc["deck"]:
        ds = S["deck_size"] or 21
        dl = gfx_wrap(doc["deck"], ds, W - 2 * pad, .5, 4)
        out.append(f'<g data-gk="deck">' + tspans(dl, pad, y + ds, ds * 1.3, font_size=ds, font_weight=S["deck_weight"] or 600, fill=T["ink"]) + "</g>")
        y += ds * 1.3 * len(dl) + 10
    y += gh
    # Foot: the source line, numbered, wrapping; the map's credit; Piquet's mark.
    fs = 12.5
    parts = [f"[{n_}] " + ", ".join(x for x in (c.get("publisher"), c.get("title"), c.get("date")) if x) for n_, c in srcs]
    used = []
    has_map = doc["map"]["on"]
    credit = "Map: Natural Earth" + (", ISW and AEI's Critical Threats Project" if has_map and doc["map"]["front"] else "") + (", towns from GeoNames" if has_map and doc["map"]["towns"] else "")
    src_text = "Sources: " + ("; ".join(parts) if parts else "none named") + (f". {doc['note']}" if doc["note"] else "")
    fl = gfx_wrap(src_text, fs, W - 2 * pad - 130, .5, 5)
    owners = None
    if doc["sources"] and any(c.get("url") for _, c in srcs):
        # Linked source entries (graphics with imported sources): each entry's own words open its address.
        owners = [None] * len("Sources: ")
        for k, (n_, c) in enumerate(srcs):
            owners += [c.get("url") or None] * len(parts[k]) + [None] * 2

    foot_h = len(fl) * fs * 1.35 + 2 * fs * 1.35 + 18
    body_top, body_bot = y, H - pad - foot_h
    has_stats = bool(doc["stats"]["items"]) and not (S.get("figs_off") and has_map)
    # Body: the map and the figures, arranged by the graphic's shape.
    if has_map and has_stats:
        # The figures' place: the reader's, else Piquet's (beside the map in a landscape one, under it in the others).
        place = S["panel_place"] or ("right" if doc["size"] == "landscape" else "bottom")
        share = S["panel_size"]
        if place in ("right", "left"):
            sw = (W - 2 * pad) * (share or .34)
            if place == "right":
                mrect, srect = (pad, body_top, W - pad - sw - gb, body_bot), (W - pad - sw, body_top, W - pad, body_bot)
            else:
                srect, mrect = (pad, body_top, pad + sw, body_bot), (pad + sw + gb, body_top, W - pad, body_bot)
        else:
            sh = (body_bot - body_top) * share if share else (250 if doc["size"] == "portrait" else 220)
            if place == "bottom":
                mrect, srect = (pad, body_top, W - pad, body_bot - sh - gb), (pad, body_bot - sh, W - pad, body_bot)
            else:
                srect, mrect = (pad, body_top, W - pad, body_top + sh), (pad, body_top + sh + gb, W - pad, body_bot)
    elif has_map:
        mrect, srect = (pad, body_top, W - pad, body_bot), None
    else:
        mrect, srect = None, (pad, body_top, W - pad, body_bot)
    mbox = None
    if mrect:
        mx, my, mx1, my1 = mrect
        mw, mh = mx1 - mx, my1 - my
        inner, proj, box = gfx_map(doc, TM, mx, my, mw, mh, used)
        mbox = box
        out.append(f'<g data-gk="map">{inner}<rect x="{mx:.1f}" y="{my:.1f}" width="{mw:.1f}" height="{mh:.1f}" fill="none" stroke="{T["border"]}" stroke-width="1"/></g>')
        if proj and doc["map"].get("drawing"):
            out.append(gfx_drawing(doc, T, proj, mrect))
        if proj:
            leg, lrect = gfx_legend(doc, T, mrect, used, [proj(c["lat"], c["lon"]) for c in doc["callouts"]])
            out.append(leg)
            # The key, the globe and the scale bar are kept clear of callouts placed by Piquet.
            reserved = [lrect] if lrect else []
            if doc["map"]["scale"]:
                reserved.append((mx1 - mw * .3, my1 - 50, mx1, my1))
            if doc["locator"]["on"]:
                r = min(78, mw * .085) * (S["globe_size"] or 1)
                c = doc["locator"]["corner"]
                lx = mx + r + 16 if c in ("tl", "bl") else mx1 - r - 16
                ly = my + r + 16 if c in ("tl", "tr") else my1 - r - 60
                out.append(f'<g data-gk="locator">{gfx_locator(box, lx, ly, r, T)}</g>')
                reserved.append((lx - r - 6, ly - r - 6, lx + r + 6, ly + r + 6))
            for m_ in doc["marks"]:
                px_, py_ = proj(m_["lat"], m_["lon"])
                reserved.append((px_ - m_["size"] * .8, py_ - m_["size"] * .8, px_ + m_["size"] * .8, py_ + m_["size"] * 1.4))
            if doc["map"]["scale"]:
                out.append(gfx_scale(box, mw, mx1 - 18, my1 - 14, T))
            out.append(gfx_marks(doc, T, proj, mrect))
            out.append(gfx_callouts(doc, T, proj, mrect, call_ns, reserved))
    if srect and has_stats:
        sx, sy, sx1, sy1 = srect
        out.append(gfx_stats(doc, T, sx, sy, sx1 - sx, sy1 - sy, item_ns))
    fy = H - pad - foot_h + 16
    out.append(f'<line x1="{pad}" y1="{fy - 8:.1f}" x2="{W - pad}" y2="{fy - 8:.1f}" stroke="{T["border"]}" stroke-width="1"/>')
    out.append(f'<g data-gk="sources">' + (gfx_source_text(fl, gfx_source_runs(fl, src_text, owners), pad, fy + fs, fs * 1.35, font_size=fs, fill=T["muted"]) if owners
                                                else tspans(fl, pad, fy + fs, fs * 1.35, font_size=fs, fill=T["muted"])) +
               f'<text x="{pad}" y="{fy + fs + len(fl) * fs * 1.35:.1f}" font-size="{fs - 1}" fill="{T["muted"]}">{esc(credit)}</text>'
               f'<text x="{pad}" y="{fy + fs + (len(fl) + 1) * fs * 1.35:.1f}" font-size="{fs - 1}" font-weight="700" fill="{T["ink"]}">{esc(GFX_DISCLAIMER)}</text></g>')
    out.append(f'<text x="{W - pad}" y="{H - pad + 2:.1f}" text-anchor="end" font-size="15" font-weight="800" letter-spacing=".14em" fill="{T["ink"]}" font-family="{esc(FONT_HEAD)}">PIQUET</text>'
               + piquet_mark("favicon-ink.svg" if piquet_light(T["paper"]) else "favicon.svg", W - pad - 98, H - pad - 17, 24))
    style = (f'<style>.gfx text{{font-family:{FONT}}}.gmap .sea{{fill:{TM["sea"]}}}.gmap .ld{{fill:{TM["land"]};stroke:{TM["border"]};stroke-width:.5}}'
             f'.gmap .st{{fill:none;stroke:{TM["border"]};stroke-width:.3}}.gmap .cn{{font-weight:800;fill:{T["names"]};letter-spacing:.08em;paint-order:stroke;stroke:{TM["land"]};stroke-width:2px}}'
             f'.gmap .sn{{fill:{T["names"]}}}.gmap .wn{{font-style:italic;font-weight:700;fill:{T["water"]}}}.gmap .tn{{fill:{T["names"]}}}'
             f'.gmap .cty circle{{fill:{T["paper"]};stroke:{T["ink"]};stroke-width:1.1}}.gmap .cty text{{font:600 7px {FONT};fill:{T["ink"]};stroke:{TM["land"]};stroke-width:2px;paint-order:stroke}}'
             f'.gmap .cty.x{{display:none}}.gmap .isw{{stroke-width:.4;opacity:{.4 + .6 * doc["map"]["marks"] / 100:.2f}}}.gmap .cty{{opacity:{.55 + .45 * doc["map"]["marks"] / 100:.2f}}}'
             f'.gfx a text{{text-decoration:none}}</style>')
    defs = '<defs><filter id="gsh" x="-10%" y="-10%" width="130%" height="140%"><feDropShadow dx="0" dy="1.5" stdDeviation="1.6" flood-opacity=".28"/></filter></defs>'
    # Its own words travel with it: a title and a description of every part, read by screen readers and kept
    # in the SVG a dossier, an editorial or a download gets.
    # Ids from the words themselves: the same graphic always draws the same, and two graphics on one page never share.
    # Pen and highlighter strokes, over everything else.
    out.append(gfx_pics(doc, W, H, T))
    out.append(gfx_boxes(doc, W, H, T))
    out.append(ink_scaled(doc["ink"], W, H))
    desc = gfx_describe(doc)
    uid = hashlib.sha1((doc["title"] + "\n" + desc).encode("utf-8")).hexdigest()[:10]
    words = f'<title id="gfxt-{uid}">{esc(doc["title"])}</title><desc id="gfxd-{uid}">{esc(desc)}</desc>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="gfx" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-labelledby="gfxt-{uid}" aria-describedby="gfxd-{uid}" '
            f'data-map="{",".join(f"{v:.1f}" for v in mrect) if mrect else ""}" data-box="{",".join(f"{v:.5f}" for v in mbox) if mbox else ""}">{words}{style}{defs}<rect width="{W}" height="{H}" fill="{T["paper"]}"/>' + "".join(out) + "</svg>")


# ================================================================ drafting from what Piquet holds

def gfx_figures(theater="", country=""):
    """Figures the reader can add, each with its sources: a theater's figures to date and UCDP's deaths by month,
    its running totals; a country's Counts."""
    out = []
    if theater:
        t = next((x for x in load_theaters() if x["id"] == theater), None)
        if not t:
            raise LookupError("No such theater.")
        for kind, f in ((baseline(theater) or {}).get("figures") or {}).items():
            if f.get("value") is None:
                continue
            out.append({"group": f"{t['name']}: to date, as reported", "label": kind, "value": f["value"], "sub": datetime.fromtimestamp(f.get("ts") or time.time(), TZ).strftime("to %b %-d"),
                        "cites": [{"publisher": f.get("source") or "", "title": f.get("text") or kind, "url": f.get("url") or "", "date": when_text(f.get("ts") or 0)}]})
        u = ucdp_theater(t)
        if u:
            for m, v in sorted((u.get("months") or {}).items())[-3:]:
                out.append({"group": f"{t['name']}: UCDP", "label": "killed", "value": v["best"], "sub": datetime.strptime(m, "%Y-%m").strftime("%B %Y"),
                            "cites": [{"publisher": "UCDP", "title": "Uppsala Conflict Data Program, candidate events (best estimate)", "url": "https://ucdp.uu.se/", "date": u.get("asof", "")}]})
        now = time.time()
        inc = [e for e in incidents_for([theater], now - 14 * 86400, now) if e["exact"]]
        out_inc = [{"lat": e["lat"], "lon": e["lon"], "place": e["place"], "ts": e["ts"], "headline": e["headline"], "kind": INCIDENT_LABELS.get(e["kind"], e["kind"]),
                    "cite": {"publisher": e["src"] + (", via GDELT" if e["gdelt"] else ""), "title": e["headline"], "url": e["url"], "date": when_text(e["ts"])}}
                   for e in sorted(inc, key=lambda e: -e["ts"])[:40]]
        tot = battle_totals(theater)
        for span in ("7d", "30d"):
            w = (tot.get("windows") or {}).get(span) or {}
            for k, lab in (("killed", "killed, as reported"), ("strikes", "strikes"), ("drones", "drones"), ("missiles", "missiles")):
                if w.get(k):
                    out.append({"group": f"{t['name']}: running totals, last {span}", "label": lab, "value": w[k], "sub": f"last {span[:-1]} days",
                                "cites": [{"publisher": "Piquet", "title": f"{t['name']} running totals (the figure most reports of each event give)", "url": "", "date": when_text(time.time())}]})
    if country:
        from piquet.balance import counts_country  # imported when called: defined later
        d = counts_country(country)
        for g_ in d["groups"]:
            for r in g_["rows"]:
                if r.get("value") is None:
                    continue
                main = [c for c in r["cites"] if c["role"] == "count"] or r["cites"][:1]
                out.append({"group": f"{country}: {g_['group']}", "label": r["label"], "value": r["value"], "text": r["text"], "sub": str(r.get("year") or ""),
                            "cites": [{"publisher": c["publisher"], "title": c["title"], "url": c["url"], "date": c.get("date") or "", "where": c.get("where") or ""} for c in main]})
    box = list(theater_box("w", theater, [t])) if theater else None
    return {"figures": out, "incidents": out_inc if theater else [], "box": box}


def gfx_draft(theater, days=14):
    """A first draft from a theater: its frame, its fighting countries shaded, ISW's ground, the best-placed reports
    of the last days as callouts, and its figures to date (else UCDP's months, else running totals) as bubbles."""
    t = next((x for x in load_theaters() if x["id"] == theater), None)
    if not t:
        raise LookupError("No such theater.")
    box = list(theater_box("w", theater, [t]))
    now = time.time()
    inc = [e for e in incidents_for([theater], now - days * 86400, now) if e["exact"] and in_box((e["lat"], e["lon"]), tuple(box))]
    # The most covered events first (Piquet's own placed reports carry their outlets), one a place.
    idx = PICTURE.get("index") or {}
    score = lambda e: (idx.get(e["id"], {}).get("n_sources") or 0, e["ts"])
    picked, places = [], set()
    for e in sorted(inc, key=score, reverse=True):
        p = e["place"].lower()
        if p in places:
            continue
        places.add(p)
        picked.append(e)
        if len(picked) >= 4:
            break
    styles = ["accent", "accent", "alert", "accent"]
    callouts = [{"lat": e["lat"], "lon": e["lon"], "place": e["place"], "title": datetime.fromtimestamp(e["ts"], TZ).strftime("%b %-d"),
                 "text": e["headline"], "style": styles[i % 4], "cite": {"publisher": e["src"] + (", via GDELT" if e["gdelt"] else ""), "title": e["headline"],
                                                                       "url": e["url"], "date": when_text(e["ts"])}} for i, e in enumerate(picked)]
    figs = gfx_figures(theater=theater)["figures"]
    # Bubbles are sized against each other, so a draft only sets like against like: one measure over time.
    same = lambda fs: [f for f in fs if f["label"] == fs[0]["label"]] if fs else []
    killed = [f for f in figs if "running totals" in f["group"] and f["label"].startswith("killed")]
    pick = same([f for f in figs if "to date" in f["group"]])[:3] or [f for f in figs if "UCDP" in f["group"]][-3:] or killed[:2] or same([f for f in figs if "30d" in f["group"]])[:1]
    shade = [{"country": c, "label": "", "color": "#E8B68C"} for c in (t.get("countries") or [])[:4]]
    fight = ", ".join((t.get("countries") or [])[:3])
    deck = (f"{len(inc)} incidents placed in the last {days} days" + (f" across {fight}" if fight else "") + ". "
            + ("Figures as reported, each linked to its source." if pick else ""))
    title = f"{t['name']}: the last {days} days"
    return gfx_save({"title": title, "deck": deck.strip(), "size": "landscape", "theme": "agency",
                     "map": {"on": True, "box": box, "towns": True, "front": True, "shade": shade, "scale": True, "theater": theater},
                     "callouts": callouts, "stats": {"kind": "bubbles", "title": ("Killed, as reported" if pick and pick[0] in killed else pick[0]["group"].split(": ", 1)[-1]) if pick else "", "note": "", "items": pick},
                     "src": "w:" + theater})


# ================================================================ drafts for an editorial's Infographic page
GFX_SHADES = ("#E8B68C", "#C9A2D6", "#9FC7A5", "#F2C14E", "#E58F8F", "#B9C4D0", "#D9B38C", "#A7C4E5")


def gfx_country_box(name):
    """A country's frame from the map's own outlines, a little wider than the country, or None."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    L = geo_shapes("countries") or {}
    sc = L.get("scale") or 1
    for f in L.get("features") or []:
        if f[0] != name:
            continue
        xs = [v / sc for ring in f[2] for v in ring[0::2]]
        ys = [v / sc for ring in f[2] for v in ring[1::2]]
        if xs and ys:
            w, e, s, n = min(xs), max(xs), min(ys), max(ys)
            px, py = max(1.0, (e - w) * .15), max(1.0, (n - s) * .15)
            return [max(-180.0, w - px), max(-80.0, s - py), min(180.0, e + px), min(84.0, n + py)]
    return None


def gfx_draft_for(stories, title=""):
    """A draft from any page's stories, war or not: each story a callout at the place it is about, with its date and
    source, the countries they name shaded, the map framed on them. Stories naming no place leave the map off and go
    into the deck. stories: headlines, or {h, key} with key an event's id."""
    from piquet.briefs import fit_box  # imported when called: defined later
    from piquet.analysis import countries_in  # imported when called: defined later
    idx = PICTURE.get("index") or {}
    rows = []
    for x in (stories or [])[:60]:
        h, key = (x.get("h"), x.get("key")) if isinstance(x, dict) else (x, "")
        h = str(h or "")[:300].strip()
        if h:
            rows.append((h, idx.get(str(key or "")) or {}))
    if not rows:
        raise ValueError("This page has no stories to draw from.")
    tally, calls, pts, left = {}, [], [], []
    for h, r in rows:
        cs = [c for c in (r.get("countries") or []) if dep_point(c)] or [c for (c, _r), _n in countries_in(h).most_common(3) if dep_point(c)]
        for i, c in enumerate(cs):
            tally[c] = tally.get(c, 0) + (2 if i == 0 else 1)
        pt = (r["lat"], r["lon"]) if r.get("lat") is not None else (dep_point(cs[0]) if cs else None)
        if not pt or len(calls) >= GFX_MAX_CALLOUTS:
            left.append(h)
            continue
        pts.append(pt)
        m0 = (r.get("members") or [{}])[0]
        calls.append({"lat": pt[0], "lon": pt[1], "place": cs[0] if cs else "",
                      "title": when_text(r.get("first_seen")) if r.get("first_seen") else (cs[0] if cs else ""),
                      "text": (r.get("headline") or h)[:260], "style": "alert" if r.get("level") in ("FLASH", "PRIORITY") else "",
                      "cite": {"publisher": m0.get("source") or "", "title": m0.get("title") or "", "url": m0.get("url") or "",
                               "date": when_text(m0.get("published")) if m0.get("published") else ""}})
    shade = [{"country": c, "label": "", "color": GFX_SHADES[i % len(GFX_SHADES)]}
             for i, c in enumerate(sorted(tally, key=lambda c: -tally[c])[:GFX_MAX_SHADE])]
    doc = {"title": str(title or rows[0][0])[:120], "deck": "; ".join(left[:4])[:300] if pts else "; ".join(h for h, _ in rows[:4])[:300]}
    if pts:
        doc["map"] = {"on": True, "box": list(fit_box(pts, pad=3.0, min_w=12.0, aspect=0.7)), "shade": shade}
        doc["callouts"] = calls
    else:
        doc["map"] = {"on": False}
    return gfx_save(doc)


def gfx_draft_from(src, size="portrait"):
    """A draft from what an editorial page picks: a theater (w:), an area command (c:), a country (k:), an event (e:),
    a trace (t:), a group's stories (gr:) or a saved map (m:); a saved graphic (g:) is used as it is. Shaped to the page."""
    from piquet.briefs import fit_box  # imported when called: defined later
    kind, _, key = str(src or "").partition(":")
    size = size if size in GFX_SIZES else "portrait"
    if kind == "g":
        return gfx_get(key)
    if kind == "gr":
        g = next((x for x in PICTURE.get("groups", []) if x.get("id") == key), None)
        if not g:
            raise LookupError("No such group in the current picture.")
        idx = PICTURE.get("index") or {}
        d = gfx_draft_for([{"h": idx[i].get("headline") or "", "key": i} for i in g.get("ids") or [] if i in idx], g.get("name") or key)
    elif kind == "w":
        d = gfx_draft(key)
    elif kind == "m":
        d = gfx_from_map(key)
    elif kind == "c":
        c = next((x for x in commands_all() if x["id"] == key), None)
        if not c:
            raise LookupError("No such command.")
        box = list(theater_box("c", key, [{"countries": c.get("countries") or []}], c))
        shade = [{"country": n_, "label": "", "color": GFX_SHADES[i % len(GFX_SHADES)]} for i, n_ in enumerate((c.get("countries") or [])[:GFX_MAX_SHADE])]
        d = gfx_save({"title": c.get("name") or key, "deck": f"{len(c.get('countries') or [])} countries in its area.", "map": {"on": True, "box": box, "shade": shade}, "src": src})
    elif kind == "k":
        box = gfx_country_box(key)
        if not box:
            pt = dep_point(key)
            if not pt:
                raise LookupError("No such country on the map.")
            box = [pt[1] - 6, pt[0] - 4, pt[1] + 6, pt[0] + 4]
        figs = gfx_figures(country=key)["figures"]
        same = [f for f in figs if figs and f["label"] == figs[0]["label"]][:3]
        d = gfx_save({"title": key, "map": {"on": True, "box": box, "shade": [{"country": key, "label": "", "color": GFX_SHADES[0]}]},
                      "stats": {"kind": "bubbles", "title": same[0]["group"].split(": ", 1)[-1] if same else "", "note": "", "items": same}, "src": src})
    elif kind == "e":
        r = (PICTURE.get("index") or {}).get(key)
        if not r:
            raise LookupError("That event has aged out of the window.")
        cs = [c for c in (r.get("countries") or [])[:3] if dep_point(c)]
        pt = (r.get("lat"), r.get("lon")) if r.get("lat") is not None else (dep_point(cs[0]) if cs else None)
        if not pt:
            raise ValueError("That event names no place to map.")
        m0 = (r.get("members") or [{}])[0]
        box = list(fit_box([pt] + [dep_point(c) for c in cs], pad=3.0, min_w=10.0, aspect=0.7))
        d = gfx_save({"title": r.get("headline") or "Event", "deck": (r.get("summary") or "")[:300],
                      "map": {"on": True, "box": box, "shade": [{"country": c, "label": "", "color": GFX_SHADES[i]} for i, c in enumerate(cs)]},
                      "callouts": [{"lat": pt[0], "lon": pt[1], "place": cs[0] if cs else "", "title": when_text(r.get("first_seen") or time.time()),
                                    "text": (r.get("headline") or "")[:260], "style": "alert",
                                    "cite": {"publisher": m0.get("source") or "", "title": m0.get("title") or "", "url": m0.get("url") or "",
                                             "date": when_text(m0.get("published") or 0) if m0.get("published") else ""}}], "src": src})
    elif kind == "t":
        from piquet.traces import trace_get, trace_docs  # imported when called: defined later
        from piquet.analysis import countries_in  # imported when called: defined later
        t = trace_get(key)
        if not t:
            raise LookupError("No such trace.")
        docs = trace_docs(key)
        cs = list(dict.fromkeys(c for x in docs[:60] for c, _r in countries_in((x.get("title") or "") + " " + (x.get("lede") or ""))))[:GFX_MAX_SHADE]
        pts = [p for p in (dep_point(c) for c in cs) if p]
        box = list(fit_box(pts, pad=3.0, min_w=14.0, aspect=0.7)) if pts else [-30.0, 20.0, 60.0, 65.0]
        d = gfx_save({"title": t.get("title") or t.get("name") or "Trace", "deck": f"{len(docs)} reports traced.",
                      "map": {"on": True, "box": box, "shade": [{"country": c, "label": "", "color": GFX_SHADES[i % len(GFX_SHADES)]} for i, c in enumerate(cs)]},
                      "src": src})
    else:
        raise ValueError("Pick what the infographic is of.")
    return gfx_save({**d, "size": size})


def gfx_menu():
    """What an editorial's Infographic page can be made from."""
    from piquet.mapstudio import maps_list  # imported when called: defined later
    try:
        from piquet.traces import traces_list  # imported when called: defined later
        trs = [{"id": t["id"], "name": t.get("title") or t["id"]} for t in traces_list() or []][:40]
    except Exception:
        trs = []
    idx = PICTURE.get("index") or {}
    evs = sorted(idx.values(), key=lambda r: (LEVELS.index(r["level"]) if r.get("level") in LEVELS else 9, -(r.get("n_sources") or 0)))[:30]
    try:
        maps = [{"id": m["id"], "name": m["title"]} for m in maps_list().get("maps", []) if m.get("crop")][:40]
    except Exception:
        maps = []
    return {"graphics": [{"id": g["id"], "name": g["title"]} for g in gfx_list()["graphics"][:60]],
            "theaters": [{"id": t["id"], "name": t["name"]} for t in load_theaters() if not t.get("retired")],
            "commands": [{"id": c["id"], "name": c.get("short") or c["name"]} for c in commands_all() if c.get("kind") == "area"],
            "events": [{"id": r["id"], "name": r.get("headline") or r["id"]} for r in evs], "traces": trs, "maps": maps, "encyclopedia": enc_menu_safe()}


def enc_menu_safe():
    """The encyclopedia's newest drawn pages for the Infographic picker; [] if none can be read."""
    try:
        from piquet.encscopes import sc_page_menu  # imported when called: defined later
        return sc_page_menu()
    except Exception as e:
        log(f"encyclopedia pages for editorials: {e}")
        return []


def gfx_block(v, w=12):
    """An editorial block showing a graphic, drawn to fill it; or one encyclopedia page."""
    if str(v.get("g") or "").startswith("n:"):
        from piquet.encscopes import sc_page_block  # imported when called: defined later
        return sc_page_block(v["g"], w)
    try:
        svg = gfx_svg(gfx_get(v.get("g") or ""))
    except (LookupError, OSError, ValueError):
        return ""
    svg = re.sub(r'(<svg[^>]*?) width="\d+" height="\d+"', r'\1 width="100%" height="100%" preserveAspectRatio="xMidYMid meet"', svg, count=1)
    return f"<div class=gfxb>{svg}</div>"


def gfx_from_map(mid):
    """A draft from a saved map of the map studio: its crop as the area, its named markers as callouts."""
    from piquet.mapstudio import map_get  # imported when called: defined later
    m = map_get(mid)
    crop = m.get("crop")
    if not crop:
        raise ValueError("Crop that map first.")
    callouts = []
    for it in m.get("items") or []:
        c = it.get("c")
        if it.get("t") == "marker" and isinstance(c, list) and len(c) == 2 and (it.get("name") or it.get("label") or it.get("note")):
            callouts.append({"lat": c[1], "lon": c[0], "title": _s(it.get("name") or it.get("label"), 60), "text": _s(it.get("note") or it.get("text"), 260), "style": "accent"})
    return gfx_save({"title": m.get("title") or "Map", "deck": m.get("note") or "", "map": {"on": True, "box": crop, "towns": True, "front": True, "shade": [], "scale": True},
                     "callouts": callouts[:GFX_MAX_CALLOUTS], "src": "m:" + mid})


# ================================================================ into editorials and dossiers

def gfx_page_html(gid):
    """A graphic as an editorial page: the drawing itself, sharp at any size, with its title for the contents."""
    try:
        d = gfx_get(gid)
    except (LookupError, OSError, ValueError):
        return ""
    return (f"<section class='sec newpage gfxx' data-toc=gfx-{gid}><div class=sh><p class=spk>Graphic</p><h2>{esc(d['title'])}</h2></div>"
            f"<figure class=gfxfig>{gfx_svg(d)}</figure></section>")


def gfx_targets():
    from piquet.editions import pubs  # imported when called: defined later
    from piquet.notify import dossiers  # noqa: F811
    names = {d["id"]: d["name"] for d in dossiers()}
    return {"dossiers": [{"id": d["id"], "name": d["name"], "sealed": bool(d["encrypt"].get("on"))} for d in dossiers() if d["topic"]],
            "pubs": sorted(({"id": p["id"], "name": p.get("name") or "Editorial", "of": names.get(p.get("of") or "", ""), "graphics": (p.get("layout") or {}).get("graphics") or [],
                             "enc": (p.get("layout") or {}).get("enc") or []}
                            for p in pubs().values()), key=lambda x: x["name"].lower())}


def gfx_to_pub(gid, pid="", did="", on=True):
    """Put a graphic in an editorial as a page of its own (after the cover), or take it out. did: a dossier's own."""
    from piquet.editions import pubs, pub_for_dossier, pub_save, clean_pub  # imported when called: defined later
    gfx_get(gid)
    if did:
        p, _made = pub_for_dossier(did)
    else:
        p = pubs().get(pid)
        if not p:
            raise LookupError("No such editorial.")
    lay = p.get("layout") or {}
    have = [x for x in (lay.get("graphics") or []) if x != gid]
    p = pub_save(clean_pub({**p, "layout": dict(lay, graphics=(have + [gid]) if on else have)}, p))
    return {"pub": {"id": p["id"], "name": p.get("name"), "graphics": (p.get("layout") or {}).get("graphics") or []}}


def gfx_send(gid, ids, png_b64="", pdf_b64=""):
    """The graphic once to the dossiers picked: just this graphic, one page, as a PDF (a picture when the PDF is too
    large for the dossier's push), both made on the page from the same drawing."""
    d = gfx_get(gid)
    picked = [x for x in (dossier(i) for i in ids or []) if x and x["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    png = base64.b64decode(re.sub(r"^data:image/png;base64,", "", png_b64 or ""), validate=False) if png_b64 else b""
    pdf = base64.b64decode(re.sub(r"^data:application/pdf;base64,", "", pdf_b64 or ""), validate=False) if pdf_b64 else b""
    if pdf and not pdf.startswith(b"%PDF"):
        raise ValueError("That is not a PDF.")
    if png and not png.startswith(b"\x89PNG"):
        raise ValueError("That is not a picture.")
    if not (pdf or png):
        raise ValueError("Nothing to send.")
    slug = re.sub(r"[^\w-]+", "-", d["title"]).strip("-")[:60] or "graphic"
    att, name = (pdf, f"{slug}.pdf") if pdf else (png, f"{slug}.png")
    sent, errs = [], []
    for x in picked:
        try:
            deliver(x, "request", f"Graphic: {d['title']}", d.get("deck") or "", None, att, name, force_attach=True,
                    lighter=(lambda: iter([(png, f"{slug}.png", "\n\nThe PDF was too large to send, so the graphic is attached as a picture.")])) if pdf and png else None)
            sent.append(x["name"])
        except Exception as e:
            errs.append(f"{x['name']}: {e}"[:200])
    return {"sent": sent, "errors": errs}


# ---- several graphics at once: picked on the Graphics page, one PDF of them (each graphic one page, made on
# the page from its own drawing), sent to the dossiers picked, or put on Wormhole with its QR code sent to them.
def gfx_many_pdf(pdf_b64):
    pdf = base64.b64decode(re.sub(r"^data:application/pdf;base64,", "", pdf_b64 or ""), validate=False) if pdf_b64 else b""
    if not pdf.startswith(b"%PDF"):
        raise ValueError("That is not a PDF.")
    return pdf


def gfx_many_title(ids):
    ts = []
    for gid in ids or []:
        try:
            ts.append(gfx_get(gid)["title"])
        except LookupError:
            pass
    if not ts:
        raise LookupError("None of those graphics are kept.")
    return f"Graphics: {ts[0]}" + (f" and {len(ts) - 1} more" if len(ts) > 1 else ""), ts


def gfx_send_many(ids, dossiers, pdf_b64):
    """The picked graphics as one PDF (a page each) to each dossier picked."""
    title, ts = gfx_many_title(ids)
    picked = [x for x in (dossier(i) for i in dossiers or []) if x and x["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    pdf = gfx_many_pdf(pdf_b64)
    sent, errs = [], []
    for x in picked:
        try:
            deliver(x, "request", title, "\n".join(ts[:30]), None, pdf, "piquet-graphics.pdf", force_attach=True)
            sent.append(x["name"])
        except Exception as e:
            errs.append(f"{x['name']}: {e}"[:200])
    return {"sent": sent, "errors": errs}


GFX_WH_JOBS = {}


def gfx_wormhole_start(ids, dossiers, pdf_b64):
    """The picked graphics' PDF put on Wormhole (encrypted here, 24 hours) and its QR code and link sent to each dossier picked."""
    title, ts = gfx_many_title(ids)
    picked = [x for x in (dossier(i) for i in dossiers or []) if x and x["topic"]]
    if not picked:
        raise ValueError("Pick a dossier.")
    pdf = gfx_many_pdf(pdf_b64)
    job = "gw" + secrets.token_hex(4)
    GFX_WH_JOBS[job] = {"step": "Starting", "done": False}

    def run():
        st = GFX_WH_JOBS[job]
        try:
            from piquet.editions import wormhole_publish, qr_png  # imported when called: defined later
            w = wormhole_publish(pdf, "piquet-graphics.pdf", lambda t: st.update(step=t))
            until = datetime.fromtimestamp(w["expires"], TZ).strftime("%a %d %b %H:%M")
            png = qr_png(w["url"])
            body = (f"Scan the code or open the link to get {len(ts)} graphic{'s' if len(ts) != 1 else ''}: {', '.join(ts[:8])}{'…' if len(ts) > 8 else ''}. "
                    f"It works until {until}" + (f" or for {w['downloads']} downloads" if w.get("downloads") else "") + f".\n\n{w['url']}")
            sent, errs = [], []
            for d in picked:
                st.update(step=f"Sending the code to {d['name']}")
                try:
                    deliver(d, "request", f"{title}: online", body, w["url"], png, "piquet-graphics-qr.png" if png else None, force_attach=bool(png))
                    sent.append(d["name"])
                except Exception as e:
                    errs.append(f"{d['name']}: {e}"[:200])
            record("push", ", ".join(sent) or "none", "ok" if sent else "failed", f"{len(ts)} graphics put on Wormhole until {until}")
            st.update(done=True, step="Done", result={"url": w["url"], "until": w["expires"], "sent": sent, "errors": errs})
        except Exception as e:
            log(f"graphics Wormhole: {e}")
            st.update(done=True, error=str(e)[:300])
    threading.Thread(target=run, daemon=True, name="gfx-wormhole").start()
    return {"job": job}


def gfx_wormhole_job(job):
    j = GFX_WH_JOBS.get(str(job or ""))
    if not j:
        raise LookupError("No such job.")
    return j


# ================================================================ sources to import

def _src(publisher, title, url, ts=0):
    """One source as a graphic keeps it, from what Piquet holds."""
    return gfx_cite({"publisher": publisher or host_of(url or ""), "title": title or "", "url": url or "", "date": when_text(ts) if ts else ""})


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def gfx_article_search(q="", limit=30):
    """Articles Piquet holds, newest first, by words in the headline, the outlet or the address: at most 30."""
    q = clean(str(q or ""))[:200]
    n = max(1, min(int(limit or 30), GFX_MAX_SOURCES))
    if q:
        like = _like(q)
        rows = db().execute("SELECT source, title, url, published FROM articles WHERE title LIKE ? ESCAPE '\\' OR source LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\' "
                            "ORDER BY published DESC LIMIT ?", (like, like, like, n)).fetchall()
    else:
        rows = db().execute("SELECT source, title, url, published FROM articles ORDER BY published DESC LIMIT ?", (n,)).fetchall()
    return [_src(s_, t_, u_, p_) for s_, t_, u_, p_ in rows if u_]


def gfx_url_source(url):
    """A pasted address as a source: the outlet from its domain, the headline and date from what Piquet holds for it
    (nothing is fetched)."""
    url = str(url or "").strip()[:600]
    if not url.lower().startswith(("http://", "https://")) or not host_of(url):
        raise ValueError("That is not a web address.")
    r = db().execute("SELECT source, title, published FROM articles WHERE url=?", (url,)).fetchone()
    return _src(r[0] if r else "", r[1] if r else "", url, r[2] if r else 0)


def gfx_source_find(kind, q="", ident=""):
    """What the editor can import: for an event, a trace or a report, its list (q narrows it) and then, with ident,
    its sources; for articles a search; for an address its one source. Always at most 30 rows."""
    q, ident = clean(str(q or ""))[:200], str(ident or "")[:80]
    cap = GFX_MAX_SOURCES
    if kind == "article":
        return {"sources": gfx_article_search(q)}
    if kind == "url":
        return {"sources": [gfx_url_source(q)]}
    if kind == "event":
        idx = PICTURE.get("index", {})
        if ident:
            r = idx.get(ident) or PICTURE.get("pindex", {}).get(ident)
            if not r:
                raise LookupError("That event has aged out of the window.")
            seen, out = set(), []
            for m in sorted(r.get("members") or [], key=lambda m: m.get("published") or 0):
                if m.get("url") and m["url"] not in seen:
                    seen.add(m["url"])
                    out.append(_src(m.get("source"), m.get("title"), m["url"], m.get("published")))
            return {"sources": out[:cap]}
        evs = sorted(PICTURE.get("clusters", []), key=lambda r: -(r.get("score") or 0))
        ql = q.lower()
        return {"rows": [{"id": r["id"], "label": r["headline"], "sub": f"{r.get('n_sources', 0)} outlets"} for r in evs if not ql or ql in r["headline"].lower()][:cap]}
    if kind == "trace":
        from piquet.traces import trace_docs  # imported when called: defined later
        if ident:
            return {"sources": [_src(d.get("source"), d.get("title"), d["url"], d.get("published")) for d in trace_docs(ident) if d.get("url")][:cap]}
        rows = []
        for (d,) in db().execute("SELECT data FROM traces ORDER BY created DESC LIMIT 200"):
            t = json.loads(d)
            if not q or q.lower() in (t.get("title") or "").lower():
                rows.append({"id": t["id"], "label": t.get("title") or "Trace", "sub": f"{t.get('docs') or 0} reports"})
        return {"rows": rows[:cap]}
    if kind == "report":
        if ident:
            r = db().execute("SELECT data FROM reports WHERE id=?", (ident,)).fetchone()
            if not r:
                raise LookupError("No saved report with that id.")
            rep, seen, out = json.loads(r[0]), set(), []
            for sec in rep.get("sections") or []:
                for e in (sec.get("events") or []) + (sec.get("official") or []):
                    u = e.get("url") or ""
                    if u and u not in seen:
                        seen.add(u)
                        out.append(_src(e.get("source"), e.get("headline") or e.get("title"), u, rep.get("created")))
                for w in sec.get("wire") or []:
                    u = w.get("url") or ""
                    if u and u not in seen:
                        seen.add(u)
                        out.append(_src("", w.get("bluf") or "", u, w.get("ts")))
            return {"sources": out[:cap]}
        like = _like(q)
        rows = db().execute("SELECT id, title, created FROM reports WHERE title LIKE ? ESCAPE '\\' ORDER BY created DESC LIMIT ?", (like, cap)).fetchall()
        return {"rows": [{"id": a, "label": b, "sub": when_text(c)} for a, b, c in rows]}
    raise ValueError("Unknown kind of source.")


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
