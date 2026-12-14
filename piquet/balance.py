"""The military balance from open data: defence spending (SIPRI), every major arms deal and its deliveries (SIPRI's
arms transfers register) and armed forces personnel (the World Bank, from IISS's published figures). Read once a
month once the reader has filled it the first time, each figure kept with its source and the year it is for.

No free source lists what each country fields today, so the deals give "delivered since" by kind instead: imports
received, never a count of what is in service.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, csv, hashlib, html, io, json, os, re, threading, time, traceback, zipfile
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
from datetime import datetime, timezone
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.cip import *  # noqa: F401,F403
from piquet.pages import *  # noqa: F401,F403
from piquet.reports import *  # noqa: F401,F403
from piquet.notify import *  # noqa: F401,F403
from piquet.settings import *  # noqa: F401,F403
from piquet.briefs import *  # noqa: F401,F403
from piquet.editions import *  # noqa: F401,F403
from piquet.traces import *  # noqa: F401,F403
from piquet.fingerprints import *  # noqa: F401,F403
from piquet.profiles import *  # noqa: F401,F403

_SHARED = set(globals())

# ================================================================ military balance: sources, names and kinds
# SIPRI's spending file and arms register and the World Bank's personnel files; each source's country names to
# Piquet's; weapon descriptions to the kinds deliveries are counted by.
MILEX_PAGE = "https://www.sipri.org/databases/milex"
AT_REGISTER = "https://atbackend.sipri.org/api/p/trades/trade-register-csv/?output=csv"
AT_PAGE = "https://armstransfers.sipri.org/"
WB_BULK = "https://api.worldbank.org/v2/en/indicator/{}?downloadformat=csv"
WB_PAGE = "https://data.worldbank.org/indicator/{}"
WB_IND = {"personnel": "MS.MIL.TOTL.P1", "personnel_share": "MS.MIL.TOTL.TF.ZS"}
BAL_FROM = 1990          # the first year of deliveries read
BAL_RECENT = 6           # each month the deliveries of the last six years are read again (SIPRI revises them)
BAL_MONTH = 30 * 86400
# Sizes on the wire, measured 2026-11-14: the milex page, its file, the register from 1990 and for six years, a World Bank file.
BAL_PAGE_MB, MILEX_MB, AT_ALL_MB, AT_RECENT_MB, WB_MB = 0.06, 0.92, 2.8, 0.62, 0.03

# SIPRI's sheets, by how their names start, to the measure each holds. Shares are kept as percent.
MILEX_SHEETS = (("Constant (", "usd_const", 1.0), ("Current US$", "usd_cur", 1.0), ("Share of GDP", "gdp_share", 100.0),
                ("Per capita", "per_capita", 1.0), ("Share of Govt. spending", "gov_share", 100.0))
BAL_MEASURES = {"usd_const": "Military spending, constant US$ m", "usd_cur": "Military spending, current US$ m",
                "gdp_share": "Military spending, % of GDP", "per_capita": "Military spending per person, current US$",
                "gov_share": "Military spending, % of government spending", "personnel": "Armed forces personnel",
                "personnel_share": "Armed forces personnel, % of the labour force"}
BAL_SRC = {"usd_const": "SIPRI", "usd_cur": "SIPRI", "gdp_share": "SIPRI", "per_capita": "SIPRI", "gov_share": "SIPRI",
           "personnel": "World Bank (IISS)", "personnel_share": "World Bank (IISS)", "cow_milper": "Correlates of War (NMC v7)", "cow_milex": "Correlates of War (NMC v7)"}

# Each source's spelling to the one the Commands page and the map use.
BAL_ALIAS = {
    "congo, dr": "DR Congo", "congo, dem. rep.": "DR Congo", "dr congo": "DR Congo", "congo, republic": "Republic of the Congo",
    "congo, rep.": "Republic of the Congo", "congo": "Republic of the Congo", "cote d'ivoire": "Ivory Coast", "gambia, the": "Gambia",
    "bahamas, the": "Bahamas", "guinea-bissau": "Guinea-Bissau", "korea, north": "North Korea", "korea, dem. people's rep.": "North Korea",
    "north korea": "North Korea", "korea, south": "South Korea", "korea, rep.": "South Korea", "south korea": "South Korea",
    "czechia": "Czech Republic", "türkiye": "Turkey", "turkiye": "Turkey", "russian federation": "Russia",
    "united states of america": "United States", "viet nam": "Vietnam", "lao pdr": "Laos", "kyrgyz republic": "Kyrgyzstan",
    "timor leste": "Timor-Leste", "cape verde": "Cabo Verde", "eswatini": "Eswatini", "brunei darussalam": "Brunei",
    "egypt, arab rep.": "Egypt", "iran, islamic rep.": "Iran", "syrian arab republic": "Syria", "yemen, rep.": "Yemen",
    "venezuela, rb": "Venezuela", "slovak republic": "Slovakia", "somalia, fed. rep.": "Somalia", "micronesia, fed. sts.": "Micronesia",
    "west bank and gaza": "Palestinian Territories", "palestine": "Palestinian Territories", "hong kong sar, china": "Hong Kong",
    "macao sar, china": "Macao", "bosnia-herzegovina": "Bosnia and Herzegovina", "soviet union": "Soviet Union", "ussr": "Soviet Union",
    "east germany (gdr)": "East Germany", "german democratic republic": "East Germany", "st. kitts and nevis": "Saint Kitts and Nevis",
    "st. lucia": "Saint Lucia", "st. vincent and the grenadines": "Saint Vincent and the Grenadines", "puerto rico (us)": "Puerto Rico",
    "st. martin (french part)": "Saint Martin", "sint maarten (dutch part)": "Sint Maarten", "naoero": "Nauru", "yemen, north": "North Yemen",
    "uae": "United Arab Emirates", "united kingdom": "United Kingdom", "uk": "United Kingdom"}

# Kinds the deals are counted by, in the order they show.
BAL_KINDS = ("tanks", "armoured vehicles", "artillery", "air defence", "combat aircraft", "other aircraft", "helicopters", "drones",
             "warships", "other ships", "missiles and munitions", "naval weapons", "sensors and parts", "other")
BAL_RUN = {"run": False, "stop": False, "st": None}


def bal_step(step, done=0, of=0, meta=None):
    """What the fill is reading now, for the page while it runs; with meta, what is read so far is kept, so a fill
    stopped part way picks up after the parts it finished."""
    st = BAL_RUN.get("st")
    if st is not None and BAL_RUN["run"]:
        st.update(step=step, done=done, of=of)
        kv_set("balance_run", st)
    if meta is not None:
        kv_set("balance", meta)
# Every file read is kept here as it came, so each figure can be checked against the copy Piquet read as well as the source.
BAL_DIR = os.path.join(DATA, "balance")
BAL_FILES = {"milex.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "personnel.zip": "application/zip",
             "personnel_share.zip": "application/zip", "register-all.csv": "text/csv", "register-recent.csv": "text/csv",
             "aid-us.csv": "text/csv", "aid-kiel.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
WB_PROOF = "https://api.worldbank.org/v2/country/{}/indicator/{}?date={}"
# NATO's yearly report of its members' spending is a PDF whose letters are drawn as shapes, so it cannot be read by a
# program: its figures are copied by hand into nato.json (see nato_file), and a newer report found on NATO's page each
# month is linked by its tables until it is copied too.
NATO_PAGE = "https://www.nato.int/cps/en/natohq/topics_49198.htm"
NATO_TABLES = (("2", "Core defence spending, US$ (Table 2)"), ("3", "Core defence spending, share of GDP (Table 3)"),
               ("7", "Military personnel (Table 7)"), ("8a", "Spending on equipment and on personnel, shares (Table 8a)"))
NATO_PAGES = {"def-exp-2026-en.pdf": {"2": 6, "3": 7, "7": 11, "8a": 12}}   # checked by eye in each report; a new one links its first page
NATO_ROW = {"Czech Republic": "Czechia", "Slovakia": "Slovak Republic", "Turkey": "Türkiye"}
# The UN Register of Conventional Arms: what a country reports it holds, by the Register's seven categories, read one
# country at a time when asked (about 0.3 MB each). Many countries never report holdings.
UN_LIST = "https://www.unroca.org/api/country-list/"
UN_API = "https://www.unroca.org/api/{}/"
UN_SITE = "https://www.unroca.org/"
UNROCA_MB = 0.34
UN_KINDS = {"bt": "Battle tanks", "acv": "Armoured combat vehicles", "lcas": "Large-calibre artillery", "ca_gen": "Combat aircraft and armed drones",
            "ah_gen": "Attack helicopters", "ws": "Warships", "mml_gen": "Missiles and launchers"}
# Oryx: equipment losses each confirmed by a photo or video, by side, read with the monthly round (about 3.5 MB for both).
ORYX = {"Russia": "https://www.oryxspioenkop.com/2022/02/attack-on-europe-documenting-equipment.html",
        "Ukraine": "https://www.oryxspioenkop.com/2022/02/attack-on-europe-documenting-ukrainian.html"}
ORYX_MB = 3.5
# Oryx's lists of what a country gave Ukraine (a lower bound: many deliveries are kept secret), read with the same round.
ORYX_AID = {"Poland": "https://www.oryxspioenkop.com/2022/08/the-kielbasa-connection-polish-military.html"}
ORYX_AID_MB = 0.25


def bal_country(raw):
    """(the country as Piquet spells it, or "" for an armed group, an organisation or an unknown, and the name to show)."""
    t = html.unescape(str(raw or "")).strip()
    label = t.rstrip("*").strip()
    # SIPRI marks armed groups with * and organisations (NATO, the UN, the AU) with **.
    if not label or t.endswith("*") or label.lower().startswith("unknown"):
        return "", label
    k = label.lower()
    if k in BAL_ALIAS:
        return BAL_ALIAS[k], label
    return country_name(label) or label, label


def bal_kind(desc):
    """A weapon description in SIPRI's words ("fighter/ground-attack aircraft") to the kind it is counted as."""
    d = (desc or "").lower().strip()
    if re.search(r"turret|chassis|engine|turbo|gas turbine|radar|sonar|electro-optical|refuel system|intelligence system|"
                 r"reconnaissance system|search system", d):
        return "sensors and parts"
    if "drone" in d or "loitering munition" in d:
        return "drones"
    if "helicopter" in d:
        return "helicopters"
    if "aircraft" in d or "airship" in d:
        return "combat aircraft" if re.search(r"fighter|ground-attack|combat|bomber", d) else "other aircraft"
    if ("system" in d and re.search(r"surface-to-air|anti-ballistic|air-defence", d)) or "anti-aircraft gun" in d:
        return "air defence"
    if re.search(r"missile|guided (bomb|rocket|shell)|glide bomb|torpedo|naval mine|coastal defence", d):
        return "missiles and munitions"
    if d in ("tank", "light tank", "training tank"):
        return "tanks"
    if re.search(r"armoured|i+nfantry fighting vehicle|fire-support vehicle|tank destroyer", d):
        return "armoured vehicles"
    if re.search(r"naval|anti-submarine rocket", d):
        return "naval weapons"
    if re.search(r"\bgun\b|mortar|rocket launcher", d):
        return "artillery"
    if re.search(r"frigate|destroyer|corvette|submarine|aircraft carrier|amphibious assault", d):
        return "warships"
    if re.search(r"ship|boat|craft|tug|mine(sweeper|hunter|layer)|icebreaker|tanker", d):
        return "other ships"
    return "other"


def bal_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS bal_fig(country TEXT, year INT, measure TEXT, value REAL, src TEXT, PRIMARY KEY(country, year, measure))")
    c.execute("CREATE TABLE IF NOT EXISTS bal_deal(id TEXT PRIMARY KEY, recipient TEXT, recipient_name TEXT, supplier TEXT, supplier_name TEXT, "
              "ordered INT, ordered_unsure INT, n_ordered INT, n_ordered_unsure INT, weapon TEXT, descr TEXT, kind TEXT, status TEXT, "
              "comments TEXT, tiv_unit REAL, tiv_order REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS bal_deliv(deal TEXT, year INT, n INT, tiv REAL, unsure INT, PRIMARY KEY(deal, year))")
    # Where each figure is found in its source (a sheet and row, a country code) and which kept copy a deal was read from.
    for t, col in (("bal_fig", "ref"), ("bal_deal", "src_file")):
        if col not in {r[1] for r in c.execute(f"PRAGMA table_info({t})")}:
            c.execute(f"ALTER TABLE {t} ADD COLUMN {col} TEXT")
    c.execute("CREATE TABLE IF NOT EXISTS bal_loss(side TEXT, category TEXT, type TEXT, origin TEXT, n INT, destroyed INT, damaged INT, abandoned INT, "
              "captured INT, links TEXT, pos INT, PRIMARY KEY(side, category, type))")
    c.execute("CREATE TABLE IF NOT EXISTS bal_loss_cat(side TEXT, category TEXT, n INT, destroyed INT, damaged INT, abandoned INT, captured INT, pos INT, "
              "PRIMARY KEY(side, category))")
    c.execute("CREATE TABLE IF NOT EXISTS bal_given(donor TEXT, category TEXT, type TEXT, origin TEXT, n INT, q TEXT, count_text TEXT, "
              "how TEXT, note TEXT, link TEXT, cat_text TEXT, pos INT, PRIMARY KEY(donor, category, type, pos))")
    c.execute("CREATE INDEX IF NOT EXISTS bal_deal_r ON bal_deal(recipient)")
    c.execute("CREATE INDEX IF NOT EXISTS bal_deal_s ON bal_deal(supplier)")
    return c


def bal_meta():
    return kv_get("balance") or {}


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


# ================================================================ military balance: readers
# Each file as SIPRI and the World Bank publish it, read into rows.

def xlsx_sheets(raw):
    """The sheet names of an .xlsx file, in order."""
    wb = zipfile.ZipFile(io.BytesIO(raw)).read("xl/workbook.xml").decode("utf-8")
    return [html.unescape(m) for m in re.findall(r'<sheet [^>]*name="([^"]+)"', wb)]


def milex_read(raw):
    """SIPRI's spending file to ([(country, year, measure, value, "sheet|row name")], {"base": constant-dollar year, "last": newest year})."""
    out, meta = [], {"base": None, "last": None}
    for name in xlsx_sheets(raw):
        hit = next(((m, k) for pre, m, k in MILEX_SHEETS if name.startswith(pre)), None)
        if not hit:
            continue
        measure, mult = hit
        if measure == "usd_const":
            b = re.search(r"\((\d{4})\)", name)
            meta["base"] = int(b.group(1)) if b else None
        years = {}
        for r in xlsx_rows(raw, name):
            if (r.get("A") or "").strip() == "Country":
                years = {k: int(v) for k, v in r.items() if re.fullmatch(r"\d{4}", str(v).strip())}
                continue
            if not years or len(r) < 4:
                continue    # a region's heading, a note, an empty line
            country, raw_name = bal_country(r.get("A"))
            if not country:
                continue
            for col, y in years.items():
                v = _num(r.get(col))
                if v is not None:
                    out.append((country, y, measure, round(v * mult, 4), f"{name}|{raw_name}"))
                    meta["last"] = max(meta["last"] or 0, y)
    return out, meta


def wb_read(raw, measure):
    """One World Bank bulk file (a zip) to ([(country, year, measure, value, ISO3 code)], its "Last Updated Date"). Regions and
    income groups are left out: only rows the file's own country list gives a region."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = z.namelist()
    data = next((n for n in names if n.startswith("API_")), None)
    meta = next((n for n in names if n.startswith("Metadata_Country")), None)
    if not data:
        raise ValueError("The World Bank file has no data table")
    rows = list(csv.reader(io.TextIOWrapper(z.open(data), encoding="utf-8-sig")))
    real = None
    if meta:
        real = {r[0] for r in csv.reader(io.TextIOWrapper(z.open(meta), encoding="utf-8-sig")) if len(r) > 1 and r[1].strip()}
    updated = next((r[1] for r in rows[:4] if r and r[0] == "Last Updated Date" and len(r) > 1), "")
    head = next((i for i, r in enumerate(rows) if r[:2] == ["Country Name", "Country Code"]), None)
    if head is None:
        raise ValueError("The World Bank file has no header row")
    cols = {i: int(v) for i, v in enumerate(rows[head]) if re.fullmatch(r"\d{4}", v)}
    out = []
    for r in rows[head + 1:]:
        if len(r) < 4 or (real is not None and r[1] not in real):
            continue
        country, _ = bal_country(r[0])
        if not country:
            continue
        for i, y in cols.items():
            v = _num(r[i]) if i < len(r) and r[i] != "" else None
            if v is not None:
                out.append((country, y, measure, v, r[1]))
    return out, updated


def at_read(text):
    """SIPRI's trade register (CSV, with its notes on top) to deals, each with its deliveries by year. A deal
    delivered over several years has its number split across them, the remainder in the earliest; SIPRI gives only
    the total delivered and the years."""
    lines = text.splitlines()
    head = next((i for i, l in enumerate(lines) if l.startswith("Recipient,")), None)
    if head is None:
        raise ValueError("The register has no header row")
    rows = list(csv.reader(lines[head:]))
    h = [c.strip() for c in rows[0]]
    if h[:3] != ["Recipient", "Supplier", "Year of order"] or len(h) < 16:
        raise ValueError("The register's columns are not the ones Piquet reads")
    deals = []
    for r in rows[1:]:
        if len(r) < 16 or not r[0].strip():
            continue
        rc, rn = bal_country(r[0])
        sc, sn = bal_country(r[1])
        years = sorted({int(y) for y in re.findall(r"\b(1[89]\d\d|20\d\d)\b", r[10])})
        delivered = _num(r[8])
        tiv_d = _num(r[15]) or 0.0
        key = "|".join([r[0], r[1], r[2], r[4], r[6], r[7], r[12]])
        d = {"id": hashlib.sha1(key.encode()).hexdigest()[:16], "recipient": rc, "recipient_name": rn, "supplier": sc, "supplier_name": sn,
             "ordered": int(_num(r[2]) or 0), "ordered_unsure": int(r[3].strip() == "?"), "n_ordered": int(_num(r[4]) or 0) if r[4].strip() else None,
             "n_ordered_unsure": int(r[5].strip() == "?"), "weapon": r[6].strip(), "descr": r[7].strip(), "kind": bal_kind(r[7]),
             "status": r[11].strip(), "comments": r[12].strip(), "tiv_unit": _num(r[13]), "tiv_order": _num(r[14]), "deliv": []}
        if years and delivered is not None:
            n, k = int(round(delivered)), len(years)
            for i, y in enumerate(years):
                d["deliv"].append((y, n // k + (1 if i < n % k else 0), round(tiv_d / k, 3), int(r[9].strip() == "?")))
        deals.append(d)
    m = re.search(r"Data generated:\s*(.+)", "\n".join(lines[:head]))
    return deals, (m.group(1).strip() if m else "")


def oryx_read(text):
    """One of Oryx's lists to (categories, types): each category with its totals as Oryx heads it, each type with
    its count, where it was made (by the flag beside it), its losses by status and each loss's own photo or video."""
    cats, types, cat = [], [], None
    parts = re.split(r"(<h3[^>]*>.*?</h3>)", text, flags=re.S)
    stat = lambda s_: "captured" if "captured" in s_ else "abandoned" if "abandoned" in s_ else "destroyed" if "destroyed" in s_ else "damaged" if "damaged" in s_ else ""
    for part in parts:
        if part.startswith("<h3"):
            t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", part))).strip()
            m = re.match(r"(.+?)\s*\((\d[\d,]*), of which(.*)\)\s*$", t)
            if not m:
                cat = None
                continue
            got = {k: int(v.replace(",", "")) for k, v in re.findall(r"(destroyed|damaged|abandoned|captured):\s*(\d[\d,]*)", m.group(3))}
            cat = {"category": m.group(1).strip(), "n": int(m.group(2).replace(",", "")), **{k: got.get(k, 0) for k in ("destroyed", "damaged", "abandoned", "captured")},
                   "pos": len(cats)}
            cats.append(cat)
            continue
        if not cat:
            continue
        for li in re.findall(r"<li>(.*?)</li>", part, re.S):
            sm = re.search(r"<summary>(.*?)</summary>", li, re.S)
            if not sm:
                continue
            fl = re.search(r"Flag_of_([^./\"]+)\.svg", sm.group(1))
            origin = re.sub(r"^the ", "", html.unescape(fl.group(1)).replace("_", " ")) if fl else ""
            label = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", sm.group(1)))).strip().rstrip(":").strip()
            m = re.match(r"(\d[\d,]*)\s+(.+)", label)
            if not m:
                continue
            links = [(u, stat(w)) for u, w in re.findall(r'<a href="([^"]+)"[^>]*>\s*\(\d+,\s*([^)]+)\)\s*</a>', li)]
            c_ = Counter(w for _, w in links)
            types.append({"category": cat["category"], "type": m.group(2).strip(), "origin": origin, "n": int(m.group(1).replace(",", "")),
                          **{k: c_.get(k, 0) for k in ("destroyed", "damaged", "abandoned", "captured")}, "links": [u for u, _ in links], "pos": len(types)})
    return cats, types


def oryx_aid_read(text):
    """One of Oryx's lists of a country's arms given to Ukraine to [type]: its category (and the category's total as
    Oryx heads it), its count as printed ("250+", "~12", or none), where it was made (the flag), when, the note, the
    picture link, and how it was paid for (Oryx's * purchased by Ukraine, ** crowdfunded)."""
    out, cat, cat_text = [], None, ""
    m = re.search(r"class=.post-body[^>]*>(.*?)<div class=.post-footer", text, re.S)
    text = m.group(1) if m else text
    for part in re.split(r"(<h3[^>]*>.*?</h3>)", text, flags=re.S):
        if part.startswith("<h3"):
            t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", part))).strip()
            if not t:
                continue
            m = re.match(r"(.+?)\s*(\(([^)]*)\))?\s*$", t)
            # A heading's bracket is its total only when it holds a number ("(~330)", not "(SPAAGs)").
            cat, cat_text = m.group(1).strip(), (m.group(3) or "").strip()
            if not re.search(r"\d", cat_text):
                cat, cat_text = t, ""
            continue
        if not cat:
            continue
        for li in re.findall(r"<li>(.*?)</li>", part, re.S):
            fl = re.search(r"Flag_of_([^./\"]+)\.svg", li)
            origin = re.sub(r"^the ", "", html.unescape(fl.group(1)).replace("_", " ")) if fl else ""
            a = re.search(r'<a href="([^"]+)"[^>]*>(.*?)</a>', li, re.S)
            body = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", li)).replace("\xa0", " ")).strip()
            name = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", a.group(2)))).strip() if a else ""
            if not name:
                # No picture link: a count only where a number stands alone before the name ("30.000+ Rounds", not "73mm").
                m = re.match(r"((?:~?\d[\d,.]*\+?)\s+)?(.+?)\s*(\[|$)", body)
                name = (m.group(2) if m else body).strip()
            before = body.split(name, 1)[0] if name in body else ""
            cm = re.search(r"(~?)(\d[\d,.]*)(\+?)\s*$", before.strip())
            n_ = int(re.sub(r"[,.]", "", cm.group(2))) if cm else None
            q = "about" if cm and cm.group(1) else "at least" if cm and cm.group(3) else ""
            rest = body.split(name, 1)[1] if name in body else ""
            wm = re.search(r"\[([^\]]+)\]", rest)
            note = re.sub(r"\s+", " ", re.sub(r"\[[^\]]+\]", "", rest)).strip(" ()") if rest else ""
            how = "crowdfunded" if name.endswith("**") else "purchased by Ukraine" if name.endswith("*") else "given"
            out.append({"category": cat, "cat_text": cat_text, "type": name.rstrip("*").strip(), "origin": origin, "n": n_, "q": q,
                        "count_text": (cm.group(0).strip() if cm else ""), "when": wm.group(1).strip() if wm else "", "note": note,
                        "link": a.group(1) if a else "", "how": how, "pos": len(out)})
    return out


def bal_save_given(donor, rows):
    """Replace what is kept of one donor's list."""
    with bal_db() as c:
        c.execute("DELETE FROM bal_given WHERE donor=?", (donor,))
        c.executemany("INSERT OR REPLACE INTO bal_given VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      [(donor, x["category"], x["type"], x["origin"], x["n"], x["q"], x["count_text"], x["how"],
                        json.dumps({"when": x["when"], "note": x["note"]}), x["link"], x["cat_text"], x["pos"]) for x in rows])


def bal_given(donor):
    """A donor's kept list, in Oryx's order: [{category, cat_text, type, origin, n, q, count_text, how, when, note, link}]."""
    out = []
    for (cat, typ, origin, n_, q, ct, how, note, link, cat_text) in bal_db().execute(
            "SELECT category, type, origin, n, q, count_text, how, note, link, cat_text FROM bal_given WHERE donor=? ORDER BY pos", (donor,)):
        extra = json.loads(note or "{}")
        out.append({"category": cat, "type": typ, "origin": origin, "n": n_, "q": q, "count_text": ct, "how": how, "when": extra.get("when", ""),
                    "note": extra.get("note", ""), "link": link, "cat_text": cat_text})
    return out


def unroca_read(data):
    """The UN Register's file for one country to [(year, measure, value)] of the holdings it reported, by category."""
    out = []
    for m in data.get("milhold") or []:
        k = m.get("tow_acronym")
        if k not in UN_KINDS:
            continue
        for v in m.get("values") or []:
            if v.get("has_reported") and v.get("amount") is not None:
                out.append((int(v["year"]), "un:" + k, float(v["amount"])))
    return out


# ================================================================ military balance: the store
# Figures by country, year and measure; deals, and their deliveries by year.

def bal_save_figs(rows, measures):
    """Replace what is kept of these measures with rows."""
    if not rows:
        return
    with bal_db() as c:
        c.execute(f"DELETE FROM bal_fig WHERE measure IN ({','.join('?' * len(measures))})", list(measures))
        c.executemany("INSERT OR REPLACE INTO bal_fig(country, year, measure, value, src, ref) VALUES(?,?,?,?,?,?)",
                      [(a, y, m, v, BAL_SRC.get(m, ""), ref) for a, y, m, v, ref in rows])


def bal_save_deals(deals, lo, hi, src_file=""):
    """Deals read for delivery years lo to hi: those years' deliveries are replaced, the deals kept or updated, each
    noting the kept copy it was read from."""
    with bal_db() as c:
        c.execute("DELETE FROM bal_deliv WHERE year BETWEEN ? AND ?", (lo, hi))
        c.executemany("INSERT OR REPLACE INTO bal_deal(id, recipient, recipient_name, supplier, supplier_name, ordered, ordered_unsure, n_ordered, "
                      "n_ordered_unsure, weapon, descr, kind, status, comments, tiv_unit, tiv_order, src_file) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      [(d["id"], d["recipient"], d["recipient_name"], d["supplier"], d["supplier_name"], d["ordered"], d["ordered_unsure"],
                        d["n_ordered"], d["n_ordered_unsure"], d["weapon"], d["descr"], d["kind"], d["status"], d["comments"], d["tiv_unit"],
                        d["tiv_order"], src_file) for d in deals])
        c.executemany("INSERT OR REPLACE INTO bal_deliv VALUES(?,?,?,?,?)",
                      [(d["id"], y, n, t, u) for d in deals for y, n, t, u in d["deliv"] if lo <= y <= hi])


def bal_save_losses(side, cats, types):
    """Replace what is kept of one side's Oryx losses."""
    with bal_db() as c:
        c.execute("DELETE FROM bal_loss WHERE side=?", (side,))
        c.execute("DELETE FROM bal_loss_cat WHERE side=?", (side,))
        c.executemany("INSERT OR REPLACE INTO bal_loss_cat VALUES(?,?,?,?,?,?,?,?)",
                      [(side, x["category"], x["n"], x["destroyed"], x["damaged"], x["abandoned"], x["captured"], x["pos"]) for x in cats])
        c.executemany("INSERT OR REPLACE INTO bal_loss VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      [(side, x["category"], x["type"], x["origin"], x["n"], x["destroyed"], x["damaged"], x["abandoned"], x["captured"],
                        json.dumps(x["links"]), x["pos"]) for x in types])


# ================================================================ military balance: reading it in
# The monthly round once filled, the first fill and its estimate, Stop and standby.

def bal_keep(name, raw):
    """Keep a copy of a file as it was read."""
    os.makedirs(BAL_DIR, exist_ok=True)
    with open(os.path.join(BAL_DIR, name), "wb") as f:
        f.write(raw if isinstance(raw, bytes) else raw.encode("utf-8"))


def bal_file(name):
    """(bytes, content type) of a kept copy, or None."""
    name = str(name or "")
    ctype = BAL_FILES.get(name) or ("application/json" if re.fullmatch(r"un-[a-z0-9-]+\.json", name) else
                                    "text/html" if re.fullmatch(r"oryx-[a-z-]+\.html", name) else None)
    if not ctype or not os.path.exists(os.path.join(BAL_DIR, name)):
        return None
    with open(os.path.join(BAL_DIR, name), "rb") as f:
        return f.read(), ctype


# The parts of a round, in the order they are read: (key, what the page says while it reads it).
BAL_PARTS = (("milex", "SIPRI's military spending"), ("wb", "The World Bank's armed forces personnel"),
             ("deals", "SIPRI's arms transfers register"), ("nato", "NATO's spending report"), ("oryx", "Oryx's equipment losses"),
             ("aid", "U.S. aid and the Kiel Institute's Ukraine Support Tracker"), ("proc", "Arms sale notifications to Congress"),
             ("annc", "The Department of War's releases"), ("cow", "Correlates of War's military personnel"), ("fas", "FAS's nuclear forces"),
             ("gfp", "Global Firepower's country figures"), ("csis", "CSIS Missile Threat's missiles"), ("forces", "New editions of the forces sources"))

# Analyst sites figures are copied from, each ranked below official and academic counts and
# marked as an analyst estimate. Their disclaimers say "not for reuse"; they are copied for personal use.
# Global Firepower: each country's page once a month, for the countries Counts shows first.
GFP_LIST = "https://www.globalfirepower.com/countries-listing.php"
GFP_PAGE = "https://www.globalfirepower.com/country-military-strength-detail.php?country_id={}"
GFP_MB, GFP_EVERY = 0.3, 30 * 86400     # monthly, like the other figure sites
GFP_FIELDS = (("Active Personnel", "active", "Active personnel"), ("Reserve Personnel", "reserve", "Reserve personnel"),
              ("Paramilitary", "paramilitary", "Paramilitary"), ("Total Aircraft Strength", "aircraft", "Aircraft (all types)"),
              ("Fighters", "fighters", "Fighters and interceptors"), ("Attack Types", "attack", "Attack aircraft"), ("Helicopters", "helicopters", "Helicopters"),
              ("Attack Helicopters", "attack_helos", "Attack helicopters"), ("Tanks", "tanks", "Tanks"), ("Vehicles", "vehicles", "Armoured and other vehicles"),
              ("Self-Propelled Artillery", "sp_arty", "Self-propelled artillery"), ("Towed Artillery", "towed_arty", "Towed artillery"),
              ("Rocket Projectors", "mlrs", "Rocket projectors (MLRS)"), ("Total Assets", "naval", "Naval assets (all)"), ("Aircraft Carriers", "carriers", "Aircraft carriers"),
              ("Helicopter Carriers", "helo_carriers", "Helicopter carriers"), ("Submarines", "submarines", "Submarines"), ("Destroyers", "destroyers", "Destroyers"),
              ("Frigates", "frigates", "Frigates"), ("Corvettes", "corvettes", "Corvettes"), ("Defense Budget", "budget", "Defence budget (US$)"))
GFP_LABEL = {k: lab for _, k, lab in GFP_FIELDS}
# CSIS Missile Threat (think tank): every missile's specs, twice a year, 10 s apart (its Crawl-delay).
CSIS_LIST = "https://missilethreat.csis.org/missile/"
CSIS_MB, CSIS_EVERY = 0.2, 182 * 86400
CSIS_SPECS = ("Class", "Basing", "Length", "Diameter", "Launch Weight", "Payload", "Warhead", "Propulsion", "Range", "Status", "In Service", "Accuracy")


def gfp_read_page(raw):
    """{key: value} from one GFP country page, plus "pwrindx" and "reviewed" (a year)."""
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    lines = [x.strip() for x in html.unescape(re.sub(r"<[^>]+>", "\n", t)).split("\n") if x.strip()]
    out = {}
    for i, line in enumerate(lines[:-1]):
        for label, key, _ in GFP_FIELDS:
            if key not in out and line == label + ":":
                m = re.match(r"(?:Stock:\s*)?\$?([\d,]+)", lines[i + 1])
                if m:
                    out[key] = float(m.group(1).replace(",", ""))
    m = re.search(r"PwrIndx\* score of\s*\n?\s*([\d.]+)", "\n".join(lines))
    if m:
        out["pwrindx"] = float(m.group(1))
    y = re.search(r"last reviewed on\s*\n?\s*([^\n]*?(\d{4}))", "\n".join(lines))
    out["reviewed"] = int(y.group(2)) if y else datetime.now(TZ).year
    return out


def gfp_index(raw):
    """{country as Piquet spells it: GFP's slug} from the countries listing, with each country's rank (its order)."""
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    out, rank = {}, {}
    for n, slug in enumerate(dict.fromkeys(re.findall(r"country-military-strength-detail\.php\?country_id=([a-z0-9-]+)", t)), 1):
        c = bal_country(slug.replace("-", " ").title())[0]
        if c:
            out[c], rank[c] = slug, n
    return out, rank


def gfp_refresh(meta, countries=None):
    """GFP's figures for the countries Counts shows first (each once a month), kept as analyst estimates."""
    g = meta.setdefault("gfp", {})
    want = countries if countries is not None else counts_countries()["first"]
    due = [c for c in want if time.time() - ((g.get("read") or {}).get(c) or 0) >= GFP_EVERY]
    if not due:
        return
    _, raw, _ = fetch_bytes(GFP_LIST, limit=3_000_000)
    idx, rank = gfp_index(raw)
    bad = []
    for c in due:
        slug = idx.get(c)
        if not slug:
            continue
        try:
            _, page, _ = fetch_bytes(GFP_PAGE.format(slug), limit=3_000_000)
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            bad.append(f"{c}: {e}")
            continue
        f = gfp_read_page(page)
        y = f.pop("reviewed")
        rows = [(c, y, "gfp:" + k, v, "Global Firepower", slug) for k, v in f.items()] + ([(c, y, "gfp:rank", float(rank[c]), "Global Firepower", slug)] if c in rank else [])
        with bal_db() as cn:
            cn.execute("DELETE FROM bal_fig WHERE country=? AND measure LIKE 'gfp:%'", (c,))
            cn.executemany("INSERT OR REPLACE INTO bal_fig(country, year, measure, value, src, ref) VALUES(?,?,?,?,?,?)", rows)
        g.setdefault("read", {})[c] = time.time()
        time.sleep(3)
    g["checked"] = time.time()
    if bad and len(bad) == len(due):
        raise ValueError("; ".join(bad)[:300])


