"""PROSE editor review, revision and signed release.

A build (data/encyclopedia/builds/<id>/) is one immutable revision of an issue: its PDF, its machine-readable copy, its
source-table companion, the page drawings it was printed from and PIQB's assessment of exactly those bytes. Its
status.json is the only file that changes, and only along ISSUE_FLOW; every change is appended to its audit.jsonl.

Identity: who edits, dispositions or signs comes from the authenticated device (device_access), never from a request
body. The public display name ("Editor Sign-off: A. Editor") is the one that device chose for itself; the audit keeps the
device and profile too.

Part of intel.py's program: imported by it, after the encyclopedia."""
import hashlib, html, json, os, re, time, unicodedata
from datetime import datetime
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.encpages import *  # noqa: F401,F403

# ================================================================ states, identity, hashes and audit
ST_DRAFT, ST_ASSESSING, ST_REVIEW, ST_EDIT, ST_REASSESSING = "DRAFT", "ASSESSING", "EDITOR REVIEW", "IN EDIT", "REASSESSING"
ST_READY, ST_CANDIDATE, ST_SIGNED, ST_SENT, ST_REVOKED, ST_SUPERSEDED = (
    "READY FOR SIGN-OFF", "SIGNED CANDIDATE", "APPROVED / SIGNED", "SENT", "REVOKED", "SUPERSEDED")
ISSUE_STATES = (ST_DRAFT, ST_ASSESSING, ST_REVIEW, ST_EDIT, ST_REASSESSING, ST_READY, ST_CANDIDATE, ST_SIGNED, ST_SENT,
                ST_REVOKED, ST_SUPERSEDED)
# Where each state may go. A signed build never goes back: an edit forks a new draft from it.
ISSUE_FLOW = {
    ST_DRAFT: {ST_ASSESSING, ST_REVIEW, ST_READY, ST_SUPERSEDED},
    ST_ASSESSING: {ST_REVIEW, ST_READY, ST_SUPERSEDED},
    ST_REVIEW: {ST_EDIT, ST_REASSESSING, ST_READY, ST_CANDIDATE, ST_SUPERSEDED},   # a candidate here only over PIQB's hold
    ST_EDIT: {ST_REASSESSING, ST_REVIEW, ST_READY, ST_CANDIDATE, ST_SUPERSEDED},
    ST_REASSESSING: {ST_REVIEW, ST_EDIT, ST_READY, ST_SUPERSEDED},
    ST_READY: {ST_REVIEW, ST_EDIT, ST_CANDIDATE, ST_SUPERSEDED},
    ST_CANDIDATE: {ST_SIGNED, ST_REVIEW, ST_EDIT, ST_SUPERSEDED},
    ST_SIGNED: {ST_SENT, ST_REVOKED, ST_SUPERSEDED},
    ST_SENT: {ST_SENT, ST_REVOKED, ST_SUPERSEDED},
    ST_REVOKED: set(),
    ST_SUPERSEDED: set(),
}
LOCKED_STATES = (ST_SIGNED, ST_SENT)
# 's states, read from builds kept before.
LEGACY_STATES = {"FAILED": ST_REVIEW, "AWAITING SIGN-OFF": ST_READY, "APPROVED": ST_SIGNED}
ARTIFACTS = {"pdf": "prose.pdf", "issue": "issue.json", "sources": "prose-sources.pdf", "pages": "pages.json",
             "score": "score.json", "claims": "claims.json", "claims_csv": "claims.csv", "report": "report.md"}
EDITOR_NAME_MAX = 40
DRAFT_MARK = "DRAFT — NOT EDITOR APPROVED"
SIGN_LINE = "Editor Sign-off: "


def build_dir(bid):
    if not isinstance(bid, str) or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}(?:-r\d{1,3})?", bid):
        raise LookupError("No such build.")
    d = os.path.join(LIB_BUILDS, bid)
    if not os.path.isdir(d):
        raise LookupError("No such build.")
    return d


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def build_hashes(bid):
    """The SHA-256 of each artifact the build holds, by role."""
    d = build_dir(bid)
    return {k: sha256_file(os.path.join(d, f)) for k, f in ARTIFACTS.items() if os.path.exists(os.path.join(d, f))}


def build_read(bid):
    """A build's status, with 's states read as 's. Raises LookupError."""
    d = build_dir(bid)
    try:
        with open(os.path.join(d, "status.json"), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError) as e:
        raise LookupError("No such build.") from e
    st["status"] = LEGACY_STATES.get(st.get("status"), st.get("status") or ST_DRAFT)
    st.setdefault("id", bid)
    st.setdefault("root", bid)
    st.setdefault("rev", 1)
    return st


