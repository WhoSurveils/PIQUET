"""The PROSE Editor's operations on an issue's pages, beyond setting one property of one element: move, resize and
rotate (a transform), duplicate, delete, bring forward or back, insert shapes and symbols, redraw a page's map with new
bounds, frame or layers, and add, copy, move or drop whole pages (from any PROSE layout filled from a theater, command
or group, from a blank grid, or from a page of the issue).

Each operation is one record on the build's patch layer (edits.json), applied in order over the build's own page
drawings: the build's files never change, and undo, redo and revert work on these as on any edit. Everything an
operation writes is drawn here from checked numbers, colours and names: nothing the reader types becomes markup
except text, which is escaped.

Part of intel.py's program: imported by it, after the PROSE issues."""
import html, json, math, re, time
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.graphics import GFX_PICTS, GFX_DISCLAIMER  # noqa: F401
from piquet.encpages import *  # noqa: F401,F403
from piquet.proseissue import MAP_PT_TOL  # noqa: F401
from piquet.prosesym import PX_SIL, sil_markup, sil_catalog, ms_markup, MS_SIDC  # noqa: F401
from piquet.prosearrow import PX_ARROW_TYPES, PX_ARROW_STYLES, PX_ARROW_HEADS, arrow_drawing, arrow_default_bend  # noqa: F401

_SHARED = set(globals())

PX_MIN_FONT = EP_MIN_PX                 # the book's smallest type (6.5 pt printed): no edit sets text below it
PX_MAX_OPS_SVG = 4_000_000              # a page grown past this many characters refuses more inserts
# The book's own colours, for recolouring and for new shapes.
PX_PALETTE = (("Ink", EP_INK), ("Navy", EP_NAVY), ("Slate", EP_SLATE), ("Muted", EP_MUTED), ("Accent", EP_ACC), ("Alert", EP_ALERT),
              ("Green", EP_GREEN), ("Blue", "#1F5FBF"), ("Amber", "#FFB000"), ("Panel", EP_PANEL), ("Card", EP_CARD), ("Line", EP_LINE),
              ("White", "#FFFFFF"))
PX_SYM_NAMES = {"person": "Troops", "tank": "Tank", "artillery": "Artillery", "jet": "Aircraft", "helicopter": "Helicopter", "ship": "Ship",
                "carrier": "Carrier", "submarine": "Submarine", "missile": "Missile", "sam": "Air defence", "drone": "Drone", "money": "Money",
                "news": "Report", "signal": "Signal", "truck": "Truck", "apc": "Armoured carrier", "ifv": "Fighting vehicle", "spg": "Self-propelled gun"}
PX_SHAPES = (("box", "Box"), ("text", "Text box"), ("callout", "Callout"), ("arrow", "Arrow"), ("line", "Line"), ("circle", "Circle"), ("symbol", "Symbol"),
             ("picture", "Picture"))
PX_BLANKS = (("blank", "Blank page"), ("map", "One map"), ("maptime", "Map and timeline"), ("big", "Big numbers"), ("chart", "Chart"),
             ("cols", "Two columns of text"))
PX_TEXT_MAX = 600
PX_PIC_MAX = 4_000_000                  # characters of a picture's data: address (a shrunk photo is well under)
PX_PIC_LIC = {"own": "The editor's own picture, used with permission"}
PX_KEY_TAG = 'data-pxkey="1"'


def _sym_path(key):
    return EP_EXTRA_PICTS.get(key) or (GFX_PICTS.get(key) or (None, None))[1]


def _pnum(v, lo=-EP_W, hi=EP_W * 2, name="value"):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"Not a number: {name}.")
    if not math.isfinite(f):
        raise ValueError(f"Not a number: {name}.")
    return round(max(lo, min(hi, f)), 2)


def _colour(v, default=EP_INK):
    v = str(v or "").strip()
    if not v:
        return default
    if v == "none" or re.fullmatch(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", v):
        return v
    raise ValueError(f"Not a colour: {v[:20]}")


def _ptext(v):
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v or ""))
    if len(v) > PX_TEXT_MAX:
        raise ValueError(f"At most {PX_TEXT_MAX} characters.")
    return v


# ---------------------------------------------------------------- finding an element and all it holds
def el_span(svg, el):
    """(start, end) of element data-pq=el with everything inside it, or LookupError."""
    m = re.search(rf'<(\w+)\b[^>]*\sdata-pq="{int(el)}"[^>]*?(/?)>', svg)
    if not m:
        raise LookupError("No such element on this page.")
    if m.group(2) == "/":
        return m.start(), m.end()
    tag, depth, i = m.group(1), 1, m.end()
    rx = re.compile(rf"<(/?){tag}\b[^>]*?(/?)>")
    while depth:
        t = rx.search(svg, i)
        if not t:
            raise LookupError("This element is not closed.")
        if t.group(1):
            depth -= 1
        elif not t.group(2):
            depth += 1
        i = t.end()
    return m.start(), i


def _start_tag(svg, el):
    m = re.search(rf'<(\w+)\b[^>]*\sdata-pq="{int(el)}"[^>]*?/?>', svg)
    if not m:
        raise LookupError("No such element on this page.")
    return m


def _guard(svg, el, what="changed"):
    """The element's tag, refusing the page itself, the marks Piquet sets and the DRAFT watermark."""
    m = _start_tag(svg, el)
    st, tag = m.group(0), m.group(1).lower()
    if svg.lstrip().startswith(st) or (tag == "svg" and svg.find("<svg") == m.start()):
        raise ValueError(f"The page itself cannot be {what}.")
    if 'data-pxmark="1"' in st or 'data-role="watermark"' in st:
        raise ValueError(f"Piquet's marks cannot be {what}.")
    if tag == "tspan":
        raise ValueError(f"Pick the whole text: a line inside it cannot be {what} alone.")
    return tag


def _max_pq(svg):
    return max([int(x) for x in re.findall(r'data-pq="(\d+)"', svg or "")] or [0])


def _stamp(svg, before_max):
    svg = pq_stamp(svg)
    return svg, list(range(before_max + 1, _max_pq(svg) + 1))


def _root_end(svg):
    """Where new top-level drawing goes: before the page's metadata, or before its last </svg>."""
    from piquet.prosemr import MR_META_ID  # imported when called
    k = svg.find(f'<metadata id="{MR_META_ID}"')
    return k if k >= 0 else svg.rfind("</svg>")


def _translate(tr, dx, dy):
    """A transform with a translation put in front of it."""
    tr = (tr or "").strip()
    return (f"translate({dx:g} {dy:g}) {tr}").strip() if (dx or dy) else tr


# ---------------------------------------------------------------- element operations
def op_delete(svg, el):
    _guard(svg, el, "deleted")
    s, e = el_span(svg, el)
    return svg[:s] + svg[e:]


def op_dup(svg, el, dx=12, dy=12):
    """A copy of the element (and all inside it) just after it, moved by dx, dy; the copy's elements numbered anew."""
    _guard(svg, el, "duplicated")
    dx, dy = _pnum(dx, -EP_W, EP_W, "dx"), _pnum(dy, -EP_H, EP_H, "dy")
    s, e = el_span(svg, el)
    part = re.sub(r'\sdata-pq="\d+"', "", svg[s:e])
    head = re.match(r"<\w+\b[^>]*?/?>", part).group(0)
    tr = re.search(r'\stransform="([^"]*)"', head)
    new_head = (re.sub(r'\stransform="[^"]*"', f' transform="{_translate(tr.group(1), dx, dy)}"', head, count=1) if tr
                else re.sub(r"(/?>)$", lambda m: f' transform="{_translate("", dx, dy)}"' + m.group(1), head, count=1))
    part = new_head + part[len(head):]
    n0 = _max_pq(svg)
    return _stamp(svg[:e] + part + svg[e:], n0)


