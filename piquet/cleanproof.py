"""the clean-instance proof.

A copy of Piquet is made with its code and settings but none of the shipped fact files and an empty data folder, as a
new instance would start if those files were not shipped. Every fact reader and a few whole pages are called there,
and each file is reported as filled, empty or failing, with what it feeds, how it could be filled again (rebuilt from
an open source, or kept by hand only) and the fields left without a value. Nothing in the running Piquet is touched:
the copy is made in a temporary folder and run in its own process.

Standard library only.
"""
import json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Files a new instance starts from: settings and word lists (class 1), never facts.
CLEAN_KEEP = ("intel.py", "config.json", "lexicon.json", "interests.json", "leanwords.json", "calendar.json", "sources.txt",
              "deployments.json", "conflicts.json")
CLEAN_DIRS = ("piquet", "web", "piqb")

# Each fact file: the reader called, what it feeds, and how a clean instance could fill it again.
# rebuild: "source:<what>" rebuilt from an open source; "hand" kept by hand only (the shipped file is its seed).
CLEAN_PROBES = [
    ("cities.json", "warroom.cities()", "Towns on every map, story placement", "source:GeoNames cities15000 download (Tests page)"),
    ("geo-not.json", "doc('geo-not.json').get('words')", "Town names that are also English words (its hand-kept people's names list is lost)", "source:GeoNames + the system word list"),
    ("conflicts.json", "warroom.theaters_all()", "War Room theaters, trackers, map frames (settings)", "hand"),
    ("conflict-facts.json", "doc('conflict-facts.json').get('places')", "Theaters' places, parties, war starts, front points", "hand"),
    ("deployment-counts.json", "military.dep_official()", "Official deployment counts, crew sizes", "hand"),
    ("deployments.json", "military.dep_file().get('groups')", "Groups and carriers the map looks for", "hand"),
    ("forces.json", "balance.forces_file().get('countries')", "Personnel on Counts, Balance, PROSE", "hand (Fetch sources + Import)"),
    ("holdings.json", "balance.holdings_file().get('countries')", "Equipment tables", "hand"),
    ("deliveries.json", "balance.deliveries_file().get('countries')", "Orders and deliveries", "hand"),
    ("transfers.json", "balance.transfers_file().get('filings')", "OSCE arms transfers", "hand"),
    ("nato.json", "balance.nato_file().get('tables')", "NATO spending tables", "hand (glyph-drawn PDF)"),
    ("purl.json", "gfxpush.gp_purl()", "PURL contributions", "hand"),
    ("dow-afr.json", "balance.afr_file()", "Agency Financial Report", "hand"),
    ("dow-budget.json", "balance.budget_file()", "Budget books", "hand"),
    ("official-reports.json", "pages.official_file()", "USCC chapters per theater", "hand"),
    ("costs.json", "balance.cost_items()", "Price list for war costs", "hand"),
    ("deflators.json", "balance.deflators_file().get('series')", "Price indexes (2025 dollars)", "hand (BLS's open API and the Green Book's table)"),
    ("presence.json", "military.presence_places('centcom')", "Present, not counted", "hand"),
    ("agencies.json", "warroom.agencies_file().get('offices')", "U.S. agency offices (hand list; archive reads fill the rest)", "hand + source:monthly archive reads"),
    ("elections.json", "politics.elex_file()", "Seats not up", "hand (AP each cycle)"),
    ("commands.json", "military.com_file()", "Combatant commands", "hand"),
    ("history.json", "encyclopedia.enc_history('russia-ukraine')", "Road-to-war pages", "hand"),
    ("adiz-world.json", "warroom.adiz_world()", "ADIZ map layer", "hand"),
    ("encounters-history.json", "encounters.ec_history_rows()", "Close encounters since 1990", "hand"),
    ("groups.json", "warroom.load_groups(builtin_only=True)", "Built-in groups", "hand"),
    ("unsc-subjects.json", "signals.unsc_hand()", "Security Council bindings", "hand"),
    ("disputed.json", "prosecarto.disputed()", "PROSE map status checks", "hand"),
    ("key-facts.json", "[k for k, v in profiles.key_facts().items() if set(v) - {'used'}]", "Free keys' stated limits", "hand"),
    ("outlets.json", "sources.outlet_owners()", "Outlet ownership on Sources", "hand"),
]

# Whole pages and checks a person would open, called once every file is gone: each must answer, not fail.
CLEAN_PAGES = [
    ("Evidence store (Tests page)", "evidence.ev_state()"),
    ("Start-up evidence check", "evidence.ev_check()"),
    ("Price list", "balance.cost_view()"),
    ("Cost so far (Russia and Ukraine)", "balance.cost_totals(['russia-ukraine'])"),
    ("Counts (Poland)", "balance.hold_rows('Poland')"),
    ("Deployments", "military.dep_all()"),
    ("Agencies on a country card", "warroom.agencies_in({'Germany'})"),
    ("Sources registry", "sources.Registry().load()"),
]