def csis_read_page(raw):
    """(country, name, {spec: value}) from one CSIS Missile Threat page."""
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    country = re.search(r"href=['\"]/country/[a-z-]+['\"]>([^<]+)</a>", t)
    name = re.search(r"<title>([^<|]+)", t)
    specs = {}
    for m in re.finditer(r"<(li|tr|dt|div)[^>]*>\s*(?:<[^>]+>\s*)*(" + "|".join(CSIS_SPECS) + r")\b(.*?)</\1>", t, re.S):
        v = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(3)))).strip()
        if v and m.group(2) not in specs and len(v) < 140:
            specs[m.group(2)] = v
    return (bal_country(html.unescape(country.group(1)).strip())[0] if country else "", html.unescape(name.group(1)).strip() if name else "", specs)


def csis_refresh(meta):
    """Every missile on CSIS Missile Threat (its specs and country), twice a year, kept in the balance's files."""
    if time.time() - ((meta.get("csis") or {}).get("read") or 0) < CSIS_EVERY:
        return
    _, raw, _ = fetch_bytes(CSIS_LIST, limit=4_000_000)
    slugs = sorted(set(re.findall(r"missilethreat\.csis\.org/missile/([a-z0-9-]+)/", raw.decode("utf-8", "replace"))) - {"feed"})
    out = []
    for slug in slugs:
        url = f"https://missilethreat.csis.org/missile/{slug}/"
        try:
            _, page, _ = fetch_bytes(url, limit=3_000_000)   # site_gap keeps its 10 s Crawl-delay
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            log(f"CSIS missile {slug}: {e}")
            continue
        country, name, specs = csis_read_page(page)
        if name:
            out.append({"slug": slug, "url": url, "country": country, "name": name, "specs": specs})
    if not out:
        raise ValueError("CSIS Missile Threat gave no missiles.")
    os.makedirs(BAL_DIR, exist_ok=True)
    with open(os.path.join(BAL_DIR, "csis-missiles.json"), "w", encoding="utf-8") as f:
        json.dump({"read": time.time(), "missiles": out}, f)
    meta["csis"] = {"read": time.time(), "n": len(out)}


