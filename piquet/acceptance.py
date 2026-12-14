"""Acceptance packs: one per source or feature family, on the Tests page.

Each pack holds three kinds of check:
- Checks on what this Piquet already holds (nothing downloaded): every figure keeps its source, date and basis; what a
  source could not give is listed as coverage, apart from code defects.
- Live checks: one small request per source, pressed by the person after the estimate. A source that refuses, wants
  a key or an account tier, or cannot be reached is "Source unavailable" (coverage), never a defect; a defect is
  Piquet reading what came back wrongly.
- Checks the person does by hand on real devices (a phone, the Pi, a send that arrives), ticked with a note.

Every result is kept with who ran or ticked it and when; nothing earlier is overwritten or deleted. Each pack names
its source family's switch (off: nothing of it is read until turned on again) and where its imports are taken back.

Standard library only, the same on every device.
"""
import json, re, time, traceback  # noqa: F401
from datetime import datetime
from urllib.error import HTTPError
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# Outcomes. "unavailable" is source coverage (the source refused, wants a key, or is not reachable here), kept apart
# from "defect" (Piquet's own reading or record is wrong).
ACC_STATES = {"pass": "Passed", "defect": "Defect", "unavailable": "Source unavailable", "waiting": "Not run yet", "off": "Turned off"}
ACC_KEEP = 40          # runs shown in a pack's history (all are kept)
ACC_MARKS_KEEP = 400   # hand checks shown in a pack's history (all are kept)

# The source families a pack can turn off (core.family_on), with what turning one off stops.
FAMILIES = {
    "unsc": "UN Security Council meetings, votes and vetoes",
    "forces": "Forces sources fetched by Chrome or the archive",
    "agencies": "U.S. agencies' offices abroad (archive copies)",
    "acled": "ACLED reads with a Research account",
    "kaggle": "Ukraine Air Force daily series (Kaggle)",
    "ucdp": "UCDP events (token)",
    "s2strikes": "S2's kinetic layers for strike counts",
    "profiles": "Profiles' records, background, connections, own words, social and username tools",
    "deployments": "Official deployment counts (DMDC, USNI Fleet Tracker, UN, NATO)",
    "balance": "The military balance (SIPRI, World Bank, NATO, Oryx and the rest)",
}


