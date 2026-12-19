"""Each instance's own evidence store.

The facts a Piquet shows are its own: the files shipped with it are where a new copy starts (seed), and what this copy
learns afterwards (a figure the user imports or confirms, a correction, a file rebuilt from an open source) is kept
here as a revision layer with who made it, when and from what. The file the pages read is built from the two: the
shipped file with the layers applied, written to data/views/<file>, and fact_path() hands readers that copy when it
exists. So an update to Piquet still brings its new shipped figures, and never overwrites a person's value: when an
update changes a figure the person set, the person's value stays and a conflict is listed (Tests page) for them to
settle. A tracked file is never written, so auto-update is never stopped by a local edit.

Standard library only, the same on every device.
"""
import gzip, hashlib, json, math, os, re, threading, time  # noqa: F401
from collections import Counter
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

EV_SCHEMA = """
CREATE TABLE IF NOT EXISTS ev_source(id TEXT PRIMARY KEY, publisher TEXT, title TEXT, url TEXT, kind TEXT, licence TEXT,
  terms_verdict TEXT, recipe TEXT, refresh_days INT, added REAL, notes TEXT);
CREATE TABLE IF NOT EXISTS ev_snapshot(id TEXT PRIMARY KEY, source_id TEXT, url TEXT, fetched REAL, sha256 TEXT, bytes INT,
  path TEXT, via TEXT, archive_date TEXT, http_status INT);
CREATE TABLE IF NOT EXISTS ev_collection(id TEXT PRIMARY KEY, title TEXT, class INT, file TEXT, readers TEXT, refresh_days INT,
  stale_rule TEXT, conflict_rule TEXT, schema_ver INT);
CREATE TABLE IF NOT EXISTS ev_fact(id TEXT PRIMARY KEY, collection TEXT, subject TEXT, measure TEXT, value TEXT, unit TEXT,
  as_of TEXT, period TEXT, scope_json TEXT, source_id TEXT, snapshot_id TEXT, locator TEXT, quote TEXT, method TEXT,
  status TEXT, level TEXT, basis TEXT, base TEXT, op TEXT, by TEXT, at REAL);
CREATE INDEX IF NOT EXISTS ix_ev_fact_coll ON ev_fact(collection, status);
CREATE TABLE IF NOT EXISTS ev_revision(id INTEGER PRIMARY KEY, fact_id TEXT, rev INT, value_json TEXT, by TEXT, at REAL,
  reason TEXT, prev_rev INT);
CREATE INDEX IF NOT EXISTS ix_ev_rev_fact ON ev_revision(fact_id, rev);
CREATE TABLE IF NOT EXISTS ev_conflict(id TEXT PRIMARY KEY, collection TEXT, subject TEXT, measure TEXT, fact_ids TEXT,
  opened REAL, resolved_by TEXT, resolution TEXT, shipped TEXT, mine TEXT);
CREATE TABLE IF NOT EXISTS ev_view(collection TEXT PRIMARY KEY, built REAL, sha256 TEXT, fact_count INT, path TEXT,
  seed_sha256 TEXT, kind TEXT, by TEXT);
"""
_EV_OK = set()
_EV_LOCK = threading.RLock()

# The collections and their rules. class: 1 configuration, 2 derived from an open source, 3 imported by the
# user, 4 entered by an editor, 5 seed. refresh: days between looks. A person's layer always wins over the shipped file
# or a refresh; a disagreement is listed, never settled silently.
EV_COLLECTIONS = {
    "cities.json": {"title": "Cities of 50,000 or more (GeoNames)", "class": 2, "refresh": 365, "derive": "cities"},
    "geo-not.json": {"title": "English words that are also town names", "class": 2, "refresh": 365, "derive": "geo_not"},
    "forces.json": {"title": "Armed forces personnel, ranked by source", "class": 4, "refresh": 30},
    "holdings.json": {"title": "Equipment and personnel tables", "class": 4, "refresh": 90},
    "deliveries.json": {"title": "Orders and deliveries by programme", "class": 4, "refresh": 90},
    "transfers.json": {"title": "Arms transfers reported to the OSCE", "class": 4, "refresh": 365},
    "nato.json": {"title": "NATO's defence expenditure tables", "class": 4, "refresh": 365},
    "purl.json": {"title": "PURL contributions to Ukraine", "class": 4, "refresh": 30},
    "dow-afr.json": {"title": "Agency Financial Report", "class": 4, "refresh": 365},
    "dow-budget.json": {"title": "Budget books", "class": 4, "refresh": 365},
    "official-reports.json": {"title": "Official assessments (USCC)", "class": 4, "refresh": 90},
    "costs.json": {"title": "Unit prices for war costs", "class": 4, "refresh": 180},
    "deflators.json": {"title": "Price indexes (BLS CPI-U, DoD deflators)", "class": 4, "refresh": 365},
    "deployments.json": {"title": "What the deployment map looks for: groups, carriers, places", "class": 1, "refresh": 180},
    "deployment-counts.json": {"title": "Official deployment counts and crew sizes", "class": 4, "refresh": 30},
    "presence.json": {"title": "U.S. presence with no current count", "class": 4, "refresh": 90},
    "agencies.json": {"title": "U.S. agencies' offices abroad", "class": 4, "refresh": 30},
    "elections.json": {"title": "Seats not up in each general election", "class": 4, "refresh": 365},
    "commands.json": {"title": "Combatant commands", "class": 4, "refresh": 365},
    "history.json": {"title": "Each theater's road to war", "class": 4, "refresh": 180},
    "adiz-world.json": {"title": "Air defence identification zones", "class": 4, "refresh": 365},
    "groups.json": {"title": "Groups' members and sources", "class": 4, "refresh": 180},
    "unsc-subjects.json": {"title": "Security Council meetings bound by hand", "class": 4, "refresh": 30},
    "conflicts.json": {"title": "War Room theaters, trackers and map frames", "class": 1, "refresh": 180},
    "conflict-facts.json": {"title": "Theaters' places, parties, war starts, front points", "class": 4, "refresh": 180},
    "disputed.json": {"title": "Territories whose status a map must state", "class": 4, "refresh": 365},
    "key-facts.json": {"title": "Free keys' stated limits and lifetimes", "class": 4, "refresh": 180},
    "outlets.json": {"title": "Who owns each outlet", "class": 4, "refresh": 365},
}
EV_CONFLICT_RULE = "the person's value stays; a disagreement with the shipped file or a refresh is listed to settle"
# Fields that name an item inside a list, so a layer still finds its row when rows are added or reordered.
EV_ID_FIELDS = ("id", "key", "source", "code", "name", "cc", "iso")


def views_dir():
    return os.path.join(DATA, "views")


def ev_db():
    c = db()
    path = core.DB_PATH
    if path not in _EV_OK:
        with _EV_LOCK:
            if path not in _EV_OK:
                c.executescript(EV_SCHEMA)
                _EV_OK.add(path)
    return c


def ev_register():
    """The collections as rows (idempotent), so the store says what each file is and how it is kept."""
    with ev_db() as c:
        for f, m in EV_COLLECTIONS.items():
            c.execute("INSERT OR REPLACE INTO ev_collection VALUES(?,?,?,?,?,?,?,?,?)",
                      (f, m["title"], m["class"], f, "", m["refresh"], "newest active value; older kept in the store",
                       EV_CONFLICT_RULE, 1))


# ---------------------------------------------------------------- paths inside a document
def ev_item_id(x):
    """A list item's identity: its naming fields, or None when it has none (then it is matched by place)."""
    if not isinstance(x, dict):
        return None
    ident = {k: x[k] for k in EV_ID_FIELDS if k in x and isinstance(x[k], (str, int, float))}
    return ident or None


def _find(lst, step):
    for i, x in enumerate(lst):
        if isinstance(step, dict) and ev_item_id(x) == step:
            return i
    return None


def ev_get(doc, path):
    """The value at path, or KeyError."""
    cur = doc
    for step in path:
        if isinstance(cur, dict) and isinstance(step, str):
            cur = cur[step]
        elif isinstance(cur, list) and isinstance(step, int):
            cur = cur[step]
        elif isinstance(cur, list) and isinstance(step, dict):
            i = _find(cur, step)
            if i is None:
                raise KeyError(json.dumps(step))
            cur = cur[i]
        else:
            raise KeyError(str(step))
    return cur


