"""The close-encounter pages of PROSE: a theater's week (a large map, the day strip, every encounter told in full) and
the same week by sea and by pair; Taiwan's own two (the week with its year of days, and every day held since the
daily reports began); in the Events chapter, Russia and NATO since 1990 and the tally of every pair with the page its
details are on. Each encounter keeps one number across a theater's two pages, on the maps and in the log.

Every page fills its height: when the week is light, the area's years since 1990 and its latest danger-close records
take the room that is left. Imported by encpages when a page is drawn."""
import math, re
from datetime import datetime, timedelta
from piquet.core import *  # noqa: F401,F403
from piquet.encpages import *  # noqa: F401,F403
from piquet.encpages import _Ck  # noqa: F401  (underscored: not in the star-import)
from piquet.prosemr import MapLog  # noqa: F401  (each pin placed is logged on the map it is drawn on)

EC_LOG_SIZE = 12.5
EC_LOG_LH = 16
EC_COUNT_SRC = "Piquet's count of the encounter records it holds"
EC_BODY_END = EP_H - 76          # the foot's rule is at EP_H - 64


def ec_cols():
    from piquet.encounters import EC_SIDE_COL, EC_FALLBACK_COL  # imported when called: defined in a sibling module
    return EC_SIDE_COL, EC_FALLBACK_COL


def ec_col(side):
    c, f = ec_cols()
    return c.get(side, f)


def ec_numbered(rows):
    """The week's records oldest first, each with its number (n) and colour (the side whose craft it was)."""
    out = []
    for i, r in enumerate(sorted(rows, key=lambda r: (r.get("day") or "", r.get("id") or ""))):
        out.append(dict(r, n=i + 1, col=ec_col(r.get("side_b"))))
    return out


def ec_day_label(iso):
    try:
        d = datetime.fromisoformat(iso[:10])
    except ValueError:
        return iso or ""
    return f"{d:%a} {d.day} {d:%b}"


def ec_where(r):
    """(lat, lon) of a record: its point, else its place's point, else None."""
    if r.get("lat") is not None:
        return r["lat"], r["lon"]
    if r.get("place"):
        from piquet.encounters import ec_place  # imported when called: defined in a sibling module
        _, la, lo, _ = ec_place(r["place"])
        if la is not None:
            return la, lo
    return None


def ec_src_rows(r):
    """Every source row one encounter needs, so each thing the page says of it can be checked: the record in its
    source's own words (the release or report title, Taiwan's report as published), each craft count the record
    states, and the sentence the page prints, as Piquet's account of that record. Each row carries the record's link."""
    from piquet.encounters import EC_KIND_NAME  # imported when called: defined in a sibling module
    head = f"{r.get('day')}: {EC_KIND_NAME.get(r.get('kind'), r.get('kind'))}, {r.get('side_a')} and {r.get('side_b')}"
    who, url = r.get("stated_by") or "", r.get("url") or ""
    out = []
    words = (r.get("words") or "") if r.get("source") == "taiwan-mnd" else (r.get("title") or "")
    if r.get("source") == "taiwan-mnd":
        words = re.split(r"(?<=\.)\s", words, 1)[0]          # the report's own first sentence
    if words:
        # A hand-kept record's title is Piquet's summary of what its source says, not the source's own words: it is
        # Piquet's, with the counts below checked against the source.
        own = r.get("source") == "history"
        out.append((head, words[:300], (f"Piquet's summary of the record ({who})" if who else "Piquet's summary of the record") if own else who, url))
    for c in r.get("craft") or []:
        if c.get("n"):
            by = c.get("count_by") or who
            if c.get("summary"):
                # the craft's word is Piquet's summary of what its page says (its page has no such words); the count is the page's
                by = f"Piquet's summary of the record ({by})" if by else "Piquet's summary of the record"
            out.append((f"{head}: {c['side']} {c['type']}", f"{c['n']:,}", by, c.get("count_url") or url))
    if r.get("story"):
        out.append((f"{head}, as the page tells it", r["story"], f"Piquet's account of the record ({who})" if who else "Piquet's account of the record", url))
    return out


# ---------------------------------------------------------------- maps with numbered pins
def ec_spread(pts, frame, d, rounds=300):
    """Pin centres moved apart until no two are closer than d, each staying in frame (x0, y0, x1, y1); pins already
    clear stay on their places. Pins at one place fan out round it. Returns [(x, y)]."""
    x0, y0, x1, y1 = frame
    pos = [[min(max(px, x0), x1), min(max(py, y0), y1)] for px, py in pts]
    for _ in range(rounds):
        moved = False
        for i in range(len(pos)):
            for j in range(i + 1, len(pos)):
                dx, dy = pos[j][0] - pos[i][0], pos[j][1] - pos[i][1]
                dist = math.hypot(dx, dy)
                if dist >= d:
                    continue
                if dist < 1e-6:
                    a = (i + j) * 2.39996
                    dx, dy, dist = math.cos(a), math.sin(a), 1.0
                push = (d - dist) / 2 + .2
                ux, uy = dx / dist, dy / dist
                pos[i][0] -= ux * push
                pos[i][1] -= uy * push
                pos[j][0] += ux * push
                pos[j][1] += uy * push
                moved = True
        for p_ in pos:
            p_[0], p_[1] = min(max(p_[0], x0), x1), min(max(p_[1], y0), y1)
        if not moved:
            break
    return [(a, b) for a, b in pos]


