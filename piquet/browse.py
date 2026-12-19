"""The browser's catalog: every kind of thing a reader opens, assesses or places, listed the same way, so one browser
window (web/js/browse.js) shows them all by date and by their own filters.

Each item: {id, title, sub, ts, tags: {filter: value}, thumb (a picture to show, or ""), preview (a page to show, or
""), data (what the page needs to use it)}. Lists are read from what Piquet keeps; nothing is downloaded.

Part of intel.py's program: imported by it, after the PROSE Editor."""
import json, os, re, time
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

BROWSE_MAX = 2000
BROWSE_KINDS = {"prose": "PROSE issues", "editions": "PROSE editions", "briefs": "Briefs", "handoffs": "Handoffs", "reports": "Reports",
                "spreads": "Spreads", "maps": "Maps", "graphics": "Graphics", "pictures": "Pictures"}
# What a reader must be allowed to open to browse each kind: the route that lists it elsewhere.
BR_ROUTE = {"prose": "/api/prose/builds", "editions": "/api/encyclopedia", "briefs": "/api/briefs", "handoffs": "/api/handoffs", "reports": "/api/reports",
            "spreads": "/api/writer/get", "maps": "/api/maps",
            "graphics": "/api/graphics", "pictures": "/api/pic"}
BR_BRIEF_KIND = {"AM": "Pre-brief", "MD": "Mid-day brief", "PM": "Post-brief", "CUR": "Current brief"}


def _q(v):
    from urllib.parse import quote
    return quote(str(v or ""), safe="")


def br_prose():
    from piquet.proseissue import builds_list  # imported when called: defined in a sibling module
    out = []
    for b in builds_list(BROWSE_MAX):
        score = b.get("score")
        rev = b.get("rev") or 1
        out.append({"id": b["id"], "title": "PROSE issue" + (f", rev. {rev}" if rev > 1 else ""),
                    "sub": " · ".join(x for x in (b.get("status") or "", f"PIQB {float(score):.2f}" if score is not None else "unscored",
                                                  f"{b.get('pages') or 0} pages" if b.get("pages") else "") if x),
                    "ts": b.get("at") or 0, "tags": {"Status": b.get("status") or "", "Editor": (b.get("editor") or {}).get("name", "")},
                    "thumb": f"/api/prose/page?id={_q(b['id'])}&no=1", "preview": f"/api/prose/page?id={_q(b['id'])}&no=1",
                    "data": {"status": b.get("status"), "score": score, "rev": b.get("rev") or 1}})
    return out


def br_editions():
    from piquet.encyclopedia import enc_list  # imported when called
    from piquet.encscopes import sc_owners  # imported when called
    from piquet.warroom import theaters_all  # imported when called
    owners = [(t["id"], t.get("name") or t["id"], "Theater") for t in theaters_all()]
    try:
        owners += [(o[0], o[1], o[2].title()) for o in sc_owners()]
    except Exception:
        pass
    out = []
    for oid, name, kind in owners:
        for e in enc_list(oid):
            out.append({"id": f"{oid}|{e['id']}", "title": f"{name}: {e.get('label') or e['id']}", "sub": f"{e.get('on') or 0} pages · {e.get('kind') or ''}",
                        "ts": e.get("end") or e.get("at") or 0, "tags": {"Kind": kind, "Of": name, "Span": (e.get("kind") or "").title()},
                        "thumb": "", "preview": "", "data": {"owner": oid, "eid": e["id"]}})
    return out


def br_briefs():
    out = []
    for bid, kind, created in db().execute("SELECT id, kind, created FROM briefs ORDER BY created DESC LIMIT ?", (BROWSE_MAX,)):
        out.append({"id": bid, "title": f"{BR_BRIEF_KIND.get(kind, 'Brief')} {bid}", "sub": BR_BRIEF_KIND.get(kind, "Brief"), "ts": created or 0,
                    "tags": {"Kind": BR_BRIEF_KIND.get(kind, "Brief")}, "thumb": "", "preview": "", "data": {"kind": kind}})
    return out


def br_reports():
    out = []
    for rid, title, created in db().execute("SELECT id, title, created FROM reports ORDER BY created DESC LIMIT ?", (BROWSE_MAX,)):
        out.append({"id": rid, "title": title or rid, "sub": "Report", "ts": created or 0, "tags": {"Kind": "Report"}, "thumb": "", "preview": "", "data": {}})
    try:
        from piquet.profiles import rep_list  # imported when called
        for r in rep_list():
            out.append({"id": "p:" + str(r.get("id")), "title": r.get("title") or "Report", "sub": r.get("owner_name") or "Profile report",
                        "ts": r.get("created") or 0, "tags": {"Kind": "Profile report"}, "thumb": "", "preview": "",
                        "data": {"rid": r.get("id"), "owner": r.get("owner") or "", "form": r.get("form") or ""}})
    except Exception:
        pass
    return out


def br_handoffs():
    out = []
    for hid, kind, start, created, title in db().execute("SELECT id, kind, start, created, json_extract(data, '$.title') FROM handoffs ORDER BY start DESC LIMIT ?", (BROWSE_MAX,)):
        k = "Weekly" if kind == "week" else "Monthly"
        out.append({"id": hid, "title": title or f"Handoff {hid}", "sub": f"{k} handoff", "ts": created or start or 0, "tags": {"Kind": k},
                    "thumb": "", "preview": "", "data": {"kind": kind}})
    return out


