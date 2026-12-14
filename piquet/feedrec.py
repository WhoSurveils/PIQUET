"""The stored record a feed figure was read from, attached to its claim in issue.json so PIQB checks the printed
value against the feed's own row rather than passing it on the citation alone.

Each lookup reads the feed's raw store by the claim's key (country, mission, donor, supplier, day) and writes that
row out as text. It never takes the number from the page drawer, so a drawer that printed the wrong row, field or
sum shows up as a mismatch. A claim whose row cannot be found gets no record and stays citation-only.

Feeds covered: DMDC personnel, UN Peacekeeping, SIPRI arms transfers, SIPRI military spending, the Kiel tracker
and the Security Council's meetings. IODA (hours worked out from alert times) and ISW (Piquet's own history file)
have no stored value to compare a figure with."""
import re
from datetime import date

from piquet.core import kv_get


def _n(v):
    return f"{v:,.0f}"


def rec_dmdc(c):
    m = re.fullmatch(r"U\.S\. assigned \(permanent\), (.+)", c.get("figure") or "")
    if not m:
        return ""
    off = kv_get("dep_off") or {}
    r = next((x for x in off.get("dmdc") or [] if x.get("where") == m.group(1)), None)
    if not r:
        return ""
    return (f"DMDC Location Report, as of {r.get('asof') or off.get('dmdc_asof', '')}. U.S. assigned (permanent), {r['where']}: "
            f"{_n(r['count'])} active duty ({r.get('detail') or ''}). Guard and Reserve {_n(r.get('guard') or 0)}; civilians {_n(r.get('civ') or 0)}.")


def rec_un(c):
    m = re.search(r"\(([A-Z][A-Z0-9-]{2,})\)\s*$", c.get("figure") or "")
    if not m:
        return ""
    off = kv_get("dep_off") or {}
    r = next((x for x in off.get("un") or [] if x.get("mission") == m.group(1)), None)
    if not r:
        return ""
    return (f"UN Peacekeeping uniformed personnel, as of {off.get('un_asof', '')}. United Nations troops in {r['where']} ({r['mission']}): "
            f"{_n(r['count'])} uniformed personnel. {r.get('detail') or ''}")


ARMS_RX = re.compile(r"Arms to (?P<to>[^,(]+?)(?: \(SIPRI: (?P<sipri>.+?)\))?, .*? from (?P<sup>.+), (?P<lo>\d{4}) to (?P<hi>\d{4})")


def rec_arms(c):
    m = ARMS_RX.fullmatch(c.get("figure") or "")
    if not m:
        return ""
    from piquet.balance import bal_db  # imported when called: defined later
    from piquet.encpages import ep_tiv  # imported when called: the same rounding the page prints
    to = m.group("sipri") or m.group("to")
    r = bal_db().execute("SELECT SUM(v.tiv), COUNT(DISTINCT d.id) FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal "
                         "WHERE (d.recipient=? OR d.recipient_name=?) AND (d.supplier=? OR d.supplier_name=?) AND v.year BETWEEN ? AND ?",
                         (to, to, m.group("sup"), m.group("sup"), int(m.group("lo")), int(m.group("hi")))).fetchone()
    if not r or not r[0]:
        return ""
    # The record's own words, not the figure's: "not a party" beside the number would read as a negation.
    return (f"SIPRI Arms Transfers Database, deliveries. Arms to {to} from {m.group('sup')}, {m.group('lo')} to {m.group('hi')}: {ep_tiv(r[0])} TIV m, "
            f"summed over {r[1]} deal{'s' if r[1] != 1 else ''} in the register.")


MILEX_RX = re.compile(r"(?P<c>.+): military spending, (?:(?P<gdp>share of GDP), )?(?P<yr>\d{4})")


def rec_milex(c):
    m = MILEX_RX.fullmatch(c.get("figure") or "")
    if not m:
        return ""
    from piquet.balance import bal_db  # imported when called: defined later
    got = dict(bal_db().execute("SELECT measure, value FROM bal_fig WHERE country=? AND year=? AND measure IN ('usd_const','usd_cur','gdp_share')",
                                (m.group("c"), int(m.group("yr")))).fetchall())
    if m.group("gdp"):
        if got.get("gdp_share") is None:
            return ""
        return f"SIPRI Military Expenditure Database. {c['figure']}: {got['gdp_share']:.1f}%."
    if got.get("usd_const") is None:
        return ""
    cur = f" (current US$: ${got['usd_cur'] / 1000:.1f} bn)" if got.get("usd_cur") is not None else ""
    return f"SIPRI Military Expenditure Database, constant US$. {c['figure']}: ${got['usd_const'] / 1000:.1f} bn{cur}."


