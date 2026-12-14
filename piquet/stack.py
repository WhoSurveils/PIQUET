"""Stack Watch: the reader's own stack (each box they run, its OS, firmware, apps, containers and the
packages inside them) and every published vulnerability that touches it, tracked until the reader closes it.

The stack: hosts, each holding items (an OS, NAS firmware, an app, a container, a library, a device, a service).
An item names what it is for each source: a CPE vendor and product for NVD, an OSV ecosystem and package name, an
endoflife.date product. Its parts are the packages inside it (a host's OS packages, a container's libraries), from an
import (an SBOM, docker-compose.yml, a package list, a lockfile) or a host's check-in script. Piquet's own machine is
a host from the first run, its packages read where it runs.

Where findings come from: CISA's exploited list (read with the core crawl), NVD's records for each item's product,
OSV's records for each package (downloaded whole per ecosystem when it is small enough, the larger ones asked of
OSV's API), FIRST's exploit odds (EPSS), endoflife.date, and any advisory feed the reader gives an item. Matching
happens here, on this machine.

A finding is one vulnerability on one item or part: Exact (the version is inside the affected range), Likely (the
product matches, the version is not known), Component (a part inside the item). A version past the fix is not a
finding. Each takes a level (FLASH, IMMEDIATE, PRIORITY, ROUTINE) from exploitation, exploit odds, severity and the
item's exposure, and stays open until the reader closes it (patched, updated, mitigated, accepted risk, not affected,
discontinued) or a newer version closes it. One closed as mitigated, accepted or not affected opens again when it
gets worse: added to the exploited list, its odds past 0.5, or its item put on the internet.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py."""
# stdlib
import csv, functools, gzip, hashlib, io, json, math, os, re, secrets, shutil, threading, time, zipfile
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# ================================================================ Stack Watch: the stack
SW_DIR = os.path.join(DATA, "stack")
SW_KINDS = {"os": "OS", "firmware": "Firmware", "app": "App", "container": "Container", "library": "Library", "device": "Device", "service": "Service"}
SW_EXPOSURE = {"internet": "Internet", "lan": "LAN", "vpn": "VPN", "offline": "Offline"}
SW_LEVELS = ("FLASH", "IMMEDIATE", "PRIORITY", "ROUTINE")
SW_CLOSE = {"patched": "Patched", "updated": "Updated", "mitigated": "Mitigated", "accepted": "Accepted risk",
            "not_affected": "Not affected", "discontinued": "Discontinued"}
SW_RAISABLE = ("mitigated", "accepted", "not_affected")     # closes a worse finding opens again
SW_NOTE_NEEDED = ("mitigated", "accepted", "not_affected")
SW_CHECK_STEPS = {"looked": "Looked for signs of compromise", "rotated": "Rotated passwords and keys"}
SW_DEF = {"push": {"on": False, "levels": ["FLASH", "IMMEDIATE"], "dossiers": []}, "slide": "open", "every": 6,
          "bulk_mb": 100, "bulk_ok": False, "self": True}
SW_ITEMS_MAX, SW_PARTS_MAX, SW_HOSTS_MAX = 400, 6000, 40
SW_LOCK = threading.RLock()
UNKNOWN_VER = {"", "latest", "*", "-", "stable", "current", "unknown", "?"}

# Common home-lab software: what NVD and endoflife.date call each. The reader can change any of it per item.
SW_CATALOG = [
    {"name": "Synology DSM", "kind": "firmware", "cpe": "synology:diskstation_manager", "eol": "synology-dsm", "alias": ["dsm", "diskstation"]},
    {"name": "QNAP QTS", "kind": "firmware", "cpe": "qnap:qts", "alias": ["qts", "quts"]},
    {"name": "TrueNAS", "kind": "os", "cpe": "ixsystems:truenas", "eol": "truenas", "alias": ["truenas scale", "truenas core", "freenas"]},
    {"name": "Unraid", "kind": "os", "cpe": "unraid:unraid", "alias": ["unraid"]},
    {"name": "Proxmox VE", "kind": "os", "cpe": "proxmox:virtual_environment", "eol": "proxmox-ve", "alias": ["proxmox", "pve"],
     "feeds": ["https://forum.proxmox.com/forums/announcements.7/index.rss"]},
    {"name": "OPNsense", "kind": "firmware", "cpe": "opnsense:opnsense", "eol": "opnsense", "alias": [],
     "feeds": ["https://forum.opnsense.org/index.php?board=11.0;type=rss;action=.xml"]},
    {"name": "pfSense", "kind": "firmware", "cpe": "netgate:pfsense", "eol": "pfsense", "alias": ["pfsense plus", "pfsense ce"]},
    {"name": "OpenWrt", "kind": "firmware", "cpe": "openwrt:openwrt", "eol": "openwrt", "alias": []},
    {"name": "MikroTik RouterOS", "kind": "firmware", "cpe": "mikrotik:routeros", "alias": ["routeros"]},
    {"name": "UniFi Network Application", "kind": "app", "cpe": "ui:unifi_network_application", "alias": ["unifi", "unifi controller"]},
    {"name": "Home Assistant", "kind": "app", "cpe": "home-assistant:home-assistant", "alias": ["homeassistant", "hass"], "eco": "PyPI", "pkg": "homeassistant"},
    {"name": "Pi-hole", "kind": "app", "cpe": "pi-hole:pi-hole", "alias": ["pihole"]},
    {"name": "AdGuard Home", "kind": "app", "cpe": "adguard:adguardhome", "alias": ["adguardhome"]},
    {"name": "Plex Media Server", "kind": "app", "cpe": "plex:media_server", "alias": ["plex", "plexmediaserver", "pms-docker"]},
    {"name": "Jellyfin", "kind": "app", "cpe": "jellyfin:jellyfin", "alias": ["jellyfin server"]},
    {"name": "Emby Server", "kind": "app", "cpe": "emby:emby.releases", "alias": ["emby"]},
    {"name": "Nextcloud Server", "kind": "app", "cpe": "nextcloud:nextcloud_server", "eol": "nextcloud", "alias": ["nextcloud"]},
    {"name": "Immich", "kind": "app", "cpe": "immich:immich", "alias": ["immich-server"]},
    {"name": "Vaultwarden", "kind": "app", "cpe": "dani-garcia:vaultwarden", "alias": ["bitwarden_rs"]},
    {"name": "Paperless-ngx", "kind": "app", "cpe": "paperless-ngx:paperless-ngx", "alias": ["paperless"]},
    {"name": "Gitea", "kind": "app", "cpe": "gitea:gitea", "eol": "gitea", "alias": []},
    {"name": "Grafana", "kind": "app", "cpe": "grafana:grafana", "eol": "grafana", "alias": []},
    {"name": "Portainer", "kind": "app", "cpe": "portainer:portainer", "alias": ["portainer-ce"]},
    {"name": "Traefik", "kind": "app", "cpe": "traefik:traefik", "eol": "traefik", "alias": []},
    {"name": "nginx", "kind": "app", "cpe": "f5:nginx", "eol": "nginx", "alias": ["nginx proxy manager"]},
    {"name": "Caddy", "kind": "app", "cpe": "caddyserver:caddy", "alias": []},
    {"name": "Apache HTTP Server", "kind": "app", "cpe": "apache:http_server", "eol": "apache-http-server", "alias": ["httpd", "apache2"]},
    {"name": "Uptime Kuma", "kind": "app", "cpe": "uptime.kuma:uptime_kuma", "alias": ["uptime-kuma"]},
    {"name": "Mosquitto", "kind": "app", "cpe": "eclipse:mosquitto", "alias": ["eclipse-mosquitto"]},
    {"name": "Node-RED", "kind": "app", "cpe": "nodered:node-red", "alias": ["nodered"]},
    {"name": "Samba", "kind": "app", "cpe": "samba:samba", "alias": ["smb"]},
    {"name": "OpenSSH", "kind": "app", "cpe": "openbsd:openssh", "alias": ["ssh", "sshd"]},
    {"name": "Docker Engine", "kind": "app", "cpe": "docker:engine", "eol": "docker-engine", "alias": ["docker", "moby"]},
    {"name": "Tailscale", "kind": "app", "cpe": "tailscale:tailscale", "alias": []},
    {"name": "WireGuard", "kind": "app", "cpe": "wireguard:wireguard", "alias": ["wg-easy"]},
    {"name": "MinIO", "kind": "app", "cpe": "minio:minio", "alias": []},
    {"name": "PostgreSQL", "kind": "app", "cpe": "postgresql:postgresql", "eol": "postgresql", "alias": ["postgres"]},
    {"name": "MariaDB", "kind": "app", "cpe": "mariadb:mariadb", "eol": "mariadb", "alias": []},
    {"name": "Redis", "kind": "app", "cpe": "redis:redis", "eol": "redis", "alias": []},
    {"name": "Debian", "kind": "os", "cpe": "debian:debian_linux", "eol": "debian", "alias": ["raspberry pi os", "raspbian"]},
    {"name": "Ubuntu", "kind": "os", "cpe": "canonical:ubuntu_linux", "eol": "ubuntu", "alias": []},
    {"name": "Alpine Linux", "kind": "os", "cpe": "alpinelinux:alpine_linux", "eol": "alpine-linux", "alias": ["alpine"]},
    {"name": "Fedora", "kind": "os", "cpe": "fedoraproject:fedora", "eol": "fedora", "alias": []},
    {"name": "Windows 11", "kind": "os", "cpe": "microsoft:windows_11", "eol": "windows", "alias": ["windows"]},
    {"name": "macOS", "kind": "os", "cpe": "apple:macos", "eol": "macos", "alias": ["mac os"]},
    {"name": "Linux kernel", "kind": "os", "cpe": "linux:linux_kernel", "eol": "linux", "alias": ["kernel"]},
]


def sw_cfg():
    c = kv_get("stack_cfg") or {}
    out = {**SW_DEF, **{k: v for k, v in c.items() if k in SW_DEF}}
    out["push"] = {**SW_DEF["push"], **(c.get("push") or {})}
    return out


def sw_cfg_save(b):
    cur = sw_cfg()
    if isinstance(b.get("push"), dict):
        p = b["push"]
        if "on" in p:
            cur["push"]["on"] = bool(p["on"])
        if "levels" in p:
            cur["push"]["levels"] = [x for x in SW_LEVELS if x in (p.get("levels") or [])]
            if cur["push"]["on"] and not cur["push"]["levels"]:
                raise ValueError("Pick at least one level to push, or turn pushes off.")
        if "dossiers" in p:
            cur["push"]["dossiers"] = [str(x)[:40] for x in (p.get("dossiers") or [])][:20]
    if b.get("slide") in ("open", "always", "off"):
        cur["slide"] = b["slide"]
    if "every" in b:
        cur["every"] = max(1, min(24, as_int_(b["every"], 6)))
    if "bulk_mb" in b:
        cur["bulk_mb"] = max(0, min(2000, as_int_(b["bulk_mb"], 100)))
    if "bulk_ok" in b:
        cur["bulk_ok"] = bool(b["bulk_ok"])
    if "self" in b:
        cur["self"] = bool(b["self"])
    kv_set("stack_cfg", cur)
    return cur


def as_int_(v, d):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


