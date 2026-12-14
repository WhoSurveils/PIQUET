"""Displays: every screen showing the Display, each with its own program, run from the Display tab.

A display is a device locked to the Display (a kiosk link among them), the computer running Piquet, or any device
that opened the Display in the last week. Each has a program: what it shows in turn (the newest brief, or a brief
kept as it is, a PROSE issue's pages, an infographic or graphic, a map, a widget view, the Stack Watch board, a
report, an event), how long a slide stays, the headline crawl (on or off, its speed, its levels), which parts of a
brief it shows, how a page fits the screen, and a takeover: one item sent with Show now, on screen until cleared.
Owners change programs from the Display tab and send to them from the pages that have Send to Display; a screen
asks every few seconds whether its program changed.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import json, re, secrets, threading, time
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# ================================================================ display programs
DISP_KINDS = {"brief": "Brief", "prose": "PROSE pages", "gfx": "Infographic", "graphic": "Graphic", "map": "Map", "view": "Widget view",
              "stack": "Stack Watch", "report": "Report", "event": "Event"}
DISP_SECTIONS = {"cover": "Cover", "stories": "Top stories", "cip": "S2 CIP map", "war": "War Room", "dates": "Dates ahead",
                 "danger": "Danger near you", "stack": "Stack Watch"}
DISP_LEVELS = ("FLASH", "IMMEDIATE", "PRIORITY")
DISP_FITS = ("fit", "fill", "zoom")
DISP_DEF = {"secs": 20, "crawl": {"on": True, "secs": 24, "levels": list(DISP_LEVELS)}, "sections": {k: True for k in DISP_SECTIONS},
            "fit": "fit", "rotation": [{"id": "brief", "kind": "brief", "ref": "", "title": "The newest brief", "secs": 0}], "takeover": None}
DISP_ROT_MAX, DISP_PAGES_MAX, DISP_SEEN_DAYS = 30, 400, 7
DISP_LOCK = threading.Lock()


def disp_all():
    return kv_get("display_programs") or {}


def disp_program(dev):
    """A display's program: its own, else the one every display starts from ("default")."""
    P = disp_all()
    p = P.get(dev) or P.get("default") or {}
    out = json.loads(json.dumps(DISP_DEF))
    for k in ("secs", "fit", "rotation", "takeover"):
        if k in p:
            out[k] = p[k]
    out["crawl"].update(p.get("crawl") or {})
    out["sections"].update(p.get("sections") or {})
    out["v"] = p.get("v", 0)
    out["own"] = dev in P
    return out


def disp_version(dev):
    P = disp_all()
    return (P.get(dev) or P.get("default") or {}).get("v", 0)


def _num(v, lo, hi, d):
    try:
        return max(lo, min(hi, int(float(v))))
    except (TypeError, ValueError):
        return d


def disp_item_clean(x):
    x = x if isinstance(x, dict) else {}
    kind = x.get("kind") if x.get("kind") in DISP_KINDS else None
    if not kind:
        raise ValueError("Send a brief, PROSE pages, a graphic, a map, a widget view, Stack Watch, a report or an event.")
    ref = re.sub(r"[^\w:.~\-]", "", str(x.get("ref") or ""))[:120]
    if kind not in ("brief", "stack") and kind != "prose" and not ref:
        raise ValueError("Say which one to send.")
    pages = [re.sub(r"[^\w:.~\-]", "", str(p))[:120] for p in (x.get("pages") or [])][:DISP_PAGES_MAX] if kind == "prose" else []
    if kind == "prose" and not pages:
        raise ValueError("Pick the PROSE pages to send.")
    return {"id": str(x.get("id") or "") or "d" + secrets.token_hex(4), "kind": kind, "ref": ref, "pages": pages,
            "title": clean(str(x.get("title") or DISP_KINDS[kind]))[:120], "secs": _num(x.get("secs"), 0, 600, 0)}


