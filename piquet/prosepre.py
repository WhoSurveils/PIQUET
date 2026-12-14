"""PROSE PDF preflight.

Run on the built issue: the machine-readable pages (every text with its box, size and colour; every link) and the PDF's
own bytes (its page count), so it needs no PDF library (the Pi has none). Finds: text outside the page; a title cut
short with an ellipsis; text boxes overlapping; type printing under the minimum size; light grey text that will not
read on paper; blank or near-empty pages; links that cannot work (an internal page past the end, a scheme that is not
http(s) or mailto); contents page numbers past the end or running backwards; a PDF whose page count differs from the
pages drawn.

Pure functions, so every defect has a fixture."""
import re

MIN_PT = 6.5
# Two different texts whose boxes share more than this share of the smaller one overlap: low enough to catch a
# title's second line set into the deck under it, or a figure running into the source line.
OVERLAP = .08
ELLIPSIS = ("…", "...")


def _rgb(fill):
    f = (fill or "").strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{6})", f) or re.fullmatch(r"#([0-9a-f]{3})", f)
    if not m:
        return None
    h = m.group(1)
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def contrast_on_white(fill):
    """WCAG contrast ratio of a colour against white, or None for a colour it cannot read."""
    rgb = _rgb(fill)
    if rgb is None:
        return None
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    L = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return 1.05 / (L + 0.05)


def _overlap(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    sa, sb = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
    return ix * iy / max(1e-6, min(sa, sb))


def pdf_page_count(pdf):
    """Pages in a PDF from its own objects (/Type /Page, not /Pages): stdlib only."""
    return len(re.findall(rb"/Type\s*/Page(?![sa-zA-Z])", pdf or b""))


def page_checks(p, w, h, scale=1.0, min_pt=MIN_PT, n_pages=None):
    """The defects on one page of the issue."""
    out = []
    add = lambda **k: out.append(dict(k, page=p.get("no")))
    texts = [t for t in p.get("texts") or [] if not t.get("rot")]
    if p.get("kind") == "page" and len(texts) < 3 and not p.get("maps"):
        add(check="blank-page", texts=len(texts))
    for t in texts:
        x0, y0, x1, y1 = t["bbox"]
        if x0 < -1 or y0 < -1 or x1 > w + 1 or y1 > h + 1:
            add(check="text-outside-page", el=[(t.get("attrs") or {}).get("data-pq")], text=t["t"][:80])
        if t["t"].endswith(ELLIPSIS) and t.get("size", 0) >= 14 and len(t["t"]) > 12:
            add(check="clipped-title", el=[(t.get("attrs") or {}).get("data-pq")], text=t["t"][:80])
        if t.get("size") and t["size"] * scale < min_pt:
            add(check="tiny-type", el=[(t.get("attrs") or {}).get("data-pq")], text=t["t"][:40], pt=round(t["size"] * scale, 1))
        c = contrast_on_white(t.get("fill"))
        if c is not None and c < 2.5 and (_rgb(t.get("fill")) or (0, 0, 0))[0] < .97:   # white is meant for dark panels
            add(check="low-contrast", el=[(t.get("attrs") or {}).get("data-pq")], text=t["t"][:40], ratio=round(c, 2))
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            if a["t"] != b["t"] and _overlap(a["bbox"], b["bbox"]) > OVERLAP:
                add(check="text-overlap", texts=[a["t"][:40], b["t"][:40]], el=[(a.get("attrs") or {}).get("data-pq"), (b.get("attrs") or {}).get("data-pq")])
    for u in p.get("links") or []:
        m = re.match(r"#(?:page=|p)?(\d+)$", u)
        if m and n_pages and int(m.group(1)) > n_pages:
            add(check="broken-link", url=u)
        elif not m and not re.match(r"(?:https?://[^\s/]+\.[^\s/]+|mailto:)", u) and not u.startswith("#"):
            add(check="broken-link", url=u)
    return out


def contents_checks(p, n_pages):
    """A contents page's numbers: each inside the issue and never running backwards down the page."""
    out, last = [], 0
    nums = sorted(((t["y"], int(t["t"])) for t in p.get("texts") or [] if re.fullmatch(r"\d{1,4}", t["t"]) and t.get("anchor") == "end"))
    for _y, n in nums:
        if n > n_pages or n < 1:
            out.append({"page": p.get("no"), "check": "contents-ref-out-of-range", "ref": n})
        elif n < last:
            out.append({"page": p.get("no"), "check": "contents-ref-backwards", "ref": n, "after": last})
        last = max(last, n)
    return out


def preflight(issue, w, h, scale=1.0, pdf=None, min_pt=MIN_PT):
    """Every defect in the issue: [{page, check, ...}]."""
    pages = issue.get("pages") or []
    n = issue.get("page_count") or len(pages)
    out = []
    for p in pages:
        out += page_checks(p, w, h, scale, min_pt, n)
        if (p.get("title") or "").startswith("Contents"):
            out += contents_checks(p, n)
    if pdf is not None:
        got = pdf_page_count(pdf)
        if got and got != n:
            out.append({"page": None, "check": "pdf-page-count", "drawn": n, "printed": got})
    return out
