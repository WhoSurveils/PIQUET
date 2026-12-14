"""PIQB sensitivity: plant known mistakes in an issue's claims and count how many the engine catches.

Each claim the engine verifies on its own from a kept snapshot is copied with one mistake planted:
  number  - the value's lead number raised by about a third;
  digits  - two of its digits swapped;
  source  - its link swapped for another claim's page;
  date    - its time moved five years back.
A mistake is caught when the copy is not VERIFIED. Offline: only kept snapshots are read. Editors' decisions are left
out, since they were made on the true value. Claims passed on a feed citation alone are counted apart: no text is read
for them, so a planted mistake there can only be caught once the stored record rides in the issue.

  python3 -m piqb.seeded ISSUE.pdf --snapshots data/evidence [--limit 150]
"""
import argparse, json, re, sys

from piqb.engine import claim_rows, read_issue

KINDS = ("number", "digits", "source", "date")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_YEARISH = re.compile(r"(?:19|20)\d\d")


def _lead(val):
    return next((m for m in _NUM.finditer(val) if not _YEARISH.fullmatch(m.group())), None)


def plant(c, kind, other_url=""):
    """A copy of claim c with one mistake of kind, or None when it can't carry one."""
    c2 = json.loads(json.dumps(c))
    val = str(c.get("value") or "")
    m = _lead(val)
    if kind == "number":
        if not m:
            return None
        raw = m.group().replace(",", "")
        x = float(raw) * 1.37 + 1
        new = f"{x:,.{len(raw.split('.')[1])}f}" if "." in raw else f"{round(x):,}" if "," in m.group() else str(round(x))
        c2["value"] = val[:m.start()] + new + val[m.end():]
    elif kind == "digits":
        if not m:
            return None
        g = m.group()
        i = next((k for k in range(len(g) - 1) if g[k].isdigit() and g[k + 1].isdigit() and g[k] != g[k + 1]), None)
        if i is None:
            return None
        c2["value"] = val[:m.start()] + g[:i] + g[i + 1] + g[i] + g[i + 2:] + val[m.end():]
    elif kind == "source":
        if not other_url or other_url == c.get("url"):
            return None
        c2["url"] = other_url
    elif kind == "date":
        t = c2.get("times") or {}
        occ = str(t.get("occurred") or "")
        if not re.match(r"\d{4}", occ):
            return None
        t["occurred"] = str(int(occ[:4]) - 5) + occ[4:]
        c2["times"] = t
    return c2


def sensitivity(issue, snap_dir, limit=150):
    """{kind: {tried, caught, rate, missed: [claim ids]}, "citation_only": {...}, "base": verified claims used}."""
    bare = dict(issue, verifications=[])
    base = [r for r in claim_rows(bare, None, snap_dir) if str(r["id"]).startswith("C") and not str(r["id"]).endswith("-S")]
    by_id = {c.get("id"): c for c in issue.get("claims") or []}
    good = [r for r in base if r["verdict"] == "VERIFIED"]
    read = [by_id[r["target"]["claim_id"]] for r in good if not r.get("cite_only") and r["target"]["claim_id"] in by_id][:limit]
    feed = [by_id[r["target"]["claim_id"]] for r in good if r.get("cite_only") and r["target"]["claim_id"] in by_id][:limit]
    urls = list(dict.fromkeys(c.get("url") for c in issue.get("claims") or [] if str(c.get("url") or "").startswith("http")))

    def run(claims, kinds):
        out = {}
        for kind in kinds:
            tried, caught, missed = 0, 0, []
            for i, c in enumerate(claims):
                c2 = plant(c, kind, next((u for u in urls[i % max(1, len(urls)):] + urls if u != c.get("url")), ""))
                if c2 is None:
                    continue
                tried += 1
                rows = [r for r in claim_rows({"claims": [c2], "verifications": []}, None, snap_dir) if not str(r["id"]).endswith("-S")]
                if rows and rows[0]["verdict"] != "VERIFIED":
                    caught += 1
                else:
                    missed.append(c.get("id"))
            out[kind] = {"tried": tried, "caught": caught, "rate": round(100 * caught / tried, 1) if tried else None, "missed": missed[:20]}
        return out
    res = run(read, KINDS)
    res["citation_only"] = run(feed, ("number",))["number"]
    res["base"] = len(read)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="piqb.seeded")
    ap.add_argument("pdf")
    ap.add_argument("--snapshots", required=True)
    ap.add_argument("--limit", type=int, default=150)
    a = ap.parse_args(argv)
    issue = read_issue(a.pdf)
    if not issue:
        print("No issue.json in that PDF.", file=sys.stderr)
        return 2
    print(json.dumps(sensitivity(issue, a.snapshots, a.limit), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