def disp_save(dev, b):
    """Change a display's program (or "default"): any of secs, crawl, sections, fit, rotation, takeover."""
    dev = str(dev or "")
    if dev != "default" and dev not in disp_ids():
        raise LookupError("No such display.")
    with DISP_LOCK:
        P = disp_all()
        cur = disp_program(dev)
        cur.pop("own", None)
        if "secs" in b:
            cur["secs"] = _num(b["secs"], 5, 600, 20)
        if isinstance(b.get("crawl"), dict):
            c = b["crawl"]
            if "on" in c:
                cur["crawl"]["on"] = bool(c["on"])
            if "secs" in c:
                cur["crawl"]["secs"] = _num(c["secs"], 6, 120, 24)
            if "levels" in c:
                cur["crawl"]["levels"] = [x for x in DISP_LEVELS if x in (c.get("levels") or [])] or ["FLASH"]
        if isinstance(b.get("sections"), dict):
            for k, v in b["sections"].items():
                if k in DISP_SECTIONS:
                    cur["sections"][k] = bool(v)
        if b.get("fit") in DISP_FITS:
            cur["fit"] = b["fit"]
        if isinstance(b.get("rotation"), list):
            rot = [disp_item_clean(x) for x in b["rotation"][:DISP_ROT_MAX]]
            if not rot:
                raise ValueError("Keep at least one thing in the rotation.")
            cur["rotation"] = rot
        if "takeover" in b:
            cur["takeover"] = dict(disp_item_clean(b["takeover"]), at=time.time()) if b["takeover"] else None
        if b.get("reset"):
            P.pop(dev, None)
            kv_set("display_programs", P)
            return disp_program(dev)
        cur["v"] = int(time.time() * 1000) % 2_000_000_000
        P[dev] = cur
        kv_set("display_programs", P)
    return disp_program(dev)


def disp_send(devs, item, how="now"):
    """Send to Display: Show now (a takeover, until cleared) or Add to rotation, on each display picked."""
    it = disp_item_clean(item)
    ids = set(disp_ids())
    devs = [d for d in devs if d in ids]
    if not devs:
        raise ValueError("Pick a display.")
    for d in devs:
        if how == "now":
            disp_save(d, {"takeover": it})
        else:
            p = disp_program(d)
            rot = [x for x in p["rotation"] if not (x["kind"] == it["kind"] and x["ref"] == it["ref"] and x["pages"] == it["pages"])]
            if len(rot) >= DISP_ROT_MAX:
                raise ValueError(f"Up to {DISP_ROT_MAX} things in a rotation. Remove one first.")
            disp_save(d, {"rotation": rot + [it]})
    record("system", "display", "ok", f"{'Shown now' if how == 'now' else 'Added to the rotation'} on {len(devs)} display{'s' * (len(devs) != 1)}: {it['title']}")
    return {"ok": True, "displays": devs}


# ---- which screens are displays
def disp_seen(dev):
    """A device that opened the Display is one of the displays for a week."""
    if not dev:
        return
    s = kv_get("display_seen") or {}
    if time.time() - (s.get(dev) or 0) > 60:
        s[dev] = time.time()
        kv_set("display_seen", {k: v for k, v in s.items() if time.time() - v < DISP_SEEN_DAYS * 86400})


def disp_ids():
    from piquet.access import devices
    D = devices()
    seen = kv_get("display_seen") or {}
    out = ["host"]
    for k, v in D.items():
        if k == "host" or v.get("blocked"):
            continue
        if v.get("lock") == "briefshow" or (k in seen and time.time() - seen[k] < DISP_SEEN_DAYS * 86400):
            out.append(k)
    return out


