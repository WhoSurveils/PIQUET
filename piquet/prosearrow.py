"""The PROSE Editor's arrows: straight, curved, zigzag, the missile arc (the flight drawn above the map, its ground track
dashed under it, a launch mark at the start and a burst at the end) and the broad advance arrow; each solid, dashed or
dotted, with a head at the end, at both ends or none, in any weight and the book's colours.

An arrow on a page is one group holding its drawing and what it was drawn from (data-arrow and its points), so the
editor can move its ends or bend it and the server draws it again from those numbers. On a map its ends keep their
latitude and longitude (data-ll), and the map drawn again puts them back on their places."""
import math

PX_ARROW_TYPES = ("straight", "curved", "zigzag", "arc", "advance")
PX_ARROW_STYLES = ("solid", "dashed", "dotted")
PX_ARROW_HEADS = ("end", "both", "none")
ORANGE = "#E07F12"


def _q(a, c, b, t):
    return ((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1])


def _qd(a, c, b, t):
    return (2 * (1 - t) * (c[0] - a[0]) + 2 * t * (b[0] - c[0]), 2 * (1 - t) * (c[1] - a[1]) + 2 * t * (b[1] - c[1]))


def _f(v):
    return f"{v:.1f}"


def arrow_default_bend(kind, a, b):
    """Where the bend handle starts: the arc rises above the middle by half its length, a curve or an advance bows a
    quarter of its length to one side, a straight line or a zigzag has none (its middle)."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
    if kind == "arc":
        return (mx, my - .55 * L)
    if kind in ("curved", "advance"):
        nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        sgn = -1 if ny > 0 else 1
        return (mx + nx * .25 * L * sgn, my + ny * .25 * L * sgn)
    return (mx, my)


def _head(p, d, s, col):
    L = math.hypot(*d) or 1
    ux, uy = d[0] / L, d[1] / L
    bx, by = p[0] - ux * s, p[1] - uy * s
    return (f'<polygon points="{_f(p[0])},{_f(p[1])} {_f(bx - uy * s * .55)},{_f(by + ux * s * .55)} {_f(bx + uy * s * .55)},{_f(by - ux * s * .55)}" '
            f'fill="{col}"/>')


def _star(n, ro, ri, cx, cy):
    return " ".join(f"{cx + (ri if i % 2 else ro) * math.cos(math.pi * i / n - math.pi / 2):.1f},{cy + (ri if i % 2 else ro) * math.sin(math.pi * i / n - math.pi / 2):.1f}"
                    for i in range(n * 2))


def arrow_drawing(kind, style, heads, sw, col, a, b, c):
    """The arrow's drawing in page units."""
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
    dash = (f' stroke-dasharray="{_f(sw * 3)} {_f(sw * 2)}"' if style == "dashed" else
            f' stroke-dasharray="0.1 {_f(sw * 2.2)}" stroke-linecap="round"' if style == "dotted" else "")
    hs = 5 + sw * 2.2
    straightish = kind in ("straight", "zigzag")
    cc = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) if straightish else c
    if kind == "advance":
        w0 = 6 + sw * 2
        hw, hl = w0 * 2, w0 * 2.2
        tl = 1 - min(.45, hl / L)
        left, right = [], []
        for k in range(31):
            t = tl * k / 30
            p, d = _q(a, cc, b, t), _qd(a, cc, b, t)
            dl = math.hypot(*d) or 1
            ww = w0 * (1 - .35 * t)
            left.append(f"{_f(p[0] - d[1] / dl * ww)},{_f(p[1] + d[0] / dl * ww)}")
            right.insert(0, f"{_f(p[0] + d[1] / dl * ww)},{_f(p[1] - d[0] / dl * ww)}")
        pe, de = _q(a, cc, b, tl), _qd(a, cc, b, tl)
        dl = math.hypot(*de) or 1
        nx, ny = -de[1] / dl, de[0] / dl
        pts = left + [f"{_f(pe[0] + nx * hw * .7)},{_f(pe[1] + ny * hw * .7)}", f"{_f(b[0])},{_f(b[1])}", f"{_f(pe[0] - nx * hw * .7)},{_f(pe[1] - ny * hw * .7)}"] + right
        return (f'<polygon points="{" ".join(pts)}" fill="{col}" fill-opacity=".82" stroke="{col}" stroke-width="1.2"'
                + (' stroke-dasharray="4 3"' if style != "solid" else "") + "/>")
    t_end = 1 if heads == "none" or kind == "arc" else 1 - min(.3, hs * .8 / L)
    t_st = 1 - t_end if heads == "both" else 0
    if kind == "zigzag":
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        run = L * t_end
        n = max(2, int((run - hs) // 10))
        pts = [a]
        for k in range(1, n + 1):
            s = (run - hs * .6) * k / (n + 1)
            o = (1 if k % 2 else -1) * (4 + sw)
            pts.append((a[0] + ux * s - uy * o, a[1] + uy * s + ux * o))
        pts.append(_q(a, cc, b, t_end))
        line = "M" + " L".join(f"{_f(x)},{_f(y)}" for x, y in pts)
    else:
        s0, e0 = _q(a, cc, b, t_st), _q(a, cc, b, t_end)
        # the trimmed stretch of the same curve: its control point moved with the cut (de Casteljau)
        ctl = _sub_ctl(a, cc, b, t_st, t_end)
        line = f"M{_f(s0[0])},{_f(s0[1])} Q{_f(ctl[0])},{_f(ctl[1])} {_f(e0[0])},{_f(e0[1])}"
    o = []
    if kind == "arc":
        mid, mg = _q(a, cc, b, .5), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        o.append(f'<path d="M{_f(a[0])},{_f(a[1])} L{_f(b[0])},{_f(b[1])}" stroke="{col}" stroke-opacity=".45" stroke-width="1.4" stroke-dasharray="4 4" fill="none"/>')
        o.append(f'<path d="M{_f(mid[0])},{_f(mid[1])} L{_f(mg[0])},{_f(mg[1])}" stroke="{col}" stroke-opacity=".35" stroke-width="1" stroke-dasharray="1 3" fill="none"/>')
    o.append(f'<path d="{line}" stroke="{col}" stroke-width="{_f(sw)}" fill="none" stroke-linejoin="round"{dash}/>')
    if heads in ("end", "both") and kind != "arc":
        o.append(_head(b, _qd(a, cc, b, 1), hs, col))
    if heads == "both":
        d0 = _qd(a, cc, b, 0)
        o.append(_head(a, (-d0[0], -d0[1]), hs, col))
    if kind == "arc":
        o.append(f'<circle cx="{_f(a[0])}" cy="{_f(a[1])}" r="{_f(3 + sw * .6)}" fill="#FFFFFF" stroke="{col}" stroke-width="1.8"/>')
        o.append(f'<polygon points="{_star(9, 9 + sw, 4, b[0], b[1])}" fill="{ORANGE}" fill-opacity=".92"/>')
    return "".join(o)


def _sub_ctl(a, c, b, t0, t1):
    """The control point of the stretch of a quadratic curve between t0 and t1."""
    p0 = _q(a, c, b, t0)
    d0 = _qd(a, c, b, t0)
    k = (t1 - t0) / 2
    return (p0[0] + d0[0] * k, p0[1] + d0[1] * k)