def op_order(svg, el, to):
    """The element moved among its siblings: to the front (drawn last), the back, or one step either way."""
    if to not in ("front", "back", "up", "down"):
        raise ValueError("Bring to the front, send to the back, or one step forward or back.")
    _guard(svg, el, "moved")
    s, e = el_span(svg, el)
    part = svg[s:e]
    rest = svg[:s] + svg[e:]
    # the siblings: the elements whose parent is the same as this one's
    sibs = _children(rest, s)
    if to in ("front", "back"):
        if not sibs:
            return svg
        at = sibs[-1][1] if to == "front" else sibs[0][0]
    else:
        before = [x for x in sibs if x[1] <= s]
        after = [x for x in sibs if x[0] >= s]
        if to == "up":
            if not after:
                return svg
            at = after[0][1]
        else:
            if not before:
                return svg
            at = before[-1][0]
    return rest[:at] + part + rest[at:]


def _children(svg, pos):
    """[(start, end)] of the elements beside position pos under the same parent (the parent found by nesting)."""
    # walk back to find the parent's start tag: the innermost open element containing pos
    stack = []
    for t in re.finditer(r"<(/?)(\w+)\b[^>]*?(/?)>", svg[:pos]):
        if t.group(1):
            if stack and stack[-1][0] == t.group(2):
                stack.pop()
        elif not t.group(3):
            stack.append((t.group(2), t.end()))
    if not stack:
        return []
    ptag, pstart = stack[-1]
    out, i, depth, cur = [], pstart, 0, None
    rx = re.compile(r"<(/?)(\w+)\b[^>]*?(/?)>|<!--.*?-->", re.S)
    while True:
        t = rx.search(svg, i)
        if not t:
            break
        i = t.end()
        if t.group(0).startswith("<!--"):
            continue
        closing, tag, selfc = t.group(1), t.group(2), t.group(3)
        if depth == 0 and closing:
            break                                          # the parent closes
        if depth == 0 and not closing:
            cur = t.start()
            if selfc:
                if tag not in ("metadata", "style", "defs"):
                    out.append((cur, t.end()))
                continue
            depth, ctag = 1, tag
            continue
        if not closing and not selfc:
            depth += 1
        elif closing:
            depth -= 1
            if depth == 0 and ctag not in ("metadata", "style", "defs"):
                out.append((cur, t.end()))
    return out


# ---------------------------------------------------------------- shapes and symbols
def shape_markup(kind, p):
    """A new shape or symbol, drawn from checked numbers, the book's colours and escaped text."""
    x, y = _pnum(p.get("x", 100), -EP_W, EP_W * 2, "x"), _pnum(p.get("y", 100), -EP_H, EP_H * 2, "y")
    w, h = _pnum(p.get("w", 220), 2, EP_W * 2, "width"), _pnum(p.get("h", 120), 2, EP_H * 2, "height")
    fill, stroke = _colour(p.get("fill"), EP_PANEL), _colour(p.get("stroke"), EP_INK)
    size = max(PX_MIN_FONT, _pnum(p.get("size", 18), PX_MIN_FONT, 200, "size"))
    txt = html.escape(_ptext(p.get("text") or ""), quote=False)
    if kind == "box":
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    if kind == "text":
        return (f'<text x="{x}" y="{y + size}" font-size="{size}" font-weight="{700 if p.get("bold") else 400}" fill="{_colour(p.get("fill"), EP_INK)}" '
                f'font-family="{EP_GN}">{txt or "Text"}</text>')
    if kind == "callout":
        tip = f"{x + 24},{y + h} {x + 44},{y + h} {x + 18},{y + h + 26}"
        return (f'<g><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
                f'<polygon points="{tip}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
                f'<text x="{x + 12}" y="{y + 12 + size}" font-size="{size}" fill="{EP_INK}" font-family="{EP_GN}">{txt or "Callout"}</text></g>')
    if kind == "arrow" and p.get("type"):
        return arrow_markup(p)
    if kind in ("arrow", "line"):
        x2, y2 = _pnum(p.get("x2", x + w), -EP_W, EP_W * 2, "x2"), _pnum(p.get("y2", y), -EP_H, EP_H * 2, "y2")
        sw = _pnum(p.get("sw", 4), 1, 40, "line width")
        col = _colour(p.get("stroke") or p.get("fill"), EP_ACC)
        if kind == "line":
            return f'<line x1="{x}" y1="{y}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="{sw}"/>'
        a = math.atan2(y2 - y, x2 - x)
        hl, hw = 6 * sw, 3.5 * sw
        bx, by = x2 - hl * math.cos(a), y2 - hl * math.sin(a)
        pts = [(bx + hw * math.sin(a), by - hw * math.cos(a)), (x2, y2), (bx - hw * math.sin(a), by + hw * math.cos(a))]
        return (f'<g><line x1="{x}" y1="{y}" x2="{bx:.1f}" y2="{by:.1f}" stroke="{col}" stroke-width="{sw}"/>'
                f'<polygon points="{" ".join(f"{a_:.1f},{b_:.1f}" for a_, b_ in pts)}" fill="{col}"/></g>')
    if kind == "circle":
        r = _pnum(p.get("r", min(w, h) / 2), 1, EP_W, "radius")
        return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    if kind == "symbol":
        key = str(p.get("sym") or "")
        s = _pnum(p.get("s", 40), 8, 400, "size")
        extra = ""
        if p.get("lat") is not None and p.get("lon") is not None:
            extra = f' data-lat="{_pnum(p["lat"], -90, 90, "lat")}" data-lon="{_pnum(p["lon"], -180, 360, "lon")}" data-map="{int(p.get("map") or 0)}"'
        fill = _colour(p.get("fill"), EP_INK)
        # every symbol is drawn 24 units tall centred on its point (x, y): on a map, the point is its place
        if key.startswith("sil-") and key[4:] in PX_SIL:
            art, w = sil_markup(key[4:], fill)
            name = PX_SIL[key[4:]][0]
        elif key.startswith("ms-") and MS_SIDC.fullmatch(key[3:]):
            art, w = ms_markup(p.get("svg"))
            name = re.sub(r"[^\w ,/()'-]", "", _ptext(p.get("name") or "NATO symbol"))[:60] or "NATO symbol"
        elif re.fullmatch(r"(fx|lu|tb|my)-[\w-]{1,60}", key) and p.get("svg"):
            # The forces mark, a Lucide or Tabler icon or one of My icons: its drawing, checked like a NATO symbol's.
            art, w = ms_markup(p.get("svg"))
            name = re.sub(r"[^\w ,/()'-]", "", _ptext(p.get("name") or "Icon"))[:60] or "Icon"
        else:
            path = _sym_path(key)
            if not path:
                raise ValueError("No such symbol.")
            art, w, name = f'<path transform="translate(-12 -12)" d="{path}" fill="{fill}" fill-rule="evenodd"/>', 24, PX_SYM_NAMES.get(key, key)
        flip = " scale(-1 1)" if p.get("flip") else ""
        return (f'<g transform="translate({x:g} {y:g}) scale({s / 24:.3f}){flip}" data-sym="{key}" data-symname="{html.escape(name)}" data-symw="{w:g}"{extra}>'
                f'{art}</g>')
    if kind == "picture":
        src = str(p.get("src") or "")
        if not re.fullmatch(r"data:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+", src) or len(src) > PX_PIC_MAX:
            raise ValueError(f"A picture is a JPEG, PNG or WebP under {PX_PIC_MAX // 1_000_000} MB.")
        credit = _ptext(p.get("credit") or "").strip()[:160]
        if not credit:
            raise ValueError("Say whose picture it is: every picture in the book carries its credit.")
        lic = str(p.get("lic") or "news")
        lic_txt = PX_PIC_LIC.get(lic) or EP_PIC_LIC.get(lic) or EP_PIC_LIC["news"]
        cs = max(PX_MIN_FONT, 11)
        return (f'<g><image class="pic" href="{src}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid slice" '
                f'data-pic-credit="{html.escape(credit)}" data-pic-src="{html.escape(_ptext(p.get("source") or credit)[:300])}" data-pic-lic="{html.escape(lic_txt)}"/>'
                f'<text x="{x}" y="{y + h + cs + 3}" font-size="{cs}" font-weight="600" fill="{EP_MUTED}" font-family="{EP_GN}">{html.escape("Picture: " + credit)}</text></g>')
    raise ValueError("No such shape.")


