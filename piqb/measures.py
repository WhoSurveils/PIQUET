"""PIQB 2.1 measures, beside the 2.0.0 score (score.py stays verbatim): what the score alone hides.

- accuracy: the risk-weighted verdict value over the claims that were read (not UNTESTED), so an unreadable site no
  longer hides how good the read part was;
- coverage: the risk-weighted share of claims that were read;
- engine agreement: of the claims an editor verified, how many the engine had verified on its own (and how many it
  had called FALSE), from each row's engine_verdict;
- citation only: claims passed on a citation to an imported feed with no stored record to check;
- claim coverage: the printed figures that belong to a claim, and the ones that belong to none.
"""
import re

from piqb.score import RISK, VALUES

VERSION = "2.1.0"
FURNITURE_SHEETS = ("fm:cover", "fm:toc", "fm:imprint", "fm:title")
_FIG = re.compile(r"\d{3,}|\d,\d|\d\.\d|\$\s?\d|\d\s?%")
_SKIP = re.compile(r"^\s*(?:p\.\s*\d+|\d{1,2}|\d{1,2}\s+\w{3}\s+\d{4}|(?:latest|in)\s+\d{4}|\d{4})\s*[†*]?\s*$|archived copy of", re.I)


def _wfrac(rows):
    den = sum(RISK[r["risk"]] for r in rows)
    return sum(RISK[r["risk"]] * VALUES[r["verdict"]] for r in rows) / den if den else None


def claim_coverage(issue):
    """(figures printed, figures in a claim, [(page, text)] not in any claim). A figure is a printed run with a
    number of three or more digits, a grouped or decimal number, money or a percentage; page numbers, bare dates,
    years, two-digit labels and archived-copy notes are left out, as are the cover, contents, title and imprint."""
    els = {}
    for c in issue.get("claims") or []:
        els.setdefault(c.get("page"), set()).update(str(e) for e in c.get("el") or [])
    total, inside, out = 0, 0, []
    for p in issue.get("pages") or []:
        if str(p.get("sheet") or "").startswith(FURNITURE_SHEETS):
            continue
        for t in p.get("texts") or []:
            s = str(t.get("t") or "")
            if not _FIG.search(s) or _SKIP.search(s):
                continue
            total += 1
            if str((t.get("attrs") or {}).get("data-pq")) in els.get(p.get("no"), ()):
                inside += 1
            else:
                out.append((p.get("no"), s[:120]))
    return total, inside, out


def measures(rows, issue=None):
    claims = [r for r in rows if str(r.get("id", "")).startswith("C") and not str(r.get("id", "")).endswith("-S")]
    read = [r for r in claims if r["verdict"] != "UNTESTED"]
    acc, cov_den = _wfrac(read), sum(RISK[r["risk"]] for r in claims)
    cov = sum(RISK[r["risk"]] for r in read) / cov_den if cov_den else None
    eds = [r for r in claims if "verified by" in str(r.get("evidence", "")) and r.get("engine_verdict")]
    agree = sum(r["engine_verdict"] == "VERIFIED" for r in eds)
    out = {"version": VERSION,
           "accuracy": round(1 + 9 * acc, 2) if acc is not None else None,
           "coverage": round(100 * cov, 1) if cov is not None else None,
           "claims": len(claims), "claims_read": len(read),
           "engine_agreement": {"editor_verified": len(eds), "engine_verified": agree,
                                "engine_false": sum(r["engine_verdict"] == "FALSE" for r in eds),
                                "rate": round(100 * agree / len(eds), 1) if eds else None},
           "citation_only": sum(1 for r in claims if r.get("cite_only"))}
    if issue is not None:
        total, inside, missing = claim_coverage(issue)
        out["claim_coverage"] = {"figures": total, "in_claims": inside, "rate": round(100 * inside / total, 1) if total else None,
                                 "not_in_claims": missing[:60], "not_in_claims_n": len(missing)}
    return out


def report_lines(m):
    """The report.md section for the measures."""
    ea, cc = m["engine_agreement"], m.get("claim_coverage") or {}
    lines = [f"## Measures (PIQB {m['version']})",
             f"- Accuracy of what was read: {m['accuracy'] if m['accuracy'] is not None else '–'}/10.00 over {m['claims_read']} of {m['claims']} claims",
             f"- Coverage: {m['coverage'] if m['coverage'] is not None else '–'}% of the claims' weight read",
             f"- Engine agreement with editors: {ea['engine_verified']} of {ea['editor_verified']} editor-verified claims verified by the engine alone"
             + (f" ({ea['rate']}%)" if ea["rate"] is not None else "") + (f"; {ea['engine_false']} it called FALSE" if ea["engine_false"] else ""),
             f"- Passed on a feed citation alone (no stored record attached): {m['citation_only']}"]
    if cc:
        lines.append(f"- Claim coverage: {cc['in_claims']} of {cc['figures']} printed figures belong to a claim ({cc['rate']}%)")
        lines += [f"  - p. {pg}: {t}" for pg, t in cc["not_in_claims"][:30]]
    return lines