def ec_pin_map(x, y, w, h, rows, box=None, label="", pad=(2.5, 2.0)):
    """A base map with each record's number at its place (records too close to read apart are spread, each with a line back to its place). The frame is the
    box given, else the records' points widened to the panel. Returns svg ("" when nothing can be placed)."""
    pts = [(ec_where(r), r) for r in rows]
    pts = [(p, r) for p, r in pts if p]
    # A record inside a disputed or occupied territory: its status is printed in a strip under the map.
    hit = ec_disputed_hit([p for p, _ in pts], box)
    full_h, h = h, h - (EC_NOTE_H if hit else 0)
    if not box:
        if not pts:
            return ""
        box = ep_fit_box([p for p, _ in pts], w, h, pad)
    m, proj, _b = ep_map(box, x, y, w, h, towns=False, keyed=[t["name"] for t in hit], names=ec_map_names())
    o = [m]
    # Where each point falls, worked out without logging it: only the pins drawn are placed points on the map, so a
    # record outside the frame is left off without the map claiming a point it does not show.
    pp = MapLog.maps[-1]["projection"] if MapLog.maps else None
    def peek(la, lo):
        if not pp:
            return proj(la, lo)
        return pp["ox"] + (lo - pp["lon0"]) * pp["kx"] * pp["scale"], pp["oy"] + (pp["lat1"] - la) * pp["scale"]
    if MapLog.maps:
        h = min(h, MapLog.maps[-1]["frame"][3])     # the map gave its foot to a key: pins stay above it
    rad = 10
    keep = [((la, lo), r) for (la, lo), r in pts if x + 6 <= peek(la, lo)[0] <= x + w - 6 and y + 6 <= peek(la, lo)[1] <= y + h - 6]
    at = [proj(la, lo) for (la, lo), _r in keep]
    spots = ec_spread(at, (x + rad + 1, y + rad + 1, x + w - rad - 1, y + h - rad - 1), 2 * rad + 3)
    for (ax, ay), (px, py) in zip(at, spots):      # a pin moved off its place keeps a line back to it
        if math.hypot(px - ax, py - ay) > 3:
            o.append(f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="{EP_INK}" stroke-width=".9" opacity=".7"/>'
                     f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="2.2" fill="{EP_INK}"/>')
    for ((_la, _lo), r), (px, py) in zip(keep, spots):
        o.append(ep_pin_num(px, py, r["n"], r["col"], r=rad))
    if label:
        o.append(f'<rect x="{x}" y="{y}" width="{min(w, len(label) * 7.6 + 16):.0f}" height="20" fill="#FFFFFF" opacity=".9"/>'
                 + ep_tx(x + 8, y + 14.5, label, 12.5, 800, EP_INK, font=EP_GN))
    if hit:
        h = full_h - EC_NOTE_H
        txt = "; ".join(f"{t['name']}: {t['status']} ({t['src']})" for t in hit)
        g, _n = ep_fit(x + 6, y + h + 4, w - 12, EC_NOTE_H - 6, txt, 12, 600, EP_INK, maxlines=2, font=EP_GN)
        o.append(f'<rect x="{x}" y="{y + h}" width="{w}" height="{full_h - h}" fill="#FFFFFF"/>' + g)
    return "".join(o)


EC_NOTE_H = 40
EC_NAME_PX = 10        # an encounter map's country and sea names print at least this large, however small the map


def ec_map_names():
    from piquet.briefs import WATERS_SEA_LANES  # imported when called: defined in a sibling module
    return {"px": EC_NAME_PX, "waters": WATERS_SEA_LANES}


def ec_disputed_hit(pts, box=None):
    """The disputed or occupied territories (disputed.json, the list PROSE's map check reads) holding one of these
    (lat, lon) points inside the frame."""
    from piquet.prosecarto import disputed, in_box  # imported when called: kept free of the drawing code
    if box:
        pts = [(la, lo) for la, lo in pts if box[0] <= lo <= box[2] and box[1] <= la <= box[3]]
    return [t for t in disputed() if any(in_box(la, lo, t["box"]) for la, lo in pts)]


# ---------------------------------------------------------------- the log: every encounter told
def ec_row_lines(r, w):
    who = f"{r.get('side_a')} and {r.get('side_b')}"
    body = ep_wrap(f"{who}: {r.get('story') or r.get('title') or ''}", EC_LOG_SIZE, w, .52)
    if len(body) > 6:
        body = body[:6]
        body[-1] = body[-1].rstrip(" ,;:") + "…"
    return body


EC_NARROW = 520        # a log narrower than this sets the date above the story


def ec_text_w(w):
    return w - 26 if w < EC_NARROW else w - 120


def ec_row_h(r, w):
    return len(ec_row_lines(r, ec_text_w(w))) * EC_LOG_LH + 17 + 7 + (16 if w < EC_NARROW else 0)


def ec_log_fits(rows, w, room):
    """How many rows, in order, fit room pixels."""
    used = n = 0
    for r in rows:
        h = ec_row_h(r, w)
        if used + h > room:
            break
        used += h
        n += 1
    return n


def ec_log(x, y, w, rows, bottom, year=False):
    """The dated log from y down to bottom: number, date (with its year when year), the pair and the story, then who
    stated it. Returns (svg, rows drawn, y reached)."""
    from piquet.encounters import EC_STANCES  # imported when called: defined in a sibling module
    o, n, tw = [], 0, ec_text_w(w)
    narrow = w < EC_NARROW
    tx = x + 26 if narrow else x + 120
    for r in rows:
        lines = ec_row_lines(r, tw)
        h = ec_row_h(r, w)
        if y + h > bottom:
            break
        o.append(ep_pin_num(x + 10, y + 9, r["n"], r["col"], r=9.5))
        day = r.get("day") or ""
        dl = f"{int(day[8:10])} {datetime.fromisoformat(day[:10]):%b %Y}" if year and len(day) >= 10 else ec_day_label(day)
        o.append(ep_tx(x + 26, y + 13, dl, 12.5, 700, EP_INK, font=EP_GN))
        ty = y + 13 + (16 if narrow else 0)
        for i, l_ in enumerate(lines):
            o.append(ep_tx(tx, ty + i * EC_LOG_LH, l_, EC_LOG_SIZE, 400, EP_INK, font=EP_GN))
        who = f"{r.get('stated_by') or ''} · {EC_STANCES.get(r.get('stance'), r.get('stance') or '')}"
        o.append(ep_tx(tx, ty + len(lines) * EC_LOG_LH + 1, who[:110], 11, 400, EP_MUTED, font=EP_GN, style="italic"))
        o.append(f'<line x1="{x}" y1="{y + h - 3:.1f}" x2="{x + w}" y2="{y + h - 3:.1f}" stroke="{EP_LINE}" stroke-width=".8"/>')
        y += h
        n += 1
    return "".join(o), n, y


# ---------------------------------------------------------------- the week's day strip
def ec_day_strip(x, y, w, D, rows, h=46):
    """Seven cells, Monday to Sunday, each with the numbers of that day's encounters."""
    o, cw = [], (w - 6 * 4) / 7
    by = {}
    for r in rows:
        by.setdefault((r.get("day") or "")[:10], []).append(r)
    for i, d in enumerate(D.days):
        cx = x + i * (cw + 4)
        o.append(f'<rect x="{cx:.1f}" y="{y}" width="{cw:.1f}" height="{h}" fill="{EP_CARD}"/>')
        o.append(ep_tx(cx + 6, y + 14, f"{d:%a} {d.day}", 11.5, 700, EP_SLATE, font=EP_GN))
        rs = by.get(d.isoformat(), [])
        per = max(1, int((cw - 8) // 21))
        for j, r in enumerate(rs[:per]):
            o.append(ep_pin_num(cx + 14 + j * 21, y + 31, r["n"], r["col"], r=9))
        if len(rs) > per:
            o.append(ep_tx(cx + cw - 5, y + 35, f"+{len(rs) - per}", 11, 700, EP_MUTED, "end", EP_GN))
    return "".join(o)


# ---------------------------------------------------------------- the area's years, to fill what is left
def ec_years(x, y, w, h, years, name, srcs):
    """Records each year since 1990 as bars, danger close in red. Returns svg."""
    if not years or h < 110:
        return ""
    o = [ep_tx(x, y + 15, f"{name}: records each year since {years[0]['year']}", 14.5, 800, EP_NAVY, font=EP_GN)]
    top, base = y + 30, y + h - 20
    hi = max([y_["records"] for y_ in years] + [1])
    bw = w / len(years)
    for i, y_ in enumerate(years):
        bx = x + i * bw
        if y_["records"]:
            h_ = (base - top - 14) * y_["records"] / hi
            hd = (base - top - 14) * y_["danger"] / hi
            o.append(f'<rect x="{bx + 1:.1f}" y="{base - h_:.1f}" width="{bw - 2:.1f}" height="{h_ - hd:.1f}" fill="#E07B00"/>'
                     f'<rect x="{bx + 1:.1f}" y="{base - hd:.1f}" width="{bw - 2:.1f}" height="{hd:.1f}" fill="#C8102E"/>')
            o.append(ep_tx(bx + bw / 2, base - h_ - 3, f"{y_['records']}", 10, 700, EP_INK, "middle", EP_GN))
            srcs.append((f"{name}: records, {y_['year']}", f"{y_['records']}", EC_COUNT_SRC, ""))
        if y_["year"] % 5 == 0:
            o.append(ep_tx(bx + bw / 2, base + 14, str(y_["year"]), 11, 600, EP_MUTED, "middle", EP_GN))
    o.append(f'<line x1="{x}" y1="{base}" x2="{x + w}" y2="{base}" stroke="{EP_RULE}" stroke-width="1"/>')
    o.append(f'<rect x="{x + w - 210}" y="{y + 4}" width="11" height="11" fill="#E07B00"/>' + ep_tx(x + w - 195, y + 14, "records", 11.5, 600, EP_INK, font=EP_GN)
             + f'<rect x="{x + w - 130}" y="{y + 4}" width="11" height="11" fill="#C8102E"/>' + ep_tx(x + w - 115, y + 14, "danger close", 11.5, 600, EP_INK, font=EP_GN))
    return "".join(o)


def ec_danger_lines(x, y, w, bottom, hist, srcs, title="Latest that came danger close"):
    """The latest danger-close records of the area, each as its stater put it, in the room left."""
    dz = [r for r in hist if r.get("danger")]
    if not dz or bottom - y < 60:
        return "", y
    o = [ep_tx(x, y + 15, title, 14.5, 800, EP_NAVY, font=EP_GN)]
    y += 26
    for r in dz:
        line_ = f"{ec_day_label(r['day'])} {r['day'][:4]}: {r.get('story') or r.get('title')} ({r.get('stated_by')})"
        lines = ep_wrap(line_, 12.5, w, .52)[:3]
        h = len(lines) * 16 + 6
        if y + h > bottom:
            break
        o += [ep_tx(x, y + 13 + i * 16, l_, 12.5, 400, EP_INK, font=EP_GN) for i, l_ in enumerate(lines)]
        srcs.extend(ec_src_rows(r))
        y += h
    return "".join(o), y


def ec_fill(x, y, w, bottom, E, srcs, skip=()):
    """What is left of a page: the area's years, its latest danger close, then the area's earlier records, newest
    first, each told in full (skip: the ids the page has already told)."""
    o = []
    years, hist = E.get("years") or [], E.get("history") or []
    name = (E.get("area") or {}).get("name", "The area")
    if years and bottom - y >= 150:
        hh = min(230, bottom - y)
        o.append(ec_years(x, y + 6, w, hh - 6, years, name, srcs))
        y += hh + 8
    g, y = ec_danger_lines(x, y, w, bottom, hist, srcs)
    o.append(g)
    told = set(skip) | {r["id"] for r in hist if r.get("danger")}
    earlier = [r for r in hist if r.get("id") not in told]
    if earlier and bottom - y > 70:
        o.append(ep_tx(x, y + 18, f"Earlier records, {name}", 14.5, 800, EP_NAVY, font=EP_GN))
        y += 28
        for r in earlier:
            line_ = f"{r['day'][8:10].lstrip('0')} {datetime.fromisoformat(r['day']).strftime('%b %Y')}: {r.get('side_a')} and {r.get('side_b')}. {r.get('story') or r.get('title')}"
            lines = ep_wrap(line_, 12, w, .52)[:3]
            h = len(lines) * 15 + 5
            if y + h > bottom:
                break
            o += [ep_tx(x, y + 12 + i * 15, l_, 12, 400, EP_INK, font=EP_GN) for i, l_ in enumerate(lines)]
            srcs.extend(ec_src_rows(r))
            y += h
    return "".join(o), y


# ---------------------------------------------------------------- a theater's week
def ec_lead(E, D):
    pairs = E.get("pairs") or []
    if not E.get("week"):
        return f"No encounter recorded {D.this}. {(E.get('area') or {}).get('name', '')} since 1990 below."
    t = E["total"]
    return (f"{D.this[0].upper() + D.this[1:]}, {t:,} encounter{'s' if t != 1 else ''} between {len(pairs)} pair{'s' if len(pairs) != 1 else ''}, against "
            f"{E['prev_total']:,} the {D.period} before" + (f"; {E['danger']:,} came danger close." if E.get("danger") else "."))


def ec_pairs_strip(x, y, w, pairs, srcs):
    """The pairs in two columns: flags, names, this period and the one before."""
    o, cw = [], (w - 20) / 2
    for i, p_ in enumerate(pairs[:6]):
        cx, cy = x + (i % 2) * (cw + 20), y + (i // 2) * 28
        o.append(ep_rflag(p_["a"], cx + 10, cy + 10, 9) + ep_rflag(p_["b"].split("/")[0], cx + 30, cy + 10, 9))
        g, _ = ep_fit(cx + 46, cy, cw - 170, 22, f"{p_['a']} and {p_['b']}", 13.5, 700, EP_INK, maxlines=1)
        o.append(g)
        o.append(ep_tx(cx + cw - 104, cy + 15, f"{p_['n']:,}", 14.5, 800, EP_INK, "end", EP_GN)
                 + ep_tx(cx + cw - 98, cy + 15, f"{p_['prev']:,} before", 11.5, 400, EP_MUTED, font=EP_GN))
        if p_.get("danger"):
            o.append(ep_tx(cx + cw, cy + 15, f"{p_['danger']} danger", 11.5, 700, "#C8102E", "end", EP_GN))
        srcs.append((f"{p_['a']} and {p_['b']}: this period", f"{p_['n']:,}", EC_COUNT_SRC, ""))
        srcs.append((f"{p_['a']} and {p_['b']}: the period before", f"{p_['prev']:,}", EC_COUNT_SRC, ""))
    return "".join(o), (min(len(pairs), 6) + 1) // 2 * 28


def ec_week_geom(E, D):
    """Where page one's parts go, worked out the same way whenever either page is drawn: (lead h, strip h, map h,
    log top, log rows that fit)."""
    rows = ec_numbered(E.get("week") or [])
    lead_h = 46
    strip_h = (min(len(E.get("pairs") or []), 6) + 1) // 2 * 28
    map_h = 420 if len(rows) <= 6 else 360 if len(rows) <= 14 else 320
    day_h = 0 if D.month or not rows else 56
    log_top = 132 + lead_h + strip_h + 10 + map_h + 10 + day_h + 6
    return lead_h, strip_h, map_h, log_top, ec_log_fits(rows, EP_W - 72 - 120, EC_BODY_END - log_top)


def lay_ec_week(D, no):
    """A theater's week: the lead, the pairs, a large map with every encounter numbered, the day strip and the dated log
    with the full story of each; what the week leaves, the area's years since 1990."""
    E = D.ed.get("encounters") or {}
    if not E:
        raise EncSkip("No close encounters held for this theater.")
    rows = ec_numbered(E.get("week") or [])
    srcs = []
    lead_h, strip_h, map_h, log_top, _fit = ec_week_geom(E, D)

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, lead_h - 6, ec_lead(E, D), 16.5, 600, EP_INK, maxlines=2)
        o.append(g)
        y += lead_h
        g, sh = ec_pairs_strip(36, y, EP_W - 72, E.get("pairs") or [], srcs)
        o.append(g)
        y += strip_h + 10
        area = E.get("area") or {}
        if rows:
            m = ec_pin_map(36, y, EP_W - 72, map_h, rows)
            if not m:
                from piquet.encounters import EC_AREA  # imported when called: defined in a sibling module
                m = ec_pin_map(36, y, EP_W - 72, map_h, rows, box=EC_AREA[area["id"]][2]) if area.get("id") in EC_AREA else ""
            o.append(m)
            y += map_h + 10
            if not D.month:
                o.append(ec_day_strip(36, y, EP_W - 72, D, rows))
                y += 56
            y += 6
            g, n, y = ec_log(36, y, EP_W - 72, rows, EC_BODY_END)
            o.append(g)
            srcs.extend(x for r in rows for x in ec_src_rows(r))
            if n == len(rows):
                g, y = ec_fill(36, y + 8, EP_W - 72, EC_BODY_END, E, srcs, skip=[r["id"] for r in rows])
                o.append(g)
            else:
                o.append(ep_tx(EP_W - 36, EC_BODY_END + 2, f"Continued on the next page: {len(rows) - n} more", 11.5, 700, EP_SLATE, "end", EP_GN))
        else:
            from piquet.encounters import ec_area_map, EC_AREA  # imported when called: defined in a sibling module
            hist = E.get("history") or []
            if area.get("id") in EC_AREA and hist:
                # Drawn at the size it prints (a tall area narrower, centred), so its counts are never shrunk small.
                bw, bh = EC_AREA[area["id"]][2][2] - EC_AREA[area["id"]][2][0], EC_AREA[area["id"]][2][3] - EC_AREA[area["id"]][2][1]
                k = math.cos(math.radians(EC_AREA[area["id"]][2][1] + bh / 2))
                mw = int(min(EP_W - 72, 460 * bw * k / bh)) if bh else EP_W - 72
                counts = []
                aw = max(260, mw)
                sc_ = min(1.0, 460 / (aw * bh / (bw * k)) if bw and k else 1.0, (EP_W - 72) / aw)   # the scale it prints at
                svg, _legend = ec_area_map(area["id"], list(reversed(hist)), w=aw, counts=counts, min_name=EC_NAME_PX / sc_)
                if svg:
                    vw, H = map(float, re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups())
                    sc = min(1.0, 460 / H, (EP_W - 72) / vw)
                    pw, ph = vw * sc, H * sc
                    mx = 36 + (EP_W - 72 - pw) / 2
                    o.append(re.sub(r'^<svg class=map viewBox="([^"]*)"[^>]*>', f'<svg x="{mx:.1f}" y="{y}" width="{pw:.1f}" height="{ph:.1f}" viewBox="\\1" class="gmap">', svg, count=1))
                    o.append(f'<rect x="{mx:.1f}" y="{y}" width="{pw:.1f}" height="{ph:.1f}" fill="none" stroke="{EP_RULE}" stroke-width="1"/>')
                    srcs.extend((f"Records since 1990 at {pl} ({dm})", f"{n}", EC_COUNT_SRC, "") for pl, dm, n in counts)
                    y += ph + 12
            g, y = ec_fill(36, y, EP_W - 72, EC_BODY_END, E, srcs)
            o.append(g)
        srcs.append(("Encounters this period", f"{E.get('total', 0):,}", EC_COUNT_SRC, ""))
        srcs.append(("Encounters the period before", f"{E.get('prev_total', 0):,}", EC_COUNT_SRC, ""))
        return "".join(o)
    svg = ep_frame_house(D, f"{D.name}: close encounters {D.this}", body, ec_foot(E), no)
    return svg, srcs


def ec_foot(E):
    who = "; ".join((E.get("sources") or [])[:4])
    return (f"{who + '; ' if who else ''}Piquet's news reports, labelled as reports; each side's statement labelled as its own; a hand-kept history since 1990; "
            "Natural Earth.")


# ---------------------------------------------------------------- by sea and by pair
def lay_ec_by(D, no):
    """The week by sea and by pair: one map for each of the theater's seas with the week's numbers on it, one for each
    pair, the log's overflow from the page before, then the area's years and its latest danger close."""
    from piquet.encounters import EC_AREA, ec_areas_for  # imported when called: defined in a sibling module
    E = D.ed.get("encounters") or {}
    rows = ec_numbered(E.get("week") or [])
    if len(rows) < 2:
        raise EncSkip("Fewer than two encounters this period: the week's page holds them.")
    srcs = []
    *_, fit = ec_week_geom(E, D)
    rest = rows[fit:]

    def body(y):
        o = []
        seas = [a for a in ec_areas_for(D.tid) if a["id"] in EC_AREA]
        seas = [(a, [r for r in rows if ec_in_box(r, EC_AREA[a["id"]][2])]) for a in seas]
        seas = [s for s in seas if s[1]][:4]
        if seas:
            o.append(ep_tx(36, y + 15, "By sea", 15, 800, EP_NAVY, font=EP_GN))
            y += 24
            cols = 2 if len(seas) > 1 else 1
            cw = (EP_W - 72 - (cols - 1) * 12) / cols
            ch = 230 if len(seas) > 2 else 300
            for i, (a, rs) in enumerate(seas):
                cx, cy = 36 + (i % cols) * (cw + 12), y + (i // cols) * (ch + 12)
                o.append(ec_pin_map(cx, cy, cw, ch, rs, box=EC_AREA[a["id"]][2], label=f"{a['name']}: {len(rs)}"))
            y += math.ceil(len(seas) / cols) * (ch + 12)
        pairs = {}
        for r in rows:
            pairs.setdefault((r["side_a"], r["side_b"]), []).append(r)
        pairs = sorted(pairs.items(), key=lambda kv: -len(kv[1]))[:3]
        if len(pairs) > 1:
            o.append(ep_tx(36, y + 15, "By pair", 15, 800, EP_NAVY, font=EP_GN))
            y += 24
            cw = (EP_W - 72 - (len(pairs) - 1) * 12) / len(pairs)
            ch = 210
            for i, ((a, b), rs) in enumerate(pairs):
                cx = 36 + i * (cw + 12)
                m = ec_pin_map(cx, y, cw, ch, rs, pad=(3.5, 2.5))
                o.append(m or f'<rect x="{cx:.1f}" y="{y}" width="{cw:.1f}" height="{ch}" fill="{EP_CARD}"/>')
                from piquet.encounters import EC_KIND_NAME  # imported when called: defined in a sibling module
                worst = rs[0]["kind"] if not any(r.get("danger") for r in rs) else next(r["kind"] for r in rs if r.get("danger"))
                g, _ = ep_fit(cx, y + ch + 4, cw, 36, f"{a} and {b}: {len(rs)}, most serious {EC_KIND_NAME.get(worst, worst).lower()}", 12, 700, EP_INK, maxlines=2)
                o.append(g)
            y += ch + 46
        if rest:
            o.append(ep_tx(36, y + 15, "The log, continued", 15, 800, EP_NAVY, font=EP_GN))
            g, n, y = ec_log(36, y + 24, EP_W - 72, rest, EC_BODY_END)
            o.append(g)
            if n < len(rest):
                o.append(ep_tx(EP_W - 36, EC_BODY_END + 2, f"{len(rest) - n} more held on the dashboard", 11.5, 700, EP_SLATE, "end", EP_GN))
        srcs.extend(x for r in rows for x in ec_src_rows(r))
        g, y = ec_fill(36, y + 8, EP_W - 72, EC_BODY_END, E, srcs, skip=[r["id"] for r in rows])
        o.append(g)
        return "".join(o)
    return ep_frame_house(D, f"{D.name}: by sea and by pair", body, ec_foot(E) + " Numbers match the page before.", no), srcs


def ec_in_box(r, box):
    p = ec_where(r)
    return bool(p) and box[0] <= p[1] <= box[2] and box[1] <= p[0] <= box[3]


# ---------------------------------------------------------------- Taiwan's two pages
def ec_tw_days(E):
    """{iso day: (aircraft, entered, crossed, ships, report link)} from the daily reports the edition carries."""
    return {d: tuple(v) + ("",) * (5 - len(v)) for d, *v in (E.get("tw_days") or [])}


EC_TW_SRC = "Taiwan Ministry of National Defense"
EC_TW_LIST = "https://www.mnd.gov.tw/en/news/plaactlist"


def ec_tw_day_rows(days, keys):
    """Each day's report, its own link: aircraft sorties, those into the ADIZ, across the median line, PLAN ships."""
    out = []
    for k in keys:
        v = days.get(k)
        if not v:
            continue
        u = v[4] or EC_TW_LIST
        out += [(f"PLA aircraft sorties around Taiwan, {k}", f"{v[0]:,}", EC_TW_SRC, u), (f"PLA aircraft into Taiwan's ADIZ, {k}", f"{v[1]:,}", EC_TW_SRC, u),
                (f"PLA aircraft across the median line, {k}", f"{v[2]:,}", EC_TW_SRC, u), (f"PLAN ships around Taiwan, {k}", f"{v[3]:,}", EC_TW_SRC, u)]
    return out


def ec_year_grid(x, y, w, days, year, srcs, peaks=3):
    """A square for each day of the year, darker for more aircraft, the busiest days marked. Returns (svg, h)."""
    import datetime as _dt
    d0 = _dt.date(year, 1, 1)
    cell = (w - 30) / 53
    o = []
    hi = max([v[0] for k, v in days.items() if k[:4] == str(year)] + [1])
    for i in range(366):
        d = d0 + timedelta(days=i)
        if d.year != year:
            break
        wk, wd = (i + d0.weekday()) // 7, d.weekday()
        v = days.get(d.isoformat())
        if v is None:
            col = "#FFFFFF"
        else:
            k = v[0] / hi
            col = "#F6E3E1" if k < .15 else "#F0A79F" if k < .35 else "#D93A2B" if k < .65 else "#7A1D14"
        o.append(f'<rect x="{x + 30 + wk * cell:.1f}" y="{y + 16 + wd * (cell - 1):.1f}" width="{cell - 1.6:.1f}" height="{cell - 2.6:.1f}" fill="{col}" stroke="#E2E5EA" stroke-width=".4"/>')
    for m in range(12):
        dm = _dt.date(year, m + 1, 1)
        wk = ((dm - d0).days + d0.weekday()) // 7
        o.append(ep_tx(x + 30 + wk * cell, y + 11, f"{dm:%b}", 10.5, 600, EP_MUTED, font=EP_GN))
    for j, nm in enumerate("MTWTFSS"):
        if j % 2 == 0:
            o.append(ep_tx(x + 22, y + 16 + j * (cell - 1) + cell * .6, nm, 9.5, 600, EP_MUTED, "end", EP_GN))
    gh = 16 + 7 * (cell - 1) + 4
    top = sorted(((v[0], k) for k, v in days.items() if k[:4] == str(year)), reverse=True)[:peaks]
    labels = []
    for n_, k in top:
        d = datetime.fromisoformat(k).date()
        i = (d - d0).days
        wk = (i + d0.weekday()) // 7
        labels.append((x + 30 + wk * cell + cell / 2, f"▲ {d.day} {d:%b}: {n_}"))
        srcs.append((f"PLA aircraft, {k}", f"{n_}", EC_TW_SRC, days[k][4] or EC_TW_LIST))
    rows_at = []
    for lx, t in sorted(labels):
        lx = min(max(lx, x + 50), x + w - 60)
        k = next((i for i, last in enumerate(rows_at) if lx - last >= 110), None)
        if k is None:
            rows_at.append(lx)
            k = len(rows_at) - 1
        rows_at[k] = lx
        o.append(ep_tx(lx, y + gh + 12 + k * 14, t, 11, 700, EP_INK, "middle", EP_GN))
    return "".join(o), gh + 8 + 14 * max(1, len(rows_at))


EC_TW_MAP = (380, 470)       # Taiwan's week: the map's width and height, the log beside it as tall


def ec_tw_fit(rows):
    return ec_log_fits(rows, EP_W - 72 - EC_TW_MAP[0] - 14, EC_TW_MAP[1])


def lay_tw_week(D, no):
    """Taiwan's week: the map of the strait with the week's numbers, the dated log beside it, the year of days under
    them, and the yearly counts in what is left."""
    from piquet.encounters import EC_AREA  # imported when called: defined in a sibling module
    E = D.ed.get("encounters") or {}
    rows = ec_numbered(E.get("week") or [])
    days = ec_tw_days(E)
    if not rows and not days:
        raise EncSkip("No Taiwan records held for this period.")
    srcs = []

    def body(y):
        o = []
        tot = sum(days.get(d.isoformat(), (0,))[0] for d in D.days)
        crossed = sum(days.get(d.isoformat(), (0, 0, 0))[2] for d in D.days)
        ships = sum(days.get(d.isoformat(), (0, 0, 0, 0))[3] for d in D.days)
        lead = (f"{D.this[0].upper() + D.this[1:]}: {tot:,} PLA aircraft sorties around Taiwan, {crossed:,} across the median line, {ships:,} PLAN ship sightings"
                + (f"; {len(rows)} encounter record{'s' if len(rows) != 1 else ''} in all." if rows else "."))
        g, _ = ep_fit(36, y, EP_W - 72, 40, lead, 16.5, 600, EP_INK, maxlines=2)
        o.append(g)
        wk = [d.isoformat() for d in D.days]
        u0 = next((days[k][4] for k in wk if k in days and days[k][4]), EC_TW_LIST)
        sum_src = "Piquet's sum of Taiwan's daily reports below"
        srcs.extend([("PLA aircraft sorties, the week", f"{tot:,}", sum_src, u0), ("Across the median line, the week", f"{crossed:,}", sum_src, u0),
                     ("PLAN ship sightings, the week", f"{ships:,}", sum_src, u0)] + ec_tw_day_rows(days, wk))
        y += 46
        mw, mh = EC_TW_MAP
        o.append(ec_pin_map(36, y, mw, mh, rows, box=EC_AREA["taiwan"][2]))
        g, n, ly = ec_log(36 + mw + 14, y, EP_W - 72 - mw - 14, rows, y + mh)
        o.append(g)
        srcs.extend(x for r in rows for x in ec_src_rows(r))
        if n < len(rows):
            o.append(ep_tx(EP_W - 36, y + mh + 14, f"{len(rows) - n} more on the next page", 11.5, 700, EP_SLATE, "end", EP_GN))
        y += mh + 22
        if days:
            o.append(ep_tx(36, y + 15, f"Every day of {D.end.year}: PLA aircraft around Taiwan", 15, 800, EP_NAVY, font=EP_GN))
            g, gh = ec_year_grid(36, y + 22, EP_W - 72, days, D.end.year, srcs)
            o.append(g)
            y += 22 + gh + 8
        ser = next((s for s in E.get("series") or [] if s.get("values")), None)
        if ser and EC_BODY_END - y > 120:
            o.append(ec_series_bars(36, y, EP_W - 72, EC_BODY_END - y, ser, srcs))
        else:
            g, y = ec_fill(36, y, EP_W - 72, EC_BODY_END, E, srcs)
            o.append(g)
        return "".join(o)
    return ep_frame_house(D, f"Taiwan: PLA aircraft and ships {D.this}", body,
                          "Taiwan Ministry of National Defense daily reports; Japan's Joint Staff; Piquet's news reports; Natural Earth.", no), srcs


def ec_series_bars(x, y, w, h, ser, srcs):
    vals = {int(k): v for k, v in (ser.get("values") or {}).items()}
    if not vals:
        return ""
    ys = list(range(min(vals), max(max(vals), datetime.now(TZ).year) + 1))
    o = [ep_tx(x, y + 15, ser.get("label", ""), 14.5, 800, EP_NAVY, font=EP_GN)]
    top, base = y + 30, y + h - 22
    hi = max(vals.values()) or 1
    bw = min(110, w / len(ys))
    for i, yr in enumerate(ys):
        bx = x + i * bw
        if yr in vals:
            hh = (base - top - 14) * vals[yr] / hi
            o.append(f'<rect x="{bx + 4:.1f}" y="{base - hh:.1f}" width="{bw - 8:.1f}" height="{hh:.1f}" fill="#D93A2B"/>'
                     + ep_tx(bx + bw / 2, base - hh - 3, f"{vals[yr]:,}", 11, 700, EP_INK, "middle", EP_GN))
            srcs.append((f"{ser.get('label')}, {yr}", f"{vals[yr]:,}", ser.get("stated_by") or "", (ser.get("urls") or {}).get(str(yr)) or ser.get("url") or ""))
        else:
            o.append(ep_tx(bx + bw / 2, base - 6, "none held", 10, 600, EP_MUTED, "middle", EP_GN))
        o.append(ep_tx(bx + bw / 2, base + 14, str(yr), 11, 600, EP_MUTED, "middle", EP_GN))
    o.append(f'<line x1="{x}" y1="{base}" x2="{x + w}" y2="{base}" stroke="{EP_RULE}" stroke-width="1"/>')
    g, _ = ep_fit(x, base + 20, w, 18, f"Stated by {ser.get('stated_by')}" if ser.get("stated_by") else "", 11, 400, EP_MUTED, maxlines=1)
    return "".join(o) + g


def ec_peaks(days, n=6, gap=20):
    """The busiest days held, at least gap days apart."""
    out = []
    for v, k in sorted(((v[0], k) for k, v in days.items()), reverse=True):
        d = datetime.fromisoformat(k).date()
        if all(abs((d - datetime.fromisoformat(o).date()).days) >= gap for _, o in out):
            out.append((v, k))
        if len(out) >= n:
            break
    return sorted(out, key=lambda x: x[1])


def lay_tw_days(D, no):
    """Every day held since the daily reports began: aircraft as one line with the busiest days numbered and named
    where the hand-kept list names the drill, the months below, the week's overflow at the foot."""
    E = D.ed.get("encounters") or {}
    days = ec_tw_days(E)
    rows = ec_numbered(E.get("week") or [])
    over = rows[ec_tw_fit(rows):]
    if len(days) < 60 and not over:
        raise EncSkip("Fewer than 60 days of Taiwan's reports held.")
    srcs = []
    drills = {d["start"]: d for d in E.get("drills") or []}
    src_tw = (EC_TW_SRC, EC_TW_LIST)

    def body(y):
        o = []
        if len(days) < 60:
            o.append(ep_tx(36, y + 15, "The week's log, continued", 15, 800, EP_NAVY, font=EP_GN))
            g, _n, y = ec_log(36, y + 24, EP_W - 72, over, EC_BODY_END)
            srcs.extend(x for r in over for x in ec_src_rows(r))
            g2, y = ec_fill(36, y + 8, EP_W - 72, EC_BODY_END, E, srcs, skip=[r["id"] for r in rows])
            return g + g2
        ks = sorted(days)
        d0, d1 = datetime.fromisoformat(ks[0]).date(), datetime.fromisoformat(ks[-1]).date()
        span = max(1, (d1 - d0).days)
        x0, w, top, base = 60, EP_W - 96, y + 40, y + 330
        hi = max(v[0] for v in days.values()) or 1
        o.append(ep_tx(36, y + 15, f"PLA aircraft around Taiwan each day, {d0:%-d %b %Y} to {d1:%-d %b %Y}", 15, 800, EP_NAVY, font=EP_GN))
        pts = []
        for k in ks:
            d = datetime.fromisoformat(k).date()
            pts.append(f"{x0 + w * (d - d0).days / span:.1f},{base - (base - top) * days[k][0] / hi:.1f}")
        o.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="#D93A2B" stroke-width="1"/>')
        for t in (0, .5, 1):
            v = round(hi * t)
            yy = base - (base - top) * t
            o.append(f'<line x1="{x0}" y1="{yy:.1f}" x2="{x0 + w}" y2="{yy:.1f}" stroke="{EP_LINE}" stroke-width=".6"/>' + ep_tx(x0 - 6, yy + 4, f"{v}", 11, 600, EP_MUTED, "end", EP_GN))
        for yr in range(d0.year, d1.year + 1):
            dy = datetime(yr, 1, 1).date()
            if d0 <= dy <= d1:
                xx = x0 + w * (dy - d0).days / span
                o.append(f'<line x1="{xx:.1f}" y1="{base}" x2="{xx:.1f}" y2="{base + 5}" stroke="{EP_RULE}"/>' + ep_tx(xx, base + 18, str(yr), 11, 600, EP_MUTED, "middle", EP_GN))
        peaks = ec_peaks(days)
        for i, (v, k) in enumerate(peaks):
            d = datetime.fromisoformat(k).date()
            xx, yy = x0 + w * (d - d0).days / span, base - (base - top) * v / hi
            o.append(ep_pin_num(xx, max(top - 14, yy - 14), i + 1, EP_NAVY, r=9))
        srcs.append(("Days of Taiwan's reports held", f"{len(days):,}", "Piquet's count of the daily reports it holds", EC_TW_LIST))
        y = base + 32
        o.append(ep_tx(36, y + 15, "The busiest days", 15, 800, EP_NAVY, font=EP_GN))
        y += 24
        for i, (v, k) in enumerate(peaks):
            a, en, cr, sh, du = days[k][:5]
            dr = next((x for s, x in drills.items() if s <= k <= (x.get("end") or s)), None)
            name = f"{dr['name']}: " if dr else ""
            line_ = f"{name}{v:,} aircraft sorties, {en:,} into the ADIZ, {cr:,} across the median line, {sh:,} PLAN ships"
            o.append(ep_pin_num(46, y + 9, i + 1, EP_NAVY, r=9) + ep_tx(64, y + 13, f"{datetime.fromisoformat(k):%-d %b %Y}", 12.5, 700, EP_INK, font=EP_GN))
            g, _ = ep_fit(170, y, EP_W - 206, 20, line_, 12.5, 400, EP_INK, maxlines=1)
            o.append(g)
            srcs.extend(ec_tw_day_rows(days, [k]))
            if dr:
                srcs.append((f"{dr['name']}, the drill", f"{dr['start']} to {dr.get('end') or dr['start']}", dr.get("stated_by") or "", dr.get("url") or ""))
            y += 22
        y += 10
        # Each month: aircraft sorties, and those across the median line.
        months = {}
        for k, v in days.items():
            m = months.setdefault(k[:7], [0, 0, 0])
            m[0] += v[0]
            m[1] += v[2]
            m[2] += 1
        ms = sorted(months)
        if ms and EC_BODY_END - y > 150:
            o.append(ep_tx(36, y + 15, "Each month: aircraft sorties (light) and those across the median line (dark)", 15, 800, EP_NAVY, font=EP_GN))
            mt, mb = y + 30, min(EC_BODY_END - 24, y + 260)
            mhi = max(m[0] for m in months.values()) or 1
            bw = (EP_W - 72) / len(ms)
            for i, k in enumerate(ms):
                bx = 36 + i * bw
                a_, c_ = months[k][0], months[k][1]
                ha, hc = (mb - mt) * a_ / mhi, (mb - mt) * c_ / mhi
                o.append(f'<rect x="{bx + .5:.1f}" y="{mb - ha:.1f}" width="{max(.8, bw - 1):.1f}" height="{ha:.1f}" fill="#F0A79F"/>'
                         f'<rect x="{bx + .5:.1f}" y="{mb - hc:.1f}" width="{max(.8, bw - 1):.1f}" height="{hc:.1f}" fill="#7A1D14"/>')
                if k.endswith("-01"):
                    o.append(ep_tx(bx, mb + 14, k[:4], 11, 600, EP_MUTED, font=EP_GN))
                srcs.append((f"PLA aircraft sorties, {k}", f"{a_:,}", "Piquet's sum of Taiwan's daily reports that month", EC_TW_LIST))
            o.append(f'<line x1="36" y1="{mb}" x2="{EP_W - 36}" y2="{mb}" stroke="{EP_RULE}" stroke-width="1"/>')
            y = mb + 24
        # The week's log, past what the first page held.
        rest = over
        if rest and EC_BODY_END - y > 60:
            o.append(ep_tx(36, y + 15, "The week's log, continued", 15, 800, EP_NAVY, font=EP_GN))
            g, _n, y = ec_log(36, y + 24, EP_W - 72, rest, EC_BODY_END)
            o.append(g)
            srcs.extend(x for r in rest for x in ec_src_rows(r))
        return "".join(o)
    return ep_frame_house(D, "Taiwan: every day since the daily reports began" if len(days) >= 60 else "Taiwan: the week's log, continued", body,
                          "Taiwan Ministry of National Defense daily reports (each day's report as published); drill names as the PLA gave them, from the hand-kept list.", no), srcs


# ================================================================ the Events chapter: the tally, Russia and NATO
class _EcD:
    """What the house frame reads for an Events-chapter page."""

    def __init__(self, start, end):
        self.name, self.end = TH_NAME, datetime.fromtimestamp(end - 1, TZ)
        s = datetime.fromtimestamp(start, TZ)
        self.week_label = f"Week {s.isocalendar()[1]}, {s.day} {s:%b} to {self.end.day} {self.end:%b %Y}"


def ec_owner_name(owner):
    """A theater's or command's name, for a page reference before the book numbers it."""
    from piquet.warroom import theaters_all  # imported when called: defined in a sibling module
    from piquet.military import commands_all  # imported when called: defined in a sibling module
    if owner.startswith("c:"):
        c = next((c for c in commands_all() if c.get("id") == owner[2:]), None)
        return (c or {}).get("name") or owner[2:].upper()
    t = next((t for t in theaters_all() if t.get("id") == owner), None)
    return (t or {}).get("name") or owner


def ec_pref(x, y, owner, key, size=12, anchor="start", weight=700, fill=EP_NAVY, label=""):
    """A reference to the page that tells a pair's encounters: its name here (label, else the theater's), its page
    number once the book is put together (lib_page_svg fills data-pref)."""
    if not owner:
        return ep_tx(x, y, "–", size, weight, EP_MUTED, anchor, EP_GN)
    nm = label or ec_owner_name(owner)
    if len(nm) > 18:
        nm = re.split(r" and |:| \(", nm)[0][:18]
    return ep_tx(x, y, nm, size, weight, fill, anchor, EP_GN, extra=f'data-pref="{ep_e(owner)}|{ep_e(key)}"')


def ec_act_pref(x, y, p, size=12, anchor="start", weight=700, fill=EP_NAVY):
    """The page a pair of the tally is told on: its actor's encounter pages in the Events chapter (Taiwan's own when
    Taiwan answered), else its theater's."""
    from piquet.ecactors import EC_ACTOR, ec_actor_of  # imported when called: defined later
    from piquet.encounters import ec_prose_page  # imported when called: defined in a sibling module
    act = ec_actor_of(p["a"], p["b"])
    if act and ec_prose_page(f"act-{act}"):
        return ec_pref(x, y, TH_OWNER, f"ecact-{act}", size, anchor, weight, fill, label=EC_ACTOR[act][1])
    return ec_pref(x, y, p["theater"], "encounters", size, anchor, weight, fill)


EC_TALLY_SRC = ("Piquet's count of the encounter records it holds: one record per stated encounter (a government's own release, the other side's "
                "statement, or a news report no record covers); Taiwan's daily reports one record a day for the ADIZ and one for the median line.")


def lay_ec_tally(start, end, no):
    """The tally: who met whom this year (a grid, darker for more, each cell with its page), then every pair's ledger:
    this week, this year, since 1990, the most serious kind and the page with the details."""
    from piquet.encounters import ec_tally, EC_PRESSURE  # imported when called: defined in a sibling module
    last = datetime.fromtimestamp(end - 1, TZ).date()
    T = ec_tally(last)
    if not T:
        raise EncSkip("No close encounters held.")
    srcs = []
    D = _EcD(start, end)

    def body(y):
        o = []
        yr = last.year
        tot_y, tot_w = sum(p["year"] for p in T), sum(p["week"] for p in T)
        n_y = sum(1 for p in T if p["year"])          # the pairs with a record this year, not every pair since 1990
        g, _ = ep_fit(36, y, EP_W - 72, 44, f"{tot_y:,} encounter records so far in {yr} between {n_y} pairs; {tot_w:,} this week. Each pair's details are on the page named.",
                      16, 600, EP_INK, maxlines=2)
        o.append(g)
        srcs.append((f"Encounter records, {yr}", f"{tot_y:,}", "Piquet's count of the encounter records it holds", ""))
        srcs.append(("Encounter records, this week", f"{tot_w:,}", "Piquet's count of the encounter records it holds", ""))
        srcs.append((f"Pairs with encounter records, {yr}", f"{n_y}", "Piquet's count of the encounter records it holds", ""))
        y += 52
        cols = [s for s in EC_PRESSURE if any(p["b"] == s for p in T)][:5]
        rows_ = []
        for p in T:
            if p["a"] not in rows_ and p["b"] in cols:
                rows_.append(p["a"])
        rows_ = rows_[:12]
        if cols and rows_:
            o.append(ep_tx(36, y + 15, f"Who met whom in {yr}", 15, 800, EP_NAVY, font=EP_GN))
            y += 26
            lw, cw, ch = 170, min(150, (EP_W - 72 - 170) / len(cols)), 34
            for j, c in enumerate(cols):
                o.append(ep_tx(36 + lw + j * cw + cw / 2, y + 14, c, 12.5, 800, EP_INK, "middle", EP_GN))
            y += 22
            hi = max([p["year"] for p in T] + [1])
            for i, a in enumerate(rows_):
                ry = y + i * (ch + 3)
                o.append(ep_tx(36, ry + ch / 2 + 5, a, 13, 600, EP_INK, font=EP_GN))
                for j, c in enumerate(cols):
                    p = next((p for p in T if p["a"] == a and p["b"] == c), None)
                    cx = 36 + lw + j * cw
                    if not p:
                        o.append(f'<rect x="{cx + 2:.1f}" y="{ry}" width="{cw - 4:.1f}" height="{ch}" fill="{EP_CARD}"/>')
                        continue
                    k = p["year"] / hi
                    fill = "#F6E3E1" if k < .02 else "#F0A79F" if k < .15 else "#D93A2B" if k < .5 else "#7A1D14"
                    ink = "#FFFFFF" if k >= .15 else EP_INK
                    o.append(f'<rect x="{cx + 2:.1f}" y="{ry}" width="{cw - 4:.1f}" height="{ch}" fill="{fill}"/>')
                    o.append(ep_tx(cx + cw / 2, ry + 15, f"{p['year']:,}" if p["year"] else f"{p['all']:,} held", 13, 800, ink, "middle", EP_GN))
                    o.append(ec_act_pref(cx + cw / 2, ry + 28, p, 10, "middle", 600, ink))
                    srcs.append((f"{a} and {c}: {yr}", f"{p['year']:,}", EC_COUNT_SRC, ""))
            y += len(rows_) * (ch + 3) + 16
        # the ledger
        o.append(ep_tx(36, y + 15, "Every pair", 15, 800, EP_NAVY, font=EP_GN))
        y += 26
        X = (36, 330, 400, 480, 580, 740)
        for x_, h_ in zip(X, ("Pair", "Week", str(yr), "Since 1990", "Most serious", "Details")):
            o.append(ep_tx(x_, y + 12, h_, 11.5, 800, EP_SLATE, font=EP_GN))
        y += 18
        for p in T:
            if y + 22 > EC_BODY_END:
                break
            o.append(f'<line x1="36" y1="{y}" x2="{EP_W - 36}" y2="{y}" stroke="{EP_LINE}" stroke-width=".8"/>')
            g, _ = ep_fit(X[0], y + 3, X[1] - X[0] - 8, 18, f"{p['a']} and {p['b']}", 12.5, 700, EP_INK, maxlines=1)
            o.append(g)
            o.append(ep_tx(X[1], y + 16, f"{p['week']:,}" if p["week"] else "–", 12.5, 400, EP_INK, font=EP_GN)
                     + ep_tx(X[2], y + 16, f"{p['year']:,}" if p["year"] else "–", 12.5, 700, EP_INK, font=EP_GN)
                     + ep_tx(X[3], y + 16, f"{p['all']:,}", 12.5, 400, EP_INK, font=EP_GN))
            g, _ = ep_fit(X[4], y + 3, X[5] - X[4] - 8, 18, p["worst_name"], 12, 400, EP_INK, maxlines=1)
            o.append(g)
            o.append(ec_act_pref(X[5], y + 16, p, 12))
            srcs.extend([(f"{p['a']} and {p['b']}: this week", f"{p['week']:,}", EC_COUNT_SRC, ""),
                         (f"{p['a']} and {p['b']}: {yr}", f"{p['year']:,}", EC_COUNT_SRC, ""),
                         (f"{p['a']} and {p['b']}: since 1990", f"{p['all']:,}", EC_COUNT_SRC, "")])
            y += 22
        o.append(ep_tx(36, min(y + 18, EC_BODY_END + 4), "A dash means none held, not none happened.", 11.5, 400, EP_MUTED, font=EP_GN, style="italic"))
        return "".join(o)
    return ep_frame_house(D, "Close encounters: the tally", body, EC_TALLY_SRC, no), srcs


def lay_ec_cards(start, end, no):
    """Pair by pair since 1990: one card for each, its records this year large, a line of its records each year, its
    latest encounter, and the page with the details."""
    from piquet.encounters import ec_tally  # imported when called: defined in a sibling module
    last = datetime.fromtimestamp(end - 1, TZ).date()
    T = [p for p in ec_tally(last) if p["all"]][:8]
    if len(T) < 2:
        raise EncSkip("Fewer than two pairs held.")
    srcs = []
    D = _EcD(start, end)

    def body(y):
        o = []
        cols, gap = 2, 14
        cw = (EP_W - 72 - gap) / cols
        rows_ = math.ceil(len(T) / cols)
        ch = min(250, (EC_BODY_END - y - (rows_ - 1) * gap) / rows_)
        for i, p in enumerate(T):
            cx, cy = 36 + (i % cols) * (cw + gap), y + (i // cols) * (ch + gap)
            o.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cw:.1f}" height="{ch:.1f}" fill="{EP_CARD}" stroke="{EP_LINE}"/>')
            o.append(ep_rflag(p["a"], cx + 18, cy + 18, 9) + ep_rflag(p["b"].split("/")[0], cx + 38, cy + 18, 9))
            g, _ = ep_fit(cx + 54, cy + 8, cw - 64, 20, f"{p['a']} and {p['b']}", 14, 800, EP_INK, maxlines=1)
            o.append(g)
            o.append(ep_tx(cx + 12, cy + 64, f"{p['year']:,}", 34, 800, EP_INK, font=EP_GN)
                     + ep_tx(cx + 14 + len(f"{p['year']:,}") * 20, cy + 52, f"in {last.year}", 12, 600, EP_MUTED, font=EP_GN)
                     + ep_tx(cx + 14 + len(f"{p['year']:,}") * 20, cy + 66, f"{p['all']:,} since 1990", 12, 600, EP_MUTED, font=EP_GN))
            srcs.extend([(f"{p['a']} and {p['b']}: {last.year}", f"{p['year']:,}", EC_COUNT_SRC, ""), (f"{p['a']} and {p['b']}: since 1990", f"{p['all']:,}", EC_COUNT_SRC, "")])
            # records each year since 1990
            sx, sy, sw, sh = cx + 12, cy + 80, cw - 24, max(30, ch - 168)
            hi = max(p["series"].values()) or 1
            yrs = list(range(1990, last.year + 1))
            bw = sw / len(yrs)
            for k, yy in enumerate(yrs):
                v = p["series"].get(yy, 0)
                if v:
                    hh = max(1.5, sh * v / hi)
                    o.append(f'<rect x="{sx + k * bw:.1f}" y="{sy + sh - hh:.1f}" width="{max(1, bw - 1):.1f}" height="{hh:.1f}" fill="#D93A2B"/>')
            o.append(f'<line x1="{sx}" y1="{sy + sh}" x2="{sx + sw}" y2="{sy + sh}" stroke="{EP_RULE}" stroke-width=".8"/>'
                     + ep_tx(sx, sy + sh + 12, "1990", 10, 600, EP_MUTED, font=EP_GN) + ep_tx(sx + sw, sy + sh + 12, str(last.year), 10, 600, EP_MUTED, "end", EP_GN))
            g, _ = ep_fit(cx + 12, sy + sh + 18, cw - 24, 34, f"Most serious: {p['worst_name'].lower()}. Latest {datetime.fromisoformat(p['last']):%-d %b %Y}.",
                          11.5, 400, EP_INK, maxlines=2)
            o.append(g)
            o.append(ep_tx(cx + 12, cy + ch - 9, "Details:", 11.5, 600, EP_MUTED, font=EP_GN) + ec_act_pref(cx + 66, cy + ch - 9, p, 12))
        return "".join(o)
    return ep_frame_house(D, "Close encounters: pair by pair since 1990", body, EC_TALLY_SRC, no), srcs


EC_NATO_BOX = (-28.0, 34.0, 50.0, 74.0)


def lay_ec_nato(start, end, no):
    """Russia and NATO since 1990: records each year across four periods, then each period on its own map with its
    most serious encounters numbered and told."""
    from piquet.encounters import ec_nato, EC_ERAS, EC_KINDS  # imported when called: defined in a sibling module
    last = datetime.fromtimestamp(end - 1, TZ).date()
    R = ec_nato(last)
    if not R:
        raise EncSkip("No encounter between Russia and a NATO member held.")
    srcs = []
    D = _EcD(start, end)
    order = {k: i for i, (k, _n, _rx) in enumerate(EC_KINDS)}

    def body(y):
        o = []
        g, _ = ep_fit(36, y, EP_W - 72, 44, f"{len(R):,} encounter records between Russia and NATO's members held since 1990; "
                      f"{sum(r['day'][:4] == str(last.year) for r in R):,} in {last.year}. A year with nothing held is left blank, never counted as none.", 15.5, 600, EP_INK, maxlines=2)
        o.append(g)
        srcs.append(("Russia and NATO: records since 1990", f"{len(R):,}", EC_COUNT_SRC, ""))
        y += 50
        yrs = list(range(1990, last.year + 1))
        by = {yy: [r for r in R if int(r["day"][:4]) == yy] for yy in yrs}
        hi = max([len(v) for v in by.values()] + [1])
        bx, bw, top, base = 36, (EP_W - 72) / len(yrs), y + 22, y + 170
        for k, yy in enumerate(yrs):
            v = by[yy]
            if v:
                hh = (base - top) * len(v) / hi
                hd = (base - top) * sum(r["danger"] for r in v) / hi
                o.append(f'<rect x="{bx + k * bw + 1:.1f}" y="{base - hh:.1f}" width="{bw - 2:.1f}" height="{hh - hd:.1f}" fill="#2A4F9E"/>'
                         f'<rect x="{bx + k * bw + 1:.1f}" y="{base - hd:.1f}" width="{bw - 2:.1f}" height="{hd:.1f}" fill="#C8102E"/>'
                         + ep_tx(bx + k * bw + bw / 2, base - hh - 3, str(len(v)), 10, 700, EP_INK, "middle", EP_GN))
                srcs.append((f"Russia and NATO: records, {yy}", str(len(v)), EC_COUNT_SRC, ""))
            if yy % 5 == 0:
                o.append(ep_tx(bx + k * bw + bw / 2, base + 14, str(yy), 11, 600, EP_MUTED, "middle", EP_GN))
        for a, _b, nm in EC_ERAS:
            xx = bx + (a - 1990) * bw
            o.append(f'<line x1="{xx:.1f}" y1="{y + 4}" x2="{xx:.1f}" y2="{base}" stroke="#C8102E" stroke-width=".8" stroke-dasharray="3 2"/>'
                     + ep_tx(xx + 3, y + 14, str(a), 11, 800, EP_INK, font=EP_GN))
        o.append(f'<line x1="36" y1="{base}" x2="{EP_W - 36}" y2="{base}" stroke="{EP_RULE}" stroke-width="1"/>')
        y = base + 26
        eras = [(a, b, nm, [r for r in R if a <= int(r["day"][:4]) <= b]) for a, b, nm in EC_ERAS]
        empty = [nm.split(":")[0] for a, b, nm, er in eras if not er]
        eras = [e for e in eras if e[3]]
        if empty:
            o.append(ep_tx(36, y + 12, f"None held yet for {', '.join(empty)}.", 12.5, 400, EP_MUTED, font=EP_GN, style="italic"))
            y += 24
        cols = 1 if len(eras) == 1 else 2
        gap = 14
        cw = (EP_W - 72 - (cols - 1) * gap) / cols
        nrow = math.ceil(len(eras) / cols)
        # each period's most serious encounters and their dated lines; each row as tall as its lines need, the maps
        # sharing what is left so the page has no gap
        def era_lines(er):
            key = sorted(er, key=lambda r: (order.get(r["kind"], 99), r["day"]))[:4]
            key = [dict(r, n=j + 1, col="#C8102E" if r["danger"] else "#2A4F9E") for j, r in enumerate(key)]
            return [(r, ep_wrap(f"{datetime.fromisoformat(r['day']):%-d %b %Y}: {r['side_a']}. {r.get('story') or r.get('title')}", 11.5, cw - 22, .52)[:3]) for r in key]
        told = [era_lines(e[3]) for e in eras]
        need = [max(sum(len(ls) * 14 + 4 for _r, ls in told[k]) for k in range(r0, min(r0 + cols, len(eras)))) for r0 in range(0, len(eras), cols)]
        mh = max(110, min(420 if nrow == 1 else 300, (EC_BODY_END - y - (nrow - 1) * gap - sum(need) - nrow * 30) / max(1, nrow)))
        ry = y
        for row, r0 in enumerate(range(0, len(eras), cols)):
            for i in range(r0, min(r0 + cols, len(eras))):
                a, b, nm, er = eras[i]
                cx = 36 + (i % cols) * (cw + gap)
                o.append(ep_tx(cx, ry + 14, f"{nm}: {len(er):,} held", 13, 800, EP_NAVY, font=EP_GN))
                o.append(ec_pin_map(cx, ry + 20, cw, mh, [r for r, _ls in told[i]], box=EC_NATO_BOX))
                ly = ry + 26 + mh
                for r, lines in told[i]:
                    if ly + len(lines) * 14 > EC_BODY_END:
                        break
                    o.append(ep_pin_num(cx + 8, ly + 8, r["n"], r["col"], r=8))
                    o += [ep_tx(cx + 20, ly + 12 + k * 14, l_, 11.5, 400, EP_INK, font=EP_GN) for k, l_ in enumerate(lines)]
                    srcs.extend(ec_src_rows(r))
                    ly += len(lines) * 14 + 4
            ry += 30 + mh + need[row] + gap
        return "".join(o)
    return ep_frame_house(D, "Russia and NATO: close encounters since 1990", body, EC_TALLY_SRC + " Natural Earth.", no), srcs


def lay_ec_allies(start, end, no):
    """Russia and NATO, ally by ally: a row for each member, years across (a cell's shade its records that year), its
    records in all, and its latest encounter told."""
    from piquet.encounters import ec_nato  # imported when called: defined in a sibling module
    last = datetime.fromtimestamp(end - 1, TZ).date()
    R = ec_nato(last)
    allies = {}
    for r in R:
        allies.setdefault(r["side_a"], []).append(r)
    if len(allies) < 2:
        raise EncSkip("Fewer than two NATO members with records held.")
    srcs = []
    D = _EcD(start, end)
    al = sorted(allies.items(), key=lambda kv: -len(kv[1]))[:16]

    def body(y):
        o = []
        yrs = list(range(1990, last.year + 1))
        lw = 150
        cw = (EP_W - 72 - lw - 50) / len(yrs)
        for k, yy in enumerate(yrs):
            if yy % 5 == 0:
                o.append(ep_tx(36 + lw + k * cw + cw / 2, y + 12, str(yy), 10.5, 600, EP_MUTED, "middle", EP_GN))
        y += 18
        hi = max([sum(1 for r in rs if int(r["day"][:4]) == yy) for _a, rs in al for yy in yrs] + [1])
        for a, rs in al:
            o.append(ep_tx(36, y + 13, a, 12.5, 700, EP_INK, font=EP_GN))
            for k, yy in enumerate(yrs):
                v = sum(1 for r in rs if int(r["day"][:4]) == yy)
                if v:
                    t = v / hi
                    col = "#C9D6EF" if t < .2 else "#7E9ED8" if t < .5 else "#2A4F9E"
                    o.append(f'<rect x="{36 + lw + k * cw + .5:.1f}" y="{y + 2}" width="{max(1, cw - 1):.1f}" height="16" fill="{col}"/>')
                else:
                    o.append(f'<rect x="{36 + lw + k * cw + .5:.1f}" y="{y + 2}" width="{max(1, cw - 1):.1f}" height="16" fill="{EP_CARD}"/>')
            o.append(ep_tx(EP_W - 36, y + 14, f"{len(rs):,}", 12.5, 800, EP_INK, "end", EP_GN))
            srcs.append((f"{a} and Russia: records since 1990", f"{len(rs):,}", EC_COUNT_SRC, ""))
            y += 22
        y += 18
        o.append(ep_tx(36, y + 15, "Each member's latest", 15, 800, EP_NAVY, font=EP_GN))
        y += 26
        for a, rs in al:
            r = rs[-1]
            lines = ep_wrap(f"{a}, {datetime.fromisoformat(r['day']):%-d %b %Y}: {r.get('story') or r.get('title')} ({r.get('stated_by')})", 12.5, EP_W - 72, .52)[:3]
            if y + len(lines) * 16 > EC_BODY_END:
                break
            o += [ep_tx(36, y + 13 + k * 16, l_, 12.5, 400, EP_INK, font=EP_GN) for k, l_ in enumerate(lines)]
            srcs.extend(ec_src_rows(r))
            y += len(lines) * 16 + 6
        # what is left: the rest, newest first
        rest = [r for r in reversed(R) if r is not None and all(r is not rs[-1] for _a, rs in al)]
        if rest and EC_BODY_END - y > 60:
            o.append(ep_tx(36, y + 18, "Earlier records", 15, 800, EP_NAVY, font=EP_GN))
            y += 28
            for r in rest:
                lines = ep_wrap(f"{datetime.fromisoformat(r['day']):%-d %b %Y}, {r['side_a']}: {r.get('story') or r.get('title')}", 12, EP_W - 72, .52)[:2]
                if y + len(lines) * 15 > EC_BODY_END:
                    break
                o += [ep_tx(36, y + 12 + k * 15, l_, 12, 400, EP_INK, font=EP_GN) for k, l_ in enumerate(lines)]
                srcs.extend(ec_src_rows(r))
                y += len(lines) * 15 + 4
        return "".join(o)
    return ep_frame_house(D, "Russia and NATO: ally by ally", body, EC_TALLY_SRC, no), srcs


# The Events chapter's encounter pages: (key, title, prose page, layout), in their order in the chapter.
EC_EVENT_PAGES = (("ectally", "Close encounters: the tally", "tally", lay_ec_tally), ("eccards", "Close encounters: pair by pair", "tally", lay_ec_cards),
                  ("ecnato", "Russia and NATO since 1990", "nato", lay_ec_nato), ("ecallies", "Russia and NATO: ally by ally", "nato", lay_ec_allies))