def _size(v):
    if v is None:
        return 0
    if isinstance(v, dict):
        return len([k for k in v if not str(k).startswith("_")])
    if isinstance(v, (list, tuple, set, str)):
        return len(v)
    return 1


def _run_probes():
    """Inside the clean copy: call each reader and page; {files: [...], pages: [...]}."""
    import importlib
    importlib.import_module("intel")
    mods = {m: importlib.import_module("piquet." + m) for m in
            ("warroom", "signals", "military", "balance", "gfxpush", "pages", "politics", "encyclopedia", "prosecarto", "profiles", "sources", "evidence", "encounters")}

    def doc(name):
        """A fact file as the pages would read it ({} when there is none)."""
        try:
            with open(mods["evidence"].fact_path(name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    mods["doc"] = doc

    def call(expr):
        t = time.time()
        try:
            v = eval(expr, {}, mods)
            return {"ok": True, "n": _size(v), "ms": round((time.time() - t) * 1000)}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"[:300], "ms": round((time.time() - t) * 1000)}

    files = []
    # Rebuild what an open source can rebuild, before reading: the GeoNames files when this copy has the download.
    built = {}
    for c_, m in mods["evidence"].EV_COLLECTIONS.items():
        if m.get("derive"):
            try:
                r = mods["signals"].ev_derive_build(c_)
                built[c_] = {"ok": True, "facts": (r or {}).get("facts") if isinstance(r, dict) else None}
            except Exception as e:
                built[c_] = {"ok": False, "why": str(e)[:200]}
    for f, expr, feeds, rebuild in CLEAN_PROBES:
        r = call(expr)
        state = "failing" if not r["ok"] else "filled" if r["n"] else "empty"
        files.append({"file": f, "reader": expr, "feeds": feeds, "rebuild": rebuild, "state": state, "built": built.get(f), **r})
    pages = [{"page": p, "call": expr, **call(expr)} for p, expr in CLEAN_PAGES]
    return {"files": files, "pages": pages}


def clean_copy(dest, data=None):
    """The clean instance: code and settings only, an empty data folder (with the running copy's GeoNames download,
    when it has one, since that is an open source a new instance fetches, not a shipped fact)."""
    for n in CLEAN_KEEP:
        sub = "" if os.path.exists(os.path.join(HERE, n)) else "facts"          # word lists live with the facts
        if os.path.exists(os.path.join(HERE, sub, n)):
            os.makedirs(os.path.join(dest, sub), exist_ok=True)
            shutil.copy(os.path.join(HERE, sub, n), os.path.join(dest, sub))
    for d in CLEAN_DIRS:
        shutil.copytree(os.path.join(HERE, d), os.path.join(dest, d), ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(dest, "data"))
    geo = os.path.join(data or os.path.join(HERE, "data"), "geonames", "cities1000.zip")
    if os.path.exists(geo):
        os.makedirs(os.path.join(dest, "data", "geonames"))
        shutil.copy(geo, os.path.join(dest, "data", "geonames"))
    return dest


def clean_proof(timeout=300):
    """Run the proof in a fresh process on a clean copy. Returns the report (and keeps it in data/cleanproof.json of
    the running Piquet when it has a data folder)."""
    tmp = tempfile.mkdtemp(prefix="piquet-clean-")
    try:
        try:
            from piquet.core import DATA as data_
        except Exception:
            data_ = None
        clean_copy(tmp, data_)
        env = dict(os.environ, PIQUET_CLEAN_PROOF="1")
        p = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from piquet import cleanproof; "
                            "import json; print('\\x1eREPORT' + json.dumps(cleanproof._run_probes()))", tmp],
                           cwd=tmp, env=env, capture_output=True, text=True, timeout=timeout)
        out = p.stdout.rsplit("\x1eREPORT", 1)
        if len(out) < 2:
            return {"ok": False, "error": (p.stderr or p.stdout)[-2000:], "at": time.time()}
        rep = json.loads(out[1])
        shipped = [f for f in os.listdir(os.path.join(HERE, "facts")) if f.endswith(".json") and f not in CLEAN_KEEP]
        probed = {x["file"] for x in rep["files"]}
        rep.update(ok=all(x["state"] != "failing" for x in rep["files"]) and all(x["ok"] for x in rep["pages"]),
                   at=time.time(), kept=list(CLEAN_KEEP), unprobed=sorted(set(shipped) - probed),
                   counts={s: sum(1 for x in rep["files"] if x["state"] == s) for s in ("filled", "empty", "failing")})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        from piquet.core import DATA
        with open(os.path.join(DATA, "cleanproof.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False)
    except Exception:
        pass
    return rep


if __name__ == "__main__":
    r = clean_proof()
    print(json.dumps(r, indent=1, ensure_ascii=False))
