"""Symbols & Icons: what the Studio's panel offers in every mode. Piquet's own drawings (silhouettes and the book's
pictograms), the sides' colours and the countries a force can fly, and My icons: the reader's own imported icons,
kept on Piquet and shared by every mode. Lucide's and Tabler's drawings are served as files (web/vendor/icons).

An imported SVG keeps only plain drawing elements and attributes (prosesym.ms_clean), so it can be recoloured and
placed like any symbol. A PNG, JPEG or WebP arrives already scaled to 256 px by the browser and is kept as it is.

Part of intel.py's program: imported by it, after the browser's catalog."""
import base64, json, os, re, secrets, threading, time
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.prosesym import ms_clean, sil_catalog

_SHARED = set(globals())

ICONS_DIR = os.path.join(DATA, "icons")
ICON_MAX = 120
ICON_PIC_MAX = 400_000
ICON_PIC = re.compile(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)")
_ICON_LOCK = threading.Lock()


def _icons_path():
    return os.path.join(ICONS_DIR, "index.json")


def _icons_read():
    try:
        with open(_icons_path(), encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _icons_write(rows):
    os.makedirs(ICONS_DIR, exist_ok=True)
    tmp = _icons_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    os.replace(tmp, _icons_path())


def _words(v, n):
    return re.sub(r"\s+", " ", re.sub(r"[^\w ,'()/-]", " ", str(v or ""))).strip()[:n]


def icons_list():
    """My icons, newest first: [{id, name, tags, kind: svg|pic, svg (a checked drawing, viewBox kept) or src}]."""
    out = []
    for r in _icons_read():
        x = {k: r.get(k) for k in ("id", "name", "tags", "kind", "at", "mono")}
        if r.get("kind") == "svg":
            x["svg"] = r.get("svg") or ""
        else:
            x["src"] = f"/api/icons/file?id={r['id']}"
        out.append(x)
    return sorted(out, key=lambda x: -(x.get("at") or 0))


def icon_add(b):
    """One imported icon: {name, tags, svg} or {name, tags, src: a data: PNG/JPEG/WebP}. ValueError when it is not
    a plain drawing or a picture, or the shelf is full."""
    name = _words(b.get("name"), 60) or "Icon"
    tags = _words(b.get("tags"), 200)
    with _ICON_LOCK:
        rows = _icons_read()
        if len(rows) >= ICON_MAX:
            raise ValueError(f"My icons holds {ICON_MAX}. Delete one to add another.")
        iid = "my" + secrets.token_hex(5)
        row = {"id": iid, "name": name, "tags": tags, "at": time.time()}
        if b.get("svg"):
            body, (x0, y0, vw, vh) = ms_clean(b["svg"])
            fills = set(re.findall(r'(?:fill|stroke)="([^"]+)"', body)) - {"none"}
            row.update(kind="svg", mono=len(fills) <= 1,
                       svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:g} {y0:g} {vw:g} {vh:g}">{body}</svg>')
        else:
            m = ICON_PIC.fullmatch(str(b.get("src") or ""))
            if not m or len(m.group(2)) > ICON_PIC_MAX * 4 // 3 + 4:
                raise ValueError("An icon is an SVG, or a PNG, JPEG or WebP picture under 400 kB.")
            os.makedirs(ICONS_DIR, exist_ok=True)
            with open(os.path.join(ICONS_DIR, f"{iid}.{m.group(1)}"), "wb") as f:
                f.write(base64.b64decode(m.group(2)))
            row.update(kind="pic", ext=m.group(1))
        rows.append(row)
        _icons_write(rows)
    return {"id": iid, "icons": icons_list()}


def icon_delete(iid):
    with _ICON_LOCK:
        rows = _icons_read()
        gone = [r for r in rows if r.get("id") == iid]
        if not gone:
            raise LookupError("No such icon.")
        _icons_write([r for r in rows if r.get("id") != iid])
    if gone[0].get("kind") == "pic":
        try:
            os.remove(os.path.join(ICONS_DIR, f"{iid}.{gone[0].get('ext')}"))
        except OSError:
            pass
    return {"icons": icons_list()}


def icon_file(iid):
    """(bytes, content type) of an imported picture icon; LookupError when there is none."""
    r = next((r for r in _icons_read() if r.get("id") == iid and r.get("kind") == "pic"), None)
    if not r or not re.fullmatch(r"my[0-9a-f]{10}", iid):
        raise LookupError("No such icon.")
    with open(os.path.join(ICONS_DIR, f"{iid}.{r['ext']}"), "rb") as f:
        return f.read(), "image/" + r["ext"]


def symbols_catalog():
    """Everything the panel draws from Piquet: the silhouettes, the book's pictograms, the sides' colours for the
    forces mark, the countries (name and flag code) and My icons."""
    from piquet.military import TROOP_FILL  # imported when called
    from piquet.warroom import FLAG_CC  # imported when called
    pict = []
    try:
        from piquet.prosestudio import PX_SYM_NAMES, _sym_path  # imported when called
        from piquet.graphics import GFX_PICTS  # imported when called
        from piquet.encpages import EP_EXTRA_PICTS  # imported when called
        pict = [{"id": k, "name": PX_SYM_NAMES.get(k, k), "d": _sym_path(k)} for k in list(GFX_PICTS) + list(EP_EXTRA_PICTS)]
    except Exception:
        pass
    return {"silhouettes": sil_catalog(), "pictograms": pict, "sides": TROOP_FILL,
            "countries": sorted(({"name": n, "cc": c} for n, c in FLAG_CC.items() if c), key=lambda x: x["name"]), "icons": icons_list()}


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