def sw_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS sw_items(id TEXT PRIMARY KEY, host TEXT, data TEXT, upd REAL);
    CREATE TABLE IF NOT EXISTS sw_findings(id TEXT PRIMARY KEY, item TEXT, grp TEXT, state TEXT, level TEXT, data TEXT,
                                           opened REAL, closed REAL, upd REAL);
    CREATE INDEX IF NOT EXISTS ix_swf_state ON sw_findings(state);
    CREATE TABLE IF NOT EXISTS sw_vulns(id TEXT PRIMARY KEY, src TEXT, modified TEXT, data TEXT);
    CREATE TABLE IF NOT EXISTS sw_vidx(key TEXT, id TEXT, PRIMARY KEY(key, id));
    CREATE TABLE IF NOT EXISTS sw_osvall(id TEXT PRIMARY KEY, eco TEXT, pkgs TEXT, modified TEXT);
    CREATE TABLE IF NOT EXISTS sw_epss(cve TEXT PRIMARY KEY, score REAL, pct REAL);
    """)
    return c


# ---- hosts (kept in kv: a few dozen at most)
def sw_hosts():
    return kv_get("stack_hosts") or []


def sw_host_save(b):
    with SW_LOCK:
        hs = sw_hosts()
        hid = str(b.get("id") or "")
        name = clean(str(b.get("name") or ""))[:40]
        if not name:
            raise ValueError("Give the host a name.")
        cur = next((h for h in hs if h["id"] == hid), None)
        if cur is None:
            if len(hs) >= SW_HOSTS_MAX:
                raise ValueError(f"Up to {SW_HOSTS_MAX} hosts.")
            cur = {"id": "h" + secrets.token_hex(4), "token": secrets.token_urlsafe(24), "added": time.time()}
            hs.append(cur)
        cur["name"] = name
        if b.get("exposure") in SW_EXPOSURE:
            cur["exposure"] = b["exposure"]
        kv_set("stack_hosts", hs)
        return cur


def sw_host_delete(hid):
    with SW_LOCK:
        if hid == "self":
            c = sw_cfg()
            c["self"] = False
            kv_set("stack_cfg", c)
        for it in sw_items(host=hid):
            sw_item_retire(it["id"], "Host removed")
        kv_set("stack_hosts", [h for h in sw_hosts() if h["id"] != hid])
    return {"ok": True}


def sw_host_token(hid):
    h = next((h for h in sw_hosts() if h["id"] == hid), None)
    if not h:
        raise LookupError("No such host.")
    return h


def sw_host_by_token(tok):
    if not tok or len(tok) < 20:
        return None
    for h in sw_hosts():
        if h.get("token") and secrets.compare_digest(h["token"], tok):
            return h
    return None


# ---- items
def sw_items(host=None, all_=False):
    c = sw_db()
    try:
        rows = c.execute("SELECT data FROM sw_items" + (" WHERE host=?" if host else ""), (host,) if host else ()).fetchall()
    finally:
        c.close()
    out = [json.loads(r[0]) for r in rows]
    return [x for x in out if all_ or not x.get("retired")]


def sw_item(iid):
    c = sw_db()
    try:
        r = c.execute("SELECT data FROM sw_items WHERE id=?", (iid,)).fetchone()
    finally:
        c.close()
    return json.loads(r[0]) if r else None


def _item_put(it):
    it["updated"] = time.time()
    c = sw_db()
    try:
        c.execute("INSERT OR REPLACE INTO sw_items(id, host, data, upd) VALUES(?,?,?,?)", (it["id"], it.get("host") or "", json.dumps(it), it["updated"]))
        c.commit()
    finally:
        c.close()
    return it


def norm_ver(v):
    v = str(v or "").strip()
    v = re.sub(r"^[vV](?=\d)", "", v)
    return None if v.lower() in UNKNOWN_VER else v[:80]


def cpe_split(cpe):
    """'vendor:product' from a CPE prefix, a whole CPE 2.3 name or 'vendor:product'."""
    s = str(cpe or "").strip().lower()
    if s.startswith("cpe:2.3:"):
        p = s.split(":")
        return f"{p[3]}:{p[4]}" if len(p) > 4 and p[3] not in ("", "*") else ""
    if s.startswith("cpe:/"):
        p = s[5:].split(":")
        return f"{p[1]}:{p[2]}" if len(p) > 2 else ""
    return s if re.fullmatch(r"[a-z0-9_.\-~+!]+:[a-z0-9_.\-~+!]+", s) else ""


def sw_item_clean(b, cur=None):
    it = dict(cur or {})
    if "name" in b:
        it["name"] = clean(str(b.get("name") or ""))[:80]
    if not it.get("name"):
        raise ValueError("Give the item a name.")
    if b.get("kind") in SW_KINDS:
        it["kind"] = b["kind"]
    it.setdefault("kind", "app")
    if "version" in b:
        it["version"] = str(b.get("version") or "").strip()[:80]
    if b.get("exposure") in SW_EXPOSURE:
        if cur and cur.get("exposure") != b["exposure"]:
            it["exposure_at"] = time.time()
        it["exposure"] = b["exposure"]
    it.setdefault("exposure", "lan")
    if "cpe" in b:
        it["cpe"] = cpe_split(b.get("cpe"))
    if "eco" in b:
        it["eco"] = str(b.get("eco") or "").strip()[:40]
    if "pkg" in b:
        it["pkg"] = str(b.get("pkg") or "").strip()[:120]
    if "eol" in b:
        it["eol"] = re.sub(r"[^a-z0-9._-]", "", str(b.get("eol") or "").lower())[:60]
    if "feeds" in b:
        fs = b.get("feeds") if isinstance(b.get("feeds"), list) else str(b.get("feeds") or "").split()
        it["feeds"] = [f.strip() for f in fs if re.match(r"https?://", f.strip() or "")][:5]
    if "host" in b:
        it["host"] = str(b.get("host") or "")[:20]
    if "note" in b:
        it["note"] = clean(str(b.get("note") or ""))[:300]
    return it


def sw_item_save(b, src="pick"):
    with SW_LOCK:
        cur = sw_item(str(b.get("id") or "")) if b.get("id") else None
        it = sw_item_clean(b, cur)
        if not cur:
            if len(sw_items()) >= SW_ITEMS_MAX:
                raise ValueError(f"Up to {SW_ITEMS_MAX} items. Discontinue one first.")
            it.update(id="i" + secrets.token_hex(5), added=time.time(), src=src, parts=it.get("parts") or [])
        if not it.get("host") or not (it["host"] == "self" or any(h["id"] == it["host"] for h in sw_hosts())):
            raise ValueError("Pick the host it runs on.")
        if cur and norm_ver(cur.get("version")) != norm_ver(it.get("version")):
            it.setdefault("versions", []).append({"t": time.time(), "from": cur.get("version") or "", "to": it.get("version") or ""})
            it["versions"] = it["versions"][-20:]
        _item_put(it)
    return it


def sw_item_retire(iid, note="", by="owner"):
    """Discontinued: the item leaves the stack, its open findings close as discontinued; History keeps it."""
    with SW_LOCK:
        it = sw_item(iid)
        if not it:
            raise LookupError("No such item.")
        it["retired"] = time.time()
        it["retired_note"] = note[:300]
        _item_put(it)
        ids = [f["id"] for f in sw_findings(item=iid, state="open")]
        if ids:
            sw_close(ids, "discontinued", note or "Item discontinued", by=by, force=True)
    return {"ok": True, "closed": len(ids)}


def sw_item_restore(iid):
    with SW_LOCK:
        it = sw_item(iid)
        if not it:
            raise LookupError("No such item.")
        it.pop("retired", None)
        _item_put(it)
    return it


def catalog_find(name):
    n = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()
    if not n:
        return None
    for c in SW_CATALOG:
        names = [c["name"].lower()] + c["alias"]
        if n in [re.sub(r"[^a-z0-9]+", " ", x).strip() for x in names]:
            return c
    return None


def sw_catalog_search(q):
    """Picks for the Pick box: the built-in list first, then endoflife.date's products (kept a month)."""
    qn = re.sub(r"[^a-z0-9]+", " ", str(q or "").lower()).strip()
    if len(qn) < 2:
        return []
    out, seen = [], set()
    for c in SW_CATALOG:
        hay = " ".join([c["name"].lower()] + c["alias"] + [c.get("cpe", "")])
        if qn in re.sub(r"[^a-z0-9]+", " ", hay):
            out.append({"name": c["name"], "kind": c["kind"], "cpe": c.get("cpe", ""), "eol": c.get("eol", ""), "eco": c.get("eco", ""), "pkg": c.get("pkg", ""),
                        "feeds": c.get("feeds") or []})
            seen.add(c.get("eol") or c["name"].lower())
    for p in (kv_get("stack_eol_products") or {}).get("list") or []:
        if p["name"] in seen:
            continue
        if qn in re.sub(r"[^a-z0-9]+", " ", (p["label"] + " " + " ".join(p.get("aliases") or [])).lower()):
            out.append({"name": p["label"], "kind": {"os": "os", "device": "device", "server-app": "app", "framework": "library", "lang": "library", "database": "app"}.get(p.get("category"), "app"),
                        "cpe": "", "eol": p["name"], "eco": "", "pkg": ""})
        if len(out) >= 30:
            break
    return out[:30]


def eol_versions(slug):
    """A product's releases from endoflife.date (kept a week): [{name, latest, eol, maintained}]."""
    d = eol_product(slug)
    return [{"name": r.get("name"), "latest": (r.get("latest") or {}).get("name") or "", "eol": r.get("eolFrom") or "",
             "maintained": bool(r.get("isMaintained"))} for r in (d or {}).get("releases") or []]


# ================================================================ imports: SBOMs, compose files, package lists, lockfiles
PURL_ECO = {"pypi": "PyPI", "npm": "npm", "golang": "Go", "cargo": "crates.io", "maven": "Maven", "gem": "RubyGems",
            "composer": "Packagist", "nuget": "NuGet", "hex": "Hex", "pub": "Pub", "swift": "SwiftURL"}


def distro_eco(distro, release):
    """OSV's ecosystem for an OS release: Debian:12, Ubuntu:22.04:LTS, Alpine:v3.19."""
    d, r = str(distro or "").lower(), str(release or "").strip().strip('"')
    if d in ("debian", "raspbian"):
        return f"Debian:{r.split('.')[0]}" if r else "Debian"
    if d == "ubuntu":
        if not r:
            return "Ubuntu"
        y = r.split(".")
        lts = len(y) == 2 and y[1] == "04" and y[0].isdigit() and int(y[0]) % 2 == 0
        return f"Ubuntu:{r}" + (":LTS" if lts else "")
    if d == "alpine":
        m = re.match(r"(\d+\.\d+)", r)
        return f"Alpine:v{m.group(1)}" if m else "Alpine"
    if d in ("rocky", "almalinux", "opensuse", "suse"):
        return {"rocky": "Rocky Linux", "almalinux": "AlmaLinux", "opensuse": "openSUSE", "suse": "SUSE"}[d] + (f":{r.split('.')[0]}" if r else "")
    return ""


def purl_parse(p):
    """(ecosystem, name, version) from a package URL, or None."""
    m = re.match(r"pkg:([a-z0-9.+-]+)/(.+?)(?:@([^?#]+))?(?:\?([^#]*))?(?:#.*)?$", str(p or ""))
    if not m:
        return None
    typ, path, ver, qual = m.group(1), m.group(2), m.group(3) or "", m.group(4) or ""
    from urllib.parse import unquote
    path, ver = unquote(path), unquote(ver)
    q = dict(x.split("=", 1) for x in qual.split("&") if "=" in x)
    if typ in ("deb", "apk", "rpm"):
        ns, _, name = path.rpartition("/")
        distro = q.get("distro", "")
        dm = re.match(r"([a-z]+)-?([\d.]+)?", distro)
        eco = distro_eco(dm.group(1), dm.group(2) or "") if dm else distro_eco(ns, "")
        name = q.get("upstream", "").split("@")[0] or name if typ == "deb" and q.get("upstream") else name
        return (eco or ns.capitalize(), name, ver) if eco or ns else None
    eco = PURL_ECO.get(typ)
    if not eco:
        return None
    name = path.replace("/", ":", 1) if typ == "maven" else path
    return eco, name, ver


def _part(name, ver, eco):
    return {"n": str(name)[:120], "v": str(ver or "")[:80], "eco": eco}


def parse_cyclonedx(d):
    parts, top = [], (d.get("metadata") or {}).get("component") or {}
    def walk(cs):
        for c in cs or []:
            p = purl_parse(c.get("purl")) if c.get("purl") else None
            if p:
                parts.append(_part(p[1], p[2] or c.get("version"), p[0]))
            walk(c.get("components"))
    walk(d.get("components"))
    return {"name": top.get("name") or "", "version": top.get("version") or "", "parts": parts}


def parse_spdx(d):
    parts = []
    for pk in d.get("packages") or []:
        for r in pk.get("externalRefs") or []:
            if r.get("referenceType") == "purl":
                p = purl_parse(r.get("referenceLocator"))
                if p:
                    parts.append(_part(p[1], p[2] or pk.get("versionInfo"), p[0]))
                break
    return {"name": d.get("name") or "", "version": "", "parts": parts}


def parse_compose(text):
    """Each service's image as a container item: [{name, image, version}]."""
    out, svc, indent = [], "", None
    in_services = False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        ind = len(line) - len(line.lstrip())
        if re.match(r"^services:\s*$", line):
            in_services, indent = True, None
            continue
        if ind == 0:
            in_services = False
        if not in_services:
            continue
        m = re.match(r"^(\s+)([A-Za-z0-9_.-]+):\s*$", line)
        if m and (indent is None or len(m.group(1)) <= indent):
            indent, svc = len(m.group(1)), m.group(2)
            continue
        m = re.match(r"^\s+image:\s*[\"']?([^\"'\s]+)", line)
        if m and svc:
            out.append(image_item(m.group(1), svc))
    return out


def image_item(image, svc=""):
    img = image.split("@")[0]
    repo, _, tag = img.rpartition(":") if ":" in img.rsplit("/", 1)[-1] else (img, "", "")
    base = repo.rsplit("/", 1)[-1]
    cat = catalog_find(base) or catalog_find(svc)
    return {"name": cat["name"] if cat else (svc or base), "image": image, "version": tag or "latest", "cpe": (cat or {}).get("cpe", ""),
            "eol": (cat or {}).get("eol", ""), "eco": (cat or {}).get("eco", ""), "pkg": (cat or {}).get("pkg", ""), "svc": svc}


