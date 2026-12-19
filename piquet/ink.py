"""Pen and highlighter strokes drawn on a page, a graphic or a spread.

A stroke is kept as a path of whole numbers from 0 to 1000 across and down what it is drawn on, so it stays
where it was drawn however the page is zoomed or printed. Its width is in CSS pixels on an editorial page and
in the graphic's own units on a graphic."""
import re

INK_MAX = 400            # strokes on one page or graphic
INK_D_MAX = 8000         # characters in one stroke's path
INK_W = (1, 40)
INK_D_RX = re.compile(r"M\d{1,4} \d{1,4}(?:L\d{1,4} \d{1,4}){0,2000}")
INK_HEX = re.compile(r"#[0-9a-fA-F]{6}")
INK_HL_ALPHA = .4


def ink_clean(rows):
    """Strokes as stored: a path in 0-1000 units, a colour, a width and whether it is a highlighter."""
    out = []
    for x in (rows if isinstance(rows, list) else [])[:INK_MAX]:
        if not isinstance(x, dict):
            continue
        d = str(x.get("d") or "")
        if len(d) > INK_D_MAX or not INK_D_RX.fullmatch(d) or any(int(n) > 1000 for n in re.findall(r"\d+", d)):
            continue
        c = str(x.get("c") or "")
        try:
            w = int(x.get("w") or 3)
        except (TypeError, ValueError):
            w = 3
        out.append({"d": d, "c": c.upper() if INK_HEX.fullmatch(c) else "#C8323A", "w": max(INK_W[0], min(INK_W[1], w)), "hl": x.get("hl") is True})
    return out


def _attrs(s):
    return (f'fill="none" stroke="{s["c"]}" stroke-width="{s["w"]}" stroke-linecap="{"butt" if s["hl"] else "round"}" stroke-linejoin="round"'
            + (f' stroke-opacity="{INK_HL_ALPHA}"' if s["hl"] else ""))


def ink_layer(rows):
    """An editorial page's strokes as one SVG over the whole page, stretched to it; widths stay as drawn."""
    rows = ink_clean(rows)
    if not rows:
        return ""
    paths = "".join(f'<path d="{s["d"]}" {_attrs(s)} vector-effect="non-scaling-stroke"/>' for s in rows)
    return f'<svg class="inksvg" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">{paths}</svg>'


def ink_scaled(rows, W, H):
    """Strokes drawn into a graphic W by H units: the path moved to its units, so no viewer has to stretch it."""
    out = []
    for s in ink_clean(rows):
        d = re.sub(r"(\d+) (\d+)", lambda m: f"{int(m[1]) * W / 1000:.1f} {int(m[2]) * H / 1000:.1f}", s["d"])
        out.append(f'<path d="{d}" {_attrs(s)}/>')
    return f'<g class="ink">{"".join(out)}</g>' if out else ""
