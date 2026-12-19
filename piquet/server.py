"""The web server every page talks to, and main(): what each `python3 intel.py` command does.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, csv, gzip, hashlib, html, ipaddress, json, math, os, re, secrets, signal, socket, sys, threading, time, traceback, zipfile
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.cip import *  # noqa: F401,F403
from piquet.pages import *  # noqa: F401,F403
from piquet.reports import *  # noqa: F401,F403
from piquet.notify import *  # noqa: F401,F403
from piquet.settings import *  # noqa: F401,F403
from piquet.briefs import *  # noqa: F401,F403
from piquet.editions import *  # noqa: F401,F403
from piquet.traces import *  # noqa: F401,F403
from piquet.fingerprints import *  # noqa: F401,F403
from piquet.profiles import *  # noqa: F401,F403
from piquet.acled import *  # noqa: F401,F403
from piquet.provinces import *  # noqa: F401,F403
from piquet.balance import *  # noqa: F401,F403
from piquet.strikes import *  # noqa: F401,F403
from piquet.signals import *  # noqa: F401,F403
from piquet.encounters import *  # noqa: F401,F403
from piquet.ecreaders import *  # noqa: F401,F403
from piquet.advisor import *  # noqa: F401,F403
from piquet.turnover import *  # noqa: F401,F403
from piquet.system import *  # noqa: F401,F403
from piquet.scheduler import *  # noqa: F401,F403
from piquet.baseplan import *  # noqa: F401,F403
from piquet.mapstudio import *  # noqa: F401,F403
from piquet.graphics import *  # noqa: F401,F403
from piquet.gfxpush import *  # noqa: F401,F403
from piquet.chatbots import *  # noqa: F401,F403
from piquet.encyclopedia import *  # noqa: F401,F403
from piquet.encpages import *  # noqa: F401,F403
from piquet.encscopes import *  # noqa: F401,F403
from piquet.encstory import *  # noqa: F401,F403
from piquet.proseissue import *  # noqa: F401,F403
from piquet.desktop import *  # noqa: F401,F403
from piquet.prosestudio import *  # noqa: F401,F403
from piquet.browse import *  # noqa: F401,F403
from piquet.symbols import *  # noqa: F401,F403
from piquet.inventory import *  # noqa: F401,F403
from piquet.instance import *  # noqa: F401,F403
from piquet.acceptance import *  # noqa: F401,F403
from piquet.access import *  # noqa: F401,F403
from piquet.stack import *  # noqa: F401,F403
from piquet.displays import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ server

def picture_query(q, p):
    """Filter, tailor, sort and page the event list on the server, so a phone gets one page."""
    g = lambda k, d="": q.get(k, [d])[0]
    hours = max(1, as_int(g("hours"), 24))
    cut = time.time() - hours * 3600
    lvl, reg, top, grp = min(3, max(0, as_int(g("lvl"), 3))), g("reg"), g("topic"), g("grp")
    mins, sort, words = max(1, as_int(g("mins"), 1)), g("sort", "score"), g("q").lower().split()
    cats = set(filter(None, g("cats").split(",")))
    wonly, mine = g("wire") == "1", g("mine") == "1"
    my = REG.mine() if g("mysrc") == "1" else None
    pic = dict(PICTURE)  # one consistent copy, even if a pull swaps the picture mid-request
    idx, hay = pic.get("index", {}), pic.get("hay", {})
    base = [s for s in pic.get("slim", []) if s["last_seen"] >= cut]
    facets = {"regions": Counter(), "cats": Counter(), "levels": Counter()}
    rows = []
    for s in base:
        facets["levels"][s["level"]] += 1
        if LEVELS.index(s["level"]) > lvl or (s["n_sources"] < mins and not top and not (wonly and s["wire"])
                                                 and not (my is not None and my & set(s["sources"]))):
            continue
        if top and top not in (s.get("topics") or []):
            continue
        if wonly and not s["wire"]:
            continue
        if my is not None and not my & set(s["sources"]):
            continue
        if reg and reg not in s["regions"]:
            continue
        if grp and grp not in (s.get("groups") or []):
            continue
        if cats and not cats & set(s["categories"]):
            continue
        if words:
            text = " ".join([s["headline"], *s["sources"], *s["countries"], *s["entities"], *s["titles"]]).lower()
            if not all(w in text for w in words):
                continue
        r = idx.get(s["id"])
        t = tailor(r, p, hay.get(s["id"], "")) if r else None
        if mine and not (t and (t["local"] or t["pri"] or t["reg"])):
            continue
        facets["regions"].update(s["regions"])
        facets["cats"].update(s["categories"])
        rows.append(dict(s, you=t))
    if sort == "new":
        rows.sort(key=lambda r: -r["last_seen"])
    elif sort == "src":
        rows.sort(key=lambda r: -r["n_sources"])
    elif sort == "rising":
        rows.sort(key=lambda r: -(r["recent"] / max(1, r["n_reports"]) * math.log2(1 + r["n_sources"])))
    elif sort == "mine" or mine:
        rows.sort(key=lambda r: (-(r["score"] + (r["you"] or {}).get("boost", 0)), -r["last_seen"]))
    off, lim = max(0, as_int(g("offset"), 0)), min(500, max(1, as_int(g("limit"), 60)))
    page = [{k: v for k, v in r.items() if k != "titles"} for r in rows[off:off + lim]]
    kpi = {"events": len(base), "shown": len(rows),
           "flash": facets["levels"]["FLASH"], "immediate": facets["levels"]["IMMEDIATE"],
           "priority": facets["levels"]["PRIORITY"],
           "sources": len({x for s in base for x in s["sources"]}),
           "recent": sum(s["recent"] for s in base)}
    return {"generated": pic.get("generated"), "total": len(rows), "offset": off, "clusters": page,
            "facets": {k: dict(v.most_common()) for k, v in facets.items()}, "kpi": kpi}


def war_view(p):
    w = PICTURE.get("war", {"theaters": [], "other": []})
    cv = cip_data()
    rows = db().execute("SELECT data FROM wire ORDER BY ts DESC LIMIT 6").fetchall()
    wires = [json.loads(d) for (d,) in rows]
    out = []
    try:
        deps = dep_all()
    except Exception as e:
        log(f"War Room: deployments left out ({e})")
        deps = []
    uc = kv_get("ucdp") or {}
    for t in w["theaters"]:
        t = dict(t)
        t["forces"] = theater_forces(t["id"], deps)
        rx = compile_terms(t["countries"] + [n for n in t.get("countries", [])])
        t["wire"] = [{"label": it["label"], "text": it["text"][:400], "analyst": it.get("analyst", ""),
                      "ts": wr["ts"], "url": wr["url"]}
                     for wr in wires for it in wr.get("items", []) if rx.search(it["label"] + " " + it["text"][:200])][:4]
        t["cip"] = [i for i in cv.get("items", []) if i.get("s2") and i.get("country") in t["countries"]][:8]
        t["tracks"], t["stats"], t["n_tracks"] = theater_tracks(t["id"], time.time() - 36 * 3600, 12)
        t["battle"] = battle_totals(t["id"])
        t["commands"] = com_badges(t)
        t["cfr"] = cfr_match(next((x for x in load_theaters() if x["id"] == t["id"]), t))
        u = ucdp_theater(next((x for x in load_theaters() if x["id"] == t["id"]), t), uc)
        t["ucdp"] = dict(u, points=[], line=ucdp_line(u)) if u else None
        out.append(t)
    pins = card_pins("war")
    for t in out:
        t["pin"] = pins.get(t["id"])
    shown = pin_order([t for t in out if t.get("n_events") or t.get("n_tracks") or t["id"] in pins], "war")
    out = shown + [t for t in out if t not in shown]
    return {"generated": PICTURE.get("generated"), "theaters": out, "other": w.get("other", []), "trackers": tracker_status()}


def theater_events(tid, p):
    t = next((x for x in PICTURE.get("war", {}).get("theaters", []) if x["id"] == tid), None)
    if not t:
        return None
    idx, hay = PICTURE.get("index", {}), PICTURE.get("hay", {})
    return dict(t, events=[card(idx[i], tailor(idx[i], p, hay.get(i, ""))) for i in t["ids"] if i in idx], commands=com_badges(t),
                cfr=cfr_match(next((x for x in load_theaters() if x["id"] == tid), t)), defcon=DEFCON_MAP, ucdp=ucdp_view(tid), season=theater_season(tid))


def ucdp_view(tid):
    t = next((x for x in load_theaters() if x["id"] == tid), None)
    u = ucdp_theater(t) if t else None
    return dict(u, points=u["points"][:200], line=ucdp_line(u)) if u else None


# Names that only resolve inside a home network, mDNS or a tailnet, never on the public internet.
LOCAL_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".ts.net")
FORMATS = ("json", "txt", "md", "html")
STATIC_KEPT = {}   # path -> ((mtime, size), etag, raw, gzipped): Piquet's own code and look, compressed once
STATIC = {"/logo.svg": ("logo.svg", "image/svg+xml"), "/logo.png": ("logo.png", "image/png"),
          "/favicon.svg": ("favicon.svg", "image/svg+xml"), "/favicon.png": ("favicon.png", "image/png"), "/decode": ("decode.html", "text/html"),
          "/decode.html": ("decode.html", "text/html"),
          "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"), "/icon-192.png": ("icon-192.png", "image/png"),
          "/icon-512.png": ("icon-512.png", "image/png"), "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/boot-still.webp": ("boot-still.webp", "image/webp"), "/loader.webp": ("loader.webp", "image/webp"),
          "/loader-still.png": ("loader-still.png", "image/png")}
# No page here may be framed by another site, load scripts from elsewhere, or tell a news site
# which address it was opened from (the access key can sit in that address).
# What a device other than this computer sees before it signs in: the boot screen, the logo coming into focus,
# with the key field under it. Nothing else of Piquet is served until the key is right. The key is set on this
# computer under Devices, Access key. The signed-in page skips its own boot screen (pqin), so it is seen once.
SIGNIN_PAGE = """<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Piquet</title><link rel=icon href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="manifest" href="/manifest.webmanifest">
<meta name=theme-color content="#0B0E14"><meta name=apple-mobile-web-app-capable content=yes><meta name=apple-mobile-web-app-title content=Piquet><style>
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-content:center;justify-items:center;gap:26px;padding:24px 16px;background:#04070C;color:#E6E9EE;font:16px/1.5 system-ui,sans-serif}
img{width:min(620px,86vw);height:auto;animation:focus 1.8s cubic-bezier(.2,.7,.2,1) both}form{width:min(340px,100%);display:grid;gap:10px;opacity:0;animation:in .8s ease 1.4s forwards}
input,button{font:inherit;width:100%;padding:11px 14px;border-radius:8px;border:1px solid #2A313C;background:rgba(255,255,255,.04);color:inherit;text-align:center;letter-spacing:.08em}
#nk{display:grid;gap:10px}#nk[hidden],input[hidden]{display:none}input:focus{outline:2px solid #E5484D;outline-offset:1px}button{background:#E6E9EE;color:#04070C;border:0;cursor:pointer;font-weight:650;letter-spacing:.2em;text-transform:uppercase;font-size:13px}
button:disabled{opacity:.5;cursor:default}p{margin:0;min-height:1.5em;text-align:center;font-size:14px;color:#9AA3B2}p.bad{color:#FF6B6E}
.wel{width:min(460px,100%);text-align:center;display:grid;gap:6px}.wel h1{margin:0;font:650 20px/1.3 system-ui,sans-serif;letter-spacing:.04em}.wel div{color:#C9CFD8;font-size:15px;white-space:pre-line}
#rq{width:min(340px,100%);display:grid;gap:10px;opacity:0;animation:in .8s ease 1.6s forwards}#rq[hidden],#f[hidden]{display:none}textarea,select{font:inherit;width:100%;padding:10px 12px;border-radius:8px;border:1px solid #2A313C;background:rgba(255,255,255,.04);color:inherit}
textarea{min-height:80px;resize:vertical}.or{font-size:12px;color:#6B7585;text-align:center;letter-spacing:.2em;text-transform:uppercase}#rq button{background:transparent;color:#E6E9EE;border:1px solid #2A313C}
@keyframes in{to{opacity:1}}@keyframes focus{from{filter:blur(22px);opacity:.2;transform:scale(1.04)}to{filter:blur(0);opacity:1;transform:none}}@media (prefers-reduced-motion:reduce){form,img{animation:none;opacity:1}}</style></head>
<body><img src="/boot-still.webp" alt="Piquet">{welcome}<form id=f autocomplete=on {keyoff}>
<input type=password id=k name=key autocomplete=current-password placeholder="Access key" aria-label="Access key" {dis} required autofocus>
<div id=nk hidden><input type=password id=n1 autocomplete=new-password placeholder="Your own key" aria-label="Your own key" maxlength=200>
<input type=password id=n2 autocomplete=new-password placeholder="Type it again" aria-label="Type it again" maxlength=200></div>
<button id=b {dis}>Enter</button><p id=m class="{cls}">{msg}</p></form>
<form id=rq {reqoff}><div class=or>{ortext}</div><input id=rn maxlength=40 placeholder="Your name" aria-label="Your name" autocomplete=name>
<textarea id=rm maxlength=500 placeholder="A message for the host (optional)" aria-label="Message"></textarea>{offer}
<button id=rb>Request access</button><p id=rs></p></form>
<script>
const $=i=>document.getElementById(i),f=$("f"),k=$("k"),b=$("b"),m=$("m"),nk=$("nk"),n1=$("n1"),n2=$("n2");let min=4;
f.onsubmit=async e=>{e.preventDefault();m.className="";m.textContent="";const chg=!nk.hidden,body={key:k.value};
 if(chg){if(n1.value.trim().length<min){m.className="bad";m.textContent=`At least ${min} characters.`;return}
  if(n1.value!==n2.value){m.className="bad";m.textContent="The two keys differ.";return}body.new=n1.value}
 b.disabled=true;
 try{const r=await fetch("/api/signin",{method:"POST",headers:{"X-Piquet":"1","Content-Type":"application/json"},body:JSON.stringify(body)});
  const j=await r.json().catch(()=>({}));
  if(r.ok){try{sessionStorage.setItem("pqin","1")}catch(_){}location.replace("/"+location.hash);return}
  if(r.status===409&&j.change){min=j.min||min;nk.hidden=false;k.hidden=true;n1.required=n2.required=true;b.textContent="Set key";
   m.textContent="That is the default key. Set your own.";n1.focus();b.disabled=false;return}
  m.className="bad";m.textContent=j.error||"That key is not right.";if(j.change)n1.select();else k.select()}
 catch(_){m.className="bad";m.textContent="Piquet did not answer. Try again."}
 b.disabled=false};
const rq=$("rq"),rs=$("rs"),rb=$("rb");let wait=null;
const look=async()=>{try{const r=await fetch("/api/access/request",{headers:{"X-Piquet":"1"}});const j=await r.json();
  if(j.status==="approved"){rs.className="";rs.textContent="Approved. Coming in…";clearInterval(wait);try{sessionStorage.setItem("pqin","1")}catch(_){}setTimeout(()=>location.replace("/"+location.hash),600);return}
  if(j.status==="denied"){clearInterval(wait);rs.className="bad";rs.textContent="The host said no."+(j.note?" "+j.note:"");rb.disabled=false;return}
  if(j.status==="pending"){rs.className="";rs.textContent="Asked. Waiting for the host; keep this page open."}}catch(_){}};
if(rq&&!rq.hidden){look().then(()=>{if(rs.textContent.startsWith("Asked"))wait=setInterval(look,4000)})}
if(rq)rq.onsubmit=async e=>{e.preventDefault();rb.disabled=true;rs.className="";rs.textContent="";
 try{const r=await fetch("/api/access/request",{method:"POST",headers:{"X-Piquet":"1","Content-Type":"application/json"},
  body:JSON.stringify({name:$("rn").value,message:$("rm").value,profile:($("rp")||{}).value||""})});const j=await r.json().catch(()=>({}));
  if(!r.ok){rs.className="bad";rs.textContent=j.error||"The request did not go through.";rb.disabled=false;return}
  rs.textContent="Asked. Waiting for the host; keep this page open.";clearInterval(wait);wait=setInterval(look,4000)}
 catch(_){rs.className="bad";rs.textContent="Piquet did not answer. Try again.";rb.disabled=false}};
</script></body></html>"""


def signin_page(msg="", bad=False, locked=False):
    """The page a device that is not signed in sees: the host's welcome, the key field and Request access, as set on Devices."""
    try:
        w, offer = welcome_cfg(), welcome_offer()
    except Exception:
        w, offer = dict(WELCOME_DEFAULT, requests=False), []
    parts = ([f"<h1>{html.escape(w['title'])}</h1>"] if w["title"] else []) + ([f"<div>{html.escape(w['message'])}</div>"] if w["message"] else [])
    wel = f"<div class=wel>{''.join(parts)}</div>" if parts else ""
    pick = (f'<select id=rp aria-label="Access asked for">' + "".join(f'<option value="{html.escape(o["id"])}">{html.escape(o["name"])}</option>' for o in offer) + "</select>") if len(offer) > 1 else \
        (f'<input type=hidden id=rp value="{html.escape(offer[0]["id"])}">' if offer else "")
    return (SIGNIN_PAGE.replace("{msg}", html.escape(msg)).replace("{cls}", "bad" if bad else "")
            .replace("{dis}", "disabled" if locked else "").replace("{welcome}", wel).replace("{offer}", pick)
            .replace("{keyoff}", "" if w["key"] else "hidden").replace("{reqoff}", "" if w["requests"] else "hidden")
            .replace("{ortext}", "or ask the host" if w["key"] else "Ask the host"))


SEC_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
               "X-Frame-Options": "SAMEORIGIN", "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
               "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
               "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; "
               "img-src 'self' data: blob: https:; connect-src 'self' https://tiles.openfreemap.org https://a.tile.opentopomap.org https://b.tile.opentopomap.org https://c.tile.opentopomap.org https://tiles.maps.eox.at; worker-src 'self' blob:; child-src blob:; "
               "frame-ancestors 'self'; base-uri 'none'; form-action 'self'"}
# The street maps' tiles, style, glyphs and sprites come from OpenFreeMap (free, no key); the Topo base's tiles from
# OpenTopoMap and the Satellite base's from EOX (MapLibre fetches tiles, so each needs connect-src, not only img-src).
# MapLibre draws them in a worker made from a blob.



def push_now(what, rid, dossier, as_=""):
    """Send a brief, saved report, handoff or one event to one dossier, or to every one ("*")."""
    only = None if dossier == "*" else dossier
    if what == "handoff":
        # A handoff goes as its magazine PDF or its Wormhole QR code, whatever the attachment setting.
        r = db().execute("SELECT data FROM handoffs WHERE id=?", (rid,)).fetchone()
        if not r:
            raise LookupError("No handoff with that id")
        hf = json.loads(r[0])
        targets = [d for d in dossiers() if d["active"] and d["topic"] and (not only or d["id"] == only)]
        if not targets:
            raise ValueError("No dossier is set up. Open Dossiers and make one.")
        P = handoff_pack(hf)
        for d in targets:
            handoff_send_one(d, hf, P)
        return {"ok": True}
    doc = export_doc(what, rid)
    push_export(*doc, only=only, as_=as_ or None)
    return {"ok": True}


_CIPMAP = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def authed(self, q=None):
        """This computer always; another device only once signed in with the key the host set. With no key
        set, other devices are locked out."""
        if self.this_computer():
            return True
        dev = self.signed_device()
        return dev is not None and not device_blocked(dev, self.client_address[0])

    def access(self):
        """What this device may do (device_access): the host computer is always Owner."""
        if not hasattr(self, "_acc"):
            self._acc = device_access("host" if self.this_computer() else self.signed_device())
        return self._acc

    def can(self, need):
        return access_allows(self.access(), need)

    def gate(self, method, path):
        """Every signed-in request passes here. A route not in ROUTE_NEEDS is refused, and one the device's profile
        doesn't allow gets a 403 the page can show. True when it was refused (and answered)."""
        need = route_need(method, path)
        if need is None:
            self.send(404, {"error": "Not found"})
            return True
        if not access_allows(self.access(), need):
            self.send(403, {"error": NO_ACCESS, "access": False})
            return True
        if str(self.access().get("device") or "").startswith("agent-") and not agent_route_ok(method, path, need):
            self.send(403, {"error": "Agents can't use this: it stays with the Owner.", "access": False, "never": True})
            return True
        if path.startswith("/api/") and path not in SLEEP_OPEN:
            at = sleep_locked(self.access().get("device"))
            if at:
                self.send(423, {"error": "Asleep. Wake it with the access key.", "asleep": True, "at": at})
                return True
        return False

    def seen(self, start=False, page=""):
        """Note that this device is here (its connection stays open), opening one on a hello or a change."""
        dev = "host" if self.this_computer() else self.signed_device()
        if dev:
            return conn_seen(dev, self.client_address[0], self.headers.get("User-Agent") or "", dev == "host", page, start)
        return None

    def cookie(self, name):
        m = re.search(r"(?:^|;\s*)" + name + r"=([^;]*)", self.headers.get("Cookie") or "")
        return m.group(1) if m else ""

    def signed_device(self):
        """The device id of a signed-in device (None when it is not signed in): by its sign-in cookie, or a kiosk link's
        token, which its page sends in a header (or carries in the address when the page first loads)."""
        if not hasattr(self, "_dev") and self.agent_token():
            self._dev = agent_device(self.agent_token(), self.client_address[0])
            return self._dev
        if not hasattr(self, "_dev"):
            self._dev = signin_device(self.cookie("ws"))
            if not self._dev:
                hd = getattr(self, "headers", None)
                tok = (hd.get("X-Piquet-Kiosk") if hd else "") or (parse_qs(urlparse(getattr(self, "path", "") or "").query).get("kt") or [""])[0]
                k = kiosk_of(tok) if tok else None
                if k:
                    self._dev, self._kiosk = k["device"], k
        return self._dev

    def device_id(self):
        """This browser's own id, kept in a cookie for a year: the same phone is the same device across
        sign-ins. A new one is made (and set by signin_cookies) when there is none."""
        if self.this_computer():
            return "host"
        d = self.cookie("wd")
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", d or ""):
            d = getattr(self, "_newdev", None) or secrets.token_urlsafe(16)
            self._newdev = d
        return d

    def signin_cookies(self, token):
        age = SIGNIN_DAYS * 86400
        # Lax, not Strict: a link tapped in the phone's push app is a visit from another app, and must
        # still carry the sign-in. POSTs stay guarded by the origin check and the page's own header.
        return [f"ws={token}; Path=/; Max-Age={age}; SameSite=Lax; HttpOnly",
                f"wd={self.device_id()}; Path=/; Max-Age={age}; SameSite=Lax; HttpOnly",
                "wk=; Path=/; Max-Age=0; SameSite=Lax; HttpOnly"]

    def signin_msg(self):
        """What the boot screen says above the key field: (message, is it a problem, is the field off)."""
        if not key_is_set():
            return "No access key is set yet. On the computer running Piquet, open Devices, Access key and set one.", True, True
        if device_blocked(self.device_id(), self.client_address[0]):
            return "The host blocked this device.", True, True
        if time.time() - ((devices().get(self.device_id()) or {}).get("kicked") or 0) < 3600:
            return "The host signed this device out.", True, False
        wait = signin_wait(self.client_address[0])
        if wait:
            return f"Too many wrong keys. Try again in {wait_txt(wait)}.", True, False
        return "", False, False

    def this_computer(self):
        """A request from this machine to its own loopback name: the kiosk or a browser on it. A proxy
        such as Tailscale Serve also connects from loopback, but under its own name, so it still needs the key."""
        h = (urlparse("//" + (self.headers.get("Host") or "")).hostname or "").lower()
        # An agent's request is never the host's, even from this machine: it goes by its own key and profile.
        if self.agent_token():
            return False
        return self.client_address[0] in ("127.0.0.1", "::1") and h in ("localhost", "127.0.0.1", "::1")

    def agent_token(self):
        hd = getattr(self, "headers", None)
        a = (hd.get("Authorization") if hd else "") or ""
        return a[7:].strip() if a.startswith("Bearer ") else ""

    def host_ok(self):
        """Only answer to names that point at this machine on the home network or Tailscale.
        A web page that rebinds its own domain to this address gets nothing."""
        h = urlparse("//" + (self.headers.get("Host") or "")).hostname or ""
        if not h or private_host(h) or h == socket.gethostname().lower() or "." not in h:
            return True
        try:
            ipaddress.ip_address(h)
            return True
        except ValueError:
            pass
        return h.endswith(LOCAL_SUFFIXES) or h in CFG.get("allowed_hosts", [])

    def same_origin(self):
        """A POST from another site (a page open in any browser on the network) is refused."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return urlparse(origin).netloc.lower() == (self.headers.get("Host") or "").lower()

    def body(self):
        # Read once: a gate can look at the body before the route that uses it.
        if hasattr(self, "_body"):
            return self._body
        n = int(self.headers.get("Content-Length") or 0)
        self._body = {}
        if n:
            try:
                self._body = json.loads(self.rfile.read(min(n, 6_000_000)).decode("utf-8"))
            except ValueError:
                pass
        return self._body

    def send_file(self, fpath, ctype, cache):
        """A file of Piquet's own code or look: compressed once and kept (until the file changes), with a fingerprint
        (ETag) so a browser that has it is told "not changed" instead of being sent it again."""
        st = os.stat(fpath)
        got = STATIC_KEPT.get(fpath)
        if not got or got[0] != (st.st_mtime_ns, st.st_size):
            with open(fpath, "rb") as f:
                raw = f.read()
            got = STATIC_KEPT[fpath] = ((st.st_mtime_ns, st.st_size), '"' + hashlib.sha1(raw).hexdigest()[:20] + '"', raw, gzip.compress(raw, 9))
        _, tag, raw, gz = got
        if tag in [t.strip() for t in (self.headers.get("If-None-Match") or "").split(",")]:
            self._code = 304
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", cache)
            self.end_headers()
            return
        return self.send(200, raw, ctype, {"Cache-Control": cache, "ETag": tag}, pre_gz=gz)

    def send(self, code, body, ctype="application/json", extra=None, pre_gz=None):
        if code >= 400 and isinstance(body, dict):
            self._err_msg = str(body.get("error") or "")
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode("utf-8")
        raw_len = len(body)      # before gzip: what the page counts as the reply comes in (the loader's share)
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "") and len(body) > 2048 and not ctype.startswith("image/")
        if gz:
            body = pre_gz if pre_gz is not None else gzip.compress(body, 5)
        self._code = code
        self.send_response(code)
        self.send_header("Content-Type", ctype if ctype.startswith(("image/", "application/pdf")) else ctype + "; charset=utf-8")
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        for k, v in SEC_HEADERS.items():
            if getattr(self, "_embed", False) and k == "X-Frame-Options":
                continue
            if getattr(self, "_embed", False) and k == "Content-Security-Policy":
                v = v.replace("frame-ancestors 'self'", "frame-ancestors *")
            self.send_header(k, v)
        if gz:
            self.send_header("Content-Encoding", "gzip")
        for k, v in (extra or {}).items():
            for one in (v if isinstance(v, list) else [v]):
                self.send_header(k, one)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Body-Length", str(raw_len))
        self.end_headers()
        self.wfile.write(body)
        if home_client(self.client_address[0]):
            # Served at home: it crosses the machine's network card but no internet line.
            with METER_LOCK:
                METER["lan"] += len(body) + 700 + int(self.headers.get("Content-Length") or 0) + len(self.requestline) + head_bytes(self.headers)

    def live_cookie(self):
        m = re.search(r"(?:^|;\s*)gk=([^;]*)", self.headers.get("Cookie") or "")
        return m.group(1) if m else ""

    def live_route(self, method, path, q, pid):
        """The session's routes. `pid` is the guest's own place when a guest asks; a host page names its
        place in the request. Returns None for a path that is not one of them."""
        g = lambda k, d="": q.get(k, [d])[0]
        S = live_now()
        guest = pid is not None
        gone = {"Set-Cookie": "gk=; Path=/; Max-Age=0; SameSite=Strict; HttpOnly"}
        if method == "GET":
            if path == "/api/live/state" and not guest:
                return self.send(200, live_host_view())
            if path == "/api/live/poll":
                r = live_poll(pid if guest else g("pid"), as_int(g("since"), 0), as_int(g("pv"), -1), board_num(g("wait", "20"), 0, 25))
                if r.get("ended") and guest:
                    why = "The host took you out of the session." if live_removed(self.live_cookie()) else "The session has ended."
                    return self.send(410, {"error": why, "ended": True}, extra=gone)
                return self.send(200, r)
            if path == "/api/live/log":
                return self.send(200, {"log": live_log_view()})
            if guest and path in ("/api/board", "/api/board/svg", "/api/board/search"):
                if path == "/api/board/search":
                    return self.send(200, {"results": board_search(g("q"))})
                if g("owner") != S["owner"]:
                    return self.send(403, {"error": "Guests can open only the hosted board."})
                if path == "/api/board":
                    return self.send(200, {"board": board_get(S["owner"]), "sources": board_sources(S["owner"]), "guest": {"pid": pid, "name": live_person(pid)["name"], "color": live_person(pid)["color"]}})
                if not S["export"]:
                    return self.send(403, {"error": "The host turned off exports."})
                svg = board_svg(board_get(S["owner"]), g("frame") or "")
                return self.send(200, "<?xml version='1.0' encoding='UTF-8'?>\n" + svg, "image/svg+xml", {"Content-Disposition": 'attachment; filename="board.svg"'}) \
                    if svg else self.send(404, {"error": "Nothing to export"})
            return None
        if not path.startswith("/api/live/"):
            return None
        b = self.body()
        me = pid if guest else str(b.get("pid") or "")
        try:
            if path == "/api/live/ops":
                return self.send(200, live_apply(me, b.get("patch")))
            if path == "/api/live/hi":
                return self.send(200 if live_hi(me, b) else 410, {})
            if path == "/api/live/leave":
                live_leave(me)
                return self.send(200, {}, extra=gone if guest else None)
            if path == "/api/live/ask" and guest:
                return self.send(200, {"id": live_ask(me, str(b.get("what") or ""), b.get("body") if isinstance(b.get("body"), dict) else {})})
            if guest:
                return self.send(403, {"error": "Only the host can do that."})
            if path == "/api/live/start":
                return self.send(200, live_start(str(b.get("owner") or "")))
            if path == "/api/live/end":
                live_end()
                return self.send(200, {"on": False})
            if path == "/api/live/enter":
                return self.send(200, dict(live_host_view(), pid=live_enter()))
            if path == "/api/live/answer":
                live_answer(str(b.get("id") or ""), b.get("ok"), b.get("result"), b.get("error") or "")
                return self.send(200, {})
            if path == "/api/live/set":
                live_set(b)
                return self.send(200, live_host_view())
        except LookupError as e:
            return self.send(410 if "session" in str(e) else 404, {"error": str(e)})
        except PermissionError as e:
            return self.send(403, {"error": str(e)})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        return self.send(404, {"error": "No such action"})

    # Page reads that look up the same settings many times, each setting read once per request (kv_memo).
    # Only reads that neither wait nor write are listed.
    KV_MEMO_PATHS = frozenset(("/api/studio", "/api/war", "/api/library", "/api/cipmap", "/api/encyclopedia/custom", "/api/setup/check",
                               "/api/system", "/api/encyclopedia/preprint", "/api/worldmap", "/api/theatermap", "/api/command", "/api/theater",
                               "/api/brief", "/api/deployments", "/api/war/world", "/api/usage", "/api/commands"))

    def do_GET(self):
        if urlparse(self.path).path in self.KV_MEMO_PATHS:
            with kv_memo():
                return self.guarded(self._get)
        self.guarded(self._get)

    def do_POST(self):
        self.guarded(self._post)

    def guarded(self, fn):
        """A page request that breaks is noted on the Log page and answered with its error. During a test each
        request to /api/ is kept with it, with the Piquet functions it ran (test_trace_begin)."""
        _WHO.base = "app"
        path = urlparse(self.path).path
        calls = test_trace_begin() if path.startswith("/api/") and not TEST_QUIET.match(path) else None
        t0, err = time.time(), ""
        # Whose request this is, for the jobs it starts; a long one a person pressed is a job of its own (JOB_ROUTES).
        try:
            JOB_TL.dev = "host" if self.this_computer() else (self.signed_device() or "")
        except Exception:
            JOB_TL.dev = ""
        JOB_TL.id = None
        # Who saves, for revisions and each object's provenance.
        try:
            edit_actor(device_label(JOB_TL.dev) if JOB_TL.dev else "")
        except Exception:
            edit_actor("")
        jid = job_start(JOB_ROUTES[path]) if self.command == "POST" and path in JOB_ROUTES and JOB_TL.dev else None
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except EditConflict as e:
            # A save made on an older copy: the page offers Keep mine, Take theirs or Save mine as a copy.
            cur = e.cur or {}
            try:
                self.send(409, {"error": str(e), "conflict": True, "v": cur.get("v") or 0, "updated": cur.get("updated") or 0})
            except Exception:
                pass
        except Exception as e:
            err = traceback.format_exc()
            record("server", path, "fail", f"{self.command} {path} failed: {e}", err)
            try:
                self.send(500, {"error": f"Piquet hit an error: {e}. It is on the Log page."})
            except Exception:
                pass
        finally:
            db_close_thread()       # the request is answered: its connections close now, not at the next collection
            if jid:
                code = getattr(self, "_code", 0) or (500 if err else 200)
                job_end(jid, code < 400, getattr(self, "_err_msg", "") if code >= 400 else "")
            try:
                req_note(path, urlparse(self.path).query, int((time.time() - t0) * 1000), getattr(self, "_code", 0) or (500 if err else 200))
            except Exception:
                pass
            if calls is not None:
                test_trace_end(calls, self.command, path, getattr(self, "_code", 0), int((time.time() - t0) * 1000), err)

    def _get(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self.host_ok():
            return self.send(421, "Unknown host name. Add it to allowed_hosts in config.local.json.", "text/plain")
        m = re.fullmatch(r"/flags/([a-z]{2})\.svg", u.path)
        if m:
            # Flags hold nothing private either. Fetched once, then served from data/flags.
            raw = flag_svg(m.group(1))
            return self.send(200, raw, "image/svg+xml", {"Cache-Control": "max-age=604800"}) if raw else self.send(404, b"", "text/plain")
        m = re.fullmatch(r"/fonts/([a-z0-9-]+)-(\d00-(?:normal|italic))\.woff2", u.path)
        if m and any(m.group(1) == v[1] and m.group(2) in v[2] for v in FONTS.values()):
            # The type that ships with Piquet: nothing private, so it opens without the key.
            with open(os.path.join(ROOT, "web", "fonts", f"{m.group(1)}-{m.group(2)}.woff2"), "rb") as f:
                return self.send(200, f.read(), "font/woff2", {"Cache-Control": "max-age=604800"})
        m = re.fullmatch(r"/vendor/(maplibre-gl-\d+\.\d+\.\d+|milsymbol-\d+\.\d+\.\d+|mgrs-\d+\.\d+\.\d+|satellite-\d+\.\d+\.\d+)\.(js|css)", u.path)
        if m and os.path.isfile(os.path.join(ROOT, "web", "vendor", f"{m.group(1)}.{m.group(2)}")):
            # A library kept with Piquet, named by its version, so the browser can keep it: a new version is a new name.
            return self.send_file(os.path.join(ROOT, "web", "vendor", f"{m.group(1)}.{m.group(2)}"), "text/javascript" if m.group(2) == "js" else "text/css", "max-age=31536000, immutable")
        m = re.fullmatch(r"/vendor/icons/(lucide|tabler)\.json", u.path)
        if m:
            # Icon drawings kept with Piquet (artwork, no code): nothing private.
            return self.send_file(os.path.join(ROOT, "web", "vendor", "icons", f"{m.group(1)}.json"), "application/json", "max-age=86400")
        m = re.fullmatch(r"/(js|css)/([a-z0-9-]+)\.(js|css)", u.path)
        if m and m.group(1) == m.group(3) and os.path.isfile(os.path.join(ROOT, "web", m.group(1), f"{m.group(2)}.{m.group(3)}")):
            # The page's code and look, as published on GitHub: nothing private, so they open without the key (the
            # guest board loads them too). Checked again on every load, so an update never runs on old files.
            return self.send_file(os.path.join(ROOT, "web", m.group(1), f"{m.group(2)}.{m.group(3)}"), "text/javascript" if m.group(1) == "js" else "text/css", "no-cache")
        m = re.fullmatch(r"/tour/([a-z0-9-]+)\.(webp|webm|vtt)", u.path)
        if m and os.path.isfile(os.path.join(ROOT, "web", "tour", f"{m.group(1)}.{m.group(2)}")):
            # The setup's screenshots, videos and captions, taken from a demo install: nothing private.
            with open(os.path.join(ROOT, "web", "tour", f"{m.group(1)}.{m.group(2)}"), "rb") as f:
                return self.send(200, f.read(), {"webp": "image/webp", "webm": "video/webm", "vtt": "text/vtt"}[m.group(2)],
                                 {"Cache-Control": "max-age=86400"})
        if u.path in STATIC:
            # The logo and the decoder hold nothing private, so they open without the key.
            name, ctype = STATIC[u.path]
            with open(os.path.join(ROOT, "web", name), "rb") as f:
                dl = {"Content-Disposition": 'attachment; filename="piquet-decoder.html"'} if q.get("dl") else {}
                if ctype == "image/webp":
                    # The animations: kept by the browser, so the update loader still plays while Piquet restarts.
                    dl["Cache-Control"] = "max-age=604800"
                return self.send(200, f.read(), ctype, dl)
        if u.path == "/join":
            return self.send(200, join_page(q.get("c", [""])[0]), "text/html")
        m = re.fullmatch(r"/kiosk/([A-Za-z0-9_-]{20,64})", u.path)
        if m:
            # A kiosk link: its page keeps the token and opens on what it shows.
            k = kiosk_of(m.group(1))
            if not k:
                return self.send(401, signin_page("This kiosk link was revoked or is not right.", bad=True), "text/html")
            self._embed = k.get("embed", True)
            tok = json.dumps(m.group(1))
            return self.send(200, f"<!doctype html><meta charset=utf-8><title>Piquet</title><script>try{{localStorage.setItem('pqkiosk',{tok})}}catch(_){{}}"
                                  f"location.replace('/?kt='+encodeURIComponent({tok})+'#'+{json.dumps(k['show'])});</script>", "text/html")
        cookie = self.live_cookie()
        if cookie:
            pid = live_guest(cookie, self.client_address[0])
            if pid:
                if u.path in ("/", "/index.html"):
                    return self.send(200, guest_page(), "text/html")
                if self.live_route("GET", u.path, q, pid) is None:
                    return self.send(403, {"error": "Guests can open only the board."})
                return None
            if u.path in ("/", "/index.html") and not self.authed(q):
                # Their session ended: back to the join page, which says so.
                return self.send(303, b"", "text/plain", {"Location": "/join", "Set-Cookie": "gk=; Path=/; Max-Age=0; SameSite=Strict; HttpOnly"})
            # A guest's page after its session ended (a host's page names its own place).
            if u.path == "/api/live/poll" and not q.get("pid"):
                return self.send(410, {"error": "The host took you out of the session." if live_removed(cookie) else "The session has ended.", "ended": True}, extra={"Set-Cookie": "gk=; Path=/; Max-Age=0; SameSite=Strict; HttpOnly"})
        if not self.this_computer() and q.get("key") and u.path in ("/", "/index.html"):
            # A link with the key in it: signs in as the boot screen does, then drops the key from the address.
            token, why = signin_try(q["key"][0], self.client_address[0], self.device_id())
            if why == KEY_CHANGE:
                return self.send(401, signin_page(), "text/html")
            if not token:
                return self.send(401, signin_page(why, bad=True, locked=not key_is_set()), "text/html")
            return self.send(303, b"", "text/plain", {"Set-Cookie": self.signin_cookies(token),
                                                      "Location": "/" + (f"#{g}" if (g := q.get("go", [""])[0]) else "")})
        if u.path == "/api/access/request" and not self.this_computer():
            # A device not signed in asks how its request stands; approved, it is signed in here.
            if self.headers.get("X-Piquet") != "1":
                return self.send(403, {"error": "Request refused"})
            dev = self.device_id()
            st = request_status(dev)
            if st.get("due") and not self.authed(q):
                token = signin_new(dev, self.client_address[0])
                return self.send(200, {"status": "approved"}, extra={"Set-Cookie": self.signin_cookies(token)})
            return self.send(200, {"status": st.get("status", ""), "note": st.get("note", "")},
                             extra={"Set-Cookie": f"wd={dev}; Path=/; Max-Age={SIGNIN_DAYS * 86400}; SameSite=Lax; HttpOnly"})
        if not self.authed(q):
            if u.path in ("/", "/index.html"):
                return self.send(401, signin_page(*self.signin_msg()), "text/html")
            return self.send(401, {"error": "Sign in with the access key", "signin": True})
        if self.gate("GET", u.path):
            return None
        extra = {}
        self.seen()
        p, prof = u.path, profile()
        g = lambda k, d="": q.get(k, [d])[0]
        if p.startswith("/api/live/") and self.live_route("GET", p, q, None) is not None:
            return None
        if p in ("/", "/index.html"):
            if getattr(self, "_kiosk", None):
                self._embed = self._kiosk.get("embed", True)
                if not self.cookie("ws"):
                    extra = dict(extra, **{"Set-Cookie": self.signin_cookies(signin_new(self._kiosk["device"], self.client_address[0]))})
            with open(os.path.join(ROOT, "web", "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html", extra)
        if p.startswith("/api/stack"):
            try:
                code, body, ctype = sw_api_get(p, g, f"http://{self.headers.get('Host') or 'localhost:8787'}")
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            return self.send(code, body, ctype) if ctype else self.send(code, body)
        if p == "/api/picture":
            return self.send(200, picture_query(q, prof))
        if p == "/api/stars":
            return self.send(200, stars_view())
        if p == "/api/event":
            r = PICTURE.get("index", {}).get(g("id")) or PICTURE.get("pindex", {}).get(g("id"))
            if not r:
                return self.send(404, {"error": "That event has aged out of the window."})
            return self.send(200, event_payload(r, prof))
        if p == "/api/usage":
            return self.send(200, usage_view())
        if p == "/api/access":
            return self.send(200, access_view(self.access()["owner"]))
        if p == "/api/me":
            k = kiosk_for_device(self.signed_device()) if not self.this_computer() else None
            return self.send(200, dict(self.access(), default_key=key_default(),
                                       kiosk={"shift": k["shift"], "theme": k["theme"], "name": k["name"], "base": k.get("base", "plain"), "secs": k.get("secs", 20)} if k else None))
        if p == "/api/views":
            return self.send(200, views_view())
        if p == "/api/kiosks":
            return self.send(200, kiosks_view())
        if p == "/api/screens":
            return self.send(200, screens_view())
        if p == "/api/view":
            # A locked device reads only its own view; the host and Owners read any.
            acc = self.access()
            vid = g("id")
            if not acc["owner"] and acc.get("lock") != f"view={vid}":
                return self.send(403, {"error": NO_ACCESS, "access": False})
            try:
                return self.send(200, {**view_get(vid), "types": VIEW_TYPES})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/access/requests":
            return self.send(200, requests_view())
        if p == "/api/devices":
            return self.send(200, devices_access_view())
        if p == "/api/connections":
            if g("conn"):
                return self.send(200, {"events": conn_events(g("conn"))})
            return self.send(200, connections_view(as_int(g("hours"), 24), g("device")))
        if p == "/api/flags":
            return self.send(200, FLAG_CC)
        if p == "/api/display":
            return self.send(200, display_get())
        if p == "/api/briefshow":
            return self.send(200, briefshow_view(g("have") or ""))
        if p == "/api/display/show":
            # A screen's own program; an Owner previewing another display names it (dev=).
            me = self.access().get("device") or "host"
            dev = g("dev") if g("dev") and self.access().get("owner") else me
            if not g("dev"):
                disp_seen(me)
            return self.send(200, {**display_view(g("have") or ""), "program": disp_program(dev), "dev": dev})
        if p == "/api/display/v":
            me = self.access().get("device") or "host"
            return self.send(200, {"v": disp_version(g("dev") if g("dev") and self.access().get("owner") else me)})
        if p == "/api/display/item":
            try:
                if g("img") == "1":
                    with open(disp_item_img(g("i")), "rb") as f:
                        return self.send(200, f.read(), "image/jpeg", {"Cache-Control": "private, max-age=600"})
                return self.send(200, disp_item_content(g("i"), as_int(g("p"), 0)))
            except (LookupError, OSError) as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/displays":
            return self.send(200, displays_view())
        if p == "/api/turnover":
            acc = self.access()
            return self.send(200, tb_view(acc.get("device"), acc) if tb_allowed(acc) else {"open": False})
        if p == "/api/changes":
            try:
                since = float(g("since") or 0)
            except ValueError:
                since = 0
            return self.send(200, whats_changed(since or None))
        if p == "/api/notes":
            dev = self.access().get("device")
            return self.send(200, {"notes": notes_view(dev), "pages": NOTE_PAGES, "off": ((kv_get("notes_seen") or {}).get(dev or "host") or {}).get("off") or []})
        if p == "/api/pic":
            got = pic_for(g("id"), g("u"), fetch=g("held") != "1")
            if not got:
                return self.send(404, {"error": "No picture"}, extra={"Cache-Control": "max-age=3600"})
            return self.send(200, got[1], got[0], {"Cache-Control": "private, max-age=86400"})
        if p == "/api/official":
            return self.send(200, official_view(str(g("theater") or ""), str(g("command") or "").removeprefix("c:")))
        if p == "/api/jobs":
            return self.send(200, {"jobs": jobs_view(JOB_TL.dev, seen=g("seen") == "1")})
        if p == "/api/iprguard":
            return self.send(200, ipr_guard())
        if p == "/api/securedns":
            return self.send(200, securedns_view())
        if p == "/api/timezone":
            return self.send(200, timezone_view())
        if p == "/api/crawling":
            return self.send(200, {"identity": "honest" if crawl_honest() else "browser", "choices": CRAWL_IDENTITIES,
                                   "agent": honest_headers()["User-Agent"]})
        if p == "/api/lexicon":
            return self.send(200, lexicon_view())
        if p == "/api/tune":
            return self.send(200, tune_view())
        if p == "/api/hot":
            return self.send(200, PICTURE.get("hot", []))
        if p == "/api/plugins":
            return self.send(200, plugins_view())
        if p == "/api/war":
            return self.send(200, war_view(prof))
        if p == "/api/war/world":
            return self.send(200, theater_world())
        if p == "/api/ground":
            return self.send(200, terr_view())
        if p == "/api/maps":
            return self.send(200, maps_list())
        if p == "/api/agents":
            return self.send(200, agents_view())
        if p == "/api/maps/get":
            try:
                return self.send(200, map_get(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/tiles":
            try:
                data, ct = tile_get(g("u"))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except Exception as e:
                return self.send(504, {"error": f"Not kept here and not reachable: {str(e)[:100]}"})
            return self.send(200, data, ct, {"Cache-Control": "private, max-age=86400"})
        if p == "/api/offline":
            return self.send(200, off_list())
        if p == "/api/maps/book":
            try:
                return self.send(200, map_book(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/maps/targets":
            return self.send(200, map_targets())
        if p == "/api/gfxpush":
            return self.send(200, gp_options())
        if p.startswith("/api/encyclopedia") and not self.can("page:traces" if es_kind(g("theater"))[0] else ("page:war", "page:commands", "page:groups")):
            # A trace's or profile's edition belongs to Traces; a theater's, command's or group's to those pages.
            return self.send(403, {"error": NO_ACCESS, "access": False})
        if p == "/api/encyclopedia":
            try:
                return self.send(200, enc_view(g("theater"), g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/encyclopedia/pdf":
            try:
                fn = re.sub(r"[^\w-]+", "-", f"piquet-prose-{g('theater') or ''}-{g('id') or ''}" + ("-zine" if g("zine") == "1" else ""))
                pdf = enc_zine(g("theater"), g("id")) if g("zine") == "1" else enc_pdf(g("theater"), g("id"))
                return self.send(200, pdf, "application/pdf", {"Content-Disposition": f'inline; filename="{fn}.pdf"'})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(503, {"error": str(e)})
        if p == "/api/encbrief":
            try:
                return self.send(200, eb_view(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/library":
            return self.send(200, lib_view())
        if p == "/api/library/send":
            return self.send(200, lib_send_status())
        if p == "/api/library/pdf":
            if not os.path.exists(LIB_PDF):
                return self.send(404, {"error": "No PDF built yet."})
            with open(LIB_PDF, "rb") as f:
                return self.send(200, f.read(), "application/pdf", {"Content-Disposition": 'inline; filename="piquet-prose.pdf"'})
        if p == "/api/library/build":
            return self.send(200, lib_build_status() or {})
        if p == "/api/prose/builds":
            return self.send(200, {"builds": builds_list(), "me": editor_identity(self.access())})
        if p == "/api/prose/build":
            try:
                return self.send(200, issue_view(g("id"), self.access()))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/prose/editor":
            return self.send(200, editor_identity(self.access()))
        if p == "/api/prose/findings":
            try:
                return self.send(200, issue_findings(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/prose/page":
            try:
                svg = draft_page_svg(g("id"), g("no")) if g("draft") else build_page_svg(g("id"), g("no"))
                return self.send(200, svg.encode("utf-8"), "image/svg+xml; charset=utf-8",
                                 {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/prose/element":
            try:
                return self.send(200, dict(element_props(draft_page_svg(g("id"), g("no")), int(g("el") or 0)),
                                           claims=element_claims(g("id"), g("no"), int(g("el") or 0))))
            except (LookupError, ValueError) as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/symbols":
            return self.send(200, symbols_catalog())
        if p == "/api/icons/file":
            try:
                raw, ct = icon_file(g("id") or "")
                return self.send(200, raw, ct, {"Cache-Control": "max-age=604800"})
            except (LookupError, OSError):
                return self.send(404, b"", "text/plain")
        if p == "/api/studio/start":
            return self.send(200, studio_start())
        if p == "/api/browse":
            k = g("kind") or ""
            if k in BR_ROUTE and not access_allows(self.access(), route_need("GET", BR_ROUTE[k])):
                return self.send(403, {"error": NO_ACCESS, "access": False})
            try:
                return self.send(200, browse_catalog(k))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/prose/studio":
            return self.send(200, studio_catalog())
        if p == "/api/prose/pageview":
            try:
                return self.send(200, issue_editor_view(g("id"), int(g("no") or 1)))
            except (LookupError, ValueError) as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/prose/reassess":
            return self.send(200, dict(REASSESS))
        if p == "/api/prose/live":
            try:
                after = int(g("after") or 0)
            except ValueError:
                after = 0
            return self.send(200, piqb_live_view(after))
        if p == "/api/prose/file":
            try:
                data, ctype, name = build_file(g("id"), g("f"))
                return self.send(200, data, ctype, {"Content-Disposition": f'{"attachment" if g("dl") == "1" else "inline"}; filename="{name}"'})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/library/issue":
            if not os.path.exists(LIB_PDF_MR):
                return self.send(404, {"error": "No machine-readable issue built yet."})
            with open(LIB_PDF_MR, "rb") as f:
                return self.send(200, f.read(), "application/json", {"Content-Disposition": 'inline; filename="piquet-prose-issue.json"'})
        if p == "/api/library/sources":
            if not os.path.exists(LIB_PDF_SRC):
                return self.send(404, {"error": "No source tables built yet."})
            with open(LIB_PDF_SRC, "rb") as f:
                return self.send(200, f.read(), "application/pdf", {"Content-Disposition": 'inline; filename="piquet-prose-sources.pdf"'})
        if p == "/api/library/page":
            try:
                return self.send(200, lib_page_svg(g("id")).encode("utf-8"), "image/svg+xml", {"Cache-Control": "private, max-age=300"})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/encyclopedia/custom":
            return self.send(200, {**enc_custom_list(), **enc_custom_where()})
        if p == "/api/encyclopedia/custom/page":
            try:
                return self.send(200, enc_custom_svg(g("id")).encode("utf-8"), "image/svg+xml", {"Cache-Control": "private, max-age=300"})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/encyclopedia/page":
            try:
                return self.send(200, enc_page_svg(g("theater"), g("id"), g("key")).encode("utf-8"), "image/svg+xml", {"Cache-Control": "private, max-age=300"})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/gfxcycle":
            sp = lambda k: [x for x in (g(k) or "").split(",") if x]
            return self.send(200, {"graphics": gp_list(sp("theaters"), sp("kinds"), sp("ids")), "kinds": {"summary": "At a glance", **GP_KINDS, "damage": "Damage, as assessed", "own": "Your own", "encyclopedia": "PROSE Reports, newest edition"}})
        if p == "/api/gfxcycle/svg":
            try:
                return self.send(200, gp_svg(g("id")).encode("utf-8"), "image/svg+xml", {"Cache-Control": "private, max-age=300"})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p in ("/api/graphics", "/api/graphics/get", "/api/graphics/svg", "/api/graphics/figures", "/api/graphics/targets", "/api/graphics/sources"):
            try:
                if p == "/api/graphics/sources":
                    return self.send(200, gfx_source_find(g("kind"), g("q"), g("id")))
                if p == "/api/graphics":
                    return self.send(200, gfx_list())
                if p == "/api/graphics/targets":
                    return self.send(200, gfx_targets())
                if p == "/api/graphics/figures":
                    return self.send(200, gfx_figures(g("theater"), g("country")))
                d = gfx_get(g("id"))
                return self.send(200, gfx_svg(d).encode("utf-8"), "image/svg+xml") if p.endswith("svg") else self.send(200, d)
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if p == "/api/maps/thumb":
            try:
                path = map_thumb_file(g("id"))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            with open(path, "rb") as f:
                return self.send(200, f.read(), "image/jpeg", {"Cache-Control": "private, max-age=86400"})
        if p == "/api/maps/pic":
            try:
                path, ct = map_pic_file(g("map"), g("f"))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            with open(path, "rb") as f:
                return self.send(200, f.read(), ct, {"Cache-Control": "private, max-age=31536000, immutable"})
        if p == "/api/places":
            return self.send(200, place_search(g("q"), g("web") == "1"))
        if p == "/api/airtrack":
            return self.send(200, air_track(g("hex")))
        if p == "/api/sats":
            return self.send(200, sat_view())
        if p == "/api/aircraft":
            try:
                return self.send(200, air_view(g("kind") or "theater", g("key")) if g("key") else air_status())
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/timezones":
            by = {v.upper(): k for k, v in FLAG_CC.items()}
            zs = [{"name": by.get(cc, cc), "tz": z} for cc, _, _, z in tz_table()]
            zs += [{"name": z.split("/")[-1].replace("_", " "), "tz": z} for _, _, _, z in tz_table()]
            return self.send(200, {"zones": zs + [{"name": "UTC", "tz": "UTC"}]})
        if p == "/api/actors":
            try:
                return self.send(200, actors_view(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/advisories":
            return self.send(200, adv_view(g("kind") or "theater", g("key")) if g("key") else {"changes": adv_changes(), "read": (kv_get("adv") or {}).get("at")})
        if p == "/api/displaced":
            return self.send(200, hum_view(g("kind") or "theater", g("key")))
        if p == "/api/unsc":
            return self.send(200, unsc_view(g("kind") or "theater", g("key")))
        if p == "/api/strikes":
            try:
                return self.send(200, strikes_view(g("t"), as_int(g("days"), 30), g("bucket"), g("level") or None, g("kind") or None))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/outages":
            return self.send(200, ioda_view(g("kind") or "theater", g("key")))
        if p == "/api/geonames":
            return self.send(200, geo_state())
        if p == "/api/pla":
            return self.send(200, pla_view(max(7, min(120, as_int(g("days"), 30)))))
        if p == "/api/encounters/area":
            try:
                return self.send(200, ec_area(g("id") or ""))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/encounters/prose":
            return self.send(200, ec_prose_view())
        if p == "/api/encounters":
            return self.send(200, ec_summary(max(1, min(120, as_int(g("days"), 7))), g("key") or None))
        if p == "/api/signals":
            if not g("kind"):
                return self.send(200, sig_all())
            try:
                return self.send(200, sig_for(g("kind"), g("key")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/groups":
            return self.send(200, groups_view(prof))
        if p == "/api/group":
            gv = group_events(g("id"), prof)
            return self.send(200, gv) if gv else self.send(404, {"error": "No such group"})
        if p == "/api/theaters":
            return self.send(200, {"theaters": [{k: v for k, v in t.items() if not k.startswith("_")} for t in theaters_all()],
                                   "kinds": THEATER_KINDS, "countries": sorted({c for cs in LEX["regions"].values() for c in cs})})
        if p == "/api/theater":
            t = theater_events(g("id"), prof)
            return self.send(200, t) if t else self.send(404, {"error": "No such theater"})
        if p == "/api/geo":
            try:
                return self.send(200, geo_layer(g("layer")))
            except ValueError as e:
                return self.send(404, {"error": str(e)})
            except Exception as e:
                return self.send(502, {"error": f"Map outlines could not be fetched: {e}"})
        if p == "/api/cipmap":
            # A live CIP page asks with the version it has: the same picture and CIP answer "same", in a few bytes.
            v = f"{PICTURE.get('generated')}|{(cip_data() or {}).get('at')}"
            if g("v") and g("v") == v:
                return self.send(200, {"same": True, "v": v})
            # Built once for each picture, CIP reading and profile (1.3 s here, about 2 s on a Pi, every open).
            ck = (v, hashlib.sha1(json.dumps(prof, sort_keys=True, default=str).encode()).hexdigest())
            if _CIPMAP.get("k") != ck or time.time() - _CIPMAP.get("at", 0) > 600:
                _CIPMAP.update(k=ck, at=time.time(), d=dict(cip_map(prof), v=v, sections=[{"id": k, "name": n_, "box": b} for k, n_, b in MAP_SECTIONS]))
            return self.send(200, _CIPMAP["d"])
        if p == "/api/maplayers":
            return self.send(200, {"layers": ml_list()})
        if p == "/api/maplayers/data":
            try:
                return self.send(200, ml_data(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/maplayers/s2":
            try:
                return self.send(200, {"items": s2_catalog(), "have": [L["url"] for L in ml_list()]})
            except Exception as e:
                return self.send(502, {"error": f"S2's catalog could not be read: {e}"})
        if p == "/api/maplayers/resolve":
            try:
                return self.send(200, {"layers": ml_resolve(g("url")), "have": [L["url"] for L in ml_list()]})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except Exception as e:
                return self.send(502, {"error": f"ArcGIS could not be read: {e}"})
        if p == "/api/track":
            t = track_event(g("id"), prof)
            return self.send(200, t) if t else self.send(404, {"error": "That event is no longer in the picture"})
        if p == "/api/shift":
            sv = shift_view(self.access().get("device"))
            if self.can("ab:dossiers"):
                sv["dossiers"] = [{"id": d["id"], "name": d["name"]} for d in dossiers() if d.get("topic")]
            return self.send(200, sv)
        if p == "/api/cip":
            cv = cip_view(prof)
            cv["hot"] = PICTURE.get("hot", [])
            if g("all") != "1":
                cv["items"] = cv["items"][:150]
            return self.send(200, cv)
        if p == "/api/profile":
            return self.send(200, {"profile": prof, "pictures": usage_cfg()["pictures"], "states": list(US_STATES), "priorities": PRIORITIES,
                                   "rank": rank_prefs(prof), "rank_topics": RANK_TOPICS, "zones": ZONES,
                                   "word_kinds": WORD_KINDS, "rank_levels": list(RANK_LEVELS),
                                   "regions": list(LEX["regions"]), "modules": {k: module_def(k)["name"] for k in MODULE_IDS},
                                   "traffic_states": TRAFFIC_511, "countries": sorted(COUNTRY_PTS) + ["United States"],
                                   "social": len(kv_get("social", []) or []),
                                   "groups": [{"id": g["id"], "name": g["name"], "about": g.get("about", "")} for g in load_groups()],
                                   "layouts": {k: v["label"] for k, v in DOC_LAYOUTS.items()}})
        if p == "/api/module":
            mid = g("id")
            if mid not in MODULES:
                return self.send(404, {"error": "No such page"})
            return self.send(200, module_view(mid, prof))
        if p == "/api/status":
            c = db()
            cand = dict(c.execute("SELECT status, COUNT(*) FROM candidates GROUP BY status").fetchall())
            arts = c.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            rows = source_rows() if g("rows") == "1" else None
            nb = c.execute("SELECT id, created FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
            return self.send(200, {
                "app": APP, "build": BUILD, "version": VERSION, "tz": "" if TZ_NAME == "local" or TZ_FALLBACK else TZ_NAME,
                "requests": sum(1 for r_ in requests_all() if r_["status"] == "pending") if self.access().get("owner") else 0, "update": update_available(), "update_check": update_check_on(),
                "can_update": os.path.isdir(os.path.join(ROOT, ".git")), "welcome": not kv_get("welcome_done") and self.can("ab:settings"),
                "learn_new": bool(kv_get("welcome_done")) and not kv_get("learn_seen") and self.can("ab:settings"), "busy": STATE["busy"], "generated": PICTURE["generated"],
                "standby": standby(), "setup": setup_pending(), "install_use": kv_get("install_use") if not kv_get("welcome_done") and self.can("ab:settings") else None, "paused": pulls_paused(), "ipr_drop": ipr_drop_view(),
                "asleep": bool(sleep_locked(self.access().get("device"))), "jobs": jobs_view(JOB_TL.dev),
                # A test or test mode running, so every screen shows its bar.
                "test": {k: TEST["cur"][k] for k in ("id", "label", "page", "start", "mode")} if TEST["cur"] and self.can("ab:log") else None,
                # The newest brief, so the Brief page moves to one built in the background (a scheduled brief, a phone request).
                "brief": {"id": nb[0], "created": nb[1]} if nb else None,
                "counts": status_counts(), "notes": notes_view(self.access().get("device")), "tray": tray_view(prof),
                "last": {n: kv_get("task:" + n) for n, _, _ in TASKS},
                "candidates": cand, "articles": arts, "rows": rows,
                "modules": enabled_modules(prof),
                "data": {"month_gb": round(month_used() / 1e9, 2), "over": over_budget(), "disk_mb": disk_mb(),
                         "budget_gb": usage_cfg()["budget_gb"], "mode": usage_mode()}})
        if p == "/api/storage":
            return self.send(200, storage())
        if p == "/api/activity":
            return self.send(200, activity_query(q))
        if p in ("/api/activity/item", "/api/activity/raw"):
            i = as_int(g("id"), 0)
            with TRAFFIC_LOCK:
                e = next((x for x in [*TRAFFIC, *TRAFFIC_FAILED] if x["id"] == i), None)
            if not e:
                return self.send(404, {"error": "That entry has aged out."})
            raw, text = activity_body(e) if e.get("body") else (None, "")
            if p == "/api/activity/raw":
                # Always plain text in a sandbox: a saved page must never run as part of this one.
                return self.send(200, text, "text/plain", {"Content-Security-Policy": "sandbox",
                                                           "Content-Disposition": f'attachment; filename="piquet-reply-{i}.txt"'})
            cap = 400_000
            return self.send(200, {**e, "text_body": text[:cap], "body_cut": len(text) > cap, "body_len": len(text)})
        if p == "/api/log":
            return self.send(200, log_query(q))
        if p == "/api/encyclopedia/preprint":
            return self.send(200, enc_preprint_list())
        if p == "/api/handfiles":
            return self.send(200, {"files": hand_files()})
        if p == "/api/evidence":
            return self.send(200, ev_state())
        if p == "/api/evidence/cleanproof":
            try:
                with open(os.path.join(DATA, "cleanproof.json"), encoding="utf-8") as f:
                    return self.send(200, json.load(f))
            except (OSError, ValueError):
                return self.send(200, {})
        if p == "/api/evidence/preview":
            c_ = q.get("c", [""])[0]
            if c_ not in EV_COLLECTIONS:
                return self.send(400, {"error": "Not a kept collection"})
            try:
                return self.send(200, ev_derive_preview(c_) if EV_COLLECTIONS[c_].get("derive") else ev_preview(c_))
            except (ValueError, OSError) as e:
                return self.send(400, {"error": str(e)[:200]})
        if p == "/api/forces":
            return self.send(200, forces_state())
        if p == "/api/strikes/import":
            return self.send(200, strike_import_state())
        if p == "/api/inventory":
            return self.send(200, source_inventory())
        if p == "/api/acceptance":
            try:
                return self.send(200, acc_history(g("pack")) if g("pack") else acc_all())
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/strikes/audit":
            return self.send(200, strike_audit(g("t") or None))
        if p == "/api/ipguard":
            return self.send(200, ip_guard_view())
        if p == "/api/ipreputation":
            return self.send(200, {**ip_reputation(), "guard": ip_guard_view()})
        if p == "/api/advisor":
            return self.send(200, adv_view())
        if p == "/api/quarantine":
            return self.send(200, quarantine_view())
        if p == "/api/claims/trace":
            return self.send(200, {**claims_trace_status(), "estimate": claims_trace_estimate()})
        if p == "/api/claims":
            pg = g("page")
            return self.send(200, claims_view(int(pg) if pg.isdigit() else None, g("q"), g("state")))
        if p == "/api/checks":
            if g("id"):
                try:
                    return self.send(200, checks_get(g("id")))
                except LookupError as e:
                    return self.send(404, {"error": str(e)})
            return self.send(200, checks_state())
        if p == "/api/tests":
            return self.send(200, {"tests": tests_all(), "cur": test_current(), "buttons": test_buttons() if g("buttons") else None,
                                   "fns": test_functions() if g("fns") else None})
        if p == "/api/test":
            try:
                return self.send(200, test_get(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/timings":
            return self.send(200, req_times())
        if p == "/api/log/summary":
            return self.send(200, log_summary(max(1, min(336, float(g("hours", "24") or 24)))))
        if p == "/api/briefs":
            rows = db().execute("SELECT id, kind, created FROM briefs ORDER BY created DESC LIMIT 60").fetchall()
            return self.send(200, [{"id": a, "kind": b, "created": c} for a, b, c in rows])
        if p == "/api/pages":
            return self.send(200, kv_get("pages", {}) or {})
        if p == "/api/deployments":
            f = {k: g(k) for k in ("force", "country", "kind", "group", "gkind", "region", "theater", "src") if g(k)}
            if g("format") == "csv":
                return self.send(200, dep_csv(dep_filter(dep_all(), f)), "text/csv", {"Content-Disposition": 'attachment; filename="deployments.csv"'})
            return self.send(200, dep_view(f))
        if p == "/api/deployments/sources":
            return self.send(200, dep_sources(g("force"), g("theater"), g("scope") if g("scope") in ("in", "near") else "all", g("command"),
                                              g("src") if g("src") in ("official", "news") else ""))
        if p == "/api/commands":
            return self.send(200, commands_view())
        if p == "/api/command":
            cv = command_view(g("id"))
            return self.send(200, cv) if cv else self.send(404, {"error": "No such command"})
        if p == "/api/commands/manage":
            return self.send(200, {"commands": [{k: c.get(k) for k in ("id", "name", "short", "kind", "hq", "countries", "seas", "feed", "leader", "leader_since", "edited")} for c in commands_all()],
                                   "places": com_place_list()})
        if p == "/api/calendar":
            pg = g("page", "politics")
            if pg not in CAL_PAGES and pg != "all":
                return self.send(400, {"error": "Unknown page"})
            return self.send(200, cal_view(pg, g("days", "30"), g("tag", ""), [k for k in g("kinds", "").split(",") if k in CAL_KINDS] or None))
        if p == "/api/elections":
            return self.send(200, elex_view() or {"none": True, "date": elex_date().isoformat()})
        if p == "/api/studio":
            # Everything the publications page and editorial mode share. Secrets stay here.
            hs = [{"id": a, "created": b} for a, b in db().execute("SELECT id, created FROM handoffs ORDER BY created DESC LIMIT 30").fetchall()]
            bs = [{"id": a, "kind": b, "created": c} for a, b, c in db().execute("SELECT id, kind, created FROM briefs ORDER BY created DESC LIMIT 30").fetchall()]
            return self.send(200, {"pubs": sorted(({**{k: v for k, v in x.items() if k != "layout"}, "cache": x.get("cache") or clean_pub_cache(None), **pub_cache_public(x)} for x in pubs().values()), key=lambda x: -x["updated"]),
                                   "cache_modes": PUB_CACHE_MODES,
                                   "people": list(people().values()), "roles": PERSON_ROLES, "accounts": accounts_public(),
                                   "social": {k: {"label": v["label"], "limit": v["limit"], "fields": v["fields"]} for k, v in SOCIAL_KINDS.items()},
                                   "kinds": PUB_KINDS, "briefs": bs, "handoffs": hs,
                                   "layouts": layouts_meta(), "saved": saved_public(), "themes_saved": kv_get("themes_saved") or [], "starters": [{"id": "starter:" + k, "name": v["name"], "about": v["about"]} for k, v in starter_layouts().items()],
                                   "modules": [{"id": k, "name": module_def(k)["name"]} for k in MODULE_SOURCES if k in enabled_modules(prof)],
                                   "scopes": scope_menu(),
                                   # What one push carries, by the dossiers' servers as last read (no request is made for it).
                                   "push_max": min([(NTFY_LIMITS.get(d["server"].rstrip("/")) or (0, {"file": NTFY_FILE_DEFAULT}))[1]["file"] for d in dossiers() if d["active"]] or [NTFY_FILE_DEFAULT]),
                                   "pol_filters": {"d": {k: v["name"] for k, v in desks().items()}, "w": {**POL_WHERE, **{k: k for k in POL_STATES}},
                                                   "k": {k: v[0] for k, v in POL_KINDS.items()}, "t": {k: v[0] for k, v in POL_TOPICS.items()}},
                                   "elex": elex_menu(),
                                   "cal": {"pages": {"all": "Everything", **CAL_PAGES}, "kinds": CAL_KIND_ONE, "ranges": {str(n): f"{n} days" for n in CAL_DAYS},
                                           "tags": {**{t["id"]: t["name"] for t in load_theaters()}, **{x["id"]: x["name"] for x in load_groups()}}},
                                   "dep": (lambda v: {k: v[k] for k in ("kinds", "srcs", "forces", "countries", "regions", "groups", "gkinds", "theaters")})(dep_view()),
                                   "boards": boards_menu(), "reports": rep_menu(), "profiles": profs_menu(), "com": com_menu(), "bal": bal_menu(), "gfx": gfx_menu(),
                                   "dossiers": [{"id": d["id"], "name": d["name"], "sealed": bool(d["encrypt"].get("on"))} for d in dossiers()]})
        if p in ("/api/network", "/api/network.csv"):
            f = {k: g(k, "") for k in ("feat", "site", "show", "q")}
            if p.endswith(".csv"):
                return self.send(200, net_csv(**f), "text/csv; charset=utf-8",
                                 extra={"Content-Disposition": f'attachment; filename="piquet-network-{datetime.now(TZ):%Y-%m-%d}.csv"'})
            return self.send(200, net_view(before=g("before") or None, **f))
        if p == "/api/codemap":
            return self.send(200, {"sections": code_map(), "commit": VERSION["commit"]})
        if p == "/api/sources/kind":
            return self.send(200, source_kind(g("url")))
        if p == "/api/sources.txt":
            return self.send(200, sources_export(), "text/plain; charset=utf-8",
                             extra={"Content-Disposition": 'attachment; filename="sources.txt"'})
        if p == "/api/layouts/state":
            return self.send(200, {"dossiers": layouts_state(), "saved": saved_public()})
        if p == "/api/pubs/get":
            x = pubs().get(g("id"))
            return self.send(200, x) if x else self.send(404, {"error": "No such publication"})
        if p == "/api/brief.doc":
            r = db().execute("SELECT data FROM briefs WHERE id=?", (g("id"),)).fetchone()
            if not r:
                return self.send(404, {"error": "No brief with that id"})
            return self.send(*brief_file(json.loads(r[0]), {"preset": g("layout", "piquet")}, g("as", "pdf")))
        if p in ("/api/brief", "/api/brief.txt"):
            r = db().execute("SELECT data FROM briefs WHERE id=?", (g("id"),)).fetchone()
            if not r:
                return self.send(404, {"error": "No brief with that id"})
            b = json.loads(r[0])
            note_brief_read(b.get("kind"))
            if p.endswith(".txt"):
                return self.send(200, brief_text(b), "text/plain")
            hay = PICTURE.get("hay", {})
            for rid, rep in b["reports"].items():
                h = hay.get(rid) or " ".join(m["title"] + " " + (m.get("lede") or "") for m in rep["members"][:30])
                rep["you"] = tailor(rep, prof, h)
                rep["spark"] = spark(rep["members"], b["created"])
                rep["n_countries"] = len(rep["coverage"]["country"])
                rep["n_core"] = rep["coverage"]["tier"].get("1", 0)
                rep["recent"] = sum(1 for m in rep["members"] if b["created"] - m["published"] < 6 * 3600)
            mine = sorted((rep for rep in b["reports"].values() if rep["you"]["local"] or rep["you"]["pri"]),
                          key=lambda r: -(r["score"] + r["you"]["boost"]))
            b["for_you"] = [r["id"] for r in mine[:8]]
            # Flash and Immediate counts before sections are thinned, so the totals stay true.
            b["counts"]["flash"] = sum(1 for i in b["priority"] if b["reports"].get(i, {}).get("level") == "FLASH")
            b["counts"]["immediate"] = sum(1 for i in b["priority"] if b["reports"].get(i, {}).get("level") == "IMMEDIATE")
            return self.send(200, show_once(b, BRIEF_ORDER))
        if p == "/api/topics":
            runs, mine = kv_get("topic_runs", {}), kv_get("topics", {})
            return self.send(200, [{**runs.get(k, {}), "name": k, "terms": v, "removable": k in mine}
                                   for k, v in all_topics().items()])
        if p == "/api/wire/updates":
            return self.send(200, wire_updates())
        if p == "/api/wire":
            # Newest first, 20 at a time; before= gives the reports older than that time (Older reports).
            before, lim = (float(g("before")) if re.fullmatch(r"\d+(\.\d+)?", g("before") or "") else 0), max(1, min(100, as_int(g("n"), 20)))
            rows = (db().execute("SELECT kind, data FROM wire WHERE ts < ? ORDER BY ts DESC LIMIT ?", (before, lim)) if before
                    else db().execute("SELECT kind, data FROM wire ORDER BY ts DESC LIMIT ?", (lim,))).fetchall()
            return self.send(200, wire_marks([dict(json.loads(d), kind=k) for k, d in rows]))
        if p in ("/api/dossiers/encpages", "/api/dossiers/encpages/pdf"):
            d = dossier(g("id"))
            if not d:
                return self.send(404, {"error": "No such dossier"})
            if p.endswith("pdf"):
                try:
                    return self.send(200, dossier_enc_pdf(d), "application/pdf", {"Content-Disposition": 'inline; filename="prose-preview.pdf"'})
                except LookupError as e:
                    return self.send(404, {"error": str(e)})
                except ValueError as e:
                    return self.send(503, {"error": str(e)})
            return self.send(200, dossier_enc(d))
        if p == "/api/chatbots":
            return self.send(200, chats_view())
        if p == "/api/dossiers":
            v = dossiers_view()
            return self.send(200, v if self.access()["owner"] else dossier_redact(v))
        if p == "/api/system":
            return self.send(200, system_info())
        if p == "/api/bandwidth":
            return self.send(200, bw_view())
        if p == "/api/usage/where":
            return self.send(200, usage_where(as_int(g("days"), 30)))
        if p == "/api/history":
            return self.send(200, usage_history(g("span", "day")))
        if p == "/api/chrome":
            return self.send(200, chrome_view())
        if p == "/api/setup/check":
            return self.send(200, setup_check(net=g("net", "1") == "1"))
        if p == "/api/traces":
            return self.send(200, {"traces": traces_list(), "busy": STATE["busy"], "profiles": entities_list(), "forms": entity_forms()})
        if p == "/api/lookup":
            return self.send(200, lookup_local(g("q")))
        if p == "/api/fingerprints":
            # The Fingerprints tab: a search of the store, and its size.
            try:
                found = fp_search(g("q"), g("by", "any"), g("from") or None, g("to") or None,
                                  [x for x in g("levels").split(",") if x], int(g("n", "100") or 100))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, {"results": found, "stats": fp_stats(), "levels": FP_LEVEL_NAMES, "by": FP_SEARCH_BY})
        if p == "/api/fingerprint":
            key = g("key") or (fp_by_url(g("url")) if g("url") else None)
            card = fp_get(key) if key else None
            return self.send(200, card) if card else self.send(404, {"error": "No fingerprint for that article."})
        if p == "/api/fingerprints/sources":
            return self.send(200, {"sources": fp_sources()})
        if p == "/api/lookup/wikidata":
            try:
                return self.send(200, {"results": lookup_wikidata(g("q"))})
            except DataCapReached as e:
                return self.send(409, {"error": str(e)})
            except (OSError, ValueError) as e:
                return self.send(502, {"error": f"Wikidata did not answer: {e}"})
        if p == "/api/board":
            o = g("owner")
            if not note_owner_ok(o):
                return self.send(404, {"error": "No such profile or trace"})
            return self.send(200, {"board": board_get(o), "sources": board_sources(o)})
        if p == "/api/board/svg":
            o = g("owner")
            if not note_owner_ok(o):
                return self.send(404, {"error": "No such profile or trace"})
            svg = board_svg(board_get(o), g("frame") or "")
            if not svg:
                return self.send(404, {"error": "Nothing to export"})
            return self.send(200, "<?xml version='1.0' encoding='UTF-8'?>\n" + svg, "image/svg+xml", {"Content-Disposition": 'attachment; filename="board.svg"'})
        if p == "/api/report/options":
            try:
                return self.send(200, rep_options(g("owner")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/incbf":
            return self.send(200, incbf_view())
        if p == "/api/baseplan":
            return self.send(200, bp_view([x for x in g("pages").split(",") if x] or None, g("pace") or "normal"))
        if p == "/api/mapcountry":
            try:
                lat, lon = g("lat"), g("lon")
                at = (float(lat), float(lon)) if re.fullmatch(r"-?\d+(?:\.\d+)?", lat or "") and re.fullmatch(r"-?\d+(?:\.\d+)?", lon or "") else None
                return self.send(200, map_country(g("c"), at))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/provinces":
            return self.send(200, prov_view(g("c")))
        if p == "/api/provinces/status":
            return self.send(200, prov_status())
        if p == "/api/mapregion":
            return self.send(200, region_forces(g("c")))
        if p == "/api/battlefrom":
            try:
                return self.send(200, battle_from(g("theater"), int(g("span", "7")) if g("span", "7").isdigit() else 0, g("key")))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if p == "/api/tfr":
            return self.send(200, tfr_view())
        if p == "/api/maplive":
            try:
                return self.send(200, map_live(g("src"), g("since")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/worldmap":
            try:
                asp = g("aspect")
                # The whole world, or one section of it (the CIP page's map: x:<section>).
                src = g("src") if (g("src") or "").partition(":")[2] in MAP_SECTION else "x:world"
                return self.send(200, theater_map(src, "all", aspect=float(asp) if re.fullmatch(r"\d+(?:\.\d+)?", asp or "") else None))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/theatermap":
            try:
                day = lambda v: datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=TZ).timestamp() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or "") else None
                hi = day(g("to"))
                asp = g("aspect")
                asp = float(asp) if re.fullmatch(r"\d+(?:\.\d+)?", asp or "") else None
                return self.send(200, theater_map(g("src"), g("kind"), day(g("from")), hi + 86399 if hi else None, aspect=asp))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p in ("/api/writer/held", "/api/writer/get", "/api/writer/source", "/api/writer/drafts", "/api/writer/search"):
            try:
                if p == "/api/writer/source":
                    return self.send(200, writer_source(g("id"), g("url")))
                if p == "/api/writer/drafts":
                    return self.send(200, {"drafts": writer_drafts(g("lead"))})
                if p == "/api/writer/search":
                    return self.send(200, {"items": board_search(g("q"))})
                return self.send(200, writer_held(g("owner"), g("lead")) if p == "/api/writer/held" else writer_get(g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/costs":
            return self.send(200, cost_view())
        if p == "/api/balance/log":
            try:
                return self.send(200, bal_log(g("kind"), g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/specs":
            try:
                return self.send(200, specs_lookup(g("country"), g("type"), g("group")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p in ("/api/counts", "/api/counts/scope", "/api/counts/countries"):
            try:
                up = int(g("upto")) if re.fullmatch(r"\d{4}", g("upto") or "") else None
                if p == "/api/counts/countries":
                    return self.send(200, counts_countries())
                return self.send(200, counts_scope(g("kind"), g("id"), up) if p.endswith("scope") else counts_country(g("country"), up))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/balance/scope":
            try:
                return self.send(200, bal_scope(g("kind"), g("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/balance/file":
            got = bal_file(g("name"))
            if not got:
                return self.send(404, {"error": "No such copy kept."})
            return self.send(200, got[0], got[1], {"Content-Disposition": f'inline; filename="{g("name")}"'})
        if p == "/api/balance":
            return self.send(200, {**bal_state(), "meta": {k: v for k, v in bal_meta().items() if k != "on"}, "on": bool(bal_meta().get("on")), "sources": bal_sources(),
                                   "failed": bal_failed(), "off": sorted(bal_off())})
        if p == "/api/pastscan":
            return self.send(200, {**past_state(), "run": PAST["run"]})
        if p == "/api/popout":
            try:
                day = lambda v, end=False: datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=TZ).timestamp() + (86399 if end else 0) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or "") else None
                lo, hi = day(g("from")), day(g("to"), True)
                return self.send(200, popout(g("kind"), g("key"), lo, hi) if lo and hi and lo <= hi else popout(g("kind"), g("key")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/spread/pics":
            try:
                return self.send(200, {"pics": spread_pictures(g("id"))})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if p == "/api/spread/lib":
            try:
                raw, ct = writer_lib_file(g("k"))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            return self.send(200, raw, ct, {"Cache-Control": "private, max-age=86400"})
        if p == "/api/spread/pic":
            got = spread_pic(g("u"))
            if not got:
                return self.send(404, {"error": "No picture"}, extra={"Cache-Control": "max-age=600"})
            head, b64 = got.split(",", 1)
            return self.send(200, base64.b64decode(b64), head[5:].split(";")[0], {"Cache-Control": "private, max-age=86400"})
        if p == "/api/report/file":
            as_ = g("as") if g("as") in ("md", "text", "pdf", "html") else "pdf"
            code, body, typ = rep_file(g("id"), as_)
            if code != 200:
                return self.send(code, body)
            r = rep_get(g("id"))
            ext = {"md": "md", "text": "txt", "pdf": "pdf", "html": "html"}[as_]
            dl = {"Content-Disposition": f'attachment; filename="{rep_slug(r)}.{ext}"'} if g("dl") == "1" else {}
            return self.send(200, body, typ, dl)
        if p == "/api/board/search":
            return self.send(200, {"results": board_search(g("q"))})
        if p == "/api/board/gdelt":
            try:
                return self.send(200, {"results": board_gdelt(g("q"))})
            except DataCapReached as e:
                return self.send(409, {"error": str(e)})
            except (OSError, ValueError) as e:
                return self.send(502, {"error": f"GDELT did not answer: {e}"})
        if p == "/api/notes":
            return self.send(200, {"notes": notes_list(g("owner"), g("which", "both") if g("which", "both") in NOTE_PICK else "both")})
        if p == "/api/entity/marks":
            e = entity_get(g("id"))
            return self.send(200, {"marks": not_them_marks(e, g("title"))}) if e else self.send(404, {"error": "No such profile"})
        if p == "/api/entity":
            v = entity_view(g("id"))
            return self.send(200, dict(v, forms=entity_forms())) if v else self.send(404, {"error": "No such profile"})
        if p == "/api/keys":
            return self.send(200, {"keys": free_keys_view()})
        if p == "/api/llm":
            from piquet.prosetrace import llm_view
            return self.send(200, llm_view())
        if p == "/api/keys/ready":
            return self.send(200, {"tokens": tokens_ready()})
        if p == "/api/keys/acled":
            return self.send(200, acled_status())
        if p == "/api/trace":
            v = trace_view(g("id"))
            return self.send(200, v) if v else self.send(404, {"error": "No such trace"})
        if p == "/api/trace/pic":
            # A traced report's picture as held: nothing is downloaded for it here.
            d = next((x for x in trace_docs(g("id")) if x.get("url") == g("u")), None) if re.fullmatch(r"[\w-]{1,40}", g("id")) else None
            got = image_data(d["pic"]["url"], fetch=False) if d and (d.get("pic") or {}).get("url") else ""
            if not got:
                return self.send(404, {"error": "No picture"}, extra={"Cache-Control": "max-age=600"})
            head, b64 = got.split(",", 1)
            return self.send(200, base64.b64decode(b64), head[5:].split(";")[0], {"Cache-Control": "private, max-age=86400"})
        if p == "/api/trace/doc":
            d = trace_doc(g("id"), g("url"))
            return self.send(200, d) if d else self.send(404, {"error": "No such report in this trace"})
        if p == "/api/trace/marks":
            v = trace_marks(g("id"), g("url") or "")
            return self.send(200, v) if v else self.send(404, {"error": "No such trace"})
        if p == "/api/trace/redline":
            v = trace_redline(g("id"), g("url"))
            return self.send(200, v) if v else self.send(404, {"error": "No such report in this trace"})
        if p == "/api/estimate":
            try:
                return self.send(200, data_ask(g("what"), q))
            except (ValueError, LookupError) as e:
                return self.send(400, {"error": str(e)})
        if p == "/api/trace/test":
            return self.send(200, trace_test([w.strip() for w in g("words").split(",")], as_int(g("need"), 2), g("event")))
        if p == "/api/trace/suggest":
            v = trace_suggest(g("event"))
            return self.send(200, v) if v else self.send(404, {"error": "That event has aged out of the window."})
        if p == "/api/trace/export":
            if g("format") == "json":
                v = trace_view(g("id"))
                if not v:
                    return self.send(404, {"error": "No such trace"})
                v["full"] = trace_docs(g("id"))
                return self.send(200, v, "application/json", {"Content-Disposition": f'attachment; filename="piquet-trace-{g("id")}.json"'})
            txt = trace_export(g("id"), notes=g("notes", "both"))
            return self.send(200, txt, "text/markdown", {"Content-Disposition": f'attachment; filename="piquet-trace-{g("id")}.md"'}) \
                if txt else self.send(404, {"error": "No such trace"})
        if p == "/api/notify":
            n = notify_cfg()
            n["smtp_pass"] = "********" if n["smtp_pass"] else ""
            if not self.access()["owner"]:
                n = dict({k: v for k, v in n.items() if k not in NOTIFY_SECRETS}, hidden=True)
            return self.send(200, {"notify": n, "brief_times": brief_times(), "handoff_time": handoff_time(),
                                   "log": kv_get("notify_log", [])[-20:],
                                   "update_check": update_check_on(), "verify_updates": CFG.get("verify_updates", True), "auto_update": auto_update_on(),
                                   "signers": len(trusted_signers()), "update_source": update_source_view()})
        if p == "/api/mysources":
            rows = {r["name"]: r for r in source_rows()}
            out = []
            for m in kv_get("my_sources", []) or []:
                s = my_source(m)
                k = (REG.for_host(s["domains"][0]) or s) if s else None
                r = rows.get(k["name"]) if k else None
                out.append(dict(m, state=(r or {}).get("state", "none"), why=(r or {}).get("why", ""),
                                day=(r or {}).get("day", 0), at=(r or {}).get("at")))
            return self.send(200, {"sources": out, "labels": MY_LABELS})
        if p == "/api/social":
            return self.send(200, social_view(q))
        if p == "/api/shows":
            return self.send(200, shows_view())
        if p == "/api/radio":
            return self.send(200, radio_view())
        if p == "/api/handoffs":
            rows = db().execute("SELECT id, kind, start, end, created, data FROM handoffs ORDER BY start DESC, kind").fetchall()
            out = []
            for i, k, st, en, cr, d in rows:
                h = json.loads(d)
                out.append({"id": i, "kind": k, "start": st, "end": en, "created": cr, "title": h["title"],
                            "partial": h.get("partial"), "precedence": h["precedence"], "counts": h["counts"],
                            "briefs": len(h["briefs"])})
            return self.send(200, out)
        if p == "/api/handoff":
            r = db().execute("SELECT data FROM handoffs WHERE id=?", (g("id"),)).fetchone()
            if not r:
                return self.send(404, {"error": "No handoff with that id"})
            h, fmt = json.loads(r[0]), (g("format") if g("format") in FORMATS else "json")
            dl = {"Content-Disposition": f'attachment; filename="piquet-{h["id"]}.{fmt}"'} if g("dl") == "1" else {}
            if fmt == "json":
                h = show_once(dict(h, top=h["top"][:6]), HANDOFF_ORDER)
                h["wormhole"] = (kv_get("handoff_wh") or {}).get(h["id"])
            if fmt in ("txt", "md"):
                return self.send(200, handoff_text(h, fmt), "text/markdown" if fmt == "md" else "text/plain", dl)
            if fmt == "html":
                return self.send(200, report_html({"title": h["title"]}, handoff_text(h)), "text/html", dl)
            return self.send(200, h, "application/json", dl)
        if p == "/api/screport":
            r = db().execute("SELECT data FROM scbriefs WHERE id=?", (g("id"),)).fetchone()
            if not r:
                return self.send(404, {"error": "No report for that day"})
            rep, fmt = json.loads(r[0]), (g("format") if g("format") in FORMATS else "json")
            dl = {"Content-Disposition": f'attachment; filename="simply-cyber-{rep["id"]}.{fmt}"'} if g("dl") == "1" else {}
            if fmt in ("txt", "md"):
                return self.send(200, sc_text(rep), "text/plain", dl)
            if fmt == "html":
                return self.send(200, report_html({"title": rep["episode"]}, sc_text(rep)), "text/html", dl)
            return self.send(200, rep, "application/json", dl)
        if p == "/api/trash":
            # Recently deleted, newest first: what can be restored and until when; only the kinds this device
            # may restore (maps, map books, graphics, dossiers, publications and layouts too).
            kinds = [k for k in (g("kind") or "").split(",") if k]
            return self.send(200, [x for x in trash_list() if (not kinds or x["kind"] in kinds) and self.can(TRASH_NEED.get(x["kind"], "owner"))])
        if p in ("/api/revs", "/api/revs/get", "/api/revs/compare"):
            # An editor's revisions: the list, one revision whole, or what restoring it would change.
            kind, oid = g("kind"), g("id")
            if kind not in REV_KINDS:
                return self.send(404, {"error": "Nothing like that keeps revisions."})
            if not self.can(REV_KINDS[kind]["need"]):
                return self.send(403, {"error": NO_ACCESS, "access": False})
            try:
                if p == "/api/revs":
                    REV_KINDS[kind]["get"](oid)
                    return self.send(200, {"kind": kind, "id": oid, "revs": rev_list(kind, oid), "label": REV_KINDS[kind]["label"]})
                if p == "/api/revs/get":
                    return self.send(200, rev_get(kind, oid, as_int(g("rev"), 0)))
                return self.send(200, rev_compare(kind, oid, as_int(g("rev"), 0), as_int(g("against"), 0) or None))
            except (LookupError, KeyError) as e:
                return self.send(404, {"error": str(e).strip("'")})
        if p == "/api/reports":
            rows = db().execute("SELECT id, title, created FROM reports ORDER BY created DESC LIMIT 100").fetchall()
            return self.send(200, [{"id": a, "title": b, "created": c} for a, b, c in rows])
        if p == "/api/report":
            r = db().execute("SELECT data FROM reports WHERE id=?", (g("id"),)).fetchone()
            if not r:
                return self.send(404, {"error": "No saved report with that id"})
            rep, fmt = json.loads(r[0]), (g("format") if g("format") in FORMATS else "json")
            name = re.sub(r"[^\w-]+", "-", rep["title"]).strip("-")[:60] or "report"
            dl = {"Content-Disposition": f'attachment; filename="{name}.{fmt}"'} if g("dl") == "1" else {}
            if fmt == "md":
                return self.send(200, report_text(rep, "md"), "text/markdown", dl)
            if fmt == "txt":
                return self.send(200, report_text(rep, "txt"), "text/plain", dl)
            if fmt == "html":
                return self.send(200, report_html(rep), "text/html", dl)
            return self.send(200, rep, "application/json", dl)
        self.send(404, {"error": "Not found"})

    def _post(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self.host_ok():
            return self.send(421, {"error": "Unknown host name"})
        if not self.same_origin():
            return self.send(403, {"error": "Request from another site refused"})
        if u.path == "/api/stack/checkin":
            # A host's check-in script: its own key in a header, no sign-in (stack.py CHECKIN_SH).
            try:
                return self.send(200, sw_checkin(self.headers.get("X-Piquet-Stack") or "", self.body() or {}))
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
        if u.path.startswith("/api/live/") and self.headers.get("X-Piquet") != "1":
            return self.send(403, {"error": "Request refused"})
        if u.path == "/api/live/join":
            b = self.body()
            try:
                r = live_join(b.get("code"), b.get("name"), self.client_address[0])
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except (LookupError, ValueError) as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, {"ok": True}, extra={"Set-Cookie": f"gk={r['token']}; Path=/; SameSite=Strict; HttpOnly"})
        if u.path == "/api/access/request":
            if self.headers.get("X-Piquet") != "1" or self.this_computer():
                return self.send(403, {"error": "Request refused"})
            dev = self.device_id()
            try:
                r = request_new(dev, self.client_address[0], self.headers.get("User-Agent") or "", self.body())
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, r, extra={"Set-Cookie": f"wd={dev}; Path=/; Max-Age={SIGNIN_DAYS * 86400}; SameSite=Lax; HttpOnly"})
        if u.path in ("/api/signin", "/api/signout"):
            if self.headers.get("X-Piquet") != "1":
                return self.send(403, {"error": "Request refused"})
            if self.this_computer():
                return self.send(200, {"ok": True, "host": True})
            if u.path == "/api/signout":
                signin_out(self.cookie("ws"))
                return self.send(200, {"ok": True}, extra={"Set-Cookie": "ws=; Path=/; Max-Age=0; SameSite=Lax; HttpOnly"})
            b = self.body()
            try:
                token, why = signin_try(str(b.get("key") or ""), self.client_address[0], self.device_id(),
                                        None if b.get("new") is None else str(b.get("new")))
            except ValueError as e:
                return self.send(400, {"error": str(e), "change": True})
            if why == KEY_CHANGE:
                return self.send(409, {"change": True, "min": KEY_MIN})
            if not token:
                return self.send(403 if not key_is_set() else 401, {"error": why})
            return self.send(200, {"ok": True}, extra={"Set-Cookie": self.signin_cookies(token)})
        cookie = self.live_cookie()
        pid = live_guest(cookie, self.client_address[0]) if cookie else None
        if pid:
            if self.live_route("POST", u.path, q, pid) is None:
                return self.send(403, {"error": "Guests can open only the board."})
            return None
        if cookie and u.path in ("/api/live/ops", "/api/live/hi", "/api/live/leave", "/api/live/ask") and not (isinstance(self.body(), dict) and self.body().get("pid")):
            return self.send(410, {"error": "The session has ended.", "ended": True}, extra={"Set-Cookie": "gk=; Path=/; Max-Age=0; SameSite=Strict; HttpOnly"})
        if not self.authed(q):
            return self.send(401, {"error": "Sign in with the access key", "signin": True})
        if u.path.startswith("/api/") and self.headers.get("X-Piquet") != "1":
            # Only this program's own page sends this header. A form or script on another site cannot.
            return self.send(403, {"error": "Request refused"})
        if self.gate("POST", u.path):
            return None
        if u.path.startswith("/api/displays/"):
            b = self.body() or {}
            try:
                if u.path == "/api/displays/save":
                    return self.send(200, disp_save(str(b.get("dev") or ""), b))
                if u.path == "/api/displays/send":
                    return self.send(200, disp_send([str(x) for x in (b.get("devs") or [])][:40], b.get("item") or {}, "add" if b.get("how") == "add" else "now"))
                if u.path == "/api/displays/clear":
                    return self.send(200, disp_save(str(b.get("dev") or ""), {"takeover": None}))
                if u.path == "/api/displays/add":
                    device_lock(str(b.get("dev") or ""), "briefshow", self.access())
                    return self.send(200, displays_view())
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path.startswith("/api/stack/"):
            try:
                acc = self.access()
                return self.send(200, sw_api_post(u.path, self.body() or {}, "host" if acc.get("device") in (None, "host") else device_label(acc.get("device"))))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/plugins":
            return self.send(200, plugins_set(self.body().get("set") or {}))
        if u.path == "/api/provinces/get":
            # Province outlines: the theaters' countries, or the countries named (after the estimate, askData "provinces").
            b = self.body()
            cs = prov_theater_countries() if b.get("theaters") else [str(c)[:80] for c in (b.get("countries") or [])][:300]
            return self.send(200, prov_fill(cs))
        if u.path == "/api/keys/acled/import":
            # An ACLED export (CSV or Excel) downloaded by hand from myACLED: the file itself as the body.
            n = int(self.headers.get("Content-Length") or 0)
            if n > 80_000_000:
                return self.send(413, {"error": "That file is over 80 MB; export fewer countries or a shorter time."})
            try:
                return self.send(200, dict(acled_import(self.rfile.read(n), q.get("name", [""])[0]), status=acled_status()))
            except (ValueError, KeyError, zipfile.BadZipFile, csv.Error) as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path == "/api/keys/acled/pull":
            n = acled_cycle(force=True)
            return self.send(200, {"kept": n, "status": acled_status()})
        if u.path == "/api/maplayers/kml":
            # A KML or KMZ: the file itself as the body (up to KML_MAX_MB), or {"url": ...} as JSON for an address.
            n = int(self.headers.get("Content-Length") or 0)
            try:
                if (self.headers.get("Content-Type") or "").startswith("application/json"):
                    b = self.body()
                    added = kml_import(str(b.get("name") or ""), url=str(b.get("url") or ""))
                else:
                    if n > KML_MAX_MB * 1_000_000:
                        return self.send(413, {"error": f"That file is over {KML_MAX_MB} MB"})
                    added = kml_import(q.get("name", [""])[0], data=self.rfile.read(n))
            except (ValueError, OSError, HTTPError) as e:
                return self.send(400, {"error": str(e)[:200]})
            except Exception as e:
                return self.send(400, {"error": f"Could not read that file: {str(e)[:160]}"})
            return self.send(200, {"added": len(added), "layers": ml_list()})
        if u.path in ("/api/here", "/api/here/bye"):
            # The page's heartbeat: where it is, every few seconds; bye when the tab closes.
            b = self.body()
            page = str(b.get("page") or "")[:40]
            if u.path == "/api/here/bye":
                conn_bye("host" if self.this_computer() else self.signed_device(), page)
                return self.send(200, {})
            c = self.seen(page=page or "tab")
            if c and b.get("nav"):
                c["nav"] = str(b["nav"])[:60]
            conn_page(c, b.get("view"), b.get("title"))
            conn_buttons(c, b.get("clicks"))
            conn_sweep()
            own = self.access()["owner"]
            return self.send(200, {"host": own, "count": live_count() if own else None, "acc": self.access(),
                                   "here": presence_view(c["device"] if c else "")})
        if u.path in ("/api/access/decide", "/api/devices/welcome", "/api/devices/lock", "/api/views/save", "/api/views/delete", "/api/kiosks/save", "/api/kiosks/revoke", "/api/screens/save"):
            b = self.body()
            try:
                if u.path == "/api/screens/save":
                    return self.send(200, screen_save(b))
                if u.path == "/api/kiosks/save":
                    return self.send(200, kiosk_save(b, self.access()))
                if u.path == "/api/kiosks/revoke":
                    return self.send(200, kiosk_revoke(str(b.get("id") or ""), self.access()))
                if u.path == "/api/views/save":
                    return self.send(200, view_save(b))
                if u.path == "/api/views/delete":
                    return self.send(200, view_delete(str(b.get("id") or "")))
                if u.path == "/api/devices/lock":
                    return self.send(200, device_lock(str(b.get("device") or ""), str(b.get("view") or ""), self.access()))
                if u.path == "/api/devices/welcome":
                    return self.send(200, {"welcome": welcome_save(b)})
                request_decide(str(b.get("id") or ""), bool(b.get("approve")), str(b.get("profile") or ""), bool(b.get("block")), str(b.get("note") or ""), self.access(),
                               confirm=bool(b.get("confirm")))
                return self.send(200, requests_view())
            except NeedsConfirm as e:
                return self.send(409, {"error": str(e), "delta": e.delta})
            except PermissionError as e:
                return self.send(403, {"error": str(e), "access": False})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/advisor/decide":
            # The search advisor's proposals: only the host computer and Owner devices get this far (route "owner").
            b = self.body()
            acc = self.access()
            try:
                return self.send(200, adv_decide(b.get("items") or [], "This computer" if acc.get("host") else (acc.get("name") or "Owner")))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/guest/save", "/api/guest/apply"):
            # Guest access on Devices: the host computer and Owner devices only (route "owner").
            b = self.body()
            try:
                if u.path == "/api/guest/save":
                    guest_save(b, confirm=bool(b.get("confirm")))
                else:
                    return self.send(200, dict(devices_access_view(), applied=guest_apply_now()))
            except NeedsConfirm as e:
                return self.send(409, {"error": str(e), "delta": e.delta})
            except (LookupError, ValueError) as e:
                return self.send(400, {"error": str(e).strip("'")})
            return self.send(200, devices_access_view())
        if u.path in ("/api/devices/profile", "/api/profiles/save", "/api/profiles/delete", "/api/profiles/default"):
            # Device access: the gate lets only the host computer and Owner devices this far.
            b = self.body()
            try:
                # More access than before is refused (409, with what it adds) until the page confirms it.
                if u.path == "/api/devices/profile":
                    device_set_profile(str(b.get("device") or ""), str(b.get("profile") or ""), self.access(), confirm=bool(b.get("confirm")))
                elif u.path == "/api/profiles/save":
                    profile_save(b, confirm=bool(b.get("confirm")))
                elif u.path == "/api/profiles/delete":
                    profile_delete(str(b.get("id") or ""))
                else:
                    default_set(str(b.get("id") or ""), confirm=bool(b.get("confirm")))
            except NeedsConfirm as e:
                return self.send(409, {"error": str(e), "delta": e.delta})
            except PermissionError as e:
                return self.send(403, {"error": str(e), "access": False})
            except LookupError as e:
                return self.send(404, {"error": str(e).strip("'")})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, devices_access_view())
        if u.path.startswith("/api/connections/"):
            b = self.body()
            dev = str(b.get("device") or "")
            try:
                if u.path == "/api/connections/kick":
                    kick(dev, bool(b.get("block")))
                elif u.path == "/api/connections/unblock":
                    unblock(dev)
                elif u.path == "/api/connections/name":
                    device_name(dev, b.get("name"))
                elif u.path == "/api/connections/remove":
                    device_remove(dev)
                elif u.path == "/api/connections/ban":
                    device_ban(dev)
                elif u.path == "/api/connections/unban":
                    device_unban(str(b.get("id") or dev))
                else:
                    return self.send(404, {"error": "No such action"})
            except LookupError as e:
                return self.send(404, {"error": str(e).strip("'")})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, connections_view(as_int(q.get("hours", ["24"])[0], 24)))
        conn_action(self.seen(start=True), u.path, self.body())
        if u.path.startswith("/api/live/") and self.live_route("POST", u.path, q, None) is not None:
            return None
        if u.path.startswith("/api/dossiers/") or u.path.startswith("/api/system/") or u.path == "/api/setup/start":
            out = self.ops(u.path, q)
            if u.path.startswith("/api/dossiers/") and not self.access()["owner"] and isinstance(out[1], dict):
                out = (out[0], dossier_redact(out[1]), *out[2:])
            return self.send(*out)
        g = lambda k, d="": q.get(k, [d])[0]
        if u.path == "/api/pages":
            # One page's arrangement, or none to put the page back as it was.
            b, pages = self.body(), kv_get("pages", {}) or {}
            name = str(b.get("view") or "")
            if not re.fullmatch(r"[\w=-]{1,40}", name):
                return self.send(400, {"error": "No such page"})
            page = clean_page(b.get("layout"))
            if page:
                pages[name] = page
            else:
                pages.pop(name, None)
            if len(json.dumps(pages)) > PAGES_MAX:
                return self.send(400, {"error": "Page arrangements hold 4 MB at most. Remove a picture."})
            kv_set("pages", pages)
            return self.send(200, {"ok": True})
        if u.path.startswith(("/api/pubs/", "/api/layouts/", "/api/people", "/api/accounts", "/api/seal", "/api/social/draft", "/api/social/post", "/api/themes/", "/api/tear/", "/api/magazine/")):
            try:
                return self.send(*studio_post(u.path, self.body(), q))
            except (ValueError, LookupError) as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/toured":
            device_toured(self.access()["device"])
            return self.send(200, {"ok": True})
        if u.path == "/api/welcome":
            kv_set("welcome_done", time.time())
            kv_set("learn_seen", time.time())
            return self.send(200, {"ok": True})
        if u.path == "/api/learnseen":
            kv_set("learn_seen", time.time())
            return self.send(200, {"ok": True})
        if u.path == "/api/updatecheck":
            b = self.body()
            if "check" in b:
                kv_set("update_check", bool(b["check"]))
                log(f"update check: {'once a day' if b['check'] else 'off, Check for updates button only'}")
            if "verify" in b:
                local_cfg_set(verify_updates=bool(b["verify"]))
            err = None
            if "auto" in b:
                kv_set("auto_update", bool(b["auto"]))
                err = apply_update_timer()
                record("system", "update", "fail" if err else "ok", err or f"Automatic updates {'on' if b['auto'] else 'off'}")
            return self.send(200, {"check": update_check_on(), "verify": CFG.get("verify_updates", True), "auto": auto_update_on(), "error": err})
        if u.path == "/api/updatesource":
            try:
                return self.send(200, update_source_set(self.body()))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/checkupdate", "/api/selfupdate") and BW["block"]:
            return self.send(429, {"error": budget_blocks()})
        if u.path == "/api/checkupdate":
            if not os.path.isdir(os.path.join(ROOT, ".git")):
                return self.send(400, {"error": "This copy of Piquet wasn't installed with git, so it can't update itself."})
            try:
                return self.send(200, {"update": check_for_update(force=True), "version": VERSION})
            except RuntimeError as e:
                return self.send(502, {"error": str(e)})
        if u.path == "/api/selfupdate":
            return self.send(*self_update())
        if u.path == "/api/estimate":
            try:
                return self.send(200, data_ask(g("what"), q, self.body()))
            except (ValueError, LookupError) as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/run":
            name = g("task", "tier1")
            fn = dict({n: f for n, _, f in TASKS}, all=update_all).get(name)
            if not fn:
                return self.send(400, {"error": "Unknown task"})
            if name == "modules" and g("pages"):
                # Refresh only the pages picked: one page's button refreshes that page.
                picked = [m for m in g("pages").split(",") if m in enabled_modules(profile())]
                if not picked:
                    return self.send(400, {"error": "None of those pages is on"})
                fn = lambda: modules_cycle(only=picked)
            if name == "strikes":
                # Pressed: every source is read now (after its estimate), not only when a day has gone by.
                fn = lambda: strikes_cycle(force=True)
            if name == "commands":
                # Pressed: Wikidata's commanders are asked again too, not only once a week.
                fn = lambda: commands_cycle(force=True)
            if name != "purge" and budget_blocks():
                return self.send(409, {"error": budget_blocks()})
            if name != "purge" and pulls_paused():
                return self.send(409, {"error": "Pulls are paused. Resume them first (the status at the top, or System)."})
            if STATE["busy"]:
                return self.send(409, {"error": f"Busy: {STATE['busy']}"})
            if name in ("modules",):
                # A manual run ignores the refresh intervals of the price and traffic pulls.
                st = profile().get("state") or ""
                for k in ("prices", "traffic:" + st):
                    kv_set(k, dict(kv_get(k, {}) or {}, force=True))
            threading.Thread(target=task, args=(name, fn), daemon=True).start()
            return self.send(202, {"ok": True})
        if u.path == "/api/topic":
            if q.get("remove"):
                watch_topic(q["remove"][0], on=False)
                return self.send(200, {"ok": True})
            text = clean(g("q"))[:200]
            terms = topic_terms(text)
            if not terms:
                return self.send(400, {"error": "Type one or more topic words, separated by commas"})
            if g("watch") == "1":
                watch_topic(text)
            if g("crawl", "1") == "0":
                return self.send(200, {"ok": True, "name": text, "terms": terms})
            if budget_blocks():
                return self.send(409, {"error": budget_blocks()})
            if pulls_paused():
                return self.send(409, {"error": "Pulls are paused. Resume them first" + (
                    "; the topic is watched, so it is searched once you do." if g("watch") == "1" else ".")})
            if STATE["busy"]:
                return self.send(409, {"error": f"Busy: {STATE['busy']}. Watching it, so it will be crawled within the hour."})
            threading.Thread(target=task, args=("topic", lambda: topic_crawl(text, terms)),
                             daemon=True).start()
            return self.send(202, {"ok": True, "name": text, "terms": terms})
        if u.path == "/api/profile":
            b = self.body()
            cur = profile()
            # Numbers are checked here: a negative retention once put the purge's cutoff in the future.
            for k, lo, hi, label in (("retention_days", 3, 365, "Days to keep headline references"),
                                     ("max_data_mb", 200, 1_000_000, "The size limit in MB"),
                                     ("fp_max_mb", 100, 1_000_000, "The fingerprints' limit in MB"),
                                     ("radius_km", 1, 20_000, "The AO radius in km")):
                if b.get(k) not in (None, ""):
                    try:
                        v = float(b[k])
                    except (TypeError, ValueError):
                        v = None
                    if v is None or not lo <= v <= hi:
                        return self.send(400, {"error": f"{label} must be a number from {lo:,} to {hi:,}."})
                    b[k] = int(v)
            for k in ("country", "state", "city", "lat", "lon", "radius_km", "priorities", "regions", "modules",
                      "retention_days", "max_data_mb", "fp_max_mb", "local_sources", "ao_places", "groups"):
                if k in b:
                    cur[k] = b[k]
            cur["ao_places"] = [clean(str(x))[:60] for x in cur.get("ao_places") or [] if len(clean(str(x))) >= 3][:20]
            cur["priorities"] = [x for x in cur.get("priorities", []) if x in dict(PRIORITIES)]
            if isinstance(b.get("rank"), dict):
                cur["rank"] = rank_clean(b["rank"])
            elif "priorities" in b and (cur.get("rank") or {}).get("topics"):
                # The welcome tour sends checked priorities: checked is High, unchecked drops to Normal.
                t = cur["rank"]["topics"]
                for k, _ in PRIORITIES:
                    if k in cur["priorities"]:
                        t[k] = t[k] if t.get(k) in ("high", "top") else "high"
                    elif t.get(k) in ("high", "top"):
                        t[k] = "normal"
            if cur.get("rank"):
                # Priorities ranked High or Top are the reader's priorities everywhere else (For me, tailoring).
                cur["priorities"] = [k for k, _ in PRIORITIES if cur["rank"]["topics"].get(k) in ("high", "top")]
            cur["modules"] = [x for x in cur.get("modules", []) if x in MODULES]
            gids = {g["id"] for g in load_groups()}
            cur["groups"] = [x for x in cur.get("groups") or [] if x in gids]
            kv_set("profile", cur)
            return self.send(200, {"ok": True, "profile": cur})
        if u.path == "/api/notify":
            b = self.body()
            if not self.access()["owner"]:
                b = {k: v for k, v in b.items() if k not in NOTIFY_SECRETS}
            n = notify_cfg()
            # A new server or login needs the password typed again, so the saved one can
            # never be sent to a server someone else picked.
            moved = any(k in b and str(b[k]) != str(n[k]) for k in ("smtp_host", "smtp_port", "smtp_user"))
            if moved and b.get("smtp_pass", "********") == "********":
                n["smtp_pass"] = ""
            for k in NOTIFY_DEFAULT:
                if k in b and not (k == "smtp_pass" and b[k] == "********"):
                    n[k] = b[k]
            if isinstance(b.get("brief_times"), dict):
                bad = [v for v in b["brief_times"].values() if not valid_hhmm(v)]
                if bad:
                    return self.send(400, {"error": f"Brief times are 24-hour HH:MM, like 06:00. Not {bad[0]}."})
                kv_set("brief_times", {k: v for k, v in b["brief_times"].items() if k in BRIEF_NAMES})
            if isinstance(b.get("handoff_time"), dict):
                ht = b["handoff_time"]
                if not valid_hhmm(ht.get("time")) or as_int(ht.get("day"), -1) not in range(7):
                    return self.send(400, {"error": "The weekly handoff needs a day and a 24-hour HH:MM time, like 12:00."})
                kv_set("handoff_time", {"day": as_int(ht["day"], 6), "time": ht["time"], "how": ht.get("how") if ht.get("how") in HANDOFF_HOW else "auto"})
            kv_set("notify", n)
            return self.send(200, {"ok": True})
        if u.path == "/api/limits":
            # The System page's caps. Only the cap fields change; the mode and pulls stay as they are.
            b = self.body()
            cfg = usage_clean({k: b[k] for k in ("budget_gb", "day_gb", "strict", "cycle_day", "warn_pct", "price_gb") if k in b})
            kv_set("usage", cfg)
            bw_enforce()
            return self.send(200, bw_view())
        if u.path == "/api/incbf/start":
            try:
                return self.send(202, incbf_start(str(self.body().get("src") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/baseplan/start":
            b = self.body()
            try:
                return self.send(202, bp_start([str(x) for x in b.get("pages") or []] or None, str(b.get("pace") or "normal"), bool(b.get("resume"))))
            except (ValueError, LookupError) as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/baseplan/stop":
            try:
                return self.send(200, bp_stop())
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/incbf/stop":
            INCBF["stop"] = INCBF["run"]
            return self.send(200, incbf_view())
        if u.path == "/api/star":
            b = self.body()
            try:
                return self.send(200, star_set(str(b.get("kind") or ""), b.get("id"), bool(b.get("on", True)), str(b.get("label") or "")))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/sizelimit/run":
            return self.send(200, {"limit": cap_purge(), "fingerprints": fp_cap_purge(), "stars": stars_view()})
        if u.path == "/api/setup/optout":
            b = self.body()
            return self.send(200, {"optout": setup_optout_set(b.get("id") or "", bool(b.get("off")))})
        if u.path == "/api/setup/install":
            err = setup_install(g("id"))
            return self.send(409 if err else 202, {"error": err} if err else {"ok": True})
        if u.path == "/api/entity/save":
            try:
                return self.send(200, {"profile": entity_save(self.body())})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path == "/api/entity/refresh":
            if not entity_get(g("id")):
                return self.send(404, {"error": "No such profile"})
            try:
                entity_refresh(g("id"))
            except ValueError as e:
                return self.send(409, {"error": str(e)})
            return self.send(202, {"ok": True})
        if u.path == "/api/entity/job":
            try:
                ent_job_start(g("id"), g("kind"), self.body())
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
            return self.send(202, {"ok": True})
        if u.path == "/api/entity/account":
            b = self.body()
            try:
                a = ent_account_add(str(b.get("id") or ""), str(b.get("url") or ""))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except DataCapReached as e:
                return self.send(409, {"error": str(e)})
            except HTTPError as e:
                return self.send(502, {"error": f"The site answered {e.code}."})
            except (OSError, ValueError) as e:
                return self.send(400, {"error": str(e)})
            try:
                ent_job_start(str(b.get("id")), "social")
            except ValueError:
                pass
            return self.send(200, {"account": a})
        if u.path in ("/api/entity/confirm", "/api/entity/unlink"):
            b = self.body()
            try:
                if u.path.endswith("confirm"):
                    ent_confirm(str(b.get("id") or ""), str(b.get("cid") or ""), bool(b.get("yes")))
                else:
                    ent_unlink(str(b.get("id") or ""), str(b.get("url") or ""))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            return self.send(200, {"ok": True})
        if u.path in ("/api/entity/recid", "/api/entity/record", "/api/entity/check", "/api/entity/conn"):
            b = self.body()
            try:
                if u.path.endswith("conn"):
                    conn_set(str(b.get("id") or ""), b)
                elif u.path.endswith("recid"):
                    rec_id_set(str(b.get("id") or ""), b)
                elif u.path.endswith("check"):
                    rec_verdict(str(b.get("id") or ""), str(b.get("rid") or ""), str(b.get("verdict") or ""), "entity_checks")
                else:
                    rec_verdict(str(b.get("id") or ""), str(b.get("rid") or ""), str(b.get("verdict") or ""))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, {"ok": True})
        if u.path == "/api/entity/notthem":
            b = self.body()
            try:
                e = entity_not_them(b.get("id"), str(b.get("url") or ""), b.get("marks") if isinstance(b.get("marks"), list) else [])
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            return self.send(200, {"not_this": e["not_this"]})
        if u.path == "/api/board/save":
            b = self.body()
            try:
                return self.send(200, board_save(str(b.get("owner") or ""), b))
            except RuntimeError:
                cur = board_get(str(b.get("owner") or ""))
                return self.send(409, {"error": "This board changed on another page.", "conflict": True, "v": cur.get("v", 0), "updated": cur.get("updated") or 0, "board": cur})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path == "/api/encounters/prose":
            ec_prose_save(self.body())
            return self.send(200, ec_prose_view())
        if u.path == "/api/library/themes":
            return self.send(200, th_build_missing())
        if u.path == "/api/library/editions":
            if not self.can("ab:dossiers"):
                return self.send(403, {"error": NO_ACCESS, "access": False})
            return self.send(200, lib_editions_set(self.body()))
        if u.path == "/api/library/pickfor":
            try:
                return self.send(200, lib_pick_for((self.body() or {}).get("heads")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path in ("/api/library/send", "/api/library/topub"):
            b = self.body()
            toks = [str(t) for t in (b.get("pick") or [])][:60]
            try:
                if u.path.endswith("topub"):
                    return self.send(200, lib_to_pub(toks, str(b.get("pub") or ""), str(b.get("dossier") or ""), bool(b.get("on", True))))
                mode = str(b.get("mode") or "pdf")
                if mode != "pdf" and not self.can("ab:dossiers"):
                    return self.send(403, {"error": NO_ACCESS, "access": False})
                draft, bid = bool(b.get("draft")), str(b.get("bid") or "")
                if draft and mode != "pdf" and not self.can("ab:prose_edit"):
                    return self.send(403, {"error": "This device may not send PROSE drafts.", "access": False})
                if bid:
                    toks = list(build_read(bid).get("tokens") or toks)
                return self.send(202, lib_send_start(toks, mode, b.get("dossiers") or [], str(b.get("wormhole") or "auto"), str(b.get("layout") or "screen"),
                                                     editor_identity(self.access()), draft, bid or None))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/specs":
            b = self.body()
            try:
                return self.send(200, specs_lookup(str(b.get("country") or ""), str(b.get("type") or ""), str(b.get("group") or ""), fetch=True))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except (OSError, ValueError, HTTPError) as e:
                return self.send(502, {"error": f"The specs could not be read: {str(e)[:120]}"})
        if u.path == "/api/strikes/import":
            # A report the reader saved in their own browser (or the daily series as CSV): the file itself as the body.
            n = int(self.headers.get("Content-Length") or 0)
            if n > STRIKE_IMPORT_MAX:
                return self.send(413, {"error": f"That file is over {STRIKE_IMPORT_MAX // 1_000_000} MB"})
            try:
                strike_import(self.rfile.read(n), q.get("name", [""])[0])
                return self.send(200, strike_import_state())
            except (ValueError, RuntimeError, OSError) as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path in ("/api/acceptance/check", "/api/acceptance/run", "/api/acceptance/mark", "/api/acceptance/family"):
            b = self.body()
            try:
                who = device_label(self.device_id())
            except Exception:
                who = ""
            try:
                if u.path.endswith(("run", "check")):
                    # check: what is held (nothing downloaded); run: the live checks, after their estimate.
                    only = [str(x) for x in b.get("only")] if isinstance(b.get("only"), list) else None
                    return self.send(200, acc_run(str(b.get("pack") or ""), "live" if u.path.endswith("run") else "auto", who, only))
                if u.path.endswith("mark"):
                    return self.send(200, acc_mark(str(b.get("pack") or ""), str(b.get("item") or ""), str(b.get("result") or ""), b.get("note") or "", who))
                return self.send(200, acc_family_set(str(b.get("id") or ""), bool(b.get("on")), who))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path in ("/api/strikes/import/confirm", "/api/strikes/tally/delete"):
            b = self.body()
            try:
                who = device_label(self.device_id())
            except Exception:
                who = ""
            try:
                r = strike_import_confirm(b.get("meta") or {}, b.get("picks") or []) if u.path.endswith("confirm") else strike_tally_delete(b.get("id"), who or "you")
                return self.send(200, {**r, **strike_import_state()})
            except ValueError as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path == "/api/evidence/cleanproof":
            from piquet.cleanproof import clean_proof  # imported when called: runs a copy of Piquet in its own process
            r = clean_proof()
            record("system", "evidence", "ok" if r.get("ok") else "error", f"Clean-instance proof: {r.get('counts') or r.get('error', '')}")
            return self.send(200, r)
        if u.path in ("/api/evidence/build", "/api/evidence/rollback", "/api/evidence/retire", "/api/evidence/resolve"):
            b = self.body()
            c_ = str(b.get("c") or "")
            try:
                if u.path.endswith("resolve"):
                    r = ev_resolve(str(b.get("id") or ""), str(b.get("keep") or ""))
                elif c_ not in EV_COLLECTIONS:
                    raise ValueError("Not a kept collection")
                elif u.path.endswith("build"):
                    r = ev_derive_build(c_) if EV_COLLECTIONS[c_].get("derive") else ev_build(c_, by="you")
                elif u.path.endswith("rollback"):
                    r = ev_rollback(c_)
                else:
                    r = ev_retire(c_)
                record("system", "evidence", "ok", f"Evidence store: {u.path.rsplit('/', 1)[1]} {c_ or r.get('collection', '')}")
                return self.send(200, {**r, **ev_state()})
            except (ValueError, OSError) as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path == "/api/forces/import":
            # A page or PDF the user saved in their own browser: the file itself as the body.
            n = int(self.headers.get("Content-Length") or 0)
            if n > FORCES_IMPORT_MAX:
                return self.send(413, {"error": f"That file is over {FORCES_IMPORT_MAX // 1_000_000} MB"})
            try:
                forces_import(self.rfile.read(n), q.get("name", [""])[0])
                return self.send(200, forces_state())
            except (ValueError, RuntimeError, OSError) as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path == "/api/forces/import/confirm":
            b = self.body()
            try:
                r = forces_import_confirm(b.get("meta") or {}, b.get("picks") or [])
                return self.send(200, {**r, **forces_state()})
            except ValueError as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path in ("/api/forces/fetch", "/api/forces/read", "/api/forces/confirm"):
            b = self.body()
            try:
                if u.path.endswith("fetch"):
                    return self.send(200, forces_fetch_start())
                if u.path.endswith("read"):
                    forces_read()
                    return self.send(200, forces_state())
                return self.send(200, {**forces_confirm(b.get("picks") or []), **forces_state()})
            except RuntimeError as e:
                return self.send(409, {"error": str(e)})
            except (OSError, ValueError) as e:
                return self.send(502, {"error": str(e)[:200]})
        if u.path == "/api/balance/un":
            b = self.body()
            try:
                return self.send(200, bal_un_read(str(b.get("country") or "")[:80]))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except (OSError, ValueError, HTTPError) as e:
                return self.send(502, {"error": f"The UN Register could not be read: {str(e)[:120]}"})
        if u.path in ("/api/offline/start", "/api/offline/stop", "/api/offline/remove"):
            b = self.body()
            try:
                return self.send(200, off_start(b) if u.path.endswith("start") else off_stop(str(b.get("id") or "")) if u.path.endswith("stop") else off_remove(str(b.get("id") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except (ValueError, TypeError, RuntimeError) as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/maps/book/make", "/api/maps/book/drop"):
            b = self.body()
            try:
                return self.send(200, map_book_make(b.get("map"), b.get("cells") if isinstance(b.get("cells"), list) else [], b.get("per") or 1) if u.path.endswith("make") else map_book_drop(b.get("map")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except (ValueError, TypeError) as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/maps/wormhole/start", "/api/maps/wormhole/job"):
            b = self.body()
            try:
                return self.send(200, map_wormhole_start(b.get("map"), str(b.get("dossier") or ""), str(b.get("pdf") or "")) if u.path.endswith("start") else map_wormhole_job(b.get("job")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path.startswith("/api/turnover/"):
            # The Turnover Brief: each device its own (marks, its start); decisions go through /api/advisor/decide.
            b = self.body() or {}
            acc = self.access()
            dev = acc.get("device")
            if not tb_allowed(acc):
                return self.send(200, {"open": False})           # the Turnover Brief is the Owners' alone
            try:
                if u.path == "/api/turnover/open":
                    tb_open(dev, b.get("since"))
                elif u.path == "/api/turnover/mark":
                    tb_mark(dev, b.get("ids") if isinstance(b.get("ids"), list) else [], str(b.get("what") or ""), b.get("on", True) is not False)
                elif u.path == "/api/turnover/done":
                    return self.send(200, tb_done(dev, acc))
                else:
                    return self.send(404, {"error": "Not found"})
            except ValueError as e:
                return self.send(400, {"error": str(e), "left": tb_left(dev, acc)})
            return self.send(200, tb_view(dev, acc))
        if u.path in ("/api/sleep", "/api/wake"):
            b = self.body() or {}
            dev = self.access().get("device")
            if u.path.endswith("sleep"):
                return self.send(200, sleep_mark(dev))
            try:
                return self.send(200, wake_try(dev, str(b.get("key") or ""), self.client_address[0]))
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
        if u.path in ("/api/shift/mark", "/api/shift/looked", "/api/shift/handover"):
            b = self.body() or {}
            dev = self.access().get("device")
            if u.path.endswith("looked"):
                return self.send(200, {"before": shift_looked(dev)})
            if u.path.endswith("handover"):
                ids = b.get("dossiers") if isinstance(b.get("dossiers"), list) else None
                if ids is not None and not self.can("ab:dossiers"):
                    return self.send(403, {"error": "This device can't send to dossiers."})
                try:
                    r = shift_handover(b, dev, ids)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                except RuntimeError as e:
                    return self.send(503, {"error": str(e)})
                if isinstance(r, dict):
                    return self.send(200, r)
                return self.send(200, r, "application/pdf", {"Content-Disposition": 'inline; filename="shift-handover.pdf"'})
            try:
                return self.send(200, {"marks": shift_mark(dev, b.get("key"), b.get("state"), b.get("note"), b.get("title") or "")})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/notes/clear", "/api/notes/switch"):
            b = self.body() or {}
            dev = self.access().get("device")
            try:
                if u.path.endswith("clear"):
                    return self.send(200, {"notes": notes_clear(dev, b.get("pages") if isinstance(b.get("pages"), list) else None)})
                return self.send(200, notes_switch(dev, str(b.get("page") or ""), bool(b.get("on"))))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path == "/api/display":
            try:
                return self.send(200, display_save(self.body() or {}))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/gfxpush/make", "/api/gfxpush/send"):
            b = self.body() or {}
            lst = lambda k: [str(x) for x in b.get(k)] if isinstance(b.get(k), list) else []
            try:
                if u.path.endswith("make"):
                    return self.send(200, gp_start(lst("kinds"), lst("theaters") or None))
                return self.send(200, gp_send_start(str(b.get("job") or ""), lst("dossiers"), b.get("attach", True) is not False, str(b.get("wormhole") or "auto")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/graphics/deletemany", "/api/graphics/sendmany", "/api/graphics/wormhole/start", "/api/graphics/wormhole/job"):
            b = self.body() or {}
            ids = b.get("ids") if isinstance(b.get("ids"), list) else []
            dos = b.get("dossiers") if isinstance(b.get("dossiers"), list) else []
            try:
                if u.path.endswith("deletemany"):
                    return self.send(200, gfx_delete_many(ids, b.get("all") is True))
                if u.path.endswith("sendmany"):
                    return self.send(200, gfx_send_many(ids, dos, str(b.get("pdf") or "")[:40_000_000]))
                if u.path.endswith("start"):
                    return self.send(200, gfx_wormhole_start(ids, dos, str(b.get("pdf") or "")[:60_000_000]))
                return self.send(200, gfx_wormhole_job(b.get("job")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/graphics/save", "/api/graphics/delete", "/api/graphics/duplicate", "/api/graphics/draft", "/api/graphics/render", "/api/graphics/topub", "/api/graphics/send", "/api/graphics/mapedit", "/api/graphics/pic"):
            b = self.body() or {}
            try:
                if u.path.endswith("/pic"):
                    return self.send(200, lib_pic_put(b))
                if u.path.endswith("mapedit"):
                    return self.send(200, gfx_mapedit(str(b.get("id") or "")))
                if u.path.endswith("save"):
                    d = gfx_save(b)
                    return self.send(200, {"doc": d, "svg": gfx_svg(d)})
                if u.path.endswith("render"):
                    return self.send(200, {"svg": gfx_svg(gfx_clean(b, b))})
                if u.path.endswith("delete"):
                    return self.send(200, gfx_delete(str(b.get("id") or "")))
                if u.path.endswith("duplicate"):
                    return self.send(200, gfx_duplicate(str(b.get("id") or "")))
                if u.path.endswith("draft"):
                    if isinstance(b.get("stories") or b.get("heads"), list):
                        return self.send(200, gfx_draft_for(b.get("stories") or b.get("heads"), str(b.get("title") or "")))
                    if b.get("from"):
                        return self.send(200, gfx_draft_from(str(b.get("from")), str(b.get("size") or "portrait")))
                    d = gfx_from_map(str(b.get("map"))) if b.get("map") else gfx_draft(str(b.get("theater") or ""), int(b.get("days") or 14)) if b.get("theater") else gfx_save({"title": str(b.get("title") or "")})
                    return self.send(200, d)
                if u.path.endswith("topub"):
                    return self.send(200, gfx_to_pub(str(b.get("id") or ""), str(b.get("pub") or ""), str(b.get("dossier") or ""), b.get("on", True) is not False))
                return self.send(200, gfx_send(str(b.get("id") or ""), b.get("dossiers") if isinstance(b.get("dossiers"), list) else [], str(b.get("png") or "")[:12_000_000],
                                               str(b.get("pdf") or "")[:16_000_000]))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/maps/printup", "/api/maps/send", "/api/maps/topub"):
            b = self.body()
            try:
                if u.path.endswith("printup"):
                    return self.send(200, map_print_save(b.get("map"), b.get("data")))
                if u.path.endswith("send"):
                    return self.send(200, map_send(b.get("map"), b.get("dossiers") if isinstance(b.get("dossiers"), list) else [], str(b.get("pdf") or ""), str(b.get("gpx") or "")[:2_000_000]))
                return self.send(200, map_to_pub(b.get("map"), str(b.get("pub") or ""), str(b.get("dossier") or ""), b.get("on", True) is not False))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/maps/picup", "/api/maps/elev"):
            b = self.body()
            try:
                return self.send(200, map_pic_save(b.get("map"), b.get("data")) if u.path.endswith("picup") else map_elev(b.get("pts")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except (ValueError, TypeError) as e:
                return self.send(400, {"error": str(e)})
            except (OSError, HTTPError) as e:
                return self.send(502, {"error": f"OpenTopoData did not answer ({str(e)[:100]})"})
        if u.path in ("/api/agents/save", "/api/agents/revoke", "/api/agents/stop", "/api/agents/propose", "/api/agents/proposal"):
            b = self.body() or {}
            try:
                if u.path.endswith("propose"):
                    return self.send(200, agent_propose(self.access().get("device"), b))
                if u.path.endswith("proposal"):
                    return self.send(200, agent_proposal_set(str(b.get("id") or ""), str(b.get("state") or "")))
                if u.path.endswith("save"):
                    return self.send(200, agent_save(b))
                if u.path.endswith("revoke"):
                    return self.send(200, agent_revoke(str(b.get("id") or "")))
                return self.send(200, agents_stop(b.get("on", True) is not False))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/icons/add", "/api/icons/delete"):
            b = self.body()
            try:
                return self.send(200, icon_add(b) if u.path.endswith("add") else icon_delete(str(b.get("id") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/maps/save", "/api/maps/delete", "/api/maps/duplicate"):
            b = self.body()
            try:
                return self.send(200, map_save(b) if u.path.endswith("save") else map_duplicate(b.get("id")) if u.path.endswith("duplicate") else map_trash(b.get("id")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/timings/clear":
            self.body()
            return self.send(200, req_times_clear())
        if u.path == "/api/sats/set":
            try:
                return self.send(200, sat_set(bool(self.body().get("on"))))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/aircraft/set":
            b = self.body()
            try:
                return self.send(200, air_set(b.get("every", 0)))
            except (ValueError, TypeError) as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/geonames/start", "/api/geonames/stop"):
            self.body()
            try:
                if u.path.endswith("stop"):
                    GEO_RUN["stop"] = True
                    return self.send(200, geo_state())
                return self.send(202, geo_start())
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/pla/import":
            # One of Taiwan's report pages the user saved in their own browser: the file itself as the body.
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return self.send(200, pla_import(self.rfile.read(min(n, PLA_IMPORT_MAX + 1)), q.get("name", [""])[0]))
            except ValueError as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path == "/api/encounters/import":
            # A release page saved from an official site that refuses automated reads: the file itself as the body.
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return self.send(200, ec_import(self.rfile.read(min(n, EC_IMPORT_MAX + 1)), q.get("name", [""])[0]))
            except ValueError as e:
                return self.send(400, {"error": str(e)[:200]})
        if u.path in ("/api/pla/fill", "/api/pla/stop"):
            self.body()
            try:
                if u.path.endswith("stop"):
                    PLA_FILL["stop"] = True
                    return self.send(200, pla_fill_state())
                return self.send(202, pla_fill_start())
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/library/signoff":
            try:
                # The signer is the device signed in, never a name in the request.
                return self.send(200, issue_signoff(str(self.body().get("id") or ""), self.access()))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/prose/dispose":
            try:
                b = self.body()
                if isinstance(b.get("fps"), list):          # one source page's figures, one signed decision
                    return self.send(200, {"decided": issue_dispose_many(str(b.get("id") or ""), [str(x) for x in b["fps"][:500]], str(b.get("disp") or ""),
                                                                         b.get("rationale") or "", b.get("source") or "", self.access(), str(b.get("sign") or ""))})
                return self.send(200, issue_dispose(str(b.get("id") or ""), str(b.get("fp") or ""), str(b.get("disp") or ""),
                                                    b.get("rationale") or "", b.get("source") or "", self.access(), str(b.get("sign") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/prose/candidate", "/api/prose/revoke"):
            try:
                b = self.body()
                if u.path == "/api/prose/candidate":
                    return self.send(202, issue_candidate_start(str(b.get("id") or ""), self.access(), str(b.get("override") or "")))
                return self.send(200, issue_revoke(str(b.get("id") or ""), b.get("reason") or "", self.access()))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/prose/reassess":
            try:
                return self.send(202, issue_reassess_start(str(self.body().get("id") or ""), self.access()))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path in ("/api/prose/piqb", "/api/prose/online"):
            try:
                return self.send(200, (issue_online_start if u.path.endswith("online") else issue_piqb_start)(str(self.body().get("id") or ""), self.access()))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/prose/op":
            try:
                b = self.body()
                return self.send(200, issue_op(str(b.get("id") or ""), str(b.get("op") or ""), b, self.access()))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except (ValueError, KeyError, TypeError) as e:
                return self.send(400, {"error": str(e) if not isinstance(e, KeyError) else f"Missing {e}"})
        if u.path in ("/api/prose/edit", "/api/prose/undo", "/api/prose/revert"):
            try:
                b, acc = self.body(), self.access()
                bid = str(b.get("id") or "")
                if u.path == "/api/prose/edit":
                    out = issue_edit(bid, int(b.get("page") or 0), int(b.get("el") or 0), str(b.get("prop") or ""), b.get("value", ""),
                                     b.get("reason") or "", b.get("source") or "", b.get("finding") or "", acc, b.get("claim_value"),
                                     bool(b.get("draft")))
                elif u.path == "/api/prose/undo":
                    out = issue_undo(bid, bool(b.get("redo")), acc)
                else:
                    out = issue_revert(bid, b.get("page"), b.get("el"), acc)
                return self.send(200, out)
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except PermissionError as e:
                return self.send(403, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/prose/editor":
            try:
                b = self.body()
                return self.send(200, editor_set(self.access()["device"], b.get("name"), b.get("role") or ""))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/claims/trace":
            try:
                return self.send(202, claims_trace_start())
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/claims":
            b = self.body()
            try:
                return self.send(200, claim_review(str(b.get("id") or ""), int(b.get("page") or 0), str(b.get("state") or ""),
                                                   str(b.get("evidence") or ""), str(b.get("note") or ""), device_label(self.device_id())))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/quarantine":
            b = self.body()
            try:
                return self.send(200, quarantine_set(str(b.get("kind") or ""), bool(b.get("lift"))))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/encyclopedia/rebuild":
            try:
                who = device_label(self.device_id())
            except Exception:
                who = ""
            try:
                return self.send(200, enc_rebuild_start(who))
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path in ("/api/checks/start", "/api/checks/stop", "/api/checks/delete"):
            b = self.body()
            try:
                if u.path.endswith("start"):
                    try:
                        who = device_label(self.device_id())
                    except Exception:
                        who = ""
                    return self.send(200, checks_start(who))
                if u.path.endswith("stop"):
                    return self.send(200, checks_stop())
                return self.send(200, checks_delete(str(b.get("id") or "")))
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path in ("/api/test/start", "/api/test/client", "/api/test/end", "/api/test/delete", "/api/test/mark"):
            b = self.body()
            try:
                if u.path.endswith("mark"):
                    return self.send(200, test_mark(str(b.get("id") or ""), str(b.get("outcome") or ""), b.get("note")))
                if u.path.endswith("start"):
                    try:
                        who = device_label(self.device_id())
                    except Exception:
                        who = ""
                    return self.send(200, test_start(b, who))
                if u.path.endswith("client"):
                    return self.send(200, test_client(str(b.get("id") or ""), b.get("rows")))
                if u.path.endswith("end"):
                    return self.send(200, test_end(str(b.get("id") or ""), str(b.get("outcome") or ""), str(b.get("note") or "")))
                return self.send(200, test_delete(str(b.get("id") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path in ("/api/balance/start", "/api/balance/stop"):
            b = self.body() or {}
            try:
                return self.send(200, bal_stop()) if u.path.endswith("stop") else self.send(202, bal_start("failed" if b.get("only") == "failed" else None))
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path == "/api/balance/theaters":
            try:
                return self.send(200, bal_set_off(self.body() or {}))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path in ("/api/pastscan/start", "/api/pastscan/stop"):
            b = self.body()
            try:
                if u.path == "/api/pastscan/stop":
                    return self.send(200, past_stop())
                day = lambda v, end=False: datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=TZ).timestamp() + (86399 if end else 0) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v or "")) else None
                return self.send(202, past_start({**b, "lo": day(b.get("from")), "hi": day(b.get("to"), True)}))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(409, {"error": str(e)})
        if u.path in ("/api/writer/crawl", "/api/writer/make", "/api/writer/save", "/api/writer/source", "/api/writer/read", "/api/writer/cite", "/api/writer/pic", "/api/writer/lib", "/api/writer/send"):
            b = self.body()
            try:
                if u.path == "/api/writer/send":
                    return self.send(200, writer_send(b))
                if u.path == "/api/writer/pic":
                    return self.send(200, writer_pic(b))
                if u.path == "/api/writer/lib":
                    return self.send(200, writer_lib_put(b))
                if u.path == "/api/writer/cite":
                    return self.send(200, writer_cite(b))
                if u.path == "/api/writer/save":
                    return self.send(200, writer_save(b))
                if u.path == "/api/writer/source":
                    return self.send(200, writer_add(b))
                if u.path == "/api/writer/read":
                    return self.send(200, writer_reread(b))
                if u.path == "/api/writer/crawl":
                    return self.send(200, writer_crawl(str(b.get("owner") or ""), str(b.get("lead") or "")))
                return self.send(200, writer_make(b))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/revs/restore":
            b = self.body()
            kind, oid = str(b.get("kind") or ""), str(b.get("id") or "")
            if kind not in REV_KINDS:
                return self.send(404, {"error": "Nothing like that keeps revisions."})
            if not self.can(REV_KINDS[kind]["need"]):
                return self.send(403, {"error": NO_ACCESS, "access": False})
            try:
                rev_restore(kind, oid, as_int(b.get("rev"), 0))
                return self.send(200, {"ok": True, "revs": rev_list(kind, oid)})
            except (LookupError, KeyError) as e:
                return self.send(404, {"error": str(e).strip("'")})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/trash/restore":
            b = self.body()
            if not self.can(TRASH_NEED.get(str(b.get("kind") or ""), "owner")):
                return self.send(403, {"error": NO_ACCESS, "access": False})
            try:
                return self.send(200, {"ok": True, "title": trash_restore(str(b.get("kind") or ""), str(b.get("id") or ""))})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/report/make", "/api/report/send", "/api/report/special", "/api/report/delete"):
            b = self.body()
            try:
                if u.path == "/api/report/make":
                    return self.send(200, rep_make(b))
                if u.path == "/api/report/send":
                    return self.send(200, rep_send(str(b.get("id") or ""), b.get("dossiers") if isinstance(b.get("dossiers"), list) else []))
                if u.path == "/api/report/special":
                    return self.send(200, {"pub": rep_special(str(b.get("id") or ""), str(b.get("dossier") or ""), b.get("on", True) is not False)})
                # A saved report (the Reports dialog, kind "report") or a profile/board report: either goes to
                # Recently deleted, from where it can be restored for TRASH_DAYS.
                rid = str(b.get("id") or g("id") or "")
                if b.get("kind") == "report" or (not b.get("id") and g("id")):
                    return self.send(200, {"ok": True, "title": trash_put("report", rid)})
                return self.send(200, {"ok": True, "title": rep_delete(rid)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/profpart/freeze":
            b = self.body()
            try:
                o = clean_v("prof", b)
                return self.send(200, prof_freeze(str(b.get("owner") or ""), str(b.get("part") or ""), {k: o[k] for k in ("frame", "sum", "n") if o.get(k)}))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/board/freeze":
            try:
                return self.send(200, board_freeze(str(self.body().get("owner") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/board/image", "/api/board/article"):
            b = self.body()
            try:
                if u.path.endswith("image"):
                    return self.send(200, {"src": board_image(str(b.get("url") or ""))})
                return self.send(200, {"item": board_article(str(b.get("url") or ""))})
            except DataCapReached as e:
                return self.send(409, {"error": str(e)})
            except HTTPError as e:
                return self.send(502, {"error": f"The site answered {e.code}."})
            except (OSError, ValueError) as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/notes/save":
            try:
                return self.send(200, {"note": note_save(self.body())})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path == "/api/notes/delete":
            note_delete(g("id"))
            return self.send(200, {"ok": True})
        if u.path == "/api/entity/delete":
            entity_delete(g("id"))
            es_drop("p:" + str(g("id") or ""))
            return self.send(200, {"ok": True})
        if u.path in ("/api/llm", "/api/llm/test"):
            from piquet.prosetrace import llm_clean, llm_test, llm_view
            try:
                if u.path == "/api/llm/test":
                    return self.send(200, llm_test(self.body()))
                local_cfg_set(llm=llm_clean(self.body()))
                record("settings", "llm", "ok", "Local LLM " + ("on: " + CFG["llm"]["model"] if CFG["llm"]["on"] else "off"))
                return self.send(200, llm_view())
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/keys":
            try:
                return self.send(200, {"keys": free_keys_save(self.body())})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path.startswith("/api/chatbots/"):
            b = self.body()
            fn = {"/api/chatbots/add": lambda: chat_add(b), "/api/chatbots/check": lambda: chat_test(g("id")),
                  "/api/chatbots/relink": lambda: chat_relink(g("id")), "/api/chatbots/remove": lambda: chat_remove(g("id")),
                  "/api/chatbots/find": lambda: chat_find(g("id")), "/api/chatbots/link": lambda: chat_link(g("id"), b.get("chat"), b.get("label") or ""),
                  "/api/chatbots/unlink": lambda: chat_unlink(g("id"), b.get("chat")), "/api/chatbots/hello": lambda: chat_test_send(str(b.get("key") or "")),
                  "/api/chatbots/commands": lambda: chat_commands_set(g("id"), bool(b.get("on")))}.get(u.path)
            if not fn:
                return self.send(404, {"error": "Not found"})
            try:
                out = fn()
                return self.send(200, {**out, "view": chats_view()})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except (ValueError, RuntimeError) as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/keys/test":
            try:
                return self.send(200, {"keys": free_key_test(g("id"))})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/fingerprints/purge":
            b = self.body()
            if b.get("confirm") != "REMOVE":
                return self.send(400, {"error": "Type REMOVE to confirm"})
            try:
                return self.send(200, fp_purge(b.get("mode") or "all", b.get("before"), b.get("source")))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path.startswith("/api/trace/"):
            act, b = u.path.rsplit("/", 1)[1], self.body()
            if act == "start":
                try:
                    t = trace_start(b)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                why = budget_blocks()
                if not why and not self.can("ab:pull"):
                    # A device without "Pull now" starts the trace; its first search is on the next scheduled run.
                    why = "It searches on the next scheduled run."
                if not why:
                    threading.Thread(target=task, args=("traces", lambda: trace_cycle(t["id"]), 900), daemon=True).start()
                return self.send(200, {"trace": t, "note": why or ""})
            if act == "fromurl":
                try:
                    return self.send(200, trace_from_url(b.get("url")))
                except (ValueError, OSError, HTTPError) as e:
                    return self.send(400, {"error": str(e)[:200]})
            if act == "rebase":
                try:
                    out = trace_rebase(g("id") or str(b.get("id") or ""), b)
                except LookupError as e:
                    return self.send(404, {"error": str(e)})
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                if not budget_blocks() and self.can("ab:pull"):
                    tid_ = g("id") or str(b.get("id") or "")
                    threading.Thread(target=task, args=("traces", lambda: trace_cycle(tid_), 900), daemon=True).start()
                return self.send(200, out)
            t = trace_get(g("id"))
            if not t:
                return self.send(404, {"error": "No such trace"})
            if act == "wayback":
                why = trace_wayback_start(t["id"], g("url"))
                return self.send(409, {"error": why}) if why else self.send(202, {"ok": True})
            if act == "end":
                t.update(status="ended", ended=time.time(), end_reason="Ended by you")
            elif act == "resume":
                if sum(1 for x in traces_list() if x["status"] == "active") >= TRACE_MAX_ACTIVE:
                    return self.send(409, {"error": f"{TRACE_MAX_ACTIVE} traces are running already. End one first."})
                t.update(status="active", ended=0, end_reason="", last_new=time.time())
            elif act == "edit":
                try:
                    trace_frame_clean(b["frame"], trace_frame(t)) if isinstance(b.get("frame"), dict) else None
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                words = [clean(str(w))[:60] for w in b.get("words") or t["words"] if len(clean(str(w))) >= 2][:8]
                t.update(words=words or t["words"], title=clean(str(b.get("title") or t["title"]))[:160],
                         need=max(1, min(len(words or t["words"]), as_int(b.get("need"), t["need"]))),
                         quiet=b.get("quiet") if b.get("quiet") in TRACE_QUIET else t["quiet"],
                         frame=trace_frame_clean(b["frame"], trace_frame(t)) if isinstance(b.get("frame"), dict) else trace_frame(t),
                         per_run=max(3, min(40, as_int(b.get("per_run"), t["per_run"]))), edits=bool(b.get("edits", t["edits"])))
            elif act == "delete":
                with db() as c:
                    c.execute("DELETE FROM traces WHERE id=?", (t["id"],))
                    c.execute("DELETE FROM trace_docs WHERE trace=?", (t["id"],))
                    c.execute("DELETE FROM trace_versions WHERE trace=?", (t["id"],))
                    c.execute("DELETE FROM notes WHERE owner=?", ("t:" + t["id"],))
                    c.execute("DELETE FROM boards WHERE owner=?", ("t:" + t["id"],))
                es_drop("t:" + t["id"])
                return self.send(200, {"ok": True})
            elif act == "run":
                if budget_blocks():
                    return self.send(409, {"error": budget_blocks()})
                if STATE["busy"]:
                    return self.send(409, {"error": f"Busy: {STATE['busy']}. It runs on its schedule."})
                threading.Thread(target=task, args=("traces", lambda: trace_cycle(t["id"])), daemon=True).start()
                return self.send(202, {"ok": True})
            else:
                return self.send(404, {"error": "Not found"})
            trace_put(t)
            return self.send(200, {"trace": t})
        if u.path == "/api/chrome":
            # Give Chrome to sites or themes, or take it away. Takes whole lists, or add_/remove_ for one change.
            b, cur = self.body(), usage_cfg()
            sites, groups = list(cur.get("chrome_sites") or []), list(cur.get("chrome_groups") or [])
            if isinstance(b.get("sites"), list):
                sites = b["sites"]
            sites = [x for x in sites + list(b.get("add_sites") or []) if x not in (b.get("remove_sites") or [])]
            if isinstance(b.get("groups"), list):
                groups = b["groups"]
            groups = [x for x in groups + list(b.get("add_groups") or []) if x not in (b.get("remove_groups") or [])]
            if g("recheck") == "1":
                _BROWSER.clear()
            cfg = usage_clean({"chrome_sites": sites, "chrome_groups": groups}, cur)
            if g("preview") != "1":
                kv_set("usage", cfg)
            _EST["at"] = 0
            return self.send(200, dict(chrome_view(cfg), total_gb=usage_estimate(cfg)["total_gb"]))
        if u.path == "/api/pins":
            b = self.body()
            try:
                pins = pin_set(b.get("kind"), b.get("id"), None if b.get("at") is None else b.get("at"))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, {"pins": pins})
        if u.path in ("/api/groups/save", "/api/groups/delete"):
            b = self.body()
            try:
                gid = group_save(b) if u.path.endswith("save") else group_delete(clean(str(b.get("id") or ""))) or ""
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            # The picture is grouped again in the background, so a new group fills in within a minute; while a
            # pull is running, its own analysis at the end picks the change up instead.
            if not STATE["busy"]:
                threading.Thread(target=analyze, daemon=True).start()
            record("system", "groups", "ok", ("Group saved: " if gid else "Group deleted: ") + (gid or str(b.get("id"))))
            return self.send(200, {"id": gid})
        if u.path == "/api/access":
            # The key is the host's (or an Owner's) to set, change or remove; every other device is signed out when it does.
            b = self.body()
            try:
                key_set(None if b.get("off") else b.get("key"))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, access_view(True))
        if u.path == "/api/iprguard":
            try:
                return self.send(200, ipr_guard_save(self.body() or {}))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/securedns":
            v = str(self.body().get("provider") or "")
            if v and v not in SECURE_DNS:
                return self.send(400, {"error": "Pick Cloudflare, Google or off."})
            if v:
                # Tried before it is turned on, so a service this network cannot reach is never left in charge.
                try:
                    doh_lookup("data.gdeltproject.org", v)
                except Exception as e:
                    return self.send(502, {"error": f"{SECURE_DNS[v][0]} could not be reached from here, so encrypted DNS stays off. {e}"[:300]})
            local_cfg_set(secure_dns=v or None)
            core._DNS.clear()
            DOH_STATS.update({"encrypted": 0, "fallback": 0, "error": "", "error_at": 0.0})
            record("system", "encrypted dns", "ok", f"Encrypted DNS through {SECURE_DNS[v][0]}" if v else "Encrypted DNS off: lookups go to the router")
            return self.send(200, securedns_view())
        if u.path == "/api/timezone":
            v = str(self.body().get("tz") or "")
            if v != "local" and v not in timezone_view()["zones"]:
                return self.send(400, {"error": "Pick a time zone from the list."})
            local_cfg_set(timezone=v)
            record("system", "time zone", "ok", f"Time zone set to {v}; Piquet restarts to use it")
            return self.send(200, {"tz": v, "restart": restart_self(1.5)})
        if u.path == "/api/crawling":
            v = self.body().get("identity")
            if v not in CRAWL_IDENTITIES:
                return self.send(400, {"error": "Pick named or browser."})
            local_cfg_set(crawl_identity=v)
            HOST_PROFILE.clear()
            record("system", "crawling", "ok", CRAWL_IDENTITIES[v])
            return self.send(200, {"identity": v})
        if u.path in ("/api/lexicon", "/api/tune"):
            try:
                return self.send(200, (lexicon_save if u.path == "/api/lexicon" else tune_save)(self.body()))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/encyclopedia/portrait":
            # a profile's portrait from Wikimedia Commons, read once when its owner presses Portrait.
            tid = str(self.body().get("theater") or "")
            if not tid.startswith("p:"):
                return self.send(400, {"error": "Only a profile has a portrait."})
            if not self.can("page:traces") or not self.can("pull"):
                return self.send(403, {"error": NO_ACCESS, "access": False})
            try:
                return self.send(200, {"portrait": es_portrait_fetch(tid[2:])})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except Exception as e:
                return self.send(502, {"error": str(e)[:200]})
        if u.path == "/api/encyclopedia/build":
            # Built by hand: the week just ended, for one theater or all, in the background.
            b = self.body()
            tid = str(b.get("theater") or "")
            if ENC["run"]:
                return self.send(409, {"error": "PROSE is already being built."})
            if es_kind(tid)[0]:
                # A trace's or profile's edition: built now, from everything it holds.
                if not self.can("page:traces"):
                    return self.send(403, {"error": NO_ACCESS, "access": False})
                job_thread("Building the PROSE Reports edition", _es_hand, tid)
                return self.send(202, {"building": True})
            job_thread("Building PROSE Reports", _enc_hand, tid)
            return self.send(202, {"building": True})
        if u.path in ("/api/encyclopedia/send", "/api/encyclopedia/topub", "/api/encyclopedia/month"):
            b = self.body()
            tid, eid = str(b.get("theater") or ""), str(b.get("id") or "")
            try:
                if u.path.endswith("send"):
                    keys = [str(k) for k in b.get("pages") or [] if re.fullmatch(r"[a-z][a-z0-9-]{1,29}", str(k))]
                    return self.send(202, enc_send_start(tid, eid, b.get("dossiers") or [], str(b.get("wormhole") or "auto"), keys or None))
                if u.path.endswith("topub"):
                    keys = [str(k) for k in b.get("pages") or [] if re.fullmatch(r"[a-z][a-z0-9-]{1,29}", str(k))]
                    return self.send(200, enc_to_pub(tid, eid, str(b.get("pub") or ""), str(b.get("dossier") or ""), bool(b.get("on", True)), keys or None))
                # A month built by hand: the month the theater's newest weekly edition falls in, from the weekly editions kept.
                ym = str(b.get("month") or "")
                if not re.fullmatch(r"\d{4}-\d{2}", ym):
                    raise ValueError("Which month?")
                return self.send(200, enc_build_month(ym, [tid] if tid else None, "built by hand"))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/encyclopedia/custom/make", "/api/encyclopedia/custom/drop"):
            b = self.body()
            try:
                if u.path.endswith("make"):
                    return self.send(200, enc_custom_make(str(b.get("map") or ""), b.get("title"), b.get("caption"), str(b.get("owner") or "")))
                return self.send(200, enc_custom_drop(str(b.get("id") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/encyclopedia/draw":
            # A kept edition's pages drawn again with today's layouts; its data stays as built.
            b = self.body()
            try:
                return self.send(200, enc_redraw(str(b.get("theater") or ""), str(b.get("id") or "")))
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path in ("/api/theaters/save", "/api/theaters/retire", "/api/theaters/delete", "/api/theaters/baseline"):
            b = self.body()
            try:
                if u.path.endswith("save"):
                    return self.send(200, theater_save(b))
                if u.path.endswith("retire"):
                    theater_retire(b.get("id"), bool(b.get("retired", True)))
                elif u.path.endswith("delete"):
                    theater_delete(b.get("id"))
                else:
                    if budget_blocks():
                        return self.send(409, {"error": budget_blocks()})
                    if b.get("id") not in {t["id"] for t in theaters_all()}:
                        return self.send(404, {"error": "No such theater"})
                    with counted_as("app"):
                        n = theater_baseline_crawl(b["id"])
                    return self.send(200, {"found": n, "baseline": baseline(b["id"])})
                return self.send(200, {"ok": True})
            except (ValueError, LookupError) as e:
                return self.send(400, {"error": str(e)})
        if u.path in ("/api/commands/save", "/api/commands/reset"):
            b = self.body()
            try:
                if u.path.endswith("save"):
                    c = com_save(b)
                    return self.send(200, {k: c.get(k) for k in ("id", "name", "short", "hq", "countries", "seas", "feed", "leader", "leader_since", "edited")})
                if b.get("id") not in {c["id"] for c in commands_all()}:
                    return self.send(404, {"error": "No such command"})
                com_reset(b["id"])
                return self.send(200, {"ok": True})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/usage":
            # Preview shows the estimate for unsaved choices. Save keeps them.
            cfg = usage_clean(self.body())
            if g("preview") != "1":
                kv_set("usage", cfg)
            return self.send(200, usage_view(cfg))
        if u.path == "/api/event/check":
            if g("what") == "who" or g("what") == "reports":
                if budget_blocks():
                    return self.send(409, {"error": budget_blocks()})
            code, body = event_check(g("id"), g("what"))
            return self.send(code, body)
        if u.path == "/api/notify/test":
            sent, errs = dispatch("test", f"{APP} test message",
                                  f"This is a test from {APP}. If you can read this, the channel works.")
            return self.send(200 if sent else 400, {"sent": sent, "errors": errs or (
                [] if sent else ["Nothing is turned on for this kind of message."])})
        if u.path == "/api/report":
            rep = build_report(self.body(), profile())
            rid = hashlib.sha1(f"{rep['title']}{rep['created']}".encode()).hexdigest()[:12]
            rep["id"] = rid
            with db() as c:
                c.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?,?)", (rid, rep["title"], rep["created"], json.dumps(rep)))
            if g("email") == "1":
                try:
                    send_email(rep["title"], report_text(rep, "txt"), html_body=report_html(rep))
                except Exception as e:
                    return self.send(200, {"id": rid, "email_error": str(e)})
            return self.send(200, {"id": rid, "title": rep["title"]})
        if u.path == "/api/simplycyber":
            try:
                rep = build_sc()
            except Exception as e:
                return self.send(502, {"error": f"Could not reach YouTube or the show notes: {e}"})
            if not rep:
                return self.send(404, {"error": "No Daily Cyber Threat Brief live stream today, so no report."})
            return self.send(200, {"id": rep["id"], "stories": len(rep["stories"]), "complete": rep["complete"]})
        if u.path == "/api/handoff":
            kind = g("kind", "week")
            if kind not in ("week", "month"):
                return self.send(400, {"error": "kind is week or month"})
            h = build_handoff(kind, g("which", "current"))
            if not h:
                return self.send(400, {"error": "No briefs in that period yet. Handoffs are built from the pre- and post-briefs."})
            if g("send") == "1":
                notify_handoff(h)
            return self.send(200, {"id": h["id"], "title": h["title"]})
        if u.path == "/api/politics":
            b, cur = self.body(), profile()
            was = pol_cfg(cur)
            c = {"national": bool(b.get("national")),
                 "states": [x for x in b.get("states") or [] if x in POL_STATES][:50],
                 "kinds": [x for x in b.get("kinds") or [] if x in POL_KINDS],
                 "topics": [x for x in b.get("topics") or [] if x in POL_TOPICS],
                 "words": clean(str(b.get("words") or ""))[:300],
                 "leans": [x for x in b.get("leans") or [] if x in leans()],
                 "lean_only": bool(b.get("lean_only")),
                 "desks": [x for x in b.get("desks") or [] if x in desks()],
                 "flags": [{"text": clean(str(f.get("text") or ""))[:80], "alert": bool(f.get("alert"))}
                           for f in (b.get("flags") or [])[:40] if isinstance(f, dict) and len(clean(str(f.get("text") or ""))) >= 2]}
            kv_set("profile", dict(cur, politics=c))
            REG.load()
            new = set(c["leans"]) - set(was["leans"])
            names = [s["name"] for s in REG.by_name.values() if s.get("lean") in new and s.get("interest") == "politics"]
            MODULE_CACHE["ids"].pop("politics", None)
            return self.send(200, dict(politics_view(profile()), chrome=chrome_need("politics", names) if names else None))
        if u.path == "/api/interest":
            kind = g("kind")
            if kind not in ("religion", "sports"):
                return self.send(400, {"error": "kind is religion or sports"})
            view, need = interest_save(kind, self.body(), profile())
            MODULE_CACHE["ids"].pop(kind, None)
            return self.send(200, dict(view, chrome=need))
        if u.path == "/api/social/add":
            try:
                found = social_feed(g("url"))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except Exception as e:
                return self.send(502, {"error": f"Could not open it: {e}"[:200]})
            if not found:
                return self.send(400, {"error": "Not a social account link. For a news site, use Your sources."})
            platform, handle, feed = found
            accts = kv_get("social", []) or []
            if any(a["feed"] == feed for a in accts):
                return self.send(400, {"error": "Already followed."})
            if platform == "Reddit" and sum(a["platform"] == "Reddit" for a in accts) >= REDDIT_MAX:
                return self.send(400, {"error": f"Reddit allows only a few reads, so Piquet follows at most {REDDIT_MAX} subreddits or users."})
            if platform in ("X", "Threads", "Facebook") and \
                    sum(a["platform"] in ("X", "Threads", "Facebook") for a in accts) >= CHROME_SOCIAL_MAX:
                return self.send(400, {"error": f"X, Threads and Facebook load in Chrome, which is heavy, so Piquet follows at most {CHROME_SOCIAL_MAX} of them."})
            a = {"platform": platform, "handle": handle, "feed": feed, "url": g("url"),
                 "name": clean(g("name"))[:60] or handle, "alert": g("alert") == "1"}
            try:
                items = social_items(a)
            except Exception as e:
                return self.send(502, {"error": f"{platform} did not answer: {e}"[:200]})
            if not items:
                return self.send(400, {"error": f"No public posts found for {handle}."})
            if g("test") != "1":
                # Keep what was just read, so the account shows at once and is not read again
                # straight away (Reddit answers a quick second read with "too many requests").
                kv_set("social", accts + [a])
                now = time.time()
                posts = {x["url"]: x for x in kv_get("social_posts", []) or []}
                store_posts(a, items, posts, now)
                kv_set("social_posts", keep_posts(posts, now))
                kv_set("social_state", dict(kv_get("social_state", {}) or {},
                                            **{a["feed"]: {"at": now, "n": len(items), "error": ""}}))
            return self.send(200, {"account": a, "posts": [{"title": e["title"], "ts": e["ts"], "url": e["url"]} for e in items[:5]]})
        if u.path == "/api/radio/find":
            try:
                radio_find(g("force") == "1")
            except Exception as e:
                return self.send(502, {"error": f"The station directory did not answer: {e}"[:200]})
            return self.send(200, radio_view())
        if u.path == "/api/radio/save":
            try:
                radio_save(self.body())
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, radio_view())
        if u.path in ("/api/radio/test", "/api/radio/listen"):
            b = self.body()
            cfg = radio_cfg()
            pick = next((x for x in cfg["stations"] if x["id"] == b.get("id")), None)
            s = pick or next((r for r in (kv_get("radio_found") or {}).get("rows", []) if r["id"] == b.get("id")), None)
            if not s:
                return self.send(404, {"error": "No such station."})
            if u.path.endswith("listen"):
                threading.Thread(target=radio_listen, args=(s, max(1, min(30, as_int(b.get("minutes"), 2)))), daemon=True, name="radio").start()
                return self.send(202, {"ok": True})
            why = budget_blocks()
            if why or BW["block"]:
                return self.send(409, {"error": why or "Data cap reached"})
            try:
                kbps = radio_test(s)
            except Exception as e:
                return self.send(502, {"error": f"No stream: {e}"[:200]})
            if pick:
                pick["tested"] = kbps
                kv_set("radio", cfg)
            return self.send(200, {"kbps": kbps})
        if u.path == "/api/shows/add":
            try:
                s = show_resolve(g("url"), clean(g("name")))
                words = [re.escape(w.strip()) for w in g("only").split(",") if w.strip()]
                every = show_every(g("every"))
                s.update(only="|".join(words), info=g("info") == "1", times=[] if every else show_times(g("times")), every=every)
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except Exception as e:
                return self.send(502, {"error": f"Could not read it: {e}"[:200]})
            shows = show_list()
            if any(x["id"] == s["id"] for x in shows):
                return self.send(400, {"error": "Already followed."})
            if g("test") != "1":
                kv_set("shows", shows + [s])
                REG.load()
                threading.Thread(target=show_cycle, daemon=True).start()
            return self.send(200, {"show": s})
        if u.path == "/api/shows/channels":
            try:
                return self.send(200, channels_save(self.body() or {}))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except Exception as e:
                return self.send(502, {"error": f"Could not read it: {e}"[:200]})
        if u.path == "/api/shows/times":
            # Set times, or (every) posted at different times and checked every so many hours.
            try:
                every = show_every(g("every"))
                times = [] if every else show_times(g("times"))
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            kv_set("shows", [dict(x, times=times, every=every) if x["id"] == g("id") else x for x in show_list()])
            got = next((x for x in show_list() if x["id"] == g("id")), {})
            return self.send(200, {"times": got.get("times") or [], "every": got.get("every") or 0})
        if u.path == "/api/shows/remove":
            kv_set("shows", [x for x in show_list() if x["id"] != g("id")])
            with SHOW_LOCK:
                kv_set("show_eps", [e for e in kv_get("show_eps", []) or [] if e["show"] != g("id")])
            return self.send(200, {"ok": True})
        if u.path == "/api/shows/retry":
            show_update(g("id"), status="queued", error="")
            SHOW_WAKE.set()
            return self.send(200, {"ok": True})
        if u.path == "/api/shows/paste":
            b = self.body()
            if not any(e["id"] == b.get("id") for e in kv_get("show_eps", []) or []):
                return self.send(404, {"error": "No such episode."})
            n = show_finish(b["id"], show_pasted(b.get("text") or ""), "pasted")
            threading.Thread(target=analyze, daemon=True).start()
            return self.send(200, {"articles": n})
        if u.path == "/api/social/remove":
            accts = [a for a in kv_get("social", []) or [] if a["handle"] != g("handle")]
            kv_set("social", accts)
            kv_set("social_posts", [p for p in kv_get("social_posts", []) or [] if p["account"] != g("handle")])
            return self.send(200, {"ok": True})
        if u.path == "/api/social/alert":
            accts = kv_get("social", []) or []
            for a in accts:
                if a["handle"] == g("handle"):
                    a["alert"] = g("on") == "1"
            kv_set("social", accts)
            return self.send(200, {"ok": True})
        if u.path == "/api/maplayers/add":
            added = ml_add(self.body().get("layers") or [])
            for L in added:
                threading.Thread(target=ml_run, args=(L["id"],), daemon=True).start()
            return self.send(200, {"added": len(added), "layers": ml_list()})
        if u.path == "/api/maplayers/edit":
            b = self.body()
            try:
                return self.send(200, {"layer": ml_edit(str(b.get("id") or ""), b), "layers": ml_list()})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
        if u.path == "/api/maplayers/pull":
            lid = str(self.body().get("id") or "")
            threading.Thread(target=ml_run, args=(lid or None,), daemon=True).start()
            return self.send(200, {"ok": True})
        if u.path == "/api/sources/off":
            b = self.body()
            return self.send(200, source_off(str(b.get("name") or ""), bool(b.get("off"))))
        if u.path == "/api/sources/import":
            return self.send(200, sources_import(str(self.body().get("text") or "")))
        if u.path == "/api/mysources/test":
            return self.send(200, test_source(g("url"), g("feed")))
        if u.path == "/api/mysources":
            b = self.body()
            items = []
            for m in (b.get("sources") or [])[:MY_SOURCES_MAX]:
                m = {k: str(m.get(k) or "").strip()[:300] for k in ("url", "name", "label", "feed")}
                if m["label"] not in MY_LABELS:
                    m["label"] = "Other"
                if m["feed"] and not m["feed"].startswith("http"):
                    m["feed"] = ""
                if my_source(m):
                    items.append(m)
            kv_set("my_sources", items)
            REG.load()
            return self.send(200, {"ok": True, "n": len(items)})
        if u.path == "/api/push":
            # Send a brief, saved report, handoff or one event to the phone, attached as the sender picked. The page
            # names the dossier, or "*" for every one: none named is refused, never taken to mean all. The dialog's key
            # makes a second press or a retried request answer with the first send instead of sending again.
            if not g("dossier"):
                return self.send(400, {"error": "Pick a dossier to send to."})
            try:
                out, again = send_once(g("key"), lambda: push_now(g("what"), g("id"), g("dossier"), g("as")))
                return self.send(200, dict(out, again=again))
            except AlreadySending as e:
                return self.send(409, {"error": str(e)})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except Exception as e:
                return self.send(400 if isinstance(e, ValueError) else 502, {"error": str(e)})
        if u.path == "/api/purge":
            if not WORK.acquire(timeout=5):
                return self.send(409, {"error": f"Busy: {STATE['busy']}"})
            try:
                return self.send(200, purge(as_int(g("days"), None)))
            finally:
                WORK.release()
        if u.path == "/api/brief":
            # A crawl can hold the lock for 20 minutes. Fail fast instead of hanging the request.
            if not WORK.acquire(timeout=5):
                return self.send(409, {"error": f"Busy: {STATE['busy'] or 'brief'}"})
            try:
                b = make_brief(g("kind") if g("kind") in (*BRIEF_NAMES, "CUR") else "CUR")
            finally:
                WORK.release()
            if g("email") == "1":
                try:
                    send_email(f"{APP} {b['title']} {b['dtg']}", **brief_email(b))
                except Exception as e:
                    b["email_error"] = str(e)
            return self.send(200, b)
        self.send(404, {"error": "Not found"})


def _ops(self, path, q):
    """Dossiers and system controls, all POST."""
    g = lambda k, d="": q.get(k, [d])[0]
    b = self.body()
    if path == "/api/system/restart":
        return 202, system_restart()
    if path == "/api/system/kill":
        return 202, system_kill()
    if path == "/api/system/service":
        ok, out = service_handover() if b.get("do") == "install" else service_remove() if b.get("do") == "remove" else (False, {"error": "Install or remove"})
        return (202 if ok else 409), out
    if path == "/api/system/app":
        try:
            app_autostart(bool(b.get("autostart")))
        except (ValueError, OSError) as e:
            return 409, {"error": str(e)}
        return 200, app_status()
    if path == "/api/system/stop":
        if b.get("confirm") != "STOP":
            return 400, {"error": "Confirm with STOP"}
        return 202, system_stop()
    if path == "/api/system/resume":
        try:
            return 200, system_resume()
        except ValueError as e:
            return 409, {"error": str(e)}
    if path == "/api/setup/start":
        return 200, setup_start()
    if path == "/api/system/stoppull":
        return stop_pull()
    if path == "/api/system/skiptopic":
        return skip_topic()
    if path == "/api/system/pause":
        return 200, set_pulls_paused(bool(b.get("on")))
    if path == "/api/system/pausepull":
        try:
            return 200, set_pull_paused(str(b.get("name") or ""), bool(b.get("on")))
        except ValueError as e:
            return 400, {"error": str(e)}
    if path == "/api/system/sweep":
        if b.get("confirm") != "SWEEP":
            return 400, {"error": "Type SWEEP to confirm"}
        if not WORK.acquire(timeout=10):
            return 409, {"error": f"Busy: {STATE['busy']}. Try again when it finishes."}
        try:
            return 200, clean_sweep()
        finally:
            WORK.release()
    try:
        if path == "/api/dossiers/save":
            d = dossier_update(g("id"), b) if g("id") else dossier_create(b)
            REG.load()
            # Outlets the focus reads that the log or the catalog says need Chrome, and are not covered yet.
            own = [s2["name"] for s2 in REG.by_name.values() if d["id"] in (s2.get("dossier_only") or [])]
            th = "religion" if d["focus"]["religion"]["faiths"] else "sports" if d["focus"]["sports"]["sports"] else "politics"
            return 200, {"dossier": dossier_public(d), "cipher": cipher_card(d) if d["encrypt"].get("on") and (b.get("encrypt") or {}).get("phrase") else None,
                         "chrome": chrome_need(th, own) if own and focus_on(d) else None}
        if path == "/api/dossiers/discover":
            # The editor's focus as it stands, saved or not, so outlets can be found before Save.
            d = clean_dossier(b, dossier(g("id"))) if b else dossier(g("id"))
            if not d:
                return 404, {"error": "No such dossier"}
            if over_budget():
                return 409, {"error": "The data cap is reached, so no searches run until it resets."}
            return 200, discover_outlets(d)
        if path == "/api/dossiers/encpages/add":
            d = dossier(g("id") or str(b.get("id") or ""))
            if not d:
                return 404, {"error": "No such dossier"}
            try:
                return 200, dossier_enc_add(d)
            except LookupError as e:
                return 404, {"error": str(e)}
        if path == "/api/dossiers/preview":
            d = clean_dossier(b, dossier(g("id"))) if b else dossier(g("id"))
            if not d:
                return 404, {"error": "No such dossier"}
            return 200, preview_brief(d)
        if path == "/api/dossiers/quick":
            # The quick setup: a recipe and a look, named, filtered and made in one step.
            words = b.get("words") or ""
            body = dossier_from_recipe(b.get("recipe"), b.get("look"), {
                "name": clean(str(b.get("name") or ""))[:40], "quiet": str(b.get("quiet") or "").strip(),
                "words": [clean(w)[:40] for w in (words.split(",") if isinstance(words, str) else words) if clean(str(w))][:20],
                "regions": [r for r in b.get("regions") or [] if r in LEX["regions"]],
                "groups": [x for x in b.get("groups") or [] if x in {g2["id"] for g2 in load_groups()}],
                "attach": b.get("attach"), "faiths": [str(x) for x in (b.get("faiths") or [])][:6]})
            d = dossier_create(body)
            return 200, {"dossier": dossier_public(d)}
        if path == "/api/dossiers/attachment":
            # The latest brief's attachment in this dossier's layout, with the choices on screen.
            d = clean_dossier(b, dossier(g("id")) or None)
            r = db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
            if not r:
                return 404, {"error": "No brief yet. Build one on the Brief page first."}
            b0 = json.loads(r[0])
            scoped = dossier_scope(d, focus_brief(d, b0) if focus_on(d) else b0)
            if g("as") == "catalog":
                return 200, brief_catalog(scoped, dossier_attach_layout(d), d, g("src"))
            return brief_file(scoped, dossier_attach_layout(d), g("as"), d=d)
        if path == "/api/dossiers/next":
            # The next issue as it would read now, built from the current picture and never saved or sent.
            d = clean_dossier(b, dossier(g("id")) or None)
            if not PICTURE.get("clusters"):
                return 404, {"error": "Nothing gathered yet. Refresh first."}
            b0 = make_brief("CUR", pic=PICTURE, opts={"save": False})
            b0 = own_brief(d, b0) if d.get("id") else b0
            scoped = dossier_scope(d, focus_brief(d, b0) if focus_on(d) else b0)
            return brief_file(scoped, dossier_attach_layout(d), g("as") if g("as") in ("read", "html") else "read", d=d)
        if path == "/api/dossiers/attachsize":
            # The size of the attachment this dossier's next brief would carry, against what its ntfy takes.
            d = clean_dossier(b, dossier(g("id")) or None)
            if not d["format"]["attach"]:
                return 200, {"attach": False}
            r = db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
            if not r:
                return 404, {"error": "No brief yet. Build one on the Brief page first."}
            b0 = json.loads(r[0])
            data, name = brief_attachment(d, focus_brief(d, b0) if focus_on(d) else b0)
            lim = ntfy_limits(d["server"])
            n = len(data.encode("utf-8") if isinstance(data, str) else data)
            return 200, {"attach": True, "name": name, "bytes": n, "cap": lim["file"], "left": lim["left"]}
        if path == "/api/dossiers/controls":
            # This dossier's control page as its phone would get it, to look at before turning the button on.
            d = clean_dossier(b, dossier(g("id")) or None)
            doc = control_doc(d)
            if g("as") != "text" and browser_bin():
                pdf = html_pdf(no_emoji(doc_html(doc)))
                if pdf:
                    return 200, pdf, "application/pdf"
            return 200, doc_text(doc), "text/plain"
        if path == "/api/dossiers/message":
            out = dossier_message(b)
            if out["failed"] and not out["sent"]:
                return 502, {"error": "; ".join(out["failed"]), **out}
            return 200, out
        d = dossier(g("id"))
        if not d:
            return 404, {"error": "No such dossier"}
        if path == "/api/dossiers/test":
            deliver(d, "test", heading(d, f"{APP} test"), f"This is a test of the dossier {d['name']}. If you can read "
                    f"this{', and open it with your cipher,' if d['encrypt'].get('on') else ''} it works.\n{lan_url()}", lan_url())
            return 200, {"ok": True}
        if path == "/api/dossiers/sample":
            r = db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
            if not r:
                return 404, {"error": "No brief yet. Build one on the Brief page first."}
            deliver_brief(d, json.loads(r[0]))
            return 200, {"ok": True}
        if path == "/api/dossiers/install":
            return 200, install_resolve(b.get("how"))
        if path == "/api/dossiers/reissue":
            return 200, {"dossier": dossier_public(dossier_reissue(d["id"]))}
        if path == "/api/dossiers/duplicate":
            # The same content, filter, layout and push, on its own new topic. Sealing is not copied.
            copy = json.loads(json.dumps(d))
            copy.update(name=(d["name"] + " copy")[:40], encrypt={"on": False}, stats={}, dest={"ntfy": True, "chats": []})
            return 200, {"dossier": dossier_public(dossier_create(copy))}
        if path == "/api/dossiers/active":
            dossier_set_active(d["id"], g("on") == "1")
            return 200, {"ok": True}
        if path == "/api/dossiers/delete":
            dossier_delete(d["id"])
            return 200, {"ok": True}
        if path == "/api/dossiers/cipher":
            if not d["encrypt"].get("on"):
                return 400, {"error": "This dossier is not sealed."}
            return 200, cipher_card(d)
    except (ValueError, KeyError) as e:
        return 400, {"error": str(e).strip("'")}
    except HTTPError as e:
        return 502, {"error": f"ntfy answered {e.code}: {e.reason}"}
    except Exception as e:
        return 502, {"error": str(e)}
    return 404, {"error": "Not found"}


Handler.ops = _ops


def timezone_view():
    """The time zone briefs and schedules keep, this computer's own, and the zones there are to pick from."""
    try:
        import zoneinfo
        zones = set(zoneinfo.available_timezones())
    except Exception:
        zones = set()
    zones = sorted(z for z in (zones or {r[3] for r in tz_table()}) if "/" in z and not z.startswith(("Etc/", "SystemV/", "posix/", "right/"))) + ["UTC"]
    return {"tz": TZ_NAME, "system": system_zone_name(), "here": time.tzname[0], "fallback": TZ_FALLBACK, "zones": zones}


def serve():
    REG.load()
    threading.Thread(target=flags_prefetch, daemon=True, name="flags").start()
    if TZ_FALLBACK:
        log(f"time zone: no time zone database here, so this computer's own zone is used instead of {TZ_NAME}. "
            f'Install it with: "{sys.executable}" -m pip install tzdata')
    pj = os.path.join(DATA, "picture.json")
    if os.path.exists(pj):
        saved = json.load(open(pj, encoding="utf-8"))
        PICTURE.update(saved, **index_picture(saved))
        module_fresh()
    cip_data()
    host, port = CFG.get("host", "0.0.0.0"), CFG.get("port", 8787)
    # The key itself never goes in the log: it would sit in the system journal. This computer needs none.
    key = ", with the access key" if key_is_set() else " (set an access key first, under Devices, Access key)"
    log(f"{'Waiting for setup: open' if setup_pending() else 'Open'} http://localhost:{port} on this computer."
        + (" Nothing is pulled until setup ends with Start." if setup_pending() else ""))
    if host == "0.0.0.0":
        try:
            # Learn the LAN address from the routing table. A UDP connect sends no packets.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
                sk.connect(("10.255.255.255", 1))
                log(f"On a phone or tablet on the same Wi-Fi, open http://{sk.getsockname()[0]}:{port}{key}")
        except OSError:
            pass
    ThreadingHTTPServer((host, port), Handler).serve_forever()


# The requests a person makes that take a while, each shown on the progress line at the foot of their screen while it
# runs. Work started in the background (building PROSE, rebuilding editions) is a job of its own (job_thread).
JOB_ROUTES = {
    "/api/dossiers/test": "Sending a test push", "/api/dossiers/sample": "Sending the latest brief", "/api/dossiers/message": "Sending your message",
    "/api/dossiers/encpages/add": "Adding PROSE pages to the editorial", "/api/push": "Sending to the dossiers",
    "/api/report/send": "Sending the report", "/api/report/special": "Making the special edition", "/api/report/make": "Making the report",
    "/api/encyclopedia/send": "Sending PROSE pages", "/api/encyclopedia/draw": "Drawing PROSE pages", "/api/encyclopedia/custom/make": "Making the PROSE page",
    "/api/graphics/send": "Sending the graphic", "/api/graphics/sendmany": "Sending the graphics", "/api/gfxpush/send": "Sending the graphic",
    "/api/gfxpush/make": "Making the graphic", "/api/maps/send": "Sending the map", "/api/maps/book/make": "Making the map book",
    "/api/writer/send": "Sending the article", "/api/writer/make": "Writing the article", "/api/brief": "Building the brief",
    "/api/pubs/send": "Sending the editorial", "/api/pubs/refresh": "Refreshing the editorial", "/api/magazine/make": "Making the magazine",
    "/api/magazine/remake": "Making the magazine again", "/api/library/topub": "Adding PROSE to the editorial",
}


def server_prep():
    """What a Piquet that serves does first, whether started by run, serve or the app."""
    service_logging()
    # systemd stops Piquet with SIGTERM, which skips Python's exit hooks: exit cleanly instead, so the Log rows
    # and network notes still waiting in memory are saved (a finished Tier 1 crawl was lost that way).
    if threading.current_thread() is threading.main_thread():      # the app's first run starts it from the window's thread
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    db_raise_file_limit()
    from piquet.mapstudio import TILES_DB  # imported when called: defined later
    for path in (DB_PATH, FP_PATH, TILES_DB):
        db_incremental(path)
    db_sweeper()
    try:
        desktop_launchers()
    except Exception as e:
        log(f"launchers: {e}")


def main(usage=""):
    if (sys.argv[1] if len(sys.argv) > 1 else "run") in ("run", "serve"):
        server_prep()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    arg = sys.argv[2] if len(sys.argv) > 2 else None
    if cmd == "crawl":
        run_crawl(int(arg or 1))
        enrich(analyze())
    elif cmd == "gdelt":
        gdelt_cycle()
        enrich(analyze())
    elif cmd == "wire":
        wire_cycle()
        analyze()
    elif cmd == "shows":
        show_cycle()
        while show_next():
            pass
        analyze()
    elif cmd == "topic":
        text = " ".join(sys.argv[2:]).replace("--watch", "").strip()
        terms = topic_terms(text)
        if not terms:
            sys.exit('Usage: python3 intel.py topic "Taiwan, PLA, Taiwan Strait" [--watch]')
        if "--watch" in sys.argv:
            watch_topic(text)
        topic_crawl(text, terms)
        enrich(analyze())
    elif cmd == "walled":
        walled_cycle()
        analyze()
    elif cmd == "status":
        c = db()
        arts = c.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        day = c.execute("SELECT COUNT(*) FROM articles WHERE published>=?", (time.time() - 86400,)).fetchone()[0]
        print(f"Articles stored: {arts:,} ({day:,} from the last 24 hours)")
        for n, _, _ in TASKS:
            t = kv_get("task:" + n)
            print(f"  {n:8} last run {datetime.fromtimestamp(t, TZ):%a %H:%M}" if t else f"  {n:8} not run yet")
        REG.load()
        rows = [r for r in source_rows() if r["tier"] in (1, 2)]
        st = Counter(r["state"] for r in rows)
        print(f"Sources: {st['ok']} with new items, {st['quiet']} reachable with nothing new, "
              f"{st['covered']} walled but covered by Chrome or GDELT, {st['failing']} failing, "
              f"{st['none']} not crawled yet, {st['off']} outside the regions this mode crawls")
        for r in sorted((r for r in rows if r["state"] == "failing"), key=lambda r: r["name"]):
            print(f"  failing: {r['name']}: {r['why']}")
        b = c.execute("SELECT id FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
        print(f"Latest brief: {b[0] if b else 'none yet'}")
    elif cmd == "cip":
        cip_cycle()
    elif cmd == "modules":
        for k in ("prices", "traffic:" + (profile().get("state") or "")):
            kv_set(k, dict(kv_get(k, {}) or {}, force=True))
        modules_cycle()
        analyze()
    elif cmd == "purge":
        r = purge(int(arg) if arg else None)
        print(f"Data folder {r['before']['data'] / 1e6:.0f} MB -> {r['after']['data'] / 1e6:.0f} MB")
    elif cmd == "handoff":
        kind = arg if arg in ("week", "month") else "week"
        which = sys.argv[3] if len(sys.argv) > 3 else "current"
        h = build_handoff(kind, which)
        print(handoff_text(h) if h else "No briefs in that period yet.")
    elif cmd == "simplycyber":
        day = datetime.strptime(arg, "%Y-%m-%d").replace(tzinfo=TZ) if arg else None
        if os.path.exists(os.path.join(DATA, "picture.json")):
            saved = json.load(open(os.path.join(DATA, "picture.json"), encoding="utf-8"))
            PICTURE.update(saved, **index_picture(saved))
        rep = build_sc(day)
        print(sc_text(rep) if rep else "No Daily Cyber Threat Brief live stream that day, so no report.")
    elif cmd == "push-setup":
        d = push_setup()
        links = push_links(d["topic"], d["server"])
        print(f"Dossier: {d['name']}\nScan with the phone camera (Android with the ntfy app installed):\n")
        print(qr_terminal(links["android"]))
        print(f"\nAndroid link: {links['android']}\niPhone: install ntfy, tap +, and add topic {d['topic']}"
              f"\nWeb: {links['web']}\nMore dossiers, layouts and sealing: open Dossiers in {APP}.")
    elif cmd in ("stop", "resume"):
        # Only the flag: a Piquet running as a service sees it within 20 seconds.
        if cmd == "stop":
            system_stop()
            print("Stopped: nothing is pulled or pushed until resume.")
        else:
            if setup_pending():
                print("Setup was not finished: Piquet starts now with its default settings.")
                kv_set("welcome_done", time.time())
            print("Resumed." if system_resume(setup=True)["resumed"] else "Was not stopped.")
        flush_events()
    elif cmd == "push-remove":
        push_remove()
        print("Every dossier is paused. Their topics get nothing more.")
    elif cmd == "notify-test":
        print(dispatch("test", f"{APP} test message", f"This is a test from {APP}."))
    elif cmd == "sweep":
        if input("Delete every article, brief, report, log and cache, keeping settings and dossiers? Type SWEEP: ") == "SWEEP":
            r = clean_sweep()
            print(f"Done. Freed {r['freed'] / 1e6:.0f} MB.")
    elif cmd == "fingerprint":
        n = fp_catchup()
        st = fp_stats()
        print(f"Fingerprinted {n}. The store holds {st['articles']} articles ({st['read']} read), {st['bytes'] / 1e6:.1f} MB.")
    elif cmd == "promote":
        promote()
    elif cmd == "analyze":
        analyze()
    elif cmd == "brief":
        # python3 intel.py brief [current|AM|MD|PM]. A current brief is shown, never sent.
        k = (arg or "current").upper()
        print(brief_text(make_brief("CUR" if k in ("CURRENT", "CUR", "NOW") else k)))
    elif cmd == "codemap":
        path = os.path.join(ROOT, "docs", "CODEMAP.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(code_map_md() + "\n")
        print(f"Wrote {path}")
    elif cmd == "qualify":
        ok, lines = qualify_report()
        print("\n".join(lines))
        sys.exit(0 if ok else 1)
    elif cmd == "backup":
        r = backup_make(arg)
        print(f"Wrote {r['path']}: {r['files']} files, {r['bytes'] / 1e6:.1f} MB ({r['skipped']} cache files left out).")
    elif cmd == "restore":
        if not arg:
            sys.exit("Usage: python3 intel.py restore piquet-backup-....zip")
        try:
            r = backup_restore(arg)
        except (ValueError, OSError, zipfile.BadZipFile) as e:
            sys.exit(f"Not restored: {e}")
        print(f"Restored {r['files']} files from a backup of {r['version'] or 'an unknown version'}."
              + "".join(f"\nMoved aside: {m}" for m in r["moved"]) + "\nStart Piquet again.")
    elif cmd == "uninstall":
        wipe = "--delete-data" in sys.argv[2:]
        if wipe and input(f"Delete {DATA} after a backup? Type DELETE: ") != "DELETE":
            sys.exit("Nothing changed.")
        ok, lines = uninstall_all(delete_data=wipe)
        print("\n".join(lines))
        sys.exit(0 if ok else 1)
    elif cmd == "install-choices":
        # From tools/installer.py: its choices as JSON on stdin; --show prints what is set now.
        if "--show" in sys.argv[2:]:
            print(json.dumps(install_state()))
            sys.exit(0)
        try:
            ok, lines = install_apply(json.loads(sys.stdin.read() or "{}"))
        except ValueError as e:
            sys.exit(f"Not changed: {e}")
        print("\n".join(lines))
        sys.exit(0 if ok else 1)
    elif cmd in ("install-service", "uninstall-service"):
        ok, lines = install_service() if cmd == "install-service" else uninstall_service()
        print("\n".join(lines))
        sys.exit(0 if ok else 1)
    elif cmd == "serve":
        install_check()
        setup_hold()
        traffic_load()
        threading.Thread(target=event_writer, daemon=True).start()
        threading.Thread(target=bw_loop, daemon=True).start()
        record("system", "start", "info", f"{APP} {VERSION['commit']} started (server only)")
        serve()
    elif cmd == "run":
        run_all()
        serve()
    elif cmd == "app":
        # Its own window and tray icon; started here only when no Piquet answers on this computer yet.
        app_main(lambda: (server_prep(), run_all(), threading.Thread(target=serve, daemon=True, name="server").start()), hidden="--tray" in sys.argv)
    else:
        print(usage)


def run_all():
    """Everything `intel.py run` starts beside the server: the scheduler and its workers."""
    install_check()
    setup_hold()
    traffic_load()
    threading.Thread(target=event_writer, daemon=True).start()
    record("system", "start", "info", f"{APP} {VERSION['commit']} started"
           + (": stopped, on standby until Resume" if standby() else ""))
    threading.Thread(target=bw_loop, daemon=True).start()
    fp_start()
    threading.Thread(target=geo_check, daemon=True, name="geo-check").start()
    threading.Thread(target=ev_check, daemon=True, name="evidence-check").start()
    threading.Thread(target=scheduler, daemon=True).start()
    threading.Thread(target=show_worker, daemon=True).start()
    threading.Thread(target=radio_worker, daemon=True).start()
    threading.Thread(target=request_loop, daemon=True).start()
    threading.Thread(target=chat_loop, daemon=True, name="chat-bots").start()
    threading.Thread(target=once_after_update, daemon=True).start()
    # The War Room's signals worked out soon after a start, so its first open does not wait for them.
    _st = threading.Timer(45, sig_record_soon); _st.daemon = True; _st.start()


# What this file adds, for `from piquet.server import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