def arrow_markup(p):
    """An arrow from checked numbers: its type, line, heads, weight and colour, its start (x, y), end (x2, y2) and bend
    (cx, cy; worked out when not given), and on a map its ends' latitude and longitude (ll) and the map's number."""
    kind, style, heads = str(p.get("type") or "straight"), str(p.get("style") or "solid"), str(p.get("heads") or "end")
    if kind not in PX_ARROW_TYPES or style not in PX_ARROW_STYLES or heads not in PX_ARROW_HEADS:
        raise ValueError("No such arrow.")
    a = (_pnum(p.get("x", 100), -EP_W, EP_W * 2, "x"), _pnum(p.get("y", 100), -EP_H, EP_H * 2, "y"))
    b = (_pnum(p.get("x2", a[0] + 160), -EP_W, EP_W * 2, "x2"), _pnum(p.get("y2", a[1]), -EP_H, EP_H * 2, "y2"))
    if math.hypot(b[0] - a[0], b[1] - a[1]) < 8:
        b = (a[0] + 120, a[1])
    if p.get("cx") is not None and p.get("cy") is not None:
        c = (_pnum(p["cx"], -EP_W, EP_W * 2, "bend"), _pnum(p["cy"], -EP_H * 2, EP_H * 2, "bend"))
    else:
        c = arrow_default_bend(kind, a, b)
    sw = _pnum(p.get("sw", 3), 1, 20, "weight")
    col = _colour(p.get("stroke") or p.get("fill"), EP_ACC)
    extra = ""
    ll = p.get("ll")
    if isinstance(ll, (list, tuple)) and len(ll) == 4 and p.get("map") is not None:
        vals = [_pnum(ll[0], -90, 90, "lat"), _pnum(ll[1], -180, 360, "lon"), _pnum(ll[2], -90, 90, "lat"), _pnum(ll[3], -180, 360, "lon")]
        extra = f' data-ll="{",".join(f"{v:g}" for v in vals)}" data-map="{int(p["map"])}"'
    pts = " ".join(f"{v:g}" for v in (*a, *b, round(c[0], 1), round(c[1], 1)))
    return (f'<g data-arrow="{kind}" data-style="{style}" data-heads="{heads}" data-sw="{sw:g}" data-col="{col}" data-pts="{pts}"{extra}>'
            f'{arrow_drawing(kind, style, heads, sw, col, a, b, c)}</g>')


def arrow_params(st):
    """What an arrow on the page was drawn from, read from its group's start tag."""
    def at(k):
        m = re.search(rf'\s{k}="([^"]*)"', st)
        return m.group(1) if m else None
    pts = [float(v) for v in (at("data-pts") or "").split()]
    if len(pts) != 6:
        raise ValueError("That is not an arrow the editor drew.")
    p = {"type": at("data-arrow"), "style": at("data-style"), "heads": at("data-heads"), "sw": at("data-sw"), "stroke": at("data-col"),
         "x": pts[0], "y": pts[1], "x2": pts[2], "y2": pts[3], "cx": pts[4], "cy": pts[5]}
    if at("data-ll"):
        p["ll"], p["map"] = [float(v) for v in at("data-ll").split(",")], int(at("data-map") or 0)
    return p


PX_ARROW_KEYS = ("type", "style", "heads", "sw", "stroke", "x", "y", "x2", "y2", "cx", "cy", "ll", "map")


def op_arrow(svg, el, p):
    """An arrow drawn again where it is, from its own numbers with the editor's changes over them (new ends, a new bend,
    another type, line, heads, weight or colour). Moving its ends drops any move or resize laid over it."""
    st = _start_tag(svg, el).group(0)
    if "data-arrow=" not in st:
        raise ValueError("Pick an arrow.")
    q = arrow_params(st)
    q.update({k: v for k, v in (p or {}).items() if k in PX_ARROW_KEYS and v is not None})
    if (p or {}).get("type") and p.get("type") != arrow_params(st)["type"] and not ({"cx", "cy"} & set(p)):
        q.pop("cx", None)
        q.pop("cy", None)
    s, e = el_span(svg, el)
    n0 = _max_pq(svg)
    return _stamp(svg[:s] + arrow_markup(q) + svg[e:], n0)


def op_insert(svg, kind, p, parent=None):
    if len(svg) > PX_MAX_OPS_SVG:
        raise ValueError("This page holds too much to add more.")
    mk = shape_markup(kind, p or {})
    if parent:
        s, e = el_span(svg, parent)
        k = svg.rfind("</", s, e)
        at = k if k > s else _root_end(svg)
    else:
        at = _root_end(svg)
    n0 = _max_pq(svg)
    return _stamp(svg[:at] + mk + svg[at:], n0)


PX_ARROW_NAMES = {"straight": "Movement", "curved": "Movement", "zigzag": "Route", "arc": "Missile flight", "advance": "Advance"}


def _sym_art(svg, m):
    """(drawing, name, width) of a placed symbol, for its row in the page's key: what the page draws, its colour kept."""
    st = m.group(0)
    k = m.group(2)
    name = html.unescape((re.search(r'data-symname="([^"]*)"', st) or [None, PX_SYM_NAMES.get(k, k)])[1])
    w = float((re.search(r'data-symw="([\d.]+)"', st) or [None, "24"])[1])
    pq = re.search(r'data-pq="(\d+)"', st)
    inner = ""
    if pq:
        try:
            s, e = el_span(svg, int(pq.group(1)))
            inner = svg[m.end():e - 4]
        except LookupError:
            pass
    if not inner:
        path = _sym_path(k)
        inner = f'<path transform="translate(-12 -12)" d="{path}" fill="{EP_INK}" fill-rule="evenodd"/>' if path else ""
    return re.sub(r'\sdata-pq="\d+"', "", inner), name, min(w, 60)


