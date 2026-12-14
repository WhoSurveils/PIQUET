"""Builds the tables in dow-budget.json from the budget books' archive copies (the Comptroller's site refuses
automated reads). Run by hand once a year, after the new books are archived:
    python3 docs/make-dow-budget.py WEAPONS.pdf P1.xlsx > /tmp/tables.json
then paste "systems" and "lines" into that year's entry. Needs pdftotext (poppler-utils). The force structure and
PDI figures are copied by hand, page by page."""
import json, re, subprocess, sys, zipfile
import xml.etree.ElementTree as ET


def pages(pdf):
    t = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    return t.split("\f")


def num(x):
    x = x.replace(",", "")
    return None if x in ("-", "") else float(x)


def weapons(pdf):
    P = pages(pdf)
    summ, group = {}, ""
    for p in P[:12]:
        for ln in p.splitlines():
            m = re.match(r"^(Aircraft|C4I Systems|Ground Systems|Missile Defense Programs|Missiles and Munitions|Shipbuilding and Maritime Systems|Space Based Systems|Hypersonic Warfare)\s*[–-]\s*(.+?)\s*$", ln.strip())
            if m:
                group = m.group(1)
                continue
            m = re.match(r"^\s{4}(\S.{0,19}?)\s{2,}(\S.*?)\s{2,}([\d,.]+|-)\s+([\d,.]+|-)\s+([\d,.]+|-)\s+(\d-\d+)\s*$", ln)
            if not m:    # a code and name with one space between them (PATRIOT / PAC-3, Hypersonic Defenses)
                m = re.match(r"^\s{4}(PATRIOT / PAC.3|Hypersonic Defenses)\s+(\S.*?)\s{2,}([\d,.]+|-)\s+([\d,.]+|-)\s+([\d,.]+|-)\s+(\d-\d+)\s*$", ln)
            if m:
                summ[m.group(6)] = {"code": m.group(1).strip(), "name": m.group(2).strip(), "group": group,
                                    "m25": num(m.group(3)), "m26": num(m.group(4)), "m27": num(m.group(5))}
    if "5-11" in summ and summ["5-11"]["code"].endswith(" and"):    # the code wraps onto the next line
        summ["5-11"].update(code="AARGM-ER and SiAW", name=summ["5-11"]["name"] + " Weapon")
    out = []
    for i, p in enumerate(P):
        pg = re.findall(r"^\s+(\d-\d+)\s*$", p, re.M)
        if not pg or pg[-1] not in summ:
            continue
        s = dict(summ[pg[-1]], page=pg[-1], pdf=i + 1)
        tot = [ln for ln in p.splitlines() if re.match(r"^\s*Total\s", ln)]
        q = {}
        if tot:
            tok = tot[-1].split()[1:]
            if len(tok) == 14:
                q = {"q25": num(tok[0]), "q26": num(tok[6]), "q27": num(tok[12])}
            elif len(tok) == 6:
                q = {"q25": num(tok[0]), "q26": num(tok[2]), "q27": num(tok[4])}
        m = re.search(r"FY 2027 Program:\s*(.+?)(?:\n\s*\n|$)", p, re.S)
        prog = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
        cut = prog.rfind(". ", 0, 320)
        s["program"] = prog if len(prog) <= 320 else prog[:cut + 1] if cut > 40 else prog[:320].rsplit(" ", 1)[0] + "…"
        out.append(s | {k: (int(v) if v is not None else None) for k, v in q.items()})
    return out


def p1(xlsx):
    N = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    z = zipfile.ZipFile(xlsx)
    ss = ["".join(t.text or "" for t in si.iter(N + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(N + "si")]
    rows = []
    for r in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(N + "row"):
        o = {}
        for c in r.iter(N + "c"):
            v = c.find(N + "v")
            col = re.match(r"[A-Z]+", c.get("r")).group()
            o[col] = (ss[int(v.text)] if c.get("t") == "s" else v.text) if v is not None else ""
        rows.append(o)
    head = rows[1]
    want = {"A": "acct", "B": "account", "C": "org", "F": "line", "I": "bli", "J": "title", "K": "cost", "M": "add",
            "R": "q25", "S": "k25", "X": "q26", "Y": "k26", "AD": "q27", "AE": "k27"}
    assert head.get("AE") == "FY 2027 Total Amount" and head.get("J", "").startswith("Budget Line Item"), head
    t = rows[0]
    assert t.get("K") == "Total of Displayed Rows", t
    total = {"k25": int(float(t["S"])), "k26": int(float(t["Y"])), "k27": int(float(t["AE"]))}
    out = []
    for n, r in enumerate(rows[2:], start=3):
        if not r.get("J"):
            continue
        d = {k: r.get(c, "") for c, k in want.items()}
        for k in ("q25", "k25", "q26", "k26", "q27", "k27"):
            d[k] = int(float(d[k])) if d[k] not in ("", None) else None
        if d["add"] != "Add" or not (d["q25"] or d["q26"] or d["q27"]):    # the lines that buy a number of things
            continue
        d["row"] = n
        out.append({k: v for k, v in d.items() if k not in ("add", "acct")})
    return total, out


if __name__ == "__main__":
    total, lines = p1(sys.argv[2])
    print(json.dumps({"systems": weapons(sys.argv[1]), "p1_total": total, "lines": lines}, ensure_ascii=False))
