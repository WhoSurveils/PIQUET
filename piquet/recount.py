"""Piquet's own figures counted again for PIQB: each count, sum or share a page prints from Piquet's own records is
worked out a second time, apart from the drawing code, and the result rides on the claim as recount {n, how}.

Encounter counts are counted again from the records held (the same records the page counts, read through the
figure's own label: its pair, its year, this week or since 1990); a sum is added up again from the rows the page
prints under it; a share is worked out again from the two counts its row cites. A figure no rule here reads keeps no
recount and stays Piquet's own figure, unchecked."""
import re
from datetime import date, timedelta

EC_COUNT_PREFIX = "Piquet's count of the encounter records it holds"
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def num(v):
    """The first number a value prints, or None."""
    m = _NUM.search(str(v or ""))
    return float(m.group().replace(",", "")) if m else None


def ec_counts(claims, last, rows=None, nato=None):
    """Recount each encounter count among claims, against records to last (a date). rows/nato: the records (tests)."""
    if rows is None or nato is None:
        from piquet.encounters import ec_all_since, ec_nato  # imported when called: reads the encounters store
        rows = ec_all_since(last) if rows is None else rows
        nato = ec_nato(last) if nato is None else nato
    w0 = (last - timedelta(days=6)).isoformat()
    pairs = {(r["side_a"], r["side_b"]) for r in rows}

    def in_period(r, tail):
        tail = tail.strip()
        if tail in ("since 1990", "records since 1990"):
            return True
        if tail == "this week":
            return r["day"] >= w0
        y = re.fullmatch(r"(?:records, )?(\d{4})", tail)
        return bool(y) and r["day"][:4] == y.group(1)

    def period_ok(tail):
        return re.fullmatch(r"since 1990|records since 1990|this week|(?:records, )?\d{4}", tail.strip()) is not None

    for c in claims:
        if not str(c.get("source") or "").startswith(EC_COUNT_PREFIX):
            continue
        fig = str(c.get("figure") or "")
        if m := re.fullmatch(r"Encounter records, (\d{4}|this week)", fig):
            n = sum(in_period(r, m.group(1)) for r in rows)
            c["recount"] = {"n": n, "how": f"the records held to {last}, {m.group(1)}"}
        elif m := re.fullmatch(r"Pairs with encounter records, (\d{4})", fig):
            n = len({(r["side_a"], r["side_b"]) for r in rows if r["day"][:4] == m.group(1)})
            c["recount"] = {"n": n, "how": f"the pairs with a record held in {m.group(1)}"}
        elif m := re.fullmatch(r"Russia and NATO: (records since 1990|records, \d{4})", fig):
            n = sum(in_period(r, m.group(1)) for r in nato)
            c["recount"] = {"n": n, "how": f"the records held between Russia and NATO's members, {m.group(1).removeprefix('records, ')}"}
        elif m := re.fullmatch(r"(.+) and Russia: records since 1990", fig):
            n = sum(1 for r in nato if r["side_a"] == m.group(1))
            c["recount"] = {"n": n, "how": f"the records held between {m.group(1)} and Russia since 1990"}
        elif ":" in fig:
            head, tail = fig.rsplit(":", 1)
            if not period_ok(tail):
                continue
            bits = head.split(" and ")
            pair = next(((" and ".join(bits[:i]), " and ".join(bits[i:])) for i in range(1, len(bits))
                         if (" and ".join(bits[:i]), " and ".join(bits[i:])) in pairs), None)
            if pair is None and len(bits) == 2:
                pair = (bits[0], bits[1])        # a pair with no record at all: its count is none
            if pair is None:
                continue
            n = sum(1 for r in rows if (r["side_a"], r["side_b"]) == pair and in_period(r, tail))
            c["recount"] = {"n": n, "how": f"the records held between {pair[0]} and {pair[1]}, {tail.strip()}"}
    return claims


def page_sums(claims):
    """Recount the sums and shares a page prints from its own rows (claims: one page's, in the page's order)."""
    for i, c in enumerate(claims):
        src, fig = str(c.get("source") or ""), str(c.get("figure") or "")
        if src == "Piquet's sum of the counted posts below" and fig.endswith(", troops"):
            force = fig[:-len(", troops")]
            parts = []
            for d in claims[i + 1:]:
                if str(d.get("source") or "").startswith("Piquet") or not str(d.get("figure") or "").startswith(f"{force} troops in "):
                    break
                parts.append(num(d.get("value")) or 0)
            if parts:
                c["recount"] = {"n": sum(parts), "how": f"the {len(parts)} posts printed under it added up"}
        elif src == "Piquet's sum of the counted rows below" and (m := re.fullmatch(r"U\.S\. (?:(.+) )?personnel counted in (.+)", fig)):
            kind = (m.group(1) or "").lower()
            parts = []
            for d in claims:
                dm = re.match(r"U\.S\. (.+?), ", str(d.get("figure") or ""))
                v = str(d.get("value") or "")
                if not dm or str(d.get("source") or "").startswith("Piquet") or "(not added)" in v:
                    continue
                if kind and not dm.group(1).lower().startswith(kind):
                    continue
                parts.append(num(v) or 0)
            if parts:
                c["recount"] = {"n": sum(parts), "how": f"the {len(parts)} {kind + ' ' if kind else ''}rows printed under it added up"}
        elif src == "Piquet's share worked out from the two counts below" and (m := re.fullmatch(r"(.+)'s share of the two forces' (.+?)(?: \((\d{4})\))?", fig)):
            who, what, yr = m.group(1), m.group(2), m.group(3) or ""
            rows = [d for d in claims if re.fullmatch(rf".+: {re.escape(what)}", str(d.get("figure") or ""))
                    and not str(d.get("source") or "").startswith("Piquet") and (not yr or yr in str(d.get("value") or ""))]
            mine = [d for d in rows if str(d["figure"]).startswith(f"{who}: ")]
            other = [d for d in rows if d not in mine]
            if len(mine) == 1 and len(other) == 1:
                a, b = num(mine[0]["value"]), num(other[0]["value"])
                if a is not None and b is not None and a + b:
                    own, rest = round(100 * a / (a + b)), 100 - round(100 * b / (a + b))
                    p = num(c.get("value"))
                    c["recount"] = {"n": p if p in (own, rest) else own, "how": f"{a:,g} of {a:,g} + {b:,g}, as a share in hundredths"}
    return claims


def attach_recounts(claims, last=None):
    """Recount a page's own figures: its sums and shares always, its encounter counts when its edition's last day
    (last, a date) is known. Returns the claims."""
    page_sums(claims)
    if isinstance(last, date) and any(str(c.get("source") or "").startswith(EC_COUNT_PREFIX) for c in claims):
        try:
            ec_counts(claims, last)
        except Exception:
            pass                  # no store to count from: the counts stay Piquet's own, unchecked
    return claims
