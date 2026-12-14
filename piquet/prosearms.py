"""PROSE arms transfers to identified recipients.

Each SIPRI row is read for who received it (the recipient as recorded), what kind of recipient that is (a state, a
non-state armed group, an organisation, or unknown: SIPRI marks armed groups with * and organisations with **), and
whether that recipient is a party to the theater's war, from the theater's hand-kept parties list in conflicts.json.
A state that is not a party (Lebanon's army in Israel's war with Hezbollah) is never drawn as a side: the side is the
party, and SIPRI's rows for an armed group (Hezbollah, the Houthis, Hamas, the RSF) are read by its own name.

Pure functions, so every rule has fixtures; the theater pages and the baseline push call them."""

KIND_WORD = {"state": "state", "security": "state security force", "nonstate": "non-state armed group", "org": "organisation", "unknown": "unknown"}


def recipient_kind(raw):
    """The kind of a recipient (or supplier) as SIPRI records it: '**' organisation, '*' non-state armed group,
    'unknown ...' unknown, anything else a state."""
    t = (raw or "").strip()
    if not t or t.lower().startswith("unknown"):
        return "unknown"
    if t.endswith("**"):
        return "org"
    if t.endswith("*"):
        return "nonstate"
    return "state"


def sipri_label(raw):
    """SIPRI's name without its marks: 'Houthi rebels (Yemen)*' -> 'Houthi rebels (Yemen)'."""
    return (raw or "").rstrip("*").strip()


def parties(theater):
    """The theater's parties: [{name, kind, sipri}] from conflict-facts.json's hand-kept 'parties' list; a theater without
    one falls back to its arms_pair as two state parties (the old rule), marked 'assumed'."""
    ps = [dict(p) for p in theater.get("parties") or [] if p.get("name")]
    if ps:
        for p in ps:
            p.setdefault("kind", "state")
            p.setdefault("sipri", p["name"] if p["kind"] in ("state", "security") else "")
        return ps
    return [{"name": c, "kind": "state", "sipri": c, "assumed": True} for c in theater.get("arms_pair") or [] if c]


def relevance(recipient, theater):
    """'party', 'not a party' or 'unknown': a recipient named in the parties list is a party; a state the theater
    names among its actors or arms_pair but not among its parties is not a party; anything else is unknown."""
    ps = parties(theater)
    names = {p["name"] for p in ps} | {sipri_label(p.get("sipri")) for p in ps if p.get("sipri")}
    if recipient in names:
        return "party"
    if theater.get("parties") and (recipient in (theater.get("arms_pair") or []) or recipient in (theater.get("countries") or [])):
        return "not a party"
    return "unknown"


def ledger_sides(theater, arms, actors=()):
    """The ledger's two sides: the first two parties on opposite sides (the parties' order is the hand-kept one),
    a party kept even when SIPRI has no row for it (its list stays empty, never filled with a non-party's arms).
    Without a parties list: arms_pair, then the first two actors. Returns (sides, not_party) where not_party lists
    recipients with arms rows that are not parties (shown apart, labelled)."""
    ps = parties(theater)
    if theater.get("parties"):
        sides = [p["name"] for p in ps][:2]
        not_party = [c for c in arms if c not in {p["name"] for p in ps} and relevance(c, theater) == "not a party"]
        return sides, not_party
    sides = [p["name"] for p in ps][:2] or list(actors)[:2]
    return sides, []


def ledger_title(a, b, financial):
    """'Arms transfers to identified recipients: A and B', with 'and aid' only when aid rows are drawn."""
    return f"Arms transfers{' and aid' if financial else ''} to identified recipients: {a} and {b}"


def side_word(name, theater):
    """The kind of a side for the line under its name: 'state', 'non-state armed group', ..."""
    p = next((p for p in parties(theater) if p["name"] == name), None)
    return KIND_WORD.get((p or {}).get("kind") or "state", "state")
