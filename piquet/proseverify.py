"""PROSE's verification ledger: an editor's sourced verification of a claim, kept beyond the issue it was made on.

A claim is known by its figure (Piquet's heading left out), its value and its source link. An editor who marks it
Verified records the source link, their name and the time, and the fingerprint of the page text PIQB read (the kept
snapshot). Every later issue that prints the same claim carries that verification to PIQB, which honours it only
while the page it reads is the same text (PIQB reads the kept snapshot first, so a record told from an unchanged page
stays verified). A claim whose value changes is a new claim and needs its own verification."""
import hashlib, json, os, re, threading, time

from piquet.core import DATA

VER_PATH = os.path.join(DATA, "encyclopedia", "verified.jsonl")
_LOCK = threading.Lock()
_HEAD_RX = re.compile(r"^\d{4}(?:-\d{2}){0,2}: [^:]{0,160}: (?=\S)")


def ver_norm_url(url):
    u = re.sub(r"^https?://(www\.)?", "", str(url or "").strip().lower())
    return u.split("#")[0].rstrip("/")


def ver_key(figure, value, url):
    """The claim's identity across issues: its own figure words, its value and its link, normalised."""
    fig = re.sub(r"\s+", " ", _HEAD_RX.sub("", str(figure or ""))).strip().lower()
    val = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    return hashlib.sha256(f"{fig}\x1f{val}\x1f{ver_norm_url(url)}".encode("utf-8")).hexdigest()[:24]


def ver_snap_of(row):
    """The fingerprint of the page text PIQB read for a finding row ("the printed link was read (abcd…)"), or ""."""
    m = re.search(r"the printed link was read \(([0-9a-f]{16})\)", str((row or {}).get("provenance_evidence") or "")
                  + " " + str((row or {}).get("evidence") or ""))
    return m.group(1) if m else ""


def ver_add(claim, row, source, editor, build, at=None):
    """Keep an editor's verification of one claim (append-only). claim: the issue's claim record; row: PIQB's row."""
    rec = {"key": ver_key(claim.get("figure"), claim.get("value"), claim.get("url")), "figure": str(claim.get("figure") or "")[:300],
           "value": str(claim.get("value") or "")[:300], "url": str(claim.get("url") or "")[:500], "snap": ver_snap_of(row),
           "source": str(source or "")[:500], "editor": str(editor or "")[:120], "build": build, "at": at or time.time()}
    with _LOCK:
        os.makedirs(os.path.dirname(VER_PATH), exist_ok=True)
        with open(VER_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def ver_all():
    """{key: newest verification}."""
    out = {}
    try:
        with open(VER_PATH, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("key"):
                    out[r["key"]] = r
    except OSError:
        pass
    return out


def ver_carried(claims, have=()):
    """The ledger's verifications of an issue's claims, as the issue carries them to PIQB: [{claim_id, source, editor,
    at, snap, carried}]. have: claim ids already verified on this issue (their own disposition wins)."""
    led = ver_all()
    if not led:
        return []
    out, have = [], set(have)
    for c in claims or []:
        cid = c.get("id")
        v = led.get(ver_key(c.get("figure"), c.get("value"), c.get("url")))
        if cid and v and cid not in have and v.get("source"):
            out.append({"claim_id": cid, "source": v["source"], "editor": v.get("editor") or "an editor", "at": v.get("at"),
                        "snap": v.get("snap", ""), "carried": v.get("build", "")})
    return out


def ver_merge(issue):
    """The issue's verifications with the ledger's carried ones added (set before it is attached to the PDF)."""
    own = list(issue.get("verifications") or [])
    issue["verifications"] = own + ver_carried(issue.get("claims"), {v.get("claim_id") for v in own})
    return issue