def sym_key(svg):
    """The page's key for the symbols an editor placed: one row for each kind in view, drawn again after every edit so it
    always says what the page shows. It keeps the place it was moved to; with no symbol left it goes."""
    used, art = [], {}
    for m in re.finditer(r'<g\b([^>]*)\sdata-sym="([\w-]+)"([^>]*)>', svg):
        if 'display="none"' in m.group(1) + m.group(3) or m.group(2) in used:
            continue
        used.append(m.group(2))
        art[m.group(2)] = _sym_art(svg, m)
    # arrows, one row for each kind and colour: a short one drawn as the page draws it
    for m in re.finditer(r'<g\b[^>]*\sdata-arrow="(\w+)"[^>]*>', svg):
        st = m.group(0)
        if 'display="none"' in st:
            continue
        col = (re.search(r'data-col="([^"]*)"', st) or [None, EP_ACC])[1]
        style = (re.search(r'data-style="(\w+)"', st) or [None, "solid"])[1]
        k = f"arrow-{m.group(1)}-{col}"
        if k in used:
            continue
        used.append(k)
        kind = m.group(1)
        a_, b_ = ((-22, 8), (22, 8)) if kind != "arc" else ((-22, 10), (22, 10))
        art[k] = (arrow_drawing(kind, style, "end", 2.2 if kind != "advance" else 1, col, a_, b_, arrow_default_bend(kind, a_, b_)), PX_ARROW_NAMES.get(kind, "Arrow"), 54)
    km = re.search(rf'<g\b[^>]*{PX_KEY_TAG}[^>]*>', svg)
    if km:
        s = km.start()
        el = re.search(r'data-pq="(\d+)"', km.group(0))
        try:
            s, e = el_span(svg, int(el.group(1))) if el else (s, svg.find("</g>", km.end()) + 4)
        except LookupError:
            s, e = s, svg.find("</g>", km.end()) + 4
        head = km.group(0)
        svg = svg[:s] + svg[e:]
    else:
        head = f'<g {PX_KEY_TAG} transform="translate(36 {EP_H - 120 - 0})">'
    if not used:
        return svg
    rows = []
    for i, k in enumerate(used[:8]):
        x = (i % 4) * 200
        y = (i // 4) * 30
        inner, name, w = art[k]
        k_ = 20 / 24
        lx = x + w * k_ + 8
        rows.append(f'<g transform="translate({x + w * k_ / 2:.1f} {y + 11}) scale({k_:.3f})" pointer-events="none">{inner}</g>'
                    f'<text x="{lx:.1f}" y="{y + 16}" font-size="13" font-weight="600" fill="{EP_INK}" font-family="{EP_GN}" pointer-events="none">{html.escape(name[:24])}</text>')
    h = 30 * ((len(used[:8]) + 3) // 4)
    body = f'<rect x="-8" y="-8" width="{min(4, len(used)) * 200 + 8}" height="{h + 8}" fill="#FFFFFF" opacity=".9" pointer-events="none"/>' + "".join(rows)
    head = re.sub(r'\sdata-pq="\d+"', "", head)
    at = _root_end(svg)
    n0 = _max_pq(svg)
    svg, _ = _stamp(svg[:at] + head + body + "</g>" + svg[at:], n0)
    return svg


# ---------------------------------------------------------------- a page's map, drawn again
def _attr_f(st, name):
    m = re.search(rf'\s{re.escape(name)}="(-?[\d.]+)', st)
    return float(m.group(1)) if m else None


def _pnear(a, b, tol=0.6):
    return a is not None and abs(a - b) <= tol


def map_redraw(svg, mi, bounds=None, frame=None, layers=None):
    """The page's map number mi drawn again with new bounds (pan and zoom), a new frame (moved or resized) and its
    layers on or off (shading, towns, the front line). Every mark the page placed on the map through its projection
    follows to where the new map puts its place; a mark the new bounds leave out is hidden, never deleted. The page's
    machine-readable copy says the new bounds, frame and projection, and where each point now is."""
    from piquet.graphics import gfx_map  # imported when called: defined in a sibling module
    from piquet.prosemr import mr_read_meta, mr_with_meta, mr_eq_proj  # imported when called
    meta = mr_read_meta(svg) or {}
    maps = meta.get("maps") or []
    if not (0 <= int(mi) < len(maps)):
        raise LookupError("No such map on this page.")
    m = maps[int(mi)]
    fx, fy, fw, fh = m["frame"]
    lon0, lat0, lon1, lat1 = m["bounds"]
    nb = [_pnum(v, -360, 360, "bounds") for v in (bounds or m["bounds"])]
    if not (nb[0] < nb[2] and nb[1] < nb[3]) or nb[2] - nb[0] < 0.05 or nb[3] - nb[1] < 0.05:
        raise ValueError("The map's bounds must run west to east and south to north, and be wider than a few kilometres.")
    nb[1], nb[3] = max(-85, nb[1]), min(85, nb[3])
    nf = [_pnum(v, 0, EP_W if i % 2 == 0 else EP_H, "frame") for i, v in enumerate(frame or m["frame"])]
    if nf[2] < 60 or nf[3] < 60:
        raise ValueError("A map frame needs at least 60 by 60.")
    nf[2], nf[3] = min(nf[2], EP_W - nf[0]), min(nf[3], EP_H - nf[1])
    draw = dict(m.get("draw") or {"shade": [], "front": False, "towns": True})
    lay = layers or {}
    for k in ("towns", "front"):
        if k in lay:
            draw[k] = bool(lay[k])
    shade_on = lay.get("shade", draw.get("shade_on", True))
    draw["shade_on"] = bool(shade_on)
    # the sea panel, the base map's group after it, and the frame's outline
    sea = None
    for t in re.finditer(r"<rect\b[^>]*>", svg):
        st = t.group(0)
        if _pnear(_attr_f(st, "x"), fx) and _pnear(_attr_f(st, "y"), fy) and _pnear(_attr_f(st, "width"), fw) and _pnear(_attr_f(st, "height"), fh) \
                and 'fill="none"' not in st:
            sea = t
            break
    if not sea:
        raise ValueError("This page's map panel could not be found to draw it again.")
    g = re.compile(r"\s*<g\b[^>]*>").match(svg, sea.end())
    if not g:
        raise ValueError("This page's base map could not be found to draw it again.")
    gel = re.search(r'data-pq="(\d+)"', g.group(0))
    gs, ge = el_span(svg, int(gel.group(1))) if gel else (None, None)
    if gs is None:
        raise ValueError("This page's base map could not be found to draw it again.")
    doc = {"map": {"box": nb, "shade": draw.get("shade") if shade_on else [], "front": draw.get("front"), "towns": draw.get("towns", True), "marks": 85}}
    if draw.get("names_px"):                    # an encounter map keeps its larger names and its sea lanes
        from piquet.briefs import WATERS_SEA_LANES  # imported when called: defined in a sibling module
        doc["map"].update(names_px=draw["names_px"], waters=WATERS_SEA_LANES if draw.get("sea_lanes") else ())
    inner, _proj, b = gfx_map(doc, EP_T, nf[0], nf[1], nf[2], nf[3], [])
    vm = re.search(r'viewBox="0 0 520 ([\d.]+)"', inner)
    vbh = float(vm.group(1)) if vm else nf[3] * 520 / nf[2]
    params, proj = mr_eq_proj(tuple(nf), b, vbh)
    gtag = re.sub(r'\sdata-pq="\d+"', "", g.group(0).strip())
    new_sea = sea.group(0)
    for k_, v_ in (("x", nf[0]), ("y", nf[1]), ("width", nf[2]), ("height", nf[3])):
        new_sea = re.sub(rf'(\s{k_}=")[^"]*(")', lambda mm: mm.group(1) + f"{v_:g}" + mm.group(2), new_sea, count=1)
    out = svg[:sea.start()] + new_sea + svg[sea.end():gs] + gtag + inner + "</g>" + svg[ge:]
    # the outline: the unfilled rect on the old frame
    def outline(mm):
        st = mm.group(0)
        if 'fill="none"' in st and _pnear(_attr_f(st, "x"), fx) and _pnear(_attr_f(st, "y"), fy) and _pnear(_attr_f(st, "width"), fw) and _pnear(_attr_f(st, "height"), fh):
            for k_, v_ in (("x", nf[0]), ("y", nf[1]), ("width", nf[2]), ("height", nf[3])):
                st = re.sub(rf'(\s{k_}=")[^"]*(")', lambda m2: m2.group(1) + f"{v_:g}" + m2.group(2), st, count=1)
        return st
    out = re.sub(r"<rect\b[^>]*>", outline, out)
    # every mark on a point the map placed, and every symbol an editor placed on it, moved to the new projection

    def where(lat, lon):
        px, py = proj(lat, lon)
        inside = nf[0] <= px <= nf[0] + nf[2] and nf[1] <= py <= nf[1] + nf[3]
        return px, py, inside
    pts_new, hidden = [], list(m.get("hidden") or [])
    for p in m.get("points") or []:
        if len(p) < 4:
            continue
        px, py, inside = where(p[0], p[1])
        for t in list(re.finditer(r"<(circle|ellipse)\b[^>]*>", out)):
            st = t.group(0)
            if _pnear(_attr_f(st, "cx"), p[2], MAP_PT_TOL) and _pnear(_attr_f(st, "cy"), p[3], MAP_PT_TOL):
                ns = re.sub(r'(\scx=")[^"]*(")', lambda mm: mm.group(1) + f"{px:.1f}" + mm.group(2), st, count=1)
                ns = re.sub(r'(\scy=")[^"]*(")', lambda mm: mm.group(1) + f"{py:.1f}" + mm.group(2), ns, count=1)
                if not inside:
                    ns = re.sub(r'\sdisplay="[^"]*"', "", ns)
                    ns = re.sub(r"(/?>)$", lambda mm: ' display="none"' + mm.group(1), ns, count=1)
                out = out[:t.start()] + ns + out[t.end():]
                break
        if inside:
            pts_new.append([p[0], p[1], round(px, 1), round(py, 1)])
        else:
            hidden.append({"point": p, "reason": "outside the new bounds"})
    for t in list(re.finditer(rf'<g\b[^>]*\sdata-map="{int(mi)}"[^>]*>', out)):
        st = t.group(0)
        la, lo = _attr_f(st, "data-lat"), _attr_f(st, "data-lon")
        if la is None or lo is None:
            continue
        px, py, inside = where(la, lo)
        tr = re.search(r'\stransform="translate\((-?[\d.]+)[ ,]+(-?[\d.]+)\)(.*?)"', st)
        if not tr:
            continue
        ns = st.replace(tr.group(0), f' transform="translate({px:.1f} {py:.1f}){tr.group(3)}"')
        ns = re.sub(r'\sdisplay="[^"]*"', "", ns)
        if not inside:
            ns = ns[:-1] + ' display="none">'
        out = out[:t.start()] + ns + out[t.end():]
    # an arrow drawn on the map: its ends back on their places, its bend kept to the same side and in proportion
    for t in list(re.finditer(rf'<g\b[^>]*\sdata-arrow="[^"]*"[^>]*\sdata-map="{int(mi)}"[^>]*>', out))[::-1]:
        try:
            q = arrow_params(t.group(0))
            la, lo, la2, lo2 = q["ll"]
            ax, ay, _i1 = where(la, lo)
            bx, by, _i2 = where(la2, lo2)
            L0 = math.hypot(q["x2"] - q["x"], q["y2"] - q["y"]) or 1
            k_ = math.hypot(bx - ax, by - ay) / L0
            mx0, my0 = (q["x"] + q["x2"]) / 2, (q["y"] + q["y2"]) / 2
            q.update(x=ax, y=ay, x2=bx, y2=by, cx=(ax + bx) / 2 + (q["cx"] - mx0) * k_, cy=(ay + by) / 2 + (q["cy"] - my0) * k_)
            pq = re.search(r'data-pq="(\d+)"', t.group(0))
            s_, e_ = el_span(out, int(pq.group(1))) if pq else (t.start(), out.find("</g>", t.end()) + 4)
            out = out[:s_] + arrow_markup(q) + out[e_:]
        except (ValueError, LookupError, KeyError):
            continue
    m.update(frame=[round(v, 1) for v in nf], bounds=[round(v, 4) for v in b], projection=params, points=pts_new, hidden=hidden, draw=draw,
             redrawn={"was_bounds": [lon0, lat0, lon1, lat1], "was_frame": [fx, fy, fw, fh], "at": time.time()})
    out = mr_with_meta(out, meta)
    return pq_stamp(out)


def map_point_add(svg, mi, el):
    """An editor's symbol placed on map mi becomes one of the map's points (the GeoJSON names it)."""
    from piquet.prosemr import mr_read_meta, mr_with_meta  # imported when called
    meta = mr_read_meta(svg) or {}
    maps = meta.get("maps") or []
    if not (0 <= int(mi) < len(maps)):
        return svg
    st = _start_tag(svg, el).group(0)
    la, lo = _attr_f(st, "data-lat"), _attr_f(st, "data-lon")
    tr = re.search(r'translate\((-?[\d.]+)[ ,]+(-?[\d.]+)\)', st)
    if la is None or lo is None or not tr:
        return svg
    maps[int(mi)].setdefault("added", []).append({"el": int(el), "lat": la, "lon": lo, "sym": (re.search(r'data-sym="([\w-]+)"', st) or [None, ""])[1]})
    maps[int(mi)].setdefault("points", []).append([la, lo, float(tr.group(1)), float(tr.group(2))])
    return mr_with_meta(svg, meta)


def map_sym_sync(svg, el):
    """An editor's symbol on a map moved (its transform changed): its latitude and longitude, and the map's point for
    it, follow to where it now stands, so the GeoJSON and a later redraw of the map put it there."""
    from piquet.prosemr import mr_read_meta, mr_with_meta, mr_unproject  # imported when called
    m = _start_tag(svg, el)
    st = m.group(0)
    mi = re.search(r'\sdata-map="(\d+)"', st)
    tr = re.search(r'transform="translate\((-?[\d.]+)[ ,]+(-?[\d.]+)\)', st)
    if not mi or not tr:
        return svg
    meta = mr_read_meta(svg) or {}
    maps = meta.get("maps") or []
    k = int(mi.group(1))
    if not (0 <= k < len(maps)):
        return svg
    px, py = float(tr.group(1)), float(tr.group(2))
    lat, lon = mr_unproject(maps[k]["projection"], px, py)
    ns = re.sub(r'(\sdata-lat=")[^"]*(")', lambda q: q.group(1) + f"{lat:.4f}" + q.group(2), st, count=1)
    ns = re.sub(r'(\sdata-lon=")[^"]*(")', lambda q: q.group(1) + f"{lon:.4f}" + q.group(2), ns, count=1)
    old = (_attr_f(st, "data-lat"), _attr_f(st, "data-lon"))
    svg = svg[:m.start()] + ns + svg[m.end():]
    for a_ in maps[k].get("added") or []:
        if a_.get("el") == int(el):
            a_.update(lat=round(lat, 4), lon=round(lon, 4))
    pts = maps[k].get("points") or []
    for i, p in enumerate(pts):
        if len(p) >= 2 and _pnear(p[0], old[0] or 0, 1e-3) and _pnear(p[1], old[1] or 0, 1e-3):
            pts[i] = [round(lat, 4), round(lon, 4), round(px, 1), round(py, 1)]
            break
    return mr_with_meta(svg, meta)


def map_lat_lon(svg, mi, px, py):
    from piquet.prosemr import mr_read_meta, mr_unproject  # imported when called
    maps = (mr_read_meta(svg) or {}).get("maps") or []
    if not (0 <= int(mi) < len(maps)):
        raise LookupError("No such map on this page.")
    return mr_unproject(maps[int(mi)]["projection"], float(px), float(py))


# ---------------------------------------------------------------- new pages
def _page_frame(title, sub=""):
    o = [ep_svg_open(EP_GN), f'<rect width="{EP_W}" height="{EP_H}" fill="#FFFFFF"/>',
         f'<rect x="36" y="14" width="31" height="24" rx="3" fill="{EP_NAVY}"/>',
         ep_tx(51.5, 31, "0", 13, 800, "#FFFFFF", "middle", EP_GN, extra='data-pno="1"', check=False),
         f'<text x="78" y="31" font-size="12" font-family="{EP_GN}" font-weight="800" fill="{EP_NAVY}" letter-spacing="1.2">{EP_BOOK}</text>',
         f'<line x1="36" y1="46" x2="{EP_W - 36}" y2="46" stroke="{EP_ACC}" stroke-width="2"/>',
         ep_tx(36, 104, title or "New page", 40, 800, EP_INK, font=EP_HF, check=False)]
    if sub:
        o.append(ep_tx(36, 140, sub, 18, 400, EP_MUTED, font=EP_GN, check=False))
    return o


def _page_foot():
    return (f'<line x1="36" y1="{EP_H - 64}" x2="{EP_W - 36}" y2="{EP_H - 64}" stroke="#C9C2B4" stroke-width="1"/>'
            + ep_tx(36, EP_H - 44, "Sources: add each figure's source", 12, 400, EP_MUTED, font=EP_GN, check=False)
            + ep_tx(36, EP_H - 14, GFX_DISCLAIMER, 12, 700, EP_INK, font=EP_GN, check=False))


def blank_page(kind, title="", box=None):
    """A blank grid to build a page on: its frame, head and foot, and the boxes its kind lays out (a map drawn from
    Piquet's base map over the bounds given, or the world)."""
    from piquet.prosemr import MapLog, mr_with_meta  # imported when called
    if kind not in dict(PX_BLANKS):
        raise ValueError("No such blank page.")
    o = _page_frame(title or dict(PX_BLANKS)[kind])
    MapLog.reset()
    top, bot = 170, EP_H - 90
    if kind in ("map", "maptime"):
        h = (bot - top) if kind == "map" else 640
        bx = tuple(box) if box else (-25.0, 25.0, 60.0, 72.0)
        mk, _proj, _b = ep_map(bx, 36, top, EP_W - 72, h, towns=True)
        o.append(mk)
        if kind == "maptime":
            y = top + h + 30
            o.append(f'<line x1="60" y1="{y + 60}" x2="{EP_W - 60}" y2="{y + 60}" stroke="{EP_INK}" stroke-width="3"/>')
            for i in range(6):
                x = 60 + i * (EP_W - 120) / 5
                o.append(f'<circle cx="{x:.1f}" cy="{y + 60}" r="7" fill="{EP_ACC}"/>')
                o.append(ep_tx(x, y + 96, f"Date {i + 1}", 13, 600, EP_INK, "middle", EP_GN, check=False))
    elif kind == "big":
        for i in range(3):
            y = top + 30 + i * 280
            o.append(f'<rect x="36" y="{y}" width="{EP_W - 72}" height="240" rx="8" fill="{EP_CARD}"/>')
            o.append(ep_tx(64, y + 50, "LABEL", 16, 800, EP_INK, font=EP_HF, check=False))
            o.append(ep_tx(64, y + 170, "0", 96, 800, EP_ALERT, font=EP_HF, check=False))
    elif kind == "chart":
        for i in range(6):
            y = top + 40 + i * 120
            o.append(ep_tx(36, y + 40, f"Bar {i + 1}", 16, 700, EP_INK, font=EP_GN, check=False))
            o.append(f'<rect x="220" y="{y + 16}" width="{520 - i * 60}" height="40" fill="{EP_NAVY}"/>')
            o.append(ep_tx(220 + 520 - i * 60 + 10, y + 46, str(100 - i * 12), 18, 800, EP_INK, font=EP_GN, check=False))
    elif kind == "cols":
        cw = (EP_W - 72 - 40) / 2
        for c in range(2):
            x = 36 + c * (cw + 40)
            o.append(f'<rect x="{x:.1f}" y="{top}" width="{cw:.1f}" height="{bot - top - 20}" fill="{EP_CARD}"/>')
            o.append(ep_tx(x + 16, top + 40, "Text", 16, 400, EP_INK, font=EP_GN, check=False))
    o.append(_page_foot())
    o.append("</svg>")
    svg = "".join(o)
    snap = MapLog.snapshot()
    if snap:
        svg = mr_with_meta(svg, {"layout": f"blank:{kind}", "maps": snap, "sources": []})
    return pq_stamp(svg)


def template_page(owner, key, lid):
    """A page of any PROSE layout, drawn now from the newest edition held for a theater, command or group:
    (svg, title). LookupError when none is held, ValueError when the layout has no data in it."""
    from piquet.encyclopedia import enc_list, enc_get  # imported when called: defined in a sibling module
    from piquet.prosemr import MapLog, mr_with_meta  # imported when called
    opts = {o[0]: o for o in EP_SETS.get(key) or []}
    if lid not in opts:
        raise LookupError("No such layout.")
    eds = enc_list(owner)
    if not eds:
        raise LookupError("No edition is held for that theater, command or group yet: build it on the Encyclopedia page first.")
    ed = enc_get(owner, eds[0]["id"])
    D = EncData(ed)
    _Ck.boxes, _Ck.pics, _Ck.ids, _Ck.pre = [], [], 0, f"px{key}"
    MapLog.reset()
    try:
        svg, src = opts[lid][2](D, 0)
    except EncSkip as e:
        raise ValueError(f"{opts[lid][1]} has nothing to show from {ed.get('name') or owner}'s newest edition: {e}")
    snap = MapLog.snapshot()
    svg = mr_with_meta(ep_declutter(svg, {"maps": snap}), {"layout": lid, "maps": snap, "from": {"owner": owner, "edition": ed["id"]},
                                                          "sources": [{"figure": a, "value": b, "source": c, "url": u} for a, b, c, u in src]})
    title = next((p.get("title") for p in ed.get("pages") or [] if p.get("key") == key), key)
    return pq_stamp(svg), f"{title} ({ed.get('name') or owner})"


def studio_catalog():
    """What the editor can add: each layout set with its layouts, the theaters, commands and groups to fill them
    from, the blank grids, the shapes, the symbols and the book's colours."""
    from piquet.encscopes import sc_owners  # imported when called: defined in a sibling module
    from piquet.encyclopedia import ENC_PAGES  # imported when called
    from piquet.warroom import theaters_all  # imported when called: defined in a sibling module
    names = dict(ENC_PAGES)
    owners = [{"id": t["id"], "name": t.get("name") or t["id"], "kind": "theater"} for t in theaters_all()]
    try:
        owners += [{"id": o[0], "name": o[1], "kind": o[2]} for o in sc_owners()]
    except Exception:
        pass
    return {"layouts": [{"key": k, "title": names.get(k, k), "layouts": [{"id": o[0], "name": o[1]} for o in v]} for k, v in EP_SETS.items()],
            "owners": owners, "blanks": [{"id": k, "name": n} for k, n in PX_BLANKS], "shapes": [{"id": k, "name": n} for k, n in PX_SHAPES],
            "symbols": [{"id": k, "name": PX_SYM_NAMES.get(k, k), "d": _sym_path(k)} for k in list(GFX_PICTS) + list(EP_EXTRA_PICTS)],
            "silhouettes": sil_catalog(),
            "palette": [{"name": n, "hex": h} for n, h in PX_PALETTE], "min_font": PX_MIN_FONT, "page": {"w": EP_W, "h": EP_H}}


# ---------------------------------------------------------------- the page marks for figures without a source
PX_UNSOURCED_MARK = "DRAFT · FIGURE WITHOUT A SOURCE"


def unsourced_mark(svg):
    cx, cy = EP_W // 2, EP_H // 2
    mark = (f'<text x="{cx}" y="{cy}" transform="rotate(-35 {cx} {cy})" text-anchor="middle" dominant-baseline="middle" font-family="{EP_HF}" '
            f'font-size="64" font-weight="800" letter-spacing="6" fill="#B3121F" fill-opacity="0.22" stroke="#B3121F" stroke-opacity="0.4" '
            f'stroke-width="1.5" pointer-events="none" data-role="watermark">{PX_UNSOURCED_MARK}</text>')
    k = _root_end(svg)
    return svg[:k] + mark + svg[k:]


def override_note(svg, who, reason):
    """The editor's release of a figure without a source, printed on the page it is on (as the PIQB override is)."""
    t = f"Editor's figure without a source on this page, released by {who}: {reason}"
    g, _ = ep_fit(36, EP_H - 92, EP_W - 72, 24, t, 11, 700, EP_ALERT, maxlines=2, font=EP_GN)
    k = _root_end(svg)
    return svg[:k] + f'<g data-pxmark="1" data-role="foot">{g}</g>' + svg[k:]


# ---------------------------------------------------------------- applying the patch layer
PX_PAGE_OPS = ("page-insert", "page-delete", "page-move", "page-dup")
PX_EL_OPS = ("delete", "dup", "order", "insert", "map", "arrow", "draft-override")


def apply_edits(pages, edits, element_apply, map_sync, claim_meta):
    """The pages with every edit applied in order: property edits (element_apply, then map_sync for map marks),
    the operations here, and the page operations. Each page keeps its key (its number in the build, or the number
    an inserted page was given), so an edit always names the page it was made on, wherever the page has moved."""
    out = [dict(p, key=int(p.get("key") or p["no"])) for p in pages]
    by_key = {p["key"]: p for p in out}
    claims, unsourced, released = {}, {}, {}
    for x in edits:
        op = x.get("op") or "prop"
        try:
            if op in PX_PAGE_OPS:
                _page_op(out, by_key, x)
                continue
            p = by_key.get(int(x["page"]))
            if not p or p not in out:
                continue
            svg = p["svg"]
            if op == "prop":
                was = svg
                svg = map_sync(was, element_apply(svg, x["el"], x["prop"], x["new"]), x)
                if x["prop"] == "transform" and 'data-map="' in svg:
                    svg = map_sym_sync(svg, x["el"])
                for c in x.get("claims") or []:
                    claims.setdefault(p["key"], {})[c["id"]] = c
                    if c.get("unsourced"):
                        unsourced.setdefault(p["key"], {})[c["id"]] = c.get("at")
                    else:
                        unsourced.get(p["key"], {}).pop(c["id"], None)
            elif op == "delete":
                svg = op_delete(svg, x["el"])
            elif op == "dup":
                svg, _ = op_dup(svg, x["el"], x.get("dx", 12), x.get("dy", 12))
            elif op == "order":
                svg = op_order(svg, x["el"], x["to"])
            elif op == "insert":
                svg, made = op_insert(svg, x["kind"], x.get("p") or {}, x.get("parent"))
                if (x.get("p") or {}).get("lat") is not None and made:
                    svg = map_point_add(svg, (x.get("p") or {}).get("map") or 0, made[0])
            elif op == "map":
                svg = map_redraw(svg, x.get("map") or 0, x.get("bounds"), x.get("frame"), x.get("layers"))
            elif op == "arrow":
                svg, _ = op_arrow(svg, x["el"], x.get("p") or {})
            elif op == "draft-override":
                released[p["key"]] = (dict(unsourced.get(p["key"], {})), x)
            p["svg"] = svg
        except (LookupError, ValueError) as e:
            # an edit that no longer applies (its element gone with an earlier one taken back) is skipped, said in the log
            log(f"PROSE editor: edit {op} on p. {x.get('page')} skipped: {e}")
    for p in out:
        svg = p["svg"]
        if 'data-sym="' in svg or 'data-arrow="' in svg or PX_KEY_TAG in svg:
            svg = sym_key(svg)
        if p["key"] in claims:
            svg = claim_meta(svg, claims[p["key"]])
        left = unsourced.get(p["key"], {})
        rel = released.get(p["key"])
        # a release covers the changes it was given for: the same figure changed again without a source is marked again
        if left and not (rel and all(rel[0].get(k) == v for k, v in left.items())):
            svg = unsourced_mark(svg)
        elif left and rel:
            svg = override_note(svg, (rel[1].get("who") or {}).get("name") or "the editor", rel[1].get("reason") or "")
        p["svg"] = svg
        p["unsourced"] = sorted(left)
    return out


def _page_op(out, by_key, x):
    op = x["op"]
    if op == "page-insert" or op == "page-dup":
        key = int(x["key"])
        if key in by_key:
            raise ValueError("That page number is taken.")
        if op == "page-dup":
            src = by_key.get(int(x["from"]))
            if not src or src not in out:
                raise LookupError("No such page to copy.")
            new = dict(src, key=key, no=key, sid=f"px:{key}", title=(src.get("title") or "") + " (copy)", unsourced=[])
        else:
            new = {"key": key, "no": key, "sid": f"px:{key}", "title": x.get("title") or "New page", "kind": "page", "svg": x["svg"]}
        after = x.get("after")
        i = next((k + 1 for k, p in enumerate(out) if p["key"] == after), len(out)) if after is not None else len(out)
        out.insert(i, new)
        by_key[key] = new
    elif op == "page-delete":
        p = by_key.get(int(x["key"]))
        if p in out:
            if len(out) <= 1:
                raise ValueError("An issue keeps at least one page.")
            out.remove(p)
    elif op == "page-move":
        p = by_key.get(int(x["key"]))
        if p in out:
            out.remove(p)
            out.insert(max(0, min(int(x["to"]), len(out))), p)


# ---------------------------------------------------------------- an operation, checked and kept
PX_OVERRIDE_MIN = 10


# What an insert may carry: a shape's numbers, colours and words; a symbol's key, name, drawing (a NATO symbol's, checked
# by ms_clean) and facing; a picture's data and credit.
PX_INSERT_KEYS = ("x", "y", "w", "h", "x2", "y2", "r", "s", "sw", "fill", "stroke", "text", "size", "bold", "sym", "map", "name", "svg", "flip",
                  "src", "credit", "source", "lic", "type", "style", "heads", "cx", "cy")


def issue_op(bid, op, body, acc=None):
    """One PROSE Editor operation on the build's patch layer, tried on the page as it stands first so a bad one is
    refused with its reason, never kept. Returns the record (with the elements it made) and the edit count."""
    from piquet.proseissue import (editor_identity, _editable, draft_page_svg, pages_edited, edits_read, _edits_write, audit, build_move,
                                   DISP_TEXT_MAX, ST_DRAFT, ST_REVIEW, ST_READY, ST_CANDIDATE, ST_EDIT)  # imported when called
    if op == "session":
        from piquet.proseissue import issue_session  # imported when called
        return issue_session(bid, str((body or {}).get("act") or ""), acc)
    who = editor_identity(acc)
    st = _editable(bid, who)
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    rec = {"op": op, "who": signer, "at": time.time(), "build": bid}
    b = body or {}
    if op in PX_PAGE_OPS:
        pages, _, _ = pages_edited(bid)
        keys = [p["no"] for p in pages]
        if op in ("page-insert", "page-dup"):
            d0 = edits_read(bid)
            rec["key"] = max(keys + [int(x["key"]) for x in d0["edits"][:d0["at"]] if x.get("key") is not None] + [p["no"] for p in pages] + [0]) + 1
            rec["after"] = int(b["after"]) if b.get("after") not in (None, "") else (keys[-1] if keys else None)
            if op == "page-dup":
                rec["from"] = int(b.get("from") or 0)
                if rec["from"] not in keys:
                    raise LookupError("No such page to copy.")
            else:
                src = b.get("from") or {}
                kind = src.get("kind")
                if kind == "template":
                    rec["svg"], rec["title"] = template_page(str(src.get("owner") or ""), str(src.get("set") or ""), str(src.get("layout") or ""))
                    rec["from"] = {k: str(src.get(k) or "") for k in ("kind", "owner", "set", "layout")}
                elif kind == "blank":
                    title = _ptext(src.get("title") or "")[:120]
                    rec["svg"] = blank_page(str(src.get("grid") or "blank"), title)
                    rec["title"] = title or dict(PX_BLANKS).get(str(src.get("grid") or "blank"), "New page")
                    rec["from"] = {"kind": "blank", "grid": str(src.get("grid") or "blank")}
                else:
                    raise ValueError("Make the page from a layout or from a blank grid.")
        elif op == "page-delete":
            rec["key"] = int(b.get("key") or 0)
            if rec["key"] not in keys:
                raise LookupError("No such page.")
            if len(keys) <= 1:
                raise ValueError("An issue keeps at least one page.")
        else:
            rec["key"], rec["to"] = int(b.get("key") or 0), int(b.get("to") or 0)
            if rec["key"] not in keys:
                raise LookupError("No such page.")
        rec["page"] = rec["key"]
        apply_edits([dict(p, key=p["no"]) for p in pages], [rec], lambda *a: a[0], lambda a, b_, c: b_, lambda a, b_: a)
    else:
        page = int(b.get("page") or 0)
        svg = draft_page_svg(bid, page)
        rec["page"] = page
        if op in ("delete", "dup", "order"):
            rec["el"] = int(b.get("el") or 0)
            if op == "dup":
                rec["dx"], rec["dy"] = _pnum(b.get("dx", 12), -EP_W, EP_W, "dx"), _pnum(b.get("dy", 12), -EP_H, EP_H, "dy")
                _, rec["made"] = op_dup(svg, rec["el"], rec["dx"], rec["dy"])
            elif op == "order":
                rec["to"] = str(b.get("to") or "")
                op_order(svg, rec["el"], rec["to"])
            else:
                op_delete(svg, rec["el"])
        elif op == "insert":
            rec["kind"] = str(b.get("kind") or "")
            p = {k: v for k, v in (b.get("p") or {}).items() if k in PX_INSERT_KEYS}
            if (b.get("p") or {}).get("map") is not None and rec["kind"] == "symbol":
                lat, lon = map_lat_lon(svg, int(b["p"]["map"]), p.get("x", 0), p.get("y", 0))
                p.update(lat=round(lat, 4), lon=round(lon, 4), map=int(b["p"]["map"]))
            if (b.get("p") or {}).get("map") is not None and rec["kind"] == "arrow" and p.get("type"):
                mi = int(b["p"]["map"])
                la, lo = map_lat_lon(svg, mi, p.get("x", 0), p.get("y", 0))
                la2, lo2 = map_lat_lon(svg, mi, p.get("x2", 0), p.get("y2", 0))
                p.update(ll=[round(la, 4), round(lo, 4), round(la2, 4), round(lo2, 4)], map=mi)
            rec["p"] = p
            rec["parent"] = int(b["parent"]) if b.get("parent") else None
            _, rec["made"] = op_insert(svg, rec["kind"], p, rec["parent"])
        elif op == "arrow":
            rec["el"] = int(b.get("el") or 0)
            p = {k: v for k, v in (b.get("p") or {}).items() if k in PX_ARROW_KEYS and k not in ("ll", "map")}
            st_ = _start_tag(svg, rec["el"]).group(0)
            mm = re.search(r'\sdata-map="(\d+)"', st_)
            if mm and {"x", "y", "x2", "y2"} & set(p):
                # an arrow on a map: its moved ends keep their new places as latitude and longitude
                q = dict(arrow_params(st_), **p)
                mi = int(mm.group(1))
                la, lo = map_lat_lon(svg, mi, q["x"], q["y"])
                la2, lo2 = map_lat_lon(svg, mi, q["x2"], q["y2"])
                p.update(ll=[round(la, 4), round(lo, 4), round(la2, 4), round(lo2, 4)], map=mi)
            rec["p"] = p
            _, rec["made"] = op_arrow(svg, rec["el"], p)
        elif op == "map":
            rec["map"] = int(b.get("map") or 0)
            rec["bounds"] = [_pnum(v, -360, 360, "bounds") for v in b["bounds"]] if b.get("bounds") else None
            rec["frame"] = [_pnum(v, 0, EP_H, "frame") for v in b["frame"]] if b.get("frame") else None
            rec["layers"] = {k: bool(v) for k, v in (b.get("layers") or {}).items() if k in ("towns", "front", "shade")} or None
            map_redraw(svg, rec["map"], rec["bounds"], rec["frame"], rec["layers"])
        elif op == "draft-override":
            why = re.sub(r"\s+", " ", str(b.get("reason") or "")).strip()[:DISP_TEXT_MAX]
            if len(why) < PX_OVERRIDE_MIN:
                raise ValueError("Say why the figure goes out without a source, in a few words: it prints on the page.")
            pg = next((p for p in pages_edited(bid)[0] if p["no"] == page), None)
            if not pg or not pg.get("unsourced"):
                raise ValueError("This page prints no figure without a source.")
            rec["reason"] = why
        else:
            raise ValueError("No such operation.")
    d = edits_read(bid)
    d["edits"] = d["edits"][:d["at"]] + [rec]
    d["at"] = len(d["edits"])
    _edits_write(bid, d)
    audit(bid, "edit", signer, page=rec.get("page"), op=op)
    if st["status"] in (ST_DRAFT, ST_REVIEW, ST_READY, ST_CANDIDATE):
        build_move(bid, ST_EDIT, signer, assessed_status=st["status"])
    return {"edit": {k: v for k, v in rec.items() if k != "svg"}, "n": d["at"]}


def pages_numbered(pages):
    """The pages as printed: numbered 1, 2, 3 in their order, each page's number chip saying so."""
    out = []
    for i, p in enumerate(pages):
        svg = re.sub(r'(<text [^>]*data-pno="1"[^>]*>)(\d+)(</text>)', lambda m: f"{m.group(1)}{i + 1}{m.group(3)}", p["svg"], count=1)
        out.append(dict(p, no=i + 1, svg=svg))
    return out


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