def ev_apply(doc, path, op, value):
    """Apply one layer to doc in place: set (or add) value at path, or delete it. False when the place is gone."""
    if not path:
        return False
    cur = doc
    for step in path[:-1]:
        try:
            if isinstance(cur, dict) and isinstance(step, str):
                if step not in cur and op != "del":
                    cur[step] = {}
                cur = cur[step]
            elif isinstance(cur, list) and isinstance(step, int):
                cur = cur[step]
            elif isinstance(cur, list) and isinstance(step, dict):
                i = _find(cur, step)
                if i is None:
                    return False
                cur = cur[i]
            else:
                return False
        except (KeyError, IndexError):
            return False
    last = path[-1]
    if isinstance(cur, dict) and isinstance(last, str):
        if op == "del":
            cur.pop(last, None)
        else:
            cur[last] = value
        return True
    if isinstance(cur, list) and isinstance(last, dict):
        i = _find(cur, last)
        if op == "del":
            if i is not None:
                cur.pop(i)
            return True
        if i is None:
            cur.append(value)
        else:
            cur[i] = value
        return True
    if isinstance(cur, list) and isinstance(last, int):
        if op == "del":
            if last < len(cur):
                cur.pop(last)
            return True
        if last < len(cur):
            cur[last] = value
        elif last == len(cur):
            cur.append(value)
        else:
            return False
        return True
    return False


def ev_diff(old, new, path=()):
    """The changes that turn old into new: [(path, op, value)], with list items matched by their naming fields, so a
    layer names the row it changes, not its place."""
    out = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in new:
            if k not in old:
                out.append((path + (k,), "set", new[k]))
            elif old[k] != new[k]:
                out += ev_diff(old[k], new[k], path + (k,))
        for k in old:
            if k not in new:
                out.append((path + (k,), "del", None))
        return out
    if isinstance(old, list) and isinstance(new, list):
        oid, nid = [ev_item_id(x) for x in old], [ev_item_id(x) for x in new]
        keyed = all(i is not None for i in oid + nid) and len({json.dumps(i, sort_keys=True) for i in oid}) == len(oid) \
            and len({json.dumps(i, sort_keys=True) for i in nid}) == len(nid)
        if keyed:
            omap = {json.dumps(i, sort_keys=True): x for i, x in zip(oid, old)}
            for i, x in zip(nid, new):
                k = json.dumps(i, sort_keys=True)
                if k not in omap:
                    out.append((path + (i,), "set", x))
                elif omap[k] != x:
                    out += ev_diff(omap[k], x, path + (i,))
            nkeys = {json.dumps(i, sort_keys=True) for i in nid}
            for i in oid:
                if json.dumps(i, sort_keys=True) not in nkeys:
                    out.append((path + (i,), "del", None))
            return out
    if old != new:
        out.append((path, "set", new))
    return out


def _path_key(path):
    return json.dumps(list(path), sort_keys=True, ensure_ascii=False)


# ---------------------------------------------------------------- layers
def shipped_path(name):
    return os.path.join(FACTS, name)


def shipped_doc(name):
    with open(shipped_path(name), encoding="utf-8") as f:
        raw = f.read()
    return json.loads(raw), hashlib.sha256(raw.encode("utf-8")).hexdigest()


def ev_layers(collection, status=("ACTIVE", "CONFLICT")):
    q = ",".join("?" * len(status))
    rows = ev_db().execute(f"SELECT id, subject, op, value, base, by, at, method, status FROM ev_fact WHERE collection=? AND op IN ('set','del') "
                           f"AND status IN ({q}) ORDER BY at",
                           (collection, *status)).fetchall()
    return [{"id": r[0], "path": json.loads(r[1]), "op": r[2], "value": json.loads(r[3]) if r[3] else None,
             "base": json.loads(r[4]) if r[4] else None, "by": r[5], "at": r[6], "method": r[7], "status": r[8]} for r in rows]


def ev_save_doc(collection, new_doc, by, method="import", reason="", source_id="", locator="", quote="", link=None):
    """Keep what a writer changed in a collection as layers over the shipped file, then rebuild the view. The writer
    hands the whole document as it wants it (as it used to write the file); only the differences from what pages read
    now become layers. Returns how many layers were added or changed."""
    if collection not in EV_COLLECTIONS:
        raise ValueError(f"{collection} is not a kept collection")
    with _EV_LOCK:
        current = ev_materialize(collection)[0]
        shipped, _ = shipped_doc(collection)
        changes = ev_diff(current, new_doc)
        now = time.time()
        with ev_db() as c:
            for path, op, value in changes:
                pk = _path_key(path)
                fid = hashlib.sha256((collection + "|" + pk).encode("utf-8")).hexdigest()[:24]
                try:
                    base = ev_get(shipped, path)
                    base_js = json.dumps(base, ensure_ascii=False)
                except (KeyError, IndexError):
                    base_js = ""
                old = c.execute("SELECT value FROM ev_fact WHERE id=?", (fid,)).fetchone()
                rev = (c.execute("SELECT MAX(rev) FROM ev_revision WHERE fact_id=?", (fid,)).fetchone()[0] or 0) + 1
                val_js = json.dumps(value, ensure_ascii=False) if op != "del" else ""
                lk = (link(path) if link else None) or {}
                c.execute("INSERT OR REPLACE INTO ev_fact(id, collection, subject, measure, value, unit, as_of, period, scope_json, source_id, "
                          "snapshot_id, locator, quote, method, status, level, basis, base, op, by, at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (fid, collection, pk, str(path[-1]) if path else "", val_js, "", "", "", "", lk.get("source_id", source_id),
                           lk.get("snapshot_id", ""), str(lk.get("locator", locator))[:200], str(lk.get("quote", quote))[:400],
                           method, "ACTIVE", "", "", base_js, op, by, now))
                c.execute("INSERT INTO ev_revision(fact_id, rev, value_json, by, at, reason, prev_rev) VALUES(?,?,?,?,?,?,?)",
                          (fid, rev, val_js if op != "del" else json.dumps({"deleted": True}), by, now, reason[:200], rev - 1 if old else None))
                c.execute("DELETE FROM ev_conflict WHERE id=? AND resolved_by IS NULL", (fid,))
        ev_build(collection, by=by)
        return len(changes)


def ev_materialize(collection):
    """(document, conflicts): the shipped file with every active layer applied. A layer whose shipped value changed
    since it was made (an update brought a new figure) is still applied, and listed as a conflict."""
    meta = EV_COLLECTIONS.get(collection) or {}
    if meta.get("derive"):
        p = os.path.join(views_dir(), collection)
        src = p if os.path.exists(p) else shipped_path(collection)
        with open(src, encoding="utf-8") as f:
            return json.load(f), []
    doc, _ = shipped_doc(collection)
    conflicts = []
    for lay in ev_layers(collection):
        try:
            now_base = json.dumps(ev_get(doc, lay["path"]), ensure_ascii=False)
        except (KeyError, IndexError):
            now_base = ""
        base = json.dumps(lay["base"], ensure_ascii=False) if lay["base"] is not None else ""
        mine = json.dumps(lay["value"], ensure_ascii=False) if lay["op"] != "del" else ""
        if now_base != base and now_base != mine:
            conflicts.append({"id": lay["id"], "path": lay["path"], "shipped": now_base, "mine": mine, "by": lay["by"], "at": lay["at"]})
        ev_apply(doc, lay["path"], lay["op"], lay["value"])
    return doc, conflicts


def _write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def ev_count(doc):
    """Leaf values in a document, for the view's fact count."""
    if isinstance(doc, dict):
        return sum(ev_count(v) for v in doc.values())
    if isinstance(doc, list):
        return sum(ev_count(v) for v in doc)
    return 1


def ev_preview(collection, new_doc=None):
    """What building the view would change against what pages read now: {added, changed, dropped, rows: [...]}."""
    new_doc = ev_materialize(collection)[0] if new_doc is None else new_doc
    with open(fact_path(collection), encoding="utf-8") as f:
        cur = json.load(f)
    ch = ev_diff(cur, new_doc)
    kinds = {"added": 0, "changed": 0, "dropped": 0}
    rows = []
    for path, op, value in ch:
        try:
            was = ev_get(cur, path)
            k = "dropped" if op == "del" else "changed"
        except (KeyError, IndexError):
            was, k = None, "added"
        if isinstance(was, list) and isinstance(value, list):
            # A list of plain rows (cities): count the rows themselves.
            o, nw = Counter(json.dumps(x, sort_keys=True) for x in was), Counter(json.dumps(x, sort_keys=True) for x in value)
            for what, rows_ in (("added", nw - o), ("dropped", o - nw)):
                kinds[what] += sum(rows_.values())
                for r_ in list(rows_)[:max(0, 200 - len(rows))]:
                    rows.append({"what": what, "path": ev_path_label(path), "value": r_[:160]})
            continue
        kinds[k] += 1
        if len(rows) < 200:
            rows.append({"what": k, "path": ev_path_label(path), "value": json.dumps(value, ensure_ascii=False)[:160] if op != "del" else ""})
    return {**kinds, "rows": rows}


