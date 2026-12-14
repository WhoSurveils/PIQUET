"""PROSE's encounter pages by actor, in the Events chapter: China, Russia, NATO, the United States and Taiwan since
1990. Each actor opens with an overview (records each year, routine daily records counted, the pairs, and a map panel
per region with every record numbered), then log pages until every record is told. A log page opens with maps of its
own records, so each record has its marker on the page that tells it, then its dated lines: day, month and year, the
pair, the full story and who stated it.

Routine daily records (Taiwan's daily ADIZ and median-line reports, Japan Joint Staff transits) are counted in the
yearly figures; only the last seven days of them are told one by one. Imported by encpages when the book is built."""
from datetime import datetime, timedelta
from piquet.ecpages import *  # noqa: F401,F403
from piquet.ecpages import _EcD  # noqa: F401  (underscored: not in the star-import)

# (key, name, its adjective, which records are its own)
EC_ACTORS = (
    ("china", "China", "Chinese", lambda r: r["side_b"] in ("China", "China/Russia") or r["side_a"] == "China"),
    ("russia", "Russia", "Russian", lambda r: r["side_b"] in ("Russia", "China/Russia") or r["side_a"] == "Russia"),
    # NATO: any member against Russia (joint patrols included); members other than the United States against China (the
    # United States' own encounters with China are told on its pages)
    ("nato", "NATO", "NATO members'", lambda r: r["side_a"] in _nato() and (r["side_b"] in ("Russia", "China/Russia")
                                                                            or (r["side_b"] == "China" and r["side_a"] != "United States"))),
    ("us", "United States", "U.S.", lambda r: "United States" in (r["side_a"], r["side_b"])),
    ("taiwan", "Taiwan", "Taiwan's", lambda r: r["side_a"] == "Taiwan"),
)
EC_ACTOR = {a[0]: a for a in EC_ACTORS}
EC_ROUTINE_SRC = ("taiwan-mnd", "japan-js")

# Map panels: a record goes on the first region that holds its point; one no region holds gets a panel fitted to it.
EC_REGIONS = (
    ("Middle East and the eastern Mediterranean", (25.0, 12.0, 65.0, 42.0)),
    ("Europe and the North Atlantic", (-30.0, 34.0, 45.0, 72.0)),
    ("East Asia and the western Pacific", (98.0, -2.0, 165.0, 52.0)),
    ("Alaska, the Arctic and North America", (-180.0, 45.0, -115.0, 78.0)),
)
EC_ACT_MAP_H = 250        # a log page's map band
EC_ACT_LOG_W = EP_W - 72


def _nato():
    from piquet.encounters import EC_NATO  # imported when called: defined in a sibling module
    return EC_NATO


def ec_routine(r):
    """A routine daily record: a daily report's ADIZ entry or transit, not an airspace or waters breach or anything
    danger close."""
    from piquet.encounters import EC_DANGER  # imported when called: defined in a sibling module
    return r.get("source") in EC_ROUTINE_SRC and r.get("kind") not in EC_DANGER + ("airspace", "waters")


def ec_region(r):
    p = ec_where(r)
    if not p:
        return None
    la, lo = p
    for nm, (x0, y0, x1, y1) in EC_REGIONS:
        if x0 <= lo <= x1 and y0 <= la <= y1:
            return nm
    return "Elsewhere"


def ec_actor_of(a, b):
    """The actor page a pair is told on: Taiwan's own when Taiwan answered, else the side whose craft it was."""
    if a == "Taiwan":
        return "taiwan"
    if b in ("China", "China/Russia"):
        return "china"
    if b == "Russia":
        return "russia"
    if "United States" in (a, b):
        return "us"
    return ""


def ec_actor_data(key, end):
    """An actor's records since 1990 to end (a date): {told: numbered, oldest first; routine: {year: n}; week_from}."""
    from piquet.encounters import ec_all_since  # imported when called: defined in a sibling module
    mine = EC_ACTOR[key][3]
    rows = [r for r in ec_all_since(end) if mine(r)]
    w0 = (end - timedelta(days=6)).isoformat()
    told, routine = [], {}
    for r in rows:
        if ec_routine(r):
            y = int(r["day"][:4])
            routine[y] = routine.get(y, 0) + 1
            if r["day"] < w0:
                continue
        told.append(r)
    told = [dict(r, n=i + 1, col=ec_col(r.get("side_b"))) for i, r in enumerate(sorted(told, key=lambda r: (r["day"], r.get("id") or "")))]
    return {"told": told, "routine": routine, "week_from": w0}