def rec_kiel(c):
    m = re.fullmatch(r"Aid to Ukraine(?: from |, )(.+)", c.get("figure") or "")
    if not m:
        return ""
    from piquet.balance import aid_db  # imported when called: defined later
    want = m.group(1)
    rows = [r for r in aid_db().execute("SELECT donor, kind, committed, allocated, donor_name FROM aid_kiel")
            if want in (r[0], r[4]) or (want == "EU institutions" and r[0].startswith("EU ("))]
    if not rows and want == "all donors":
        rows = aid_db().execute("SELECT donor, kind, committed, allocated, donor_name FROM aid_kiel").fetchall()
        com, alloc = sum(r[2] for r in rows), sum(r[3] for r in rows)
        return (f"Kiel Institute Ukraine Support Tracker, Country Summary ($). {c['figure']}: ${round(alloc / 1000, 1):g} bn allocated "
                f"of ${round(com / 1000, 1):g} bn committed, summed over {len({r[0] for r in rows})} donors' rows.")
    if not rows:
        return ""
    com, alloc = sum(r[2] for r in rows), sum(r[3] for r in rows)
    kinds = "; ".join(f"{r[1]} ${r[3] / 1000:g} bn of ${r[2] / 1000:g} bn" for r in rows)
    return (f"Kiel Institute Ukraine Support Tracker, Country Summary ($). {c['figure']}: ${round(alloc / 1000, 1):g} bn allocated "
            f"of ${round(com / 1000, 1):g} bn committed, summed over its rows by kind ({kinds}).")


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def rec_unsc_week(c):
    """A week's meeting count ("Meetings, week of 14 Sep 2026"), counted again from the stored meetings."""
    from datetime import datetime, timedelta
    m = re.fullmatch(r"Meetings, week of (\d{1,2} [A-Z][a-z]{2} \d{4})", c.get("figure") or "")
    if not m:
        return ""
    d0 = datetime.strptime(m.group(1), "%d %b %Y").date()
    from piquet.signals import unsc_db  # imported when called: defined later
    rows = unsc_db().execute("SELECT rec FROM unsc_meet WHERE day BETWEEN ? AND ? ORDER BY day",
                             (d0.isoformat(), (d0 + timedelta(days=6)).isoformat())).fetchall()
    return (f"UN Security Council meetings (Dag Hammarskjöld Library). Meetings, week of {m.group(1)}: {len(rows)} "
            f"({', '.join(r[0] for r in rows) or 'none'}).")


def rec_unsc(c):
    if (c.get("figure") or "").startswith("Meetings, week of "):
        return rec_unsc_week(c)
    m = re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2})", c.get("figure") or "")
    y = re.search(r"/meetings/(\d{4})", c.get("url") or "")
    if not m or not y:
        return ""
    yr, dd, wd = int(y.group(1)), int(m.group(2)), WEEKDAYS.index(m.group(1))
    days = []
    for yy in (yr - 1, yr):        # a week's first days can fall in the year before the page's
        for mm in range(1, 13):
            try:
                d = date(yy, mm, dd)
            except ValueError:
                continue
            if d.weekday() == wd:
                days.append(d.isoformat())
    from piquet.signals import unsc_db  # imported when called: defined later
    rows = unsc_db().execute(f"SELECT rec, day, topic FROM unsc_meet WHERE day IN ({','.join('?' * len(days))}) ORDER BY day", days).fetchall() if days else []
    if not rows:
        return ""
    return "UN Security Council meetings (Dag Hammarskjöld Library). " + " ".join(f"{r[1]}, {r[0]}: {r[2]}." for r in rows)


RECORDS = {"DMDC personnel reports": rec_dmdc, "UN Peacekeeping uniformed personnel (open data)": rec_un,
           "SIPRI Arms Transfers Database": rec_arms, "SIPRI Military Expenditure Database": rec_milex,
           "Kiel Institute Ukraine Support Tracker": rec_kiel, "UN Security Council meetings (Dag Hammarskjöld Library)": rec_unsc}


def feed_record(c):
    """The stored row behind a feed claim, as text, or "" (a Piquet sum, another feed, or a row not found)."""
    from piqb.engine import feed_of  # imported when called: the same feed list PIQB checks
    if str(c.get("source") or "").startswith("Piquet"):
        return ""
    fn = RECORDS.get(feed_of(c.get("url")))
    if not fn:
        return ""
    try:
        return fn(c)
    except Exception:
        return ""


def js_listing(c):
    """The title a Japan Joint Staff Office release has on the office's own press list (its types are named there,
    not in the PDF's text), as Piquet saved it when it read the list, or ""."""
    u = str(c.get("url") or "")
    if "mod.go.jp/js/pdf/" not in u:
        return ""
    from piquet.signals import pla_db  # imported when called: defined later
    r = pla_db().execute("SELECT title, day FROM pla_js WHERE url=?", (u,)).fetchone()
    return f"Japan Joint Staff Office press list, {r[1]}: {r[0]}" if r and r[0] else ""


def attach_records(claims):
    """Puts each feed claim's stored record on it; returns how many got one."""
    n = 0
    for c in claims:
        try:
            lst = js_listing(c)
        except Exception:
            lst = ""
        if lst:
            c["listing"] = lst
        rec = feed_record(c)
        if rec:
            c["record"] = rec
            n += 1
    return n
