"""PROSE full-population aggregation: add up the whole population first, then filter, sort
and cut to the top N for display. A member with no record is listed as "no record", never counted as zero; groups that
share members are never summed together; every total carries its unit (and currency) and how many members it covers.

Pure functions, so every rule has fixtures; Piquet's group pages call them."""


def aggregate(rows, members=None, keys=("value",), name="name", unit="", top=None, exclude=()):
    """Total of every row whose name is in members (all rows when members is None), before any top-N.
    Returns {total: {key: sum}, rows: all counted rows largest first, shown: the top N of them, missing: members with
    no row, n_members, n_counted, unit, complete: whether every member has a row}. Rows named in exclude (bodies that
    are not members, such as EU institutions in a group of states) are kept out of the total and returned apart."""
    want = None if members is None else set(members)
    counted, apart = [], []
    for r in rows or []:
        n = r.get(name)
        if n in exclude:
            apart.append(r)
        elif want is None or n in want:
            counted.append(r)
    lead = keys[0]
    counted.sort(key=lambda r: -(r.get(lead) or 0))
    total = {k: round(sum(r.get(k) or 0 for r in counted), 6) for k in keys}
    have = {r.get(name) for r in counted}
    missing = sorted(want - have) if want is not None else []
    return {"total": total, "rows": counted, "shown": counted[:top] if top else counted, "missing": missing,
            "n_members": len(want) if want is not None else len(counted), "n_counted": len(counted), "unit": unit,
            "complete": not missing, "apart": apart}


def overlapping(groups):
    """Pairs of group names that share members: their totals must never be added together."""
    names = list(groups)
    return [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if set(groups[a]) & set(groups[b])]


def sum_groups(groups, totals):
    """Sum of several groups' totals, refused (ValueError) when any two share a member."""
    ov = overlapping(groups)
    if ov:
        raise ValueError("groups share members: " + ", ".join(f"{a}/{b}" for a, b in ov))
    return sum(totals[g] for g in groups)


def coverage_line(agg, noun="members"):
    """'all 27 members' or '25 of 27 members; no record: Malta, Cyprus' for the line under a total."""
    if agg["complete"]:
        return f"all {agg['n_members']} {noun}" if agg["n_members"] != 1 else f"its one {noun[:-1] if noun.endswith('s') else noun}"
    miss = agg["missing"]
    return f"{agg['n_counted']} of {agg['n_members']} {noun}; no record: " + ", ".join(miss[:6]) + (f" and {len(miss) - 6} more" if len(miss) > 6 else "")