def csis_missiles(country=None):
    try:
        with open(os.path.join(BAL_DIR, "csis-missiles.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [m for m in d.get("missiles") or [] if not country or m["country"] == country]

# ---------------------------------------------------------------- equipment specs (F1b): Military Factory and Army
# Recognition, looked up on demand from a Counts type row (estimate first), kept a month. Both are analyst reference
# sites whose terms forbid reuse; figures are copied anyway: robots kept (Army Recognition's
# 3 s Crawl-delay through SITE_GAPS), every figure cited with the site, the page and the day it was read, marked as an
# analyst estimate and shown below official and academic counts. Their pictures are never taken.
MF = "https://www.militaryfactory.com"
MF_KIND = {"Land": "armor", "Artillery": "armor", "Air defence": "armor", "Missiles": "armor", "Air": "aircraft", "Sea": "ships"}
MF_ID = {"armor": "armor_id", "aircraft": "aircraft_id", "ships": "ship_id"}
AR_MAP = "https://www.armyrecognition.com/sitemap.xml"
SPEC_EVERY = 30 * 86400
SPEC_MB = {"mf_index": 0.25, "mf_page": 0.1, "ar_index": 19.5, "ar_page": 0.18}
MF_LABELS = ("Installed Power", "Road Speed", "Range", "Crew", "O/A Length", "O/A Width", "O/A Height", "Weight", "Max Speed", "Service Ceiling",
             "Rate-of-Climb", "Empty Weight", "MTOW", "Length", "Width/Span", "Height", "Displacement", "Complement", "Beam", "Draught",
             "Surface Speed", "Submerged Speed", "Hull Armor", "Ship Length", "Width", "Speed")
_SPECS = {"at": None, "data": None}


def spec_file():
    path = os.path.join(BAL_DIR, "specs.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _SPECS["at"]:
            with open(path, encoding="utf-8") as f:
                _SPECS.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _SPECS.update(at=None, data=None)
    return _SPECS["data"] or {"mf_index": {}, "ar_index": {}, "pages": {}}


def spec_save(d):
    os.makedirs(BAL_DIR, exist_ok=True)
    path = os.path.join(BAL_DIR, "specs.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(path + ".tmp", path)
    _SPECS.update(at=os.path.getmtime(path), data=d)


def spec_code(name):
    """A type's model code, letters and digits only: "T-90M Proryv" -> "t90m", "BMP-3 (Boyevaya...)" -> "bmp3"."""
    m = re.search(r"[A-Za-z]*[- ]?\d+[A-Za-z0-9]*(?:[-/]\d+[A-Za-z]*)?", name or "")
    return re.sub(r"[^a-z0-9]", "", (m.group(0) if m else (name or "").split("(")[0]).lower())


def spec_pick(type_name, cands):
    """(score, name, url) of the candidate that is this type: the same model code (3), else one that starts with it,
    the shortest (2), else the family without its variant letters ("T-90M" -> a T-90 page, 1); None when none is.
    A code of fewer than three characters never matches."""
    ct = spec_code(type_name)
    if len(ct) < 3:
        return None
    best = spec_pick1(ct, cands)
    fam = (re.match(r"\d+[a-z]+\d+" if ct[:1].isdigit() else r"[a-z]+\d+", ct) or re.match(r".*", ct)).group(0)   # 2S19M2 -> 2s19
    if not best and fam != ct and len(fam) >= 3:
        b = spec_pick1(fam, cands)
        best = (1, b[1], b[2]) if b and b[0] == 3 else None
    return best


def spec_pick1(ct, cands):
    best = None
    for name, url in cands:
        c = spec_code(name)
        toks = [t for t in re.split(r"[^a-z0-9]+", name.lower()) if t]
        joined = ["".join(toks[:k]) for k in range(1, min(5, len(toks)) + 1)]
        s = 3 if c == ct or ct in joined else 2 if c.startswith(ct) or "".join(toks).startswith(ct) else 0
        if s and (not best or (s, -len(name)) > (best[0], -len(best[1]))):
            best = (s, name, url)
    return best


def mf_index_read(raw, kind):
    """[(name, url)] from a Military Factory by-country page."""
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    out, seen = [], set()
    for m in re.finditer(r'href="((?:https://www\.militaryfactory\.com)?/' + kind + r'/detail\.php\?' + MF_ID[kind] + r'=[^"]+)"[^>]*title="[^"]*Picture of the ([^"]+)"', t):
        url = m.group(1) if m.group(1).startswith("http") else MF + m.group(1)
        if url not in seen:
            seen.add(url)
            out.append((html.unescape(m.group(2)).strip(), url))
    return out


def _lines(raw):
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    t = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", "", t, flags=re.S)
    return [l_.strip() for l_ in html.unescape(re.sub(r"<[^>]+>", "\n", t)).splitlines() if l_.strip()]


def mf_read(raw):
    """A Military Factory page: {name, role, origin, year, edited, specs [[label, value]], armament, production,
    operators}. Each value comes on the lines just before its label ("373 miles", "600 km", "Range")."""
    L = _lines(raw)
    out = {"name": "", "role": "", "origin": "", "year": "", "edited": "", "specs": [], "armament": [], "production": "", "operators": []}
    for i, l_ in enumerate(L[:80]):
        m = re.fullmatch(r"([A-Z][\w .'()/-]{1,40}) \| (\d{4})", l_)
        if m and i >= 2:
            out.update(origin=m.group(1), year=m.group(2), name=L[i - 2], role=L[i - 1])
            break
    m = re.search(r"Last Edited: (\d\d/\d\d/\d{4})", "\n".join(L[:120]))
    out["edited"] = m.group(1) if m else ""
    labels = set(MF_LABELS)
    for i, l_ in enumerate(L):
        if l_ in labels and i >= 1 and l_ not in dict(out["specs"]):
            vals = []
            for v in reversed(L[max(0, i - (1 if l_ == "Installed Power" else 2)):i]):    # the engine is one sentence
                if v in labels or len(v) > 90 or (v.endswith(".") and len(v) > 40 and not re.match(r"\d+ x ", v)):
                    break
                vals.insert(0, v)
            if vals:
                out["specs"].append([l_, " / ".join(vals).replace(" / (MANNED)", " (manned)")])
        if l_ == "Armament & Ammunition" and not out["armament"]:
            out["armament"] = [x for x in L[i + 2:i + 8] if re.match(r"\d+ x ", x)][:5]
        if l_ == "Total Production:" and i + 1 < len(L):
            out["production"] = L[i + 1]
        if l_.startswith("[ ") and not out["operators"]:
            out["operators"] = [x.strip() for x in l_.strip("[] ").split(";") if x.strip()][:40]
    return out


def ar_index_read(raw):
    """[(name from the address, url)] of every product page in Army Recognition's sitemap."""
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    out = []
    for u in re.findall(r"<loc>(https://www\.armyrecognition\.com/military-products/[^<]+)</loc>", t):
        u = html.unescape(u)
        if u.count("/") >= 6:
            slug = u.rstrip("/").rsplit("/", 1)[1]
            slug = re.split(r"-(?:technical-data|russia-uk|data-sheet|specifications|ifv-|mbt-)", slug)[0]
            out.append((slug.replace("-", " "), u))
    return out


def ar_read(raw):
    """An Army Recognition page: {name, specs [[label, value]]} from its Specifications table (a row of labels, then
    a row of their values)."""
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    name = re.search(r"<title>([^<|]+)", t)
    out = {"name": html.unescape(name.group(1)).strip() if name else "", "specs": []}
    i = t.find('id="specifications"')
    seg = t[i:i + 20000] if i >= 0 else ""
    tb = re.search(r"<table[^>]*double-tableau.*?</table>", seg, re.S)
    if not tb:
        return out
    rows = [[re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", r_, re.S)]
            for r_ in re.findall(r"<tr[^>]*>(.*?)</tr>", tb.group(0), re.S)]
    for a, b in zip(rows[::2], rows[1::2]):
        for lab, val in zip(a, b):
            if lab and val and len(val) < 400:
                out["specs"].append([lab, val])
    return out


def spec_plan(country, type_name, group):
    """What a lookup has to read now: [(what, label, MB)] for each part not kept or older than a month."""
    d, now, need = spec_file(), time.time(), []
    kind = MF_KIND.get(group)
    if kind:
        ix = d["mf_index"].get(f"{kind}|{country}") or {}
        if now - (ix.get("read") or 0) >= SPEC_EVERY:
            need.append(("mf_index", f"Military Factory's list of {kind} for {country}", SPEC_MB["mf_index"]))
        hit = spec_pick(type_name, ix.get("items") or [])
        if not hit or now - ((d["pages"].get(hit[2]) or {}).get("read") or 0) >= SPEC_EVERY:
            need.append(("mf_page", f"Military Factory's page for {type_name}", SPEC_MB["mf_page"]))
    if group in ("Land", "Artillery", "Air defence", "Missiles"):
        ax = d["ar_index"]
        if now - (ax.get("read") or 0) >= SPEC_EVERY:
            need.append(("ar_index", "Army Recognition's sitemap (every product page; read once a month)", SPEC_MB["ar_index"]))
        hit = spec_pick(type_name, ax.get("items") or [])
        if not hit or now - ((d["pages"].get(hit[2]) or {}).get("read") or 0) >= SPEC_EVERY:
            need.append(("ar_page", f"Army Recognition's page for {type_name}", SPEC_MB["ar_page"]))
    return need


def specs_lookup(country, type_name, group, fetch=False):
    """A type's specs from each site that has a page for it: {"type", "found": [{site, name, url, read, specs, ...}],
    "missing": [site names], "need": spec_plan(...)}. fetch=False reads only what is kept."""
    country, type_name = clean(country)[:80], clean(type_name)[:120]
    if not country or not type_name:
        raise LookupError("Pick a type.")
    kind = MF_KIND.get(group)
    if fetch:
        d = spec_file()
        now = time.time()
        if kind:
            key = f"{kind}|{country}"
            if now - ((d["mf_index"].get(key) or {}).get("read") or 0) >= SPEC_EVERY:
                _, raw, _ = fetch_bytes(f"{MF}/{kind}/by-country.php?Nation={quote(country)}", limit=3_000_000)
                d["mf_index"][key] = {"read": now, "items": mf_index_read(raw, kind)}
        if group in ("Land", "Artillery", "Air defence", "Missiles") and now - (d["ar_index"].get("read") or 0) >= SPEC_EVERY:
            _, raw, _ = fetch_bytes(AR_MAP, limit=30_000_000, timeout=120)
            d["ar_index"] = {"read": now, "items": ar_index_read(raw)}
        for site, items, reader in (("mf", (d["mf_index"].get(f"{kind}|{country}") or {}).get("items") if kind else None, mf_read),
                                    ("ar", d["ar_index"].get("items") if group in ("Land", "Artillery", "Air defence", "Missiles") else None, ar_read)):
            hit = spec_pick(type_name, items or [])
            if hit and now - ((d["pages"].get(hit[2]) or {}).get("read") or 0) >= SPEC_EVERY:
                _, raw, _ = fetch_bytes(hit[2], limit=3_000_000)
                d["pages"][hit[2]] = dict(reader(raw), read=now, site=site)
        spec_save(d)
    d = spec_file()
    found, missing = [], []
    for site, label, items in (("mf", "Military Factory", (d["mf_index"].get(f"{kind}|{country}") or {}).get("items") if kind else None),
                               ("ar", "Army Recognition", d["ar_index"].get("items") if group in ("Land", "Artillery", "Air defence", "Missiles") else None)):
        if items is None:
            if (site == "mf" and kind) or (site == "ar" and group in ("Land", "Artillery", "Air defence", "Missiles")):
                missing.append(label)
            continue
        hit = spec_pick(type_name, items)
        pg = d["pages"].get(hit[2]) if hit else None
        if pg:
            found.append(dict(pg, site=label, url=hit[2], kind="analysts", exact=hit[0] == 3,
                              cite=cnt_cite(label, pg.get("name") or hit[1], hit[2], "specs", "; ".join(f"{a}: {b}" for a, b in pg.get("specs") or [])[:600],
                                            date=datetime.fromtimestamp(pg["read"], TZ).date().isoformat(), kind="analysts")))
        elif not hit:
            missing.append(label)
    return {"type": type_name, "country": country, "group": group, "found": found, "missing": missing, "need": [list(n) for n in spec_plan(country, type_name, group)]}


# Correlates of War, National Material Capabilities (academic; military personnel and spending by country and year,
# to 2022 in v7). Read twice a year: a new version comes every few years. Cite the version and its article of record.
COW_PAGE = "https://correlatesofwar.org/data-sets/national-material-capabilities/"
COW_ZIP = "https://correlatesofwar.org/wp-content/uploads/NMCv7.zip"
COW_CODES = "https://correlatesofwar.org/wp-content/uploads/COW-country-codes.csv"
COW_MB, COW_EVERY = 4.9, 182 * 86400
COW_CITE = ("Singer, J. David, Stuart Bremer, and John Stuckey (1972), Capability Distribution, Uncertainty, and Major Power War, 1820-1965; "
            "National Material Capabilities v7.0")
# FAS, Status of World Nuclear Forces (NGO research): each nuclear state's warheads, with significant uncertainty.
FAS_PAGE = "https://fas.org/initiative/status-world-nuclear-forces/"
FAS_MB = 0.12
FAS_COLS = ("deployed_strategic", "deployed_nonstrategic", "reserve", "stockpile", "total")
FAS_LABELS = {"deployed_strategic": "Deployed strategic warheads", "deployed_nonstrategic": "Deployed non-strategic warheads",
              "reserve": "Reserve or non-deployed warheads", "stockpile": "Military stockpile", "total": "Total warhead inventory"}


def cow_read(zraw, codes_raw):
    """[(country, year, measure, value, stateabb)] from NMC v7's abridged CSV (milper in thousands, milex in
    thousands of current US$), years 2000 on, named from COW's country codes."""
    names = {}
    for line in re.split(r"\r\n|\r|\n", codes_raw.decode("utf-8", "replace")):
        parts = [x.strip() for x in line.split(",")]
        if len(parts) >= 3 and parts[1].isdigit():
            names[parts[0]] = ",".join(parts[2:])
    outer = zipfile.ZipFile(io.BytesIO(zraw))
    inner_name = next((n for n in outer.namelist() if n.lower().endswith("abridged.zip") and "__macosx" not in n.lower()), None)
    z = zipfile.ZipFile(io.BytesIO(outer.read(inner_name))) if inner_name else outer
    csv_name = next(n for n in z.namelist() if n.lower().endswith(".csv") and "__macosx" not in n.lower())
    out = []
    for r in csv.DictReader(io.TextIOWrapper(z.open(csv_name), encoding="utf-8", errors="replace")):
        try:
            y = int(r["year"])
        except (KeyError, ValueError):
            continue
        if y < 2000:
            continue
        country = bal_country(names.get(r.get("stateabb", ""), ""))[0]
        if not country:
            continue
        for col, measure in (("milper", "cow_milper"), ("milex", "cow_milex")):
            try:
                v = float(r.get(col) or "")
            except ValueError:
                continue
            if v >= 0:
                out.append((country, y, measure, v * 1000, r["stateabb"]))
    return out


def cow_refresh(meta):
    if time.time() - ((meta.get("cow") or {}).get("read") or 0) < COW_EVERY:
        return
    _, zraw, _ = fetch_bytes(COW_ZIP, limit=20_000_000, timeout=120)
    _, codes, _ = fetch_bytes(COW_CODES, limit=500_000)
    rows = cow_read(zraw, codes)
    if not rows:
        raise ValueError("Correlates of War's file had no rows.")
    with bal_db() as c:
        c.execute("DELETE FROM bal_fig WHERE measure LIKE 'cow_%'")
        c.executemany("INSERT OR REPLACE INTO bal_fig(country, year, measure, value, src, ref) VALUES(?,?,?,?,?,?)",
                      [(a, y, m, v, "Correlates of War NMC v7", ref) for a, y, m, v, ref in rows])
    bal_keep("nmc7.zip", zraw)
    meta["cow"] = {"read": time.time(), "n": len(rows), "last": max(y for _, y, _, _, _ in rows)}


def fas_read(page):
    """[(country, measure, value, note)] from FAS's table: each state's warheads by kind ('n.a.' left out)."""
    t = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
    tb = re.search(r"<table.*?</table>", t, re.S)
    if not tb:
        return []
    out = []
    for row in re.findall(r"<tr.*?</tr>", tb.group(0), re.S)[1:]:
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
        if len(cells) < 6 or cells[0].lower().startswith("total"):
            continue
        country = bal_country(cells[0])[0]
        for col, cell in zip(FAS_COLS, cells[1:6]):
            m = re.match(r"~?([\d,]+)", cell)
            if country and m:
                out.append((country, "fas_" + col, float(m.group(1).replace(",", "")), cell))
    return out


def fas_refresh(meta):
    _, raw, _ = fetch_bytes(FAS_PAGE, limit=3_000_000)
    rows = fas_read(raw)
    if not rows:
        raise ValueError("FAS's table was not found.")
    y = datetime.now(TZ).year
    with bal_db() as c:
        c.execute("DELETE FROM bal_fig WHERE measure LIKE 'fas_%'")
        c.executemany("INSERT OR REPLACE INTO bal_fig(country, year, measure, value, src, ref) VALUES(?,?,?,?,?,?)",
                      [(a, y, m, v, "FAS", note) for a, m, v, note in rows])
    bal_keep("fas-nuclear.html", raw)
    meta["fas"] = {"read": time.time(), "n": len(rows), "year": y}


def bal_failed():
    """The parts whose last read failed, for Retry failed parts."""
    return [k for k, v in (bal_meta().get("parts") or {}).items() if v.get("error")]


def bal_refresh(only=None):
    """One round: SIPRI's spending file when a new one is linked, the World Bank's two files, and the register's
    deliveries (from 1990 the first time, then the last six years), NATO, Oryx, aid, arms sales and releases. A part
    that fails keeps what was read before. only: the part keys to read (Retry failed parts); None reads them all.
    Each part's outcome is kept in meta["parts"] and a failed one goes to the Log."""
    if not family_on("balance"):
        raise ValueError(FAMILY_OFF)
    meta, errs, now = bal_meta(), {}, time.time()
    this_year = datetime.now(TZ).year

    def milex():
        _, page = fetch(MILEX_PAGE)
        m = re.search(r'href="([^"]*SIPRI-Milex-data[^"]*\.xlsx)"', page)
        if not m:
            raise ValueError("SIPRI's page no longer links its spending file the way Piquet reads it")
        url = urljoin(MILEX_PAGE, html.unescape(m.group(1)))
        if url != (meta.get("milex") or {}).get("url"):
            _, raw, _ = fetch_bytes(url, limit=8_000_000, timeout=90)
            rows, info = milex_read(raw)
            if not rows:
                raise ValueError("Nothing could be read from SIPRI's spending file")
            bal_save_figs(rows, [m_ for _, m_, _ in MILEX_SHEETS])
            bal_keep("milex.xlsx", raw)
            meta["milex"] = {"url": url, "file": url.rsplit("/", 1)[-1], "read": now, "base": info["base"], "last": info["last"], "rows": len(rows)}
        meta.setdefault("milex", {})["checked"] = now

    def wb():
        bad = []
        for measure, ind in WB_IND.items():
            try:
                _, raw, _ = fetch_bytes(WB_BULK.format(ind), limit=3_000_000, timeout=60)
                rows, updated = wb_read(raw, measure)
                if not rows:
                    raise ValueError(f"Nothing could be read from the World Bank's {ind} file")
                bal_save_figs(rows, [measure])
                bal_keep(f"{measure}.zip", raw)
                meta.setdefault("wb", {})[measure] = {"indicator": ind, "updated": updated, "read": now, "last": max(r_[1] for r_ in rows), "rows": len(rows)}
            except (PullStopped, DataCapReached):
                raise
            except Exception as e:
                bad.append(f"{ind}: {e}")
        if bad:
            raise ValueError("; ".join(bad))

    def deals():
        first = not (meta.get("deals") or {}).get("from")
        lo = BAL_FROM if first else this_year - BAL_RECENT + 1
        got = rec_post(AT_REGISTER, {"filters": [{"field": "Delivery year", "oldField": "", "condition": "between", "value1": lo, "value2": this_year,
                                                  "listData": []}], "logic": "AND"}, limit=12_000_000)
        text = base64.b64decode(got.get("bytes") or b"").decode("utf-8", "replace")
        found, generated = at_read(text)
        if not found:
            raise ValueError("SIPRI's register sent no deals")
        name = "register-all.csv" if first else "register-recent.csv"
        bal_save_deals(found, lo, this_year, name)
        bal_keep(name, text)
        d = meta.get("deals") or {}
        meta["deals"] = {"from": min(lo, d.get("from") or lo), "to": this_year, "read": now, "generated": generated, "n": len(found),
                         "files": {**(d.get("files") or {}), name: {"from": lo, "to": this_year, "read": now, "generated": generated}}}

    def nato():
        # NATO's newest report: only its address (the PDF cannot be read by a program; its tables are linked).
        _, page = fetch(NATO_PAGE)
        reps = sorted({(int(y), u) for u, y in re.findall(r'href="([^"]*def-exp-(\d{4})-en\.pdf)"', page, re.I)})
        if not reps:
            raise ValueError("NATO's page no longer links its spending report the way Piquet reads it")
        y, u = reps[-1]
        meta["nato"] = {"url": urljoin(NATO_PAGE, u), "year": y, "checked": now}

    def oryx():
        bad = []
        for side, url in ORYX.items():
            try:
                _, raw, _ = fetch_bytes(url, limit=8_000_000, timeout=90)
                text = raw.decode("utf-8", "replace")
                cats, types = oryx_read(text)
                if not cats:
                    raise ValueError(f"Oryx's list of {side}'s losses no longer reads the way Piquet reads it")
                bal_save_losses(side, cats, types)
                name = f"oryx-{side.lower()}.html"
                bal_keep(name, raw)
                meta.setdefault("oryx", {})[side] = {"url": url, "read": now, "total": sum(x["n"] for x in cats), "copy": name}
            except (PullStopped, DataCapReached):
                raise
            except Exception as e:
                bad.append(f"{side}: {e}")
        for donor, url in ORYX_AID.items():
            try:
                _, raw, _ = fetch_bytes(url, limit=3_000_000, timeout=60)
                rows = oryx_aid_read(raw.decode("utf-8", "replace"))
                if not rows:
                    raise ValueError(f"Oryx's list of {donor}'s aid to Ukraine no longer reads the way Piquet reads it")
                bal_save_given(donor, rows)
                name = f"oryx-given-{re.sub(r'[^a-z]+', '-', donor.lower()).strip('-')}.html"
                bal_keep(name, raw)
                meta.setdefault("oryx_aid", {})[donor] = {"url": url, "read": now, "n": len(rows), "copy": name}
            except (PullStopped, DataCapReached):
                raise
            except Exception as e:
                bad.append(f"{donor}'s aid: {e}")
        if bad:
            raise ValueError("; ".join(bad))

    fns = {"milex": milex, "wb": wb, "deals": deals, "nato": nato, "oryx": oryx, "aid": lambda: aid_refresh(meta),
           "proc": lambda: proc_refresh(meta), "annc": annc_refresh, "cow": lambda: cow_refresh(meta), "fas": lambda: fas_refresh(meta),
           "gfp": lambda: gfp_refresh(meta), "csis": lambda: csis_refresh(meta), "forces": lambda: forces_check(meta)}
    parts = meta.setdefault("parts", {})
    for key, label in BAL_PARTS:
        if only is not None and key not in only:
            continue
        bal_step(label, meta=meta)
        t0 = time.time()
        try:
            fns[key]()
            parts[key] = {"label": label, "at": time.time(), "ok": True, "error": ""}
        except (PullStopped, DataCapReached) as e:
            parts[key] = {"label": label, "at": time.time(), "ok": False, "error": str(e)[:200]}
            kv_set("balance", meta)
            raise
        except Exception as e:
            errs[label] = str(e)[:200]
            parts[key] = {"label": label, "at": time.time(), "ok": False, "error": str(e)[:200]}
            log(f"balance: {label}: {e}")
            record("pull", "balance", "fail", f"Military balance: {label} failed: {str(e)[:200]}", secs=time.time() - t0)
    if only is None:
        meta["checked"] = now
    # The errors of this round; a retry keeps the earlier round's for the parts it did not read.
    meta["errors"] = {v["label"]: v["error"] for v in parts.values() if v.get("error")}
    kv_set("balance", meta)
    if meta.get("oryx") and (only is None or "oryx" in only):
        cost_oryx()
    return meta


def bal_due():
    """Whether the monthly round is due: only once the reader has filled it the first time."""
    m = bal_meta()
    return bool(m.get("on")) and time.time() - (m.get("checked") or 0) > BAL_MONTH


def bal_estimate(only=None):
    """What a press of Fill (the first time) or Update balance data downloads; only="failed", what Retry failed parts
    downloads (the Department of War's releases ride on the arms sales line)."""
    m = bal_meta()
    lines = []
    if not (m.get("milex") or {}).get("url"):
        lines.append({"key": "milex", "label": "SIPRI's military spending file, 1949 to last year (once, then when SIPRI publishes a new one each April)",
                      "mb": round((BAL_PAGE_MB + MILEX_MB) * FRAMING, 2), "basis": "estimate"})
    else:
        lines.append({"key": "milex", "label": "SIPRI's spending page, and its file only if a new one is out", "mb": round((BAL_PAGE_MB + MILEX_MB) * FRAMING, 2), "basis": "estimate"})
    first = not (m.get("deals") or {}).get("from")
    lines.append({"key": "deals", "label": f"SIPRI's arms transfers: every deal delivered since {BAL_FROM}" if first else f"SIPRI's arms transfers: deliveries of the last {BAL_RECENT} years again",
                  "mb": round((AT_ALL_MB if first else AT_RECENT_MB) * FRAMING, 2), "basis": "estimate"})
    lines.append({"key": "wb", "label": "The World Bank's armed forces personnel, total and share of the labour force (2 files)", "mb": round(len(WB_IND) * WB_MB * FRAMING, 2), "basis": "estimate"})
    if time.time() - ((m.get("cow") or {}).get("read") or 0) >= COW_EVERY:
        lines.append({"key": "cow", "label": "Correlates of War's National Material Capabilities file: military personnel and spending by country (twice a year)",
                      "mb": round(COW_MB * FRAMING, 2), "basis": "estimate"})
    lines.append({"key": "fas", "label": "FAS's Status of World Nuclear Forces page: each state's warheads", "mb": round(FAS_MB * FRAMING, 2), "basis": "estimate"})
    gr = (m.get("gfp") or {}).get("read") or {}
    n_gfp = sum(1 for c in counts_countries()["first"] if time.time() - (gr.get(c) or 0) >= GFP_EVERY)
    if n_gfp:
        lines.append({"key": "gfp", "label": f"Global Firepower: {n_gfp} countries' pages (once a month each), copied as analyst estimates",
                      "mb": round((n_gfp + 1) * GFP_MB * FRAMING, 2), "basis": "estimate"})
    if time.time() - ((m.get("csis") or {}).get("read") or 0) >= CSIS_EVERY:
        lines.append({"key": "csis", "label": "CSIS Missile Threat: every missile's page, 10 seconds apart (twice a year), about 165 pages",
                      "mb": round(165 * CSIS_MB * FRAMING, 2), "basis": "estimate"})
    n_fc = len(forces_checks_due())
    if n_fc:
        lines.append({"key": "forces", "label": f"New editions of the forces sources: {n_fc} listing page{'s' if n_fc != 1 else ''} (once a month each)",
                      "mb": round(n_fc * FORCES_CHECK_MB * FRAMING, 2), "basis": "estimate"})
    lines.append({"key": "nato", "label": "NATO's page, for its newest spending report (the report itself is linked, not downloaded)", "mb": round(0.34 * FRAMING, 2), "basis": "estimate"})
    lines.append({"key": "oryx", "label": "Oryx's lists of Russia's and Ukraine's equipment losses, each confirmed by a photo or video, and of "
                  + ", ".join(ORYX_AID) + "'s arms given to Ukraine", "mb": round((ORYX_MB + len(ORYX_AID) * ORYX_AID_MB) * FRAMING, 2), "basis": "estimate"})
    if not (m.get("fa") or {}).get("read") or time.time() - m["fa"]["read"] > FA_EVERY:
        lines.append({"key": "aid", "label": "ForeignAssistance.gov's country file: U.S. aid to every country by stage (every three months)", "mb": round(FA_MB * FRAMING, 2), "basis": "estimate"})
    lines.append({"key": "aid", "label": "Kiel's Ukraine Support Tracker page" + ("" if (m.get("kiel") or {}).get("url") else ", and its workbook the first time (then only when a new release is out)"),
                  "mb": round((KIEL_PAGE_MB + (0 if (m.get("kiel") or {}).get("url") else KIEL_MB)) * FRAMING, 2), "basis": "estimate"})
    first_p = not (m.get("proc") or {}).get("to")
    lines.append({"key": "proc", "label": "Arms sale notifications to Congress in the Federal Register" + (", two years back" if first_p else ", the new ones") + ", and the Department of War's releases",
                  "mb": round(((160 if first_p else 10) * FR_NOTICE_MB + 0.1) * FRAMING, 2), "basis": "estimate"})
    if only == "failed":
        bad = set(bal_failed())
        lines = [x for x in lines if x["key"] in bad or (x["key"] == "proc" and "annc" in bad)]
    return lines


def bal_month_mb():
    """What keeping it up costs a month: the page, the register's last six years, the World Bank files, NATO's page, Oryx's lists, and SIPRI's file once a year."""
    return round((BAL_PAGE_MB + AT_RECENT_MB + len(WB_IND) * WB_MB + MILEX_MB / 12 + 0.34 + ORYX_MB + len(ORYX_AID) * ORYX_AID_MB + 10 * FR_NOTICE_MB + 0.1 + FA_MB / 3 + KIEL_PAGE_MB + KIEL_MB / 2) * FRAMING, 2)


def un_slug(country):
    """The UN Register's name for a country, from its list (kept a month), or ""."""
    kept = kv_get("bal_un_list") or {}
    if not kept.get("list") or time.time() - kept.get("at", 0) > BAL_MONTH:
        _, t = fetch(UN_LIST)
        kept = {"at": time.time(), "list": [[x["name_en"], x["countryname_slug"]] for x in json.loads(t)]}
        kv_set("bal_un_list", kept)
    return next((slug for name, slug in kept["list"] if bal_country(name)[0] == country or name == country), "")


def bal_un_read(country):
    """Read one country's report to the UN Register (its holdings), pressed with its estimate. Returns how many
    figures it reported."""
    slug = un_slug(country)
    if not slug:
        raise LookupError(f"The UN Register has no {country}.")
    _, raw, _ = fetch_bytes(UN_API.format(slug), limit=4_000_000, timeout=60)
    rows = unroca_read(json.loads(raw.decode("utf-8", "replace")))
    with bal_db() as c:
        c.execute("DELETE FROM bal_fig WHERE country=? AND measure LIKE 'un:%'", (country,))
        c.executemany("INSERT OR REPLACE INTO bal_fig(country, year, measure, value, src, ref) VALUES(?,?,?,?,?,?)",
                      [(country, y, m, v, "UN Register", slug) for y, m, v in rows])
    bal_keep(f"un-{slug}.json", raw)
    meta = bal_meta()
    meta.setdefault("un", {})[country] = {"slug": slug, "read": time.time(), "n": len(rows)}
    kv_set("balance", meta)
    record("pull", "balance", "ok", f"UN Register for {country}: {len(rows)} figures")
    return {"country": country, "n": len(rows)}


def bal_state():
    st = kv_get("balance_run") or {}
    if st.get("state") == "running" and not BAL_RUN["run"]:
        st = dict(st, state="stopped", msg=st.get("msg") or "Stopped when Piquet closed.")
    return {**st, "run": BAL_RUN["run"]}


def bal_start(only=None):
    """Fill (the first time) or update the balance data, in the background, its estimate approved first. After the
    first fill the monthly round keeps it up. only="failed" reads again just the parts whose last read failed."""
    from piquet.settings import budget_blocks  # imported when called: defined later
    if BAL_RUN["run"]:
        raise ValueError("The balance data is already being read.")
    if not family_on("balance"):
        raise ValueError(FAMILY_OFF)
    if standby():
        raise ValueError("Piquet is on standby. Press Resume first.")
    why = budget_blocks()
    if why:
        raise ValueError(why)
    parts = None
    if only == "failed":
        parts = bal_failed()
        if not parts:
            raise ValueError("No part of the balance data failed last time.")
    st = {"state": "running", "at": time.time(), "msg": "", "step": "", "done": 0, "of": 0, "retry": bool(parts)}
    kv_set("balance_run", st)
    BAL_RUN.update(run=True, stop=False, st=st)

    def go():
        _WHO.kind = "app"
        STOP_CHECKS[threading.get_ident()] = lambda: "Stopped by you." if BAL_RUN["stop"] else "Stopped: Piquet went on standby." if standby() else ""
        try:
            m = bal_refresh(parts)
            # Filled once any part has been read; a fill where every part failed leaves the Fill button.
            m["on"] = bool(m.get("on")) or any(v.get("ok") for v in (m.get("parts") or {}).values())
            kv_set("balance", m)
            st.update(state="done" if m["on"] else "failed", msg="; ".join(f"{k}: {v}" for k, v in (m.get("errors") or {}).items())[:300])
        except PullStopped as e:
            st.update(state="stopped", msg=str(e)[:200])
        except Exception as e:
            st.update(state="failed", msg=str(e)[:200])
            log(f"balance: {traceback.format_exc()}")
        finally:
            STOP_CHECKS.pop(threading.get_ident(), None)
            st.update(at=time.time(), step="", done=0, of=0)
            kv_set("balance_run", st)
            BAL_RUN.update(run=False, stop=False, st=None)
            record("pull", "balance", "ok" if st["state"] == "done" and not st["msg"] else "fail" if st["state"] == "failed" else "warn" if st["msg"] else "info",
                   f"Military balance data: {st['state']}" + (f" ({st['msg']})" if st["msg"] else ""))
    threading.Thread(target=go, daemon=True, name="balance").start()
    return bal_state()


def bal_stop():
    if not BAL_RUN["run"]:
        raise ValueError("Nothing is being read.")
    BAL_RUN["stop"] = True
    return bal_state()


# ================================================================ military balance: what the pages show
# A country's figures, then or now; arms flowing into a set of countries; the sources line.

def bal_proof(measure, ref, year):
    """Where to check one figure: the source's own address (SIPRI's file, the World Bank's page for that country and
    year), where in it to look, and Piquet's kept copy."""
    m = bal_meta()
    if measure.startswith("un:"):
        return {"url": UN_API.format(ref), "how": f"UN Register, {ref}, military holdings, {UN_KINDS.get(measure[3:], measure)}, {year}",
                "copy": f"un-{ref}.json", "site": UN_SITE}
    if measure.startswith("cow_"):
        return {"url": COW_PAGE, "how": f"Correlates of War, NMC v7 abridged file, state {ref}, {year}, column {measure[4:]} (thousands)", "copy": "nmc7.zip",
                "cite": COW_CITE}
    if measure.startswith("gfp:"):
        return {"url": GFP_PAGE.format(ref or ""), "how": f"Global Firepower, {ref}, {GFP_LABEL.get(measure[4:], measure[4:])}, reviewed {year}", "site": GFP_LIST}
    if measure.startswith("fas_"):
        return {"url": FAS_PAGE, "how": f"FAS, Status of World Nuclear Forces table, column {FAS_LABELS.get(measure[4:], measure)}: {ref}", "copy": "fas-nuclear.html"}
    if measure in WB_IND:
        return {"url": WB_PROOF.format(ref or "", WB_IND[measure], year), "how": f"World Bank, {WB_IND[measure]}, {ref}, {year}", "copy": f"{measure}.zip"}
    sheet, _, raw = (ref or "|").partition("|")
    return {"url": (m.get("milex") or {}).get("url") or MILEX_PAGE, "how": f'SIPRI file, sheet "{sheet}", row "{raw}", column {year}', "copy": "milex.xlsx"}


def bal_series(country, measure, lo=None, hi=None, refs=False):
    q, a = "SELECT year, value, ref FROM bal_fig WHERE country=? AND measure=?", [country, measure]
    if lo:
        q, a = q + " AND year>=?", a + [lo]
    if hi:
        q, a = q + " AND year<=?", a + [hi]
    rows = list(bal_db().execute(q + " ORDER BY year", a))
    return rows if refs else [(y, v) for y, v, _ in rows]


def bal_recent(year, upto=None):
    """A yearly figure recent enough to stand for "now": SIPRI and the World Bank publish a year some months after
    it ends, so the last three years count. An older one (Afghanistan's spending, last given for 1977) is history."""
    try:
        return int(year) >= (upto or datetime.now(TZ).year) - 3
    except (TypeError, ValueError):
        return False


def bal_latest(country, measure, upto=None):
    s = bal_series(country, measure, hi=upto, refs=True)
    if not s:
        return None
    y, v, ref = s[-1]
    return {"year": y, "value": v, "src": BAL_SRC.get(measure, ""), "proof": bal_proof(measure, ref, y)}


def bal_current(country, measure, upto=None):
    """bal_latest for a personnel series, only while current (OLD_SERIES_YEARS); older figures are left out."""
    x = bal_latest(country, measure, upto)
    return x if x and int(x["year"]) >= (int(upto) if upto else datetime.now(TZ).year) - OLD_SERIES_YEARS else None


def bal_personnel(country, upto=None):
    """A country's personnel for the War Room's tables and cards: forces.json's best current active figure (tier and
    as-of date with it), else the World Bank series while current. {value, text, year, proof, tier, as_of} or None."""
    f = hold_figure(country, "personnel:active", upto)
    if f and f.get("forces") and f.get("value") is not None:
        tier = FORCES_TIER_WORDS.get(f.get("tier"), f.get("tier") or "")
        return {"value": f["value"], "text": f["text"], "year": f.get("as_of") or f["year"], "as_of": f.get("as_of", ""), "tier": tier,
                "proof": f["proof"], "label": "active", "src": f["cites"][0]["publisher"], "cites": f["cites"]}
    x = bal_current(country, "personnel", upto)
    return dict(x, text=f"{x['value']:,.0f}", as_of="", tier="old series", label="armed forces", src="World Bank (IISS)") if x else None


def bal_deals(where, args, limit=40):
    """The deals behind a total, largest first, each with what SIPRI lists and where to check it: ([deal], how many in all)."""
    c = bal_db()
    base = f"FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE {where}"
    n = c.execute(f"SELECT COUNT(DISTINCT d.id) {base}", args).fetchone()[0]
    out = []
    for (rn, sn, ordered, unsure, n_ord, weapon, descr, status, comments, src_file, got, tiv, years) in c.execute(
            f"SELECT d.recipient_name, d.supplier_name, d.ordered, d.ordered_unsure, d.n_ordered, d.weapon, d.descr, d.status, d.comments, d.src_file, "
            f"SUM(v.n), SUM(v.tiv), GROUP_CONCAT(v.year) {base} GROUP BY d.id ORDER BY SUM(v.tiv) DESC, d.ordered DESC LIMIT ?", list(args) + [limit]):
        ys = sorted({int(y) for y in str(years or "").split(",") if y})
        span = f"{ys[0]}" if len(ys) == 1 else f"{ys[0]} to {ys[-1]}" if ys else ""
        out.append({"text": f"{got:,} {weapon} ({descr}) from {sn} to {rn}" + (f", delivered {span}" if span else ""),
                    "detail": ", ".join(x for x in [f"ordered {ordered}{'?' if unsure else ''}", f"{n_ord:,} ordered" if n_ord else "", status.lower() if status else "",
                                                    comments, f"{tiv:,.1f} TIV m"] if x),
                    "proof": {"url": AT_PAGE, "how": f"SIPRI register: recipient {rn}, supplier {sn}, {weapon}, ordered {ordered}", "copy": src_file or ""},
                    "years": ys, "weapon": weapon or "", "descr": descr or "", "tiv": round(tiv or 0, 1)})
    return out, n


def bal_flow_total(side, name, lo, hi, by_name=False):
    """TIV delivered to (side='recipient') or from (side='supplier') one party over the years, over every partner,
    never the top N drawn. by_name reads SIPRI's own name (armed groups have no country)."""
    col = f"d.{side}_name" if by_name else f"d.{side}"
    r = bal_db().execute(f"SELECT SUM(v.tiv) FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE {col}=? AND v.year BETWEEN ? AND ?", (name, lo, hi)).fetchone()
    return round(r[0] or 0, 3)


def bal_imports_named(name, upto=None, limit=8):
    """Arms delivered to a recipient by SIPRI's own name (an armed group such as 'Houthi rebels (Yemen)', which has
    no country), over the last five years SIPRI has deliveries for, by supplier, with the full total."""
    c = bal_db()
    upto = upto or datetime.now(TZ).year
    dlast = c.execute("SELECT MAX(year) FROM bal_deliv").fetchone()[0]
    hi5 = min(upto, dlast) if dlast else upto
    lo5 = hi5 - 4
    by = []
    for k, n, t in c.execute("SELECT d.supplier, d.supplier_name, SUM(v.tiv) t FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.recipient_name=? "
                             "AND v.year BETWEEN ? AND ? GROUP BY d.supplier, d.supplier_name HAVING t>0 ORDER BY t DESC LIMIT ?", (name, lo5, hi5, limit)):
        deals, nd = bal_deals("d.recipient_name=? AND d.supplier=? AND d.supplier_name=? AND v.year BETWEEN ? AND ?", (name, k, n, lo5, hi5))
        ys = sorted({y for d_ in deals for y in d_["years"] if lo5 <= y <= hi5})
        what = list(dict.fromkeys(f"{d_['weapon']} ({d_['descr']})" if d_["descr"] else d_["weapon"] for d_ in deals if d_["weapon"]))[:3]
        by.append({"country": k or n, "tiv": round(t, 3), "deals": deals, "n_deals": nd, "years": ys, "what": what})
    return {"from": lo5, "to": hi5, "total": bal_flow_total("recipient", name, lo5, hi5, by_name=True), "by": by}


def bal_country_figs(country, upto=None, span=10):
    """One country's balance: spending (its line over span years, the share of GDP, per person), personnel, arms
    imports and exports (TIV over the last five years, by partner) and what it received since 1990 by kind, each with
    where to check it. upto: a year, for the figures as they stood then (a Compare column)."""
    m = bal_meta()
    upto = upto or datetime.now(TZ).year
    spend_r = bal_series(country, "usd_const", upto - span, upto, refs=True)
    spend = [(y, v) for y, v, _ in spend_r]
    first, last = (spend[0] if spend else None), (spend[-1] if spend else None)
    c = bal_db()
    # The five years end at the last year SIPRI has deliveries for, not at a year it has not covered yet.
    dlast = c.execute("SELECT MAX(year) FROM bal_deliv").fetchone()[0]
    hi5 = min(upto, dlast) if dlast else upto
    lo5 = hi5 - 4

    def flow(side, other):
        out = []
        for k, n, t in c.execute(f"SELECT d.{other}, d.{other}_name, SUM(v.tiv) t FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.{side}=? "
                                 f"AND v.year BETWEEN ? AND ? GROUP BY d.{other}, d.{other}_name HAVING t>0 ORDER BY t DESC LIMIT 8", (country, lo5, hi5)):
            deals, nd = bal_deals(f"d.{side}=? AND d.{other}=? AND d.{other}_name=? AND v.year BETWEEN ? AND ?", (country, k, n, lo5, hi5))
            ys = sorted({y for d_ in deals for y in d_["years"] if lo5 <= y <= hi5})
            # What was sent, the biggest deals first, each kind once: "Shahed-136 (loitering munition)".
            what = list(dict.fromkeys(f"{d_['weapon']} ({d_['descr']})" if d_["descr"] else d_["weapon"] for d_ in deals if d_["weapon"]))[:3]
            out.append({"country": k or n, "tiv": round(t, 3), "deals": deals, "n_deals": nd, "years": ys, "what": what})
        return out
    imports, exports = flow("recipient", "supplier"), flow("supplier", "recipient")
    got = {k: n for k, n in c.execute("SELECT d.kind, SUM(v.n) FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.recipient=? AND v.year<=? "
                                      "GROUP BY d.kind", (country, upto)) if n}
    received = []
    for k in BAL_KINDS:
        if got.get(k):
            deals, nd = bal_deals("d.recipient=? AND d.kind=? AND v.year<=?", (country, k, upto))
            received.append({"kind": k, "n": got[k], "deals": deals, "n_deals": nd})
    return {"country": country, "upto": upto,
            "spend": {"series": spend, "latest": last and {"year": last[0], "value": last[1]}, "base": (m.get("milex") or {}).get("base"),
                      "change": round((last[1] / first[1] - 1) * 100, 1) if first and last and first[1] and first[0] != last[0] else None,
                      "since": first and first[0], "proof": spend_r and bal_proof("usd_const", spend_r[-1][2], spend_r[-1][0]),
                      "since_proof": spend_r and bal_proof("usd_const", spend_r[0][2], spend_r[0][0])},
            "gdp_share": bal_latest(country, "gdp_share", upto), "per_capita": bal_latest(country, "per_capita", upto),
            "gov_share": bal_latest(country, "gov_share", upto), "personnel": bal_personnel(country, upto),
            "personnel_share": bal_current(country, "personnel_share", upto),
            "imports": {"from": lo5, "to": hi5, "total": bal_flow_total("recipient", country, lo5, hi5), "by": imports},
            "exports": {"from": lo5, "to": hi5, "total": bal_flow_total("supplier", country, lo5, hi5), "by": exports},
            "received": received, "received_since": (m.get("deals") or {}).get("from") or BAL_FROM}


def bal_flows(recipients, lo, hi, limit=60):
    """Arms delivered into these countries from lo to hi: one row a supplier, recipient and kind, with the number,
    TIV and the deals behind it, largest first."""
    if not recipients:
        return []
    q = ",".join("?" * len(recipients))
    out = []
    for s_, sn, r, k, n, t in bal_db().execute(
            f"SELECT d.supplier, d.supplier_name, d.recipient, d.kind, SUM(v.n), SUM(v.tiv) t FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal "
            f"WHERE d.recipient IN ({q}) AND v.year BETWEEN ? AND ? GROUP BY d.supplier, d.supplier_name, d.recipient, d.kind ORDER BY t DESC LIMIT ?",
            list(recipients) + [lo, hi, limit]):
        deals, nd = bal_deals("d.supplier=? AND d.supplier_name=? AND d.recipient=? AND d.kind=? AND v.year BETWEEN ? AND ?", (s_, sn, r, k, lo, hi), 12)
        out.append({"supplier": s_ or sn, "recipient": r, "kind": k, "n": n, "tiv": round(t, 3), "deals": deals, "n_deals": nd})
    return out


def bal_money(m):
    """US$ millions as a short amount: $42.5 bn, $850 m."""
    if m is None:
        return ""
    return f"${m / 1000:,.1f} bn" if abs(m) >= 1000 else f"${m:,.0f} m"


def bal_rows(country, upto=None):
    """One country's balance as rows for a pop-out's Balance tab: {key, group, label, text, num, note, src, proof},
    the spending line on its row, and on a total the deals behind it. key stays the same across years, so a Compare
    column can mark what changed."""
    f = bal_country_figs(country, upto)
    rows = []

    def add(key, group, label, text, num=None, note="", src="", **kw):
        rows.append({"key": key, "group": group, "label": label, "text": text, "num": num, "note": note, "src": src, **kw})
    sp = f["spend"]
    if sp["latest"]:
        ch = f", {'+' if sp['change'] > 0 else ''}{sp['change']}% since {sp['since']}" if sp["change"] is not None else ""
        add("spend", "Spending", "Military spending", bal_money(sp["latest"]["value"]), sp["latest"]["value"],
            f"{sp['latest']['year']}, constant {sp['base'] or ''} US${ch}".replace("constant  US$", "constant US$"), "SIPRI", spark=sp["series"],
            proof=sp["proof"], more=[{"text": f"{sp['since']}: {bal_money(sp['series'][0][1])}", "proof": sp["since_proof"]}] if sp["change"] is not None else [])
    for k, label, fmt in (("gdp_share", "Share of GDP", "{:.1f}%"), ("per_capita", "Per person", "${:,.0f}"), ("gov_share", "Share of government spending", "{:.1f}%")):
        x = f[k]
        if x:
            add(k, "Spending", label, fmt.format(x["value"]), x["value"], str(x["year"]) + (", current US$" if k == "per_capita" else ""), x["src"], proof=x["proof"])
    for k, label, fmt in (("personnel", "Armed forces personnel", "{:,.0f}"), ("personnel_share", "Share of the labour force", "{:.2f}%")):
        x = f[k]
        if x and x.get("as_of"):                                       # forces.json's best current figure, its tier and date
            add(k, "Forces", "Active personnel", x["text"], x["value"], f"{x['tier']}, as of {x['as_of']}", x["src"], proof=x["proof"], cites=x.get("cites") or [])
        elif x:
            add(k, "Forces", label, fmt.format(x["value"]), x["value"], str(x["year"]), x["src"], proof=x["proof"])
    for side, group, word in (("imports", "Arms imports", "From"), ("exports", "Arms exports", "To")):
        x = f[side]
        if x["by"]:
            add(side, group, f"{group}, {x['from']} to {x['to']}", f"{x['total']:,.0f} TIV m", x["total"], "SIPRI trend-indicator values, not prices", "SIPRI",
                proof={"url": AT_PAGE, "how": f"the sum of the partners below, {x['from']} to {x['to']}", "copy": bal_reg_copy()})
            for b in x["by"]:
                add(f"{side}:{b['country']}", group, f"{word} {b['country']}", f"{b['tiv']:,.0f} TIV m", b["tiv"], "", "SIPRI",
                    proof={"url": AT_PAGE, "how": "the deals listed", "copy": bal_reg_copy()}, deals=b["deals"], n_deals=b["n_deals"])
    for r in f["received"]:
        add(f"recv:{r['kind']}", f"Received since {f['received_since']}", r["kind"].capitalize(), f"{r['n']:,}", r["n"],
            "imports delivered, not a count of what is in service", "SIPRI", proof={"url": AT_PAGE, "how": "the deals listed", "copy": bal_reg_copy()},
            deals=r["deals"], n_deals=r["n_deals"])
    # What it reported holding to the UN Register, the newest year reported for each category.
    for k, label in UN_KINDS.items():
        x = bal_latest(country, "un:" + k, upto)
        if x:
            add(f"un:{k}", "Holdings reported to the UN", label, f"{x['value']:,.0f}", x["value"], f"{x['year']}, its own report", "UN Register", proof=x["proof"])
    if country in ORYX:
        for L in bal_losses(country):
            add(f"oryx:{L['category']}", "Equipment lost (Oryx, each confirmed by a photo or video)", L["category"], f"{L['n']:,}", L["n"],
                ", ".join(f"{k} {L[k]:,}" for k in ("destroyed", "damaged", "abandoned", "captured") if L[k]), "Oryx", proof=L["proof"],
                deals=L["types"], n_deals=L["n_types"])
    rows += hold_rows(country, upto)
    rows += dlv_rows(country, upto)
    rows += tr_rows(country, upto)
    rows += given_rows(country)
    rows += bal_nato_rows(country, upto)
    rows += aid_rows(country)
    return rows


def aid_rows(country):
    """Aid as rows for a country's Balance tab: U.S. aid to it by stage, and what donors committed against allocated."""
    rows = []
    A = aid_us(country)
    if A:
        g = f"U.S. aid received, fiscal years {A['from']} to {A['to']}"
        for st, word in FA_STAGE_WORD.items():
            if A["totals"][st]:
                yrs = [{"text": f"FY{y['fy']}: {bal_money(y[st]['usd'])}", "detail": word.lower(), "proof": y[st]["proof"]} for y in A["years"] if y.get(st)]
                note = "ForeignAssistance.gov, current dollars" + ("; State's and USAID's country plans only: supplemental laws and drawdowns show under obligated" if st in ("requested", "appropriated") else "")
                rows.append({"key": f"aid:{st}", "group": g, "label": word, "text": bal_money(A["totals"][st]), "num": A["totals"][st],
                             "note": note, "src": "ForeignAssistance.gov", "proof": yrs[0]["proof"] if yrs else None,
                             "deals": yrs, "n_deals": len(yrs)})
        if A["undisbursed"]:
            rows.append({"key": "aid:gap", "group": g, "label": "Obligated, not yet disbursed", "text": bal_money(A["undisbursed"]), "num": A["undisbursed"],
                         "note": "obligated less disbursed over these years", "src": "ForeignAssistance.gov",
                         "proof": {"url": FA_PAGE, "how": "the obligated and disbursed rows above", "copy": "aid-us.csv"}})
    K = aid_kiel_view()
    if K and country == "Ukraine":
        g = f"Aid received from every donor (Kiel, release {K['release']})"
        rows.append({"key": "kiel:total", "group": g, "label": "All donors", "text": f"{bal_money(K['total']['allocated'])} allocated of {bal_money(K['total']['committed'])} committed",
                     "num": K["total"]["allocated"], "note": "allocated against committed, bilateral", "src": "Kiel Institute",
                     "proof": {"url": KIEL_PAGE, "how": 'Kiel Ukraine Support Tracker, sheet "Country Summary ($)"', "copy": "aid-kiel.xlsx"}})
        for d in K["donors"]:
            rows.append({"key": f"kiel:{d['donor']}", "group": g, "label": d["donor"], "text": f"{bal_money(d['allocated'])} of {bal_money(d['committed'])}",
                         "num": d["allocated"], "note": ", ".join(f"{k} {bal_money(v[1])} of {bal_money(v[0])}" for k, v in d["kinds"].items() if v[0] or v[1]),
                         "src": "Kiel Institute", "proof": d["proof"]})
        for a in K["acts"]:
            rows.append({"key": f"act:{a['name'][:40]}", "group": "U.S. acts for Ukraine (as Kiel counts them)", "label": a["name"], "text": bal_money(a["total"]),
                         "num": a["total"], "note": "committed value as Kiel counts it", "src": "Kiel Institute",
                         "proof": {"url": a["sources"][0] if a["sources"] else KIEL_PAGE, "how": f'{a["name"]}, sheet "Summary of US acts"', "copy": "aid-kiel.xlsx"}})
    elif K:
        d = next((x for x in K["donors"] if x["donor"] == country), None)
        if d:
            rows.append({"key": "kiel:given", "group": f"Its aid to Ukraine (Kiel, release {K['release']})", "label": "Allocated of committed",
                         "text": f"{bal_money(d['allocated'])} of {bal_money(d['committed'])}", "num": d["allocated"],
                         "note": ", ".join(f"{k} {bal_money(v[1])} of {bal_money(v[0])}" for k, v in d["kinds"].items() if v[0] or v[1]), "src": "Kiel Institute", "proof": d["proof"]})
    return rows


def bal_losses(side, limit=40):
    """One side's Oryx losses by category, each with its types (the photo or video of each loss as Oryx links it)."""
    c = bal_db()
    o = (bal_meta().get("oryx") or {}).get(side) or {}
    out = []
    for cat, n_, de, da, ab, ca in c.execute("SELECT category, n, destroyed, damaged, abandoned, captured FROM bal_loss_cat WHERE side=? ORDER BY pos", (side,)):
        types = [{"text": f"{tn:,} {t}", "detail": ", ".join(x for x in [f"made in {og}" if og else "", f"destroyed {d1:,}" if d1 else "", f"damaged {d2:,}" if d2 else "",
                                                                      f"abandoned {d3:,}" if d3 else "", f"captured {d4:,}" if d4 else ""] if x),
                  "links": json.loads(lk or "[]")[:10],
                  "proof": {"url": (json.loads(lk or "[]") or [o.get("url") or ORYX[side]])[0], "how": f"Oryx: {tn:,} {t}, each loss with its own photo or video",
                            "copy": o.get("copy") or ""}}
                 for t, og, tn, d1, d2, d3, d4, lk in c.execute("SELECT type, origin, n, destroyed, damaged, abandoned, captured, links FROM bal_loss WHERE side=? AND category=? "
                                                                "ORDER BY n DESC LIMIT ?", (side, cat, limit))]
        nt = c.execute("SELECT COUNT(*) FROM bal_loss WHERE side=? AND category=?", (side, cat)).fetchone()[0]
        out.append({"category": cat, "n": n_, "destroyed": de, "damaged": da, "abandoned": ab, "captured": ca, "types": types, "n_types": nt,
                    "proof": {"url": o.get("url") or ORYX[side], "how": f'Oryx, the list of {side}\'s losses, heading "{cat}"', "copy": o.get("copy") or ""}})
    return out


_NATO = {"at": None, "data": {}}
# How each copied table shows on a member's Balance tab: (key, label, the value as text).
NATO_SHOW = (("2con", "Core defence spending, constant 2021 US$", lambda v: bal_money(v)),
             ("2cur", "Core defence spending, current US$", lambda v: bal_money(v)),
             ("3", "Share of GDP", lambda v: f"{v:.2f}%"),
             ("7", "Military personnel", lambda v: f"{v * 1000:,.0f}"),
             ("8eq", "Equipment, share of spending", lambda v: f"{v:.2f}%"),
             ("8pe", "Personnel, share of spending", lambda v: f"{v:.2f}%"))


_AFR = {"at": None, "data": {}}


def afr_file():
    """dow-afr.json, the Department of War's Agency Financial Report figures copied by hand with their pages, read
    again whenever it changes on disk; {} if none."""
    path = fact_path("dow-afr.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _AFR["at"]:
            with open(path, encoding="utf-8") as f:
                _AFR.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _AFR.update(at=None, data={})
    return _AFR["data"]


def afr_report(upto=None):
    """The newest report copied (or the newest up to a year), or None."""
    reps = [r for r in afr_file().get("reports") or [] if r.get("figures") and (not upto or int(r.get("fy") or 0) <= int(upto))]
    return max(reps, key=lambda r: int(r.get("fy") or 0)) if reps else None


_BUDGET = {"at": None, "data": {}}


def budget_file():
    """dow-budget.json, the Department of War's budget books for a year (weapons book, P-1, force structure changes,
    PDI) from dated archive copies, read again whenever it changes on disk; {} if none."""
    path = fact_path("dow-budget.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _BUDGET["at"]:
            with open(path, encoding="utf-8") as f:
                _BUDGET.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _BUDGET.update(at=None, data={})
    return _BUDGET["data"]


def budget_latest(upto=None):
    """The newest budget year copied (or the newest up to a year), or None."""
    bs = [b for b in budget_file().get("budgets") or [] if not upto or int(b.get("fy") or 0) <= int(upto)]
    return max(bs, key=lambda b: int(b.get("fy") or 0)) if bs else None


def budget_cite(b, doc, pdf=None, where="", says="", kind="official"):
    """A citation to one of a budget year's books: the page itself, and the dated archive copy it was read from."""
    d = b["docs"][doc]
    days = None
    try:
        days = (datetime.now(TZ).date() - datetime.fromisoformat(d["archived"]).date()).days
    except (KeyError, ValueError):
        pass
    at = f"#page={pdf}" if pdf else ""
    return cnt_cite(b.get("publisher", ""), d["title"], d["url"] + at, "count", says, where, d.get("published", ""),
                    archive=d.get("archive", "") + at if d.get("archive") else "", archived=d.get("archived", ""), archived_days=days, kind=kind)


def nato_file():
    """nato.json, NATO's figures copied by hand from its report, read again whenever it changes on disk; {} if none."""
    path = fact_path("nato.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _NATO["at"]:
            with open(path, encoding="utf-8") as f:
                _NATO.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _NATO.update(at=None, data={})
    return _NATO["data"]


def bal_nato_rows(country, upto=None):
    """NATO's own figures for a member: copied by hand from its report into nato.json (its letters are shapes a program
    cannot read), each value linked to its page, table, row and column; the newest year up to upto, every year beneath.
    A member of a newer report than the one copied, or with nothing copied, gets the report's tables linked."""
    from piquet.warroom import load_groups  # imported when called: defined later
    members = next((set(g.get("_members") or []) for g in load_groups() if g["id"] == "nato"), set())
    if country not in members:
        return []
    nat, nf = bal_meta().get("nato") or {}, nato_file()
    rep, row = nf.get("report") or {}, NATO_ROW.get(country, country)
    out = []
    if rep:
        g = f"NATO's own figures ({rep['title'].rsplit('(', 1)[-1].rstrip(')')} report, copied by hand)"
        for key, label, fmt in NATO_SHOW:
            t = (nf.get("tables") or {}).get(key) or {}
            vals = (t.get("rows") or {}).get(row)
            if not vals:
                continue
            proof = lambda y: {"url": f"{rep['url']}#page={t['page']}", "how": f'NATO, {rep["title"]}, page {t["page"]}, {t["table"]} ({t["label"]}), row "{row}", column {y}', "copy": ""}
            yrs = [(y, v) for y, v in zip(t["years"], vals) if v is not None]
            pick = [(y, v) for y, v in yrs if not upto or int(y[:4]) <= int(upto)] or yrs[:1]
            if not pick:
                continue
            y, v = pick[-1]
            out.append({"key": f"nato:{key}", "group": g, "label": label, "text": fmt(v), "num": v,
                        "note": f"{y[:4]}" + (", NATO's estimate" if y.endswith("e") else ""), "src": "NATO", "proof": proof(y),
                        "deals": [{"text": f"{yy[:4]}{' (estimate)' if yy.endswith('e') else ''}: {fmt(vv)}", "proof": proof(yy)} for yy, vv in reversed(yrs)],
                        "n_deals": len(yrs)})
    if not nat.get("url") or nat["url"].rsplit("/", 1)[-1] == rep.get("file"):
        return out
    pages = NATO_PAGES.get(nat["url"].rsplit("/", 1)[-1], {})
    row = NATO_ROW.get(country, country)
    return out + [{"key": f"natolink:{t}", "group": f"NATO's own figures ({nat['year']} report)", "label": label, "text": f"page {pages[t]}" if t in pages else "the report",
             "num": None, "note": f'row "{row}"', "src": "NATO",
             "proof": {"url": nat["url"] + (f"#page={pages[t]}" if t in pages else ""), "how": f'NATO, Defence Investment of NATO Countries, {label.split("(")[-1].rstrip(")")}, row "{row}"'}}
            for t, label in NATO_TABLES]


# ================================================================ holdings: what a country fields, copied by hand
# holdings.json keeps published holdings tables (IISS's Military Balance figures as Demagog printed them, and more as
# they are copied), every value exactly as printed, every figure citing its source with the row and column to look at.
_HOLD = {"at": None, "data": {}}


def holdings_file():
    """holdings.json, read again whenever it changes on disk; {} if none."""
    path = fact_path("holdings.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _HOLD["at"]:
            with open(path, encoding="utf-8") as f:
                _HOLD.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _HOLD.update(at=None, data={})
    return _HOLD["data"]


def hold_val(v):
    """(number, qualifier) of a value as printed: 180 -> (180, ""), [605, "about"] -> (605, "about"), null -> (None, "")."""
    if isinstance(v, list) and v and isinstance(v[0], (int, float)):
        return v[0], str(v[1]) if len(v) > 1 else ""
    return (v, "") if isinstance(v, (int, float)) else (None, "")


def hold_text(v):
    n_, q = hold_val(v)
    return "" if n_ is None else (f"{q} " if q else "") + f"{n_:,.0f}"


def hold_cite(src_id, where, year, says=""):
    """One numbered source of a figure: who published it, where to look, what it says. role "count": the figure itself."""
    s_ = (holdings_file().get("sources") or {}).get(src_id) or {}
    title = f"{s_.get('publisher', '')}, {s_.get('title', '')} {year}".strip(", ")
    return {"publisher": s_.get("publisher", ""), "title": title, "via": s_.get("via", ""), "via_title": s_.get("via_title", ""),
            "url": s_.get("url", ""), "where": f'row "{where}", column {year}', "published": s_.get("published", ""), "copied": s_.get("copied", ""),
            "says": says, "role": "count"}


def hold_proof(c):
    """A cite as a figure's link: the source's address and where in it to look."""
    via = f", via {c['via']} ({c['via_title']})" if c.get("via") else ""
    return {"url": c["url"], "how": f"{c['title']}{via}: {c['where']}", "copy": ""}


def hold_tables(country):
    return ((holdings_file().get("countries") or {}).get(country) or {}).get("tables") or []


def hold_countries():
    return sorted((holdings_file().get("countries") or {}).keys())


def hold_check(country=None):
    """Where a table's types do not add up to their total, year by year: [text]. Empty when every total agrees."""
    bad = []
    for c in ([country] if country else hold_countries()):
        for t in hold_tables(c):
            rows = {r["key"]: r for r in t["rows"]}
            for r in t["rows"]:
                if not r.get("total"):
                    continue
                kids = [k for k in t["rows"] if k.get("of") == r["key"]]
                for i, y in enumerate(t["years"]):
                    tot = hold_val(r["values"][i])[0]
                    parts = [hold_val(k["values"][i])[0] for k in kids]
                    if tot is None or not kids or any(p_ is None for p_ in parts):
                        continue
                    if abs(sum(parts) - tot) > 0.5:
                        bad.append(f"{c}, {t['source']}, {y}: {r['label']} {tot:,.0f} but its types add up to {sum(parts):,.0f}")
            for r in t["rows"]:
                if r.get("of") and r["of"] not in rows:
                    bad.append(f"{c}, {t['source']}: {r['label']} names a total ({r['of']}) the table does not have")
    return bad


HOLD_PERSONNEL_YEARS = 1   # holdings personnel is shown only from an edition this many years old at most
HOLD_OLD = 2   # a holdings count from a source more than this many years old is left out


def hold_age(year, upto=None):
    """How many years old a holdings count is: its source's edition year against now (or upto). None when undated."""
    try:
        return max(0, int(upto or datetime.now(TZ).year) - int(year))
    except (TypeError, ValueError):
        return None


def hold_dated(year, upto=None):
    """A count's measurement year in words, old ones said so: "2025", "2022, 4 years old"."""
    a = hold_age(year, upto)
    return f"{year}" + (f", {a} years old" if a is not None and a > HOLD_OLD else "")


def hold_figure(country, key, upto=None, raw=False):
    """One holdings figure, the newest year up to upto with a value in any of the country's tables (a newer source is
    preferred to an older one): {value, q, text, year, age, old, published, label, group, cites, how, proof}. None
    when no table has it."""
    if key.startswith("personnel:") and not raw:
        if forces_figure(country, key, upto) or any(f.get("key") == key for f in (forces_file().get("countries") or {}).get(country) or []) \
                or (key == "personnel:active" and forces_nato(country, upto)):
            return forces_figure(country, key, upto)      # forces.json holds this measure: its current figure or none
    best = None
    for t in hold_tables(country):
        r = next((x for x in t["rows"] if x["key"] == key), None)
        if not r:
            continue
        yrs = [(y, v) for y, v in zip(t["years"], r["values"]) if hold_val(v)[0] is not None and (not upto or int(y) <= int(upto))]
        if not yrs:
            continue
        y, v = max(yrs, key=lambda x: x[0])
        pub = ((holdings_file().get("sources") or {}).get(t["source"]) or {}).get("published") or ""
        if best is None or (int(y), pub) > (int(best[0]), best[3]):
            best = (y, v, (t, r), pub)
    if best is None:
        return None
    y, v, (t, r), pub = best
    age = hold_age(y, upto)
    if age is not None and key.startswith("personnel:") and age > HOLD_PERSONNEL_YEARS:
        return None                                       # older personnel is not current: left out
    # Older equipment stays, marked old with its age.
    c = hold_cite(t["source"], r["where"], y, hold_text(v))
    return {"value": hold_val(v)[0], "q": hold_val(v)[1], "text": hold_text(v), "year": y, "age": age, "old": bool(age is not None and age > HOLD_OLD),
            "published": pub, "label": r["label"], "group": r["group"],
            "cites": [c], "how": f"{c['title']} figure, as {c['via'] or c['publisher']} printed it", "proof": hold_proof(c)}


# forces.json keeps armed forces personnel from the newest edition of each source, ranked by tier (the country's own
# government first). A measure shows its best current figure; the others are listed beneath it. A figure older than
# FORCES_CURRENT_DAYS is never shown as current, and with no current figure the measure is left out.
FORCES_TIERS = ("official", "government", "research", "analyst", "old")
FORCES_TIER_WORDS = {"official": "official", "government": "government estimate", "research": "research", "analyst": "analyst estimate", "old": "old series"}
FORCES_CURRENT_DAYS = 548      # about 18 months
OLD_SERIES_YEARS = 2           # the World Bank's and COW's personnel series are shown only this many years back
_FORCES = {"at": None, "data": {}}


def forces_file():
    """forces.json, read again whenever it changes on disk; {} if none."""
    path = fact_path("forces.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _FORCES["at"]:
            with open(path, encoding="utf-8") as f:
                _FORCES.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _FORCES.update(at=None, data={})
    return _FORCES["data"]


def forces_day(upto=None):
    """The day figures are judged against: today, or 31 December of upto's year."""
    return datetime(int(upto), 12, 31, tzinfo=TZ).date() if upto else datetime.now(TZ).date()


def forces_age(f, upto=None):
    """Days between a figure's as_of and today (or upto); None when undated."""
    try:
        return (forces_day(upto) - datetime.fromisoformat(str(f.get("as_of"))[:10]).date()).days
    except (TypeError, ValueError):
        return None


def forces_cite(f):
    """One figure's source in the holdings cite shape, with its page linked and its archived copy."""
    s_ = f.get("_src") or (forces_file().get("sources") or {}).get(f.get("source")) or {}
    page = f.get("pdf_page") or f.get("page")
    url = s_.get("url", "") + (f"#page={page}" if page else "")
    days = None
    if s_.get("archived"):
        try:
            days = (datetime.now(TZ).date() - datetime.fromisoformat(s_["archived"]).date()).days
        except ValueError:
            pass
    where = (f"p. {f['page']}, " if f.get("page") else "") + str(f.get("where") or "")
    return {"publisher": s_.get("publisher", ""), "title": s_.get("title", ""), "via": s_.get("via", ""), "via_title": s_.get("via_title", ""),
            "url": url, "where": where, "published": s_.get("published", ""), "copied": s_.get("copied", ""), "says": f.get("says", ""), "role": "count",
            "archive": (s_.get("archive", "") + (f"#page={page}" if page else "")) if s_.get("archive") else "", "archived": s_.get("archived", ""),
            "archived_days": days, "tier": s_.get("tier", ""), "kind": "official" if s_.get("tier") in ("official", "government") else "academic" if s_.get("tier") == "research" else "analysts"}


def forces_nato(country, upto=None):
    """A NATO member's military personnel as it reported it to NATO (Table 7 of the report copied into nato.json): a
    forces row of tier official, as of the report's cutoff for its newest year (an estimate, 2026e, says so)."""
    from piquet.warroom import load_groups  # imported when called: defined later
    if country not in next((set(g.get("_members") or []) for g in load_groups() if g["id"] == "nato"), set()):
        return None
    nf = nato_file()
    rep, t = nf.get("report") or {}, (nf.get("tables") or {}).get("7") or {}
    vals = (t.get("rows") or {}).get(NATO_ROW.get(country, country))
    if not rep or not vals:
        return None
    yrs = [(y, v) for y, v in zip(t["years"], vals) if v is not None and (not upto or int(y[:4]) <= int(upto))]
    if not yrs:
        return None
    y, v = yrs[-1]
    cut = rep.get("cutoff") or f"{y[:4]}-12-31"
    as_of = cut if y[:4] == cut[:4] else f"{y[:4]}-12-31"
    words = f"{v:g} thousand military personnel in {y[:4]}" + (" (NATO's estimate)" if y.endswith("e") else "")
    return {"key": "personnel:active", "label": "Active", "value": [round(v * 1000), "about"] if y.endswith("e") else round(v * 1000), "as_of": as_of,
            "page": t.get("page"), "where": f'{t.get("table", "Table 7")} ({t.get("label", "")}), row "{NATO_ROW.get(country, country)}", column {y}', "says": words,
            "_src": {"publisher": "NATO", "title": rep.get("title", ""), "url": rep.get("url", ""), "published": cut, "copied": rep.get("copied", ""), "tier": "official",
                     "note": "Each member's own figures as reported to NATO."}}


def forces_figures(country, key, upto=None):
    """Every figure forces.json holds for a measure up to upto, and a NATO member's own reported total, best first:
    current before old, then by tier, then newest. Each: the row with its age (days), current flag and tier."""
    out = []
    nat = forces_nato(country, upto) if key == "personnel:active" else None
    for f in ((forces_file().get("countries") or {}).get(country) or []) + ([nat] if nat else []):
        if f.get("key") != key:
            continue
        if upto and str(f.get("as_of", ""))[:4].isdigit() and int(str(f["as_of"])[:4]) > int(upto):
            continue
        tier = (f.get("_src") or (forces_file().get("sources") or {}).get(f.get("source")) or {}).get("tier", "old")
        age = forces_age(f, upto)
        out.append(dict(f, age=age, current=age is not None and age <= FORCES_CURRENT_DAYS, tier=tier))
    rank = {t: i for i, t in enumerate(FORCES_TIERS)}
    newest = lambda f: -int((re.sub(r"\D", "", str(f.get("as_of") or "")) + "00000000")[:8])
    return sorted(out, key=lambda f: (not f["current"], rank.get(f["tier"], 9), newest(f)))


def forces_figure(country, key, upto=None):
    """A measure's best current figure in hold_figure's shape, the other figures as more cites and its services as
    types. None when forces.json has no current figure for it."""
    figs = [f for f in forces_figures(country, key, upto) if f["current"]]
    if not figs:
        return None
    best = figs[0]
    v, q = hold_val(best.get("value"))
    c = forces_cite(best)
    others = [dict(forces_cite(f), role="other count") for f in figs[1:]]
    h = hold_figure(country, key, upto, raw=True)                      # a current holdings edition, beside it
    if h:
        others += [dict(c_, role="other count", kind="academic") for c_ in h["cites"]]
    kids = []
    for f in (forces_file().get("countries") or {}).get(country) or []:
        if f.get("of") == key:
            k = forces_figure(country, f["key"], upto)
            if k:
                kids.append(dict(k, key=f["key"]))
    year = str(best.get("as_of", ""))[:4]
    tier = FORCES_TIER_WORDS.get(best["tier"], best["tier"])
    text = hold_text(best.get("value")) if v is not None else "not published"
    how = f"{c['publisher']}, {c['title']}" + (f", as {c['via']} reported it" if c.get("via") else "") + f" ({tier}, as of {best.get('as_of', '')})"
    if v is None and kids:
        how += f". No source gives a total; its services are listed, not added up"
    return {"value": v, "q": q, "text": text, "year": year, "age": hold_age(year, upto), "old": False, "published": c["published"], "label": best.get("label", ""),
            "group": "Personnel", "cites": [c] + others, "how": how, "proof": {"url": c["url"], "how": how, "copy": "", "archive": c["archive"], "archived": c["archived"]},
            "tier": best["tier"], "as_of": best.get("as_of", ""), "kids": kids, "forces": True}


FORCES_CHECK_MB = 0.3          # one source's listing page, or its archived copy


def forces_check(meta, now=None):
    """The monthly look for new editions: each forces.json source whose check is due has its listing page read (its
    newest Internet Archive copy where the site refuses automated reads) and searched for the words a new edition
    would carry. A hit is kept, logged, and shown on the Counts page of every country citing that source until a
    newer edition is copied in (the source's published date passes the hit's)."""
    now = now or time.time()
    st = meta.setdefault("forces", {})
    bad = []
    for sid, s_ in (forces_file().get("sources") or {}).items():
        ck = s_.get("check") or {}
        if not ck.get("url") or now - ((st.get(sid) or {}).get("at") or 0) < int(ck.get("every_days") or 30) * 86400:
            continue
        try:
            arch = ""
            if ck.get("archive"):
                _, t = fetch("https://archive.org/wayback/available?url=" + quote(ck["url"], safe=""))
                snap = (json.loads(t).get("archived_snapshots") or {}).get("closest") or {}
                ts = snap.get("timestamp") or ""
                if not ts or str(snap.get("status")) != "200":
                    raise ValueError("the Internet Archive has no copy of its listing page")
                arch = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"
                _, page = fetch(f"https://web.archive.org/web/{ts}id_/{ck['url']}")
            else:
                _, page = fetch(ck["url"])
            text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page or "")))
            m = re.search(ck.get("match") or r"(?!)", text)
            hit = text[max(0, m.start() - 80):m.end() + 80].strip() if m else ""
            prev = st.get(sid) or {}
            st[sid] = {"at": now, "archived": arch, "error": "", "hit": hit or prev.get("hit", ""), "hit_at": (now if hit and hit != prev.get("hit") else prev.get("hit_at")) if hit or prev.get("hit") else None}
            if hit and hit != prev.get("hit"):
                record("pull", "balance", "ok", f"Forces: a new edition may be out for {s_.get('publisher', '')}, {s_.get('title', '')}: \u201c{hit[:160]}\u201d")
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            st[sid] = dict(st.get(sid) or {}, at=now, error=str(e)[:200])
            bad.append(f"{s_.get('publisher', sid)}: {e}")
    if bad:
        raise ValueError("; ".join(bad))


def forces_new_editions(country):
    """Sources this country's figures cite whose check found what may be a new edition not copied in yet."""
    st = (bal_meta().get("forces") or {})
    S = forces_file().get("sources") or {}
    out = []
    for sid in dict.fromkeys(f.get("source") for f in (forces_file().get("countries") or {}).get(country) or []):
        h = st.get(sid) or {}
        s_ = S.get(sid) or {}
        if not h.get("hit") or not h.get("hit_at"):
            continue
        try:
            if datetime.fromisoformat(s_.get("published", "")[:10]).timestamp() >= h["hit_at"]:
                continue                                   # a newer edition was copied in after the hit
        except ValueError:
            pass
        out.append({"source": sid, "publisher": s_.get("publisher", ""), "title": s_.get("title", ""), "words": h["hit"][:240],
                    "url": (s_.get("check") or {}).get("url", ""), "archived": h.get("archived", ""), "at": h["hit_at"]})
    return out


def forces_checks_due(now=None):
    now = now or time.time()
    st = bal_meta().get("forces") or {}
    return [sid for sid, s_ in (forces_file().get("sources") or {}).items() if (s_.get("check") or {}).get("url")
            and now - ((st.get(sid) or {}).get("at") or 0) >= int(s_["check"].get("every_days") or 30) * 86400]


# Fetch sources (pressed by the user): each forces.json source with a "fetch" entry is opened in headless Chrome as
# it is (its own user agent, nothing disguised, no way around a block), one document at a time, never following links
# beyond the one document "doc" names; a PDF it downloads or the page it renders is saved under data/forces/<source>.
# A source Chrome cannot get is read from its newest Internet Archive copy instead. Read fetched files then finds each
# figure's sentence in the saved file ("find" on the figure's row) for the user to confirm before forces.json changes.
FORCES_DIR = os.path.join(DATA, "forces")
FORCES_FETCH_MB = 3.0          # a source's document, about
FORCES_GAP = 20                # seconds between sources, so no burst of new connections leaves this address


def forces_pipe_chrome(url, doc=None, wait=40):
    """(kind, bytes, final url) of one document opened in headless Chrome: a file it downloads (a PDF), or the page
    after its scripts ran. doc: a pattern for the one link on that page to open instead (the highest-sorting match).
    None without Chrome, on Windows, or when nothing came."""
    import select as _sel, subprocess as _sp, shutil as _sh, tempfile as _tf
    path = browser_bin()
    if WINDOWS or not path or not CFG.get("browser", {}).get("enabled", True) or BW["block"]:
        return None
    host = urlparse(url).netloc
    if no_fetch(host) or no_fetch(host, urlparse(url).path):
        traffic_refused(url, f"{host} is never opened in Chrome (its terms)")
        return None
    if ip_flagged(host) or chrome_refused(host):
        traffic_refused(url, f"{host} is flagged by your ISP" if ip_flagged(host) else f"{host} showed Chrome a bot check; its archived copy is read instead")
        return None
    dl = _tf.mkdtemp(prefix="dl-", dir=os.path.join(DATA))
    prof = os.path.join(DATA, "chrome-forces")
    os.makedirs(os.path.join(prof, "Default"), exist_ok=True)
    try:                                                               # a PDF downloads instead of opening in Chrome's viewer
        pf = os.path.join(prof, "Default", "Preferences")
        pr = json.load(open(pf)) if os.path.exists(pf) else {}
        pr.setdefault("plugins", {})["always_open_pdf_externally"] = True
        pr.setdefault("download", {}).update(prompt_for_download=False)
        with open(pf, "w") as fh:
            json.dump(pr, fh)
    except (OSError, ValueError):
        pass
    to_r, to_w = os.pipe()
    from_r, from_w = os.pipe()

    def wire():
        os.dup2(to_r, 100)
        os.dup2(from_w, 101)
        os.dup2(100, 3)
        os.dup2(101, 4)
    args = [path, "--headless=new", "--remote-debugging-pipe", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--mute-audio", "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-pings",
            f"--user-data-dir={os.path.join(DATA, 'chrome-forces')}", "about:blank"]
    buf, ids = b"", [0]

    def talk(method, sid=None, wait_s=20, **params):
        nonlocal buf
        if method:
            ids[0] += 1
            msg = {"id": ids[0], "method": method, "params": params}
            os.write(to_w, json.dumps(dict(msg, sessionId=sid) if sid else msg).encode() + b"\0")
        end = time.time() + wait_s
        while True:
            while b"\0" in buf:
                raw, buf = buf.split(b"\0", 1)
                m = json.loads(raw)
                if method and m.get("id") == ids[0]:
                    return m.get("result") or {}
            left = end - time.time()
            if left <= 0:
                if not method:
                    return {}
                raise TimeoutError(method)
            if _sel.select([from_r], [], [], left)[0]:
                piece = os.read(from_r, 1 << 20)
                if not piece:
                    raise OSError("Chrome closed")
                buf += piece

    def done_file():
        """A finished PDF in the download folder; anything else Chrome drops there is ignored."""
        for f in os.listdir(dl):
            if not f.endswith(".crdownload"):
                with open(os.path.join(dl, f), "rb") as fh:
                    if fh.read(5) == b"%PDF-":
                        return os.path.join(dl, f)
        return None

    out, t0 = None, time.time()
    with BROWSER_LOCK, chrome_counted():
        p = _sp.Popen(args, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, preexec_fn=wire, pass_fds=(3, 4), **NEW_GROUP)
        for fd in (to_r, from_w):
            os.close(fd)
        try:
            talk("Browser.setDownloadBehavior", behavior="allow", downloadPath=dl)
            tid = talk("Target.createTarget", url="about:blank")["targetId"]
            sid = talk("Target.attachToTarget", targetId=tid, flatten=True)["sessionId"]
            for hop in range(2):
                talk("Page.navigate", sid, url=url)
                end = time.time() + wait
                html_ = ""
                while time.time() < end:
                    talk(None, wait_s=1)
                    f = done_file()
                    if f:
                        with open(f, "rb") as fh:
                            out = ("pdf", fh.read(), url)
                        break
                    if any(x.endswith(".crdownload") for x in os.listdir(dl)):
                        continue                                       # a download under way
                    st = talk("Runtime.evaluate", sid, expression="document.readyState", returnByValue=True).get("result", {}).get("value")
                    if st == "complete" and time.time() - t0 > 6:
                        h = talk("Runtime.evaluate", sid, expression="document.documentElement.outerHTML", returnByValue=True).get("result", {}).get("value") or ""
                        if len(h) > 1500 or time.time() > end - 2:     # a near-empty page may be a download about to start
                            html_ = h if len(h) > 1500 else ""
                            break
                if out:
                    break
                if doc and hop == 0 and html_:
                    hits = sorted({urljoin(url, h) for h in re.findall(r'href="([^"]+)"', html_) if re.search(doc, urljoin(url, h))}, reverse=True)
                    if hits:
                        url = hits[0]
                        continue
                if html_:
                    out = ("html", html_.encode("utf-8"), url)
                break
        except (OSError, TimeoutError, ValueError, KeyError) as e:
            log(f"forces: Chrome on {url}: {e}")
        finally:
            kill_tree(p)
            p.wait()
            for fd in (to_w, from_r):
                os.close(fd)
            _sh.rmtree(dl, ignore_errors=True)
    if out and out[0] == "html" and CHALLENGE.search(out[1][:5000].decode("utf-8", "replace")):
        out = None                                                     # a bot check: refused, not got around
        chrome_refused_mark(host, "A bot check or challenge page")
        refusal_note(url, "challenge", "", "page", via="chrome")
    traffic_add({"kind": "chrome", "method": "CHROME", "url": url, "during": "forces", "thread": threading.current_thread().name,
                 "ok": bool(out), "err": "" if out else "Nothing came", "ms": round((time.time() - t0) * 1000), "bytes": len(out[1]) if out else 0})
    return out


def forces_archive_get(url):
    """(kind, bytes, archived url, archive date) of the newest Internet Archive copy of a document, or None."""
    _, t = fetch("https://archive.org/wayback/available?url=" + quote(url, safe=""))
    snap = (json.loads(t).get("archived_snapshots") or {}).get("closest") or {}
    ts = snap.get("timestamp") or ""
    if not ts or str(snap.get("status")) != "200":
        return None
    _, raw, _ = fetch_bytes(f"https://web.archive.org/web/{ts}id_/{url}", limit=80_000_000, timeout=300)
    return ("pdf" if raw[:5] == b"%PDF-" else "html", raw, f"https://web.archive.org/web/{ts}/{url}", f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}")


def forces_fetch_list():
    return [(sid, s_) for sid, s_ in (forces_file().get("sources") or {}).items() if (s_.get("fetch") or {}).get("url")]


def forces_fetch(chrome=None, archive=None):
    """Fetch sources: each source's document by Chrome, else its archived copy, saved under data/forces/<source>/."""
    if not family_on("forces"):
        raise ValueError(FAMILY_OFF)
    chrome, archive = chrome or forces_pipe_chrome, archive or forces_archive_get
    st = kv_get("forces_fetch") or {}
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    last = 0.0
    for sid, s_ in forces_fetch_list():
        f = s_["fetch"]
        if last and time.time() - last < FORCES_GAP:
            time.sleep(FORCES_GAP - (time.time() - last))              # one source at a time, well spaced
        last = time.time()
        rec = {"at": time.time(), "url": f["url"], "route": "", "file": "", "error": "", "archived": ""}
        try:
            got = chrome(f["url"], f.get("doc"))
            if got:
                kind, raw, final = got
                rec.update(route="chrome", url=final)
            else:
                a = archive(f.get("archive_url") or f["url"])
                if not a:
                    raise ValueError("Chrome got nothing and the Internet Archive has no copy")
                kind, raw, final, rec["archived"] = a
                rec.update(route="archive", url=final)
            os.makedirs(os.path.join(FORCES_DIR, sid), exist_ok=True)
            rec["file"] = os.path.join(FORCES_DIR, sid, f"{day}.{'pdf' if kind == 'pdf' else 'html'}")
            with open(rec["file"], "wb") as fh:
                fh.write(raw)
            rec["bytes"] = len(raw)
        except (PullStopped, DataCapReached):
            raise
        except Exception as e:
            rec["error"] = str(e)[:200]
        st[sid] = rec
        kv_set("forces_fetch", st)
    return st


def forces_pages(path):
    """A saved file's text, page by page: a PDF through pdftotext (poppler), a page as its text."""
    if path.endswith(".pdf"):
        import shutil as _sh, subprocess as _sp
        if not _sh.which("pdftotext"):
            raise RuntimeError("Reading PDFs needs pdftotext (sudo apt install poppler-utils)")
        txt = _sp.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=300).stdout.decode("utf-8", "replace")
        return txt.split("\f")
    with open(path, encoding="utf-8", errors="replace") as fh:
        return [html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", fh.read()))))]


def forces_num(s_, unit=1):
    try:
        return round(float(str(s_).replace(",", "")) * unit)
    except ValueError:
        return None


def forces_read():
    """Read fetched files: for every figure whose row names a "find" pattern, its number in the newest saved file of
    its source, with the sentence around it and the page. Kept for the user to confirm (forces_found)."""
    st = kv_get("forces_fetch") or {}
    found = []
    for c, rows in (forces_file().get("countries") or {}).items():
        for r in rows:
            fd = r.get("find")
            rec = st.get(r.get("source")) or {}
            if not fd or not rec.get("file") or not os.path.exists(rec["file"]):
                continue
            text = "\f".join(forces_pages(rec["file"]))                # one text, so a sentence over a page break is found
            pat, grp, unit = (fd + [1, 1])[:3] if isinstance(fd, list) else (fd, 1, 1)
            m = re.search(pat, text)
            if m:
                v = forces_num(m.group(int(grp)), float(unit))
                old = hold_val(r.get("value"))[0]
                found.append({"country": c, "key": r["key"], "label": r.get("label", ""), "source": r["source"], "old": old, "new": v,
                              "same": v == old, "page": text[:m.start(int(grp))].count("\f") + 1,
                              "says": re.sub(r"\s+", " ", text[max(0, m.start() - 120):m.end() + 120]).strip(),
                              "file": rec["file"], "route": rec.get("route", ""), "url": rec.get("url", ""), "archived": rec.get("archived", "")})
            else:
                found.append({"country": c, "key": r["key"], "label": r.get("label", ""), "source": r["source"], "old": hold_val(r.get("value"))[0], "new": None,
                              "same": False, "page": None, "says": "", "file": rec["file"], "route": rec.get("route", ""), "url": rec.get("url", ""), "missing": True})
    kv_set("forces_found", {"at": time.time(), "rows": found})
    return found


def forces_link(d, files):
    """Where each forces layer came from: the source its row or entry names, that source's kept file (hashed into the
    evidence store), and the row's page and words."""
    snaps = {}
    for sid, (file, url, via) in files.items():
        snaps[sid] = ev_keep_file(file, url=url, via=via, source_id=sid)
        s_ = (d.get("sources") or {}).get(sid) or {}
        ev_add_source(sid, s_.get("publisher", ""), s_.get("title", ""), s_.get("url", url), s_.get("tier", ""), recipe="forces", refresh_days=30)

    def link(path):
        sid, row = "", None
        if len(path) >= 2 and path[0] == "sources":
            sid = path[1]
        elif len(path) >= 3 and path[0] == "countries" and isinstance(path[2], dict):
            sid = path[2].get("source", "")
            row = next((r for r in (d.get("countries") or {}).get(path[1]) or [] if r.get("key") == path[2].get("key") and r.get("source") == sid), None)
        out = {"source_id": sid, "snapshot_id": snaps.get(sid, "")}
        if row:
            out["locator"] = f"page {row.get('pdf_page') or row.get('page')}" if row.get("pdf_page") or row.get("page") else ""
            out["quote"] = row.get("says", "")
        return out
    return link


def forces_keep(d, path, own_path, method, reason, files=None):
    """Keep the forces figures the user confirmed: as layers in the evidence store over the shipped forces.json (a
    tracked file is never written, so updates keep coming and never overwrite them); a test's own file is written."""
    if own_path:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
        return
    ev_save_doc("forces.json", d, by="you", method=method, reason=reason, link=forces_link(d, files or {}))
    ev_register_forces()                                                # each figure recorded again with its check


def forces_confirm(picks, path=None):
    """Write the figures the user confirmed into forces.json: each its new value, as of date, page and words; the
    source marked copied today with the saved file kept beside it."""
    own_path, path = path, path or fact_path("forces.json")
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    found = {(x["country"], x["key"], x["source"]): x for x in (kv_get("forces_found") or {}).get("rows") or []}
    day, n, files = datetime.now(TZ).strftime("%Y-%m-%d"), 0, {}
    for p_ in picks:
        x = found.get((p_.get("country"), p_.get("key"), p_.get("source")))
        if not x or x.get("new") is None:
            continue
        for r in (d.get("countries") or {}).get(x["country"]) or []:
            if r["key"] == x["key"] and r["source"] == x["source"]:
                q = r["value"][1] if isinstance(r.get("value"), list) and len(r["value"]) > 1 else ""
                r["value"] = [x["new"], q] if q else x["new"]
                r["as_of"] = str(p_.get("as_of") or r.get("as_of") or day)[:10]
                r["says"] = x["says"][:400]
                if x.get("page") and str(x["file"]).endswith(".pdf"):
                    r["pdf_page"] = x["page"]
                n += 1
        s_ = (d.get("sources") or {}).get(x["source"])
        if s_ is not None:
            s_["copied"] = day
            s_["kept"] = os.path.relpath(x["file"], DATA)
            if x.get("route") == "chrome":
                s_["url"] = x["url"]
        files[x["source"]] = (x["file"], x.get("url", ""), {"chrome": "chrome", "archive": "wayback"}.get(x.get("route"), "direct"))
    forces_keep(d, path, own_path, "confirm", "forces sources fetched and confirmed", files)
    return {"n": n}


# Import a saved file: for a site Chrome can't get (scripts only, refuses reads, no route to the document), the user
# saves the page or PDF in their own browser and hands it to Piquet. Nothing is downloaded. Piquet lists each number
# that sits near words for armed forces strength, with its page and sentence; the user says which measure each one is,
# its as-of date and the source, and only the figures they tick go into forces.json.
FORCES_IMPORT_MAX = 60_000_000
FORCES_MEASURES = {"personnel:active": "Active", "personnel:reserve": "Reserve", "personnel:paramilitary": "Paramilitary",
                   "personnel:authorized": "Authorized strength"}
FORCES_WORDS = {                                                       # words near a strength figure, by the measure they point to
    "personnel:authorized": r"authori[sz]ed|sanctioned|ceiling|establishment|staffing level|plantilla|autorizad|штатн|численност[ьи] [\w ]{0,20}установ|定員|정원",
    "personnel:reserve": r"reserv|резерв|запас|予備|예비",
    "personnel:paramilitary": r"paramilitar|gendarmer|national guard|guardia nacional|carabiner|росгвард|нацгвард|national police|policía nacional|armed police|准軍|준군사",
    "personnel:active": r"active|on duty|servicemen|service members|troops|soldiers|military personnel|armed forces|strength|manpower|efectivos|pie de fuerza|"
                        r"militares|uniformados|военнослужащ|военнослужбовц|військовослужбовц|особов|現員|自衛官|兵力|현역|병력|सैनिक|कर्मि",
}
FORCES_NUM = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?\s*(?:million|millones|millón|millions|млн|мільйон)|\d{1,3}(?:[ ,.  ]\d{3})+|\d{4,7})(?![\d])", re.I)
FORCES_MONEY = re.compile(r"(?i)^\s*(?:de\s+)?(pesos|dollars|usd|us\$|euros?|eur|rubles?|roubles?|рубл|гривен|грн|yen|円|won|원|rupees|crore|lakh|yuan|元|dinars?|riyals?|soles|bolívares|reais|tons?|toneladas|km|hectares)")


def forces_import_text(raw, name):
    """(kind, pages) of a saved file: a PDF, a page (HTML, or Chrome's single-file .mhtml), or plain text."""
    if raw[:5] == b"%PDF-":
        return "pdf", None
    low = name.lower()
    if low.endswith((".mhtml", ".mht")) or raw[:200].lstrip().lower().startswith(b"from:") or b"multipart/related" in raw[:2000].lower():
        import email
        msg = email.message_from_bytes(raw)
        parts = [p for p in msg.walk() if p.get_content_type() in ("text/html", "text/plain")]
        if parts:
            body = parts[0].get_payload(decode=True) or b""
            raw = body
    t = raw.decode("utf-8", "replace")
    if "<" in t[:5000] and re.search(r"(?i)<(html|body|div|p|table)\b", t[:20000]):
        t = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", t)
        t = re.sub(r"(?i)<(br|/p|/div|/tr|/li|/h\d)\b[^>]*>", ". ", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        return "html", [re.sub(r"\s+", " ", t)]
    return "text", [re.sub(r"[ \t]+", " ", t)]


def forces_import_num(s_):
    """A strength figure as a whole number: 230,000 / 230 000 / 230.000 / 1.5 million / 1,5 millones."""
    m = re.match(r"(\d+(?:[.,]\d+)?)\s*(million|millones|millón|millions|млн|мільйон)", s_, re.I)
    if m:
        return round(float(m.group(1).replace(",", ".")) * 1_000_000)
    return int(re.sub(r"\D", "", s_))


def forces_candidates(pages, limit=80):
    """Each number on the pages that sits near strength words: its value, page, the measure the nearest words point
    to, and the sentence around it, the nearest first. Years, money, figures under 1,000 or over 5 million are left out, and only words in the figure's own sentence count."""
    out, seen = [], set()
    for pi, text in enumerate(pages):
        for m in FORCES_NUM.finditer(text):
            s_ = m.group(1)
            v = forces_import_num(s_)
            if not 1000 <= v <= 5_000_000 or (re.fullmatch(r"\d{4}", s_) and v <= 2100):
                continue
            if FORCES_MONEY.match(text[m.end():m.end() + 20]) or re.search(r"[$€£¥₽₴₩]\s*$", text[max(0, m.start() - 3):m.start()]):
                continue                                               # money, weight or area, not people
            lo = max(0, m.start() - 120)
            brk = [b.end() for b in re.finditer(r"[.!?;。]\s|\.\.", text[lo:m.start()])]
            lo += brk[-1] if brk else 0                                # the figure's own sentence only
            hi = re.search(r"[.!?;。](\s|$)", text[m.end():m.end() + 80])
            near, at, end = text[lo:m.end() + (hi.start() if hi else 80)], m.start() - lo, m.end() - lo
            dist = {}                                                  # words before the figure count; words after it, less
            for key, pat in FORCES_WORDS.items():
                ds = [at - w.end() if w.end() <= at else (w.start() - end) * 2 + 20 for w in re.finditer(pat, near, re.I) if w.end() <= at or w.start() >= end]
                if ds:
                    dist[key] = min(ds)
            best = min(dist.items(), key=lambda kv: kv[1]) if dist else None
            if best and best[0] == "personnel:active":                # a nearby specific word (reserve, authorized) names the measure
                spec = [kv for kv in dist.items() if kv[0] != "personnel:active" and kv[1] <= best[1] + 30]
                best = min(spec, key=lambda kv: kv[1]) if spec else best
            if not best or (pi, v) in seen:
                continue
            seen.add((pi, v))
            says = re.sub(r"\s+", " ", text[max(0, m.start() - 160):m.end() + 120]).strip()
            out.append({"value": v, "text": s_, "page": pi + 1, "key": best[0], "dist": best[1], "says": says[:400]})
    out.sort(key=lambda c: (c["dist"], c["page"]))
    return out[:limit]


def forces_import(raw, name):
    """Keep a saved file under data/forces/import/ and list its candidate figures for the user to sort (forces_imported)."""
    if not raw:
        raise ValueError("That file is empty")
    if len(raw) > FORCES_IMPORT_MAX:
        raise ValueError(f"That file is over {FORCES_IMPORT_MAX // 1_000_000} MB")
    base = re.sub(r"[^\w.-]+", "-", os.path.basename(name or "saved"))[-80:].strip("-.") or "saved"
    kind, pages = forces_import_text(raw, base)
    d = os.path.join(FORCES_DIR, "import")
    os.makedirs(d, exist_ok=True)
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    ext = ".pdf" if kind == "pdf" else os.path.splitext(base)[1] or (".html" if kind == "html" else ".txt")
    path = os.path.join(d, f"{day}-{os.path.splitext(base)[0]}{ext}")
    with open(path, "wb") as fh:
        fh.write(raw)
    if kind == "pdf":
        pages = forces_pages(path)
    cands = forces_candidates(pages)
    rec = {"at": time.time(), "name": name, "file": path, "kind": kind, "pages": len(pages), "candidates": cands}
    kv_set("forces_import", rec)
    return rec


def forces_source_id(country, publisher, published):
    slug = lambda s_: re.sub(r"[^a-z0-9]+", "-", s_.lower()).strip("-")
    initials = "".join(w[0] for w in re.findall(r"[A-Za-z]+", publisher) if w[0].isupper())[:6].lower() or slug(publisher)[:12]
    return "-".join(x for x in (slug(country)[:12], initials, str(published or "")[:7]) if x)


def forces_import_confirm(meta, picks, path=None):
    """Write the figures the user sorted from an imported file into forces.json, under an existing source or a new one
    described in meta (publisher, title, url, tier, published, via). A figure for the same measure and source is
    replaced; otherwise added. The saved file is named on the source as kept."""
    rec = kv_get("forces_import") or {}
    if not rec.get("file"):
        raise ValueError("Import a saved file first")
    country = str(meta.get("country") or "").strip()[:80]
    if not country:
        raise ValueError("Name the country these figures are for")
    own_path, path = path, path or fact_path("forces.json")
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    srcs = d.setdefault("sources", {})
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    sid = str(meta.get("source") or "").strip()
    if sid and sid not in srcs:
        raise ValueError("That source is not in forces.json")
    if not sid:
        pub, title, url = (str(meta.get(k) or "").strip() for k in ("publisher", "title", "url"))
        tier = str(meta.get("tier") or "")
        if not pub or not title:
            raise ValueError("A new source needs its publisher and title")
        if tier not in FORCES_TIERS:
            raise ValueError("Pick the source's tier")
        if url and not re.match(r"https?://", url):
            raise ValueError("The source's address should start with http:// or https://")
        sid = forces_source_id(country, pub, meta.get("published") or day)
        while sid in srcs:
            sid += "-b"
        srcs[sid] = {k: v for k, v in {"publisher": pub[:200], "title": title[:300], "tier": tier, "via": str(meta.get("via") or "").strip()[:200],
                                       "url": url[:500], "published": str(meta.get("published") or "")[:10], "copied": day,
                                       "note": "Copied from a file saved by hand and imported."}.items() if v}
    s_ = srcs[sid]
    s_["copied"] = day
    s_["kept"] = os.path.relpath(rec["file"], DATA)
    cands = rec.get("candidates") or []
    rows = d.setdefault("countries", {}).setdefault(country, [])
    n = 0
    for p_ in picks:
        try:
            c = cands[int(p_.get("i"))]
        except (TypeError, ValueError, IndexError):
            continue
        key = str(p_.get("key") or c["key"])
        if key not in FORCES_MEASURES:
            continue
        as_of = str(p_.get("as_of") or "")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
            raise ValueError(f"Give the as-of date for {c['text']}")
        row = {"key": key, "label": FORCES_MEASURES[key], "value": c["value"], "as_of": as_of, "source": sid, "says": c["says"]}
        if rec.get("kind") == "pdf":
            row["pdf_page"] = c["page"]
        if str(p_.get("page") or "").strip():
            row["page"] = int(p_["page"]) if str(p_["page"]).isdigit() else str(p_["page"])[:20]
        rows[:] = [r for r in rows if not (r["key"] == key and r["source"] == sid)]
        rows.append(row)
        n += 1
    if not n:
        raise ValueError("Tick at least one figure to copy in")
    forces_keep(d, path, own_path, "import", f"imported from a saved file ({os.path.basename(str(rec.get('file') or ''))})",
                {sid: (rec["file"], s_.get("url", ""), "user_file")})
    return {"n": n, "source": sid}


_FORCES_RUN = {"thread": None}


def forces_fetch_start():
    """Fetch sources in the background (pressed by the user, after its estimate)."""
    t = _FORCES_RUN.get("thread")
    if t and t.is_alive():
        raise RuntimeError("Already fetching the sources")

    def job():
        try:
            forces_fetch()
            record("pull", "forces", "ok", "Fetched the forces sources")
        except Exception as e:
            record("pull", "forces", "fail", f"Fetching the forces sources failed: {str(e)[:200]}")
    _FORCES_RUN["thread"] = threading.Thread(target=job, name="forces-fetch", daemon=True)
    _FORCES_RUN["thread"].start()
    return forces_state()


def forces_state():
    """The Tests page's Forces sources: each fetchable source with its last fetch, and the figures read from them."""
    st = kv_get("forces_fetch") or {}
    t = _FORCES_RUN.get("thread")
    return {"running": bool(t and t.is_alive()), "sources": [{"id": sid, "publisher": s_.get("publisher", ""), "title": s_.get("title", ""), "mb": (s_.get("fetch") or {}).get("mb"),
                                                              **{k: (st.get(sid) or {}).get(k) for k in ("at", "route", "error", "archived", "url", "bytes")}} for sid, s_ in forces_fetch_list()],
            "found": (kv_get("forces_found") or {}).get("rows") or [], "found_at": (kv_get("forces_found") or {}).get("at"), "guard": ip_guard_view(),
            "imported": kv_get("forces_import") or None, "measures": FORCES_MEASURES, "tiers": FORCES_TIER_WORDS,
            "all_sources": [{"id": sid, "publisher": s_.get("publisher", ""), "title": s_.get("title", "")} for sid, s_ in (forces_file().get("sources") or {}).items()],
            "countries": sorted(forces_file().get("countries") or {})}


def hold_rows(country, upto=None):
    """A country's holdings for its Balance tab: each total with its types folded under it, each value linked to the
    row and column of its source; the newest year up to upto, the other years beneath."""
    out = []
    for t in hold_tables(country):
        src = (holdings_file().get("sources") or {}).get(t["source"]) or {}
        tag = ", ".join(x for x in (src.get('publisher', ''), src.get('title', '')) if x) + (f", via {src['via']}" if src.get("via") else "")
        for r in t["rows"]:
            if r.get("of"):
                continue
            f = hold_figure(country, r["key"], upto)
            if not f or f.get("forces"):
                continue                                               # personnel from forces.json shows under Forces
            kids = [k for k in t["rows"] if k.get("of") == r["key"]]
            more, nk = [], 0
            for k in kids:
                kf = hold_figure(country, k["key"], f["year"])
                if kf and kf["year"] == f["year"]:
                    g = given_match(country, k["given"]) if k.get("given") and country in ORYX_AID else []
                    more.append({"text": f"{k['label']}: {kf['text']}", "proof": kf["proof"],
                                 "detail": "; ".join(f"given to Ukraine: {x['count_text'] or 'some'} {x['type']} ({x['when']}, Oryx)" for x in g)})
                    nk += 1
            more += [{"text": f"{y}: {hold_text(v)}", "proof": hold_proof(hold_cite(t["source"], r["where"], y))}
                     for y, v in zip(t["years"], r["values"]) if hold_val(v)[0] is not None and y != f["year"]]
            out.append({"key": f"hold:{r['key']}", "group": f"Holdings: {r['group']} ({tag})", "label": r["label"], "text": f["text"], "num": f["value"],
                        "note": f"{f['year']} edition" + (f", {f['age']} years old" if f.get("old") else ""), "src": src.get("publisher", ""), "proof": f["proof"], "cites": f["cites"],
                        "deals": more, "n_deals": len(more),
                        "fold": ", ".join(x for x in (f"{nk} type{'' if nk == 1 else 's'}" if nk else "", f"{len(more) - nk} other year{'' if len(more) - nk == 1 else 's'}" if len(more) > nk else "") if x)})
    return out


# ================================================================ orders and deliveries, kept by hand
# deliveries.json: each programme's order, what its sources say was delivered and when, every figure in the source's
# own words with a link; official sources first. A shipment with no count stays uncounted ("at least").
_DLV = {"at": None, "data": {}}


def deliveries_file():
    """deliveries.json, read again whenever it changes on disk; {} if none."""
    path = fact_path("deliveries.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _DLV["at"]:
            with open(path, encoding="utf-8") as f:
                _DLV.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _DLV.update(at=None, data={})
    return _DLV["data"]


def dlv_programmes(country):
    return ((deliveries_file().get("countries") or {}).get(country) or {}).get("programmes") or []


def dlv_days(d):
    """Days from a YYYY-MM-DD date to today, or None."""
    try:
        return (datetime.now(TZ).date() - datetime.strptime(d, "%Y-%m-%d").date()).days
    except (TypeError, ValueError):
        return None


def dlv_cite(src_id, says="", en="", date="", role="count"):
    """One source of a programme's figure: who, its title and date, its address (and the archived copy read, with
    that copy's date and how many days before today), and what it says."""
    s_ = (deliveries_file().get("sources") or {}).get(src_id) or {}
    if not s_:
        t_ = (transfers_file().get("sources") or {}).get(src_id) or {}
        s_ = {"publisher": t_.get("publisher", ""), "title": f"{t_.get('doc', '')}, {t_.get('title', '')}".strip(", "), "url": t_.get("url", ""),
              "published": t_.get("date", ""), "kind": "official"} if t_ else {}
    return {"id": src_id, "publisher": s_.get("publisher", ""), "title": s_.get("title", ""), "url": s_.get("url", ""),
            "published": s_.get("published", ""), "archive": s_.get("archive", ""), "archived": s_.get("archived", ""),
            "archived_days": dlv_days(s_.get("archived")), "kind": s_.get("kind", ""), "paywall": bool(s_.get("paywall")),
            "says": says, "en": en, "date": date, "role": role}


def dlv_proof(c):
    how = f"{c['publisher']}, \u201c{c['title']}\u201d" + (f", {c['published']}" if c.get("published") else "") + (" (subscription)" if c.get("paywall") else "")
    if c.get("says"):
        how += f": \u201c{c['says']}\u201d" + (f" ({c['en']})" if c.get("en") else "")
    return {"url": c["url"], "how": how, "copy": "", "archive": c.get("archive", ""), "archived": c.get("archived", ""), "archived_days": c.get("archived_days")}


def _upto(d, upto):
    return not upto or not d or int(str(d)[:4]) <= int(upto)


def dlv_status(p, upto=None):
    """What a programme stands at: ordered, delivered to date (the newest delivered figure a source gives, plus any
    counted shipments after it; "at least" when a later shipment has no count), the date it stands at, its cites,
    and how it was worked out."""
    facts = [f for f in p.get("facts") or [] if _upto(f.get("date"), upto)]
    events = [e for e in p.get("events") or [] if _upto(e.get("date"), upto) and not e.get("same")]
    off = lambda f: ((deliveries_file().get("sources") or {}).get(f["src"]) or {}).get("kind") == "official"
    cites, how = [], []
    ordered = [f for f in facts if f["what"] == "ordered"]
    for f in sorted(ordered, key=lambda f: not off(f)):
        cites.append(dlv_cite(f["src"], f.get("says", ""), f.get("en", ""), f.get("date", ""), "ordered"))
    if p.get("framework") and not p.get("ordered"):
        fw = [f for f in facts if f["what"] == "framework"]
        return {"framework": p["framework"], "text": f"{p['framework']:,} in the framework", "date": p.get("signed", ""),
                "cites": [dlv_cite(f["src"], f.get("says", ""), f.get("en", ""), f.get("date", ""), "framework") for f in fw],
                "how": "A framework agreement: an upper limit for later executive contracts, not an order."}
    dl = sorted([f for f in facts if f["what"] == "delivered"], key=lambda f: (f.get("date", ""), off(f)))
    base, at, least = None, "", False
    if dl:
        top = dl[-1]["date"][:7]
        same = [f for f in dl if f["date"][:7] == top and f["n"] == dl[-1]["n"]]
        base, at = dl[-1]["n"], max(f["date"] for f in same)
        for f in sorted(same, key=lambda f: not off(f)):
            cites.append(dlv_cite(f["src"], f.get("says", ""), f.get("en", ""), f.get("date", ""), "delivered"))
        how.append(f"{base:,} delivered by {at}, as {' and '.join(dict.fromkeys(c['publisher'] for c in cites if c['role'] == 'delivered'))} said")
    later = [e for e in events if not dl or e["date"] > at and e["date"][:7] != at[:7]]
    add = sum(e["n"] for e in later if e.get("n"))
    for e in later:
        cites.append(dlv_cite(e["src"], e.get("says", ""), e.get("en", ""), e.get("date", ""), "adds" if e.get("n") else "uncounted"))
        if e.get("n"):
            how.append(f"+{e['n']:,} on {e['date']}")
        else:
            least = True
            how.append(f"a shipment on {e['date']} with no count given{' (' + e['note'] + ')' if e.get('note') else ''}")
        at = max(at, e["date"])
    got = (base or 0) + add
    if base is None and not add:
        got = None
    n_ord = p.get("ordered")
    if got is None:
        text = f"{n_ord:,} ordered, none reported delivered" if n_ord else "none reported delivered"
    else:
        text = ("at least " if least else "") + f"{got:,}" + (f" of {n_ord:,} delivered" if n_ord else " delivered")
    for f in facts:
        if f["what"] == "expected" and f.get("date", "") > (at or ""):
            how.append(f"{f['n']:,} more expected by {f['date']}")
            cites.append(dlv_cite(f["src"], f.get("says", ""), f.get("en", ""), f.get("date", ""), "expected"))
    return {"ordered": n_ord, "delivered": got, "least": least, "date": at, "text": text, "cites": cites,
            "how": "; ".join(how) if how else "No delivery reported yet."}


def dlv_rows(country, upto=None):
    """A country's programmes for its Balance tab: ordered against delivered, each opening to its shipments and what
    each source says, and SIPRI's deal for it."""
    out = []
    for p in dlv_programmes(country):
        st = dlv_status(p, upto)
        if not st["cites"] and not (p.get("events") or p.get("facts")):
            continue
        main = next((c for c in st["cites"] if c["kind"] == "official"), st["cites"][0] if st["cites"] else None)
        more = []
        for e in sorted(p.get("events") or [], key=lambda e: e.get("date", "")):
            if not _upto(e.get("date"), upto):
                continue
            c = dlv_cite(e["src"], e.get("says", ""), e.get("en", ""), e.get("date", ""))
            more.append({"text": f"{e['date']}: " + (f"{e['n']:,} delivered" if e.get("n") else "a shipment, no count given") + (" (the same shipment, another report)" if e.get("same") else ""),
                         "proof": dlv_proof(c), "detail": e.get("note", "")})
        for f in p.get("facts") or []:
            if not _upto(f.get("date"), upto):
                continue
            c = dlv_cite(f["src"], f.get("says", ""), f.get("en", ""), f.get("date", ""))
            more.append({"text": f"{f.get('date', '')}: {f['what']} {f['n']:,}", "proof": dlv_proof(c), "detail": ""})
        sp = p.get("sipri")
        if sp:
            deals, _ = bal_deals("d.recipient=? AND d.supplier=? AND d.weapon LIKE ? AND d.ordered=?", (country, sp["supplier"], f"%{sp['weapon']}%", sp["ordered"]), limit=3)
            more += [dict(d, text="SIPRI: " + d["text"]) for d in deals]
        bits = [x for x in (f"as of {st['date']}" if st.get("date") else "", f"due {p['due']}" if p.get("due") else "", p.get("value", ""),
                            ", ".join(f"{x['n']} {x['type']} {x['due']}" for x in p.get("split") or [])) if x]
        out.append({"key": f"dlv:{p['id']}", "group": "Orders and deliveries (kept by hand)", "label": f"{p['label']} ({p.get('signed', '')[:4]})",
                    "text": st["text"], "num": st.get("delivered"), "note": ", ".join(bits), "src": main["publisher"] if main else "",
                    "proof": dlv_proof(main) if main else None, "cites": st["cites"], "how": st["how"],
                    "deals": more, "n_deals": len(more), "fold": f"{len(more)} report{'' if len(more) == 1 else 's'} and shipments"})
    return out


# ================================================================ transfers states report through the OSCE, copied by hand
_TRF = {"at": None, "data": {}}


def transfers_file():
    """transfers.json, read again whenever it changes on disk; {} if none."""
    path = fact_path("transfers.json")
    try:
        mt = os.path.getmtime(path)
        if mt != _TRF["at"]:
            with open(path, encoding="utf-8") as f:
                _TRF.update(at=mt, data=json.load(f))
    except (OSError, ValueError):
        _TRF.update(at=None, data={})
    return _TRF["data"]


def tr_proof(src, row):
    """A filing's row as a link: the page of the PDF and what to look for on it."""
    return {"url": f"{src['url']}#page={row['page']}", "copy": "",
            "how": f"{src['publisher']}, {src['doc']} ({src['date']}), page {row['page']}: {row['category']}, {row['to'] if src.get('side') == 'exports' else row['from']}, "
                   f"{row['n']:,}" + (f", {row['what']}" if row.get("what") else "")}


def tr_rows(country, upto=None):
    """What states reported sending to or receiving from a country through the OSCE, each row linked to its page."""
    out, T = [], transfers_file()
    for f in T.get("filings") or []:
        src = (T.get("sources") or {}).get(f["source"]) or {}
        if upto and int(src.get("year") or 0) > int(upto):
            continue
        for r in f.get("rows") or []:
            if country not in (r["to"], r["from"]):
                continue
            into = r["to"] == country
            out.append({"key": f"osce:{f['source']}:{r['category']}:{r.get('what', '')}:{r['n']}", "group": "Arms transfers reported to the OSCE",
                        "label": f"{r['category']}" + (f": {r['what']}" if r.get("what") else ""), "text": f"{r['n']:,}", "num": r["n"],
                        "note": f"{src.get('year')}, {'from' if into else 'to'} {r['from'] if into else r['to']}, as {src.get('reporter')} reported ({src.get('doc')})",
                        "src": "OSCE", "proof": tr_proof(src, r)})
    return out


# ================================================================ arms a country gave Ukraine, as Oryx lists them

def given_rows(country):
    """A donor's arms given to Ukraine (Oryx's list, a lower bound), by category with its types folded under it; on
    Ukraine's tab, each donor's list. Each type links to Oryx's picture of it, the category to Oryx's page."""
    out = []
    donors = list(ORYX_AID) if country == "Ukraine" else [country] if country in ORYX_AID else []
    for donor in donors:
        rows = bal_given(donor)
        if not rows:
            continue
        url = ORYX_AID[donor]
        copy = ((bal_meta().get("oryx_aid") or {}).get(donor) or {}).get("copy", "")
        cats = list(dict.fromkeys(r["category"] for r in rows))
        group = (f"Arms from {donor} (Oryx, a lower bound)" if country == "Ukraine" else "Arms given to Ukraine (Oryx, a lower bound)")
        for cat in cats:
            rs = [r for r in rows if r["category"] == cat]
            head = rs[0]["cat_text"]
            more = [{"text": f"{r['count_text'] + ' ' if r['count_text'] else ''}{r['type']}" + (f" ({r['origin']}-made)" if r["origin"] and r["origin"] != donor else ""),
                     "proof": {"url": r["link"] or url, "how": f"Oryx: {r['when']}" + (f"; {r['note']}" if r["note"] else "") + ("" if r["how"] == "given" else f" ({r['how']})"), "copy": ""},
                     "detail": ""} for r in rs]
            out.append({"key": f"given:{donor}:{cat}", "group": group, "label": cat, "text": head or f"{len(rs)} type{'' if len(rs) == 1 else 's'}",
                        "num": sum(r["n"] or 0 for r in rs), "note": "as Oryx heads it" if head else "no count given", "src": "Oryx",
                        "proof": {"url": url, "how": f"Oryx, the list of {donor}'s arms delivered or pledged to Ukraine, \u201c{cat}\u201d", "copy": copy},
                        "deals": more, "n_deals": len(more), "fold": f"{len(more)} type{'' if len(more) == 1 else 's'}"})
    return out


def given_match(donor, name):
    """Oryx's entries for one type a holdings row names ("T-72"), for the context beside it."""
    return [r for r in bal_given(donor) if name.lower() in r["type"].lower() and r["category"] != "Ammunition"]


def bal_reg_copy():
    """The kept copy of the register that covers the most: the first read, back to 1990."""
    return "register-all.csv"


def bal_group_rows(countries, upto=None):
    """A theater's or command's countries, one row each: spending, its share of GDP and personnel, largest first,
    each figure with where to check it."""
    upto = upto or datetime.now(TZ).year
    rows = []
    for c in sorted(set(countries)):
        sp, g, pe = bal_latest(c, "usd_const", upto), bal_latest(c, "gdp_share", upto), bal_personnel(c, upto)
        if not (sp or pe):
            continue
        more = ([{"text": f"{g['value']:.1f}% of GDP ({g['year']})", "proof": g["proof"]}] if g else []) + \
               ([{"text": f"{pe['text']} {pe['label']} personnel ({pe['tier']}, as of {pe['year']})", "proof": pe["proof"]}] if pe else [])
        rows.append({"key": f"c:{c}", "group": "Countries", "label": c, "text": bal_money(sp["value"]) if sp else "", "num": sp["value"] if sp else None,
                     "note": f"{sp['year']}, constant US$" if sp else "", "src": "SIPRI" + (f", {pe['src']}" if pe else ""), "proof": sp["proof"] if sp else None, "more": more})
    rows.sort(key=lambda r: -(r["num"] or 0))
    return rows


def bal_pop(kind, names, title, hi=None):
    """The Balance tab of a pop-out: rows, whether the data is filled, and where it comes from. hi: a Compare column's
    end (seconds), for the figures as they stood that year."""
    on = bool(bal_meta().get("on"))
    upto = datetime.fromtimestamp(float(hi), TZ).year if hi else None
    if kind == "event":
        rows = []
    elif not on:
        # Holdings copied by hand need no fill: shown either way.
        rows = hold_rows(title, upto) + dlv_rows(title, upto) + tr_rows(title, upto) if kind == "country" else []
    elif kind == "country":
        rows = bal_rows(title, upto)
    else:
        rows = bal_group_rows(names, upto)
    un = None
    if on and kind == "country":
        u = (bal_meta().get("un") or {}).get(title)
        un = {"country": title, "read": u.get("read") if u else None, "n": u.get("n") if u else None, "mb": UNROCA_MB}
    src = bal_sources() if on else []
    if kind == "country":
        src = src + hold_sources(title)
    return {"balance": rows, "balance_on": on, "balance_src": src, "balance_un": un}


def hold_sources(country):
    """The holdings tables' sources for a country, for the Balance tab's foot."""
    out = []
    for t in hold_tables(country):
        s_ = (holdings_file().get("sources") or {}).get(t["source"]) or {}
        try:
            read = datetime.strptime(s_.get("copied", ""), "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
        except ValueError:
            read = None
        out.append({"name": ", ".join(x for x in (s_.get("publisher"), s_.get("title")) if x) + (f", via {s_['via']}" if s_.get("via") else ""),
                    "url": s_.get("url", ""), "note": "copied by hand", "read": read, "copies": []})
    return out


def bal_card(country):
    """The map's country card: a few figures, each with where to check it, or None before the first fill or when
    nothing is known of it."""
    if not bal_meta().get("on"):
        return None
    f = bal_country_figs(country)
    sp, pe, g = f["spend"]["latest"], f["personnel"], f["gdp_share"]
    if not (sp or pe or f["received"]):
        return None
    reg = {"url": AT_PAGE, "how": "the deals in its pop-out's Balance tab", "copy": bal_reg_copy()}
    return {"spend": bal_money(sp["value"]) if sp else "", "spend_year": sp["year"] if sp else None, "spend_proof": f["spend"]["proof"],
            "gdp": round(g["value"], 1) if g else None, "gdp_proof": g and g["proof"],
            "personnel": pe["value"] if pe else None, "personnel_year": pe["year"] if pe else None, "personnel_proof": pe and pe["proof"],
            "personnel_tier": pe["tier"] if pe else "", "personnel_label": pe["label"] if pe else "",
            "imports": f["imports"]["total"], "suppliers": [b["country"] for b in f["imports"]["by"][:3]], "years": [f["imports"]["from"], f["imports"]["to"]],
            "received": [{"kind": r["kind"], "n": r["n"]} for r in f["received"][:4]], "since": f["received_since"], "reg_proof": reg}


def bal_scope_countries(kind, key):
    """(name, countries) of a theater or an area command."""
    if kind == "theater":
        t = next((x for x in load_theaters() if x["id"] == key), None)
        if not t:
            raise LookupError("No such theater.")
        return t["name"], list(dict.fromkeys(t.get("countries") or []))
    if kind == "command":
        c = next((x for x in commands_all() if x["id"] == key), None)
        if not c:
            raise LookupError("No such command.")
        return c.get("short") or c["name"], list(dict.fromkeys(c.get("countries") or []))
    raise LookupError("A theater or a command.")


def bal_window():
    """The five years arms flows are counted over: ending at the last year SIPRI has deliveries for."""
    last = bal_db().execute("SELECT MAX(year) FROM bal_deliv").fetchone()[0] or datetime.now(TZ).year
    return last - 4, last


def bal_off():
    """The theaters whose Balance section the reader turned off (in the tour or on the theater's page)."""
    return set(kv_get("bal_off") or [])


def bal_set_off(b):
    """Turn a theater's Balance section on or off ({id, on}), or set every theater's at once ({off: [ids]}, from the
    tour). Only what the section shows changes: the data is the same for every page, read once."""
    have = {t["id"] for t in theaters_all()}
    if "off" in b:
        off = {str(x) for x in b.get("off") or [] if str(x) in have}
    else:
        tid = str(b.get("id") or "")
        if tid not in have:
            raise LookupError("No such theater")
        off = bal_off()
        (off.discard if b.get("on") else off.add)(tid)
    kv_set("bal_off", sorted(off))
    return {"off": sorted(off)}


def bal_scope(kind, key, span=10):
    """A theater's or command's Balance section: its countries side by side (spending, share of GDP, change over span
    years, personnel, arms imports over five years and from whom), their spending lines (constant dollars and share of
    GDP), the arms delivered into them, and the totals, every figure with where to check it."""
    name, countries = bal_scope_countries(kind, key)
    if kind == "theater" and key in bal_off():
        return {"off": True, "on": bool(bal_meta().get("on")), "name": name, "kind": kind, "key": key}
    m = bal_meta()
    if not m.get("on"):
        return {"on": False, "name": name, "kind": kind, "key": key, "run": bal_state()}
    year = datetime.now(TZ).year
    lo5, hi5 = bal_window()
    rows, lines = [], []
    for c in countries:
        sr = bal_series(c, "usd_const", year - span, year, refs=True)
        gr = bal_series(c, "gdp_share", year - span, year, refs=True)
        pe = bal_personnel(c)
        imp = [(k or n_, t) for k, n_, t in bal_db().execute(
            "SELECT d.supplier, d.supplier_name, SUM(v.tiv) t FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.recipient=? AND v.year BETWEEN ? AND ? "
            "GROUP BY d.supplier, d.supplier_name HAVING t>0 ORDER BY t DESC", (c, lo5, hi5))]
        if not (sr or pe or imp):
            continue
        last, first = (sr[-1] if sr else None), (sr[0] if sr else None)
        rows.append({"country": c,
                     "spend": last and {"value": last[1], "text": bal_money(last[1]), "year": last[0], "proof": bal_proof("usd_const", last[2], last[0])},
                     "gdp": gr and {"value": gr[-1][1], "text": f"{gr[-1][1]:.1f}%", "year": gr[-1][0], "proof": bal_proof("gdp_share", gr[-1][2], gr[-1][0])},
                     "change": (round((last[1] / first[1] - 1) * 100, 1) if last and first and first[1] and first[0] != last[0] else None),
                     "change_from": first and {"year": first[0], "text": bal_money(first[1]), "proof": bal_proof("usd_const", first[2], first[0])},
                     "personnel": pe and {"value": pe["value"], "text": pe["text"], "year": pe["year"], "proof": pe["proof"], "tier": pe["tier"]},
                     "imports": {"tiv": round(sum(t for _, t in imp), 3), "from": [{"country": a, "tiv": round(t, 3)} for a, t in imp[:3]],
                                 "proof": {"url": AT_PAGE, "how": f"deliveries to {c}, {lo5} to {hi5}", "copy": bal_reg_copy()}}})
        lines.append({"country": c, "usd": [{"year": y, "value": v, "proof": bal_proof("usd_const", r, y)} for y, v, r in sr],
                      "gdp": [{"year": y, "value": v, "proof": bal_proof("gdp_share", r, y)} for y, v, r in gr]})
    rows.sort(key=lambda r: -((r["spend"] or {}).get("value") or 0))
    order = [r["country"] for r in rows]
    lines.sort(key=lambda x: order.index(x["country"]))
    tot = lambda k: sum((r[k] or {}).get("value") or 0 for r in rows)
    base = (m.get("milex") or {}).get("base")
    # Who supplies its countries, each as a share of everything delivered into them over the five years.
    q = ",".join("?" * len(countries)) or "''"
    sup = [(k or n_, t) for k, n_, t in bal_db().execute(
        f"SELECT d.supplier, d.supplier_name, SUM(v.tiv) t FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.recipient IN ({q}) AND v.year BETWEEN ? AND ? "
        f"GROUP BY d.supplier, d.supplier_name HAVING t>0 ORDER BY t DESC", list(countries) + [lo5, hi5])]
    all_t = sum(t for _, t in sup) or 1
    suppliers = [{"country": a, "tiv": round(t, 3), "share": round(t / all_t * 100, 1),
                  "proof": {"url": AT_PAGE, "how": f"deliveries from {a} to {name}'s countries, {lo5} to {hi5}", "copy": bal_reg_copy()}} for a, t in sup[:6]]
    us = next((t for a, t in sup if a == "United States"), 0)
    losses = {side: bal_losses(side, 12) for side in ORYX if side in countries}
    aid = []
    for c in countries:
        A = aid_us(c)
        if A and any(A["totals"].values()):
            aid.append({"country": c, "totals": A["totals"], "undisbursed": A["undisbursed"], "from": A["from"], "to": A["to"],
                        "proof": next((y[st]["proof"] for y in A["years"] for st in ("obligated", "disbursed") if y.get(st)), None)})
    aid.sort(key=lambda r: -r["totals"]["obligated"])
    tids = [key] if kind == "theater" else [t["id"] for t in com_theaters(key)]
    return {"on": True, "name": name, "kind": kind, "key": key, "rows": rows, "lines": lines[:8], "years": [lo5, hi5], "base": base,
            "losses": {k: v for k, v in losses.items() if v}, "costs": cost_totals(tids, key if kind == "command" else None),
            "aid": aid[:30], "kiel": aid_kiel_view() if "Ukraine" in countries else None,
            "suppliers": suppliers, "us_share": round(us / all_t * 100, 1) if sup else None,
            "totals": {"spend": bal_money(tot("spend")), "personnel": f"{tot('personnel'):,.0f}", "imports": f"{sum(r['imports']['tiv'] for r in rows):,.0f} TIV m",
                       "n": len(rows), "of": len(countries)},
            "flows": bal_flows(countries, lo5, hi5, 40), "sources": bal_sources()}


def bal_pairs(recipients, lo, hi, limit=25):
    """Supplier and recipient pairs into these countries from lo to hi, largest first, with the kinds delivered."""
    if not recipients:
        return []
    q = ",".join("?" * len(recipients))
    c = bal_db()
    out = []
    for s_, sn, r, n_, t in c.execute(f"SELECT d.supplier, d.supplier_name, d.recipient, SUM(v.n), SUM(v.tiv) t FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal "
                                      f"WHERE d.recipient IN ({q}) AND v.year BETWEEN ? AND ? GROUP BY d.supplier, d.supplier_name, d.recipient "
                                      f"HAVING t>0 ORDER BY t DESC LIMIT ?", list(recipients) + [lo, hi, limit]):
        kinds = [(k, kn) for k, kn in c.execute("SELECT d.kind, SUM(v.n) FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.supplier=? AND d.supplier_name=? "
                                               "AND d.recipient=? AND v.year BETWEEN ? AND ? GROUP BY d.kind ORDER BY SUM(v.tiv) DESC", (s_, sn, r, lo, hi)) if kn]
        out.append({"supplier": s_, "supplier_name": sn, "recipient": r, "n": n_, "tiv": round(t, 3), "kinds": kinds})
    return out


def bal_map_layer(recipients, proj, colour="#D7263D", size=None):
    """The Arms flows layer of a theater's or command's map: a curved line from each supplier to each recipient,
    thicker for more (TIV over the last five years SIPRI covers), each opening a card with its source. ("", []) when
    there is nothing to draw. Red, dotted and faint (visible, not distracting). size: the map's (width, height); a line
    from a supplier off the map is labelled with the supplier's name where it comes onto the map."""
    from piquet.warroom import map_layer, map_swatch  # imported when called: defined later
    if not bal_meta().get("on"):
        return "", []
    lo, hi = bal_window()
    pairs = [p for p in bal_pairs(recipients, lo, hi) if p["supplier"] and p["supplier"] != p["recipient"] and dep_point(p["supplier"]) and dep_point(p["recipient"])]
    if not pairs:
        return "", []
    top = max(p["tiv"] for p in pairs) or 1
    marks, placed = [], []
    for p in pairs:
        (x0, y0), (x1, y1) = proj(*dep_point(p["supplier"])), proj(*dep_point(p["recipient"]))
        dx, dy = x1 - x0, y1 - y0
        cx, cy = (x0 + x1) / 2 - dy * .18, (y0 + y1) / 2 + dx * .18
        wd = 1 + 3 * (p["tiv"] / top) ** .5
        what = ", ".join(f"{kn:,} {k}" for k, kn in p["kinds"][:5])
        j = mark_data(k="Arms delivered", h=f"{p['supplier']} to {p['recipient']}", n=f"{p['tiv']:,.0f} TIV m, {lo} to {hi}", x=what,
                      s="SIPRI Arms Transfers Database (trend-indicator values, not prices)", u=AT_PAGE)
        edge = ""
        if size:
            W_, H_ = size
            inside = lambda x_, y_: 6 <= x_ <= W_ - 6 and 6 <= y_ <= H_ - 6
            if not inside(x0, y0):
                for i in range(1, 101):
                    t = i / 100
                    bx, by = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1, (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
                    if inside(bx, by):
                        # Names entering at the same spot step down one under the other, never on top of each other.
                        while any(abs(bx - px_) < 60 and abs(by - py_) < 10 for px_, py_ in placed):
                            by += 10
                        placed.append((bx, by))
                        anchor = "start" if bx < W_ * .33 else "end" if bx > W_ * .67 else "middle"
                        edge = (f'<text x="{bx:.1f}" y="{by - 3:.1f}" class="armsoff" text-anchor="{anchor}" data-mk="arms" data-armsoff="{html.escape(p["supplier"], quote=True)}">'
                                f'{html.escape(p["supplier"])}</text>')
                        break
        marks.append(f'<path d="M{x0:.1f},{y0:.1f} Q{cx:.1f},{cy:.1f} {x1:.1f},{y1:.1f}" fill="none" stroke="{colour}" stroke-opacity=".42" '
                     f'stroke-width="{wd:.1f}" stroke-dasharray="1.5 3.5" stroke-linecap="round" class="armsl" data-mk="arms"{j}><title>{html.escape(p["supplier"])} to {html.escape(p["recipient"])}: '
                     f'{p["tiv"]:,.0f} TIV m, {lo} to {hi}</title></path>' + edge)
    style = ('<style>.armsoff{font:600 9px sans-serif;fill:#B3132B;fill-opacity:.85;paint-order:stroke;stroke:#fff;stroke-width:2.4px;stroke-opacity:.8;'
             'pointer-events:none}</style>')
    return map_layer("arms", [style] + marks), [map_swatch(colour, f"Arms delivered, {lo} to {hi} (SIPRI)", shape="line", key="arms")]


# ================================================================ military balance: on a printed page
# An editorial's Military balance element: a theater's, command's or country's table, spending chart, arms flows map or
# Oryx losses. Every figure links to its official source (Piquet's kept copies are not on a published page).
BAL_SHOWS = {"all": "Table, chart and flows", "table": "Table", "chart": "Spending chart", "flows": "Arms delivered", "map": "Arms flows map", "losses": "Equipment lost (Oryx)"}
BAL_PRINT_COL = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]


def bal_menu():
    """What an editorial's Military balance element can show: theaters, area commands and their countries."""
    th = [t for t in load_theaters()]
    coms = [c for c in commands_all() if c.get("kind") == "area"]
    ctys = sorted({c for t in th for c in t.get("countries") or []} | {c for x in coms for c in x.get("countries") or []})
    return {"on": bool(bal_meta().get("on")), "shows": BAL_SHOWS,
            "scopes": {**{"w:" + t["id"]: t["name"] for t in th}, **{"c:" + c["id"]: c.get("short") or c["name"] for c in coms}, **{"k:" + c: c for c in ctys}}}


def bal_a(text, proof):
    e_ = html.escape
    return f"<a href='{e_(proof['url'])}' title='{e_(proof.get('how') or '')}'>{e_(text)}</a>" if proof and proof.get("url") else e_(text)


def bal_chart_svg(lines, mode="usd", w=600, h=200):
    """The spending chart for print: one line a country on one axis, a legend, names at the line ends for four or fewer,
    each point a link to its figure's source."""
    e_ = html.escape
    L = [(l["country"], BAL_PRINT_COL[i % 8], l.get(mode) or []) for i, l in enumerate(lines)]
    L = [x for x in L if x[2]]
    if not L:
        return ""
    years = sorted({p["year"] for _, _, pts in L for p in pts})
    top = max(p["value"] for _, _, pts in L for p in pts) * 1.08 or 1
    pl, pr, pt, pb = 46, (84 if len(L) <= 4 else 10), 8, 20
    X = lambda y: pl + (years.index(y) / (len(years) - 1) if len(years) > 1 else .5) * (w - pl - pr)
    Y = lambda v: pt + (1 - v / top) * (h - pt - pb)
    fmt = lambda v: f"{v:.1f}%" if mode == "gdp" else (f"${v / 1000:,.0f} bn" if v >= 10000 else f"${v / 1000:,.1f} bn" if v >= 1000 else f"${v:,.0f} m")
    out = [f"<svg class=bch viewBox='0 0 {w} {h}' role='img' aria-label='{'Military spending as a share of GDP' if mode == 'gdp' else 'Military spending, constant US$'}'>"]
    for k in range(5):
        v = top / 1.08 * k / 4
        out.append(f"<line x1='{pl}' x2='{w - pr}' y1='{Y(v):.1f}' y2='{Y(v):.1f}' stroke='#D5DAE1' stroke-width='.6'/><text x='{pl - 4}' y='{Y(v) + 3:.1f}' text-anchor='end' class=bax>{fmt(v)}</text>")
    for i, y in enumerate(years):
        if len(years) <= 6 or i % 2 == (len(years) - 1) % 2:
            out.append(f"<text x='{X(y):.1f}' y='{h - 5}' text-anchor='middle' class=bax>{y}</text>")
    for name, col, pts in L:
        pts_s = " ".join(f"{X(p['year']):.1f},{Y(p['value']):.1f}" for p in pts)
        out.append(f"<polyline fill='none' stroke='{col}' stroke-width='1.6' points='{pts_s}'/>")
        out += [f"<a href='{e_(p['proof']['url'])}'><circle cx='{X(p['year']):.1f}' cy='{Y(p['value']):.1f}' r='2.4' fill='{col}'><title>{e_(name)}, {p['year']}: {fmt(p['value'])}</title></circle></a>" for p in pts]
        if len(L) <= 4:
            out.append(f"<text x='{X(pts[-1]['year']) + 6:.1f}' y='{Y(pts[-1]['value']) + 3:.1f}' class=blb>{e_(name)}</text>")
    out.append("</svg><p class=dpg>" + " ".join(f"<span class=tmk><i class=dpk style='background:{c}'></i>{e_(n_)}</span>" for n_, c, _ in L) + "</p>")
    return "".join(out)


def bal_block(v, title=""):
    """An editorial's Military balance element for a printed page."""
    from piquet.warroom import map_figure, map_proj  # imported when called: defined later
    e_ = html.escape
    if not bal_meta().get("on"):
        return ""
    src, show, mode = str(v.get("src") or ""), v.get("show") or "all", v.get("mode") or "usd"
    k, _, key = src.partition(":")
    parts = []
    if k == "k":
        name = key
        rows = bal_rows(key)
        if not rows:
            return ""
        if show in ("all", "table"):
            body, grp = [], None
            for r in rows:
                if r["key"].startswith(("imports:", "exports:", "natolink:")):
                    continue
                if r["group"] != grp:
                    grp = r["group"]
                    body.append(f"<tr><th colspan=3>{e_(grp)}</th></tr>")
                body.append(f"<tr><td>{e_(r['label'])}</td><td class=dn><b>{bal_a(r['text'], r.get('proof'))}</b></td><td class=ds>{e_(r['note'])}</td></tr>")
            parts.append("<table class=dpt>" + "".join(body) + "</table>")
        if show in ("all", "chart"):
            sp = next((r for r in rows if r["key"] == "spend"), None)
            if sp and len(sp.get("spark") or []) > 1:
                f = bal_series(key, "usd_const", sp["spark"][0][0], sp["spark"][-1][0], refs=True)
                parts.append(bal_chart_svg([{"country": key, "usd": [{"year": y, "value": v_, "proof": bal_proof("usd_const", r_, y)} for y, v_, r_ in f]}], "usd"))
        if show == "losses" and key in ORYX:
            parts.append("<table class=dpt>" + "".join(f"<tr><td>{e_(L['category'])}</td><td class=dn><b>{bal_a(format(L['n'], ','), L['proof'])}</b></td></tr>" for L in bal_losses(key, 0)) + "</table>")
    else:
        kind = {"w": "theater", "c": "command"}.get(k)
        if not kind:
            return ""
        try:
            d = bal_scope(kind, key)
        except LookupError:
            return ""
        name = d["name"]
        if not d.get("rows"):
            return ""
        lo, hi = d["years"]
        if show in ("all", "table"):
            T = d["totals"]
            parts.append(f"<div class=cmk><div><b>{e_(T['spend'])}</b><span>military spending</span></div><div><b>{e_(T['personnel'])}</b><span>personnel</span></div>"
                         f"<div><b>{e_(T['imports'])}</b><span>arms imports {lo}-{hi}</span></div></div>")
            cell = lambda f: (bal_a(f["text"], f["proof"]) + (f"<br><small>{e_(f['tier'])}, {e_(f['year'])}</small>" if f.get("tier") else "")) if f else "–"
            parts.append("<table class=dpt><tr><th>Country</th><th>Spending</th><th>Share of GDP</th><th>Change</th><th>Personnel</th>"
                         f"<th>Arms imports {lo}-{hi}, TIV m</th><th>From</th></tr>"
                         + "".join(f"<tr><td><b>{e_(r['country'])}</b></td><td class=dn>{cell(r['spend'])}</td><td class=dn>{cell(r['gdp'])}</td>"
                                   f"<td class=dn>{bal_a(('+' if r['change'] > 0 else '') + str(r['change']) + '%', r['change_from']['proof']) if r['change'] is not None else '–'}</td>"
                                   f"<td class=dn>{cell(r['personnel'])}</td><td class=dn>{bal_a(format(r['imports']['tiv'], ',.0f'), r['imports']['proof']) if r['imports']['tiv'] else '–'}</td>"
                                   f"<td class=ds>{e_(', '.join(x['country'] for x in r['imports']['from']))}</td></tr>" for r in d["rows"][:24]) + "</table>")
        if show in ("all", "chart"):
            parts.append(bal_chart_svg(d["lines"], mode))
        if show in ("all", "flows"):
            parts.append("<table class=dpt><tr><th>From</th><th>To</th><th>What</th><th>TIV m</th></tr>"
                         + "".join(f"<tr><td>{e_(f['supplier'])}</td><td>{e_(f['recipient'])}</td><td>{bal_a(format(f['n'], ',') + ' ' + f['kind'], {'url': AT_PAGE, 'how': 'SIPRI register'})}</td>"
                                   f"<td class=dn>{f['tiv']:,.0f}</td></tr>" for f in d["flows"][:12]) + "</table>")
        if show == "map":
            try:
                m = theater_map(src, "forces")
            except LookupError:
                m = None
            if m and m.get("svg"):
                _, ctys = bal_scope_countries(kind, key)
                arms, leg = bal_map_layer(ctys, map_proj(m["box"], 1000), size=map_proj(m["box"], 1000)(m["box"][1], m["box"][2]))
                if arms:
                    at = m["svg"].find("<style>.cty")
                    m = dict(m, svg=(m["svg"][:at] + arms + m["svg"][at:]) if at >= 0 else m["svg"].replace("</svg>", arms + "</svg>", 1),
                             legend=leg, sources=["SIPRI Arms Transfers Database"], asof=f"Deliveries {lo} to {hi}")
                    parts.append(map_figure(m))
        if show == "losses" and d.get("losses"):
            sides = list(d["losses"])
            cats = list(dict.fromkeys(c["category"] for s_ in sides for c in d["losses"][s_]))
            get = lambda s_, c: next((x for x in d["losses"][s_] if x["category"] == c), None)
            parts.append("<table class=dpt><tr><th></th>" + "".join(f"<th>{e_(s_)}</th>" for s_ in sides) + "</tr>"
                         + "".join(f"<tr><td>{e_(c)}</td>" + "".join(f"<td class=dn>{bal_a(format(x['n'], ','), x['proof']) if (x := get(s_, c)) else '–'}</td>" for s_ in sides) + "</tr>" for c in cats) + "</table>")
    if not any(parts):
        return ""
    src_line = " · ".join(f"<a href='{e_(x['url'])}'>{e_(x['name'])}</a>" for x in bal_sources())
    return f"<div class='pt blx'><div class=sh><h2>{e_(title or f'{name}: military balance')}</h2></div>{''.join(parts)}<p class=dpn>{src_line}</p></div>"


# ================================================================ war costs: the price list
# costs.json, kept by hand: what each item costs (a low and a high price, its year, official or estimate, its sources)
# and the words a report names it by. A cost is only ever worked out from an item listed there.
_COSTS = {"at": None, "data": {"items": []}, "rx": []}
COST_ROLES = {"attack": "Fired in an attack", "defence": "Fired in defence", "platform": "Equipment that can be lost"}


def deflators_file():
    """deflators.json: the price indexes (BLS CPI-U, the DoD deflators) and the year every price is put in."""
    try:
        with open(fact_path("deflators.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def deflate_factor(year, kind, D=None):
    """(factor, series id, note) that puts a price of `year` in deflators.json's base year's dollars, by the series
    its kind uses (items, troop_cost, damage). (1.0, "", why) when the year or series is missing: the price is then
    shown as given, in its own year's dollars, and said so."""
    D = D if D is not None else deflators_file()
    sid = (D.get("use") or {}).get(kind, "")
    s_ = (D.get("series") or {}).get(sid) or {}
    idx, base = s_.get("index") or {}, D.get("base_year")
    try:
        y = int(str(year)[:4])
    except (TypeError, ValueError):
        return 1.0, "", "no year given, so not adjusted"
    if not base or str(base) not in idx or str(y) not in idx:
        return 1.0, "", f"no {s_.get('name') or 'price index'} for {y}, so not adjusted"
    return idx[str(base)] / idx[str(y)], sid, ""


def costs_deflate(data):
    """costs.json in one year's dollars (deflators.json's base year): each item's low and high by the DoD Procurement
    deflator, the troop cost by the DoD total deflator, published damage by CPI-U at the year its period ends. The
    price as given is kept beside it (low_given, high_given, year), with the factor and the series."""
    D = deflators_file()
    base = D.get("base_year")
    if not base:
        return data
    out = dict(data, dollars=base)
    items = []
    for x in data.get("items") or []:
        f, sid, why = deflate_factor(x.get("year"), "items", D)
        items.append(dict(x, low_given=x.get("low"), high_given=x.get("high"), low=round(x["low"] * f, 3) if x.get("low") is not None else None,
                          high=round(x["high"] * f, 3) if x.get("high") is not None else None, factor=round(f, 4), deflator=sid,
                          dollars=base if sid else x.get("year"), adjust_note=why))
    out["items"] = items
    tc = data.get("troop_cost")
    if tc and tc.get("low"):
        fl, sl, _ = deflate_factor(tc.get("low_year"), "troop_cost", D)
        fh, sh, _ = deflate_factor(tc.get("high_year"), "troop_cost", D)
        out["troop_cost"] = dict(tc, low_given=tc["low"], high_given=tc["high"], low=round(tc["low"] * fl, 3), high=round(tc["high"] * fh, 3),
                                 factor=[round(fl, 4), round(fh, 4)], deflator=sl or sh, dollars=base if (sl and sh) else None)
    dmg = []
    for d_ in data.get("damage") or []:
        ys = re.findall(r"(?:19|20)\d{2}", d_.get("period") or "") or [str(d_.get("published") or "")[:4]]
        f, sid, why = deflate_factor(ys[-1], "damage", D)
        dmg.append(dict(d_, usd_given=d_.get("usd"), usd=round(d_["usd"] * f, 1) if d_.get("usd") is not None else None, year=int(ys[-1]) if ys[-1].isdigit() else None,
                        factor=round(f, 4), deflator=sid, dollars=base if sid else None, adjust_note=why))
    out["damage"] = dmg
    return out


def costs_file():
    """costs.json, read again whenever it or deflators.json changes on disk, in one year's dollars (costs_deflate),
    each item's names made into one pattern."""
    path = fact_path("costs.json")
    try:
        mt = (os.path.getmtime(path), os.path.getmtime(fact_path("deflators.json")) if os.path.exists(fact_path("deflators.json")) else 0)
        if mt != _COSTS["at"]:
            with open(path, encoding="utf-8") as f:
                data = costs_deflate(json.load(f))
            items = [x for x in data.get("items") or [] if x.get("id") and x.get("match") and x.get("sources")]
            # Capitals as written: names are proper nouns (a rugby "stunner" is no interceptor).
            rx = [(x, re.compile(r"(?<![\w-])(?:" + "|".join(x["match"]) + r")(?![\w-])")) for x in items]
            _COSTS.update(at=mt, data=dict(data, items=items), rx=rx)
    except (OSError, ValueError, re.error) as e:
        log(f"costs: {e}")
    return _COSTS["data"]


def cost_items():
    return costs_file().get("items") or []


def cost_match(text):
    """The priced items a piece of text names: [{id, name, start, end}], in order, each place named once."""
    costs_file()
    out, taken = [], []
    for x, rx in _COSTS["rx"]:
        for m in rx.finditer(text or ""):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            out.append({"id": x["id"], "name": x["name"], "role": x["role"], "start": m.start(), "end": m.end(), "words": m.group(0)})
    out.sort(key=lambda r: r["start"])
    # One item named twice in a row ("MQ-9 Reaper", "Kh-101 (Х-101)") is one mention.
    merged = []
    for r in out:
        if merged and merged[-1]["id"] == r["id"] and re.fullmatch(r"[\s(),/-]{0,4}", (text or "")[merged[-1]["end"]:r["start"]]):
            merged[-1] = dict(merged[-1], end=r["end"], words=(text or "")[merged[-1]["start"]:r["end"]])
        else:
            merged.append(r)
    return merged


def cost_view():
    """The price list as the pages show it: by role, each with its range, year, basis, note and sources."""
    d = costs_file()
    items = sorted(cost_items(), key=lambda x: (list(COST_ROLES).index(x["role"]) if x["role"] in COST_ROLES else 9, x["name"]))
    return {"checked": d.get("checked") or "", "roles": COST_ROLES,
            "dollars": d.get("dollars"), "deflators": cost_deflator_cites(),
            "items": [{k: x.get(k) for k in ("id", "name", "role", "kind", "maker", "low", "high", "year", "basis", "note", "sources", "low_given", "high_given",
                                             "factor", "deflator", "dollars", "adjust_note")} for x in items]}


def cost_deflator_cites():
    """Each price index the costs use, as a citation: who, what, where in it, its page and archived copy."""
    D = deflators_file()
    return {sid: {k: s_.get(k, "") for k in ("name", "publisher", "title", "where", "url", "archive", "archived", "checked", "years")}
            for sid, s_ in (D.get("series") or {}).items()}


# ================================================================ war costs: priced events
# Each theater event's reports are read for priced items: a count, an item on the price list and what happened to it
# (lost, fired in an attack, fired in defence). The count is the one most reports agree on, as the running totals
# take theirs; the cost is that count times the item's low and high price, charged to the side that lost or fired it.
# Oryx's photo-confirmed losses are priced the same way, type by type. Kept as they are found, never aged out.
COST_LOST = re.compile(r"\b(?:shot down|shoots? down|downed|destroyed|crash(?:ed|es)?|lost|brought down|struck down|hit|knocked out)\b", re.I)
COST_FIRED = re.compile(r"\b(?:launch(?:ed|es)?|fired|fires|used|attack(?:ed|s)? with|struck with|hit with|barrage of|salvo of|shot down|intercepted|downed|"
                        r"destroyed|neutrali[sz]ed)\b", re.I)
COST_DEF = re.compile(r"\b(?:fired|launched|used|expended)\b", re.I)
COST_INTERCEPTED = re.compile(r"\b(?:intercepted|shot down|downed|destroyed)\s+(?:\w+\s+){0,2}?(\d{1,3}(?:,\d{3})+|\d+)\b|"
                              r"\b(\d{1,3}(?:,\d{3})+|\d+)\s+(?:\w+\s+){0,3}?(?:were|was|have been)\s+(?:intercepted|shot down|downed|destroyed)\b", re.I)
COST_N = re.compile(r"(?<![\w.,-])(\d{1,3}(?:,\d{3})+|\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens of|a dozen)\s+"
                    r"(?:(?:more|additional|other|of the|U\.?S\.?|American|Russian|Ukrainian|Israeli|Iranian|Houthi|British|French|[A-Z][a-z]+-made)\s+){0,2}$", re.I)
COST_WORDN = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
              "eleven": 11, "twelve": 12, "a dozen": 12}
# Parties named outright, beyond a theater's own sides: whoever lost or fired the item.
COST_PARTY = {"United States": r"U\.S\.|US|American|Pentagon|U\.S\. Navy|US Navy", "United Kingdom": r"British|UK|Royal Navy|RAF", "France": r"French",
              "Germany": r"German", "Israel": r"Israeli|IDF", "Russia": r"Russian|Russia's", "Ukraine": r"Ukrainian|Ukraine's", "Iran": r"Iranian|Iran's",
              "Yemen (Houthis)": r"Houthis?|Ansar Allah", "Hezbollah": r"Hezbollah", "Hamas": r"Hamas", "Turkey": r"Turkish", "Saudi Arabia": r"Saudi",
              "China": r"Chinese", "Taiwan": r"Taiwanese", "Poland": r"Polish", "Italy": r"Italian"}
COST_PARTY_RX = [(k, re.compile(r"(?<!\w)(?:" + v + r")(?!\w)")) for k, v in COST_PARTY.items()]
ORYX_THEATER = "russia-ukraine"


def cost_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS cost_ev(id TEXT PRIMARY KEY, theater TEXT, eid TEXT, ts REAL, item TEXT, role TEXT, side TEXT, "
              "n_low REAL, n_high REAL, usd_low REAL, usd_high REAL, how TEXT, basis TEXT, headline TEXT, urls TEXT, n_reports INT)")
    c.execute("CREATE INDEX IF NOT EXISTS cost_ev_t ON cost_ev(theater, ts)")
    # Where it happened (lat, lon, place, exact: a named town or place, not a country's middle) and, for an attack,
    # where it was launched from, for the Costs map layer.
    have = {r[1] for r in c.execute("PRAGMA table_info(cost_ev)")}
    for col, typ in (("lat", "REAL"), ("lon", "REAL"), ("place", "TEXT"), ("exact", "INT"), ("llat", "REAL"), ("llon", "REAL"), ("lplace", "TEXT"), ("lexact", "INT")):
        if col not in have:
            c.execute(f"ALTER TABLE cost_ev ADD COLUMN {col} {typ}")
    return c


COST_COLS = ("id", "theater", "eid", "ts", "item", "role", "side", "n_low", "n_high", "usd_low", "usd_high", "how", "basis", "headline", "urls", "n_reports",
             "lat", "lon", "place", "exact", "llat", "llon", "lplace", "lexact")
COST_LAUNCH = re.compile(r"\b(?:launched|fired)\s+(?:[\w-]+\s+){0,4}?from\s+((?:the\s+)?[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,2})")
# A party with no country of its own on a map, placed where it fights from.
COST_PLACE = {"Yemen (Houthis)": "Yemen", "Hezbollah": "Lebanon", "Hamas": "Palestinian Territories", "Hamas and allies": "Palestinian Territories"}


def cost_point(name):
    """(lat, lon) for a side or party, or None."""
    return dep_point(COST_PLACE.get(name, name)) if name else None


def cost_where(r, t, box, role, side):
    """Where one event's cost happened: (impact lat, lon, place, exact) and, for an attack, (launch lat, lon, place,
    exact): the place a report says it was launched from, else the attacker's country, marked not exact."""
    from piquet.warroom import incident_place, city_match  # imported when called: defined later
    hit = incident_place(r, t, box) if box else None
    imp = (hit[0], hit[1], hit[2], int(hit[3])) if hit else (None, None, "", 0)
    lau = (None, None, "", 0)
    if role == "attack":
        text = " ".join([r.get("headline") or ""] + [(m.get("title") or "") + ". " + (m.get("lede") or "")[:400] for m in (r.get("members") or [])[:8]])
        m = COST_LAUNCH.search(text)
        if m:
            name = re.sub(r"^the\s+", "", m.group(1))
            pt = cost_point(name) or (city_match(name, (-180.0, -80.0, 180.0, 84.0), set(t.get("countries") or []) | set(t.get("near") or []) | {side}) or None)
            if pt:
                lau = (pt[0], pt[1], name, 1)
        if lau[0] is None and cost_point(side):
            pt = cost_point(side)
            lau = (pt[0], pt[1], COST_PLACE.get(side, side), 0)
    return imp, lau


def cost_side_country(t, side):
    """A theater side's country, where its words name one (Russian: Russia), or the side's own name."""
    for w in (t.get("sides") or {}).get(side) or []:
        if w in (t.get("countries") or []) or w in COST_PARTY:
            return w
    return side


def cost_payer(t, sent, start, item):
    """Who pays for an item named at start in a sentence: a side or party named just before it ("U.S. MQ-9",
    "Russia's Kalibrs") or as the one who struck, else the maker when it is one of the theater's sides; "" when none."""
    before = sent[max(0, start - 60):start]
    best = None
    for side, words in (t.get("sides") or {}).items():
        for w in words:
            for m in re.finditer(r"\b" + re.escape(w) + r"\b", before):
                if best is None or m.end() > best[0]:
                    best = (m.end(), cost_side_country(t, side))
    for k, rx in COST_PARTY_RX:
        for m in rx.finditer(before):
            if best is None or m.end() > best[0]:
                best = (m.end(), k)
    if best:
        return best[1]
    makers = [x.strip() for x in (item.get("maker") or "").split(",")]
    sides = {cost_side_country(t, s_) for s_ in (t.get("sides") or {})} | set(t.get("countries") or [])
    hit = [mk for mk in makers if mk in sides]
    return hit[0] if len(hit) == 1 else ""


def cost_count(sent, start):
    """The count just before an item's name ("two MQ-9s", "600 Shaheds", "an MQ-9"), or None."""
    m = COST_N.search(sent[max(0, start - 40):start])
    if not m:
        return None
    w = m.group(1).lower()
    if w.startswith("dozens"):
        return 24
    return COST_WORDN.get(w) or bnum(w)


def cost_reports(text, t):
    """Priced mentions in one report: [(item id, role, side, n_low, n_high, how)]."""
    items = {x["id"]: x for x in cost_items()}
    out = []
    for sent in re.split(r"(?<![A-Z]\.[A-Z]\.)(?<=[.!?])\s+", text or ""):   # U.S. and U.K. end no sentence
        for m in cost_match(sent):
            x = items[m["id"]]
            n = cost_count(sent, m["start"])
            side = cost_payer(t, sent, m["start"], x)
            if x["role"] == "platform" and COST_LOST.search(sent) and n:
                out.append((x["id"], "platform", side, n, n, "named"))
            elif x["role"] == "attack" and COST_FIRED.search(sent) and n:
                out.append((x["id"], "attack", side, n, n, "named"))
            elif x["role"] == "defence":
                if n and COST_DEF.search(sent):
                    out.append((x["id"], "defence", side, n, n, "named"))
                else:
                    # Interceptors fired are seldom counted: estimated from the number intercepted, one or two each.
                    im = COST_INTERCEPTED.search(sent)
                    k = bnum(im.group(1) or im.group(2)) if im else None
                    if k and k < 2000:
                        out.append((x["id"], "defence", side, k, 2 * k, "from intercepts"))
    return out


def cost_record(by_theater, battle=None):
    """Price each theater event's reports and keep what it cost, by item and side (the count most reports agree on).
    battle: {theater: {event id: its battle record}}, for counts with no type named (priced by costs.json's assume)."""
    from piquet.warroom import consensus  # imported when called: defined later
    items = {x["id"]: x for x in cost_items()}
    if not items:
        return 0
    theaters = {t["id"]: t for t in load_theaters()}
    assume = costs_file().get("assume") or []
    rows = []
    from piquet.warroom import theater_box  # imported when called: defined later
    for tid, evs in by_theater.items():
        t = theaters.get(tid)
        if not t:
            continue
        try:
            box = theater_box("w", tid, [t], None)
        except Exception:
            box = None
        for r in evs:
            ms = r["members"][:40]
            got = defaultdict(lambda: {"lo": [], "hi": [], "how": Counter()})
            for mm in ms:
                for iid, role, side, lo, hi, how in cost_reports(mm["title"] + ". " + (mm.get("lede") or "")[:600], t):
                    g = got[(iid, role, side)]
                    g["lo"].append(lo)
                    g["hi"].append(hi)
                    g["how"][how] += 1
            for (iid, role, side), g in got.items():
                nlo, nhi, x = consensus(g["lo"]), consensus(g["hi"]), items[iid]
                if not nlo:
                    continue
                how = g["how"].most_common(1)[0][0]
                imp, lau = cost_where(r, t, box, role, side)
                rows.append((hashlib.sha1(f"{r['id']}|{iid}|{role}|{side}".encode()).hexdigest()[:16], tid, r["id"], r["first_seen"], iid, role, side,
                             nlo, nhi, round(nlo * x["low"], 3), round(nhi * x["high"], 3), how,
                             "estimate" if how == "from intercepts" or x["basis"] != "official" else "official price",
                             r["headline"], json.dumps([mm["url"] for mm in ms[:12]]), r["n_reports"]) + imp + lau)
            # A count with no type named ("120 drones"), priced as the item costs.json assumes for that side, unless
            # the reports named the type already.
            rec = ((battle or {}).get(tid) or {}).get(r["id"])
            if rec:
                for a_ in assume:
                    x = items.get(a_["item"])
                    n_ = rec.get(a_["what"]) or 0
                    if a_["theater"] != tid or not x or not n_ or cost_side_country(t, rec.get("by") or "") != a_["side"]:
                        continue
                    if any(k[0] == x["id"] and k[2] == a_["side"] for k in got):
                        continue
                    imp, lau = cost_where(r, t, box, "attack", a_["side"])
                    rows.append((hashlib.sha1(f"{r['id']}|{x['id']}|attack|{a_['side']}|assumed".encode()).hexdigest()[:16], tid, r["id"], r["first_seen"],
                                 x["id"], "attack", a_["side"], n_, n_, round(n_ * x["low"], 3), round(n_ * x["high"], 3), "assumed type", "estimate",
                                 r["headline"], json.dumps([mm["url"] for mm in ms[:12]]), r["n_reports"]) + imp + lau)
    if rows:
        with cost_db() as c:
            c.executemany(f"INSERT OR REPLACE INTO cost_ev({','.join(COST_COLS)}) VALUES({','.join('?' * len(COST_COLS))})", rows)
    return len(rows)


def cost_oryx():
    """Oryx's photo-confirmed losses priced type by type, for the types on the price list, charged to the side that
    lost them in its theater; the rest counted as not priced."""
    items = {x["id"]: x for x in cost_items()}
    c = cost_db()
    meta = bal_meta().get("oryx") or {}
    rows, unpriced = [], defaultdict(int)
    for side, typ, n_, links in bal_db().execute("SELECT side, type, n, links FROM bal_loss"):
        # Equipment prices only: a launcher Oryx lists ("TEL for 9K720 Iskander") is no missile.
        hit = [h for h in cost_match(typ) if h["role"] == "platform"]
        if not hit:
            unpriced[side] += n_
            continue
        x = items[hit[0]["id"]]
        rows.append((hashlib.sha1(f"oryx|{side}|{typ}".encode()).hexdigest()[:16], ORYX_THEATER, "oryx", (meta.get(side) or {}).get("read") or time.time(),
                     x["id"], "platform", side, n_, n_, round(n_ * x["low"], 3), round(n_ * x["high"], 3), "oryx",
                     "official price" if x["basis"] == "official" else "estimate", f"Oryx: {n_:,} {typ} lost",
                     json.dumps((json.loads(links or "[]") or [ORYX.get(side, "")])[:12]), n_, None, None, "", 0, None, None, "", 0))
    with c:
        c.execute("DELETE FROM cost_ev WHERE eid='oryx'")
        c.executemany(f"INSERT OR REPLACE INTO cost_ev({','.join(COST_COLS)}) VALUES({','.join('?' * len(COST_COLS))})", rows)
    kv_set("cost_oryx_unpriced", dict(unpriced))
    return len(rows)


def cost_totals(tids, cid=None):
    """What the theaters cost so far, by side and by role (low and high, US$ millions), with the events behind it,
    newest first, each with its item, count, price and links."""
    if not tids:
        return {"sides": [], "events": [], "since": None, "damage": [], "troops": cost_troops([], cid) if cid else None}
    q = ",".join("?" * len(tids))
    c = cost_db()
    items = {x["id"]: x for x in cost_items()}
    sides = defaultdict(lambda: {"low": 0.0, "high": 0.0, "by": defaultdict(lambda: [0.0, 0.0])})
    evs = []
    for (rid, tid, eid, ts, iid, role, side, nlo, nhi, ulo, uhi, how, basis, head, urls, nrep, lat, lon, place, exact, llat, llon, lplace, lexact) in c.execute(
            f"SELECT {','.join(COST_COLS)} FROM cost_ev WHERE theater IN ({q}) ORDER BY ts DESC", list(tids)):
        x = items.get(iid)
        if not x:
            continue
        ulo, uhi = round(nlo * x["low"], 3), round(nhi * x["high"], 3)     # at today's price list, in its one year's dollars
        S = sides[side or ""]
        S["low"] += ulo
        S["high"] += uhi
        S["by"][role][0] += ulo
        S["by"][role][1] += uhi
        evs.append({"id": rid, "theater": tid, "event": "" if eid == "oryx" else eid, "ts": ts, "item": x["name"], "item_id": iid, "role": role, "side": side,
                    "n": [nlo, nhi], "usd": [ulo, uhi], "how": how, "basis": basis, "headline": head, "urls": json.loads(urls or "[]"), "reports": nrep,
                    "at": [lat, lon, place, bool(exact)] if lat is not None else None, "from": [llat, llon, lplace, bool(lexact)] if llat is not None else None,
                    "price": {"low": x["low"], "high": x["high"], "year": x["year"], "basis": x["basis"], "sources": x["sources"],
                              "dollars": x.get("dollars"), "low_given": x.get("low_given"), "high_given": x.get("high_given")}})
    since = c.execute(f"SELECT MIN(ts) FROM cost_ev WHERE theater IN ({q}) AND eid<>'oryx'", list(tids)).fetchone()[0]
    out = [{"side": k, "low": round(v["low"], 2), "high": round(v["high"], 2), "by": {r: [round(a, 2), round(b, 2)] for r, (a, b) in v["by"].items()}}
           for k, v in sides.items()]
    out.sort(key=lambda r: (r["side"] == "", -r["high"]))
    unp = kv_get("cost_oryx_unpriced") or {} if ORYX_THEATER in tids else {}
    return {"sides": out, "events": evs[:300], "n_events": len(evs), "since": since, "unpriced_oryx": unp,
            "damage": cost_damage(tids), "troops": cost_troops(tids, cid), "dollars": costs_file().get("dollars"), "deflators": cost_deflator_cites()}


def cost_damage(tids):
    """Published damage for these theaters (the hit side's own or the World Bank's or UN's assessments, from
    costs.json), each with who assessed it, the period and its sources. Never Piquet's own guess per strike."""
    return [dict(d, usd_m=d["usd"]) for d in costs_file().get("damage") or [] if d.get("theater") in tids and d.get("sources")]


def cost_troops(tids, cid=None):
    """What keeping U.S. troops there costs a year, at the War Room's counts now and the official cost per troop (low
    and high): a theater's troops in it and around it; a command's own count (assigned active duty and crews afloat,
    then those the news reports deployed), never its theaters added up, since one post can be near several. The dead
    and wounded are counts in the running totals, never priced."""
    tc = costs_file().get("troop_cost") or {}
    if not tc.get("low"):
        return None
    groups = []
    try:
        if cid:
            us = com_forces(cid)["us"]
            groups = [("assigned and afloat", (us.get("active") or 0) + (us.get("afloat") or 0))]   # news estimates are never priced
        else:
            rows = dep_all()
            inside = near = 0
            for tid in tids:
                us = next((f for f in theater_forces(tid, rows, 60) if f["force"] == "United States"), None)
                if us:
                    inside += us["troops"] or 0
                    near += us["troops_near"] or 0
            groups = [("in it", inside), ("around it", near)]
    except Exception as e:
        log(f"costs: troops left out ({e})")
    groups = [{"label": l_, "n": n_, "year": [round(n_ * tc["low"], 1), round(n_ * tc["high"], 1)]} for l_, n_ in groups if n_]
    if not groups:
        return None
    return {"groups": groups, "rate": [tc["low"], tc["high"]], "rate_given": [tc.get("low_given"), tc.get("high_given")], "rate_years": [tc.get("low_year"), tc.get("high_year")], "dollars": tc.get("dollars"),
            "note": tc.get("note") or "", "sources": tc.get("sources") or []}


# ================================================================ war costs: the Costs map layer
# Each side's running total at its country with its flag (and the damage published for it), and where the money
# went: what attackers spent, at the launch point a report names or their country (not exact), and what it cost where
# it hit (equipment lost, interceptors fired), sized by the high estimate. A tap on a mark gives its figures and sources.
COST_COL = {"attack": "#E8590C", "hit": "#C92A2A"}


def bal_short(m):
    """US$ millions for a badge: $195 bn, $4.2 bn, $850 m, $6.5 m."""
    if m is None:
        return ""
    if abs(m) >= 1000:
        b = m / 1000
        return f"${b:,.0f} bn" if abs(b) >= 100 else f"${b:,.1f} bn".replace(".0 bn", " bn")
    return f"${m:,.0f} m" if abs(m) >= 10 else f"${m:,.1f} m".replace(".0 m", " m")


def cost_marks_in(svg):
    """The boxes already taken on a drawn map: (x0, y0, x1, y1) for each country name and sea name, each town's dot and
    shown name, and every dot, square and ring (marks, stacks, heat). The big sea rectangle and the land are not marks."""
    out = []
    at = lambda tag: {k: v for k, v in re.findall(r'([\w:-]+)="([^"]*)"', tag)}
    for m in re.finditer(r"<(circle|rect)\b[^>]*>", svg or ""):
        a = at(m.group(0))
        try:
            if m.group(1) == "circle":
                x, y, r = float(a["cx"]), float(a["cy"]), float(a.get("r", 0))
                if 0 < r < 40:
                    out.append((x - r, y - r, x + r, y + r))
            elif 0 < float(a["width"]) < 60 and 0 < float(a["height"]) < 60 and a.get("class") != "sea":
                x, y = float(a["x"]), float(a["y"])
                out.append((x, y, x + float(a["width"]), y + float(a["height"])))
        except (KeyError, ValueError):
            continue
    for m in re.finditer(r'<text x="([\d.-]+)" y="([\d.-]+)" class="(?:cn|tn|wn|sn)" font-size="([\d.]+)"(?: text-anchor="middle")?>([^<]*)</text>', svg or ""):
        x, y, sz = float(m.group(1)), float(m.group(2)), float(m.group(3))
        tw, th = len(html.unescape(m.group(4))) * sz * .76, sz * .8
        out.append((x - tw / 2 - 1.5, y - th - 1, x + tw / 2 + 1.5, y + 1.5))
    for m in re.finditer(r'<g class="cty"><circle cx="([\d.-]+)" cy="([\d.-]+)"[^>]*/><text[^>]*>([^<]*)</text>', svg or ""):
        x, y = float(m.group(1)), float(m.group(2))
        out.append((x, y - 13, x + 3 + len(html.unescape(m.group(3))) * 6.4, y + 2))
    return out


def cost_badge_spot(name, bw, bh, taken, proj, size):
    """Where one country's badge (bw by bh) goes: the middle of the clearest patch of that country. Candidates are
    spots on a grid over the country's outline where the whole badge sits inside it; each is scored by the room round
    it (the gap to the nearest name, town or mark, and to the country's edge), and the best wins. Ties fall to the
    higher, then the more western spot, so the same map always gives the same place. size: (width, height) of the
    frame, or None. Returns (x, y), the badge's centre, or None when nothing is known of the country."""
    from piquet.briefs import geo_shapes  # imported when called: defined later
    import math
    pad = 4.0
    W, H = size if size else (1e9, 1e9)
    margin = 4.0
    feat = None
    try:
        L = geo_shapes("countries")
        sc = L["scale"]
        want = COST_PLACE.get(name, name)
        feat = next((rings for fname, _, rings in L["features"] if fname == want), None)
    except Exception as e:
        log(f"costs: no outline for {name} ({e})")
    edges = []   # the outline's edges in map units, held at the frame like the drawn land
    if feat:
        for ring_ in feat:
            pts, last = [], None
            for i in range(0, len(ring_), 2):
                x, y = proj(ring_[i + 1] / sc, ring_[i] / sc)
                pt = (min(W, max(0.0, x)), min(H, max(0.0, y)))
                if pt != last:
                    pts.append(pt)
                    last = pt
            if len(pts) > 3 and (max(p[0] for p in pts) - min(p[0] for p in pts) > 2) and (max(p[1] for p in pts) - min(p[1] for p in pts) > 2):
                edges += list(zip(pts, pts[1:] + pts[:1]))
    cache = {}

    def spans(y):
        """The stretches of one row inside the country (an even-odd count, so lakes and holes stay out)."""
        k = round(y, 1)
        if k not in cache:
            xs = sorted(x0 + (k - y0) * (x1 - x0) / (y1 - y0) for (x0, y0), (x1, y1) in edges if (y0 <= k < y1) or (y1 <= k < y0))
            cache[k] = [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]
        return cache[k]

    def room(cx, cy):
        """Space inside the country to the left and right at three rows through the badge; None when it does not fit."""
        best = 1e9
        for dy in (-bh / 2, 0, bh / 2):
            for l, r in spans(cy + dy):
                if l <= cx - bw / 2 and cx + bw / 2 <= r:
                    best = min(best, cx - bw / 2 - l, r - cx - bw / 2)
                    break
            else:
                return None
        return best

    def gap(cx, cy, among):
        g = 1e9
        x0, y0, x1, y1 = cx - bw / 2 - pad, cy - bh / 2 - pad, cx + bw / 2 + pad, cy + bh / 2 + pad
        for a in among:
            dx, dy = max(a[0] - x1, x0 - a[2], 0), max(a[1] - y1, y0 - a[3], 0)
            if dx == 0 and dy == 0:
                return -1.0
            g = min(g, math.hypot(dx, dy))
        return g

    if edges:
        xs, ys = [p[0] for e in edges for p in e], [p[1] for e in edges for p in e]
        x0, x1 = max(bw / 2 + margin, min(xs) + bw / 2), min(W - bw / 2 - margin, max(xs) - bw / 2)
        y0, y1 = max(bh / 2 + margin, min(ys) + bh / 2), min(H - bh / 2 - margin, max(ys) - bh / 2)
        step = max(5.0, math.sqrt(max(1.0, (x1 - x0) * (y1 - y0)) / 2500))
        near = [a for a in taken if a[2] > x0 - bw - 70 and a[0] < x1 + bw + 70 and a[3] > y0 - bh - 70 and a[1] < y1 + bh + 70]
        cands = []
        cy = y0
        while cy <= y1:
            cx = x0
            while cx <= x1:
                rm = room(cx, cy)
                if rm is not None:
                    g = gap(cx, cy, near)
                    if g >= 0:
                        cands.append((min(g, 60.0) + .5 * min(rm, 30.0), g, cy, cx))
                cx += step
            cy += step
        # Clear of every mark by a few units, else the roomiest spot there is.
        pool = [c for c in cands if c[1] >= 3] or cands
        if pool:
            best = max(pool, key=lambda c: (round(c[0], 3), -c[2], -c[3]))
            return best[3], best[2]
    # No outline, or no clear patch inside it: the clearest spot near the country's point, anywhere on the map.
    pt = cost_point(name)
    if not pt:
        return None
    px, py = proj(*pt)
    best = None
    for dy in range(-12, 13):
        for dx in range(-12, 13):
            cx, cy = px + dx * 8, py + dy * 8
            if cx < bw / 2 + margin or cy < bh / 2 + margin or cx > W - bw / 2 - margin or cy > H - bh / 2 - margin:
                continue
            if gap(cx, cy, taken) < 3:
                continue
            k = (-math.hypot(dx, dy), -cy, -cx)
            if not best or k > best[0]:
                best = (k, cx, cy)
    return (best[1], best[2]) if best else (px, py)


def cost_map_layer(tids, proj, cid=None, svg=""):
    """The Costs layer of a theater's or command's map: (svg, legend entries); ("", []) when nothing is priced.
    svg: the map drawn so far, so each side's badge can sit clear of its names, towns and marks."""
    from piquet.warroom import map_layer, map_swatch  # imported when called: defined later
    if not tids:
        return "", []
    T = cost_totals(tids, cid)
    q = ",".join("?" * len(tids))
    heat = defaultdict(lambda: {"low": 0.0, "high": 0.0, "n": 0, "items": Counter(), "struck": Counter(), "place": "", "exact": False, "ev": "", "lat": 0.0, "lon": 0.0})
    items = {x["id"]: x for x in cost_items()}
    for (eid, iid, role, side, nlo, nhi, ulo, uhi, lat, lon, place, exact, llat, llon, lplace, lexact) in cost_db().execute(
            f"SELECT eid, item, role, side, n_low, n_high, usd_low, usd_high, lat, lon, place, exact, llat, llon, lplace, lexact FROM cost_ev WHERE theater IN ({q})", list(tids)):
        name = (items.get(iid) or {}).get("name", iid)
        if iid in items:                                               # at today's price list, as the totals are
            ulo, uhi = round(nlo * items[iid]["low"], 3), round(nhi * items[iid]["high"], 3)
        if role == "attack":
            # Where it landed: what struck there, for the cost to the side hit (priced where an interceptor count or a
            # published damage figure is had for it).
            if lat is not None:
                S_ = heat[("hit", round(lat * 4) / 4, round(lon * 4) / 4)]
                S_.update(lat=lat, lon=lon, place=place or S_["place"], exact=bool(exact) or S_["exact"])
                S_["struck"][name] += 1
                S_["ev"] = S_["ev"] or (eid if eid != "oryx" else "")
            pt, kind, pl, ex = (llat, llon), "attack", lplace, lexact
        else:
            pt, kind, pl, ex = (lat, lon), "hit", place, exact
        if pt[0] is None:
            continue
        H = heat[(kind, round(pt[0] * 4) / 4, round(pt[1] * 4) / 4)]
        H.update(lat=pt[0], lon=pt[1], place=pl or H["place"], exact=bool(ex) or H["exact"])
        H["low"] += ulo
        H["high"] += uhi
        H["n"] += 1
        H["items"][name] += 1
        H["ev"] = eid if H["n"] == 1 and eid != "oryx" else ""
    marks, taken = [], cost_marks_in(svg)
    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg or "")
    size = (float(vb.group(1)), float(vb.group(2))) if vb else None
    top = max([h["high"] for h in heat.values()] or [1]) or 1
    for (kind, _, _), h in sorted(heat.items(), key=lambda kv: -kv[1]["high"]):
        x, y = proj(h["lat"], h["lon"])
        struck = ", ".join(f"{k} ({v})" for k, v in h["struck"].most_common(4))
        if not h["n"]:
            j = mark_data(k="Struck here", h=h["place"] + ("" if h["exact"] else " (country, not exact)"), n="The cost to the side hit is not priced yet",
                          x=f"Struck by: {struck}. No interceptor count or published damage figure for it", s="Each event in the Balance section", ev=h["ev"])
            taken.append((x - 7, y - 7, x + 7, y + 7))
            marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="none" stroke="{COST_COL["hit"]}" stroke-width="1.4" stroke-dasharray="3 2" data-mk="cost_hit"{j}>'
                         f'<title>{html.escape(h["place"])}: struck, cost to the side hit not priced</title></circle>')
            continue
        rr = 5 + 26 * (h["high"] / top) ** .5
        what = ", ".join(f"{k} ({v})" for k, v in h["items"].most_common(4)) + (f"; struck by {struck}" if struck else "")
        j = mark_data(k="Spent attacking" if kind == "attack" else "Cost where it hit", h=h["place"] + ("" if h["exact"] else " (country, not exact)"),
                      n=f"{bal_money(h['low'])} to {bal_money(h['high'])}, {h['n']} priced", x=what, s="Priced from the price list; each event in the Balance section", ev=h["ev"])
        taken.append((x - rr, y - rr, x + rr, y + rr))
        marks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rr:.1f}" fill="{COST_COL[kind]}" fill-opacity=".32" stroke="{COST_COL[kind]}" stroke-opacity=".7" '
                     f'stroke-width="1" data-mk="cost_{kind}"{j}><title>{html.escape(h["place"])}: {bal_money(h["low"])} to {bal_money(h["high"])}</title></circle>')
    # Each side's total as a currency badge in the clearest part of its country, and the damage published for it.
    dmg = defaultdict(float)
    for d in T.get("damage") or []:
        dmg[d["side"]] += d["usd_m"]
    sides = {S["side"]: S for S in T.get("sides") or [] if S["side"]}
    names = list(sides) + [k for k in dmg if k not in sides]
    names.sort(key=lambda n_: -max(sides[n_]["high"] if n_ in sides else 0, dmg.get(n_, 0)))
    for name in names:
        S = sides.get(name)
        v = max(S["high"] if S else 0, dmg.get(name, 0))
        txt = bal_short(v)
        bw, bh = 15 + 6.2 * len(txt) + 5, 15
        spot = cost_badge_spot(name, bw, bh, taken, proj, size)
        if not spot:
            continue
        x, y = spot
        taken.append((x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2))
        line1 = f"{name}: {bal_money(S['low'])} to {bal_money(S['high'])}" if S else name
        line2 = f"damage {bal_money(dmg[name])} (published)" if dmg.get(name) else ""
        j = mark_data(k="Cost so far", h=name, n="; ".join(x_ for x_ in [f"{bal_money(S['low'])} to {bal_money(S['high'])} lost and spent" if S else "",
                                                                         f"damage {bal_money(dmg[name])}, as published" if dmg.get(name) else ""] if x_),
                      x=", ".join(f"{ {'platform': 'lost', 'attack': 'attacking', 'defence': 'defending'}[r]} {bal_money(v_[1])}" for r, v_ in (S["by"] if S else {}).items()),
                      s="Estimates from the price list and published assessments; sources in the Balance section")
        # Not stacked with other marks (maps.js leaves data-balpop out): it is placed clear of every mark on the map,
        # and stacking it away would hide the figure. A tap opens the country's Balance tab, not a card. The inner
        # group is class stk, so the badge keeps a readable size at any zoom, like a stack icon.
        marks.append(f'<g class="cbadge" data-mk="cost_total" data-balpop="{html.escape(COST_PLACE.get(name, name), quote=True)}"{j}>'
                     f'<title>{html.escape(line1)}{"; " + html.escape(line2) if line2 else ""}</title>'
                     f'<g class="stk" style="transform-origin:{x:.1f}px {y:.1f}px">'
                     f'<rect x="{x - bw / 2:.1f}" y="{y - bh / 2:.1f}" width="{bw:.1f}" height="{bh}" rx="{bh / 2}" fill="#fff" stroke="#17202C" stroke-width="1.2"/>'
                     f'<circle cx="{x - bw / 2 + 7.5:.1f}" cy="{y:.1f}" r="5.6" fill="#17202C"/>'
                     f'<text class="stkn" x="{x - bw / 2 + 7.5:.1f}" y="{y + 3.2:.1f}" text-anchor="middle" style="font:700 9px system-ui,sans-serif;fill:#fff">$</text>'
                     f'<text class="stkn" x="{x - bw / 2 + 15 + (bw - 20) / 2:.1f}" y="{y + 3.6:.1f}" text-anchor="middle" style="font:700 10px system-ui,sans-serif;fill:#17202C">{html.escape(txt[1:])}</text>'
                     '</g></g>')
    if not marks:
        return "", []
    leg = [map_swatch(COST_COL["attack"], "Spent attacking (where launched)", key="cost_attack"), map_swatch(COST_COL["hit"], "Cost where it hit (lost, defending)", key="cost_hit"),
           map_swatch("#17202C", "Each side's cost so far" + (f", priced since {datetime.fromtimestamp(T['since'], TZ).strftime('%d %b %Y')}" if T.get("since") else ""), shape="sq", key="cost_total")]
    return map_layer("costs", marks), leg


# ================================================================ war costs: procurement and the running log
# DSCA's notifications to Congress of proposed arms sales, as the Federal Register publishes them (the official text:
# buyer, total estimated value, funding, what, the date Congress was told), and the Department's announcements that
# name a country with an amount. With the priced events, published damage and Oryx's losses they make each theater's
# and command's running log, newest first, every entry with its link.
FR_API = ("https://www.federalregister.gov/api/v1/documents.json?per_page=100&order=newest&conditions%5Bterm%5D=%22Arms+Sales+Notification%22"
          "&conditions%5Bagencies%5D%5B%5D=defense-department&conditions%5Bpublication_date%5D%5Bgte%5D={}&fields%5B%5D=document_number"
          "&fields%5B%5D=publication_date&fields%5B%5D=html_url&fields%5B%5D=raw_text_url&page={}")
DOD_RELEASES = "https://www.war.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=9&Site=945&max=50"
PROC_FIRST_DAYS = 730
FR_NOTICE_MB = 0.009
PROC_BUYER = {"Taipei Economic and Cultural Representative Office in the United States": "Taiwan", "NATO Support and Procurement Agency": "NATO"}


def proc_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS proc(id TEXT PRIMARY KEY, delivered TEXT, published TEXT, buyer TEXT, buyer_name TEXT, what TEXT, usd REAL, "
              "mde REAL, funding TEXT, section TEXT, transmittal TEXT, url TEXT, text_url TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS annc(id TEXT PRIMARY KEY, ts REAL, title TEXT, text TEXT, usd REAL, countries TEXT, url TEXT, src TEXT)")
    return c


def _usd_m(txt):
    m = re.search(r"\$\s*([\d.,]+)\s*(million|billion)", txt or "", re.I)
    if not m:
        return 0.0 if re.fullmatch(r"\$\s*0", (txt or "").strip()) else None    # "$ 0": no major defense equipment
    v = float(m.group(1).replace(",", ""))
    return v * 1000 if m.group(2).lower() == "billion" else v


def proc_read(text, doc):
    """One arms sale notification's text to its record, or None when it is no sale with a buyer."""
    t = html.unescape(re.sub(r"<[^>]+>", "", text or ""))
    flat = re.sub(r"\s+", " ", t)
    m = re.search(r"Prospective Purchaser:\s*(.+?)\s*\(ii\)", flat)
    if not m:
        return None
    raw = m.group(1).strip()
    name = PROC_BUYER.get(raw) or re.sub(r"^(?:the\s+)?(?:Government|Kingdom|Republic|State|Sultanate|Emirate|Commonwealth|Principality)\s+of\s+(?:the\s+)?", "", raw).strip()
    buyer, _ = bal_country(name)
    total = re.search(r"TOTAL\s*\.{2,}\s*(\$\s*[\d.,]+\s*(?:million|billion))", t, re.I)
    mde = re.search(r"Major Defense Equipment\s*\*?\s*\.{2,}\s*(\$\s*[\d.,]+(?:\s*(?:million|billion))?)", t, re.I)
    fund = re.search(r"Funding Source:\s*([^\n(]+)", t)
    deliv = re.search(r"Date Report Delivered to Congress:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", flat)
    sect = re.search(r"Section 36\(b\)\(\d\)(?:\(\w\))?", flat)
    tn = re.search(r"Transmittal No\. ([\w-]+)", flat)
    title = re.search(r"POLICY JUSTIFICATION\s+(.+?)--(.+?)\s{2,}", t)
    what = title.group(2).strip() if title else ""
    if not what:
        d = re.search(r"Major Defense Equipment \(MDE\):\s*(.+?)(?:Non-MDE|\(iv\))", flat)
        what = (d.group(1).strip() if d else "")[:200]
    try:
        dv = datetime.strptime(deliv.group(1), "%B %d, %Y").strftime("%Y-%m-%d") if deliv else ""
    except ValueError:
        dv = ""
    return {"id": doc["document_number"], "delivered": dv, "published": doc["publication_date"], "buyer": buyer, "buyer_name": raw,
            "what": re.sub(r"\s+", " ", what)[:200], "usd": _usd_m(total.group(1)) if total else None, "mde": _usd_m(mde.group(1)) if mde else None,
            "funding": (fund.group(1).strip() if fund else "")[:80], "section": sect.group(0) if sect else "", "transmittal": tn.group(1) if tn else "",
            "url": doc["html_url"], "text_url": doc["raw_text_url"]}


def proc_refresh(meta):
    """Read the arms sale notifications published since the last read (two years back the first time)."""
    since = (meta.get("proc") or {}).get("to") or datetime.fromtimestamp(time.time() - PROC_FIRST_DAYS * 86400, TZ).strftime("%Y-%m-%d")
    c = proc_db()
    have = {r[0] for r in c.execute("SELECT id FROM proc")}
    docs, page = [], 1
    while page <= 10:
        _, t = fetch(FR_API.format(since, page))
        d = json.loads(t)
        docs += d.get("results") or []
        if page >= (d.get("total_pages") or 1):
            break
        page += 1
    # Each notice is kept as it is read, and one that is not a notification is remembered too, so a fill stopped part
    # way goes on where it stopped. Three are read at a time.
    seen = set(kv_get("proc_seen") or [])
    todo = [d_ for d_ in docs if d_["document_number"] not in have and d_["document_number"] not in seen and d_.get("raw_text_url")]
    stop = STOP_CHECKS.get(threading.get_ident())
    keys = ("id", "delivered", "published", "buyer", "buyer_name", "what", "usd", "mde", "funding", "section", "transmittal", "url", "text_url")

    def one(doc):
        _WHO.kind = "app"
        if stop:
            STOP_CHECKS[threading.get_ident()] = stop
        try:
            _, text = fetch(doc["raw_text_url"])
            return doc, proc_read(text, doc)
        finally:
            if stop:
                STOP_CHECKS.pop(threading.get_ident(), None)
    done, n_rows = 0, 0
    for i in range(0, len(todo), 12):
        batch = todo[i:i + 12]
        with ThreadPoolExecutor(3) as ex:
            got = list(ex.map(one, batch))
        rows = [r for _, r in got if r]
        if rows:
            with c:
                c.executemany(f"INSERT OR REPLACE INTO proc VALUES({','.join('?' * 13)})", [tuple(r[k] for k in keys) for r in rows])
        seen |= {d_["document_number"] for d_, r in got if not r}
        kv_set("proc_seen", sorted(seen)[-3000:])
        done += len(batch)
        n_rows += len(rows)
        bal_step("Arms sale notifications to Congress", done, len(todo))
    rows = [None] * n_rows
    newest = max([d_["publication_date"] for d_ in docs] or [since])
    meta["proc"] = {"to": newest, "read": time.time(), "n": c.execute("SELECT COUNT(*) FROM proc").fetchone()[0],
                    "from": (meta.get("proc") or {}).get("from") or since}
    return len(rows)


def annc_refresh():
    """The Department's news releases that name a country with an amount (aid, sales, contracts for a buyer abroad)."""
    _, t = fetch(DOD_RELEASES)
    known = {c for x in load_theaters() for c in x.get("countries") or []} | {c for x in commands_all() for c in x.get("countries") or []}
    rows = []
    for it in re.findall(r"<item>(.*?)</item>", t, re.S):
        g = lambda k: html.unescape((re.search(r"<" + k + r">(.*?)</" + k + ">", it, re.S) or [0, ""])[1]).strip()
        title, link = g("title"), g("link")
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(g("description"))))
        usd = _usd_m(title + " " + text)
        ctys = sorted(c for c in known if re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", title + " " + text))
        if not usd or not ctys or not link:
            continue
        try:
            ts = datetime.strptime(g("pubDate")[:25].strip(), "%a, %d %b %Y %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            ts = time.time()
        rows.append((hashlib.sha1(link.encode()).hexdigest()[:16], ts, title[:300], text[:600], usd, json.dumps(ctys), link, "Department of War news release"))
    if rows:
        with proc_db() as c:
            c.executemany("INSERT OR REPLACE INTO annc VALUES(?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def bal_log(kind, key, limit=400):
    """A theater's or command's running log of money: priced events, published damage, Oryx's losses priced, arms sale
    notifications and announcements for its countries, newest first, each with its date, kind, country, amount and links."""
    name, countries = bal_scope_countries(kind, key)
    tids = [key] if kind == "theater" else [t["id"] for t in com_theaters(key)]
    T = cost_totals(tids, key if kind == "command" else None)
    out = []
    role = {"platform": "Lost", "attack": "Spent attacking", "defence": "Spent defending"}
    oryx = defaultdict(lambda: [0.0, 0.0, 0, 0.0])
    for e in T["events"]:
        if e["how"] == "oryx":
            o = oryx[e["side"]]
            o[0] += e["usd"][0]
            o[1] += e["usd"][1]
            o[2] += e["n"][0]
            o[3] = max(o[3], e["ts"])
            continue
        lo_n, hi_n = e["n"]
        count = f"{lo_n:,.0f}" if lo_n == hi_n else f"{lo_n:,.0f} to {hi_n:,.0f}"
        out.append({"ts": e["ts"], "kind": role[e["role"]], "country": e["side"], "usd": e["usd"],
                    "text": f"{count} × {e['item']}: {e['headline']}",
                    "note": f"{e['how']}, price {e['price']['basis']} {e['price']['year']}", "links": [{"name": "Report", "url": u} for u in e["urls"][:3]]
                    + [{"name": s_["name"].split(",")[0], "url": s_["url"]} for s_ in e["price"]["sources"][:2]], "event": e["event"]})
    for side, (lo, hi, n_, ts) in oryx.items():
        meta = (bal_meta().get("oryx") or {}).get(side) or {}
        out.append({"ts": ts, "kind": "Lost", "country": side, "usd": [round(lo, 1), round(hi, 1)], "text": f"{n_:,.0f} losses on Oryx priced by type, to date",
                    "note": "photo-confirmed, priced where the type is on the price list", "links": [{"name": "Oryx", "url": meta.get("url") or ORYX.get(side, "")}], "event": ""})
    for d in T.get("damage") or []:
        try:
            ts = datetime.strptime(d["published"], "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
        except ValueError:
            ts = 0
        out.append({"ts": ts, "kind": "Damage", "country": d["side"], "usd": [d["usd_m"], d["usd_m"]], "text": f"{d['what']}, {d['period']}",
                    "note": f"{d['by']}, as published", "links": d["sources"], "event": ""})
    if countries:
        q = ",".join("?" * len(countries))
        for (pid, dv, pub, buyer, bname, what, usd, mde, fund, sect, tn, url, turl) in proc_db().execute(
                f"SELECT * FROM proc WHERE buyer IN ({q}) ORDER BY COALESCE(NULLIF(delivered, ''), published) DESC", list(countries)):
            try:
                ts = datetime.strptime(dv or pub, "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
            except ValueError:
                ts = 0
            out.append({"ts": ts, "kind": "Arms sale proposed", "country": buyer, "usd": [usd, usd] if usd else None,
                        "text": f"{what or 'Arms sale'} ({bname})", "note": ", ".join(x for x in [f"Congress told {dv}" if dv else "", f"funding: {fund}" if fund else "",
                                                                                                 f"major equipment {bal_money(mde)}" if mde else "", f"transmittal {tn}" if tn else "", sect] if x),
                        "links": [{"name": "Federal Register", "url": url}, {"name": "Text", "url": turl}], "event": ""})
        for (c_, fy, st, v, nm) in aid_db().execute(f"SELECT country, fy, stage, usd, name FROM aid_fa WHERE country IN ({q}) AND stage IN ('obligated', 'disbursed') AND fy >= ?",
                                                    list(countries) + [datetime.now(TZ).year - 5]):
            if v:
                out.append({"ts": datetime(fy, 9, 30, tzinfo=TZ).timestamp(), "kind": f"U.S. aid {st}", "country": c_, "usd": [v, v], "text": f"Fiscal year {fy}",
                            "note": "ForeignAssistance.gov, current dollars", "links": [{"name": "ForeignAssistance.gov", "url": FA_PAGE}, {"name": "Its file", "url": FA_FILE}], "event": ""})
        for (aid, ts, title, text, usd, ctys, url, src) in proc_db().execute("SELECT * FROM annc ORDER BY ts DESC"):
            hit = [c for c in json.loads(ctys or "[]") if c in countries]
            if hit:
                out.append({"ts": ts, "kind": "Announced", "country": ", ".join(hit), "usd": [usd, usd], "text": title, "note": src,
                            "links": [{"name": "Release", "url": url}], "event": ""})
    out.sort(key=lambda r: -(r["ts"] or 0))
    return {"name": name, "entries": out[:limit], "n": len(out), "kinds": sorted({r["kind"] for r in out}), "countries": sorted({r["country"] for r in out if r["country"]})}


# ================================================================ war costs: aid promised against given
# U.S. aid to every country by stage, from ForeignAssistance.gov's country file (requested in the President's budget,
# appropriated and planned, obligated, disbursed, by fiscal year), and every donor's aid to Ukraine, committed against
# allocated, by kind, from the Kiel Institute's Ukraine Support Tracker, with the U.S. acts it counts and their laws.
FA_FILE = "https://s3.amazonaws.com/files.explorer.devtechlab.com/us_foreign_aid_country.csv"
FA_PAGE = "https://foreignassistance.gov/"
FA_MB, FA_EVERY = 2.5, 90 * 86400
FA_STAGES = {"President's Budget Requests": "requested", "Appropriated and Planned": "appropriated", "Obligations": "obligated", "Disbursements": "disbursed"}
FA_STAGE_WORD = {"requested": "Requested", "appropriated": "Appropriated", "obligated": "Obligated", "disbursed": "Disbursed"}
FA_ALIAS = {"Burma (Myanmar)": "Myanmar", "Congo (Kinshasa)": "DR Congo", "Congo (Brazzaville)": "Republic of the Congo", "West Bank and Gaza": "Palestinian Territories",
            "Korea, South": "South Korea", "Korea, North": "North Korea", "Cote d'Ivoire": "Ivory Coast", "China (P.R.C.)": "China",
            "Korea, Republic of": "South Korea", "Korea, Democratic Republic of": "North Korea", "Democratic Republic of the Congo": "DR Congo",
            "China (Hong Kong, S.A.R., P.R.C.)": "Hong Kong", "China (Macau, S.A.R., P.R.C.)": "Macao"}


def bal_name(name):
    """A country as Piquet spells it, or the name as given when it is no country Piquet knows (the EU, a region)."""
    c = bal_country(name)[0]
    return name if not c or (c.lower() == name.lower() and c != name) else c
KIEL_PAGE = "https://www.ifw-kiel.de/topics/war-against-ukraine/ukraine-support-tracker/"
KIEL_PAGE_MB, KIEL_MB = 0.17, 13.5
KIEL_KINDS = (("financial", "E", "I"), ("humanitarian", "F", "J"), ("military", "G", "K"))


def aid_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS aid_fa(country TEXT, fy INT, stage TEXT, usd REAL, name TEXT, PRIMARY KEY(country, fy, stage))")
    c.execute("CREATE TABLE IF NOT EXISTS aid_kiel(donor TEXT, kind TEXT, committed REAL, allocated REAL, donor_name TEXT, PRIMARY KEY(donor, kind))")
    return c


def fa_read(text):
    """ForeignAssistance.gov's country file to [(country, fiscal year, stage, current US$ millions, its own name)]."""
    out = []
    for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        st = FA_STAGES.get(r.get("Transaction Type Name") or "")
        name = r.get("Country Name") or ""
        if not st or not name or not (r.get("Fiscal Year") or "").isdigit():
            continue
        country = FA_ALIAS.get(name) or bal_name(name)
        v = _num(r.get("current_amount"))
        if country and v is not None:
            out.append((country, int(r["Fiscal Year"]), st, round(v / 1e6, 3), name))
    return out


def kiel_read(raw):
    """Kiel's workbook to (donors [(donor, kind, committed, allocated, its name)] in US$ millions, U.S. acts [{name, total, sources}])."""
    donors, acts = [], []
    for r in xlsx_rows(raw, "Country Summary ($)"):
        name = (r.get("B") or "").strip()
        if not name or name == "Country" or name.lower().startswith("total") or _num(r.get("H")) is None:
            continue
        donor = bal_name(name)
        for kind, a_col, c_col in KIEL_KINDS:
            a_, c_ = _num(r.get(a_col)), _num(r.get(c_col))
            if a_ is not None or c_ is not None:
                donors.append((donor, kind, round((c_ or 0) * 1000, 1), round((a_ or 0) * 1000, 1), name))
    cur = None
    for r in xlsx_rows(raw, "Summary of US acts"):
        b_, c_ = (r.get("B") or "").strip(), (r.get("C") or "").strip()
        if re.search(r"\bAct\b|Authority|Initiative", b_) and not b_.startswith(("This sheet", "What we count", "Source")) and len(b_) < 200 and not c_:
            cur = {"name": b_, "total": None, "sources": []}
            acts.append(cur)
        elif cur and b_.startswith("Total committed value"):
            cur["total"] = _usd_m(b_.replace("billion USD", "billion").replace(":", " $"))
        elif cur and (c_.startswith("http") or b_ == "Source:" and c_.startswith("http")):
            cur["sources"].append(c_)
    acts = [a for a in acts if a["total"] is not None]
    return donors, acts


def aid_refresh(meta):
    """ForeignAssistance.gov's country file every three months; Kiel's workbook when it publishes a new release."""
    now = time.time()
    if now - ((meta.get("fa") or {}).get("read") or 0) > FA_EVERY:
        _, raw, _ = fetch_bytes(FA_FILE, limit=12_000_000, timeout=120)
        rows = fa_read(raw.decode("utf-8", "replace"))
        if not rows:
            raise ValueError("Nothing could be read from ForeignAssistance.gov's country file")
        with aid_db() as c:
            c.execute("DELETE FROM aid_fa")
            c.executemany("INSERT OR REPLACE INTO aid_fa VALUES(?,?,?,?,?)", rows)
        bal_keep("aid-us.csv", raw)
        meta["fa"] = {"read": now, "rows": len(rows), "last_fy": max(r[1] for r in rows)}
    _, page = fetch(KIEL_PAGE)
    m = re.search(r'href="([^"]*Ukraine_Support_Tracker[^"]*\.xlsx)"', page)
    if not m:
        raise ValueError("Kiel's page no longer links its tracker the way Piquet reads it")
    url = urljoin(KIEL_PAGE, html.unescape(m.group(1)))
    if url != (meta.get("kiel") or {}).get("url"):
        _, raw, _ = fetch_bytes(url, limit=40_000_000, timeout=180)
        donors, acts = kiel_read(raw)
        if not donors:
            raise ValueError("Nothing could be read from Kiel's tracker")
        with aid_db() as c:
            c.execute("DELETE FROM aid_kiel")
            c.executemany("INSERT OR REPLACE INTO aid_kiel VALUES(?,?,?,?,?)", donors)
        bal_keep("aid-kiel.xlsx", raw)
        rel = re.search(r"Release_(\d+)", url)
        meta["kiel"] = {"url": url, "read": now, "release": rel.group(1) if rel else "", "acts": acts, "n": len(donors)}
    meta.setdefault("kiel", {})["checked"] = now


def fa_proof(country, name, fy, stage):
    return {"url": FA_PAGE, "how": f"ForeignAssistance.gov country file: {name or country}, fiscal year {fy}, {FA_STAGE_WORD[stage].lower()}", "copy": "aid-us.csv"}


def aid_us(country, years=5):
    """U.S. aid to a country by stage over its last years: [{fy, requested, appropriated, obligated, disbursed}] (US$ m,
    each with its proof), newest first, and the totals over them with what was obligated and not yet disbursed."""
    rows = list(aid_db().execute("SELECT fy, stage, usd, name FROM aid_fa WHERE country=? ORDER BY fy DESC", (country,)))
    if not rows:
        return None
    fys = sorted({r[0] for r in rows}, reverse=True)[:years]
    by = {fy: {"fy": fy} for fy in fys}
    for fy, st, v, name in rows:
        if fy in by:
            by[fy][st] = {"usd": v, "proof": fa_proof(country, name, fy, st)}
    tot = {st: round(sum((by[fy].get(st) or {}).get("usd") or 0 for fy in fys), 1) for st in FA_STAGE_WORD}
    return {"years": [by[fy] for fy in fys], "totals": tot, "from": fys[-1], "to": fys[0],
            "undisbursed": round(max(0.0, tot["obligated"] - tot["disbursed"]), 1)}


def aid_kiel_view(recipient="Ukraine", limit=20):
    """Every donor's aid to Ukraine, committed against allocated, by kind, largest commitment first, with Kiel's release."""
    if recipient != "Ukraine":
        return None
    m = bal_meta().get("kiel") or {}
    by = defaultdict(lambda: {"committed": 0.0, "allocated": 0.0, "kinds": {}})
    for donor, kind, com, alloc, name in aid_db().execute("SELECT * FROM aid_kiel"):
        D = by[donor]
        D["committed"] += com
        D["allocated"] += alloc
        D["kinds"][kind] = [com, alloc]
        D["name"] = name
    if not by:
        return None
    rows = sorted(({"donor": k, **v, "gap": round(max(0.0, v["committed"] - v["allocated"]), 1),
                    "proof": {"url": KIEL_PAGE, "how": f'Kiel Ukraine Support Tracker release {m.get("release", "")}, sheet "Country Summary ($)", row "{v.get("name", k)}"',
                              "copy": "aid-kiel.xlsx"}} for k, v in by.items()), key=lambda r: -r["committed"])
    return {"release": m.get("release", ""), "donors": rows[:limit], "n": len(rows), "acts": m.get("acts") or [],
            "total": {"committed": round(sum(r["committed"] for r in rows), 1), "allocated": round(sum(r["allocated"] for r in rows), 1)}}


def bal_sources():
    """Where the figures come from, with the date each was read, for the line under a Balance section."""
    m = bal_meta()
    out = []
    if (m.get("milex") or {}).get("read"):
        out.append({"name": "SIPRI Military Expenditure Database", "url": MILEX_PAGE, "read": m["milex"]["read"], "note": f"to {m['milex'].get('last')}, constant {m['milex'].get('base')} US$",
                    "file": m["milex"].get("url"), "copies": ["milex.xlsx"]})
    if (m.get("deals") or {}).get("read"):
        out.append({"name": "SIPRI Arms Transfers Database", "url": AT_PAGE, "read": m["deals"]["read"], "note": f"deliveries {m['deals'].get('from')} to {m['deals'].get('to')}, TIV in millions",
                    "copies": sorted((m["deals"].get("files") or {}).keys())})
    for side, o in (m.get("oryx") or {}).items():
        out.append({"name": f"Oryx, {side}'s equipment losses", "url": o["url"], "read": o["read"], "note": f"{o.get('total', 0):,} confirmed", "copies": [o["copy"]]})
    if (m.get("nato") or {}).get("url"):
        nf = (nato_file().get("report") or {})
        out.append({"name": f"NATO, Defence Investment of NATO Countries ({m['nato']['year']})", "url": m["nato"]["url"], "read": m["nato"]["checked"],
                    "note": f"figures copied by hand, {nf['copied']}" if nf.get("file") == m["nato"]["url"].rsplit("/", 1)[-1] else "linked; not copied yet"})
    ar = afr_report()
    if ar:
        try:
            at = datetime.fromisoformat(ar.get("copied", "")).replace(tzinfo=TZ).timestamp()
        except ValueError:
            at = 0
        out.append({"name": ar["title"], "url": ar["url"], "read": at, "note": f"figures copied by hand {ar.get('copied', '')}, each with its page; "
                    f"archive copy of {ar.get('archived', '')}; {ar.get('note', '')}", "archive": ar.get("archive", "")})
    if (m.get("cow") or {}).get("read"):
        out.append({"name": "Correlates of War, National Material Capabilities v7", "url": COW_PAGE, "read": m["cow"]["read"], "note": f"to {m['cow'].get('last')}; {COW_CITE}", "copies": ["nmc7.zip"]})
    if (m.get("fas") or {}).get("read"):
        out.append({"name": "FAS, Status of World Nuclear Forces", "url": FAS_PAGE, "read": m["fas"]["read"], "note": "estimates with significant uncertainty", "copies": ["fas-nuclear.html"]})
    if (m.get("gfp") or {}).get("checked"):
        out.append({"name": "Global Firepower (analyst estimates)", "url": GFP_LIST, "read": m["gfp"]["checked"], "note": "copied for personal use; ranked below official counts"})
    if (m.get("csis") or {}).get("read"):
        out.append({"name": "CSIS Missile Threat (missile specs)", "url": CSIS_LIST, "read": m["csis"]["read"], "note": f"{m['csis'].get('n', 0)} missiles", "copies": ["csis-missiles.json"]})
    if (m.get("fa") or {}).get("read"):
        out.append({"name": "ForeignAssistance.gov, U.S. aid by country", "url": FA_PAGE, "read": m["fa"]["read"], "note": f"to fiscal year {m['fa'].get('last_fy')}", "file": FA_FILE, "copies": ["aid-us.csv"]})
    if (m.get("kiel") or {}).get("read"):
        out.append({"name": f"Kiel Institute, Ukraine Support Tracker (release {m['kiel'].get('release')})", "url": KIEL_PAGE, "read": m["kiel"]["read"], "note": "committed and allocated, by donor",
                    "file": m["kiel"].get("url"), "copies": ["aid-kiel.xlsx"]})
    if m.get("un"):
        out.append({"name": "UN Register of Conventional Arms", "url": UN_SITE, "read": max(x["read"] for x in m["un"].values()), "note": f"read for {', '.join(sorted(m['un']))}",
                    "copies": [f"un-{x['slug']}.json" for x in m["un"].values()]})
    for k, w in (m.get("wb") or {}).items():
        out.append({"name": f"World Bank, {BAL_MEASURES[k].lower()} (IISS)", "url": WB_PAGE.format(w["indicator"]), "read": w["read"], "note": f"to {w.get('last')}",
                    "file": WB_BULK.format(w["indicator"]), "copies": [f"{k}.zip"]})
    return out


# ================================================================ counts: the War Room's Counts page
# One country laid out like a Military Balance entry (personnel, land, artillery, air defence, air, sea, missiles,
# spending), or a theater's countries side by side. Every figure carries its numbered sources: the one it is taken
# from first (role "count"), then everything else that bears on it (another count, imports delivered, deliveries,
# losses, arms given away), so the page can show [1][2] and a bibliography for that figure alone. The count shown
# is a holdings table copied by hand, else the country's own report to the UN; imports delivered are never shown as
# a count.

CNT_CATS = (
    ("Land", "tanks", "Main battle tanks", {"hold": ["tanks"], "un": "bt", "sipri": "tanks", "oryx": ("tanks",), "given": ("tanks",)}),
    ("Land", "ifv", "Infantry fighting vehicles", {"hold": ["ifv"], "oryx": ("infantry fighting",), "given": ("infantry fighting",)}),
    ("Land", "acv", "Armoured combat vehicles", {"un": "acv", "sipri": "armoured vehicles", "oryx": ("armoured fighting", "armoured personnel", "infantry mobility"),
                                                 "given": ("armoured personnel", "infantry mobility")}),
    ("Artillery", "mrl", "Multiple rocket launchers", {"hold": ["mrl"], "oryx": ("multiple rocket",), "given": ("multiple rocket",)}),
    ("Artillery", "arty", "Large-calibre artillery", {"un": "lcas", "sipri": "artillery", "oryx": ("towed artillery", "self-propelled artillery"),
                                                      "given": ("self-propelled artillery", "towed artillery")}),
    ("Air defence", "sam", "Surface-to-air missile systems", {"hold": ["sam"], "sipri": "air defence", "oryx": ("surface-to-air",), "given": ("surface-to-air",)}),
    ("Air defence", "spaa", "Self-propelled air defence", {"hold": ["spaa"], "oryx": ("self-propelled anti-aircraft",), "given": ("self-propelled anti-aircraft",)}),
    ("Air", "cbt", "Combat aircraft", {"hold": ["ftr", "fga"], "un": "ca_gen", "sipri": "combat aircraft", "oryx": ("aircraft",), "given": ("fighter",)}),
    ("Air", "helo", "Attack helicopters", {"un": "ah_gen", "sipri": "helicopters", "oryx": ("helicopters",), "given": ("attack helicopters", "helicopters")}),
    ("Air", "uav", "Drones", {"sipri": "drones", "oryx": ("unmanned", "reconnaissance unmanned"), "given": ("unmanned", "reconnaissance", "loitering")}),
    ("Sea", "ws", "Warships", {"un": "ws", "sipri": "warships", "oryx": ("naval",), "given": ("naval", "ships")}),
    ("Missiles", "mml", "Missiles and launchers", {"un": "mml_gen", "sipri": "missiles and munitions", "given": ("air-to-air", "anti-ship", "cruise", "ballistic")}),
)


def cnt_cat_is(cat, words):
    """Oryx's categories are matched by how their names start ("Tanks", not "Anti-Tank Weapons")."""
    return any(cat.lower().startswith(w) for w in words)


CNT_GROUPS = ("Personnel", "Land", "Artillery", "Air defence", "Air", "Sea", "Missiles", "Nuclear", "Spending", "Finances", "Procurement", "Retirements", "Activity", "Strikes", "Conflict", "Analyst estimates")
# The columns of a theater's side-by-side table.
CNT_SIDE = ("personnel", "tanks", "ifv", "acv", "mrl", "arty", "sam", "cbt", "helo", "ws")


def cnt_cite(publisher, title, url, role="count", says="", where="", date="", copy="", archive="", archived="", archived_days=None, kind="", pic=""):
    return {"publisher": publisher, "title": title, "url": url, "role": role, "says": says, "where": where, "date": str(date or ""),
            "copy": copy, "archive": archive, "archived": archived, "archived_days": archived_days, "kind": kind, "pic": pic}


def cnt_given_cite(country, g):
    """An Oryx donation entry: the list page is the source; the entry's own picture or post rides along."""
    copy = ((bal_meta().get("oryx_aid") or {}).get(country) or {}).get("copy", "")
    return cnt_cite("Oryx", f"Oryx, {country}'s arms delivered or pledged to Ukraine (a lower bound)", ORYX_AID[country], "given away",
                    f"{g['count_text']} {g['type']}".strip() + f" [{g['when']}]" + (f" ({g['how']})" if g["how"] != "given" else ""),
                    f'heading "{g["category"]}"', "", copy, kind="analysts", pic=g["link"])


def cnt_from_proof(publisher, proof, role, says, date=""):
    """A cite from one of the balance's proofs ({url, how, copy})."""
    p = proof or {}
    return cnt_cite(publisher, p.get("how", ""), p.get("url", ""), role, says, "", date, p.get("copy", ""), p.get("archive", ""),
                    p.get("archived", ""), p.get("archived_days"))


def cnt_hold_cite(c, role="count"):
    """A holdings cite (hold_cite) in the counts' shape."""
    via = f", via {c['via']} ({c['via_title']})" if c.get("via") else ""
    title = c["title"][len(c["publisher"]) + 2:] if c["title"].startswith(c["publisher"] + ", ") else c["title"]
    out = cnt_cite(c["publisher"], title + via, c["url"], c.get("role") if c.get("role") != "count" else role, c.get("says", ""), c.get("where", ""), c.get("published", ""),
                   archive=c.get("archive", ""), archived=c.get("archived", ""), archived_days=c.get("archived_days"), kind=c.get("kind") or "academic")
    if c.get("tier"):
        out["tier"] = FORCES_TIER_WORDS.get(c["tier"], c["tier"])        # a forces.json figure's rank: official, government estimate...
    return out


def cnt_dlv_cites(c, role=None):
    return cnt_cite(c["publisher"], c["title"], c["url"], role or c.get("role") or "delivery", c.get("says", "") + (f" ({c['en']})" if c.get("en") else ""), "",
                    c.get("date") or c.get("published", ""), "", c.get("archive", ""), c.get("archived", ""), c.get("archived_days"), c.get("kind", ""))


def cnt_number(cites):
    """Number the sources of a figure, one number per distinct source (address and where to look), in order."""
    seen, out = {}, []
    for c in cites:
        k = (c["url"], c["where"], c["title"], c["says"])
        if k not in seen:
            seen[k] = len(out) + 1
            out.append(dict(c, n=seen[k]))
    return out


def cnt_text(v, q=""):
    return "–" if v is None else (f"{q} " if q else "") + f"{v:,.0f}"


def cnt_received(country, kind, upto):
    """Imports delivered since SIPRI's first year, of one kind: (count, first year) or (0, None)."""
    r = bal_db().execute("SELECT SUM(v.n), MIN(v.year) FROM bal_deliv v JOIN bal_deal d ON d.id=v.deal WHERE d.recipient=? AND d.kind=? AND v.year<=?",
                         (country, kind, upto or 9999)).fetchone()
    return (r[0] or 0, r[1])


def cnt_category(country, spec, upto=None):
    """One category of a country: its count (holdings, else its UN report), its types, and every source bearing on it."""
    group, key, label, src = spec
    main, other, types, how, year, q = [], [], [], [], None, ""
    value = None
    hk = [h for h in src.get("hold") or []]
    figs = [(h, hold_figure(country, h, upto)) for h in hk]
    figs = [(h, f) for h, f in figs if f]
    if figs:
        value = sum(f["value"] for _, f in figs)
        year = max(f["year"] for _, f in figs)
        q = figs[0][1]["q"] if len(figs) == 1 else ""
        for h, f in figs:
            main += [cnt_hold_cite(c) for c in f["cites"]]
            # its types, each with its own source, what was given away and the deliveries that feed it
            for t in hold_tables(country):
                for r in t["rows"]:
                    if r.get("of") != h:
                        continue
                    kf = hold_figure(country, r["key"], f["year"])
                    if not kf or kf["year"] != f["year"]:
                        continue
                    tc = [cnt_hold_cite(c) for c in kf["cites"]]
                    notes = []
                    if r.get("given") and country in ORYX_AID:
                        for g in given_match(country, r["given"]):
                            notes.append(f"given to Ukraine: {g['count_text'] or 'some'} {g['type']} ({g['when']})")
                            tc.append(cnt_given_cite(country, g))
                    for p in dlv_programmes(country):
                        if p.get("holding") != r["key"]:
                            continue
                        st = dlv_status(p, upto)
                        notes.append(f"{p['label']}: {st['text']}")
                        tc += [cnt_dlv_cites(c) for c in st["cites"]]
                    types.append({"key": r["key"], "label": r["label"], "value": kf["value"], "text": kf["text"], "year": kf["year"], "notes": notes,
                                  "old": bool(kf.get("old")), "age": kf.get("age"),
                                  "cites": cnt_number(tc)})
        if len(figs) > 1:
            how.append(" + ".join(f"{f['label']} {f['text']}" for _, f in figs) + f", {figs[0][1]['cites'][0]['title']}")
        else:
            how.append(f"{figs[0][1]['label']}: {figs[0][1]['how']}")
    un = bal_latest(country, "un:" + src["un"], upto) if src.get("un") else None
    if un:
        c = cnt_from_proof("UN Register", un["proof"], "count" if value is None else "other count",
                           f"{un['value']:,.0f} {UN_KINDS[src['un']].lower()} reported held in {un['year']}", un["year"])
        c["kind"] = "official"
        if value is None:
            value, year = un["value"], un["year"]
            main.append(c)
            how.append(f"{country}'s own report to the UN Register for {un['year']} ({UN_KINDS[src['un']]})")
        else:
            other.append(c)
            how.append(f"its own UN report gives {un['value']:,.0f} for {un['year']} ({UN_KINDS[src['un']].lower()}, counted differently)")
    received = None
    if src.get("sipri"):
        n_, since = cnt_received(country, src["sipri"], upto)
        if n_:
            received = {"n": n_, "since": since}
            other.append(cnt_cite("SIPRI", f"SIPRI Arms Transfers Database, deliveries to {country}, {src['sipri']}", AT_PAGE, "imports delivered",
                                  f"{n_:,} {src['sipri']} delivered {since} to {upto or 'now'}: imports, not a count in service", "", since, bal_reg_copy(), kind="academic"))
    lost = None
    if country in ORYX and src.get("oryx"):
        ls = [L for L in bal_losses(country, limit=0) if cnt_cat_is(L["category"], src["oryx"])]
        if ls:
            lost = sum(L["n"] for L in ls)
            for L in ls:
                other.append(cnt_from_proof("Oryx", L["proof"], "lost", f"{L['n']:,} {L['category']} lost, each confirmed by a photo or video"))
            how.append(f"{lost:,} lost since February 2022 as Oryx confirms (a lower bound)")
    given = None
    if country in ORYX_AID and src.get("given"):
        gs = [g for g in bal_given(country) if cnt_cat_is(g["category"], src["given"])]
        if gs:
            given = gs[0]["cat_text"] or f"{len(gs)} type{'' if len(gs) == 1 else 's'}"
            for g in gs:
                other.append(cnt_given_cite(country, g))
            how.append(f"given to Ukraine since 2022: {given} as Oryx lists them (a lower bound)")
    if value is None and not other:
        return None
    if value is None:
        how.insert(0, "No open count of what is held")
    cites = cnt_number(main + other)
    old_ = [f for _, f in figs if f.get("old")] if figs else []
    return {"key": key, "group": group, "label": label, "value": value, "q": q, "text": cnt_text(value, q), "year": year,
            "old": bool(old_), "age": max((f["age"] for f in old_), default=None), "received": received, "lost": lost, "given": given, "types": types, "cites": cites, "n_main": len({c["n"] for c in cites if c["role"] == "count"}),
            "how": "; ".join(how)}


def cnt_personnel(country, upto=None):
    rows = []
    for h, label in (("personnel:active", "Active"), ("personnel:reserve", "Reserve"), ("personnel:paramilitary", "Paramilitary"), ("personnel:authorized", "Authorized")):
        f = hold_figure(country, h, upto)
        if f:
            types = [{"label": k["label"], "text": k["text"], "notes": [], "cites": cnt_number([cnt_hold_cite(c) for c in k["cites"][:1]])} for k in f.get("kids") or []]
            rows.append({"key": h.replace(":", "_"), "group": "Personnel", "label": f.get("label") if h in ("personnel:paramilitary", "personnel:authorized", "personnel:reserve") and f.get("forces") else label, "value": f["value"], "q": f["q"],
                         "text": f["text"], "year": f["year"], "as_of": f.get("as_of", ""), "tier": f.get("tier", ""),
                         "types": types, "cites": cnt_number([cnt_hold_cite(c) for c in f["cites"]]), "n_main": 1, "how": f["how"]})
    lo = (int(upto) if upto else datetime.now(TZ).year) - OLD_SERIES_YEARS     # older series figures are not current: left out
    wb = bal_latest(country, "personnel", upto)
    wb = wb if wb and int(wb["year"]) >= lo else None
    if wb:
        c = cnt_from_proof("World Bank", wb["proof"], "count", f"{wb['value']:,.0f} armed forces personnel in {wb['year']} (World Bank, from IISS)", wb["year"])
        c["kind"] = "official"
        nato = [r for r in bal_nato_rows(country, upto) if r["key"] == "nato:7"]
        cs = [c] + [cnt_from_proof("NATO", r["proof"], "other count", f"{r['text']} military personnel ({r['note']})") for r in nato]
        cow = bal_latest(country, "cow_milper", upto)
        if cow and int(cow["year"]) >= lo:
            cs.append(dict(cnt_from_proof("Correlates of War", cow["proof"], "other count", f"{cow['value']:,.0f} military personnel in {cow['year']} (COW NMC v7)", cow["year"]), kind="academic"))
        rows.append({"key": "personnel", "group": "Personnel", "label": "Armed forces personnel", "value": wb["value"], "q": "", "text": cnt_text(wb["value"]),
                     "year": wb["year"], "types": [], "cites": cnt_number(cs), "n_main": 1,
                     "how": "World Bank indicator MS.MIL.TOTL.P1 (IISS's figures, paramilitary included)" + (f"; NATO's own figure: {nato[0]['text']} ({nato[0]['note']})" if nato else "")})
    if not wb:
        cow = bal_latest(country, "cow_milper", upto)
        if cow and int(cow["year"]) >= lo:
            rows.append({"key": "personnel", "group": "Personnel", "label": "Military personnel", "value": cow["value"], "q": "", "text": cnt_text(cow["value"]),
                         "year": cow["year"], "types": [], "n_main": 1, "how": "Correlates of War, National Material Capabilities v7 (academic)",
                         "cites": cnt_number([dict(cnt_from_proof("Correlates of War", cow["proof"], "count", f"{cow['value']:,.0f} military personnel in {cow['year']}", cow["year"]), kind="academic")])})
    return rows


def cnt_nuclear(country, upto=None):
    """FAS's warhead estimates for a nuclear state, each with FAS's own warning of significant uncertainty."""
    rows = []
    for col in FAS_COLS:
        x = bal_latest(country, "fas_" + col, upto)
        if x:
            rows.append({"key": "fas_" + col, "group": "Nuclear", "label": FAS_LABELS[col], "value": x["value"], "q": "~" if col == "total" else "", "text": cnt_text(x["value"]),
                         "year": x["year"], "types": [], "n_main": 1, "how": "FAS, Status of World Nuclear Forces; FAS says its estimates come with significant uncertainty",
                         "cites": cnt_number([dict(cnt_from_proof("FAS", x["proof"], "count", f"{x['value']:,.0f} ({FAS_LABELS[col].lower()})", x["year"]), kind="analysts")])})
    return rows


# The Agency Financial Report's figures: money in the Finances group, the services' own counts of what they did in Activity.
AFR_ACTIVITY = ("navy_deploy", "navy_hours", "navy_days", "navy_new", "navy_build")


def cnt_afr(country, upto=None):
    """The United States' own financial report: each figure with the report's page (a link straight to it), and the
    dated archive copy, since the Department's site refuses automated reads."""
    if country != "United States":
        return []
    r = afr_report(upto)
    if not r:
        return []
    days = None
    try:
        days = (datetime.now(TZ).date() - datetime.fromisoformat(r["archived"]).date()).days
    except (KeyError, ValueError):
        pass
    money = lambda v: bal_money(v * 1000)    # the report's figures are in US$ billions

    def cite(page, where, says):
        return cnt_cite(r["publisher"], r["title"], f"{r['url']}#page={page}", "count", says, f"p. {page}, {where}", r.get("published", ""),
                        archive=f"{r.get('archive', '')}#page={page}" if r.get("archive") else "", archived=r.get("archived", ""), archived_days=days, kind="official")
    rows = []
    for f in r["figures"]:
        v, is_money = f["value"], f.get("unit") == "bn"
        text = (f.get("q", "") + " " if f.get("q") else "") + (money(v) if is_money else cnt_text(v))
        cites = [cite(f["page"], f["where"], f"{text} ({f['label'].lower()}, FY {r['fy']})")]
        if f.get("trend"):
            cites.append(cite(f.get("trend_page", f["page"]), f.get("trend_where", f["where"]),
                              "; ".join(f"FY {y}: {money(x) if is_money else cnt_text(x)}" for y, x in f["trend"])))
        types = [{"type": t, "count_text": money(x) if is_money else cnt_text(x), "text": "",
                  "cites": [dict(cite(f["page"], f["where"], f"{t}: {money(x) if is_money else cnt_text(x)}"), n=1)]} for t, x in f.get("types") or []]
        rows.append({"key": "afr_" + f["key"], "group": "Activity" if f["key"] in AFR_ACTIVITY else "Finances", "label": f["label"], "value": v, "q": "",
                     "text": text, "year": str(r["fy"]), "types": types, "n_main": 1, "trend": f.get("trend") or [],
                     "how": f"{r['title']}, page {f['page']} ({f['where']}). {r.get('note', '')}".strip(), "cites": cnt_number(cites)})
    return rows


def cnt_budget(country, upto=None):
    """The United States' budget request for a year, from the Department's own books: the request and investment
    totals and the Pacific Deterrence Initiative in Finances, each major weapon system and every P-1 line that buys a
    number of things in Procurement, the ships and aircraft it plans to retire in Retirements. Each figure links to
    its page (or spreadsheet row) and the dated archive copy."""
    if country != "United States":
        return []
    b = budget_latest(upto)
    if not b:
        return []
    fy, rows, note = b["fy"], [], b.get("note", "")
    bn = lambda v: bal_money(v * 1000)
    k = lambda v: bal_money(v / 1000) if v else "-"
    for key in ("request", "investment"):
        f = b.get(key)
        if not f:
            continue
        cite = lambda says: budget_cite(b, f["doc"], f["pdf"], f["where"], says)
        rows.append({"key": "bud_" + key, "group": "Finances", "label": f"{f['label']}, FY {fy}", "value": f["value"], "q": "", "text": bn(f["value"]),
                     "year": str(fy), "n_main": 1, "how": f"{b['docs'][f['doc']]['title']}, {f['where']}. {note}".strip(),
                     "types": [{"type": t, "count_text": bn(v), "text": "", "cites": [dict(cite(f"{t}: {bn(v)}"), n=1)]} for t, v in f.get("types") or []],
                     "cites": cnt_number([cite(f"{bn(f['value'])} ({f['label'].lower()}, FY {fy})")])})
    pdi = b.get("pdi")
    if pdi:
        i = pdi["years"].index(fy)
        cite = lambda says, comp=False: budget_cite(b, "pdi", pdi["comp_pdf" if comp else "pdf"], pdi["comp_where" if comp else "where"], says)
        trend = [[y, round(v / 1e6, 1)] for y, v in zip(pdi["years"], pdi["total"]) if y <= fy]
        rows.append({"key": "bud_pdi", "group": "Finances", "label": f"Pacific Deterrence Initiative, FY {fy}", "value": round(pdi["total"][i] / 1e6, 1), "q": "",
                     "text": k(pdi["total"][i]), "year": str(fy), "n_main": 1, "trend": trend,
                     "how": f"{b['docs']['pdi']['title']}, {pdi['where']}: money for INDOPACOM's theater. {note}".strip(),
                     "types": [{"type": t, "count_text": k(v[i]), "text": "", "cites": [dict(cite(f"{t}: {k(v[i])}"), n=1)]} for t, v in pdi["categories"]],
                     "cites": cnt_number([cite(f"{k(pdi['total'][i])} for FY {fy}"),
                                          cite("; ".join(f"FY {y}: {k(v)}" for y, v in zip(pdi["years"], pdi["total"])) + " (later years planned)"),
                                          cite("; ".join(f"{t}: {k(v[i])}" for t, v in pdi["components"] if v[i]), True)])})
    sy = [x for x in b.get("systems") or [] if x.get("m27") is not None]
    if sy:
        def one(x):
            q = f"{x['q27']:,} · " if x.get("q27") else ""
            return {"type": f"{x['code']}, {x['name']}", "count_text": q + bal_money(x["m27"]), "text": x.get("program", ""),
                    "cites": [dict(budget_cite(b, "weapons", x["pdf"], f"p. {x['page']}, {x['group']}",
                                               f"FY {fy}: {q}{bal_money(x['m27'])}; FY {fy - 1}: " + (f"{x['q26']:,} · " if x.get("q26") else "")
                                               + bal_money(x.get("m26")) + (f"; FY {fy - 2}: " + (f"{x['q25']:,} · " if x.get("q25") else "") + bal_money(x["m25"]) if x.get("m25") is not None else "")), n=1)]}
        tot = sum(x["m27"] for x in sy)
        rows.append({"key": "bud_systems", "group": "Procurement", "label": f"Major weapon systems, FY {fy} request", "value": len(sy), "q": "",
                     "text": f"{len(sy)} systems, {bal_money(tot)}", "year": str(fy), "n_main": 1,
                     "how": f"{b['docs']['weapons']['title']}: each system's FY {fy} quantity (where it buys a number) and cost, procurement and RDT&E. {note}".strip(),
                     "types": [one(x) for x in sorted(sy, key=lambda x: -x["m27"])],
                     "cites": cnt_number([budget_cite(b, "weapons", None, "Major Weapon Systems Summary, pp. i-ii", f"{len(sy)} systems, {bal_money(tot)} in FY {fy}")])})
    ln = [x for x in b.get("lines") or [] if x.get("q27")]
    if ln:
        cite = lambda x, says: budget_cite(b, "p1", None, f"row {x['row']}, line {x['line']}, {x['account']} ({x['bli']})", says)
        rows.append({"key": "bud_p1", "group": "Procurement", "label": f"Procurement lines buying a number of things, FY {fy}", "value": len(ln), "q": "",
                     "text": cnt_text(len(ln)), "year": str(fy), "n_main": 1,
                     "how": f"{b['docs']['p1']['title']}: every line with a quantity for FY {fy}, its total (discretionary and mandatory). {note}".strip(),
                     "types": [{"type": x["title"], "count_text": f"{x['q27']:,} · {k(x['k27'])}", "text": x["account"],
                                "cites": [dict(cite(x, f"FY {fy}: {x['q27']:,} for {k(x['k27'])}; FY {fy - 1}: {x['q26'] or 0:,} for {k(x['k26'])}"), n=1)]}
                               for x in sorted(ln, key=lambda x: -(x["k27"] or 0))],
                     "cites": cnt_number([budget_cite(b, "p1", None, "Total of Displayed Rows", f"{k(b['p1_total']['k27'])} of procurement requested for FY {fy}")])})
    rt = b.get("retire")
    if rt:
        its = [x for x in rt["items"] if x["q27"]]
        n = rt["aircraft"] + rt["ships"]
        rows.append({"key": "bud_retire", "group": "Retirements", "label": f"Ships and aircraft to retire, FY {fy}", "value": n, "q": "",
                     "text": f"{rt['aircraft']:,} aircraft, {rt['ships']} ships", "year": str(fy), "n_main": 1,
                     "how": f"{b['docs']['force']['title']}. {rt.get('note', '')} {note}".strip(),
                     "types": [{"type": f"{x['name']} ({x['service']})", "count_text": cnt_text(x["q27"]), "text": f"{x['fydp']:,} over FY {fy}-{fy + 4}" if x["fydp"] != x["q27"] else "",
                                "cites": [dict(budget_cite(b, "force", x["pdf"], f"p. {x['page']}, quantity table", f"{x['name']}: {x['q27']} in FY {fy}, {x['fydp']} over the five years"), n=1)]}
                               for x in sorted(its, key=lambda x: (x["kind"] != "ship", -x["q27"]))],
                     "cites": cnt_number([budget_cite(b, "force", rt["pdf"], rt["where"],
                                                      f"{rt['aircraft']} aircraft and {rt['ships']} ships in FY {fy}: " + ", ".join(f"{s} {v}" for s, v in rt["by_service"]) + " (aircraft)")])})
    return rows


def cnt_analysts(country, upto=None):
    """Analyst sites' figures (Global Firepower, CSIS Missile Threat), below the official and academic counts: each
    marked as an analyst estimate with its page and year."""
    rows = []
    for _, key, label in GFP_FIELDS:
        x = bal_latest(country, "gfp:" + key, upto)
        if x:
            text = bal_money(x["value"] / 1e6) if key == "budget" else cnt_text(x["value"])
            rows.append({"key": "gfp_" + key, "group": "Analyst estimates", "label": label + " (GFP)", "value": x["value"], "q": "", "text": text, "year": x["year"],
                         "types": [], "n_main": 1, "how": "Global Firepower (analyst estimate; GFP says some values are estimated when official numbers are not available)",
                         "cites": cnt_number([dict(cnt_from_proof("Global Firepower", x["proof"], "analyst estimate", f"{text} ({label.lower()})", x["year"]), kind="analysts")])})
    pw, rk = bal_latest(country, "gfp:pwrindx", upto), bal_latest(country, "gfp:rank", upto)
    if pw:
        rows.append({"key": "gfp_pwrindx", "group": "Analyst estimates", "label": "PowerIndex (GFP; 0 is 'perfect')", "value": pw["value"], "q": "", "text": f"{pw['value']:.4f}"
                     + (f", rank {int(rk['value'])}" if rk else ""), "year": pw["year"], "types": [], "n_main": 1, "how": "Global Firepower's own formula (analyst estimate)",
                     "cites": cnt_number([dict(cnt_from_proof("Global Firepower", pw["proof"], "analyst estimate", f"PwrIndx {pw['value']:.4f}", pw["year"]), kind="analysts")])})
    ms = csis_missiles(country)
    if ms:
        types = [{"type": m["name"], "count_text": "", "text": "; ".join(f"{k}: {v}" for k, v in m["specs"].items() if k in ("Class", "Range", "Payload", "Status")),
                  "cites": [dict(cnt_cite("CSIS Missile Threat", m["name"], m["url"], "specs", "; ".join(f"{k}: {v}" for k, v in m["specs"].items()), kind="analysts"), n=1)]} for m in ms]
        rows.append({"key": "csis_missiles", "group": "Missiles", "label": "Missile systems (CSIS Missile Threat)", "value": len(ms), "q": "", "text": cnt_text(len(ms)),
                     "year": datetime.fromtimestamp((bal_meta().get("csis") or {}).get("read") or time.time(), TZ).year, "types": types, "n_main": 1,
                     "how": "Each missile CSIS Missile Threat lists for the country, with its class, range, payload and status",
                     "cites": cnt_number([cnt_cite("CSIS Missile Threat", "Missiles of the World", CSIS_LIST, "count", f"{len(ms)} missile systems", kind="analysts")])})
    return rows


def cnt_spending(country, upto=None):
    rows = []
    for m, label, fmt in (("usd_const", "Military spending", bal_money), ("gdp_share", "Share of GDP", lambda v: f"{v:.1f}%")):
        x = bal_latest(country, m, upto)
        if x:
            base = (bal_meta().get("milex") or {}).get("base")
            rows.append({"key": m, "group": "Spending", "label": label, "value": x["value"], "q": "", "text": fmt(x["value"]), "year": x["year"], "types": [],
                         "cites": cnt_number([cnt_from_proof("SIPRI", x["proof"], "count", f"{fmt(x['value'])} in {x['year']}", x["year"])]), "n_main": 1,
                         "how": f"SIPRI Military Expenditure Database" + (f", constant {base} US$" if m == "usd_const" and base else "")})
    return rows


def cnt_acled(country, upto=None):
    """ACLED's events and fatalities in a country over the last 12 months kept (up to the year asked for), when
    an account or an imported export has filled its table. ACLED records the most conservative fatality figure."""
    from piquet.acled import acled_events, acled_counts, acled_cite, ACLED_CITE  # imported when called: defined later
    hi = f"{upto}-12-31" if upto else None
    evs = acled_events([country], None, hi, limit=200000)
    if not evs:
        return []
    last = evs[0]["day"]
    lo = (datetime.strptime(last, "%Y-%m-%d") - timedelta(days=364)).strftime("%Y-%m-%d")
    evs = [e for e in evs if e["day"] >= lo]
    c = acled_counts(evs)
    span = f"{lo} to {last}"
    cite = cnt_cite("ACLED", acled_cite(), "https://acleddata.com/", "count", f"{{}} ({span})", "", last[:4], kind="academic")
    rows = []
    for key, label, v, how in (("acled_events", "Political violence events (ACLED)", c["total"], "Every ACLED event recorded in the country"),
                               ("acled_fatalities", "Reported fatalities (ACLED)", c["fatalities"], "ACLED's most conservative fatality figure for each event, summed"),
                               ("acled_civ", "Civilian fatalities (ACLED)", c["civilian_fatalities"], "Fatalities in events ACLED codes as targeting civilians")):
        rows.append({"key": key, "group": "Conflict", "label": label, "value": v, "q": "", "text": cnt_text(v), "year": last[:4], "types": [],
                     "cites": cnt_number([dict(cite, says=cite["says"].format(f"{v:,}"))]), "n_main": 1, "how": f"{how}, {span}. {ACLED_CITE}."})
    return rows


def cnt_type_shape(t):
    """A type row as the Counts page reads it (label, text, notes). The report, budget and missile rows are built as
    type / count_text / text (a description): their name becomes the label, the count the text, the description a note."""
    if "label" in t:
        return t
    desc = t.get("text") or ""
    t.update(label=t.get("type", ""), text=t.get("count_text") or ("details" if desc else ""), notes=[desc] if desc else [])
    return t


def counts_country(country, upto=None):
    """One country's Counts page: each group's rows, every figure with its numbered sources and how it was reached,
    and the sources used, each once."""
    country = str(country or "").strip()
    if not country:
        raise LookupError("Pick a country.")
    rows = cnt_personnel(country, upto)
    for spec in CNT_CATS:
        r = cnt_category(country, spec, upto)
        if r:
            rows.append(r)
    rows += cnt_nuclear(country, upto)
    rows += cnt_spending(country, upto)
    rows += cnt_afr(country, upto)
    rows += cnt_budget(country, upto)
    if not upto:
        from piquet.strikes import strike_counts_country  # imported when called: defined later
        rows += strike_counts_country(country)              # the strike ledger: current figures only
    rows += cnt_acled(country, upto)
    rows += cnt_analysts(country, upto)
    for r in rows:
        for t in r.get("types") or []:
            cnt_type_shape(t)
    groups = [{"group": g, "rows": [r for r in rows if r["group"] == g]} for g in CNT_GROUPS]
    groups = [g for g in groups if g["rows"]]
    used = {}
    for r in rows:
        for c in r["cites"] + [c for t in r.get("types") or [] for c in t["cites"]]:
            used.setdefault((c["publisher"], c["url"].split("#")[0]), c)
    years = sorted({int(y) for t in hold_tables(country) for y in t["years"]} | {y for (y,) in bal_db().execute(
        "SELECT DISTINCT year FROM bal_fig WHERE country=? AND year>=2000", (country,))}, reverse=True)[:30]
    return {"country": country, "upto": upto, "groups": groups, "years": years, "filled": bool(bal_meta().get("on")), "new_editions": forces_new_editions(country),
            "sources": [{"publisher": p, "url": u, "kind": c.get("kind", "")} for (p, u), c in used.items()]}


def counts_countries():
    """Every country Piquet has any count for, holdings and the theaters' countries first."""
    have = set(hold_countries()) | {c for (c,) in bal_db().execute("SELECT DISTINCT country FROM bal_fig")} | set(ORYX) | set(ORYX_AID)
    have |= set((deliveries_file().get("countries") or {}).keys())
    th = list(dict.fromkeys(c for t in load_theaters() for c in t.get("countries") or []))
    first = [c for c in hold_countries()] + [c for c in th if c not in hold_countries()]
    return {"first": first, "all": sorted(have | set(th))}


def counts_scope(kind, key, upto=None):
    """A theater's or command's countries side by side, one column a category (CNT_SIDE), each cell its figure."""
    name, countries = bal_scope_countries(kind, key)
    cols = [("personnel", "Personnel")] + [(s[1], s[2]) for s in CNT_CATS if s[1] in CNT_SIDE]
    out = []
    for c in countries:
        d = counts_country(c, upto)
        cells = {}
        for g in d["groups"]:
            for r in g["rows"]:
                cells[r["key"]] = {k: r[k] for k in ("text", "value", "year", "cites", "how", "label", "received", "lost", "given", "tier", "as_of") if k in r}
        if "personnel_active" in cells and (cells["personnel_active"].get("tier") or "personnel" not in cells):
            cells["personnel"] = cells["personnel_active"]           # forces.json's best current figure before the old series
        if any(k in cells for k, _ in cols):
            out.append({"country": c, "cells": {k: cells.get(k) for k, _ in cols}})
    return {"name": name, "kind": kind, "key": key, "cols": [{"key": k, "label": lb} for k, lb in cols], "rows": out,
            "countries": countries, "filled": bool(bal_meta().get("on"))}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