def br_spreads():
    """Spreads written on a lead story (the writer's drafts)."""
    out = []
    for rid, owner, created, title, upd, name in db().execute(
            "SELECT id, owner, created, json_extract(data, '$.title'), json_extract(data, '$.updated'), json_extract(data, '$.name') FROM reports_p "
            "WHERE json_extract(data, '$.form') = 'own' ORDER BY created DESC LIMIT ?", (BROWSE_MAX,)):
        out.append({"id": rid, "title": title or "Spread", "sub": name or "Spread", "ts": upd or created or 0, "tags": {"Kind": "Spread"},
                    "thumb": "", "preview": "", "data": {"owner": owner or ""}})
    return out


def br_maps():
    from piquet.mapstudio import maps_list  # imported when called
    return [{"id": m["id"], "title": m.get("title") or "Map", "sub": f"{m.get('n') or 0} marks · {m.get('paper') or ''}", "ts": m.get("updated") or 0,
             "tags": {"Base": m.get("base") or "", "Paper": m.get("paper") or ""}, "thumb": f"/api/maps/thumb?id={_q(m['id'])}" if m.get("thumb") else "",
             "preview": "", "data": {}} for m in maps_list()["maps"]]


def br_graphics():
    from piquet.graphics import gfx_list  # imported when called
    return [{"id": x["id"], "title": x.get("title") or "Graphic", "sub": f"{x.get('size') or ''} · {x.get('theme') or ''}", "ts": x.get("updated") or 0,
             "tags": {"Size": x.get("size") or "", "Theme": x.get("theme") or ""}, "thumb": "", "preview": "", "data": {}} for x in gfx_list()["graphics"]]


def br_pictures():
    """Pictures of the stories Piquet holds now (Flash and Immediate, the levels that carry one), each from its outlet:
    only those already on disk show (the browser drops one that is not)."""
    from piquet.reports import PICTURE, IMG_LEVELS  # imported when called
    out = []
    for r in list((PICTURE.get("index") or {}).values()) + list((PICTURE.get("pindex") or {}).values()):
        if r.get("level") not in IMG_LEVELS:
            continue
        src = host_of(r.get("headline_url") or "")
        out.append({"id": r["id"], "title": r.get("headline") or "Story", "sub": f"{src} · {r.get('level', '').title()}", "ts": r.get("first_seen") or r.get("ts") or 0,
                    "tags": {"Level": (r.get("level") or "").title(), "Outlet": src, "Country": ", ".join((r.get("countries") or [])[:2])},
                    "thumb": f"/api/pic?held=1&id={_q(r['id'])}", "preview": f"/api/pic?held=1&id={_q(r['id'])}",
                    "data": {"u": r.get("headline_url") or "", "credit": src}})
    return out[:BROWSE_MAX]


BR_FNS = {"prose": br_prose, "editions": br_editions, "briefs": br_briefs, "handoffs": br_handoffs, "reports": br_reports, "spreads": br_spreads,
          "maps": br_maps, "graphics": br_graphics, "pictures": br_pictures}


def browse_catalog(kind):
    """{kind, title, items} for one kind, newest first; LookupError for a kind it does not know."""
    fn = BR_FNS.get(kind)
    if not fn:
        raise LookupError("Nothing of that kind to browse.")
    items = sorted(fn(), key=lambda x: -(x.get("ts") or 0))[:BROWSE_MAX]
    return {"kind": kind, "title": BROWSE_KINDS[kind], "items": items, "at": time.time()}


def studio_start():
    """What the Studio's start screen shows beside each mode: what there is to work with now. Counts only, read
    from what Piquet keeps."""
    one = lambda sql, *a: (db().execute(sql, a).fetchone() or [0])[0] or 0
    out = {"stories": one("SELECT COUNT(*) FROM articles WHERE published >= ?", time.time() - 86400),
           "handoffs": one("SELECT COUNT(*) FROM handoffs"), "briefs": one("SELECT COUNT(*) FROM briefs"),
           "spreads": one("SELECT COUNT(*) FROM reports_p WHERE json_extract(data, '$.form') = 'own'"),
           "maps": 0, "graphics": 0, "dossiers": 0, "pubs": 0, "prose": None, "theaters": []}
    for key, fn in (("maps", lambda: len(__import__("piquet.mapstudio", fromlist=["x"]).maps_list()["maps"])),
                    ("graphics", lambda: len(__import__("piquet.graphics", fromlist=["x"]).gfx_list()["graphics"])),
                    ("dossiers", lambda: len([d for d in __import__("piquet.notify", fromlist=["x"]).dossiers() if d.get("active")])),
                    ("pubs", lambda: len(__import__("piquet.editions", fromlist=["x"]).pubs()))):
        try:
            out[key] = fn()
        except Exception:
            pass
    try:
        from piquet.proseissue import builds_list  # imported when called
        b = (builds_list(1) or [None])[0]
        if b:
            out["prose"] = {"id": b["id"], "status": b.get("status") or "", "score": b.get("score")}
    except Exception:
        pass
    try:
        from piquet.warroom import theaters_all  # imported when called
        out["theaters"] = [{"id": t["id"], "name": t.get("name") or t["id"]} for t in theaters_all() if not t.get("retired")]
    except Exception:
        pass
    return out


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