def parse_pkglist(text, eco):
    """dpkg -l, dpkg-query (name, version, source, source version), apk info -v / apk list -I, rpm -qa."""
    parts = []
    for line in text.splitlines():
        s = line.rstrip()
        m = re.match(r"^ii\s+(\S+)\s+(\S+)\s", s)
        if m:
            parts.append(_part(m.group(1).split(":")[0], m.group(2), eco))
            continue
        f = s.split("\t")
        if len(f) >= 2 and f[0] and not f[0].startswith(("Desired", "|", "+")) and re.match(r"^[\w.+-]+(:\w+)?$", f[0]):
            # dpkg-query -W -f='${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n': the source names OSV uses.
            name, ver = (f[2], f[3]) if len(f) >= 4 and f[2] and f[3] else (f[0].split(":")[0], f[1])
            parts.append(_part(name, ver, eco))
            continue
        m = re.match(r"^([a-z0-9][\w.+-]*?)-(\d[\w.+~]*-r\d+)(?:\s|$)", s)        # apk: name-1.2.3-r0
        if m:
            parts.append(_part(m.group(1), m.group(2), eco))
            continue
        m = re.match(r"^([a-zA-Z0-9][\w.+-]*?)-(\d[\w.+~]*-[\w.+~]+?)\.(x86_64|aarch64|noarch|i686|armv7hl|ppc64le|s390x)$", s)   # rpm
        if m:
            parts.append(_part(m.group(1), m.group(2), eco))
    seen, out = set(), []
    for p in parts:
        k = (p["n"], p["v"])
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def parse_lockfile(name, text):
    """requirements.txt, package-lock.json, go.sum, Cargo.lock, poetry.lock and Gemfile.lock as parts."""
    n, parts = name.lower(), []
    if n.endswith("package-lock.json") or n.endswith("npm-shrinkwrap.json"):
        d = json.loads(text)
        for k, v in (d.get("packages") or {}).items():
            if k and v.get("version"):
                parts.append(_part(k.split("node_modules/")[-1], v["version"], "npm"))
        if not parts:
            def walk(deps):
                for k, v in (deps or {}).items():
                    parts.append(_part(k, v.get("version"), "npm"))
                    walk(v.get("dependencies"))
            walk(d.get("dependencies"))
    elif n.endswith("go.sum"):
        for line in text.splitlines():
            f = line.split()
            if len(f) >= 2 and not f[1].endswith("/go.mod"):
                parts.append(_part(f[0], f[1].lstrip("v").split("+")[0], "Go"))
    elif n.endswith(("cargo.lock", "poetry.lock")):
        eco = "crates.io" if n.endswith("cargo.lock") else "PyPI"
        for m in re.finditer(r'\[\[package\]\]\s*\nname\s*=\s*"([^"]+)"\s*\nversion\s*=\s*"([^"]+)"', text):
            parts.append(_part(m.group(1), m.group(2), eco))
    elif n.endswith("gemfile.lock"):
        for m in re.finditer(r"^    ([A-Za-z0-9_.-]+) \(([^)\s]+)\)$", text, re.M):
            parts.append(_part(m.group(1), m.group(2), "RubyGems"))
    else:   # requirements.txt and pip freeze
        for line in text.splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_.\-\[\]]+)\s*==\s*([^\s;#]+)", line)
            if m:
                parts.append(_part(re.sub(r"\[.*\]", "", m.group(1)).lower(), m.group(2), "PyPI"))
    seen, out = set(), []
    for p in parts:
        if (p["n"], p["v"]) not in seen:
            seen.add((p["n"], p["v"]))
            out.append(p)
    return out


def sw_import_read(fname, text, distro="", release=""):
    """What a file holds: {kind, items:[...], parts:[...], name, version}. Nothing is saved."""
    fname, t = str(fname or "").strip(), str(text or "")
    low = fname.lower()
    if not t.strip():
        raise ValueError("The file is empty.")
    if low.endswith((".json", ".cdx", ".spdx")) or t.lstrip().startswith("{"):
        try:
            d = json.loads(t)
        except ValueError:
            d = None
        if isinstance(d, dict) and d.get("bomFormat") == "CycloneDX":
            r = parse_cyclonedx(d)
            return {"kind": "sbom", "items": [], **r}
        if isinstance(d, dict) and str(d.get("spdxVersion", "")).startswith("SPDX"):
            return {"kind": "sbom", "items": [], **parse_spdx(d)}
        if isinstance(d, dict) and low.endswith(("package-lock.json", "npm-shrinkwrap.json")):
            return {"kind": "lockfile", "items": [], "parts": parse_lockfile(low, t), "name": d.get("name") or "", "version": d.get("version") or ""}
    if low.endswith((".yml", ".yaml")) or re.search(r"^services:\s*$", t, re.M):
        items = parse_compose(t)
        if items:
            return {"kind": "compose", "items": items, "parts": [], "name": "", "version": ""}
    if re.search(r"(requirements.*\.txt|go\.sum|cargo\.lock|poetry\.lock|gemfile\.lock)$", low) or re.search(r"^[A-Za-z0-9_.\-]+==\S+", t, re.M):
        return {"kind": "lockfile", "items": [], "parts": parse_lockfile(low, t), "name": "", "version": ""}
    eco = distro_eco(distro, release)
    if not eco:
        if re.search(r"-r\d+(\s|$)", t):
            eco = "Alpine"
        elif re.search(r"\.(x86_64|aarch64|noarch)$", t, re.M):
            eco = "Rocky Linux"
        else:
            eco = "Debian"
    parts = parse_pkglist(t, eco)
    if parts:
        return {"kind": "packages", "items": [], "parts": parts, "name": "", "version": "", "eco": eco}
    raise ValueError("Piquet couldn't read that file. It takes a CycloneDX or SPDX SBOM (JSON), a docker-compose.yml, "
                     "dpkg -l, apk info -v or rpm -qa output, requirements.txt, package-lock.json, go.sum, Cargo.lock, poetry.lock or Gemfile.lock.")


def sw_import_save(b):
    """An import: the compose file's services as container items, or the parts into one item (new or picked)."""
    r = sw_import_read(b.get("file"), b.get("text"), b.get("distro"), b.get("release"))
    host = str(b.get("host") or "")
    made = []
    if r["items"]:
        have = {(x.get("image") or x["name"]).lower(): x for x in sw_items(host=host)}
        for x in r["items"]:
            cur = have.get(x["image"].lower()) or have.get(x["name"].lower())
            body = {"name": x["name"], "kind": "container", "version": x["version"], "host": host, "exposure": b.get("exposure") or "lan",
                    "cpe": x["cpe"], "eol": x["eol"], "eco": x["eco"], "pkg": x["pkg"]}
            if cur:
                body["id"] = cur["id"]
            it = sw_item_save(body, src="import")
            it["image"] = x["image"]
            _item_put(it)
            made.append(it["id"])
        return {"kind": r["kind"], "items": made, "parts": 0}
    parts = r["parts"][:SW_PARTS_MAX]
    if b.get("item"):
        it = sw_item(str(b["item"]))
        if not it:
            raise LookupError("No such item.")
    else:
        nm = b.get("name") or r.get("name") or os.path.splitext(os.path.basename(str(b.get("file") or "import")))[0]
        it = sw_item_save({"name": nm, "kind": b.get("kind") or ("os" if r["kind"] == "packages" else "app"), "version": r.get("version") or "",
                           "host": host, "exposure": b.get("exposure") or "lan"}, src="import")
    it["parts"] = parts
    it["parts_at"] = time.time()
    it["parts_from"] = str(b.get("file") or "")[:120]
    _item_put(it)
    return {"kind": r["kind"], "items": [it["id"]], "parts": len(parts)}


# ---- host check-in: the script a box runs, and what it sends
CHECKIN_SH = r"""#!/bin/sh
# Piquet Stack Watch check-in for HOSTNAME_LABEL. Reads what is installed here and sends it to Piquet.
# It only reads; it runs nothing Piquet sends back. Run it by hand, or daily from cron:
#   0 5 * * * sh /path/to/piquet-checkin.sh
# SBOM=1 also lists each running container's packages with syft, when syft is installed.
URL="PIQUET_URL/api/stack/checkin"
TOKEN="HOST_TOKEN"
esc() { sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\t/\\t/g' | awk 'BEGIN{ORS="\\n"}{print}'; }
OS=$( [ -r /etc/os-release ] && cat /etc/os-release | esc )
KERNEL=$(uname -r | esc)
if command -v dpkg-query >/dev/null 2>&1; then
  FMT=dpkg; PKGS=$(dpkg-query -W -f='${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n' 2>/dev/null | esc)
elif command -v apk >/dev/null 2>&1; then
  FMT=apk; PKGS=$(apk info -v 2>/dev/null | esc)
elif command -v rpm >/dev/null 2>&1; then
  FMT=rpm; PKGS=$(rpm -qa 2>/dev/null | esc)
else FMT=none; PKGS=""; fi
CONT=""
if command -v docker >/dev/null 2>&1; then CONT=$(docker ps --format '{{.Names}}\t{{.Image}}' 2>/dev/null | esc); fi
SB=""
if [ "$SBOM" = "1" ] && command -v syft >/dev/null 2>&1 && command -v docker >/dev/null 2>&1; then
  for i in $(docker ps --format '{{.Image}}' | sort -u); do
    S=$(syft "$i" -o cyclonedx-json -q 2>/dev/null | esc); [ -n "$S" ] && SB="$SB\"$(echo "$i" | esc)\":\"$S\","
  done
fi
BODY="{\"os\":\"$OS\",\"kernel\":\"$KERNEL\",\"fmt\":\"$FMT\",\"pkgs\":\"$PKGS\",\"containers\":\"$CONT\",\"sbom\":{${SB%,}}}"
if command -v curl >/dev/null 2>&1; then
  printf '%s' "$BODY" | curl -fsS -X POST -H "Content-Type: application/json" -H "X-Piquet-Stack: $TOKEN" --data-binary @- "$URL"
else
  printf '%s' "$BODY" | wget -qO- --header="Content-Type: application/json" --header="X-Piquet-Stack: $TOKEN" --post-file=/dev/stdin "$URL"
fi
echo
"""


def sw_script(hid, base):
    h = sw_host_token(hid)
    return (CHECKIN_SH.replace("HOSTNAME_LABEL", re.sub(r"[^\w .-]", "", h["name"])).replace("PIQUET_URL", base.rstrip("/"))
            .replace("HOST_TOKEN", h["token"]))


def os_release(text):
    d = {}
    for line in str(text or "").splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            d[k.strip()] = v.strip().strip('"')
    return d


def sw_inventory_apply(host, osr, kernel, fmt, pkgs_text, containers_text, sboms, src="checkin"):
    """A host's own inventory (check-in, or Piquet's own machine): its OS item with every package as a part, and
    each running container as an item. Returns what changed."""
    o = os_release(osr)
    distro, release = (o.get("ID") or "").lower(), o.get("VERSION_ID") or ""
    eco = distro_eco(distro, release) or {"dpkg": "Debian", "apk": "Alpine", "rpm": "Rocky Linux"}.get(fmt, "")
    parts = parse_pkglist(pkgs_text, eco) if pkgs_text and eco else []
    cat = catalog_find(o.get("NAME") or distro) or catalog_find(distro)
    have = sw_items(host=host)
    osit = next((x for x in have if x.get("kind") == "os" and x.get("src") in ("checkin", "self")), None)
    body = {"name": o.get("PRETTY_NAME") or o.get("NAME") or distro or "OS", "kind": "os", "version": release or o.get("VERSION") or "",
            "host": host, "cpe": (cat or {}).get("cpe", ""), "eol": (cat or {}).get("eol", "") or distro}
    if osit:
        body["id"] = osit["id"]
        body.pop("cpe")
        body.pop("eol")
    osit = sw_item_save(body, src=src)
    osit.update(parts=parts[:SW_PARTS_MAX], parts_at=time.time(), parts_from=src, kernel=str(kernel or "")[:60])
    _item_put(osit)
    seen = set()
    for line in str(containers_text or "").splitlines():
        f = line.split("\t")
        if len(f) < 2:
            continue
        x = image_item(f[1].strip(), f[0].strip())
        cur = next((i for i in have if i.get("kind") == "container" and (i.get("image") == x["image"] or i["name"] == x["name"])), None)
        b = {"name": x["name"], "kind": "container", "version": x["version"], "host": host}
        if cur:
            b["id"] = cur["id"]
        else:
            b.update(cpe=x["cpe"], eol=x["eol"], eco=x["eco"], pkg=x["pkg"])
        it = sw_item_save(b, src=src)
        it["image"] = x["image"]
        it.pop("gone", None)
        sb = (sboms or {}).get(x["image"]) if isinstance(sboms, dict) else None
        if sb:
            try:
                it["parts"] = parse_cyclonedx(json.loads(sb))["parts"][:SW_PARTS_MAX]
                it["parts_at"] = time.time()
                it["parts_from"] = "syft"
            except ValueError:
                pass
        _item_put(it)
        seen.add(it["id"])
    if containers_text is not None:
        for i in have:
            if i.get("kind") == "container" and i.get("src") == src and i["id"] not in seen and not i.get("gone"):
                i["gone"] = time.time()
                _item_put(i)
    return {"os": osit["name"], "packages": len(parts), "containers": len(seen)}


def sw_checkin(token, b):
    h = sw_host_by_token(token)
    if not h:
        raise PermissionError("Unknown check-in key.")
    r = sw_inventory_apply(h["id"], b.get("os"), b.get("kernel"), b.get("fmt"), b.get("pkgs") or "", b.get("containers") or "", b.get("sbom"))
    with SW_LOCK:
        hs = sw_hosts()
        for x in hs:
            if x["id"] == h["id"]:
                x["checkin"] = time.time()
        kv_set("stack_hosts", hs)
    record("system", "stack", "ok", f"Stack Watch: {h['name']} checked in ({r['packages']} packages, {r['containers']} containers)")
    return {"ok": True, **r}


def sw_self_inventory(force=False):
    """Piquet's own machine as the host "self": its OS packages and its Python packages, read here, once a day."""
    if not sw_cfg()["self"]:
        return None
    st = kv_get("stack_self") or {}
    if not force and time.time() - (st.get("at") or 0) < 86400:
        return None
    import subprocess, sys
    try:
        osr = open("/etc/os-release", encoding="utf-8").read()
    except OSError:
        osr = ""
    pk, fmt = "", "none"
    for cmd, f in ((["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n"], "dpkg"),
                   (["apk", "info", "-v"], "apk"), (["rpm", "-qa"], "rpm")):
        if shutil.which(cmd[0]):
            try:
                pk, fmt = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout, f
            except (OSError, subprocess.SubprocessError):
                pass
            break
    r = sw_inventory_apply("self", osr, os.uname().release if hasattr(os, "uname") else "", fmt, pk, None, None, src="self")
    try:
        from importlib import metadata
        py = [_part(d.metadata["Name"].lower(), d.version, "PyPI") for d in metadata.distributions() if d.metadata["Name"]]
    except Exception:
        py = []
    have = sw_items(host="self")
    pit = next((x for x in have if x.get("src") == "self" and x.get("kind") == "library"), None)
    pv = ".".join(map(str, sys.version_info[:3]))
    b = {"name": "Python", "kind": "library", "version": pv, "host": "self", "eol": "python", "cpe": "python:python"}
    if pit:
        b = {"id": pit["id"], "version": pv, "host": "self"}
    pit = sw_item_save(b, src="self")
    pit.update(parts=py[:SW_PARTS_MAX], parts_at=time.time(), parts_from="self")
    _item_put(pit)
    kv_set("stack_self", {"at": time.time(), **r})
    return r


# ================================================================ version comparison
def _dpkg_ord(c):
    if c == "~":
        return -1
    if c.isdigit():
        return 0
    if c.isalpha():
        return ord(c)
    return ord(c) + 256


def _dpkg_part(a, b):
    i = j = 0
    while i < len(a) or j < len(b):
        while (i < len(a) and not a[i].isdigit()) or (j < len(b) and not b[j].isdigit()):
            ac = _dpkg_ord(a[i]) if i < len(a) else 0
            bc = _dpkg_ord(b[j]) if j < len(b) else 0
            if ac != bc:
                return -1 if ac < bc else 1
            i += 1
            j += 1
        na = re.match(r"\d*", a[i:]).group()
        nb = re.match(r"\d*", b[j:]).group()
        i += len(na)
        j += len(nb)
        x, y = int(na or 0), int(nb or 0)
        if x != y:
            return -1 if x < y else 1
    return 0


def dpkg_cmp(a, b):
    def split(v):
        e, _, rest = v.partition(":") if re.match(r"^\d+:", v) else ("0", "", v)
        up, _, rev = rest.rpartition("-") if "-" in rest else (rest, "", "")
        return int(e or 0), up, rev
    ea, ua, ra = split(a)
    eb, ub, rb = split(b)
    if ea != eb:
        return -1 if ea < eb else 1
    return _dpkg_part(ua, ub) or _dpkg_part(ra, rb)


PRE_WORDS = {"a", "alpha", "b", "beta", "rc", "pre", "preview", "dev", "c"}


def gen_cmp(a, b):
    """Version order for everything but Debian and Ubuntu: numbers as numbers, a pre-release before its release."""
    ta = re.findall(r"\d+|[a-z]+", a.lower().split("+")[0])
    tb = re.findall(r"\d+|[a-z]+", b.lower().split("+")[0])
    for x, y in zip(ta, tb):
        if x == y:
            continue
        xd, yd = x.isdigit(), y.isdigit()
        if xd and yd:
            return -1 if int(x) < int(y) else 1
        if xd != yd:
            return 1 if xd else -1
        return -1 if x < y else 1
    if len(ta) == len(tb):
        return 0
    longer, sign = (ta, 1) if len(ta) > len(tb) else (tb, -1)
    nxt = longer[min(len(ta), len(tb))]
    return -sign if nxt in PRE_WORDS else sign


def vcmp(a, b, eco=""):
    e = str(eco or "").split(":")[0]
    try:
        return dpkg_cmp(a, b) if e in ("Debian", "Ubuntu") else gen_cmp(a, b)
    except Exception:
        return gen_cmp(a, b)


# ================================================================ matching
def eco_ok(rec_eco, eco):
    """(matches, exact): a record's ecosystem against the item's. Debian:12 takes Debian:12; Ubuntu:22.04:LTS takes
    Ubuntu:22.04:LTS; an item's Debian (no release) takes any Debian release but only as Likely."""
    r, e = str(rec_eco or ""), str(eco or "")
    if not r or not e:
        return False, False
    if r == e:
        return True, True
    if ":" not in e:
        return r.split(":")[0] == e, False
    if r.startswith(e + ":"):
        return True, True
    if ":" in e and e.startswith(r + ":"):
        return False, False
    return False, False


def osv_affects(rec, eco, name, ver):
    """(hit, fixed) for one package: hit is "exact", "likely" or None; fixed the first fixed version above it."""
    hit, fixed = None, ""
    nl = str(name or "").lower()
    for a in rec.get("affected") or []:
        if (a.get("name") or "").lower() != nl:
            continue
        ok, sharp = eco_ok(a.get("eco"), eco)
        if not ok:
            continue
        cmpk = functools.cmp_to_key(lambda x, y: -1 if x == "0" and y != "0" else 1 if y == "0" and x != "0" else vcmp(x, y, eco))
        fixes = []
        for typ, evs in a.get("ranges") or []:
            if typ in ("ECOSYSTEM", "SEMVER"):
                fixes += [v for k, v in (list(e.items())[0] for e in evs if e) if k == "fixed"]
        if ver is None:
            if a.get("ranges") or a.get("versions"):
                hit, fixed = hit or "likely", fixed or (sorted(fixes, key=cmpk)[-1] if fixes else "")
            continue
        if ver in (a.get("versions") or []):
            above = [f for f in fixes if vcmp(f, ver, eco) > 0]
            return ("exact" if sharp else "likely"), (sorted(above, key=cmpk)[0] if above else "")
        for typ, evs in a.get("ranges") or []:
            if typ not in ("ECOSYSTEM", "SEMVER"):
                continue
            pairs = [list(e.items())[0] for e in evs if e]
            pairs.sort(key=lambda kv: cmpk(kv[1]))
            on = False
            for k, v in pairs:
                at = -1 if v == "0" else vcmp(v, ver, eco)
                if k == "introduced" and at <= 0:
                    on = True
                elif k == "fixed" and at <= 0:
                    on = False
                elif k == "last_affected" and at < 0:
                    on = False
                elif k == "limit" and at <= 0:
                    on = False
            if on:
                above = [f for f in fixes if vcmp(f, ver, eco) > 0]
                return ("exact" if sharp else "likely"), (sorted(above, key=cmpk)[0] if above else "")
    return hit, fixed


def nvd_affects(rec, cpe, ver):
    """(hit, fixed) for an item's vendor:product against an NVD record's vulnerable CPE matches."""
    hit, fixed = None, ""
    for crit, si, se, ei, ee in rec.get("cpes") or []:
        p = crit.split(":")
        if len(p) < 6 or f"{p[3]}:{p[4]}" != cpe:
            continue
        cv = p[5]
        if ver is None:
            hit, fixed = "likely", fixed or ee or ""
            continue
        if cv not in ("*", "-"):
            if vcmp(ver, cv) == 0 or ver.startswith(cv + "-") or ver.startswith(cv + "+"):
                return "exact", ""
            continue
        if not any((si, se, ei, ee)):
            hit = hit or "likely"
            continue
        if (si and vcmp(ver, si) < 0) or (se and vcmp(ver, se) <= 0) or (ei and vcmp(ver, ei) > 0) or (ee and vcmp(ver, ee) >= 0):
            continue
        return "exact", ee or ""
    return hit, fixed


CVE_RX = re.compile(r"CVE-\d{4}-\d{4,7}")


def cve_of(rec):
    for x in [rec.get("id", "")] + list(rec.get("aliases") or []) + list(rec.get("upstream") or []):
        m = CVE_RX.search(x or "")
        if m:
            return m.group()
    return rec.get("id", "")


def cvss3_score(vec):
    """A CVSS 3.x base score from its vector."""
    try:
        m = dict(x.split(":", 1) for x in str(vec).split("/")[1:] if ":" in x)
        ch = m.get("S") == "C"
        av = {"N": .85, "A": .62, "L": .55, "P": .2}[m["AV"]]
        ac = {"L": .77, "H": .44}[m["AC"]]
        pr = {"N": .85, "L": .68 if ch else .62, "H": .5 if ch else .27}[m["PR"]]
        ui = {"N": .85, "R": .62}[m["UI"]]
        cia = {"H": .56, "L": .22, "N": 0}
        iss = 1 - (1 - cia[m["C"]]) * (1 - cia[m["I"]]) * (1 - cia[m["A"]])
        imp = 7.52 * (iss - .029) - 3.25 * (iss - .02) ** 15 if ch else 6.42 * iss
        if imp <= 0:
            return 0.0
        raw = min(1.08 * (imp + 8.22 * av * ac * pr * ui), 10) if ch else min(imp + 8.22 * av * ac * pr * ui, 10)
        i = round(raw * 100000)
        return i / 100000.0 if i % 10000 == 0 else (math.floor(i / 10000) + 1) / 10.0
    except (KeyError, ValueError, AttributeError):
        return None


SEV_WORD = {"CRITICAL": 9.5, "HIGH": 7.5, "MODERATE": 5.0, "MEDIUM": 5.0, "LOW": 3.0}


def osv_slim(r):
    """What Stack Watch keeps of an OSV record."""
    score = None
    for s in r.get("severity") or []:
        if str(s.get("type", "")).startswith("CVSS_V3"):
            score = cvss3_score(s.get("score"))
    if score is None:
        w = str((r.get("database_specific") or {}).get("severity") or "").upper()
        score = SEV_WORD.get(w)
    aff = []
    for a in r.get("affected") or []:
        p = a.get("package") or {}
        aff.append({"eco": p.get("ecosystem", ""), "name": p.get("name", ""), "versions": (a.get("versions") or [])[:400],
                    "ranges": [[g.get("type"), g.get("events") or []] for g in a.get("ranges") or [] if g.get("type") in ("ECOSYSTEM", "SEMVER")]})
    return {"id": r.get("id", ""), "aliases": (r.get("aliases") or [])[:8], "upstream": (r.get("upstream") or [])[:8],
            "summary": clean(r.get("summary") or "")[:220], "details": clean(r.get("details") or "")[:600],
            "published": r.get("published", ""), "modified": r.get("modified", ""), "score": score, "withdrawn": r.get("withdrawn", ""),
            "affected": aff, "refs": [x.get("url") for x in (r.get("references") or [])[:6] if x.get("url")]}


def nvd_slim(c):
    from piquet.cip import nvd_score
    cpes = []
    for cfg in c.get("configurations") or []:
        for n in cfg.get("nodes") or []:
            for m in n.get("cpeMatch") or []:
                if m.get("vulnerable"):
                    cpes.append([m.get("criteria", ""), m.get("versionStartIncluding"), m.get("versionStartExcluding"),
                                 m.get("versionEndIncluding"), m.get("versionEndExcluding")])
    desc = next((d["value"] for d in c.get("descriptions") or [] if d.get("lang") == "en"), "")
    return {"id": c["id"], "published": c.get("published", ""), "modified": c.get("lastModified", ""), "score": nvd_score(c) or None,
            "summary": clean(desc)[:220], "details": clean(desc)[:600], "status": c.get("vulnStatus", ""), "cpes": cpes[:400],
            "kev": c.get("cisaExploitAdd") or "", "refs": [x.get("url") for x in (c.get("references") or [])[:6] if x.get("url")]}


# ================================================================ sources
OSV_BUCKET = "https://osv-vulnerabilities.storage.googleapis.com/"
OSV_API = "https://api.osv.dev/v1/"
EPSS_URL = "https://epss.empiricalsecurity.com/epss_scores-current.csv.gz"
EOL_API = "https://endoflife.date/api/v1/products"
NVD_CVES = "https://services.nvd.nist.gov/rest/json/cves/2.0?"
# all.zip sizes seen 2026-12-11, for the estimate before the first HEAD answers.
OSV_SIZES = {"Alpine": 10, "Debian": 92, "PyPI": 39, "npm": 224, "Ubuntu": 955, "Go": 20, "crates.io": 8, "Maven": 40,
             "RubyGems": 6, "Packagist": 12, "NuGet": 6, "Rocky Linux": 30, "AlmaLinux": 30, "openSUSE": 200, "SUSE": 300, "Hex": 1, "Pub": 1}


def sw_sync():
    return kv_get("stack_sync") or {}


def sw_sync_set(**kw):
    s = sw_sync()
    s.update(kw)
    kv_set("stack_sync", s)


def eco_top(eco):
    return str(eco or "").split(":")[0]


def sw_ecosystems():
    """{top ecosystem: {package names}} over every item and part in the stack."""
    out = {}
    for it in sw_items():
        if it.get("eco") and it.get("pkg"):
            out.setdefault(eco_top(it["eco"]), set()).add(it["pkg"].lower())
        for p in it.get("parts") or []:
            if p.get("eco"):
                out.setdefault(eco_top(p["eco"]), set()).add(p["n"].lower())
    return out


def eco_bulk(top):
    """True when an ecosystem is read from its whole download: small enough, and the reader allowed the download."""
    c = sw_cfg()
    mb = (sw_sync().get("osv_size") or {}).get(top) or OSV_SIZES.get(top, 9999)
    return c["bulk_ok"] and mb <= c["bulk_mb"]


def json_get(url, timeout=60, limit=40_000_000, extra=None):
    _, raw, _ = fetch_bytes(url, limit, timeout, extra)
    return json.loads(raw.decode("utf-8", "replace"))


def json_post(url, payload, timeout=60):
    from piquet.pages import post_json
    with NET_SLOTS:
        return post_json(url, payload, timeout)


def vidx_put(c, rec_id, src, modified, data, keys):
    c.execute("INSERT OR REPLACE INTO sw_vulns(id, src, modified, data) VALUES(?,?,?,?)", (rec_id, src, modified, json.dumps(data)))
    c.execute("DELETE FROM sw_vidx WHERE id=?", (rec_id,))
    c.executemany("INSERT OR IGNORE INTO sw_vidx(key, id) VALUES(?,?)", [(k, rec_id) for k in keys])


def osv_keys(slim):
    return {f"osv:{eco_top(a['eco'])}:{a['name'].lower()}" for a in slim["affected"]}


def osv_skip(rid):
    # Debian's and Ubuntu's advisories repeat their per-CVE records; the per-CVE ones carry each fix.
    return rid.startswith(("DSA-", "DLA-", "DTSA-", "USN-"))


def osv_bulk_pull(top, pkgs):
    """One ecosystem from OSV's whole download: kept on disk, its index of packages in sw_osvall, the records for
    the stack's packages in sw_vulns. Then only what changed, from its modified list."""
    os.makedirs(SW_DIR, exist_ok=True)
    zpath = os.path.join(SW_DIR, f"osv-{re.sub(r'[^A-Za-z0-9.]', '_', top)}.zip")
    sync = sw_sync()
    at = (sync.get("osv_at") or {}).get(top)
    base = OSV_BUCKET + quote(top) + "/"
    n_new = 0
    if not at or not os.path.exists(zpath):
        tmp = zpath + ".part"
        with NET_SLOTS:
            with open_url(base + "all.zip", 600) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
        os.replace(tmp, zpath)
        stamp_ = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        c = sw_db()
        try:
            c.execute("DELETE FROM sw_osvall WHERE eco=?", (top,))
            with zipfile.ZipFile(zpath) as z:
                rows = []
                for nm in z.namelist():
                    try:
                        r = json.loads(z.read(nm))
                    except ValueError:
                        continue
                    if osv_skip(r.get("id", "")):
                        continue
                    names = sorted({(a.get("package") or {}).get("name", "").lower() for a in r.get("affected") or []})
                    rows.append((r["id"], top, "\n".join(names), r.get("modified", "")))
                    if pkgs & set(names):
                        s = osv_slim(r)
                        vidx_put(c, s["id"], "osv", s["modified"], s, osv_keys(s))
                        n_new += 1
                c.executemany("INSERT OR REPLACE INTO sw_osvall(id, eco, pkgs, modified) VALUES(?,?,?,?)", rows)
            c.commit()
        finally:
            c.close()
        oa = sync.get("osv_at") or {}
        oa[top] = stamp_
        op = sync.get("osv_pkgs") or {}
        op[top] = sorted(pkgs)
        sw_sync_set(osv_at=oa, osv_pkgs=op)
        return n_new
    # Packages new to the stack since: their records from the copy on disk.
    known = set((sync.get("osv_pkgs") or {}).get(top) or [])
    fresh = pkgs - known
    c = sw_db()
    try:
        if fresh:
            ids = [r[0] for r in c.execute("SELECT id, pkgs FROM sw_osvall WHERE eco=?", (top,)) if fresh & set(r[1].split("\n"))]
            have = {r[0] for r in c.execute("SELECT id FROM sw_vulns WHERE src='osv'")}
            with zipfile.ZipFile(zpath) as z:
                names = set(z.namelist())
                for i in ids:
                    if i in have or f"{i}.json" not in names:
                        continue
                    s = osv_slim(json.loads(z.read(f"{i}.json")))
                    vidx_put(c, s["id"], "osv", s["modified"], s, osv_keys(s))
                    n_new += 1
            c.commit()
        # What changed since the last read: the newest lines of the modified list, until one is older.
        seen_at, changed = at, []
        with NET_SLOTS:
            with open_url(base + "modified_id.csv", 120) as r:
                for raw in r:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    ts, _, rid = line.partition(",")
                    rid = rid.rsplit("/", 1)[-1]
                    if ts[:19] <= at[:19]:
                        break
                    seen_at = max(seen_at, ts[:19] + "Z")
                    changed.append(rid)
                    if len(changed) > 3000:
                        break
        idx = {r[0]: set(r[1].split("\n")) for r in c.execute("SELECT id, pkgs FROM sw_osvall WHERE eco=?", (top,))}
        for rid in changed:
            if osv_skip(rid) or (rid in idx and not (idx[rid] & pkgs)):
                continue
            try:
                r = json_get(base + quote(rid) + ".json", 30, 4_000_000)
            except Exception as e:
                log(f"stack: OSV {rid} not read ({e})")
                continue
            names = sorted({(a.get("package") or {}).get("name", "").lower() for a in r.get("affected") or []})
            c.execute("INSERT OR REPLACE INTO sw_osvall(id, eco, pkgs, modified) VALUES(?,?,?,?)", (rid, top, "\n".join(names), r.get("modified", "")))
            if pkgs & set(names):
                s = osv_slim(r)
                vidx_put(c, s["id"], "osv", s["modified"], s, osv_keys(s))
                n_new += 1
        c.commit()
    finally:
        c.close()
    sync = sw_sync()
    oa, op = sync.get("osv_at") or {}, sync.get("osv_pkgs") or {}
    oa[top] = seen_at
    op[top] = sorted(known | pkgs)
    sw_sync_set(osv_at=oa, osv_pkgs=op)
    return n_new


def osv_online(queries):
    """The ecosystems too big to download: OSV's API is asked for each package and version (querybatch), then
    each record not held yet or changed since."""
    n_new = 0
    c = sw_db()
    try:
        have = {r[0]: r[1] for r in c.execute("SELECT id, modified FROM sw_vulns WHERE src='osv'")}
    finally:
        c.close()
    for i in range(0, len(queries), 500):
        chunk = queries[i:i + 500]
        body = {"queries": [{"package": {"name": n, "ecosystem": e}, **({"version": v} if v else {})} for e, n, v in chunk]}
        try:
            got = json_post(OSV_API + "querybatch", body, 90)
        except Exception as e:
            log(f"stack: OSV querybatch failed ({e})")
            raise
        want = set()
        for res in got.get("results") or []:
            for v in res.get("vulns") or []:
                if osv_skip(v.get("id", "")):
                    continue
                if have.get(v["id"]) != v.get("modified"):
                    want.add(v["id"])
        c = sw_db()
        try:
            for vid in sorted(want)[:600]:
                try:
                    r = json_get(OSV_API + "vulns/" + quote(vid), 30, 4_000_000)
                except Exception as e:
                    log(f"stack: OSV {vid} not read ({e})")
                    continue
                s = osv_slim(r)
                vidx_put(c, s["id"], "osv", s["modified"], s, osv_keys(s))
                have[vid] = s["modified"]
                n_new += 1
            c.commit()
        finally:
            c.close()
    return n_new


def nvd_pull(cpe):
    """Every NVD record for a vendor:product, then only what changed since (lastMod windows of at most 120 days)."""
    from piquet.profiles import free_key
    sync = sw_sync()
    at = (sync.get("nvd_at") or {}).get(cpe)
    now = datetime.now(UTC)
    key = (free_key("nvd") or {}).get("key") if callable(free_key) else None
    extra = {"apiKey": key} if key else None
    pace = 1 if key else 6
    q = {"virtualMatchString": f"cpe:2.3:*:{cpe}", "resultsPerPage": 2000}
    if at:
        start = max(datetime.fromisoformat(at.replace("Z", "+00:00")), now - timedelta(days=119))
        q.update(lastModStartDate=start.strftime("%Y-%m-%dT%H:%M:%S.000Z"), lastModEndDate=now.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
    n, idx, total = 0, 0, None
    c = sw_db()
    try:
        while total is None or idx < min(total, 8000):
            d = json_get(NVD_CVES + urlencode({**q, "startIndex": idx}), 90, 60_000_000, extra)
            total = d.get("totalResults") or 0
            for v in d.get("vulnerabilities") or []:
                s = nvd_slim(v["cve"])
                if s["status"] == "Rejected":
                    c.execute("DELETE FROM sw_vulns WHERE id=?", (s["id"],))
                    c.execute("DELETE FROM sw_vidx WHERE id=?", (s["id"],))
                    continue
                vidx_put(c, s["id"], "nvd", s["modified"], s, {f"cpe:{cpe}"} | {f"cpe:{':'.join(x[0].split(':')[3:5])}" for x in s["cpes"]})
                n += 1
            idx += len(d.get("vulnerabilities") or []) or 2000
            c.commit()
            time.sleep(pace)
    finally:
        c.close()
    na = sw_sync().get("nvd_at") or {}
    na[cpe] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    sw_sync_set(nvd_at=na)
    return n


def nvd_one(cve):
    """One CVE's NVD record (for an exploited one on an item with no NVD product read yet)."""
    c = sw_db()
    try:
        r = c.execute("SELECT data FROM sw_vulns WHERE id=? AND src='nvd'", (cve,)).fetchone()
        if r:
            return json.loads(r[0])
    finally:
        c.close()
    d = json_get(NVD_CVES + urlencode({"cveId": cve}), 60, 4_000_000)
    v = (d.get("vulnerabilities") or [None])[0]
    if not v:
        return None
    s = nvd_slim(v["cve"])
    c = sw_db()
    try:
        vidx_put(c, s["id"], "nvd", s["modified"], s, {f"cpe:{':'.join(x[0].split(':')[3:5])}" for x in s["cpes"]})
        c.commit()
    finally:
        c.close()
    time.sleep(6)
    return s


def epss_pull():
    """FIRST's exploit odds for every CVE, every two days (about 3 MB)."""
    if time.time() - (sw_sync().get("epss_ts") or 0) < 2 * 86400 - 600:
        return 0
    _, raw, _ = fetch_bytes(EPSS_URL, 20_000_000, 120)
    text = gzip.decompress(raw).decode("utf-8", "replace")
    rows = []
    for line in text.splitlines():
        if line.startswith("CVE-"):
            f = line.split(",")
            try:
                rows.append((f[0], float(f[1]), float(f[2])))
            except (IndexError, ValueError):
                pass
    c = sw_db()
    try:
        c.execute("DELETE FROM sw_epss")
        c.executemany("INSERT OR REPLACE INTO sw_epss(cve, score, pct) VALUES(?,?,?)", rows)
        c.commit()
    finally:
        c.close()
    sw_sync_set(epss_ts=time.time(), epss_n=len(rows))
    return len(rows)


def epss_of(cves):
    if not cves:
        return {}
    c = sw_db()
    try:
        out = {}
        cv = list(cves)
        for i in range(0, len(cv), 500):
            q = cv[i:i + 500]
            out.update({r[0]: r[1] for r in c.execute(f"SELECT cve, score FROM sw_epss WHERE cve IN ({','.join('?' * len(q))})", q)})
        return out
    finally:
        c.close()


def eol_products():
    """endoflife.date's product list for the Pick box, kept a month."""
    k = kv_get("stack_eol_products") or {}
    if time.time() - (k.get("at") or 0) < 30 * 86400 and k.get("list"):
        return k["list"]
    d = json_get(EOL_API, 60, 4_000_000)
    lst = [{"name": p.get("name"), "label": p.get("label") or p.get("name"), "aliases": p.get("aliases") or [], "category": p.get("category") or ""}
           for p in d.get("result") or [] if p.get("name")]
    kv_set("stack_eol_products", {"at": time.time(), "list": lst})
    return lst


def eol_product(slug, fetch=True):
    """One endoflife.date product, kept a week."""
    if not slug:
        return None
    cache = kv_get("stack_eol") or {}
    x = cache.get(slug)
    if x and (time.time() - x.get("at", 0) < 7 * 86400 or not fetch):
        return x.get("d")
    if not fetch:
        return None
    try:
        d = json_get(f"{EOL_API}/{quote(slug)}", 60, 4_000_000).get("result") or {}
    except Exception as e:
        log(f"stack: endoflife.date {slug} not read ({e})")
        return (x or {}).get("d")
    keep = {"name": d.get("name"), "label": d.get("label"), "identifiers": d.get("identifiers") or [],
            "releases": [{k: r.get(k) for k in ("name", "label", "isEol", "eolFrom", "isMaintained", "latest", "releaseDate")} for r in d.get("releases") or []]}
    cache[slug] = {"at": time.time(), "d": keep}
    kv_set("stack_eol", cache)
    return keep


def eol_release(d, ver):
    """The release a version belongs to: the longest release name it starts with."""
    v = norm_ver(ver)
    if not d or not v:
        return None
    best = None
    for r in d.get("releases") or []:
        n = str(r.get("name") or "")
        if n and (v == n or v.startswith(n + ".") or v.startswith(n + "-") or v.startswith(n + " ")):
            if not best or len(n) > len(best["name"]):
                best = r
    return best


def feed_pull(url):
    """An advisory feed an item names: its entries, kept until the feed drops them."""
    from piquet.sources import parse_feed
    _, raw, _ = fetch_bytes(url, 5_000_000, 60)
    items = parse_feed(raw)[:60]
    fc = kv_get("stack_feeds") or {}
    fc[url] = {"at": time.time(), "items": [{"url": i.get("url"), "title": clean(i.get("title") or "")[:240], "ts": i.get("ts"),
                                             "text": clean(i.get("descr") or "")[:600]} for i in items]}
    kv_set("stack_feeds", fc)
    return len(items)


# ================================================================ findings
def level_for(match, kev, internet, score, epss, eol=None):
    """Its precedence: exploitation first, then odds and severity, the item's exposure deciding between them."""
    direct = match in ("exact", "likely")
    s, p = score or 0, epss or 0
    if eol:
        return "IMMEDIATE" if eol == "past" and internet else "PRIORITY"
    if kev and direct and internet:
        return "FLASH"
    if (kev and direct) or (internet and direct and (s >= 9 or p >= 0.5)):
        return "IMMEDIATE"
    if (s >= 7 and match == "exact") or (kev and match == "component") or p >= 0.5 or (internet and direct and s >= 7):
        return "PRIORITY"
    return "ROUTINE"


def fid(item, part, key):
    return hashlib.sha1(f"{item}\n{part}\n{key}".encode()).hexdigest()[:16]


def sw_findings(item=None, state=None, since=None):
    c = sw_db()
    try:
        q, a = "SELECT data FROM sw_findings WHERE 1=1", []
        if item:
            q += " AND item=?"
            a.append(item)
        if state:
            q += " AND state" + ("!='closed'" if state == "open" else "=?")
            if state != "open":
                a.append(state)
        if since:
            q += " AND (closed IS NULL OR closed>=?)"
            a.append(since)
        return [json.loads(r[0]) for r in c.execute(q, a)]
    finally:
        c.close()


def _f_put(c, f):
    f["upd"] = time.time()
    c.execute("INSERT OR REPLACE INTO sw_findings(id, item, grp, state, level, data, opened, closed, upd) VALUES(?,?,?,?,?,?,?,?,?)",
              (f["id"], f["item"], f["grp"], f["state"], f["level"], json.dumps(f), f.get("opened"), f.get("closed"), f["upd"]))


def hist(f, what, by="Piquet", note=""):
    f.setdefault("history", []).append({"t": time.time(), "what": what, "by": by, **({"note": note[:300]} if note else {})})
    f["history"] = f["history"][-40:]


def kev_index():
    from piquet.cip import official_data
    return {k["cve"]: k for k in (official_data() or {}).get("kev") or []}


GENERIC = {"server", "manager", "management", "application", "app", "software", "system", "service", "services", "the", "and", "for",
           "web", "client", "edition", "enterprise", "suite", "platform", "os", "linux", "firmware", "media", "network", "home"}


def _toks(s):
    return {t for t in re.findall(r"[a-z0-9]+", str(s or "").lower().replace("_", " ")) if len(t) >= 3 and t not in GENERIC}


def kev_names(it):
    """Whether a CISA KEV entry's vendor and product name this item."""
    vend, prod = (it.get("cpe") or ":").split(":", 1)
    mine = _toks(it.get("name")) | _toks(prod)
    vt = _toks(vend) | _toks(it.get("name"))
    def hit(k):
        kv_, kp = _toks(k.get("vendor")), _toks(k.get("product"))
        return bool(kv_ and kv_ <= vt | mine) and bool(kp & mine) if kp else False
    return hit


def sw_match():
    """Every item and part against the records held: findings opened, updated, closed by a newer version, and
    opened again when they got worse. Returns the ids of findings new this run."""
    kev = kev_index()
    items = sw_items()
    c = sw_db()
    try:
        cur = {r[0]: json.loads(r[1]) for r in c.execute("SELECT id, data FROM sw_findings")}
    finally:
        c.close()
    found = {}      # finding id -> fresh fields

    def recs(key):
        cc = sw_db()
        try:
            return [json.loads(r[0]) for r in cc.execute("SELECT v.data FROM sw_vidx x JOIN sw_vulns v ON v.id=x.id WHERE x.key=?", (key,))]
        finally:
            cc.close()

    def add(it, part, rec, hit, fixed, src, match_kind):
        key = cve_of(rec)
        f = fid(it["id"], part["n"] if part else "", key)
        prev = found.get(f)
        if prev and prev["src"] == "nvd" and src != "nvd":
            # NVD's own score and words, with the package's fixed version beside them.
            prev["fixed"] = prev["fixed"] or fixed
            return
        found[f] = {"id": f, "item": it["id"], "part": part["n"] if part else "", "pver": part["v"] if part else "", "key": key,
                    "rid": rec["id"], "src": src, "match": match_kind if hit == "exact" or match_kind == "component" else "likely",
                    "fixed": fixed or (prev or {}).get("fixed", ""), "score": rec.get("score") or (prev or {}).get("score"),
                    "title": rec.get("summary") or key, "details": rec.get("details", ""), "refs": rec.get("refs") or [],
                    "published": rec.get("published", ""), "nvd_kev": rec.get("kev", "")}

    for it in items:
        ver = norm_ver(it.get("version"))
        if it.get("cpe"):
            for rec in recs(f"cpe:{it['cpe']}"):
                if rec.get("src_status") == "Rejected":
                    continue
                hit, fixed = nvd_affects(rec, it["cpe"], ver)
                if hit:
                    add(it, None, rec, hit, fixed, "nvd", "exact")
        if it.get("eco") and it.get("pkg"):
            for rec in recs(f"osv:{eco_top(it['eco'])}:{it['pkg'].lower()}"):
                if rec.get("withdrawn"):
                    continue
                hit, fixed = osv_affects(rec, it["eco"], it["pkg"], ver)
                if hit:
                    add(it, None, rec, hit, fixed, "osv", "exact")
        for p in it.get("parts") or []:
            if not p.get("eco"):
                continue
            pv = norm_ver(p.get("v"))
            for rec in recs(f"osv:{eco_top(p['eco'])}:{p['n'].lower()}"):
                if rec.get("withdrawn"):
                    continue
                hit, fixed = osv_affects(rec, p["eco"], p["n"], pv)
                # A distro's record with no fix yet is routine noise unless it is exploited: kept, quiet.
                if hit:
                    add(it, p, rec, hit, fixed, "osv", "component" if it.get("kind") in ("container", "app", "firmware", "device") else "exact")
        # CISA's exploited list names products, not versions: NVD's record of the CVE says whether this version is in.
        nm = kev_names(it)
        for cve, k in kev.items():
            if not nm(k):
                continue
            f = fid(it["id"], "", cve)
            if f in found:
                continue
            rec = None
            if it.get("cpe"):
                rec = next((r for r in recs(f"cpe:{it['cpe']}") if r["id"] == cve), None)
            hit, fixed = (nvd_affects(rec, it["cpe"], ver) if rec else ("likely", ""))
            if rec and not hit:
                continue
            found[f] = {"id": f, "item": it["id"], "part": "", "pver": "", "key": cve, "rid": cve, "src": "kev",
                        "match": "exact" if hit == "exact" else "likely", "fixed": fixed, "score": (rec or {}).get("score"),
                        "title": k.get("name") or f"{k.get('vendor')} {k.get('product')}", "details": (rec or {}).get("details") or k.get("action", ""),
                        "refs": [f"https://nvd.nist.gov/vuln/detail/{cve}"], "published": k.get("added", ""), "nvd_kev": k.get("added", "")}
        # End of life: one standing finding per item.
        if it.get("eol"):
            d = eol_product(it["eol"], fetch=False)
            r = eol_release(d, ver)
            if r:
                eol_on = r.get("eolFrom") if isinstance(r.get("eolFrom"), str) else ""
                past = bool(r.get("isEol"))
                soon = not past and eol_on and eol_on <= (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%d")
                if past or soon:
                    f = fid(it["id"], "", "EOL:" + str(r.get("name")))
                    found[f] = {"id": f, "item": it["id"], "part": "", "pver": "", "key": "EOL", "rid": f"eol:{it['eol']}:{r.get('name')}", "src": "eol",
                                "match": "exact", "fixed": ((d.get("releases") or [{}])[0].get("latest") or {}).get("name", ""), "score": None,
                                "title": f"{d.get('label') or it['name']} {r.get('name')} {'reached end of life' if past else 'reaches end of life'}"
                                         + (f" on {eol_on}" if eol_on else ""),
                                "details": "No more security fixes for this release." if past else "Security fixes stop then.",
                                "refs": [f"https://endoflife.date/{it['eol']}"], "published": eol_on or "", "eol": "past" if past else "soon"}
        # Advisory feeds the reader gave this item: an entry naming the item and a security word.
        for url in it.get("feeds") or []:
            entries = ((kv_get("stack_feeds") or {}).get(url) or {}).get("items") or []
            words = _toks(it.get("name")) | _toks((it.get("cpe") or ":").split(":")[1])
            for e in entries:
                hay = f"{e['title']} {e['text']}".lower()
                if not re.search(r"\b(security|vulnerab\w*|cve-\d|advisory|exploit\w*|patch)\b", hay):
                    continue
                if words and not any(w in hay for w in words):
                    continue
                cve = CVE_RX.search(e["title"] + " " + e["text"])
                key = cve.group() if cve else "ADV:" + hashlib.sha1((e.get("url") or e["title"]).encode()).hexdigest()[:10]
                f = fid(it["id"], "", key)
                if f in found:
                    found[f]["refs"] = [e["url"]] + found[f]["refs"]
                    continue
                found[f] = {"id": f, "item": it["id"], "part": "", "pver": "", "key": key, "rid": e.get("url") or key, "src": "feed",
                            "match": "likely", "fixed": "", "score": 9.0 if re.search(r"\bcritical\b", hay) else None,
                            "title": e["title"], "details": e["text"], "refs": [e["url"]] if e.get("url") else [],
                            "published": datetime.fromtimestamp(e["ts"], UTC).strftime("%Y-%m-%d") if e.get("ts") else "", "advisory": True}
    epss = epss_of({x["key"] for x in found.values() if x["key"].startswith("CVE-")})
    by_item = {i["id"]: i for i in sw_items(all_=True)}
    now, new = time.time(), []
    c = sw_db()
    try:
        for f_id, x in found.items():
            it = by_item.get(x["item"]) or {}
            internet = it.get("exposure") == "internet"
            k = kev.get(x["key"])
            p = epss.get(x["key"])
            lvl = level_for(x["match"], bool(k or x.get("nvd_kev")), internet, x.get("score"), p, x.get("eol"))
            f = cur.get(f_id)
            fresh = {**x, "kev": {"added": k.get("added"), "due": k.get("due"), "ransomware": bool(k.get("ransomware")), "action": k.get("action", "")} if k
                     else ({"added": x["nvd_kev"]} if x.get("nvd_kev") else None), "epss": p, "level": lvl}
            if not f:
                f = {**fresh, "grp": f"{x['item']}|{x['part']}", "state": "new", "opened": now, "closed": None}
                hist(f, f"New: {x['match']} match on {it.get('name', '')}{' › ' + x['part'] if x['part'] else ''}")
                if f["kev"] or (p or 0) >= 0.5:
                    f["check"] = {"need": True, "done": [], "skip": ""}
                new.append(f_id)
                _f_put(c, f)
                continue
            was_kev, was_p, was_lvl = bool(f.get("kev")), f.get("epss") or 0, f.get("level")
            f.update({k2: v for k2, v in fresh.items() if k2 not in ("id",)})
            if f["state"] == "closed":
                why = ""
                if f.get("how") in SW_RAISABLE:
                    if fresh["kev"] and not was_kev:
                        why = "added to CISA's exploited list"
                    elif (p or 0) >= 0.5 > was_p:
                        why = f"exploit odds rose to {p:.2f}"
                    elif internet and (it.get("exposure_at") or 0) > (f.get("closed") or 0):
                        why = "its item is on the internet now"
                elif f.get("how") in ("patched", "updated"):
                    curv = norm_ver(x["pver"]) if x["part"] else norm_ver(it.get("version"))
                    if f.get("by") == "Piquet" or curv != f.get("closed_ver"):
                        why = "the version running is affected"
                if why:
                    f.update(state="new", closed=None, raised=why, how=None)
                    hist(f, f"Opened again: {why}")
                    new.append(f_id)
            elif lvl != was_lvl and SW_LEVELS.index(lvl) < SW_LEVELS.index(was_lvl or "ROUTINE"):
                hist(f, f"Raised to {lvl}")
                f.pop("pushed", None)
                new.append(f_id)
            if (f.get("kev") or (p or 0) >= 0.5) and not f.get("check"):
                f["check"] = {"need": True, "done": [], "skip": ""}
            _f_put(c, f)
        # Gone from the matches while open: a newer version (or a fix to the record) closed it.
        for f_id, f in cur.items():
            if f_id in found or f["state"] == "closed":
                continue
            it = by_item.get(f["item"]) or {}
            if it.get("retired"):
                continue
            curv = next((norm_ver(q.get("v")) for q in it.get("parts") or [] if q["n"] == f["part"]), None) if f["part"] else norm_ver(it.get("version"))
            f.update(state="closed", closed=now, how="patched", by="Piquet", closed_ver=curv)
            hist(f, f"Closed: no longer matches ({it.get('name', '')} {it.get('version', '')})")
            _f_put(c, f)
        c.commit()
    finally:
        c.close()
    return new


def sw_seen(ids, by="owner"):
    c = sw_db()
    try:
        for i in ids:
            r = c.execute("SELECT data FROM sw_findings WHERE id=?", (i,)).fetchone()
            if r:
                f = json.loads(r[0])
                if f["state"] == "new":
                    f["state"] = "seen"
                    hist(f, "Seen", by)
                    _f_put(c, f)
        c.commit()
    finally:
        c.close()
    return {"ok": True}


def sw_check(i, step, on=True, skip="", by="owner"):
    c = sw_db()
    try:
        r = c.execute("SELECT data FROM sw_findings WHERE id=?", (i,)).fetchone()
        if not r:
            raise LookupError("No such finding.")
        f = json.loads(r[0])
        ck = f.setdefault("check", {"need": True, "done": [], "skip": ""})
        if step in SW_CHECK_STEPS:
            ck["done"] = sorted(set(ck["done"]) | {step}) if on else [x for x in ck["done"] if x != step]
            hist(f, f"{'Done' if on else 'Undone'}: {SW_CHECK_STEPS[step]}", by)
        if skip:
            ck["skip"] = clean(skip)[:300]
            hist(f, "Check skipped", by, skip)
        _f_put(c, f)
        c.commit()
        return f
    finally:
        c.close()


def sw_close(ids, how, note="", version="", by="owner", force=False):
    """Close findings: patched or updated (with the version now running, which goes on the item), mitigated,
    accepted risk or not affected (each with a reason), or discontinued (the item leaves the stack)."""
    if how not in SW_CLOSE:
        raise ValueError("Close it as patched, updated, mitigated, accepted risk, not affected or discontinued.")
    note = clean(note or "")[:300]
    if how in SW_NOTE_NEEDED and not note:
        raise ValueError(f"Say why it is {SW_CLOSE[how].lower()}.")
    if how == "discontinued" and not force:
        items = {f["item"] for f in sw_findings() if f["id"] in ids}
        for iid in items:
            sw_item_retire(iid, note or "Discontinued", by)
        return {"ok": True, "closed": len(ids)}
    c = sw_db()
    out = 0
    try:
        for i in ids:
            r = c.execute("SELECT data FROM sw_findings WHERE id=?", (i,)).fetchone()
            if not r:
                continue
            f = json.loads(r[0])
            if f["state"] == "closed":
                continue
            ck = f.get("check") or {}
            if how in ("patched", "updated") and ck.get("need") and not force and len(ck.get("done") or []) < len(SW_CHECK_STEPS) and not ck.get("skip"):
                raise ValueError("Exploitation was reported: tick the checks, or skip them with a reason, before closing it as patched.")
            f.update(state="closed", closed=time.time(), how=how, by=by, note=note)
            if version:
                f["closed_ver"] = norm_ver(version)
            else:
                it = sw_item(f["item"]) or {}
                f["closed_ver"] = norm_ver(f.get("pver")) if f["part"] else norm_ver(it.get("version"))
            hist(f, f"Closed: {SW_CLOSE[how]}" + (f" ({version})" if version else ""), by, note)
            _f_put(c, f)
            out += 1
        c.commit()
    finally:
        c.close()
    if how in ("patched", "updated") and version:
        # The new version goes on the item (or the part), so the next match sees it.
        for iid in {f["item"] for f in sw_findings() if f["id"] in ids}:
            it = sw_item(iid)
            parts = {f["part"] for f in sw_findings(item=iid) if f["id"] in ids and f["part"]}
            if not it:
                continue
            if parts:
                for p in it.get("parts") or []:
                    if p["n"] in parts:
                        p["v"] = version
                _item_put(it)
            else:
                sw_item_save({"id": iid, "version": version, "host": it.get("host")})
    return {"ok": True, "closed": out}


def sw_reopen(i, by="owner"):
    c = sw_db()
    try:
        r = c.execute("SELECT data FROM sw_findings WHERE id=?", (i,)).fetchone()
        if not r:
            raise LookupError("No such finding.")
        f = json.loads(r[0])
        f.update(state="seen", closed=None, how=None)
        hist(f, "Opened again", by)
        _f_put(c, f)
        c.commit()
        return f
    finally:
        c.close()


# ---- news about a finding: reports Piquet already holds that name its CVE
def sw_news(fs):
    want = [f for f in fs if f["state"] != "closed" and f["key"].startswith("CVE-") and f["level"] in ("FLASH", "IMMEDIATE", "PRIORITY")][:40]
    if not want:
        return
    since = time.time() - 30 * 86400
    c = db()
    try:
        cc = sw_db()
        for f in want:
            rows = c.execute("SELECT url, title, source, published FROM articles WHERE published>? AND source NOT IN ('NVD','CISA KEV') "
                             "AND (title LIKE ? OR lede LIKE ?) ORDER BY published DESC LIMIT 4", (since, f"%{f['key']}%", f"%{f['key']}%")).fetchall()
            news = [{"url": r[0], "title": r[1], "source": r[2], "ts": r[3]} for r in rows]
            if news != f.get("news"):
                f["news"] = news
                if any(re.search(r"\b(exploit\w*|in the wild|attack\w*|compromis\w*|breach\w*)\b", (n["title"] or "").lower()) for n in news) and not f.get("check"):
                    f["check"] = {"need": True, "done": [], "skip": ""}
                    hist(f, "Exploitation reported in the news")
                _f_put(cc, f)
        cc.commit()
        cc.close()
    finally:
        c.close()


# ---- pushes
def sw_push(new_ids):
    """New findings at the levels the reader picked, one push for each item and part; Routine once a day."""
    cfg = sw_cfg()["push"]
    if not cfg["on"] or not cfg["levels"]:
        return 0
    from piquet.notify import dossiers, deliver, wants, heading
    ds = [d for d in dossiers() if d["active"] and d["topic"] and (d["id"] in cfg["dossiers"] if cfg["dossiers"] else wants(d, "alert"))]
    if not ds:
        return 0
    fs = [f for f in sw_findings(state="open") if f["id"] in set(new_ids) and f["level"] in cfg["levels"] and f["level"] != "ROUTINE" and not f.get("pushed")]
    items = {i["id"]: i for i in sw_items(all_=True)}
    groups = {}
    for f in fs:
        groups.setdefault(f["grp"], []).append(f)
    sent = 0
    for g, xs in groups.items():
        xs.sort(key=lambda f: SW_LEVELS.index(f["level"]))
        top, it = xs[0], items.get(xs[0]["item"]) or {}
        what = f"{it.get('name', '')}" + (f" › {top['part']}" if top["part"] else "")
        title = f"STACK: {what}: " + (top["title"][:70] if len(xs) == 1 else f"{len(xs)} vulnerabilities")
        lines = [f"{it.get('name', '')} {it.get('version', '')} on {sw_host_name(it.get('host'))}" + (f" · {SW_EXPOSURE.get(it.get('exposure'), '')}" if it.get("exposure") else "")]
        for f in xs[:6]:
            lines.append(f"{f['level']} {f['key']}" + (" · exploited (CISA KEV)" if f.get("kev") else "") + (f" · EPSS {f['epss']:.2f}" if f.get("epss") else "")
                         + (f" · fix {f['fixed']}" if f.get("fixed") else ""))
        if len(xs) > 6:
            lines.append(f"and {len(xs) - 6} more")
        url = (top.get("refs") or [None])[0]
        for d in ds:
            try:
                deliver(d, "alert", title if d["format"]["heading"] == "plain" else heading(d, title, top["level"]), "\n".join(lines), url,
                        priority="urgent" if top["level"] == "FLASH" else "high", pkey="flash" if top["level"] == "FLASH" else "immediate" if top["level"] == "IMMEDIATE" else "other")
                sent += 1
            except Exception as e:
                log(f"stack push to {d['name']}: {e}")
        c = sw_db()
        try:
            for f in xs:
                f["pushed"] = time.time()
                hist(f, "Pushed")
                _f_put(c, f)
            c.commit()
        finally:
            c.close()
    # Routine: one line a day, counts only.
    if "ROUTINE" in cfg["levels"]:
        day = datetime.now(zone(TZ_NAME)).strftime("%Y-%m-%d")
        if kv_get("stack_digest") != day:
            rs = [f for f in sw_findings(state="open") if f["level"] == "ROUTINE" and not f.get("pushed")]
            if rs:
                body = "\n".join(f"{(items.get(f['item']) or {}).get('name', '')}{' › ' + f['part'] if f['part'] else ''}: {f['key']}" for f in rs[:15])
                for d in ds:
                    try:
                        deliver(d, "alert", f"STACK: {len(rs)} routine findings", body + (f"\nand {len(rs) - 15} more" if len(rs) > 15 else ""), None, pkey="other")
                        sent += 1
                    except Exception as e:
                        log(f"stack digest to {d['name']}: {e}")
                c = sw_db()
                try:
                    for f in rs:
                        f["pushed"] = time.time()
                        _f_put(c, f)
                    c.commit()
                finally:
                    c.close()
            kv_set("stack_digest", day)
    return sent


def sw_host_name(hid):
    if hid == "self":
        return "piquet (this machine)"
    return next((h["name"] for h in sw_hosts() if h["id"] == hid), hid or "")


# ================================================================ the cycle
def sw_active():
    return bool(sw_cfg()["self"] or sw_items())


def sw_every():
    return sw_cfg()["every"] * 3600


def stack_cycle():
    """Read what changed for the stack, match it, push what is new."""
    errs, n = [], 0
    try:
        sw_self_inventory()
    except Exception as e:
        errs.append(f"this machine's packages: {e}")
    items = sw_items()
    try:
        eol_products()
    except Exception as e:
        errs.append(f"endoflife.date: {e}")
    for slug in sorted({i["eol"] for i in items if i.get("eol")}):
        eol_product(slug)
    try:
        epss_pull()
    except Exception as e:
        errs.append(f"EPSS: {e}")
    ecos = sw_ecosystems()
    online = []
    for top, pkgs in sorted(ecos.items()):
        if eco_bulk(top):
            try:
                n += osv_bulk_pull(top, pkgs)
            except Exception as e:
                errs.append(f"OSV {top}: {e}")
        elif sw_cfg()["bulk_ok"] or OSV_SIZES.get(top, 9999) > sw_cfg()["bulk_mb"]:
            for it in items:
                if it.get("eco") and eco_top(it["eco"]) == top and it.get("pkg"):
                    online.append((it["eco"], it["pkg"], norm_ver(it.get("version")) or ""))
                for p in it.get("parts") or []:
                    if eco_top(p.get("eco")) == top:
                        online.append((p["eco"], p["n"], norm_ver(p.get("v")) or ""))
    if online:
        try:
            n += osv_online(sorted(set(online)))
        except Exception as e:
            errs.append(f"OSV API: {e}")
    for cpe in sorted({i["cpe"] for i in items if i.get("cpe")}):
        try:
            n += nvd_pull(cpe)
        except Exception as e:
            errs.append(f"NVD {cpe}: {e}")
    for url in sorted({u for i in items for u in i.get("feeds") or []}):
        try:
            feed_pull(url)
        except Exception as e:
            errs.append(f"feed {urlparse(url).netloc}: {e}")
    # Exploited CVEs naming an item with no NVD product: their own record, to check the version.
    kev = kev_index()
    for it in items:
        if it.get("cpe"):
            continue
        nm = kev_names(it)
        for cve, k in list(kev.items()):
            if nm(k):
                try:
                    nvd_one(cve)
                except Exception as e:
                    errs.append(f"NVD {cve}: {e}")
                    break
    new = sw_match()
    sw_news(sw_findings(state="open"))
    sent = sw_push(new)
    sw_sync_set(at=time.time(), errors=errs[:12])
    record("pull", "stack", "fail" if errs and not n and not new else "ok",
           f"Stack Watch: {len(new)} new finding{'s' * (len(new) != 1)}, {n} records read" + (f", {sent} pushes" if sent else "")
           + (f"; {len(errs)} problems" if errs else ""), "\n".join(errs))
    return len(new)


# ================================================================ views
def sw_counts(fs=None):
    fs = sw_findings(state="open") if fs is None else fs
    out = {k: 0 for k in SW_LEVELS}
    for f in fs:
        if f["state"] != "closed":
            out[f["level"]] = out.get(f["level"], 0) + 1
    return out


def sw_status(counts):
    if counts.get("FLASH") or counts.get("IMMEDIATE"):
        return "act" if counts.get("FLASH") else "attention"
    return "watch" if counts.get("PRIORITY") else "clear"


def sw_groups(fs, items):
    """Findings as the page shows them: one row for each item and part, its worst level first."""
    g = {}
    for f in fs:
        g.setdefault(f["grp"], []).append(f)
    out = []
    for k, xs in g.items():
        xs.sort(key=lambda f: (SW_LEVELS.index(f["level"]), -(f.get("epss") or 0), -(f.get("score") or 0)))
        it = items.get(xs[0]["item"]) or {}
        fixes = sorted({f["fixed"] for f in xs if f.get("fixed")}, key=functools.cmp_to_key(lambda a, b: vcmp(a, b, (it.get("eco") or ""))))
        out.append({"grp": k, "item": xs[0]["item"], "part": xs[0]["part"], "pver": xs[0].get("pver", ""), "name": it.get("name", ""),
                    "version": it.get("version", ""), "host": it.get("host", ""), "host_name": sw_host_name(it.get("host")),
                    "exposure": it.get("exposure", ""), "level": xs[0]["level"], "match": xs[0]["match"], "n": len(xs),
                    "kev": any(f.get("kev") for f in xs), "new": any(f["state"] == "new" for f in xs),
                    "fix": fixes[-1] if fixes else "", "opened": min(f["opened"] for f in xs), "closed": max((f.get("closed") or 0) for f in xs),
                    "how": xs[0].get("how"), "title": xs[0]["title"] if len(xs) == 1 else f"{len(xs)} vulnerabilities, worst {xs[0]['key']}",
                    "check": any((f.get("check") or {}).get("need") for f in xs), "ids": [f["id"] for f in xs]})
    out.sort(key=lambda r: (SW_LEVELS.index(r["level"]), -r["opened"]))
    return out


def sw_view(tab="findings"):
    items = sw_items(all_=True)
    by = {i["id"]: i for i in items}
    live = [i for i in items if not i.get("retired")]
    openf = sw_findings(state="open")
    counts = sw_counts(openf)
    hosts = ([{"id": "self", "name": "piquet (this machine)", "self": True}] if sw_cfg()["self"] else []) + [
        {k: v for k, v in h.items() if k != "token"} for h in sw_hosts()]
    sync = sw_sync()
    month = time.time() - 30 * 86400
    closed = [f for f in sw_findings(state="closed") if (f.get("closed") or 0) >= month]
    out = {"counts": counts, "status": sw_status(counts), "closed30": len(closed), "hosts": hosts,
           "items": [{k: v for k, v in i.items() if k != "parts"} | {"nparts": len(i.get("parts") or []),
                     "open": sum(1 for f in openf if f["item"] == i["id"]),
                     "worst": min((f["level"] for f in openf if f["item"] == i["id"]), key=SW_LEVELS.index, default="")} for i in live],
           "groups": sw_groups(openf, by), "cfg": sw_cfg(), "kinds": SW_KINDS, "exposures": SW_EXPOSURE, "close": SW_CLOSE,
           "checked": sync.get("at"), "errors": sync.get("errors") or [], "next": (sync.get("at") or 0) + sw_every() if sync.get("at") else None,
           "pending_bulk": sorted(t for t in sw_ecosystems() if not sw_cfg()["bulk_ok"] and OSV_SIZES.get(t, 9999) <= sw_cfg()["bulk_mb"]),
           "self": kv_get("stack_self") or {}}
    if tab == "history":
        allc = sorted(sw_findings(state="closed"), key=lambda f: -(f.get("closed") or 0))[:400]
        out["history"] = [{"id": f["id"], "closed": f.get("closed"), "key": f["key"], "title": f["title"], "item": (by.get(f["item"]) or {}).get("name", ""),
                           "part": f["part"], "host_name": sw_host_name((by.get(f["item"]) or {}).get("host")), "how": f.get("how"), "by": f.get("by"),
                           "note": f.get("note", ""), "closed_ver": f.get("closed_ver"), "level": f["level"], "opened": f.get("opened"),
                           "raised": f.get("raised")} for f in allc]
        days = {}
        for f in allc:
            if f.get("opened") and f.get("closed"):
                days.setdefault(f["level"], []).append((f["closed"] - f["opened"]) / 86400)
        out["ttc"] = {k: round(sorted(v)[len(v) // 2], 1) for k, v in days.items()}
        out["retired"] = [{"id": i["id"], "name": i["name"], "version": i.get("version", ""), "retired": i["retired"], "note": i.get("retired_note", "")}
                          for i in items if i.get("retired")]
    return out


def sw_group(grp):
    """One row's findings in full, for its detail panel."""
    fs = [f for f in sw_findings() if f["grp"] == grp]
    if not fs:
        raise LookupError("No such finding.")
    it = sw_item(fs[0]["item"]) or {}
    fs.sort(key=lambda f: (f["state"] == "closed", SW_LEVELS.index(f["level"]), -(f.get("epss") or 0)))
    return {"item": {k: v for k, v in it.items() if k != "parts"}, "host_name": sw_host_name(it.get("host")), "findings": fs, "steps": SW_CHECK_STEPS}


def sw_item_view(iid):
    it = sw_item(iid)
    if not it:
        raise LookupError("No such item.")
    out = dict(it)
    out["parts"] = (it.get("parts") or [])[:300]
    out["nparts"] = len(it.get("parts") or [])
    out["releases"] = eol_versions(it["eol"]) if it.get("eol") and eol_product(it["eol"], fetch=False) else []
    return out


def sw_widget():
    """What the widget, the kiosk board and the Display slide show."""
    openf = sw_findings(state="open")
    counts = sw_counts(openf)
    items = {i["id"]: i for i in sw_items(all_=True)}
    groups = sw_groups(openf, items)
    hosts = {}
    for i in items.values():
        if i.get("retired"):
            continue
        h = hosts.setdefault(i.get("host") or "", {"id": i.get("host"), "name": sw_host_name(i.get("host")), "items": 0, "counts": {k: 0 for k in SW_LEVELS}})
        h["items"] += 1
    for f in openf:
        h = hosts.get((items.get(f["item"]) or {}).get("host") or "")
        if h:
            h["counts"][f["level"]] += 1
    closed = sorted((f for f in sw_findings(state="closed") if (f.get("closed") or 0) > time.time() - 7 * 86400), key=lambda f: -f["closed"])[:3]
    return {"counts": counts, "status": sw_status(counts), "checked": sw_sync().get("at"), "hosts": list(hosts.values()),
            "top": [{k: g[k] for k in ("level", "name", "part", "version", "fix", "kev", "title", "host_name", "n")} for g in groups[:8]],
            "closed": [{"title": (items.get(f["item"]) or {}).get("name", "") + (f" › {f['part']}" if f["part"] else ""), "how": f.get("how"), "at": f["closed"]} for f in closed],
            "nitems": sum(h["items"] for h in hosts.values())}


def sw_display():
    """The Display's Stack Watch slide: only while something is open, unless set to always (or off)."""
    mode = sw_cfg()["slide"]
    if mode == "off" or not sw_active():
        return None
    w = sw_widget()
    if mode == "open" and not any(w["counts"][k] for k in ("FLASH", "IMMEDIATE", "PRIORITY")):
        return None
    return w


def sw_estimate():
    """The first read's downloads and a month's, for the estimate before Check now and the tour."""
    lines, month = [], 0.0
    sync = sw_sync()
    if time.time() - (sync.get("epss_ts") or 0) > 2 * 86400:
        lines.append({"label": "Exploit odds (FIRST EPSS)", "mb": 3.0, "basis": "estimate"})
    month += 3.0 * 15
    for top in sorted(sw_ecosystems()):
        mb = OSV_SIZES.get(top, 50)
        if mb <= sw_cfg()["bulk_mb"]:
            if not (sync.get("osv_at") or {}).get(top):
                lines.append({"label": f"OSV {top}, whole list (kept here)", "mb": float(mb), "basis": "estimate"})
            month += 0.5 * 30 / max(1, sw_cfg()["every"]) * 4
        else:
            lines.append({"label": f"OSV {top}, asked per package", "mb": 0.5, "basis": "estimate"})
            month += 0.5 * 30 * 24 / sw_cfg()["every"] / 4
    for cpe in sorted({i["cpe"] for i in sw_items() if i.get("cpe")}):
        if not (sync.get("nvd_at") or {}).get(cpe):
            lines.append({"label": f"NVD records for {cpe.replace(':', ' ')}", "mb": 1.0, "basis": "estimate"})
        month += 0.05 * 30 * 24 / sw_cfg()["every"]
    if not lines:
        lines.append({"label": "What changed since the last check", "mb": 0.3, "basis": "estimate"})
    return {"title": "Stack Watch", "lines": lines, "mb": round(sum(x["mb"] for x in lines), 2), "month_gb": round(month / 1000, 3)}


# ================================================================ the page's requests
def sw_api_get(p, g, base=""):
    """(status, body, content type) for a GET under /api/stack."""
    if p == "/api/stack":
        return 200, sw_view(g("tab") or "findings"), None
    if p == "/api/stack/group":
        return 200, sw_group(g("grp")), None
    if p == "/api/stack/item":
        return 200, sw_item_view(g("id")), None
    if p == "/api/stack/search":
        return 200, {"items": sw_catalog_search(g("q"))}, None
    if p == "/api/stack/versions":
        return 200, {"releases": eol_versions(re.sub(r"[^a-z0-9._-]", "", g("eol").lower()))}, None
    if p == "/api/stack/widget":
        return 200, sw_widget(), None
    if p == "/api/stack/script":
        return 200, sw_script(g("host"), base), "text/plain; charset=utf-8"
    return 404, {"error": "Not found"}, None


def sw_api_post(p, b, by="owner"):
    if p == "/api/stack/host/save":
        h = sw_host_save(b)
        return {k: v for k, v in h.items() if k != "token"}
    if p == "/api/stack/host/delete":
        return sw_host_delete(str(b.get("id") or ""))
    if p == "/api/stack/item/save":
        return sw_item_save(b)
    if p == "/api/stack/item/retire":
        return sw_item_retire(str(b.get("id") or ""), clean(str(b.get("note") or "")), by)
    if p == "/api/stack/item/restore":
        return sw_item_restore(str(b.get("id") or ""))
    if p == "/api/stack/import/preview":
        r = sw_import_read(b.get("file"), b.get("text"), b.get("distro"), b.get("release"))
        return {"kind": r["kind"], "items": r["items"][:200], "parts": len(r["parts"]), "sample": r["parts"][:12], "name": r.get("name") or "", "version": r.get("version") or ""}
    if p == "/api/stack/import/save":
        return sw_import_save(b)
    if p == "/api/stack/cfg":
        return sw_cfg_save(b)
    ids = [str(x) for x in (b.get("ids") or [])][:500]
    if p == "/api/stack/seen":
        return sw_seen(ids, by)
    if p == "/api/stack/close":
        return sw_close(ids, str(b.get("how") or ""), str(b.get("note") or ""), str(b.get("version") or ""), by)
    if p == "/api/stack/check":
        return sw_check(str(b.get("id") or ""), str(b.get("step") or ""), b.get("on", True) is not False, str(b.get("skip") or ""), by)
    if p == "/api/stack/reopen":
        return sw_reopen(str(b.get("id") or ""), by)
    raise LookupError("Not found")


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