def ev_path_label(path):
    out = []
    for s in path:
        if isinstance(s, dict):
            out.append("[" + ", ".join(f"{k}={v}" for k, v in s.items()) + "]")
        else:
            out.append(str(s))
    return " › ".join(out)


def ev_build(collection, by="refresh", doc=None, kind="layers"):
    """Write the view the pages read (atomically) and note the build. With no layers left and nothing derived, the
    view is removed so pages read the shipped file again."""
    with _EV_LOCK:
        meta = EV_COLLECTIONS.get(collection) or {}
        p = os.path.join(views_dir(), collection)
        conflicts = []
        if doc is None:
            if not meta.get("derive") and not ev_layers(collection):
                return ev_rollback(collection, by=by)
            doc, conflicts = ev_materialize(collection)
        _write_atomic(p, doc)
        try:
            _, seed = shipped_doc(collection)
        except (OSError, ValueError):
            seed = ""
        with open(p, "rb") as f:
            raw = f.read()
        with ev_db() as c:
            c.execute("INSERT OR REPLACE INTO ev_view VALUES(?,?,?,?,?,?,?,?)",
                      (collection, time.time(), hashlib.sha256(raw).hexdigest(), ev_count(doc), os.path.relpath(p, DATA), seed,
                       "derived" if meta.get("derive") else kind, by))
            for x in conflicts:
                c.execute("INSERT OR IGNORE INTO ev_conflict(id, collection, subject, measure, fact_ids, opened, shipped, mine) VALUES(?,?,?,?,?,?,?,?)",
                          (x["id"], collection, _path_key(x["path"]), str(x["path"][-1]) if x["path"] else "", json.dumps([x["id"]]),
                           time.time(), x["shipped"][:2000], x["mine"][:2000]))
                c.execute("UPDATE ev_fact SET status='CONFLICT' WHERE id=?", (x["id"],))
        return {"collection": collection, "built": True, "conflicts": len(conflicts)}


def ev_rollback(collection, by="you"):
    """Pages read the shipped file again: the view is removed. Layers stay in the store as evidence (retired when the
    person asks to drop them, never deleted)."""
    p = os.path.join(views_dir(), collection)
    try:
        os.remove(p)
    except FileNotFoundError:
        pass
    with ev_db() as c:
        c.execute("DELETE FROM ev_view WHERE collection=?", (collection,))
    return {"collection": collection, "built": False, "conflicts": 0}


def ev_retire(collection, by="you"):
    """Drop every layer of a collection (kept as RETIRED) and read the shipped file again."""
    with ev_db() as c:
        c.execute("UPDATE ev_fact SET status='RETIRED' WHERE collection=? AND op IN ('set','del') AND status IN ('ACTIVE','CONFLICT')", (collection,))
        c.execute("UPDATE ev_conflict SET resolved_by=?, resolution='retired' WHERE collection=? AND resolved_by IS NULL", (by, collection))
    return ev_rollback(collection, by=by)


def ev_resolve(conflict_id, keep, by="you"):
    """Settle a conflict: keep="mine" keeps the person's value (now measured against the new shipped one), keep="shipped"
    retires the person's layer so the shipped value shows."""
    if keep not in ("mine", "shipped"):
        raise ValueError("Keep mine or the shipped value.")
    r = ev_db().execute("SELECT collection FROM ev_conflict WHERE id=? AND resolved_by IS NULL", (conflict_id,)).fetchone()
    if not r:
        raise ValueError("That conflict is already settled.")
    coll = r[0]
    shipped, _ = shipped_doc(coll)
    with ev_db() as c:
        lay = c.execute("SELECT subject FROM ev_fact WHERE id=?", (conflict_id,)).fetchone()
        if keep == "mine" and lay:
            try:
                base = json.dumps(ev_get(shipped, json.loads(lay[0])), ensure_ascii=False)
            except (KeyError, IndexError):
                base = ""
            c.execute("UPDATE ev_fact SET status='ACTIVE', base=? WHERE id=?", (base, conflict_id))
        else:
            c.execute("UPDATE ev_fact SET status='RETIRED' WHERE id=?", (conflict_id,))
        c.execute("UPDATE ev_conflict SET resolved_by=?, resolution=? WHERE id=?", (by, keep, conflict_id))
    ev_build(coll, by=by)
    return {"collection": coll, "kept": keep}