def displays_view():
    """The Display tab's dashboard: every display with its program, screen and when it was last seen."""
    from piquet.access import devices, device_label, screen_of, kiosk_for_device, SCREEN_KINDS
    D, seen = devices(), kv_get("display_seen") or {}
    rows = []
    for k in disp_ids():
        v = D.get(k) or {}
        p = disp_program(k)
        last = seen.get(k) or v.get("last")
        kio = kiosk_for_device(k) if k != "host" else None
        rows.append({"id": k, "name": "This computer" if k == "host" else device_label(k), "kind": "kiosk" if kio else v.get("kind") or ("host" if k == "host" else "device"),
                     "locked": v.get("lock") == "briefshow", "last": last, "online": bool(last and time.time() - last < 180),
                     "screen": screen_of(k), "program": p, "showing": (p["takeover"] or {}).get("title") or ", ".join(x["title"] for x in p["rotation"][:3])})
    others = [{"id": k, "name": device_label(k)} for k, v in D.items() if k not in disp_ids() and k != "host" and not v.get("blocked") and v.get("kind") != "kiosk"]
    return {"displays": rows, "default": disp_program("default"), "kinds": DISP_KINDS, "sections": DISP_SECTIONS, "fits": list(DISP_FITS),
            "levels": list(DISP_LEVELS), "devices": others, "screen_kinds": [{"id": k, "name": n, "w": w, "h": h} for k, (n, w, h) in SCREEN_KINDS.items()]}


def disp_pages(dev):
    """The pages a display device reads from beside the Display itself: what its widget views need."""
    from piquet.access import view_pages
    p = disp_program(dev)
    out = set()
    for x in p["rotation"] + ([p["takeover"]] if p["takeover"] else []):
        if x["kind"] == "view":
            out |= set(view_pages(x["ref"]))
    return sorted(out)


# ---- what an item shows
def disp_item_find(iid):
    for dev, p in list(disp_all().items()):
        for x in (p.get("rotation") or []) + ([p["takeover"]] if p.get("takeover") else []):
            if x and x.get("id") == iid:
                return x
    return None


def disp_item_content(iid, page=0):
    """One item's slides as the screen draws them: {kind: svg|img|html|event|view|brief|stack, ...}."""
    x = disp_item_find(iid)
    if not x:
        raise LookupError("That is no longer on any display.")
    k, ref = x["kind"], x["ref"]
    if k == "prose":
        from piquet.encpages import lib_page_svg
        pages = x["pages"]
        i = max(0, min(len(pages) - 1, int(page or 0)))
        return {"kind": "svg", "svg": lib_page_svg(pages[i]), "page": i, "pages": len(pages)}
    if k == "gfx":
        from piquet.gfxpush import gp_svg
        return {"kind": "svg", "svg": gp_svg(ref)}
    if k == "graphic":
        from piquet.graphics import gfx_get, gfx_svg
        return {"kind": "svg", "svg": gfx_svg(gfx_get(ref))}
    if k == "map":
        if re.match(r"^[wc]:", ref):
            from piquet.warroom import theater_map
            m = theater_map(ref, "all", None, None)
            return {"kind": "svg", "svg": m.get("svg") or ""}
        return {"kind": "img", "src": f"/api/display/item?i={iid}&img=1"}
    if k == "report":
        from piquet.profiles import rep_file
        code, body, _ = rep_file(ref, "html")
        if code != 200:
            raise LookupError((body or {}).get("error") if isinstance(body, dict) else "That report is gone.")
        return {"kind": "html", "html": body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else str(body)}
    if k == "event":
        r = PICTURE.get("index", {}).get(ref) or PICTURE.get("pindex", {}).get(ref)
        if not r:
            raise LookupError("That event has aged out of the window.")
        from piquet.briefs import display_line
        return {"kind": "event", "level": r.get("level"), "headline": r.get("headline"), "line": display_line(r), "outlets": r.get("n_sources") or 0,
                "source": r.get("headline_source") or ""}
    if k == "view":
        from piquet.access import view_get
        return {"kind": "view", "view": view_get(ref)}
    if k == "brief":
        if not ref:
            return {"kind": "brief"}
        from piquet.briefs import display_brief
        r = db().execute("SELECT data FROM briefs WHERE id=?", (ref,)).fetchone()
        if not r:
            raise LookupError("That brief is gone.")
        return {"kind": "brief", "brief": display_brief(json.loads(r[0]))}
    if k == "stack":
        from piquet.stack import sw_widget
        return {"kind": "stack", "stack": sw_widget()}
    raise LookupError("Unknown item.")


def disp_item_img(iid):
    x = disp_item_find(iid)
    if not x or x["kind"] != "map":
        raise LookupError("No picture.")
    from piquet.mapstudio import map_thumb_file
    return map_thumb_file(x["ref"])


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