def ec_act_pages(told):
    """The told records split into log pages: each page's rows, as many as fit under its map band."""
    room = EC_BODY_END - (132 + EC_ACT_MAP_H + 14)
    out, i = [], 0
    while i < len(told):
        n = max(1, ec_log_fits(told[i:], EC_ACT_LOG_W, room))
        out.append(told[i:i + n])
        i += n
    return out


def ec_region_maps(x, y, w, h, rows, gap=12):
    """A map panel for each region the rows fall in, side by side (two rows of panels when there are more than
    three), each record numbered at its place. Returns svg."""
    by = {}
    for r in rows:
        g = ec_region(r)
        if g:
            by.setdefault(g, []).append(r)
    if not by:
        return ""
    order = [nm for nm, _b in EC_REGIONS if nm in by] + (["Elsewhere"] if "Elsewhere" in by else [])
    # Panels: on a tall map area, a region holding most of the records takes the full width above the others; else
    # side by side (two rows when there are more than three).
    top = max(order, key=lambda nm: len(by[nm]))
    cells = []
    if len(order) > 1 and h >= 400 and len(by[top]) * 10 >= len(rows) * 6:
        rest = [nm for nm in order if nm != top]
        th = (h - gap) * .68
        cells.append((top, x, y, w, th))
        pw = (w - (len(rest) - 1) * gap) / len(rest)
        cells += [(nm, x + j * (pw + gap), y + th + gap, pw, h - th - gap) for j, nm in enumerate(rest)]
    else:
        per_row = len(order) if len(order) <= 3 else (len(order) + 1) // 2
        nrow = (len(order) + per_row - 1) // per_row
        ph = (h - (nrow - 1) * gap) / nrow
        for i, nm in enumerate(order):
            k, j = divmod(i, per_row)
            cnt = min(per_row, len(order) - k * per_row)
            pw = (w - (cnt - 1) * gap) / cnt
            cells.append((nm, x + j * (pw + gap), y + k * (ph + gap), pw, ph))
    o = []
    for nm, px, py, pw, ph in cells:
        box = dict(EC_REGIONS).get(nm)
        rs = by[nm]
        if box:
            # the region's frame shrunk round its records (kept wide enough to read where it is)
            pts = [ec_where(r) for r in rs]
            fit = ep_fit_box(pts, pw, ph, (6.0, 4.0))
            box = (max(box[0], fit[0]), max(box[1], fit[1]), min(box[2], fit[2]), min(box[3], fit[3]))
            if box[2] - box[0] < 8 or box[3] - box[1] < 5:
                box = fit
            # both frames hold every record, so their overlap does too; widened back to the panel's shape, the map
            # (which covers its panel) crops none of them
            box = ep_fit_box([(box[1], box[0]), (box[3], box[2])], pw, ph, (0.0, 0.0))
        o.append(ec_pin_map(px, py, pw, ph, rs, box=box, label=nm if len(order) > 1 else ""))
        o.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" fill="none" stroke="{EP_RULE}" stroke-width=".8"/>')
    return "".join(o)