# ---------------------------------------------------------------- sources and kept files
def ev_keep_file(path, url="", via="user_file", source_id=""):
    """Note a file a fact was read from (a saved page or PDF the user imported, a Chrome or archived copy): its hash
    and size, so the figure can be traced to the exact bytes. Returns the snapshot id ("" when the file is gone)."""
    try:
        h = hashlib.sha256()
        size = 0
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
                size += len(chunk)
    except OSError:
        return ""
    sid = h.hexdigest()[:24]
    with ev_db() as c:
        c.execute("INSERT OR REPLACE INTO ev_snapshot VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (sid, source_id, url, os.path.getmtime(path), h.hexdigest(), size, os.path.relpath(path, DATA), via, "", None))
    return sid


def ev_add_source(sid, publisher="", title="", url="", kind="", licence="", terms_verdict="", recipe="", refresh_days=0, notes=""):
    """A source in the registry (kept, never duplicated: the newest description wins)."""
    with ev_db() as c:
        old = c.execute("SELECT added FROM ev_source WHERE id=?", (sid,)).fetchone()
        c.execute("INSERT OR REPLACE INTO ev_source VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (sid, publisher, title, url, kind, licence, terms_verdict, recipe, refresh_days, old[0] if old else time.time(), notes))


# ---------------------------------------------------------------- snapshots (PIQB's kept source copies)
def ev_index_snapshots():
    """Index the kept source copies under data/evidence (PIQB's, one gzip per URL) into ev_snapshot. Returns how many."""
    d = os.path.join(DATA, "evidence")
    if not os.path.isdir(d):
        return 0
    n = 0
    with ev_db() as c:
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json.gz"):
                continue
            p = os.path.join(d, fn)
            try:
                with gzip.open(p, "rt", encoding="utf-8") as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            via = {"live": "direct", "archive": "wayback"}.get(rec.get("via"), rec.get("via") or "none")
            c.execute("INSERT OR REPLACE INTO ev_snapshot VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (fn[:-8], "", rec.get("url", ""), rec.get("retrieved") or 0, rec.get("sha256", ""), len(rec.get("text") or ""),
                       os.path.relpath(p, DATA), via, str(rec.get("archived") or ""), None))
            n += 1
    return n


# ---------------------------------------------------------------- state for the Tests page, and the start-up check
def ev_state():
    c = ev_db()
    views = {r[0]: {"built": r[1], "facts": r[3], "kind": r[6], "by": r[7], "seed": r[5]}
             for r in c.execute("SELECT collection, built, sha256, fact_count, path, seed_sha256, kind, by FROM ev_view")}
    layers = dict(c.execute("SELECT collection, COUNT(*) FROM ev_fact WHERE op IN ('set','del') AND status IN ('ACTIVE','CONFLICT') "
                            "GROUP BY collection").fetchall())
    conf = [{"id": r[0], "collection": r[1], "what": ev_path_label(json.loads(r[2])), "shipped": r[3], "mine": r[4], "opened": r[5]}
            for r in c.execute("SELECT id, collection, subject, shipped, mine, opened FROM ev_conflict WHERE resolved_by IS NULL ORDER BY opened")]
    snaps = c.execute("SELECT COUNT(*) FROM ev_snapshot").fetchone()[0]
    out = []
    for f, m in EV_COLLECTIONS.items():
        v = views.get(f)
        out.append({"file": f, "title": m["title"], "class": m["class"], "derive": m.get("derive", ""), "layers": layers.get(f, 0),
                    "reads": "store" if v and os.path.exists(os.path.join(views_dir(), f)) else "shipped", "view": v})
    return {"collections": out, "conflicts": conf, "snapshots": snaps, "facts": ev_facts()}


def ev_register_outlets():
    """Each outlet's ownership as a registry row: the outlet's owner, and the page that states it when there is one."""
    try:
        with open(fact_path("outlets.json"), encoding="utf-8") as f:
            outs = json.load(f).get("outlets") or []
    except (OSError, ValueError):
        return 0
    for o in outs:
        cite = o.get("cite") or {}
        ev_add_source("outlet:" + o.get("name", ""), o.get("name", ""), cite.get("title", ""), cite.get("url", ""), "press",
                      recipe="outlets", refresh_days=365, notes=f"owner: {o.get('owner', '')}" + ("" if cite.get("url") else " (uncited)"))
    return len(outs)


# ---------------------------------------------------------------- recorded facts: each figure of a kept file with its check
# A recorded fact is a figure as its kept file states it (op ""), beside the person's layers (op set/del), which are the
# only rows applied to a view. level: VERIFIED when the figure is in the words quoted from its source, UNSUPPORTED when
# it is not or the source is missing, QUALIFIED when the source gives no number. status: ACTIVE, STALE when its checked
# date is older than the collection's refresh, RETIRED when it left the file (kept as evidence).
EV_NUM_WORDS = {1: ("one", "a", "an", "another", "single"), 2: ("two",), 3: ("three",), 4: ("four",), 5: ("five",), 6: ("six",),
                7: ("seven",), 8: ("eight",), 9: ("nine",), 10: ("ten",), 12: ("twelve", "a dozen")}


EV_SCALE = {"thousand": 1000, "million": 1000000, "billion": 1000000000, "万": 10000, "億": 100000000}


def ev_numbers(words):
    """The numbers in a quote, in order; a range like 3,000-3,200 counts as its upper end, and 1.5 million (or 24.7万)
    as 1,500,000 (247,000)."""
    words = re.sub(r"(\d+(?:\.\d+)?)\s*(thousand|million|billion|万|億)",
                   lambda m: f" {round(float(m.group(1)) * EV_SCALE[m.group(2)]):,} ", words or "")
    s = re.sub(r"(\d[\d,]*\d|\d)\s*[-–]\s*(\d[\d,]*\d|\d)", r"\2", words or "")
    return [int(m.replace(",", "")) for m in re.findall(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?!\d|,\d)|(?<![\w.,])\d+(?!\d|,\d)", s)]


def ev_number_check(value, words):
    """(level, basis) for a figure against the words quoted from its source."""
    if value is None:
        return "QUALIFIED", "the source gives no number"
    if not words:
        return "UNSUPPORTED", "no words kept from the source"
    try:
        v = int(value)
    except (TypeError, ValueError):
        return "UNSUPPORTED", "not a number"
    nums = ev_numbers(words)
    if v in nums:
        return "VERIFIED", "the figure is in the words"
    if any(re.search(r"\b" + w + r"\b", words, re.I) for w in EV_NUM_WORDS.get(v, ())):
        return "VERIFIED", "the figure is in the words, spelled out"
    for size in (2, 3):
        for i in range(len(nums) - size + 1):
            if sum(nums[i:i + size]) == v:
                return "VERIFIED", "the sum of " + " + ".join(f"{x:,}" for x in nums[i:i + size]) + " in the words"
    return "UNSUPPORTED", "the figure is not in the words"


def ev_record_facts(collection, facts, by="shipped"):
    """Keep a collection's figures as recorded facts: new ones added, a changed value given a new revision, ones that
    left the file retired. Each fact: {subject, measure, value, unit, as_of, scope, source_id, snapshot_id, locator,
    quote, method, level, basis, checked}. Returns {facts, verified, unsupported, qualified, stale}."""
    refresh = (EV_COLLECTIONS.get(collection) or {}).get("refresh") or 365
    today = datetime.now(TZ).date()
    now = time.time()
    seen, tally = set(), {"facts": 0, "verified": 0, "unsupported": 0, "qualified": 0, "stale": 0}
    with _EV_LOCK, ev_db() as c:
        for f in facts:
            fid = "fact:" + hashlib.sha256(f"{collection}|{f['subject']}|{f['measure']}".encode("utf-8")).hexdigest()[:24]
            if fid in seen:
                continue
            seen.add(fid)
            status = "ACTIVE"
            try:
                if (today - datetime.strptime(str(f.get("checked") or "")[:10], "%Y-%m-%d").date()).days > refresh:
                    status = "STALE"
            except ValueError:
                status = "STALE"
            val_js = json.dumps(f.get("value"), ensure_ascii=False)
            old = c.execute("SELECT value FROM ev_fact WHERE id=?", (fid,)).fetchone()
            c.execute("INSERT OR REPLACE INTO ev_fact(id, collection, subject, measure, value, unit, as_of, period, scope_json, source_id, "
                      "snapshot_id, locator, quote, method, status, level, basis, base, op, by, at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (fid, collection, f["subject"], f["measure"], val_js, f.get("unit", ""), f.get("as_of", ""), str(f.get("checked") or ""),
                       json.dumps(f.get("scope") or {}, ensure_ascii=False), f.get("source_id", ""), f.get("snapshot_id", ""),
                       str(f.get("locator") or "")[:200], str(f.get("quote") or "")[:400], f.get("method", "edit"), status,
                       f.get("level", ""), f.get("basis", ""), "", "", by, now))
            if not old or old[0] != val_js:
                rev = (c.execute("SELECT MAX(rev) FROM ev_revision WHERE fact_id=?", (fid,)).fetchone()[0] or 0) + 1
                c.execute("INSERT INTO ev_revision(fact_id, rev, value_json, by, at, reason, prev_rev) VALUES(?,?,?,?,?,?,?)",
                          (fid, rev, val_js, by, now, "recorded" if not old else "the file's figure changed", rev - 1 if old else None))
            tally["facts"] += 1
            tally[{"VERIFIED": "verified", "UNSUPPORTED": "unsupported"}.get(f.get("level"), "qualified")] += 1
            tally["stale"] += status == "STALE"
        q = ",".join("?" * len(seen)) or "''"
        c.execute(f"UPDATE ev_fact SET status='RETIRED', at=? WHERE collection=? AND op='' AND status!='RETIRED' AND id NOT IN ({q})",
                  (now, collection, *seen))
    return tally


def ev_snapshot_for(*urls):
    """The id of a kept copy of any of these addresses, or ""."""
    urls = [u for u in urls if u]
    if not urls:
        return ""
    r = ev_db().execute(f"SELECT id FROM ev_snapshot WHERE url IN ({','.join('?' * len(urls))}) ORDER BY fetched DESC LIMIT 1", urls).fetchone()
    return r[0] if r else ""


def ev_source_id(url, publisher="", title="", kind="official", notes=""):
    """The registry row of a source page, added when new; its id from the address."""
    sid = "src:" + hashlib.sha256((url or publisher + title).encode("utf-8")).hexdigest()[:16]
    ev_add_source(sid, publisher, title, url, kind, recipe="by hand", notes=notes)
    return sid


def ev_register_deployments():
    """deployment-counts.json as recorded facts: each official count with the words it was read from, and each crew
    class's figures with the Navy fact file's words. Returns the tally."""
    try:
        with open(fact_path("deployment-counts.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    today = datetime.now(TZ).date().isoformat()
    facts = []
    for o in d.get("official") or []:
        if o.get("until") and o["until"] < today:
            continue
        subject = " · ".join(x for x in (o.get("force"), o.get("where"), o.get("kind"), o.get("item"), o.get("basis"),
                                         o.get("publisher")) if x)
        level, basis = ev_number_check(o.get("count"), o.get("words"))
        if not o.get("url") or not o.get("publisher"):
            level, basis = "UNSUPPORTED", "no source page kept"
        sid = ev_source_id(o.get("url", ""), o.get("publisher", ""), o.get("report", ""),
                           notes="read at " + o["read_at"] if o.get("read_at") else "")
        facts.append({"subject": subject, "measure": "count", "value": o.get("count"), "unit": o.get("kind", ""),
                      "as_of": o.get("asof") or o.get("published") or "", "checked": o.get("checked", ""),
                      "scope": {k: o[k] for k in ("scope", "command", "approx", "undated") if o.get(k)},
                      "source_id": sid, "snapshot_id": ev_snapshot_for(o.get("read_at"), o.get("url")),
                      "locator": o.get("read_at") or o.get("url", ""), "quote": o.get("words", ""), "level": level, "basis": basis})
    for cl in (d.get("crews") or {}).get("classes") or []:
        sid = ev_source_id(cl.get("url", ""), cl.get("publisher", ""), cl.get("report", ""),
                           notes=f"archived copy of {cl.get('archived', '')}" if cl.get("archive") else "")
        figs = [("crew", cl.get("ship"), cl.get("ship_words")), ("troops", cl.get("troops"), cl.get("troops_words"))]
        figs += [(f"crew, hull {h}", v, cl.get("ship_words")) for h, v in (cl.get("ship_by_hull") or {}).items()]
        for measure, v, words in figs:
            if v is None and measure == "troops":
                continue
            level, basis = ev_number_check(v, words)
            facts.append({"subject": f"{cl.get('class', '')} ({cl.get('type', '')})", "measure": measure, "value": v, "unit": "people",
                          "as_of": cl.get("archived", ""), "checked": cl.get("checked", ""), "source_id": sid,
                          "snapshot_id": ev_snapshot_for(cl.get("archive"), cl.get("url")), "locator": cl.get("archive") or cl.get("url", ""),
                          "quote": words or "", "level": level, "basis": basis})
    return ev_record_facts("deployment-counts.json", facts)


def ev_layer_links(collection):
    """{path key prefix: (snapshot_id, method, by, source_id)} of the person's newest layers, for linking a figure to the
    file it was imported from."""
    out = {}
    for sub, snap, method, by, sid in ev_db().execute(
            "SELECT subject, snapshot_id, method, by, source_id FROM ev_fact WHERE collection=? AND op IN ('set','del') "
            "AND status IN ('ACTIVE','CONFLICT') ORDER BY at", (collection,)):
        path = json.loads(sub)
        out[_path_key(path[:3])] = (snap or "", method or "", by or "", sid or "")
    return out


def ev_register_forces():
    """forces.json as recorded facts: each figure with the page and words it rests on, checked against those words,
    its source in the registry by tier; a figure the person imported or confirmed carries their kept file and name."""
    try:
        with open(fact_path("forces.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    kinds = {"official": "official", "government": "official", "research": "academic"}
    srcs = d.get("sources") or {}
    for sid, s_ in srcs.items():
        ev_add_source(sid, s_.get("publisher", ""), s_.get("title", ""), s_.get("url", ""), kinds.get(s_.get("tier"), "press"),
                      recipe="forces", refresh_days=30,
                      notes="; ".join(x for x in (f"tier {s_.get('tier', '')}", f"via {s_['via']}" if s_.get("via") else "",
                                                  f"archived copy of {s_['archived']}" if s_.get("archive") else "") if x))
    links = ev_layer_links("forces.json")
    facts = []
    for cc, rows in (d.get("countries") or {}).items():
        for r in rows:
            src = srcs.get(r.get("source")) or {}
            v = r.get("value")
            n = v[0] if isinstance(v, list) and v else v
            level, basis = ev_number_check(n, r.get("says"))
            if n is None and r.get("says"):
                level, basis = "QUALIFIED", r["says"][:120]
            if not src.get("url"):
                level, basis = "UNSUPPORTED", "its source is not in the file"
            lk = links.get(_path_key(["countries", cc, ev_item_id(r)])) or links.get(_path_key(["sources", r.get("source", "")])) or ()
            page = r.get("pdf_page") or r.get("page")
            facts.append({"subject": f"{cc} · {r.get('label') or r.get('key')} · {r.get('source', '')}", "measure": r.get("key", ""),
                          "value": v, "unit": "people", "as_of": r.get("as_of", ""), "checked": src.get("copied", ""),
                          "scope": {k: r[k] for k in ("of",) if r.get(k)} | ({"qualifier": v[1]} if isinstance(v, list) and len(v) > 1 else {}),
                          "source_id": r.get("source", ""), "snapshot_id": (lk[0] if lk else "") or ev_snapshot_for(src.get("archive"), src.get("url")),
                          "locator": ", ".join(x for x in (f"page {page}" if page else "", r.get("where", "")) if x),
                          "quote": r.get("says", ""), "method": lk[1] if lk and lk[1] else "edit", "level": level, "basis": basis})
    return ev_record_facts("forces.json", facts)


def ev_register_holdings():
    """holdings.json as recorded facts: each row's newest edition value per table, the table row it was copied from,
    its earlier editions, and whether it is old (equipment over HOLD_OLD years stays, marked old). The tables keep no
    quoted words, so a figure is QUALIFIED (copied from the named row) unless its types fail to add up to it or its
    source is missing (UNSUPPORTED)."""
    from piquet.balance import HOLD_OLD, hold_age, hold_check  # imported when called: defined later
    try:
        with open(fact_path("holdings.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    srcs = d.get("sources") or {}
    for sid, s_ in srcs.items():
        ev_add_source(sid, s_.get("publisher", ""), s_.get("title", ""), s_.get("url", ""), "academic" if s_.get("publisher") == "IISS" else "press",
                      recipe="holdings", refresh_days=90, notes=f"via {s_['via']}" if s_.get("via") else "")
    bad = hold_check()
    facts = []
    for cc, c in (d.get("countries") or {}).items():
        for t in c.get("tables") or []:
            src = srcs.get(t.get("source")) or {}
            for r in t.get("rows") or []:
                yv = [(y, v) for y, v in zip(t.get("years") or [], r.get("values") or []) if (v[0] if isinstance(v, list) else v) is not None]
                if not yv:
                    continue
                y, v = max(yv, key=lambda x: x[0])
                age = hold_age(y)
                miss = [b for b in bad if b.startswith(f"{cc}, {t.get('source')}") and f" {r.get('label')} " in b]
                if not src.get("url"):
                    level, basis = "UNSUPPORTED", "its source is not in the file"
                elif miss:
                    level, basis = "UNSUPPORTED", miss[0]
                else:
                    level, basis = "QUALIFIED", f"copied from the table row \"{r.get('where', '')}\"" + \
                                   ("; its types add up to it" if r.get("total") else "")
                old = bool(age is not None and age > HOLD_OLD and not str(r.get("key", "")).startswith("personnel:"))
                facts.append({"subject": f"{cc} · {r.get('label') or r.get('key')} · {t.get('source', '')}", "measure": r.get("key", ""),
                              "value": v, "unit": "count", "as_of": str(y), "checked": src.get("copied", ""),
                              "scope": {"edition": y, "age": age, "old": old, "of": r.get("of", ""),
                                        "earlier": {str(y_): v_ for y_, v_ in yv if y_ != y}},
                              "source_id": t.get("source", ""), "snapshot_id": ev_snapshot_for(src.get("url")),
                              "locator": f"row \"{r.get('where', '')}\", {y} edition", "quote": "", "level": level,
                              "basis": basis + (f"; {age} years old" if old else "")})
    return ev_record_facts("holdings.json", facts)


def ev_register_deliveries():
    """deliveries.json as recorded facts: each programme's facts (ordered, delivered, framework, expected, held) and
    shipments, each checked against the source's own words (and the English gloss where the source is not English)."""
    try:
        with open(fact_path("deliveries.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    srcs = dict(d.get("sources") or {})
    try:                                                 # a filing the transfers file keeps is cited from there (as dlv_cite does)
        with open(fact_path("transfers.json"), encoding="utf-8") as f:
            for sid, t_ in (json.load(f).get("sources") or {}).items():
                srcs.setdefault(sid, {"publisher": t_.get("publisher", ""), "title": f"{t_.get('doc', '')}, {t_.get('title', '')}".strip(", "),
                                      "url": t_.get("url", ""), "published": t_.get("date", ""), "copied": t_.get("copied", ""), "kind": "official"})
    except (OSError, ValueError):
        pass
    for sid, s_ in srcs.items():
        ev_add_source(sid, s_.get("publisher", ""), s_.get("title", ""), s_.get("url", ""), s_.get("kind", "press"),
                      recipe="deliveries", refresh_days=90,
                      notes="; ".join(x for x in ("partly behind a subscription" if s_.get("paywall") else "", f"in {s_['lang']}" if s_.get("lang") and s_["lang"] != "en" else "") if x))
    facts = []
    for cc, c in (d.get("countries") or {}).items():
        for p_ in c.get("programmes") or []:
            rows = [(f"{x.get('what', 'fact')} {i + 1}", x) for i, x in enumerate(p_.get("facts") or [])]
            rows += [(f"shipment {i + 1}", x) for i, x in enumerate(p_.get("events") or [])]
            for measure, x in rows:
                src = srcs.get(x.get("src")) or {}
                level, basis = ev_number_check(x.get("n"), x.get("says"))
                if level == "UNSUPPORTED" and x.get("en"):
                    l2, b2 = ev_number_check(x.get("n"), x.get("en"))
                    if l2 == "VERIFIED":
                        level, basis = l2, b2.replace("in the words", "in the English gloss")
                if not src.get("url"):
                    level, basis = "UNSUPPORTED", "its source is not in the file"
                facts.append({"subject": f"{cc} · {p_.get('label') or p_.get('id')} · {x.get('src', '')}", "measure": measure,
                              "value": x.get("n"), "unit": p_.get("type", ""), "as_of": x.get("date", ""), "checked": src.get("checked") or src.get("copied") or "",
                              "scope": {k: v for k, v in (("programme", p_.get("id")), ("what", x.get("what", "shipment")), ("same", x.get("same"))) if v},
                              "source_id": x.get("src", ""), "snapshot_id": ev_snapshot_for(src.get("url")), "locator": src.get("url", ""),
                              "quote": x.get("says", "") + (f" [{x['en']}]" if x.get("en") else ""), "level": level, "basis": basis})
    return ev_record_facts("deliveries.json", facts)


def ev_register_purl():
    """purl.json as recorded facts: the total, the number of countries and each named contributor, checked against
    the source's words (amounts are kept in millions of dollars and checked in dollars)."""
    try:
        with open(fact_path("purl.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    src = d.get("source") or {}
    sid = ev_source_id(src.get("url", ""), src.get("publisher", ""), src.get("title", ""), notes=f"dated {src.get('date', '')}")
    base = {"as_of": d.get("asof", ""), "checked": src.get("checked", ""), "source_id": sid,
            "snapshot_id": ev_snapshot_for(src.get("url")), "locator": src.get("where") or src.get("url", "")}

    def usd(subject, m, says):
        level, basis = ev_number_check(round(m * 1_000_000) if m is not None else None, says)
        return dict(base, subject=subject, measure="usd_m", value=m, unit="USD million", quote=says or "", level=level, basis=basis)

    tot = d.get("total") or {}
    facts = [usd("PURL · total", tot.get("usd_m"), tot.get("says"))]
    level, basis = ev_number_check(tot.get("countries"), tot.get("says"))
    facts.append(dict(base, subject="PURL · total", measure="countries", value=tot.get("countries"), unit="countries",
                      quote=tot.get("says", ""), level=level, basis=basis))
    facts += [usd(f"PURL · {c.get('country', '')}", c.get("usd_m"), c.get("says")) for c in d.get("contributors") or []]
    if not src.get("url"):
        facts = [dict(f, level="UNSUPPORTED", basis="no source page kept") for f in facts]
    return ev_record_facts("purl.json", facts)


def ev_register_groups():
    """groups.json's rosters as recorded facts: each group's members (and each named part, OPEC's two halves) with the
    page the roster was checked on and when. A roster keeps no quoted words, so it is QUALIFIED; UNSUPPORTED when it
    has no source page, names a country Piquet does not know (lexicon.json) or lists a member twice."""
    try:
        with open(fact_path("groups.json"), encoding="utf-8") as f:
            gs = json.load(f).get("groups") or []
    except (OSError, ValueError):
        return {}
    known = {c for cs in (LEX.get("regions") or {}).values() for c in cs}
    facts = []
    for g in gs:
        sid = ev_source_id(g.get("source_url", ""), g.get("source", ""), g.get("name", ""), notes=f"roster of {g.get('name', '')}")
        rows = [("members", g.get("members") or [], False)] + [(f"part: {p_.get('name', '')}", p_.get("members") or [], bool(p_.get("hand_kept")))
                                                              for p_ in g.get("parts") or []]
        for measure, members, hand in rows:
            unknown = [m for m in members if m not in known]
            twice = sorted({m for m in members if members.count(m) > 1})
            if not g.get("source_url"):
                level, basis = "UNSUPPORTED", f"no source page kept (named: {g.get('source', '') or 'none'})"
            elif g.get("roster_unread"):
                level, basis = "UNSUPPORTED", f"the roster is not yet read from its source page ({g.get('source', '')})"
            elif unknown:
                level, basis = "UNSUPPORTED", "names a country Piquet does not know: " + ", ".join(unknown)
            elif twice:
                level, basis = "UNSUPPORTED", "lists twice: " + ", ".join(twice)
            elif hand:
                level, basis = "QUALIFIED", "kept by hand, to check against the source's own list"
            else:
                level, basis = "QUALIFIED", "roster as its source page lists it"
            facts.append({"subject": f"{g.get('name') or g.get('id')} ({g.get('id', '')})", "measure": measure, "value": len(members),
                          "unit": "members", "as_of": g.get("as_of", ""), "checked": g.get("as_of", ""),
                          "scope": {"members": members, **({"attends": g["attends"]} if g.get("attends") else {})},
                          "source_id": sid, "snapshot_id": ev_snapshot_for(g.get("source_url")), "locator": g.get("source_url", ""),
                          "quote": ", ".join(members), "level": level, "basis": basis})
    return ev_record_facts("groups.json", facts)


def ev_register_agencies():
    """agencies.json and the archive reads (data/agencies_archive.json) as one collection of recorded facts: each
    agency's list of offices abroad, by who read it (by hand from the page, or from an archive copy, with that copy's
    date and kept files), whether the list is complete, and which list the map's cards show (a complete archive read
    replaces the hand-kept one, as agencies_in does). An agency with no list found is UNSUPPORTED."""
    def load(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    hand, arc = load(fact_path("agencies.json")), load(os.path.join(DATA, "agencies_archive.json"))
    ha, aa = hand.get("agencies") or {}, arc.get("agencies") or {}
    facts = []
    for via, ags, offices in (("hand", ha, hand.get("offices") or []), ("archive", aa, arc.get("offices") or [])):
        for aid, a in ags.items():
            mine = [o for o in offices if o.get("agency") == aid]
            shown = (via == "archive" and (a.get("complete") or aid not in ha)) or (via == "hand" and not (aa.get(aid) or {}).get("complete"))
            sid = ev_source_id(a.get("url", ""), a.get("name", aid), "offices outside the United States", notes=a.get("section", ""))
            if not mine:
                level, basis = "UNSUPPORTED", a.get("note") or "no offices read"
            elif via == "archive":
                level, basis = "QUALIFIED", f"read from the archive copy of {a.get('archived', '')}"
            else:
                level, basis = "QUALIFIED", "entered by hand from the agency's own page" + (f" (dated {a['page_date']})" if a.get("page_date") else "")
            if mine and not a.get("complete"):
                basis += "; incomplete" + (f": {a['note']}" if a.get("note") else "")
            snaps = a.get("snapshots") or []
            facts.append({"subject": f"{a.get('name', aid)} ({aid}) · {via}", "measure": "offices", "value": len(mine), "unit": "offices",
                          "as_of": a.get("archived") or a.get("page_date") or "", "checked": a.get("checked", ""),
                          "scope": {"complete": bool(a.get("complete")), "shown": bool(shown), "via": via, "snapshots": snaps,
                                    "countries": sorted({o.get("country", "") for o in mine})},
                          "source_id": sid, "snapshot_id": snaps[0] if snaps else "", "method": "derived" if via == "archive" else "edit",
                          "locator": a.get("url", ""), "quote": "; ".join(f"{o.get('country', '')}: {o.get('name') or o.get('city', '')}" for o in mine[:40]),
                          "level": level, "basis": basis + ("" if shown else "; not shown (the other list stands)")})
    return ev_record_facts("agencies.json", facts)


def ev_register_presence():
    """presence.json as recorded facts: each place with a known U.S. presence and no count, its source and the words
    describing what is there. No number is kept, so a place is QUALIFIED; UNSUPPORTED when it has no source page or
    an official count (deployment-counts.json) now covers it, so it no longer belongs here."""
    from piquet.military import presence_covered  # imported when called: defined later
    try:
        with open(fact_path("presence.json"), encoding="utf-8") as f:
            places = json.load(f).get("places") or []
    except (OSError, ValueError):
        return {}
    facts = []
    for x in places:
        sid = ev_source_id(x.get("url", ""), x.get("source", ""), x.get("site", ""), notes="read at " + x["read_at"] if x.get("read_at") else "")
        cov = presence_covered(x)
        if not x.get("url"):
            level, basis = "UNSUPPORTED", "no source page kept"
        elif cov:
            level, basis = "UNSUPPORTED", (f"now counted: {cov['count']:,} {cov['basis']} ({cov['src']}, {cov['report']}), so it is left off the "
                                           "posture page; take it out of presence.json")
        else:
            level, basis = "QUALIFIED", "present, not counted, as its source describes it"
        facts.append({"subject": f"{x.get('where', '')} · {x.get('site', '')}", "measure": "present", "value": None, "unit": "",
                      "as_of": "", "checked": x.get("checked", ""), "scope": {"command": x.get("command", "")},
                      "source_id": sid, "snapshot_id": ev_snapshot_for(x.get("read_at"), x.get("url")),
                      "locator": x.get("read_at") or x.get("url", ""), "quote": x.get("what", ""), "level": level, "basis": basis})
    return ev_record_facts("presence.json", facts)


EV_NEAR_KM = 30   # a hand-placed point this close to a GeoNames city of the same name agrees with it


def ev_km(a, b, c, d):
    p = math.pi / 180
    return 6371 * 2 * math.asin(math.sqrt(math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2))


def ev_geonames_index():
    """{folded name: [(name, lat, lon, country code)]} from cities.json (GeoNames, CC BY 4.0)."""
    import unicodedata
    fold = lambda t: unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().strip()
    idx = {}
    try:
        with open(fact_path("cities.json"), encoding="utf-8") as f:
            for row in json.load(f).get("cities") or []:
                for n in {fold(row[0]), fold(row[1])} - {""}:
                    idx.setdefault(n, []).append((row[0], row[2], row[3], row[4]))
    except (OSError, ValueError, IndexError):
        pass
    return idx, fold


def ev_point_check(name, lat, lon, idx, fold):
    """(level, basis) for a hand-placed point: VERIFIED when a GeoNames city of the same name is within EV_NEAR_KM,
    UNSUPPORTED when it is not a point on Earth, else QUALIFIED with how far the nearest same-named city is."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return "UNSUPPORTED", "not a latitude and longitude"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return "UNSUPPORTED", "not a point on Earth (latitude and longitude swapped?)"
    same = idx.get(fold(name)) or []
    if not same:
        return "QUALIFIED", "placed by hand; no GeoNames city of that name"
    best = min(same, key=lambda c: ev_km(lat, lon, c[1], c[2]))
    km_ = ev_km(lat, lon, best[1], best[2])
    if km_ <= EV_NEAR_KM:
        return "VERIFIED", f"within {km_:.0f} km of GeoNames' {best[0]} ({best[3]})"
    return "QUALIFIED", f"placed by hand; GeoNames' nearest {best[0]} ({best[3]}) is {km_:,.0f} km away" + (", another place of that name" if km_ > 500 else "")


def ev_register_conflicts():
    """conflicts.json's facts (its matching words and trackers are settings): each map place, front point, PLA zone
    and line checked against GeoNames where a city of that name exists, and each theater's parties and war start as
    kept by hand. Nothing here carries its own source; a theater's Wikidata ids are community-edited, said so."""
    d = conflicts_doc()
    idx, fold = ev_geonames_index()
    gn = ev_source_id("https://download.geonames.org/export/dump/", "GeoNames", "cities15000 (CC BY 4.0)", kind="community",
                      notes="the check for hand-placed points, through cities.json")
    checked = (d.get("checked") or "")
    facts = []

    def point(subject, measure, name, ll, note=""):
        level, basis = ev_point_check(name, *(list(ll) + [None, None])[:2], idx, fold) if isinstance(ll, (list, tuple)) else ("UNSUPPORTED", "not a latitude and longitude")
        facts.append({"subject": subject, "measure": measure, "value": ll, "unit": "lat, lon",
                      "checked": datetime.now(TZ).date().isoformat() if level == "VERIFIED" else checked,     # the GeoNames comparison is the check
                      "source_id": gn if level == "VERIFIED" else "", "method": "edit", "quote": note,
                      "level": level, "basis": basis})

    for name, ll in (d.get("places") or {}).items():
        point(f"place · {name}", "point", name, ll)
    for z, ll in (d.get("pla_zones") or {}).items():
        point(f"PLA zone · {z}", "point", "", ll, "the middle of the area as Taiwan MND's daily maps draw it")
    for lid, ln in (d.get("lines") or {}).items():
        bad = [p_ for p_ in ln.get("pts") or [] if ev_point_check("", *(list(p_) + [None, None])[:2], idx, fold)[0] == "UNSUPPORTED"]
        facts.append({"subject": f"line · {ln.get('name', lid)}", "measure": "points", "value": ln.get("pts"), "unit": "lat, lon",
                      "checked": checked, "quote": ln.get("note", ""), "level": "UNSUPPORTED" if bad or not ln.get("pts") else "QUALIFIED",
                      "basis": "a point is not on Earth" if bad else "as its note describes it, kept by hand"})
    for t in d.get("theaters") or []:
        fr = t.get("front_ref")
        if fr:
            point(f"{t.get('name', t['id'])} · front", "front_ref", fr.get("name", ""), [fr.get("lat"), fr.get("lon")])
        if t.get("parties") or t.get("war_start"):
            wd = ", ".join(t.get("wikidata") or [])
            facts.append({"subject": f"{t.get('name', t['id'])} · parties", "measure": "parties",
                          "value": [p_.get("name") for p_ in t.get("parties") or []], "unit": "", "as_of": str(t.get("war_start") or ""),
                          "checked": checked, "scope": {"war_start": t.get("war_start"), "wikidata": t.get("wikidata") or []},
                          "quote": "; ".join(f"{p_.get('name')} ({p_.get('kind')}{', SIPRI: ' + p_['sipri'] if p_.get('sipri') else ''})" for p_ in t.get("parties") or []),
                          "level": "QUALIFIED", "basis": "kept by hand" + (f"; Wikidata {wd} (community-edited)" if wd else "")})
    return ev_record_facts("conflict-facts.json", facts)


EV_ENCYCLOPEDIAS = ("encyclopaedia britannica", "encyclopedia britannica", "wikipedia", "wikidata")


def ev_register_history():
    """history.json as recorded facts: each dated entry with its sources (an official or academic one, not only an
    encyclopedia), checked to sit inside its era and in date order; each leader with the official page; and the war's
    opening, each marked town checked against GeoNames and each mark's date against the opening's week."""
    try:
        with open(fact_path("history.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    idx, fold = ev_geonames_index()
    facts = []
    for tid, t in (d.get("theaters") or {}).items():
        eras = t.get("eras") or []
        prev = ""
        for e in t.get("entries") or []:
            date, srcs = str(e.get("date") or ""), e.get("sources") or []
            serious = [x for x in srcs if not any(w in (x.get("publisher") or "").lower() for w in EV_ENCYCLOPEDIAS)]
            era = next((r for r in eras if str(r.get("from") or "") <= date and (not r.get("to") or date < str(r["to"]) or
                                                                                  (str(r["to"]) and len(str(r["to"])) == 4 and date[:4] <= str(r["to"])))), None)
            if not srcs:
                level, basis = "UNSUPPORTED", "no source"
            elif not serious:
                level, basis = "UNSUPPORTED", "rests on an encyclopedia alone"
            elif not re.match(r"\d{4}-\d{2}-\d{2}$", date):
                level, basis = "UNSUPPORTED", "not a full date"
            elif date < prev:
                level, basis = "UNSUPPORTED", f"out of date order (after {prev})"
            elif eras and not era:
                level, basis = "UNSUPPORTED", "falls in none of the theater's eras"
            else:
                level, basis = "QUALIFIED", f"{len(serious)} official or academic source{'' if len(serious) == 1 else 's'}" + \
                               (f" and {len(srcs) - len(serious)} encyclopedia" if len(srcs) > len(serious) else "")
            prev = max(prev, date)
            first = serious[0] if serious else (srcs[0] if srcs else {})
            facts.append({"subject": f"{tid} · {date} · {e.get('title', '')}", "measure": "entry", "value": e.get("title", ""), "as_of": date,
                          "checked": e.get("checked", ""), "scope": {"sources": [x.get("url", "") for x in srcs]},
                          "source_id": ev_source_id(first.get("url", ""), first.get("publisher", ""), first.get("title", "")) if first else "",
                          "locator": first.get("url", ""), "quote": e.get("text", ""), "level": level, "basis": basis})
        for a in t.get("actors") or []:
            src = a.get("source") or {}
            facts.append({"subject": f"{tid} · {a.get('country', '')} leader", "measure": "leader", "value": a.get("leader", ""),
                          "checked": a.get("checked", ""), "source_id": ev_source_id(src.get("url", ""), src.get("publisher", ""), src.get("title", "")),
                          "locator": src.get("url", ""), "quote": f"{a.get('role', '')} {a.get('leader', '')}".strip(),
                          "level": "QUALIFIED" if src.get("url") else "UNSUPPORTED", "basis": "named on the official site" if src.get("url") else "no source"})
        o = t.get("opening")
        if o:
            m = re.search(r"(\d{4}-\d{2}-\d{2})", o.get("check") or "")
            set_on = m.group(1) if m else ""
            days = sorted(x.get("date", "") for x in o.get("marks") or [] if x.get("date"))
            lo = days[0] if days else ""
            yr = lo[:4]
            fm = re.findall(r"(\d{1,2}) (January|February|March|April|May|June|July|August|September|October|November|December)", o.get("frame") or "")
            months = {n: i + 1 for i, n in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"))}
            span = [f"{yr}-{months[mo]:02d}-{int(dd):02d}" for dd, mo in fm] if yr else []
            osrc = (o.get("sources") or [{}])[0]
            osid = ev_source_id(osrc.get("url", ""), osrc.get("publisher", ""), osrc.get("title", "")) if osrc else ""
            for x in o.get("marks") or []:
                place = re.split(r",| struck| airport| airfield| held| besieged| zone", x.get("label", ""))[0].strip()
                level, basis = ev_point_check(place, *(list(x.get("at") or []) + [None, None])[:2], idx, fold)
                if len(span) == 2 and x.get("date") and not (span[0] <= x["date"] <= span[1]):
                    level, basis = "UNSUPPORTED", f"dated {x['date']}, outside the opening's week ({span[0]} to {span[1]})"
                facts.append({"subject": f"{tid} · opening · {x.get('label', '')}", "measure": x.get("kind", "mark"), "value": x.get("at"),
                              "unit": "lat, lon", "as_of": x.get("date", ""), "checked": set_on, "source_id": osid,
                              "quote": o.get("frame", ""), "level": level, "basis": basis + "; position approximate"})
            for mv in o.get("moves") or []:
                pts = [mv.get("from")] + list(mv.get("via") or []) + [mv.get("to")]
                bad = [p_ for p_ in pts if ev_point_check("", *(list(p_ or []) + [None, None])[:2], idx, fold)[0] == "UNSUPPORTED"]
                facts.append({"subject": f"{tid} · opening · {mv.get('label', '')}", "measure": "axis", "value": pts, "unit": "lat, lon",
                              "as_of": mv.get("date", ""), "checked": set_on, "source_id": osid, "quote": o.get("frame", ""),
                              "level": "UNSUPPORTED" if bad else "QUALIFIED",
                              "basis": "a point is not on Earth" if bad else "as the published accounts give it; positions approximate"})
    return ev_record_facts("history.json", facts)


def ev_register_costs():
    """costs.json as recorded facts, in one year's dollars: each item's price as given and as converted (by which
    series and factor), each troop cost and published damage figure. An estimate must carry its basis (the note
    saying where the price comes from) or it is UNSUPPORTED (class 6); a price not adjusted says why. The price
    indexes are registered as sources."""
    from piquet.balance import costs_file, deflators_file  # imported when called: defined later
    D = deflators_file()
    for sid, s_ in (D.get("series") or {}).items():
        ev_add_source("deflator:" + sid, s_.get("publisher", ""), f"{s_.get('title', '')}; {s_.get('where', '')}".strip("; "), s_.get("url", ""), "official",
                      recipe="deflators", refresh_days=365, notes=f"archived copy of {s_['archived']}, sha256 {s_.get('sha256', '')[:16]}" if s_.get("archive") else "")
    c = costs_file()
    base = c.get("dollars")
    facts = []
    for x in c.get("items") or []:
        given = x.get("low_given") if x.get("low_given") == x.get("high_given") else [x.get("low_given"), x.get("high_given")]
        if x.get("basis") == "official":
            level, basis = "QUALIFIED", "a government document's price"
        elif (x.get("note") or "").strip():
            level, basis = "QUALIFIED", "an estimate, its basis given"
        else:
            level, basis = "UNSUPPORTED", "an estimate with no basis given"
        if not x.get("sources"):
            level, basis = "UNSUPPORTED", "no source"
        adj = f"; {x['year']} price in {base} dollars (x{x['factor']}, {x['deflator']})" if x.get("deflator") else f"; {x.get('adjust_note') or 'not adjusted'}"
        src = (x.get("sources") or [{}])[0]
        facts.append({"subject": f"{x.get('name', x.get('id'))}", "measure": "price", "value": [x.get("low"), x.get("high")], "unit": f"US$ m, {base} dollars",
                      "as_of": str(x.get("year", "")), "checked": c.get("checked", ""),
                      "scope": {"given": given, "year": x.get("year"), "factor": x.get("factor"), "deflator": x.get("deflator"), "role": x.get("role")},
                      "source_id": ev_source_id(src.get("url", ""), src.get("name", ""), x.get("name", ""), kind="official" if x.get("basis") == "official" else "press"),
                      "locator": src.get("url", ""), "quote": x.get("note", ""), "method": "estimate" if x.get("basis") != "official" else "edit",
                      "level": level, "basis": basis + adj})
    tc = c.get("troop_cost") or {}
    if tc.get("low"):
        src = (tc.get("sources") or [{}])[0]
        facts.append({"subject": "Keeping a U.S. troop a year", "measure": "price", "value": [tc["low"], tc["high"]], "unit": f"US$ m, {base} dollars",
                      "as_of": f"FY{tc.get('low_year')}, FY{tc.get('high_year')}", "checked": c.get("checked", ""),
                      "source_id": ev_source_id(src.get("url", ""), src.get("name", ""), "troop cost"), "locator": src.get("url", ""), "quote": tc.get("note", ""),
                      "level": "QUALIFIED" if tc.get("sources") else "UNSUPPORTED",
                      "basis": f"CRS figures (official); given {tc.get('low_given')} and {tc.get('high_given')}, in {base} dollars (x{tc.get('factor')})"})
    for d_ in c.get("damage") or []:
        src = (d_.get("sources") or [{}])[0]
        level, b_ = ev_number_check(round((d_.get("usd_given") or 0) * 1_000_000) or None, " ".join(filter(None, [d_.get("note"), src.get("name")])))
        facts.append({"subject": f"{d_.get('what', '')}, {d_.get('side', '')}", "measure": "damage", "value": d_.get("usd"), "unit": f"US$ m, {base} dollars",
                      "as_of": str(d_.get("year") or ""), "checked": c.get("checked", ""),
                      "source_id": ev_source_id(src.get("url", ""), src.get("name", ""), d_.get("what", "")), "locator": src.get("url", ""),
                      "quote": d_.get("note", ""), "level": "QUALIFIED" if d_.get("sources") else "UNSUPPORTED",
                      "basis": f"{d_.get('by', '')} ({d_.get('basis', '')}); {d_.get('usd_given')} in {d_.get('year')} dollars, x{d_.get('factor')} CPI-U"})
    return ev_record_facts("costs.json", facts)


def ev_facts(collection=None):
    """The recorded facts still in their files, for the Tests page: unsupported and stale ones first."""
    q = "SELECT f.collection, f.subject, f.measure, f.value, f.as_of, f.period, f.status, f.level, f.basis, f.quote, f.locator, " \
        "s.publisher, s.title, s.url FROM ev_fact f LEFT JOIN ev_source s ON s.id=f.source_id WHERE f.op='' AND f.status!='RETIRED'"
    args = ()
    if collection:
        q, args = q + " AND f.collection=?", (collection,)
    rank = {"UNSUPPORTED": 0, "QUALIFIED": 2, "VERIFIED": 3}
    out = [{"collection": r[0], "subject": r[1], "measure": r[2], "value": json.loads(r[3]) if r[3] else None, "as_of": r[4],
            "checked": r[5], "status": r[6], "level": r[7], "basis": r[8], "quote": r[9], "locator": r[10], "publisher": r[11] or "",
            "title": r[12] or "", "url": r[13] or ""} for r in ev_db().execute(q, args)]
    out.sort(key=lambda x: (rank.get(x["level"], 1) - (x["status"] == "STALE"), x["collection"], x["subject"]))
    return out


def ev_check():
    """At start: register the collections, index the kept copies, and rebuild every layered view whose shipped file
    changed since it was built (an update came in), so new shipped figures show and conflicts are listed."""
    try:
        ev_register()
        ev_index_snapshots()
        ev_register_outlets()
        ev_register_deployments()
        ev_register_forces()
        ev_register_holdings()
        ev_register_deliveries()
        ev_register_purl()
        ev_register_groups()
        ev_register_agencies()
        ev_register_presence()
        ev_register_conflicts()
        ev_register_history()
        ev_register_costs()
        from piquet.profiles import dep_keep_official  # imported when called: defined later
        dep_keep_official()
        for f, m in EV_COLLECTIONS.items():
            if m.get("derive"):
                continue
            r = ev_db().execute("SELECT seed_sha256 FROM ev_view WHERE collection=?", (f,)).fetchone()
            try:
                _, sha = shipped_doc(f)
            except (OSError, ValueError):
                continue
            if (r and r[0] != sha) or (not r and ev_layers(f)) or (r and not os.path.exists(os.path.join(views_dir(), f))):
                ev_build(f, by="update")
    except Exception as e:
        log(f"evidence store check: {e}")


# What this file adds, for `from piquet.evidence import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