def _status_write(bid, st):
    d = build_dir(bid)
    tmp = os.path.join(d, "status.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(d, "status.json"))


def _last_line(path):
    try:
        with open(path, "rb") as f:
            lines = f.read().splitlines()
        return lines[-1] if lines else b""
    except OSError:
        return b""


def audit(bid, kind, who=None, **detail):
    """Append one event to the build's audit trail (never rewritten) and the Log. Each line carries the hash of the line
    before it, so a changed or removed line breaks the chain (audit_verify)."""
    path = os.path.join(build_dir(bid), "audit.jsonl")
    ev = {"at": time.time(), "kind": kind, "who": who or {}, **detail, "prev": hashlib.sha256(_last_line(path)).hexdigest()}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    name = (who or {}).get("name") or (who or {}).get("device") or ""
    record("prose", kind, "ok", f"PROSE build {bid}: {kind.replace('_', ' ')}" + (f" by {name}" if name else ""))
    return ev


def audit_read(bid):
    out = []
    try:
        with open(os.path.join(build_dir(bid), "audit.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def audit_verify(bid):
    """Whether the audit trail's chain holds: every line names the hash of the one before (lines from before the chain,
    with no prev, are accepted at its start only). Returns (ok, the first broken line's number or None)."""
    prev, started = b"", False
    try:
        with open(os.path.join(build_dir(bid), "audit.jsonl"), "rb") as f:
            lines = f.read().splitlines()
    except OSError:
        return True, None
    for i, raw in enumerate(lines, 1):
        try:
            ev = json.loads(raw)
        except ValueError:
            return False, i
        if "prev" in ev:
            started = True
            if ev["prev"] != hashlib.sha256(prev).hexdigest():
                return False, i
        elif started:
            return False, i
        prev = raw
    return True, None


def build_manifest(bid):
    """The record a sign-off binds: every file's hash (the issue and PIQB's assessment of it), PIQB's version and
    code hash, the dispositions and the audit trail as they stand, and one SHA-256 over all of it."""
    st = build_read(bid)
    d = build_dir(bid)
    m = {"build": bid, "root": st.get("root"), "files": build_hashes(bid), "benchmark": st.get("benchmark"), "engine": st.get("engine"),
         "engine_sha256": st.get("engine_sha256", ""), "offline": st.get("offline"), "score": st.get("score"), "decision": st.get("decision"),
         "dispositions_sha256": sha256_file(os.path.join(build_dir(st["root"]), "dispositions.jsonl")) if os.path.exists(os.path.join(build_dir(st["root"]), "dispositions.jsonl")) else "",
         "audit_sha256": sha256_file(os.path.join(d, "audit.jsonl"))}
    m["sha256"] = hashlib.sha256(json.dumps(m, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return m


def build_move(bid, to, who=None, **fields):
    """Move a build to state `to`, along ISSUE_FLOW only; returns the new status."""
    if to not in ISSUE_STATES:
        raise ValueError(f"No such state: {to}")
    st = build_read(bid)
    if to not in ISSUE_FLOW.get(st["status"], set()):
        raise ValueError(f"A build {st['status'].lower()} cannot become {to.lower()}.")
    old = st["status"]
    st.update(fields, status=to, changed=time.time())
    _status_write(bid, st)
    audit(bid, "state", who, old=old, new=to)
    return st


def editor_name_clean(name):
    """A public display name safe for the page, the PDF and the metadata: NFC, no control or format characters, one
    space between words, at most EDITOR_NAME_MAX characters. Empty when nothing printable is left."""
    s = unicodedata.normalize("NFC", str(name or ""))
    s = "".join(ch for ch in s if not unicodedata.category(ch).startswith("C"))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:EDITOR_NAME_MAX].strip()


def editors():
    return kv_get("prose_editors", {}) or {}


def editor_name_key(name):
    """What two display names have in common when they would read alike: compatibility-folded, case-folded, accents and
    everything but letters and digits dropped ("A. Editor", "aeditor", "Ａ．Ｅｄｉｔｏｒ" are one name)."""
    s = unicodedata.normalize("NFKD", editor_name_clean(name)).casefold()
    return "".join(ch for ch in s if ch.isalnum() and not unicodedata.combining(ch))


def editor_set(dev, name, role=""):
    """A device chooses its own public display name (and role) for PROSE."""
    clean = editor_name_clean(name)
    if not clean or not editor_name_key(clean):
        raise ValueError("Type the name to print on signed issues.")
    dev = dev or "host"
    e = dict(editors())
    key = editor_name_key(clean)
    # one public name, one device. Another device taking a name that reads like it would put that editor's name on
    # its dispositions and edits.
    for other, rec in e.items():
        if other != dev and editor_name_key(rec.get("name")) == key:
            raise ValueError(f"Another device signs as {rec.get('name')}; choose another name.")
    old = (e.get(dev) or {}).get("name") or ""
    e[dev] = {"name": clean, "role": editor_name_clean(role)[:24] or "Editor", "at": time.time()}
    kv_set("prose_editors", e)
    if old != clean:
        record("prose", "editor_name", "ok", f"PROSE editor name for {dev}: " + (f"{old} → {clean}" if old else clean))
    return e[dev]


def editor_identity(acc):
    """Who is acting, from the authenticated access record: {device, profile, name, role, can_edit, can_sign}."""
    acc = acc or {}
    dev = acc.get("device") or ""
    mine = editors().get(dev) or {}
    ab = set(acc.get("abilities") or ())
    owner = bool(acc.get("owner"))
    return {"device": dev, "profile": acc.get("profile") or "", "name": mine.get("name") or "", "role": mine.get("role") or "",
            "can_edit": owner or "prose_edit" in ab, "can_sign": owner or "prose_sign" in ab}


def _need(who, what):
    if not who.get("can_" + what):
        raise PermissionError("This device may not " + ("sign off PROSE issues." if what == "sign" else "edit PROSE issues."))


def release_check(bid):
    """the release rule read again from PIQB's own assessment (score.json, which the hashes cover) and the claims it
    assessed, not from the status file: RECOMMEND, at or above the gate, every page read, nothing material open, no
    blocker among the findings, and the status agreeing with all of it. Raises ValueError naming what holds it."""
    st = build_read(bid)
    sc = _json(os.path.join(build_dir(bid), "score.json"), None)
    if not isinstance(sc, dict):
        raise ValueError("PIQB's assessment of this build is missing; reassess it.")
    if not str(sc.get("decision", "")).startswith("RECOMMEND") or (sc.get("score") or 0) < LIB_GATE:
        raise ValueError(f"PIQB holds this build ({sc.get('score')}).")
    if sc.get("score") != st.get("score") or sc.get("decision") != st.get("decision"):
        raise ValueError("The build's status does not agree with PIQB's assessment; reassess it.")
    if int(sc.get("material_open") or 0) or sum(is_blocker(r) for r in _rows(bid) if isinstance(r, dict)):
        raise ValueError("Mandatory blockers are still open; fix and reassess before sign-off.")
    if sc.get("pages_total") is not None and sc.get("pages_reviewed") != sc.get("pages_total"):
        raise ValueError(f"PIQB read {sc.get('pages_reviewed')} of {sc.get('pages_total')} pages; the assessment is incomplete.")
    return sc


# A reader sees which of three states an issue is in, on its cover and in its push: DRAFT (not checked), CHECKED
# (PIQB at or above the gate, every page read, nothing material open, every finding answered by an editor, not yet
# signed) or SIGNED (an editor signed it; the only state that says verified).
RELEASE_STATES = ("DRAFT", "CHECKED", "SIGNED")


def release_state(bid):
    """{state, score, editor, open}: the state a build is in for its readers. Never raises for a build that exists."""
    st = build_read(bid)
    if st.get("status") in LOCKED_STATES:
        return {"state": "SIGNED", "score": st.get("score"), "editor": (st.get("editor") or {}).get("name") or "", "open": 0,
                "signed": st.get("signed")}
    out = {"state": "DRAFT", "score": st.get("score"), "editor": "", "open": None}
    try:
        release_check(bid)
    except (ValueError, LookupError, OSError):
        return out
    try:
        f = issue_findings(bid)["findings"]
    except (LookupError, OSError, ValueError):
        return out
    out["open"] = sum(1 for x in f if not x.get("disposition"))
    if not out["open"]:
        out["state"] = "CHECKED"
    return out


def build_verify(bid):
    """Whether the build's artifacts still match the hashes it recorded: (ok, [roles that differ])."""
    st = build_read(bid)
    rec = st.get("hashes") or {}
    now = build_hashes(bid)
    bad = sorted(k for k, v in rec.items() if now.get(k) != v)
    return not bad and bool(rec), bad


def builds_list(limit=60):
    try:
        ids = sorted((x for x in os.listdir(LIB_BUILDS) if os.path.isdir(os.path.join(LIB_BUILDS, x))), reverse=True)
    except OSError:
        return []
    out = []
    for bid in ids[:limit]:
        try:
            st = build_read(bid)
        except LookupError:
            continue
        row = {k: st.get(k) for k in ("id", "root", "parent", "rev", "status", "score", "decision", "at", "signed", "editor", "pages")}
        row["online"] = build_online(bid, st)
        out.append(row)
    return out


def build_online(bid, st=None):
    """Whether a build's score came from Online PIQB (sources read), not Local PIQB (held copies only). Builds kept
    before the mark was written are known by their audit trail."""
    st = st if st is not None else build_read(bid)
    return bool(st.get("online")) or any(e.get("kind") == "assessed_online" for e in audit_read(bid))


def build_current(root):
    """The newest revision of an issue that is not superseded or revoked, or None."""
    for b in builds_list(500):
        if b["root"] == root and b["status"] not in (ST_SUPERSEDED, ST_REVOKED):
            return b
    return None


def issue_view(bid, acc=None):
    """A build for the Issue Review screen: its status, whether its files still match, its audit trail and who is
    looking (their name and what they may do)."""
    st = build_read(bid)
    ok, bad = build_verify(bid)
    d = _json(os.path.join(build_dir(bid), "edits.json"), {"edits": [], "at": 0})
    return {"build": st, "intact": ok, "changed": bad, "audit": audit_read(bid)[-200:], "me": editor_identity(acc),
            "current": (build_current(st["root"]) or {}).get("id") == bid, "edits": int(d.get("at") or 0),
            "pages_kept": os.path.exists(os.path.join(build_dir(bid), "pages.json")), "reassess": dict(REASSESS),
            "piqb": piqb_view(bid), "release": release_state(bid)}


def piqb_view(bid):
    """PIQB's assessment of the build beside the benchmark it was held to: the score and its domain scores against the
    release and domain minimums, the caps that held it and the verdict counts, for the PROSE page."""
    sc = _json(os.path.join(build_dir(bid), "score.json"), {}) or {}
    bm = _json(os.path.join(ROOT, "piqb", "benchmark.json"), {}) or {}
    return {"score": sc.get("score"), "raw": sc.get("raw_score"), "decision": sc.get("decision"), "assessment": sc.get("assessment_status"),
            "domains": sc.get("domain_scores") or {}, "caps": sc.get("caps") or {}, "counts": sc.get("status_counts") or {},
            "material_open": sc.get("material_open"), "pages_reviewed": sc.get("pages_reviewed"), "pages_total": sc.get("pages_total"),
            "items": sc.get("items"), "benchmark": {k: bm.get(k) for k in ("name", "version", "weights", "release_minimum", "domain_minimum", "caps", "rules")}}


# ================================================================ findings review and dispositions
DISPOSITIONS = {"fix": "Fix", "remove": "Remove", "verified": "Verified", "false_positive": "PIQB false positive",
                "qualified": "Accept with qualification", "defer": "Defer", "needs_source": "Needs source",
                "not_reproducible": "Not reproducible"}
NEEDS_RATIONALE = ("verified", "false_positive", "qualified", "defer", "not_reproducible")
NEEDS_SOURCE = ("verified", "qualified")
DISP_TEXT_MAX = 2000


def _json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def finding_fp(row):
    """A finding's fingerprint, the same in every revision while it says the same thing on the same page: its domain,
    page, wording and anchor (the claim record it reads), and for a check row (anchored "issue check") the check's own
    detail, so two checks with the same wording on one page are told apart. finding_fps numbers any left alike."""
    anchor = str(row.get("anchor") or "")
    key = "|".join([str(row.get(k) or "") for k in ("domain", "page", "claim")] + [anchor, str(row.get("evidence") or "") if anchor == "issue check" else ""])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def finding_fps(rows):
    """Each row's fingerprint, unique within the assessment: rows still alike (the same claim printed twice) get their
    occurrence number, in PIQB's order, so no disposition or comparison lands on the wrong one."""
    seen, out = {}, []
    for r in rows:
        fp = finding_fp(r)
        seen[fp] = seen.get(fp, 0) + 1
        out.append(fp if seen[fp] == 1 else f"{fp}-{seen[fp]}")
    return out


VERDICT_RANK = {"VERIFIED": 5, "QUALIFIED": 4, "UNTESTED": 3, "UNSUPPORTED": 2, "MISLEADING": 1, "FALSE": 0}


def finding_trend(r, was, prev_by_claim):
    """How a finding stands against the previous assessment: remaining, improved, worsened, regressed (was
    verified), moved (the same claim on another page), changed (the same claim, new wording), or new."""
    if was is None:
        cid = (r.get("target") or {}).get("claim_id") or ""
        old = prev_by_claim.get(cid) if cid and not str(r.get("id") or "").endswith("-S") else None
        if old is None:
            return "new"
        return "moved" if str(old.get("page")) != str(r.get("page")) else "changed"
    a, b = VERDICT_RANK.get(was.get("verdict"), 3), VERDICT_RANK.get(r.get("verdict"), 3)
    return "regressed" if was.get("verdict") == "VERIFIED" else "improved" if b > a else "worsened" if b < a else "remaining"


def finding_group(f):
    """The cause a finding shares with others: its check, or for a claim why PIQB could not verify it and from what
    source, so one fix (a snapshot, a rule, a source) is seen against every finding it clears."""
    if f.get("check"):
        return f"{f['domain']}: {f['check']}"
    why = re.sub(r"[:(].*$", "", str(f.get("evidence") or "")).strip()[:60] or "no evidence"
    return f"{f['domain']} {str(f.get('verdict') or '').lower()}: {why}" + (f" ({f['source'][:40]})" if f.get("source") and not why.startswith("not read") else "")


def is_blocker(row):
    """A material finding (PIQB's report lists these): any risk above minor not verified. Blockers stay blockers whatever
    the editor's disposition; only a reassessment that verifies them clears them."""
    return row.get("risk") != "minor" and row.get("verdict") != "VERIFIED"


def _norm(s):
    return re.sub(r"[^\w%.]+", " ", unicodedata.normalize("NFKC", str(s or "")).lower()).strip()


def finding_element(issue, row):
    """The numbered element (data-pq) a finding is about, from the page's own texts: the one printing the claim's value,
    else its figure; None when the page or the words cannot be found."""
    try:
        page = int(row.get("page"))
    except (TypeError, ValueError):
        return None
    pg = next((p for p in (issue or {}).get("pages") or [] if p.get("no") == page), None)
    if not pg:
        return None
    claim = str(row.get("claim") or "")
    fig, _, val = claim.rpartition(": ") if ": " in claim else ("", "", claim)
    for want in (val, fig):
        w = _norm(want)
        if len(w) < 2:
            continue
        for t in pg.get("texts") or []:
            if w in _norm(t.get("t")) and (t.get("attrs") or {}).get("data-pq"):
                return int(t["attrs"]["data-pq"])
    return None


def dispositions(root):
    """The issue's dispositions, newest last: [{fp, disp, rationale, source, who, at, build}]."""
    out = []
    try:
        with open(os.path.join(build_dir(root), "dispositions.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except (OSError, LookupError):
        pass
    return out


def _rows(bid):
    return _json(os.path.join(build_dir(bid), "claims.json"), [])


def issue_findings(bid):
    """Every finding PIQB made on the build that is not verified, blockers first, each with its page element, its latest
    disposition and how it stands against the previous assessment (still present, regressed or new); and the parent's
    findings this build no longer has (fixed)."""
    st = build_read(bid)
    issue = _json(os.path.join(build_dir(bid), "issue.json"), {})
    rows = _rows(bid)
    disp = {}
    for d in dispositions(st["root"]):
        disp[d["fp"]] = d
    prev = {}
    if st.get("parent"):
        try:
            pr = _rows(st["parent"])
            prev = dict(zip(finding_fps(pr), pr))
        except LookupError:
            prev = {}
    prev_by_claim = {}
    for pfp, pr_ in prev.items():
        cid = (pr_.get("target") or {}).get("claim_id") or ""
        if cid and not str(pr_.get("id") or "").endswith("-S"):
            prev_by_claim.setdefault(cid, pr_)
    out, now = [], set()
    fps = finding_fps(rows)
    by_fp = dict(zip(fps, rows))
    for fp, r in zip(fps, rows):
        now.add(fp)
        if r.get("verdict") == "VERIFIED":
            continue
        was = prev.get(fp)
        trend = "" if not st.get("parent") else finding_trend(r, was, prev_by_claim)
        tg = r.get("target") or {}
        exact = [int(e) for e in tg.get("elements") or [] if str(e).isdigit()]
        out.append({"fp": fp, "id": r.get("id"), "page": r.get("page"), "el": exact[0] if exact else finding_element(issue, r),
                    "els": exact, "el_exact": bool(exact), "claim_id": tg.get("claim_id") or "", "check": tg.get("check") or "",
                    "printed": tg.get("printed") or "", "domain": r.get("domain"),
                    "risk": r.get("risk"), "verdict": r.get("verdict"), "claim": r.get("claim"), "evidence": r.get("evidence"),
                    "urls": r.get("urls") or [], "correction": r.get("correction") or "", "source": r.get("printed_source") or "",
                    "blocker": is_blocker(r), "trend": trend, "disposition": disp.get(fp)})
    # Fixed: verified now, or a check that no longer fires. A claim that is no longer assessed at all is lost from the
    # inventory: a coverage regression, never a fix.
    now_claims = {(r.get("target") or {}).get("claim_id") for r in rows if (r.get("target") or {}).get("claim_id")}
    fixed, lost = [], []
    for pfp, r in prev.items():
        if r.get("verdict") == "VERIFIED" or str(r.get("id") or "").endswith("-S"):
            continue
        cid = (r.get("target") or {}).get("claim_id") or ""
        rec = {"fp": pfp, "page": r.get("page"), "claim": r.get("claim"), "verdict": r.get("verdict")}
        if pfp in now and by_fp[pfp].get("verdict") == "VERIFIED":
            fixed.append(rec)
        elif pfp not in now and cid and cid not in now_claims:
            lost.append(rec)
        elif pfp not in now and not cid:
            fixed.append(rec)
    # A claim and its provenance row are one finding; the provenance rides with its claim.
    ids = {f["id"]: f for f in out}
    paired = []
    for f in out:
        base = ids.get((f["id"] or "")[:-2]) if (f["id"] or "").endswith("-S") else None
        if base is not None:
            base["provenance"] = {"verdict": f["verdict"], "evidence": f["evidence"], "fp": f["fp"]}
            base["blocker"] = base["blocker"] or f["blocker"]
        else:
            paired.append(f)
    out = paired
    for f in out:
        f["group"] = finding_group(f)
        f["holds"] = finding_cap(f)
        f["section"] = "unread" if f.get("verdict") == "UNTESTED" else f.get("risk") if f.get("risk") in ("critical", "major") else "minor"
    order = {"critical": 0, "major": 1, "minor": 2}
    out.sort(key=lambda f: (not f["blocker"], order.get(f["risk"], 3), f["page"] if isinstance(f["page"], int) else 9999, f["id"] or ""))
    groups = {}
    for f in out:
        g = groups.setdefault(f["group"], {"key": f["group"], "n": 0, "blockers": 0, "pages": set(), "domain": f["domain"]})
        g["n"] += 1
        g["blockers"] += f["blocker"]
        g["pages"].add(f["page"])
    groups = sorted(({**g, "pages": sorted(x for x in g["pages"] if isinstance(x, int))} for g in groups.values()), key=lambda g: (-g["blockers"], -g["n"]))
    score = _json(os.path.join(build_dir(bid), "score.json"), {})
    why = finding_why(out, score)
    by_source, actions = finding_by_source(out)
    carried = sum(1 for v in issue.get("verifications") or [] if v.get("carried"))     # Confirmations from earlier issues
    return {"build": st, "findings": out, "why": why, "raw": score.get("raw_score"), "by_source": by_source, "actions": actions, "carried": carried,
            "sections": finding_sections(out), "fixed": fixed, "lost": lost, "blockers": sum(f["blocker"] for f in out), "groups": groups,
            "score": {k: score.get(k) for k in ("score", "decision", "assessment_status", "domain_scores", "caps", "status_counts", "pages_reviewed", "pages_total", "measures")},
            "dispositions": DISPOSITIONS}


def finding_by_source(out):
    """The blockers grouped by the source page they were read on (one signed decision covers a page's figures), and
    how many editor actions the issue still needs: a page with an undecided blocker is one action, a blocker with no
    source page is one more. ([{url, host, fps, n, open, pages, verdicts}], {needed, pages, singles})."""
    from urllib.parse import urlparse
    groups = {}
    singles = 0
    for f in out:
        if not f.get("blocker"):
            continue
        url = (f.get("urls") or [""])[0]
        if not url.startswith(("http://", "https://")) or f.get("check"):
            singles += 0 if f.get("disposition") else 1
            continue
        g = groups.setdefault(url, {"url": url, "host": (urlparse(url).hostname or "").removeprefix("www."), "source": f.get("source") or "",
                                    "fps": [], "n": 0, "open": 0, "pages": set(), "verdicts": {}})
        g["fps"].append(f["fp"])
        g["n"] += 1
        g["open"] += 0 if f.get("disposition") else 1
        if isinstance(f.get("page"), int):
            g["pages"].add(f["page"])
        g["verdicts"][f.get("verdict") or ""] = g["verdicts"].get(f.get("verdict") or "", 0) + 1
    lst = sorted(({**g, "pages": sorted(g["pages"])} for g in groups.values()), key=lambda g: (-g["open"], -g["n"], g["host"]))
    pages = sum(1 for g in lst if g["open"])
    return lst, {"needed": pages + singles, "pages": pages, "singles": singles}


# What holds the score: each cap PIQB applied (piqb/score.py), lowest first, with the findings that trigger it, so the
# editor starts with what decides the number. A finding's section is its gravity: what it holds, then its risk.
CAP_RULES = (("critical_error", "A critical claim false or misleading", lambda f: f.get("risk") == "critical" and f.get("verdict") in ("FALSE", "MISLEADING")),
             ("incomplete", "Claims not read yet", lambda f: f.get("verdict") == "UNTESTED"),
             ("material_error", "A major claim false or misleading", lambda f: f.get("risk") == "major" and f.get("verdict") in ("FALSE", "MISLEADING")),
             ("material_unverified", "A material claim unsupported or only qualified", lambda f: f.get("risk") != "minor" and f.get("verdict") in ("UNSUPPORTED", "QUALIFIED")))
SECTIONS = (("critical", "Critical"), ("major", "Major"), ("unread", "Not read yet"), ("minor", "Minor"))


def finding_cap(f):
    return next((k for k, _l, hit in CAP_RULES if hit(f)), "")


def finding_why(findings, score):
    """[{cap, at_most, label, n, decided, binding}] lowest cap first; binding: the cap that sets the score."""
    caps = (score or {}).get("caps") or {}
    out = []
    for k, label, hit in CAP_RULES:
        if k not in caps:
            continue
        mine = [f for f in findings if hit(f)]
        out.append({"cap": k, "at_most": caps[k], "label": label, "n": len(mine), "decided": sum(1 for f in mine if f.get("disposition")),
                    "pages": sorted({f["page"] for f in mine if isinstance(f.get("page"), int)})[:40]})
    if (score or {}).get("pages_total") and score.get("pages_reviewed") != score.get("pages_total") and "incomplete" in caps:
        for w in out:
            if w["cap"] == "incomplete":
                w["label"] = f"Pages not read ({score.get('pages_reviewed')} of {score.get('pages_total')})" if not w["n"] else w["label"]
    out.sort(key=lambda w: w["at_most"])
    raw = (score or {}).get("raw_score")
    for i, w in enumerate(out):
        w["binding"] = i == 0 and (raw is None or w["at_most"] < raw)
    return out


def finding_sections(findings):
    """Each finding's section by gravity: critical and major by risk, unread claims on their own (an online PIQB run
    reads them, not a decision one by one), the rest minor. [{key, label, n, decided, blockers}]."""
    out = []
    for k, label in SECTIONS:
        mine = [f for f in findings if f.get("section") == k]
        if mine:
            out.append({"key": k, "label": label, "n": len(mine), "decided": sum(1 for f in mine if f.get("disposition")),
                        "blockers": sum(1 for f in mine if f.get("blocker"))})
    return out


def issue_dispose(bid, fp, disp, rationale="", source="", acc=None, sign=None):
    """The editor's disposition of one finding, kept with their identity and the time (append-only). A rejection,
    qualification or exception needs a rationale, a verification or qualification a source. Every decision is signed:
    sign is the name the editor typed or confirmed for this one decision, and must be the name their device signs as."""
    return issue_dispose_many(bid, [fp], disp, rationale, source, acc, sign)[0]


# What one decision may cover when it is made for every figure read on one source page: a page's figures read
# and confirmed, sent back for a source, put off or set aside as PIQB's misreading. Fix and Remove stay one by one.
GROUP_DISPOSITIONS = ("verified", "needs_source", "defer", "false_positive")


def issue_dispose_many(bid, fps_in, disp, rationale="", source="", acc=None, sign=None):
    """One signed decision for several findings (the figures read on one source page), each kept as its own record
    with the same signature, rationale and source, so every figure still has its own decision. Returns the records."""
    who = editor_identity(acc)
    _need(who, "edit")
    if not who["name"]:
        raise ValueError("Choose the name you sign with first: every decision is signed.")
    if not sign or editor_name_key(sign) != editor_name_key(who["name"]):
        raise ValueError(f"Sign this decision as {who['name']}.")
    st = build_read(bid)
    if st["status"] in LOCKED_STATES + (ST_REVOKED, ST_SUPERSEDED):
        raise ValueError(f"This build is {st['status'].lower()}; open the current revision.")
    if disp not in DISPOSITIONS:
        raise ValueError("Pick a disposition.")
    fps_in = [str(x) for x in fps_in or [] if x]
    if not fps_in:
        raise ValueError("No finding picked.")
    if len(fps_in) > 1 and disp not in GROUP_DISPOSITIONS:
        raise ValueError(f"{DISPOSITIONS[disp]} is decided one finding at a time.")
    rows = _rows(bid)
    fps = finding_fps(rows)
    missing = [x for x in fps_in if x not in fps]
    if missing:
        raise LookupError("No such finding on this build." if len(fps_in) == 1 else f"{len(missing)} of these findings are not on this build.")
    rationale = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(rationale or "")).strip()[:DISP_TEXT_MAX]
    source = str(source or "").strip()[:500]
    if disp in NEEDS_RATIONALE and not rationale:
        raise ValueError(f"{DISPOSITIONS[disp]} needs a rationale.")
    if disp in NEEDS_SOURCE and not re.match(r"https?://\S+$", source):
        raise ValueError(f"{DISPOSITIONS[disp]} needs the link to its source.")
    if len(fps_in) > 1 and disp == "verified":
        # one page's figures: each must have been read on the page named as the source
        off = [x for x in fps_in if source not in (rows[fps.index(x)].get("urls") or [])]
        if off:
            raise ValueError(f"{len(off)} of these figures were not read on {source}; decide them on their own.")
    claims = {c.get("id"): c for c in _json(os.path.join(build_dir(bid), "issue.json"), {}).get("claims") or []} if disp == "verified" else {}
    at, out = time.time(), []
    with open(os.path.join(build_dir(st["root"]), "dispositions.jsonl"), "a", encoding="utf-8") as f:
        for fp in fps_in:
            row = rows[fps.index(fp)]
            rec = {"fp": fp, "disp": disp, "rationale": rationale, "source": source, "at": at, "build": bid,
                   "claim_id": (row.get("target") or {}).get("claim_id") or "", "signed": who["name"],
                   "who": {k: who[k] for k in ("device", "profile", "name", "role")}}
            if len(fps_in) > 1:
                rec["group"] = len(fps_in)                    # decided with the page's other figures, in one signed action
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.append((rec, row))
    if len(fps_in) == 1:
        audit(bid, "disposition", out[0][0]["who"], fp=fps_in[0], disp=disp)
    else:
        audit(bid, "disposition_group", out[0][0]["who"], fps=fps_in, disp=disp, source=source, n=len(fps_in))
    if disp == "verified":
        # kept beyond this issue: every later issue printing the same claim carries it while the page read is unchanged
        from piquet.proseverify import ver_add  # imported when called: defined later
        for rec, row in out:
            claim = claims.get(rec["claim_id"]) if rec["claim_id"] else None
            if claim:
                ver_add(claim, row, source, who.get("name", ""), bid, rec["at"])
    if st["status"] == ST_DRAFT:
        build_move(bid, ST_REVIEW, out[0][0]["who"])
    return [rec for rec, _row in out]


def build_pages(bid):
    """The build's numbered page drawings and the meta they were printed with: ([{no, sid, title, kind, svg}], meta)."""
    d = _json(os.path.join(build_dir(bid), "pages.json"), None)
    if not d:
        raise LookupError("This build kept no page drawings (it was built before R14); rebuild it to review its pages.")
    return d.get("pages") or [], d.get("meta") or {}, d.get("companion") or ""


def build_page_svg(bid, no):
    pages, _, _ = build_pages(bid)
    p = next((x for x in pages if str(x.get("no")) == str(no)), None)
    if not p:
        raise LookupError("No such page.")
    return p["svg"]


BUILD_FILES = {"pdf": ("prose.pdf", "application/pdf"), "sources": ("prose-sources.pdf", "application/pdf"),
               "report": ("report.md", "text/markdown; charset=utf-8"), "claims": ("claims.csv", "text/csv; charset=utf-8"),
               "issue": ("issue.json", "application/json")}


def build_file(bid, what):
    """(bytes, content type, download name) of one of the build's files."""
    if what not in BUILD_FILES:
        raise LookupError("No such file.")
    name, ctype = BUILD_FILES[what]
    st = build_read(bid)
    try:
        with open(os.path.join(build_dir(bid), name), "rb") as f:
            data = f.read()
    except OSError as e:
        raise LookupError("This build has no such file.") from e
    signed = st["status"] in LOCKED_STATES
    base = f"piquet-prose-{bid}" + ("" if signed else "-DRAFT-not-editor-approved")
    return data, ctype, base + os.path.splitext(name)[1]


# ================================================================ the issue editor: patches on the page drawings
# Each element's editable properties by tag. Nothing outside these is ever written: no href, style, script or event.
EDIT_SCHEMA = {
    "text": ("text", "x", "y", "font-size", "font-weight", "font-style", "fill", "text-anchor", "opacity", "display", "transform"),
    "tspan": ("text", "x", "y", "dx", "dy", "font-size", "font-weight", "fill", "display"),
    "rect": ("x", "y", "width", "height", "rx", "fill", "stroke", "stroke-width", "opacity", "display", "transform"),
    "circle": ("cx", "cy", "r", "fill", "stroke", "stroke-width", "opacity", "display", "transform"),
    "ellipse": ("cx", "cy", "rx", "ry", "fill", "stroke", "stroke-width", "opacity", "display", "transform"),
    "line": ("x1", "y1", "x2", "y2", "stroke", "stroke-width", "opacity", "display", "transform"),
    "polyline": ("points", "fill", "stroke", "stroke-width", "opacity", "display", "transform"),
    "polygon": ("points", "fill", "stroke", "stroke-width", "opacity", "display", "transform"),
    "path": ("d", "fill", "stroke", "stroke-width", "opacity", "display", "transform"),
    "image": ("x", "y", "width", "height", "opacity", "display", "transform"),
    "g": ("transform", "fill", "stroke", "opacity", "display"),
    "a": ("display",),
    "use": ("x", "y", "opacity", "display", "transform"),
    "svg": (),
}
_NUM = r"-?\d+(?:\.\d+)?"
EDIT_VALUE = {
    "x": rf"{_NUM}(?:%|px)?", "y": rf"{_NUM}(?:%|px)?", "dx": _NUM, "dy": _NUM, "width": rf"{_NUM}(?:%|px)?", "height": rf"{_NUM}(?:%|px)?",
    "rx": _NUM, "ry": _NUM, "r": _NUM, "cx": _NUM, "cy": _NUM, "x1": _NUM, "y1": _NUM, "x2": _NUM, "y2": _NUM,
    "font-size": rf"{_NUM}(?:px|pt)?", "font-weight": r"normal|bold|[1-9]00", "font-style": r"normal|italic",
    "text-anchor": r"start|middle|end", "opacity": r"0|1|0?\.\d+", "stroke-width": _NUM, "display": r"none|inline",
    "fill": r"none|#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|[a-zA-Z]{3,20}", "stroke": r"none|#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|[a-zA-Z]{3,20}",
    "points": rf"(?:{_NUM}[ ,]+{_NUM}\s*)+", "d": r"[MmLlHhVvCcSsQqTtAaZz0-9.,\-\s]{1,20000}",
    "transform": rf"(?:\s*(?:translate|scale|rotate)\(\s*{_NUM}(?:[ ,]+{_NUM}){{0,2}}\s*\)\s*)+",
}
EDIT_TEXT_MAX = 600


def _tag_at(svg, el):
    """(start, end of the start tag, tag name) of element data-pq=el in svg, or raise LookupError."""
    m = re.search(rf'<(\w+)\b[^>]*\sdata-pq="{int(el)}"[^>]*?(/?)>', svg)
    if not m:
        raise LookupError("No such element on this page.")
    return m.start(), m.end(), m.group(1).lower()


def _attr_get(start_tag, name):
    m = re.search(rf'\s{re.escape(name)}="([^"]*)"', start_tag)
    return html.unescape(m.group(1)) if m else None


def _attr_set(start_tag, name, value):
    v = html.escape(str(value), quote=True)
    if re.search(rf'\s{re.escape(name)}="[^"]*"', start_tag):
        return re.sub(rf'(\s{re.escape(name)}=")[^"]*(")', lambda m: m.group(1) + v + m.group(2), start_tag, count=1)
    return re.sub(r"(/?>)$", lambda m: f' {name}="{v}"' + m.group(1), start_tag, count=1)


def _text_span(svg, el):
    """(start, end) of the text an element prints (between its start tag and its </text> or </tspan>)."""
    s, e, tag = _tag_at(svg, el)
    if tag not in ("text", "tspan"):
        raise ValueError("Only text elements have text.")
    close = svg.find(f"</{tag}>", e)
    if close < 0:
        raise LookupError("This text element is not closed.")
    return e, close


def element_props(svg, el):
    """The element's tag and current editable values."""
    s, e, tag = _tag_at(svg, el)
    st = svg[s:e]
    out = {"tag": tag, "el": int(el), "props": {}}
    if _attr_get(st, "data-pxmark") == "1":
        return dict(out, locked=True)                    # the title-page mark: Piquet sets it (draft, then the signature)
    for k in EDIT_SCHEMA.get(tag, ()):
        if k == "text":
            a, b = _text_span(svg, el)
            out["props"]["text"] = html.unescape(re.sub(r"<[^>]+>", "", svg[a:b])).strip()
        else:
            out["props"][k] = _attr_get(st, k)
    return out


def edit_check(tag, prop, value):
    if prop not in EDIT_SCHEMA.get(tag, ()):
        raise ValueError(f"A {tag} has no editable {prop}.")
    value = str(value)
    if prop == "text":
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
        if len(value) > EDIT_TEXT_MAX:
            raise ValueError(f"At most {EDIT_TEXT_MAX} characters.")
        return value
    if value == "":
        return value
    if not re.fullmatch(EDIT_VALUE[prop], value.strip()):
        raise ValueError(f"Not a {prop} value: {value[:40]}")
    if prop == "font-size" and float(re.match(r"-?[\d.]+", value.strip()).group(0)) < EP_MIN_PX:
        raise ValueError(f"Text stays at {EP_MIN_PX} or larger: the book's smallest type (6.5 pt printed).")
    return value.strip()


def element_apply(svg, el, prop, value):
    """The page with one property of one element set; text is escaped and replaces any tspans inside."""
    s, e, tag = _tag_at(svg, el)
    value = edit_check(tag, prop, value)
    if prop == "text":
        a, b = _text_span(svg, el)
        return svg[:a] + html.escape(value, quote=False) + svg[b:]
    st = svg[s:e]
    st = re.sub(rf'\s{re.escape(prop)}="[^"]*"', "", st, count=1) if value == "" else _attr_set(st, prop, value)
    return svg[:s] + st + svg[e:]


def element_claims(bid, page, el):
    """The claims a page element prints (the build's machine-readable copy names each claim's elements)."""
    issue = _json(os.path.join(build_dir(bid), "issue.json"), {})
    pg = next((p for p in issue.get("pages") or [] if str(p.get("no")) == str(page)), {})
    return [{k: c.get(k) for k in ("id", "figure", "value", "source", "url")} for c in pg.get("claims") or [] if str(el) in [str(e) for e in c.get("el") or []]]


def _claim_meta(svg, changes):
    """The page with its figure table changed as the editor's claim edits say: each claim's value and source link,
    and marked as one the page must print, so a reprint that no longer prints it is caught (claim-not-printed)."""
    from piquet.prosemr import mr_read_meta, mr_with_meta  # imported when called
    meta = mr_read_meta(svg) or {}
    src = list(meta.get("sources") or [])
    for cid, new in changes.items():
        m = re.fullmatch(r"p\d+-s(\d+)", cid or "")
        if not m or int(m.group(1)) > len(src):
            continue
        k = int(m.group(1)) - 1
        row = dict(src[k]) if isinstance(src[k], dict) else {"figure": src[k][0], "value": src[k][1], "source": src[k][2], "url": src[k][3] if len(src[k]) > 3 else ""}
        # an editor's figure is an override of this issue only. The source's own record is kept beside it (the
        # evidence repository is not touched: the source still needs its own correction), and the claim says so.
        first = row.get("override") or {}
        was = {"value": first.get("was", row.get("value", "")), "source": first.get("was_source", row.get("source", "")),
               "url": first.get("was_url", row.get("url", ""))}
        row.update(value=new["value"], printed="page", edited_by=new.get("editor", ""),
                   override={"was": was["value"], "was_source": was["source"], "was_url": was["url"], "value": new["value"],
                             "url": new.get("url", ""), "reason": new.get("reason", ""), "editor": new.get("editor", ""), "at": new.get("at")})
        if new.get("url"):
            row.update(url=new["url"], source=new.get("source") or row.get("source", ""))
        if new.get("unsourced"):
            row["unsourced"] = True          # the editor gave no source: the page prints DRAFT until one is given or released
        else:
            row.pop("unsourced", None)
        src[k] = row
    meta["sources"] = src
    return mr_with_meta(svg, meta)


def _edits_path(bid):
    return os.path.join(build_dir(bid), "edits.json")


def edits_read(bid):
    """The build's patch layer: {"edits": [...], "at": how many are applied (the rest can be redone)}."""
    d = _json(_edits_path(bid), {"edits": [], "at": 0})
    d["at"] = max(0, min(int(d.get("at") or 0), len(d.get("edits") or [])))
    return d


def _edits_write(bid, d):
    tmp = _edits_path(bid) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, _edits_path(bid))


def edits_active(bid):
    d = edits_read(bid)
    return d["edits"][:d["at"]]


def pages_edited(bid, edits=None, printed=False):
    """The build's pages with its applied edits (or the edits given), in order: property edits, the PROSE Editor's
    operations and its page operations (piquet/prosestudio.py). Each page keeps its key ("no" is the key) unless
    printed, when they are numbered 1, 2, 3 in their order as the book prints them."""
    from piquet.prosestudio import apply_edits, pages_numbered  # imported when called: defined later
    pages, meta, comp = build_pages(bid)
    out = apply_edits(pages, edits if edits is not None else edits_active(bid), element_apply, _map_sync, _claim_meta)
    out = [dict(p, no=p["key"]) for p in out]
    return (pages_numbered(out) if printed else out), meta, comp


def _forges_mark(text):
    """Whether a text an editor types reads like the sign-off or approval line Piquet prints on a signed candidate."""
    k = editor_name_key(text)
    return any(w in k for w in ("editorsignoff", "editorsignedoff", "noteditorapproved", "editorapproved"))


MAP_PT_TOL = 1.5      # how near (page units) a marker's centre must sit to a point its map placed to be that point


def _num_attr(tag, name):
    try:
        return float(_attr_get(tag, name))
    except (TypeError, ValueError):
        return None


def _map_sync(before, after, x):
    """a map marker the editor moved or hid moves or leaves the map's placed points too, so the machine-readable
    copy's GeoJSON says where the page now draws it. A marker is a circle or ellipse drawn on a point its map placed
    (MapLog). Anything else, or a marker not found among the points, leaves the page's metadata as it was."""
    if x.get("tag") not in ("circle", "ellipse") or x.get("prop") not in ("cx", "cy", "display"):
        return after
    from piquet.prosemr import mr_read_meta, mr_with_meta, mr_unproject  # imported when called
    meta = mr_read_meta(after) or {}
    maps = meta.get("maps") or []
    if not maps:
        return after
    try:
        s, e, _ = _tag_at(before, x["el"])
        s2, e2, _ = _tag_at(after, x["el"])
    except LookupError:
        return after
    old, new = before[s:e], after[s2:e2]
    ox, oy = _num_attr(old, "cx"), _num_attr(old, "cy")
    if ox is None or oy is None:
        return after
    nx, ny = _num_attr(new, "cx"), _num_attr(new, "cy")
    nx, ny = ox if nx is None else nx, oy if ny is None else ny
    hidden = (_attr_get(new, "display") or "") == "none"
    near = lambda p: abs(p[2] - ox) <= MAP_PT_TOL and abs(p[3] - oy) <= MAP_PT_TOL
    for m in maps:
        pts = m.get("points") or []
        k = next((i for i, p in enumerate(pts) if len(p) >= 4 and near(p)), None)
        if k is not None and hidden:
            m["hidden"] = (m.get("hidden") or []) + [dict(point=pts.pop(k), el=x["el"])]
        elif k is not None:
            try:
                lat, lon = mr_unproject(m["projection"], nx, ny)
            except (KeyError, TypeError, ZeroDivisionError):
                return after
            m["moved"] = (m.get("moved") or []) + [{"was": pts[k], "el": x["el"]}]
            pts[k] = [round(lat, 4), round(lon, 4), round(nx, 1), round(ny, 1)]
        elif not hidden and x["prop"] == "display":
            back = next((h for h in m.get("hidden") or [] if h.get("el") == x["el"]), None)
            if not back:
                continue
            m["hidden"] = [h for h in m["hidden"] if h is not back]
            pts.append(back["point"])
        else:
            continue
        m["points"] = pts
        return mr_with_meta(after, meta)
    return after


def comp_with_overrides(comp, edits):
    """the source-table companion of a revision with the editor's figures listed after the sources' tables, each
    with the source's own value beside it, so the companion and the pages say the same thing."""
    rows = {}
    for x in edits:
        for c in x.get("claims") or []:
            first = rows.get(c["id"])
            rows[c["id"]] = dict(c, page=x["page"], old=first["old"] if first else c.get("old"))
    if not rows or not comp:
        return comp
    tr = "".join(f"<tr><td>p. {int(c['page'])}</td><td>{ep_e(c.get('figure', ''))}</td><td><b>{ep_e(c.get('value', ''))}</b></td>"
                 f"<td>{ep_e(c.get('old', ''))} ({ep_e(c.get('source', ''))})</td><td>{ep_e(c.get('url', ''))}</td><td>{ep_e(c.get('reason', ''))}</td>"
                 f"<td>{ep_e(c.get('editor', ''))}</td></tr>" for c in rows.values())
    sec = (f"<section class=srcs><h2>Editor's figures in this issue</h2><table><thead><tr><th>Page</th><th>Figure</th><th>Printed</th>"
           f"<th>Source's figure</th><th>Evidence</th><th>Reason</th><th>Editor</th></tr></thead><tbody>{tr}</tbody></table></section>")
    k = comp.rfind("</body>")
    return comp[:k] + sec + comp[k:] if k >= 0 else comp + sec


def draft_page_svg(bid, no):
    pages, _, _ = pages_edited(bid)
    p = next((x for x in pages if str(x.get("no")) == str(no)), None)
    if not p:
        raise LookupError("No such page.")
    return p["svg"]


def _editable(bid, who):
    _need(who, "edit")
    st = build_read(bid)
    if st["status"] in (ST_REVOKED, ST_SUPERSEDED):
        raise ValueError(f"This build is {st['status'].lower()}; open the current revision.")
    return st


def issue_edit(bid, page, el, prop, value, reason="", source="", finding="", acc=None, claim_value=None, draft=False):
    """One edit to one element of one page, on the build's patch layer (the build's own files never change). A signed
    build is edited the same way: reassessing makes a new unsigned revision and the signed one stays as it was.
    P4: a text that prints a claim's figure is a semantic edit: when the new text no longer prints the claim's value, the
    claim's new value (claim_value) and its source link (source) come with it, and the claim record changes too."""
    from piquet.prosemr import mr_numbers, mr_norm  # imported when called
    who = editor_identity(acc)
    st = _editable(bid, who)
    svg = draft_page_svg(bid, page)
    before = element_props(svg, el)
    if before.get("locked"):
        raise ValueError("The title-page mark is set by Piquet: the draft mark until sign-off, then the signature.")
    if prop == "text" and _forges_mark(value):
        raise ValueError("Only a signed candidate carries a sign-off or approval line; Piquet prints it.")
    if prop not in before["props"]:
        raise ValueError(f"A {before['tag']} has no editable {prop}.")
    new_svg = element_apply(svg, el, prop, value)
    changed = []
    if prop == "text":
        for c in element_claims(bid, page, el):
            nums = [mr_norm(n) for n in mr_numbers(str(c.get("value") or ""))]
            if nums and all(n in mr_norm(value) for n in nums):
                continue                                 # still prints the claim's figure: presentation only
            sourced = bool(re.match(r"https?://\S+$", str(source or "")))
            if claim_value is None or not str(claim_value).strip():
                if not draft:
                    raise ValueError(f"This text prints the figure “{c['figure']}: {c['value']}”. Give its new value and the source link for it.")
                got = mr_numbers(str(value))
                claim_value = got[0] if got else str(value)[:60]
            if not sourced and not draft:
                raise ValueError("A changed figure needs the link to its source (or save the page as DRAFT).")
            if sourced and not str(reason or "").strip():
                raise ValueError("Say why the figure changes: an editor's figure stands apart from its source and needs a reason.")
            changed.append({"id": c["id"], "figure": c["figure"], "old": c["value"], "value": str(claim_value).strip()[:200], "url": source if sourced else "",
                            "source": c.get("source") or "", "was_url": c.get("url") or "", "editor": who["name"],
                            "reason": str(reason or "").strip()[:DISP_TEXT_MAX] or ("No source given: the page prints DRAFT" if not sourced else ""),
                            "at": time.time(), **({} if sourced else {"unsourced": True})})
    d = edits_read(bid)
    rec = {"page": int(page), "el": int(el), "tag": before["tag"], "prop": prop, "old": before["props"][prop],
           "new": edit_check(before["tag"], prop, value), "reason": str(reason or "")[:DISP_TEXT_MAX], "source": str(source or "")[:500],
           "finding": str(finding or "")[:24], "who": {k: who[k] for k in ("device", "profile", "name", "role")}, "at": time.time(), "build": bid,
           "claims": changed}
    d["edits"] = d["edits"][:d["at"]] + [rec]
    d["at"] = len(d["edits"])
    _edits_write(bid, d)
    audit(bid, "edit", rec["who"], page=rec["page"], el=rec["el"], prop=prop)
    if st["status"] in (ST_DRAFT, ST_REVIEW, ST_READY, ST_CANDIDATE):
        build_move(bid, ST_EDIT, rec["who"], assessed_status=st["status"])
    return {"edit": rec, "props": element_props(new_svg, el)["props"], "n": d["at"], "draft": any(c.get("unsourced") for c in changed)}


def _back_if_clean(bid, d, who):
    """With every edit taken back, the build is again exactly what PIQB assessed: back to that state."""
    st = build_read(bid)
    if d["at"] == 0 and st["status"] == ST_EDIT:
        build_move(bid, st.get("assessed_status") if st.get("assessed_status") in (ST_REVIEW, ST_READY, ST_CANDIDATE) else ST_REVIEW, who)


def issue_undo(bid, redo=False, acc=None):
    who = editor_identity(acc)
    _editable(bid, who)
    d = edits_read(bid)
    if redo and d["at"] < len(d["edits"]):
        d["at"] += 1
    elif not redo and d["at"] > 0:
        d["at"] -= 1
    else:
        raise ValueError("Nothing to redo." if redo else "Nothing to undo.")
    _edits_write(bid, d)
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    audit(bid, "redo" if redo else "undo", signer, at=d["at"])
    _back_if_clean(bid, d, signer)
    if redo and build_read(bid)["status"] in (ST_REVIEW, ST_READY, ST_CANDIDATE):
        build_move(bid, ST_EDIT, signer, assessed_status=build_read(bid)["status"])
    return {"n": d["at"], "of": len(d["edits"])}


def issue_revert(bid, page=None, el=None, acc=None):
    """Take back the applied edits of one element, one page or (neither given) all of them. Kept in the history."""
    who = editor_identity(acc)
    _editable(bid, who)
    d = edits_read(bid)
    act = d["edits"][:d["at"]]
    keep = [x for x in act if not ((page is None or str(x["page"]) == str(page)) and (el is None or str(x["el"]) == str(el)))]
    gone = len(act) - len(keep)
    d["reverted"] = (d.get("reverted") or []) + [dict(x, reverted_at=time.time()) for x in act if x not in keep]
    d["edits"], d["at"] = keep, len(keep)
    _edits_write(bid, d)
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    audit(bid, "revert", signer, page=page, el=el, n=gone)
    _back_if_clean(bid, d, signer)
    return {"n": d["at"], "reverted": gone}


# ---------------------------------------------------------------- the editor's session: saving is the editor's choice
# Each change is written to the patch layer as it is made (so a dropped connection loses nothing), but the PROSE Editor
# keeps a copy of the layer as it stood when it opened. Save keeps the changes since then; Cancel puts the copy back.
def _sess_path(bid):
    return _edits_path(bid) + ".session"


def _sess_pending(d, snap):
    """How many changes the open session holds: edits added since the copy plus edits of the copy taken away."""
    if not snap:
        return 0
    a, b = d["edits"][:d["at"]], (snap.get("edits") or [])[:int(snap.get("at") or 0)]
    k = 0
    while k < min(len(a), len(b)) and a[k] == b[k]:
        k += 1
    return (len(a) - k) + (len(b) - k)


def issue_session(bid, act, acc=None):
    """begin: keep a copy of the patch layer, unless a session left open (a closed tab) still holds one; keep: the
    changes stand and the copy goes; discard: the copy is put back and the build returns to the state it had."""
    who = editor_identity(acc)
    st = _editable(bid, who)
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    d, path = edits_read(bid), _sess_path(bid)
    snap = _json(path, None)
    if act == "begin":
        if not snap:
            snap = {"edits": d["edits"], "at": d["at"], "reverted": d.get("reverted") or [], "status": st["status"], "opened": time.time(), "who": signer}
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        return {"pending": _sess_pending(d, snap), "since": snap.get("opened")}
    if act not in ("keep", "discard"):
        raise ValueError("Save or cancel?")
    n = _sess_pending(d, snap)
    if snap and act == "discard" and n:
        d.update(edits=snap.get("edits") or [], at=int(snap.get("at") or 0), reverted=snap.get("reverted") or [])
        _edits_write(bid, d)
        was, now = snap.get("status"), build_read(bid)["status"]
        if now == ST_EDIT and was in (ST_REVIEW, ST_READY, ST_CANDIDATE) and was in ISSUE_FLOW.get(now, set()):
            build_move(bid, was, signer)
        else:
            _back_if_clean(bid, d, signer)
    if snap:
        try:
            os.remove(path)
        except OSError:
            pass
    if n:
        audit(bid, "save" if act == "keep" else "discard", signer, n=n)
    return {"pending": 0, act: n}


def issue_editor_view(bid, page):
    """What the editor shows for a page: its edits, the issue's pages in their order (each with its key, its place and
    whether it prints a figure without a source), the page's maps, and how the issue stands."""
    from piquet.prosemr import mr_read_meta  # imported when called
    st = build_read(bid)
    pages, _, _ = pages_edited(bid)
    d = edits_read(bid)
    cur = next((p for p in pages if str(p["no"]) == str(page)), pages[0] if pages else None)
    maps = [{"frame": m.get("frame"), "bounds": m.get("bounds"), "draw": m.get("draw") or {}} for m in (mr_read_meta(cur["svg"]).get("maps") or [])] if cur else []
    return {"build": st, "pages": [{"no": p["no"], "pos": i + 1, "title": p.get("title", ""), "new": str(p.get("sid", "")).startswith("px:"),
                                    "unsourced": bool(p.get("unsourced")), "released": "released by" in p["svg"] and 'data-pxmark="1" data-role="foot"' in p["svg"]}
                                   for i, p in enumerate(pages)],
            "page": int(cur["no"]) if cur else int(page), "maps": maps,
            "edits": [x for x in d["edits"][:d["at"]] if str(x.get("page", x.get("key"))) == str(page)], "n": d["at"], "of": len(d["edits"]),
            "pending": _sess_pending(d, _json(_sess_path(bid), None)),
            "schema": {k: list(v) for k, v in EDIT_SCHEMA.items()}}


# ================================================================ the reassessment loop
REASSESS = {"run": False, "bid": "", "step": "", "at": 0, "result": None, "error": ""}


def issue_verifications(root):
    """The editors' sourced verifications of claims (their newest disposition of each), as the issue carries them to PIQB
: only a claim the editor marked Verified with its source link, by name and time."""
    last = {}
    for d in dispositions(root):
        if d.get("claim_id"):
            last[d["claim_id"]] = d
    return [{"claim_id": k, "source": d["source"], "editor": (d.get("who") or {}).get("name", ""), "at": d["at"]}
            for k, d in last.items() if d["disp"] == "verified" and d.get("source")]


def issue_reassess_run(bid, who, step=lambda t: None):
    """Print the build's pages with its applied edits as a new revision, assess it with PIQB and return its status. The
    parent is superseded (a signed parent stays signed: the new revision is a fork that needs its own sign-off)."""
    st = build_read(bid)
    act = edits_active(bid)
    if not act:
        raise ValueError("No edits to reassess.")
    pages, meta, comp = pages_edited(bid, printed=True)
    # a revision is unsigned, whatever it came from: the title page carries the draft mark again (a signed or
    # candidate parent's sign-off line is not carried over) and the machine-readable copy names no sign-off.
    pages = mark_cover(mark_title(pages, DRAFT_LINES), {"state": "DRAFT"})
    comp = comp_with_overrides(comp, act)
    layout = meta.get("layout") or st.get("layout") or "screen"
    meta = {k: v for k, v in dict(meta, edits=len(act), parent=bid).items() if k not in ("signoff", "candidate")}
    extra = {"edits": [{k: x.get(k) for k in ("op", "page", "el", "tag", "prop", "old", "new", "reason", "source", "finding", "at", "kind", "to", "key", "after",
                                              "from", "title", "map", "bounds", "frame", "layers", "made", "dx", "dy") if x.get(k) is not None}
                       | {"editor": (x.get("who") or {}).get("name", "")} | ({"claims": x["claims"]} if x.get("claims") else {}) for x in act],
             "unsourced": [{"page": p["no"], "claims": p["unsourced"]} for p in pages if p.get("unsourced")],
             "verifications": issue_verifications(st["root"])}
    pdf, cpdf, issue, _ = lib_print(pages, comp, meta, layout, step, newest=False, extra=extra)
    step("Scoring with PIQB (no sources read)")
    new = lib_build_keep(pdf, cpdf, pages=pages, issue=issue, meta=meta, companion=comp, parent=bid)
    if not new.get("id"):
        raise ValueError("PIQB could not score the revision: " + str(new.get("error") or ""))
    with open(os.path.join(build_dir(new["id"]), "patches.json"), "w", encoding="utf-8") as f:
        json.dump({"base": bid, "edits": act}, f, ensure_ascii=False)
    audit(new["id"], "reassessed", who, parent=bid, score=new.get("score"), decision=new.get("decision"), edits=len(act))
    if st["status"] not in LOCKED_STATES:
        build_move(bid, ST_SUPERSEDED, who, superseded_by=new["id"])
    else:
        audit(bid, "forked", who, child=new["id"])
    return new


def issue_reassess_start(bid, acc):
    who = editor_identity(acc)
    st = _editable(bid, who)
    if REASSESS["run"]:
        raise ValueError("A reassessment is running.")
    if not edits_active(bid):
        raise ValueError("No edits to reassess.")
    if not browser_bin():
        raise ValueError("Chrome is needed to print the revision.")
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    REASSESS.update(run=True, bid=bid, step="Starting", at=time.time(), result=None, error="")
    if st["status"] == ST_EDIT:
        build_move(bid, ST_REASSESSING, signer)

    def go():
        try:
            REASSESS["result"] = issue_reassess_run(bid, signer, lambda t: REASSESS.update(step=t))
        except Exception as e:
            REASSESS["error"] = str(e)[:300]
            try:
                if build_read(bid)["status"] == ST_REASSESSING:
                    build_move(bid, ST_EDIT if edits_active(bid) else ST_REVIEW, signer)
            except (LookupError, ValueError):
                pass
            record("prose", "reassess", "error", f"PROSE reassessment of {bid} stopped: {e}")
        finally:
            REASSESS["run"] = False
    job_thread(f"Reassessing {EP_BOOK} issue {bid}", go)
    return dict(REASSESS)




def issue_rescore_run(bid, who, step=lambda t: None):
    """Score a kept issue with PIQB again, as it was printed (its PDF, companion, page drawings and machine-readable copy
    unchanged): a new revision with today's PIQB, the one it came from superseded (a signed one stays signed)."""
    st = build_read(bid)
    d = build_dir(bid)
    try:
        with open(os.path.join(d, "prose.pdf"), "rb") as f:
            pdf = f.read()
    except OSError as e:
        raise ValueError("This issue kept no PDF to score.") from e
    cpdf = None
    if os.path.exists(os.path.join(d, "prose-sources.pdf")):
        with open(os.path.join(d, "prose-sources.pdf"), "rb") as f:
            cpdf = f.read()
    try:
        pages, meta, comp = build_pages(bid)
    except LookupError:
        pages, meta, comp = None, {}, None
    issue = _json(os.path.join(d, "issue.json"), None)
    step("Scoring with PIQB (no sources read)")
    new = lib_build_keep(pdf, cpdf, pages=pages, issue=issue, meta=dict(meta or {}, parent=bid), companion=comp, parent=bid)
    if not new.get("id"):
        raise ValueError("PIQB could not score it: " + str(new.get("error") or ""))
    audit(new["id"], "rescored", who, parent=bid, score=new.get("score"), decision=new.get("decision"))
    if st["status"] not in LOCKED_STATES:
        build_move(bid, ST_SUPERSEDED, who, superseded_by=new["id"])
    else:
        audit(bid, "forked", who, child=new["id"])
    return new


def issue_online_run(bid, who, step=lambda t: None, cap=None):
    """PIQB with sources read: the pages kept from earlier runs are read from their copies, new pages from the web (at
    most cap, 20 s apart, each kept for the next run). A new revision, the one it came from superseded."""
    import piqb.engine as pe
    cap = LIB_ONLINE_MAX if cap is None else cap
    n = {"read": 0}

    def fetch(url, timeout=20):
        if n["read"] >= cap:
            fetch.capped = cap                        # said as "cap reached" on the claim, not "could not be fetched"
            fetch.skipped.add(url)
            return None
        if n["read"]:
            time.sleep(20)
        n["read"] += 1
        step(f"Reading source {n['read']} of at most {cap}")
        piqb_live_note(f"Reading source {n['read']} of at most {cap}", "read", url)
        return pe.default_fetch(url, timeout)
    fetch.archive = True                              # it reads through default_fetch: an archive copy may stand in
    fetch.capped, fetch.skipped = None, set()
    st = build_read(bid)
    d = build_dir(bid)
    with open(os.path.join(d, "prose.pdf"), "rb") as f:
        pdf = f.read()
    cpdf = None
    if os.path.exists(os.path.join(d, "prose-sources.pdf")):
        with open(os.path.join(d, "prose-sources.pdf"), "rb") as f:
            cpdf = f.read()
    try:
        pages, meta, comp = build_pages(bid)
    except LookupError:
        pages, meta, comp = None, {}, None
    new = lib_build_keep(pdf, cpdf, fetch=fetch, pages=pages, issue=_json(os.path.join(d, "issue.json"), None),
                         meta=dict(meta or {}, parent=bid, tokens=st.get("tokens")), companion=comp, parent=bid, keep=True)
    if not new.get("id"):
        raise ValueError("PIQB could not score it: " + str(new.get("error") or ""))
    audit(new["id"], "assessed_online", who, parent=bid, score=new.get("score"), read=n["read"])
    nst = build_read(new["id"])
    nst["online"] = {"at": time.time(), "read": n["read"]}
    _status_write(new["id"], nst)
    if st["status"] not in LOCKED_STATES:
        build_move(bid, ST_SUPERSEDED, who, superseded_by=new["id"])
    record("prose", "online", "ok", f"Online PIQB of {EP_BOOK} issue {bid}: {n['read']} source page{'s' if n['read'] != 1 else ''} read, PIQB {new.get('score')}")
    return new


def issue_unread_urls(bid):
    """The distinct source links of the build's claims PIQB could not read, and holds no kept copy of."""
    from piquet.prosetrace import snap_dir  # imported when called: defined later
    from piqb.engine import snap_text
    held = snap_dir(DATA)
    out = []
    for r in _rows(bid):
        if isinstance(r, dict) and r.get("verdict") == "UNTESTED":
            for u in r.get("urls") or []:
                if str(u).startswith(("http://", "https://")) and u not in out and snap_text(held, u) is None:
                    out.append(u)
    return out


def issue_online_start(bid, acc):
    who = editor_identity(acc)
    _need(who, "edit")
    build_read(bid)
    if REASSESS["run"]:
        raise ValueError("PIQB is running.")
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    REASSESS.update(run=True, bid=bid, step="Starting", at=time.time(), result=None, error="")

    def go():
        try:
            REASSESS["result"] = issue_online_run(bid, signer, lambda t: REASSESS.update(step=t))
        except Exception as e:
            REASSESS["error"] = str(e)[:300]
            record("prose", "online", "error", f"Online PIQB of {EP_BOOK} issue {bid} stopped: {e}")
        finally:
            REASSESS["run"] = False
    job_thread(f"Reading the sources of {EP_BOOK} issue {bid}", go)
    return dict(REASSESS)


def issue_piqb_start(bid, acc):
    """Run PIQB on the issue picked: one with edits is printed again with them first (reassess); one without is scored
    again as it stands."""
    if edits_active(bid):
        return issue_reassess_start(bid, acc)
    who = editor_identity(acc)
    _need(who, "edit")
    build_read(bid)
    if REASSESS["run"]:
        raise ValueError("PIQB is running.")
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    REASSESS.update(run=True, bid=bid, step="Starting", at=time.time(), result=None, error="")

    def go():
        try:
            REASSESS["result"] = issue_rescore_run(bid, signer, lambda t: REASSESS.update(step=t))
        except Exception as e:
            REASSESS["error"] = str(e)[:300]
            record("prose", "piqb", "error", f"PIQB on PROSE issue {bid} stopped: {e}")
        finally:
            REASSESS["run"] = False
    job_thread(f"Running PIQB on {EP_BOOK} issue {bid}", go)
    return dict(REASSESS)

# ================================================================ the signed candidate and the release
OVERRIDE_LINE = "Signed over PIQB hold"
OVERRIDE_WHY_MIN = 10


def sign_lines(name, when=None, override=None):
    day = datetime.fromtimestamp(when or time.time(), TZ)
    out = [(SIGN_LINE + name, 22, 700, "#111111"), (f"Approved {day.day} {day:%B %Y}", 18, 400, "#333333")]
    if override:
        out.append((f"{OVERRIDE_LINE} (PIQB {override.get('score')} of {LIB_GATE}): {override.get('reason', '')}"[:150], 15, 600, "#7a4a00"))
    return out


def issue_candidate_run(bid, who, step=lambda t: None, override=None):
    """Print the build with the editor's sign-off on its title page, exactly as it would be released, and assess that
    candidate with PIQB. It becomes SIGNED CANDIDATE only when PIQB would release it; otherwise it goes to the editor with
    its findings. The build it came from is superseded either way."""
    st = build_read(bid)
    pages, meta, comp = build_pages(bid)
    when = time.time()
    pages = mark_title(pages, sign_lines(who["name"], when, override))
    # the cover names what the reader holds: this exact copy is what the editor signs, or it is never released
    pages = mark_cover(pages, {"state": "SIGNED", "editor": who["name"], "signed": when})
    layout = meta.get("layout") or st.get("layout") or "screen"
    signoff = {"editor": {"name": who["name"], "role": who.get("role") or "Editor"}, "approved": datetime.fromtimestamp(when, TZ).strftime("%Y-%m-%d"), "base": bid}
    if override:
        signoff["override"] = override     # the machine-readable copy says the editor signed over PIQB's hold, and why
    meta = dict(meta, signoff=signoff, parent=bid)
    pdf, cpdf, issue, _ = lib_print(pages, comp, meta, layout, step, newest=False,
                                    extra={"signoff": signoff, "verifications": issue_verifications(st["root"])})
    step("Scoring the signed candidate with PIQB (no sources read)")
    new = lib_build_keep(pdf, cpdf, pages=pages, issue=issue, meta=meta, companion=comp, parent=bid)
    if not new.get("id"):
        raise ValueError("PIQB could not score the candidate: " + str(new.get("error") or ""))
    audit(new["id"], "candidate", who, parent=bid, score=new.get("score"), decision=new.get("decision"), override=override)
    build_move(bid, ST_SUPERSEDED, who, superseded_by=new["id"])
    if new["status"] == ST_READY or (override and new["status"] == ST_REVIEW):
        cand = {**who, "prepared": when}
        if override and new["status"] != ST_READY:
            cand["override"] = dict(override, score=new.get("score"), decision=new.get("decision"))
        return build_move(new["id"], ST_CANDIDATE, who, candidate=cand, signoff=signoff)
    return build_read(new["id"])


def issue_candidate_start(bid, acc, override=""):
    """Prepare the signed candidate. override: the editor's reason for signing over PIQB's hold (Owner's choice on the
    PROSE page); the candidate then prints that it was signed over the hold, with the score and the reason."""
    who = editor_identity(acc)
    _need(who, "sign")
    if not who["name"]:
        raise ValueError("Choose the name to print on signed issues first.")
    st = build_read(bid)
    why = re.sub(r"\s+", " ", str(override or "")).strip()[:200]
    ovr = None
    if why and st["status"] in (ST_REVIEW, ST_EDIT, ST_READY):
        if len(why) < OVERRIDE_WHY_MIN:
            raise ValueError("Say why it is signed over PIQB's hold, in a few words.")
        if st["status"] != ST_READY:
            ovr = {"reason": why, "score": st.get("score"), "decision": st.get("decision"), "by": who["name"]}
    if st["status"] != ST_READY and not ovr:
        raise ValueError("Only a build PIQB would release can be prepared for sign-off." if st["status"] in (ST_REVIEW, ST_EDIT, ST_DRAFT)
                         else f"A build {st['status'].lower()} cannot be prepared for sign-off.")
    if edits_active(bid):
        raise ValueError("Reassess the edits first.")
    from piquet.prosestudio import PX_UNSOURCED_MARK  # imported when called: defined later
    try:
        left = [p["no"] for p in build_pages(bid)[0] if PX_UNSOURCED_MARK in p["svg"]]
    except LookupError:
        left = []                                        # a build kept before R14 has no page drawings to hold a mark
    if left:
        raise ValueError(f"Page{'s' if len(left) > 1 else ''} {', '.join(map(str, left))} print{'' if len(left) > 1 else 's'} a figure without a source: "
                         "give its source in the PROSE Editor, or release it there with User Draft Override.")
    ok, bad = build_verify(bid)
    if not ok:
        raise ValueError("Its files no longer match what PIQB assessed (" + (", ".join(bad) or "no hashes kept") + ").")
    if not ovr:
        release_check(bid)
    if REASSESS["run"]:
        raise ValueError("A print is running.")
    if not browser_bin():
        raise ValueError("Chrome is needed to print the candidate.")
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    REASSESS.update(run=True, bid=bid, step="Starting", at=time.time(), result=None, error="")

    def go():
        try:
            REASSESS["result"] = issue_candidate_run(bid, signer, lambda t: REASSESS.update(step=t), ovr)
        except Exception as e:
            REASSESS["error"] = str(e)[:300]
            record("prose", "candidate", "error", f"PROSE signed candidate of {bid} stopped: {e}")
        finally:
            REASSESS["run"] = False
    job_thread(f"Preparing {EP_BOOK} issue {bid} for sign-off", go)
    return dict(REASSESS)


def issue_signoff(bid, acc):
    """The signing editor signs the candidate they prepared: SIGNED CANDIDATE becomes APPROVED / SIGNED, bound to the
    hashes of the very files PIQB assessed (the PDF with their name on its title page and its companion), to PIQB's
    version, engine and score, and to the editor the device is signed in as. Earlier signed revisions of the issue are
    superseded. Nothing is printed again."""
    who = editor_identity(acc)
    _need(who, "sign")
    st = build_read(bid)
    if st["status"] == ST_EDIT:
        raise ValueError("This build has edits PIQB has not assessed; reassess them, or take them back, before signing.")
    if st["status"] != ST_CANDIDATE:
        raise ValueError(f"PIQB holds this build ({st.get('score')}); fix and reassess before it can be signed." if st["status"] == ST_REVIEW
                         else "Prepare it for sign-off first: the signed candidate is what is assessed and released." if st["status"] == ST_READY
                         else f"A build {st['status'].lower()} cannot be signed.")
    cand = st.get("candidate") or {}
    if cand.get("device") != who["device"] or cand.get("name") != who["name"]:
        raise ValueError(f"This candidate carries {cand.get('name') or 'another editor'}'s sign-off; only that editor can sign it.")
    if edits_active(bid):
        raise ValueError("This candidate has edits PIQB has not assessed; reassess them, or take them back, before signing.")
    ok, bad = build_verify(bid)
    if not ok:
        raise ValueError("Its files no longer match what PIQB assessed (" + (", ".join(bad) or "no hashes kept") + ").")
    ovr = cand.get("override")
    if not ovr:
        if not (str(st.get("decision", "")).startswith("RECOMMEND") and (st.get("score") or 0) >= LIB_GATE):
            raise ValueError(f"PIQB holds this build ({st.get('score')}).")
        release_check(bid)
    if not audit_verify(bid)[0]:
        raise ValueError("Its audit trail no longer holds together; it cannot be signed.")
    signer = {k: who[k] for k in ("device", "profile", "name", "role")}
    man = dict(build_manifest(bid), editor=signer, signed=time.time(), **({"override": ovr} if ovr else {}))
    man["sha256"] = hashlib.sha256(json.dumps({k: v for k, v in man.items() if k != "sha256"}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    mp = os.path.join(build_dir(bid), "manifest.json")
    if os.path.exists(mp):
        raise ValueError("This build has a signed manifest already.")
    with open(mp, "x", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    out = build_move(bid, ST_SIGNED, signer, signed=man["signed"], editor=signer, signed_hashes=st.get("hashes"), manifest_sha256=man["sha256"],
                     signed_score={k: st.get(k) for k in ("score", "decision", "benchmark", "engine", "offline")}, override=ovr)
    for b in builds_list(500):
        if b["root"] == st["root"] and b["id"] != bid and b["status"] in LOCKED_STATES:
            build_move(b["id"], ST_SUPERSEDED, signer, superseded_by=bid)
    return out


def issue_revoke(bid, reason, acc):
    who = editor_identity(acc)
    _need(who, "sign")
    reason = str(reason or "").strip()[:DISP_TEXT_MAX]
    if not reason:
        raise ValueError("Say why it is revoked.")
    return build_move(bid, ST_REVOKED, {k: who[k] for k in ("device", "profile", "name", "role")}, revoked=time.time(), revoke_reason=reason)


def signed_for(tokens, layout):
    """(status, PDF bytes) of the newest signed revision of this pick and layout whose files still match what was signed.
    Raises ValueError when there is none: drafts, failed, stale, superseded and changed builds are never sent."""
    want = list(tokens or [])
    for b in builds_list(500):
        if b["status"] not in LOCKED_STATES:
            continue
        st = build_read(b["id"])
        if list(st.get("tokens") or []) != want or (st.get("layout") or "screen") != layout:
            continue
        ok, bad = build_verify(b["id"])
        man = _json(os.path.join(build_dir(b["id"]), "manifest.json"), None)
        if man is not None:
            body = {k: v for k, v in man.items() if k != "sha256"}
            if man.get("sha256") != st.get("manifest_sha256") or hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest() != man.get("sha256") \
                    or any(build_hashes(b["id"]).get(k) != v for k, v in (man.get("files") or {}).items()):
                raise ValueError("The signed issue's manifest no longer matches its files; it cannot be sent.")
        if not ok or st.get("signed_hashes") != st.get("hashes"):
            raise ValueError(f"The signed issue's files no longer match what was signed ({', '.join(bad) or 'hashes'}); it cannot be sent.")
        with open(os.path.join(build_dir(b["id"]), "prose.pdf"), "rb") as f:
            return st, f.read()
    raise ValueError("No signed issue of this pick and layout: test it, review it and sign it off first on the PROSE page, or send it as a DRAFT.")


def draft_record(bid, sender, kind, where):
    """Log a draft sent (DRAFT across every page): on the build it came from when there is one, which stays as it was."""
    who = {k: (sender or {}).get(k, "") for k in ("device", "profile", "name", "role")}
    if bid:
        audit(bid, "sent_draft", who, destination=f"{kind}: {where}"[:300])
    record("push", "encyclopedia", "ok", f"{EP_BOOK} sent as a DRAFT ({kind}: {where})"[:300])


def send_record(bid, sender, kind, where):
    """Log a send of the signed build: build, its hashes, the signing editor, who sent it, where, when."""
    st = build_read(bid)
    who = {k: (sender or {}).get(k, "") for k in ("device", "profile", "name", "role")}
    audit(bid, "sent", who, destination=f"{kind}: {where}"[:300], hashes=st.get("hashes"), editor=(st.get("editor") or {}).get("name", ""))
    return build_move(bid, ST_SENT, who, last_sent=time.time())