def ec_act_years(x, y, w, h, told, routine, last, srcs, name):
    """Records each year since 1990: the told ones as bars (danger close in red), and under them the routine daily
    records each year as figures. Returns (svg, height used)."""
    yrs = list(range(1990, last.year + 1))
    o = [ep_tx(x, y + 15, f"{name}: encounters each year since 1990", 14.5, 800, EP_NAVY, font=EP_GN),
         f'<rect x="{x + w - 210}" y="{y + 4}" width="11" height="11" fill="#E07B00"/>' + ep_tx(x + w - 195, y + 14, "records", 11.5, 600, EP_INK, font=EP_GN)
         + f'<rect x="{x + w - 130}" y="{y + 4}" width="11" height="11" fill="#C8102E"/>' + ep_tx(x + w - 115, y + 14, "danger close", 11.5, 600, EP_INK, font=EP_GN)]
    by = {yy: [r for r in told if int(r["day"][:4]) == yy] for yy in yrs}
    hi = max([len(v) for v in by.values()] + [1])
    top, base, bw = y + 34, y + h - (54 if routine else 20), w / len(yrs)
    for k, yy in enumerate(yrs):
        v = by[yy]
        bx = x + k * bw
        if v:
            hh = (base - top) * len(v) / hi
            hd = (base - top) * sum(1 for r in v if r.get("danger")) / hi
            o.append(f'<rect x="{bx + 1:.1f}" y="{base - hh:.1f}" width="{bw - 2:.1f}" height="{hh - hd:.1f}" fill="#E07B00"/>'
                     f'<rect x="{bx + 1:.1f}" y="{base - hd:.1f}" width="{bw - 2:.1f}" height="{hd:.1f}" fill="#C8102E"/>'
                     + ep_tx(bx + bw / 2, base - hh - 3, str(len(v)), 10, 700, EP_INK, "middle", EP_GN))
            srcs.append((f"{name}: encounters told, {yy}", str(len(v)), EC_COUNT_SRC, ""))
        if yy % 5 == 0:
            o.append(ep_tx(bx + bw / 2, base + 13, str(yy), 10.5, 600, EP_MUTED, "middle", EP_GN))
    o.append(f'<line x1="{x}" y1="{base}" x2="{x + w}" y2="{base}" stroke="{EP_RULE}" stroke-width="1"/>')
    if routine:
        # the routine daily records each year as a slim grey band under the years, its total and busiest year said
        ry, rh = base + 20, 16
        rhi = max(routine.values())
        for k, yy in enumerate(yrs):
            v = routine.get(yy, 0)
            if v:
                hh = max(1.5, rh * v / rhi)
                o.append(f'<rect x="{x + k * bw + 1:.1f}" y="{ry + rh - hh:.1f}" width="{bw - 2:.1f}" height="{hh:.1f}" fill="#8A94A3"/>')
        top_y = max(routine, key=routine.get)
        tot = sum(routine.values())
        o.append(ep_tx(x, ry + rh + 13, f"Grey: routine daily records each year, {tot:,} in all; most in {top_y}, {rhi:,}.", 11, 600, EP_SLATE, font=EP_GN))
        srcs.append((f"{name}: routine daily records", f"{tot:,}", EC_COUNT_SRC, ""))
        srcs.append((f"{name}: routine daily records, {top_y}", f"{rhi:,}", EC_COUNT_SRC, ""))
    return "".join(o), h