def acc_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS acc_run(id TEXT PRIMARY KEY, pack TEXT, kind TEXT, at REAL, by TEXT, items TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_acc_run ON acc_run(pack, at)")
    c.execute("CREATE TABLE IF NOT EXISTS acc_mark(id INTEGER PRIMARY KEY, pack TEXT, item TEXT, result TEXT, note TEXT, by TEXT, at REAL)")
    return c


def _item(st, detail="", n=None, rows=None):
    out = {"st": st if st in ACC_STATES else "defect", "detail": str(detail or "")[:600]}
    if n is not None:
        out["n"] = n
    if rows:
        out["rows"] = [str(r)[:200] for r in rows[:25]]
    return out


# ---------------------------------------------------------------- checks on what is held (nothing downloaded)
def acc_provenance(collection):
    """Every figure the evidence store records for a file keeps a source (address or locator), a date (as of or
    checked) and a basis. A figure missing one is a defect, listed by name."""
    from piquet.evidence import ev_facts  # imported when called: defined earlier, kept lazy for the tests' patches
    facts = ev_facts(collection)
    if not facts:
        return _item("waiting", f"No figures of {collection} are recorded here yet (the store fills them at start).")
    miss = {"source": [], "date": [], "basis": []}
    for f in facts:
        name = f"{f['subject']} ({f['measure']})"
        if not (f.get("url") or f.get("locator")):
            miss["source"].append(name)
        if not (f.get("as_of") or f.get("checked")):
            miss["date"].append(name)
        if not (f.get("basis") or "").strip():
            miss["basis"].append(name)
    bad = sorted({x for v in miss.values() for x in v})
    if not bad:
        return _item("pass", f"{len(facts)} figures, each with its source, date and basis.", len(facts))
    parts = [f"{len(v)} without a {k}" for k, v in miss.items() if v]
    return _item("defect", f"{len(facts)} figures; " + ", ".join(parts) + ".", len(facts),
                 [f"{k}: {x}" for k, v in miss.items() for x in v])


def acc_unsc_held():
    from piquet.signals import unsc_db  # imported when called: defined later
    c = unsc_db()
    n = c.execute("SELECT count(*) FROM unsc_meet").fetchone()[0]
    if not n:
        return _item("waiting", "No meetings held yet: the UN Security Council plugin reads them once a day.")
    no_rec = c.execute("SELECT count(*) FROM unsc_meet WHERE coalesce(rec,'')=''").fetchone()[0]
    subj = c.execute("SELECT count(*) FROM unsc_meet m WHERE EXISTS (SELECT 1 FROM unsc_dl d WHERE d.rec=m.rec)").fetchone()[0]
    if no_rec:
        return _item("defect", f"{no_rec} of {n} meetings kept without their record symbol.", n)
    return _item("pass", f"{n} meetings, each with its record symbol; {subj} with subjects from the Library's feed.", n)


def acc_unsc_spv():
    """V4's gap: S/PV verbatim records stay links only, so a generic heading the Library has not bound is unresolved."""
    return _item("unavailable", "S/PV verbatim records are links only: documents.un.org's robots forbid /doc and /api, so "
                 "Piquet does not read them. A generic heading stays as the Library lists it until the Library binds a subject, "
                 "or it is bound by hand in unsc-subjects.json.")


def acc_forces_routes():
    """Each forces source and how Piquet can reach it: scripted (Chrome or the archive), or the person's saved file only."""
    from piquet.balance import forces_file  # imported when called: defined later
    srcs = forces_file().get("sources") or {}
    if not srcs:
        return _item("waiting", "forces.json lists no sources.")
    manual = [f"{s_.get('publisher', sid)}: {s_.get('title', '')[:80]}" for sid, s_ in srcs.items()
              if not (s_.get("fetch") or {}).get("url") and not s_.get("archive") and re.search(r"(?i)refus|not published|saved", s_.get("note") or "")]
    if manual:
        return _item("unavailable", f"{len(manual)} of {len(srcs)} sources refuse scripted reads: Import a saved file (Forces sources) is their route.",
                     len(srcs), manual)
    return _item("pass", f"{len(srcs)} sources, each reachable by Chrome, the archive or a quoted copy.", len(srcs))


def acc_forces_imports():
    """Imports of saved files are layers in the evidence store: each can be dropped (kept as RETIRED), never deleted."""
    from piquet.evidence import ev_db  # imported when called
    n = ev_db().execute("SELECT count(*) FROM ev_fact WHERE collection='forces.json' AND op IN ('set','del') AND status IN ('ACTIVE','CONFLICT')").fetchone()[0]
    gone = ev_db().execute("SELECT count(*) FROM ev_fact WHERE collection='forces.json' AND status='RETIRED'").fetchone()[0]
    if not n and not gone:
        return _item("waiting", "No saved file imported yet. Import one under Forces sources, then drop it under Evidence store to try the rollback.")
    return _item("pass", f"{n} imported figures in use, {gone} taken back and kept as evidence.", n)


def acc_agencies():
    from piquet.warroom import agencies_archive  # imported when called: defined later
    a = agencies_archive()
    ags = a.get("agencies") or {}
    if not ags:
        return _item("waiting", "Agencies' lists not read yet: the monthly read fills them.")
    offices = a.get("offices") or []
    gaps = [f"{k}: {v.get('note') or 'incomplete'}" for k, v in sorted(ags.items()) if not v.get("complete")]
    nodate = [k for k, v in ags.items() if v.get("via") == "archive" and not v.get("archived")]
    if nodate:
        return _item("defect", f"{len(nodate)} agencies read from the archive without the copy's date.", len(ags), nodate)
    if gaps:
        return _item("unavailable", f"{len(offices)} offices from {len(ags) - len(gaps)} complete lists; {len(gaps)} agencies incomplete or without a list.",
                     len(ags), gaps)
    return _item("pass", f"{len(offices)} offices from {len(ags)} agencies, each list complete and dated.", len(ags))


def acc_acled_rows():
    from piquet.acled import acled_db, acled_cite  # imported when called: defined later
    from piquet.profiles import free_key  # imported when called: defined later
    c = acled_db()
    n = c.execute("SELECT count(*) FROM acled").fetchone()[0]
    if not n:
        return _item("unavailable" if not free_key("acled") else "waiting",
                     "No ACLED rows held: no account set (Keys), and no export imported." if not free_key("acled") else "No ACLED rows read yet.")
    bad = c.execute("SELECT count(*) FROM acled WHERE coalesce(day,'')='' OR coalesce(source,'')=''").fetchone()[0]
    via = dict(c.execute("SELECT via, count(*) FROM acled GROUP BY via").fetchall())
    split = ", ".join(f"{v} by {'file' if k == 'file' else 'API'}" for k, v in via.items())
    if not acled_cite().strip():
        return _item("defect", "ACLED rows are held but the attribution line is empty.", n)
    if bad:
        return _item("defect", f"{bad} of {n} rows without their day or ACLED's source field ({split}).", n)
    return _item("pass", f"{n} rows, each with its day and source ({split}); attribution: {acled_cite()[:120]}", n)


def acc_strikes_rows():
    from piquet.strikes import strikes_tables, STRIKE_LOCK  # imported when called: defined later
    with STRIKE_LOCK:
        c = strikes_tables()
        n = c.execute("SELECT count(*) FROM strike").fetchone()[0]
        bad = c.execute("SELECT count(*) FROM strike WHERE coalesce(srcs,'') IN ('','[]') OR coalesce(day,'')='' OR coalesce(level,'')=''").fetchone()[0]
        tal = c.execute("SELECT count(*) FROM strike_tally WHERE id NOT IN (SELECT id FROM strike_tally_off)").fetchone()[0]
        tal_bad = c.execute("SELECT count(*) FROM strike_tally WHERE id NOT IN (SELECT id FROM strike_tally_off) AND "
                            "(coalesce(publisher,'')='' OR coalesce(title,'')='' OR coalesce(d0,'')='' OR coalesce(d1,'')='')").fetchone()[0]
        off = c.execute("SELECT count(*) FROM strike_tally_off").fetchone()[0]
    if not n and not tal:
        return _item("waiting", "No strikes matched yet.")
    if bad or tal_bad:
        return _item("defect", f"{bad} of {n} strikes without sources, day or level; {tal_bad} of {tal} report tallies without publisher, title or days.", n)
    return _item("pass", f"{n} strikes, each with sources, day and level (reported apart from counted); {tal} report tallies dated and named"
                 + (f", {off} taken back and kept" if off else "") + ".", n)


def acc_keys(kids):
    """Which keyed sources are set: a missing key is coverage (that source shows as off), not a defect."""
    from piquet.profiles import free_key, FREE_KEYS  # imported when called: defined later
    lab = {k["id"]: k["label"] for k in FREE_KEYS}
    have = [k for k in kids if free_key(k)]
    miss = [lab.get(k, k) for k in kids if k not in have]
    if miss:
        return _item("unavailable", f"{len(have)} of {len(kids)} keys set; without a key that source is off.", len(have), [f"No key: {m}" for m in miss])
    return _item("pass", f"All {len(kids)} keys set.", len(have))


def acc_profile_tools():
    from piquet.profiles import tool_bin  # imported when called: defined later
    names = {"sherlock": "Sherlock", "maigret": "Maigret", "harvester": "theHarvester"}
    miss = [v for k, v in names.items() if not tool_bin(k)]
    if miss:
        return _item("unavailable", f"{len(names) - len(miss)} of {len(names)} optional tools installed (System page installs them).", len(names) - len(miss),
                     [f"Not installed: {m}" for m in miss])
    return _item("pass", "Sherlock, Maigret and theHarvester installed.", len(names))


def acc_profile_records():
    rows = db().execute("SELECT src, at, data FROM entity_records").fetchall()
    if not rows:
        return _item("waiting", "No profile records held yet.")
    bad = []
    for src, at, d in rows:
        try:
            x = json.loads(d)
        except ValueError:
            bad.append(f"{src}: unreadable record")
            continue
        if not src or not (x.get("url") or x.get("standing") or x.get("ref")):
            bad.append(f"{src or '?'}: {str(x.get('title') or '')[:80]} (no link)")
        elif not (at or x.get("at") or x.get("standing")):
            bad.append(f"{src}: {str(x.get('title') or '')[:80]} (no date)")
    if bad:
        return _item("defect", f"{len(bad)} of {len(rows)} records without a link or a date.", len(rows), bad)
    return _item("pass", f"{len(rows)} records, each with its source, link and date.", len(rows))


def acc_checks_class(cls, what):
    """The newest run of Piquet's checks for one test class: what the code-level acceptance tests found."""
    from piquet.system import checks_get  # imported when called: defined later
    for run in kv_get("checks") or []:
        try:
            rows = [r for r in checks_get(run["id"]).get("rows") or [] if f".{cls}." in r.get("id", "")]
        except LookupError:
            continue
        if not rows:
            continue
        bad = [r["id"].rsplit(".", 1)[-1] for r in rows if r.get("st") in ("fail", "error")]
        when = datetime.fromtimestamp(run.get("end") or run.get("start") or 0).strftime("%-d %b %H:%M")
        if bad:
            return _item("defect", f"{len(bad)} of {len(rows)} {what} failed in the checks of {when}.", len(rows), bad)
        return _item("pass", f"All {len(rows)} {what} passed in the checks of {when}.", len(rows))
    return _item("waiting", f"Run Piquet's checks (top of this page) to run the {what}.")


def acc_dossier_ready():
    from piquet.notify import dossiers  # imported when called: defined later
    ds = [d for d in dossiers() if d.get("topic")]
    if not ds:
        return _item("unavailable", "No dossier set up with a phone to send to: a real send needs one (Dossiers).")
    return _item("pass", f"{len(ds)} dossiers can be sent to.", len(ds))


def acc_balance_refs():
    from piquet.balance import bal_db  # imported when called: defined later
    c = bal_db()
    n = c.execute("SELECT count(*) FROM bal_fig").fetchone()[0]
    if not n:
        return _item("waiting", "The balance data is not filled yet (War Room, Balance, Fill).")
    bad = c.execute("SELECT count(*) FROM bal_fig WHERE coalesce(src,'')='' OR coalesce(ref,'')=''").fetchone()[0]
    nofile = c.execute("SELECT count(*) FROM bal_deal WHERE coalesce(src_file,'')=''").fetchone()[0]
    deals = c.execute("SELECT count(*) FROM bal_deal").fetchone()[0]
    if bad:
        return _item("defect", f"{bad} of {n} balance figures without their source or where in it they are found.", n)
    return _item("pass", f"{n} figures, each with its source and place in it; {deals - nofile} of {deals} deals tied to the copy read.", n)


def acc_deployments_official():
    cur = kv_get("dep_off") or {}
    if not cur.get("dmdc") and not cur.get("usni"):
        return _item("waiting", "No official deployment counts read yet.")
    bad = [f"DMDC row without as-of: {x.get('country', '?')}" for x in cur.get("dmdc") or [] if not cur.get("dmdc_asof")][:1]
    bad += [f"Fleet Tracker row without as-of: {x.get('name', '?')}" for x in cur.get("usni") or [] if not x.get("asof")]
    errs = cur.get("errors") or {}
    if bad:
        return _item("defect", "Official counts kept without their date.", len(bad), bad)
    if errs:
        return _item("unavailable", "Official counts held, but the last read of some failed: " + "; ".join(f"{k}: {v}" for k, v in errs.items())[:400])
    return _item("pass", f"DMDC as of {cur.get('dmdc_asof') or '–'}, Fleet Tracker as of {cur.get('usni_asof') or '–'}; kept apart from news estimates.")


# ---------------------------------------------------------------- live checks (one small request each)
def _probe(fn):
    """Run one live check: a refusal, a missing key or no answer is the source's coverage; a reading that breaks is a defect."""
    from piquet.settings import budget_blocks  # imported when called: defined later
    why = budget_blocks()
    if why:
        return _item("unavailable", f"Held by the data caps: {why}")
    try:
        return fn()
    except BudgetHeld as e:
        return _item("unavailable", f"Held by the service's budget: {getattr(e, 'msg', '') or e}")
    except HTTPError as e:
        return _item("unavailable", {401: "The source wants a key or account.", 403: "The source refused the request.", 429: "The source asked for a pause.",
                                     451: "The source refuses this region."}.get(e.code, f"The source answered {e.code}."))
    except DataCapReached as e:
        return _item("unavailable", f"Held by the data caps: {e}")
    except OSError as e:
        return _item("unavailable", f"Not reachable from here: {str(e)[:160]}")
    except Exception as e:
        return _item("defect", f"Piquet could not read what came back: {type(e).__name__}: {str(e)[:200]}")


def _key_probe(kid):
    """A keyed source's own Test (the Keys card's), read as an acceptance result."""
    from piquet.profiles import free_key, free_key_test  # imported when called: defined later
    if not free_key(kid):
        return _item("unavailable", "No key set: the source is off here.")
    free_key_test(kid)
    t = (kv_get("free_keys_test", {}) or {}).get(kid) or {}
    st = t.get("state")
    return _item("pass" if st == "working" else "unavailable", f"{st or 'unknown'}: {t.get('detail') or ''}".strip(": "))


def live_unsc():
    from piquet.signals import UNSC_MEET_PAGE  # imported when called: defined later
    _, page = fetch(UNSC_MEET_PAGE.format(datetime.now().year))
    n = len(set(re.findall(r"S/PV\.\d{4,5}", page or "")))
    if not n:
        return _item("defect", "The Library's meetings page answered, but no S/PV record symbols were found the way Piquet reads them.")
    return _item("pass", f"The Library's meetings page lists {n} meeting records this year.", n)


def live_agencies():
    from piquet.warroom import AG_ARCHIVE  # imported when called: defined later
    url = AG_ARCHIVE["DEA"]["url"]
    _, t = fetch("https://archive.org/wayback/available?url=" + quote(url, safe=""))
    c = (json.loads(t).get("archived_snapshots") or {}).get("closest") or {}
    if not c.get("timestamp"):
        return _item("unavailable", f"The archive has no copy of {url}.")
    ts = c["timestamp"]
    return _item("pass", f"The archive's newest copy of the DEA's list is dated {ts[:4]}-{ts[4:6]}-{ts[6:8]}.")


def live_acled():
    from piquet.profiles import free_key  # imported when called: defined later
    from piquet.acled import acled_test  # imported when called: defined later
    if not free_key("acled"):
        return _item("unavailable", "No ACLED account set (Keys). An Open account has no API: download an export and use Import file.")
    st, detail = acled_test()
    return _item("pass" if st == "working" else "unavailable", f"{st}: {detail}")


def live_wikidata():
    from piquet.profiles import lookup_wikidata  # imported when called: defined later
    got = lookup_wikidata("Delta Air Lines")
    if not got:
        return _item("defect", "Wikidata answered with no entries for Delta Air Lines.")
    return _item("pass", f"Wikidata's name search answered {len(got)} entries.", len(got))


def live_bluesky():
    _, raw, _ = fetch_bytes("https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors?limit=3&q=" + quote("reuters"), 300_000)
    actors = json.loads(raw.decode("utf-8", "replace")).get("actors")
    if not isinstance(actors, list):
        return _item("defect", "Bluesky answered without an actors list.")
    return _item("pass", f"Bluesky's public profile search answered {len(actors)} profiles.", len(actors))


def live_dmdc():
    from piquet.military import DMDC_PAGE  # imported when called: defined later
    _, t = fetch(DMDC_PAGE)
    if not re.search(r"DMDC_Website_Location_Report_\d+\.xlsx", t or ""):
        return _item("defect", "DMDC's reports page answered, but no location report was found the way Piquet reads it.")
    return _item("pass", "DMDC's reports page lists the location report.")


def live_sipri():
    from piquet.balance import MILEX_PAGE  # imported when called: defined later
    _, page = fetch(MILEX_PAGE)
    if not re.search(r'href="[^"]*SIPRI-Milex-data[^"]*\.xlsx"', page or ""):
        return _item("defect", "SIPRI's page answered, but it no longer links its spending file the way Piquet reads it.")
    return _item("pass", "SIPRI's page links its spending file.")


PROFILE_KEYS = ("apidata", "courtlistener", "companies_house", "sam", "dol", "edgar", "opensanctions")

# ---------------------------------------------------------------- the packs
# auto: (id, label, fn); live: (id, label, fn, MB); manual: (id, label). plans: the plans whose acceptance it closes.
ACC_PACKS = [
    {"id": "un", "title": "UN meetings by subject", "plans": ["enc-ledger-validation.md V4"], "family": "unsc",
     "rollback": "Hand bindings are layers on unsc-subjects.json: Evidence store, Drop my changes.",
     "auto": [("held", "Meetings kept with their record symbol", acc_unsc_held),
              ("prov", "Hand-bound subjects keep source, date and basis", lambda: acc_provenance("unsc-subjects.json")),
              ("spv", "S/PV verbatim records (V4)", acc_unsc_spv)],
     "live": [("library", "UN Library meetings page", live_unsc, 0.3)],
     "manual": [("p13", "PROSE's UN page lists each meeting once, shared theaters noted"),
                ("generic", "A generic heading shows as the Library lists it, with the record linked")]},
    {"id": "forces", "title": "Forces: external documents", "plans": ["forces-monthly.md"], "family": "forces",
     "rollback": "A saved file's figures are a layer on forces.json: Evidence store, Drop my changes (kept as retired).",
     "auto": [("prov", "Forces figures keep source, date and basis", lambda: acc_provenance("forces.json")),
              ("routes", "How each source is reached", acc_forces_routes),
              ("imports", "Saved-file imports and their rollback", acc_forces_imports)],
     "live": [],
     "manual": [("save", "Save a refusing source's page or PDF in a browser and Import a saved file: the figures, page and words show"),
                ("confirm", "Confirm a figure: Counts and the map cards show it with the file's publisher and date"),
                ("drop", "Drop my changes on forces.json: the shipped figure is back and the import is listed as retired")]},
    {"id": "agencies", "title": "U.S. agencies' offices abroad", "plans": ["interactive-maps.md (agencies)"], "family": "agencies",
     "rollback": "Turn the family off: the last lists read stay; agencies.json layers drop under Evidence store.",
     "auto": [("lists", "Each agency's list: complete, dated, or missing", acc_agencies),
              ("prov", "Hand-kept agency offices keep source, date and basis", lambda: acc_provenance("agencies.json"))],
     "live": [("archive", "Internet Archive copy of the DEA's list", live_agencies, 0.01)],
     "manual": [("map", "The agencies layer on a theater map shows offices with the archive copy's date and days old"),
                ("gap", "An agency with no list (FAS, ATF) or an incomplete one (HSI) says so on the map card")]},
    {"id": "acled", "title": "ACLED account and manual import", "plans": ["static-maps-keys.md"], "family": "acled",
     "rollback": "Turn the family off: nothing more is read; rows already held age out after ACLED's keep period.",
     "auto": [("key", "ACLED account set", lambda: acc_keys(["acled"])),
              ("rows", "Rows keep their day, source and the attribution line", acc_acled_rows)],
     "live": [("login", "Sign in and read one row", live_acled, 0.02)],
     "manual": [("import", "With an Open account: download an export from myACLED and Import file; rows show on the map"),
                ("static", "A theater's still map: click zooms in, double-click back, no free pan"),
                ("cite", "ACLED figures carry 'ACLED ... accessed on <date>' wherever they show")]},
    {"id": "strikes", "title": "Strike counts with keys", "plans": ["strike-counts.md"], "family": None,
     "families": ["kaggle", "ucdp", "s2strikes"],
     "rollback": "Kept report tallies: Strike counts, Remove (kept as taken back). Turn Kaggle, UCDP or S2 off here.",
     "auto": [("keys", "Kaggle and UCDP keys set", lambda: acc_keys(["kaggle", "ucdp"])),
              ("rows", "Strikes and tallies keep sources, days and level", acc_strikes_rows)],
     "live": [("kaggle", "Kaggle dataset description", lambda: _key_probe("kaggle"), 0.02, "kaggle"),
              ("ucdp", "UCDP one event", lambda: _key_probe("ucdp"), 0.02, "ucdp")],
     "manual": [("ledger", "Strike counts on a theater: reported vs counted kept apart, each strike opens its sources"),
                ("salvo", "Salvo symbols on the map match the night's launched and downed figures"),
                ("tally", "Import a saved report, keep a tally, then Remove it: it leaves the table and stays listed as taken back")]},
    {"id": "profiles", "title": "Profiles: live sources and Done when", "plans": ["profiles.md"], "family": "profiles",
     "rollback": "Turn the family off: no profile reads or tools run; profiles and records kept stay.",
     "auto": [("donewhen", "Done when tests (same name, company names, one-year agency, 200-item board, attachment, frozen/live)",
               lambda: acc_checks_class("ProfilesDoneWhen", "Done when tests")),
              ("records", "Records keep source, link and date", acc_profile_records),
              ("keys", "Records sources' keys", lambda: acc_keys(list(PROFILE_KEYS))),
              ("tools", "Username and domain tools", acc_profile_tools)],
     "live": [("wikidata", "Wikidata name search", live_wikidata, 0.02),
              ("bluesky", "Bluesky public profile search", live_bluesky, 0.02)]
             + [(f"key_{k}", f"Records key: {k}", (lambda k=k: _key_probe(k)), 0.01) for k in PROFILE_KEYS],
     "manual": [("wifi", "Three devices on the home network edit one board at once and see each other's changes within a second"),
                ("guest", "A guest exports the board as a PDF to their phone; ending the session cuts every guest off"),
                ("pan", "A board with 200 items and strings pans and zooms smoothly on the Pi's page"),
                ("attach", "A report with analyst notes, sent to a dossier, arrives on the phone as its attachment"),
                ("frozen", "A profile part placed in an editorial updates on Update editorial, and holds still when frozen"),
                ("cobb", "Cobb County Sheriff's Office over 2024-05-10 to 2025-05-10: that year's news, releases, FBI figures and grants")]},
    {"id": "writer", "title": "Writer: real send and pictures", "plans": ["spread-writer.md"], "family": None,
     "rollback": "A sent feature cannot be unsent; a feature placed in an editorial is taken out there.",
     "auto": [("dossier", "A dossier to send to", acc_dossier_ready)],
     "live": [],
     "manual": [("send", "Send a feature once to a dossier: the PDF arrives on the phone, under 12 MB, readable"),
                ("resize_phone", "Resize a picture by its edge and pick where it goes, on a phone"),
                ("resize_ipad", "The same on an iPad"),
                ("resize_desk", "The same on a desktop browser"),
                ("cite", "A highlighted passage cites its source in Chicago style in the sent copy")]},
    {"id": "forces-live", "title": "Troops and the military balance", "plans": ["troop-counts.md", "military-balance.md"], "family": None,
     "families": ["deployments", "balance"],
     "rollback": "Turn deployments or the balance off here; hand-kept files drop their layers under Evidence store.",
     "auto": [("official", "Official deployment counts dated and kept apart", acc_deployments_official),
              ("counts", "Official deployment counts keep source, date and basis", lambda: acc_provenance("deployment-counts.json")),
              ("presence", "Presence without a count keeps source, date and basis", lambda: acc_provenance("presence.json")),
              ("balance", "Balance figures keep source and place", acc_balance_refs),
              ("nato", "NATO tables keep source, date and basis", lambda: acc_provenance("nato.json")),
              ("holdings", "Equipment tables keep source, date and basis", lambda: acc_provenance("holdings.json")),
              ("costs", "War-cost prices keep source, date and basis", lambda: acc_provenance("costs.json"))],
     "live": [("dmdc", "DMDC reports page", live_dmdc, 0.2, "deployments"), ("sipri", "SIPRI spending page", live_sipri, 0.2, "balance")],
     "manual": [("grid", "The troop grid separates official counts from news estimates; no estimate shows as a total"),
                ("adversarial", "A news report of a deployment does not change an official count"),
                ("estimates", "Every estimate in the balance and costs is labelled as one, with its basis")]},
    {"id": "portfolio", "title": "Other plans awaiting acceptance", "plans": ["portfolio-validation.md"], "family": None,
     "rollback": "Each item names its own.",
     "auto": [],
     "live": [],
     "manual": [("cip", "CIP replacement (HUB Board, Shift Desk, Sectors, Map tabs) works in a browser"),
                ("editorial", "Editorial control: build, stage and Update editorial on the Pi and a phone"),
                ("enclib_l4", "PROSE pages with handoffs (decided: an option, off by default): a ticked dossier gets them after its handoff"),
                ("enclib_l5", "PROSE brief (decided: kept beside the brief): drawn for each brief, sent only by hand"),
                ("quarantine", "Audit quarantine: lift page by page after the Pi's rebuild (Tests, Audit quarantine)"),
                ("prose_qa", "OPEC+ non-OPEC roster and UNSC subject rows checked against their records"),
                ("graphics", "Graphics and stacks: a complex real graphic made and sent"),
                ("tak", "TAK map: real KML/KMZ files, touch use"),
                ("static_maps", "Static maps and keys pages browser-checked")]},
]
# one pack per platform and one for this instance (piquet/instance.py).
from piquet.instance import INSTANCE_PACKS  # noqa: E402
ACC_PACKS += INSTANCE_PACKS
ACC_BY_ID = {p["id"]: p for p in ACC_PACKS}


def _pack(pid):
    p = ACC_BY_ID.get(str(pid or ""))
    if not p:
        raise LookupError("No such pack")
    return p


def _families(p):
    return ([p["family"]] if p.get("family") else []) + list(p.get("families") or [])


def acc_run(pid, kind="auto", by="", only=None):
    """Run a pack's checks of one kind ('auto' on what is held, 'live' one request each) and keep the run."""
    p = _pack(pid)
    if kind not in ("auto", "live"):
        raise ValueError("Pick checks on what is held or live checks")
    fams = _families(p)
    off = [f for f in fams if not family_on(f)]
    items = {}
    for row in p[kind]:
        iid, label, fn = row[0], row[1], row[2]
        if only and iid not in only:
            continue
        fam = (row[4] if len(row) > 4 else p.get("family")) if kind == "live" else None
        if fam and fam in off:
            items[iid] = _item("off", "Its source family is turned off here.")
            continue
        if kind == "live":
            items[iid] = _probe(fn)
        else:
            try:
                items[iid] = fn()
            except Exception as e:
                items[iid] = _item("defect", f"The check itself broke: {type(e).__name__}: {str(e)[:200]}")
                log(f"acceptance {pid}/{iid}: {traceback.format_exc()[-800:]}")
    rid = f"{pid}-{kind}-{int(time.time() * 1000)}"
    with acc_db() as c:
        c.execute("INSERT INTO acc_run VALUES(?,?,?,?,?,?)", (rid, pid, kind, time.time(), str(by or "")[:80], json.dumps(items)))
    bad = sum(1 for v in items.values() if v["st"] == "defect")
    record("test", "acceptance", "fail" if bad else "info",
           f"Acceptance {p['title']}, {'live' if kind == 'live' else 'held'}: " + ", ".join(f"{sum(1 for v in items.values() if v['st'] == s)} {ACC_STATES[s].lower()}"
                                                                                               for s in ACC_STATES if any(v["st"] == s for v in items.values())))
    return acc_view(pid)


def acc_mark(pid, item, result, note="", by=""):
    """Tick a hand check: passed, defect or source unavailable, with a note. Kept with the earlier ticks."""
    p = _pack(pid)
    if item not in {m[0] for m in p["manual"]}:
        raise LookupError("No such check in this pack")
    if result not in ("pass", "defect", "unavailable"):
        raise ValueError("Say whether it passed, found a defect, or the source was unavailable")
    note = str(note or "").strip()[:1000]
    if result != "pass" and not note:
        raise ValueError("Say what you saw")
    with acc_db() as c:
        c.execute("INSERT INTO acc_mark(pack, item, result, note, by, at) VALUES(?,?,?,?,?,?)", (pid, item, result, note, str(by or "")[:80], time.time()))
    record("test", "acceptance", "fail" if result == "defect" else "info", f"Acceptance {p['title']}: {item} marked {ACC_STATES[result].lower()}" + (f" ({note[:120]})" if note else ""))
    return acc_view(pid)


def acc_family_set(fid, on, by=""):
    if fid not in FAMILIES:
        raise LookupError("No such source family")
    cur = set(kv_get("families_off", []) or [])
    (cur.discard if on else cur.add)(fid)
    kv_set("families_off", sorted(cur))
    record("system", "acceptance", "info", f"{FAMILIES[fid]}: turned {'on' if on else 'off'}" + (f" by {by}" if by else ""))
    return {"families": acc_families()}


def acc_families():
    return [{"id": k, "label": v, "on": family_on(k)} for k, v in FAMILIES.items()]


def _latest(pid, kind):
    r = acc_db().execute("SELECT id, at, by, items FROM acc_run WHERE pack=? AND kind=? ORDER BY at DESC LIMIT 1", (pid, kind)).fetchone()
    return {"id": r[0], "at": r[1], "by": r[2], "items": json.loads(r[3])} if r else None


def acc_view(pid):
    """One pack: each check with its newest result (and who, when), the hand checks with their newest tick and how many
    before it, its switch(es), and its coverage gaps kept apart from its defects."""
    p = _pack(pid)
    c = acc_db()
    out = {"id": p["id"], "title": p["title"], "plans": p["plans"], "rollback": p["rollback"],
           "families": [{"id": f, "label": FAMILIES[f], "on": family_on(f)} for f in _families(p)], "checks": []}
    for kind in ("auto", "live"):
        last = _latest(pid, kind)
        for row in p[kind]:
            res = (last or {}).get("items", {}).get(row[0])
            out["checks"].append({"kind": kind, "id": row[0], "label": row[1], "mb": row[3] if kind == "live" else 0,
                                  **(res or _item("waiting")), "at": last["at"] if res else None, "by": last["by"] if res else ""})
    for iid, label in p["manual"]:
        ticks = c.execute("SELECT result, note, by, at FROM acc_mark WHERE pack=? AND item=? ORDER BY at DESC", (pid, iid)).fetchall()
        t = ticks[0] if ticks else None
        out["checks"].append({"kind": "manual", "id": iid, "label": label, "st": t[0] if t else "waiting", "detail": t[1] if t else "",
                              "by": t[2] if t else "", "at": t[3] if t else None, "before": len(ticks) - 1 if ticks else 0})
    out["runs"] = c.execute("SELECT count(*) FROM acc_run WHERE pack=?", (pid,)).fetchone()[0]
    cnt = {s: 0 for s in ACC_STATES}
    for x in out["checks"]:
        cnt[x["st"]] = cnt.get(x["st"], 0) + 1
    out["counts"] = cnt
    out["defects"] = [x["label"] for x in out["checks"] if x["st"] == "defect"]
    out["coverage"] = [x["label"] for x in out["checks"] if x["st"] == "unavailable"]
    out["accepted"] = bool(out["checks"]) and all(x["st"] in ("pass", "unavailable") for x in out["checks"]) and any(x["st"] == "pass" for x in out["checks"])
    return out


def acc_all():
    return {"packs": [acc_view(p["id"]) for p in ACC_PACKS], "families": acc_families(), "states": ACC_STATES}


def acc_history(pid, limit=ACC_KEEP):
    """A pack's earlier runs and ticks, newest first: what each check said each time."""
    p = _pack(pid)
    c = acc_db()
    runs = [{"id": r[0], "kind": r[1], "at": r[2], "by": r[3], "items": json.loads(r[4])}
            for r in c.execute("SELECT id, kind, at, by, items FROM acc_run WHERE pack=? ORDER BY at DESC LIMIT ?", (p["id"], int(limit)))]
    marks = [{"item": r[0], "result": r[1], "note": r[2], "by": r[3], "at": r[4]}
             for r in c.execute("SELECT item, result, note, by, at FROM acc_mark WHERE pack=? ORDER BY at DESC LIMIT ?", (p["id"], ACC_MARKS_KEEP))]
    return {"id": p["id"], "runs": runs, "marks": marks}


def acc_estimate_lines(pid, only=None):
    """The estimate popup's lines for a pack's live checks: one small request each."""
    p = _pack(pid)
    return [{"label": row[1], "mb": round(row[3] * FRAMING, 3), "basis": "estimate"} for row in p["live"] if not only or row[0] in only]


# What this file adds, for `from piquet.acceptance import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