def ec_act_pairs(x, y, w, told, srcs, name):
    """The pairs, most records first: flags, names, records since 1990 and the latest year. Returns (svg, h)."""
    pairs = {}
    for r in told:
        p = pairs.setdefault((r["side_a"], r["side_b"]), {"a": r["side_a"], "b": r["side_b"], "n": 0, "last": ""})
        p["n"] += 1
        p["last"] = max(p["last"], r["day"])
    ps = sorted(pairs.values(), key=lambda p: (-p["n"], p["a"]))[:8]
    if not ps:
        return "", 0
    o, cw = [], (w - 20) / 2
    for i, p in enumerate(ps):
        cx, cy = x + (i % 2) * (cw + 20), y + (i // 2) * 26
        o.append(ep_rflag(p["a"].split("/")[0], cx + 10, cy + 10, 9) + ep_rflag(p["b"].split("/")[0], cx + 30, cy + 10, 9))
        g, _ = ep_fit(cx + 46, cy, cw - 160, 22, f"{p['a']} and {p['b']}", 13, 700, EP_INK, maxlines=1)
        o.append(g)
        o.append(ep_tx(cx + cw - 88, cy + 15, f"{p['n']:,}", 14, 800, EP_INK, "end", EP_GN)
                 + ep_tx(cx + cw - 82, cy + 15, f"latest {p['last'][:4]}", 11, 400, EP_MUTED, font=EP_GN))
        srcs.append((f"{name}: {p['a']} and {p['b']} records told", f"{p['n']:,}", EC_COUNT_SRC, ""))
    return "".join(o), (len(ps) + 1) // 2 * 26


def ec_act_foot(told):
    who = []
    for r in told:
        s = (r.get("stated_by") or "").split(" (")[0]
        if s and s not in who:
            who.append(s)
    return ("; ".join(who[:6]) + ("; and others named on each line" if len(who) > 6 else "") + ". " if who else "") + \
        "Each record as its source states it, the other side's account labelled as its own; Natural Earth."


def lay_ec_actor(key, start, end, no):
    """An actor's overview page."""
    _k, name, adj, _f = EC_ACTOR[key]
    last = datetime.fromtimestamp(end - 1, TZ).date()
    A = ec_actor_data(key, last)
    told, routine = A["told"], A["routine"]
    if not told and not routine:
        raise EncSkip(f"No encounter held for {name}.")
    srcs = []
    D = _EcD(start, end)
    pages = ec_act_pages(told)

    def body(y):
        o = []
        nr = sum(routine.values())
        lead = (f"{len(told):,} encounters involving {name if key != 'nato' else 'NATO members'} held since 1990, each told on "
                f"{'the next page' if len(pages) == 1 else f'the next {len(pages)} pages'} with its date, source and place on the map")
        lead += f"; {nr:,} routine daily records counted by year, this week's told one by one." if nr else "."
        g, _ = ep_fit(36, y, EP_W - 72, 44, lead, 15.5, 600, EP_INK, maxlines=2)
        o.append(g)
        srcs.append((f"{name}: encounters told since 1990", f"{len(told):,}", EC_COUNT_SRC, ""))
        y += 52
        g, h = ec_act_years(36, y, EP_W - 72, 190, told, routine, last, srcs, name)
        o.append(g)
        y += h + 10
        g, h = ec_act_pairs(36, y, EP_W - 72, told, srcs, name)
        o.append(g)
        y += h + 12
        if EC_BODY_END - y > 120 and told:
            o.append(ep_tx(36, y + 14, "Where each happened (numbers match the log)", 14.5, 800, EP_NAVY, font=EP_GN))
            o.append(ec_region_maps(36, y + 22, EP_W - 72, EC_BODY_END - y - 22, told))
        return "".join(o)
    title = f"{name}: close encounters since 1990"
    return ep_frame_house(D, title, body, ec_act_foot(told), no), srcs


def lay_ec_actor_log(key, start, end, k, no):
    """An actor's log page k (1-based): maps of this page's records, then each told in full."""
    _k, name, _adj, _f = EC_ACTOR[key]
    last = datetime.fromtimestamp(end - 1, TZ).date()
    A = ec_actor_data(key, last)
    pages = ec_act_pages(A["told"])
    if k > len(pages):
        raise EncSkip("No records left for this page.")
    rows = pages[k - 1]
    srcs = []
    D = _EcD(start, end)

    def body(y):
        o = []
        log_h = sum(ec_row_h(r, EC_ACT_LOG_W) for r in rows)
        mh = max(EC_ACT_MAP_H, EC_BODY_END - y - 14 - log_h)         # the last page's maps take what its log leaves
        o.append(ec_region_maps(36, y, EP_W - 72, mh, rows))
        g, _n, _y = ec_log(36, y + mh + 14, EC_ACT_LOG_W, rows, EC_BODY_END, year=True)
        o.append(g)
        for r in rows:
            srcs.extend(ec_src_rows(r))
        return "".join(o)
    span = f"{rows[0]['day'][:4]}" + (f" to {rows[-1]['day'][:4]}" if rows[-1]["day"][:4] != rows[0]["day"][:4] else "")
    title = f"{name}: encounters {span}" + (f" ({k} of {len(pages)})" if len(pages) > 1 else "")
    return ep_frame_house(D, title, body, ec_act_foot(rows), no), srcs


def ec_actor_jobs(start, end):
    """The actor pages the book builds this week: (key, title, fn(no)) for each actor the PROSE card keeps, its
    overview and as many log pages as its records need."""
    from piquet.encounters import ec_prose_page  # imported when called: defined in a sibling module
    last = datetime.fromtimestamp(end - 1, TZ).date()
    jobs = []
    for key, name, _adj, _f in EC_ACTORS:
        if not ec_prose_page(f"act-{key}"):
            continue
        try:
            n = len(ec_act_pages(ec_actor_data(key, last)["told"]))
        except Exception as e:  # a store not made yet: the overview reports it
            log(f"encounter pages: {key}: {e}")
            n = 0
        jobs.append((f"ecact-{key}", f"{name}: close encounters since 1990", lambda no, key=key: lay_ec_actor(key, start, end, no)))
        for k in range(1, n + 1):
            jobs.append((f"ecact-{key}-{k}", f"{name}: encounters ({k} of {n})", lambda no, key=key, k=k: lay_ec_actor_log(key, start, end, k, no)))
    return jobs
